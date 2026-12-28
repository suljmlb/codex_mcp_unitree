# G1 Motion Lab

Start the [shared loopback server](../camera_lab/README.md) and choose **Motion Lab**
in the top navigation. Both sites share one camera session. Opening Motion Lab
automatically starts a subscriber for `rt/lowstate` on the configured wired
interface. This does not publish commands, activate a controller or select
a robot mode. With no telemetry you can still run the simulations.

- Choose **Raise left arm**, **Raise right arm** or **Both arms forward**.
  Left and right are robot-relative. Select **Run simulation** to create a new
  eight-second MuJoCo run. The scrubber, measured and target curves, joint menu,
  history and CSV export work on the same stored trace.
- The virtual plant uses the pinned native build, a floating base, the balance
  policy, 29 actuators and proxy wrist inertia in place of both Dex3 hands.
  The arm references are simulation inputs only. The arm error is RMS over the
  seven joints on the raised side or fourteen joints for the forward reach.
  Body error includes all 29 joints. The targets are interpolated commands.
  Foot contact and ankle drift are simulator measurements at 50 Hz.
- **Record joints** stores eight seconds of passive, approximately 50 Hz
  observations of 29 angles and base tilt for an independently operated trial.
  Selecting a motion labels the recording. It does not establish that the
  movement occurred. The page shows changes from the initial sample and the
  largest sample gap. No physical target, tracking accuracy, foot contact or
  success is inferred. The live camera preview is excluded from the recording.
  Review the [operator checks](../monday/TASKS.md#operator-checks) separately.
- Keep complete runs under `monday/runs/tracking-lab/`. The dashboard retains
  interrupted attempts. If the camera session ends, **Connect camera** requests
  confirmation for another timed reservation. Either page can disconnect it.

Run `/usr/bin/python3 -B tracking_lab/test_tracking.py -v` for disconnected tests.
