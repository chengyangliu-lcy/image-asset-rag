#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# shellcheck disable=SC1091
source "$ROOT_DIR/scripts/source_env.sh"

resolve_runtime_path() {
  local path="$1"
  if [[ "$path" = /* ]]; then
    printf '%s\n' "$path"
  else
    printf '%s\n' "$ROOT_DIR/$path"
  fi
}

API_PID_FILE="$(resolve_runtime_path "${API_PID_FILE:-logs/api.pid}")"
API_LOG_FILE="$(resolve_runtime_path "${API_LOG_FILE:-logs/api.log}")"

if [ -n "${IMAGE_RAG_CONDA_ENV:-}" ]; then
  if ! command -v conda >/dev/null 2>&1; then
    echo "IMAGE_RAG_CONDA_ENV is set but conda is not available in PATH: $IMAGE_RAG_CONDA_ENV" >&2
    exit 1
  fi
  # Conda activation hooks may probe optional variables that are unset.
  set +u
  eval "$(conda shell.bash hook)"
  conda activate "$IMAGE_RAG_CONDA_ENV"
  set -u
fi
export PYTHONNOUSERSITE="${PYTHONNOUSERSITE:-1}"

cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR:${PYTHONPATH:-}"
python scripts/check_env.py

is_project_api_process() {
  local pid="$1"
  local process_cwd
  local command_line

  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  [ "$pid" -ne "$$" ] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  [ -r "/proc/$pid/cmdline" ] || return 1

  process_cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
  [ "$process_cwd" = "$ROOT_DIR" ] || return 1

  command_line="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  [[ "$command_line" == *"-m app.api"* ]]
}

stop_api_process() {
  local pid="$1"
  local attempt

  echo "Stopping previous API process: PID=$pid"
  kill "$pid" 2>/dev/null || true
  for attempt in {1..50}; do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "Previous API process stopped: PID=$pid"
      return 0
    fi
    sleep 0.1
  done

  if is_project_api_process "$pid"; then
    echo "Previous API process did not exit after 5s; sending SIGKILL: PID=$pid" >&2
    kill -KILL "$pid" 2>/dev/null || true
  fi
}

if [ -f "$API_PID_FILE" ]; then
  previous_pid="$(tr -cd '0-9' < "$API_PID_FILE")"
  if is_project_api_process "$previous_pid"; then
    stop_api_process "$previous_pid"
  else
    echo "Removing stale API PID file: $API_PID_FILE"
  fi
  rm -f "$API_PID_FILE"
fi

# Compatibility with processes started by the old foreground script, which did
# not write a PID file. Only match app.api processes whose cwd is this project.
for process_dir in /proc/[0-9]*; do
  process_pid="${process_dir##*/}"
  if is_project_api_process "$process_pid"; then
    stop_api_process "$process_pid"
  fi
done

mkdir -p "$(dirname "$API_PID_FILE")" "$(dirname "$API_LOG_FILE")"

{
  echo
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting Image Asset RAG API"
  echo "API_ADDR=http://${API_HOST:-0.0.0.0}:${API_PORT:-8020}"
  echo "API_ROOT=$ROOT_DIR"
} >> "$API_LOG_FILE"

nohup python -m app.api >> "$API_LOG_FILE" 2>&1 < /dev/null &
api_pid=$!
printf '%s\n' "$api_pid" > "$API_PID_FILE"

sleep 2
if ! kill -0 "$api_pid" 2>/dev/null; then
  rm -f "$API_PID_FILE"
  echo "API failed during startup; recent log output:" >&2
  tail -n 40 "$API_LOG_FILE" >&2 || true
  exit 1
fi

echo "API started in background."
echo "API_PID=$api_pid"
echo "API_ADDR=http://${API_HOST:-0.0.0.0}:${API_PORT:-8020}"
echo "API_PID_FILE=$API_PID_FILE"
echo "API_LOG_FILE=$API_LOG_FILE"
