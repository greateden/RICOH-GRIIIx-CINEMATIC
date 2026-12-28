# RICOH GRIIIx CINEMATIC!

**Independent, unofficial research on the Ricoh GR IIIx 1.71.** This project has no affiliation with or endorsement from Ricoh or Ricoh Imaging. It provides offline experiments, synthetic tests and results. It includes no firmware image, installer or camera update.

> [!WARNING]
> **Do not flash or install anything from this project on a camera.** Ricoh's [GR IIIx](https://www.ricoh-imaging.co.jp/english/support/digital/gr3x_s.html) and [GR IV](https://www.ricoh-imaging.co.jp/english/support/digital/gr4_s.html) firmware terms prohibit modification and reverse engineering. The [project licence](LICENSE) grants no rights to Ricoh firmware or trademarks. Read the [disclaimer](DISCLAIMER.md) and [third-party notices](NOTICE) before using the code.

**Licence.** The authors reserve their rights in the original research and code. The two upstream projects retain their [MIT terms](NOTICE). See [LICENSE](LICENSE) for the scope of each.

**28 December 2026 · NO-GO for modified-camera tests.** All 16 [media-service input combinations](evidence/lifecycle.json) reached the same stop notification. Only one gave three successful statuses. The [safety review](docs/review.md) lists the evidence required before reconsideration. Current work covers recording, return to preview and failure handling. The resolution, continuous 14-bit and exact 24 Hz studies below are on hold.

## UHD and Bayer RAW

Can the GR IIIx with built-in ND record native UHD or 24p Bayer RAW using its existing readouts? We tested parts of the firmware in memory and used synthetic frames to model recording. **There are no camera recordings.**

