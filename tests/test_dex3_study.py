import base64
import io
import json
from pathlib import Path

import pytest
from fake import SECRET, Fake
from PIL import Image

from unitree_g1_mcp.audit import Audit
from unitree_g1_mcp.contracts import TOOLS, catalog
from unitree_g1_mcp.hand import CONDITIONS, JOINTS, POSES, SCHEMAS
from unitree_g1_mcp.observations import State, history_row
from unitree_g1_mcp.server import build, call
from unitree_g1_mcp.session import Session


class Sensors(Fake):
    def __init__(self):
        super().__init__()
        for hand in self.raw["hands"].values():
            hand["angles_deg"] = dict.fromkeys(JOINTS, 0.0)

    async def state(self):
        self.raw["time"] += 0.02
        return State.read(self.raw, dex3=True)


async def invoke(s, name, **args):
    response = await call(s, name, args)
    assert SECRET not in response.model_dump_json()
    data = json.loads(response.content[0].text)
    assert not response.isError, data
    return data, [base64.b64decode(b.data) for b in response.content if b.type == "image"]


@pytest.mark.parametrize("condition", CONDITIONS)
async def test_hand_actions(condition, tmp_path):
    backend = Sensors()
    session = Session(backend, Audit(tmp_path / "audit"), condition=condition)
    build(session)
    tools = {t.name: t for t in catalog(registry=session.registry)}
    assert tools.keys() == (TOOLS.keys() - {"grip", "neutral_pose"}) | {"set_hand"}
    task, photos = await invoke(session, "get_task")
    if condition == "absolute":
        assert not photos and "poses_deg" not in task["hand"]
    else:
        assert len(set(photos)) == 3
        assert task["hand"]["poses_deg"]["right"] == POSES
        for jpeg in photos:
            with Image.open(io.BytesIO(jpeg)) as image:
                assert image.format == "JPEG"
                image.verify()
    observation, views = await invoke(session, "observe")
    assert len(views) == 3 and "gap_mm" not in observation
    assert set(observation["fingers_deg"]["left"]) == set(JOINTS)
    arguments = dict(
        absolute=dict(degrees=POSES["wrap"]),
        illustrated=dict(degrees=POSES["wrap"]),
        discrete=dict(pose="wrap"),
        editable=dict(pose="wrap", offsets_deg={}),
        synergy=dict(thumb=1.0, finger_base=1.0, fingertip=1.0),
    )[condition]
    live = dict(side="right", observation_id=observation["observation_id"], **arguments)
    after, _ = await invoke(session, "set_hand", **live)
    assert after["action"]["execution"] == "completed"
    assert after["action"]["measured_deg"] == dict.fromkeys(JOINTS, 0.0)
    assert backend.posts == [
        dict(type="hand", side="right", degrees=dict(zip(JOINTS, POSES["wrap"], strict=True)))
    ]
    assert (await call(session, "set_hand", live)).isError
    live["observation_id"] = after["observation_id"]
    backend.raw["hands"]["right"]["angles_deg"]["index_0"] = 15
    result = await call(session, "set_hand", live)
    assert json.loads(result.content[0].text)["error"] == "stale_observation"
    assert len(backend.posts) == 1
    assert (await call(session, "grip", {})).isError


def test_deltas_and_left():
    left = dict(side="left", observation_id="0" * 32)
    args = SCHEMAS["editable"](**left, pose="wrap", offsets_deg={"index_0": 4.0})
    assert args.angles() == [0, 33, 63, -6, -87, -10, -87]
    for kwargs in ({"index_0": 21}, {"foo": 0}, {"thumb_2": -1}):
        with pytest.raises(ValueError):
            SCHEMAS["editable"](**left, pose="open", offsets_deg=kwargs)
    with pytest.raises(ValueError):
        SCHEMAS["absolute"](**left, degrees=POSES["wrap"])
    with pytest.raises(ValueError):
        SCHEMAS["synergy"](**left, thumb=1.01, finger_base=0.0, fingertip=0.0)


def test_history_sensors():
    raw = Sensors().raw
    raw["angles"].update({f"{s}_hand_{j}": 1.0 for s in ("left", "right") for j in JOINTS})
    row = history_row(
        dict(raw, id=1, action="set_hand", changed=[SECRET, "right_hand_index_1"]), dex3=True
    )
    assert row["changed"] == ["right_hand_index_1"]
    assert row["fingers_deg"]["right"]["index_1"] == 1.0
    assert SECRET not in json.dumps(row)


