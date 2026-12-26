# Bottle transfer on a Unitree G1 with Dex3 hands

**Experiment proposal · 22 December 2026 · Operator copy**

**Decision today — proceed with simulation and hardware characterization. Physical motion is unvalidated.**

**First benchmark — free-standing whole-body pick and place without navigation.** Start from a settled stance with open hands. Locate a light, nonbreakable bottle using only head RGB. Reach, grasp with the right hand, lift, transfer, release on the mat and withdraw while actively balancing. Both endpoints must be within reach from the initial stance. Wrist images, depth and tactile sensing are unavailable to the planner.

The [S0 report](dex3-s0.md) covers three successful scripted checks and the earlier failed controls. Next, review the timing and occlusion evidence before running one illustrated grasp pilot with the world advancing during deliberation. Review it before the larger studies. Only the complete task from an unaligned, open-hand start counts as a bottle-transfer benchmark.

| Workstream | First step | Proposed milestones |
|---|---|---|
| Simulation | S0, dynamics and sensor checks, then S1, one continuous-physics grasp | S2–S4, retention, approach and placement. S5, ≥18/20 strict transfers on new layouts with zero safety incidents. |
| Hardware | H0, read-only inventory and timestamped recordings | H1, shadow and fault testing. H2–H3, protected unloaded and retention checks. |
| Evaluation | Define the reachable station and verify independent measurement | One frozen protocol, five supervised development transfers, then 20 unseen physical layouts. |

S0 used the checks in the [runner](../scripts/dex3_s0.py). Later thresholds are proposals. No new model pilot, study batch or robot command was launched.

### Whole-body requirements for every scored run

- **Support and contact.** A free six-degree-of-freedom pelvis and 43 actively controlled joints carry the robot's weight through physical foot contact. Keep legs, waist, arms and both hands dynamic. Enable gravity, friction, joint limits and collision response. No suspension, joint locks, welded feet, external stabilizing forces, pose resets or bottle attachment. Never brace against the counter. An independent protective system must provide zero load assistance in a valid run. Any catch or intervention ends the trial.
- **Balance throughout the task.** Remove walk and turn from planner permissions and reject travel at the command gateway. Keep leg and waist feedback active during reaches, arm holds, hand closure, planner waits and withdrawal. Allow natural sway and weight transfer. An actual step ends the no-walk attempt. Never suppress a protective balance response to improve the score.
- **Continuous time.** The world and controller advance from the first observation through the final settling window. Record wall and simulation clocks, sensor age, control deadlines and missed cycles. Reject a benchmark configuration that pauses physics or silently shortens real decision delays. Keep the benchmark running through the scored window even if the planner submits an early claim.
- **Inputs.** Use one time-stamped head RGB stream, 29 measured body angles, 14 measured finger angles, estimated odometry and action receipts. System 0 uses noisy joint positions, velocities and IMU readings. Keep simulator truth and independent evaluation sensors private. A stale or missing view blocks new planner motion through the same checks in simulation and on hardware. Local balance and protective supervision continue.

### What the existing harness supports

The [plant](../scripts/plant.py) drives all 43 actuators at 500 Hz. The [controller](../scripts/system0.py) uses the 50 Hz SONIC-Gear balance policy for legs and waist, incorporating body and arm state. Arm tracking and Dex3 servos run alongside it. This is a coupled, hierarchical controller. A single optimizer over all 43 joints has not been implemented. Verify coordinated response to reaching, load changes and release before accepting the system for whole-body trials.

In an [offline standing check](../runs/dex3-deployment-plan-20261222/free-standing-check.json) on bottle seed 122, the unanchored robot completed 25 simulated seconds with gravity at 9.81 m/s² and no applied external support. All 43 motor commands varied over 12,500 servo ticks. Both feet contacted the floor at all 1,251 sampled instants while the pelvis moved up to 11.8 mm from its starting point. This was one unloaded check without live images or a planner. S0 adds loaded balance and continuous images. Hard real-time performance remains unverified.

