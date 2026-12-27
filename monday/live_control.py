"""Local operator console for one supervised, stationary visual episode."""

import secrets
import select
import sys
import time
from pathlib import Path

from episode_log import append
from gear_ros import orientation
from live_channel import MAX_SECONDS, Peer, invitation
from live_motion import Arm
from mcp_link import SOURCES
from results import save
from station import validate_frame
from tasks import idle, stream
from vision import ROOT, check, read_frame


def decision(peer, arm, driver, run, folder, watch, fresh, authorize):
    """Same turn loop for the physical console and the isolated simulator."""
    journal = folder / "operator.jsonl"
    while True:
        key, name, args = peer.request(watch)
        peer.connected()
        append(journal, name="Received", cue=name, id=key)
        if name in ("stop", "finish"):
            check(
                name == "stop" or not arm.closed,
                "Finish while gripping. Operator recovery required.",
            )
            append(
                journal,
                name="Ended",
                cue="Operator review required"
                if arm.closed or name == "stop"
                else "No further commands",
                id=key,
            )
            peer.reply(key, name)
            return name
        if name != "observe":
            request_time = time.monotonic()
            values = [args[k] for k in ("forward", "left", "up")] if name == "nudge" else []
            print("Codex", name, *values, "•", args["cue"], flush=True)
            watch()
            before = driver.snapshot_task()[1]
            path = arm.plan(before, name, values)
            if name in ("grasp", "release") or (arm.closed and not arm.lifted):
                authorize(name, peer)
            peer.connected()
            watch()
            check(
                time.monotonic() - request_time < 12 and time.monotonic() - peer.received < 25,
                "Approval expired",
            )
            arm.stable(driver.snapshot_task()[1])
            append(journal, name="Moving", cue=name, id=key)
            history = []
            try:
                run(path, history, peer)
            finally:
                save(
                    folder / (key + ".json"), dict(id=key, tool=name, arguments=args, trace=history)
                )
            arm.accept(path, driver.snapshot_task()[1])
            append(journal, name="Acknowledged", cue=name, id=key)
        frame = fresh(peer)
        header = peer.reply(key, name, frame)
        append(
            journal,
            name="Head frame",
            cue=str(header["frame"]),
            id=key,
            observation_id=header["observation_id"],
            sha256=header["sha256"],
        )


