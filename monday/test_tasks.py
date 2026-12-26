"""Regression tests for guarded commands using a virtual clock and disconnected sensors."""

import contextlib
import io
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import task_vision
import tasks
import transfer
import vision
from gear_ros import WEIGHTS, check_config
from task_guard import HAND

try:
    import cv2
    import numpy as np
    from rehearse_tasks import Bench, demo_profile, exercise, scene

    HAS_CV = True
except ImportError:
    HAS_CV = False


class Decisions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.feed = vision.Feed("ssh", self.root)
        self.driver = SimpleNamespace(bridge=self.root, session=self.feed.session)
        self.start = time.monotonic()
        self.image = (vision.ROOT / "frames" / "01-right.jpg").read_bytes()
        self.feed.accept(time.time_ns(), self.image)
        self.used = set()

    def propose(self, task="walk", label="ADVANCE"):
        def model(data, instruction, labels):
            self.assertEqual(data, self.image)
            self.assertEqual(labels[-1], "HOLD")
            self.assertIn(labels[0], instruction)
            return dict(label=label, cue="Test answer")

        return task_vision.propose(self.feed, task, self.root, model=model)

    def read(self, task="walk"):
        return task_vision.consume(self.driver, task, self.start, self.used)

    @unittest.skipUnless(HAS_CV, "Optional vision libraries")
    def test_head_preflight_before_ros_and_selection(self):
        d = tasks.TaskGear("real", self.root)
        self.image = cv2.imencode(".jpg", scene(True))[1].tobytes()
        self.feed.accept(time.time_ns(), self.image)
        d.head_frame()
        self.assertIsNone(d.node)
        self.assertEqual(len(task_vision.check_scene(self.feed, "walk")), 5)
        self.assertTrue(self.propose())
        decision, photo = task_vision.consume(d, "walk", self.start, self.used)
        self.assertEqual(decision["label"], "ADVANCE")
        task_vision.match(
            task_vision.features(d.latest["head"][1][1], "walk"),
            task_vision.features(cv2.imdecode(np.frombuffer(photo, np.uint8), 1), "walk"),
        )

    @unittest.skipUnless(HAS_CV, "Optional vision libraries")
    def test_local_can_check(self):
        self.feed.accept(time.time_ns(), cv2.imencode(".jpg", scene(False))[1].tobytes())
        self.assertEqual(len(task_vision.check_scene(self.feed, "pick")), 8)
        self.assertIn("Red can", self.feed.panel)
        self.assertFalse((self.root / "task.json").exists())

    def test_hold_or_invalid_clears_proposal(self):
        self.propose()
        self.assertFalse(self.propose(label="HOLD"))
        with self.assertRaises(RuntimeError):
            self.read()
        with self.assertRaises(RuntimeError):
            self.propose(label="TRANSFER")
        self.assertEqual((self.root / "task.json").read_text(), "{}")

    def test_session_choice_used_once(self):
        self.propose("pick", "TRANSFER")
        with self.assertRaises(RuntimeError):
            self.read()
        self.assertEqual(self.read("pick")[1], self.image)
        with self.assertRaises(RuntimeError):
            self.read("pick")
        self.propose()
        self.driver.session = "different"
        with self.assertRaises(RuntimeError):
            self.read()

    def test_replay(self):
        self.feed = vision.Feed("replay", self.root)
        self.feed.accept(0, self.image)
        self.assertFalse(self.propose())

    def test_changed_image_and_expiry(self):
        self.propose()
        with patch("time.monotonic", return_value=self.start + 30), self.assertRaises(RuntimeError):
            self.read()
        (self.root / "task.jpg").write_bytes(b"changed")
        with self.assertRaises(RuntimeError):
            self.read()

    def test_body_only_controller_confined_to_tasks(self):
        cfg = dict(
            with_hands=False,
            enable_waist=False,
            interface="eth0",
            wbc_model_path=",".join(WEIGHTS),
            wbc_policy_class="G1DecoupledWholeBodyPolicy",
            control_frequency=50,
            wbc_version="gear_wbc",
        )
        check_config(cfg, "real", ["eth0"], allow_body_only=True)
        with self.assertRaises(RuntimeError):
            check_config(cfg, "real", ["eth0"])

    def test_reference(self):
        for key, goal in [("short", 0.1), ("walk", 0.5)]:
            v = [transfer.walk_reference(key, i / 50)[0] for i in range(400)]
            self.assertAlmostEqual(sum(v) / 50, goal, 6)
            self.assertLessEqual(max(v), 0.1)
            self.assertEqual(v[0], 0)
            self.assertEqual(v[-1], 0)


