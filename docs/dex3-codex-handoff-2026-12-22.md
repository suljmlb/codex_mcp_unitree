# Unitree G1 Dex3 handoff for the next Codex chat

22 December 2026 · Sultan’s Mac · MuJoCo simulation only · Developer and experiment operator use only

**Open the existing local checkout at `/Users/sul_jmlb/Desktop/codex_mcp_unitree`.** At handoff, `main` points to `a13e157`, the v0.4 documentation commit. The Dex3 implementation spans modified and untracked files. A new worktree or clean clone at that commit will miss it. Preserve the working tree, including the reference images. Git deliberately ignores the private `runs/` directory. Keep this document, the project directory and all prior results out of the isolated robot agent’s context.

## What Sultan wants next

Sultan wants to know **which seven finger angles Codex chose and how well the bottle stayed in its hand**. He reported running a grasp-only pilot. In this checkout I found a live full-task pilot and scripted grasp controls, but no `dex3-grasp-pilot-*` directory, `grasp-trace.json` or episode with `scene=grasp`. Recheck before starting anything. The absence of files here leaves the reported attempt unverified.

When asked to resume, find and analyze that pilot or run **one** isolated illustrated grasp-only pilot if needed. Handle the terminal work, monitoring, log matching and analysis yourself. Explain the outcome in plain language. Sultan wants to review the pilot before the 25-trial study. Leave both batches unstarted until then. No physical robot commands.

| Evidence at handoff | Result | What it tells us |
|---|---|---|
| One live Codex pick-and-place pilot | Bottle tipped during approach. Zero `set_hand` requests. | The planner never tested a grasp. There are no chosen finger angles to report from it. |
| Twelve scripted grasp tests | Reference wrap held 6/6, open held 0/6. | The fixture can discriminate between the two commands. |
| One detailed scripted wrap trace | All 151 samples passed on seed 519101. | A useful reference for the pilot. The target was specified by the developer. |
| Live grasp-only pilot and both 25-trial comparisons | No verified results here. | No evidence yet for ranking the five interfaces or the benefit of pictures. |

## First actions on the Mac

Use a local Codex chat attached to this exact folder. Work from the repository root for all commands below.

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
git status --short --branch
ls -lt runs | head -25
find runs \( -name 'dex3-grasp-pilot-*' -o -name 'grasp-trace.json' \) -print
.venv/bin/python - <<'PY'
import json
from pathlib import Path
for f in Path("runs").glob("*/private.json"):
    if json.loads(f.read_text()).get("scene") == "grasp":
        print(f.parent, "finalized" if (f.parent / "exit.json").exists() else "check status")
