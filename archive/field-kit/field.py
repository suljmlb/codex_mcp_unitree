"""G1 benchmark CLI. No robot access from plan, demo, score or ledger."""

import argparse
import csv
import json
import math
import os
import select
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from course import CASES, RATE, export, reference
from gear_ros import HEAD, STATE, Gear, bounded, doctor, goal_for, require
from results import ledger, measure, save, score, tracking


def folder_for(root, case, source):
    now = datetime.now(timezone.utc)
    folder = root / (now.strftime("%Y%m%dT%H%M%S.%fZ") + "-" + source + "-" + case.name)
    folder.mkdir(parents=True, exist_ok=False)
    meta = dict(
        case=case.name,
        source=source,
        status="incomplete",
        start_utc=now.isoformat(),
        reference=vars(case),
        duration_s=case.duration,
        rate_hz=RATE,
    )
    save(folder / "trial.json", meta)
    print("Trial", folder, flush=True)
    return folder, meta


def table_row(c, t, yaw, tilt, angle):
    ref = reference(c, t)
    return dict(
        t=t,
        yaw=yaw,
        tilt=tilt,
        angle=angle,
        desired_yaw=ref.yaw_deg,
        desired_delta=ref.delta_deg,
        requested_vx=ref.vx,
        requested_vy=ref.vy,
        requested_wz=ref.wz,
    )


