# Linux lab agent · physical_benchmark

Read [HANDOFF.md](HANDOFF.md) first. You are helping the lab operator set up and diagnose two experiments. The benchmark participant is a **separate** Codex process launched by the menu. Keep your shell, setup notes, simulated ground truth and past trials out of its observations.

**Choose CPU first.** Run `sh monday.sh --check` before downloads. On x86-64 Linux with about 3 GB free, read `NATIVE.md` next to `laptop.py`. With download permission run `sh monday.sh --native` for the private CPU build and seven simulations. Then use `sh monday.sh --native menu`. **L** signs in directly. Use **b → 3** for replays and **m → 1** then **m → 6 → c** with image permission for interactive simulation. Skip Docker setup, download and all **L → number** steps below. Verify the site has an independently approved controller profile for the exact G1 and firmware. The pinned upstream real-mode waist pitch damping is negative. Do not guess a replacement. If the CPU requirements are missing use `sh monday.sh --lite` and read `LITE.md` for observation.  Do not clean up or move lab files, Docker images or services. Report any lab-operated trials separately.

## Start disconnected

1. Use one working copy. In Git, confirm `git status -sb` shows `physical_benchmark` and record `git rev-parse HEAD`. For a GitHub ZIP use its extracted top folder. No external drive is expected. Preserve any existing runs.
2. In the directory containing this file, run the commands below as a normal user. The subshell selects `monday/` in Git or stays in a standalone kit. The checks use local files, test sockets and synthetic inputs.

   ```sh
   sh monday.sh --check
   (if [ -f monday/laptop.py ]; then cd monday || exit 1; fi
    python3 -B g1.py doctor && python3 -B -m unittest -q)
   ```

3. Read the printed warnings even if the command succeeded. Report the active folder, missing laptop prerequisites, test failures or skips, and the next disconnected check for **each** experiment. Distinguish simulation, camera-only and physical readiness.
4. **Optional Docker route only, allow 50 GB on Docker's disk.** With the site's permission for downloads and local Docker, run **`sh monday.sh --setup`**. It prepares both paths and runs the isolated controller and local MCP checks without connecting to a camera or robot. Up to 10.6 GB will come from Docker Hub, GitHub and Python package hosting. Rerun to reuse completed work. If the network drops repeatedly, `sh monday.sh --download` can resume a separate local cache before setup. Keep the lab's network, drivers and existing controller intact.
5. **Docker only.** After setup, open `sh monday.sh` in one terminal. Keep it open. Setup covers **L → 1**, **m → 1** and the local camera packages. Proceed to **b → 1** for the seven simulations. The live participant uses a separate login through **L → 2**. The folder containing `laptop.py` also contains the guides below, `TASKS.md` for the operator and private `runs/` data.
6. Only the empty red Coca-Cola can and one green A4 sheet come with the visitor. The lab supplies the robot, operator, supported test area, table, computer, internet and wired link. No USB drive, marker, placement guide or measuring tools are required.

## Preserve the experiment

- **SONIC_GEAR.md · b** — After **--native** or Docker **L → 1**, use **b → 1** to simulate the controller courses and **b → 3** to review. No Codex participant, scene targets or uploads. Keep head RGB live for physical monitoring. Report estimated travel separately from independent measurements.
- **LIVE_CODEX.md · m** — Test **m → 1** locally. With sign-in and image permission, use **L** on CPU or **L → 2** after Docker setup, then **m → 6** for the live participant in simulation. One session plans from fresh head RGB only. Keep the empty red can and green A4 locations unknown. No scene measurements, markers, fitted page, stored trajectory, hidden coordinates, depth or wrist views. Preserve the neutral start, stationary feet, bounded actions and operator contact approvals. Keep the measured comparison separate.
- **Operator responsibility** — A trained operator owns physical support, stop, controller startup, activation, recovery and every physical confirmation. Never issue a hardware command as a diagnostic, enter confirmations for them, bypass a guard or retry an uncertain action. Physical startup alone can move the robot. Read the operator checks before discussing a real trial.
- **Evidence** — Keep complete episode and course folders, including aborted attempts. Preserve local photos, credentials, logs and the image cache outside Git. Record the version, test mode, outcome, intervention and remaining uncertainty. A controller receipt alone cannot establish physical success.
