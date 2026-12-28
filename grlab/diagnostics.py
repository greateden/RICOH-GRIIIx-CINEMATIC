"""GR IIIx Bayer buffer ownership and diagnostic lengths. No I/O or real RAM."""
from .imaging import EXIT, ImageTest, TEMP, STACK
from .liveview import diagnostic_request, diagnostic_size, hwords
from .reader import require


def options(u):
    """Resolve option names and defaults from the system parameter constructor."""
    t = ImageTest(u, [(0x53656988, 0x53657728)])
    t.r[0] = TEMP
    t.run(0x53656988)
    result = {}
    for key in (49, 64, 73, 79, 118):
        name = u.read(t.read(TEMP+516+4*key, 4), 48).split(b'\0')[0].decode()
        require(t.read(TEMP+261+key, 1) == 0, 'Unexpected initial option')
        result[str(key)] = name
    return result


def bayer_gate(u, alternate, enabled):
    """Test a caller's allocation argument and the separate After Pro getter."""
    t = ImageTest(u, [(0x53449eb8, 0x53449ef0), (0x5344a52c, 0x5344a53c),
                      (0x5366868c, 0x536686e4), (0x536577f8, 0x53657804)])
    event, debug, settings = TEMP+0x1000, TEMP+0x2000, TEMP+0x3000
    t.write(TEMP+2704, 4, debug)
    t.write(event+1333, 1, int(alternate))
    t.write(settings+261+79, 1, int(enabled))
    t.r[4], t.r[6] = TEMP, event
    stop = t.run(0x53449eb8, (0x53657728, 0x53437638))
    if stop == 0x53657728:
        t.r[0] = settings
        t.run(t.r[14], (0x53437638,))
    request = t.r[1]
    t.r[0], t.r[14] = debug, EXIT
    t.run(0x536686b8, (0x53657728,))
    t.r[0] = settings
    t.run(t.r[14])
    return [request, t.r[0]]


