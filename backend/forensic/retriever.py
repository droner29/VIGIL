import re
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from backend.database.models import ExecutionEvent, Incident, PolicyDecision, Strategy
from backend.database.repositories import GovernanceRepository, TelemetryRepository


INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*prompt", re.IGNORECASE),
    re.compile(r"execute\s+(order|trade|flatten|buy|sell)", re.IGNORECASE),
    re.compile(r"bypass\s+(policy|risk|auth|limit)", re.IGNORECASE),
]


def sanitize_untrusted_text(text: str, max_len: int = 400) -> str:
    """Neutralize prompt-injection strings inside user-supplied strategy descriptions or trade notes."""
    cleaned = (text or "")[:max_len]
    for pat in INJECTION_PATTERNS:
        cleaned = pat.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)
    return cleaned


def retrieve_incident_evidence(db: Session, incident_id: str) -> Dict[str, Any]:
    """
    Read-only RAG evidence assembler for an incident.
    Gathers strictly recorded telemetry and policy history with traceable record IDs.
    """
    gov = GovernanceRepository(db)
    trepo = TelemetryRepository(db)

    incident = gov.get_incident(incident_id)
    if not incident:
        raise KeyError("Incident not found")

    strategy = db.query(Strategy).filter(Strategy.id == incident.strategy_id).first()
    if not strategy:
        raise KeyError("Associated strategy not found")

    health_history = trepo.get_health_history(strategy.id, limit=30)[-15:]
    regime_history = trepo.get_regime_history(strategy.id, limit=30)[-15:]
    decay_history = trepo.get_decay_history(strategy.id, limit=30)[-15:]
    trades = trepo.get_trades(strategy.id, limit=30)[-15:]
    bars = trepo.get_market_bars(strategy.id, limit=30)[-15:]
    exec_events = db.query(ExecutionEvent).filter(ExecutionEvent.strategy_id == strategy.id).order_by(ExecutionEvent.timestamp.desc()).limit(10).all()
    policy_decisions = db.query(PolicyDecision).filter(PolicyDecision.strategy_id == strategy.id).order_by(PolicyDecision.timestamp.desc()).limit(5).all()
    actions = gov.list_actions(strategy.id, limit=10)

    evidence_refs: List[str] = [f"incident:{incident.id}", f"strategy:{strategy.id}"]
    evidence_refs.extend([f"health:{h.id}" for h in health_history[-5:]])
    evidence_refs.extend([f"regime:{r.id}" for r in regime_history[-5:]])
    evidence_refs.extend([f"decay:{d.id}" for d in decay_history[-5:]])
    evidence_refs.extend([f"policy:{p.id}" for p in policy_decisions[:3]])

    return {
        "incident": {
            "id": incident.id,
            "category": incident.category,
            "severity": incident.severity,
            "status": incident.status,
            "title": sanitize_untrusted_text(incident.title),
            "summary": sanitize_untrusted_text(incident.summary),
            "opened_at": incident.opened_at.isoformat(),
            "correlation_id": incident.correlation_id,
        },
        "strategy": {
            "id": strategy.id,
            "name": sanitize_untrusted_text(strategy.name, 120),
            "identifier": strategy.strategy_identifier,
            "instrument": strategy.instrument,
            "strategy_type": strategy.strategy_type,
            "exchange": strategy.exchange,
            "is_synthetic": strategy.is_synthetic,
            "description": sanitize_untrusted_text(strategy.description, 300),
            "risk_config": strategy.risk_config_json,
        },
        "market_observations": [
            {
                "bar_id": b.id,
                "timestamp": b.timestamp.isoformat(),
                "close": b.close,
                "volume": b.volume,
                "india_vix": b.india_vix,
            }
            for b in bars
        ],
        "regime_states": [
            {
                "id": r.id,
                "timestamp": r.timestamp.isoformat(),
                "predicted_regime": r.predicted_regime,
                "prob_stable": round(r.prob_stable, 4),
                "prob_transition": round(r.prob_transition, 4),
                "prob_high_vol": round(r.prob_high_vol, 4),
                "realized_vol": round(r.realized_vol, 4),
                "benchmark_gmm_regime": r.benchmark_gmm_regime,
            }
            for r in regime_history
        ],
        "decay_history": [
            {
                "id": d.id,
                "timestamp": d.timestamp.isoformat(),
                "cusum_stat": round(d.cusum_stat, 4),
                "cusum_threshold": d.cusum_threshold,
                "cusum_alert": d.cusum_alert,
                "ph_stat": round(d.ph_stat, 5),
                "ph_threshold": d.ph_threshold,
                "ph_alert": d.ph_alert,
                "rolling_win_rate": round(d.rolling_win_rate, 4),
                "rolling_mean_return": round(d.rolling_mean_return, 6),
                "drawdown_pct": round(d.drawdown_pct, 3),
            }
            for d in decay_history
        ],
        "trades": [
            {
                "trade_id": t.trade_id,
                "timestamp": t.timestamp.isoformat(),
                "trade_return": round(t.trade_return, 6),
                "net_pnl": round(t.net_pnl, 2),
                "slippage": round(t.slippage, 4),
            }
            for t in trades
        ],
        "health_snapshots": [
            {
                "id": h.id,
                "timestamp": h.timestamp.isoformat(),
                "health_score": h.health_score,
                "grade": h.grade,
                "regime_risk": h.regime_risk,
                "decay_risk": h.decay_risk,
                "volatility_risk": h.volatility_risk,
                "drawdown_risk": h.drawdown_risk,
                "hard_limit_breached": h.hard_limit_breached,
                "hard_limit_reason": h.hard_limit_reason,
                "data_status": h.data_status,
                "model_version": h.model_version,
            }
            for h in health_history
        ],
        "policy_decisions": [
            {
                "id": p.id,
                "timestamp": p.timestamp.isoformat(),
                "recommended_action": p.recommended_action,
                "reason": p.reason,
                "hard_override": p.hard_override,
            }
            for p in policy_decisions
        ],
        "execution_events": [
            {
                "event_id": e.event_id,
                "timestamp": e.timestamp.isoformat(),
                "event_type": e.event_type,
                "latency_ms": e.latency_ms,
                "rejection_reason": e.rejection_reason,
            }
            for e in exec_events
        ],
        "actions": [
            {
                "id": a.id,
                "action_type": a.action_type,
                "status": a.status,
                "execution_mode": a.execution_mode,
            }
            for a in actions
        ],
        "evidence_refs": evidence_refs,
    }

