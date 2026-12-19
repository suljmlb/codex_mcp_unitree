# Unitree G1 MCP • simulation v0.1

Control one free-standing simulated G1 from Codex. Skydive runs the existing SONIC-Gear Balance and Walk policies. The bridge gives Codex head and wrist RGB, joint angles, jaw gaps and estimated odometry. It accepts one bounded action at a time, then returns a receipt and a new set of views.

**Status** — Local development and simulator regression tests. The MCP filters what it sends to Codex. The control stack still uses simulated state internally, and a shared Mac cannot certify a blind trial. There is no hardware backend, physical command path or remote listener. See the [information boundary and transfer gaps](docs/boundary.md) before interpreting results.

## Run on this Mac

This checkout already has an isolated Python 3.11 environment. To install it again, run `uv sync --locked` from this folder. The simulator still needs the reference checkouts listed below.

In terminal one, start a private simulation.

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
./simulate
```

Wait for the private observer link. Open it yourself to watch the same robot, inspect History and interrupt motion with **Stop action** or Esc. Keep that link away from the actor. It grants access to the developer console, including privileged telemetry. The wrapper rejects browser writes except Stop. Recording starts automatically. Leave this terminal running.

In terminal two, choose one command. Both invoke your signed-in Codex CLI and may use account quota. Neither registers a permanent MCP server.

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
./pilot          # read-only camera and jaw check, then exits
./pilot --act    # fresh interactive Codex session, attempts the simulated task
```

You can run the read-only check first. Let it exit before starting control. The interactive session uses the usual Codex approvals. A long approval can expire a frame. Ask Codex to observe again if that happens. `codex exec` can reject actions requiring interactive approval, so control uses the TUI. The launcher runs in a new temporary directory, disables other named MCPs for the invocation, checks the resulting list and requests reduced host features. These are development precautions. A separate clean actor machine and denial tests are still needed for formal evaluation.

The default is `bottle`. For another run use `./simulate --scene dial` or `./simulate --scene drawer`. Use the same `--port 8772` option on both commands if 8771 is occupied. One simulator process owns one episode. `done` is terminal. To detach, exit the Codex session. To finish the run, press Control-C in the simulator terminal and wait for shutdown. Closing a tab or exiting Codex leaves the simulator and automatic recording active. Start both processes fresh for a new episode.

## Optional desktop connection

For a regular developer chat, choose **one** of the following alternatives to `./pilot`. Normal desktop sessions can have additional tools. Use a fresh chat and keep private files out of context.

* Use the STDIO entry in [codex.example.toml](docs/codex.example.toml) in the chosen trusted project. Remove just that section to detach. The command must be the absolute project interpreter path. Add `"--sensors-only"` to the arguments to remove all eight mutating tools.
* For a persistent user-level registration, first check that `unitree-g1-sim` is unused. From this repository run the commands below.

```sh
codex mcp list
codex mcp add unitree-g1-sim -- "$PWD/.venv/bin/python" -m unitree_g1_mcp --sim-port 8771
codex mcp get unitree-g1-sim
```

Start a new chat and check `/mcp`. Only if you added that entry, remove it with `codex mcp remove unitree-g1-sim`. The scoped control launcher rejects a conflicting permanent registration. No configuration change is required to use the two-terminal path.

A useful first prompt in a disposable development chat follows.

> Use only Unitree G1 tools. Read get_task and observe. Describe each RGB view and both measured jaw gaps. If the left gripper is empty and clear, close it once, check the new gap and images, then reopen it. Search History for gripper and inspect the latest matching entry. Stop on missing feedback. Leave Done to me.

[Public agent guide](docs/agent.md) · [Generated MCP schemas](docs/tools.json) · [Verification record](docs/verification.md)

## How it works

```text
Codex  <-- stdio -->  MCP server in .venv
                         |  one local run, fixed HTTP routes
                         v
Operator browser --> supervised Skydive Deck --> SONIC-Gear, arm IK, Dex1, MuJoCo
                         |                    --> onboard RGB renderer
                         +--> private video, History and independent scorer
```

* [simulate](simulate) and [supervise.py](scripts/supervise.py) import the pinned simulator in its own environment and wrap its HTTP handler. There is no source patch, second physics loop or MCP model call. A stock unguarded Skydive port cannot be used accidentally. The supervisor binds IPv4 loopback, issues a new capability and accepts only one episode. It serializes admission with Stop, checks sequence, stop generation and a short expiry. The observer link is distinct from bridge authorization.
* [backend.py](src/unitree_g1_mcp/backend.py) pins the run descriptor on first use and takes a local exclusive file lock. No automatic launch, reset, redirect, proxy or POST retry. Tool discovery works while disconnected. The SDK server and supervisor share a host monotonic clock.
* [contracts.py](src/unitree_g1_mcp/contracts.py) defines the closed input schemas. [observations.py](src/unitree_g1_mcp/observations.py) builds sensor records from individual readings. [session.py](src/unitree_g1_mcp/session.py) owns freshness, cancellation, History and command receipts. [server.py](src/unitree_g1_mcp/server.py) emits compact JSON text, labels and native JPEG blocks.
* Private artifacts are under `runs/<run>/`, including motion-only MP4, History photos, result on Done and an exit summary on normal shutdown. `runs/audit/<session>/` contains the catalog, requests, rejected call events, dispatch and terminal records, responses, timestamps and the delivered JPEGs indexed by SHA-256. Rejected argument strings are deliberately omitted. The disconnect event associates the session with its run on normal exit. Keep all of `runs/` private. The files are ignored by Git.

## Recovery

| Symptom | What to do |
| --- | --- |
| `simulator_unavailable` | Check that **this** project's `./simulate` has printed the link and the port agrees. A stock console lacks the guard. |
| `busy` | Wait for the in-flight command or close a competing MCP client. Commands are never queued by the bridge. The observer Stop remains independent. |
| `stale_observation`, `camera_unavailable` | Inspect any returned receipt, then observe again. If a move already ran, assess its effect before deciding what to do. |
| `episode_changed`, `outcome_unknown`, `operator_required`, `stop_unconfirmed` | Stop from the observer if needed. Inspect the operator state, audit and result before ending the run. Do not repeat a possibly executed command. |
| `audit_unavailable`, `controller_unavailable`, `recording_unavailable` | Check disk access, simulator health and the encoder. Resolve the problem and start a fresh run. |
| `episode_ended` | Review History and private evidence. Only the operator can start another episode. |

## Reference dependencies

Validated on Apple silicon using Skydive `6e45d75e6b78ebba49f20f48c9bccdad07c5c7ae` and Astra robot harness `8f4aeb524c8587dc9e776c9f2bccc395dee2bf15`. Keep the supplied assets and symlinks intact. The wrapper uses these defaults, overridable by the operator.

| Variable | Default |
| --- | --- |
| `G1_CONSOLE` | `~/Desktop/unitree_skydive` |
| `G1_HARNESS` | `~/.codex/worktrees/g1-cross-episode/astra-robot-harness` |
| `G1_PYTHON` | `$G1_HARNESS/.venv-mac/bin/python` |
| `G1_THREE` | `~/Desktop/homebody-stanford/homebody/docs/scripts` |

The simulator needs CGL, the GEAR ONNX weights, the Mac scene and both kitchen asset directories. The project environment needs none of those to list tools or run offline tests. The editable install used by `uv sync` finds this project's `runs/` independently of the Codex working directory. For a wheel install pass `--run-root /absolute/path/to/runs` to the MCP process.
