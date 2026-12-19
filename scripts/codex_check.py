"""Drive the installed Codex MCP client locally. No turns or remote model requests."""

import base64
import json
import os
import select
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from smoke import ROOT, TOOLS, check, simulator

NAME = "unitree-g1-sim"


@contextmanager
def codex(args):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        (home / "config.toml").write_text(
            'model_provider = "offline"\n[model_providers.offline]\nname = "offline"\n'
            'base_url = "http://127.0.0.1:1/v1"\nwire_api = "responses"\n'
            f"[mcp_servers.{NAME}]\ncommand = {json.dumps(sys.executable)}\n"
            f"args = {json.dumps(args)}\nstartup_timeout_sec = 15\ntool_timeout_sec = 60\n"
        )
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "CODEX_HOME": str(home)}
        p = subprocess.Popen(
            ["codex", "app-server", "--stdio"],
            cwd=home,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            bufsize=0,
        )
        count = 0
        buf = bytearray()

        def rpc(method, params):
            nonlocal count
            count += 1
            obj = {"jsonrpc": "2.0", "method": method, "params": params}
            if method != "initialized":
                obj["id"] = count
            p.stdin.write((json.dumps(obj) + "\n").encode())
            if "id" not in obj:
                return
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if b"\n" not in buf:
                    if not select.select([p.stdout], [], [], 1)[0]:
                        continue
                    part = os.read(p.stdout.fileno(), 65536)
                    if not part:
                        raise RuntimeError("Codex exited")
                    buf.extend(part)
                    continue
                end = buf.index(b"\n")
                msg = json.loads(buf[:end])
                del buf[: end + 1]
                if msg.get("id") == count and "method" not in msg:
                    if "error" in msg:
                        raise RuntimeError(msg["error"])
                    return msg["result"]
            raise TimeoutError(method)

        try:
            rpc(
                "initialize",
                {
                    "clientInfo": {"name": "g1-check", "version": "1.0"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            rpc("initialized", {})
            thread = rpc("thread/start", {"cwd": str(home), "ephemeral": True})["thread"]["id"]
            servers = rpc("mcpServerStatus/list", {"threadId": thread, "serverName": NAME})["data"]
            assert len(servers) == 1 and set(servers[0]["tools"]) == set(TOOLS), [
                s["name"] for s in servers
            ]
            print("Codex discovered", len(TOOLS), "tools", flush=True)

            def invoke(tool, **args):
                res = rpc(
                    "mcpServer/tool/call",
                    {"threadId": thread, "server": NAME, "tool": tool, "arguments": args},
                )
                content = res["content"]
                data = json.loads(content[0]["text"])
                assert not res.get("isError"), data
                if "image_order" in data:
                    check(data, content)
                    for name, item in zip(data["image_order"], content[2::2], strict=True):
                        (output / f"{tool + args.get('position', '')}-{name}.jpg").write_bytes(
                            base64.b64decode(item["data"])
                        )
                print(tool, data.get("gap_mm"), flush=True)
                return data

            output = ROOT / "runs" / ("client-" + os.urandom(8).hex())
            output.mkdir(mode=0o700, parents=True)
            print("Client RGB", output, flush=True)
            invoke.output = output
            yield invoke
        finally:
            p.stdin.close()
            try:
                p.wait(timeout=8)
            except subprocess.TimeoutExpired:
                p.terminate()
                p.wait(5)


def live():
    with simulator() as (port, viewer, folder):
        with codex(["-m", "unitree_g1_mcp", "--sim-port", str(port)]) as invoke:
            invoke("get_task")
            first = invoke("observe")
            closed = invoke(
                "grip", observation_id=first["observation_id"], side="left", position="close"
            )
            assert closed["gap_mm"]["left"] < first["gap_mm"]["left"]
            assert viewer.get("/api/state").json()["hands"]["left"]["gap"] < 20
            opened = invoke(
                "grip", observation_id=closed["observation_id"], side="left", position="open"
            )
            assert opened["gap_mm"]["left"] > 80
            rows = invoke("search_history", query="gripper")
            invoke("inspect_history", handle=rows["rows"][0]["handle"])
            end = invoke("done", observation_id=opened["observation_id"])
            assert end["ended"] and end["recording"]["status"] == "saved"
            print("PASS installed Codex client", end["recording"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--cards"]:
        with tempfile.TemporaryDirectory() as tmp:
            with codex([str(ROOT / "tests" / "fake.py"), tmp]) as invoke:
                invoke("observe")
                (invoke.output / "expected").write_bytes((Path(tmp) / "expected").read_bytes())
    else:
        live()
