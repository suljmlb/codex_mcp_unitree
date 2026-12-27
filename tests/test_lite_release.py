"""Run the published lightweight kit in isolation, including a removable destination."""

import csv
import subprocess
import sys
import zipfile
from pathlib import Path

from tools import build_lite


def test_lite_archive_matches_allowlist():
    assert build_lite.RELEASE.stat().st_size < 200_000
    with zipfile.ZipFile(build_lite.RELEASE) as archive:
        assert archive.namelist() == ["G1-Lite/" + name for name in build_lite.FILES]
        for entry in archive.namelist():
            name = entry.removeprefix("G1-Lite/")
            assert "runs" not in Path(name).parts
            assert archive.read(entry) == (build_lite.KIT / name).read_bytes()


def test_standalone_lite(tmp_path):
    with zipfile.ZipFile(build_lite.RELEASE) as archive:
        archive.extractall(tmp_path / "Clean kit")
    kit = tmp_path / "Clean kit/G1-Lite"
    drive = tmp_path / "USB storage"
    flags = ["--terminal-only", "--out", str(drive)]
    result = subprocess.run(
        ["sh", "monday.sh", "--lite", *flags],
        cwd=kit,
        capture_output=True,
        text=True,
        input="q\n",
        timeout=10,
    )
    assert result.returncode and "Output folder unavailable" in result.stderr
    assert not drive.exists()
    drive.mkdir()
    result = subprocess.run(
        [sys.executable, "-B", "-S", "lite.py", *flags],
        cwd=kit,
        capture_output=True,
        text=True,
        input="2\n\n5\n4\n180\ny\ny\nn\ny\n177\n3\n6\n4\ny\ny\ny\ny\nn\nn\n9\nq\n",
        timeout=10,
        check=True,
    )
    assert "Could not finish" not in result.stdout
    assert not (kit / "runs").exists()
    records = drive / "G1-Lite-runs"
    assert len(list(records.glob("*/head.jpg"))) == 1
    with (records / "scores.csv").open() as stream:
        photo, turn, transfer = csv.DictReader(stream)
    assert photo["source"] == "replay"
    assert turn["source"] == transfer["source"] == "practice"
    assert "turn error -3°" in turn["summary"]
    assert "Successful placement" in transfer["summary"]
