# What each participant can know in v0.4

The rule applies to everything that chooses motion, including arm planning, balance, gripping, compensation, tracking limits, odometry, fall detection and stopping. The simulator needs the true world to generate the measurements and the physical consequences of actions. Its private evaluator can judge a claim. Neither supplies corrections to the controller.

| Participant | Input and computation |
| --- | --- |
| Codex | Reviewed task, public instructions, head and two wrist RGB images, measured joint angles, estimated jaw openings, drifting planar odometry, timing, receipts and its current episode's sensor history. Optionally selected excerpts of public readings and commands from one prior episode with a human annotation. No world coordinates, 3D viewer, depth, masks, landmark coordinates, score, object lookup or grasp flag. |
| System 0 | A command and 68 noisy measurements per sample. Known robot dimensions, nominal inertias, joint limits, controller parameters and pretrained SONIC-Gear weights. No camera, arena, seed, object, task, score, contact messages, perfect floating base or simulator orientation. |
| Trusted simulator | Sets up the initial stance, integrates dynamics, applies bounded actuator commands, simulates sensors and renders images. It owns the object poses, collisions, contact forces, camera transforms, random seed and evaluator. These stay here. |
| Trusted bridge and operator | The bridge checks permissions, frame age, generation, sequence and recording health. The operator controls setup, sees private evidence and can interrupt motion. Keep the observer link, operator desktop, reference material and logs outside acting sessions. |

## Selected experience

Only the trusted launcher selects a local bundle. The acting CLI receives a socket and the public responses. It cannot request an episode, path or range by name. Without a bundle, the bridge omits the memory tool and memory summary and rejects direct attempts to call the tool. Current `search_history` and `inspect_history` remain separate.

For separated ranges the exporter reads a single closed audit. It checks each range independently and saves only the requested ranges in chronological order. Each starts with the actual observation used to issue its first command. The summary identifies the breaks and maps every command to its own before and after views. The observation index continues across excerpts while each excerpt's clock starts at zero.

The [reader](../src/unitree_g1_mcp/experience.py) checks the task, command schemas, fixed sensor fields, JPEG format and image hashes. Each historical response is labelled `source=experience`. It has relative timestamps, a one-based index and no observation ID. It cannot create, renew, use or replace the current live ID. Normal timeouts still apply. The bridge strips old IDs, user text, recording state and budgets. The operator's video, simulator state and evaluator are outside the export path.

Use only locally exported, trusted excerpts. A hash checks consistency with the manifest. It does not authenticate an edited manifest or prove that the selected segment is representative. The choice of segment gives the agent a hint about what to study, and old RGB views may reveal stable features of a repeated layout. Report the selection and separate assisted results from fresh attempts. Keep any private scoring or diagnosis out of both the prompt and the bundle.

The optional `annotation.txt` is a separate human input, empty by default. The operator must limit it to observations and advice based on the robot's public evidence. The bridge validates text format and length only. It cannot detect privileged facts in prose. Codex receives the note with the selected excerpt in `get_task`. System 0 never sees the note. Exports always start with a blank note, even if the source session used an annotated excerpt.

## Inside System 0

[The worker](../scripts/system0.py) runs in a separate macOS process with Python isolated mode. The staged directory has four files, consisting of the controller, the Balance and Walk ONNX networks and an XML robot mechanism from a separate fixed source. Its tree includes joints and inertias. It has no scene, contacts, geometry, actuators, sensors or cameras. MuJoCo evaluates kinematics, Jacobians and unloaded static gravity on this local model. It never steps the simulated room.

[The sensor emulator](../scripts/plant.py) sends one little-endian 284-byte packet every 2 ms of simulated time. Four bytes select operation, side or joint, axis and coordinate frame. A double gives the requested amount. The remaining 68 single-precision values follow this order.

| Channel | Count | Fixed bias σ | Sample noise σ | Quantization step |
| --- | ---: | ---: | ---: | ---: |
| Body angles in rad | 29 | 0.00045 | 0.00009 | 0.0001 |
| Body angular rates in rad/s | 29 | 0 | 0.004 | 0.001 |
| Pelvis gyro in rad/s | 3 | 0.00035 | 0.002 | 0.0001 |
| Accelerometer in m/s² | 3 | 0.028 | 0.08 | 0.01 |
| Gripper motor equivalent in m | 2 | 0.00012 | 0.00006 | 0.0001 |
| Gripper rate in m/s | 2 | 0 | 0.0008 | 0.0005 |

