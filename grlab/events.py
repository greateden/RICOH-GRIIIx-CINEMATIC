"""IIIx Live View event production, return filtering and the late start reply in RAM."""
from . import finish, reply
from .imaging import EXIT, TEMP
from .liveview import map_objects
from .movie import CONTEXT, DEBUG, EVENT, SIZE, SYSTEM
from .reader import require
from .recording import (CURRENT, FLAGS, LOOKUP, MOVIE, PENDING, apply_event, consume_pending,
                        enter_movie, message, update)
from .restart import ACTIVE, CHANGE, PHASE, copy_test, prepare, send_config, settle, tick
from .standby import propose_return

MANAGER = TEMP+0x300000
BATCH = MANAGER+64
SERVICES = MANAGER+128
SLOTS = MANAGER+256
OBJECTS = (EVENT, *(MANAGER+i*4096 for i in range(1, 8)))


def install(t):
    """Supply eight objects and replay the constructor fields around the movie byte."""
    t.allowed += [(0x5345d1a4, 0x5345d1e4), (0x5345d22c, 0x5345d624),
                  (0x5344a8d8, 0x5344a9e8), (0x5344af24, 0x5344af74),
                  (0x53447184, 0x53447228), (0x534472e0, 0x53447334),
                  (0x53458bc0, 0x53458d4c), (0x53458d7c, 0x53458f38),
                  (0x53458820, 0x53458acc), (0x53459000, 0x53459104),
                  (0x53459290, 0x53459868), (0x534598b4, 0x53459930),
                  (0x5344abd4, 0x5344abf0), (0x5344adc0, 0x5344ade0),
                  (0x5344ae0c, 0x5344ae3c), (0x5344ae5c, 0x5344ae78),
                  (0x5344aff8, 0x5344b050), (0x5344bdcc, 0x5344bed8),
                  (0x5344bf8c, 0x5344bf94), (0x5344bfd8, 0x5344bfec),
                  (0x5366868c, 0x536686b8), (0x53446a8c, 0x53446af0),
                  (0x53459c00, 0x53459f80), (0x5344b3d8, 0x5344b60c),
                  (0x5344b7a0, 0x5344b7b0),
                  (0x5344cf70, 0x5344cf9c)]
    t.areas.append((MANAGER, bytearray(0x8000)))
    t.write(CONTEXT+2724, 4, MANAGER)
    for offset, value in ((4, DEBUG), (8, TEMP+0x44000), (12, SLOTS), (16, SIZE)):
        t.write(SERVICES+offset, 4, value)
    for n in range(3):
        frame = TEMP+0x400000+n*0x80000
        t.areas.append((frame+462848+2523, bytearray(46)))
        t.write(SLOTS+404+4*n, 4, frame)
    with finish.task(t, 1, MANAGER):
        t.run(0x5345d1a4)
        pc = 0x5345d49c
        for obj in OBJECTS:
            t.run(pc, (0x536b2880,))
            require(t.r[0] == 3180, 'Event extent')
            t.r[0] = obj
            t.run(t.r[14], (0x53458198,))
            with finish.task(t, 2):
                t.r[4], t.r[11] = obj, t.r[13]
                t.run(0x53458820, (0x53458acc,))
                require(t.read(obj+1332, 4) == 256 and not t.read(obj+1352, 1),
                        'Initial event flags')
            t.run(t.r[14], (0x536bca48,))
            require(t.r[0], 'Missing event object')
            pc = t.r[14]
        t.run(pc)


def run(t, pc, end, *, node=None):
    """Supply object lookups, slot indices, omitted settings and list storage."""
    returns = {0x53647614: SERVICES, 0x53457fcc: SERVICES, 0x53668f84: SERVICES,
               0x53657728: SYSTEM, 0x53664a34: TEMP, 0x5366c0dc: 0, 0x5366c588: 0,
               0x536697d8: 0, 0x53669904: 0, 0x53669d48: 0, 0x53669ee0: 0,
               0x53669e84: 0, 0x53441044: 0, 0x534384ac: 0, 0x536b28bc: 0,
               0x5366c118: 0}
    while True:
        stop = t.run(pc, (*returns, 0x536bca48, 0x536b2880, 0x53437f34, 0x5344a990, end))
        if stop == end:
            return
        if stop == 0x5344a990:
            require(t.r[1] == 0x401001b, 'Unexpected display callback')
            pc = stop+4
            continue
        if stop == 0x536bca48:
            require(t.r[0], 'Event assertion')
        elif stop == 0x536b2880:
            require(node is not None and t.r[0] == 12, 'Event list node')
            t.r[0], node = node, None
        elif stop == 0x53437f34:
            require(t.r[0] == SLOTS, 'Event slot manager')
            t.r[0] = OBJECTS.index(t.r[4])
        else:
            t.r[0] = returns[stop]
        pc = t.r[14]


