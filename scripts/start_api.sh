#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/source_env.sh"

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR:${PYTHONPATH:-}"
python scripts/check_env.py
echo "API_PID=$$"
echo "API_ADDR=http://${API_HOST:-0.0.0.0}:${API_PORT:-8020}"
echo "API_ROOT=$ROOT_DIR"
exec python -m app.api
