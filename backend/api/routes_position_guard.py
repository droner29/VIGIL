"""Adaptive Position Guard, Audit, Business Impact & Observability endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.api.auth import get_current_user
from backend.api.routes_trade_dna import build_client_for_connection, get_active_connection
from backend.config.settings import get_settings
from backend.database.models import ReplayMetric, ReplayRun, User
from backend.database.models_delta import (
    BracketOrder,
    DeltaFill,
    ExchangeConnection,
    FillSyncState,
    PositionSnapshot,
    ProtectionPreview,
    TradeInsight,
    VigilAuditEvent,
)
from backend.database.session import get_db
from backend.exchange.delta import DeltaAPIError, DeltaExchangeClient, TriggerMethod
from backend.position_guard import (
    RiskCalculationInput,
    calculate_protection_plan,
    edit_existing_bracket,
    fetch_live_positions_with_freshness,
    submit_bracket_protection,
)
from backend.position_guard.risk import compute_atr_and_vol_from_candles
from backend.trade_dna.accounting import classify_accounting_mode, to_decimal
from backend.trade_dna.ingestion import sync_products_catalog

router = APIRouter(tags=["Position Guard & Observability"])


class GuardPreviewPayload(BaseModel):
    environment: Optional[Literal["india_testnet", "india_live"]] = None
    product_id: int = Field(gt=0)
    symbol: str
    direction: Literal["LONG", "SHORT"]
    size: str
    entry_price: str
    reference_price: Optional[str] = None
    max_acceptable_loss_usd: str = "250"
    risk_preference: Literal["conservative", "balanced", "aggressive"] = "balanced"
    trigger_method: TriggerMethod = "mark_price"
    stop_order_type: Literal["market_order", "limit_order"] = "market_order"
    take_profit_order_type: Literal["limit_order", "market_order"] = "limit_order"
    limit_slippage_bps: str = "25"
    custom_stop_trigger: Optional[str] = None
    custom_take_profit_trigger: Optional[str] = None


class BracketCreatePayload(BaseModel):
    environment: Optional[Literal["india_testnet", "india_live"]] = None
    preview_id: Optional[str] = None
    client_order_id: Optional[str] = None
    product_id: int = Field(gt=0)
    symbol: str
    expected_direction: Literal["LONG", "SHORT"]
    expected_size: str
    stop_trigger_price: str
    take_profit_trigger_price: str
    stop_order_type: Literal["market_order", "limit_order"] = "market_order"
    take_profit_order_type: Literal["limit_order", "market_order"] = "limit_order"
    stop_limit_price: Optional[str] = None
    take_profit_limit_price: Optional[str] = None
    trigger_method: TriggerMethod = "mark_price"
    whole_position_ack: bool = False
    dry_run: bool = True
    confirm_production_live: bool = False
    snapshot_at: Optional[str] = None


class BracketUpdatePayload(BaseModel):
    exchange_order_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    symbol: str
    expected_direction: Literal["LONG", "SHORT"]
    stop_trigger_price: str
    take_profit_trigger_price: str
    stop_order_type: Literal["market_order", "limit_order"] = "market_order"
    take_profit_order_type: Literal["limit_order", "market_order"] = "limit_order"
    stop_limit_price: Optional[str] = None
    take_profit_limit_price: Optional[str] = None
    trigger_method: TriggerMethod = "mark_price"
    dry_run: bool = True
    confirm_production_live: bool = False


@router.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    settings = get_settings()
    return {
        "status": "OK" if db_ok else "DEGRADED",
        "database_connected": db_ok,
        "env": settings.env,
        "allow_production_orders": settings.allow_production_orders,
        "stale_threshold_seconds": settings.delta_stale_seconds,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/api/ready")
def readiness_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"ready": True, "database": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database not ready: {exc}") from exc


@router.get("/api/positions")
def list_live_positions(
    environment: Optional[Literal["india_testnet", "india_live"]] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user, environment=environment)
    if not conn or not (conn.encrypted_api_key and conn.encrypted_api_secret):
        return {
            "connected": False,
            "environment": environment or (conn.environment if conn else "india_testnet"),
            "refreshed_at": None,
            "stale_threshold_seconds": get_settings().delta_stale_seconds,
            "positions": [],
            "open_orders_count": 0,
        }
    client = build_client_for_connection(conn)
    try:
        data = fetch_live_positions_with_freshness(db, conn, client)
        return {"connected": True, **data}
    except DeltaAPIError as exc:
        db.add(
            VigilAuditEvent(
                user_id=current_user.id,
                connection_id=conn.id,
                category="ERROR",
                event_type="POSITION_FETCH_FAILED",
                is_simulation=False,
                summary=f"Failed loading live positions: {exc.error_code}",
                details_json={"message": exc.message},
            )
        )
        db.commit()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/api/positions/{snapshot_id}")
def get_position_detail(
    snapshot_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    snap = db.query(PositionSnapshot).filter(PositionSnapshot.id == snapshot_id).first()
    if not snap:
        raise HTTPException(status_code=404, detail="Position snapshot not found.")
    if snap.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this position.")

    conn = db.query(ExchangeConnection).filter(ExchangeConnection.id == snap.connection_id).first()
    env = conn.environment if conn else "india_testnet"
    client = build_client_for_connection(conn) if conn else DeltaExchangeClient(delta_env=env)
    products = sync_products_catalog(db, client, env)
    spec = products.get(snap.product_id)

    vol_pct = Decimal("45.0")
    atr_val: Optional[Decimal] = None
    try:
        candles = client.get_candles(snap.symbol, resolution="1h", hours_back=72)
        vol_pct, atr_val = compute_atr_and_vol_from_candles(candles)
    except DeltaAPIError:
        pass

    age_s = max(
        0,
        int(
            (
                datetime.now(timezone.utc)
                - (snap.snapshot_at if snap.snapshot_at.tzinfo else snap.snapshot_at.replace(tzinfo=timezone.utc))
            ).total_seconds()
        ),
    )

    return {
        "snapshot_id": snap.id,
        "product_id": snap.product_id,
        "symbol": snap.symbol,
        "direction": snap.direction,
        "size": snap.size_str,
        "entry_price": snap.entry_price_str,
        "mark_price": snap.mark_price_str,
        "spot_price": snap.spot_price_str,
        "unrealized_pnl": snap.unrealized_pnl,
        "margin": snap.margin,
        "has_existing_bracket": snap.has_existing_bracket,
        "existing_bracket_order_id": snap.existing_bracket_order_id,
        "snapshot_at": snap.snapshot_at.isoformat(),
        "age_seconds": age_s,
        "is_stale": age_s > get_settings().delta_stale_seconds,
        "product_spec": {
            "contract_type": spec.contract_type if spec else "",
            "tick_size": format(spec.tick_size, "f") if spec else "0.01",
            "contract_value": format(spec.contract_value, "f") if spec else "1",
            "settling_asset": spec.settling_asset if spec else "USD",
        },
        "market_volatility_pct": float(vol_pct),
        "atr_14h": float(atr_val) if atr_val is not None else None,
    }


@router.post("/api/guard/preview")
def preview_protection(
    payload: GuardPreviewPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user, environment=payload.environment)
    env = payload.environment or (conn.environment if conn else "india_testnet")
    client = build_client_for_connection(conn) if conn else DeltaExchangeClient(delta_env=env)
    products = sync_products_catalog(db, client, env)
    spec = products.get(payload.product_id)

    ref_px = to_decimal(payload.reference_price, "0") if payload.reference_price else Decimal("0")
    vol_pct = Decimal("45.0")
    atr_val: Optional[Decimal] = None
    try:
        if ref_px <= 0:
            tk = client.get_ticker(payload.symbol)
            ref_px = to_decimal(tk.get("mark_price") or tk.get("spot_price"), "0")
        candles = client.get_candles(payload.symbol, resolution="1h", hours_back=72)
        vol_pct, atr_val = compute_atr_and_vol_from_candles(candles)
    except DeltaAPIError:
        if ref_px <= 0:
            ref_px = to_decimal(payload.entry_price, "0")

    mode, _ = classify_accounting_mode(spec)
    plan = calculate_protection_plan(
        RiskCalculationInput(
            symbol=payload.symbol,
            product_id=payload.product_id,
            direction=payload.direction,
            size=to_decimal(payload.size, "0"),
            entry_price=to_decimal(payload.entry_price, "0"),
            reference_price=ref_px,
            contract_value=spec.contract_value if spec else Decimal("0.001"),
            tick_size=spec.tick_size if spec else Decimal("0.01"),
            accounting_mode="INVERSE_FIFO" if mode == "INVERSE_FIFO" else "LINEAR_FIFO",
            max_acceptable_loss_usd=to_decimal(payload.max_acceptable_loss_usd, "250"),
            volatility_pct=vol_pct,
            atr_value=atr_val,
            risk_preference=payload.risk_preference,
            trigger_method=payload.trigger_method,
            stop_order_type=payload.stop_order_type,
            take_profit_order_type=payload.take_profit_order_type,
            limit_slippage_bps=to_decimal(payload.limit_slippage_bps, "25"),
            custom_stop_trigger=to_decimal(payload.custom_stop_trigger) if payload.custom_stop_trigger else None,
            custom_take_profit_trigger=to_decimal(payload.custom_take_profit_trigger)
            if payload.custom_take_profit_trigger
            else None,
        )
    )

    preview_rec = ProtectionPreview(
        user_id=current_user.id,
        connection_id=conn.id if conn else None,
        product_id=plan.product_id,
        symbol=plan.symbol,
        direction=plan.direction,
        size_str=format(plan.size, "f"),
        entry_price_str=format(plan.entry_price, "f"),
        reference_price_str=format(plan.reference_price, "f"),
        max_loss_usd=payload.max_acceptable_loss_usd,
        trigger_method=payload.trigger_method,
        stop_trigger_price=format(plan.stop_trigger_price, "f"),
        stop_limit_price=format(plan.stop_limit_price, "f") if plan.stop_limit_price is not None else None,
        take_profit_trigger_price=format(plan.take_profit_trigger_price, "f"),
        take_profit_limit_price=format(plan.take_profit_limit_price, "f") if plan.take_profit_limit_price is not None else None,
        est_loss_usd=format(plan.potential_loss_usd, "f"),
        est_reward_usd=format(plan.potential_reward_usd, "f"),
        risk_reward_ratio=format(plan.risk_reward_ratio, "f"),
        notional_exposure_usd=format(plan.notional_exposure_usd, "f"),
        post_protection_exposure_usd=format(plan.post_protection_planned_risk_usd, "f"),
        warnings_json={"warnings": plan.warnings, "validation_errors": plan.validation_errors},
    )
    db.add(preview_rec)
    db.add(
        VigilAuditEvent(
            user_id=current_user.id,
            connection_id=conn.id if conn else None,
            category="PREVIEW",
            event_type="PROTECTION_PREVIEW_COMPUTED",
            is_simulation=True,
            summary=f"Previewed {plan.direction} bracket on {plan.symbol}: SL {plan.stop_trigger_price} / TP {plan.take_profit_trigger_price}",
            details_json={
                "symbol": plan.symbol,
                "risk_reward_ratio": format(plan.risk_reward_ratio, "f"),
                "est_loss_usd": format(plan.potential_loss_usd, "f"),
            },
        )
    )
    db.commit()
    db.refresh(preview_rec)

    return {
        "preview_id": preview_rec.id,
        "symbol": plan.symbol,
        "product_id": plan.product_id,
        "direction": plan.direction,
        "size": format(plan.size, "f"),
        "entry_price": format(plan.entry_price, "f"),
        "reference_price": format(plan.reference_price, "f"),
        "tick_size": format(plan.tick_size, "f"),
        "trigger_method": payload.trigger_method,
        "stop_order_type": payload.stop_order_type,
        "take_profit_order_type": payload.take_profit_order_type,
        "stop_trigger_price": format(plan.stop_trigger_price, "f"),
        "stop_limit_price": format(plan.stop_limit_price, "f") if plan.stop_limit_price is not None else None,
        "take_profit_trigger_price": format(plan.take_profit_trigger_price, "f"),
        "take_profit_limit_price": format(plan.take_profit_limit_price, "f") if plan.take_profit_limit_price is not None else None,
        "notional_exposure_usd": format(plan.notional_exposure_usd, "f"),
        "post_protection_planned_risk_usd": format(plan.post_protection_planned_risk_usd, "f"),
        "potential_loss_usd": format(plan.potential_loss_usd, "f"),
        "potential_reward_usd": format(plan.potential_reward_usd, "f"),
        "risk_reward_ratio": format(plan.risk_reward_ratio, "f"),
        "volatility_pct": float(vol_pct),
        "atr_14h": float(atr_val) if atr_val is not None else None,
        "warnings": plan.warnings,
        "validation_errors": plan.validation_errors,
        "is_valid": plan.is_valid,
    }


@router.post("/api/guard/brackets")
def create_bracket(
    payload: BracketCreatePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user, environment=payload.environment)
    if not conn or not (conn.encrypted_api_key and conn.encrypted_api_secret):
        raise HTTPException(status_code=400, detail="Connect a verified Delta Exchange account before creating brackets.")
    client = build_client_for_connection(conn)

    snap_dt: Optional[datetime] = None
    if payload.snapshot_at:
        try:
            snap_dt = datetime.fromisoformat(payload.snapshot_at.replace("Z", "+00:00"))
        except ValueError:
            snap_dt = None

    return submit_bracket_protection(
        db,
        connection=conn,
        client=client,
        product_id=payload.product_id,
        symbol=payload.symbol,
        expected_direction=payload.expected_direction,
        expected_size=to_decimal(payload.expected_size, "0"),
        stop_trigger=to_decimal(payload.stop_trigger_price, "0"),
        take_profit_trigger=to_decimal(payload.take_profit_trigger_price, "0"),
        stop_order_type=payload.stop_order_type,
        take_profit_order_type=payload.take_profit_order_type,
        stop_limit_price=to_decimal(payload.stop_limit_price) if payload.stop_limit_price else None,
        take_profit_limit_price=to_decimal(payload.take_profit_limit_price) if payload.take_profit_limit_price else None,
        trigger_method=payload.trigger_method,
        whole_position_ack=payload.whole_position_ack,
        requested_dry_run=payload.dry_run,
        confirm_production_live=payload.confirm_production_live,
        client_order_id=payload.client_order_id,
        preview_id=payload.preview_id,
        snapshot_at=snap_dt,
    )


@router.put("/api/guard/brackets/{bracket_id}")
def update_bracket(
    bracket_id: str,
    payload: BracketUpdatePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user)
    if not conn or not (conn.encrypted_api_key and conn.encrypted_api_secret):
        raise HTTPException(status_code=400, detail="Connect a verified Delta Exchange account before editing brackets.")
    client = build_client_for_connection(conn)
    return edit_existing_bracket(
        db,
        connection=conn,
        client=client,
        bracket_id=bracket_id,
        exchange_order_id=payload.exchange_order_id,
        product_id=payload.product_id,
        symbol=payload.symbol,
        expected_direction=payload.expected_direction,
        stop_trigger=to_decimal(payload.stop_trigger_price, "0"),
        take_profit_trigger=to_decimal(payload.take_profit_trigger_price, "0"),
        stop_order_type=payload.stop_order_type,
        take_profit_order_type=payload.take_profit_order_type,
        stop_limit_price=to_decimal(payload.stop_limit_price) if payload.stop_limit_price else None,
        take_profit_limit_price=to_decimal(payload.take_profit_limit_price) if payload.take_profit_limit_price else None,
        trigger_method=payload.trigger_method,
        requested_dry_run=payload.dry_run,
        confirm_production_live=payload.confirm_production_live,
    )


@router.get("/api/guard/status")
def guard_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    brackets = (
        db.query(BracketOrder)
        .filter(BracketOrder.user_id == current_user.id)
        .order_by(BracketOrder.created_at.desc())
        .limit(30)
        .all()
    )
    return {
        "allow_production_orders": settings.allow_production_orders,
        "stale_threshold_seconds": settings.delta_stale_seconds,
        "brackets": [
            {
                "id": b.id,
                "client_order_id": b.client_order_id,
                "exchange_order_id": b.exchange_order_id,
                "product_id": b.product_id,
                "symbol": b.symbol,
                "environment": b.environment,
                "execution_mode": b.execution_mode,
                "status": b.status,
                "stop_loss": b.stop_loss_json,
                "take_profit": b.take_profit_json,
                "trigger_method": b.trigger_method,
                "exchange_response": b.exchange_response_json,
                "created_at": b.created_at.isoformat(),
            }
            for b in brackets
        ],
    }


@router.get("/api/audit")
def list_vigil_audit(
    category: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=250),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(VigilAuditEvent).filter(VigilAuditEvent.user_id == current_user.id)
    if category and category.upper() != "ALL":
        q = q.filter(VigilAuditEvent.category == category.upper())
    rows = q.order_by(VigilAuditEvent.created_at.desc()).limit(limit).all()
    return {
        "events": [
            {
                "id": r.id,
                "correlation_id": r.correlation_id,
                "category": r.category,
                "event_type": r.event_type,
                "is_simulation": r.is_simulation,
                "summary": r.summary,
                "details": r.details_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/api/business-impact")
def business_impact_metrics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Distinct separation of actual measured product usage vs. historical replay outcomes."""
    verified_conns = (
        db.query(ExchangeConnection)
        .filter(ExchangeConnection.user_id == current_user.id, ExchangeConnection.status == "AUTHENTICATED")
        .count()
    )
    sync_runs = db.query(FillSyncState).filter(FillSyncState.user_id == current_user.id).count()
    total_fills = db.query(DeltaFill).filter(DeltaFill.user_id == current_user.id).count()
    insights_count = db.query(TradeInsight).filter(TradeInsight.user_id == current_user.id).count()
    previews_count = db.query(ProtectionPreview).filter(ProtectionPreview.user_id == current_user.id).count()
    dry_run_brackets = (
        db.query(BracketOrder)
        .filter(BracketOrder.user_id == current_user.id, BracketOrder.execution_mode == "DRY_RUN")
        .count()
    )
    live_brackets = (
        db.query(BracketOrder)
        .filter(
            BracketOrder.user_id == current_user.id,
            BracketOrder.execution_mode.in_(["TESTNET", "PRODUCTION"]),
            BracketOrder.status.in_(["ACTIVE", "ACTIVE_RECONCILED", "EDITED_ACTIVE"]),
        )
        .count()
    )
    latest_positions = (
        db.query(PositionSnapshot)
        .filter(PositionSnapshot.user_id == current_user.id)
        .order_by(PositionSnapshot.snapshot_at.desc())
        .limit(20)
        .all()
    )
    seen_pids = set()
    open_cnt = 0
    prot_cnt = 0
    for p in latest_positions:
        if p.product_id in seen_pids:
            continue
        seen_pids.add(p.product_id)
        open_cnt += 1
        if p.has_existing_bracket:
            prot_cnt += 1

    # Historical replay telemetry from preserved quantitative replay engine
    replays = (
        db.query(ReplayMetric)
        .join(ReplayRun, ReplayRun.id == ReplayMetric.replay_run_id)
        .filter(ReplayRun.created_by == current_user.id)
        .all()
    )
    avg_dd_avoided = round(sum(r.drawdown_avoided_pct for r in replays) / len(replays), 2) if replays else None

    return {
        "measured_product_usage": {
            "verified_connections": verified_conns,
            "fill_sync_checkpoints": sync_runs,
            "fills_ingested": total_fills,
            "insights_generated": insights_count,
            "protection_previews_computed": previews_count,
            "dry_run_brackets_validated": dry_run_brackets,
            "live_or_testnet_brackets_confirmed": live_brackets,
            "latest_open_positions": open_cnt,
            "latest_protected_positions": prot_cnt,
            "bracket_coverage_pct": round((prot_cnt / open_cnt) * 100.0, 1) if open_cnt > 0 else 0.0,
        },
        "historical_replay_evidence": {
            "completed_replay_runs": len(replays),
            "avg_drawdown_avoided_pct": avg_dd_avoided,
        },
        "delta_value_proposition": [
            {
                "pillar": "Zero Exchange Infrastructure",
                "metric_label": "Delta Hosting Required",
                "value": "0 services",
                "basis": "ARCHITECTURE",
            },
            {
                "pillar": "Bracket Adoption",
                "metric_label": "Protected Position Share",
                "value": f"{round((prot_cnt / open_cnt) * 100.0, 1) if open_cnt > 0 else 0.0}%",
                "basis": "MEASURED",
            },
            {
                "pillar": "Execution Cost Transparency",
                "metric_label": "Fills Analysed via /v2/fills",
                "value": f"{total_fills}",
                "basis": "MEASURED",
            },
        ],
    }

