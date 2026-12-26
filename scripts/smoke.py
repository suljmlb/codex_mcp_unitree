"""Opt-in end-to-end regression with a disposable simulator and the official SDK client."""

import argparse
import asyncio
import base64
import io
import json
import socket
import subprocess
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

import httpx
import imageio_ffmpeg
from isolation import channel
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image

from unitree_g1_mcp.contracts import CAMERAS, HEAD_ONLY, TOOLS
from unitree_g1_mcp.dex3_study import registry

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def simulator(
    port=None,
    *,
    max_motions=None,
    scene="bottle",
    record_timing=False,
    condition=None,
    seed=None,
    show_observer=False,
    whole_body=False,
):
    if port is None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
    descriptor = ROOT / "runs" / f"{port}.json"
    assert not descriptor.exists()
    command = [str(ROOT / "simulate"), "--port", str(port), "--scene", scene]
    if condition:
        command += ["--hands", "dex3", "--dex3-condition", condition]
    if whole_body:
        command.append("--whole-body")
    if seed is not None:
        command += ["--seed", str(seed)]
    if record_timing:
        command.append("--record-timing")
    if max_motions is not None:
        command += ["--max-motions", str(max_motions)]
    child = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 60
        while not descriptor.exists():
            if child.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("No supervised simulator")
            time.sleep(0.05)
        folder = ROOT / "runs" / json.loads(descriptor.read_text())["run"]
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as viewer:
            assert viewer.get("/api/state").status_code == 403
            assert viewer.post("/api/action", json={"type": "neutral"}).status_code == 403
            while True:
                line = child.stdout.readline()
                if not line:
                    raise RuntimeError("Missing viewer")
                if "/watch/" in line:
                    break
            link = line.split()[-1]
            assert viewer.get(link, follow_redirects=True).status_code == 200
            assert viewer.get("/api/state").status_code == 200
            viewer.headers["Origin"] = f"http://127.0.0.1:{port}"
            assert viewer.post("/api/action", json={"type": "neutral"}).status_code == 403
            print("Isolated simulator ready", folder.name, flush=True)
            if show_observer:
                print("Private observer and Stop link (keep local)", link, flush=True)
            yield port, viewer, folder
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=20)


