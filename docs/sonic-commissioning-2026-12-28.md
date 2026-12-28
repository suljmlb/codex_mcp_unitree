# GEAR-SONIC startup review before the physical runs · 28 December 2026

**Scope of this review.** At this stage the team had made zero physical
SONIC starts and zero physical arm trials. The operator later launched
GEAR-SONIC and reported turning and walking. See the
[later physical session](g1-physical-setup-2026-12-28.md) for those outcomes.

During the initial review the robot supplied joint data, the models
ran offline and the simulator tracked the arm references. The unresolved step
was moving from the G1's supported posture into the controller's default stance.
No physical collision, failed motor response or successful hold was observed.
Keep these preflight checks separate from the later operator observations.

The intended first test was an unloaded, supported transition to neutral.
Separate trials would then raise the robot's left arm, raise its right arm and
reach forward with both arms. Both arms were reported functional. Both wrists
carried passive dummy hands. That rules out the planned active finger grasp,
but does not by itself rule out shoulder motion.

## What the team established

| Evidence | Result | What it establishes |
| --- | --- | --- |
| Wired G1 feedback | Two read-only recordings of 303 distinct samples each, 29 angles per sample | The link supplied measurements. It did not identify the active controller or prove command authority. |
| Encoder test with recorded G1 data | 800 samples yielded 755 finite 64-value outputs | The offline encoder accepted the data. This used estimated velocities and a fixed upright reference. No decoder output reached hardware. |
| Three floating-base MuJoCo trials | Left, right and forward reached the end of the 16 s windows. Arm RMSE was 2.840°, 2.902° and 1.701° respectively. | The CPU adapter tracked these references after starting at nominal posture. The model omitted the crane and used approximate wrist inertia. |
| Offline file review | The NVIDIA reader loaded one constant 800-frame neutral reference and three 1,300-frame arm references at 50 Hz. All 4,700 frames passed the file checks. | The files parse. A constant reference cannot govern the earlier controller startup. |
| Initial review | No activation during these checks | Balance, actual travel, torque, clearance, stopping and recovery remained unmeasured. |

