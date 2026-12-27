"""These tests read the baseline only. Run without original firmware or NumPy."""
import json
import unittest
from pathlib import Path

from grlab.feasibility import raw_costs, uhd_geometry

FILE = Path(__file__).resolve().parents[1] / "evidence" / "baseline.json"


class FeasibilityTests(unittest.TestCase):
    def setUp(self):
        self.baseline = json.loads(FILE.read_text(encoding="utf-8"))

    def test_geometry_requires_both_axes(self):
        # Map 12 has enough horizontal samples but only 2000 rows.
        self.assertEqual(uhd_geometry(self.baseline), [10, 11])
        self.assertFalse(self.baseline["camera_tested"])

    def test_packed_rates(self):
        rows = list(raw_costs(self.baseline))
        self.assertEqual(len(rows), 9)
        self.assertEqual([r["MBps"] for r in rows if r["packed_bits"] == 14],
                         [40.32, 48.9888, 87.0912])
        self.assertEqual({r["sensor_precision"] for r in rows}, {"unknown"})
        self.assertEqual({r["camera_capture"] for r in rows}, {"untested"})

    def test_card_budget_is_an_assumption(self):
        for speed, expected in [(57, 5.28), (45, -4.32)]:
            rows = list(raw_costs(self.baseline, speed))
            self.assertEqual(rows[2]["margin_MBps"], expected)

    def test_exclude_oversize_crop(self):
        self.baseline["liveview"]["rows"][3]["active_fields"][1] = 900
        with self.assertRaisesRegex(ValueError, "does not fit"):
            list(raw_costs(self.baseline))

    def test_reject_invalid_card_speed(self):
        for value in [float("nan"), float("inf"), -1.0, 0]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                list(raw_costs(self.baseline, value))
