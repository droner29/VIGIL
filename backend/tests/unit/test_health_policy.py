from datetime import datetime, timedelta, timezone

from backend.intelligence.health_engine import compute_strategy_health
from backend.policy.policy_gate import evaluate_policy_gate


def test_health_engine_grades_and_hard_override():
    cfg = {"max_drawdown_pct": 8.0, "max_position_exposure": 1.0}

    # Nominal healthy strategy
    healthy = compute_strategy_health(
        risk_config=cfg,
        prob_transition=0.10,
        prob_high_vol=0.02,
        cusum_stat=0.2,
        cusum_threshold=4.0,
        ph_stat=0.002,
        ph_threshold=0.03,
        rolling_win_rate=0.72,
        baseline_win_rate=0.72,
        realized_vol=0.12,
        india_vix=13.5,
        drawdown_pct=0.8,
        loss_streak=0,
    )
    assert healthy.grade == "A"
    assert healthy.health_score >= 85.0
    assert healthy.hard_limit_breached is False

    # Hard drawdown breach overrides even low regime/decay risk
    breached = compute_strategy_health(
        risk_config=cfg,
        prob_transition=0.05,
        prob_high_vol=0.01,
        cusum_stat=0.1,
        cusum_threshold=4.0,
        ph_stat=0.001,
        ph_threshold=0.03,
        rolling_win_rate=0.70,
        baseline_win_rate=0.70,
        realized_vol=0.12,
        india_vix=13.0,
        drawdown_pct=8.5,
        loss_streak=1,
    )
    assert breached.hard_limit_breached is True
    assert breached.grade == "E"

    policy = evaluate_policy_gate(breached, "STABLE", last_action_at=datetime.now(timezone.utc), last_action_type="FLATTEN", cooldown_minutes=60)
    assert policy.recommended_action == "FLATTEN"
    assert policy.hard_override is True
    assert policy.cooldown_active is False


def test_missing_and_stale_inputs_never_appear_healthy():
    cfg = {"max_drawdown_pct": 8.0}
    missing = compute_strategy_health(
        risk_config=cfg,
        prob_transition=None,
        prob_high_vol=None,
        cusum_stat=None,
        cusum_threshold=4.0,
        ph_stat=None,
        ph_threshold=0.03,
        rolling_win_rate=None,
        baseline_win_rate=None,
        realized_vol=None,
        india_vix=None,
        drawdown_pct=None,
        data_status="DATA_UNAVAILABLE",
    )
    assert missing.health_score <= 35.0
    assert missing.grade in ("D", "E")

    stale = compute_strategy_health(
        risk_config=cfg,
        prob_transition=0.05,
        prob_high_vol=0.01,
        cusum_stat=0.0,
        cusum_threshold=4.0,
        ph_stat=0.0,
        ph_threshold=0.03,
        rolling_win_rate=0.75,
        baseline_win_rate=0.75,
        realized_vol=0.12,
        india_vix=13.0,
        drawdown_pct=0.2,
        data_status="DATA_STALE",
    )
    assert stale.health_score <= 55.0
    assert stale.grade in ("C", "D", "E")


def test_policy_cooldown_and_deduplication():
    cfg = {"max_drawdown_pct": 8.0}
    weak = compute_strategy_health(
        risk_config=cfg,
        prob_transition=0.35,
        prob_high_vol=0.40,
        cusum_stat=4.2,
        cusum_threshold=4.0,
        ph_stat=0.035,
        ph_threshold=0.03,
        rolling_win_rate=0.45,
        baseline_win_rate=0.72,
        realized_vol=0.28,
        india_vix=21.0,
        drawdown_pct=4.5,
        loss_streak=3,
    )
    assert weak.grade in ("D", "E")
    now = datetime.now(timezone.utc)
    pol1 = evaluate_policy_gate(weak, "TRANSITION", last_action_at=None, last_action_type=None, cooldown_minutes=30, now=now)
    assert pol1.recommended_action in ("SIZE_DOWN", "FLATTEN")
    assert pol1.deduplicated is False

    pol2 = evaluate_policy_gate(
        weak,
        "TRANSITION",
        last_action_at=now - timedelta(minutes=5),
        last_action_type=pol1.recommended_action,
        cooldown_minutes=30,
        now=now,
    )
    assert pol2.cooldown_active is True
    assert pol2.deduplicated is True

