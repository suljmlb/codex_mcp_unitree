"""Offline tests for the Dex3 simulation. No desktop, sockets or hardware needed."""

import io
import json
import math
import time
from types import SimpleNamespace

import mujoco as mj
import numpy as np
import plant
import pytest
import system0 as wire
import world
from dex3 import Dex3Deck, StandingPreview
from g1_demo.mac.support import place, visual_option
from skydive.server import Stopped
from supervise import protected_handler


@pytest.mark.parametrize(
    ("task", "seed"), [("bottle", 122), ("dial", 51), ("drawer", 4), ("navigation", 23)]
)
def test_dex3_kitchen(task, seed):
    m, spawn = world.load(task, world.streams(seed)[1][0], "dex3")
    assert (m.nu, m.neq, m.ncam, m.nsensor) == (43, 0, 3, 2)
    assert b"dex1" not in m.names.lower()
    assert {m.sensor(i).name for i in range(m.nsensor)} == {"gyro", "accelerometer"}
    assert m.joint("pelvis").type[0] == mj.mjtJoint.mjJNT_FREE
    d = mj.MjData(m)
    sensors = plant.Transducers(m, np.random.default_rng(0), "dex3")
    setup = SimpleNamespace(
        root_qpos=m.joint("pelvis").qposadr[0],
        lower_qpos=sensors.addr[:15],
        default_angles=wire.REST,
        arm_qpos=sensors.addr[15:],
        arm_hold=wire.READY,
        reset=lambda: None,
    )
    place(m, d, setup, *spawn)
    for name in wire.DEX3_NAMES:
        j = m.joint(name + "_joint")
        motor = m.actuator(name)
        assert j.type[0] == mj.mjtJoint.mjJNT_HINGE
        assert j.limited[0] and j.range[0] <= 0 <= j.range[1]
        assert motor.trnid[0] == j.id and motor.ctrllimited[0]
        assert np.array_equal(motor.ctrlrange, m.jnt_actfrcrange[j.id])
        body = m.body(name + "_link")
        geoms = np.flatnonzero(m.geom_bodyid == body.id)
        assert m.geom_contype[geoms].any() and (m.geom_group[geoms] == 1).any()
    # Private geometry inspection only. Verify both the field of view and
    # line of sight to each distal link, independent of the renderer.
    for side in wire.SIDES:
        camera = side + "_wrist_rgb"
        cam = d.cam(camera)
        slope = math.tan(math.radians(m.cam(camera).fovy[0]) / 2)
        for digit in ("thumb_2", "index_1", "middle_1"):
            body = m.body(f"{side}_hand_{digit}_link")
            g = body.geomadr[0]
            ray = d.geom_xpos[g] - cam.xpos
            x, y, z = cam.xmat.reshape(3, 3).T @ ray
            assert z < 0 and abs(y) < -z * slope and abs(x) < -z * slope * 16 / 9
            hit = np.array([-1], dtype=np.int32)
            mj.mj_ray(m, d, cam.xpos, ray, visual_option().geomgroup, 1, -1, hit)
            assert hit[0] >= 0 and m.geom_bodyid[hit[0]] == body.id, (side, digit, hit)


def test_dex3_calibration_and_channels(tmp_path):
    plant.stage(tmp_path, "dex3")
    controller = wire.Controller(tmp_path)
    fk = controller.fk
    assert (fk.model.nq, fk.model.nv) == (50, 49)
    assert fk.model.ngeom == fk.model.ncam == fk.model.nu == fk.model.nsensor == 0
    assert len(wire.DEX3_NAMES) == len(set(wire.DEX3_NAMES)) == 14
    assert wire.DEX3_NAMES[3:7] == (
        "left_hand_middle_0",
        "left_hand_middle_1",
        "left_hand_index_0",
        "left_hand_index_1",
    )
    assert wire.DEX3_NAMES[10:] == (
        "right_hand_index_0",
        "right_hand_index_1",
        "right_hand_middle_0",
        "right_hand_middle_1",
    )
    assert controller.input.size == 428 and controller.output.size == 266
    m, _ = world.load("bottle", world.streams(3)[1][0], "dex3")
    s = plant.Transducers(m, np.random.default_rng(100), "dex3")
    # Anything except encoders and inertial readings would poison the channel.
    q, dq = np.full(m.nq, np.nan), np.full(m.nv, np.nan)
    q[s.addr] = np.r_[wire.REST, wire.READY]
    dq[s.vel] = 0
    q[s.hand_q] = 0
    dq[s.hand_v] = 0
    data = SimpleNamespace(
        qpos=q,
        qvel=dq,
        sensor=lambda name: SimpleNamespace(data=[0, 0, 9.81 if name == "accelerometer" else 0]),
    )
    first = s.sample(data)
    for i, name in enumerate(wire.DEX3_NAMES):
        j = m.joint(name + "_joint")
        q[j.qposadr[0]] = j.range.mean() + 0.005 * i
        dq[j.dofadr[0]] = 0.1 * i
    assert np.array_equal(first, s.sample(data))
    sample = s.sample(data)
    assert sample.shape == (92,) and np.isfinite(sample).all()
    np.testing.assert_allclose(sample[64:78], q[s.hand_q], atol=0.002)
    np.testing.assert_allclose(sample[78:], dq[s.hand_v], atol=0.02)
    response = controller.tick(wire.encode(wire.DEX3_INPUT, plant.EMPTY, sample))
    _, _, *values = wire.DEX3_OUTPUT.unpack(response)
    np.testing.assert_allclose(fk.data.qpos[fk.fingers], sample[64:78])
    assert np.all(np.abs(values[43:57]) <= fk.effort_limits[1] + 1e-6)
    assert controller.gear.history.shape == (6, 86)


