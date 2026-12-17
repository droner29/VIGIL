# VIGIL v1.0 — Model Documentation

## 1. Causal Feature Engineering (`S04`)
All features use strictly causal rolling windows ($t$ depends only on $\le t$):
- **Market features**: `log_return`, `abs_return`, `realized_vol` (annualized rolling std of log returns), `atr` (Average True Range), `rsi` (Wilder RSI-14), `volume_zscore`, `ema_diff` (fast EMA minus slow EMA normalized by price), `trend_strength` (absolute normalized EMA slope / ADX proxy).
- **Options features** (when provided): `implied_volatility`, `iv_change`, `oi_change`, `bid_ask_spread`, `option_premium_return`, `time_to_expiry`, `strike_distance`.
- **Strategy features**: rolling win rate, mean trade return, return std, profit factor, drawdown %, loss streak, slippage, execution latency.

## 2. Regime Radar — Gaussian HMM & GMM Benchmark (`S05`)
- **Primary Model**: `hmmlearn.hmm.GaussianHMM` with `n_components=3`, `covariance_type="diag"`, configurable `n_iter`, and reproducible `random_state`.
- **Feature Vector**: `["log_return", "realized_vol", "abs_return", "atr", "volume_zscore", "trend_strength"]`.
- **Leakage Prevention**: `StandardScaler` is fit exclusively on the chronological training window. Inference uses **forward-only filtering** ($\alpha_t(i) = P(O_1 \dots O_t, q_t = i \mid \lambda)$ normalized across states $i$), never `predict_proba` (forward-backward smoothing), ensuring future bars never influence current regime probabilities.
- **State Labeling**: Learned latent states are ranked by training-period mean `realized_vol` (tie-broken by `abs_return`) and mapped deterministically to `STABLE` (lowest vol), `TRANSITION` (middle vol), and `HIGH_VOLATILITY` (highest vol).
- **Benchmark**: A 3-component `GaussianMixture` (diagonal covariance) is fit on the exact same scaled training data for comparison; GMM never replaces HMM automatically.

## 3. Decay Meter — CUSUM & Page-Hinkley (`S06`)
- **Baseline**: Computed from the strategy's training window (`baseline_mean`, `baseline_std`).
- **Standardized Negative CUSUM**:
  $$z_t = \frac{r_t - \mu_0}{\sigma_0}, \quad S_t = \max(0, S_{t-1} - z_t - k)$$
  Triggers when $S_t \ge h_{\text{cusum}}$.
- **One-Sided Negative Page-Hinkley**:
  Tracks running mean $\bar{r}_t$ and cumulative negative deviation $U_t = \sum_{i=1}^t (\bar{r}_i - r_i - \delta)$, keeping persistent running minimum $m_t = \min(m_{t-1}, U_t)$ (or resetting only on explicit baseline recalibration) and statistic $PH_t = U_t - m_t$ (equivalently tracking downward shift $PH_t = \max(0, PH_{t-1} + (\bar{r}_t - r_t - \delta))$). State persists across incoming trades.
- **Calibration**: Grid/sensitivity sweep over $(k, h_{\text{cusum}}, \delta, h_{\text{ph}})$ via historical replay measuring false-alarm rate vs. detection delay.

## 4. Strategy Health Engine (`S07`)
- Normalized component risks $R, D, V, L \in [0, 100]$:
  - $R$: Regime Risk from HMM posterior probabilities ($100 \cdot P(\text{HIGH\_VOL}) + 45 \cdot P(\text{TRANSITION})$).
  - $D$: Decay Risk from normalized CUSUM & Page-Hinkley ratios against thresholds plus win-rate deterioration.
  - $V$: Volatility Risk from realized volatility / India VIX percentile and ATR expansion.
  - $L$: Drawdown Risk from current drawdown relative to strategy max-drawdown limit and loss streak.
- **Stale / Missing Data Handling**: Missing inputs receive explicit non-zero uncertainty risk; `DATA_STALE` or `DATA_UNAVAILABLE` caps or overrides health so monitoring failure never reads as `A: Intact`.
- **Weighted Score**: $\text{Risk} = w_R R + w_D D + w_V V + w_L L$ (defaults: $0.25, 0.35, 0.15, 0.25$), $\text{Health} = 100 - \text{Risk}$.
- **Grades**: A (85–100 Intact), B (70–84.99 Stable), C (50–69.99 Drift), D (30–49.99 Weak), E (0–29.99 Dead).
- **Hard Limits**: Drawdown breach or exposure breach forces Grade E / `FLATTEN` override regardless of weighted score.

