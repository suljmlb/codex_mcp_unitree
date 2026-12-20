# Unitree G1 MCP · simulation v0.3

Codex controls a simulated 29-joint Unitree G1 with two Dex1-1 grippers, a head RGB camera and two wrist RGB cameras. The wrist cameras are part of the proposed build. Confirm the equipment and sensor access on your particular robot.

**Both levels use simulated onboard measurements.** Codex can look at the three views, read joint angles and estimated jaw gaps, and check how far the robot thinks it has moved. System 0 runs SONIC-Gear Balance and Walk and controls the arms and grippers using encoders and an inertial measurement unit (IMU). Neither receives the actual object locations, robot pose, contacts, grasp status or score.

For example, a closing gripper can stop short. Codex sees the gap estimate and the images. System 0 measures how the motor moves. Both can mistake a collision for a grasp. That uncertainty is deliberate.

[Operating guide](docs/agent.md) · [13 default tools and one optional read](docs/tools.json) · [Sensor assumptions and limits](docs/boundary.md) · [Test evidence](docs/verification.md)

The [handoff summary](docs/handoff-summary.md) and [engineering handoff](docs/unitree-g1-mcp-handoff-2026-12-19.md) describe the v0.2 baseline. Keep both outside the acting session. The v0.3 bridge adds [opt-in cross-episode memory](#opt-in-cross-episode-memory) and retains the same sensor-only simulator and System 0.

## Run on this Mac

This checkout has a Python 3.11 environment. To rebuild it run `uv sync --locked`. Keep the private reference assets listed below in place. The local simulator, controller and MCP work without an external model. Running the pilot or a live trial sends task text, simulated RGB and robot readings to Codex and can use your account quota.

In one terminal start a fresh episode.

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
./simulate
```

The default task uses a bottle and a blue mat. Other choices are `./simulate --scene dial`, `./simulate --scene drawer` and `./simulate --scene navigation`. The layout changes on each launch. The optional operator flag `--seed 123` repeats setup for debugging. The optional `--max-motions 20` caps admitted movements. Timing and model decisions can still vary.

Open the private observer link yourself to watch, view History and interrupt movement with **Stop action** or Esc. Keep the link, project, operator screen, this README and run files away from the acting model. Browser controls other than Stop are locked. Leave the simulator running.

In another terminal start an acting session.

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
./pilot --act
```

Follow the Codex device sign-in for this temporary profile. The interactive CLI handles approvals. Running `./pilot` alone offers just the five read tools for a sensor check. Each launch uses an empty home and discards it on normal exit. For a clean first attempt use a new simulator with no previous actor. Set the same `--port 8772` on both commands if 8771 is occupied.

Exit the pilot to detach. No permanent registration is made. Gravity, balancing, any admitted action and recording can continue after disconnect. Use the observer to interrupt movement. End the simulator with Control-C and wait for recording to finish. Done is terminal and hides the verdict. Start a fresh simulator for the next attempt.

## Task guidelines

`get_task` returns the matching text file as `task_guidelines` alongside the goal and general sensor guide. Both the interactive pilot in action mode and automatic trials ask Codex to follow it. These are instructions for the agent. The controller does not enforce them or gain access to the files.

The shared [recovery instructions](src/unitree_g1_mcp/guidelines/recovery.txt) are included in `guide` for every task. After a confirmed miss, inspect fresh views and try an adjusted approach while feedback remains reliable. A prediction about running out of moves is insufficient reason to quit. Unknown command outcomes and operator stops still take precedence.

The [repositioning guide](src/unitree_g1_mcp/guidelines/reposition.txt) calls for releasing handles and returning both empty hands to the ready pose before stepping. Bottle transfer allows a short sideways step during placement with the load secure, the carrying elbow bent and the free arm tucked. Navigation requires carrying the bottle while walking, so it has separate travel instructions. **`neutral_pose` opens both grippers.** Use it only with empty hands and a clear path.

* [Bottle transfer](src/unitree_g1_mcp/guidelines/bottle.txt) uses the free wrist to check alignment and shortens each reach near the bottle. During transfer, the agent checks for several centimetres of clearance below the bottle and verifies that the base rests flat before release.
* [Dial rotation](src/unitree_g1_mcp/guidelines/dial.txt) separates opening the gripper from withdrawing the arm.
* [Drawer storage](src/unitree_g1_mcp/guidelines/drawer.txt) keeps the feet still while holding the handle. The agent releases the handle before repositioning or transferring the tin, clears the rim during transfer and re-grasps from a settled stance after placement. The drawer front and a fixed cabinet rail hide the tray when shut. Compare the seam with the initial closed view too, since the tin can disappear before full closure. The evaluator still requires a gap of at most 1 cm.
* [Bottle navigation](src/unitree_g1_mcp/guidelines/navigation.txt) asks the agent to pick up the bottle, turn to find the green A4 sheet, carry the bottle with bent elbows, then place it upright on the sheet.

Edit the packaged text files before launching a new session. Keep them independent of any layout, private simulator data or previous run. Rebuild the wheel if using a packaged installation.

## Bottle navigation

Start the simulator with `./simulate --scene navigation` and use `./pilot --act` in a second terminal. For one automatic attempt run the following command on its own.

```sh
.venv/bin/python scripts/trial.py --live --scene navigation
```

The bottle starts on the island in front of the robot. A flat green A4 sheet (297 × 210 mm) sits across the aisle, out of the starting view and beyond arm's reach. Each launch samples a new centre within a 46 × 6 cm patch of clear counter. The paper stays fixed during the episode. Only the operator can set a replay seed.

The task gives a nominal bottle width of 52 mm, like a measurement supplied by the operator before a trial. It stays the same across layouts. The actual diameter varies.

The [private evaluator](scripts/navigation.py) checks for a two-finger lift near the pickup point, then a clear line of sight to the sheet's centre from an RGB camera. This measures visibility. It cannot establish what the agent recognized. From that sighting the robot must move at least 40 cm closer while maintaining its grasp. At `done`, the whole base must fit on the paper and touch it. The bottle must be upright, released and at rest. A bottle overlapping the edge fails. The original blue-mat test keeps its existing scoring rule.

The goal and guide give the actor no target location, route or intermediate score. The simulator checks visibility and contact privately. The MCP tools, RGB inputs and System 0 controls are unchanged.

## Camera inputs

All three cameras supply RGB only. Depth and segmentation rendering are disabled. The simulator rejects frames outside the 640 × 360, three-channel, 8-bit format before producing observations, history or video. The bridge accepts only RGB JPEGs from the head and two wrist cameras. System 0 uses inertial and motor measurements and has no camera stream.

## One bounded live trial

From this checkout, `.venv/bin/python scripts/trial.py --live` explicitly authorizes one automatic attempt with the installed CLI's existing ChatGPT login. It starts its own random bottle episode. Append `--scene dial`, `--scene drawer` or `--scene navigation` to change the task. All four tasks allow **100 movement commands** per automated trial, with an **11-minute (660-second)** time limit.

The timer includes CLI startup, reasoning, waiting for the model and executing commands. Every admitted movement consumes one slot, including a failed attempt. Observations, rejected requests, Stop and Done do not use movement slots. The launcher scopes tool approvals to this simulator for that invocation. It does not need a running simulator or a separate pilot. Run this only when you intend to send simulated sensor data to the model service.

The CLI ignores user configuration, uses an ephemeral session and writes its working database and log inside a temporary folder. Access to the existing Codex home is limited to the CLI's login and installation ID. The interactive pilot avoids this exception by signing in again. Both approaches use a local macOS sandbox. See [isolation limits](docs/boundary.md) before interpreting results.

## Opt-in cross-episode memory

By default each attempt starts without prior experience. An operator can save one contiguous excerpt from a closed session and select it for another attempt at the same task. For example, replace `EPISODE_ID` with the private episode ID printed by the earlier trial.

```sh
.venv/bin/python scripts/export_experience.py --episode EPISODE_ID --from-move 72 --to-move 78 --name placement_001
.venv/bin/python scripts/trial.py --live --scene bottle --model gpt-6.3-astra --reasoning-effort high --experience placement_001
```

Omit `--experience placement_001` to run the control condition. The excerpt never selects the layout. The normal launcher still randomizes it. The model and effort flags apply to one invocation. Without them, the CLI selects its model and the trial uses medium effort.

The [exporter](scripts/export_experience.py) uses the MCP audit. It saves the observation used for the first command, each returned live observation and any extra live observations in between. It verifies the request against the input observation and the public receipt for each movement. A failed motion with a confirmed response is valid evidence. A missing response, ambiguous session or existing output folder stops the export. Store these private files in the ignored `experiences/<name>/` directory.

With a selected excerpt, `get_task` adds the chronological commands and receipts, indexed by their before and after views. `inspect_experience(index=1)` reads the first historical set of RGB images, encoder readings, jaw gaps and estimated odometry. Later indices include any command that produced that view. The trial asks Codex to review all sets before getting a fresh live observation. These reads take time within the 660 seconds and cost zero movements. The excerpt also goes to the model service. System 0 receives the same sensor and command stream as before.

This is an assisted attempt. A person chooses what to show. There is no automatic retrieval, command replay, policy training or accumulation across trials. See the [data boundary](docs/boundary.md#selected-experience) before comparing an assisted attempt with a blind one.

## What runs where

```text
Restricted Codex CLI ←→ Unix socket ←→ trusted stdio MCP
                                            ↕ guarded loopback
Operator observer and Stop ←→ simulation, camera renderer and private evaluator
                                            ↕ binary sensor and command stream
                                  separate System 0 process
```

* [world.py](scripts/world.py) builds the private scene and separately exports a fixed model of the robot alone. [plant.py](scripts/plant.py) emulates physical sensors and motors. [system0.py](scripts/system0.py) receives a fixed 284-byte message, estimates motion, runs the ONNX networks and sends motor commands. The [arm drives](docs/boundary.md#arm-motor-feedback) apply feedback locally with noisy encoder readings. The worker receives the same readings one tick later.
* [sensor_deck.py](scripts/sensor_deck.py) renders delayed RGB and records the episode. [supervise.py](scripts/supervise.py) accepts only the guarded local connection and an operator Stop. [isolation.py](scripts/isolation.py) checks file and network denials before launching the actor.
* [backend.py](src/unitree_g1_mcp/backend.py) refuses legacy episodes, detects a changed run and takes an exclusive writer lock. [session.py](src/unitree_g1_mcp/session.py) checks fresh observations and records command receipts. [observations.py](src/unitree_g1_mcp/observations.py) projects permitted readings and strips image metadata.
* Private `runs/<run>/` contains setup, History photographs, RGB video, a result on Done and a summary on normal shutdown. `runs/audit/<session>/` stores the tool catalog, requests, dispatches, receipts, responses and delivered images. Git ignores this storage.
* Replay keeps pauses at 12.5 fps while either measured jaw gap is below 90 mm and for two seconds afterward. This preserves slips during deliberation even when the fingers close on empty air. Outside that interval the replay skips idle time. The timestamp shows simulation time.

The [direct stdio example](docs/codex.example.toml) is for development only. It does **not** restrict a desktop chat's other tools or history. Remove just that TOML section to detach. If you previously added a user-level registration yourself, use `codex mcp remove unitree-g1-sim` to remove that registration.

## Recovery

| Symptom | Operator action |
| --- | --- |
| `simulator_unavailable`, `unsupported_episode` | Launch this checkout's v0.2 simulator and verify the port. |
| `busy` | Wait for the current command or close a competing client. |
| `stale_observation`, `camera_unavailable` | Review the last receipt and obtain a fresh observation. A long approval delay can expire an ID. |
| `episode_changed`, `outcome_unknown`, `operator_required`, `stop_unconfirmed` | Interrupt via the observer if needed. Check the run and audit before restarting. Never repeat an uncertain movement. |
| Worker, camera, audit, sandbox or recording failure | End the run and resolve the failure. The launcher has no unrestricted fallback. |

## Reference dependencies

Validated on Apple silicon using Skydive `6e45d75e6b78ebba49f20f48c9bccdad07c5c7ae` and Astra robot harness `8f4aeb524c8587dc9e776c9f2bccc395dee2bf15`. Keep the supplied assets and symlinks intact. The wrapper uses these defaults, overridable by the operator.

| Variable | Default |
| --- | --- |
| `G1_CONSOLE` | `~/Desktop/unitree_skydive` |
| `G1_HARNESS` | `~/.codex/worktrees/g1-cross-episode/astra-robot-harness` |
| `G1_PYTHON` | `$G1_HARNESS/.venv-mac/bin/python` |
| `G1_THREE` | `~/Desktop/homebody-stanford/homebody/docs/scripts` |

The simulator needs CGL, the GEAR ONNX weights, the Mac scene and both kitchen asset directories. The project environment needs none of those to list tools or run offline tests. The editable install used by `uv sync` finds this project's `runs/` independently of the Codex working directory. For a wheel install pass `--run-root /absolute/path/to/runs` to the MCP process.
