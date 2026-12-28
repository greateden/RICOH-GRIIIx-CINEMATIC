"""IIIx 1.71 start, drain and close counterexamples in isolated RAM contexts."""
from itertools import product

from . import finish, pool
from .contents import Close
from .liveview import map_objects
from .reader import require
from .recording import FLAGS, message, update
from .restart import ACTIVE, begin_stop, configure_clip, copy_test, prepare, start_clip, tick


def delayed_start(base, maps, request_at):
    """Supply the movie events before servicing any pending return request."""
    t = copy_test(base)
    stages = []

    def pause(stage):
        stages.append(stage)
        if stage == request_at:
            require(message(t, 0x190004) and t.read(FLAGS, 4) == 66, 'Return during start')
        for _ in range(12):
            require(not update(t) and not t.read(ACTIVE, 1), 'Premature movie activity')

    _, packets, group = configure_clip(t, maps, pause=pause)
    require(group == 12 and (request_at is None or request_at in stages), 'Start control')
    message(t, 0x4010024, 0)
    require(not update(t), 'Duplicate send')
    return dict(return_requested_at=request_at, sends=len(packets),
                active=t.read(ACTIVE, 1), flags=t.read(FLAGS, 4), events=tick(t))


def group(active, remaining, result):
    t = copy_test(active)
    finish.request(t)
    calls = []

    def midway(trial):
        calls.append(trial.read(finish.SERVICE+1284, 4))
        return result  # No side effects of the omitted helper in this control.

    for i in range(remaining, 0, -1):
        signal = finish.boundary(t, i, seed=i == remaining, midway=midway)
        require(signal == (1 if i == 1 else None), 'Unexpected group end')
    require(t.read(finish.SERVICE+1284, 4) == 12, 'Incomplete group')
    return dict(remaining=remaining, helper_at=calls, signal=signal,
                ready=finish.finish_gate(t, signal)['ready'])


def allocation(active, fail, *, service_error=None):
    """Stop on the first rejected store. No assumption about real allocator failure."""
    t = copy_test(active)
    finish.request(t)
    t.allowed += [(0x534fdf6c, 0x534fdfbc), (0x534ffdcc, 0x534ffe0c),
                  (0x536ba6d4, 0x536ba714), (0x536b2880, 0x536b28bc),
                  (0x536af4f0, 0x536af500)]
    requests = []
    if service_error is None:
        # Original control with a supplied slot and synthetic method.
        allocator = finish.SERVICE+0x9000
        table, method = allocator+16, allocator+32
        t.areas += [(pool.SLOT, bytearray(4)), (allocator, bytearray(28))]
        t.write(pool.SLOT, 4, allocator)
        t.write(allocator, 4, table)
        t.write(table+8, 4, method)
    else:
        # Separate control. Reuse the constructor, registration and real method.
        allocator, method = pool.OBJECT, pool.METHOD
        require(t.read(pool.SLOT, 4) == allocator, 'Expected registered pool')
    sizes = []
    observed = {}

    def midway(trial):
        pc = 0x534fdf6c
        while True:
            try:
                trial.run(pc, (0x536b2880,))
            except ValueError as error:
                # Re-raise unrelated faults, including a range or instruction error.
                require(str(error) == ('Unexpected store 0x0' if fail == 1
                                       else 'Unexpected store 0x10'), 'Unexpected failure')
                observed.update(pc=hex(trial.r[15]-8), rejected=str(error))
                raise
            sizes.append(trial.r[0])
            require(sizes in ([12], [12, 108]), 'Unexpected allocation request')
            pc = trial.r[14]
            trial.run(0x536b2880, (0x536af4f0,))
            require(trial.r[0] == 2, 'Allocation selector')
            trial.run(0x536af4f0, (method,))
            require(trial.r[:2] == [allocator, sizes[-1]] and trial.r[14] == pc,
                    'Allocation dispatch or return changed')
            if service_error is not None:
                result = service_error if len(sizes) == fail else 0
                requests.append(pool.request(trial, sizes[-1], result, pool.BLOCKS[len(requests)]))
            elif len(sizes) == fail:
                trial.r[0] = 0
            else:
                # Give the first object precisely its requested extent.
                trial.r[0] = finish.SERVICE+0x8000
                trial.areas.append((trial.r[0], bytearray(sizes[-1])))

    try:
        finish.boundary(t, 7, seed=True, midway=midway)
    except ValueError:
        if not observed:
            raise
    require(observed and len(sizes) == fail, 'Unexpected allocation path')
    if service_error is not None:
        require(len(requests) == fail and requests[-1]['returned_null'], 'Pool failure')
        observed['requests'] = requests
    return dict(null_request=fail, sizes=sizes, selector=2, method_offset=8,
                direct_return=True, **observed)


