"""Two IIIx 24p requests in one synthetic Live View context, without a flag reset."""
from copy import deepcopy

from . import finish
from .contents import Close
from .imaging import EXIT, STACK, TEMP
from .liveview import map_objects
from .movie import CONTEXT, EVENT, MAPS, log_context
from .reader import require
from .recording import (CURRENT, FLAGS, LOOKUP, MOVIE, PENDING, SECOND, SP, enter_movie,
                        live_view, message, update)
from .standby import enable_return, return_pending

CHANGE = CONTEXT+1888
ACTIVE = 0x550852e0
READY = MAPS+20480+1608
PHASE = CONTEXT+32768+3722


def copy_test(t):
    return deepcopy(t, {id(t.v): t.v})


def settle(t, *, outstanding=0):
    """Two visits to the event loop tail, after the omitted batch services."""
    t.r[0], t.r[13:15] = CONTEXT, [STACK+0x9000, EXIT]
    t.run(0x5344d0c8, (0x5344d188,))
    require(t.read(t.r[11]-104, 4) == CHANGE and t.r[5] == 0, 'Change pointer')
    rows = []
    for i in range(3):
        rows.append([t.read(CHANGE, 2), t.read(FLAGS, 4)])
        if i < 2:
            t.run(0x5344d440, (0x5344d478,))
    require(outstanding in (0, 64) and rows == [[1, 512 | outstanding],
            [2, 512 | outstanding], [0, outstanding]], 'Unexpected change sequence')
    # Next mode check with neither command pending. Observe and omit the callbacks.
    t.run(0x53446074, (0x53446078,))
    pc, callbacks = 0x5344607c, []
    while True:
        stop = t.run(pc, (0x53446228, 0x53446244, 0x534461e0, 0x534460a4))
        if stop == 0x534460a4:
            break
        callbacks.append(t.r[1])
        pc = stop+4
    require(callbacks == ([0x4010006, 0x401001e] if t.read(MOVIE, 1) else [0x4010007]),
            'Mode callbacks')
    return rows


def tick(t):
    """A supplied type-4 event after configuration. Stop at external calls."""
    returns = {0x53451b30, 0x536bca48, 0x53440214, 0x53446cdc, 0x5383132c,
               0x53442a28, 0x5344160c, 0x53441688, 0x5364c504, 0x53456c4c, 0x534494bc}
    t.r[:3], t.r[13:15] = [CONTEXT, EVENT+0xff0, 1], [SP, EXIT]
    pc = 0x5344ce24
    events = []
    while True:
        stop = t.run(pc, (*returns, 0x5344c75c, 0x5344cb20, EXIT))
        if stop == EXIT:
            return events
        if stop in (0x5344c75c, 0x5344cb20):
            events.append(hex(t.r[1]))
            pc = stop+4  # Observe the callback argument. Do not call it.
            continue
        if stop == 0x536bca48:
            require(t.r[0], 'Failed movie assertion')
        if stop == 0x53446cdc:
            events.append('timing')
        if stop == 0x5383132c:
            events.append(hex(t.read(t.r[1], 4)))
        t.r[0], pc = 0, t.r[14]


def configure_clip(t, maps, *, pause=None):
    """Pause only at supplied service boundaries in the delay experiment."""
    require(enter_movie(t) == 1 and t.read(CURRENT, 4) == 1
            and t.read(LOOKUP, 4) == maps[3], 'Expected map 3')
    phases = settle(t)
    require(message(t, 0x190006) and not update(t), 'Start gate')
    if pause:
        pause('start_reply')
    message(t, 0x4010029)
    require(not update(t), 'Missing movie event')
    if pause:
        pause('movie_event')
    t.write(EVENT+1334, 1, 1)
    packets, group = send_config(t, pause)
    return phases, packets, group


def send_config(t, pause=None):
    """Repeat the eligible update with the same supplied configuration replies."""
    packets = update(t)
    require(len(packets) == 1, 'First configuration')
    if pause:
        pause('config_reply')
    reply = TEMP+0x43020
    t.write(reply, 8, 1)
    message(t, 0x4010022, reply)
    require(not update(t) and not update(t) and t.read(PHASE, 1) == 1, 'Setup phase')
    if pause:
        pause('ready')
    # Independent conditions from the earlier replay, after both gates.
    t.write(MAPS+45056+1764, 1, 0)
    t.write(READY, 1, 1)
    packets.extend(update(t))
    require([p['message'] for p in packets] == ['0x4b441002', '0x4b441003']
            and packets[0] == dict(packets[1], message='0x4b441002'), 'Config pair')
    group = finish.start_service(t)
    if pause:
        pause('active_reply')
    return packets, group


def start_clip(t, maps):
    phases, packets, group = configure_clip(t, maps)
    message(t, 0x4010024, 0)
    require(not update(t) and t.read(ACTIVE, 1) and not t.read(FLAGS, 4), 'Start reply')
    events = tick(t)
    require(events == ['0x4010008', 'timing', '0x4bc41001'], 'Active movie event')
    return dict(mode=phases, group=group, messages=[p['message'] for p in packets],
                config=packets[-1]['config'], rate_code=t.read(SECOND+18, 1), active=events)


