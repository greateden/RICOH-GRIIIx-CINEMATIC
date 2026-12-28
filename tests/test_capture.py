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
                           ('target_ms', 170), ('map', 3), ('capture_us', 145000)]:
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
                [sys.executable, '-m', 'grlab.capture', raw, events, '--marks', *map(str, MARKS)]))
            self.assertEqual(report['distinct_events'], 1440)
            self.assertTrue(report['source_on_24_grid'])
            self.assertEqual(report['reference_size'], list(SIZE))
