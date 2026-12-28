"""IIIx 1.71 Live View to 24p fragments with synthetic messages and replies."""
from fractions import Fraction

from . import uhd
from .diagnostics import handoff
from .imaging import EXIT, STACK, TEMP, ImageTest
from .limits import cost
from .liveview import hwords, map_objects, mode_check
from .movie import CONTEXT, EVENT, MAPS, STATE, SYSTEM, codec, log_context, run_selection, start, timing
from .precision import precision
from .reader import require
from .stream import Trial, selector, simulate

FLAGS = CONTEXT+1832
MOVIE = CONTEXT+36864+3808
PENDING = MAPS+45056+1765
CURRENT = STATE+2384
PROPOSED = STATE+2388
LOOKUP = MAPS+1644
SP = STACK+0xff00
SECOND = 0x55085318


def message(t, code, argument=0):
    """Command or completion dispatcher. Skip the external queue send."""
    t.r[:3] = CONTEXT, code, argument
    t.r[13:15] = SP, EXIT
    pc = 0x5344c144 if code < 0x4000000 else 0x5343f9e4
    if t.run(pc, (EXIT, 0x5383132c)) != EXIT:
        require(t.read(t.r[1], 4) == 0x43441005, 'Unexpected initial message')
        t.r[0] = 0
        t.run(t.r[14])
    return t.r[0]


def consume_pending(t):
    """Consume the proposal at the end of the batch."""
    t.r[0], t.r[13], t.r[14] = CONTEXT, SP, EXIT
    t.run(0x53449418)
    require(not t.read(PENDING, 1) and t.read(CONTEXT+1888, 2) == 1, 'Change not consumed')


def apply_event(t, event):
    """Follow the next change event to the mode flag."""
    t.r[0:2] = CONTEXT, event
    t.run(0x5344a5f8, (0x53442a28,))
    # Retain the zoom test used by the later event setup at 0x5344a964.
    t.run(0x5344a6a8, (0x5344a6c0,))
    # Skip the display, focus and synchronisation services. Use uncropped mode.
    t.r[5], t.r[10] = CONTEXT+32768, 0
    t.run(0x5344a79c, (0x53446f7c,))
    t.run(0x5344a7f4, (0x5344a8d8,))


def apply_pending(t):
    consume_pending(t)
    apply_event(t, EVENT)


def enter_movie(t, override=None):
    """Request movie mode, queue the selector and consume it on a later event."""
    require(message(t, 0x190003) == 1 and t.read(FLAGS, 4) == 1, 'Mode request')
    return apply_movie(t, override)


def apply_movie(t, override=None):
    """Consume a mode request already checked by the caller."""
    t.r[4] = CONTEXT
    t.run(0x53446074, (0x53446078,))
    t.run(0x5344607c, (0x53445d34,))  # Omit floating-point zoom calculation.
    run_selection(t, 2, t.r[14], 0x53446090)
    before = t.read(CURRENT, 4)
    proposed = t.read(PROPOSED, 4)
    require(t.read(PENDING, 1) and before != proposed, 'Expected a pending change')
    if override is not None:
        # Counterfactual only. The observed request does not do this.
        t.write(PROPOSED, 4, override)
    apply_pending(t)
    require(t.read(MOVIE, 1) == 1 and not t.read(FLAGS, 4) & 1, 'Movie flag')
    return proposed


def switch(t, override):
    require(message(t, 0x190006) == 0, 'Recording request accepted in still Live View')
    proposed = enter_movie(t, override)
    require(message(t, 0x190006) == 1 and t.read(FLAGS, 4) & 64, 'Recording request')
    require(message(t, 0x190006) == 0, 'Duplicate request')
    return proposed


