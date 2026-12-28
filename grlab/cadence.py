"""IIIx timing arguments, recording feedback and exact 24 Hz controls in RAM."""
from fractions import Fraction
from math import ceil

from .continuity import Trial, schedule
from .imaging import EXIT, STACK, TEMP
from .liveview import hwords
from .movie import CONTEXT, STATE, sync_table
from .reader import require
from .recording import SP, message

PARENT = TEMP+0x3000
EVENT = TEMP+0x4000
OBJECT = TEMP+0x5000
SERVICE = TEMP+0x42000
COUNTS = CONTEXT+40680
ACCUM = 0x55085268


def setup(u, selector, flag, *, base=None):
    """Replay the timing branch following drive selection. Skip service calls."""
    t = sync_table(u)
    if base is not None:
        # Counterfactual period only. This does not set a sensor window.
        if selector == 29:
            require(base in (710, 739, 740, 1479, 1480), 'Unexpected wide timing control')
            record = t.read(TEMP+24+4*22, 4)
            t.write(record+6, 2, base)
            t.write(record+8, 2, base//2)
        else:
            require(selector == 1 and base in (2959, 2960), 'Unexpected base control')
            t.write(t.read(TEMP+24+4*6, 4)+6, 2, base)
    t.allowed += [(0x5364d54c, 0x5364d5a0), (0x5371a0d8, 0x5371a118),
                  (0x5371fa08, 0x5371fc00), (0x5371f884, 0x5371fa04),
                  (0x5313e860, 0x5313e870), (0x5313e894, 0x5313e8a4),
                  (0x5364c364, 0x5364c394), (0x5364c488, 0x5364c4c8),
                  (0x5371a0b8, 0x5371a0c8), (0x5371fe58, 0x5371fe9c),
                  (0x5371ae7c, 0x5371ae8c), (0x5371a140, 0x5371a150),
                  (0x5371ffa0, 0x53720040)]
    t.write(CONTEXT+2656, 4, STATE)
    t.write(STATE+12, 4, PARENT)
    t.write(STATE+2384, 4, selector)
    t.write(STATE+2378, 1, flag)
    t.write(PARENT+24, 4, TEMP)
    t.write(EVENT, 4, selector)
    for off in (184, 188, 192, 196, 200):
        t.write(TEMP+off, 4, OBJECT)
    t.write(OBJECT, 4, OBJECT+256)
    t.r[:3] = STATE, EVENT, flag
    t.r[13:15] = SP, EXIT
    pc = 0x5364d54c
    for fn in (0x5371a118, 0x5364ce48, 0x537edf1c):
        t.run(pc, (fn,))
        pc = t.r[14]
    for pos in (0x5371fb10, 0x5371fb24, 0x5371fb8c, 0x5371fb9c):
        t.run(pc, (pos,))
        if pos == 0x5371fb8c:
            vertical = [t.read(t.r[1]+off, 4)+1 for off in (8, 12)]
        pc = pos+4
    t.run(pc, (0x537edf4c,))
    t.run(t.r[14], (0x5371f8d4,))
    t.run(0x5371f8d8, (0x537ec45c,))
    t.run(t.r[14], (0x537ec338,))
    pc = t.r[14]
    if flag:
        t.run(pc, (0x5371f998,))
        pc = 0x5371f99c
    t.run(pc, (0x536bca48,))
    require(t.r[0], 'Horizontal argument assertion')
    t.run(t.r[14], (0x537ec950,))
    horizontal = hwords(t, t.r[1], 2)
    sync = t.read(TEMP+180, 4)
    fields = hwords(t, t.read(TEMP+24+4*sync, 4), 6)

    def getter(pc):
        t.r[0], t.r[13:15] = STATE, [SP, EXIT]
        t.run(pc)
        return t.r[0]

    lines, clocks, khz, extra = map(getter, (0x5364c364, 0x5364c498, 0x5364c4b8, 0x5364c490))
    require(sum(vertical) == lines*fields[2] and fields[3] == lines, 'Timing split')
    require(clocks == (fields[5]*fields[2] if flag else horizontal[0]*fields[2]),
            'Line clock discrepancy')
    return t, dict(selector=selector, sync=sync, flag=flag, vertical=vertical,
                   horizontal=horizontal, lines=lines, clocks_per_line=clocks,
                   kHz=khz, extension_lines=extra)


def setter(t):
    """Test the scope of the fixed-index setter through all 39 getters."""
    def counts():
        values = []
        for i in range(39):
            t.r[:2], t.r[14] = [PARENT, i], EXIT
            t.run(0x5371a0b8)
            values.append(t.r[0])
        return values

    before = counts()
    t.r[:2], t.r[14] = [PARENT, 2960], EXIT
    t.run(0x5371a0c0)
    after = counts()
    return [[i, a, b] for i, (a, b) in enumerate(zip(before, after)) if a != b]


def feedback(t, count):
    """Follow service +1688 through the update packet and two dispatchers."""
    t.allowed += [(0x534f722c, 0x534f72d8), (0x53500618, 0x5350076c),
                  (0x535008c0, 0x535008d4), (0x5343cf0c, 0x5343d11c),
                  (0x5343f9e4, 0x53440068)]
    t.areas += [(0x550878f8, bytearray(16)), (0x5508793c, bytearray(4))]
    t.write(0x5508793c, 4, 1)  # Assume the producer is ready.
    t.write(SERVICE+1688, 8, count)
    t.r[:2], t.r[13:15] = [SERVICE, EVENT], [SP, EXIT]
    t.run(0x534f722c, (0x53830eb4,))
    first = t.r[6]
    t.r[0] = OBJECT
    t.run(t.r[14], (0x53831434,))
    # Omit queueing. Pass the actual stack packet to the next dispatcher.
    second = t.read(t.r[1], 4)
    t.write(OBJECT+76, 4, CONTEXT)
    t.write(CONTEXT, 4, OBJECT+256)
    t.r[0] = OBJECT
    t.run(0x5343cf0c, (0x5343d118,))
    obj, code, payload = t.r[:3]
    require(obj == CONTEXT and payload == 0x550878f8, 'Packet routing')
    message(t, code, payload)
    require(t.read(COUNTS+16, 8) == count, 'Event count truncated')
    return dict(messages=list(map(hex, (first, second, code))),
                rate=[t.read(COUNTS+8, 8), t.read(COUNTS, 8)], counter=count)


def interval(t, count, *, busy=False):
    """Run one controller decision. Translate the vector and 64-bit arithmetic."""
    t.steps = 0
    t.write(COUNTS+16, 8, count)
    t.r[0], t.r[13:15] = CONTEXT, [SP, EXIT]
    if t.run(0x53446cdc, (0x53446d38, 0x53446d48)) == 0x53446d38:
        # VMOV.I32 D16,#0 and VSTR D16,[R10].
        t.run(0x53446d3c, (0x53446d44,))
        require(t.r[10] == ACCUM, 'Controller accumulator')
        t.write(ACCUM, 8, 0)
    if t.run(0x53446d48, (0x53446e84, 0x53446d88)) == 0x53446e84:
        # Add the extension times the number of intervening events.
        t.write(ACCUM, 8, t.read(ACCUM, 8)+(count-t.r[8])*t.r[0])
        t.r[12] = t.read(t.r[11]-72, 4)
        t.run(0x53446d5c, (0x53446d88,))
    # 0x53446d88..0x53446e2c. Scale by (128 - 4 + 1)*8 and round
    # half upwards before unsigned division. Test counts fit in 64 bits.
    base, clocks, khz = t.r[8], t.r[9], t.r[14]
    fp = t.r[11]
    n = t.read(fp-52, 8)
    denominator = clocks*t.read(fp-60, 4)
    numerator = n*t.r[5]*1000*khz
    require(n == count and max(numerator+denominator//2, base*n) < 2**64
            and denominator > 0, 'Unsupported count or rate')
    goal = (numerator+denominator//2)//denominator
    actual = base*n+t.read(ACCUM, 8)
    t.r[0:2] = goal & 0xffffffff, goal >> 32
    t.r[8:10] = actual & 0xffffffff, actual >> 32
    # Compare cumulative line counts, then observe the requested second
    # interval minus one. Omit device calls and assume a successful change.
    stop = t.run(0x53446e30, (EXIT, 0x5371ffd8))
    command = None
    if stop != EXIT:
        t.r[0] = int(busy)
        if t.run(0x5371ffdc, (EXIT, 0x53720008)) != EXIT:
            command = t.r[1]+1
            t.r[0] = 1
            t.run(t.r[14], (0x5364c504,))
    return actual, goal, t.read(CONTEXT+36864+3753, 1), command


def controller(u, flag, rate, base, *, selector=1):
    """Initialise the interval test with one fixed rate and clock branch."""
    t, args = setup(u, selector, flag, base=base)
    t.areas.append((ACCUM, bytearray(8)))
    t.allowed += [(0x53446c94, 0x53446d88), (0x53446e30, 0x53446ec8)]
    t.write(COUNTS, 8, rate[1])
    t.write(COUNTS+8, 8, rate[0])
    return t, args, Fraction(args['clocks_per_line']*1000, args['kHz'])


def control(u, flag, rate, *, base=None, busy_every=0, selector=1):
    t, args, step = controller(u, flag, rate, base, selector=selector)
    desired = Fraction(1_000_000*rate[1], rate[0])
    elapsed, on, changes = [Fraction(0)], 0, set()
    test_queue = selector == 1 and base == 2959
    minute = 1440 if selector == 1 else 60*rate[0]//rate[1]
    for n in range(1, minute*(2 if test_queue else 1)+1):
        actual, goal, enabled, command = interval(t, n, busy=bool(busy_every and n % busy_every == 0))
        require(actual == args['lines']*n + args['extension_lines']*on
                and abs(goal*step-desired*n) <= step/2, 'Timing controller diverged')
        elapsed.append(actual*step)
        if command is not None:
            require(command == args['vertical'][1]+enabled*(t.read(TEMP+222, 2)-t.read(TEMP+220, 2)),
                    'Inconsistent second vertical interval')
            changes.add(command)
        on += enabled
    error = max(abs(v-i*desired) for i, v in enumerate(elapsed))
    result = dict(flag=flag, rate=rate, base=args['lines'], busy_every=busy_every,
                  periods=n, extended_intervals=(actual-n*args['lines'])//args['extension_lines'],
                  second_lengths=sorted(changes), maximum_error_to_request_us=round(float(error), 3),
                  error_to_60s_us=round(float(elapsed[minute]-60_000_000), 3))
    if test_queue:
        queue, _ = schedule(Trial(copy=1500), [round(x) for x in elapsed[:-1]])
        result['square_queue'] = queue
    return result


def gate(t):
    """Vary only the status at the existing post-send decision."""
    t.allowed += [(0x5344c760, 0x5344c78c), (0x5344c864, 0x5344c878)]
    rows = []
    for status in (1, 0):
        message(t, 0x4010024, status)
        t.r[6], t.r[11] = CONTEXT, STACK+0x8000
        stop = t.run(0x5344c760, (0x53446cdc, 0x5344c540))
        rows.append(dict(status=status, controller_called=stop == 0x53446cdc))
    return rows


def timing(u, recorded):
    """Use the service rate from the ordinary second recording message."""
    packet = feedback(recorded, 1440)
    require(packet['rate'] == [24000, 1001], 'Unexpected native rate')
    rows = []
    for selector in (6, 36, 1, 2, 4, 29, 30):
        for flag in (0, 1):
            t, settings = setup(u, selector, flag)
            rows.append(settings)
    # At 24 Hz there can be no more than this many whole clock cycles
    # per horizontal argument, before any blanking or other overhead.
    limits = []
    for row in rows:
        if row['selector'] == 29:
            cycles, hz = row['clocks_per_line'], row['kHz']*1000
            limits.append(dict(flag=row['flag'], minimum_2160_us=round(2160*cycles*1e6/hz, 3),
                               cycles_per_line_at_most=hz//(24*2160),
                               clocks_per_half_line_at_most=hz//(24*2160*2),
                               lines_in_one_frame=hz//(24*cycles)))
    bounds = []
    for row in rows:
        if row['selector'] == 1:
            target = Fraction(row['kHz']*1000, row['clocks_per_line']*24)
            bounds.append(set(range(ceil(target)-row['extension_lines'], int(target)+1)))
    common = sorted(set.intersection(*bounds))
    require(common == [2959], 'Recheck the shared base for the two clocks')
    return dict(feedback=packet, post_send_gate=gate(recorded),
                mode_arguments=rows, setter_changes=setter(t), uhd_limits=limits,
                map3_controller=[control(u, flag, rate) for flag in (0, 1)
                                 for rate in (packet['rate'], [24, 1])],
                synthetic_only=dict(common_base=common,
                                    controls=[control(u, flag, [24, 1], base=base, busy_every=busy)
                                              for base, busy in ((2960, 0), (2959, 0), (2959, 7))
                                              for flag in (0, 1)]))
