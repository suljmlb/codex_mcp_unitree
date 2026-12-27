"""Validate the operator's hardware profile before creating any Unitree objects."""

import math


def approved(settings, operator=input):
    """Only allow a site-verified match to the gains exercised in physics.

    The upstream real-only KD offset changes waist pitch from +5 to -5.
    Never infer what the installed motor/firmware requires from a simulator.
    """
    if settings.get("ENV_TYPE") != "real":
        raise RuntimeError("Expected a real G1 configuration")
    kp = [150, 150, 150, 200, 40, 40] * 2 + [250] * 3 + [100, 100, 40, 40, 20, 20, 20] * 2
    kd = [2, 2, 2, 4, 2, 2] * 2 + [5] * 3 + [5, 5, 2, 2, 2, 2, 2] * 2
    upstream = list(kd)
    upstream[14] -= 10
    if not (
        settings["ROBOT_TYPE"] == "g1_29dof"
        and settings["NUM_JOINTS"] == settings["NUM_MOTORS"] == 29
        and settings["MOTOR2JOINT"] == settings["JOINT2MOTOR"] == list(range(29))
        and settings["MOTOR_KP"] == kp
        and settings["MOTOR_KD"] == upstream
    ):
        raise RuntimeError("Unreviewed G1 motor profile")
    print("Operator only. The vendor real-mode override would set waist pitch KD to -5.")
    print("Use the lab's independently validated profile for this G1 revision and firmware.")
    print("Stop if unavailable. Do not copy a simulator value or guess.")
    answer = operator("Site-approved waist pitch KD, or Enter to cancel > ").strip()
    if not answer:
        raise RuntimeError("No approved hardware profile")
    value = float(answer)
    if not math.isfinite(value) or value != kd[14]:
        raise RuntimeError("This hardware profile was not simulated. Do not launch.")
    print("Proposed KP", kp, "\nProposed KD", kd)
    if (
        operator(
            "Entire profile and policy validated for this G1? Type profile verified > "
        ).strip()
        != "profile verified"
    ):
        raise RuntimeError("No hardware approval")
    return dict(settings, MOTOR_KD=kd)
