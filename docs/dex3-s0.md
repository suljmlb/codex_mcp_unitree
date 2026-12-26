# G1 Dex3 standing simulation with head RGB only

**22 December 2026 · S0 passed on three development layouts.** The isolated controller maintained stance and retained the bottle for 25 seconds of planner silence on each layout. The script replaced the bottle at pickup, opened the hand and withdrew. It did not carry to the blue mat. These runs measure controller and sensor continuity. The historical 15/20 transfer result used Dex1 grippers, wrist cameras and a different task.

[Head-only harness snapshot](../runs/dex3-s0-20261222-223438/head-only-source.zip) · [Source hashes](../runs/dex3-s0-20261222-223438/source.json) · [Protocol and commands](../runs/dex3-s0-20261222-223438/protocol.json) · [Results](../runs/dex3-s0-20261222-223438/results.json) · [Independent trace and video checks](../runs/dex3-s0-20261222-223438/verification.json) · [Experiment plan](dex3-deployment-experiments.md)

## Run locally on the configured Mac

From the checkout root, the following checks use simulation only. They require the [local dependencies](../README.md#reference-dependencies) and macOS permission to launch the project's isolated worker. The MCP check also requires loopback. Neither check calls a model, starts a study or opens a hardware connection.

```sh
scripts/runtime scripts/dex3_s0.py
.venv/bin/python scripts/smoke.py --whole-body
```

For an interactive, unscored finger check, use `./simulate --hands dex3 --whole-body`. The S0 runner always uses the head-only profile. For other deployment simulations, specify `--whole-body` throughout. Omitting it selects historical behavior, including the paused grasp fixture. The isolated launchers pin the same profile on both sides and reject mismatches. Keep the private run folders outside the planner workspace.

## Conditions and results

The [S0 runner](../scripts/dex3_s0.py) starts from open hands with the bottle in a narrow development region (±4 mm and ±3 mm on the two table axes). It waits quietly for 6 s, exercises the unloaded arm, approaches and waits for 6 s, closes the right hand, requests an 8 cm lift, waits for 25 s, lowers, releases, withdraws and observes for 3 s. The controller receives a fixed sequence without access to the evaluation data. The planner sends no commands during each wait. S0 uses scripted silence to reproduce decision latency. S1 will measure live model behavior.

| Layout | Noise multiplier | RGB delay floor | Minimum lift in hold | Minimum digits | Peak foot drift | Peak pelvis tilt | Sim / wall time |
|---|---:|---:|---:|---:|---:|---:|---:|
| [520001](../runs/dex3-s0-20261222-223438/520001/summary.json) | 1.00× | 65 ms | 6.91 cm | 3 | 0.43 mm | 3.39° | 57.68 / 57.88 s |
| [520002](../runs/dex3-s0-20261222-223438/520002/summary.json) | 1.25× | 85 ms | 6.95 cm | 3 | 0.43 mm | 3.25° | 57.58 / 57.79 s |
| [520003](../runs/dex3-s0-20261222-223438/520003/summary.json) | 1.50× | 105 ms | 7.04 cm | 3 | 0.38 mm | 3.45° | 57.60 / 57.78 s |

- **Support and control.** The model has a free pelvis, free bottle, 43 actuators, gravity at 9.81 m/s², contact enabled and no equality constraints, joint suspension or external support. SONIC-Gear updates the legs and waist at 50 Hz. The isolated worker and local servos operate at 500 Hz of simulated time. Across 86,430 servo ticks, both feet touched the floor at all 8,643 policy samples. There was no detected walking, bracing, fall or applied external support. All 43 control signals varied in each wait. No sampled motor command reached a limit in the final run. Contact and effort diagnostics were sampled at 50 Hz and can miss shorter transients.
- **Response to the task.** Between pre-grasp and loaded waits the largest changes in mean commanded effort were 0.61–0.68 Nm among leg joints and 1.00–1.09 Nm among waist joints. These differences include the change in arm posture. Each loaded wait had 1,251 samples with at least 5 cm lift and continuous right-finger contact. The three seconds after withdrawal showed no recontact or tip.
- **Timing.** Simulation samples advanced by 20 ms throughout. Each 25 s loaded wait took 24.997–25.000 wall seconds. The longest measured wall interval between policy samples was 238 ms during startup before the first image. After startup it was 27.52 ms or less. The runs recorded 13, 70 and 54 intervals above 25 ms respectively, including startup. Some local integration checks ran concurrently. This desktop run provides no hard real-time guarantee.
- **Sensors.** The 92 body, finger and IMU channels retained nonzero variation in injected measurement error throughout all waits. Noise multipliers scale random telemetry noise. Bias, quantization and the one-tick telemetry delay remain enabled. Head RGB uses 640 × 360 pixels, blur, pixel noise and delayed JPEG delivery. The largest image age at scripted dispatch was 180 ms against a 500 ms cutoff. Each loaded hold produced 312–313 head images with at most 80 ms between capture timestamps. All 2,161 MP4 frames decoded at native size. All 87 history images were from the head.
- **MCP.** A separate offline SDK client ran both standing profiles through the isolated relay. During three seconds without calls, image timestamps and recording counts advanced. The bridge rejected wrist views and superseded IDs. Walking and turning were absent. The open-hand negative control failed the grasp criterion as expected. The bottle test retrieved a head-only history image and stepped through three seconds after the completion request.

## How the script changed

The earlier [three-camera development run](../runs/dex3-s0-20261222-222503/results.json) hit arm tracking limits on withdrawal. The revised motion flexes the elbow before two short retreats. With this withdrawal the [first head-only run](../runs/dex3-s0-20261222-222815/results.json) lifted the bottle but failed the control-variation check on all three layouts. The right thumb's second motor stayed at its simulated torque limit. Its float32 value had also escaped an exact comparison with the nominal limit. The current logger checks both actuator and joint limits with a 0.000001 tolerance.

Short in-process trials on the same development layouts screened alternative closures. The final isolated run used the same editable hand target everywhere, in degrees ordered as thumb 0–2, index 0–1 and middle 0–1.

```text
[0, -13, -68, 7, 81, 7, 81]
```

The original wrap preset, gains and torque limits are unchanged. This simulation target was tuned on these layouts. Check it on independent layouts alongside the original controls in S2. Do not treat it as a physical hand command or the 3/3 as a generalization estimate.

## What the head camera can show

| Approach | Lift |
|---|---|
| ![Head view just before closing](../runs/dex3-s0-20261222-223438/520001/history/20261222-223438205108-1/16-head.jpg) | ![Head view during lift](../runs/dex3-s0-20261222-223438/520001/history/20261222-223438205108-1/21-head.jpg) |

The cap, upper barrel and mat are visible. The hand partly masks the lower bottle and far-side digits. The planner gets only the head stream, encoders, odometry and receipts. Fixed illustrations in some hand interfaces show unloaded reference poses. They supply no second view of the scene. The operator and private evaluator cannot feed scene geometry or contacts back to the planner.

Before interpreting this as evidence about the physical G1, measure the real camera pose and optics, align timestamps to joint telemetry and characterize encoder and IMU noise. The simulated `ego` view is torso-mounted. Finger noise currently uses the arm encoder model. The hardware interface, approved joint ranges and physical protective controls are unvalidated. The next simulation is the [single live S1 grasp](dex3-grasp.md), followed by longer retention checks and a separate transfer study.
