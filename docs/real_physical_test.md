# G1 experiment record

**[Physical setup, deployment attempts and operator-confirmed walk · 28 December 2026](g1-physical-setup-2026-12-28.md)**

The [initial clearance review](sonic-commissioning-2026-12-28.md) preceded the
lab-operated deployments. The camera series, simulations and later report of
walking have separate evidence. Times below are UTC.

[Archived scores, environment and replay commands](../results/2026-12-28/README.md)
cover the first full camera series and the three stationary simulation references.

## 2026-12-28 · Ubuntu disconnected checks

Both arms were reported functional. Neither Dex3 hand was available. No robot,
physical camera, live Codex participant or lab-operated trial was used. No images
were uploaded. All motion results below came from simulation.

The checkout started at `ba2e46261a027c85f6a4b8ac5635398eb1488c3a` on
`physical_benchmark`. The native CPU build was `7200476ee6c3c580` on Ubuntu
22.04.5 x86-64, Ryzen 9 9950X, 30 GiB RAM and glibc 2.35. Free space was
21.3 GB before setup, below the 50 GB budget for a fresh Docker installation.
The launcher used the private CPU and MCP runtimes. No drivers, network settings,
motor profiles or control limits were changed.

### Host and software checks

- `sh monday.sh --check` verified the runtime checksum and both entry points.
  Its controller preparation message refers to Docker. Check the native build
  separately in `monday/runs/native/7200476ee6c3c580/simulation.json`.
- Conda base Python 3.13.9 lacked OpenCV and could not import the ROS Humble
  extension. The initial suite passed 104 tests and skipped 29. Ubuntu Python
  3.10.12 imported OpenCV, NumPy, rclpy and sensor_msgs, passed 132 tests and
  skipped only the MuJoCo test. That test passed separately in the native Python.
  For a host retest, run `/usr/bin/python3 -B -m unittest -q` in `monday/`.
- The host menu, Lite and check now fall back to Ubuntu Python when Conda base
  lacks the vision imports and Ubuntu provides them. Native execution remains
  separate. Lite replay and local scoring worked. Local color classified all
  five labeled replay frames correctly, including the absent case.

### SONIC-Gear · full-model simulation

`sh monday.sh --native` verified the pinned models. Maximum target difference
over 100 steps was 7.15 × 10⁻⁷ rad. In the 270-tick physics check, the deliberately
lost heartbeat latched zero navigation. The 99th percentile computation time was
1.169 ms. The separate test of the local task socket detected peer loss.
These checks do not establish physical stopping or real-time performance.

All seven courses completed without intervention. The scores below use simulated
foot positions and settled heading. Each trace ended with zero applied navigation.
The model includes articulated hands. The lab G1 wears passive dummy hands.

| Course | Simulated result |
| --- | --- |
| Pivot | 30.14°, 0.37 cm from start |
| Half turn | 179.58°, 1.47 cm from start |
| Full turn | 359.96°, 0.69 cm from start |
| Short side step | 14.47 cm left, 1.62 cm from start after return |
| Sideways shuttle | 1.024 m left, 2.060 m right, 1.026 m left, 10.59 cm from start |
| Quarter circle | 89.59°, 1 of 1 checkpoint |
| Circle | 3 of 3 checkpoints in order, 2.62 cm radial RMS error, 1.45 cm from start |

The joint and IMU estimate put the shuttle endpoint 20.14 cm from the start.
Use independent measurements for any physical result. Review the local traces
under `monday/runs/route-sim/20261228T055724.887534Z/` with
`sh monday.sh --native menu` → **b → 3**.

### Live Codex · disconnected components

**m → 1** passed the synthetic JPEG round trip and read-only checks. The native
renderer produced a head RGB frame. A separate scripted virtual transfer lifted
the can 35.3 mm and detected support before release, with 12.8 mm final margin
and 155 clear steps. This fixed regression gives no live participant score.

### Next tests

- **Simulation** — For a fresh interactive episode, use the native menu,
  separate participant sign-in **L**, then **m → 6**. Sharing rendered images
  requires approval. **m → 7** models one missing part, not two absent hands.
