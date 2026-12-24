#!/usr/bin/env bash
set -euo pipefail

APP_VERSION="1.1.0"
APP_NAME="HX Edit Unbound"
FIRMWARE_REPO="https://github.com/andreidevs/helix-lt-nam.git"
FIRMWARE_COMMIT="c94834768546393420692794fdbb27c9cc31d718"
FLOOR_REPO="https://github.com/Suddl3/hx-unbound-floor.git"
ART_REPO="https://github.com/Suddl3/hx-edit-unbound"
ART_TAG="gear-art-2026-11-22"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
# Where the pieces are. A repository checkout keeps the app in backend/ (src/ and platform/), this installer in
# packaging/macos/ and the converter and Floor tools in lib/; an unpacked installer keeps everything beside its
# macos/ scripts (src/, lib/, docs/ ...).
if [ -d "$SCRIPT_DIR/../../backend/src" ]; then
  REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd -P)"
  SOURCE_ROOT="$REPO_ROOT"
  APP_ROOT="$REPO_ROOT/backend"
  SCRIPT_ROOT="$SCRIPT_DIR"
  COMPANION_ROOT="$REPO_ROOT"
elif [ -d "$SCRIPT_DIR/src" ]; then
  SOURCE_ROOT="$SCRIPT_DIR"; APP_ROOT="$SCRIPT_DIR"; SCRIPT_ROOT="$SCRIPT_DIR/macos"; COMPANION_ROOT="$SCRIPT_DIR"
elif [ -d "$SCRIPT_DIR/../src" ]; then
  SOURCE_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"; APP_ROOT="$SOURCE_ROOT"; SCRIPT_ROOT="$SOURCE_ROOT/macos"; COMPANION_ROOT="$SOURCE_ROOT"
else
  echo "Source files (src/) were not found next to setup-macos.sh." >&2
  exit 1
fi

LANG_CHOICE=""
TARGET_DIR="$HOME/Applications/$APP_NAME"
APP_DIR="$HOME/Applications"
CREATE_DESKTOP=""
INSTALL_TRAINING=""
ART_MODE="ask"
T3K_KEY=""
SILENT=0
LAUNCH_AFTER=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --lang) LANG_CHOICE="$(printf '%s' "${2:-fr}" | tr '[:upper:]' '[:lower:]')"; shift 2 ;;
    --dir) TARGET_DIR="${2:-}"; shift 2 ;;
    --app-dir) APP_DIR="${2:-}"; shift 2 ;;
    --desktop) CREATE_DESKTOP=1; shift ;;
    --no-desktop) CREATE_DESKTOP=0; shift ;;
    --training) INSTALL_TRAINING=1; shift ;;
    --no-training) INSTALL_TRAINING=0; shift ;;
    --art) ART_MODE="$(printf '%s' "${2:-ask}" | tr '[:upper:]' '[:lower:]')"; shift 2 ;;
    --key) T3K_KEY="${2:-}"; shift 2 ;;
    --silent|--verysilent) SILENT=1; shift ;;
    --launch) LAUNCH_AFTER=1; shift ;;
    --no-launch) LAUNCH_AFTER=0; shift ;;
    -h|--help)
      cat <<'EOF'
Usage: setup-macos.sh [options]
  --lang fr|en            Installer language (Français / English)
  --dir PATH              Install directory (default: ~/Applications/HX Edit Unbound)
  --app-dir PATH          Where to place HX Edit Unbound.app (default: ~/Applications)
  --desktop / --no-desktop
  --training / --no-training
  --art yes|no|ask
  --key t3k_pub_...|skip
  --silent                Non-interactive install (like Inno Setup /VERYSILENT)
  --launch / --no-launch
EOF
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

if [ -z "$LANG_CHOICE" ]; then
  SYS_LANG="${LANG:-${LC_ALL:-en}}"
  case "$SYS_LANG" in
    fr*|FR*) DEFAULT_LANG="fr" ;;
    *) DEFAULT_LANG="en" ;;
  esac
  if [ "$SILENT" -eq 1 ]; then
    LANG_CHOICE="$DEFAULT_LANG"
  else
    printf '============================================================\n'
    printf '  HX Edit Unbound %s - macOS Installer\n' "$APP_VERSION"
    printf '============================================================\n'
    printf 'Langue / Language: [1] Français  [2] English '
    if [ "$DEFAULT_LANG" = "fr" ]; then printf '[1]: '; else printf '[2]: '; fi
    read -r ans || true
    case "$(printf '%s' "$ans" | tr '[:upper:]' '[:lower:]')" in
      1|fr|f|fran*) LANG_CHOICE="fr" ;;
      2|en|e|eng*) LANG_CHOICE="en" ;;
      "") LANG_CHOICE="$DEFAULT_LANG" ;;
      *) LANG_CHOICE="$DEFAULT_LANG" ;;
    esac
  fi
