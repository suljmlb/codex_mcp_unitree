# GEAR-SONIC v1.1 research checklist for the next physical G1 session

[Visit summary](g1-lab-day-2026-12-28.md) · [Physical inventory](g1-physical-setup-2026-12-28.md) · [Controller audit](../results/2026-12-28/controller-review.md) · [Attempt form](g1-trial-record-template.md)

**Start with the last known state, device record and installed build.** These
three investigations can proceed in parallel without moving the robot. The
operator reported a walk on 28 December. The successful input sequence,
support conditions and final control owner were never established. A prior
walk cannot answer those questions for a new session.

This is a proposed investigation plan for this installation. The lab's
trained operator owns physical support, startup, activation, stop and recovery.
Use existing records first. For each item retain the evidence, date, applicable
build, responsible reviewer and any residual uncertainty privately. An open
box means the next team should verify applicability, including checks the team
reported doing last time. Record a reason for every inapplicable item. The
lab sets quantitative acceptance and stop limits using the exact equipment
and its approved procedures. This list grants no authority to move the robot.

## A · Resolve before a physical takeover

### 1. Reconstruct the last session and confirm the current owner

**Lab operator and deployment engineer.** Produce a time-ordered session log
and an independently verified present-state record.

- [ ] Reconcile terminal output, operator recollection, controller logs and any permitted video. Identify the missing-model abort, ZMQ session, keyboard session and successful walk separately.
- [ ] Identify the executable, working directory, arguments, selected reference, input owner, planner mode and gait for each process where possible. Mark any untraceable walk settings unknown.
- [ ] Recover the actual support or human assistance, walking direction, stop request, observed response, last mode and recovery. Six log files do not give a trial count.
- [ ] Establish what currently holds the body, which service owns each control interface and whether any previous process is still writing. Include remote hosts, terminals, launch services and auto-restarts.
- [ ] Document the expected mode before takeover, the evidence confirming transfer, and who verifies the final owner after a normal exit, crash or incomplete transfer.

### 2. Identify the exact G1 and mechanical configuration

**Equipment custodian and Unitree support.** Produce a dated device record
matched privately to the specific body and installed accessories.

- [ ] Confirm model, hardware revision, joint count, enabled degrees of freedom and wrist design from inventory or vendor records. Resolve the exact EDU variant if applicable.
- [ ] Obtain the installed motion service, system firmware, motor controller and actuator versions from the maintenance interface or release record. Preserve which component each version describes. The DDS words `[0, 0]` do not identify a release.
- [ ] Match SDK2 version, message definitions, supported modes and machine code to the documented hardware. Distinguish the 29 reporting motors from reserved array slots.
- [ ] Review existing service and joint-zero records, repairs, encoder offsets, damaged parts, arm restrictions and outstanding faults. Identify changes since the last functional check.
- [ ] Confirm the installed gloves, mounting adapters, fingers and payload on **both** sides. Verify the body and hand command paths expected for passive attachments.
- [ ] Establish allowable voltage, battery condition, current, temperature, duty cycle, torque, speed, joint travel and fault behavior for this unit. Record how each relevant limit or alarm is observed.
- [ ] Identify what happens mechanically on damping, power loss, motor faults or brake changes where applicable. Match those states to the supported recovery procedure.

### 3. Establish support, clearance and the environment

**Rig supervisor and mechanical engineer.** Produce a private setup drawing
or annotated photos, a load assessment and a clearance review for the actual
starting posture. The [earlier study](../results/2026-12-28/sonic-evidence.md)
used approximate geometry and virtual springs.

- [ ] Verify approved crane and sling load, inspection status, attachment points, strap routing, available travel, slack, possible swing and how a loss of standing support is caught.
- [ ] Document foot contact, weight borne by each foot and the overhead system, tether tension and support direction at rest and through the proposed motion. Identify what is merely visible and what was measured.
- [ ] Check the intended support state against the balance assumptions of the selected policy. Determine whether the rig constrains pelvis or torso movement or unloads a foot.
- [ ] Establish glove and wrist dimensions, offsets, mass, center of mass and inertia, including adapters. Compare model geometry and link inertia without counting the same mass twice.
- [ ] Capture the current full 29-joint posture, joint speeds, body orientation and visible hand position using approved passive records. Repeat after a pose or rig change. The two earlier postures differed substantially.
- [ ] Compare real and modeled wrist, glove, hip and torso clearances on both sides. Investigate why the model predicted contact even in three nominal-start controls. Establish the minimum acceptable margin and uncertainty with the lab.
- [ ] Account for the full swept volume during takeover, approach to default, hold, policy activation, balance corrections, planned movement, return, damping and recovery. Check pinch points at straps, shoulder, elbow, torso, thigh and wrist.
- [ ] Check floor traction, slope, trip hazards, crane base and casters, cable slack, tether routing and obstacles. Include the table and camera equipment if present.
- [ ] Mark the usable area, possible fall and swing zones, escape routes and observer positions. Assign spotter, stop operator and supervisor duties, communication and site-required protective equipment.

### 4. Pin the release and verify the controller profile

