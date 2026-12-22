"""Local simulator-runtime tests. No network provider, account or actor required."""

import socket
import subprocess
from copy import copy
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import arm_feedback
import mujoco as mj
import numpy as np
import pytest
import system0 as ctrl
import world
from g1_demo.mac import gear_wbc
from navigation import NavigationEvaluator
from plant import EMPTY, Plant, Transducers, Worker, objective, stage, worker_command
from scipy.spatial.transform import Rotation
from sensor_deck import GripMovie, SensorDeck, expose


@pytest.mark.parametrize("side", ["left", "right"])
def test_recording_covers_idle_slip_and_release(tmp_path, side):
    movie = GripMovie(tmp_path, "test")

    def frame(t, gap, executing=False, final=False):
        gaps = dict(left=95, right=95)
        gaps[side] = gap
        return movie.moving(dict(time=t, gaps=gaps), executing, final)

    assert not frame(0, 95)
    assert not frame(0.08, 94)
    assert frame(0.16, 52, executing=True)
    assert not frame(0.16, 52, executing=True, final=True)
    assert not frame(0.20, 52)
    assert all(frame(i * 0.08, 52) for i in range(3, 260))
    assert frame(20.80, 6)  # Empty jaws after a slip during a long pause.
    assert frame(20.88, 95, executing=True)
    assert frame(22.80, 95)
    assert not frame(22.88, 95)


def test_nominal_tree(tmp_path):
    stage(tmp_path)
    expected = {
        "system0.py",
        "kinematics.xml",
        "GR00T-WholeBodyControl-Walk.onnx",
        "GR00T-WholeBodyControl-Balance.onnx",
    }
    assert {p.name for p in tmp_path.iterdir()} == expected
    root = ET.fromstring(world.nominal_robot())
    assert {x.tag for x in root.iter()} == {
        "mujoco",
        "compiler",
        "worldbody",
        "body",
        "joint",
        "freejoint",
        "inertial",
    }
    model = ctrl.Kinematics(tmp_path / "kinematics.xml").model
    assert model.ncam == model.nsensor == model.ngeom == model.nu == model.neq == 0
    assert {model.joint(i).name for i in range(model.njnt)} == {
        *(n + "_joint" for n in ctrl.NAMES),
        "pelvis",
        *(f"{s}_dex1_finger_joint_{i}" for s in ctrl.SIDES for i in (1, 2)),
    }


@pytest.fixture
def feedback_fk(tmp_path):
    path = tmp_path / "kinematics.xml"
    path.write_bytes(world.nominal_robot())
    return ctrl.Kinematics(path)


def arm_request(direction="forward", frame="robot", side="right"):
    return objective(dict(type="arm", side=side, direction=direction, frame=frame, amount=4))


def test_displacement_uses_zeroed_heading_and_signed_odometry(feedback_fk):
    # Initial heading is +Y in odometry, even though the IMU yaw is zero.
    q = np.r_[ctrl.REST, ctrl.READY]
    start = (q, [0, 0, np.pi / 2, 0.75, 1, 0, 0, 0])
    end = (q, [0.02, 0.012, np.pi / 2, 0.72, 1, 0, 0, 0])
    for direction, expected in [
        ("forward", 1.2),
        ("back", -1.2),
        ("left", -2.0),
        ("right", 2.0),
        ("up", -3.0),
        ("down", 3.0),
    ]:
        command = arm_request(direction)
        assert arm_feedback.displacement_cm(feedback_fk, command, start, end) == expected


@pytest.mark.parametrize("side", ["left", "right"])
def test_wrist_projection_uses_initial_axes_and_grip_offset(feedback_fk, side):
    # Rotating the final joint by 90° sweeps the 155 mm offset through a quarter circle.
    angles = np.r_[ctrl.REST, ctrl.READY]
    rotated = angles.copy()
    rotated[ctrl.NAMES.index(side + "_wrist_yaw")] += np.pi / 2
    quat = Rotation.from_euler("xyz", [0.12, -0.1, 1.1]).as_quat(scalar_first=True)
    pose = [0.5, 0.3, -0.3, 0.8, *quat]
    for direction, expected in [("forward", -15.5), ("left", 15.5), ("up", 0.0)]:
        command = arm_request(direction, "wrist", side)
        cm = arm_feedback.displacement_cm(feedback_fk, command, (angles, pose), (rotated, pose))
        assert cm == expected


