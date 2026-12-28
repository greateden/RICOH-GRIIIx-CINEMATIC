"""IIIx still and view requests in one test context. No interrupts or I/O."""
from copy import deepcopy

from .imaging import EXIT, STACK, TEMP
from .liveview import map_objects
from .movie import CONTEXT, EVENT, STATE, SYSTEM, sync_table
from .precision import initial_code, packing
from .reader import require
from .sensor import copy_children

SP = STACK+0xff00
OWNER, INFO = CONTEXT-72, CONTEXT+192
REQUEST, OUTPUT, DEST, PARAM = (TEMP+i*4096 for i in (0x26, 0x27, 0x28, 0x2a))
VIEW, SENSOR, SYNC, WORK = (TEMP+i*4096 for i in (0x2b, 0x2c, 0x2d, 0x2e))
FLAGS, MANAGER = 0x55084fe0, 0x5536175c
STILL_CTRL, VIEW_CTRL = 0x55361734, 0x55362788


def advance(t, pc, *stops, omit=()):
    """Substitute only named services and getters. Never supply a frame event."""
    returns = {0x53657728: SYSTEM, 0x53664a34: TEMP, 0x53663188: WORK,
               0x5352879c: WORK, 0x5354aa08: 0, 0x536bb94c: 0, 0x537129f8: WORK}
    while True:
        stop = t.run(pc, (*stops, *returns, *omit, 0x536bca48))
        if stop in stops:
            return stop
        if stop == 0x536bca48:
            require(t.r[0], 'Failed setup assertion')
        t.r[0] = returns.get(stop, 0)
        pc = t.r[14]


