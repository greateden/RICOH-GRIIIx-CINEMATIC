"""Compare the still bit selector and the view-on-still branch in private RAM."""
from .imaging import EXIT, STACK, TEMP, ImageTest
from .liveview import map_objects
from .movie import CONTEXT, STATE, SYSTEM
from .precision import packing, still
from .reader import require
from .samples import transfer


def still_choices(u):
    """Exhaust the unsigned halfword at +1788, stopping before assertion fallback."""
    t = ImageTest(u, [(0x536643f4, 0x53664414), (0x5366449c, 0x536644c0)])
    t.r[11] = STACK+0x8000
    accepted = {}
    for bits in range(65536):
        t.steps = 0
        t.r[0] = SYSTEM
        t.write(SYSTEM+1788, 2, bits)
        if t.run(0x536643f4, (0x53664414, 0x5366443c)) == 0x53664414:
            continue
        code = t.read(t.r[11]-160, 4)
        row = still(u, bits)
        require(row and row['code'] == code, 'Mismatch with the full still setup')
        accepted[str(bits)] = [code, row['drive']['mode'], row['sync']]
    require(all(still(u, b) is None for b in (0, 15, 16)), 'Unexpected still depth')
    return accepted


def copy_children(t, src, dest):
    """Replay CIS child copies and four Bayer copies into preallocated test data."""
    # Omit destruction, allocation, unrelated children and geometry. Supply
    # existing pointers and translate the four external byte copies locally.
    saved = t.r[:]
    t.r[4], t.r[11] = src, STACK+0x8000
    t.write(t.r[11]-48, 4, dest)
    t.run(0x53661cf4, (0x53660524,))
    t.run(0x53661e4c, (0x53140dc0,))
    for i in range(4):
        dst, source, n = t.r[:3]
        offset = 148+4*i
        require([dst, source, n] == [t.read(dest+offset, 4), t.read(src+offset, 4), 79],
                'Unexpected descriptor copy')
        t.write(dst, n, t.read(source, n))
        t.run(t.r[14], (0x53140dc0, 0x53661e8c))
    t.r[:] = saved


