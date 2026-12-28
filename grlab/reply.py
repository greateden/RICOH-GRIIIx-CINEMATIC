"""IIIx 1.71 start notification up to the RTOS send and a separate listener trial."""
from .finish import AUX, SERVICE, task
from .imaging import EXIT, TEMP
from .movie import CONTEXT
from .reader import require
from .recording import SECOND

RATE = 0x55087538
GUARD = 0x55087938
ROUTES = 0x55371294
QUEUE = TEMP+0x310000
ENVELOPE = QUEUE+0x200
RECEIVED = QUEUE+0x300
REPLY = CONTEXT+32768+3706


def bind(t):
    """Supply a populated route table, sender and unfiltered queue, never an OS handle."""
    t.allowed += [(0x534ff3ec, 0x534ff4f4), (0x534ff6e4, 0x534ff780),
                  (0x5366dc34, 0x5366dc7c), (0x5366e060, 0x5366e0cc),
                  (0x535008e8, 0x535008fc), (0x53831434, 0x5383143c),
                  (0x5382ffc8, 0x53830020), (0x53829418, 0x53829470),
                  (0x538291ec, 0x538292cc), (0x5313e87c, 0x5313e894),
                  (0x53828fd0, 0x53829100), (0x536adf18, 0x536ae0d8),
                  (0x5343d56c, 0x5343d594), (0x5343d240, 0x5343d258)]
    t.areas += [(RATE, bytearray(16)), (GUARD, bytearray(4)), (ROUTES, bytearray(4)),
                (0x5536ca80, bytearray(8)), (QUEUE, bytearray(0x400))]
    table, bucket, entry = QUEUE+32, QUEUE+64, QUEUE+96
    sender, allocator = QUEUE+128, QUEUE+160
    for addr, value in ((GUARD, 1), (AUX+1536, sender), (sender, 73),
                        (ROUTES, table), (table, bucket), (table+4, 4),
                        (bucket+4, bucket+24), (bucket+24, entry), (entry+4, 1),
                        (entry+8, QUEUE), (QUEUE, QUEUE+16), (QUEUE+20, 29),
                        (0x5536ca80, allocator), (0x5536ca84, allocator+4),
                        (allocator, allocator+8), (allocator+16, allocator+24)):
        t.write(addr, 4, value)
    # The +28 listener method is the same dispatcher used by recording.message.
    t.write(CONTEXT, 4, 0x53c24e58)
    require(t.read(0x53c24e58+28, 4) == 0x5343f9e4, 'Live View reply method')


def send(t, result):
    """Supply start result, route registration, timestamp and allocation. Stop before send."""
    bind(t)
    with task(t, 0, SERVICE):
        t.run(0x534ff3ec, (0x534ff528,))
        t.r[3] = 16  # Isolated wake bit at the service dispatch.
        t.run(0x534ff4b8, (0x534fe500,))
        require(t.r[:2] == [SERVICE, SERVICE+1504], 'Start service argument')
        resume = t.r[14]
        with task(t, 1):
            # Reuse the second configuration for the two rate getters only.
            t.r[4:6] = SERVICE, SECOND
            t.run(0x534fe5c8, (0x534fe5e8,))
        t.r[0] = result
        t.run(resume, (0x534ff738,))
        require(t.v.w(0x534ff738) == 0xf2c00010 and t.v.w(0x534ff770) == 0xedc40b02,
                'Start counter initialisation')
        t.run(0x534ff73c, (0x534ff770,))
        require(t.r[4] == RATE, 'Rate payload')
        t.write(RATE+8, 8, 0)  # Vector store of zero.
        t.run(0x534ff774, (0x53500618,))
        code = t.r[1]
        require(code == 0x30a1004 and t.r[3] == RATE, 'Start notification')
        t.run(0x53500618, (0x53830eb4,))
        t.r[0] = AUX  # Supplied singleton as in finish.notice.
        t.run(t.r[14], (0x53829418,))
        key = t.r[0]
        require(key == 1, 'Queue lookup key')
        t.run(0x53829418, (0x53828fd0,))
        require(t.r[0] == QUEUE, 'Queue association')
        t.run(0x53828fd0, (0x53829050,))
        require(t.v.w(0x53829050) == 0xf2c00010 and t.v.w(0x53829058) == 0xec532b30
                and t.v.w(0x5382905c) == 0xe16021f8, 'Timestamp initialisation')
        t.r[0] = t.r[11]-68
        t.write(t.r[0], 8, 0)
        t.run(0x53829060, (0x536b3234,))
        t.write(t.r[0], 4, 101)  # Marker only, no time unit.
        pc = t.r[14]
        for stop in (0x536bd594, 0x536bd594, 0x536adfd8):
            t.run(pc, (stop,))
            if stop == 0x536bd594:
                require(t.r[0] == 1, 'Queue service check')
                pc = t.r[14]
        require(t.r[1] == 36, 'Queue envelope size')
        t.r[0] = ENVELOPE
        t.run(0x536adfdc, (0x53052170,))
        fields = [t.read(ENVELOPE+4*i, 4) for i in range(9)]
        require(t.r[:2] == [29, ENVELOPE] and fields ==
                [0, 2, 0x2c480804, result ^ 1, RATE, 101, 73, 0, 0], 'RTOS send arguments')
        return dict(start_result=result, service=hex(code), lookup=key, packet=hex(fields[2]),
                    argument=fields[3], rate=[t.read(RATE+i, 4) for i in (0, 4)])


def deliver(t):
    """Inject delivery of the seven payload words. Follow both indirect calls."""
    for offset in range(0, 28, 4):
        t.write(RECEIVED+offset, 4, t.read(ENVELOPE+8+offset, 4))
    with task(t, 1, AUX, RECEIVED):
        pc = t.v.w(0x53c24d50)
        require(pc == 0x5343cf0c, 'Packet listener')
        calls = []
        for site in (0x5343d584, 0x5343d118):
            t.run(pc, (site,))
            require(t.r[0] == CONTEXT and t.r[3] == 0x5343f9e4, 'Reply receiver')
            calls.append(hex(t.r[1]))
            t.r[14] = site+4
            t.run(t.r[3], (site+4,))
            pc = site+4
        t.run(pc, (EXIT,))
        require(calls == ['0x4010023', '0x4010024'], 'Reply order')
        return dict(callbacks=calls, rate=[t.read(CONTEXT+40680+i, 4) for i in (0, 8)],
                    ready=t.read(REPLY, 1), status=t.read(REPLY+1, 1))
