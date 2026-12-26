# Unitree G1 · physical benchmarks

**Linux Codex agent — [read HANDOFF.md first](HANDOFF.md).** It contains the goals, setup choices, commands, control paths, limits and trial record for Monday, 28 December 2026. Start with the disconnected checks. The trained operator controls hardware startup, movement approvals and recovery.

[Print the scorecard](output/pdf/G1-Monday-Checklist.pdf) · [Print the green A4 sheet at 100%](monday/G1-Green-A4.pdf) · [Operator procedure](monday/TASKS.md) · [Camera options](monday/README.md)

## What we are testing

1. **Whole-body controller quality.** Measure balance, responsiveness, heading drift, straight-line travel and stopping. Compare requests with the controller's response and independently measured results.
2. **Live Codex control from head RGB.** Test recognition, the choice to act or hold, and a supervised stationary pick-and-place. The original simulation uses a bottle. Monday's rig uses an empty red Coca-Cola can and a green A4 sheet. A different object requires new vision checks and calibration.

**The primary route needs no arm or finger demonstration.** Codex sees one head photo and selects the can and a landing point over MCP. The laptop fits the A4 rectangle, estimates the can position and solves the arm motion for a predefined Dex3 side grasp. It checks each candidate in MuJoCo, including an empty run and six loaded variants, before offering a physical rehearsal. A separate live Codex request can then ask for one verified transfer or hold. A trained operator approves movement and release. A fresh head photo and independent scoring complete the trial.

The local task program streams targets to NVIDIA Decoupled WBC (`gear_wbc`, called SONIC-Gear here). Its Balance and Walk models handle the lower body. The upper-body controller follows the generated targets. Unitree SDK2 carries commands over the wired link. The separate walking experiment and older classifier are under **a**.

[Watch the simulated transfer](output/g1-can/transfer.mp4) · [View the measured result](output/g1-can/report.json) · [Print the optional can guide](monday/G1-Can-Guide.pdf)

In a held-out simulated scene the can lifted **54 mm**, landed **38 mm inside the green area** and stayed upright with the hand clear for three seconds. The side view is for evaluation only. Real G1 performance is unverified.

[![Simulated G1 lifting the red can using a head RGB plan](output/g1-can/lift.jpg)](output/g1-can/transfer.mp4)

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
| `L → 2`, `L → 3` | Sign in to Codex on a trusted laptop, then add missing camera packages. Codex requests need internet. |
| **L → 9** after **L → 1** | Rehearse the complete red can path in MuJoCo with fixed image selections and robot networking disabled. Expect `PASS IN SIMULATION`. It can take a minute. |
| **m → 4 → c** after **L → 1** and **L → 2** | With permission, have live Codex choose two image points over MCP from the included simulated head photo. A proposal runs the same isolated physics test. HOLD skips it. No real camera or robot required. |
| `m → 1` | Verify MCP with a synthetic image. The USB has the private x86-64 Linux Python runtime. A Git-only copy can download it with permission. |
| `2`, then `4` | Open a synthetic replay. Select a current frame and a local color check to stay offline. |
| `a → 3` | Rehearse both command paths with synthetic readings. |
| `1`, then `t` | Choose the actual head feed with the lab and test continuity. |
| `m → 2 → c` | Test live Codex through MCP with one approved photo. Only observation tools are exposed. |
| Operator `plan`, then `m → 3 → c` | After commissioning, `check`, `park` and measuring the setup, request one plan from live Codex. Requires both Dex3 hands and the [operator procedure](monday/TASKS.md). |
| Operator `mcp`, then `m → 3 → c` | After a verified real empty sweep, request a separate supervised transfer using a fresh head photo. |
| `3`, `a → 5`, `a → 6` | Score five object positions and check the walking and table layouts. |
| `5`, `6`, `9` | Record measured walk and placement outcomes, then view scores. Use `6 → 5` for a placement linked to its MCP request ID. |

**Physical validation is outstanding.** The controller can change robot mode and move fingers on startup. A trained operator must review the controller changes, verify in isolated simulation, provide physical support and independently test stopping before any real trial. Read [the operator guide](monday/TASKS.md) before using the physical panels. Closing the camera menu cannot stop the G1.

## Repository map

| Path | Purpose |
|---|---|
| [HANDOFF.md](HANDOFF.md) | Standalone Linux agent briefing and test plan. |
| [monday/](monday/) | Active launcher, head RGB inputs, decision logic, controller preparation, command guard, measurements and offline tests. |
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
