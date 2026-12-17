from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.actions.adapter import ActionWorkflowService
from backend.api.auth import assert_strategy_access, get_current_user
from backend.config.settings import get_settings
from backend.database.models import Alert, User
from backend.database.repositories import GovernanceRepository, StrategyRepository, TelemetryRepository
from backend.database.schemas import (
    ActionReviewRequest,
    AlertOut,
    HealthSnapshotOut,
    IncidentOut,
    ReplayRequest,
    SystemSettingsUpdate,
)
from backend.database.session import get_db
from backend.forensic.service import ForensicAutopsyService
from backend.ingestion.providers import list_supported_providers
from backend.monitoring.events import event_bus
from backend.replay.engine import HistoricalReplayEngine

router = APIRouter(prefix="/api/v1", tags=["Governance, Replay & System"])


@router.get("/health")
def system_health(db: Session = Depends(get_db)):
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    settings = get_settings()
    return {
        "status": "OK" if db_ok else "DEGRADED",
        "database_connected": db_ok,
        "execution_mode": settings.execution_mode,
        "llm_provider": settings.llm_provider if (settings.gemini_api_key or settings.openai_api_key) else "deterministic_fallback",
        "providers": list_supported_providers(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/dashboard")
def get_dashboard(
    strategy_id: Optional[str] = None,
    instrument: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    srepo = StrategyRepository(db)
    trepo = TelemetryRepository(db)
    gov = GovernanceRepository(db)

    strategies, _ = srepo.list_strategies(
        owner_id=None if current_user.role == "admin" else current_user.id,
        status=status_filter,
        instrument=instrument,
        limit=200,
    )
    if strategy_id:
        strategies = [s for s in strategies if s.id == strategy_id]

    grade_counts = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0, "UNSCORED": 0}
    strategy_summaries = []
    timeline_points = []
    regime_counts = {"STABLE": 0, "TRANSITION": 0, "HIGH_VOLATILITY": 0}
    degraded_feeds = 0

    for s in strategies:
        latest_h = trepo.get_latest_health(s.id)
        latest_r = trepo.get_latest_regime(s.id)

        if latest_h:
            grade_counts[latest_h.grade] = grade_counts.get(latest_h.grade, 0) + 1
            if latest_h.data_status in ("DATA_STALE", "DATA_UNAVAILABLE"):
                degraded_feeds += 1
        else:
            grade_counts["UNSCORED"] += 1

        if latest_r:
            regime_counts[latest_r.predicted_regime] = regime_counts.get(latest_r.predicted_regime, 0) + 1

        h_hist = trepo.get_health_history(s.id, limit=40)
        for h in h_hist[-15:]:
            timeline_points.append(
                {
                    "timestamp": h.timestamp.isoformat(),
                    "strategy_id": s.id,
                    "strategy_name": s.name,
                    "health_score": h.health_score,
                    "grade": h.grade,
                }
            )

        strategy_summaries.append(
            {
                "id": s.id,
                "name": s.name,
                "strategy_identifier": s.strategy_identifier,
                "instrument": s.instrument,
                "strategy_type": s.strategy_type,
                "status": s.status,
                "is_synthetic": s.is_synthetic,
                "health_score": latest_h.health_score if latest_h else None,
                "grade": latest_h.grade if latest_h else None,
                "data_status": latest_h.data_status if latest_h else "DATA_UNAVAILABLE",
                "regime": latest_r.predicted_regime if latest_r else None,
            }
        )

    owned_ids = {s.id for s in strategies}
    alerts, _ = gov.list_alerts(resolved=False, limit=100)
    active_alerts = [a for a in alerts if a.strategy_id in owned_ids]
    incidents, _ = gov.list_incidents(limit=25)
    recent_incidents = [IncidentOut.model_validate(i).model_dump() for i in incidents if i.strategy_id in owned_ids][:10]

    actions = gov.list_actions(limit=25)
    recent_actions = [
        {
            "id": a.id,
            "strategy_id": a.strategy_id,
            "action_type": a.action_type,
            "status": a.status,
            "execution_mode": a.execution_mode,
            "requested_at": a.requested_at.isoformat(),
        }
        for a in actions
        if a.strategy_id in owned_ids
    ][:10]

    timeline_points.sort(key=lambda x: x["timestamp"])

    return {
        "metrics": {
            "total_strategies": len(strategies),
            "grade_ab_count": grade_counts["A"] + grade_counts["B"],
            "grade_c_count": grade_counts["C"],
            "grade_de_count": grade_counts["D"] + grade_counts["E"],
            "active_alerts": len(active_alerts),
            "feed_status": "DEGRADED" if degraded_feeds > 0 else ("READY" if strategies else "NO_STRATEGIES"),
        },
        "grade_distribution": [{"grade": g, "count": c} for g, c in grade_counts.items() if g != "UNSCORED" or c > 0],
        "regime_overview": regime_counts,
        "health_timeline": timeline_points[-60:],
        "strategies": strategy_summaries,
        "recent_incidents": recent_incidents,
        "recent_recommendations": recent_actions,
        "providers": list_supported_providers(),
    }


@router.get("/alerts")
def list_alerts(
    strategy_id: Optional[str] = None,
    severity: Optional[str] = None,
    category: Optional[str] = None,
    resolved: Optional[bool] = None,
    limit: int = Query(default=100, ge=1, le=300),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    srepo = StrategyRepository(db)
    owned, _ = srepo.list_strategies(owner_id=None if current_user.role == "admin" else current_user.id, include_archived=True, limit=500)
    owned_ids = {s.id for s in owned}
    if strategy_id and strategy_id not in owned_ids:
        raise HTTPException(status_code=403, detail="Not authorized for this strategy.")
    items, total = GovernanceRepository(db).list_alerts(
        strategy_id=strategy_id, severity=severity, category=category, resolved=resolved, limit=limit, offset=offset
    )
    filtered = [AlertOut.model_validate(a).model_dump() for a in items if a.strategy_id in owned_ids]
    return {"items": filtered, "total": len(filtered)}


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    assert_strategy_access(StrategyRepository(db).get(alert.strategy_id), current_user)
    alert.acknowledged = True
    db.commit()
    GovernanceRepository(db).record_audit(
        event_type="ALERT_ACKNOWLEDGED",
        user_id=current_user.id,
        strategy_id=alert.strategy_id,
        details={"alert_id": alert.id},
    )
    return AlertOut.model_validate(alert)


@router.post("/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    assert_strategy_access(StrategyRepository(db).get(alert.strategy_id), current_user)
    alert.acknowledged = True
    alert.resolved = True
    db.commit()
    GovernanceRepository(db).record_audit(
        event_type="ALERT_RESOLVED",
        user_id=current_user.id,
        strategy_id=alert.strategy_id,
        details={"alert_id": alert.id},
    )
    return AlertOut.model_validate(alert)


@router.get("/incidents")
def list_incidents(
    strategy_id: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    owned, _ = StrategyRepository(db).list_strategies(owner_id=None if current_user.role == "admin" else current_user.id, include_archived=True, limit=500)
    owned_ids = {s.id for s in owned}
    items, _ = GovernanceRepository(db).list_incidents(strategy_id=strategy_id, status=status_filter, limit=limit, offset=offset)
    filtered = [IncidentOut.model_validate(i).model_dump() for i in items if i.strategy_id in owned_ids]
    return {"items": filtered, "total": len(filtered)}


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    gov = GovernanceRepository(db)
    inc = gov.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    assert_strategy_access(StrategyRepository(db).get(inc.strategy_id), current_user)
    trepo = TelemetryRepository(db)
    snapshot = trepo.get_latest_health(inc.strategy_id)
    policies = [p for p in gov.list_policy_decisions(inc.strategy_id, limit=20) if p.incident_id == inc.id]
    actions = [a for a in gov.list_actions(inc.strategy_id, limit=20) if a.incident_id == inc.id]
    return {
        "incident": IncidentOut.model_validate(inc).model_dump(),
        "health_snapshot": HealthSnapshotOut.model_validate(snapshot).model_dump() if snapshot else None,
        "policy_decisions": [
            {"id": p.id, "recommended_action": p.recommended_action, "reason": p.reason, "hard_override": p.hard_override}
            for p in policies
        ],
        "action_requests": [
            {"id": a.id, "action_type": a.action_type, "status": a.status, "execution_mode": a.execution_mode}
            for a in actions
        ],
    }


@router.post("/incidents/{incident_id}/acknowledge")
def acknowledge_incident(incident_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    gov = GovernanceRepository(db)
    inc = gov.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    assert_strategy_access(StrategyRepository(db).get(inc.strategy_id), current_user)
    inc.status = "ACKNOWLEDGED"
    inc.acknowledged_at = datetime.now(timezone.utc)
    inc.acknowledged_by = current_user.id
    db.commit()
    gov.record_audit("INCIDENT_ACKNOWLEDGED", {"incident_id": inc.id}, user_id=current_user.id, strategy_id=inc.strategy_id)
    return IncidentOut.model_validate(inc)


@router.post("/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    gov = GovernanceRepository(db)
    inc = gov.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    assert_strategy_access(StrategyRepository(db).get(inc.strategy_id), current_user)
    inc.status = "RESOLVED"
    inc.resolved_at = datetime.now(timezone.utc)
    db.commit()
    gov.record_audit("INCIDENT_RESOLVED", {"incident_id": inc.id}, user_id=current_user.id, strategy_id=inc.strategy_id)
    return IncidentOut.model_validate(inc)


@router.get("/incidents/{incident_id}/autopsy")
def get_incident_autopsy(
    incident_id: str,
    regenerate: bool = False,
    ai_enabled: Optional[bool] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    gov = GovernanceRepository(db)
    inc = gov.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    assert_strategy_access(StrategyRepository(db).get(inc.strategy_id), current_user)
    service = ForensicAutopsyService(db)
    report = service.get_or_generate_autopsy(
        incident_id,
        user_id=current_user.id,
        regenerate=regenerate,
        ai_enabled_override=ai_enabled,
    )
    fallback_reason = report.evidence_refs_json.get("fallback_reason")
    source_label = (
        "Generated by Google Gemini (Read-Only)"
        if report.provider == "gemini"
        else (
            "Generated by OpenAI (Read-Only)"
            if report.provider == "openai"
            else f"Generated by Deterministic Fallback Engine ({fallback_reason or 'Local Template'})"
        )
    )
    return {
        "id": report.id,
        "incident_id": report.incident_id,
        "strategy_id": report.strategy_id,
        "generated_at": report.generated_at.isoformat(),
        "provider": report.provider,
        "model_name": report.model_name,
        "is_fallback": report.is_fallback,
        "ai_enabled": service.is_ai_enabled(),
        "generation_source_label": source_label,
        "evidence_refs": report.evidence_refs_json.get("refs", []),
        "report": report.report_json,
        "raw_markdown": report.raw_markdown,
    }


@router.get("/actions")
def list_actions(
    strategy_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    owned, _ = StrategyRepository(db).list_strategies(owner_id=None if current_user.role == "admin" else current_user.id, include_archived=True, limit=500)
    owned_ids = {s.id for s in owned}
    gov = GovernanceRepository(db)
    reqs = [r for r in gov.list_actions(strategy_id=strategy_id, limit=100) if r.strategy_id in owned_ids]
    logs = [l for l in gov.list_action_logs(strategy_id=strategy_id, limit=100) if l.strategy_id in owned_ids]
    return {
        "requests": [
            {
                "id": r.id,
                "strategy_id": r.strategy_id,
                "incident_id": r.incident_id,
                "action_type": r.action_type,
                "status": r.status,
                "execution_mode": r.execution_mode,
                "target_size_multiplier": r.target_size_multiplier,
                "requested_at": r.requested_at.isoformat(),
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
                "review_note": r.review_note,
            }
            for r in reqs
        ],
        "logs": [
            {
                "id": l.id,
                "action_request_id": l.action_request_id,
                "strategy_id": l.strategy_id,
                "timestamp": l.timestamp.isoformat(),
                "execution_mode": l.execution_mode,
                "adapter_name": l.adapter_name,
                "status": l.status,
                "reconciled": l.reconciled,
                "details": l.details_json,
            }
            for l in logs
        ],
    }


@router.post("/actions/{action_id}/approve")
def approve_action(
    action_id: str,
    payload: ActionReviewRequest = ActionReviewRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    gov = GovernanceRepository(db)
    req = gov.get_action_request(action_id)
    if not req:
        raise HTTPException(status_code=404, detail="Action request not found.")
    assert_strategy_access(StrategyRepository(db).get(req.strategy_id), current_user)
    try:
        updated = ActionWorkflowService(db).approve_action(action_id, user_id=current_user.id, note=payload.note)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    event_bus.publish_sync("ACTION_APPROVED", updated.strategy_id, {"action_id": updated.id, "action_type": updated.action_type})
    event_bus.publish_sync("ACTION_EXECUTED", updated.strategy_id, {"action_id": updated.id, "mode": "PAPER"})
    return {"id": updated.id, "status": updated.status, "execution_mode": updated.execution_mode}


@router.post("/actions/{action_id}/reject")
def reject_action(
    action_id: str,
    payload: ActionReviewRequest = ActionReviewRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    gov = GovernanceRepository(db)
    req = gov.get_action_request(action_id)
    if not req:
        raise HTTPException(status_code=404, detail="Action request not found.")
    assert_strategy_access(StrategyRepository(db).get(req.strategy_id), current_user)
    try:
        updated = ActionWorkflowService(db).reject_action(action_id, user_id=current_user.id, note=payload.note)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    event_bus.publish_sync("ACTION_REJECTED", updated.strategy_id, {"action_id": updated.id})
    return {"id": updated.id, "status": updated.status}


@router.post("/replay", status_code=status.HTTP_201_CREATED)
def run_replay(
    payload: ReplayRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(payload.strategy_id), current_user)
    try:
        res = HistoricalReplayEngine(db).run_replay(
            strategy=strategy,
            user_id=current_user.id,
            name=payload.name,
            train_ratio=payload.train_ratio,
            train_start=payload.train_start,
            train_end=payload.train_end,
            eval_start=payload.eval_start,
            eval_end=payload.eval_end,
            slippage_bps=payload.slippage_bps,
            transaction_cost_bps=payload.transaction_cost_bps,
            size_down_multiplier=payload.size_down_multiplier,
            run_calibration=payload.run_calibration,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"replay_id": res["run"].id, "status": res["run"].status}


@router.get("/replay")
def list_replays(
    strategy_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    owned, _ = StrategyRepository(db).list_strategies(owner_id=None if current_user.role == "admin" else current_user.id, include_archived=True, limit=500)
    owned_ids = {s.id for s in owned}
    rows = GovernanceRepository(db).list_replays(strategy_id=strategy_id)
    out = []
    for r, m in rows:
        if r.strategy_id not in owned_ids:
            continue
        out.append(
            {
                "id": r.id,
                "strategy_id": r.strategy_id,
                "name": r.name,
                "status": r.status,
                "train_start": r.train_start.isoformat(),
                "train_end": r.train_end.isoformat(),
                "eval_start": r.eval_start.isoformat(),
                "eval_end": r.eval_end.isoformat(),
                "created_at": r.created_at.isoformat(),
                "metrics": {
                    "detection_lead_time_bars": m.detection_lead_time_bars,
                    "drawdown_avoided_pct": m.drawdown_avoided_pct,
                    "false_alarm_rate": m.false_alarm_rate,
                    "false_alerts_per_strategy_week": m.false_alerts_per_strategy_week,
                    "guarded_max_drawdown_pct": m.guarded_max_drawdown_pct,
                    "unguarded_max_drawdown_pct": m.unguarded_max_drawdown_pct,
                    "guarded_total_return_pct": m.guarded_total_return_pct,
                    "unguarded_total_return_pct": m.unguarded_total_return_pct,
                    "interventions_count": m.interventions_count,
                    "missed_detections_count": m.missed_detections_count,
                }
                if m
                else None,
            }
        )
    return {"items": out}


@router.get("/replay/{replay_id}/results")
def get_replay_results(replay_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = GovernanceRepository(db).list_replays()
    for r, m in rows:
        if r.id == replay_id:
            assert_strategy_access(StrategyRepository(db).get(r.strategy_id), current_user)
            return {
                "run": {
                    "id": r.id,
                    "strategy_id": r.strategy_id,
                    "name": r.name,
                    "train_start": r.train_start.isoformat(),
                    "train_end": r.train_end.isoformat(),
                    "eval_start": r.eval_start.isoformat(),
                    "eval_end": r.eval_end.isoformat(),
                    "config": r.config_json,
                },
                "metrics": {
                    "detection_lead_time_bars": m.detection_lead_time_bars,
                    "drawdown_avoided_pct": m.drawdown_avoided_pct,
                    "false_alarm_rate": m.false_alarm_rate,
                    "false_alerts_per_strategy_week": m.false_alerts_per_strategy_week,
                    "guarded_max_drawdown_pct": m.guarded_max_drawdown_pct,
                    "unguarded_max_drawdown_pct": m.unguarded_max_drawdown_pct,
                    "guarded_total_return_pct": m.guarded_total_return_pct,
                    "unguarded_total_return_pct": m.unguarded_total_return_pct,
                    "interventions_count": m.interventions_count,
                    "missed_detections_count": m.missed_detections_count,
                    "timeline": m.timeline_json.get("points", []),
                }
                if m
                else None,
            }
    raise HTTPException(status_code=404, detail="Replay run not found.")


@router.get("/audit")
def list_audit_logs(
    strategy_id: Optional[str] = None,
    event_type: Optional[str] = None,
    correlation_id: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    owned, _ = StrategyRepository(db).list_strategies(owner_id=None if current_user.role == "admin" else current_user.id, include_archived=True, limit=500)
    owned_ids = {s.id for s in owned}
    items, _ = GovernanceRepository(db).list_audit_logs(
        strategy_id=strategy_id, event_type=event_type, correlation_id=correlation_id, limit=limit, offset=offset
    )
    visible = [
        {
            "id": a.id,
            "timestamp": a.timestamp.isoformat(),
            "user_id": a.user_id,
            "strategy_id": a.strategy_id,
            "event_type": a.event_type,
            "model_version": a.model_version,
            "correlation_id": a.correlation_id,
            "details": a.details_json,
        }
        for a in items
        if a.strategy_id is None or a.strategy_id in owned_ids
    ]
    return {"items": visible, "total": len(visible)}


@router.get("/settings")
def get_platform_settings(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    settings = get_settings()
    stored = GovernanceRepository(db).get_setting("platform_preferences")
    prefs = stored.value_json if stored else {
        "default_weights": {"R": 0.25, "D": 0.35, "V": 0.15, "L": 0.25},
        "grade_boundaries": {"A": 85, "B": 70, "C": 50, "D": 30},
        "alert_cooldown_minutes": 30,
        "stale_feed_minutes": settings.stale_feed_minutes,
        "ai_explanations_enabled": True,
        "notification_preferences": {"in_app": True, "digest_email": False},
        "model_defaults": {"hmm_states": 3, "hmm_n_iter": 150, "cusum_k": 0.5, "cusum_threshold": 4.0},
        "data_provider_config": {"active_provider": "CSV_HISTORICAL"},
    }
    if "ai_explanations_enabled" not in prefs:
        prefs["ai_explanations_enabled"] = True
    # Never expose raw API secrets to frontend
    llm_status = {
        "configured_provider": settings.llm_provider,
        "model": settings.llm_model,
        "gemini_key_present": bool(settings.gemini_api_key),
        "openai_key_present": bool(settings.openai_api_key),
        "ai_explanations_enabled": bool(prefs.get("ai_explanations_enabled", True)),
        "fallback_active": (not bool(prefs.get("ai_explanations_enabled", True)))
        or not (
            (settings.llm_provider == "gemini" and bool(settings.gemini_api_key))
            or (settings.llm_provider == "openai" and bool(settings.openai_api_key))
        ),
    }
    return {"preferences": prefs, "llm_status": llm_status, "providers": list_supported_providers()}


@router.put("/settings")
def update_platform_settings(
    payload: SystemSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    gov = GovernanceRepository(db)
    existing = gov.get_setting("platform_preferences")
    current = dict(existing.value_json) if existing else {}
    updates = payload.model_dump(exclude_none=True)
    current.update(updates)
    saved = gov.upsert_setting("platform_preferences", current, user_id=current_user.id)
    gov.record_audit("SETTINGS_UPDATED", {"updated_keys": list(updates.keys())}, user_id=current_user.id)
    return {"preferences": saved.value_json}

