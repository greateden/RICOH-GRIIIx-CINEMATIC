"""Test exposure-driven 24 Hz capture under clustered writer stalls."""
import argparse
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import accumulate
import json
from math import ceil

from .capture import DISPATCH, MINUTE
from .feasibility import FPS
from .reader import require
from .spool import Ring, check_time, record_size, verify

US = 1_000_000
SMALL, SQUARE, FULL = (1200, 800), (1080, 1080), (1920, 1080)


@dataclass(frozen=True)
class Trial:
    size: tuple = SQUARE
    banks: int = 8
    speed: float = 45.6  # decimal MB/s while the writer is active
    pause: int = 250_000
    cycle: int = 5*US
    offset: int = 8000
    copy: int = 8000
    lease: int = 10_000
    jitter: int = 1500
    storage_bits: int = 12

    @property
    def service(self):
        return ceil(record_size(*self.size, bits=self.storage_bits)/Fraction(str(self.speed)))

    def finish(self, start, duration):
        """Integer microseconds. A write ending at pause onset wins the tie."""
        active = self.cycle-self.pause
        cycles, phase = divmod(start-self.offset, self.cycle)
        work = cycles*active + max(0, phase-self.pause) + duration
        cycles, tail = divmod(work-1, active)
        return self.offset + cycles*self.cycle + self.pause + tail+1

    def sufficient_banks(self):
        """All pause phases, one stall per whole number of exposure intervals."""
        require(self.cycle > self.pause >= 0 and self.cycle*FPS % US == 0
                and self.speed > 0 and self.banks > 0 and 0 <= self.copy < self.lease
                and self.jitter >= 0 and (self.copy+2*self.jitter+1)*FPS < US,
                'Invalid model or insufficient input lease')
        if self.service*(self.cycle*FPS//US) > self.cycle-self.pause:
            return None  # No sustainable finite backlog.
        # Each complete cycle of arrivals consumes at most one cycle of
        # service. For a shorter busy period the first frame has the least
        # slack. Include both endpoint errors and timestamp rounding.
        bound = self.copy+self.service+self.pause+2*self.jitter+1
        return ceil(Fraction(bound*FPS, US))


def schedule(p, timestamps=None):
    banks = p.sufficient_banks()
    duration = p.service
    queue, events = deque(), []
    peak = last_finish = 0
    previous = None
    if timestamps is not None:
        require(len(timestamps) == 2*MINUTE and timestamps[0] == 0, 'Unexpected timing trace')
    for n in range(2*MINUTE):
        nominal = round(n*US/FPS)
        if timestamps is None:
            now = nominal + (0 if n == 0 else p.jitter if n % 2 else -p.jitter)
        else:
            now = timestamps[n]
            require(abs(now-nominal) <= p.jitter, 'Exceeded scheduling jitter budget')
        check_time(n, n, now, 0, previous)
        previous = n, now
        while queue and queue[0] <= now:
            queue.popleft()
        finish = None
        if len(queue) < p.banks:
            finish = last_finish = p.finish(max(last_finish, now+p.copy), duration)
            queue.append(finish)
            peak = max(peak, len(queue))
        events.append((now, finish))
    # Continue after a hypothetical rejection to measure sensitivity. Ring
    # itself raises on the first missed frame and never renumbers a gap.
    lost = list(accumulate((end is None for _, end in events), initial=0))
    worst = max(b-a for a, b in zip(lost, lost[MINUTE:]))
    pending = [sum(end is not None and end > s*US for _, end in events[:s*FPS])
               for s in (60, 120)]
    late = None
    if not lost[-1]:
        late = sum(end > start+60*US
                   for (start, _), (_, end) in zip(events, events[MINUTE-1:]))
    if banks is not None and banks <= p.banks:
        require(not lost[-1], 'Violated the queue bound')
    return dict(size=list(p.size), banks=p.banks, MBps=p.speed, copy_us=p.copy, pause_us=p.pause,
                cycle_us=p.cycle, service_us=duration, sufficient_banks=banks,
                inputs=len(events), distinct_after_drain=len(events)-lost[-1],
                peak=peak, losses_10_60_120=[lost[10*FPS], lost[MINUTE], lost[-1]],
                worst_rolling_minute=worst, pending_at_60_120=pending,
                windows_with_pending=late,
                drain_us=max(0, last_finish-120*US)), events


def wide_limit(p):
    """Largest complete 16:9 CFA crop on map 3 under the same timing bound."""
    width, height = 2000, 1126
    maximum = min(width//16, height//9)
    for n in range(maximum-maximum%2, 1, -2):
        trial = replace(p, size=(16*n, 9*n))
        needed = trial.sufficient_banks()
        if needed is not None and needed <= p.banks:
            return schedule(trial)[0]
    return None


def pixels(p, events, rec, *, format5=False, split_rows=False):
    """Replay a passing schedule through four synthetic input slots and a short writer."""
    import numpy as np
    from .bayer import chart, crop, packed, regrid
    from .motion import read_clock, stamp
    from .virtual import decode5, decode_msb, pack5, synthetic_buffer

    w, h = p.size
    require(p.storage_bits == 12, 'Only 12-bit samples have a pixel replay')
    source = chart(*rec['active_fields'])
    template = synthetic_buffer(rec, source, format5=format5)
    slots = [bytearray(template) for _ in range(4)]
    if split_rows:
        banks = [np.empty((rec['bayer_fields'][1], rec['pitch']), 'u1') for _ in slots]
    selected = regrid(source) if p.size == SMALL else crop(source, w, h)
    expected = bytearray(pack5(selected) if format5 else packed(selected, 12))
    reference = np.frombuffer(expected, 'u1').reshape(h, -1)
    # Independent byte coordinates for both ends of every output row.
    require(w >= 208 and h >= 32, 'Timing chart does not fit')
    if p.size == SMALL:
        left, top, right, y, span = 33, 8, 3030, 410, 90
    else:
        left = 33+3*((2000-w)//4)
        top = 10+2*((1126-h)//4)
        right = left+3*w//2-3
        y, span = 10+563+10-top, 150
    mid = 3*((w+2)//4)
    ring = Ring(rec, p.size, p.banks)
    sink = bytearray(ring.length)
    generations = [None]*4
    lines = np.arange(h, dtype='<u4')
    peak = 0

    def tag(rows, a, b, n):
        marks = ((n << 12) + lines).view('u1').reshape(h, 4)[:, :3]
        rows[:, a:a+3] = marks
        rows[:, b:b+3] = 255-marks

    def write(chunk):
        n = min(len(chunk), 256*1024)
        sink[ring.offset:ring.offset+n] = chunk[:n]
        return n

    def consume():
        seq = ring.written
        # Model backpressure and partial acceptance within the service budget.
        require(ring.pump(lambda _: 0) == 0, 'Blocked writer made progress')
        while ring.written == seq:
            require(ring.pump(write) > 0, 'Writer stalled')
        counter, clock, data = verify(sink, rec, p.size, seq)
        require((counter, clock) == (seq, events[seq][0]), 'Incorrect exposure metadata')
        require(read_clock(data, w, h, decode=decode5 if format5 else decode_msb) == clock//1000,
                'Incorrect moving target')
        tag(reference, 0, reference.shape[1]-3, seq)
        actual = np.frombuffer(data, 'u1').reshape(h, -1)
        # Check the remaining bytes against the chart. The two target strips
        # above are decoded separately, including the one-row crop offset.
        require(np.array_equal(actual[:y], reference[:y])
                and np.array_equal(actual[y+2:], reference[y+2:])
                and np.array_equal(actual[y:y+2, :mid-span], reference[y:y+2, :mid-span])
                and np.array_equal(actual[y:y+2, mid+span:], reference[y:y+2, mid+span:]),
                'Torn row or wrong crop')

    for seq, (now, finish) in enumerate(events):
        require(finish is not None, 'Pixel test needs a lossless schedule')
        while ring.queued and events[ring.written][1] <= now:
            consume()
        k = seq % len(slots)
        buf = slots[k]
        generations[k] = seq
        stamp(buf, rec, now//1000)
        rows = np.frombuffer(buf, 'u1').reshape(-1, rec['pitch'])[top:top+h]
        tag(rows, left, right, seq)
        active = bool(seq % 2) and not split_rows
        start = rec['origin_fields'][1]*rec['pitch']
        end = start+rec['active_fields'][1]*rec['pitch']
        incoming = memoryview(buf)[start:end] if active else buf
        if split_rows:
            # Synthetic producer serialisation, outside the timed copy.
            raster = np.frombuffer(buf, 'u1').reshape(banks[k].shape)
            np.concatenate((raster[::2], raster[1::2]), out=banks[k])
            incoming = memoryview(banks[k]).cast('B')
        ring.submit(incoming, seq, seq, now, lambda: generations[k] == seq,
                    active_rows=active, split_rows=split_rows)
        generations[k] = None
        if split_rows:
            banks[k].fill(0)
        tag(rows, left, right, seq+1)
        stamp(buf, rec, now//1000+1)
        peak = max(peak, ring.queued)
    while ring.queued:
        consume()
    require(ring.written == len(events), 'Lost a record')
    return dict(map=rec['index'], size=list(p.size), verified=ring.written, peak=peak,
                record_bytes=ring.length, reserved_bytes=ring.length*p.banks)


def benchmark():
    """Time host memory operations only. Rotate four inputs and eight outputs."""
    import platform
    from time import perf_counter_ns
    import numpy as np
    from .virtual import chart, packed_window, synthetic_buffer

    maps = {r['index']: r for r in json.loads(DISPATCH.read_text())['liveview']['rows']}
    rows = []
    for size, index in ((SMALL, 4), (SQUARE, 3), (FULL, 3)):
        rec = maps[index]
        template = synthetic_buffer(rec, chart(*rec['active_fields']))
        slots = [bytearray(template) for _ in range(4)]
        ring = Ring(rec, size)
        samples = []
        for n in range(424):
            buf = slots[n % 4]
            def reference():
                return packed_window(buf, rec, *size).tobytes()
            def submit():
                ring.submit(buf, n, n, round(n*US/FPS), lambda: True)
            # Alternate the order to distribute warm-cache effects.
            start = perf_counter_ns()
            first = submit() if n % 2 else reference()
            middle = perf_counter_ns()
            second = reference() if n % 2 else submit()
            stop = perf_counter_ns()
            ring.pump(len)
            if n >= 24:
                pair = [(middle-start)/1000, (stop-middle)/1000]
                samples.append(pair[::-1] if n % 2 else pair)
            del first, second
        a, b = np.percentile(samples, [50, 99, 100], axis=0).round(2).T
        rows.append(dict(size=list(size), tobytes_us=a.tolist(), submit_including_crc_us=b.tolist()))
    return dict(machine=platform.machine(), python=platform.python_version(), numpy=np.__version__,
                warmup=24, samples=400, percentiles=[50, 99, 100], results=rows)


def results(with_pixels=False):
    p = Trial()
    cases = [replace(p, size=SMALL), replace(p, banks=4, pause=100_000, cycle=2*US),
             replace(p, banks=4), replace(p, banks=7), p, replace(p, copy=1500),
             replace(p, cycle=2*US), replace(p, cycle=2*US, speed=57),
             replace(p, pause=500_000, cycle=10*US),
             replace(p, size=FULL, speed=57)]
    runs = [schedule(case) for case in cases]
    square = cases.index(p)
    times = [now for now, _ in runs[square][1][:MINUTE]]
    polled = [bisect_right(times, round(n*US/FPS))-1 for n in range(MINUTE)]
    out = dict(method='synthetic, 24 Hz exposure events, 120 s',
               lease_us=p.lease, alternating_jitter_us=p.jitter, pause_offset_us=p.offset,
               rolling_minutes=MINUTE+1, polling_repeats_first_minute=MINUTE-len(set(polled)),
               schedules=[row for row, _ in runs],
               wide_limits=[wide_limit(case) for case in (p, replace(p, speed=57))])
    if with_pixels:
        maps = {r['index']: r for r in json.loads(DISPATCH.read_text())['liveview']['rows']}
        out['pixels'] = [pixels(cases[i], runs[i][1], maps[index])
                         for i, index in ((0, 4), (square, 3))]
    return out


def format5_trials():
    maps = {r['index']: r for r in json.loads(DISPATCH.read_text())['liveview']['rows']}
    rows, budgets = [], []
    for index, size in ((4, SMALL), (16, SMALL), (3, SQUARE)):
        p = Trial(size=size)
        stats, events = schedule(p)
        for split in (False, True):
            result = pixels(p, events, maps[index], format5=True, split_rows=split)
            rows.append(dict(**result, split_rows=split, worst_lost=stats['worst_rolling_minute'],
                             pending_at_60_120=stats['pending_at_60_120']))
    for size in (SMALL, SQUARE, FULL):
        for bits in (12, 14, 16):
            length = record_size(*size, bits=bits)
            for speed in (45.6, 57):
                p = Trial(size=size, speed=speed, storage_bits=bits)
                stats, _ = schedule(p)
                budgets.append(dict(size=list(size), bits=bits, speed=speed,
                                    required_MBps=length*FPS/1e6, sufficient_banks=p.sufficient_banks(),
                                    worst_lost=stats['worst_rolling_minute']))
    return dict(camera_tested=False, synthetic_format5=rows, storage_models_only=budgets)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--pixels', action='store_true', help='also verify packed frames with NumPy')
    group.add_argument('--bench', action='store_true', help='time host memory operations with NumPy')
    group.add_argument('--format5', action='store_true', help='exercise both candidate row orders')
    args = parser.parse_args()
    output = benchmark() if args.bench else format5_trials() if args.format5 else results(args.pixels)
    print(json.dumps(output, indent=2))
