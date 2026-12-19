import base64
import http.client
import json
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path

console = Path.home() / "Desktop/unitree_skydive"
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
origin = f"http://127.0.0.1:{port}"


def request(path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        if body is None:
            conn.request("GET", "/api/" + path)
        else:
            conn.request(
                "POST",
                "/api/" + path,
                json.dumps(body),
                {"Content-Type": "application/json", "Origin": origin},
            )
        r = conn.getresponse()
        raw = r.read()
        if r.status != 200:
            raise RuntimeError((path, r.status))
        return (
            json.loads(raw) if r.getheader("Content-Type").startswith("application/json") else raw
        )
    finally:
        conn.close()


def wait(read, ready, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if child.poll() is not None:
            raise RuntimeError("Simulator exited")
        try:
            data = read()
        except ConnectionRefusedError:
            time.sleep(0.1)
            continue
        if ready(data):
            return data
        time.sleep(0.06)
    raise TimeoutError("No matching observation")


with tempfile.TemporaryDirectory(prefix="g1-mcp-probe-") as root:
    token = "local probe " + secrets.token_hex(12)
    (Path(root) / "task.txt").write_text(token)
    child = subprocess.Popen(["./run", "--port", str(port), "--storage", root], cwd=console)
    try:

        def state():
            return request("state")

        first = wait(state, lambda s: s.get("task") == token, 45)
        ep = first["episode"]
        assert first["benchmark"] == "bottle" and not first["busy"]

        def act(kind, **params):
            before = state()
            if before["task"] != token or before["episode"] != ep or before["busy"]:
                raise RuntimeError("Wrong simulator or busy")
            n = request("action", {"type": kind, **params})["sequence"]
            s = wait(state, lambda x: not x["busy"] and x["sequence"] >= n)
            assert s["episode"] == ep and s["sequence"] == n and s["lastCommand"] == kind
            assert s["result"]["status"] == "ok" and not s["fault"] and not s["fallen"]
            return s

        def views(after):
            c = wait(
                lambda: request("cameras"), lambda x: x.get("episode") == ep and x["time"] >= after
            )
            assert set(c["images"]) == {"head", "left_wrist", "right_wrist"}
            for blob in c["images"].values():
                assert base64.b64decode(blob, validate=True).startswith(bytes.fromhex("ffd8"))
            return c["time"]

        views(first["time"])
        assert request("record", {"enabled": True})["recording"]["status"] == "recording"
        moved = act("grip", side="left", closure=1)
        assert moved["hands"]["left"]["gap"] < first["hands"]["left"]["gap"]
        stamp = views(moved["time"])
        act("grip", side="left", closure=0)
        h = wait(lambda: request("history?q=gripper&offset=0"), lambda x: x["count"] > 0)
        key = h["rows"][0]["id"]
        assert request(f"photo?episode={ep}&id={key}&camera=head")[:2] == bytes.fromhex("ffd8")
        end = act("done")
        assert (
            end["paused"] and end["completion"]["declaredDone"] and not end["completion"]["passed"]
        )
        saved = wait(state, lambda x: x["recording"]["status"] == "saved")
        assert saved["recording"]["frames"] > 0 and request("recording")[4:8] == b"ftyp"
        print(
            "PASS",
            len(moved["angles"]),
            "joints, 3 JPEGs at",
            stamp,
            "s, history, clip and negative Done",
        )
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=20)
