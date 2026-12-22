# Unitree G1 MCP · Handoff summary

**Historical v0.2 summary.** For the current project, read the [v0.4 developer handoff](unitree-g1-mcp-handoff-2026-12-22.md).

19 December 2026 · Simulation v0.2.0 · Original tested revision `ccaba1f` on `main`

The project lives at `/Users/sul_jmlb/Desktop/codex_mcp_unitree` on this Mac.

**Codex has completed bottle transfer, dial rotation and drawer storage in simulation.** The project tests whether a language model can operate a humanoid using information an onboard system could supply. All trials so far took place in one simulated kitchen. There is no hardware adapter or measured real-world success rate.

Keep this brief, the [engineering handoff](unitree-g1-mcp-handoff-2026-12-19.md), the observer and the run archives outside the acting Codex session. They contain past results and private evaluation details.

## How the robot works

1. **Codex plans.** It sees synchronized RGB images from the head and both wrists, 29 joint angles, estimated jaw openings and drifting odometry. It chooses a small movement, studies the new views and decides whether to continue or recover.
2. **The MCP bridge checks each command.** Its 13 tools cover observation, history, movement, interruption and completion. A movement requires a fresh, single-use observation ID. A receipt says whether the command ran. To verify a grasp, Codex has to see the object rise with the hand.
3. **System 0 executes.** A separate process receives commands and 68 encoder and inertial measurements. SONIC-Gear Balance and Walk run at 50 Hz for the legs and waist. Inverse kinematics produces arm targets. The [arm drives](boundary.md#arm-motor-feedback) close the feedback loop at 500 Hz using local noisy encoder samples, which reach System 0 one tick later. Gripper control is separate.
4. **The simulator evaluates privately.** In v0.1 the controller still used privileged state. In v0.2 neither Codex nor System 0 receives depth, exact object locations, true robot pose, contact flags or scores. The simulator uses ground truth for physics, rendering and scoring. Sensor noise and timing remain engineering assumptions.

## What changed in practice

The [editable guides](../src/unitree_g1_mcp/guidelines/) carry lessons across trials. Codex receives shared recovery rules and one task file through `get_task`. Each new trial starts with fresh context. Within a trial, Codex can consult earlier tool replies or retrieve sensor checkpoints through `search_history` and `inspect_history`.

| Task | Evidence and lesson |
| --- | --- |
| Bottle transfer | Check alignment with the unused wrist, shorten the final reach and separate the test lift from the transport lift. On Bottle 1, peak clearance increased from 2.6 to 5.1 cm. It stayed upright, partly over the mat edge. The simulator accepted it. Codex withheld `done`. |
| Dial rotation | Use small adjustments and withdraw without disturbing the pointer. Dial 2 reached 45.04° with one open fingertip and stayed there after withdrawal. |
| Drawer storage | Release the handle before transferring the tin. Retract both arms before walking. Drawer 2 recovered from a miss, retrieved earlier images of the handle, re-grasped it and closed the drawer in 59 of 60 moves. A finger still brushed the handle during a step. |

## New navigation benchmark

[Navigation](../README.md#bottle-navigation) requires carrying a bottle across the aisle to a green A4 sheet on a counter. The paper starts outside the initial view and changes position each episode. This task has its own carrying guide. The bottle must finish upright, released and stationary with its whole base on the paper. A fixed physics replay passed. Blind navigation performance remains unmeasured.

## How to interpret the results

The first blind batch passed 0/15. Five later attempts timed out during reported connectivity trouble. On [retrying those five layouts](../runs/retry-20261219-660s/report.md), three passed. After revising the guides, [both remaining layouts](../runs/clearance-20261219-660s/report.md) passed their final-state checks, but only Drawer 2 also met the benchmark requirement for a `done` claim. The retries reused selected layouts across revisions. In the [three subsequent Astra high trials](../runs/astra-high-20261219-660s/report.md), dial and drawer passed with a claim. Bottle transfer passed the blue-mat check with only partial overlap. Codex withheld its claim.

All four tasks allow 100 movements and 11 minutes per automatic trial. Failed admitted movements count. Observations, rejected requests, `stop` and `done` are free. The latest local verification passed 96 project tests, 30 sensor and physics tests and the offline MCP smoke test.

## Where to continue

First decide whether the bottle must sit entirely on the mat. Align the written goal and private check, freeze the protocol and run unseen layouts. Record both claimed and final-state success, movement exhaustion, elapsed time, missed grasps and unintended contacts. Before physical trials, validate the assumed wrist cameras, gripper feedback, timing and independent safety controls on the intended hardware.

[Run instructions](../README.md) · [Architecture and implementation](unitree-g1-mcp-handoff-2026-12-19.md#2-who-decides-what) · [Trial data and replays](unitree-g1-mcp-handoff-2026-12-19.md#7-evaluation-and-evidence) · [Information boundary](boundary.md)