def publish(t, obj):
    """Extend the selector change at the point where apply_pending stopped."""
    require(t.r[4] == obj and t.r[6] == CONTEXT, 'Change event')
    run(t, 0x5344a8d8, 0x53447184)
    fifth = t.read(t.r[13], 4)
    with finish.task(t, 3, *t.r[:4]):
        t.write(t.r[13], 4, fifth)
        run(t, 0x53447184, 0x53447228)
    require(t.read(obj+1334, 1) == t.read(MANAGER+48, 1) == t.read(MOVIE, 1)
            and t.read(obj+8, 4) == t.read(MANAGER+40, 4)
            and t.read(obj+1392, 4) == t.read(MANAGER+52, 4), 'Event template')
    # Omit view setup and synchronisation. Follow the later +1333 branch.
    require(t.r[4] == obj and t.r[6] == CONTEXT, 'Event setup caller')
    t.run(0x5344abd4, (0x5345ce08,))
    t.run(0x5344ae0c, (0x53443ba0,))
    t.run(0x5344ae5c, (0x5344ae9c, 0x5344ae74))


def append(t, index):
    with finish.task(t, 1, MANAGER, 0):
        run(t, 0x5345d3bc, EXIT, node=MANAGER+1024+index*12)
        obj = t.r[0]
        require(obj in OBJECTS and t.read(obj+4, 1) == 1, 'New event')
        return obj


def collect(t):
    with finish.task(t, 1, MANAGER, BATCH):
        t.run(0x5345d22c)
        count = t.r[0]
        require(count <= 7 and not t.read(BATCH+4*count, 4), 'Event list')
        return [t.read(BATCH+4*i, 4) for i in range(count)]


def advance(t, count):
    with finish.task(t, 1, CONTEXT, BATCH, count):
        run(t, 0x53446a8c, EXIT)


def stage(t, obj):
    step = t.read(obj+76, 4)
    require(step < 16, 'Event stage')
    return t.read(obj+12+4*step, 4)


def start(u):
    t = map_objects(u)[0]
    initial, _, maps = prepare(t, None)
    finish.prepare_service(t)
    install(t)
    require(initial == 6 and t.read(LOOKUP, 4) == maps[4] and not update(t)
            and not t.read(FLAGS, 4) and not t.read(ACTIVE, 1), 'Ordinary preview')
    require(append(t, 0) == EVENT and collect(t) == [EVENT], 'Initial event')
    require(enter_movie(t) == 1 and t.read(LOOKUP, 4) == maps[3], 'Movie selector')
    publish(t, EVENT)
    settle(t)
    require(message(t, 0x190006), 'Record request')
    message(t, 0x4010029)
    stages = [stage(t, EVENT)]
    for _ in range(2):
        advance(t, 1)
        stages.append(stage(t, EVENT))
    require(stages[-1] & 4 and t.read(EVENT+112, 4), 'No eligible movie event')
    packets, group = send_config(t)
    require(len(packets) == 2 and group == 12, 'Start configuration')
    return t, maps, stages


def filter_batch(t, count):
    """Run the marking loop before UpdateMovieSequence, including the mode-change call."""
    with finish.task(t, 1, CONTEXT, BATCH, count):
        t.run(0x5344aff8, (0x536ad1fc,))
        t.r[8] = CHANGE
        t.write(t.r[11]-56, 4, CONTEXT+36864)
        pc = 0x5344b3d8
        while True:
            stop = t.run(pc, (0x5344a5f8, 0x53442c20, 0x53443f80, 0x5343f864,
                              0x53444f30, 0x53443ccc, EXIT))
            if stop == EXIT:
                return
            if stop == 0x5344a5f8 and t.read(CHANGE, 2) == 1:
                obj = t.r[1]
                with finish.task(t, 2):
                    apply_event(t, obj)
                    publish(t, obj)
            t.r[0], pc = 0, t.r[14]


def select_event(t, count):
    """Supply success at the downstream consumer only if an event reaches it."""
    with finish.task(t, 1):
        t.r[6], t.r[9], t.r[11] = count, CONTEXT, t.r[13]
        t.write(t.r[11]-64, 4, BATCH)
        t.write(t.r[11]-68, 4, 0)
        pc = 0x5344bdcc
        selected = []
        while t.run(pc, (0x5344b8ac, 0x5344bed8)) != 0x5344bed8:
            selected.append(t.r[2])
            t.r[0], pc = 1, t.r[14]
        return selected


def state(t, maps):
    return dict(selector=t.read(CURRENT, 4), map_id=maps.index(t.read(LOOKUP, 4)),
                movie=t.read(MOVIE, 1), flags=t.read(FLAGS, 4), pending=t.read(PENDING, 1),
                change=t.read(CHANGE, 2), phase=t.read(PHASE, 1), active=t.read(ACTIVE, 1),
                reply_latched=t.read(reply.REPLY, 1))


