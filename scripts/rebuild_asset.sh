#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/source_env.sh"

ASSET_TYPE="${1:?Usage: bash scripts/rebuild_asset.sh <asset_type> <source_id> [page_no]}"
SOURCE_ID="${2:?Usage: bash scripts/rebuild_asset.sh <asset_type> <source_id> [page_no]}"
PAGE_NO="${3:-1}"

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR:${PYTHONPATH:-}"
python -m app.rebuild_asset "$ASSET_TYPE" "$SOURCE_ID" --page-no "$PAGE_NO"