**Controls engineer and build owner.** Deliver a reviewed configuration and
file manifest for this G1, including the firmware match. A controller profile
here means the exact mapping from model outputs to motor commands, including
joint order, offsets, scaling, limits and gains.

- [ ] Identify the NVIDIA checkout and local diff, compiler, SDK libraries, launcher, executable and actual linked libraries. Separate the tactile checkout and Monday's Decoupled WBC build from GEAR-SONIC.
- [ ] Verify the [six local file identities](../results/2026-12-28/gear-sonic.sha256), launcher and deployment source. Record any difference and its explanation. Preserve the exact reviewed artifact.
- [ ] Pair the v1.1 encoder, decoder and observation YAML. Confirm model input names, shapes, history length, token layout, update rates, frame conventions, normalization and expected finite values.
- [ ] Verify the V2 planner and its configuration if required. Establish whether planner assets are loaded even for the proposed stationary case. Check every required file before any release of control.
- [ ] Inventory CPU and GPU, driver, CUDA, TensorRT, inference precision, generated engine provenance and cache compatibility with this host and model. Rule out stale engines after an update.
- [ ] Compare SDK, model and reference orders by joint name. Check axis signs, radians versus degrees, rest angles, zero offsets, waist and ankle modes, output scales, torque feedforward and clipping.
- [ ] Trace the actual stiffness and damping arrays through initialization, waiting, policy output and shutdown. Compare the compiled values and effective scaling with the site or vendor's supported values for this firmware and load.
- [ ] Resolve whether the newer optional ankle scaling applies to this exact release. The installed launcher predates those options. Keep the separate Decoupled WBC waist damping issue with that controller.
- [ ] Review hand initialization and writer calls even with passive hands. Establish whether hand topics, devices, calibration routines or service requests can still be active.
- [ ] Establish expected control deadlines, network and inference latency, jitter, CPU/GPU load, command age and behavior after missed deadlines. Check measured timing against the approved bounds for the actual runtime.
- [ ] Obtain an independent controls review covering the full combination of body, firmware, attachments, gains, behavior and recovery. Record evidence and scope. A checksum match alone leaves compatibility open.

### 5. Check sensing, timing and exclusive command ownership

**Network and instrumentation leads.** Produce a source map and time-aligned
baseline from the approved observer. Keep private network details off GitHub.

- [ ] Identify the intended robot, wired adapter, DDS domain and peers. Check namespaces, multicast routes, container bridges and any simulation publishers that could reach the same transport.
- [ ] Establish one authorized command source. Count feedback publishers separately. A single state publisher cannot rule out competing command writers.
- [ ] Verify state and IMU identifiers, CRC, monotonic ticks, rates, duplicate and dropped samples, age, gaps, mode fields, fault flags and finite values. Record the observer sampling rate separately from the bus rate.
- [ ] Review freshness enforcement at **every** stage, especially initialization where the older code checks for a sample without the later age test. Resolve stale buffered targets and input after reconnect.
- [ ] Confirm time alignment between workstation, robot, PC2 and independent observer. Log offsets and drift before and after each attempt, UTC and monotonic times, source timestamps and receipt times.
- [ ] Check camera service ownership, D435i node and stream format. Investigate the service crash and refused ZMQ connection with the custodian. Arrange permission and restoration for any temporary change.
- [ ] Verify live head RGB, frame age and continuity for the planned monitoring period. Arrange an independent view of feet, hands, support and route when the head camera cannot show them. Agree how loss of visibility ends the trial.
- [ ] Confirm permission for capture, storage, image transmission and retention. Keep operator annotations and independent measurements out of participant inputs.

### 6. Resolve input behavior, stopping and recovery before relying on them

**Operator, controls engineer and supervisor.** Produce a failure-response
table with the triggering condition, expected state, independent indication,
responsible person, stop method and recovery for each case.

- [ ] Establish the exact input backend, local terminal focus, external command source, active mode, selected clip and planner state. Reconcile gamepad START under ZMQ and keyboard heading with no initial translation.
- [ ] Check key repeat, retained momentum, simultaneous requests, deadman behavior, stale input, focus loss and switching between managers. Determine how to recognize idle versus a persistent navigation request.
- [ ] Trace the difference between pausing playback, ending a file, returning the cursor to zero, requesting idle, terminating the writer and entering damping. Document what output remains in each state.
- [ ] Identify where the previous motion mode may be released before a model-load failure. Cover missing files, invalid motion, startup exception, failed activation and failed handback.
- [ ] Review independent stopping authority and the site's tested stop evidence for this configuration. Verify availability under loss of host, keyboard, network, power, feedback or software. Identify what support remains after each stop.
- [ ] Define who can call a stop and the observable triggers, including contact, tension or foot-load change, slipping, tracking error, tilt, unexpected motion, stale telemetry, mode mismatch and lost visibility.
- [ ] Review recovery for a suspended, partially supported or fallen body, unexpected hand movement and uncertain control ownership. Establish who can verify a settled state and authorize access to the area.
- [ ] Rehearse failure cases offline or on an approved isolated bench, including stale data, heartbeat loss, controller crash, rejected transfer and interrupted logs. Never unplug a moving robot as a test.
- [ ] Agree how to handle an uncertain outcome. Preserve evidence, establish physical state and control owner and require a new decision before any further attempt. A restart is a new takeover.

