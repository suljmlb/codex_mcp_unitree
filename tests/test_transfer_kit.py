"""Check Git and USB layouts without device access, downloads or Docker."""

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_files(kit):
    return subprocess.run(
        [sys.executable, "-B", "-S", "-c", "import laptop; laptop.check_kit(laptop.ROOT)"],
        cwd=kit,
        text=True,
        capture_output=True,
    )


def test_standalone_lab_copy(tmp_path):
    subprocess.run(
        [sys.executable, "-B", "-S", "tools/build_transfer.py", str(tmp_path)],
        cwd=ROOT,
        check=True,
    )
    kit = tmp_path / "G1-Monday"
    with zipfile.ZipFile(tmp_path / "G1-Monday.zip") as archive:
        assert all("runs" not in Path(name).parts for name in archive.namelist())
        for path in ("AGENTS.md", "HANDOFF.md"):
            assert archive.read(f"G1-Monday/{path}") == (ROOT / path).read_bytes()
        for path in ("LIVE_CODEX.md", "SONIC_GEAR.md", "TASKS.md", "ONE_ARM.md", "one_arm.py"):
            assert archive.read(f"G1-Monday/{path}") == (ROOT / "monday" / path).read_bytes()
    for source in (ROOT / "monday", kit):
        result = check_files(source)
        assert result.returncode == 0, result.stderr
    for relative in ("gait.html", "src/unitree_g1_mcp/live_rgb.py", "system0.py"):
        path = kit / relative
        missing = path.rename(path.with_suffix(".missing"))
        result = check_files(kit)
        assert result.returncode != 0 and path.name in result.stderr
        missing.rename(path)
    (kit / "G1-runtime.zip").write_bytes(b"truncated copy")
    result = check_files(kit)
    assert result.returncode != 0 and "damaged G1-runtime.zip" in result.stderr
