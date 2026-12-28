# G1 Motion Lab

Start the [shared loopback server](../camera_lab/README.md) and choose **Motion Lab**
in the top navigation. Both sites share one camera session. Opening Motion Lab
automatically starts a subscriber for `rt/lowstate` on the configured wired
interface. This does not publish commands, activate a controller or select
a robot mode. With no telemetry you can still run the simulations.

## GEAR-SONIC v1.1 · simulation only

- Choose **Raise left arm**, **Raise right arm** or **Both arms forward** and
  select **Start live simulation**. Left and right are robot-relative. Each
  trial requests a partial 20° shoulder excursion with bent elbows. After
  two seconds at rest, the reference takes five seconds to reach, holds for
  two seconds, returns over five seconds and settles for two. The reference
  speed peaks at 7.5°/s. A learned policy can move any joint faster.
- The floating MuJoCo G1 has 29 actuators and proxy wrist inertia in place
  of both Dex3 hands. The chart compares measured angles to the requested
  motion reference. Arm RMSE uses seven joints for a raise and fourteen
  for the forward reach. Body RMSE includes all 29. The result stores contact
  changes and peak arm speed at 500 Hz and the chart samples at 50 Hz.
  An initial two-second simulation warm-up precedes the scored window.
- Earlier eight-second Decoupled WBC trials remain in history. They used
  different references, amplitudes and scoring targets. Their errors are
  unsuitable for a direct controller comparison. See the earlier
  [offline replay](../results/2026-12-28/README.md).

## Rehearsing Pause and Stop

The simulation has its own view. The controls apply only to that running
MuJoCo session. The web server rejects these requests for physical
recordings, replays and other run IDs. The physical G1 remains read-only.
The operator at the crane retains the independent stop.

- **Pause** freezes simulated time, including physics, policy inference
  and the motion reference. **Resume** continues the same virtual trial.
  Pausing reference playback on a balancing robot cannot guarantee this.
- **Stop** takes precedence during loading, running or pause. It ends
  tracking and simulates 1.5 seconds of velocity damping using the model's
  existing damping coefficients. The unsupported simulated body can fall.
  The run cannot resume. The partial trace and damping poses remain local
  and the run receives no completion score.
- The simulator acknowledges changes independently of the request.
  If status is unknown, the browser cannot confirm the transition.
  Closing the page does not stop a run. A 90-second worker limit including
  pauses ends tracking with the same simulated damping sequence.

No deployable G1 damping or hold behavior has been validated here.
Before any physical integration the lab must validate the exact controller,
gains, firmware and payload, including support and recovery, loss of the
observer connection, stop authority and independently verified mode feedback.
See the [operator checks](../monday/TASKS.md#operator-checks).

## Passive observation

- **Record joints** stores sixteen seconds of passive, approximately 50 Hz
  observations of 29 angles and base tilt for an independently operated trial.
  Selecting a motion labels the recording. It does not establish that the
  movement occurred. The page shows changes from the initial sample and the
  largest sample gap. No physical target, tracking accuracy, foot contact or
  success is inferred. The live camera preview is excluded from the recording.
  Review the [operator checks](../monday/TASKS.md#operator-checks) separately.
- Keep complete runs under `monday/runs/tracking-lab/`. The dashboard retains
  interrupted attempts. If the camera session ends, **Connect camera** requests
  confirmation for another timed reservation. Either page can disconnect it.

## Reproduce the simulation

Use the [native CPU setup](../monday/NATIVE.md) for the checked MuJoCo
assets, private Python and ONNX Runtime. This workstation has a separate
NVIDIA checkout at `~/Documents/GR00T-WholeBodyControl`, revision
`b4cf75638c628dc3308004058f15a55914e18e46`. Set `SONIC_DEPLOY_DIR` to its
`gear_sonic_deploy` directory if elsewhere. The expected files are the
v1.1 encoder, decoder and observation YAML under `policy/sonic_v1_1` from
[NVIDIA's model release](https://huggingface.co/nvidia/GEAR-SONIC/tree/6733128a3d8a523b1418b06bca3cdf61c8b0987f/sonic_v1_1)
and `src/g1/g1_deploy_onnx_ref/include/policy_parameters.hpp`. Keep the
four files together. The adapter checks their SHA-256 digests and uses
`/usr/bin/g++` to extract simulation constants from the verified header.
Weights and compiled engines stay outside this repository.

Launch `/usr/bin/python3 -B camera_lab/server.py --open` without a robot
host to use only local simulations. Open Motion Lab. The
[adapter](sonic_sim.py) uses both networks on CPU in G1 mode. The encoder
assembles ten reference poses and velocities at offsets 0, 5, …, 45 in
the 50 Hz reference and heading-relative upright orientations. The decoder
combines the 64-element token with ten samples of simulated body state and
past actions. It drives all 29 simulated joints. There is no planner,
real-time scheduling claim, DDS writer, TensorRT deployment or hardware
startup. This tests the local adapter, not deployment equivalence.

Use `/usr/bin/python3 -B tracking_lab/test_tracking.py -v` for disconnected
dashboard checks. Run `tracking_lab/test_sonic.py` with the private native
Python for observation layout, speed bounds and checkpoint mismatch tests.