fi

msg() {
  if [ "$LANG_CHOICE" = "fr" ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi
}
ok() { printf '  OK  %s\n' "$1"; }
skip_msg() { printf '  --  %s\n' "$1"; }
warn_msg() { printf '  !!  %s\n' "$1"; }
stop_setup() {
  printf '\n%s\n' "$1" >&2
  exit 1
}

ask_yes_no() {
  local prompt="$1"
  local def="$2"
  local ans
  if [ "$def" = "y" ]; then
    printf '%s [O/n] : ' "$prompt"
  else
    printf '%s [o/N] : ' "$prompt"
  fi
  read -r ans || true
  ans="$(printf '%s' "$ans" | tr '[:upper:]' '[:lower:]')"
  if [ -z "$ans" ]; then
    [ "$def" = "y" ]
    return
  fi
  case "$ans" in
    y|yes|o|oui) return 0 ;;
    *) return 1 ;;
  esac
}

echo ""
msg "Installation de HX Edit Unbound ($APP_VERSION) pour macOS" \
    "Installing HX Edit Unbound ($APP_VERSION) for macOS"
echo ""

# 1. OS & Architecture check
if [ "$(uname -s)" != "Darwin" ]; then
  stop_setup "$(msg "Cet installeur est prévu pour macOS uniquement." "This installer is intended for macOS only.")"
fi
ARCH="$(uname -m)"
MACOS_VER="$(sw_vers -productVersion 2>/dev/null || echo 'macOS')"
ok "macOS $MACOS_VER ($ARCH)"

# 2. Check HX Edit 3.82 on macOS
HX_RES=""
for candidate in \
  "/Applications/Line6/HX Edit.app/Contents/Resources" \
  "$HOME/Applications/Line6/HX Edit.app/Contents/Resources"; do
  if [ -f "$candidate/HelixModelDefs.bin" ] && [ -f "$candidate/HX_ModelCatalog.bin" ]; then
    HX_RES="$candidate"
    break
  fi
done
if [ -n "$HX_RES" ]; then
  ok "$(msg "HX Edit détecté dans : $HX_RES" "HX Edit found in: $HX_RES")"
else
  warn_msg "$(msg "Line 6 HX Edit 3.82 non trouvé dans /Applications/Line6/HX Edit.app. Installe-le depuis line6.com/software pour utiliser les vraies données HX Edit." "Line 6 HX Edit 3.82 not found in /Applications/Line6/HX Edit.app. Install it from line6.com/software to load real HX Edit data.")"
fi

# 3. Find Python 3.10+ cleanly (without triggering Xcode CLT dialog unnecessarily)
find_python3() {
  local candidates=()
  local framework_bins=""
  local cand
  if command -v python3 >/dev/null 2>&1; then
    cand="$(command -v python3)"
    if [ "$cand" != "/usr/bin/python3" ] || xcode-select -p >/dev/null 2>&1; then
      candidates+=("$cand")
    fi
  fi
  for cand in /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    [ -x "$cand" ] && candidates+=("$cand")
  done
  for cand in /Library/Frameworks/Python.framework/Versions/3.*/bin/python3; do
    [ -x "$cand" ] && candidates+=("$cand")
  done
  for cand in "${candidates[@]:+${candidates[@]}}"; do
    if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
      printf '%s\n' "$cand"
      return 0
    fi
  done
  return 1
}

PYTHON_SYS="$(find_python3 || true)"
if [ -z "$PYTHON_SYS" ]; then
  stop_setup "$(msg "Python 3.10 ou plus récent introuvable. Installe Python depuis https://www.python.org/downloads/macos/ ou via Homebrew (brew install python@3.13)." "Python 3.10 or newer was not found. Install Python from https://www.python.org/downloads/macos/ or with Homebrew (brew install python@3.13).")"
fi
PY_VER="$("$PYTHON_SYS" -c "import sys; print('%d.%d.%d' % sys.version_info[:3])")"
ok "Python $PY_VER ($PYTHON_SYS)"

