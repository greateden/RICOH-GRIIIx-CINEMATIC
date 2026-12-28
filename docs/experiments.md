# Experiment index

[Overview](../README.md) · [Research brief](CODEX_PROMPT.md) · [Earlier work and sources](baseline.md) · [Baseline](../evidence/baseline.json)

## Reproduction

Use Python 3.10+ from the repository root. No network, device or third-party package is needed for the commands below. The follow-up used Python 3.12.4. All rates are decimal MB/s. Use fresh names for any saved output.

```sh
git status --short
python3 run.py check
python3 run.py replay
python3 run.py routes
python3 run.py recording
python3 run.py limits --card 57
python3 run.py stream
python3 run.py stream --trace 64
python3 -m unittest discover -s tests -v
```

`check` verifies the two original ZIP members, the concatenated hashes of three synthetic clips and the [nine storage budgets](../evidence/targets.csv). `replay` compares the original in-memory experiments field by field. The integration tests separately compare `routes` and `stream` with the new evidence. The interpreter executes selected integer instructions inside declared ranges. Its objects, service returns and event flags are synthetic. No RTOS scheduler, sensor, ISP, card or codec runs.

The [reader](../grlab/reader.py) pins each firmware member by SHA-256. The separate REA inventory `ev_89072dfe3513d514f306f6a4bdd7c9d884009d9d6fbe7e48f0d9389e855e954e` covers the IIIx archive only. Its SHA-256 was `f379a37e19cc2bf5c390c857564a80bf80773c71b6da0c77de0a2d8b1f350011`.

Without `local/`, use `python3 run.py`, `python3 run.py csv --card 50`, `python3 run.py limits` and the source-only tests with `python3 -m unittest discover -s tests -p test_limits.py`, `-p test_stream.py` or `-p test_feasibility.py`. The CSV stall columns use the specified card speed before the 20% reserve. The tag `baseline-171` preserves the earlier work, including the [84 historical comparisons](../evidence/bandwidth.csv). Git excludes the private inputs.

## Which readout reaches the movie configuration?

[Probe](../grlab/movie.py) · [Results](../evidence/routes.json) · [Map construction](../grlab/liveview.py)

The IIIx 1.71 A32 scan covers aligned direct branches and calls in the mapped RTOS image. `direct_sites` records two sites for `SelectSensorDriveMode`, five for the map dispatcher and eleven for its lookup wrapper. It cannot resolve all indirect calls or distinguish every data word from code.

- The dispatcher at `0x53451f64` receives the selection helper's result at `0x53445094` and `0x53445510`, a state field at `0x534471bc` and `0x53454f78`, or a forwarded argument at `0x5345210c`.
- **Start.** The idle request at `0x53442424` sets the size byte to 1 and stores the mode flag at context offset 36864 + 3808. The start fragment at `0x53449dac` reads this flag and selects a map. After skipping a display call, the code writes the current and proposed selectors at offsets 2384 and 2388 and the map pointer at offset 1644. The two fragments share synthetic state. Intervening tasks and callbacks are omitted.
- **Change.** The branch at `0x5344b368` reads event byte `+1334`, which also gates `UpdateMovieSequence` at `0x5344c530`. With the movie flag set, zoom field `+1348` at 256 and overrides off, both paths call `0x53444f7c` then `0x5343e49c`. We substitute the same settings return at `0x5354d3bc` for selection and movie setup. The proposed selector and map match the start result. The recording transition itself is outside this replay.
- **Controls.** With the movie flag clear, the ordinary result is 6 → map 4. The fixed branch checks debug offsets 16 and 20 or option 49 (`LV_MODE`). Fixed values 0, 17, 4 and 5 produce **29 → 10**, **30 → 11**, 36 → 16 and 38 → 4 respectively. Giving the change branch any of these five current selectors and the corresponding fixed setting still yields map 3 at 24p and 30p. The other direct caller at `0x534498d8` supplies zero for the movie argument. These tests do not establish a stills-only hardware restriction.

