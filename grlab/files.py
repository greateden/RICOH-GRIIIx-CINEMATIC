"""Follow a IIIx descriptor through two synthetic clips. No storage services run."""
from . import finish, restart
from .contents import Close
from .finish import AUX, CLEAR, MEDIA, SERVICE, WAIT, task
from .imaging import TEMP
from .liveview import map_objects
from .reader import require
from .recording import FLAGS, update

DESCRIPTOR = MEDIA+584
CONTENTS = AUX+2560
MANAGER, HANDLE, BACKEND = AUX+6400, AUX+6656, AUX+6912
WRITER = TEMP+0x320000
DEVICE = WRITER+512
PARAMS = WRITER+1024
SLOTS = 0x55358230


def prepare_files(t):
    finish.prepare_service(t)
    t.allowed += [(0x5369b524, 0x5369b704), (0x5359ebf8, 0x5359ec98),
                  (0x5359eff8, 0x5359f030), (0x5359d938, 0x5359d970),
                  (0x535a4a90, 0x535a4b78), (0x535a886c, 0x535a893c),
                  (0x535a8998, 0x535a89a0), (0x535ab11c, 0x535ab20c),
                  (0x535ab27c, 0x535ab2ac), (0x535a0690, 0x535a06c8),
                  (0x535a05bc, 0x535a0608), (0x535bc5b0, 0x535bc600),
                  (0x535b5bd8, 0x535b5e38), (0x5361c4c0, 0x5361c56c),
                  (0x5361cf8c, 0x5361cfac), (0x5361debc, 0x5361dec8),
                  (0x5361df3c, 0x5361df48), (0x5361d248, 0x5361d254),
                  (0x5361bb94, 0x5361bbc4), (0x5361d254, 0x5361d338),
                  (0x5361dbe0, 0x5361dbf0), (0x5361da38, 0x5361da9c),
                  (0x5361c224, 0x5361c2dc), (0x536130d8, 0x536130e8),
                  (0x53613808, 0x5361385c), (0x5361cac0, 0x5361cb00),
                  (0x5361c570, 0x5361c608), (0x5361c834, 0x5361c88c)]
    t.areas += [(WRITER, bytearray(2048)), (SLOTS, bytearray(20))]
    for address, value in ((CONTENTS+132, MANAGER), (CONTENTS+148, 1), (MANAGER+24, HANDLE),
                           (HANDLE+4, BACKEND), (HANDLE+60, BACKEND+160),
                           (BACKEND, BACKEND+32), (BACKEND+160, BACKEND+192),
                           (PARAMS+28, AUX+7168-465592), (DEVICE, DEVICE+32)):
        t.write(address, 4, value)
    # Supply the 236, 128 and 88 byte objects and the lower interface.
    with task(t, 1, WRITER):
        t.run(0x5361c4c0, (0x5360eba0,))
        t.run(t.r[14])
        t.write(WRITER+8, 4, DEVICE)
        owner = WRITER+400  # Separate 16-byte owner of the three objects.
        t.r[4:7] = WRITER, WRITER+256, owner
        t.run(0x5361debc, (0x5361dec8,))
        t.write(owner+12, 4, AUX+1024)
        t.r[4] = owner
        t.run(0x5361df3c, (0x5361df48,))
        require(t.read(AUX+1024+52, 4) == WRITER and t.read(WRITER, 4) == 0x53d3a3e0,
                'Writer binding')


