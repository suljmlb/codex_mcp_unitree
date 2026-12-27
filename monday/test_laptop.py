"""Disconnected launcher and import checks. No live tools or robot."""

import hashlib
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import laptop
import offline_image as oi


class LaptopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def test_archive(self):
        if not laptop.ARCHIVE.exists():
            self.skipTest("Minimal operator checkout")
        with patch.object(laptop, "WORK", self.path):
            tree, signature = laptop.checked_tree()
            self.assertEqual(len(signature), 64)
            self.assertIn("guard.step", (tree / "reviewed/REVIEW.diff").read_text())
            self.assertTrue((tree / "original/Notice.txt").is_file())
            # The isolated container imports laptop.py from the staged files alone.
            for name in ("linux-tools.json", "mcp-linux.json"):
                self.assertEqual(
                    (tree / "kit" / name).read_bytes(), (laptop.ROOT / name).read_bytes()
                )
            self.assertFalse((tree / "reviewed/MISSING_ASSETS.txt").exists())
            self.assertTrue(
                (
                    tree
                    / "original/external_dependencies/unitree_sdk2_python/unitree_sdk2py/utils/lib/crc_amd64.so"
                ).is_file()
            )
            self.assertTrue((tree / "reviewed/decoupled_wbc/data/viz/rerun_viz.py").is_file())

    def test_launch_is_passive(self):
        with (
            patch("laptop.capture", return_value=""),
            patch("laptop.shutil.which", return_value=None),
            patch("sys.argv", ["laptop.py"]),
            patch("builtins.input", return_value="q"),
            patch("subprocess.run") as proc,
            patch.dict("os.environ", {}),
        ):
            laptop.main()
            proc.assert_not_called()

    def test_security_flags(self):
        for role in ("check", "controller", "tasks", "probe"):
            for mode in ("sim", "real"):
                if mode == "real" and role == "check":
                    with self.assertRaises(RuntimeError):
                        laptop.docker(self.path, oi.IMAGE_ID, role, [], mode)
                    continue
                cmd = laptop.docker(self.path, oi.IMAGE_ID, role, ["arg"], mode)
                self.assertNotIn("--privileged", cmd)
                self.assertFalse(any(".ssh" in x for x in cmd))
                self.assertIn("--pull=never", cmd)
                self.assertEqual("--network=host" in cmd, mode == "real")
                if role == "check":
                    self.assertIn("--network=none", cmd)
                    self.assertNotIn("-it", cmd)
                    self.assertTrue(all("readonly" in x for x in cmd if "type=bind" in x))
        with self.assertRaises(RuntimeError):
            laptop.docker(self.path, "wrong", "check", [])

    def test_refused_or_failed_probe_never_launches(self):
        for refusal in (True, False):
            with (
                patch("laptop.prepared", return_value=(self.path, oi.IMAGE_ID)),
                patch("laptop.capture", return_value=""),
                patch("laptop.wired", return_value={"eth1": "192.168.123.222/24"}),
                patch("sys.stdin.isatty", return_value=True),
                patch("sys.stdout.isatty", return_value=True),
                patch(
                    "builtins.input", side_effect=["verified", "eth1", "body", "listen", "cancel"]
                ),
                patch(
                    "subprocess.run",
                    side_effect=None if refusal else subprocess.CalledProcessError(1, "no data"),
                ) as proc,
            ):
                with self.assertRaises((RuntimeError, subprocess.CalledProcessError)):
                    laptop.panel("controller", "real")
                proc.assert_called_once()
                args = proc.call_args.args[0]
                self.assertIn("--listen", args)
                self.assertNotIn(laptop.MODULE, args)

    def test_approved_modes(self):
        for hands in ("body", "dex3"):
            with (
                patch("laptop.prepared", return_value=(self.path, oi.IMAGE_ID)),
                patch("laptop.capture", return_value=""),
                patch("laptop.wired", return_value={"eth1": "192.168.123.222/24"}),
                patch("sys.stdin.isatty", return_value=True),
                patch("sys.stdout.isatty", return_value=True),
                patch(
                    "builtins.input",
                    side_effect=[
                        "verified",
                        "eth1",
                        hands,
                        "listen",
                        "operator approved eth1 " + hands,
                    ],
                ),
                patch("subprocess.run") as proc,
            ):
                laptop.panel("controller", "real")
                self.assertEqual(proc.call_count, 2)
                args = proc.call_args.args[0]
                self.assertIn(laptop.MODULE, args)
                self.assertEqual("--no-with-hands" in args, hands == "body")
                self.assertEqual(args[args.index("--interface") + 1], "eth1")

    def test_image_store_ids(self):
        for expected in (oi.IMAGE_ID, "sha256:" + oi.DIGEST):
            for key in (expected, oi.LOCAL_TAG, oi.IMAGE):
                by_reference = {key: expected}
                with patch(
                    "laptop.inspect_id", side_effect=lambda x, ids=by_reference: ids.get(x, "")
                ):
                    found = laptop.image_id()
                    self.assertEqual(found, expected)
                    self.assertIn(expected, laptop.docker(self.path, found, "check", []))
        with patch("laptop.inspect_id", return_value="sha256:" + "0" * 64):
            self.assertFalse(laptop.image_id())

    def test_reject_changed_image(self):
        with (
            patch("laptop.required", return_value=[]),
            patch("laptop.image_id", return_value=""),
            patch("laptop.offline_image.find_folder", return_value=None),
            patch("subprocess.run") as proc,
        ):
            with self.assertRaises(RuntimeError):
                laptop.prepare(lambda: False, lambda: False)
            proc.assert_not_called()

    def test_offline_load_before_pull(self):
        with (
            patch("laptop.required", return_value=[]),
            patch("laptop.image_id", side_effect=["", oi.IMAGE_ID]),
            patch("laptop.inspect_id", return_value=""),
            patch("laptop.offline_image.find_folder", return_value=self.path),
            patch("laptop.offline_image.manifest"),
            patch("laptop.offline_image.load") as loader,
            patch("laptop.checked_tree", return_value=(self.path, "signature")),
            patch("laptop.READY", self.path / "readiness.json"),
            patch("subprocess.run") as proc,
        ):
            laptop.prepare(lambda: self.fail("unexpected network download"), lambda: True)
            loader.assert_called_once_with(self.path)
            proc.assert_called_once()
            self.assertIn("--network=none", proc.call_args.args[0])
            self.assertIn("--inside", proc.call_args.args[0])

    def test_oci_and_classic_stream(self):
        def blob(data):
            key = hashlib.sha256(data).hexdigest()
            (self.path / key).write_bytes(data)
            return {"size": len(data), "digest": "sha256:" + key}

        c = blob(b"{}")
        layer = blob(b"synthetic")
        raw = dict(
            config=c,
            layers=[layer],
            mediaType="application/vnd.docker.distribution.manifest.v2+json",
        )
        header = blob(json.dumps(raw).encode())
        with (
            patch.object(oi, "DIGEST", header["digest"][7:]),
            patch.object(oi, "IMAGE_ID", c["digest"]),
        ):
            meta, files = oi.manifest(self.path, True)
            out = io.BytesIO()
            oi.stream_image(self.path, meta, files, out)
            out.seek(0)
            with tarfile.open(fileobj=out) as archive:
                info = json.load(archive.extractfile("manifest.json"))[0]
                self.assertEqual(info["RepoTags"], [oi.LOCAL_TAG])
                desc = json.load(archive.extractfile("index.json"))["manifests"][0]
                self.assertEqual(
                    desc["annotations"]["io.containerd.image.name"],
                    "docker.io/library/" + oi.LOCAL_TAG,
                )
                self.assertEqual(archive.extractfile(info["Layers"][0]).read(), b"synthetic")
                self.assertEqual(
                    json.load(archive.extractfile("index.json"))["manifests"][0]["digest"],
                    header["digest"],
                )
            p = self.path / layer["digest"][7:]
            p.write_bytes(b"Xynthetic")
            with self.assertRaises(RuntimeError):
                oi.manifest(self.path, True)
            p.write_bytes(b"a")
            with self.assertRaises(RuntimeError):
                oi.manifest(self.path)

    def test_local_camera_packages(self):
        from linux_tools import PINNED, packages

        paths = [n for n in PINNED if n.endswith(".whl")]
        with (
            patch("linux_tools.available", side_effect=lambda x: Path(x)),
            patch("linux_tools.platform.system", return_value="Linux"),
            patch("linux_tools.platform.machine", return_value="x86_64"),
        ):
            for minor in (10, 11, 12):
                with patch("linux_tools.sys.version_info", major=3, minor=minor):
                    items = packages()
                    self.assertEqual(len(items), 2)
                    self.assertTrue(any(f"cp3{minor}" in name.name for name in items))
                    self.assertTrue(any("headless" in name.name for name in items))
                    self.assertTrue(all(i.name in paths for i in items))

    def test_cache_resume(self):
        import cache_image

        layer = b"0123456789abcdef"
        key = hashlib.sha256(layer).hexdigest()
        info = {"size": len(layer), "digest": "sha256:" + key}
        meta = json.dumps({"config": info, "layers": []}).encode()
        meta_key = hashlib.sha256(meta).hexdigest()
        (self.path / meta_key).write_bytes(meta)
        (self.path / (key + ".part")).write_bytes(layer[:3])

        class F(io.BytesIO):
            status = 206

        def get(req, timeout):
            bounds = req.get_header("Range").split("=")[1]
            a, b = map(int, bounds.split("-"))
            f = F(layer[a : b + 1])
            f.headers = {"Content-Range": "bytes " + bounds + "/" + str(len(layer))}
            return f

        with (
            patch("cache_image.DIGEST", meta_key),
            patch("cache_image.IMAGE_ID", info["digest"]),
            patch("cache_image.CHUNK", 4),
            patch("cache_image.urlopen", side_effect=get),
            patch("cache_image.Registry.auth", return_value={}),
        ):
            client = cache_image.Registry()
            work = client.plan(self.path)
            self.assertEqual(work[0][2], 3)
            client.copy_range(work[-1])
            client = cache_image.Registry()
            rest = client.plan(self.path)
            self.assertNotIn(work[-1], rest)
            for item in rest:
                client.copy_range(item)
            self.assertEqual((self.path / key).read_bytes(), layer)
            self.assertFalse(list(self.path.glob("*.part")))
