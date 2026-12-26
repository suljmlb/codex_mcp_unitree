"""The physical interface with a live stdio SDK client and synthetic peers only."""

import asyncio
import base64
import json
import secrets
import socket
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from unitree_g1_mcp.audit import Audit
from unitree_g1_mcp.physical import PhysicalSession
from unitree_g1_mcp.server import call

KIT = Path(__file__).resolve().parents[1] / "monday"
FRAMES = sorted((KIT / "frames").glob("*.jpg"))


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.syspath_prepend(str(KIT))
    import mcp_agent
    import mcp_link
    import vision

    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        root = Path(tmp)
        camera = vision.Feed("ssh", root)
        camera.accept(time.time_ns(), FRAMES[0].read_bytes())
        driver = SimpleNamespace(
            bridge=root,
            mode="real",
            with_hands=True,
            epoch=secrets.token_hex(16),
            session=camera.session,
        )
        yield SimpleNamespace(agent=mcp_agent, link=mcp_link, camera=camera, d=driver, root=root)


def data(result):
    return json.loads(result.content[0].text)


def test_no_live_offer_for_replay_or_wrong_controller(lab):
    for mode, hands in [("sim", True), ("real", False)]:
        lab.d.mode, lab.d.with_hands = mode, hands
        with pytest.raises(RuntimeError), lab.link.invitation(lab.d):
            pytest.fail()
    lab.d.with_hands = True
    with lab.link.invitation(lab.d) as (_, info):
        for source in ("replay", "ros-jpeg", "tele", "file"):
            with pytest.raises(RuntimeError):
                lab.link.Link(lab.root, lab.d.session, source, info["ticket"])
        with pytest.raises(RuntimeError):
            lab.link.offer(lab.root, lab.d.session, "0" * 32)
        with pytest.raises(RuntimeError):
            lab.link.offer(lab.root, "0" * 32)
    assert not list(lab.root.glob("*.sock"))
    assert not (lab.root / lab.link.OFFER).exists()


def test_no_motion_config_for_inspect(lab, monkeypatch):
    monkeypatch.setattr(lab.agent.shutil, "which", lambda name: "codex")
    inspect = lab.agent.command("codex", sys.executable, lab.camera, lab.root, None)
    assert "--image" not in inspect and "--ignore-user-config" in inspect
    assert not any("approval_mode" in arg or "--ticket" in arg for arg in inspect)
    assert "read-only" in inspect and "shell_tool" in inspect
    with pytest.raises(RuntimeError, match="operator"):
        lab.agent.trial(lab.camera, sys.executable, True)


async def test_read_only_real_sdk(lab):
    await asyncio.wait_for(check_script(lab), 30)


async def check_script(lab):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-B", str(KIT / "mcp_stdio.py"), "--check", cwd=lab.root
    )
    assert await proc.wait() == 0


@pytest.mark.parametrize("fault", ["changed", "expired", "altered", "different_feed"])
async def test_stale_observation_never_reaches_operator(lab, fault):
    with lab.link.invitation(lab.d) as (server, info):
        lab.camera.accept(time.time_ns(), FRAMES[1].read_bytes())
        link = lab.link.Link(lab.root, lab.d.session, "ssh", info["ticket"])
        session = PhysicalSession(link, Audit(lab.root / "audit"), "transfer")
        await call(session, "get_task", {})
        assert not (await call(session, "observe", {})).isError
        oid, meta, _ = session.live
        if fault == "expired":
            meta["received"] -= 26
        elif fault == "changed":
            (lab.root / lab.link.OFFER).unlink()
        elif fault == "altered":
            meta["sha256"] = "a" * 64
        else:
            lab.camera.session = "a" * 32
            lab.camera.accept(time.time_ns(), FRAMES[2].read_bytes())
        args = dict(observation_id=oid, cue="red")
        response = await call(session, "pick_and_place", args)
        assert data(response)["error"] == "stale_observation"
        assert data(response)["action_submitted"] is False
        server.setblocking(False)
        with pytest.raises(BlockingIOError):
            server.accept()


async def test_peer_eof_aborts(lab):
    left, right = socket.socketpair()
    with left, right:
        frame, image = lab.camera.capture()
        info = dict(ticket="b" * 32, start=0, session=lab.d.session, epoch=lab.d.epoch)
        header = dict(
            ticket=info["ticket"],
            id="c" * 32,
            cue="red",
            frame=frame,
            label="TRANSFER",
            size=len(image),
        )
        right.settimeout(3)
        _, peer = await asyncio.gather(
            asyncio.to_thread(right.sendall, lab.link.encode(header) + image),
            asyncio.to_thread(lab.link.Peer, left, info),
        )
        peer.connected()
        right.close()
        with pytest.raises(RuntimeError, match="disconnected"):
            peer.connected()


