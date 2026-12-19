# Developer verification • 19 December 2026

Apple silicon Mac, Python 3.11.17, official MCP Python SDK 1.30.0 from `uv.lock`, Codex CLI 0.178.0-alpha.5. The reference revisions are listed in the [README](../README.md). No source changes were made in either reference checkout. All runs used separate storage. No external model turn, hardware command or global MCP registration was used.

## Reproduce

Run from the checkout after `uv sync --locked`. The first commands work offline. The simulator tests require the private reference dependencies, CGL and loopback access. The Codex checks also need the installed CLI.

```sh
.venv/bin/pytest -q
.venv/bin/ruff check
.venv/bin/ruff format --check
.venv/bin/python scripts/probe_skydive.py
.venv/bin/python scripts/smoke.py
.venv/bin/python scripts/codex_check.py --cards
.venv/bin/python scripts/codex_check.py
.venv/bin/python scripts/verify_input.py
```

The probe is the handoff diagnostic with formatting changes. It launches a dedicated stock Skydive process and checks its random marker before acting. The other live tests start guarded simulators. The Codex tests use disposable profiles. For each card check, inspect the three JPEGs in the printed directory before reading its `expected` file. Regenerate the guide and schemas with `.venv/bin/python scripts/reference.py` after changing tools.

## Observed results

| Check | Result |
| --- | --- |
| Reference | All 53 Skydive tests passed. The stock HTTP probe saw 29 joints, three JPEGs, changed grip, History, MP4 header and a failed declaration. |
| Offline contracts and stdio | 77 tests passed. These include tool schemas and guide drift, strict inputs, canaries, history pagination, image metadata removal, mismatched episodes, clock and sequence changes, stale and corrupt frames, competing writers, dropped acknowledgements, cancellation, Stop, failed audit, saving errors, terminal behavior, malformed input, EOF, missing simulator and sensor-only denial. Ruff checks passed. |
| Official SDK over stdio | 13 tools discovered. Verified observer read and Stop, unauthorized HTTP denial, stale ID rejection after Stop, renderer wake-up after idle, both arms and frames, a signed wrist jog, grip, backward walk, left turn, neutral, interruption, continued balance, History, negative Done and terminal lockout. Decoded all 106 MP4 frames at 960 × 360 on the final run. A separate untouched episode reused the port, rejected the old token, failed Done and had an empty recording. |
| Installed Codex app-server | A temporary thread listed all 13 tools and invoked them through the installed MCP client. Verified get_task, observe, left close and open, History lookup and photos, Done and saved clip. Gap went 95 → 6 → 95 mm, confirmed independently through the observer state. The head view showed both hands and the counter. The left wrist showed the mat and the closing fingers. The right wrist showed the bottle. Random test cards read 6810, 4073, 6113 in camera order and matched the held-back answers. |
| Codex model input | A local test double requested observe through Codex CLI. Three labeled `input_image` blocks reached the next request. Visual inspection read 7603, 3134, 4048 in camera order before checking the private answers. A separate synthetic check found that noninteractive exec could not approve grip. The control launcher therefore uses the interactive TUI. The scoped named MCP list resolved to just this server. |
| Positive developer regression | A separate, one-off known bottle-transfer sequence used only MCP actions and sensor returns. The independent scorer accepted Done after eight movements. All 135 saved frames decoded. The sequence was supplied by the developer using prior reference knowledge. It is excluded from the repository, public guidance and catalog. |

The client tests drove the installed software with developer calls and a local test double. No autonomous signed-in model run or human approval flow was exercised. The observer was checked over HTTP. A human browser session was not used to assess its layout. The dial and drawer tasks have no end-to-end success claim. No novel environment, OS-level isolation test or physical robot was evaluated. Keep the private recordings and transcripts outside any acting session.
