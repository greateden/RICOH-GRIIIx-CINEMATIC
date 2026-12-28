"""IIIx movie finish fragments. All queues, objects, frames and I/O are synthetic."""
from contextlib import contextmanager

from .imaging import EXIT, STACK, TEMP
from .movie import CONTEXT
from .reader import require
from .recording import SECOND, message

SERVICE = TEMP+0x200000
MEDIA = SERVICE+0x1000
AUX = SERVICE+0x3000
CLEAR, SIGNAL, WAIT = 0x536ad3ac, 0x536ad2f4, 0x536ad464


@contextmanager
def task(t, depth, *args):
    """Preserve the interrupted fragment's registers. Tasks share RAM only."""
    require(depth in range(4) and len(args) <= 4, 'Unexpected stack or arguments')
    saved = t.r[:], t.z, t.n, t.c, t.vf
    t.r = [0]*16
    t.z = t.n = t.c = t.vf = False
    t.r[:len(args)] = args
    t.r[13:15] = STACK+0x8000-depth*0x1000, EXIT
    try:
        yield
    finally:
        t.r, t.z, t.n, t.c, t.vf = saved


def prepare_service(t):
    t.allowed += [(0x5323c410, 0x5323c428), (0x532379b4, 0x53237a08),
                  (0x5322adfc, 0x5322aecc),
                  (0x5343a2bc, 0x5343a7c0), (0x53500260, 0x53500578),
                  (0x534f6f60, 0x534f6f84), (0x534fe500, 0x534fe608),
                  (0x5366dcb0, 0x5366dcf8), (0x534fe710, 0x534fe72c),
                  (0x534feb4c, 0x534feba4), (0x534fed10, 0x534fee50),
                  (0x534fb4c0, 0x534fb65c), (0x534fbe14, 0x534fbe88),
                  (0x534ff4b8, 0x534ff4e4), (0x534ff874, 0x534ff9c8),
                  (0x534ffeac, 0x534ffebc), (0x53500618, 0x53500770),
                  (0x535008ac, 0x53500910), (0x5343cf0c, 0x5343d190),
                  (0x5343d324, 0x5343d330), (0x5343d560, 0x5343d56c),
                  (0x534fc97c, 0x534fcaf0), (0x534fcb28, 0x534fcbf0),
                  (0x5369beec, 0x5369c0b0), (0x5369c3c4, 0x5369c3ec),
                  (0x53699ebc, 0x53699f98), (0x53697d00, 0x53697fac),
                  (0x536982a8, 0x536982b8), (0x536984c0, 0x53698500),
                  (0x5369f3f0, 0x5369f400), (0x535a6c88, 0x535a6cb4),
                  (0x535a4c1c, 0x535a4d04), (0x535a76a4, 0x535a77c4),
                  (0x53698434, 0x5369846c), (0x53698644, 0x53698688),
                  (0x53697a68, 0x53697ad0), (0x534f5860, 0x534f58f8),
                  (0x534f5aa8, 0x534f5ab8), (0x536977dc, 0x53697804),
                  (0x536974a0, 0x536974a8), (0x536974d0, 0x536974d8),
                  (0x5361bfbc, 0x5361bfc4), (0x5361bde8, 0x5361be04),
                  (0x5361d204, 0x5361d230), (0x5361bb18, 0x5361bb20),
                  (0x5361d6b4, 0x5361d79c), (0x5361dadc, 0x5361db8c),
                  (0x5361dc18, 0x5361dc20), (0x5361d93c, 0x5361d9c8),
                  (0x53698068, 0x5369807c), (0x53698770, 0x53698794),
                  (0x53698808, 0x53698810), (0x535873ec, 0x53587414),
                  (0x5359d8c8, 0x5359d8e8), (0x5359d8f8, 0x5359d938),
                  (0x5359d9e8, 0x5359da20), (0x5359dd90, 0x5359ddd0)]
    t.areas.extend([(SERVICE, bytearray(0x5000)), (0x55085000, bytearray(0x30)),
                    (AUX+229376+3224, bytearray(5))])
    t.write(0x55085024, 4, 1)  # Static payload already constructed.
    for offset, value in ((64, AUX+256), (88, MEDIA), (96, AUX+512), (1440, AUX)):
        t.write(SERVICE+offset, 4, value)
    # Supply singleton instances and their children. Replay the constructor
    # table stores and both bindings on the allocated media object.
    with task(t, 1, AUX+768):
        t.r[5] = MEDIA
        t.run(0x536977dc, (0x53697804,))
        require(t.read(MEDIA+4, 4) == 0x53d61480, 'Media observer')
        t.run(0x5361bde8)
        t.r[4], t.r[5] = AUX+1024, 0
        t.run(0x5361d204, (0x5361d230,))
        t.write(AUX+768+4, 4, AUX+1024)
        t.write(AUX+1024+52, 4, AUX+1152)
        t.write(AUX+1152, 4, AUX+1184)
        t.r[4] = AUX+640
        t.run(0x5359d8c8, (0x5359d8e8,))
        t.r[4] = AUX+2560
        t.run(0x535a6c88, (0x535a6cb4,))
        require(t.read(AUX+2560, 4) == 0x53d33ff0, 'Contents service table')
        t.write(AUX+640+12, 4, AUX+2560)  # Supplied volume 1.
        t.write(MEDIA+584+20, 4, 1)
        t.r[0], t.r[5] = AUX+576, MEDIA
        t.write(AUX+576+4, 4, AUX+640)
        t.run(0x536974a0, (0x536974a8,))
        t.write(AUX+576+4, 4, AUX+768)
        t.run(0x536974d0, (0x536974d8,))
        require(t.read(MEDIA+2456, 4) == AUX+640 and t.read(MEDIA+2472, 4) == AUX+768,
                'Media services')
    t.write(AUX, 4, AUX+1280)
    t.write(AUX+4, 4, SERVICE)
    t.write(AUX+20, 4, AUX+1536)
    t.write(AUX+76, 4, CONTEXT)
    t.write(CONTEXT, 4, AUX+1792)
    t.write(SERVICE+4, 4, AUX+2048)