| Movie setting | Selector → map | Active fields | Movie timing fields | Codec dimensions | Padded dimensions |
|---|---|---|---|---|---|
| 24p | 1 → 3 | 2000×1126 | 24000/1001 | 1920×1080 | 1920×1088 |
| 30p | 2 → 3 | 2000×1126 | 30000/1001 | 1920×1080 | 1920×1088 |
| 60p control | 3 → 5 | 2000×676 | 60000/1001 | 1920×1080 | 1920×1088 |

Standard and GR-Log v2 gave identical rows. The second run selects the Log triplet in the in-memory look layout before repeating the probes. It excludes the manual exposure and bit-rate changes. With fixed mode 0 still set, the 24p movie branch returns selectors 1, 8 and 10 at zoom fields 256, 257 and 2048 respectively. **Selector 10 means map 1**, distinct from map 10.

`SetupMovieConfig` at `0x534410b0` supplies requested, window and active dimensions. `0x534fbf2c` receives the latter two pairs and calls `0x534fbe90` for output geometry. The trial stops before vector calculations. The codec boot path copies configuration byte 28 into the size class. The start fragment at `0x5365e918` receives class 0 and computes a stride field of 1920. These are configuration values. Actual ISP pixels and hardware acceptance remain unobserved.

**Counterexamples.** Over all 256 size bytes, the two setup getters return only 640×416, 640×480, 1280×720 or 1920×1080. Some inputs are defaults or invalid later. Substituting 3840×2160 in the requested pair alone leaves the codec dimensions unchanged at both 24p and 30p. The 60p control also shows why the destination size cannot establish source resolution. Map 12 has only 2000 active rows. GR IV Kb636 map 18 exceeds the IIIx table. Neither the shared presets nor the [host encodes](../evidence/codecs.json) demonstrate native UHD.

### Live View to 24p recording

[Transition replay](../grlab/recording.py) · [Results](../evidence/recording.json)

The new test links fragments in a single synthetic context at unit zoom. The command dispatcher at `0x5344c144` rejects recording request `0x190006` in still Live View. Mode request `0x190003` sets bit 0 at +1832. At `0x53446368` the movie argument is 1. The code proposes selector 1 at state +2388. The pending flag is consumed at `0x53449418`. The branch at `0x5344a79c` looks up the new map and writes current selector +2384. The movie flag is then set. Recording is accepted once and a duplicate request fails.

The test supplies type-4 events, success replies `0x4010029`, `0x4010022` and `0x4010024`, event byte +1334 and readiness flags. Without the first reply or the movie event, neither configuration goes out. The two sends `0x4b441002` and `0x4b441003` agree and the request clears. Display, focus, timing services and real queue calls are omitted. Standard and GR-Log v2 match on the ordinary route.

| Initial selector → map | After the ordinary request | If only the proposal is replaced with the initial selector | Source after movie margins in that control |
|---|---|---|---|
| 6 or 38 → 4 | 1 → 3 | 2000×800 | 1800×720 |
| 36 → 16 | 1 → 3 | 2000×800 | 1800×720 |
| 29 or 30 → 10 or 11 | 1 → 3 | 6000×4000 | 5400×3600 |

These overrides test whether later configuration rejects the earlier selector. They establish no stock way to retain it. The guard at `0x5344c560` rejects selector 22 on map 4 and 17 and 27 on map 16. Of 256 values for `DEBUG_MOVIE`, only 0, 1 and 2 return normally, selecting 3, 2 and 1. The apparent fallback to 6 follows a failed assertion.

The earlier setup probe stops at `0x534411d8`. The longer replay reaches `0x534411f0`, where context +32768 +3720 supplies configuration byte 30. With this flag set, `0x534fbfdc` removes 100 columns and 56 rows per side from map 3. The resulting **1800×1014** source cannot provide an unscaled 1080-row square. The RAW candidate uses the earlier Bayer descriptor. All these recording setups still request 1920×1080 at 24000/1001.

