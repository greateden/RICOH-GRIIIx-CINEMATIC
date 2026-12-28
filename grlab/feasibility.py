"""Readout geometry, RAW storage costs and synthetic precision controls."""
from dataclasses import dataclass
from math import isfinite

from .budget import backlog

DEPTHS = (10, 12, 14)
FPS = 24


@dataclass(frozen=True)
class Candidate:
    width: int
    height: int
    maps: tuple[int, ...]
    operation: str

    @property
    def output(self):
        return f"{self.width}x{self.height}"


TARGETS = (
    Candidate(1200, 800, (4, 16), "CFA select 3/5 of columns"),
    Candidate(1080, 1080, (3, 15), "even-origin square crop"),
    Candidate(1920, 1080, (3, 15), "even-origin wide crop"),
)


def uhd_geometry(baseline):
    """At least UHD samples in each dimension. Availability in movie mode is unknown."""
    rows = baseline["liveview"]["rows"]
    return [row["index"] for row in rows
            if row["active_fields"][0] >= 3840 and row["active_fields"][1] >= 2160]


def frame_sizes(baseline):
    """Check both source maps before sizing a frame with byte-aligned rows."""
    by_id = {r["index"]: r for r in baseline["liveview"]["rows"]}
    for target in TARGETS:
        for key in target.maps:
            r = by_id[key]
            width, height = r["active_fields"]
            if width < target.width or height < target.height:
                raise ValueError(f"Map {key} does not fit the requested crop")
            if target.width == 1200 and (width, height) != (2000, 800):
                raise ValueError("Recheck the 2000 to 1200 sampling assumption")
        for bits in DEPTHS:
            frame = ((target.width * bits + 7) // 8) * target.height
            yield target, bits, frame


def raw_costs(baseline, card=57.0):
    """Uncompressed payloads only. The stall model has an unbounded queue."""
    if not isfinite(card) or card <= 0:
        raise ValueError("A positive finite card speed is required")
    for target, bits, frame in frame_sizes(baseline):
        rate = frame * FPS / 1e6
        peak, pending = backlog(frame, card, seconds=60, pause_ms=100, fps=FPS)
        yield {
            "output": target.output,
            "maps": "/".join(map(str, target.maps)),
            "operation": target.operation,
            "fps": FPS,
            "packed_bits": bits,
            "frame_bytes": frame,
            "MBps": round(rate, 6),
            "budget_MBps": round(0.8 * card, 6),
            "margin_MBps": round(0.8 * card - rate, 6),
            "peak_MB_100ms_stalls": peak,
            "pending_MB_after_60s": pending,
            "sensor_precision": "unknown",
            "camera_capture": "untested",
        }


def low_bit_probe():
    """Distinguish a synthetic 14-bit ramp from a padded 12-bit ramp after packing."""
    import numpy as np
    from .bayer import crop, dng, regrid, unpacked

    results = []
    for target in TARGETS:
        width, height = target.width, target.height
        size = (800, 2000) if width == 1200 else (1126, 2000)
        y, x = np.indices(size, dtype=np.uint32)
        # Vary the two lowest bits within each CFA plane, not just across sites.
        ramp = 31 * (x // 2) + 173 * (y // 2) + (x % 2) * 101 + (y % 2) * 293
        for bits in DEPTHS:
            source = (ramp % (1 << bits)).astype(np.uint16)
            a = regrid(source) if width == 1200 else crop(source, width, height)
            n = height * ((width * bits + 7) // 8)
            result = unpacked(dng(a, bits)[-n:], width, height, bits)
            if not np.array_equal(result, a):
                raise ValueError(f"Sample mismatch at {width}x{height} / {bits}")
            phases = [np.unique(result[j::2, i::2] & 3).tolist()
                      for j in (0, 1) for i in (0, 1)]
            if phases != [[0, 1, 2, 3]] * 4:
                raise ValueError("Some low bits did not reach the synthetic output")
            if bits == 14:
                padded = ((a >> 2) << 2).astype(np.uint16)
                negative = unpacked(dng(padded, 14)[-n:], width, height, 14)
                if np.any(negative & 3) or np.array_equal(negative, result):
                    raise ValueError("Zero-extension control failed")
            results.append((width, height, bits))
    return results
