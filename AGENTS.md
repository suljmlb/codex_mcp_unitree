# Linux lab agent · physical_benchmark

Read [HANDOFF.md](HANDOFF.md) first. You are helping the lab operator set up and diagnose two experiments. The benchmark participant is a **separate** Codex process launched by the menu. Keep your shell, setup notes, simulated ground truth and past trials out of its observations.

## Start disconnected

1. Use one working copy. In Git, confirm `git status -sb` shows `physical_benchmark` and record `git rev-parse HEAD`. If the USB launcher already printed a working folder, use that folder instead. Preserve any existing runs.
2. In the directory containing this file, run the commands below as a normal user. The subshell selects `monday/` in Git or stays in the extracted USB kit. The checks use local files, test sockets and synthetic inputs.

   ```sh
   sh monday.sh --check
   (if [ -f monday/laptop.py ]; then cd monday || exit 1; fi
    python3 -B g1.py doctor && python3 -B -m unittest -q)
   ```

3. Read the printed warnings even if the command succeeded. Report the active folder, missing laptop prerequisites, test failures or skips, and the next disconnected check for **each** experiment. Distinguish simulation, camera-only and physical readiness.
4. Open `sh monday.sh` in one terminal. Keep it open. The kit folder containing `laptop.py` also contains the guides below, `TASKS.md` for the operator and the private `runs/` directory. Use the pinned runtime and the adjacent `G1-Image` cache if available. Keep the lab's network, drivers and existing controller intact.

## Preserve the experiment

- **SONIC_GEAR.md · b** — After **L → 1**, use **b → 1** to simulate the controller courses and **b → 3** to review. No Codex participant, scene targets or uploads. Keep head RGB live for physical monitoring. Report estimated travel separately from independent measurements.
- **LIVE_CODEX.md · m** — Test **m → 1** locally. With sign-in and image permission, use **L → 1**, **L → 2** and **m → 6** for the live participant in simulation. One session plans from fresh head RGB only. Keep the empty red can and green A4 locations unknown. No scene measurements, markers, fitted page, stored trajectory, hidden coordinates, depth or wrist views. Preserve the neutral start, stationary feet, bounded actions and operator contact approvals. Keep the measured comparison separate.
- **Operator responsibility** — A trained operator owns physical support, stop, controller startup, activation, recovery and every physical confirmation. Never issue a hardware command as a diagnostic, enter confirmations for them, bypass a guard or retry an uncertain action. Physical startup alone can move the robot. Read the operator checks before discussing a real trial.
- **Evidence** — Keep complete episode and course folders, including aborted attempts. Preserve local photos, credentials, logs and the image cache outside Git. Record the version, test mode, outcome, intervention and remaining uncertainty. A controller receipt alone cannot establish physical success.