HAS_GIT=0
if command -v git >/dev/null 2>&1; then
  if [ "$(command -v git)" != "/usr/bin/git" ] || xcode-select -p >/dev/null 2>&1; then
    HAS_GIT=1
    ok "Git ($(git --version))"
  fi
fi
if [ "$HAS_GIT" -eq 0 ]; then
  warn_msg "$(msg "Git absent (utilisé seulement si des dépôts manquent dans le paquet)." "Git not found (only needed if companion folders are not bundled).")"
fi

# 4. Interactive options matching HX-Edit-Unbound.iss
if [ "$SILENT" -eq 0 ]; then
  printf '%s [%s] : ' "$(msg "Dossier d'installation" "Install directory")" "$TARGET_DIR"
  read -r dir_input || true
  if [ -n "$dir_input" ]; then
    TARGET_DIR="${dir_input/#\~/$HOME}"
  fi

  if [ -z "$CREATE_DESKTOP" ]; then
    if ask_yes_no "$(msg "Créer un raccourci sur le Bureau ?" "Create a Desktop shortcut?")" "y"; then
      CREATE_DESKTOP=1
    else
      CREATE_DESKTOP=0
    fi
  fi

  if [ -z "$INSTALL_TRAINING" ]; then
    if ask_yes_no "$(msg "Installer le moteur de conversion NAM facultatif (PyTorch + SciPy + neural-amp-modeler, ~1.4 Go) ?" "Install optional NAM conversion engine (PyTorch + SciPy + neural-amp-modeler, ~1.4 GB download/disk)?")" "n"; then
      INSTALL_TRAINING=1
    else
      INSTALL_TRAINING=0
    fi
  fi
else
  [ -n "$CREATE_DESKTOP" ] || CREATE_DESKTOP=1
  [ -n "$INSTALL_TRAINING" ] || INSTALL_TRAINING=0
  [ "$ART_MODE" != "ask" ] || ART_MODE="no"
  [ -n "$T3K_KEY" ] || T3K_KEY="skip"
  [ -n "$LAUNCH_AFTER" ] || LAUNCH_AFTER=0
fi

# 5. Copy program files to TARGET_DIR
msg "  ..  Copie de HX Edit Unbound vers : $TARGET_DIR" \
    "  ..  Copying HX Edit Unbound to: $TARGET_DIR"
mkdir -p "$TARGET_DIR"
TARGET_REAL="$(cd "$TARGET_DIR" && pwd -P)"
printf '%s\n' "$LANG_CHOICE" > "$TARGET_REAL/.install-lang"

if [ "$SOURCE_ROOT" != "$TARGET_REAL" ]; then
  # A shipped file: beside these scripts (a checkout keeps docs/ and the icons next to packaging/macos) or at the
  # installer's root (an unpacked installer keeps them beside its macos/ scripts).
  find_shipped() {
    local base
    for base in "$SCRIPT_ROOT" "$SOURCE_ROOT"; do
      if [ -f "$base/$1" ]; then printf '%s\n' "$base/$1"; return 0; fi
    done
    return 1
  }

  for item in README-MACOS.md HX-Edit-Unbound.png HX-Edit-Unbound.ico; do
    if shipped="$(find_shipped "$item")"; then
      cp -f "$shipped" "$TARGET_REAL/$item"
    fi
  done

  mkdir -p "$TARGET_REAL/docs"
  for doc in HX-Edit-Unbound-Manual-macOS-EN.pdf HX-Edit-Unbound-Manual-macOS-FR.pdf HX-Edit-Unbound-Manual-EN.pdf HX-Edit-Unbound-Manual-FR.pdf FLOOR-SETUP.md; do
    if shipped="$(find_shipped "docs/$doc")" || shipped="$(find_shipped "docs/guide/$doc")"; then
      cp -f "$shipped" "$TARGET_REAL/docs/$doc"
    fi
  done

  rm -rf "$TARGET_REAL/src"
  mkdir -p "$TARGET_REAL/src"
  (cd "$APP_ROOT/src" && tar --exclude='build' --exclude='__pycache__' --exclude='*.exe' --exclude='*.dll' --exclude='*.pdb' -cf - .) | (cd "$TARGET_REAL/src" && tar -xf -)
  rm -rf "$TARGET_REAL/platform"
  mkdir -p "$TARGET_REAL/platform/macos"
  (cd "$APP_ROOT/platform/macos" && tar --exclude='__pycache__' -cf - .) | (cd "$TARGET_REAL/platform/macos" && tar -xf -)

  mkdir -p "$TARGET_REAL/macos"
  if [ "$SCRIPT_DIR" != "$TARGET_REAL/macos" ]; then
    cp -f "$SCRIPT_DIR/"* "$TARGET_REAL/macos/"
  fi
