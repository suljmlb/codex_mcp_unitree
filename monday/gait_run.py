"""Supervised fixed courses. No model, scene measurement, cloud or motor API."""

import math
import secrets
import time
from pathlib import Path

from gait import LEGS, RAMP, ROUTES, SETTLE, Heading
from gear_ros import bounded, orientation
from tasks import confirm_end, packet
from vision import check


class Steps:
    """Estimate foot midpoint displacement from joint encoders and IMU only.

    Assume the lower ankle is planted on a level floor. No global base
    position is used, even when the simulator has a ground truth available.
    """

    def __init__(self, vendor, driver):
        import mujoco as mj
        import numpy as np
        from can_arm import ANKLES, MODEL

        self.mj = mj
        self.m = mj.MjModel.from_xml_path(str(vendor / MODEL))
        self.d = mj.MjData(self.m)
        self.joints = np.array([self.m.joint(n).qposadr[0] for n in driver.names])
        self.feet = [self.d.body(n) for n in ANKLES]
        self.last = None
        self.start = None
        self.xy = np.zeros(2)
        self.heading = Heading()

    def read(self, s):
        import numpy as np

        pose = bounded(s["floating_base_pose"], 7)
        raw, tilt = orientation(pose)
        yaw = self.heading.add(raw)
        self.d.qpos[3:7] = pose[3:]
        self.d.qpos[self.joints] = bounded(s["q"], 43)
        self.mj.mj_kinematics(self.m, self.d)
        feet = np.array([body.xpos for body in self.feet])
        if self.last is None:
            a = math.radians(raw)
            self.rotate = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
            self.start = feet[:, :2].mean(axis=0)
        else:
            support = np.argmin((feet + self.last)[:, 2])
            move = (self.last - feet)[support, :2]
            check(float(move @ move) < 0.10**2, "Discontinuous foot estimate")
            self.xy += move
        self.last = feet
        x, y = self.rotate @ (self.xy + feet[:, :2].mean(axis=0) - self.start)
        check(math.isfinite(x + y), "Invalid odometry")
        return float(x), float(y), yaw, tilt


def run(
    d,
    course,
    trace,
    stop,
    update,
    *,
    vendor=Path("/original"),
    clock=time.monotonic,
    sleep=time.sleep,
):
    """The operator approves one course. Stream heartbeats one leg at a time."""
    steps = Steps(vendor, d)
    _, s, g = d.snapshot_task()
    check(g["proof"] and not g["run"] and max(map(abs, g["applied"])) < 0.001, "Require zero check")
    proof = g["proof"]
    steps.read(s)
    start = clock()
    target = 0.0
    for name in ROUTES[course]:
        leg = LEGS[name]
        target += leg.lateral
        sign = math.copysign(1, leg.lateral)
        token = secrets.token_hex(16)
        origin = clock()
        last = origin
        brake = None
        issued = ack = False
        idx = 0
        print("Course", name, "• Enter requests abort", flush=True)
        try:
            while True:
                due = origin + idx * 0.02
                sleep(max(0.0, due - clock()))
                now = clock()
                check(0 <= now - last < 0.075 and now - due < 0.055, "Course clock overrun")
                last = now
                t = now - origin
                if idx % 5 == 0:
                    d.check_graph(True)
                data, s, g = d.snapshot_task()
                check(g["proof"] == proof and g["run"] in (None, token), "Controller changed")
                if g["run"] == token:
                    ack = True
                    check(idx - 7 <= g["seq"] < idx, "Acknowledgment lag")
                else:
                    check(not ack and t <= 0.14, "Missing course acknowledgment")
                x, y, yaw, tilt = steps.read(s)
                check(tilt < 10, "Tilt limit")
                if leg.lateral:
                    check(
                        abs(x) < 0.25 and abs(y) < abs(LEGS[ROUTES[course][0]].lateral) + 0.22,
                        "Side corridor exceeded",
                    )
                    remaining = (target - y) * sign
                    check(remaining < abs(leg.lateral) + 0.2, "Wrong lateral direction")
                    if brake is None:
                        check(t < leg.latest_brake, "Side waypoint timeout")
                        if remaining <= 0.066 and t >= RAMP:
                            brake = t
                    end = brake
                else:
                    end = leg.latest_brake
                    check(
                        math.hypot(x, y) < (1.95 if leg.arc else 0.28), "Route displacement limit"
                    )
                _, goal = leg.plan(t, brake)
                expected = leg.command(t, yaw, brake)
                applied = bounded(g["applied"], 3)
                check(
                    abs(applied[0] - expected[0]) < 0.04
                    and abs(applied[1] - expected[1]) < 0.04
                    and abs(applied[2] - expected[2]) < 0.16,
                    "WBC velocity diverged",
                )
                check(
                    abs(applied[0]) <= 0.151
                    and abs(applied[1]) <= 0.151
                    and abs(applied[2]) <= 0.301,
                    "Unexpected navigation speed",
                )
                done = end is not None and t >= end + RAMP + SETTLE
                if done:
                    check(max(map(abs, applied)) < 0.001, "Controller did not command zero")
                    if leg.lateral:
                        check(abs(remaining) < 0.14, "Lateral waypoint missed")
                phase = (
                    "settle"
                    if end is not None and t >= end + RAMP
                    else "brake"
                    if end is not None and t >= end
                    else "move"
                )
                op = "begin" if not idx else "end" if done else "tick"
                cmd = packet(d, name, token, idx, op, stamp=now)
                cmd["g1_task"]["brake"] = brake is not None
                row = dict(
                    t=round(now - start, 5),
                    leg=name,
                    phase=phase,
                    seq=idx,
                    id=token,
                    op=op,
                    x=x,
                    y=y,
                    yaw=yaw,
                    tilt=tilt,
                    goal=goal,
                    target_y=target,
                    requested=expected,
                    applied=applied,
                    frame=g["frame"],
                    head_stamp=data["head"][1][0],
                )
                if d.mode == "real":
                    row["recorded_at"] = time.time()
                trace.append(row)
                stop()
                if idx % 10 == 0 or done:
                    update(row)
                check(clock() - now < 0.04, "Late course packet")
                issued = True
                d.send(cmd)
                if done:
                    break
                idx = max(idx + 1, math.ceil((clock() - origin) * 50))
            confirm_end(d, token, False, clock, sleep)
            issued = False
            check(
                max(map(abs, bounded(d.snapshot_task()[1]["dq"], 43))) < 1.0,
                "Wait for stationary stance",
            )
        finally:
            if issued:
                try:
                    d.send(packet(d, name, token, idx + 1, "abort", stamp=clock()))
                except Exception:
                    print("Abort delivery uncertain. Use independent stop.", flush=True)


