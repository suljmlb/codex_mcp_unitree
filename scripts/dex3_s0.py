"""S0: offline development checks with the isolated worker, head RGB and no model."""

import argparse
import csv
import hashlib
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import mujoco as mj
import numpy as np
import system0 as wire
from dex3 import StandingDeck
from dex3_controls import APPROACH, body, hand
from sensor_deck import HEAD_CAMERA

from unitree_g1_mcp.hand import Editable

# Development cases only. Sensor sigma multipliers and minimum RGB delivery delay in seconds.
CASES = [(520001, 1.0, 0.065), (520002, 1.25, 0.085), (520003, 1.5, 0.105)]
WAITS = {"quiet": 6, "pregrasp": 6, "loaded": 25, "released": 3}
SCRIPT = [
    ("quiet", None),
    ("empty_reach", body("up", 4)),
    ("empty_return", body("down", 4)),
    *(("approach_" + name, body(name, value)) for name, value in APPROACH),
    ("pregrasp", None),
    (
        "close",
        Editable(
            side="right",
            pose="wrap",
            offsets_deg={
                "thumb_1": 20,
                "thumb_2": -5,
                "index_0": -3,
                "index_1": -6,
                "middle_0": -3,
                "middle_1": -6,
            },
            observation_id="0" * 32,
        ).job(),
    ),
    ("lift", body("up", 8)),
    ("loaded", None),
    ("lower", body("down", 7.5)),
    ("open", hand("editable", False)),
    # Bias elbow flexion before translating back to avoid the extended IK branch.
    ("clear_table", dict(type="jog", joint="right_elbow", degrees=-12)),
    ("withdraw_1", body("back", 4)),
    ("withdraw_2", body("back", 4)),
    ("released", None),
]


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def check_model(robot):
    m = robot.model
    root = m.body("pelvis").id
    joints = set(np.flatnonzero(m.body_rootid[m.jnt_bodyid] == root))
    if not (
        isinstance(robot.worker.proc.pid, int)
        and robot.worker.proc.poll() is None
        and all(m.joint(j).type[0] == mj.mjtJoint.mjJNT_FREE for j in ("pelvis", "bottle_free"))
        and m.nu == 43
        and len(joints) == 44
        and np.allclose(m.actuator_gear[:, 0], 1)
        and set(m.actuator_trnid[:, 0]) == joints - {m.joint("pelvis").id}
        and m.neq == m.nmocap == m.opt.disableflags == 0
        and not m.body_gravcomp[m.body_rootid == root].any()
        and np.allclose(m.opt.gravity, [0, 0, -9.81])
        and m.opt.timestep == wire.DT
        and set(HEAD_CAMERA.values()) == {m.cam(i).name for i in range(m.ncam)}
        and np.all(robot.sensors.sigma > 0)
    ):
        raise RuntimeError("Unexpected physics, sensor or worker configuration")


