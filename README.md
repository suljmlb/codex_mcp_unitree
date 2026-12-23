# Unitree G1 motion tracking | 29 December 2026

**Field question** — How closely does the real G1 follow fixed movements, and how far from the start does it finish a small circle?

[Print the course, trial log and simulation plots](output/pdf/g1-field-kit.pdf). Bring floor tape, a tape measure and a pen. The second page can also be filled in electronically. The suite assumes a 29-joint G1, two seven-joint Dex3 hands, an empty work area and one head RGB feed. No wrist feeds, objects, navigation corrections or external tracking cameras are needed.

The local branch `codex/g1-tuesday-benchmarks` has its own root commit. Copy the archive to a separate directory on the control host. The runner, reference export and analysis work independently of the manipulation repository. The only optional use of the older simulator is described at the end.

**Status** — Offline tests and an in-process MuJoCo rehearsal completed. The ROS 2 client, live head feed, installed joint mapping, command-loss response and physical robot are unverified. No physical movement was requested. The rehearsal showed substantial circle drift. Test the short segments before deciding whether to attempt a full loop.

## Start the website on Linux

Extract the ZIP into its own writable local folder on the **lab workstation**. Open a terminal in the extracted folder and run one command.

```sh
python3 lab.py
```

Leave this terminal open. The setup page opens in your default browser. The console and the synthetic demo use Python 3.9+ and a modern browser. They work offline with the standard library. All graphics and scripts are bundled. The setup site needs no Node, pip, ROS, cloud account, administrator access or robot connection.

1. Select any of the seven benchmarks. Start with **Demo** for a complete practice run. Add an experiment name and description. Switching between tests retains each draft for the current page session.
2. Click **Generate command** and **Copy**. Open a second terminal on the same computer and paste the generated command. Its absolute path is calculated on the workstation. The text and camera topic stay in a saved setup file. Each launch creates a separate attempt. A changed selection invalidates the displayed command. An earlier copied command still refers to its original setup, so check its mode and case each time.
3. The second terminal opens a new **Monitor** view. The page shows trial phase, time, target and measured excursions or signed yaw, tilt, sample gaps and requested velocities. The real and simulator modes show recorded head frames as they arrive. Demo shows a reference illustration and synthetic data.
4. After a completed attempt, add your tape readings in the monitor when it is safe to measure. For full circles include the observed ordered gates. The first saved measurement is final. Reopen a finished trial or choose **Reuse setup** from **Run history** to repeat it. Up to 50 recent console attempts are listed. Files remain in `runs/`.

[Setup screenshot](docs/setup.png) · [Live demo screenshot](docs/monitor.png) · [Printable field sheet](output/pdf/g1-field-kit.pdf)

| Mode | What the second terminal needs |
|---|---|
| Demo | Ordinary Python. Synthetic 50 Hz samples, no ROS imports or robot access. |
| ROS simulator | Sourced controller environment, isolated simulation, active WBC and a raw head feed. |
| Real G1 | Commissioned hardware, the same host and Python environment as the running WBC, verified head topic, independent stop and site approval. Complete the checks below first. |

**Control stays in the second terminal.** The website only saves plans and measurements and reads logs. For ROS runs use the approved controller environment in terminal two, where `python3 field.py doctor` must pass from the kit folder. For motion trials inspect the head preview, then return focus to terminal two to confirm the exact trial after preflight. Standing is observational. Keep that terminal accessible. Closing a browser tab or stopping the website does not stop a trial. Use the independent physical stop as needed. Enter in the trial terminal interrupts a running ROS trial. Ctrl-C interrupts the trial process, including Demo.

**Local access and recovery**

- The server binds to 127.0.0.1 on port 8765. The session-specific links appear in the terminals. Keep them private. Use `python3 lab.py --port 0` to choose an available port if needed. Linux uses the desktop opener when available. Use the printed links if your browser does not open, or select `--no-browser` for manual access. Use the same desktop and user for both terminals.
- The console reads flushed samples in a separate process. The view refreshes roughly four times per second. It is unsuitable as a safety indicator. A stale or disconnected banner means values may be old. Check the terminal and physical robot directly. If the site closes, restart it and use the new link and **Run history**. The monitor can reconnect to an active recording there.
- One console trial at a time is allowed per extracted kit. This lock cannot see other installations or separate robot tools. Keep only one operator and command source. The existing terminal workflow below remains available independently.
- Store the kit on a writable local Linux filesystem such as ext4 with file locking and hard links. Keep `runs/` private. It contains camera images, notes and saved plans under `runs/.lab/plans/`. Generate new commands after relocating the folder. The ZIP contains no saved sessions or personal runs.

