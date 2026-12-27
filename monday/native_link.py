"""A single private local operator connection for the native CPU controller."""

import contextlib
import hashlib
import json
import os
import socket
import struct
import threading
import time
from pathlib import Path

from gear_ros import POLICY, SAFETY, STATE, WEIGHTS, bounded, check_config, model_info
from tasks import TaskGear
from vision import ROOT, check

LIMIT = 16384


def endpoint():
    # Keep Unix socket paths short even in long Git checkout paths.
    base = Path("/tmp") / ("g1-cpu-" + str(os.getuid()))
    base.mkdir(mode=0o700, exist_ok=True)
    check(
        not base.is_symlink()
        and base.stat().st_uid == os.getuid()
        and not base.stat().st_mode & 0o077,
        "Need a private socket directory",
    )
    return base / hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:20]


def same_owner(conn):
    _, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    check(uid == os.getuid(), "Wrong operator account")


def encode(data):
    wire = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
    check(len(wire) <= LIMIT, "Local message too long")
    return wire


def receive(sock):
    data = sock.recv(LIMIT + 1)
    check(0 < len(data) <= LIMIT, "Local operator link closed or oversized")
    return json.loads(data)


@contextlib.contextmanager
def listener():
    path = endpoint()
    # The launcher holds an exclusive lock for this user's controller.
    path.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as server:
        server.bind(str(path))
        server.listen(1)
        server.setblocking(False)
        try:
            yield server
        finally:
            path.unlink(missing_ok=True)


class Link:
    """No blocking I/O on the control thread and no queued trajectories."""

    def __init__(self, server, config):
        self.server = server
        self.hello = encode(config)
        self.peer = None
        self.lost = False

    def close(self):
        if self.peer is not None:
            self.peer.close()
            self.peer = None
            self.lost = True

    def poll(self):
        try:
            if self.peer is None:
                if self.lost:
                    return None
                try:
                    self.peer, _ = self.server.accept()
                except BlockingIOError:
                    return None
                same_owner(self.peer)
                self.peer.setblocking(False)
                self.peer.send(self.hello)
            try:
                return receive(self.peer)
            except BlockingIOError:
                return None
        except (OSError, RuntimeError, ValueError):
            self.close()
            raise RuntimeError("Operator link lost") from None

    def report(self, status):
        if self.peer is not None:
            try:
                self.peer.send(encode(status))
            except (OSError, RuntimeError, ValueError):
                self.close()


class NativeGear(TaskGear):
    """Keep the same task guard, camera freshness, idle and operator checks."""

    conn = None
    supported_tasks = frozenset({"check", "routes", "park", "live", "unpark"})

    def connect(self):
        import cv2
        import numpy as np
        from native_engine import geometry

        self.np, self.cv2 = np, cv2
        model = geometry()
        self.names, self.upper = model_info(model)
        self.upper_names = [self.names[i] for i in self.upper]
        self.lo = bounded(model.lower_joint_limits, 43)
        self.hi = bounded(model.upper_joint_limits, 43)
        self.initial = bounded(model.get_initial_upper_body_pose(), 28)
        self.conn = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.conn.settimeout(2)
        self.conn.connect(str(endpoint()))
        same_owner(self.conn)
        cfg = receive(self.conn)
        check_config(cfg, self.mode, [n for _, n in socket.if_nameindex()], allow_body_only=True)
        check(cfg["high_elbow_pose"] is False, "Wrong reference")
        self.with_hands = cfg["with_hands"]
        self.info = dict(
            interface=cfg["interface"],
            weights=WEIGHTS,
            with_hands=self.with_hands,
            model_order=self.names,
            upper_order=self.upper_names,
            high_elbow_pose=False,
            transport="native-local",
        )
        self.conn.settimeout(0.15)
        self.thread = threading.Thread(target=self.listen, daemon=True)
        self.thread.start()

    def listen(self):
        last = 0
        try:
            while not self.done.is_set():
                packet = receive(self.conn)
                now = time.monotonic()
                stamp = packet["stamp"]
                check(last < stamp and 0 <= now - stamp < 0.1, "Old or reordered controller state")
                last = stamp
                with self.lock:
                    self.latest[STATE] = (now, packet["state"])
                    self.latest[POLICY] = (
                        now,
                        dict(timestamp=stamp, use_policy_action=packet["active"]),
                    )
                    self.latest[SAFETY] = (
                        now,
                        dict(timestamp=stamp, joint_safety_ok=packet["healthy"]),
                    )
                if self.pub and not (packet["healthy"] and packet["active"]):
                    raise RuntimeError("Controller status changed")
        except Exception as exc:
            self.error = str(exc) or "Controller link interrupted"

    def check_graph(self, writing):
        check(
            not self.error and self.thread.is_alive() and (self.pub is not None) == writing,
            self.error or "Wrong operator link state",
        )

    def arm(self):
        self.check_graph(False)
        self.snapshot_task()
        self.pub = self.conn

    def send(self, goal):
        self.check_graph(True)
        check(
            set(goal) == {"g1_task"} and goal["g1_task"]["epoch"] == self.epoch, "Wrong controller"
        )
        wire = encode(goal)
        check(self.conn.send(wire, socket.MSG_DONTWAIT) == len(wire), "Task send failed")

    def disarm(self):
        self.pub = None

    def close(self):
        self.done.set()
        if self.conn:
            self.conn.close()
        if self.thread:
            self.thread.join(timeout=1)
