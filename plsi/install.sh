#!/usr/bin/env bash
set -euo pipefail

echo "=== Calerie.ai (PLSI) — 100% Local Installer ==="
INSTALL_DIR="${PLSI_INSTALL_DIR:-$HOME/calerie-plsi}"
PORT="${PLSI_PORT:-8097}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: Python 3 is required. Install it from https://www.python.org/downloads/ and re-run."
  exit 1
fi

if [ ! -d "$INSTALL_DIR/.git" ]; then
  echo "Downloading Calerie PLSI into $INSTALL_DIR..."
  git clone https://github.com/iamflipse/plsi.git "$INSTALL_DIR"
else
  echo "Updating Calerie PLSI in $INSTALL_DIR..."
  git -C "$INSTALL_DIR" pull --ff-only || true
fi

cd "$INSTALL_DIR"
if [ ! -d ".venv" ]; then
  echo "Setting up local Python environment..."
  python3 -m venv .venv
fi

echo "Installing dependencies..."
.venv/bin/pip install -q -r requirements.txt

# Detect total system RAM in GB (macOS or Linux)
RAM_GB=0
if [ "$(uname -s)" = "Darwin" ]; then
  RAM_BYTES=$(sysctl -n hw.memsize 2>/dev/null || echo 0)
  RAM_GB=$((RAM_BYTES / 1073741824))
elif [ -r /proc/meminfo ]; then
  RAM_KB=$(awk '/MemTotal:/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)
  RAM_GB=$((RAM_KB / 1048576))
fi

# Pick the right local AI model for this device's RAM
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
    echo "Ollama found — ensuring recommended local model ($MODEL) is installed..."
    ollama pull "$MODEL" || true
    export PLSI_MODEL="$MODEL"
  else
    echo "Tip: Your device can run '$MODEL' locally. Install Ollama (https://ollama.com) anytime to enable private AI chat & research summaries."
  fi
else
  echo "Running in lightweight Core PLSI mode (no local AI needed — full PhenoAge, lab PDFs, wearables & PubMed)."
fi

# Seed synthetic demo profile on first run so the dashboard isn't empty
if [ ! -f "$INSTALL_DIR/data/vault.sqlite" ]; then
  echo "Loading sample demo profile so you can explore right away..."
  .venv/bin/python -m plsi.cli demo >/dev/null 2>&1 || true
fi

URL="http://127.0.0.1:${PORT}/"
echo ""
echo "Starting Calerie PLSI at $URL (100% private to your device)..."
(sleep 2 && (command -v open >/dev/null 2>&1 && open "$URL" || command -v xdg-open >/dev/null 2>&1 && xdg-open "$URL" || true)) &
exec .venv/bin/python -m plsi.server
