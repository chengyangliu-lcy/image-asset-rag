#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/source_env.sh"

INPUT_DIR="${1:-${IMAGE_RAG_INCOMING_ROOT:-$ROOT_DIR/data/incoming}}"

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR:${PYTHONPATH:-}"
python -m app.ingest --input-dir "$INPUT_DIR"
