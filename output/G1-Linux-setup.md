# First G1 EDU visit | Linux setup

For an Ubuntu laptop and a stock Unitree G1 EDU with Dex3-1 hands. This guide assumes **nobody has run NVIDIA’s whole-body controller on this robot before**. Use a trained operator for power, physical support, mode selection and stopping. Keep the robot secured and the work area clear. [Unitree debugging guidance](https://support.unitree.com/home/en/G1_developer/debugging_specification) · [Remote control by version](https://support.unitree.com/home/en/G1_developer/remote_control)

**Monday goal** — Get a real head color picture, score five image requests and, if available, record six seconds of robot data. You can do all three with the factory controller in place. Leave menu option 8 closed. This kit includes motion-related code, so stay with the steps below.

| Where | What runs there |
|---|---|
| Laptop | Terminal menu, local preview, optional Codex command-line tool and optional Unitree SDK2 data reader |
| Robot’s control computer | Unitree software that already controls the body and publishes state. Leave it alone. |
| Robot’s development computer (PC2) | An existing head camera service, or the temporary Python reader started over SSH by the laptop |
| Laptop or dedicated GPU workstation, later | NVIDIA Decoupled WBC, which this project calls SONIC-Gear. Stage and simulate separately. |

## A. At home, laptop only

Use Ubuntu Desktop 22.04 on x86-64 as the reference for the full controller setup. For the camera menu, Python 3.9+ and the appropriate camera connection suffice. If you already have a different Linux version, try the menu before considering any OS changes. The package commands below assume Ubuntu. Type each block in a terminal. Stop on errors.

### 1. Unpack and check the kit

Save G1-First-Visit.zip in Downloads. If you already extracted it into your home directory, skip the unzip line. Use a fresh folder to avoid mixing versions.

```bash
sudo apt update
sudo apt install python3 python3-venv openssh-client unzip git
unzip -n "$HOME/Downloads/G1-First-Visit.zip" -d "$HOME"
cd "$HOME/G1-First-Visit"
python3 --version
sh start.sh
```

- **0** lists tools. Missing ROS 2, SDK2, OpenCV, Docker and NVIDIA tools are expected on a new laptop.
- **2** plays six simulated stills. Press **Enter** to save one. **q** exits. If a browser does not open, use the private local address printed by the kit.
- Optional local color detection or a directly plugged-in USB camera needs OpenCV. From this folder, run `python3 prepare.py --vision` and then `sh start.sh`. This creates a separate laptop environment called `.vision`. It cannot fix missing camera software on PC2.

### 2. Add Codex if image sharing is permitted

Install a current [Node.js LTS with npm](https://nodejs.org/en/download) under your laptop account if needed. [npm recommends a version manager](https://docs.npmjs.com/downloading-and-installing-node-js-and-npm/). Open a new terminal. Skip the npm install if the current Codex command-line tool is already installed. An existing login only needs the status check. [OpenAI installation](https://openai.com/codex/) · [Sign-in guidance](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan)

```bash
node --version
npm --version
npm install -g @openai/codex
codex --version
codex login
codex login status
cd "$HOME/G1-First-Visit"
sh start.sh
```

Follow the sign-in prompt. Test one known image using **4** with no feed open. Enter `frames/01-initial.jpg`, choose **1** for Codex, then type **c** to send that simulated image. Expect RIGHT. A request uses your account and requires internet. Quit with **q**.

Each request starts fresh, with one photo and a fixed question. No continuing pilot or robot MCP server is involved. Without a login or upload permission you can save locally. Never copy credentials onto the robot.

### 3. Optional laptop install for reading robot state

Skip this if you only need the camera. SDK2 lets this kit subscribe to measurements over the wired network. Use a separate Python environment so the packages stay independent from the optional camera and NVIDIA environments. Run once from a new Ubuntu terminal.

```bash
sudo apt install python3-dev build-essential cmake python3-venv
mkdir -p "$HOME/g1-tools"
cd "$HOME/g1-tools"
python3 -m venv sdk
source sdk/bin/activate
python -m pip install --upgrade pip
git clone https://github.com/unitreerobotics/unitree_sdk2_python.git
python -m pip install -e ./unitree_sdk2_python
python -c 'from unitree_sdk2py.core.channel import ChannelSubscriber; from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_, IMUState_, HandState_; print("G1 message types available")'
```

If the import works, skip the next block. If installation says **Could not locate cyclonedds**, use this fallback in the same environment. It builds the library in your home directory. [Unitree SDK2 Python installation](https://github.com/unitreerobotics/unitree_sdk2_python#installation)

```bash
cd "$HOME/g1-tools"
source sdk/bin/activate
git clone --branch releases/0.10.x https://github.com/eclipse-cyclonedds/cyclonedds.git
export CYCLONEDDS_HOME="$HOME/g1-tools/cyclonedds/install"
cmake -S cyclonedds -B cyclonedds/build -DCMAKE_INSTALL_PREFIX="$CYCLONEDDS_HOME"
cmake --build cyclonedds/build --target install
python -m pip install -e ./unitree_sdk2_python
python -c 'from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_, IMUState_, HandState_; print("G1 message types available")'
```

Record the SDK version with `git -C "$HOME/g1-tools/unitree_sdk2_python" rev-parse HEAD`. The SDK installation provides examples that can drive motors. Skip those examples. Use the kit’s reader in step 6.

## B. At the lab, with the operator

### 4. Confirm hardware and connect Ethernet

Have the operator confirm body joint count, hand type, motion-control version, camera source and access. Ask whether the head image may be stored locally and shared with Codex. Unitree sells [multiple EDU configurations](https://www.unitree.com/g1/). This project’s controller expects 29 body joints and two seven-joint hands.

Use a cable from the laptop, or a USB Ethernet adapter, to the lab-designated robot Ethernet port. Keep internet on Wi-Fi if the lab allows it. In **Settings > Network > Wired > gear icon > IPv4**, select **Manual** for this wired connection. Use the address assigned to the laptop by the lab. NVIDIA’s example is `192.168.123.222` with netmask `255.255.255.0`. Check it is free. For a direct robot-only cable leave gateway and DNS blank and keep Wi-Fi as your default route. Apply and reconnect the wired profile. Do not edit the robot’s network settings. [NVIDIA networking example](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md)

Run `ip -br address` on the laptop and write down the interface with the assigned address. It might look like `enp3s0` or `enx...`. PC2 has a different address. Unitree uses `unitree@192.168.123.164` in its examples. Get the actual username and address from the lab. [Unitree PC2 image service](https://github.com/unitreerobotics/xr_teleoperate)

### 5. Bring up the camera, then score five images

**Existing service:** Keep it running. Choose **1** in the menu, then **2** for matching TeleImager clients, **3** for a raw ROS 2 color topic or **4** for ROS 2 JPEG. These require the lab’s corresponding client software on the laptop. Use `python3 g1.py` from the lab’s configured Python environment. Get a topic carrying the RGB color image. If all you get is a saved JPEG, main menu **4** accepts a file up to 3 MB.

**Free camera with SSH access:** SSH is a remote terminal connection. On the laptop, replace the sample login below with the lab’s. Verify the host fingerprint with the operator before accepting a new connection. Both quoted checks run on PC2 and only inspect its setup.

```bash
ssh unitree@192.168.123.164 'python3 -c "import cv2; print(cv2.__version__)"'
ssh unitree@192.168.123.164 'ls -l /dev/video*'
```

If the first prints a version and the second shows devices, try the menu below. PC2’s SSH user needs permission to read the head color device. If OpenCV is missing, ask the operator to supply an approved Python 3 environment with OpenCV available to non-interactive SSH, or use an existing stream. Automatic selection looks for a D435 color device, then tries the RealSense Python library. A known color device such as `/dev/video4` can be selected as `4` without that library. Confirm the actual number. [Unitree camera guide](https://support.unitree.com/home/en/G1_developer/depth_camera_instruction)

```bash
cd "$HOME/G1-First-Visit"
sh start.sh
```

1. For SSH, choose **1**, then **1**. Enter the confirmed login and press Enter for auto selection. The laptop runs a temporary reader on PC2 and receives JPEG frames. It installs nothing on PC2. No separate camera server is needed.
2. Verify an unmirrored live head view and the visible tabletop. Press **t** to measure fresh frames for three seconds. Press Enter to save a local picture.
3. Choose **3** for the five-photo test. Choose new capture if prompted. Select **1** for Codex, **2** for local color detection if installed, or **3** to save only. With the operator keeping the robot safe and still, follow the prompts for right, left, absent, left, right relative to a blue mat. Keep the mat visible and use an orange bottle. Only type **c** when allowed to send a photo.
4. Choose **9** and record first-answer accuracy, time per image and the absent case. See `runs/benchmarks/scores.csv` and each trial’s `result.json`. Keep local color scores separate from Codex scores. Use **q** to quit.

### 6. Read state without commanding movement

In a laptop terminal, use the Python environment from step 3. Replace `enp3s0` with your actual wired interface. The explicit interpreter avoids any automatic selection of the camera environment.

```bash
cd "$HOME/G1-First-Visit"
source "$HOME/g1-tools/sdk/bin/activate"
if [ -d "$HOME/g1-tools/cyclonedds/install" ]; then
    export CYCLONEDDS_HOME="$HOME/g1-tools/cyclonedds/install"
fi
python g1.py probe --interface enp3s0
```

Look for **SEEN** on body (`rt/lowstate`), second orientation sensor (`rt/secondary_imu`), and left and right Dex3 state. This six-second subscriber saves counts, invalid readings and gaps in `runs/probe-*.json`. It sends no motor commands. [Unitree state topics](https://support.unitree.com/home/en/G1_developer/basic_services_interface)

If only some streams arrive, save the report. For a separate body-only check, append `--body-only` to the probe command. Confirm the adapter, SDK version, firmware and hand setup with the operator. Do not change motion modes to recover a missing feed. Successful data reception cannot prove calibration, correct joint mapping or safe control.

**End the physical visit here.** Close the camera, let the operator handle shutdown and return the laptop’s wired profile to its previous setting if needed. The two scorecards in options 5 and 6 only record demonstrations run by the lab.

## C. Optional preparation for NVIDIA simulation, away from the robot

Skip this section for the first camera and data visit. It needs a suitable laptop or lab workstation. “System 0” here means a local controller that uses joint and inertial feedback to keep balance while Codex takes time to respond. This project expects NVIDIA **Decoupled WBC** with `gear_wbc` at 50 Hz, the Balance and Walk ONNX models and a specific 43-joint layout. NVIDIA also publishes a separate [GEAR-SONIC stack](https://github.com/NVlabs/GR00T-WholeBodyControl). Use the [pinned Decoupled WBC instructions](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md) for this kit.

### 7. Prepare a GPU workstation

Use a new terminal on Ubuntu 22.04 with an NVIDIA GPU. Keep it disconnected from any robot network, including Wi-Fi routes to robots. Downloads require ordinary internet access. Do not install the following on PC2. On a shared computer arrange driver and Docker changes with the administrator.

1. Run `nvidia-smi`. If it lists your GPU, keep the driver. With an NVIDIA GPU but no working driver, use Ubuntu’s **Software & Updates > Additional Drivers**, select the recommended NVIDIA driver, apply, reboot if requested and check again. [Ubuntu driver guidance](https://ubuntu.com/server/docs/how-to/graphics/install-nvidia-drivers/)
2. Follow [Docker Engine for Ubuntu](https://docs.docker.com/engine/install/ubuntu/) using the apt repository method. Check `sudo docker run --rm hello-world`. Skip installation if already working.
3. Follow [NVIDIA Container Toolkit for Ubuntu](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) through **Configuring Docker**. The toolkit lets a container use the GPU. Docker restart can interrupt other jobs. Verify with [NVIDIA’s sample workload](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/sample-workload.html).

```bash
sudo docker run --rm --runtime=nvidia --gpus all ubuntu nvidia-smi
```

The GPU should appear inside Docker too. The vendor environment supplies ROS 2 Humble, its own Python dependencies and a bundled Unitree SDK. Keep the separate host SDK used for the data probe out of that environment. Codex stays on the host.

### 8. Download the pinned source, weights and container

Use a fresh destination. This can be a large download. The source is pinned to `1e1ec4f5f27e6c3e03048f693bd7c60cce04afda`. The Docker tag can change. These steps separate the ordinary user download from Docker permissions.

```bash
sudo apt install git git-lfs
git lfs install
cd "$HOME/G1-First-Visit"
python3 prepare.py --stage "$HOME/Projects/G1-WBC"
sudo docker pull nvgear/gr00t_wbc:latest
sudo docker image inspect --format '{{json .RepoDigests}}' nvgear/gr00t_wbc:latest
```

Check that both model hashes match. Save the image digest. Downloading the files does not start a controller. This creates a copy of the kit inside `$HOME/Projects/G1-WBC/g1-monday`. For later controller work use that same physical copy for any host camera and container client so they share one set of files.

### 9. Check the software in isolation

This optional diagnostic uses a disposable container with a read-only project folder and no networking. It assumes the paths in the pinned root-user image. It does not need camera access, host SSH keys or a live robot. If an image path or dependency differs, stop here and check the image version with the lab. This command is based on the project files and has not been exercised on a Linux GPU host.

```bash
cd "$HOME/Projects/G1-WBC"
sudo docker run --rm -it --network none --gpus all \
  --mount "type=bind,source=$PWD,target=/work,readonly" \
  --workdir /work --entrypoint /bin/bash nvgear/gr00t_wbc:latest \
  --noprofile --norc
```

At the new **container** prompt, run the following. Stop if either source command fails.

```bash
source /opt/ros/humble/setup.bash
source /root/venv/bin/activate
export PYTHONPATH="/work:/work/external_dependencies/unitree_sdk2_python:$PYTHONPATH"
export PYTHONDONTWRITEBYTECODE=1
python -c 'import decoupled_wbc; print(decoupled_wbc.__file__)'
python g1-monday/field.py doctor
python g1-monday/prepare.py --verify decoupled_wbc/sim2mujoco/resources/robots/g1/policy --cpu
python g1-monday/timeout_check.py .
exit
```

Check for a path under `/work/decoupled_wbc`, the 43-joint layout and two successful CPU tests. **The last diagnostic is expected to reproduce a failure of the unmodified controller.** It can exit successfully after reproducing the fault. In the project test, the original still selected Walk 1.25 seconds after the last request. The in-memory comparison is temporary. It makes no repair to the installed controller. [NVIDIA timeout logic](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/policy/g1_decoupled_whole_body_policy.py#L93-L110) · [Command selection](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/policy/g1_gear_wbc_policy.py#L169-L227)

### 10. What comes after the checks

The disposable shell above has no graphical display. For a graphical simulation use the lab’s approved NVIDIA environment with display support, still isolated from every robot. Review the [vendor launcher](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/docker/run_docker.sh) with the administrator first. It requests privileged access, mounts the host SSH directory, changes device permissions and can replace existing containers. A simple image pull alone does not create the local image tag used by the launcher.

Inside that simulator environment, run the following simulation command from the NVIDIA checkout root.

```bash
python3 decoupled_wbc/control/main/teleop/run_g1_control_loop.py --interface sim
```

This opens NVIDIA’s simulator. The six-picture replay in the Monday menu is a separate test and does not respond to simulator motion. Neither is a physical test.

**Physical commissioning is a separate engineering session.** The real startup can [release the current motion mode](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/utils/state_processor.py#L18-L34) and [move both hands during calibration](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/g1_env.py#L75-L84). A trained operator needs to validate the actual robot configuration, one controller in charge, fall protection, joint limits, loss of commands, stale feedback and an independent stop. Closing the laptop or pressing Ctrl-C cannot guarantee a safe stop.

Even with balance working, the project still needs a physical interface for an independent Codex trial, separately validated walking behavior, camera-to-hand calibration and supervised grip and release tests. No firmware change, model upload, Codex installation or NVIDIA controller installation on the G1 is part of this laptop-based plan.

---

**Bundle contents.** This guide accompanies the 28 original files from the camera kit tested offline on macOS, including its replay and simulation video. The kit archive SHA-256 starts with `c9dc31d2af80`. Later working-directory experiments are outside this snapshot. No hardware, live Codex image submission, Linux package installation or NVIDIA container launch was used to verify these instructions.