def start_service(t):
    """Selected start stores, using the actual rate code from the second send."""
    with task(t, 0, SERVICE, SECOND):
        t.run(0x534fe500, (0x534fe53c,))
        t.run(0x534fe5e8, (0x534fe604,))
        t.run(0x534fe710, (0x534fe714,))
        t.run(0x534fe718, (0x534fe72c,))
        require((t.v.w(0x534feb48), t.v.w(0x534feb74)) == (0xf2c00010, 0xed400b02),
                'Service counter initialisation')
        t.run(0x534feb4c, (0x534feb74,))
        t.write(t.r[0]-8, 8, 0)  # VMOV/VSTR of zero
        t.run(0x534feb78, (0x534feba4,))
        require(t.read(SERVICE+1444, 4) == 1, 'Service start fields')
        return t.read(SERVICE+1560, 4)


def request(t):
    """Supply controller state 1. Omit queue delivery between the two dispatchers."""
    controller = AUX+4096
    with task(t, 0, controller):
        t.write(controller+2176, 1, 1)
        t.run(0x5323c410, (0x5320d160,))
        require(t.read(controller+2176, 1) == 2, 'Controller stop state')
        t.r[0] = AUX  # Omit the two singleton lookups.
        t.run(0x532379e4, (0x538310e4,))
        event = t.read(t.r[1], 4)
        require(event == 0x42410806 and not t.read(t.r[1]+4, 8), 'Stop event')
    with task(t, 0, AUX, event):
        t.run(0x5343a2bc, (0x53830eb4,))
        t.r[0] = AUX
        t.run(t.r[14], (0x5383132c,))
        packet = t.r[1]
        code, arg = t.read(packet, 4), t.read(packet+4, 4)
        require(code == 0x4b441004 and not t.read(arg, 1), 'Normal stop packet')
        t.r[:3], t.r[13:15] = [AUX, code, arg], [STACK+0x8000, EXIT]
        t.run(0x53500260, (0x534f529c,))
        t.r[0] = AUX
        t.run(t.r[14])
        require(t.read(SERVICE+1447, 1) == 1 and not t.read(SERVICE+1260, 4), 'Stop bit')
        return hex(code)


def boundary(t, remaining, *, seed=False, midway=None):
    """Supply the starting position once. Further increments come from the replay."""
    size = t.read(SERVICE+1560, 4)
    require(0 < remaining <= size, 'Invalid group position')
    if seed:
        t.write(SERVICE+1284, 4, size-remaining)
        t.write(SERVICE+1596, 2, 1)
        t.write(SERVICE+1472, 8, 1)
    require(t.read(SERVICE+1284, 4) == size-remaining, 'Group position')
    with task(t, 0, SERVICE, 1):
        pc = 0x534fee18
        while True:
            stop = t.run(pc, (0x5366ef40, 0x534f5818, 0x534fb47c, 0x53500618, 0x534fdf6c, EXIT))
            if stop in (EXIT, 0x53500618):
                break
            if stop == 0x5366ef40:
                require(t.read(t.r[13], 4) == int(remaining == 1), 'Last submission flag')
            if stop == 0x534fdf6c:
                require(midway is not None and t.r[14] == 0x534fedf8 and t.r[0] == SERVICE,
                        'Unexpected mid-group helper')
                t.r[0] = midway(t)
            pc = t.r[14]
        if stop == EXIT:
            return None
        require(t.r[1] == 0x30a1006 and not t.read(SERVICE+1444, 1), 'Group end')
    # Supply the completed output count to the separate output-side branch.
    t.write(SERVICE+1288, 4, size)
    with task(t, 0):
        t.r[4] = SERVICE
        t.run(0x534fbe14, (0x534fb8dc,))
        t.run(t.r[14], (SIGNAL,))
        require(t.r[:2] == [SERVICE+108, 1], 'Finish wake-up')
        return t.r[1]


