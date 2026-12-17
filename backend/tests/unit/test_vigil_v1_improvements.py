from datetime import datetime, timedelta, timezone

import numpy as np

from backend.database.models import Strategy, User
from backend.database.models_delta import DeltaFill, ExchangeConnection
from backend.forensic.llm_adapter import build_deterministic_fallback_report
from backend.intelligence.health_engine import compute_strategy_health
from backend.models.decay.calibration import calibrate_decay_thresholds
from backend.models.regime.hmm_radar import RegimeRadarModel
from backend.policy.policy_gate import evaluate_policy_gate
from scripts.generate_synthetic_data import generate_scenario_frames
from backend.features.engineering import compute_causal_market_features


def test_hmm_dataset_hash_and_vol_baseline_comparison(tmp_path):
    m_df, _, _ = generate_scenario_frames("regime_transition", seed=17)
    feats = compute_causal_market_features(m_df)
    train_df = feats.iloc[:90].copy()
    eval_df = feats.iloc[90:].copy()

    model = RegimeRadarModel(n_states=3, n_iter=60, random_state=42)
    res = model.fit(train_df, tmp_path, "strat-hmm-val", "v_val")
    assert len(res.dataset_hash) == 16
    assert res.evaluation_metrics["vol_separation_ratio"] >= 1.0

    preds = model.forward_filter_probabilities(eval_df)
    assert "baseline_vol_regime" in preds.columns
    assert "inference_confidence" in preds.columns
    assert set(preds["inference_confidence"]).issubset({"HIGH", "LOW_CONFIDENCE"})


def test_decay_calibration_reports_precision_recall_and_baseline():
    rng = np.random.default_rng(99)
    train = rng.normal(0.004, 0.002, 40).tolist()
    eval_r = np.concatenate([rng.normal(0.004, 0.002, 15), rng.normal(-0.008, 0.003, 25)]).tolist()
    cal = calibrate_decay_thresholds(train, eval_r, known_decay_start_idx=15)
    rec = cal["recommended"]
    assert "precision" in rec and "recall" in rec
    assert cal["baseline_detector"]["name"] == "5-Trade Rolling Mean (-0.75 sigma)"


def test_policy_gate_block_and_forensic_10_sections():
    health = compute_strategy_health(
        risk_config={"max_drawdown_pct": 8.0},
        prob_transition=0.2,
        prob_high_vol=0.75,
        cusum_stat=4.8,
        cusum_threshold=4.0,
        ph_stat=0.04,
        ph_threshold=0.03,
        rolling_win_rate=0.30,
        baseline_win_rate=0.60,
        realized_vol=0.28,
        india_vix=22.0,
        drawdown_pct=9.2,
        loss_streak=4,
    )
    pol_block = evaluate_policy_gate(health, "HIGH_VOLATILITY", None, None, allow_block=True)
    assert pol_block.recommended_action == "BLOCK"
    assert pol_block.hard_override is True
    assert "input_snapshot" in pol_block.rule_trace

    evidence = {
        "incident": {"id": "inc-1", "category": "DRAWDOWN_BREACH", "severity": "CRITICAL", "status": "OPEN", "summary": "DD breach", "opened_at": "2026-12-17T00:00:00Z"},
        "strategy": {"id": "s1", "name": "Test Strat", "identifier": "T-1", "instrument": "BTCUSD", "is_synthetic": True},
        "health_snapshots": [{"timestamp": "2026-12-17T00:00:00Z", "health_score": 15.0, "grade": "E", "data_status": "OK"}],
        "regime_states": [{"timestamp": "2026-12-17T00:00:00Z", "predicted_regime": "HIGH_VOLATILITY", "prob_high_vol": 0.8, "prob_transition": 0.1, "prob_stable": 0.1, "realized_vol": 0.3, "benchmark_gmm_regime": "HIGH_VOLATILITY"}],
        "decay_history": [{"timestamp": "2026-12-17T00:00:00Z", "cusum_stat": 4.8, "cusum_threshold": 4.0, "cusum_alert": True, "ph_stat": 0.04, "ph_threshold": 0.03, "ph_alert": True, "rolling_win_rate": 0.3, "rolling_mean_return": -0.01, "drawdown_pct": 9.2}],
        "policy_decisions": [{"recommended_action": "FLATTEN", "hard_override": True, "reason": "Breach"}],
        "trades": [],
        "market_observations": [],
        "actions": [{"action_type": "FLATTEN", "status": "EXECUTED", "execution_mode": "PAPER"}],
        "evidence_refs": ["incident:inc-1"],
    }
    rep_json, md = build_deterministic_fallback_report(evidence)
    assert "action_taken" in rep_json
    assert "OBSERVATION:" in md and "HYPOTHESIS" in md and "RECOMMENDATION:" in md


