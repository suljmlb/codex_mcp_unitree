import asyncio
import base64
import json
import math
from importlib.resources import files

import jsonschema
import pytest
from fake import SECRET, Fake, cards

from unitree_g1_mcp import session as settings
from unitree_g1_mcp.audit import Audit
from unitree_g1_mcp.backend import Skydive, unique
from unitree_g1_mcp.contracts import ARMS, CAMERAS, TOOLS, catalog
from unitree_g1_mcp.observations import TASKS, Blocked
from unitree_g1_mcp.server import call
from unitree_g1_mcp.session import Session

ID = "1" * 32
GRIP = {"side": "left", "position": "close"}
MOVE = {"side": "right", "direction": "up", "distance_cm": 5}


@pytest.fixture
def rig(tmp_path):
    return Session(Fake(), Audit(tmp_path / "audit"))


async def invoke(rig, tool, *, error=None, **args):
    res = await call(rig, tool, args)
    assert SECRET not in res.model_dump_json()
    assert res.structuredContent is None
    data = json.loads(res.content[0].text)
    assert res.isError == (error is not None), data
    assert data.get("error") == error, data
    assert not {
        "pose",
        "pelvis",
        "xyz",
        "force",
        "passed",
        "checks",
        "benchmark",
        "completion",
        "tips",
        "message",
        "result",
        "yaw",
        "feet",
        "note",
        "sequence",
    } & set(data)
    for block in res.content[1::2]:
        assert block.type == "text"
    for block in res.content[2::2]:
        assert block.type == "image" and block.mimeType == "image/jpeg"
        assert SECRET.encode() not in base64.b64decode(block.data)
    if data.get("source") in ("live", "history") and "angles_deg" in data:
        assert len(res.content) == 7 and data["image_order"] == list(CAMERAS)
        assert len(data["angles_deg"]) == 29
    return data


@pytest.mark.parametrize("scene", ["bottle", "dial", "drawer", "navigation"])
async def test_get_task_selects_only_the_reviewed_guidelines(rig, scene):
    rig.backend.raw.update(benchmark=scene, task_guidelines=SECRET)
    data = await invoke(rig, "get_task")
    assert data["task"] == TASKS[scene]
    resource = files("unitree_g1_mcp").joinpath("guidelines", f"{scene}.txt")
    guide = resource.read_text(encoding="utf-8").strip()
    assert guide and data["task_guidelines"] == guide
    recovery = files("unitree_g1_mcp").joinpath("guidelines", "recovery.txt")
    shared = recovery.read_text(encoding="utf-8").strip()
    assert shared and shared in data["guide"]
    alignment = files("unitree_g1_mcp").joinpath("guidelines", "alignment.txt").read_text()
    assert "fresh RGB views" in alignment and alignment.strip() in data["guide"]
    assert "accumulated_heading_error_deg" in data["guide"]
    assert 'exact phrase "original pickup location"' in data["guide"]
    combined = data["guide"] + "\n" + guide
    assert "set down any carried object" not in combined
    assert "Keep your feet planted while holding an object" not in combined
    assert "exact pickup spot" not in combined
    if scene != "drawer":
        assert "return the tin" not in combined
    if scene != "navigation":
        assert "Never walk in any direction or turn with either arm extended" in data["guide"]
        assert "only when both hands are empty" in data["guide"]
    if scene in ("bottle", "navigation"):
        assert "both fingertips extend beyond the widest part" in guide
        assert "Avoid grasping with the fingertips alone" in guide
        assert "retract the arms, step closer and reassess alignment" in guide
        assert "Perform a test lift before carrying" in guide
    if scene == "bottle":
        assert "Never walk or turn while holding the bottle" not in combined
        assert "put the bottle back" not in combined
        assert "prefer a short step while holding the bottle" in guide
        assert "gripping elbow bent" in guide and "free arm tucked" in guide
        assert "including sideways" in guide and "After each step, stop" in guide
        assert "Never use neutral_pose while carrying" in guide
        assert "With feet planted, align" in guide
    if scene == "dial":
        assert "Keep your feet planted while engaged with the knob" in guide
    if scene == "drawer":
        assert "Never walk or turn while holding the handle or the tin" in guide
        assert "initial closed view" in guide
        steps = [
            "return the tin to its original pickup location",
            "verify stable support",
            "open the gripper and confirm",
            "return both empty arms to the ready pose",
            "take a short step forward if safe",
            "Re-grasp, test lift and align over the tray again",
            "Lower the tin onto the tray",
            "re-grasp it from the settled position",
        ]
        positions = [guide.index(step) for step in steps]
        assert positions == sorted(positions)
    if scene == "navigation":
        assert "green A4" in data["task"]
        assert "approximately 52 mm" in data["task"]
        assert "Walk toward the paper" in guide
        assert "Never use neutral_pose while carrying" in guide
        assert "estimated_displacement_cm" in data["guide"]
    assert not rig.backend.posts


