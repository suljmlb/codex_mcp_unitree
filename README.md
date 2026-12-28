# Unitree G1 · physical benchmarks

**[Start here · G1 lab handoff for 28 December 2026](docs/g1-lab-day-2026-12-28.md)** ·
[Research before the next GEAR-SONIC run](docs/sonic-preflight-research.md) ·
[Private trial record template](docs/g1-trial-record-template.md)

**[28 December 2026 lab results and offline reproduction](results/2026-12-28/README.md)** ·
[11 camera attempts](results/2026-12-28/camera_attempts.csv) ·
[Stationary simulation metrics](results/2026-12-28/stationary.json) ·
[Ubuntu setup and experiment record](docs/real_physical_test.md)

**[Physical G1 setup and operator-reported walk · 28 December 2026](docs/g1-physical-setup-2026-12-28.md)**
The operator confirmed turning and walking. Distance, assistance and stopping were undocumented.
See the [earlier startup and clearance review](docs/sonic-commissioning-2026-12-28.md) for unresolved checks.

**For the lab visit on 28 December**, start with the [illustrated lab guide](output/pdf/G1-Lab-Guide-2026-12-28.pdf). Keep the [one-page command checklist](output/pdf/G1-Lab-Checklist-2026-12-28.pdf) open on the laptop. If either arm is unavailable, use pages 2 and 3 for simulation and camera tests. Keep the physical controller off.

**Linux Codex agent — [read HANDOFF.md first](HANDOFF.md).** It contains the goals, setup choices, commands, control paths, limits and trial record for Monday, 28 December 2026. Start with the disconnected checks. The trained operator controls hardware startup, movement approvals and recovery.

