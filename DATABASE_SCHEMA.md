# VIGIL v1.0 — Database Schema

VIGIL uses SQLAlchemy 2.x ORM with UUID primary keys (stored as 36-char strings for cross-compatibility between SQLite and PostgreSQL) and UTC timestamps.

## Core Tables & Indexes

| Table | Primary Key | Key Columns | Indexes |
|---|---|---|---|
| `users` | `id` (UUID) | `email` (unique), `full_name`, `password_hash`, `role`, `is_active`, `created_at` | `email` |
| `strategies` | `id` (UUID) | `owner_id` (FK `users.id`), `name`, `description`, `exchange`, `instrument`, `strategy_type`, `timeframe`, `data_provider`, `monitoring_mode`, `strategy_identifier`, `status`, `risk_config_json`, `is_synthetic`, `archived_at` | `owner_id`, `strategy_identifier`, `status` |
| `strategy_baselines` | `id` (UUID) | `strategy_id` (FK), `version`, `baseline_mean_return`, `baseline_std_return`, `baseline_win_rate`, `baseline_profit_factor`, `baseline_max_drawdown`, `train_start`, `train_end`, `sample_count`, `metadata_json` | `strategy_id` |
| `market_bars` | `id` (UUID) | `strategy_id` (FK), `symbol`, `instrument_type`, `expiry_date`, `strike`, `option_type`, `timestamp`, `open`, `high`, `low`, `close`, `volume`, `implied_volatility`, `open_interest`, `bid_ask_spread`, `india_vix`, `is_synthetic` | `strategy_id`, `timestamp`, `(strategy_id, symbol, timestamp)` |
| `market_features` | `id` (UUID) | `strategy_id` (FK), `market_bar_id` (FK), `timestamp`, `log_return`, `abs_return`, `realized_vol`, `atr`, `rsi`, `volume_zscore`, `ema_diff`, `trend_strength`, `iv_change`, `oi_change`, `extra_features_json` | `strategy_id`, `timestamp` |
| `trades` | `id` (UUID) | `id` (UUID), `trade_id`, `strategy_id` (FK), `timestamp`, `symbol`, `side`, `quantity`, `entry_price`, `exit_price`, `gross_pnl`, `net_pnl`, `trade_return`, `fees`, `slippage`, `is_synthetic` | `strategy_id`, `timestamp`, `trade_id` |
| `execution_events` | `id` (UUID) | `event_id` (unique per strategy), `strategy_id` (FK), `order_id`, `timestamp`, `event_type`, `requested_quantity`, `filled_quantity`, `execution_price`, `latency_ms`, `rejection_reason` | `strategy_id`, `timestamp`, `event_id` |
| `model_versions` | `id` (UUID) | `strategy_id` (FK), `model_type` (`HMM`/`GMM`), `version`, `artifact_path`, `scaler_path`, `state_mapping_json`, `converged`, `n_iter`, `log_likelihood`, `state_occupancy_json`, `train_start`, `train_end`, `seed` | `strategy_id` |
| `regime_predictions` | `id` (UUID) | `strategy_id` (FK), `model_version_id` (FK), `timestamp`, `predicted_regime`, `prob_stable`, `prob_transition`, `prob_high_vol`, `realized_vol`, `india_vix`, `benchmark_gmm_regime`, `is_forward_only` | `strategy_id`, `timestamp` |
| `decay_detector_states` | `id` (UUID) | `strategy_id` (FK), `trade_id_ref` (FK `trades.id`), `timestamp`, `standardized_return`, `cusum_stat`, `cusum_threshold`, `cusum_alert`, `ph_running_mean`, `ph_stat`, `ph_threshold`, `ph_alert`, `rolling_win_rate`, `rolling_mean_return`, `drawdown_pct` | `strategy_id`, `timestamp` |
| `health_snapshots` | `id` (UUID) | `strategy_id` (FK), `timestamp`, `regime_risk`, `decay_risk`, `volatility_risk`, `drawdown_risk`, `weighted_risk`, `health_score`, `grade`, `hard_limit_breached`, `hard_limit_reason`, `data_status`, `model_version`, `baseline_version`, `explanation_json` | `strategy_id`, `timestamp` |
| `incidents` | `id` (UUID) | `strategy_id` (FK), `category`, `severity`, `status` (`OPEN`/`ACKNOWLEDGED`/`RESOLVED`), `title`, `summary`, `opened_at`, `acknowledged_at`, `resolved_at`, `acknowledged_by`, `health_snapshot_id` (FK), `correlation_id` | `strategy_id`, `opened_at` |
| `alerts` | `id` (UUID) | `alert_id` (unique), `strategy_id` (FK), `incident_id` (FK), `category`, `severity`, `detection_source`, `message`, `suppressed`, `cooldown_until`, `acknowledged`, `resolved`, `timestamp` | `strategy_id`, `incident_id`, `alert_id`, `timestamp` |
| `policy_decisions` | `id` (UUID) | `strategy_id` (FK), `health_snapshot_id` (FK), `incident_id` (FK nullable), `timestamp`, `recommended_action`, `reason`, `hard_override`, `cooldown_active`, `deduplicated`, `rule_trace_json` | `strategy_id`, `incident_id`, `timestamp` |
| `action_requests` | `id` (UUID) | `strategy_id` (FK), `policy_decision_id` (FK), `incident_id` (FK nullable), `action_type`, `status` (`PENDING_APPROVAL`/`APPROVED`/`REJECTED`/`EXECUTED`/`FAILED`), `idempotency_key` (unique), `execution_mode` (`PAPER`), `requested_at`, `reviewed_by`, `reviewed_at`, `review_note`, `target_size_multiplier` | `strategy_id`, `incident_id`, `idempotency_key` |
| `action_logs` | `id` (UUID) | `action_request_id` (FK), `strategy_id` (FK), `timestamp`, `execution_mode`, `adapter_name`, `status`, `reconciled`, `details_json` | `strategy_id`, `timestamp` |
| `forensic_reports` | `id` (UUID) | `incident_id` (FK), `strategy_id` (FK), `generated_at`, `provider`, `model_name`, `is_fallback`, `evidence_refs_json`, `report_json`, `raw_markdown` | `incident_id`, `strategy_id` |
| `replay_runs` | `id` (UUID) | `strategy_id` (FK), `created_by` (FK), `name`, `train_start`, `train_end`, `eval_start`, `eval_end`, `config_json`, `status`, `created_at`, `completed_at` | `strategy_id`, `created_at` |
| `replay_metrics` | `id` (UUID) | `replay_run_id` (FK), `detection_lead_time_bars`, `drawdown_avoided_pct`, `false_alarm_rate`, `false_alerts_per_strategy_week`, `guarded_max_drawdown_pct`, `unguarded_max_drawdown_pct`, `guarded_total_return_pct`, `unguarded_total_return_pct`, `interventions_count`, `missed_detections_count`, `timeline_json` | `replay_run_id` |
| `audit_logs` | `id` (UUID) | `timestamp`, `user_id` (nullable), `strategy_id` (nullable), `event_type`, `model_version`, `correlation_id`, `details_json` | `strategy_id`, `timestamp`, `event_type`, `correlation_id` |
| `system_settings` | `id` (UUID) | `key` (unique), `value_json`, `updated_at`, `updated_by` | `key` |

## Constraints
- Foreign keys enforced (`PRAGMA foreign_keys=ON` on SQLite).
- Unique constraints on `(strategy_id, timestamp, symbol, expiry_date, strike, option_type)` for market bars, `(strategy_id, trade_id)` for trades, `idempotency_key` on `action_requests`.
- Check constraints on health scores (`0 <= health_score <= 100`) and grades (`A`–`E`).

