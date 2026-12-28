"""Continuous, uncompressed 12-bit Bayer payload limits for exact 24 Hz."""
from fractions import Fraction
from math import isfinite

from .feasibility import FPS
from .reader import require
from .stream import Trial, simulate

PAUSE_MS = 100
PAUSE = Fraction(PAUSE_MS, 1000)
CYCLE = 2
CAPACITY = 4


def cost(width, height):
    require(width % 2 == 0 and min(width, height) > 0, 'Expected complete horizontal pairs')
    return width * height * 3 // 2


def copied_slot(cursor, mask):
    # An immediate independent copy releases the input before the next arrival.
    require(mask == 15, 'An input slot was retained')
    return (cursor + 1) % 4


def measure(shape, speed, *, source=FPS, pause_ms=PAUSE_MS):
    w, h = shape
    size = cost(w, h)
    counts, trace = simulate(copied_slot, Trial(60, size, speed, pause_ms, CAPACITY, source_hz=source))
    return dict(size=[w, h], bytes=size, MBps=round(size * FPS / 1e6, 6),
                unique=counts['unique_written'], dropped=counts['dropped'],
                repeats=counts['repeats'], peak_frames=counts['peak_frames'],
                pending_bytes=counts['pending_bytes'],
                last_finish_us=max((r['finish_us'] or 0 for r in trace), default=0))


def ceiling(active, speed, *, complete=True):
    """Check exact 16:9 multiples. Optionally allow a final unpaired row."""
    aw, ah = active
    rate = Fraction(str(speed)) * 1_000_000
    step = 2 if complete else 1
    passing = None
    for n in range(step, min(aw // 16, ah // 9) + 1, step):
        shape = (16*n, 9*n)
        service = cost(*shape) / rate
        # Every 48 arrivals must fit one cycle. For any arrival phase, the
        # maximum delay to completion is then at most one pause plus service.
        if service * CYCLE * FPS > CYCLE - PAUSE or (service + PAUSE) * FPS > CAPACITY:
            break
        passing = shape
    return passing


def limits(ref, card=57.0):
    if not isfinite(card) or card <= 0:
        raise ValueError('A positive finite card speed is required')
    row = next(r for r in ref['liveview']['rows'] if r['index'] == 3)
    require(row['pitch_multipliers'] == [3, 3] and row['format_id'] == 5, 'Recheck map 3')
    active = row['active_fields']
    cases = []
    for fraction in (0.8, 1.0):
        # Convert decimal MB/s before doing comparisons at the boundary.
        speed = float(Fraction(str(card)) * Fraction(str(fraction)))
        controls = [measure(shape, speed) for shape in ((1200, 800), (1080, 1080))]
        best = ceiling(active, speed)
        partial = ceiling(active, speed, complete=False)
        record = dict(writer_MBps=speed, available_MBps=round(speed * (1 - float(PAUSE/CYCLE)), 6),
                      controls=controls, complete=None, next_complete=None,
                      any_height=None, next_any_height=None)
        if best:
            passed = measure(best, speed)
            require(passed['unique'] == 1440 and passed['pending_bytes'] == 0, 'Limit failed')
            record['complete'] = passed
            larger = best[0]+32, best[1]+18
            if all(x <= y for x, y in zip(larger, active)):
                record['next_complete'] = measure(larger, speed)
        if partial:
            record['any_height'] = (record['complete'] if partial == best else measure(partial, speed))
            larger = partial[0]+16, partial[1]+9
            if all(x <= y for x, y in zip(larger, active)):
                record['next_any_height'] = (record['next_complete'] if best and partial != best
                                             else measure(larger, speed))
        record['full_hd'] = measure((1920, 1080), speed)
        cases.append(record)
    return dict(camera_tested=False, fps=FPS, seconds=60, bits=12, map=3, active=active, card_MBps=card,
                pause_ms=PAUSE_MS, interval_s=CYCLE, copied_frames=CAPACITY, cases=cases,
                square_fractional_source=measure((1080, 1080), card, source=Fraction(24000, 1001)),
                square_long_pause=measure((1080, 1080), card, pause_ms=250))
