#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PLSI_PORT="${PLSI_PORT:-8097}"
FORKCAST_PORT="${FORKCAST_PORT:-8098}"
export FORKCAST_DATA="$DIR/forkcast/data"

mkdir -p "$DIR/forkcast/data" "$DIR/plsi/data"

echo "Starting Forkcast (Meals, Macros/Micros & Steps) on http://127.0.0.1:${FORKCAST_PORT}/"
(cd "$DIR/forkcast" && "$DIR/.venv/bin/uvicorn" server:app --host 127.0.0.1 --port "$FORKCAST_PORT" --log-level warning) &
FORK_PID=$!

cleanup() { kill "$FORK_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

echo "Starting PLSI (Biological Age, Labs & Research) on http://127.0.0.1:${PLSI_PORT}/"
cd "$DIR/plsi"
exec "$DIR/.venv/bin/python" -m plsi.server
