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
ROOT="$(cd "$HERE/.." && pwd -P)"      # (the folder beside the app: helix-lt-nam, hx-unbound-floor, frontend)

FROM_APP=0
MODE=""
DRY_RUN=0
SAFE=0
TONE_KEY=0
RESOURCES=""
HX_SOURCE=""
EXTRA_ARGS=()

while [ "$#" -gt 0 ]; do
  case "$1" in
    -psn_*)
      shift
      ;;
    --from-app)
      FROM_APP=1
      shift
      ;;
    --demo|--workbench)
      MODE="demo"
      shift
      ;;
    --electron|--desktop)
      MODE="electron"
      shift
      ;;
    --hx-edit|--native)
      MODE="hx-edit"
      shift
      ;;
    --build-app)
      MODE="build-app"
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --safe)
      SAFE=1
      shift
      ;;
    --tone-key)
      TONE_KEY=1
      shift
      ;;
    --resources)
      RESOURCES="${2:-}"
      shift 2
      ;;
    --hx-edit-source)
      HX_SOURCE="${2:-}"
      shift 2
      ;;
    --lt-nam|--hx-nam)
      MODE="hx-edit"
      EXTRA_ARGS+=("$1")
      if [ "$1" = "--hx-nam" ] && [ -n "${2:-}" ]; then
        EXTRA_ARGS+=("$2")
        shift 2
      else
        shift
      fi
      ;;
    -h|--help)
      cat <<'EOF'
Usage: start-macos.sh [--demo | --hx-edit | --build-app | --electron | --tone-key] [--resources PATH] [--hx-edit-source PATH] [--dry-run]
EOF
      exit 0
      ;;
    *)
      EXTRA_ARGS+=("$1")
      shift
      ;;
  esac
done

LANG_CHOICE="fr"
if [ -f "$HERE/.install-lang" ]; then
  LANG_CHOICE="$(tr -d '[:space:]' < "$HERE/.install-lang" || echo fr)"
else
  SYS_LANG="${LANG:-${LC_ALL:-en}}"
  case "$SYS_LANG" in
    fr*|FR*) LANG_CHOICE="fr" ;;
    *) LANG_CHOICE="en" ;;
  esac
fi

msg() {
  if [ "$LANG_CHOICE" = "fr" ]; then printf '%s' "$1"; else printf '%s' "$2"; fi
}

show_alert() {
  local text="$1"
  if command -v /usr/bin/osascript >/dev/null 2>&1; then
    /usr/bin/osascript -e 'on run argv' -e 'display alert "HX Edit Unbound" message (item 1 of argv) as warning' -e 'end run' -- "$text" >/dev/null 2>&1 || true
  fi
  printf '%s\n' "$text" >&2
}

