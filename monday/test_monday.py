"""Offline camera and safety tests. No SSH, Codex account, ROS or real hardware."""

import contextlib
import io
import json
import shlex
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import field
import g1
import head_capture
import preview
import station
import vision
from course import CASES
from probe import Samples
from test_field import Fake


def answer(_):
    return dict(label="RIGHT", cue="Can on the right.")


class Session(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.start = time.monotonic()
        self.feed = vision.Feed("ssh", self.base)
        self.photo = (vision.ROOT / "frames" / "01-right.jpg").read_bytes()
        self.next = (vision.ROOT / "frames" / "02-left.jpg").read_bytes()
        self.feed.accept(time.time_ns(), self.photo)
        self.driver = station.StationGear("real", self.base)
        self.driver.session = self.feed.session
        self.choice = self.base / "choice.json"
        self.seen = set()

    def read(self):
        return station.read_choice(self.driver, self.start, self.seen)

    def test_packet(self):
        packet = head_capture.HEADER.pack(9, len(self.photo)) + self.photo
        self.assertEqual(vision.read_packet(io.BytesIO(packet)), (9, self.photo))
        for bad in [b"", packet[:-10], head_capture.HEADER.pack(4, 9000000), packet[:-2] + b"00"]:
            with self.assertRaises(RuntimeError):
                vision.read_packet(io.BytesIO(bad))

    def test_command(self):
        self.assertEqual(
            vision.command("operator@g1", "auto")[-5:],
            ["operator@g1", "python3", "-u", "-", "auto"],
        )
        for host, device in [
            ("-oProxyCommand=foo", "auto"),
            ("super;host", "4"),
            ("lab", "1;id"),
            ("lab", "/dev/video2"),
        ]:
            with self.assertRaises(RuntimeError):
                vision.command(host, device)

    def test_local_save_and_replay(self):
        vision.snapshot(self.feed, self.base)
        self.assertEqual(json.loads(self.choice.read_text()), {})
        self.assertEqual(self.photo, next(self.base.glob("*/head.jpg")).read_bytes())
        self.feed = vision.Feed("replay", self.base)
        self.feed.accept(0, self.photo)
        vision.snapshot(self.feed, self.base, True, answer)
        self.assertEqual(json.loads(self.choice.read_text()), {})
        with self.assertRaises(RuntimeError):
            station.validate_frame(self.feed.frame[0], "real", None)

    def test_choice_bound_to_photo_and_session(self):
        def label(image):
            self.feed.accept(time.time_ns() + 10, self.next)
            return answer(image)

        vision.snapshot(self.feed, self.base, True, label, expected="RIGHT")
        item, photo = self.read()
        self.assertEqual(item["suggested"], "elbow")
        self.assertTrue(item["correct"])
        self.assertEqual(photo, self.photo)
        self.assertEqual(vision.read_frame(self.base)[1], self.next)
        self.assertNotEqual(
            preview.state(self.feed, True)["selected"], preview.state(self.feed, True)["image"]
        )
        with self.assertRaises(RuntimeError):
            self.read()
        self.assertEqual(
            station.read_choice(self.driver, self.start, self.seen, item["id"])[1], self.photo
        )
        self.driver.session = "other"
        with self.assertRaises(RuntimeError):
            station.read_choice(self.driver, self.start, set())
        with self.assertRaises(RuntimeError):
            station.validate_frame(self.feed.frame[0], "real", "other")

    def test_fail_closed(self):
        vision.snapshot(self.feed, self.base, True, answer)
        for invalid in [
            "hello",
            dict(label="walk", cue="unknown"),
            dict(label="LEFT", cue="a", cmd="run"),
            dict(label="LEFT", cue="\n"),
            dict(label="LEFT", cue="a" * 241),
        ]:
            with self.assertRaises(RuntimeError):
                vision.snapshot(self.feed, self.base, True, lambda _, v=invalid: v)
            self.assertEqual(json.loads(self.choice.read_text()), {})
        for label in ["ABSENT", "UNCERTAIN"]:
            vision.snapshot(
                self.feed, self.base, True, lambda _, v=label: dict(label=v, cue="check")
            )
            self.assertEqual(json.loads(self.choice.read_text()), {})
        vision.snapshot(self.feed, self.base, True, answer, expected="LEFT")
        self.assertFalse(self.feed.result["correct"])
        self.assertEqual(json.loads(self.choice.read_text()), {})

    def test_timeout_or_missing_camera(self):
        vision.snapshot(self.feed, self.base, True, answer)
        with patch("time.monotonic", return_value=self.start + 25):
            with self.assertRaises(RuntimeError):
                self.read()
            with self.assertRaises(RuntimeError):
                self.feed.capture()
            self.assertIsNone(preview.state(self.feed, True)["image"])
        self.feed.error = "disconnected"
        with self.assertRaises(RuntimeError):
            vision.snapshot(self.feed, self.base, True, answer)
        self.assertEqual(json.loads(self.choice.read_text()), {})

    def test_damaged_or_frozen(self):
        with self.assertRaises(RuntimeError):
            self.feed.accept(self.feed.last, self.next)
        self.feed.changed -= 10
        with self.assertRaises(RuntimeError):
            self.feed.accept(self.feed.last + 10, self.photo)
        path = self.base / "head.bin"
        path.write_bytes(path.read_bytes().replace(self.photo, self.next))
        with self.assertRaises(RuntimeError):
            vision.read_frame(self.base)
        vision.snapshot(self.feed, self.base, True, answer)
        (self.base / "choice.jpg").write_bytes(self.next)
        with self.assertRaises(RuntimeError):
            self.read()

    def test_codex_contract_offline(self):
        stub = self.base / "fake-cli"
        stub.write_text(
            "#!/bin/sh\nexec "
            + shlex.quote(sys.executable)
            + " - \"$@\" <<'STUB'\n"
            + """import json,sys,pathlib
def file(k):
    return pathlib.Path(sys.argv[sys.argv.index(k)+1])
assert file('--image').read_bytes().startswith(bytes.fromhex('ffd8ff'))
assert sys.argv.count('--image')==1 and 'read-only' in sys.argv and '--ephemeral' in sys.argv
assert 'RIGHT' in json.loads(file('--output-schema').read_text())['properties']['label']['enum']
file('--output-last-message').write_text(json.dumps({'label':'RIGHT','cue':'Can on the right.'}))
STUB
"""
        )
        stub.chmod(0o700)
        with patch("vision.shutil.which", return_value=str(stub)):
            self.assertEqual(vision.classify(self.photo), answer(None))

    def test_lease(self):
        with patch.object(g1, "BRIDGE", self.base), g1.exclusive("camera"):
            with self.assertRaises(RuntimeError), g1.exclusive("camera"):
                pass

    def test_single_preapproved_gesture(self):
        vision.snapshot(self.feed, self.base, True, answer)
        choice = self.read()
        driver = self.driver
        driver.info = {}
        driver.arm = Mock()
        driver.disarm = Mock()
        with (
            patch("station.preflight", return_value=[0] * 28),
            patch("station.check_start", return_value=[0] * 28),
            patch("builtins.input", return_value="no"),
            patch("station.collect") as collect,
        ):
            self.assertFalse(
                station.trial(driver, CASES["elbow"], self.base, choice, self.start, self.seen)
            )
            collect.assert_not_called()
            driver.arm.assert_not_called()

    def test_approved_image_to_fixed_gesture(self):
        vision.snapshot(self.feed, self.base, True, answer)
        choice = self.read()
        driver = Fake()
        driver.mode = "real"
        driver.info = {"fixture": True}
        driver.bridge = self.base
        driver.session = self.feed.session
        driver.arm = Mock()
        driver.disarm = Mock()
        driver.lo = [-2.0] * 43
        driver.hi = [2.0] * 43

        def replay(d, c, folder, baseline):
            return field.collect(
                d, c, folder, baseline, clock=lambda: d.now, sleep=d.sleep, stop=lambda: False
            )

        with (
            patch("station.preflight", return_value=[0] * 28),
            patch("builtins.input", return_value="real elbow ready"),
            patch("station.collect", side_effect=replay),
        ):
            self.assertTrue(
                station.trial(
                    driver, CASES[choice[0]["suggested"]], self.base, choice, self.start, self.seen
                )
            )
        driver.arm.assert_called_once()
        driver.disarm.assert_called_once()
        self.assertTrue(all(g["navigate_cmd"] == [0.0, 0.0, 0.0] for g in driver.sent))
        self.assertTrue(any(g["target_upper_body_pose"][0] < -0.16 for g in driver.sent[:-1]))
        self.assertEqual(driver.sent[-2]["target_upper_body_pose"], [0] * 28)
        with self.assertRaises(RuntimeError):
            self.read()

    def test_read_rgb_bridge(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("optional OpenCV")
        self.driver.cv2, self.driver.np = cv2, np
        self.driver.head_frame()
        self.assertEqual(self.driver.latest["head"][1][1].shape, (360, 640, 3))
        self.feed.accept(time.time_ns() + 100, self.next)
        self.driver.head_frame()
        self.assertEqual(self.driver.seq, 2)

    def test_capture_to_pipe(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("optional OpenCV")
        sample = cv2.imdecode(np.frombuffer(self.photo, dtype=np.uint8), 1)
        out = io.BytesIO()
        with patch("head_capture.video_device", return_value=((99, s) for s in (sample,))):
            head_capture.send("3", out)
        out.seek(0)
        self.assertEqual(vision.read_packet(out)[0], 99)

    def test_teleimager(self):
        flag = threading.Event()

        class Client:
            def __init__(self, topic, server_host, color_port):
                self.photo = self_base.photo

            def get_frame(self):
                return SimpleNamespace(jpg=self.photo)

            def close(self):
                flag.set()

        class Client208(Client):
            def __new__(cls, topic, *args, **kwargs):
                return object.__new__(cls)

            def __init__(self, camera_topic, server_host, zmq_port):
                super().__init__(camera_topic, server_host, zmq_port)

        self_base = self
        for cls in (Client, Client208):
            flag.clear()
            with (
                patch.dict(
                    sys.modules, {"teleimager.client": SimpleNamespace(TeleImageClient=cls)}
                ),
                contextlib.closing(vision.tele_frames("test", 55555, flag)) as stream,
            ):
                self.assertEqual(next(stream), (0, self.photo))
            self.assertTrue(flag.is_set())


class Control(unittest.TestCase):
    def test_permissions(self):
        self.assertEqual(station.allowed("real", False, True), {"stand"})
        self.assertEqual(station.allowed("real", True, False), {"stand"})
        self.assertEqual(station.allowed("real", True, True), {"stand", "finger", "elbow", "use"})
        self.assertIn("line", station.allowed("sim", True, True))
        with self.assertRaises(RuntimeError):
            station.StationGear("real").send(dict(navigate_cmd=[0.02, 0.0, 0.0]))

    def test_no_feedback(self):
        class Stuck(Fake):
            def snapshot(self):
                data, (state, yaw, tilt) = super().snapshot()
                state["q"] = [0] * 43
                return data, (state, yaw, tilt)

        g = Stuck()
        with (
            tempfile.TemporaryDirectory() as directory,
            self.assertRaisesRegex(RuntimeError, "did not follow"),
        ):
            field.collect(
                g,
                CASES["finger"],
                Path(directory),
                [0] * 28,
                clock=lambda: g.now,
                stop=lambda: False,
                sleep=g.sleep,
            )
        self.assertEqual(g.sent[-1]["navigate_cmd"], [0] * 3)

    def test_unitree_readings(self):
        motor = SimpleNamespace(q=0.0, dq=0.0, tau_est=0.0)
        packet = SimpleNamespace(
            motor_state=[motor] * 29,
            imu_state=SimpleNamespace(quaternion=[1, 0, 0, 0]),
            mode_machine=5,
            tick=11,
        )
        sample = Samples(29)
        sample.accept(packet)
        sample.accept(packet)
        self.assertFalse(sample.summary()["stream_seen"])
        packet.tick = 12
        sample.accept(packet)
        self.assertTrue(sample.summary()["stream_seen"])
        motor.q = float("nan")
        sample.accept(packet)
        self.assertFalse(sample.summary()["stream_seen"])
        self.assertEqual(sample.summary()["invalid"], 1)
