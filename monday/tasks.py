"""Opt-in guarded WBC trials. Requires the separate reviewed controller build."""

import argparse
import math
import os
import secrets
import select
import signal
import sys
import time
from datetime import datetime, timezone
from statistics import median

from gear_ros import Gear, bounded, orientation
from results import save
from station import StationGear
from task_guard import ACTIVE, HAND, PROTOCOL, ParkPath
from task_vision import consume, features, match
from transfer import Transfer, distance, teach, vector, walk_reference
from vision import ROOT, check


class TaskGear(StationGear):
    epoch = None
    allow_body_only = True

    def snapshot_task(self):
        data, (state, yaw, tilt) = self.snapshot()
        guard = state.get("g1_guard")
        check(
            guard and guard["protocol"] == PROTOCOL and guard["mode"] == self.mode,
            "Missing matching guarded controller. No task command sent.",
        )
        if self.epoch is None:
            self.epoch = guard["epoch"]
        check(
            guard["epoch"] == self.epoch and guard["ready"] and not guard["fault"],
            guard["fault"] or "Controller changed or not ready",
        )
        check(-0.005 <= time.monotonic() - guard["time"] <= 0.1, "Controller heartbeat stale")
        bounded(guard["applied"], 3)
        bounded(state["action"], 43)
        check(tilt < 10, "Excessive tilt")
        return data, state, guard

    def send(self, goal):
        check(
            self.pub is not None
            and set(goal) == {"g1_task"}
            and goal["g1_task"]["epoch"] == self.epoch,
            "Task controller mismatch",
        )
        # No stock WBC goal fields. Only the matching receiver can unpack a task packet.
        Gear.send(self, goal)


def packet(driver, kind, token, seq, op, speed=0.0, upper=None, stamp=None):
    return {
        "g1_task": dict(
            mode=driver.mode,
            epoch=driver.epoch,
            id=token,
            task=kind,
            seq=seq,
            op=op,
            speed=speed,
            upper=upper,
            stamp=time.monotonic() if stamp is None else stamp,
        )
    }


def idle(driver, writing=False, seconds=0.55):
    driver.check_graph(writing)
    until = time.monotonic() + seconds
    first = None
    while True:
        data, state, guard = driver.snapshot_task()
        if first is None:
            first = guard["frame"]
        check(not guard["run"] and max(map(abs, guard["applied"])) < 0.001, "Controller not idle")
        check(max(map(abs, state["dq"])) < 1.0, "Start from stationary stance")
        baseline = [float(state["action"][j]) for j in driver.upper]
        check(
            distance(baseline, [float(state["q"][j]) for j in driver.upper]) < 0.105,
            "Measured pose far from controller target",
        )
        if time.monotonic() >= until:
            check(guard["frame"] > first, "State did not advance")
            driver.check_graph(writing)
            return data, guard, baseline
        time.sleep(0.02)


def control_input(phase):
    if not select.select([sys.stdin], [], [], 0)[0]:
        return None
    line = sys.stdin.readline()
    if line.strip() == "r" and phase == "support":
        return "release"
    raise InterruptedError("Interrupted at console")


def confirm_end(driver, token, check_only, clock, sleep):
    end = clock() + 0.58
    while clock() < end:
        data, state, g = driver.snapshot_task()
        if g["done"] == token and g["run"] is None and max(map(abs, g["applied"])) < 0.001:
            check(not check_only or g["proof"] == token, "Heartbeat check not observed")
            return g
        sleep(0.015)
    raise RuntimeError("No final acknowledgment. Invoke site recovery.")


def observe_grip(driver, path, state, phase, hold, kind, empty):
    q = vector(driver, state["q"], HAND)
    if phase == "close" and hold >= 0.40 and kind == "dry":
        empty.append(q)
    if kind == "pick" and (
        (phase == "close" and hold >= 0.65) or phase in ("lift", "carry", "lower", "support")
    ):
        path.loaded(q, phase)
    if phase == "release" and hold > 0.6:
        check(
            distance(q, path.profile["poses"]["home"]["measured"][7:]) < 0.13, "Hand did not reopen"
        )


