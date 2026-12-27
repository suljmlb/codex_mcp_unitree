"""Physical operator terminals. No hardware startup from the installer or camera menu."""

import contextlib
import fcntl
import json
import os
import select
import subprocess
import sys
import termios
import time
import tty

from native_link import Link, NativeGear, endpoint, listener
from vision import check


def check_probe(report, settings, hands):
    streams = report["streams"]
    expected = {"rt/lowstate", "rt/secondary_imu"}
    if hands:
        expected.update({"rt/dex3/left/state", "rt/dex3/right/state"})
    check(
        report["interface"] == settings["INTERFACE"]
        and set(streams) == expected
        and all(s["stream_seen"] and not s["invalid"] for s in streams.values()),
        "Required G1 state streams missing",
    )
    body = streams["rt/lowstate"]
    check(
        body["last_mode_machine"] == settings["UNITREE_LEGGED_CONST"]["MODE_MACHINE"],
        "G1 mode_machine differs from the pinned model",
    )
    check(
        body["peak_tilt_deg"] < 10 and body["longest_gap_s"] < 0.075,
        "Check the rig and wired body stream before any startup",
    )


@contextlib.contextmanager
def keys():
    fd = sys.stdin.fileno()
    previous = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        yield fd
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)


def loop(engine, link):
    env, policy = engine.env, engine.policy
    print("Controller active. Only the operator may enable balance with ] after startup checks.")
    print("o disables policy, backtick exits. Neither replaces the independent physical stop.")
    with keys() as fd:
        due = time.monotonic()
        tick = None
        ready = False
        while True:
            time.sleep(max(0, due - time.monotonic()))
            obs = env.observe()
            now = time.monotonic()
            due = max(due + 0.02, now + 0.01)
            state = env.body().body_state_processor.robot_low_state
            check(
                state.tick != tick
                and state.mode_machine == env.config["UNITREE_LEGGED_CONST"]["MODE_MACHINE"],
                "Body state repeated or changed mode. Operator recovery required.",
            )
            tick = state.tick
            if select.select([fd], [], [], 0)[0]:
                key = os.read(fd, 1)
                if key in (b"", b"`"):
                    raise InterruptedError("Operator exit")
                if key == b"o":
                    policy.handle_keyboard_button("o")
                    engine.guard.fail("Operator disabled policy", now, policy)
                elif key == b"]" and ready and not engine.guard.fault:
                    policy.activate_policy()
                    print("Policy enabled", flush=True)
            try:
                packet = link.poll()
            except RuntimeError:
                packet = None
            if link.lost and not engine.guard.fault:
                engine.guard.fail("Operator link lost", now, policy)
            action = engine.step(obs, packet, now)
            check(time.monotonic() - now < 0.075, "Late inference. Operator recovery required.")
            env.queue_action(action)
            check(env.get_joint_safety_status(), "Vendor joint safety violation")
            if not ready and env.safety_monitor.startup_complete:
                ready = True
                print(
                    "Startup ramp complete. Verify support and stop before policy activation.",
                    flush=True,
                )
            link.report(engine.status(obs, action, now))


def controller(base):
    import laptop
    from decoupled_wbc.control.envs.g1.g1_env import G1Env
    from g1_profile import approved
    from native import command
    from native_engine import Engine, configuration, geometry, make_policy

    print("PHYSICAL G1 • trained lab operator only. Startup alone can move arms and fingers.")
    print("Review NATIVE.md and", base / "cpu/REVIEW.diff")
    print(
        "Verify the approved robot, support, independent stop, clear workspace, exclusive control and recovery."
    )
    check(
        input("Type verified after review or Enter to cancel > ").strip() == "verified", "Cancelled"
    )
    links = laptop.wired()
    check(links, "No wired IPv4 adapter")
    print("Wired adapters", links)
    interface = input("Lab-approved wired interface > ").strip()
    check(interface in links, "Unknown wired adapter")
    setup = input("Type body for walking only or dex3 for both hands > ").strip()
    check(setup in ("body", "dex3"), "Cancelled")
    hands = setup == "dex3"
    config = configuration(interface, hands)
    settings = approved(config.load_wbc_yaml())
    model = geometry()
    policy = make_policy(model, settings)
    check(
        input("Type listen for six seconds of passive state checks > ").strip() == "listen",
        "Cancelled",
    )
    path = base / f"probe-{time.time_ns()}.json"
    subprocess.run(
        [*command(sys.executable, base, "probe"), interface, setup, str(path)],
        check=True,
        timeout=35,
    )
    check_probe(json.loads(path.read_text()), settings, hands)
    phrase = f"operator approved {interface} {setup}"
    print("A compatible lab commissioning procedure is required. No automatic mode release.")
    check(
        input(f"Type '{phrase}' only when cleared to start physical control > ").strip() == phrase,
        "Cancelled",
    )
    check(laptop.wired().get(interface) == links[interface], "Interface changed")
    with listener() as server:
        link = Link(server, config.to_dict())
        env = G1Env(robot_model=model, config=settings, wbc_version=config.wbc_version)
        try:
            loop(Engine(model, policy, env, "real"), link)
        finally:
            link.close()
            env.close()


def start(base, mode):
    from native_stage import build

    check(
        sys.platform == "linux" and os.getuid() != 0 and sys.stdin.isatty() and sys.stdout.isatty(),
        "Operator requires a local Linux terminal and a normal account",
    )
    check(base == build(), "Controller files changed")
    receipt = json.loads((base / "simulation.json").read_text())
    check(
        receipt["build"] == base.name
        and receipt["complete"] is True
        and receipt["linux_sdk"] is True,
        "Run the Linux checks and simulations first",
    )
    if mode == "controller":
        with (endpoint().parent / "operator.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                controller(base)
            finally:
                print(
                    "Use the independent stop and lab recovery procedure. Exit cannot guarantee a stop."
                )
    elif mode == "tasks":
        import tasks

        def client(mode):
            check(mode == "real", "Unexpected task mode")
            driver = NativeGear(mode)
            driver.vendor = base / "original"
            return driver

        tasks.main(client, ["--mode", "real"])
