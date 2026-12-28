"""Disconnected tests. Use known data and never open DDS or SSH."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))
import dashboard
import tracking


def example():
    return [
        dict(t=t, ref=[0] * 29, actual=[0] * 29, contact=None, tilt=1, drift=None, wrist=[None] * 3)
        for t in (0, 0.02, 0.04)
    ]


class Tests(unittest.TestCase):
    def test_both_sides(self):
        rows = example()
        rows[1]["actual"][22] = 10
        self.assertGreater(tracking.score("forward", rows)["arm"], 0)
        self.assertEqual(tracking.score("left", rows)["arm"], 0)
        self.assertGreater(tracking.score("right", rows)["arm"], 0)
        self.assertEqual(tracking.parse(tracking.csv_bytes(rows)), rows)
        rows[1]["t"] = 0
        with self.assertRaises(ValueError):
            tracking.parse(tracking.csv_bytes(rows))

    def test_no_fake_reference(self):
        rows = example()
        for r in rows:
            r["ref"] = None
        result = tracking.score("forward", rows)
        for key in ("contact", "body", "arm", "drift", "wrist", "opposite"):
            self.assertIsNone(result[key])
        self.assertEqual(result["gap"], 20)

    def test_block_invalid_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = dashboard.Tracker(SimpleNamespace(host=None), "test", Path(tmp))
            for action in ("watch", "passive", "move", "activate"):
                with self.assertRaises(RuntimeError):
                    lab.action(dict(action=action, case="forward", permission=True))
            with self.assertRaises(RuntimeError):
                lab.read("../trace.csv")
            self.assertEqual(lab.runs, {})

    def test_preserve_failure(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(dashboard, "runtime", side_effect=RuntimeError("Unavailable")),
        ):
            lab = dashboard.Tracker(None, "test", Path(tmp))
            uid = lab.action(dict(action="simulation", case="left"))["id"]
            lab.job.join(2)
            self.assertEqual(lab.runs[uid]["status"], "interrupted")
            self.assertIsNone(lab.busy)
            self.assertEqual(dashboard.Tracker(None, "test", Path(tmp)).runs, lab.runs)


if __name__ == "__main__":
    unittest.main()
