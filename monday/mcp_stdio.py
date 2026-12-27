"""Run the project's actual MCP server over stdio with the head RGB backend."""

import argparse
import asyncio
import base64
import logging
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "src" if (HERE / "src/unitree_g1_mcp").is_dir() else HERE.parent / "src"
sys.path[:0] = [str(SOURCE), str(HERE)]


async def serve(bridge, session_id, source, folder, ticket=None, episode=None):
    from mcp.server.stdio import stdio_server
    from mcp_link import Example, Link

    from unitree_g1_mcp.audit import Audit
    from unitree_g1_mcp.physical import PhysicalSession
    from unitree_g1_mcp.server import build

    audit = Audit(folder)
    if episode:
        from live_channel import Client

        from unitree_g1_mcp.live_rgb import LiveRGB

        link = Client(bridge, episode, session_id, source, folder.name, ticket)
        session = LiveRGB(link, audit)
    elif source == "simulation" and not ticket:
        link = Example((HERE / "can-example.jpg").read_bytes())
    else:
        link = Link(bridge, session_id, source, ticket)
    if not episode:
        session = PhysicalSession(link, audit, link.kind)
    app = build(session)
    try:
        async with stdio_server() as (read, write):
            await app.run(read, write, app.create_initialization_options())
    finally:
        if episode:
            link.close()
        audit.write("disconnect", ended=session.ended, uncertain=session.uncertain)


async def check_stdio():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from vision import Feed, check

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        feed = Feed("replay", root)
        frame = (HERE / "frames/02-left.jpg").read_bytes()
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-B", str(Path(__file__).resolve()), "--fixture", tmp, feed.session],
            cwd=tmp,
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            check(names == {"get_task", "observe"}, "Unexpected tools in read-only mode")
            task = await client.call_tool("get_task", {})
            check(not task.isError, "No task")
            feed.accept(0, frame)
            result = await client.call_tool("observe", {})
            check(not result.isError and len(result.content) == 3, "Missing RGB image")
            check(base64.b64decode(result.content[-1].data) == frame, "Changed RGB payload")
            refused = await client.call_tool("pick_and_place", {})
            check(refused.isError, "Replay must never request a transfer")
            print("PASS • Real MCP stdio client and server, head JPEG and read-only restrictions.")
            print("Synthetic picture only. No Codex request or robot connection.")


def main():
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    from mcp_link import handle
    from vision import BRIDGE, check

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--fixture", nargs=2)
    parser.add_argument("--session")
    parser.add_argument("--source")
    parser.add_argument("--run")
    parser.add_argument("--ticket")
    parser.add_argument("--episode", choices=("real", "sim"))
    args = parser.parse_args()
    if args.check:
        asyncio.run(asyncio.wait_for(check_stdio(), timeout=30))
    elif args.fixture:
        check(not args.ticket, "Read only")
        tmp, sid = args.fixture
        asyncio.run(serve(Path(tmp), sid, "replay", Path(tmp) / "audit"))
    else:
        folder = HERE / ("runs/episodes" if args.episode else "runs/mcp") / handle(args.run)
        # Limit every invocation to one stdio server and image budget, even
        # if the client tries to restart the server in the same turn.
        (folder / "claimed").touch(exist_ok=False)
        # Keep Unix socket names short even under a long lab home directory.
        bridge = HERE / "runs/virtual" if args.episode == "sim" else BRIDGE
        if args.source != "simulation":
            os.chdir(bridge)
        asyncio.run(serve(bridge, args.session, args.source, folder, args.ticket, args.episode))


if __name__ == "__main__":
    main()