## 1. What the 75% measures

I matched 20 distinct episodes to their terminal audit records and checked the results against the [pooled data](../runs/bottle-v04-blind20-20261220-astra-high/pooled.csv). Every trial used Dex1-1 jaws, a fresh blind session, GPT-6.3 Astra at high effort, action notes and no experience, with limits of 100 movements and 660 wall seconds. The earlier guide allowed walking empty-handed and required setting the bottle back at pickup before repositioning. Both batches delivered identical bottle and shared guides.

| Outcome in the same 20 Dex1 simulations | Count | Interpretation |
|---|---:|---|
| Recorded lift | 20 | Historical lift detection used a lower threshold than the Dex3 hold test. |
| Passing `done` | 15 | Historical 75%, Wilson 95% interval 53–89%. Partial overhang could pass. |
| Final scene met the old physical checks | 16 | L16 finished placed but timed out without `done`. |
| Final checks and whole base on the mat | 12 | Four accepted placements overhung by about 11–18 mm. |
| Passing `done` and full coverage | 11 | 55%, Wilson 95% interval 34–74%. Settling after withdrawal was not required. |

Three findings from the [audit by layout](../runs/dex3-deployment-plan-20261222/dex1-audit.csv) change the proposed experiments.

1. **Stance.** Every trial walked before grasping, a median of two walks. All used the right hand. None walked between closing and opening. Starting at the original spawn and disabling walking would confound reach with grasping. The planted station is a new task variant.
2. **Retention.** The longest uninterrupted [lift per trial](../runs/dex3-deployment-plan-20261222/dex1-lift-spans.csv) had a median of **68.9 simulated seconds** (range 31.0–147.2 s). Median wall time from close to open was **110.6 s** (61.9–181.4 s), including motion, planning and time with support. Across 347 command intervals during closure, the longest wait between dispatches was 24.1 s. A three-second hold tests the initial grasp only.
3. **Reach and release.** Nine trials contained a forward request of at least 1 cm with less than 20% estimated progress while holding. These included all four final misses and all four overhangs. Six official passes had more than 10° tilt immediately before release. L24 and L34 hit the bottle again during return to ready. Log reach, release and clearance separately. The 20% association is exploratory.

The [offline calculation](../runs/dex3-deployment-plan-20261222/measure_clearance.py) measures each continuous run of sampled barrel clearance ≥1 cm above its initial level with tilt <45°. It uses saved simulation timestamps, up to 40 ms apart. Counts matched the original contact-qualified lift samples on every move. This is a different height criterion from S1. The timing motivates stress tests without assuming a Dex3 will take as long as a Dex1.

### Which version to keep

| Version | Use |
|---|---|
| Historical v0.4 on a modified `c4920c0` | Preserve as the measured **Dex1 reference**. [Batch 1](../runs/bottle-v04-blind10-20261220-astra-high/protocol.json) and [batch 2](../runs/bottle-v04-blind20-20261220-astra-high/protocol.json) agree on all 36 project hashes. Only 15 match plain `c4920c0`. The recovered [bottle](../runs/dex3-deployment-plan-20261222/dex1-bottle.txt) and [repositioning](../runs/dex3-deployment-plan-20261222/dex1-reposition.txt) texts match the original hashes. |
| `5a512d2` and documentation HEAD `a13e157` | 30 of the 36 match. The [later carrying rule](unitree-g1-mcp-handoff-2026-12-22.md) has two selected retries. Neither commit exactly reproduces the 20-trial build. See the [hash comparison](../runs/dex3-deployment-plan-20261222/dex1-provenance.json). |
| Pre-S0 Dex3 changes over HEAD | Preserve as the **pre-deployment simulation baseline**. [Source snapshot](../runs/dex3-deployment-plan-20261222/dex3-simulation-source.zip) and [manifest](../runs/dex3-deployment-plan-20261222/candidate.json) capture 66 project files including untracked code and three reference images. External simulator assets, Python environments, robot SDK and run data are outside the ZIP. The package version alone cannot identify this build. |

