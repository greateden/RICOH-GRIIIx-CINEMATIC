"""Trace the held slot and test complete 60 s intervals on map 3 at 24p."""
from fractions import Fraction

from .cadence import controller, interval
from .capture import MINUTE, exposure_windows
from .continuity import SMALL, US, Trial, pixels, schedule
from .diagnostics import handoff
from .feasibility import FPS
from .imaging import TEMP
from .liveview import map_objects
from .movie import SYSTEM
from .reader import require
from .recording import transition


def slot_probe(u, maps, index):
    """Observe type 0 up to the virtual calls. No output buffer is dereferenced."""
    obj = maps.read(TEMP+4*(index+1), 4)
    counter = 0x55363e8c
    book, service, table = TEMP+0x9000, TEMP+0xa000, TEMP+0xb000
    seen, calls = [], []

    def output(t, slot):
        i = len(seen)
        if not i:
            t.allowed += [(0x53459a1c, 0x53459b78), (0x5366868c, 0x536686b8),
                          (0x536577f8, 0x53657804), (0x536682f8, 0x5366845c)]
            t.areas.append((counter, bytearray(4)))
            # Carry only the two children used for diagnostic address arithmetic.
            t.write(TEMP+1388, 4, book)
            for off in (140, 148):
                dest = book+256*(off-139)
                t.write(book+off, 4, dest)
                t.write(dest, 48, maps.read(maps.read(obj+off, 4), 48))
            t.write(service+20, 4, table)
            t.write(table, 4, table+256)
        manager = t.read(TEMP+156, 4)
        bound = t.read(TEMP+80, 4)
        free = manager+88+slot
        seen.append((slot, bound, t.read(free, 1)))
        # First five requests cross one reuse. Then fail the first virtual
        # call, substitute one table pointer after binding and disable option 79.
        entry = manager+56+4*slot
        if i == 6:
            t.write(entry, 4, bound+0x1000000)
        t.write(SYSTEM+261+79, 1, int(i != 7))
        returns = {0x53657728: SYSTEM, 0x535978dc: service, 0x53142288: 0,
                   0x536bca48: 0, 0x536bb94c: 0}
        pc = 0x53459a1c
        while True:
            stop = t.run(pc, (*returns, 0x536683c4, 0x53459f3c))
            if stop == 0x53459f3c:
                break
            if stop == 0x536683c4:
                require(t.r[0] == table and t.read(free, 1) == 0, 'Output outside lease')
                t.r[0] = int(i != 5)
                pc = stop+4
                if t.r[0]:
                    t.run(pc, (0x5366843c,))
                    require(t.read(free, 1) == 0, 'Early slot release')
                    calls.append([i, t.r[2]-bound, t.r[3]])
                    t.run(0x53668440, (0x53668454,))
                    pc = 0x53668458
                continue
            if stop == 0x536bca48:
                require(t.r[0], 'Output assertion')
            t.r[0], pc = returns[stop], t.r[14]
        require(t.read(free, 1) == 0 and t.read(counter, 4) == i+1, 'Output return')
        t.write(entry, 4, bound)

    scheduled, released = handoff(u, [64]*8, range(8), output=output)
    require(scheduled == list(range(8)) and released == list(range(4))*2, 'Slot order')
    require([r[0] for r in calls] == [0, 1, 2, 3, 4, 6, 7]
            and all(r[1:] == calls[0][1:] for r in calls[:5]), 'Virtual output calls')
    return dict(map=index, released=released, same_binding_at_0_and_4=seen[0] == seen[4],
                attempts=len(seen), calls=len(calls), active_offset_length=calls[0][1:],
                changed_offset_length=calls[-2][1:], ordinary_offset_length=calls[-1][1:])


def clock_case(u, flag, rate, base, busy, rec, check_pixels):
    """Apply each accepted feedback command on the following simulated interval."""
    t, args, unit = controller(u, flag, rate, base)
    stamps = [Fraction(0)]
    for n in range(1, 2*MINUTE):
        lines, _, _, _ = interval(t, n, busy=bool(busy and n % busy == 0))
        stamps.append(lines*unit)
    errors = [b-a-60*US for a, b in zip(stamps, stamps[MINUTE:])]
    result = dict(clock_kHz=args['kHz'], rate=rate, base=args['lines'], busy_every=busy,
                  source_minutes=exposure_windows(stamps),
                  error_1440_periods_us=[round(float(f(errors)), 3) for f in (min, max)],
                  longer_than_60s=sum(e > 0 for e in errors))
    if base == 2959:
        result['writer'] = writer(Trial(copy=1500), stamps, rec, check_pixels)
    return result


def writer(trial, stamps, rec, check_pixels):
    """Writer timestamps are integer microseconds. Report pending and loss separately."""
    rounded = [round(x) for x in stamps]
    stats, events = schedule(trial, rounded)
    require(stats['distinct_after_drain'] == len(stamps), 'Loss before drain')
    result = dict(verified_after_drain=stats['distinct_after_drain'], peak=stats['peak'],
                  worst_loss_per_1440=stats['worst_rolling_minute'],
                  pending_at_60_120=stats['pending_at_60_120'],
                  rounded_minutes=exposure_windows(rounded, [end for _, end in events]))
    if check_pixels:
        result['format5_records'] = pixels(trial, events, rec, format5=True)['verified']
    return result


def recorder(u, ref, *, check_pixels=False):
    maps = map_objects(u)[0]
    rows = ref['liveview']['rows']
    slots = [slot_probe(u, maps, i) for i in (4, 16, 3)]
    changes = [transition(map_objects(u)[0], fixed) for fixed in (5, 4)]
    require([r['live'][1] for r in changes] == [4, 16] and
            all(r['applied'] == [1, 3] and r['rate'] == [24000, 1001] for r in changes),
            'Reconsider 1200x800 first')
    exact = [Fraction(n*US, FPS) for n in range(2*MINUTE)]
    test = Trial(copy=1500)
    controls = [writer(Trial(SMALL, copy=test.copy), exact, rows[4], check_pixels),
                writer(test, exact, rows[3], check_pixels)]
    cases = [clock_case(u, flag, rate, base, busy, rows[3], check_pixels)
             for rate, base, busy in ((changes[0]['rate'], None, 0), ([24, 1], 2959, 0),
                                      ([24, 1], 2959, 7)) for flag in (0, 1)]
    return dict(camera_tested=False, firmware=dict(slots=slots, applied=changes[0]['applied']),
                simulation=dict(events=len(exact), active_MBps=test.speed, banks=test.banks,
                                copy_us=test.copy, lease_us=test.lease, pause_us=test.pause,
                                cycle_us=test.cycle, offset_us=test.offset,
                                ideal_map4_map3=controls, map3=cases))
