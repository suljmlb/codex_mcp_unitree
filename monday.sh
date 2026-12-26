#!/bin/sh
# Git checkout entry point. The transfer-drive launcher lives in monday/usb/.
set -eu
cd "$(dirname "$0")"
exec sh monday/monday.sh "$@"
