"""Disconnected guard, menu and observer tests. No camera, robot, downloads or account."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import benchmarks
import episode_log
import laptop
import lite
import live_channel
import live_launcher
import mcp_agent
import one_arm
import task_guard
import vision


class LayoutTests(unittest.TestCase):
    def test_only_virtual_configuration(self):
        for side, part in (("", "arm"), ("auto", "arm"), ("right", ""), ("left", "elbow")):
            with self.assertRaises(RuntimeError):
                one_arm.Rehearsal(side, part)
        spec = one_arm.Rehearsal("right", "arm")
        with self.assertRaises(ValueError):
            task_guard.Receiver(None, "real", rehearsal=spec)
        with self.assertRaises(RuntimeError):
            one_arm.joints(SimpleNamespace(mode="real", rehearsal=spec))
        with self.assertRaises(RuntimeError):
            live_launcher.start(None, None, False, spec)
        for selection in ["left", "right", "arm", "", "hand"]:
            with patch("builtins.input", return_value=selection), self.assertRaises(RuntimeError):
                laptop.physical_setup()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaises(RuntimeError):
                with live_channel.invitation(folder, "real", "a" * 32, "ssh", rehearsal=spec):
                    self.fail("Physical invitation created")
            self.assertFalse(list(folder.iterdir()))
            with self.assertRaises(RuntimeError):
                episode_log.Episode(folder, "real", spec.record())

    def test_native_only_menu_chooses_available_side(self):
        for side in ("left", "right"):
            for missing in ("arm", "hand"):
                with (
                    patch.dict(os.environ, G1_NATIVE_TREE="example"),
                    patch("builtins.input", side_effect=["7", side, missing]),
                    patch("mcp_agent.runtime", return_value="python"),
                    patch("live_launcher.start") as start,
                ):
                    mcp_agent.menu(None)
                    spec = one_arm.Rehearsal(side, missing)
                    start.assert_called_once_with("python", None, True, rehearsal=spec)
                    self.assertTrue(all(n.startswith(spec.other + "_") for n in spec.removed))
                    with tempfile.TemporaryDirectory() as tmp:
                        folder = Path(tmp)
                        ep = episode_log.Episode(folder, "sim", spec.record())
                        ep.finish("Stopped")
                        self.assertEqual(
                            json.loads((folder / "episode.json").read_text())["rehearsal"],
                            spec.record(),
                        )
                        self.assertIn(
                            json.dumps(spec.record()), (folder / "replay.html").read_text()
                        )
        with (
            patch.dict(os.environ, G1_NATIVE_TREE=""),
            patch("builtins.input", side_effect=["7", "q"]),
            patch("mcp_agent.runtime") as runtime,
        ):
            with self.assertRaises(benchmarks.Cancelled):
                mcp_agent.menu(None)
            runtime.assert_not_called()

    def test_wrong_side_and_unavailable_actions_stop(self):
        spec = one_arm.Rehearsal("right", "hand")
        arm, hand, sign = one_arm.joints(SimpleNamespace(mode="sim", rehearsal=spec))
        self.assertEqual(sign, -1)
        self.assertTrue(all(name.startswith("right_") for name in arm + hand))
        names = ["body"] * 15 + list(task_guard.PARK) + list(hand)
        model = SimpleNamespace(
            joint_names=names,
            lower_joint_limits=[-3] * 36,
            upper_joint_limits=[3] * 36,
            get_joint_group_indices=lambda _: range(15, 36),
        )
        env = SimpleNamespace(
            simulated_hand="right",
            with_hands=False,
            get_joint_safety_status=lambda: True,
            safety_monitor=SimpleNamespace(startup_complete=True),
        )
        base = [task_guard.PARK.get(n, 0) for n in names[15:]]

        class Command(list):
            def __setitem__(self, index, value):
                super().__setitem__(index, [value] * 3)

        policy = SimpleNamespace(
            lower_body_policy=SimpleNamespace(
                cmd=Command([0] * 3),
                use_policy_action=True,
                set_use_teleop_policy_cmd=lambda _: None,
            ),
            upper_body_policy=SimpleNamespace(last_action={"target_upper_body_pose": base}),
        )
        obs = dict(q=[0] * 36, dq=[0] * 36, floating_base_pose=[0, 0, 0, 1, 0, 0, 0])
        for kind, error in (
            ("walk", "Stationary"),
            ("park", "Stationary"),
            ("pick", "Stationary"),
            ("live", "Unexpected joint"),
        ):
            guard = task_guard.Receiver(model, "sim", rehearsal=spec)
            guard.proof = True
            invalid = base.copy()
            invalid[0] += 0.001
            request = dict(
                epoch=guard.epoch,
                mode="sim",
                task=kind,
                id="a" * 32,
                stamp=1,
                seq=0,
                op="begin",
                speed=0,
                upper=invalid,
            )
            result = guard.step(dict(g1_task=request), 1, policy, env, obs)
            self.assertIn(error, guard.fault)
            self.assertEqual(result["target_upper_body_pose"], base)
        with self.assertRaisesRegex(ValueError, "joint layout"):
            task_guard.Receiver(model, "sim", rehearsal=one_arm.Rehearsal("left", "hand"))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.photos = sorted((vision.ROOT / "frames").glob("*.jpg"))[:2]
        self.answers = ["practice", "right", *map(str, self.photos), "behind"]

    def test_cancel_save_only_and_duplicate(self):
        with patch("vision.classify") as ask:
            with (
                patch("builtins.input", side_effect=[*self.answers, "q"]),
                self.assertRaises(benchmarks.Cancelled),
            ):
                lite.lift_review(self.root)
            with (
                patch(
                    "builtins.input",
                    side_effect=["practice", "left", str(self.photos[0]), str(self.photos[0])],
                ),
                self.assertRaisesRegex(RuntimeError, "distinct"),
            ):
                lite.lift_review(self.root)
            self.assertFalse(list(self.root.iterdir()))
            with patch("builtins.input", side_effect=[*self.answers, "s"]):
                lite.lift_review(self.root)
            ask.assert_not_called()
            record = json.loads(next(self.root.glob("*/result.json")).read_text())
            self.assertIsNone(record["correct"])
            self.assertEqual(record["source"], "practice")
            self.assertEqual(record["side"], "right")

    def test_two_images_blinded(self):
        def fake(cmd, **kwargs):
            folder = Path(kwargs["cwd"])
            files = [Path(cmd[i + 1]) for i, x in enumerate(cmd) if x == "--image"]
            self.assertEqual([p.read_bytes() for p in files], [p.read_bytes() for p in self.photos])
            self.assertEqual(
                {p.name for p in folder.iterdir()}, {"head.jpg", "later.jpg", "schema.json"}
            )
            self.assertEqual(cmd[-1], lite.LIFT)
            (folder / "result.json").write_text(
                json.dumps({"label": "TOGETHER", "cue": "Example cue"})
            )
            return SimpleNamespace(returncode=0)

        with (
            patch("builtins.input", side_effect=[*self.answers, "c"]),
            patch("launcher.require_tools"),
            patch("shutil.which", return_value="mock"),
            patch("subprocess.run", side_effect=fake),
        ):
            lite.lift_review(self.root)
        record = json.loads(next(self.root.glob("*/result.json")).read_text())
        self.assertIs(record["correct"], False)
        self.assertEqual(record["expected"], "BEHIND")