fi
chmod +x "$TARGET_REAL/macos/"*.sh "$TARGET_REAL/macos/"*.command 2>/dev/null || true

# Copy or clone the companion checkouts (helix-lt-nam & hx-unbound-floor) into the app's lib/ folder
mkdir -p "$TARGET_REAL/lib"
copy_companion() {
  local name="$1"
  local dest="$TARGET_REAL/lib/$name"
  if [ -d "$dest" ] && [ "$APP_ROOT" = "$TARGET_REAL" ]; then
    ok "$name ($(msg "déjà présent" "already present"))"
    return 0
  elif [ -d "$COMPANION_ROOT/lib/$name" ]; then
    rm -rf "$dest"
    mkdir -p "$dest"
    (cd "$COMPANION_ROOT/lib/$name" && tar --exclude='.git' --exclude='build' --exclude='__pycache__' -cf - .) | (cd "$dest" && tar -xf -)
    ok "$name ($(msg "inclus dans le paquet" "from installer package"))"
    return 0
  fi
  return 1
}

if ! copy_companion "helix-lt-nam"; then
  if [ "$HAS_GIT" -eq 1 ]; then
    msg "  ..  Téléchargement de helix-lt-nam..." "  ..  Cloning helix-lt-nam..."
    git clone --quiet "$FIRMWARE_REPO" "$TARGET_REAL/lib/helix-lt-nam"
    git -C "$TARGET_REAL/lib/helix-lt-nam" -c advice.detachedHead=false checkout --quiet "$FIRMWARE_COMMIT"
    ok "helix-lt-nam"
  else
    warn_msg "helix-lt-nam absent et Git indisponible."
  fi
fi

if ! copy_companion "hx-unbound-floor"; then
  if [ "$HAS_GIT" -eq 1 ]; then
    msg "  ..  Téléchargement de hx-unbound-floor..." "  ..  Cloning hx-unbound-floor..."
    git clone --quiet --depth 1 "$FLOOR_REPO" "$TARGET_REAL/lib/hx-unbound-floor" || warn_msg "hx-unbound-floor clone failed."
  else
    warn_msg "hx-unbound-floor absent et Git indisponible."
  fi
fi

# 6. Native macOS Python virtual environment (.venv)
VENV_DIR="$TARGET_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python3"
if [ ! -x "$VENV_PY" ]; then
  msg "  ..  Création de l'environnement Python macOS (.venv)..." \
      "  ..  Creating macOS Python virtual environment (.venv)..."
  "$PYTHON_SYS" -m venv "$VENV_DIR"
fi

if "$VENV_PY" -c "import msgpack, numpy, PIL, sounddevice, soundfile, usb, libusb_package" >/dev/null 2>&1; then
  skip_msg "$(msg "Paquets Python de base déjà installés" "Base Python packages already installed")"
else
  msg "  ..  Installation des paquets Python requis..." \
      "  ..  Installing required Python packages..."
  "$VENV_PY" -m pip install --quiet --upgrade pip || true
  "$VENV_PY" -m pip install --quiet --disable-pip-version-check \
    msgpack==1.2.4 numpy pillow sounddevice==0.5.6 soundfile==0.14.0 pyusb==1.3.1 libusb-package==1.0.30.1
  ok "$(msg "Paquets Python de base installés" "Base Python packages installed")"
fi

if "$VENV_PY" -c "import frida; assert frida.__version__ == '17.5.2'" >/dev/null 2>&1; then
  skip_msg "Frida 17.5.2 OK"
else
  if "$VENV_PY" -m pip install --quiet --disable-pip-version-check frida==17.5.2 >/dev/null 2>&1; then
    ok "Frida 17.5.2"
  else
    warn_msg "$(msg "frida==17.5.2 indisponible pour cette version de Python/macOS ; le mode Workbench reste 100% utilisable." "frida==17.5.2 unavailable for this Python/macOS version; Workbench mode remains fully functional.")"
  fi
fi

