"""Independent queue checks without camera inputs or third-party modules."""
from fractions import Fraction
import unittest

from grlab.budget import backlog
from grlab.stream import Trial, simulate


def choose(cursor, mask):
    for step in range(1, 5):
        slot = (cursor+step) % 4
        if mask & (1 << slot):
            return slot


class StreamTests(unittest.TestCase):
    def test_stalls_match_unbounded_model_when_no_frames_are_lost(self):
        for size in (1440000, 1749600):
            result, trace = simulate(choose, Trial(60, size))
            self.assertEqual(result['unique_written'], 1440)
            self.assertEqual(result['peak_frames'], 4)
            self.assertEqual((result['peak_bytes']/1e6, result['pending_bytes']/1e6),
                             backlog(size, 57, pause_ms=100))
            self.assertEqual([row['slot'] for row in trace], list(range(4))*360)
            self.assertEqual(trace[24]['capture_us'], 1000000)
            self.assertEqual(trace[0]['finish_us'], 100000+round(size/57))
            self.assertTrue(all(a['finish_us'] < b['finish_us'] for a, b in zip(trace, trace[1:])))

    def test_capacity_and_ownership(self):
        short, _ = simulate(choose, Trial(10, 1440000, capacity=2))
        self.assertEqual(short['full'], 10)
        for policy, full, unavailable, overwritten in [('copy', 15, 0, 0), ('hold', 0, 15, 0),
                                                       ('borrow', 15, 0, 20)]:
            result, _ = simulate(choose, Trial(10, 1440000, pause_ms=250, ownership=policy))
            self.assertEqual((result['full'], result['no_slot'], result['overwritten']),
                             (full, unavailable, overwritten))
            self.assertEqual(result['unique_written'], 240-full-unavailable-overwritten)

    def test_source_clock_is_independent(self):
        for hz, repeats in [(12, 720), (Fraction(24000, 1001), 2), (60, 0)]:
            result, trace = simulate(choose, Trial(60, 1440000, source_hz=hz))
            self.assertEqual((result['repeats'], result['dropped']), (repeats, 0))
            self.assertTrue(all(r['source_us'] <= r['capture_us'] for r in trace))
        self.assertEqual([r['source'] for r in trace[:6]], [0, 2, 5, 7, 10, 12])

    def test_completion_on_tick_and_pause_boundary(self):
        result, trace = simulate(choose, Trial(2, 1000000, card_MBps=24, pause_ms=0, capacity=1))
        self.assertEqual(result['unique_written'], 48)
        self.assertEqual(trace[-1]['finish_us'], 2000000)
        # The first write takes exactly the entire active portion of a cycle.
        result, trace = simulate(choose, Trial(2, 1900000, card_MBps=1, capacity=1))
        self.assertEqual(trace[0]['finish_us'], 2000000)
        self.assertEqual((result['pending_bytes'], result['dropped']), (0, 47))

    def test_backlog_is_measured_before_drain(self):
        result, trace = simulate(choose, Trial(60, 3110400))
        self.assertEqual((result['pending_frames'], result['pending_bytes']), (3, 7588800))
        self.assertEqual(result['pending_frames'], sum((r['finish_us'] or 0) > 60000000 for r in trace))
        self.assertEqual(result['unique_written'], 1047)
        self.assertEqual(result['dropped'], 393)

    def test_bad_parameters(self):
        for params in [dict(pause_ms=2000), dict(card_MBps=0), dict(capacity=0),
                       dict(ownership='invalid'), dict(source_hz=-1)]:
            with self.assertRaises(ValueError):
                simulate(choose, Trial(1, 1, **params))

    def test_outside_or_busy_slot_is_not_an_available_buffer(self):
        for slot in (-1, 4, False, None, 0):
            with self.subTest(slot=slot), self.assertRaisesRegex(ValueError, 'slot'):
                simulate(lambda cursor, mask: slot, Trial(1, 1440000, ownership='hold'))
