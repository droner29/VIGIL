import io
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd


def _register_and_headers(client, email: str = "diff-tester@vigil-risk.in"):
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Differentiation Tester", "password": "StrongPassword#2026"},
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _build_custom_frames(
    *,
    tag: str,
    symbol: str,
    market_rets: np.ndarray,
    vix: np.ndarray,
    trade_rets: np.ndarray,
    seed: int = 11,
):
    rng = np.random.default_rng(seed)
    n_bars = len(market_rets)
    start = datetime(2026, 2, 1, 9, 15, tzinfo=timezone.utc)
    timestamps = [start + timedelta(minutes=15 * i) for i in range(n_bars)]

    closes = 24000.0 * np.exp(np.cumsum(market_rets))
    opens = np.roll(closes, 1)
    opens[0] = 24000.0
    highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.0002, 0.0012, n_bars))
    lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.0002, 0.0012, n_bars))

    market_df = pd.DataFrame(
        {
            "timestamp": [ts.isoformat() for ts in timestamps],
            "symbol": symbol,
            "open": np.round(opens, 2),
            "high": np.round(highs, 2),
            "low": np.round(lows, 2),
            "close": np.round(closes, 2),
            "volume": rng.integers(15000, 60000, n_bars),
            "india_vix": np.round(vix, 2),
            "implied_volatility": np.round(vix * 1.05, 2),
            "open_interest": rng.integers(1500000, 2600000, n_bars),
        }
    )

    trade_indices = np.linspace(10, n_bars - 1, len(trade_rets), dtype=int)
    trade_ts = [timestamps[idx].isoformat() for idx in trade_indices]
    notional = 100000.0
    net_pnls = np.round(trade_rets * notional, 2)
    fees = np.full(len(trade_rets), 30.0)

    trades_df = pd.DataFrame(
        {
            "trade_id": [f"{tag}-TRD-{i:04d}" for i in range(len(trade_rets))],
            "strategy_id": tag,
            "timestamp": trade_ts,
            "symbol": symbol,
            "side": "SHORT",
            "quantity": 50,
            "entry_price": 150.0,
            "exit_price": np.round(150.0 * (1.0 - trade_rets * 2.0), 2),
            "gross_pnl": np.round(net_pnls + fees, 2),
            "net_pnl": net_pnls,
            "trade_return": np.round(trade_rets, 6),
            "fees": fees,
            "slippage": np.full(len(trade_rets), 0.0002),
        }
    )
    return market_df, trades_df


