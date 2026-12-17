#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${1:-/opt/vigil}"
cd "$APP_DIR"

echo "[1/4] Creating/updating Python virtual environment..."
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "[2/4] Applying Alembic SQLite migrations..."
.venv/bin/python -m alembic upgrade head

echo "[3/4] Compiling React SPA into frontend/dist..."
cd frontend
npm ci --no-audit --no-fund
npm run build
cd ..

echo "[4/4] Verifying health endpoint import cleanly..."
.venv/bin/python -c "from backend.api.main import app; print('VIGIL ASGI READY:', app.title)"
echo "Outbound IPv4 for Delta Exchange API Whitelist: $(curl -4 -s https://api.ipify.org || echo 'UNAVAILABLE')"

