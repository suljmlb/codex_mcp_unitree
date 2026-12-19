# Unitree G1 MCP · Engineering handoff

19 December 2026 · Simulation v0.2.0 · Code snapshot `04c06d22b8e91f6a5c10c03a908688115c2ebecf`

**Update since this snapshot.** Current automated trials allow 660 seconds, with 40 bottle, 30 dial and 60 drawer movements. The shared [recovery instructions](../src/unitree_g1_mcp/guidelines/recovery.txt) cover transfer clearance and returning both arms to the ready pose before walking or turning. The bottle guide adds an incremental approach and a check for clearance under the base. The drawer guide explains how to release and re-grasp after changing stance. The commands and results below describe the earlier protocol. See the [current launcher instructions](../README.md#one-bounded-live-trial).

**Audience — developers and operators.** Keep this document, the checkout, the observer window and the run archive outside the acting Codex session. They contain evaluation criteria and results. The acting session gets its instructions through the MCP.

## 1. What works today

Codex can operate a simulated Unitree G1 through the Model Context Protocol (MCP). It sees three RGB views, reads estimates of the robot's own state, chooses one bounded command and checks the result. The robot keeps balancing while Codex thinks. A human can watch and interrupt the run. A separate evaluator judges success.

The design goal is to keep every decision about movement reproducible from inputs that a physical robot could supply. **The simulator knows where the bottle is. Codex must work it out from the pictures. The motor controller only knows the commanded movement and what its instruments report.** The simulator uses its exact state for physics, camera rendering and private evaluation.

The main unresolved problem is grasping. In the latest six guided trials, all 91 admitted movements finished, but only one task passed. An arm can move the requested distance and still miss a tin. A gripper can finish closing on empty space. There is no hardware adapter or measured real-world success rate.

**Start here on this Mac** · `/Users/sul_jmlb/Desktop/codex_mcp_unitree` · [README](../README.md) · [Operating guide](agent.md) · [Tool schemas](tools.json) · [Sensor and isolation details](boundary.md)

[Architecture](#2-who-decides-what) · [Sensors and control](#3-what-the-robot-senses) · [Tools](#all-13-tools) · [Task guides](#editable-task-guidance) · [Recovery](#5-command-integrity-and-recovery) · [Run a trial](#6-running-and-testing-on-this-mac) · [Results](#7-evaluation-and-evidence) · [Next steps](#8-continuing-development)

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

There are two different feedback loops. Codex checks RGB images **between commands**. System 0 corrects motor motion **during commands** using motor and inertial feedback. In the guided trials, the median gap between a tool reply and the next request was 6.5 seconds in round one and 5.2 seconds in round two. Median movement times were 0.8 seconds in both rounds. The local loop keeps the robot balanced through those gaps. No local controller currently tracks a visible target while the arm moves. The proposed v0.3 visual servoing and object-level tools remain future work.

## 3. What the robot senses

### Cameras and readings available to Codex

* Each live set contains **head, left wrist and right wrist**, in that order. All three share a capture time. Each is a 640 × 360 RGB JPEG. The wrist cameras are assumed equipment for a future physical build.
* The renderer disables depth and segmentation. It checks for three 8-bit channels before applying blur, noise and JPEG compression. Delivery waits at least 65 ms from capture. The bridge validates and re-encodes the JPEG pixels, stripping metadata. It rejects wrong sizes, malformed images, missing views and duplicate images within a set.
* Public measurements include 29 joint angles in degrees, two estimated jaw openings in millimetres and drifting planar odometry. The initial reference frame has +x forward, +y left and positive heading to the left. Image and state timestamps differ. Use `image_time_s`, `state_time_s` and `skew_s` to interpret a reading.
* A jaw gap comes from the estimated motor position, rounded and clipped to 6–95 mm. No force sensor, contact indicator or grasp flag is exposed. Compare the views before and after a small lift to see whether the object followed.

### System 0 and SONIC Gear

[The plant](../scripts/plant.py) samples only the emulated body encoders, gyro, accelerometer and gripper motors. It adds bias, noise, quantization and a one-tick delay after initialization. The 68 values are 29 positions, 29 rates, three gyro axes, three acceleration axes, two gripper positions and two gripper rates. Each gripper models one motor from the mean of two simulated finger slides.

The plant communicates with [System 0](../scripts/system0.py) using fixed-size little-endian packets over pipes. Input is 284 bytes (`<4Bd68f`) including a command header and magnitude. Output is 158 bytes (`<BB39f`) containing status, walking mode, 29 joint torques, two jaw efforts and estimated body state. A missing, late or invalid reply latches a fault. There is no fallback to a controller with simulator access.

| Function | Implementation |
| --- | --- |
| Balance and walking | At 50 Hz of simulated time, the SONIC Gear Balance or Walk ONNX network consumes six consecutive 86-feature observations. Its 15 targets cover 12 leg and three waist joints. |
| Body estimation | Start with level soles, integrate the gyro, correct tilt using the accelerometer and estimate displacement from weighted sole motion. Heading can drift. Foot slip can corrupt travel estimates. |
| Arm motion | A fixed robot-only model computes wrist position from measured joint angles. Damped inverse kinematics moves a nominal grip centre 155 mm along the wrist axis while trying to preserve orientation. Joint jogs can also move the fingertips. |
| Motor control | At 500 Hz of simulated time, joint position and velocity feedback drive the motors with unloaded arm gravity compensation. A separate limited controller opens or closes each gripper. A completed command can undershoot. |

System 0 uses MuJoCo as a kinematics library on a stripped robot mechanism. It has no copy of the room or the simulated robot's true floating-base pose. [The world builder](../scripts/world.py) creates the separate physical scene. It varies placement, starting stance, lighting, camera mounting and field of view, friction, mass and some object properties. The three tasks still share one kitchen.

## 4. One episode from the agent's perspective

1. Call `get_task()`. Read `task`, `task_guidelines`, the general `guide`, available `actions` and `ended`. The bridge selects the goal and a reviewed text file from a fixed task list. It ignores arbitrary simulator tips.
2. Call `observe()`. Inspect the three labeled images, joint angles, jaw gaps, odometry, last receipt, recording status and, when capped, `remaining_motions`. Keep the newest `observation_id`.
3. Request one small movement using that ID. For example, `move_arm(observation_id=current_id, side="right", direction="up", distance_cm=2, frame="robot")` asks to raise the right hand by 2 cm. The bridge checks a newer sensor set before admission.
4. Read the receipt and fresh views. Check what actually changed before deciding the next command. Use the returned live ID for the next action. A receipt describes execution, while the images provide evidence of task progress.
5. Call `done` once when the result is visibly verified. It ends movement, freezes the simulation and finalizes the recording. Codex receives termination and recording status. The verdict stays private. If progress is uncertain, stop and report what remains unresolved.

### All 13 tools

| Tools | Contract |
| --- | --- |
| `get_task`, `observe`, `view_camera` | Read instructions, obtain a new live set or reopen one cached image. Reopening does not refresh the ID. |
| `search_history`, `inspect_history` | Search projected time, action, joint changes and odometry in this episode. Read a checkpoint and its three pictures. History handles cannot authorize motion. |
| `move_arm`, `jog_arm` | Move 0.1–25 cm along a robot or wrist axis, or adjust one arm joint by up to 15° in either direction. |
| `grip`, `neutral_pose` | Open or close one gripper. Neutral returns the arms to ready and **opens both grippers**. It requires explicit confirmation and can drop a held object. |
| `walk`, `turn` | Walk 5–100 cm in a cardinal robot direction or turn 5–180°. Arm targets travel with the torso. Check clearance before moving the base. |
| `stop`, `done` | Interrupt independently of the live ID, or make a terminal claim using the latest ID. Neither spends a movement slot. |

### Editable task guidance

| Packaged file | Procedure requested from Codex |
| --- | --- |
| [bottle.txt](../src/unitree_g1_mcp/guidelines/bottle.txt) | Use the free wrist for a second view. Retract before walking to adjust reach, recheck alignment, grasp, test the lift and release upright on the mat. |
| [dial.txt](../src/unitree_g1_mcp/guidelines/dial.txt) | At the target, hold the arm and wrist still while opening a closed gripper. Check both fingers, withdraw separately along a clear path and recheck the pointer. |
| [drawer.txt](../src/unitree_g1_mcp/guidelines/drawer.txt) | Keep feet planted while holding the handle. Release and clear it before moving the tin. After placing and releasing the tin inside, re-grasp the handle and close the drawer. |

These instructions influence planning. They do not enforce a movement sequence. [observations.py](../src/unitree_g1_mcp/observations.py) loads only the packaged resources named by `TASKS`. [session.py](../src/unitree_g1_mcp/session.py) returns the selected guide. [actor.py](../scripts/actor.py) asks the acting model to follow it. Edit the files before starting a new actor and bridge. Rebuild the wheel for a packaged installation. Keep guidance independent of layout, seeds, hidden dimensions and earlier answers.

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
| Bridge | `.venv/bin/python` 3.11.17, MCP SDK 1.30.0, Codex CLI 0.178.0-alpha.5 |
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

The last two commands exercise sandboxed child processes and simulated motion. The smoke test also needs local sockets. See [verification notes](verification.md) for synthetic CLI image tests and earlier checks. The handoff review reran the 82 project tests and seven focused sensor checks. Those counts exclude the full physics and smoke suites.

### Interactive operation

In one terminal run `./simulate --scene bottle --max-motions 20`. The other choices are `dial` and `drawer`. The default port is 8771. Keep the private observer link with the human operator. Use **Stop action** or Esc to interrupt. In a second terminal run `./pilot --act` and follow the temporary profile's device sign-in. Use `./pilot` alone for a read-only sensor check. Match `--port` on both commands if changing it.

Exit the pilot, then end the simulator with Control-C and wait for recording finalization. Start a fresh simulator and actor for a clean episode. The interactive launcher has no automatic five-minute timer. Its motion cap is optional. The operator can repeat a layout with the simulator's private `--seed` option.

### One automated live trial

```sh
.venv/bin/python scripts/trial.py --check-login
.venv/bin/python scripts/trial.py --live --scene bottle
```

[trial.py](../scripts/trial.py) launches its own randomized simulator and a fresh ephemeral Codex session using the installed account. A live run sends the task, RGB and robot readings to the model service and consumes quota. It allows **300 wall seconds and 20 admitted motions**. The clock covers the Codex process, including startup, model and network waits, tools and movements. Simulator setup and teardown are separate. Failed admitted commands count. Reads, pre-admission rejections, Stop and Done are free. The actor can stop early.

## 7. Evaluation and evidence

The benchmark counts success when Codex calls Done and the private evaluator passes the task. The matched experiment separately checked every final state after shutdown, including early stops. These exact criteria are for developers.

| Task | Private criterion |
| --- | --- |
| Bottle | The barrel touches the blue mat, the bottle is upright and the robot has released it. The whole footprint need not fit on the mat. |
| Dial | The pointer ends within 40–50°, stationary within the evaluator's tolerance and clear of the robot. |
| Drawer | Open at least 14 cm before placement. Release the tin onto the tray with at least 12 cm opening. Close to within 1 cm with the tin still supported inside. |

### Latest comparison

Each of six randomized layouts ran once without the text guides and once with them. The simulator privately replayed the setup seed. Each actor started fresh. Both batches allowed five minutes and 20 movements. The same dial layout passed in both batches, yielding **1/6 in each**. This small paired comparison shows changes in behaviour but cannot establish a reliable success rate.

| Guided task | Outcome in the two layouts |
| --- | --- |
| Bottle · 0/2 | Both actors retracted before walking. One bottle fell during grasping. The other stayed upright and the actor stopped with three moves left. |
| Dial · 1/2 | An open fingertip pushed the pointer to 49.64° and withdrew cleanly. The other grip slipped before the target. Neither run tested opening a closed grip at the target angle. |
| Drawer · 0/2 | Both released the handle before reaching for the tin. Neither secured the tin, leaving the post-placement re-grasp untested. |

**Why a completed command can still miss.** In guided bottle trial 1, the [free wrist before closing](../runs/audit/8671d907bad82c9ebfb43a13a96e5f30/3f33a1f2bad16e30c09d9a6ceecb4ba2821cf07595ef3512a689fe12504a5528.jpg) showed the reaching hand beside the bottle. The [same wrist after closing](../runs/audit/8671d907bad82c9ebfb43a13a96e5f30/a571bf6a71d9c105705cb24a8d2bfa0c69ef76639deab64bb0fc6372ba820da2.jpg) showed the bottle on its side. The gripper reported 6 mm. Private analysis found that the preceding reach had already tilted the bottle about 13°. The actor saw the images and gap, with no access to that exact angle.

### Where to investigate a run

* `runs/<run>/` contains private setup, history, motion-only videos, results after Done and `exit.json` on normal shutdown. The supervisor's sequence includes Done. Do not count it as a movement.
* `runs/audit/<session>/events.jsonl` records the public tool catalog, requests, dispatches, terminal receipts, responses and errors. Image hashes identify the exact delivered JPEGs in the same directory. A normal disconnect links the audit to the private run.
* The experiment-specific observer also recorded `operator.npz` and `postrun.json`. These are private diagnostic outputs beyond the standard launcher. The guided batch checked 342 image deliveries. No trial exhausted either limit.
* Local evidence includes the [original 15 trials](../runs/blind-20261219-v02/report.md) under the older 180-second, 12-movement protocol, the [six-trial baseline](../runs/rgb-20261219-300s-20moves/report.md), the [guided comparison and replays](../runs/guided-20261219-300s-20moves/report.md) and [paired data](../runs/guided-20261219-300s-20moves/comparison.csv). Git ignores `runs/`. These links and the experiment-specific batch scripts are local to this Mac.

## 8. Continuing development

* **Change a tool** in [contracts.py](../src/unitree_g1_mcp/contracts.py). Trace validation through [server.py](../src/unitree_g1_mcp/server.py), [session.py](../src/unitree_g1_mcp/session.py) and [backend.py](../src/unitree_g1_mcp/backend.py). Regenerate the reference with `.venv/bin/python scripts/reference.py` and extend [contract tests](../tests/test_contract.py).
* **Change sensing** in [sensor_deck.py](../scripts/sensor_deck.py), [plant.py](../scripts/plant.py) and the public allowlist. Test missing, delayed and malformed inputs. Keep the original reference checkouts intact.
* **Next experiment** — estimate fingertip and object alignment from time-matched RGB and encoder readings. Test on recorded inputs with the room and evaluator unavailable. Measure missed closures, slips, release disturbances and full-task outcomes on unseen layouts. Count internal corrections separately if higher-level actions change the meaning of one move.
* **Physical transfer** — the current camera mounts, motor response, friction, noise and delay are simulation assumptions. A hardware project would need actual sensor calibration, a transport adapter, independently verified motion limits, communication-loss handling and an independent physical stop. The present simulator advances synchronously with its worker and can freeze on Done. A physical G1 cannot rely on either behaviour.
