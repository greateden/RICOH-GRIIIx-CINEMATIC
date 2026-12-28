"""24 Hz Bayer crop budgets for an existing readout. No camera or firmware access."""
import argparse
from dataclasses import replace
import json
from math import isfinite

from .capture import DISPATCH
from .continuity import Trial, US, pixels, schedule
from .feasibility import FPS
from .reader import require
from .spool import record_size


def largest(p, ratio, source, *, bytes_per_bank=None):
    """Restrict crops to whole CFA cells. The readout itself stays unchanged."""
    x, y = ratio
    limit = min(source[0]//x, source[1]//y)
    for n in range(limit-limit % 2, 0, -2):
        size = (n*x, n*y)
        if bytes_per_bank is not None and record_size(*size, bits=p.storage_bits) > bytes_per_bank:
            continue
        test = replace(p, size=size)
        need = test.sufficient_banks()
        if need is not None and need <= test.banks:
            return test
    raise ValueError('No complete crop fits the model')


def details(p):
    stats, _ = schedule(p)
    length = record_size(*p.size, bits=p.storage_bits)
    count = p.cycle*FPS//US
    used = count*p.service
    return dict(size=list(p.size), record_bytes=length, required_MBps=length*FPS/US,
                eight_records_bytes=length*p.banks, cycle_slack_us=p.cycle-p.pause-used,
                min_active_MBps=round(length/((p.cycle-p.pause)//count), 6),
                distinct=stats['distinct_after_drain'], worst_lost=stats['worst_rolling_minute'],
                peak=stats['peak'], pending=stats['pending_at_60_120'])


def boundary(p, ratio, source):
    chosen = largest(p, ratio, source)
    following = tuple(v+2*k for v, k in zip(chosen.size, ratio))
    fits = all(v <= cap for v, cap in zip(following, source))
    rejected = details(replace(p, size=following)) if fits else dict(size=list(following))
    if fits:
        # An unsustainable writer can survive a short run with a finite queue.
        require(rejected['cycle_slack_us'] < 0, 'Next crop needs a separate queue analysis')
    return dict(bits=p.storage_bits, active_MBps=p.speed, aspect='%d:%d' % ratio,
                maximum=details(chosen), next_crop=rejected, next_reason='writer' if fits else 'height')


def capacity(card=57.0, *, with_pixels=False):
    require(isfinite(card) and card > 0, 'Supply a positive card speed')
    rows = json.loads(DISPATCH.read_text())['liveview']['rows']
    rec = next(r for r in rows if r['index'] == 3)
    source = rec['active_fields']
    fixed = record_size(1080, 1080)
    # The 14-bit row cap is an optimistic timing control from the still setup.
    proof = json.loads(DISPATCH.with_name('scan.json').read_text())
    still_rows = min(proof['still_14']['maximum_rows_24'])
    rates = (round(card*0.8, 9), card)
    cases = []
    for bits in (12, 14, 16):
        for speed in rates:
            p = Trial(speed=speed, storage_bits=bits)
            for ratio in ((1, 1), (16, 9)):
                case = boundary(p, ratio, source)
                if bits == 12:
                    case['fixed_bank_budget'] = list(largest(p, ratio, source, bytes_per_bank=fixed).size)
                    if with_pixels:
                        test = replace(p, size=tuple(case['maximum']['size']))
                        case['synthetic_pixels'] = pixels(test, schedule(test)[1], rec, format5=True)
                else:
                    case['hypothetical_still_14'] = [
                        list(largest(p, ratio, (source[0], still_rows-overhead)).size)
                        for overhead in (0, 79)]
                cases.append(case)
    p = Trial()
    return dict(camera_tested=False, fps=FPS, map3_active=source, seconds=120, card_MBps=card,
                writer=dict(banks=p.banks, copy_us=p.copy, lease_us=p.lease, jitter_us=p.jitter,
                            pause_us=p.pause, cycle_us=p.cycle, phase_us=p.offset),
                fixed_bank_bytes=fixed, still_14_rows=still_rows, assumed_extra_rows=[0, 79],
                storage_models=cases)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--card', type=float, default=57.0, help='active reference speed in MB/s')
    parser.add_argument('--pixels', action='store_true', help='verify the 12-bit results using NumPy')
    args = parser.parse_args()
    print(json.dumps(capacity(args.card, with_pixels=args.pixels), indent=2))