def pool_cases(u):
    """Replace the synthetic allocator control with a conditional RTOS return."""
    base = map_objects(u)[0]
    _, _, maps = prepare(base, None)
    finish.prepare_service(base)
    start_clip(base, maps)
    setup = [pool.register(copy_test(base), rc) for rc in (-1, 0)]
    setup.append(pool.register(base, 1))
    pair = copy_test(base)
    successful = pool.pair(pair)
    return dict(camera_tested=False, rtos_executed=False, failure_reachable=None,
                available_bytes=None, method=hex(pool.METHOD), setup=setup,
                successful=successful,
                releases=[pool.release(copy_test(pair), order, rc)
                          for order in ((0, 1), (1, 0)) for rc in (0, -1, 1)],
                damaged=pool.release(copy_test(pair), (1, 0), 0, damaged=True),
                faults=[allocation(base, n, service_error=error)
                        for n in (1, 2) for error in (-1, 1)])


def drain(active):
    """Test each combination of the three gates and then remove only the inputs."""
    rows = []
    for bits in range(8):
        t = copy_test(active)
        finish.request(t)
        signal = finish.boundary(t, 1, seed=True)
        inputs = [(finish.SERVICE+offset, size)
                  for i, (offset, size) in enumerate(((1252, 4), (1448, 4), (1658, 1)))
                  if bits & (1 << i)]
        for ptr, size in inputs:
            require(not t.read(ptr, size), 'Initial drain condition')
            t.write(ptr, size, 1)
        first = finish.finish_gate(t, signal)
        for ptr, size in inputs:
            t.write(ptr, size, 0)
        rows.append(dict(mask=bits, **first, after_clear=finish.finish_gate(t, signal)['ready']))
    return rows


def replies(active):
    t = copy_test(active)
    begin_stop(t)
    rows = []
    for flags in product((False, True), repeat=4):
        first, available, accepted, info = flags
        trial = copy_test(t)
        close = Close(available, accepted, first_accepted=first, info_available=info)
        media = finish.finalise(trial, (None, None, None), close=close)
        require(media['resumed'] and media['requested_replies'] ==
                ['0x74002', '0x10002', '0x1000c'], 'Expected all three dispatchers')
        finish.notice(trial, False)
        rows.append(dict(inputs=list(flags), lower_call=close.observed['lower_call'],
                         statuses=[close.first_status, close.observed['status'], close.info_status],
                         inner=media['inner_return'], callbacks=tick(trial)))
    return rows


def lifecycle(u):
    base = map_objects(u)[0]
    _, _, maps = prepare(base, None)
    finish.prepare_service(base)
    active = copy_test(base)
    start_clip(active, maps)
    stages = (None, 'start_reply', 'movie_event', 'config_reply', 'ready', 'active_reply')
    groups = [group(active, n, 0) for n in range(1, 13)]
    require(groups[6:] == [group(active, n, 1) for n in range(7, 13)], 'Helper return matters')
    return dict(camera_tested=False, allocator_can_return_null=None, file_durability=None,
                extra_ticks_per_gate=12, starts=[delayed_start(base, maps, k) for k in stages],
                groups=groups, omitted_helper_returns_match=True,
                allocation=[allocation(active, n) for n in (1, 2)], drain=drain(active),
                input_order=['first_accepted', 'available', 'accepted', 'info_available'],
                replies=replies(active))
