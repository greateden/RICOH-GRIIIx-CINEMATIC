# Continuation brief

**Checkpoint, 28 December 2026. NO-GO for modified-camera tests.** The authoritative record is this working tree, including untracked files. Read the [review](review.md), [recording experiment](experiments.md#stop-close-and-a-second-clip) and [readout table](readouts.md) before choosing the next test. No device has been connected or modified. There is no defensible percentage for safe operation.

## Self-contained continuation prompt

```text
Continue in /Users/liyitian/Projects/gr3x-video on the standard GR IIIx
with built-in ND and firmware 1.71. Use GR IV 1.21 for comparison only.
Work alone. Use British English in the repository and Traditional Chinese
in chat. Read AGENTS.md, README.md, docs/readouts.md, docs/experiments.md,
docs/review.md and docs/CODEX_PROMPT.md. Check git status --short --branch.
Preserve all local edits, untracked files, earlier evidence and private
local/ inputs. Run python3 run.py check and python3 run.py replay before
changing experiments. Save new observations separately.

Keep firmware experiments in host RAM. Never connect to or change a camera,
flash, create an installable image, disable protections, publish, push or
commit. Work offline unless the owner explicitly authorises a public update
check. Never share local/ or firmware contents. Keep continuous 14-bit,
exact 24 Hz RAW and higher resolutions on hold. The 48i study is closed.
Keep 1200x800 before 1080x1080 and Full HD as a stress control only.

Resume with the first unresolved offline test below. Preserve ordinary
preview until a deliberate record press. Do not infer cancellation, file
durability or resource release from final callbacks or empty lists.
Preserve factory warning, battery, temperature, shutdown and watchdog
behaviour. Keep the colour, manual exposure and movie ND regressions.
Record assumptions, injected conditions, counterexamples and evidence in
docs/experiments.md. Update the review and this checkpoint. Run the whole
test suite, check, replay and git diff --check. Report RAM replay, host
results and camera evidence separately. Retain NO-GO until the evidence
gaps in docs/review.md are resolved. Do not estimate a safety percentage
from offline passes. If the quota is close to exhaustion, save the current
state and supply a new self-contained prompt.
```

## What is already established

- [Two clips](../evidence/restart-bound.json) share a RAM context. The event loop settles +1888 and mask 0x200 at +1832 in both directions. Preserve [standby](../evidence/standby.json) as the earlier manual-clear counterexample. Keep the extra permitted instruction ranges local to the return probe.
- [Three service dispatches](../evidence/contents-bound.json) identify 0x74002, 0x10002 and 0x1000c. The older injected 0x72004 shares the first mask. Keep both historical JSON files without the `-bound` suffix. [Sixteen controls](../evidence/lifecycle.json) all reach 0x4010009, including failed close. A pending return can still be followed by activation at five different gates.
- [Immediate return](../evidence/cancel.json) leaves the record bit 0x40 set at all five gates. In one supplied schedule, a late 0x4010024 and movie event activate the clip on 6/4 even with flags 0 and no second record command. All 36 schedules are refused as idle by the revised host. The physical event order remains unknown.
- [Pool cases](../evidence/pool.json) bind selector 2 to a real allocation method. The supplied lower results determine whether 12 and 108 byte requests return null. Two guarded stores fail in the null controls. The release list can already be empty before a failed lower release. The service calls, memory pressure, protection handling and real order of releases remain unknown.
- [Host tests](../tests/test_lifecycle.py) use two separate files per route and nominal 24000/1001 timestamps. Each requires drain, independent output checks, six positive notices, safe ordinary 6/4 view and a fresh press. The timing workloads retain an explicit synthetic clock and supply their output receipts. The [host benchmarks](experiments.md#work-per-record-and-camera-temperature) say nothing about camera power or temperature.
- The full suite passed 157 tests with no skips. The integrity check and original replay passed. The [verification record](review.md#verification-record) gives additional checks. Reuse them unless a dependency or input changes. The last public update check ended at 13:40 UTC on 28 December 2026.

## First unresolved offline test

1. Identify **the producer and lifetime of event +1334** and the queue association of 0x4010024. Can a queued movie event outlive the ordinary-view transition, or is it discarded before delivery? Use [cancel](../grlab/cancel.py) and [lifecycle](../grlab/lifecycle.py) as opposing orders. Do not repeat the supplied schedules as evidence of a real race. Require a traceable cancellation acknowledgement and no outstanding active request. Do not clear fields manually, assign a timeout from event counts or assume a physical button mapping.
2. If that needs an unobserved queue producer, record the exact missing input. Continue with [finish](../grlab/finish.py) and [contents](../grlab/contents.py). Establish whether the file identifier and actual lower write, flush, close and catalogue results can be correlated through both clips and the alternate dispatch. Preserve stale, reordered, failed and unavailable controls. Stop at unmodelled device or RTOS services.
3. For [allocation and release](experiments.md#allocation-and-release), identify which real completion path owns and releases the two objects. The current probe invokes release explicitly and stops at failed diagnostics. Check for outstanding work at stop. The descriptor extent is no free-space budget. Never omit the helper, checks or factory protections.
4. If new independent stock traces exist, inspect them privately. Keep measured timestamps and physical effects separate from injected schedules. No camera work is authorised by this brief.

## Recheck after changes

```sh
python3 run.py restart
python3 run.py contents
python3 run.py lifecycle
python3 run.py cancel
python3 run.py pool
python3 -m unittest discover -s tests -v
python3 run.py check
python3 run.py replay
git diff --check
git status --short --branch
```

The safety test compares the five RAM reports with their saved JSON in a child process. Without the private inputs, report what was skipped. Inspect untracked files separately because `git diff --check` covers tracked edits only.
