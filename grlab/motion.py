"""Synthetic optical and slot checks. No device clocks or camera pixels."""
from collections import deque
import json
from pathlib import Path

import numpy as np

from .bayer import dng
from .capture import audit, dng_size
from .imaging import View
from .limits import copied_slot, cost
from .liveview import map_trial
from .reader import GR3X, inspect, require, sha
from .stream import Trial, selector, simulate
from .virtual import decode_msb, packed_window, synthetic_buffer


def scene(w, h, dx, dy):
    """An aligned plane in nominal sensor coordinates, spanning 6000 by 4000."""
    x = (np.arange(w)+0.5-w/2)*dx
    y = (np.arange(h)[:, None]+0.5-h/2)*dy
    vertical = (np.abs(np.abs(x)-900) < 26) & (np.abs(y) < 160)
    horizontal = (np.abs(np.abs(y)-800) < 26) & (np.abs(x) < 160)
    return np.where(vertical | horizontal, 3800, 256).astype('u2')


def marks(image):
    h, w = image.shape
    result = []
    for line in (image[h//2], image[:, w//2]):
        for half in np.array_split(np.flatnonzero(line > 3000), 2):
            require(len(half) > 0, 'Missing mark')
            result.append(float(half.mean()+0.5))
    return result


def stamp(buffer, rec, tick):
    """Paint a 20-bit Gray clock and a moving bar on the producer side."""
    w, h = rec['bayer_fields']
    x, y = rec['origin_fields']
    aw, ah = rec['active_fields']
    grey = tick ^ (tick >> 1)
    rows = np.frombuffer(buffer, dtype='V3').reshape(h, w//2)
    start = (x+aw//2-100)//2
    band = rows[y+ah//2+10:y+ah//2+12, start:start+100].reshape(2, 20, 5)
    low, high = b'\x11'*3, b'\xdd'*3
    for i in range(20):
        band[0, i] = high if grey & (1 << (19-i)) else low
    band[1] = low
    band[1, (tick//50) % 20] = high


def read_clock(payload, w, h, *, decode=decode_msb):
    # An even crop can move the centre by one sample. Find the clock in
    # the copied pixels without assuming an exactly centred crop.
    pitch = 3*w//2
    start = (h//2+9)*pitch
    rows = decode(payload[start:start+5*pitch], w, 5)
    half = 60 if (w, h) == (1200, 800) else 100
    # Even-origin crops of width 2 modulo 4 put the centre one pixel to the right.
    centre = w//2 + (w//2 % 2)
    strip = rows[:, centre-half:centre+half]
    active = np.flatnonzero(np.all((strip == 0x111) | (strip == 0xddd), axis=1))
    require(len(active) == 2 and active[1] == active[0]+1, 'Missing clock rows')
    cells = strip[active].reshape(2, 20, -1)
    require(np.all(cells == cells[:, :, :1]), 'Torn timing cells')
    bits, bar = cells[:, :, 0] > 2048
    tick = parity = 0
    for bit in bits:
        parity ^= int(bit)
        tick = 2*tick+parity
    require(np.flatnonzero(bar).tolist() == [(tick//50) % 20], 'Moving bar disagrees')
    return tick


def replay(rec, size, speed, reference, choose=copied_slot):
    """Independently copy from producer slots and decode after writer completion."""
    w, h = size
    index = rec['index']
    live = [36, 16] if index == 16 else [6, 4]
    selected = 1 if index == 3 else live[0]
    scene_raw = scene(*rec['active_fields'], *rec['pitch_multipliers'])
    template = synthetic_buffer(rec, scene_raw)
    slots = [bytearray(template) for _ in range(4)]
    # Allow a final unpaired row only in the explicit odd-height control.
    views = [packed_window(slot, rec, w, h+h%2)[:h] for slot in slots]
    measured = marks(decode_msb(views[0].tobytes(), w, h))
    trial = Trial(60, cost(w, h), speed)
    counts, trace = simulate(choose, trial)
    require(counts['unique_written'] == 1440 and not counts['pending_bytes'], 'Writer failed')
    rows = [dict(phase='live', selector=live[0], map=live[1], capture_us=0)]
    queue = deque()

    def consume():
        row, pixels = queue.popleft()
        row['target_ms'] = read_clock(pixels, w, h)
        require(row['target_ms'] == row['source_us']//1000, 'Wrong source time in copied pixels')
        rows.append(row)

    for event in trace:
        now = event['capture_us']+100_000
        while queue and queue[0][0]['finish_us'] <= now:
            consume()
        slot = event['slot']
        stamp(slots[slot], rec, (event['source_us']+100_000)//1000)
        # Independent synthetic clocks. Shift writer arrivals and pauses by
        # 1 ms for the copy. Assume slot ownership from -1 to +2 ms.
        row = dict(phase='movie', selector=selected, map=index, width=w, height=h,
                   sequence=event['sequence'], source=event['source'], slot=slot,
                   source_us=event['source_us']+100_000, capture_us=now, acquire_us=now-1000,
                   copy_done_us=now+1000, release_us=now+2000,
                   finish_us=event['finish_us']+101_000, status='ok',
                   left=measured[0], right=measured[1], top=measured[2], bottom=measured[3])
        queue.append((row, views[slot].tobytes()))
    while queue:
        consume()
    return audit(rows, *reference)


def motion(u):
    maps = map_trial(u)['rows']
    choose = selector(u)
    data = dng(scene(1200, 800, 5, 5))
    size = dng_size(data)
    ref = size, marks(decode_msb(data[-cost(*size):], *size))
    results = []
    for index, shape, speed in [(4, (1200, 800), 45.6), (16, (1200, 800), 45.6),
                                (3, (1080, 1080), 45.6), (3, (1440, 810), 45.6),
                                (3, (1456, 819), 45.6), (3, (1632, 918), 57)]:
        row = replay(maps[index], shape, speed, ref, choose)
        require(row['edges_within_one_percent'] == (index != 3), 'Synthetic coverage')
        results.append(dict(writer_MBps=speed, **row))
    return dict(camera_tested=False, scene='synthetic, centred at nominal pitch',
                reference_sha256=sha(data), reference_size=list(size), reference_marks=ref[1],
                injected_copy_us=1000, injected_release_us=2000, results=results)


if __name__ == '__main__':
    path = Path(__file__).resolve().parents[1]/'local/inputs/gr3x_v171.zip'
    print(json.dumps(motion(View(inspect(path, GR3X)[0], 'IIIx')), indent=2))
