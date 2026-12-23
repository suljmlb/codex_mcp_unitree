"""Offline only. No test starts ROS or sends robot messages."""

import csv
import io
import json
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import field
from course import CASES, ELBOW, INDEX, RATE, reference
from gear_ros import (
    POLICY,
    SAFETY,
    STATE,
    WEIGHTS,
    Gear,
    check_config,
    goal_for,
    healthy,
    model_info,
    orientation,
    payload,
    unpack,
)
from results import measure, tape_score, tracking


def trace(case):
    result = []
    for i in range(math.ceil(case.duration * RATE) + 1):
        r = reference(case, i / RATE)
        result.append(
            field.table_row(
                case, r.t, math.remainder(179 + r.yaw_deg, 360), 2, 7 + r.delta_deg
            )
        )
    return result


def state(now):
    return {
        STATE: (
            now,
            dict(q=[0] * 43, dq=[0] * 43, floating_base_pose=[0, 0, 0, 1, 0, 0, 0]),
        ),
        "head": (now, (int(now * 1e9), None)),
        POLICY: (now, dict(timestamp=now, use_policy_action=True)),
        SAFETY: (now, dict(timestamp=now, joint_safety_ok=True)),
    }


class Paths(unittest.TestCase):
    def test_integral(self):
        for c in CASES.values():
            x = y = angle = 0.0
            for row in trace(c):
                r = reference(c, row["t"])
                self.assertLessEqual(abs(r.vx), 0.15)
                self.assertLessEqual(abs(r.wz), 0.201)
                x += r.vx * math.cos(angle + r.wz / (2 * RATE)) / RATE
                y += r.vx * math.sin(angle + r.wz / (2 * RATE)) / RATE
                angle += r.wz / RATE
            end = reference(c, c.duration)
            self.assertAlmostEqual(x, end.x, places=4)
            self.assertAlmostEqual(y, end.y, places=4)
            self.assertAlmostEqual(math.degrees(angle), c.turn, places=3)
            self.assertEqual((end.vx, end.wz, end.delta_deg), (0, 0, 0))
        self.assertAlmostEqual(reference(CASES["arc"], 100).y, 0.75)
        self.assertAlmostEqual(reference(CASES["arc"], 100).x, 0.75)

    def test_closed_circle_requires_motion_and_direction(self):
        for name in ("ccw", "cw"):
            c = CASES[name]
            stats = tracking(c, trace(c))
            self.assertEqual(stats["net_yaw_deg"], c.turn)
            self.assertEqual(tape_score(c, stats, 6, 8, 2, 3)["screen"], "within")
            self.assertEqual(tape_score(c, stats, 0, 0, 0, 0)["screen"], "outside")
            self.assertEqual(
                tape_score(c, stats, 0, 0, 0, 3, True)["screen"], "outside"
            )
            self.assertEqual(tape_score(c, stats, 20, 0, 0, 3)["screen"], "outside")
            for rotation in (0, -1):
                rows = trace(c)
                for row in rows:
                    row["yaw"] *= rotation
                self.assertEqual(
                    tape_score(c, tracking(c, rows), 0, 0, 0, 3)["screen"], "outside"
                )

    def test_foot_marks(self):
        args = SimpleNamespace(
            feet=[65, 75, 85, 75],
            x=None,
            y=None,
            heading=None,
            intervention=False,
            gates=None,
            offsets=None,
        )
        result = measure(CASES["arc"], args)
        self.assertEqual(result["heading_deg"], 90)
        self.assertEqual(result["endpoint_error_cm"], 0)
        self.assertEqual(result["screen"], "unscored")
        args.feet = [85, 75, 65, 75]
        self.assertEqual(measure(CASES["arc"], args)["heading_deg"], -90)
        args.feet = [0, 0, 0, 0]
        with self.assertRaises(ValueError):
            measure(CASES["stand"], args)
        args.feet = [6, 18, 6, -2]
        with self.assertRaises(ValueError):
            measure(CASES["ccw"], args)
        args.gates = 3
        self.assertEqual(measure(CASES["ccw"], args)["endpoint_error_cm"], 10)
        args.offsets = [10, 21, 10]
        with self.assertRaises(ValueError):
            measure(CASES["ccw"], args)

    def test_stationary(self):
        for c in (CASES["elbow"], CASES["finger"]):
            rows = trace(c)
            self.assertEqual(tracking(c, rows)["gain"], 1.0)
            for row in rows:
                row["angle"] = 0
            self.assertEqual(
                tape_score(c, tracking(c, rows), 0, 0, 0, 0)["screen"], "outside"
            )

    def test_bad_data(self):
        c = CASES["line"]
        a = trace(c)
        for data in (
            a[:-20],
            a[:2] + a[22:],
            a[:10] + a[2:],
            a[:3] + [dict(a[3], yaw=math.nan)] + a[4:],
        ):
            with self.assertRaises(ValueError):
                tracking(c, data)
        with self.assertRaises(ValueError):
            tape_score(c, tracking(c, a), math.nan, 0, 0, 0)