class Probe(StandingDeck):
    """Private samples never cross the controller boundary or select the next action."""

    def __init__(self, folder, seed, noise, delay):
        self.noise_scale, self.camera_delay = noise, delay
        self.rows, self.frames, self.moves = [], [], []
        self.phase = "startup"
        super().__init__(folder, seed, "editable")
        robot = self.sim.b
        m, d = robot.model, robot.data
        robot.sensors.measure_noise = True
        self.names = [m.actuator(i).name for i in range(m.nu)]
        self.limits = m.actuator_ctrlrange.copy()
        for i, (joint, _) in enumerate(m.actuator_trnid):
            if m.jnt_actfrclimited[joint]:
                self.limits[i, 0] = max(self.limits[i, 0], m.jnt_actfrcrange[joint, 0])
                self.limits[i, 1] = min(self.limits[i, 1], m.jnt_actfrcrange[joint, 1])
        self.feet = [m.body(s + "_ankle_roll_link").id for s in wire.SIDES]
        self.floor = m.geom("floor_1_room_g0").id
        self.initial_feet = d.xpos[self.feet].copy()
        self.initial_base = d.body("pelvis").xpos.copy()
        self.initial_time = d.time
        self.robot_geoms = set(np.flatnonzero(m.body_rootid[m.geom_bodyid] == m.body("pelvis").id))
        self.right = {
            i: m.body(b).name.split("_")[2]
            for i, b in enumerate(m.geom_bodyid)
            if m.body(b).name.startswith(
                ("right_hand_index_", "right_hand_middle_", "right_hand_thumb_")
            )
        }
        self.start = time.monotonic()

    def camera_delivered(self, stamp, captured, images):
        if not self.shutdown.is_set():
            now = time.monotonic()
            self.frames.append(
                dict(
                    time_s=stamp,
                    wall_s=now - self.start,
                    latency_s=now - captured,
                    **{k: hashlib.sha256(images[k]).hexdigest() for k in HEAD_CAMERA},
                )
            )

    def tick(self):
        robot = self.sim.b
        d, m = robot.data, robot.model
        base = d.body("pelvis")
        feet, digits = set(), set()
        braced = touching = False
        for a, b in d.contact.geom:
            if (a in self.robot_geoms) != (b in self.robot_geoms):
                other = b if a in self.robot_geoms else a
                touching |= other in self.bottle_geoms
                braced |= other != self.floor and other not in self.bottle_geoms
            if self.floor in (a, b):
                feet.add(m.geom_bodyid[a if b == self.floor else b])
            if a in self.bottle_geoms and b in self.right:
                digits.add(self.right[b])
            if b in self.bottle_geoms and a in self.right:
                digits.add(self.right[a])
        # Worker packets use float32. The -0.7 Nm cap arrives as -0.699999988.
        limited = (d.ctrl <= self.limits[:, 0] + 1e-6) | (d.ctrl >= self.limits[:, 1] - 1e-6)
        self.rows.append(
            dict(
                phase=self.phase,
                time_s=d.time - self.initial_time,
                wall_s=time.monotonic() - self.start,
                balance=not robot.walking and not robot.fallen,
                external=bool(d.qfrc_applied.any() or d.xfrc_applied.any()),
                braced=braced,
                touching=touching,
                both_feet=all(f in feet for f in self.feet),
                foot_mm=1000 * np.linalg.norm(d.xpos[self.feet] - self.initial_feet, axis=1).max(),
                pelvis_mm=1000 * np.linalg.norm(base.xpos - self.initial_base),
                tilt_deg=np.degrees(np.arccos(np.clip(base.xmat[8], -1, 1))),
                lift_cm=100 * (d.body("bottle").xpos[2] - self.start_z),
                digits=len(digits),
                bottle_tilt_deg=np.degrees(np.arccos(np.clip(d.body("bottle").xmat[8], -1, 1))),
                arm_error_deg=np.degrees(np.abs(robot.arm_target - robot.reading[15:29]).max()),
                saturated=int(limited.sum()),
                limited=limited,
                ctrl=d.ctrl.copy(),
                residual=robot.sensors.residual.copy(),
                readings=robot.reading.copy(),
            )
        )
        super().tick()

    def check(self, deadline):
        if (
            self.fault
            or self.camera_error
            or self.sim.b.fallen
            or self.memory.movie.status == "error"
        ):
            raise RuntimeError(self.fault or self.camera_error or "Fall or recording error")
        if time.monotonic() > deadline:
            raise TimeoutError("S0 phase deadline")
        time.sleep(0.005)

    def exercise(self):
        deadline = time.monotonic() + 30
        while not self.frames:
            self.check(deadline)
        for name, job in SCRIPT:
            self.phase = name
            print(name, flush=True)
            deadline = time.monotonic() + 90
            if job is None:
                # The planner is silent. The normal control and renderer threads keep running.
                while not self.rows or self.rows[-1]["phase"] != name:
                    self.check(deadline)
                start = self.rows[-1]["time_s"]
                while self.rows[-1]["time_s"] - start < WAITS[name]:
                    self.check(deadline)
                continue
            age = self.state["time"] - self.frames[-1]["time_s"]
            if not 0 <= age <= 0.5:
                raise RuntimeError(f"Stale RGB before {name}: {age:.3f} s")
            sequence = self.submit(job)
            while self.busy:
                self.check(deadline)
            self.moves.append(
                dict(
                    phase=name, sequence=sequence, job=job, status=self.result["status"], age_s=age
                )
            )
            if self.result["status"] != "ok":
                raise RuntimeError(self.result["message"])


