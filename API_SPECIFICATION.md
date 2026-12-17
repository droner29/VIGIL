# VIGIL v1.0 — API Specification

Base URL: `/api/v1` (JSON payloads, Bearer JWT authentication for protected routes).

## Authentication & System
- `POST /api/v1/auth/register` — Register a user account.
- `POST /api/v1/auth/login` — Authenticate and receive JWT access token.
- `GET /api/v1/auth/me` — Current authenticated user profile.
- `GET /api/v1/health` — System health, database connectivity, and feed heartbeat status.
- `GET /api/v1/dashboard` — Aggregated dashboard metrics, risk overview, recent incidents, and recommendations (supports `strategy_id`, `instrument`, `start_date`, `end_date`, `status` filters).
- `GET /api/v1/settings` / `PUT /api/v1/settings` — Read/update non-secret model, health weight, grade boundary, cooldown, and notification settings.

## Strategies & Monitoring
- `GET /api/v1/strategies` — Paginated/filtered list of strategies.
- `POST /api/v1/strategies` — Register a new strategy and initialize risk config.
- `GET /api/v1/strategies/{id}` — Detailed strategy state and baseline summary.
- `PUT /api/v1/strategies/{id}` — Update strategy configuration, monitoring status (`ACTIVE`, `PAUSED`, `STOPPED`, `ARCHIVED`), or delete/archive.
- `DELETE /api/v1/strategies/{id}` — Archive or delete a strategy.
- `GET /api/v1/strategies/{id}/health` — Latest health snapshot, risk component breakdown, and grade explanation.
- `GET /api/v1/strategies/{id}/history` — Historical health snapshots, rolling performance, and grade transitions.
- `GET /api/v1/strategies/{id}/regime` — Latest HMM regime probabilities, historical timeline, feature indicators, and GMM benchmark comparison.
- `GET /api/v1/strategies/{id}/decay` — CUSUM and Page-Hinkley detector states, thresholds, trade return distribution, and contributing trade observations.
- `GET /api/v1/strategies/{id}/alerts` — Strategy-specific alerts.
- `POST /api/v1/strategies/{id}/evaluate` — Trigger deterministic pipeline evaluation (feature engineering -> HMM/decay inference -> health -> policy).
- `POST /api/v1/strategies/{id}/train-regime` — Train HMM + GMM benchmark on chronological training window.

## Data Ingestion
- `POST /api/v1/ingest/preview` — Validate CSV/Parquet file and return schema/quality report and preview rows without persisting.
- `POST /api/v1/ingest/market/{strategy_id}` — Ingest validated market OHLCV / options CSV or Parquet.
- `POST /api/v1/ingest/trades/{strategy_id}` — Ingest validated simple or extended trade CSV and update baseline/decay detectors.
- `POST /api/v1/ingest/executions/{strategy_id}` — Ingest validated execution event CSV.

## Incidents, Alerts & Actions
- `GET /api/v1/alerts` — Filtered, paginated alert listing across strategies.
- `POST /api/v1/alerts/{id}/acknowledge` — Acknowledge an alert.
- `POST /api/v1/alerts/{id}/resolve` — Resolve an alert.
- `GET /api/v1/incidents` — Filtered list of incidents.
- `GET /api/v1/incidents/{id}` — Detailed incident view with linked telemetry and policy decisions.
- `POST /api/v1/incidents/{id}/acknowledge` / `POST /api/v1/incidents/{id}/resolve` — Transition incident lifecycle.
- `GET /api/v1/incidents/{id}/autopsy` — Retrieve existing or generate read-only Forensic AI autopsy report.
- `GET /api/v1/actions` — List action requests and execution logs.
- `POST /api/v1/actions/{id}/approve` — Approve a pending protective action (executes in `PAPER` mode only).
- `POST /api/v1/actions/{id}/reject` — Reject a pending protective action with reason.

## Replay, Audit & Real-Time
- `POST /api/v1/replay` — Run chronological historical replay (or calibrate detector thresholds).
- `GET /api/v1/replay` — List replay runs.
- `GET /api/v1/replay/{id}/results` — Retrieve guarded vs. unguarded replay metrics and time-series.
- `GET /api/v1/audit` — Paginated, filterable audit logs (`strategy_id`, `event_type`, `correlation_id`, date range).
- `WS /ws/events` — Real-time event stream emitting typed JSON lifecycle events.

