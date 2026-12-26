"""ROS 2 client of NVIDIA Decoupled WBC. No SDK2 publisher, controller launch or mode switch."""

import base64
import hashlib
import math
import socket
import threading
import time
from pathlib import Path

from course import ELBOW, INDEX, RATE

STATE = "G1Env/env_state_act"
POLICY = "ControlPolicy/lower_body_policy_status"
SAFETY = "ControlPolicy/joint_safety_status"
GOAL = "ControlPolicy/upper_body_pose"
CONFIG = "WBCPolicy/robot_config"
HEAD = "/realsense/color/image_raw"
WEIGHTS = {
    "policy/GR00T-WholeBodyControl-Balance.onnx": "f645da599d4ca3d29ed273c8f4712620bb680d34977469ca3aeabe5bb9631c18",
    "policy/GR00T-WholeBodyControl-Walk.onnx": "7c82255b6905ffcc4468fa7f8ddcf7b70db168cf1042107ccab887cb6a8e5407",
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_weights(decoupled_wbc):
    root = Path(decoupled_wbc.__file__).resolve().parent / "sim2mujoco/resources/robots/g1"
    for file, digest in WEIGHTS.items():
        require(
            hashlib.sha256((root / file).read_bytes()).hexdigest() == digest,
            "Local weight differs: " + file,
        )


def doctor():
    """Check the local Python environment and assets without starting a ROS node."""
    import sys
    from importlib.util import find_spec

    print("Python", sys.executable)
    missing = []
    for name in (
        "rclpy",
        "sensor_msgs",
        "std_msgs",
        "std_srvs",
        "decoupled_wbc",
        "numpy",
        "msgpack",
        "msgpack_numpy",
        "cv2",
    ):
        found = find_spec(name)
        print(name, (found.origin or "available") if found else "MISSING")
        if found is None:
            missing.append(name)
    require(
        not missing,
        "Source the controller environment. Unavailable modules: " + ", ".join(missing),
    )
    import decoupled_wbc
    from decoupled_wbc.control.robot_model.instantiation.g1 import (
        instantiate_g1_robot_model,
    )
    from rclpy.signals import SignalHandlerOptions

    require(hasattr(SignalHandlerOptions, "NO"), "Unsupported rclpy signal API")
    check_weights(decoupled_wbc)
    model_info(instantiate_g1_robot_model(waist_location="lower_body", high_elbow_pose=False))
    print("Local model layout and both weight files match. No ROS node started.")


def check_config(cfg, mode, interfaces, *, allow_body_only=False):
    require(mode in ("sim", "real"), "Choose sim or real explicitly")
    require(
        cfg.get("wbc_version") == "gear_wbc" and cfg.get("control_frequency") == RATE,
        "Expected gear_wbc at 50 Hz",
    )
    require(
        cfg.get("wbc_policy_class") == "G1DecoupledWholeBodyPolicy",
        "Unexpected G1 controller class",
    )
    require(
        cfg.get("with_hands") is True or (allow_body_only and cfg.get("with_hands") is False),
        "Both Dex3 hands must be enabled",
    )
    require(cfg.get("enable_waist") is False, "Use the tested lower-body waist layout")
    require(
        cfg.get("wbc_model_path") == ",".join(WEIGHTS),
        "Expected the reference Balance and Walk pair",
    )
    iface = cfg.get("interface")
    require(
        iface in interfaces and (iface in ("lo", "lo0")) == (mode == "sim"),
        "Check local WBC interface and sim/real mode",
    )
    if "env_type" in cfg:
        require(cfg["env_type"] == mode, "Controller environment mismatch")


def side_joints(segments):
    return {f"{side}_{part}_joint" for side in ("left", "right") for part in segments.split()}


LEGS = side_joints("hip_pitch hip_roll hip_yaw knee ankle_pitch ankle_roll")
WAIST = {"waist_" + a + "_joint" for a in ("roll", "pitch", "yaw")}
ARMS = side_joints(
    "shoulder_pitch shoulder_roll shoulder_yaw elbow wrist_roll wrist_pitch wrist_yaw"
)


def model_info(model):
    names = sorted(model.joint_names, key=model.dof_index)
    upper = list(map(int, model.get_joint_group_indices("upper_body")))
    lower = set(map(int, model.get_joint_group_indices("lower_body")))
    hand_names = {
        f"{s}_hand_{d}_{i}_joint"
        for s in ("left", "right")
        for d, n in (("thumb", 3), ("index", 2), ("middle", 2))
        for i in range(n)
    }
    require(
        len(names) == 43
        and [model.dof_index(k) for k in names] == list(range(43))
        and len(upper) == 28
        and len(lower) == 15
        and set(upper) | lower == set(range(43))
        and hand_names | ARMS == {names[i] for i in upper}
        and LEGS | WAIST == {names[i] for i in lower},
        "Unexpected G1/Dex3 joint layout",
    )
    return names, upper


def orientation(pose):
    require(len(pose) == 7, "Missing floating base")
    w, x, y, z = map(float, pose[3:])
    norm = math.hypot(w, x, y, z)
    require(0.98 <= norm <= 1.02, "Invalid base quaternion")
    w, x, y, z = [a / norm for a in (w, x, y, z)]
    yaw = math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    tilt = math.degrees(math.acos(max(-1, min(1, 1 - 2 * (x * x + y * y)))))
    return yaw, tilt


def bounded(v, n):
    vals = list(map(float, v))
    require(len(vals) == n and all(map(math.isfinite, vals)), "Invalid telemetry")
    return vals


def healthy(latest, now, image_ttl=0.5):
    for topic in (STATE, POLICY, SAFETY):
        require(
            topic in latest and 0 <= now - latest[topic][0] < 0.15,
            "Missing or old " + topic,
        )
    for topic, key in ((POLICY, "use_policy_action"), (SAFETY, "joint_safety_ok")):
        msg = latest[topic][1]
        require(msg[key] is True, "WBC status is false: " + key)
        require(
            -0.01 <= now - float(msg["timestamp"]) < 0.15,
            "Check WBC host clock and " + key,
        )
    require("head" in latest and 0 <= now - latest["head"][0] < image_ttl, "Head RGB stale")
    s = latest[STATE][1]
    bounded(s["q"], 43)
    bounded(s["dq"], 43)
    if "timestamps" in s:
        require(
            -0.1 <= time.time() - float(s["timestamps"]["main_loop"]) < 0.2,
            "State source clock stale",
        )
    yaw, tilt = orientation(s["floating_base_pose"])
    require(tilt < 15, "Excessive measured tilt, apply site stop procedure")
    return s, yaw, tilt


def goal_for(c, ref, now, upper_names, baseline):
    # A single near-term waypoint. Never send a future course as a queue.
    nav = bounded([ref.vx, ref.vy, ref.wz], 3)
    require(
        0 <= nav[0] <= 0.151 and nav[1] == 0 and abs(nav[2]) <= 0.201,
        "Navigation out of bounds",
    )
    out = dict(navigate_cmd=nav, target_time=now + 0.04)
    if c.joint:
        require(
            c.joint in (ELBOW, INDEX) and c.delta <= ref.delta_deg <= 0 and c.delta >= -10,
            "Joint request out of bounds",
        )
        target = bounded(baseline, 28)
        j = upper_names.index(c.joint)
        target[j] += math.radians(ref.delta_deg)
        out["target_upper_body_pose"] = target
    return out


def unpack(data):
    # Numeric arrays only. Never deserialize an object array or Python object.
    import msgpack
    import numpy as np

    def array(d):
        if b"nd" not in d:
            return d
        dtype = np.dtype(d[b"type"])
        require(dtype.kind in "biuf" and dtype.itemsize <= 8, "Non-numeric array")
        a = np.frombuffer(d[b"data"], dtype=dtype)
        return a.reshape(d[b"shape"]) if d[b"nd"] else a[0].item()

    return msgpack.unpackb(data, raw=False, object_hook=array)


def payload(data):
    if isinstance(data, (bytes, bytearray)) or (len(data) and isinstance(data[0], int)):
        return bytes(data)
    return b"".join(data)


class Gear:
    def __init__(self, mode, head):
        self.mode = mode
        require(
            not any(key in head.lower() for key in ("wrist", "gripper", "hand_cam")),
            "Select the head RGB topic",
        )
        self.head = head
        self.pub = None
        self.error = None
        self.latest = {}
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.thread = None
        self.node = None
        self.last_stamp = 0
        self.last_hash = None
        self.last_change = 0
        self.started = False

    def connect(self):
        import cv2
        import decoupled_wbc
        import numpy as np
        import rclpy
        from decoupled_wbc.control.robot_model.instantiation.g1 import (
            instantiate_g1_robot_model,
        )
        from rclpy.qos import qos_profile_sensor_data
        from sensor_msgs.msg import Image
        from std_msgs.msg import ByteMultiArray
        from std_srvs.srv import Trigger

        self.cv2, self.np, self.ros, self.wire = cv2, np, rclpy, ByteMultiArray
        # Keep Python signal handling so the trial can try zero navigation
        # before ROS shuts down on SIGINT/SIGTERM.
        from rclpy.signals import SignalHandlerOptions

        rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
        self.started = True
        self.node = node = rclpy.create_node("g1_field_benchmark")
        client = node.create_client(Trigger, CONFIG)
        require(
            client.wait_for_service(timeout_sec=4),
            "No WBC config service. Check ROS domain and controller.",
        )
        request = client.call_async(Trigger.Request())
        rclpy.spin_until_future_complete(node, request, timeout_sec=3)
        require(request.done() and request.result().success, "WBC config unavailable")
        cfg = unpack(base64.b64decode(request.result().message, validate=True))
        check_config(
            cfg,
            self.mode,
            [name for _, name in socket.if_nameindex()],
            allow_body_only=getattr(self, "allow_body_only", False),
        )
        self.with_hands = cfg["with_hands"]
        check_weights(decoupled_wbc)
        model = instantiate_g1_robot_model(
            waist_location="lower_body", high_elbow_pose=cfg["high_elbow_pose"]
        )
        self.names, self.upper = model_info(model)
        self.upper_names = [self.names[i] for i in self.upper]
        self.lo = bounded(model.lower_joint_limits, 43)
        self.hi = bounded(model.upper_joint_limits, 43)
        self.initial = bounded(model.get_initial_upper_body_pose(), len(self.upper))
        self.info = dict(
            interface=cfg["interface"],
            weights=WEIGHTS,
            with_hands=self.with_hands,
            head=self.head,
            model_order=self.names,
            upper_order=self.upper_names,
            high_elbow_pose=cfg["high_elbow_pose"],
        )
        for key in (STATE, POLICY, SAFETY):
            node.create_subscription(ByteMultiArray, key, lambda m, k=key: self.receive(k, m), 1)
        if self.head:
            node.create_subscription(Image, self.head, self.camera, qos_profile_sensor_data)
        self.thread = threading.Thread(target=self.listen, daemon=True)
        self.thread.start()

    def listen(self):
        try:
            while self.ros.ok() and not self.done.is_set():
                self.ros.spin_once(self.node, timeout_sec=0.02)
        except Exception as e:
            self.error = str(e) or type(e).__name__

    def receive(self, key, m):
        msg = unpack(payload(m.data))
        now = time.monotonic()
        with self.lock:
            if key in (POLICY, SAFETY):
                old = self.latest.get(key)
                if old and msg["timestamp"] <= old[1]["timestamp"]:
                    raise RuntimeError("Repeated or unordered WBC status")
                if (
                    self.pub
                    and not msg["use_policy_action" if key == POLICY else "joint_safety_ok"]
                ):
                    self.error = "WBC status changed"
            self.latest[key] = (now, msg)

    def camera(self, m):
        stamp = m.header.stamp.sec * 10**9 + m.header.stamp.nanosec
        require(stamp > self.last_stamp, "Head time repeated or reversed")
        self.last_stamp = stamp
        now = time.monotonic()
        if self.mode == "real":
            require(
                -0.1 < time.time() - stamp / 1e9 < 0.5,
                "Head exposure timestamp stale or on another clock",
            )
        require(m.encoding.lower() in ("bgr8", "rgb8"), "Need head RGB8 or BGR8")
        data = self.np.frombuffer(m.data, dtype=self.np.uint8).reshape(m.height, m.step)
        image = data[:, : 3 * m.width].reshape(m.height, m.width, 3)
        if m.encoding.lower() == "rgb8":
            image = image[:, :, ::-1]
        if m.width > 640:
            image = self.cv2.resize(image, (640, round(640 * m.height / m.width)))
        require(image.std() > 1, "Blank head image")
        digest = hash(image.tobytes())
        if digest != self.last_hash:
            self.last_hash = digest
            self.last_change = now
        require(now - self.last_change < 0.6, "Frozen head image")
        with self.lock:
            self.latest["head"] = (now, (stamp, image))

    def snapshot(self):
        with self.lock:
            data = self.latest.copy()
        require(
            not self.error and self.thread.is_alive(),
            self.error or "ROS reader stopped",
        )
        return data, healthy(data, time.monotonic(), getattr(self, "image_ttl", 0.5))

    def check_graph(self, writing):
        n = self.node
        for key in filter(bool, (STATE, POLICY, SAFETY, self.head)):
            require(n.count_publishers(key) == 1, "Need one publisher on " + key)
        require(
            n.count_publishers(GOAL) == int(writing),
            "Competing or missing WBC goal publisher",
        )
        require(n.count_subscribers(GOAL) == 1, "Need one WBC goal consumer")

    def arm(self):
        self.check_graph(False)
        self.pub = self.node.create_publisher(self.wire, GOAL, 1)
        time.sleep(0.25)
        self.check_graph(True)
        require(self.pub.get_subscription_count() == 1, "Controller not connected")

    def send(self, goal):
        import msgpack

        msg = self.wire()
        packet = msgpack.packb(goal, use_bin_type=True)
        # ROS 2 byte[] fields can require a sequence of length-one bytes.
        msg.data = [packet[i : i + 1] for i in range(len(packet))]
        self.pub.publish(msg)

    def disarm(self):
        if self.pub is not None:
            self.node.destroy_publisher(self.pub)
            self.pub = None

    def close(self):
        self.done.set()
        if self.thread:
            self.thread.join(timeout=1)
        if self.node is not None:
            self.node.destroy_node()
        if self.started and self.ros.ok():
            self.ros.shutdown()
