"""Audit supplied 24 Hz trace measurements against a fixed-view 3:2 DNG."""
import argparse
from bisect import bisect_left, bisect_right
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


def exposure_windows(stamps, finishes=None):
    """Count consecutive exposures in [start, start + 60 s) within observed time.

    Callers check the counters. Between consecutive exposures the count can
    only rise as the right edge advances. Include both the start at a given
    exposure and the right-hand limit just after it, accounting for ties.
    """
    require(stamps and all(a < b for a, b in zip(stamps, stamps[1:])), 'Exposure order')
    if finishes is not None:
        require(len(finishes) == len(stamps) and all(a <= b for a, b in zip(stamps, finishes))
                and all(a <= b for a, b in zip(finishes, finishes[1:])), 'Write order')
    duration = 60_000_000
    last = stamps[-1]-duration
    counts, after, pending = [], [], []
    for i, start in enumerate(stamps):
        if start > last:
            break
        end = start+duration
        stop = bisect_left(stamps, end)
        counts.append(stop-i)
        if start < last:
            after.append(bisect_right(stamps, end)-i-1)
        if finishes is not None:
            pending.append(stop-bisect_right(finishes, end, i, stop))
    if not counts:
        return dict(exposure_starts=0, exact_1440=None)
    final = len(stamps)-1-bisect_left(stamps, last)
    low, high = min([*counts, *after]), max(max(counts), final)
    result = dict(exposure_starts=len(counts), at_exposure=[min(counts), max(counts)],
                  all_starts=[low, high], exact_1440=low == high == MINUTE)
    if pending:
        result.update(starts_with_pending=sum(n > 0 for n in pending), max_pending=max(pending))
    return result


def dng_size(data):
    """Read the CFA DefaultCropSize in a classic TIFF DNG, including SubIFDs."""
    require(len(data) >= 8 and data[:4] in (b'II*\0', b'MM\0*'), 'Expected classic TIFF')
    endian = '<' if data[:2] == b'II' else '>'

    def number(pos, code='I'):
        return unpack_from(endian+code, data, pos)[0]

    def values(pos, kind, count):
        require(0 < count <= 64 and kind in (3, 4, 5, 13), 'Unsupported DNG field')
        width = {3: 2, 4: 4, 5: 8, 13: 4}[kind]
        start = pos if width*count <= 4 else number(pos)
        require(8 <= start and start+width*count <= len(data), 'DNG field outside file')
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
        require(8 <= base <= len(data)-2, 'DNG directory outside file')
        count = number(base, 'H')
        require(len(seen) <= 64 and count <= 4096 and base+6+12*count <= len(data),
                'Unusual or incomplete DNG directory')
        fields = {}
        for p in range(base+2, base+2+count*12, 12):
            tag, kind, n = unpack_from(endian+'HHI', data, p)
            require(tag not in fields, 'Duplicate DNG field')
            if tag == 50706:
                require(kind == 1 and n == 4 and data[p+8] == 1, 'Unexpected DNG version')
                version = True
                fields[tag] = True
            if tag in (256, 257, 262, 330, 50720):
                fields[tag] = tuple(values(p+8, kind, n))
        queue.append(number(base+2+12*count))
        queue.extend(fields.get(330, ()))
        if fields.get(262) == (32803,) and 50720 in fields:
            require(len(fields[50720]) == 2 and all(len(fields.get(tag, ())) == 1
                    and 0 < size <= fields[tag][0] for tag, size in zip((256, 257), fields[50720])),
                    'DNG crop outside image')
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