def test_registry():
    assert set(TOOLS) == {
        "get_task",
        "observe",
        "view_camera",
        "move_arm",
        "jog_arm",
        "grip",
        "walk",
        "turn",
        "neutral_pose",
        "stop",
        "search_history",
        "inspect_history",
        "done",
    }
    for t in catalog():
        assert t.inputSchema["additionalProperties"] is False
        assert SECRET not in t.model_dump_json()
        assert t.annotations.readOnlyHint == (
            t.name in {"observe", "view_camera", "get_task", "search_history", "inspect_history"}
        )
        jsonschema.Draft202012Validator.check_schema(t.inputSchema)
    assert len(ARMS) == 14


@pytest.mark.parametrize(
    "tool,args",
    [
        ("reset", {}),
        ("cell", {"code": SECRET}),
        ("observe", {"url": SECRET}),
        ("get_task", {"path": SECRET}),
        ("record", {"enabled": True}),
        ("neutral_pose", {"confirm_open_both": False}),
        ("neutral_pose", {"confirm_open_both": 1}),
        ("move_arm", {**MOVE, "frame": "world"}),
        ("move_arm", {**MOVE, "direction": "north"}),
        ("move_arm", {**MOVE, "side": "both"}),
        ("move_arm", {**MOVE, "extra": 1}),
        ("grip", {**GRIP, "position": 1}),
        ("grip", {**GRIP, "side": SECRET}),
        ("jog_arm", {"joint": "waist_pitch", "delta_deg": 5}),
        ("walk", {"direction": "turn_left", "distance_cm": 6}),
        ("walk", {"direction": "back", "distance_cm": 4.99}),
        ("walk", {"direction": "left", "distance_cm": 100.1}),
        ("turn", {"direction": "left", "angle_deg": 180.1}),
        ("turn", {"direction": "right", "angle_deg": -6}),
        ("search_history", {"offset": True}),
        ("search_history", {"query": "x" * 241}),
        ("inspect_history", {"handle": "../../secrets"}),
        *[
            ("move_arm", {**MOVE, "distance_cm": x})
            for x in (True, False, None, "3", 0.09, 26, math.nan, math.inf)
        ],
        *[
            ("jog_arm", {"joint": ARMS[0], "delta_deg": x})
            for x in (0, -15.01, True, "3", 16, math.nan, -math.inf)
        ],
    ],
)
async def test_invalid_zero_backend_calls(rig, tool, args):
    if tool in ("neutral_pose", "grip", "move_arm", "jog_arm", "walk", "turn"):
        args["observation_id"] = ID
    await invoke(rig, tool, **args, error="invalid_arguments")
    assert not rig.backend.posts and not rig.backend.reads


