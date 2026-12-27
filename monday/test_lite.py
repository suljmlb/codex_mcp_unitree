"""Check Lite without a camera, lab connection, controller or account."""

import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import benchmarks
import laptop
import launcher
import lite
import vision


class LiteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)
        self.root = lite.output_directory(self.scratch)
        self.bridge = self.scratch / "bridge"
        self.bridge.mkdir()
        self.feed = vision.Feed("ssh", self.bridge, publish=False)
        self.photo = (vision.ROOT / "frames/02-left.jpg").read_bytes()
        self.feed.accept(time.time_ns(), self.photo)

    def records(self):
        return [json.loads(p.read_text()) for p in sorted(self.root.glob("*/result.json"))]

    def test_observed_courses(self):
        for course, values in (
            ("360", ["358", "1.2"]),
            ("side", ["97", "-104", "-3", "3"]),
            ("circle", ["2", "7"]),
        ):
            answers = ["4", course, "y", "y", "n", "y", *values]
            with patch("builtins.input", side_effect=answers):
                lite.course_card(self.root)
        with patch("builtins.input", side_effect=["1", "180", "n", "n", "y", "n"]):
            lite.course_card(self.root)
        records = {r["course"]: r for r in self.records()}
        self.assertEqual(records["360"]["measurements"]["turn_error_deg"], -2)
        self.assertEqual(records["side"]["measurements"]["errors_cm"], [-3, -4, -3])
        self.assertEqual(records["circle"]["measurements"]["checkpoints_in_order"], 2)
        self.assertEqual(records["circle"]["source"], "practice")
        self.assertIsNone(records["180"]["measurements"])
        self.assertFalse(records["180"]["observed_complete"])
        self.assertTrue(records["180"]["intervention"])

    def test_no_upload_without_consent(self):
        with patch("launcher.require_tools"), patch("vision.classify") as cli:
            with patch("builtins.input", side_effect=["on", "q"]):
                with self.assertRaises(benchmarks.Cancelled):
                    lite.photo_test(self.root, self.feed)
            cli.assert_not_called()
        self.assertEqual(self.records(), [])

    def test_placement_sends_no_label_and_keeps_original(self):
        with patch("launcher.require_tools"), patch("vision.classify") as cli:
            cli.return_value = dict(label="UNCERTAIN", cue="Base obscured")
            with patch("builtins.input", side_effect=["off", "c"]):
                lite.photo_test(self.root, self.feed)
            cli.assert_called_once_with(self.photo, instruction=lite.PLACEMENT, labels=lite.LABELS)
        (record,) = self.records()
        self.assertFalse(record["correct"])
        self.assertEqual(record["expected"], "OFF")
        self.assertEqual(next(self.root.glob("*/head.jpg")).read_bytes(), self.photo)
        self.assertFalse(list(self.bridge.iterdir()))

    def test_classification_cannot_publish(self):
        with patch("launcher.require_tools"), patch("vision.classify") as cli:
            cli.return_value = dict(label="LEFT", cue="Left of paper")
            with patch("builtins.input", side_effect=["1", "1", "c"]):
                launcher.single(self.root, self.feed, None)
        self.assertEqual(self.records()[0]["answer"]["label"], "LEFT")
        with self.assertRaisesRegex(RuntimeError, "Observation-only"):
            vision.snapshot(self.feed, self.root)
        self.assertFalse(list(self.bridge.iterdir()))

    def test_probe_saves_in_selected_folder(self):
        def child(args, **kwargs):
            self.assertEqual(args[3:-2], ["probe", "--interface", "eth0", "--body-only"])
            self.assertEqual(args[-2], "--report-dir")
            folder = Path(args[-1])
            self.assertEqual(folder.parent, self.root)
            body = dict(valid=50, longest_gap_s=0.01, peak_tilt_deg=2, max_body_joint_change_deg=1)
            (folder / "probe-test.json").write_text(json.dumps({"streams": {"rt/lowstate": body}}))

        with patch("launcher.probe_options", return_value=["--interface", "eth0", "--body-only"]):
            with patch("subprocess.run", side_effect=child):
                lite.sensor_check(self.root)
        self.assertIn("50 body messages", self.records()[0]["summary"])

    def test_distinct_disks_and_unreadable_store(self):
        with patch.dict(os.environ, DOCKER_HOST="unix:///run/docker.sock"):
            with patch("laptop.platform.system", return_value="Linux"):
                with patch("laptop.capture", side_effect=["/docker", "io.containerd.snapshotter"]):
                    with patch(
                        "shutil.disk_usage",
                        side_effect=[
                            SimpleNamespace(free=1e11),
                            SimpleNamespace(free=1e9),
                            PermissionError(),
                        ],
                    ):
                        with contextlib.redirect_stdout(io.StringIO()) as out:
                            laptop.storage_status()
        text = out.getvalue()
        self.assertIn("100.0 GB free", text)
        self.assertIn("1.0 GB free at /docker", text)
        self.assertIn("space unknown at /var/lib/containerd", text)
        self.assertIn("--lite", text)
