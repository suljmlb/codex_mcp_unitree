# Unitree G1 MCP v0.4 · Handoff for the next project agent

22 December 2026 · Local branch `main` · Implementation `5a512d26aba6a040d5b0ca42d7320caa2cf557dd` · Python 3.11 · Apple silicon

**Read this as the developer and experiment operator. Keep it out of the acting Codex session.** The project directory is `/Users/sul_jmlb/Desktop/codex_mcp_unitree`. This document includes private scoring rules, prior results and failure analyses. The robot agent starts separately and receives its instructions through the MCP.

## Where we left off

The project tests whether Codex can control a simulated Unitree G1 with two Dex1-1 grippers using information that could be available on a real robot in an unfamiliar room. The user prioritizes that constraint over simulated success. We have four working benchmarks in one randomized kitchen. There is **no hardware adapter, hardware trial or measured real-world success rate**.

The latest change lets the robot take a short step **while holding a bottle** on a countertop transfer. The drawer task retains the return-before-walking rule. The phrase **original pickup location** always means where the object was before its first grasp. This change affected instructions only. The same commit also saves earlier v0.4 work on walking, experience selection and recording.

Start with the [L17 and L25 comparison](../runs/bottle-v04-carry-l17-l25-20261221-astra-high/index.html), then the [20 earlier blind trials](../runs/bottle-v04-blind20-20261220-astra-high/report.html). L25 walked with the bottle and passed. L17 never stepped while carrying, caught the mat edge and timed out. The 20-trial baseline used the older rule. **We do not yet have a fresh success-rate estimate for the new rule.**

