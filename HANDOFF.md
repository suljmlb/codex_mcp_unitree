# Linux Codex handoff · Unitree G1 · Monday 28 December 2026

You are the engineering agent helping the operator at a rare lab session. First find the working copy in use, inventory the laptop without connecting to the robot, and give the team a short readiness report. Then help them get the strongest independently measurable result the available equipment supports. Keep the camera session open between trials. Save partial results if a later stage is blocked.

**Repository** — [suljmlb/codex_mcp_unitree on physical_benchmark](https://github.com/suljmlb/codex_mcp_unitree/tree/physical_benchmark). This document can travel by itself. If it is all you have, clone the branch below. If someone already started the USB launcher, use its printed working directory. Do not start a second session on the same robot.

**Operator boundary** — You can inspect code, run offline diagnostics, explain problems, prepare changes on a disconnected copy and analyze logs. A trained person at the G1 owns the physical support, clear area, independent stop, robot mode, activation, hand calibration, control authority and recovery. Never enter operator confirmation phrases for them. Never start real control as a diagnostic, drive through raw motor topics, or retry an uncertain movement. Starting the real controller alone can release an existing mode and move the fingers. Closing a terminal, losing a network link or requesting a software stop does not guarantee a physical stop.

## What we want to learn

| Question | Evidence to collect |
|---|---|
| How well does System 0 perform whole-body control? | Quiet stance and balance during planner delays, sensor gaps, commanded versus applied speed, measured travel, lateral drift, yaw, tilt, actual stopping, intervention and repeatability. |
| Can live Codex use the head RGB camera to choose an appropriate action? | First-answer accuracy, abstentions, false positives on the absent object, decision latency, expiry and whether action requests match the current scene. |
| Can the Codex MCP/harness approach make the robot complete a task such as picking up and placing a bottle? | Separate visual decision, authorized command, observed lift, retention, release and final state. State exactly which interface ran and what a human supplied. |

**Object choice.** Bottle pick-and-place is the original research target. The current physical benchmark uses an empty, dry, undented red Coca-Cola can and one matte green A4 sheet, as requested for Monday. The can starts upright to the left of the page in the image. The historical simulations used different hands, fixtures and objects. Never apply their joint values to hardware. If a bottle is the only object available, label it as a separate experiment. Before any bottle trial, adapt the prompts and image checks in `vision.py`, `task_vision.py`, `targets.py` and `benchmarks.py`, add positive, absent and ambiguous test images, review the new size, mass and grasp with the operator, and prepare a new grasp and run empty verification. A bottle does not qualify as a successful can trial.

**Priority for Monday.** Use the live Codex agent via **m**. Start with **L → 1**, then **L → 9** for the offline physics run. Use **L → 2** and **m → 4** to try actual Codex on a simulated head frame. There is no arm or finger teaching step on the primary physical route. After commissioning, the operator sequence is `check → park → plan → dry → mcp`. In the camera menu respond to **each** invitation with **m → 3 → c**. Planning consumes one approved photo. The separate execution trial consumes up to two. See section B before use. The walk is separate under **a**.

## Choose one working folder

**From Git**, use a writable local disk on the Linux laptop. Open a terminal as a normal user.

```sh
git clone --single-branch --branch physical_benchmark https://github.com/suljmlb/codex_mcp_unitree.git
cd codex_mcp_unitree
git status --short --branch
git rev-parse HEAD
sh monday.sh --check
```

If the Git checkout is already present, check the branch and local changes before doing anything. If the checkout has local work or runs, use a separate fresh checkout if needed. Avoid resetting or cleaning it. The root launcher delegates to `monday/monday.sh`.

**From USB**, run `sh monday.sh` beside `START-HERE.txt` on the transfer drive. It checks the ZIP and prints the private local `~/G1-lab-…/G1-Monday` folder. That local folder contains `laptop.py`, `TASKS.md` and the other active files. Reopen the local copy for later work. Starting from the drive again creates a different working copy. The adjacent `G1-Image` link points to the USB cache. Leave it connected for setup.

**Git with the USB cache** is also supported. In the checkout root, if `G1-Image` is absent, replace the example path with the actual mounted directory. The name must be exact. Leave any existing cache untouched.

```sh
ln -s "/media/USER/DRIVE/G1-Image" G1-Image
sh monday.sh --check
```

**For the commands below, work in the directory containing `laptop.py`.** This is `monday/` for Git or the printed local `G1-Monday/` for USB. All logs are under its `runs/`. There is no need for the private Mac simulator, zsh, Conda, a globally installed SDK, or a Git LFS checkout for this path.

## First ten minutes

1. Ask the operator to identify the G1 revision, 29-joint body, hands, available controller, head color feed and approved network adapter. Confirm who owns the stop and what recovery looks like. Check whether uploading individual photos to Codex is permitted. Never collect passwords or sign in on an untrusted laptop.
2. Run the passive checks below. Collect the Python version and architecture, free space on the Docker disk, GPU and driver, Docker access, actual network interface names and the printed check results. Keep local addresses and preview URLs out of public logs.
3. If the laptop cannot run this controller, immediately use the camera benchmark or score a lab-operated trial. Avoid spending the session reconfiguring a shared machine. If there is no internet, capture labeled photos locally and use the color baseline. If there's no camera, try the synthetic rehearsal and measure a lab-run walk.
4. Keep the operator's existing working setup intact. Do not install drivers, restart Docker, change IP addresses, kill an existing controller or take over the camera without the site's agreement.

```sh
pwd
uname -m
python3 --version
df -h .
sh monday.sh --check
python3 -B g1.py doctor
python3 -B -m unittest -q
```

The tests use synthetic inputs and mocks. Report skips explicitly. The menu runs with Python 3.9+. For the portable controller use local x86-64 Linux. NVIDIA recommends Ubuntu 22.04, an NVIDIA GPU with driver, Docker Engine and NVIDIA Container Toolkit. Docker must work for the normal account with a local Unix socket and GPU access. Budget about 50 GB on the Docker disk including import overhead. Useful individual checks when installed are `nvidia-smi -L`, `docker info`, `ip -br -4 addr` and `df -h`. These commands cannot establish safe control.

## Prepare and rehearse

From the active kit folder run `sh monday.sh`. Use **L** from the main menu each time to return to laptop setup. Use **q** at a submenu to go back. The opening screen is passive.

| Selection | Meaning and expected result |
|---|---|
| **L → 1** | Reuse the pinned Docker image, import the local cache after full verification, or offer an online pull. Verify the small runtime ZIP. Build a separate patched source tree. Test GPU access, imports, the SDK path, both models, 43 actuators, guarded timeouts and option parsing with robot networking disabled. Read the printed `REVIEW.diff` and `decoupled_wbc/control/task_guard.py` with the operator. |
| **L → 2** | Set up the Linux Codex CLI if missing and sign in for this menu session. The menu creates a temporary `CODEX_HOME` separate from this engineering agent. A login in another shell may be invisible. Quit the main menu normally and sign out in the browser on the borrowed machine. |
| **L → 3** | If needed, add local OpenCV and NumPy. USB wheels cover Linux x86-64 CPython 3.10, 3.11 and 3.12. The online fallback uses a local virtual environment. Host diagnostics can say ROS or SDK2 is missing while the prepared container has them. |
| **L → 9** after **L → 1** | Rehearse the complete red can path in MuJoCo with fixed image selections and robot networking disabled. Expect `PASS IN SIMULATION`. It can take a minute. |
| **m → 4 → c** after **L → 1** and **L → 2** | With permission, have live Codex choose two image points over MCP from the included simulated head photo. A proposal runs the same isolated physics test. HOLD skips it. No real camera or robot required. |
| **m → 1** | Verify a real MCP SDK client, stdio server, JPEG round trip and rejection of a replay action. No model or robot call. The USB cache supplies Python 3.11 and dependencies. A Git-only copy offers a pinned download of about 50 MB. |
| **m → 2 → c** after opening a feed | Start the actual Codex CLI participant with observation tools only. Verify the MCP audit has a task, an observation and the matching head JPEG. First try **2** for replay, then **1** for the real stream. Authorize one photo per trial. |
| **2**, then **4** | Replay six simulated views. For one current frame choose local color first. Codex requires specific permission to send one image. This replay cannot authorize motion. |
| **a → 3** | Run the accelerated command rehearsal, including simulated tracking, grip and release feedback. It exercises the software without a robot or a real dynamics loop. |
| **L → 5**, then **L → 7** | Start the isolated headless NVIDIA simulator and its task terminal. Leave the replay open for the zero check. Have the operator use NVIDIA's normal simulation activation procedure. Verify interruption, signal loss and recovery in isolation. Close both simulation panels before hardware use. |

A supported desktop opens separate panels. Otherwise the launcher prints the command to run in another terminal. Keep the camera process in the first terminal. Simulated controller networking is isolated. Never connect that simulator to a robot. The replay pictures are independent of simulator motion. A replay can supply the zero check but cannot authorize `short`, `walk` or `pick`. The disconnected rehearsal covers those command sequences separately. No bundled test proves physical safety.

Useful isolated checks, with the optional packages available in the invoking interpreter, include

```sh
python3 -B rehearse_tasks.py
python3 -B field.py demo runs/synthetic
python3 -B field.py ledger runs/synthetic
# Only if the adjacent G1-Image cache is present. Reads about 10 GB.
python3 -B offline_image.py
```

After L → 1, the prepared source is in `runs/laptop/<signature-prefix>/`. The first 16 characters of the `signature` in `runs/laptop/ready.json` identify it. The original tree is kept alongside the reviewed tree. With NumPy, SciPy and OpenCV available, run `python3 -B guard_check.py runs/laptop/<signature-prefix>/original` with the actual folder name. This isolates NVIDIA policy selection and interpolation and substitutes timing and inference. Source or image changes require preparation and review again.

## Connect the head camera once

The only visual input is head color. Balance and tracking still require encoders and inertial readings. Keep people and private material out of photos. Get the operator's actual head device, stream and login. Keep the wired robot network isolated and maintain separate internet connectivity for Codex if approved. NVIDIA gives `192.168.123.222/24` as a host example and Unitree commonly uses `192.168.123.164` for PC2. Confirm addresses and prevent conflicts with the lab. The launcher does not configure the network.

| Main menu | Use when | Motion eligibility |
|---|---|---|
| **1 → 1** | SSH login to the G1 development computer. Verify the host fingerprint with the lab. The laptop sends a temporary Python reader over SSH. PC2 needs Python 3, OpenCV, camera permission and either a known color video device or the RealSense library for the D435 fallback. Enter credentials only at SSH's own prompt. | Eligible after validation |
| **1 → 3** | ROS 2 raw RGB8 or BGR8 topic. Source the lab's ROS environment before opening the menu. The host needs rclpy, sensor_msgs, NumPy and OpenCV. Select the actual head topic and confirm a single publisher. | Eligible after validation |
| **1 → 5** | Head camera directly connected to the laptop. Inspect the video device names. Verify visually that it is the head color feed. | Eligible after validation |
| **1 → 2**, **1 → 4**, **4** | Existing TeleImager, compressed ROS, or a saved JPEG. Respect the service that owns the device. | Observation only for these sources |
| **2** | Six simulated JPEGs. | Replay only |

Press **t** to measure fresh frames and longest observed gap for three seconds. Verify a live, unmirrored view, synchronized wall clocks and the actual camera-to-table view. SSH and USB stamp frames when the reader obtains them. They do not prove sensor exposure time. A changed image must keep arriving. Hardware checks reject a frame more than 0.5 s old or over 0.1 s in the future. Check clocks, buffering and the stream if that fails. Do not disable freshness checks. **Enter** saves locally, **x** closes a feed. The local browser preview is view-only.

### Test recognition without any motion

With the operator keeping the robot stationary, place the can relative to the green paper in this order as seen in the image. **Right, left, absent, left, right.** Keep the page visible. Use **3**, then the desired method. Method 1 asks Codex, 2 runs local color detection, 3 saves a labeled set for later. Each approved Codex photo requires **c**. Saved sets can be rescored through **3**. A wrong label, uncertainty or failed request is a miss. Report the first five answers, correct count, false positives on absence, latency and camera continuity. The color baseline does not verify the brand.

Use **a → 5** for a local walking layout check and **a → 6** for the can and paper. No movement is sent. As a separate classifier experiment, with sharing permission, **a → 1 → c** or **a → 2 → c** asks for a single walk or transfer decision. A live positive proposal can become actionable in the matching operator session. For perception-only work leave the task terminal closed. A model refusal or HOLD must never be turned into an action.

## Physical operator sequence

Read `TASKS.md` in the active kit and review the staged changes before any physical trial. The operator must approve the exact body and hand variant, joint directions and limits, recovery method, physical support, clear work area, dedicated wired interface, independent tested stop and exclusive control of one robot. Verify reliable balance, actual stopping and loss handling under site procedures. Never deliberately disconnect a moving robot. If these checks cannot be completed, continue with observation and measurements.

1. **Keep three roles distinct.** The main menu owns the camera and Codex session. The controller panel runs WBC. The task panel sends bounded requests to that controller. Keep all three in the same working copy. Avoid a second goal publisher, keyboard driving or another controller during a trial.
2. **Controller panel, L → 6.** The lab operator selects the confirmed wired adapter and either `body` for hands-disabled walking or `dex3` for both hands. A six-second subscriber check reads body state, the second IMU and enabled hands. Packet counts cannot identify the robot or validate safe commissioning. Stop before the separate startup confirmation unless the operator is prepared for immediate movement. NVIDIA's real startup can release an existing control mode and calibrate fingers. Let the operator commission balance under support.
3. **Task panel, L → 8.** With a fresh eligible camera and stable controller, verify printed mode, hands and identity. The operator follows the prompts and runs `check` first. A zero-navigation command deliberately expires. Verify the response and idle stance. This proves only that the receiving software acknowledged expiration at zero. It does not measure physical stopping.
4. **One decision at a time.** After the preceding trial finishes, request a fresh Codex photo in the camera menu, inspect the selected and live views and obtain human confirmation at the task terminal. Each positive decision is tied to a camera session, capture timestamp, digest, trial type and one-use ID. It expires 25 s from capture, including model and review time. Failed, changed or expired choices require a new reviewed observation. Never rush operator review to beat the timer.

### A. Measure straight walking

Tape the A4 sheet upright in portrait orientation on a board centered beyond the clear lane and the stopping area. Keep the floor visible. Show exactly one target. A solid blue square is a supported alternative. No blue marker is needed when using green. The visual check monitors loss, color change and lateral drift. It cannot measure distance, steer or see every obstacle.

- Mark starting foot positions. Run **a → 5** and check the lane. Ask with **a → 1 → c**. On ADVANCE the operator can choose `short` for a nominal 10 cm. Measure the actual stopping point and heading. Verify physical stop and stance before proceeding.
- Only after that verification, request another fresh ADVANCE for `walk`, a nominal 50 cm. Both are straight velocity profiles capped at 0.10 m/s. The distances are integrals of requested speed. They do not represent measured travel.
- Use the midpoint of matching foot marks at start and finish. Record forward and left displacement in cm and heading change in degrees, left positive. Record the short result on paper and use **5** for the 50 cm scorecard. The proposed 50 cm target is endpoint error `hypot(forward_cm - 50, left_cm) <= 10`, absolute heading error at most 10° and no intervention. These are scoring criteria. They confer no safety clearance.
- Any walking attempt invalidates the table profile. Only set up the table after completing walking.

### B. Measure stationary pick-and-place

**Main path without pose teaching** — Use the reviewed controller with a commissioned 29-joint G1, two working Dex3 hands, the lower-body waist layout and the default low-elbow reference. The operator must verify finger directions, offsets, telemetry, motion clearance, the stop and recovery plan and the lab-approved finger effort limit. Only proceed under the lab's physical support and isolation procedures. If anyone needs to place, remove or retrieve objects, the operator first secures the robot using the site procedure. Never reach into an active workspace. Losing stance, controller state or camera session means starting the checks again.

1. **Clear the area before the table goes in.** Finish walking first. On the real task panel after `check`, the trained operator selects `park` and reviews the prompt. This is a real five-second motion of **both** arms from the default reference with fingers open and navigation at zero. It leaves the workspace visible. Confirm a steady stance with level, parallel feet. The can transfer itself uses the left arm and hand.
2. **Set up the measured station below.** Keep the camera fixed and unmirrored. Verify the whole upright can and all four green corners are visible in **a → 6**. Use a clear, level, rigid surface with no other objects. If needed use a different table. Do not improvise a raised platform. The detector uses the green rectangle for metric scale and the can silhouette for localization. The additional paper guide is for people.
3. **Plan with Codex.** On the task panel select `plan`. For a measured standard setup enter the tabletop height in millimetres. Otherwise enter all five measurements. Supply the lab-approved conservative absolute left finger effort ceiling in Nm. Never use a simulation value as a hardware limit. Independently check the printed estimate against the can centre to within 3 mm. After verification the panel waits up to 180 seconds. In the camera menu choose **m → 3 → c** with permission to share one photo. Codex chooses `hold` or calls `plan_grasp` with the can centre and a landing point. The planner tests the resulting path before offering `dry`. This request cannot start a motion. Review the profile and all simulated outcomes.
4. **Rehearse empty.** Have the operator safely remove the can, keeping the page and reference spot fixed. Select `dry` and review before approving. This sends a real, full arm and hand trajectory with no object. Inspect actual clearance throughout, especially approach, wrist height, closing, withdrawal and return. Only the operator can confirm `verified`. The recorded empty closure and late grip readings must agree with simulation and differ sufficiently from predicted loaded values. An indistinguishable grip blocks transfer.
5. **Request one loaded attempt.** Have the operator restore the same undamaged empty can precisely. Confirm the scene and that everyone is clear. Select `mcp` on the operator panel, then **m → 3 → c** again in the camera menu for a fresh participant and up to two photos. The live Codex process sees the new head image and chooses `hold` or `pick_and_place`. A hold ends the invitation. Enter at a waiting invitation cancels it. The earlier plan cannot trigger a loaded move by itself.
6. **Supervise the transfer.** The operator reviews the current scene, selected image, plan ID and stop readiness. Only the operator may type `real pick ready`. The decision expires 25 seconds after capture. Let it expire if needed. Simulated trajectory checks happen in the earlier planning stage. During motion, monitor the physical grasp. Finger positions can look loaded during a collision. Stop on slippage, deformation, contact elsewhere or uncertainty. **Only at the support prompt** and after independently confirming table support over green, type `r` then Enter within five seconds to permit opening. Otherwise use the site's recovery plan. An abort can leave the hand closed.
7. **Score the result.** Codex can inspect one new image after a successful command acknowledgment. Use **6 → 5** with the transfer request ID. Independently record a clear lift, retention, supported release, three seconds upright on green with the hand clear, drops, interventions and human approvals. Keep both MCP runs and the corresponding `runs/tasks/` logs. Never retry after an uncertain command. With the robot secured, remove the table and clear both arm sweeps before the operator considers `unpark` to return to the default pose. Follow site shutdown procedures.

#### Measured station

Print `G1-Green-A4.pdf` at actual size on matte A4. Verify the green area is **281 × 194 mm** inside an 8 mm white border. Use **landscape**, long edge parallel to the line between the ankles. Measure from the midpoint between the ankle roll axes projected onto the floor. Forward is away from the robot, positive left is the robot's left. Keep the table's near edge parallel to that line, 25 mm before the near edge of the paper. The simulation assumes a clear 1 m wide, 700 mm deep rectangular top centred laterally on the robot. Verify all actual obstacles, edges, legs and braces separately.

| Quantity | Reference setup |
|---|---|
| Green page centre | 367 mm forward, 40 mm **right** of the ankle midpoint. Near edge 262 mm forward, table starts at 237 mm. |
| Can centre | 345 mm forward, 170 mm **left**. Use the cut-out from `G1-Can-Guide.pdf` flush against the page's left edge with near edges aligned. The centre is 61.5 mm left of the join and 83 mm from the near edge. Mark with tape instead if needed. |
| Can | Empty, dry, undented red Coca-Cola can. Reference diameter 66 mm and height 122 mm. Measure it. A short 115 mm can needs the full input. No full cans, bottles or sharp rims. |
| Table | Measure floor to top in mm. The standard example uses 760. For a 740 mm table with a 115 mm can enter `367 -40 740 66 115`. |

The five fields are page forward, page left, tabletop height, can diameter and can height in mm. The single-height shortcut assumes **367, −40, 66 and 122** for the other dimensions. If the detector disagrees with the tape, check print scale, paper rotation, lens distortion, shadows, reflections, logo occlusion and competing red or green objects. Reject unresolved disagreement. Aim for a rectified 16:9 head stream at 640 × 360 or better. No blue marker, wrist RGB, depth camera or hand-eye teaching is required for this route. Normal hardware commissioning and hand calibration still apply.

**Separate fallback.** The original `teach` option records the lab's own approved WBC poses. It requires separate review and verification. The older **a → 2 → c** and `pick` classifier is only for that manual profile. Do not use these paths to bypass a failed check or repeat a command of unknown outcome.

**Interruption.** Enter or Ctrl-C in the task console during streaming requests an abort. The guard requests zero navigation and holds an upper-body reference while the controller is healthy. It can keep squeezing or holding an object. It cannot protect against a stalled controller, a lost motor link or power loss. There is no automatic lowering, safe return or release. Use the independent stop and the operator's recovery plan. After a fault, preserve logs and re-commission before proceeding. Never relaunch a controller to see whether an uncertain command worked.

### How to interpret the simulation

**What the planner computes.** `can_vision.py` fits four edges to the printed rectangle, maps pixels to the measured tabletop, then estimates the can axis and position from the tangents and near rim of its red silhouette. A fixed camera mounting estimate is checked against the page projection. The actual camera intrinsics, lens distortion and optical origin are unverified. The nominal housing height differs by 10 mm between the packaged G1 description and the [Unitree reference model](https://github.com/unitreerobotics/xr_teleoperate/blob/main/assets/g1/g1_body29_hand14.urdf#L594-L598). The printed page supplies scale. Neither motion capture nor a depth image is used.

`can_arm.py` reconstructs the stance from the 43 named joint readings, the inertial orientation and a level-floor assumption. Codex supplies two normalized image points, each with x and y in 0–1000 from the top left. The can point must agree with the detector. The chosen area on the sheet is mapped to a nearby reachable landing, allowing for expected settling. The points, requested site and resulting targets are all recorded. A constrained seven-joint wrist solve uses a fixed left-hand side grasp, including gravity compensation. Low surfaces change the wrist orientation and raise the grasp by at most 20 mm. The finger wrap is predefined for this can. This is a parameterized grasp with a new trajectory for each setup. There is no online learning, obstacle avoidance or mid-reach visual replanning.

`can_validate.py` tests the candidate in `can_sim.py` with a floating G1, free cylinder, gravity, contact dynamics, the project's System 0 Balance runner, pinned WBC gains and NVIDIA upper interpolation. It tries one empty run and six loaded runs including four ±3 mm diagonal perturbations, a heavier low-friction cylinder and different release delays. All must pass stance, tracking, effort, grasp, lift, contact, support and placement checks. The controller keeps balancing while the task client has no goal publisher during planning. The virtual robot starts from its own settled pose. The test cannot capture actual finger friction, can dents, table obstructions or motor lag. The numeric simulation limits cannot establish safe loads.

`transfer.py` produces a smooth short-horizon trajectory. The real empty run measures finger positions early and late. The client checks thumb and both opposing proximal fingers against the predicted loaded posture before lifting and throughout transport. It monitors camera freshness, feedback, effort, timing and connection health. Rechecks of the can and target happen before motion. A blocked view during grasp is expected. The operator observes actual contact and release. The hand model has known limitations as noted in [NVIDIA's G1 scene](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/robot_model/model_data/g1/scene_43dof.xml#L1-L4).

**Evidence from this branch.** In one held-out simulated head view, the Codex agent chose the can and a site over MCP before the simulator's true position was revealed. The 50 Hz command client and guard recorded a 53.8 mm peak lift, 49.9 mm minimum carry clearance and 38.1 mm of green left beyond the base, then 3.1 seconds clear of the hand. See [the video and report](https://github.com/suljmlb/codex_mcp_unitree/tree/physical_benchmark/output/g1-can). Separate end-to-end simulations passed with 740/115, 740/122, 760/115 and 780/122 mm table/can heights. A prior exploratory path lost opposing contact with 8 mm errors. These individual trials do not estimate a success rate. The commanded finger motion is not a force guarantee. No Linux GPU, hardware stop, head camera or real can grasp was validated here.

## Implementation map for debugging

Paths in this section are relative to the working kit unless explicitly marked as repository paths.

| Component | Contract and failure behavior |
|---|---|
| `monday.sh`, `laptop.py`, `linux_tools.py` | Entry point, environment checks, cached tools, staging, Docker and terminal panels. The controller and task containers use the same local files, ROS domain 38 on localhost, and shared IPC. The simulation uses a separate network namespace. Real panels use host networking. The container starts Python under the invoking UID and GID. No firmware flash. |
| `g1.py`, `launcher.py`, `preview.py` | One persistent camera, local browser viewer, menu and distinct camera and station locks. The camera and the controller have independent lifetimes. |
| `head_capture.py`, `vision.py`, `station.py` | SSH or local reader sends a big-endian 64-bit nanosecond timestamp, 32-bit byte count and JPEG. ROS inputs have their own adapters. The menu atomically replaces `runs/bridge/head.bin` with a JSON header, newline and JPEG. Consumers verify session, ordering, timing and SHA-256. No second camera is required. |
| `vision.py`, `targets.py`, `task_vision.py` | The single-photo CLI request uses a temporary directory, read-only sandbox, restricted tools and JSON schema. Perception uses LEFT, RIGHT, ABSENT or UNCERTAIN. Guarded tasks use ADVANCE or HOLD and TRANSFER or HOLD. Local HSV and layout checks validate the live view independently. Only the eligible classifier path writes `task.jpg` and `task.json`. The model produces no trajectories or joint commands. |
| `probe.py`, `gear_ros.py` | Read-only SDK2 checks on DDS domain 0. Topics include `rt/lowstate`, `rt/secondary_imu`, and both `rt/dex3/{left,right}/state` streams with hands enabled. The ROS client queries `WBCPolicy/robot_config`, consumes `G1Env/env_state_act`, `ControlPolicy/lower_body_policy_status` and `ControlPolicy/joint_safety_status`. It checks graph exclusivity, mode, clock, controller, joint layout and weight hashes. |
| `tasks.py`, `transfer.py` | Main task state machine, one-time decision checks, plan and dry prerequisites, smooth interpolation, effort and grasp comparisons, command streaming and logs. Upper body has 28 targets, lower body 15. Named indices matter. Transfers move only the left arm and fingers. Park and unpark move both arms while preserving the finger commands. Profile validity is tied to this camera session and controller epoch. |
| `stage_guard.py`, `task_guard.py` | Generate a separate reviewed NVIDIA tree. Correct the timeout assignment from `nav_cmd` to the actual `cmd`, latch safety failures, add the controller-side receiver and publish acknowledgment data. Inspect the generated diff. The stock WBC lacks this receiver. |
| `benchmarks.py`, `results.py`, `field.py`, `course.py` | Scorecards, local recognition baseline, synthetic references and measurement analysis. Arcs and full circles are historical references. No guarded physical circle trial is supplied. |

**Timing and ownership.** The task client sends short-lived `g1_task` packets to `ControlPolicy/upper_body_pose` through ROS 2 ByteMultiArray and MessagePack. The intended rate is 50 Hz. The receiving guard binds the mode, epoch, run ID, sequence, task, timestamp, navigation and optional upper-body target. It rejects late or reordered updates and checks the controller's state. The regular task heartbeat deadline is 120 ms, the packet age bound is 75 ms and the matching protocol is `g1-field-v2`. The client verifies a unique subscriber and expected publishers, recent telemetry and task acknowledgment. Inference stays outside this loop. A stale packet or missing heartbeat causes a latched fault while the receiver is still running. Never increase timeouts, weaken safety checks or substitute replay images to get a passing trial.

**Do not mix control paths.** Main menu **7** uses the host SDK for a passive probe. If the lab already runs the matching controller with both hands and a compatible host environment, menu **8** can attach to record a passive 16-second `stand` in the standard station. See `CONTROLLER.md`. This standard station's optional LEFT/RIGHT gestures use `choice.json`, a different 20-second protocol. Real walking is disabled there. The portable guarded tasks use **L → 8**. Classifier decisions use `task.json`. The MCP path has a separate live connection. If no matching controller is active, do camera tests or score a separately operated lab trial. Never start two controllers.

### How the live agent controls the G1

1. `mcp_runtime.py` checks the hashes in `mcp-linux.json`, then unpacks a private x86-64 Linux CPython 3.11 and wheels under `runs/laptop/`. Files come from `G1-Image/tools/mcp/` or an approved download. The launcher, MCP server and NVIDIA container each use their own Python. Use a writable local disk that allows execution and Unix sockets. No system installation is needed for MCP.
2. `mcp_agent.py` starts one ephemeral `codex exec` under the session login, in a temporary working directory, with user configuration ignored and shell, browser and other integrations disabled. It registers only `unitree-g1-lab` by command-line configuration. It uses native tool responses, with no image argument or text-only classification schema. In **m → 3**, camera consent explicitly allows the two named proposal tools in this run because exec cannot show a second interactive CLI permission prompt. The server accepts at most one decision. Neither tool can supply operator input.
3. `mcp_stdio.py` loads `src/unitree_g1_mcp/` from the repository or the packaged USB copy. The same `server.build`, `contracts.catalog`, strict argument validation, image blocks and `Audit` used for simulation now support `PhysicalSession` in `physical.py`. `get_task` describes the layout and mode. `observe` returns a JPEG, sequence, capture time and single-use observation ID. In planning mode `plan_grasp(observation_id, cue, can_xy, paper_xy)` supplies image points. Only transfer mode has `pick_and_place(observation_id, cue)`. Either mode can `hold(observation_id, cue)`. No joint vectors, walking, raw DDS or release calls are exposed to the model. The simulation entry point and Mac `./pilot` remain separate.
4. `mcp_link.py` connects to a one-use Unix socket inside the shared `runs/bridge/` directory. The task panel creates a planning invitation only after the heartbeat check, fixed camera pose and measured setup. A transfer invitation needs an operator-verified empty sweep. Invitations are distinct and each accepts at most one connection. An invitation lasts 180 s and is tied to the camera session and controller epoch. The approved sources are SSH, local head camera and raw ROS. The 25 s image deadline is separate. A request sends the decision, short cue, frame metadata and original JPEG, plus two points for planning only. It never queues an executable choice on disk. Keep this directory private on a trusted machine. Local processes using the same account share the trust boundary.
5. `tasks.Session.attempt` runs the same local checks and guarded execution as the supervised classifier trial. It monitors the connection during streaming. A detected disconnect requests an abort. The model cannot steer individual phases. A completed receipt triggers an attempt to obtain a different fresh head image at least three seconds later. If no image is available, report that explicitly. A picture cannot establish continuous stability or a preceding lift.
6. Preserve `runs/mcp/<run>/events.jsonl`, the JPEGs named by their SHA-256 digests and `report.txt`. Match the action request ID to `decision.id` in `runs/tasks/<trial>/trial.json`, the trace and `mcp_request` on the scorecard. The MCP run folder, observation ID, action request ID and controller run ID are different. If no action response exists, check error events, the operator and controller logs. No retry on an uncertain result.

For an isolated source checkout with the project dependencies installed, run `uv run pytest -q tests/test_physical_mcp.py` at repository root. In the active kit use `python3 -B -m unittest test_tasks.Motion.test_mcp_to_guarded_receiver` with NumPy and OpenCV. This uses local sockets and a virtual controller. An end-to-end test of the USB copy on macOS used the installed CLI, scripted local model replies, simulated camera images and operator responses, the stdio server and the guarded receiver with synthetic joint readings. A separate packaged CLI run used the actual planning invitation, generated profile, simulated dry and loaded trajectories, scripted localhost responses and simulated feedback. The transfer request ID matched across both logs and the second JPEG reached the model interface. No real camera image or request was sent to an online model in those tests.

## Reproducibility and fallback

- Pinned NVIDIA source revision `1e1ec4f5f27e6c3e03048f693bd7c60cce04afda`. The project calls this Decoupled WBC Balance/Walk pair SONIC-Gear. A different SONIC tracker or the factory walking mode cannot consume these task packets.
- `G1-runtime.zip` SHA-256 is `773b15021ca764f4209853ae50a0b1135029243a17c9e35e7af1cb2a708c7c82`. It includes the controller subset, both ONNX policies, meshes, SDK2 Python files, licenses and notices. See `prepare.py` and `gear_ros.WEIGHTS` for model checks. Use the pinned build.
- `offline_image.py` validates the 10.3 GB compressed image and supports Docker's two image ID conventions. If the USB image is missing, L → 1 can offer the same pull. With laptop-owner permission, the explicit prefetch is `docker pull nvgear/gr00t_wbc@sha256:729f75e342b21b261cd6fa55a1b39d852efb3df6b8f1217728df6165167715d4`. A registry-only cache can be resumed from the kit with `python3 -B cache_image.py ../G1-Image`. No Docker change occurs during caching.
- To rebuild all USB files from the repository root, use `python3 -B tools/build_transfer.py runs/transfer --download`. It downloads the image and pinned Linux packages, checks their hashes and packages source without session logs. Use a fresh destination. Omitting `--download` produces a small kit, or reuses an existing verified G1-Image there. The Linux CLI and camera wheels live in `G1-Image/tools`. The CLI needs internet and a trusted account for live requests.
- Offline preparation on macOS verified all 36 Docker layers, the archive stream, both models with synthetic input, and software checks for late, missing and reordered updates. In one separate MuJoCo example 10 cm commanded yielded 7.6 cm forward. Another 50 cm commanded yielded 43.1 cm forward and 3.2 cm right with roughly 6° heading error. These are single simulated examples. The earlier right-hand bottle grasp could saturate the thumb in simulation. No Linux GPU launch, live head-to-Codex round trip, physical stop or physical grasp was verified before the lab.

### Troubleshooting order

1. **No controller setup** — check normal-user Docker permissions, local Docker context, GPU visibility inside Docker, architecture, free disk, approved Ethernet and the printed error. Do not switch to a floating image tag. A fresh checkout and an adjacent complete cache can resolve modified files.
2. **No camera or stale head** — confirm who owns the head device, permission, a live color source, correct feed orientation, timestamp units, clock synchronization and camera buffering. For raw ROS, check the camera's actual host domain and topic. Controller domain 38 is separate. Keep a working camera running through recoverable model errors.
3. **No decision** — check session login, internet, upload permission, age and scene layout. Remove competing colored objects while the site is safe. Use the offline color check to separate bad segmentation from a bad answer. A HOLD or a timeout is a meaningful outcome.
4. **No controller acknowledgment** — verify the correct operator panel, matching local copy and generated tree, hardware versus simulation, ROS graph, single publisher/consumer, `g1_guard` state, fresh measurements and joint mapping. Do not resend a motion that might have executed. Preserve evidence first.
5. **No approved hand control or unstable contact** — skip loaded transfer. Collect vision, balance and walking data if those are separately ready. A dry run alone establishes no grasp success.

## What to leave with the team

Use main menu **9** for `runs/benchmarks/scores.csv` and inspect the per-attempt `result.json`. For the supervised can benchmark use **6 → 5** to link a task request. Record the method and link the corresponding trial manually for other paths. Keep all synthetic, saved, live, manual and assisted results separate.

- `runs/photos/<session>/` holds selected pictures, answers and task intent decisions. `runs/bridge/` is transient. Only use photos with lab permission.
- `runs/probe-*.json` or `runs/listen-*.json` contain read-only telemetry counts. Standard station recordings use `runs/trials/`. Use `python3 -B field.py ledger runs/trials` for those recordings.
- `runs/tasks/<UTC>-<mode>-<kind>/` contains `trial.json`, `trace.json`, saved views where applicable for motion trials. Planning folders contain `decision.json`, `head.jpg` and, on success, `profile.json` with simulated records. Match `plan_id` to the planning request ID and keep it distinct from the loaded request ID. Review requested versus applied speed, timing gaps, peak tilt, yaw change, measured left joints, effort, grip and abort reason. The applied speed is a controller command. Use tape or independent observations for ground travel. A missing trace after interruption is an unknown outcome.
- Record Git revision or USB ZIP checksum, staged signature, body and hand revision, software versions, source, lighting, fixture, units, stop readiness, trial counts, failures, physical measurements, operator assistance and any changes. Use approved storage. Keep robot images, logins, logs, private addresses, trial data and calibrations out of Git. Sign out of the browser and close the camera menu normally after the operator has safely ended control.

Suggested final record for each trial

```text
Run ID / UTC / revision / mode / controller / robot and hands
Camera source / fresh fps / longest gap / allowed to share
Expected scene / Codex label and age / proposed action / authorized by operator
Requested motion / acknowledgment / actual endpoint, heading, tilt or grasp outcome
Stop observed / intervention / failure reason / evidence paths / next decision
```

Primary references are [NVIDIA Decoupled WBC](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md), [controller mode release](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/utils/state_processor.py#L18-L34), [hand calibration](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/g1_hand.py#L59-L84), [Unitree SDK2 Python](https://github.com/unitreerobotics/unitree_sdk2_python) and [Unitree camera options](https://github.com/unitreerobotics/xr_teleoperate/blob/main/Device.md).