### Sensor timing

`timing` builds 39 records at `0x5371ede8` with a synthetic allocator. The selector passes through `0x5371aa1c` and the VSync method at `0x5371f7d8`. The integer prefix computes the line count. Python translates the floating-point tail at `0x5371f740` using the four constants at `0x5371f7b8`. For halfword fields indexed from zero, line time in ns is the truncated value of `1e6 × f[0] / 54000` or `1e6 × f[2] × f[5] / 49152`. The period in µs is the truncated product of line time and line count divided by 1000.

| Selector | Map | Sync index | Period in µs for state byte +2378 equal to 0 / 1 |
|---|---|---|---|
| 1 / 2 | 3 | 6 / 7 | 41,687 / 41,699 and 33,355 / 33,364 |
| 29 or 30 | 10 or 11 | 22 | 114,815 / 114,852 |
| 6 | 4 | 11 | 16,663 / 16,668 |
| 17 | 16 | 16 | 19,999 / 20,004 |
| 38 / 36 | 4 / 16 | 38 | 33,355 / 33,364 |
| 22 / 27 | 4 / 16 | unknown | Both reach the unknown-ID branch. |

The initial timings for 10 and 11 imply about 8.7 Hz. With one readout per period, neither meets 24p or 30p. No tested path combines a suitable source, cadence and UHD configuration. Runtime timing changes and other paths remain open. A fast sync period alone cannot prove independent exposures.

**Exact 24 Hz.** With the first exposure at time zero, sampling the latest source every 1/24 s for 60 s gives 1439 or 1438 distinct exposures on selector 1 under those two initial periods. In separate tests, replacing only the proposal with selector 4 or 2 keeps map 3 and both 24p sends. Each model then provides 1440 distinct exposures, but gaps reach 79.99 or 66.73 ms. Selector 6 on map 4 gives gaps of about 33 to 50 ms. These are conditional sampling results. Measure source timestamps as well as the output clock.

### Native UHD at 24p

[UHD probes](../grlab/uhd.py) · [Results under `uhd`](../evidence/recording.json)

1. **Window.** After the retention control on 10 or 11, substituting per-side margins of 1080 and 920 gives a 3840×2160 central window within 6000×4000. The output getters still return Full HD. A separate substitution of padded and active dimensions at the getter return writes 3840×2176 and 3840×2160 into the service fields at +424 and +428. This changes no sensor timing.
2. **Size class.** The IIIx check at `0x5366e1f4` accepts classes 0 to 2. Bypassing it for a direct class 3 getter test gives 4096×2304 and index 5, also used for 640×480. IV class 3 gives 3840×2160, stride 3840, plane sizes 8,355,840 and 4,177,920 and index **13**. The IV comparison supplies dimensions only.
3. **Driver.** Starting from the ordinary second message, `0x5365ec2c` produces index 0. Substituting 13 in channel-zero driver arguments at `0x530de314` changes the mode at +904 from `0x102` to `0x113`. The separate count at `0x530da310` changes from 8160 to 32,400, consistent with 240×135 blocks. The IV index 13 also sets low bits `0x13` and count 32,400. Index 29 gives the same count with mode `0x124`. Indices 7 and 41 fail the IIIx prefix. Clock fields remain 48000/1001 unless a separate clock override of 4 is injected, giving 48/1. The replay skips provisioning, auxiliary copies and peripheral setup and stops before the 1152-byte service call. These fragments do not form an operational encoder.
4. **Readout.** Sync 22 uses 28,148 or 28,157 ns per line. Even with zero blanking, 2160 rows would take 60.799 or 60.819 ms. At 24 Hz at most 1480 or 1479 lines fit. A true sensor window would need at most 19,290 ns per line, about 31.5% shorter. Among the 39 records none with the same timing multiplier of two is faster. Sync 6 is fast enough per line but its observed map is only 2000 samples wide. The decisive missing evidence is a wide sensor drive with a shorter measured line period, followed by matching buffer allocation, ISP output and actual encoded detail.