@unittest.skipUnless(HAS_CV, "Optional vision libraries")
class Motion(unittest.TestCase):
    def setUp(self):
        self.d = Bench()
        self.d.execute("check")
        self.path = transfer.Transfer(self.d, demo_profile(self.d), [0] * 28)

    def verify(self):
        self.path.grip(self.d.execute("dry", self.path))

    def test_complete(self):
        with contextlib.redirect_stdout(io.StringIO()):
            exercise()

    def test_operator_session_with_visual_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = self.d
            feed = vision.Feed("ssh", root)
            d.session, d.bridge = feed.session, root
            d.cv2, d.np, d.info = cv2, np, {}
            d.arm = d.disarm = lambda: None
            s = tasks.Session(d, root)
            real_stream = tasks.stream

            def session_stream(*a, **kw):
                return real_stream(
                    *a,
                    **kw,
                    clock=d.clock,
                    sleep=d.sleep,
                    stop=lambda phase: "release" if phase == "support" else None,
                )

            def still(*args, **kwargs):
                data, state, guard = d.snapshot_task()
                return data, guard, state["action"][15:]

            def one(kind):
                d.picture = scene(kind in ("short", "walk"))
                if kind in ("pick", "short", "walk"):
                    task = "pick" if kind == "pick" else "walk"
                    # The real bridge rejects duplicate images even with a new timestamp.
                    d.picture[:10, :10] = 40 * (1 + feed.count)
                    feed.accept(time.time_ns(), cv2.imencode(".jpg", d.picture)[1].tobytes())
                    task_vision.propose(
                        feed,
                        task,
                        root,
                        model=lambda _, instruction, labels: dict(label=labels[0], cue="Mock"),
                    )
                with patch("builtins.input", side_effect=["sim " + kind + " ready", "verified"]):
                    s.attempt(kind)

            with (
                patch("tasks.idle", side_effect=still),
                patch("tasks.stream", side_effect=session_stream),
            ):
                one("check")
                self.assertNotIn("walk", s.options())
                one("short")
                one("walk")
                s.profile = demo_profile(d)
                one("dry")
                one("pick")
                self.assertEqual(len(list(root.glob("*/trace.json"))), 5)
                self.assertEqual(len(list(root.glob("*/decision.jpg"))), 3)
                self.assertIn("pick", s.options())
                d.fail_grip = True
                with self.assertRaisesRegex(RuntimeError, "Grip feedback"):
                    one("pick")
                self.assertEqual(s.options(), [])

    def test_mcp_to_guarded_receiver(self):
        import asyncio
        import json
        import socket
        from concurrent.futures import ThreadPoolExecutor

        import mcp_link

        # Bench has no SDK or ROS. Use the physical protocol for both virtual ends.
        d = self.d
        d.mode = d.receiver.mode = "real"
        d.cv2, d.np, d.info = cv2, np, {}
        d.arm = d.disarm = lambda: None
        d.picture = scene(False)
        stream = tasks.stream

        def run(*args, **kwargs):
            return stream(*args, **kwargs, clock=d.clock, sleep=d.sleep)

        def still(*args, **kwargs):
            data, state, guard = d.snapshot_task()
            return data, guard, state["action"][15:]

        def key(phase):
            if phase == "support":
                return "release"

        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            camera = vision.Feed("ssh", root)
            d.session, d.bridge = camera.session, root
            s = tasks.Session(d, root)
            s.proof = d.receiver.proof
            self.assertNotIn("mcp", s.options())
            s.profile = demo_profile(d)
            self.assertNotIn("mcp", s.options())
            s.empty = d.execute("dry", transfer.Transfer(d, s.profile, [0.0] * 28))
            self.assertIn("mcp", s.options())

            def update():
                d.picture[:10, :10] = 24 * (1 + camera.count)
                camera.accept(time.time_ns(), cv2.imencode(".jpg", d.picture)[1].tobytes())

            def trial(pool, answer, hold=False):
                update()
                operator = pool.submit(mcp_link.receive, s)
                for _ in range(300):
                    if operator.done():
                        operator.result()
                    if (root / mcp_link.OFFER).exists():
                        break
                    time.sleep(0.01)
                ticket = mcp_link.offer(root, d.session)["ticket"]
                update()
                conn = mcp_link.Link(root, d.session, "ssh", ticket)
                req = secrets.token_hex(16)
                with patch("builtins.input", return_value=answer):
                    response = asyncio.run(conn.request(req, *conn.frame(), "synthetic", hold))
                    operator.result(timeout=3)
                self.assertFalse((root / mcp_link.OFFER).exists())
                return req, response

            reader, writer = socket.socketpair()
            with (
                reader,
                writer,
                reader.makefile("r") as console,
                patch("sys.stdin", console),
                patch("tasks.idle", side_effect=still),
                patch("tasks.stream", side_effect=run),
                patch("tasks.control_input", side_effect=key),
                ThreadPoolExecutor(max_workers=1) as pool,
            ):
                try:
                    self.assertEqual(trial(pool, "", True)[1], "held")
                    self.assertEqual(trial(pool, "cancel")[1], "cancelled")
                    self.assertEqual(d.receiver.kind, "dry")
                    request, status = trial(pool, "real pick ready")
                    self.assertEqual(status, "completed")
                    self.assertEqual(d.receiver.kind, "pick")
                    self.assertIn(request, s.used)
                    self.assertFalse((root / "task.json").exists())
                    report = json.loads(sorted(root.glob("*/trial.json"))[-1].read_text())
                    self.assertEqual(report["decision"]["id"], request)
                    self.assertEqual(report["decision"]["transport"], "mcp")
                    self.assertEqual(report["status"], "command completed")
                finally:
                    writer.sendall(b"\n")

    def test_sensor_loss(self):
        def stop(phase):
            if len(self.d.log) > 52:
                self.d.lost = True

        with self.assertRaises(RuntimeError):
            self.d.execute("walk", stop=stop)
        self.d.sleep(0.15)
        self.assertTrue(self.d.receiver.fault)
        self.assertEqual(self.d.policy.lower_body_policy.cmd.tolist(), [0.0] * 3)

    def test_release_requires_operator(self):
        self.verify()
        with self.assertRaisesRegex(RuntimeError, "Release not confirmed"):
            self.d.execute("pick", self.path, stop=lambda _: None)
        self.assertNotIn("release", [row["phase"] for row in self.d.log])
        self.assertIsNotNone(self.d.receiver.fault)

    def test_lost_grip_aborts_before_lift(self):
        self.verify()
        self.d.fail_grip = True
        with self.assertRaisesRegex(RuntimeError, "Grip feedback"):
            self.d.execute("pick", self.path)
        self.assertNotIn("lift", [row["phase"] for row in self.d.log])

    def test_early_release_rejected(self):
        self.verify()
        with self.assertRaisesRegex(RuntimeError, "Premature"):
            self.d.execute(
                "pick", self.path, stop=lambda phase: "release" if phase == "lift" else None
            )

    def test_effort_cap(self):
        self.d.fail_effort = True
        with self.assertRaisesRegex(RuntimeError, "effort"):
            self.d.execute("dry", self.path)

    def test_heading_drift(self):
        def drift(phase):
            if len(self.d.log) == 50:
                self.d.state["floating_base_pose"][3:] = [0.9928, 0, 0, 0.12]

        with self.assertRaisesRegex(RuntimeError, "heading"):
            self.d.execute("walk", stop=drift)
        self.assertTrue(self.d.receiver.fault)

    def test_visual_change(self):
        with self.assertRaises(RuntimeError):
            task_vision.match([0.9, 0.2, 0.2, 0.2], [0.5, 0.2, 0.2, 0.2])
        with self.assertRaises(RuntimeError):
            task_vision.features(np.zeros_like(scene(True)), "walk")
        with self.assertRaises(RuntimeError):
            task_vision.features(scene(False)[:, ::-1], "pick")

        def stop(phase):
            if len(self.d.log) > 50:
                self.d.picture *= 0

        with self.assertRaises(RuntimeError):
            self.d.execute("short", stop=stop)
        self.assertTrue(self.d.receiver.fault)

    def test_missing_hand_or_mismatched_pose(self):
        self.d.with_hands = False
        s = tasks.Session(self.d, Path("."))
        s.proof = self.d.receiver.proof
        self.assertNotIn("teach", s.options())
        self.assertNotIn("walk", s.options())
        self.assertNotIn("pick", s.options())
        self.d.env.with_hands = False
        with self.assertRaises(RuntimeError):
            self.d.execute("dry", self.path)
        with self.assertRaises(RuntimeError):
            transfer.Transfer(self.d, demo_profile(self.d), [0.3] * 28)

    def test_reject_limit_and_ambiguous_grip(self):
        profile = demo_profile(self.d)
        profile["poses"]["carry"]["goal"][2] = 1.1
        with self.assertRaisesRegex(RuntimeError, "limit"):
            transfer.Transfer(self.d, profile, [0.0] * 28)
        with self.assertRaisesRegex(RuntimeError, "separable"):
            self.path.grip(self.path.profile["poses"]["closed"]["measured"][7:])

    def test_reject_untrusted_packet(self):
        for update in (
            dict(epoch="wrong"),
            dict(mode="real"),
            dict(speed=0.2),
            dict(speed=float("nan")),
            dict(stamp=0.0),
        ):
            d = Bench()
            d.execute("check")
            p = tasks.packet(d, "walk", secrets.token_hex(16), 0, "begin", stamp=d.now)
            p["g1_task"].update(update)
            d.send(p)
            self.assertTrue(d.receiver.fault)
            self.assertEqual(d.policy.lower_body_policy.cmd.tolist(), [0.0] * 3)

    def test_manual_abort(self):
        def stop(phase):
            if len(self.d.log) == 90:
                raise InterruptedError

        with self.assertRaises(InterruptedError):
            self.d.execute("walk", stop=stop)
        self.assertTrue(self.d.receiver.fault)
        self.assertEqual(self.d.policy.lower_body_policy.cmd.tolist(), [0.0] * 3)

    def test_named_joint_mapping(self):
        self.verify()
        idx = {self.d.upper_names.index(n) for n in HAND}
        grip = next(row for row in reversed(self.d.log) if row["phase"] == "close")
        self.assertTrue(any(abs(grip["upper"][j]) > 0.2 for j in idx))
        for row in self.d.log:
            self.assertEqual(row["requested"], 0.0)
            self.assertEqual(row["upper"][14:], [0.0] * 14)

    def test_dual_purpose_sheet(self):
        frame = scene(True)
        page = task_vision.features(frame, "walk")
        self.assertEqual(page[-1], 1)
        blue = np.zeros_like(frame)
        blue[90:150, 292:352] = (245, 70, 23)
        with self.assertRaises(RuntimeError):
            task_vision.match(task_vision.features(blue, "walk"), page)
        frame[100:150, 100:150] = (230, 60, 20)
        with self.assertRaises(RuntimeError):
            task_vision.features(frame, "walk")
        with self.assertRaises(RuntimeError):
            task_vision.features(scene(False), "walk")

    def test_wrong_colors_and_wraparound(self):
        frame = scene(False)
        frame[140:220, 200:239] = (64, 0, 235)
        self.assertEqual(len(task_vision.features(frame, "pick")), 8)
        frame[140:220, 200:239] = (10, 105, 245)
        with self.assertRaises(RuntimeError):
            task_vision.features(frame, "pick")
        frame[190:245, 325:455] = (245, 70, 23)
        with self.assertRaises(RuntimeError):
            task_vision.features(frame, "pick")

    def test_can_views(self):
        from benchmarks import local_color

        photos = sorted((vision.ROOT / "frames").glob("*.jpg"))
        self.assertEqual(
            [local_color(f.read_bytes())["label"] for f in photos],
            ["RIGHT", "LEFT", "ABSENT", "LEFT", "RIGHT", "LEFT"],
        )
        for f in photos:
            frame = cv2.imread(str(f))
            if "left" in f.name or "ready" in f.name:
                self.assertEqual(len(task_vision.features(frame, "pick")), 8)
            else:
                with self.assertRaises(RuntimeError):
                    task_vision.features(frame, "pick")
