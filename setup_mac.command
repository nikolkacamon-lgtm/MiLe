#!/bin/zsh
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR"

echo "=== Installing Melody TUI dependencies ==="

if ! command -v brew >/dev/null 2>&1; then
  if [ -x /opt/homebrew/bin/brew ]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  elif [ -x /usr/local/bin/brew ]; then
    eval "$(/usr/local/bin/brew shellenv)"
  else
    echo "Error: Homebrew not found. Install it from https://brew.sh"
    read -k 1 "?Press any key to exit..."
    exit 1
  fi
fi

echo "-> Installing python@3.12, mpv, chafa, and yt-dlp via Homebrew..."
brew install python@3.12 mpv chafa yt-dlp

PYTHON_BIN=""
for candidate in \
  /opt/homebrew/bin/python3.12 \
  /opt/homebrew/bin/python3.11 \
  /opt/homebrew/bin/python3.13 \
  /usr/local/bin/python3.12 \
  /usr/local/bin/python3.11 \
  "$(command -v python3.12 || true)" \
  "$(command -v python3.11 || true)"; do
  if [ -n "$candidate" ] && [ -x "$candidate" ]; then
    PYTHON_BIN="$candidate"
    break
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "Error: Python 3.11+ not found after installation."
  read -k 1 "?Press any key to exit..."
  exit 1
fi

echo "-> Using Python: $PYTHON_BIN"
if [ ! -d "$APP_DIR/.venv" ]; then
  "$PYTHON_BIN" -m venv "$APP_DIR/.venv"
fi

echo "-> Installing Python dependencies from requirements.txt..."
"$APP_DIR/.venv/bin/python" -m pip install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

echo "-> Checking the environment..."
"$APP_DIR/.venv/bin/python" "$APP_DIR/app.py" --doctor || true

echo "-> Running tests..."
"$APP_DIR/.venv/bin/python" -m unittest discover -s "$APP_DIR/tests" -v

echo ""
echo "Done! You can now launch Melody_TUI.command (double-click it or drag it to the Dock)."
read -k 1 "?Press any key to close..."
