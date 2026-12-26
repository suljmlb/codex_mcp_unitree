#!/bin/sh
# Place beside G1-Monday.zip and G1-Image on the transfer drive.
set -eu
umask 077
cd "$(dirname "$0")"
if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != "--check" ]; }; then
    echo "Use sh monday.sh or sh monday.sh --check"
    exit 1
fi
if ! command -v python3 >/dev/null || ! python3 -I -c 'import sys; sys.exit(sys.version_info < (3,9))'; then
    echo "Please ask the laptop owner for Python 3.9 or newer."
    exit 1
fi
work=$(python3 -I -B - <<'PY'
import hashlib
import os
import sys
import tempfile
import zipfile
from pathlib import Path

if os.getuid() == 0:
    sys.exit("Use a normal account without sudo.")
src = Path.cwd()
archive = src / "G1-Monday.zip"
if not archive.is_file() or not (src / "G1-Monday.sha256").is_file():
    sys.exit("Open a terminal in the transfer folder containing G1-Monday.zip and G1-Monday.sha256.")
if hashlib.sha256(archive.read_bytes()).hexdigest() != (src / "G1-Monday.sha256").read_text().split()[0]:
    sys.exit("The small kit failed its transfer check. Copy it from the Mac again.")
home = Path.home()
if not home.is_dir() or "," in str(home):
    sys.exit("Choose a writable local folder without a comma and follow START-HERE.txt for manual setup.")
dest = Path(tempfile.mkdtemp(prefix="G1-lab-", dir=home))
app = dest / "G1-Monday"
with zipfile.ZipFile(archive) as z:
    if any(not name.startswith("G1-Monday/") or ".." in Path(name).parts for name in z.namelist()):
        sys.exit("Unrecognized kit layout")
    z.extractall(dest)
if (src / "G1-Image").is_dir():
    (dest / "G1-Image").symlink_to(src / "G1-Image", target_is_directory=True)
    print("Keep the drive connected for setup. The large NVIDIA files will be read from it.", file=sys.stderr)
else:
    print("G1-Image is absent. Some setup options may need downloads.", file=sys.stderr)
print(app)
PY
)
echo "Your private working folder and logs are in $work"
echo "To reopen this copy, run sh monday.sh inside that working folder."
cd "$work"
exec sh ./monday.sh "$@"
