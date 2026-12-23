"""Fixed, unloaded field references. SI units, +x forward, +y left, positive yaw left."""

import csv
import math
from dataclasses import asdict, dataclass

RATE = 50
LEAD = 3.0
SETTLE = 3.0
RAMP = 1.0
RADIUS = 0.75
SPEED = 0.15
ELBOW = "right_elbow_joint"
INDEX = "left_hand_index_0_joint"


@dataclass(frozen=True)
class Case:
    name: str
    title: str
    joint: str = ""
    delta: float = 0.0
    distance: float = 0.0
    turn: int = 0

    @property
    def length(self):
        return self.distance or abs(math.radians(self.turn)) * RADIUS

    @property
    def moving(self):
        if self.length:
            return self.length / SPEED + RAMP
        return 6.0 if self.joint else 10.0

    @property
    def duration(self):
        return LEAD + self.moving + SETTLE


CASES = {
    c.name: c
    for c in (
        Case("stand", "Quiet stance"),
        Case("elbow", "Right elbow out and back", ELBOW, -10.0),
        Case("finger", "Left Dex3 index out and back", INDEX, -8.0),
        Case("line", "Straight 50 cm", distance=0.50),
        Case("arc", "Left quarter circle", turn=90),
        Case("ccw", "Full circle left", turn=360),
        Case("cw", "Full circle right", turn=-360),
    )
}


@dataclass(frozen=True)
class Ref:
    t: float
    phase: str
    vx: float = 0.0
    vy: float = 0.0
    wz: float = 0.0
    x: float = 0.0
    y: float = 0.0
    yaw_deg: float = 0.0
    delta_deg: float = 0.0


def reference(c, t):
    if not math.isfinite(t) or t < 0:
        raise ValueError("Invalid elapsed time")
    if t < LEAD:
        return Ref(t, "baseline")
    u = min(t - LEAD, c.moving)
    phase = "settle" if u >= c.moving else "hold"
    if c.joint:
        # Half-cosine ramp each way with a two-second plateau.
        a = min(u, 6 - u, 2)
        if u < 2:
            phase = "extend"
        elif 4 <= u < 6:
            phase = "return"
        return Ref(t, phase, delta_deg=c.delta * (1 - math.cos(a * math.pi / 2)) / 2)
    if not c.length:
        return Ref(t, phase)
    # Integrate one trapezoid exactly so the reference closes even with ramps.
    tail = c.moving - u
    if u < RAMP:
        s = SPEED * u * u / (2 * RAMP)
    elif tail < RAMP:
        s = c.length - SPEED * tail * tail / (2 * RAMP)
    else:
        s = SPEED * (u - RAMP / 2)
    v = SPEED * min(u / RAMP, tail / RAMP, 1.0)
    if u < c.moving:
        phase = "walk"
    k = math.copysign(1 / RADIUS, c.turn) if c.turn else 0.0
    a = s * k
    x, y = (math.sin(a) / k, (1 - math.cos(a)) / k) if k else (s, 0.0)
    return Ref(t, phase, v, 0.0, k * v, x, y, math.degrees(a))


def export(folder):
    folder.mkdir(parents=True, exist_ok=False)
    for c in CASES.values():
        with (folder / (c.name + ".csv")).open("x", newline="") as f:
            out = csv.DictWriter(f, fieldnames=["joint", *asdict(reference(c, 0))])
            out.writeheader()
            for i in range(math.ceil(c.duration * RATE) + 1):
                out.writerow(
                    dict(
                        joint=c.joint, **asdict(reference(c, min(i / RATE, c.duration)))
                    )
                )
