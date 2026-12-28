# Trial 01 · G1 left arm · operator review

**HOLD — physical trial has not started.** Motion Lab can observe a G1
and replay a simulation. It cannot activate, pause, damp or stop a real G1.
Keep the independent stop under the trained operator's control.

## Reference for review

GEAR-SONIC v1.1 simulation `20261228T070907-4358ff3c` used a floating G1,
proxy wrist inertia and no crane. The lab G1 has passive dummy hands.
The intended movement is a small outward raise of the **robot's left**
upper arm with a bent elbow and stationary feet. No grasp or object is needed.
The 16-second reference contains 2 s neutral, 5 s to raise shoulder roll by
20°, 2 s hold, 5 s return and 2 s settle. This excludes initialization.

## Read-only posture check · 2026-12-28 at 07:19 UTC

Medians from 303 distinct body samples over 6.088 s, rounded to 0.1°.
The reference column is for comparison only. Do not use it to position
the robot or predict startup travel.

| Joint | G1 reading | Simulation start | Absolute difference |
| --- | ---: | ---: | ---: |
| Left shoulder roll | 1.1° | 11.5° | 10.3° |
| Left shoulder yaw | −75.3° | 0.0° | 75.3° |
| Left elbow | 88.4° | 34.4° | 54.0° |
| Right shoulder yaw | 53.6° | 0.0° | 53.6° |
| Right elbow | 77.8° | 34.4° | 43.5° |
| Left knee | 15.0° | 38.3° | 23.3° |
| Right knee | 17.8° | 38.3° | 20.5° |

The model started at its nominal pose. The transition from this measured
posture has not been validated. The local evidence is under
`monday/runs/sonic-sensor/20261228T071949Z-left-preflight/`.

## Startup before the arm trial · offline investigation

The local NVIDIA checkout at `b4cf75638c628dc3308004058f15a55914e18e46`
sets a three-second startup interval. In `g1_deploy_onnx_ref.cpp`,
`InitControl()` targets all 29 default angles before the state machine waits
for policy activation. Starting that program can therefore move the robot
before the left-arm trial. The 16-second reference does not cover this phase.

A separate MuJoCo check replayed this startup logic from the median of the
303 body samples. Peak absolute changes from the starting pose included
73.79° left shoulder yaw, 51.11° left elbow and 51.95° right shoulder yaw.
The model also registered wrist-to-hip contact, including in a comparison
run from the nominal pose. These are simulation findings only. The test
fixed the pelvis upright, started at rest, used proxy wrist inertia and
omitted the crane, floor, actual dummy hands and hardware delays. It cannot
predict actual travel, clearance, balance or contact forces. It did not run
policy inference or issue physical commands. See local `initialization.py`
and `initialization.json` in the preflight folder above.

## Repeat check · 2026-12-28 at 07:24 UTC

The requested start before each trial is SONIC's default stance. A second
303-sample reading showed a different posture from the earlier snapshot.
Left shoulder yaw differed from nominal by 12.86°, left elbow by 40.60°,
right elbow by 36.56° and left knee by 24.12°. The same offline startup
approximation from this pose reported peak excursions of 37.85° in the left
elbow and 33.35° in the right elbow, with wrist-to-hip contacts. These values
depend on the artificial support and collision model described above.
Evidence is local under
`monday/runs/sonic-sensor/20261228T072450Z-neutral/`.

## Can the G1 reach neutral from either recorded posture?

**Physical test on hold.** In the 29-joint G1 model with rubber hands,
the final neutral pose was clear. The route to it was the issue. The model
reported left wrist contact with the left hip in every sample from the
second recording, before any simulated movement. This could also reflect
a difference between the collision shapes and the real hardware. Inspect
both wrist and dummy-hand clearances from outside the movement area.

