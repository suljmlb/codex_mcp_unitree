"""Fixed unloaded courses shared by the task client and the staged WBC receiver.

No network, camera, model inference or motor I/O. SI units except angles
labelled in degrees. Positive body y and positive yaw are both left.
"""

import math
from dataclasses import dataclass

RATE = 0.20
SPEED = 0.15
RADIUS = 0.75
# The free-base simulation walked a ~0.62 m radius with 0.15 m/s and
# 0.20 rad/s. Use a slower heading schedule for the same bounded speed.
ARC_RATE = 0.125 / RADIUS
RAMP = 1.0
SETTLE = 2.0


@dataclass(frozen=True)
class Leg:
    turn: int = 0
    arc: bool = False
    lateral: float = 0

    @property
    def rate(self):
        return ARC_RATE if self.arc else RATE

    @property
    def latest_brake(self):
        if self.lateral:
            return abs(self.lateral) * 11.5 + 1.5
        return math.radians(self.turn) / self.rate

    @property
    def limit(self):
        return self.latest_brake + RAMP + SETTLE + 0.5

    def plan(self, t, brake=None):
        """Trapezoid. The brake time can only shorten a lateral leg."""
        end = self.latest_brake if brake is None else brake
        if not math.isfinite(t) or t < 0 or not RAMP <= end <= self.latest_brake:
            raise ValueError("Invalid route time")
        u = min(t, end + RAMP)
        remaining = end + RAMP - u
        ramp = min(u / RAMP, 1.0, remaining / RAMP)
        integrated = (
            u * u / (2 * RAMP)
            if u < RAMP
            else end - remaining**2 / (2 * RAMP)
            if remaining < RAMP
            else u - RAMP / 2
        )
        angle = 0.0 if self.lateral else integrated * self.rate
        return ramp, math.degrees(angle)

    def command(self, t, yaw, brake=None):
        ramp, desired = self.plan(t, brake)
        error = desired - yaw
        if not math.isfinite(error) or abs(error) > (10 if self.lateral else 15):
            raise ValueError("Heading diverged from course")
        # Small IMU correction. Both translation and rotation ramp to zero.
        trim = max(-0.1, min(0.1, 1.4 * math.radians(error)))
        return [
            SPEED * ramp if self.arc else 0.0,
            math.copysign(SPEED * ramp, self.lateral) if self.lateral else 0.0,
            ramp * (trim if self.lateral else self.rate + trim),
        ]


LEGS = {
    "pivot": Leg(30),
    "turn180": Leg(180),
    "turn360": Leg(360),
    "quarter": Leg(90, True),
    "circle": Leg(360, True),
    "stepout": Leg(lateral=0.15),
    "stepback": Leg(lateral=-0.15),
    "left1": Leg(lateral=1),
    "right2": Leg(lateral=-2),
    "return1": Leg(lateral=1),
}
PRIOR = {"stepback": "stepout", "right2": "left1", "return1": "right2"}
ROUTES = {
    "pivot": ("pivot",),
    "turn180": ("turn180",),
    "turn360": ("turn360",),
    "step": ("stepout", "stepback"),
    "side": ("left1", "right2", "return1"),
    "quarter": ("quarter",),
    "circle": ("circle",),
}
DESCRIPTIONS = {
    "pivot": "30° left turn in place",
    "turn180": "180° left turn in place",
    "turn360": "360° left turn in place",
    "step": "15 cm left and back",
    "side": "1 m left, 2 m right, 1 m left",
    "quarter": "Quarter circle forward to the left",
    "circle": "One forward left circle, nominal radius 0.75 m",
}
PREREQUISITES = {
    "turn180": "pivot",
    "turn360": "turn180",
    "side": "step",
    "quarter": "pivot",
    "circle": "quarter",
}


class Heading:
    """Unwrap across the IMU branch cut. A full turn must not score as zero."""

    def __init__(self):
        self.last = None
        self.degrees = 0.0

    def add(self, angle):
        if not math.isfinite(angle):
            raise ValueError("Invalid IMU heading")
        if self.last is not None:
            delta = math.remainder(angle - self.last, 360.0)
            if abs(delta) > 12:
                raise ValueError("Discontinuous IMU heading")
            self.degrees += delta
        self.last = angle
        return self.degrees


def yaw_from(quat):
    w, x, y, z = quat
    return math.degrees(math.atan2(2 * (w * z + x * y), w * w + x * x - y * y - z * z))


class GuardedLeg:
    """Only the receiver generates nonzero velocity. No arbitrary twist input."""

    def __init__(self, key, stamp, heading):
        self.leg = LEGS[key]
        self.start = stamp
        self.heading = heading
        self.brake = None
        self.previous = [0.0, 0.0, 0.0]
        self.time = 0.0

    def sample(self, packet, quat, finish):
        if (
            packet["upper"] is not None
            or packet["speed"] != 0
            or type(packet.get("brake")) is not bool
        ):
            raise ValueError("Unexpected route fields")
        t = packet["stamp"] - self.start
        if self.leg.lateral:
            if packet["brake"]:
                if self.brake is None:
                    self.brake = t
            elif self.brake is not None or t >= self.leg.latest_brake:
                raise ValueError("Late or cancelled lateral stop")
        elif packet["brake"]:
            raise ValueError("Unexpected brake")
        end = self.brake if self.leg.lateral else self.leg.latest_brake
        if finish and (end is None or t < end + RAMP + SETTLE - 0.001):
            raise ValueError("Premature course end")
        yaw = self.heading.add(yaw_from(quat))
        cmd = self.leg.command(t, yaw, self.brake)
        dt = t - self.time
        # Limit angular acceleration even if the IMU jumps. Respect ramp-out.
        bound = 0.30 * self.leg.plan(t, self.brake)[0]
        limit = 0.8 * dt
        cmd[2] = max(
            -bound, min(bound, max(self.previous[2] - limit, min(self.previous[2] + limit, cmd[2])))
        )
        if finish and any(cmd):
            raise ValueError("Nonzero course finish")
        self.previous = cmd
        self.time = t
        return cmd
