#!/usr/bin/env bash
# BrowseX Local Startup Script for Linux / macOS.
# Mirrors start.ps1: bootstraps venv, Playwright Chromium, frontend packages,
# and runs FastAPI backend + Vite frontend concurrently with clean shutdown.

set -euo pipefail

SKIP_INSTALL=0
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

for arg in "$@"; do
  case "$arg" in
    --skip-install)
      SKIP_INSTALL=1
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "==========================================================="
echo "   BrowseX - Autonomous Browser Research Agent"
echo "   Tagline: 'Give it a goal. Let it navigate.'"
echo "==========================================================="
echo ""

# 1. Environment file checks
if [[ ! -f "$SCRIPT_DIR/backend/.env" && -f "$SCRIPT_DIR/backend/.env.example" ]]; then
  echo "[INIT] Creating backend/.env from backend/.env.example..."
  cp "$SCRIPT_DIR/backend/.env.example" "$SCRIPT_DIR/backend/.env"
fi

if [[ ! -f "$SCRIPT_DIR/frontend/.env" && -f "$SCRIPT_DIR/frontend/.env.example" ]]; then
  echo "[INIT] Creating frontend/.env from frontend/.env.example..."
  cp "$SCRIPT_DIR/frontend/.env.example" "$SCRIPT_DIR/frontend/.env"
fi

# 2. Locate Python 3.11+ binary
PYTHON_BIN=""
VENV_PYTHON="$SCRIPT_DIR/backend/.venv/bin/python"

if [[ -x "$VENV_PYTHON" ]]; then
  PYTHON_BIN="$VENV_PYTHON"
else
  for cand in python3.14 python3.13 python3.12 python3.11 python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
      if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >/dev/null 2>&1; then
        PYTHON_BIN="$(command -v "$cand")"
        break
      fi
    fi
  done
fi

if [[ -z "$PYTHON_BIN" ]]; then
  echo "[ERROR] Python 3.11+ executable not found. Please install Python 3.11 or newer." >&2
  exit 1
fi

echo "[INFO] Using Python: $PYTHON_BIN"

# 3. Create venv if missing
if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "[INSTALL] Creating Python virtual environment in backend/.venv..."
  "$PYTHON_BIN" -m venv "$SCRIPT_DIR/backend/.venv"
  PYTHON_BIN="$VENV_PYTHON"
fi

# 4. Dependency installation
if [[ "$SKIP_INSTALL" -eq 0 ]]; then
  echo "[INSTALL] Checking backend dependencies..."
  "$PYTHON_BIN" -m pip install -q -r "$SCRIPT_DIR/backend/requirements.txt"

  echo "[INSTALL] Ensuring Playwright Chromium is installed..."
  "$PYTHON_BIN" -m playwright install chromium

  if [[ ! -d "$SCRIPT_DIR/frontend/node_modules" ]]; then
    echo "[INSTALL] Installing frontend dependencies via npm..."
    (cd "$SCRIPT_DIR/frontend" && npm install)
  fi
fi

# 5. Launch backend & frontend concurrently with clean teardown
BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  echo ""
  echo "[STOP] Stopping BrowseX services..."
  if [[ -n "$FRONTEND_PID" ]] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill "$FRONTEND_PID" 2>/dev/null || true
    wait "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [[ -n "$BACKEND_PID" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
  echo "[SHUTDOWN] All BrowseX services stopped cleanly."
}

trap cleanup EXIT INT TERM

echo ""
echo "[START] Launching BrowseX services..."
echo "  -> Backend API:  http://127.0.0.1:$BACKEND_PORT (Docs: http://127.0.0.1:$BACKEND_PORT/api/docs)"
echo "  -> Operations:   http://127.0.0.1:$FRONTEND_PORT"
echo ""
echo "Press Ctrl+C to terminate all services."
echo ""

(cd "$SCRIPT_DIR/backend" && exec "$PYTHON_BIN" -m uvicorn app.main:app --host 127.0.0.1 --port "$BACKEND_PORT") &
BACKEND_PID=$!

(cd "$SCRIPT_DIR/frontend" && exec npm run dev -- --host 127.0.0.1 --port "$FRONTEND_PORT") &
FRONTEND_PID=$!

wait "$BACKEND_PID" "$FRONTEND_PID"
