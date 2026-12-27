"""CPU simulation and interface checks only. No G1Env, robot discovery or control authority."""

import socket
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
from can_sim import S0, Arena
from native_engine import Engine, configuration, geometry, make_policy
from native_link import Link, encode, receive
from prepare import POLICY, verify
from results import save
from tasks import packet
from vision import ROOT, check


def compare(vendor, model, settings):
    """Compare observations and both models on the same deterministic sensor sequence."""
    reference = S0.SonicGear(vendor / POLICY)
    lower = make_policy(model, settings).lower_body_policy
    lower.handle_keyboard_button("]")
    lower.set_use_teleop_policy_cmd(True)
    body = model.get_joint_group_indices("body")
    rng = np.random.default_rng(314159)
    errors = []
    for command in ((0, 0, 0), (0.1, 0, 0), (0, -0.12, 0), (0, 0, 0.2), (0, 0, 0)):
        for _ in range(20):
            q, dq = rng.normal(0, 0.05, (2, 43))
            vel = rng.normal(0, 0.02, 6)
            pose = np.array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0])
            cmd = np.array(command, dtype=np.float32)
            lower.set_observation(dict(q=q, dq=dq, floating_base_pose=pose, floating_base_vel=vel))
            actual = lower.get_action(interpolated_navigate_cmd=cmd)["body_action"][0]
            expected = reference.act(q[body], dq[body], vel[3:], np.array([0, 0, 1]), cmd)
            errors.append(float(np.max(abs(actual - expected))))
    check(max(errors) < 1e-5, "Policy differs from the System 0 reference")
    return max(errors)


def closed_loop(vendor, model, settings):
    """Run the full controller, guard, local protocol and 43-joint physics together."""
    from can_sim import NAMES
    from decoupled_wbc.control.envs.g1.utils.joint_safety import JointSafetyMonitor
    from task_guard import REST_ARMS

    initial = [REST_ARMS.get(n, 0.0) for n in NAMES[15:]]
    arena = Arena(vendor, {"z": 0}, None, table=False, initial=initial)
    order = [NAMES.index(n) for n in model.joint_names]
    inverse = np.argsort(order)
    safety = JointSafetyMonitor(model, enable_viz=False, env_type="sim")
    env = SimpleNamespace(
        safety_monitor=safety, with_hands=True, get_joint_safety_status=lambda: True
    )
    policy = make_policy(model, settings)
    engine = Engine(model, policy, env, "sim")
    policy.activate_policy()
    client = SimpleNamespace(mode="sim", epoch=engine.guard.epoch)
    start = time.monotonic()
    times = []
    with pair() as (a, b):
        link = Link(None, {})
        link.peer = a
        a.setblocking(False)
        for i in range(270):
            time.sleep(max(0.0, start + i * 0.02 - time.monotonic()))
            now = time.monotonic()
            obs = arena.state()
            for k in ("q", "dq", "tau_est"):
                obs[k] = obs[k][order]
            obs["floating_base_vel"] = arena.d.qvel[:6].copy()
            if i == 120:
                b.send(encode(packet(client, "check", "a" * 32, 0, "begin", stamp=now)))
            if 145 <= i < 207:
                j = i - 145
                b.send(
                    encode(
                        packet(
                            client,
                            "short",
                            "b" * 32,
                            j,
                            "tick" if j else "begin",
                            speed=min(0.09, j * 0.0035),
                            stamp=now,
                        )
                    )
                )
            t = time.perf_counter()
            action = engine.step(obs, link.poll(), now)
            status = safety.handle_violations(obs, action)
            check(
                status["safe_to_continue"] and not status["shutdown_required"],
                "Joint safety fault in physics",
            )
            link.report(engine.status(obs, action, now))
            message = receive(b)
            times.append((time.perf_counter() - t) * 1000)
            arena.ctrl[:] = status["action"]["q"][inverse]
            arena.integrate()
            if i == 142:
                check(message["state"]["g1_guard"]["proof"] == "a" * 32, "Zero expiry failed")
            if i == 205:
                check(policy.lower_body_policy.cmd[0] > 0.05, "No walk selection")
        check(
            engine.guard.fault == "Task heartbeat lost" and not any(policy.lower_body_policy.cmd),
            "Lost heartbeat failed to latch zero",
        )
    return dict(compute_p99_ms=round(float(np.percentile(times, 99)), 3), fault=engine.guard.fault)


@contextmanager
def pair():
    kind = socket.SOCK_SEQPACKET if sys.platform == "linux" else socket.SOCK_STREAM
    a, b = socket.socketpair(socket.AF_UNIX, kind)
    with a, b:
        b.settimeout(1)
        yield a, b


def courses(base):
    from gait_sim import suite

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    folder = ROOT / "runs/route-sim" / stamp
    print("Simulation reports", folder, flush=True)
    suite(base / "original", folder)
    return folder


def simulate(base):
    import guard_check

    check(base.is_dir(), "Missing CPU build")
    receipt = base / "simulation.json"
    receipt.unlink(missing_ok=True)
    vendor = base / "original"
    verify(vendor / POLICY, True)
    cfg = configuration("sim", True)
    settings = cfg.load_wbc_yaml()
    model = geometry()
    linux = sys.platform == "linux"
    if linux:
        # Import only. No channel initialization, mode changes, controller or DDS discovery.
        from decoupled_wbc.control.envs.g1.g1_env import G1Env
        from unitree_sdk2py.utils.crc import CRC

        check(G1Env and CRC(), "Hardware imports failed")
    error = compare(vendor, model, settings)
    print("Largest target difference over 100 steps", error, flush=True)
    for fault in (None, "lost", "stale", "reordered"):
        guard_check.run(vendor, fault)
    result = closed_loop(vendor, model, settings)
    print("Controller in physics", result, flush=True)
    folder = courses(base)
    save(
        receipt,
        dict(
            build=base.name,
            linux_sdk=linux,
            complete=True,
            controller=result,
            error=error,
            courses=str(folder),
            time=time.time(),
        ),
    )
    print("Simulation complete. See", folder)
    print("This does not qualify hardware. Read NATIVE.md with the lab operator.")
