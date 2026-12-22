#!/usr/bin/env bash
# Start the Stocks dashboard (:8765) and Cross Asset Monitor (:8787) on one host.
#
# Default RAM_MODE=embed builds RAM with EMBED_BASE=/cross-asset/ and runs the
# production server on 8787 (matches the Stocks /cross-asset/ reverse proxy).
# Set RAM_MODE=dev for Vite dev (needs ram_proxy JS/CSS rewrites on the LAN).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DASH1_RAM_DIR="${DASH1_RAM_DIR:-}"
RAM_MODE="${RAM_MODE:-embed}"
EMBED_BASE="${EMBED_BASE:-/cross-asset/}"
RAM_PORT="${RAM_PORT:-8787}"

if [[ -z "$DASH1_RAM_DIR" ]]; then
  for candidate in "$REPO_ROOT/../Dash1/risk-asset-monitor" "$REPO_ROOT/../risk-asset-monitor"; do
    if [[ -f "$candidate/package.json" ]]; then
      DASH1_RAM_DIR="$candidate"
      break
    fi
  done
fi

if [[ -z "$DASH1_RAM_DIR" || ! -f "$DASH1_RAM_DIR/package.json" ]]; then
  echo "Set DASH1_RAM_DIR to your Dash1 risk-asset-monitor checkout (see README)." >&2
  exit 1
fi

export RISK_ASSET_MONITOR_URL="${RISK_ASSET_MONITOR_URL:-http://127.0.0.1:${RAM_PORT}}"

cd "$DASH1_RAM_DIR"

if ! command -v npm >/dev/null; then
  echo "npm is required to start RAM in $DASH1_RAM_DIR" >&2
  exit 1
fi

if [[ ! -d node_modules ]]; then
  echo "Installing RAM dependencies in $DASH1_RAM_DIR ..."
  npm install
fi

export PORT="${RAM_PORT}"

start_ram() {
  case "$RAM_MODE" in
    embed | production)
      export EMBED_BASE
      export NODE_ENV=production
      echo "RAM embed: EMBED_BASE=${EMBED_BASE} PORT=${PORT} (npm run build && npm start)"
      npm run build
      npm start &
      ;;
    dev)
      echo "RAM dev: PORT=${PORT} (npm run dev; proxy rewrites required for /cross-asset/ iframe)"
      if [[ -x ./scripts/run-local.sh ]]; then
        PORT="$PORT" ./scripts/run-local.sh &
      else
        npm run dev &
      fi
      ;;
    *)
      echo "Unknown RAM_MODE=${RAM_MODE} (use embed or dev)" >&2
      exit 1
      ;;
  esac
}

start_ram
RAM_PID=$!

cleanup() {
  kill "$RAM_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

sleep 2
cd "$REPO_ROOT"
echo "Stocks dashboard: http://0.0.0.0:8765/stocks (Cross Assets tab → ${RISK_ASSET_MONITOR_URL}, mode=${RAM_MODE})"
exec python3 -m stocks