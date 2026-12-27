"""Safety and geometry regressions with no network, robot or GPU."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import task_guard
import tasks
from mcp_link import validate_points
from transfer import Transfer
from vision import ROOT

try:
    import can_vision
    import cv2
    import numpy as np
except ImportError:
    cv2 = None


class Gate(unittest.TestCase):
    def test_park_is_bounded_and_hands_fixed(self):
        names = list(
            reversed(
                list(task_guard.PARK)
                + list(task_guard.HAND)
                + [n.replace("left", "right") for n in task_guard.HAND]
            )
        )
        base = [task_guard.REST_ARMS.get(n, 0.0) for n in names]
        park = task_guard.ParkPath("park", names, base)
        expected = [task_guard.PARK.get(n, 0.0) for n in names]
        for x, y in zip(park.sample(5)[1], expected):
            self.assertAlmostEqual(x, y)
        self.assertEqual(task_guard.ParkPath("unpark", names, expected).sample(0)[1], expected)
        with self.assertRaises(ValueError):
            task_guard.ParkPath("park", names, expected)
        with self.assertRaises(ValueError):
            task_guard.ParkPath("park", names, [0.1] * 28)

    def test_generated_trial_requires_live_peer(self):
        d = SimpleNamespace(mode="real", with_hands=True)
        session = tasks.Session(d, Path("."))
        self.assertEqual(session.options(), ["check"])
        session.proof = "verified"
        self.assertIn("park", session.options())
        self.assertNotIn("plan", session.options())
        session.parked = True
        self.assertEqual(session.options(), ["unpark", "live", "plan"])
        session.profile = {"source": "rgb-simulation"}
        self.assertNotIn("mcp", session.options())
        session.empty = [0.0] * 7
        self.assertIn("mcp", session.options())
        for op in ("short", "walk", "teach", "check", "pick", "plan", "live"):
            with self.assertRaises(RuntimeError):
                session.attempt(op)

    def test_grip_cannot_substitute_empty_hand(self):
        path = object.__new__(Transfer)
        empty = [0.0, 0.28, 1.0, -0.30, -1.0, -0.30, -1.0]
        loaded = [0.0, 0.08, 0.85, -0.22, -1.0, -0.22, -1.0]
        path.profile = dict(
            source="rgb-simulation",
            poses={"closed": {"measured": [0.0] * 7 + loaded}},
            validation={"empty": {"closure_rad": empty, "lower_rad": empty}},
        )
        with self.assertRaises(RuntimeError):
            path.grip(dict(close=loaded, lower=empty))
        path.grip(dict(close=empty, lower=empty))
        for phase in ("lift", "lower", "support"):
            path.loaded(loaded, phase)
            for i in (1, 3, 5):
                wrong = loaded.copy()
                wrong[i] = empty[i]
                with self.assertRaises(RuntimeError):
                    path.loaded(wrong, phase)

    def test_reject_bad_coordinates(self):
        for arg in (None, [[0, 1]], [[1, True], [4, 5]], [[0, 1], [1.0, 1]], [[1, 9], [1, 1001]]):
            with self.assertRaises(RuntimeError):
                validate_points(arg)


@unittest.skipUnless(cv2, "OpenCV required")
class Camera(unittest.TestCase):
    def setUp(self):
        self.bench = can_vision.layout(367, -40, 760)
        self.image = cv2.imread(str(ROOT / "can-example.jpg"))
        c, s = np.cos(0.934), np.sin(0.934)
        self.pose = (
            np.array([0.0775, 0.0164, 1.2157]),
            np.array([[0, -s, c], [-1, 0, 0], [0, -c, -s]]),
        )

    def test_pick_and_landing(self):
        scene = can_vision.locate(self.image, self.bench, self.pose)
        np.testing.assert_allclose(scene["pick"], [0.34, 0.17], atol=0.002)
        site = can_vision.select(self.image, self.bench, scene, [250, 560], [507, 610])
        self.assertLess(abs(site[0] - 0.36), 0.015)
        for obj, goal in (([530, 492], [505, 595]), ([249, 555], [100, 600])):
            with self.assertRaises(RuntimeError):
                can_vision.select(self.image, self.bench, scene, obj, goal)
        for moved in (dict(pick=[0.35, 0.17]), dict(corners=np.array(scene["corners"]) + 12)):
            with self.assertRaises(RuntimeError):
                can_vision.confirm(dict(scene, **moved), scene)

    def test_clutter_and_ambiguity(self):
        empty = self.image.copy()
        empty[:, 80:220] = 150
        extra = self.image.copy()
        extra[60:150, 510:580] = (10, 10, 220)
        occupied = self.image.copy()
        occupied[201:242, 310:360] = 0
        for bad in (
            cv2.flip(self.image, 1),
            empty,
            extra,
            occupied,
            self.image[:240],
            self.image[::2, ::2],
        ):
            with self.assertRaises(RuntimeError):
                can_vision.locate(bad, self.bench, self.pose)

    def test_wrong_fixture_or_camera(self):
        with self.assertRaises(RuntimeError):
            can_vision.layout(367, -40, 765, 58, 145)
        with self.assertRaises(RuntimeError):
            can_vision.locate(self.image, self.bench, (self.pose[0] + [0, 0.1, 0], self.pose[1]))
