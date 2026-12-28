"""Follow the IIIx codec's 24p size and rate fields into synthetic driver RAM."""
from .imaging import EXIT, STACK, TEMP, ImageTest
from .liveview import hwords
from .movie import sync_table
from .reader import require


def geometry(v, size_class):
    """Compare the two models' active and padded getters and driver index."""
    iv = v.model == 'IV'
    width, height, end = ((0x5389a4ac, 0x5389a4ec, 0x5389a574) if iv else
                          (0x5365eed8, 0x5365ef08, 0x5365ef70))
    start, stop = (0x5389a000, 0x5389a068) if iv else (0x5365ec2c, 0x5365ec5c)
    t = ImageTest(v, [(width, end), (start, stop)])
    pairs = []
    for active in (1, 0):
        for pc in (width, height):
            t.r[1:3] = active, size_class
            t.run(pc)
            pairs.append(t.r[0])
    t.r[7], t.r[11], t.r[2] = TEMP, STACK+0x8000, 0
    t.write(TEMP+28, 1, size_class)
    t.run(start, (stop,))
    # The codec boot routine separately requests a stride and two plane sizes.
    planes = []
    getters = (0x53899c08, 0x53899c48, 0x53899c8c) if iv else (0x5365e840, 0x5365e870, 0x5365e8a0)
    t.allowed.append((getters[0], 0x53899ccc if iv else 0x5365e8d0))
    for pc in getters:
        t.r[1:3] = 0, size_class
        t.r[14] = EXIT
        t.run(pc)
        planes.append(t.r[0])
    result = dict(sizes=pairs, index=t.read(t.r[11]-1080, 1), stride_and_planes=planes)
    if not iv:
        # A direct getter call can bypass the earlier class check.
        t.allowed.append((0x5366e1f4, 0x5366e228))
        t.r[1], t.r[14] = size_class, EXIT
        result['class_accepted'] = t.run(0x5366e1f4, (EXIT, 0x5366e228)) == EXIT
        if result['class_accepted']:
            require(t.r[0] == size_class, 'Class remapped')
    return result


def comparison(v):
    """Follow the IV class 3 index into two independent IV consumers."""
    row = geometry(v, 3)
    t = ImageTest(v, [(0x530fb3bc, 0x530fb3d0), (0x530fb774, 0x530fb7b4),
                      (0x530f0778, 0x530f07a0)])
    base, index = 0x55076600, 0x55838fc8
    t.areas.extend([(base, bytearray(4)), (index, bytearray(4))])
    t.r[11] = STACK+0x8000
    t.write(t.r[11]-52, 4, TEMP)
    t.write(TEMP, 4, row['index'])
    t.write(base, 4, TEMP+0x1000-v.w(0x55001480))
    t.run(0x530fb3bc, (0x530fc114,))
    t.write(t.r[11]-36, 4, TEMP+128)
    t.write(index, 4, row['index'])
    t.run(0x530f0778, (0x530f0b40,))
    return dict(**row, mode_bits=hex(t.read(TEMP+0x1000+904, 2)),
                blocks=t.read(t.r[11]-16, 4))


def window(t, config, sizes):
    """After retaining map 10 or 11, try a central UHD crop in synthetic RAM."""
    service = TEMP+0x42000
    require(hwords(t, config+10, 2) == [6000, 4000] and t.read(config+30, 1), 'Crop input')
    for i, margin in enumerate((1080, 920)):
        t.write(config+14+i*2, 2, margin)
    t.r[:2] = service, config
    t.r[13] = STACK+0xff00
    t.run(0x534fbf2c, (0x534fc008,))
    fp = t.r[11]
    original = hwords(t, fp-56, 4)
    # Separate intervention. Substitute the four dimensions, no IV code.
    for i, value in enumerate(sizes):
        t.write(fp-56+i*2, 2, value)
    t.allowed.append((0x534fc008, 0x534fc0e4))
    t.run(0x534fc008, (0x534fc018,))
    # VDUP.32 followed by VSHR.S64 #32 preserves the positive width minus one.
    t.run(0x534fc01c, (0x534fc028,))
    t.run(0x534fc02c, (0x534fc050,))
    t.write(fp-84, 8, t.r[0])
    t.run(0x534fc054, (0x534fc0b4,))
    t.write(fp-68, 8, t.r[8] + (t.r[9] << 32))  # STRD
    t.run(0x534fc0b8, (0x534fc0dc,))
    t.r[:2] = t.read(fp-68, 4), t.read(fp-64, 4)  # LDRD
    t.run(0x534fc0e0, (0x534fc0e4,))
    return dict(source=hwords(t, service+400, 4), original_output=original,
                forced_padded_active_offset=hwords(t, service+424, 6))


