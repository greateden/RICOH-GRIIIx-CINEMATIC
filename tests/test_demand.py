"""Exercise event ownership, stops and byte preservation without a camera."""
from importlib.util import find_spec
import unittest

from grlab.demand import Session
from grlab.spool import Ring, verify
from run import read_json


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
        self.assertTrue(s.view_confirmed(ticket))
        new = s.press()
        self.assertFalse(s.ready(ticket, 1, self.maps[3]))
        self.assertTrue(s.ready(new, 1, self.maps[3]))
        self.assertFalse(s.frame(ticket))
        self.assertFalse(s.stop(ticket))
        self.assertTrue(s.stop(new))
        self.assertIsNone(s.ring)
        self.assertFalse(s.view_confirmed(ticket))

    def test_warning_partial_drain_and_restart(self):
        s = Session()
        ticket = s.press()
        s.ready(ticket, 1, self.maps[3])
        buf = bytearray(1139*3072)
        s.frame(ticket, buf, 0, 7, 2000, lambda: True)
        self.assertTrue(s.stop(ticket))
        self.assertFalse(s.frame(ticket))
        self.assertFalse(s.view_confirmed(ticket))
        self.assertIsNone(s.press())
        self.assertEqual(s.writable(ticket, lambda _: 0), 0)
        self.assertEqual(s.writable(ticket, lambda _: 200), 200)
        self.assertEqual(s.state, 'draining')
        self.assertEqual(s.writable(ticket, len), 1753088-200)
        self.assertIsNone(s.ring)
        self.assertIsNone(s.press())
        self.assertTrue(s.view_confirmed(ticket))
        self.assertGreater(s.press(), ticket)

    def test_failure_preserves_accepted_prefix(self):
        for error in ('generation', 'writer'):
            s = Session()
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
            self.assertEqual((s.state, s.ring.queued), ('draining', 1))
            self.assertFalse(s.frame(ticket))
            self.assertEqual(verify(s.ring.buffers[0], self.maps[16], (1200, 800), 0)[:2],
                             (99, 0))
            s.writable(ticket, len)
            self.assertEqual(s.state, 'returning')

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