@asynccontextmanager
async def stdio(port, **profile):
    # Use only the SDK and the sandboxed relay here. No Codex or cloud process.
    with channel(port, **profile) as (tmp, env, prefix, relay):
        params = StdioServerParameters(
            command=prefix[0], args=[*prefix[1:-1], "/usr/bin/nc", *relay], cwd=tmp, env=env
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            assert (await client.initialize()).serverInfo.version == "0.4.0"
            discovered = (await client.list_tools()).tools
            expected = registry(**profile) if profile else TOOLS
            assert {t.name for t in discovered} == set(expected)
            yield client


def check(data, content, cameras=CAMERAS):
    assert data["image_order"] == list(cameras)
    assert len(content) == 1 + 2 * len(cameras)
    for i, name in enumerate(cameras):
        label, block = content[2 * i + 1 : 2 * i + 3]
        assert label["text"].startswith(name + " RGB")
        assert block["type"] == "image" and block["mimeType"] == "image/jpeg"
        with Image.open(io.BytesIO(base64.b64decode(block["data"], validate=True))) as img:
            assert img.size == (640, 360) and img.mode == "RGB"
            img.load()


async def invoke(client, name, *, error=None, cameras=CAMERAS, **args):
    res = await client.call_tool(name, args)
    data = json.loads(res.content[0].text)
    if error:
        assert res.isError and data["error"] == error, data
        return data
    assert not res.isError, data
    if data.get("source") == "hand_reference":
        assert name == "get_task" and data["image_order"] == ["open", "partial", "wrap"]
    elif "image_order" in data and name != "view_camera":
        check(data, [x.model_dump() for x in res.content], cameras)
    if "gap_mm" in data:
        print(name, data["gap_mm"], data["image_time_s"], flush=True)
    return data


def decode_clip(folder, count, size=(960, 360)):
    [movie] = (folder / "recordings").glob("*.mp4")
    stream = imageio_ffmpeg.read_frames(str(movie))
    assert next(stream)["size"] == size
    actual = sum(1 for _ in stream)
    assert actual == count and count > 0
    print("Decoded", actual, "video frames", flush=True)


async def smoke():
    with simulator() as (port, viewer, folder):
        async with stdio(port) as client:
            assert (await invoke(client, "get_task"))["guide_version"] == 2
            stale = await invoke(client, "observe")
            assert viewer.post("/api/action", json={"type": "stop"}).status_code == 200
            await invoke(
                client,
                "grip",
                side="left",
                position="close",
                observation_id=stale["observation_id"],
                error="stale_observation",
            )
            assert viewer.get("/api/state").json()["sequence"] == 0
            await asyncio.sleep(2.2)  # Exercise the idle renderer wake-up.
            first = await invoke(client, "observe")
            assert first["image_time_s"] > stale["image_time_s"]
            current = first

            async def move(name, **args):
                nonlocal current
                old = current
                current = await invoke(client, name, observation_id=old["observation_id"], **args)
                assert current["action"]["execution"] == "completed", current
                assert current["image_time_s"] > old["image_time_s"]
                if name == "move_arm":
                    cm = current["action"]["estimated_displacement_cm"]
                    print("Estimated displacement (cm)", args.get("frame", "robot"), cm, flush=True)
                    assert cm is not None and cm > 0
                return current

            await move("grip", side="left", position="close")
            assert current["gap_mm"]["left"] < first["gap_mm"]["left"]
            assert viewer.get("/api/state").json()["hands"]["left"]["gap"] < 20
            frames = viewer.get("/api/state").json()["recording"]["frames"]
            await asyncio.sleep(0.8)
            assert viewer.get("/api/state").json()["recording"]["frames"] >= frames + 3
            await invoke(
                client,
                "grip",
                side="left",
                position="close",
                observation_id=first["observation_id"],
                error="stale_observation",
            )
            await move("grip", side="left", position="open")
            assert current["gap_mm"]["left"] > 80
            rows = await invoke(client, "search_history", query="gripper")
            assert rows["count"] >= 1
            row = rows["rows"][0]
            hist = await invoke(client, "inspect_history", handle=row["handle"])
            assert hist["source"] == "history" and "observation_id" not in hist
            await move("move_arm", side="left", direction="up", distance_cm=2)
            await move("move_arm", side="right", direction="up", frame="wrist", distance_cm=2)
            await move("jog_arm", joint="right_wrist_pitch", delta_deg=-5)
            await move("walk", direction="back", distance_cm=10)
            walk = current["action"]
            assert walk["estimated_forward_distance_cm"] < 0
            assert walk["estimated_lateral_distance_cm"] is not None
            assert walk["estimated_heading_change_deg"] is not None
            assert walk["accumulated_heading_error_deg"] is not None
            await move("turn", direction="left", angle_deg=10)
            await move("neutral_pose", confirm_open_both=True)
            action = asyncio.create_task(
                invoke(
                    client,
                    "move_arm",
                    observation_id=current["observation_id"],
                    side="left",
                    direction="up",
                    distance_cm=15,
                )
            )
            for _ in range(100):
                if viewer.get("/api/state").json()["active"] == "arm":
                    break
                await asyncio.sleep(0.03)
            stop = await invoke(client, "stop")
            interrupted = await action
            assert stop["interrupted"] and interrupted["action"]["execution"] == "stopped"
            print("Interrupt confirmed", flush=True)
            await asyncio.sleep(0.3)
            current = await invoke(client, "observe")
            assert current["state_time_s"] > interrupted["state_time_s"]
            end = await invoke(client, "done", observation_id=current["observation_id"])
            assert end["ended"] and "passed" not in str(end)
            assert viewer.get("/api/state").json()["completion"]["passed"] is False
            for tool, args in [("done", {}), ("grip", dict(side="left", position="close"))]:
                await invoke(
                    client,
                    tool,
                    error="episode_ended",
                    observation_id=current["observation_id"],
                    **args,
                )
            assert end["recording"]["status"] == "saved"
            decode_clip(folder, end["recording"]["frames"])

        async with stdio(port) as client:
            assert (await invoke(client, "get_task"))["ended"]
            await invoke(client, "observe", error="episode_ended")
            await invoke(client, "inspect_history", handle=row["handle"], error="unknown_handle")
    with simulator(port, max_motions=0, scene="dial") as (_, viewer, folder):
        async with stdio(port) as client:
            assert "pointer" in (await invoke(client, "get_task"))["task"]
            current = await invoke(client, "observe")
            assert current["remaining_motions"] == 0
            await invoke(
                client,
                "grip",
                side="left",
                position="close",
                observation_id=current["observation_id"],
                error="motion_limit_reached",
            )
            assert viewer.get("/api/state").json()["sequence"] == 0
            current = await invoke(client, "observe")
            await invoke(
                client, "done", observation_id=first["observation_id"], error="stale_observation"
            )
            end = await invoke(client, "done", observation_id=current["observation_id"])
            assert end["recording"]["status"] == "empty"
            assert viewer.get("/api/state").json()["completion"]["passed"] is False
    with simulator(port, scene="navigation") as (_, viewer, folder):
        async with stdio(port) as client:
            goal = await invoke(client, "get_task")
            assert "green A4" in goal["task"] and "neutral_pose" in goal["task_guidelines"]
            assert "set down any carried object" not in goal["guide"]
            first = await invoke(client, "observe")
            assert viewer.get("/api/state").json()["benchmark"] == "navigation"
            # Turning without a pickup cannot earn search or carry credit.
            scan = await invoke(
                client,
                "turn",
                direction="right",
                angle_deg=165,
                observation_id=first["observation_id"],
            )
            assert scan["action"]["execution"] == "completed"
            assert abs(scan["odometry"]["heading_deg"]) > 90
            end = await invoke(client, "done", observation_id=scan["observation_id"])
            assert end["ended"] and "passed" not in str(end) and "checks" not in str(end)
            result = viewer.get("/api/state").json()["completion"]
            assert result["benchmark"] == "navigation" and not result["passed"]
            assert not result["checks"]["Paper in camera view while holding the bottle"]
            decode_clip(folder, end["recording"]["frames"])
    print(
        "PASS stdio, simulator, interrupt, replay, video, restart, empty recording and negative Done"
    )


async def standing_smoke():
    """Exercise the same isolated stdio path as an actor, without a model call."""
    for scene in ("grasp", "bottle"):
        with simulator(
            condition="editable", scene=scene, max_motions=1, seed=520001, whole_body=True
        ) as (port, viewer, folder):
            page = viewer.get("/").text
            assert "Head RGB only" in page and "_wrist" not in page
            async with stdio(
                port, condition="editable", grasp_only=scene == "grasp", whole_body=True
            ) as client:

                async def read(name, **args):
                    return await invoke(client, name, cameras=HEAD_ONLY, **args)

                assert (await read("get_task"))["guide_version"] == 4
                first = await read("observe")
                await asyncio.sleep(3)
                latest = await read("observe")
                elapsed = latest["image_time_s"] - first["image_time_s"]
                assert elapsed > 2.8
                assert latest["recording"]["frames"] - first["recording"]["frames"] >= 30
                print(scene, "head image time advanced", round(elapsed, 2), "s", flush=True)
                for camera in ("left_wrist", "right_wrist"):
                    await read(
                        "view_camera",
                        observation_id=latest["observation_id"],
                        camera=camera,
                        error="invalid_arguments",
                    )
                args = dict(side="right", pose="open")
                await read(
                    "set_hand",
                    observation_id=first["observation_id"],
                    **args,
                    error="stale_observation",
                )
                assert viewer.get("/api/state").json()["sequence"] == 0
                if scene == "grasp":
                    # Negative control. An open hand should finish without retaining the bottle.
                    end = await read("set_hand", observation_id=latest["observation_id"], **args)
                    assert viewer.get("/api/state").json()["completion"]["passed"] is False
                else:
                    after = await read(
                        "move_arm",
                        observation_id=latest["observation_id"],
                        side="right",
                        direction="up",
                        distance_cm=4,
                    )
                    assert after["action"]["execution"] == "completed"
                    history = await read("search_history")
                    past = await read("inspect_history", handle=history["rows"][0]["handle"])
                    assert past["image_order"] == list(HEAD_ONLY)
                    end = await read("done", observation_id=after["observation_id"])
                    assert viewer.get("/api/state").json()["time"] - after["state_time_s"] >= 3
                assert end["ended"] and end["recording"]["status"] == "saved"
                decode_clip(folder, end["recording"]["frames"], size=(640, 360))
    print("PASS head-only stdio, advancing balance, stale ID, negative grasp, history and settling")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--whole-body", action="store_true")
    asyncio.run(standing_smoke() if parser.parse_args().whole_body else smoke())