@pytest.mark.parametrize(
    "tool,args,payload",
    [
        ("move_arm", MOVE, dict(type="arm", side="right", frame="robot", direction="up", amount=5)),
        (
            "move_arm",
            dict(side="left", direction="back", distance_cm=0.1, frame="wrist"),
            dict(type="arm", side="left", direction="back", amount=0.1, frame="wrist"),
        ),
        (
            "walk",
            dict(direction="right", distance_cm=100),
            dict(type="travel", direction="right", amount=100),
        ),
        (
            "turn",
            dict(direction="left", angle_deg=180),
            dict(type="travel", direction="turn_left", amount=180),
        ),
        (
            "jog_arm",
            dict(joint=ARMS[-1], delta_deg=-15),
            dict(type="jog", joint=ARMS[-1], degrees=-15),
        ),
        ("grip", GRIP, dict(type="grip", side="left", closure=1)),
        ("neutral_pose", dict(confirm_open_both=True), dict(type="neutral")),
    ],
)
async def test_job_and_replay(rig, tool, args, payload):
    assert (await invoke(rig, "get_task"))["guide_version"] == 2
    first = await invoke(rig, "observe")
    live = first["observation_id"]
    single = await invoke(rig, "view_camera", observation_id=live, camera="head")
    assert single["image_time_s"] == first["image_time_s"]
    after = await invoke(rig, tool, observation_id=live, **args)
    assert after["image_time_s"] > first["image_time_s"]
    assert after["action"]["execution"] == "completed"
    if tool == "move_arm":
        assert after["action"]["estimated_displacement_cm"] is None
    else:
        assert "estimated_displacement_cm" not in after["action"]
    await invoke(rig, tool, observation_id=live, **args, error="stale_observation")
    assert rig.backend.posts == [payload]
    assert rig.live.id == after["observation_id"]


@pytest.mark.parametrize(
    "status,execution,estimate,expected",
    [
        ("ok", "completed", 1.2, 1.2),
        ("ok", "completed", 0.0, 0.0),
        ("error", "failed", -0.75, -0.75),
        ("stopped", "stopped", 0.6, 0.6),
        ("ok", "completed", None, None),
        ("ok", "completed", math.nan, None),
        ("ok", "completed", SECRET, None),
        ("ok", "completed", True, None),
    ],
)
async def test_arm_receipt_is_informational(
    rig, monkeypatch, status, execution, estimate, expected
):
    submit = rig.backend.submit

    async def move(payload, before):
        sequence = await submit(payload, before)
        rig.backend.raw["result"].update(status=status, estimatedDisplacementCm=estimate)
        return sequence

    monkeypatch.setattr(rig.backend, "submit", move)
    initial = await invoke(rig, "observe")
    args = dict(side="right", direction="forward", frame="robot", distance_cm=4.0)
    result = await invoke(rig, "move_arm", observation_id=initial["observation_id"], **args)
    receipt = result["action"]
    assert receipt["execution"] == execution
    assert receipt["requested"] == args
    assert receipt["requested_distance_cm"] == 4.0
    assert receipt["estimated_displacement_cm"] == expected
    assert (await invoke(rig, "observe"))["action"] == receipt
    assert len(rig.backend.posts) == 1


async def test_unknown_arm_result_has_no_estimate(rig):
    rig.backend.dropped = True
    first = await invoke(rig, "observe")
    result = await invoke(
        rig, "move_arm", **MOVE, observation_id=first["observation_id"], error="outcome_unknown"
    )
    assert result["action"]["execution"] == "unknown"
    assert result["action"]["estimated_displacement_cm"] is None
    assert [job["type"] for job in rig.backend.posts] == ["arm", "stop"]


async def test_history(rig):
    assert not (await invoke(rig, "search_history", query=SECRET))["count"]
    first = await invoke(rig, "search_history", query="left gripper")
    assert len(first["rows"]) == 12 and first["count"] == 20
    assert len((await invoke(rig, "search_history", offset=12))["rows"]) == 8
    h = first["rows"][0]["handle"]
    assert "observation_id" not in await invoke(rig, "inspect_history", handle=h)
    await invoke(rig, "grip", observation_id=h, **GRIP, error="stale_observation")
    other = Session(Fake(), rig.audit)
    await invoke(other, "inspect_history", handle=h, error="unknown_handle")
    assert not other.backend.reads and not rig.backend.posts


@pytest.mark.parametrize("field", ["deadline", "stop", "sequence", "pose", "gap", "image", "age"])
async def test_preflight(rig, field):
    await invoke(rig, "observe")
    old = rig.live.id
    raw = rig.backend.raw
    if field == "deadline":
        rig.live.delivered -= 32
    if field == "stop":
        raw["stopGeneration"] += 1
    if field == "sequence":
        raw["sequence"] += 1
    if field == "pose":
        raw["angles"][ARMS[0]] = 15
    if field == "gap":
        raw["hands"]["left"]["gap"] = 23
    if field == "image":
        rig.backend.pics = dict(zip(CAMERAS, reversed(rig.backend.pics.values()), strict=True))
    if field == "age":
        await invoke(rig, "observe")
    await invoke(rig, "grip", **GRIP, observation_id=old, error="stale_observation")
    assert not rig.backend.posts


