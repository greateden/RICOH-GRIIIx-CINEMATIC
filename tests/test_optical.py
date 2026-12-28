"""Generated chart recordings, including a file with honest PTS and stale pictures."""
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
from shutil import which
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest


@unittest.skipUnless(find_spec('numpy'), 'NumPy required')
class OpticalTests(unittest.TestCase):
    def test_missing_stream_and_changed_frame_dimensions(self):
        from unittest.mock import patch
        from grlab.optical import inspect_movie
        for metadata in (b'{}', b'{"streams":[{"width":800,"height":450}],'
                         b'"frames":[{"width":800,"height":449}]}'):
            with patch('grlab.optical.sp.check_output', return_value=metadata):
                with self.assertRaises(ValueError):
                    inspect_movie(Path(__file__), (310, 490, 145, 305))

    def test_short_ambiguous_and_wrap(self):
        from grlab.optical import summary
        pts = list(range(1441))
        codes = [(round(i*1000/24)+1048500) % 1048576 for i in pts]
        tick = Fraction(1, 24)
        self.assertTrue(summary(pts, tick, codes)['consistent_with_24p_chart'])
        self.assertFalse(summary(pts[:-1], tick, codes[:-1])['consistent_with_24p_chart'])
        for bad in (None, codes[1], codes[1]-1, codes[2]+30):
            copy = codes.copy()
            copy[2] = bad
            self.assertFalse(summary(pts, tick, copy)['consistent_with_24p_chart'])
        with self.assertRaises(ValueError):
            summary(pts+[0], tick, codes+[1])

    def test_gray_code_and_bar(self):
        import numpy as np
        from grlab.optical import samples, decode
        (_, _, w, h), x, y = samples((420, 780, 240, 560), 1200, 800)
        frame = np.zeros((h, w), 'u1')
        def lit(i, j):
            frame[y[i]-1:y[i]+2, x[j]-1:x[j]+2] = 220
        lit(0, 19)
        lit(1, 0)
        self.assertEqual(decode(frame, x, y), 1)
        frame[y[0], x[19]] = 105
        self.assertIsNone(decode(frame, x, y))
        lit(0, 19)
        lit(1, 1)
        self.assertIsNone(decode(frame, x, y))

    @unittest.skipUnless(which('ffmpeg') and which('ffprobe'), 'Host FFmpeg required')
    def test_encoded_moving_target(self):
        import numpy as np
        from grlab.optical import inspect_movie
        # Render the SVG's cell geometry at half scale, centred in a 16:9 frame.
        with TemporaryDirectory() as d:
            for i, rate in enumerate((Fraction(24), Fraction(24000, 1001), Fraction(24))):
                path = Path(d)/f'{i}.mov'
                trace = path.with_suffix('.csv')
                cmd = ['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'gray',
                       '-s', '800x450', '-framerate', str(rate), '-i', '-', '-c:v', 'libx264',
                       '-threads', '3', '-preset', 'ultrafast', '-crf', '12', '-pix_fmt', 'yuv420p',
                       str(path)]
                frame = np.zeros((450, 800), 'u1')
                with sp.Popen(cmd, stdin=sp.PIPE) as proc:
                    for n in range(1442):
                        ms = round((n-1 if i == 2 and n == 720 else n)*1000/rate)
                        frame.fill(0)
                        for j, bit in enumerate(f'{ms ^ (ms >> 1):020b}'):
                            if bit == '1':
                                frame[215:235, 340+6*j:346+6*j] = 255
                        left = 340+6*((ms//50) % 20)
                        frame[241:252, left:left+6] = 255
                        proc.stdin.write(frame)
                    proc.stdin.close()
                    self.assertEqual(proc.wait(), 0)
                stats = inspect_movie(path, (310, 490, 145, 305), trace)
                self.assertEqual(len(trace.read_text().splitlines()), 1443)
                self.assertEqual(stats['unreadable'], 0)
                self.assertEqual(stats['consistent_with_24p_chart'], i == 0)
                self.assertFalse(stats['independent_exposures_verified'])
                self.assertEqual(stats['adjacent_repeats'], int(i == 2))
                expected = 1439 if i == 1 else 1440
                self.assertEqual(stats['pictures_per_window'], [expected, expected])