## Seven single-attempt tests

| Order | Case | Fixed reference | Total | Main result |
|---|---|---|---:|---|
| 1 | `stand` | Observe active balance, send no goals | 16.00 s | Drift, tilt and yaw |
| 2 | `elbow` | Right elbow −10° relative to its approved starting target and back | 12.00 s | Joint tracking error and return |
| 3 | `finger` | Left Dex3 index base −8° and back, unloaded | 12.00 s | Finger tracking error and return |
| 4 | `line` | Walk 50 cm straight | 10.33 s | Forward shortfall and lateral drift |
| 5 | `arc` | Left 90° turn, 75 cm radius | 14.85 s | Finish at (+75, +75) cm, facing left |
| 6 | `ccw` | Left 360° turn, 75 cm radius | 38.42 s | Ordered gates, signed turn and return error |
| 7 | `cw` | Right 360° turn, 75 cm radius | 38.42 s | Same measures in the other direction |

Each test includes 3 s at rest before and after. The arm and finger references ease out for 2 s, hold for 2 s and ease back for 2 s. Both hands report feedback throughout. Only the left index receives a test excursion. Verify its sign, travel, clearance and baseline on the installed revision before trying it.

Walking uses body-frame forward speed up to 0.15 m/s and yaw rate up to ±0.20 rad/s, with 1 s ramps at each end. The speed ratio fixes the nominal radius, and the integrated command spans 4.71 m per full turn. The controller balances and tracks continuously. The client generates time-based references at 50 Hz without language model calls. No joint is pinned by the benchmark. The head feed documents the trial. It does not steer or estimate position.

## Before the session

From the unpacked folder, use Python 3.9+ for the offline tools. Choose a fresh directory for each plan export.

```sh
python3 -m unittest -q
python3 field.py plan runs/references
python3 field.py demo runs/fixtures
python3 field.py tape ccw --feet 6 18 6 -2 --gates 3
```

The first command exercises the guard, motion and analysis code. The camera and wire tests need NumPy, OpenCV, msgpack and msgpack-numpy. The second command writes reviewable 50 Hz CSV references with seconds, metres, radians per second, joint excursion in degrees and expected pose. These rows are high-level requests. Never replay them as motor commands. The third command produces explicitly synthetic data. The fourth shows a 10 cm return error without a controller connection.

### Which controller?

The earlier project calls its policy pair SONIC-Gear. This client targets the **GR00T Balance and Walk ONNX pair** through NVIDIA's Decoupled WBC. NVIDIA also distributes a separate GEAR-SONIC tracker. Its interface is different. [NVIDIA project overview](https://github.com/NVlabs/GR00T-WholeBodyControl) and [G1 configuration](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/decoupled_wbc/control/main/teleop/configs/configs.py).