def prepare(u):
    """Supply separate allocated children, manager objects and one shared sensor."""
    t = map_objects(u)[0]
    t.allowed += [(0x53656988, 0x53657728), (0x536577f8, 0x53657804),
                  (0x53433c60, 0x53433c90), (0x53433d00, 0x53433e0c),
                  (0x53647614, 0x53647640), (0x53647220, 0x536472a4),
                  (0x53648654, 0x53648720), (0x5364b598, 0x5364b6bc),
                  (0x53660d2c, 0x53660ed0), (0x53463588, 0x53463710),
                  (0x5346cda8, 0x5346cdb0),
                  (0x5364b864, 0x5364b930), (0x536453fc, 0x53645410),
                  (0x5371a05c, 0x5371a0a0), (0x535276a4, 0x53527824),
                  (0x53586574, 0x53586580), (0x53648a10, 0x53648a64),
                  (0x53648e20, 0x53648e38)]
    t.areas += [(FLAGS, bytearray(16)), (STILL_CTRL-4, bytearray(96)),
                (VIEW_CTRL-4, bytearray(48))]
    for guard in (FLAGS+12, MANAGER+44, STILL_CTRL-4, VIEW_CTRL-4):
        t.write(guard, 4, 1)
    t.r[0], t.r[13:15] = SYSTEM, [SP, EXIT]
    t.run(0x53656988)
    require(not any(t.read(SYSTEM+261+i, 1) for i in (17, 101, 129))
            and not t.read(SYSTEM+1568, 1), 'System defaults')
    # Constructor fragments. Poison the flag bytes so an omitted reset fails.
    t.write(STATE+2411, 2, 0xffff)
    t.r[4], t.r[11] = STATE, SP
    t.run(0x53648654, (0x536486e8,))
    t.run(0x536486ec, (0x53648720,))
    require(t.read(STATE+2411, 2) == 0 and t.read(t.read(STATE, 4)+12, 4) == 0x5364b524,
            'Still state constructor')
    t.r[4], t.r[5] = 0, STATE
    t.run(0x5364b598, (0x536b2880,))
    require(t.r[0] == 144, 'Parameter size')
    t.r[0] = PARAM
    # Skip vector zeroing of the already zeroed parameter bytes 8..15.
    t.run(0x5364b5a4, (0x5364b5c4,))
    t.run(0x5364b5c8, (0x536b2880,))
    require(t.r[0] == 304, 'Image object size')
    t.r[0] = DEST
    t.write(DEST+300, 1, 255)
    t.run(t.r[14], (0x5364b6bc,))
    require(t.read(DEST+300, 1) == 0, 'Initial CIS child index')
    for off in range(100, 164, 4):
        t.write(DEST+off, 4, DEST+512+64*(off-100))
    t.write(VIEW+2360, 8, 0xffffffffffffffff)
    t.r[4] = VIEW
    t.run(0x5364b864, (0x5364b930,))
    require(t.read(VIEW+2360, 4) == 0 and t.read(VIEW+2364, 4) == 2, 'View state')
    # The two allocations are stored at different offsets of the same manager.
    for pc, obj, end in ((0x53647228, STATE, 0x5364723c), (0x5364727c, VIEW, 0x53647288)):
        t.r[4:8] = 0, MANAGER, 0, obj
        t.run(pc, (end,))
    t.r[0], t.r[13:15] = CONTEXT, [SP, EXIT]
    t.run(0x53433c60, (0x53433c8c,))
    t.r[0], t.r[13:15] = CONTEXT, [SP, EXIT]
    advance(t, 0x53433d00, EXIT)
    require([t.read(CONTEXT+i, 4) for i in (20, 92, 96)] == [STATE, SYSTEM, FLAGS]
            and [t.read(STATE+i, 4) for i in (2360, 2364)] == [DEST, PARAM], 'State binding')
    t.r[4] = SENSOR
    t.run(0x5371a05c, (0x5371a0a0,))
    t.write(WORK+4, 4, SENSOR)
    for state in (STATE, VIEW):
        t.r[0], t.r[6] = WORK, state
        t.run(0x536453fc, (0x53645410,))
    # Relocate the 39 constructed records away from the map scaffold.
    source = sync_table(u)
    for i in range(39):
        off = 24+4*i
        addr = SYNC+256+12*i
        t.write(SYNC+off, 4, addr)
        t.write(addr, 12, source.read(source.read(TEMP+off, 4), 12))
    t.write(SENSOR+24, 4, SYNC)
    for off in (188, 200):
        t.write(SYNC+off, 4, WORK)
    t.write(WORK, 4, WORK+256)
    t.write(STATE+8, 4, WORK+512)
    t.write(STATE+2356, 4, WORK+768)
    t.write(WORK+768+4, 4, WORK+1024)
    t.write(WORK+768+192, 4, WORK+1280)
    for off, val in ((36, OUTPUT), (40, OUTPUT+512), (400, WORK+1536), (432, REQUEST)):
        t.write(CONTEXT+off, 4, val)
    return t


def external(t, value):
    """Supply a service argument at +8 and run the table and first byte store."""
    t.write(EVENT+8, 4, value)
    t.r[:2], t.r[13:15] = [WORK, EVENT], [SP, EXIT]
    advance(t, 0x535276a4, 0x535235bc)
    return t.read(t.read(CONTEXT+96, 4), 1)


def dispatch(t, command, code, stop):
    # Translate the upstream command, then pass its result to the dispatcher
    # without assuming a particular RTOS delivery order on a camera.
    t.r[:2], t.r[13:15] = [WORK, command], [SP, EXIT]
    t.run(0x534636b8)
    require(t.r[0] == code, 'Command translation')
    t.write(EVENT, 4, t.r[0])
    t.r[:2], t.r[13:15] = [OWNER, EVENT], [SP, EXIT]
    advance(t, 0x53430448, stop, omit=(0x53545ee8,))


