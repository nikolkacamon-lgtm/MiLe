#!/bin/zsh
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

APP_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$APP_DIR" || {
  echo "Directory not found: $APP_DIR"
  read -k 1 "?Press any key to exit..."
  exit 1
}

if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
  echo "Virtual environment not configured yet. Running setup_mac.command..."
  zsh "$APP_DIR/scripts/macos/setup_mac.command"
fi

if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
  echo "Could not find Python 3.11+ in $APP_DIR/.venv"
  read -k 1 "?Press any key to exit..."
  exit 1
fi

"$APP_DIR/.venv/bin/python" -m mile "$@" || {
  echo ""
  echo "Player exited with an error."
  read -k 1 "?Press any key to exit..."
  exit 1
}
