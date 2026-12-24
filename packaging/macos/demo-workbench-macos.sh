#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
# The app's root: this folder in an installed build (src/ beside it), else backend/ of a repository checkout.
if [ -d "$SCRIPT_DIR/src" ]; then
  HERE="$SCRIPT_DIR"
elif [ -d "$SCRIPT_DIR/../../backend/src" ]; then
  HERE="$(cd "$SCRIPT_DIR/../../backend" && pwd -P)"
else
  HERE="$(cd "$SCRIPT_DIR/.." && pwd -P)"
fi

PYTHON_BIN="$HERE/.venv/bin/python3"
if [ ! -x "$PYTHON_BIN" ]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
  else
    echo "HX Edit Unbound is not set up yet. Run packaging/macos/setup-macos.sh first." >&2
    exit 1
  fi
fi

LAUNCHER="$HERE/src/workbench_demo.py"
if [ ! -f "$LAUNCHER" ]; then
  echo "Workbench demo launcher was not found: $LAUNCHER" >&2
  exit 1
fi

ARGS=("$LAUNCHER")
HAS_RES=0
for arg in "$@"; do
  if [ "$arg" = "--resources" ]; then
    HAS_RES=1
  fi
  ARGS+=("$arg")
done

if [ "$HAS_RES" -eq 0 ] && [ -f "/Applications/Line6/HX Edit.app/Contents/Resources/HelixModelDefs.bin" ]; then
  ARGS+=("--resources" "/Applications/Line6/HX Edit.app/Contents/Resources")
fi

export PYTHONPATH="$HERE/src${PYTHONPATH:+:$PYTHONPATH}"
exec "$PYTHON_BIN" "${ARGS[@]}"
