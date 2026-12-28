"""Readout names, later still events and ordinary-view mode requests."""
from pathlib import Path
import unittest

from grlab.standby import standby
from grlab.still_event import still_event
from run import III, GR3X, View, inspect, read_json


class Readouts(unittest.TestCase):
    def test_names_cover_the_replayed_selectors(self):
        catalogue = read_json('standby.json')['selectors']
        baseline = read_json('baseline.json')['liveview']
        drives = read_json('scan.json')['samples']['selector_to_drive']
        self.assertEqual({k: r['drive'] for k, r in catalogue.items()}, drives)
        for k, r in read_json('routes.json')['sync'].items():
            self.assertEqual(dict(**r, drive=drives[k]), catalogue[k])
        text = (Path(__file__).resolve().parents[1]/'docs/readouts.md').read_text()
        table = text.split('## Drive names')[0].split('|---|')[-1]
        rows = [r.split(' | ') for r in table.splitlines() if r.startswith('| ')]
        self.assertEqual(len(rows), 18)
        for i, row in enumerate(rows):
            self.assertEqual(row[0], f'| {i}')
            self.assertEqual(row[2], '×'.join(map(str, baseline['rows'][i]['active_fields'])))
            labels = []
            for k in baseline['dispatch'][str(i)]:
                r = catalogue[str(k)]
                self.assertEqual(r['map'], i)
                drive = r['drive'] if r['drive'] is not None else '×'
                sync = r['sync'] if r['sync'] is not None else '?'
                labels.append(f'{k}/{drive}/{sync}')
            self.assertEqual(row[3], ', '.join(labels))

    def test_return_does_not_prove_recording_stopped(self):
        cases = read_json('standby.json')['cycles']
        self.assertEqual([r['live'] for r in cases], [[6, 4], [38, 4], [36, 16]])
        for row in cases:
            self.assertEqual(row['live'], row['restored'])
            self.assertEqual(row['movie'], [1, 3])
            self.assertFalse(row['idle_sends'] or row['direct_record']
                             or row['before_mode_ready'] or row['return_while_busy'])
            self.assertEqual((row['residual_flags'], row['remaining_change']), (512, 1))

    def test_two_banks_fit_one_descriptor(self):
        report = read_json('still-event.json')
        self.assertIsNone(report['completed_exposures'])
        self.assertIsNone(report['measured_adc_bits'])
        for row, source in zip(report['maps'], read_json('drive-order.json')['option17'], strict=True):
            later = row.pop('later')
            self.assertEqual(row, source)
            self.assertEqual(later['action3'], dict(record=4, phase=0, raw=[3, 8153]))
            a, b = later['setup']['calls']
            self.assertEqual([a['area'], b['area']], [[0, 0, 2024, 405], [0, 0, 2024, 404]])
            self.assertEqual((a['relative'], b['relative']), (0, 405*4096))
            self.assertEqual(a['stride'], b['stride'])
            self.assertEqual(b['relative']+404*b['stride'], 809*row['pitch'])
            changed, raster, first, second = later['controls']
            self.assertEqual(changed['calls'][0]['area'][1], 4)
            self.assertEqual([(r['relative'], r['stride']) for r in raster['calls']],
                             [(0, 8192), (4096, 8192)])
            self.assertFalse(first['calls'] or second['calls'])

    def test_success_can_repeat_without_pixel_data(self):
        for row in read_json('still-event.json')['maps']:
            later = row['later']
            first, second = later['same_input_twice']
            self.assertEqual(first, second)
            self.assertEqual(first['returned'], 1)
            self.assertEqual(first['waits'], [[68, 1, 32000], [176, 256, 10000], [176, 32, 2000]])
            extra, late, refused = later['injected_events']
            self.assertEqual(extra['waits'][1:], first['waits'])
            self.assertEqual((late['flag87'], late['returned']), (1, 1))
            self.assertEqual((refused['flag87'], refused['returned']), (0, 0))

    @unittest.skipUnless(III.exists(), 'Owner archive required')
    def test_replay(self):
        u = View(inspect(III, GR3X)[0], 'IIIx')
        self.assertEqual(standby(u), read_json('standby.json'))
        self.assertEqual(still_event(u), read_json('still-event.json'))
