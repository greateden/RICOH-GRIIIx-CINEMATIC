"""Host output, cancellation and fail-closed restart tests with synthetic pixels."""
import errno
from importlib.util import find_spec
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from grlab.demand import Session
from grlab.spool import NOMINAL, Receipt, Ring, check_time, readback, recover
from run import read_json

VIEW = dict(selector=6, map_id=4, change=0, flags=0, safe=True, start_quiet=True,
            movie=0, pending=0, phase=0, active=0, movie_event=0, resources_released=True)


class ReturnFields(unittest.TestCase):
    def test_no_inferred_idle_state_after_cancellation(self):
        for key in ('pending', 'phase', 'active', 'movie_event', 'movie'):
            for value in (None, False, 1):
                s = Session()
                self.assertTrue(s.stop(s.press()))
                self.assertTrue(s.completion(1, 'cancelled', success=True))
                self.assertFalse(s.view_confirmed(1, **dict(VIEW, **{key: value})))
                self.assertIsNone(s.press())
                if key == 'active' and value == 1:
                    self.assertFalse(s.view_confirmed(1, **VIEW))
                    self.assertEqual(s.fault, 'active after completion')


@unittest.skipUnless(find_spec('numpy'), 'NumPy required')
class Lifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.maps = read_json('baseline.json')['liveview']['rows']
        cls.buf = bytes(809*3072)

    def begin(self):
        s = Session(route=(38, 4))
        self.assertTrue(s.ready(s.press(), 38, self.maps[4]))
        self.assertTrue(s.frame(1, self.buf, 0, 10, 100, lambda: True))
        return s

    def blocked(self, s):
        self.assertEqual(s.state, 'blocked')
        self.assertFalse(s.view_confirmed(s.ticket, **VIEW))
        self.assertIsNone(s.press())
        self.assertEqual(s.writable(s.ticket, lambda _: self.fail('Unexpected retry')), 0)

    def test_two_closed_files_per_route(self):
        # Control routes first. Only 1/3 has the ordinary movie hand-off.
        for route in ((38, 4), (36, 16), (1, 3)):
            with self.subTest(route=route), TemporaryDirectory() as tmp:
                s = Session(route=route)
                selector, index = route
                rec = self.maps[index]
                slot = bytearray(rec['bayer_fields'][1]*3072)
                previous = None
                for ticket in (1, 2):
                    self.assertIsNone(s.ring)
                    self.assertEqual(s.press(), ticket)
                    self.assertFalse(s.ready(ticket-1, selector, rec))
                    self.assertTrue(s.ready(ticket, selector, rec))
                    self.assertFalse(s.timeout(ticket-1))
                    size, length = s.ring.size, s.ring.length
                    path = Path(tmp)/f'{ticket}.raw'
                    with path.open('xb') as f:
                        for n in range(10):
                            # Reuse the input immediately after the callback.
                            start = 8*3072+33 if index != 3 else 32*3072+723
                            slot[start] = ticket*10+n
                            self.assertTrue(s.frame(ticket, slot, n, ticket*100+n,
                                                    round(n*1_001_000/24), lambda: True))
                            slot[start] = 255
                            if n < 2:
                                self.assertEqual(s.writable(ticket, f.write), length)
                        self.assertEqual(s.ring.queued, 8)
                        self.assertEqual(s.writable(ticket, lambda buf: f.write(buf[:113])), 113)
                        self.assertTrue(s.stop(ticket))
                        self.assertFalse(s.stop(ticket))
                        self.assertIsNone(s.press())
                        self.assertFalse(s.frame(ticket))
                        for _ in range(8):
                            self.assertFalse(s.writable(ticket, lambda _: None))
                            self.assertGreater(s.writable(ticket, f.write), 0)
                        self.assertIsNone(s.ring)
                        f.flush()
                        os.fsync(f.fileno())
                    self.assertTrue(f.closed)
                    for code in Session.FINISH:
                        self.assertTrue(s.completion(ticket, code, success=True))
                    self.assertFalse(s.view_confirmed(ticket, **VIEW))
                    with path.open('rb') as f:
                        receipt = readback(f, rec, size, expected_count=10)
                        f.seek(0)
                        tags = [pixels[0] for _, _, pixels in recover(
                            f, rec, size, expected_count=10, rate=NOMINAL)]
                    self.assertEqual(tags, list(range(ticket*10, ticket*10+10)))
                    self.assertEqual(receipt.bytes_written, 10*length)
                    self.assertNotEqual(previous, receipt)
                    self.assertFalse(s.output_closed(ticket-1, flushed=True, closed=True, receipt=previous))
                    self.assertTrue(s.output_closed(ticket, flushed=True, closed=True, receipt=receipt))
                    for field in ('start_quiet', 'resources_released'):
                        partial = VIEW.copy()
                        del partial[field]
                        self.assertFalse(s.view_confirmed(ticket, **partial))
                        for value in (None, False, 0, 1, 'yes'):
                            self.assertFalse(s.view_confirmed(ticket, **partial, **{field: value}))
                            self.assertIsNone(s.press())
                    self.assertTrue(s.view_confirmed(ticket, **VIEW))
                    previous = receipt
                self.assertEqual(s.state, 'view')

    def test_nominal_clock_is_explicit(self):
        now = round(60*1_001_000/24)
        check_time(60, 60, now, 0, (59, now-41708), rate=NOMINAL)
        with self.assertRaisesRegex(ValueError, '24 Hz'):
            check_time(60, 60, now, 0, (59, now-41708))
        for rate in ((24, True), (24000.0, 1001), (0, 0)):
            with self.assertRaisesRegex(ValueError, 'clock'):
                check_time(0, 10, 0, None, None, rate=rate)
            with self.assertRaisesRegex(ValueError, 'clock'):
                readback(BytesIO(), self.maps[4], (1200, 800), expected_count=0, rate=rate)

    def test_no_write_after_a_premature_completion(self):
        for when in ('queued', 'partial', 'in callback'):
            s = self.begin()
            s.stop(1)
            if when == 'partial':
                s.writable(1, lambda _: 17)

            def early(data):
                for event in Session.FINISH:
                    self.assertFalse(s.completion(1, event, success=True))
                return len(data)

            if when == 'in callback':
                s.writable(1, early)
            else:
                early(b'')
            self.blocked(s)

    def test_drain_and_media_success_do_not_establish_output(self):
        # A valid record from a different clip with the same byte count.
        stale = Ring(self.maps[4], (1200, 800))
        stale.submit(self.buf, 0, 11, 41808, lambda: True)
        previous = readback(BytesIO(stale.buffers[0]), self.maps[4], stale.size, expected_count=1)
        for key, value in (('closed', False), ('flushed', 1), ('receipt', None),
                           ('receipt', Receipt()), ('receipt', previous)):
            s = self.begin()
            s.stop(1)
            s.writable(1, len)
            for event in Session.FINISH:
                self.assertTrue(s.completion(1, event, success=True))
            args = dict(closed=True, flushed=True, receipt=s.expected)
            args[key] = value
            self.assertFalse(s.output_closed(1, **args))
            self.blocked(s)

    def test_one_attempt_per_ready_event_and_no_late_close(self):
        s = self.begin()
        requests = []

        def partial(chunk):
            requests.append(len(chunk))
            raise BlockingIOError(errno.EAGAIN, 'stalled', 17)

        s.stop(1)
        self.assertEqual(s.writable(1, partial), 17)
        self.assertEqual((len(requests), s.ring.offset), (1, 17))
        self.assertFalse(s.output_closed(1, closed=True, flushed=True, receipt=s.expected))
        self.blocked(s)
        s = self.begin()
        s.stop(1)
        s.writable(1, len)
        self.assertTrue(s.output_closed(1, closed=True, flushed=True, receipt=s.expected))
        self.assertFalse(s.output_closed(1, closed=True, flushed=True, receipt=s.expected))
        self.blocked(s)

    def test_no_allocation_or_processing_before_the_requested_route(self):
        s = Session()
        with patch('grlab.demand.Ring', side_effect=AssertionError('idle allocation')):
            for ticket in (0, 1):
                if ticket:
                    s.press()
                for _ in range(1440):
                    self.assertFalse(s.frame(ticket))
                    self.assertFalse(s.writable(ticket, lambda _: self.fail('Idle write')))
                self.assertFalse(s.ready(ticket-1, 1, self.maps[3]))
                self.assertIsNone(s.ring)

    def test_invalid_layout_and_late_stop_during_copy(self):
        for value in (1, 'yes', None):
            s = self.begin()
            with self.assertRaisesRegex(ValueError, 'row layout'):
                s.frame(1, self.buf, 1, 11, 41808, lambda: True, active_rows=value)
            self.assertEqual(s.ring.queued, 1)
        s = self.begin()
        statuses = iter((False, True))

        def owned():
            if next(statuses):
                self.assertTrue(s.stop(1))
            return True

        with self.assertRaisesRegex(ValueError, 'Slot'):
            s.frame(1, self.buf, 1, 11, 41808, owned)
        self.assertEqual((s.state, s.expected.records, s.ring.queued), ('draining', 1, 1))
        self.assertEqual(s.writable(1, len), s.expected.bytes_written)
        self.assertIsNone(s.ring)

    def test_no_ambiguous_eof_or_unverified_tail(self):
        s = self.begin()
        sink = BytesIO()
        s.writable(1, sink.write)
        record = sink.getvalue()
        for data in (b'', record[:-1], record+b'x', record*2, record[:-4]+bytes(4)):
            with self.assertRaises(ValueError):
                readback(BytesIO(data), self.maps[4], (1200, 800), expected_count=1)
        with self.assertRaisesRegex(ValueError, 'byte zero'):
            readback(sink, self.maps[4], (1200, 800), expected_count=0)
        sink.seek(0)
        with patch.object(sink, 'read', return_value=None), self.assertRaisesRegex(ValueError, 'byte string'):
            readback(sink, self.maps[4], (1200, 800), expected_count=0)
        with self.assertRaises(ValueError):
            Receipt(False, 0, 0)

    def test_stop_and_inhibit_during_allocation(self):
        for action in ('stop', 'inhibit'):
            s = Session()
            ticket = s.press()

            def interrupted(*args, **kwargs):
                self.assertFalse(s.ready(ticket, 1, self.maps[3]))
                if action == 'stop':
                    s.stop(ticket)
                else:
                    s.inhibit('battery')
                return Ring(*args, **kwargs)

            with patch('grlab.demand.Ring', interrupted):
                self.assertFalse(s.ready(ticket, 1, self.maps[3]))
            self.assertIsNone(s.ring)
            if action == 'stop':
                self.assertTrue(s.completion(1, 'cancelled', success=True))
                self.assertTrue(s.view_confirmed(1, **VIEW))
            else:
                self.blocked(s)

    def test_preview_cannot_substitute_for_movie_or_failed_allocation(self):
        for selector, index in ((6, 4), (38, 4), (36, 16)):
            s = Session()
            with self.assertRaisesRegex(ValueError, 'readout'):
                s.ready(s.press(), selector, self.maps[index])
            self.assertIsNone(s.ring)
            self.assertIsNone(s.press())
        s = Session()
        with patch('grlab.demand.Ring', side_effect=MemoryError), self.assertRaises(MemoryError):
            s.ready(s.press(), 1, self.maps[3])
        self.assertEqual(s.pending, ('cancelled',))
        self.assertFalse(s.completion(1, 'cancelled', success=False))
        self.blocked(s)

    def test_explicit_deadlines_and_missing_replies(self):
        for phase in ('starting', 'recording', 'draining', 'cancelled', *range(7)):
            s = Session()
            if phase in ('starting', 'cancelled'):
                s.press()
                if phase == 'cancelled':
                    s.stop(1)
            else:
                s = self.begin()
                if phase != 'recording':
                    s.stop(1)
                if type(phase) is int:
                    s.writable(1, len)
                    for event in Session.FINISH[:phase]:
                        self.assertTrue(s.completion(1, event, success=True))
            self.assertTrue(s.timeout(1))
            self.assertFalse(s.timeout(1))
            self.assertFalse(s.ready(1, 1, self.maps[3]))
            self.assertFalse(s.completion(1, 0x4010009, success=True))
            self.blocked(s)

    def test_card_or_service_failure_before_and_after_partial_transfer(self):
        for exc in (OSError(errno.ENOSPC, 'full'), OSError(errno.EIO, 'error'),
                    OSError(errno.EROFS, 'read-only'), TimeoutError(), KeyboardInterrupt()):
            for partial in (False, True):
                s = self.begin()
                if partial:
                    s.writable(1, lambda b: len(b)-1)
                    s.stop(1)
                calls = []

                def failed(b):
                    calls.append(len(b))
                    raise exc

                with self.assertRaises(type(exc)):
                    s.writable(1, failed)
                self.blocked(s)
                self.assertEqual(calls, [1 if partial else s.ring.length])

    def test_gap_or_full_ring_preserves_only_a_prefix(self):
        for count in (1, 8):
            s = self.begin()
            for n in range(1, count):
                s.frame(1, self.buf, n, 10+n, 100+round(n*1_001_000/24), lambda: True)
            with self.assertRaisesRegex(ValueError, 'full|Missing exposure'):
                s.frame(1, self.buf, count, 11+count, 100+round(count*1_001_000/24), lambda: True)
            self.assertEqual(s.state, 'draining')
            for _ in range(count):
                self.assertGreater(s.writable(1, len), 0)
            self.assertIsNone(s.ring)
            self.blocked(s)

    def test_ring_reentrancy_and_borrowed_write_view(self):
        s = self.begin()
        ring = s.ring
        held = []

        def write(chunk):
            held.append(chunk)
            with self.assertRaisesRegex(ValueError, 'Nested'):
                ring.pump(len)
            with self.assertRaisesRegex(ValueError, 'Nested'):
                ring.submit(self.buf, 1, 11, 41808, lambda: True)
            self.assertTrue(s.stop(1))
            return len(chunk)

        self.assertEqual(s.writable(1, write), ring.length)
        self.assertEqual((ring.queued, ring.written), (0, 1))
        with self.assertRaisesRegex(ValueError, 'released'):
            len(held[0])

    def test_final_frame_inside_a_callback_cannot_disappear_silently(self):
        for phase in ('writer', 'copy'):
            s = self.begin()

            def overlap():
                self.assertFalse(s.frame(0))
                self.assertEqual(s.state, 'recording')
                self.assertFalse(s.frame(1, self.buf, 1, 11, 41808, lambda: True))
                return True

            if phase == 'writer':
                def write(data):
                    overlap()
                    return len(data)
                self.assertGreater(s.writable(1, write), 0)
                self.assertIsNone(s.ring)
            else:
                with self.assertRaisesRegex(ValueError, 'Slot'):
                    s.frame(1, self.buf, 1, 11, 41808, overlap)
                self.assertEqual(s.ring.queued, 1)
            self.assertEqual(s.fault, 'overlapping acquisition')
            self.blocked(s)

    def test_routes_are_integer_identifiers(self):
        for route in ((True, 3), (38, 4.0)):
            with self.assertRaisesRegex(ValueError, 'route'):
                Session(route=route)