def _create_and_evaluate(client, headers, payload, market_df, trades_df):
    create_res = client.post("/api/v1/strategies", headers=headers, json=payload)
    assert create_res.status_code == 201, create_res.text
    strat_id = create_res.json()["id"]

    m_bytes = market_df.to_csv(index=False).encode("utf-8")
    t_bytes = trades_df.to_csv(index=False).encode("utf-8")
    assert (
        client.post(
            f"/api/v1/ingest/market/{strat_id}",
            headers=headers,
            files={"file": ("market.csv", io.BytesIO(m_bytes), "text/csv")},
            data={"is_synthetic": "true"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/ingest/trades/{strat_id}",
            headers=headers,
            files={"file": ("trades.csv", io.BytesIO(t_bytes), "text/csv")},
            data={"is_synthetic": "true"},
        ).status_code
        == 200
    )

    eval_res = client.post(f"/api/v1/strategies/{strat_id}/evaluate", headers=headers)
    assert eval_res.status_code == 200, eval_res.text
    return strat_id, eval_res.json()


def test_four_controlled_strategies_produce_distinct_assessments(test_client):
    client, _ = test_client
    headers = _register_and_headers(client)
    rng = np.random.default_rng(101)
    n_bars = 180

    # A: Stable strategy — calm market, consistently positive returns
    m_a, t_a = _build_custom_frames(
        tag="STABLE",
        symbol="NIFTY50",
        market_rets=rng.normal(0.0001, 0.0012, n_bars),
        vix=np.full(n_bars, 12.8) + rng.normal(0.0, 0.3, n_bars),
        trade_rets=np.full(40, 0.0038) + rng.normal(0.0, 0.001, 40),
        seed=1,
    )
    id_a, eval_a = _create_and_evaluate(
        client,
        headers,
        {
            "name": "A Stable Strategy",
            "strategy_identifier": "STRAT-A-STABLE",
            "instrument": "NIFTY 50",
            "strategy_type": "Derivatives",
            "is_synthetic": True,
            "risk_config": {"max_drawdown_pct": 8.0},
        },
        m_a,
        t_a,
    )

    # B: Deteriorating strategy — calm market, sharp alpha decay in recent 20 trades
    m_b, t_b = _build_custom_frames(
        tag="DECAY",
        symbol="BANKNIFTY",
        market_rets=rng.normal(0.0001, 0.0014, n_bars),
        vix=np.full(n_bars, 13.5) + rng.normal(0.0, 0.4, n_bars),
        trade_rets=np.concatenate([np.full(22, 0.0042), np.full(18, -0.0115)]),
        seed=2,
    )
    id_b, eval_b = _create_and_evaluate(
        client,
        headers,
        {
            "name": "B Deteriorating Strategy",
            "strategy_identifier": "STRAT-B-DECAY",
            "instrument": "BANK NIFTY",
            "strategy_type": "Options",
            "is_synthetic": True,
            "risk_config": {"max_drawdown_pct": 40.0, "cusum_threshold": 3.5, "ph_threshold": 0.025},
        },
        m_b,
        t_b,
    )

    # C: High-volatility-sensitive strategy — training window contains calm/transition/high-vol examples,
    # followed by calm period then out-of-sample surge into high volatility
    hv_rets = np.concatenate(
        [
            rng.normal(0.0001, 0.0012, 30),   # train calm
            rng.normal(0.0, 0.0045, 25),      # train transition
            rng.normal(-0.0008, 0.011, 26),   # train historical high-vol episode
            rng.normal(0.0001, 0.0014, 49),   # OOS calm
            rng.normal(-0.0012, 0.015, 50),   # OOS tail high-volatility spike
        ]
    )
    hv_vix = np.concatenate(
        [
            np.full(30, 12.5),
            np.linspace(14.0, 19.0, 25),
            np.linspace(21.0, 28.0, 26),
            np.full(49, 13.0),
            np.linspace(19.0, 34.0, 50),
        ]
    )
    hv_trades = np.concatenate([np.full(25, 0.0032), rng.normal(-0.006, 0.004, 15)])
    m_c, t_c = _build_custom_frames(
        tag="HIVOL",
        symbol="BTCUSD",
        market_rets=hv_rets,
        vix=hv_vix,
        trade_rets=hv_trades,
        seed=3,
    )
    id_c, eval_c = _create_and_evaluate(
        client,
        headers,
        {
            "name": "C High-Vol Sensitive Strategy",
            "strategy_identifier": "STRAT-C-VOL",
            "instrument": "BTCUSD",
            "strategy_type": "Derivatives",
            "is_synthetic": True,
            "risk_config": {"max_drawdown_pct": 35.0},
        },
        m_c,
        t_c,
    )

    # D: Drawdown-risk strategy — overall positive average return yet breaches 5% max_drawdown_pct hard limit
    dd_trades = np.concatenate([np.full(25, 0.006), np.full(6, -0.016)])
    assert float(np.mean(dd_trades)) > 0.0
    m_d, t_d = _build_custom_frames(
        tag="DDBREACH",
        symbol="ETHUSD",
        market_rets=rng.normal(0.0001, 0.0013, n_bars),
        vix=np.full(n_bars, 13.0),
        trade_rets=dd_trades,
        seed=4,
    )
    id_d, eval_d = _create_and_evaluate(
        client,
        headers,
        {
            "name": "D Drawdown Breach Strategy",
            "strategy_identifier": "STRAT-D-DD",
            "instrument": "ETHUSD",
            "strategy_type": "Options",
            "is_synthetic": True,
            "risk_config": {"max_drawdown_pct": 5.0},
        },
        m_d,
        t_d,
    )

    # Fetch persisted per-strategy details from API
    decay_b = client.get(f"/api/v1/strategies/{id_b}/decay", headers=headers).json()
    decay_a = client.get(f"/api/v1/strategies/{id_a}/decay", headers=headers).json()
    regime_c = client.get(f"/api/v1/strategies/{id_c}/regime", headers=headers).json()
    regime_a = client.get(f"/api/v1/strategies/{id_a}/regime", headers=headers).json()
    health_d = client.get(f"/api/v1/strategies/{id_d}/health", headers=headers).json()["latest"]

    # 1. Verify Stable A is intact
    assert eval_a["health"]["grade"] in ("A", "B")
    assert eval_a["health"]["health_score"] > 70.0
    assert decay_a["latest"]["cusum_alert"] is False

    # 2. Verify Deteriorating B fired CUSUM/PH decay alerts and has sharply higher decay_risk than A
    assert decay_b["latest"]["cusum_alert"] or decay_b["latest"]["ph_alert"]
    assert eval_b["health"]["decay_risk"] > eval_a["health"]["decay_risk"]
    assert eval_b["health"]["health_score"] < eval_a["health"]["health_score"]

    # 3. Verify High-Vol Sensitive C detects high volatility and scores worse than A on vol/regime risk
    assert regime_c["latest"]["realized_vol"] > regime_a["latest"]["realized_vol"]
    assert (eval_c["health"]["regime_risk"] + eval_c["health"]["volatility_risk"]) > (
        eval_a["health"]["regime_risk"] + eval_a["health"]["volatility_risk"]
    )
    assert eval_c["health"]["health_score"] < eval_a["health"]["health_score"]

    # 4. Verify Drawdown D triggers hard-limit override despite positive average trade return
    assert health_d["hard_limit_breached"] is True
    assert health_d["grade"] == "E"
    assert eval_d["recommended_action"] == "FLATTEN"

    # 5. Updating D's max_drawdown_pct and re-evaluating MUST immediately return the new snapshot (no timestamp tie)
    upd = client.put(
        f"/api/v1/strategies/{id_d}",
        headers=headers,
        json={"risk_config": {"max_drawdown_pct": 25.0}},
    )
    assert upd.status_code == 200
    re_eval_d = client.post(f"/api/v1/strategies/{id_d}/evaluate", headers=headers)
    assert re_eval_d.status_code == 200
    latest_d_after = client.get(f"/api/v1/strategies/{id_d}/health", headers=headers).json()["latest"]
    assert latest_d_after["hard_limit_breached"] is False
    assert latest_d_after["health_score"] > health_d["health_score"]

    # 6. Verify list_strategies returns distinct regimes/drawdowns (no ascending LIMIT=5 staleness!)
    listed = client.get("/api/v1/strategies", headers=headers).json()["items"]
    by_id = {item["id"]: item for item in listed}
    assert by_id[id_a]["latest_health"]["grade"] in ("A", "B")
    assert by_id[id_b]["latest_drawdown_pct"] > by_id[id_a]["latest_drawdown_pct"]
    assert by_id[id_c]["latest_regime"] != "STABLE"
