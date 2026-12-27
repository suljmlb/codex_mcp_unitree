"""Portable Linux utilities for a fresh lab account. The kit never installs system packages."""

import json
import platform
import shutil
import sys
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.request import urlopen

from offline_image import digest, find_folder
from vision import ROOT, check

DOWNLOADS = json.loads((ROOT / "linux-tools.json").read_text())
PINNED = {name: sha for name, (url, sha) in DOWNLOADS.items()}
BINARY = "codex-x86_64-unknown-linux-musl"


def fetch(path, url, expected):
    """Publish only verified files. A second run reuses completed downloads."""
    if path.is_file() and digest(path) == expected:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        print("Downloading", path.name, flush=True)
        try:
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                part = Path(tmp) / path.name
                with urlopen(url, timeout=120) as src, part.open("wb") as dst:
                    progress = 8 * 1024 * 1024
                    while block := src.read(512 * 1024):
                        dst.write(block)
                        if dst.tell() >= progress:
                            print("  Received", dst.tell() // 1048576, "MiB", flush=True)
                            progress += 8 * 1024 * 1024
                    if src.headers.get("Content-Length") and dst.tell() != int(
                        src.headers["Content-Length"]
                    ):
                        raise OSError("Incomplete download")
                check(digest(part) == expected, "Download checksum mismatch for " + path.name)
                part.replace(path)
            return path
        except OSError as exc:
            if attempt == 2:
                raise RuntimeError(f"Could not download {path.name}: {exc}") from exc
            print("  Retrying interrupted download", path.name, flush=True)
            time.sleep(2**attempt)


def cache_tools(folder, download):
    for name, (url, expected) in DOWNLOADS.items():
        dest = folder / name
        if download:
            fetch(dest, url, expected)
        elif dest.is_file():
            check(digest(dest) == expected, "Damaged file " + name)
        else:
            print("Optional package absent", name)


def available(filename):
    folder = find_folder()
    if folder is None:
        return None
    p = folder / "tools" / filename
    if not p.is_file():
        return None
    check(digest(p) == PINNED[filename], "Damaged package. Copy " + filename + " again.")
    return p


def install_cli(work):
    """Use the verified local binary or the same pinned official Linux release."""
    check(
        platform.system() == "Linux" and platform.machine() == "x86_64",
        "Use an installed CLI on this platform",
    )
    name = BINARY + ".tar.gz"
    folder = work / "cli/bin"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        archive = available(name) or fetch(work / "packages" / name, *DOWNLOADS[name])
        path = Path(tmp) / "codex"
        with tarfile.open(archive, "r:gz") as tar:
            member = next(
                (x for x in tar if x.isfile() and x.name in (BINARY, "./" + BINARY)), None
            )
            check(member is not None, "Unexpected Codex archive layout")
            with tar.extractfile(member) as src, path.open("wb") as out:
                shutil.copyfileobj(src, out)
        path.chmod(0o700)
        path.replace(folder / "codex")


def packages(download_to=None):
    if (
        platform.system() != "Linux"
        or platform.machine() != "x86_64"
        or sys.implementation.name != "cpython"
    ):
        return []
    abi = f"cp{sys.version_info.major}{sys.version_info.minor}"
    names = [
        name
        for name in PINNED
        if name.endswith(".whl") and (f"-{abi}-{abi}-" in name or "-cp37-abi3-" in name)
    ]
    if len(names) != 2:
        return []
    paths = [available(name) for name in names]
    if download_to is not None:
        return [
            path or fetch(download_to / name, *DOWNLOADS[name]) for path, name in zip(paths, names)
        ]
    return paths if all(paths) else []


def unpack_wheels(work, files):
    """Only the two pinned Linux wheels, which use root package layouts."""
    check(
        len(files) == 2
        and all(p.name.endswith(".whl") and digest(p) == PINNED[p.name] for p in files),
        "Unexpected vision packages",
    )
    target = work / ("vision-" + sys.implementation.cache_tag)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            for path in files:
                with zipfile.ZipFile(path) as z:
                    check(not any(".data/" in n for n in z.namelist()), "Unsupported wheel layout")
                    z.extractall(tmp)
            Path(tmp).rename(target)
    return target