if [ "$TONE_KEY" -eq 1 ]; then
  SETTINGS_DIR="$HOME/Library/Application Support/HX Edit NAM"
  KEY_FILE="$SETTINGS_DIR/tone3000-publishable-key"
  if [ -n "${T3K_PUBLISHABLE_KEY:-}" ]; then
    printf '%s\n' "$(msg "T3K_PUBLISHABLE_KEY est définie et prioritaire sur la clé enregistrée." "T3K_PUBLISHABLE_KEY is set and takes precedence over the saved key.")"
  fi
  if [ -f "$KEY_FILE" ]; then
    printf '%s\n' "$(msg "Une clé publique TONE3000 est enregistrée (sa valeur n'est jamais affichée)." "A saved TONE3000 Publishable Key exists (its value is never displayed).")"
  else
    printf '%s\n' "$(msg "Aucune clé enregistrée actuellement." "No key is currently saved.")"
  fi
  printf '%s\n' "$(msg "Entre une clé commençant par t3k_pub_, Entrée pour laisser inchangé, ou DELETE pour la supprimer :" "Enter a Publishable Key beginning with t3k_pub_, Enter to keep unchanged, or DELETE to remove it:")"
  printf '%s' "$(msg "Clé TONE3000 : " "TONE3000 key: ")"
  read -rs entered_key || true
  printf '\n'
  entered_key="$(printf '%s' "${entered_key:-}" | tr -d '[:space:]')"
  if [ "$entered_key" = "DELETE" ]; then
    rm -f "$KEY_FILE"
    printf '%s\n' "$(msg "Clé TONE3000 enregistrée supprimée." "Saved TONE3000 key removed.")"
    exit 0
  elif [ -z "$entered_key" ]; then
    printf '%s\n' "$(msg "Aucune modification effectuée." "No changes made.")"
    exit 0
  fi
  case "$entered_key" in
    t3k_pub_*)
      mkdir -p "$SETTINGS_DIR"
      umask 077
      printf '%s' "$entered_key" > "$KEY_FILE"
      chmod 600 "$KEY_FILE" 2>/dev/null || true
      printf '%s\n' "$(msg "Clé publique TONE3000 enregistrée localement (sa valeur n'est pas affichée)." "TONE3000 Publishable Key saved locally (its value is not displayed).")"
      exit 0
      ;;
    *)
      printf '%s\n' "$(msg "Refusé : entre uniquement une clé publique commençant par t3k_pub_ (jamais une clé secrète)." "Not saved: enter only a Publishable Key beginning with t3k_pub_ (never a Secret Key).")" >&2
      exit 1
      ;;
  esac
fi

PYTHON_BIN="$HERE/.venv/bin/python3"
if [ ! -x "$PYTHON_BIN" ]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
  else
    show_alert "$(msg "HX Edit Unbound n'est pas encore configuré. Lance d'abord setup-macos.sh." "HX Edit Unbound is not set up yet. Run setup-macos.sh first.")"
    exit 1
  fi
fi

ARCH="$(uname -m)"
HX_RES_DEFAULT="/Applications/Line6/HX Edit.app/Contents/Resources"
if [ -n "$RESOURCES" ]; then
  HX_RES="$RESOURCES"
elif [ -f "$HX_RES_DEFAULT/HelixModelDefs.bin" ]; then
  HX_RES="$HX_RES_DEFAULT"
elif [ -f "$HOME/Applications/Line6/HX Edit.app/Contents/Resources/HelixModelDefs.bin" ]; then
  HX_RES="$HOME/Applications/Line6/HX Edit.app/Contents/Resources"
else
  HX_RES=""
fi

if [ -z "$MODE" ]; then
  if [ "$FROM_APP" -eq 1 ] && command -v /usr/bin/osascript >/dev/null 2>&1; then
    if [ "$ARCH" = "arm64" ] && [ -d "/Applications/Line6/HX Edit.app" ]; then
      OPT_WB="$(msg "Workbench (Navigateur)" "Workbench (Browser)")"
      OPT_HX="$(msg "HX Edit NAM (Apple Silicon)" "HX Edit NAM (Apple Silicon)")"
      OPT_CANCEL="$(msg "Annuler" "Cancel")"
      PROMPT="$(msg "Choisis le mode à démarrer :\n\n• Workbench : éditeur hors ligne complet dans ton navigateur.\n• HX Edit NAM : lance HX Edit avec NAM & TONE3000 (Helix branché en USB, Apple Silicon uniquement)." "Choose what to launch:\n\n• Workbench: offline editor in your browser.\n• HX Edit NAM: launches HX Edit with NAM & TONE3000 (Helix on USB, Apple Silicon only).")"
      CHOICE="$(/usr/bin/osascript - "$PROMPT" "$OPT_CANCEL" "$OPT_HX" "$OPT_WB" <<'APPLESCRIPT' 2>/dev/null || echo ""
on run argv
  set r to display dialog (item 1 of argv) with title "HX Edit Unbound" buttons {item 2 of argv, item 3 of argv, item 4 of argv} default button (item 4 of argv)
  return button returned of r
