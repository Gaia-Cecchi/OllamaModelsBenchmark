#!/usr/bin/env bash
set -euo pipefail

VENV_DIR=".venv"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found in PATH"
  exit 1
fi

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  echo "Creating virtual environment in $VENV_DIR ..."
  python3 -m venv "$VENV_DIR"
else
  echo "Virtual environment already exists in $VENV_DIR"
fi

# No pip dependencies required: keep the environment minimal.
echo "Minimal virtual environment ready: $VENV_DIR/bin/python"
