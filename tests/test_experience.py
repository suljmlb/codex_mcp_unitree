"""Export from genuine public events, then use a new session with a new fake plant."""

import base64
import json
from unittest.mock import Mock

import pytest
from fake import SECRET, Fake

from scripts.export_experience import export, extract, find_audit
from unitree_g1_mcp.audit import Audit
from unitree_g1_mcp.contracts import TOOLS, catalog
from unitree_g1_mcp.experience import Action, Experience
from unitree_g1_mcp.server import build, call
from unitree_g1_mcp.session import Session

EPISODE = "1" * 32


async def invoke(session, tool, error=None, **args):
    result = await call(session, tool, args)
    data = json.loads(result.content[0].text)
    assert data.get("error") == error, data
    assert SECRET not in result.model_dump_json()
    return data


@pytest.fixture
async def saved(tmp_path):
    audit = Audit(tmp_path / "runs/audit/old")
    old = Session(Fake(), audit)
    build(old)
    await invoke(old, "get_task")
    first = await invoke(old, "observe")
    before = await invoke(
        old, "grip", observation_id=first["observation_id"], side="right", position="close"
    )
    await invoke(
        old,
        "move_arm",
        observation_id=before["observation_id"],
        side="left",
        direction="down",
        distance_cm=1.5,
    )
    reread = await invoke(old, "observe")
    await invoke(
        old, "grip", observation_id=reread["observation_id"], side="right", position="open"
    )
    audit.write("disconnect", run=EPISODE, ended=False, uncertain=False)
    clip = export(tmp_path, EPISODE, 2, 3, "test")
    memory = Experience.load(tmp_path / "experiences", "test")
    assert memory.clip == clip
    raw = (tmp_path / "experiences/test/experience.json").read_text()
    for key in (
        SECRET,
        EPISODE,
        old.episode,
        "request_id",
        "observation_id",
        "recording",
        "remaining_motions",
        "task_guidelines",
        "action_submitted",
    ):
        assert key not in raw
    return memory, before["observation_id"]


async def test_read_and_isolation(saved, tmp_path):
    memory, old_id = saved
    current = Session(Fake(), Audit(tmp_path / "now"), experience=memory)
    build(current)
    assert set(current.tools) == set(TOOLS) | {"inspect_experience"}
    assert catalog(experience=True)[-1].annotations.readOnlyHint
    await invoke(current, "inspect_experience", index=1, error="unknown_handle")
    task = await invoke(current, "get_task")
    info = task["experience"]
    assert info["observations"] == 4
    assert [(a["move"], a["before"], a["after"]) for a in info["moves"]] == [(2, 1, 2), (3, 3, 4)]
    assert info["moves"][0]["estimated_displacement_cm"] is None
    assert info["moves"][1]["measured_gap_mm"] == 95
    assert memory.clip.frames[0].image_time_s == 0
    assert memory.clip.frames[0].action is memory.clip.frames[2].action is None
    data = await invoke(current, "inspect_experience", index=2)
    assert data["source"] == "experience" and "observation_id" not in data
    assert "id" not in data["action"] and data["action"]["requested"]["distance_cm"] == 1.5
    assert current.live is None and current.receipt is None and current.rows == {}
    await invoke(
        current,
        "walk",
        direction="left",
        distance_cm=5,
        observation_id=old_id,
        error="stale_observation",
    )
    obs = await invoke(current, "observe")
    live, reads = current.live, current.backend.reads
    result = await call(current, "inspect_experience", {"index": 4})
    assert all("Previous episode" in b.text for b in result.content[1::2])
    assert [base64.b64decode(b.data) for b in result.content[2::2]] == list(
        memory.photos[-1].values()
    )
    await invoke(current, "inspect_experience", index=5, error="unknown_handle")
    for args in ({"index": True}, {"index": 0}, {"index": 1, "file": SECRET}, {"name": "test"}):
        await invoke(current, "inspect_experience", error="invalid_arguments", **args)
    assert current.live is live and current.backend.reads == reads and not current.backend.posts
    await invoke(
        current, "walk", direction="left", distance_cm=5, observation_id=obs["observation_id"]
    )
    assert len(current.backend.posts) == 1


