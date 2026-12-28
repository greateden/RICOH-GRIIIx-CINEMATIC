"""Replay IIIx slot selection on synthetic Bayer frames, with optional DNG output."""
import argparse
import hashlib
import json
from collections import deque
from pathlib import Path

import numpy as np

from .bayer import chart, crop, crop_origin, dng, packed, regrid
from .feasibility import TARGETS
from .imaging import View
from .liveview import map_trial, scan
from .reader import GR3X, inspect, require
from .stream import cases, selector, simulate

EVIDENCE = Path(__file__).resolve().parents[1] / 'evidence'


def decode_msb(buf, w, h):
    pairs = np.frombuffer(buf, dtype='u1').reshape(h, w//2, 3).astype('u2')
    a, b, c = pairs.transpose(2, 0, 1)
    out = np.empty((h, w), dtype='u2')
    out[:, ::2] = (a << 4) | (b >> 4)
    out[:, 1::2] = ((b & 15) << 8) | c
    return out


def packed_window(buf, rec, width, height):
    """A view of complete three-byte pairs under the synthetic MSB convention."""
    sw, sh = rec['bayer_fields']
    aw, ah = rec['active_fields']
    x, y = rec['origin_fields']
    require(rec['format_id'] == 5 and rec['pitch'] == sw*3//2 and
            len(buf) == rec['pitch']*sh, 'Unexpected 12-bit buffer')
    require(x%2 == y%2 == 0 and x+aw <= sw and y+ah <= sh, 'Active area')
    pairs = np.frombuffer(buf, dtype='V3').reshape(sh, sw//2)
    active = pairs[y:y+ah, x//2:(x+aw)//2]
    if (width, height) == (1200, 800):
        require((aw, ah) == (2000, 800), 'Unexpected selection geometry')
        return active.reshape(800, 200, 5)[:, :, ::2]
    left, top = crop_origin(aw, ah, width, height)
    return active[top:top+height, left//2:(left+width)//2]


def synthetic_buffer(rec, src):
    """Fill the margins with a value outside the test chart's range."""
    sw, sh = rec['bayer_fields']
    x, y = rec['origin_fields']
    ah, aw = src.shape
    image = np.full((sh, sw), 4095, dtype='u2')
    image[y:y+ah, x:x+aw] = src
    return packed(image, 12)


def verify_pixels(rec, w, h, trace, ownership):
    """Check each completed write against an independently selected and packed frame."""
    src = chart(*rec['active_fields'])
    template = synthetic_buffer(rec, src)
    views = [packed_window(bytearray(template), rec, w, h) for _ in range(4)]
    expected = bytearray(packed(regrid(src) if w == 1200 else crop(src, w, h), 12))
    queue = deque()
    seen, latest = set(), {}

    def consume():
        row, view, tag = queue.popleft()
        actual = tag if ownership == 'copy' else latest[row['slot']]
        expected[:3] = expected[-3:] = actual
        require(view.tobytes() == expected, f"Pixel mismatch at {row['sequence']}")
        if actual != tag:
            status = 'overwritten'
        else:
            status = 'repeat' if row['source'] in seen else 'unique'
            seen.add(row['source'])
        require(status == row['status'], 'Frame identity mismatch')

    for row in trace:
        while queue and queue[0][0]['finish_us'] <= row['capture_us']:
            consume()
        if row['slot'] is None:
            continue
        view = views[row['slot']]
        # A slot can be overwritten even when the exposure repeats.
        seq, source = row['sequence'], row['source']
        require(0 <= seq < 4096 and 0 <= source < 4096, '12-bit counter exhausted')
        tag = ((seq << 12) | source).to_bytes(3, 'big')
        latest[row['slot']] = tag
        view.flat[0] = view.flat[-1] = tag
        if row['finish_us'] is not None:
            queue.append((row, view.copy() if ownership == 'copy' else view, tag))
    while queue:
        consume()
    return len(seen)


def stream_check(path):
    u = View(inspect(path, GR3X)[0], 'IIIx')
    maps = map_trial(u)['rows']
    choose = selector(u)
    ref = json.loads((EVIDENCE / 'baseline.json').read_text())
    for target, bits, trial in cases(ref, 57):
        if bits != 12 or trial.card_MBps != 57 or not trial.pause_ms:
            continue
        counts, trace = simulate(choose, trial)
        for m in target.maps:
            distinct = verify_pixels(maps[m], target.width, target.height, trace, trial.ownership)
            require(distinct == counts['unique_written'], 'Distinct source count')
            yield dict(map=m, output=target.output, **vars(trial), **counts)


def run(path, folder=None):
    u = View(inspect(path, GR3X)[0], 'IIIx')
    maps = map_trial(u)['rows']
    reference = json.loads((EVIDENCE / 'dng-tests.json').read_text())
    experiments = []
    if folder:
        Path(folder).mkdir()
    for target in TARGETS:
        m, w, h = target.maps[0], target.width, target.height
        rec = maps[m]
        out = hashlib.sha256()
        cursor, slots = 3, []
        if folder:
            sub = Path(folder) / f'SYNTHETIC_{target.output}_24p'
            sub.mkdir()
        for i in range(24):
            # In a synchronous clip the preceding frame has already been released.
            cursor = scan(u, cursor, 0b1111)
            require(cursor == i % 4, 'Ring order')
            slots.append(cursor)
            buf = synthetic_buffer(rec, chart(*rec['active_fields'], i))
            window = packed_window(buf, rec, w, h)
            dest = decode_msb(window.tobytes(), w, h)
            require(not np.any(dest == 4095), 'Synthetic margin leaked')
            file = dng(dest)
            if folder:
                (sub / f'CFA_{i:04d}.dng').write_bytes(file)
            out.update(file)
        match = next(d for d in reference['clips'] if d['size'] == [w, h])
        require(out.hexdigest() == match['sha256'], 'Mismatch with independently generated clip')
        experiments.append(dict(map=m, source_fields=rec['bayer_fields'], synthetic_origin=rec['origin_fields'],
                                destination=[w, h], slots=slots, frames=24,
                                reference_match=True, sha256=out.hexdigest()))
    return dict(sensor='synthetic',firmware_code='map initialisation, pitch, slot selection',
                host_code='buffer fabrication, TIFF 12-bit packing, crop, DNG sequence',
                real_time=False,tests=experiments)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('iii')
    group=p.add_mutually_exclusive_group()
    group.add_argument('--folder',help='NEW optional output directory for synthetic DNG clips')
    group.add_argument('--stream',action='store_true',help='Verify synthetic 12-bit FIFO traces in memory')
    opts=p.parse_args()
    if opts.stream:
        for result in stream_check(opts.iii):
            print(json.dumps(result), flush=True)
    else:
        print(json.dumps(run(opts.iii,opts.folder),indent=2))
