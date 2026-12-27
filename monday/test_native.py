"""Disconnected regression tests. Never initialize a G1 channel or start physical control."""

import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import g1_profile
import native
import native_link
import native_operator
import native_stage
from vision import ROOT


class NativeTests(unittest.TestCase):
    def profile(self):
        return dict(
            ENV_TYPE="real",
            ROBOT_TYPE="g1_29dof",
            NUM_JOINTS=29,
            NUM_MOTORS=29,
            MOTOR2JOINT=list(range(29)),
            JOINT2MOTOR=list(range(29)),
            MOTOR_KP=[150, 150, 150, 200, 40, 40] * 2
            + [250] * 3
            + [100, 100, 40, 40, 20, 20, 20] * 2,
            MOTOR_KD=[2, 2, 2, 4, 2, 2] * 2 + [5, 5, -5] + [5, 5, 2, 2, 2, 2, 2] * 2,
        )

    def test_profile_cannot_silently_accept_negative_or_invent_a_gain(self):
        for answers in ([""], ["-5"], ["nan"], ["3"], ["5", "no"]):
            with self.assertRaises((RuntimeError, ValueError)):
                g1_profile.approved(self.profile(), Mock(side_effect=answers))
        original = self.profile()
        result = g1_profile.approved(original, Mock(side_effect=["5", "profile verified"]))
        self.assertEqual(result["MOTOR_KD"][14], 5)
        self.assertEqual(original["MOTOR_KD"][14], -5)
        original["JOINT2MOTOR"].reverse()
        with self.assertRaises(RuntimeError):
            g1_profile.approved(original, Mock())

    def test_bootstrap_never_opens_hardware(self):
        with (
            patch.object(sys, "argv", ["native.py"]),
            patch("native.platform.system", return_value="Linux"),
            patch("native.platform.machine", return_value="x86_64"),
            patch("native.os.getuid", return_value=111),
            patch("native.install", return_value=Path("/private/python")),
            patch("native.build", return_value=Path("/work")),
            patch("native.subprocess.run") as run,
            patch.dict("os.environ", {}, clear=True),
        ):
            native.main()
        self.assertEqual(run.call_args.args[0][-1], "sim")
        self.assertIn("-I", run.call_args.args[0])
        self.assertEqual(run.call_count, 1)

    def test_staged_policy_and_safety(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(native_stage, "WORK", Path(tmp)):
            base = native_stage.build()
            tree = base / "cpu/decoupled_wbc/control"
            self.assertNotIn("import torch", (tree / native_stage.LOWER).read_text())
            self.assertNotIn("ReleaseMode(", (tree / native_stage.PROCESSOR).read_text())
            self.assertIn("handle_violations", (tree / native_stage.ENV).read_text())
            self.assertIn(
                "approved(wbc_config)", (tree / "main/teleop/run_g1_control_loop.py").read_text()
            )
            self.assertTrue((tree / "g1_profile.py").is_file())
            (tree / native_stage.LOWER).write_text("changed")
            with self.assertRaises(RuntimeError):
                native_stage.build()

    def test_mode_or_missing_state_stops_probe(self):
        body = dict(
            last_mode_machine=5, stream_seen=True, invalid=0, peak_tilt_deg=1, longest_gap_s=0.01
        )
        report = dict(interface="eth0", streams={"rt/lowstate": body, "rt/secondary_imu": body})
        settings = dict(INTERFACE="eth0", UNITREE_LEGGED_CONST={"MODE_MACHINE": 5})
        native_operator.check_probe(report, settings, False)
        with self.assertRaises(RuntimeError):
            native_operator.check_probe(report, settings, True)
        body["last_mode_machine"] = 0
        with self.assertRaises(RuntimeError):
            native_operator.check_probe(report, settings, False)

    @unittest.skipUnless(sys.platform == "linux", "Linux local transport")
    def test_single_peer_no_reconnection(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(native_link, "endpoint", return_value=Path(tmp) / "test.sock"),
            native_link.listener() as server,
        ):
            pipe = native_link.Link(server, {"hello": True})
            with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
                client.connect(str(native_link.endpoint()))
                self.assertIsNone(pipe.poll())
                self.assertEqual(native_link.receive(client), {"hello": True})
                client.send(native_link.encode({"g1_task": {"op": "abort"}}))
                self.assertEqual(pipe.poll()["g1_task"]["op"], "abort")
            with self.assertRaises(RuntimeError):
                pipe.poll()
            self.assertTrue(pipe.lost)
            self.assertIsNone(pipe.poll())

    def test_operator_panel_offers_only_guarded_native_tasks(self):
        from tasks import Session

        d = native_link.NativeGear("real")
        s = Session(d, None)
        self.assertEqual(s.options(), ["check"])
        s.proof = "confirmed"
        d.with_hands = False
        self.assertEqual(s.options(), ["check", "routes"])
        d.with_hands = True
        self.assertEqual(s.options(), ["check", "routes", "park"])
        s.parked = True
        self.assertEqual(s.options(), ["unpark", "live"])

    def test_manifest_only_cpu(self):
        packages = json.loads((ROOT / "native-linux.json").read_text())
        self.assertTrue(
            {"pin", "python", "numpy", "onnxruntime", "mujoco", "cyclonedds"} <= packages.keys()
        )
        for name, (url, digest) in packages.items():
            self.assertNotIn("cuda", name)
            self.assertTrue(url.startswith("https://"))
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
