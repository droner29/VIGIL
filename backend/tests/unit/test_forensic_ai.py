from unittest.mock import patch

from backend.config.settings import get_settings
from backend.forensic.llm_adapter import generate_forensic_explanation


def _sample_evidence():
    return {
        "incident": {
            "id": "inc-123",
            "category": "STRATEGY_DECAY",
            "severity": "HIGH",
            "status": "OPEN",
            "title": "Decay incident",
            "summary": "CUSUM breached",
            "opened_at": "2026-01-05T10:00:00Z",
            "correlation_id": "corr-1",
        },
        "strategy": {
            "id": "strat-1",
            "name": "NIFTY Short Strangle",
            "identifier": "NIFTY-01",
            "instrument": "NIFTY 50",
            "strategy_type": "Options",
            "exchange": "NSE",
            "is_synthetic": True,
            "description": "Short strangle",
            "risk_config": {},
        },
        "market_observations": [],
        "regime_states": [
            {
                "id": "reg-1",
                "timestamp": "2026-01-05T09:45:00Z",
                "predicted_regime": "HIGH_VOLATILITY",
                "prob_stable": 0.1,
                "prob_transition": 0.2,
                "prob_high_vol": 0.7,
                "realized_vol": 0.28,
                "benchmark_gmm_regime": "HIGH_VOLATILITY",
            }
        ],
        "decay_history": [
            {
                "id": "dec-1",
                "timestamp": "2026-01-05T09:50:00Z",
                "cusum_stat": 4.8,
                "cusum_threshold": 4.0,
                "cusum_alert": True,
                "ph_stat": 0.04,
                "ph_threshold": 0.03,
                "ph_alert": True,
                "rolling_win_rate": 0.45,
                "rolling_mean_return": -0.004,
                "drawdown_pct": 5.2,
            }
        ],
        "trades": [],
        "health_snapshots": [
            {
                "id": "hlth-1",
                "timestamp": "2026-01-05T09:55:00Z",
                "health_score": 38.0,
                "grade": "D",
                "regime_risk": 79.0,
                "decay_risk": 85.0,
                "volatility_risk": 72.0,
                "drawdown_risk": 60.0,
                "hard_limit_breached": False,
                "hard_limit_reason": None,
                "data_status": "OK",
                "model_version": "hmm_v1",
            }
        ],
        "policy_decisions": [
            {
                "id": "pol-1",
                "timestamp": "2026-01-05T10:00:00Z",
                "recommended_action": "SIZE_DOWN",
                "reason": "Grade D weak",
                "hard_override": False,
            }
        ],
        "execution_events": [],
        "actions": [],
        "evidence_refs": ["incident:inc-123", "health:hlth-1"],
    }


def test_ai_disabled_forces_deterministic_fallback():
    ev = _sample_evidence()
    res = generate_forensic_explanation(ev, ai_enabled=False)
    assert res["provider"] == "deterministic_fallback"
    assert res["is_fallback"] is True
    assert "disabled by user" in res["fallback_reason"].lower()


def test_missing_api_key_falls_back_cleanly():
    ev = _sample_evidence()
    get_settings.cache_clear()
    with patch("backend.forensic.llm_adapter.get_settings") as mock_set:
        mock_set.return_value.llm_provider = "gemini"
        mock_set.return_value.gemini_api_key = ""
        mock_set.return_value.openai_api_key = ""
        mock_set.return_value.llm_model = "gemini-2.5-flash"
        res = generate_forensic_explanation(ev, ai_enabled=True)
    assert res["provider"] == "deterministic_fallback"
    assert res["is_fallback"] is True
    assert "No API key" in res["fallback_reason"]


def test_gemini_provider_used_when_enabled_and_key_present():
    ev = _sample_evidence()
    mock_report = {
        "incident_summary": "Gemini summary",
        "incident_timeline": ["t1"],
        "what_changed": "Health dropped",
        "statistical_evidence": {"observed_facts": ["CUSUM=4.8"], "statistical_signals": ["Grade D"]},
        "market_context": "High vol",
        "strategy_performance_context": "Drawdown 5.2%",
        "contributing_factors": {"observed_contributing_factors": ["Decay"], "unverified_hypotheses": []},
        "policy_recommendation": "SIZE_DOWN",
        "limitations_and_uncertainty": "Telemetry bounded",
    }
    with patch("backend.forensic.llm_adapter.get_settings") as mock_set, patch(
        "backend.forensic.llm_adapter._call_gemini", return_value=mock_report
    ) as mock_call:
        mock_set.return_value.llm_provider = "gemini"
        mock_set.return_value.gemini_api_key = "test-key"
        mock_set.return_value.llm_model = "gemini-2.5-flash"
        res = generate_forensic_explanation(ev, ai_enabled=True)

    mock_call.assert_called_once()
    assert res["provider"] == "gemini"
    assert res["is_fallback"] is False
    assert res["report_json"]["incident_summary"] == "Gemini summary"

