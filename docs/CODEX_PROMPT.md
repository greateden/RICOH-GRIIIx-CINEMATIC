# Research brief

Continue the Ricoh GR IIIx video study in this directory. Use the repository as the record shared between sessions. Run experiments, edit the code and verify the results. Report concisely in Chinese. Use British English throughout the repository.

The target is the standard GR IIIx with built-in ND and firmware 1.71. Use the GR IV 1.21 for comparison only. Prefer existing camera functions and readout modes, small changes and strong evidence. Work individually. Keep the project accessible to researchers. Record findings and reproduction steps beside the relevant experiments. Avoid multi-agent configuration, long plans and duplicate reports.

Read [the README](../README.md) and [the experiment index](experiments.md) in full. Check `git status`, then run `python3 run.py check` and `python3 run.py replay`. Preserve existing edits, the original ZIPs in `local/inputs`, the synthetic frames in `local/samples` and the baseline. If inputs are missing, start with experiments that can use `evidence/baseline.json` alone.

## UHD recording

Investigate standard and GR-Log v2 recording separately at native 3840×2160, at both 24p and 30p. Start with `mode_check`, `map_trial` and `pitch_comparison` in `grlab/liveview.py`. On the IIIx, selectors 29 and 30 return maps 10 and 11, which are large enough geometrically. Trace their callers, availability during recording, actual readout cadence, ISP output and encoder input dimensions. Document reproducible evidence of any restriction to still photography or insufficient frame rate. IV index 18 does not apply to the IIIx. Shared codec parameters, upscaling and desktop x264 trials cannot establish native in-camera UHD. Provide a repeatable test that distinguishes the alternatives wherever possible.

## Pre-demosaic Bayer RAW at 24p

Aim for genuine 14-bit data from the sensor path. Investigate 10, 12 and 14 bits. First test frame provenance and continuity with the existing 12-bit storage path. Record ADC or upstream precision, actual buffer layout and file depth separately. Padding 12-bit values to 14 bits does not qualify. Variation in the low bits alone cannot establish ADC precision.

Prioritise phase-preserving selection from 2000×800 on maps 4 and 16 to 1200×800. Check the hypothesis of a full 3∶2 field of view. Next, use an even-origin 1080×1080 crop from 2000×1126 on maps 3 and 15. Treat 1920×1080 as secondary. Do not add modes for 1500×1500 or 2000×2000, or target 6000×4000 recording. Revisit larger squares only if an existing path can be reused directly.

## Immediate implementation

Make the synchronous four-slot model expose repeated frames, overwrites and card stalls. First establish why one request fires only once in `one_shot` and why the map 4 descriptor and diagnostic length differ by three rows. Extend `virtual.py` with independent production and consumption, a bounded queue, sequence numbers, timestamps and stalls. Start with 240 frames in 10 seconds, then run for 60 seconds. Report inputs, distinct frames, losses, repeats, peak queue use and backlog. Separate simulated timing from camera results. If a more direct recording path emerges, test it first.

Retain regression coverage for Cinema Yellow and Green, GR-Log v2, manual movie exposure and movie ND. Address one testable question at a time. Include commands, results and counterexamples. Preserve existing evidence. Never commit `local/` or upload private firmware. Work locally and offline. Do not flash or alter a device. Complete all independently testable work and identify the remaining camera measurements. Finish with the changes, tests passed, hypotheses ruled out and the most valuable next camera measurement.
