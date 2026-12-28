"""Trace controls with synthetic clocks and marker coordinates."""
import csv
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from grlab.capture import audit, dng_size

SIZE = (1200, 800)
MARKS = (420, 780, 240, 560)


def trace():
    rows = [dict(phase='live', selector=6, map=4, capture_us=0)]
    for i in range(1440):
        now = round(i*1_000_000/24)+100_000
        rows.append(dict(phase='movie', width=1200, height=800, selector=6, map=4,
                         sequence=i, capture_us=now, source=i, source_us=now-1000,
                         target_ms=now//1000, slot=i%4, acquire_us=now-500,
                         copy_done_us=now+1000, release_us=now+2000,
                         finish_us=now+40000, status='ok',
                         left=420, right=780, top=240, bottom=560))
    return rows


class CaptureTests(unittest.TestCase):
    def test_change_and_edges(self):
        rows = trace()
        result = audit(rows, SIZE, MARKS)
        self.assertEqual(result['min_slot_slack_us'], 164166)
        self.assertTrue(result['same_map'] and result['edges_within_one_percent'])
        for row in rows[1:]:
            row.update(selector=1, map=3, width=1080, height=1080, left=240, right=840,
                       top=274, bottom=807)
        square = audit(rows, SIZE, MARKS)
        self.assertFalse(square['same_map'])
        self.assertFalse(square['edges_within_one_percent'])
        self.assertEqual(square['projected_edges'][:2], [[0.23, 0.23], [0.77, 0.77]])

    def test_false_positives(self):
        rows = trace()
        with self.assertRaisesRegex(ValueError, '1440'):
            audit(rows[:-1], SIZE, MARKS)
        for key, value in [('source', 0), ('source_us', rows[1]['source_us']),
                           ('target_ms', rows[1]['target_ms']), ('finish_us', 0),
                           ('sequence', 77), ('release_us', 500000), ('slot', 5),
                           ('copy_done_us', 150000), ('status', 'overwritten'),
                           ('target_ms', 170), ('map', 3), ('capture_us', 145000),
                           ('slot', 1.9), ('slot', True), ('acquire_us', -1),
                           ('sequence', 1.1), ('release_us', 2**64)]:
            with self.subTest(key=key, value=value):
                bad = [*rows[:2], dict(rows[2], **{key: value}), *rows[3:]]
                with self.assertRaises(ValueError):
                    audit(bad, SIZE, MARKS)

    def test_independent_does_not_imply_uniform(self):
        rows = trace()
        for row in rows[1:]:
            stamp = 100000 + row['sequence']*25//24*40000
            row.update(source_us=stamp, target_ms=stamp//1000)
        result = audit(rows, SIZE, MARKS)
        self.assertFalse(result['source_on_24_grid'])
        self.assertEqual(result['source_gap_us'], [40000, 80000])
        with self.assertRaisesRegex(ValueError, 'Source off'):
            audit(rows, SIZE, MARKS, strict_24=True)

    def test_strict_square_queue_and_skipped_exposure(self):
        from grlab.continuity import Trial, schedule
        rows = trace()[:2]
        template = rows.pop()
        stats, events = schedule(Trial())
        for i, (stamp, finish) in enumerate(events):
            now = stamp+100000
            rows.append(dict(template, sequence=i, selector=1, map=3, width=1080, height=1080,
                             left=240, right=840, top=274, bottom=807, capture_us=now,
                             source=i+10, source_us=now, target_ms=now//1000, slot=i%4,
                             acquire_us=now, copy_done_us=now+8000, release_us=now+10000,
                             finish_us=finish+100000))
        result = audit(rows, SIZE, MARKS, strict_24=True)
        self.assertEqual(result['windows'], 1441)
        self.assertEqual(result['source_minutes']['at_exposure'], [1440, 1441])
        self.assertFalse(result['source_minutes']['exact_1440'])
        self.assertEqual(result['windows_with_pending'], stats['windows_with_pending'])
        self.assertEqual(stats['windows_with_pending'], 1441)
        self.assertEqual(result['peak_output_records'], stats['peak'])
        self.assertEqual(result['max_copy_us'], 8000)
        self.assertEqual(result['min_copy_to_release_us'], 2000)
        rows[-1]['source'] += 1
        with self.assertRaisesRegex(ValueError, 'Missing source'):
            audit(rows, SIZE, MARKS, strict_24=True)

    @unittest.skipUnless(importlib.util.find_spec('numpy'), 'NumPy required')
    def test_dng_and_csv_cli(self):
        import numpy as np
        from grlab.bayer import dng
        with self.assertRaisesRegex(ValueError, '3:2'):
            dng_size(dng(np.zeros((100, 100), dtype='u2')))
        with TemporaryDirectory() as tmp:
            raw, events = Path(tmp)/'still.dng', Path(tmp)/'events.csv'
            raw.write_bytes(dng(np.zeros((800, 1200), dtype='u2')))
            rows = trace()
            with events.open('w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[1]))
                writer.writeheader()
                writer.writerows(rows)
            report = json.loads(subprocess.check_output(
                [sys.executable, '-m', 'grlab.capture', raw, events, '--strict-24',
                 '--marks', *map(str, MARKS)]))
            self.assertTrue(report['strict_24'])
            self.assertIsNone(report['source_minutes']['exact_1440'])
            self.assertEqual(report['distinct_events'], 1440)
            self.assertTrue(report['source_on_24_grid'])
            self.assertEqual(report['reference_size'], list(SIZE))
            with events.open('w') as f:
                f.write('phase,slot,slot\n')
            result = subprocess.run([sys.executable, '-m', 'grlab.capture', raw, events,
                                     '--marks', *map(str, MARKS)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('duplicate CSV', result.stderr)

    @unittest.skipUnless(importlib.util.find_spec('numpy'), 'NumPy required')
    def test_dng_crop_bounds_and_ambiguous_fields(self):
        import numpy as np
        from struct import pack_into, unpack_from
        from grlab.bayer import dng
        raw = dng(np.zeros((8, 12), dtype='u2'))
        offsets = {unpack_from('<H', raw, p)[0]: p
                   for p in range(10, 10+12*unpack_from('<H', raw, 8)[0], 12)}
        for tag, field, value in ((256, 8, 11), (50720, 8, len(raw)),
                                  (50706, 4, 0), (271, 0, 262)):
            data = bytearray(raw)
            pack_into('<I' if field else '<H', data, offsets[tag]+field, value)
            with self.assertRaises(ValueError):
                dng_size(data)
        with self.assertRaises(ValueError):
            dng_size(raw[:20])
