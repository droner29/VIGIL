# VIGIL v1.0 — Implementation Plan

## Objective
Build VIGIL v1.0 (**Runtime Strategy Intelligence and Risk Protection Platform**), a production-oriented algorithmic trading strategy health monitoring system tailored for Indian markets (NSE, NIFTY 50, BANK NIFTY, NIFTY Options, India VIX) with a primary demonstration strategy of a NIFTY Options Short-Strangle.

## Implementation Phases

### Phase 1 — Repository Inspection & Architecture
- Inspect existing workspace (`d:\vigil` initialized fresh with Python 3.13.15, Node v26.14.0, npm 11.21.3).
- Establish directory structure (`backend/`, `frontend/`, `data/`, `models/`, `docs/`, `scripts/`).
- Create foundational architectural, schema, API, model, and test specifications.
- Configure `.env.example`, `.gitignore`, and `requirements.txt`.

### Phase 2 — Database, Schemas & Data Ingestion (S01, S02, S03)
- Configure environment-driven settings (`backend/config/settings.py`) and structured JSON logging (`backend/config/logging.py`).
- Build SQLAlchemy 2.x ORM models (`backend/database/models.py`), session/engine factory supporting SQLite and PostgreSQL (`backend/database/session.py`), Alembic migration configuration, and repository layer (`backend/database/repositories.py`).
- Implement CSV/Parquet ingestion and validation (`backend/validation/`, `backend/ingestion/`) for Market OHLCV, Trade, Extended Trade, Execution Event, and Options Contract datasets, including duplicate detection, missing-value checks, chronological sorting, options expiry separation, and data-quality reporting.
- Implement generic Indian market data provider adapter interface (`backend/ingestion/providers.py`).

### Phase 3 — Feature Engineering & ML Models (S04, S05, S06)
- Causal market, options, and strategy feature engineering (`backend/features/engineering.py`).
- **Regime Radar (`backend/models/regime/`)**:
  - Gaussian HMM (`hmmlearn`) with 3 latent states, diagonal covariance, training-only StandardScaler, forward-only filtering (`_compute_log_likelihood` + forward algorithm without backward pass), volatility-based state ranking (`STABLE`, `TRANSITION`, `HIGH_VOLATILITY`), convergence & occupancy monitoring, model artifact persistence, and GMM benchmark comparison.
- **Decay Meter (`backend/models/decay/`)**:
  - Standardized negative-shift CUSUM detector with configurable $k$ and threshold $h$.
  - One-sided negative-shift Page-Hinkley detector with persistent running mean and cumulative statistic.
  - Detector calibration & sensitivity sweep engine via historical replay.

### Phase 4 — Strategy Health Engine, Policy Gate & Action Adapter (S07, S08, S09)
- **Strategy Health Engine (`backend/intelligence/health_engine.py`)**:
  - Normalized risk components ($R, D, V, L \in [0, 100]$), configurable weighted aggregation ($0.25R + 0.35D + 0.15V + 0.25L$), A–E grade classification, explicit handling of missing/stale inputs (never defaults to zero risk), and hard risk-limit overrides.
- **Deterministic Policy Gate (`backend/policy/policy_gate.py`)**:
  - Deterministic rule engine mapping grades and overrides to `MONITOR`, `NOTIFY`, `SIZE_DOWN`, `HEDGE`, `FLATTEN` recommendations, with cooldowns, duplicate suppression, and critical override bypass.
- **Action Adapter (`backend/actions/adapter.py`)**:
  - Idempotent action requests, approval/rejection workflow, paper-trading executor (clearly labelled `PAPER`), execution reconciliation, and an unimplemented provider stub for future broker/Delta REST API integration.
- **Monitoring Heartbeat (`backend/monitoring/heartbeat.py`)**:
  - Feed staleness detection, `DATA_STALE` / `DATA_UNAVAILABLE` incident emission, and internal event bus (`backend/monitoring/events.py`).

### Phase 5 — Backend APIs & WebSocket Layer (S11 Backend)
- FastAPI application (`backend/api/main.py`) with JWT authentication, bcrypt password hashing, RBAC/ownership checks, pagination, filtering, and consistent error envelopes.
- Full REST API routes (`/api/v1/health`, `/api/v1/auth/*`, `/api/v1/strategies/*`, `/api/v1/ingest/*`, `/api/v1/incidents/*`, `/api/v1/actions/*`, `/api/v1/replay/*`, `/api/v1/audit`, `/api/v1/settings`, `/api/v1/dashboard`).
- WebSocket stream (`/ws/events`) broadcasting all 16 lifecycle event types.

### Phase 6 — Frontend Application (S11 UI)
- React + TypeScript + Vite + Tailwind CSS dark-first institutional trading-risk UI.
- Pages: Login/Register, Dashboard, My Strategies, Strategy Detail (6 tabs), Regime Radar, Decay Meter, Strategy Health, Alert Centre, Forensic Autopsy, Replay & Analytics, Audit Logs, Settings.
- Recharts visualizations with consistent dark institutional styling, muted amber/orange accents, and semantic green/yellow/red risk badges.

### Phase 7 — Forensic AI & RAG Pipeline (S10)
- Read-only evidence retrieval pipeline (`backend/forensic/retriever.py`) assembling market observations, regime probabilities, CUSUM/Page-Hinkley trajectories, health snapshots, policy decisions, and execution logs.
- Provider-independent LLM adapter (`backend/forensic/llm_adapter.py`) supporting Gemini / OpenAI via server-side environment variables, prompt-injection hardening, strict schema grounding, and a clearly labelled deterministic fallback when no API key is configured.

### Phase 8 — Historical Replay Engine & Demonstration Data (S12)
- Chronological zero-lookahead replay engine (`backend/replay/engine.py`) executing identical starting conditions for guarded vs. unguarded simulations with realistic transaction costs, slippage, and execution confirmation.
- Metrics: detection lead time, drawdown avoided, false-alarm rate, false alerts per strategy-week, max drawdown, total return, intervention count, missed detections.
- Synthetic NSE demonstration dataset generator (`scripts/generate_synthetic_data.py`) producing 6 clearly labelled `[SYNTHETIC]` scenarios.

### Phase 9 — Comprehensive Automated Testing
- Backend unit, integration, and security tests (`pytest`).
- Frontend component and navigation tests (`vitest` + React Testing Library).

### Phase 10 — Final Deployment & Verification
- `Dockerfile`, `docker-compose.yml`, end-to-end verification, database seed script (`scripts/seed_demo.py`), and documentation synchronization.