def driver(t, index, clock_code, *, grid=None):
    """Use the 24p movie settings with explicit size and timing codes.

    All putative output addresses are backed by private, zeroed test buffers.
    Stop before the final 1152-byte service call. No hardware is contacted.
    """
    slot = 0x55803e34
    fields = TEMP+0x4b000
    # Use channel zero and a fresh buffer, including the offset from the image.
    t.write(0x55058400, 4, fields-t.v.w(0x550014c0))
    t.write(fields, 1152, 0)
    t.write(0x5536ef74, 4, index)
    t.write(0x5536ef74+20, 4, clock_code)
    t.r[:2] = 0, 0x5536ef74
    t.r[13:15] = STACK+0xf000, EXIT
    t.allowed = [(0x530de314, 0x530ea114), (0x530d5158, 0x530d51a8),
                 (0x530da310, 0x530da930)]
    if t.run(0x530de314, (0x530dbbdc, 0x530ea118)) == 0x530ea118:
        return dict(index=index, accepted_prefix=False)
    require(t.read(slot, 4) == index, 'Driver index was not stored')
    # Omit the peripheral setup call. Read rate and mode before byte swapping.
    t.run(t.r[14], (0x530e5f04,))
    clocks = [t.read(t.r[11]-offset, 4) for offset in (20, 24)]
    halves = [part for value in clocks for part in (value >> 16, value & 0xffff)]
    require(hwords(t, fields+104, 4) == halves, 'Timing pair')
    mode = t.read(fields+904, 2)
    if grid is not None:
        # Counterfactual only. Leave the independent block-count selector intact.
        require(index == 37 and hwords(t, fields+920, 2) == [192, 108], 'Grid control')
        for i, value in enumerate(grid):
            t.write(fields+920+2*i, 2, value)
    t.run(0x530e5f04, (0x53766750,))
    require(t.r[:2] == [fields, 1152], 'Unexpected driver block')
    # Separate buffer-size consumer of the previously stored index.
    t.r[11] = STACK+0x8000
    t.write(t.r[11]-36, 4, TEMP+0x48000)
    t.write(TEMP+0x48000, 4, 0)
    t.run(0x530da310, (0x530da930,))
    return dict(index=index, accepted_prefix=True, clock_code=clock_code,
                timing_fields=clocks, mode=hex(mode),
                blocks=t.read(t.r[11]-16, 4))


def encoder(t, stock):
    """Continue from the second recording message at the codec boot fragment."""
    t.areas.extend([(0x5536e600, bytearray(0xc00)), (0x55058400, bytearray(0xe4)),
                    (0x55803e34, bytearray(12))])
    t.allowed += [(0x5365ea14, 0x5365edc0), (0x536a73c4, 0x536a73d4),
                  (0x537658bc, 0x53765b0c)]
    # codec() stops before completing boot. Skip memory provisioning and
    # eight auxiliary array copies, retaining the scalar settings.
    t.run(0x5365ea14, (0x537655a4,))
    t.run(t.r[14], (0x53140dc0,))
    t.run(0x53765afc, (0x530de314,))
    require(t.r[1] == 0x5536ef74, 'Driver argument')
    original = t.read(t.r[1], 4)
    clock = t.read(t.r[1]+20, 4)
    rows = [driver(t, i, clock) for i in (original, 13, 29, 7, 41)]
    rows.append(driver(t, 13, 4))
    require((original, clock) == (0, 0) and stock['rate'] == [24000, 1001]
            and rows[0]['timing_fields'] == rows[1]['timing_fields'] == [48000, 1001],
            'Driver timing fields or baseline class changed')
    return dict(stock_class=stock['codec_id'], stock_index=original, movie_rate=stock['rate'],
                driver=rows)


def readout(u):
    """An optimistic necessary line-time bound, even with no blanking."""
    t = sync_table(u)
    scale, clk1, divisor, clk0 = u.nums(0x5371f7b8, 4, 'd')
    require((scale, clk1, divisor, clk0) == (1e6, 49152, 1000, 54000), 'Timing constants')
    rows = []
    for index in (6, 20, 21, 22, 23):
        f = hwords(t, t.read(TEMP+24+4*index, 4), 6)
        line = [int(f[0]/clk0*scale), int(f[2]*f[5]/clk1*scale)]
        rows.append(dict(sync=index, lines=f[3], line_ns=line,
                         max_lines_at_24=[10**9//(24*x) for x in line],
                         us_for_2160=[2160*x//1000 for x in line]))
    # Check for a shorter line in any record sharing the full-width timing
    # multiplier. A match alone would still need a selector and a wide map.
    two_clock = []
    for i in range(39):
        f = hwords(t, t.read(TEMP+24+4*i, 4), 6)
        if f[2] == 2:
            two_clock.append((i, int(f[0]/clk0*scale), int(f[2]*f[5]/clk1*scale)))
    return dict(records=rows, maximum_ns_per_line_without_blanking=10**9//(2160*24),
                multiplier_two=[r[0] for r in two_clock],
                shortest_ns=[min(r[j] for r in two_clock) for j in (1, 2)])
