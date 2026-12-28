#!/bin/sh
# Open the camera and laptop console without launching any motor controller.
set -eu
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3,9))'; then
    echo "The laptop needs Python 3.9 or later. Ask the machine owner to provide Python 3."
    exit 1
fi
if [ "${1:-}" = "--native" ] && [ -f native.py ]; then
    shift
    exec python3 -B native.py "$@"
fi

# Ubuntu's ROS and OpenCV packages target system Python. An auto-activated
# Conda base can hide them. Only fall back for host checks and camera menus.
host_python=python3
case "${1:-}" in
    ""|--check|--lite)
        if [ "${CONDA_DEFAULT_ENV:-}" = base ] && [ -z "${VIRTUAL_ENV:-}" ] &&
           [ -x /usr/bin/python3 ] &&
           ! python3 -B -c 'import cv2, numpy' 2>/dev/null &&
           /usr/bin/python3 -B -c 'import sys, cv2, numpy; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
            host_python=/usr/bin/python3
        fi
        ;;
esac
if [ "${1:-}" = "--lite" ]; then
    shift
    exec "$host_python" -B lite.py "$@"
fi
if [ ! -f laptop.py ] && [ -f lite.py ]; then
    exec "$host_python" -B lite.py "$@"
fi
if [ -x .vision/bin/python ]; then
    exec .vision/bin/python -B laptop.py "$@"
fi
exec "$host_python" -B laptop.py "$@"