end run
APPLESCRIPT
)"
      if [ "$CHOICE" = "$OPT_WB" ]; then
        MODE="demo"
      elif [ "$CHOICE" = "$OPT_HX" ]; then
        MODE="hx-edit"
      else
        exit 0
      fi
    else
      MODE="demo"
    fi
  else
    MODE="demo"
  fi
fi

if [ "$MODE" = "electron" ]; then
  for APP in "/Applications/HX Edit Unbound.app" "$HOME/Applications/HX Edit Unbound.app" \
             "$ROOT/frontend/dist/mac/HX Edit Unbound.app" "$ROOT/frontend/dist/mac-arm64/HX Edit Unbound.app"; do
    if [ -d "$APP" ]; then
      if [ "$DRY_RUN" -eq 1 ]; then
        echo "Would open: $APP"
        exit 0
      fi
      exec open "$APP"
    fi
  done
  ELECTRON_DIR="$ROOT/frontend"
  if [ -d "$ELECTRON_DIR" ] && [ -x "$ELECTRON_DIR/node_modules/.bin/electron" ] && command -v node >/dev/null 2>&1; then
    if [ "$DRY_RUN" -eq 1 ]; then
      echo "Would start: $ELECTRON_DIR/node_modules/.bin/electron $ELECTRON_DIR"
      exit 0
    fi
    exec "$ELECTRON_DIR/node_modules/.bin/electron" "$ELECTRON_DIR"
  fi
  show_alert "$(msg "L'application de bureau n'est pas installée. Construis-la avec frontend/scripts/build-macos.sh ou installe HX Edit Unbound.app dans /Applications." "The desktop app is not installed. Build it with frontend/scripts/build-macos.sh or put HX Edit Unbound.app in /Applications.")"
  exit 1
fi

if [ "$MODE" = "demo" ]; then
  DEMO_ARGS=("$HERE/src/workbench_demo.py" "--port" "8765")
  if [ -n "$HX_RES" ]; then
    DEMO_ARGS+=("--resources" "$HX_RES")
  fi
  if [ "$DRY_RUN" -eq 1 ]; then
    echo "Would start: $PYTHON_BIN ${DEMO_ARGS[*]}"
    exit 0
  fi
  if [ -z "$HX_RES" ]; then
    show_alert "$(msg "Ressources HX Edit 3.82 introuvables. Installe Line 6 HX Edit 3.82 dans /Applications/Line6/HX Edit.app ou lance demo-workbench-macos.sh --resources <chemin>." "HX Edit 3.82 resources were not found. Install Line 6 HX Edit 3.82 in /Applications/Line6/HX Edit.app or pass --resources.")"
    exit 1
  fi
  if [ "$FROM_APP" -eq 1 ] && command -v /usr/bin/osascript >/dev/null 2>&1; then
    LOG_FILE="/tmp/hx-edit-unbound-workbench.log"
    export PYTHONPATH="$HERE/src${PYTHONPATH:+:$PYTHONPATH}"
    "$PYTHON_BIN" "${DEMO_ARGS[@]}" --no-browser >"$LOG_FILE" 2>&1 &
    SERVER_PID=$!
    cleanup() {
      kill "$SERVER_PID" >/dev/null 2>&1 || true
    }
    trap cleanup EXIT INT TERM
    sleep 1
    if ! kill -0 "$SERVER_PID" >/dev/null 2>&1; then
      ERR_TAIL="$(tail -n 15 "$LOG_FILE" 2>/dev/null || true)"
      show_alert "$(msg "Le serveur Workbench s'est arrêté :\n" "Workbench server stopped:\n")$ERR_TAIL"
      exit 1
    fi
    open "http://127.0.0.1:8765/" || true
    BTN_OPEN="$(msg "Ouvrir navigateur" "Open Browser")"
    BTN_STOP="$(msg "Arrêter" "Stop Server")"
    TITLE_MSG="$(msg "HX Edit Unbound Workbench tourne sur http://127.0.0.1:8765/\n\nGarde cette fenêtre ouverte pendant ton utilisation, puis clique sur Arrêter pour fermer proprement." "HX Edit Unbound Workbench is running at http://127.0.0.1:8765/\n\nKeep this dialog open while editing, then click Stop Server to quit cleanly.")"
    while kill -0 "$SERVER_PID" >/dev/null 2>&1; do
      ACTION="$(/usr/bin/osascript - "$TITLE_MSG" "$BTN_STOP" "$BTN_OPEN" <<'APPLESCRIPT' 2>/dev/null || echo "$BTN_STOP"
