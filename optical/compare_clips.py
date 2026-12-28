#!/usr/bin/env python3
"""Compare tripod footage of ND-AA-target.svg. Estimates are relative only."""
import argparse
import json
from pathlib import Path
import subprocess

import numpy as np

HEIGHT, WIDTH = 1080, 1920
# Inner regions of the four neutral, high-frequency panels.
PANELS = [(y, x) for y in (174, 670) for x in (372, 1256)]
COUNT = 12


def measure(path):
    if not path.is_file():
        raise ValueError(f"No file: {path}")
    source = ['-protocol_whitelist', 'file', '-f', 'mov', '-i', str(path.resolve())]
    meta = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,color_range,pix_fmt",
        "-of", "json", *source]))["streams"][0]
    if (meta["width"], meta["height"]) != (WIDTH, HEIGHT):
        raise ValueError("Use 1920 by 1080 originals in landscape orientation.")
    frames = subprocess.check_output([
        "ffmpeg","-nostdin","-v","error","-xerror","-noautorotate",*source,
        "-map","0:v:0","-an","-vf","trim=start=1:end=4,setpts=PTS-STARTPTS,fps=4",
        "-frames:v",str(COUNT),"-pix_fmt","yuv444p","-f","rawvideo","pipe:1"])
    if len(frames) != COUNT*3*HEIGHT*WIDTH:
        raise ValueError("Need at least five seconds of stable footage per clip.")
    planes = np.frombuffer(frames, dtype=np.uint8).reshape(COUNT,3,HEIGHT,WIDTH)
    grey = planes[:,0,420:660,840:1080].mean(axis=(1,2))
    chroma = []
    for y,x in PANELS:
        uv = planes[:,1:,y:y+230,x:x+286].astype(np.float32)
        # Spatial chroma variation, separately centred on each channel/patch.
        chroma.append(np.sqrt(uv.var(axis=(2,3)).sum(axis=1)))
    return (meta, float(np.median(grey)), float(np.ptp(grey)),
            float(np.median(np.stack(chroma))))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('clips', nargs='+', type=Path)
    a = p.parse_args()
    baseline = None
    for path in a.clips:
        meta, level, drift, variation = measure(path)
        if baseline is None:
            baseline = (meta, level)
        if meta != baseline[0]:
            raise ValueError("Format, frame rate or colour range differs from the reference.")
        print(json.dumps(dict(file=path.name, median_gray_Y=round(level,2),
              gray_delta_Y=round(level-baseline[1],2), gray_drift_Y=round(drift,2),
              panel_chroma_variation=round(variation,2)),ensure_ascii=False))
    print("Relative Y and chroma codes only. Inspect original frames for aliasing and detail.")


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, IndexError, KeyError, subprocess.CalledProcessError) as err:
        raise SystemExit(f"STOP: {err}")
