"""Authenticated Delta connection vault & Trade DNA (GET /v2/fills) routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.api.auth import get_current_user
from backend.config.settings import get_settings
from backend.database.models import User
from backend.database.models_delta import (
    DeltaFill,
    ExchangeConnection,
    FillSyncState,
    VigilAuditEvent,
)
from backend.database.session import get_db
from backend.exchange.delta import DeltaAPIError, DeltaEnv, DeltaExchangeClient
from backend.security.crypto import decrypt_secret, encrypt_secret, mask_api_key
from backend.trade_dna import (
    compute_trade_dna_summary,
    generate_and_persist_insights,
    sync_connection_fills,
)

router = APIRouter(tags=["Delta Connection & Trade DNA"])


class DeltaConnectPayload(BaseModel):
    environment: DeltaEnv = "india_testnet"
    label: str = Field(default="Delta Exchange India", max_length=120)
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    dry_run_default: bool = True
    verify_now: bool = True


class TradeDnaSyncPayload(BaseModel):
    environment: Optional[DeltaEnv] = None
    full_resync: bool = False
    product_ids: Optional[str] = None
    contract_types: Optional[str] = None
    start_time_us: Optional[int] = None
    end_time_us: Optional[int] = None


def build_client_for_connection(conn: ExchangeConnection) -> DeltaExchangeClient:
    api_key = decrypt_secret(conn.encrypted_api_key, conn.key_nonce_api_key, aad=conn.user_id) if conn.encrypted_api_key else ""
    api_secret = decrypt_secret(conn.encrypted_api_secret, conn.key_nonce_api_secret, aad=conn.user_id) if conn.encrypted_api_secret else ""
    env: DeltaEnv = "india_live" if conn.environment == "india_live" else "india_testnet"
    return DeltaExchangeClient(delta_env=env, api_key=api_key, api_secret=api_secret)


def get_active_connection(
    db: Session,
    user: User,
    environment: Optional[str] = None,
) -> Optional[ExchangeConnection]:
    q = db.query(ExchangeConnection).filter(ExchangeConnection.user_id == user.id)
    if environment:
        conn = q.filter(ExchangeConnection.environment == environment).first()
        if conn:
            return conn
    return q.order_by(ExchangeConnection.updated_at.desc()).first()


def _serialize_connection(db: Session, conn: Optional[ExchangeConnection]) -> Dict[str, Any]:
    settings = get_settings()
    if not conn:
        return {
            "connected": False,
            "connection_id": None,
            "exchange": "delta",
            "environment": "india_testnet",
            "label": "Not Connected",
            "status": "DISCONNECTED",
            "has_credentials": False,
            "api_key_masked": None,
            "dry_run_default": True,
            "allow_production_orders": settings.allow_production_orders,
            "permissions": {"read": False, "trading": False},
            "last_verified_at": None,
            "last_error": None,
            "balances": [],
            "sync_state": {"status": "NEVER_SYNCED", "total_fills_synced": 0, "last_sync_at": None},
        }
    sync = db.query(FillSyncState).filter(FillSyncState.connection_id == conn.id).first()
    balances = conn.last_balances_json.get("items", []) if isinstance(conn.last_balances_json, dict) else []
    return {
        "connected": conn.status == "AUTHENTICATED",
        "connection_id": conn.id,
        "exchange": conn.exchange,
        "environment": conn.environment,
        "label": conn.label,
        "status": conn.status,
        "has_credentials": bool(conn.encrypted_api_key and conn.encrypted_api_secret),
        "api_key_masked": conn.api_key_masked or None,
        "dry_run_default": conn.dry_run_default,
        "allow_production_orders": settings.allow_production_orders,
        "permissions": conn.permissions_json or {"read": False, "trading": False},
        "last_verified_at": conn.last_verified_at.isoformat() if conn.last_verified_at else None,
        "last_error": conn.last_error,
        "balances": balances,
        "sync_state": {
            "status": sync.last_sync_status if sync else "NEVER_SYNCED",
            "total_fills_synced": sync.total_fills_synced if sync else 0,
            "last_sync_at": sync.last_sync_at.isoformat() if (sync and sync.last_sync_at) else None,
            "error_message": sync.error_message if sync else None,
        },
    }


def _verify_connection_against_delta(db: Session, conn: ExchangeConnection) -> None:
    client = build_client_for_connection(conn)
    if not client.api_key or not client.api_secret:
        conn.status = "PUBLIC_ONLY"
        conn.permissions_json = {"read": False, "trading": False}
        conn.last_error = None
        conn.last_verified_at = datetime.now(timezone.utc)
        db.commit()
        return

    try:
        balances = client.get_wallet_balances()
        # Verify fills & open orders read permissions explicitly
        client.get_fills_page(page_size=1)
        client.get_open_orders()
        conn.status = "AUTHENTICATED"
        conn.permissions_json = {
            "read": True,
            "fills_read": True,
            "positions_read": True,
            "trading": not conn.dry_run_default,
        }
        conn.last_balances_json = {"items": balances}
        conn.last_error = None
        conn.last_verified_at = datetime.now(timezone.utc)
        db.add(
            VigilAuditEvent(
                user_id=conn.user_id,
                connection_id=conn.id,
                category="CONNECTION",
                event_type="DELTA_CONNECTION_VERIFIED",
                is_simulation=False,
                summary=f"Verified Delta Exchange ({conn.environment}) API credentials ({conn.api_key_masked})",
                details_json={"environment": conn.environment, "dry_run_default": conn.dry_run_default},
            )
        )
        db.commit()
    except DeltaAPIError as exc:
        conn.status = "ERROR"
        conn.last_error = exc.message
        conn.last_verified_at = datetime.now(timezone.utc)
        db.add(
            VigilAuditEvent(
                user_id=conn.user_id,
                connection_id=conn.id,
                category="ERROR",
                event_type="DELTA_VERIFICATION_FAILED",
                is_simulation=False,
                summary=f"Delta verification failed ({exc.error_code})",
                details_json={"environment": conn.environment, "error_code": exc.error_code, "client_ip": exc.client_ip},
            )
        )
        db.commit()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/api/delta/status")
def delta_status(
    environment: Optional[DeltaEnv] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user, environment=environment)
    return _serialize_connection(db, conn)


@router.post("/api/delta/connect")
def delta_connect(
    payload: DeltaConnectPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = (
        db.query(ExchangeConnection)
        .filter(ExchangeConnection.user_id == current_user.id, ExchangeConnection.environment == payload.environment)
        .first()
    )
    if not conn:
        conn = ExchangeConnection(
            user_id=current_user.id,
            environment=payload.environment,
            label=payload.label,
            dry_run_default=payload.dry_run_default,
        )
        db.add(conn)
        db.flush()

    conn.label = payload.label
    conn.dry_run_default = payload.dry_run_default
    if payload.api_key and payload.api_key.strip():
        clean_k = payload.api_key.strip()
        ct_k, n_k = encrypt_secret(clean_k, aad=current_user.id)
        conn.encrypted_api_key = ct_k
        conn.key_nonce_api_key = n_k
        conn.api_key_masked = mask_api_key(clean_k)
    if payload.api_secret and payload.api_secret.strip():
        ct_s, n_s = encrypt_secret(payload.api_secret.strip(), aad=current_user.id)
        conn.encrypted_api_secret = ct_s
        conn.key_nonce_api_secret = n_s

    conn.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(conn)

    if payload.verify_now:
        _verify_connection_against_delta(db, conn)
        db.refresh(conn)

    return _serialize_connection(db, conn)


@router.post("/api/delta/verify")
def delta_verify(
    environment: Optional[DeltaEnv] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user, environment=environment)
    if not conn:
        raise HTTPException(status_code=404, detail="No Delta connection configured yet.")
    _verify_connection_against_delta(db, conn)
    db.refresh(conn)
    return _serialize_connection(db, conn)


@router.delete("/api/delta/disconnect")
def delta_disconnect(
    environment: Optional[DeltaEnv] = Query(default=None),
    purge_history: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user, environment=environment)
    if not conn:
        return {"disconnected": True, "connection_id": None}

    conn.encrypted_api_key = ""
    conn.key_nonce_api_key = ""
    conn.encrypted_api_secret = ""
    conn.key_nonce_api_secret = ""
    conn.api_key_masked = ""
    conn.status = "DISCONNECTED"
    conn.permissions_json = {"read": False, "trading": False}
    conn.last_balances_json = {}
    conn.last_error = None
    if purge_history:
        db.query(DeltaFill).filter(DeltaFill.connection_id == conn.id).delete()
    db.add(
        VigilAuditEvent(
            user_id=current_user.id,
            connection_id=conn.id,
            category="SECURITY",
            event_type="DELTA_CREDENTIALS_WIPED",
            is_simulation=False,
            summary=f"Disconnected & wiped Delta encrypted credentials for {conn.environment}",
            details_json={"purge_history": purge_history},
        )
    )
    db.commit()
    return {"disconnected": True, "connection_id": conn.id}


@router.post("/api/trade-dna/sync")
def sync_trade_dna(
    payload: TradeDnaSyncPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user, environment=payload.environment)
    if not conn or not (conn.encrypted_api_key and conn.encrypted_api_secret):
        raise HTTPException(
            status_code=400,
            detail="Connect and verify your Delta API credentials before syncing Trade DNA fills.",
        )
    client = build_client_for_connection(conn)
    try:
        sync_res = sync_connection_fills(
            db,
            conn,
            client,
            start_time_us=payload.start_time_us,
            end_time_us=payload.end_time_us,
            product_ids=payload.product_ids,
            contract_types=payload.contract_types,
            full_resync=payload.full_resync,
        )
    except DeltaAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    summary = compute_trade_dna_summary(db, current_user.id, period="30d", connection_id=conn.id)
    insights = generate_and_persist_insights(db, current_user.id, summary, connection_id=conn.id)
    return {"sync": sync_res, "insights_generated": len(insights)}


@router.get("/api/trade-dna/summary")
def trade_dna_summary(
    period: Literal["7d", "30d", "90d", "all"] = Query(default="30d"),
    symbol: Optional[str] = Query(default=None),
    contract_type: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user)
    summary = compute_trade_dna_summary(
        db,
        current_user.id,
        period=period,
        symbol=symbol,
        contract_type=contract_type,
        connection_id=conn.id if conn else None,
    )
    insights = generate_and_persist_insights(db, current_user.id, summary, connection_id=None)
    return {**summary, "insights": insights}


@router.get("/api/trade-dna/insights")
def trade_dna_insights(
    period: Literal["7d", "30d", "90d", "all"] = Query(default="30d"),
    symbol: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user)
    summary = compute_trade_dna_summary(
        db,
        current_user.id,
        period=period,
        symbol=symbol,
        connection_id=conn.id if conn else None,
    )
    insights = generate_and_persist_insights(db, current_user.id, summary, connection_id=conn.id if conn else None)
    return {"period": period, "insights": insights}


@router.get("/api/trade-dna/fills")
def trade_dna_fills(
    period: Literal["7d", "30d", "90d", "all"] = Query(default="30d"),
    symbol: Optional[str] = Query(default=None),
    contract_type: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user)
    summary = compute_trade_dna_summary(
        db,
        current_user.id,
        period=period,
        symbol=symbol,
        contract_type=contract_type,
        connection_id=conn.id if conn else None,
    )
    return {
        "total": summary["summary"]["execution_count"],
        "sync_status": summary["sync_status"],
        "fills": summary["recent_fills"][:limit],
    }


@router.get("/api/trade-dna/performance")
def trade_dna_performance(
    period: Literal["7d", "30d", "90d", "all"] = Query(default="30d"),
    symbol: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = get_active_connection(db, current_user)
    summary = compute_trade_dna_summary(
        db,
        current_user.id,
        period=period,
        symbol=symbol,
        connection_id=conn.id if conn else None,
    )
    return {
        "period": period,
        "pnl_curve": summary["pnl_curve"],
        "period_performance": summary["period_performance"],
        "instrument_breakdown": summary["instrument_breakdown"],
        "activity_by_day": summary["activity_by_day"],
        "exceptional_fills": summary["exceptional_fills"],
    }

