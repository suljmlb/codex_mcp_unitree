# G1 head-camera benchmark · 28 December 2026

[Full-day handoff](../../docs/g1-lab-day-2026-12-28.md) ·
[Experiment ledger and repeats](experiment-ledger.md) ·
[GEAR-SONIC results](sonic-evidence.md) ·
[Controller and SDK2 review](controller-review.md) ·
[Next physical session](../../docs/sonic-preflight-research.md)

The [three GEAR-SONIC arm simulations](sonic-stationary.csv) and
[33 startup comparisons](sonic-startup.csv) have separate result files.
The stationary reference below covers Decoupled WBC.

The operator completed **10 trials in 11 attempts** on a stationary Unitree G1.
The camera and passive telemetry came from the physical robot. The three arm
motions and seven walking courses ran in simulation. No motor commands were
sent for these camera trials.

**Separate physical session.** The operator later confirmed turning and
walking on the G1. The [physical setup and deployment record](../../docs/g1-physical-setup-2026-12-28.md)
explains what was observed and what remains unmeasured. The
[file checksums](gear-sonic.sha256) identify the local NVIDIA installation.

| Real head RGB task | OpenCV | Codex | What was measured |
| --- | ---: | ---: | --- |
| Can position, trials 1–5 | 3/5 | 5/5 | Left, right or absent in the image |
| Visible placement, trials 6–9 | — | 4/4 | Entire base inside, outside or absent |
| Read-only MCP, trial 10 | — | 1 audited observation | The participant recommended **HOLD** |

[All 11 attempts as CSV](camera_attempts.csv) · [Stationary simulation reference](stationary.json) · [Full lab record](../../docs/real_physical_test.md)

## Interpret the scores

Use the first attempt for each numbered trial. The operator chose a scene in
the dashboard and arranged the objects. The label is the requested scene,
without independent image annotation. Left and right use the camera view.
A can across an edge counts as OFF. An uncertain answer counts as a miss.
OpenCV returned UNCERTAIN on the first attempts at trials 2 and 3.

The operator repeated trial 2 after trial 9. The requested label was LEFT.
Codex returned RIGHT and OpenCV returned UNCERTAIN. Including that attempt
gives **5/6 for Codex and 3/6 for OpenCV** on position. The disagreement
alone cannot establish whether the scene matched the requested label.
Treat these as descriptive results from a small operator-selected set.

For trial 10 the audit verified exactly one `get_task` followed by one
`observe`, one head JPEG matching the saved frame, and motion unavailable
in both replies. Codex could not confidently verify a can to the left of
an empty sheet and recommended HOLD. The 33.04 s include the participant,
MCP and report processing. This is an integration result. No transfer,
contact or placement success was tested by that observation.

The CSV uses one-based trial and within-trial attempt numbers, in capture
order. `started_utc` is the dashboard attempt creation time, not the PC2
frame timestamp. `analysis_s` is elapsed wall duration in the analysis worker,
including CLI startup and network time, rounded to 0.01 s. `opencv_s` is the
separate local scoring time. Blank entries mean inapplicable. Frame SHA-256
digests link the rows to private JPEGs. Source photos, raw audit logs, camera
identifiers, secrets and dashboard URLs stay outside Git.

## Rebuild offline on Ubuntu

Use the branch at the commit containing this archive. On a new machine
allow about 3 GB on an executable local disk. The tested host was Ubuntu
22.04.5 x86-64 with a Ryzen 9 9950X and 30 GiB RAM. The renderer used EGL.
Run from the repository root as a normal user. Only the setup step needs
downloads, with site permission. Keep the setup receipt with the build.

```sh
git clone --single-branch --branch real_physical_test https://github.com/suljmlb/codex_mcp_unitree.git
cd codex_mcp_unitree
sh monday.sh --check
sh monday.sh --native
/usr/bin/python3 -B scripts/replay_g1_lab.py
```

The native setup downloads pinned dependencies, prepares the CPU build and
runs seven separate course checks. If already prepared, run only the last
command. Use `--only camera` or `--only arms` for a subset. The replay
requires no robot, ROS, SSH, account, private images or model service.
It generates a fresh directory under `monday/runs/reconstruction/` with
ten static synthetic JPEGs, three 400-sample joint CSVs and
`comparison.json`. It never submits a frame for inference. Use
[Motion Lab](../../tracking_lab/README.md) for interactive replays of saved
runs. New dashboard simulations use GEAR-SONIC. The script above retains
the original Decoupled WBC reference for this archive.

The tested build was `7200476ee6c3c580`. The replay checks the native
receipt and build against the archive. Keep the Python sources and
[dependency lock](../../monday/native-linux.json) together. The private
interpreter used Python 3.10.22, MuJoCo 3.3.1, ONNX Runtime 1.22.1, NumPy 2.2.5
and OpenCV 4.11.0. See [native setup](../../monday/NATIVE.md) for dependency
integrity checks, graphics support and controller limitations.

On this workstation the reconstruction reproduced all five synthetic
position labels (RIGHT, LEFT, ABSENT, LEFT, RIGHT) and all three stored
simulation comparisons with zero difference at report precision. The
synthetic frames have cleaner color separation than the physical inputs.
They test the pipeline and do not reproduce the measured 3/5 physical score.

## What the reconstruction models

