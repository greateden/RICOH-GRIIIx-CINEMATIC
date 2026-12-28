"""Cross-check sample coding, timing limits and non-RAW driver controls."""
from fractions import Fraction
from importlib.util import find_spec
import unittest

from grlab.scan import budgets, scan
from grlab.continuity import Trial, schedule
from grlab.spool import Ring, verify
from run import GR3X, GR4, III, IV, View, inspect, read_json


class EvidenceTests(unittest.TestCase):
    def test_wide_period_controls(self):
        rows = read_json('scan.json')['synthetic_wide_feedback']
        self.assertEqual(len(rows), 10)
        for row in rows:
            line = [Fraction(1520, 54), Fraction(1384000, 49152)][row['flag']]
            count = row['periods']*row['base']+row['extended_intervals']
            self.assertEqual(round(float(count*line-60_000_000), 3), row['error_to_60s_us'])
            target = 1_000_000//(row['rate'][0]*line)
            if row['base'] == target:
                self.assertLess(row['maximum_error_to_request_us'], 61)
            else:
                self.assertGreater(abs(row['error_to_60s_us']), 9000)

    def test_limits_without_truncating_line_time(self):
        result = budgets([Fraction(1520, 54), Fraction(1384000, 49152)])
        self.assertEqual(result, read_json('scan.json')['timing'])
        self.assertEqual(result['aligned_16_at_24'], [2560, 1440])
        self.assertEqual(result['sensitivity_79_extra_rows'], [2464, 1386])
        for name, row in result['rates'].items():
            fields = 2 if name.endswith('i') else 1
            w, h = row['optimistic_420']
            self.assertEqual(w*9, h*16)
            self.assertEqual(h % (fields*2), 0)
            self.assertLessEqual(h//fields, min(row['rows_per_event']))
            self.assertGreater(h//fields+18, min(row['rows_per_event']))
            if name != '24i':
                self.assertGreater(min(row['uhd_us']), row['period_us'])
        self.assertEqual(result['rates']['50i']['paired_or_whole_per_second'], 25)

    def test_size_and_timing_are_independent(self):
        r = read_json('scan.json')
        d = r['driver']
        self.assertEqual(d['admitted_class_index_width_height'],
                         {'0': [0, 1920, 1080], '1': [2, 1280, 720], '2': [5, 640, 480]})
        self.assertEqual(d['explicit_grid_times_16']['37'], [3072, 1728])
        self.assertEqual(d['blocks_at_clock4']['37'], 192*108)
        self.assertNotIn(160*90, d['blocks_at_clock4'].values())
        self.assertEqual(d['forced_1440_grid']['counted'], 192*108)
        self.assertEqual(d['forced_1440_grid']['required'], 160*90)
        self.assertTrue(all(x == [107] for x in d['differing_bytes_from_clock4'].values()))
        for case in r['windows']['wide']:
            self.assertEqual(case['automatic'], [0, 0, 8160])
            self.assertEqual(case['destination'], [1920, 1080])
        self.assertTrue(r['fast'][0]['veto'])
        self.assertEqual(r['fast'][0]['selector'], 17)
        self.assertEqual(r['windows']['map3'][1]['source'], [1920, 1082])

    def test_14_bit_route(self):
        r = read_json('scan.json')
        self.assertEqual(r['still_14']['maximum_rows_24'], [878, 878])
        s = r['samples']
        self.assertEqual(s['histogram']['nonzero_bins'], [4096, 16384])
        self.assertEqual(s['lv_formats'], [5]*18)
        self.assertEqual(s['still_drives'], [3, 1])
        self.assertNotIn(1, s['selector_to_drive'].values())
        self.assertEqual([k for k, v in s['selector_to_drive'].items() if v is None],
                         ['26', '27', '28'])
        for row in s['controls']:
            self.assertEqual(row['relabel_only'], [3, 3072, 4096])
            self.assertEqual(row['calibration'], [3, 4096, 4096])
            self.assertEqual(row['rebuilt']['format'], 5)
            self.assertEqual(row['live_windows'][1][5]//3072, 570 if row['map'] == 3 else 405)
        self.assertIsNone(s['measured_adc_bits'])

    def test_host_fields(self):
        r = read_json('fields.json')
        self.assertTrue(r['synthetic'] and not r['camera_tested'])
        for case in r['trials']:
            factor = 2 if case['scan'] == 'i' else 1
            self.assertEqual(case['distinct_positions'], factor*case['verified_pts'])
            self.assertEqual(case['differing_row_pairs'], (factor-1)*case['verified_pts'])
        self.assertEqual([case['display'] for case in r['trials'] if case['verified_pts'] == 1440],
                         [[2560, 1440], [3072, 1728], [3840, 2160]])

    def test_storage_pressure(self):
        r = read_json('format5.json')
        for row in r['storage_models_only']:
            p = Trial(size=tuple(row['size']), speed=row['speed'], storage_bits=row['bits'])
            self.assertEqual(schedule(p)[0]['worst_rolling_minute'], row['worst_lost'])
        self.assertEqual([x['worst_lost'] for x in r['storage_models_only']
                          if x['size'][0] == 1080 and x['speed'] == 45.6], [0, 169, 327])

    @unittest.skipUnless(III.exists() and IV.exists(), 'Owner archives required')
    def test_firmware_replay(self):
        u = View(inspect(III, GR3X)[0], 'IIIx')
        v = View(inspect(IV, GR4)[0], 'IV')
        self.assertEqual(scan(u, v), read_json('scan.json'))


@unittest.skipUnless(find_spec('numpy'), 'NumPy required')
class PixelTests(unittest.TestCase):
    def test_sample_order(self):
        import numpy as np
        from grlab.bayer import packed
        from grlab.virtual import decode5, pack5
        data = np.array([[0x123, 0xabc]], 'u2')
        self.assertEqual(pack5(data), bytes.fromhex('23c1ab'))
        self.assertEqual(packed(data, 12), bytes.fromhex('123abc'))
        all_codes = np.arange(4096, dtype='u2').reshape(8, 512)
        self.assertTrue(np.array_equal(decode5(pack5(all_codes), 512, 8), all_codes))
        with self.assertRaises(ValueError):
            decode5(bytes(2), 2, 1)

    def test_full_chart_and_wrong_order(self):
        import numpy as np
        from grlab.bayer import chart, crop, packed, regrid, unpacked
        from grlab.virtual import decode5, synthetic_buffer
        maps = read_json('baseline.json')['liveview']['rows']
        for i, size in [(4, (1200, 800)), (16, (1200, 800)), (3, (1080, 1080)), (3, (1920, 1080))]:
            rec = maps[i]
            image = chart(*rec['active_fields'], n=6)
            expected = regrid(image) if i != 3 else crop(image, *size)
            raster = synthetic_buffer(rec, image, format5=True)
            rows = np.frombuffer(raster, 'u1').reshape(-1, rec['pitch'])
            banks = rows[::2].tobytes()+rows[1::2].tobytes()
            for buf, split, match in ((raster, False, True), (banks, True, True), (banks, False, False)):
                ring = Ring(rec, size, 1)
                ring.submit(buf, 0, 0, 0, lambda: True, split_rows=split)
                pixels = verify(ring.buffers[0], rec, size, 0)[2]
                values = decode5(pixels, *size)
                self.assertEqual(np.array_equal(values, expected), match)
                if match:
                    self.assertTrue(np.array_equal(unpacked(packed(values, 12), *size, 12), expected))
            with self.assertRaisesRegex(ValueError, 'full descriptor'):
                Ring(rec, size, 1).submit(banks, 0, 0, 0, lambda: True, active_rows=True, split_rows=True)