def test_arm_feedback_unavailable(feedback_fk):
    sample = (np.zeros(29), [0, 0, 0, 0.75, 1, 0, 0, 0])
    invalid = (sample[0], [np.nan, *sample[1][1:]])
    assert arm_feedback.displacement_cm(None, arm_request(), sample, sample) is None
    assert arm_feedback.displacement_cm(feedback_fk, arm_request(), None, sample) is None
    assert arm_feedback.displacement_cm(feedback_fk, arm_request(), sample, invalid) is None


def test_arm_feedback_is_bound_to_one_command(feedback_fk):
    # No scene or simulator state. The stub replaces the sensor packet as Plant.step does.
    q = np.r_[ctrl.REST, ctrl.READY]
    b = SimpleNamespace(reading=q, estimate=np.array([0, 0, 0, 0.75, 1, 0, 0, 0]))
    job = dict(type="arm", side="left", direction="forward", frame="robot", amount=4)

    def execute(request):
        assert request == job
        b.estimate = b.estimate.copy()
        b.estimate[0] += 0.012
        return "Command finished"

    b.execute = execute
    deck = SimpleNamespace(
        sim=SimpleNamespace(b=b), sequence=1, feedback_fk=feedback_fk, timeline=None
    )
    assert SensorDeck.execute(deck, job, None) == "Command finished"
    assert deck.arm_feedback == (1, 1.2)
    deck.sequence = 2
    b.estimate = None
    b.execute = lambda request: "Command finished"
    assert SensorDeck.execute(deck, job, None) == "Command finished"
    assert deck.arm_feedback == (2, None)


def test_caption_timing_records_a_movement_even_when_interrupted():
    import sensor_deck

    def execute(job):
        deck.frame = (1, 4.3)
        raise sensor_deck.Stopped()

    deck = SimpleNamespace(
        sim=SimpleNamespace(b=SimpleNamespace(execute=execute), hold=lambda: None),
        sequence=7,
        frame=(1, 3.8),
        timeline={"moves": [], "frames": []},
    )
    job = {"type": "travel", "direction": "left", "amount": 10}
    with pytest.raises(sensor_deck.Stopped):
        SensorDeck.execute(deck, job, None)
    assert deck.timeline["moves"] == [dict(sequence=7, start=3.8, end=4.3)]


def test_worker_denials(tmp_path):
    stage(tmp_path)
    hidden = tmp_path.parent / "private-canary"
    hidden.write_text("private test data")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        (tmp_path / "deny.py").write_text(f"""
import socket
from pathlib import Path
assert Path('kinematics.xml').is_file()
for name in [{str(hidden)!r},{str(Path(__file__).resolve())!r}]:
    try:
        Path(name).read_bytes()
    except PermissionError:
        continue
    raise AssertionError("Unexpected file access")
try:
    socket.create_connection({listener.getsockname()!r}, timeout=1)
except PermissionError:
    pass
else:
    raise AssertionError("Unexpected socket access")
""")
        subprocess.run(
            worker_command(tmp_path.resolve(), "deny.py"), cwd=tmp_path, check=True, timeout=10
        )


def test_sensor_channel():
    model, _ = world.load("bottle", world.streams(2)[1][0])
    assert {model.sensor(i).name for i in range(model.nsensor)} == {"gyro", "accelerometer"}
    a, b = (Transducers(model, np.random.default_rng(44)) for _ in range(2))

    # Poison every non-motor coordinate including the free root and object states.
    def feed(poison):
        q = np.full(model.nq, poison)
        dq = np.full(model.nv, poison)
        q[a.addr] = np.r_[ctrl.REST, ctrl.READY]
        dq[a.vel] = 0
        q[a.hand_q] = ctrl.OPEN
        dq[a.hand_v] = 0

        def sensor(name):
            values = {"gyro": [0.0, 0, 0], "accelerometer": [0.0, 0.0, 9.81]}
            return SimpleNamespace(data=np.array(values[name]))

        return SimpleNamespace(qpos=q, qvel=dq, sensor=sensor)

    clean, poisoned = feed(0.0), feed(np.nan)
    first = a.sample(clean)
    assert ctrl.INPUT.size == 284 and first.shape == (68,)
    assert not np.array_equal(first[:29], clean.qpos[a.addr])
    assert np.array_equal(first, b.sample(poisoned))
    clean.qpos[a.addr[0]] += 0.2
    assert np.array_equal(a.sample(clean), b.sample(poisoned))  # Delayed one tick
    assert not np.array_equal(a.sample(clean), b.sample(poisoned))
    with pytest.raises(ValueError):
        a.sample(
            SimpleNamespace(qpos=np.full(model.nq, np.nan), qvel=clean.qvel, sensor=clean.sensor)
        )