@pytest.mark.parametrize("defect", ["corrupt", "missing", "same", "stale", "episode", "error"])
async def test_camera_fail_closed(rig, monkeypatch, defect):
    monkeypatch.setattr(settings, "FRAME_TIMEOUT", 0.2)
    b = rig.backend
    b.empty = 1
    await invoke(rig, "observe")
    if defect == "corrupt":
        b.pics["head"] = b"bad"
    if defect == "missing":
        del b.pics["head"]
    if defect == "same":
        b.pics["left_wrist"] = b.pics["head"]
    if defect == "stale":
        b.old = True
    if defect == "episode":
        b.wrong_episode = True
    if defect == "error":
        b.raw["cameraError"] = SECRET
    await invoke(
        rig, "observe", error="episode_changed" if defect == "episode" else "camera_unavailable"
    )
    assert not rig.live


async def test_missing_sensors_and_privileged_scene(rig):
    rig.backend.raw["benchmark"] = "coffee"
    await invoke(rig, "get_task", error="unsupported_episode")
    rig.backend.raw["benchmark"] = "bottle"
    rig.backend.raw["angles"][ARMS[0]] = True
    await invoke(rig, "observe", error="unavailable")
    del rig.backend.raw["angles"][ARMS[0]]
    await invoke(rig, "observe", error="sensor_unavailable")
    with pytest.raises(ValueError):
        json.loads('{"a":1,"a":2}', object_pairs_hook=unique)


async def test_receipt_survives_camera_failure(rig):
    rig.backend.corrupt_after = True
    old = await invoke(rig, "observe")
    info = await invoke(
        rig, "grip", **GRIP, observation_id=old["observation_id"], error="camera_unavailable"
    )
    assert info["action_submitted"] and info["action"]["execution"] == "completed" and not rig.live
    rig.backend.pics = cards([1, 2, 3])
    assert (await invoke(rig, "observe"))["action"] == info["action"]


@pytest.mark.parametrize("defect", ["jump", "dropped", "delay"])
async def test_uncertain(rig, monkeypatch, defect):
    monkeypatch.setattr(settings, "ACTION_TIMEOUT", 0.15)
    setattr(rig.backend, defect, True)
    await invoke(rig, "observe")
    data = await invoke(rig, "grip", **GRIP, observation_id=rig.live.id, error="outcome_unknown")
    assert data["action"]["execution"] == "unknown" and data["operator_required"]
    await invoke(rig, "observe")
    await invoke(rig, "grip", **GRIP, observation_id=rig.live.id, error="operator_required")
    assert [x["type"] for x in rig.backend.posts] == ["grip", "stop"]


async def test_cancel(rig):
    rig.backend.delay = True
    await invoke(rig, "observe")
    task = asyncio.create_task(invoke(rig, "grip", **GRIP, observation_id=rig.live.id))
    await rig.backend.sent.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not rig.backend.raw["busy"] and rig.uncertain and not rig.live


async def test_interrupt_and_no_queue(rig):
    rig.backend.delay = True
    first = await invoke(rig, "observe")
    task = asyncio.create_task(invoke(rig, "grip", **GRIP, observation_id=rig.live.id))
    await rig.backend.sent.wait()
    await invoke(rig, "grip", **GRIP, observation_id=first["observation_id"], error="busy")
    assert (await invoke(rig, "stop"))["interrupted"]
    assert (await task)["action"]["execution"] == "stopped"
    assert [x["type"] for x in rig.backend.posts] == ["grip", "stop"]


async def test_failed_log_does_not_disable_stop(rig):
    await invoke(rig, "observe")
    rig.audit.failed = True
    await invoke(rig, "grip", **GRIP, observation_id=rig.live.id, error="audit_unavailable")
    assert (await invoke(rig, "stop"))["settled"]
    assert rig.backend.posts == [{"type": "stop"}]