def stream(
    driver,
    kind,
    token,
    log,
    *,
    path=None,
    reference=None,
    stop=control_input,
    clock=time.monotonic,
    sleep=time.sleep,
):
    """Only send current short-horizon targets. No model or network inference in this loop."""
    hand, active, size = HAND, ACTIVE, 43
    if getattr(driver, "rehearsal", None) is not None:
        from one_arm import joints

        arm, hand, _ = joints(driver)
        check(kind in ("check", "live"), "Reduced simulation is stationary")
        active, size = arm + hand, len(driver.names)
    walking = kind in ("walk", "short")
    parking = kind in ("park", "unpark")
    moving_arm = parking or kind in ("dry", "pick", "live")
    check(walking or moving_arm or kind == "check", "Unknown task")
    check(moving_arm == (path is not None), "Unexpected transfer profile")
    if kind == "pick":
        check(path.contact is not None, "Missing empty closure verification")
    start = last = clock()
    idx = 0
    held = 0.0
    released = False
    waiting = None
    previous = ""
    frame = None
    empty = []
    lower = []
    sent = False
    ack = False
    prev_stamp = None
    initial_yaw = None
    try:
        while True:
            due = start + idx * 0.02
            sleep(max(0.0, due - clock()))
            now = clock()
            check(0 <= now - last < 0.075 and now - due < 0.055, "Client timing overrun")
            last = now
            t = now - start - held
            if idx % 5 == 0:
                driver.check_graph(True)
            data, state, g = driver.snapshot_task()
            yaw, tilt = orientation(state["floating_base_pose"])
            if initial_yaw is None:
                initial_yaw = yaw
            yaw_change = (yaw - initial_yaw + 180) % 360 - 180
            check(abs(yaw_change) < (10 if walking else 4), "Unexpected change in heading")
            check(g["run"] in (None, token), "Another task is active")
            if g["run"] == token:
                ack = True
                check(idx - 7 <= g["seq"] < idx, "Receiver acknowledgment lag")
            elif ack or now - start > 0.14:
                raise RuntimeError("Controller did not accept this run")
            if idx == 0:
                check(g["run"] is None, "Receiver not idle")
            speed = 0.0
            target = None
            phase = kind
            duration = 0.0
            stamp, img = data["head"][1]
            if walking:
                speed, duration = walk_reference(kind, t)
                if stamp != frame:
                    marker = features(img, "walk")
                    check(marker[4] == reference[4], "Walk marker changed color")
                    check(abs(marker[0] - reference[0]) < 0.095, "Walk marker drift")
                    frame = stamp
                if t > 0.4:
                    check(
                        abs(float(g["applied"][0]) - speed) < 0.045, "Applied walk command diverged"
                    )
            elif moving_arm:
                phase, target, hold = path.sample(t)
                duration = path.duration
                if kind == "pick" and t < 0.5 and stamp != frame:
                    match(features(img, "pick"), reference)
                    frame = stamp
                if phase == "lower" and hold >= 0.4 and kind == "pick" and not released:
                    if waiting is None:
                        waiting = now
                        stop("lower")  # discard no queued approvals
                    held += now - waiting if waiting != now else 0.0
                    waiting = now
                    check(held <= 5.0, "Release not confirmed. Maintain support and recover.")
                    phase = "support"
                if kind == "live":
                    path.monitor(driver, state, hold)
                elif not parking:
                    observe_grip(driver, path, state, phase, hold, kind, empty)
                    if phase == "lower" and kind == "dry" and len(lower) < 10:
                        lower.append(vector(driver, state["q"], HAND))
                for n, j, goal in zip(driver.upper_names, driver.upper, target):
                    check(
                        abs(float(state["action"][j]) - goal) < 0.105,
                        "Upper target echo differs: " + n,
                    )
                    check(
                        abs(float(state["q"][j]) - goal) < (0.48 if n in hand else 0.15),
                        "Following error: " + n,
                    )
                if not parking:
                    efforts = vector(driver, bounded(state["tau_est"], size), hand)
                    check(
                        max(map(abs, efforts)) < path.profile["hand_effort_cap"],
                        "Hand effort exceeded lab ceiling",
                    )
            check(max(map(abs, g["applied"][1:])) < 0.001, "Unexpected lateral or yaw command")
            if not walking:
                check(max(map(abs, g["applied"])) < 0.001, "Unexpected navigation")
            if phase != previous:
                print(
                    phase
                    if phase != "support"
                    else "Confirm can rests on green paper. Type r then Enter within 5 seconds to open.",
                    flush=True,
                )
                previous = phase
            if stop(phase) == "release":
                check(phase == "support", "Premature release")
                released = True
            if kind == "pick" and phase in ("release", "clear", "return"):
                check(released, "Release was not acknowledged")
            op = "begin" if idx == 0 else ("end" if t >= duration else "tick")
            check(clock() - now < 0.04, "Late command")
            if prev_stamp is not None:
                check(now > prev_stamp, "Clock stalled")
            prev_stamp = now
            sent = True
            driver.send(packet(driver, kind, token, idx, op, speed, target, stamp=now))
            log.append(
                dict(
                    t=round(now - start, 4),
                    phase=phase,
                    seq=idx,
                    op=op,
                    requested=speed,
                    applied=list(g["applied"]),
                    frame=g["frame"],
                    head_stamp=stamp,
                    yaw_change_deg=yaw_change,
                    tilt_deg=tilt,
                    upper=target,
                    measured=vector(driver, state["q"], active),
                    effort=vector(driver, state["tau_est"], hand) if moving_arm else [],
                )
            )
            if kind == "check" or op == "end":
                break
            idx = max(idx + 1, math.ceil((clock() - start) * 50))
        confirm_end(driver, token, kind == "check", clock, sleep)
        sent = False
    finally:
        if sent:
            # An abort packet latches the guarded receiver. Its independent timer covers a lost packet.
            try:
                driver.send(packet(driver, kind, token, idx + 1, "abort", stamp=clock()))
            except Exception:
                print("No abort delivery. Use the independent physical stop.", file=sys.stderr)
    if kind == "dry":
        check(len(empty) >= 5, "Insufficient empty grip data")
        closed = [median(v) for v in zip(*empty)]
        if path.profile.get("source") == "rgb-simulation":
            check(
                any(max(map(abs, row["effort"])) > 0 for row in log if row["phase"] == "close"),
                "No finger effort response during empty closure",
            )
            check(len(lower) == 10, "Missing late grip data")
            return dict(close=closed, lower=[median(v) for v in zip(*lower)])
        return closed