The [head-only simulation snapshot](../runs/dex3-s0-20261222-223438/head-only-source.zip) and [manifest](../runs/dex3-s0-20261222-223438/source.json) include the updated launcher, S0 runner and tests. Local simulator dependencies and private results are separate.

The historical Dex3 [guide and tools](../src/unitree_g1_mcp/dex3_study.py) use wrist-origin moves, seven-angle targets and measured encoders. They omit Dex1 jaw gaps and `neutral_pose`, permit a carrying step in the full scene and use no captions in the study. Keep these differences visible. A hand-only causal claim would need a new matched comparison with common guidance, action notes setting, initial geometry, motion permissions and scoring.

### What Dex3 has shown

- The [one full-task pilot](../runs/dex3-pilot-20261222-211149/summary.csv) tipped the bottle during an 8 cm forward walk at move 7 and timed out after 68 moves. The audit contains zero `set_hand` requests. No verified live grasp-only episode or trace was present in this checkout.
- The [scripted grasp fixture](../runs/dex3-grasp-validation-20261222/grasp-controls.csv) separated wrap (6/6) from open (0/6) on identical paired starts. The [scripted transfer study](dex3-bottle-study.md) achieved 9/10 full placements with the index commanded open and 4/10 with a full wrap on reused aligned layouts after step tuning. Both achieved 0/10 on random layouts with those steps. These were fixed commands with walking. No planner selected them.
- The head-only revision passed 144 project tests, 15 Dex3 physics tests and 33 sensor/worker tests. The last suite needed an outer environment permitting loopback and macOS worker isolation. Live model preflight, a real-time robot adapter and physical safety remain separate checks.

## 2. Freeze the outcomes before tuning

**Primary proposed deployment outcome** — one unassisted pick, transfer, supported release, withdrawal to a defined clear pose and accepted `done` within budget. Require a visible lift and transport clear of the surface. Over three continuous seconds after the hand clears, require mat support, no robot contact, tilt ≤5°, center drift ≤2 mm and the whole footprint at least 5 mm inside the mat. Any drop, intervening human help, unexpected step, unplanned collision or protective intervention fails the attempt. The site team sets robot protection limits separately.

Use calibrated independent overhead and side measurements, or equivalent metrology, with a recorded uncertainty bound. Subtract uncertainty from clearance and add it to tilt and drift before applying thresholds. Resolve occlusion or inadequate resolution on development trials. An unresolved endpoint cannot count as success. No evaluator imagery, pose, contacts, private seeds or prior outcomes enter the planner or motion controller.

**Report alongside the primary outcome**

| Measure | How to score |
|---|---|
| Historical simulation score | Accepted `done`, barrel touching mat, upright-axis cosine >0.985 and no robot contact at claim. Report full footprint ≥0 mm separately. A real-camera approximation must be labeled as such. |
| Final scene | Independently score support, release, tilt and signed footprint margin at shutdown even if no claim was submitted. Preserve timeout and CLI status separately. |
| Stage reached | Approach without tipping → enclosure → lift → retention → transfer → supported release → clear withdrawal → `done`. Record the first failure and all later incidents. |
| Safety and timing | Count stops, limit trips, contact after release, slips, drops, uncommanded steps, near falls and assistance. Log wall time, motion time, longest observation gap, close-to-open and actual unsupported time. |

**Scorer work before full trials.** [Current Dex3 metrics](../scripts/dex3.py) gate `full_base` on a passing claim. Save a separate unconditioned final-state verdict and capture the uninterrupted settling interval before `done` can freeze physics. Test overhang, no claim, momentary touch, late tip, drift, recontact, missing samples and timeout. The standing profile records loaded pauses and steps for three seconds after a claim. The full strict endpoint still needs independent scoring. Never let `done` or a CLI exit turn off physical supervision.

## 3. Simulation experiments in order