def audit(rows, reference, marks, *, strict_24=False):
    """Check complete consecutive movie events. Reject missing or contradictory rows."""
    require(rows and rows[0]['phase'] == 'live', 'Include the last Live View event')
    live, *movie = rows
    require(len(movie) >= MINUTE, 'Need at least 1440 movie events')
    def integer(value):
        require(type(value) is int or (isinstance(value, str) and value.isascii()
                and value.isdecimal()), 'Expected an integer trace field')
        n = int(value)
        require(0 <= n < 2**64, 'Trace field outside unsigned range')
        return n

    original = [integer(live[k]) for k in ('selector', 'map')]
    applied = [integer(movie[0][k]) for k in ('selector', 'map')]
    dispatch = json.loads(DISPATCH.read_text(encoding='utf-8'))['liveview']['dispatch']
    for selector, index in (original, applied):
        require(selector in dispatch.get(str(index), ()), 'Selector and map disagree')
    size = [integer(movie[0][k]) for k in ('width', 'height')]
    start = int(movie[0]['capture_us'])
    initial_stamp = int(movie[0]['source_us'])
    initial_target = int(movie[0]['target_ms'])
    require(integer(live['capture_us']) < start, 'Transition order')
    previous, released, edges = None, {}, []
    jitter = source_error = optical = release_lag = 0
    min_slack = None
    finishes, gaps = [], []
    peak = max_copy = max_finish = 0
    min_margin = None
    for i, row in enumerate(movie):
        def value(name):
            return integer(row[name])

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
            if strict_24:
                require(source == previous[3]+1, f'Missing source exposure at {i}')
        previous = capture, stamp, target, source
        jitter = max(jitter, abs((capture-start)*FPS-i*1_000_000))
        source_error = max(source_error, abs((stamp-initial_stamp)*FPS-i*1_000_000))
        delta = (target-initial_target)*1000 - (stamp-initial_stamp)
        optical = max(optical, abs(delta))
        require(jitter <= CLOCK_US*FPS and optical <= TARGET_US, f'Clock drift at {i}')
        if strict_24:
            require(source >= 0 and source_error <= CLOCK_US*FPS, f'Source off 24 Hz grid at {i}')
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
        if strict_24:
            # Reserve at capture. Count the record being written and free
            # completed records before a coincident arrival.
            peak = max(peak, i+1-bisect_right(finishes, capture))
            max_copy = max(max_copy, copy-capture)
            max_finish = max(max_finish, finish-capture)
            min_margin = release-copy if min_margin is None else min(min_margin, release-copy)
        finishes.append(finish)
        release_lag = max(release_lag, release-capture)
        edges.append(projected_edges(reference, marks, size, [float(row[k]) for k in EDGES]))
    bounds = [[round(min(v), 6), round(max(v), 6)] for v in zip(*edges)]
    matches = all(abs(v-want) <= 0.01 for frame in edges
                  for v, want in zip(frame, (0, 1, 0, 1)))
    # For a FIFO the last write in each rolling window is the latest to finish.
    late = sum(f > int(movie[i]['capture_us'])+60_000_000
               for i, f in enumerate(finishes[MINUTE-1:]))
    extra = dict(strict_24=True, peak_output_records=peak, max_copy_us=max_copy,
                 max_finish_lag_us=max_finish, min_copy_to_release_us=min_margin,
                 source_minutes=exposure_windows([int(r['source_us']) for r in movie], finishes),
                 max_source_error_us=round(source_error/FPS, 3)) if strict_24 else {}
    return dict(live=original, movie=applied, same_map=original[1] == applied[1], size=size,
                distinct_events=len(movie), windows=len(movie)-MINUTE+1, windows_with_pending=late,
                source_gap_us=[min(gaps), max(gaps)], source_on_24_grid=source_error <= CLOCK_US*FPS,
                max_clock_error_us=round(jitter/FPS, 3), max_target_error_us=optical,
                max_release_lag_us=release_lag, min_slot_slack_us=min_slack,
                projected_edges=bounds, edges_within_one_percent=matches, **extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('trace', type=Path)
    parser.add_argument('--marks', nargs=4, type=float, required=True, metavar=EDGES)
    parser.add_argument('--strict-24', action='store_true',
                        help='require consecutive exposure counters and a 24 Hz source clock')
    args = parser.parse_args()
    try:
        data = args.reference.read_bytes()
        size = dng_size(data)
        with args.trace.open(newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f, strict=True)
            require(reader.fieldnames and len(reader.fieldnames) == len(set(reader.fieldnames)),
                    'Missing or duplicate CSV columns')
            rows = list(reader)
            require(all(None not in row for row in rows), 'Extra CSV fields')
        result = audit(rows, size, args.marks, strict_24=args.strict_24)
        print(json.dumps(dict(evidence='supplied measurements', reference_sha256=sha(data),
                              reference_size=size, **result), indent=2))
    except (OSError, StructError, csv.Error, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
