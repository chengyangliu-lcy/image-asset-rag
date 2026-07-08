#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/source_env.sh"

SAMPLE_DIR="$ROOT_DIR/data/incoming/schematic/CHM-10-30-001"
JSON_SRC="/home/music/.codex/attachments/09d9cd72-2393-47ea-a61f-6779a2d8c259/编码：CHM-10-30-001.json"
PNG_SRC="/home/music/.codex/attachments/040e0d4f-f92e-40d1-b915-38fc25f8a3d4/编码：CHM-10-30-001_p001.png"

mkdir -p "$SAMPLE_DIR"
cp -f "$JSON_SRC" "$SAMPLE_DIR/asset.json"
cp -f "$PNG_SRC" "$SAMPLE_DIR/image.png"

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR:${PYTHONPATH:-}"

# Demo mode uses deterministic hash vectors so the pipeline can be smoke-tested
# even when the local Torch/CUDA embedding environment is unavailable.
export IMAGE_RAG_EMBED_BACKEND="${IMAGE_RAG_EMBED_BACKEND:-hash}"
export IMAGE_RAG_ALLOW_HASH_EMBEDDING="${IMAGE_RAG_ALLOW_HASH_EMBEDDING:-true}"

python -m app.ingest --input-dir "$ROOT_DIR/data/incoming"

cat <<EOF

Demo data ingested.

Start API:
  bash scripts/start_api.sh

Search:
  curl -s http://localhost:${API_PORT:-8020}/search \\
    -H 'Content-Type: application/json' \\
    -d '{"query":"TM1640 LED驱动 3.3V转5V通讯","top_k":5,"asset_type":"schematic"}'

Image URL pattern:
  ${PUBLIC_BASE_URL:-http://localhost:8020}${ASSET_URL_PREFIX:-/assets}/schematic/CHM-10-30-001/p001.png
EOF
