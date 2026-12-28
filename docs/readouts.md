# GR IIIx 1.71 readout names

These are working names for this study. Keep the numeric IDs in traces. Ricoh's own option strings appear in capitals below. An active size describes fields in a descriptor. It cannot establish optical coverage, physical sampling or the number of independent bits.

**Ordinary preview** uses selector 6 → map 4, drive 12 and sync 11 at unit zoom. **24p movie** uses selector 1 → map 3, drive 8 and sync 6. The proposed 1080×1080 RAW output is a crop of map 3 before movie margins. There is no square sensor mode in this result.

## Map, selector, drive and sync

A **map** describes a buffer and its active region. A **selector** chooses a route. **Drive** identifies a sensor preset request. **Sync** identifies a timing record. These numbers belong to different tables. For instance, selector 10 chooses map 1 and selector 29 chooses map 10.

Each entry in the fourth column is **selector / drive / sync**. An × marks a drive assertion. A ? marks the unknown sync branch. The last column rates the proposed role, with **high** for a replayed selection, **medium** for independent supporting fields or related paths and **low** for a geometry-based guess. None rates camera performance.

| Map | Working name | Active fields | Selector / drive / sync | Likely use and confidence |
|---:|---|---|---|---|
| 0 | Wide strip A | 2360×800 | 9/3/14, 14/3/14 | Low. Possible inspection window like 1. |
| 1 | Magnified movie view | 2360×800 | 10/3/14 | High. Movie zoom field 2048. |
| 2 | Tall preview | 2000×1334 | 11/8/12, 21/8/?, 34/8/38 | Medium. Near 3∶2 with nominal pitch 3×3. |
| 3 | Standard movie | 2000×1126 | 1/8/6, 2/8/7, 4/8/9, 35/8/38 | High. Ordinary 24p and 30p use 1 and 2. |
| 4 | Ordinary preview | 2000×800 | 6/12/11, 22/12/?, 38/12/38 | High. Still Live View uses 6. Fixed choice 5 uses 38. |
| 5 | Fast movie | 2000×676 | 3/12/8, 5/12/10, 39/12/38 | High. The 60p control uses 3. |
| 6 | Fast strip A | 2000×572 | 18/14/17, 40/14/38 | Medium. About 10 ms on 18. UI purpose unknown. |
| 7 | Short strip | 2000×444 | 42/16/38 | Low. A reduced-height inspection path is plausible. |
| 8 | Fast strip B | 2000×266 | 20/17/19, 44/17/38 | Medium. About 5 ms on 20. UI purpose unknown. |
| 9 | Narrow strip | 2000×232 | 45/18/38 | Low. High vertical spacing, purpose unknown. |
| 10 | Wide field A | 6000×4000 | 29/3/22 | High. Fixed value 0, origin fields (68, 40). |
| 11 | Wide field B | 6000×4000 | 30/3/22 | High. Fixed value 17, origin fields (68, 28). |
| 12 | Half-height wide field | 6000×2000 | 31/4/23 | Medium. Nominal pitch 1×2. Still-view choice 1. |
| 13 | Thin strip | 2000×62 | 28/×/?, 46/15/38 | Low. Possibly a diagnostic region. |
| 14 | Tall preview variant | 2000×1334 | 7/6/13, 12/8/13, 16/6/15, 26/×/?, 32/6/38 | Medium. Like 2 with a different descriptor height and drive choices. |
| 15 | Zoomed movie view | 2000×1126 | 8/6/13, 33/6/38 | High. Movie zoom field 257 selects 8. |
| 16 | Alternate preview | 2000×800 | 17/10/16, 27/×/?, 36/10/38 | High. Fixed choice 4 uses 36. Same fields as 4, different drive. |
| 17 | Short movie variant | 2000×676 | 37/10/38 | Low. Same active size as 5. A stock recording route is unknown. |

[Geometry and dispatch](../evidence/baseline.json) · [All 38 selectors](../evidence/standby.json) · [Zoom and clock controls](../evidence/routes.json) · [Still-view choices](../evidence/sensor.json)