@pytest.fixture
def preview(monkeypatch, tmp_path, request):
    # Exercise the real packet codecs, policy and physics in-process in this
    # test only. Production always requires a separate sandboxed worker.
    class Loopback:
        def __init__(self, hands):
            plant.stage(tmp_path, hands)
            self.controller = wire.Controller(tmp_path)

        def transact(self, command, sample):
            packet = wire.encode(wire.DEX3_INPUT, command, sample)
            status, mode, *values = wire.DEX3_OUTPUT.unpack(self.controller.tick(packet))
            return status, mode, np.asarray(values)

    monkeypatch.setattr(plant, "Worker", Loopback)
    deck = getattr(request, "param", Dex3Deck)(tmp_path / "preview", 122)
    deck.sim.b.on_step = None
    return deck


def test_dex3_independent_movement_and_archive(preview):
    deck = preview
    robot = deck.sim.b
    assert robot.evaluator is None
    assert all(set(hand) == {"angles_deg"} for hand in deck.state["hands"].values())
    assert len(deck.state["angles"]) == 29
    assert len(deck.state["pose"]) == len(deck.sim.visuals)
    assert deck.start_check() and not deck.start_check()
    peaks = {}

    def monitor():
        name = deck.action
        actual = robot.data.joint(name + "_joint").qpos[0]
        peaks[name] = max(peaks.get(name, 0), abs(actual))
        other = np.delete(robot.data.qpos[robot.sensors.hand_q], wire.DEX3_NAMES.index(name))
        assert np.max(np.abs(other)) < math.radians(2)
        if robot.calls % 2 == 0:
            deck.publish()

    robot.on_step = monitor
    deck.work(deck.jobs.get_nowait())
    assert deck.result["status"] == "ok", deck.result
    assert tuple(peaks) == wire.DEX3_NAMES
    assert all(math.radians(13) < val < math.radians(17) for val in peaks.values())
    assert np.max(np.abs(robot.reading[64:78])) < math.radians(2)
    assert not robot.fallen and robot.data.body("pelvis").xpos[2] > 0.65
    assert not np.any(robot.data.warning.number)
    assert not deck.memory.pending.empty()
    sample = deck.memory.movie.last
    assert len(sample["angles"]) == 43 and sample["gaps"] == {}
    assert deck.memory.completion is None


def test_dex3_limits_and_stop(preview):
    deck = preview
    robot = deck.sim.b
    for job in ({"type": "neutral"}, {"type": "grip", "side": "left", "closure": 1}):
        with pytest.raises(ValueError, match="Dex1"):
            robot.execute(job)
    with pytest.raises(ValueError, match="limits"):
        robot.execute(dict(type="finger", joint="right_hand_thumb_2", radians=0.25))
    assert deck.start_check()
    start = robot.calls

    def interrupt():
        if robot.calls == start + 10:
            deck.submit({"type": "stop"})
            if deck.interrupt.is_set():
                raise Stopped()

    robot.on_step = interrupt
    deck.work(deck.jobs.get_nowait())
    assert deck.result["status"] == "stopped" and robot.stopping and not deck.busy
    before = robot.reading[64:78]
    for _ in range(25):
        robot.step()
    assert not robot.stopping and not robot.fallen
    np.testing.assert_allclose(before, robot.reading[64:78], atol=math.radians(2))


