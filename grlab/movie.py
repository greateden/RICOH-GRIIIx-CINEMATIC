"""Bounded IIIx 1.71 movie, synchronisation and Bayer probes. No device I/O."""
from struct import iter_unpack

from . import logv2, recipes
from .diagnostics import diagnostics
from .imaging import BASE, EXIT, RAM, SITE, STACK, TEMP, ImageTest, View
from .liveview import hwords, map_objects, mode_check
from .reader import require


def direct_sites(u):
    """Aligned A32 B/BL candidates in the RTOS image, excluding indirect calls."""
    targets = {0x5343e49c: 'select', 0x53451f64: 'dispatch', 0x534520fc: 'lookup',
               0x536682f8: 'debug_output'}
    found = {name: [] for name in targets.values()}
    for i, (op,) in enumerate(iter_unpack('<I', u.read(BASE, u.end))):
        if op & 0x0e000000 != 0x0a000000 or op >> 28 == 15:
            continue
        pc = BASE + 4*i
        dest = pc + 8 + 4*(((op & 0xffffff) ^ 0x800000) - 0x800000)
        if dest in targets:
            found[targets[dest]].append(hex(pc))
    return found


def sync_table(u):
    """Construct all 39 sync records in temporary memory."""
    t = ImageTest(u, [(0x5371ede8, 0x5371f5d4), (0x5364b7dc, 0x5364b814),
                      (0x5371a9fc, 0x5371aa0c), (0x5371aa1c, 0x5371ab88),
                      (0x5371f7d8, 0x5371f83c), (0x5371f728, 0x5371f740)])
    t.r[4] = TEMP
    pc = 0x5371ede8
    for i in range(39):
        t.run(pc, (0x536b2880,))
        require(t.r[0] == 12, 'Sync record size')
        t.r[0] = TEMP+0x1000+i*12
        pc = t.r[14]
    t.run(pc, (0x5371f5d4,))
    require(t.read(t.read(TEMP, 4)+44, 4) == 0x5371f7d8, 'VSync method')
    return t


def timing(u, *, maps=(3, 4, 5, 10, 11, 15, 16)):
    """Follow the VSync getter to its VFP tail."""
    t = sync_table(u)
    scale, clk1, divisor, clk0 = u.nums(0x5371f7b8, 4, 'd')
    require((scale, clk1, divisor, clk0) == (1e6, 49152, 1000, 54000), 'VSync constants')

    state = TEMP+0x2000
    t.write(state+12, 4, state+0x1000)
    t.write(state+0x1000+24, 4, TEMP)
    result = {}
    dispatch = mode_check(u)
    for key in map(str, maps):
        for selector in dispatch[key]:
            t.write(state+2384, 4, selector)
            row = dict(map=int(key), sync=None, period_us=[])
            result[str(selector)] = row
            for flag in (0, 1):
                t.write(state+2378, 1, flag)
                t.r[0], t.r[13], t.r[14] = state, STACK+0xff00, EXIT
                if t.run(0x5364b7dc, (0x5371f7d8, 0x5371ab88)) == 0x5371ab88:
                    break
                row['sync'] = t.r[1]
                t.run(0x5371f7d8, (0x5371f740,))
                record, lines, clocks = t.r[:3]
                require(record == t.read(TEMP+24+4*row['sync'], 4), 'Sync record')
                # Translate the two floating-point branches at 0x5371f740.
                # Both truncate the line period to integer ns before scaling.
                line = (t.read(record+10, 2)*t.read(record+4, 2)/clk1 if flag
                        else clocks/clk0)
                row['period_us'].append(int(lines*int(line*scale)/divisor))
    return result


# Reserve separate regions after the 18 map objects for the large state structures.
CONTEXT, MAPS = TEMP+0x25000, TEMP+0x30000
EVENT, STATE = TEMP+0x3d000, TEMP+0x3e000
DEBUG, CONFIG, SIZE = TEMP+0x3f000, TEMP+0x40000, TEMP+0x41000
SYSTEM = TEMP+0x48000


def initialise(t, movie, zoom):
    """Replay the idle mode request, then enter the separate start routine."""
    t.allowed.extend([(0x53442378, 0x5344249c), (0x53442550, 0x534425a0),
                      (0x534499d8, 0x53449a30), (0x53449dac, 0x53449e44)])
    t.write(CONTEXT+1832, 4, 0)
    t.write(SIZE+5, 1, 0)
    t.r[:3] = CONTEXT, int(movie), 0
    t.r[13] = STACK+0xff00
    t.run(0x53442424, (0x5343f764,))
    t.run(t.r[14], (0x534557a8,))
    t.run(t.r[14], (0x5344249c,))
    require(t.read(SIZE+5, 1) == 1, 'Initial size byte')
    # Skip the intervening tasks, event registrations and zoom calculation.
    t.r[0], t.r[1], t.r[13] = CONTEXT, EVENT, STACK+0xff00
    t.run(0x534499d8, (0x53449a30,))
    require(t.read(t.r[8]+3808, 1) == movie, 'Start mode flag')
    t.write(t.r[5]+3680, 2, zoom)


