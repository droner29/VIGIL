"""Strategy Telemetry ingestion, data quality scoring, clock-skew detection & explicit Delta attribution."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.config.settings import get_settings
from backend.database.models import ExecutionEvent, ModelVersion, Strategy, Trade
from backend.database.models_delta import (
    DeltaFill,
    ExchangeConnection,
    FillAttributionRule,
    FillSyncState,
    PositionSnapshot,
    StrategyTelemetryEvent,
    VigilAuditEvent,
)


def _normalize_utc(ts: Any) -> tuple[datetime, bool]:
    if isinstance(ts, datetime):
        return (ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)), False
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), False
    except Exception:
        return datetime.now(timezone.utc), True


def _compute_completeness(ev: Dict[str, Any]) -> float:
    etype = str(ev.get("event_type") or "").upper()
    if etype == "HEARTBEAT":
        checks = [
            bool(ev.get("strategy_version")),
            bool(ev.get("instrument")),
            bool(ev.get("strategy_running_status")),
            ev.get("event_timestamp") is not None,
        ]
        return round((sum(checks) / len(checks)) * 100.0, 1)

    checks = [
        bool(ev.get("instrument")),
        bool(ev.get("order_id") or ev.get("client_order_id")),
        ev.get("requested_quantity") is not None,
        ev.get("filled_quantity") is not None,
        ev.get("fees") is not None,
        ev.get("execution_latency_ms") is not None,
        ev.get("strategy_pnl") is not None or ev.get("trade_return") is not None,
    ]
    return round((sum(checks) / len(checks)) * 100.0, 1)


def ingest_strategy_telemetry_batch(
    db: Session,
    *,
    user_id: str,
    strategy: Strategy,
    events: List[Dict[str, Any]],
) -> Dict[str, Any]:
    received_at = datetime.now(timezone.utc)
    existing_ids = {
        row[0]
        for row in db.query(StrategyTelemetryEvent.event_id)
        .filter(StrategyTelemetryEvent.strategy_id == strategy.id)
        .all()
    }
    latest_existing = (
        db.query(StrategyTelemetryEvent.event_timestamp)
        .filter(StrategyTelemetryEvent.strategy_id == strategy.id)
        .order_by(StrategyTelemetryEvent.event_timestamp.desc())
        .first()
    )
    high_watermark = latest_existing[0] if latest_existing else None
    if high_watermark and high_watermark.tzinfo is None:
        high_watermark = high_watermark.replace(tzinfo=timezone.utc)

    inserted = 0
    duplicates_skipped = 0
    out_of_order_count = 0
    clock_skew_alerts = 0
    completeness_scores: List[float] = []

    ordered_events = sorted(events, key=lambda e: str(e.get("event_timestamp") or ""))

    for raw in ordered_events:
        eid = str(raw.get("event_id") or "").strip()
        if not eid:
            continue
        if eid in existing_ids:
            duplicates_skipped += 1
            continue
        existing_ids.add(eid)

        ev_ts, ts_fallback = _normalize_utc(raw.get("event_timestamp"))
        skew_ms = (ev_ts - received_at).total_seconds() * 1000.0  # positive if client clock ahead of server
        if skew_ms > 5000.0:
            clock_skew_alerts += 1

        out_of_order = bool(high_watermark is not None and ev_ts < high_watermark)
        if out_of_order:
            out_of_order_count += 1
        elif high_watermark is None or ev_ts > high_watermark:
            high_watermark = ev_ts

        comp = _compute_completeness(raw)
        if ts_fallback:
            comp = max(0.0, comp - 25.0)
        completeness_scores.append(comp)

        etype = str(raw.get("event_type") or "FILL").upper()
        confidence = "HIGH" if comp >= 80.0 and not ts_fallback else ("MEDIUM" if comp >= 55.0 else "LOW")

        row = StrategyTelemetryEvent(
            user_id=user_id,
            strategy_id=strategy.id,
            strategy_version=str(raw.get("strategy_version") or "1.0.0"),
            event_id=eid,
            event_type=etype,
            instrument=str(raw.get("instrument") or strategy.instrument),
            order_intent=str(raw.get("order_intent") or ""),
            order_id=str(raw.get("order_id") or ""),
            client_order_id=str(raw.get("client_order_id") or ""),
            fill_id=str(raw.get("fill_id") or ""),
            requested_quantity=float(raw.get("requested_quantity") or 0.0),
            filled_quantity=float(raw.get("filled_quantity") or 0.0),
            position_size=float(raw["position_size"]) if raw.get("position_size") is not None else None,
            strategy_pnl=float(raw["strategy_pnl"]) if raw.get("strategy_pnl") is not None else None,
            execution_latency_ms=float(raw.get("execution_latency_ms") or 0.0),
            slippage=float(raw.get("slippage") or 0.0),
            fees=float(raw.get("fees") or 0.0),
            strategy_running_status=str(raw.get("strategy_running_status") or "RUNNING"),
            attribution_source="SDK_TELEMETRY",
            attribution_confidence=confidence,
            completeness_score=comp,
            clock_skew_ms=round(skew_ms, 2),
            out_of_order=out_of_order,
            event_timestamp=ev_ts,
            received_at=received_at,
            payload_json={
                k: (v.isoformat() if isinstance(v, datetime) else v)
                for k, v in raw.items()
                if k not in ("api_key", "api_secret")
            },
        )
        db.add(row)
        inserted += 1

        # Mirror fills with trade_return into ExecutionEvent & Trade tables cleanly without fabricating
        if etype in ("FILL", "ORDER_INTENT") and raw.get("order_id"):
            if not db.query(ExecutionEvent).filter(ExecutionEvent.strategy_id == strategy.id, ExecutionEvent.event_id == eid).first():
                db.add(
                    ExecutionEvent(
                        event_id=eid,
                        strategy_id=strategy.id,
                        order_id=str(raw.get("order_id")),
                        timestamp=ev_ts,
                        event_type=etype,
                        requested_quantity=float(raw.get("requested_quantity") or 0.0),
                        filled_quantity=float(raw.get("filled_quantity") or 0.0),
                        execution_price=float(raw.get("execution_price") or 0.0),
                        latency_ms=float(raw.get("execution_latency_ms") or 0.0),
                        rejection_reason=raw.get("rejection_reason"),
                    )
                )

        if etype == "FILL" and raw.get("trade_return") is not None:
            tid = str(raw.get("fill_id") or eid)
            if not db.query(Trade).filter(Trade.strategy_id == strategy.id, Trade.trade_id == tid).first():
                db.add(
                    Trade(
                        trade_id=tid,
                        strategy_id=strategy.id,
                        timestamp=ev_ts,
                        symbol=str(raw.get("instrument") or strategy.instrument),
                        side=str(raw.get("side") or "LONG").upper(),
                        quantity=float(raw.get("filled_quantity") or raw.get("requested_quantity") or 1.0),
                        entry_price=float(raw.get("entry_price") or raw.get("execution_price") or 0.0),
                        exit_price=float(raw.get("execution_price") or 0.0),
                        gross_pnl=float(raw.get("strategy_pnl") or 0.0),
                        net_pnl=float(raw.get("strategy_pnl") or 0.0) - float(raw.get("fees") or 0.0),
                        trade_return=float(raw["trade_return"]),
                        fees=float(raw.get("fees") or 0.0),
                        slippage=float(raw.get("slippage") or 0.0),
                        is_synthetic=False,
                    )
                )

    strategy.last_heartbeat_at = received_at
    avg_comp = round(sum(completeness_scores) / len(completeness_scores), 1) if completeness_scores else 0.0
    quality_status = "OK" if avg_comp >= 75.0 else ("LOW_CONFIDENCE" if inserted > 0 else "UNAVAILABLE")

    db.add(
        VigilAuditEvent(
            user_id=user_id,
            category="SYNC",
            event_type="STRATEGY_TELEMETRY_INGESTED",
            is_simulation=False,
            summary=f"Ingested {inserted} telemetry events for {strategy.name} (duplicates skipped: {duplicates_skipped})",
            details_json={
                "strategy_id": strategy.id,
                "inserted": inserted,
                "duplicates_skipped": duplicates_skipped,
                "out_of_order_count": out_of_order_count,
                "clock_skew_alerts": clock_skew_alerts,
                "completeness_score": avg_comp,
                "quality_status": quality_status,
            },
        )
    )
    db.commit()

    return {
        "strategy_id": strategy.id,
        "inserted": inserted,
        "duplicates_skipped": duplicates_skipped,
        "out_of_order_count": out_of_order_count,
        "clock_skew_alerts": clock_skew_alerts,
        "completeness_score": avg_comp,
        "data_quality_status": quality_status,
    }


def attribute_delta_fills_to_strategies(
    db: Session,
    *,
    user_id: str,
) -> Dict[str, Any]:
    """Explicitly attribute synced Delta Exchange fills to strategies.

    Never silently guesses or assigns ambiguous trades matching competing strategies.
    """
    rules = (
        db.query(FillAttributionRule)
        .filter(FillAttributionRule.user_id == user_id, FillAttributionRule.is_active.is_(True))
        .all()
    )
    fills = (
        db.query(DeltaFill)
        .filter(DeltaFill.user_id == user_id)
        .order_by(DeltaFill.executed_at_us.asc())
        .all()
    )
    existing_tel_fills = {
        row[0]: row[1]
        for row in db.query(StrategyTelemetryEvent.fill_id, StrategyTelemetryEvent.strategy_id)
        .filter(StrategyTelemetryEvent.user_id == user_id, StrategyTelemetryEvent.fill_id != "")
        .all()
    }

    attributed: List[Dict[str, Any]] = []
    ambiguous_unassigned: List[Dict[str, Any]] = []
    unattributed: List[Dict[str, Any]] = []

    for f in fills:
        if f.exchange_fill_id in existing_tel_fills:
            attributed.append(
                {
                    "exchange_fill_id": f.exchange_fill_id,
                    "symbol": f.symbol,
                    "strategy_id": existing_tel_fills[f.exchange_fill_id],
                    "attribution_source": "SDK_TELEMETRY",
                    "confidence": "HIGH",
                }
            )
            continue

        order_matches = [
            r for r in rules if r.rule_type == "EXCHANGE_ORDER_ID" and r.match_value == f.exchange_order_id
        ]
        if len(order_matches) == 1:
            attributed.append(
                {
                    "exchange_fill_id": f.exchange_fill_id,
                    "symbol": f.symbol,
                    "strategy_id": order_matches[0].strategy_id,
                    "attribution_source": "EXPLICIT_ORDER_ID",
                    "confidence": "HIGH",
                }
            )
            continue

        inst_matches = [
            r for r in rules if r.rule_type == "INSTRUMENT_EXCLUSIVE" and r.match_value.upper() == f.symbol.upper()
        ]
        if len(inst_matches) == 1:
            attributed.append(
                {
                    "exchange_fill_id": f.exchange_fill_id,
                    "symbol": f.symbol,
                    "strategy_id": inst_matches[0].strategy_id,
                    "attribution_source": "INSTRUMENT_EXCLUSIVE_RULE",
                    "confidence": "MEDIUM",
                }
            )
        elif len(inst_matches) > 1 or len(order_matches) > 1:
            ambiguous_unassigned.append(
                {
                    "exchange_fill_id": f.exchange_fill_id,
                    "symbol": f.symbol,
                    "candidate_strategies": sorted({r.strategy_id for r in (inst_matches or order_matches)}),
                    "confidence": "AMBIGUOUS_UNASSIGNED",
                    "reason": "Multiple strategy rules matched; left unassigned to prevent silent misattribution.",
                }
            )
        else:
            unattributed.append(
                {
                    "exchange_fill_id": f.exchange_fill_id,
                    "symbol": f.symbol,
                    "confidence": "UNASSIGNED",
                    "reason": "No matching SDK telemetry event or explicit attribution rule.",
                }
            )

    return {
        "total_fills_inspected": len(fills),
        "attributed_count": len(attributed),
        "ambiguous_unassigned_count": len(ambiguous_unassigned),
        "unattributed_count": len(unattributed),
        "attributed": attributed[:50],
        "ambiguous_unassigned": ambiguous_unassigned[:25],
        "unattributed": unattributed[:25],
    }


def compute_strategy_data_reliability(
    db: Session,
    *,
    user_id: str,
    strategy: Optional[Strategy] = None,
) -> Dict[str, Any]:
    """Unified Data Quality & Model Reliability Centre snapshot."""
    settings = get_settings()
    now = datetime.now(timezone.utc)

    conn = db.query(ExchangeConnection).filter(ExchangeConnection.user_id == user_id).order_by(ExchangeConnection.updated_at.desc()).first()
    fill_sync = db.query(FillSyncState).filter(FillSyncState.user_id == user_id).first()
    latest_pos = (
        db.query(PositionSnapshot)
        .filter(PositionSnapshot.user_id == user_id)
        .order_by(PositionSnapshot.snapshot_at.desc())
        .first()
    )

    tel_q = db.query(StrategyTelemetryEvent).filter(StrategyTelemetryEvent.user_id == user_id)
    if strategy:
        tel_q = tel_q.filter(StrategyTelemetryEvent.strategy_id == strategy.id)
    tel_rows = tel_q.order_by(StrategyTelemetryEvent.received_at.desc()).limit(100).all()

    avg_completeness = round(sum(r.completeness_score for r in tel_rows) / len(tel_rows), 1) if tel_rows else None
    out_of_order = sum(1 for r in tel_rows if r.out_of_order)
    max_skew_ms = round(max((abs(r.clock_skew_ms) for r in tel_rows), default=0.0), 1)

    latest_hmm = (
        db.query(ModelVersion)
        .filter(ModelVersion.model_type == "HMM")
        .order_by(ModelVersion.created_at.desc())
        .first()
    )

    def _age_s(dt: Optional[datetime]) -> Optional[int]:
        if not dt:
            return None
        d = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        return max(0, int((now - d).total_seconds()))

    pos_age = _age_s(latest_pos.snapshot_at if latest_pos else None)
    tel_age = _age_s(tel_rows[0].received_at if tel_rows else (strategy.last_heartbeat_at if strategy else None))
    fill_age = _age_s(fill_sync.last_sync_at if fill_sync else None)

    fail_safe_triggered = False
    warnings: List[str] = []
    if conn is None or conn.status != "AUTHENTICATED":
        warnings.append("Delta account not authenticated — account-level automation disabled.")
    if pos_age is not None and pos_age > settings.delta_stale_seconds:
        fail_safe_triggered = True
        warnings.append(f"Account position snapshot is stale ({pos_age}s > {settings.delta_stale_seconds}s threshold).")
    if avg_completeness is not None and avg_completeness < 70.0:
        fail_safe_triggered = True
        warnings.append(f"Strategy telemetry completeness is low ({avg_completeness}%).")

    return {
        "fail_safe_policy": "NO DATA = NO UNJUSTIFIED AUTOMATED ACTION",
        "fail_safe_suppressing_actions": fail_safe_triggered,
        "warnings": warnings,
        "freshness": {
            "delta_connection_status": conn.status if conn else "DISCONNECTED",
            "account_positions_age_seconds": pos_age,
            "fill_sync_age_seconds": fill_age,
            "strategy_telemetry_age_seconds": tel_age,
        },
        "telemetry_quality": {
            "events_inspected": len(tel_rows),
            "avg_completeness_score": avg_completeness,
            "out_of_order_events": out_of_order,
            "max_clock_skew_ms": max_skew_ms,
        },
        "model_reliability": {
            "latest_hmm_version": latest_hmm.version if latest_hmm else "UNAVAILABLE",
            "hmm_converged": latest_hmm.converged if latest_hmm else None,
            "dataset_hash": (latest_hmm.state_occupancy_json or {}).get("dataset_hash") if latest_hmm else None,
            "last_calibration_end": latest_hmm.train_end.isoformat() if latest_hmm else None,
        },
        "checked_at": now.isoformat(),
    }
