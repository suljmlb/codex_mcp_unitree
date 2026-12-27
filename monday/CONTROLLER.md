# G1 controller checklist for the lab

**Without Docker**, use [the native CPU guide](NATIVE.md). Run `sh monday.sh --native` for setup and isolated tests. Open `sh monday.sh --native menu`. **L** signs in directly. The numbered **L** instructions below apply only to Docker. For physical tests use the [native operator procedure](NATIVE.md#physical-operator-only) alongside [the shared checks](TASKS.md#operator-checks).

**Scope for Monday** — use the [head camera](README.md) first. The extra steps below are for the operator responsible for the robot. Camera access by itself gives no control over the motors.

For the primary benchmarks use the [operator guide](TASKS.md) with **b** for [SONIC-Gear courses](SONIC_GEAR.md) or **m** for [live Codex](LIVE_CODEX.md). This page covers the separate standard station under **8**. The guarded task panel uses **L → 8**.

## Existing lab installation only

The portable launcher **L** is covered in [TASKS.md](TASKS.md). The following sections describe the separate manual route for a lab-managed installation. The restrictions on menu **8** apply to that standard station.

## Using the menu

Choose **7** for body data without requiring a camera or a running NVIDIA controller. Choose the wired interface and then body only if the hands are absent or unknown. This checks the G1 body message, including up to 29 body slots, and reports peak tilt and the largest change in any measured body joint during the sample. The full option also checks both hands and the second IMU. The data check cannot infer the exact hardware configuration. The direct body-only command is `python3 g1.py probe --interface enp3s0 --body-only`, with the actual adapter substituted.

Choose **8** only in the controller environment. For a Codex-selected gesture, leave the host camera menu open. Use **8** in a second terminal in the same physical kit folder, complete the operator checks and the `stand` trial, then choose **4** in the camera menu for one new live Codex photo. A fresh, eligible answer can be reviewed with `use` in the operator terminal. The operator still confirms each gesture separately. The SSH, raw ROS and USB paths are eligible. TeleImager and compressed ROS are observation only. Existing controller limits and stop instructions below apply throughout.

## What runs where

* The Linux laptop receives head color images. On request, Codex returns one label and a short explanation. Codex gets no joint telemetry, depth maps or wrist images.
* The local station can turn a fresh LEFT or RIGHT answer into one of two predetermined unloaded gestures. A person must confirm it. Free text, positions and arbitrary code from the model never become commands.
* NVIDIA's Decoupled WBC runs on a suitably equipped Linux computer. The project calls this pair of Balance and Walk models SONIC-Gear. The matching NVIDIA controller is named `gear_wbc`. The ONNX files stay on the computer. No motor firmware is flashed. The controller uses joint and inertial feedback to maintain balance. Head RGB is the only visual input for Codex.
* Our station uses ROS 2 to talk to the already running controller. NVIDIA's software communicates with the G1 body and Dex3 hands via Unitree SDK2 over the wired network. The station never publishes to Unitree's raw motor topics. [NVIDIA command sender](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/utils/command_sender.py)

## Stage software before the lab

The simple camera test needs none of this section. For controller work, NVIDIA specifies Ubuntu 22.04, an NVIDIA GPU and driver, Docker and NVIDIA Container Toolkit. Use a lab-approved machine. If the lab already has this stack, keep their working environment. Verify the installed files from there. [Official controller setup](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md)

For a new checkout, first make Git and Git LFS available. In the kit folder, the following optional command downloads the pinned source, relevant LFS assets and NVIDIA's container image. It needs internet, disk space and permission to pull Docker images. Omit `--pull-image` if using an existing environment.

```bash
python3 prepare.py --stage "$HOME/Projects/G1-WBC" --pull-image
```

The source is fixed at `1e1ec4f5f27e6c3e03048f693bd7c60cce04afda`. The Docker tag `nvgear/gr00t_wbc:latest` can change. Save the printed digest. The command verifies both weight hashes and places a working kit inside the checkout as `g1-monday`. It does not install drivers or start a container, controller or robot. Review the [vendor launcher](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/docker/run_docker.sh) with the lab before use. It requests privileged access, mounts host files and can stop other controller processes.

**Use the same physical kit directory** for the laptop and controller terminal. A container must see the same directory through its mount. Keep the camera and station on one Linux host with the same monotonic clock and writable local filesystem. Run the camera on the host first, allowing the laptop user to own the bridge directory. Keep Codex login on the host. Check camera computer clock agreement for live trials.

In the lab's prepared controller environment, from the checkout root, these checks are offline.

```bash
python3 g1-monday/field.py doctor
python3 g1-monday/prepare.py --verify decoupled_wbc/sim2mujoco/resources/robots/g1/policy --cpu
python3 g1-monday/timeout_check.py .
python3 g1-monday/field.py demo g1-monday/runs/synthetic
```

The first inspects Python packages, local models and the 43-joint layout. The second runs both models on synthetic inputs. The third tests a timeout in the two hash-checked policy files using stand-ins for the rest of the controller. The fourth generates seven synthetic scoring examples. These checks cannot verify which weights are already loaded into another process.

## Simulated motion only

With the robot network disconnected and in an isolated simulator environment, run NVIDIA's simulation command from the prepared checkout. Use only the simulator here.

```bash
python3 decoupled_wbc/control/main/teleop/run_g1_control_loop.py --interface sim
```

Use the simulator's normal policy activation procedure. In a host terminal start `python3 g1-monday/g1.py demo` for a recorded image source. In another terminal in the same controller environment run the following.

```bash
python3 g1-monday/g1.py station --mode sim --allow-motion
```

Type `stand` and wait for the 16-second recording. After a successful recording, `line` requests a 50 cm straight reference in simulation, subject to confirmation. `elbow` and `finger` select unloaded motions. The replay is a camera fixture, independent of the simulator's current state. It cannot generate a motion selection. To assess the walking endpoint, measure actual displacement independently. An echoed velocity only confirms the command was received.

## Monday on the real network

1. Confirm G1 variant, firmware and lab access. This client expects a 29-joint body, two seven-motor Dex3 hands, lower-body waist assignment and the 50 Hz G1 Decoupled WBC. A different hand or robot layout can still use the simple camera test.
2. With the robot secured by the operator, check for incoming data in the SDK2 Python environment. Run `python3 g1.py doctor` from the kit directory for adapter names. Replace `enp3s0` with the robot's wired adapter.

```bash
python3 g1.py probe --interface enp3s0
```

This subscriber listens for six seconds to `rt/lowstate`, `rt/secondary_imu` and the two Dex3 state streams. It records counts, invalid data and gaps under `runs/probe-*.json`. It never switches modes or sends motor commands. Seeing packets cannot confirm the body variant, calibration or readiness to move. [Unitree SDK2 Python](https://github.com/unitreerobotics/unitree_sdk2_python)

3. **Only if the lab already operates the matching WBC on this G1**, use its existing, isolated ROS 2 environment. Keep the camera terminal open with a live SSH, local or ROS 2 head stream. The controller must already be balancing. From the same kit directory in the controller environment run the passive client.

```bash
python3 g1.py station --mode real
```

Use `stand` to record measured tilt, yaw, joint states and head frames. The passive client creates no goal publisher. It can record multiple trials in the same session. Stop here if the rig, operator or controller is unavailable. Keep the five camera trials as the result.

4. **Optional commissioning test for the lab operator only.** Before permitting any movement, independently verify controller ownership, correct joint mapping and signs, clear space, unloaded hands, physical support and an independent stop tested by the lab. Confirm the camera shows this robot. Check the approved limits with the operator. Use only one controller and one command source. If approved, choose `python3 g1.py station --mode real --allow-motion` instead of the passive command and run `stand` first. A passing recording alone gives no safety assurance.

   * Start with the manual test chosen by the operator. `elbow` requests a 10° right elbow change and return. `finger` requests an 8° left index change and return. Both use the existing upper-body baseline and request zero navigation. The rest of the robot can still move to maintain balance.
   * For the camera game, ask with `c` **after** the stand recording. Type `use` in the station terminal. LEFT maps to the left index and RIGHT to the right elbow. Each is a signal only. Neither reaches for the can. Check the saved and current pictures, then type the displayed confirmation to approve once. Missing, old, wrong scored, ambiguous or replayed choices cannot start a trial. Choices expire 20 seconds after photo receipt. The session stays open after a successful trial.
   * **Use the independent physical stop if needed.** Enter or Ctrl-C interrupts the client. A final zero navigation request is best effort. An interrupted arm can retain its last target. A software interrupt cannot guarantee a stop or return to neutral. A failed trial ends the station without automatic resumption. Logs stay in `runs/trials`. Use `python3 field.py ledger runs/trials` to summarize them.

## Why the kit leaves some steps to the lab

* **Controller startup can move the G1.** The pinned real startup releases an existing motion mode and runs a calibration that drives each hand. The standard station never launches that sequence. The portable operator panel **L → 6** can start it after explicit review and approval. [Mode switch](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/utils/state_processor.py#L18-L34) · [Calibration call](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/g1_env.py#L75-L84) · [Hand motion](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/g1_hand.py#L59-L84)
* **Menu 8 disables real walking.** The isolated timeout test kept selecting Walk with a 0.15 m/s command after 1.25 seconds without new goals. The timeout resets `nav_cmd`, while policy selection reads `cmd`. Correcting that assignment in memory yielded zero and Balance. This check leaves the source intact. Menu **a** uses an isolated patched copy. This test uses simulated timing and stand-ins for inference, geometry and interpolation. It says nothing about physical stopping distance. A reviewed controller fix and a supervised link-loss test on the supported robot are still needed. The published joint safety flag is also insufficient by itself. [Timeout](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/policy/g1_decoupled_whole_body_policy.py#L93-L110) · [Command selection](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/policy/g1_gear_wbc_policy.py#L169-L227) · [Environment status](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/g1_env.py#L307-L313)
* **Menu 8 provides unloaded gestures only.** The earlier 19/20 result came from simulation with a tightly placed bottle and a calibrated sequence. Before attempting contact, measure the head camera relative to the hands and table, confirm real finger motion and grip feedback, and verify empty reaches and clearances with the operator. No simulator trajectory is sent to the real robot.
