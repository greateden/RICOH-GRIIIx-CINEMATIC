"""Host-only, event-driven recording. The camera's safety controls remain external."""
import argparse
import json

from .capture import DISPATCH
from .continuity import SMALL, SQUARE, Trial, schedule
from .feasibility import FPS
from .reader import require
from .spool import Ring, record_size


class Session:
    """Single event loop. The caller supplies the actual mode and completion events."""

    def __init__(self):
        self.state = 'view'
        self.ticket = 0
        self.ring = None

    def press(self):
        """Return a new request ID only on a start press in ordinary view."""
        if self.state != 'view':
            return None
        self.ticket += 1
        self.state = 'starting'
        return self.ticket

    def ready(self, ticket, selector, rec):
        if self.state != 'starting' or ticket != self.ticket:
            return False
        try:
            require((selector, rec['index']) in ((6, 4), (38, 4), (36, 16), (1, 3)),
                    'Unexpected readout')
            self.ring = Ring(rec, SQUARE if rec['index'] == 3 else SMALL)
        except Exception:
            self.stop(ticket)
            raise
        self.state = 'recording'
        return True

    def frame(self, ticket, *args, **kwargs):
        """Never read an idle, cancelled or stale buffer. Do not renumber a gap."""
        if self.state != 'recording' or ticket != self.ticket:
            return False
        try:
            self.ring.submit(*args, **kwargs)
        except Exception:
            self.stop(ticket)
            raise
        return True

    def stop(self, ticket):
        """A stop or warning ends acquisition immediately. Preserve accepted copies."""
        if ticket != self.ticket or self.state not in ('starting', 'recording'):
            return False
        self.state = 'draining' if self.ring and self.ring.queued else 'returning'
        if self.state == 'returning':
            self.ring = None
        return True

    def writable(self, ticket, write):
        """One attempt per external readiness event. Never spin on a stalled sink."""
        if self.ring is None or ticket != self.ticket:
            return 0
        try:
            n = self.ring.pump(write)
        except Exception:
            self.stop(ticket)
            raise
        if self.state == 'draining' and not self.ring.queued:
            self.ring = None
            self.state = 'returning'
        return n

    def view_confirmed(self, ticket):
        """Caller confirms ordinary view and safe restart after any device stop."""
        if self.state != 'returning' or ticket != self.ticket:
            return False
        self.state = 'view'
        return True


def workload(index, rec):
    """Separate the ordinary preview cost from the optional host recorder."""
    from .spool import verify
    size = SQUARE if index == 3 else SMALL
    trial = Trial(size=size)
    stats, events = schedule(trial)
    length = record_size(*size)
    slots = [bytearray(rec['pitch']*rec['bayer_fields'][1]) for _ in range(4)]
    s = Session()
    idle = 60*FPS
    for _ in range(idle):
        require(not s.frame(0) and s.ring is None, 'Idle access')
    ticket = s.press()
    require(s.ring is None and not s.frame(ticket), 'Early access')
    require(s.ready(ticket, {4: 38, 16: 36, 3: 1}[index], rec), 'Start')
    done = 0

    def consume(buf):
        nonlocal done
        counter, stamp, _ = verify(buf, rec, size, done)
        require((counter, stamp) == (done, events[done][0]), 'Output order')
        done += 1
        return len(buf)

    for n, (now, end) in enumerate(events):
        require(end is not None, 'Dropped arrival')
        while done < n and events[done][1] <= now:
            require(s.writable(ticket, consume) == length, 'Failed to write')
        require(s.frame(ticket, slots[n % 4], n, n, now, lambda: True), 'Missed input')
    backlog = s.ring.queued
    require(s.stop(ticket) and not s.frame(ticket), 'Late access')
    for _ in range(backlog):
        require(s.writable(ticket, consume) == length, 'Drain failed')
    require(done == len(events) and s.ring is None and s.view_confirmed(ticket), 'Return')
    return dict(map=index, size=list(size), idle_events=idle, idle_submissions=0,
                verified=done, peak=stats['peak'], pending_at_stop=backlog,
                pending_after_drain=0, idle_output_bytes=0,
                always_on_extra_bytes=idle*length, output_pool_bytes=trial.banks*length)


def benchmark(maps):
    """Compare complete submissions with the original implementation in alternating order."""
    from platform import machine, python_version
    from time import perf_counter_ns, process_time_ns
    import numpy as np

    class Previous(Ring):
        @staticmethod
        def copy_pairs(target, src):
            np.copyto(target.view('V3').reshape(src.shape), src)

    rng = np.random.default_rng(171)
    rows = []
    count, warm = 400, 24
    for index, size in ((4, SMALL), (16, SMALL), (3, SQUARE)):
        rec = maps[index]
        rings = Previous(rec, size), Ring(rec, size)
        slots = [rng.bytes(rec['pitch']*rec['bayer_fields'][1]) for _ in range(4)]
        samples = [[], []]
        for n in range(count+warm):
            for k in (n % 2, 1-n % 2):
                ring = rings[k]
                start = process_time_ns()
                wall = perf_counter_ns()
                ring.submit(slots[n % 4], n, n, round(n*1_000_000/FPS), lambda: True)
                elapsed = perf_counter_ns()-wall
                cpu = process_time_ns()-start
                if n >= warm:
                    samples[k].append([cpu, elapsed])
                require(ring.pump(len) == ring.length, 'Expected complete acceptance')
            require(rings[0].buffers[n % 8] == rings[1].buffers[n % 8], 'Different bytes')
        row = dict(map=index, identical=count+warm)
        for key, values in zip(('previous', 'current'), samples):
            median, p99 = np.percentile(values, [50, 99], axis=0)/1000
            row[key] = dict(cpu_median_us=round(float(median[0]), 2),
                            wall_median_us=round(float(median[1]), 2),
                            wall_p99_us=round(float(p99[1]), 2))
        rows.append(row)
    return dict(machine=machine(), python=python_version(), numpy=np.__version__,
                warmup=warm, samples=count, seed=171, rows=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bench', action='store_true', help='also time host submissions')
    args = parser.parse_args()
    maps = json.loads(DISPATCH.read_text())['liveview']['rows']
    result = dict(camera_tested=False, watts=None, thermal_stop_seconds=None,
                  simulations=[workload(i, maps[i]) for i in (4, 16, 3)])
    if args.bench:
        result['benchmark'] = benchmark(maps)
    print(json.dumps(result, indent=2))
