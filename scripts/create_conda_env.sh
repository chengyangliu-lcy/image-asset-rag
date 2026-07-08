#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/source_env.sh"

ENV_FILE="${1:-$ROOT_DIR/environment.yml}"

if ! command -v conda >/dev/null 2>&1; then
  if [ -f "/home/music/miniconda3/etc/profile.d/conda.sh" ]; then
    # shellcheck disable=SC1091
    source "/home/music/miniconda3/etc/profile.d/conda.sh"
  else
    echo "conda not found. Please install Miniconda or source conda.sh first." >&2
    exit 1
  fi
fi

ENV_NAME="$(python - <<PY
from pathlib import Path
import re
text = Path("$ENV_FILE").read_text(encoding="utf-8")
match = re.search(r"^name:\\s*(\\S+)\\s*$", text, re.M)
print(match.group(1) if match else "image-asset-rag")
PY
)"

if conda env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  echo "Updating existing conda env: $ENV_NAME"
  conda env update -n "$ENV_NAME" -f "$ENV_FILE" --prune
else
  echo "Creating conda env: $ENV_NAME"
  conda env create -f "$ENV_FILE"
fi

echo
echo "Activate with:"
echo "  conda activate $ENV_NAME"
