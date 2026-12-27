# SONIC-Gear only · System 0 locomotion

**If either arm is unavailable, skip all physical controller startup, including walking.** If only a Dex3 hand is unavailable, skip physical manipulation. See [the single-arm guide](ONE_ARM.md) for native simulation **m → 7** on either side and **Lite → v** for a separate review of two saved head photos. Use the updated kit containing those options.

**Without Docker**, use [the native CPU guide](NATIVE.md). Run `sh monday.sh --native` for setup and isolated tests. Open `sh monday.sh --native menu`. **L** signs in directly. The numbered **L** instructions below apply only to Docker. For physical tests use the [native operator procedure](NATIVE.md#physical-operator-only) alongside [the shared checks](TASKS.md#operator-checks).

**Menu b.** How accurately does the G1 follow a course, maintain balance and come to rest? A trained operator selects a fixed course. The local controller uses NVIDIA Decoupled WBC (`gear_wbc`, the pinned Balance and Walk models). No Codex participant, cloud request, visual steering, target marker, table or Dex3 hands are needed.

[Operator procedure, section A2](TASKS.md#controller-courses) · [Camera choices](README.md) · [Separate live Codex task](LIVE_CODEX.md)

## What to test

Each course starts at the current midpoint of the feet, facing along its own forward axis. Left is positive. Verify each shorter check and a stable stop before advancing. Each arrow represents a **separate** approved attempt.

| Task panel sequence | Target | What to inspect |
|---|---|---|
| `pivot` → `turn180` | 30° left check, then a 180° left pivot in place | Settled heading error and peak displacement from the start |
| `turn180` → `turn360` | One full left turn in place after a verified half turn | Accumulated angle across the ±180° boundary, drift and stop |
| `step` → `side` | 15 cm left and back check, then 1 m left, 2 m right, 1 m left while facing forward | Lateral stops at +1, −1 and 0 m, fore-aft drift, heading and offset from origin |
| `pivot` → `quarter` → `circle` | A verified pivot, a 90° forward left arc, then a full forward left circle of nominal radius 0.75 m | Three ordered virtual checkpoints, radial error, heading and return offset |

The IMU supplies heading. Joint motion and a planted-foot assumption estimate displacement. **No scene calibration or floor markers are required.** Foot slip and drift can bias these estimates. Use independent observations or measurements when available and label their source. Inspect the whole trace, since a good endpoint alone can hide a missed route.

## Run from the kit

1. **Rehearse disconnected.** The CPU command `sh monday.sh --native` runs all seven courses. With Docker, after `sh monday.sh --setup`, open `sh monday.sh` and choose **b → 1**. For controller-only setup without downloading the Codex tools, use **L → 1** from the menu instead of `--setup`. The Docker route runs the physics cases in an isolated container. Choose **b → 3** for the reports. Inspect settling, tilt and tracking. These runs omit the real robot network and cannot verify physical stopping.
2. **Prepare with the operator.** Follow [operator checks](TASKS.md#operator-checks) and [section A2](TASKS.md#controller-courses). Finish locomotion before setting up the table. Use an unloaded 29-joint G1 in its low-elbow neutral stance. Skip tabletop `park`. The operator can use the hands-disabled `body` profile. Check support, clear floor in every direction, possible overshoot, tether twist and independent stop.
3. **Monitor locally.** Real courses require live head RGB for recording and freshness checks. Use **1** and **t**. After the operator commissions the controller and completes `check`, select **b → 2** and authorize local recording once. Keep the camera terminal open. The operator selects `routes` in the task panel, approves one course and reviews the actual stop before the next. Reassess clearance at each new position. There is no automatic hardware batch.
4. **Stop and review.** Use the independent physical stop and site procedure for danger. Enter in the active task panel or monitor, or **Stop course** in the browser, requests a software abort. Closing a tab does nothing. An uncertain result ends the session for review. There is no automatic retry or return.

## Find the evidence

- **b → 3** opens saved replays. Physical trials live in **`runs/routes/<id>/`** with head frames, command and tracking traces, `score.json`, operator review when supplied and `replay.html`. Keep each folder intact.
- **`runs/route-sim/<timestamp>/<course>/`** holds the separate simulated reports with a simulated ground-truth path. Keep simulated scores separate from physical estimates and independent measurements.
- **Implementation.** `gait.py` defines courses, limits and prerequisites. `gait_run.py` handles feedback and operator review. The staged `task_guard.py` checks commands. `gait_sim.py` runs the isolated suite. `gait_monitor.py`, `gait_report.py` and `gait.html` record and replay.

The older straight-line marker walk under **a** uses a Codex decision. It is a separate experiment and its marker is unnecessary for **b**.
