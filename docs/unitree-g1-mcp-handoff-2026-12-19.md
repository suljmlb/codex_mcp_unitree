# Unitree G1 MCP · Engineering handoff

**Historical v0.2 reference.** The [v0.4 developer handoff](unitree-g1-mcp-handoff-2026-12-22.md) supersedes this document for new work.

19 December 2026 · Simulation v0.2.0 · Original trial code and guidance at `ccaba1f0e93e14af17081d6cb783bc24a0d3f453` on `main`

**Audience — developers and operators.** Keep this document, the checkout, the observer window and the run archive outside the acting Codex session. They contain evaluation criteria and results. The acting session gets its instructions through the MCP.

## 1. What works today

**Codex has completed the three original tasks in simulation.** Through the Model Context Protocol (MCP), it can transfer a bottle to a mat, turn a dial to a mark and put a tin in a drawer, then close it. It operates a simulated 29-joint Unitree G1 with two Dex1-1 grippers. A human can watch and interrupt the run. There is no physical robot adapter.

**Design goal.** Preserve the information limits of a future robot working with unfamiliar objects. Codex chooses one bounded action at a time from three onboard RGB views, motor readings and estimated movement. System 0 keeps balancing and executes that action from encoder and inertial measurements. The simulator uses exact positions and contacts for physics, rendering and private evaluation. Neither decision maker receives those answers. A missed grasp must be detected from the same imperfect evidence a robot could collect.

**Earlier retries.** On the two previously failed layouts retried with the current guides, both final states passed the simulator checks. Only Drawer 2 also met the full benchmark rule of a verified `done` claim. Bottle 1 stayed upright at the mat edge, but Codex saw an overhang and withheld its claim. Both used nearly the entire movement budget. These were targeted retries in one simulated kitchen. Reliability on fresh layouts, other rooms and a physical G1 remains unmeasured.

