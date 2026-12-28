"""Audit an owner's fixed-view timing-chart MOV or MP4 offline, without telemetry."""
import argparse
from bisect import bisect_left
import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess as sp

import numpy as np
from .capture import CLOCK_US, TARGET_US
from .reader import require


def samples(marks, w, h):
    """Project the two strips of optical/timing.html from four cross centres."""
    left, right, top, bottom = marks
    require(0 <= left < right <= w and 0 <= top < bottom <= h, 'Check the four crosses')
    dx, dy = (right-left)/360, (bottom-top)/320
    require(dx*12 >= 6 and dy*22 >= 6, 'Timing cells too small')
    x = [int(left+(66+12*i)*dx) for i in range(20)]
    y = [int(top+i*dy) for i in (160, 203)]
    x0, y0 = x[0]-1, y[0]-1
    width, height = x[-1]+2-x0, y[-1]+2-y0
    return (x0, y0, width, height), np.array(x)-x0, np.array(y)-y0


def decode(crop, x, y):
    """Conservative 3x3 samples. Reject a mixed cell, weak bar or wrong position."""
    cells = np.lib.stride_tricks.sliding_window_view(crop, (3, 3))[y[:, None]-1, x-1]
    lo, hi = np.percentile(cells[1], [20, 98])
    if hi-lo < 60:
        return None
    dark = cells.max(axis=(2, 3)) < lo+0.35*(hi-lo)
    bright = cells.min(axis=(2, 3)) > lo+0.65*(hi-lo)
    if not np.all(dark | bright):
        return None
    tick = parity = 0
    for bit in bright[0]:
        parity ^= int(bit)
        tick = tick*2+parity
    return tick if np.flatnonzero(bright[1]).tolist() == [(tick//50) % 20] else None


def summary(pts, tick, codes):
    require(0 < tick and len(pts) == len(codes) and len(pts) >= 2, 'Inconsistent trace')
    require(all(a < b for a, b in zip(pts, pts[1:])), 'Non-increasing PTS')
    elapsed = [(p-pts[0])*tick for p in pts]
    windows = [bisect_left(elapsed, t+60)-i for i, t in enumerate(elapsed) if t+60 <= elapsed[-1]]

    def worst(rate):
        return max(abs(t-i/rate) for i, t in enumerate(elapsed))*1_000_000

    errors = [worst(r) for r in (Fraction(24), Fraction(24000, 1001))]
    missing = codes.count(None)
    steps = [((b-a+2**19) % 2**20)-2**19 for a, b in zip(codes, codes[1:])
             if a is not None and b is not None]
    repeated = sum(d == 0 for d in steps)
    reversed_codes = sum(d < 0 for d in steps)
    drift = None
    if not missing:
        value = drift = 0
        for delta, t in zip(steps, elapsed[1:]):
            value += delta*1000
            drift = max(drift, abs(value-t*1_000_000))
    ok = bool(windows and min(windows) == max(windows) == 1440 and errors[0] <= CLOCK_US
              and not (missing or repeated or reversed_codes) and drift <= TARGET_US)
    return dict(pictures=len(pts), complete_60s_windows=len(windows),
                pictures_per_window=[min(windows), max(windows)] if windows else None,
                max_error_us_24=round(float(errors[0]), 3),
                max_error_us_24000_1001=round(float(errors[1]), 3),
                unreadable=missing, adjacent_repeats=repeated, reversed_codes=reversed_codes,
                optical_error_us=None if drift is None else round(float(drift), 3),
                consistent_with_24p_chart=ok, independent_exposures_verified=False)


def inspect_movie(path, marks, trace=None):
    require(path.is_file(), 'Expected a local movie file')
    source = ['-v', 'error', '-protocol_whitelist', 'file', '-f', 'mov', '-i', str(path.resolve())]
    report = json.loads(sp.check_output(['ffprobe', *source, '-select_streams', 'v:0',
            '-show_entries', 'stream=width,height,time_base,field_order:frame=pts,interlaced_frame,width,height',
            '-of', 'json']))
    require(len(report.get('streams', ())) == 1 and report.get('frames'), 'Missing video or frames')
    stream = report['streams'][0]
    size = [stream['width'], stream['height']]
    require(all([f.get('width'), f.get('height')] == size for f in report['frames']),
            'Frame size changed')
    require(stream.get('field_order') == 'progressive' and
            all(f.get('interlaced_frame') == 0 and 'pts' in f for f in report['frames']),
            'Need progressive frames with PTS')
    pts = [f['pts'] for f in report['frames']]
    tick = Fraction(stream['time_base'])
    (x0, y0, w, h), x, y = samples(marks, *size)
    cmd = ['ffmpeg', '-nostdin', '-xerror', '-noautorotate', *source, '-map', '0:v:0', '-vf',
           f'crop={w}:{h}:{x0}:{y0}:exact=1,format=gray', '-fps_mode', 'passthrough',
           '-f', 'rawvideo', '-']
    codes = []
    with sp.Popen(cmd, stdout=sp.PIPE) as proc:
        while frame := proc.stdout.read(w*h):
            require(len(frame) == w*h, 'Truncated decoded crop')
            codes.append(decode(np.frombuffer(frame, 'u1').reshape(h, w), x, y))
        require(proc.wait() == 0, 'Movie decoding failed')
    result = summary(pts, tick, codes)
    if trace:
        with trace.open('x', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['sequence', 'pts', 'elapsed_us', 'chart_ms_mod_1048576'])
            for n, (p, code) in enumerate(zip(pts, codes)):
                writer.writerow([n, p, round((p-pts[0])*tick*1_000_000), code])
    return dict(size=size, time_base=str(tick), **result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('movie', type=Path)
    parser.add_argument('--marks', nargs=4, type=float, required=True, metavar=('L', 'R', 'T', 'B'))
    parser.add_argument('--trace', type=Path, help='write a new per-frame CSV')
    args = parser.parse_args()
    try:
        print(json.dumps(inspect_movie(args.movie, args.marks, args.trace), indent=2))
    except (OSError, ValueError, KeyError, ZeroDivisionError, sp.CalledProcessError) as exc:
        parser.error(str(exc))
