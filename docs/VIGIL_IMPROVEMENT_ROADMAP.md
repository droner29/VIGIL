# VIGIL 1.0 — Engineering Improvement Roadmap

Executing via small, verified Extreme Programming iterations:

1. **Iteration 1 — UI Fixes from Running VIGIL & Navigation Realignment**:
   - Fix all visual/financial bugs in `DeltaExchangePage.tsx` & `routes_delta.py` (eliminate `$11,317.8` & `CRITICAL_BREACH` clipping, fix `Balanced (1.0` dropdown truncation, normalize currency formatting `.toFixed(2)`, fix BarChart dual-metric clarity & X-axis labels, suppress misleading perpetual IV, sync ticker/mark consistency).
   - Restore the clear 10-item VIGIL 1.0 primary navigation (`Overview`, `My Strategies`, `Regime Radar`, `Decay Meter`, `Strategy Health`, `Alerts`, `Forensic Autopsy`, `Replay Analytics`, `Delta Exchange`, `Settings`) while keeping Trade DNA / Position Guard accessible under Delta tools.
   - Persist `/api/v1/delta/*` vault credentials via AES-256-GCM DB storage so secrets survive restarts cleanly.

2. **Iteration 2 — Strategy Telemetry SDK, REST Ingestion & Explicit Fill Attribution**:
   - Add `TelemetryEvent` DB migration + `vigil_sdk/client.py` lightweight Python SDK + `POST /api/v1/telemetry/events` & `POST /api/v1/telemetry/attribute-delta`.
   - Enforce schema validation, duplicate `event_id` detection, out-of-order timestamp sorting, clock-skew detection (`abs(client_ts - server_ts)`), stale-data gating, and data completeness scoring (`0..100%`).
   - Support explicit order-ID / `client_order_id` prefix attribution rules (never silently assigning ambiguous Delta fills).

3. **Iteration 3 — Quantitative Validation: HMM, CUSUM, Page-Hinkley, Health & Policy `BLOCK`**:
   - Persist `dataset_hash`, feature completeness status, transition frequency, occupancy, and baseline vol-threshold vs GMM vs HMM out-of-sample evaluation metrics in `RegimeRadarModel`.
   - Persist CUSUM & Page-Hinkley calibration precision, recall, F1, false-alerts/week, and simple moving-average baseline comparison; fix incremental state persistence.
   - Add `BLOCK` policy outcome & `POST /api/v1/policy/check-intent` controlled intent gate, persisting `input_snapshot_json` & `model_versions_json`.

4. **Iteration 4 — Fair Replay, 10-Section Evidence Forensic Autopsy, Data Reliability & Business Value**:
   - Fix `HistoricalReplayEngine` ground-truth deterioration definition (sustained negative rolling mean / sustained multi-bar drawdown rather than single-bar Gaussian noise), track explicit intervention slippage cost bps, and compare unguarded vs guarded fairly.
   - Add `action_taken` & explicit `[OBSERVATION]`, `[HYPOTHESIS]`, `[RECOMMENDATION]` labels across all 10 Forensic Autopsy sections.
   - Add `/api/v1/reliability` endpoint + UI Reliability Panel, `/api/v1/business-impact` metrics + worked replay comparison, and `/api/v1/judge/scenario` interactive scenario mode (Live Delta vs Historical Replay vs Synthetic clearly tagged).

5. **Iteration 5 — Full Automated Test Verification, Browser/Responsive Check & Live Tunnel**:
   - Expand unit + integration tests for every critical mathematical, attribution, `BLOCK`, look-ahead, and security gate.
   - Verify `npm test`, `tsc -b && vite build`, `pytest`, local `http://127.0.0.1:8000`, and live Cloudflare HTTPS URL.

