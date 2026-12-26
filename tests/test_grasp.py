"""Offline coverage for the one-command benchmark and isolated launcher."""

import json
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest
from fake import SECRET, Fake

from unitree_g1_mcp.audit import Audit
from unitree_g1_mcp.backend import Skydive
from unitree_g1_mcp.contracts import catalog
from unitree_g1_mcp.grasp import profile
from unitree_g1_mcp.hand import JOINTS, POSES
from unitree_g1_mcp.observations import Blocked, State
from unitree_g1_mcp.server import build, call
from unitree_g1_mcp.session import Session


class Frozen(Fake):
    def __init__(self):
        super().__init__()
        self.raw.update(benchmark="grasp", time=0.0, remainingMotions=1)
        for hand in self.raw["hands"].values():
            hand["angles_deg"] = dict.fromkeys(JOINTS, 0.0)

    async def state(self):
        return State.read(self.raw, dex3=True)

    async def submit(self, payload, before):
        sequence = await super().submit(payload, before)
        self.raw.update(
            paused=True,
            remainingMotions=0,
            time=5.6,
            completion={"declaredDone": True, "passed": True},
        )
        self.raw["recording"].update(status="saved", frames=65)
        return sequence


async def ask(session, tool, error=None, **args):
    response = await call(session, tool, args)
    data = json.loads(response.content[0].text)
    assert response.isError == (error is not None) and data.get("error") == error, data
    assert SECRET not in response.model_dump_json()
    return data


@pytest.mark.parametrize(
    ("condition", "command"),
    [
        ("absolute", dict(degrees=POSES["wrap"])),
        ("illustrated", dict(degrees=POSES["wrap"])),
        ("discrete", dict(pose="wrap")),
        ("editable", dict(pose="wrap", offsets_deg={})),
        ("synergy", dict(thumb=1.0, finger_base=1.0, fingertip=1.0)),
    ],
)
async def test_grasp_only(condition, command, tmp_path):
    backend = Frozen()
    session = Session(backend, Audit(tmp_path), condition=condition, grasp_only=True)
    build(session)
    tools = {t.name: t for t in catalog(registry=session.registry)}
    assert set(tools) == {"get_task", "observe", "view_camera", "set_hand", "stop"}
    assert tools["set_hand"].inputSchema["properties"]["side"]["const"] == "right"
    task = await ask(session, "get_task")
    assert "blue mat" not in task["task"] and "automatically" in task["task_guidelines"]
    assert ("poses_deg" in task["hand"]) == (condition != "absolute")
    frame1 = await ask(session, "observe")
    frame2 = await ask(session, "observe")
    assert frame1["image_time_s"] == frame2["image_time_s"] == 0.0
    assert frame1["observation_id"] != frame2["observation_id"]
    args = dict(command, observation_id=frame2["observation_id"])
    await ask(session, "set_hand", "invalid_arguments", side="left", **args)
    await ask(session, "move_arm", "invalid_arguments")
    await ask(session, "done", "invalid_arguments")
    assert backend.posts == []
    result = await ask(session, "set_hand", side="right", **args)
    assert result["ended"] and result["recording"]["status"] == "saved"
    assert "passed" not in json.dumps(result)
    assert result["action"]["execution"] == "completed"
    await ask(session, "set_hand", "episode_ended", side="right", **args)
    assert backend.posts == [
        dict(type="hand", side="right", degrees=dict(zip(JOINTS, POSES["wrap"], strict=True)))
    ]


async def test_grasp_rejects_drift_and_profile_mismatch(tmp_path):
    backend = Frozen()
    session = Session(backend, Audit(tmp_path), condition="discrete", grasp_only=True)
    frame = await ask(session, "observe")
    backend.raw["time"] = 0.02
    await ask(
        session,
        "set_hand",
        "stale_observation",
        side="right",
        pose="wrap",
        observation_id=frame["observation_id"],
    )
    assert not backend.posts
    client = Skydive(tmp_path, 8881, condition="discrete", grasp_only=True)
    client.descriptor.write_text(json.dumps(dict(profile=profile("discrete"))))
    with pytest.raises(Blocked, match="unsupported_episode"):
        client.bind()
    await client.close()