# 7. Optional Art pack (matching setup.ps1)
ART_ROOT="$TARGET_DIR/art"
have_art=1
for folder in helix-gear-art/full nam-gear-art/full focus-backgrounds/sources; do
  [ -d "$ART_ROOT/$folder" ] || have_art=0
done
if [ -d "$APP_ROOT/art" ] && [ "$have_art" -eq 0 ]; then
  mkdir -p "$ART_ROOT"
  cp -Rf "$APP_ROOT/art/"* "$ART_ROOT/" 2>/dev/null || true
  have_art=1
fi
if [ "$have_art" -eq 1 ]; then
  skip_msg "$(msg "Art pack déjà présent" "Art pack already present")"
else
  want_art=0
  if [ "$ART_MODE" = "yes" ]; then
    want_art=1
  elif [ "$ART_MODE" = "ask" ]; then
    if ask_yes_no "$(msg "Télécharger les images haute définition (Art pack, ~210 Mo) ?" "Download sharper gear pictures and scenes (~210 MB)?")" "n"; then
      want_art=1
    fi
  fi
  if [ "$want_art" -eq 1 ]; then
    mkdir -p "$ART_ROOT"
    TMP_ART="$(mktemp -d)"
    for pack in helix-gear-art nam-gear-art focus-backgrounds; do
      msg "  ..  Téléchargement de $pack.zip..." "  ..  Downloading $pack.zip..."
      curl -fL --silent --show-error "$ART_REPO/releases/download/$ART_TAG/$pack.zip" -o "$TMP_ART/$pack.zip"
      ditto -xk "$TMP_ART/$pack.zip" "$ART_ROOT"
    done
    rm -rf "$TMP_ART"
    ok "$(msg "Art pack installé" "Art pack installed")"
  else
    skip_msg "$(msg "Art pack ignoré" "Art pack skipped")"
  fi
fi

# 8. Build macOS HX Edit Unbound.app bundle in $APP_DIR
mkdir -p "$APP_DIR"
APP_BUNDLE="$APP_DIR/$APP_NAME.app"
rm -rf "$APP_BUNDLE"
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"

if [ -f "$TARGET_DIR/HX-Edit-Unbound.png" ] && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  ICONSET_TMP="$(mktemp -d)"
  ICONSET_DIR="$ICONSET_TMP/AppIcon.iconset"
  mkdir -p "$ICONSET_DIR"
  for sz in 16 32 128 256 512; do
    sips -z "$sz" "$sz" "$TARGET_DIR/HX-Edit-Unbound.png" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null 2>&1 || true
    dbl=$((sz * 2))
    sips -z "$dbl" "$dbl" "$TARGET_DIR/HX-Edit-Unbound.png" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null 2>&1 || true
  done
  iconutil -c icns "$ICONSET_DIR" -o "$APP_BUNDLE/Contents/Resources/AppIcon.icns" >/dev/null 2>&1 || true
  rm -rf "$ICONSET_TMP"
fi
[ -f "$TARGET_DIR/HX-Edit-Unbound.png" ] && cp -f "$TARGET_DIR/HX-Edit-Unbound.png" "$APP_BUNDLE/Contents/Resources/AppIcon.png"

cat > "$APP_BUNDLE/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>French</string>
  <key>CFBundleDisplayName</key>
  <string>HX Edit Unbound</string>
  <key>CFBundleExecutable</key>
  <string>HX Edit Unbound</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.hxeditunbound.app</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>HX Edit Unbound</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>$APP_VERSION</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>11.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
</dict>
</plist>
EOF

cat > "$APP_BUNDLE/Contents/MacOS/HX Edit Unbound" <<EOF
#!/usr/bin/env bash
exec "$TARGET_DIR/macos/start-macos.sh" --from-app "\$@"
EOF
chmod +x "$APP_BUNDLE/Contents/MacOS/HX Edit Unbound"

# Record install metadata for uninstaller
cat > "$TARGET_DIR/.install-meta" <<EOF
TARGET_DIR=$TARGET_DIR
APP_BUNDLE=$APP_BUNDLE
EOF

# Remove Gatekeeper quarantine from installed files & app bundle
xattr -dr com.apple.quarantine "$TARGET_DIR" "$APP_BUNDLE" >/dev/null 2>&1 || true
codesign --force --deep --sign - "$APP_BUNDLE" >/dev/null 2>&1 || true
ok "$(msg "Application macOS créée : $APP_BUNDLE" "macOS app bundle created: $APP_BUNDLE")"

