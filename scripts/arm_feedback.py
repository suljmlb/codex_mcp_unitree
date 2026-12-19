"""Read-only gripper feedback from two encoder and odometry samples."""

import math

import mujoco as mj
import numpy as np
import system0 as wire
from scipy.spatial.transform import Rotation


def _grip(fk, side, sample):
    readings, estimate = sample
    angles = readings[: len(wire.NAMES)]
    if (
        len(angles) != len(wire.NAMES)
        or not np.isfinite(angles).all()
        or not np.isfinite(estimate).all()
    ):
        raise ValueError("Incomplete arm feedback")
    x, y, heading, height, *quat = estimate
    # The IMU attitude predates odometry zeroing. Keep its tilt but align its
    # yaw with the frame in which System 0 reports x and y.
    attitude = Rotation.from_quat(quat, scalar_first=True)
    forward = attitude.apply([1, 0, 0])
    yaw = math.atan2(forward[1], forward[0])
    aligned = Rotation.from_euler("z", heading - yaw) * attitude

    # This is a separate, bare robot mechanism, populated only from sensors.
    fk.data.qpos[:3] = [x, y, height]
    fk.data.qpos[3:7] = aligned.as_quat(scalar_first=True)
    fk.data.qpos[fk.addr] = angles
    mj.mj_kinematics(fk.model, fk.data)
    point, wrist = fk.wrist(side)
    return point, wrist, heading


def displacement_cm(fk, command, before, after):
    """Project onto the starting command axis, including estimated body motion."""
    try:
        _, side, axis, frame, _ = command
        start, wrist, heading = _grip(fk, side, before)
        end, _, _ = _grip(fk, side, after)
        basis = wrist if frame else Rotation.from_euler("z", heading)
        cm = float((end - start) @ basis.apply(wire.AXES[axis])) * 100
        return round(cm, 3) if math.isfinite(cm) else None
    except Exception:
        # Telemetry failure must never change an execution result.
        return None
