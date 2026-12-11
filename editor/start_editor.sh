#!/usr/bin/env bash
set -euo pipefail
PORT="${1:-8765}"
DIR="$(cd "$(dirname "$0")" && pwd)"
echo "Avvio Wolfmoon3D Map Editor su http://localhost:${PORT}/wolfmoon_editor.html"
echo "Premi Ctrl+C per fermare il server."
if command -v xdg-open >/dev/null 2>&1; then
  (sleep 0.6 && xdg-open "http://localhost:${PORT}/wolfmoon_editor.html" >/dev/null 2>&1) &
fi
cd "$DIR"
exec python3 "$DIR/editor_server.py" "$PORT"
