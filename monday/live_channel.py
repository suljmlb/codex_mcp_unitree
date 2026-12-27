"""Local single-session rendezvous and strictly alternating action / JPEG messages."""

import asyncio
import hashlib
import json
import os
import secrets
import select
import socket
import time
from contextlib import contextmanager

from mcp_link import SOURCES, encode, handle
from one_arm import Rehearsal
from vision import MAX_BYTES, atomic, check, jpeg

READY = "episode-ready.json"
MAX_TURNS = 40
MAX_SECONDS = 600


def offer(bridge, mode, session=None):
    info = json.loads((bridge / READY).read_bytes())
    check(info["mode"] == mode and mode in ("real", "sim"), "Wrong episode mode")
    check(session is None or session == info["session"], "Camera session changed")
    for key in ("run", "ticket", "session"):
        handle(info[key])
    check(0 <= time.monotonic() - info["start"] < 180, "Invitation expired")
    check(
        info["source"] in SOURCES if mode == "real" else info["source"] == "virtual", "Wrong camera"
    )
    if "rehearsal" in info:
        layout = info["rehearsal"]
        check(
            mode == "sim" and type(layout) is dict and set(layout) == {"side", "missing"},
            "Invalid simulation configuration",
        )
        Rehearsal(**layout)
    return info


@contextmanager
def invitation(bridge, mode, session, source, *, rehearsal=None):
    bridge.mkdir(parents=True, exist_ok=True)
    info = dict(
        run=secrets.token_hex(16),
        ticket=secrets.token_hex(16),
        mode=mode,
        source=source,
        session=session,
        start=time.monotonic(),
    )
    if rehearsal is not None:
        check(
            mode == "sim" and source == "virtual" and type(rehearsal) is Rehearsal,
            "Single-arm rehearsals require virtual simulation",
        )
        info["rehearsal"] = rehearsal.record()
    path = bridge / (info["ticket"] + ".sock")
    ready = bridge / READY
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        try:
            server.listen(1)
            atomic(ready, encode(info))
            yield server, info
        finally:
            path.unlink(missing_ok=True)
            if ready.exists() and json.loads(ready.read_bytes()) == info:
                ready.unlink(missing_ok=True)


class Client:
    """MCP process side. Only one private transport for the whole episode."""

    def __init__(self, bridge, mode, session, source, run, ticket):
        self.info = offer(bridge, mode, session)
        check(
            (run, ticket, source) == (self.info["run"], self.info["ticket"], self.info["source"]),
            "Invitation mismatch",
        )
        self.source, self.mode = source, mode
        self.side = self.info.get("rehearsal", {}).get("side", "left")
        self.path = (
            ticket + ".sock" if bridge.samefile(os.getcwd()) else str(bridge / (ticket + ".sock"))
        )
        self.writer = None
        self.seq = 0
        self.last_frame = -1

    async def call(self, name, args, request_id):
        if self.writer is None:
            self.reader, self.writer = await asyncio.wait_for(
                asyncio.open_unix_connection(self.path), 3
            )
        self.seq += 1
        request = dict(
            ticket=self.info["ticket"], id=request_id, seq=self.seq, tool=name, args=args
        )
        if "rehearsal" in self.info:
            request["rehearsal"] = self.info["rehearsal"]
        self.writer.write(encode(request))
        await self.writer.drain()
        meta = json.loads(await self.reader.readline())
        check(meta["id"] == request_id and meta["seq"] == self.seq, "Mismatched receipt")
        if meta["status"] == "ended":
            return meta, None
        check(
            100 < meta["size"] <= MAX_BYTES and meta["frame"] > self.last_frame,
            "Invalid head photo",
        )
        photo = jpeg(await self.reader.readexactly(meta["size"]))
        check(hashlib.sha256(photo).hexdigest() == meta["sha256"], "Damaged image")
        self.last_frame = meta["frame"]
        return meta, photo

    def close(self):
        if self.writer:
            self.writer.close()


class Peer:
    def __init__(self, conn, info):
        self.conn, self.info = conn, info
        self.seq = 0
        self.ids = set()
        self.live = None
        self.stamp = 0
        self.frame = -1
        conn.settimeout(1)

    def connected(self):
        check(
            not select.select([self.conn], [], [], 0)[0],
            "Agent disconnected or pipelined a request",
        )

    def request(self, watch):
        raw = bytearray()
        while not raw.endswith(b"\n"):
            watch()
            if not select.select([self.conn], [], [], 0.025)[0]:
                continue
            part = self.conn.recv(4096)
            check(part and len(raw) + len(part) < 4096, "Disconnected or oversized request")
            raw.extend(part)
        item = json.loads(raw)
        if "rehearsal" in self.info:
            check(
                item.pop("rehearsal", None) == self.info["rehearsal"], "Simulation layout changed"
            )
        check(
            set(item) == {"ticket", "id", "seq", "tool", "args"}
            and item["ticket"] == self.info["ticket"],
            "Unexpected client",
        )
        self.seq += 1
        key = handle(item["id"])
        check(
            key not in self.ids and type(item["seq"]) is int and item["seq"] == self.seq,
            "Replayed command",
        )
        self.ids.add(key)
        name = item["tool"]
        args = item["args"]
        check(
            type(args) is dict
            and name in ("observe", "present", "nudge", "grasp", "release", "finish", "stop"),
            "Invalid request",
        )
        check(self.seq <= MAX_TURNS or name in ("stop", "finish"), "Turn limit reached")
        if name in ("observe", "stop"):
            check(not args, "Unexpected arguments")
        else:
            fields = {"observation_id", "cue"}
            if name == "nudge":
                fields.update(("forward", "left", "up"))
            check(set(args) == fields, "Invalid action fields")
            check(
                self.live
                and self.live[0] == args["observation_id"]
                and 0 <= time.monotonic() - self.live[1] < 25,
                "Missing or expired observation",
            )
            cue = args["cue"]
            check(
                type(cue) is str and cue.strip() and cue.isprintable() and len(cue) <= 160,
                "Invalid cue",
            )
        self.live = None
        return key, name, args

    def reply(self, key, name, frame=None):
        if frame is None:
            self.conn.sendall(encode(dict(id=key, seq=self.seq, status="ended")))
            return None
        meta, photo = frame
        check(
            meta["session"] == self.info["session"] and meta["source"] == self.info["source"],
            "Different feed",
        )
        check(meta["seq"] > self.frame and meta["stamp"] > self.stamp, "Repeated image")
        self.stamp = meta["stamp"]
        self.frame = meta["seq"]
        oid = secrets.token_hex(16)
        self.received = meta["received"]
        self.live = (oid, self.received)
        header = dict(
            id=key,
            seq=self.seq,
            status="observed" if name == "observe" else "completed",
            frame=self.frame,
            stamp=self.stamp,
            observation_id=oid,
            size=len(photo),
            sha256=meta["sha256"],
        )
        self.conn.sendall(encode(header) + photo)
        return header