@pytest.mark.parametrize("whole_body", [True, False])
def test_grasp_pilot(monkeypatch, tmp_path, capsys, whole_body):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import dex3_batch as batch
    import trial

    monkeypatch.setattr(batch, "ROOT", tmp_path)
    monkeypatch.setattr(batch, "preflight", lambda: tmp_path)
    seed, condition = batch.GRASP_PILOT
    assert seed not in batch.GRASP_SEEDS
    assert len(set(batch.schedule(batch.GRASP_SEEDS))) == 25
    sim = tmp_path / "runs" / "sim"
    sim.mkdir(parents=True)
    for key, data in {
        "private": dict(
            scene="grasp",
            seed=seed,
            condition=condition,
            whole_body=whole_body,
            cameras=["head"] if whole_body else None,
        ),
        "exit": dict(sequence=1, declared=False, fallen=False, fault=False, recording="saved"),
        "metrics": dict(
            test_completed=True,
            passed=True,
            min_lift_cm=7.1,
            min_digits=2,
            hold_seconds=3.0,
            hold_samples=151,
        ),
    }.items():
        (sim / f"{key}.json").write_text(json.dumps(data))
    viewer = Mock()
    viewer.get.return_value.json.return_value = dict(
        sequence=1, busy=False, completion=dict(automatic=True, passed=True)
    )
    simulator = Mock(return_value=nullcontext((8771, viewer, sim)))
    monkeypatch.setattr(trial, "simulator", simulator)
    stream = Mock(
        return_value=nullcontext(
            (tmp_path, {}, ["sandbox", "-p", "profile", "codex"], ["/tmp/test.sock"])
        )
    )
    monkeypatch.setattr(trial, "channel", stream)
    monkeypatch.setattr(trial, "account_profile", Mock(return_value="profile"))
    monkeypatch.setattr(trial, "denied_checks", Mock())
    cli = Mock(
        return_value=Mock(
            returncode=0, stdout="", stderr="model: gpt-6.3-astra\nreasoning effort: high"
        )
    )
    monkeypatch.setattr(trial.subprocess, "run", cli)
    flags = ["--whole-body"] if whole_body else []
    extra = {"whole_body": True} if whole_body else {}
    monkeypatch.setattr(sys, "argv", ["dex3_batch.py", "--grasp-only", "--pilot", *flags])
    old_umask = batch.os.umask(0o077)
    try:
        batch.main()
    finally:
        batch.os.umask(old_umask)
    simulator.assert_called_once_with(
        scene="grasp", condition=condition, seed=seed, max_motions=1, show_observer=True, **extra
    )
    stream.assert_called_once_with(
        8771, condition=condition, grasp_only=True, experience=None, **extra
    )
    cli.assert_called_once()
    assert cli.call_args.kwargs["timeout"] == 180
    argv = cli.call_args.args[0]
    assert ".set_hand.approval" in " ".join(argv) and ".walk.approval" not in " ".join(argv)
    assert (
        "Call set_hand once" in argv[-1]
        and str(seed) not in argv[-1]
        and "Call done" not in argv[-1]
    )
    [folder] = (tmp_path / "runs").glob("dex3-*grasp-pilot-*")
    if whole_body:
        assert "Check the head image" in argv[-1] and "three views" not in argv[-1]
        assert json.loads((folder / "protocol.json").read_text())["cameras"] == ["head"]
    assert json.loads((folder / "protocol.json").read_text())["cases"] == [[seed, condition]]
    assert "Grasp test PASS" in capsys.readouterr().out


class Balancing(Frozen):
    def __init__(self):
        super().__init__()
        self.pics = {"head": self.pics["head"]}

    async def state(self):
        if not self.raw["paused"]:
            self.raw["time"] += 0.02
        return await super().state()


@pytest.mark.parametrize("grasp_only", [True, False])
async def test_head_only(tmp_path, grasp_only):
    backend = Balancing()
    if not grasp_only:
        backend.raw["benchmark"] = "bottle"
    session = Session(
        backend, Audit(tmp_path), condition="illustrated", grasp_only=grasp_only, whole_body=True
    )
    build(session)
    tools = {t.name: t for t in catalog(registry=session.registry)}
    assert not {"turn", "walk", "neutral_pose", "grip"} & tools.keys()
    assert ("move_arm" in tools) != grasp_only
    assert tools["view_camera"].inputSchema["properties"]["camera"]["const"] == "head"
    task = await ask(session, "get_task")
    for wording in ("wrist rgb", "three views", "frozen", "free wrist"):
        assert wording not in json.dumps(task).lower()
    first = await ask(session, "observe")
    later = await ask(session, "observe")
    assert first["image_time_s"] < later["image_time_s"]
    frame = dict(observation_id=later["observation_id"])
    await ask(session, "view_camera", camera="head", **frame)
    for camera in ("left_wrist", "right_wrist"):
        await ask(session, "view_camera", "invalid_arguments", camera=camera, **frame)
    await ask(session, "walk", "invalid_arguments")
    command = dict(side="right", degrees=POSES["wrap"])
    await ask(
        session, "set_hand", "stale_observation", observation_id=first["observation_id"], **command
    )
    assert not backend.posts
    if grasp_only:
        backend.raw["time"] += 2
        result = await ask(session, "set_hand", **frame, **command)
        assert result["ended"] and len(backend.posts) == 1


async def test_head_drift_and_missing_or_extra_camera(tmp_path):
    backend = Balancing()
    session = Session(
        backend, Audit(tmp_path), condition="discrete", grasp_only=True, whole_body=True
    )
    start = await ask(session, "observe")
    backend.raw["hands"]["right"]["angles_deg"]["thumb_1"] = -25.0
    await ask(
        session,
        "set_hand",
        "stale_observation",
        observation_id=start["observation_id"],
        side="right",
        pose="wrap",
    )
    for pics in (Fake().pics, {}, {"head": b"corrupt"}):
        backend.pics = pics
        await ask(session, "observe", "camera_unavailable")
    assert not backend.posts


async def test_head_history_and_profile(monkeypatch, tmp_path):
    from unittest.mock import AsyncMock

    client = Skydive(tmp_path, 8881, condition="editable", whole_body=True)
    try:
        client.descriptor.write_text(json.dumps(dict(profile=profile("editable"))))
        with pytest.raises(Blocked, match="unsupported_episode"):
            client.bind()
        fetch = AsyncMock(return_value=b"image")
        monkeypatch.setattr(client, "_request", fetch)
        assert await client.photos(3) == {"head": b"image"}
        fetch.assert_awaited_once_with(
            "photo", params={"episode": 1, "id": 3, "camera": "head"}, photo=True
        )
    finally:
        await client.close()
