"""Disconnected checks in the private MuJoCo Python. No ONNX weights required."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from sonic_sim import HZ, SECONDS, SimulationPanel, Sonic, reference, verified
from tracking import save


class Fixture:
    def __init__(self, output):
        self.output = output

    def run(self, _, inputs):
        self.obs = inputs["obs_dict"].copy()
        return [self.output]


class Tests(unittest.TestCase):
    def test_pause_and_stop_do_not_advance_physics(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            draws = []
            panel = SimulationPanel(folder, lambda data, index: draws.append(index))
            save(folder, "command.json", dict(action="sim-pause", seq=1))

            def tick():
                if draws:
                    live = json.loads((folder / "live.json").read_text())
                    self.assertEqual((live["phase"], live["t"], live["ack"]), ("paused", 2, 1))
                    save(folder, "command.json", dict(action="sim-stop", seq=2))

            panel.pace = tick
            self.assertFalse(panel.advance(100, None))
            self.assertEqual(draws, [450])
            self.assertEqual(panel.reason, "stop")
            self.assertEqual(json.loads((folder / "live.json").read_text())["phase"], "damping")

    def test_timeout_ends_a_paused_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            panel = SimulationPanel(folder, None)
            panel.deadline = 0
            save(folder, "command.json", dict(action="sim-pause", seq=1))
            self.assertFalse(panel.advance(0, None))
            self.assertEqual(panel.reason, "timeout")

    def test_reference_bounds(self):
        for case, indices, signs in [
            ("left", [16], [1]),
            ("right", [23], [-1]),
            ("forward", [15, 22], [-1, -1]),
        ]:
            q, dq = reference(case, np.zeros(29))
            self.assertEqual(q.shape, (SECONDS * HZ + 1, 29))
            self.assertEqual(np.flatnonzero(np.any(q != 0, axis=0)).tolist(), indices)
            np.testing.assert_allclose(np.degrees(q[400, indices]), 20 * np.array(signs))
            self.assertFalse(q[:101].any() or q[700:].any())
            self.assertLessEqual(np.degrees(abs(dq)).max(), 7.5 + 1e-6)
        with self.assertRaises(ValueError):
            reference("walk", np.zeros(29))

    def test_assembly(self):
        p = Sonic.__new__(Sonic)
        p.rest = np.zeros(29)
        p.order = np.roll(np.arange(29), 3)
        p.scale = np.ones(29)
        p.encoder = Fixture(np.ones((1, 64)))
        p.decoder = Fixture(np.arange(29)[None, :])
        ref = p.reset("left")
        pose = SimpleNamespace(
            qpos=np.zeros(36), qvel=np.zeros(35), xmat=np.array([np.eye(3).ravel()] * 2)
        )
        target = p.infer(pose, 100)
        np.testing.assert_array_equal(target[p.order], np.arange(29))
        enc = p.encoder.obs[0]
        self.assertEqual(enc.shape, (1751,))
        np.testing.assert_allclose(enc[4:294].reshape(10, 29), ref[100:150:5, p.order])
        np.testing.assert_array_equal(enc[584:590], [1, 0, 0, 1, 0, 0])
        self.assertFalse(enc[644:].any())
        pose.qvel[3] = 1.25
        p.infer(pose, 101)
        dec = p.decoder.obs[0]
        self.assertEqual(dec.shape, (994,))
        self.assertEqual(dec[91], 1.25)
        np.testing.assert_array_equal(dec[-59:-30], np.arange(29))
        np.testing.assert_array_equal(dec[-3:], [0, 0, -1])
        p.reset("right")
        self.assertEqual(len(p.history), 0)
        self.assertFalse(p.action.any())

    def test_model_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model_encoder.onnx"
            path.write_bytes(b"incorrect checkpoint")
            with self.assertRaises(RuntimeError):
                verified(path)


if __name__ == "__main__":
    unittest.main()
