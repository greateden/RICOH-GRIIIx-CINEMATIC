"""Audit supplied 24 Hz trace measurements against a fixed-view 3:2 DNG."""
import argparse
import csv
import json
from pathlib import Path
from struct import unpack_from, error as StructError

from .feasibility import FPS
from .reader import require, sha

EDGES = ('left', 'right', 'top', 'bottom')
MINUTE = FPS * 60
CLOCK_US = 2000
TARGET_US = 20000
DISPATCH = Path(__file__).resolve().parents[1]/'evidence/baseline.json'


def dng_size(data):
    """Read the CFA DefaultCropSize in a classic TIFF DNG, including SubIFDs."""
    require(data[:4] in (b'II*\0', b'MM\0*'), 'Expected classic TIFF')
    endian = '<' if data[:2] == b'II' else '>'

    def number(pos, code='I'):
        return unpack_from(endian+code, data, pos)[0]

    def values(pos, kind, count):
        require(0 < count <= 64 and kind in (3, 4, 5, 13), 'Unsupported DNG field')
        width = {3: 2, 4: 4, 5: 8, 13: 4}[kind]
        start = pos if width*count <= 4 else number(pos)
        for p in range(start, start+width*count, width):
            n = number(p, 'H' if kind == 3 else 'I')
            d = number(p+4) if kind == 5 else 1
            require(d and n % d == 0, 'Expected whole pixels')
            yield n//d

    queue, seen = [number(4)], set()
    sizes, version = set(), False
    while queue:
        base = queue.pop()
        if not base or base in seen:
            continue
        seen.add(base)
        count = number(base, 'H')
        require(len(seen) <= 64 and count <= 4096, 'Unusual DNG directory')
        fields = {}
        for p in range(base+2, base+2+count*12, 12):
            tag, kind, n = unpack_from(endian+'HHI', data, p)
            if tag == 50706:
                version = True
            if tag in (262, 330, 50720):
                fields[tag] = tuple(values(p+8, kind, n))
        queue.append(number(base+2+12*count))
        queue.extend(fields.get(330, ()))
        if fields.get(262) == (32803,) and 50720 in fields:
            sizes.add(fields[50720])
    require(version and len(sizes) == 1, 'Expected one CFA DNG crop size')
    w, h = sizes.pop()
    require(w > 0 and w*2 == h*3, 'Reference must be landscape 3:2')
    return w, h


def projected_edges(reference, marks, size, observed):
    """Project output edges onto the DNG assuming aligned axes and a flat chart."""
    result = []
    for axis, (length, pixels) in enumerate(zip(reference, size)):
        a, b = marks[2*axis:2*axis+2]
        x, y = observed[2*axis:2*axis+2]
        require(0 < a < b < length and 0 < x < y < pixels, 'Invalid target marks')
        scale = (b-a)/(y-x)
        result.extend(((a-x*scale)/length, (a+(pixels-x)*scale)/length))
    return result


def audit(rows, reference, marks):
    """Check complete consecutive movie events. Reject missing or contradictory rows."""
    require(rows and rows[0]['phase'] == 'live', 'Include the last Live View event')
    live, *movie = rows
    require(len(movie) >= MINUTE, 'Need at least 1440 movie events')
    original = [int(live[k]) for k in ('selector', 'map')]
    applied = [int(movie[0][k]) for k in ('selector', 'map')]
    dispatch = json.loads(DISPATCH.read_text(encoding='utf-8'))['liveview']['dispatch']
    for selector, index in (original, applied):
        require(selector in dispatch.get(str(index), ()), 'Selector and map disagree')
    size = [int(movie[0][k]) for k in ('width', 'height')]
    start = int(movie[0]['capture_us'])
    initial_stamp = int(movie[0]['source_us'])
    initial_target = int(movie[0]['target_ms'])
    require(int(live['capture_us']) < start, 'Transition order')
    previous, released, edges = None, {}, []
    jitter = source_error = optical = release_lag = 0
    min_slack = None
    finishes, gaps = [], []
    for i, row in enumerate(movie):
        def value(name):
            return int(row[name])

        require(row['phase'] == 'movie' and value('sequence') == i, f'Missing event at {i}')
        require([value('selector'), value('map')] == applied and
                [value('width'), value('height')] == size, f'Mode or size change at {i}')
        capture, stamp = value('capture_us'), value('source_us')
        target, source, slot = value('target_ms'), value('source'), value('slot')
        require(0 <= capture-stamp <= 1_000_000/FPS, f'Stale exposure at {i}')
        if previous:
            require(all(a > b for a, b in zip((capture, stamp, target, source), previous)),
                    f'Repeated or reversed exposure at {i}')
            gaps.append(stamp-previous[1])
        previous = capture, stamp, target, source
        jitter = max(jitter, abs((capture-start)*FPS-i*1_000_000))
        source_error = max(source_error, abs((stamp-initial_stamp)*FPS-i*1_000_000))
        delta = (target-initial_target)*1000 - (stamp-initial_stamp)
        optical = max(optical, abs(delta))
        require(jitter <= CLOCK_US*FPS and optical <= TARGET_US, f'Clock drift at {i}')
        acquire, copy = value('acquire_us'), value('copy_done_us')
        release, finish = value('release_us'), value('finish_us')
        require(slot in range(4) and acquire <= capture <= copy <= release,
                f'Invalid slot lifetime at {i}')
        require(row['status'] == 'ok' and finish >= copy and (not finishes or finish >= finishes[-1]),
                f'Incomplete or out-of-order write at {i}')
        if slot in released:
            slack = acquire-released[slot]
            require(slack >= 0, f'Slot reused before release at {i}')
            min_slack = slack if min_slack is None else min(slack, min_slack)
        released[slot] = release
        finishes.append(finish)
        release_lag = max(release_lag, release-capture)
        edges.append(projected_edges(reference, marks, size, [float(row[k]) for k in EDGES]))
    bounds = [[round(min(v), 6), round(max(v), 6)] for v in zip(*edges)]
    matches = all(abs(v-want) <= 0.01 for frame in edges
                  for v, want in zip(frame, (0, 1, 0, 1)))
    # For a FIFO the last write in each rolling window is the latest to finish.
    late = sum(f > int(movie[i]['capture_us'])+60_000_000
               for i, f in enumerate(finishes[MINUTE-1:]))
    return dict(live=original, movie=applied, same_map=original[1] == applied[1], size=size,
                distinct_events=len(movie), windows=len(movie)-MINUTE+1, windows_with_pending=late,
                source_gap_us=[min(gaps), max(gaps)], source_on_24_grid=source_error <= CLOCK_US*FPS,
                max_clock_error_us=round(jitter/FPS, 3), max_target_error_us=optical,
                max_release_lag_us=release_lag, min_slot_slack_us=min_slack,
                projected_edges=bounds, edges_within_one_percent=matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('trace', type=Path)
    parser.add_argument('--marks', nargs=4, type=float, required=True, metavar=EDGES)
    args = parser.parse_args()
    try:
        data = args.reference.read_bytes()
        size = dng_size(data)
        with args.trace.open(newline='', encoding='utf-8-sig') as f:
            rows = list(csv.DictReader(f))
        result = audit(rows, size, args.marks)
        print(json.dumps(dict(evidence='supplied measurements', reference_sha256=sha(data),
                              reference_size=size, **result), indent=2))
    except (OSError, StructError, csv.Error, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
