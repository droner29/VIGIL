# VIGIL — Product Requirements Document (PRD)

**Product**: VIGIL  
**Tagline**: Your Strategy. Under Watch.  
**Positioning**: Trade Intelligence & Adaptive Position Protection  

## 1. Mission & Zero-Delta-Infrastructure Principle

VIGIL helps Delta Exchange traders understand their actual execution history and protect open derivative positions using two core Delta Exchange API v2 capabilities:

1. **Trade DNA** — `GET /v2/fills` (Execution history ingestion, decimal-safe position/fill accounting, cost analysis, behavioural insights)
2. **Adaptive Position Guard** — `POST /v2/orders/bracket` and `PUT /v2/orders/bracket` (Deterministic risk calculation, whole-position bracket previews, explicit confirmation, and live/testnet/dry-run protection workflows)

**Critical Infrastructure Principle**: Delta Exchange builds, hosts, and maintains **zero** additional infrastructure. VIGIL runs independently as a single modular monolith calling Delta's documented REST APIs using trader-provided credentials.

## 2. Repository Audit (Existing vs. Target)

### Existing Capabilities in `D:\vigil`
- **Backend**: Python 3.13 + FastAPI (`backend/api/main.py`), SQLAlchemy ORM + SQLite WAL (`backend/database/models.py`, `session.py`), Alembic migrations, JWT + bcrypt auth (`backend/api/auth.py`).
- **Frontend**: React 18 + TypeScript + Vite + Tailwind CSS + Recharts + Lucide Icons (`frontend/src`), light Warm Ivory (`#F8F3ED`) / burnt orange (`#C66A32`) theme + Espresso Dark Mode.
- **Quantitative Legacy Modules**: HMM Regime Radar, CUSUM/Page-Hinkley Decay Meter, Health Engine, Replay Engine, Forensic Autopsy (preserved intact for backward compatibility & existing 15 pytest specs).
- **Initial Delta Prototype (`backend/api/routes_delta.py`)**:
  - Uses HMAC-SHA256 signing and IPv4 socket binding.
  - Supports `/status`, `/credentials`, `/markets`, `/sync`, `/overnight-guard`, `/orders/propose`, `/orders/{id}/approve`.

### Prioritised Gaps & Issues Found
| Priority | Issue | Impact | Resolution |
| :--- | :--- | :--- | :--- |
| P0 | `_USER_DELTA_CREDS`, `_USER_DELTA_STATE`, `_ACTION_PROPOSALS`, `_ORDER_HISTORY` stored in volatile Python memory dicts | Server restart loses credentials vault, audit history, and proposal state; secrets not encrypted at rest | Persist `exchange_connections`, `sessions`, `fill_sync_state`, `fills`, `products`, `position_snapshots`, `protection_previews`, `bracket_orders`, `execution_attempts`, `audit_events` in SQLite with AES-256-GCM encryption at rest |
| P0 | No `GET /v2/fills` ingestion, microsecond cursor pagination, or duplicate fill constraint | Cannot power Trade DNA | Implement paginated `/v2/fills` sync with `start_time`/`end_time` in microseconds and `after`/`before` cursors + `(connection_id, exchange_fill_id)` unique constraint |
| P0 | No `POST /v2/orders/bracket` or `PUT /v2/orders/bracket` implementation | Position Guard submits standard orders instead of native OCO bracket pairs | Build exact `POST /v2/orders/bracket` & `PUT /v2/orders/bracket` workflows with open-bracket detection, stale-position re-checks, and Decimal precision |
| P1 | In-memory / unpersisted rate-limit & timeout handling; missing unknown-order reconciliation | Double submission risk on timeout | Add `client_order_id` idempotency + open-order/position reconciliation before retry |
| P1 | 11-route sidebar creates extra navigation friction under trading stress | Slow time-to-protect for stressed traders | Provide a streamlined, stress-friendly primary navigation (**Overview**, **Trade DNA**, **Position Guard**, **Activity**, **Settings**) plus Business Impact view, while keeping legacy strategy routes functional |
| P1 | Production deployment lacks static build serving from FastAPI, health `/api/ready`, systemd/tunnel/backup scripts | Not ready for zero-budget public hosting | Add `/api/health`, `/api/ready`, static `frontend/dist` serving, and idempotent deploy/backup/tunnel scripts |

## 3. Target User Flows & Functional Requirements

1. **Onboarding & Exchange Connection**: Choose Environment (`india_testnet` demo or `india_live` production), enter Delta API Key + Secret, verify permissions (read-only vs trading), sync initial fills & live positions, enter Overview.
2. **Overview Dashboard**: Immediate status of exchange connection, environment (`DRY-RUN` / `TESTNET` / `PRODUCTION`), snapshot freshness, open positions, unprotected position count, compact Trade DNA summary, Business Impact metrics, and one prominent **Protect Position** CTA.
3. **Trade DNA**: Filterable by time range (`7d`, `30d`, `90d`, `all`) and contract/product; displays KPI summary, realised P&L curve, fee/commission impact, maker vs. taker share, instrument performance, execution frequency, evidence-backed behavioural insights, and recent fill ledger. Shows explicit **UNSUPPORTED** badges for unsupported contract settlement modes (never fabricates P&L).
4. **Position Guard**: Lists open Delta positions with staleness age, entry vs. live mark price, unrealised P&L, existing bracket/protection status, interactive risk controls (SL trigger, TP trigger, volatility/ATR multiplier, trigger method `mark_price` / `last_traded_price` / `spot_price`), Decimal tick validation, clear **whole-position bracket** disclosure, pre-submit position re-fetch & drift check, explicit confirmation, and actual exchange response logging.
5. **Activity & Audit**: Unified chronological timeline distinguishing simulated previews / signed dry-runs from actual Delta API confirmations, plus Business Impact indicators.

## 4. External Dependencies & Blockers
- **Delta API IP Whitelist**: India Production private endpoints enforce IP whitelisting (`ip_not_whitelisted_for_api_key`). Deployment must advertise its actual outbound India IPv4 for operator allowlisting.
- **Testnet / Live Credentials**: Private `/v2/fills`, `/v2/positions`, and `/v2/orders/bracket` execution against real accounts require valid user credentials with appropriate Read/Trading permissions.
- **Cloudflare Quick Tunnel / OCI VM**: `cloudflared` and cloud host provisioning depend on operator environment credentials / local availability.