def prepare(t, fixed):
    initial, obj, maps = live_view(t, fixed)
    enable_return(t)
    t.allowed += [(0x5344d0c8, 0x5344d188), (0x5344d440, 0x5344d478),
                  (0x534461ac, 0x534461f4)]
    # Both local statics already initialised. Supply a non-null observer object.
    t.write(0x550852a4, 4, 1)
    t.write(CONTEXT+100, 4, TEMP+0x42000)
    t.write(TEMP+0x42000, 4, TEMP+0x42100)
    return initial, obj, maps


def controls(t):
    """Counterexamples use independent RAM copies, never the next clip's state."""
    early = bool(message(copy_test(t), 0x190004))
    delayed = copy_test(t)
    message(delayed, 0x4010027)
    last_only = tick(delayed)
    before = delayed.read(FLAGS, 4)
    message(delayed, 0x4010026)
    reversed_pair = tick(delayed)
    # A duplicate or old pair is indistinguishable at these branches.
    stale = copy_test(t)
    message(stale, 0x4010026)
    message(stale, 0x4010027)
    stale_pair = tick(stale)
    # The previous reply argument of 1 alone sets both finish bits on the next tick.
    other = copy_test(t)
    message(other, 0x4010024, 1)
    tick(other)
    return dict(return_accepted_while_active=early, last_only=last_only,
                last_only_flags=before, reversed_pair=reversed_pair, stale_pair=stale_pair,
                duplicate_argument_one_flags=other.read(FLAGS, 4),
                media_before_stop=t.read(finish.SERVICE+1447, 1))


def delayed_controls(t):
    service = finish.SERVICE
    gates = []
    for offset, size in ((1252, 4), (1448, 4), (1658, 1)):
        delayed = copy_test(t)
        delayed.write(service+offset, size, 1)
        gates.append(dict(offset=offset, **finish.finish_gate(delayed, 1)))
    first = copy_test(t)
    for _ in range(4):
        require(tick(first) == [] and first.read(FLAGS, 4) == 128, 'Premature end')
    cases = {}
    for label, status in (('first_missing', (None, 0, 0)), ('close_missing', (0, None, 0)),
                          ('last_missing', (0, 0, None)), ('service_missing', (0, 0, 0)),
                          ('close_status_one', (0, 1, 0)), ('alternate_dispatch', (0, 0, 0))):
        trial = copy_test(t)
        if label == 'alternate_dispatch':
            trial.write(finish.MEDIA+4568, 1, 1)
        row = finish.finalise(trial, status, suppress=label == 'service_missing')
        if row['resumed']:
            finish.notice(trial, False)
        row['callbacks'] = tick(trial)
        row['active'] = trial.read(ACTIVE, 1)
        cases[label] = row
    return dict(drain_gates=gates, first_only_ticks=4, cases=cases)


def begin_stop(t):
    request = finish.request(t)
    require(finish.boundary(t, 2, seed=True) is None, 'Premature group completion')
    wake = finish.boundary(t, 1)
    require(finish.finish_gate(t, wake)['ready'], 'Service drain')
    first = finish.notice(t, True)
    require(tick(t) == [] and t.read(FLAGS, 4) == 128 and t.read(ACTIVE, 1),
            'First reply ended movie')
    return request, first


def restore(t, initial, obj):
    """Supply the next ordinary event, as in the original two-clip control."""
    require(message(t, 0x190004), 'Mode return')
    t.write(EVENT+1334, 1, 0)  # External non-movie event.
    return_pending(t, initial)
    phases = settle(t)
    require(t.read(CURRENT, 4) == initial and t.read(LOOKUP, 4) == obj
            and not t.read(MOVIE, 1) and not t.read(PENDING, 1)
            and not message(t, 0x190006), 'Return to view')
    return phases


def cycle(t, fixed=None, *, faults=False):
    initial, obj, maps = prepare(t, fixed)
    finish.prepare_service(t)
    report = dict(view=[initial, maps.index(obj)], clips=[])
    for i in range(2):
        require(not update(t) and not t.read(MOVIE, 1) and not t.read(FLAGS, 4)
                and not t.read(CHANGE, 2) and not t.read(ACTIVE, 1)
                and not t.read(PENDING, 1), 'Idle configuration')
        clip = start_clip(t, maps)
        if faults and not i:
            report['controls'] = controls(t)
        clip['stop_request'], clip['first'] = begin_stop(t)
        if faults and not i:
            report['delays'] = delayed_controls(t)
        close = Close(file_id=17+i)
        clip['media'] = finish.finalise(t, (None, None, None), close=close)
        require(close.observed == dict(lower_call=True, count=0, status=0, event='0x10002')
                and close.first_status == close.info_status == 0 and clip['media']['resumed']
                and clip['media']['inner_return'] == 1,
                'Unconfirmed close')
        clip['last'] = finish.notice(t, False)
        clip['stopped'] = tick(t)
        require(clip['stopped'] == ['0x4010009'] and not t.read(ACTIVE, 1)
                and not t.read(FLAGS, 4) and not t.read(PHASE, 1), 'Stop callback')
        clip['return'] = restore(t, initial, obj)
        report['clips'].append(clip)
    require(report['clips'][0] == report['clips'][1], 'Restart differs')
    return report


def restart(u, v):
    default = cycle(map_objects(u)[0], faults=True)
    log = cycle(log_context(u, v))
    require(log['clips'] == default['clips'], 'GR-Log v2 restart differs')
    return dict(camera_tested=False, actual_files_closed=None, measured_latency_ms=None,
                ordinary=default, log_v2_clips_match=True,
                fixed=[cycle(map_objects(u)[0], k) for k in (5, 4)])