async def test_off_and_different_task(saved, tmp_path):
    memory, _ = saved
    current = Session(Fake(), Audit(tmp_path / "off"))
    assert "experience" not in await invoke(current, "get_task")
    assert current.tools == list(TOOLS)
    await invoke(current, "inspect_experience", index=1, error="invalid_arguments")
    other = Session(Fake(), Audit(tmp_path / "other"), experience=memory)
    other.backend.raw["benchmark"] = "dial"
    await invoke(other, "get_task", error="unsupported_episode")
    await invoke(other, "inspect_experience", index=1, error="unknown_handle")


async def test_nonadjacent_excerpts(saved, tmp_path):
    root = tmp_path / "experiences"
    export(tmp_path, EPISODE, 1, 1, "split", also=[(3, 3)])
    memory = Experience.load(root, "split")
    current = Session(Fake(), Audit(tmp_path / "split"), experience=memory)
    build(current)
    info = (await invoke(current, "get_task"))["experience"]
    assert info["observations"] == 4 and "[1, 3]" in info["instructions"]
    assert [(m["move"], m["before"], m["after"]) for m in info["moves"]] == [(1, 1, 2), (3, 3, 4)]
    assert info["annotation"] == ""
    _, events = find_audit(tmp_path, EPISODE)
    for start, move in [(1, 1), (3, 3)]:
        single = extract(events, move, move)
        for i, frame in enumerate(single.frames, start):
            view = await invoke(current, "inspect_experience", index=i)
            assert view["index"] == i and "observation_id" not in view
            assert view["image_time_s"] == frame.image_time_s
            assert memory.clip.frames[i - 1] == frame
    await invoke(current, "inspect_experience", index=5, error="unknown_handle")
    for extra in [(1, 1), (2, 2), (3, 3)]:
        with pytest.raises(ValueError):
            export(tmp_path, EPISODE, 2, 2, "invalid", also=[extra])
        assert not (root / "invalid").exists()


async def test_incomplete_or_malformed_bundle(saved, tmp_path):
    root = tmp_path / "experiences"
    for name in ("..", "../test", "test/", "/test", ""):
        with pytest.raises(ValueError):
            Experience.load(root, name)
    with pytest.raises(FileExistsError):
        export(tmp_path, EPISODE, 2, 3, "test")
    _, events = find_audit(tmp_path, EPISODE)
    with pytest.raises(ValueError):
        extract(events, 2, 4)
    request = next(e for e in events if e.get("tool") == "move_arm")
    request["arguments"]["observation_id"] = "0" * 32
    with pytest.raises(ValueError):
        extract(events, 2, 3)
    file = root / "test/experience.json"
    raw = file.read_text()
    for field in ("requested", "angles_deg", "odometry"):
        d = json.loads(raw)
        frame = d["frames"][1]
        (frame["action"] if field == "requested" else frame)[field]["note"] = SECRET
        file.write_text(json.dumps(d))
        with pytest.raises(ValueError):
            Experience.load(root, "test")
    file.write_text(raw)
    next((root / "test").glob("*.jpg")).write_bytes(b"bad")
    with pytest.raises(ValueError):
        Experience.load(root, "test")


async def test_trial_prompt_and_private_selection(monkeypatch, saved, tmp_path):
    from contextlib import nullcontext
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import trial

    monkeypatch.setattr(trial, "ROOT", tmp_path)
    viewer = Mock()
    viewer.get.return_value.json.return_value = {"busy": False, "sequence": 0, "completion": None}
    monkeypatch.setattr(
        trial, "simulator", Mock(return_value=nullcontext((8888, viewer, tmp_path)))
    )
    prefix = ["sandbox", "-p", "profile", "codex"]
    channel = Mock(return_value=nullcontext((tmp_path, {}, prefix, [str(tmp_path / "mcp.sock")])))
    monkeypatch.setattr(trial, "channel", channel)
    monkeypatch.setattr(trial, "account_profile", Mock(return_value="profile"))
    monkeypatch.setattr(trial, "denied_checks", Mock())
    run = Mock(return_value=Mock(returncode=0, stdout=""))
    monkeypatch.setattr(trial.subprocess, "run", run)
    with pytest.raises(ValueError):
        trial.attempt(tmp_path, "drawer", experience="test")
    trial.attempt(
        tmp_path, "bottle", experience="test", model="gpt-6.3-astra", reasoning_effort="high"
    )
    channel.assert_called_once_with(8888, experience="test")
    cmd = run.call_args.args[0]
    assert "gpt-6.3-astra" in cmd and 'model_reasoning_effort="high"' in cmd
    assert "inspect_experience" in cmd[-1] and "test" not in cmd[-1]
    assert "--experience" not in cmd and EPISODE not in str(cmd)
    assert run.call_args.kwargs["timeout"] == 660


