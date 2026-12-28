"""Measure host recorder storage during a stalled stop. No power or camera estimates."""
import argparse
import json
from time import perf_counter_ns

from .capture import DISPATCH
from .continuity import SMALL, SQUARE, Trial, schedule
from .demand import Session, confirm_simulated_stop
from .reader import require
from .spool import SYNTHETIC, Ring, verify


def retained(ring):
    return sum(len(b) for b in ring.buffers if b is not None) if ring else 0


def compare(rec, size, queued, slots):
    """Control keeps its original eight buffers. Compare every byte over two clips."""
    index = rec['index']
    selector = {4: 38, 16: 36, 3: 1}[index]
    session = Session(rate=SYNTHETIC, route=(selector, index))
    total = 0
    for clip in range(2):
        # No idle clock or frame callback. The first extra event is a press.
        require(session.ring is None, 'Idle pool')
        ticket = session.press()
        require(ticket == clip+1 and session.ring is None, 'Premature allocation')
        require(session.ready(ticket, selector, rec), 'Readiness')
        control = Ring(rec, size)
        # Rotate the head to six so larger backlogs straddle the end.
        for n in range(6+queued):
            args = (slots[n % 4], n, 100*clip+n, round(n*1e6/24), lambda: True)
            control.submit(*args)
            require(session.frame(ticket, *args), 'Missing frame')
            current = session.ring.buffers[n % 8]
            require(current == control.buffers[n % 8], 'Record changed')
            verify(current, rec, size, n)
            del current
            total += 1
            if n < 6:
                require(session.writable(ticket, len) == control.pump(len), 'Initial write')
        def first(chunk):
            return 113

        require(session.writable(ticket, first) == control.pump(first) == 113, 'Partial head')
        session.stop(ticket)
        held = []
        for count in range(queued, 0, -1):
            require(not session.writable(ticket, lambda _: 0), 'Write during stall')
            held.append(retained(session.ring))
            require(held[-1] == count*control.length, 'Unexpected retained storage')

            def accept(chunk):
                other = control.buffers[control.written % 8]
                require(chunk == memoryview(other)[control.offset:], 'Drain changed bytes')
                return len(chunk)

            require(session.writable(ticket, accept) == control.pump(len), 'Drain order')
        require(session.ring is None and confirm_simulated_stop(session, ticket), 'Stop')
    return dict(map=index, size=list(size), pending=queued, identical_records=total,
                before_bytes=retained(control), after_bytes=held, after_drain_bytes=0)


def measured(rec, size, slots):
    """Separate host pool preparation, first copy and subsequent submissions."""
    import numpy as np
    samples = []
    index = rec['index']
    selector = {4: 38, 16: 36, 3: 1}[index]
    for i in range(44):
        session = Session(rate=SYNTHETIC, route=(selector, index))
        ticket = session.press()
        then = perf_counter_ns()
        require(session.ready(ticket, selector, rec), 'Allocation')
        start = perf_counter_ns()
        timings = []
        for n in range(9):
            elapsed = perf_counter_ns()
            sent = session.frame(ticket, slots[n % 4], n, n, round(n*1e6/24), lambda: True)
            timings.append(perf_counter_ns()-elapsed)
            require(sent and session.writable(ticket, len) == session.ring.length, 'Submission')
        if i >= 4:
            samples.append([start-then, timings[0], *timings[1:]])
        session.stop(ticket)
        require(confirm_simulated_stop(session, ticket), 'Benchmark stop')
    rows = np.array(samples)
    return dict(map=rec['index'], size=list(size), **{
        key: [round(float(x)/1000, 2) for x in np.percentile(values, (50, 99))]
        for key, values in (('ready_us', rows[:, 0]), ('first_us', rows[:, 1]),
                            ('subsequent_us', rows[:, 2:]))})


def study(bench=False):
    from platform import machine, python_version
    import numpy as np
    maps = json.loads(DISPATCH.read_text())['liveview']['rows']
    rng = np.random.default_rng(171)
    rows, timings = [], []
    for index, size in ((4, SMALL), (16, SMALL), (3, SQUARE)):
        rec = maps[index]
        slots = [rng.bytes(rec['pitch']*rec['bayer_fields'][1]) for _ in range(4)]
        events = schedule(Trial(size=size))[1]
        pending = sum(end > events[-1][0] for _, end in events)
        for count in (pending, 8):
            rows.append(compare(rec, size, count, slots))
        if bench:
            timings.append(measured(rec, size, slots))
    result = dict(camera_tested=False, watts=None, battery_minutes=None, thermal_stop_s=None,
                  key_to_first_exposure_ms=None, seed=171, clips_per_case=2, cases=rows)
    if bench:
        result['host'] = dict(machine=machine(), python=python_version(), numpy=np.__version__,
                              warmups=4, starts=40, percentiles=[50, 99], timings=timings)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bench', action='store_true')
    print(json.dumps(study(parser.parse_args().bench), indent=2))