PY
```

If an attempt is still running, monitor it. If there are partial artifacts, inspect them before deciding whether another attempt is necessary. Preserve failed attempts. For a completed pilot go straight to the audit below. If none exists, check the launcher from **this chat’s own shell**.

```sh
.venv/bin/python scripts/dex3_batch.py --grasp-only --check
```

The check starts no trial. It tries a local loopback bind and runs the installed Codex CLI’s login check under the project’s macOS sandbox. If it passes and a pilot is needed, run this exact command once.

```sh
.venv/bin/python scripts/dex3_batch.py --grasp-only --pilot
```

Keep the process alive through simulator startup, up to 180 seconds of model time, recording finalization and audit checks. A live run uses the signed-in account’s quota and sends task text, simulated sensor readings, RGB and the condition’s examples to Codex. The private observer link is optional. Do not publish it, credentials, episode tokens or connection descriptors.

### Why the prior chat could run tests but could not launch the isolated CLI

- Sultan’s regular macOS Terminal printed `Logged in using ChatGPT` for `--check`. The PATH alias warning `File exists (os error 17)` was nonfatal. A real isolated full-task pilot subsequently ran there.
- The prior ChatGPT Work shell allowed workspace writes but restricted networking and rejected requests to leave its sandbox. I reproduced both `Simulator socket unavailable ([Errno 1] Operation not permitted)` on `127.0.0.1:0` and `sandbox-exec: sandbox_apply: Operation not permitted`. The latter blocked the isolated login check before it could establish account status. The runner creates the pilot directory only **after** preflight succeeds.
- Check the new session’s actual policy. If it supports requesting approval for the specific preflight or pilot command, use that mechanism when needed. Retain the project’s inner sandbox for the acting CLI. A new chat alone gives no guarantee that the outer policy changed. If still blocked, report the exact failing operation, the active policy and any evidence already recoverable from disk. There is no evidence here that changing SIP, granting Full Disk Access, changing firewall settings or running as root would solve this.
- The runner already handles the known ChatGPT shell wrapper by preferring the bundled executable when appropriate. Use the installed CLI’s existing authentication. Never copy secrets, disable isolation checks, control a separate Terminal to bypass restrictions or substitute scripted runs for isolated trials.

## What the grasp pilot measures

The [runner](../scripts/dex3_batch.py) selects `gpt-6.3-astra`, high effort, `illustrated`, pilot seed `519101`, profile `dex3-grasp-v1-illustrated`, no prior experience and no action captions. The [fixture](../scripts/grasp_deck.py) physically positions the open right hand around a free-standing bottle. It rejects contact at the start, displacement over 1 mm, excessive tilt, a closed finger or misalignment. There is no artificial attachment.

1. The world stays at **0.00 simulated seconds** while the actor looks at the head and both wrist RGB views and noisy encoder readings. This freeze makes model latency irrelevant to the starting pose.
2. Available tools are `get_task`, `observe`, `view_camera`, `set_hand` and `stop`. A live observation ID is single-use and expires after 30 seconds. Refresh a stale observation before dispatch. Only one accepted right-hand target is allowed. The actor cannot walk, move the arm, issue a second grasp or declare Done.
3. The simulator interpolates the fingers, requests an **8 cm wrist lift** and samples the **bottle’s actual height change** and right-digit contact for 3 seconds at 50 Hz. It ends automatically. The wrist command and bottle lift can differ.
4. **Pass** requires at least 5 cm lift and at least one right digit touching at every one of 151 samples, including both endpoints. A completed hold with any missed sample fails. An unfinished test has `test_completed=false` and an empty CSV score. Report CLI status separately. The test does not assess approach, release, final uprightness or placement.

## Recover the answer after the pilot

1. Open `runs/dex3-grasp-pilot-YYYYMMDD-HHMMSS/`. Verify `protocol.json`, then read `summary.csv` and `pilot-checks.json`. Expect true values for `model_settings`, `audit_matched`, `pose_examples`, `cameras_and_encoders` and `recording_saved`, plus exactly one `hand_commands_completed`. These checks establish what was delivered and recorded. Physical success is a separate result.
2. Follow the CSV’s `run` field to `runs/<run>/`. Confirm `private.json` matches the scene, condition and seed. Check `exit.json`, `metrics.json`, `grasp-trace.json` and `recordings/*.mp4`. Inspect the video around closure, lift and hold. It includes the scored hold and omits the waiting time.
3. Match `runs/audit/*/events.jsonl` by the final `disconnect` event’s `run` value. Timestamps alone can associate the wrong trial. For the illustrated pilot, compare the `set_hand` request’s `arguments.degrees` with the terminal receipt’s `requested.degrees` and the trace’s named `target_deg`. Check `receipt.execution` and read `receipt.measured_deg` for the **end** of the combined motion. These noisy measurements can differ from the targets under contact. The standard hold trace does not contain a continuous finger-angle series.
4. Report all seven target and measured angles side by side in degrees. For `samples`, each row is `[lift_cm, right_digits_touching]` and time is the row index times `period_s`. Report sample count, first/minimum/maximum/final lift, minimum digits, any drop or first failed sample and the verdict. Cross-check `initial_qpos_sha256` against paired controls when relevant. If no command was issued, say so explicitly and diagnose the last successful step.

## Five hand interfaces and the comparison plan

The research question is how the MCP action interface affects a blind Codex agent’s grasp choices and eventual bottle transfers. The public order for **both** hands is `thumb_0, thumb_1, thumb_2, index_0, index_1, middle_0, middle_1` in degrees. Right thumb flexion uses negative angles, index and middle flexion positive. Reverse signs on the left. The internal left packet puts middle ahead of index. Map by joint name.

| Condition | What the actor sends to `set_hand` | Examples supplied |
|---|---|---|
| `absolute` | Seven absolute angles within limits | Joint order and limits only, no example poses |
| `discrete` | One named pose from `open`, `partial`, `wrap` | Three illustrated numeric poses |
| `illustrated` | Seven absolute angles, free to depart from examples | Same three |
| `editable` | Required named base pose plus optional offsets up to ±20° per joint, within limits | Same three |
| `synergy` | Three values in [0, 1] scaling thumb, shared finger bases and shared fingertips toward wrap | Same three |

Only `editable` enforces starting from a reference. The three images show unloaded targets independent of the live scene. See [schemas, limits and reference angles](../src/unitree_g1_mcp/hand.py) and [tool definitions and examples](../src/unitree_g1_mcp/dex3_study.py).

**After pilot review**, the grasp comparison uses `.venv/bin/python scripts/dex3_batch.py --grasp-only --live`. It runs five interfaces on each of seeds 519102–519106 with rotated order, one fresh isolated session per trial and up to 75 minutes total model time plus overhead. The pilot seed is excluded. Bottle position and approach stay fixed while bottle properties, optics and sensor noise vary. Compare paired outcomes by seed, keep incomplete attempts separate and treat five seeds as exploratory.

Omitting `--grasp-only` switches to full pick-and-place. Plain `--pilot` is one 660-second trial. Plain `--live` is 25 trials of up to 100 motions and 660 seconds each, up to 4 hours 35 minutes plus overhead. Full transfer requires Done. The runner requires exactly one of `--check`, `--pilot` and `--live`.

Comparing `absolute` with `illustrated` measures the combined effect of numeric examples and pictures. Add a numbers-only arm later to separate the pictures’ contribution. Compare the other four interfaces with reference material held fixed. Future ideas include relative joint changes, a visual preview or reactive grasp primitives. Keep those changes out of the initial five-condition study. Separate approach, grip, transport and release failures when returning to the full task.

## Prior results and where to find them

### The live full-task pilot

[Summary](../runs/dex3-pilot-20261222-211149/summary.csv) · [Pilot checks](../runs/dex3-pilot-20261222-211149/pilot-checks.json) · [Motion recording](../runs/f496de06d17cb917bceb4a4baf528e09/recordings/2026-12-22--Place-the-bottle-upright-on-the-blue-mat-and-release-it--211152247704.mp4)

The illustrated pilot on seed `41922031` used the expected model and effort. The audit ended with run `f496de06d17cb917bceb4a4baf528e09`. The bottle tipped between the views after motions 6 and 7. Motion 7 was an 8 cm forward walk. The CLI timed out at 660 seconds after 68 motions, including two failed arm translations. There were three stale observation errors, no hand request, no successful hold, no Done, no fall and no simulator fault. The 97-second video records motion. This approach failure motivated the grasp-only benchmark.

### Scripted grasp controls

[Paired results](../runs/dex3-grasp-validation-20261222/grasp-controls.csv) · [Detailed reference hold](../runs/dex3-grasp-validation-20261222/reference-hold.csv)

The six pairs had identical initial joint-position hashes within each seed. Minimum lifts for the six wraps ranged from 6.89 to 7.32 cm. For seed 519101, the **scripted** wrap had the following values. Do not attribute them to Codex.

| Joint | Scripted target (°) | Final measured (°) |
|---|---:|---:|
| Thumb 0 | 0 | 1.266 |
| Thumb 1 | −33 | −13.361 |
| Thumb 2 | −63 | −60.046 |
| Index 0 | 10 | 6.824 |
| Index 1 | 87 | 85.308 |
| Middle 0 | 10 | 7.643 |
| Middle 1 | 87 | 85.434 |

Lift started at 6.971 cm, ranged from 6.893 to 7.112 cm and finished at 7.068 cm. All three right digits touched throughout the 151 samples. This detailed control includes extra joint measurements.

### Earlier scripted transfers

[Study and reproduction commands](dex3-bottle-study.md) · [Measurements](../runs/dex3-bottle-20261222-study/dex3-bottle-results.csv) · [Trace archive](../runs/dex3-bottle-20261222-study/dex3-bottle-traces.zip) · [Reconstructed replay](../runs/dex3-bottle-20261222-longer/dex3-bottle-1614.mp4)

- 181 scripted executions yielded 141 distinct traces across 31 seeds. All five interfaces produced identical traces for equivalent wraps on each of five aligned seeds.
- On ten paired aligned layouts, both the full wrap and the index-open target `[0, -33, -63, 0, 0, 10, 87]` held 10/10. After tuning the walk to 22 cm left and 14 cm forward, full placements were 4/10 and 9/10 respectively. Both achieved 0/10 full placements on the random layouts with these steps. An open target can still allow contact.
- Projecting the index-open target onto each interface by nearest angular distance yielded 9/10 full placements for both exact-angle conditions, 3/10 for editable and 0/10 for discrete and synergy. These are results for specific commands on reused layouts. The protocol included 45 approach tracking errors. No model selected the commands. Do not use these figures as an interface ranking or a measure of vision quality.

## Implementation and local dependencies

The [v0.4 developer handoff](unitree-g1-mcp-handoff-2026-12-22.md) covers the original Dex1 architecture, four fixtures, previous blind trials and selected experience. For Dex3 use [the model and preview guide](dex3.md), [grasp protocol](dex3-grasp.md) and [bottle study](dex3-bottle-study.md). Plain `./simulate` still uses Dex1. The older Dex1 pilot and experience bundles are separate.

| Area | Where to look |
|---|---|
| Local runtimes | `.venv/bin/python` is the project Python 3.11 for MCP, tests and the launcher. [scripts/runtime](../scripts/runtime) runs MuJoCo and SONIC-Gear via `$G1_HARNESS/.venv-mac/bin/python`. Use the [existing dependencies](../README.md#reference-dependencies). |
| Assets | Defaults are `G1_HARNESS=~/.codex/worktrees/g1-cross-episode/astra-robot-harness`, `G1_CONSOLE=~/Desktop/unitree_skydive` and `G1_THREE=~/Desktop/homebody-stanford/homebody/docs/scripts`. The ScaleBridge `g1_29dof_dex3.xml` and adjacent meshes come from the harness. `G1_DEX3_XML` can override the path. |
| Robot | `scripts/world.py` assembles 29 body and 14 finger joints. `scripts/plant.py` and `scripts/system0.py` implement the 500 Hz servo and 50 Hz SONIC-Gear policies with delayed noisy encoders and IMU. The Dex3 packets are `<4B7d92f` and `<BB66f`. |
| Actor boundary | `scripts/actor.py`, `trial.py`, `isolation.py` and `smoke.py` launch a fresh `codex exec --ignore-user-config --ephemeral` in a temporary workspace, with a macOS sandbox and a run-specific MCP relay. Preserve `denied_checks` and the profile match. |
| Agent-facing MCP | Under `src/unitree_g1_mcp/`, inspect `grasp.py`, `hand.py`, `dex3_study.py`, `server.py`, `session.py`, `observations.py` and `backend.py`. Preserve the tool allowlist and fresh observation checks. |
| Supervisor and scoring | Under `scripts/`, see `supervise.py`, `sensor_deck.py`, `dex3.py` and `grasp_deck.py`. `dex3_controls.py` and `dex3_followup.py` use in-process offline fixtures with real MuJoCo and ONNX policies. The live path requires the isolated worker. |

**Keep the actor blind.** It receives only the task, condition-specific guidance, simulated onboard RGB, noisy body and hand angles, estimated odometry and allowed receipts. Keep seeds, scene XML, object poses, contacts, scores, historical outcomes, private observer views and this document outside the actor. System 0 receives bounded objectives and motor/inertial measurements. Preserve that boundary even when a shortcut would improve success.

## Verification on 22 December

```sh
.venv/bin/python -m pytest -q --tb=short
scripts/runtime -m pytest -c scripts/physics.ini -q --tb=short -p no:cacheprovider scripts/test_dex3.py
.venv/bin/ruff check
.venv/bin/ruff format --check
git diff --check
```

At handoff, 139 project tests and 12 Dex3 physics tests passed. Ruff checks and the tracked diff check passed. The headless tests cover the in-process path. An earlier separate `scripts/test_sensor_path.py` run had 24 passes and nine failures under worker or sandbox restrictions. Recheck that suite in a suitable local session before claiming full integration coverage. The isolated CLI preflight still failed in the prior Work shell.

For an unscored manual check, `./simulate --hands dex3 --scene bottle` opens an operator preview without an MCP descriptor. Press Return to exercise each joint to a signed 15° and back within 2° tolerance. Esc or Stop interrupts the sequence and Control-C ends the simulator. The [joint-check video](../runs/dex3-inspection-20261222/dex3-joint-check.mp4) and earlier headless checks across bottle, dial, drawer and navigation document unloaded motion.

**Hardware remains future work.** No hardware adapter or physical validation exists. Both wrist camera mounts are provisional. Confirm installed G1 and Dex3 revisions, firmware, joint identities, channel order, signs, zero points, ranges, timestamps and sensor rates read-only first. Validate camera calibration, contact behavior, effort limits, payload, latency and independent protective controls before any hardware motion. Simulation gains, software Stop and successful simulated grips provide no hardware safety certification.