See [working names for all 18 maps, selectors, drives and timing records](docs/readouts.md). Start with the [findings and camera test decisions](docs/experiments.md#current-findings). The [optical checker](docs/experiments.md#ordinary-camera-test) can examine a timing-chart movie from an unmodified camera.

| Target | Finding | Next measurement |
|---|---|---|
| Compressed 16∶9 at 24p | The largest admitted class is 1920×1080 at nominal 24p. A hypothetical 2560×1440 sensor window leaves only 39 rows on the slower branch. [48i offers no resolution gain](docs/experiments.md#decision-on-48i) and is closed. | Establish window timing upstream of the ISP and native detail at the output. |
| Native UHD at 24p | A 3840×2160 window on maps 10 and 11 still produces Full HD buffer sizes. Even 2160 rows take about 60.8 ms at the current line time. | Find a wide readout below 19.29 µs per line and verify the complete encoder configuration. |
| 1200×800 RAW | The ordinary 24p transition replaces maps 4 and 16 with map 3. Retaining the earlier selector in test RAM preserves 2000×800 in both messages. The selected 12-bit output needs 34.56 MB/s. | Compare all four edges with a fixed-view still DNG if either map survives on camera. |
| 1080×1080 RAW | Crop map 3 at (460, 22) before movie margins. Eight independent buffers preserved 2880 synthetic frames through 250 ms stalls every 5 s at 45.6 MB/s. | Measure exposure cadence, copy time, slot release and available memory. |
| 16∶9 RAW | At exact 24 Hz, **1440×810** and the square each need 41.9904 MB/s. Both pass the reserved 12-bit model. **1632×918** requires the full assumed card speed. | Measure sustained writes, pauses and copy time. |

The [24 Hz crop limits](docs/experiments.md#square-and-widescreen-limits) use the existing map 3 and eight output buffers. With a 20% reserve on the assumed 57 MB/s writer, resizing the buffers gives a modelled ceiling of 1096×1096 or 1440×810. Keep 1080×1080 for the square trial. The [two-minute test](docs/experiments.md#exposure-driven-square-recording) checks overlapping groups of 1440 arrivals. Writes can still be pending at a minute boundary.

The movie fields request 24000/1001. Changing the target to 24/1 and the base to 2959 lines in test memory preserves all 2880 synthetic arrivals but gives [1439 to 1441 exposures per sliding minute](docs/experiments.md#complete-60-s-intervals). The [highest accepted still selection](docs/experiments.md#sensor-selection-and-storage) is 14 bits. The [early still request](docs/experiments.md#order-of-the-two-drive-requests) is superseded on all ten tested view routes. The ordinary Live View format carries 12 bits. Sensor precision remains unmeasured.

**Power and heat.** The [on-demand recorder](docs/experiments.md#recording-on-demand) leaves ordinary preview alone in the host model. After a press it waits for the existing mode change. The faster 1200×800 copy preserves every tested byte. The standard 24p map 3 copy remains unchanged. Neither camera power nor thermal duration has been measured. The [later still event](docs/experiments.md#two-transfer-banks-and-the-later-still-event) can report success twice without any new pixels.

**Stop and restart.** The [two-clip replay](docs/experiments.md#stop-close-and-a-second-clip) settles the mode fields in the same RAM context. In a separate [early return](docs/experiments.md#return-during-start), a supplied late reply and movie event can activate recording while the selector still indicates ordinary view. The normal stop notification also occurs when the lower close call fails or never runs. There is no deployable recorder, measured failure rate or evidence of safe recovery.

## Continue with Codex

Open the same working tree, including the new evidence and tests. Paste this prompt into Codex.

```text
Continue the offline GR IIIx 1.71 study without relying on chat memory.
Read AGENTS.md, README.md, docs/readouts.md, docs/experiments.md and
docs/CODEX_PROMPT.md. Check git status and preserve all work including
untracked files. Read docs/review.md and follow the brief's next offline test.
Keep ordinary preview until a record press. Reuse existing paths, preserve
all factory protections and test each optimisation. Prioritise stop, close,
power and safety review. Defer continuous 14-bit, exact 24 Hz RAW and
higher resolutions until requested. The 48i resolution study is closed.
Keep local/ private, use RAM only for firmware experiments and never flash
or publish. Record results and counterexamples in docs/experiments.md.
Run the relevant checks and report in Traditional Chinese, separating
firmware replay, host simulation and actual camera evidence.
At about 1% of the five-hour quota remaining, save a checkpoint and
give me a self-contained continuation prompt.
```

## Reproduce the results

Use Python 3.10 or later from the repository root. On Windows, substitute `py -3` for `python3`. With the [saved evidence](evidence/) alone you can inspect the results, change the assumed card speed and test both models.

```sh
python3 run.py
python3 run.py csv --card 50
python3 run.py limits --card 57
python3 -m grlab.continuity
python3 -m grlab.demand --bench
python3 -m grlab.load --bench
python3 -m grlab.capacity --card 57
python3 -m unittest discover -s tests -p test_limits.py
python3 -m unittest discover -s tests -p test_feasibility.py
python3 -m unittest discover -s tests -p test_stream.py
```

The commands above work without camera firmware. The following commands document the original research environment. Only run firmware-dependent tests if you have the necessary rights for that specific use. They expect `gr3x_v171.zip` and `gr4_v121.zip` in `local/inputs/`. The integrity check also needs three synthetic DNG sequences in `local/samples/`. These files are excluded from the public repository. Keep `local/` private.

```sh
python3 run.py check
python3 run.py replay
python3 run.py recording
python3 run.py pipeline
python3 run.py scan
python3 run.py sensor
python3 run.py drive-order
python3 run.py still-event
python3 run.py standby
python3 run.py restart
python3 run.py contents
python3 run.py lifecycle
python3 run.py cancel
python3 run.py pool
python3 run.py recorder
python3 -m unittest discover -s tests -v
```

[Experiments and controls](docs/experiments.md) · [24p transition](evidence/recording.json) · [12-bit limits](evidence/limits.json) · [Optical test](docs/experiments.md#next-camera-measurement)

[Movie and Bayer results](evidence/routes.json) · [Card stalls](evidence/stream.csv) · [Sources and licence](NOTICE)