def bind(t, choice, code):
    """Replay two dispatches in order. Omit queueing, FP and ancillary setup."""
    t.allowed += [(0x53430448, 0x53430718), (0x5342e498, 0x5342e4c8),
                  (0x53433a14, 0x53433a74), (0x53433718, 0x5343392c),
                  (0x53434534, 0x53434724), (0x53664a94, 0x53664abc),
                  (0x53660548, 0x536605c8), (0x53436bcc, 0x53436c10),
                  (0x53436a7c, 0x53436b40), (0x53435704, 0x5343574c),
                  (0x5342e5a4, 0x5342e5d4), (0x534325ac, 0x53432600),
                  (0x53431220, 0x53431280), (0x534324c0, 0x53432524),
                  (0x536491c0, 0x536491ec), (0x53434120, 0x53434190),
                  (0x536497a8, 0x536498d0), (0x53661cf4, 0x53661eb8)]
    t.write(REQUEST+1, 1, choice)
    dispatch(t, 0x903, 0x65c40809, 0x53433658)
    obj = t.read(CONTEXT+28, 4)
    index = [t.read(TEMP+4*(i+1), 4) for i in range(18)].index(obj)
    require(packing(t, obj)['format'] == 8 and t.read(CONTEXT+32, 4) == INFO
            and t.read(INFO+65, 1) == choice, 'In-place setter')
    t.r[0] = 0
    advance(t, t.r[14], 0x53436168, omit=(0x53545ee8,))
    advance(t, 0x53436bf0, 0x53436adc, omit=(0x5369f678, 0x5369f848))
    t.run(0x53436b14, (0x53436b40,))
    if code:
        t.write(t.read(obj+104, 4)+31, 1, code)
    dispatch(t, 0x908, 0x65c4080a, 0x53432510)
    # Assume allocation succeeded. Follow both request checks into the caller.
    t.run(0x53432510, (0x53432524,))
    advance(t, 0x534325ac, 0x53434168, omit=(0x5371a3e0,))
    t.run(0x5343416c, (0x536497bc,))
    t.r[13] -= 8  # VPUSH D8. Skip the unused floating-point value.
    t.run(0x536497c0, (0x536497c8,))
    t.run(0x536497cc, (0x53140dc0,))
    require(t.r[:3] == [PARAM, INFO, 144], 'Parameter copy')
    t.write(PARAM, 144, t.read(INFO, 144))
    t.run(t.r[14], (0x536618b4,))
    require(t.r[:2] == [DEST, obj] and obj != DEST, 'Image assignment')
    copy_children(t, obj, DEST)
    t.run(t.r[14], (0x53649848,))
    t.run(0x5364984c, (0x53649860,))
    t.run(0x536498c8, (0x53434e10,))
    require(t.r[0] == CONTEXT and packing(t, DEST) == packing(t, obj)
            and t.read(t.read(DEST+104, 4)+31, 1) == code, 'Copied fields')
    return index


