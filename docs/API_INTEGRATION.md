# VIGIL — Delta Exchange API Integration Specification

## 1. Environments (Strict Separation)
- **India Demo / Testnet**: `https://cdn-ind.testnet.deltaex.org`
- **India Production**: `https://api.india.delta.exchange`

Credentials are bound to a single environment (`india_testnet` or `india_live`) and never reused across hosts. Production order execution is **disabled by default**.

## 2. Authentication & Canonical Request Signing
Per Delta Exchange v2 documentation:
```text
timestamp = str(int(time.time()))   # fresh Unix seconds immediately before send
prehash   = METHOD + timestamp + path + query_string + body_string
signature = HMAC_SHA256_HEX(api_secret, prehash)
headers   = {
  "api-key": api_key,
  "timestamp": timestamp,
  "signature": signature,
  "User-Agent": "vigil-delta-platform/2.0",
  "Content-Type": "application/json"
}
```
- `query_string` starts with `?` when non-empty and uses URL-encoded query ordering matching the transmitted URL exactly.
- `body_string` is serialized identically (`json.dumps(..., separators=(",", ":"))`) for both signing and HTTP transmission.
- Signatures are generated synchronously at send time inside `backend/exchange/delta/client.py` and never queued.
- Private clients bind IPv4 (`local_address="0.0.0.0"`) when available to prevent IPv6/IPv4 mismatch against IP whitelists.

## 3. Rate Limits, Caching & Resiliency
- **Public market/product cache**: `/v2/products` cached in DB + short TTL memory cache (5 min); `/v2/tickers` cached 8s with explicit stale-data timestamping.
- **HTTP 429 handling**: Reads `X-RATE-LIMIT-RESET` header, sleeps up to bounded cap (`<= 10s`) during sync, or surfaces clear retry-after error to UI.
- **Bounded retries**: Retries safe `GET` requests only on transient network errors (`max=2`, exponential backoff `0.5s, 1.5s`); **never** blindly retries mutating `POST/PUT` bracket requests on timeout—instead triggers position & open-order reconciliation first.

## 4. Documented Delta Endpoints Consumed

| Feature | Method & Path | Key Request / Query Fields | Notes |
| :--- | :--- | :--- | :--- |
| Fill History | `GET /v2/fills` | `start_time` (us), `end_time` (us), `after`, `before`, `page_size` (<=50), `product_ids`, `contract_types` | Uses microsecond timestamps (`epoch * 1_000_000`), `meta.after` cursor pagination, `id` + `order_id` + `meta_data` |
| Positions | `GET /v2/positions/margined` | (auth signed GET) | Active open positions with `size`, `entry_price`, `mark_price`, `unrealized_pnl`, `margin` |
| Products | `GET /v2/products` | `contract_types`, `states` | Authoritative `id`, `tick_size`, `contract_value`, `settling_asset`, `quoting_asset`, `underlying_asset`, `is_quanto` |
| Tickers | `GET /v2/tickers` / `GET /v2/tickers/{symbol}` | `contract_types`, `underlying_asset_symbols` | Current `mark_price`, `spot_price`, `quotes.best_bid`, `quotes.best_ask`, `close` |
| Candles | `GET /v2/history/candles` | `resolution`, `symbol`, `start`, `end` | Realized volatility / ATR inputs |
| Open Orders | `GET /v2/orders` | `state=open`, `product_ids` | Detects existing bracket legs / stop orders (`bracket_order` / conditional orders) & timeout reconciliation |
| Place Bracket | `POST /v2/orders/bracket` | `product_id`, `product_symbol`, `stop_loss_order` (`order_type`, `stop_price`, `limit_price`), `take_profit_order` (`order_type`, `stop_price`, `limit_price`), `bracket_stop_trigger_method` (`mark_price` \| `last_traded_price` \| `spot_price`) | Closes the **entire** open position on a contract; max 1 position bracket per contract; fallback documented if exchange rejects legacy schema vs open-order bracket |
| Edit Bracket | `PUT /v2/orders/bracket` | `id`, `product_id`, `stop_loss_order`, `take_profit_order`, `bracket_stop_trigger_method` | Edits existing bracket parameters (`PUT /v2/orders/bracket`); if exchange returns `open_order_not_found` for filled-parent resting legs, surfaces clear guidance & child order update path (`PUT /v2/orders`) |
| Balances | `GET /v2/wallet/balances` | (auth signed GET) | Read-only verification + equity/available margin |

