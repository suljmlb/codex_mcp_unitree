"""Offline MuJoCo controls only. No CLI, live sensors, hardware or benchmark claims."""

import argparse
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np
import plant
import system0
import world
from skydive.scoring import Evaluator

from unitree_g1_mcp.hand import CONDITIONS, POSES, SCHEMAS

ROOT = Path(__file__).resolve().parents[1]
# Freeze these before running. The development scene used seed 4.
OFFSETS_MM = {611: (0, 0), 612: (-6, 0), 613: (6, 0), 614: (0, -8), 615: (0, 8)}
FRESH = (7911, 7912, 7913, 7914, 7915)
APPROACH = [
    ("up", 6.7),
    ("roll", 15),
    ("pitch", 7),
    ("yaw", -14),
    ("right", 11.6),
    ("forward", 20.5),
]
TRANSFER = [("left", 11), ("step_left", 17), ("step_forward", 10), ("down", 6)]
ABLATIONS = {
    "thumb_idle": [0, 0, 0, 10, 87, 10, 87],
    "index_idle": [0, -33, -63, 0, 0, 10, 87],
    "middle_idle": [0, -33, -63, 10, 87, 0, 0],
    "half_closure": POSES["partial"],
}


class BenchController:
    """In-process test fixture. The production launcher never imports this module."""

    def __init__(self, hands):
        with tempfile.TemporaryDirectory() as folder:
            plant.stage(Path(folder), hands)
            self.controller = system0.Controller(Path(folder))

    def transact(self, command, sample):
        packet = system0.encode(system0.DEX3_INPUT, command, sample)
        result = self.controller.tick(packet)
        status, mode, *values = system0.DEX3_OUTPUT.unpack(result)
        return status, mode, np.asarray(values)

    def close(self):
        pass


def make_robot(seed):
    _, (layout, sensors, _) = world.streams(seed)

    def fixture(task, rng, hands):
        m, spawn = world.load(task, rng, hands)
        if seed in OFFSETS_MM:
            dx, dy = OFFSETS_MM[seed]
            # One-time fixture placement before physics starts. Retain sampled
            # bottle dimensions, mass, friction, optics and sensor streams.
            pos = [2.50737866 + dx / 1000, -2.24788028 + dy / 1000, 0.980]
            m.body("bottle").pos[:] = pos
            adr = m.joint("bottle_free").qposadr[0]
            m.qpos0[adr : adr + 3] = pos
            m.body("transfer_mat").pos[:] = [2.79263717, -2.33594133, 0.922]
            spawn = (2.726052092691372, -1.8039119441213438, -1.5263849362328528, 0.0)
        return m, spawn

    with patch.object(plant, "Worker", BenchController), patch.object(plant, "load", fixture):
        return plant.Plant("bottle", layout, sensors, "dex3")


def hand(control, closed):
    # Test that the five encodings can request the same physical pose.
    pose = "wrap" if closed else "open"
    amount = float(closed)
    args = dict(
        absolute={"degrees": POSES[pose]},
        illustrated={"degrees": POSES[pose]},
        discrete={"pose": pose},
        editable={"pose": pose, "offsets_deg": {}},
        synergy=dict(thumb=amount, finger_base=amount, fingertip=amount),
    )
    if control in ABLATIONS:
        args[control] = {"degrees": ABLATIONS[control] if closed else POSES["open"]}
    schema = SCHEMAS.get(control, SCHEMAS["absolute"])
    return schema(observation_id="0" * 32, side="right", **args[control]).job()


def body(action, amount):
    if action in ("roll", "pitch", "yaw"):
        return dict(type="jog", joint="right_wrist_" + action, degrees=amount)
    if action.startswith("step_"):
        return dict(type="travel", direction=action[5:], amount=amount)
    return dict(type="arm", side="right", frame="robot", direction=action, amount=amount)


