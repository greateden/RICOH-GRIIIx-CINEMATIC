"""Host boundaries for the RAM probes. No device access or fault rates inferred."""
from importlib.util import find_spec
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

from grlab.imaging import ImageTest, TEMP
from grlab.video171 import BIAS, read
from run import III, IV, ROOT


def audit_probes():
    """Install a process-local Python audit hook before importing the entry point."""
    import contextlib
    import io
    import json
    import os
    import runpy
    import sys

    blocked = []
    writing = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

    def audit(event, args):
        if event == 'open':
            path, _, flags = args
            forbidden = flags & writing or str(path).startswith(('/dev/', '/Volumes/'))
        else:
            forbidden = event.startswith(('socket.', 'subprocess.', 'os.exec', 'os.spawn',
                                           'os.posix_spawn', 'os.fork', 'ctypes.dlopen'))
            forbidden |= event in {'os.system', 'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir',
                                   'os.truncate', 'os.chmod', 'os.symlink', 'os.link'}
        if forbidden:
            blocked.append(event)
            raise PermissionError(event)

    sys.addaudithook(audit)
    # Synthetic audit events only. No file is opened or device addressed here.
    for event, args in [('open', ('example', 'w', writing)), ('socket.connect', ()),
                        ('subprocess.Popen', ()), ('os.remove', ()), ('ctypes.dlopen', ())]:
        try:
            sys.audit(event, *args)
        except PermissionError:
            continue
        raise AssertionError(event)
    blocked.clear()
    reports = ('restart', 'contents', 'lifecycle', 'pool', 'cancel', 'events', 'files', 'ownership')
    for action in ('check', 'replay', *reports):
        sys.argv = ['run.py', action]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            runpy.run_path('run.py', run_name='__main__')
        if action in reports:
            name = action+'-bound' if action in ('restart', 'contents') else action
            with open('evidence/'+name+'.json', encoding='utf-8') as f:
                if json.loads(output.getvalue()) != json.load(f):
                    raise AssertionError(action)
        if blocked:
            raise AssertionError(blocked)
        print(action)