## B · Define the first measured attempt before authorizing it

**Operator and experiment lead.** Agree the observation plan and numerical
criteria beforehand. Some entries below can only be completed after a
separately approved physical attempt. This section separates that evidence
from what can be learned at a desk.

- [ ] Select a single objective for the first recorded trial, such as the supported transition to default with no planned arm or locomotion request. Define exactly whether activation or playback is included.
- [ ] Check the selected reference directory, file hashes, first and last poses, clip name, default index, loop or rewind behavior and absence of unrelated automatic transitions. Keep the 13 example motions separate.
- [ ] Define the acceptable posture error by joint, time to settle, hold window, tilt, unintended travel, contact, foot and rig loads, velocities, effort and stopping behavior. Identify sensors, uncertainty and who judges each criterion.
- [ ] Agree how to record state **before** transfer, during the three-second ramp, waiting, any activation, hold, stop and recovery. Include requested and actual angles, command/feedback age, mode, IMU, motor status and independent observations.
- [ ] Review the evidence for section A and the trial scope with the responsible people. Record their disposition in the [private form](g1-trial-record-template.md) before any takeover.
- [ ] After an approved attempt, compare measured trajectories and closest clearance with expectations. Identify any compensation outside the target joints and any intervention.
- [ ] Measure stop request to physical response and to rest, residual travel, loss of support and final controller ownership. Preserve timed evidence through recovery even when the attempt aborts early.
- [ ] Decide whether the data support a repeat, an investigation or a change of scope. Document failures and missing evidence. Do not count the initialization message as proof that the robot reached neutral.

## C · Additional work for each later experiment

### Arm references

**Motion and controls team.** Keep a separate record for each side and the
two-arm reach. Verify the transition back to the same start before comparing.

- [ ] Validate clip format, joint order, timing, pose continuity, velocity and acceleration, interpolation, file boundaries, lookahead and any controller clipping. The encoder can see 45 frames ahead at 50 Hz, or 0.9 s.
- [ ] Distinguish the 16 s constant file from the 26 s arm files with a 12 s lead-in, 5 s outward phase, 2 s hold, 5 s return and 2 s settle. Verify which file was actually loaded and when playback started.
- [ ] Review peak measured speed, wrist path, balance response and opposite-arm movement, including warm-up. The simulated peak exceeded the reference peak. Restrict any test to independently reviewed bounds.
- [ ] Specify shoulder change from measured start, arm and body tracking error, hold average, overshoot, return error, tilt, foot movement and intervention criteria. Preserve both the request and response.
- [ ] If using SDK2 instead, verify the exact taught action, firmware service, starting state, affected joints, ownership and stop behavior separately. A preview angle or accepted API call does not establish physical tracking.

### Locomotion

**Route supervisor and observer.** A qualitative walking report and a scored
course are different evidence. Keep the rig's contribution visible.

- [ ] Confirm planner initialization, gait, heading convention, travel frame, direction changes, persistence and expected idle/stop transitions for the exact input build.
- [ ] Establish route bounds, overrun allowance, sling travel and human or crane assistance. Account for turning radius, cable drag and the possible discrepancy between estimated and physical travel.
- [ ] Record independent start and finish position, heading, checkpoints, time, stop latency and distance, drift, number of steps and interventions. Preserve joint/IMU estimates as a separate series.
- [ ] Match repeat conditions and report partial courses and operator assistance. Change one experimental variable at a time and assign a new attempt ID.

### Manipulation and perception

**Manipulation lead and benchmark operator.** These are additional questions
for a future grasping experiment. They do not block studying a stationary
body or reviewing an existing walk.

- [ ] Establish whether suitable actuated hands or another supported end effector are available. Review their mounting, payload, calibration record, control authority, grasp effort, release and recovery separately.
- [ ] Validate reachable workspace, hand–table clearance, object contact limits and support before release. Define observable success for lifting, carrying, placing and clearing the object.
- [ ] For the live benchmark preserve fresh head RGB only, stationary feet, bounded actions and operator contact approvals. Keep ground truth, stored paths, depth and measured comparison data separate.
- [ ] Investigate the disputed camera repeat and clock stability before interpreting new recognition results. Predefine first-attempt versus repeat scoring and how to handle uncertain labels.

## D · Close the evidence gap after any attempt

- [ ] Preserve one complete private folder per attempt, including aborted starts. Retain logs, exact build and configuration, command and state traces, synchronized evidence, intervention times and final condition.
- [ ] Distinguish planned, attempted, operator-reported, measured, aborted and unknown outcomes. Identify the reviewer and unresolved questions. Record what changed and what would invalidate the review.
- [ ] Publish a sanitized summary with units, frame conventions, denominators, exclusions and uncertainty. Keep private photographs, identifiers, network details, calibration, credentials and raw traces with the lab.
