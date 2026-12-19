"""Inspect the actual Codex model-bound image blocks using a loopback test double."""

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from actor import ROOT, interactive_command, trial_command
from isolation import actor_profile, relay_stream
from PIL import Image
from trial import account_profile

from unitree_g1_mcp.contracts import CAMERAS, TOOLS


def run():
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
        tmp = Path(tmp).resolve()
        seen = []

        class Stub(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                seen.append(json.loads(raw))
                item = (
                    {
                        "id": "fc_1",
                        "type": "function_call",
                        "namespace": "mcp__unitree_g1_sim",
                        "name": "observe",
                        "arguments": "{}",
                        "call_id": "call_1",
                    }
                    if len(seen) == 1
                    else {
                        "type": "message",
                        "role": "assistant",
                        "id": "msg_1",
                        "content": [{"type": "output_text", "text": "ok"}],
                    }
                )
                if len(seen) == 2:
                    [blocks] = [
                        i["output"] for i in seen[1]["input"] if i["type"] == "function_call_output"
                    ]
                    live = json.loads(
                        next(b["text"] for b in blocks if b.get("text", "").startswith("{"))
                    )
                    item = dict(
                        id="fc_2",
                        type="function_call",
                        namespace="mcp__unitree_g1_sim",
                        name="grip",
                        call_id="call_2",
                        arguments=json.dumps(
                            dict(
                                observation_id=live["observation_id"], side="left", position="close"
                            )
                        ),
                    )
                if len(seen) == 3:
                    item = dict(
                        id="ct_3",
                        type="custom_tool_call",
                        namespace="functions",
                        name="exec",
                        call_id="call_3",
                        input="text(ALL_TOOLS.map(t=>t.name))",
                    )
                response = {"id": "resp_" + str(len(seen)), "status": "completed", "output": [item]}
                events = [
                    {
                        "type": "response.created",
                        "response": {"id": response["id"], "status": "in_progress"},
                    },
                    {"type": "response.output_item.done", "output_index": 0, "item": item},
                    {"type": "response.completed", "response": response},
                ]
                stream = "".join(
                    "event: " + e["type"] + "\ndata: " + json.dumps(e) + "\n\n" for e in events
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(stream)))
                self.end_headers()
                self.wfile.write(stream)

        with ThreadingHTTPServer(("127.0.0.1", 0), Stub) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            # Offline only. The CLI receives an empty home, a synthetic MCP,
            # and a network policy permitting just this test double and Unix socket.
            actor = tmp / "empty-home"
            actor.mkdir(mode=0o700)
            profile = actor / "profile"
            profile.mkdir(mode=0o700)
            (actor / "tmp").mkdir(mode=0o700)
            env = {
                "PATH": "/usr/bin:/bin:/usr/sbin",
                "HOME": str(actor),
                "CODEX_HOME": str(profile),
                "TMPDIR": str(actor / "tmp"),
            }
            cli = shutil.which("codex")
            policy = actor_profile(actor, cli).replace(
                'remote tcp "*:443"', f'remote tcp "localhost:{server.server_port}"'
            )
            assert "*:443" not in policy
            prefix = ["/usr/bin/sandbox-exec", "-p", policy, cli]
            address = actor / "mcp.sock"
            relay = ["-U", str(address)]
            interactive_command(relay, actor, env, prefix)  # registration check only
            blank = tmp / "empty-restricted"
            blank.mkdir()
            env["CODEX_HOME"] = str(blank)
            prefix[2] = account_profile(actor, cli, blank).replace(
                'remote tcp "*:443"', f'remote tcp "localhost:{server.server_port}"'
            )
            assert "*:443" not in prefix[2]
            (blank / "installation_id").write_text("ec52e2cc-a603-4546-92c5-343a09ff3e91")
            args = trial_command(relay)
            base = f"http://127.0.0.1:{server.server_port}/v1"
            args.extend(
                [
                    "-c",
                    'model_provider="stub"',
                    "-c",
                    'model_providers.stub.name="stub"',
                    "-c",
                    f'model_providers.stub.base_url="{base}"',
                    "-c",
                    'model_providers.stub.wire_api="responses"',
                    "-c",
                    "features.enable_request_compression=false",
                    "Observe a synthetic test card and close the fake gripper.",
                ]
            )
            fake = [sys.executable, str(ROOT / "tests" / "fake.py"), str(tmp)]
            with relay_stream(address, fake, os.environ.copy()):
                result = subprocess.run(
                    [*prefix, *args[1:]],
                    cwd=actor,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=40,
                    env=env,
                )
            assert (blank / "installation_id").read_text() == "ec52e2cc-a603-4546-92c5-343a09ff3e91"
            server.shutdown()
            if result.returncode or len(seen) != 4:
                raise RuntimeError(
                    "Offline Codex failure " + result.stderr.decode(errors="replace")[-1500:]
                )
        # A raw MCP call can succeed even when the CLI's discovery helper
        # cannot start. Check the list available to the acting model as well.
        result = seen[-1]["input"][-1]
        assert result["type"] == "custom_tool_call_output"
        visible = set(json.loads(result["output"][-1]["text"]))
        public = {"mcp__unitree_g1_sim__" + name for name in TOOLS}
        assert {key for key in visible if key.startswith("mcp__")} == public
        assert not {"exec_command", "write_stdin", "view_image", "web_search"} & visible
        print("PASS model-side discovery of", len(public), "G1 tools")
        assert str(ROOT) not in str(seen)
        [blocks] = [i["output"] for i in seen[1]["input"] if i["type"] == "function_call_output"]
        grip = [i["output"] for i in seen[2]["input"] if i["type"] == "function_call_output"][-1]
        assert "measured_gap_mm" in str(grip), str(grip)[:180]
        assert "CANARY_private" not in str(seen)
        indexes = [i for i, b in enumerate(blocks) if b["type"] == "input_image"]
        assert len(indexes) == 3
        folder = ROOT / "runs" / ("model-input-" + os.urandom(8).hex())
        folder.mkdir(parents=True, mode=0o700)
        for i, cam in zip(indexes, CAMERAS, strict=True):
            assert blocks[i - 1]["text"].startswith(cam + " RGB")
            data = base64.b64decode(blocks[i]["image_url"].split(",", 1)[1], validate=True)
            with Image.open(io.BytesIO(data)) as im:
                assert im.size == (640, 360)
                im.load()
            (folder / f"observe-{cam}.jpg").write_bytes(data)
        (folder / "expected").write_bytes((tmp / "expected").read_bytes())
        print(
            "PASS 3 labeled input_image blocks. Compare visually before reading expected.", folder
        )


if __name__ == "__main__":
    run()