def test_arm_drives_use_local_noisy_encoders_before_telemetry_delay():
    m, _ = world.load("bottle", world.streams(2)[1][0])
    s = Transducers(m, np.random.default_rng(19))
    d = mj.MjData(m)
    old = s.sample(d)
    d.qpos[s.addr[15:]] = ctrl.READY
    d.qvel[s.vel[15:]] = np.linspace(-0.7, 0.7, 14)
    delayed = s.sample(d)
    np.testing.assert_array_equal(delayed, old)
    gravity = np.linspace(-1, 1, 14)
    effort = s.arm_effort(ctrl.READY, gravity)
    # The next worker packet must contain exactly the measurements used by
    # the drives, including their bias, noise and quantization.
    measured = s.sample(d)
    q, dq = measured[15:29], measured[44:58]
    assert not np.array_equal(q, ctrl.READY)
    assert not np.array_equal(dq, d.qvel[s.vel[15:]])
    expected = gravity + ctrl.KP[15:] * (ctrl.READY - q) - ctrl.KD[15:] * dq
    np.testing.assert_allclose(effort, expected)


def test_extended_arms_settle_after_a_shoulder_disturbance():
    p = Plant("bottle", *world.streams(58)[1][:2])
    try:
        # A near-straight elbow couples shoulder yaw and wrist roll. Start
        # both arms here with opposite 1 rad/s perturbations, then hold.
        for side, sign in (("left", -1), ("right", 1)):
            i = ctrl.NAMES.index(side + "_shoulder_pitch")
            p.data.qpos[p.sensors.addr[i : i + 7]] = [
                -1.54,
                -0.09 * sign,
                -0.09 * sign,
                1.41,
                0.18 * sign,
                0.02,
                -0.21 * sign,
            ]
            p.data.qvel[p.sensors.vel[i + 2]] = sign
        p.sensors.pending = None  # Initialize telemetry at the test pose.
        p.step((ctrl.STOP, 0, 0, 0, 0.0))
        for _ in range(50):
            p.step()
        for _ in range(30):
            p.step()
            assert np.max(np.abs(p.reading[44:58])) < 0.05
    finally:
        p.worker.close()


@pytest.mark.parametrize(
    "shape,dtype",
    [
        ((360, 640), np.float32),  # Depth
        ((360, 640, 4), np.uint8),  # Extra channel
        ((360, 640, 2), np.int32),  # Segmentation
        ((360, 640, 3), np.float32),  # Not RGB8
    ],
)
def test_optics_reject_non_rgb8(shape, dtype):
    with pytest.raises(ValueError, match="RGB8"):
        expose(np.zeros(shape, dtype=dtype), np.random.default_rng(4))


def test_optical_noise():
    rng = world.streams(4)[1][-1]
    image = np.full((360, 640, 3), 120, dtype=np.uint8)
    sample = expose(image, rng)
    assert sample.std() > 1 and not np.array_equal(sample, expose(image, rng))


def test_timeout_cannot_reuse_an_old_reply():
    worker = Worker()
    try:
        worker.timeout = 0.0
        sample = np.zeros(68)
        with pytest.raises(TimeoutError):
            worker.transact(EMPTY, sample)
        with pytest.raises(RuntimeError, match="unavailable"):
            worker.transact(EMPTY, sample)
    finally:
        worker.close()


def test_gear_policy_matches_reference_on_synthetic_measurements(tmp_path):
    # Exercise the original tensor builder without constructing its simulator
    # adapter or loading any scene. Feed both networks identical invented data.
    stage(tmp_path)
    policy = ctrl.SonicGear(tmp_path)
    reference = object.__new__(gear_wbc.GearWbc)
    reference.default_angles = gear_wbc.DEFAULT_ANGLES.copy()
    reference.reset()
    reference._read = lambda measured: measured
    reference._balance, reference._walk = (
        gear_wbc._session(path) for path in gear_wbc.onnx_paths()
    )
    rng = np.random.default_rng(17)
    for speed in (0.0, 0.0, 0.17, 0.24, 0.15, 0.025, 0.0, -0.16, -0.18, 0.0):
        q = np.r_[ctrl.REST, ctrl.READY] + rng.normal(0, 0.005, 29)
        q = q.astype(np.float32)
        dq = rng.normal(0, 0.02, 29).astype(np.float32)
        gyro = rng.normal(0, 0.05, 3).astype(np.float32)
        cmd = np.array([speed, 0.0, speed * 0.3])
        measured = dict(
            q=q,
            dq=dq,
            floating_base_pose=np.array([0, 0, 0, 1.0, 0, 0, 0]),
            floating_base_vel=np.r_[np.zeros(3), gyro],
        )
        targets = policy.act(q, dq, gyro, np.array([0.0, 0.0, 1.0]), cmd)
        expected = reference.act(measured, cmd)
        np.testing.assert_array_equal(policy.history.ravel(), reference.obs_buffer)
        np.testing.assert_array_equal(targets, expected)
        assert policy.walking == (reference.mode == "walk")


