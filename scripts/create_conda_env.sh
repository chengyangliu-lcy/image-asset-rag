#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/source_env.sh"

ENV_FILE="${1:-$ROOT_DIR/environment.yml}"

if ! command -v conda >/dev/null 2>&1; then
  echo "conda not found in PATH. Please install Conda or initialize it before running this script." >&2
  exit 1
fi

eval "$(conda shell.bash hook)"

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
