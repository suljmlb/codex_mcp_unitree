"""Local console regression tests. No ROS node, real camera or robot commands."""

import http.client
import json
import math
import os
import shlex
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import field
import lab
import lab_http
from course import CASES
from results import save

SETUP = dict(
    case="ccw",
    mode="demo",
    head="/head/rgb",
    title="Lab #2",
    description="Floor tape\nRepeat 'left' & right $(ignored) <demo>",
)


class Console(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "kit with spaces" / "runs"
        self.root.mkdir(parents=True)
        self.config = self.root / ".lab"
        for module in (lab, lab_http):
            paths = patch.multiple(module, RUNS=self.root, CONFIG=self.config)
            paths.start()
            self.addCleanup(paths.stop)
        self.addCleanup(lab_http.trace.cache_clear)

    def test_plan_data_never_enters_command(self):
        with patch.object(lab, "BASE", self.root.parent):
            plan = lab.create_plan(SETUP)
        parts = shlex.split(plan["command"])
        self.assertEqual(
            parts,
            [
                "python3",
                str(self.root.parent / "lab.py"),
                "run",
                "demo",
                "ccw",
                plan["id"],
            ],
        )
        self.assertEqual(lab.resolve_plan(plan["id"], "demo", "ccw"), SETUP)
        with self.assertRaises(ValueError):
            lab.resolve_plan(plan["id"], "real", "ccw")
        doc = self.config / "plans" / (plan["id"] + ".json")
        saved = lab.read(doc)
        saved["setup"]["case"] = "line"
        save(doc, saved)
        with self.assertRaisesRegex(ValueError, "changed"):
            lab.resolve_plan(plan["id"], "demo", "line")

    def test_setup_validation(self):
        for k, v in (
            ("mode", "robot"),
            ("case", "ccw && cmd"),
            ("head", "/right_wrist/rgb"),
            ("head", "bad topic"),
            ("title", "A\nB"),
            ("description", "x" * 1201),
            ("head", "/camera/../head"),
            ("title", 3),
            ("other", "unexpected"),
        ):
            with self.assertRaises(ValueError):
                lab.create_plan(dict(SETUP, **{k: v}))
        with self.assertRaises(ValueError):
            lab.resolve_plan("../outside", "demo", "ccw")
        with self.assertRaisesRegex(RuntimeError, "server|terminal"):
            lab.get_service()

    def test_linux_open_and_headless(self):
        with (
            patch.object(lab.sys, "platform", "linux"),
            patch.dict(os.environ, {}, clear=True),
            patch.object(lab.shutil, "which", return_value="/bin/xdg-open"),
            patch.object(lab.subprocess, "Popen") as popen,
            patch.object(lab.webbrowser, "open_new_tab") as web,
        ):
            lab.show("http://127.0.0.1", True)
            popen.assert_not_called()
            web.assert_not_called()
            os.environ["WAYLAND_DISPLAY"] = "wayland-0"
            lab.show("http://127.0.0.1", False)
            popen.assert_not_called()
            lab.show("http://127.0.0.1", True)
            self.assertEqual(
                popen.call_args.args[0], ["/bin/xdg-open", "http://127.0.0.1"]
            )
            self.assertTrue(popen.call_args.kwargs["start_new_session"])

    def test_exclusive_trial_and_interrupted_status(self):
        folder, meta = field.folder_for(self.root, CASES["ccw"], "synthetic")
        save(folder / "trial.json", dict(meta, stage="running", setup=SETUP))
        with lab.exclusive("trial") as file:
            file.write(folder.name)
            file.flush()
            with self.assertRaises(RuntimeError):
                with lab.exclusive("trial"):
                    self.fail()
            self.assertEqual(lab_http.report(folder)["status"], "running")
        self.assertEqual(lab_http.history()[0]["status"], "interrupted")

    def test_camera_and_fragmented_csv(self):
        path = self.root / "samples.csv"
        trace = lab_http.Trace()
        path.write_bytes(
            b"t,yaw,angle,tilt,desired_yaw,desired_delta,phase,head_file,requested_vx,requested_wz\r\n0,179,-5,2,0,0,baseline,head/00000.jpg,0,0\r\n0.02,-179,"
        )
        first = trace.snapshot(path)
        self.assertEqual(first["n"], 1)
        self.assertEqual(first["frame"], "head/00000.jpg")
        with path.open("ab") as f:
            f.write(b"-6,3,0,-1,baseline,,0,0\r\n")
        last = trace.snapshot(path)
        self.assertEqual(last["n"], 2)
        self.assertEqual(last["points"][-1][1:4], [2, -1, 3])
        self.assertEqual(last["gap"], 20)
        self.assertEqual(last["frame"], first["frame"])
        self.assertEqual(trace.snapshot(path)["n"], 2)

    def test_all_synthetic_trials(self):
        for c in CASES.values():
            folder, meta = field.folder_for(self.root, c, "synthetic")
            meta.update(setup=dict(SETUP, case=c.name))
            lab.synthetic(c, folder, meta, clock=lambda: 0, sleep=lambda _: None)
            view = lab_http.report(folder)
            self.assertEqual(view["status"], "complete")
            self.assertEqual(view["n"], math.ceil(c.duration * 50) + 1)
            self.assertLessEqual(len(view["points"]), 361)
            self.assertAlmostEqual(view["points"][-1][4], c.turn)
            self.assertAlmostEqual(view["points"][-1][1], 0.955 * c.turn, delta=2)
            self.assertLess(view["peak"], 8)
        self.assertEqual(len(lab_http.history()), 7)

    def test_hardware_path_uses_existing_runner_and_preserves_failures(self):
        plan = lab.create_plan(dict(SETUP, mode="real"))
        args = SimpleNamespace(mode="real", case="ccw", id=plan["id"], no_browser=True)
        service = dict(browser=False, port=12345, token="a" * 32)
        with (
            patch.object(lab, "get_service", return_value=service),
            patch.object(
                field, "Gear", side_effect=RuntimeError("mock offline")
            ) as gear,
            patch.object(lab, "show") as show,
        ):
            with self.assertRaisesRegex(RuntimeError, "mock offline"):
                lab.run(args)
            gear.assert_called_once_with("real", "/head/rgb")
            self.assertIn("/live/", show.call_args.args[0])
        run = lab_http.history()[0]
        self.assertEqual(run["status"], "aborted")
        self.assertEqual(run["reason"], "mock offline")
        self.assertEqual(run["setup"]["description"], SETUP["description"])

    def test_measurements_require_complete_and_write_once(self):
        folder, meta = field.folder_for(self.root, CASES["ccw"], "synthetic")
        meta.update(setup=SETUP, stage="running")
        save(folder / "trial.json", meta)
        values = dict(feet=[6, 18, 6, -2], gates=3, intervention=False)
        with self.assertRaisesRegex(ValueError, "completed"):
            lab_http.save_tape(folder, values)
        lab.synthetic(CASES["ccw"], folder, meta, clock=lambda: 0, sleep=lambda _: None)
        for bad in (
            dict(gates=None),
            dict(feet=["x"] * 4),
            dict(intervention=1),
            dict(gates=4),
        ):
            with self.assertRaises(ValueError):
                lab_http.save_tape(folder, dict(values, **bad))
        tape = lab_http.save_tape(folder, values)
        self.assertEqual(tape["endpoint_error_cm"], 10)
        with self.assertRaisesRegex(ValueError, "Already scored"):
            lab_http.save_tape(folder, values)
        self.assertEqual(lab_http.report(folder)["tape"], tape)

    def test_loopback_routes(self):
        with lab_http.Server((lab.LOCAL, 0)) as server:
            server.token = "a" * 32
            base = "/" + server.token + "/"
            origin = f"http://127.0.0.1:{server.server_port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def request(path, data=None, source=origin, headers=None):
                client = http.client.HTTPConnection(
                    lab.LOCAL, server.server_port, timeout=8
                )
                try:
                    h = {"Origin": source, "Content-Type": "application/json"}
                    h.update(headers or {})
                    client.request(
                        "POST" if data else "GET",
                        path,
                        json.dumps(data) if data else None,
                        h,
                    )
                    response = client.getresponse()
                    return response.status, response.read()
                finally:
                    client.close()

            try:
                self.assertEqual(request("/")[0], 403)
                self.assertEqual(
                    request(base, headers={"Host": "different.invalid"})[0], 403
                )
                self.assertEqual(
                    request(base + "api/plans", SETUP, "https://elsewhere.invalid")[0],
                    403,
                )
                self.assertEqual(request(base + "api/run", SETUP)[0], 404)
                self.assertEqual(request(base + "../lab.py")[0], 404)
                self.assertEqual(
                    request(base + "api/plans", dict(SETUP, mode="oops"))[0], 400
                )
                self.assertEqual(request(base + "api/plans", SETUP)[0], 201)
                self.assertEqual(json.loads(request(base + "api/history")[1]), [])
                self.assertEqual(
                    len(json.loads(request(base + "api/setup")[1])["cases"]), 7
                )
                for path in (
                    "",
                    "style.css",
                    "lab.js",
                    "live.js",
                    "shared.js",
                    "mark.svg",
                ):
                    self.assertEqual(request(base + path)[0], 200)
            finally:
                server.shutdown()
                thread.join(timeout=3)