| Component | Physical setup and implementation | Offline approximation |
| --- | --- | --- |
| Body | 29 body joints, both arms available, passive dummy hands fitted on both wrists. A six-second wired SDK2 subscriber check received 6,255 valid messages each on `rt/lowstate` and `rt/secondary_imu`. | The floating G1 omits Dex3 hands, finger actuators and matching sensors. Wrist inertia comes from the older 29-DOF XML. The dummy hands and crane are not explicitly modeled. |
| Camera | Reported D435i color stream on PC2. Direct wired SSH, V4L2 YUYV on `/dev/video4` for this visit. Unmirrored 640 × 480 JPEG, quality 88. Two checks measured 9.68–9.99 fps. | Static 640 × 480 head renders at JPEG quality 88. A settled neutral body pose is copied into each scene. No stream timing, lens distortion, blur, autoexposure or network jitter is modeled. |
| Objects | An empty red can and green A4 sheet on a table. No depth, wrist views, markers or measured coordinates were used for classification. | Simplified red cylinder with light bands, 66 mm diameter and 122 mm height. A4 is 210 × 297 mm with a green inset. Assumed 760 mm table height. |
| Camera geometry | Intrinsics, mounting angles, true table height, pose, illumination and object coordinates were not calibrated. | The kit's nominal torso-relative camera has a 42° vertical field of view and 0.8307767 rad pitch. The assumed sheet center is 470 mm forward in the virtual world. |

Edit [scene.json](scene.json) for offline sensitivity checks. Distances
are metres. X points forward, positive Y toward the robot's left and Z up.
The ten can locations are fixtures in trial order. A null entry removes
the can from view. Scene 10 is an illustrative inspection input. Its
layout cannot be inferred from the HOLD report. The repeat uses no separate
synthetic fixture. Keep this file, saved labels and prior outcomes out of
participant sessions. The randomized live manipulation simulator has a
different purpose and camera configuration.

## Implementation details

- **Acquisition.** [Camera session](../../camera_lab/camera.py) checks the
  direct wired route, SSH host key, device ownership and format. The operator
  approved temporarily pausing the crashing SONIC composed camera service.
  [Capture](../../monday/head_capture.py) requests a single buffered frame,
  timestamps a successful read and sends a length-prefixed JPEG at up to
  10 fps. The dashboard shares that one feed across pages. The lab's
  original camera service still needs its own crash investigation.
- **Clock.** The first nine trials used locally fresh selected images.
  PC2 was 124.384 s fast before trial 10. With site approval the viewer
  disconnected, PC2 received one time correction and the viewer reconnected.
  No ongoing sync was configured. [The existing guard](../../monday/station.py)
  requires a capture age greater than −0.1 s and less than 0.5 s and a
  local receipt age from 0 to under 0.5 s. Recheck this on future visits.
- **Color baseline.** Ubuntu Python 3.10.12, OpenCV 4.5.4 and NumPy 1.21.5.
  [Masks](../../monday/targets.py) use HSV red hue 0–8 or 171–179 with
  saturation ≥117 and value ≥70, and green hue 39–86 with saturation ≥84
  and value ≥54. Red uses a 5 × 5 closing kernel at this resolution.
  [Position scoring](../../monday/benchmarks.py) filters components under
  0.08% of the frame, requires a dominant green region of at least 0.3%,
  then compares all retained red bounding boxes with the sheet in X.
- **Participant.** Trial 1 was saved first and scored later. The dashboard
  then used one-click capture with the existing CLI login. Each participant
  ran as a separate ephemeral process with an isolated working directory,
  user config and memory disabled. Expected labels and baseline output stayed
  local. See the [position prompt and schema](../../monday/vision.py),
  [placement prompt](../../monday/lite.py), [MCP inspection prompt](../../monday/mcp_agent.py)
  and [one-use bridge](../../camera_lab/inspect_mcp.py). The CLI checked
  during setup was 0.150.1. The per-attempt backend model version was not
  recorded. The MCP runtime is pinned in [mcp-linux.json](../../monday/mcp-linux.json).
- **Provenance.** CSV revisions are the dashboard's reported Git HEAD.
  Trial 1 used `907da9f`. Later records report `bf880ff`. Trial 10 ran
  with local session-keyring changes subsequently committed in `7075bcc`.
  The camera UI and [server](../../camera_lab/server.py) retain every attempt.

## Stationary simulation reference

[Physics](../../tracking_lab/physics.py) uses a 2 ms step, ten steps per
50 Hz control tick and 160 settling ticks. The balance policy holds zero
navigation. The virtual arm references use quintic easing over 1 s neutral,
2 s reach, 2 s hold, 2 s return and 1 s settle. Each single arm rises
sideways to approximately shoulder height. Both arms move together for
the forward case. These are offline simulation inputs only.

[Scoring](../../tracking_lab/tracking.py) compares actual joint angles
with the interpolated controller targets. The arm root mean square error
covers seven active joints for each raise and fourteen for the forward case.
Body error includes all 29 joints. In [stationary.json](stationary.json),
`joints` specifies the array order, `active` is a zero-based chart index,
and angular quantities use degrees. Drift is peak horizontal ankle
displacement in mm, contact is the percent of sampled instants with both
feet touching, and gap is the largest intersample interval in ms.
Wrist displacement is vertical for a raise and the mean forward movement
of the two wrists for the forward case, in mm. The later passive recorder
does not observe controller targets. These simulations establish no
physical tracking accuracy or hardware readiness.

## Verify against retained evidence

On the original workstation, run
`/usr/bin/python3 -B scripts/archive_camera_lab.py`. It reads only local
files, verifies all JPEG hashes and dimensions, repeats OpenCV scoring,
checks the MCP receipt and recalculates the three simulation summaries from
their original CSV traces. It checks the archived series only. Later
experiments remain separate. The private evidence under `monday/runs/`
is required for this verification and is unnecessary for the offline
reconstruction.
