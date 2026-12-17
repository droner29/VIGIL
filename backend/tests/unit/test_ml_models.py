import numpy as np
import pandas as pd

from backend.features.engineering import compute_causal_market_features, compute_causal_strategy_features
from backend.models.decay.calibration import calibrate_decay_thresholds
from backend.models.decay.cusum import NegativeCusumDetector
from backend.models.decay.page_hinkley import NegativePageHinkleyDetector
from backend.models.regime.hmm_radar import RegimeRadarModel


def _make_bars(n: int = 120, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = pd.date_range("2026-01-01 09:15:00Z", periods=n, freq="5min")
    rets = np.concatenate([rng.normal(0.0002, 0.001, n // 2), rng.normal(-0.001, 0.006, n - n // 2)])
    closes = 24000.0 * np.exp(np.cumsum(rets))
    highs = closes * (1.0 + rng.uniform(0.0005, 0.002, n))
    lows = closes * (1.0 - rng.uniform(0.0005, 0.002, n))
    opens = np.roll(closes, 1)
    opens[0] = 24000.0
    highs = np.maximum(highs, np.maximum(opens, closes))
    lows = np.minimum(lows, np.minimum(opens, closes))
    vols = rng.integers(1000, 5000, n)
    return pd.DataFrame(
        {"timestamp": ts, "open": opens, "high": highs, "low": lows, "close": closes, "volume": vols}
    )


def test_causal_features_have_no_future_leakage():
    bars = _make_bars(80)
    feats_full = compute_causal_market_features(bars)
    bars_modified = bars.copy()
    bars_modified.loc[50:, "close"] *= 1.25
    bars_modified.loc[50:, "high"] *= 1.30
    bars_modified.loc[50:, "low"] *= 1.20
    feats_mod = compute_causal_market_features(bars_modified)

    # Rows 0..49 must be strictly identical
    pd.testing.assert_frame_equal(feats_full.iloc[:50], feats_mod.iloc[:50])


def test_hmm_forward_filtering_and_volatility_ranking(tmp_path):
    bars = _make_bars(150, seed=11)
    feats = compute_causal_market_features(bars)
    train_feats = feats.iloc[:90]
    eval_feats = feats.iloc[90:]

    model = RegimeRadarModel(n_states=3, n_iter=80, random_state=42)
    res = model.fit(train_feats, tmp_path, strategy_id="strat1", version="v1")

    assert set(res.state_mapping.values()) == {"STABLE", "TRANSITION", "HIGH_VOLATILITY"}
    assert abs(sum(res.state_occupancy.values()) - 1.0) < 1e-6

    # Forward-only check: filtering on prefix must match prefix of full eval filtering
    probs_full = model.forward_filter_probabilities(eval_feats)
    probs_prefix = model.forward_filter_probabilities(eval_feats.iloc[:15])
    np.testing.assert_allclose(
        probs_full[["prob_stable", "prob_transition", "prob_high_vol"]].iloc[:15].to_numpy(),
        probs_prefix[["prob_stable", "prob_transition", "prob_high_vol"]].to_numpy(),
        atol=1e-7,
    )
    assert probs_full["benchmark_gmm_regime"].isin(["STABLE", "TRANSITION", "HIGH_VOLATILITY"]).all()


def test_cusum_and_page_hinkley_detect_controlled_drift():
    rng = np.random.default_rng(123)
    baseline = rng.normal(0.004, 0.003, 40)
    drifted = rng.normal(-0.006, 0.004, 25)

    cusum = NegativeCusumDetector(
        baseline_mean=float(np.mean(baseline)),
        baseline_std=float(np.std(baseline, ddof=1)),
        k=0.5,
        threshold=4.0,
    )
    base_res = cusum.run_sequence(baseline.tolist())
    assert not any(r.alert for r in base_res)

    drift_res = cusum.run_sequence(drifted.tolist())
    assert any(r.alert for r in drift_res)

    ph = NegativePageHinkleyDetector(delta=0.001, threshold=0.025)
    ph_base = ph.run_sequence(baseline.tolist())
    assert not any(r.alert for r in ph_base)
    ph_drift = ph.run_sequence(drifted.tolist())
    assert any(r.alert for r in ph_drift)
    assert ph.count == len(baseline) + len(drifted)


def test_calibration_sweep_and_strategy_features():
    train = [0.004, 0.003, 0.005, -0.001, 0.004, 0.003, 0.002, 0.004]
    eval_r = [0.003, 0.002, -0.008, -0.010, -0.012, -0.009, -0.011, -0.015]
    cal = calibrate_decay_thresholds(train, eval_r, known_decay_start_idx=2)
    assert "recommended" in cal
    assert len(cal["sensitivity_grid"]) > 0

    trades = pd.DataFrame(
        {
            "timestamp": pd.date_range("2026-01-01", periods=len(eval_r), freq="1D", tz="UTC"),
            "trade_return": eval_r,
        }
    )
    sf = compute_causal_strategy_features(trades, window=4)
    assert sf["drawdown_pct"].iloc[-1] > 0.0
    assert sf["loss_streak"].iloc[-1] == 6

