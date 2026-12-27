"""Build the Monday USB folder from an allowlist. No robot, Docker or system install."""

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

PROJECT = Path(__file__).resolve().parents[1]
KIT = PROJECT / "monday"
sys.path.insert(0, str(KIT))

import cache_image  # noqa: E402
import linux_tools  # noqa: E402
import mcp_runtime  # noqa: E402
import offline_image  # noqa: E402
from laptop import ARCHIVE, check_kit  # noqa: E402
from vision import check  # noqa: E402


def download_url(name):
    if name == linux_tools.BINARY + ".tar.gz":
        return "https://github.com/openai/codex/releases/download/rust-v0.180.0/" + name
    package, version = name.split("-")[:2]
    url = f"https://pypi.org/pypi/{package}/{version}/json"
    with urlopen(url, timeout=45) as src:
        files = json.load(src)["urls"]
    return next(
        f["url"]
        for f in files
        if f["filename"] == name and f["digests"]["sha256"] == linux_tools.PINNED[name]
    )


def packages(folder, download):
    tools = folder / "tools"
    if download:
        tools.mkdir(exist_ok=True)
    for name, expected in linux_tools.PINNED.items():
        dest = tools / name
        if not dest.is_file() and download:
            print("Fetching", name, flush=True)
            with tempfile.TemporaryDirectory(dir=tools) as tmp:
                part = Path(tmp) / name
                with urlopen(download_url(name), timeout=120) as src, part.open("wb") as out:
                    shutil.copyfileobj(src, out, 512 * 1024)
                check(offline_image.digest(part) == expected, "Unexpected download " + name)
                part.rename(dest)
        if dest.is_file():
            check(offline_image.digest(dest) == expected, "Damaged file " + name)
        else:
            print("Optional package absent", name)


def build(dest, download=False):
    dest.mkdir(parents=True, exist_ok=True)
    check(
        all(x.name in ("G1-Image", ".DS_Store") for x in dest.iterdir()),
        "Use an empty destination or one containing only G1-Image.",
    )
    check_kit(KIT)
    cache = dest / "G1-Image"
    if download:
        cache_image.Registry().run(cache)
    elif cache.exists():
        offline_image.manifest(cache, full=True)
    if cache.exists():
        packages(cache, download)
        if download or (cache / "tools/mcp").is_dir():
            mcp_runtime.files(cache / "tools/mcp", download)
        else:
            print("Optional MCP runtime absent. Menu m can download it with permission.")
    else:
        print("Small kit only. Setup on the laptop may require downloads.")
    inputs = [
        *sorted(KIT.glob("*.py")),
        *sorted(KIT.glob("*.md")),
        *sorted(KIT.glob("*.sh")),
        KIT / "preview.html",
        KIT / "episode.html",
        KIT / "gait.html",
        KIT / "mcp-linux.json",
        ARCHIVE,
        KIT / "G1-Green-A4.pdf",
        KIT / "can-example.jpg",
        KIT / "G1-Can-Guide.pdf",
        *sorted((KIT / "frames").glob("*.jpg")),
    ]
    check(len(list((KIT / "frames").glob("*.jpg"))) == 6, "Expected six replay images")
    package = PROJECT / "src/unitree_g1_mcp"
    inputs.extend(sorted(package.glob("*.py")))
    for pattern in ("*.txt", "*.jpg"):
        inputs.extend(sorted((package / "guidelines").glob(pattern)))
    with tempfile.TemporaryDirectory(dir=dest) as scratch:
        tmp = Path(scratch)
        arc = tmp / "G1-Monday.zip"
        with zipfile.ZipFile(arc, "w", compression=zipfile.ZIP_DEFLATED) as z:
            # The engineering agent starts in the extracted working directory.
            for name in ("AGENTS.md", "HANDOFF.md"):
                z.write(PROJECT / name, "G1-Monday/" + name)
            z.write(PROJECT / "scripts/system0.py", "G1-Monday/system0.py")
            for path in inputs:
                check(not path.is_symlink(), f"Refusing to package symlink {path}")
                base = PROJECT if package in path.parents else KIT
                entry = Path("G1-Monday") / path.relative_to(base)
                z.write(path, entry, compress_type=zipfile.ZIP_STORED if path == ARCHIVE else None)
        with zipfile.ZipFile(arc) as z:
            check(z.testzip() is None, "Transfer ZIP failed verification")
            z.extractall(tmp)
        (tmp / "G1-Monday.sha256").write_text(offline_image.digest(arc) + "  " + arc.name + "\n")
        for src in (
            KIT / "usb/monday.sh",
            KIT / "usb/START-HERE.txt",
            PROJECT / "HANDOFF.md",
            PROJECT / "output/pdf/G1-Monday-Checklist.pdf",
        ):
            shutil.copyfile(src, tmp / src.name)
        for item in list(tmp.iterdir()):
            item.rename(dest / item.name)
    print("Open a terminal here and run sh monday.sh", dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--download", action="store_true", help="Cache about 10.5 GB for Linux")
    options = parser.parse_args()
    try:
        build(options.destination.resolve(), options.download)
    except (OSError, RuntimeError, ValueError, StopIteration) as exc:
        sys.exit(str(exc) or "Pinned package missing at source")
