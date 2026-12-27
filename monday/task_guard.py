"""Controller-side check for bounded G1 trials. No network or motor I/O."""

import math
import secrets

if __package__:
    from .gait import LEGS, PRIOR, GuardedLeg, Heading
else:
    from gait import LEGS, PRIOR, GuardedLeg, Heading

PROTOCOL = "g1-field-v4"
ZERO = [0.0, 0.0, 0.0]
TTL = 0.12
TASKS = {
    **{name: leg.limit for name, leg in LEGS.items()},
    "live": 7.0,
    "park": 7.0,
    "unpark": 7.0,
    "short": 3.6,
    "walk": 7.6,
    "dry": 52.0,
    "pick": 52.0,
    "check": 3.0,
}
ARM = tuple(
    "left_" + j + "_joint"
    for j in "shoulder_pitch shoulder_roll shoulder_yaw elbow wrist_roll wrist_pitch wrist_yaw".split()
)
HAND = tuple(
    "left_hand_" + j + "_joint"
    for j in "thumb_0 thumb_1 thumb_2 index_0 index_1 middle_0 middle_1".split()
)
ACTIVE = ARM + HAND

# A fixed, unloaded pose leaves the table in view. Never supplied by the model.
PARK = {
    name.replace("left_", side + "_"): value * sign
    for side, signs in (("left", (1,) * 7), ("right", (1, -1, -1, 1, -1, 1, -1)))
    for name, value, sign in zip(ARM, (0.55, 0.57, 0.42, -0.54, 0.0, -0.12, 0.0), signs)
}


REST_ARMS = {
    name: (0.2 if name.startswith("left_") else -0.2) if "shoulder_roll" in name else 0.0
    for name in PARK
}


class ParkPath:
    """One fixed symmetric sweep. Finger commands stay unchanged."""

    duration = 5.0

    def __init__(self, kind, names, base):
        require(
            kind in ("park", "unpark")
            and len(names) == len(set(names)) == 28
            and PARK.keys() <= set(names),
            "Invalid park task",
        )
        start, end = (REST_ARMS, PARK) if kind == "park" else (PARK, REST_ARMS)
        require(
            valid(base, 28)
            and all(abs(v - start.get(n, 0.0)) < 0.008 for n, v in zip(names, base)),
            "Require the expected starting reference and both hands open",
        )
        self.base = list(base)
        self.end = [end.get(n, v) for n, v in zip(names, base)]
        self.kind = kind

    def sample(self, t):
        u = min(1.0, max(0.0, (t - 0.5) / 4))
        s = u * u * (3 - 2 * u)
        return self.kind, [a + s * (b - a) for a, b in zip(self.base, self.end)], t - 4.5


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def valid(values, n):
    return len(values) == n and all(math.isfinite(float(x)) for x in values)


def reset_navigation(policy):
    # Use the exact state variable read by the policy. Keep balance enabled.
    lower = policy.lower_body_policy
    lower.set_use_teleop_policy_cmd(False)
    lower.cmd[:] = 0.0
    policy.is_in_teleop_mode = False


