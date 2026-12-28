"""A bounded host recorder for packed 12-bit Bayer test buffers.

One event loop owns the ring. A write callback consumes bytes synchronously
and can accept part of a record. The host format is private to this test.
No device access or firmware output.
"""
from copy import deepcopy
from struct import Struct
from zlib import crc32

from .capture import CLOCK_US
from .feasibility import FPS
from .limits import cost
from .reader import require

# Magic, map, width, height, sequence, exposure counter and exposure time.
HEADER = Struct('<8sIHHQQQ')
MAGIC = b'GRLAB12\0'
CHECK = Struct('<I')
BLOCK = 4096


def record_size(width, height, *, bits=12):
    """Allow wider storage budgets for modelling only. Ring writes 12 bits."""
    require(bits in (12, 14, 16) and min(width, height) > 0 and not width % 2, 'Record geometry')
    total = HEADER.size + ((width*bits+7)//8)*height + CHECK.size
    return (total+BLOCK-1)//BLOCK*BLOCK


def geometry(rec, size):
    """Restrict the copier to the three replayed descriptor layouts."""
    index = rec['index']
    if index in (4, 16):
        expected = (2000, 800, 8, 809)
        require(size == (1200, 800), 'Unexpected map 4/16 output')
    else:
        # Crops of the same map 3 descriptor, with an intact 2x2 CFA cell.
        w, h = size
        require(index == 3 and 0 < w <= 2000 and 0 < h <= 1126 and not (w % 2 or h % 2)
                and (w == h or 9*w == 16*h), 'Unexpected map or output')
        expected = (2000, 1126, 10, 1139)
    aw, ah, top, rows = expected
    require(rec['format_id'] == 5 and rec['pitch'] == 3072
            and rec['bayer_fields'] == [2048, rows] and rec['active_fields'] == [aw, ah]
            and rec['origin_fields'] == [22, top], 'Unexpected Bayer layout')


def check_time(sequence, source, stamp, first, last):
    require(all(type(n) is int and 0 <= n < 2**64 for n in (sequence, source, stamp)),
            'Invalid counter or timestamp')
    if last is not None:
        require(source > last[0] and stamp > last[1], 'Repeated or reversed exposure')
        require(source == last[0]+1, 'Missing exposure')
        require(abs((stamp-first)*FPS-sequence*1_000_000) <= CLOCK_US*FPS,
                'Exposure off the 24 Hz grid')


class Ring:
    """Reserve output storage before copying. Never retain a producer view."""
    def __init__(self, rec, size, capacity=8):
        geometry(rec, size)
        require(capacity > 0, 'Empty output ring')
        self.rec, self.size = deepcopy(rec), size
        self.length = record_size(*size)
        self.buffers = [bytearray(self.length) for _ in range(capacity)]
        self.queued = self.written = self.offset = 0
        self.first = self.last = None

    @staticmethod
    def copy_pairs(target, src):
        """Copy the three selected pairs per five without an intermediate image."""
        # Strided byte assignments avoid the generic three-byte record loop.
        # Each slice spans all rows, including every other row on split input.
        lanes = src.view(('u1', 3))
        out = target.reshape(lanes.shape)
        for pair in range(3):
            for byte in range(3):
                out[:, :, pair, byte] = lanes[:, :, pair, byte]

    def submit(self, buf, sequence, source, stamp, owned, *, active_rows=False, split_rows=False):
        """Caller must hold this slot generation throughout the copy.

        owned() checks that generation before and after reading. An exception
        leaves previously accepted frames drainable and refuses the new frame.
        """
        import numpy as np
        from .virtual import packed_window

        require(sequence == self.written+self.queued, 'Missing or duplicated sequence')
        require(self.queued < len(self.buffers), 'Output ring full')
        check_time(sequence, source, stamp, self.first, self.last)
        rec = self.rec
        geometry(rec, self.size)
        require(owned(), 'Slot already released')
        require(not (active_rows and split_rows), 'Split banks need a full descriptor')
        if active_rows:
            # The active-row request still contains both horizontal margins.
            rec = dict(rec, bayer_fields=[2048, rec['active_fields'][1]], origin_fields=[22, 0])
        out = self.buffers[sequence % len(self.buffers)]
        dest = np.frombuffer(out, 'u1', count=cost(*self.size), offset=HEADER.size)
        rows = dest.reshape(self.size[1], -1)
        for parity in ((0, 1) if split_rows else (None,)):
            src = packed_window(buf, rec, *self.size, parity=parity)
            target = rows if parity is None else rows[parity::2]
            if src.ndim == 2:
                np.copyto(target, src.view('u1'))
            else:
                self.copy_pairs(target, src)
        require(owned(), 'Slot reused during copy')
        HEADER.pack_into(out, 0, MAGIC, rec['index'], *self.size, sequence, source, stamp)
        CHECK.pack_into(out, self.length-CHECK.size, crc32(memoryview(out)[:-CHECK.size]))
        if self.first is None:
            self.first = stamp
        self.last = source, stamp
        self.queued += 1

    def pump(self, write):
        """One non-blocking attempt. Return bytes consumed, zero for no progress."""
        if not self.queued:
            return 0
        buf = self.buffers[self.written % len(self.buffers)]
        remaining = memoryview(buf)[self.offset:].toreadonly()
        try:
            n = write(remaining)
        except BlockingIOError as exc:
            n = getattr(exc, 'characters_written', 0)
        except InterruptedError:
            return 0
        if n is None:
            return 0
        require(type(n) is int and 0 <= n <= len(remaining), 'Invalid write count')
        self.offset += n
        if self.offset == self.length:
            self.offset = 0
            self.written += 1
            self.queued -= 1
        return n


def verify(record, rec, size, sequence):
    """Validate one complete record before exposing its packed pixel bytes."""
    geometry(rec, size)
    require(len(record) == record_size(*size), 'Truncated or oversized record')
    data = memoryview(record).toreadonly()
    require(CHECK.unpack_from(data, len(data)-CHECK.size)[0] == crc32(data[:-CHECK.size]),
            'Record checksum mismatch')
    magic, index, w, h, seq, source, stamp = HEADER.unpack_from(data)
    require((magic, index, w, h, seq) == (MAGIC, rec['index'], *size, sequence),
            'Unexpected record or sequence')
    return source, stamp, data[HEADER.size:HEADER.size+cost(w, h)]


def recover(file, rec, size, *, expected_count=None):
    """Yield the intact prefix of a regular file. Report the first fault."""
    geometry(rec, size)
    length = record_size(*size)
    first = last = None
    sequence = 0
    while record := file.read(length):
        require(expected_count is None or sequence < expected_count, 'Unexpected extra record')
        source, stamp, pixels = verify(record, rec, size, sequence)
        check_time(sequence, source, stamp, first, last)
        if first is None:
            first = stamp
        last = source, stamp
        yield source, stamp, pixels
        sequence += 1
    require(expected_count is None or sequence == expected_count, 'Missing final records')
