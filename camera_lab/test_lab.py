"""Disconnected checks only. No account, hardware, model or network beyond loopback."""

import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server
from camera import PAUSE, Camera


class LabTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.camera = Camera(None, "enp6s0")
        self.lab = server.Lab(self.camera, self.root / "data")
        self.photo = (server.vision.ROOT / "frames/01-right.jpg").read_bytes()
        self.camera.feed = server.vision.Feed("ssh", None, publish=False)
        self.camera.status = "ssh"
        self.camera.deadline = time.monotonic() + 200
        self.camera.feed.accept(time.time_ns(), self.photo)

    def wait_job(self, timeout=5):
        end = time.monotonic() + timeout
        while self.lab.busy and time.monotonic() < end:
            time.sleep(0.01)
        self.assertFalse(self.lab.busy)
        self.assertFalse(self.lab.problem)

    def test_existing_account_without_parent_session(self):
        env = dict(
            CODEX_HOME=str(self.root),
            CODEX_THREAD_ID="parent",
            OPENAI_API_KEY="unused",
            CODEX_API_KEY="unused",
            CODEX_INTERNAL_ORIGINATOR_OVERRIDE="unused",
        )
        with patch.dict(os.environ, env), patch("subprocess.run") as run:
            run.return_value.returncode = 0
            server.configure_participant()
            self.assertEqual(os.environ["CODEX_HOME"], str(self.root))
            self.assertFalse((env.keys() - {"CODEX_HOME"}) & os.environ.keys())
            run.reset_mock()
            self.lab.signin()
            self.assertTrue(self.lab.login)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0], ["codex", "login", "status"])

    def test_broken_system_cli_uses_workstation_fallback(self):
        with (
            patch.dict(os.environ, PATH="/usr/local/bin:/usr/bin"),
            patch("participant.os.access", return_value=True),
            patch("participant._probe", return_value=False) as probe,
        ):
            server.configure_participant()
            probe.assert_called_once_with("--version")
            self.assertEqual(Path(os.environ["PATH"].split(":")[0]), Path.home() / "anaconda3/bin")

    def test_one_click_uses_independent_sessions_and_selected_photo(self):
        sessions = []

        def participant(cmd, **kwargs):
            path = Path(kwargs["cwd"])
            self.assertNotIn(path, sessions)
            sessions.append(path)
            self.assertIn("--ephemeral", cmd)
            self.assertIn("--ignore-user-config", cmd)
            self.assertNotIn("resume", cmd)
            self.assertEqual(cmd[cmd.index("--sandbox") + 1], "read-only")
            self.assertEqual(cmd.count("--image"), 1)
            self.assertEqual(set(p.name for p in path.iterdir()), {"head.jpg", "schema.json"})
            self.assertEqual(Path(cmd[cmd.index("--image") + 1]).read_bytes(), self.photo)
            self.assertEqual(
                cmd[-1], server.vision.PROMPT if len(sessions) == 1 else server.lite.PLACEMENT
            )
            answer = {"label": "RIGHT" if len(sessions) == 1 else "ON", "cue": "Test"}
            (path / "result.json").write_text(json.dumps(answer))
            return subprocess.CompletedProcess(cmd, 0)

        self.lab.login = True
        with (
            patch("shutil.which", return_value="codex"),
            patch("subprocess.run", side_effect=participant),
        ):
            for n in (0, 5):
                self.camera.feed = server.vision.Feed("ssh", None, publish=False)
                self.camera.feed.accept(time.time_ns(), self.photo)
                req = dict(action="capture", trial=n, permission=True)
                uid = self.lab.action(req)["id"]
                self.wait_job()
                row = self.lab.records[uid]
                self.assertEqual(row["status"], "complete")
                self.assertTrue(row["correct"])
                self.assertEqual("baseline" in row, n == 0)
                self.assertFalse(sessions[-1].exists())
                with self.assertRaises(RuntimeError):
                    self.lab.action(req)
        self.assertEqual(len(sessions), 2)

    def test_no_implicit_submission_or_capture_without_permission(self):
        req = dict(action="capture", trial=0, permission=True)
        with self.assertRaises(RuntimeError):
            self.lab.action(req)
        self.lab.login = True
        with self.assertRaises(RuntimeError):
            self.lab.action(dict(req, permission=False))
        with self.assertRaises(RuntimeError):
            self.lab.action(dict(req, trial=9))
        self.assertFalse(self.lab.records)
        with patch.object(server.vision, "classify") as model:
            uid = self.lab.action(dict(req, action="save"))["id"]
            restored = server.Lab(self.camera, self.lab.root)
            self.assertEqual(restored.records[uid]["status"], "recorded")
            model.assert_not_called()

    def test_capture_saved_score(self):
        for n, label in [(0, "RIGHT"), (5, "ON"), (6, "OFF"), (7, "OFF"), (8, "ABSENT")]:
            self.camera.feed = server.vision.Feed("ssh", None, publish=False)
            self.camera.feed.accept(time.time_ns(), self.photo)
            req = dict(action="save", trial=n, permission=True)
            uid = self.lab.action(req)["id"]
            self.assertEqual(self.lab.image(uid), self.photo)
            with self.assertRaises(RuntimeError):
                self.lab.action(req)
            if n == 0:
                self.assertTrue(self.lab.records[uid]["baseline"]["correct"])
            self.lab.login = True
            with patch.object(
                server.vision, "classify", return_value={"label": label, "cue": "Test"}
            ) as model:
                self.lab.action(dict(req, action="score", id=uid))
                self.wait_job()
                self.assertEqual(model.call_args.args, (self.photo,))
                self.assertNotIn("expected", model.call_args.kwargs)
            self.assertTrue(self.lab.records[uid]["correct"])
            with self.assertRaises(RuntimeError):
                self.lab.action(dict(req, action="score", id=uid))
        self.assertEqual(len(server.Lab(self.camera, self.lab.root).records), 5)

    def test_reject_replay_stale_clock_missing_permission_and_bad_action(self):
        with self.assertRaises(RuntimeError):
            self.lab.action(dict(action="save", trial=0))
        self.lab.login = True
        self.camera.feed.frame[0]["stamp"] += 125_000_000_000
        self.assertFalse(self.lab.state()["sync"])
        with self.assertRaisesRegex(RuntimeError, "clock"):
            self.lab.action(dict(action="inspect", trial=9, permission=True))
        self.camera.feed.frame[0]["received"] -= 20
        with self.assertRaises(RuntimeError):
            self.lab.action(dict(action="save", trial=0, permission=True))
        self.camera.status = "replay"
        for key in ("save", "capture", "inspect", "move"):
            with self.assertRaises(RuntimeError):
                self.lab.action(dict(action=key, trial=0, permission=True))
        self.assertFalse(self.lab.records)

    @patch.object(server, "participant_ready", return_value=False)
    def test_failed_attempt_retained(self, ready):
        self.lab.login = True
        uid = self.lab.action(dict(action="save", trial=1, permission=True))["id"]
        with patch.object(server.vision, "classify", side_effect=RuntimeError("No reply")):
            self.lab.action(dict(action="score", trial=1, permission=True, id=uid))
            self.wait_job()
        self.assertEqual(self.lab.records[uid]["status"], "failed")
        self.assertFalse(self.lab.login)
        ready.assert_called_once()
        self.assertFalse(self.lab.records[uid]["correct"])
        self.assertEqual(self.lab.image(uid), self.photo)

    def test_loopback(self):
        http, url = server.serve(self.lab, 0)
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        origin = url.split("/", 3)[0] + "//" + url.split("/")[2]
        with urlopen(url + "state", timeout=3) as r:
            self.assertEqual(json.load(r)["records"], [])
        for bad in ("", "https://example.org"):
            with self.assertRaises(HTTPError) as exc:
                urlopen(
                    Request(
                        url + "action",
                        data=b"{}",
                        headers={"Origin": bad, "Content-Type": "application/json"},
                    ),
                    timeout=3,
                )
            self.assertEqual(exc.exception.code, 403)
        with self.assertRaises(HTTPError):
            urlopen(origin + "/state", timeout=3)
        with self.assertRaises(HTTPError):
            urlopen(url + "photo/../../etc/passwd", timeout=3)
        with urlopen(url + "frame", timeout=3) as r:
            self.assertEqual(r.read(), self.photo)

    def test_read_only_mcp_on_synthetic_input(self):
        try:
            python = server.mcp_runtime.runtime(lambda _: False)
        except RuntimeError:
            self.skipTest("Private MCP runtime not installed")
        self.lab.login = True

        # Substitute a local SDK client for Codex. Point the real stdio server
        # at a disposable audit root and refresh the synthetic frame on observe.
        def client(cmd, feed, dest):
            self.assertIn("--ephemeral", cmd)
            self.assertIn("--ignore-user-config", cmd)
            key = "mcp_servers.unitree-g1-lab.args="
            args = json.loads(next(a[len(key) :] for a in cmd if a.startswith(key)))
            self.assertNotIn("--ticket", args)
            self.assertEqual(Path(args[2]).name, "inspect_mcp.py")
            code = """
import asyncio,sys,runpy
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
async def check():
    wrapper='import sys,runpy,pathlib;sys.path.insert(0,sys.argv.pop(1));import vision;vision.ROOT=pathlib.Path(sys.argv.pop(1));sys.argv.pop(0);runpy.run_path(sys.argv[0],run_name="__main__")'
    params=StdioServerParameters(command=sys.executable,args=["-I","-B","-c",wrapper,*sys.argv[1:]])
    async with stdio_client(params) as pipes, ClientSession(*pipes) as c:
        await c.initialize()
        assert {t.name for t in (await c.list_tools()).tools}=={"get_task","observe"}
        assert not (await c.call_tool("get_task",{})).isError
        assert not (await c.call_tool("observe",{})).isError
        assert (await c.call_tool("observe",{})).isError
asyncio.run(check())
"""
            stop = threading.Event()

            def refresh():
                while not stop.wait(0.07):
                    meta, data = feed.frame
                    feed.frame = (
                        {
                            **meta,
                            "seq": meta["seq"] + 1,
                            "stamp": time.time_ns(),
                            "received": time.monotonic(),
                        },
                        data,
                    )

            thread = threading.Thread(target=refresh)
            thread.start()
            try:
                subprocess.run(
                    [
                        python,
                        "-I",
                        "-B",
                        "-c",
                        code,
                        str(server.vision.ROOT),
                        str(self.root),
                        *args[2:],
                    ],
                    check=True,
                    timeout=25,
                )
            finally:
                stop.set()
                thread.join()
            (dest / "report.txt").write_text("Test only")
            return 0

        with (
            patch.object(server, "RUNS", self.root / "runs"),
            patch.object(server, "participant_ready", return_value=True),
            patch.object(server.mcp_agent, "launch", side_effect=client) as launcher,
        ):
            uid = self.lab.action(dict(action="inspect", trial=9, permission=True))["id"]
            self.wait_job(timeout=30)
            launcher.assert_called_once()
        row = self.lab.records[uid]
        self.assertEqual(row["status"], "complete", row.get("error"))
        self.assertEqual(self.lab.image(uid), self.photo)
        self.assertEqual(row["report"], "Test only")
        folder = self.root / "runs" / "mcp" / row["audit"]
        self.assertFalse((folder / "view").exists())

    def test_timer_without_robot(self):
        # Shell functions replace systemd and sudo. No real service is invoked.
        fake = """
mock_state=activating
systemctl() { echo "$mock_state"; }
sudo() { echo "mock $*"; if [[ "$*" == *" stop "* ]]; then mock_state=inactive; fi; }
"""
        ready = self.root / "signal"
        proc = subprocess.Popen(
            ["bash", "-c", fake + PAUSE, "mock", str(ready)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={"PATH": "/usr/bin:/bin"},
        )
        try:
            for _ in range(100):
                if ready.is_dir():
                    (ready / "go").mkdir()
                    break
                time.sleep(0.01)
            stdout, stderr = proc.communicate("\n", timeout=5)
            self.assertEqual(proc.returncode, 0, stderr)
            self.assertIn("stop composed_camera_server.service", stdout)
            self.assertIn("start composed_camera_server.service", stdout)
            self.assertFalse(ready.exists())
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()


if __name__ == "__main__":
    unittest.main()
