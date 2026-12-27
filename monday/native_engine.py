"""Native CPU inference using the reviewed NVIDIA policy and joint layout.

Only the explicit hardware launcher creates G1Env. Importing this module and
running any physics checks never initializes the Unitree communication stack.
"""

import socket
import time

import decoupled_wbc
import numpy as np
import onnxruntime as ort
from decoupled_wbc.control.main.teleop.configs.configs import ControlLoopConfig
from decoupled_wbc.control.policy.wbc_policy_factory import get_wbc_policy
from decoupled_wbc.control.robot_model.instantiation.g1 import instantiate_g1_robot_model
from gear_ros import check_config, check_weights, model_info, orientation
from task_guard import REST_ARMS, Receiver
from vision import check


def configuration(interface, hands):
    cfg = ControlLoopConfig(interface=interface, with_hands=hands, enable_onscreen=False)
    mode = "sim" if interface == "sim" else "real"
    check(
        cfg.env_type == mode and (mode == "sim" or cfg.interface == interface),
        "Unexpected interface",
    )
    info = dict(cfg.to_dict(), env_type=cfg.env_type)
    check_config(info, mode, [name for _, name in socket.if_nameindex()], allow_body_only=True)
    check(not info["high_elbow_pose"], "Expected the low-elbow reference")
    check_weights(decoupled_wbc)
    return cfg


def geometry():
    model = instantiate_g1_robot_model(waist_location="lower_body", high_elbow_pose=False)
    names, upper = model_info(model)
    initial = model.get_initial_upper_body_pose()
    check(
        all(
            abs(a - REST_ARMS.get(names[i], 0.0)) < 0.01
            for a, i in zip(initial, upper, strict=True)
        ),
        "Unrecognized upper-body rest pose",
    )
    return model


def make_policy(model, settings):
    ort.disable_telemetry_events()
    return get_wbc_policy("g1", model, settings, time.monotonic())


class PhysicsPolicy:
    """Use the exact CPU lower policy under the simulator's existing guard and interpolation."""

    def __init__(self, arena):
        from can_sim import NAMES

        self.arena = arena
        self.model = geometry()
        self.order = [NAMES.index(n) for n in self.model.joint_names]
        self.lower = make_policy(
            self.model, configuration("sim", True).load_wbc_yaml()
        ).lower_body_policy
        self.lower.handle_keyboard_button("]")
        self.lower.set_use_teleop_policy_cmd(True)
        self.walking = False

    def act(self, q, dq, gyro, up, command):
        scene = self.arena
        obs = scene.state()
        full_q, full_dq = scene.policy_inputs()
        obs["q"] = full_q[self.order]
        obs["dq"] = full_dq[self.order]
        obs["floating_base_vel"] = scene.d.qvel[:6].copy()
        self.lower.set_observation(obs)
        result = self.lower.get_action(
            interpolated_navigate_cmd=np.asarray(command, dtype=np.float32)
        )
        self.walking = bool(np.linalg.norm(self.lower.cmd) >= 0.05)
        return result["body_action"][0]


class Engine:
    """One observation, one expiring task packet and one vendor action per tick."""

    def __init__(self, model, policy, env, mode):
        self.policy = policy
        self.env = env
        self.guard = Receiver(model, mode)
        self.last = None

    def step(self, obs, packet, now):
        for key, n in (
            ("q", 43),
            ("dq", 43),
            ("tau_est", 43),
            ("floating_base_pose", 7),
            ("floating_base_vel", 6),
        ):
            check(
                np.shape(obs[key]) == (n,) and np.isfinite(obs[key]).all(),
                "Bad sensor data: " + key,
            )
        _, tilt = orientation(obs["floating_base_pose"])
        check(tilt < 15, "Excessive body tilt. Operator recovery required")
        if self.last is not None and not 0 < now - self.last < 0.075:
            self.guard.fail("Controller deadline missed", now, self.policy)
        self.last = now
        self.policy.set_observation(obs)
        if packet is not None and (type(packet) is not dict or set(packet) != {"g1_task"}):
            self.guard.fail("Unknown operator packet", now, self.policy)
        goal = self.guard.step(packet, now, self.policy, self.env, obs)
        if goal:
            goal["interpolation_garbage_collection_time"] = now - 0.04
            self.policy.set_goal(goal)
        action = self.policy.get_action(time=now)
        check(
            np.shape(action["q"]) == (43,) and np.isfinite(action["q"]).all(),
            "Invalid whole-body action",
        )
        return action

    def status(self, obs, action, now):
        state = {k: obs[k].tolist() for k in ("q", "dq", "tau_est", "floating_base_pose")}
        state.update(
            action=action["q"].tolist(), g1_guard=self.guard.info(self.policy, self.env, now)
        )
        return dict(
            state=state,
            active=bool(self.policy.lower_body_policy.use_policy_action),
            healthy=bool(self.env.get_joint_safety_status()),
            stamp=now,
        )
