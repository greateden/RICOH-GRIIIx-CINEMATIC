"""Replay the contents service's close decision. There is no filesystem in the model."""
from . import finish
from .reader import require


class Close:
    """One synthetic service sequence. Keep all three observer statuses separate."""

    def __init__(self, available=True, accepted=True, file_id=17, *,
                 first_accepted=True, info_available=True, metadata_result=0):
        self.available = available
        self.accepted = accepted
        self.file_id = file_id
        self.first_accepted = first_accepted
        self.info_available = info_available
        self.metadata_result = metadata_result
        self.lower_ids = []
        self.metadata_ids = []
        self.first_status = self.info_status = None
        self.signal = None
        self.observed = {}

    def writer_result(self, t):
        """The original control supplies the return of method +36."""
        return int(self.first_accepted)

    def dispatch(self, t, media, aux, command):
        queue, packet = t.r[:2]
        obj = queue-4
        pc = t.read(t.read(queue, 4)+12, 4)
        require(obj == aux+2560 and pc == 0x535a8998, 'Contents queue handler')
        closing = command == 3
        require(command in (3, 14), 'Unexpected contents command')
        self.signal = None
        t.allowed += [(0x535a886c, 0x535a8978), (0x535a8998, 0x535a89a0),
                      (0x535a7b54, 0x535a7cbc), (0x535a9690, 0x535a9884),
                      (0x535a05bc, 0x535a0634), (0x535a0678, 0x535a06c8),
                      (0x535bc6a8, 0x535bc6e8), (0x535b54c0, 0x535b55ec),
                      (0x53698808, 0x53698810)]
        manager, handle, backend = aux+6400, aux+6656, aux+6912
        scratch = aux+7168
        if closing:
            # The original controls seed a descriptor here. The creation probe
            # keeps the manager, identifier and counters from the earlier call.
            if self.file_id is not None:
                t.write(obj+132, 4, manager)
                t.write(manager+24, 4, handle)
                t.write(manager+44, 4, 1)
                t.write(handle+4, 4, backend)
                t.write(backend, 4, backend+32)
                t.write(media+584+4, 4, self.file_id)
                t.write(media+584+304, 4, scratch-465592)
            t.write(scratch, 8, 1)
            t.write(obj+148, 4, 1)  # Same volume as the routing probe.
            t.write(obj+124, 8, 1 << 56)
            if self.available:
                for offset in (0, 1, 3):
                    t.write(obj+124+offset, 1, 1)
        # Omit locking, catalogue and metadata helpers. Select the simple branch
        # with zero optional catalogue flags and an unmatched directory number.
        omitted = {0x535a8804, 0x535a8838, 0x535bc594, 0x535bc5a8, 0x535a8dc8,
                   0x535a8e60, 0x535974f8, 0x535974d8, 0x535bc154, 0x535ba694,
                   0x535ba0d4, 0x53588a04, 0x535896e0, 0x53588a6c, 0x535a8cd0,
                   0x535a85c0, 0x535ad9ac, 0x535ada0c, 0x535a871c,
                   0x535ba7b4, 0x535a7a58, 0x535bcb38, 0x535877dc, 0x53587b30, 0x535ba854}
        supplied = {0x535bdb78: aux+7296, 0x535b9d0c: 1, 0x535a7124: int(self.info_available)}
        stops = (*omitted, *supplied, 0x536bca48, 0x535a8938, 0x535a8974,
                 0x535b5510, 0x535b552c, 0x535a97f8, 0x535a9808, finish.SIGNAL)
        called = False
        while True:
            stop = t.run(pc, stops)
            if stop == finish.SIGNAL:
                require(t.r[:2] == [media+4596, 2 if closing else 32], 'Contents signal')
                self.signal = t.r[1]
                return
            if stop == 0x535a8938:
                require(t.r[3] == (0x535a9690 if closing else 0x535a7b54)
                        and t.r[0] == obj and t.read(obj+156, 4) == packet, 'Contents handler')
                require(t.read(obj+80, 1) == 1, 'Initial contents status')
                t.r[14], pc = stop+4, t.r[3]
            elif stop == 0x535a8974:
                code = 0x10002 if closing else 0x1000c
                require(t.r[:4] == [media+4, code, obj+76, 0x53698808], 'Contents callback')
                status = t.read(t.r[2]+4, 1)
                if closing:
                    self.observed = dict(lower_call=called, count=t.read(manager+44, 4),
                                         status=status, event=hex(t.r[1]))
                else:
                    self.info_status = status
                t.r[14], pc = stop+4, t.r[3]
            elif stop in (0x535b5510, 0x535b552c):
                require(t.r[0] == backend and (self.file_id is None or t.r[1] == self.file_id),
                        'Lower object or identifier changed')
                self.lower_ids.append(t.r[1])
                called = stop == 0x535b552c
                t.r[0], pc = int(called and self.accepted), stop+4
            elif stop in (0x535a8cd0, 0x535a85c0):
                require(t.r[1] == media+584, 'Metadata descriptor')
                self.metadata_ids.append(t.read(t.r[1]+4, 4))
                t.r[0], pc = self.metadata_result, t.r[14]
            elif stop == 0x535a97f8:
                require((t.v.w(stop), t.v.w(0x535a9808)) == (0xf2c00010, 0xed430b02),
                        'Metadata initialisation')
                pc = stop+4  # VMOV of zero
            elif stop == 0x535a9808:
                require(t.r[3]-8 == scratch, 'Metadata store')
                t.write(scratch, 8, 0)  # VSTR of that zero
                pc = stop+4
            else:
                if stop == 0x536bca48:
                    require(t.r[0], 'Close assertion')
                t.r[0], pc = supplied.get(stop, 0), t.r[14]


def contents(u):
    """Run the same active snapshot with three lower-service conditions."""
    from .liveview import map_objects
    from .restart import begin_stop, copy_test, prepare, start_clip, tick

    t = map_objects(u)[0]
    _, _, maps = prepare(t, None)
    finish.prepare_service(t)
    start_clip(t, maps)
    begin_stop(t)
    cases = {}
    for name, close in [('accepted', Close()), ('refused', Close(accepted=False)),
                        ('unavailable', Close(available=False)),
                        ('first_refused', Close(first_accepted=False)),
                        ('info_unavailable', Close(info_available=False))]:
        trial = copy_test(t)
        media = finish.finalise(trial, (None, None, None), close=close)
        require(media['resumed'], 'No final reply')
        last = finish.notice(trial, False)
        cases[name] = dict(**close.observed, first_status=close.first_status,
                           info_status=close.info_status, inner_return=media['inner_return'],
                           media_reply=media['media_reply'], last=last, callbacks=tick(trial))
    # Distinct replies signal the same bit. A wait mask cannot identify a producer.
    aliases = {hex(code): finish.media_callback(copy_test(t), code, 0)
               for code in (0x72004, 0x74002)}
    return dict(camera_tested=False, file_durability=None, first_signal=aliases, cases=cases)