class Boundaries(unittest.TestCase):
    def test_frame_boundary_shift_with_unchanged_concatenation(self):
        from grlab.reader import check_sequence, sample_manifest, sha
        with self.assertRaisesRegex(ValueError, 'manifest'):
            sample_manifest([])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder/'SYNTHETIC_2x2_24p'
            path.mkdir()
            item = dict(size=[2, 2], frames=24, bytes=48, sha256=sha(bytes(48)))
            frames = [path/f'CFA_{i:04d}.dng' for i in range(24)]
            for frame in frames:
                frame.write_bytes(bytes(2))
            check_sequence(folder, item)
            frames[0].write_bytes(bytes(1))
            frames[1].write_bytes(bytes(3))
            with self.assertRaisesRegex(ValueError, 'size'):
                check_sequence(folder, item)
            (path/'CFA_0024.dng').write_bytes(b'')
            with self.assertRaisesRegex(ValueError, 'sequence'):
                check_sequence(folder, item)

    @unittest.skipUnless(find_spec('numpy'), 'NumPy required')
    def test_libtiff_with_two_homebrew_architectures(self):
        from unittest.mock import patch
        from grlab import validate_clips as clips
        with patch.object(clips.platform, 'system', return_value='Darwin'), \
                patch.object(clips.platform, 'machine', return_value='arm64'), \
                patch.object(clips, 'find_library', return_value='/usr/local/lib/libtiff.dylib'), \
                patch.object(Path, 'is_file', return_value=True) as present:
            self.assertEqual(clips.tiff_library(), '/opt/homebrew/opt/libtiff/lib/libtiff.dylib')
            present.return_value = False
            self.assertEqual(clips.tiff_library(), '/usr/local/lib/libtiff.dylib')

    def test_instruction_and_data_extents(self):
        class Code:
            def w(self, pc):
                return 0xe1a00000

            def read(self, a, n):
                return bytes(n)

        t = ImageTest(Code(), [(0, 1)])
        with self.assertRaisesRegex(ValueError, 'control flow'):
            t.run(0, (4,))
        for start in (TEMP-1, TEMP+0x50000-1, 0xffffffff):
            with self.assertRaises(ValueError):
                t.read(start, 2)
        with self.assertRaises(ValueError):
            read(bytes(8), BIAS, -1)

    def test_repeated_service_stops_are_bounded(self):
        t = ImageTest(None, [])
        with self.assertRaisesRegex(ValueError, 'without instruction progress'):
            for _ in range(65):
                t.run(0, (0,))

    def test_shifter_carry_and_long_multiply_flags(self):
        class Code:
            def w(self, pc):
                return op

        # MOVS with a shift, rotated immediate, RRX and register shifts.
        for op, a, count, expected, carry in (
                (0xe1b00081, 1 << 31, 0, 0, True), (0xe3b00102, 0, 0, 1 << 31, True),
                (0xe1b00061, 3, 0, 1, True), (0xe1b00211, 1, 32, 0, True),
                (0xe1b00231, 1 << 31, 33, 0, False), (0xe1b00251, 1 << 31, 40, 0xffffffff, True),
                (0xe1b00271, 1 << 31, 32, 1 << 31, True)):
            t = ImageTest(Code(), [(0, 4)])
            t.r[1:3] = a, count
            t.run(0, (4,))
            self.assertEqual((t.r[0], t.c, t.z), (expected, carry, not expected))
        op = 0xe0910392  # UMULLS r0,r1,r2,r3
        for operand in (0, 65536, 0xffffffff):
            t = ImageTest(Code(), [(0, 4)])
            t.r[2:4] = operand, operand
            t.run(0, (4,))
            self.assertEqual((t.z, t.n), (operand == 0, operand == 0xffffffff))

    def test_unsupported_encodings_never_fall_through(self):
        class Code:
            def w(self, pc):
                return op
        for op in (0xe7ff00d1, 0xe8a10000, 0xe6000010, 0xe1000091, 0xe10f0000):
            with self.subTest(instruction=hex(op)), self.assertRaisesRegex(ValueError, 'Unsupported|Invalid'):
                ImageTest(Code(), [(0, 4)]).run(0, (4,))

    def test_multiply_subtract_is_not_reverse_subtraction(self):
        class Code:
            def w(self, pc):
                return 0xe0603291  # MLS r0,r1,r2,r3
        for first, second, addend in ((7, 3, 24), (0xffffffff, 2, 4), (17, 4, 0)):
            t = ImageTest(Code(), [(0, 4)])
            t.c = t.z = True
            t.r[:4] = 123, first, second, addend
            t.run(0, (4,))
            self.assertEqual(t.r[:4], [(addend-first*second) % 2**32, first, second, addend])
            self.assertTrue(t.c and t.z)

    @unittest.skipUnless(III.is_file() and IV.is_file(), 'Owner archives required')
    def test_offline_cli(self):
        import inspect
        source = inspect.getsource(audit_probes)+'\naudit_probes()'
        result = subprocess.run([sys.executable, '-B', '-c', source], cwd=ROOT,
                                capture_output=True, text=True, timeout=150)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ['check', 'replay', 'restart', 'contents', 'lifecycle', 'pool', 'cancel',
                          'events', 'files', 'ownership'])

    def test_unhandled_calls_and_unconditional_instructions_stop(self):
        class Code:
            def w(self, _):
                return instruction

        for instruction in (0xf2c00010, 0xe12fff33):
            t = ImageTest(Code(), [(0x1000, 0x1004)])
            with self.assertRaisesRegex(ValueError, 'Unsupported'):
                t.run(0x1000, (0x1004,))
            with self.assertRaisesRegex(ValueError, 'length'):
                t.read(TEMP, -1)
            with self.assertRaisesRegex(ValueError, 'length'):
                t.write(TEMP, 0, 0)
            with self.assertRaisesRegex(ValueError, 'store'):
                t.write(TEMP+0x50000-1, 2, 0)

    @unittest.skipUnless(find_spec('numpy') and which('ffmpeg') and which('ffprobe'),
                         'Host NumPy and FFmpeg required')
    def test_local_movie_format(self):
        from optical.compare_clips import measure
        with TemporaryDirectory() as folder:
            movie = Path(folder)/'synthetic.mov'
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                            'color=gray:size=1920x1080:rate=24:duration=5', '-c:v', 'libx264',
                            '-threads', '2', '-preset', 'ultrafast', str(movie)], check=True)
            meta, level, drift, variation = measure(movie)
            self.assertEqual((meta['width'], meta['height']), (1920, 1080))
            self.assertTrue(100 < level < 160)
            self.assertEqual((drift, variation), (0, 0))
            with self.assertRaises(ValueError):
                measure(Path(folder))
