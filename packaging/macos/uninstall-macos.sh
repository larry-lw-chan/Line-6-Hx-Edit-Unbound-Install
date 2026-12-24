#!/usr/bin/env bash
set -euo pipefail

APP_NAME="HX Edit Unbound"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
DEFAULT_DIR="$HOME/Applications/$APP_NAME"
DEFAULT_APP="$HOME/Applications/$APP_NAME.app"
TARGET_DIR=""
APP_BUNDLE="$DEFAULT_APP"

if [ -f "$SCRIPT_DIR/../.install-meta" ]; then
  TARGET_DIR="$(grep '^TARGET_DIR=' "$SCRIPT_DIR/../.install-meta" | head -n1 | cut -d= -f2- || true)"
  APP_BUNDLE="$(grep '^APP_BUNDLE=' "$SCRIPT_DIR/../.install-meta" | head -n1 | cut -d= -f2- || echo "$DEFAULT_APP")"
elif [ -f "$DEFAULT_DIR/.install-meta" ]; then
  TARGET_DIR="$(grep '^TARGET_DIR=' "$DEFAULT_DIR/.install-meta" | head -n1 | cut -d= -f2- || true)"
  APP_BUNDLE="$(grep '^APP_BUNDLE=' "$DEFAULT_DIR/.install-meta" | head -n1 | cut -d= -f2- || echo "$DEFAULT_APP")"
elif [ -d "$DEFAULT_DIR" ]; then
  TARGET_DIR="$DEFAULT_DIR"
fi

echo "Désinstallation / Uninstalling HX Edit Unbound..."

if [ -d "$APP_BUNDLE" ]; then
  rm -rf "$APP_BUNDLE"
  echo "  OK  Removed $APP_BUNDLE"
fi

if [ -d "$HOME/Applications/$APP_NAME.app" ]; then
  rm -rf "$HOME/Applications/$APP_NAME.app"
fi

if [ -e "$HOME/Desktop/$APP_NAME" ] || [ -L "$HOME/Desktop/$APP_NAME" ]; then
  rm -rf "$HOME/Desktop/$APP_NAME"
fi
if [ -e "$HOME/Desktop/$APP_NAME.app" ] || [ -L "$HOME/Desktop/$APP_NAME.app" ]; then
  rm -rf "$HOME/Desktop/$APP_NAME.app"
fi

if [ -n "$TARGET_DIR" ] && [ -d "$TARGET_DIR" ]; then
  rm -rf "$TARGET_DIR"
  echo "  OK  Removed $TARGET_DIR"
fi

echo ""
echo "Vos données utilisateur dans ~/Library/Application Support/HX Edit NAM ont été conservées."
echo "Your user data in ~/Library/Application Support/HX Edit NAM was kept."
