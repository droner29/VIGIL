# VIGIL — Architecture & Technical Decision Records (ADRs)

## ADR-001: Preserve Python FastAPI + SQLite + React/Vite Monolith
- **Context**: `D:\vigil` already has a tested FastAPI backend (`15 pytest` specs) and React 18 / TypeScript / Vite / Recharts frontend (`4 Vitest` specs) with SQLite WAL mode.
- **Decision**: Retain FastAPI + SQLite + React/Vite rather than rewriting to Node/Fastify or spinning up separate microservices. Add static file serving of `frontend/dist` inside FastAPI for single-process deployment.
- **Consequences**: Zero runtime translation overhead, single memory footprint (<150 MB RAM idle), full preservation of existing tests and models, easy one-command local & VM execution.

## ADR-002: Decimal-Safe Arithmetic for Position Guard & Fill Accounting
- **Context**: IEEE-754 floating-point rounding causes tick-size rejection errors (e.g., `0.30000000000000004`) and cent-level drift in FIFO P&L reconstruction.
- **Decision**: Perform all tick snapping, SL/TP validation, FIFO leg matching, fee attribution, and notional calculations using Python `decimal.Decimal` (`ROUND_HALF_UP` to product `tick_size` and settlement precision).
- **Consequences**: Deterministic, hand-verifiable accounting fixtures and zero tick-size rejection bugs on Delta Exchange.

## ADR-003: Contract-Specific P&L Adapters with Explicit Unsupported States
- **Context**: Delta Exchange settles different contract types differently (`perpetual_futures` & `futures` can be linear USDT/USD-settled or inverse coin-settled, plus options & quanto products).
- **Decision**: Implement explicit settlement/contract classification (`linear_perp_future`, `inverse_future`, `linear_option`) backed by live `/v2/products` metadata (`contract_value`, `quoting_asset`, `settling_asset`, `underlying_asset`, `is_quanto`). Quanto or unrecognized settlement types are persisted with `pnl_status = "UNSUPPORTED"` and clearly flagged in the UI rather than guessed.

## ADR-004: Safety-First Order State Machine (Dry-Run -> Testnet -> Explicit Production)
- **Context**: Unintended live bracket submissions or blind retries after HTTP timeouts can cause dangerous double fills or uncovered exposure.
- **Decision**: Default all new connections to `DRY_RUN`. Enforce `VIGIL_ALLOW_PRODUCTION_ORDERS` + per-connection mode + explicit `confirm_production_live` check + live position re-fetch (`<=15s` age, size/direction drift guard) + idempotency client IDs + automatic `/v2/orders` open-state reconciliation on unknown/timeout errors before any retry.

## ADR-005: Encryption at Rest & Dual Session Auth (HttpOnly Cookies + Bearer Compatibility)
- **Context**: Public hosting requires encrypted exchange credentials at rest and XSS-resistant cookies without breaking existing automated API tests using `Authorization: Bearer`.
- **Decision**: Encrypt stored API keys/secrets with AES-256-GCM using an environment master key (`VIGIL_CREDENTIAL_KEY`, derived via PBKDF2/HKDF if needed, stored strictly outside SQLite). Support `HttpOnly`, `SameSite=Lax`, `Secure` (in HTTPS production) session cookies alongside revocable server-side `sessions` rows, while accepting Bearer JWTs for API clients and existing pytest suites. Support `Argon2id` (via `argon2-cffi` if present, or PBKDF2/bcrypt fallback while keeping `verify_password` backwards-compatible).

## ADR-006: Pin Pure-Python `sqlalchemy==2.0.36` Alongside System Dependencies
- **Context**: On Windows 11 systems with Windows Application Control enforcing code integrity on unsigned `.pyd` Cython binaries, `SQLAlchemy 2.1.9` fails importing `_collections_cy`.
- **Decision**: Use `D:\vigil\.venv` pinned to pure-Python `sqlalchemy==2.0.36` (`--system-site-packages` for local Windows; `requirements.txt` specifies `sqlalchemy>=2.0.30,<2.1.0`) so both local Windows and Linux VM deployments remain portable and policy-compliant.