on run argv
  set r to display dialog (item 1 of argv) with title "HX Edit Unbound — Workbench" buttons {item 2 of argv, item 3 of argv} default button (item 3 of argv)
  return button returned of r
end run
APPLESCRIPT
)"
      if [ "$ACTION" = "$BTN_OPEN" ]; then
        open "http://127.0.0.1:8765/" || true
      else
        break
      fi
    done
    exit 0
  else
    export PYTHONPATH="$HERE/src${PYTHONPATH:+:$PYTHONPATH}"
    exec "$PYTHON_BIN" "${DEMO_ARGS[@]}" "${EXTRA_ARGS[@]:+${EXTRA_ARGS[@]}}"
  fi
fi

if [ "$MODE" = "build-app" ]; then
  export PYTHONPATH="$HERE/src${PYTHONPATH:+:$PYTHONPATH}"
  BUILD_ARGS=("$HERE/src/build-macos.py")
  if [ -n "$HX_SOURCE" ]; then
    BUILD_ARGS+=("$HX_SOURCE")
  elif [ -d "/Applications/Line6/HX Edit.app" ]; then
    BUILD_ARGS+=("/Applications/Line6/HX Edit.app")
  fi
  for CONVERTER_DIR in "$HERE/helix-lt-nam" "$ROOT/helix-lt-nam"; do
    if [ -d "$CONVERTER_DIR/.git" ]; then
      BUILD_ARGS+=("--firmware-checkout" "$CONVERTER_DIR")
      break
    fi
  done
  if [ "$DRY_RUN" -eq 1 ]; then
    echo "Would start: $PYTHON_BIN ${BUILD_ARGS[*]}"
    exit 0
  fi
  exec "$PYTHON_BIN" "${BUILD_ARGS[@]}"
fi

if [ "$ARCH" != "arm64" ]; then
  show_alert "$(msg "Le lanceur natif HX Edit NAM macOS est prévu uniquement pour Mac Apple Silicon (arm64). Utilise le mode Workbench (--demo) sur Mac Intel." "The native macOS HX Edit NAM launcher requires Apple Silicon (arm64). Use Workbench mode (--demo) on Intel Macs.")"
  exit 1
fi

APP_BUNDLE="$HERE/src/build/HX Edit NAM.app"
if [ -d "$APP_BUNDLE" ]; then
  if [ "$DRY_RUN" -eq 1 ]; then
    echo "Would open: $APP_BUNDLE"
    exit 0
  fi
  exec open "$APP_BUNDLE"
fi

MAC_ARGS=("$HERE/src/start-hx-edit-nam-macos.py")
if [ -n "$HX_SOURCE" ]; then
  MAC_ARGS+=("--hx-edit-source" "$HX_SOURCE")
fi
if [ "${#EXTRA_ARGS[@]}" -gt 0 ]; then
  MAC_ARGS+=("${EXTRA_ARGS[@]}")
fi
if [ "$DRY_RUN" -eq 1 ]; then
  echo "Would start: $PYTHON_BIN ${MAC_ARGS[*]}"
  exit 0
fi

export PYTHONPATH="$HERE/src${PYTHONPATH:+:$PYTHONPATH}"
exec "$PYTHON_BIN" "${MAC_ARGS[@]}"
