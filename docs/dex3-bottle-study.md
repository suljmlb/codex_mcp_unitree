# Dex3 bottle transfer experiments

22 December 2026 · Unitree G1 in MuJoCo · Right hand · SONIC-Gear

## Live pilot update

The separate illustrated pilot on seed 41922031 ran in an isolated local CLI from Terminal. The bottle tipped during movement 7. The agent reached its 660-second limit after 68 motions without a set_hand call. It scored no pass. The new [grasp-only benchmark](dex3-grasp.md) controls the approach so the model can focus on finger targets.

## What ran

The measured trials use a fixed sequence of simulated commands. The five hand interfaces have been implemented, exercised over MCP with test readings and checked with real simulated hand dynamics. **Zero of the 25 live Codex comparison trials started.** The work session denied loopback binding and creation of the isolated macOS process before the planner could log in. We cannot estimate the effect of pictures, prompts or a model's choice of actions from these runs.

The clearest result concerns placement. In ten aligned trials, commanding the index finger open while curling the thumb and middle finger produced nine upright releases with the full bottle base on the mat after increasing the walking distances. The same sequence produced zero in ten random layouts. A fixed transfer depends heavily on the initial alignment.

[Replay of seed 1614](../runs/dex3-bottle-20261222-longer/dex3-bottle-1614.mp4) · [Combined measurements](../runs/dex3-bottle-20261222-study/dex3-bottle-results.csv)

The replay is an external reconstruction of a successful run. Its cameras track the scene from outside the robot. The meshes use simulated transforms from a deterministic rerun, checked against every logged bottle position, vertical orientation component and right finger reading. The overlay uses private simulator measurements. The live planner would see only the head and wrist RGB cameras and sensor readings.

## Grasp controls

All poses in this report use degrees in the order thumb 0, 1, 2, index 0, 1, middle 0, 1. The right-hand wrap was tuned on development seed 4. The hand held the bottle at least 7.39 cm above its starting height through the three-second test. The bottle passed the standard mat check after release, with 12.2 mm of base overhang. This trial was excluded from the comparisons.

| Test on five aligned seeds | Right-hand targets | Held 3 s | Mat check | Full base |
|---|---|---:|---:|---:|
| Full wrap | 0, −33, −63, 10, 87, 10, 87 | 5 | 2 | 1 |
| Thumb commanded open | 0, 0, 0, 10, 87, 10, 87 | 0 | 0 | 0 |
| Index commanded open | 0, −33, −63, 0, 0, 10, 87 | 5 | 5 | 1 |
| Middle commanded open | 0, −33, −63, 10, 87, 0, 0 | 5 | 1 | 1 |
| Half closure | 0, −16.5, −31.5, 5, 43.5, 5, 43.5 | 0 | 0 | 0 |

All five interfaces could express the full wrap. For each of seeds 611–615, the five encodings produced identical saved traces. Each trace contains the bottle position, vertical orientation component, number of contacting digits and seven measured finger angles at 50 Hz. Those repeats establish that the interfaces can deliver an equivalent command. They count as five layouts. Another five unmodified random layouts, seeds 7911–7915, gave two holds, one mat check and zero full placements with the wrap.

## Paired follow-up

The first follow-up repeated each grasp on ten fresh aligned seeds and ten fresh random seeds. After observing that the bottle landed short on both axes, we changed two walking commands from 17 cm left and 10 cm forward to 22 cm left and 14 cm forward. The longer step comparison reused these layouts, so it measures sensitivity to the adjustment on known scenes.

| Layouts | Walking distances, left / forward | Grasp | Held 3 s | Mat check | Full base |
|---|---|---|---:|---:|---:|
| Aligned | 17 / 10 cm | Full wrap | 10 | 4 | 0 |
| Aligned | 17 / 10 cm | Index open | 10 | 9 | 0 |
| Aligned | 22 / 14 cm | Full wrap | 10 | 5 | 4 |
| Aligned | 22 / 14 cm | Index open | 10 | 9 | 9 |
| Random | 17 / 10 cm | Full wrap | 3 | 1 | 0 |
| Random | 17 / 10 cm | Index open | 2 | 2 | 1 |
| Random | 22 / 14 cm | Full wrap | 3 | 0 | 0 |
| Random | 22 / 14 cm | Index open | 2 | 0 | 0 |

An open target still allows incidental contact. In five of the ten aligned index-open holds, all three digits touched throughout. On seed 1617 the longer index-open trial finished upright with about 40 mm of margin, but contact with the robot prevented a valid release. Tracking the release separately from the lift and base position matters.

## Closest available command

For each interface we asked what single command comes closest to the index-open target above. We minimized the sum of squared differences in the seven joint angles, weighting them equally. Each run used the longer steps on the same ten aligned seeds. Both poses and transfer were selected after earlier trials. This is an exploratory test of the available controls.

| Interface | Closest command | RMS angle error | Held 3 s | Mat check | Full base |
|---|---|---:|---:|---:|---:|
| Seven absolute angles | Exact target | 0° | 10 | 9 | 9 |
| Three named poses | Partial | 27.0° | 0 | 0 | 0 |
| Seven angles with illustrated examples | Exact target | 0° | 10 | 9 | 9 |
| Pose with per-joint edits up to ±20° | Partial with six edits | 13.3° | 10 | 3 | 3 |
| Three coordinated controls | Thumb 1, both bases 0.5, both tips 0.5 | 23.4° | 10 | 0 | 0 |

