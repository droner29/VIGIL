# VIGIL — Test Strategy (XP / TDD)

## 1. Testing Philosophy
Every Delta Exchange integration rule, financial calculation, and safety gate is covered by deterministic automated tests using sanitized API fixtures and zero-live-order guarantees.

## 2. Priority Test Matrix

| Domain | Test Scope | File |
| :--- | :--- | :--- |
| Delta Signing & Client | Exact prehash `METHOD + ts + path + query + body`, empty vs JSON body, sorted query matching URL, 429 `X-RATE-LIMIT-RESET` handling, IPv4 transport | `backend/tests/unit/test_delta_adapter.py` |
| Security & Isolation | AES-256-GCM encryption/decryption roundtrip, no secret in responses/logs, HttpOnly cookie + CSRF + session revocation, login rate limit, cross-user 403/404 | `backend/tests/security/test_security.py` |
| Trade DNA Ingestion | Microsecond timestamps (`start_time`/`end_time`), `meta.after` cursor pagination across multi-page fills, `(connection_id, exchange_fill_id)` idempotent deduplication, `fill_sync_state` checkpoint resume | `backend/tests/unit/test_trade_dna_ingestion.py` |
| Accounting Fixtures | Hand-calculated Decimal FIFO fixtures: linear perp long/short partials, scale-ins, scale-outs, position reversals, inverse futures (`BTCUSD` coin-settled formula), options buy/sell premiums & fees, explicit `UNSUPPORTED` quanto contract marking | `backend/tests/unit/test_trade_dna_accounting.py` |
| Trade DNA Insights | Fee concentration, taker-fee ratio, recent period deterioration, spike in execution frequency, liquidation flags, evidence references | `backend/tests/unit/test_trade_dna_insights.py` |
| Position Guard Engine | Decimal tick snapping (`0.5` BTCUSD, `0.01` options), SL/TP direction check (LONG vs SHORT), R:R calculation, volatility/ATR bands, whole-position bracket payload schema, duplicate bracket guard, stale/drifted position `409` rejection, timeout unknown-order reconciliation | `backend/tests/unit/test_position_guard.py` |
| Full API Integration | End-to-end onboarding -> fill sync -> Trade DNA filter -> Position Guard preview -> Dry-Run bracket -> Edit bracket -> Activity audit -> Business Impact | `backend/tests/integration/test_vigil_v2_flows.py` |
| Frontend UI | Vitest + React Testing Library for Onboarding, Trade DNA, Position Guard Review, Activity, Light/Dark modes, 390px/768px/1024px/1440px checks (plus Playwright/headless verification if installed) | `frontend/src/__tests__/` |

## 3. Non-Negotiable CI Rules
- No automated test ever hits live Delta production accounts or submits real orders.
- All accounting assertions use `Decimal` equality down to exact asset precision.

