# SONIC-Gear on a Linux CPU

**Experimental. No physical G1 has been commissioned with this build here.** The first command runs local simulations and never initializes a robot. A successful run permits further engineering checks only. A trained lab operator owns all hardware decisions. Read [TASKS.md](TASKS.md#operator-checks) first.

## First run

Use an ordinary account on x86-64 Linux with system Python 3.9+ and internet. Start with about **3 GB free** for the checkout, native build, downloads and initial tests. Plan extra space for videos and repeated recordings. Use one writable, executable local disk. No external drive, Docker, NVIDIA GPU, ROS installation or administrator access is needed for CPU inference. SSH head RGB requires camera access on the robot computer. Live simulation rendering needs working OpenGL on the laptop.

From the physical_benchmark checkout root run

```sh
sh monday.sh --native
```

This downloads 45 pinned files (264 MB) and builds a private Python 3.10 environment. The extracted dependencies use about 910 MB. Interrupted downloads can reuse complete verified files. A fresh installation checks SDK imports, both model hashes, CPU outputs, joint layout, guard expiry and closed-loop physics. It then runs the seven walking checks. Save the output in `monday/runs/route-sim/`. Reuse that checkout. If this fails, keep the diagnostics and use [Lite](LITE.md) for observation only.

## Camera and rehearsal

```sh
sh monday.sh --native menu
```

- **b → 3** opens the course replays. **b → 1** repeats physics.
- **L** signs in to Codex with a temporary home, offering a verified CLI download if needed. **m → 1** checks the real MCP server using a synthetic image. This may fetch the separate MCP interpreter. **m → 6 → c** runs one real Codex participant against a random simulated can and sheet. It requires internet and permission to share the rendered images. Use a normal graphical desktop, or set `MUJOCO_GL=egl` if the lab supports headless EGL.
- **1** opens the lab-approved unmirrored head camera. Use **t** for continuity. The real operator path requires live SSH, raw ROS or a directly connected head camera, synchronized clocks, and fresh frames. The private Python includes OpenCV and SSH support. Use the laptop's SSH client. For an existing ROS feed the normal checkout menu can own the camera instead. Never run two camera owners.
- Keep `runs/episodes/<id>/` including the local browser replay, action records, photos and interrupted attempts. Simulation outcomes and real outcomes must be reported separately.

## Physical operator only

**No-go without an independently validated controller profile for this G1 revision and firmware.** The pinned upstream config sets waist pitch damping to 5 in simulation, then subtracts 10 in real mode. The sender uses that result. There are reports of falls on newer G1s and a discussion of the same setting in [NVIDIA issue 23](https://github.com/NVlabs/GR00T-WholeBodyControl/issues/23). No cause is established here. Both prepared builds block automatic use of the negative setting. The operator must check the site's approved value and full gain table against the simulated profile. Never infer a hardware value from this document or a simulated run. If missing or different, stop. Use Lite or the lab's own commissioned setup.

Follow the physical support, independent stop, clearance, joint, camera, thermal and recovery checks in [the operator procedure](TASKS.md#operator-checks). Review the printed `cpu/REVIEW.diff`, `g1_profile.py`, `native_operator.py`, `native_engine.py`, `native_link.py` and `task_guard.py` before any hardware use. Use an isolated wired adapter, a compatible 29-joint G1, a verified operator and exclusive control. Never run a Docker or lab controller in parallel. Startup itself can move the body, arms and fingers.

Keep the camera menu open. The operator uses **two other local terminals in this same checkout**. These replace the Docker controller and task terminals in the operator guide.

1. Only when the site has approved physical startup, open `sh monday.sh --native controller`. The operator checks the exact adapter, hand configuration, site-approved profile and six-second passive state report. Use body only for unloaded walking or both Dex3 hands for manipulation. Unknown or competing motion ownership prevents starting. There is no automatic release of an existing mode. No agent may answer the prompts.
2. The operator commissions the supported and unloaded G1 per the site procedure. The controller terminal accepts **]** for policy activation after the startup ramp. **o** disables the policy and the backtick exits. Neither guarantees a safe stop. Follow the independent stop and recovery procedure. Never disconnect a supporting controller casually.
3. After a verified stable stance with live head RGB, open `sh monday.sh --native tasks`. Run the zero-command expiry check (`check`). Keep the task terminal open. Connection loss latches a fault. Never retry an uncertain movement.
4. For [walking](SONIC_GEAR.md), use **b → 2** in the camera menu to record, then `routes` in tasks. Verify each short check before a longer course. Keep the table out of the area.
5. For [live manipulation](LIVE_CODEX.md), use a separate, commissioned Dex3 session. Follow [section B](TASKS.md#live-rgb), including `check`, `park` with the workspace clear, operator securing the scene, then `live` and **m → 5 → c**. Require the lab's validated hand effort limit and the operator's three contact checks. One empty red can, one green A4 sheet, no placement guide or scene measurements. Only fresh head RGB goes to the participant. The operator retains the independent stop.

## Design and limits

The build stages the pinned NVIDIA Decoupled WBC (`gear_wbc`) on CPU. It keeps NVIDIA's robot model, whole-body policy, interpolation, joint safety monitor, G1Env hardware interface, SDK and command senders. The lower policy uses ONNX Runtime with NumPy arrays. Unused training tensor wrappers, ROS visualization, and the vendor simulator are excluded from the native process. A private Linux Unix socket connects one local task client to the 50 Hz control loop. It accepts only guarded task messages. Raw motor targets are never an MCP tool.

The seven course simulations use the native lower policy with the project's floating-base MuJoCo physics and existing interpolation harness. A separate closed-loop check exercises the full CPU policy, safety monitor, guard and local packet path. The virtual can session uses physics for motion and scoring. No simulated scene state is provided to Codex. None of these checks establishes real-time scheduling, motor compatibility, friction, hand calibration or grasp success on the lab G1.
