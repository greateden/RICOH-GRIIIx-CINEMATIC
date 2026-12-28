"""Exact-rate 12-bit budgets and clock controls without private inputs."""
from bisect import bisect_right
import unittest

from grlab.limits import ceiling, copied_slot, cost, limits
from grlab.stream import Trial, simulate
from run import read_json


class LimitTests(unittest.TestCase):
    def test_boundaries(self):
        result = limits(read_json('baseline.json'))
        self.assertEqual(result, read_json('limits.json'))
        safe, edge = result['cases']
        for case, best, odd, lost, hd in [(safe, [1440, 810], [1456, 819], 18, 601),
                                          (edge, [1632, 918], [1632, 918], 48, 393)]:
            self.assertEqual(case['complete']['size'], best)
            self.assertEqual(case['any_height']['size'], odd)
            self.assertEqual(case['next_complete']['dropped'], lost)
            self.assertGreater(case['next_any_height']['dropped'], 0)
            self.assertEqual(case['full_hd']['dropped'], hd)
            for row in [*case['controls'], case['complete'], case['any_height']]:
                self.assertEqual([row[k] for k in ('unique', 'dropped', 'repeats', 'pending_bytes')],
                                 [1440, 0, 0, 0])
                self.assertLessEqual(row['last_finish_us'], 60_000_000)
        self.assertEqual(cost(1440, 810), cost(1080, 1080))
        self.assertEqual(result['square_fractional_source']['repeats'], 2)
        self.assertEqual(result['square_long_pause']['dropped'], 90)

    def test_continuous_across_minute_boundary(self):
        for size, rate, busy in [((1440, 810), 45.6, 900), ((1456, 819), 45.6, 1200),
                                 ((1632, 918), 57, 1320)]:
            counts, trace = simulate(copied_slot, Trial(120, cost(*size), rate))
            self.assertEqual(counts['unique_written'], 2880)
            self.assertEqual(counts['pending_frames'], 0)
            self.assertTrue(all(r['status'] == 'unique' for r in trace))
            # A sliding window can end during a pause. In-flight copies
            # still complete safely, unlike a rejected arrival or repeat.
            done = [r['finish_us'] for r in trace]
            self.assertEqual({b-a for a, b in zip(done, done[1440:])}, {60_000_000})
            pending = [i+1440-bisect_right(done, row['capture_us']+60_000_000)
                       for i, row in enumerate(trace[:1441])]
            self.assertEqual((pending[0], pending[-1], max(pending)), (0, 0, 3))
            self.assertEqual(sum(p > 0 for p in pending), busy)

    def test_geometry_and_speed(self):
        self.assertEqual(ceiling((2000, 1126), 1000), (1984, 1116))
        self.assertEqual(ceiling((2000, 1126), 1000, complete=False), (2000, 1125))
        self.assertIsNone(ceiling((2000, 1126), 0.0001))
        for value in (0, -1, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                limits(read_json('baseline.json'), value)
