# VIGIL v1.0 — Demonstration Walkthrough (IIT Bombay Jury Demo)

1. **Launch Backend & Frontend**: Start FastAPI (`uvicorn backend.api.main:app --port 8000`) and Vite (`npm run dev` on port `5173`).
2. **Demo Sign-In**: On `/login`, click **Local Development Demo Login** (all seeded strategies are explicitly tagged `[SYNTHETIC]` and never claim to be real NSE feeds).
3. **Command Dashboard (`/`)**: Observe top-level KPIs across the 4 seeded Indian-market synthetic strategies (Grade A/B vs C vs D/E), health timeline, market regime counts, active incidents, and pending `PAPER` protective actions.
4. **Regime Radar (`/regime`)**: Select *NIFTY Strangle Regime-Shift [SYNTHETIC]* to inspect forward-only HMM posterior probabilities transitioning from `STABLE` to `HIGH_VOLATILITY` as India VIX rises, alongside the GMM benchmark.
5. **Decay Meter (`/decay`)**: Select *BANKNIFTY Intraday Decay [SYNTHETIC]* to inspect standardized negative CUSUM and Page-Hinkley statistics crossing calibrated thresholds, plus the underlying trade return observations.
6. **Hard-Limit Override & Action Approval (`/health` & `/alerts`)**: Select *NIFTY Straddle Hard-Limit [SYNTHETIC]* to verify that an >8% drawdown breach overrides weighted scoring to Grade E and forces a `FLATTEN` recommendation. Approve the pending action in **Alert Centre** and inspect its `PAPER` execution log.
7. **Forensic Autopsy (`/forensic`)**: Open an incident's 9-section Forensic Autopsy report showing traceable evidence references (`health:*`, `regime:*`, `decay:*`, `policy:*`) and explicit deterministic-fallback labeling when no external LLM API key is set.
8. **Zero-Lookahead Replay (`/replay`)**: Run or inspect a historical replay comparing **VIGIL Guarded Equity** vs. **Unguarded Equity**, detection lead time, drawdown avoided, false-alarm rate, and calibration sensitivity.
9. **Audit Trail (`/audit`)**: Verify every ingestion, model training, evaluation, approval, autopsy, and replay event is immutably logged with correlation IDs.