| Offline check | Earlier posture (07:19 UTC) | Later posture (07:24 UTC) |
| --- | --- | --- |
| Recorded poses with modeled contact | 0 of 303 | 303 of 303 |
| Simultaneous joint interpolation, geometry only | 251 of 401 poses | 35 of 401 poses |
| Two-stage arm clearance path, geometry only | 0 contacts in either segment | Contact in 30 of 401 poses in the first segment |
| Dynamic simulations with virtual support | Contact in all 8 runs | Contact in all 8 runs |

The dynamic comparisons used the local NVIDIA `gear_sonic_deploy/g1/scene_29dof.xml`
with gravity. Each case used either torso or pelvis spring support. Both
used an initial support offset for body weight and initial orientation.
We compared the three-second startup, a slower eight-second version,
a smooth transition from a fixed starting pose and a two-stage alternative.
Each included a further two seconds of holding. A separate fixed-pelvis
comparison used the original proxy wrist model. These tests isolate startup
before the learned policy runs. They do not reproduce the crane, measure
contact forces on the G1 or establish safe physical settings.

Local data and offline scripts are in
`monday/runs/sonic-sensor/20261228T072732Z-neutral-study/`. See
`geometry.json`, `clearance.json`, `supported.json` and `staged.json`.
The two-stage geometry result describes the last candidate evaluated.
No deployable trajectory was exported.

### Deployment checks for the lab engineer

The August 29 checkout defaults to `policy/release`, which lacks both
model files here. The verified v1.1 model pair and observation configuration
are in `policy/sonic_v1_1`. The default example motions are unrelated to
this trial. The launcher's missing-file warning does not block continuation.
In the installed C++ source, controller release precedes motion loading.
Initialization reads the latest joint position on each cycle. Its check for
an absent sample does not check sample age in the same way as the later
waiting state. Verify failure handling before considering physical use.

NVIDIA's [release notes](https://nvlabs.github.io/GR00T-WholeBodyControl/)
describe a later change to motor scaling. Review the matching version of
the [model card](https://nvlabs.github.io/GR00T-WholeBodyControl/model_card.html)
and controller together. Nothing in this check changed the installed
controller, gains or mode. Do not use a controller restart as a neutral reset.

## Preparation now

**Supervisor at the crane**

1. Keep control of the independent stop. Follow the lab's procedure to
   secure the G1 before anyone approaches. Keep people out of its movement
   and fall area. Check the chair, table, cables and crane for interference.
2. Verify the rig, harness, clearance and recovery plan under site procedures.
   Leave the robot mode unchanged. Do not reposition its limbs to match this table.
3. Identify the exact G1 variant, firmware and dummy-hand configuration.
   Without a previous deployment record, arrange first-time commissioning
   with a qualified G1 controls engineer. Include the policy, gains,
   startup transition from the supported pose, clearance, stop and recovery.
   Resolve the posture differences before attempting the benchmark.

**Observer at Ubuntu**

1. Open Motion Lab, select **Raise left arm** and review the saved SONIC
   simulation with the supervisor. Keep **Record joints** idle during setup.
2. Confirm fresh telemetry and a clear direct view of the robot. The camera
   was offline during this check. Once the operator confirms the G1 is secured
   and the lab permits a camera service pause, use **Connect camera** and
   verify a fresh image. The head view alone cannot establish clearance.
3. Agree on a verbal stop call and who handles each stop function. If the
   deployment requires a keyboard operator, the observer dashboard cannot
   fill that role. Resolve coverage before any trial.

**Stop here until commissioned.** The lab operator owns startup and recovery
under the approved procedure. Motion Lab has no physical SONIC trial launcher.
The recording button only stores a 16-second joint trace. For a later approved
attempt, preserve the run ID, controller log, timing, observed arm and foot motion,
support interventions, outcome and any abort. A recording alone cannot prove
SONIC controlled the G1 or that it tracked the reference.

See the [lab handoff](../HANDOFF.md#physical-operator-sequence) and
[NVIDIA deployment guidance](https://nvlabs.github.io/GR00T-WholeBodyControl/getting_started/quickstart.html).
