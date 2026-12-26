"""Brief subscriber-only check of the Unitree DDS data used by the G1 controller."""

import json
import math
import socket
import threading
import time

from vision import atomic, check


class Samples:
    def __init__(self, motors):
        self.motors = motors
        self.lock = threading.Lock()
        self.count = 0
        self.last = None
        self.gap = 0
        self.bad = 0
        self.tick = None
        self.tick_changes = 0
        self.mode_machine = None
        self.peak_tilt = 0.0
        self.origin = None
        self.peak_change = 0.0

    def accept(self, msg):
        with self.lock:
            now = time.monotonic()
            try:
                if self.motors:
                    for i in range(self.motors):
                        m = msg.motor_state[i]
                        if not all(math.isfinite(x) for x in (m.q, m.dq, m.tau_est)):
                            raise ValueError
                if self.motors != 7:
                    imu = msg.imu_state if self.motors else msg
                    if len(imu.quaternion) != 4 or not 0.95 <= math.hypot(*imu.quaternion) <= 1.05:
                        raise ValueError
                if self.motors == 29:
                    from gear_ros import orientation

                    _, tilt = orientation([0, 0, 0, *imu.quaternion])
                    self.peak_tilt = max(self.peak_tilt, tilt)
                    q = [msg.motor_state[i].q for i in range(29)]
                    if self.origin is None:
                        self.origin = q
                    self.peak_change = max(
                        self.peak_change,
                        max(math.degrees(abs(a - b)) for a, b in zip(q, self.origin)),
                    )
                    if self.tick is not None and self.tick != msg.tick:
                        self.tick_changes += 1
                    self.tick = msg.tick
                    self.mode_machine = int(msg.mode_machine)
                if self.last is not None:
                    self.gap = max(self.gap, now - self.last)
                self.last = now
                self.count += 1
            except (ValueError, TypeError, AttributeError, IndexError, OverflowError, RuntimeError):
                self.bad += 1

    def summary(self):
        with self.lock:
            age = None if self.last is None else round(time.monotonic() - self.last, 3)
            seen = self.count > 1 and self.bad == 0 and age is not None and age < 0.5
            if self.motors == 29:
                seen = seen and self.tick_changes > 0
            return dict(
                valid=self.count,
                invalid=self.bad,
                last_age_s=age,
                longest_gap_s=round(self.gap, 4),
                last_mode_machine=self.mode_machine,
                peak_tilt_deg=round(self.peak_tilt, 2) if self.origin else None,
                max_body_joint_change_deg=round(self.peak_change, 2) if self.origin else None,
                stream_seen=seen,
            )


def probe(interface, path, seconds=6, body_only=False, require_imu=False):
    check(
        interface in [k for _, k in socket.if_nameindex()] and interface not in ("lo", "lo0"),
        "Choose the wired robot adapter shown by doctor",
    )
    from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
    from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_

    topics = [("rt/lowstate", LowState_, 29)]
    if require_imu or not body_only:
        from unitree_sdk2py.idl.unitree_hg.msg.dds_ import IMUState_

        topics.append(("rt/secondary_imu", IMUState_, 0))
    if not body_only:
        from unitree_sdk2py.idl.unitree_hg.msg.dds_ import HandState_

        topics.extend(
            [
                ("rt/dex3/left/state", HandState_, 7),
                ("rt/dex3/right/state", HandState_, 7),
            ]
        )

    ChannelFactoryInitialize(0, interface)
    readers = []
    streams = {}
    try:
        for name, msg, size in topics:
            samples = streams[name] = Samples(size)
            reader = ChannelSubscriber(name, msg)
            readers.append(reader)
            reader.Init(samples.accept, 10)
        print("Listening for six seconds. No robot commands.", flush=True)
        time.sleep(seconds)
        stats = {k: v.summary() for k, v in streams.items()}
        for name, v in stats.items():
            print(
                "SEEN" if v["stream_seen"] else "CHECK",
                name,
                v["valid"],
                "valid messages,",
                v["invalid"],
                "invalid",
            )
        body = stats["rt/lowstate"]
        if body["stream_seen"]:
            print(
                "Peak body tilt",
                body["peak_tilt_deg"],
                "deg • largest joint change",
                body["max_body_joint_change_deg"],
                "deg",
            )
        atomic(
            path,
            json.dumps(
                dict(interface=interface, body_only=body_only, seconds=seconds, streams=stats),
                indent=2,
            ).encode(),
        )
        print(
            "Report",
            path,
            "• Packet counts cannot establish variant, calibration or safe operation.",
        )
        check(
            all(s["stream_seen"] for s in stats.values()),
            "One or more expected streams missing or invalid",
        )
    finally:
        for reader in readers:
            reader.Close()
