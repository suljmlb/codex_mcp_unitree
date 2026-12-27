"""Create an isolated patched WBC tree for lab review. Never start a process on the robot."""

import argparse
import difflib
import hashlib
import shutil
import sys
from pathlib import Path

from prepare import POLICY, verify
from vision import ROOT, check

LOOP = "main/teleop/run_g1_control_loop.py"
ENV = "envs/g1/g1_env.py"
LOWER = "policy/g1_gear_wbc_policy.py"
HASH = {
    LOOP: "be4541df86f1cac85252720651ffde02b4ed0ce7f29015b9414b39f662808f7e",
    ENV: "ea9a1cd3756a4d3dc075316935f7946826dc0d67436e797a18899850058ffdba",
    LOWER: "833bc58c7bacabf8634a9d458da821bc86b179af8420075ad9824e317d054e3e",
    "policy/g1_decoupled_whole_body_policy.py": "dae67f43d975ed8c253e50a661aeecabcc6d98665ffb80358f6d699dab3aaf2b",
    "policy/interpolation_policy.py": "45d98a499d95073598e182826c276a28ad9825064949bd03205040f749808b04",
    "robot_model/supplemental_info/g1/g1_supplemental_info.py": "ab973c2ca6cc84d4ac69a5b036bbc8388f22fa75106f64fdae343a2b4b3b0b6a",
}


def changed(name, text):
    def sub(old, new):
        nonlocal text
        check(text.count(old) == 1, "Unexpected NVIDIA source " + name)
        text = text.replace(old, new)

    if name == LOWER:
        sub(
            'self.nav_cmd = self.config["cmd_init"].copy()',
            'self.cmd = self.config["cmd_init"].copy()',
        )
    if name == ENV:
        sub(
            '            action = safety_result["action"]',
            """            self.last_safety_ok = bool(self.last_safety_ok and safety_result["safe_to_continue"]
                                       and not safety_result["shutdown_required"])
            action = safety_result["action"]""",
        )
    if name == LOOP:
        sub(
            "    wbc_config = config.load_wbc_yaml()",
            """    wbc_config = config.load_wbc_yaml()
    if config.env_type == "real":
        from decoupled_wbc.control.g1_profile import approved
        wbc_config = approved(wbc_config)""",
        )
        sub(
            "from copy import deepcopy",
            "from copy import deepcopy\nfrom decoupled_wbc.control.task_guard import Receiver",
        )
        sub(
            "    last_teleop_cmd = None",
            "    guard = Receiver(robot_model, config.env_type)\n    last_teleop_cmd = None",
        )
        sub(
            "                    wbc_goal = {}",
            """                    upper_body_cmd = guard.step(upper_body_cmd, t_now, wbc_policy, env, obs)
                    wbc_goal = {}""",
        )
        sub(
            "                data_exp_pub.publish(msg)",
            """                msg["g1_guard"] = guard.info(wbc_policy, env, t_now)
                msg["action"] = wbc_action["q"]
                data_exp_pub.publish(msg)""",
        )
    compile(text, name, "exec")
    return text


def changes(repo):
    result = {}
    for name, digest in HASH.items():
        data = (repo / "decoupled_wbc/control" / name).read_bytes()
        check(hashlib.sha256(data).hexdigest() == digest, "Nonmatching revision: " + name)
        old = data.decode()
        new = changed(name, old)
        if old != new:
            result[name] = (old, new)
    return result


def stage(repo, dest):
    updates = changes(repo)
    verify(repo / POLICY)
    source = repo / "decoupled_wbc"
    pointers = []
    for f in source.rglob("*"):
        if f.is_file() and f.stat().st_size < 512:
            if f.read_bytes().startswith(b"version https://git-lfs.github.com/spec/"):
                pointers.append(f)
    if pointers:
        print(f"REVIEW ONLY. {len(pointers)} Git LFS assets missing, including {pointers[0]}.")
        print("Fetch the assets and rebuild before running the controller.")
    check(
        not dest.exists() and not dest.is_relative_to(source),
        "Choose a fresh directory outside decoupled_wbc",
    )
    dest.mkdir(parents=True)
    shutil.copytree(
        source,
        dest / "decoupled_wbc",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".venv", ".git", "runs"),
    )
    target = dest / "decoupled_wbc/control"
    diff = ""
    for name, (before, after) in updates.items():
        (target / name).write_text(after)
        diff += "".join(
            difflib.unified_diff(
                before.splitlines(True), after.splitlines(True), "a/" + name, "b/" + name
            )
        )
    shutil.copyfile(ROOT / "task_guard.py", target / "task_guard.py")
    shutil.copyfile(ROOT / "gait.py", target / "gait.py")
    shutil.copyfile(ROOT / "g1_profile.py", target / "g1_profile.py")
    (dest / "REVIEW.diff").write_text(diff)
    if pointers:
        (dest / "MISSING_ASSETS.txt").write_text("\n".join(map(str, pointers)))
    print("Separate tree created.", dest)
    print("Review REVIEW.diff and decoupled_wbc/control/task_guard.py. No controller launched.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        stage(args.checkout.resolve(), args.destination.resolve())
    except Exception as exc:
        sys.exit(str(exc))