class Session:
    def __init__(self, driver, root):
        self.d = driver
        self.root = root
        self.proof = None
        self.used = set()
        self.short = False
        self.profile = None
        self.empty = None
        self.cutoff = time.monotonic()
        self.aborted = False
        self.parked = False

    def folder(self, kind):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        folder = self.root / (stamp + "-" + self.d.mode + "-" + kind)
        folder.mkdir(parents=True)
        return folder

    def setup(self):
        from can_arm import Planner, require_park
        from can_validate import VENDOR
        from can_vision import layout, locate

        self.profile = self.empty = None
        print(
            "Fixed stance. Measure in mm from the ankle midpoint. Align long edge with ankle line."
        )
        print("Green A4 centre forward, left, table height, empty can diameter, height.")
        print("Use actual measurements. Example 367 -40 760 66 122. Negative left means right.")
        print("For the measured 367 -40 layout and a 66 x 122 can, enter just table height.")
        values = input("Table height for that setup or all five measurements > ").split()
        if len(values) == 1:
            values = [367, -40, values[0], 66, 122]
        check(len(values) == 5, "Need all five measurements")
        bench = layout(*map(float, values))
        cap = float(input("Lab-approved absolute left finger effort ceiling in Nm > "))
        check(0 < cap <= 1.4, "Need lab limit")
        idle(self.d)
        data, state, _ = self.d.snapshot_task()
        require_park(self.d, state)
        scene = locate(data["head"][1][1], bench, Planner(VENDOR, self.d, state).camera)
        print("Local estimate in mm forward and left", *[round(v * 1000) for v in scene["pick"]])
        check(
            input(
                "Verify can centre to 3 mm with tape, clear sweep, empty undented can and page placement. Type verified > "
            ).strip()
            == "verified",
            "Setup cancelled",
        )
        self.cutoff = time.monotonic()
        return bench, cap

    def plan(self, peer, setup):
        from can_validate import VENDOR, propose, recheck

        check("plan" in self.options(), "Need the camera pose")
        self.profile = self.empty = None
        d = self.d
        folder = self.folder("plan")
        peer.connected()
        item, photo = consume(d, "plan", self.cutoff, self.used, proposal=peer.proposal)
        (folder / "head.jpg").write_bytes(photo)
        save(folder / "decision.json", dict(item, points=peer.points))
        image = d.cv2.imdecode(d.np.frombuffer(photo, dtype=d.np.uint8), d.cv2.IMREAD_COLOR)
        _, state, guard = d.snapshot_task()
        check(guard["proof"] == self.proof and not guard["run"], "Controller changed")
        profile = propose(VENDOR, d, state, image, *setup, peer.points, peer.connected)
        profile["plan_id"] = item["id"]
        data, guard, _ = idle(d)
        check(guard["proof"] == self.proof, "Repeat heartbeat check")
        recheck(d, profile, data["head"][1][1], True)
        peer.connected()
        save(folder / "profile.json", profile)
        print("Simulated plan", profile["plan_id"], folder)
        print(
            "Review. Mark can centre and remove can using lab procedure. Keep the page and stance fixed."
        )
        self.profile = profile
        self.cutoff = time.monotonic()

    def calibrate(self):
        self.empty = None
        self.profile = None
        folder = self.folder("teach")
        profile = teach(self.d, self.d.snapshot_task, folder)
        cap = float(
            input(
                "Lab-approved conservative ceiling for absolute estimated left finger effort (Nm) > "
            )
        )
        check(math.isfinite(cap) and 0 < cap <= 1.4, "No approved effort ceiling")
        check(
            max(abs(x) for row in profile["poses"].values() for x in row["effort"]) < cap,
            "Calibration already exceeds ceiling",
        )
        profile["hand_effort_cap"] = cap
        _, _, base = idle(self.d)
        path = Transfer(self.d, profile, base)
        save(folder / "profile.json", profile)
        print(
            f"Proposed motion {path.duration:.1f} seconds. Review the entire empty sweep before loading.",
            folder,
        )
        self.profile = profile
        self.cutoff = time.monotonic()

    def options(self):
        if self.aborted:
            return []
        keys = ["check"]
        if self.proof:
            if self.parked:
                keys = ["unpark", "live", "plan"]
            else:
                keys += ["short"]
                if self.d.mode == "real":
                    keys += ["routes"]
                if self.d.with_hands:
                    keys += ["teach"]
                    if self.d.mode == "real":
                        keys += ["park"]
                if self.short:
                    keys += ["walk"]
            if self.profile:
                keys += ["dry"]
            if self.empty is not None:
                if not self.parked:
                    keys += ["pick"]
                if self.profile and self.d.with_hands and self.d.mode == "real":
                    keys += ["mcp"]
        supported = getattr(self.d, "supported_tasks", None)
        return [k for k in keys if k in supported] if supported is not None else keys

    def attempt(self, kind, *, peer=None):
        if not peer:
            check(
                kind in self.options() and kind not in ("teach", "plan", "mcp", "live", "routes"),
                "Prerequisite missing",
            )
        if peer:
            check(kind == "pick" and "mcp" in self.options(), "Requires verified real transfer")
            peer.connected()
        proposal = peer.proposal if peer else None
        driver = self.d
        folder = self.folder(kind)
        token = secrets.token_hex(16)
        meta = dict(
            kind=kind,
            mode=driver.mode,
            epoch=driver.epoch,
            run=token,
            status="incomplete",
            gear=driver.info,
        )
        log = []
        save(folder / "trial.json", meta)
        try:
            data, g, baseline = idle(driver)
            parking = kind in ("park", "unpark")
            if parking:
                self.short = False
            if parking or kind in ("short", "walk", "check"):
                self.profile = self.empty = None
            if kind == "check":
                self.proof = None
            if kind in ("short", "check"):
                self.short = False
            if kind == "dry":
                self.empty = None
            if kind != "check":
                check(self.proof and self.proof == g["proof"], "Repeat heartbeat check")
            path = None
            if parking:
                path = ParkPath(kind, driver.upper_names, baseline)
                _, state, _ = driver.snapshot_task()
                check(
                    max(
                        abs(state["q"][driver.names.index(k)])
                        for k in driver.upper_names
                        if "_hand_" in k
                    )
                    < 0.105,
                    "Require both hands open and unloaded",
                )
                for j, v in zip(driver.upper, path.end):
                    check(driver.lo[j] <= v <= driver.hi[j], "Park joint outside limits")
            generated = self.profile and self.profile.get("source") == "rgb-simulation"
            if generated:
                from can_validate import PROBES, recheck

                check(
                    self.parked
                    and (kind == "dry" or peer)
                    and set(self.profile["validation"]) == {"empty", *(k[0] for k in PROBES)},
                    "Plan not validated",
                )
                recheck(driver, self.profile, data["head"][1][1], kind == "pick")
                print("Plan", self.profile["plan_id"])
            if kind in ("pick", "dry"):
                path = Transfer(driver, self.profile, baseline)
                meta["profile"] = self.profile
                if kind == "pick":
                    path.grip(self.empty)
            decision = ref = None
            task = "walk" if kind in ("walk", "short") else kind
            if task in ("walk", "pick"):
                decision, photo = consume(driver, task, self.cutoff, self.used, proposal=proposal)
                (folder / "decision.jpg").write_bytes(photo)
                meta["decision"] = decision
                img = driver.cv2.imdecode(
                    driver.np.frombuffer(photo, dtype=driver.np.uint8), driver.cv2.IMREAD_COLOR
                )
                ref = features(img, task)
                if kind == "pick":
                    match(ref, self.profile["fixture"])
                    if generated:
                        recheck(driver, self.profile, img, True)
                match(features(data["head"][1][1], task), ref)
                print("Codex MCP" if peer else "Codex", decision["label"], decision["cue"])
            check(
                driver.cv2.imwrite(str(folder / "current.jpg"), data["head"][1][1]),
                "Cannot save view",
            )
            print(
                folder,
                "• Review live view, selected photo, clear area, support, spotter and independent stop.",
            )
            print(
                {
                    "park": "Remove table. Clear both arm sweeps. Move to the fixed camera pose with empty hands.",
                    "unpark": "Remove table. Clear both arm sweeps. Return to the default pose with empty hands.",
                    "check": "Zero navigation only. Deliberately allow the task heartbeat to expire.",
                    "short": "10 cm nominal forward command.",
                    "walk": "50 cm nominal forward command.",
                    "dry": "Full empty arm and hand path. Remove object and clear the swept volume.",
                    "pick": "Loaded left-hand transfer. At support, verify contact with the table and type r then Enter.",
                }[kind]
            )
            phrase = f"{driver.mode} {kind} ready"
            if input(f"Type '{phrase}' for one attempt > ").strip() != phrase:
                meta["status"] = "cancelled"
                return
            if peer:
                peer.connected()
            driver.arm()
            data, g, new = idle(driver, True, 0.22)
            check(distance(new, baseline) < 0.008, "Baseline changed")
            if decision:
                consume(driver, task, self.cutoff, self.used, decision, proposal=proposal)
                match(features(data["head"][1][1], task), ref)
            if generated:
                recheck(driver, self.profile, data["head"][1][1], kind == "pick")
            if parking:
                path = ParkPath(kind, driver.upper_names, new)
            elif path:
                path = Transfer(driver, self.profile, new)
                if kind == "pick":
                    path.grip(self.empty)
            print("Enter or Ctrl-C aborts. The physical stop is independent.", flush=True)
            self.aborted = True

            def agent_input(phase):
                peer.connected()
                return control_input(phase)

            settings = {"stop": agent_input} if peer else {}
            result = stream(driver, kind, token, log, path=path, reference=ref, **settings)
            driver.disarm()
            idle(driver, seconds=0.7)
            meta["status"] = "command completed"
            if parking:
                self.parked = kind == "park"
                if self.parked:
                    print(
                        "Camera pose reached. Lab operator must secure the robot before setting up the table."
                    )
            if generated and kind == "pick":
                self.empty = self.profile = None
            if kind == "check":
                self.proof = token
                print(
                    "Receiver acknowledged expiry at zero. This does not verify physical braking."
                )
            if kind == "short":
                self.short = (
                    input(
                        "Did the operator verify the actual stop and stance? Type verified > "
                    ).strip()
                    == "verified"
                )
                meta["stop_verified_by_operator"] = self.short
            if kind == "dry":
                self.empty = None
                meta["empty"] = result
                path.grip(result)
                if (
                    input(
                        "Full empty path and clearances verified by operator? Type verified > "
                    ).strip()
                    == "verified"
                ):
                    self.empty = result
                meta["dry_verified_by_operator"] = self.empty is not None
            print("Measure the outcome independently. Command completion does not score success.")
            self.aborted = False
            return True
        except BaseException as exc:
            meta.update(status="aborted", reason=str(exc) or type(exc).__name__)
            raise
        finally:
            driver.disarm()
            self.cutoff = time.monotonic()
            save(folder / "trace.json", log)
            save(folder / "trial.json", meta)