def test_sidestep_reference_and_reset(tmp_path):
    stage(tmp_path)
    c = ctrl.Controller(tmp_path)
    c.fk.xy = np.zeros(2)
    c.fk.yaw = 0.0
    c.plan_travel(2, 10)
    c.fk.xy[:] = [0.03, 0.08]
    c.fk.yaw = -0.1
    c.plan_travel(2, 10)
    assert c.heading_target == 0.0
    np.testing.assert_allclose(c.shift, [-0.03, 0.12])
    # A large miss cannot reverse a small step back to the right.
    c.fk.xy[:] = 0
    c.fk.yaw = 0.0
    c.plan_travel(3, 5)
    np.testing.assert_allclose(c.shift, [0, -0.025])
    for axis in (0, 1, 4, 5):
        c.plan_travel(axis, 10)
        c.fk.yaw += 0.2
        c.plan_travel(2, 10)
        assert c.heading_target == c.fk.yaw
    for kind in (ctrl.STOP, ctrl.ZERO):
        c.begin(kind, 0, 0, 0, 0, c.target)
        assert c.heading_target is None
        c.fk.yaw -= 0.2
        c.plan_travel(2, 10)
        assert c.heading_target == c.fk.yaw
    c.ticks += ctrl.SIDE_MEMORY_TICKS + 1
    c.fk.yaw = 1.2
    c.plan_travel(3, 10)
    assert c.heading_target == c.fk.yaw


def test_late_sidestep_correction_only_turns_and_then_settles(tmp_path):
    stage(tmp_path)
    c = ctrl.Controller(tmp_path)
    c.fk.xy = np.zeros(2)
    c.fk.yaw = -np.pi + 0.06
    c.begin(ctrl.TRAVEL, 0, 2, 0, 10, c.target)
    c.fk.yaw = np.pi - 0.06
    c.progress = c.elapsed = c.seconds + 0.9
    np.testing.assert_allclose(c.reference(None), [0, 0, 1.8 * 0.12])
    c.progress = c.elapsed = c.seconds + 1.4
    np.testing.assert_array_equal(c.reference(None), np.zeros(3))
    c.progress = c.elapsed = c.seconds + 1.7
    c.reference(None)
    assert c.status == ctrl.IDLE
    np.testing.assert_array_equal(c.reference(None), np.zeros(3))


def test_replay_and_estimated_tilt(tmp_path):
    stage(tmp_path)
    a = ctrl.Controller(tmp_path)
    w = Worker()
    try:
        inputs = np.r_[
            ctrl.REST,
            ctrl.READY,
            np.zeros(29),
            np.zeros(3),
            [0.0, 0.0, 9.81],
            [ctrl.OPEN] * 2,
            [0.0, 0.0],
        ]
        assert len(inputs) == 68
        # No world loaded for either controller. Independent workers should
        # produce the same action bytes for each sample and command.
        commands = {
            30: (ctrl.ARM, 0, 4, 1, 2.0),
            190: (ctrl.STOP, 0, 0, 0, 0.0),
            210: (ctrl.TRAVEL, 0, 1, 0, 10.0),
            530: (ctrl.STOP, 0, 0, 0, 0.0),
        }
        walk = False
        for i in range(570):
            event = commands.get(i, EMPTY)
            packet = ctrl.INPUT.pack(*event, *inputs)
            status, mode, v = w.transact(event, inputs)
            assert ctrl.OUTPUT.pack(status, mode, *v) == a.tick(packet)
            walk |= bool(mode)
        assert walk and status == ctrl.IDLE
        inputs[58] = 4.0
        inputs[61:64] = 0
        for _ in range(220):
            if w.transact(EMPTY, inputs)[0] == ctrl.FALL:
                break
        else:
            pytest.fail("Gyro tilt did not trigger the estimator")
    finally:
        w.close()


