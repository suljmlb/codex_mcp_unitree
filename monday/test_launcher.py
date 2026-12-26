"""Scenario coverage. All devices, models and networks are simulated."""

import contextlib
import csv
import io
import json
import math
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import benchmarks as bench
import g1
import launcher
import probe
import vision

FLAGS = SimpleNamespace(no_browser=True, terminal_only=True)


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.bridge = self.path / "bridge"
        self.bridge.mkdir()
        self.root = self.path / "benchmarks"
        self.frames = [p.read_bytes() for p in sorted((vision.ROOT / "frames").glob("*.jpg"))]
        self.feed = vision.Feed("ssh", self.bridge)
        self.feed.accept(time.time_ns(), self.frames[0])

    def run_menu(self, commands):
        with (
            patch.object(g1, "RUNS", self.path),
            patch.object(g1, "BRIDGE", self.bridge),
            patch("builtins.input", side_effect=commands),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            launcher.run(FLAGS, self.path, g1.exclusive, g1.camera_session)
            return out.getvalue()

    def test_default_no_connections(self):
        with (
            patch("builtins.input", return_value="q"),
            patch("subprocess.Popen") as proc,
            patch("vision.select_feed") as camera,
        ):
            g1.main([])
            proc.assert_not_called()
            camera.assert_not_called()

    def test_mcp_score_requires_operator_observation(self):
        folder = self.path / "tasks/20261228-real-pick"
        folder.mkdir(parents=True)
        entry = dict(decision=dict(transport="mcp", id="b" * 32), status="command completed")
        (folder / "trial.json").write_text(json.dumps(entry))
        self.run_menu(["6", "5", "1", "y", "y", "y", "n", "n", "n", "q"])
        card = json.loads(next(self.root.glob("*/result.json")).read_text())
        self.assertFalse(card["success"])
        self.assertEqual(card["task_folder"], folder.name)
        self.assertIn(entry["decision"]["id"], (self.root / "scores.csv").read_text())

    def test_all_setup_paths(self):
        for commands, name, value in [
            (["1", "lab@robot", ""], "ssh", "lab@robot"),
            (["2", "robot", "61000"], "port", 61000),
            (["3", ""], "ros", "/realsense/color/image_raw"),
            (["4", "/color/compressed"], "compressed", "/color/compressed"),
            (["5", "6"], "device", "6"),
            (["6"], "cmd", "demo"),
        ]:
            with (
                patch("builtins.input", side_effect=commands),
                patch("launcher.missing", return_value=[]),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(getattr(launcher.source_args(FLAGS), name), value)

    def test_no_dependencies_fallback(self):
        with (
            patch("launcher.find_spec", return_value=None),
            patch("launcher.shutil.which", return_value=None),
        ):
            out = self.run_menu(["1", "1", "7", "8", "2", "", "x", "q"])
        self.assertIn("SSH needs ssh", out)
        self.assertIn("Unitree needs unitree_sdk2py", out)
        self.assertIn("controller needs rclpy", out)
        self.assertEqual(len(list(self.path.glob("photos/*/*/head.jpg"))), 1)
        self.assertFalse((self.bridge / "head.bin").exists())

    def test_camera_remains_open_during_scorecards(self):
        with patch("g1.select_feed", wraps=vision.select_feed) as src:
            out = self.run_menu(
                [
                    "2",
                    "",
                    "5",
                    "4",
                    "y",
                    "49",
                    "0",
                    "0",
                    "n",
                    "6",
                    "4",
                    "y",
                    "y",
                    "y",
                    "y",
                    "n",
                    "n",
                    "9",
                    "",
                    "q",
                ]
            )
        self.assertEqual(src.call_count, 1)
        self.assertEqual(len(list(self.path.glob("photos/*/*/head.jpg"))), 2)
        self.assertIn("within target", out)
        with (self.root / "scores.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r["source"] for r in rows], ["practice", "practice"])
        self.assertIn("Successful placement", rows[1]["summary"])

    def test_disconnect_back_to_replay(self):
        def broken():
            raise RuntimeError("live camera unavailable")
            yield

        with (
            patch(
                "g1.select_feed",
                side_effect=[("ssh", broken()), ("replay", vision.replay(threading.Event()))],
            ),
            patch("launcher.missing", return_value=[]),
        ):
            out = self.run_menu(["1", "1", "lab@robot", "", "2", "", "q"])
        self.assertIn("live camera unavailable", out)
        self.assertIn("SIMULATION REPLAY", out)

    def test_no_choices_for_local_or_imported_images(self):
        photo = self.path / "saved.jpg"
        photo.write_bytes(self.frames[0])
        with (
            patch("launcher.missing", return_value=[]),
            patch("vision.classify", return_value=dict(label="RIGHT", cue="On the right")) as cli,
        ):
            self.run_menu(["4", str(photo), "1", "q", "4", str(photo), "1", "c", "q"])
            cli.assert_called_once_with(self.frames[0])
        self.assertFalse((self.bridge / "choice.json").exists())

    def test_scoring(self):
        self.assertTrue(bench.walk_score(44, 8, -10, False)["within_target"])
        self.assertFalse(bench.walk_score(45, -10, 0, False)["within_target"])
        self.assertFalse(bench.walk_score(50, 0, 1, True)["within_target"])
        self.assertFalse(bench.walk_score(50, 0, 11, False)["within_target"])
        with self.assertRaises(ValueError):
            bench.walk_score(math.nan, 0, 1, False)
        self.assertTrue(bench.transfer_score(True, True, True, False, False)["success"])
        for i in range(5):
            criteria = [True, True, True, False, False]
            criteria[i] = not criteria[i]
            self.assertFalse(bench.transfer_score(*criteria)["success"])

    def test_preserve_abort(self):
        self.run_menu(["6", "3", "y", "q", "5", "2", "n", "9", "q"])
        with (self.root / "scores.csv").open() as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(rows[0]["status"], "aborted")
        self.assertIn("unsuccessful", rows[1]["summary"])

    def save_set(self):
        frames = iter(self.frames[1:])

        def new_frame(*args):
            self.feed.accept(self.feed.last + 1, next(frames))
            return ""

        with patch("builtins.input", side_effect=new_frame), patch("vision.classify") as cli:
            bench.can_test(self.root, self.feed, "save only")
            cli.assert_not_called()
        return bench.saved_sets(self.root)[0]

    def test_later_scoring_and_miss(self):
        saved = self.save_set()
        results = [dict(label=label, cue="fixture") for label in bench.POSITIONS]
        results[1] = RuntimeError("offline")
        with (
            patch("builtins.input", side_effect=["c"] * 5),
            patch("vision.classify", side_effect=results) as cli,
        ):
            bench.can_test(self.root, None, "Codex", saved)
        self.assertEqual(cli.call_count, 5)
        self.assertEqual(
            [call.args for call in cli.call_args_list], [(photo,) for photo in self.frames[1:]]
        )
        result = json.loads(sorted(self.root.glob("*/result.json"))[-1].read_text())
        self.assertEqual(result["correct"], 4)
        self.assertEqual(result["attempts"], 5)
        self.assertEqual(json.loads((self.bridge / "choice.json").read_text()), {})

    def test_reject_tampered_saved_set(self):
        saved = self.save_set()
        (saved[0] / "1.jpg").write_bytes(self.frames[0])
        with patch("vision.classify") as cli, self.assertRaisesRegex(RuntimeError, "changed"):
            bench.can_test(self.root, None, "Codex", saved)
        cli.assert_not_called()

    def test_color_baseline(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("optional color test")
        self.assertEqual(bench.local_color(self.frames[0])["label"], "RIGHT")
        frame = np.zeros((180, 320, 3), np.uint8)

        def score(frame):
            return bench.local_color(cv2.imencode(".jpg", frame)[1].tobytes())["label"]

        self.assertEqual(score(frame), "UNCERTAIN")
        frame[90:150, 100:210] = (45, 170, 10)
        self.assertEqual(score(frame), "ABSENT")
        frame[25:110, 24:60] = (14, 10, 215)
        self.assertEqual(score(frame), "LEFT")
        frame[25:80, 240:278] = (14, 10, 215)
        self.assertEqual(score(frame), "UNCERTAIN")

    def test_body_only(self):
        registered = []

        class Reader:
            def __init__(self, name, kind):
                registered.append(name)

            def Init(self, callback, queue):
                for index in [0, 1]:
                    motor = SimpleNamespace(q=index * 0.1, dq=0, tau_est=0)
                    callback(
                        SimpleNamespace(
                            motor_state=[motor] * 29,
                            imu_state=SimpleNamespace(quaternion=[1, 0, 0, 0]),
                            tick=index,
                            mode_machine=1,
                        )
                    )

            def Close(self):
                registered.append("closed")

        modules = {
            "unitree_sdk2py.core.channel": SimpleNamespace(
                ChannelFactoryInitialize=Mock(), ChannelSubscriber=Reader
            ),
            "unitree_sdk2py.idl.unitree_hg.msg.dds_": SimpleNamespace(LowState_=object),
        }
        with (
            patch.dict(sys.modules, modules),
            patch.object(socket, "if_nameindex", return_value=[(2, "eth0")]),
        ):
            probe.probe("eth0", self.path / "probe.json", seconds=0, body_only=True)
        self.assertEqual(registered, ["rt/lowstate", "closed"])
        data = json.loads((self.path / "probe.json").read_text())["streams"]["rt/lowstate"]
        self.assertTrue(data["stream_seen"])
        self.assertAlmostEqual(data["max_body_joint_change_deg"], 5.73)

    def test_ros_compressed(self):
        msg = SimpleNamespace(
            header=SimpleNamespace(stamp=SimpleNamespace(sec=1, nanosec=4)),
            format="rgb8; jpeg compressed bgr8",
            data=self.frames[0],
        )
        node = SimpleNamespace(
            create_subscription=lambda kind, topic, cb, qos: cb(msg),
            count_publishers=lambda _: 1,
            destroy_node=Mock(),
        )
        fake = SimpleNamespace(
            init=Mock(), shutdown=Mock(), create_node=lambda _: node, spin_once=Mock()
        )
        modules = {
            "rclpy": fake,
            "rclpy.qos": SimpleNamespace(qos_profile_sensor_data=None),
            "rclpy.signals": SimpleNamespace(SignalHandlerOptions=SimpleNamespace(NO=None)),
            "sensor_msgs.msg": SimpleNamespace(Image=object, CompressedImage=object),
        }
        with (
            patch.dict(sys.modules, modules),
            contextlib.closing(
                vision.ros_frames("/head/color/compressed", threading.Event(), True)
            ) as gen,
        ):
            self.assertEqual(next(gen), (1000000004, self.frames[0]))
        fake.shutdown.assert_called_once()

    def test_never_attach_replay_to_real(self):
        self.feed.source = "replay"
        with (
            patch("launcher.missing", return_value=[]),
            patch("builtins.input", return_value="2"),
            patch("launcher.child") as child,
            self.assertRaisesRegex(RuntimeError, "live"),
        ):
            launcher.controller_menu(self.feed)
        child.assert_not_called()

    def test_no_motion_default_and_cancel(self):
        with (
            patch("launcher.missing", return_value=[]),
            patch("builtins.input", side_effect=["1", "2", "n"]),
            patch("launcher.child") as child,
        ):
            launcher.controller_menu(self.feed)
            with self.assertRaises(RuntimeError):
                launcher.controller_menu(self.feed)
        child.assert_called_once_with("station", "--mode", "real")