These are engineering assumptions. They have no calibration against your robot. Independent Gaussian biases are sampled once per run. White noise is drawn before rounding. The first sample initializes the delay buffer. Later measurements are delayed by one 2 ms tick. State timestamps label the publication tick. Encoder values at publication typically represent about 4 ms earlier, including the final integration step.

The controller runs feedback at 500 Hz and evaluates one SONIC-Gear network at 50 Hz using six observations of 86 features. The 218-byte reply contains status, walking mode, 15 leg and waist torques, 14 arm position targets, 14 arm gravity compensation torques, two jaw efforts, estimated body state and signed heading error. A broken or delayed reply latches a fault. The simulator never switches to the original controller.

### Arm motor feedback

The arm joints use a simulated motor drive. The worker computes targets and unloaded gravity compensation from delayed measurements. At each 2 ms step the drive uses the latest local encoder sample to apply `gravity + Kp × (target − angle) − Kd × speed` before the usual actuator limits. This is the same noisy, biased and quantized sample that reaches the worker one tick later. Only the arm drives use the sample early. They receive no simulator position, velocity, contact or load data beyond their own encoder measurements.

This follows the command fields in [Unitree’s G1 example](https://github.com/unitreerobotics/unitree_sdk2/blob/main/example/g1/low_level/g1_ankle_swing_example.cpp) and the feedback calculation in [Unitree’s MuJoCo bridge](https://github.com/unitreerobotics/unitree_mujoco/blob/main/simulate/src/unitree_sdk2_bridge.h). A drive update every 2 ms with no extra local delay is an engineering approximation. Firmware timing, filtering, stiffness and damping have not been measured on a physical G1. Keep the existing sensor delay for the worker, including its tracking checks, walking and balance policies. Adding that same transport delay to the motor loop caused a sustained shoulder and wrist oscillation near full extension.

* Both soles are assumed level at startup. Gyro integration and a slow accelerometer correction estimate attitude. Weighted sole motion estimates travel without a contact switch. Odometry is zeroed after settling. Heading drifts. Foot slip, slopes, non-level starts and acceleration can corrupt these estimates.
* Repeated lateral walks share an estimated heading and position target. Both come from the controller's own odometry. The controller limits position corrections and extends heading feedback briefly into settling. The new walk distances rotate the odometry difference into the starting frame of that step. Accumulated heading error compares the final estimate with the controller's heading target. A small error can coexist with substantial drift relative to real landmarks.
* The wrist pose comes from measured angles and the estimated body frame. Arm feedback uses tracking error. Walking uses estimated distance and heading. The fall check uses estimated tilt and height. Collisions influence encoder and inertial readings through physics. No contact solver value, impact identity, exact displacement or external pose correction is read by the worker.
* Each simulated gripper has two slides with opposing axes. A MuJoCo joint equality couples their travel so the jaws stay centred under lateral loads. Only the two fingers on the same hand are linked. Objects can slip or fall through ordinary contact dynamics. The linkage uses a 4 ms time constant with critical damping as a simulation assumption. The slides' mean models one motor encoder per side. That estimate drives both fingers together. The public opening is a rounded conversion of that one noisy coordinate to 6–95 mm. A small opening cannot confirm that the robot holds anything. The mapping, gearing, compliance and rate need validation.

Unitree's G1 code demonstrates joint position and rate feedback. Its inertial message includes a gyroscope and accelerometer. The gripper service provides motor feedback. Sensor types alone cannot establish the accuracy, axes, latency, sampling frequency or firmware on a particular build. [G1 example](https://github.com/unitreerobotics/unitree_sdk2/blob/main/example/g1/low_level/g1_ankle_swing_example.cpp) · [IMU message](https://github.com/unitreerobotics/unitree_sdk2/blob/main/include/unitree/idl/hg/IMUState_.hpp) · [Dex1-1 service](https://github.com/unitreerobotics/dex1_1_service/blob/main/main.cpp) · [G1 variants](https://www.unitree.com/g1/)

## Images and tasks

[The renderer](../scripts/sensor_deck.py) uses the private world to expose three onboard RGB views at one capture time. Live and historical images are 640 × 360 with Gaussian blur, pixel noise, JPEG compression and at least 65 ms of wall-clock delay from the simulation snapshot to publication. Live and historical images are decoded and re-encoded at the bridge to strip metadata. History uses measured movement thresholds and random handles. Public searches run on projected fields only. The operator's 3D robot drawing uses encoder and pose estimates.

[The world builder](../scripts/world.py) varies placement, starting position and heading, lighting, camera mounting, field of view, mass and friction. Bottle size and trim and dial damping also vary. The private layout, motor noise and image noise use independent random streams. The coffee fixture is excluded because its lamp gives away an evaluator flag. The other three tasks share a kitchen. Randomized layouts are development cases. Reachability across all seeds and generalization to new environments are unverified.

## Action contract

1. A new observation replaces the prior live ID. A movement or Done consumes it before preflight. Unknown IDs never issue a POST. Live IDs expire after 30 wall seconds. A separate camera read can reopen the cached image without extending validity.
2. Immediately before acting, the server checks another live set. It rejects changes over 5° in any joint, 4 mm in either gap, 3 cm estimated translation, 4° estimated heading or a mean luminance difference over 12 on any 64 × 36 thumbnail. These are development thresholds. Small, local or occluded movements can go undetected. This comparison is unrelated to scene identity or scoring.
3. The server logs dispatch before posting once. A request expires after two wall seconds in transit. The supervisor checks the expected sequence and Stop generation at admission, and denies competing browser commands. One file lock excludes another cooperating bridge process. Stop takes a separate path and does not require camera feedback, an ID or a functioning log. The operator can stop even if the client serializes tool calls.
4. The bridge waits for the admitted sequence, matching command and terminal status. It waits up to 25 s for motion, then up to 4 s for a camera set at or after the fixed terminal time. It rechecks state and accepts at most 0.5 s of simulated skew. JPEG corruption, repeated identical views or missing sensors fail closed. A completed command can include an early stop or partial displacement. No distance is inferred from a requested distance. The original `estimated_change` uses the initial odometry frame. Wrapped heading differences near 180° are ambiguous.
5. A lost reply, cancellation during execution or ambiguous completion blocks further motion in that session. The bridge attempts an interrupt on uncertain movement. A post-motion camera failure preserves the receipt. Inspect it and observe again. Session restart generates new handles and never replays a command. If a process dies abruptly, an admitted action may still finish. The operator must reconcile an uncertain run before reconnecting. The simulator keeps balancing during delays and finalizes its own recording on Done or normal operator shutdown.
6. Done closes the action channel and waits up to 12 s for recording finalization. A missing or failed recording is separate from the private verdict. The total tool deadline is 48 s. A run with no executed movement can have an empty recording.

## Local isolation

The worker lacks network access, gets a minimal environment, and cannot read project or run contents through the tested paths. Its Python runtime and shared libraries remain trusted. The CLI runs from a temporary directory. Only the CLI, its packaged code-mode helper and the Unix-socket client can execute under the actor profile. The actor cannot connect to the simulator's TCP port or read the project and run canaries. The relay owns the capability, locks one run and starts a separate trusted MCP process. The launcher verifies denials and fails closed if the Mac sandbox is unavailable. The developer trial uses the installed CLI login and installation identifier. The user configuration, prior conversations and project remain hidden. The interactive pilot starts with a new profile and requires device sign-in.

The CLI can still offer built-in utilities including code execution in its JS runtime, patch, clock and collaboration tools. The operating system restricts their local access. Outbound HTTPS and DNS are allowed for login and model traffic. This shared Mac setup does not establish a malicious-client security boundary, eliminate timing channels, audit remote account context or provide the isolation of a separate locked-down host. Normal desktop MCP registration does not apply the actor sandbox. An evaluation requiring stronger guarantees needs independent host and egress controls.

## Simulation and hardware

The sensor path is testable without hardware. It remains an approximation. The cameras include two wrist mounts assumed in the proposed build. Motor behavior, noise, drift, delays, contact friction, compliance, dropped samples, lighting and gripper geometry have no matched physical measurements yet. The control clocks advance synchronously with physics. The simulator can slow down and freezes after Done. The physical robot cannot rely on those behaviors.

There is no hardware adapter or hardware enable command. A physical comparison would require a matching instrumented robot, calibrated mounts and motor feedback, timestamped replay, independent measurements of error, and paired trials on unseen scenes. A physical controller also needs its own verified command limits, communication-loss response, collision protection and independent stop. The simulator's Stop is a command interrupt only. A simulated result supplies no measured real-world success probability.
