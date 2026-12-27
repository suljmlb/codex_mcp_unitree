# Unitree G1 · physical benchmarks

**Linux Codex agent — [read HANDOFF.md first](HANDOFF.md).** It contains the goals, setup choices, commands, control paths, limits and trial record for Monday, 28 December 2026. Start with the disconnected checks. The trained operator controls hardware startup, movement approvals and recovery.

[Print the scorecard](output/pdf/G1-Monday-Checklist.pdf) · [Green A4 printout](monday/G1-Green-A4.pdf) · [Operator procedure](monday/TASKS.md) · [Camera options](monday/README.md)

## Choose the benchmark

| Guide | What the G1 does | First disconnected checks | Physical session after operator commissioning |
|---|---|---|---|
| [Live Codex over MCP](monday/LIVE_CODEX.md) | Stays in place. One agent attempts to move a red Coca-Cola can onto green A4 paper using fresh head RGB. | **m → 1** tests MCP locally. **L → 1**, **L → 2**, then **m → 6** for interactive simulation with internet and consent. | [Section B](monday/TASKS.md#live-rgb) · operator `check → park → live`, then **m → 5** |
| [SONIC-Gear only](monday/SONIC_GEAR.md) | Turns 180° or 360° in place, walks sideways 1 m left / 2 m right / 1 m left or walks a circle. | **L → 1**, then **b → 1** for all seven cases including short checks. **b → 3** opens replays. | [Section A2](monday/TASKS.md#controller-courses) · operator `check`, camera **b → 2**, operator `routes` |

**Start the Linux coding agent in the checkout root or the printed USB working directory.** You can paste this request.

> Read AGENTS.md and HANDOFF.md. Check this laptop without connecting to the robot. Report which prerequisites are available for each benchmark and help me run both simulations. Leave physical startup and confirmations to the lab operator.

## Start on Linux

From a fresh checkout, run the following commands. If already on the branch, run the last two lines.

```sh
git clone --single-branch --branch physical_benchmark https://github.com/suljmlb/codex_mcp_unitree.git
cd codex_mcp_unitree
sh monday.sh --check
sh monday.sh
```

**Using the prepared USB drive?** Open a terminal next to `START-HERE.txt` and run `sh monday.sh` there instead. It creates a private working copy. Use one working folder throughout the session. To use the Git checkout with the USB cache, link the drive's `G1-Image` into the repository root as described in [the handoff](HANDOFF.md#choose-one-working-folder).

Opening the menu checks the computer. It sends no images or commands. Python 3.9+ starts the menu. The bundled Linux camera wheels on the USB cover CPython 3.10–3.12. For this controller use an x86-64 Linux computer with an NVIDIA GPU, driver, local Docker Engine and NVIDIA Container Toolkit. Allow about 50 GB on Docker's disk. [NVIDIA setup](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md)

**What comes from where.** Git includes the controller source subset, both policies, G1 assets, MCP server, guides, tests and browser viewers. The 10.3 GB NVIDIA image and optional Linux tools are outside Git. Bring the complete USB folder to avoid large downloads. **L → 1** looks for the pinned local image or USB cache before offering a download. The laptop can run the controller without a prior NVIDIA installation on the G1.

**Read the warnings from `--check`.** It verifies the runtime ZIP checksum and checks for both sets of benchmark files. A successful file check cannot establish GPU access inside Docker, camera availability or robot readiness. **L → 3** supplies optional host camera packages. For the physical paths, use **1** to open a live head source and **t** to check frame continuity. Leave that terminal open. With permission, **m → 2** tests a single observation without motion tools.

**Physical validation is outstanding.** The controller can change robot mode and move fingers on startup. A trained operator must review the controller changes, verify in isolated simulation, provide physical support and independently test stopping before any real trial. Read [the operator guide](monday/TASKS.md) before using the physical panels. Closing the camera menu cannot stop the G1.

## What counts as a valid run

**Live Codex.** One empty red can and one green A4 sheet, both visible and within easy left-hand reach. Vary the positions between trials. Start with both hands open in tabletop neutral. No measured distances, prescribed layout, page fitting, placement guide, wrist image, depth, target coordinates or prerecorded transfer. Codex chooses each movement from the latest head JPEG. The harness provides a fixed hand presentation, bounded nudges, a can-specific grip and local joint conversion. The operator verifies closure, first lift and supported release. Robot calibration, tracking and balance checks still apply.

**SONIC-Gear only.** Keep the robot unloaded with low elbows. Finish walking before setting up the table. The pinned NVIDIA Decoupled WBC (`gear_wbc`) follows local commands using inertial and joint feedback. The head camera monitors and records real trials. No Codex login, visual target, cloud inference or Dex3 hand is required. Review stopping and drift for each attempt. Joint-based distance estimates can be wrong if the feet slip.

**Watch and replay.** The local browser shows the trial. Live episodes include the exact images sent to Codex, public visual cues, commands and responses. Keep each complete folder under `runs/episodes/<id>/` or `runs/routes/<id>/` in the active kit. Open `replay.html` locally. Score an ended physical transfer with **6 → 6**, then **9**. Use **b → 3** for courses. Browser stop buttons request software aborts. Keep the independent physical stop available.

**Separate comparisons.** Menu **a** includes a marker walk and single-photo decisions. **m → 3**, **m → 4** and **L → 9** exercise the older measured transfer. Its fixture, positioning guide and [simulation video](output/g1-can/transfer.mp4) belong only to that comparison.

## Examples from simulation

**Evidence so far.** In one simulation, replaying image-based choices lifted the can 35.7 mm and placed it upright with 12.8 mm of green beyond its base. In a different layout, the can slipped after a 28.6 mm lift. An added finger check then stopped a replay of that carry. Neither result establishes physical readiness or a success rate. The CLI integration test used scripted local replies. [See the test details](HANDOFF.md#live-episode-evidence).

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
| [AGENTS.md](AGENTS.md) · [HANDOFF.md](HANDOFF.md) | Brief startup instructions and full standalone Linux briefing. Both travel in the extracted USB kit. |
| [SONIC_GEAR.md](monday/SONIC_GEAR.md) · [LIVE_CODEX.md](monday/LIVE_CODEX.md) · [TASKS.md](monday/TASKS.md) | Separate experiment guides and the operator procedure. |
| [gait.py](monday/gait.py) · [gait_run.py](monday/gait_run.py) · [gait_sim.py](monday/gait_sim.py) · [gait_report.py](monday/gait_report.py) | Controller courses, robot feedback, isolated physics and scoring. |
| [monday/](monday/) | Active launcher, head RGB inputs, decision logic, controller preparation, command guard, measurements and offline tests. |
| [live_rgb.py](src/unitree_g1_mcp/live_rgb.py) · [live_control.py](monday/live_control.py) · [live_motion.py](monday/live_motion.py) | Live MCP tools, operator supervision and individual hand movements. |
| [live_launcher.py](monday/live_launcher.py) · [episode_log.py](monday/episode_log.py) · [episode.html](monday/episode.html) | Local monitor, recordings and offline playback. |
| [physical.py](src/unitree_g1_mcp/physical.py) · [mcp_agent.py](monday/mcp_agent.py) · [mcp_link.py](monday/mcp_link.py) | Observation and measured comparison tools, shared CLI launcher and one-use connection. The standard simulator entry point is unchanged. |
| [monday/G1-runtime.zip](monday/G1-runtime.zip) | Pinned NVIDIA source subset, models, G1 geometry, Unitree SDK2 Python files and licenses. The launcher verifies and stages this archive. |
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

To build a new USB folder from this branch on macOS or Linux, run `python3 tools/build_transfer.py runs/transfer --download`. Without `--download` it builds the small kit and can reuse an existing `runs/transfer/G1-Image`. The included third-party files retain their license terms and notices inside the runtime archive.
