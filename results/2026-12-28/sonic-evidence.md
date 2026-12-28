# GEAR-SONIC v1.1 · Arm tracking and startup evidence

[Day summary](../../docs/g1-lab-day-2026-12-28.md) · [Other experiments](experiment-ledger.md) · [Controller review](controller-review.md)

**28 December 2026, UTC.** Three simulated arm trials completed from the
default stance. No physical playback of these arm clips was confirmed.
The lab operator later reported turning and walking on the G1. That
[separate physical session](../../docs/real_physical_test.md#2026-12-28--lab-operated-gear-sonic-on-the-physical-g1)
has no independently measured course score. The earlier notes about
no motor commands refer to the initial observation and offline work.

## 07:09 · Stationary tracking in MuJoCo

At revision `302d1c7`, the [CPU adapter](../../tracking_lab/sonic_sim.py)
ran the encoder and decoder with a floating 29-joint model. Each run
started at nominal joint angles, warmed up for two seconds and scored
16 seconds at 50 Hz. No intervention was recorded. The physical G1 had
two working arms and passive dummy hands. The simulation used proxy wrist
inertia and omitted the overhead rig and actual gloves.

| Requested shoulder change | Mean simulated change during hold | Arm RMSE | Whole-body RMSE |
| --- | ---: | ---: | ---: |
| Left roll +20° | +17.26° | 2.840° | 2.936° |
| Right roll −20° | −18.10° | 2.902° | 3.164° |
| Both pitches −20° | Left −19.55°, right −18.78° | 1.701° | 2.990° |

An independent calculation from the 800 rows per run reproduced the
root mean square errors against the reference across seven or fourteen
arm joints and the whole body. Hold averages use 7–9 seconds relative to
the first measured angle. The three traces showed both feet in contact at
every sample. The 500 Hz simulation counters also reported no missed foot
contact or unexpected contact over 8,000 scored steps per run. Arm speed
peaked at 30.58°/s during scoring despite a 7.5°/s reference peak.
See [run IDs and other metrics](../../docs/real_physical_test.md#2026-12-28--gear-sonic-v11-in-mujoco).
The earlier [eight-second Decoupled WBC tests](README.md#stationary-simulation-reference)
used different motions and scoring.

### Reading the [three scored runs](sonic-stationary.csv)

The CSV contains one row per completed simulation. The [scorer](../../tracking_lab/tracking.py)
reproduced each saved score from its 800-row trace. There are 267 display
frames per run. The physics counters cover the scored interval at 500 Hz.
The angular errors cover every scored sample. `arm` groups the requested
side or sides, `body` all 29 joints and `lower` legs plus waist. Opposite
peak is the greatest absolute change from the first sample on the other
arm, blank for the two-arm case. Return error is the largest final change
from the first sample on any requested arm joint. Wrist displacement uses
the vertical axis for the one-arm raises and the mean forward displacement
of both wrists for the reach. Drift uses the larger horizontal ankle shift.
Warm-up speed covers the preceding two seconds. The other peak speed and
joint name come from the physics steps in the scored interval.

## 07:16–07:29 · Physical readings and offline startup checks

At 07:16, the observer collected 800 distinct joint samples over 16.108 s.
The longest gap was 20.49 ms. The offline encoder used angles resampled
at 50 Hz, estimated velocities and a fixed upright reference. Its ten
poses spanned 45 time steps, yielding 755 complete windows. The saved
array contained 755 finite 64-element tokens. This checked encoder input
compatibility only. No decoder output went to a motor.

Two later read-only captures gave different starting postures. Recomputing
the median of each joint reproduced all 29 differences from the first
simulated reference in each capture. The contact counts below come from
the rubber-hand model. The physical sensors recorded no clearance data.

| Capture | Absolute left shoulder yaw difference | Absolute left elbow difference | Recorded poses with modeled contact | Interpolated poses with modeled contact |
| --- | ---: | ---: | ---: | ---: |
| 07:19, 6.088 s | 75.27° | 53.99° | 0/303 | 251/401 |
| 07:24, 6.087 s | 12.86° | 40.60° | 303/303 | 35/401 |

The nominal pose was clear in the static model. A two-stage path from
the earlier pose cleared both geometric sweeps, yet produced wrist–hip
contact with gravity and virtual support. The later pose already showed
modeled contact before movement.

The saved dynamics results showed wrist–hip contact in **16 of 16 cases**
from measured postures. Each of two postures used torso and pelvis support,
four transitions and a two-second hold. The transitions included the
three-second startup approximation, an eight-second version, a smooth
fixed-start interpolation and a two-stage path. **Three of eight separate
nominal-start comparisons** also showed contact. Fixed-pelvis checks used
different wrist geometry and are excluded from both counts. These are
model sensitivity tests. They establish neither actual contact nor its
probability on the rig. See the [startup investigation](../../tracking_lab/LEFT_ARM.md).

### What changed when the pelvis was fixed

The separate fixed-pelvis comparison used hanging legs, proxy wrists, no
floor and no crane. It reported contact in all six measured-start cases
and two of three nominal-start cases. The [33-case table](sonic-startup.csv)
keeps those nine rows separate from the 24 spring-supported cases. Each
row represents an offline initialization approximation followed by two
seconds of hold, with no learned balance policy.

| Support model | From 07:19 pose | From 07:24 pose | From nominal |
| --- | ---: | ---: | ---: |
| Pelvis spring | 4/4 | 4/4 | 2/4 |
| Torso spring | 4/4 | 4/4 | 1/4 |
| Fixed pelvis | 3/3 | 3/3 | 2/3 |

The fractions count cases with modeled wrist–hip contact. The CSV uses
`stock` for a blend updated from the moving joint readings, `fixed_start`
for a smooth blend from the initial angles and `staged` for the two-part
path. Pair counts refer to distinct body pairs, including any contact at
time zero. Each side flag is 1 if its wrist and hip touched in the model.
Some cases also registered shoulder–torso contact. Peak speed is the largest
absolute speed of any of the 29 joints. Final deviation is the largest
absolute joint difference from nominal after the hold. The private source
files are `supported.json`, `staged.json` and `results.json` in the 07:27
study folder. These are comparisons of assumptions, with no calibrated
estimate of actual forces, speed or probability of collision.

## 07:35 · Scripted references

The local exporter `tracking_lab/sonic_clips.py` produced a 16-second
constant neutral clip and three separate 26-second arm clips. Each arm
clip requests 12 seconds at neutral, 5 seconds to reach, a 2-second hold,
5 seconds to return and 2 seconds to settle. The extra ten seconds extend
playback only. The installed controller's three-second initialization
targets all 29 joints before playback and policy activation.

The local reader enumerated the three arm folders in the order left out,
both forward, right out. The proposed trial order was left, right, then
both forward. Record the name and first pose instead of assuming a folder
index. At 07:35:41 a passive sample still differed from neutral by 40.60°
at the left elbow, 36.56° at the right elbow and 24.12° at the left knee.
The dashboard was idle and the head camera was offline at that check.

The standalone NVIDIA reader check covered 4,700 frames. A second review
verified all 28 exported file hashes and matched the four model and
configuration inputs against the [local checksums](gear-sonic.sha256).
After correcting for joint order, units and the ten-second prefix, all
69,513 overlapping reference angles agreed to five decimal places in
degrees. There are 799 shared rows per arm clip because the simulation
trace spans 0.02–16.00 s and the original portion of playback spans
0.00–15.98 s. This comparison verifies reference data only.

## 08:45 · Passive identification review

The lab summary reports 243 distinct ticks in five seconds and 146 in
three seconds, one source per window, zero invalid checksums and 29
reporting motors. Both version words were zero, leaving firmware unknown.
The photographs showed overhead support and feet at floor level. Foot
loading, harness tension and wrist clearance during motion remained unknown.

The private records under `monday/runs/` include `tracking-lab/` traces,
`sonic-sensor/` summaries and startup studies, and the `sonic-clips/`
manifest and reader check. The encoder and export records cite `66b9861`
and the identity review cites `bf85e23`, with local changes. The NVIDIA
source revision was `b4cf7563`. This review reused saved evidence without
rerunning physics or connecting to the robot.
