"""Boundary and fault tests for the host-only packed recorder."""
from dataclasses import replace
import importlib.util
from io import BytesIO
import unittest

from grlab.continuity import FULL, SMALL, SQUARE, US, Trial, results, schedule
from grlab.spool import HEADER, Ring, check_time, record_size, recover, verify
from run import read_json


class ScheduleTests(unittest.TestCase):
    def test_reference_and_clustered_stalls(self):
        saved = read_json('continuity.json')
        del saved['pixels']
        self.assertEqual(results(), saved)
        small, regular, four, seven, eight, quick, overloaded, fast, long, full = saved['schedules']
        self.assertEqual((small['size'], full['size']), (list(SMALL), list(FULL)))
        self.assertEqual([r['worst_rolling_minute'] for r in (regular, four, seven, eight)],
                         [0, 48, 12, 0])
        self.assertEqual(eight['distinct_after_drain'], 2880)
        self.assertEqual(eight['drain_us'], 6278)
        self.assertEqual(quick['pending_at_60_120'], [0, 0])
        self.assertEqual(quick['windows_with_pending'], 1188)
        self.assertIsNone(overloaded['sufficient_banks'])
        self.assertGreater(overloaded['worst_rolling_minute'], overloaded['losses_10_60_120'][1])
        self.assertEqual(fast['losses_10_60_120'], [0, 0, 0])
        self.assertGreater(long['sufficient_banks'], 8)
        self.assertIsNone(full['sufficient_banks'])
        self.assertEqual([x['size'] for x in saved['wide_limits']], [[1440, 810], [1632, 918]])

    def test_pause_phase_and_boundary(self):
        p = Trial(offset=0)
        self.assertEqual(p.finish(0, 1), 250001)
        self.assertEqual(p.finish(p.cycle-1, 1), p.cycle)
        self.assertEqual(p.finish(p.cycle-1, 2), p.cycle+250001)
        self.assertEqual(p.finish(0, 2*(p.cycle-p.pause)+1), 2*p.cycle+p.pause+1)
        for offset in (0, 1, 7999, 8000, 8001, 41667, p.cycle-20000, p.cycle-1):
            row, events = schedule(replace(p, offset=offset))
            self.assertEqual(row['worst_rolling_minute'], 0)
            ends = [end for _, end in events]
            self.assertTrue(all(a < b for a, b in zip(ends, ends[1:])))
            self.assertTrue(all(end-now >= p.copy+p.service for now, end in events))
        self.assertEqual(Trial(pause=500000, cycle=10*US).sufficient_banks(), 14)
        self.assertEqual(schedule(Trial(pause=500000, cycle=10*US, banks=14))[0]
                         ['worst_rolling_minute'], 0)

    def test_lease_or_timestamp_failure(self):
        for case in (Trial(lease=8000), Trial(lease=7999), Trial(banks=0),
                     Trial(cycle=5*US-1), Trial(jitter=2001)):
            with self.assertRaises(ValueError):
                schedule(case)
        with self.assertRaisesRegex(ValueError, 'timing trace'):
            schedule(Trial(), [0, 41667])
        for step in (41687, 41699, 1_001_000/24):
            with self.assertRaisesRegex(ValueError, 'off the 24 Hz grid'):
                for n in range(1, 1440):
                    check_time(n, n, round(n*step), 0, (n-1, round((n-1)*step)))


@unittest.skipUnless(importlib.util.find_spec('numpy'), 'NumPy required')
class RecorderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from grlab.virtual import chart, synthetic_buffer
        cls.maps = {r['index']: r for r in read_json('baseline.json')['liveview']['rows']}
        cls.rec = cls.maps[3]
        cls.frame = synthetic_buffer(cls.rec, chart(*cls.rec['active_fields']))

    def test_pixel_reference(self):
        self.assertEqual(results(True)['pixels'], read_json('continuity.json')['pixels'])

    def test_release_abort_and_ring_full(self):
        ring = Ring(self.rec, SQUARE, 1)
        for checks in ([False], [True, False]):
            with self.assertRaisesRegex(ValueError, 'Slot'):
                ring.submit(self.frame, 0, 20, 10, iter(checks).__next__)
            self.assertEqual((ring.queued, ring.first), (0, None))
        buf = bytearray(self.frame)
        ring.submit(buf, 0, 20, 10, lambda: True)
        buf[:] = bytes(len(buf))
        with self.assertRaisesRegex(ValueError, 'full'):
            ring.submit(buf, 1, 21, 41677, lambda: True)
        out = BytesIO()
        ring.pump(out.write)
        from grlab.virtual import packed_window
        self.assertEqual(verify(out.getvalue(), self.rec, SQUARE, 0)[2],
                         packed_window(self.frame, self.rec, *SQUARE).tobytes())
        for seq, counter, stamp in ((2, 21, 41677), (1, 20, 41677), (1, 22, 41677),
                                    (1, 21, 10), (1, 21, 43700)):
            with self.assertRaises(ValueError):
                ring.submit(buf, seq, counter, stamp, lambda: True)
        self.assertEqual((ring.queued, ring.written), (0, 1))

    def test_reject_wrong_descriptor_and_length(self):
        for rec in (self.maps[15], self.maps[16], dict(self.rec, pitch=3073),
                    dict(self.rec, origin_fields=[21, 10])):
            with self.assertRaises(ValueError):
                Ring(rec, SQUARE)
        ring = Ring(self.rec, SQUARE)
        for active, length in ((True, 1139), (False, 1140), (False, 1126), (True, 1125)):
            with self.assertRaisesRegex(ValueError, 'buffer'):
                ring.submit(bytes(3072*length), 0, 0, 0, lambda: True, active_rows=active)
        self.assertEqual(ring.queued, 0)

    def test_short_write_and_recovery(self):
        ring = Ring(self.rec, SQUARE, 2)
        output = BytesIO()
        for seq in range(2):
            ring.submit(self.frame, seq, seq, seq*41667, lambda: True)

        def interrupted(chunk):
            raise InterruptedError

        def blocked(chunk):
            output.write(chunk[:137])
            raise BlockingIOError(11, 'blocked', 137)

        def full(chunk):
            raise OSError(28, 'full')

        self.assertEqual(ring.pump(interrupted), 0)
        self.assertEqual(ring.pump(blocked), 137)
        self.assertEqual(ring.pump(lambda data: None), 0)
        for invalid in (-1, True, ring.length):
            with self.assertRaises(ValueError):
                ring.pump(lambda data: invalid)
        with self.assertRaises(OSError):
            ring.pump(full)
        self.assertEqual((ring.queued, ring.offset), (2, 137))
        while ring.queued:
            ring.pump(lambda data: output.write(data[:32768]))
        data = output.getvalue()
        length = record_size(*SQUARE)
        self.assertEqual(len(data), 2*length)
        rows = list(recover(BytesIO(data), self.rec, SQUARE, expected_count=2))
        self.assertEqual([r[:2] for r in rows], [(0, 0), (1, 41667)])
        damaged = bytearray(data)
        damaged[length+HEADER.size+91] ^= 1
        for broken in (damaged, data[:-1], data[:length], data[:length]*2):
            reader = recover(BytesIO(broken), self.rec, SQUARE, expected_count=2)
            self.assertEqual(next(reader)[0], 0)
            with self.assertRaises(ValueError):
                next(reader)


if __name__ == '__main__':
    unittest.main()