def run_selection(t, setting, pc, end):
    # Keep system overrides 49 and 73 off. Supply a zeroed settings object.
    while True:
        stop = t.run(pc, (0x53657728, 0x5354d3bc, end))
        if stop == end:
            return
        t.r[0] = setting if stop == 0x5354d3bc else SYSTEM
        pc = t.r[14]


def start(t, setting, movie, fixed, zoom):
    """Leave the initial current selector and its map in the same context."""
    t.allowed = [(0x5344b368, 0x5344b3c4), (0x53444f7c, 0x53445028),
                 (0x5343e49c, 0x5343e66c), (0x53451f64, 0x53452124),
                 (0x53664a94, 0x53664abc), (0x536685e0, 0x5366864c),
                 (0x5344c530, 0x5344c540), (0x536577f8, 0x53657804)]
    for offset, ptr in [(2656, STATE), (2672, TEMP+0x47000), (2700, SIZE), (2704, DEBUG),
                        (2708, TEMP+0x44000), (2712, MAPS), (2720, MAPS)]:
        t.write(CONTEXT+offset, 4, ptr)
    t.write(MAPS+28, 4, TEMP)
    t.write(DEBUG+16, 1, int(fixed is not None))
    t.write(DEBUG+20, 4, fixed or 0)
    t.write(EVENT+1334, 1, int(movie))
    t.write(EVENT+1348, 2, zoom)
    t.write(EVENT+0xff0, 4, EVENT)

    initialise(t, movie, zoom)
    run_selection(t, setting, 0x53449dac, 0x5366c61c)
    t.run(t.r[14], (0x53449e44,))  # Omit display setup.
    initial = t.read(STATE+2384, 4)
    obj = t.read(MAPS+1644, 4)
    require(initial == t.read(STATE+2388, 4), 'Initial selectors disagree')
    return initial, obj


def select(t, setting, movie=True, fixed=None, zoom=256, current=0):
    """Compare the start and change branches under the same synthetic settings."""
    initial, obj = start(t, setting, movie, fixed, zoom)

    t.write(STATE+2384, 4, current)
    t.write(STATE+2388, 4, 0)
    t.write(MAPS+1644, 4, 0)
    t.r[6], t.r[10] = CONTEXT, EVENT
    gate = t.run(0x5344c530, (0x5344c540, 0x5344c558))
    require((gate == 0x5344c558) == movie, 'UpdateMovieSequence gate')
    t.r[4], t.r[10], t.r[13] = CONTEXT, EVENT+0xff0, STACK+0xff00
    run_selection(t, setting, 0x5344b368, 0x5344b3c4)
    require(initial == t.read(STATE+2388, 4) and obj == t.read(MAPS+1644, 4),
            'Selection changed between the start and change branches')
    index = [t.read(TEMP+4*(k+1), 4) for k in range(18)].index(obj)
    return initial, index


def configure(t, setting):
    """SetupMovieConfig with the same settings return used for selection."""
    t.allowed = [(0x534410f4, 0x5344122c), (0x5366c5c4, 0x5366c61c),
                 (0x536577f8, 0x53657804)]
    t.r[4], t.r[5] = CONFIG, CONTEXT
    t.run(0x534410f4, (0x53657728,))
    t.r[0] = SYSTEM
    t.run(t.r[14], (0x5354d3bc,))
    t.r[0] = setting
    t.run(t.r[14], (0x5354d444,))
    t.r[0] = 0
    t.run(t.r[14], (0x534411d8,))
    return hwords(t, CONFIG+2, 6)


