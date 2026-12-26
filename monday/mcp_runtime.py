"""Private, pinned Linux Python and wheels for the stdio server only."""

import json
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

from offline_image import digest, find_folder
from vision import ROOT, check

MANIFEST = ROOT / "mcp-linux.json"
PACKAGES = json.loads(MANIFEST.read_text())
SERVER = ROOT / "mcp_stdio.py"


def files(folder, allow_download):
    result = {}
    for name, (url, expected) in PACKAGES.items():
        path = folder / url.rsplit("/", 1)[-1]
        if not path.is_file():
            check(allow_download, "Missing MCP file " + name)
            print("Downloading pinned MCP dependency", name, flush=True)
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                part = Path(tmp) / path.name
                with urlopen(url, timeout=100) as src, part.open("wb") as out:
                    shutil.copyfileobj(src, out, 512 * 1024)
                check(digest(part) == expected, "Wrong download " + name)
                part.rename(path)
        check(digest(path) == expected, "Damaged MCP package " + name)
        result[name] = path
    return result


def unpack(packages, dest):
    # Copy regular files only, into a fresh temporary tree. Always invoke
    # python3.11 by its full name, without relying on any archive symlinks.
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        base = Path(tmp)
        with tarfile.open(packages["python"], mode="r:gz") as archive:
            for item in archive:
                name = Path(item.name)
                check(not name.is_absolute() and ".." not in name.parts, "Bad Python archive")
                if not item.isfile():
                    continue
                path = base / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(item) as src, path.open("wb") as out:
                    shutil.copyfileobj(src, out)
        (base / "python/bin/python3.11").chmod(0o700)
        site = base / "python/lib/python3.11/site-packages"
        for name, wheel in packages.items():
            if name == "python":
                continue
            with zipfile.ZipFile(wheel) as z:
                check(not any(".data/" in n for n in z.namelist()), "Unsupported wheel " + name)
                z.extractall(site)
        base.rename(dest)


def runtime(permit):
    parent = ROOT / "runs/laptop"
    parent.mkdir(parents=True, exist_ok=True)
    dest = parent / ("mcp-" + digest(MANIFEST)[:16])
    if platform.system() == "Linux" and platform.machine() in ("amd64", "x86_64"):
        if not dest.exists():
            cache = find_folder()
            if cache and (cache / "tools/mcp").is_dir():
                packages = files(cache / "tools/mcp", False)
            else:
                check(
                    permit("Download the private Linux MCP runtime here (about 50 MB)"), "Cancelled"
                )
                packages = files(parent / "mcp-packages", True)
            unpack(packages, dest)
        exe = dest / "python/bin/python3.11"
    else:
        # Existing development environment on the Mac.
        exe = ROOT.parent / ".venv/bin/python"
        if not exe.is_file():
            exe = Path(sys.executable)
    check(exe.is_file() and os.access(exe, os.X_OK), "MCP Python missing. Check the local disk.")
    return str(exe)
