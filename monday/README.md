# G1 on Monday, 28 December

**Open a terminal in the transfer folder beside START-HERE.txt. If you have only the small ZIP, extract it and use the G1-Monday folder. Run one command.**

```sh
sh monday.sh
```

Keep the drive connected for local setup. The USB shortcut creates a private working copy and prints its location. The command checks the unfamiliar Linux computer first. Use **L → 1** for controller setup, **L → 2** for Codex sign-in and **L → 3** for optional camera packages. In the extracted kit, `sh start.sh` opens the original camera menu alone.

For **Codex walking and left-hand pick-and-place**, read [the two-trial guide](TASKS.md) before the lab. Choose **a → 3** for a disconnected rehearsal and **a → 5** or **a → 6** for local scene checks. Physical trials require an operator and the reviewed controller that the launcher prepares. [Print the green A4 sheet](G1-Green-A4.pdf).

**Live Codex through MCP** is under **m**. Start with **m → 1** for a local server check. After **L → 1** try **L → 9** for offline physics. Sign in via **L → 2** and use **m → 4** for live Codex on a simulated head photo. After opening a camera, **m → 2 → c** sends one approved photo for observation only. Follow [the operator procedure](TASKS.md) for physical use. The primary route generates arm poses using head RGB and simulation. The operator selects `plan`, verifies `dry`, then selects `mcp`. Respond to each of the two invitations with **m → 3 → c** on the camera menu. Keep the trained operator in control of movement and release.

Choose the number that matches the lab. The menu stays open between tests. No package installation, network changes, image uploads, robot connections or movements happen just by opening it.

| What you have | What to choose |
|---|---|
| Nothing connected | **2** replays six simulated views of a red can and green paper. No hardware connection is used. |
| A login to the robot's camera computer | **1 → 1** for SSH. Use the lab's login and address. Press Enter for automatic camera selection. |
| An existing Unitree camera service | **1 → 2** for TeleImager. Enter the server address and head color port. Use the lab's matching client version. |
| A ROS 2 camera topic | **1 → 3** for raw color, **1 → 4** for a JPEG stream. |
| A camera connected to the Linux computer | **1 → 5** for USB. Confirm that the preview shows the robot's head view. |
| A JPEG file from any other camera setup | **4** accepts a saved JPEG up to 3 MB. No streaming connection needed. |
| A working camera and Codex | **3 → 1** runs five guided can trials. **4** checks a single image. Type **c** when prompted to send one photo. |
| No internet or no permission to upload | **3 → 2** runs a local color test with OpenCV. **3 → 3** saves the five labeled frames for later without OpenCV on the laptop when using SSH. If earlier sets exist, choose capture first. |
| The lab can already walk the robot | **5** scores an observed 50 cm walk from tape measurements. |
| The lab can already manipulate objects | **6** scores an observed pick and place. |
| Robot state access, even without hands | **7** reads state for six seconds. Choose body only or include both Dex3 hands and the second IMU. |
| Matching NVIDIA controller already running | **8** is for the lab operator. Choose passive standing, confirmed unloaded gestures or an isolated simulator. See [the controller checklist](CONTROLLER.md). |

**Main menu 5 and 6 only record results.** Select **6 → 5** to score an observed MCP placement and select the matching request ID. Keep trials under **a** separate from the live agent benchmark.

### Before leaving for the lab

Use a writable folder and Python 3.9 or newer. Choose **0** to check the laptop, **2** to rehearse and **q** to quit. The menu and recorded demo use standard Python. If you want the optional local color check or USB input and the laptop lacks OpenCV, run this once **while online** with Python's venv support available.

```sh
python3 prepare.py --vision
sh start.sh
```

This puts NumPy and headless OpenCV in a separate laptop environment under `.vision`. It leaves the robot untouched. If OpenCV and NumPy are already installed, skip installation. In a lab Python environment, `python3 g1.py` opens the menu using that exact interpreter. The optional install does not supply Codex, ROS 2, TeleImager, RealSense drivers, Unitree SDK2 or NVIDIA's controller.

For a Codex rehearsal, sign in to the Codex CLI, choose **2**, then **4**, use the current frame and choose Codex. Type **c** only when sharing the image is permitted. For a completely local rehearsal choose the color test instead. Only a single live Codex request from a supported source can create an expiring gesture suggestion. Five-photo tests, the local color check, saved pictures and replay never issue movement suggestions to the controller.

### During testing