def ordered_return(t, maps, held):
    """Mark before consuming the pending selector, then delay the reply until settled."""
    if held:
        require(select_event(t, 1) == [EVENT], 'Earlier downstream selection')
    status = t.read(EVENT+4, 1)
    propose_return(t, 6)
    filter_batch(t, 1)
    marked = t.read(EVENT+1352, 1)
    require(not update(t, BATCH, 1) and not select_event(t, 1), 'Marked event selected')
    advance(t, 1)
    terminal = stage(t, EVENT)
    consume_pending(t)
    changing = append(t, 1)
    batch = collect(t)
    require(batch[-1] == changing, 'Missing change event')
    movie_before = t.read(changing+1334, 1)
    filter_batch(t, len(batch))
    movie_after = t.read(changing+1334, 1)
    require(not update(t, BATCH, len(batch)), 'Unexpected change send')
    advance(t, len(batch))
    settle(t, outstanding=64)
    remaining = collect(t)
    require(remaining == ([EVENT] if held else []), 'Unexpected retained object')
    retained_movie = t.read(EVENT+1334, 1) if held else None
    reply.deliver(t)
    require(not update(t, BATCH, len(remaining)), 'Late send')
    after = state(t, maps)
    ordinary = append(t, 2)
    batch = collect(t)
    filter_batch(t, len(batch))
    require(t.read(ordinary+1334, 1) == 0 and not t.read(ordinary+1352, 1), 'New view')
    advance(t, len(batch))
    require(not update(t, BATCH, len(batch)) and after == state(t, maps), 'Ordinary update')
    require(select_event(t, len(batch)) == [ordinary], 'Ordinary selection')
    prior = t.read(EVENT+4, 1)
    advance(t, len(batch))
    return dict(initial_state=status, marked=marked, terminal=hex(terminal),
                change_movie_bytes=[movie_before, movie_after], retained_movie=retained_movie,
                after_reply=after, reused_old_object=ordinary == EVENT,
                first_slot_after_selection=prior, first_slot_after_tail=t.read(EVENT+4, 1),
                first_slot_listed=EVENT in collect(t))


def mixed_batch(t, maps, flag):
    """Counterfactual: consume the proposal without the preceding marking pass."""
    propose_return(t, 6)
    consume_pending(t)
    current = append(t, 1)
    require(collect(t) == [EVENT, current], 'Ordered pair')
    if flag:
        t.write(CONTEXT+2784, 1, 1)  # Sensitivity control only.
    before = t.read(CONTEXT+2784, 1)
    filter_batch(t, 2)
    pair = [[t.read(obj+off, 1) for off in (1334, 1352)] for obj in (EVENT, current)]
    reply.deliver(t)
    require(not update(t, BATCH, 2), 'Unexpected mixed send')
    active = t.read(ACTIVE, 1)
    advance(t, 2)
    settle(t, outstanding=0 if active else 64)
    return dict(before_2784=before, after_2784=t.read(CONTEXT+2784, 1),
                movie_and_mark=pair, settled=state(t, maps))


def events(u):
    base, maps, stages = start(u)
    controls = []
    for result in (1, 0):
        t = copy_test(base)
        send = reply.send(t, result)
        require(message(t, 0x190004) and t.read(FLAGS, 4) == 66, 'Return request')
        if result:
            waiting = copy_test(t)
        received = reply.deliver(t)
        require(not update(t, BATCH, 1), 'Further configuration')
        controls.append(dict(send=send, delivered=received, before_proposal=state(t, maps),
                             next_tick=tick(t), next_flags=t.read(FLAGS, 4)))
    missing = copy_test(waiting)
    require(not update(missing, BATCH, 1), 'Send without delivery')
    changed = copy_test(waiting)
    changed.write(reply.RATE+4, 4, 12345)  # Change the pointee after preparing the envelope.
    marked = [ordered_return(copy_test(waiting), maps, held) for held in (False, True)]
    for held in (False, True):
        trial = copy_test(waiting)
        trial.write(CONTEXT+2784, 1, 1)
        require(ordered_return(trial, maps, held) == marked[held], 'Earlier mark changed')
    return dict(camera_tested=False, rtos_executed=False, queue_order_measured=False,
                cancellation_acknowledgement=None, new_record_command=False,
                movie_stages=list(map(hex, stages)), without_delivery=state(missing, maps),
                replies=controls, changed_rate_at_delivery=reply.deliver(changed)['rate'],
                marked_before_change=marked, prior_mark_matches_with_2784_set=True,
                change_without_prior_mark=[
                    mixed_batch(copy_test(waiting), maps, flag) for flag in (False, True)])
