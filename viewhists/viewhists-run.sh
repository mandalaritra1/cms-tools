#!/usr/bin/env bash
# Self-bootstrapping launcher for viewhists.
#
# On first run (or whenever requirements change) it creates a private virtualenv
# and installs the dependencies; after that it just opens the app. This is what
# the `viewhists` shell alias points at, so `viewhists data*.coffea` Just Works.
#
# Override the base interpreter with $VIEWHISTS_PYTHON if you like.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${VIEWHISTS_VENV:-$HOME/.local/share/viewhists/venv}"
REQ="$HERE/requirements.txt"
STAMP="$VENV/.requirements.sha"

pick_python() {
  if [ -n "${VIEWHISTS_PYTHON:-}" ]; then echo "$VIEWHISTS_PYTHON"; return; fi
  for p in python3.11 python3.12 python3.13 python3; do
    if command -v "$p" >/dev/null 2>&1; then echo "$p"; return; fi
  done
  echo "python3"
}

req_sha="$( (shasum "$REQ" 2>/dev/null || sha1sum "$REQ" 2>/dev/null) | awk '{print $1}')"
need_setup=0
[ -x "$VENV/bin/streamlit" ] || need_setup=1
[ "$(cat "$STAMP" 2>/dev/null || true)" = "$req_sha" ] || need_setup=1

if [ "$need_setup" = 1 ]; then
  PY="$(pick_python)"
  echo "viewhists: first-time setup — building env with $PY (this happens once)…" >&2
  "$PY" -m venv "$VENV"
  "$VENV/bin/python" -m pip install --quiet --upgrade pip
  echo "viewhists: installing dependencies (coffea is large, give it a minute)…" >&2
  "$VENV/bin/python" -m pip install -r "$REQ"
  echo "$req_sha" > "$STAMP"
  echo "viewhists: setup done." >&2
fi

exec "$VENV/bin/python" "$HERE/viewhists" "$@"
