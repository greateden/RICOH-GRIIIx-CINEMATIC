"""A bounded host recorder for packed 12-bit Bayer test buffers.

One event loop owns the ring. A write callback consumes bytes synchronously
and can accept part of a record. The host format is private to this test.
No device access or firmware output.
"""
from copy import deepcopy
from dataclasses import dataclass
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
NOMINAL = (24000, 1001)
SYNTHETIC = (FPS, 1)


@dataclass(frozen=True)
class Receipt:
    """Bounded comparison with a reopened host file. No authentication or durability."""
    records: int = 0
    bytes_written: int = 0
    checksum: int = 0

    def __post_init__(self):
        require(all(type(n) is int and n >= 0 for n in
                    (self.records, self.bytes_written, self.checksum))
                and self.checksum < 2**32, 'Invalid receipt')

    def include(self, record):
        # Fold only the stored CRCs in order. No second pass over the payload.
        return Receipt(self.records+1, self.bytes_written+len(record),
                       crc32(record[-CHECK.size:], self.checksum))


def record_size(width, height, *, bits=12):
    """Allow wider storage budgets for modelling only. Ring writes 12 bits."""
    require(all(type(n) is int for n in (width, height, bits))
            and bits in (12, 14, 16) and min(width, height) > 0 and not width % 2, 'Record geometry')
    total = HEADER.size + ((width*bits+7)//8)*height + CHECK.size
    return (total+BLOCK-1)//BLOCK*BLOCK


def geometry(rec, size):
    """Restrict the copier to the three replayed descriptor layouts."""
    index = rec['index']
    require(all(type(n) is int for n in (index, *size, rec['format_id'], rec['pitch'],
            *rec['bayer_fields'], *rec['active_fields'], *rec['origin_fields'])), 'Non-integer layout')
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


def check_rate(rate):
    require(rate in (NOMINAL, SYNTHETIC) and all(type(n) is int for n in rate),
            'Unsupported clock')


def check_time(sequence, source, stamp, first, last, *, rate=SYNTHETIC):
    check_rate(rate)
    require(all(type(n) is int and 0 <= n < 2**64 for n in (sequence, source, stamp)),
            'Invalid counter or timestamp')
    if last is not None:
        require(source > last[0] and stamp > last[1], 'Repeated or reversed exposure')
        require(source == last[0]+1, 'Missing exposure')
        num, den = rate
        require(abs((stamp-first)*num-sequence*1_000_000*den) <= CLOCK_US*num,
                'Exposure off the 24 Hz grid' if rate == SYNTHETIC else 'Exposure off nominal grid')


class Ring:
    """Reserve output storage before copying. Never retain a producer view."""
    def __init__(self, rec, size, capacity=8, *, rate=SYNTHETIC):
        geometry(rec, size)
        require(type(capacity) is int and capacity > 0, 'Empty output ring')
        check_rate(rate)
        self.rate = rate
        self.rec, self.size = deepcopy(rec), size
        geometry(self.rec, size)
        self.length = record_size(*size)
        self.buffers = [bytearray(self.length) for _ in range(capacity)]
        self.expected = Receipt()
        self.busy = False
        self.retired = False
        self.queued = self.written = self.offset = 0
        self.first = self.last = None

    def retire(self):
        """End acquisition. Keep only the unwritten records, including a partial head."""
        self.retired = True
        for i in range(self.queued, len(self.buffers)):
            self.buffers[(self.written+i) % len(self.buffers)] = None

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
        require(not self.busy, 'Nested ring operation')
        self.busy = True
        try:
            self._copy(buf, sequence, source, stamp, owned, active_rows, split_rows)
        finally:
            self.busy = False

    def _copy(self, buf, sequence, source, stamp, owned, active_rows, split_rows):
        import numpy as np
        from .virtual import packed_window

        require(not self.retired, 'Retired ring')
        require(sequence == self.written+self.queued, 'Missing or duplicated sequence')
        require(self.queued < len(self.buffers), 'Output ring full')
        check_time(sequence, source, stamp, self.first, self.last, rate=self.rate)
        rec = self.rec
        geometry(rec, self.size)
        require(type(active_rows) is bool and type(split_rows) is bool, 'Invalid row layout')
        require(not (active_rows and split_rows), 'Split banks need a full descriptor')
        require(owned() is True and not self.retired, 'Slot already released')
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
        require(owned() is True and not self.retired, 'Slot reused during copy')
        HEADER.pack_into(out, 0, MAGIC, rec['index'], *self.size, sequence, source, stamp)
        CHECK.pack_into(out, self.length-CHECK.size, crc32(memoryview(out)[:-CHECK.size]))
        self.expected = self.expected.include(out)
        if self.first is None:
            self.first = stamp
        self.last = source, stamp
        self.queued += 1

    def pump(self, write):
        """One non-blocking attempt. Return bytes consumed, zero for no progress."""
        require(not self.busy, 'Nested ring operation')
        if not self.queued:
            return 0
        buf = self.buffers[self.written % len(self.buffers)]
        remaining = memoryview(buf)[self.offset:].toreadonly()
        length = len(remaining)
        self.busy = True
        try:
            n = write(remaining)
        except BlockingIOError as exc:
            n = getattr(exc, 'characters_written', 0)
        except InterruptedError:
            return 0
        finally:
            remaining.release()
            self.busy = False
        if n is None:
            return 0
        require(type(n) is int and 0 <= n <= length, 'Invalid write count')
        self.offset += n
        if self.offset == self.length:
            if self.retired:
                self.buffers[self.written % len(self.buffers)] = None
            self.offset = 0
            self.written += 1
            self.queued -= 1
        return n


def verify(record, rec, size, sequence):
    """Validate one complete record before exposing its packed pixel bytes."""
    geometry(rec, size)
    data = memoryview(record)
    require(data.ndim == data.itemsize == 1 and data.c_contiguous
            and data.nbytes == record_size(*size), 'Truncated or oversized record')
    data = data.cast('B').toreadonly()
    require(CHECK.unpack_from(data, len(data)-CHECK.size)[0] == crc32(data[:-CHECK.size]),
            'Record checksum mismatch')
    magic, index, w, h, seq, source, stamp = HEADER.unpack_from(data)
    require((magic, index, w, h, seq) == (MAGIC, rec['index'], *size, sequence),
            'Unexpected record or sequence')
    return source, stamp, data[HEADER.size:HEADER.size+cost(w, h)]


def _records(file, rec, size, expected_count, rate):
    geometry(rec, size)
    check_rate(rate)
    require(expected_count is None or type(expected_count) is int and expected_count >= 0,
            'Invalid expected count')
    length = record_size(*size)
    first = last = None
    sequence = 0
    while True:
        record = file.read(length)
        require(isinstance(record, bytes), 'Expected a byte string from a regular file')
        if not record:
            break
        require(expected_count is None or sequence < expected_count, 'Unexpected extra record')
        source, stamp, pixels = verify(record, rec, size, sequence)
        check_time(sequence, source, stamp, first, last, rate=rate)
        if first is None:
            first = stamp
        last = source, stamp
        yield source, stamp, pixels, record
        sequence += 1
    require(expected_count is None or sequence == expected_count, 'Missing final records')


def recover(file, rec, size, *, expected_count=None, rate=SYNTHETIC):
    """Yield the intact prefix of a regular file. Report the first fault."""
    for source, stamp, pixels, _ in _records(file, rec, size, expected_count, rate):
        yield source, stamp, pixels


def readback(file, rec, size, *, expected_count, rate=NOMINAL):
    """Recheck every record, including the final length, after a host close."""
    require(expected_count is not None and file.tell() == 0, 'Readback must start at byte zero with a count')
    receipt = Receipt()
    for _, _, _, record in _records(file, rec, size, expected_count, rate):
        receipt = receipt.include(record)
    return receipt
