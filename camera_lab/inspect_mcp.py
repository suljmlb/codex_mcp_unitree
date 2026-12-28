"""Run the kit's inspection server on a private, one-use RGB bridge."""

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))
from mcp_link import handle
from mcp_stdio import serve
from vision import ROOT

if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", required=True)
    parser.add_argument("--source", required=True, choices=["ssh"])
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    folder = ROOT / "runs/mcp" / handle(args.run)
    (folder / "claimed").touch(exist_ok=False)
    asyncio.run(serve(folder / "view", handle(args.session), "ssh", folder))
