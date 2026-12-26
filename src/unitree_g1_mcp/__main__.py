import argparse
import asyncio
import logging
import os
from pathlib import Path

from mcp.server.stdio import stdio_server

from .audit import Audit
from .backend import Skydive
from .experience import Experience
from .hand import CONDITIONS
from .observations import Blocked
from .server import build
from .session import Session, token


async def serve(
    port: int,
    root: Path,
    sensors_only=False,
    experience=None,
    action_notes=False,
    condition=None,
    grasp_only=False,
    whole_body=False,
):
    backend = Skydive(
        root,
        port,
        expected_run=os.environ.get("G1_PRIVATE_RUN"),
        condition=condition,
        grasp_only=grasp_only,
        whole_body=whole_body,
    )
    audit = Audit(root / "audit" / token())
    session = Session(
        backend,
        audit,
        sensors_only=sensors_only,
        experience=experience,
        action_notes=action_notes,
        condition=condition,
        grasp_only=grasp_only,
        whole_body=whole_body,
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
    parser.add_argument("--dex3-condition", choices=CONDITIONS)
    parser.add_argument("--grasp-only", action="store_true")
    parser.add_argument("--whole-body", action="store_true")
    args = parser.parse_args()
    if args.whole_body and not args.dex3_condition:
        parser.error("--whole-body requires a Dex3 condition")
    if args.grasp_only and not args.dex3_condition:
        parser.error("--grasp-only requires a Dex3 condition")
    if not 1024 <= args.sim_port <= 65535:
        parser.error("Use a port in 1024..65535")
    experience = None
    if args.experience is not None:
        try:
            experience = Experience.load(args.run_root.parent / "experiences", args.experience)
        except (OSError, ValueError):
            parser.error("Invalid or missing experience")
    asyncio.run(
        serve(
            args.sim_port,
            args.run_root,
            args.sensors_only,
            experience,
            args.action_notes,
            args.dex3_condition,
            args.grasp_only,
            args.whole_body,
        )
    )


if __name__ == "__main__":
    main()
