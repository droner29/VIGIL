# VIGIL v1.0 — Test Plan

## 1. Backend Unit Tests (`backend/tests/unit/`)
- **Validation**: Market OHLCV schema/type checks, negative prices/OHLC invariant violation, duplicate detection, options expiry separation.
- **Features**: Causal calculation verification (modifying future rows does not alter past features), ATR/RSI/realized vol/strategy rolling metrics.
- **Regime Radar (HMM & GMM)**: Training convergence, volatility-based state mapping (`STABLE < TRANSITION < HIGH_VOLATILITY`), forward-only filtering parity with truncated sequences (zero look-ahead), GMM benchmark output.
- **Decay Meter**: Standardized CUSUM detects controlled negative drift; Page-Hinkley detects controlled mean shift and persists state across sequential calls; calibration sweep outputs sensitivity metrics.
- **Health & Policy**: Normalized risk components, missing/stale data penalties, grade thresholds (A–E), hard drawdown override forces Grade E / `FLATTEN`, deterministic cooldown and duplicate suppression.

## 2. Backend Integration Tests (`backend/tests/integration/`)
- User registration, login, JWT verification, and unauthorized access rejection.
- Strategy CRUD, baseline creation, CSV preview & ingestion persistence.
- End-to-end pipeline: ingest -> features -> HMM train -> evaluate -> health snapshot -> alert/incident -> policy -> action approval -> paper execution -> audit log.
- Forensic AI RAG retrieval + deterministic fallback report structure and evidence traceability.
- Historical replay guarded vs. unguarded reproducibility and metrics computation.

## 3. Security Tests (`backend/tests/security/`)
- Unauthorized action approval returns `401`/`403`.
- Duplicate action approval / idempotency key conflict protection.
- Invalid or nonexistent strategy UUIDs return clean `404`/`422` without stack traces.
- LLM prompt injection payloads in strategy descriptions/trade notes cannot trigger policy actions or override system instructions.
- Settings & health endpoints never expose raw LLM or broker secrets.
- Audit log completeness for critical state transitions.

## 4. Frontend Tests (`frontend/src/__tests__/`)
- Navigation sidebar rendering and route protection.
- Login/register form validation.
- Dashboard loading, error, and empty states.
- Strategy creation form validation and Strategy Detail tabs.
- Alert acknowledgement/resolution interactions.

