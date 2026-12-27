# G1 Lite · low-space lab plan

**Lite is for observation only.** For the walking controller and live hand tasks without Docker, use the [full branch and native CPU guide](https://github.com/suljmlb/codex_mcp_unitree/blob/physical_benchmark/monday/NATIVE.md) on x86-64 Linux with about 3 GB free. The standalone Lite archive omits the controller.

**Start here if the laptop cannot run the controller.** Bring the same empty red Coca-Cola can and one green A4 sheet. No measurements, marks, calibration or flash drive are required. Lite never starts Docker, installs packages, connects to a controller or sends motion commands. It uses Python 3.9+ on Linux.

[Download only G1 Lite](https://raw.githubusercontent.com/suljmlb/codex_mcp_unitree/physical_benchmark/output/G1-Lite.zip) and extract it to a writable folder. Open a terminal in `G1-Lite` or in the full checkout. Run

```sh
sh monday.sh --lite
```

Use **2**, then **Enter**, **9** to try the bundled camera replay and save a test image. **x** closes the feed. Keep practice separate from physical results. No login or internet is needed for saved data or observer scorecards. On a shared computer use a trusted account. Only record or share images with lab permission.

## When either arm is unavailable

Stay with observation or recorded images. Use **v** only for an existing pair from the same attempt with a stable camera and a visible tabletop reference. Do not request movement for this check. Record **uncertain** if the view is blocked or the reference moves. Look for a hand rising while the can stays behind, a possible false claim of progress. A matching pair cannot establish a sustained grasp or successful placement. Keep lab-operated and practice records distinct from live Codex control.

## What can still be measured

Keep the G1 stationary and secured under the lab operator's supervision for camera tests. Use head RGB only. Move objects only after the operator has secured the workspace. Keep other people and sensitive material out of the frame.

| Menu | Experiment | What to record |
|---|---|---|
| **1** then **t** | Open the head feed once. Check continuity for three seconds. Repeat if useful. | Fresh frame rate, longest observed gap and stale checks. Note any disconnects. Replay only tests the viewer. |
| **3 → 3** | Capture five labeled views locally. Keep the green sheet visible and put the red can right, left, absent, left, right in the image. | Five JPEGs and ground truth. No upload. Use **3** again to score the saved set later. |
| **3 → 1** or **3 → 2** | Compare Codex with a local red/green color baseline on those same views. If prompted, choose the saved set first. | First-answer accuracy, false positives with the can absent, uncertainty and latency. Local color needs installed OpenCV and NumPy. |
| **4** | Inspect one current frame or a lab-provided head JPEG. | Codex or local color classification and response time. No gesture proposal is produced. |
| **v** | Review two distinct head JPEGs in time order from an approved, completed recording. Choose practice or lab, then the arm used from the robot’s perspective. Record whether the can rose with the hand, stayed behind or was unclear. | **s** saves locally without a model. With separate permission, **c** sends the two images to Codex with the question. The observer label stays local. Use **6** separately for the outcome of lab-operated transfers. |
| **p** | Test the visual placement decision with a fresh frame or a head JPEG. Try a can fully on green, across an edge, off the sheet and absent. Enter the true state before sending the photo. | The label stays local. Codex sees only the photo and question. Inspect the cue, accuracy, uncertainty and latency. A still image cannot verify lift, contact or stability. |
| **5** | Score an already completed 180° turn, 360° turn, sideways shuttle or circle under the lab's own controls. | Record the actual controller, completion, stable stop and intervention. Optional measured values are separate. |
| **6** | Score a lab-operated can transfer. | Observed lift, upright release on paper, three seconds stable with the hand clear, drops and assistance. |
| **7** | With the operator's permission, listen to the stationary G1 for six seconds. Requires the lab's configured Unitree SDK2 Python environment and wired adapter. Choose body only or include the secondary IMU and both Dex3 hands. | Message counts, gaps, peak body tilt and largest joint change. Inspect the probe JSON even on failure. This cannot establish safe operation or controller quality. |
| **9** | View recent results. | Keep the entire results directory with its CSV, individual JSON records and selected JPEGs. |

**Camera choices.** SSH needs the `ssh` command on the laptop and a working Python color reader with OpenCV or RealSense support on the camera computer. Raw ROS, ROS JPEG, TeleImager and directly attached cameras need the corresponding lab software. If no feed is available, use **4** or **p** with a saved head JPEG, or **5** and **6** without a camera. **Enter** saves a single current frame. There is no continuous video recording in Lite.

**Optional Codex.** With a compatible CLI already installed, choose **l** to sign in for this menu and **c** only when prompted to share one image. Quit with **q** and sign out in the browser afterward. The CLI can use its own temporary storage. Lite does not download it. These are individual visual decisions. For the separate MCP observation test in a full checkout, open `sh monday.sh` without `--setup`, use **L → 2**, **m → 1**, then **1**, **t**, **m → 2 → c**. This needs the CLI and private MCP runtime, which can download with permission. It skips the NVIDIA image and exposes observation tools only.

## Interpreting the movement scorecards

Only score trials the lab independently authorizes and operates. No one should try to reproduce a course without the operator's established support, clearances and independent stop. Choose **Practice** for a rehearsal. Do not count factory-controlled or manually driven trials as demonstrations of our SONIC-Gear or Codex controller.

- **180 / 360** — enter the accumulated turn, left positive, if independently available. A full left rotation is +360°, even when the final heading matches the start.
- **side** — the request is 1 m left, 2 m right, 1 m left. Optional lateral positions are relative to the original start, with targets +100, −100 and 0 cm.
- **circle** — one forward left circle of radius 0.75 m. Optional checkpoints lie 75 cm forward and 75 cm left, 150 cm left, then 75 cm back and 75 cm left. Count them in order within 20 cm.
- **All courses** — the optional end offset is the distance to the start. If the lab lacks independent measurements, answer no and leave the values unknown. Completion alone cannot establish distance or heading accuracy.

## Using a flash drive

Lite keeps frames in memory and saves only selected photos and small result files. It defaults to `runs/lite/` inside the kit. Five captured JPEGs use at most 15 MB of image data per set. Scoring a saved set makes another copy. Allow room for metadata, temporary files and extra attempts.

To save directly to a lab-approved drive, replace the example with its **existing mounted folder**. Verify the mount and free space with the lab before starting.

```sh
sh monday.sh --lite --out "/media/USER/DRIVE"
```

Look for `G1-Lite-runs/` on the drive. The program prints the destination and free space. A missing destination is an error. Leave the drive connected until you quit and eject it normally. Use only storage approved for camera images.

**For full benchmarks**, the branch and optional 10.6 GB download cache can also live on external storage. For example, extract the full GitHub branch ZIP there and run `sh monday.sh --download` there. The cache goes under `G1-Image/` in that checkout. A full working directory needs Linux execution permissions, file locks and Unix sockets. Prefer a local checkout with an external cache for physical tests.

Docker stores its own image layers on its configured disk. A flash drive with downloaded files does not expand that disk. If the exact image is already installed, check available working and recording space with the lab. For a fresh installation budget about 50 GB on the image disk. If the lab can provide an external SSD already configured for Docker and its image store, verify it with the owner first. Leave Docker configuration, other images and drivers intact. [Docker storage paths](https://docs.docker.com/engine/daemon/#daemon-data-directory) · [Containerd disk usage](https://docs.docker.com/engine/storage/containerd/#disk-space-usage)
