"""Portable Linux utilities for a fresh lab account. The kit never installs system packages."""

import platform
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

from offline_image import digest, find_folder
from vision import check

PINNED = {
    "codex-x86_64-unknown-linux-musl.tar.gz": "5e71d014a798f154f0bf569f7b3b580b6506ddc3981fadbe8c7947c9bb8ea008",
    "numpy-1.26.4-cp310-cp310-manylinux_2_17_x86_64.manylinux2014_x86_64.whl": "ffa75af20b44f8dba823498024771d5ac50620e6915abac414251bd971b4529f",
    "numpy-1.26.4-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl": "666dbfb6ec68962c033a450943ded891bed2d54e6755e35e5835d63f4f6931d5",
    "numpy-1.26.4-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl": "675d61ffbfa78604709862923189bad94014bef562cc35cf61d3a07bba02a7ed",
    "opencv_python_headless-4.11.0.86-cp37-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl": "0e0a27c19dd1f40ddff94976cfe43066fbbe9dfbb2ec1907d66c19caef42a57b",
}
BINARY = "codex-x86_64-unknown-linux-musl"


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
        archive = available(name)
        if not archive:
            print("Downloading the official Linux CLI 0.180.0", flush=True)
            archive = Path(tmp) / name
            with (
                urlopen(
                    "https://github.com/openai/codex/releases/download/rust-v0.180.0/" + name,
                    timeout=90,
                ) as src,
                archive.open("wb") as dst,
            ):
                shutil.copyfileobj(src, dst)
            check(digest(archive) == PINNED[name], "CLI hash mismatch")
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


def packages():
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