def finish_gate(t, event):
    """Keep the three drain checks. A blocked service reschedules itself."""
    with task(t, 0):
        t.r[3], t.r[6], t.r[7] = event, SERVICE+108, SERVICE
        stop = t.run(0x534ff4b8, (0x534ff4e4, SIGNAL, 0x534ff890))
        if stop == SIGNAL:
            require(t.r[:2] == [SERVICE+108, 1], 'Expected re-signal')
            t.run(t.r[14], (0x536b404c,))
            return dict(ready=False, retry_argument=t.r[0])
        return dict(ready=stop == 0x534ff890)


def notice(t, first):
    """Retain the two message translations, omitting scheduling and virtual dispatch."""
    with task(t, 0):
        t.r[7], t.r[11] = SERVICE, t.r[13]-4
        t.r[8] = t.r[11]-56
        t.r[13] -= 144
        t.write(t.r[11]-76, 4, SERVICE+1264)
        t.run(0x534ff890 if first else 0x534ff918, (0x53500618,))
        code = t.r[1]
        t.run(0x53500618, (0x53830eb4,))
        t.r[0] = AUX
        t.run(t.r[14], (0x53831434,))
        packet = t.r[1]
        intermediate = t.read(packet, 4)
        t.r[:2] = AUX, packet
        t.run(0x5343cf0c, (0x5343d18c,))
        require(t.r[0] == CONTEXT, 'Movie callback receiver')
        reply = t.r[1]
    message(t, reply)
    return list(map(hex, (code, intermediate, reply)))


def writer_command(t, command):
    """Stop at the queue send with an allocated synthetic command packet."""
    require(t.r[3] == {0: 0x5361bb94, 3: 0x5361bb18}[command], 'Writer method')
    packet = AUX+3456
    with task(t, 2, *t.r[:4]):
        t.write(packet, 4, AUX+3488)
        t.write(packet+12, 4, AUX+3520)
        pc = t.r[3]
        while True:
            stop = t.run(pc, (0x536b2880, 0x53587414, 0x536bca48, 0x536af300))
            if stop == 0x536af300:
                break
            if stop == 0x536bca48:
                require(t.r[0], 'First service assertion')
            t.r[0], pc = (packet if stop == 0x536b2880 else 0), t.r[14]
        queue = t.r[0]
        require(t.r[1] == packet and t.read(packet+4, 4) == command
                and t.read(packet+8, 4) == MEDIA+4, 'Writer command')
        return queue, packet


@contextmanager
def writer_dispatch(t, command):
    """Supply queue delivery. Stop at the selected writer method."""
    queue, packet = writer_command(t, command)
    with task(t, 3, queue, packet):
        pc = t.read(t.read(queue, 4)+12, 4)
        require(pc == 0x5361dc18, 'First service dispatcher')
        for target in (0x536bca48, 0x536bca48, 0x5361d998 if command else 0x5361da98):
            t.run(pc, (target,))
            require(t.r[0], 'First service dispatch assertion')
            pc = t.r[14]
        yield


def first_reply(t, close):
    """Follow the method at media +2472, through command 3 and its listener."""
    with writer_dispatch(t, 3):
        t.r[0] = close.writer_result(t)
        t.run(0x5361d99c, (0x5361db88,))
        require(t.r[:3] == [MEDIA+4, 0x74002, AUX+1024+60] and t.r[12] == 0x53698808,
                'First service listener')
        code, status = t.r[1], t.read(t.r[2]+4, 1)
        t.run(t.r[12], (SIGNAL,))
        require(t.r[:2] == [MEDIA+4596, 524288], 'First media signal')
        return code, status, t.r[1]


