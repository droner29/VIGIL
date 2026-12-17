# VIGIL — Your Strategy. Under Watch.

**Trade Intelligence & Adaptive Position Protection for Delta Exchange**

VIGIL is an independently hosted, zero-budget financial technology platform powered by two documented Delta Exchange v2 capabilities — requiring **zero new Delta backend infrastructure, databases, or ML hosting**:

1. **Trade DNA (`GET /v2/fills`)**: Cursor-paginated microsecond incremental fill sync, deduplicated SQLite persistence, decimal-safe contract-specific FIFO accounting (linear perpetuals/futures/options, inverse coin-margined contracts, and explicit `UNSUPPORTED` state for unsupported quanto specs), cost/maker-taker analytics, and evidence-linked behavioural insights.
2. **Adaptive Position Guard (`POST /v2/orders/bracket`, `PUT /v2/orders/bracket`)**: Freshness-checked live positions (`/v2/positions/margined`), Decimal tick-size snapping (`/v2/products`), volatility/ATR stop bands, explicit whole-position disclosures, pre-submit position drift & open-bracket verification, unknown-timeout reconciliation, and Dry-Run / Testnet / Policy-Gated Production safety controls.

---

## Architecture & Security Summary

- **Modular Monolith**: Python FastAPI (`backend/api/main.py`) + SQLite WAL (`PRAGMA foreign_keys=ON`) + compiled React/TypeScript/Vite SPA (`frontend/dist`) served from a single process on `127.0.0.1:8000`.
- **Credential Vault**: Delta keys/secrets are encrypted at rest per user with **AES-256-GCM** (`VIGIL_CREDENTIAL_KEY`), never returned to the browser, and redacted from structured JSON logs.
- **Session & App Security**: Argon2id password hashing (backward compatible with legacy bcrypt), revocable `HttpOnly`/`SameSite=Lax` sessions, Bearer API support, sliding-window login rate limiting, security headers (`nosniff`, `DENY`, correlation IDs), and strict server-side `user_id` ownership scoping.
- **Design System**: Warm Ivory (`#F8F3ED`) Light Mode (default) + Espresso Dark Mode preserving Burnt Orange (`#C66A32`), Deep Brown (`#75452F`), Soft Amber (`#E9A36B`), Healthy (`#27865B`), Warning (`#E6A23C`), Critical (`#D94B43`).

---

## Local Run & Zero-Budget Deployment Commands

### Exact Local Run (Single-Origin Production Build on Port 8000)
```powershell
# 1. Create/activate venv & install dependencies (pure-Python SQLAlchemy <2.1 avoids Windows App Control DLL block)
python -m venv --system-site-packages d:\vigil\.venv
d:\vigil\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Apply migrations & build static React frontend
d:\vigil\.venv\Scripts\python.exe -m alembic upgrade head
cd frontend; npm install; npm run build; cd ..

# 3. Run single-process server (API + WebSocket + Static SPA on http://127.0.0.1:8000)
d:\vigil\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

### Egress IP Check & Cloudflare Tunnel Public Access ($0 Cost)
```powershell
# Check outbound India IPv4 to whitelist in Delta Exchange -> AlgoHub -> Manage API Keys
.\scripts\check_egress_ip.ps1

# Expose via temporary Cloudflare Quick Tunnel (HTTPS demo URL)
cloudflared tunnel --url http://127.0.0.1:8000
```

Linux/OCI Always Free systemd service, SQLite backup script, logrotate config, and CI workflow live under [`deploy/`](deploy/) and [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Detailed architecture, security threat model, and deployment docs live in [`docs/`](docs/).

---

## Automated Tests

```powershell
# Backend (unit, accounting fixtures, adapter signing, security, integration)
d:\vigil\.venv\Scripts\python.exe -m pytest backend/tests -v

# Frontend (Vitest + React Testing Library + TypeScript production build)
cd frontend; npm test; npm run build
```

---

## Capability Status & Technical Limitations

| Capability | Status | Scope / Limitation |
| :--- | :--- | :--- |
| AES-256-GCM Secret Vault, Argon2id Auth, Log Redaction | **Fully Implemented & Tested** | Secrets stay server-side; `VIGIL_CREDENTIAL_KEY` must be overridden from default in `.env` before public launch |
| Delta Signing (`HMAC-SHA256`), IPv4, 429 & Timeout Safety | **Fully Implemented & Tested** | Verified against live Delta `/v2/products` & deterministic HTTP mocks; private calls require valid key + whitelisted outbound IP |
| Trade DNA (`GET /v2/fills`, Pagination, Decimal FIFO, Insights) | **Fully Implemented & Tested** | Linear & Inverse contracts verified via hand-calculated fixtures; Quanto specs explicitly marked `UNSUPPORTED` |
| Adaptive Position Guard (`POST`/`PUT /v2/orders/bracket`) | **Fully Implemented & Tested** | Whole-position closure constraint enforced; Production orders blocked unless `VIGIL_ALLOW_PRODUCTION_ORDERS=true` & confirmed |
| Streamlined Stress-Friendly Frontend & Onboarding | **Fully Implemented & Built** | Light/Dark modes, tabular numbers, `prefers-reduced-motion`, tested in Vitest JSDOM (`App.test.tsx`) |
| Single-Process Hosting & Zero-Budget Deploy Artifacts | **Implemented Local / Ready for VM** | Public URL requires running `cloudflared` or OCI Always Free VM (note `cloudflared` binary not preinstalled on this Windows host) |
