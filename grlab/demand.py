"""Host-only, event-driven recording. The camera's safety controls remain external."""
import argparse
import json

from .capture import DISPATCH
from .continuity import SMALL, SQUARE, Trial, schedule
from .feasibility import FPS
from .reader import require
from .spool import NOMINAL, SYNTHETIC, Receipt, Ring, record_size


class Session:
    """Single host event loop. No device commands, polling or warning override.

    Callers must obtain the ticket association and success independently.
    The replayed numeric messages alone cannot establish either condition.
    """
    FINISH = (0x4010026, 0x74002, 0x10002, 0x1000c, 0x4010027, 0x4010009)

    def __init__(self, *, rate=NOMINAL, route=(1, 3)):
        # The three preview routes are explicit retention controls only.
        require(route in ((1, 3), (6, 4), (38, 4), (36, 16))
                and all(type(n) is int for n in route), 'Unknown route')
        self.route = route
        self.rate = rate
        self.state = 'view'
        self.ticket = 0
        self.ring = None
        self.pending = ()
        self.fault = None
        self.busy = False
        self.expected = None
        self.output_ok = False

    def matches(self, ticket):
        return type(ticket) is int and ticket == self.ticket

    def press(self):
        """Only an explicit press in ordinary view may begin a new clip."""
        if self.state != 'view' or self.busy:
            return None
        self.ticket += 1
        self.state = 'starting'
        self.expected = None
        self.output_ok = False
        return self.ticket

    def ready(self, ticket, selector, rec):
        if self.state != 'starting' or not self.matches(ticket) or self.busy:
            return False
        self.busy = True
        try:
            require(type(selector) is int and type(rec['index']) is int
                    and (selector, rec['index']) == self.route,
                    'Unexpected readout')
            ring = Ring(rec, SQUARE if rec['index'] == 3 else SMALL, rate=self.rate)
            if self.state != 'starting':
                return False  # Cancellation or warning during preparation.
            self.ring = ring
            self.state = 'recording'
            return True
        except BaseException:
            self.stop(ticket)
            raise
        finally:
            self.busy = False

    def frame(self, ticket, *args, **kwargs):
        """Never read an idle, cancelled or stale buffer. Do not renumber a gap."""
        if self.state != 'recording' or not self.matches(ticket):
            return False
        if self.busy:
            # A lost final exposure has no later counter gap to reveal it.
            self.inhibit('overlapping acquisition')
            return False
        self.busy = True
        try:
            self.ring.submit(*args, **kwargs)
        except BaseException:
            if self.state == 'recording':
                self.fault = 'incomplete acquisition'
                self.stop(ticket)
            raise
        finally:
            self.busy = False
        return True

    def stop(self, ticket):
        """Normal stop. Release spare records immediately, even during backpressure."""
        if not self.matches(ticket) or self.state not in ('starting', 'recording'):
            return False
        self.pending = ('cancelled',) if self.state == 'starting' else self.FINISH
        if self.ring is not None:
            self.ring.retire()
            self.expected = self.ring.expected
        self.state = 'draining' if self.ring and self.ring.queued else 'returning'
        if self.state == 'returning':
            self.ring = None
            if self.fault:
                self.inhibit(self.fault)
        return True

    def inhibit(self, reason):
        """Latch any device warning or uncertain write. Never delay a stock shutdown."""
        if self.state != 'blocked':
            self.fault = reason
            self.state = 'blocked'
            if self.ring is not None:
                self.ring.retire()
                if not self.ring.queued:
                    self.ring = None

    def timeout(self, ticket):
        """An external deadline expired. There is no idle timer or automatic retry."""
        if not self.matches(ticket) or self.state in ('view', 'blocked'):
            return False
        self.inhibit('timeout')
        return True

    def writable(self, ticket, write):
        """One attempt per external readiness event. No retry after an ambiguous error."""
        if (self.state not in ('recording', 'draining') or not self.matches(ticket)
                or self.busy or not self.ring.queued):
            return 0
        self.busy = True
        try:
            n = self.ring.pump(write)
        except BaseException:
            self.inhibit('writer')
            raise
        finally:
            self.busy = False
        if self.state in ('draining', 'blocked') and not self.ring.queued:
            self.ring = None
            if self.state == 'draining':
                if self.fault:
                    self.inhibit(self.fault)
                else:
                    self.state = 'returning'
        return n

    def completion(self, ticket, event, *, success):
        """External evidence for this clip, including explicit close status."""
        if not self.matches(ticket) or self.state in ('view', 'blocked'):
            return False
        if (self.state != 'returning' or self.busy or success is not True or not self.pending
                or type(event) is not type(self.pending[0]) or event != self.pending[0]):
            self.inhibit('unconfirmed or out-of-order completion')
            return False
        self.pending = self.pending[1:]
        return True

    def output_closed(self, ticket, *, flushed, closed, receipt):
        """Independent host output check, separate from the three media replies."""
        if not self.matches(ticket) or self.state in ('view', 'blocked'):
            return False
        if (self.state != 'returning' or self.busy or self.output_ok
                or flushed is not True or closed is not True
                or type(receipt) is not Receipt or receipt != self.expected):
            self.inhibit('unconfirmed output')
            return False
        self.output_ok = True
        return True

    def view_confirmed(self, ticket, *, selector, map_id, change, flags, safe,
                       movie=None, pending=None, phase=None, active=None, movie_event=None,
                       start_quiet=None, resources_released=None):
        """Require separate evidence of start quiescence and resource release."""
        if not self.matches(ticket):
            return False
        if safe is not True:
            self.inhibit('unconfirmed safety')
            return False
        # A late active reply can clear the record bit even on selector 6.
        if self.state == 'returning' and not self.pending and type(active) is int and active:
            self.inhibit('active after completion')
            return False
        fields = selector, map_id, change, flags, movie, pending, phase, active, movie_event
        if (self.state != 'returning' or self.busy or self.pending or start_quiet is not True
                or resources_released is not True or (self.expected is not None and not self.output_ok)
                or not all(type(x) is int for x in fields)
                or fields != (6, 4, 0, 0, 0, 0, 0, 0, 0)):
            return False
        self.state = 'view'
        return True


def confirm_simulated_stop(session, ticket):
    """Positive control only. These are supplied events, never measured replies."""
    require(session.output_closed(ticket, flushed=True, closed=True, receipt=session.expected),
            'Simulated output')
    for event in Session.FINISH:
        require(session.completion(ticket, event, success=True), 'Finish event')
    return session.view_confirmed(ticket, selector=6, map_id=4, change=0, flags=0, safe=True,
                                  movie=0, pending=0, phase=0, active=0, movie_event=0,
                                  start_quiet=True, resources_released=True)


def workload(index, rec):
    """Separate the ordinary preview cost from the optional host recorder."""
    from .spool import verify
    size = SQUARE if index == 3 else SMALL
    trial = Trial(size=size)
    stats, events = schedule(trial)
    length = record_size(*size)
    slots = [bytearray(rec['pitch']*rec['bayer_fields'][1]) for _ in range(4)]
    selector = {4: 38, 16: 36, 3: 1}[index]
    s = Session(rate=SYNTHETIC, route=(selector, index))
    idle = 60*FPS
    for _ in range(idle):
        require(not s.frame(0) and s.ring is None, 'Idle access')
    ticket = s.press()
    require(s.ring is None and not s.frame(ticket), 'Early access')
    require(s.ready(ticket, selector, rec), 'Start')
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
    require(done == len(events) and s.ring is None and confirm_simulated_stop(s, ticket), 'Return')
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
