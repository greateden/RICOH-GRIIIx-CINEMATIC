"""Exercise IIIx sample consumers in RAM with known words, never sensor data."""
from struct import pack, unpack

from .imaging import EXIT, STACK, TEMP, ImageTest
from .liveview import byte_count, map_objects, mode_check
from .precision import live_mode, packing, still
from .reader import require


def histogram(u, fmt, w, h, pitch, data):
    """Count all values using the image's own histogram loop and row step."""
    require(min(w, h, pitch) > 0 and len(data) == h*pitch and len(data) <= 0x3e000,
            'Incorrect row count or test allocation')
    require(fmt in (5, 6, 8) and not w % 2
            and pitch >= (3*w//2 if fmt == 5 else 2*w), 'Short histogram row')
    t = ImageTest(u, [(0x5364fcf0, 0x5364fedc)])
    bins, pixels = TEMP+0x1000, TEMP+0x60000
    for i, value in enumerate((0, 0, w, h, pitch, pixels)):
        t.write(TEMP+i*4, 4, value)
    t.write(TEMP+48, 1, fmt)
    # Pixels have a separate extent so a bad final row cannot read test padding.
    t.areas.append((pixels, bytearray(data)))
    t.r[1:3] = TEMP, bins
    pc = 0x5364fcf0
    while t.run(pc, (EXIT, 0x536bca48)) != EXIT:
        if not t.r[0]:
            return None
        pc = t.r[14]
    return unpack('<16384I', t.read(bins, 65536).to_bytes(65536, 'little'))


def consumers(u):
    # One occurrence per code, deliberately non-zero tail padding for format 8.
    pairs = b''.join((i | ((i+1) << 12)).to_bytes(3, 'little') for i in range(0, 4096, 2))
    words = b''.join(pack('<4096H', *range(i, i+4096)) + b'\xff'*4032
                     for i in range(0, 16384, 4096))
    five = histogram(u, 5, 2048, 2, 3072, pairs)
    eight = histogram(u, 8, 4096, 4, 12224, words)
    require(five == (1, 0, 0, 0)*4096 and eight == (1,)*16384, 'Sample range')
    alias = histogram(u, 8, 4, 1, 8, pack('<4H', 1, 0x4001, 0x8001, 0xc001))
    require(alias[1] == sum(alias) == 4, 'Upper bits reached the histogram')
    require(histogram(u, 6, 4, 1, 8, bytes(8)) is None, 'Unexpected format 6 consumer')

    # A second loop retains pixel order. The first value is not shifted yet.
    t = ImageTest(u, [(0x5364f948, 0x5364f974)])
    t.r[8], t.r[11] = TEMP, STACK+0x8000
    t.write(t.r[11]-136, 4, TEMP)
    t.write(TEMP, 3, 0xabc123)
    t.run(0x5364f948, (0x5364f974,))
    require([t.r[1], t.r[5]] == [0x123, 0xabc*4], 'Packed pair order')
    return dict(nonzero_bins=[sum(bool(x) for x in row) for row in (five, eight)],
                spacing=[4, 1], high_bit_aliases=alias[1], format6_rejected=True,
                pair_hex='23 c1 ab', ordered_codes=[t.r[1], t.r[5]//4])


def windows(t, obj):
    """Stop before calibration reads pixels. Record both window arguments."""
    buffer = TEMP+0x80000
    t.r[:3] = TEMP, obj, buffer
    t.r[13:15] = STACK+0xff00, EXIT
    t.write(t.r[13]+4, 1, 0)
    t.run(0x53432bd0, (0x531413e8,))
    t.write(t.r[0], t.r[2], 0)
    t.run(t.r[14], (0x53432760,))
    result = []
    for ptr in (t.r[1], t.r[1]+52):
        fields = [t.read(ptr+4*i, 4) for i in range(6)]
        fields[-1] -= buffer
        result.append(fields+[t.read(ptr+48, 1)])
    return result


def transfer(t, obj):
    """First transfer request, unit row stride and a zeroed options record."""
    fp = STACK+0x8000
    t.r[4], t.r[7] = t.read(obj+148, 4), TEMP+0x41000
    t.r[11:14] = fp, t.read(t.r[4]+16, 2), fp-256
    t.write(fp-108, 4, t.read(t.r[4]+2, 2))
    t.write(fp-112, 4, TEMP+0x40000)
    t.write(fp-104, 4, 1)
    if t.run(0x5365106c, (0x537a982c, 0x536bca48)) == 0x536bca48:
        return None
    require(t.r[2:4] == [fp-84, fp-68], 'Transfer arguments')
    return [t.read(fp-81, 1), t.read(fp-60, 4), t.read(fp-52, 4)]


def calibration(u, index):
    """Compare a label-only change with the calibration setter and LV rebuild."""
    t = map_objects(u)[0]
    t.allowed += [(0x53432bd0, 0x53432df4), (0x5343474c, 0x5343479c),
                  (0x53660548, 0x536605c8), (0x5365106c, 0x536511dc)]
    obj = t.read(TEMP+4*(index+1), 4)
    child = t.read(obj+148, 4)
    live = windows(t, obj)
    normal = transfer(t, obj)
    t.write(child+11, 1, 6)
    require(transfer(t, obj) is None, 'Unexpected format 6 transfer')
    t.write(child+11, 1, 8)
    relabel = transfer(t, obj)
    t.write(child+11, 1, 5)
    t.r[6] = obj
    t.r[13:15] = STACK+0xff00, EXIT
    t.run(0x5343474c, (0x5343479c,))
    require(packing(t, obj)['format'] == 8, 'Calibration setter')
    changed = windows(t, obj)
    request = transfer(t, obj)
    t.r[0] = TEMP
    t.r[13:15] = STACK+0xff00, EXIT
    t.run(0x53664ca4)
    restored = packing(t, obj)
    require(restored['format'] == 5 and transfer(t, obj) == normal, 'LV rebuild')
    return dict(map=index, live_windows=live, calibration_windows=changed,
                live=normal, relabel_only=relabel, calibration=request, rebuilt=restored)


def samples(u):
    counts = {str(i): n for i in range(256) if (n := byte_count(u, i, 2048)) is not None}
    t = map_objects(u)[0]
    formats = [packing(t, t.read(TEMP+4*(i+1), 4))['format'] for i in range(18)]
    selectors = sorted(s for k, group in mode_check(u).items() if k != 'error' for s in group)
    codes = [0, 30, 32, 80, 128, 65535]
    modes = {str(s): live_mode(u, s) for s in selectors}
    for code in codes:
        require(all(live_mode(u, s, code) == modes[str(s)] for s in selectors),
                'Drive choice changed with event +12')
    return dict(bytes_per_2048=counts, histogram=consumers(u), lv_formats=formats,
                event_values=codes, selector_to_drive=modes,
                still_drives=[still(u, b)['drive']['mode'] for b in (12, 14)],
                controls=[calibration(u, i) for i in (4, 16, 3)], measured_adc_bits=None)