def contents_reply(t, index, close):
    """Route create, close or information through the volume selector and queue."""
    target = t.r[12] if index == 2 else t.r[3]
    require(target == (0x5359d938, 0x5359d9e8, 0x5359dd90)[index], 'Contents router')
    with task(t, 2, *t.r[:4]):
        t.run(target, (0x535877dc,))
        t.r[0] = 0  # Supply ordinary routing after the two external getters.
        methods = (0x535a4a90, 0x535a4c1c, 0x535a76a4)
        target = t.run(0x5359d914, methods)
        require(t.r[0] == AUX+2560 and target == methods[index],
                'Contents service selection')
        packet = AUX+3328
        t.write(packet, 4, AUX+3360)
        t.write(packet+12, 4, AUX+3392)
        pc = target
        while True:
            stop = t.run(pc, (0x536b2880, 0x53587414, 0x536bca48, 0x536af300,
                              0x535a7314, 0x536ad584))
            if stop == 0x536af300:
                break
            if stop == 0x536bca48:
                require(t.r[0], 'Contents assertion')
            t.r[0] = packet if stop == 0x536b2880 else 0
            pc = t.r[14]
        require(t.r[1] == packet and t.read(packet+8, 4) == MEDIA+4, 'Contents listener')
        command = t.read(packet+4, 4)
        table = 0x53d34240 + (command-3)*20
        require(command == (1, 3, 14)[index]
                and t.v.w(table) == command, 'Contents command')
        if index == 1:
            require(t.read(AUX+3392, 4) == MEDIA+584 and t.v.w(table+8) == 0x535a9690,
                    'CloseCreateContents event')
        if close is not None:
            with task(t, 3, t.r[0], packet):
                close.dispatch(t, MEDIA, AUX, command)
        return t.v.w(table+4)


def media_callback(t, code, status):
    """Inject a reply at the media observer. Record its event group and mask."""
    with task(t, 2, MEDIA, code, AUX+2304):
        t.write(t.r[2]+4, 1, status)
        t.run(0x53697e4c, (SIGNAL,))
        require(t.r[0] == MEDIA+4596, 'Media event group')
        return t.r[1]


def media_request(t, packet, statuses, result, close):
    """Follow the media dispatch to its callback. Stop before each virtual call."""
    with task(t, 1, MEDIA, packet):
        pc, signal = 0x5369beec, None
        while True:
            stop = t.run(pc, (0x53699f08, 0x53699f5c, 0x53697d98, WAIT, CLEAR, 0x5369c0ac,
                              0x536b1cf4, 0x536b1e48, 0x5359f0bc, 0x5359f0e4, 0x5369c3d4))
            if stop == 0x5369c0ac:
                require(t.r[0] == SERVICE+4, 'Media reply receiver')
                return t.r[1]
            if stop == 0x5369c3d4:
                result['inner_return'] = t.r[0]
                t.run(stop, (0x53697d00,))
                pc = 0x53697d00
                continue
            if stop in (0x53699f08, 0x53699f5c, 0x53697d98):
                i = (0x53699f08, 0x53699f5c, 0x53697d98).index(stop)
                if i == 0 and close is not None:
                    code, close.first_status, signal = first_reply(t, close)
                else:
                    code = 0x74002 if i == 0 else contents_reply(t, i, close)
                result['requested_replies'].append(hex(code))
                if close is not None:
                    require(statuses[i] is None, 'Ambiguous reply source')
                    if i:
                        signal = close.signal
                elif statuses[i] is None:
                    signal = None
                else:
                    signal = media_callback(t, code, statuses[i])
                pc = stop+4
                continue
            if stop == WAIT:
                require(t.r[0] == MEDIA+4596, 'Media wait group')
                result['waits'].append(t.r[1])
                if signal is None:
                    return None
                require(t.r[1] == signal, 'Media signal mismatch')
                signal = None
                t.r[0] = 1
            if stop == 0x5359f0bc:
                t.write(t.r[0], 28, 0)  # No actual contents information supplied.
            pc = t.r[14]


def finalise(t, statuses=(0, 0, 0), *, suppress=False, close=None):
    """Stop before an unsatisfied wait. Omit metadata, arithmetic and device calls."""
    result = dict(waits=[], requested_replies=[], resumed=False)
    with task(t, 0, SERVICE):
        pc = 0x534fc97c
        while True:
            stop = t.run(pc, (0x534fc2bc, 0x534fc690, 0x53140dc0, CLEAR, 0x536af300))
            if stop == 0x536af300:
                break
            pc = t.r[14]
        packet = t.r[1]
        require(t.read(packet+12, 4) == 0x800008, 'Media command')
        reply = media_request(t, packet, statuses, result, close)
        result['media_reply'] = hex(reply) if reply else None
        if reply is None:
            return result
        with task(t, 1, SERVICE, reply):
            t.run(0x534f5860, (SIGNAL,))
            group = t.r[:2]
        # Resume after the omitted 64-bit calculation with a zero result.
        t.r[0] = 0
        t.run(0x534fcb28, (WAIT,))
        require(t.r[:2] == group == [SERVICE+108, 0x40000], 'Service signal mismatch')
        result['service_wait'] = t.r[1]
        if suppress:
            return result
        t.r[0] = 1
        pc = t.r[14]
        while True:
            stop = t.run(pc, (CLEAR, 0x534f90b0, 0x534f9a4c, 0x53698810, 0x534f9214,
                              0x534f936c, 0x5366ecc0, 0x5366f838, EXIT))
            if stop == EXIT:
                break
            t.r[0:2], pc = [0, 0], t.r[14]
        result['resumed'] = True
        return result