def line_time(t, value):
    """Follow the returned halfword into the integer line-time calculation."""
    saved = t.r[:]
    t.run(0x5364b208, (0x53649b18,))
    t.r[13] -= 8  # Skip the VFP save and move. The FP argument is used later.
    t.run(0x53649b20, (0x5313e860,))
    require(t.r[:2] == [value*1_000_000, 49152], 'Unexpected timing ratio')
    t.run(0x5313e860, (0x53649b64,))
    require(t.r[10] == 2*(value*1_000_000//49152), 'Line time')
    t.r[:] = saved


def drive(t, ctrl):
    """Run the common drive latch, timing seed and tail call, omitting device setters."""
    require(t.r[:2] == [SENSOR, ctrl], 'Different sensor or drive request')
    t.run(0x5371a704, (0x5371c38c,))
    mode = t.read(SENSOR+33, 1)
    t.run(0x5371a80c, (0x5371a84c,))
    t.run(0x5371a8dc, (0x5371b4ac,))
    require(mode == t.r[1] == t.read(ctrl, 1), 'Drive changed at preset')
    return mode


def vertical(t):
    """Read the two raw arguments before a device call. Do not infer elapsed time."""
    require(t.r[0] == SYNC, 'Different sync controller')
    sync, phase = t.r[1:3]
    advance(t, 0x5371fa08, 0x5371fb10, omit=(0x537edf1c,))
    t.run(0x5371fb14, (0x5371fb24,))
    t.run(0x5371fb28, (0x5371fb8c,))
    require(t.read(SYNC+180, 4) == sync, 'Vertical record changed')
    return dict(record=sync, phase=phase, raw=[t.read(t.r[1]+i, 4) for i in (8, 12)])


def order(base, choice, setting=0, *, rolling=False, skip=False, code=0, seed=0, follow=None):
    t = deepcopy(base, {id(base.v): base.v})
    gate = external(t, setting)
    t.write(SYSTEM+261+17, 1, int(rolling))
    t.write(INFO+78, 2, seed)
    index = bind(t, choice, code)
    t.allowed += [(0x53434e10, 0x53435010), (0x536488c0, 0x53648900),
                  (0x53649254, 0x536493e8), (0x53646904, 0x53646a44),
                  (0x53646af0, 0x53646bc0), (0x53646bec, 0x53646cbc),
                  (0x536647c8, 0x536647d0), (0x536a670c, 0x536a6728),
                  (0x53719fc8, 0x53719fd0), (0x5371a6b4, 0x5371a6d8),
                  (0x53811c8c, 0x53811cac), (0x5371a704, 0x5371a8f4),
                  (0x5371ff04, 0x5371ff1c), (0x5371fa08, 0x5371fc20),
                  (0x5364aa28, 0x5364aa88), (0x5364b1b4, 0x5364b29c),
                  (0x53649b04, 0x53649b64), (0x5371a148, 0x5371a150),
                  (0x5371ffa0, 0x5371ffb0), (0x5313e860, 0x5313e870),
                  (0x5364a2c0, 0x5364a31c), (0x5371a0c8, 0x5371a118),
                  (0x5371ff38, 0x5371ff50), (0x5371a150, 0x5371a35c),
                  (0x5364d890, 0x5364d92c), (0x5364d54c, 0x5364d5a0),
                  (0x5364ce48, 0x5364cf84), (0x5364c710, 0x5364c8a4),
                  (0x5364d030, 0x5364d54c), (0x5371aa1c, 0x5371ab88),
                  (0x53648aa4, 0x53648b50), (0x534343d4, 0x53434420)]
    if skip:
        t.write(STATE+2411, 1, 1)
    desc = packing(t, DEST)
    requests = []
    advance(t, 0x53434e10, 0x53649254, omit=(0x53645704,))
    require(t.r[:3] == [STATE, PARAM, DEST], 'Wrong earlier state')
    stop = t.run(0x53649254, (0x53649320, 0x53649278))
    if stop == 0x53649320:
        # BLX r3, virtual method +40. Stop at the underlying driver.
        require(t.v.w(stop) == 0xe12fff33 and t.r[3] == 0x53719fc8, 'Virtual method')
        t.r[14] = stop+4
        advance(t, t.r[3], 0x53646904, omit=(0x5371cd64, 0x5371a4cc, 0x5371a4bc))
        require(t.r[:3] == [STATE, DEST, PARAM] and packing(t, DEST) == desc, 'Still input')
        advance(t, 0x53646904, 0x5371a704)
        requests.append(drive(t, STILL_CTRL))
        t.run(t.r[14], (0x53649278,))
    advance(t, 0x53649278, 0x53434e4c)
    flag, field = t.read(CONTEXT+83, 1), t.read(PARAM+2, 1)
    require(flag == gate and field == (gate or rolling), 'Branch flags')
    row = dict(choice=choice, map=index, format=desc['format'], pitch=desc['pitch'],
               flag83=flag, field2=field, cis=code, drives=requests, lookup=None)
    stop = t.run(0x53434e4c, (0x5364d890, 0x5364aa28, 0x5364b1b4))
    if stop == 0x5364d890:
        require(t.r[:2] == [VIEW, t.read(CONTEXT+28, 4)], 'Wrong view state')
        row['selector'] = t.r[2]
        advance(t, stop, 0x5371a704, omit=(0x5371a118,))
        requests.append(drive(t, VIEW_CTRL))
        t.run(t.r[14], (0x5371a0d8,))
        # Resume the caller after observing the actual vertical arguments.
        saved = t.r[:]
        t.run(0x5371a0d8, (0x5371fa08,))
        row['vertical'] = vertical(t)
        t.r[:] = saved
        t.run(t.r[14], (0x53648aa4,))
        saved = t.r[:]
        advance(t, 0x53648aa4, 0x536465d8, omit=(0x5379f5c4, 0x5379e8fc))
        require(t.r[2] == DEST and packing(t, DEST) == desc, 'Post-switch image')
        # Omit the rest of setup. Stop before the first event wait, with no reply.
        t.r[:] = saved
        advance(t, t.r[14], 0x536ad464, omit=(0x5364945c, 0x53711fbc, 0x536ad3ac))
        require(t.r[:2] == [CONTEXT+68, 1], 'Event wait')
        row['wait_argument'] = t.r[3]
    else:
        if stop == 0x5364b1b4:
            advance(t, stop, 0x5364a2c0, omit=(0x5364ad70,))
            require(t.r[:3] == [STATE, 1, DEST], 'Still timing input')
            t.run(0x5364a2c0, (0x5371a0c8,))
            lookup = t.r[2]
            t.run(0x5371a0c8, (0x5364b1f4,))
            row['lookup'] = dict(record=lookup, field10=t.r[0])
            t.run(0x5364b1f4, (0x5364b204,))
            line_time(t, row['lookup']['field10'])
            next_call = advance(t, 0x5364b20c, 0x5371a150, 0x536518c8,
                                omit=(0x53649c68, 0x53649d64, 0x53645e40))
            if next_call == 0x536518c8:
                require(t.r[2] == DEST and packing(t, DEST) == desc, 'Retained setup input')
                return dict(row, vertical=None, stopped_at=hex(next_call))
        else:
            advance(t, stop, 0x5371a150, omit=(0x536b3234,))
        require(t.r[:2] == [SENSOR, 1], 'Still timing action')
        advance(t, 0x5371a150, 0x5371fa08)
        saved = t.r[:]
        row['vertical'] = vertical(t)
        if follow is not None:
            t.r[:] = saved
            row['later'] = follow(t)
    require(packing(t, DEST) == desc and desc['format'] == 8, 'Lost descriptor')
    return row


def flag_controls(base):
    """Vary the two status bytes at the two later writers, outside the setup trace."""
    t = deepcopy(base, {id(base.v): base.v})
    t.write(STATE+2272, 4, t.read(STATE+2356, 4))
    results = []
    for first, second in ((0, 0), (0, 1), (1, 0), (1, 1)):
        t.write(STATE+2411, 1, first)
        t.write(STATE+2412, 1, second)
        t.r[0] = STATE
        t.run(0x53648a10, (0x53648a64,))
        after = t.read(STATE+2411, 1)
        t.write(STATE+2411, 1, first)
        t.r[4] = STATE
        t.run(0x53648e20, (0x53648e38,))
        results.append([first, second, after, t.read(STATE+2411, 1)])
    return results


def drive_order(u):
    base = prepare(u)
    require(initial_code(u) == 0, 'Revisit CIS child default')
    gates = [external(base, i) for i in range(7)]
    rows = [order(base, choice, setting=1) for choice in (5, 4, 1, 2, 3, 6, 7, 8, 9, 10)]
    return dict(camera_tested=False, measured_adc_bits=None, completed_exposures=None,
                injected_messages=['0x65c40809', '0x65c4080a'], gate_for_arguments_0_to_6=gates,
                flag_2411_2412_after_8a54_after_8e28=flag_controls(base),
                gate_on=rows, gate_off=[order(base, i) for i in (5, 4)],
                option17=[order(base, i, rolling=True) for i in (5, 4)],
                controls=dict(cis_injected=[order(base, 5, setting=gate, rolling=True, code=c)
                                            for gate in (0, 1) for c in (1, 2)],
                              seed78_100=order(base, 5, rolling=True, seed=100),
                              flag2411_view=order(base, 5, setting=1, skip=True),
                              flag2411_option17=order(base, 5, rolling=True, skip=True)))
