#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
if [ -f "$HERE/macos/uninstall-macos.sh" ]; then
  exec bash "$HERE/macos/uninstall-macos.sh" "$@"
elif [ -f "$HERE/uninstall-macos.sh" ]; then
  exec bash "$HERE/uninstall-macos.sh" "$@"
else
  echo "uninstall-macos.sh not found in $HERE" >&2
  exit 1
fi
