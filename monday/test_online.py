"""Git-only bootstrap tests. Network, Docker, Codex and physical devices are mocked."""

import contextlib
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

import laptop
import linux_tools
import mcp_runtime


class GitSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.kit = self.base / "monday"
        self.kit.mkdir()
        self.work = self.kit / "runs/laptop"

    def test_retry_reuse_and_digest(self):
        url = "https://example.invalid/file"
        data = b"verified"
        sha = hashlib.sha256(data).hexdigest()
        path = self.work / "file"

        def response(payload):
            stream = io.BytesIO(payload)
            stream.headers = {"Content-Length": str(len(data))}
            return stream

        with (
            patch("linux_tools.time.sleep"),
            patch(
                "linux_tools.urlopen",
                side_effect=[TimeoutError(), response(b"cut"), response(data)],
            ) as get,
        ):
            self.assertEqual(linux_tools.fetch(path, url, sha), path)
            self.assertEqual(linux_tools.fetch(path, url, sha), path)
            self.assertEqual(get.call_count, 3)
        path.write_bytes(b"partial")
        with patch("linux_tools.urlopen", return_value=response(b"override")):
            with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                linux_tools.fetch(path, url, sha)
        self.assertEqual(path.read_bytes(), b"partial")
        with patch("linux_tools.urlopen", return_value=response(data)):
            linux_tools.fetch(path, url, sha)
        self.assertEqual(path.read_bytes(), data)

    def test_host_wheels_from_git_without_venv(self):
        with (
            patch("linux_tools.platform.system", return_value="Linux"),
            patch("linux_tools.platform.machine", return_value="x86_64"),
            patch("linux_tools.sys.version_info", major=3, minor=11),
            patch("linux_tools.find_folder", return_value=None),
            patch("linux_tools.fetch", side_effect=lambda p, *_: p) as fetch,
        ):
            wheels = linux_tools.packages(self.work)
        self.assertEqual(len(wheels), 2)
        for path in wheels:
            self.assertTrue("cp311" in path.name or "cp37-abi3" in path.name)
            fetch.assert_any_call(path, *linux_tools.DOWNLOADS[path.name])

    def test_download_only_never_opens_docker_or_installs(self):
        cache = self.base / "G1-Image"
        with (
            patch("laptop.ROOT", self.kit),
            patch("laptop.check_kit"),
            patch("cache_image.Registry.run") as registry,
            patch("linux_tools.cache_tools") as tools,
            patch("mcp_runtime.files") as mcp,
            patch("subprocess.run") as process,
            patch("sys.argv", ["laptop.py", "--download"]),
        ):
            laptop.main()
            registry.assert_called_once_with(cache)
            tools.assert_called_once_with(cache / "tools", True)
            mcp.assert_called_once_with(cache / "tools/mcp", True)
            process.assert_not_called()

    def test_agent_opens_checkout_without_control_or_persistent_login(self):
        (self.base / "AGENTS.md").touch()
        (self.base / "HANDOFF.md").touch()
        with (
            patch("laptop.ROOT", self.kit),
            patch("laptop.os.getuid", return_value=1234),
            patch.dict(os.environ, {}),
            patch("laptop.ensure_cli") as cli,
            patch("subprocess.run") as process,
            patch("sys.argv", ["laptop.py", "--agent"]),
        ):
            laptop.main()
            cli.assert_called_once()
            process.assert_called_once_with(["codex"], cwd=self.base, check=True)
            self.assertFalse(Path(os.environ["CODEX_HOME"]).exists())

    def test_setup_clean_no_cache_and_already_prepared(self):
        with (
            patch("laptop.platform.system", return_value="Linux"),
            patch("laptop.platform.machine", return_value="x86_64"),
            patch("laptop.os.getuid", return_value=1234),
            patch("laptop.status"),
            patch("laptop.check_kit"),
            patch("laptop.WORK", self.work),
            patch("laptop.READY", self.work / "ready.json"),
            patch("laptop.required", return_value=[]),
            patch(
                "laptop.capture",
                side_effect=[
                    "",
                    "--ignore-user-config",
                    "--ignore-user-config",
                    "--ignore-user-config",
                ],
            ),
            patch("linux_tools.install_cli") as install,
            patch("mcp_runtime.runtime", return_value="private-python"),
            patch("laptop.has_vision", side_effect=[False, True]),
            patch("laptop.enable_vision") as vision,
            patch("laptop.image_id", side_effect=["", laptop.IMAGE_IDS[0], laptop.IMAGE_IDS[0]]),
            patch("laptop.offline_image.find_folder", return_value=None),
            patch("laptop.checked_tree", return_value=(self.work, "signature")),
            patch("subprocess.run") as process,
            patch("sys.argv", ["laptop.py", "--setup"]),
            patch.dict(os.environ, {}),
        ):
            expected = laptop.docker(
                self.work, laptop.IMAGE_IDS[0], "check", ["/kit/laptop.py", "--inside"]
            )
            self.work.mkdir(parents=True)
            laptop.main()
            laptop.main()
        install.assert_called_once_with(self.work)
        vision.assert_called_once()
        mcp = call(
            ["private-python", "-I", "-B", str(mcp_runtime.SERVER), "--check"],
            timeout=45,
            check=True,
        )
        pull = call(["docker", "pull", laptop.IMAGE], check=True)
        check = call(expected, check=True)
        self.assertIn("--network=none", check.args[0])
        self.assertEqual(process.call_args_list, [mcp, pull, check, mcp, check])

    def test_partial_failure_is_reported_after_independent_checks(self):
        with (
            patch("laptop.platform.system", return_value="Linux"),
            patch("laptop.platform.machine", return_value="x86_64"),
            patch("laptop.os.getuid", return_value=1234),
            patch("laptop.check_kit"),
            patch("laptop.ensure_cli", side_effect=OSError("blocked CLI")),
            patch("mcp_runtime.runtime", return_value="private-python"),
            patch("subprocess.run") as process,
            patch("laptop.has_vision", return_value=True),
            patch("laptop.prepare", side_effect=RuntimeError("no GPU")) as controller,
            self.assertRaisesRegex(RuntimeError, "Setup incomplete") as err,
        ):
            laptop.setup()
        self.assertIn("blocked CLI", str(err.exception))
        self.assertIn("no GPU", str(err.exception))
        process.assert_called_once()
        controller.assert_called_once()

    def test_setup_mode_cannot_start_a_panel(self):
        for mode in ("--check", "--setup", "--download", "--agent"):
            with (
                patch("sys.argv", ["laptop.py", mode, "--panel", "controller", "real"]),
                patch("laptop.panel") as start,
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                laptop.main()
            start.assert_not_called()
