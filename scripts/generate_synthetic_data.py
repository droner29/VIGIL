"""
Generate clearly labelled [SYNTHETIC] Indian market demonstration datasets for VIGIL v1.0.
Scenarios:
  1. stable_market_short_strangle (NIFTY options short-strangle in range-bound low-VIX regime)
  2. high_volatility_spike (India VIX jump + wide bars)
  3. regime_transition (Stable -> Transition -> High-Volatility shift)
  4. strategy_decay (Gradual negative drift in short-strangle returns)
  5. severe_drawdown (Rapid drawdown breach > 8% hard limit)
  6. missing_feed (Market bars truncated to demonstrate DATA_UNAVAILABLE / DATA_STALE)
"""
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd


def generate_scenario_frames(scenario: str, seed: int = 42) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    n_bars = 180
    timestamps = pd.date_range("2026-01-05 09:15:00Z", periods=n_bars, freq="15min")

    if scenario == "stable_market_short_strangle":
        rets = rng.normal(0.0001, 0.0012, n_bars)
        vix = np.clip(13.0 + rng.normal(0.0, 0.4, n_bars), 11.0, 16.0)
        trade_rets = rng.normal(0.0038, 0.0025, 90)
    elif scenario == "high_volatility_spike":
        rets = np.concatenate([rng.normal(0.0001, 0.0014, 90), rng.normal(-0.0015, 0.0075, 90)])
        vix = np.concatenate([np.full(90, 13.5), np.linspace(14.5, 29.0, 90)]) + rng.normal(0, 0.4, n_bars)
        trade_rets = np.concatenate([rng.normal(0.0035, 0.0025, 45), rng.normal(-0.0065, 0.007, 45)])
    elif scenario == "regime_transition":
        rets = np.concatenate(
            [
                rng.normal(0.0002, 0.0011, 70),
                rng.normal(-0.0003, 0.0032, 50),
                rng.normal(-0.0012, 0.0068, 60),
            ]
        )
        vix = np.concatenate([np.full(70, 12.8), np.linspace(13.5, 19.5, 50), np.linspace(20.0, 27.5, 60)])
        trade_rets = np.concatenate(
            [
                rng.normal(0.0040, 0.0024, 35),
                rng.normal(0.0005, 0.0040, 25),
                rng.normal(-0.0075, 0.0065, 30),
            ]
        )
    elif scenario == "strategy_decay":
        rets = np.concatenate([rng.normal(0.0001, 0.0013, 80), rng.normal(-0.0004, 0.0035, 100)])
        vix = np.concatenate([np.full(80, 13.5), np.linspace(14.0, 21.0, 100)])
        trade_rets = np.concatenate([rng.normal(0.0042, 0.0022, 40), rng.normal(-0.0055, 0.0042, 50)])
    elif scenario == "severe_drawdown":
        rets = np.concatenate([rng.normal(0.0001, 0.0012, 80), rng.normal(-0.0025, 0.008, 100)])
        vix = np.concatenate([np.full(80, 13.2), np.linspace(15.0, 32.0, 100)])
        trade_rets = np.concatenate([rng.normal(0.0038, 0.0022, 40), rng.normal(-0.014, 0.008, 50)])
    elif scenario == "missing_feed":
        # Only 25 stale historical bars, empty recent feed simulation
        n_bars = 25
        timestamps = pd.date_range("2025-11-01 09:15:00Z", periods=n_bars, freq="15min")
        rets = rng.normal(0.0001, 0.0015, n_bars)
        vix = np.full(n_bars, 14.0)
        trade_rets = rng.normal(0.002, 0.003, 15)
    else:
        raise ValueError(f"Unknown scenario: {scenario}")

    closes = 24200.0 * np.exp(np.cumsum(rets))
    opens = np.roll(closes, 1)
    opens[0] = 24200.0
    highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.0003, 0.0018, n_bars))
    lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.0003, 0.0018, n_bars))
    volumes = rng.integers(12000, 85000, n_bars)

    market_df = pd.DataFrame(
        {
            "timestamp": timestamps,
            "symbol": "NIFTY_50_SYNTH",
            "open": np.round(opens, 2),
            "high": np.round(highs, 2),
            "low": np.round(lows, 2),
            "close": np.round(closes, 2),
            "volume": volumes,
            "india_vix": np.round(vix, 2),
            "implied_volatility": np.round(vix * 1.05, 2),
            "open_interest": rng.integers(1500000, 3200000, n_bars),
        }
    )

    trade_indices = np.linspace(5, n_bars - 1, len(trade_rets), dtype=int)
    trade_ts = timestamps[trade_indices]
    notional = 100000.0
    net_pnls = np.round(trade_rets * notional, 2)
    fees = np.full(len(trade_rets), 45.0)
    slippage = np.round(rng.uniform(0.0001, 0.0008, len(trade_rets)), 5)

    trades_df = pd.DataFrame(
        {
            "trade_id": [f"SYN-{scenario[:4].upper()}-{i:04d}" for i in range(len(trade_rets))],
            "strategy_id": scenario,
            "timestamp": trade_ts,
            "symbol": "NIFTY26JAN24200STRANGLE",
            "side": "SHORT",
            "quantity": 50,
            "entry_price": 185.0,
            "exit_price": np.round(185.0 * (1.0 - trade_rets * 4.0), 2),
            "gross_pnl": np.round(net_pnls + fees, 2),
            "net_pnl": net_pnls,
            "trade_return": np.round(trade_rets, 6),
            "fees": fees,
            "slippage": slippage,
        }
    )

    exec_df = pd.DataFrame(
        {
            "event_id": [f"EXE-{scenario[:4].upper()}-{i:04d}" for i in range(len(trade_rets))],
            "strategy_id": scenario,
            "order_id": [f"ORD-{i:04d}" for i in range(len(trade_rets))],
            "timestamp": trade_ts,
            "event_type": "FILL",
            "requested_quantity": 50,
            "filled_quantity": 50,
            "execution_price": trades_df["exit_price"],
            "latency_ms": np.round(rng.uniform(18.0, 95.0, len(trade_rets)), 2),
            "rejection_reason": None,
        }
    )

    return market_df, trades_df, exec_df


def export_all_synthetic_scenarios(out_dir: Path = Path("data/synthetic")) -> Dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    scenarios = [
        ("stable_market_short_strangle", 42),
        ("high_volatility_spike", 43),
        ("regime_transition", 44),
        ("strategy_decay", 45),
        ("severe_drawdown", 46),
        ("missing_feed", 47),
    ]
    paths: Dict[str, str] = {}
    for name, seed in scenarios:
        m_df, t_df, e_df = generate_scenario_frames(name, seed=seed)
        m_path = out_dir / f"{name}_market.csv"
        t_path = out_dir / f"{name}_trades.csv"
        e_path = out_dir / f"{name}_executions.csv"
        m_df.to_csv(m_path, index=False)
        t_df.to_csv(t_path, index=False)
        e_df.to_csv(e_path, index=False)
        paths[name] = str(m_path)
    return paths


if __name__ == "__main__":
    exported = export_all_synthetic_scenarios()
    for k, v in exported.items():
        print(f"Generated [SYNTHETIC] scenario '{k}': {v}")