def summarize(deck, folder):
    if not deck.rows or not deck.frames:
        return {"passed": False}
    for filename, records in (("cameras", deck.frames), ("dynamics", deck.rows)):
        with (folder / (filename + ".csv")).open("x") as stream:
            fields = [k for k in records[0] if k not in ("ctrl", "residual", "readings", "limited")]
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(records)
    a = {k: np.asarray([row[k] for row in deck.rows]) for k in deck.rows[0]}
    np.savez_compressed(folder / "samples.npz", **a)
    t = a["time_s"]
    wall = a["wall_s"]
    dt = np.diff(wall)
    cameras = np.asarray([f["time_s"] for f in deck.frames])
    waits = {}
    for phase, seconds in WAITS.items():
        mask = a["phase"] == phase
        if not mask.any():
            continue
        left, right = t[mask][[0, -1]]
        frames = [f for f in deck.frames if left <= f["time_s"] <= right]
        gap = np.diff(np.r_[left, cameras[(left <= cameras) & (cameras <= right)], right]).max()
        noise = np.std(a["residual"][mask], axis=0)
        waits[phase] = dict(
            samples_at_limit={
                name: int(n)
                for name, n in zip(deck.names, a["limited"][mask].sum(axis=0), strict=True)
                if n
            },
            sim_s=round(float(right - left), 3),
            wall_s=round(float(np.ptp(wall[mask])), 3),
            samples=int(mask.sum()),
            head_frames=len(frames),
            max_camera_gap_s=round(float(gap), 3),
            min_noise_std=float(noise.min()),
            max_interval_ms=float(np.diff(wall[mask]).max(initial=0) * 1000),
            min_lift_cm=float(a["lift_cm"][mask].min()),
            min_digits=int(a["digits"][mask].min()),
            passed=bool(
                right - left >= seconds - 1e-6
                and gap <= 0.5
                and abs(np.ptp(wall[mask]) - (right - left)) <= 0.05 * seconds
                and np.diff(wall[mask]).max(initial=0) <= 0.1
                and (np.ptp(a["ctrl"][mask], axis=0) > 0).all()
                and not a["limited"][mask].any()
                and (noise > 0).all()
                and all(len({f[k] for f in frames}) >= 2 for k in HEAD_CAMERA)
                and (
                    phase != "loaded"
                    or (a["lift_cm"][mask].min() >= 5 and a["digits"][mask].min() >= 1)
                )
            ),
        )
    ctrl = a["ctrl"]
    lower = ctrl[:, deck.sim.b.act[:15]]
    released = np.isin(a["phase"], ["clear_table", "withdraw_1", "withdraw_2", "released"])
    checks = dict(
        no_bracing=bool(not a["braced"].any()),
        release=bool(
            released.any()
            and not a["touching"][released].any()
            and (a["bottle_tilt_deg"][released] < 5).all()
        ),
        live_rgb=bool(
            (np.diff(cameras) >= 0).all()
            and np.diff(cameras).max(initial=0) <= 0.5
            and all(
                deck.camera_delay <= f["latency_s"] <= 0.5
                for f in deck.frames
                if f["time_s"] >= 1.0
            )
        ),
        continuous=bool(len(t) > 1 and np.allclose(np.diff(t), wire.PERIOD)),
        active=bool((np.ptp(ctrl, axis=0) > 0).all()),
        balance=bool(a["balance"].all() and not a["external"].any()),
        feet=bool(a["both_feet"].all() and a["foot_mm"].max() < 10),
        waits=len(waits) == len(WAITS) and all(w["passed"] for w in waits.values()),
        commands=len(deck.moves) == sum(job is not None for _, job in SCRIPT)
        and all(m["status"] == "ok" for m in deck.moves),
        recording=deck.memory.movie.status == "saved",
        clean=not (
            deck.fault
            or deck.camera_error
            or deck.sim.b.fallen
            or deck.sim.b.data.warning.number.any()
        ),
    )
    return dict(
        passed=all(checks.values()),
        checks=checks,
        waits=waits,
        sim_s=float(t[-1]),
        wall_s=float(wall[-1]),
        ticks=len(t) * wire.DECIMATION,
        max_tick_interval_ms=float(dt.max() * 1000) if dt.size else None,
        max_interval_after_startup_ms=float(dt[a["phase"][:-1] != "startup"].max(initial=0) * 1000),
        policy_intervals_over_25ms=int((dt > 0.025).sum()),
        head_frames=len(deck.frames),
        max_camera_latency_s=max(f["latency_s"] for f in deck.frames),
        peak_tilt_deg=float(a["tilt_deg"].max()),
        max_pelvis_mm=float(a["pelvis_mm"].max()),
        max_foot_mm=float(a["foot_mm"].max()),
        both_feet_samples=int(a["both_feet"].sum()),
        leg_effort_span_nm=float(np.ptp(lower[:, :12], axis=0).max()),
        waist_effort_span_nm=float(np.ptp(lower[:, 12:], axis=0).max()),
        max_arm_error_deg=float(a["arm_error_deg"].max()),
        samples_at_limit={
            name: int(n) for name, n in zip(deck.names, a["limited"].sum(axis=0), strict=True) if n
        },
        saturated_samples=int((a["saturated"] > 0).sum()),
        recording=deck.memory.movie.info(),
    )