class Create:
    """Command 1. Supply the identifier at the lower +28 output argument."""

    def __init__(self, identifier):
        self.identifier = identifier

    def dispatch(self, t, media, aux, command):
        queue, packet = t.r[:2]
        pc = t.read(t.read(queue, 4)+12, 4)
        require(command == 1 and pc == 0x535a8998 and queue == CONTENTS+4
                and t.read(t.read(packet+12, 4), 4) == DESCRIPTOR, 'Create packet')
        # Supply ordinary availability, directory preparation and name lookup.
        for offset in (0, 1, 3):
            t.write(CONTENTS+124+offset, 1, 1)
        supplied = {0x535a8804: 0, 0x535bc594: 0, 0x535ab060: 0, 0x535ba7b4: 0,
                    0x535a8040: 1, 0x535a7a28: 0, 0x535ad9ac: 0, 0x535ada0c: 0,
                    0x535b59f4: 1, 0x535ba0d4: 0, 0x535bc154: 0, 0x535bc328: 0,
                    0x53142a00: 0, 0x535877dc: 0, 0x53587d98: 0, 0x535bdf08: 0}
        while True:
            stop = t.run(pc, (*supplied, 0x535a8938, 0x536bca48, 0x535b5cc4, 0x535b5d14,
                              0x535b5d84, 0x535b5dac, 0x535ab2a4))
            if stop == 0x535ab2a4:
                require(t.r[0] == int(self.identifier is not None), 'Create result')
                return
            if stop == 0x535a8938:
                require(t.r[3] == 0x535ab11c and t.r[0] == CONTENTS, 'Create handler')
                pc = t.r[3]
            elif stop == 0x535b5cc4:
                pc = 0x535b5cd4  # Assume successful preparation at 0x535b4a64.
            elif stop == 0x535b5d14:
                t.r[0], pc = 1, stop+4  # Supplied +8 result.
            elif stop == 0x535b5d84:
                require(t.r[0] == BACKEND and t.r[7] == DESCRIPTOR, 'Create backend')
                if self.identifier is not None:
                    t.write(t.r[3], 4, self.identifier)
                t.r[0], pc = int(self.identifier is not None), stop+4
            elif stop == 0x535b5dac:
                t.r[0], pc = 0, stop+4  # Short synthetic name.
            else:
                if stop == 0x536bca48:
                    require(t.r[0], 'Create assertion')
                t.r[0], pc = supplied.get(stop, 0), t.r[14]


def create(t, identifier):
    with task(t, 1, MEDIA, 0, PARAMS):
        pc = 0x5369b524
        for target in (0x536b949c, 0x536b94d0, CLEAR, 0x5369b5fc):
            t.run(pc, (target,))
            pc = t.r[14]
        require(t.r[2] == DESCRIPTOR and not t.read(DESCRIPTOR+4, 4), 'Descriptor reset')
        require(finish.contents_reply(t, 0, Create(identifier)) == 0x10000, 'Create event')
        current = t.read(DESCRIPTOR+4, 4)
        result = dict(supplied_id=identifier, descriptor=current, count=t.read(MANAGER+44, 4))
        if identifier is None:
            return result
        # Supply completion of the omitted create tail and successful wait.
        t.run(0x5369b600, (WAIT,))
        require(t.r[:2] == [MEDIA+4596, 1], 'Create wait')
        t.r[0] = 1
        for target in (CLEAR, CLEAR, 0x5369b700):
            t.run(t.r[14], (target,))
        with finish.writer_dispatch(t, 0):
            require(t.r[:2] == [WRITER, MEDIA+4424] and t.r[3] == 0x5361c224, 'Writer setup')
            t.run(t.r[3], (0x536130d8,))
            require(t.r[:2] == [DEVICE, current] and t.read(WRITER+16, 4) == DESCRIPTOR,
                    'Writer identifier')
            t.run(0x536130d8, (0x5361c2d8,))
            slot = t.read(WRITER+68, 4)
            result.update(slot=slot, writer_id=t.read(SLOTS+4*(slot-1), 4) if slot else None)
        return result


def write_boundary(t, size):
    """Isolate the inner loop for one supplied data record, before method +268."""
    with task(t, 2):
        t.r[4:6] = PARAMS+128, WRITER
        t.write(t.r[4]+16, 4, size)
        t.r[13] -= 16
        t.run(0x5361c834, (0x5361c888,))
        require(t.r[0] == DEVICE and t.read(t.r[13], 4) == size, 'Write arguments')
        return dict(supplied_size=size, before_call=t.read(WRITER+196, 4), committed=None)


def cleanup(t, result):
    """Isolated writer tail, with both virtual returns supplied and locking omitted."""
    before = write_boundary(t, 128)['before_call']
    with task(t, 2, WRITER):
        t.run(0x5361c570, (0x5361c590,))
        t.r[0] = result
        t.run(0x5361c594, (0x536130e8,))
        t.run(t.r[14], (0x5361c5b4,))
        t.r[0] = result
        t.run(0x5361c5b8, (0x531413e8,))
        return dict(supplied_result=result, counter_before=before, slot=t.read(WRITER+68, 4),
                    first_id=t.read(SLOTS, 4), counter=t.read(WRITER+196, 4))


