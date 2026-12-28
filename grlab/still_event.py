"""Follow the rolling still control to two transfer arguments and the later waits."""
from copy import deepcopy

from .drive_order import (CONTEXT, DEST, EXIT, INFO, OUTPUT, PARAM, SENSOR, SP, STATE,
                          TEMP, WORK, advance, order, prepare, vertical)
from .liveview import hwords
from .reader import require

BUFFER = TEMP+0x100000  # Arithmetic only. No pixels at this address.
META = TEMP+0x32000


def transfers(t, control):
    """Follow the phase-zero wrapper to the two driver calls. No DMA."""
    require(t.r[:4] == [t.read(STATE+16, 4), 1, DEST, control], 'Transfer inputs')
    t.run(0x536518c8, (0x53651348,))
    require(t.r[0] == t.read(DEST+148, 4) and not t.r[5], 'Bayer child zero')
    fmt = t.read(t.r[0]+11, 1)
    t.run(0x53651348, (0x536513bc,))
    # D16 is zeroed before two stores into the output structure.
    t.run(0x536513c0, (0x53651428,))
    t.write(t.r[11]-68, 16, 0)
    calls = []
    pc = 0x53651430
    for target in (0x5379d3b8, 0x5379d464):
        t.run(pc, (target,))
        crop, layout = t.r[3], t.read(t.r[13], 4)
        require(t.r[1] == 1, 'Channel changed')
        calls.append(dict(target=hex(target), area=hwords(t, crop+16, 4),
                          relative=t.read(layout+4, 4)-BUFFER, stride=t.read(layout+8, 4),
                          format_code=t.read(crop+4, 1)))
        pc = t.r[14]
    t.run(pc, (0x5364b324,))
    return dict(format=fmt, calls=calls)


def setup(t, mask):
    """Resume after observing action 1. Supply missing service objects and geometry."""
    t.allowed += [(0x5364b29c, 0x5364b404), (0x536465d8, 0x53646764),
                  (0x53650de0, 0x53650ed0), (0x53651290, 0x536518f8),
                  (0x537a9688, 0x537a96e8), (0x537a9780, 0x537a97c8)]
    for i in (4, 16, 20, 24, 28):
        t.write(STATE+i, 4, WORK+1536+64*i)
    t.write(t.read(STATE+16, 4)+4, 4, WORK+3500)
    t.write(t.read(STATE+16, 4)+8, 4, WORK+3600)
    t.write(WORK+3500+4, 4, WORK+3700)
    source = t.read(CONTEXT+28, 4)
    # The earlier assignment translated only CIS and Bayer children. Supply
    # the extra geometry consumed at 0x53651608 from the same map.
    origin = t.read(t.read(source+144, 4)+96, 4)
    area = WORK+3800
    t.write(area, 8, t.read(origin, 8))
    t.write(t.read(DEST+144, 4)+96, 4, area)
    control = t.read(t.read(STATE+2272, 4)+192, 4)
    require(t.read(control, 4) == 67 and t.read(control+8, 4) == 0, 'Original control')
    if mask is not None:
        t.write(control, 4, mask)
    t.write(control+8, 4, BUFFER)
    require(t.r[14] == 0x5371a344, 'Action 1 return')
    advance(t, t.r[14], 0x536465d8,
            omit=(0x5371f884, 0x5379f5c4, 0x5379e8fc, 0x53651c2c))
    require(t.r[:3] == [STATE, 1, DEST], 'Still setup arguments')
    stop = advance(t, 0x536465d8, 0x536c0f2c, 0x5364b324,
                   omit=(0x5379cfe4, 0x53645930, 0x53645b8c))
    if stop == 0x536c0f2c:
        t.r[0] = WORK
        stop = advance(t, t.r[14], 0x536518c8, 0x5364b324,
                       omit=(0x536c380c, 0x5379d08c, 0x53647798))
    result = dict(mask=t.read(control, 4), source_area=hwords(t, area, 4), calls=[])
    if stop == 0x536518c8:
        result.update(transfers(t, control))
    return result