## Where can a Bayer frame be copied?

[Diagnostic probes](../grlab/diagnostics.py) · [Diagnostic request](../grlab/liveview.py) · [Results under `bayer`](../evidence/routes.json)

**Slot lifetime.** `handoff` replays acquisition at `0x53459000`, binding at `0x53458d9c` and the event gate at `0x53459c58`. The debug action toggles byte 4. Bit `0x40` consumes a pending request and the return path at `0x53459f44` clears the byte. One request fires once in 24 events. Toggling before each qualifying event gives 24 calls, also tested over 240 events. Two toggles before an event cancel. With or without a request, the qualifying event calls `0x53458bc0`, which returns the slot via `0x534384ac` and clears the pointer and index. The output call itself is skipped. Copying before release is the simplest candidate. A deferred pointer can become stale.

**Request length.** The ordinary output test multiplies stride by three halfwords from `map[0x94]+30`, `map[0x94]+34` and `map[0x8c]+4`, where brackets denote a child pointer. Incrementing any term on map 4 adds one row. Incrementing the descriptor height adds nothing. The equation holds for all 18 maps.

| Map | Descriptor rows | Requested rows | Difference |
|---|---:|---:|---:|
| 4 / 16 | 809 | 8 + 800 + 4 = 812 | +3 |
| 3 | 1139 | 10 + 1126 + 4 = 1140 | +1 |
| 15 | 1348 | 14 + 1126 + 4 = 1144 | −204 |
| 10 / 11 | 4052 | 4044 / 4032 | −8 / −20 |

Map 4 therefore requests 2,494,464 bytes against a 2,485,248-byte descriptor. The three-row excess is specific to this geometry. With option 79 (`ENABLE_LIVEVIEW_BAYER`) set and option 64 (`CAPTURE_ALL_PIXEL`) clear, the code instead advances by 24,576 bytes and requests **800 whole rows, 2,457,600 bytes**. Horizontal margins remain. Setting both options restores the longer request. With output off and event byte `+1333` set, the alternate request is just 4 × 4096 bytes. That wider stride does not provide a full 14-bit frame.

**Allocation and processing.** The system parameter constructor leaves all five probed overrides off. At `0x53449eb8`, byte `+1333` clear requests slots unconditionally. With it set, the request follows the output getter. Option 79 also sets the separate Bayer After Pro getter. The four pairs in `allocation_and_after_pro` give the request and getter for `(+1333, 79)` equal to 00, 01, 10 and 11 with local debug flags clear. The position relative to processing still needs measurement.

The initialiser and allocation fragments use `3 × width × (height + 4) / 2 + 32`. For enabled slots, the ordinary fields 6080×1334 yield four requests of 12,202,592 bytes. The fixed fields 6096×4144 yield four of 37,929,344. No memory was allocated by the firmware. These arguments establish neither safe read bounds nor spare recording memory. The debug filename for movie output is also inconclusive. The seven direct sites found for `0x536682f8` pass types 0–4, 6 and 7, leaving type 5 unconfirmed.

### Precision and field of view

