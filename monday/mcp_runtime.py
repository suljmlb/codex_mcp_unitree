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

from linux_tools import fetch
from offline_image import digest, find_folder
from vision import ROOT, check

MANIFEST = ROOT / "mcp-linux.json"
PACKAGES = json.loads(MANIFEST.read_text())
SERVER = ROOT / "mcp_stdio.py"


def files(folder, allow_download):
    result = {}
    for name, (url, expected) in PACKAGES.items():
        path = folder / url.rsplit("/", 1)[-1]
        if allow_download:
            fetch(path, url, expected)
        else:
            check(path.is_file(), "Missing MCP file " + name)
            check(digest(path) == expected, "Damaged MCP package " + name)
        result[name] = path
    return result


def unpack(packages, dest, *, version="3.11"):
    # Copy regular files only, into a fresh temporary tree. Always invoke
    # the selected interpreter by its full name, without relying on any archive symlinks.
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
        (base / f"python/bin/python{version}").chmod(0o700)
        site = base / f"python/lib/python{version}/site-packages"
        for name, wheel in packages.items():
            if name == "python":
                continue
            with zipfile.ZipFile(wheel) as z:
                for entry in z.namelist():
                    if ".data/" in entry:
                        # Native cmeel wheels include optional command-line tools.
                        check(
                            ".data/scripts/" in entry or ".data/data/share/man/" in entry,
                            "Unsupported wheel " + name,
                        )
                        continue
                    z.extract(entry, site)
        base.rename(dest)


def runtime(permit):
    parent = ROOT / "runs/laptop"
    parent.mkdir(parents=True, exist_ok=True)
    dest = parent / ("mcp-" + digest(MANIFEST)[:16])
    if platform.system() == "Linux" and platform.machine() in ("amd64", "x86_64"):
        if not dest.exists():
            cache = find_folder()
            cache_ready = cache and all(
                (cache / "tools/mcp" / url.rsplit("/", 1)[-1]).is_file()
                for url, _ in PACKAGES.values()
            )
            if cache_ready:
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