class BoundClose(Close):
    def __init__(self, *, stale=None, **kwargs):
        super().__init__(file_id=None, **kwargs)
        self.stale = stale
        self.queued_id = self.writer_id = None

    def writer_result(self, t):
        require(t.r[:2] == [WRITER, PARAMS+400] and t.r[3] == 0x5361cac0, 'Writer method +36')
        # Isolate the prefix so that no unstubbed peripheral or method tail runs.
        trial = restart.copy_test(t)
        trial.run(t.r[3], (0x5361cafc,))
        require(trial.r[0] == DEVICE and trial.r[3] == t.read(WRITER+196, 4), 'Method +312')
        slot = t.read(WRITER+68, 4)
        require(1 <= slot <= 5, 'Missing writer slot')
        self.writer_id = t.read(SLOTS+4*(slot-1), 4)
        return super().writer_result(t)

    def dispatch(self, t, media, aux, command):
        payload = t.read(t.r[1]+12, 4)
        if command == 3:
            descriptor = t.read(payload, 4)
            require(descriptor == DESCRIPTOR, 'Queued descriptor')
            self.queued_id = t.read(descriptor+4, 4)
            if self.stale is not None:
                t.write(descriptor+4, 4, self.stale)  # Counterfactual after enqueue.
        else:
            require(command == 14 and t.read(payload, 4) != DESCRIPTOR, 'Information packet')
        super().dispatch(t, media, aux, command)


def stop(t, *, alternate=False, **kwargs):
    if alternate:
        t.write(MEDIA+4568, 1, 1)
    close = BoundClose(**kwargs)
    result = finish.finalise(t, (None, None, None), close=close)
    require(result['resumed'], 'No final media callback')
    finish.notice(t, False)
    return dict(writer_slot_id=close.writer_id, queued_id=close.queued_id,
                lower_ids=close.lower_ids, metadata_ids=close.metadata_ids,
                statuses=[close.first_status, close.observed.get('status'), close.info_status],
                count=t.read(MANAGER+44, 4), waits=result['waits'],
                media_reply=result['media_reply'], last=restart.tick(t))


def files(u):
    t = map_objects(u)[0]
    initial, obj, maps = restart.prepare(t, None)
    prepare_files(t)
    clips, controls = [], {}
    for index, identifier in enumerate((17, 18)):
        require(not update(t) and not t.read(FLAGS, 4) and not t.read(restart.ACTIVE, 1),
                'Busy preview')
        restart.start_clip(t, maps)
        if index:
            controls['create_failure'] = create(restart.copy_test(t), None)
            full = restart.copy_test(t)
            for i in range(5):
                full.write(SLOTS+4*i, 4, 31+i)
            controls['full_table'] = create(full, identifier)
            require([full.read(SLOTS+4*i, 4) for i in range(5)] == list(range(31, 36)),
                    'Occupied table changed')
        opened = create(t, identifier)
        require(opened['writer_id'] == opened['descriptor'] == identifier, 'File identity')
        # The original dispatch stops before using the writer argument. Supply
        # a separate empty argument for the +36 prefix via the stop packet.
        t.write(SERVICE+1356, 4, PARAMS+400)
        restart.begin_stop(t)
        if index:
            for name, args in [('stale_after_enqueue', dict(stale=17)),
                               ('writer_refused', dict(first_accepted=False)),
                               ('close_refused', dict(accepted=False)),
                               ('unavailable', dict(available=False)),
                               ('info_missing', dict(info_available=False)),
                               ('metadata_one', dict(metadata_result=1)),
                               ('alternate', dict(alternate=True))]:
                controls[name] = stop(restart.copy_test(t), **args)
        closed = stop(t)
        require(closed['lower_ids'] == [identifier, identifier] and closed['count'] == 0
                and closed['last'] == ['0x4010009'], 'Close identity')
        clips.append(dict(create=opened, close=closed))
        if not index:
            # These are independent of the supplied command 3 return used above.
            controls['write_prefix'] = [write_boundary(restart.copy_test(t), size)
                                        for size in (128, 4096)]
            controls['cleanup_tail'] = [cleanup(restart.copy_test(t), r) for r in (0, 1)]
        restart.restore(t, initial, obj)
    return dict(camera_tested=False, storage_executed=False, flush_confirmed=None,
                file_durability=None, writer_cleanup_in_clips=False, clips=clips, controls=controls)