- **Still controls.** The [CIS probe](../grlab/precision.py) starts with a non-zero byte. The constructor writes zero at +31. With option 118 off, the still path from `0x53663b68` gives the same result as selecting 14 explicitly. With the option enabled, 14, 13 and 12 set codes 0, 1 and 2. Input 10 reaches an error. Two consumers at `0x53646938` and `0x5364a2c0` give drive modes 1, 2 and 3 and sync records 20, 21 and 22 respectively. All three still descriptors use format 8, 12,224 bytes for 6112 samples. The two-byte container alone cannot identify precision.
- **Live View controls.** The input at `0x5371a704` from `0x5364ce48` uses drive modes 12, 10 and 8 for selectors 6, 36 and 1. These mode numbers are identifiers. Selectors 29 and 30 give mode 3, matching the 12-bit still control. The test uses event +12 equal to 32 and omits hardware calls. Substituting each still code on maps 4, 16 and 3 leaves all four descriptors per map at format 5, 3072 bytes for 2048 samples. There is no demonstrated path for 14 independent bits per sample here. A pre-packing tap and paired measurements of unprocessed values are still needed to establish sensor precision.
- **Buffer.** The Live View setup writes format 5 and computes three bytes per pair at `0x5366526c` onwards. The host assumes MSB-first pairs, RGGB and an even active origin. Physical packing, black and white levels and CFA origin remain unmeasured.
- **File.** `python3 run.py depths` checks the three sizes at 10, 12 and 14 bits. The three padded 12-bit controls lose both low bits. Low-bit variation alone could come from noise or processing.
- **Geometry.** Maps 4 and 16 have 2000×800 samples at nominal pitch 3×5. The packed selection takes pairs 0, 2 and 4 per group of five, retaining columns 0 and 1999 and all 800 rows. The nominal span is 6000×4000. Irregular spacing can cause aliasing. Maps 3 and 15 use active offsets (460, 22) for the square and (40, 22) for Full HD. The synthetic boundary test cannot establish optical coverage.

## Can four slots absorb card stalls?

[Model](../grlab/stream.py) · [64 cases](../evidence/stream.csv) · [Packed pixel replay](../grlab/virtual.py)

The producer samples the latest synthetic exposure at exact 24 Hz from time zero. It uses memoised results of the firmware slot scan. The writer runs independently at the stated speed except during pauses at the start of every two seconds, including time zero. Completion precedes a simultaneous arrival. The separate output FIFO holds up to four frames including the current write. Copies and packing take zero modelled time. Headers, audio, filesystem costs and other camera tasks are excluded. Reuse before completion invalidates a borrowed frame. The model checks slot contents at completion and does not simulate partially written rows.

| 12-bit output | Inputs | Distinct written | Dropped | Repeated | Peak frames | Peak MB | Pending MB |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1200×800 | 240 / 1440 | 240 / 1440 | 0 | 0 | 4 | 4.335 | 0 |
| 1080×1080 | 240 / 1440 | 240 / 1440 | 0 | 0 | 4 | 5.5734 | 0 |
| 1920×1080 | 240 / 1440 | 177 / 1047 | 63 / 393 | 0 | 4 | 12.439 | 9.0408 / 7.5888 |

Cases 5, 14, 23, 37, 46 and 55 assume 57 MB/s, 100 ms pauses and an immediate independent copy. Pending bytes are measured at 10 or 60 seconds. Counts include draining afterwards. Dropped frames include rejected arrivals and overwritten frames. Distinct written + repeats + dropped = inputs. Peak bytes measure unwritten payload, while four whole 1200×800 frames need 5.76 MB of allocated space. The earlier [unbounded model](../grlab/budget.py) retained all excess data.

- At 45.6 MB/s with pauses, the two primary 12-bit sizes still pass. At 14 bits, case 41 retains 1440 frames at 1200×800 and case 50 loses 164 at 1080×1080. These are storage estimates only.
- At 1200×800, a 12 Hz source produces 720 repeats in 1440 attempts. Even an ideal 24000/1001 Hz source sampled at exact 24 Hz repeats twice in the aligned 60 s unit test.
- With 250 ms pauses, cases 62–64 lose 90 arrivals with an independent copy or a hypothetical slot held until completion. Keeping only a pointer after release loses another 120 to reuse. A two-frame FIFO loses 60 arrivals even with 100 ms pauses.
- `--trace 64` lists sequence number, sample and source times in µs, slot, completion time and outcome. In that case, the first four slots are reused before their writes finish. Use `python3 run.py stream --card 50` to vary the reference and its 80% budget.

### Largest uncompressed 16∶9 crop at exact 24 Hz

[Search and model](../grlab/limits.py) · [60 s results](../evidence/limits.json) · [Two-minute test](../tests/test_limits.py)

