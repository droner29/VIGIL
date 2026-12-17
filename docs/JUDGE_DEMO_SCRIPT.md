# VIGIL — Judge Demonstration Script

**Duration**: ~3 minutes  
**Precondition**: VIGIL single-process server running (`http://127.0.0.1:8000`) and outbound IPv4 registered if testing live Delta keys.

## 1. Opening Positioning (20s)
- Open VIGIL at `http://127.0.0.1:8000` (or the public HTTPS Cloudflare Tunnel URL when launched).
- Highlight: **Zero Delta-side infrastructure required**. Delta provides only standard documented REST endpoints (`GET /v2/fills`, `POST /v2/orders/bracket`, `PUT /v2/orders/bracket`, `/v2/positions/margined`, `/v2/products`, `/v2/tickers`).

## 2. Guided Onboarding & Security (40s)
- Sign in (`POST /api/auth/login` or Local Demo Login in dev mode).
- Click **Connect Delta Account** -> select **India Demo / Testnet** (`cdn-ind.testnet.deltaex.org`) or **India Live Production** (`api.india.delta.exchange`).
- Explain security: API Secret is encrypted at rest using **AES-256-GCM** server-side and never leaves the backend or enters browser storage. Show masked key display (`XXXX••••YYYY`).

## 3. Feature 1: Trade DNA (`GET /v2/fills`) (50s)
- Trigger **Sync New Fills**: VIGIL queries `GET /v2/fills` with microsecond timestamps and `after` cursor pagination, persisting deduplicated fills in SQLite.
- Switch timeframe (`7D` / `30D` / `All`) and contract filter: charts and KPI cards recompute live from the persisted fill ledger.
- Highlight **Decimal FIFO Accounting** (handles partials, scale-ins, reversals, linear/inverse formulas, and marks unsupported contracts cleanly instead of guessing) and **Behavioural Insights** citing exact `exchange_fill_id` references.

## 4. Feature 2: Adaptive Position Guard (`POST` & `PUT /v2/orders/bracket`) (55s)
- Open **Position Guard** (`/position-guard`): inspect open positions with live **snapshot age ticker** (`Live` vs `Stale >15s`).
- Adjust **Max Acceptable Loss ($)** and **Trigger Method (`mark_price`)**: observe the visual Price Ladder and Decimal risk/reward calculation update immediately.
- Point out the explicit **Whole-Position Bracket Disclosure** (closes 100% of contract position; slippage warning).
- Validate in **Signed Dry-Run Mode** (or **Testnet** when credentials are connected) — inspect the live Delta API validation / confirmation and the **Activity & Business Impact** ledger showing `SIMULATION / DRY-RUN` vs `ACTUAL EXCHANGE`.

