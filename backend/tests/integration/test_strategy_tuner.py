import io
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from backend.tuner.registry import validate_proposed_configuration


def _register_and_headers(client, email: str = "tuner-user@vigil-risk.in"):
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Tuner Trader", "password": "StrongPassword#2026"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _build_frames(tag: str, symbol: str, market_rets: np.ndarray, vix: np.ndarray, trade_rets: np.ndarray, slippage: float = 0.0002):
    rng = np.random.default_rng(7)
    n_bars = len(market_rets)
    start = datetime(2026, 3, 1, 9, 15, tzinfo=timezone.utc)
    timestamps = [start + timedelta(minutes=15 * i) for i in range(n_bars)]

    closes = 24000.0 * np.exp(np.cumsum(market_rets))
    opens = np.roll(closes, 1)
    opens[0] = 24000.0
    highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.0002, 0.0012, n_bars))
    lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.0002, 0.0012, n_bars))

    m_df = pd.DataFrame(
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

    trade_idx = np.linspace(10, n_bars - 1, len(trade_rets), dtype=int)
    trade_ts = [timestamps[idx].isoformat() for idx in trade_idx]
    net_pnls = np.round(trade_rets * 100000.0, 2)
    fees = np.full(len(trade_rets), 30.0)
    t_df = pd.DataFrame(
        {
            "trade_id": [f"{tag}-T-{i:04d}" for i in range(len(trade_rets))],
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
            "slippage": np.full(len(trade_rets), slippage),
        }
    )
    return m_df, t_df


def _setup_strategy(client, headers, payload, m_df, t_df):
    res = client.post("/api/v1/strategies", headers=headers, json=payload)
    assert res.status_code == 201, res.text
    sid = res.json()["id"]
    assert (
        client.post(
            f"/api/v1/ingest/market/{sid}",
            headers=headers,
            files={"file": ("market.csv", io.BytesIO(m_df.to_csv(index=False).encode()), "text/csv")},
            data={"is_synthetic": "true"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/ingest/trades/{sid}",
            headers=headers,
            files={"file": ("trades.csv", io.BytesIO(t_df.to_csv(index=False).encode()), "text/csv")},
            data={"is_synthetic": "true"},
        ).status_code
        == 200
    )
    assert client.post(f"/api/v1/strategies/{sid}/evaluate", headers=headers).status_code == 200
    return sid


def test_registry_validation_boundaries_invariants_and_environment():
    # Reject out-of-range, unsupported key, cross-field violation, LIVE leverage > 10x
    ok, errs, norm = validate_proposed_configuration(
        {
            "max_position_qty": 20.0,
            "max_order_qty": 30.0,  # invariant fail > max_position_qty
            "max_daily_loss_pct": 12.0,
            "max_drawdown_pct": 8.0,  # invariant fail > max_drawdown_pct
            "max_leverage": 15.0,  # fails LIVE cap
            "duplicate_order_guard": False,  # fails LIVE requirement
            "invented_alpha_param": 999,  # unsupported key
        },
        supported_parameters=[
            "max_position_qty",
            "max_order_qty",
            "max_daily_loss_pct",
            "max_drawdown_pct",
            "max_leverage",
            "duplicate_order_guard",
        ],
        instrument="NIFTY 50",
        environment="LIVE",
        strategy_status="ACTIVE",
    )
    assert ok is False
    assert norm == {}
    joined = " ".join(errs)
    assert "invented_alpha_param" in joined
    assert "max_order_qty cannot exceed max_position_qty" in joined
    assert "max_daily_loss_pct cannot exceed max_drawdown_pct" in joined
    assert "duplicate_order_guard" in joined


def test_four_controlled_strategies_tuner_apply_verify_rollback_and_replay(test_client):
    client, _ = test_client
    headers = _register_and_headers(client)
    rng = np.random.default_rng(202)
    n_bars = 180

    # A. Stable Strategy
    m_a, t_a = _build_frames(
        "A_STABLE",
        "NIFTY50",
        rng.normal(0.0001, 0.0012, n_bars),
        np.full(n_bars, 12.6),
        np.full(40, 0.0038) + rng.normal(0.0, 0.0008, 40),
    )
    id_a = _setup_strategy(
        client,
        headers,
        {"name": "Tuner A Stable", "strategy_identifier": "TUN-A-STABLE", "instrument": "NIFTY 50", "is_synthetic": True},
        m_a,
        t_a,
    )

    # B. Deteriorating Strategy (CUSUM + PH triggered)
    m_b, t_b = _build_frames(
        "B_DECAY",
        "BANKNIFTY",
        rng.normal(0.0001, 0.0013, n_bars),
        np.full(n_bars, 13.5),
        np.concatenate([np.full(22, 0.0042), np.full(18, -0.0115)]),
    )
    id_b = _setup_strategy(
        client,
        headers,
        {
            "name": "Tuner B Deteriorating",
            "strategy_identifier": "TUN-B-DECAY",
            "instrument": "BANK NIFTY",
            "is_synthetic": True,
            "risk_config": {"max_drawdown_pct": 40.0, "cusum_threshold": 3.5, "ph_threshold": 0.025},
        },
        m_b,
        t_b,
    )

    # C. High-Volatility-Sensitive Strategy
    hv_rets = np.concatenate(
        [
            rng.normal(0.0001, 0.0012, 30),
            rng.normal(0.0, 0.0045, 25),
            rng.normal(-0.0008, 0.011, 26),
            rng.normal(0.0001, 0.0014, 49),
            rng.normal(-0.0012, 0.015, 50),
        ]
    )
    hv_vix = np.concatenate(
        [np.full(30, 12.5), np.linspace(14.0, 19.0, 25), np.linspace(21.0, 28.0, 26), np.full(49, 13.0), np.linspace(19.0, 34.0, 50)]
    )
    m_c, t_c = _build_frames(
        "C_VOL",
        "BTCUSD",
        hv_rets,
        hv_vix,
        np.concatenate([np.full(25, 0.0032), rng.normal(-0.005, 0.0035, 15)]),
    )
    id_c = _setup_strategy(
        client,
        headers,
        {
            "name": "Tuner C High-Vol",
            "strategy_identifier": "TUN-C-VOL",
            "instrument": "BTCUSD",
            "strategy_type": "Derivatives",
            "is_synthetic": True,
            "risk_config": {"max_drawdown_pct": 35.0},
        },
        m_c,
        t_c,
    )

    # D. Strategy Exceeding Its Drawdown Budget (positive average return before trailing breach)
    dd_trades = np.concatenate([np.full(25, 0.006), np.full(6, -0.016)])
    assert float(np.mean(dd_trades)) > 0.0
    m_d, t_d = _build_frames(
        "D_DD",
        "ETHUSD",
        rng.normal(0.0001, 0.0013, n_bars),
        np.full(n_bars, 13.0),
        dd_trades,
    )
    id_d = _setup_strategy(
        client,
        headers,
        {
            "name": "Tuner D Drawdown",
            "strategy_identifier": "TUN-D-DD",
            "instrument": "ETHUSD",
            "is_synthetic": True,
            "risk_config": {"max_drawdown_pct": 5.0},
        },
        m_d,
        t_d,
    )

    rec_a = client.post(f"/api/v1/tuner/strategies/{id_a}/improve", headers=headers).json()["recommendation"]
    rec_b = client.post(f"/api/v1/tuner/strategies/{id_b}/improve", headers=headers).json()["recommendation"]
    rec_c = client.post(f"/api/v1/tuner/strategies/{id_c}/improve", headers=headers).json()["recommendation"]
    rec_d = client.post(f"/api/v1/tuner/strategies/{id_d}/improve", headers=headers).json()["recommendation"]

    # 1. Verify strategy-specific differences backed by evidence
    # Stable strategy requires minimal/no destructive cuts compared to riskier strategies
    assert len(rec_a["changes"]) == 0 or all(c["parameter"] == "duplicate_order_guard" for c in rec_a["changes"])

    keys_b = {c["parameter"]: c for c in rec_b["changes"]}
    keys_c = {c["parameter"]: c for c in rec_c["changes"]}
    keys_d = {c["parameter"]: c for c in rec_d["changes"]}

    assert "max_consecutive_losses" in keys_b or "max_risk_per_trade_pct" in keys_b
    assert "max_position_notional" in keys_c or "volatility_exposure_scale" in keys_c
    assert "max_daily_loss_pct" in keys_d
    assert rec_d["proposed_config"]["max_daily_loss_pct"] <= 2.5

    # Verify Replay fairness & non-fabrication
    rep_b = rec_b["replay_comparison"]
    assert rep_b["status"] == "COMPLETED"
    assert rep_b["is_simulation"] is True
    assert rep_b["lookahead_bias"] is False
    assert rep_b["proposed"]["max_drawdown_pct"] <= rep_b["baseline"]["max_drawdown_pct"]

    # 2. Live/active strategy requires explicit approval when auto-apply is OFF
    no_approval = client.post(
        f"/api/v1/tuner/recommendations/{rec_b['id']}/apply",
        headers=headers,
        json={"expected_config_version": 1, "explicit_approval": False},
    )
    assert no_approval.status_code == 403

    # 3. Stale version conflict detection
    stale = client.post(
        f"/api/v1/tuner/recommendations/{rec_b['id']}/apply",
        headers=headers,
        json={"expected_config_version": 99, "explicit_approval": True},
    )
    assert stale.status_code == 409

    # Regenerate fresh recommendation after stale marking and apply cleanly
    rec_b2 = client.post(f"/api/v1/tuner/strategies/{id_b}/improve", headers=headers).json()["recommendation"]
    applied = client.post(
        f"/api/v1/tuner/recommendations/{rec_b2['id']}/apply",
        headers=headers,
        json={"expected_config_version": 1, "explicit_approval": True, "note": "Verified in integration test"},
    )
    assert applied.status_code == 200, applied.text
    app_body = applied.json()
    assert app_body["new_version"] == 2
    assert app_body["verified_config"]["max_consecutive_losses"] == rec_b2["proposed_config"]["max_consecutive_losses"]

    # Confirm overlapping Strategy.risk_config_json synced for Health/Policy coherence
    strat_b = client.get(f"/api/v1/strategies/{id_b}", headers=headers).json()["strategy"]
    assert strat_b["risk_config_json"]["alert_cooldown_minutes"] == app_body["verified_config"]["recovery_cooldown_minutes"]

    # 4. Rollback to v1 creates immutable v3 preserving history
    rb = client.post(
        f"/api/v1/tuner/strategies/{id_b}/rollback/1",
        headers=headers,
        json={"note": "Rollback to baseline v1"},
    )
    assert rb.status_code == 200, rb.text
    rb_body = rb.json()
    assert rb_body["new_version"] == 3
    assert rb_body["verified_config"]["max_consecutive_losses"] == 4
    versions = rb_body["state"]["version_history"]
    assert [v["version_number"] for v in versions][:3] == [3, 2, 1]
    assert versions[0]["event_kind"] == "ROLLBACK"


def test_tuner_refuses_insufficient_data_read_only_webhook_failure_and_isolation(test_client):
    client, _ = test_client
    headers1 = _register_and_headers(client, email="owner1@vigil-risk.in")
    headers2 = _register_and_headers(client, email="other2@vigil-risk.in")

    # 1. Strategy without data -> refuses high-confidence output
    s_empty = client.post(
        "/api/v1/strategies",
        headers=headers1,
        json={"name": "No Data Strategy", "strategy_identifier": "TUN-EMPTY", "instrument": "BTCUSD", "data_provider": "DELTA_EXCHANGE"},
    ).json()
    sid_empty = s_empty["id"]

    # Ownership isolation check
    assert client.get(f"/api/v1/tuner/strategies/{sid_empty}", headers=headers2).status_code == 403

    imp_empty = client.post(f"/api/v1/tuner/strategies/{sid_empty}/improve", headers=headers1).json()["recommendation"]
    assert imp_empty["confidence_level"] == "INSUFFICIENT_DATA"
    assert imp_empty["refusal_reason"] is not None
    assert imp_empty["changes"] == []

    # Applying refused recommendation fails cleanly
    app_empty = client.post(
        f"/api/v1/tuner/recommendations/{imp_empty['id']}/apply",
        headers=headers1,
        json={"expected_config_version": 1, "explicit_approval": True},
    )
    assert app_empty.status_code == 400

    # 2. Seed data on DELTA_EXCHANGE strategy -> defaults to DELTA_READONLY adapter!
    rng = np.random.default_rng(55)
    m_df, t_df = _build_frames(
        "DRO",
        "BTCUSD",
        rng.normal(0.0, 0.004, 150),
        np.linspace(14.0, 29.0, 150),
        np.concatenate([np.full(20, 0.004), np.full(15, -0.012)]),
    )
    client.post(
        f"/api/v1/ingest/market/{sid_empty}",
        headers=headers1,
        files={"file": ("m.csv", io.BytesIO(m_df.to_csv(index=False).encode()), "text/csv")},
        data={"is_synthetic": "true"},
    )
    client.post(
        f"/api/v1/ingest/trades/{sid_empty}",
        headers=headers1,
        files={"file": ("t.csv", io.BytesIO(t_df.to_csv(index=False).encode()), "text/csv")},
        data={"is_synthetic": "true"},
    )
    assert client.post(f"/api/v1/strategies/{sid_empty}/evaluate", headers=headers1).status_code == 200

    imp_ro = client.post(f"/api/v1/tuner/strategies/{sid_empty}/improve", headers=headers1).json()
    assert imp_ro["state"]["profile"]["is_read_only"] is True
    assert imp_ro["recommendation"]["status"] == "READ_ONLY_EXPORT"

    # Never fake remote write in READ-ONLY mode
    fail_ro = client.post(
        f"/api/v1/tuner/recommendations/{imp_ro['recommendation']['id']}/apply",
        headers=headers1,
        json={"expected_config_version": 1, "explicit_approval": True},
    )
    assert fail_ro.status_code == 400
    assert "READ-ONLY" in fail_ro.json()["detail"]

    # Downloadable config export succeeds with verified recommendation details
    exp = client.get(f"/api/v1/tuner/recommendations/{imp_ro['recommendation']['id']}/export", headers=headers1)
    assert exp.status_code == 200
    assert exp.json()["export_format"] == "vigil-strategy-risk-config/v1"

    # 3. Restrict supported_parameters -> unsupported params never proposed; REST webhook unreachable reconciles safely!
    cfg_wh = client.put(
        f"/api/v1/tuner/strategies/{sid_empty}/adapter",
        headers=headers1,
        json={
            "adapter_type": "REST_WEBHOOK",
            "environment": "TESTNET",
            "supported_parameters": ["max_daily_loss_pct", "max_drawdown_pct"],
            "adapter_endpoint": "http://127.0.0.1:59999/unreachable",
            "adapter_secret": "super-secret-token-never-exposed",
        },
    )
    assert cfg_wh.status_code == 200
    wh_profile = cfg_wh.json()["profile"]
    assert set(wh_profile["supported_parameters"]) == {"max_daily_loss_pct", "max_drawdown_pct"}
    assert "super-secret-token-never-exposed" not in str(cfg_wh.json())

    imp_wh = client.post(f"/api/v1/tuner/strategies/{sid_empty}/improve", headers=headers1).json()["recommendation"]
    # Only supported parameters proposed
    assert set(imp_wh["proposed_config"].keys()) <= {"max_daily_loss_pct", "max_drawdown_pct"}

    # Failed webhook apply reconciles instead of bumping version
    app_wh = client.post(
        f"/api/v1/tuner/recommendations/{imp_wh['id']}/apply",
        headers=headers1,
        json={"expected_config_version": 1, "explicit_approval": True},
    )
    assert app_wh.status_code == 400
    state_after = client.get(f"/api/v1/tuner/strategies/{sid_empty}", headers=headers1).json()
    assert state_after["profile"]["config_version"] == 1
    assert state_after["version_history"][0]["event_kind"] == "FAILED_RECONCILED"