**Fourth benchmark.** [Bottle navigation](../README.md#bottle-navigation) requires a grasp and lift, a visual search, a walk toward the green A4 sheet while carrying the bottle, and complete placement on the sheet. The [private evaluator](../scripts/navigation.py) checks line of sight from a camera as a proxy for noticing the paper. The existing motor policies and tool schemas are unchanged. A fixed physics replay passed. Blind navigation performance remains unmeasured.

**Current automatic limits.** Each automatic trial allows 100 movements and 660 seconds on every task. There is no automatic transfer of episode history between attempts. The next useful experiment is a fresh blind batch with the code, guides and scoring rules held fixed.

**Start here on this Mac** · `/Users/sul_jmlb/Desktop/codex_mcp_unitree` · [Short handoff](handoff-summary.md) · [README](../README.md) · [Operating guide](agent.md) · [Tool schemas](tools.json) · [Sensor and isolation details](boundary.md)

[Architecture](#2-who-decides-what) · [Sensors and control](#3-what-the-robot-senses) · [Tools](#all-13-tools) · [Episode memory](#what-codex-remembers) · [Task guides](#editable-task-guidance) · [Recovery](#5-command-integrity-and-recovery) · [Run a trial](#6-running-and-testing-on-this-mac) · [Results and replays](#7-evaluation-and-evidence) · [Next steps](#8-continuing-development)

## 2. Who decides what

```text
Fresh Codex CLI session
    |  task, live observations, single commands and receipts
    |  MCP over stdio via a restricted Unix socket
    v
Trusted MCP bridge  <---->  private audit of tool traffic and delivered images
    |  authenticated loopback HTTP, pinned to one run
    v
Simulation supervisor  <----  operator observer and Stop
    |
    +-- MuJoCo world, sensor emulation, RGB rendering, history and recording
    +-- private evaluator, inaccessible to the acting session
    |
    |  command + 68 measurements  -->  isolated System 0 process
    |  efforts + state estimates <--  SONIC Gear, arm and gripper control
```

| Component | Responsibility | Why the boundary matters |
| --- | --- | --- |
| Codex | Interpret the goal and pictures, decide which hand to use, plan, inspect progress, recover or stop. | A fresh session gets its own observations and public guidance. Prior solutions and the operator's view stay outside. |
| MCP bridge | Validate typed tools, filter readings, check freshness, submit a command once and record the outcome. | The G1 tool set offers no general simulator query, script runner, object lookup, reset, pause or score tool. |
| Supervisor and simulated robot | Generate the world, step physics, simulate sensors and apply motor efforts. Maintain one episode and serialize command admission. | Exact poses, hidden camera mounts, collision data, random seeds and scores remain private. |
| System 0 | Estimate motion, balance and walk, solve arm movements and drive the grippers. | This isolated worker receives no task, task guide, images, object poses, scene model, contact flags or score. |
| Operator and evaluator | Watch, interrupt, record evidence and check task outcomes. | Exact measurements may diagnose failures after a run. They cannot choose a correction for the actor. |

### How the design evolved

* **v0.1 · `1bce845`.** The bridge filtered what Codex saw. The underlying controller still used simulator-derived poses and contacts, so the system as a whole had an advantage over a physical deployment.
* **v0.2 · `027441f` and `d83a9bb`.** We isolated System 0, replaced privileged feedback with emulated onboard sensors and enforced RGB-only images throughout the camera pipeline. We accepted drift, imprecise reach and ambiguous grasps to expose the failure modes that matter for transfer.
* **Task guidance · `04c06d2` through `ccaba1f`.** We changed the agent's written procedures and trial budgets while keeping the motor controller fixed. This lets operators improve how Codex checks a grasp or recovers after a miss without encoding a solution to a particular layout. The guides are editable instructions. The bridge enforces command permissions and limits separately.

The two feedback loops run at very different speeds. Codex checks RGB views **between commands**. In the two latest retries, the median wait from a tool reply to the next request was 3.1 seconds. System 0 corrects motor motion **during commands** and keeps the robot balanced between them. It has no local visual target tracker. A slipping bottle can move substantially before the next model decision.

## 3. What the robot senses

### Cameras and readings available to Codex

* Each live set contains **head, left wrist and right wrist**, in that order. All three share a capture time. Each is a 640 × 360 RGB JPEG. The wrist cameras are assumed equipment for a future physical build.
* The renderer disables depth and segmentation. It checks for three 8-bit channels before applying blur, noise and JPEG compression. Delivery waits at least 65 ms from capture. The bridge validates and re-encodes the JPEG pixels, stripping metadata. It rejects wrong sizes, malformed images, missing views and duplicate images within a set.
* Public measurements include 29 joint angles in degrees, two estimated jaw openings in millimetres and drifting planar odometry. The initial reference frame has +x forward, +y left and positive heading to the left. Image and state timestamps differ. Use `image_time_s`, `state_time_s` and `skew_s` to interpret a reading.
* A jaw gap comes from the estimated motor position, rounded and clipped to 6–95 mm. No force sensor, contact indicator or grasp flag is exposed. Compare the views before and after a small lift to see whether the object followed.

### System 0 and SONIC Gear

[The plant](../scripts/plant.py) samples only the emulated body encoders, gyro, accelerometer and gripper motors. It adds bias, noise, quantization and a one-tick delay after initialization. The 68 values are 29 positions, 29 rates, three gyro axes, three acceleration axes, two gripper positions and two gripper rates. Each gripper models one motor from the mean of two simulated finger slides.

The plant communicates with [System 0](../scripts/system0.py) using fixed-size little-endian packets over pipes. Input is 284 bytes (`<4Bd68f`) including a command header and magnitude. Output is 214 bytes (`<BB53f`) containing status, walking mode, 15 leg and waist torques, 14 arm position targets, 14 gravity compensation torques, two jaw efforts and estimated body state. A missing, late or invalid reply latches a fault. There is no fallback to a controller with simulator access.

| Function | Implementation |
| --- | --- |
| Balance and walking | At 50 Hz of simulated time, the SONIC Gear Balance or Walk ONNX network consumes six consecutive 86-feature observations. Its 15 targets cover 12 leg and three waist joints. |
| Body estimation | Start with level soles, integrate the gyro, correct tilt using the accelerometer and estimate displacement from weighted sole motion. Heading can drift. Foot slip can corrupt travel estimates. |
| Arm motion | A fixed robot-only model computes wrist position from measured joint angles. Damped inverse kinematics moves a nominal grip centre 155 mm along the wrist axis while trying to preserve orientation. Joint jogs can also move the fingertips. |
| Motor control | At 500 Hz the [simulated arm drives](boundary.md#arm-motor-feedback) apply position and speed feedback using local noisy encoders. The worker receives those measurements one tick later and supplies arm targets and unloaded gravity compensation. A separate limited controller opens or closes each gripper. A completed command can undershoot. |

System 0 uses MuJoCo as a kinematics library on a stripped robot mechanism. It has no copy of the room or the simulated robot's true floating-base pose. [The world builder](../scripts/world.py) creates the separate physical scene. It varies placement, starting stance, lighting, camera mounting and field of view, friction, mass and some object properties. The three tasks still share one kitchen.

## 4. One episode from the agent's perspective

1. Call `get_task()`. Read `task`, `task_guidelines`, the general `guide`, available `actions` and `ended`. The bridge selects the goal and a reviewed text file from a fixed task list. It ignores arbitrary simulator tips.
2. Call `observe()`. Inspect the three labeled images, joint angles, jaw gaps, odometry, last receipt, recording status and, when capped, `remaining_motions`. Keep the newest `observation_id`.
3. Request one small movement using that ID. For example, `move_arm(observation_id=current_id, side="right", direction="up", distance_cm=2, frame="robot")` asks to raise the right hand by 2 cm. The bridge checks a newer sensor set before admission.
4. Read the receipt and fresh views. Check what actually changed before deciding the next command. Use the returned live ID for the next action. A receipt describes execution, while the images provide evidence of task progress.
5. Recover from a confirmed miss using fresh evidence. Call `done` once when the result is visibly verified. It ends movement, freezes the simulation and finalizes the recording. Codex receives termination and recording status. The verdict stays private. If further progress is blocked, end the attempt and describe the obstacle.

### All 13 tools

| Tools | Contract |
| --- | --- |
| `get_task`, `observe`, `view_camera` | Read instructions, obtain a new live set or reopen one cached image. Reopening does not refresh the ID. |
| `search_history`, `inspect_history` | Search projected time, action, joint changes and odometry in this episode. Read a checkpoint and its three pictures. History handles cannot authorize motion. |
| `move_arm`, `jog_arm` | Move 0.1–25 cm along a robot or wrist axis, or adjust one arm joint by up to 15° in either direction. |
| `grip`, `neutral_pose` | Open or close one gripper. Neutral returns the arms to ready and **opens both grippers**. It requires explicit confirmation and can drop a held object. |
| `walk`, `turn` | Walk 5–100 cm in a cardinal robot direction or turn 5–180°. Arm targets travel with the torso. Check clearance before moving the base. |
| `stop`, `done` | Interrupt independently of the live ID, or make a terminal claim using the latest ID. Neither spends a movement slot. |

### What Codex remembers

| Source | When available | Contents and limits |
| --- | --- | --- |
| Current Codex conversation | During one attempt | The task, instructions, tool calls and returned images and readings share one session. Earlier detail can drop out of active context. |
| Live feedback | After `observe` and normally after each movement | The latest action receipt, fresh views and measurements, remaining moves and a single-use live ID. A receipt describes what ran. It cannot tell whether the tin is secure. |
| Searchable episode history | On request | `search_history` matches all query words in public summaries and returns up to 12 results per page, newest first. An empty query lists checkpoints. `inspect_history` takes one handle and returns its three RGB images, joint angles, jaw gaps, odometry, time and change labels. |

History saves a checkpoint when a reading differs from the last reference by at least 4° in a joint, 6 mm of jaw opening, 5 cm of displacement or 6° of heading. A small correction or a moving object with a stationary robot can go unrecorded. The [bridge](../src/unitree_g1_mcp/session.py) searches only the permitted fields and issues session-specific handles. Historical pictures cannot authorize motion.

**An observed example.** After movement 50 of the latest Drawer 2 attempt, Codex searched for `grip left`. It retrieved the three images from the earlier handle release at 50.46 simulated seconds, called `observe`, adjusted the left arm and re-grasped the handle on move 54. The [tool log](../runs/audit/ef5aff3b55d8f415601f448172420758/events.jsonl) records the search and inspection at lines 212–215. The latest Bottle 1 agent used live feedback without searching history.

The [automatic launcher](../scripts/actor.py) starts an ephemeral session with memories disabled. Each trial has a fresh simulator and its own history. The agent has no dedicated object map, subtask ledger or database of past solutions. Human-authored guidance carries general lessons across trials. System 0 separately keeps a short signal history for the locomotion policy.

### Editable task guidance

| Packaged file | Procedure requested from Codex |
| --- | --- |
| [recovery.txt](../src/unitree_g1_mcp/guidelines/recovery.txt) · all tasks | After a confirmed miss, inspect and change the approach. |
| [reposition.txt](../src/unitree_g1_mcp/guidelines/reposition.txt) · original three tasks | Before repositioning, normally put down the load, release handles and return both arms to ready. The bottle guide allows a short sideways step for placement with the elbow bent and the free arm tucked. Check clearance before stepping and realign afterward. For transfers, follow a test lift with enough height to clear the full route. |
| [bottle.txt](../src/unitree_g1_mcp/guidelines/bottle.txt) | Choose a stance for both grasp and placement. Check alignment with the unused wrist, shorten reaches near the bottle and recheck after stepping. Verify the grasp with a short lift. Raise the base several centimetres before moving sideways. Check that it rests flat before opening and withdrawing. |
| [dial.txt](../src/unitree_g1_mcp/guidelines/dial.txt) | At the target, hold the arm and wrist still while opening a closed gripper. Check both fingers, withdraw separately along a clear path and recheck the pointer. |
| [drawer.txt](../src/unitree_g1_mcp/guidelines/drawer.txt) | Keep feet planted while holding the handle. Release it after opening and throughout the transfer. Clear the rim with the tin and fingers, verify placement, settle into position, re-grasp the handle and close the drawer. |
| [navigation.txt](../src/unitree_g1_mcp/guidelines/navigation.txt) | Grasp first. With bent elbows and the bottle held close, turn to look for the green sheet, then walk toward it. Set the bottle down fully inside the edges and release it. |

[contracts.py](../src/unitree_g1_mcp/contracts.py) includes the shared instructions in `guide`. [observations.py](../src/unitree_g1_mcp/observations.py) loads the four reviewed task files. [session.py](../src/unitree_g1_mcp/session.py) returns the matching file in `task_guidelines` through `get_task`. [actor.py](../scripts/actor.py) asks Codex to follow both. Edit the files before starting a new actor and bridge. Regenerate the public reference after editing the shared guide. Rebuild the wheel for a packaged installation. Keep guidance independent of layout, seeds, hidden dimensions and earlier answers.

## 5. Command integrity and recovery

The robot continues to move slightly between observations. A request based on an old picture may have become inappropriate. [The bridge](../src/unitree_g1_mcp/backend.py) pins one simulator run, takes an exclusive writer lock and authenticates to the supervisor on loopback. [The supervisor](../scripts/supervise.py) checks command sequence, Stop generation, expiry and remaining budget under an admission lock.

* A live ID lasts up to 30 wall seconds. A new observation replaces it. A matching action consumes it before preflight, even if a later check fails. Preflight compares fresh images and readings with the previous set. It can miss small or occluded changes. [Thresholds and timeouts](boundary.md#action-contract) are engineering choices.
* The bridge writes the dispatch to its audit, submits once and waits for the matching terminal state. It then gets images at or after completion, with at most 0.5 simulated seconds of state/image skew. An interrupted or failed move can still have changed the world.
* Stop bypasses the command queue and needs no live ID or camera. The operator also has a separate Stop path. This interrupts a software command. Balance and gravity continue, and disconnecting the actor alone does not cancel an admitted movement.

| Signal | Next step |
| --- | --- |
| `stale_observation` | Observe again, check the scene and decide afresh. |
| `failed` or `stopped` receipt | Inspect the measured outcome. Check what moved before issuing a correction. |
| Camera error after dispatch | Inspect the attached receipt. A motion may have finished before the pictures failed. Get a fresh observation if possible. |
| `outcome_unknown`, `operator_required`, `stop_unconfirmed` | Stop attempting motion. Have the operator reconcile the log and actual state. Never automatically replay an uncertain command. |
| `motion_limit_reached` | Observations, Stop and a justified Done remain available. Report an incomplete task if the goal is unmet. |

The Mac launcher tests denial of project files and direct simulator connections. A temporary actor profile talks through a Unix socket. The bridge holds the run credential. A separate sandbox stages only the System 0 program, stripped mechanism and two ONNX files alongside trusted runtime libraries. The actor still needs network access to the model service. These checks do not guarantee isolation from every local process, remote account context or timing channel. Ordinary desktop MCP registration skips the actor sandbox.

## 6. Running and testing on this Mac

Run the commands below from the project root. The MCP uses its own Python 3.11 environment. [scripts/runtime](../scripts/runtime) selects a second environment for simulation. The lockfile covers the MCP project. The simulator also needs the existing private assets.

| Dependency | Location or version checked on 19 December |
| --- | --- |
| Bridge and actor | `.venv/bin/python` 3.11.17, MCP SDK 1.30.0. The installed Codex CLI reported 0.179.0-alpha.5.1 at handoff. The earlier verification used 0.178.0-alpha.5. |
| `G1_CONSOLE` | `~/Desktop/unitree_skydive` at `6e45d75`. Provides the console, episode storage, fixtures and scoring. |
| `G1_HARNESS` | `~/.codex/worktrees/g1-cross-episode/astra-robot-harness` at `8f4aeb5`. Provides the G1 model, policies and scene assets. |
| `G1_PYTHON` | Defaults to `$G1_HARNESS/.venv-mac/bin/python`. MuJoCo 3.3.1 and ONNX Runtime 1.32.0. |
| `G1_THREE` | `~/Desktop/homebody-stanford/homebody/docs/scripts` supplies the viewer's Three.js files. |

### Local checks without a model call

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
uv sync --locked
.venv/bin/ruff check
.venv/bin/ruff format --check
.venv/bin/pytest -q
scripts/runtime -m pytest -c scripts/physics.ini -q -p no:cacheprovider scripts/test_sensor_path.py
.venv/bin/python scripts/smoke.py
```

**Handoff verification.** Lint and formatting passed, as did 96 project tests and 24 sensor, controller and physics tests. The offline MCP smoke test exercised the restricted connection, history, motion, interruption, restart, video, empty recording and an incorrect completion claim. These tests use no external model. The last two commands require macOS sandboxed children and the simulation assets. The smoke test also needs local sockets. See [earlier verification notes](verification.md) for the synthetic CLI image checks and original live demonstration.

### Interactive operation

In one terminal run `./simulate --scene bottle --max-motions 100`. The other choices are `dial`, `drawer` and `navigation`. The default port is 8771. Keep the private observer link with the human operator. Use **Stop action** or Esc to interrupt. In a second terminal run `./pilot --act` and follow the temporary profile's device sign-in. Use `./pilot` alone for a read-only sensor check. Match `--port` on both commands if changing it.

Exit the pilot, then end the simulator with Control-C and wait for recording finalization. Start a fresh simulator and actor for a clean episode. Interactive use has no automatic trial timer. Its motion cap is optional. The operator can repeat a layout with the simulator's private `--seed` option. Replaying a layout preserves initial conditions while decisions and timing can vary.

### One automated live trial

```sh
.venv/bin/python scripts/trial.py --check-login
.venv/bin/python scripts/trial.py --live --scene bottle
```

[trial.py](../scripts/trial.py) launches its own randomized simulator and a fresh ephemeral Codex session using the installed account. Substitute `dial`, `drawer` or `navigation` for `bottle` to run the other tasks. A live run sends the task, guidance, RGB and robot readings to the model service and consumes quota.

| What ends or limits an attempt | Current behavior |
| --- | --- |
| Time limit | The launcher gives the Codex process 660 seconds including CLI startup, reasoning, network delays, tool calls and motion. Simulator setup and teardown are outside the clock. |
| Movement limit | The supervisor admits up to 100 movements per trial on every task. Each accepted movement costs one slot even if execution fails. Reads, rejected requests, `stop` and `done` are free. After the last move Codex can still inspect the scene and claim completion. |
| Agent decision | Codex can call `done` or end its turn without a claim. A missed grasp alone has no automatic termination rule. The guide asks the agent to recover while reliable feedback and useful options remain. |
| Intervention or fault | A Stop interrupts motion. An unknown outcome, lost controller or other fault can block further actions. Inspect the audit and supervisor exit before attributing an early finish to the clock. |

## 7. Evaluation and evidence

The benchmark counts success when Codex calls Done and the private evaluator passes the task. The matched experiment separately checked every final state after shutdown, including early stops. These exact criteria are for developers.

| Task | Private criterion |
| --- | --- |
| Bottle | The barrel touches the blue mat, the bottle is upright and the robot has released it. The whole footprint need not fit on the mat. |
| Dial | The pointer ends within 40–50°, stationary within the evaluator's tolerance and clear of the robot. |
| Drawer | Open at least 14 cm before placement. Release the tin onto the tray with at least 12 cm opening. Close to within 1 cm with the tin still supported inside. |

### Progress by experiment

A **benchmark pass** requires both a completion claim and passing private checks. A **final-state pass** counts the private checks alone, even when the agent withheld its claim. The latter helps distinguish execution errors from uncertainty about the result. The batch reports below are local to this Mac.

| Experiment and code | Seconds | Moves per attempt | Benchmark | Final state | Timed out |
| --- | ---: | --- | ---: | ---: | ---: |
| [Initial blind batch](../runs/blind-20261219-v02/report.md) · `027441f` | 180 | 12 | 0/15 | 0/15 | 7 |
| [Explicit RGB enforcement](../runs/rgb-20261219-300s-20moves/report.md) · `d83a9bb` | 300 | 20 | 1/6 | 1/6 | 0 |
| [Task guides on the same six layouts](../runs/guided-20261219-300s-20moves/report.md) · `04c06d2` | 300 | 20 | 1/6 | 1/6 | 0 |
| [Incremental approach and recovery](../runs/recovery-20261219-600s/report.md) · `5639cec` | 600 | 40 / 30 / 60 | 1/6 | 1/6 | 5 |
| [Five previous timeouts retried](../runs/retry-20261219-660s/report.md) · `4057dc0` | 660 | 40 / 30 / 60 | 3/5 | 3/5 | 0 |
| [Two remaining misses retried](../runs/clearance-20261219-660s/report.md) · `ccaba1f` | 660 | 40 / 60 | 1/2 | 2/2 | 0 |

The initial batch used five randomized layouts per task. The later six-layout series used two per task. Movement limits appear in bottle, dial, drawer order, with dial omitted from the last row. The operator replayed private setup seeds with a new actor and simulator each time. Successful settings dropped out of the last two rounds. Only two settings were tested with the latest guidance. Pooling or replacing earlier outcomes would overstate what we know about the current version.

**Delay mattered.** During the reported Wi-Fi issue, five trials expired. Across those five layouts the [median gap between a reply and the next request](../runs/retry-20261219-660s/pauses.csv) fell from 12.1 to 3.1 seconds on retry. The longest gap fell from 227.5 to 8.4 seconds and stale requests fell from 15 to zero. All five retries finished within the previous 600-second limit. The logs combine model processing, network delay and client work, so they cannot assign the improvement to Wi-Fi or the extra minute alone.

### Last attempt on each development layout

These video links show motion only. They omit deliberation and waiting time. The table combines **three revisions** for diagnosis. Each row identifies the version that actually ran.

| Replay | Revision | Moves | What happened |
| --- | --- | ---: | --- |
| [Bottle 1][bottle1] | `ccaba1f` | 40/40 | Final state passed. The bottle remained standing at a 7° lean, partly over the mat edge. Codex withheld `done` because the entire base was not on the mat. |
| [Bottle 2][bottle2] | `4057dc0` | 40/40 | Passed. A lateral step helped overcome limited reach during transport. The bottle guide allows short sideways placement adjustments with the load secure and both arms tucked. |
| [Dial 1][dial1] | `5639cec` | 20/30 | Passed. The open gripper withdrew and the pointer settled at 48.41°. This layout was excluded from both subsequent retries. |
| [Dial 2][dial2] | `4057dc0` | 19/30 | Passed. One fingertip nudged the knob in 5–6 mm commanded steps, moved sideways to break contact and withdrew. Final angle was 45.04°. |
| [Drawer 1][drawer1] | `4057dc0` | 55/60 | Passed. After an empty closure, Codex changed wrist pitch and picked up the tin. The drawer ended 4.3 mm open with the tin inside. |
| [Drawer 2][drawer2] | `ccaba1f` | 59/60 | Passed. Codex recovered after a miss, placed the tin upright, consulted the earlier handle view and closed the drawer after re-grasping. |

### What the last two retries taught us

**Bottle transfer.** In the [previous attempt][bottle1-old], the barrel touched the mat and counter during transfer. It tipped on withdrawal. With separate test and transport lifts, [peak clearance under the barrel](../runs/clearance-20261219-660s/clearance.csv) rose from 2.58 cm to 5.10 cm. No surface contact appeared in the 40 ms samples during moves 32–37. The final forward adjustment fell short. The [free wrist after withdrawal][bottle-edge] shows why a conservative agent withheld its claim. The operator needs to decide whether the intended goal is any support from the mat or the whole base inside it before measuring future success.

**Drawer storage.** In the [previous attempt][drawer2-old], an extended hand struck the tin during a step. The tin fell off the counter and Codex ended its turn with 20 movements left. In the retry, the [arm readings before each walk](../runs/clearance-20261219-660s/walking.csv) were within 0.3° of the ready targets. Both grippers were open. A fingertip still brushed the handle on move 24 and shifted the drawer inward by about 2 cm. The [tin remained in place][drawer-step] and Codex later [placed it inside][tin-inside]. Returning to ready reduces risk but cannot establish that the walking path is clear.

The final two attempts used 99 movements. The controller reported 94 completed and five failed. There were no falls, controller faults or timeouts. The operator checked 333 RGB image deliveries, both videos and the task and shared guides delivered before motion. These checks cover the local interface. They cannot establish how the model interpreted a picture or certify real-world performance.

### Where to investigate a run

* `runs/<run>/` holds private setup, history, motion-only video, a result after `done` and `exit.json` on normal shutdown. Sequence numbers include `done`. Exclude it when counting movements.
* `runs/audit/<session>/events.jsonl` records tool requests, dispatches, receipts, responses and errors. Image hashes identify the exact delivered JPEGs alongside the log. The disconnect event links the audit to the run.
* The evaluation batches added a private observer that saved `operator.npz` and `postrun.json` after disconnection. The standard trial launcher does not provide these extra files. For the last pair see [protocol](../runs/clearance-20261219-660s/protocol.json), [outcomes](../runs/clearance-20261219-660s/trials.csv), [movements](../runs/clearance-20261219-660s/movements.csv) and [ending reasons](../runs/clearance-20261219-660s/endings.csv).
* Git ignores `runs/`. A fresh clone needs the separate evidence archive to open report, audit, frame and replay links. Keep that archive out of the acting session. The batch scripts are local records tied to specific revisions and output directories.

## 8. Continuing development

### Recommended order

1. **Agree on the bottle criterion.** The task says “on the blue mat.” Specify the required overlap and whether stability must persist after withdrawal. Keep private scoring measurements out of the agent's instructions. Version any change so historical results remain interpretable.
2. **Establish a current baseline.** Freeze the code, guides, model settings and budgets. Use new randomized layouts for each task. Log client delays, concurrency and completion decisions. Keep every launched attempt in the results and report any retries separately. Add a different room before making claims about unfamiliar environments.
3. **Test targeted improvements.** Evaluate a short episode summary of observed subgoals, grasp attempts and relevant history handles. Separately test fingertip alignment and clearance estimation from synchronized RGB and encoder readings using only public data. Compare changes one at a time. Count internal corrections separately if a new tool packages several motions into one request.

### Implementation pointers

* **Change a tool** in [contracts.py](../src/unitree_g1_mcp/contracts.py). Trace validation through [server.py](../src/unitree_g1_mcp/server.py), [session.py](../src/unitree_g1_mcp/session.py) and [backend.py](../src/unitree_g1_mcp/backend.py). Regenerate the reference with `.venv/bin/python scripts/reference.py` and extend [contract tests](../tests/test_contract.py).
* **Change sensing** in [sensor_deck.py](../scripts/sensor_deck.py), [plant.py](../scripts/plant.py) and the public allowlist. Test missing, delayed and malformed inputs. Keep the original reference checkouts intact.
* **Physical transfer** — the current camera mounts, motor response, friction, noise and delay are simulation assumptions. A hardware project would need actual sensor calibration, a transport adapter, independently verified motion limits, communication-loss handling and an independent physical stop. The present simulator advances synchronously with its worker and can freeze on Done. A physical G1 cannot rely on either behaviour.

[bottle1]: ../runs/68053e1431bca7e4b1aa278e0f47a0a5/recordings/2026-12-19--Place-the-bottle-upright-on-the-blue-mat-and-release-it--210902010262.mp4
[bottle2]: ../runs/a409dc32caa2920205b4c274ac0904e8/recordings/2026-12-19--Place-the-bottle-upright-on-the-blue-mat-and-release-it--205905042553.mp4
[dial1]: ../runs/ff33bf5b5435e47fd26e45517694ceb3/recordings/2026-12-19--Turn-the-yellow-pointer-clockwise-to-the-green-mark-45-5-then-release--203052473606.mp4
[dial2]: ../runs/1f49a4ae39fd5ad9b276b10f6c527260/recordings/2026-12-19--Turn-the-yellow-pointer-clockwise-to-the-green-mark-45-5-then-release--205901820386.mp4
[drawer1]: ../runs/4580338dcf903d541b023371f0f3740c/recordings/2026-12-19--Open-the-drawer-place-the-orange-tin-inside-then-close-the-drawer--205345414553.mp4
[drawer2]: ../runs/3c4d55305fc6cfad4b71a689cfde4221/recordings/2026-12-19--Open-the-drawer-place-the-orange-tin-inside-then-close-the-drawer--210902989117.mp4
[bottle1-old]: ../runs/48cbe2f56d7cdd5f498070068fd696ab/recordings/2026-12-19--Place-the-bottle-upright-on-the-blue-mat-and-release-it--205344473691.mp4
[drawer2-old]: ../runs/e80c358cd864d8883a2e68b0eb595be5/recordings/2026-12-19--Open-the-drawer-place-the-orange-tin-inside-then-close-the-drawer--205902700997.mp4
[bottle-edge]: ../runs/audit/fc836971ea3e7fca51129b88fc5f68ad/1bad92dcf5cacec9eca51b89213ef8b72405a93188fc7463ad72dd38d81991b1.jpg
[drawer-step]: ../runs/audit/ef5aff3b55d8f415601f448172420758/5774d026fbd22659ca879fcc2bab320e741c67ec4b2e664e3379c99a0db2f9cd.jpg
[tin-inside]: ../runs/audit/ef5aff3b55d8f415601f448172420758/0e133193f62e0343d6351afbd6f12184488563ed1e1cf639ca5d4e9a5fcf056c.jpg
