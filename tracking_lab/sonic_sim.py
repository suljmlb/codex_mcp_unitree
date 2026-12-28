"""Local GEAR-SONIC v1.1 inference on a floating MuJoCo G1. No robot I/O."""

import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from collections import deque
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))
import mujoco as mj
import numpy as np
import onnxruntime as ort
from can_arm import ANKLES, feet
from can_sim import Arena, arena
from physics import NoDex3, render, studio
from tracking import CASES, JOINTS, csv_bytes, save, write_run
from vision import check

MODEL = "GEAR-SONIC v1.1"
HASHES = {
    "model_decoder.onnx": "34bae8570d4a4421a5391a5c2befd745d4a02d182ec539e5f9da44c091c67509",
    "model_encoder.onnx": "fb97de22819b2057b41459802128d91723d91a25f0ad73e7bfc41a9cf8365bae",
    "observation_config.yaml": "4a67713b310932e50aca81f19188c8d76013148e98b15c8b5bbea995f12e59f0",
    "policy_parameters.hpp": "b9332adf07c2c9b75c9b1e0756e57c7a1c2a890d8bb0aa53c3f1905fb739b791",
}
HZ = 50
SECONDS = 16


def verified(path):
    data = path.read_bytes()
    check(hashlib.sha256(data).hexdigest() == HASHES[path.name], "Wrong SONIC file: " + path.name)
    return data


def parameters(root):
    # Read constants from the exact reviewed NVIDIA header, without building
    # the deployment program, importing its SDK or loading a hardware profile.
    header = verified(root / "src/g1/g1_deploy_onnx_ref/include/policy_parameters.hpp")
    cpp = (
        b"""#include <vector>
#include <iostream>
#include <iomanip>
"""
        + header
        + b"""
int main(){
    auto dump=[](const auto& a){ for(auto v:a) std::cout << std::setprecision(17) << v << " "; };
    dump(default_angles); dump(mujoco_to_isaaclab); dump(g1_action_scale); dump(kps); dump(kds);
}
"""
    )
    with tempfile.TemporaryDirectory() as d:
        binary = Path(d) / "parameters"
        subprocess.run(
            ["/usr/bin/g++", "-std=c++17", "-x", "c++", "-", "-o", binary],
            input=cpp,
            check=True,
            cwd=d,
        )
        data = subprocess.check_output([binary], cwd=d)
    rest, order, scale, kp, kd = np.fromstring(data, sep=" ").reshape(5, 29)
    check(sorted(order) == list(range(29)), "Invalid SONIC joint layout")
    return rest, order.astype(int), scale, kp, kd


def reference(case, rest):
    # The reference is a small shoulder excursion, never a motor command.
    t = np.arange(SECONDS * HZ + 1) / HZ
    phase = np.clip(np.minimum((t - 2) / 5, (14 - t) / 5), 0, 1)
    ease = phase**3 * (10 - 15 * phase + 6 * phase**2)
    delta = np.zeros(29)
    if case == "left":
        delta[16] = 20
    elif case == "right":
        delta[23] = -20
    elif case == "forward":
        delta[[15, 22]] = -20
    elif case != "neutral":
        raise ValueError("Unknown virtual motion")
    q = rest + ease[:, None] * np.radians(delta)
    return q, np.gradient(q, 1 / HZ, axis=0)


class Sonic:
    def __init__(self, root):
        cp = root / "policy/sonic_v1_1"
        verified(cp / "observation_config.yaml")
        self.rest, self.order, self.scale, self.kp, self.kd = parameters(root)
        ort.disable_telemetry_events()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1

        def model(name, n, m):
            net = ort.InferenceSession(
                verified(cp / name), opts, providers=["CPUExecutionProvider"]
            )
            check(
                net.get_inputs()[0].shape == [1, n] and net.get_outputs()[0].shape == [1, m],
                "Unexpected network",
            )
            return net

        self.encoder = model("model_encoder.onnx", 1751, 64)
        self.decoder = model("model_decoder.onnx", 994, 29)

    def reset(self, case):
        q, v = reference(case, self.rest)
        self.q, self.v = q[:, self.order], v[:, self.order]
        self.history = deque(maxlen=10)
        self.action = np.zeros(29)
        return q

    def infer(self, d, step):
        # G1 mode 0. Match the v1.1 step5 observation gatherer in the pinned C++ source.
        # The root reference is upright with constant initial heading.
        rot = d.xmat[1].reshape(3, 3)
        yaw = math.atan2(rot[1, 0], rot[0, 0])
        c, s = math.cos(yaw), math.sin(yaw)
        idx = np.clip(step + 5 * np.arange(10), 0, len(self.q) - 1)
        enc = np.zeros((1, 1751), np.float32)
        enc[0, 4:294] = self.q[idx].ravel()
        enc[0, 294:584] = self.v[idx].ravel()
        enc[0, 584:644] = np.tile([c, s, -s, c, 0, 0], 10)
        token = self.encoder.run(None, {"obs_dict": enc})[0]
        sample = np.r_[
            d.qvel[3:6],
            (d.qpos[7:] - self.rest)[self.order],
            d.qvel[6:][self.order],
            self.action,
            -rot[2],
        ]
        self.history.append(sample)
        while len(self.history) < 10:
            self.history.append(sample.copy())
        # Oldest first, flattened separately for each sensor group.
        hist = np.stack(self.history)
        obs = np.concatenate(
            [token.ravel(), *(x.ravel() for x in np.split(hist, [3, 32, 61, 90], axis=1))]
        )
        self.action = self.decoder.run(None, {"obs_dict": obs.astype(np.float32)[None]})[0][0]
        check(np.isfinite(self.action).all(), "Non-finite inference")
        raw = np.empty(29)
        raw[self.order] = self.action
        return self.rest + raw * self.scale


