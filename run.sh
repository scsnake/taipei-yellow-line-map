#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PORT:-18765}"

echo "Serving Taipei & New Taipei Parking Map at: http://127.0.0.1:${PORT}/"
echo "For HTTPS mobile GPS testing, serve behind an HTTPS tunnel or deploy via GitHub Pages."
echo ""

exec uv run --directory "${ROOT_DIR}/data-collection" python -m http.server "${PORT}" --directory "${ROOT_DIR}/web" --bind 127.0.0.1