def panel(session):
    import json
    import select
    import sys

    from episode_log import append
    from gait import DESCRIPTIONS, PREREQUISITES
    from gait_report import finish
    from mcp_link import SOURCES
    from results import save
    from station import validate_frame
    from task_guard import REST_ARMS
    from tasks import idle
    from vision import ROOT, read_frame

    d = session.d
    check(
        d.mode == "real" and not session.parked and "routes" in session.options(),
        "Require checked neutral hardware",
    )
    marker = d.bridge / "routes-monitor.json"
    check(marker.exists(), "First select b then 2 in the camera menu")
    info = json.loads(marker.read_bytes())
    check(info["session"] == d.session, "Wrong camera session")
    session.empty = session.profile = None
    session.short = False
    passed = set()
    print("Unloaded controller tests. Watch the whole area, including behind and beside the G1.")
    print(
        "Ensure physical support can follow the course without cable twist. Stop for unsafe drift."
    )
    while True:
        check(
            marker.exists() and time.time() - marker.stat().st_mtime < 1,
            "Start b then 2 on camera menu",
        )
        options = [
            key for key in ROUTES if not PREREQUISITES.get(key) or PREREQUISITES[key] in passed
        ]
        for key in options:
            print(key, "•", DESCRIPTIONS[key])
        name = input("Course name or q > ").strip()
        if name == "q":
            return
        if name not in options:
            print("Verify the shorter course first.")
            continue
        print(
            DESCRIPTIONS[name],
            "• clear full route and extra space. Verify independent stop, support and spotter.",
        )
        phrase = "real " + name + " ready"
        if input("Type '" + phrase + "' for this course > ").strip() != phrase:
            continue
        meta, _ = read_frame(d.bridge)
        validate_frame(meta, "real", d.session)
        check(meta["source"] in SOURCES, "Live head feed required")
        _, guard, base = idle(d)
        check(
            guard["proof"] == session.proof
            and all(abs(b - REST_ARMS.get(n, 0.0)) < 0.01 for n, b in zip(d.upper_names, base)),
            "Check proof and neutral unloaded stance",
        )
        check(
            marker.exists()
            and json.loads(marker.read_bytes()) == info
            and time.time() - marker.stat().st_mtime < 1,
            "Monitor changed",
        )
        key = secrets.token_hex(16)
        folder = ROOT / "runs/routes" / key
        folder.mkdir(parents=True, mode=0o700)
        trial = dict(
            course=name,
            title=DESCRIPTIONS[name],
            mode="real",
            session=d.session,
            epoch=d.epoch,
            started=time.time(),
            status="running",
            controller=d.info,
        )
        save(folder / "trial.json", trial)
        trace = []
        pulse = folder / "recording"

        def stop(directory=folder, heartbeat=pulse):
            if select.select([sys.stdin], [], [], 0)[0]:
                sys.stdin.readline()
                raise InterruptedError("Operator stopped")
            check(not (directory / "STOP").exists(), "Stop requested")
            check(-0.1 <= time.time() - heartbeat.stat().st_mtime < 0.55, "Recorder offline")

        def update(row, directory=folder):
            append(directory / "telemetry.jsonl", **row)

        status = "Interrupted"
        try:
            save(d.bridge / "routes-request.json", dict(monitor=info, run=key))
            limit = time.monotonic() + 5
            while not pulse.exists():
                check(
                    time.monotonic() < limit and not (folder / "STOP").exists(),
                    "Recorder did not start",
                )
                time.sleep(0.025)
            stop()
            check(time.time() - trial["started"] < 6, "Course authorization expired")
            session.aborted = True
            d.arm()
            _, g, _ = idle(d, True, 0.22)
            check(g["proof"] == session.proof, "Controller changed")
            run(d, name, trace, stop, update, vendor=getattr(d, "vendor", Path("/original")))
            d.disarm()
            idle(d, seconds=0.7)
            status = "Completed"
        except BaseException as exc:
            status = "Aborted • " + (str(exc) or type(exc).__name__)
            raise
        finally:
            d.disarm()
            finish(folder, trial, trace, status)
        verified = (
            input(
                "Did the operator verify the route, stable stop and no intervention? Type verified > "
            ).strip()
            == "verified"
        )
        save(folder / "review.json", dict(operator_verified=verified, time=time.time()))
        if not verified:
            print("Physical stop or course unconfirmed. End session for operator review.")
            return
        session.aborted = False
        passed.add(name)