def update(t, batch=EVENT+0xff0, count=1):
    """Run the movie consumer on an event list. The original control supplies one."""
    t.r[:3] = CONTEXT, batch, count
    t.r[13:15] = SP, EXIT
    # Assume other tasks are ready, settings return 24p and the queue accepts.
    returns = {0x53451b30: 0, 0x536bca48: 0, 0x53440214: 0, 0x53657728: SYSTEM,
               0x5354d3bc: 2, 0x5354d444: 0, 0x5383132c: 0, 0x5356b9c0: 0,
               0x5356ba28: 0, 0x5356a1f4: 1, 0x534494bc: 0, 0x53442988: 0,
               0x53456c48: 0}
    if batch != EVENT+0xff0:
        returns[0x534476d8] = 0  # Omitted ancillary work on a type-1 event.
    sent = []
    pc = 0x5344ce24
    while True:
        stop = t.run(pc, (*returns, 0x5344c5ac, 0x5344c5c8, EXIT))
        if stop == EXIT:
            return sent
        if stop in (0x5344c5ac, 0x5344c5c8):
            # VMOV.I32 D16,#0 then VSTR D16,[R1,#-8].
            require((t.v.w(0x5344c5ac), t.v.w(0x5344c5c8)) == (0xf2c00010, 0xed410b02),
                    'Movie counter initialisation')
            if stop == 0x5344c5c8:
                t.write(t.r[1]-8, 8, 0)
            pc = stop+4
            continue
        if stop == 0x536bca48:
            require(t.r[0] != 0, 'Failed movie assertion')
        if stop == 0x5383132c:
            packet = t.r[1]
            config = t.read(packet+4, 4)
            if sent:
                require(config == SECOND, 'Second message payload moved')
            sent.append(dict(message=hex(t.read(packet, 4)), config=hwords(t, config+2, 6),
                             rate_code=t.read(config+18, 1), size_class=t.read(config+28, 1),
                             margins=hwords(t, config+14, 2), crop_flag=t.read(config+30, 1)))
        t.r[0] = returns[stop]
        pc = t.r[14]


def live_view(t, fixed):
    """Initialise ordinary view and the event inputs without requesting a movie."""
    initial, obj = start(t, 2, False, fixed, 256)
    maps = [t.read(TEMP+4*(k+1), 4) for k in range(18)]
    t.allowed.extend([(0x5344c144, 0x5344c2a4), (0x5344c044, 0x5344c0f8),
                      (0x5343f9e4, 0x53440068), (0x53446074, 0x53446090),
                      (0x53446330, 0x534463b0), (0x53449418, 0x534494bc),
                      (0x5344a5f8, 0x5344a670), (0x5344a6a8, 0x5344a6c0),
                      (0x5344a79c, 0x5344a8d8),
                      (0x5344ace8, 0x5344ad74), (0x5344aeac, 0x5344aecc),
                      (0x5364c640, 0x5364c688), (0x5344ce24, 0x5344cf70),
                      (0x5344c4a4, 0x5344ce04), (0x5364c594, 0x5364c5ec),
                      (0x534410b0, 0x5344135c), (0x53441440, 0x53441528),
                      (0x5366c5c4, 0x5366c61c), (0x5366a060, 0x5366a068)])
    frame = TEMP+0x100000
    t.areas.extend([(0x55085200, bytearray(512)), (frame+462848+2523, bytearray(46))])
    for guard in (0x55085354, 0x550852d0):
        t.write(guard, 4, 1)  # Already initialised.
    t.write(TEMP+0x44000+8192+1252, 4, TEMP+0x43000)
    t.write(TEMP+0x43008, 2, 256)
    t.write(EVENT+112, 4, frame)
    t.write(EVENT+12, 4, 4)
    return initial, obj, maps


def transition(t, fixed=None, *, retain=False, override=None):
    initial, obj, maps = live_view(t, fixed)
    if retain:
        override = initial
    proposed = switch(t, override)
    current = t.read(CURRENT, 4)
    index = maps.index(t.read(LOOKUP, 4))
    require(current == (proposed if override is None else override), 'Selector not applied')
    require(not update(t), 'Configuration before completion')
    message(t, 0x4010029, 0)
    require(t.read(MOVIE+32, 4) == 0, 'Completion field')
    require(not update(t), 'Configuration before movie event')
    t.write(EVENT+1334, 1, 1)  # Independent input from the event producer.
    sends = update(t)
    if sends:
        reply = TEMP+0x43020
        t.write(reply, 4, 1)
        message(t, 0x4010022, reply)
        require(not update(t) and not update(t), 'Early second send')
        require(t.read(CONTEXT+32768+3722, 1) == 1, 'Movie phase')
        # Supply external readiness signals. No ISP or scheduler is running.
        t.write(MAPS+45056+1764, 1, 0)
        t.write(MAPS+20480+1608, 1, 1)
        sends.extend(update(t))
        message(t, 0x4010024, 1)
        require(not update(t), 'Unexpected further send')
    require([s['message'] for s in sends] == ['0x4b441002', '0x4b441003']
            and not t.read(FLAGS, 4) & 64, 'Incomplete recording handshake')
    for key in ('config', 'rate_code', 'size_class', 'margins', 'crop_flag'):
        require(sends[0][key] == sends[1][key], 'Configuration changed between sends')
    output = codec(t, SECOND)
    return dict(live=[initial, maps.index(obj)], proposed=proposed,
                override_proposal=override, applied=[current, index],
                messages=[s['message'] for s in sends], request_cleared=True,
                config=sends[1]['config'], margins=sends[1]['margins'],
                crop_flag=sends[1]['crop_flag'], codec_source=output['source'],
                codec_sizes=output['sizes'], codec_id=output['codec_id'], rate=output['rate'])


