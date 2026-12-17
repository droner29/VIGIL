# VIGIL — Implementation Roadmap

## Sequence Overview

| Phase | Deliverable | Gate / Verification |
| :--- | :--- | :--- |
| **Phase 0** | Codebase audit + 10 `docs/*.md` specifications | Docs complete & consistent with repo state |
| **Phase 1** | Hardened `backend/exchange/delta/` adapter (`signing`, `client`, `rate_limit`, `schemas`) | Unit tests on signing prehash, cursor params, 429 & error sanitization pass |
| **Phase 2** | Normalized DB models + Alembic migration + AES-256-GCM vault + `HttpOnly` sessions + Trade DNA ingestion (`GET /v2/fills`) & Decimal accounting fixtures | `test_trade_dna_ingestion.py` + `test_trade_dna_accounting.py` pass |
| **Phase 3** | Trade DNA analytics, behavioural insights engine, `/api/trade-dna/*` routes | `test_trade_dna_insights.py` + integration tests pass |
| **Phase 4** | Product spec caching (`/v2/products`), live position snapshots (`/v2/positions/margined`), freshness tracking (`/api/positions*`) | Position & staleness tests pass |
| **Phase 5** | Decimal Adaptive Position Guard risk & validation engine (`risk.py`, `validation.py`) | `test_position_guard.py` Decimal/tick/direction tests pass |
| **Phase 6** | Native `POST /v2/orders/bracket` & `PUT /v2/orders/bracket` execution, idempotency, drift re-check, timeout reconciliation (`execution.py`) | Reconciliation, duplicate-bracket & stale-position rejection tests pass |
| **Phase 7** | Auth cookies/rate-limits/headers, audit events (`/api/audit`), Business Impact telemetry (`/api/business-impact`), `/api/health`, `/api/ready`, static SPA serving | Security & audit tests pass |
| **Phase 8** | Stress-friendly Frontend UI: Onboarding Wizard, streamlined Overview, Trade DNA workspace, Position Guard & inline Protection Review diagram, Activity, Settings, Business Impact | Vitest + `tsc -b && vite build` clean |
| **Phase 9** | Responsive (`1440/1024/768/390`), accessibility, keyboard focus, empty/error recovery verification + full pytest & Vitest run | Zero console/build errors; all tests pass |
| **Phase 10** | Zero-budget deployment scripts (`deploy/*`), GitHub Actions CI, SQLite backup script, live egress IP check & Cloudflare tunnel attempt | Single-process build verified; public URL tested if `cloudflared` available |
| **Phase 11** | Final end-to-end live verification, hackathon README, Judge Demo Script, capability truthfulness matrix | Every reported feature matches live observed output |