def allocation(u, fixed):
    """Join buffer initialisation and size arithmetic, skipping all allocations."""
    t = ImageTest(u, [(0x53436e10, 0x53436ecc), (0x53664af4, 0x53664afc),
                      (0x53437638, 0x53437778), (0x534378d0, 0x534378e8),
                      (0x5343792c, 0x53437968), (0x53437cf8, 0x53437d08)])
    t.r[0] = TEMP
    t.run(0x53436e10, (0x53436e88,))
    t.run(0x53436ebc, (0x53436ecc,))
    t.r[:4] = TEMP, 1, 0, 0  # Request Bayer slots.
    t.run(0x53437638, (0x53437678,))
    t.r[0] = int(fixed)  # Return from the fixed-mode query.
    t.run(0x534376ac, (0x534376d8,))
    t.run(0x53437700, (0x53437778,))
    t.run(0x534378d0, (0x534378e8,))
    require(t.read(TEMP+540, 1) == 1, 'Slot scan disabled')
    requests = []
    pc = 0x5343792c
    while t.run(pc, (0x53437cf4, 0x53437968)) == 0x53437cf4:
        t.run(0x53437cf8, (0x53437d08,))
        requests.append(t.r[1])
        pc = 0x53437958
    w, h = hwords(t, TEMP+468, 2)
    extra = t.read(TEMP+528, 2)
    require(requests == [3*w*(h+extra)//2+32]*4, 'Bayer allocation size')
    return dict(fields=[w, h, extra], requests=requests)


def handoff(u, events, requests, *, output=None):
    """Replay allocation, binding, the event gate and release on one manager.

    A request toggles the debug byte. Skip the service lookup. An optional
    probe can inspect the output path while the input is still held.
    Only the event bit under test is modelled. Other event handlers are omitted.
    """
    t = ImageTest(u, [
        (0x53459000, 0x5345902c), (0x53437f34, 0x53437f60),
        (0x53438318, 0x53438338), (0x534383b0, 0x53438424),
        (0x5343849c, 0x53438564), (0x53458d9c, 0x53458e48),
        (0x536687bc, 0x536687d0), (0x53459c58, 0x53459c7c),
        (0x53459f34, 0x53459f4c), (0x53458bc0, 0x53458c44),
    ])
    manager, service, debug = TEMP+0x1000, TEMP+0x2000, TEMP+0x3000
    t.areas.append((0x55084ff8, bytearray([3, 0, 0, 0])))
    t.write(TEMP+0x9c, 4, manager)
    t.write(service+4, 4, debug)
    t.write(manager+0x21c, 1, 1)
    for slot in range(4):
        t.write(manager+0x38+4*slot, 4, TEMP+0x8000+slot*256)
        t.write(manager+0x58+slot, 1, 1)

    scheduled, released = [], []
    for i, event in enumerate(events):
        if not t.read(TEMP+0x50, 4):
            t.r[0], t.r[13] = TEMP, STACK+0xff00
            t.run(0x53459000, (0x53668f84,))
            t.r[0] = service
            t.run(t.r[14], (0x5345902c,))
        slot = t.read(TEMP+0x74, 4)
        require(slot < 4 and t.read(manager+0x58+slot, 1) == 0, 'Expected an owned slot')
        require(t.read(TEMP+0x50, 4) == t.read(manager+0x38+4*slot, 4), 'Bound pointer')
        if i in requests:
            t.r[0] = debug
            t.run(0x536687bc, (0x536687d0,))
        t.r[4], t.r[2] = TEMP, event
        stop = t.run(0x53459c58, (0x53459a1c, 0x53459c70, 0x53459cac))
        if stop == 0x53459cac:
            continue
        if stop == 0x53459a1c:
            scheduled.append(i)
            resume = t.r[14]
            if output is not None:
                output(t, slot)
            t.run(resume, (0x53459c70,))
            require(t.read(debug+4, 1) == 0, 'Request still set')
        t.run(0x53459c70, (0x53459c7c,))
        require(t.read(manager+0x58, 4) == 0x01010101 and
                t.read(TEMP+0x50, 4) == t.read(TEMP+0x74, 4) == 0, 'Incomplete release')
        released.append(slot)
    return scheduled, released


def precision_control(t):
    """Does the still CIS selection byte determine Live View packing?"""
    t.allowed.extend([(0x536643f4, 0x53664414), (0x5366449c, 0x536644c0),
                      (0x53663cb0, 0x53663cc4)])
    settings = TEMP+0x31000
    obj = t.read(TEMP+4*5, 4)  # Map 4
    cis, bayer = (t.read(obj+n, 4) for n in (0x68, 0x94))
    codes = {}
    for bits in (10, 12, 13, 14):
        t.r[0], t.r[11] = settings, STACK+0xfe00
        t.write(settings+1788, 2, bits)
        if t.run(0x536643f4, (0x53664414, 0x5366443c)) == 0x53664414:
            codes[str(bits)] = None
            continue
        # Substitute this one still field in a synthetic object. Rerun only
        # the Live View descriptor calculations, with no sensor or driver.
        t.r[4] = cis
        t.run(0x53663cb0, (0x53663cc4,))
        code = t.read(cis+31, 1)
        codes[str(bits)] = code
        t.r[0], t.r[13], t.r[14] = TEMP, STACK+0xff00, EXIT
        t.run(0x53664ca4)
        require(t.read(cis+31, 1) == code and t.read(bayer+11, 1) == 5
                and t.read(bayer+16, 2) == 3072, 'Recheck CIS and packing')
    return dict(still_codes=codes, map4_format=t.read(bayer+11, 1),
                map4_pitch=t.read(bayer+16, 2), upstream_bits=None)


def diagnostics(u, t):
    precision = precision_control(t)
    once, slots = handoff(u, [64]*24, {0})
    repeated, _ = handoff(u, [64]*24, range(24))
    delayed, _ = handoff(u, [0, 64, 64], {0})
    require(once == [0] and repeated == list(range(24)) and delayed == [1]
            and slots == list(range(4))*6, 'Event gate or release changed')

    rows = {}
    for i in range(18):
        obj = t.read(TEMP+4*(i+1), 4)
        bayer, aux = (t.read(obj+n, 4) for n in (0x94, 0x8c))
        pitch = t.read(bayer+16, 2)
        parts = [(bayer+30, 2), (bayer+34, 2), (aux+4, 2)]
        heights = [t.read(a, n) for a, n in parts]
        size = diagnostic_size(t, obj)
        require(size == pitch*sum(heights), 'Unexpected diagnostic row count')
        if i == 4:
            # Vary each term independently, including the unused descriptor height.
            for address, delta in [(a, pitch) for a, _ in parts] + [(bayer+4, 0)]:
                old = t.read(address, 2)
                t.write(address, 2, old+1)
                require(diagnostic_size(t, obj) == size+delta, 'Length sensitivity')
                t.write(address, 2, old)
        if i in (3, 4, 10, 11, 15, 16):
            start, length = diagnostic_request(t, obj, output=False, enabled=True)
            require((start, length) == (pitch*heights[0], pitch*heights[1]),
                    'Unexpected active row selection')
            require(diagnostic_request(t, obj, enabled=True, all_pixels=True) == (0, size),
                    'Full pixel control')
            rows[str(i)] = dict(descriptor_rows=t.read(bayer+4, 2), request_terms=heights,
                                pitch=pitch, request_bytes=size,
                                enabled_offset=start, enabled_bytes=length,
                                alternate_bytes=diagnostic_request(t, obj, output=False, alternate=True)[1])
    gates = [bayer_gate(u, a, e) for a in (False, True) for e in (False, True)]
    return dict(options=options(u), allocation_and_after_pro=gates,
                normal=allocation(u, False), fixed=allocation(u, True),
                single_request=once, requests_each_event=len(repeated), delayed_event=delayed,
                released_slots=slots, lengths=rows, precision=precision)