def run(folder, case):
    folder.mkdir()
    (folder / "benchmark.txt").write_text("bottle")
    try:
        deck = Probe(folder, *case)
    except Exception as exc:
        result = dict(passed=False, error=str(exc))
        save(folder / "summary.json", result)
        return result
    error = None
    threads = []
    try:
        check_model(deck.sim.b)
        for fn in (deck.control_loop, deck.cameras):
            thread = threading.Thread(target=fn)
            thread.start()
            threads.append(thread)
        deck.exercise()
    except Exception as exc:
        error = str(exc)
    finally:
        deck.shutdown.set()
        for thread in threads:
            thread.join()
        deck.sim.b.worker.close()
        save(folder / "motions.json", deck.moves)
        result = summarize(deck, folder)
        if error:
            result.update(error=error, passed=False)
        save(folder / "summary.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    options = parser.parse_args()
    os.umask(0o077)
    out = options.out or Path("runs") / datetime.now().strftime("dex3-s0-%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=False)
    print(out, flush=True)
    save(
        out / "protocol.json",
        dict(
            cases=CASES,
            waits_s=WAITS,
            script=SCRIPT,
            cameras=list(HEAD_CAMERA),
            live_model=False,
            script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        ),
    )
    results = {}
    for case in CASES:
        key = str(case[0])
        print(key, flush=True)
        result = run(out / key, case)
        results[key] = result
        save(out / "results.json", results)
        print("PASS" if result["passed"] else "FAIL", result.get("error", ""), flush=True)
        if result.get("error") and not result.get("head_frames"):
            break
    if len(results) != len(CASES) or not all(r["passed"] for r in results.values()):
        raise SystemExit("S0 incomplete or failed. Review results.json.")


if __name__ == "__main__":
    main()
