# VIGIL 1.0 — Delta Exchange Integration Audit

## 1. Endpoints & Official Hostnames Verified
- **India Production**: `https://api.india.delta.exchange`
- **India Demo / Testnet**: `https://cdn-ind.testnet.deltaex.org`
- **Consumed Public Endpoints**: `/v2/products`, `/v2/tickers`, `/v2/tickers/{symbol}`, `/v2/history/candles`. Live connectivity verified against Delta India endpoints (`250` India Live perpetual contracts, `17` Testnet perpetual contracts).
- **Consumed Private Endpoints**: `/v2/wallet/balances`, `/v2/positions/margined`, `/v2/orders`, `/v2/fills`, `/v2/orders/bracket` (`POST` & `PUT`).

## 2. Authentication, Signing & Rate Limits
- Exact HMAC-SHA256 prehash (`METHOD + timestamp + path + query_string + body_string`) generated freshly at request dispatch inside `backend/exchange/delta/signing.py`.
- Private HTTP requests bind IPv4 (`0.0.0.0`) so outbound traffic matches Delta API key IP whitelists consistently (`103.21.126.80` on current host).
- `HTTP 429` honors `X-RATE-LIMIT-RESET` with bounded backoff on safe `GET`s; `POST`/`PUT` order mutations never blindly retry on timeout and automatically trigger open-order state reconciliation (`UNKNOWN_TIMEOUT` -> `ACTIVE_RECONCILED` or manual check).

## 3. Identified Fixes Applied / Planned
1. Migrate legacy `/api/v1/delta/*` credentials from volatile memory dicts to encrypted SQLite (`ExchangeConnection`, AES-256-GCM).
2. Fix perpetual vs. option volatility reporting in `OvernightGuardRequest` so perpetuals never pretend to have `IV = realized_vol_pct`.
3. Keep `DRY-RUN` active by default (`allow_production_orders=false`) and support Testnet bracket/reduce-only validation with explicit trader confirmation.

