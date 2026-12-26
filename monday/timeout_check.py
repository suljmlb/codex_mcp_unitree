"""Isolate the pinned controller's timeout path. Never imports the hardware stack."""

import argparse
import ast
import contextlib
import hashlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from vision import check

GEAR = "833bc58c7bacabf8634a9d458da821bc86b179af8420075ad9824e317d054e3e"
WBC = "dae67f43d975ed8c253e50a661aeecabcc6d98665ffb80358f6d699dab3aaf2b"


def isolated(path, checksum, names, env, candidate=False):
    raw = path.read_bytes()
    check(
        hashlib.sha256(raw).hexdigest() == checksum,
        "Unexpected controller source. Refusing to run.",
    )
    if candidate:
        raw = raw.replace(
            b'self.nav_cmd = self.config["cmd_init"]', b'self.cmd = self.config["cmd_init"]'
        )
    tree = ast.parse(raw)
    cls = next(c for c in tree.body if isinstance(c, ast.ClassDef))
    tree.body = [cls]
    cls.bases = []
    cls.body = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    exec(
        compile("from __future__ import annotations\n" + ast.unparse(tree), str(path), "exec"), env
    )
    return env[cls.name]()


def fixture(repo, candidate=False):
    base = repo / "decoupled_wbc/control/policy"
    clock = SimpleNamespace(monotonic=lambda: 10.0)
    env = dict(
        np=np,
        time_module=clock,
        DEFAULT_NAV_CMD=[0.0, 0.0, 0.0],
        torch=SimpleNamespace(no_grad=contextlib.nullcontext),
        rpy=SimpleNamespace(rpyToMatrix=lambda *_: np.eye(3), matrixToRpy=lambda _: np.zeros(3)),
    )
    lower = isolated(
        base / "g1_gear_wbc_policy.py",
        GEAR,
        {"set_use_teleop_policy_cmd", "set_goal", "get_action"},
        env,
        candidate,
    )
    whole = isolated(
        base / "g1_decoupled_whole_body_policy.py", WBC, {"set_goal", "get_action"}, env
    )
    selected = []

    def call(label):
        def policy(obs):
            selected.append(label)
            return SimpleNamespace(detach=lambda: SimpleNamespace(numpy=lambda: np.zeros(15)))

        return policy

    lower.policy_1 = call("Balance")
    lower.policy_2 = call("Walk")
    lower.obs_tensor = True
    lower.use_policy_action = True
    lower.config = dict(
        cmd_init=np.zeros(3), num_actions=15, default_angles=np.zeros(15), action_scale=0.25
    )
    lower.cmd = np.zeros(3)
    whole.robot_model = SimpleNamespace(
        num_dofs=43,
        cache_forward_kinematics=lambda *a, **kw: None,
        frame_placement=lambda _: SimpleNamespace(rotation=np.eye(3)),
        get_joint_group_indices=lambda k: {
            "lower_body": list(range(15)),
            "upper_body": list(range(15, 43)),
            "arms": list(range(15, 29)),
        }[k],
    )
    upper = {"target_upper_body_pose": np.zeros(28)}
    whole.upper_body_policy = SimpleNamespace(set_goal=upper.update, get_action=lambda _: upper)
    whole.lower_body_policy = lower
    return whole, selected, clock


def exercise(repo, candidate=False):
    whole, selected, _ = fixture(repo, candidate)
    lower = whole.lower_body_policy
    whole.set_goal(dict(navigate_cmd=np.array([0.15, 0.0, 0.0]), target_time=10.04))
    whole.get_action(10.05)
    whole.get_action(11.25)
    check(not whole.is_in_teleop_mode and selected[0] == "Walk", "Timeout branch not exercised")
    return selected, lower.cmd.tolist()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    for variant in (False, True):
        policies, command = exercise(args.checkout, variant)
        print(
            "In-memory correction" if variant else "Original",
            policies,
            "command after timeout",
            command,
        )
        check(policies[-1] == ("Balance" if variant else "Walk"), "Unexpected regression result")
    print("Original failed to clear the command. No files patched. No motor or physical stop test.")