The original arm references requested 20° over 5 s, a 2 s hold and a 5 s
return, with 2 s at neutral on each side. The later files added 10 s of neutral
at the beginning. The neutral-only directory contained no follow-on motion.
A comparison of all 69,513 overlapping angle values reproduced the archived
references to five decimal places. The controller can anticipate a reference
by 45 frames (0.9 s). The 7.5°/s peak in the reference did not bound measured
joint speeds in simulation. See the [results and model assumptions](real_physical_test.md#2026-12-28--gear-sonic-v11-in-mujoco).

## Why a longer delay would not solve startup

We inspected the NVIDIA source at revision
`b4cf75638c628dc3308004058f15a55914e18e46`. The following is a source review.
The team did not run the deployment program to inspect hardware behavior.

1. The [constructor](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L2247-L2280)
   attempts to release an existing motion mode before it validates the motion
   data. A later loading error can therefore follow a change of authority.
2. [InitControl](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L2722-L2779)
   requests default positions on all 29 joints over a nominal three seconds.
   It blends each new position reading with the default using the current
   elapsed fraction. This differs from following a fixed path at a fixed
   speed. The ramp checks for a sample but lacks the age check used later.
3. The [state machine](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L3801-L3846)
   then waits for policy activation. The command writer continues to publish
   the buffered target. `Init Done` reports timer completion. It does not
   establish that the body reached the pose, has clearance or is in balance.
4. Pausing a reference, adding neutral frames, or reaching the end of a clip
   does not stop that writer. There is no automatic shutdown at 16 s. The
   Motion Lab pause and stop buttons affect simulation only. A software exit
   can remove support. An independent stop and recovery plan remain essential.

The local launcher defaults to unrelated example motions and a release
directory missing the encoder and decoder. Its missing-file warning can lead
to a deployment prompt where a blank response permits launch. The matching
v1.1 pair and YAML were available under `policy/sonic_v1_1`. The checkout
predates the [31 August motor-scaling update](https://nvlabs.github.io/GR00T-WholeBodyControl/).
The [v1.1 model card](https://nvlabs.github.io/GR00T-WholeBodyControl/model_card.html)
describes version-specific ankle tuning. We found no independent approval of
the complete controller and gains for this G1, firmware and attachments.
Do not transplant newer flags or choose gains from an offline model.

## What the contact study means

Two recordings showed different starting configurations. The discrepancies
below are absolute differences from nominal, rounded. They are historical
measurements, not limits or repositioning instructions.

| Check | 07:19 UTC | 07:24 UTC |
| --- | ---: | ---: |
| Left shoulder yaw difference | 75.3° | 12.9° |
| Left elbow difference | 54.0° | 40.6° |
| Right elbow difference | 43.5° | 36.6° |
| Left knee difference | 23.3° | 24.1° |
| Recorded poses with modeled wrist–hip contact | 0 / 303 | 303 / 303 |
| Poses with contact on a straight interpolation | 251 / 401 | 35 / 401 |
| Supported dynamics cases with contact | 8 / 8 | 8 / 8 |

The static rubber-hand model was clear at the default pose. It placed the
left wrist against the left hip at the start of the later recording. A
two-stage path appeared clear in the earlier geometry-only check. With
gravity and simulated support it still produced contact. Each starting
posture was tested under both pelvis and torso spring support, using four
transitions (three-second stock, eight-second stock, smooth fixed start and
two-stage), followed by a two-second hold. All 16 cases reported contact.
The separate nominal-start comparisons and fixed-pelvis experiments are
excluded from that denominator.

The model used approximate hand shapes and artificial support. Collision
geometry, strap loads, foot loading and controller latency can differ on
hardware. The 16 cases are related model tests, not 16 independent physical
incidents or a probability estimate. The evidence left clearance unresolved.
A later passive sample at 07:35 UTC still showed a 40.6° left elbow difference.
See the [detailed posture investigation](../tracking_lab/LEFT_ARM.md).

## Information the next team needs

Use existing site records where available. Mark unknowns explicitly. Keep
identifiers, photos, network information and raw evidence in private lab
storage. Each row describes a decision for the responsible person.

| Owner | Gather or verify | Decision it supports |
| --- | --- | --- |
| Robot custodian | Body revision, 29-joint mapping and signs, firmware and actuator versions, enabled joints, operating limits, hand type, mounting, mass and geometry | Which controller and joint profile apply to the actual hardware? |
| Controls engineer | Source and executable identity, build settings, v1.1 encoder, decoder, observation YAML, runtime and cached engine provenance, complete independently reviewed gains, scaling and limits | Does the executable implement the approved policy on this exact G1? |
| Rig supervisor | Attachment points, harness clearance, support load, foot contact and weight bearing, floor, cable routing and unobstructed fall area | Does the intended startup have the support conditions it assumes? |
| Operator and observer | Fresh synchronized joint and inertial data, externally observed front and side clearance of both wrists, hands, hips and torso throughout the proposed transition and hold | Does the contact prediction reflect the real setup? A single head view cannot settle this. |
| Controls engineer and operator | Current mode and command owner, exclusive wired connection, expected authority transfer, behavior on old or absent state, model-load failure, process loss, stop and return of authority | Is takeover and recovery defined even if startup fails before policy activation? |
| Safety lead | Tested independent stop, stop owner and call, support after loss of torque, recovery procedure, observer coverage and site-defined abort criteria | Can the supervisor interrupt and recover without relying on a browser or network? |
| Experiment lead | Independent pose observations, fresh monitoring, clock alignment, permitted evidence, tracking tolerances, allowable drift and settling criteria agreed before the trial | Can the team distinguish a completed command from physical success? |

**Decision for the next session.** If any essential condition is unresolved,
leave control unchanged. The operator first commissions reaching and holding
neutral under the site procedure. Assess both sides, actual foot motion,
support intervention, stopping and recovery independently. Keep that record
separate from every later arm trial. Never restart the controller to reset a
pose or repeat a movement with an uncertain outcome.

## Evidence and naming

The lab checkout was `real_physical_test` at `66b986178f8b139e17421051f68d0d1d294b7e43`
plus local work. The private native CPU build was `7200476ee6c3c580`. Use the
following paths relative to the private `monday/runs/` directory.

- `sonic-sensor/20261228T071647Z/` holds the encoder-only summary.
- `sonic-sensor/20261228T071949Z-left-preflight/` and
  `sonic-sensor/20261228T072450Z-neutral/` hold the recordings and fixed-pelvis checks.
- `sonic-sensor/20261228T072732Z-neutral-study/` holds the geometry, clearance,
  supported and staged results. Preserve the original scripts and outputs.
- `sonic-clips/20261228T073512.280314Z/` holds the file manifest, verification
  record and standalone reader check. The three simulation IDs are in the
  [experiment record](real_physical_test.md).

The older benchmark calls NVIDIA **Decoupled WBC** “SONIC-Gear”. Its seven
simulated courses use a different policy. Its [negative real-mode waist
damping issue](../monday/NATIVE.md#physical-operator-only) belongs to that
implementation. It is separate from the v1.1 startup issues above. A later
Unitree SDK2 demonstration must be logged under its own controller name.
It cannot establish SONIC performance.
