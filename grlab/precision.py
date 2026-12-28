"""Separate still CIS settings, sensor drive selection and Bayer storage."""
from .imaging import EXIT, STACK, TEMP, ImageTest
from .liveview import hwords, map_objects
from .movie import EVENT, STATE, SYSTEM
from .reader import require


def initial_code(u):
    """Let the constructor initialise a non-zero test byte."""
    t = ImageTest(u, [(0x53660f38, 0x53660f5c), (0x53661054, 0x536610cc)])
    t.r[11] = STACK+0x8000
    t.write(t.r[11]-48, 4, TEMP)
    t.run(0x53660f38, (0x536b2880,))
    require(t.r[0] == 32, 'CIS record length')
    t.r[0] = TEMP+0x400
    t.write(t.r[0]+31, 1, 255)
    t.run(t.r[14], (0x536610cc,))
    return t.read(t.read(TEMP+104, 4)+31, 1)


def drive(u, mode):
    """Run the driver preset and final field choice, omitting device writes."""
    t = ImageTest(u, [(0x5371b4ac, 0x5371c26c)])
    t.r[:2] = TEMP, mode
    t.run(0x5371b4ac, (0x5371b5f4,))
    t.run(0x5371b894, (0x5371ba00,))
    return dict(mode=mode, field_20=hex(t.read(TEMP+20, 2)),
                fields_96_98=hwords(t, TEMP+96, 2), field_104=t.read(TEMP+104, 2))


def live_mode(u, selector, code=32):
    """Stop at the drive hand-off or an assertion. Skip logging only."""
    t = ImageTest(u, [(0x5364ce48, 0x5364cf84), (0x5364c710, 0x5364c8a4),
                      (0x5364d030, 0x5364d54c)])
    ctrl = 0x55362788
    t.areas.append((ctrl-4, bytearray(64)))
    t.write(ctrl-4, 4, 1)
    t.r[:2] = STATE, EVENT
    t.write(EVENT, 4, selector)
    t.write(EVENT+12, 2, code)
    pc = 0x5364ce48
    while (stop := t.run(pc, (0x5371a704, 0x536bca48, 0x536bb94c))) != 0x5371a704:
        if stop == 0x536bca48:
            return None
        pc = t.r[14]
    require(t.r[1] == ctrl, 'Unexpected drive object')
    return t.read(ctrl, 1)


def live_drive(u, selector):
    return dict(selector=selector, **drive(u, live_mode(u, selector)))


def packing(t, obj):
    """Check all four descriptor writes, independently of the CIS byte."""
    fields = set()
    for offset in range(148, 164, 4):
        ptr = t.read(obj+offset, 4)
        fields.add((t.read(ptr+2, 2), t.read(ptr+11, 1), t.read(ptr+16, 2)))
    require(len(fields) == 1, 'Bayer descriptors disagree')
    width, fmt, pitch = fields.pop()
    return dict(width=width, format=fmt, pitch=pitch)


def still(u, bits):
    # Reuse the child pointer scaffold, omitting the lens and FP helpers.
    t = map_objects(u)[0]
    t.r[11], t.r[13] = STACK+0x8000, STACK+0x7000
    t.write(t.r[11]-120, 4, TEMP)
    obj = t.read(TEMP+4, 4)
    cis = t.read(obj+104, 4)
    t.write(cis+31, 1, 255)
    t.write(SYSTEM+261+118, 1, int(bits is not None))
    t.write(SYSTEM+1788, 2, 12 if bits is None else bits)
    t.allowed.extend([(0x53663b68, 0x53663e84), (0x5366433c, 0x536644c0),
                      (0x536577f8, 0x53657804), (0x53660548, 0x536605c8),
                      (0x53646938, 0x5364699c), (0x5364a2c0, 0x5364a31c)])
    pc = 0x53663b68
    while True:
        stop = t.run(pc, (0x53657728, 0x536bb94c, 0x53663c8c, 0x53664414))
        if stop == 0x53664414:
            return None
        if stop == 0x53663c8c:
            break
        t.r[0] = SYSTEM if stop == 0x53657728 else 0
        pc = t.r[14]
    t.run(0x53663cb0, (0x53663e84,))
    code = t.read(cis+31, 1)
    desc = packing(t, obj)
    t.r[8], t.r[9], t.r[4] = obj, SYSTEM, SYSTEM+0x1000
    t.run(0x53646938, (0x5364699c,))
    preset = drive(u, t.read(SYSTEM+0x1000, 1))
    t.r[:3] = STATE, 0, obj
    t.run(0x5364a2c0, (0x5371a0c8,))
    sync = t.r[2]

    # Counterfactual. Change only the CIS byte and recompute LV descriptors.
    children = [t.read(TEMP+4*(i+1), 4) for i in (4, 16, 3)]
    for child in children:
        t.write(t.read(child+104, 4)+31, 1, code)
    t.r[0], t.r[13], t.r[14] = TEMP, STACK+0xff00, EXIT
    t.run(0x53664ca4)
    live = packing(t, children[0])
    for child in children:
        require(t.read(t.read(child+104, 4)+31, 1) == code and packing(t, child) == live,
                'Recheck CIS effect on Live View')
    return dict(code=code, sync=sync, drive=preset, still=desc, live_control=live)


def precision(u):
    rows = {str(b or 'default'): still(u, b) for b in (None, 10, 12, 13, 14)}
    default = initial_code(u)
    require(rows['10'] is None and rows['default'] == rows['14']
            and default == rows['14']['code'] == 0, 'Still depth controls')
    return dict(initial_code=default, still=rows, live_maps=[4, 16, 3],
                live_drive=[live_drive(u, s) for s in (6, 36, 38, 1, 4, 2, 29, 30)],
                measured_bits=None)