Use an already commissioned, site-approved deployment of this WBC for the exact G1 and hands. This package supplies the benchmark client. It does not install the controller, enable motors, change robot modes, bypass protections or issue Unitree low-level packets. The existing control process must own balance, joint control and hardware communication continuously, including between trials and during operator review. The hardware host needs its own verified watchdog and emergency stop. See [NVIDIA's control loop](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/decoupled_wbc/control/main/teleop/run_g1_control_loop.py) and [G1 environment](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/decoupled_wbc/control/envs/g1/g1_env.py).

1. Use the controller's Python environment on the **same Linux host** as the control loop, with ROS 2 sourced and the same isolated ROS domain. Check the local installation with `python3 field.py doctor`. This command starts no ROS node. It checks modules, the local model layout and both model files against the hashes from the Mac rehearsal.
2. Confirm the deployment actually uses that installation. The client checks `gear_wbc`, `G1DecoupledWholeBodyPolicy`, 50 Hz, hands enabled and waist assigned to the lower-body policy. The layout is 15 lower-body and 28 upper-body joints. Compare joint identity, order, signs, offsets, hardware limits, firmware and hand responses with the unit's approved configuration. File hashes alone cannot establish the contents of a remote process or the hardware wiring.
3. Rehearse the ROS interface in the site's isolated simulator first, with the robot disconnected, free dynamics, gravity, contacts, calibrated sensor noise and a continuous head stream. Use `--mode sim` with a loopback controller. Verify timeouts, interrupted trials and the loss of a goal source there. Mode selects a consistency check. It never starts a simulator or changes the controller. The client cannot enforce the external simulator's physics or noise settings.
4. Only proceed with the real unit after site review. A trained operator must have a tested independent stop, with a separate observer outside the operating area. Verify fall protection under the site's procedure and keep the robot freely weight-bearing during scoring. Ensure clearance beyond the nominal path for arms, sway, drift, stopping distance and falls. Keep the area clear of people and obstacles. Follow [Unitree's G1 precautions](https://www.unitree.com/g1/) and the unit's operating manual.

If the runtime, safety controls, camera or mapping cannot be verified, stop at offline planning and read-only checks. Use the tape worksheet independently for observations from an already approved test. Do not bypass a failed check or switch control stacks to make a test run.

## At the robot

Have the site operator bring the G1 to its approved stable stance. Confirm no teleoperator, other goal publisher, keyboard navigation input or other robot shares the command channel. Leave the site's independent protective controls available. Inspect a real frame to verify the camera points forward from the head.

```sh
python3 field.py check --mode real
python3 field.py run stand --mode real
```

Both commands are read-only with respect to motion. They require active balance and a healthy joint status. The default head topic is `/realsense/color/image_raw`. If needed append `--head /actual/head/topic` to **every** check and run. The feed must be one ROS 2 `sensor_msgs/Image` in RGB8 or BGR8, with increasing timestamps on the host's wall clock. A topic name cannot establish physical placement. Inspect `preview.jpg` and confirm real movement in the scene.

Choose **one** subsequent test, for example `python3 field.py run elbow --mode real`. Substitute the case name from the table. The runner rechecks the streams, displays the attempt and requires a typed phrase in a local terminal. There is no batch motion command. Review the outcome before resetting to S and starting another attempt. Aim for one pilot plus two repeats per approved test. Keep conditions constant. Alternate left and right loops after both pilots if clearance permits. Investigate drift, abnormal tracking or uncommanded steps before progressing.

**Stop immediately** on instability, unexpected movement, a hazard, a fault or loss of clearance. Use the site's independent stop procedure. Enter or Ctrl-C interrupts the client and attempts a zero navigation request. Delivery and physical stopping are not guaranteed. An interrupted upper-body request can leave a partial pose. The client never switches off balance, releases the hands, clears a fault or resumes automatically. Keep people clear until the site operator has secured the unit.

### What the client monitors

The client queries `WBCPolicy/robot_config` and reads `G1Env/env_state_act`, `ControlPolicy/lower_body_policy_status`, `ControlPolicy/joint_safety_status` and one head topic. Only a confirmed active trial publishes short-horizon targets on `ControlPolicy/upper_body_pose`. See [NVIDIA's topic definitions](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/decoupled_wbc/control/main/constants.py) and [goal handling](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/decoupled_wbc/control/policy/g1_decoupled_whole_body_policy.py).

The client checks publisher counts, feedback and status age (150 ms), camera age (500 ms), repeated or blank frames, scheduler gaps, measured tilt, command echo and final zero navigation. These are software rejection criteria. They cannot rule out stale hardware inside a healthy-looking stream, obstacles or an impending fall. The echo reports the request received by WBC. Joint and IMU measurements plus tape provide the actual outcome.

## Measure and score

Use the [course diagram and trial log](output/pdf/g1-field-kit.pdf). Mark the starting midpoint S between two matching foot landmarks. Align their joining line with x = 0. Positive x points forward and positive y points left. Keep these axes fixed. Mark both centre points 75 cm to either side. Place 40 cm flush radial strips at A, B and C, centred 90°, 180° and 270° around the chosen loop. A left loop uses (75, 75), (0, 150), (−75, 75) cm. Mirror y for a right loop.

Observe the robot from outside the operating area. Count the consecutive strips reached by the estimated stance midpoint, beginning at A. Stop counting at the first miss. If the crossing was uncertain, mark it unknown and leave the trial unscored. Only measure up close when the site has made it safe. Use the premarked grid or preserved foot marks if the unit must be moved. Record each final foot's x and y relative to S in cm. Use the same landmarks and report the tape reading precision.

The monitor accepts the four signed foot coordinates. For terminal scoring, replace the sample path with the trial folder printed by the runner. Save once using either method.

```sh
python3 field.py score runs/TRIAL_FOLDER --feet 6 18 6 -2 --gates 3
python3 field.py ledger runs
```

- `--feet XL YL XR YR` gives midpoint (6, 8) cm in this example. The stance heading is atan2(XR − XL, YL − YR). Staggered feet bias this estimate. Note stagger on the sheet. If independently measured, supply `--x 6 --y 8 --heading 0` instead. Heading is signed degrees relative to the start, between −180° and +180°, positive left.
- Supply `--gates 0` through `--gates 3` for full circles only. Optional `--offsets 5 -2 8` records radial errors in cm at all three gates, positive outward. Add `--intervention` if there was assistance or a correction during an otherwise complete recording. Keep every abort. Never replace an incomplete trial with a synthetic measurement.
- `python3 field.py tape` followed by the case and the same measurements reports geometry alone. It cannot verify a completed turn. A tape-only measurement is always labelled unscored.

Each UTC run folder contains `trial.json`, a preview, `samples.csv` and a head sequence at up to 5 Hz when available. Logs include elapsed time, requested references, measured joint positions in radians, velocities, effort estimates if available, controller targets when available, heading, tilt and image timing. Preserve the folder privately. The head stream can capture bystanders. A complete run accepts one `score.json`. The ledger separates real, ROS simulation and synthetic trials and keeps aborted or incomplete attempts visible. It excludes read-only preflight checks. Compare each direction's median, range, individual failures and signed turn error. Three attempts provide preliminary data only.

### Interpretation

The primary circle result is distance from S, computed as the square root of x² + y². A turn in place or no movement could have zero return error. The observed gates and the unwrapped signed IMU turn therefore matter. Heading at rest is a separate measure. The line and arc use distance from the intended endpoint. Tape and three gates give sparse path samples.

These are proposed descriptive targets for Tuesday. They are independent of the site's operating limits. A completed, unassisted trial must meet every applicable target to be marked `within`.

| Test | Endpoint | Final stance heading error | Signed IMU turn error | Additional checks |
|---|---:|---:|---:|---|
| Stationary | ≤3 cm | ≤5° | ≤5° | For pulses, excursion RMSE ≤3°, gain 0.7 to 1.3, return error ≤2° |
| Line or arc | ≤10 cm | ≤10° | ≤10° | Inspect lateral drift and overshoot |
| Full circle | ≤15 cm | ≤10° | ≤15° | All three gates in order |

The score subtracts median baseline yaw and joint position from seconds 1 to 3. It compares signed yaw against the fixed trajectory, and measures the final second after settling. Joint gain uses the last second of the hold. Excursion RMSE uses the post-baseline samples without shifting time to compensate for lag. A screen miss remains a useful observation. Never treat a screen result as permission to proceed.

## Local rehearsal evidence

[Rehearsal summary](rehearsal.csv) and [sampled paths](rehearsal.paths.csv) use the earlier Mac simulator as an external fixture, seed 519129. Free G1 with 43 actuators, one head camera in the model, flat ground, gravity, contact, noisy delayed sensing, 500 Hz servo and 50 Hz Balance/Walk control. The scripted references update every 20 ms without a planning wait. No camera images were rendered for this dynamics-only run. The test has no ROS transport or human stop check. The logged x, y and yaw use simulated pelvis truth for evaluation only. The simulated joint error uses the full trace with an initial two-second mean. The field score instead uses the foot midpoint and sensor feedback as described above.

| Trial | Simulated outcome |
|---|---|
| Stand | 1.0 cm pelvis drift |
| Elbow / finger | 0.195° / 0.686° excursion RMSE |
| Line | 42.0 cm forward, 2.4 cm right, 8.4 cm endpoint error |
| Arc | +81.4° turn, 11.7 cm endpoint error |
| Left circle | +326.3°, 38.5 cm from S |
| Right circle | −391.6°, 31.4 cm from S |

Both circles missed the proposed return target. The simulated drift is **not** a bound on physical drift. Repeated runs with this seed produced the same summary. No tuning or correction was made from those endpoints.

To reproduce the optional rehearsal on the original Mac, from the old simulator directory call `scripts/runtime /absolute/path/to/rehearse.py --out /tmp/unique-name.csv` with a fresh filename. It writes a summary and a companion `.paths.csv`. This is the only script requiring that simulator. Rebuild the included PDF from the archived CSVs with `python3 print_course.py` in an environment containing ReportLab 4. The field CLI uses neither ReportLab nor the old simulator.
