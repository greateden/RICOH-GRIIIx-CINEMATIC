"""Independent checks of the clock, controller and plane-size evidence."""
from fractions import Fraction
import importlib.util
import unittest

from grlab.cadence import controller, feedback, interval, setup
from grlab.continuity import Trial, pixels, schedule
from grlab.imaging import ImageTest, TEMP, View
from grlab.provision import pipeline
from grlab.reader import GR3X, GR4, inspect
from grlab.spool import check_time
from run import III, IV, read_json


class EvidenceTests(unittest.TestCase):
    def test_halfword_multiply_and_paired_offsets(self):
        class Words:
            def w(self, addr):
                return {0: 0xe1670287, 4: 0xe1c520d8, 8: 0xe14120f8}[addr]

        t = ImageTest(Words(), [(0, 12)])
        t.r[2], t.r[7] = 0xf0000003, 0x1234fffe
        t.r[5], t.r[1] = TEMP, TEMP+32
        t.write(TEMP+8, 8, 0xfedcba9876543210)
        t.run(0, (12,))
        self.assertEqual(t.r[7], 2**32-6)
        self.assertEqual(t.r[2:4], [0x76543210, 0xfedcba98])
        self.assertEqual(t.read(TEMP+24, 8), 0xfedcba9876543210)

    def test_timing_against_separate_rational_model(self):
        timing = read_json('pipeline.json')['timing']
        self.assertEqual(timing['setter_changes'], [[4, 4079, 2960]])
        self.assertEqual(timing['synthetic_only']['common_base'], [2959])
        for case in timing['map3_controller']+timing['synthetic_only']['controls']:
            step = (Fraction(760, 54), Fraction(692000, 49152))[case['flag']]
            wanted = Fraction(1_000_000*case['rate'][1], case['rate'][0])
            elapsed, extra, worst = 0, False, 0
            for n in range(1, case['periods']+1):
                elapsed += case['base']+2*extra
                error = elapsed*step - n*wanted
                worst = max(worst, abs(error))
                if n == 1440:
                    self.assertEqual(round(float(elapsed*step-60_000_000), 3), case['error_to_60s_us'])
                if case['busy_every'] and n % case['busy_every'] == 0:
                    continue
                # The controller rounds a half-line target upwards. A target
                # half a line ahead switches on, half behind holds state.
                if error <= -step/2:
                    extra = True
                if error > step/2:
                    extra = False
            self.assertEqual(round(float(worst), 3), case['maximum_error_to_request_us'])
            if case['base'] == 2959:
                self.assertLess(worst, 49)
                self.assertEqual(case['square_queue']['worst_rolling_minute'], 0)
                self.assertEqual(case['square_queue']['pending_at_60_120'], [0, 0])
            if case['base'] == 2962 and case['rate'] == [24, 1]:
                self.assertEqual(case['extended_intervals'], 0)
                self.assertGreater(worst, 29000)

    def test_window_and_timing_are_separate(self):
        r = read_json('pipeline.json')
        self.assertFalse(r['camera_tested'])
        self.assertTrue(r['log_v2_stock_matches'])
        self.assertEqual(r['stock_stores'][0], [1920, 2097152, 3145728])
        self.assertEqual(r['iiix_class3_direct'][0][0], 4096)
        driver = r['common_driver_results']
        self.assertEqual(driver['generated']['index'], 0)
        self.assertEqual(driver['generated']['timing_fields'], [48000, 1001])
        self.assertEqual(driver['substituted']['timing_fields'], [48, 1])
        self.assertEqual(driver['substituted']['blocks'], 32400)
        for case in r['windows']:
            self.assertEqual(case['window'], [3840, 2160])
            if case['dimensions_substituted']:
                self.assertEqual(case['stores'][:2], [[3840, 3840*2176, 3840*2176*3//2]]*2)
            else:
                self.assertEqual(case['stores'], r['stock_stores'])
        for limit in r['timing']['uhd_limits']:
            self.assertGreaterEqual(limit['minimum_2160_us'], 60800)
            self.assertLessEqual(limit['lines_in_one_frame'], 1480)
        for row in r['timing']['mode_arguments']:
            if row['selector'] in (29, 30):
                self.assertEqual(row['vertical'], [4078, 4080])
                self.assertEqual(row['sync'], 22)


@unittest.skipUnless(III.exists() and IV.exists(), 'Owner archives required')
class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u = View(inspect(III, GR3X)[0], 'IIIx')

    def test_pipeline(self):
        v = View(inspect(IV, GR4)[0], 'IV')
        r = pipeline(self.u, v)
        self.assertEqual(r, read_json('pipeline.json'))
        self.assertEqual([row['controller_called'] for row in r['timing']['post_send_gate']],
                         [False, True])
        t, _ = setup(self.u, 1, 0)
        self.assertEqual(feedback(t, 2**32+1)['counter'], 2**32+1)

    def test_persistent_busy_rejects_the_clock(self):
        for flag, first_error in enumerate((94, 265)):
            t, _, step = controller(self.u, flag, [24, 1], 2959)
            previous = (0, 0)
            for n in range(1, first_error+1):
                stamp = round(interval(t, n, busy=True)[0]*step)
                if n == first_error:
                    with self.assertRaisesRegex(ValueError, 'off the 24 Hz grid'):
                        check_time(n, n, stamp, 0, previous)
                else:
                    check_time(n, n, stamp, 0, previous)
                previous = n, stamp

    @unittest.skipUnless(importlib.util.find_spec('numpy'), 'NumPy required')
    def test_delayed_feedback_through_packed_writer(self):
        rec = next(r for r in read_json('baseline.json')['liveview']['rows'] if r['index'] == 3)
        for flag in (0, 1):
            t, _, step = controller(self.u, flag, [24, 1], 2959)
            times = [0]+[round(interval(t, n, busy=n%7 == 0)[0]*step) for n in range(1, 2880)]
            p = Trial(copy=1500)
            stats, events = schedule(p, times)
            result = pixels(p, events, rec)
            self.assertEqual((result['verified'], result['peak']), (2880, 7))
            self.assertEqual(stats['windows_with_pending'], 936)


if __name__ == '__main__':
    unittest.main()
