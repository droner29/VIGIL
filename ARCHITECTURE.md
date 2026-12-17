# VIGIL v1.0 — System Architecture

## Positioning
**VIGIL** (*Runtime Strategy Intelligence and Risk Protection Platform*) monitors live or replayed algorithmic trading strategies to detect statistical edge deterioration, market regime shifts, and risk-limit breaches in real time. VIGIL does **not** generate trading signals or execute unrestricted autonomous live trades.

## End-to-End Data & Control Flow

```
Market Data (OHLCV / Options / VIX) + Strategy Telemetry (Trades / Executions)
        │
        ▼
[S01 Data Ingestion] ──► CSV / Parquet / Provider Adapter Interface
        │
        ▼
[S02 Validation & Normalization] ──► Schema, Types, Duplicates, Expiry Isolation, Quality Report
        │
        ▼
[S03 Database & Storage] ──► SQLite (Dev) / PostgreSQL (Prod) via SQLAlchemy Repository Layer
        │
        ▼
[S04 Feature Engineering] ──► Causal Market, Options & Strategy Rolling Features
        │
        ├──────────────────────────────┐
        ▼                              ▼
[S05 Regime Radar]             [S06 Decay Meter]
- Gaussian HMM (hmmlearn)      - Standardized Negative CUSUM
- Forward-Only Filtering       - Persistent One-Sided Page-Hinkley
- GMM Benchmark Comparison     - Replay-Based Threshold Calibration
        │                              │
        └──────────────┬───────────────┘
                       ▼
[S07 Strategy Health Engine]
- Normalized R, D, V, L ∈ [0, 100]
- Stale/Missing Data Penalties & Hard Risk-Limit Overrides
- Weighted Health Score (0–100) & Grade (A–E)
                       │
                       ▼
[S08 Deterministic Policy Gate]
- Rule-Based Mapping (MONITOR / NOTIFY / SIZE_DOWN / HEDGE / FLATTEN)
- Cooldowns, Duplicate Suppression & Critical Override Bypass
                       │
                       ▼
[S09 Action Adapter] ──► Approval Workflow ──► Paper Executor & Reconciliation (No Live Broker)
                       │
                       ▼
[S12 Audit & Replay Engine] ◄──── [S10 Forensic AI (Read-Only RAG)]
- Immutable Audit Trail           - Telemetry Retrieval & Evidence Grounding
- Guarded vs Unguarded Replay     - Gemini / OpenAI / Deterministic Fallback
```

## Subsystems (S01–S12)

| ID | Subsystem | Location | Responsibility |
|---|---|---|---|
| S01 | Data Ingestion | `backend/ingestion/` | CSV, Parquet, and Indian market provider interfaces |
| S02 | Validation & Normalization | `backend/validation/` | Strict schema checks, duplicate detection, options contract validation |
| S03 | Database & Storage | `backend/database/` | ORM models, migrations, indexes, repositories |
| S04 | Feature Engineering | `backend/features/` | Causal market, options, and strategy telemetry features |
| S05 | Regime Radar | `backend/models/regime/` | 3-state Gaussian HMM (forward-only inference) + GMM benchmark |
| S06 | Decay Meter | `backend/models/decay/` | Standardized CUSUM, persistent Page-Hinkley, threshold calibration |
| S07 | Strategy Health Engine | `backend/intelligence/` | Risk aggregation, missing/stale handling, hard-limit overrides, A–E grading |
| S08 | Deterministic Policy Gate | `backend/policy/` | Deterministic grade-to-action rules, cooldowns, deduplication |
| S09 | Action Adapter | `backend/actions/` | Idempotent approval workflow, paper execution, broker adapter interface |
| S10 | Forensic AI | `backend/forensic/` | Read-only RAG retrieval, prompt-injection defense, structured autopsies |
| S11 | Dashboard & API | `backend/api/`, `frontend/` | FastAPI REST + WebSocket backend; React TypeScript institutional UI |
| S12 | Audit & Replay Engine | `backend/replay/`, `backend/monitoring/` | Immutable audit logs, heartbeat/staleness monitor, chronological replay |

## Security & Safety Boundaries
1. **LLM Isolation**: The Forensic AI subsystem receives read-only retrieved telemetry and has zero access to policy evaluation, action approval, or broker adapters.
2. **Deterministic Policy**: All protective actions are triggered solely by deterministic rules in `S08`.
3. **Human-in-the-Loop & Paper Mode**: `SIZE_DOWN`, `HEDGE`, and `FLATTEN` requests require explicit authenticated user approval and execute exclusively in `PAPER` mode in v1.0.
4. **Fail-Safe Staleness**: Missing or stale feeds transition the strategy to `DATA_STALE` / `DATA_UNAVAILABLE` and penalize health instead of reporting false safety.
5. **Synthetic Labeling**: Synthetic demonstration datasets carry explicit `is_synthetic=True` metadata and UI badges.

