# RICOH GRIIIx CINEMATIC!

**Independent, unofficial research on the Ricoh GR IIIx 1.71.** This project has no affiliation with or endorsement from Ricoh or Ricoh Imaging. It provides offline experiments, synthetic tests and results. It includes no firmware image, installer or camera update.

> [!WARNING]
> **Do not flash or install anything from this project on a camera.** Ricoh's [GR IIIx](https://www.ricoh-imaging.co.jp/english/support/digital/gr3x_s.html) and [GR IV](https://www.ricoh-imaging.co.jp/english/support/digital/gr4_s.html) firmware terms prohibit modification and reverse engineering. The [project licence](LICENSE) grants no rights to Ricoh firmware or trademarks. Read the [disclaimer](DISCLAIMER.md) and [third-party notices](NOTICE) before using the code.

**Licence.** The authors reserve their rights in the original research and code. The two upstream projects retain their [MIT terms](NOTICE). See [LICENSE](LICENSE) for the scope of each.

## UHD and Bayer RAW

Can the GR IIIx with built-in ND record native UHD or 24p Bayer RAW using its existing readouts? We tested parts of the firmware in memory and used synthetic frames to model recording. **There are no camera recordings.**

| Target | Finding | Next measurement |
|---|---|---|
| Native UHD at 24p | Maps 10 and 11 can supply a central 3840×2160 window geometrically. A separate driver test matches the GR IV UHD index 13. Even 2160 rows take about 60.8 ms at the current line time. | Find a wide readout below 19.29 µs per line and verify the complete encoder configuration. |
| 1200×800 RAW | The ordinary 24p transition replaces maps 4 and 16 with map 3. Retaining the earlier selector in test RAM preserves 2000×800 in both messages. The selected 12-bit output needs 34.56 MB/s. | Compare all four edges with a fixed-view still DNG if either map survives on camera. |
| 1080×1080 RAW | First candidate on map 3. Crop at (460, 22) before the movie margins reduce the source to 1800×1014. | Check independent exposures, Bayer access and slot release. |
| 16∶9 RAW | At exact 24 Hz, **1440×810** and the square each need 41.9904 MB/s. Both pass the reserved 12-bit model. **1632×918** requires the full assumed card speed. | Measure sustained writes, pauses and copy time. |

The 60 s model assumes a 57 MB/s writer, a 20% reserve, 100 ms pauses every two seconds and four independent copies. It needs **1440 distinct exposures**. The 24p movie fields say 24000/1001. A slower source can repeat frames even when every write succeeds. The default still setup matches the 14-bit selection. Live View retains a 12-bit layout and the sensor precision remains unmeasured.

## Reproduce the results

Use Python 3.10 or later from the repository root. On Windows, substitute `py -3` for `python3`. With the [saved evidence](evidence/) alone you can inspect the results, change the assumed card speed and test both models.

```sh
python3 run.py
python3 run.py csv --card 50
python3 run.py limits --card 57
python3 -m unittest discover -s tests -p test_limits.py
python3 -m unittest discover -s tests -p test_feasibility.py
python3 -m unittest discover -s tests -p test_stream.py
```

The commands above work without camera firmware. The following commands document the original research environment. Only run firmware-dependent tests if you have the necessary rights for that specific use. They expect `gr3x_v171.zip` and `gr4_v121.zip` in `local/inputs/`. The integrity check also needs three synthetic DNG sequences in `local/samples/`. These files are excluded from the public repository. Keep `local/` private.

```sh
python3 run.py check
python3 run.py replay
python3 run.py recording
python3 -m unittest discover -s tests -v
```

[Experiments and controls](docs/experiments.md) · [24p transition](evidence/recording.json) · [12-bit limits](evidence/limits.json) · [Optical test](docs/experiments.md#next-camera-measurement)

[Movie and Bayer results](evidence/routes.json) · [Card stalls](evidence/stream.csv) · [Sources and licence](NOTICE)
