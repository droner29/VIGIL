# VIGIL Production Build Script (Windows)
$ErrorActionPreference = "Stop"

Write-Host "[1/3] Applying SQLite Alembic migrations..."
d:\vigil\.venv\Scripts\python.exe -m alembic upgrade head

Write-Host "[2/3] Building React SPA static assets -> frontend/dist..."
Push-Location d:\vigil\frontend
npm run build
Pop-Location

Write-Host "[3/3] Starting single-process VIGIL server (FastAPI + Static Frontend) on 127.0.0.1:8000..."
Write-Host "Run: d:\vigil\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000"

