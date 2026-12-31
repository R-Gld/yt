#!/bin/bash
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.claude/skills/clipeur"
ENVDIR="$HOME/.clipeur/venv"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

echo "== Clipeur : installation =="
command -v brew >/dev/null || { echo "Homebrew manque. Installe-le depuis https://brew.sh/fr puis relance."; exit 1; }

PY=""
for v in python3.13 python3.12 python3.14 python3.11; do
  command -v "$v" >/dev/null && { PY="$(command -v "$v")"; break; }
done
[ -n "$PY" ] || { brew install python@3.13; PY="$(brew --prefix)/bin/python3.13"; }

mkdir -p "$HOME/.clipeur"
[ -x "$ENVDIR/bin/python" ] || "$PY" -m venv "$ENVDIR"
"$ENVDIR/bin/python" -m pip install -q --upgrade pip
"$ENVDIR/bin/python" -m pip install -q -r "$SRC/requirements.txt"

rm -rf "$DEST"
mkdir -p "$DEST"
cp -R "$SRC/SKILL.md" "$SRC/LICENSE" "$SRC/THIRD_PARTY_NOTICES.md" "$SRC/assets" "$SRC/scripts" "$DEST/"

"$ENVDIR/bin/python" -I "$DEST/scripts/clipper.py" setup

echo
echo "Ouvre Claude Code et tape : top clips Twitch de la semaine pour <chaîne>"
