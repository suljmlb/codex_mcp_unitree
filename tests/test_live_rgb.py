"""Closed-loop MCP boundary. A local peer supplies example JPEGs, never hardware."""

import asyncio
import base64
import hashlib
import json
import secrets
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from unitree_g1_mcp.audit import Audit
from unitree_g1_mcp.live_rgb import LiveRGB
from unitree_g1_mcp.server import call

KIT = Path(__file__).resolve().parents[1] / "monday"


def data(result):
    return json.loads(result.content[0].text)


@pytest.mark.parametrize("layout", [None, ("right", "arm"), ("left", "hand")])
async def test_stdio_episode(monkeypatch, layout):
    monkeypatch.syspath_prepend(str(KIT))
    import live_channel
    import vision
    from one_arm import Rehearsal

    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        root = Path(tmp)
        for mod in KIT.glob("*.py"):
            shutil.copyfile(mod, root / mod.name)
        (root / "src").symlink_to(KIT.parent / "src")
        bridge = root / "runs/virtual"
        feed = vision.Feed("virtual", bridge)
        frames = [f.read_bytes() for f in sorted((KIT / "frames").glob("*.jpg"))[:2]]
        spec = Rehearsal(*layout) if layout else None
        with live_channel.invitation(bridge, "sim", feed.session, "virtual", rehearsal=spec) as (
            server,
            info,
        ):
            folder = root / "runs/episodes" / info["run"]
            folder.mkdir(parents=True)
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-I",
                    "-B",
                    str(root / "mcp_stdio.py"),
                    "--session",
                    feed.session,
                    "--episode",
                    "sim",
                    "--source",
                    "virtual",
                    "--run",
                    info["run"],
                    "--ticket",
                    info["ticket"],
                ],
                cwd=tmp,
            )

            def reply():
                server.settimeout(12)
                with server.accept()[0] as conn:
                    peer = live_channel.Peer(conn, info)
                    deadline = time.monotonic() + 10

                    def watch():
                        assert time.monotonic() < deadline

                    for idx, expected in enumerate(["observe", "present", "stop"]):
                        key, name, args = peer.request(watch)
                        assert name == expected
                        if name == "stop":
                            peer.reply(key, name)
                        else:
                            feed.accept(time.time_ns(), frames[idx])
                            peer.reply(key, name, feed.capture())

            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                names = {tool.name for tool in (await client.list_tools()).tools}
                assert names == {
                    "get_task",
                    "observe",
                    "present",
                    "nudge",
                    "grasp",
                    "release",
                    "finish",
                    "stop",
                }
                assert (await client.call_tool("observe", {})).isError
                task = data(await client.call_tool("get_task", {}))
                assert task["mode"] == "sim" and task["source"] == "virtual"
                assert task["hand"] == (spec.side if spec else "left")
                assert "missing" not in task and "rehearsal" not in task
                worker = asyncio.create_task(asyncio.to_thread(reply))
                seen = await client.call_tool("observe", {})
                assert base64.b64decode(seen.content[-1].data) == frames[0]
                choice = dict(
                    observation_id=data(seen)["observation_id"], cue="Can visible. Present hand."
                )
                for values in ([0, 0, 0], [1, 8, 0], [False, 1, 0], [0, 1.1, 0]):
                    args = dict(choice, **dict(zip(["left", "forward", "up"], values, strict=True)))
                    assert (await client.call_tool("nudge", args)).isError
                assert (await client.call_tool("present", dict(choice, side="right"))).isError
                moved = await client.call_tool("present", choice)
                assert base64.b64decode(moved.content[-1].data) == frames[1]
                assert data(moved)["action"]["status"] == "completed"
                assert data(moved)["physical_success"] == "unverified"
                assert data(await client.call_tool("grasp", choice))["error"] == "stale_observation"
                assert data(await client.call_tool("stop", {}))["ended"]
                assert data(await client.call_tool("observe", {}))["error"] == "episode_ended"
                await worker
            assert (folder / "claimed").exists()
            for photo in frames:
                assert (folder / (hashlib.sha256(photo).hexdigest() + ".jpg")).read_bytes() == photo


async def test_uncertain_command_never_repeated(tmp_path):
    class Disconnected:
        source = "ssh"
        mode = "real"
        calls = 0

        async def call(self, *args):
            self.calls += 1
            raise EOFError

    driver = Disconnected()
    agent = LiveRGB(driver, Audit(tmp_path))
    await call(agent, "get_task", {})
    args = dict(observation_id=secrets.token_hex(16), cue="Visible can")
    agent.live = (args["observation_id"], time.monotonic() - 26)
    assert data(await call(agent, "grasp", args))["error"] == "stale_observation"
    agent.live = (args["observation_id"], time.monotonic())
    result = data(await call(agent, "grasp", args))
    assert result["action_submitted"] and result["operator_required"]
    assert result["action"]["status"] == "unknown"
    assert data(await call(agent, "grasp", args))["error"] == "episode_ended"
    assert driver.calls == 1