@pytest.mark.parametrize("task", ["bottle", "dial", "drawer", "navigation"])
def test_randomized_physics(task):
    def tree(seed):
        return ET.tostring(world.scene_tree(task, world.streams(seed)[1][0]))

    assert tree(55) == tree(55) and tree(55) != tree(57)
    p = Plant(task, *world.streams(58)[1][:2])
    try:
        # Only the slides of each gripper are linked. No object constraints.
        m = p.model
        assert m.neq == 2
        for side in ctrl.SIDES:
            link = m.equality(f"{side}_dex1_linkage")
            assert m.eq_type[link.id] == mj.mjtEq.mjEQ_JOINT
            assert (m.eq_obj1id[link.id], m.eq_obj2id[link.id]) == tuple(
                m.joint(f"{side}_dex1_finger_joint_{i}").id for i in (1, 2)
            )
        assert not p.evaluator.result(p.data)["passed"]
        assert not p.fallen and p.data.ncon > 0
        a = p.snapshot()
        p.execute(dict(type="jog", joint="left_wrist_roll", degrees=-5))
        b = p.snapshot()
        assert b["angles"]["left_wrist_roll"] < a["angles"]["left_wrist_roll"] - 2
        assert not p.fallen
        assert all("force" not in b["hands"][s] for s in ctrl.SIDES)
        # Independent private checks only. Nothing below feeds back into the plant.
        height = p.data.body("pelvis").xpos[2]
        assert height > 0.45 and np.isfinite(p.estimate).all()
        print(
            task, "upright", round(height, 3), "m, estimated", round(float(p.estimate[3]), 3), "m"
        )
    finally:
        p.worker.close()


def test_drawer_front_hides_interior_without_blocking_slide():
    m, _ = world.load("drawer", world.streams(22)[1][0])
    d = mj.MjData(m)
    case = m.body("practice_drawer_cabinet").id
    tray = m.body("practice_drawer").id
    rail = m.geom("drawer_case_rail")
    face = m.geom("drawer_front")
    assert rail.bodyid[0] == case and face.bodyid[0] == tray
    # Check the closed aperture in cabinet coordinates, including the old
    # sightline between the front lip and the underside of the cabinet top.
    bottom = m.geom("drawer_case_bottom")
    top = m.geom("drawer_case_top")
    side = m.geom("drawer_case_side_1")
    floor = m.geom("drawer_tray_bottom")
    # Preserve hand clearance over the original lip and past the handle.
    assert face.pos[2] + face.size[2] == pytest.approx(0.114)
    assert face.size[1] == pytest.approx(0.144)
    tin_top = floor.pos[2] + floor.size[2] + 2 * m.geom("tin_body").size[1]
    assert tin_top + 0.005 < rail.pos[2] - rail.size[2]
    assert face.pos[2] - face.size[2] < bottom.pos[2] + bottom.size[2]
    assert face.pos[2] + face.size[2] > rail.pos[2] - rail.size[2]
    assert rail.pos[2] + rail.size[2] == pytest.approx(top.pos[2] - top.size[2])
    assert face.size[1] > rail.size[1]
    assert rail.size[1] == pytest.approx(side.pos[1] - side.size[1])
    for panel in (rail, side, bottom):
        assert panel.pos[0] + panel.size[0] < face.pos[0] - face.size[0]
    for opening in np.linspace(*m.joint("practice_drawer_slide").range, 11):
        d.joint("practice_drawer_slide").qpos[0] = opening
        mj.mj_fwdPosition(m, d)
        assert not any(set(m.geom_bodyid[pair]) == {case, tray} for pair in d.contact.geom)


def test_jaws_stay_centred_under_lateral_load():
    m, _ = world.load("navigation", world.streams(22)[1][0])
    d = mj.MjData(m)
    # Start in free space, halfway open. Opposite signs on the two slide
    # coordinates push both fingers in the same physical direction.
    d.joint("pelvis").qpos[2] = 3.0
    hands = Transducers(m, np.random.default_rng(1))
    d.qfrc_applied[hands.hand_v] = [2.0, -2.0]
    for _ in range(50):
        mj.mj_step(m, d)
        positions = d.qpos[hands.hand_q]
        assert np.max(np.abs(positions[:, 0] - positions[:, 1])) / 2 < 0.0005


