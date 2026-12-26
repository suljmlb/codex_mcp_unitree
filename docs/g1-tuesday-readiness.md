# Earlier G1 simulation and benchmark review

**The test moved to Monday, 28 December.** Use the [updated Linux kit and instructions](../monday/README.md) for the lab. The Tuesday plan below is retained for its simulation evidence only.

**29 December 2026 · Lab plan based on the 26 December review**

**Plan for a real camera test.** Have Codex identify a target from the stationary G1’s own head images. Add a 16-second balance recording if the lab already runs the matching controller. Keep commanded motion off the program unless the lab has independently verified the safeguards below. Show the [35-second simulated transfer](../runs/dex3-overnight-20261223-2304/demo/G1-Dex3-whole-body-and-head-camera.mp4) if the live setup is unavailable.

## The one thing to find out before Monday ends

Ask the lab operator this question.

> Has this exact G1 already balanced under NVIDIA Decoupled WBC (`gear_wbc`) on the Linux computer with both Dex3 hands reporting, and can you show and save a picture from its head camera?

The **controller** runs continuously to balance the robot. The **field kit** records its measurements and can request a small movement. **Codex** makes slower decisions from pictures and feedback. The robot working with its remote tells us little about whether this kit can talk to it.

This project calls the Balance and Walk models “SONIC-Gear”. They drive the legs and waist. Separate code controls the arms and fingers. The Linux kit expects NVIDIA’s Decoupled WBC interface. NVIDIA distributes a separate GEAR-SONIC tracker with a different interface. [NVIDIA controller families](https://github.com/NVlabs/GR00T-WholeBodyControl) · [Local System 0](../scripts/system0.py)

| What the operator can show | Tuesday’s test | What it establishes |
|---|---|---|
| Head camera saves images, controller unknown or different | Five saved views, one Codex request | Real visual recognition without motor access |
| Matching controller already balancing, both hands and camera live | One passive `stand` recording | Whether measurements arrive reliably and the stance stays stable |
| Same setup with independently verified stopping, tracking and joint limits | Consider an unloaded elbow test first | Whether the arm follows a target while the lower body balances |
| Neither feed works | Open the saved replay and use the offline console | Simulation evidence only. Record the missing dependency and end live setup. |

## Five images, one Codex request

Use the lab’s existing viewer with the robot secured by the operator. Keep people outside the operating area. Use a distant display or prepared scene with a large orange bottle and a blue rectangle. Save five new, unmirrored head RGB pictures in randomized order. Include two with the bottle clearly to the left of the rectangle, two to the right and one without a bottle. Record the answer key separately. Name the files 01–05.

Attach the five approved pictures together to an image-capable Codex session with no robot tools. Keep bystanders and sensitive material out of the views. Sending pictures to the model requires permission and a working login and connection. If unavailable, collect the pictures for later scoring.

> For each numbered picture, locate the orange bottle relative to the blue rectangle in the image. Return LEFT, RIGHT, ABSENT or UNCERTAIN with one visible reason. Use UNCERTAIN when the view is blocked or ambiguous. Do not operate the robot or suggest movements.

**Proposed score** — report correct answers out of five on the first response, false detections on the empty scene, and response time. Aim for 5/5. Keep uncertain answers in the denominator. This needs no live Codex-to-robot connection. It tests recognition only. A later stationary task could have Codex choose a left or right pointing gesture on screen, with every choice logged and no motor output.

## What the movement tests tell us

I reproduced the seven [saved results](../../g1-tuesday-benchmarks/rehearsal.csv) and sampled paths exactly in MuJoCo on one seed. The rehearsal feeds references directly into the simulated controller. It bypasses Linux ROS 2 messaging, the live camera, physical motor drivers and stop handling. These numbers describe simulation only.

| Case | Result in simulation | Recommendation |
|---|---|---|
| Quiet stance, 16 s | 1.01 cm pelvis drift | First passive recording. Measure foot drift separately. |
| Right elbow, 12 s | 0.195° tracking error | First possible unloaded movement after safeguards pass |
| Left index, 12 s | 0.686° tracking error | Later, after checking the installed hand mapping. This finger differs from the right hand used for transfer. |
| Straight 50 cm | 42.0 cm forward, 2.4 cm right | Defer walking until command loss is tested |
| Quarter turn | 81.4° of 90°, 11.7 cm endpoint error | Missed the 10 cm target |
| Left and right circles | 38.5 cm and 31.4 cm from start | Both missed the 15 cm target |

For stance, record peak tilt, heading drift, camera continuity, gaps between readings and foot marks. The kit’s proposed stationary score uses at most 3 cm of midpoint drift and 5° of heading and yaw error. For the pulses, compare the measured joint change with the requested curve. Aim for root mean square error ≤3°, achieved excursion 70–130% of requested and return error ≤2°. These describe performance. The lab sets protection limits independently. An elbow pulse tests upper-body tracking under balance. A straight line would exercise Walk directly.

## Linux setup without repeated reconnects

Use the separate [field kit](../../g1-tuesday-benchmarks/README.md) at `c898391`. It lives on branch `codex/g1-tuesday-benchmarks` and is absent from a checkout of `main`. Extract the kit to a writable local folder. Open a terminal inside it.

1. **Practice offline.** Run `python3 lab.py --port 0` with Python 3.9+ and a local desktop browser. Select Demo → Right elbow, generate the command and paste it into a second terminal on the same desktop. The plots use synthetic data. Leave the setup terminal open. Closing the browser cannot stop a trial.
2. **Check the lab computer before Tuesday.** In the controller’s own Python environment run `python3 field.py doctor`. This starts no robot connection. It checks dependencies, the local joint layout and model files. It cannot verify the running controller. NVIDIA documents Ubuntu 22.04 and a GPU-enabled Docker environment for its stack. The dashboard alone uses standard Python. [NVIDIA setup](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/docs/source/references/decoupled_wbc.md)
3. **Rehearse with the physical robot disconnected.** Verify one full attempt from the same terminal and environment against the lab’s isolated ROS simulator. Confirm the camera source, time synchronization and controller ownership. If using a container, check that the same absolute kit path, run files, loopback dashboard and ROS domain are visible. The command-line recorder also works without the dashboard.
4. **For an approved, already balancing G1 only**, the operator can run `python3 field.py run stand --mode real`. It checks the streams first, saves a preview and records without publishing goals. Use `--head /actual/topic` if the default `/realsense/color/image_raw` differs. A standalone `check` would open another connection. Inspect the images and `samples.csv` under the printed run folder.

Even passive recording requires the active 50 Hz controller, 29 body joints, 14 finger joints, matching Balance/Walk weights, one raw RGB8 or BGR8 image stream and no competing goal publisher. A stock camera viewer can still provide the five pictures independently. Each field attempt opens and closes its own ROS client. The controller and viewer can stay up. If a check fails, save the reason and switch to the camera or replay. Never retry an uncertain motion.

## Why I would defer commanded motion

- **A stalled joint can go unnoticed during a trial.** I used the kit’s fake driver with fresh status and zero measured and echoed joint changes. Both 12-second tests ran to completion and scored outside the target afterward. [The runner](../../g1-tuesday-benchmarks/field.py) checks navigation feedback, but does not trip on this arm or finger tracking failure. A pulse also sends a full 28-joint upper-body target. Verify all starting targets and an independent tracking fault response before any pulse.
- **Command loss needs an independent test.** In the NVIDIA source reviewed, the timeout disables teleoperation and the reset writes `nav_cmd`, while the policy selects Balance or Walk using `cmd`. This suggests a previous walking request could persist on that revision. The installed version is unknown. Verify the effective command and physical response on an approved rig before walking. [Timeout path](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/decoupled_wbc/control/policy/g1_decoupled_whole_body_policy.py#L83-L100) · [Command handling](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/decoupled_wbc/control/policy/g1_gear_wbc_policy.py#L153-L209)
- **Protection belongs with the lab.** Confirm the exact robot, joint directions, limits, controller ownership and protection on loss of feedback or connection. Require a trained operator, independent tested stop, clear area and site-approved fall protection. Keep Codex out of motor control. Follow the unit’s manual and site procedure on any fault. [Unitree G1 configurations and precautions](https://www.unitree.com/g1/) · [Project hardware plan](dex3-deployment-experiments.md)

## What the 19/20 result means

The [later frozen candidate](../runs/dex3-overnight-20261223-2304/README.md) passed 19 of 20 held-out, reach-screened **simulations**. All 20 lifted and transported the bottle. One base overhung the mat by 0.44 mm when 5 mm inside was required. No scored incidents occurred. Median wall time was 148 seconds and median grip time was 22.7 simulated seconds. One planner wait reached 31.3 seconds.

Codex saw a single simulated head RGB stream plus joint readings, odometry and receipts. It followed a calibrated sequence through opening on all 20 attempts. The bottle start varied by only ±4 mm and ±3 mm along the two table axes. The earlier [development version](../runs/dex3-s4-20261223-2231/README.md) passed 5/10 before the hand controller and guidance changed. A new camera angle, tabletop or grip can change the result.

The [current MCP entry point](../src/unitree_g1_mcp/__main__.py) connects to [Skydive](../src/unitree_g1_mcp/backend.py), a local simulator. Its runtime uses Mac graphics, private assets and macOS process isolation. Of the 62 frozen files, 51 matched the current working tree, four differed and seven were missing. Preserve the frozen version separately. The next integration step is a Linux reader that records real head frames and joint data and logs Codex’s proposed choices with motor output disabled. Then test timing and faults, unloaded tracking and supervised retention before any physical transfer.

**Checks completed on macOS.** 144 project tests, 15 Dex3 physics tests, 33 sensor tests, 14 scorer scenarios and 27 field-kit tests passed. I verified the 62 frozen source hashes, 30 recorded sessions, model hashes and all seven synthetic fixtures. The local environment lacks ROS 2 and Decoupled WBC, so `doctor` correctly stopped. No Linux host, live robot, physical camera or real command path was tested. No new model trial was run.
