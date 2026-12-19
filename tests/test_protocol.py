"""Start the installed module over stdio, including malformed data and clean EOF."""

import asyncio
import json
import sys
from pathlib import Path

import pytest
from fake import SECRET
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from unitree_g1_mcp.contracts import READS, TOOLS


@pytest.mark.parametrize("readonly", [True, False])
async def test_offline(tmp_path, readonly):
    args = ["-m", "unitree_g1_mcp", "--run-root", str(tmp_path)]
    if readonly:
        args.append("--sensors-only")
    params = StdioServerParameters(command=sys.executable, args=args, cwd=tmp_path)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        init = await client.initialize()
        assert init.capabilities.resources is None and init.capabilities.prompts is None
        listing = await client.list_tools()
        assert SECRET not in listing.model_dump_json()
        assert {t.name for t in listing.tools} == (READS if readonly else set(TOOLS))
        for name, arguments, code in [
            ("observe", {}, "simulator_unavailable"),
            ("get_task", {}, "simulator_unavailable"),
            ("observe", {"private": SECRET}, "invalid_arguments"),
            ("cell", {"code": SECRET}, "invalid_arguments"),
            (
                "grip",
                {"side": "left", "position": "close", "observation_id": "a" * 32},
                "invalid_arguments" if readonly else "stale_observation",
            ),
        ]:
            res = await client.call_tool(name, arguments)
            assert res.isError and SECRET not in res.model_dump_json()
            assert json.loads(res.content[0].text)["error"] == code
    log = next(tmp_path.glob("audit/*/events.jsonl")).read_text()
    assert SECRET not in log and '"event": "disconnect"' in log


async def test_fake_stdio(tmp_path):
    params = StdioServerParameters(
        command=sys.executable, args=[str(Path(__file__).with_name("fake.py")), str(tmp_path)]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        a = await client.call_tool("observe", {})
        assert len(a.content) == 7 and SECRET not in a.model_dump_json()
        obs = json.loads(a.content[0].text)
        b = await client.call_tool(
            "grip", dict(side="left", position="close", observation_id=obs["observation_id"])
        )
        assert len(b.content) == 7 and SECRET not in b.model_dump_json()
        assert json.loads(b.content[0].text)["gap_mm"]["left"] == 6


async def test_malformed_and_eof(tmp_path):
    p = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "unitree_g1_mcp",
        "--run-root",
        str(tmp_path),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    }
    p.stdin.write((json.dumps(init) + "\n").encode())
    await p.stdin.drain()
    assert "result" in json.loads(await asyncio.wait_for(p.stdout.readline(), 5))
    stdout, stderr = await asyncio.wait_for(
        p.communicate(("malformed" + SECRET + "\n").encode()), 6
    )
    assert SECRET.encode() not in stdout + stderr and p.returncode == 0


def test_docs_are_current():
    from scripts.reference import DOCS, render

    for name, text in render().items():
        assert (DOCS / name).read_text() == text
