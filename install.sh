#!/usr/bin/env bash
set -euo pipefail

echo "=== Calerie.ai (PLSI + Forkcast) — 100% Local Installer ==="
INSTALL_DIR="${CALERIE_DIR:-$HOME/calerie-suite}"
PLSI_PORT="${PLSI_PORT:-8097}"
FORKCAST_PORT="${FORKCAST_PORT:-8098}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: Python 3 is required. Install it from https://www.python.org/downloads/ and re-run."
  exit 1
fi

if [ ! -d "$INSTALL_DIR/.git" ]; then
  echo "Downloading Calerie Suite into $INSTALL_DIR..."
  git clone https://github.com/iamflipse/calerie-suite.git "$INSTALL_DIR"
else
  echo "Updating Calerie Suite in $INSTALL_DIR..."
  git -C "$INSTALL_DIR" pull --ff-only || true
fi

cd "$INSTALL_DIR"
if [ ! -d ".venv" ]; then
  echo "Creating local Python environment..."
  python3 -m venv .venv
fi

echo "Installing dependencies..."
.venv/bin/pip install -q -r requirements.txt

# Detect RAM in GB (macOS / Linux)
RAM_GB=0
if [ "$(uname -s)" = "Darwin" ]; then
  RAM_BYTES=$(sysctl -n hw.memsize 2>/dev/null || echo 0)
  RAM_GB=$((RAM_BYTES / 1073741824))
elif [ -r /proc/meminfo ]; then
  RAM_KB=$(awk '/MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)
  RAM_GB=$((RAM_KB / 1048576))
fi

MODEL=""
if [ "$RAM_GB" -ge 32 ]; then
  MODEL="qwen2.5:14b"
elif [ "$RAM_GB" -ge 16 ]; then
  MODEL="qwen2.5:7b"
elif [ "$RAM_GB" -ge 8 ]; then
  MODEL="llama3.2:3b"
fi

echo "Detected ~${RAM_GB} GB RAM."
if [ -n "$MODEL" ]; then
  if command -v ollama >/dev/null 2>&1; then
    echo "Ollama found — pulling recommended local model ($MODEL)..."
    ollama pull "$MODEL" || true
    export PLSI_MODEL="$MODEL"
  else
    echo "Tip: Your device can run '$MODEL' locally. Install Ollama (https://ollama.com) anytime for private AI chat & photo meal logging."
  fi
else
  echo "Running in Core mode (no AI needed — full PhenoAge, lab PDFs, Forkcast meals/steps & PubMed)."
fi

if [ ! -f "$INSTALL_DIR/plsi/data/vault.sqlite" ]; then
  echo "Loading sample demo profile so you can explore right away..."
  (cd "$INSTALL_DIR/plsi" && "$INSTALL_DIR/.venv/bin/python" -m plsi.cli demo >/dev/null 2>&1 || true)
fi

URL="http://127.0.0.1:${PLSI_PORT}/"
echo ""
echo "Opening Calerie PLSI ($URL) and Forkcast (http://127.0.0.1:${FORKCAST_PORT}/)..."
(sleep 2 && (command -v open >/dev/null 2>&1 && open "$URL" || command -v xdg-open >/dev/null 2>&1 && xdg-open "$URL" || true)) &
exec "$INSTALL_DIR/start.sh"