def test_telemetry_sdk_attribution_reliability_intent_gate_and_judge_mode(test_client):
    client, SessionLocal = test_client
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "v1ops@vigil.in", "full_name": "Ops Quant", "password": "StrongPassword#2026"},
    )
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    s1 = client.post(
        "/api/v1/strategies",
        headers=hdr,
        json={"name": "Alpha Perp Bot", "strategy_identifier": "ALPHA-01", "instrument": "BTCUSD"},
    ).json()
    s2 = client.post(
        "/api/v1/strategies",
        headers=hdr,
        json={"name": "Beta Competing Bot", "strategy_identifier": "BETA-02", "instrument": "BTCUSD"},
    ).json()

    now = datetime.now(timezone.utc)
    # 1. Ingest telemetry events including duplicate + out-of-order + future skew
    t_res = client.post(
        "/api/v1/telemetry/events",
        headers=hdr,
        json={
            "strategy_id": s1["id"],
            "events": [
                {
                    "event_id": "ev-2",
                    "event_type": "FILL",
                    "instrument": "BTCUSD",
                    "order_id": "ord-100",
                    "fill_id": "fill-100",
                    "requested_quantity": 10,
                    "filled_quantity": 10,
                    "execution_price": 90000,
                    "trade_return": -0.02,
                    "fees": 1.2,
                    "execution_latency_ms": 42,
                    "event_timestamp": now.isoformat(),
                },
                {
                    "event_id": "ev-1",
                    "event_type": "FILL",
                    "instrument": "BTCUSD",
                    "order_id": "ord-099",
                    "fill_id": "fill-099",
                    "requested_quantity": 10,
                    "filled_quantity": 10,
                    "execution_price": 91000,
                    "trade_return": 0.01,
                    "fees": 1.0,
                    "execution_latency_ms": 35,
                    "event_timestamp": (now - timedelta(minutes=5)).isoformat(),
                },
                {
                    "event_id": "ev-2",
                    "event_type": "FILL",
                    "instrument": "BTCUSD",
                    "order_id": "ord-100",
                    "fill_id": "fill-100",
                    "event_timestamp": now.isoformat(),
                },
            ],
        },
    )
    assert t_res.status_code == 200
    assert t_res.json()["inserted"] == 2
    assert t_res.json()["duplicates_skipped"] == 1
    assert t_res.json()["completeness_score"] == 100.0

    # 2. Ambiguous instrument rule must NEVER silently assign competing strategies
    db = SessionLocal()
    u = db.query(User).filter(User.email == "v1ops@vigil.in").first()
    conn = ExchangeConnection(user_id=u.id, environment="india_testnet", status="AUTHENTICATED")
    db.add(conn)
    db.commit()
    db.refresh(conn)
    db.add(
        DeltaFill(
            user_id=u.id,
            connection_id=conn.id,
            exchange_fill_id="fill-ambig-1",
            exchange_order_id="ord-ambig-999",
            product_id=27,
            symbol="BTCUSD",
            contract_type="perpetual_futures",
            side="buy",
            size_str="10",
            price_str="90000",
            executed_at_us=int(now.timestamp() * 1_000_000),
            executed_at=now,
        )
    )
    db.commit()
    db.close()

    client.post(
        "/api/v1/telemetry/attribution-rules",
        headers=hdr,
        json={"strategy_id": s1["id"], "rule_type": "INSTRUMENT_EXCLUSIVE", "match_value": "BTCUSD"},
    )
    client.post(
        "/api/v1/telemetry/attribution-rules",
        headers=hdr,
        json={"strategy_id": s2["id"], "rule_type": "INSTRUMENT_EXCLUSIVE", "match_value": "BTCUSD"},
    )
    attr = client.post("/api/v1/telemetry/attribute-delta", headers=hdr).json()
    assert attr["ambiguous_unassigned_count"] == 1

    # 3. Intent Gate blocks when no health evaluation exists yet
    blk = client.post(
        "/api/v1/policy/check-intent",
        headers=hdr,
        json={"strategy_id": s1["id"], "instrument": "BTCUSD", "proposed_exposure_ratio": 1.0},
    ).json()
    assert blk["decision"] == "BLOCK"

    # 4. Judge Interactive Scenario Lab runs HMM + Decay + Policy + Replay + Autopsy cleanly
    j = client.post(
        "/api/v1/judge/scenario",
        headers=hdr,
        json={"scenario": "severe_drawdown", "max_drawdown_pct": 5.0, "slippage_bps": 5.0, "seed": 7},
    )
    assert j.status_code == 200
    j_data = j.json()
    assert j_data["dataset_classification"] == "SYNTHETIC_TEST_SCENARIO"
    assert j_data["health"]["grade"] == "E"
    assert j_data["policy"]["recommended_action"] == "FLATTEN"
    assert j_data["replay_summary"]["drawdown_avoided_pct"] >= 0.0

    # 5. Reliability Centre & Business Impact endpoints return verified telemetry
    rel = client.get("/api/v1/reliability", headers=hdr)
    assert rel.status_code == 200
    assert rel.json()["fail_safe_policy"] == "NO DATA = NO UNJUSTIFIED AUTOMATED ACTION"

    bi = client.get("/api/v1/business-impact", headers=hdr)
    assert bi.status_code == 200
    assert bi.json()["measured_strategy_monitoring"]["strategies_connected"] >= 3

