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

INPUT_DIR="${1:-${IMAGE_RAG_INCOMING_ROOT:-$ROOT_DIR/data/incoming}}"

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR:${PYTHONPATH:-}"
python -m app.ingest --input-dir "$INPUT_DIR"