def blocked(u):
    """The independent selector veto at 0x5344c560, before either send."""
    dispatch = mode_check(u)
    t = ImageTest(u, [(0x5364c594, 0x5364c5ec)])
    result = {}
    for key in ('4', '16', '3'):
        result[key] = []
        for selector in dispatch[key]:
            t.write(CURRENT, 4, selector)
            t.r[0] = STATE
            t.run(0x5364c594)
            if t.r[0]:
                result[key].append(selector)
    return result


def debug_selection(u):
    """Check every DEBUG_MOVIE byte. Do not treat assertion fallbacks as valid."""
    t = ImageTest(u, [(0x5343e49c, 0x5343e5a0), (0x536577f8, 0x53657804)])
    t.write(SYSTEM+261+73, 1, 1)
    accepted = {}
    for value in range(256):
        t.write(SYSTEM+1728, 1, value)
        t.r[:2] = CONTEXT, 1
        t.r[13:15] = SP, EXIT
        pc = 0x5343e49c
        while True:
            stop = t.run(pc, (0x53657728, EXIT, 0x536bca48))
            if stop != 0x53657728:
                break
            t.r[0], pc = SYSTEM, t.r[14]
        if stop == EXIT:
            accepted[str(value)] = t.r[0]
        else:
            require(t.r[0] == 0 and t.r[14] == 0x5343e5a0, 'Unexpected assertion')
    return dict(valid=accepted, assertions=256-len(accepted))


def cadence(u):
    """Latest-frame sampling at exact 24 Hz from modelled initial periods."""
    periods, choose = timing(u), selector(u)
    rows = []
    for key in ('6', '36', '38', '1', '4', '2'):
        record = periods[key]
        shape = (1080, 1080) if record['map'] == 3 else (1200, 800)
        for us in record['period_us']:
            trial = Trial(60, cost(*shape), 45.6, source_hz=Fraction(1_000_000, us))
            counts, trace = simulate(choose, trial)
            stamps = [r['source_us'] for r in trace]
            gaps = [b-a for a, b in zip(stamps, stamps[1:])]
            rows.append(dict(selector=int(key), map=record['map'], period_us=us,
                             unique=counts['unique_written'], repeated=counts['repeats'],
                             dropped=counts['dropped'], source_gap_us=[min(gaps), max(gaps)]))
    return rows


def recording(u, v):
    require((u.model, v.model) == ('IIIx', 'IV'), 'Expected IIIx and IV')
    compared = uhd.comparison(v)
    rows, windows = [], {}
    for fixed in (None, 4, 5, 0, 17):
        for retain in (False, True):
            t = map_objects(u)[0]
            row = transition(t, fixed, retain=retain)
            rows.append(row)
            if fixed is None and not retain:
                encoder = uhd.encoder(t, row)
                trial = log_context(u, v)
                log = transition(trial)
                require(log == row and uhd.encoder(trial, log) == encoder, 'Log changed 24p')
            if fixed in (0, 17) and retain:
                windows[str(row['applied'][1])] = uhd.window(t, SECOND, compared['sizes'])
    scheduled, slots = handoff(u, [64]*1440, range(1440))
    require(scheduled == list(range(1440)) and slots == list(range(4))*360, 'Slot handoff')
    return dict(camera_tested=False, setting=2, transitions=rows, blocked=blocked(u),
                debug_movie=debug_selection(u), cadence=cadence(u),
                map3_alternatives=[transition(map_objects(u)[0], override=i) for i in (4, 2)],
                log_v2_default_matches=True, precision=precision(u),
                handoff=dict(injected_events=1440, requests=1440, scheduled=len(scheduled),
                             released=len(slots), elapsed_us=None),
                uhd=dict(classes=[uhd.geometry(u, i) for i in range(4)], iv_class3=compared,
                         synthetic_windows=windows, encoder=encoder, timing=uhd.readout(u)))