def main(factory=TaskGear, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("real", "sim"), required=True)
    args = parser.parse_args(argv)
    check(sys.stdin.isatty() and sys.stdout.isatty(), "Use a local interactive terminal")
    from g1 import exclusive

    with exclusive("station"):
        driver = factory(args.mode)
        try:
            driver.head_frame()
            driver.connect()
            driver.info["head"] = driver.session
            time.sleep(0.4)
            idle(driver, seconds=2.0)
            session = Session(driver, ROOT / "runs/tasks")
            print("Hands", "Dex3 enabled" if driver.with_hands else "disabled · walking only")
            print("Read-only preflight passed. Only proceed on an operator-commissioned rig.")
            print("Tasks need the reviewed guard and an independent physical stop. See TASKS.md.")
            if input("Type 'operator verified' to continue > ").strip() != "operator verified":
                return
            while True:
                key = input(" / ".join(session.options()) + " / q > ").strip()
                if key == "q":
                    return
                if key not in session.options():
                    print("Unavailable. No commands sent.")
                    continue
                try:
                    if key == "routes":
                        from gait_run import panel

                        panel(session)
                        if session.aborted:
                            return
                    elif key == "live":
                        from live_control import physical_episode

                        physical_episode(session)
                        if session.aborted:
                            return
                    elif key == "teach":
                        session.calibrate()
                    elif key in ("mcp", "plan"):
                        from mcp_link import receive

                        receive(session, session.setup() if key == "plan" else None)
                    else:
                        session.attempt(key)
                except (RuntimeError, ValueError, OSError, KeyError) as exc:
                    print("Trial stopped.", exc)
                    if (
                        session.aborted
                        or driver.error
                        or driver.latest.get("G1Env/env_state_act", (0, {}))[1]
                        .get("g1_guard", {})
                        .get("fault")
                    ):
                        raise
        finally:
            driver.close()


if __name__ == "__main__":
    os.umask(0o077)

    def interrupt(*args):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except (KeyboardInterrupt, Exception) as exc:
        sys.exit("Stopped. " + (str(exc) or type(exc).__name__))