class Guard(unittest.TestCase):
    def test_model(self):
        names = (
            [f"motor_{j}" for j in range(28)]
            + [ELBOW]
            + [
                f"{s}_hand_{digit}_{j}_joint"
                for s in ("left", "right")
                for digit, n in (("thumb", 3), ("middle", 2), ("index", 2))
                for j in range(n)
            ]
        )
        m = SimpleNamespace(
            joint_names=list(reversed(names)),
            dof_index=names.index,
            get_joint_group_indices=lambda k: (
                range(15, 43) if k == "upper_body" else range(15)
            ),
        )
        self.assertEqual(model_info(m)[0], names)
        m.joint_names.pop()
        with self.assertRaises(RuntimeError):
            model_info(m)

    def test_config(self):
        cfg = dict(
            wbc_version="gear_wbc",
            wbc_policy_class="G1DecoupledWholeBodyPolicy",
            with_hands=True,
            enable_waist=False,
            wbc_model_path=",".join(WEIGHTS),
            interface="eth0",
            control_frequency=50,
        )
        check_config(cfg, "real", ["eth0"])
        for key, value in (
            ("with_hands", False),
            ("interface", "lo"),
            ("wbc_model_path", "unexpected"),
            ("wbc_version", "other"),
            ("env_type", "sim"),
            ("enable_waist", True),
        ):
            with self.assertRaises(RuntimeError):
                check_config(dict(cfg, **{key: value}), "real", ["lo", "eth0"])
        with self.assertRaises(RuntimeError):
            check_config(cfg, "sim", ["eth0"])

    def test_bad_status(self):
        for k in ("head", STATE, POLICY, SAFETY):
            data = state(5.0)
            healthy(data, 5.0)
            data[k] = (4, data[k][1])
            with self.assertRaises(RuntimeError):
                healthy(data, 5.0)
        for k, field_name, value in (
            (SAFETY, "joint_safety_ok", False),
            (POLICY, "use_policy_action", False),
            (SAFETY, "timestamp", 4.0),
            (STATE, "q", [math.nan] * 43),
        ):
            data = state(5.0)
            data[k][1][field_name] = value
            with self.assertRaises(RuntimeError):
                healthy(data, 5.0)
        with self.assertRaises(RuntimeError):
            orientation([0] * 7)

    def test_reject_wrist_topic(self):
        with self.assertRaisesRegex(RuntimeError, "head RGB"):
            Gear("real", "/left_wrist/color/image_raw")

    def test_conflict(self):
        g = Gear("sim", "head")
        g.node = SimpleNamespace(
            count_publishers=lambda k: 1, count_subscribers=lambda k: 1
        )
        with self.assertRaises(RuntimeError):
            g.check_graph(False)

    def test_bounded_packet(self):
        for c in CASES.values():
            g = goal_for(c, reference(c, 6), 4, [ELBOW, INDEX] + [None] * 26, [0] * 28)
            self.assertEqual(g["target_time"], 4.04)
            if c.joint:
                self.assertEqual(sum(a != 0 for a in g["target_upper_body_pose"]), 1)
                self.assertEqual(g["navigate_cmd"], [0, 0, 0])
            else:
                self.assertNotIn("target_upper_body_pose", g)


class Fake:
    def __init__(self):
        self.now = 0.0
        self.pub = True
        self.names = [ELBOW, INDEX] + [f"j{i}" for i in range(41)]
        self.upper_names = self.names[:28]
        self.cv2 = SimpleNamespace(imwrite=lambda *args: True)
        self.sent = []

    def sleep(self, elapsed):
        self.now += elapsed

    def check_graph(self, writing):
        pass

    def send(self, msg):
        assert self.pub
        self.sent.append(msg)

    def snapshot(self):
        data = state(self.now)
        s = data[STATE][1]
        g = self.sent[-1] if self.sent else {}
        s["navigate_command"] = g.get("navigate_cmd", [0, 0, 0])
        s["action"] = g.get("target_upper_body_pose", [0] * 28) + [0] * 15
        s["q"] = s["action"]
        return data, healthy(data, self.now)


