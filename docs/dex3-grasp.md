# Dex3 grasp-only benchmark

The first live [bottle-transfer pilot](dex3-bottle-study.md) knocked the bottle over while approaching it. The agent never sent a finger command. This benchmark isolates its choice of a single right-hand grasp.

## Standing head-only pilot (S1)

Review the [S0 simulation](dex3-s0.md) first. This pilot uses the separate `dex3-standing-head-grasp-v1-illustrated` profile.

In a normal macOS Terminal, run the following from this checkout. This uses the signed-in Codex account and sends simulated sensor readings, RGB and unloaded example poses to the model.

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
.venv/bin/python scripts/dex3_batch.py --whole-body --grasp-only --pilot
```

Open the private observer link printed in Terminal to watch. The robot actively balances with gravity and contact while GPT-6.3 Astra examines the current head image, noisy encoders and fixed seven-angle examples. The examples illustrate the hand in isolation. The high-effort session has a 180-second wall-clock budget plus simulator startup and finalization. One accepted right-hand command starts the test. It ends automatically without a Done call.

- **PASS** means the bottle stayed at least 5 cm above its starting height with at least one right digit touching throughout the three-second hold.
- **FAIL** means the lift and hold ran to completion and at least one sample missed the criteria.
- **Incomplete** means the test did not reach the end of the hold. Check the separate CLI status, camera checks, command count, simulator fault and recording fields. An interrupted test has a blank score in the CSV.

The printed pilot folder contains the protocol, summary CSV and pilot checks. The episode folder contains a motion video under `recordings/`, `metrics.json` and `grasp-trace.json` with the commanded degrees, starting and dispatch position hashes, elapsed policy steps, right-digit contact count at dispatch and all hold samples. The score and contact readings stay private.

## Controls and scoring

The simulator reaches the pre-grasp pose using the normal arm controller before exposing the first observation. Setup rejects an already touching right finger, an attempted approach that moves the bottle by more than 1 mm, or a tilted or misaligned start. The object remains free. There is no artificial attachment.

The pose can drift while the planner is thinking. The controller and renderer advance continuously. Dispatch requires a fresh head frame and rechecks measured movement, visual change and the observation ID. Only get_task, observe, view_camera, set_hand and stop are exposed. A fresh observation ID remains valid for 30 seconds. The agent cannot walk, move the wrist, choose the lift or issue a second hand target.

The simulator interpolates the chosen finger targets and commands the right wrist 8 cm upward. After that movement ends, the private evaluator measures bottle height change and right-finger contact at 50 Hz for 151 samples including both endpoints. A slip, even at a single sample, fails the hold. The criterion does not require an upright final bottle or release.

In [12 scripted MuJoCo checks](../runs/dex3-grasp-validation-20261222/grasp-controls.csv), the reference wrap held in all six starts, with minimum lifts from 6.89 to 7.32 cm. The fully open control failed on every start. The recorded initial positions were identical within each pair. These measurements validate the fixture and scoring. The live model must still choose its own grip.

## Later comparison

The separate `--whole-body --grasp-only --live` mode uses the five hand interfaces on five matched seeds, with rotated order and a new isolated session each time. Pilot seed 519101 is excluded from the comparison seeds 519102–519106. The bottle position and approach stay fixed while the simulator varies bottle properties, optics and sensor noise. The pilot command above never starts the batch. Omitting `--grasp-only` selects standing pick and place. Omitting `--whole-body` selects the historical three-camera profile, which freezes the grasp fixture during deliberation. Keep historical runs separate.
