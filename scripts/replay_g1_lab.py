"""Offline lab reconstruction. No SSH, DDS, account, private photos or control process."""

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tracking_lab"))
from dashboard import runtime, worker
from tracking import CASES, score
from vision import ROOT, check

ARCHIVE = ROOT.parent / "results/2026-12-28"


def camera(tree, output):
    """Static engineering fixtures only. Never supply the layout to a participant."""
    import cv2
    import mujoco as mj
    from benchmarks import local_color
    from can_sim import arena
    from physics import NoDex3, arena_for

    neutral = arena_for(tree)
    config = json.loads((ARCHIVE / "scene.json").read_text())
    bench = config["bench_m"]
    scenes = config["can_xy_m"]
    with (ARCHIVE / "camera_attempts.csv").open() as f:
        plan = [r for r in csv.DictReader(f) if r["attempt"] == "1"]
    check(len(plan) == len(scenes) == 10, "Expected ten scenes")
    # Reuse one mesh and renderer. The can is last in the scene's qpos vector.
    model = arena(tree / "original", bench, scenes[0], rehearsal=NoDex3())
    data = mj.MjData(model)
    addr = int(model.joint("can_free").qposadr[0])
    check(addr == len(neutral.d.qpos) == 36, "Unexpected 29-joint plant")
    data.qpos[:addr] = neutral.d.qpos
    results = []
    with mj.Renderer(model, height=480, width=640) as renderer:
        for row, xy in zip(plan, scenes, strict=True):
            # Remove absent cans from the camera's frustum without changing the robot.
            data.qpos[addr : addr + 3] = (
                [*xy, bench["z"] + bench["height"] / 2] if xy else [0, 0, -3]
            )
            mj.mj_forward(model, data)
            renderer.update_scene(data, camera="head")
            ok, buf = cv2.imencode(
                ".jpg", renderer.render()[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 88]
            )
            check(ok, "JPEG encoding failed")
            jpeg = buf.tobytes()
            name = f"scene-{int(row['trial']):02d}.jpg"
            (output / name).write_bytes(jpeg)
            label = local_color(jpeg)["label"] if row["kind"] == "position" else None
            results.append(dict(image=name, kind=row["kind"], synthetic_opencv=label))
    print("Synthetic position labels:", [r["synthetic_opencv"] for r in results[:5]], flush=True)
    return results


def reproduce(tree, output, mode):
    from native_worker import activate

    activate(tree)
    reference = json.loads((ARCHIVE / "stationary.json").read_text())["simulations"]
    check(
        all(v["build"] == tree.name for v in reference.values()),
        "Native build differs from archive",
    )
    report = dict(source="offline simulation", build=tree.name)
    if mode in ("all", "camera"):
        report["fixtures"] = camera(tree, output)
    if mode in ("all", "arms"):
        from physics import arena_for, run
        from tracking import csv_bytes

        report["arms"] = {}
        for case in CASES:
            rows, _ = run(arena_for(tree), case)
            (output / (case + ".csv")).write_bytes(csv_bytes(rows))
            measured = score(case, rows)
            ref = reference[case]["score"]
            delta = {
                k: round(float(measured[k] - ref[k]), 5)
                for k in ("arm", "body", "tilt", "drift", "contact")
            }
            report["arms"][case] = dict(score=measured, change_from_archive=delta)
            print(case, "differences from simulation reference", delta, flush=True)
    (output / "comparison.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["all", "camera", "arms"], default="all")
    mode = parser.parse_args().only
    exe, tree = runtime()
    base = ROOT / "runs/reconstruction"
    base.mkdir(parents=True, exist_ok=True)
    dest = Path(tempfile.mkdtemp(dir=base, prefix="offline-"))
    print("Private simulation output:", dest, flush=True)
    subprocess.run(
        **worker([exe, "-I", "-B", Path(__file__).resolve(), "--worker", tree, dest, mode]),
        check=True,
    )


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:2] == ["--worker"]:
        reproduce(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        main()
