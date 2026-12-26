"""Reject bad plans before a task publisher can open. This module never arms the robot."""

from pathlib import Path

import numpy as np
from can_arm import Planner, require_park
from can_sim import Arena
from can_vision import confirm, locate, registration, select
from task_vision import features
from transfer import Transfer
from vision import check

VENDOR = Path("/original")
# Fixed perturbations in the table frame, including a long pause before
# opening. These are rejection tests, not bounds on real-world uncertainty.
PROBES = (
    ("nominal", 0, 0, 0.6, 0.014, 1.5),
    ("near_left", -3, 3, 0.6, 0.014, 5.0),
    ("far_right", 3, -3, 0.6, 0.014, 5.0),
    ("near_right", -3, -3, 0.6, 0.014, 0.0),
    ("far_left", 3, 3, 0.6, 0.014, 0.0),
    ("heavier_slippery", 0, 0, 0.45, 0.018, 5.0),
)


def checked_motion(r, cap):
    check(
        r["feet_planted"] and r["foot_drift_m"] < 0.004 and r["yaw_deg"] < 4,
        "Simulated stance shifted",
    )
    check(
        not r["unexpected_contacts"],
        "Unexpected simulated contact " + str(r["unexpected_contacts"]),
    )
    check(
        max(r["arm_error_rad"].values()) < 0.105
        and r["echo_rad"] < 0.105
        and r["hand_error_rad"] < 0.48
        and r["reopen_rad"] < 0.13,
        "Simulated following or reopening error",
    )
    check(r["peak_finger_effort_nm"] < cap, "Predicted effort above lab limit")


def checked_placement(bench, r):
    check(
        r["min_carry_m"] >= 0.035
        and r["peak_lift_m"] < 0.085
        and r["max_can_tilt_deg"] < 7
        and r["min_digits"] == 3
        and r["contact_gaps"] == 0,
        "Simulated lift, tilt or grip failed",
    )
    check(
        r["supported_release"]
        and r["clear_and_stable"]
        and r["peak_support_n"] < 2.0
        and r["peak_palm_n"] < 5.0,
        "Simulated support, contact or release failed",
    )
    margin = (
        np.array([0.097, 0.1405])
        - bench["radius"]
        - abs(np.subtract(r["final_xyz"][:2], bench["page"]))
    )
    r["green_margin_mm"] = float(min(margin) * 1000)
    check(min(margin) > 0.008, "Can too close to simulated sheet edge")


def verify_grip(path, empty, phases, rows):
    path.grip(empty)
    check(len(phases) == len(rows) > 100, "Missing simulated grip")
    for phase, q in zip(phases, rows):
        path.loaded(q, phase)


def verify(vendor, profile, connected=lambda: None):
    bench = profile["bench"]
    center = np.asarray(profile["scene"]["pick"])
    records = {}
    cap = profile["hand_effort_cap"]
    arena = Arena(vendor, bench, center, empty=True)
    path = arena.path(profile)
    r, _, _ = arena.replay(path, loaded=False)
    checked_motion(r, cap)
    records["empty"] = r
    dry = dict(close=r["closure_rad"], lower=r["lower_rad"])
    profile["validation"] = records
    try:
        for label, x, y, mu, mass, wait in PROBES:
            connected()
            arena = Arena(vendor, bench, center + np.array([x, y]) / 1000, friction=mu, mass=mass)
            path = arena.path(profile)
            r, hand, _ = arena.replay(path, loaded=True, wait=wait)
            checked_motion(r, cap)
            checked_placement(bench, r)
            if label == "nominal":
                profile["poses"]["closed"]["measured"][7:] = r["closure_rad"]
            verify_grip(path, dry, arena.phases, hand)
            records[label] = r
            print(
                f"{label} • lift {1000 * r['peak_lift_m']:.0f} mm • edge margin {r['green_margin_mm']:.0f} mm",
                flush=True,
            )
        connected()
    except BaseException:
        profile.pop("validation", None)
        raise
    return profile


def propose(vendor, driver, state, image, bench, cap, points, connected=lambda: None):
    require_park(driver, state)
    planner = Planner(vendor, driver, state)
    scene = locate(image, bench, planner.camera)
    site = select(image, bench, scene, *points)
    # Reserve room for the physical radius and for the modelled settling
    # offset. Snap only inside a small reachable region of the selected area.
    target = np.clip(np.asarray(site) + [0.014, -0.023], [0.349, 0.008], [0.357, 0.019])
    # A low table can put the middle of the can beyond arm reach. Grip
    # slightly higher on its side, keeping the hand below the top rim.
    mid = bench["z"] + bench["height"] / 2
    low = mid < 0.816
    offset = min(0.020, max(0.0, 0.811 - mid)) if low else 0.0
    if low:
        target = np.clip(target, [0.349, 0.016], [0.350, 0.019])
    check(np.linalg.norm(target - site) < 0.055, "Choose a landing in the reachable part of green")
    profile = planner.solve(
        bench, scene, target, features(image, "pick"), cap, 15 if low else 12, offset
    )
    profile.update(points=points, requested_site=site, camera_origin=planner.camera[0].tolist())
    Transfer(driver, profile, [float(state["action"][i]) for i in driver.upper])
    print("Checking the proposed path without a robot publisher. Keep the setup still.", flush=True)
    return verify(vendor, profile, connected)


def recheck(driver, profile, image, loaded, vendor=VENDOR):
    """Use fresh telemetry and camera registration again before each stream."""
    _, state, _ = driver.snapshot_task()
    require_park(driver, state)
    planner = Planner(vendor, driver, state)
    check(
        np.linalg.norm(planner.camera[0] - profile["camera_origin"]) < 0.006,
        "Stance changed. Plan again.",
    )
    bench = profile["bench"]
    if loaded:
        confirm(locate(image, bench, planner.camera), profile["scene"])
    else:
        from targets import mask

        hsv, _, _, corners, _ = registration(image, bench, planner.camera)
        check(
            np.max(np.linalg.norm(corners - profile["scene"]["corners"], axis=1)) < 10,
            "Page or head moved",
        )
        check(
            np.count_nonzero(mask(hsv, "red")) < 0.001 * hsv.shape[0] * hsv.shape[1],
            "Remove can for empty run",
        )
