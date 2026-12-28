"""Deterministic 24p producer and independent finite FIFO writer. No device I/O."""
from collections import Counter, deque
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from math import ceil

from .feasibility import FPS, frame_sizes
from .liveview import scan
from .reader import require


@dataclass(frozen=True)
class Trial:
    seconds: int
    frame_bytes: int
    card_MBps: float = 57.0
    pause_ms: int = 100
    capacity: int = 4
    ownership: str = 'copy'
    source_hz: int | Fraction = FPS


def simulate(choose, trial):
    """Count frames after draining. Measure backlog at the capture deadline.

    The writer clock counts only seconds outside the pause at the start of
    every two-second interval. Exact rational time avoids ordering errors.
    The FIFO includes the frame being written. Completion wins a tie.
    """
    p = trial
    require(p.ownership in ('copy', 'hold', 'borrow'), 'Unknown slot policy')
    require(min(p.seconds, p.frame_bytes, p.capacity, p.source_hz) > 0
            and 0 <= p.pause_ms < 2000, 'Invalid stream parameters')
    rate = Fraction(str(p.card_MBps))*1_000_000
    require(rate > 0, 'Invalid card speed')
    pause = Fraction(p.pause_ms, 1000)
    duration = p.frame_bytes/rate

    def writer_clock(wall):
        cycles, phase = divmod(wall, 2)
        return cycles*(2-pause) + max(0, phase-pause)

    def wall_clock(work):
        cycles, active = divmod(work, 2-pause)
        return 2*cycles + (pause+active if active else 0)

    trace, slots, queue = [], [None]*4, deque()
    cursor, mask = 3, 15
    finish = peak = peak_frames = 0
    written = set()

    def complete(until):
        nonlocal mask
        while queue and queue[0][0] <= until:
            _, record = queue.popleft()
            slot = record['slot']
            if p.ownership == 'hold':
                mask |= 1 << slot
            if p.ownership != 'copy' and slots[slot] != record['sequence']:
                record['status'] = 'overwritten'
            elif record['source'] in written:
                record['status'] = 'repeat'
            else:
                written.add(record['source'])
                record['status'] = 'unique'

    for seq in range(p.seconds*FPS):
        now = Fraction(seq, FPS)
        work = writer_clock(now)
        complete(work)
        source = int(now*p.source_hz)
        slot = choose(cursor, mask)
        require((slot is None and mask == 0) or
                (type(slot) is int and 0 <= slot < 4 and mask & (1 << slot)),
                'Unavailable or invalid input slot')
        row = dict(sequence=seq, capture_us=round(now*1_000_000), source=source,
                   source_us=round(Fraction(source*1_000_000, p.source_hz)),
                   slot=slot, finish_us=None, status=None)
        trace.append(row)
        if slot is None:
            row['status'] = 'no_slot'
            continue
        cursor = slot
        slots[slot] = seq  # The producer can reuse a released slot even if the FIFO is full.
        if len(queue) == p.capacity:
            row['status'] = 'full'
            continue
        if p.ownership == 'hold':
            mask &= ~(1 << slot)
        finish = max(finish, work) + duration
        row['finish_us'] = round(wall_clock(finish)*1_000_000)
        queue.append((finish, row))
        peak_frames = max(peak_frames, len(queue))
        peak = max(peak, (finish-work)*rate)

    end = writer_clock(p.seconds)
    complete(end)
    pending = len(queue)
    backlog = ceil(max(0, finish-end)*rate)
    complete(finish)
    counts = Counter(r['status'] for r in trace)
    lost = counts['no_slot'] + counts['full'] + counts['overwritten']
    repeats = counts['repeat']
    require(len(written)+repeats+lost == len(trace), 'Frame accounting')
    return dict(inputs=len(trace), unique_sources=len({r['source'] for r in trace}),
                unique_written=len(written), dropped=lost, repeats=repeats,
                overwritten=counts['overwritten'], no_slot=counts['no_slot'],
                full=counts['full'], peak_frames=peak_frames, peak_bytes=ceil(peak),
                pending_frames=pending, pending_bytes=backlog), trace


def selector(u):
    """Memoise only the pure firmware choice for a given cursor and free mask."""
    return lru_cache(maxsize=64)(lambda cursor, mask: scan(u, cursor, mask))


def cases(ref, card):
    frames = list(frame_sizes(ref))
    control = next(row for row in frames if row[0].output == '1200x800' and row[1] == 12)
    for seconds in (10, 60):
        for target, bits, size in frames:
            for speed, pause in [(card, 0), (card, 100), (round(card*0.8, 6), 100)]:
                yield target, bits, Trial(seconds, size, speed, pause)
        target, bits, size = control
        for change in (dict(source_hz=12), dict(capacity=2), dict(pause_ms=250),
                       dict(pause_ms=250, ownership='hold'), dict(pause_ms=250, ownership='borrow')):
            yield target, bits, Trial(seconds, size, card, **change)


def results(u, ref, card=57.0, trace_case=None):
    choose = selector(u)
    for n, (target, bits, trial) in enumerate(cases(ref, card), 1):
        if trace_case is not None and n != trace_case:
            continue
        totals, trace = simulate(choose, trial)
        if trace_case is not None:
            yield from trace
            return
        yield dict(case=n, output=target.output, bits=bits, **vars(trial), **totals)
    if trace_case is not None:
        raise ValueError('No such stream case')