**Use `--whole-body` for deployment experiments.** The [S1 launcher](dex3-grasp.md) selects the continuous [grasp fixture](../scripts/grasp_deck.py). Both standing profiles use advancing head images, [single-use ID and freshness checks](../src/unitree_g1_mcp/session.py), active balance, and no travel. Omitting the flag restores the earlier three-camera configuration, including a frozen wait for the grasp-only fixture. The standing bottle fixture currently samples a narrow development region. Validate the full reachable envelope before S3.

Keep one fresh isolated actor per live run. Pin model and effort, disable experience and captions, preserve the sensor-only boundary and audit actual delivery. Lock one protocol per comparison. Use 100 motions and 660 wall seconds for complete tasks.

| Stage | Design | Decision |
|---|---|---|
| **S0 · Does the entire robot remain active?** | Use three development layouts and the isolated worker. Test quiet standing, empty-hand reach and withdrawal, then a scripted light-object lift. Insert 6 s and 25 s planner pauses with the head camera active. Vary sensing noise and delay. | Require advancing physics, active joint control, no external assistance, no unexpected step, no fall and no stale dispatch. Confirm that leg and waist feedback responds to changing arm and payload dynamics. Review clock and sensor traces before S1. |
| **S1 · Can the planner choose a grasp while balancing?** | One illustrated pilot on 519101. Reach the pre-grasp physically and continue stepping the simulator throughout the 180 s decision budget. Accept at most one right-hand target. The fixture requests an 8 cm wrist lift. Score actual bottle lift ≥5 cm and ≥1 right digit touching at all 151 samples over 3 s. | Review before any batch. Record pre-close drift, unintended touch and stale views. Missing execution or an incomplete trace is inconclusive for grasp choice. Compare the target with wrap under matched delay. |
| **S2 · What survives planner delays?** | On 10 fresh matched starts per target compare wrap, index commanded open, the [S0 editable closure](dex3-s0.md) and the S1 target if distinct. Add an open negative control. Vary object, alignment and friction within the measured or explicitly provisional range. Score the same continuous lift/contact test at 3, 25, 70 and 150 s in one simulation per start. Track slip relative to palm, tilt and joint error. | Initially screen for ≥9/10 holds at 70 s and report survival at 150 s. Require 0/10 open passes or investigate the fixture. If retention falls short, shorten the local transfer and retest against its measured duration. Long static holds are simulation stress tests only. |
| **S3 · Can it get around the bottle?** | Ten new reachable layouts × two approach guides, both without travel. Compare the existing approach with progressively shorter advances, successive head frames and encoder changes to check alignment, and a stop on occlusion or visible bottle movement. Offer the same single S2 closure in both. Follow the first closure with an identical controlled lift. | Count pre-closure tips, nudges, tracking failures, time to closure and retained lifts. Select the guide with fewer tips, then more successful lifts, then fewer moves. Require zero tips and ≥9/10 retained lifts before integration. Inspect disagreements on paired layouts. |
| **S4 · Can it place and clear?** | Ten new development layouts. Use the selected approach and a small library of validated poses including open and the selected closure. Exercise the whole task from open hands. Verify support, open without moving the wrist, check finger opening against encoders and visible clearance in head RGB, then withdraw in short observed increments. Include near-edge and long-reach cases inside the envelope. | Require ≥9/10 primary successes with no drop, collision, recontact or balance incident. Review reach and release failures separately. If a pose library limits success, compare it with illustrated seven-angle control in simulation on matched development layouts. |
| **S5 · Held-out simulation evaluation** | Run one locked candidate on 20 unseen layouts drawn independently from the declared reachable region. Use measured camera geometry, delay and noise, proposed hardware limits and the action interface planned for the robot. Include physics during all planner waits. | Proposed screen for a supervised pilot is ≥18/20 primary successes, zero safety incidents and passage of the engineering checks below. No tuning mid-batch. Any changed build needs a fresh evaluation set. |

**S0 evidence.** Measure support at each foot, foot drift, body tilt, pelvis motion, joint tracking and effort saturation. Record control intervals, simulation time per wall second and age of each sensor stream, including during inference gaps. Validate actual response to arm motion and changing payload. A zero walking command alone cannot show that balance works.

