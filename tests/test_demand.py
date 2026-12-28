"""Exercise event ownership, stops and byte preservation without a camera."""
from importlib.util import find_spec
import unittest

from grlab.demand import Session
from grlab.load import study
from grlab.spool import Receipt, Ring, verify
from run import read_json

VIEW = dict(selector=6, map_id=4, change=0, flags=0, safe=True, start_quiet=True,
            movie=0, pending=0, phase=0, active=0, movie_event=0, resources_released=True)


@unittest.skipUnless(find_spec('numpy'), 'NumPy required for packed buffers')
class DemandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.maps = read_json('baseline.json')['liveview']['rows']

    def test_idle_cancel_and_stale_callbacks(self):
        s = Session()
        self.assertFalse(s.frame(0))
        ticket = s.press()
        self.assertIsNone(s.press())
        self.assertFalse(s.frame(ticket))
        self.assertIsNone(s.ring)
        self.assertTrue(s.stop(ticket))
        self.assertFalse(s.ready(ticket, 1, self.maps[3]))
        self.assertIsNone(s.press())
        self.assertFalse(s.view_confirmed(ticket, **VIEW))
        self.assertTrue(s.completion(ticket, 'cancelled', success=True))
        self.assertTrue(s.view_confirmed(ticket, **VIEW))
        new = s.press()
        self.assertFalse(s.ready(ticket, 1, self.maps[3]))
        self.assertTrue(s.ready(new, 1, self.maps[3]))
        self.assertFalse(s.frame(ticket))
        self.assertFalse(s.stop(ticket))
        self.assertTrue(s.stop(new))
        self.assertIsNone(s.ring)
        self.assertFalse(s.view_confirmed(ticket, **VIEW))

    def test_normal_partial_drain_and_restart(self):
        s = Session()
        ticket = s.press()
        s.ready(ticket, 1, self.maps[3])
        buf = bytearray(1139*3072)
        s.frame(ticket, buf, 0, 7, 2000, lambda: True)
        self.assertTrue(s.stop(ticket))
        self.assertFalse(s.frame(ticket))
        self.assertFalse(s.view_confirmed(ticket, **VIEW))
        self.assertIsNone(s.press())
        self.assertEqual(s.writable(ticket, lambda _: 0), 0)
        self.assertEqual(s.writable(ticket, lambda _: 200), 200)
        self.assertEqual(s.state, 'draining')
        self.assertEqual(s.writable(ticket, len), 1753088-200)
        self.assertIsNone(s.ring)
        self.assertIsNone(s.press())
        self.assertFalse(s.view_confirmed(ticket, **VIEW))
        for event in (0x4010026, 0x74002, 0x10002, 0x1000c, 0x4010027, 0x4010009):
            self.assertTrue(s.completion(ticket, event, success=True))
        self.assertFalse(s.view_confirmed(ticket, **VIEW))
        self.assertTrue(s.output_closed(ticket, flushed=True, closed=True, receipt=s.expected))
        self.assertTrue(s.view_confirmed(ticket, **VIEW))
        self.assertGreater(s.press(), ticket)

    def test_failure_preserves_accepted_prefix(self):
        for error in ('generation', 'writer'):
            s = Session(route=(36, 16))
            ticket = s.press()
            s.ready(ticket, 36, self.maps[16])
            buf = bytearray(809*3072)
            s.frame(ticket, buf, 0, 99, 0, lambda: True)
            with self.assertRaises(ValueError):
                if error == 'generation':
                    checks = iter([True, False])
                    s.frame(ticket, buf, 1, 100, 41667, lambda: next(checks))
                else:
                    s.writable(ticket, lambda _: -1)
            self.assertEqual(s.ring.queued, 1)
            self.assertFalse(s.frame(ticket))
            self.assertEqual(verify(s.ring.buffers[0], self.maps[16], (1200, 800), 0)[:2],
                             (99, 0))
            if error == 'writer':
                self.assertEqual(s.state, 'blocked')
                self.assertEqual(s.writable(ticket, len), 0)
                self.assertEqual(s.ring.queued, 1)
            else:
                self.assertEqual(s.state, 'draining')
                s.writable(ticket, len)
                self.assertEqual((s.state, s.fault), ('blocked', 'incomplete acquisition'))

    def test_wrong_map_never_starts(self):
        s = Session()
        ticket = s.press()
        with self.assertRaises(ValueError):
            s.ready(ticket, 1, self.maps[4])
        self.assertEqual(s.state, 'returning')
        self.assertIsNone(s.ring)

    def test_arbitrary_triples_and_both_row_banks(self):
        import numpy as np
        rng = np.random.default_rng(171)
        raster = rng.integers(0, 256, size=(809, 3072), dtype='u1')
        reference = raster[8:808, 33:3033].reshape(800, 200, 5, 3)[:, :, [0, 2, 4], :]
        for index in (4, 16):
            rec = self.maps[index]
            ring = Ring(rec, (1200, 800), 1)
            for i, rows in enumerate((raster, raster[8:808], np.vstack((raster[::2], raster[1::2])))):
                ring.submit(rows.tobytes(), i, i, round(i*1e6/24), lambda: True,
                            active_rows=i == 1, split_rows=i == 2)
                payload = verify(ring.buffers[0], rec, ring.size, i)[2]
                self.assertEqual(payload.tobytes(), reference.tobytes())
                ring.pump(len)

    def test_workload_only(self):
        report = read_json('demand.json')
        self.assertFalse(report['camera_tested'])
        self.assertIsNone(report['watts'])
        self.assertIsNone(report['thermal_stop_seconds'])
        for row in report['simulations']:
            self.assertEqual(row['always_on_extra_bytes'], row['output_pool_bytes']*1440//8)
            self.assertEqual(row['verified'], 2880)
            self.assertGreater(row['pending_at_stop'], 0)
            self.assertFalse(row['idle_submissions'] or row['pending_after_drain'])

    def test_retained_bytes_against_original_pool(self):
        data = read_json('load.json')
        data.pop('host')
        self.assertEqual(study(), data)
        self.assertEqual(sum(row['identical_records'] for row in data['cases']), 128)
        for r in data['cases']:
            self.assertEqual(r['after_bytes'][0]*8, r['pending']*r['before_bytes'])
            self.assertEqual(r['after_drain_bytes'], 0)
        self.assertTrue(all(data[k] is None for k in
                            ('watts', 'battery_minutes', 'thermal_stop_s', 'key_to_first_exposure_ms')))


@unittest.skipUnless(find_spec('numpy'), 'NumPy required for packed buffers')
class InterlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rec = read_json('baseline.json')['liveview']['rows'][3]
        cls.buf = bytes(1139*3072)

    def begin(self):
        s = Session()
        self.assertEqual(s.press(), 1)
        self.assertTrue(s.ready(1, 1, self.rec))
        return s

    def test_warning_has_priority_in_every_phase(self):
        for reason in ('temperature', 'battery', 'card', 'device_stop'):
            for phase in ('view', 'starting', 'recording', 'draining', 'returning'):
                with self.subTest(reason=reason, phase=phase):
                    s = Session()
                    if phase != 'view':
                        s.press()
                    if phase not in ('view', 'starting'):
                        s.ready(1, 1, self.rec)
                    if phase in ('recording', 'draining'):
                        s.frame(1, self.buf, 0, 7, 10, lambda: True)
                        s.writable(1, lambda _: 21)
                    if phase in ('draining', 'returning'):
                        s.stop(1)
                    self.assertEqual(s.state, phase)
                    s.inhibit(reason)
                    self.assertFalse(s.frame(1) or s.ready(1, 1, self.rec) or s.stop(1))
                    self.assertEqual(s.writable(1, lambda _: self.fail('Unexpected write')), 0)
                    self.assertFalse(s.view_confirmed(1, **VIEW))
                    self.assertIsNone(s.press())
                    self.assertEqual((s.state, s.fault), ('blocked', reason))
                    if s.ring:
                        self.assertEqual((s.ring.offset, s.ring.queued), (21, 1))

    def test_stop_cannot_be_forged_by_incomplete_or_stale_replies(self):
        for bad in (False, None, 1, 'ok'):
            s = self.begin()
            s.stop(1)
            self.assertTrue(s.completion(1, 0x4010026, success=True))
            self.assertTrue(s.completion(1, 0x74002, success=True))
            self.assertFalse(s.completion(1, 0x10002, success=bad))
            self.assertEqual(s.state, 'blocked')
        for events in ((0x4010027,), (0x4010026, 0x4010026), (0x4010026, 0x4010027),
                       (0x4010026, 0x72004)):
            s = self.begin()
            s.stop(1)
            for code in events:
                s.completion(1, code, success=True)
            self.assertIsNone(s.press())
            self.assertEqual(s.state, 'blocked')
        s = self.begin()
        s.stop(1)
        for event in Session.FINISH:
            self.assertFalse(s.completion(True, event, success=True))
            self.assertFalse(s.view_confirmed(1, **VIEW))
            self.assertTrue(s.completion(1, event, success=True))
        for key, value in (('change', 2), ('flags', 512), ('change', False),
                           ('selector', 1), ('map_id', 3), ('map_id', 4.0)):
            self.assertFalse(s.view_confirmed(1, **dict(VIEW, **{key: value})))
        self.assertTrue(s.output_closed(1, flushed=True, closed=True, receipt=Receipt()))
        self.assertTrue(s.view_confirmed(1, **VIEW))
        self.assertIsNone(s.ring)
        self.assertEqual(s.press(), 2)
        self.assertFalse(s.ready(1, 1, self.rec))
        self.assertTrue(s.ready(2, 1, self.rec))
        self.assertFalse(s.completion(1, 0x4010009, success=True))
        self.assertTrue(s.frame(2, self.buf, 0, 10, 2000, lambda: True))

    def test_ambiguous_observations_do_not_restart(self):
        for unsafe in (False, None, 1):
            s = self.begin()
            s.stop(1)
            for event in Session.FINISH:
                self.assertTrue(s.completion(1, event, success=True))
            self.assertFalse(s.view_confirmed(1, **dict(VIEW, safe=unsafe)))
            self.assertFalse(s.view_confirmed(1, **VIEW))
            self.assertIsNone(s.press())
        s = self.begin()
        self.assertFalse(s.completion(1, 0x4010009, success=True))
        self.assertEqual(s.state, 'blocked')
        s = self.begin()
        with self.assertRaisesRegex(ValueError, 'Slot'):
            s.frame(1, self.buf, 0, 7, 0, lambda: 1)
        self.assertIsNone(s.ring)

    def test_failed_close_observations_block_despite_outer_reply(self):
        for name, case in read_json('contents-bound.json')['cases'].items():
            s = self.begin()
            s.stop(1)
            statuses = {0x74002: case['first_status'], 0x10002: case['status'],
                        0x1000c: case['info_status']}
            for code in Session.FINISH:
                success = statuses.get(code, 0) == 0
                s.completion(1, code, success=success)
            s.output_closed(1, flushed=True, closed=True, receipt=Receipt())
            self.assertEqual(s.view_confirmed(1, **VIEW), name == 'accepted')
            self.assertEqual(s.press(), 2 if name == 'accepted' else None)

    def test_warning_during_owned_check_and_writer_callback(self):
        for during in (0, 1):
            s = self.begin()
            checks = iter(range(2))

            def owned():
                if next(checks) == during:
                    s.inhibit('temperature')
                return True

            with self.assertRaisesRegex(ValueError, 'Slot'):
                s.frame(1, self.buf, 0, 7, 0, owned)
            self.assertEqual(s.state, 'blocked')
            self.assertIsNone(s.ring)

        s = self.begin()
        s.frame(1, self.buf, 0, 7, 0, lambda: True)

        def shutdown(chunk):
            self.assertEqual(s.writable(1, len), 0)
            s.inhibit('device_stop')
            return len(chunk)

        self.assertTrue(s.writable(1, shutdown))
        self.assertEqual(s.state, 'blocked')
        self.assertIsNone(s.ring)

    def test_uncertain_write_never_retries(self):
        def failed(_):
            raise OSError(28, 'full')

        s = self.begin()
        s.frame(1, self.buf, 0, 7, 0, lambda: True)
        s.stop(1)
        s.writable(1, lambda _: 17)
        with self.assertRaises(OSError):
            s.writable(1, failed)
        self.assertEqual(s.writable(1, len), 0)
        self.assertEqual((s.ring.offset, s.ring.queued, s.state), (17, 1, 'blocked'))

    def test_retire_every_head_and_occupancy(self):
        ring = Ring(self.rec, (1080, 1080))
        for head in range(8):
            for count in range(9):
                ring.written, ring.queued = head, count
                ring.buffers = list(range(8))
                ring.retire()
                self.assertEqual({x for x in ring.buffers if x is not None},
                                 {(head+i) % 8 for i in range(count)})
                with self.assertRaisesRegex(ValueError, 'Retired'):
                    ring.submit(self.buf, head+count, 7, 0, lambda: True)
