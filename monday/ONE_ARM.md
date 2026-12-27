# If only one arm is available

**Do not start this project's physical controller with a missing, disabled, restrained or unverified arm.** This includes walking, the startup ramp and the neutral pose. The body controller expects all 29 joints. The physical tabletop test also requires two commissioned Dex3 hands. Startup and parking can move both sides before Codex takes its first action.

## Choose the usable side

Use the robot's own left and right, even when facing it. The operator selects one side for the whole simulated episode. A Dex3 is the hand at the wrist.

| What the lab reports | Usable side | Opposite part to remove in simulation |
|---|---|---|
| Left arm unavailable | `right` | `arm` |
| Right arm unavailable | `left` | `arm` |
| Left Dex3 only unavailable | `right` | `hand` |
| Right Dex3 only unavailable | `left` | `hand` |

If the lab is unsure, stay disconnected. These models represent absent parts. They cannot predict a seized joint or an attached, unpowered arm. A remaining shoulder and wrist still need active control when only the hand is absent.

## Rehearse the can task without the robot

Use this updated kit. Start in the folder containing `monday.sh` and run `sh monday.sh --check`. On x86-64 Linux with about 3 GB free and download approval, follow [NATIVE.md](NATIVE.md).

1. Run `sh monday.sh --native` for the CPU setup and seven standard, full-body course simulations. Review them with **b → 3** in `sh monday.sh --native menu`. Those courses provide no evidence about walking with a missing arm.
2. Use **m → 1** for the local MCP check. With permission and an OpenGL display, sign in using **L**. Select **m → 7**, enter the usable side and missing part from the table, and review the printed selection. Use **q** to cancel. Only with permission, **c** shares up to 40 rendered head images with a separate Codex session.
3. Each episode starts with open fingers in a new scene. Codex gets the active hand and fresh head RGB. Positive left always means robot-left. The other arm, if fitted, keeps its parked reference. No walking, measured transfer or side switch is available. **m → 6** still uses the intact model. **m → 5** is physical and inapplicable to any row above.
4. Keep the whole `runs/episodes/<id>/` directory, including interrupted attempts. Check `episode.json` for side and missing part, `replay.html` for the decisions and `score.json` for lift, support before opening, placement margin and time clear. Check that the can rose with the fingers, stayed upright, and remained fully on the sheet for three seconds after release. Record uncertainty and interventions separately.

The simulator removes the opposite shoulder branch (29 remaining motors) or only the Dex3 (36). It uses a proxy wrist inertia for a missing hand. Only the balance policy's fixed-width simulation input receives nominal values for missing joints. The physics model has no motors for them. These assumptions have no physical validation. A fixed software test is separate from a fresh participant episode.

## Collect evidence at the lab without motion commands

Run `sh monday.sh --lite`. Keep the controller closed. Obtain permission before recording or sharing. Use **2 → Enter → 9** to check replay locally, then **x**. If the lab can provide head RGB with the robot stationary and secured, use **1 → t** for continuity and **3 → 3** for the five can views. Use **p** for a separate visible placement judgement with permission.

For a completed, independently lab-operated recording, **v** compares two approved head JPEGs from the same attempt. Select one just before the apparent lift and one just after. Enter the observed arm and independent judgement. **s** keeps everything local. **c** sends both images for a separate Codex assessment. An uncertain view cannot establish a grasp. Use **6** to record the operator's actual transfer outcome separately. Do not initiate motion to obtain a pair. Keep observer scores under `runs/lite/` separate from Codex-controlled episodes.

If only a hand is missing, skip physical manipulation. Walking with hands disabled still requires both complete arms and independent lab approval of the exact configuration, firmware and control profile. The pinned real-mode waist pitch damping is negative. Never guess a replacement. If all hardware is restored, return to the [operator checks](TASKS.md#operator-checks) before considering any physical test.

## What passed on 27 December

These were fixed, disconnected MuJoCo checks on an Apple silicon Mac using the cached CPU dependencies. Each final test used a shorter carry than the intact benchmark. The initial approach touched the virtual table with a whole arm absent, and an early right-hand grip slipped. The final fixtures adjusted approach height and grip alignment while keeping the contact and slip checks unchanged. Live episodes receive no fixture moves.

| Usable arm | Missing part | Peak lift | Minimum final margin inside green |
|---|---|---:|---:|
| Left | Right arm | 35.2 mm | 9.8 mm |
| Right | Left arm | 35.2 mm | 25.5 mm |
| Left | Right hand | 35.2 mm | 10.7 mm |
| Right | Left hand | 34.9 mm | 32.9 mm |

All four final fixtures detected table support before opening and 155 consecutive upright, clear steps over 3.1 seconds. A separate local test checked the simulated head camera, presentation movement, stop and replay on all four layouts. No live participant, physical robot or lab camera took part. These cases test mechanics and software. They provide no estimate of the success rate on new scenes.