def test_tracking_and_gait():
    p = Plant("bottle", *world.streams(125)[1][:2])
    try:

        def centre():
            wrist = p.data.body("left_wrist_yaw_link")
            return wrist.xpos + wrist.xmat.reshape(3, 3) @ ctrl.GRIP_OFFSET

        start = centre()
        p.execute(dict(type="arm", side="left", direction="up", frame="robot", amount=3))
        lift = centre()[2] - start[2]
        assert lift > 0.01
        p.execute(dict(type="travel", direction="back", amount=12))
        p.execute(dict(type="travel", direction="turn_left", amount=15))
        after = p.snapshot()
        assert not p.fallen and abs(after["odometry"]["heading"]) > 3
        for _ in range(500):
            p.step()
        assert not p.fallen and p.data.body("pelvis").xpos[2] > 0.45
        print("Independent lift check (cm)", round(100 * lift, 2), "odometry", after["odometry"])
    finally:
        p.worker.close()


def test_navigation_paper_is_a4_on_clear_counter():
    centres = []
    for seed in range(24):
        root = world.scene_tree("navigation", world.streams(seed)[1][0])
        assert root.find(".//body[@name='transfer_mat']") is None
        paper = root.find(".//body[@name='green_paper']")
        face = paper.find("geom[@name='green_a4']")
        x, y, z = np.fromstring(paper.get("pos"), sep=" ")
        w, h, thickness = np.fromstring(face.get("size"), sep=" ")
        assert np.allclose([2 * w, 2 * h], [0.297, 0.210])
        assert 2.1 < x - w < x + w < 2.95 and -0.65 < y - h < y + h < -0.35
        assert z - thickness == pytest.approx(0.92)
        centres.append((x, y))
    assert len(set(centres)) == len(centres)
    assert np.ptp(centres, axis=0)[0] > 0.3


def test_navigation_rejects_shortcuts_and_edge_contact():
    m, _ = world.load("navigation", world.streams(22)[1][0])
    d = mj.MjData(m)
    score = NavigationEvaluator(m)
    mj.mj_forward(m, d)
    target = d.geom("green_a4").xpos.copy()
    half = m.geom("green_a4").size
    radius, height, _ = m.geom("bottle_barrel").size
    bottle = d.joint("bottle_free")

    def place_on_paper(dx):
        bottle.qpos[:3] = target + [dx, 0, half[2] + height - 0.00001]
        mj.mj_forward(m, d)
        return score.result(d)

    # Even perfect placement without the preceding actions cannot pass.
    result = place_on_paper(0)
    assert not result["passed"] and result["checks"]["Whole bottle base supported on the paper"]
    score.picked = score.sighted = score.carried = True
    assert score.result(d)["passed"]
    # The base still touches the sheet but overhangs by 1 cm.
    assert not place_on_paper(half[0] - radius + 0.01)["passed"]
    assert any({a, b} == {score.barrel, score.paper} for a, b in d.contact.geom)
    assert place_on_paper(0)["passed"]
    bottle.qvel[0] = 0.2
    assert not score.result(d)["passed"]


def test_navigation_physical_carry():
    """Open-loop regression on one layout, never loaded by the actor or worker."""
    p = Plant("navigation", *world.streams(7)[1][:2])
    score = p.evaluator

    def arm(direction, amount):
        p.execute(dict(type="arm", side="right", direction=direction, frame="robot", amount=amount))

    try:
        assert not score.in_view(p.data)
        arm("up", 6)
        p.execute(dict(type="jog", joint="right_wrist_roll", degrees=12))
        arm("right", 7)
        for cm in (12, 5, 2, 1):
            arm("forward", cm)
        p.execute(dict(type="grip", side="right", closure=1))
        assert not score.picked
        arm("up", 5)
        arm("back", 6)
        assert score.picked and not score.sighted
        for _ in range(2):
            p.execute(dict(type="travel", direction="turn_right", amount=85))
        assert score.sighted and score.in_view(p.data) and not score.carried
        # Replay a lost grip to a separate scorer, without changing the live plant.
        dropped = copy(score)
        empty = mj.MjData(p.model)
        empty.time = p.data.time + 0.2
        mj.mj_forward(p.model, empty)
        dropped.observe(empty)
        assert not dropped.carrying and dropped.distance_at_sighting is None
        p.execute(dict(type="travel", direction="forward", amount=68))
        dropped.observe(p.data)
        assert not dropped.carried
        assert score.carried
        arm("down", 4.5)
        assert not score.result(p.data)["passed"]
        p.execute(dict(type="grip", side="right", closure=0))
        arm("back", 8)
        for _ in range(50):
            p.step()
        assert score.result(p.data)["passed"] and not p.fallen
    finally:
        p.worker.close()
