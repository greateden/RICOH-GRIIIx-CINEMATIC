"""IIIx 1.71 pool registration and small allocation calls in test RAM.

The RTOS services are boundaries. Their results and returned blocks
are supplied. No memory at a physical pool address is accessed.
"""
from .finish import task
from .imaging import EXIT
from .reader import require

SLOT = 0x5536ca90
LIST = 0x5536cad8
OBJECT = 0x5536d020
METHOD = 0x536afe18
CREATE = 0x530513a8
GET = 0x53051b64
PUT = 0x53051f30
# Coordinates within the virtual pool. Only two small bytearrays back these.
BLOCKS = (0x59600100, 0x59600200)


def register(t, result):
    """Replay just the constructor and selector 2 initialisation fragments."""
    t.allowed += [(0x536b5ed4, 0x536b5ee0), (0x536b0738, 0x536b0790),
                  (0x536b5820, 0x536b5864), (0x536b0790, 0x536b0854),
                  (0x536af4f0, 0x536af53c), (METHOD, 0x536aff08),
                  (0x536af550, 0x536af560), (0x536af638, 0x536af708),
                  (0x536b2880, 0x536b28bc)]
    # Initially empty registration and allocation list for this selector.
    t.areas += [(SLOT, bytearray(4)), (LIST, bytearray(8)), (OBJECT, bytearray(40))]
    require(all(t.v.w(p+16) == 0xef000006 for p in (CREATE, GET, PUT)), 'Service boundary')
    with task(t, 2):
        t.run(0x536b5ed4, (0x536b5ee0,))
        require(t.read(t.read(OBJECT, 4)+8, 4) == METHOD, 'Unexpected pool method')
        t.r[11] = t.r[13]+256  # Synthetic caller frame for the isolated setup.
        t.run(0x536b5820, (CREATE,))
        descriptor = t.r[0]
        extent = t.read(descriptor+8, 4)
        require(extent == 2**24-16 and t.read(descriptor+12, 4) == 0x59600000,
                'Pool descriptor')
        t.r[0] = result & 0xffffffff
        t.run(t.r[14], (0x536b5864,))
        registered = t.read(SLOT, 4) == OBJECT
        require(t.r[0] == int(registered) and registered == (result > 0),
                'Registration result')
        if registered:
            require([t.read(OBJECT+k, 4) for k in (4, 12, 20, 28, 32)] ==
                    [2, 2, result, extent, 8], 'Registered pool fields')
        else:
            require(t.read(SLOT, 4) == 0, 'Unexpected registration')
        return dict(create_result=result, registered=registered, descriptor_bytes=extent)


def request(t, size, result, block):
    """Run method +8 with a supplied service status and optional exact-size block."""
    resume = t.r[14]
    require(t.r[:3] == [OBJECT, size, 0] and size in (4, 8, 12, 16, 20, 32, 48, 64, 108, 136), 'Pool request')
    t.run(METHOD, (GET,))
    handle, length, out = t.r[:3]
    require(handle == 1 and length == (size+7)//8*8+40 and not t.read(out, 4),
            'Lower allocation arguments')
    if not result:
        t.areas.append((block, bytearray(length)))
        t.write(out, 4, block)
    t.r[0] = result & 0xffffffff
    if not result:
        # Follow the unlocked list insertion and supply only the trailer copy.
        t.run(t.r[14], (0x53140dc0,))
        require(t.r[:3] == [block+length-8, 0x53d67124, 8], 'Block trailer')
        t.write(t.r[0], 8, t.read(t.r[1], 8))
    t.run(t.r[14], (resume,))
    expected = 0 if result else block+32
    require(t.r[0] == expected, 'Pool method return')
    if not result:
        require(t.read(LIST, 4) == block and t.read(block, 4) == expected
                and t.read(block+4, 4) == length and t.read(block+8, 4) == size
                and expected+size <= block+length-8, 'Block accounting')
    return dict(size=size, service_bytes=length, service_result=result,
                returned_null=not t.r[0])


def pair(t):
    """Two successful requests on the same initially empty, unlocked list."""
    rows = []
    for size, block in zip((12, 108), BLOCKS, strict=True):
        with task(t, 2, size):
            t.run(0x536b2880, (METHOD,))
            require(t.r[14] == EXIT, 'Return through wrapper')
            rows.append(request(t, size, 0, block))
    require(t.read(LIST+4, 4) == BLOCKS[0] and t.read(BLOCKS[0]+16, 4) == BLOCKS[1]
            and t.read(BLOCKS[1]+20, 4) == BLOCKS[0], 'Allocation list')
    return rows


def prepare_release(t):
    """Keep the service and trailer checks on both direct and caller-led paths."""
    t.allowed += [(0x536b0174, 0x536b02ac), (0x536af560, 0x536af568),
                  (0x536af708, 0x536af828),
                  (0x536af8a0, 0x536af8e8)]
    t.areas.append((0x5536cb48, bytearray(4)))
    t.write(0x5536cb48, 4, OBJECT)  # Supply the non-zero initial check only.
    method = t.read(t.read(OBJECT, 4)+12, 4)
    require(method == 0x536b0174, 'Release method')
    return method


def to_put(t, method, block, *, damaged=False):
    """Run the release checks through unlinking. Stop before the RTOS call."""
    trailer = block+t.read(block+4, 4)-8
    t.run(method, (0x536bd594,))
    require(t.r[0] == 1 and t.r[14] == 0x536b01d8, 'Uninitialised service')
    t.run(t.r[14], (0x53140cdc,))
    require(t.r[:3] == [trailer, 0x53d67124, 8], 'Trailer check')
    if damaged:
        t.write(trailer, 1, t.read(trailer, 1) ^ 1)
    t.r[0] = int(t.read(trailer, 8) != t.read(t.r[1], 8))
    stop = t.run(t.r[14], (0x536af828, 0x531413e8))
    if damaged:
        require(stop == 0x536af828 and t.read(LIST, 4) == BLOCKS[1]
                and t.read(LIST+4, 4) == BLOCKS[0], 'Expected trailer diagnostic')
        return dict(diagnostic=hex(stop), released_before_diagnostic=False)
    require(stop == 0x531413e8 and t.r[:3] == [trailer, 0, 8], 'Clear trailer')
    t.write(trailer, 8, 0)
    t.run(t.r[14], (PUT,))
    require(t.r[:2] == [1, block] and not t.read(block, 24), 'Release arguments')


def release(t, order, result, *, damaged=False):
    """Call method +12 explicitly. Stop before any failed diagnostic call."""
    method = prepare_release(t)
    rows = []
    for n, index in enumerate(order):
        block = BLOCKS[index]
        pointer = t.read(block, 4)
        with task(t, 2, OBJECT, pointer, 0):
            diagnostic = to_put(t, method, block, damaged=damaged)
            if diagnostic:
                return diagnostic
            remaining = BLOCKS[order[1]] if n == 0 else 0
            require(t.read(LIST, 4) == t.read(LIST+4, 4) == remaining
                    and (not remaining or not t.read(remaining+16, 8)), 'Release list')
            rc = result if n else 0
            t.r[0] = rc & 0xffffffff
            t.run(t.r[14], (0x536bd594,))
            require(t.r[14] == 0x536b02a0 and t.r[0] == int(not rc), 'Release check')
            rows.append(dict(size=(12, 108)[index], listed_before_service=1-n,
                             service_result=rc, check=t.r[0]))
            if rc:
                break
            t.run(t.r[14])
            require(t.r[0] == 1, 'Successful release return')
    return rows
