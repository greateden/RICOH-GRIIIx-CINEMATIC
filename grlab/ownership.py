"""IIIx mid-group work from the helper to a stop with a non-empty service list."""
from copy import deepcopy

from . import finish, pool, restart
from .contents import Close
from .finish import AUX, SERVICE, task
from .imaging import EXIT, TEMP
from .liveview import map_objects
from .reader import require

WORK = SERVICE+1264
SENTINEL = AUX+7552
BUFFER = TEMP+0x330000
DEFAULT = 0x5536d348


def prepare(t):
    pool.register(t, 1)
    pool.prepare_release(t)
    t.allowed += [(0x534fdf6c, 0x534fe1e4), (0x534fe23c, 0x534fe2e4),
                  (0x534fe3e8, 0x534fe400), (0x534fe454, 0x534fe4a4),
                  (0x534ffdcc, 0x534ffebc), (0x534fee78, 0x534fefc4),
                  (0x534f9950, 0x534f9a1c), (0x534ff3ec, 0x534ff4ac),
                  (0x534ffb40, 0x534ffcb8), (0x534ffd60, 0x534ffd74),
                  (0x536ba66c, 0x536ba698), (0x536ba6d4, 0x536ba720),
                  (0x536ba2cc, 0x536ba300), (0x536ba394, 0x536ba540),
                  (0x536ba590, 0x536ba5bc), (0x5360f034, 0x5360f0d8),
                  (0x536b28bc, 0x536b2968), (0x536b85b0, 0x536b85f0),
                  (0x536b8618, 0x536b86bc), (0x536b86bc, 0x536b873c),
                  (0x536b8838, 0x536b8844), (0x5366e144, 0x5366e16c)]
    t.areas += [(DEFAULT, bytearray(8)), (BUFFER, bytearray(384))]
    # Already constructed vector allocator. Supply a circular sentinel and
    # one of the node allocator tables, plus small aligned buffer dimensions.
    for address, value in ((DEFAULT, 0x53d6a930), (DEFAULT+4, 1), (WORK+4, SENTINEL),
                           (WORK+8, SENTINEL+16), (SENTINEL+16, 0x53d6a718),
                           (SENTINEL, SENTINEL), (SENTINEL+4, SENTINEL),
                           (SERVICE+1572, 128), (SERVICE+1576, 256)):
        t.write(address, 4, value)


class Calls:
    """Track the actual request and release callers across one synthetic stop."""

    def __init__(self, failed_request=None):
        self.failed_request = failed_request
        self.sizes = []
        self.live = {}
        self.releases = []

    def run(self, t, pc, end, *, fail=None):
        omitted = (0x536a59fc, 0x536bf2a8, 0x536bf2b4, 0x5366e134, 0x536a5a64)
        methods = {0x536ba40c: 0x536ba394, 0x536ba4a8: 0x536ba3b0, 0x536ba2f4: 0x536ba3b0,
                   0x536b863c: 0x536b85c8, 0x536b8704: 0x536b85b0}
        while True:
            stop = t.run(pc, (end, pool.METHOD, 0x536b0174, 0x536bca48, 0x536a5dc0,
                              0x5313e860, 0x534fe1e4, *omitted, *methods))
            if stop == end:
                return True
            pc = t.r[14]
            if stop in methods:
                require(t.r[3] == methods[stop], 'Container allocator')
                pc, t.r[14] = t.r[3], stop+4
            elif stop == pool.METHOD:
                size = t.r[1]
                block = pool.BLOCKS[0]+256*len(self.sizes)
                rc = int(len(self.sizes)+1 == self.failed_request)
                pool.request(t, size, rc, block)
                self.sizes.append(size)
                if not rc:
                    self.live[block+32] = len(self.sizes)
            elif stop == 0x536b0174:
                pointer = t.r[1]
                require(pointer in self.live and t.r[0] == pool.OBJECT, 'Unknown release')
                number = self.live[pointer]
                pool.to_put(t, stop, pointer-32)
                t.r[0] = int(number == fail)
                t.run(t.r[14], (0x536bd594,))
                require(t.r[14] == 0x536b02a0 and t.r[0] == int(number != fail), 'Release check')
                self.releases.append(number)
                if not t.r[0]:
                    return False  # Keep the failed diagnostic pending.
                del self.live[pointer]
                pc = t.r[14]
            elif stop == 0x536bca48:
                require(t.r[0], 'Work assertion')
            elif stop == 0x536a5dc0:
                require(t.r[1] == 384, 'Buffer size')
                t.r[0] = BUFFER
            elif stop == 0x5313e860:
                t.r[0] //= t.r[1]
            elif stop == 0x534fe1e4:
                # Omit timing arithmetic only. The group size is still read below.
                t.r[0], t.r[4], pc = 0, 24, 0x534fe23c
            elif stop == 0x536a5a64:
                require(t.r[1] == BUFFER, 'Separate buffer return')
                t.r[0] = 0
            else:
                t.r[0] = 0

    def helper(self, t):
        with task(t, 1, SERVICE):
            self.run(t, 0x534fdf6c, EXIT)
            require(t.r[0] == 1 and t.read(WORK+12, 4) == 1, 'Queued work')
            node = t.read(SENTINEL+4, 4)
            work = t.read(node+8, 4)
            require(t.read(SENTINEL, 4) == node and self.live[work] == 1
                    and [self.live[t.read(work+i, 4)] for i in (0, 4, 8)] == [2, 3, 4],
                    'Work children')
            child = t.read(work, 4)
            begin, end = (t.read(child+i, 4) for i in (4, 8))
            self.records = [self.live[t.read(p, 4)] for p in range(begin, end, 4)]
            return t.r[0]


