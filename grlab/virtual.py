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


def packed_window(buf, rec, width, height, *, parity=None):
    """View whole byte triples. Optional even/odd banks are a layout hypothesis."""
    sw, sh = rec['bayer_fields']
    aw, ah = rec['active_fields']
    x, y = rec['origin_fields']
    view = memoryview(buf)
    require(all(type(n) is int for n in (sw, sh, x, y, aw, ah, width, height, rec['pitch']))
            and min(sw, sh, aw, ah, width, height) > 0 and sw % 2 == aw % 2 == 0
            and rec['format_id'] == 5 and rec['pitch'] == sw*3//2
            and view.ndim == view.itemsize == 1 and view.c_contiguous
            and view.nbytes == rec['pitch']*sh, 'Unexpected 12-bit buffer')
    require(min(x, y) >= 0 and x%2 == y%2 == 0 and x+aw <= sw and y+ah <= sh, 'Active area')
    pairs = np.frombuffer(buf, dtype='V3').reshape(sh, sw//2)
    small = (width, height) == (1200, 800)
    left, top = (0, 0) if small else crop_origin(aw, ah, width, height)
    first = y+top
    if parity is not None:
        require(parity in (0, 1) and not height % 2, 'Invalid row bank')
        first = first//2 + parity*((sh+1)//2)
        height //= 2
    active = pairs[first:first+height, x//2:(x+aw)//2]
    if small:
        require((aw, ah) == (2000, 800), 'Unexpected selection geometry')
        return active.reshape(height, 200, 5)[:, :, ::2]
    return active[:, left//2:(left+width)//2]


def synthetic_buffer(rec, src, *, format5=False):
    """Fill the margins with a value outside the test chart's range."""
    sw, sh = rec['bayer_fields']
    x, y = rec['origin_fields']
    ah, aw = src.shape
    image = np.full((sh, sw), 4095, dtype='u2')
    image[y:y+ah, x:x+aw] = src
    return pack5(image) if format5 else packed(image, 12)


def pack5(image):
    """Pack the little-endian pairs tested by the IIIx histogram consumer."""
    h, w = image.shape
    require(image.dtype == np.uint16 and not w % 2 and image.max() < 4096, 'Invalid format 5')
    words = image[:, ::2].astype('<u4') | (image[:, 1::2].astype('<u4') << 12)
    return words.astype('<u4', copy=False).view('u1').reshape(h, w//2, 4)[:, :, :3].tobytes()


def decode5(buf, w, h):
    """Extract 12-bit samples before repacking them for a TIFF or DNG strip."""
    require(w > 0 and h > 0 and not w % 2 and len(buf) == 3*w*h//2, 'Incorrect format 5 size')
    a, b, c = np.frombuffer(buf, 'u1').reshape(h, w//2, 3).astype('u2').transpose(2, 0, 1)
    image = np.empty((h, w), 'u2')
    image[:, ::2] = a | ((b & 15) << 8)
    image[:, 1::2] = (b >> 4) | (c << 4)
    return image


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
                with (sub / f'CFA_{i:04d}.dng').open('xb') as f:
                    f.write(file)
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
