#!/bin/bash
set -euo pipefail

PROJECT_ROOT="/mnt/e/A/Carrace"
cd "$PROJECT_ROOT"

log() {
  printf '%s\n' "$1"
}

cleanup_port() {
  local port=$1
  local pids
  pids=$(lsof -ti :"$port" 2>/dev/null || true)
  if [[ -n "$pids" ]]; then
    log "[*] Killing processes on port $port ($pids)"
    # shellcheck disable=SC2086
    kill -9 $pids 2>/dev/null || true
  fi
}

cleanup_all() {
  if [[ -n "${SERVER_PID:-}" ]]; then kill "$SERVER_PID" 2>/dev/null || true; fi
  if [[ -n "${CLIENT_PID:-}" ]]; then kill "$CLIENT_PID" 2>/dev/null || true; fi
  if [[ -n "${STREAMLIT_PID:-}" ]]; then kill "$STREAMLIT_PID" 2>/dev/null || true; fi
  log "Services stopped."
}

trap cleanup_all EXIT

log "=========================================="
log "RaceCraft Real-Time Telemetry MVP Demo"
log "=========================================="
log ""
log "Starting 3 services in background..."
log ""

log "[*] Cleaning up existing processes on ports 8000 and 8501..."
cleanup_port 8000
cleanup_port 8501
sleep 1

log "[1/3] Starting WebSocket server on port 8000..."
python3 backend/server/websocket_server.py --port 8000 &
SERVER_PID=$!
sleep 2

log "[2/3] Starting replay client (barber-r1 @ 30x)..."
python3 backend/server/replay_client.py \
  --source processed_data/barber-r1/telemetry_wide_sorted.parquet \
  --speed 30x \
  --server-url ws://localhost:8000/telemetry &
CLIENT_PID=$!
sleep 2

log "[3/3] Starting Streamlit UI..."
streamlit run frontend/dashboard/app.py &
STREAMLIT_PID=$!

log ""
log "=========================================="
log "✅ All services started!"
log "=========================================="
log ""
log "Server PID:       $SERVER_PID"
log "Replay Client PID: $CLIENT_PID"
log "Streamlit PID:    $STREAMLIT_PID"
log ""
log "Streamlit UI:     http://localhost:8501"
log "WebSocket Server: ws://localhost:8000"
log ""
log "To stop services, press Ctrl+C in this terminal or run:"
log "  kill $SERVER_PID $CLIENT_PID $STREAMLIT_PID"
log ""

wait