def demo(root):
    """Tiny deterministic fixture to exercise the analysis pipeline. No dynamics."""
    from results import tape_score

    for c in CASES.values():
        folder, meta = folder_for(root, c, "synthetic")
        rows = []
        for i in range(math.ceil(c.duration * RATE) + 1):
            t = i / RATE
            ref = reference(c, max(0, t - 0.08))
            rows.append(
                table_row(
                    c,
                    t,
                    math.remainder(178 + ref.yaw_deg * 0.99, 360),
                    1.2,
                    -15 + ref.delta_deg * 0.95,
                )
            )
        with (folder / "samples.csv").open("x", newline="") as stream:
            w = csv.DictWriter(stream, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        stats = tracking(c, rows)
        meta.update(status="complete", stats=stats)
        save(folder / "trial.json", meta)
        end = reference(c, c.duration)
        result = tape_score(
            c,
            stats,
            end.x * 100 + 1,
            end.y * 100 - 1,
            math.remainder(c.turn * 0.99, 360),
            3 if abs(c.turn) == 360 else 0,
        )
        save(
            folder / "score.json",
            dict(case=c.name, source=meta["source"], stats=stats, tape=result),
        )
    ledger(root)


def check_start(driver, c):
    driver.check_graph(driver.pub is not None)
    _, (state, _, tilt) = driver.snapshot()
    require(tilt < 8, "Check initial balance")
    require(
        max(map(abs, bounded(state.get("navigate_command", [0] * 3), 3))) < 0.001,
        "Navigation already commanded",
    )
    require(max(map(abs, state["dq"])) < 1.0, "Wait for stationary start")
    baseline = (
        [float(state["action"][i]) for i in driver.upper]
        if "action" in state
        else driver.initial
    )
    baseline = bounded(baseline, 28)
    if c.joint:
        require(
            max(abs(float(state["q"][i]) - a) for a, i in zip(baseline, driver.upper))
            < math.radians(6),
            "Upper-body start does not match controller reference",
        )
        base = math.degrees(baseline[driver.upper_names.index(c.joint)])
        lo, hi = (-55, 110) if c.name == "elbow" else (-80, 0)
        require(lo <= base + c.delta <= base <= hi, "Reference outside test envelope")
    return baseline


def preflight(driver, folder, c):
    deadline = time.monotonic() + 8
    last = "No frames"
    while time.monotonic() < deadline:
        if driver.error:
            raise RuntimeError(driver.error)
        try:
            baseline = check_start(driver, c)
        except RuntimeError as e:
            last = str(e)
            time.sleep(0.1)
            continue
        break
    else:
        raise RuntimeError(last)
    frame = driver.snapshot()[0]["head"][1]
    require(
        driver.cv2.imwrite(str(folder / "preview.jpg"), frame[1]),
        "Cannot write preview",
    )
    print("Read-only stream check. Inspect", folder / "preview.jpg", flush=True)
    for _ in range(20):
        time.sleep(0.05)
        check_start(driver, c)
    require(driver.snapshot()[0]["head"][1][0] > frame[0], "No new camera frames")
    return baseline


def stop_requested():
    return bool(select.select([sys.stdin], [], [], 0)[0])


def collect(
    driver,
    c,
    folder,
    baseline,
    *,
    stop=stop_requested,
    clock=time.monotonic,
    sleep=time.sleep,
):
    """One attempt. Log measurements continuously, retain a 5 Hz head sequence."""
    writing = driver.pub is not None
    rows = []
    heads = folder / "head"
    heads.mkdir()
    index = driver.names.index(c.joint) if c.joint else None
    last_stamp = None
    last_head = -1
    sent = False
    acknowledged = False
    old_phase = ""
    try:
        with (folder / "samples.csv").open("x", newline="") as stream:
            start = clock()
            previous = start
            i = 0
            while True:
                due = start + i / RATE
                sleep(max(0, due - clock()))
                if stop():
                    raise InterruptedError("Operator interrupted")
                now = clock()
                require(
                    now - previous <= 0.10 and now - due <= 0.08, "Scheduler overrun"
                )
                previous = now
                t = now - start
                ref = reference(c, t)
                if i % 5 == 0:
                    driver.check_graph(writing)
                data, (state, yaw, tilt) = driver.snapshot()
                if writing:
                    if t > 0.7:
                        require(
                            "action" in state and "navigate_command" in state,
                            "Controller goal echo missing",
                        )
                    if t > 1 and "navigate_command" in state:
                        feedback = bounded(state["navigate_command"], 3)
                        require(
                            max(
                                abs(a - b)
                                for a, b in zip(feedback, [ref.vx, ref.vy, ref.wz])
                            )
                            < 0.07,
                            "Navigation echo differs from reference",
                        )
                    g = goal_for(c, ref, clock(), driver.upper_names, baseline)
                    require(clock() - now < 0.04, "Late goal")
                    sent = True
                    driver.send(g)
                (stamp, img) = data["head"][1]
                image = ""
                if t - last_head >= 0.195 and stamp != last_stamp:
                    image = f"head/{i:05d}.jpg"
                    require(
                        driver.cv2.imwrite(str(folder / image), img),
                        "Cannot record head RGB",
                    )
                    last_head = t
                    last_stamp = stamp
                if ref.phase != old_phase:
                    print(f"{t:5.2f} s   {ref.phase}", flush=True)
                    old_phase = ref.phase
                if t >= c.duration - 0.5 and writing:
                    echoed = bounded(state["navigate_command"], 3)
                    acknowledged = max(map(abs, echoed)) < 0.001
                q = bounded(state["q"], 43)
                angle = math.degrees(q[index]) if c.joint else 0.0
                row = table_row(c, t, yaw, tilt, angle)
                row.update(
                    state_received_s=data[STATE][0] - start,
                    navigation_echo=json.dumps(bounded(state["navigate_command"], 3))
                    if "navigate_command" in state
                    else "",
                    head_stamp_ns=stamp,
                    head_received_s=data["head"][0] - start,
                    head_file=image,
                    phase=ref.phase,
                    goal_sent=int(writing),
                    action_rad=json.dumps(bounded(state["action"], 43))
                    if "action" in state
                    else "",
                    dq_rad_s=json.dumps(bounded(state["dq"], 43)),
                    tau_est=json.dumps(bounded(state["tau_est"], 43))
                    if "tau_est" in state
                    else "",
                )
                row.update({name: v for name, v in zip(driver.names, q)})
                if not rows:
                    out = csv.DictWriter(stream, fieldnames=list(row))
                    out.writeheader()
                out.writerow(row)
                rows.append(row)
                if i % 10 == 0:
                    stream.flush()
                if t >= c.duration:
                    break
                # Skip missed deadlines. Never burst old setpoints to catch up.
                i = max(i + 1, math.ceil((clock() - start) * RATE))
        require(not writing or acknowledged, "No final zero navigation echo")
    finally:
        if sent:
            # Best effort navigation stop, no hand change, damp or balance switch.
            driver.send(dict(navigate_cmd=[0.0, 0.0, 0.0], target_time=clock() + 0.04))
            sleep(0.08)
    return tracking(c, [{k: r[k] for k in ("t", "yaw", "tilt", "angle")} for r in rows])


def live(args, trial=None):
    c = CASES[args.case]
    folder, meta = trial if trial is not None else folder_for(args.root, c, args.mode)
    meta.update(operation=args.command, stage="preflight")
    save(folder / "trial.json", meta)
    driver = None
    try:
        driver = Gear(args.mode, args.head)
        driver.connect()
        meta["gear"] = driver.info
        save(folder / "trial.json", meta)
        baseline = preflight(driver, folder, c)
        if args.command == "check":
            meta["status"] = "read_only_check"
            print("Stream checks passed. No commands sent.")
            return
        if c.name != "stand":
            require(
                sys.stdin.isatty() and sys.stdout.isatty(),
                "Interactive local terminal required",
            )
            print(
                f"{args.mode.upper()} • {c.title} • {c.duration:.2f} seconds. One attempt."
            )
            print(
                "Confirm inspected head preview, site-approved limits, clear course, active balance,"
            )
            print(
                "unloaded hands, independent stop tested, spotter ready and no other command source."
            )
            meta["stage"] = "confirm"
            save(folder / "trial.json", meta)
            phrase = f"{args.mode} {c.name} ready"
            require(
                input("Type '" + phrase + "' to start > ").strip() == phrase,
                "Cancelled",
            )
            driver.arm()
            baseline = check_start(driver, c)
            meta["initial_upper_target_rad"] = baseline
        print(
            "Enter or Ctrl-C interrupts the trial. Use the independent physical stop if needed."
        )
        meta["stage"] = "running"
        save(folder / "trial.json", meta)
        meta["stats"] = collect(driver, c, folder, baseline)
        meta["status"] = "complete"
        print(json.dumps(meta["stats"], indent=2))
        print("Record floor measurements with the score command.")
    except (Exception, KeyboardInterrupt) as e:
        meta.update(status="aborted", reason=str(e) or type(e).__name__)
        raise
    finally:
        save(folder / "trial.json", meta)
        if driver is not None:
            driver.close()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    subs.add_parser(
        "doctor", help="Inspect the local controller environment without connecting"
    )
    for cmd in ("plan", "demo", "ledger"):
        p = subs.add_parser(cmd)
        p.add_argument("root", type=Path)
    for cmd in ("check", "run"):
        p = subs.add_parser(cmd)
        if cmd == "run":
            p.add_argument("case", choices=CASES)
        else:
            p.set_defaults(case="stand")
        p.add_argument(
            "--head", default=HEAD, help="One ROS 2 raw head RGB Image topic"
        )
        p.add_argument("--mode", choices=["sim", "real"], required=True)
        p.add_argument("--root", type=Path, default=Path("runs"))
    for cmd in ("score", "tape"):
        p = subs.add_parser(cmd)
        if cmd == "score":
            p.add_argument("folder", type=Path)
        else:
            p.add_argument("case", choices=CASES)
        p.add_argument(
            "--feet",
            type=float,
            nargs=4,
            metavar=("XL", "YL", "XR", "YR"),
            help="Signed final positions of left and right foot marks in cm",
        )
        for flag in ("--x", "--y", "--heading"):
            p.add_argument(flag, type=float)
        p.add_argument(
            "--gates", type=int, help="How many A, B, C marks were reached in order"
        )
        p.add_argument(
            "--offsets",
            type=float,
            nargs=3,
            help="Signed radial errors at A, B, C in cm",
        )
        p.add_argument("--intervention", action="store_true")
    args = parser.parse_args()
    if args.command == "doctor":
        doctor()
    elif args.command == "plan":
        export(args.root)
    elif args.command == "demo":
        demo(args.root)
    elif args.command == "ledger":
        ledger(args.root)
    elif args.command == "tape":
        print(json.dumps(measure(CASES[args.case], args), indent=2))
    elif args.command == "score":
        score(args.folder, args)
    else:

        def abort(*_):
            raise KeyboardInterrupt()

        signal.signal(signal.SIGTERM, abort)
        live(args)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as e:
        print("STOP •", str(e) or type(e).__name__, file=sys.stderr)
        sys.exit(1)
