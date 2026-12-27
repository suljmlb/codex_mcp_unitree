"""Supervised episodes. Only temporary files, loopback sockets and simulated inputs."""

import json
import secrets
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import benchmarks
import episode_log
import laptop
import live_channel
import live_launcher
import vision

try:
    import live_motion
except ImportError:
    live_motion = None


class EpisodeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.photo = (vision.ROOT / "frames/01-right.jpg").read_bytes()

    def test_view_stop_and_partial_recording(self):
        ep = episode_log.Episode(self.root, "sim")
        camera = vision.Feed("virtual", self.root)
        camera.tape = ep.tape
        camera.accept(time.time_ns(), self.photo)
        server, url = live_launcher.dashboard(ep, browser=False)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def read(path):
            with urlopen(url + path, timeout=3) as stream:
                return stream.read()

        self.assertIn(b"Stop episode", read(""))
        data = json.loads(read("data"))
        self.assertEqual(read(data["latest"]), self.photo)
        self.assertEqual(data["count"], 1)
        self.assertEqual(ep.data()["count"], 1)
        camera.accept(time.time_ns(), self.photo)
        self.assertEqual(ep.data()["count"], 2)
        for bad in ["episode.json", "../secret", "frames/../head.bin"]:
            with self.assertRaises(HTTPError):
                read(bad)
        with self.assertRaises(HTTPError):
            urlopen(Request(url + "stop", data=b""), timeout=3)
        self.assertFalse((self.root / "STOP").exists())
        with urlopen(
            Request(
                url + "stop",
                method="POST",
                headers={"X-Episode-Stop": "1", "Origin": "http://" + urlsplit(url).netloc},
            ),
            timeout=3,
        ) as response:
            self.assertEqual(response.status, 200)
        self.assertTrue((self.root / "STOP").exists())
        (self.root / "report.txt").write_text("</script><img onerror=evil>")
        with (self.root / "frames.jsonl").open("ab") as file:
            file.write(b'{"ts"')
        ep.finish("Interrupted")
        replay = (self.root / "replay.html").read_text()
        self.assertNotIn("</script><img", replay)
        self.assertIn("frames/00000002.jpg", replay)
        self.assertIn("Browser button", replay)
        self.assertFalse(json.loads(read("data"))["active"])

    def test_wrong_invitation_and_no_replay(self):
        sid = secrets.token_hex(16)
        with live_channel.invitation(self.root, "real", sid, "ssh") as (_, info):
            for mode, source, run, ticket in [
                ("sim", "virtual", info["run"], info["ticket"]),
                ("real", "local", info["run"], info["ticket"]),
                ("real", "ssh", "0" * 32, info["ticket"]),
                ("real", "ssh", info["run"], "0" * 32),
            ]:
                with self.assertRaises(RuntimeError):
                    live_channel.Client(self.root, mode, sid, source, run, ticket)
        with live_channel.invitation(self.root, "real", sid, "replay"):
            with self.assertRaises(RuntimeError):
                live_channel.offer(self.root, "real")

    def test_reject_reuse_or_expiry_on_operator_side(self):
        for expiry in [0, 26]:
            a, b = socket.socketpair()
            with a, b:
                peer = live_channel.Peer(a, {"ticket": "ticket"})
                oid = secrets.token_hex(16)
                peer.live = (oid, time.monotonic() - expiry)

                def request(seq, b=b, oid=oid, peer=peer):
                    b.sendall(
                        live_channel.encode(
                            dict(
                                id=secrets.token_hex(16),
                                seq=seq,
                                ticket="ticket",
                                tool="grasp",
                                args=dict(observation_id=oid, cue="A can"),
                            )
                        )
                    )
                    return peer.request(lambda: None)

                if not expiry:
                    self.assertEqual(request(1)[1], "grasp")
                with self.assertRaisesRegex(RuntimeError, "expired"):
                    request(1 if expiry else 2)

    def test_virtual_no_robot_mount(self):
        image = next(iter(laptop.IMAGE_IDS))
        cmd = laptop.docker(self.root, image, "virtual", ["/kit/live_sim.py"])
        self.assertIn("--network=none", cmd)
        self.assertNotIn("--network=host", cmd)
        self.assertFalse(any("dst=/kit/runs" == x.split(",")[-1] or "bridge" in x for x in cmd))
        self.assertIn("MUJOCO_GL=egl", cmd)
        with self.assertRaises(RuntimeError):
            laptop.docker(self.root, image, "virtual", [], "real")

    def test_operator_scores_only_ended_physical_episodes(self):
        folder = self.root / "episodes" / ("b" * 32)
        folder.mkdir(parents=True)
        ep = episode_log.Episode(folder, "real")
        cards = self.root / "benchmarks"
        with self.assertRaises(RuntimeError):
            benchmarks.episode_record(cards)
        ep.finish("Stopped by agent")
        with patch("builtins.input", side_effect=["6", "1"]):
            benchmarks.operator_card(cards, False)
        result = json.loads(next(cards.glob("*/result.json")).read_text())
        self.assertFalse(result["success"])
        self.assertEqual(result["episode_id"], folder.name)
        self.assertIn(folder.name, (cards / "scores.csv").read_text())

    @unittest.skipIf(live_motion is None, "Optional simulator")
    def test_nudges_and_grip_loss(self):
        for move in [[0, 0, 0], [9, 0, 0], [0, 8, 1], [1.0, 0, 1], [True, 1, 1]]:
            with self.assertRaises(RuntimeError):
                live_motion.delta(move)
        self.assertAlmostEqual(live_motion.delta([0, 0, -8])[2], -0.04)
        # An actual simulated slip where all three joints still appeared loaded.
        q = [0, 0.266, 1.025, -0.298, -1.383, -0.294, -1.381]
        self.assertTrue(live_motion.loaded(q))
        self.assertFalse(live_motion.retained(q, 0.099))
        self.assertTrue(
            live_motion.retained([0, 0.08, 0.909, -0.245, -1.351, -0.241, -1.348], 0.099)
        )
