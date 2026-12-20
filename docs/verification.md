# Verification

## v0.3 cross-episode memory · 20 December 2026

The suite passed 102 project tests, 30 sensor and physics tests and the local SDK smoke test. An additional SDK session read the selected excerpt through the isolated relay. Its 33 JPEGs matched the original public audit byte for byte. The first live reading still had all 100 movements available. Tests also cover missing evidence, malformed commands, task mismatches, stale IDs and exporting from an assisted session without including inherited observations.

Four fresh GPT-6.3 Astra sessions used high reasoning effort, 100 movements and 660 seconds each. The operator repeated one Bottle 3 layout. The initial recorded poses matched exactly. The agent received the same task and operating guidelines in all four runs. Trials 2 and 4 also read moves 72–78 from an earlier attempt. Their audits show all 11 historical observations before the first live view. The two controls had the usual 13 tools. System 0 received no memory.

| Trial | Excerpt | Movements | Result |
| --- | --- | ---: | --- |
| 1 | No | 100 | Passed after a second grasp |
| 2 | Yes | 99 | Passed after a second grasp |
| 3 | No | 92 | Timed out while still holding the bottle off the mat |
| 4 | Yes | 91 | Passed near the edge after steadying the bottle |

The transfer benchmark requires an accepted Done claim, contact with the mat, an upright bottle and no robot contact. Trial 4 would fail a stricter test requiring the entire base on the mat. Under that definition, both groups achieved one success in two attempts. These trials establish delivery and illustrate the effect of the scoring rule. They cannot establish a reliable performance gain from memory.

## Historical v0.2 checks · 19 December 2026

### Navigation benchmark

