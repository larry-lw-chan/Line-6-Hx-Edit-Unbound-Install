#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
if [ -f "$HERE/macos/setup-macos.sh" ]; then
  exec bash "$HERE/macos/setup-macos.sh" "$@"
elif [ -f "$HERE/setup-macos.sh" ]; then
  exec bash "$HERE/setup-macos.sh" "$@"
else
  echo "setup-macos.sh not found in $HERE" >&2
  exit 1
fi
