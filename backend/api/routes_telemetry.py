"""Strategy Telemetry REST ingestion, explicit attribution, Reliability Centre & Policy BLOCK gate."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.api.auth import assert_strategy_access, get_current_user
from backend.database.models import ActionRequest, Incident, PolicyDecision, ReplayMetric, ReplayRun, Strategy, User
from backend.database.models_delta import (
    BracketOrder,
    DeltaFill,
    ExchangeConnection,
    FillAttributionRule,
    StrategyTelemetryEvent,
    VigilAuditEvent,
)
from backend.database.repositories import GovernanceRepository, StrategyRepository, TelemetryRepository
from backend.database.session import get_db
from backend.intelligence.health_engine import HealthEvaluation, compute_strategy_health
from backend.policy.policy_gate import evaluate_policy_gate
from backend.telemetry import (
    attribute_delta_fills_to_strategies,
    compute_strategy_data_reliability,
    ingest_strategy_telemetry_batch,
)

router = APIRouter(prefix="/api/v1", tags=["Telemetry, Reliability & Policy Gate"])


class TelemetryEventItem(BaseModel):
    event_id: str = Field(min_length=1, max_length=96)
    strategy_version: str = Field(default="1.0.0", max_length=32)
    event_type: Literal["ORDER_INTENT", "FILL", "HEARTBEAT", "POSITION_SNAPSHOT"] = "FILL"
    instrument: str = Field(min_length=1, max_length=64)
    order_intent: str = ""
    order_id: str = ""
    client_order_id: str = ""
    fill_id: str = ""
    side: Optional[str] = None
    requested_quantity: Optional[float] = 0.0
    filled_quantity: Optional[float] = 0.0
    execution_price: Optional[float] = None
    entry_price: Optional[float] = None
    position_size: Optional[float] = None
    strategy_pnl: Optional[float] = None
    trade_return: Optional[float] = None
    execution_latency_ms: Optional[float] = 0.0
    slippage: Optional[float] = 0.0
    fees: Optional[float] = 0.0
    strategy_running_status: Literal["RUNNING", "PAUSED", "DEGRADED", "STOPPED"] = "RUNNING"
    rejection_reason: Optional[str] = None
    event_timestamp: datetime


class TelemetryBatchPayload(BaseModel):
    strategy_id: str
    events: List[TelemetryEventItem] = Field(min_length=1, max_length=500)


class AttributionRulePayload(BaseModel):
    strategy_id: str
    rule_type: Literal["CLIENT_ORDER_ID_PREFIX", "EXCHANGE_ORDER_ID", "INSTRUMENT_EXCLUSIVE"]
    match_value: str = Field(min_length=1, max_length=96)


class PolicyIntentCheckPayload(BaseModel):
    strategy_id: str
    instrument: str
    proposed_exposure_ratio: float = Field(default=1.0, ge=0.0, le=50.0)
    order_intent: str = "NEW_ENTRY"


@router.post("/telemetry/events")
def post_telemetry_events(
    payload: TelemetryBatchPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strat = assert_strategy_access(StrategyRepository(db).get(payload.strategy_id), current_user)
    res = ingest_strategy_telemetry_batch(
        db,
        user_id=current_user.id,
        strategy=strat,
        events=[e.model_dump(mode="json") for e in payload.events],
    )
    return res


@router.get("/telemetry/events/{strategy_id}")
def list_strategy_telemetry(
    strategy_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strat = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    rows = (
        db.query(StrategyTelemetryEvent)
        .filter(StrategyTelemetryEvent.strategy_id == strat.id)
        .order_by(StrategyTelemetryEvent.event_timestamp.desc())
        .limit(limit)
        .all()
    )
    return {
        "strategy_id": strat.id,
        "count": len(rows),
        "events": [
            {
                "id": r.id,
                "event_id": r.event_id,
                "strategy_version": r.strategy_version,
                "event_type": r.event_type,
                "instrument": r.instrument,
                "order_intent": r.order_intent,
                "order_id": r.order_id,
                "client_order_id": r.client_order_id,
                "fill_id": r.fill_id,
                "requested_quantity": r.requested_quantity,
                "filled_quantity": r.filled_quantity,
                "strategy_pnl": r.strategy_pnl,
                "execution_latency_ms": r.execution_latency_ms,
                "slippage": r.slippage,
                "fees": r.fees,
                "strategy_running_status": r.strategy_running_status,
                "attribution_source": r.attribution_source,
                "attribution_confidence": r.attribution_confidence,
                "completeness_score": r.completeness_score,
                "clock_skew_ms": r.clock_skew_ms,
                "out_of_order": r.out_of_order,
                "event_timestamp": r.event_timestamp.isoformat(),
            }
            for r in rows
        ],
    }


@router.post("/telemetry/attribution-rules", status_code=201)
def create_attribution_rule(
    payload: AttributionRulePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strat = assert_strategy_access(StrategyRepository(db).get(payload.strategy_id), current_user)
    rule = FillAttributionRule(
        user_id=current_user.id,
        strategy_id=strat.id,
        rule_type=payload.rule_type,
        match_value=payload.match_value.strip(),
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return {
        "id": rule.id,
        "strategy_id": rule.strategy_id,
        "rule_type": rule.rule_type,
        "match_value": rule.match_value,
    }


@router.get("/telemetry/attribution-rules")
def list_attribution_rules(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(FillAttributionRule)
        .filter(FillAttributionRule.user_id == current_user.id, FillAttributionRule.is_active.is_(True))
        .all()
    )
    return {
        "rules": [
            {
                "id": r.id,
                "strategy_id": r.strategy_id,
                "rule_type": r.rule_type,
                "match_value": r.match_value,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/telemetry/attribute-delta")
def run_delta_attribution(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return attribute_delta_fills_to_strategies(db, user_id=current_user.id)


@router.get("/reliability")
def data_and_model_reliability(
    strategy_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strat = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user) if strategy_id else None
    return compute_strategy_data_reliability(db, user_id=current_user.id, strategy=strat)


@router.post("/policy/check-intent")
def check_order_intent_gate(
    payload: PolicyIntentCheckPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Deterministic pre-trade intent gate for orders routed through VIGIL.

    Note: VIGIL blocks order intents routed through VIGIL's controlled interface and
    does not claim to intercept orders sent externally by independent bots directly to Delta.
    """
    strat = assert_strategy_access(StrategyRepository(db).get(payload.strategy_id), current_user)
    trepo = TelemetryRepository(db)
    latest_h = trepo.get_latest_health(strat.id)
    latest_r = trepo.get_regime_history(strat.id, limit=1)
    pred_regime = latest_r[-1].predicted_regime if latest_r else None

    if latest_h is None:
        return {
            "decision": "BLOCK",
            "reason": "No validated health evaluation exists yet for this strategy (NO DATA = NO UNJUSTIFIED ACTION).",
            "scope_disclaimer": "Applies strictly to order intents routed through VIGIL's controlled execution interface.",
            "strategy_id": strat.id,
        }

    # Re-evaluate against proposed exposure limit
    max_exp = float((strat.risk_config_json or {}).get("max_position_exposure", 1.0))
    exposure_breached = payload.proposed_exposure_ratio > max_exp

    health_eval = HealthEvaluation(
        regime_risk=latest_h.regime_risk,
        decay_risk=latest_h.decay_risk,
        volatility_risk=latest_h.volatility_risk,
        drawdown_risk=latest_h.drawdown_risk,
        weighted_risk=latest_h.weighted_risk,
        health_score=latest_h.health_score,
        grade=latest_h.grade,
        grade_label="",
        hard_limit_breached=latest_h.hard_limit_breached or exposure_breached,
        hard_limit_reason=(
            f"Proposed exposure {payload.proposed_exposure_ratio}x exceeds configured max {max_exp}x"
            if exposure_breached
            else latest_h.hard_limit_reason
        ),
        data_status=latest_h.data_status,
        explanation=latest_h.explanation_json,
    )

    policy = evaluate_policy_gate(
        health=health_eval,
        predicted_regime=pred_regime,
        last_action_at=None,
        last_action_type=None,
        allow_block=True,
    )

    decision = "BLOCK" if (policy.recommended_action in ("BLOCK", "FLATTEN") or exposure_breached) else "ALLOW"
    db.add(
        VigilAuditEvent(
            user_id=current_user.id,
            category="POLICY",
            event_type=f"INTENT_GATE_{decision}",
            is_simulation=False,
            summary=f"Intent gate {decision} for {strat.name} ({payload.order_intent} {payload.instrument}): {policy.reason}",
            details_json={"strategy_id": strat.id, "decision": decision, "rule_trace": policy.rule_trace},
        )
    )
    db.commit()

    return {
        "decision": decision,
        "policy_action": policy.recommended_action,
        "reason": policy.reason,
        "health_grade": latest_h.grade,
        "health_score": latest_h.health_score,
        "rule_trace": policy.rule_trace,
        "scope_disclaimer": "Applies strictly to order intents routed through VIGIL's controlled execution interface.",
    }