@pytest.mark.parametrize("preview", [Dex3Deck, StandingPreview], indirect=True)
def test_dex3_observer_boundary(preview):
    guard = protected_handler(preview, 8771, "key", "token")

    def request(path, payload=None, authenticated=True):
        body = b"" if payload is None else json.dumps(payload).encode()
        msg = (
            f"{'GET' if payload is None else 'POST'} {path} HTTP/1.1\r\n"
            "Host: 127.0.0.1:8771\r\nOrigin: http://127.0.0.1:8771\r\n"
            "Authorization: Bearer key\r\nContent-Type: application/json\r\n"
            f"Cookie: observer_8771={'token' if authenticated else 'other'}\r\n"
            f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
        ).encode()
        out = io.BytesIO()
        sock = SimpleNamespace(makefile=lambda *args: io.BytesIO(msg + body), sendall=out.write)
        guard(sock, ("127.0.0.1", 1234), None)
        header, response = out.getvalue().split(b"\r\n\r\n", 1)
        return int(header.split()[1]), response

    assert request("/", authenticated=False)[0] == 403
    page = request("/")[1]
    assert b"Dex3" in page and b"Press Return" in page
    assert (b"left_wrist" in page) == (not preview.whole_body)
    assert (b"right_wrist" in page) == (not preview.whole_body)
    assert (b"Head RGB only" in page) == preview.whole_body
    assert request("/dex3.js")[0] == 200
    assert request("/g1/state")[0] == 403
    assert request("/g1/action", {"type": "stop"})[0] == 403
    assert request("/api/action", {"type": "check"})[0] == 403
    assert request("/api/action", {"type": "stop"})[0] == 200
    state = json.loads(request("/api/state")[1])
    assert len(state["hands"]["right"]["angles_deg"]) == 7
    assert "gap" not in state["hands"]["left"]


def test_trial_hand_and_verdict(monkeypatch, tmp_path):
    from dex3 import Dex3TrialDeck
    from dex3_controls import BenchController, hand

    monkeypatch.setattr(plant, "Worker", BenchController)
    folder = tmp_path / "episode"
    folder.mkdir()
    (folder / "benchmark.txt").write_text("bottle")
    deck = Dex3TrialDeck(folder, 611, "discrete")
    deck.sim.b.on_step = None
    assert not deck.private_metrics()["passed"]
    with pytest.raises(ValueError):
        deck.submit(dict(type="grip"))
    # Exercise the real supervisor handler without binding a socket.
    guard = protected_handler(deck, 8771, "key", "token", max_motions=2)

    def http(route, job=None, auth="key"):
        body = json.dumps(job).encode() if job else b""
        request = (
            f"{'POST' if job else 'GET'} {route} HTTP/1.1\r\n"
            "Host: 127.0.0.1:8771\r\nOrigin: http://127.0.0.1:8771\r\n"
            f"Authorization: Bearer {auth}\r\nCookie: observer_8771=token\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
            f"X-Sequence: 0\r\nX-Generation: 0\r\nX-Expires: {time.monotonic() + 2}\r\n"
            "Connection: close\r\n\r\n"
        ).encode()
        out = io.BytesIO()
        sock = SimpleNamespace(makefile=lambda *args: io.BytesIO(request + body), sendall=out.write)
        guard(sock, ("127.0.0.1", 1234), None)
        headers, response = out.getvalue().split(b"\r\n\r\n", 1)
        return int(headers.split()[1]), response

    assert b"Bottle trial" in http("/")[1]
    assert http("/api/state")[0] == 200
    assert http("/g1/state", auth="wrong")[0] == 403
    state = json.loads(http("/g1/state")[1])
    assert state["remainingMotions"] == 2 and "pose" not in state
    assert http("/api/action", hand("discrete", True))[0] == 403
    assert http("/g1/action", dict(type="grip"))[0] == 403
    assert http("/g1/action", hand("discrete", True))[0] == 200
    assert deck.sequence == 1
    deck.work(deck.jobs.get_nowait())
    state = deck.public_state(0)
    assert state["result"]["status"] == "ok" and state["lastCommand"] == "hand"
    assert abs(state["hands"]["right"]["angles_deg"]["thumb_2"] + 63) < 3
    assert "passed" not in json.dumps(state)
    assert deck.submit(hand("discrete", False)) == 2
    deck.submit({"type": "stop"})
    deck.work(deck.jobs.get_nowait())
    assert deck.public_state(1)["result"]["status"] == "stopped"
    deck.submit(dict(type="done"))
    deck.work(deck.jobs.get_nowait())
    assert deck.public_state(1)["completion"] == {"declaredDone": True}
    assert deck.memory.completion["passed"] is False


