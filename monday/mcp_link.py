"""One local operator rendezvous. No ROS, SDK, shell or model calls."""

import asyncio
import hashlib
import json
import os
import re
import secrets
import select
import socket
import sys
import time
from contextlib import contextmanager

from station import validate_frame
from task_vision import INSTRUCTIONS
from vision import MAX_BYTES, atomic, check, jpeg, read_frame

SOURCES = ("ssh", "local", "ros")
OFFER = "mcp-ready.json"
LIMIT = 4096


def encode(data):
    return json.dumps(data, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def handle(value):
    check(type(value) is str and re.fullmatch("[0-9a-f]{32}", value), "Invalid trial identifier")
    return value


def offer(bridge, session, ticket=None):
    obj = json.loads((bridge / OFFER).read_bytes())
    check(obj["mode"] == "real" and obj["session"] == session, "Different G1 or camera session")
    check(0 <= time.monotonic() - obj["start"] < 180, "MCP invitation expired")
    key = handle(obj["ticket"])
    check(ticket is None or ticket == key, "Operator invitation changed")
    return obj


class Link:
    """MCP side. An inspection session has no ticket or socket access."""

    task = INSTRUCTIONS["pick"]

    def __init__(self, bridge, session, source, ticket=None):
        self.bridge = bridge
        self.session = handle(session)
        self.source = source
        self.ticket = ticket
        if ticket:
            check(source in SOURCES, "Live head color required")
            offer(bridge, session, ticket)

    def frame(self):
        meta, image = read_frame(self.bridge)
        check(meta["session"] == self.session and meta["source"] == self.source, "Feed changed")
        if self.ticket:
            info = offer(self.bridge, self.session, self.ticket)
            check(meta["received"] >= info["start"], "Wait for a newer head frame")
        if self.source in SOURCES:
            validate_frame(meta, "real", self.session)
        else:
            ttl = 2.5 if self.source == "replay" else 0.5
            check(0 <= time.monotonic() - meta["received"] < ttl, "Stale frame")
        return meta, image

    def validate(self, meta, image):
        check(self.ticket and meta["source"] in SOURCES, "Observe only")
        check(meta["session"] == self.session, "Camera changed")
        check(hashlib.sha256(image).hexdigest() == meta["sha256"], "Image changed")
        check(0 <= time.monotonic() - meta["received"] <= 25, "Observation expired")
        check(-0.1 <= time.time() - meta["stamp"] / 1e9 <= 25, "Capture expired")
        current, _ = self.frame()
        check(current["seq"] >= meta["seq"] and current["stamp"] >= meta["stamp"], "Old feed")

    async def request(self, request_id, meta, photo, cue, hold):
        self.validate(meta, photo)
        path = self.bridge / (handle(self.ticket) + ".sock")
        header = dict(
            ticket=self.ticket,
            id=handle(request_id),
            cue=cue,
            frame=meta,
            label="HOLD" if hold else "TRANSFER",
            size=len(photo),
        )
        address = path.name if self.bridge.samefile(os.getcwd()) else str(path)
        reader, writer = await asyncio.wait_for(asyncio.open_unix_connection(address), 3)
        try:
            writer.write(encode(header) + photo)
            await writer.drain()
            reply = json.loads(await asyncio.wait_for(reader.readline(), 88))
            check(reply["id"] == request_id, "Unmatched receipt")
            return reply["status"]
        finally:
            writer.close()
            await writer.wait_closed()

    async def after(self, before, earliest):
        # The one-shot operator socket has closed. Only accept a genuinely
        # newer frame from the same live camera.
        await asyncio.sleep(max(0, earliest - time.monotonic()))
        until = time.monotonic() + 2
        while time.monotonic() < until:
            meta, image = read_frame(self.bridge)
            validate_frame(meta, "real", self.session)
            check(meta["source"] == self.source, "Camera changed")
            if (
                meta["seq"] > before["seq"]
                and meta["stamp"] > before["stamp"]
                and meta["received"] >= earliest
                and meta["sha256"] != before["sha256"]
            ):
                return meta, image
            await asyncio.sleep(0.05)
        raise RuntimeError("No post-trial image")


class Peer:
    """Task terminal side. Nothing in the socket can provide keyboard approvals."""

    def __init__(self, conn, info):
        self.conn = conn
        conn.settimeout(3)
        with conn.makefile("rb") as inp:
            header = inp.readline(LIMIT)
            check(header.endswith(b"\n"), "Invalid request")
            item = json.loads(header)
            check(item["ticket"] == info["ticket"], "Wrong invitation")
            self.request_id = handle(item["id"])
            check(type(item["size"]) is int and 100 < item["size"] <= MAX_BYTES, "Image size")
            image = jpeg(inp.read(item["size"]))
            check(len(image) == item["size"], "Missing image")
        meta = item["frame"]
        check(meta["session"] == info["session"] and meta["source"] in SOURCES, "Wrong camera")
        check(meta["received"] >= info["start"], "Photo predates invitation")
        check(hashlib.sha256(image).hexdigest() == meta["sha256"], "Image mismatch")
        cue = item["cue"]
        check(type(cue) is str and cue.isprintable() and 0 < len(cue.strip()) <= 160, "Invalid cue")
        check(item["label"] in ("HOLD", "TRANSFER"), "Unexpected decision")
        self.hold = item["label"] == "HOLD"
        self.proposal = (
            dict(
                id=self.request_id,
                frame=meta,
                task="pick",
                label=item["label"],
                cue=cue,
                transport="mcp",
                epoch=info["epoch"],
            ),
            image,
        )

    def connected(self):
        # No additional inbound bytes are expected. Readability means EOF
        # or a protocol violation. A dropped client must never start a pick.
        check(not select.select([self.conn], [], [], 0)[0], "Agent disconnected or sent extra data")

    def reply(self, status):
        self.conn.sendall(encode(dict(id=self.request_id, status=status)))


@contextmanager
def invitation(driver):
    check(driver.mode == "real" and driver.with_hands, "Requires commissioned real Dex3")
    meta, _ = read_frame(driver.bridge)
    validate_frame(meta, "real", driver.session)
    key = secrets.token_hex(16)
    path = driver.bridge / (key + ".sock")
    info = dict(
        ticket=key,
        mode=driver.mode,
        session=driver.session,
        epoch=driver.epoch,
        start=time.monotonic(),
    )
    ready = driver.bridge / OFFER
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        try:
            server.listen(1)
            atomic(ready, encode(info))
            yield server, info
        finally:
            ready.unlink(missing_ok=True)
            path.unlink(missing_ok=True)


def receive(session):
    from tasks import idle

    driver = session.d
    check("mcp" in session.options(), "Complete check, teaching and the verified empty run first")
    _, guard, _ = idle(driver)
    check(guard["proof"] == session.proof, "Repeat heartbeat check")
    with invitation(driver) as (server, info):
        print(
            "Waiting for one agent. In camera menu choose m then 3. Enter here cancels.", flush=True
        )
        while True:
            check(time.monotonic() - info["start"] < 180, "Invitation expired")
            ready = select.select([server, sys.stdin], [], [], 0.25)[0]
            if sys.stdin in ready:
                sys.stdin.readline()
                return
            if server in ready:
                conn, _ = server.accept()
                break
    with conn:
        peer = Peer(conn, info)
        check(info["epoch"] == driver.epoch, "Controller changed")
        check(time.monotonic() - info["start"] < 180, "Invitation expired")
        if peer.hold:
            print("Codex chose HOLD. No motion requested.")
            peer.reply("held")
            return
        try:
            completed = session.attempt("pick", peer=peer)
        except BaseException:
            try:
                peer.reply("aborted" if session.aborted else "rejected")
            except OSError:
                pass
            raise
        peer.reply("completed" if completed else "cancelled")