| If you need to… | Start here |
|---|---|
| Run, debug or reproduce an experiment | [Runbook below](#runbook) and [README](../README.md) |
| Change what Codex sees or can request | [Contracts](../src/unitree_g1_mcp/contracts.py), [sensor projection](../src/unitree_g1_mcp/observations.py), [session](../src/unitree_g1_mcp/session.py), [tool schemas](tools.json) |
| Change task instructions | [Guidelines](../src/unitree_g1_mcp/guidelines/), [objectives](../src/unitree_g1_mcp/tasks.py), [operating guide](agent.md) |
| Change physical assumptions or System 0 | [Sensor and isolation details](boundary.md), [plant](../scripts/plant.py), [controller](../scripts/system0.py), [scene construction](../scripts/world.py) |
| Review historical evidence | [Trial archive below](#trial-archive), [verification](verification.md), [v0.2 engineering history](unitree-g1-mcp-handoff-2026-12-19.md) |

Links into `runs/` and bundles under `experiences/` are **local only**. Git excludes them deliberately. The code and this document travel with a clone. The recordings, experiment scripts, private assets and environment do not. The older December 19 handoffs describe earlier revisions.

## Architecture and information boundary

~~~text
Restricted Codex CLI  <-->  Unix socket relay  <-->  trusted stdio MCP bridge
                                                           |
                                              guarded loopback connection
                                                           |
Operator observer and Stop  <-->  simulator, RGB renderer, sensors and private scorer
                                                           |
                                         fixed-size binary messages over pipes
                                                           |
                                          isolated System 0 worker
~~~

1. **Codex plans a single action at a time.** It gets the reviewed task, three synchronized RGB images, 29 measured joint angles in degrees, two motor-derived jaw gaps in mm, estimated planar travel and heading, timestamps, receipts and remaining motion budget. It can revisit observations. It must infer grasp, alignment, tilt, clearance, slippage and success from this evidence.
2. **The MCP bridge validates and records.** [server.py](../src/unitree_g1_mcp/server.py) exposes a fixed tool list, validates arguments, separates captions and logs accepted requests. [backend.py](../src/unitree_g1_mcp/backend.py) pins an episode, holds a single-writer lock and checks its descriptor. [session.py](../src/unitree_g1_mcp/session.py) owns the live observation, history handles, sensor checks, command sequence and receipts. [observations.py](../src/unitree_g1_mcp/observations.py) rebuilds responses from allowed fields and strips image metadata. Never forward unrestricted simulator payloads or exceptions.
3. **The simulator owns the world.** [supervise.py](../scripts/supervise.py) restricts command admission and provides the private observer. [world.py](../scripts/world.py) splits a private seed into independent layout, sensor and optical random streams. It varies object locations, robot start, lighting, camera mounting, mass, friction and task-specific properties. [plant.py](../scripts/plant.py) initializes the robot, integrates MuJoCo physics, emulates sensors and applies motor commands. [sensor_deck.py](../scripts/sensor_deck.py) supplies the RGB feeds, history and recordings. The private scorer observes physics and checks the final claim.
4. **System 0 executes.** It sees a bounded command and noisy motor and inertial readings. It gets no task, prompt, experience, photographs, environment model, seed, true pose, contact identity, evaluator state or score. It cannot use those inputs for grasp detection, stopping, stabilization or corrections either. The simulator can use truth to generate physics and sensor signals. The operator can use saved truth for diagnosis after a run closes.

**The governing test for a new signal is whether the intended physical build could produce it from equivalent measurements and prior calibration.** RGB only means no depth channel, segmentation, privileged rays, object coordinates, scene queries or hidden pose corrections. Preserve the simulated sensor path even where a perfect pose would improve performance. The coffee fixture is excluded because its indicator exposed evaluator state.

The head and two wrist cameras produce 640 × 360 RGB JPEGs with blur, noise and at least 65 ms of delivery delay. Each triplet has a common image time. Proprioception is sampled separately. Vision and odometry can disagree. Use fresh RGB views and visible landmarks to check the outcome. The two wrist mounts are an assumption about a future build.

### System 0 implementation

- [plant.py](../scripts/plant.py) stages only `system0.py`, a stripped nominal `kinematics.xml` and the GR00T WholeBodyControl Balance and Walk ONNX files. The isolated worker uses a separate fixed robot model for joint limits, inertias, forward kinematics, Jacobians and unloaded gravity. It contains no room, collision geometry, actuator, camera or contact sensor. A worker fault stops the control path. There is no privileged fallback.
- The 500 Hz input packet is `<4Bd68f` (284 bytes). The 68 values are 29 joint positions, 29 rates, 3 gyro axes, 3 accelerometer axes and two gripper positions and rates. Samples include bias, noise, quantization and a one-tick transport delay. The v0.4 reply is **`<BB54f` (218 bytes)** with status, walking mode, 15 lower-body efforts, 14 arm targets, 14 arm gravity terms, two gripper efforts, body estimates and heading error. Keep both ends synchronized.
- SONIC-Gear Balance and Walk run on CPU at 50 Hz using six observations of 86 features. They control the legs and waist. The arms use damped Jacobian inverse kinematics or individual joint adjustments. The grippers have a separate motor loop. During travel the arm joint targets remain relative to the torso. A held object moves with sway and can slip.
- The controller starts with level soles, integrates gyro readings, uses slow accelerometer correction and estimates displacement from weighted sole motion. It zeroes odometry after settling. Yaw drift and foot slip are expected. Fall detection uses estimated tilt and height. The apparent heading on a replay can differ from the heading reported to Codex.
- Two earlier fixes matter. The two opposing slides **within each hand** are mechanically coupled in the simulator to prevent unrealistic sideways motion. No object is attached to the hand. Arm drive feedback uses the newest noisy local encoder sample at 500 Hz while the host worker receives it one tick later. Adding the transport delay again inside the arm drive caused oscillation near full extension. Preserve both fixes when investigating grip or wrist motion.
- In v0.4, successive sidesteps share an estimated heading and cumulative endpoint. Corrections are capped at the smaller of 5 cm and half the requested step. Heading feedback extends briefly into settling. A forward or backward walk, turn, stop, odometry reset or more than 60 simulated seconds between sidestep starts resets the lateral reference. Camera checks and intervening arm moves preserve it. There is no idle walking correction.

## How one episode works

The acting model is a separate Codex CLI invocation. The developer chat, earlier run archive and this handoff are outside its working context. Within the episode the model can use its prompt, prior tool responses and images that remain in context. Long sessions can compact. The explicit history tools provide another way to retrieve earlier sensor checkpoints.

| Group | Tools and behavior |
|---|---|
| Five standard reads | `get_task`, `observe`, `view_camera`, `search_history`, `inspect_history` |
| Six movements | `move_arm` 0.1–25 cm in robot or wrist frame, `jog_arm` up to ±15° on one arm joint, `grip` open or close, `walk` 5–100 cm, `turn` 5–180°, `neutral_pose` with explicit confirmation to open both hands |
| Two controls | `stop` interrupts independently of a live observation. `done` uses a live ID, freezes the episode and returns no verdict. |
| Optional fourteenth tool | `inspect_experience` reads one indexed observation from a selected earlier episode. Absent in blind trials. |

1. Read `get_task`. It returns the objective, shared guide, selected task guide, actions and optionally an experience summary. The bridge still uses the `sensor-only-v2` descriptor and `guide_version=2`. These are separate from the MCP package version `0.4.0`.
2. Read `observe`. Its opaque live ID expires after 30 wall seconds and is consumed on use. A newer observation replaces it. `view_camera` reopens one cached view without refreshing the ID. History and experience never grant authority to move.
3. Request one movement. The bridge compares fresh RGB and sensor samples, checks sequence, stop generation and recording, audits dispatch and submits once. The supervisor checks authorization, expected sequence, expiry and motion allowance. A normal reply includes the command receipt and fresh views with the next ID. See [exact thresholds and timeouts](boundary.md#action-contract).
4. Distinguish `completed`, `failed`, `stopped` and `unknown`. A completed movement may undershoot. A failed one can still move the arm. Recover from a confirmed miss using fresh evidence. On stale input, observe again. A camera error after motion can preserve the receipt. Never automatically replay an uncertain command. An ambiguous outcome locks further motion pending operator reconciliation. Stop is a software interrupt. Balance and gravity continue.
5. Call `done` once after visual verification. The operator checks the private result. Stopping the CLI, timing out or exhausting the motion limit are distinct events. An admitted `done` increments the simulator sequence but consumes no movement slot. Count admitted movements using the audit, including failed ones. Camera positioning with an arm counts. Reads, rejected requests, `stop` and `done` are free.

### What the motion numbers mean

- [arm_feedback.py](../scripts/arm_feedback.py) reconstructs the grip centre before and after a movement from measured joint angles, known geometry and estimated body motion. It aligns IMU yaw to the zeroed odometry frame and projects the difference onto the requested **starting** robot or wrist axis. `estimated_displacement_cm` is signed and can be null. It is informational and changes neither execution status nor motor control. For example, a 3 cm request followed by 0.58 cm indicates estimated hand travel. It says nothing directly about the remaining gap to the mat.
- `estimated_change` keeps translation in the original odometry frame in metres. For `walk`, `estimated_forward_distance_cm` and `estimated_lateral_distance_cm` express travel relative to the beginning of that step. Forward and left are positive. `estimated_heading_change_deg` is the turn during the step. `accumulated_heading_error_deg` compares the final estimate to the controller's desired heading. Positive is left. Both angles can drift relative to the room.
- `gap_mm` and the grip receipt's `measured_gap_mm` estimate opening from a motor coordinate, approximately 6–95 mm. There is no force, squeeze-strength, object retention or grasp-quality reading. A partly closed hand could be obstructed. Verify a grasp with the free wrist view and a small test lift. Small downward travel alone cannot establish a level, supported base.

## Task instructions and private scoring

The text files are reusable procedural guidance for Codex. System 0 has no access to them. The MCP enforces command contracts, while the agent decides whether and how to follow the advice. Keep guidance general and independent of any individual layout.

[contracts.py](../src/unitree_g1_mcp/contracts.py) composes the sensor rules with [alignment](../src/unitree_g1_mcp/guidelines/alignment.txt), [recovery](../src/unitree_g1_mcp/guidelines/recovery.txt) and [vocabulary](../src/unitree_g1_mcp/guidelines/vocabulary.txt). All tasks except navigation also receive [repositioning](../src/unitree_g1_mcp/guidelines/reposition.txt). [observations.py](../src/unitree_g1_mcp/observations.py) loads the selected task file. Inspect the combined `get_task` reply when editing. A rule in the shared guide can contradict a task-specific exception. Restart the bridge after changes.

| Task | Agent procedure | Private benchmark checks |
|---|---|---|
| [Bottle transfer](../src/unitree_g1_mcp/guidelines/bottle.txt) | Use the free wrist to check both fingertips extend past the widest part. Shorten the approach gradually. Before grasping, if repeatedly short, withdraw both arms, step closer and realign. Test lift, then maintain several centimetres of clearance. If the mat is out of reach, prefer a short step in the needed direction while holding the bottle upright and close, elbow bent and free arm tucked. Recheck grip, tilt, clearance and drift after each step. If unsafe, use a supported set-down. Plant feet for placement. Aim for the full base on blue. | Any barrel contact with the mat, upright axis above 0.985 and no remaining robot contact. Partial overhang and simultaneous counter contact can pass. There is no settling-time or full-coverage check. |
| [Dial rotation](../src/unitree_g1_mcp/guidelines/dial.txt) | Keep feet still while engaged. Align yellow with green incrementally. Hold the arm still when opening the gripper, then clear the knob without sweeping across it. Check the pointer again. | 45° clockwise within ±5°, released and stationary. No requirement to close a gripper if a fingertip can turn it. |
| [Drawer storage](../src/unitree_g1_mcp/guidelines/drawer.txt) | Release the handle immediately after opening. Never walk or turn while holding the handle or tin. If the tray is beyond reach, return the tin to its **original pickup location**, verify support, release, clear both arms, reposition and re-grasp. Keep the handle free during transfer. Re-grasp it after placing the tin, close and check the seam. The enclosed drawer hides its interior when closed. Occlusion alone is inconclusive. | Open at least 14 cm before placement. Release the tin onto the tray while open at least 12 cm. The tin must remain supported inside and closure must be within 1 cm. |
| [Navigation](../src/unitree_g1_mcp/guidelines/navigation.txt) | Pick up first, tuck the bottle, look around for the green A4 sheet, approach in short stages, then plant feet and place. Only this prompt gives a nominal 52 mm bottle width, an operator-measurable prior. Actual size varies. | Two-finger lift near the start, unobstructed camera visibility of the paper centre while carrying, then at least 40 cm closer while gripping. Entire base on the paper, in contact, upright, released and at rest. Visibility is a proxy for recognition. |

The original three scorers live in `$G1_CONSOLE/skydive/scoring.py`. The fourth is [navigation.py](../scripts/navigation.py). Scoring details belong to operators only. Changing the public goal or private evaluator changes the experiment. Record any such change and keep old scores interpretable.

**Recovery and clearance.** A confirmed miss or slip is recoverable. Reobserve and adjust while useful progress and reliable feedback remain. A predicted shortage of moves alone is insufficient reason to quit. Never walk with an extended arm. `neutral_pose` **opens both grippers** and interpolates the arms to ready without checking their swept path against objects. Use it only with empty hands and clearance. After release, simply raising the hand or moving it sideways can still leave a collision path.

## Context, independence and selected experience

There are three distinct ways knowledge persists.

1. **Shared guidance** persists because the same reviewed text ships with the project. A blind run still receives it. Changing guidance between groups can confound a comparison.
2. **Within-episode context** includes recent tool calls and explicit checkpoints. `search_history` searches public action, change and odometry fields, newest first, 12 rows per page. `inspect_history` returns the associated readings and three images. Checkpoints use movement thresholds of 4° at a joint, 6 mm at a jaw, 5 cm translation or 6° heading. Small moves may be absent. Use the audit for an exact command list after the run.
3. **Cross-episode experience** is optional, curated evidence from one earlier closed session on the same task. [export_experience.py](../scripts/export_experience.py) pairs the actual input observation, requested commands, public receipts, intervening live observations and corresponding RGB images. [experience.py](../src/unitree_g1_mcp/experience.py) validates schemas, task, image type and hashes. It reads v1 single clips and v2 ordered, separated ranges. Each range starts with its own opening view and clock. No weights are trained. There is no automatic retrieval, replay, success label or accumulated memory.

Use the specific episode **and condition** the user identifies. Verify the source recording, layout, seed match when required, inclusive move numbers and commands first. An earlier experiment applied the same Bottle 3 excerpt to unrelated layouts. It tested transfer of a fixed example. Later L6 and L7 trials used each layout's own selected moves. Never silently substitute one design for the other.

~~~sh
.venv/bin/python scripts/export_experience.py --episode EPISODE_ID --from-move 59 --to-move 59 --also 69 69 --name new_selection
~~~

Replace `EPISODE_ID` with the private ID of the source run. Choose a new bundle name. Omit `--also` for one continuous range. The exporter creates `experiences/new_selection/annotation.txt` empty. Leave it empty unless the user supplies feedback. Only include observations or advice obtainable from public evidence. Text validation checks format and length (2,000 characters), so the operator must check the content. No simulator measurements, privileged diagnoses, video captions or inherited annotations enter a new export.

Append `--experience new_selection` to the live command for an assisted run. `get_task.experience` summarizes the commands and links them to one-based before/after observation indices. The agent is asked to inspect all indices in order before a fresh live observation. Prior views have no live ID. Verify actual delivery in the audit. They consume wall time and model context. System 0 stays unchanged. The bundle does not set the new layout.

### Checking independence

[trial.py](../scripts/trial.py) launches a new simulator and a fresh `codex exec --ignore-user-config --ephemeral` process through [actor.py](../scripts/actor.py) and [isolation.py](../scripts/isolation.py). Each uses a temporary workspace and fresh database/log paths. The installed CLI handles its existing login. Project instructions, previous conversations, user configuration and CLI memories are excluded by design. A Unix socket relay holds the privileged connection outside the actor. The launcher tests local denials. Direct desktop MCP registration does not create this environment.

Check distinct episode IDs, audit directories and episode tokens. Match the audit's final `disconnect.run` to the private run, especially when launches overlap. In a blind run expect 13 MCP tools, no `inspect_experience`, no experience summary or earlier-episode images and a fresh live view before motion. In an assisted run expect 14 tools, the requested bundle and the expected image hashes and order. Same-layout repeats use the same seed but a new simulator and actor each time. Model choices, timing and trajectories can differ. This setup tests local isolation. It cannot prove the absence of all remote account context or side channels. See [limits](boundary.md#local-isolation).

## Runbook

Run from the project root. The MCP environment is `.venv` (Python 3.11.17 here, rebuild with `uv sync --locked`). The simulator uses a different Python environment via [scripts/runtime](../scripts/runtime). The [reference dependencies](../README.md#reference-dependencies) are outside this repository.

| Component | Location on the development Mac |
|---|---|
| Skydive console, original scorers and recording | `~/Desktop/unitree_skydive` at `6e45d75` |
| Astra robot harness, GEAR weights and simulator runtime | `~/.codex/worktrees/g1-cross-episode/astra-robot-harness` at `8f4aeb5`, with `.venv-mac/bin/python` |
| Observer JavaScript assets | `~/Desktop/homebody-stanford/homebody/docs/scripts` |

Preserve the local assets, symlinks, CGL renderer and macOS process restrictions. The overrides are `G1_CONSOLE`, `G1_HARNESS`, `G1_THREE` and `G1_PYTHON`. Check these before diagnosing missing imports or weights.

### Local checks without a live model

~~~sh
.venv/bin/ruff check
.venv/bin/ruff format --check
.venv/bin/pytest -q
scripts/runtime -m pytest -c scripts/physics.ini -q --tb=short -p no:cacheprovider scripts/test_sensor_path.py
.venv/bin/python scripts/smoke.py
~~~

All passed for the checkpoint on 22 December, including **116 project tests, 33 physics and sensor tests and the end-to-end SDK smoke test**. The smoke test uses local sockets and isolated children. It intentionally submits a negative completion claim. Cache-write warnings can occur under isolation. The generated reference matched [scripts/reference.py](../scripts/reference.py). Run `.venv/bin/python scripts/reference.py` after changing shared instructions or schemas. The two synthetic CLI discovery and input checks are documented in [verification](verification.md#reproduce-without-an-external-model).

### Live and interactive operation

For one requested blind, captioned run with the established experimental settings, use this command. Substitute `dial`, `drawer` or `navigation` for the other tasks.

~~~sh
.venv/bin/python scripts/trial.py --live --scene bottle --model gpt-6.3-astra --reasoning-effort high --action-notes
~~~

- This uses the signed-in account and quota and sends the task, RGB images, readings and any selected experience to the model service. The user has previously authorized live simulation tests. Keep hardware outside this workflow. A handoff or code review alone does not require a live experiment.
- Pin both model and effort and verify the two CLI settings lines. The unpinned script lets the CLI select the model and sets **medium** effort. The usual comparison protocol uses **GPT-6.3 Astra, high, 100 movements, 660 wall seconds, no experience and public captions**. The timer includes CLI startup, model and network waits, reads and motion. Setup and final video encoding can extend the total process duration.
- Interactive debugging uses `./simulate --scene bottle` and then `./pilot --act` in a second terminal. Plain `./pilot` is read-only. The interactive pilot has a fresh device login. The private observer can interrupt with Stop or Esc. End the simulator normally and allow recording to finish. The automatic launcher starts its own simulator.
- `./simulate --seed NUMBER` repeats private setup. **`scripts/trial.py` has no seed flag.** The historical matched batches used a separate operator wrapper. For a new paired study, see [the latest launcher](../runs/bottle-v04-carry-l17-l25-20261221-astra-high/batch.py) and [observer](../runs/bottle-v04-carry-l17-l25-20261221-astra-high/observer.py). They have run-specific paths and assertions. Use a new output directory and protocol, preserve prior evidence, verify seed and layout privately, and never put the seed, layout label, earlier results or wrapper paths in the actor prompt. An L-number is a human label. Look up the corresponding seed privately.

## Recording and auditing

With `--action-notes`, each movement requires a printable public `action_note` of at most 160 characters in the same request. It states the observed cue and immediate purpose. Name **HEAD**, **LEFT** or **RIGHT** beside each visual claim. Attribute estimates to the sensor or receipt. Use the shared vocabulary. These are the agent's public descriptions and can be mistaken. The server validates format, strips the text before control and stores it against the request ID. It does not check the meaning or expose private reasoning. A note can refer to the previous movement. The result below it describes the current movement.

| Private evidence | How to use it |
|---|---|
| `runs/<episode>/` | `private.json` holds the seed. Check `exit.json`, `results/*.json` on Done, `recordings/*.mp4` and `history/`. With captions, check `timing.json`, `captions.json`, `captions.ass` and `captioned.mp4`. |
| `runs/audit/<session>/` | `events.jsonl` records the tool catalog, requests, dispatch, terminal receipts, responses, errors and disconnect. Join by request ID and movement sequence. JPEG filenames are content hashes. To recover what the model saw before a move, match the request's `observation_id` to its live response. Match the action's own request ID to its returned images. |
| Historical operator batches | Look for `protocol.json`, source hashes, seed lists, per-layout `record.json`, `verified.json`, movement CSVs and HTML viewers. The instrumented observer also saved `operator.npz` and `postrun.json` inside the episode for offline analysis. A plain live run does not promise these extras. Never deliver them to either controller. |

**Timing matters.** The motion recording runs at 12.5 fps, keeps pauses while either estimated gap is below 90 mm and continues for two seconds afterward. Other idle periods are skipped. An 11-minute attempt can yield a three-minute movie. Use the audit clock for decisions, simulation time for physics and actual frame indices for video. [record_notes.py](../scripts/record_notes.py) pairs commands with frame timestamps after shutdown. Its displayed denominator is currently hard-coded to 100.

**Known recording issue.** In the latest L25, move 1 requested ready pose with the arms already there. No frame crossed the motion threshold. Moves 1 and 2 mapped to the same first frame, so caption generation raised `No distinct video frame for a movement` after the successful Done. The operator [recovered the review copy](../runs/bottle-v04-carry-l17-l25-20261221-astra-high/recover.py) with two labeled, real RGB stills for move 1. The raw recording starts during move 2 and remains unchanged. The fix is local to this review. The general renderer still needs a tested handling path. Do not infer task failure from process exit or caption rendering alone.

## Trial archive

Report three outcomes separately. **Official success** requires an accepted `done` with a passing private verdict. **Final physical checks** can be evaluated separately at shutdown when instrumented. **Full placement** additionally checks that the whole base lies on the mat. Report tilt just before opening separately from tilt after settling. The private checks and offline measurements never go into prompts, guidance or annotations.

### Latest countertop transfer evidence

The [pooled data](../runs/bottle-v04-blind20-20261220-astra-high/pooled.csv) cover L16–25 and L26–35, two independent batches of 10 with the **earlier rule requiring a return before walking**. All 20 lifted the bottle. There were 15/20 official passes (75%, Wilson 95% interval about 53–89%), 16/20 physical passes and 12/20 physical passes with full coverage. Eleven achieved both full coverage and a passing Done. L16 was fully placed but timed out before Done.

Nine trials had a forward request of at least 1 cm while holding the bottle with less than 20% of the requested estimated travel. That group included all four physical misses and all four overhangs. One still placed fully. This association motivated allowing a step while carrying. It is exploratory evidence, and no 20% trigger was added to the robot.

The [latest two retries](../runs/bottle-v04-carry-l17-l25-20261221-astra-high/index.html) used the new guide, matching seeds and geometry, fresh sessions and no prior experience. All 37 project files hashed by their [protocol](../runs/bottle-v04-carry-l17-l25-20261221-astra-high/protocol.json) match the implementation checkpoint. The original attempts both returned the bottle to the counter and ran out of time.

| Layout | New attempt | What to inspect |
|---|---|---|
| [L17](../runs/bottle-v04-carry-l17-l25-20261221-astra-high/index.html#layout17-92) | 95 motions, no Done. Physical checks passed, only about 10% of the base overlapped blue. | First close at move 75. No walk after grasp. Move 92 requested 4 cm forward and estimated 0.48 cm. Opened at 4.34° tilt on move 95, observed again and timed out. The bottle touched the counter and mat. |
| [L25](../runs/bottle-v04-carry-l17-l25-20261221-astra-high/index.html#layout25-77) | 90 motions, accepted Done, whole base on blue with 3.0 cm minimum margin. | First close at 57. After a short pullback it bent the elbow and adjusted the shoulder. Move 77 requested a 13 cm forward step while holding the bottle. Both fingers remained in contact at all 283 sampled points. Opened at 2.44° tilt on move 90. Done was accepted before the CLI timed out. |

These are two selected retries. The changed instruction is feasible. A causal improvement or general success rate remains unmeasured.

### Other experiments worth preserving

| Local evidence | Main lesson |
|---|---|
| [Extended L17 and retraction incidents](../runs/bottle-v04-l17-150-20261221-astra-high/index.html) | A one-off 150-motion, 20-minute retry stopped at 106 moves. The right finger hit the released bottle during `neutral_pose` at move 90. Similar resets hit the bottle in L24 and L34. Additional budget alone did not solve this failure. |
| [L1–5](../runs/bottle-pairs-20261220-astra-high/report.md) and [L6–10](../runs/bottle-pairs-repeat-20261220-astra-high/report.md) | Earlier v0.3 matched layouts used the same `placement_001` excerpt from Bottle 3 moves 72–78. Official outcomes were 7/10 without memory and 8/10 with it. Treat this as a small test of one fixed example. |
| [L6/L7 matched v0.4 runs](../runs/bottle-layout67-v04-control-20261220-astra-high/index.html) and [sidestep replay](../runs/bottle-layout67-v04-20261220-astra-high/sidesteps.html) | `placement_l6_88_96` and `placement_l7_75_87` used each layout's earlier unassisted run, blank annotations. Both assisted runs passed. Only L6 passed unassisted. In a separate controlled replay of eight sidesteps, net right turn fell from 57.3° to 6.4°, while backward drift increased. |
| [Annotated L12/L14/L15](../runs/bottle-v04-guided-20261220-astra-high/index.html) and [L15 follow-up](../runs/bottle-v04-l15-tilt-20261220-astra-high/index.html) | L12 showed only moves 59 and 69. L14 showed 84. L15 showed 70–94, then a separate run used 49–54 from a later failed episode. L12 placed fully but timed out, L14 passed and L15 remained difficult. Verify source and ranges for every new experiment. |
| [Navigation](../runs/navigation-linked-retry-20261220-astra-high/report.md), [original three tasks](../runs/original-tasks-linked-20261220-astra-high/report.md), [arm stabilization](../runs/arm-stability-20261220-astra-high/report.md) | Three blind navigation retries passed after the gripper linkage change. The earlier nine-run batch passed 3/3 dial, 2/3 drawer and 0/3 bottle with smaller movement budgets. These historical runs used different revisions and limits. |

## Open work and constraints

- **Retraction remains unresolved.** The user previously asked for a proposal only. The more specific instruction to draw empty open hands toward the torso in short steps until clear of the front edge before lowering or resetting has **not been implemented**. The current guide requires a clear path. Avoid silently adding a new motion policy or automatic recovery.
- **Keep comparisons fair.** For a new estimate, freeze the guide, model, effort, captions, hardware assumptions, limits and scoring before sampling fresh layouts. Report all attempts, network interruptions, timeouts and retries separately. For a causal comparison, pair conditions on the same seeds with fresh sessions. Track successful lifts, walks while holding, slips, pre-release tilt, final footprint, time to first grasp and stop reason. Do not pool selected retries into the original sample.
- **Preserve realism.** The user prefers simple, transferable guidance and measured feedback over simulator-assisted corrections, automatic retries or invented grasp confidence. There is no current force-sensing plan. A future physical deployment needs calibrated camera mounts, motor and IMU measurements, latency and drift characterization, contact and gripper validation, independent protective controls and physical trials on unseen layouts. The simulator can slow down or freeze on Done. Hardware cannot rely on those assumptions.

### Revision landmarks

`affebb9` added signed gripper displacement. `90e70c9` added navigation. `ea3fecb` retained pauses while gripping. `bd3650b` linked the finger slides. `62802e9` stabilized motor feedback, enclosed the drawer and standardized the motion limit. `c4920c0` introduced opt-in experience. **`5a512d2`** is the complete v0.4 implementation described here.
