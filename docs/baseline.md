# Ricoh GR IIIx 1.71 | Cinema, GR-Log, ND, Bayer RAW and UHD

This is the earlier study, retained in English for reference. See [the experiment index](experiments.md) for subsequent work on timing, movie selection and buffer ownership. The external references below came from the earlier report and were not checked online during the offline follow-up.

The starting point was **1200×800 at 24p with 12-bit Bayer storage and a possible full 3∶2 field of view**. The goal remains genuine 14-bit data, with 10-bit and 12-bit comparisons. A 1080×1080 crop is the second candidate. Full HD RAW would require sufficient lossless compression under the proposed write budget. The earlier study found no complete in-camera UHD route for either standard video or Log.

The owner supplied the GR IIIx 1.71 and GR IV 1.21 ZIP files. Colour, manual movie exposure and ND experiments ran together in host memory. No camera was updated. There is no installable image or camera validation of RAW, UHD or optical ND operation.

## 1. Why 1200×800 merits testing

A partial ARM interpreter ran the IIIx Live View initialiser, descriptor calculations, horizontal and vertical pitch functions and row size calculation. The initialiser produced 18 entries numbered 0 to 17. These are internal map indices, independent of menu numbers and frame rates.

| Index | Active fields | Pitch | Nominal span | Bayer descriptor | Whole descriptor at 24 fps |
|---|---|---|---|---|---:|
| 2 | 2000×1334 | 3×3 | 6000×4002 | 2048×1347 | 99.31 MB/s |
| 3 | 2000×1126 | 3×3 | 6000×3378 | 2048×1139 | 83.98 MB/s |
| 4 | 2000×800 | 3×5 | 6000×4000 | 2048×809 | 59.65 MB/s |
| 16 | 2000×800 | 3×5 | 6000×4000 | 2048×809 | 59.65 MB/s |

Multiplying the dimensions by the pitch gives a nominal span. Boundary placement, optical black regions, cropping and sample centres affect the actual field. The 4002 rows for index 2 illustrate the limits of this calculation. Compare all four edges of maps 4 and 16 against a 3∶2 still DNG from the same viewpoint before claiming full coverage.

Three rates matter for map 4.

1. The descriptor specifies 2048×809 and 3072 bytes per row. Copying it at 24 fps requires about 59.65 MB/s. The diagnostic branch in the original trial requested 2,494,464 bytes per frame, about 59.87 MB/s. The three extra rows cannot be assumed safe to read.
2. Keeping the 2000×800 active area with tightly packed 12-bit samples requires 57.60 MB/s. Retaining the unequal sampling intervals for correction in post-production preserves the sample locations but approaches the reference write speed.
3. Selecting original samples of each Bayer phase reduces the width to 1200 and retains all 800 rows. This needs 34.56 MB/s. Selection must occur before writing and leaves the upstream readout and transfer costs in place.

The synthetic test assigned distinct values to red, both greens and blue. A nearest-neighbour rule using rounded-down coordinates put the wrong phase at 320,000 of 960,000 sites. The phase-preserving selection made zero such errors. Sparse sampling can still cause aliasing, jagged edges and moiré. An optional area average within each colour plane changes sample values.

## 2. Recording Bayer RAW