def snapshot(t, calls):
    """Record the queue length independently of the pool and the three gates."""
    listed, block = [], t.read(pool.LIST, 4)
    while block:
        number = calls.live[block+32]
        require(number not in listed, 'Repeated pool entry')
        listed.append(number)
        block = t.read(block+20, 4)
    return dict(queue=t.read(WORK+12, 4), listed=len(listed),
                unconfirmed=len(calls.live), current=calls.live.get(t.read(SERVICE+1252, 4)),
                counts=[t.read(SERVICE+offset, 4) for offset in (1448, 1456)],
                busy=t.read(SERVICE+1658, 1))


def take_work(t, calls, signal):
    """Separate output-side prefix, stopping before the 64-bit counter update."""
    start = len(calls.releases)
    with task(t, 0, SERVICE):
        calls.run(t, 0x534f9950, 0x534f99e0)
        require([calls.live[t.read(SERVICE+i, 4)] for i in (1252, 332, 1436)] == [2, 3, 4],
                'Transferred children')
    return dict(state=snapshot(t, calls), releases=calls.releases[start:],
                gate=finish.finish_gate(t, signal))


def finish_work(t, calls, fail):
    """Run the non-empty branch after the media wait. Do not cross a failed check."""
    start = len(calls.releases)
    with task(t, 0, SERVICE):
        t.run(0x534ff3ec, (0x534ff528,))
        finished = calls.run(t, 0x534ff918, 0x534ff928, fail=fail)
    result = dict(failed_release=fail, attempts=calls.releases[start:], state=snapshot(t, calls),
                  unresolved=sorted(calls.live.values()), reached_notice=finished, callbacks=[])
    if finished:
        require(not fail, 'Passed failed release check')
        finish.notice(t, False)  # Recheck the now empty queue and translate the notice.
        result['callbacks'] = restart.tick(t)
    else:
        require(calls.releases[-1] == fail, 'Unexpected diagnostic')
    return result


def run_stop(t, failed_request=None):
    calls = Calls(failed_request)
    for left in range(7, 0, -1):
        signal = finish.boundary(t, left, seed=left == 7, midway=calls.helper)
        require(signal == (1 if left == 1 else None), 'Unexpected group wake')
    before = snapshot(t, calls)
    result = dict(failed_request=failed_request, request_sizes=calls.sizes,
                  records=calls.records, growth_releases=calls.releases, before_gate=before)
    if failed_request is None:
        result['separate_dequeue'] = take_work(restart.copy_test(t), deepcopy(calls), signal)
    gate = finish.finish_gate(t, signal)
    require(gate['ready'], 'Stop deferred')
    finish.notice(t, True)
    require(not restart.tick(t), 'Premature end')
    require(finish.finalise(t, (None, None, None), close=Close())['resumed'], 'Media wait')
    after = snapshot(t, calls)
    failures = (None,) if failed_request else (None, 2, 1, 4)
    result.update(gate=gate, after_media=after,
                  stop=[finish_work(restart.copy_test(t), deepcopy(calls), fail)
                        for fail in failures])
    return result


def ownership(u):
    t = map_objects(u)[0]
    _, _, maps = restart.prepare(t, None)
    finish.prepare_service(t)
    restart.start_clip(t, maps)
    prepare(t)
    finish.request(t)
    return dict(camera_tested=False, rtos_executed=False, free_bytes=None, reclaimed=None,
                ordinary=run_stop(restart.copy_test(t)), failed_growth=run_stop(t, 6))
