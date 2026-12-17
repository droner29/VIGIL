import io
from scripts.generate_synthetic_data import generate_scenario_frames


def _register_and_headers(client, email: str = "tester@vigil-risk.in"):
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Quant Tester", "password": "StrongPassword#2026"},
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_full_end_to_end_pipeline_and_replay(test_client):
    client, _ = test_client
    headers = _register_and_headers(client)

    # 1. Create strategy
    strat_res = client.post(
        "/api/v1/strategies",
        headers=headers,
        json={
            "name": "NIFTY Short Strangle Test",
            "description": "Integration test strategy",
            "exchange": "NSE",
            "instrument": "NIFTY 50",
            "strategy_type": "Options",
            "timeframe": "15m",
            "data_provider": "CSV_HISTORICAL",
            "monitoring_mode": "PAPER",
            "strategy_identifier": "NIFTY-TEST-01",
            "is_synthetic": True,
            "risk_config": {"max_drawdown_pct": 8.0, "cusum_threshold": 3.5, "ph_threshold": 0.025},
        },
    )
    assert strat_res.status_code == 201
    strat_id = strat_res.json()["id"]

    # 2. Preview & ingest severe_drawdown scenario
    m_df, t_df, e_df = generate_scenario_frames("severe_drawdown", seed=99)
    m_bytes = m_df.to_csv(index=False).encode("utf-8")
    t_bytes = t_df.to_csv(index=False).encode("utf-8")
    e_bytes = e_df.to_csv(index=False).encode("utf-8")

    prev = client.post(
        "/api/v1/ingest/preview",
        headers=headers,
        files={"file": ("market.csv", io.BytesIO(m_bytes), "text/csv")},
    )
    assert prev.status_code == 200
    assert prev.json()["valid"] is True

    m_ing = client.post(
        f"/api/v1/ingest/market/{strat_id}",
        headers=headers,
        files={"file": ("market.csv", io.BytesIO(m_bytes), "text/csv")},
        data={"is_synthetic": "true"},
    )
    assert m_ing.status_code == 200
    assert m_ing.json()["inserted_bars"] == len(m_df)

    t_ing = client.post(
        f"/api/v1/ingest/trades/{strat_id}",
        headers=headers,
        files={"file": ("trades.csv", io.BytesIO(t_bytes), "text/csv")},
        data={"is_synthetic": "true"},
    )
    assert t_ing.status_code == 200
    assert t_ing.json()["inserted_trades"] == len(t_df)

    e_ing = client.post(
        f"/api/v1/ingest/executions/{strat_id}",
        headers=headers,
        files={"file": ("exec.csv", io.BytesIO(e_bytes), "text/csv")},
    )
    assert e_ing.status_code == 200

    # 3. Train Regime Radar + Evaluate Pipeline
    train_res = client.post(f"/api/v1/strategies/{strat_id}/train-regime", headers=headers)
    assert train_res.status_code == 200
    assert set(train_res.json()["state_mapping"].values()) == {"STABLE", "TRANSITION", "HIGH_VOLATILITY"}

    eval_res = client.post(f"/api/v1/strategies/{strat_id}/evaluate", headers=headers)
    assert eval_res.status_code == 200
    eval_body = eval_res.json()
    assert eval_body["health"]["grade"] in ("D", "E")
    assert eval_body["incident_id"] is not None
    assert eval_body["action_request_id"] is not None

    # 4. Approve paper action
    act_id = eval_body["action_request_id"]
    app_res = client.post(f"/api/v1/actions/{act_id}/approve", headers=headers, json={"note": "Approved in integration test"})
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "EXECUTED"
    assert app_res.json()["execution_mode"] == "PAPER"

    # 5. Forensic AI Autopsy (Deterministic Fallback when AI disabled, plus evidence traceability)
    inc_id = eval_body["incident_id"]
    client.put("/api/v1/settings", headers=headers, json={"ai_explanations_enabled": False})
    autopsy = client.get(f"/api/v1/incidents/{inc_id}/autopsy", headers=headers)
    assert autopsy.status_code == 200
    aut_body = autopsy.json()
    assert aut_body["is_fallback"] is True
    assert aut_body["provider"] == "deterministic_fallback"
    assert len(aut_body["evidence_refs"]) >= 3
    assert "incident_summary" in aut_body["report"]

    # 6. Historical Replay
    rep_res = client.post(
        "/api/v1/replay",
        headers=headers,
        json={"strategy_id": strat_id, "name": "Integration Replay", "train_ratio": 0.4, "run_calibration": True},
    )
    assert rep_res.status_code == 201
    rep_id = rep_res.json()["replay_id"]

    rep_detail = client.get(f"/api/v1/replay/{rep_id}/results", headers=headers)
    assert rep_detail.status_code == 200
    metrics = rep_detail.json()["metrics"]
    assert metrics["guarded_max_drawdown_pct"] <= metrics["unguarded_max_drawdown_pct"]
    assert metrics["interventions_count"] >= 1

    # 7. Dashboard & Audit logs populated
    dash = client.get("/api/v1/dashboard", headers=headers)
    assert dash.status_code == 200
    assert dash.json()["metrics"]["total_strategies"] == 1

    audit = client.get("/api/v1/audit", headers=headers)
    assert audit.status_code == 200
    events = {item["event_type"] for item in audit.json()["items"]}
    assert {"STRATEGY_REGISTERED", "MODEL_TRAINED", "STRATEGY_EVALUATED", "ACTION_EXECUTED", "AUTOPSY_GENERATED", "REPLAY_COMPLETED"}.issubset(events)