def codec(t, config=CONFIG):
    """Feed the synthetic configuration to the movie and H.264 consumers."""
    service = TEMP+0x42000
    t.allowed = [(0x534fe57c, 0x534fe5e8), (0x5366e060, 0x5366e0cc),
                 (0x5366dc34, 0x5366dc7c), (0x534fbe90, 0x534fbf2c),
                 (0x534fbf2c, 0x534fc008), (0x534fec68, 0x534fec84),
                 (0x5366e1f4, 0x5366e228), (0x5365eed8, 0x5365ef70),
                 (0x5366e60c, 0x5366e688), (0x5366dcb0, 0x5366dcf8),
                 (0x5366e104, 0x5366e10c), (0x5366e70c, 0x5366e720),
                 (0x5366e7ac, 0x5366e8c4), (0x5366e8d0, 0x5366e8e0),
                 (0x5366e25c, 0x5366e2f0), (0x5366d9ac, 0x5366da70),
                 (0x5366db94, 0x5366dc00), (0x5365e840, 0x5365e8d0),
                 (0x5365e918, 0x5365ea14), (0x5365ee10, 0x5365eea4)]
    t.r[2], t.r[4], t.r[5], t.r[9] = 0, service, config, 0
    t.r[13] = STACK+0xff00
    t.run(0x534fe57c, (0x534fe5e8,))
    rate = [t.read(service+n, 4) for n in (1548, 1552)]
    # Capture source and destination dimensions before the vector maths.
    t.r[0], t.r[1] = service, config
    t.run(0x534fec68, (0x534fc008,))
    source = [t.r[9], t.r[8], t.r[5], t.r[6]]
    sizes = hwords(t, t.r[11]-56, 4)
    # Resume at the caller. Omit service start-up, waits and hardware calls.
    encoder = TEMP+0x4a000
    t.write(service+104, 4, encoder)
    t.write(service+64, 4, TEMP+0x43000)
    t.write(encoder+40, 2, 0)
    t.write(encoder+20, 4, TEMP+0x43100)
    t.r[4], t.r[5], t.r[13] = service, config, STACK+0xff00
    t.run(0x534fec6c, (0x5366e688,))
    t.run(0x5366e70c, (0x5366e720,))
    t.r[7] = t.r[0]
    t.run(0x5366e7ac, (0x5366e8c4,))
    t.run(0x5366e8d0, (0x5365e8d0,))
    t.r[7], t.r[8], t.r[11] = t.r[2], 0, STACK+0x8000
    t.run(0x5365e918, (0x5365ea14,))
    return dict(rate=rate, source=source, sizes=sizes, codec_id=t.r[9],
                stride=t.read(t.r[11]-1148, 4))


def movie(t):
    rows = []
    for setting in (2, 1, 0):
        selector, index = select(t, setting)
        fields = configure(t, setting)
        rows.append(dict(setting=setting, selector=selector, map=index,
                         config=fields, **codec(t)))
        if setting in (2, 1):
            # Changing only the requested dimensions must not count as UHD.
            t.write(CONFIG+2, 2, 3840)
            t.write(CONFIG+4, 2, 2160)
            require(codec(t)['sizes'] == rows[-1]['sizes'], 'Codec size follows config')
    # Check all possible size bytes, including the default branch.
    sizes = set()
    for value in range(256):
        t.write(SIZE+5, 1, value)
        wh = []
        for pc in (0x5366c5c4, 0x5366c5f4):
            t.r[0], t.r[14] = SIZE, EXIT
            t.allowed = [(0x5366c5c4, 0x5366c61c)]
            t.run(pc)
            wh.append(t.r[0])
        sizes.add(tuple(wh))
    controls = []
    for fixed in (None, 0, 17, 4, 5):
        selector, index = select(t, 2, movie=False, fixed=fixed)
        fields = configure(t, 2)
        controls.append(dict(fixed=fixed, selector=selector, map=index, config=fields))
        for setting in (2, 1):
            require(select(t, setting, fixed=fixed, current=selector) == (3-setting, 3),
                    'Unexpected fixed movie selection')
    zoom = {str(z): list(select(t, 2, fixed=0, zoom=z)) for z in (256, 257, 2048)}
    return dict(movie=rows, start_matches_change=True, uhd_fields_change_codec_sizes=False,
                size_pairs=[list(s) for s in sorted(sizes)],
                non_movie=controls, movie_zoom=zoom)


def log_context(u, v):
    # Isolate the look experiment from the manual movie bit-rate changes.
    plan, triples, entry, length, _ = recipes.build(u, v, logv2.generate(u))
    trial = View(plan.apply(u.image), 'IIIx')
    return look_context(trial, triples[0], entry, length, recipes.VIVID, 0)


def look_context(trial, triplet, entry, length, slot, level):
    """Select an active curve triplet in the same test RAM as the movie."""
    t = map_objects(trial)[0]
    t.areas.append((RAM, bytearray(trial.read(RAM, trial.size))))
    look = TEMP+0x50000
    t.areas.append((look+0x38a98, bytearray(1)))  # Only the activation flag.
    t.allowed = [(entry, entry+length), (SITE, SITE+20)]
    t.r[1], t.r[6], t.r[7] = slot, CONTEXT, CONFIG
    t.write(CONFIG+0x77c, 1, slot)
    t.write(CONFIG+0x786, 1, level if slot == recipes.YELLOW else 0)
    t.write(CONFIG+0x787, 1, level if slot == recipes.GREEN else 0)
    t.write(CONTEXT+0x2d0, 4, look)
    t.run(SITE, (SITE+20,))
    require(t.read(look+0x38a98, 1) == 4, 'Look activation')
    require([t.read(recipes.LIB+36+4*k, 4) for k in range(3)] == triplet, 'Look triplet')
    return t


def routes(u, v):
    require((u.model, v.model) == ('IIIx', 'IV'), 'Expected IIIx and IV')
    raw = diagnostics(u, map_objects(u)[0])
    stock = movie(map_objects(u)[0])
    t = log_context(u, v)
    require(movie(t) == stock, 'Movie path changed with Log selected')
    return dict(camera_tested=False, direct_sites=direct_sites(u), **stock,
                log_v2_matches_stock=True, sync=timing(u), bayer=raw)