@router.get("/business-impact")
def v1_business_impact(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Evidence-based Delta Exchange business value metrics (strictly separating measured DB counts from historical replay)."""
    srepo = StrategyRepository(db)
    strategies, _ = srepo.list_strategies(owner_id=None if current_user.role == "admin" else current_user.id, limit=500)
    s_ids = [s.id for s in strategies]

    active_count = sum(1 for s in strategies if s.status == "ACTIVE")
    alerts_count = db.query(Incident).filter(Incident.strategy_id.in_(s_ids)).count() if s_ids else 0
    decay_incidents = (
        db.query(Incident)
        .filter(Incident.strategy_id.in_(s_ids), Incident.category.in_(["STRATEGY_DECAY", "DRAWDOWN_BREACH"]))
        .count()
        if s_ids
        else 0
    )
    recs_count = db.query(PolicyDecision).filter(PolicyDecision.strategy_id.in_(s_ids), PolicyDecision.recommended_action != "MONITOR").count() if s_ids else 0
    action_reqs = db.query(ActionRequest).filter(ActionRequest.strategy_id.in_(s_ids)).all() if s_ids else []
    approved_actions = sum(1 for a in action_reqs if a.status in ("APPROVED", "EXECUTED", "EXECUTED_DRY_RUN", "EXECUTED_LIVE"))
    acceptance_rate = round((approved_actions / len(action_reqs)) * 100.0, 1) if action_reqs else 0.0

    # Delta API adoption counts
    delta_conns = db.query(ExchangeConnection).filter(ExchangeConnection.user_id == current_user.id, ExchangeConnection.status == "AUTHENTICATED").count()
    delta_fills = db.query(DeltaFill).filter(DeltaFill.user_id == current_user.id).count()
    delta_brackets = db.query(BracketOrder).filter(BracketOrder.user_id == current_user.id).count()

    # Historical counterfactual replay proof (strictly tagged HISTORICAL_REPLAY)
    replays = (
        db.query(ReplayMetric, ReplayRun)
        .join(ReplayRun, ReplayRun.id == ReplayMetric.replay_run_id)
        .filter(ReplayRun.strategy_id.in_(s_ids))
        .order_by(ReplayRun.created_at.desc())
        .limit(10)
        .all()
        if s_ids
        else []
    )
    avg_dd_avoided = round(sum(m.drawdown_avoided_pct for m, _ in replays) / len(replays), 2) if replays else 0.0
    avg_lead = round(sum(m.detection_lead_time_bars for m, _ in replays) / len(replays), 2) if replays else 0.0
    avg_far = round(sum(m.false_alarm_rate for m, _ in replays) / len(replays), 4) if replays else 0.0

    return {
        "measured_strategy_monitoring": {
            "strategies_connected": len(strategies),
            "strategies_actively_monitored": active_count,
            "health_incidents_generated": alerts_count,
            "genuine_deterioration_events": decay_incidents,
            "risk_recommendations_issued": recs_count,
            "action_requests_total": len(action_reqs),
            "approved_risk_actions": approved_actions,
            "recommendation_acceptance_rate_pct": acceptance_rate,
        },
        "measured_delta_api_adoption": {
            "authenticated_connections": delta_conns,
            "fills_synced_v2": delta_fills,
            "brackets_configured": delta_brackets,
        },
        "historical_replay_evidence": {
            "replay_runs_count": len(replays),
            "avg_drawdown_avoided_pct": avg_dd_avoided,
            "avg_detection_lead_time_bars": avg_lead,
            "avg_false_alarm_rate": avg_far,
            "is_simulated_historical": True,
        },
        "worked_examples": [
            {
                "name": run.name,
                "unguarded_max_dd_pct": m.unguarded_max_drawdown_pct,
                "guarded_max_dd_pct": m.guarded_max_drawdown_pct,
                "drawdown_avoided_pct": m.drawdown_avoided_pct,
                "lead_time_bars": m.detection_lead_time_bars,
                "interventions": m.interventions_count,
                "basis": "HISTORICAL_COUNTERFACTUAL_REPLAY",
            }
            for m, run in replays[:3]
        ],
    }


class JudgeScenarioPayload(BaseModel):
    scenario: Literal[
        "stable_market_short_strangle",
        "high_volatility_spike",
        "regime_transition",
        "strategy_decay",
        "severe_drawdown",
        "missing_feed",
    ] = "strategy_decay"
    instrument: str = "BTCUSD (SYNTHETIC)"
    max_drawdown_pct: float = Field(default=6.0, gt=0.5, le=50.0)
    cusum_threshold: float = Field(default=3.8, gt=0.5, le=20.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=100.0)
    seed: int = Field(default=42, ge=1, le=99999)


@router.post("/judge/scenario")
def run_interactive_judge_scenario(
    payload: JudgeScenarioPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Interactive Judge-Readiness scenario lab with explicit [SYNTHETIC] tagging and editable controls."""
    from backend.forensic.service import ForensicAutopsyService
    from backend.ingestion.ingestor import IngestionService
    from backend.intelligence.pipeline import StrategyMonitoringPipeline
    from backend.replay.engine import HistoricalReplayEngine
    from scripts.generate_synthetic_data import generate_scenario_frames

    ident = f"JUDGE-{payload.scenario[:12].upper()}-{payload.seed}"
    srepo = StrategyRepository(db)
    strat = srepo.get_by_identifier(ident)
    risk_cfg = {
        "max_drawdown_pct": payload.max_drawdown_pct,
        "cusum_threshold": payload.cusum_threshold,
        "cusum_k": 0.5,
        "ph_delta": 0.002,
        "ph_threshold": 0.03,
        "weight_regime": 0.25,
        "weight_decay": 0.35,
        "weight_volatility": 0.15,
        "weight_drawdown": 0.25,
        "alert_cooldown_minutes": 30,
    }
    if not strat:
        strat = srepo.create(
            owner_id=current_user.id,
            name=f"Judge Lab: {payload.scenario.replace('_', ' ').title()} [SYNTHETIC]",
            description="Interactive [SYNTHETIC] test fixture for evaluating HMM, CUSUM/PH, Health, Policy, Autopsy & Replay.",
            exchange="DELTA",
            instrument=payload.instrument,
            strategy_type="Derivatives",
            timeframe="15m",
            data_provider="SYNTHETIC_NSE",
            monitoring_mode="PAPER",
            strategy_identifier=ident,
            risk_config_json=risk_cfg,
            is_synthetic=True,
        )
    else:
        assert_strategy_access(strat, current_user)
        strat.risk_config_json = {**(strat.risk_config_json or {}), **risk_cfg}
        db.commit()

    m_df, t_df, e_df = generate_scenario_frames(payload.scenario, seed=payload.seed)
    ingestor = IngestionService(db)
    m_cnt, _ = ingestor.ingest_market_dataframe(strat, m_df, user_id=current_user.id, is_synthetic=True)
    t_cnt, _ = ingestor.ingest_trades_dataframe(strat, t_df, user_id=current_user.id, is_synthetic=True)
    if not e_df.empty:
        ingestor.ingest_executions_dataframe(strat, e_df, user_id=current_user.id)

    pipeline = StrategyMonitoringPipeline(db)
    eval_res = pipeline.evaluate_strategy(
        strat,
        user_id=current_user.id,
        force_stale_check=(payload.scenario == "missing_feed"),
    )

    replay_summary = None
    if len(m_df) >= 25 and len(t_df) >= 10:
        try:
            rep = HistoricalReplayEngine(db).run_replay(
                strat,
                user_id=current_user.id,
                name=f"Judge Counterfactual Replay ({payload.scenario})",
                slippage_bps=payload.slippage_bps,
                run_calibration=True,
            )
            rm = rep["metrics"]
            replay_summary = {
                "replay_run_id": rep["run"].id,
                "unguarded_max_dd_pct": rm.unguarded_max_drawdown_pct,
                "guarded_max_dd_pct": rm.guarded_max_drawdown_pct,
                "drawdown_avoided_pct": rm.drawdown_avoided_pct,
                "detection_lead_time_bars": rm.detection_lead_time_bars,
                "interventions_count": rm.interventions_count,
                "dataset_label": "SYNTHETIC_HISTORICAL_REPLAY",
            }
        except Exception:
            replay_summary = None

    inc = eval_res.get("incident")
    autopsy_id = None
    if inc is not None:
        rep_auto = ForensicAutopsyService(db).get_or_generate_autopsy(inc.id, user_id=current_user.id)
        autopsy_id = rep_auto.id

    snap = eval_res["health_snapshot"]
    pol = eval_res["policy_decision"]
    return {
        "dataset_classification": "SYNTHETIC_TEST_SCENARIO",
        "strategy_id": strat.id,
        "strategy_name": strat.name,
        "ingested": {"market_bars": m_cnt, "trades": t_cnt},
        "health": {
            "score": snap.health_score,
            "grade": snap.grade,
            "data_status": snap.data_status,
            "hard_limit_breached": snap.hard_limit_breached,
        },
        "policy": {
            "recommended_action": pol.recommended_action,
            "reason": pol.reason,
            "hard_override": pol.hard_override,
        },
        "action_request_id": eval_res["action_request"].id if eval_res.get("action_request") else None,
        "incident_id": inc.id if inc else None,
        "forensic_report_id": autopsy_id,
        "replay_summary": replay_summary,
    }
