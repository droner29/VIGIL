from typing import Dict, List

import numpy as np
import pandas as pd


HMM_FEATURE_COLUMNS: List[str] = [
    "log_return",
    "realized_vol",
    "abs_return",
    "atr",
    "volume_zscore",
    "trend_strength",
]


def compute_causal_market_features(
    bars_df: pd.DataFrame,
    vol_window: int = 20,
    atr_window: int = 14,
    rsi_window: int = 14,
    vol_z_window: int = 20,
    fast_ema: int = 12,
    slow_ema: int = 26,
) -> pd.DataFrame:
    """
    Compute strictly causal market and optional options features.
    Row t depends exclusively on observations <= t (no centering, no future shifts).
    """
    if bars_df.empty:
        return pd.DataFrame()

    df = bars_df.sort_values("timestamp", ascending=True).reset_index(drop=True).copy()
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)

    prev_close = close.shift(1).fillna(close)
    log_return = np.log(np.maximum(close, 1e-9) / np.maximum(prev_close, 1e-9))
    abs_return = np.abs(log_return)

    # Realized volatility (annualized using 252 * 75 5m bars or rolling std scaled by sqrt(252))
    realized_vol = (
        log_return.rolling(window=vol_window, min_periods=2).std(ddof=1).fillna(0.0) * np.sqrt(252.0)
    )

    # Causal True Range & ATR (Wilder / EMA)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = true_range.ewm(alpha=1.0 / atr_window, adjust=False, min_periods=1).mean() / np.maximum(close, 1e-9)

    # Causal RSI
    delta = close.diff().fillna(0.0)
    gains = delta.clip(lower=0.0)
    losses = (-delta).clip(lower=0.0)
    avg_gain = gains.ewm(alpha=1.0 / rsi_window, adjust=False, min_periods=1).mean()
    avg_loss = losses.ewm(alpha=1.0 / rsi_window, adjust=False, min_periods=1).mean()
    rs = avg_gain / np.maximum(avg_loss, 1e-9)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = np.where((avg_gain == 0) & (avg_loss == 0), 50.0, rsi)

    # Causal Volume Z-score
    vol_mean = volume.rolling(window=vol_z_window, min_periods=2).mean().fillna(volume)
    vol_std = volume.rolling(window=vol_z_window, min_periods=2).std(ddof=1).replace(0.0, np.nan).fillna(1.0)
    volume_zscore = ((volume - vol_mean) / np.maximum(vol_std, 1e-6)).clip(-6.0, 6.0)

    # Causal EMA difference & trend strength
    ema_fast_s = close.ewm(span=fast_ema, adjust=False, min_periods=1).mean()
    ema_slow_s = close.ewm(span=slow_ema, adjust=False, min_periods=1).mean()
    ema_diff = (ema_fast_s - ema_slow_s) / np.maximum(close, 1e-9)
    trend_strength = np.abs(ema_diff) / np.maximum(atr, 1e-4)

    out = pd.DataFrame(
        {
            "timestamp": df["timestamp"],
            "log_return": log_return.astype(float),
            "abs_return": abs_return.astype(float),
            "realized_vol": realized_vol.astype(float),
            "atr": atr.astype(float),
            "rsi": pd.Series(rsi, index=df.index).astype(float),
            "volume_zscore": volume_zscore.astype(float),
            "ema_diff": ema_diff.astype(float),
            "trend_strength": trend_strength.clip(0.0, 20.0).astype(float),
        }
    )

    if "implied_volatility" in df.columns:
        iv = pd.to_numeric(df["implied_volatility"], errors="coerce")
        out["iv_change"] = iv.diff().fillna(0.0)
    else:
        out["iv_change"] = np.nan

    if "open_interest" in df.columns:
        oi = pd.to_numeric(df["open_interest"], errors="coerce")
        out["oi_change"] = oi.pct_change().replace([np.inf, -np.inf], np.nan).fillna(0.0)
    else:
        out["oi_change"] = np.nan

    if "india_vix" in df.columns:
        out["india_vix"] = pd.to_numeric(df["india_vix"], errors="coerce")

    return out


def compute_causal_strategy_features(
    trades_df: pd.DataFrame,
    window: int = 20,
) -> pd.DataFrame:
    """
    Compute causal rolling strategy performance features from trade observations.
    """
    if trades_df.empty:
        return pd.DataFrame()

    df = trades_df.sort_values("timestamp", ascending=True).reset_index(drop=True).copy()
    rets = df["trade_return"].astype(float)

    win_ind = (rets > 0).astype(float)
    rolling_win_rate = win_ind.rolling(window=window, min_periods=1).mean()
    rolling_mean_return = rets.rolling(window=window, min_periods=1).mean()
    rolling_return_std = rets.rolling(window=window, min_periods=2).std(ddof=1).fillna(0.0)

    # Causal rolling profit factor
    pos_rets = rets.clip(lower=0.0).rolling(window=window, min_periods=1).sum()
    neg_rets = (-rets.clip(upper=0.0)).rolling(window=window, min_periods=1).sum()
    rolling_profit_factor = np.where(neg_rets > 1e-9, pos_rets / neg_rets, np.where(pos_rets > 0, 3.0, 1.0))

    # Causal equity curve & drawdown %
    equity = (1.0 + rets).cumprod()
    running_peak = np.maximum.accumulate(equity)
    drawdown_pct = ((running_peak - equity) / np.maximum(running_peak, 1e-9)) * 100.0

    # Causal consecutive loss streak
    streaks: List[int] = []
    cur = 0
    for r in rets.tolist():
        if r < 0:
            cur += 1
        else:
            cur = 0
        streaks.append(cur)

    slippage = df["slippage"].astype(float) if "slippage" in df.columns else pd.Series(0.0, index=df.index)

    return pd.DataFrame(
        {
            "timestamp": df["timestamp"],
            "trade_return": rets,
            "rolling_win_rate": rolling_win_rate.astype(float),
            "rolling_mean_return": rolling_mean_return.astype(float),
            "rolling_return_std": rolling_return_std.astype(float),
            "rolling_profit_factor": pd.Series(rolling_profit_factor, index=df.index).astype(float),
            "drawdown_pct": drawdown_pct.astype(float),
            "loss_streak": pd.Series(streaks, index=df.index, dtype=int),
            "slippage": slippage.astype(float),
        }
    )


def summarize_strategy_features(strat_feats: pd.DataFrame) -> Dict[str, float]:
    if strat_feats.empty:
        return {
            "rolling_win_rate": 0.0,
            "rolling_mean_return": 0.0,
            "rolling_return_std": 0.0,
            "rolling_profit_factor": 1.0,
            "drawdown_pct": 0.0,
            "loss_streak": 0,
        }
    last = strat_feats.iloc[-1]
    return {
        "rolling_win_rate": float(last["rolling_win_rate"]),
        "rolling_mean_return": float(last["rolling_mean_return"]),
        "rolling_return_std": float(last["rolling_return_std"]),
        "rolling_profit_factor": float(last["rolling_profit_factor"]),
        "drawdown_pct": float(last["drawdown_pct"]),
        "loss_streak": int(last["loss_streak"]),
    }