def run(seed, control, folder):
    robot = make_robot(seed)
    m, d = robot.model, robot.data
    scorer = Evaluator("bottle", m)
    b = d.body("bottle")
    bottom = m.geom("bottle_barrel")
    original = b.xpos.copy()
    mat = m.geom("transfer_mat_geom")
    matpos = d.geom(mat.id).xpos.copy()
    tids = set(np.flatnonzero(m.geom_bodyid == m.body("bottle").id))

    def digits():
        contacts = set()
        for a, k in d.contact.geom:
            if a in tids or k in tids:
                name = m.body(m.geom_bodyid[k if a in tids else a]).name
                if name.startswith("right_hand_"):
                    contacts.add(name.split("_")[2])
        return contacts

    trace = []
    commands = []
    failures = []

    def sample():
        trace.append(
            [robot.calls - robot.started, *b.xpos, b.xmat[8], len(digits()), *robot.reading[71:78]]
        )

    robot.on_step = sample

    def move(job):
        commands.append(job)
        try:
            robot.execute(job)
        except ValueError as exc:
            if str(exc) != "Outside joint or tracking limits":
                raise
            failures.append(len(commands))

    for a, v in APPROACH:
        move(body(a, v))
    move(hand(control, True))
    move(body("up", 8))
    start = len(trace) - 1
    for _ in range(150):
        robot.step()
    held = np.array(trace[start:])
    high = (held[:, 3] - original[2]) >= 0.05
    supported = held[:, 5] >= 1
    retained = bool(np.all(high & supported))
    # Even on a miss this is an open-loop replay. Never branch on private scores.
    for a, v in TRANSFER:
        move(body(a, v))
    pre_release = math.degrees(math.acos(np.clip(b.xmat[8], -1, 1)))
    move(hand(control, False))
    for _ in range(50):
        robot.step()
    result = scorer.result(d)
    base = b.xpos - bottom.size[1] * b.xmat.reshape(3, 3)[:, 2]
    margin = np.min(mat.size[:2] - np.abs(base[:2] - matpos[:2]) - bottom.size[0])
    arm = robot.snapshot()["hands"]["right"]["angles_deg"]
    array = np.asarray(trace)
    record = dict(
        seed=seed,
        control=control,
        layout="development" if seed == 4 else "aligned" if seed in OFFSETS_MM else "random",
        offset_mm=OFFSETS_MM.get(seed),
        bottle_start=original.tolist(),
        mat=matpos.tolist(),
        diameter_mm=2e3 * bottom.size[0],
        mass_g=1e3 * m.body("bottle").mass[0],
        friction=bottom.friction[0],
        min_lift_cm=100 * (held[:, 3].min() - original[2]),
        held_3s=retained,
        hold_samples=int(held.shape[0]),
        min_fingers=int(held[:, 5].min()),
        before_release_deg=pre_release,
        final_tilt_deg=math.degrees(math.acos(np.clip(b.xmat[8], -1, 1))),
        mat_check=result["passed"],
        full_base=bool(margin >= 0 and result["passed"]),
        margin_mm=margin * 1000,
        contact_checks=result["checks"],
        tracking_failures=failures,
        commands=commands,
        final_angles=arm,
        physics_warnings=int(d.warning.number.sum()),
        trace_sha256=hashlib.sha256(array.tobytes()).hexdigest(),
    )
    path = folder / f"{seed}-{control}"
    np.save(path.with_suffix(".npy"), array)
    path.with_suffix(".json").write_text(json.dumps(record, indent=2, allow_nan=False))
    print(
        seed,
        control,
        "retained",
        retained,
        "mat",
        record["mat_check"],
        "full",
        record["full_base"],
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--case", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    os.umask(0o077)
    folder = args.out.resolve()
    if args.case:
        run(int(args.case[0]), args.case[1], folder)
        return
    folder.mkdir(parents=True, exist_ok=False)
    cases = [(4, "absolute")] + [
        (seed, c) for c in (*CONDITIONS, *ABLATIONS) for seed in OFFSETS_MM
    ]
    cases.extend((seed, "absolute") for seed in FRESH)
    files = [
        Path(__file__),
        *(ROOT / "scripts" / f"{name}.py" for name in ("plant", "system0", "world")),
        ROOT / "src/unitree_g1_mcp/hand.py",
    ]
    protocol = dict(
        mode="fixed script, in-process controller, no model",
        cases=cases,
        capture_columns=["tick", "x", "y", "z", "upright_cos", "n_digits", "right_q_rad[7]"],
        hashes={f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    )
    (folder / "protocol.json").write_text(json.dumps(protocol, indent=2))

    def launch(case):
        seed, c = case
        with (folder / f"{seed}-{c}.log").open("w") as log:
            subprocess.run(
                [sys.executable, __file__, "--out", folder, "--case", str(seed), c],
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
    for seed in OFFSETS_MM:
        matches = [
            r["trace_sha256"] for r in records if r["seed"] == seed and r["control"] in CONDITIONS
        ]
        if len(set(matches)) != 1:
            raise RuntimeError(f"Encoding mismatch on seed {seed}")


if __name__ == "__main__":
    main()