**Start with [SONIC-Gear on CPU](monday/NATIVE.md).** On x86-64 Linux, allow about 3 GB free. The CPU version runs the walking benchmarks and the live RGB task without Docker. It is experimental. Read the [simulation results and limitations](monday/NATIVE.md#simulation-results) before attempting hardware. This Decoupled WBC build has no physical validation here. The reported walk used a separate NVIDIA deployment.

**For observation only** [Download G1 Lite directly](https://raw.githubusercontent.com/suljmlb/codex_mcp_unitree/physical_benchmark/output/G1-Lite.zip) · [Backup benchmarks and USB instructions](monday/LITE.md). Extract the ZIP, open its folder and run `sh monday.sh --lite`. Python 3.9+ is enough for replay, local capture over an existing SSH camera connection and observer scores. No Docker or package installation. Lite sends no motion commands.

[Earlier Docker scorecard](output/pdf/G1-Monday-Checklist.pdf) · [Green A4 printout](monday/G1-Green-A4.pdf) · [Operator procedure](monday/TASKS.md) · [Camera options](monday/README.md)

## Start on the lab laptop

**Bring only one empty, undented red Coca-Cola can and a green A4 sheet.** No USB drive, additional printout, marker or measuring tools are required for the two main benchmarks. The lab provides the laptop, internet, G1, wired connection, head camera, table and supervised test area.

Start with a passive disk and laptop check from a normal Linux account.

```sh
git clone --depth 1 --branch physical_benchmark https://github.com/suljmlb/codex_mcp_unitree.git
cd codex_mcp_unitree
sh monday.sh --check
```

Without Git, [download the branch ZIP](https://github.com/suljmlb/codex_mcp_unitree/archive/refs/heads/physical_benchmark.zip), extract it and run the check from its top folder. Use Python 3.9+ and a normal account. With permission to download about 264 MB of CPU dependencies, run these commands in order.

```sh
sh monday.sh --native
sh monday.sh --native menu
```

The first command installs locally and simulates seven courses, with no connection to the robot. In the menu use **b → 3** for replays, **m → 1** for the MCP self-test and **L** to sign in. With permission to send simulated images choose **m → 6 → c** for one live randomized trial. Codex and MCP can require additional downloads. Keep this checkout and reopen the menu with the second command.

**For hardware**, a trained operator must independently verify a controller profile for the exact G1 and firmware, including waist pitch damping. Missing or mismatched profile means no physical launch. See [operator instructions for CPU](monday/NATIVE.md#physical-operator-only). Both modes need a compatible 29-joint G1, an isolated wired connection and live head RGB. Manipulation needs both Dex3 hands. No command above starts physical control.

**Using a setup agent?** Run `sh monday.sh --agent` from the checkout. It can download the CLI into this project if needed. Sign in on the trusted laptop and give the agent this request.

> Read AGENTS.md and HANDOFF.md. Check disk space first. Prepare the CPU version with --native and rehearse both benchmarks disconnected. Skip Docker. Leave camera sharing, physical startup and movement approvals to the operator. Use G1 Lite for observation if the CPU checks fail.

## Optional Docker installation

With enough space and lab permission to download and use Docker, run

```sh
sh monday.sh --setup
sh monday.sh
```

To reopen the same menu later, use just `sh monday.sh`.

**Allow time for the first download.** The branch includes the code, models, robot geometry, SDK files, browser views and guides. Setup fetches up to 10.6 GB from Docker Hub, GitHub and Python package hosting, including the pinned 10.3 GB NVIDIA image. At 100 Mbps a full download takes about 14 minutes under ideal conditions, plus time to unpack and check the software. The lab can run setup ahead of time under the same account, without a G1 or a Codex login.

| Command | Effect |
|---|---|
| `sh monday.sh --check` | Passive laptop and file inventory. Read all warnings even if the file check succeeds. |
| `sh monday.sh --lite` | [Backup menu](monday/LITE.md). Try **2 → Enter → 9** offline. To save to an existing USB folder, append `--out "/media/USER/DRIVE"` with its real path. |
| `sh monday.sh --setup` | Prepare or reuse the CLI, private MCP Python, camera packages and controller. Run the synthetic MCP test and isolated GPU, model and guard checks. No login, camera access or robot control. |
| `sh monday.sh` | Open the menu. Use **b → 1** for controller simulation or **L → 2** then **m → 6** for live Codex in simulation with image permission. |
| `sh monday.sh --download` | Optional resumable cache for unreliable networks. Rerun to resume, then use `--setup`. Needs about 11 GB extra space. Skip this on a normal setup. |

**Docker prerequisites.** Use x86-64 Linux with Python 3.10–3.12 recommended, an NVIDIA GPU and driver, local Docker Engine with GPU access, NVIDIA Container Toolkit and about 50 GB free on Docker's disk. The menu starts on Python 3.9+. The launcher leaves system drivers and networking to the lab. [NVIDIA setup](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md)

## Choose the benchmark

| Guide | What the G1 does | First disconnected checks | Physical session after operator commissioning |
|---|---|---|---|
| [Live Codex over MCP](monday/LIVE_CODEX.md) | Stays in place. One agent attempts to move a red Coca-Cola can onto green A4 paper using fresh head RGB. | **m → 1** tests MCP locally. Sign in with **L** on CPU or **L → 2** after Docker setup, then **m → 6** for interactive simulation with internet and consent. | [Section B](monday/TASKS.md#live-rgb) · operator `check → park → live`, then **m → 5** |
| [SONIC-Gear only](monday/SONIC_GEAR.md) | Turns 180° or 360° in place, walks sideways 1 m left / 2 m right / 1 m left or walks a circle. | **--native** runs all seven. Use **b → 1** to repeat all cases including short checks. **b → 3** opens replays. | [Section A2](monday/TASKS.md#controller-courses) · operator `check`, camera **b → 2**, operator `routes` |

In the Docker menu, a successful `--setup` covers **L → 1**, **m → 1** and the local camera packages. Only sign in with **L → 2** for the separate vision participant. For hardware, **1** opens a head feed and **t** checks continuity. Leave that terminal open. With permission, **m → 2** tests one observation without motion tools.

**Physical validation is outstanding.** The controller can change robot mode and move fingers on startup. A trained operator must review the controller changes, verify in isolated simulation, provide physical support and independently test stopping before any real trial. Read [the operator guide](monday/TASKS.md) before using the physical panels. Closing the camera menu cannot stop the G1.

## What counts as a valid run

**Live Codex.** One empty red can and one green A4 sheet, both visible and within easy left-hand reach. Vary the positions between trials. Start with both hands open in tabletop neutral. No measured distances, prescribed layout, page fitting, placement guide, wrist image, depth, target coordinates or prerecorded transfer. Codex chooses each movement from the latest head JPEG. The harness provides a fixed hand presentation, bounded nudges, a can-specific grip and local joint conversion. The operator verifies closure, first lift and supported release. Robot calibration, tracking and balance checks still apply.

**SONIC-Gear only.** Keep the robot unloaded with low elbows. Finish walking before setting up the table. The pinned NVIDIA Decoupled WBC (`gear_wbc`) follows local commands using inertial and joint feedback. The head camera monitors and records real trials. No Codex login, visual target, cloud inference or Dex3 hand is required. Review stopping and drift for each attempt. Joint-based distance estimates can be wrong if the feet slip.

**Watch and replay.** The local browser shows the trial. Live episodes include the exact images sent to Codex, public visual cues, commands and responses. Keep each complete folder under `runs/episodes/<id>/` or `runs/routes/<id>/` in the active kit. Open `replay.html` locally. Score an ended physical transfer with **6 → 6**, then **9**. Use **b → 3** for courses. Browser stop buttons request software aborts. Keep the independent physical stop available.

**Separate comparisons in Docker only.** Menu **a** includes a marker walk and single-photo decisions. **m → 3**, **m → 4** and **L → 9** exercise the older measured transfer. Its fixture, positioning guide and [simulation video](output/g1-can/transfer.mp4) belong only to that comparison.

## Examples from simulation

**Native CPU** completed all seven walking simulations. One of four live Codex development trials placed the simulated can. [See the measurements](monday/NATIVE.md#simulation-results) and open [all 70 head images and decisions](output/g1-native/trials.html) locally in a browser. The examples below use the earlier harness.

**Earlier evidence.** In one simulation, replaying image-based choices lifted the can 35.7 mm and placed it upright with 12.8 mm of green beyond its base. In a different layout, the can slipped after a 28.6 mm lift. An added finger check then stopped a replay of that carry. Neither result establishes physical readiness or a success rate. The CLI integration test used scripted local replies. [See the test details](HANDOFF.md#live-episode-evidence).

| Operator choice | Target | Example from one disconnected simulation |
|---|---|---|
| [`turn180`](output/g1-routes/turn180/replay.html) | Turn left in place by 180° | 178.4° settled, 1.5 cm from start |
| [`turn360`](output/g1-routes/turn360/replay.html) | One complete left turn in place | 360.2° settled, 0.7 cm from start |
| [`side`](output/g1-routes/side/replay.html) | Face forward throughout. Go left 1 m, right 2 m, left 1 m | 1.020 m left, 2.054 m right, 1.025 m left. Ended 9.1 cm from start |
| [`circle`](output/g1-routes/circle/replay.html) | Walk forward around one left circle of radius 0.75 m | 3/3 ordered checkpoints, 2.7 cm radial RMS error, 1.4 cm from start |

Open a downloaded replay in a browser. Each linked example uses the pinned ONNX policies with MuJoCo 3.2.6 on Mac. The circle timing was adjusted using an earlier simulation. The numbers use simulated foot positions and are **unverified on hardware**. See [the operator guide](monday/TASKS.md) for the short checks, course limits, scoring and stop procedure.

## Repository map

| Path | Purpose |
|---|---|
| [AGENTS.md](AGENTS.md) · [HANDOFF.md](HANDOFF.md) | Linux setup agent instructions and standalone briefing. |
| [SONIC_GEAR.md](monday/SONIC_GEAR.md) · [LIVE_CODEX.md](monday/LIVE_CODEX.md) · [TASKS.md](monday/TASKS.md) | Separate experiment guides and the operator procedure. |
| [gait.py](monday/gait.py) · [gait_run.py](monday/gait_run.py) · [gait_sim.py](monday/gait_sim.py) · [gait_report.py](monday/gait_report.py) | Controller courses, robot feedback, isolated physics and scoring. |
| [monday/](monday/) | Active launcher, head RGB inputs, decision logic, controller preparation, command guard, measurements and offline tests. |
| [live_rgb.py](src/unitree_g1_mcp/live_rgb.py) · [live_control.py](monday/live_control.py) · [live_motion.py](monday/live_motion.py) | Live MCP tools, operator supervision and individual hand movements. |
| [live_launcher.py](monday/live_launcher.py) · [episode_log.py](monday/episode_log.py) · [episode.html](monday/episode.html) | Local monitor, recordings and offline playback. |
| [physical.py](src/unitree_g1_mcp/physical.py) · [mcp_agent.py](monday/mcp_agent.py) · [mcp_link.py](monday/mcp_link.py) | Observation and measured comparison tools, shared CLI launcher and one-use connection. The standard simulator entry point is unchanged. |
| [monday/G1-runtime.zip](monday/G1-runtime.zip) | Pinned NVIDIA source subset, models, G1 geometry, Unitree SDK2 Python files and licenses. The launcher verifies and stages this archive. |
| [linux-tools.json](monday/linux-tools.json) · [mcp-linux.json](monday/mcp-linux.json) · [offline_image.py](monday/offline_image.py) | Pinned Linux package URLs, checksums and NVIDIA image identity. |
| [tools/build_transfer.py](tools/build_transfer.py) | Rebuild the portable folder. The 10.3 GB Docker image and optional Linux downloads are cached outside Git. A clone can fetch them on demand. |
| [SIMULATION.md](SIMULATION.md) · [src/](src/) · [scripts/](scripts/) · [tests/](tests/) | Simulation MCP server, original experiments, Mac runtime and offline contract tests inherited from [main](https://github.com/suljmlb/codex_mcp_unitree/tree/main). |
| [docs/](docs/) · [output/](output/) · [archive/](archive/) | Experiment history, printable materials and earlier prototypes. Use the current instructions above for the lab. |

## Check the branch without a robot

```sh
sh monday.sh --check
(cd monday && python3 -B -m unittest -q)
# Requires NumPy and OpenCV
python3 -B monday/rehearse_tasks.py
```

The source kit keeps photos, local setup files and scores under `monday/runs/`. Keep them private. Tests report skips if optional packages are missing. The separate MCP test suite uses Python 3.11 and `uv sync --locked` followed by `uv run pytest -q`.

Optional archival export only. To build a separate transfer folder on macOS or Linux, run `python3 tools/build_transfer.py runs/transfer --download`. Without `--download` it builds the small kit and can reuse an existing `runs/transfer/G1-Image`. The included third-party files retain their license terms and notices inside the runtime archive.
