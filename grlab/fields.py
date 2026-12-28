"""Encode moving synthetic row markers with host x264 and check decoded order."""
from fractions import Fraction
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

import numpy as np
from .reader import require


def marker(n):
    # Different position for every exposure during a 1440-frame trial.
    return 32+16*(n % 100)+n//100


def positions(n, scan):
    first = 2*n if scan == 'i' else n
    return marker(first), marker(first+(scan == 'i'))


def encode(path, w, h, scan, fps, count):
    # The encoder takes whole woven pictures. Frame rate here counts pairs.
    options = ['-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '10', '-threads', '3']
    if scan != 'p':
        options += ['-vf', 'setfield=tff', '-flags', '+ilme+ildct', '-x264-params', 'tff=1']
    cmd = ['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-s', f'{w}x{h}', '-pix_fmt',
           'yuv420p', '-framerate', str(fps), '-i', '-', '-an', *options, str(path)]
    frame = np.full((h*3//2, w), 128, 'u1')
    with sp.Popen(cmd, stdin=sp.PIPE) as proc:
        for n in range(count):
            frame[:h].fill(16)
            for row, x in enumerate(positions(n, scan)):
                frame[row:h:2, x:x+32] = 235
            proc.stdin.write(frame)
        proc.stdin.close()
        require(proc.wait() == 0, 'Host encoding failed')


def trial(folder, w, h, scan='p', fps=24, seconds=1, pad=0):
    path = folder/'coded.mp4'
    count = fps*seconds
    encode(path, w, h+2*pad, scan, fps, count)
    if pad:
        cropped = folder/'display.mp4'
        sp.run(['ffmpeg', '-v', 'error', '-i', str(path), '-c:v', 'copy', '-bsf:v',
                f'h264_metadata=crop_top={pad}:crop_bottom={pad}', str(cropped)], check=True)
        path = cropped
    report = json.loads(sp.check_output([
        'ffprobe', '-v', 'error', '-show_entries',
        'stream=width,height,field_order,codec_name,pix_fmt,time_base:frame=pts,interlaced_frame,top_field_first',
        '-of', 'json', str(path)]))
    stream = report['streams'][0]
    require((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height']) ==
            ('h264', 'yuv420p', w, h), 'Decoded geometry')
    order = 'progressive' if scan == 'p' else 'tt'
    require(stream['field_order'] == order and len(report['frames']) == count, 'Field order or count')
    tick = Fraction(stream['time_base'])
    for n, frame in enumerate(report['frames']):
        require(frame['pts']*tick*fps == n, 'Missing, late or duplicate presentation time')
        require(frame['interlaced_frame'] == (scan != 'p')
                and (scan == 'p' or frame['top_field_first']), 'Frame field flags')
    # Decode only two adjacent lines into Python. Check both leading edges.
    raw = sp.check_output(['ffmpeg', '-v', 'error', '-threads', '3', '-i', str(path), '-vf',
                           f'crop=iw:2:0:{2*(h//4)}', '-fps_mode', 'passthrough',
                           '-pix_fmt', 'gray', '-f', 'rawvideo', '-'])
    lines = np.frombuffer(raw, 'u1').reshape(count, 2, w)
    edges = np.argmax(lines > 128, axis=2)
    require(np.array_equal(edges, [positions(n, scan) for n in range(count)]), 'Motion control')
    return dict(display=[w, h], input_height=h+2*pad, scan=scan, field_order=order,
                pictures_per_second=fps, verified_pts=count, distinct_positions=len(np.unique(edges)),
                differing_row_pairs=int(np.count_nonzero(edges[:, 0] != edges[:, 1])))


def run():
    cases = [(1920, 1080), (2464, 1386), (2560, 1440, 'p', 24, 60),
             (2560, 1440, 'p', 24, 1, 80), (2624, 1476), (3072, 1728, 'p', 24, 60),
             (3840, 2160, 'p', 24, 60), (3840, 2160, 'i', 24), (3840, 2160, 'i', 25),
             (3840, 2160, 'p', 50), (2496, 1404, 'i', 25), (3840, 2160, 'PsF', 24)]
    rows = []
    for case in cases:
        with TemporaryDirectory() as tmp:
            rows.append(trial(Path(tmp), *case))
    version = sp.check_output(['ffmpeg', '-version'], text=True).split()[2]
    return dict(camera_tested=False, synthetic=True, ffmpeg=version, encoder='libx264',
                preset='ultrafast', crf=10, trials=rows)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