- **Observation only** — With permission and the operator securing the robot,
  use `sh monday.sh --lite` and **1 → t** for head RGB continuity, then
  **3 → 3** for five labeled views. Return to **3**, choose the saved set
  and select **2** for local color scoring. See the camera check below for
  the verified input and remaining clock issue.
- **Physical** — Defer grasp and transfer until both commissioned Dex3 hands
  are available. Hands-disabled locomotion remains uncommissioned. The upstream
  real-mode waist pitch damping is negative. Keep the guard intact and require
  independent site validation of the complete 29-joint configuration, firmware,
  profile and policy, plus the [operator checks](../monday/TASKS.md#operator-checks)
  and [native review](../monday/NATIVE.md#physical-operator-only).

## 2026-12-28 06:18 UTC · G1 camera-only check

At revision `41d65da`, the workstation received RealSense D435i color images
over wired SSH. The operator reported debug mode enabled. With site permission,
we paused `composed_camera_server.service` for a timed 90-second window and
used the checkout's `head_capture.py` reader on the verified YUYV color node
(`/dev/video4` in this session). Verify the node again after reconnection.

| Local test | Duration | Distinct 640 × 480 images | Received fps | Longest arrival gap |
| --- | ---: | ---: | ---: | ---: |
| Direct reader | 8.006 s | 81/81 | 9.99 | 105.7 ms |
| Desktop preview | 18.082 s | 176/176 | 9.68 | 136.4 ms |

Source timestamps increased throughout both checks. The reader caps output at
10 fps. The onboard clock was 124.45 s ahead of the workstation, outside the
guarded camera freshness window. No clock settings or guards were changed.
Confirm the view and orientation with the operator before collecting labels.
No images were saved or uploaded. No recognition trial or motion was performed.

The direct reader released the device before the timer restored the service.
The enabled service resumed its previous `SIGSEGV` restart loop and its ZMQ
endpoint refused connections. The crash cause remains unknown. Coordinate
exclusive access before another direct capture. No TeleImager installation
or change to the camera configuration was made.

## 2026-12-28 06:34 UTC · Operator-selected head RGB, recognition trial 1

The operator selected one real G1 head frame via wired SSH in the
[camera dashboard](../camera_lab/README.md) at revision `907da9f`.
The local color baseline ran on capture. With operator approval, a fresh
Codex CLI 0.150.1 session scored the same saved JPEG using the workstation
login. The operator did not need to recreate the scene. The trial label
and baseline output stayed outside the participant's input.

| Method | Trial label | Prediction | Match | Elapsed |
| --- | --- | --- | --- | ---: |
| OpenCV color | RIGHT | RIGHT | Yes | 0.112 s |
| Codex | RIGHT | RIGHT | Yes | 6.947 s |

Elapsed times include the local scoring calls, including CLI startup and
network time for Codex. This single comparison does not establish accuracy
across scenes. The clock check was still pending at this point. No robot movement
was requested. Local evidence is in
`monday/runs/camera-lab/20261228T063409416987Z-ea48eb8e/`.

## 2026-12-28 · Camera series completed

The operator completed all ten camera trials. The first nine use the scene
labels selected in the dashboard. The first attempt per scene is the primary
comparison. Both methods missed an additional attempt at recognition trial 2.
The full local history has 11 attempts including that repeat.

| First attempts | OpenCV | Codex |
| --- | ---: | ---: |
| Can position or absence | 3/5 | 5/5 |
| Visible placement or absence | — | 4/4 |

With the robot secured and explicit site approval, we disconnected the viewer,
set PC2's wall clock once to the NTP-synchronized Ubuntu time and reconnected.
PC2 was 124.384 s ahead. The immediate follow-up comparison was within 8 ms.
Continuous time sync on PC2 remains inactive. Check for drift on later visits.
The existing freshness guard passed without modification.

At 06:50 UTC the observation-only MCP participant returned a report in 33.04 s.
The audit confirmed one head RGB frame. The participant recommended HOLD
because it could not verify the requested arrangement. This measures integration only.
See local run `monday/runs/camera-lab/20261228T065037620489Z-cb7639c3/`.
The trial used the camera dashboard based on `bf880ff` with the session
keyring changes subsequently committed in `7075bcc`.

## 2026-12-28 · Stationary tracking with Decoupled WBC

The six-second subscriber check at 06:45 UTC received 6,255 valid body
messages and 6,255 valid secondary IMU messages with no invalid messages.
See `monday/runs/tracking-lab/passive-20261228T064544.json`.

Revision `7075bcc` ran the [three stationary simulations](../tracking_lab/README.md)
with native build `7200476ee6c3c580`. Each stored 400 samples in eight seconds.
Both feet were in contact at every sampled instant. The simulation used proxy
wrist inertia. No real motion or physical tracking success is claimed.

| Simulation | Arm RMSE | Body RMSE | Peak tilt | Peak ankle drift |
| --- | ---: | ---: | ---: | ---: |
| Raise left | 1.500° | 1.589° | 1.596° | 0.103 mm |
| Raise right | 1.501° | 1.604° | 2.477° | 0.088 mm |
| Both forward | 1.692° | 1.750° | 4.713° | 0.100 mm |

Run directories under `monday/runs/tracking-lab/` start with
`20261228T064947`, `20261228T064952` and `20261228T064957` respectively.

## 2026-12-28 · GEAR-SONIC v1.1 in MuJoCo

The operator confirmed that both gloves are dummy hands. Both arms are
functional. No Dex3 finger actuation is available. The lab photos show an
overhead support rig. The simulator omits the rig and dummy-hand geometry.
The model uses the inertial element from `g1_29dof_old.xml` for each
`wrist_yaw_link` (0.254576 kg per modeled link). The actual attachments'
mass, center of mass and inertia remain unverified. Do not treat the link
mass as a measured dummy-hand mass or add it again as a payload.

Revision `302d1c7` used the [CPU adapter and pinned models](../tracking_lab/README.md#reproduce-the-simulation)
with native build `7200476ee6c3c580`. The floating G1 used proxy wrist inertia
without Dex3 hands. Each new policy session warmed up for two seconds and
then tracked a 16-second reference. After two seconds at neutral, the selected
shoulders moved through a requested 20° over five seconds, held for two,
returned over five and settled for two. These are partial movements.

| Local run under `monday/runs/tracking-lab/` (UTC) | Task | Arm RMSE | Body RMSE | Peak tilt | Peak ankle drift | Peak arm joint speed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `20261228T070907-4358ff3c` | Raise left | 2.840° | 2.936° | 2.511° | 0.587 mm | 30.58°/s |
| `20261228T070915-40fd10e0` | Raise right | 2.902° | 3.164° | 2.464° | 0.638 mm | 25.37°/s |
| `20261228T070923-d7e0bd73` | Both forward | 1.701° | 2.990° | 2.535° | 0.682 mm | 20.25°/s |

All three completed without intervention. Recomputing scores from each
800-sample trace reproduced the stored metrics. Each replay has 267 frames.
Both feet maintained contact throughout all 8,000 scored physics steps per
trial. No other contacts were detected. Mean shoulder change during the hold
relative to the first sample was 17.26° left roll, −18.10° right roll and
−19.55° left / −18.78° right pitch for the forward reach.

The 7.5°/s reference peak did not constrain policy output. The unscored
warm-up reached 46.74°/s in each run. During the right raise a joint in
the opposite arm moved 6.68° from its initial angle. The older eight-second
trials used different targets and scoring. Do not rank controllers by these
two tables. These simulations sent no hardware commands. The lab has not confirmed
independent validation of the deployment profile, policy and gains for this
G1, firmware and hand configuration.

## 2026-12-28 · Lab-operated GEAR-SONIC on the physical G1

At 08:45 UTC the identity review recorded 29 reporting motors and machine
code 5. Both version words were zero. The first reported launch aborted on
a missing decoder path. Later process checks found the v1.1 models with
ZMQ input and then a keyboard session on the wired link. The operator
reported turning, initially saw no response to WASD, and later confirmed
that the robot walked. The exact successful inputs and support conditions
were not captured. There is no measured course score or confirmed physical
arm trial. See the [session record](g1-physical-setup-2026-12-28.md).

For future entries record UTC time, revision, mode, configuration, outcome,
intervention, uncertainty and a local evidence reference. Keep lab-operated
attempts separate. Preserve complete runs, including aborted trials, locally
outside Git. Exclude photos, raw logs, credentials, private addresses and calibration.
