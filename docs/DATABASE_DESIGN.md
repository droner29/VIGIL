# VIGIL — Database Design

**Engine**: SQLite 3 (WAL mode, `PRAGMA foreign_keys=ON`) on persistent storage. All timestamps stored in UTC (`DateTime(timezone=True)`). Existing strategy/ML tables are preserved; new Trade DNA & Position Guard tables are strictly user-scoped via `owner_id` / `user_id` foreign keys.

## Core Entities Added for Trade DNA & Position Guard

| Table | Purpose | Key Constraints / Indexes |
| :--- | :--- | :--- |
| `users` | Trader accounts (`id`, `email`, `full_name`, `password_hash`, `role`, `is_active`, `created_at`) | `UNIQUE(email)` |
| `sessions` | Revocable server-side session records (`id`, `user_id`, `token_hash`, `csrf_token`, `expires_at`, `revoked_at`, `user_agent`) | `FK(user_id -> users.id) CASCADE`, `INDEX(token_hash)` |
| `exchange_connections` | Encrypted Delta credentials & environment (`id`, `user_id`, `exchange`, `environment`, `label`, `api_key_masked`, `encrypted_api_key`, `encrypted_api_secret`, `key_nonce`, `dry_run_default`, `permissions_json`, `status`, `last_verified_at`, `last_error`) | `FK(user_id) CASCADE`, `INDEX(user_id, environment)` |
| `products` | Cached Delta instrument specs (`id` / `product_id`, `environment`, `symbol`, `contract_type`, `contract_value`, `tick_size`, `settling_asset`, `quoting_asset`, `underlying_asset`, `is_quanto`, `state`, `raw_meta_json`, `synced_at`) | `UNIQUE(environment, product_id)` |
| `fill_sync_state` | Incremental fill cursor & checkpoint (`id`, `connection_id`, `user_id`, `last_cursor`, `last_fill_timestamp_us`, `last_sync_at`, `last_sync_status`, `total_fills_synced`, `error_message`) | `UNIQUE(connection_id)` |
| `fills` | Source-of-truth execution records from `GET /v2/fills` (`id`, `user_id`, `connection_id`, `exchange_fill_id`, `exchange_order_id`, `product_id`, `symbol`, `contract_type`, `side`, `size`, `price`, `order_price`, `commission`, `settling_asset`, `role`, `fill_type`, `exchange_pnl`, `is_liquidation`, `executed_at`, `executed_at_us`, `accounting_status`, `reconstructed_pnl`, `net_pnl`, `matched_roundtrip_id`) | `UNIQUE(connection_id, exchange_fill_id)`, `INDEX(user_id, executed_at)`, `INDEX(user_id, symbol)` |
| `position_snapshots` | Point-in-time live positions fetched from Delta (`id`, `user_id`, `connection_id`, `product_id`, `symbol`, `direction`, `size`, `entry_price`, `mark_price`, `spot_price`, `unrealized_pnl`, `margin`, `leverage`, `has_existing_bracket`, `snapshot_at`, `raw_json`) | `INDEX(user_id, connection_id, snapshot_at)` |
| `trade_insights` | Reproducible evidence-backed behavioural insights (`id`, `user_id`, `connection_id`, `insight_code`, `category`, `severity`, `confidence`, `period_key`, `title`, `observation`, `explanation`, `metrics_json`, `evidence_refs_json`, `generated_at`) | `INDEX(user_id, generated_at)` |
| `protection_previews` | Deterministic risk engine outputs prior to submission (`id`, `user_id`, `connection_id`, `product_id`, `symbol`, `direction`, `size`, `entry_price`, `reference_price`, `max_loss_usd`, `trigger_method`, `stop_trigger_price`, `stop_limit_price`, `take_profit_trigger_price`, `take_profit_limit_price`, `est_loss_usd`, `est_reward_usd`, `risk_reward_ratio`, `notional_exposure_usd`, `post_protection_exposure_usd`, `warnings_json`, `created_at`) | `INDEX(user_id, created_at)` |
| `bracket_orders` | Proposed, edited, dry-run, testnet, or live brackets (`id`, `user_id`, `connection_id`, `preview_id`, `client_order_id`, `exchange_order_id`, `product_id`, `symbol`, `environment`, `execution_mode`, `status`, `stop_loss_json`, `take_profit_json`, `trigger_method`, `whole_position_ack`, `exchange_response_json`, `created_at`, `updated_at`) | `UNIQUE(client_order_id)`, `INDEX(user_id, status)` |
| `execution_attempts` | Idempotent attempt & reconciliation log for timeouts/retries (`id`, `bracket_order_id`, `user_id`, `attempt_no`, `endpoint`, `http_method`, `request_payload_json`, `status_code`, `outcome`, `reconciled`, `error_detail`, `attempted_at`) | `FK(bracket_order_id) CASCADE` |
| `audit_events` | Immutable security, sync, preview, execution, and error audit ledger (`id`, `user_id`, `connection_id`, `correlation_id`, `category`, `event_type`, `is_simulation`, `summary`, `details_json`, `created_at`) | `INDEX(user_id, created_at)` |

## Retention & Deletion Policy
- `DELETE /api/delta/disconnect` immediately wipes encrypted `api_key` and `api_secret` ciphertext from `exchange_connections`, resets connection status to `DISCONNECTED`, preserves non-secret historical audit records unless full workspace purge is requested (`?purge_history=true`).
- No fill metadata containing client IP addresses or internal exchange session secrets is persisted.

