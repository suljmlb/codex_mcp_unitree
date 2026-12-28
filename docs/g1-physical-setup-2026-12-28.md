# Physical G1 setup and walking report · 28 December 2026

[Full-day handoff](g1-lab-day-2026-12-28.md) · [Research checklist](sonic-preflight-research.md) · [Private attempt form](g1-trial-record-template.md)

**The lab operator confirmed that the G1 turned and walked.** The operator
reported that Q and E turned the robot, initially saw no response to WASD,
and later confirmed walking. We have no synchronized trace of the successful
walk, so its input sequence, gait, distance, speed, support load, interventions,
stop and recovery are unknown. Record this as a lab-operated observation.
No measured walking course, physical arm raise or can transfer was established.

This report covers the physical setup and NVIDIA deployment. The
[experiment log](real_physical_test.md) covers the earlier CPU checks,
[camera results](../results/2026-12-28/README.md) and arm simulations.
The [startup study](sonic-commissioning-2026-12-28.md) predates the walk.
Times are UTC. The lab clock was UTC+8.

## Physical setup

| Item | Evidence from this visit | Still to establish |
| --- | --- | --- |
| Body | Nameplate reads Unitree G1. Both arms were reported functional. Motor slots 0–28 reported voltage. Machine code 5 agrees with the installed NVIDIA 29-joint configuration. | The configuration is consistent with [G1 EDU](https://www.unitree.com/g1/). Exact variant, revision and firmware need the lab's device record. |
| Hands | The operator identified both gloved hands as passive dummy hands. No actuated Dex3 grasp was available. | Attachment dimensions, mass, inertia and wrist clearance. |
| Support | Front and side photos show an overhead crane, a sling above the shoulders, bent knees, feet at floor level and hands close to the hips. The team reported a supervisor and tested independent stop. | Photos cannot quantify weight on the feet or establish whether the crane or a person assisted the walk. |
| Space | The table, red can and green A4 sheet were used for vision. Later photos show more open floor around the body. The crane base, casters and tether remain relevant to the motion envelope. | Verify the full route, fall area, cables, rig travel and observer positions on site. |
| Link | Wired Ethernet to the G1. SDK2 body feedback on DDS domain 0. Head RGB came from PC2 over wired SSH. | Which controller owns the body before and after each attempt, including failed launches. |

At 06:45 a six-second passive check received 6,255 valid messages each on
`rt/lowstate` and `rt/secondary_imu`. The separate 08:45 identity review
used a subscriber only. It issued no robot command.

| Body observation | Distinct ticks | Sources | CRC failures | Machine code | Raw version words |
| --- | ---: | ---: | ---: | ---: | --- |
| 5 seconds | 243 | 1 | 0 | 5 | `[0, 0]` |
| 3 seconds | 146 | 1 | 0 | 5 | `[0, 0]` |

All 389 samples had voltage and temperature data from 29 motor slots.
The [Unitree feedback definition](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/unitree_sdk2py/idl/unitree_hg/msg/dds_/_LowState_.py)
separates machine code and version. The zeros give no usable firmware release.
The service status data observed also lacked a version. Obtain the installed
release and actuator revisions from the custodian without changing firmware.

### Head camera and time

The operator used the D435i color stream on PC2. With permission the team
temporarily paused the conflicting camera service for direct V4L2 capture.
The YUYV node was `/dev/video4` on this visit. Recheck ownership and node
assignment on reconnect. One shared, unmirrored 640 × 480 JPEG feed delivered
9.68–9.99 fps. The camera service's original failure remains unresolved.

PC2 was 124.384 s fast. An approved one-time correction brought the immediate
comparison within 8 ms. Continuous synchronization remained off. Check drift
again before correlating controller events and video. Camera continuity
during the later walk was not documented.

The operator completed 10 camera trials in 11 attempts. On first attempts
Codex matched 5/5 position labels and 4/4 visible placement labels. OpenCV
matched 3/5 positions. Both missed the repeated position trial. The separate
read-only MCP observation returned HOLD. [All attempts](../results/2026-12-28/camera_attempts.csv)
remain separate from the walking report.

## Which software was used

| Component | Workstation inventory |
| --- | --- |
| Lab repository | `real_physical_test` at `bf85e23774ce1bfeb409c9d39e40a1bf7f3a20bc` with local work during the later checks |
| Host | Ubuntu 22.04.5 x86-64, kernel 6.8.0-124-generic, Ryzen 9 9950X, 30 GiB RAM |
| GPU stack | GeForce RTX 4090 D, driver 580.159.03, installed CUDA Toolkit 13.0, TensorRT library 10.13.3 |
| NVIDIA controller | [GR00T-WholeBodyControl at b4cf756](https://github.com/NVlabs/GR00T-WholeBodyControl/tree/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy), directory `gear_sonic_deploy`, C++ executable `target/release/g1_deploy_onnx_ref` |
| NVIDIA Python environments | `.venv_sim`, `.venv_inference` and `.venv_teleop` used Python 3.10.20. MuJoCo 3.12.0, Pinocchio, Tyro and SDK2 imported in `.venv_sim`. |
| Separate benchmark runtime | Native build `7200476ee6c3c580`. The seven simulated courses used Decoupled WBC, called “SONIC-Gear” in the Monday menu. The operator used NVIDIA GEAR-SONIC v1.1 for the later deployment work. |

The host inventory describes files present at review time. The workstation
also had a separate tactile checkout. Keep build logs and executable identity
with each run to establish exactly which libraries and engines were used.

### Model paths and a disconnected check

Paths below are relative to the NVIDIA checkout's `gear_sonic_deploy/`.
The launcher appends `_encoder.onnx` and `_decoder.onnx` to a common prefix.

| Setting | Value checked on disk |
| --- | --- |
| Checkpoint prefix | `policy/sonic_v1_1/model` |
| Matching observation YAML | `policy/sonic_v1_1/observation_config.yaml` |
| Planner | `planner/target_vel/V2/planner_sonic.onnx` |
| Vendor examples | `reference/example/` contained 13 motion folders |
| Cached engines | `encoder_model_encoder.trt` and `policy_model_decoder.trt` in `policy/sonic_v1_1/` |

To compare local files without launching anything, run this from the lab
repository root. Adjust the NVIDIA path for another machine.

```sh
manifest="$PWD/results/2026-12-28/gear-sonic.sha256"
(cd "$HOME/Documents/GR00T-WholeBodyControl/gear_sonic_deploy" && sha256sum -c "$manifest")
```

The [six checksums](../results/2026-12-28/gear-sonic.sha256) cover both
models, the YAML, planner, policy header and local binary. A rebuild may
change the binary hash. Matching files alone cannot verify gains, firmware
compatibility or hardware readiness.

The installation already contained the model files. The launcher needed
the v1.1 checkpoint prefix and its matching YAML together. The default
`policy/release/observation_config.yaml` had different contents. Activating
a Python environment leaves the C++ launcher's relative paths unchanged.

## Lab-operated attempts and what went wrong

| Stage | Evidence | Interpretation |
| --- | --- | --- |
| First reported launch | The operator's terminal showed type 5, 13 parsed examples, a forward lunge paused at frame 0, then a missing `policy/release/model_decoder.onnx` and exit 134. | The release directory contained YAML files but lacked both ONNX files. The C++ exception aborted policy initialization before playback. The launcher warning allowed continuation. |
| Later wired deployment | A process check found the v1.1 model paths, V2 planner, `zmq_manager` and active input, planner, control and command-writer threads. The operator reported no response to gamepad START. | ZMQ expected a command message. The wireless START and SELECT buttons were inactive for that interface. Threads alone cannot prove policy activation. |
| Keyboard deployment | A foreground process used `keyboard` on the wired link. The operator reported Q/E turning and no initial WASD response. The process exited during inspection. | Normal mode handles heading on its own. Planner mode initially selects Idle, which also ignores translation. The saved output does not establish which state was active or why the process exited. |
| Later operator report | The operator confirmed that the robot walked. | The successful key sequence, exact process, travel, assistance and final control state are unknown. No independent observer measurement was supplied. |

Six ROS log filenames carry timestamps from 08:52:00 through 09:13:57 UTC.
Five logs were empty. One recorded a termination signal at 08:56:49.
These are process records only. They cannot establish a count of completed
walks or successful stops. The agent inspected files, processes and feedback.
The lab operator owned hardware actions.

### What the controls mean in this build

Use the selected input type printed by the deployment process. The following
is a reference for reviewing the session. The exact successful walk sequence
was not captured.

| Input type | Policy and mode | Movement and stopping |
| --- | --- | --- |
| [Keyboard](https://nvlabs.github.io/GR00T-WholeBodyControl/tutorials/keyboard.html) | `]` requests activation. Enter toggles Normal and Planner. Check for `Planner enabled` and `[Keyboard] motion name is planner_motion`, then check for any initialization error. | In the Locomotion set, `1` selects Slow Walk. W/S request forward/backward, A/D curve forward, comma/period sidestep, Q/E change heading. R resets planner momentum. O requests exit. |
| [Gamepad](https://nvlabs.github.io/GR00T-WholeBodyControl/tutorials/gamepad.html) | START requests activation. F1 toggles Planner. A plays the selected clip in Normal mode. | Left stick sets travel direction, right stick changes heading. L1/R1 cycle modes. L2/R2 adjust speed or posture height. B requests Idle in Planner. SELECT requests exit. |
| [Interface manager](https://nvlabs.github.io/GR00T-WholeBodyControl/tutorials/manager.html) | `manager` supports keyboard and gamepad switching with `!` and `@`. Keyboard-only input lacks this switch. | Switching resets the planner and reference state. Do not assume continuity across the switch. |
| `zmq_manager` | External commands control start and stop. | This build also handles terminal O for software exit. Gamepad SELECT cannot serve as the stop here. |

**Key release can leave a walking request active.** The installed
[keyboard handler](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/include/input_interface/keyboard_handler.hpp#L619-L641)
multiplies momentum by 0.999 each input tick. From 1.0 it takes 2,302 ticks
to cross 0.1, about 23 seconds at the nominal 100 Hz. The movement request
can retain its selected speed until then. This calculation describes the
software and gives no measured stopping time or distance. In Normal mode
R returns the reference to frame zero. Exiting control requests damping
and may remove standing support. Keep an independent stop under operator control.

## What to carry into the next session

1. **Establish the starting state.** Confirm the current control owner,
   support load, foot loading, independent stop and recovery procedure.
   The [installed startup sequence](sonic-commissioning-2026-12-28.md#why-a-longer-delay-would-not-solve-startup)
   can release a previous mode before checking files. Once initialized, it
   commands all 29 joints toward default posture before policy activation.
   A crash or paused reference leaves physical state uncertain. Avoid a
   second controller, a restart to reset posture or a retry of an uncertain action.
2. **Resolve clearance and profile questions.** All 16 earlier simulated
   transitions from measured poses predicted contact with approximate
   hands and support. The [wrist and hip study](../tracking_lab/LEFT_ARM.md)
   cannot establish actual contact. Verify both sides with the rig supervisor
   and have the controls engineer check the exact policy, motor scaling,
   limits and gains against the installed firmware. The lab has no documented
   sign-off in this record.
3. **Keep the experiments distinct.** The three stationary raises and reaches
   ran in MuJoCo. Offline clips comprised a 16 s neutral and three 26 s
   references named `left_out`, `right_out` and `both_forward`. Each arm
   clip requests 12 s neutral, 5 s to move 20°, 2 s hold, 5 s return and 2 s
   settling. They are separate from the 13 vendor examples. Motion Lab's
   Pause, Resume and Stop controls affect simulation only.
4. **Capture the next approved trial from before startup through recovery.**
   Keep UTC timestamps, revision and binary hash, model configuration,
   input mode, planner state, actual joint and IMU feedback, operator
   interventions and synchronized independent observations. Measure travel,
   heading, drift and stopping separately. Record whether the rig carried
   weight. Preserve unsuccessful attempts too.

Private evidence remains with the lab under `monday/runs/`, including
`sonic-sensor/20261228T084552Z-identity-VGegQz/review.md`, the earlier
[study folders](sonic-commissioning-2026-12-28.md#evidence-and-naming),
camera attempts and simulation traces. Keep photos, raw logs, calibration,
credentials, network addresses, compiled engines and dashboard links outside Git.
