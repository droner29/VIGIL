# VIGIL 1.0 — Quantitative & Model Validation Report

## 1. Regime Radar (`backend/models/regime/hmm_radar.py`)
- **Causal Features (`backend/features/engineering.py`)**: `log_return`, `realized_vol`, `abs_return`, `atr`, `volume_zscore`, `trend_strength` (plus optional causal `iv_change`, `oi_change`, `india_vix`). Zero `.shift(-k)` or centered rolling windows.
- **Temporal Separation**: `StandardScaler` is fit strictly on chronological training slice `X_train` before transforming evaluation rows.
- **Forward Filtering**: Uses custom forward log-alpha recursion `P(q_t = i | X_1..X_t)` (`forward_filter_probabilities`) — never `hmmlearn`'s forward-backward `predict_proba` (which smooths using future observations!).
- **Deterministic State Mapping**: Raw HMM state indices (`0, 1, 2`) are sorted on training-period empirical `realized_vol` mean (tie-breaking on `abs_return`) into `STABLE`, `TRANSITION`, `HIGH_VOLATILITY`.
- **Benchmarks & Limitations**: Compares sequential HMM against memoryless diagonal GMM AND a simple rolling realized-volatility threshold baseline across out-of-sample transition frequency, occupancy stability, and detection lead time. Sparse/incomplete feature vectors suppress high-confidence claims.

## 2. Decay Meter (`backend/models/decay/`)
- **Normalization**: `z_t = (r_t - baseline_mean) / max(baseline_std, 1e-6)` using training-window baseline moments; explicitly flags `LOW_CONFIDENCE` when sample count `< 10` or `baseline_std <= 1e-5`.
- **CUSUM**: One-sided negative drift `S_t = max(0, S_{t-1} - z_t - k)` (default reference `k=0.5`, calibrated `h`). Single random losing trades do not exceed typical thresholds unless followed by sustained negative drift.
- **Page-Hinkley**: Persistent running mean `mu_t`, cumulative deviation `U_t = U_{t-1} + (mu_t - r_t - delta)`, minimum `m_t = min(m_{t-1}, U_t)`, statistic `PH_t = U_t - m_t >= threshold`.
- **Calibration (`calibration.py`)**: Chronological grid search over `(k, h_c, delta, h_p)` reporting Precision, Recall, Detection Delay, False Alarm Rate, False Alerts/Strategy-Week, and comparison against a naive rolling-mean baseline.

## 3. Strategy Health Engine & Policy Gate
- **Formula**: `Risk = 0.25R + 0.35D + 0.15V + 0.25L` (configurable per strategy; explicitly documented as heuristic operational weights rather than statistically estimated weights), `Health = 100 - Risk`.
- **Grade Scale**: `A (>=85 Intact)`, `B (>=70 Stable)`, `C (>=50 Drift)`, `D (>=30 Weak)`, `E (<30 Dead/Critical)`.
- **Precedence Invariant**: Hard risk-limit breaches (`drawdown >= max_drawdown_pct`, `exposure > max_position_exposure`, critical failure) override weighted scores -> Grade E (`health_score <= 15`) -> immediate `FLATTEN` / `BLOCK`. Missing or stale telemetry receives explicit non-zero uncertainty penalties and caps Health Score (`<=35` / `<=55`) with `NO DATA = NO UNJUSTIFIED ACTION`.

## 4. Counterfactual Replay Methodology
- Identical initial equity (`100.0`), market bars, timestamps, trade sequence, explicit slippage + commission (`bps`), and causal inference at `t`.
- Deterioration ground truth is measured from rolling out-of-sample negative expectation and sustained unguarded drawdown episodes rather than single-bar tail outliers.

