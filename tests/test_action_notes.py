"""Public motion captions stay bound to the admitted request and out of the robot."""

import json

import pytest
from fake import Fake

from scripts.export_experience import export
from scripts.record_notes import align
from unitree_g1_mcp.audit import Audit
from unitree_g1_mcp.contracts import ACTION_NOTE_GUIDE, MOTIONS, catalog
from unitree_g1_mcp.server import build, call
from unitree_g1_mcp.session import Session

NOTE = "LEFT shows both jaws around the bottle. Close to start the test lift."


@pytest.mark.parametrize("experience", [False, True])
def test_caption_contract_is_opt_in_and_only_for_movements(experience):
    for tool in catalog(action_notes=True, experience=experience):
        schema = tool.inputSchema
        assert ("action_note" in schema["properties"]) == (tool.name in MOTIONS)
        assert ("action_note" in schema.get("required", [])) == (tool.name in MOTIONS)
        if tool.name in MOTIONS:
            note = schema["properties"]["action_note"]
            assert ACTION_NOTE_GUIDE in note["description"]
            assert 'exact phrase "original pickup location"' in note["description"]
            assert note["maxLength"] == 160
    for tool in catalog(experience=experience):
        assert "action_note" not in tool.inputSchema["properties"]
        assert ACTION_NOTE_GUIDE not in tool.model_dump_json()


async def test_caption_bound_to_request_only(tmp_path):
    audit = Audit(tmp_path / "runs/audit/test")
    s = Session(Fake(), audit, action_notes=True)
    build(s)
    await call(s, "get_task", {})
    obs = json.loads((await call(s, "observe", {})).content[0].text)
    args = dict(side="right", position="close", observation_id=obs["observation_id"])
    for extra in (
        {},
        {"action_note": True},
        {"action_note": "  "},
        {"action_note": "a" * 161},
        {"action_note": "a\nb"},
    ):
        bad = await call(s, "grip", {**args, **extra})
        assert bad.isError
    stale = await call(
        s, "grip", {**args, "observation_id": "0" * 32, "action_note": "Stale caption"}
    )
    assert stale.isError and not s.backend.posts
    result = await call(s, "grip", {**args, "action_note": NOTE})
    assert not result.isError and NOTE not in result.model_dump_json()
    assert s.backend.posts == [dict(type="grip", side="right", closure=1)]
    episode = "4" * 32
    audit.write("disconnect", run=episode, ended=False, uncertain=False)
    events = list(map(json.loads, (audit.folder / "events.jsonl").read_text().splitlines()))
    timing = {
        "frames": [0, 0.08, 0.16, 5.0, 5.08, 5.16],
        "moves": [dict(sequence=1, start=4.98, end=5.1)],
    }
    [row] = align(timing, events)
    assert (row["action_note"], row["start"], row["end"]) == (NOTE, 3, 5)
    assert row["action"]["execution"] == "completed"
    [unfinished] = align(timing, [e for e in events if e["event"] != "terminal"])
    assert unfinished["action"]["execution"] == "unknown" and unfinished["action_note"] == NOTE
    clip = export(tmp_path, episode, 1, 1, "excerpt")
    assert NOTE not in clip.model_dump_json()
    assert (tmp_path / "experiences/excerpt/annotation.txt").read_text() == ""
    timing["moves"][0]["sequence"] = 2
    with pytest.raises(ValueError):
        align(timing, events)