def view_on_still(u, choice, code=0, *, enabled=True, alternate=False):
    """Start at the option gate. Stop before peripheral calls and output."""
    t = map_objects(u)[0]
    dest, book, info, flags = (TEMP+x for x in (0x27000, 0x29000, 0x2a000, 0x2b000))
    ctrl = 0x55362788
    t.areas.append((ctrl-4, bytearray(64)))
    t.write(ctrl-4, 4, 1)
    for off, value in [(20, STATE), (28, dest), (32, info), (92, SYSTEM), (96, flags)]:
        t.write(CONTEXT+off, 4, value)
    t.write(flags, 1, int(alternate))
    t.write(SYSTEM+261+129, 1, int(enabled))
    t.write(SYSTEM+1568, 1, choice)
    t.write(book+4, 4, dest)
    for off in range(100, 164, 4):
        t.write(dest+off, 4, dest+0x200+0x100*((off-100)//4))
    t.allowed += [(0x53434534, 0x534347d0), (0x53664750, 0x5366477c), (0x53664a94, 0x53664abc),
                  (0x536577f8, 0x53657804), (0x53660548, 0x536605c8), (0x53661cf4, 0x53661e8c),
                  (0x53434e4c, 0x53434f68), (0x53646bec, 0x53646cbc), (0x5364d890, 0x5364d92c),
                  (0x5364d54c, 0x5364d5a0), (0x5364ce48, 0x5364cf84), (0x5364c710, 0x5364c8a4),
                  (0x5364d030, 0x5364d54c), (0x5371aa1c, 0x5371ab88), (0x5365106c, 0x536511dc)]
    t.r[0] = CONTEXT
    t.r[13:15] = STACK+0xff00, EXIT
    pc = 0x534346ac
    getters = {0x53663188: book, 0x53664a34: TEMP}
    while (stop := t.run(pc, (*getters, 0x53661e94, 0x536bca48, EXIT))) in getters:
        t.r[0], pc = getters[stop], t.r[14]
    if stop == EXIT:
        return 'inactive'
    if stop == 0x536bca48:
        return 'assertion'
    obj = t.r[1]
    require(t.r[0] == dest, 'Unexpected still object')
    if obj == dest:
        return 'same still object'
    index = [t.read(TEMP+4*(i+1), 4) for i in range(18)].index(obj)
    original = packing(t, obj)
    # Test the selected CIS child at index zero. Vary the bit selector
    # independently from the view choice and verify it survives the copy.
    t.write(t.read(obj+104, 4)+31, 1, code)
    copy_children(t, obj, dest)
    require(packing(t, dest) == original and t.read(t.read(dest+104, 4)+31, 1) == code,
            'CIS or descriptor copy')
    t.run(0x5343474c)
    require(t.read(CONTEXT+83, 1) == 1 and t.read(info+65, 1) == choice
            and packing(t, obj) == original, 'View selection or source map changed')
    target = packing(t, dest)
    # Resume at the flag check. Assume the context still references the
    # copied object. Substitute the state getter and omit the stop service.
    t.r[4] = CONTEXT
    t.r[13:15] = STACK+0xff00, EXIT
    t.run(0x53434e4c, (0x53647614,))
    t.r[0] = TEMP+0x2c000
    t.write(t.r[0]+8, 4, STATE)
    t.run(t.r[14], (0x5371a118,))
    selector = t.read(t.r[5], 4)
    pc = t.r[14]
    while (stop := t.run(pc, (0x536bb94c, 0x5371a704, 0x536bca48))) == 0x536bb94c:
        pc = t.r[14]
    require(stop == 0x5371a704 and t.r[1] == ctrl, 'Drive hand-off')
    mode = t.read(ctrl, 1)
    t.run(t.r[14], (0x5371a0d8,))
    sync = t.r[1]
    # Independent consumer test, without assuming this call is made by the branch.
    return dict(choice=choice, map=index, selector=selector, drive=mode, sync=sync,
                live=original, copied=target, transfer_control=transfer(t, dest))


def direct_view(u, choice, gate):
    """Try the second, in-place descriptor setter with the option off."""
    t = map_objects(u)[0]
    info, flags, request = TEMP+0x29000, TEMP+0x2a000, TEMP+0x2b000
    for off, value in [(32, info), (92, SYSTEM), (96, flags)]:
        t.write(CONTEXT+off, 4, value)
    t.allowed += [(0x53433718, 0x53433830), (0x53434534, 0x53434724),
                  (0x53664a94, 0x53664abc), (0x536577f8, 0x53657804),
                  (0x53660548, 0x536605c8), (0x53646938, 0x5364699c),
                  (0x5364a2c0, 0x5364a31c)]
    t.write(request+1, 1, choice)
    t.write(flags, 1, gate)
    t.r[:4] = CONTEXT, info, 0, request
    t.r[13:15] = STACK+0xff00, EXIT
    t.run(0x53433718, (0x53664a34,))
    t.r[0] = TEMP
    t.run(t.r[14], (0x53663188,))
    t.r[0] = TEMP+0x2c000
    t.run(t.r[14], (0x53433830,))
    obj = t.read(CONTEXT+28, 4)
    index = [t.read(TEMP+4*(i+1), 4) for i in range(18)].index(obj)
    desc = packing(t, obj)
    require(t.read(info+65, 1) == choice and desc['format'] == 8, 'In-place setter')
    # Skip intervening tasks, including the floating-point helper. Vary the
    # external gate behind context +96, with no system choice override.
    t.r[0] = CONTEXT
    t.r[13:15] = STACK+0xff00, EXIT
    t.run(0x534346ac)
    selected = t.read(CONTEXT+83, 1)
    # Independent still-consumer controls. No assumption that the branch
    # dispatches to either consumer or that the physical drive changes.
    controls = []
    for code in (0, 1, 2):
        t.write(t.read(obj+104, 4)+31, 1, code)
        t.r[8], t.r[9], t.r[4] = obj, info, TEMP+0x2d000
        t.run(0x53646938, (0x5364699c,))
        drive = t.read(TEMP+0x2d000, 1)
        t.r[:3] = STATE, 0, obj
        t.run(0x5364a2c0, (0x5371a0c8,))
        controls.append([code, drive, t.r[2]])
    return index, desc, selected, controls


def sensor(u):
    choices = still_choices(u)
    rows = []
    for choice in (5, 4, 1, 2, 3, 6, 7, 8, 9, 10):
        controls = [view_on_still(u, choice, c) for c in (0, 1, 2)]
        require(controls[0] == controls[1] == controls[2], 'CIS code altered the view-on-still path')
        for gate in (0, 1):
            index, desc, selected, probes = direct_view(u, choice, gate)
            require(index == controls[0]['map'] and desc == controls[0]['copied']
                    and selected == gate and probes == [choices[str(b)] for b in (14, 13, 12)],
                    'In-place route or separate still consumers changed')
        rows.append(controls[0])
    return dict(camera_tested=False, measured_adc_bits=None, halfwords_tested=65536,
                still_code_drive_sync=choices, injected_codes=[0, 1, 2], view_on_still=rows,
                in_place_matches=True, external_gate_to_view_flag=[0, 1],
                separate_still_controls=probes,
                option_off=view_on_still(u, 5, enabled=False),
                alternate_gate_matches=view_on_still(u, 5, enabled=False, alternate=True) == rows[0],
                other_choices={str(i): view_on_still(u, i) for i in (0, 11, 12, 13, 255)})
