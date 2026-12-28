"""Offline guard, handshake, sensor and encoder replays."""
import importlib.util
import unittest

from grlab.imaging import View
from grlab.reader import GR3X, GR4, inspect
from grlab.recording import recording
from run import III, IV, read_json


@unittest.skipUnless(III.exists() and IV.exists(), 'Owner archives required')
class RecordingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u = View(inspect(III, GR3X)[0], 'IIIx')
        cls.r = recording(cls.u, View(inspect(IV, GR4)[0], 'IV'))

    def test_record_and_retention(self):
        self.assertEqual(self.r, read_json('recording.json'))
        self.assertEqual(self.r['blocked'], {'4': [22], '16': [17, 27], '3': []})
        self.assertEqual(self.r['debug_movie']['assertions'], 253)
        self.assertEqual(self.r['handoff']['released'], 1440)
        for row in self.r['transitions']:
            self.assertEqual(row['proposed'], 1)
            self.assertEqual(row['rate'], [24000, 1001])
            self.assertEqual(row['messages'], ['0x4b441002', '0x4b441003'])
            if row['override_proposal'] is None:
                self.assertEqual(row['applied'], [1, 3])
                self.assertEqual(row['codec_source'][-2:], [1800, 1014])
            else:
                self.assertEqual(row['live'], row['applied'])
        rows = self.r['cadence']
        self.assertEqual([r['repeated'] for r in rows if r['selector'] == 1], [1, 2])
        for row in self.r['map3_alternatives']:
            self.assertEqual(row['applied'][1], 3)
            for case in rows:
                if case['selector'] == row['applied'][0]:
                    self.assertEqual(case['unique'], 1440)
                    self.assertGreater(case['source_gap_us'][1], 60000)

    def test_sensor_controls(self):
        p = self.r['precision']
        self.assertIsNone(p['measured_bits'])
        self.assertEqual(p['still']['default'], p['still']['14'])
        for i, bits in enumerate(('14', '13', '12')):
            r = p['still'][bits]
            self.assertEqual([r['code'], r['sync'], r['drive']['mode']], [i, 20+i, i+1])
            self.assertEqual(r['still']['pitch'], 12224)
            self.assertEqual(r['live_control'], dict(format=5, width=2048, pitch=3072))

    def test_uhd_controls(self):
        uhd = self.r['uhd']
        self.assertFalse(uhd['classes'][3]['class_accepted'])
        self.assertEqual(uhd['classes'][3]['index'], uhd['classes'][2]['index'])
        self.assertEqual(uhd['iv_class3']['index'], 13)
        for window in uhd['synthetic_windows'].values():
            self.assertEqual(window['source'][-2:], [3840, 2160])
            self.assertEqual(window['original_output'][:2], [1920, 1080])
            self.assertEqual(window['forced_padded_active_offset'], [3840, 2176, 3840, 2160, 1080, 920])
        a, b, c, d, e, f = uhd['encoder']['driver']
        self.assertEqual([a['blocks'], b['blocks'], c['blocks']], [120*68, 240*135, 240*135])
        self.assertEqual(b['mode'], '0x113')
        self.assertNotEqual(b['mode'], c['mode'])
        self.assertFalse(d['accepted_prefix'] or e['accepted_prefix'])
        self.assertEqual(f['timing_fields'], [48, 1])
        timing = uhd['timing']
        self.assertGreater(min(timing['shortest_ns']), timing['maximum_ns_per_line_without_blanking'])

    @unittest.skipUnless(importlib.util.find_spec('numpy'), 'NumPy required')
    def test_moving_target(self):
        from grlab.motion import motion
        r = motion(self.u)
        self.assertEqual(r, read_json('motion.json'))
        for case in r['results']:
            self.assertEqual(case['distinct_events'], 1440)
            self.assertEqual(case['windows_with_pending'], 0)
            self.assertEqual(case['edges_within_one_percent'], case['movie'][1] in (4, 16))