class Execution(unittest.TestCase):
    def collect(self, g, c, stop=lambda: False):
        with tempfile.TemporaryDirectory() as temp:
            return field.collect(
                g,
                c,
                Path(temp),
                [0] * 28,
                stop=stop,
                clock=lambda: g.now,
                sleep=g.sleep,
            )

    def test_trial_score_ledger(self):
        with tempfile.TemporaryDirectory() as td, redirect_stdout(io.StringIO()):
            root = Path(td)
            c = CASES["ccw"]
            folder, meta = field.folder_for(root, c, "synthetic")
            with (folder / "samples.csv").open("x", newline="") as stream:
                rows = trace(c)
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            args = SimpleNamespace(
                x=None,
                y=None,
                heading=None,
                feet=[6, 18, 6, -2],
                gates=3,
                offsets=None,
                intervention=False,
            )
            with self.assertRaises(ValueError):
                field.score(folder, args)
            meta.update(status="complete")
            field.save(folder / "trial.json", meta)
            field.score(folder, args)
            self.assertEqual(
                json.loads((folder / "score.json").read_text())["tape"]["screen"],
                "within",
            )
            with self.assertRaises(ValueError):
                field.score(folder, args)
            for operation in ("check", "run"):
                folder, meta = field.folder_for(root, c, "synthetic")
                meta.update(status="aborted", operation=operation)
                field.save(folder / "trial.json", meta)
            field.ledger(root)
            with (root / "ledger.csv").open() as f:
                entries = list(csv.DictReader(f))
            self.assertEqual([r["status"] for r in entries], ["complete", "aborted"])
            self.assertEqual(entries[1]["screen"], "unscored")

    def test_line_and_stop(self):
        g = Fake()
        self.collect(g, CASES["line"])
        self.assertTrue(any(x["navigate_cmd"][0] > 0.14 for x in g.sent))
        self.assertEqual(g.sent[-1]["navigate_cmd"], [0] * 3)

    def test_sensor_loss_and_interruption(self):
        for manual in (True, False):
            g = Fake()

            def abort(g=g, manual=manual):
                if g.now < 4:
                    return False
                if manual:
                    return True
                raise RuntimeError("Lost state")

            with self.assertRaises((RuntimeError, InterruptedError)):
                self.collect(g, CASES["ccw"], abort)
            self.assertEqual(g.sent[-1]["navigate_cmd"], [0] * 3)
            self.assertGreater(g.sent[-2]["navigate_cmd"][0], 0)

    def test_stand_is_passive(self):
        g = Fake()
        g.pub = None
        self.collect(g, CASES["stand"])
        self.assertFalse(g.sent)

    def test_joints(self):
        for key in ("finger", "elbow"):
            self.assertAlmostEqual(
                self.collect(Fake(), CASES[key])["gain"], 1.0, places=2
            )

    def test_head_frames(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("Requires optional camera stack")
        g = Gear("sim", "head")
        g.np, g.cv2 = np, cv2
        stamp = SimpleNamespace(sec=1, nanosec=1)
        msg = SimpleNamespace(
            header=SimpleNamespace(stamp=stamp),
            height=2,
            width=2,
            step=8,
            encoding="rgb8",
            data=bytes(range(16)),
        )
        g.camera(msg)
        image = g.latest["head"][1][1]
        self.assertEqual(image[1, 0].tolist(), [10, 9, 8])
        with self.assertRaisesRegex(RuntimeError, "repeated"):
            g.camera(msg)
        stamp.sec += 1
        msg.data = bytes(16)
        with self.assertRaisesRegex(RuntimeError, "Blank"):
            g.camera(msg)
        stamp.sec += 1
        msg.data = bytes(range(16))
        g.last_change -= 1
        with self.assertRaisesRegex(RuntimeError, "Frozen"):
            g.camera(msg)

    def test_codec(self):
        try:
            import msgpack
            import msgpack_numpy as mnp
            import numpy as np
        except ImportError:
            self.skipTest("Requires optional MessagePack stack")
        g = Gear("sim", "head")
        g.wire = SimpleNamespace
        g.pub = Mock()
        expected = goal_for(CASES["line"], reference(CASES["line"], 5), 2, [], [])
        g.send(expected)
        raw = payload(g.pub.publish.call_args[0][0].data)
        self.assertEqual(msgpack.unpackb(raw, object_hook=mnp.decode), expected)
        for dtype in (np.float32, np.float64):
            msg = msgpack.packb({"q": np.arange(43, dtype=dtype)}, default=mnp.encode)
            self.assertEqual(list(unpack(msg)["q"]), list(range(43)))
        with self.assertRaises(RuntimeError):
            unpack(msgpack.packb({b"nd": True, b"type": "O", b"data": b"x"}))


if __name__ == "__main__":
    unittest.main()