def after_setup(t):
    """Trace the next vertical request. Timer reads and device calls are omitted."""
    t.allowed += [(0x5364ab2c, 0x5364ad5c)]
    t.run(0x5364b324, (0x5379c8a8,))
    require(t.r[1:3] == [1, 1], 'Channel enable')
    # Translate the zeroing of the timer pair and omit the time service.
    t.write(t.r[4], 8, 0)
    t.run(0x5364b280, (0x536b31bc,))
    advance(t, t.r[14], 0x5364ab38)
    t.r[13] -= 8
    t.run(0x5364ab3c, (0x5364ab44,))
    t.run(0x5364ab48, (0x536493b4,))
    # Two timestamp results are supplied as zero. Skip the sensor method.
    t.write(t.r[11]-68, 16, 0)
    t.run(0x5364ab70, (0x5364ad00,))
    t.run(0x5364ad10, (0x5364ad3c,))
    require(t.r[0] == SENSOR and t.r[3] == 0x53719f90, 'Sensor method')
    advance(t, 0x5364ad40, 0x5371a150, omit=(0x5371a618,))
    require(t.r[:2] == [SENSOR, 3], 'Next sensor action')
    t.run(0x5371a150, (0x5371fa08,))
    saved = t.r[:]
    second = vertical(t)
    t.r[:] = saved
    advance(t, t.r[14], 0x5364acd8, omit=(0x5371f884, 0x53648ed0))
    t.run(0x5364acdc, (0x5313eb64,))
    # Resume after the omitted 64-bit duration calculation with a zero result.
    t.r[0] = 0
    advance(t, t.r[14], 0x536b31bc)
    t.write(CONTEXT+160, 8, 0)
    t.run(t.r[14], (0x5342e5d4,))
    return second


def event(t, elapsed, replies):
    """Inject the later caller independently. No elapsed camera time is assumed."""
    t.allowed += [(0x53432600, 0x53432760), (0x53435190, 0x53435298),
                  (0x5343682c, 0x53436990), (0x534343d4, 0x53434534),
                  (0x5364b404, 0x5364b450), (0x53648990, 0x53648aa4),
                  (0x53645774, 0x536458f4), (0x5364a430, 0x5364a444),
                  (0x5364a550, 0x5364a558)]
    t.write(META+2296, 32, -1)
    require(not t.read(INFO+36, 4) and not t.read(OUTPUT+300, 1), 'Event variant')
    t.r[:2], t.r[13:15] = [CONTEXT, INFO], [SP, EXIT]
    advance(t, 0x53432600, 0x5343682c, omit=(0x5364ad70,))
    advance(t, 0x5343682c, 0x53664750)
    t.r[0] = DEST  # Supply a matching global still CIS selection.
    t.run(t.r[14], (0x536b31bc,))
    t.write(t.r[0], 8, elapsed)
    pc = t.r[14]
    waits = []
    # These services receive requests only. No completion is generated here.
    omit = (0x53651c2c, 0x53647804, 0x5379ca0c, 0x5379c8a8, 0x53719f90,
            0x536ad3ac, 0x536b3234, 0x5379cd70, 0x538117e4, 0x534356b8, 0x534343a0)
    while True:
        stop = advance(t, pc, 0x536ad464, 0x53435250, EXIT, omit=omit)
        if stop == EXIT:
            break
        if stop == 0x53435250:
            require(t.r[1] == OUTPUT and t.r[2] == META, 'Metadata arguments')
            # Translate VLDR/VSTR D16. The remaining 24 bytes use integer pairs.
            t.write(META+2296, 8, t.read(OUTPUT+64, 8))
            t.run(0x53435254, (0x53435274,))
            pc = 0x53435278
            continue
        waits.append([t.r[0]-CONTEXT, t.r[1], t.r[3]])
        t.r[0], pc = replies[len(waits)-1], t.r[14]
    require(len(replies) == len(waits), 'Unused reply')
    require(t.read(META+2296, 32) == t.read(OUTPUT+64, 32)
            and t.read(STATE+2340, 4) == DEST and t.read(STATE+2344, 4) == PARAM,
            'Still metadata hand-off')
    return dict(elapsed=elapsed, waits=waits, supplied=list(replies),
                flag87=t.read(CONTEXT+87, 1), returned=t.r[0],
                metadata_bytes=32, drive=t.read(SENSOR+33, 1))


def follow(t):
    """Vary one control word on independent copies before the later event."""
    controls = [setup(deepcopy(t, {id(t.v): t.v}), k) for k in (35, 3, 1, 2)]
    original = setup(t, None)
    action3 = after_setup(t)
    # Seed once. A second call gets no new pixels, setup or metadata.
    t.write(OUTPUT+64, 32, int.from_bytes(bytes(range(32)), 'little'))
    trials = [event(deepcopy(t, {id(t.v): t.v}), e, replies) for e, replies in
              ((201, [1, 1, 1, 1]), (200, [0, 0, 1]), (200, [1, 1, 0]))]
    repeated = [event(t, 200, [1, 1, 1]) for _ in range(2)]
    return dict(setup=original, controls=controls, action3=action3,
                injected_events=trials, same_input_twice=repeated)


def still_event(u):
    base = prepare(u)
    base.write(CONTEXT+400, 4, META)
    return dict(camera_tested=False, completed_exposures=None, measured_adc_bits=None,
                maps=[order(base, choice, rolling=True, follow=follow) for choice in (5, 4)])
