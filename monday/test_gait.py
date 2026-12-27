"""No live robot. Run the actual guards, score code and a local recorder."""

import json
import math
import secrets
import socket
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import gait
import gait_monitor
import laptop
import tasks
import vision
from gait_report import metrics
from results import save
from task_guard import HAND, REST_ARMS, Receiver


class Gaits(unittest.TestCase):
    def test_signed_turn_and_heading_wrap(self):
        h = gait.Heading()
        for i in range(361):
            self.assertAlmostEqual(h.add(math.remainder(170 + i, 360)), i)
        with self.assertRaises(ValueError):
            h.add(0)
        for name in ("turn180", "turn360", "circle", "quarter", "pivot"):
            leg = gait.LEGS[name]
            self.assertEqual(leg.command(0, 0), [0.0, 0.0, 0.0])
            t = leg.latest_brake + gait.RAMP
            self.assertAlmostEqual(leg.plan(t)[1], leg.turn)
            self.assertEqual(leg.command(t, leg.turn), [0.0, 0.0, 0.0])
            self.assertAlmostEqual(leg.command(2, leg.plan(2)[1])[0], 0.15 if leg.arc else 0.0)
            with self.assertRaises(ValueError):
                leg.command(t, 0)

    def test_braking_latched_and_leg_timeout(self):
        for key, sign in [("left1", 1), ("right2", -1), ("return1", 1)]:
            item = gait.GuardedLeg(key, 0, gait.Heading())

            def step(t, b, done=False, item=item):
                return item.sample(dict(stamp=t, speed=0, upper=None, brake=b), [1, 0, 0, 0], done)

            self.assertAlmostEqual(step(1, False)[1], sign * 0.15)
            self.assertAlmostEqual(step(2, True)[1], sign * 0.15)
            self.assertAlmostEqual(step(2.5, True)[1], sign * 0.075)
            with self.assertRaises(ValueError):
                step(3, False)
            with self.assertRaises(ValueError):
                step(3, True, True)
            self.assertEqual(step(5, True, True), [0.0, 0.0, 0.0])
            with self.assertRaises(ValueError):
                gait.GuardedLeg(key, 0, gait.Heading()).sample(
                    dict(stamp=30, speed=0, upper=None, brake=False), [1, 0, 0, 0], False
                )

    def guard(self):
        names = [*REST_ARMS, *HAND, *[j.replace("left", "right") for j in HAND]]
        model = SimpleNamespace(
            joint_names=names,
            lower_joint_limits=[-2.0] * 28,
            upper_joint_limits=[2.0] * 28,
            get_joint_group_indices=lambda _: range(28),
        )
        self.r = Receiver(model, "real")
        self.d = SimpleNamespace(mode="real", epoch=self.r.epoch)
        self.q = [REST_ARMS.get(n, 0.0) for n in names]

        class Zeros(list):
            def __setitem__(self, k, v):
                super().__setitem__(k, [v] * 3 if isinstance(k, slice) else v)

        self.p = SimpleNamespace(
            lower_body_policy=SimpleNamespace(
                cmd=Zeros([0] * 3), use_policy_action=True, set_use_teleop_policy_cmd=lambda _: None
            ),
            upper_body_policy=SimpleNamespace(last_action=dict(target_upper_body_pose=self.q)),
        )
        self.env = SimpleNamespace(
            with_hands=False,
            get_joint_safety_status=lambda: True,
            safety_monitor=SimpleNamespace(startup_complete=True),
        )
        self.obs = dict(q=[0] * 43, dq=[0] * 43, floating_base_pose=[0, 0, 0, 1, 0, 0, 0])
        self.r.step(
            tasks.packet(self.d, "check", "a" * 32, 0, "begin", stamp=9.0),
            9.0,
            self.p,
            self.env,
            self.obs,
        )
        self.r.step(None, 9.2, self.p, self.env, self.obs)
        self.assertTrue(self.r.proof)

    def send(self, n, kind="turn180", **args):
        now = 10 + n * 0.02
        msg = tasks.packet(self.d, kind, "b" * 32, n, "tick" if n else "begin", stamp=now)
        msg["g1_task"].update(brake=False, **args)
        return self.r.step(msg, now, self.p, self.env, self.obs)

    def test_receiver_rejects_bad_sequence_and_joints(self):
        for kind in ("right2", "return1", "stepback"):
            self.guard()
            self.send(0, kind)
            self.assertTrue(self.r.fault)
        self.guard()
        self.q[0] = 0.123
        self.send(0)
        self.assertTrue(self.r.fault)
        for bad in [dict(speed=0.01), dict(upper=[0.0] * 28), dict(op="end")]:
            self.guard()
            self.send(0)
            self.send(1, **bad)
            self.assertTrue(self.r.fault)

    def test_loss_and_abort_latch_zero(self):
        for signal in ("abort", "loss"):
            self.guard()
            for n in range(40):
                out = self.send(n)
                self.p.lower_body_policy.cmd[2] = out["navigate_cmd"][2]
            self.assertGreater(self.p.lower_body_policy.cmd[2], 0.05)
            if signal == "abort":
                self.send(40, op="abort")
            else:
                self.r.step(None, 11.1, self.p, self.env, self.obs)
            self.assertTrue(self.r.fault)
            self.assertEqual(self.p.lower_body_policy.cmd, [0.0, 0.0, 0.0])
            self.assertNotIn("navigate_cmd", self.send(60))

    def test_score_rejects_stationary_circle_and_records_stops(self):
        def row(i, x, y):
            return dict(t=i, x=x, y=y, op="end", goal=0, yaw=0, tilt=0, target_y=y)

        self.assertEqual(metrics("circle", [row(0, 0, 0)])["gates_in_order"], 0)
        points = [(0.75, 0.75), (0.0, 1.5), (-0.75, 0.75), (0.0, 0.0)]
        a = metrics("circle", [row(i, x, y) for i, (x, y) in enumerate(points)])
        self.assertEqual(a["gates_in_order"], 3)
        self.assertEqual(a["radial_rmse_m"], 0.0)
        self.assertEqual(
            metrics("side", [row(i, 0, y) for i, y in enumerate([1, -1, 0])])["legs_m"], [1, -2, 1]
        )
        self.assertEqual(metrics("turn360", [row(0, 0, 0)])["heading_error_deg"], -360)

    def test_replay_monitor_and_docker_isolation(self):
        args = laptop.docker(
            Path("/abc"), next(iter(laptop.IMAGE_IDS)), "courses", ["/kit/gait_sim.py"]
        )
        self.assertIn("--network=none", args)
        self.assertFalse(any("bridge" in a or "dst=/kit/runs," in a for a in args))
        with self.assertRaises(RuntimeError):
            laptop.docker(Path("/abc"), next(iter(laptop.IMAGE_IDS)), "courses", [], "real")
        with self.assertRaises(RuntimeError):
            gait_monitor.monitor(SimpleNamespace(source="replay"))

    def test_route_monitor_records_head_and_closes(self):
        reader, writer = socket.socketpair()
        with (
            reader,
            writer,
            reader.makefile("r") as console,
            tempfile.TemporaryDirectory() as tmp,
            patch("sys.stdin", console),
            patch("webbrowser.open"),
            patch.object(gait_monitor, "ROOT", Path(tmp)),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            root = Path(tmp)
            bridge = root / "runs/bridge"
            bridge.mkdir(parents=True)
            camera = vision.Feed("ssh", bridge)
            views = [f.read_bytes() for f in sorted((vision.ROOT / "frames").glob("*.jpg"))]
            camera.accept(time.time_ns(), views[0])
            worker = pool.submit(gait_monitor.monitor, camera)

            def until(p):
                end = time.monotonic() + 2
                while not p.exists():
                    if worker.done():
                        worker.result()
                    self.assertLess(time.monotonic(), end)
                    time.sleep(0.01)

            try:
                marker = bridge / "routes-monitor.json"
                until(marker)
                key = secrets.token_hex(16)
                dst = root / "runs/routes" / key
                dst.mkdir(parents=True)
                trial = dict(
                    mode="real",
                    course="pivot",
                    session=camera.session,
                    started=time.time(),
                    status="running",
                )
                save(dst / "trial.json", trial)
                save(
                    bridge / "routes-request.json",
                    dict(monitor=json.loads(marker.read_bytes()), run=key),
                )
                until(dst / "recording")
                camera.accept(time.time_ns(), views[1])
                trial["status"] = "Aborted"
                save(dst / "trial.json", trial)
                until(dst / "replay.html")
                page = (dst / "replay.html").read_text()
                self.assertIn("frames/00000002.jpg", page)
                self.assertIn("Aborted", page)
                self.assertNotIn("/*RUN*/null", page)
            finally:
                writer.sendall(b"\n")
                worker.result(timeout=3)
            self.assertIsNone(camera.tape)