The [navigation task](../README.md#bottle-navigation) passed an offline physics replay with a fixed sequence of commands on seed 7. The isolated controller lifted the bottle, turned until a camera had a clear view of the sheet, walked toward it, placed the bottle and withdrew. All six [private checks](../scripts/navigation.py) passed. This establishes feasibility for one layout. Blind Codex performance on navigation remains unmeasured.

The suite passed 96 project tests and 24 sensor and physics tests. Coverage includes 24 randomized sheet positions, early release, lost grip, edge overhang and placement without prior navigation. The SDK smoke test started an independent navigation simulator, turned without picking up the bottle and submitted an incorrect claim. The observer recorded the failed checks. The MCP withheld the verdict.

## Original live Codex attempt

These are historical checks from the original 180-second, 12-movement protocol. The current [live trial](../README.md#one-bounded-live-trial) allows 660 seconds and up to 100 movements for every task. See the [engineering handoff](unitree-g1-mcp-handoff-2026-12-19.md#7-evaluation-and-evidence) for subsequent blind trials on all three tasks.

A signed-in Codex CLI controlled one randomized bottle episode through the restricted MCP. The goal was to release the bottle upright on the blue mat. The acting session received no solution, coordinates, prior attempt or developer messages. It had 180 wall seconds, 12 simulated movements, and the normal Stop and Done operations. The same supervisory process owned the robot, video and private evaluator.

**The independent simulator checks passed.** At Done the bottle contacted the mat, was upright, and had no contact with the robot. Codex described uncertainty about the overlap with the mat near its edge. The check requires contact with the mat. It does not require the whole bottle footprint to fit inside it or test long-term stability.

| Observed evidence | Result |
| --- | --- |
| Control | 12 movements admitted, one failed arm movement, two stale requests refused before admission. Codex used Stop, new observations and History. The robot stayed upright. |
| Grip | Motor-derived gap started at 95 mm, measured 51 mm after closing and returned to 95 mm on release. |
| Evidence | 18 sets of three images delivered. All stored image hashes matched the public audit. All 190 frames of the 960 × 360 motion-only video decoded. |
| End | One Done at 130.6 simulated seconds. The public reply confirmed the end without the result. The operator's separate file recorded both checks passing. |
| Earlier startup problems | One CLI initialization failed before a turn. A signed-in session then stopped without reading sensors or moving because the bundled helper for discovering tools was blocked. Both issues were fixed and reproduced with synthetic data before the successful attempt. |

The live attempt used the normal sensor-only controller. After that run, the bridge gained an explicit remaining-movements counter and rejection code for a spent budget. The supervisor already enforced the 12-motion limit. The final SDK test exercised the new behavior. The interactive device-login flow was not run.

This was one successful live simulation task. At that stage the other two fixtures had physics and control checks only. No independently held-out room, physical G1, hardware controller or matched physical evaluation was involved. A macOS sandbox on the developer machine and an audit of the tool stream cannot certify what every part of a remote service or a privileged local operator could know.

## Original local regression tests

Apple silicon Mac, Python 3.11, MCP Python SDK 1.30.0 and installed Codex CLI 0.178.0-alpha.5. The reference checkout and runtime dependencies are in the [README](../README.md). The original simulator, harness and their Python environment were left unchanged.

| Check | Result |
| --- | --- |
| Contract and stdio tests | 79 passed. Includes hidden-state canaries, strict schemas, image sanitization, stale data, conflicting writers, version guard, run pin before first access, lost acknowledgments, cancellation, Stop, history, spent motion budget, recording failures and terminal behavior. |
| Controller and sensor tests | 11 passed. Verified a bare mechanism, network and file denial, sensor channel selection, quantization, delay and optical noise. Injecting invalid non-motor coordinates left the sensor packet unchanged. A delayed reply cannot be reused. |
| SONIC-Gear | On the synthetic sequence the new observation history and joint targets exactly matched the reference Balance and Walk implementation. A separate 570-packet replay produced byte-identical replies from the sandboxed and in-process controllers without any room loaded. |
| Simulated motion | All three fixtures initialized upright and each allowed a wrist jog. A requested 3 cm upward move raised the simulated grip centre by 3.12 cm in an independent test. After a requested 12 cm back and 15° left, the robot estimated about 13.2 cm back and 10.3° left. Those last numbers are odometry, not ground truth. It balanced through 10 more simulated seconds. |
| Python MCP SDK | Used the restricted Unix socket and 13 tools. Checked both arm frames, jog, grip from 95 to 6 to 95 mm, walk, turn, neutral, interrupt, history and a false Done. Decoded 106 frames. A fresh run on the same port rejected stale inputs and a zero-budget motion, then finalized an empty recording. |
| Installed Codex, synthetic only | The app-server listed all 13 tools. The offline CLI test checked helper discovery, an artificial grip command and three labeled image blocks at a local model test double. Visual readings of 1941, 5926 and 1225 matched the hidden head, left and right test cards. The test checks for unintended MCP tools, shell, raw image access, project paths and planted private strings. |
| Launch controls | The sandbox refused reads of project and run canaries and a direct connection to the simulator port. The control worker was independently denied an unrelated file, project source and loopback access. Blocked cache writes can produce local runtime warnings. The observer was exercised over HTTP. Browser layout was not evaluated. |

## Reproduce without an external model

Run from the checkout with the reference assets installed. The simulator and isolation checks require macOS, local sockets and permission to start sandboxed children. The Codex checks below use blank temporary profiles and synthetic images only.

```sh
uv sync --locked
.venv/bin/ruff check
.venv/bin/ruff format --check
.venv/bin/pytest -q
scripts/runtime -m pytest -c scripts/physics.ini -q -s --tb=short -p no:cacheprovider scripts/test_sensor_path.py
.venv/bin/python scripts/smoke.py
.venv/bin/python scripts/codex_check.py --cards
.venv/bin/python scripts/verify_input.py
```

For each synthetic image check, inspect the printed directory's three JPEGs before opening its expected file. Regenerate the public guide and schemas with `.venv/bin/python scripts/reference.py`.

The separate [live trial command](../README.md#one-bounded-live-trial) sends sensor data to Codex and uses account quota. It uses per-tool approval settings and temporary database and log directories for one invocation. [Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)
