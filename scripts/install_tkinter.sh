#!/usr/bin/env bash
set -euo pipefail

ALLOW_SUDO_PROMPT="${ALLOW_SUDO_PROMPT:-0}"

if python3 - <<'PY' >/dev/null 2>&1
import tkinter
PY
then
  echo "tkinter already installed"
  exit 0
fi

echo "tkinter not found: trying automatic installation..."

install_with_pm() {
  local cmd="$1"
  local package="$2"

  if [[ "$(id -u)" -eq 0 ]]; then
    eval "$cmd update -y"
    eval "$cmd install -y $package"
    return 0
  fi

  if command -v sudo >/dev/null 2>&1; then
    if [[ "$ALLOW_SUDO_PROMPT" == "1" ]]; then
      eval "sudo $cmd update -y"
      eval "sudo $cmd install -y $package"
      return 0
    fi
    if sudo -n true >/dev/null 2>&1; then
      eval "sudo $cmd update -y"
      eval "sudo $cmd install -y $package"
      return 0
    fi
  fi

  return 1
}

if command -v apt-get >/dev/null 2>&1; then
  if ! install_with_pm "apt-get" "python3-tk"; then
    echo "Insufficient permissions to install python3-tk automatically."
    echo "Run manually: sudo apt-get update && sudo apt-get install -y python3-tk"
    exit 1
  fi
elif command -v dnf >/dev/null 2>&1; then
  if ! install_with_pm "dnf" "python3-tkinter"; then
    echo "Insufficient permissions to install python3-tkinter automatically."
    echo "Run manually: sudo dnf install -y python3-tkinter"
    exit 1
  fi
elif command -v pacman >/dev/null 2>&1; then
  if [[ "$(id -u)" -eq 0 ]]; then
    pacman -Sy --noconfirm tk
  elif command -v sudo >/dev/null 2>&1; then
    if [[ "$ALLOW_SUDO_PROMPT" == "1" ]]; then
      sudo pacman -Sy --noconfirm tk
    elif sudo -n true >/dev/null 2>&1; then
      sudo pacman -Sy --noconfirm tk
    else
      echo "Insufficient permissions to install tk automatically."
      echo "Run manually: sudo pacman -Sy tk"
      exit 1
    fi
  else
    echo "Insufficient permissions to install tk automatically."
    echo "Run manually: sudo pacman -Sy tk"
    exit 1
  fi
else
  echo "Package manager not supported for automatic setup."
  echo "Install tkinter manually and run npm run setup:all again"
  exit 1
fi

if python3 - <<'PY' >/dev/null 2>&1
import tkinter
PY
then
  echo "tkinter installed successfully"
else
  echo "Installation completed but tkinter is still not importable."
  exit 1
fi