@pytest.mark.parametrize("mode", ["wrap", "open", "stop"])
def test_grasp_only_deck(tmp_path, monkeypatch, mode):
    import threading

    from dex3_controls import BenchController, hand
    from grasp_deck import GraspDeck
    from skydive.episode import Capture

    monkeypatch.setattr(plant, "Worker", BenchController)
    (tmp_path / "benchmark.txt").write_text("grasp")
    deck = GraspDeck(tmp_path, 519101, "illustrated")
    monkeypatch.setattr(deck.shutdown, "wait", lambda delay: None)
    before = deck.sim.b.data.qpos.copy()
    assert not deck.contacts(deck.sim.b.data)
    assert deck.private_metrics()["passed"] is None
    m, d = deck.sim.b.model, deck.sim.b.data
    # The initial wrist view must have a direct line of sight to the bottle.
    camera = d.cam("right_wrist_rgb")
    ray = d.body("bottle").xpos - camera.xpos
    x, y, z = camera.xmat.reshape(3, 3).T @ ray
    slope = math.tan(math.radians(m.cam("right_wrist_rgb").fovy[0]) / 2)
    assert z < 0 and abs(y) < -z * slope and abs(x) < -z * slope * 16 / 9
    hit = np.array([-1], dtype=np.int32)
    mj.mj_ray(m, d, camera.xpos, ray, visual_option().geomgroup, 1, -1, hit)
    assert hit[0] in deck.bottle_geoms
    assert deck.public_state(0)["benchmark"] == "grasp"
    assert deck.public_state(0)["time"] == 0.0
    assert not deck.private_metrics()["test_completed"]
    for job in ({"type": "done"}, {"type": "arm"}, dict(hand("absolute", True), side="left")):
        with pytest.raises(ValueError):
            deck.submit(job)
    target = hand("illustrated", mode != "open")
    if mode == "stop":
        deck.submit(target)
        deck.submit({"type": "stop"})
        deck.control_loop()
        assert deck.result["status"] == "stopped" and not deck.private_metrics()["test_completed"]
        assert np.array_equal(before, deck.sim.b.data.qpos)
    else:
        worker = threading.Thread(target=deck.control_loop, daemon=True)
        worker.start()
        time.sleep(0.15)
        assert np.array_equal(before, deck.sim.b.data.qpos)
        assert deck.submit(target) == 1
        worker.join(30)
        assert not worker.is_alive()
        result = deck.private_metrics()
        assert deck.result["status"] == "ok" and result["test_completed"]
        assert result["hold_samples"] == 151 and result["hold_seconds"] == 3.0
        assert result["passed"] == (mode == "wrap")
        trace = deck.private_trace()
        assert len(trace["samples"]) == 151 and trace["target_deg"] == target["degrees"]
        assert "min_lift_cm" not in deck.public_state(0)
        state = deck.public_state(0)
        assert state["completion"] == {"declaredDone": True} and state["sequence"] == 1
        assert "passed" not in json.dumps(state) and "min_lift_cm" not in json.dumps(state)
        frames = []
        while not deck.memory.pending.empty():
            item = deck.memory.pending.get()
            if isinstance(item, Capture) and item.movie:
                frames.append(item.frame[1])
        assert frames[0] == 0 and frames[-1] >= state["time"] - 0.1 and len(frames) > 50
    with pytest.raises(ValueError):
        deck.submit(target)


@pytest.mark.parametrize("scene", ["standing", "standing_grasp"])
def test_head_only_whole_body(scene):
    from dex3 import StandingDeck
    from grasp_deck import BalancingGraspDeck

    m, _ = world.load(scene, world.streams(520001)[1][0], "dex3")
    assert m.ncam == 1 and m.cam(0).name == "ego"
    assert (m.nu, m.neq, m.nmocap, m.opt.disableflags) == (43, 0, 0, 0)
    assert m.joint("pelvis").type[0] == mj.mjtJoint.mjJNT_FREE
    assert m.joint("bottle_free").type[0] == mj.mjtJoint.mjJNT_FREE
    assert np.allclose(m.opt.gravity, [0, 0, -9.81])
    assert StandingDeck.whole_body and BalancingGraspDeck.whole_body
    deck = StandingDeck.__new__(StandingDeck)
    with pytest.raises(ValueError, match="Travel unavailable"):
        deck.submit(dict(type="travel", direction="forward", amount=1))
