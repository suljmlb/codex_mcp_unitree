#!/bin/sh
# Open the camera and laptop console without launching any motor controller.
set -eu
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3,9))'; then
    echo "The laptop needs Python 3.9 or later. Ask the machine owner to provide Python 3."
    exit 1
fi
if [ -x .vision/bin/python ]; then
    exec .vision/bin/python -B laptop.py "$@"
fi
exec python3 -B laptop.py "$@"