@pytest.mark.parametrize("rec", ["empty", "error", "saved", "saving"])
async def test_claim_is_separate(rig, rec, monkeypatch):
    monkeypatch.setattr(settings, "SAVE_TIMEOUT", 0.05)
    rig.backend.recording = rec
    await invoke(rig, "observe")
    claim = await invoke(rig, "done", observation_id=rig.live.id)
    assert claim["ended"] and claim["recording"]["status"] == (
        "unconfirmed" if rec == "saving" else rec
    )
    await invoke(rig, "done", observation_id=ID, error="episode_ended")
    await invoke(rig, "grip", **GRIP, observation_id=ID, error="episode_ended")
    assert len(rig.backend.posts) == 1


async def test_exhausted_trial_budget_leaves_stop_and_done_available(rig):
    rig.backend.raw["remainingMotions"] = 0
    frame = await invoke(rig, "observe")
    assert frame["remaining_motions"] == 0
    await invoke(
        rig, "grip", observation_id=frame["observation_id"], **GRIP, error="motion_limit_reached"
    )
    assert not rig.backend.posts
    await invoke(rig, "stop")
    fresh = await invoke(rig, "observe")
    assert (await invoke(rig, "done", observation_id=fresh["observation_id"]))["ended"]


async def test_refuse_legacy_or_replaced_simulator_before_first_read(tmp_path):
    path = tmp_path / "8771.json"
    backend = Skydive(tmp_path, 8771, expected_run="9" * 32)
    try:
        descriptor = {"run": "a" * 32, "key": "3" * 64}
        path.write_text(json.dumps(descriptor))
        with pytest.raises(Blocked, match="unsupported_episode"):
            backend.bind()
        path.write_text(json.dumps({**descriptor, "profile": "sensor-only-v2"}))
        with pytest.raises(Blocked, match="episode_changed"):
            backend.bind()
        assert backend.lease is None
    finally:
        await backend.close()


async def test_exclusive_and_simulator_reuse(tmp_path):
    path = tmp_path / "8771.json"
    (tmp_path / ID).mkdir()
    path.write_text(json.dumps({"profile": "sensor-only-v2", "run": ID, "key": "3" * 64}))
    a, b = Skydive(tmp_path, 8771), Skydive(tmp_path, 8771)
    a.bind()
    with pytest.raises(Blocked, match="busy"):
        b.bind()
    path.write_text(json.dumps({"profile": "sensor-only-v2", "run": ID, "key": "5" * 64}))
    with pytest.raises(Blocked, match="episode_changed"):
        a.bind()
    await a.close()
    b.bind()
    await b.close()


async def test_missing_or_invalid_heading_error_is_unavailable(rig):
    assert (await rig.backend.state()).heading_error_deg is None
    for invalid in (True, "1.2", 181, -181, float("nan"), None):
        rig.backend.raw["result"]["headingErrorDeg"] = invalid
        assert (await rig.backend.state()).heading_error_deg is None


@pytest.mark.parametrize(
    "start,end,forward,left,turn",
    [(90, 85, 4, -10, -5), (0, 8, 10, 4, 8), (179, -177, -9.929, -4.174, 4)],
)
async def test_walk_feedback_in_starting_frame(rig, monkeypatch, start, end, forward, left, turn):
    rig.backend.raw["odometry"].update(x=0.5, y=0.4, heading=start)
    submit = rig.backend.submit

    async def step(payload, before):
        sequence = await submit(payload, before)
        rig.backend.raw["odometry"].update(x=0.6, y=0.44, heading=end)
        rig.backend.raw["result"]["headingErrorDeg"] = -9.25
        return sequence

    monkeypatch.setattr(rig.backend, "submit", step)
    obs = await invoke(rig, "observe")
    result = await invoke(
        rig, "walk", observation_id=obs["observation_id"], direction="right", distance_cm=10
    )
    receipt = result["action"]
    assert receipt["execution"] == "completed"
    assert receipt["estimated_change"] == dict(x_m=0.1, y_m=0.04, heading_deg=turn)
    assert receipt["requested_distance_cm"] == 10
    assert receipt["estimated_forward_distance_cm"] == pytest.approx(forward, abs=0.001)
    assert receipt["estimated_lateral_distance_cm"] == pytest.approx(left, abs=0.001)
    assert receipt["estimated_heading_change_deg"] == turn
    assert receipt["accumulated_heading_error_deg"] == -9.25
    assert len(rig.backend.posts) == 1
