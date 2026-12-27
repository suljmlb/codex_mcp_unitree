# Live Codex · stationary head RGB pick-and-place

**If either arm is unavailable, skip all physical controller startup, including walking.** If only a Dex3 hand is unavailable, skip physical manipulation. See [the single-arm guide](ONE_ARM.md) for native simulation **m → 7** on either side and **Lite → v** for a separate review of two saved head photos. Use the updated kit containing those options.

**Without Docker**, use [the native CPU guide](NATIVE.md). Run `sh monday.sh --native` for setup and isolated tests. Open `sh monday.sh --native menu`. **L** signs in directly. The numbered **L** instructions below apply only to Docker. For physical tests use the [native operator procedure](NATIVE.md#physical-operator-only) alongside [the shared checks](TASKS.md#operator-checks).

**Menu m.** Can one live Codex session find an empty red Coca-Cola can, lift it and place it upright on a green A4 sheet while the G1 stays in place? The challenge is to see the effect of each move and decide what to do next.

[Operator procedure, section B](TASKS.md#live-rgb) · [Camera choices](README.md) · [Separate SONIC-Gear courses](SONIC_GEAR.md)

## What the participant knows

- **Head RGB only for vision.** The agent receives the task, successive head JPEGs and action receipts. No depth, wrist view, detector coordinates, simulator state, saved scene, human steering or target pixels. Keep the layout private from the participant, including in its prompt.
- **No scene calibration.** Use one empty, dry, undented red can and one flat green A4 sheet. No table height, distances, camera calibration, page fitting, extra markers, positioning guide or exact print scale. Vary the locations and which side the can starts on between episodes. Both objects must be visible and within easy reach of the left hand. No one enters an active workspace.
- **A repeatable start, a new plan.** Begin every episode with both hands open and empty in tabletop neutral. The operator prepares that pose with the table clear. Codex chooses the reach, grip, lift, carry, lowering, release and withdrawal one step at a time. There is no saved object-to-target trajectory.
- **What is built in.** The harness provides an open-hand presentation, a can-specific grasp shape and bounded relative hand motions. The local solver uses robot geometry. SONIC-Gear uses joint and inertial feedback for balance and tracking. The operator still verifies the robot, hand calibration, effort limit and clearance. A single photo cannot establish reliable contact or support.

## Run from the kit

From the GitHub branch run `sh monday.sh --setup` once, then `sh monday.sh`. The setup includes **L → 1**, **m → 1** and the camera packages. After success, start at **L → 2** for the simulation. Return to the same main menu for each selection. The engineering agent helping with setup is separate from the Codex participant started by **m**.

| Stage | Action and expected evidence |
|---|---|
| Local check | **m → 1** checks MCP and compares a synthetic JPEG byte for byte. Replay must reject transfer. A Git-only checkout may offer a one-time runtime download. |
| Interactive simulation | Use **L** in the CPU menu or **L → 2** after Docker setup. **m → 6 → c** runs the live participant in a new MuJoCo scene with a browser monitor. Needs internet, sharing permission and OpenGL on CPU or EGL in Docker. This worker does not connect to the G1. |
| Camera only | With permission use **1**, then **t** to verify an unmirrored head feed. **m → 2 → c** checks one JPEG with observation tools only. Its separate left/right question does not constrain the live layout. |
| Physical episode | First follow [operator checks](TASKS.md#operator-checks) and [section B](TASKS.md#live-rgb). Requires a commissioned 29-joint G1 and both Dex3 hands. The operator performs `check → park` with both arm sweeps clear, secures the workspace for arranging the table, then uses `live`. **m → 5 → c** consents to local recording and up to 40 head images sent to Codex. |
| Review | Use **6 → 6** with the ended physical episode ID, then **9**. Independently verify lift, retention, supported release, entire base on green, hand clear and three seconds upright without a drop or assistance. Record interventions and incomplete attempts. |

**Operator supervision stays active.** Closing the fingers, the first lift and supported release each require a separate physical check and approval at the task panel. Use the independent physical stop and site procedure for danger. Enter in the active task panel or **Stop episode** requests a software abort. Closing a tab does nothing. A stopped hand may keep gripping. Never automatically release, return or retry.

## Trace a decision

1. `live_launcher.py` opens the browser and starts one Codex process via `mcp_agent.py`. The participant calls `get_task` and `observe` through `mcp_stdio.py` and `src/unitree_g1_mcp/live_rgb.py`.
2. The participant can request `present`, `nudge`, `grasp`, `release`, `finish` or `stop`. A nudge is a signed vector in robot-forward, left and up directions. Each tick is 5 mm, with at most eight ticks of vector length. Each movement consumes one fresh observation ID. An uncertain result ends the attempt.
3. `live_channel.py` connects the host to `live_sim.py` or the supervised `live_control.py`. `live_motion.py` solves a single move. The local task client and `task_guard.py` handle tracking while the controller maintains balance.
4. The browser shows the camera, the exact image sent to Codex, the agent's public cue, action, response and operator events. `episode_log.py` saves the timeline automatically in **`runs/episodes/<id>/`**. Open `replay.html` locally and keep its sibling files together. Use simulation ground truth only for analysis after the run.

**Separate comparison.** Skip **m → 3**, **m → 4**, **L → 9** and the measured station for this benchmark. A successful planned transfer there answers a different question. The standalone color tests and the five-photo classifier are also separate.