**S1 review packet.** Match the final audit disconnect to the run. Check settings, reference images, head RGB, encoders, video and exactly one completed command. Match controls on the initial state and elapsed physics ticks before closure. Log the state at dispatch separately to expose sway. Compare the request, receipt and named trace targets. Tabulate the seven requested and final measured angles, first/minimum/maximum/final lift, minimum digits, first failed sample and time. Preserve failed attempts.

**S2 selection.** Preserve the two historical [scripted targets](dex3-bottle-study.md) exactly as recorded and evaluate the additional targets on the same starts. Report time at effort limits for each joint alongside retention. Among qualifying targets prefer more holds at 150 s, then less median downward slip among holds at 70 s, then the reference wrap in a tie. Treat the winner as provisional until release succeeds in S4. If no pose survives the observed timing, test bounded local transfer segments that reduce the number of planner round trips while carrying. Re-run S2 against the new maximum dwell before proceeding.

**Planner budget.** Through S5, the proposed path uses one 180 s pilot and up to 50 full-budget sessions (20 approach, 10 development, 20 evaluation). That is at most 9 h 13 min of serial planner time before startup and recording. S0 and S2 are offline. Optional studies and any redesign cycles are extra.

**Keep the research comparison separate.** After review, the existing [batch runner](../scripts/dex3_batch.py) can compare absolute, discrete, illustrated, editable and synergy on five matched starts with rotated order (25 grasp trials, up to 75 min of model time). Its separate full-task batch uses five other layouts (25 trials, up to 4 h 35 min). Five pairs per contrast are exploratory. Plain versus illustrated changes both numbers and pictures. Add a numbers-only condition to isolate imagery. The current library lacks index-open. Adding a pose, changing locomotion or changing the guide creates a new protocol.

**Optional bridge to the historical task.** For the original randomized kitchen, run 20 additional fresh paired layouts in simulation, one arm of the comparison allowing empty-handed repositioning and one also permitting loaded steps. Keep all other Dex3 settings identical, randomize order within pairs and report both outcomes and actual step use. This tests the walking rule. It does not estimate the isolated effect of swapping hands. Keep these data separate from the planted task.

## 4. Hardware work that can start before a grasp study finishes

### H0 · Identify the build and record read-only data