class SimulationPanel:
    """Pace a local MuJoCo run. Only the worker can acknowledge a transition."""

    def __init__(self, folder, draw):
        self.folder, self.draw = folder, draw
        self.frame = None
        self.ack = 0
        self.deadline = time.monotonic() + 90
        self.next_tick = time.monotonic()

    def publish(self, phase, step):
        save(
            self.folder,
            "live.json",
            dict(
                phase=phase, t=step / HZ, frame=self.frame, ack=self.ack, heartbeat=time.monotonic()
            ),
        )

    def pace(self):
        time.sleep(max(0, self.next_tick - time.monotonic()))
        self.next_tick = max(self.next_tick + 1 / HZ, time.monotonic())

    def advance(self, step, data):
        while True:
            self.pace()
            command = json.loads((self.folder / "command.json").read_text())
            changed = command["seq"] != self.ack
            self.ack = command["seq"]
            action = command["action"]
            if action == "sim-stop" or time.monotonic() >= self.deadline:
                self.reason = "stop" if action == "sim-stop" else "timeout"
                self.publish("damping", step)
                return False
            if action == "sim-pause":
                if changed:
                    self.frame = 450
                    self.draw(data, self.frame)
                self.publish("paused", step)
                continue
            check(action in ("sim-start", "sim-resume"), "Unknown simulation command")
            if changed or step % 3 == 0:
                self.publish("running", step)
            return True

    def damp(self, a, acts, kd, step, rows):
        # Gravity stays on. No support rig is modeled. Never resume inference here.
        trace = []
        for i in range(75):
            self.pace()
            for _ in range(10):
                a.d.ctrl[acts] = -kd * a.d.qvel[6:]
                mj.mj_step(a.m, a.d)
            mj.mj_forward(a.m, a.d)
            check(
                not a.d.warning.number.any() and np.isfinite(a.d.qpos).all(),
                "Unstable simulation during damping",
            )
            trace.append(a.d.qpos.tolist())
            if i % 3 == 2:
                self.frame = 500 + i // 3
                self.draw(a.d, self.frame)
                self.publish("damping", step)
        save(self.folder, "damping.json", trace)
        save(self.folder, "trace.json", rows)
        (self.folder / "trace.csv").write_bytes(csv_bytes(rows))
        path = self.folder / "result.json"
        result = json.loads(path.read_text())
        result.update(
            status="stopped",
            reason=self.reason,
            samples=len(rows),
            duration=len(rows) / HZ,
            final_frame=self.frame,
            damping_seconds=1.5,
        )
        save(self.folder, path.name, result)


def simulate(tree, policy, case, interactive=None):
    m = arena(tree / "original", {"z": 0}, None, table=False, rehearsal=NoDex3())
    d = mj.MjData(m)
    a = SimpleNamespace(m=m, d=d)
    check(
        m.nq == 36
        and m.nv == 35
        and m.nu == 29
        and m.body(1).name == "pelvis"
        and tuple(m.joint(i + 1).name for i in range(29)) == tuple(j + "_joint" for j in JOINTS)
        and m.opt.timestep == 0.002,
        "Unexpected handless plant",
    )
    acts = np.array([m.actuator(j).id for j in JOINTS])
    check(np.array_equal(m.actuator_trnid[acts, 0], np.arange(1, 30)), "Actuator order mismatch")
    q = policy.reset(case)
    check(
        np.all(q >= m.jnt_range[1:, 0]) and np.all(q <= m.jnt_range[1:, 1]),
        "Reference outside model",
    )
    d.qpos[7:] = policy.rest
    mj.mj_forward(m, d)
    d.qpos[:3] += np.array([0, 0, 0.035]) - feet(d).mean(axis=0)
    mj.mj_forward(m, d)
    if interactive is not None:
        with studio(a, case, interactive) as draw:
            return track(a, policy, case, q, acts, SimulationPanel(interactive, draw))
    return track(a, policy, case, q, acts)


