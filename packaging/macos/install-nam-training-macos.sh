#!/usr/bin/env bash
set -euo pipefail

BASE_PYTHON=""
LANG_CHOICE="fr"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --base-python)
      BASE_PYTHON="${2:-}"
      shift 2
      ;;
    --lang)
      LANG_CHOICE="${2:-fr}"
      shift 2
      ;;
    -h|--help)
      cat <<'EOF'
Usage: install-nam-training-macos.sh [--base-python PATH] [--lang fr|en]
Install optional PyTorch + SciPy + Neural Amp Modeler packages for NAM Light/Lighter conversions.
EOF
      exit 0
      ;;
    *)
      if [ -z "$BASE_PYTHON" ]; then
        BASE_PYTHON="$1"
        shift
      else
        echo "Unknown option: $1" >&2
        exit 2
      fi
      ;;
  esac
done

msg() {
  if [ "$LANG_CHOICE" = "fr" ]; then
    printf '%s\n' "$1"
  else
    printf '%s\n' "$2"
  fi
}

test_nam_training_python() {
  local py="$1"
  [ -x "$py" ] || return 1
  "$py" -c "import torch, scipy, importlib.util as u; assert u.find_spec('nam')" >/dev/null 2>&1
}

APP_SUPPORT="$HOME/Library/Application Support"
TRAINER_ROOT="$APP_SUPPORT/NAMPlugin/Trainer"

if [ -d "$TRAINER_ROOT" ]; then
  for dir in "$TRAINER_ROOT"/py*; do
    [ -d "$dir" ] || continue
    for candidate in "$dir/bin/python3" "$dir/bin/python"; do
      if test_nam_training_python "$candidate"; then
        msg "Un environnement NAM Training compatible est déjà installé : $candidate" \
            "A compatible NAM training Python is already installed: $candidate"
        exit 0
      fi
    done
  done
fi

TRAINING_ROOT="$APP_SUPPORT/HX Edit NAM/Training"
TRAINING_PY="$TRAINING_ROOT/bin/python3"

if [ ! -x "$TRAINING_PY" ]; then
  if [ -z "$BASE_PYTHON" ]; then
    SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
    # The app's Python: backend/.venv in a repository checkout, else the .venv around the installed macos/ scripts.
    for CANDIDATE_ROOT in "$SCRIPT_DIR/../.." "$SCRIPT_DIR/.."; do
      if [ -x "$CANDIDATE_ROOT/backend/.venv/bin/python3" ]; then
        BASE_PYTHON="$CANDIDATE_ROOT/backend/.venv/bin/python3"
        break
      elif [ -x "$CANDIDATE_ROOT/.venv/bin/python3" ]; then
        BASE_PYTHON="$CANDIDATE_ROOT/.venv/bin/python3"
        break
      fi
    done
    if [ -z "$BASE_PYTHON" ] && command -v python3 >/dev/null 2>&1; then
      BASE_PYTHON="$(command -v python3)"
    fi
  fi
  if [ -z "$BASE_PYTHON" ] || [ ! -x "$BASE_PYTHON" ]; then
    msg "Python de base introuvable : $BASE_PYTHON" \
        "The application Python was not found: $BASE_PYTHON" >&2
    exit 1
  fi
  mkdir -p "$APP_SUPPORT/HX Edit NAM"
  "$BASE_PYTHON" -m venv "$TRAINING_ROOT"
fi

if test_nam_training_python "$TRAINING_PY"; then
  msg "Le moteur de conversion NAM est déjà prêt : $TRAINING_PY" \
      "NAM training is already ready: $TRAINING_PY"
  exit 0
fi

msg "Installation de PyTorch, SciPy et Neural Amp Modeler (connexion Internet requise, quelques minutes)..." \
    "Installing PyTorch, SciPy and neural-amp-modeler (Internet connection required, may take several minutes)..."

"$TRAINING_PY" -m pip install --upgrade pip >/dev/null 2>&1 || true
"$TRAINING_PY" -m pip install torch scipy neural-amp-modeler

if ! test_nam_training_python "$TRAINING_PY"; then
  msg "Échec de la vérification des imports du moteur NAM Training." \
      "The installed NAM training environment did not pass its import check." >&2
  exit 1
fi

msg "Moteur de conversion NAM prêt : $TRAINING_PY" \
    "NAM training is ready: $TRAINING_PY"