Reproduce with `python3 run.py standby`. The drive hand-off uses event +12 equal to 32. The [earlier sweep](../evidence/scan.json) varies this across six inputs. The sync getter runs separately with both clock flags. An entry can therefore have a drive and no sync. Selectors 13, 15, 19, 23, 24, 25, 41 and 43 have no map in the tested dispatch. A map lookup alone cannot certify a usable route. The movie guard also rejects selectors 22, 17 and 27 on the two 800-row maps.

## Drive names

| Drive | Working name | Evidence and limit |
|---|---|---|
| 1 | Still 14 request | CIS code 0. Timing lookup 20, action 1 vertical record 1. Continuous samples unproven. |
| 2 | Still 13 request | CIS code 1. Lookup 21, action 1 record 2. |
| 3 | Still 12 and wide view | CIS code 2. Lookup 22, action 1 record 3. Also used for maps 0, 1, 10 and 11. |
| 4 | Half-height wide | Map 12. |
| 6 | Tall and zoomed view | Maps 14 and 15. Map 14 also accepts drive 8. |
| 8 | Standard movie and tall preview | Maps 2, 3 and 14. Includes ordinary 24p. |
| 10 | Alternate preview family | Maps 16 and 17. |
| 12 | Ordinary preview and fast movie | Maps 4 and 5. |
| 14, 15, 16, 17, 18 | Reduced-height presets | Maps 6, 13, 7, 8 and 9 respectively. Drive 14 does not specify 14 bits. |

The first three names come from the [still selector](experiments.md#sensor-selection-and-storage). The others summarise the observed routes above. No role is assigned to missing IDs. The [two drive requests](experiments.md#order-of-the-two-drive-requests) show why the first request can be superseded. Sync 38 recurs across many geometries. Its presence cannot identify the map.

## Other fields used in this study

| Field | Working name | What the replay establishes |
|---|---|---|
| Format 5 | Packed pair | Three bytes for two 12-bit values. The histogram shifts each value left by two. |
| Format 6 | Unsupported word control | Two bytes per sample in the size routine. Both tested consumers reject it. |
| Format 8 | Still word | Two bytes per sample. The histogram masks the upper two bits. |
| Option 17 | `ENABLE_ROLLING_STILL` | Can set parameter +2 with context +83 clear. The name does not imply a repeated exposure. |
| 49, 73 | `LV_MODE`, `DEBUG_MOVIE` | Separate fixed view and movie selection overrides. |
| 79, 64 | `ENABLE_LIVEVIEW_BAYER`, `CAPTURE_ALL_PIXEL` | The first alone requests active pitched rows. The second can restore the longer request. |
| 118, 129 | `ENABLE_SELECT_CIS_BIT`, `CAPTURE_VIEW_BAYER_ON_STILL_MODE` | Still depth choice and use of a view object in still setup. |
| Still context +83 | View branch | With the flag set a view request replaces the initial still drive. |
| Still state +2411 | Setup skip | Can suppress a new drive request while leaving a timing lookup. |
| Movie context +1832 | Pending commands | Masks 1, 2 and 64 request entry, return and recording. The event loop clears 0x200 on settling. The stop replies set 0x80 and 0x100 independently. |
| Movie context +1888 | Mode change in progress | Halfword 1 → 2 → 0 across two visits to the [event loop tail](experiments.md#stop-close-and-a-second-clip). No time unit is inferred. |
| Media +4596 | Service signals | Masks 524288, 2 and 32 correspond to replies 0x74002, 0x10002 and 0x1000c on the bound route. The first mask also accepts 0x72004. Check the sender, clip and status separately. |
| Event +1334 | Movie event | A separate input to the configuration gate. |
| Input slot | Borrowed Bayer buffer | Four rotating bindings. Reuse can give the same pointer and slot number. |
| Output buffer | Private recording copy | Eight buffers in the host model. The camera's available RAM is unknown. |

See the [sample controls](experiments.md#testing-14-bit-samples), [24p handshake](experiments.md#live-view-to-24p-recording) and [slot counterexamples](experiments.md#held-slot-and-diagnostic-output).
