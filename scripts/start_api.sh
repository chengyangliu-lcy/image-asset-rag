#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/source_env.sh"

if [ -n "${IMAGE_RAG_CONDA_ENV:-}" ]; then
  if ! command -v conda >/dev/null 2>&1; then
    echo "IMAGE_RAG_CONDA_ENV is set but conda is not available in PATH: $IMAGE_RAG_CONDA_ENV" >&2
    exit 1
  fi
  eval "$(conda shell.bash hook)"
  conda activate "$IMAGE_RAG_CONDA_ENV"
fi
export PYTHONNOUSERSITE="${PYTHONNOUSERSITE:-1}"

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR:${PYTHONPATH:-}"
python scripts/check_env.py
echo "API_PID=$$"
echo "API_ADDR=http://${API_HOST:-0.0.0.0}:${API_PORT:-8020}"
echo "API_ROOT=$ROOT_DIR"
exec python -m app.api
