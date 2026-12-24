#!/usr/bin/env bash
set -euo pipefail

# Build the macOS desktop app: frontend/vendor/backend (Python runtime + the Workbench backend), the app icon, then
# electron-builder's .dmg and .zip in frontend/dist. Run on the Mac whose architecture the app is for (arm64 or x64).
#
#   bash frontend/scripts/build-macos.sh                       # the host's architecture
#   HX_UNBOUND_ARCH=x64 bash frontend/scripts/build-macos.sh   # an explicit one

HERE="$(cd "$(dirname "$0")" && pwd -P)"
FRONTEND="$(cd "$HERE/.." && pwd -P)"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "build-macos.sh must run on macOS (Darwin)." >&2
  exit 1
fi

ARCH="${HX_UNBOUND_ARCH:-$(uname -m)}"
case "$ARCH" in
  arm64|aarch64) ARCH="arm64" ;;
  x86_64|amd64) ARCH="x64" ;;
  *) echo "Unsupported architecture: $ARCH" >&2; exit 1 ;;
esac

# 1. The backend bundle: backend/src, the converter, the live HX Edit NAM pieces and its own Python runtime.
python3 "$HERE/bundle-backend.py" --arch "$ARCH" "$@"

# 2. The app icon (electron-builder reads build/icon.icns; build/icon.png is the source).
ICON="$FRONTEND/build/icon.icns"
if [ ! -f "$ICON" ] && [ -f "$FRONTEND/build/icon.png" ]; then
  WORK="$(mktemp -d)"
  SET="$WORK/AppIcon.iconset"
  mkdir -p "$SET"
  for size in 16 32 128 256 512; do
    sips -z "$size" "$size" "$FRONTEND/build/icon.png" --out "$SET/icon_${size}x${size}.png" >/dev/null
    sips -z $((size * 2)) $((size * 2)) "$FRONTEND/build/icon.png" --out "$SET/icon_${size}x${size}@2x.png" >/dev/null
  done
  iconutil -c icns "$SET" -o "$ICON"
  rm -rf "$WORK"
fi

# 3. electron-builder: the .app in frontend/dist/mac-<arch>, its .dmg and .zip.
cd "$FRONTEND"
if [ ! -d node_modules ]; then
  npm install
fi
CSC_IDENTITY_AUTO_DISCOVERY=false npx electron-builder --mac dmg zip --"$ARCH"