Take 16n×9n from map 3 before the movie margins. Each row contains whole three-byte pairs. Even n also preserves complete 2×2 CFA cells, as required by the existing crop helper. The odd-height control takes one extra row and omits it from the payload. All passing entries below give 1440 distinct frames with no loss, repeats or pending bytes at the aligned deadline. They assume one distinct exposure per exact 24 Hz tick.

| Writer during active time | After pauses | Largest complete CFA | Payload | Largest with unpaired row allowed | First larger complete CFA and losses |
|---:|---:|---|---:|---|---|
| 45.6 MB/s | 43.32 MB/s | **1440×810** | 41.9904 MB/s | 1456×819 at 42.928704 MB/s | 1472×828 loses 18 |
| 57 MB/s | 54.15 MB/s | **1632×918** | 53.934336 MB/s | 1632×918 | 1664×936 loses 48 |

The latter leaves only 0.215664 MB/s. Even 1648×927 loses 21 frames. Full HD loses 601 and 393 respectively. At the reserved speed the square and 1440×810 each cost 1,749,600 bytes per frame, or 6,998,400 bytes for four whole copies. The full map 3 active rows including side margins would cost 83.017728 MB/s at 24 Hz. Selection must precede the storage bottleneck.

Let D be seconds of active writing per frame. A necessary continuous budget is 48D ≤ 1.9 s. With a 0.1 s pause every two seconds, a busy run of k writes takes at most kD + 0.1 × ceil(k/48) seconds under that budget. Subtracting (k−1)/24 for prior arrivals bounds any frame's delay by D + 0.1. Requiring that to fit four arrival intervals protects the four-copy queue. This argument depends on the stated periodic pauses and immediate copies.

In each 120 s test of the three distinct maxima, 2880 writes succeeded and completion i+1440 followed completion i by exactly 60 s. Across 1441 frame-aligned sliding windows, up to three of that window's copies were still pending at the end. They subsequently completed. A 250 ms pause instead loses 90 square frames at 57 MB/s. No finite queue can guarantee lossless recording under arbitrary pauses.

### Optional pixel and codec checks

The 32 in-memory checks cover 26,880 input events. The static chart carries an exposure counter in the first and last sample pairs. Each check compares the entire payload against an independently packed crop or selection, including the replacement bytes of stale frames. The follow-up used NumPy 2.2.6. The earlier image tests used NumPy 2.3.5, FFmpeg 7.1.6 and LibRaw 0.21.4.

```sh
python3 run.py depths
python3 -m grlab.virtual local/inputs/gr3x_v171.zip --stream
python3 -m grlab.virtual local/inputs/gr3x_v171.zip
python3 -m grlab.motion
python3 -m grlab.bayer
```

For an isolated environment, use `python3 -m venv .venv` and install [requirements.txt](../requirements.txt) from a trusted local wheel directory with `.venv/bin/python -m pip install --no-index --find-links local/wheels -r requirements.txt` if available. On Windows use `.venv\Scripts\python.exe`. To regenerate 72 synthetic DNGs, add `--folder local/replay-dng` to the third command. Allow about 151 MB. Import by sequence at 24 fps. The files are unsuitable for judging camera colour.

The [original sequences](../evidence/virtual-results.json), [DNG checks](../evidence/dng-tests.json) and [independent validation](../evidence/independent.json) retain their historical field names. With the relevant libraries available, run `python3 -m grlab.bayer --libraw` or `python3 -m grlab.validate_clips local/samples`. libtiff may warn about frame-rate tag 51044. Use the original strip for precision comparisons. For the host codec trials use `python3 -m grlab.codec_trials --gr3x local/inputs/gr3x_v171.zip --out local/host-codecs.json`.

### Colour, exposure and ND

