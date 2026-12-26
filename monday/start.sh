#!/bin/sh
# Run from any directory, even from an extracted ZIP without execute permission.
set -eu
cd "$(dirname "$0")"
if [ -x .vision/bin/python ]; then
    exec .vision/bin/python -B g1.py "$@"
fi
exec python3 -B g1.py "$@"