def console(d, info, conn, proof, arm, folder):
    baseline = orientation(d.snapshot_task()[1]["floating_base_pose"])[0]
    peer = Peer(conn, info)
    journal = folder / "operator.jsonl"
    started = time.monotonic()
    held_since = None
    last_sample = 0.0

    def guard():
        check(not (folder / "STOP").exists(), "Episode stop requested")
        check(time.monotonic() - started < MAX_SECONDS, "Session deadline")
        check(not held_since or time.monotonic() - held_since < 90, "Grip time limit")

    def watch(prompt=None):
        nonlocal last_sample
        guard()
        if select.select([sys.stdin], [], [], 0)[0]:
            answer = sys.stdin.readline().strip()
            if prompt and answer == prompt:
                return True
            raise InterruptedError("Operator stopped")
        d.check_graph(True)
        _, state, g = d.snapshot_task()
        check(
            g["proof"] == proof and not g["run"] and max(map(abs, g["applied"])) < 0.001,
            "Controller changed or moving",
        )
        check(
            abs((orientation(state["floating_base_pose"])[0] - baseline + 180) % 360 - 180) < 4,
            "Heading changed",
        )
        arm.stable(state)
        if time.monotonic() - last_sample > 0.1:
            append(
                folder / "idle.jsonl",
                frame=g["frame"],
                q=list(map(float, state["q"])),
                effort=list(map(float, state["tau_est"])),
            )
            last_sample = time.monotonic()
        return False

    def authorize(name, peer):
        code, text = {
            "grasp": ("g", "Check can between fingers and clearance to close"),
            "nudge": ("l", "Check secure grip and clearance for first lift"),
            "release": ("r", "Check that the can rests on the paper and the hand can open"),
        }[name]
        watch()
        append(journal, name="Operator check", cue=text)
        print(
            text
            + ". Type "
            + code
            + " then Enter in the operator terminal within 10 s. Enter alone stops.",
            flush=True,
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            peer.connected()
            if watch(code):
                append(journal, name="Operator approved", cue=text)
                return
            time.sleep(0.02)
        raise InterruptedError("No contact approval")

    def run(path, history, peer):
        nonlocal held_since

        def stop(_phase):
            guard()
            peer.connected()
            if select.select([sys.stdin], [], [], 0)[0]:
                sys.stdin.readline()
                raise InterruptedError("Operator stop")

        stream(d, "live", secrets.token_hex(16), history, path=path, stop=stop)
        if path.action == "grasp":
            held_since = time.monotonic()
        if path.action == "release":
            held_since = None

    def fresh(peer):
        after = time.monotonic()
        wall = time.time_ns()
        while time.monotonic() - after < 2:
            watch()
            peer.connected()
            meta, image = read_frame(d.bridge)
            validate_frame(meta, "real", d.session)
            if meta["received"] >= after and meta["stamp"] >= wall and meta["seq"] > peer.frame:
                return meta, image
            time.sleep(0.02)
        raise RuntimeError("Missing fresh post-movement frame")

    return decision(peer, arm, d, run, folder, watch, fresh, authorize)


def physical_episode(session):
    check("live" in session.options() and session.parked, "Start in the empty table neutral pose")
    d = session.d
    check(d.mode == "real" and d.with_hands, "Requires commissioned Dex3 controller")
    session.empty = session.profile = None
    meta, _ = read_frame(d.bridge)
    validate_frame(meta, "real", d.session)
    check(meta["source"] in SOURCES, "Need live head camera")
    cap = float(input("Lab-approved absolute finger effort ceiling in Nm > "))
    print("Fixed stance. One live Codex session can move the left hand repeatedly from park.")
    print(
        "Check arm clearance, stop and recovery. Stay here. Enter aborts. Monitor actual contact."
    )
    check(
        input("Type 'real live ready' to authorize this session > ").strip() == "real live ready",
        "Cancelled",
    )
    _, g, _ = idle(d)
    check(g["proof"] == session.proof, "Repeat heartbeat check")
    arm = Arm(getattr(d, "vendor", Path("/original")), d, d.snapshot_task()[1], cap)
    with invitation(d.bridge, "real", d.session, meta["source"]) as (server, info):
        folder = ROOT / "runs/episodes" / info["run"]
        print("Camera menu • m then 5. Enter here cancels.", flush=True)
        while True:
            check(time.monotonic() - info["start"] < 180, "Invitation expired")
            check(not (folder / "STOP").exists(), "Cancelled")
            ready = select.select([sys.stdin, server], [], [], 0.1)[0]
            if sys.stdin in ready:
                sys.stdin.readline()
                return
            if server in ready:
                conn, _ = server.accept()
                break
    with conn:
        check(
            (folder / "claimed").is_file() and not (folder / "STOP").exists(), "No active recorder"
        )
        session.aborted = True
        journal = folder / "operator.jsonl"
        try:
            save(
                folder / "setup.json",
                dict(
                    mode="real",
                    camera=d.session,
                    epoch=d.epoch,
                    gear=d.info,
                    hand_effort_cap=cap,
                    neutral="park",
                ),
            )
            d.arm()
            idle(d, True, 0.22)
            print(
                "LIVE • Enter here requests abort. Keep the independent stop available.", flush=True
            )
            console(d, info, conn, session.proof, arm, folder)
        except BaseException as exc:
            # Interrupt the CLI even if Codex is currently waiting on its provider.
            (folder / "STOP").touch()
            append(journal, name="Stopped", cue=str(exc) or type(exc).__name__)
            raise
        finally:
            d.disarm()
            print(
                "Episode ended. Robot may still hold a pose or object. Operator recovery required. No automatic return."
            )
