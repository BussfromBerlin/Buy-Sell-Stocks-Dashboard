#!/usr/bin/env bash
# Start the Stocks dashboard (:8765) and Cross Asset Monitor (:8787) on one host.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DASH1_RAM_DIR="${DASH1_RAM_DIR:-}"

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

export RISK_ASSET_MONITOR_URL="${RISK_ASSET_MONITOR_URL:-http://127.0.0.1:8787}"

cd "$DASH1_RAM_DIR"
if [[ -x ./scripts/run-local.sh ]]; then
  ./scripts/run-local.sh &
elif command -v npm >/dev/null; then
  npm run dev &
else
  echo "npm is required to start RAM in $DASH1_RAM_DIR" >&2
  exit 1
fi
RAM_PID=$!

cleanup() {
  kill "$RAM_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

sleep 2
cd "$REPO_ROOT"
echo "Stocks dashboard: http://0.0.0.0:8765/stocks (Cross Assets tab → ${RISK_ASSET_MONITOR_URL})"
exec python3 -m stocks