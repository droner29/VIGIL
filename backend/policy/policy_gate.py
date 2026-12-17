from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from backend.intelligence.health_engine import HealthEvaluation


@dataclass
class PolicyEvaluationResult:
    recommended_action: str  # MONITOR | NOTIFY | SIZE_DOWN | HEDGE | FLATTEN
    reason: str
    hard_override: bool
    cooldown_active: bool
    deduplicated: bool
    requires_approval: bool
    target_size_multiplier: float
    rule_trace: Dict[str, Any]


def evaluate_policy_gate(
    health: HealthEvaluation,
    predicted_regime: Optional[str],
    last_action_at: Optional[datetime],
    last_action_type: Optional[str],
    cooldown_minutes: int = 30,
    now: Optional[datetime] = None,
    allow_block: bool = False,
) -> PolicyEvaluationResult:
    """
    Deterministic Policy Gate (S08): MONITOR | NOTIFY | BLOCK | SIZE_DOWN | HEDGE | FLATTEN.
    Completely isolated from any LLM.
    `BLOCK` applies strictly to order intents routed through VIGIL's controlled execution interface.
    """
    current_time = now or datetime.now(timezone.utc)

    # 1. Hard-limit override -> BLOCK incoming risk-increasing intents or immediate FLATTEN
    if health.hard_limit_breached:
        action = "BLOCK" if allow_block else "FLATTEN"
        return PolicyEvaluationResult(
            recommended_action=action,
            reason=health.hard_limit_reason or f"Hard risk-limit breached; {action} enforced.",
            hard_override=True,
            cooldown_active=False,
            deduplicated=False,
            requires_approval=True,
            target_size_multiplier=0.0,
            rule_trace={
                "rule": "HARD_RISK_LIMIT_OVERRIDE",
                "grade": health.grade,
                "health_score": health.health_score,
                "bypassed_cooldown": True,
                "input_snapshot": {
                    "regime_risk": health.regime_risk,
                    "decay_risk": health.decay_risk,
                    "volatility_risk": health.volatility_risk,
                    "drawdown_risk": health.drawdown_risk,
                    "data_status": health.data_status,
                },
            },
        )

    # 2. Data feed failure -> BLOCK new intents or NOTIFY on monitor loop (NO DATA = NO UNJUSTIFIED ACTION)
    if health.data_status in ("DATA_STALE", "DATA_UNAVAILABLE"):
        return PolicyEvaluationResult(
            recommended_action="BLOCK" if allow_block else "NOTIFY",
            reason=f"Monitoring feed status is {health.data_status}; suppressing unjustified entries.",
            hard_override=False,
            cooldown_active=False,
            deduplicated=False,
            requires_approval=False,
            target_size_multiplier=1.0,
            rule_trace={"rule": "DATA_FEED_DEGRADED", "data_status": health.data_status},
        )

    # 3. Grade-to-Action deterministic mapping
    action = "MONITOR"
    target_mult = 1.0
    requires_approval = False
    reason = f"Strategy grade {health.grade} ({health.grade_label}); nominal monitoring."

    if health.grade == "E":
        action = "FLATTEN"
        target_mult = 0.0
        requires_approval = True
        reason = f"Grade E (Dead, score {health.health_score:.1f}): recommend FLATTEN."
    elif health.grade == "D":
        if predicted_regime == "HIGH_VOLATILITY" and health.regime_risk >= 70.0 and health.decay_risk < 65.0:
            action = "HEDGE"
            target_mult = 0.5
            reason = (
                f"Grade D (Weak, score {health.health_score:.1f}) driven by HIGH_VOLATILITY regime: recommend HEDGE."
            )
        else:
            action = "SIZE_DOWN"
            target_mult = 0.5
            reason = f"Grade D (Weak, score {health.health_score:.1f}): recommend SIZE_DOWN to 50%."
        requires_approval = True
    elif health.grade == "C":
        action = "NOTIFY"
        target_mult = 1.0
        requires_approval = False
        reason = f"Grade C (Drift, score {health.health_score:.1f}): operator notification issued."

    # 4. Cooldown & duplicate suppression for non-critical actions
    cooldown_active = False
    deduplicated = False
    if action != "MONITOR" and last_action_at is not None and cooldown_minutes > 0:
        last_ts = last_action_at.replace(tzinfo=timezone.utc) if last_action_at.tzinfo is None else last_action_at
        if current_time - last_ts < timedelta(minutes=cooldown_minutes):
            cooldown_active = True
            if last_action_type == action:
                deduplicated = True

    return PolicyEvaluationResult(
        recommended_action=action,
        reason=reason,
        hard_override=False,
        cooldown_active=cooldown_active,
        deduplicated=deduplicated,
        requires_approval=requires_approval,
        target_size_multiplier=target_mult,
        rule_trace={
            "rule": f"GRADE_{health.grade}_POLICY",
            "grade": health.grade,
            "health_score": health.health_score,
            "regime": predicted_regime,
            "cooldown_active": cooldown_active,
            "deduplicated": deduplicated,
            "input_snapshot": {
                "regime_risk": health.regime_risk,
                "decay_risk": health.decay_risk,
                "volatility_risk": health.volatility_risk,
                "drawdown_risk": health.drawdown_risk,
                "data_status": health.data_status,
            },
        },
    )

