"""Paired confirmation of the open-index observation on fresh layouts."""

import argparse
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import dex3_controls as controls

from unitree_g1_mcp.hand import CONDITIONS, JOINTS, POSES, SCHEMAS

# Two fresh draws for each original aligned offset, then unmodified random worlds.
OFFSETS = dict(zip(range(1611, 1621), list(controls.OFFSETS_MM.values()) * 2, strict=True))
CASES = [(seed, c) for seed in (*OFFSETS, *range(8911, 8921)) for c in ("absolute", "index_idle")]


def closest(condition, closed):
    """Nearest feasible one-command target by squared error in joint degrees."""
    target = controls.ABLATIONS["index_idle"] if closed else POSES["open"]
    schema = SCHEMAS[condition]
    common = dict(side="right", observation_id="0" * 32)
    if condition in ("absolute", "illustrated"):
        return schema(**common, degrees=target)
    if condition == "synergy":
        # Least squares for each independent scaling of the wrap vector.
        wrap = POSES["wrap"]

        def scale(indices):
            ratio = sum(target[i] * wrap[i] for i in indices) / sum(wrap[i] ** 2 for i in indices)
            return min(1.0, max(0.0, ratio))

        return schema(
            **common, thumb=scale([0, 1, 2]), finger_base=scale([3, 5]), fingertip=scale([4, 6])
        )
    choices = []
    for name, q in POSES.items():
        args = {}
        if condition == "editable":
            args["offsets_deg"] = {
                j: max(-20, min(20, t - a))
                for j, t, a in zip(JOINTS, target, q, strict=True)
                if t != a
            }
        choices.append(schema(**common, pose=name, **args))
    return min(choices, key=lambda item: math.dist(item.angles(), target))


def projected_hand(condition, closed):
    return closest(condition, closed).job()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--case", nargs=2, help=argparse.SUPPRESS)
    parser.add_argument(
        "--longer",
        action="store_true",
        help="Test longer lateral and forward steps on the same layouts",
    )
    parser.add_argument(
        "--projection",
        action="store_true",
        help="Replay the closest feasible open-index grasp for every interface, using longer steps",
    )
    args = parser.parse_args()
    cases = CASES
    if args.projection:
        args.longer = True
        controls.hand = projected_hand
        cases = [(s, c) for s in OFFSETS for c in CONDITIONS]
    if args.longer:
        controls.TRANSFER = [("left", 11), ("step_left", 22), ("step_forward", 14), ("down", 6)]
    os.umask(0o077)
    folder = args.out.resolve()
    if args.case:
        controls.OFFSETS_MM.update(OFFSETS)
        controls.run(int(args.case[0]), args.case[1], folder)
        return
    folder.mkdir(parents=True, exist_ok=False)
    protocol = dict(
        mode="fixed script, in-process controller, no model",
        cases=cases,
        transfer=controls.TRANSFER,
        aligned_offsets_mm=OFFSETS,
        hashes={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(controls.__file__))
        },
    )
    if args.projection:
        protocol["target"] = controls.ABLATIONS["index_idle"]
        protocol["projections"] = {
            c: dict(
                request=closest(c, True).model_dump(exclude={"observation_id"}),
                angles=closest(c, True).angles(),
                rms_deg=math.dist(closest(c, True).angles(), protocol["target"]) / math.sqrt(7),
            )
            for c in CONDITIONS
        }
    (folder / "protocol.json").write_text(json.dumps(protocol, indent=2))

    def launch(case):
        seed, c = case
        with (folder / f"{seed}-{c}.log").open("w") as log:
            subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--out",
                    folder,
                    "--case",
                    str(seed),
                    c,
                    *(["--projection"] if args.projection else []),
                    *(["--longer"] if args.longer else []),
                ],
                stderr=log,
                check=True,
            )
        return json.loads((folder / f"{seed}-{c}.json").read_text())

    with ThreadPoolExecutor(max_workers=3) as pool:
        records = list(pool.map(launch, cases))
    with (folder / "summary.csv").open("w") as output:
        keys = [k for k in records[0] if k not in ("commands", "contact_checks", "final_angles")]
        writer = csv.DictWriter(output, keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


if __name__ == "__main__":
    main()
