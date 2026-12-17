# VIGIL — Security & Threat Model

## 1. Sensitive Assets Protected
1. Trader Delta Exchange `api_key` and `api_secret`.
2. Trader fill history (`fills`), positions (`position_snapshots`), and analytics (`trade_insights`).
3. User session tokens, passwords, and order-execution permissions.

## 2. Cryptographic & Session Controls
- **Encryption at Rest**: Delta credentials (`api_key`, `api_secret`) are encrypted per-record using **AES-256-GCM** with random 96-bit nonces stored in `exchange_connections.key_nonce`, keyed by a server-only master key derived via SHA-256 from `VIGIL_CREDENTIAL_KEY` (stored strictly in environment variables outside SQLite).
- **Password Security**: User passwords hashed with salted `bcrypt` / `Argon2id` (configurable; verifies legacy bcrypt hashes cleanly).
- **Session Handling**: Supports `HttpOnly`, `SameSite=Lax`, `Secure` (when `VIGIL_ENV=production`) session cookies backed by revocable server-side `sessions` rows (`token_hash` SHA-256 indexed) plus Bearer JWT support for API testing. Logout revokes the server session immediately.
- **Login Rate Limiting**: Per-IP + per-email sliding window limiter (`10 attempts / 5 min`) returns `HTTP 429`.
- **Log Redaction**: `StructuredJsonFormatter` scrubs keys matching `api-key`, `api_secret`, `signature`, `authorization`, `password`, and `secret` before stdout emission.

## 3. Threat Matrix & Mitigations

| Threat | Mitigation | Verification |
| :--- | :--- | :--- |
| Browser XSS extracts Delta API secret | Secrets are never sent to browser or stored in `localStorage`; only masked key (`XXXX••••YYYY`) is returned | Inspect network responses & `frontend/src` search |
| Cross-user IDOR (`GET /api/positions/{id}`, `/api/trade-dna/*`, `/api/guard/*`) | Every repository query filters strictly by `user_id == current_user.id`; non-owners receive `403`/`404` | Automated cross-user isolation tests |
| Double bracket submission on slow Delta response | Mandatory `client_order_id` uniqueness constraint + pre-submit open-bracket check + timeout reconciliation before retry | Unit & mocked timeout reconciliation tests |
| Accidental real-money trade in Demo/Dry-Run | `DRY-RUN` is default; `VIGIL_ALLOW_PRODUCTION_ORDERS=false` by default; `confirm_production_live` required on every live call | Dry-run & safeguard enforcement tests |
| Stale position or drifting size before submit | Server re-fetches `/v2/positions/margined` immediately before submission and rejects (`409 Conflict`) if snapshot >15s stale or size/direction changed | Stale-data & drift rejection tests |
| Brute-force login / automated probing | Login rate limiting + security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Content-Security-Policy`) | Middleware & HTTP header tests |
| Fill metadata privacy exposure | VIGIL drops non-trading network/IP metadata fields before persisting normalized fills | Schema & fill normalizer tests |

