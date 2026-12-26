# Monday’s two G1 trials

**These are experimental motion commands.** Both can send real targets to a specially prepared NVIDIA controller. Neither has been validated on a physical robot. Try the disconnected rehearsal first. A lab operator should review this page before Monday.

## Before the visit

**The laptop can supply the controller.** The robot still needs developer access, a working wired connection and the right hands. The lab need not have NVIDIA's controller, its source repository or its models already installed. The portable route is for a local x86-64 Linux machine. NVIDIA recommends Ubuntu 22.04 with an NVIDIA GPU and driver, Docker Engine and NVIDIA Container Toolkit. Check that the borrowing account can use Docker and has sufficient storage. [NVIDIA setup and operation](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md)

The transfer folder is about 10.6 GB. The image expands to about 20.6 GB of layers. I suggest about 50 GB free on the Docker disk to allow for import and temporary storage. Actual usage varies with Docker's storage settings and any existing layers.

**Message for the lab**

> We’re bringing a controller kit for two supervised G1 tests on Monday. Can we use an x86-64 Linux laptop with Python 3.10–3.12, Docker with NVIDIA GPU access, about 50 GB of free disk space and internet? We need a wired connection to a 29-joint G1, its head color camera and permission to send individual photos to Codex. Can an operator supervise with physical support and a tested independent stop? For the table trial, can you provide two working Dex3 hands and an approved way to pose the left arm and fingers through the controller? We’ll bring the models and controller files.

**Bring** an empty, dry, undented red Coca-Cola can, one [green A4 printout](G1-Green-A4.pdf), tape, and a tape measure. Print at actual size in color on matte A4. The green rectangle has an 8 mm white margin. Use the page upright in portrait orientation for walking. Then tape it flat for placement. The original blue square is an optional alternative for walking. Show only one target. These are two separate trials. Arrange the table after walking and before teaching.

## One command on the lab laptop

Copy the **entire transfer folder** to the USB drive. Use a trusted Linux laptop and an individual account with a writable home directory. Open the USB folder containing `START-HERE.txt` in a terminal and run

```sh
sh monday.sh
```

The USB launcher verifies the small ZIP and creates a fresh private working folder in your home directory. It reads the large image directly from the drive. Keep the drive connected during setup. To reopen the same copy, run the same command from the printed working folder. For manual setup, copy the extracted `G1-Monday` and the full `G1-Image` side by side to a writable local disk that permits running programs and run the command inside `G1-Monday`.

The first screen checks the machine without starting a controller, connecting to a G1, uploading images, installing packages or changing settings. Use **L** in the main menu for the laptop options below. The portable launcher remembers the prepared controller and rechecks the files and Docker image before each panel opens.

| Choose | What happens |
|---|---|
| **L → 1** | Prepare the controller. Reuse the exact local image, offer to import the verified transfer copy, or ask before downloading the image if the copy is absent. Test the GPU, ROS and SDK imports, models, G1 geometry and command timeout in a container without robot network access. |
| **L → 2** | Log in to Codex on a trusted computer. The launcher uses a temporary Codex home for this session. If the CLI is missing it offers the official Linux executable from the transfer folder, with a download fallback. Quit the main menu with **q** to end the session. Sign out in the browser on a borrowed computer. |
| **L → 3** | Set up OpenCV and NumPy if missing. The transfer folder includes packages for Linux x86-64 Python 3.10–3.12. Other versions may require Python venv support and internet. |
| **m → 1** | Test MCP offline. The USB includes private Python and the MCP packages for Linux x86-64. A clone without the cache can download them with permission. |
| **m → 2 → c** | After opening a feed, ask the actual Codex agent for one MCP observation. Only `get_task` and `observe` are available. Try replay before the live camera. |
| **2**, then **4** | Try a single synthetic red-can view. **a → 3** rehearses both command paths using simulated readings. Neither action can drive the robot. |
| **L → 5**, **L → 7** | Operator panels for an isolated headless simulation and its task terminal. The simulator and operator process share an isolated network. The replay can support the zero check. It cannot generate an eligible motion decision. |
| **1** | Select the actual camera once. Leave the main terminal open. |
| **L → 6**, **L → 8** | Operator panels for physical controller startup and the task terminal. Only after review, isolated simulation and the site checks below. |

On a desktop, panels open in separate terminals. If no supported terminal app is found, the menu prints the command for a separate terminal. Leave the camera and controller terminals running during the tests. **q** in the camera menu never powers down an independent controller.

### If the laptop cannot run the controller

