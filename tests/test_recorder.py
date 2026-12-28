"""Check complete minutes independently of 1440-position writer windows."""
from fractions import Fraction
import unittest

from grlab.capture import exposure_windows
from grlab.recorder import recorder
from run import III, GR3X, View, inspect, read_json


class MinuteTests(unittest.TestCase):
    def test_complete_time_and_write_ties(self):
        stamps = [round(i*1_000_000/24) for i in range(1441)]
        self.assertIsNone(exposure_windows(stamps[:-1])['exact_1440'])
        ends = [stamp+41667 for stamp in stamps]
        result = exposure_windows(stamps, ends)
        self.assertEqual(result['exposure_starts'], 1)
        self.assertTrue(result['exact_1440'])
        self.assertEqual(result['max_pending'], 0)
        ends[-2] += 1
        self.assertEqual(exposure_windows(stamps, ends)['max_pending'], 1)
        with self.assertRaises(ValueError):
            exposure_windows(stamps, ends[:-1])
        with self.assertRaises(ValueError):
            exposure_windows(stamps+stamps[-1:])

    def test_extrema_between_exposures_and_boundary_witness(self):
        # For integer-second events a half-second grid covers both sides of every edge.
        for seconds in ([0, 1, 20, 60, 81, 121], [0, 60, 120], [3, 4, 66, 80, 136]):
            counts = [sum(s <= 2*t < s+120 for t in seconds)
                      for s in range(2*seconds[0], 2*(seconds[-1]-60)+1)]
            result = exposure_windows([s*1_000_000 for s in seconds])
            self.assertEqual(result['all_starts'], [min(counts), max(counts)])
        stamps = [Fraction(i*1_000_000, 24) for i in range(1441)]
        stamps[-1] += Fraction(40, 27)
        result = exposure_windows(stamps)
        self.assertEqual(result['at_exposure'], [1440, 1440])
        self.assertEqual(result['all_starts'], [1439, 1440])
        self.assertEqual(sum(1 <= t < 60_000_001 for t in stamps), 1439)

    def test_feedback_is_not_an_exact_minute_clock(self):
        report = read_json('recorder.json')['simulation']
        for row in report['ideal_map4_map3']:
            self.assertTrue(row['rounded_minutes']['exact_1440'])
            self.assertEqual(row['format5_records'], 2880)
        for case in report['map3']:
            step = {54000: Fraction(760, 54), 49152: Fraction(692000, 49152)}[case['clock_kHz']]
            self.assertNotEqual((60_000_000/step).denominator, 1)
            if case['base'] == 2962:
                self.assertEqual(case['source_minutes']['all_starts'], [1438, 1439])
                continue
            # Independent line accumulator with half-line ties rounded upwards.
            lines, extended, elapsed = 0, False, [Fraction(0)]
            for n in range(1, report['events']):
                lines += 2959+2*extended
                elapsed.append(lines*step)
                if case['busy_every'] and n % case['busy_every'] == 0:
                    continue
                error = lines*step - Fraction(n*1_000_000, 24)
                if error <= -step/2:
                    extended = True
                if error > step/2:
                    extended = False
            errors = [b-a-60_000_000 for a, b in zip(elapsed, elapsed[1440:])]
            self.assertEqual(sum(e > 0 for e in errors), case['longer_than_60s'])
            self.assertEqual([round(float(f(errors)), 3) for f in (min, max)],
                             case['error_1440_periods_us'])
            self.assertEqual(case['source_minutes']['all_starts'], [1439, 1441])
            self.assertEqual(case['source_minutes']['at_exposure'], [1440, 1441])
            writer = case['writer']
            self.assertEqual(writer['format5_records'], 2880)
            self.assertEqual(writer['worst_loss_per_1440'], 0)
            self.assertEqual(writer['pending_at_60_120'], [0, 0])
            self.assertGreater(writer['rounded_minutes']['starts_with_pending'], 0)

    def test_descriptor_and_reuse_controls(self):
        report = read_json('recorder.json')
        self.assertFalse(report['camera_tested'])
        self.assertEqual(report['firmware']['applied'], [1, 3])
        for slot in report['firmware']['slots']:
            rec = read_json('baseline.json')['liveview']['rows'][slot['map']]
            self.assertEqual(slot['released'], list(range(4))*2)
            self.assertTrue(slot['same_binding_at_0_and_4'])
            self.assertEqual((slot['attempts'], slot['calls']), (8, 7))
            off, size = slot['active_offset_length']
            self.assertEqual(off, rec['pitch']*rec['origin_fields'][1])
            self.assertEqual(size, rec['pitch']*rec['active_fields'][1])
            self.assertEqual(slot['changed_offset_length'], [off+2**24, size])
            self.assertGreater(slot['ordinary_offset_length'][1], rec['pitch']*rec['bayer_fields'][1])

    @unittest.skipUnless(III.exists(), 'Owner archive required')
    def test_replay(self):
        expected = read_json('recorder.json')
        sim = expected['simulation']
        for row in sim['ideal_map4_map3']+[c['writer'] for c in sim['map3'] if 'writer' in c]:
            row.pop('format5_records')
        self.assertEqual(recorder(View(inspect(III, GR3X)[0], 'IIIx'), read_json('baseline.json')),
                         expected)
