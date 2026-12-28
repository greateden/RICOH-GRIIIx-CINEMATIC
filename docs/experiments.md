# Experiment index

[Overview](../README.md) · [Readout names and ID tables](readouts.md) · [Research brief](CODEX_PROMPT.md) · [Earlier work and sources](baseline.md) · [Baseline](../evidence/baseline.json)

## Current findings

**Camera status, 28 December 2026.** [NO-GO for modified-camera tests](review.md). No IIIx footage, original still or device trace was available. The present priority is [failure handling through the second press](#delays-cancellation-and-failure-at-stop). Keep continuous 14-bit, exact 24 Hz RAW and higher resolutions on hold. The earlier measurement plans below are conditional. Only observations from ordinary stock operation are in scope.

| Question | Strongest evidence | Decision |
|---|---|---|
| What can be tested now? | The ordinary [24p transition](#live-view-to-24p-recording) requests 1920×1080 at 24000/1001. The final source is 1800×1014 with the replayed margins. | Test cadence, field of view and resolved detail on original footage. Exact 24 Hz and native Full HD detail are open. |
| Can compressed 16∶9 go higher? | [Size and field trials](#compressed-video-and-field-timing) identify a 3072×1728 grid. Neither 3K nor UHD fits the current wide line time. | Look for a real sensor window at 2560×1440 or below. Stop if shortening the window leaves the sensor period unchanged. |
| Does 48i beat 24p? | Both have the same optimistic 2624×1476 ceiling. Each 48i field contains only 738 rows at that size. | [Close the interlaced route](#decision-on-48i). Continue with 24p. |
| Can the extra recorder sleep in ordinary view? | [Mode and host tests](#recording-on-demand) accept a delayed start and reject a direct recording command. Idle host submissions are zero. | Reuse the existing mode transition. Require independent close evidence and an explicit new press. |
| Is it safe to start a second clip? | [Two requests](#stop-close-and-a-second-clip) agree in the same RAM context. The final callback survives a failed close. | No on-camera use. See the [code and evidence review](review.md). |
| Will it run cooler? | [Host timing](#work-per-record-and-camera-temperature) improves for 1200×800. The 1080×1080 path is unchanged. | Measure the camera separately. No temperature or battery saving is established. |
| Can Live View retain 14 bits? | The [in-place setter](#order-of-the-two-drive-requests) reaches drive 1 with format 8. All ten view choices replace that request before the first observed wait. No completed exposure was established. | The [later still event](#two-transfer-banks-and-the-later-still-event) can return success twice without new input. Require independent exposures. |
| Does map 3 give exactly 1440 exposures per minute? | [Complete 60 s intervals](#complete-60-s-intervals) contain 1439 to 1441 simulated exposures at 2959 lines. The writer preserves all 2880 arrivals. | Keep the 1080×1080 writer trial. The clock fails the strict count even with no drops. |
| What fits the writer? | At 45.6 MB/s the [12-bit model](#square-and-widescreen-limits) reaches 1096×1096 or 1440×810 with resized buffers. | Keep 1080×1080 on the original simulated memory budget. Measure stalls and available memory before increasing it. |
| Which RAW test comes first? | [Format 5 trials](#testing-14-bit-samples) cover 1200×800 on 4 and 16 then 1080×1080 on 3. The ordinary transition replaces both earlier maps. | Check retention once. If only 3 survives, prioritise the square with [exposure-driven copying](#exposure-driven-square-recording). |

The [12-bit 16∶9 RAW limit](#largest-uncompressed-widescreen-crop-at-exact-24-hz) is a separate card model. Codec dimensions, readout limits and sustainable uncompressed writes answer different questions. Use the [continuation brief](CODEX_PROMPT.md) to pick the next experiment.

## Reproduction

Use Python 3.10+ from the repository root. No network or device is needed. The follow-up used Python 3.12.4. The optional pixel and movie tests use NumPy and local FFmpeg with libx264 and ffprobe. All rates are decimal MB/s. Use fresh names for any saved output.

```sh
git status --short
python3 run.py check
python3 run.py replay
python3 run.py routes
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
python3 -m grlab.demand --bench
python3 -m grlab.load --bench
python3 run.py recorder
python3 run.py recorder --pixels
python3 -m grlab.capacity --card 57
python3 run.py limits --card 57
python3 -m grlab.continuity
python3 run.py stream
python3 run.py stream --trace 64
python3 -m unittest discover -s tests -v
```

`check` verifies the two original ZIP members, the exact frame lists, lengths and concatenated hashes of three synthetic clips and the [nine storage budgets](../evidence/targets.csv). `replay` compares the original in-memory experiments field by field. The integration tests separately compare `routes` and `stream` with the new evidence. The interpreter executes selected integer instructions inside declared ranges. Its objects, service returns and event flags are synthetic. No RTOS scheduler, sensor, ISP, card or codec runs.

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

The test supplies type-4 events, replies `0x4010029`, `0x4010022` and `0x4010024`, event byte +1334 and readiness flags. Without the first reply or the movie event, neither configuration goes out. The two sends `0x4b441002` and `0x4b441003` agree and the request clears. The last reply uses argument 1, which skips the timing controller at the later gate. Display, focus, timing services and real queue calls are omitted. Standard and GR-Log v2 match on the ordinary route.

| Initial selector → map | After the ordinary request | If only the proposal is replaced with the initial selector | Source after movie margins in that control |
|---|---|---|---|
| 6 or 38 → 4 | 1 → 3 | 2000×800 | 1800×720 |
| 36 → 16 | 1 → 3 | 2000×800 | 1800×720 |
| 29 or 30 → 10 or 11 | 1 → 3 | 6000×4000 | 5400×3600 |

These overrides test whether later configuration rejects the earlier selector. They establish no stock way to retain it. The guard at `0x5344c560` rejects selector 22 on map 4 and 17 and 27 on map 16. Of 256 values for `DEBUG_MOVIE`, only 0, 1 and 2 return normally, selecting 3, 2 and 1. The apparent fallback to 6 follows a failed assertion.

The earlier setup probe stops at `0x534411d8`. The longer replay reaches `0x534411f0`, where context +32768 +3720 supplies configuration byte 30. With this flag set, `0x534fbfdc` removes 100 columns and 56 rows per side from map 3. The resulting **1800×1014** source cannot provide an unscaled 1080-row square. The RAW candidate uses the earlier Bayer descriptor. All these recording setups still request 1920×1080 at 24000/1001.

### Recording on demand

[Mode replay](../grlab/standby.py) · [Selector and return results](../evidence/standby.json) · [Controls](../tests/test_standby.py) · [Working names](readouts.md)

**Firmware replay.** Run `python3 run.py standby`. At unit zoom the ordinary preview uses selector 6 on map 4. The two fixed controls give 38 on map 4 and 36 on map 16. In all three cases 24 supplied idle type-4 events emitted no movie configuration. A direct recording command (`0x190006`) was rejected in ordinary view and again immediately after the mode request (`0x190003`). A shortcut that skips the mode change loses the request.

On a fresh context the [ordinary transition](#live-view-to-24p-recording) reaches selector 1 on map 3 and both messages. Command `0x190004` then fails while context +1888 is 1. **Only after supplying** a clear field and a non-movie event does the return command succeed. It sets mask 2 at +1832. At `0x53446284` the non-movie selection proposes the starting selector. The existing pending-change consumer and map lookup restore the original pair, clear the movie byte and reject a direct record request again. The probe omits floating-point zoom bookkeeping and supplies no display callback.

**Counterexample.** The restored map coexists with mask `0x200` at +1832 and +1888 equal to 1. Restoring a selector cannot certify encoder stop, file close or restart readiness. The probe neither identifies a physical key handler nor changes the camera. This earlier test is the manual-clear control for the [longer replay](#stop-close-and-a-second-clip). Keep both configuration messages until their independent side effects are known.

**Host simulation.** [Session](../grlab/demand.py) · [Workload](../evidence/demand.json) · [Fault tests](../tests/test_demand.py). Run `python3 -m grlab.demand` with NumPy. The proposed user action is a single press from normal view. Only a matching ready event after that press allocates the recorder. A stop or warning rejects new frames immediately. On normal stop accepted copies wait for write-ready events. A warning instead blocks the session, including further writes. Each permits one attempt. No busy retry runs during a stall. After draining, a separate confirmation of safe ordinary view is required. Cancellation, stale replies, a second press, a wrong selector/map pair, short writes, a lost lease and a writer error have explicit tests. No automatic restart or override of a device stop is permitted.

Compare 60 s of idle time with a hypothetical extra recorder saving at 24 Hz throughout. Then feed 2880 synthetic events under the [eight-buffer model](#exposure-driven-square-recording), including ±1.5 ms jitter, 8 ms copies, 10 ms leases and 250 ms stalls every 5 s at 45.6 MB/s. Input ownership is assumed. The test uses blank buffers and checks sequence, timestamp and CRC. The moving chart and row order have [separate tests](#testing-14-bit-samples).

| Input and crop | Extra pool avoided in idle, bytes | Hypothetical output avoided per idle minute, bytes | Pending just after last arrival | Verified after drain |
|---|---:|---:|---:|---:|
| 4 or 16, 1200×800 | 11,534,336 | 2,076,180,480 | 1 | 2880 each |
| 3, 1080×1080 | 14,024,704 | 2,524,446,720 | 2 | 2880 |

All three host runs made zero idle submissions. The byte figures include record padding and exclude ordinary display, sensor, ISP and firmware activity. No savings apply to an existing preview that already skips the extra work. The smaller crop assumes retention of map 4 or 16, which the ordinary movie transition fails. A delayed start may increase key-to-first-exposure latency. Measure it and retain the first genuine exposure after readiness.

### Stop, close and a second clip

[Replay](../grlab/restart.py) · [Stop service](../grlab/finish.py) · [Close decision](../grlab/contents.py) · [Two clips](../evidence/restart-bound.json) · [Close controls](../evidence/contents-bound.json) · [Tests](../tests/test_restart.py)

**Firmware fragments, 28 December 2026.** Run `python3 run.py restart` and `python3 run.py contents`. Each pair shares a Live View context, movie service and synthetic RAM. The ordinary 6/4 pair, the 38/4 and 36/16 controls and a separate GR-Log v2 run each reached selector 1 on map 3 twice. Both requests matched the earlier configuration and both returned to their starting selector and map. The test never clears +1888 or +1832 by hand. It does supply events, per-clip controller state, slot and queue conditions, object bindings, file identifiers 17 and 18 and lower service returns. It executes neither a physical button nor an encoder.

| Stage | Replayed behaviour | Supplied or omitted |
|---|---|---|
| Mode change | `0x5344947c` stores 1 at +1888. `0x534494b0` sets mask 0x200 at +1832. The loop prologue at `0x5344d0c8` prepares the pointer and zero register. At `0x5344d440…474` a halfword shift gives 2. On the next visit the code tests bit 1, writes zero and clears just 0x200. Each direction gives (1, 512) → (2, 512) → (0, 0). | Two loop visits, with the intervening batch omitted. No inference of two frames or a fixed delay. Display callbacks are observed only. |
| Start | Keep both `0x4b441002` and `0x4b441003`. Rate code 4 gives group size 12 via `0x5366dcb0`. With `0x4010024` argument 0, the active branch reaches `0x4010008`, the timing call and `0x4bc41001`. | Movie event, readiness and reply supplied. The earlier argument 1 is a control. Injected again on an active context it sets both stop bits at the next tick. |
| Stop | The state-1 branch at `0x5323c410` enters `0x532379b4`, sets state 2 and sends `0x42410806`. The fragment at `0x5343a2bc` builds `0x4b441004` with a zero argument byte. `0x53500260` reaches `0x534f6f60`, setting mask 1 at service +1447. | Controller state at +2176, singleton lookups and queue delivery supplied. No mapping to a physical key established. |
| Drain | Only the last of two submissions at positions 10 and 11 carries the end flag. The group emits `0x30a1006`. At `0x534fbe14` the output branch signals mask 1 at service +108. Any of +1252 non-zero, +1448 unequal to +1456 or +1658 non-zero sends it back to a delay call with argument 64. | Positions, slot and completed output count 12 supplied. No delay units assumed. No shortcut around these three checks. |
| First reply | `0x30a1002 → 0x2c480802 → 0x4010026` sets 0x80. Four further ticks alone do not end the active state. | Listener delivery supplied between message translations at `0x53500618` and `0x5343cf0c`. |
| Media | `0x534fc97c` prepares command `0x800008`. At media +4568 clear, replies `0x74002`, `0x10002` and `0x1000c` signal masks 524288, 2 and 32 at media +4596. Reply `0x80000a` signals 262144 at service +108, matching the wait at `0x534fcb44`. | Three dispatch branches produce the statuses from supplied lower conditions. Withholding each of the four signals stops the harness at its wait. This does not measure a real timeout. |
| Return | With the service list empty, `0x30a1007 → 0x2c480806 → 0x4010027` adds 0x100. Both bits clear on the branch to `0x4010009`. Request `0x190004` sets mask 2, restores the previous selector and reaches the settling sequence above. A direct recording command fails again. | Empty list, non-movie event and callback delivery supplied. No display, card or RTOS ran. |

**Binding and first reply.** With supplied singleton children, the stores at `0x536974a0` and `0x536974d0` bind media +2456 and +2472. The latter service sends command 3 via `0x5361bb18` and dispatches via `0x5361dc18`. Given the lower method +36 result, the listener sees `0x74002`. The earlier [two clips](../evidence/restart.json) and [close controls](../evidence/contents.json) used an injected `0x72004`. Both codes signal 524288. Replacing that code alone reconciles the saved two-clip reports. A wait mask cannot identify the producer.

**Close and information replies.** With volume 1 supplied, the +2456 router methods at `0x5359d9e8` and `0x5359dd90` select a child initialised using `0x535a6c88`. The close request at `0x535a4c1c` carries command 3, listener media +4 and descriptor media +584. Queue handler `0x535a8998` selects `0x535a9690` for close and `0x535a7b54` for command 14. The initial status is 1. Through `0x535bc6a8`, close tests a supplied lower return at `0x535b552c`. Success decrements the synthetic manager count and clears the status at `0x535a9838`. Information availability is supplied separately. The dispatcher passes both resulting statuses to the listener via `0x53698808`.

| Input to the close probe | Lower call reached | Manager count from 1 | Status at reply +4 | Return from `0x53699ebc` | Stop observer |
|---|---|---:|---:|---:|---|
| Lower call returns 1 | Yes | 0 | 0 | 1 | 0x4010009 |
| Lower call returns 0 | Yes | 1 | 1 | 0 | 0x4010009 |
| Service flags unavailable | No | 1 | 1 | 0 | 0x4010009 |

**Counterexamples.** `0x5369c3d4` replaces the inner return before the next call. A supplied alternative dispatch byte of 1 at media +4568 reaches the same final observer without these three inner waits. A return request can be accepted while active. A last reply alone leaves 0x100 set. Reversing the pair or injecting a stale pair can also reach the final callback without draining. Neither a selector nor these callbacks certify closure. Status zero cannot prove that bytes reached the card. Catalogue work, device methods, locks, allocation, queue lifetimes and parts of the metadata path were omitted.

### Delays, cancellation and failure at stop

[RAM probe](../grlab/lifecycle.py) · [Saved cases](../evidence/lifecycle.json) · [Replay checks](../tests/test_restart.py) · [Host files and faults](../tests/test_lifecycle.py)

**Start.** Run `python3 run.py lifecycle`. At each of five gates, supply 12 extra type-4 updates while withholding the next input. The gates precede the start reply, movie event, configuration reply, readiness and active reply. There was no premature send or active byte during a pause. In five separate repetitions, request return (`0x190004`) at one of the gates. Each request was accepted with +1832 equal to 0x42. If the remaining start inputs arrive before the pending return is serviced, both configurations still go out. All five runs and the control reach `0x4010008`, the timing call and `0x4bc41001`. Mask 2 remains in the five runs. Acceptance cannot acknowledge cancellation. The schedule is imposed. No physical race or timeout has been measured.

**Stop.** Start with 1 through 12 submissions left in the group. Supply the initial position and slot once per case. The replay advances the position and marks only the final submission. With 7 through 12 left, the path also calls `0x534fdf6c` at position 5. Supplying 0 or 1 as its return with all its side effects omitted leaves the observed group end unchanged. Do not remove this helper. With completed count 12 supplied, all 12 cases signal mask 1. Cross the three drain conditions at service +1252, +1448 versus +1456 and +1658. All seven non-empty combinations re-signal and request a delay of 64, in unknown units. Progress resumes after the harness withdraws the injected conditions. This says nothing about whether a real backlog clears.

**Allocation control.** Replay the helper prefix separately. `0x536b2880` selects 2 and `0x536af4f0` dispatches via method +8. Supply the slot at `0x5536ca90` and stop at a synthetic method. Its return address is the caller's continuation. Injecting zero for the 12-byte request produces a rejected store to 0 at `0x534ffdd0`. Supplying exactly 12 bytes and injecting zero for the next 108-byte request produces a rejected store to 0x10 at `0x536ba6e8`. The [pool replay](#allocation-and-release) moves the injection point down to the service boundary. A later constructor needs additional state. No inferred later allocation is counted.

**Service replies.** Clone one active stop state for each of 16 combinations of four supplied inputs. In order, the three zero-status conditions were first acceptance, service available and close accepted, then service available and information available. Only the middle condition predicts the inner return. All 16 reach `0x4010009`. Given separate positive empty-output and ordinary-view controls, the host admits the next press only for the one all-success combination. The 15 other cases are counterexamples to the notification as a success test. The enumeration gives no failure frequency.

**Host files.** Run `python3 -m unittest discover -s tests -p test_lifecycle.py -v`. Start two clips per route in a single session, first 1200×800 at 38/4 and 36/16 as explicit retention controls, then 1080×1080 at 1/3. The default session requires 1/3 and uses synthetic timestamps at 24000/1001. Each clip reuses one tagged input immediately after each callback. Write two records, queue eight, write 113 bytes of the head, stop and alternate stalled and successful events. All six temporary files passed host flush, `fsync`, close, reopen, exact length, record order, counters, timing, checksum and pixel-tag checks. Two separate presses were required. The six service notices and safe ordinary view were supplied. No camera file or card controller participated.

**Failure controls.** The earlier model accepted a complete notice sequence with 1,441,792 bytes still unwritten. A warning during allocation could be lost when the pool was published. An incomplete acquisition could also return to view after draining a valid prefix. A final frame arriving inside a write callback could be lost without a later counter gap. Tests now block these outcomes. They also inject missing, duplicate and reordered messages, external deadline expiry, allocation failure, lost ownership, a full ring, read-only storage, `ENOSPC`, `EIO`, timeout and interruption. Write errors occur before transfer and with one byte left. Failed flush and close are supplied results. Truncation, surplus data, a damaged record and a different valid record of the right length fail the output check.

### Return during start

[Return probe](../grlab/cancel.py) · [36 schedules](../evidence/cancel.json) · [Replay and host controls](../tests/test_restart.py). Run `python3 run.py cancel`.

**Firmware fragments.** At each of the same five gates, process the accepted return immediately with a supplied non-movie event. Use the ordinary selector consumer and two visits to the mode-change loop tail. Without a manual reset, (+1888, +1832) follows (1, 576) → (2, 576) → (0, 64). All five snapshots have selector 6 on map 4, movie byte 0, pending selector byte 0 and active byte 0. The outstanding recording request survives. The last two snapshots also retain phase 1. Three additional type-4 updates produce no configuration.

**Controls.** From each snapshot, vary the missing input, movie event byte +1334 and a fresh mode request `0x190003`. At the movie-event gate the event itself is the only missing input. No case sends another record command `0x190006`. Supply outstanding replies in ordinary view, wait three further updates and observe at most four updates after the remaining inputs. Supply readiness once after the configuration phase changes. Stop at the first send or active notification.

| Gate at return | Supplied outstanding input with movie event | First response, with or without mode re-entry |
|---|---|---|
| Start reply | `0x4010029` | First configuration on update 1 |
| Movie event | Event only | First configuration on update 1 |
| Configuration reply | `0x4010022` and subsequent readiness | Second configuration on update 3 |
| Ready | Readiness | Second configuration on update 1 |
| Active reply | `0x4010024` with argument 0 | Active on update 1, then `0x4010008`, timing and `0x4bc41001` |

The 26 schedules lacking the movie event or a requisite input made no observed progress to a send or activation in that window. The other ten advanced. In the last row **without** re-entry, the observed selector/map remain 6/4, movie byte 0, change 0 and command flags 0, yet active, phase and the supplied movie event are all 1. This falsifies a restart check based only on the earlier selector and flags. It does not establish that the event source can produce this combination on a camera. Queue order and the actual cancellation acknowledgement remain open.

**Host response.** All 36 final states deny a new press even with a supplied positive cancellation reply and safety decision. Require explicit zero values for active, phase, movie, pending selector and movie event as well as the normal selector, change and flags. An active clip after a confirmed finish or cancellation blocks the session. Missing fields never imply an idle state.

### Allocation and release

[Pool model](../grlab/pool.py) · [Registration and return cases](../evidence/pool.json) · [Checks](../tests/test_restart.py). Run `python3 run.py pool`.

**Firmware fragments.** Constructor `0x536b0738` and setup at `0x536b5820` give the same object. The descriptor passed to `0x530513a8` specifies 16,777,200 bytes. Starting with an empty slot, supplied creation results −1 and 0 leave it empty. Result 1 registers selector 2 via `0x536af500`, with alignment 8. This descriptor gives no free-space measurement or permission to allocate a recording ring. The other clients, concurrency, fragmentation and reserved memory are unknown.

**Allocation.** Method +8 resolves to `0x536afe18`. The two requests for 12 and 108 bytes reach `0x53051b64` with sizes 56 and 152. Under supplied success, two exact-size synthetic blocks fit the bookkeeping, payload and eight-byte trailer. The list links agree in both directions. Supply −1 or 1 separately at either lower request. Each non-zero result makes the method itself return zero. The calling helper then reaches the same rejected store as its corresponding null control. No RTOS call was executed. The conditions under which this service can return, block or stop the task remain unknown.

**Release.** Invoke method +12 at `0x536b0174` separately for both release orders. With the initial service check satisfied, the list unlocked and the trailer intact, the first call leaves one item and the second leaves none **before** the lower release at `0x53051f30`. Supplying 0 for the last release gives check argument 1. Both −1 and 1 give 0 with the same empty list. Stop before the failed check. A changed trailer byte instead reaches the diagnostic at `0x536af828` before unlinking. The comparison, trailer copy and clearing are modelled on synthetic blocks. No evidence ties either explicit release order to a completed recording. An empty list alone cannot prove reclamation. Never skip the diagnostic or retry an uncertain release.

### Idle and drain costs

[Comparison](../grlab/load.py) · [Storage and host timing](../evidence/load.json) · [Session tests](../tests/test_demand.py). Run `python3 -m grlab.load --bench`. The host session schedules no idle work. The earlier 1440 deliberately injected idle callbacks still make zero submissions. A press issues a host ticket. Only a matching ready event allocates eight buffers. A normal stop retires unused buffers and releases each remaining one after its final byte. A blocked write waits for the next external readiness event. The first experiment above rechecked 2880 records per input against the earlier saved workload.

Use four random slots, seed 171, two clips per case, six initial writes, a 113-byte partial head and stalls with either the modelled backlog or a full ring. Compare with the same writer retaining all eight buffers. Across 128 records the full records and drained tails agreed byte for byte. The 72 head and occupancy combinations cover wraparound and an empty ring.

| Map and crop | Queued at normal stop | Original buffer bytes | Retained at stop | After drain |
|---|---:|---:|---:|---:|
| 4 and 16, 1200×800 | 1 | 11,534,336 | 1,441,792 | 0 |
| 3, 1080×1080 | 2 | 14,024,704 | 3,506,176 | 0 |
| All three, full | 8 | Eight records | Eight records | 0 |

These are lengths of referenced byte arrays. Active peak capacity is unchanged. Allocator residency, memory traffic, energy and camera RAM are unmeasured. On the recorded arm64 host, four warm-ups and 40 starts per map gave median pool preparation times of 370, 393 and 508 µs in table order (4, 16, 3). First submissions took 450, 473 and 92 µs. The following eight per start took 454, 469 and 103 µs. The [raw results](../evidence/load.json) include p99. This excludes the shutter, mode change, card and display.

**Safety policy in the host model.** One event loop owns the session. Drain accepted records before accepting any completion. Require the current ticket and explicit success in order for `0x4010026`, `0x74002`, `0x10002`, `0x1000c`, `0x4010027` and `0x4010009`. Independently require confirmed output flush, close and a matching [readback](../grlab/spool.py). A cancelled start needs a positive cancellation reply. Both paths require a separate safe ordinary 6/4 view with zero change and command fields, then a fresh press. Tickets, deadlines and safety decisions have no verified camera source. A warning, ambiguous write, overlapping acquisition or invalid completion blocks the session. A capture gap can drain only the accepted prefix before blocking. A blocked session can retain up to eight incomplete records for diagnosis. There is no automatic retry or restart. Tests inject temperature, battery, card and device-stop notices in each of five states.

One external write-ready event permits one synchronous attempt. Zero, `None` and `InterruptedError` mean no progress under this contract. A `BlockingIOError` can report an accepted prefix. The borrowed view expires on return. Each accepted record adds its stored four-byte CRC to a rolling CRC32 with byte and record counts. No additional image copy or payload scan is needed on acquisition. Post-close verification does scan the complete output. This detects accidental differences but cannot establish file identity, authenticity or durable storage. The cost regressions use the previous synthetic 24/1 schedule and supply a matching receipt directly. Reopening actual host files is a separate test.

### Work per record and camera temperature

**Host benchmark.** `python3 -m grlab.demand --bench` alternates the previous and current [ring submissions](../grlab/spool.py) on an arm64 Mac with Python 3.12.4 and NumPy 2.2.6, seed 171, four input slots, eight output buffers, 24 warm-ups and 400 measured pairs per map. The timer includes slot checks, packing, header and CRC. It excludes comparison, display and card I/O. Each pair produced byte-identical records including the warm-ups.

| Map | Median CPU µs, previous → current | Wall time p99 µs, previous → current |
|---|---:|---:|
| 4 | 1000 → 438 | 1162.23 → 497.13 |
| 16 | 995 → 439 | 1073.10 → 484.26 |
| 3 | 85 → 85 | 117.84 → 117.60 |

For 1200×800 the old three-byte record copy spent much of its time stepping over triples. The new NumPy path assigns nine strided byte slices for each group of five pairs. It preserves the selected pairs 0, 2 and 4, makes no extra image and retains the CRC and generation checks. Multiple passes could cost more cache traffic on another processor. The existing map 3 direct row copy was left in place as a control. The [six format 5 replays](../evidence/format5.json) matched their previous fields, including both input layouts and 2880 records each. Keep the earlier, conservative copy budget until physical slot timing is available.

**28 December recheck.** With both copy methods on the revised ring, all 424 pairs per map agreed. In map order 4, 16 and 3 the CPU medians in µs were 1013 → 460, 1011 → 460 and 90 → 90. Wall p99 in µs was 1072 → 495, 1070 → 548 and 133 → 123. In the separate startup test, pool preparation medians were 318, 350 and 447 µs, with p99 of 490, 1096 and 811 µs. All deterministic fields matched the original three workloads and six drain cases. These host timings vary between runs and exclude post-close verification.

**Camera evidence.** There are no current, battery, temperature or thermal-stop measurements. The owner's report of high GR Kit consumption motivates an independent baseline. This checkout provides no measured GR Kit load. Ordinary selector 6 has a shorter initial period than selector 1, so even the direction of the change in total preview power is uncertain. Avoid inferring battery minutes or a longer thermal limit from host CPU time.

Use stock controls only. Compare equal periods of ordinary preview, movie standby and ordinary 24p recording, separately from any already available GR Kit logs. Keep battery condition, starting charge and temperature, ambient conditions, screen brightness, focus, stabilisation, card and scene matched. Alternate order and allow a return to the same starting conditions. Record elapsed time, charge change at the available resolution, key-to-first-picture delay, any warnings and the actual stop reason. Use measured energy per second and per verified picture only if instrumented data exists. A clip ending normally gives a lower bound on observed warning-free duration. A card, file or battery stop is not a thermal endpoint. End on a warning and respect the camera's shutdown and cooling rules. Do not deliberately induce overheating. Only comparable repeated measurements could establish a longer safe run.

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

### Recording clock feedback

[Timing replay](../grlab/cadence.py) · [Results under `timing`](../evidence/pipeline.json) · [Independent rational check](../tests/test_pipeline.py)

The fixed-period experiment above omits a feedback loop. The service at `0x534f722c` packages the rate fields at +1552 and +1548 with a 64-bit count at +1688. With readiness supplied, the replay follows `0x30a1008` → `0x2cc80807` → `0x4010025` to the movie context. It omits queueing. At the post-send decision `0x5344c760`, varying the argument to `0x4010024` from 1 to 0 reaches `0x53446cdc`. Neither the actual reply nor the event frequency has been measured.

For selector 1 the timing path through `0x5364d54c` and `0x5371fa08` produces two vertical counts of 900 and 2062 after adding one to each argument. The extension getter returns **two lines**. The controller compares accumulated lines with the rounded target. It can request a second count of 2062 or 2064. The replay translates the vector and 64-bit maths from `0x53446d88` through `0x53446e2c` in Python, runs the integer decision and assumes each accepted request takes effect on the next interval. Each count advances by one per simulated source period. A separate rational model checks the resulting errors including half-line ties.

| Rate and initial lines | 54 MHz, 760 clocks per line | 49.152 MHz, 692 clocks per line |
|---|---:|---:|
| 24000/1001, 2962 | +60.013 ms | +60.002 ms |
| 24/1 only, 2962 | +29.867 ms | +49.922 ms |
| 24/1, 2960 | +0.001 ms | +9.375 ms |
| 24/1, 2959 | +0.001 ms | +0.027 ms |

The entries are elapsed time minus 60 s after **1440 periods**. Only the first row uses the observed rate. The other rows are counterfactuals. Exact 24 Hz requires averages of 2960.526 and 2959.538 lines. **2959** is the only common integer base that puts both targets within the two-line adjustment range. The RAM test changes sync 6 before setup and supplies a separate 24/1 target. A call through the existing setter at `0x5371a0c0` changed only record 4 out of 39. No path to apply these changes on the camera has been established.

At 2959 the maximum absolute phase errors over 2880 periods were 21.481 and 27.588 µs. Reporting busy on every seventh event increased them to 35.556 and 48.177 µs. Feeding these four simulated clocks into the square writer below with a 1.5 ms copy lost no arrivals. All four drained by the aligned 60 and 120 s deadlines, though 936 of 1441 overlapping groups of 1440 arrivals still had a write pending at their own boundary. The [elapsed-time test](#complete-60-s-intervals) checks the actual count in a minute.

The integration test also replays the two intermittent-busy cases through the packed pixel writer. Both verify 2880 records with seven occupied at peak. If every change is blocked from startup, the 2 ms source tolerance fails after 94 and 265 intervals respectively. The model assumes ordered callbacks and a sensor that follows accepted commands. It supplies no evidence of actual exposure independence.

### Native UHD at 24p

[UHD probes](../grlab/uhd.py) · [Results under `uhd`](../evidence/recording.json)

1. **Window.** After the retention control on 10 or 11, substituting per-side margins of 1080 and 920 gives a 3840×2160 central window within 6000×4000. The output getters still return Full HD. A separate substitution of padded and active dimensions at the getter return writes 3840×2176 and 3840×2160 into the service fields at +424 and +428. This changes no sensor timing.
2. **Size class.** The IIIx check at `0x5366e1f4` accepts classes 0 to 2. Bypassing it for a direct class 3 getter test gives 4096×2304 and index 5, also used for 640×480. IV class 3 gives 3840×2160, stride 3840, plane sizes 8,355,840 and 4,177,920 and index **13**. The IV comparison supplies dimensions only.
3. **Driver.** Starting from the ordinary second message, `0x5365ec2c` produces index 0. Substituting 13 in channel-zero driver arguments at `0x530de314` changes the mode at +904 from `0x102` to `0x113`. The separate count at `0x530da310` changes from 8160 to 32,400, consistent with 240×135 blocks. The IV index 13 also sets low bits `0x13` and count 32,400. Index 29 gives the same count with mode `0x124`. Indices 7 and 41 fail the IIIx prefix. Clock fields remain 48000/1001 unless a separate clock override of 4 is injected, giving 48/1. The replay skips provisioning, auxiliary copies and peripheral setup and stops before the 1152-byte service call. These fragments do not form an operational encoder.
4. **Readout.** Sync 22 uses 28,148 or 28,157 ns per line. Even with zero blanking, 2160 rows would take 60.799 or 60.819 ms. At 24 Hz at most 1480 or 1479 lines fit. A true sensor window would need at most 19,290 ns per line, about 31.5% shorter. Among the 39 records none with the same timing multiplier of two is faster. Sync 6 is fast enough per line but its observed map is only 2000 samples wide. The decisive missing evidence is a wide sensor drive with a shorter measured line period, followed by matching buffer allocation, ISP output and actual encoded detail.

#### Buffer sizes and downstream selection

[Provisioning replay](../grlab/provision.py) · [Combined results](../evidence/pipeline.json)

The follow-up continues through `0x537655a4` and the channel-zero size setters in `0x530ec190`. Standard and GR-Log v2 agree for both retained maps. Substituting the central UHD margins still produces the following Full HD dimensions in both primary groups. The values below come from temporary arrays that stand in for the final destinations.

| Input to the size path | Stride | First plane bytes | Combined bytes per group |
|---|---:|---:|---:|
| IIIx ordinary or UHD source crop | 1920 | 2,097,152 | 3,145,728 |
| IV class 3 dimensions supplied to IIIx in test RAM | 3840 | 8,355,840 | 12,533,760 |

The difference is **9,388,032 bytes per primary group**. The two sets of size fields do not establish the number of buffers allocated. The separate direct IIIx class 3 control gives a stride of 4096. It does not reproduce the IV layout.

After assuming a successful return from the unfinished provisioning routine and skipping auxiliary copies, all six cases still generate index 0, timing 48000/1001 and 8160 blocks. Supplying index 13 and clock code 4 separately gives 32,400 blocks and 48/1 without resizing the earlier fields. There is no allocator, DMA transfer, peripheral start or encoded output in this test.

On the first clock branch, map 3 and maps 10/11 all pass the same horizontal pair of 760 and 100. The wide mode uses **two** ticks per line and its vertical arguments represent 4078 + 4080 ticks. Using the untruncated clock ratio gives 60.800 ms for 2160 lines alone. With that multiplier and no blanking, 24 Hz would allow at most **520 clocks per tick** at 54 MHz. Copying map 3's horizontal argument would change nothing. On the second branch the horizontal call has a different flag and the pair 100 and 100. The 60.820 ms estimate there uses the separate line clock getter. Neither is a measured sensor period.

### Compressed video and field timing

[Replay](../grlab/scan.py) · [IIIx results](../evidence/scan.json) · [Host encoder](../grlab/fields.py) · [Decoded trials](../evidence/fields.json)

**Largest selectable output.** Across all 256 class bytes, the IIIx accepts 0, 1 and 2. They select indices 0, 2 and 5 for 1920×1080, 1280×720 and 640×480. Only the first two are 16∶9. The ordinary 24p request remains 24000/1001. No tested path establishes a native maximum at exactly 24.000 Hz.

On map 3, an even 16∶9 crop can cover 1984×1116 before margins or 1792×1008 after the observed margins. In RAM, changing per-side margins from (100, 56) to (40, 22) leaves 1920×1082, enough for 1080 rows with an even origin. Using (40, 23) leaves exactly 1080 rows but shifts vertical parity if applied to Bayer. All four controls, including zero margins, still select Full HD. Measure detail with a stationary resolution target, with stabilisation and crop logged. Output dimensions alone cannot establish sampling or optical resolution.

**Larger driver grids.** Of 256 index values, 39 reach the service boundary at clock code 4. Indices 33 to 40 write explicit counts at +920 and +922. Their products agree with the independent block count at `0x530da310`. Interpreting each as 16×16, index 37 gives **3072×1728** from 192×108 at `0x530e5cf4` and `0x530e5d24`. Index 35 gives 2560×1600. None yields 14,400 blocks for 2560×1440. Substituting 160×90 for 192×108 changes the transmitted grid in RAM but the second consumer still counts 20,736 blocks.

Separate controls keep selectors 29, 30 or 31, change margins and substitute two hypothetical 4:2:0 plane groups with heights rounded up to 16 rows. At 2560×1440, 3072×1728 and 3840×2160, both standard and GR-Log v2 still produce index 0, clock 0 and 8160 blocks. The 16-row rule is a test assumption. The observed IV UHD allocation above uses 2176 rows. No matching IIIx allocator or encoder start was demonstrated.

**Readout budget.** Use rational line times from selectors 29, 30 and 31. These agree at 28.148148 and 28.157552 µs. Assume the sensor can skip all rows outside a true window, with no vertical overhead. An ISP crop cannot make this assumption true. The limits below use the slower branch, even dimensions and exact 16∶9.

| Progressive target at 24 Hz | Active readout in ms | Spare rows on the slower branch | Implication |
|---|---:|---:|---|
| 2304×1296 | 36.480 to 36.492 | 183 | Lower test point |
| 2464×1386 | 39.013 to 39.026 | 93 | Largest if 79 extra rows are retained |
| 2560×1440 | 40.533 to 40.547 | 39 | Largest with both dimensions divisible by 16 |
| 2624×1476 | 41.547 to 41.561 | 3 | Optimistic even limit |
| 3072×1728 | 48.640 to 48.656 | −249 | Too slow |
| 3840×2160 | 60.800 to 60.820 | −681 | Too slow |

The allowance of 79 rows is a sensitivity check from 4079 minus 4000. Map 12 already has a different gap of 41 rows and a nominal vertical pitch of two. Its full period is still 57.45 to 57.47 ms. Neither gap is a measured minimum. The 132.71 MB/s for 2560×1440 at 24 Hz in the results is one active 8-bit 4:2:0 pass in memory. Compressed card throughput depends on the actual bitstream.

**Interlacing.** Here 50i means 50 fields per second at different instants, giving 25 pairs. Splitting one exposure into two segments (PsF) preserves its original sampling time. Even with ideal odd/even addressing, no extra switching cost and unchanged horizontal time, field readout cannot rescue UHD.

| Format | Rows per event for UHD | Time needed in ms | Deadline in ms | Maximum even 16∶9 under the assumptions |
|---|---:|---:|---:|---|
| 24p | 2160 | 60.800 to 60.820 | 41.667 | 2624×1476 |
| 48i | 1080 | 30.400 to 30.410 | 20.833 | 2624×1476 |
| 50i | 1080 | 30.400 to 30.410 | 20.000 | 2496×1404 |
| 50p | 2160 | 60.800 to 60.820 | 20.000 | 1248×702 |

Interlaced bounds require an even number of rows per field for 4:2:0. At 24 fields/s the time would fit, but only 12 pairs arrive each second. Bayer row skipping would also separate colour phases. Pairing moving fields can produce combing. Converting 25 pairs to 24 at unchanged duration needs temporal resampling or discarding a pair each second.

**Firmware controls.** Selector 17 has a roughly 20 ms period but the recording guard vetoes it. Faster selectors 6 and 3 yield only 1800×720 and 1800×608 after margins in the 24p proposal controls. The normal vertical setup at `0x5371a0d8` supplies phase zero. Actions 1 and 2 at `0x5371a150` with option 101 off use different timing records on most tested drives. At the service boundary the second raw count is zero. With test seeds 100 and 200 at +226, action 1 gives 102 and 202. Action 2 on drive 3 gives 4 both times. These arguments do not demonstrate alternating exposure or row addressing.

At index 37 the driver prefix accepts 37 of 256 timing bytes. Compared with code 4 (48/1), codes 8, 9, 11, 31 and 39 (100, 50, 25, 96 and 24 over 1) change only byte 107 of the 1152-byte argument at indices 0, 13, 29 and 37. Clock numbers alone give no evidence of a field mode. No service was executed.

**Short-period control.** The [feedback replay](../grlab/cadence.py) also tests shortened periods in a temporary copy of sync 22. Set the total to the whole-line budget and the first part to half the total rounded down. Inject a target rate and feedback counter for one minute, mark every seventh event busy and assume other timing commands succeed. The controller can extend the wide period by one line. It cannot subtract one.

| Events/s | Base lines at 54 MHz / 49.152 MHz | Largest absolute phase error in µs at those bases |
|---|---|---|
| 24 | 1480 / 1479 | 44.444 / 50.781 |
| 48 | 740 / 739 | 59.259 / 60.547 |
| 50 | 710 / 710 | 42.963 / 34.017 |

At 24 and 48 Hz, swapping the two bases gives endpoint errors of −10.695 and +9.375 ms after one minute. Only the 50 Hz case shares a base across clocks. This is a test of the feedback arithmetic. It supplies no rows, sensor window, field sequencing, exposure or encoder clock.

**Host controls.** Run `python3 -m grlab.fields` with NumPy, FFmpeg and ffprobe. The saved run used FFmpeg 9.0.2, libx264, 8-bit 4:2:0, ultrafast, CRF 10 and three encoder threads. The codec processed a simple moving bar offline. The 60 s runs at 2560×1440, 3072×1728 and 3840×2160 each preserved 1440 PTS and 1440 bar positions. A one-second 2560×1600 control displayed 2560×1440 after cropping 80 rows at each edge in the bitstream. This still requires coding all 1600 rows if supplied as real pixels.

The one-second UHD 48i and 50i files contained 48 and 50 positions across adjacent decoded rows. The PsF control carried the same field flags as 48i but only 24 positions. UHD 50p had 50 progressive pictures. The checker requires both stream and picture flags, exact timestamps and both marker positions. In the first trial the stream reported top field first while individual pictures reported the opposite. Explicitly marking the input field order resolved that discrepancy. These tests exercise desktop encoding and decoding. They measure neither sustained camera speed nor native detail.

#### Decision on 48i

**Closed for the resolution goal.** Keep 24p. At equal line time and with zero overhead, two fields fit at most `2 × floor(rows per second / 48)` rows, bounded above by `floor(rows per second / 24)`. The slower branch permits 739 rows per field versus 1479 per progressive frame. Both lead to **2624×1476** after exact 16∶9 and 4:2:0 alignment. The next even progressive candidate needs 1494 rows. A 48i pair at the limit weaves two 2624×738 measurements made 20.833 ms apart. It can sample motion more often but moving edges can comb and each field incurs its own overhead. No working IIIx field mode was found. The comparison is an upper bound, with no gain that warrants further interlaced development.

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

- **Still controls.** The [CIS probe](../grlab/precision.py) starts with a non-zero byte. The constructor writes zero at +31. With option 118 off, the still path from `0x53663b68` gives the same result as selecting 14 explicitly. With the option enabled, 14, 13 and 12 set codes 0, 1 and 2. Input 10 reaches an error. The consumer at `0x53646938` selects drives 1, 2 and 3. The one at `0x5364a2c0` looks up timing records 20, 21 and 22. The [linked replay](#order-of-the-two-drive-requests) checks the vertical request separately. All three still descriptors use format 8, 12,224 bytes for 6112 samples. The two-byte container alone cannot identify precision.
- **Live View controls.** The input at `0x5371a704` from `0x5364ce48` uses drive modes 12, 10 and 8 for selectors 6, 36 and 1. These mode numbers are identifiers. Selectors 29 and 30 give mode 3, matching the 12-bit still control. The test uses event +12 equal to 32 and omits hardware calls. Substituting each still code on maps 4, 16 and 3 leaves all four descriptors per map at format 5, 3072 bytes for 2048 samples. There is no demonstrated path for 14 independent bits per sample here. A pre-packing tap and paired measurements of unprocessed values are still needed to establish sensor precision.
- **Buffer.** The Live View setup writes format 5 and computes three bytes per pair at `0x5366526c` onwards. Earlier synthetic tests use TIFF byte order. The [consumer replay](#testing-14-bit-samples) below tests the separate in-memory order. Physical packing, black and white levels and CFA origin remain unmeasured.
- **File.** `python3 run.py depths` checks the three sizes at 10, 12 and 14 bits. The three padded 12-bit controls lose both low bits. Low-bit variation alone could come from noise or processing.
- **Geometry.** Maps 4 and 16 have 2000×800 samples at nominal pitch 3×5. The packed selection takes pairs 0, 2 and 4 per group of five, retaining columns 0 and 1999 and all 800 rows. The nominal span is 6000×4000. Irregular spacing can cause aliasing. Maps 3 and 15 use active offsets (460, 22) for the square and (40, 22) for Full HD. The synthetic boundary test cannot establish optical coverage.

### Testing 14-bit samples

[Consumers](../grlab/samples.py) · [Firmware observations](../evidence/scan.json) · [Format 5 trials](../evidence/format5.json) · [Negative controls](../tests/test_scan.py)

For 2048 samples, the byte-count routine accepts just formats 5, 6 and 8 across the 256 inputs. The histogram at `0x5364fcf0` and the transfer fragment at `0x5365106c` reject 6. Injecting the entire code range into the histogram gives these results.

| Input | Histogram result | Interpretation |
|---|---|---|
| Format 8, little-endian words | 16,384 consecutive occupied bins, each hit once | The consumer extracts bits 0 to 13. Setting either or both upper bits leaves value 1 in bin 1. |
| Format 5, little-endian pairs | 4096 occupied bins, 0 to 16,380 in steps of four | Each 12-bit sample is shifted left two bits. The lost precision cannot be restored here. |

The second pixel loop at `0x5364f948` confirms sample order. In memory, bytes `23 c1 ab` give 0x123 and 0xabc. A 12-bit TIFF strip for those samples contains `12 3a bc`. The copier preserves whole triples. Decode with `decode5` and repack before writing a TIFF strip. The private ring header does not identify byte order. Keep the producer convention with each experiment.

All four descriptors on all 18 Live View maps use 5. On maps 4, 16 and 3, changing only a format byte to 8 gives transfer code 3, stride 3072 and length 4096. The row is too short. The calibration setter at `0x5343474c` produces 4096 for both fields, but Live View initialisation restores format 5 and 3072. This control neither acquires a frame nor changes ADC operation.

Of 38 mapped Live View selector inputs, 35 reach the drive hand-off with six tested event +12 values. Selectors 26, 27 and 28 stop at an assertion. None reaches the still 14-bit drive 1 through this hand-off. The two unrounded clock ratios for still record 20 give 193.375 and 193.361 ms for 4079 rows. At either line time, even an ideal window fits only 878 rows at 24 Hz. The square alone takes about 51.2 ms. An 800-row window would leave 78 rows, with no such 14-bit Live View route demonstrated. A labelled file, non-zero low bits or a different descriptor cannot establish independent 14-bit sensor values. A decisive test needs the original samples before packing, drive state and matched dark and stepped flat-field captures.

**Row order and storage.** Two calibration windows at `0x53432bd0` have bases separated by 405 pitches for 4 and 16 or 570 for 3. This motivates a second layout test, with even rows followed by odd rows in the same exposure. It establishes neither the movie buffer layout nor temporal interlacing. With NumPy, run `python3 -m grlab.continuity --format5`. The six synthetic replays use [the eight-buffer schedule](#exposure-driven-square-recording). Each checks 2880 records, the moving clock and both ends of every row. The wrong layout can pass the CRC and fail the chart comparison. Split input needs the full descriptor.

| Square storage model | Padded MB/s at 24 Hz | Worst loss per 1440 arrivals at 45.6 MB/s | At 57 MB/s |
|---|---:|---:|---:|
| 12-bit pairs | 42.074112 | 0 | 0 |
| Packed 14-bit | 49.053696 | 169 | 0 |
| 16-bit words | 56.033280 | 327 | 48 |

Only 12-bit samples went through the pixel writer. The two wider cases change the byte budget alone. The 12-bit square peaks at eight records with one still pending at each minute boundary. Lack of drops depends on the supplied exposure cadence, lease and stall assumptions.

### Sensor selection and storage

[Drive replay](../grlab/sensor.py) · [Results](../evidence/sensor.json) · [Regression tests](../tests/test_capacity.py)

**Highest accepted depth.** The still setting reads an unsigned halfword at system +1788. Running all 65,536 values through the branch at `0x536643f4` gives only 12, 13 and 14. The full still setup agrees. Values 0, 15 and 16 reach the assertion path. Stop there because an error fallback to code zero would otherwise resemble a valid 14-bit selection. The highest recognised setting is 14. The physical ADC and effective precision remain unmeasured.

**What 16 means.** Format 8 uses two bytes per sample. The [histogram consumer](#testing-14-bit-samples) ignores the top two bits. A 14-bit value can therefore use a 16-bit word on this path. Packing four such values into seven bytes instead of eight saves 12.5% of the word payload. The 16-bit rows in storage models are an overhead comparison. There is no evidence here for 65,536 independent sensor codes.

**View data in a still object.** Option 129 at `0x53434708` leads to the choice byte at system +1568. The branch selects a Live View object at `0x53434534`, copies its children to a separate still object and changes the destination to format 8. The replay uses preallocated children, executes the CIS copy loop, translates four 79-byte copies and omits unrelated object setup. The original four Live View descriptors remain format 5.

The follow-up resumes at `0x53434e4c` with the copied object supplied at context +28. The flag at +83 selects the view branch. The code uses +65 of the record referenced by +32 to choose a selector, builds an event at `0x5364d890` and reaches the drive and sync hand-offs. Intervening tasks, state getters and device operations are omitted. A separate transfer test uses the copied width and stops at the service boundary.

| Choice | Map | Selector | Drive | Sync | Pitch before and after in bytes |
|---|---|---|---|---|---|
| 5 | 4 | 38 | 12 | 38 | 3072 to 4096 |
| 4 | 16 | 36 | 10 | 38 | 3072 to 4096 |
| 1 | 12 | 31 | 4 | 23 | 9120 to 12160 |

All ten view choices 1 to 10 retained the same drive and sync when the copied CIS code varied across 0, 1 and 2. None used drive 1 or sync 20. Choice 6 gives drive identifier 14, which is unrelated to the depth selector. No choice selects map 3. With the other gate clear, disabling option 129 leaves the branch inactive. Choice 12 hits an assertion. Choices 11, 13 and 255 return the same still object in the lookup control, so the view copy test stops there.

**In-place control.** At `0x53433718` the other setter changes each selected view descriptor in place to format 8. For the same ten choices, with the option off and no choice override, the external byte behind context +96 changes the later +83 flag. Feeding those descriptors separately to the still consumers gives drive 1 and a lookup of record 20 with injected CIS code zero. This separate test establishes compatible fields only.

### Order of the two drive requests

[Linked replay](../grlab/drive_order.py) · [Results](../evidence/drive-order.json) · [Controls](../tests/test_drive_order.py)

**Firmware replay, IIIx 1.71.** Run `python3 run.py drive-order`. The translator at `0x534636b8` maps inputs `0x903` and `0x908` to `0x65c40809` and `0x65c4080a`. Supply these to `0x53430448` in that order with the same context and request. The first reaches the in-place setter. The second reaches `0x53434120` and then `0x53434e10` through the caller at `0x534324c0`. This tests an assumed command sequence. The replay omits queueing, ancillary settings, floating-point exposure calculations and device operations. It substitutes allocated objects and selected service returns. The interpreter now updates the N and Z flags for the multiply-accumulate request check.

- The manager's +4 object supplies context +20. Its constructor clears +2411 and +2412 at `0x53648718`. Stores at `0x5364b6a8` and `0x5364b6b8` bind +2364 to a 144-byte parameter record and +2360 to a separate 304-byte image object. The zero at `0x5364b8c0` belongs to the manager's **+8 view object**.
- At `0x536497e0` the source is context +32. The test translates the 144-byte copy, then follows the assignment at `0x536497ec` from context +28 to the object behind +2360. It replays the CIS copy and translates the four 79-byte Bayer copies into preallocated children. All four retain format 8. The test uses child zero and its zero-filled CIS code, checked separately against the constructor. No pixel data is copied here.
- Context +96 receives `0x55084fe0` at `0x53433d64`. In a separate service prefix at `0x535276a4`, supplied argument words 0 through 6 at +8 write first-byte values **0, 1, 1, 0, 1, 0, 0**. With option 129 and system +1568 clear, this byte controls context +83 for choices 1 to 10. The helper at `0x53435704` sets parameter +2 if +83 or option 17 is set. Both options initialise to zero.

At `0x53434e40`, `0x53649360` loads the two copies. With +2411 clear the route runs through the virtual method at +40 and `0x53646af0` to `0x53646904`. Both states use the same supplied sensor object. The test checks the drive byte written to sensor +33 at `0x5371a724` and the argument to the preset at `0x5371b4ac`. It checks the vertical record and phase separately at `0x5371fa08`.

| Input with CIS code 0 | +83 / parameter +2 | Drive requests in order | Timing lookup | Next vertical record / phase |
|---|---|---|---|---|
| Gate on, choice 5, map 4 | 1 / 1 | 1 → 12 | None | 38 / 0 |
| Gate on, choice 4, map 16 | 1 / 1 | 1 → 10 | None | 38 / 0 |
| Gate off, either map | 0 / 0 | 1 | None | 1 / 1 |
| Gate off, option 17 on, either map | 0 / 1 | 1 | 20 | 1 / 1 |

**No continuous 14-bit sample was established.** With the gate on, all ten choices replaced drive 1 and matched the earlier view results. None selected map 3. For maps 4 and 16 the 4096-byte pitch survives to the setup call at `0x53648b4c` **after** the switch. The first observed wait at `0x5343441c` also follows the switch. The replay stops there without supplying a completion. No buffer hand-off, exposure counter or completed frame was observed between the two requests. An asynchronous event inside omitted services remains untested.

**Counterexamples.** With the gate off and option 17 on, the caller at `0x5364b1f0` reaches `0x5364a2c0` with the copied descriptor. Record 20 supplies the halfword 1165 at +10 through `0x5371ff38`. The integer calculation at `0x53649b04` gives `2 × floor(1165 × 1000000 / 49152)` = 47,402 ns. After omitting the remaining exposure arithmetic, action 1 uses record **1**. Changing parameter +78 from 0 to 100 changes the two raw vertical arguments from (2, 0) to (202, 0). Neither pair measures a row period. Injected CIS codes 1 and 2 give drives 2 and 3, lookups 21 and 22 and vertical records 2 and 3. With the gate on, both still end at drive 12 on map 4.

For Boolean inputs, the later store at `0x53648a54` leaves +2411 clear if already clear and otherwise writes the inverse of +2412. The store at `0x53648e28` clears it. Forcing +2411 high before setup suppresses the early drive. Map 4 then gives only drive 12 with the gate on. With the gate off and option 17 on, the lookup still returns 1165 **without any new drive request** before the stop at `0x536518c8`.

### Two transfer banks and the later still event

[Rolling still replay](../grlab/still_event.py) · [Results](../evidence/still-event.json) · [Tests](../tests/test_standby.py)

**Firmware replay.** Run `python3 run.py still-event`. Keep +83 clear and option 17 on. Resume after the action 1 arguments with drive 1 on maps 4 and 16. The previous assignment covered CIS and Bayer children only. For this probe supply the geometry at image +144 → +96 from the same source map, synthetic service objects and a base address for arithmetic only. The resulting control word from the earlier call is 67. The replay omits device calls, auxiliary configuration, time services and exposure arithmetic. There is no DMA buffer or sensor.

The call at `0x5364b320` passes the copied image to `0x536465d8`. The path through `0x536518c8` and `0x53651300` selects Bayer child zero. Format 8 becomes transfer code 3. Calls to `0x5379d3b8` and `0x5379d464` each use channel 1. The following fields agree for both maps. Only 67 comes from this replay's caller. Other masks are injected independently.

| Mask | First two area fields | Width × row counts | Relative starts in bytes | Stride in bytes |
|---|---|---|---|---|
| 67 | (0, 0) | 2024 × (405 + 404) | 0 and 1,658,880 | 4096 |
| 35 | (0, 4) | 2024 × (405 + 404) | 0 and 1,658,880 | 4096 |
| 3 | (22, 4) | 2010 × (400 + 400) | 0 and 4096 | 8192 |
| 1 or 2 | No pair on the tested route | | | |

The two spans under 67 fit one 809-row descriptor. Their separation matches the earlier calibration windows. Mask 3 instead selects alternating row addresses. A pair of transfers cannot count as two exposures. These results give stronger evidence for split storage on this still route only. They leave map 3 movie row order open. After setup, action 3 reaches vertical record 4, phase 0 with raw arguments (3, 8153). These are neither elapsed times nor a frame count.

**Later caller.** Inject `0x53432600` separately with the same state, parameter +36 zero, the output byte at +300 clear and a matching still CIS getter. The branch at `0x5343682c` reuses the copied descriptor and parameters. It waits on context +68, mask 1 with argument 32000. A supplied timer difference of 201 adds a preceding wait compared with 200. No wall-clock units are assumed. The path through `0x53435238` copies a seeded 32-byte block from output +64 to result +2296 and writes two halfwords separately. The caller also waits on context +176 with masks 256 and 32 and arguments 10000 and 2000. The probe omits cleanup and device services.

**Counterexamples.** At 200, replies (0, 0, 1) leave flag +87 set and return 1. Replies (1, 1, 0) clear it and return 0. Repeating the same caller twice with (1, 1, 1) returns 1 twice with identical metadata, no new setup and no pixels. The second call is an injected control. No natural loop or independent second exposure has been established.

**Next trace.** Follow the two driver calls to the buffer producer and identify who signals masks 256 and 32. Check whether a second distinct exposure can complete without another setup. Require an independent counter, actual row timing and pre-packing samples with matched dark and stepped flat-field captures before claiming 14-bit precision.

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

### Exposure-driven square recording

[Host recorder](../grlab/spool.py) · [Timing and pixel tests](../grlab/continuity.py) · [Two-minute results](../evidence/continuity.json) · [Fault tests](../tests/test_continuity.py)

`python3 -m grlab.continuity` tests the queue without firmware or NumPy. Add `--pixels` to replay packed frames or `--bench` to time host memory operations. Both options require NumPy. Neither saves frames.

The host recorder accepts consecutive exposure events. It checks the input slot generation before and after copying into a reserved output buffer. The caller must hold the slot throughout the read. Map 3 uses 1080 spans of 1620 bytes each, starting at byte 723 of descriptor row 32 or active row 22. It accepts the full 1139-row descriptor or an explicitly identified 1126-row pitched view. It rejects the 1140-row diagnostic length. Packing uses the earlier synthetic MSB convention.

The square payload is 1,749,600 bytes. A 40-byte header, padding to a 4096-byte record boundary and a trailing CRC32 bring the total to **1,753,088 bytes**, or **42.074112 MB/s**. Eight preallocated output records require 14,024,704 bytes in addition to the four producer slots. This host test format has no in-camera implementation. The writer keeps its offset across short writes and backpressure. A full ring, missing exposure or stale slot raises an error. Recovery checks sequence, timing and checksums before yielding each record. Supply the expected count to detect a whole missing tail. No durable storage guarantee is assumed.

The timing model reserves a record at arrival and frees it only after complete writing. It assumes a 10 ms input lease, 8 ms from capture to writer readiness including checks, alternating ±1.5 ms timestamp error after the first event and a pause starting 8 ms into each cycle. Each active write is rounded up to a whole microsecond. A deterministic counterexample to polling the latest image at exact output ticks gives 720 repeats in the first minute. Enqueuing on exposure avoids that race.

| 1080×1080 at 24 Hz | Buffers | Lost in first 60 s | Worst loss per 1440 arrivals | Lost in 120 s |
|---|---:|---:|---:|---:|
| 45.6 MB/s, 100 ms every 2 s | 4 | 0 | 0 | 0 |
| 45.6 MB/s, 250 ms every 5 s | 4 | 48 | 48 | 96 |
| Same | 7 | 12 | 12 | 24 |
| Same | 8 | 0 | 0 | 0 |
| 45.6 MB/s, 250 ms every 2 s | 8 | 72 | 75 | 146 |
| 57 MB/s, 250 ms every 2 s | 8 | 0 | 0 | 0 |
| 45.6 MB/s, 500 ms every 10 s | 8 | 36 | 36 | 72 |

The loss model checks 1441 overlapping groups of 1440 consecutive frame positions and continues after a rejected arrival to count later losses. For a periodic stall and a whole number of arrivals per cycle, first check that the cycle's writes fit its active time. Otherwise no finite queue suffices. At 45.6 MB/s with 250 ms pauses every 2 s the effective rate is only 39.9 MB/s. For a sustainable cycle a sufficient buffer count is the ceiling of 24 times the sum in seconds of copy time, one write, one pause, both endpoint errors and 1 µs for rounding. Whole cycles add no deficit. Within the remaining cycle the first write has the least slack. The 5 s case needs eight by this bound and the 10 s case needs fourteen.

With eight buffers and 250 ms every 5 s the square retains all 2880 arrivals but the last write ends **6.278 ms after** 120 s. Reducing the assumed copy to 1.5 ms clears the aligned 60 and 120 s boundaries. In that case 1188 rolling windows still end with a pending write. A pending write is counted separately from a lost frame. The same padded-record search at 8 ms keeps the complete-CFA 16∶9 limits of 1440×810 and 1632×918 at 45.6 and 57 MB/s respectively. Full HD loses 786 arrivals in 120 s at 57 MB/s.

The pixel run uses the 8 ms schedule, first 1200×800 on map 4 and then 1080×1080 on map 3. Each run checks 2880 completed records. It alternates full descriptors and active rows, rewrites the input clock and row tags immediately after submission and limits each simulated write to 256 KiB after a blocked attempt. It decodes the moving clock and bar, checks both ends of every row and compares the remaining bytes with an independently packed chart. Backpressure and retries are included in the assumed service budget. Fault tests cover reuse during copy, invalid lengths, interrupted writes, corrupt data and truncated tails.

On one arm64 Mac run with Python 3.12.4 and NumPy 2.2.6, the square median and 99th percentile were 1309 and 1388 µs for the earlier allocating `tobytes()` path and 99 and 128 µs for preallocated submission including CRC. The benchmark alternates order over 400 pairs after 24 warm-ups with four rotating inputs and eight outputs. It excludes card I/O. Camera timings, free RAM, cache coherency and sustained write stalls remain unknown.

### Held slot and diagnostic output

[Slot and clock replay](../grlab/recorder.py) · [Results](../evidence/recorder.json) · [Tests](../tests/test_recorder.py)

**Firmware replay.** Run `python3 run.py recorder`. The 24p transition from selectors 38 and 36 on maps 4 and 16 again applied selector 1 on map 3. Separately, for each of 4, 16 and 3, supply eight qualifying events and requests to the [handoff](../grlab/diagnostics.py). Follow the type 0 output through `0x536682f8` while the slot is held. File services, names and virtual returns are synthetic. The test inspects addresses and lengths only.

- With option 79 on and 64 off, the virtual call at `0x5366843c` receives offset 24,576 and length 2,457,600 on both 800-row maps. On map 3 it receives offset **30,720** and length **3,459,072**, or 1126 pitched rows. Turning 79 off restores 3,502,080 bytes from offset zero, one pitch beyond the descriptor. Keep rejecting that length.
- The slot stays busy through the output arguments and returns in order 0, 1, 2, 3 twice. At events 0 and 4 the index, bound pointer and availability byte are identical. Changing only the manager's table entry after binding by 16 MiB moves the request by exactly 16 MiB. The code looks the pointer up again at `0x53459a50`. The test never reads from the substituted address.
- Returning zero from the virtual call at `0x536683c4` on event 5 skips the data call. The name counter still advances and the slot is released. Eight attempts produce **seven** data calls. Neither that counter nor a repeated pointer proves the identity of an exposure. No write completion or cache coherency follows from these calls.

Keep the slot leased through the last byte read and check an independent generation. Physical row order, producer byte order and the cache hand-off remain open. The consumer byte convention and the two synthetic row layouts above give tests for a future original buffer.

### Complete 60 s intervals

**Host simulation.** Run `python3 run.py recorder --pixels` with NumPy. The saved run used Python 3.12.4 and NumPy 2.2.6. Start with an ideal 24 Hz control at 1200×800 on map 4, then 1080×1080 on map 3 before movie margins. For the square, also replay both [feedback branches](#recording-clock-feedback) at the counterfactual 24/1 target and 2959 lines with and without every seventh event busy. Assume one new exposure per period, four input slots, a 10 ms lease, a 1.5 ms copy, eight output buffers and 45.6 MB/s with 250 ms pauses starting 8 ms into every 5 s cycle.

Each of the six format 5 runs verified **2880** records after draining, including the clock, moving bar and row checks. Each peaked at seven buffers. There were no missing or repeated synthetic counters, unreadable markers or lost writes. None was pending at the aligned 60 or 120 s deadline. The two ideal controls passed the complete-minute test. Both nominal 24000/1001 clocks at 2962 lines gave 1438 to 1439 exposures across arbitrary starts and were excluded from the exact-24 writer runs.

Count events in `[start, start + 60 s)` only when the last timestamp reaches the right edge. Test starts at exposures, immediately after them and at the last complete start. Between successive exposures only the right edge adds events, so these cases bound every start. Use rational line times for exposure counts and round to microseconds for the writer. The last column counts complete exposure-start windows with a pending write at their own boundary. A write finishing exactly on the boundary counts as complete.

| Clock | Busy every | Error over 1440 periods in µs, min to max | Exposures at exposure starts | Exposures at arbitrary starts | With pending writes / complete starts |
|---|---|---:|---:|---:|---:|
| 54 MHz | Never | −26.667 to +29.630 | 1440–1441 | 1439–1441 | 962 / 1440 |
| 49.152 MHz | Never | −29.622 to +26.693 | 1440–1441 | 1439–1441 | 1367 / 1439 |
| 54 MHz | 7th | −26.667 to +29.630 | 1440–1441 | 1439–1441 | 1050 / 1440 |
| 49.152 MHz | 7th | −57.780 to +26.693 | 1440–1441 | 1439–1441 | 1288 / 1439 |

**Counterexample.** At 54 MHz the first 1440 intervals take 60 s plus 40/27 µs. Starting 1 µs after exposure zero excludes that exposure and ends before exposure 1440. The minute contains **1439** consecutive exposures with zero writer loss. Starting exactly at zero gives 1440. Up to seven writes were pending at other boundaries. The older position-based loss checks remain valid for queue capacity.

**Decision.** The 2959-line model passes the 2 ms phase tolerance but fails the strict count. At the two assumed line times a minute requires 81,000,000/19 or 737,280,000/173 lines. Both are non-integers. Keeping exactly 1440 exposures in every sliding minute would require each exposure to be followed by its 1440th successor exactly 60 s later. Whole-line corrections alone cannot do that with these fixed clocks. Verify the real line clock, timestamp resolution and exposure counter before inferring any physical shortfall.

### Square and widescreen limits

[Search](../grlab/capacity.py) · [Saved results](../evidence/capacity.json) · [Independent checks](../tests/test_capacity.py)

Run `python3 -m grlab.capacity --card 57` without firmware. Add `--pixels` with NumPy for the four 12-bit boundary replays. The [57 MB/s reference](baseline.md) is an assumption. The 45.6 MB/s case reserves 20% first. Both use [eight buffers and 250 ms stalls every 5 s](#exposure-driven-square-recording), a 10 ms lease, an 8 ms copy and ±1.5 ms timing error. Each record includes the header, CRC and 4096-byte alignment. Each write must fit a steady allowance of 39,583 µs, rounded down from 4.75 s per 120 arrivals. The queue bound must also hold. Transient survival for one minute alone is insufficient.

**12-bit Bayer at exact 24 Hz.** The search uses only centred even-origin crops of the existing map 3 active area, 2000×1126. Both dimensions must be even to retain complete CFA cells. The maximum assumes that the eight host buffers can grow with the crop. No new readout is introduced.

| Active MB/s | Aspect | Maximum | Padded MB/s | Bytes for eight records | Next complete crop and worst loss per minute |
|---:|---|---|---:|---:|---|
| 45.6 | 1∶1 | 1096×1096 | 43.253760 | 14,417,920 | 1098×1098 loses 5 |
| 45.6 | 16∶9 | 1440×810 | 42.074112 | 14,024,704 | 1472×828 loses 21 |
| 57 | 1∶1 | 1126×1126 | 45.711360 | 15,237,120 | 1128 rows exceed the readout |
| 57 | 16∶9 | 1632×918 | 53.968896 | 17,989,632 | 1664×936 loses 51 |

Each maximum passed 2880 synthetic format 5 pixel records and all 1441 rolling sets of 1440 arrivals. One record was pending at 60 and 120 s for each. The 1096 square has only 7.24 ms spare in a five-second cycle and needs 393,216 additional bytes across eight records. Keeping the original 14,024,704-byte output pool caps the square at **1080×1080** and widescreen at **1440×810** at either speed. The camera's free memory, actual copy time, exposure rate and write distribution are unknown. Use those two crops as test targets.

**Conditional 14-bit estimates.** There is no demonstrated 24 Hz source. The first column of sizes applies only the writer and the same geometric ceiling. The other columns additionally assume an unobserved sensor window at the still 14-bit line time, allowing at most 878 total rows. The 79 extra rows are a sensitivity test from 4079 minus 4000. The real overhead of a shorter window is unknown.

| Packed 14-bit active MB/s | Writer and crop only | Ideal sensor window | Window with 79 extra rows |
|---:|---|---|---|
| 45.6 | 1014×1014 or 1344×756 | 878×878 or 1344×756 | 798×798 or 1344×756 |
| 57 | 1126×1126 or 1504×846 | 878×878 or 1504×846 | 798×798 or 1408×792 |

The 16-bit word controls in the JSON budget two bytes per pixel. They exercise no wider ADC or pixel data. The original four-copy model below uses different overhead and pauses. Its loss counts should be compared within that model.

### Largest uncompressed widescreen crop at exact 24 Hz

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

### Ordinary camera test

Use the stock camera only. Record a landscape 3∶2 still DNG and at least 121 s of the [offline timing chart](../optical/timing.html) at nominal 24p without moving the tripod. Centre and level the chart, lock exposure and focus, record crop and stabilisation settings and keep all four inner crosses visible. Log screen refresh, interruptions, card model, battery, ambient conditions and any recording stop or warning. Use a static fine-detail target separately to evaluate scaling. Keep originals and per-frame logs private under `local/`.

Measure the centres of the two horizontal crosses along x and two vertical crosses along y **in the movie**, in unrotated pixel-edge coordinates. Replace the four illustrative values below. The [checker](../grlab/optical.py) needs NumPy, ffmpeg and ffprobe. It opens the CSV only if the path is new.

```sh
python3 -m grlab.optical local/chart.MOV --marks 672 1248 284 796 --trace local/chart-frames.csv
```

This test expects a progressive MOV or MP4. It uses fixed axis-aligned geometry, no perspective correction and 3×3 samples at cell centres. It checks the 20-bit Gray code against the bar, unwraps the clock and compares every presentation timestamp with both rates. A full window starts at a picture and ends just before its 60 s boundary. The file must extend to or beyond that boundary. With no extra picture at the end, 1440 timestamps alone cannot establish a complete window.

The positive result requires 1440 pictures per complete window, at most 2 ms deviation from 24 Hz, distinct increasing chart times and at most 20 ms optical drift relative to PTS. The [three generated MOV tests](../tests/test_optical.py) exercise exact 24, 24000/1001 and a repeated target with regular PTS. The last two fail the exact-24 test as intended. Flicker, rolling shutter, screen stalls, motion blur or a wrong alignment can also cause failures. Check suspect frames visually. A positive result cannot certify independent exposures, map identity, slot lifetimes or a RAW path.

### Instrumented camera test

Only use the following test if an independently obtained device trace is available. No such recorder or trace is included. Never substitute presentation times for sensor or slot events.

1. Lock viewpoint, focal setting, focus and exposure. Record model, firmware, card, stabilisation, crop and display refresh. Fill the 3∶2 still DNG with the [offline timing chart](../optical/timing.html). Keep its corners visible and its axes aligned. Space restarts the counter. The displayed milliseconds follow browser refresh and wrap at 1,048,576 ms. Check for refresh stalls, scan bands and mixed codes. Confirm the moving bar independently. A screen is a secondary clock.
2. Follow the selector and map across the switch. Test 1200×800 if 4 or 16 survives. For map 3 prioritise **1080×1080 at (460, 22)**, then 1440×810 at (280, 158). These origins are relative to the active area. Verify the physical CFA and copy point before using them. Measure source and slot times independently of the movie clock. Include failed writes in the trace.
3. In the landscape DNG default crop and every output frame, measure the centres of the left and right crosses along x and the top and bottom crosses along y. Use pixel-edge coordinates. The [checker](../grlab/capture.py) reads the classic TIFF CFA DNG crop size and hashes the reference. It uses the supplied mark coordinates to project the four output edges into the reference. Its 1% tolerance assumes a flat aligned target and negligible distortion. Check the corner marks visually for cropping, distortion and motion. The program cannot verify the viewpoint or authenticate measurements.

Use this CSV header. The first row is the last `live` event with selector, map and capture time. Follow with at least 1440 consecutive `movie` rows starting at sequence 0.

```csv
phase,selector,map,width,height,sequence,source,source_us,capture_us,target_ms,slot,acquire_us,copy_done_us,release_us,finish_us,status,left,right,top,bottom
```

Use one monotonic microsecond clock for the exposure timestamp, output selection tick, slot acquisition, copy completion, release and completed write. Supply an unwrapped exposure counter in `source` and an independent unwrapped chart reading in `target_ms`. Use `ok` only for intact completed writes. For example, replace the illustrative reference marks with actual pixel coordinates before running

```sh
python3 -m grlab.capture local/still.dng local/events.csv --marks 2100 3900 1200 2800 --strict-24
```

The checker rejects reversed or repeated exposures, mode changes during the run, missing events, invalid slot lifetimes and early reuse. Output ticks must follow the exact 24 Hz grid within 2 ms from the first tick. Optical elapsed time must track source elapsed time within 20 ms and source age must stay within one output interval. The tolerances are test choices. No camera trace or same-viewpoint still was available.

Use `--strict-24` for a 24 Hz source with one counter increment per exposure. It also enforces consecutive source counts and the same 2 ms grid tolerance on exposure times. It reports peak outstanding records, maximum capture-to-copy and capture-to-finish delays and the shortest margin from copy completion to slot release. Inspect pending windows and all four projected edges independently. For map 3 the most useful trace includes 2880 exposures, the clock branch, the feedback count, the two vertical lengths and the maximum continuous writer stall. Check whether the second count actually alternates between 2062 and 2064 on the ordinary route.

Read `source_minutes.exact_1440` for the [elapsed-time decision](#complete-60-s-intervals). A null result means the source timestamps span less than 60 s. A false result can coexist with consecutive counters and a pass on the 2 ms grid. The older `windows` and `windows_with_pending` count groups of 1440 positions. Keep timestamp resolution and its uncertainty with any measurements.