class Receiver:
    def __init__(self, model, mode, *, rehearsal=None):
        self.arm, self.hand = ARM, HAND
        self.size = 43
        self.simulated_hand = None
        if rehearsal is not None:
            require(mode == "sim", "Reduced layouts are simulation only")
            from one_arm import Rehearsal

            require(type(rehearsal) is Rehearsal, "Unknown simulated configuration")
            self.simulated_hand = rehearsal.side
            self.size -= len(rehearsal.removed)
            self.arm, self.hand = (
                tuple(n.replace("left_", rehearsal.side + "_") for n in group)
                for group in (ARM, HAND)
            )
        self.active = self.arm + self.hand
        self.epoch = secrets.token_hex(16)
        self.mode = mode
        self.used = set()
        self.run = None
        self.seq = -1
        self.done = None
        self.proof = None
        self.previous_leg = None
        self.fault = None
        self.indices = list(map(int, model.get_joint_group_indices("upper_body")))
        self.names = [model.joint_names[i] for i in self.indices]
        if rehearsal is not None:
            require(
                len(self.names) == self.size - 15
                and set(self.names) == (set(PARK) | set(self.hand)) - rehearsal.removed,
                "Unexpected reduced joint layout",
            )
        self.limits = [
            (float(model.lower_joint_limits[i]), float(model.upper_joint_limits[i]))
            for i in self.indices
        ]
        self.goal = None
        self.last = 0
        self.count = 0

    def info(self, policy, env, now):
        self.count += 1
        return dict(
            protocol=PROTOCOL,
            epoch=self.epoch,
            mode=self.mode,
            seq=self.seq,
            run=self.run,
            done=self.done,
            proof=self.proof,
            fault=self.fault,
            time=now,
            frame=self.count,
            ready=bool(env.safety_monitor.startup_complete and env.get_joint_safety_status()),
            applied=[float(v) for v in policy.lower_body_policy.cmd],
        )

    def fail(self, why, now, policy):
        if not self.fault:
            self.fault = str(why) or "Malformed task packet"
            print("G1 TASK STOP", self.fault, flush=True)
        self.run = None
        reset_navigation(policy)
        # Hold the last interpolated upper reference. Do not open a loaded hand.
        if self.goal is None:
            self.goal = [
                float(v) for v in policy.upper_body_policy.last_action["target_upper_body_pose"]
            ]
        return dict(target_upper_body_pose=self.goal.copy(), target_time=now + 0.02)

    def step(self, packet, now, policy, env, obs):
        guarded = isinstance(packet, dict) and "g1_task" in packet
        if not self.run and not self.fault and not guarded:
            return packet  # ordinary operator commissioning, prior to a task
        try:
            if self.fault:
                return self.fail(self.fault, now, policy)
            if self.run:
                if now - self.last >= TTL and self.kind == "check" and packet is None:
                    require(
                        max(abs(x) for x in policy.lower_body_policy.cmd) < 0.001,
                        "Unexpected navigation during zero check",
                    )
                    reset_navigation(policy)
                    self.proof = self.run
                    self.done = self.run
                    self.run = None
                    return dict(target_time=now + 0.02)
                require(0 <= now - self.last < TTL, "Task heartbeat lost")
            require(
                env.get_joint_safety_status()
                and env.safety_monitor.startup_complete
                and policy.lower_body_policy.use_policy_action,
                "Controller not ready",
            )
            require(valid(obs["q"], self.size) and valid(obs["dq"], self.size), "Bad robot state")
            quat = obs["floating_base_pose"][3:]
            require(
                valid(quat, 4)
                and 0.98 <= math.hypot(*quat) <= 1.02
                and math.hypot(quat[1], quat[2]) / math.hypot(*quat) < math.sin(math.radians(6)),
                "Base tilt",
            )
            if packet is None:
                return None
            require(guarded and set(packet) == {"g1_task"}, "Competing control input")
            p = packet["g1_task"]
            require(p["epoch"] == self.epoch and p["mode"] == self.mode, "Wrong controller")
            require(-0.005 <= now - p["stamp"] <= 0.075, "Late task packet")
            token = p["id"]
            require(
                type(token) is str and len(token) == 32 and type(p["seq"]) is int,
                "Invalid sequence",
            )
            begin = p["op"] == "begin"
            finish = p["op"] == "end"
            require(p["op"] != "abort", "Task client requested abort")
            require(begin or finish or p["op"] == "tick", "Invalid phase")
            v = p["speed"]
            require(type(v) in (int, float) and 0 <= v <= 0.100001, "Invalid speed")
            if begin:
                require(
                    not self.run and token not in self.used and p["seq"] == 0 and not v,
                    "Invalid start",
                )
                require(max(abs(x) for x in policy.lower_body_policy.cmd) < 0.001, "Already moving")
                require(p["task"] in TASKS, "Unknown task")
                self.kind = p["task"]
                if self.size != 43:
                    require(self.kind in ("check", "live"), "Stationary rehearsal only")
                require(self.kind == "check" or self.proof, "Run the zero heartbeat check first")
                self.run = token
                self.used.add(token)
                self.start = now
                self.seq = -1
                self.travel = 0.0
                self.speed = 0.0
                self.base = [
                    float(v) for v in policy.upper_body_policy.last_action["target_upper_body_pose"]
                ]
                if self.kind in ("park", "unpark"):
                    self.park = ParkPath(self.kind, self.names, self.base)
                    self.begin_stamp = p["stamp"]
                if self.kind == "live":
                    require(
                        all(
                            abs(v - PARK.get(name, 0.0)) < 0.008
                            for name, v in zip(self.names, self.base)
                            if name not in self.active
                        ),
                        "Inactive joints must remain parked and open",
                    )
                if self.kind in LEGS:
                    require(
                        len(self.base) == len(self.names) == 28
                        and set(REST_ARMS) <= set(self.names)
                        and all(
                            abs(v - REST_ARMS.get(n, 0.0)) < 0.01
                            for n, v in zip(self.names, self.base)
                        ),
                        "Require unloaded neutral upper body",
                    )
                    if self.kind in PRIOR:
                        require(self.previous_leg == PRIOR[self.kind], "Unverified leg order")
                        heading = self.route.heading
                    else:
                        heading = Heading()
                    self.route = GuardedLeg(self.kind, p["stamp"], heading)
                self.previous_leg = None
                self.live_family = None
                self.previous = self.base.copy()
                self.goal = None
            require(
                token == self.run
                and self.kind == p["task"]
                and self.seq < p["seq"] <= self.seq + 5,
                "Invalid run or sequence",
            )
            require(now - self.start < TASKS[self.kind], "Trial time exceeded")
            elapsed = 0 if begin else now - self.last
            if not begin:
                require(p["stamp"] > self.stamp, "Reordered packet")
                self.travel += self.speed * elapsed
            self.stamp = p["stamp"]
            if self.kind in ("short", "walk"):
                require(
                    self.travel <= (0.125 if self.kind == "short" else 0.525),
                    "Reference travel exceeded",
                )
            else:
                require(v == 0, "Task forbids walking")
            require(not finish or v == 0, "Missing stop")
            require(finish or abs(v - self.speed) <= 0.20 * elapsed + 0.008, "Speed step")
            goal = dict(navigate_cmd=[float(v), 0.0, 0.0], target_time=now + 0.04)
            if self.kind in LEGS:
                goal["navigate_cmd"] = self.route.sample(p, quat, finish)
            if self.kind in ("pick", "dry", "park", "unpark", "live"):
                if self.simulated_hand:
                    require(
                        self.mode == "sim"
                        and getattr(env, "simulated_hand", None) == self.simulated_hand,
                        "Wrong simulated hand",
                    )
                else:
                    require(env.with_hands, "Both hands required")
                upper = p["upper"]
                require(valid(upper, self.size - 15), "Invalid upper body target")
                parking = self.kind in ("park", "unpark")
                if parking:
                    t = p["stamp"] - self.begin_stamp
                    prescribed = self.park.sample(t)[1]
                    require(not finish or t >= 4.5, "Incomplete park")
                    require(
                        all(abs(x - y) < 0.001 for x, y in zip(prescribed, upper)),
                        "Unexpected park pose",
                    )
                for i, (name, value) in enumerate(zip(self.names, upper)):
                    lo, hi = self.limits[i]
                    require(lo <= value <= hi, "Joint limit")
                    require(
                        name in (PARK if parking else self.active)
                        or abs(value - self.base[i]) < 1e-6,
                        "Unexpected joint",
                    )
                    if self.kind == "live":
                        # One short, stationary arm OR finger segment.
                        require(
                            abs(value - self.base[i]) <= (1.5 if name in self.hand else 0.98),
                            "Excessive live segment",
                        )
                        if name in self.active and abs(value - self.base[i]) > 1e-6:
                            family = "fingers" if name in self.hand else "arm"
                            require(
                                self.live_family in (None, family), "Cannot mix grasp and reach"
                            )
                            self.live_family = family
                    rate = 0.8 if name in self.hand else 0.45
                    require(
                        abs(value - self.previous[i]) <= rate * elapsed + 0.012, "Joint target step"
                    )
                self.previous = list(upper)
                goal["target_upper_body_pose"] = self.previous.copy()
            else:
                require(p["upper"] is None, "No arm control in this trial")
            self.seq = p["seq"]
            self.speed = v
            self.last = now
            if finish:
                self.previous_leg = self.kind if self.kind in LEGS else None
                self.done = self.run
                self.run = None
                reset_navigation(policy)
                goal.pop("navigate_cmd")
            return goal
        except (TypeError, IndexError, KeyError, ValueError, OverflowError) as exc:
            return self.fail(exc, now, policy)