The earlier report cites the [Ricoh specifications](https://www.ricoh-imaging.co.jp/english/products/gr-3/spec/index.html) for 14-bit DNG stills, 1920×1080 H.264 MOV at 24p, 30p or 60p and UHS-I. Still depth does not establish video precision. The IIIx Live View trial used format 5 and 3072 bytes for 2048 samples, or 12 storage bits per sample. The size function returned two bytes per sample for formats 6 and 8. Effective ADC precision, bit order, black and white levels, CFA origin and the number of independent exposures per second were unknown.

The original four-slot scan found an available slot in 60 of 64 combinations. The remaining four had no free slot. After one request, only the first of 24 identical synthetic events scheduled Bayer output. The host substituted the output call. The camera workflow already uses these slots. Their existence does not imply spare recording capacity.

A recorder needs continuous samples before demosaicing. Check availability during recording, frame repetition, reuse time, noise reduction and other processing. At exact 24 fps the interval is about 41.67 ms. Rearranging H.264 or YUV data cannot recover the original mosaic.

### Write budget at 24 fps

The working reference of 57 MB/s came from the [digitalkamera.de IIIx test](https://www.digitalkamera.de/Testbericht/Testbericht_Ricoh_GR_IIIx/12718.aspx?page=1). A 20% reserve gives a provisional budget of 45.6 MB/s. The [SD Association bus specification](https://www.sdcard.org/developers/sd-standard-overview/bus-speed-default-speed-high-speed-uhs-sd-express/) lists a theoretical 104 MB/s for UHS-I SDR104. Actual sustained recording speed remains unmeasured.

These rates use decimal MB/s and whole-byte rows. They exclude headers, audio, filesystem overhead and proxy video. The 16-bit column represents storage in a wider container.

| Size | 10 bits | 12 bits | 14 bits | 16 bits | 12-bit consequence at 45.6 MB/s |
|---|---:|---:|---:|---:|---|
| 1200×800 | 28.80 | 34.56 | 40.32 | 46.08 | Fits, about 2.07 GB/min |
| 1080×1080 | 34.99 | 41.99 | 48.99 | 55.99 | Fits, about 2.52 GB/min |
| 1920×1080 | 62.21 | 74.65 | 87.09 | 99.53 | At least 1.64× compression |
| 1500×1500 | 67.50 | 81.00 | 94.50 | 108.00 | At least 1.78× compression |
| 2000×2000 | 120.00 | 144.00 | 168.00 | 192.00 | At least 3.16× compression |

- Both 1080×1080 and 1920×1080 fit within 2000×1126 with a fixed CFA phase and a narrower field of view.
- Larger squares require more vertical samples. Enlarging 1334 rows cannot supply them. The 6000×4000 and 6000×2000 entries lacked evidence of sustained 24p operation. Full-resolution recording was outside the goal.
- In an unbounded 60 s model at 57 MB/s with 100 ms pauses every two seconds, 1200×800 and 1080×1080 peaked at about 4.34 and 5.57 MB respectively. Full HD accumulated about 1.23 GB. These estimates say nothing about available RAM.
- The experimental 24p MOV video stream alone adds about 4.2 MB/s. Recording it alongside 12-bit square RAW would need about 46.19 MB/s. Start with one stream.

### Synthetic clips and lossless compression

The earlier trial generated three silent 24-frame sequences of 12-bit RGGB DNGs. Map 4 supplied 1200×800 and map 3 supplied the two crops. The firmware fragment selected the slot. The host generated the chart, released the slot, cropped, packed and wrote the file. Exposure and the D65 test matrix were synthetic. These clips cannot establish camera image quality, dynamic range or write speed.

LibRaw read all 72 frames. An independent libtiff check found zero differences across 100,800,000 samples. FFprobe recognised the Bayer sequences. After FFmpeg 7.1.6 expanded the samples to 16 bits and the host shifted them right by four, the maximum discrepancy on each first frame was one 12-bit code. Precision checks therefore use the original strip.

All 20 random packing tests across five sizes and four depths reproduced the input exactly. The DNGs carry a 24 fps tag. Specify the rate manually if necessary. Compatibility with a complete CinemaDNG workflow was not established.

For a host FFV1 test at 1920×1080 and 24p, the four Bayer positions occupied separate quadrants. Decoded bytes matched exactly. This arrangement was specific to the compression experiment.

| Synthetic 12-bit input | File MB/s | Ratio to tightly packed input |
|---|---:|---:|
| Chart with noise standard deviation 4 | 27.82 | 2.68× |
| Standard deviation 32 | 47.63 | 1.57× |
| Standard deviation 128 | 61.79 | 1.21× |
| Independent uniform samples | 79.35 | 0.94× |

The noise levels have no ISO calibration. Only the first case fell below 45.6 MB/s. Lossless compression depends on scene content. Real-time FFV1 on the camera remains unproven.

## 3. Standard and Log UHD

The earlier report cites [GRMod](https://github.com/Maxwooow/Ricoh-GRMod) for GR IV 1.20 and 1.21 UHD at 24p and 30p. Its [movie pipeline notes](https://github.com/Maxwooow/Ricoh-GRMod/blob/main/docs/gr4-movie-internals.md) identify IV index 0x12, decimal 18. Three checks used the supplied inputs.

1. The IV 1.21 Kb636 table creates a 4592×2584 intermediate format at index 18 with pitch 1×1. The intended UHD file is 3840×2160. The Kb588 table lacks this entry.
2. The IIIx initialises only indices 0 to 17. Both pitch functions reject 18 and none of the valid branches across 46 selectors returns it.
3. Both images contain an identical 15,212-byte region with UHD presets including 30 and 60 fps. This establishes no sustained sensor, ISP or encoder capability on the IIIx.

| Target | Pixel rate | Relative to 1080p60 | Host result for each grey curve |
|---|---:|---:|---|
| UHD 24p | 199.07 MP/s | 1.6× | 24 frames encoded |
| UHD 30p | 248.83 MP/s | 2.0× | 30 frames encoded |

The host used synthetic greyscale frames and x264. Pixel rate does not directly predict processor load. Log changes the tone curve and cannot supply a missing readout mode. The earlier results left in-camera capability unresolved.

## 4. Colour and ND integration

| IIIx position | Experiment | Checks |
|---|---|---|
| Bleach Bypass | Three Cinema Yellow strengths | IV RGB curves, matrix and 12 hue sectors × 5 levels |
| Retro | Three Cinema Green strengths | The same checks with Green data |
| Vivid | GR-Log v2 | Inversion and composition of the IIIx standard tone curve |
| Movie ND On/Off | Existing switch in manual and other movie exposure modes | Movie flag, valid settings, locks and busy states |

All six IV mixer outputs matched independent calculations for three channels of 256 samples. The IV matrix was normalised to IV Standard and combined with IIIx Standard. The IIIx functions read back all 540 coefficients for each look. Real sensor response and white balance can still differ.

Menu names were unchanged. Yellow values 0–1, 2 and 3 map to its three strengths. Green uses 0–4, 5–6 and 7–8. The experiment reuses nine Cross Processing curve blocks and disables the original switching for that effect. These look changes may also affect stills. ND changes apply only in movie mode. No new button, shortcut, automatic ND or movie AA simulation was introduced.

With neutral controls and highlight correction off, 18% grey reached about 61.37% of the normalised signal. The curve adds no sensor dynamic range. The manual movie experiment targets 33.6, 42 and 42 Mbps at 24p, 30p and 60p respectively. It omits the additional upstream Stage 11 grain, interface and 24p rate changes. GR-Log remains a processed video path.

Applying the changes in either order gave identical bytes. The earlier run passed 773 look selections, 4,624 movie ND cases, 56 combined cases and 21 regression checks. Host objects and refresh conditions cannot verify live UI updates, continuous AE, transition synchronisation, physical ND movement or thermal stability.

The original references include [Cinema Recipe + Log](https://github.com/fufuNsoup/GRIIIx-cinema-recipe-log) and [GR III/IIIx Look Editor](https://github.com/judgem00/gr3-look-editor). The earlier report flagged clause 4 of the terms on the [IIIx](https://www.ricoh-imaging.co.jp/english/support/digital/gr3x_s.html) and [IV](https://www.ricoh-imaging.co.jp/english/support/digital/gr4_s.html) download pages concerning modification and reverse engineering. See [NOTICE](../NOTICE). The owner's two ZIPs remain outside Git. There is no installer or modified firmware distribution.

## 5. Camera test proposed at baseline

Check whether map 4 or 16 can supply distinct Bayer exposures during recording. Compare the boundaries with a fixed-viewpoint 3∶2 still and use motion, per-frame timestamps, row stride, CFA phase, saturation and black level to assess independence and layout.

If coverage is adequate, test 240 frames over 10 seconds at 1200×800, followed by one minute to measure buffering and stalls. If only a widescreen source is available, test the square crop and Full HD compression and report the loss of coverage.
