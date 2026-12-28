"""Compare the two requests with the separate consumer and view controls."""
import unittest

from grlab.drive_order import drive_order
from grlab.imaging import ImageTest
from run import III, GR3X, View, inspect, read_json


class DriveOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = read_json('drive-order.json')

    def test_multiply_accumulate_flags_at_request_check(self):
        class Words:
            def w(self, address):
                return 0xe0342493  # MLAS r4, r3, r4, r2

        t = ImageTest(Words(), [(0, 4)])
        t.c = t.vf = True
        for addend, expected in ((-28, 0), (-29, 0xffffffff), (3, 31)):
            t.r[2:5] = addend & 0xffffffff, 28, 1
            t.run(0, (4,))
            self.assertEqual(t.r[4], expected)
            self.assertEqual((t.n, t.z), (expected >= 2**31, expected == 0))
            self.assertTrue(t.c and t.vf)

    def test_view_replaces_the_still_request(self):
        self.assertFalse(self.r['camera_tested'])
        self.assertIsNone(self.r['measured_adc_bits'])
        self.assertIsNone(self.r['completed_exposures'])
        rows = self.r['gate_on']
        self.assertEqual(len(rows), 10)
        self.assertEqual(self.r['gate_for_arguments_0_to_6'], [0, 1, 1, 0, 1, 0, 0])
        for row, original in zip(rows, read_json('sensor.json')['view_on_still'], strict=True):
            self.assertEqual((row['map'], row['selector']), (original['map'], original['selector']))
            self.assertNotEqual(row['map'], 3)
            self.assertEqual((row['format'], row['pitch']), (8, original['copied']['pitch']))
            self.assertEqual(row['drives'], [1, original['drive']])
            self.assertIsNone(row['lookup'])
            self.assertEqual(row['vertical']['record'], original['sync'])
            self.assertEqual(row['vertical']['phase'], 0)
            self.assertEqual(row['wait_argument'], 1000)

    def test_lookup_is_distinct_from_the_vertical_request(self):
        for clear, rolling in zip(self.r['gate_off'], self.r['option17'], strict=True):
            self.assertEqual((clear['field2'], rolling['field2']), (0, 1))
            self.assertEqual(clear['drives'], rolling['drives'])
            self.assertEqual(rolling['drives'], [1])
            self.assertIsNone(clear['lookup'])
            self.assertEqual(rolling['lookup'], dict(record=20, field10=1165))
            self.assertEqual(clear['vertical'], rolling['vertical'])
            self.assertEqual(rolling['vertical'], dict(record=1, phase=1, raw=[2, 0]))
        controls = self.r['controls']
        self.assertEqual(controls['seed78_100']['vertical']['raw'], [202, 0])
        for row in controls['cis_injected']:
            code = row['cis']
            if row['flag83']:
                self.assertEqual(row['drives'], [code+1, 12])
                self.assertEqual(row['vertical']['record'], 38)
            else:
                self.assertEqual(row['drives'], [code+1])
                self.assertEqual(row['lookup']['record'], 20+code)
                self.assertEqual(row['vertical']['record'], 1+code)

    def test_skip_gate_can_leave_a_lookup_without_a_drive(self):
        for a, b, c, d in self.r['flag_2411_2412_after_8a54_after_8e28']:
            self.assertEqual((c, d), (a and not b, 0))
        controls = self.r['controls']
        self.assertEqual(controls['flag2411_view']['drives'], [12])
        retained = controls['flag2411_option17']
        self.assertEqual(retained['drives'], [])
        self.assertEqual(retained['lookup']['record'], 20)
        self.assertIsNone(retained['vertical'])

    @unittest.skipUnless(III.exists(), 'Owner archive required')
    def test_replay(self):
        self.assertEqual(drive_order(View(inspect(III, GR3X)[0], 'IIIx')), self.r)
