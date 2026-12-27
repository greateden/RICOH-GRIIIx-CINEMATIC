"""Entry point for the offline GR IIIx video study. Python 3.10+."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

from grlab.feasibility import DEPTHS, raw_costs, uhd_geometry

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
    print("IV Kb636 map 18 on IIIx:", ref["liveview"]["pitch_check"]["IIIx_index_18"])
    print(f"RAW 24p | decimal MB/s | {card:g} x 80% = {card * 0.8:g} MB/s")
    print("Output       Maps     " + "".join(f"{str(b)+'b':>10}" for b in DEPTHS))
    grouped = {}
    for r in raw_costs(ref, card):
        grouped.setdefault((r["output"], r["maps"]), []).append(r["MBps"])
    for (name, maps), values in grouped.items():
        print(f"{name:13}{maps:9}" + "".join(f"{v:10.2f}" for v in values))
    print("12 bits/sample refers to storage. Effective ADC depth and cadence unknown.")


def check(ref):
    from grlab.reader import GR3X, GR4, read_file

    for path, model in [(III, GR3X), (IV, GR4)]:
        read_file(path, model)
        print("OK original member SHA-256:", model.name, model.version)
    for item in read_json("dng-tests.json")["clips"]:
        w, h = item["size"]
        folder = LOCAL / "samples" / f"SYNTHETIC_{w}x{h}_24p"
        digest = hashlib.sha256()
        for n in range(item["frames"]):
            digest.update((folder / f"CFA_{n:04d}.dng").read_bytes())
        if digest.hexdigest() != item["sha256"]:
            raise ValueError(f"Sample sequence differs: {folder}")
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
    parser.add_argument("action", choices=["status", "check", "replay", "depths", "csv"],
                        nargs="?", default="status")
    parser.add_argument("--card", type=float, help="MB/s for status or csv, default 57")
    args = parser.parse_args()
    if args.card is not None and args.action not in ("status", "csv"):
        parser.error("--card applies to status and csv")
    card = 57.0 if args.card is None else args.card
    ref = read_json("baseline.json")
    if args.action == "status":
        status(ref, card)
    elif args.action == "check":
        check(ref)
    elif args.action == "replay":
        replay(ref)
    elif args.action == "depths":
        from grlab.feasibility import low_bit_probe
        for w, h, bits in low_bit_probe():
            print(f"PASS synthetic {w}x{h} {bits}-bit round trip")
        print("PASS 3 zero-padding controls. No sensor precision inference.")
    elif args.action == "csv":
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
