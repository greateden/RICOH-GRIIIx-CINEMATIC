"""Independent boundaries and counterexamples for the 24 Hz crop study."""
from fractions import Fraction
from importlib.util import find_spec
import unittest

from grlab.capacity import capacity
from grlab.continuity import Trial, pixels, schedule
from grlab.sensor import sensor
from run import read_json, III, GR3X, View, inspect


class CapacityTests(unittest.TestCase):
    def test_close_interlacing(self):
        for rows_per_second in (Fraction(54_000_000, 1520), Fraction(49_152_000, 1384)):
            progressive = rows_per_second//24
            pair = 2*(rows_per_second//48)
            self.assertLessEqual(pair, progressive)
            for height, alignment in ((progressive, 2), (pair, 4)):
                k = max(i for i in range(1, 300) if 9*i <= height and 9*i % alignment == 0)
                self.assertEqual((16*k, 9*k), (2624, 1476))

    def test_snapshot_and_exact_byte_limits(self):
        snapshot = read_json('capacity.json')
        for row in snapshot['storage_models']:
            row.pop('synthetic_pixels', None)
            # At most 120 whole writes per five seconds with one 250 ms stall.
            maximum = int(Fraction(str(row['active_MBps']))*(4750000//120))
            x, y = [int(v) for v in row['aspect'].split(':')]
            def cost(n):
                payload = (x*n*row['bits']+7)//8*y*n
                return ((payload+44+4095)//4096)*4096
            n = max(i for i in range(2, min(2000//x, 1126//y)+1, 2) if cost(i) <= maximum)
            self.assertEqual(row['maximum']['size'], [x*n, y*n])
            self.assertEqual(row['maximum']['record_bytes'], cost(n))
            self.assertEqual(row['maximum']['worst_lost'], 0)
            self.assertEqual(row['maximum']['distinct'], 2880)
            if row['next_reason'] == 'writer':
                self.assertGreater(cost(n+2), maximum)
                self.assertLess(row['next_crop']['cycle_slack_us'], 0)
        self.assertEqual(snapshot, capacity())
        self.assertEqual([r['next_crop'].get('worst_lost')
                          for r in snapshot['storage_models'][:4]], [5, 21, None, 51])

    @unittest.skipUnless(find_spec('numpy'), 'NumPy required')
    def test_cropped_map3_pixels(self):
        rec = read_json('baseline.json')['liveview']['rows'][3]
        for case in read_json('capacity.json')['storage_models']:
            if case['bits'] != 12:
                continue
            self.assertEqual(case['synthetic_pixels']['verified'], 2880)
            p = Trial(tuple(case['maximum']['size']), speed=case['active_MBps'])
            for split in (False, True):
                result = pixels(p, schedule(p)[1][:12], rec, format5=True, split_rows=split)
                self.assertEqual(result['verified'], 12)

    def test_storage_and_still_limits(self):
        rows = read_json('capacity.json')['storage_models']
        self.assertEqual([r['fixed_bank_budget'][0] for r in rows[:4]], [1080, 1440]*2)
        self.assertEqual([r['hypothetical_still_14'][0] for r in rows[4:8]],
                         [[878, 878], [1344, 756], [878, 878], [1504, 846]])
        with self.assertRaises(ValueError):
            capacity(0)

    def test_drive_and_descriptor(self):
        r = read_json('sensor.json')
        self.assertIsNone(r['measured_adc_bits'])
        self.assertEqual(r['still_code_drive_sync'], {'12': [2, 3, 22], '13': [1, 2, 21], '14': [0, 1, 20]})
        rows = r['view_on_still']
        self.assertEqual(len(rows), 10)
        self.assertEqual([(x['map'], x['drive']) for x in rows[:2]], [(4, 12), (16, 10)])
        for x in rows:
            self.assertNotEqual(x['drive'], 1)
            self.assertNotEqual(x['sync'], 20)
            self.assertEqual(x['live']['format'], 5)
            self.assertEqual(x['copied']['format'], 8)
            self.assertEqual(x['transfer_control'], [3, x['copied']['pitch'], x['copied']['width']*2])

    @unittest.skipUnless(III.exists(), 'Owner archive required')
    def test_sensor_replay(self):
        self.assertEqual(sensor(View(inspect(III, GR3X)[0], 'IIIx')), read_json('sensor.json'))
