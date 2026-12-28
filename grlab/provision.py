"""Replay 24p buffer sizes and timing in temporary RAM. No device I/O."""
from .cadence import timing
from .imaging import STACK, TEMP, ImageTest
from .liveview import map_objects
from .movie import codec, log_context
from .reader import require
from .recording import SECOND, transition
from .uhd import driver

OUTPUTS = (0x240041a0, 0x24004100, 0x24004110)


def triples(t, ptr):
    return [[t.read(ptr+off+j, 4) for j in (0, 4, 8)] for off in (4, 16, 28)]


def stored(t):
    return [[t.read(ptr+12, 2), t.read(ptr+4, 4), t.read(ptr+8, 4)] for ptr in OUTPUTS]


def direct(t, size_class):
    """Run the plane getters and secondary size branches without class admission."""
    if t.v.model == 'IV':
        start, stop = 0x53899d14, 0x53899df4
        t.allowed += [(0x53899c08, 0x53899ccc), (0x5389a244, 0x5389a278)]
    else:
        start, stop = 0x5365e918, 0x5365ea20
        t.allowed += [(0x5365e840, 0x5365e8d0), (0x5365ee10, 0x5365eea4)]
    t.allowed.append((start, stop))
    t.r[7], t.r[8], t.r[11] = TEMP, 0, STACK+0x8000
    t.write(TEMP+28, 1, size_class)
    t.run(start, (stop,))
    return triples(t, t.r[11]-1152)


def provision(t, replacement=None):
    """Continue the IIIx boot fragment through three channel-zero size setters."""
    t.allowed += [(0x5365ea14, 0x5365eb10), (0x536a73c4, 0x536a73d4),
                  (0x537655a4, 0x53765690), (0x530ec190, 0x530ec2a4),
                  (0x530ec594, 0x530ec844), (0x530ecbc8, 0x530ecc84),
                  (0x530ecf78, 0x530ecffc), (0x530f292c, 0x530f29e4),
                  (0x530f5ba8, 0x530f5c60), (0x530f2c30, 0x530f3000),
                  (0x530f15e4, 0x530f19a4)]
    # All addresses including the final output fields are local byte arrays.
    t.areas += [(0x5536e600, bytearray(0xc00)), (0x55058400, bytearray(0xe4)),
                (0x55803d00, bytearray(512)), (0x24004000, bytearray(4096))]
    t.run(0x5365ea14, (0x537655a4,))
    original = triples(t, t.r[2])
    if replacement is not None:
        for i, triple in enumerate(replacement):
            for j, value in enumerate(triple):
                t.write(t.r[2]+4+12*i+4*j, 4, value)
    t.run(0x537655a4, (0x530ec190,))
    require(t.r[:2] == [0, 0x5536f040], 'Unexpected provisioning arguments')
    descriptors = triples(t, t.r[1])
    require(descriptors == (original if replacement is None else replacement),
            'Descriptor changed')
    t.run(0x530ec190, (0x537667b8,))
    # Omit service enable. Only the zeroed channel and unsplit layout are tested.
    t.run(t.r[14], (0x530ecffc,))
    stores = stored(t)
    require(stores == [[stride, a, a+b] for stride, a, b in descriptors], 'Unexpected plane fields')
    return stores


def after_sizes(t, stores):
    """Check downstream mode selection with the size fields still present."""
    t.allowed.extend([(0x53765690, 0x537656c8), (0x5365eadc, 0x5365edc0),
                      (0x537658bc, 0x53765b0c)])
    # Return zero from the unfinished provisioning routine. Restore its
    # caller's stack frame and skip the same auxiliary copies as encoder().
    fp = t.r[11]
    require(t.read(fp, 4) == 0x53765690, 'Unexpected provisioning return')
    t.r[0], t.r[13], t.r[11] = 0, fp+4, t.read(fp-4, 4)
    t.run(0x53765690, (0x53140dc0,))
    t.run(0x53765afc, (0x530de314,))
    ptr = t.r[1]
    require(ptr == 0x5536ef74, 'Driver argument')
    index, clock = t.read(ptr, 4), t.read(ptr+20, 4)
    native = driver(t, index, clock)
    forced = driver(t, 13, 4)
    require(stored(t) == stores, 'Driver changed the size fields')
    return dict(generated=native, substituted=forced)


def pipeline(u, v):
    require((u.model, v.model) == ('IIIx', 'IV'), 'Expected IIIx and IV')
    iv = direct(ImageTest(v, []), 3)
    fallback = direct(ImageTest(u, []), 3)
    ordinary = map_objects(u)[0]
    stock = transition(ordinary)
    stores = provision(ordinary)
    log = log_context(u, v)
    require(transition(log) == stock and provision(log) == stores, 'Log v2 changed boot sizes')
    windows, consumer = [], None
    for setting in (0, 17):
        for look, substitution in (('standard', None), ('GR-Log v2', None), ('standard', iv)):
            t = log_context(u, v) if look == 'GR-Log v2' else map_objects(u)[0]
            row = transition(t, setting, retain=True)
            t.write(SECOND+14, 2, 1080)
            t.write(SECOND+16, 2, 920)
            output = codec(t, SECOND)
            require(output['source'][2:] == [3840, 2160] and output['codec_id'] == 0,
                    'Window did not reach the service')
            fields = provision(t, substitution)
            observed = after_sizes(t, fields)
            if consumer is None:
                consumer = observed
            require(observed == consumer, 'Different downstream mode or clock')
            if substitution is None:
                require(fields == stores, 'Source crop changed the plane arguments')
            windows.append(dict(look=look, applied=row['applied'], window=output['source'][2:],
                                dimensions_substituted=substitution is not None, stores=fields))
    return dict(camera_tested=False, stock_map=stock['applied'], stock_stores=stores,
                log_v2_stock_matches=True,
                iv_class3=iv, iiix_class3_direct=fallback, windows=windows,
                common_driver_results=consumer,
                timing=timing(u, ordinary))