async def test_reexport_never_inherits_an_earlier_clip(saved, tmp_path):
    root = tmp_path / "experiences"
    (root / "test" / "annotation.txt").write_text("Check the alignment in move 3.")
    memory = Experience.load(root, "test")
    audit = Audit(tmp_path / "runs/audit/new")
    current = Session(Fake(), audit, experience=memory)
    build(current)
    await invoke(current, "get_task")
    await invoke(current, "inspect_experience", index=2)
    live = await invoke(current, "observe")
    # Historical reads can happen between the current observation and its command.
    await invoke(current, "inspect_experience", index=4)
    commands = [
        ("walk", dict(direction="left", distance_cm=5)),
        ("turn", dict(direction="right", angle_deg=10)),
        ("jog_arm", dict(joint="left_wrist_roll", delta_deg=-5)),
        ("neutral_pose", dict(confirm_open_both=True)),
    ]
    for name, args in commands:
        live = await invoke(current, name, observation_id=live["observation_id"], **args)
    episode = "2" * 32
    audit.write("disconnect", run=episode, ended=False, uncertain=False)
    clip = export(tmp_path, episode, 1, 4, "another")
    assert len(clip.frames) == 5
    assert [f.action.kind for f in clip.frames[1:]] == [name for name, _ in commands]
    walk = clip.frames[1].action
    assert walk.estimated_change.x_m == 0
    assert walk.requested_distance_cm == 5
    assert walk.estimated_heading_change_deg == 0
    assert Experience.load(root, "another").annotation == ""
    assert "experience" not in clip.model_dump_json()


async def test_only_selected_views_and_sensor_values_survive(saved, tmp_path):
    _, events = find_audit(tmp_path, EPISODE)
    for event in events:
        if event.get("data", {}).get("source") == "live":
            event["data"].update(pose=SECRET, score=SECRET, notes=SECRET, depth=SECRET)
    segment = extract(events, 2, 2)
    assert len(segment.frames) == 2
    assert segment.frames[0].action is None
    assert segment.frames[1].action.move == 2
    assert SECRET not in segment.model_dump_json()
    # Ensure the bundle and its recorded photos stay inseparable.
    folder = tmp_path / "experiences" / "test"
    photo = next(folder.glob("*.jpg"))
    original = photo.rename(tmp_path / "outside.jpg")
    photo.symlink_to(original)
    with pytest.raises(ValueError):
        Experience.load(folder.parent, folder.name)


def test_legacy_walk_receipts_keep_original_fields():
    old = dict(
        move=1,
        kind="walk",
        requested={"direction": "left", "distance_cm": 10.0},
        execution="completed",
        estimated_change=dict(x_m=0.01, y_m=0.1, heading_deg=-6.2),
    )
    assert Action.model_validate(old).model_dump(exclude_unset=True) == old
    with pytest.raises(ValueError):
        Action.model_validate({**old, "accumulated_heading_error_deg": 4.0})


async def test_annotation_is_optional_and_separate_from_history(saved, tmp_path):
    memory, _ = saved
    root = tmp_path / "experiences"
    note = root / "test" / "annotation.txt"
    assert note.read_bytes() == b"" and memory.summary()["annotation"] == ""
    note.unlink()
    assert Experience.load(root, "test").annotation == ""  # Old bundles.
    feedback = "Move 3 opened the hand while the object still looked tilted."
    note.write_text(feedback + "\n")
    annotated = Experience.load(root, "test")
    assert annotated.clip == memory.clip
    session = Session(Fake(), Audit(tmp_path / "annotated"), experience=annotated)
    info = (await invoke(session, "get_task"))["experience"]
    assert info["annotation"] == feedback
    assert info["moves"] == memory.summary()["moves"]
    view = await invoke(session, "inspect_experience", index=1)
    assert feedback not in json.dumps(view)
    assert not session.backend.posts
    note.write_text("A" * 2001)
    with pytest.raises(ValueError):
        Experience.load(root, "test")
    note.rename(tmp_path / "other.txt")
    note.symlink_to(tmp_path / "other.txt")
    with pytest.raises(ValueError):
        Experience.load(root, "test")