* No suitable GPU, driver, Docker permissions or NVIDIA runtime means the laptop owner must provide those or a compatible alternative machine. The launcher never uses sudo, restarts Docker, edits addresses or takes over another installation. Continue with the camera, local checks or scorecards.
* The kit includes the controller code, both models, SDK2 Python files, meshes and licenses in `G1-runtime.zip`. The separate `G1-Image` folder supplies the large NVIDIA Docker image and optional Linux tools. Keep it intact. The small ZIP can download the missing components with permission. Codex still needs internet and sign-in.
* Without the large folder the lab can prefetch the exact image with `docker pull nvgear/gr00t_wbc@sha256:729f75e342b21b261cd6fa55a1b39d852efb3df6b8f1217728df6165167715d4`. The image alone is about 10.3 GB compressed. Allow extra disk space to unpack it. The launcher does not delete pre-existing images.
* For an existing lab-managed controller environment see [the alternate manual route](CONTROLLER.md). The experimental tasks require the separate reviewed build. The standard controller has no task receiver.
* Without both Dex3 hands, use only the walking profile with hands disabled. Without an approved pose control method, stay with walking and camera tests. The kit records taught positions and cannot substitute for a missing way to move the arm through those positions.

## Operator checks

1. **Isolate and verify.** Review the generated `REVIEW.diff` and `decoupled_wbc/control/task_guard.py` in the printed folder. Compare the files and joint layout with the site configuration. Run the offline rehearsal and isolated simulation before any physical commands. Use the vendor’s normal simulator activation procedure. Verify client loss, stale video, interruption, stop and recovery. The supplied simulated can views are independent scene fixtures. The vendor cautions that its hand model is unstable in this [simulation scene](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/robot_model/model_data/g1/scene_43dof.xml#L1-L4). A simulated closure cannot certify a grasp. Close simulation and its task panel before changing to hardware.
2. **Camera.** Use **1 → 1** for SSH to the camera computer, **1 → 3** for a raw ROS topic, or **1 → 5** for a directly attached camera. Check the live head view with **t**. No wrist or depth camera is needed. Synchronize laptop and camera computer wall clocks. Frames older than 0.5 s are rejected. TeleImager, compressed ROS, replay and saved files support observations only. Use **a → 5** for a local walk target check or **a → 6** for a local can and paper check. A color check cannot establish physical clearance.
3. **Hardware startup is operator-only.** NVIDIA’s real interface can [release the existing control mode](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/utils/state_processor.py#L18-L34) and [drive fingers during calibration](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/decoupled_wbc/control/envs/g1/g1_hand.py#L59-L84). Require approved physical support, clear space, a trained spotter, an independent tested stop and a recovery plan. Ensure exclusive control and one robot on an isolated wired link. Select **L → 6** and confirm the correct wired adapter, **body** or **dex3**. The first check listens for body data, the second IMU and enabled hands for six seconds. It cannot confirm the robot model or establish readiness. Confirm real startup only when the operator is prepared for immediate movement. Follow site procedures to activate and commission balance, verify actual stopping and check loss of control under support. Never disconnect a moving robot to test it.
4. **Attach the task terminal.** With the reviewed controller stable, choose **L → 8**. Check the mode, active hands and robot identity. Type `operator verified`, then `check` and the exact displayed phrase. A zero request deliberately expires. The acknowledgment measures controller response only. Do not mix task commands with keyboard driving or a second command source. The controller uses host networking for real trials, ROS 2 local domain 38 and Unitree SDK2 domain 0. Approved teaching tools must be compatible with this setup.
5. **One decision per trial.** Review sharing permissions at **c**. The MCP transfer may return a second head photo to Codex after the trial. Codex can select the requested action or HOLD. A positive answer is usable once within 25 seconds of capture. Review the live scene and type the exact phrase shown to confirm. Take the next image after the previous trial finishes. No automatic motion retry occurs.

### A · Walk in a straight line

Tape the green sheet vertically, with the long side upright, near the horizontal center of the head view on a vertical board well beyond the clear, level lane and stopping area. Keep the floor visible. The operator must ensure clearance throughout. There is no obstacle avoidance, depth measurement or automatic steering.

| Camera terminal | Operator terminal |
|---|---|
| **a → 5** checks the marker. **a → 1 → c** asks Codex. | On ADVANCE, choose `short`, review and confirm the nominal 10 cm request. Verify actual stop and stance before typing `verified`. |
| After completion ask again with **a → 1 → c**. | On a new ADVANCE, choose `walk` for the nominal 50 cm request. |

The local controller receives short forward velocity requests, up to 0.10 m/s. It monitors orientation and command tracking. The marker is required. The software checks its color and location before motion, then requests an abort if it disappears, changes color or drifts too far sideways. It does not infer distance from the paper. Distances describe the requested motion. Measure the actual endpoint and heading with tape. Record via **5**. Starting a walking attempt clears any table calibration.

### B · Pick up and place the can while standing

Keep the feet fixed. Face the table with the red Coca-Cola can upright **left of the empty green A4 sheet in the image**. Tape down every edge and leave the center clear. Use the same empty can for teaching and testing. Thin aluminum dents easily and may slip. Stop if it deforms, if a rim is damaged or if the grip cannot be distinguished reliably. Check **a → 6**. Confirm the camera-to-table geometry, hand offsets, finger signs, entire swept path, clearance for the can, contact surfaces and effort units with the operator. This version only moves the left arm and left fingers intentionally. The other upper joints retain their starting targets. Balance remains active. No depth, collision planner or arbitrary object localization is provided.

1. **Teach.** After `check`, type `teach`. The lab's existing pose controls move the left arm and hand through WBC while this tool only records. Type `save` at each stationary prompt. Record home, approach, reach around the can, and a gentle grasp with the can still supported. Have the operator safely release and remove it under the site procedure. With the hand open, record lift, carry, lower to supported placement height, and withdrawal. Plan for the closed fingers and full can size during the transfer. Return to home, disconnect the teaching command publisher and type `home`. Supply the lab's validated conservative ceiling for absolute estimated finger effort in Nm. Never guess this value.
2. **Empty trial.** Inspect the saved poses and intervening paths in simulation first. With the real setup clear and can removed, choose `dry`. It runs the entire motion empty. Verify all clearances, finger response and return before typing `verified`. If the supported grip and empty closure are indistinguishable on opposing fingers, the software blocks the loaded trial.
3. **Ask the live agent.** Restore the can precisely under the site's procedure. Everyone must be clear. Check **a → 6**. At the task terminal select `mcp` to wait up to three minutes. Press Enter there to withdraw a waiting invitation. At the camera terminal choose **m → 3 → c**. Allow up to two photos and a single MCP decision only with permission. Codex calls `get_task`, `observe` and either `hold` or `pick_and_place`. HOLD ends the trial without motion. A missing decision requires review.
4. **Approve only after review.** The task client compares the selected image, live view and taught scene. The operator checks the actual workspace and may type `real pick ready` at the prompt. The decision expires 25 seconds after capture. Never rush to beat the deadline. The local client follows the taught path and checks joint and finger readings. **Only at the support prompt**, after confirming the table supports the can over the paper, type `r` and Enter within five seconds to permit opening. Otherwise use the lab's recovery procedure.
5. **Verify.** After acknowledgment, Codex can inspect a fresh second image. Independently observe lift, retention, upright release, hand clearance and three seconds upright. Score via **6 → 5** with the matching MCP request ID. Preserve `runs/mcp/` and `runs/tasks/`. Report the human approvals. A missing receipt or interruption requires the operator to establish the actual state before any further testing.
6. Repeat teaching and the empty verification if the robot, camera, table, object design, grasp, start pose or fixture changes. The profile is session-specific. A saved file cannot authorize a future run.

The older **a → 2 → c** and operator `pick` path is a separate single-photo classifier benchmark. Do not use it to repeat a failed or uncertain MCP command.

## If something goes wrong

**Use the independent physical stop and the lab's recovery procedure.** Enter or Ctrl-C in the operator terminal requests a software abort during the stream. On command loss, the guard requests zero navigation and holds the last upper-body reference while the controller is healthy. It may keep squeezing or holding an object. It provides no automatic lowering, return, release, collision protection or protection against a stalled controller, disconnected motor network or power loss. Keep people clear. After a fault, review the logs and have the operator recover and re-commission the rig before any new attempt.

## What has actually been tested

* In a separate local MuJoCo test of the project's Balance and Walk models, one 10 cm reference moved 7.6 cm forward. One 50 cm reference moved 43.1 cm forward and 3.2 cm right, with about 6° heading error. These were individual simulations without the complete camera and ROS chain.
* A test of the pinned NVIDIA policy and interpolation code, with simulated timing and substitutes for physics and inference, returned to zero navigation and Balance within 140 ms of lost updates. Delayed packets could not restart motion. This measures software behavior only.
* The command rehearsal tested the transfer sequence with synthetic hand readings. The empty transfer fed through NVIDIA’s interpolation code stayed in Balance with a peak target lag of 0.024 radians. That checks interpolation only. Grip detection is a comparison of finger angles and can mistake a collision for contact. Real grip force, slip, release, placement and physical stopping remain unverified. The six replay images use a simulated red can and green paper. They test layout recognition only.
* The Linux setup and real ROS, SDK2, camera and motor chain still require a lab test. The host tests ran on macOS. Logs under `runs/tasks` include selected frames, calibration, command traces and measured joint values. A completed command is only a record of transmission and acknowledgment. Use the physical scorecards for results.
