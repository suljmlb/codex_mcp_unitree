# Unitree G1 · physical benchmarks

**Linux Codex agent — [read HANDOFF.md first](HANDOFF.md).** It contains the goals, setup choices, commands, control paths, limits and trial record for Monday, 28 December 2026. Start with the disconnected checks. The trained operator controls hardware startup, movement approvals and recovery.

[Print the scorecard](output/pdf/G1-Monday-Checklist.pdf) · [Green A4 printout](monday/G1-Green-A4.pdf) · [Operator procedure](monday/TASKS.md) · [Camera options](monday/README.md)

## What we are testing

1. **Whole-body controller quality.** Measure balance, responsiveness, heading drift, straight-line travel and stopping. Compare requests with the controller's response and independently measured results.
2. **Live Codex control from head RGB.** Test whether the agent can pick up an upright, empty red Coca-Cola can and place it upright on a green A4 sheet, without advance knowledge of their positions.

**Monday’s primary test is one continuous Codex session.** From an open-handed neutral pose, Codex sees the head camera, chooses one short movement, then sees the resulting image and chooses again. Place the can on either side of the green paper. Neither position is given to Codex or the motion planner. There is no tabletop measurement, page fitting, placement guide, human demonstration or stored route in this mode. Both objects still have to be visible and reachable by the left hand.

**Who does what?** Codex directs the reach, grip, lift, carry, lowering, release and withdrawal. The local program provides the empty-hand presentation, a side-grasp shape for this can, robot-relative hand movements, joint conversion and safety checks. NVIDIA Decoupled WBC (`gear_wbc`, called SONIC-Gear here) handles balance and tracking. A trained operator supervises and confirms contact at three points. The robot stays in place.

**Watch and replay.** A local browser opens with the latest camera frame, the exact JPEG returned to Codex, its brief visible cue and command, and controller and operator events. **Stop episode** requests an abort. Keep a separate physical stop available. Each run automatically saves under `runs/episodes/<id>/` in the active kit. Open `replay.html` there to review the timeline, including incomplete trials.