The editable command produced **0, −33, −51.5, 0, 23.5, 10, 63.5**. The three coordinated controls produced **0, −33, −63, 5, 43.5, 5, 43.5**. Their ten releases all had mat support and tilt below the evaluator threshold, but the robot was still touching the bottle. For the named poses, the closest numerical choice was the half-closed pose that had already failed the lift. A different choice, the full wrap, is available to all five interfaces and achieved full placement in four of the same ten layouts with the same steps.

**Interpretation.** The distance between joint angles is a poor way to choose a grasp here. These counts describe specific commands. A planner can pick a different pose, reposition the wrist, retract after release or try again. The two exact-angle conditions replay identical commands, so this study cannot tell us whether pictures help. The results also depend on the three reference poses we chose. Adding an index-open pose would let every named-pose trial request it directly. Test that change separately after the original comparison.

## Protocol and limitations

- The 181 executions include one development run, 50 initial checks, 40 follow-up runs, 40 longer transfers and 50 closest-command tests. They represent 31 seeds and 141 distinct recorded traces. Repetitions share layouts and deterministic controls. Treat the small counts as descriptive.
- Development used access to scene geometry. Aligned trials fixed the initial robot and mat positions and applied bottle offsets of (0, 0), (−6, 0), (+6, 0), (0, −8) and (0, +8) mm. Seeds 611–615 used one draw per offset, then 1611–1620 used two. Bottle dimensions, mass, friction and sensor noise varied by seed. Random trials used the unmodified scene generator, with 8911–8920 for the paired comparisons.
- The in-process test fixture used MuJoCo and the two actual SONIC-Gear ONNX policies. It serialized the same control packets as the worker. The script executed 13 commands, with the lift followed by a three-second pause and the final opening followed by one second to settle. The script never used evaluation measurements to choose its next command. It did not use vision, language inference or online recovery.
- **Held 3 s** requires a lift of at least 5 cm and right-digit contact at all 151 samples including endpoints. **Mat check** requires bottle-barrel contact with the mat, an upright axis cosine above 0.985 and no robot contact. **Full base** also requires nonnegative edge clearance of the estimated circular footprint. These are final physical checks. Only a live trial can earn an official pass by submitting Done.
- The fixed script continued through 45 approach tracking errors, all on command 6. Every such error came before the hand closed. No simulation warnings occurred. Excluding the two affected aligned seeds in the longer-step comparison leaves 7/8 full placements for the index-open command and 3/8 for the wrap.
- The test covers one simulated right hand. Finger servos, camera placement and contact behavior require separate hardware validation. No physical commands were sent.

## Reproduce the controls

Run from the repository root. Each destination must be fresh. The acquisition programs retain a protocol, a summary CSV, command and outcome JSON files, 50 Hz traces and per-case logs in the chosen private run directory.

```sh
scripts/runtime scripts/dex3_controls.py --out runs/dex3-repeat-controls
scripts/runtime scripts/dex3_followup.py --out runs/dex3-repeat-followup
scripts/runtime scripts/dex3_followup.py --longer --out runs/dex3-repeat-longer
scripts/runtime scripts/dex3_followup.py --projection --out runs/dex3-repeat-projection
```

The original four private directories end with [controls](../runs/dex3-bottle-20261222-controls/summary.csv), [followup](../runs/dex3-bottle-20261222-followup/summary.csv), [longer](../runs/dex3-bottle-20261222-longer/summary.csv) and [projection](../runs/dex3-bottle-20261222-projection/summary.csv). They stay local and are excluded from Git.

## Run the outstanding live study

Use a normal macOS terminal with the simulator's desktop rendering, loopback access, the macOS sandbox and the signed-in Codex CLI. The check tests the isolated login and local socket. Both the pilot and the batch repeat those checks before using account quota and sending simulated RGB, hand references, task text and measured state to Codex.

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
.venv/bin/python scripts/dex3_batch.py --check
```

For one isolated pilot, use the following command. It runs the illustrated absolute-angle interface on a separate layout and stops after one attempt. Open the private observer link locally to watch the robot or interrupt a movement. Keep the terminal open for up to 11 minutes of planner time plus startup and recording finalization.

```sh
.venv/bin/python scripts/dex3_batch.py --pilot
```

The pilot writes `pilot-checks.json` and `summary.csv` in the printed pilot directory. Inspect the model settings, matching transcript, three reference poses, three cameras, both hands’ encoders, number of completed hand commands and saved video. These checks describe what the bridge delivered and recorded. A missing command can also mean the planner never reached the grasp. The bottle task is scored separately.

To start the full 25-trial study separately, run the following command.

```sh
.venv/bin/python scripts/dex3_batch.py --live
```

The [batch runner](../scripts/dex3_batch.py) rotates the order of the five interfaces across five fresh randomized layouts. Each trial has a new simulator and isolated CLI session, GPT-6.3 Astra at high reasoning effort, up to 100 motions and 660 wall seconds. The maximum planner time is 4 hours 35 minutes, plus setup and finalization. No experience or action captions are enabled. The agent receives three RGB views, body and finger encoders, estimated odometry and movement receipts. Scores, seeds and previous results stay private.

The plain absolute condition receives joint order and limits. The four others also receive the same three unloaded reference images and numbers. Compare plain and illustrated absolute control for the effect of the combined examples. Compare the other four against each other with the examples fixed. Separating the images from the numbers requires an additional numbers-only condition.

The runner writes a private protocol and appends completed measurements to a summary CSV. Examine the pass recorded at Done separately from CLI timeout and inspect any missing declarations. A CLI failure, simulator fault or unverified model settings interrupts the batch. The separate pilot is excluded from this comparison.