* **Enter** saves a picture locally. **t** measures fresh frames and gaps over three seconds. **x** closes the camera. You can switch tests without reconnecting the camera. **q** goes back at a prompt or exits at the main menu. The separate controller has its own confirmation and interruption instructions.
* **3** guides the person moving the can through right, left, absent, left and right, viewed in the image. The expected answer stays local. A wrong answer, uncertainty or failed request counts as a miss. If you saved photos only, choose **3** later and select the saved set. Each new scoring pass keeps its own record. The offline test uses red and green color thresholds. Lighting and other colored objects can fool it.
* **5** reports distance from the goal and heading error. The suggested target is within 10 cm of the endpoint, within 10° of the starting heading and no assistance. **6** requires a lift, an upright release on the green paper, three seconds of stability with the hand clear, no drop and no assistance. These are suggested scoring rules, never safety thresholds.
* **9** shows recent scorecards and updates `runs/benchmarks/scores.csv`. Each attempt has a JSON record, including interrupted attempts. Selected pictures are saved locally. Robot data checks and controller logs live separately under `runs`.
* A missing package or failed connection returns you to the menu. A camera disconnect requires fixing the link. No automatic reconnect or movement retry occurs. Use `sh start.sh menu --terminal-only` if the computer has no browser. The browser is a local viewer only.

The first choice matches the setup you have on Monday. You can use all the menu options above without typing any of the camera commands below.

## Camera connection details

1. Ask the lab to keep the G1 stationary and tell you how they normally see its head camera. Get the camera computer address, login or existing image service and port. Confirm that sharing the selected view with Codex is allowed. Keep people and private material out of the picture.
2. Connect the laptop to the robot network. Keep internet access for Codex, for example over Wi-Fi. NVIDIA's example uses the laptop's wired adapter at `192.168.123.222/24`. Confirm a free address with the lab. No script changes your network settings. [NVIDIA setup](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md)
3. **Choose one camera command.** Unitree uses `unitree@192.168.123.164` as an example for the robot's development computer, called PC2. Replace it with the lab's actual address. [Unitree PC2 instructions](https://github.com/unitreerobotics/xr_teleoperate#51-image-service)

**If you can log in to PC2 and the camera is free**, use this.

```bash
python3 g1.py camera --ssh unitree@192.168.123.164 --codex
```

Verify the SSH host identity with the lab on first connection. The laptop sends a short camera reader over the same SSH connection. It runs in memory on PC2 and streams JPEGs back. It installs nothing and needs no motor permissions. PC2 needs Python 3, OpenCV and permission to read the camera. If automatic selection cannot identify one D435 color device, it tries the RealSense Python library. With a known Linux color device such as `/dev/video4`, append `--device 4` instead. Confirm that it really is the head view. [Unitree camera options](https://github.com/unitreerobotics/xr_teleoperate/blob/main/Device.md)

**If a camera service already owns the camera**, use its stream. Keep that service running. For Unitree TeleImager use the lab's matching Python client version and head color port. The port below is an example. This path supports observation only. [Unitree TeleImager](https://github.com/unitreerobotics/teleimager)

```bash
python3 g1.py camera --tele 192.168.123.164 --port 55555 --codex
```

For an existing ROS 2 raw RGB8 or BGR8 stream, use the actual head topic from the lab in a sourced ROS 2 environment with OpenCV and NumPy.

```bash
python3 g1.py camera --ros /realsense/color/image_raw --codex
```

If the camera plugs directly into the Linux computer running the kit, use `python3 g1.py camera --device auto --codex` with the same camera dependencies as PC2. Skip `--codex` on any path to keep all images local. The app never sends a continuous video to Codex.

## Optional direct terminal commands for the five trials

This section applies to the direct camera commands above with `--codex`. From the menu, choose **3** and follow the prompts instead.

Place a green A4 sheet and a red Coca-Cola can on a table where the head camera can see both. Keep the robot still and move the can yourself. Use the left and right sides of the **picture**. Wait for a clear view, then type the matching command in the camera terminal.

| Position | Type |
|---|---|
| Clearly right of the green paper | `c right` |
| Clearly left | `c left` |
| Can removed, sheet visible | `c absent` |
| Left again after moving the green paper | `c left` |
| Right again | `c right` |

Aim for five correct first answers, including no false detection on the empty table. Wrong answers, uncertainty and failed requests count against this score. The terminal prints the score and response time. For an unscored question, use **c**. Overlapping objects are deliberately ambiguous. This test measures recognition in the picture. It cannot establish distance, finger contact or grasp success.

Press **Enter** at any point to save locally. Only a **c** request sends one selected photo to the configured Codex service. Session files stay under `runs/photos`. The preview is view-only. If a request fails, the camera stays open. If the feed dies, the preview marks it unavailable. Fix the connection before starting a new session. Nothing retries a movement. A connected camera without internet can still collect the five pictures.

## For the lab operator

The [controller checklist](CONTROLLER.md) explains the optional read-only hardware check, controller download, simulator and guarded gesture tests. You can finish the camera test without doing any of these.

The offline suite ran on macOS with recorded images and simulated SSH, Codex, robot messages and controller feedback. The local preview used localhost. The tests did not exercise Linux, an actual Codex upload, live ROS 2 or a real G1. Run `python3 -m unittest -q` for the offline checks. Some tests may skip when camera and message libraries are missing.