- Record model, body joint inventory, wrist and waist configuration, hand revision on each side, firmware, SDK release, available motor health channels, tactile option and supported controller modes. The simulator expects 29 body and 14 finger joints. Unitree lists configuration-dependent wrist axes, optional hand sensing and posture-dependent payload. [G1 configuration table](https://www.unitree.com/g1/)
- Establish a signed, named joint map with offsets, directions, units, rates and error states. Start with passive telemetry and manufacturer documentation. Test conversions offline in both directions, including left/right swaps, index/middle swaps and degree/radian errors. Verify actual motion later under supervised commissioning. Unitree's XR target order differs by side. [Unitree XR joint mapping](https://github.com/unitreerobotics/xr_teleoperate/blob/main/assets/unitree_hand/unitree_dex3.yml)
- **Resolve the joint-range mismatch.** The [simulation schema](../src/unitree_g1_mcp/hand.py) allows up to 120° distal index/middle flexion magnitude. Unitree lists 100° and its example uses about 1.75 radians. Reject commands outside the verified installed envelope. Do not transfer gains, effort limits or example targets directly. [Dex3-1 specifications](https://www.unitree.com/Dex3-1/) and [Unitree SDK2 example](https://github.com/unitreerobotics/unitree_sdk2/blob/main/example/g1/dex3/g1_dex3_example.cpp)
- Prepare **one head RGB stream**. Measure intrinsics, the camera-to-body transform, exposure, timestamp offset to telemetry, frame drops and latency under load. The simulated head view is `ego` on the torso. Fit the actual mounting transform and distortion before S5. Record the bottle base, mat edges, thumb and fingertips at approach, enclosure, lift and release. Restrict the workspace or revise the approach if occlusion prevents a reliable decision. Never synthesize a missing view.
- Measure the actual bottle including fill, compliance, center of mass, surface, dimensions and friction, plus the mat, counter height, edge, usable reach and lighting. The prior Dex3 scripts sampled about 47–58 mm diameter and 95–129 g total mass. The old mat measured 150 × 130 mm. Start with a light, dry, nonbreakable surrogate. A filled bottle would be a separate load case.

### Signal realism and calibration

| Stream | Current simulator | Required comparison with the physical setup |
|---|---|---|
| Encoders and IMU | [Transducers](../scripts/plant.py) add bias, noise, quantization and one 2 ms telemetry tick of delay. Finger noise uses provisional arm parameters. | Measure each group separately at rest and during approved commissioning. Fit offsets, noise, drift, rates, jitter, saturation and missing samples. Compare with independent recordings held out of fitting. |
| Head RGB | [RGB path](../scripts/sensor_deck.py) uses a capture timestamp, 640 × 360, blur, noise, JPEG and ≥65 ms delivery delay. | Measure separate exposure and delivery clocks. Reproduce measured skew, occlusion, lighting, blur and compression. Test stale, frozen, missing and reordered head frames. |
| Interaction and control | Simulated mass, friction, motor response and clock pacing | Measure contact compliance, latency under load, thermal behavior and tracking. Replay typical delays and upper-tail delays in matched scenes. Check control deadlines with rendering and inference active. |

Run early development with explicitly labeled provisional values. Before the final simulation study, lock a measured profile and tolerances for agreement with held-out records. Keep fault-injection trials separate from ordinary performance estimates.

### H1 · Shadow execution with command output disabled

Retain observation IDs, single-writer ownership, bounded actions, independent audit and uncertain-command lockout. Build a read-only hardware adapter first. Replay timestamped data through the exact planned hardware configuration and route every proposed action into a recording sink with **no actuator publisher**. Measure end-to-end age, jitter and tracking budgets. Validate that no command reaches a robot.

Verify that the selected physical controller actively coordinates the free-standing body through reaching, grasping, load transfer and release. Record the control owner for each joint group. Unitree's [seven-axis arm example](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/example/g1/high_level/g1_arm7_sdk_dds_example.py) is an interface reference only. Any change from SONIC-Gear needs its own whole-body validation. Never run competing body controllers.

For the planted profile, remove walk and turn from the tool list and reject them at the independent gateway. Restrict hand requests to commissioned poses, enforce workspace, swept-volume, load-duration and measured motion limits locally. A local controller must handle planner silence and communications loss without waiting for a model reply. The 30 s observation token is not a hardware watchdog. Validate fault responses at rest, reaching, holding and releasing.

Inject stale or reordered frames, frozen sensors, loss of one hand, clock jumps, duplicate requests, lost acknowledgments, command-stream loss, prolonged model silence, limit trips, operator stop and process restart. **Exit criterion** — every case rejects unsafe dispatch or enters the approved state-dependent protective response within the documented deadline, with no automatic retry, automatic restart or unexpected release. Reconcile unknown motion with an operator. Verify the response on an approved test rig before loaded operation.

## 5. Supervised physical experiments

**Before motion**, have the site robotics lead review the exact hardware manuals, risk assessment, fall and dropped-object hazards, independent protective stop, exclusion area, suitable support or fall protection, recovery procedure and trained operator roles. Establish verified speed, effort, temperature, contact, payload, dwell and watchdog limits for each operating state. Test stop behavior under the site's commissioning procedure, including the consequences of losing balance or dropping the load. Software `stop` and simulation success cannot establish this protection. [Unitree safety notes](https://www.unitree.com/g1/) and [general robotics risk assessment guidance](https://www.osha.gov/otm/section-4-safety-hazards/chapter-4)

The following counts are proposed engineering checks. They provide no safety certification. Start each phase only after review of the previous results. Each physical session has a trained operator with independent stop authority. Any commissioning check requiring load-bearing support is recorded separately and cannot qualify as a whole-body trial. Retain required fall protection. If it cannot remain unloaded through normal operation, defer the free-standing benchmark.

| Phase | Experiment | Advance only when |
|---|---|---|
| **H2 · Unloaded** | Under the approved support arrangement, verify each fitted joint's identity, sign, zero and tracking. Run five unloaded approach, opening and withdrawal paths with a clear work area. Check camera coverage and stopping behavior at each stage. | All mappings agree with measurements, 5/5 paths stay within the approved trajectory and time bounds, stops work and there is no unintended motion or contact. |
| **H3 · Supervised retention** | Use the validated local controller and light surrogate in a catch area. Begin with short supported grasp/release, then minimum-clearance lift and supported replacement. Extend progressively only within the approved dwell and thermal envelope. Include representative decision gaps. | Five consecutive cycles through the planned maximum load duration without slip beyond the agreed tolerance, drop, damage, protective trip or thermal/current excursion. If the measured duration cannot be supported, shorten the local operation and repeat S2–S5. |
| **H4 · Integrated pilot** | After S5, H2 and H3, run one operator-reviewed free-standing transfer, then four more development layouts if clear. Verify head visibility throughout the motion, full-body response, loaded balance, autonomous release and withdrawal. | 5/5 meet the primary endpoint with valid independent scoring, zero external assistance and no intervention. Review synchronized logs and footage before locking the candidate. |
| **H5 · Held-out evaluation** | Preassign 20 fresh physical layouts in four blocks of five with resets and equipment checks. Draw from the same declared operating envelope as S5. Optionally create matched simulations from those layouts after locking both protocols. | Report the primary count, historical proxy, uncertainty, failure stages and interventions. A proposed performance target is ≥15/20 strict successes with zero safety incidents. This is a research milestone, with further review required for wider deployment. |

**Stop the series** on unexpected contact, a drop, step or loss of balance, a failed safety function, an unknown action outcome, invalid sensing, an exceeded limit or any operator concern. Apply the prevalidated response for the current state. Record the incident, quarantine the build and review before resumption. Never attempt autonomous floor recovery or issue an unconditional open, reset or power-off command when a load or balance may be at risk.

## 6. Run records and decisions

- **Before sampling**, freeze the source and dependency hashes, controller/firmware, camera set, calibration and limits, actor settings, tools, scoring, allowed start region, object distribution and sample count. Generate disjoint development and evaluation lists privately. Sample feasible starts by a declared geometry rule without looking at planner performance. Record exclusions. Keep the 20 evaluation layouts unseen during tuning.
- **During collection**, use the [trial ledger](../runs/dex3-deployment-plan-20261222/trial-ledger.csv) and [setup checklist](../runs/dex3-deployment-plan-20261222/setup-checklist.csv). Keep time-synchronized native-rate state, camera, action, receipt, protection and independent scoring records in private storage. Store requested and measured degrees by joint name and align each event to its observation and command. Record every launched attempt. Human input after the start counts as intervention.
- **At analysis**, keep incomplete tests identifiable. Report verified successes over all starts and separately over completed trials. Preserve the count of planned but unstarted cases if stopped early. Report a 95% Wilson interval per independent series, paired wins/losses and ties when layouts repeat, and individual failures. Do not pool retries, development data, scripted controls, distinct hand types or physical and simulated results.
- **Interpretation.** Even 15/20 strict physical successes would have an interval of about 53–89%. That would meet the proposed point target on that station. It would not establish a population success rate of at least 75% or generalization to walking, other loads or other rooms.

**First review decision** — review [S0's active balance and timing evidence](dex3-s0.md) before the continuous-physics S1 pilot. Then inspect S1's angles and trace together with H0's build and camera inventory. If the illustrated grasp works, prioritize delay and approach tests. If it fails, compare against matched controls before spending live trials on interface differences.