[lab.py](../grlab/lab.py) combines the Cinema recipes, GR-Log v2, manual exposure and movie ND. The two 33³ LUTs in `local/luts/` apply only to the neutral Log model. The [optical target](../optical/ND-AA-target.svg) and [comparison script](../optical/compare_clips.py) require original 1080p footage at matching exposures. Physical ND and movie AA remain untested.

```sh
python3 -m grlab.lab local/inputs/gr3x_v171.zip local/inputs/gr4_v121.zip --out local/trial.json --luts local/new-luts
```

### Moving target and slot controls

[Synthetic replay](../grlab/motion.py) · [Results](../evidence/motion.json) · [Negative controls](../tests/test_capture.py)

The firmware handoff scheduled and released 1440 slots in order 0–3 when given 1440 qualifying events and requests. No elapsed time is available. A separate host test uses the firmware slot scan, a synthetic 3∶2 DNG and a centred scene at nominal pitch. Before copying, it paints a 20-bit Gray clock and moving bar into each source buffer. It decodes the two rows from completed copies and checks every time against the injected clock. An even crop can shift the centre by one row. The clock finder searches a five-row strip.

The six 60 s runs each retained 1440 distinct time codes. A 1 ms copy, release at 2 ms and ownership from 1 ms before capture are injected. The writer and its pauses start at the first copy completion. The four static marks are measured once per geometry. The 1200×800 selections on maps 4 and 16 match all four reference edges by construction. Map 3 covers about **54% of the width and 81% of the height** for the square and 72% and 61% for 1440×810. These are synthetic spans, subject to the assumed centring and pitch.

## Next camera measurement

1. Lock viewpoint, focal setting, focus and exposure. Record model, firmware, card, stabilisation, crop and display refresh. Fill the 3∶2 still DNG with the [offline timing chart](../optical/timing.html). Keep its corners visible and its axes aligned. Space restarts the counter. The displayed milliseconds follow browser refresh and wrap at 1,048,576 ms. Check for refresh stalls, scan bands and mixed codes. Confirm the moving bar independently. A screen is a secondary clock.
2. Follow the selector and map across the switch. Test 1200×800 if 4 or 16 survives. For map 3 prioritise **1080×1080 at (460, 22)**, then 1440×810 at (280, 158). These origins are relative to the active area. Verify the physical CFA and copy point before using them. Measure source and slot times independently of the movie clock. Include failed writes in the trace.
3. In the landscape DNG default crop and every output frame, measure the centres of the left and right crosses along x and the top and bottom crosses along y. Use pixel-edge coordinates. The [checker](../grlab/capture.py) reads the classic TIFF CFA DNG crop size and hashes the reference. It uses the supplied mark coordinates to project the four output edges into the reference. Its 1% tolerance assumes a flat aligned target and negligible distortion. Check the corner marks visually for cropping, distortion and motion. The program cannot verify the viewpoint or authenticate measurements.

Use this CSV header. The first row is the last `live` event with selector, map and capture time. Follow with at least 1440 consecutive `movie` rows starting at sequence 0.

```csv
phase,selector,map,width,height,sequence,source,source_us,capture_us,target_ms,slot,acquire_us,copy_done_us,release_us,finish_us,status,left,right,top,bottom
```

Use one monotonic microsecond clock for the exposure timestamp, output selection tick, slot acquisition, copy completion, release and completed write. Supply an unwrapped exposure counter in `source` and an independent unwrapped chart reading in `target_ms`. Use `ok` only for intact completed writes. For example, replace the illustrative reference marks with actual pixel coordinates before running

```sh
python3 -m grlab.capture local/still.dng local/events.csv --marks 2100 3900 1200 2800
```

The checker rejects reversed or repeated exposures, mode changes during the run, missing events, invalid slot lifetimes and early reuse. Output ticks must follow the exact 24 Hz grid within 2 ms from the first tick. Optical elapsed time must track source elapsed time within 20 ms and source age must stay within one output interval. Inspect `source_on_24_grid`, exposure gaps, pending windows and the four projected edges separately. The tolerances are test choices. No camera trace or same-viewpoint still was available.
