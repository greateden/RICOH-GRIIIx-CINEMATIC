"""Optional byte-level tests of packed 12-bit Bayer selection."""
import json
from pathlib import Path
import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, 'Requires NumPy')
class PackedTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'evidence' / 'baseline.json'
        self.maps = json.loads(path.read_text())['liveview']['rows']

    def test_active_boundaries_and_phase(self):
        from grlab.bayer import packed
        from grlab.virtual import decode_msb, packed_window

        for i, width, height in [(4, 1200, 800), (16, 1200, 800),
                                 (3, 1080, 1080), (15, 1920, 1080)]:
            rec = self.maps[i]
            sw, sh = rec['bayer_fields']
            x, y = rec['origin_fields']
            # Distinct column numbers and row parity, with a separate margin.
            src = np.full((sh, sw), 4095, dtype='u2')
            aw, ah = rec['active_fields']
            src[y:y+ah, x:x+aw] = np.arange(aw) + (np.arange(ah)[:, None] % 2)*2048
            view = packed_window(packed(src, 12), rec, width, height)
            out = decode_msb(view.tobytes(), width, height)
            self.assertFalse(np.any(out == 4095))
            self.assertTrue(np.all((out & 1) == np.arange(width) % 2))
            self.assertTrue(np.all((out >> 11) == (np.arange(height)[:, None] % 2)))
            ends = {1200: [0, 1999], 1080: [460, 1539], 1920: [40, 1959]}
            self.assertEqual(out[0, [0, -1]].tolist(), ends[width])

    def test_diagnostic_length_is_not_the_descriptor(self):
        from grlab.virtual import packed_window

        rec = self.maps[4]
        with self.assertRaisesRegex(ValueError, 'buffer'):
            packed_window(bytes(rec['diagnostic_request_bytes']), rec, 1200, 800)
        with self.assertRaisesRegex(ValueError, 'Active area'):
            packed_window(bytes(3072*809), dict(rec, origin_fields=[23, 8]), 1200, 800)
        for origin in ([-2, 8], [22, -2]):
            with self.assertRaisesRegex(ValueError, 'Active area'):
                packed_window(bytes(3072*809), dict(rec, origin_fields=origin), 1200, 800)
        for data in (np.zeros(3072*809, 'u2'), memoryview(bytes(3072*809*2))[::2]):
            with self.assertRaisesRegex(ValueError, 'buffer'):
                packed_window(data, rec, 1200, 800)

    def test_bad_packing_cannot_silently_pad_or_truncate(self):
        from grlab.bayer import crop_origin, packed, unpacked
        from grlab.samples import histogram
        for n in (2, 4):
            with self.assertRaisesRegex(ValueError, 'strip length'):
                unpacked(bytes(n), 2, 1, 12)
        with self.assertRaises(ValueError):
            packed(np.zeros((2, 3), 'u2'), 12)
        with self.assertRaisesRegex(ValueError, 'Bad crop'):
            crop_origin(20, 10, -2, 2)
        for fmt, pitch in ((5, 5), (8, 7)):
            with self.assertRaisesRegex(ValueError, 'Short histogram'):
                histogram(None, fmt, 4, 1, pitch, bytes(pitch))

    def test_overwrite_during_repeated_exposure(self):
        from grlab.stream import Trial, simulate
        from grlab.virtual import verify_pixels

        trial = Trial(1, 1440000, source_hz=3, pause_ms=250, ownership='borrow')
        counts, trace = simulate(lambda cursor, mask: (cursor + 1) % 4, trial)
        self.assertEqual((counts['overwritten'], counts['repeats']), (4, 14))
        self.assertEqual(verify_pixels(self.maps[4], 1200, 800, trace, 'borrow'), 3)
