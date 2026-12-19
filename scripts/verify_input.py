"""Inspect the actual Codex model-bound image blocks using a loopback test double."""

import base64
import io
import json
import os
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from actor import ROOT, command
from PIL import Image

from unitree_g1_mcp.contracts import CAMERAS


def run():
    with tempfile.TemporaryDirectory() as tmp:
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
            args = command([str(ROOT / "tests" / "fake.py"), str(tmp)])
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
                    "Observe the robot.",
                ]
            )
            result = subprocess.run(
                args,
                cwd=tmp,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=40,
                env={"PATH": os.environ["PATH"], "HOME": str(tmp), "CODEX_HOME": str(tmp)},
            )
            server.shutdown()
            if result.returncode or len(seen) != 2:
                raise RuntimeError("Codex did not deliver a tool result")
        [blocks] = [i["output"] for i in seen[-1]["input"] if i["type"] == "function_call_output"]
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