def test_matched_schedule(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import actor
    import dex3_batch

    cases = dex3_batch.schedule()
    assert len(set(cases)) == len(cases) == 25
    for i in range(5):
        assert {s for s, c in cases[5 * i : 5 * i + 5]} == {dex3_batch.SEEDS[i]}
        assert {c for s, c in cases[i::5]} == set(CONDITIONS)
    command = " ".join(actor.trial_command(["/tmp/test.sock"], condition="editable"))
    assert ".set_hand.approval" in command and ".grip.approval" not in command


def test_trial_prompt_and_settings(monkeypatch, tmp_path):
    from contextlib import nullcontext
    from unittest.mock import Mock

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import dex3_batch as batch
    import trial

    viewer = Mock()
    viewer.get.return_value.json.return_value = dict(
        busy=False, sequence=14, completion=dict(passed=True)
    )
    simulator = Mock(return_value=nullcontext((8771, viewer, tmp_path)))
    monkeypatch.setattr(trial, "simulator", simulator)
    prefix = ["sandbox", "-p", "profile", "codex"]
    stream = Mock(return_value=nullcontext((tmp_path, {}, prefix, ["/tmp/test.sock"])))
    monkeypatch.setattr(trial, "channel", stream)
    monkeypatch.setattr(trial, "account_profile", Mock(return_value="profile"))
    monkeypatch.setattr(trial, "denied_checks", Mock())
    run = Mock(
        side_effect=trial.subprocess.TimeoutExpired(
            ["codex"], 660, stderr=b"model: gpt-6.3-astra\nreasoning effort: high\n"
        )
    )
    monkeypatch.setattr(trial.subprocess, "run", run)
    seed = batch.SEEDS[0]
    for name, data in {
        "private": dict(seed=seed, condition="editable", scene="bottle"),
        "exit": dict(sequence=14, declared=True, fallen=False, fault=False, recording="saved"),
        "metrics": dict(held_3s=True, passed=True, full_base=True),
    }.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(data))
    result = batch.run_one(tmp_path, seed, "editable")
    assert result["settings_verified"] and result["passed"] and result["motions"] == 13
    assert result["cli_status"] == "timeout"
    simulator.assert_called_once_with(
        max_motions=100, scene="bottle", condition="editable", seed=seed
    )
    stream.assert_called_once_with(8771, experience=None, condition="editable")
    prompt = run.call_args.args[0][-1]
    assert str(seed) not in prompt and "editable" not in prompt
    assert "100 simulated movement commands and 660 seconds" in prompt


@pytest.mark.parametrize("name", CONDITIONS)
async def test_study_stdio_discovery(name, tmp_path):
    import sys

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "unitree_g1_mcp", "--run-root", str(tmp_path), "--dex3-condition", name],
        cwd=tmp_path,
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert "grip" not in tools
        assert tools["set_hand"].inputSchema == SCHEMAS[name].model_json_schema()


async def test_pilot_with_matching_audit_and_no_done(monkeypatch, tmp_path, capsys):
    import sys
    from unittest.mock import Mock

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import dex3_batch as batch

    seed, condition = batch.PILOT
    assert seed not in batch.SEEDS and condition == "illustrated"
    root = tmp_path / "runs"
    log = root / "audit" / "pilot"
    a = Audit(log)
    s = Session(Sensors(), a, condition=condition)
    build(s)
    await invoke(s, "get_task")
    obs, _ = await invoke(s, "observe")
    await invoke(
        s, "set_hand", observation_id=obs["observation_id"], side="right", degrees=POSES["wrap"]
    )
    a.write("disconnect", run="example", ended=False, uncertain=False)
    row = dict(
        run="example",
        settings_verified=True,
        cli_status="timeout",
        fault=False,
        recording="saved",
        passed=False,
    )
    monkeypatch.setattr(batch, "ROOT", tmp_path)
    checks = batch.pilot_checks(dict(row, run="different"), [log / "events.jsonl"])
    assert not checks["audit_matched"] and not checks["pose_examples"]
    assert not checks["cameras_and_encoders"] and checks["hand_commands_completed"] == 0

    def simulate(home, seed, condition, *, pilot):
        assert pilot and (seed, condition) == batch.PILOT
        log.rename(root / "audit" / "current")
        video = root / "example" / "recordings"
        video.mkdir(parents=True)
        (video / "pilot.mp4").write_bytes(b"synthetic recording")
        return row

    monkeypatch.setattr(batch, "preflight", lambda: tmp_path)
    run = Mock(side_effect=simulate)
    monkeypatch.setattr(batch, "run_one", run)
    monkeypatch.setattr(sys, "argv", ["dex3_batch.py", "--pilot"])
    batch.main()
    run.assert_called_once()
    [pilot] = root.glob("dex3-pilot-*")
    assert json.loads((pilot / "protocol.json").read_text())["cases"] == [[seed, condition]]
    result = json.loads((pilot / "pilot-checks.json").read_text())
    assert all(result.values()) and result["hand_commands_completed"] == 1
    assert "no passing Done" in capsys.readouterr().out
    assert not list(root.glob("dex3-live-*"))


def test_check_only_and_exclusive_modes(tmp_path, monkeypatch, capsys):
    import sys
    from unittest.mock import Mock

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import dex3_batch as batch

    monkeypatch.setattr(batch, "preflight", lambda: tmp_path)
    run = Mock()
    monkeypatch.setattr(batch, "run_one", run)
    monkeypatch.setattr(sys, "argv", ["dex3_batch.py", "--check"])
    batch.main()
    assert "No trial started" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["dex3_batch.py", "--pilot", "--live"])
    with pytest.raises(SystemExit):
        batch.main()
    run.assert_not_called()
