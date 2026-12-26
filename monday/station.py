"""One interactive, persistent client for an existing NVIDIA G1 controller."""

import hashlib
import json
import math
import re
import sys
import time

from course import CASES
from field import check_start, collect, folder_for, preflight
from gear_ros import Gear
from results import save
from vision import ACTIONS, BRIDGE, check, read_frame


def validate_frame(meta, mode, session):
    source = meta["source"]
    check(
        mode in ("sim", "real") and source in ("local", "ssh", "ros", "replay"),
        "Unsupported camera source for controller",
    )
    check(session is None or meta["session"] == session, "Camera session changed")
    replay = source == "replay"
    check(not replay or mode == "sim", "Replay cannot be used with real hardware")
    if not replay:
        check(meta["stamp"] > 0, "Missing camera time")
        if mode == "real":
            check(
                -0.1 < time.time() - meta["stamp"] / 1e9 < 0.5,
                "Capture clock stale or unsynchronized",
            )
    ttl = 2.5 if replay else 0.5
    check(0 <= time.monotonic() - meta["received"] < ttl, "Stale camera connection")
    return ttl


class StationGear(Gear):
    def __init__(self, mode, bridge=BRIDGE):
        super().__init__(mode, "")
        self.bridge = bridge
        self.session = None
        self.seq = 0

    def send(self, goal):
        if self.mode == "real":
            check(goal.get("navigate_cmd") == [0.0, 0.0, 0.0], "Walking disabled on real hardware")
        super().send(goal)

    def head_frame(self):
        meta, buf = read_frame(self.bridge)
        self.image_ttl = validate_frame(meta, self.mode, self.session)
        self.session = meta["session"]
        if self.seq == meta["seq"]:
            return
        stamp = meta["seq"] if meta["source"] == "replay" else meta["stamp"]
        check(meta["seq"] > self.seq and stamp > self.last_stamp, "Head order invalid")
        # The shared camera is validated before opening the ROS connection.
        import cv2
        import numpy as np

        img = cv2.imdecode(np.frombuffer(buf, dtype=np.uint8), cv2.IMREAD_COLOR)
        check(img is not None and img.std() > 1, "Invalid or blank camera frame")
        self.seq, self.last_stamp = meta["seq"], stamp
        with self.lock:
            self.latest["head"] = (meta["received"], (stamp, img))

    def snapshot(self):
        self.head_frame()
        return super().snapshot()


def read_choice(driver, start, used, expected_id=None):
    item = json.loads((driver.bridge / "choice.json").read_text())
    check(item and re.fullmatch("[0-9a-f]{32}", item["id"]), "No eligible suggestion")
    if expected_id is None:
        check(item["id"] not in used, "Suggestion already used")
        used.add(item["id"])
    else:
        check(item["id"] == expected_id, "Choice changed during approval")
    meta = item["frame"]
    check(
        meta["session"] == driver.session and meta["source"] in ("local", "ssh", "ros"),
        "Wrong source or session",
    )
    check(
        meta["received"] >= start
        and 0 <= time.monotonic() - meta["received"] <= 20
        and -0.1 <= time.time() - meta["stamp"] / 1e9 <= 20,
        "Ask again after starting station. Photos expire after 20 seconds.",
    )
    check(
        item["label"] in ACTIONS
        and item["suggested"] == ACTIONS[item["label"]]
        and item.get("correct", True) is True,
        "No eligible choice",
    )
    photo = (driver.bridge / "choice.jpg").read_bytes()
    check(hashlib.sha256(photo).hexdigest() == meta["sha256"], "Photo changed during approval")
    return item, photo


def allowed(mode, permission, stood):
    options = {"stand"}
    if permission and stood:
        options.update(("finger", "elbow", "use"))
        # The pinned controller's timeout writes nav_cmd, whereas inference uses cmd.
        if mode == "sim":
            options.add("line")
    return options


def trial(driver, c, root, choice, start, used):
    folder, meta = folder_for(root, c, driver.mode)
    meta.update(gear=driver.info, stage="preflight", camera_session=driver.session)
    if choice:
        meta["selection"] = choice[0]
        (folder / "selection.jpg").write_bytes(choice[1])
    try:
        baseline = preflight(driver, folder, c)
        if c.joint or c.length:
            print(
                driver.mode.upper(),
                c.title,
                "• Inspect the preview and selected photo. Confirm active balance, clear space, unloaded hands, approved limits, spotter and independent stop.",
            )
            phrase = driver.mode + " " + c.name + " ready"
            if input('Type "' + phrase + '" to start once > ').strip() != phrase:
                meta["status"] = "cancelled"
                print("Cancelled. No commands sent.")
                return False
            if choice:
                check(
                    read_choice(driver, start, used, choice[0]["id"]) == choice, "Selection changed"
                )
            driver.arm()
            new = check_start(driver, c)
            check(
                max(abs(a - b) for a, b in zip(baseline, new)) < math.radians(1), "Baseline changed"
            )
            baseline = new
            meta["initial_upper_target_rad"] = baseline
        print("Enter or Ctrl-C interrupts. Use the independent stop if needed.", flush=True)
        meta["stage"] = "running"
        save(folder / "trial.json", meta)
        if choice:
            check(read_choice(driver, start, used, choice[0]["id"]) == choice, "Selection changed")
        meta["stats"] = collect(driver, c, folder, baseline)
        meta.update(status="complete", stage="finished")
        print(json.dumps(meta["stats"], indent=2))
        return True
    except BaseException as exc:
        meta.update(status="aborted", reason=str(exc) or type(exc).__name__)
        raise
    finally:
        try:
            driver.disarm()
        finally:
            save(folder / "trial.json", meta)


def station(args, root):
    check(sys.stdin.isatty() and sys.stdout.isatty(), "Use an interactive local terminal")
    driver = StationGear(args.mode)
    try:
        try:
            driver.head_frame()
        except FileNotFoundError:
            raise RuntimeError(
                "Start a camera session from this same kit directory first."
            ) from None
        driver.connect()
        driver.info["head"] = read_frame(driver.bridge)[0]["source"]
        print(
            args.mode.upper(),
            "• Connected to controller. No commands sent. Type stand for a passive recording.",
        )
        start = time.monotonic()
        used = set()
        stood = False
        while True:
            options = allowed(args.mode, args.allow_motion, stood)
            key = input(" / ".join(sorted(options)) + " / q > ").strip()
            if key == "q":
                break
            if key not in options:
                print("Unavailable. No request sent.")
                continue
            choice = None
            if key == "use":
                try:
                    choice = read_choice(driver, start, used)
                except (OSError, RuntimeError, KeyError, ValueError, TypeError) as exc:
                    print("No command.", exc)
                    continue
                key = choice[0]["suggested"]
                print(choice[0]["label"], "→", key)
            if trial(driver, CASES[key], root, choice, start, used) and key == "stand":
                stood = True
                start = time.monotonic()
    finally:
        driver.close()
