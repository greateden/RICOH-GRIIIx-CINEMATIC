"""Non-RAW size, timing and field controls. No peripheral or file output."""
from copy import deepcopy
from fractions import Fraction

from .cadence import OBJECT, PARENT, control, setup
from .imaging import EXIT, STACK, TEMP
from .liveview import hwords, map_objects
from .movie import SYSTEM, codec, log_context, sync_table
from .precision import live_mode, still
from .provision import after_sizes, provision, stored
from .reader import require
from .recording import SECOND, blocked, transition
from .samples import samples
from .uhd import driver, geometry


def wide_line_times(u):
    """Use untruncated clock ratios. Compare map 12 with both wide maps."""
    lines = []
    for selector in (29, 30, 31):
        times = []
        for flag in (0, 1):
            r = setup(u, selector, flag)[1]
            times.append(Fraction(1000*r['clocks_per_line'], r['kHz']))
        lines.append(times)
    require(lines[0] == lines[1] == lines[2], 'Revisit the wide timing bound')
    return lines[0]


def still_bound(u):
    """Even a true sensor window would need to fit these two still timings."""
    index = still(u, 14)['sync']
    t = sync_table(u)
    f = hwords(t, t.read(TEMP+24+4*index, 4), 6)
    _, clk1, _, clk0 = u.nums(0x5371f7b8, 4, 'd')
    times = [Fraction(f[0]*1000, int(clk0)), Fraction(f[2]*f[5]*1000, int(clk1))]
    return dict(sync=index, lines=f[3], period_us=[round(float(f[3]*x), 3) for x in times],
                maximum_rows_24=[1_000_000//(24*x) for x in times],
                active_1080_us=[round(float(1080*x), 3) for x in times])


def limit(width, height, multiple=2):
    """Largest exact 16:9 rectangle with both dimensions divisible by multiple."""
    k = min(width//16, height//9)//multiple*multiple
    return [16*k, 9*k]


def budgets(times):
    """i denotes fields/s. Keep paired 4:2:0 field heights even."""
    rows = {}
    for name, hz, fields in [('24p', 24, 1), ('48i', 48, 2), ('50i', 50, 2),
                             ('50p', 50, 1), ('24i', 24, 2)]:
        period = Fraction(1_000_000, hz)
        capacity = [period//x for x in times]
        usable = min(capacity)*fields
        rows[name] = dict(events_per_second=hz, paired_or_whole_per_second=hz//fields,
                          period_us=round(float(period), 3), rows_per_event=capacity,
                          uhd_rows_per_event=2160//fields,
                          uhd_us=[round(float(x*2160/fields), 3) for x in times],
                          uhd_max_line_us=round(float(period*fields/2160), 6),
                          optimistic_420=limit(6000, usable, 2*fields))
    candidates = []
    for w, h in ((1920, 1080), (2304, 1296), (2464, 1386), (2560, 1440),
                 (2624, 1476), (2688, 1512), (3072, 1728), (3840, 2160)):
        candidates.append(dict(size=[w, h], active_us=[round(float(x*h), 3) for x in times],
                               spare_lines_at_24=[n-h for n in rows['24p']['rows_per_event']],
                               blocks_16=((w+15)//16)*((h+15)//16),
                               yuv420_MBps_at_24=w*h*36/1e6))
    budget = min(rows['24p']['rows_per_event'])
    return dict(line_us=[round(float(x), 6) for x in times], rates=rows, candidates=candidates,
                aligned_16_at_24=limit(6000, budget, 16),
                sensitivity_79_extra_rows=limit(6000, budget-79))


def block(t):
    """Read the argument block after byte swapping, before the omitted service."""
    return t.read(TEMP+0x4b000, 1152).to_bytes(1152, 'little')


def grid(data):
    return [int.from_bytes(data[i:i+2], 'big') for i in (920, 922)]


def sweep(u):
    classes = {}
    for i in range(256):
        row = geometry(u, i)
        if row['class_accepted']:
            classes[str(i)] = [row['index'], *row['sizes'][:2]]
    t = map_objects(u)[0]
    transition(t)
    after_sizes(t, provision(t))
    # Driver arguments are set anew in each independent RAM copy. Share only ROM.
    def trial(index, code, **kw):
        j = deepcopy(t, {id(u): u})
        row = driver(j, index, code, **kw)
        return row, block(j)

    counts, explicit, clocks = {}, {}, {}
    for i in range(256):
        r, data = trial(i, 4)
        if not r['accepted_prefix']:
            continue
        counts[str(i)] = r['blocks']
        x, y = grid(data)
        if x or y:
            require(x*y == r['blocks'] and r['mode'] == '0x10f' and data[41] == 0x73,
                    'Explicit grid and independent count disagree')
            explicit[str(i)] = [x*16, y*16]
    for code in range(256):
        r, _ = trial(37, code)
        if r['accepted_prefix']:
            clocks[str(code)] = r['timing_fields']
    differences = {}
    for index in (0, 13, 29, 37):
        original = trial(index, 4)[1]
        for code in (8, 9, 11, 31, 39):
            r, data = trial(index, code)
            require(r['timing_fields'] == clocks[str(code)], 'Rate code differs')
            differences[f'{index}/{code}'] = [j for j in range(1152) if original[j] != data[j]]
    r, data = trial(37, 4, grid=(160, 90))
    require(grid(data) == [160, 90] and r['blocks'] == counts['37'], 'Grid control')
    return dict(admitted_class_index_width_height=classes, blocks_at_clock4=counts,
                explicit_grid_times_16=explicit, index37_timing_fields=clocks,
                differing_bytes_from_clock4=differences,
                forced_1440_grid=dict(grid=grid(data), counted=r['blocks'], required=160*90))


def window(t, selector, w, h, index):
    """Try source margins, then independent planes, then an independent index."""
    r = transition(t, override=selector)
    sw, sh = r['config'][-2:]
    margins = [(sw-w)//2, (sh-h)//2]
    require(all(v >= 0 and v % 2 == 0 for v in margins), 'Unaligned source control')
    for i, value in enumerate(margins):
        t.write(SECOND+14+2*i, 2, value)
    output = codec(t, SECOND)
    require(output['source'][2:] == [w, h], 'Source window')
    # Hypothetical contiguous 4:2:0 planes with a 16-row padded height.
    size = w*((h+15)//16*16)
    replacement = [[w, size, size//2]]*2 + [[1024, 589824, 294912]]
    fields = provision(t, replacement)
    r0 = after_sizes(t, fields)['generated']
    forced = driver(t, index, 4)
    require(stored(t) == fields, 'Unexpected plane change')
    return dict(applied=r['applied'], margins=margins, source=output['source'][2:],
                destination=output['sizes'][:2], plane_control=fields[0],
                automatic=[r0['index'], r0['clock_code'], r0['blocks']],
                forced=[index, forced['blocks']], forced_grid=grid(block(t)))


def sources(u, v):
    controls = []
    for selector, w, h, index in ((29, 2560, 1440, 35), (30, 3072, 1728, 37),
                                  (31, 3072, 1728, 37), (29, 3840, 2160, 13)):
        result = window(map_objects(u)[0], selector, w, h, index)
        require(window(log_context(u, v), selector, w, h, index) == result,
                'GR-Log v2 changed a window control')
        controls.append(result)
    t = map_objects(u)[0]
    stock = transition(t)
    sizes = []
    for x, y in ((100, 56), (40, 22), (40, 23), (0, 0)):
        t.write(SECOND+14, 2, x)
        t.write(SECOND+16, 2, y)
        out = codec(t, SECOND)
        w, h = out['source'][2:]
        sizes.append(dict(margins=[x, y], source=[w, h], even_16_9=limit(w, h),
                          destination=out['sizes'][:2]))
    return dict(stock=stock['applied'], map3=sizes, wide=controls, log_matches=True)


def fast(u):
    """Look for existing fast routes, including the rejected map 16 selector."""
    rows = []
    veto = blocked(u)
    for s in (17, 6, 3, 4, 31):
        periods = []
        for flag in (0, 1):
            r = setup(u, s, flag)[1]
            periods.append(round(1000*r['lines']*r['clocks_per_line']/r['kHz'], 3))
        denied = any(s in group for group in veto.values())
        source = None
        if not denied:
            source = transition(map_objects(u)[0], override=s)['codec_source'][2:]
        rows.append(dict(selector=s, period_us=periods, veto=denied,
                         source_with_24p_override=source))
    return rows


def alternate_phase(u, drive, action, seed):
    """Exercise the non-movie vertical setup actions with option 101 off."""
    t = sync_table(u)
    t.allowed += [(0x5371a150, 0x5371a35c), (0x5371fa08, 0x5371fc20),
                  (0x536577f8, 0x53657804)]
    t.write(PARENT+33, 1, drive)
    t.write(PARENT+24, 4, TEMP)
    for off in (188, 200):
        t.write(TEMP+off, 4, OBJECT)
    t.write(OBJECT, 4, OBJECT+256)
    t.write(TEMP+226, 2, seed)
    t.r[:2] = PARENT, action
    t.r[13:15] = STACK+0xff00, EXIT
    t.run(0x5371a150, (0x53657728,))
    t.r[0] = SYSTEM
    t.run(t.r[14], (0x5371fa08,))
    sync, phase = t.r[1:3]
    t.run(0x5371fa08, (0x537edf1c,))
    t.run(t.r[14], (0x5371fb10,))
    t.run(0x5371fb14, (0x5371fb24,))
    t.run(0x5371fb28, (0x5371fb8c,))
    # Raw service arguments, before the +1 used in cadence.setup.
    return [sync, phase, t.read(t.r[1]+8, 4), t.read(t.r[1]+12, 4)]


def phases(u):
    rows = []
    for selector in (6, 36, 1, 29, 30, 31):
        mode = live_mode(u, selector)
        t, r = setup(u, selector, 0)
        require(t.read(TEMP+214, 1) == 0, 'Vertical phase changed')
        alt = [alternate_phase(u, mode, a, seed) for a in (1, 2) for seed in (100, 200)]
        rows.append(dict(selector=selector, drive=mode, normal_sync=r['sync'],
                         normal_phase=0, alternate_sync_phase_and_raw_fields=alt))
    return rows


def wide_feedback(u, times):
    """Test both branches against each other's candidate periods for one minute."""
    rows = []
    for hz in (24, 48, 50):
        bases = sorted({1_000_000//(hz*x) for x in times})
        for base in bases:
            for flag in (0, 1):
                rows.append(control(u, flag, [hz, 1], base=base, busy_every=7, selector=29))
    return rows


def scan(u, v):
    times = wide_line_times(u)
    return dict(camera_tested=False, samples=samples(u), still_14=still_bound(u),
                alternate_phases=phases(u), driver=sweep(u),
                windows=sources(u, v), fast=fast(u), timing=budgets(times),
                synthetic_wide_feedback=wide_feedback(u, times))
