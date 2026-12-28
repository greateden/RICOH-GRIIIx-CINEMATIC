"""Entry point for the offline GR IIIx video study. Python 3.10+."""
import argparse
import csv
import json
from pathlib import Path
import sys

from grlab.feasibility import DEPTHS, raw_costs, uhd_geometry
from grlab.imaging import View
from grlab.reader import GR3X, GR4, check_sequence, inspect, read_file, sample_manifest

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / "local"
EVIDENCE = ROOT / "evidence"
III = LOCAL / "inputs" / "gr3x_v171.zip"
IV = LOCAL / "inputs" / "gr4_v121.zip"


def read_json(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


def status(ref, card):
    print("GR IIIx 1.71 | offline evidence | no camera capture")
    print("UHD 24/30: maps large enough by geometry only:", uhd_geometry(ref))
    routes = read_json("routes.json")
    for row in routes["movie"][:2]:
        w, h = row["sizes"][:2]
        print(f'{row["rate"][0]}/{row["rate"][1]} movie setting: '
              f'selector {row["selector"]}, map {row["map"]}, codec {w}x{h}')
    for key in ("29", "30"):
        row = routes["sync"][key]
        print(f'Selector {key}, map {row["map"]}: modelled sync periods {row["period_us"]} us')
    print("IV Kb636 map 18 on IIIx:", ref["liveview"]["pitch_check"]["IIIx_index_18"])
    print(f"RAW 24p | decimal MB/s | {card:g} x 80% = {card * 0.8:g} MB/s")
    print("Output       Maps     " + "".join(f"{str(b)+'b':>10}" for b in DEPTHS))
    grouped = {}
    for r in raw_costs(ref, card):
        grouped.setdefault((r["output"], r["maps"]), []).append(r["MBps"])
    for (name, maps), values in grouped.items():
        print(f"{name:13}{maps:9}" + "".join(f"{v:10.2f}" for v in values))
    print("12 bits/sample refers to storage. ADC depth and delivered cadence unknown.")


def check(ref):
    for path, model in [(III, GR3X), (IV, GR4)]:
        read_file(path, model)
        print("OK original member SHA-256:", model.name, model.version)
    for item in sample_manifest(read_json("dng-tests.json")["clips"]):
        w, h = item["size"]
        check_sequence(LOCAL / "samples", item)
        print("OK synthetic sequence:", w, h, item["frames"], "frames")
    with (EVIDENCE / "targets.csv").open(newline="", encoding="utf-8") as f:
        stored = list(csv.DictReader(f))
    current = [{k: str(v) for k, v in r.items()} for r in raw_costs(ref)]
    if current != stored:
        raise ValueError("Evidence differs from the current bandwidth model")
    print("OK 9 RAW budget cases")


def replay(ref):
    from grlab.lab import trial

    print("Replaying the IIIx and IV experiments in memory...", flush=True)
    result = json.loads(json.dumps(trial(III, IV)))
    if result != ref:
        keys = sorted(k for k in result.keys() | ref.keys() if result.get(k) != ref.get(k))
        raise ValueError("Baseline difference in " + ", ".join(keys))
    print("PASS: all replayed fields match evidence/baseline.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "check", "replay", "depths", "csv",
                                           "routes", "stream", "recording", "restart", "contents", "pipeline", "scan",
                                           "sensor", "drive-order", "recorder", "standby", "still-event",
                                           "lifecycle", "pool", "cancel", "events", "files",
                                           "ownership", "limits"],
                        nargs="?", default="status")
    parser.add_argument("--card", type=float, help="MB/s for status, csv, stream or limits, default 57")
    parser.add_argument("--trace", type=int, help="show each frame of one numbered stream case")
    parser.add_argument("--pixels", action="store_true", help="verify synthetic recorder pixels")
    args = parser.parse_args()
    if args.card is not None and args.action not in ("status", "csv", "stream", "limits"):
        parser.error("--card applies to status, csv, stream and limits")
    if args.trace is not None and args.action != "stream":
        parser.error("--trace applies to stream")
    if args.pixels and args.action != "recorder":
        parser.error("--pixels applies to recorder")
    card = 57.0 if args.card is None else args.card
    ref = read_json("baseline.json")
    if args.action == "status":
        status(ref, card)
    elif args.action == "check":
        check(ref)
    elif args.action == "replay":
        replay(ref)
    elif args.action == "limits":
        from grlab.limits import limits
        print(json.dumps(limits(ref, card), indent=2))
    elif args.action == "sensor":
        from grlab.sensor import sensor
        print(json.dumps(sensor(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "drive-order":
        from grlab.drive_order import drive_order
        print(json.dumps(drive_order(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "still-event":
        from grlab.still_event import still_event
        print(json.dumps(still_event(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "standby":
        from grlab.standby import standby
        print(json.dumps(standby(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "contents":
        from grlab.contents import contents
        print(json.dumps(contents(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "cancel":
        from grlab.cancel import cancel
        print(json.dumps(cancel(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "events":
        from grlab.events import events
        print(json.dumps(events(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "files":
        from grlab.files import files
        print(json.dumps(files(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "ownership":
        from grlab.ownership import ownership
        print(json.dumps(ownership(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action in ("lifecycle", "pool"):
        from grlab.lifecycle import lifecycle, pool_cases
        study = lifecycle if args.action == "lifecycle" else pool_cases
        print(json.dumps(study(View(inspect(III, GR3X)[0], "IIIx")), indent=2))
    elif args.action == "recorder":
        from grlab.recorder import recorder
        print(json.dumps(recorder(View(inspect(III, GR3X)[0], "IIIx"), ref,
                                  check_pixels=args.pixels), indent=2))
    elif args.action in ("routes", "recording", "restart", "pipeline", "scan"):
        from grlab.movie import routes
        from grlab.provision import pipeline
        from grlab.recording import recording
        from grlab.restart import restart
        from grlab.scan import scan
        u = View(inspect(III, GR3X)[0], "IIIx")
        v = View(inspect(IV, GR4)[0], "IV")
        probe = {"routes": routes, "recording": recording, "pipeline": pipeline,
                 "restart": restart, "scan": scan}[args.action]
        print(json.dumps(probe(u, v), indent=2))
    elif args.action == "depths":
        from grlab.feasibility import low_bit_probe
        for w, h, bits in low_bit_probe():
            print(f"PASS synthetic {w}x{h} {bits}-bit round trip")
        print("PASS 3 zero-padding controls. No sensor precision inference.")
    elif args.action in ("csv", "stream"):
        if args.action == "stream":
            from grlab.stream import results
            u = View(inspect(III, GR3X)[0], "IIIx")
            rows = list(results(u, ref, card, args.trace))
        else:
            rows = list(raw_costs(ref, card))
        writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    try:
        main()
    except ModuleNotFoundError as exc:
        if exc.name != "numpy":
            raise
        sys.exit("NumPy required for this action. See docs/experiments.md.")
    except (OSError, ValueError) as exc:
        sys.exit(f"ERROR: {exc}")