def track(a, policy, case, q, acts, panel=None):
    m, d = a.m, a.d
    side = CASES.get(case, ("both",))[0]
    wrists = [d.body(s + "_wrist_yaw_link") for s in ("left", "right") if side in ("both", s)]
    rows, frames = [], []
    peak = warmup_peak = 0
    peak_by_joint = np.zeros(14)
    missing = unexpected = 0
    for step in range(-100, SECONDS * HZ):
        if panel and not panel.advance(step, d):
            panel.damp(a, acts, policy.kd, step, rows)
            return None
        if step == 0:
            origin = feet(d).copy()
            start = np.array([w.xpos for w in wrists])
        goal = policy.infer(d, max(0, step))
        for _ in range(10):
            d.ctrl[acts] = policy.kp * (goal - d.qpos[7:]) - policy.kd * d.qvel[6:]
            mj.mj_step(m, d)
            speed = np.abs(np.degrees(d.qvel[21:]))
            if step < 0:
                warmup_peak = max(warmup_peak, float(speed.max()))
            else:
                peak_by_joint = np.maximum(peak_by_joint, speed)
                subfeet, _, extra, *_ = Arena.contacts(a)
                missing += int(not all(x in subfeet for x in ANKLES))
                unexpected += int(bool(extra))
        mj.mj_forward(m, d)
        tilt = math.degrees(math.acos(np.clip(d.xmat[1, 8], -1, 1)))
        down, _, other, *_ = Arena.contacts(a)
        check(
            np.isfinite(d.qpos).all()
            and not d.warning.number.any()
            and tilt < 15
            and d.qpos[2] > 0.55,
            f"Simulation lost balance at {step / HZ:.2f} s, tilt {tilt:.2f}",
        )
        if step < 0:
            if panel and step % 3 == 0:
                panel.frame = 400 + (step + 100) // 3
                panel.draw(d, panel.frame)
            continue
        drift = np.linalg.norm((feet(d) - origin)[:, :2], axis=1).max()
        delta = (np.array([w.xpos for w in wrists]) - start).mean(axis=0)
        peak = max(peak, float(np.max(np.abs(np.degrees(d.qvel[21:])))))
        rows.append(
            dict(
                t=(step + 1) / HZ,
                ref=np.degrees(q[step + 1]).round(5).tolist(),
                actual=np.degrees(d.qpos[7:]).round(5).tolist(),
                tilt=round(tilt, 5),
                drift=round(float(1000 * drift), 4),
                contact=all(x in down for x in ANKLES),
                wrist=np.round(delta * 1000, 3).tolist(),
                other=sorted(other),
            )
        )
        if step % 3 == 0:
            if panel:
                panel.frame = len(frames)
                panel.draw(d, panel.frame)
            frames.append(d.qpos.copy())
    peak_i = int(peak_by_joint.argmax())
    return (
        a,
        rows,
        frames,
        dict(
            warmup_peak_deg_s=round(warmup_peak, 3),
            sampled_arm_speed_deg_s=round(peak, 3),
            peak_arm_speed_deg_s=round(float(peak_by_joint.max()), 3),
            peak_joint=JOINTS[15 + peak_i],
            missing_contact_steps=missing,
            other_contact_steps=unexpected,
            physics_steps=SECONDS * HZ * 10,
        ),
    )


def main():
    tree, case, folder, revision, *options = sys.argv[1:]
    check(options in ([], ["--interactive"]), "Unknown simulation option")
    tree = Path(tree)
    folder = Path(folder)
    check(
        case in CASES and json.loads((tree / "simulation.json").read_text())["complete"],
        "Missing native checks",
    )
    deploy = Path(
        os.getenv(
            "SONIC_DEPLOY_DIR", Path.home() / "Documents/GR00T-WholeBodyControl/gear_sonic_deploy"
        )
    )
    policy = Sonic(deploy)
    result = simulate(tree, policy, case, folder if options else None)
    if result is None:
        return
    a, rows, frames, stats = result
    if not options:
        render(a, case, frames, folder)
    write_run(
        folder,
        case,
        rows,
        "simulation",
        revision,
        build=tree.name,
        frames=len(frames),
        controller=MODEL,
        model_files=HASHES,
        reference_peak_deg_s=7.5,
        reference_excursion_deg=20,
        **stats,
    )


if __name__ == "__main__":
    main()