# 9. Optional Desktop shortcut
if [ "${CREATE_DESKTOP:-0}" -eq 1 ] && [ -d "$HOME/Desktop" ]; then
  rm -rf "$HOME/Desktop/$APP_NAME" "$HOME/Desktop/$APP_NAME.app"
  if command -v osascript >/dev/null 2>&1 && osascript - "$APP_BUNDLE" "$HOME/Desktop" <<'APPLESCRIPT' >/dev/null 2>&1
on run argv
  tell application "Finder"
    make alias file to POSIX file (item 1 of argv) at POSIX file (item 2 of argv)
  end tell
end run
APPLESCRIPT
  then
    ok "$(msg "Raccourci créé sur le Bureau" "Desktop shortcut created")"
  else
    ln -sfn "$APP_BUNDLE" "$HOME/Desktop/$APP_NAME.app"
    ok "$(msg "Lien symbolique créé sur le Bureau" "Desktop symlink created")"
  fi
fi

# 10. Optional NAM training module (matching Inno Setup namtraining task)
if [ "${INSTALL_TRAINING:-0}" -eq 1 ]; then
  bash "$TARGET_DIR/macos/install-nam-training-macos.sh" --base-python "$VENV_PY" --lang "$LANG_CHOICE"
fi

# 11. Optional TONE3000 Publishable Key
SETTINGS_DIR="$HOME/Library/Application Support/HX Edit NAM"
KEY_FILE="$SETTINGS_DIR/tone3000-publishable-key"
if [ "$T3K_KEY" = "skip" ]; then
  skip_msg "$(msg "Clé TONE3000 ignorée" "TONE3000 key left out")"
elif [ -n "$T3K_KEY" ]; then
  case "$T3K_KEY" in
    t3k_pub_*)
      mkdir -p "$SETTINGS_DIR"
      printf '%s' "$T3K_KEY" > "$KEY_FILE"
      ok "$(msg "Clé publique TONE3000 enregistrée" "TONE3000 Publishable Key saved")"
      ;;
    *)
      stop_setup "$(msg "Clé TONE3000 invalide : elle doit commencer par t3k_pub_." "Invalid TONE3000 key: it must start with t3k_pub_.")"
      ;;
  esac
elif [ -f "$KEY_FILE" ]; then
  skip_msg "$(msg "Clé TONE3000 déjà enregistrée" "A TONE3000 key is already saved")"
elif [ "$SILENT" -eq 0 ]; then
  echo ""
  msg "TONE3000 (facultatif) : colle ta clé publique (commence par t3k_pub_, Entrée pour passer) :" \
      "TONE3000 (optional): paste your Publishable Key (starts with t3k_pub_, Enter to skip):"
  read -r entered_key || true
  entered_key="$(printf '%s' "$entered_key" | tr -d '[:space:]')"
  if [ -n "$entered_key" ]; then
    case "$entered_key" in
      t3k_pub_*)
        mkdir -p "$SETTINGS_DIR"
        printf '%s' "$entered_key" > "$KEY_FILE"
        ok "$(msg "Clé publique TONE3000 enregistrée" "TONE3000 Publishable Key saved")"
        ;;
      *)
        warn_msg "$(msg "Format ignoré (doit commencer par t3k_pub_)." "Ignored invalid format (must start with t3k_pub_).")"
        ;;
    esac
  else
    skip_msg "$(msg "Clé TONE3000 ignorée" "TONE3000 key skipped")"
  fi
fi

echo ""
msg "Installation terminée dans : $TARGET_DIR" \
    "Installation complete in: $TARGET_DIR"
msg "Tu peux lancer « HX Edit Unbound » depuis $APP_DIR (ou via Spotlight / Bureau)." \
    "You can launch 'HX Edit Unbound' from $APP_DIR (or via Spotlight / Desktop)."
echo ""

if [ -z "$LAUNCH_AFTER" ] && [ "$SILENT" -eq 0 ]; then
  if ask_yes_no "$(msg "Démarrer HX Edit Unbound maintenant ?" "Launch HX Edit Unbound now?")" "n"; then
    LAUNCH_AFTER=1
  else
    LAUNCH_AFTER=0
  fi
fi

if [ "${LAUNCH_AFTER:-0}" -eq 1 ]; then
  open "$APP_BUNDLE" || bash "$TARGET_DIR/macos/start-macos.sh" --demo
fi