@pytest.mark.parametrize("status", ["held", "cancelled", "lost", "completed"])
async def test_supervised_stdio(lab, status):
    driver = lab.d
    audit = lab.root / "audit"
    with lab.link.invitation(driver) as (server, info):
        server.settimeout(5)
        args = [
            "-I",
            "-B",
            "-c",
            "import sys,asyncio; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
            "from mcp_stdio import serve; "
            "asyncio.run(serve(Path.cwd(),sys.argv[2],'ssh',Path('audit'),sys.argv[3]))",
            str(KIT),
            driver.session,
            info["ticket"],
        ]
        params = StdioServerParameters(command=sys.executable, args=args, cwd=lab.root)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            assert {t.name for t in (await client.list_tools()).tools} == {
                "get_task",
                "observe",
                "pick_and_place",
                "hold",
            }
            assert (await client.call_tool("observe", {})).isError
            assert data(await client.call_tool("get_task", {}))["motion_available"]
            jpeg = FRAMES[1].read_bytes()
            lab.camera.accept(time.time_ns(), jpeg)
            seen = await client.call_tool("observe", {})
            assert base64.b64decode(seen.content[-1].data) == jpeg
            oid = data(seen)["observation_id"]
            tool = "hold" if status == "held" else "pick_and_place"
            choice = dict(observation_id=oid, cue="can left of paper")
            for bad in [
                dict(choice, joint=1),
                dict(choice, cue="a\nb"),
                dict(choice, release=True),
            ]:
                assert data(await client.call_tool(tool, bad))["error"] == "invalid_arguments"
            bad = dict(choice, observation_id="0" * 32)
            assert data(await client.call_tool(tool, bad))["error"] == "stale_observation"
            pending = asyncio.create_task(client.call_tool(tool, choice))
            conn, _ = await asyncio.to_thread(server.accept)
            with conn:
                peer = await asyncio.to_thread(lab.link.Peer, conn, info)
                peer.connected()
                assert peer.hold == (status == "held")
                assert peer.proposal[1] == jpeg
                if status != "lost":
                    peer.reply(status)
            if status == "completed":
                await asyncio.sleep(2.8)
                lab.camera.accept(time.time_ns(), FRAMES[3].read_bytes())
                await asyncio.sleep(0.32)
                lab.camera.accept(time.time_ns(), FRAMES[2].read_bytes())
            answer = await asyncio.wait_for(pending, 7)
            body = data(answer)
            if status == "lost":
                assert answer.isError and body["error"] == "outcome_unknown"
                assert body["operator_required"] and body["action_submitted"]
            else:
                assert body["action"] == dict(id=peer.request_id, status=status)
                assert body["physical_success"] == "unverified"
                if status == "completed":
                    assert base64.b64decode(answer.content[-1].data) == FRAMES[2].read_bytes()
                else:
                    assert len(answer.content) == 1
            assert data(await client.call_tool(tool, choice))["error"] == "episode_ended"
            assert not (lab.root / "task.json").exists()
    if status == "lost":
        with pytest.raises(RuntimeError, match="Missing MCP receipt"):
            lab.agent.receipt(audit, True)
    else:
        assert status in lab.agent.receipt(audit, True)
    assert len(list(audit.glob("*.jpg"))) == (2 if status == "completed" else 1)


async def test_no_robot_example(lab):
    bridge = lab.link.Example((KIT / "can-example.jpg").read_bytes())
    session = PhysicalSession(bridge, Audit(lab.root / "audit"), "plan")
    assert session.tools == {"get_task", "observe", "hold", "plan_grasp"}
    assert not data(await call(session, "get_task", {}))["motion_available"]
    seen = await call(session, "observe", {})
    assert base64.b64decode(seen.content[-1].data) == (KIT / "can-example.jpg").read_bytes()
    args = dict(
        observation_id=data(seen)["observation_id"],
        cue="red can",
        can_xy=[244, 560],
        paper_xy=[510, 602],
    )
    assert (await call(session, "pick_and_place", args)).isError
    for bad in [
        dict(args, joint=1),
        dict(args, can_xy=[0.5, 500]),
        dict(args, paper_xy=[-1, 600]),
        dict(args, can_xy=[1010, 200]),
        dict(args, paper_xy=[10]),
        dict(args, paper_xy=[True, 0]),
    ]:
        assert data(await call(session, "plan_grasp", bad))["error"] == "invalid_arguments"
    assert data(await call(session, "plan_grasp", args))["action"]["status"] == "proposed"
    assert data(await call(session, "plan_grasp", args))["error"] == "episode_ended"
    assert not list(lab.root.glob("*.sock"))


@pytest.mark.parametrize("decision", ["hold", "plan_grasp"])
async def test_live_plan_is_disjoint_from_transfer(lab, decision):
    with lab.link.invitation(lab.d, "plan") as (server, info):
        server.settimeout(5)
        lab.camera.accept(time.time_ns(), (KIT / "can-example.jpg").read_bytes())
        link = lab.link.Link(lab.root, lab.d.session, "ssh", info["ticket"])
        session = PhysicalSession(link, Audit(lab.root / "audit"), link.kind)
        config = lab.agent.command(
            "codex", sys.executable, lab.camera, lab.root, info["ticket"], link.kind
        )
        assert "plan_grasp.approval_mode" in " ".join(config)
        assert "pick_and_place" not in " ".join(config)
        assert data(await call(session, "get_task", {}))["mode"] == "plan"
        seen = await call(session, "observe", {})
        args = dict(observation_id=data(seen)["observation_id"], cue="red on left")
        assert (await call(session, "pick_and_place", args)).isError
        if decision == "plan_grasp":
            args.update(can_xy=[245, 551], paper_xy=[510, 624])
        pending = asyncio.create_task(call(session, decision, args))
        conn, _ = await asyncio.to_thread(server.accept)
        with conn:
            peer = await asyncio.to_thread(lab.link.Peer, conn, info)
            assert peer.hold == (decision == "hold")
            if not peer.hold:
                assert peer.points == [[245, 551], [510, 624]]
                assert peer.proposal[0]["task"] == "plan"
                with pytest.raises(RuntimeError):
                    from task_vision import consume

                    consume(lab.d, "pick", 0, set(), proposal=peer.proposal)
            peer.reply("held" if peer.hold else "planned")
        assert data(await pending)["action"]["status"] == ("held" if peer.hold else "planned")