**Evidence so far.** In one simulation, replaying image-based choices lifted the can 35.7 mm and placed it upright with 12.8 mm of green beyond its base. In a different layout, the can slipped after a 28.6 mm lift. An added finger check then stopped a replay of that carry. Neither result establishes physical readiness or a success rate. The CLI integration test used scripted local replies. [See the test details](HANDOFF.md#live-episode-evidence).

## Turning, sideways walking and circles

**Use the new `b` menu.** These are unloaded System 0 controller tests. The operator selects each course. A local controller steers from the IMU and estimates displacement from the joints. The head camera records the trial. There is no marker, cloud call, Codex login, table setup or Dex3 requirement for these tests.

| Operator choice | Target | Example from one disconnected simulation |
|---|---|---|
| [`turn180`](output/g1-routes/turn180/replay.html) | Turn left in place by 180° | 178.4° settled, 1.5 cm from start |
| [`turn360`](output/g1-routes/turn360/replay.html) | One complete left turn in place | 360.2° settled, 0.7 cm from start |
| [`side`](output/g1-routes/side/replay.html) | Face forward throughout. Go left 1 m, right 2 m, left 1 m | 1.020 m left, 2.054 m right, 1.025 m left. Ended 9.1 cm from start |
| [`circle`](output/g1-routes/circle/replay.html) | Walk forward around one left circle of radius 0.75 m | 3/3 ordered checkpoints, 2.7 cm radial RMS error, 1.4 cm from start |

Open a downloaded replay in a browser. Each linked example uses the pinned ONNX policies with MuJoCo 3.2.6 on Mac. The circle timing was adjusted using an earlier simulation. The numbers use simulated foot positions and are **unverified on hardware**. See [the operator guide](monday/TASKS.md) for the short checks, course limits, scoring and stop procedure.

## Start on Linux

From a fresh checkout, run the following commands. If already on the branch, just run the last line.

```sh
git clone --single-branch --branch physical_benchmark https://github.com/suljmlb/codex_mcp_unitree.git
cd codex_mcp_unitree
sh monday.sh
```

**Using the prepared USB drive?** Open a terminal next to `START-HERE.txt` and run `sh monday.sh` there instead. It creates a private working copy. Use one working folder throughout the session. To use the Git checkout with the USB cache, link the drive's `G1-Image` into the repository root as described in [the handoff](HANDOFF.md#choose-one-working-folder).

Opening the menu checks the computer. It sends no images or commands. Python 3.9+ starts the menu. The bundled Linux camera wheels on the USB cover CPython 3.10–3.12. For this controller use an x86-64 Linux computer with an NVIDIA GPU, driver, local Docker Engine and NVIDIA Container Toolkit. Allow about 50 GB on Docker's disk. [NVIDIA setup](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/docs/source/references/decoupled_wbc.md)

| Menu | First use |
|---|---|
| `L → 1` | Prepare the reviewed controller build and test dependencies with robot networking disabled. |
| **b → 1** after **L → 1** | Rehearse all turning, sideways and circle courses, then use **b → 3** for replays. |
| **b → 2**, then operator **`routes`** after **`check`** | Monitor and record supervised real courses. Follow section A2 in the operator guide. |
| `L → 2`, `L → 3` | Sign in to Codex on a trusted laptop, then add missing camera packages. Codex requests need internet. |
| **m → 6 → c** after **L → 1** and **L → 2** | Start a live Codex agent in a new simulated scene with the episode monitor. Requires graphics through Docker (EGL), internet and permission to send simulated images. No robot connection. |
| **L → 9** after **L → 1** | Rehearse the complete red can path in MuJoCo with fixed image selections and robot networking disabled. Expect `PASS IN SIMULATION`. It can take a minute. |
| **m → 4 → c** after **L → 1** and **L → 2** | With permission, have live Codex choose two image points over MCP from the included simulated head photo. A proposal runs the same isolated physics test. HOLD skips it. No real camera or robot required. |
| `m → 1` | Verify MCP with a synthetic image. The USB has the private x86-64 Linux Python runtime. A Git-only copy can download it with permission. |
| `2`, then `4` | Open a synthetic replay. Select a current frame and a local color check to stay offline. |
| `a → 3` | Rehearse both command paths with synthetic readings. |
| `1`, then `t` | Choose the actual head feed with the lab and test continuity. |
| `m → 2 → c` | Test live Codex through MCP with one approved photo. Only observation tools are exposed. |
| **Operator `check → park → live`, then `m → 5 → c`** | One supervised physical RGB episode after commissioning. Read [the operator procedure](monday/TASKS.md) first. Clear the table from the arm sweep before parking. |
| **6 → 6**, then **9** | Score an ended physical episode by ID from independent observation. |
| `3`, `a → 5`, `5` | Test recognition, check the separate walking marker and score measured walking. |

The **measured comparison** is still available via operator `plan → dry → mcp` and **m → 3**. Its fixture, optional positioning guide and [earlier simulation video](output/g1-can/transfer.mp4) apply only to that comparison. **L → 9** and **m → 4** exercise that planner. Keep these results separate from live episodes.

**Physical validation is outstanding.** The controller can change robot mode and move fingers on startup. A trained operator must review the controller changes, verify in isolated simulation, provide physical support and independently test stopping before any real trial. Read [the operator guide](monday/TASKS.md) before using the physical panels. Closing the camera menu cannot stop the G1.

## Repository map

| Path | Purpose |
|---|---|
| [HANDOFF.md](HANDOFF.md) | Standalone Linux agent briefing and test plan. |
| [monday/](monday/) | Active launcher, head RGB inputs, decision logic, controller preparation, command guard, measurements and offline tests. |
| [live_rgb.py](src/unitree_g1_mcp/live_rgb.py) · [live_control.py](monday/live_control.py) · [live_motion.py](monday/live_motion.py) | Live MCP tools, operator supervision and individual hand movements. |
| [live_launcher.py](monday/live_launcher.py) · [episode_log.py](monday/episode_log.py) · [episode.html](monday/episode.html) | Local monitor, recordings and offline playback. |
| [physical.py](src/unitree_g1_mcp/physical.py) · [mcp_agent.py](monday/mcp_agent.py) · [mcp_link.py](monday/mcp_link.py) | Physical MCP tool definitions, live Codex launcher and one-use operator connection. The standard simulator entry point is unchanged. |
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
