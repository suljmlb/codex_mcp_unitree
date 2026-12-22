import argparse
import asyncio
import logging
import os
from pathlib import Path

from mcp.server.stdio import stdio_server

from .audit import Audit
from .backend import Skydive
from .experience import Experience
from .observations import Blocked
from .server import build
from .session import Session, token


async def serve(port: int, root: Path, sensors_only=False, experience=None, action_notes=False):
    backend = Skydive(root, port, expected_run=os.environ.get("G1_PRIVATE_RUN"))
    audit = Audit(root / "audit" / token())
    session = Session(
        backend, audit, sensors_only=sensors_only, experience=experience, action_notes=action_notes
    )
    app = build(session)
    try:
        async with stdio_server() as (read, write):
            await app.run(read, write, app.create_initialization_options())
    finally:
        try:
            audit.write(
                "disconnect",
                run=backend.identity["run"] if backend.identity else None,
                ended=session.ended,
                uncertain=session.uncertain,
            )
        except Blocked:
            pass
        await backend.close()


def main():
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description="Simulated G1 stdio MCP")
    parser.add_argument("--sim-port", type=int, default=8771)
    parser.add_argument(
        "--run-root", type=Path, default=Path(__file__).resolve().parents[2] / "runs"
    )
    parser.add_argument("--sensors-only", action="store_true")
    parser.add_argument(
        "--action-notes", action="store_true", help="Require public motion captions"
    )
    parser.add_argument("--experience", help="Local name of one exported experience")
    args = parser.parse_args()
    if not 1024 <= args.sim_port <= 65535:
        parser.error("Use a port in 1024..65535")
    experience = None
    if args.experience is not None:
        try:
            experience = Experience.load(args.run_root.parent / "experiences", args.experience)
        except (OSError, ValueError):
            parser.error("Invalid or missing experience")
    asyncio.run(
        serve(args.sim_port, args.run_root, args.sensors_only, experience, args.action_notes)
    )


if __name__ == "__main__":
    main()
