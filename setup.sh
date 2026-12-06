#!/usr/bin/env bash
# Create a virtual environment with Blender's Python module (bpy) for headless use.
# Usage: ./setup.sh [venv-dir]      (default: .venv next to this script)
#
# bpy 5.x only ships for Python 3.13. If your system has no python3.13
# (e.g. Ubuntu 24.04 ships 3.12), this script uses `uv` to fetch one;
# it installs uv into ~/.local/bin first if needed.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${1:-$HERE/.venv}"

PY="${PYTHON:-}"
if [ -z "$PY" ] && [ -z "${USE_UV:-}" ]; then
  for c in python3.13 python3; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 13))' 2>/dev/null; then
      PY="$c"; break
    fi
  done
fi

if [ -n "$PY" ]; then
  echo "Using $("$PY" --version) at $(command -v "$PY")"
  "$PY" -m venv "$VENV"
  "$VENV/bin/python" -m pip install -q --upgrade pip
  "$VENV/bin/python" -m pip install -q -r "$HERE/requirements.txt"
else
  if ! command -v uv >/dev/null; then
    export PATH="$HOME/.local/bin:$PATH"
  fi
  if ! command -v uv >/dev/null; then
    echo "Python 3.13 not found - installing uv (https://astral.sh/uv) to fetch it..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
  fi
  echo "Creating Python 3.13 environment with uv..."
  uv venv --python 3.13 "$VENV"
  uv pip install --python "$VENV/bin/python" -r "$HERE/requirements.txt"
fi

"$VENV/bin/python" -c 'import bpy; print("bpy", bpy.app.version_string, "ready")'
command -v ffmpeg >/dev/null || echo "note: 'sudo apt install ffmpeg' to encode .mp4/.gif clips (PNG frames work without it)"
echo
echo "Done. Try:"
echo "  cd $HERE"
echo "  .venv/bin/python -m b3d character --spec examples/mascot.json -o out/kicker --preview --clip walk"
