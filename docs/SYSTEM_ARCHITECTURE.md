# VIGIL — System Architecture

## 1. Existing vs. Target Stack Decision

**Existing Stack Preserved**: Rather than rewriting working Python backend code or adding a second Node/Fastify runtime, VIGIL preserves and evolves its existing **Python 3.13 + FastAPI + SQLAlchemy + Alembic + SQLite (WAL) + React 18 / TypeScript / Vite / Recharts** modular monolith. In production builds, FastAPI serves the compiled static `frontend/dist` bundle from the same origin, eliminating CORS complexity and running as a single lightweight process.

## 2. Deployment Topology (Zero-Budget Modular Monolith)

```text
                    TRADER / JUDGE
                           |
                           v
                    PUBLIC INTERNET
                           |
                           v
                 CLOUDFLARE TUNNEL
                    (HTTPS ingress)
                           |
                           v
                 VIGIL SINGLE SERVER
        (FastAPI + Static React SPA, Port 8000)
                           |
             +-------------+-------------+
             |                           |
             v                           v
       Trade DNA Engine           Position Guard Engine
   (Fills, Accounting, Insights)  (Risk, Decimal Guard, Brackets)
             |                           |
             +-------------+-------------+
                           |
                           v
                 SQLite DB (WAL Mode)
           (AES-256-GCM Encrypted Secrets)
                           |
                           v
                 Delta Exchange Adapter
        (HMAC-SHA256, IPv4, Rate-Limit Backoff)
                           |
                           v
              Delta Exchange REST API v2
   (india_testnet: cdn-ind.testnet.deltaex.org)
   (india_live:    api.india.delta.exchange)
```

## 3. Domain Module Boundaries (`D:\vigil\backend`)

| Domain Package | Responsibility |
| :--- | :--- |
| `backend/api/` | FastAPI HTTP routers (`routes_auth`, `routes_trade_dna`, `routes_position_guard`, `routes_delta`, legacy `routes_strategies`, `routes_governance`), CSRF/cookie/Bearer auth, `/api/health`, `/api/ready`, static SPA serving |
| `backend/exchange/delta/` | Isolated Delta Exchange adapter: `signing.py` (HMAC-SHA256 prehash), `client.py` (IPv4 HTTP client, rate-limit `429` & `X-RATE-LIMIT-RESET` handling, retry bounds), `schemas.py`, `rate_limit.py` |
| `backend/trade_dna/` | `ingestion.py` (microsecond incremental sync + cursor pagination), `accounting.py` (Decimal FIFO linear perpetual/futures, inverse futures, and options premium/fee adapters + explicit unsupported marker), `analytics.py`, `insights.py` (evidence-linked behavioural insights) |
| `backend/position_guard/` | `risk.py` (Decimal SL/TP, R:R, volatility/ATR stop bands, slippage warning), `validation.py` (tick size, price direction, precision), `execution.py` (pre-submit position re-fetch, drift check, existing bracket detection, `POST`/`PUT /v2/orders/bracket`, timeout reconciliation) |
| `backend/security/` | AES-256-GCM key derivation/envelope encryption, Argon2id/bcrypt password hashing, login rate-limiter, log redaction filter |
| `backend/database/` | Normalized SQLAlchemy 2.0 ORM models, repositories with strict `user_id` ownership scoping, SQLite WAL + FK pragmas |
| `backend/forensic/`, `backend/models/`, `backend/policy/`, `backend/replay/` | Preserved quantitative monitoring & replay engines (backward compatible with all existing strategy endpoints) |

## 4. Strict Security & Network Invariants
1. **No Browser-to-Delta Private Calls**: Every authenticated `/v2/*` request originates from `backend/exchange/delta/client.py` so API secrets stay strictly server-side and outbound requests bind consistently to the server's whitelisted IPv4 address.
2. **Legacy Route Compatibility**: Existing `/api/v1/*` routes remain live while clean domain routes (`/api/health`, `/api/ready`, `/api/auth/*`, `/api/delta/*`, `/api/trade-dna/*`, `/api/positions*`, `/api/guard/*`, `/api/audit`) power the new streamlined Trade DNA & Position Guard UI.
3. **No Delta-Side Hosting**: Zero webhooks, queues, custom DBs, or ML pipelines required on Delta Exchange infrastructure.

