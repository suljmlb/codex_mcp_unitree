"""Local simulator-runtime tests. No network provider, account or actor required."""

import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np
import pytest
import system0 as ctrl
import world
from g1_demo.mac import gear_wbc
from plant import EMPTY, Plant, Transducers, Worker, stage, worker_command
from sensor_deck import expose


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


@pytest.mark.parametrize("task", ["bottle", "dial", "drawer"])
def test_randomized_physics(task):
    def tree(seed):
        return ET.tostring(world.scene_tree(task, world.streams(seed)[1][0]))

    assert tree(55) == tree(55) and tree(55) != tree(57)
    p = Plant(task, *world.streams(58)[1][:2])
    try:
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
