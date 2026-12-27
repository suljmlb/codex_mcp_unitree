"""Reproducible, source-only G1 Lite release. No credentials, local runs or controller assets."""

import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
KIT = PROJECT / "monday"
RELEASE = PROJECT / "output/G1-Lite.zip"
FILES = """
LITE.md monday.sh lite.py launcher.py g1.py benchmarks.py course.py results.py targets.py
preview.py preview.html vision.py head_capture.py probe.py gear_ros.py
frames/01-right.jpg frames/02-left.jpg frames/03-absent.jpg
frames/04-left-again.jpg frames/05-right-again.jpg frames/06-ready.jpg
""".split()


def build(target):
    with zipfile.ZipFile(target, "w") as z:
        for name in FILES:
            source = KIT / name
            if source.is_symlink() or not source.resolve().is_relative_to(KIT):
                raise ValueError(f"Unexpected source file {name}")
            item = zipfile.ZipInfo("G1-Lite/" + name)
            item.external_attr = 0o100644 << 16
            z.writestr(item, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)


if __name__ == "__main__":
    build(RELEASE)
    print(RELEASE, RELEASE.stat().st_size, "bytes")
