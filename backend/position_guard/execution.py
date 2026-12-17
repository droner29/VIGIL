"""Safe bracket order workflow: pre-submit position re-fetch, drift checks, idempotency & reconciliation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.config.settings import get_settings
from backend.database.models_delta import (
    BracketOrder,
    ExchangeConnection,
    ExecutionAttempt,
    PositionSnapshot,
    VigilAuditEvent,
)
from backend.exchange.delta.client import DeltaExchangeClient
from backend.exchange.delta.schemas import (
    BracketLegSpec,
    DeltaAPIError,
    DeltaBracketCreateRequest,
    DeltaBracketUpdateRequest,
    TriggerMethod,
)
from backend.position_guard.validation import validate_bracket_levels
from backend.trade_dna.accounting import to_decimal
from backend.trade_dna.ingestion import sync_products_catalog


def _extract_bracket_order_id(open_orders: List[Dict[str, Any]], product_id: int) -> Optional[str]:
    """Detect active bracket / stop-loss protection associated with this contract."""
    for o in open_orders:
        if int(o.get("product_id") or 0) != product_id:
            continue
        order_type = str(o.get("order_type") or "").lower()
        stop_order_type = str(o.get("stop_order_type") or "").lower()
        is_bracket = bool(
            o.get("bracket_order")
            or o.get("bracket_stop_loss_price")
            or o.get("bracket_take_profit_price")
            or stop_order_type in ("stop_loss_order", "take_profit_order")
            or "stop" in order_type
            or o.get("reduce_only")
        )
        if is_bracket and o.get("id") is not None:
            return str(o.get("id"))
    return None


def fetch_live_positions_with_freshness(
    db: Session,
    connection: ExchangeConnection,
    client: DeltaExchangeClient,
) -> Dict[str, Any]:
    """Fetch live margined positions + open orders + tickers from Delta and persist snapshots."""
    products = sync_products_catalog(db, client, connection.environment)
    raw_positions = client.get_positions_margined()
    open_orders = client.get_open_orders()
    snapshot_at = datetime.now(timezone.utc)

    positions: List[Dict[str, Any]] = []
    for p in raw_positions:
        sz = to_decimal(p.get("size"), "0")
        if sz == 0:
            continue
        pid = int(p.get("product_id") or 0)
        symbol = str(p.get("product_symbol") or p.get("symbol") or (products[pid].symbol if pid in products else f"PROD-{pid}"))
        spec = products.get(pid)
        mark_px = to_decimal(p.get("mark_price"), "0")
        spot_px = to_decimal(p.get("spot_price"), str(mark_px))
        # Supplement with live ticker if mark_price absent
        if mark_px <= 0:
            try:
                tk = client.get_ticker(symbol)
                mark_px = to_decimal(tk.get("mark_price"), "0")
                spot_px = to_decimal(tk.get("spot_price"), str(mark_px))
            except DeltaAPIError:
                pass

        direction = "LONG" if sz > 0 else "SHORT"
        bracket_id = _extract_bracket_order_id(open_orders, pid)
        abs_sz = abs(sz)
        cv = spec.contract_value if spec else Decimal("1")
        notional = abs_sz * mark_px * cv if mark_px > 0 else Decimal("0")

        snap = PositionSnapshot(
            user_id=connection.user_id,
            connection_id=connection.id,
            product_id=pid,
            symbol=symbol,
            direction=direction,
            size_str=format(abs_sz.normalize(), "f"),
            entry_price_str=format(to_decimal(p.get("entry_price"), "0"), "f"),
            mark_price_str=format(mark_px, "f"),
            spot_price_str=format(spot_px, "f"),
            unrealized_pnl=float(to_decimal(p.get("unrealized_pnl"), "0")),
            margin=float(to_decimal(p.get("margin"), "0")),
            has_existing_bracket=bool(bracket_id),
            existing_bracket_order_id=bracket_id,
            snapshot_at=snapshot_at,
            raw_json={
                "product_id": pid,
                "symbol": symbol,
                "size": str(p.get("size")),
                "entry_price": str(p.get("entry_price")),
                "mark_price": str(mark_px),
                "unrealized_pnl": str(p.get("unrealized_pnl") or "0"),
                "margin": str(p.get("margin") or "0"),
            },
        )
        db.add(snap)
        db.flush()

        positions.append(
            {
                "snapshot_id": snap.id,
                "product_id": pid,
                "symbol": symbol,
                "contract_type": spec.contract_type if spec else str(p.get("contract_type") or ""),
                "tick_size": format(spec.tick_size, "f") if spec else "0.01",
                "contract_value": format(cv, "f"),
                "direction": direction,
                "size": snap.size_str,
                "entry_price": snap.entry_price_str,
                "mark_price": snap.mark_price_str,
                "spot_price": snap.spot_price_str,
                "notional_exposure_usd": round(float(notional), 2),
                "unrealized_pnl": snap.unrealized_pnl,
                "margin": snap.margin,
                "protection_status": "PROTECTED" if bracket_id else "UNPROTECTED",
                "existing_bracket_order_id": bracket_id,
                "snapshot_at": snapshot_at.isoformat(),
                "age_seconds": 0,
            }
        )

    db.commit()
    return {
        "connection_id": connection.id,
        "environment": connection.environment,
        "refreshed_at": snapshot_at.isoformat(),
        "stale_threshold_seconds": get_settings().delta_stale_seconds,
        "positions": positions,
        "open_orders_count": len(open_orders),
    }


def _assert_execution_mode_permitted(
    connection: ExchangeConnection,
    requested_dry_run: bool,
    confirm_production_live: bool,
) -> str:
    settings = get_settings()
    if requested_dry_run or connection.dry_run_default:
        return "DRY_RUN"
    if connection.environment == "india_testnet":
        return "TESTNET"
    if connection.environment == "india_live":
        if not settings.allow_production_orders:
            raise HTTPException(
                status_code=403,
                detail="Production order submission is disabled by server policy (VIGIL_ALLOW_PRODUCTION_ORDERS=false). Keep Dry-Run ON or switch to India Testnet.",
            )
        if not confirm_production_live:
            raise HTTPException(
                status_code=400,
                detail="Explicit production confirmation flag (confirm_production_live=true) is required before submitting live Delta orders.",
            )
        return "PRODUCTION"
    return "DRY_RUN"


def _verify_position_unchanged_and_fresh(
    client: DeltaExchangeClient,
    *,
    product_id: int,
    expected_direction: str,
    expected_size: Decimal,
    snapshot_at: Optional[datetime],
    stale_limit_s: int,
) -> Tuple[Decimal, List[Dict[str, Any]]]:
    if snapshot_at is not None:
        ref = snapshot_at if snapshot_at.tzinfo else snapshot_at.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - ref).total_seconds()
        if age > stale_limit_s:
            raise HTTPException(
                status_code=409,
                detail=f"Position snapshot is {int(age)}s old (limit {stale_limit_s}s). Refresh positions and preview again before submitting.",
            )

    live_positions = client.get_positions_margined()
    match = next((p for p in live_positions if int(p.get("product_id") or 0) == product_id and to_decimal(p.get("size"), "0") != 0), None)
    if not match:
        raise HTTPException(
            status_code=409,
            detail="Live Delta position no longer exists or has closed. Refresh Position Guard before acting.",
        )

    live_sz = to_decimal(match.get("size"), "0")
    live_dir = "LONG" if live_sz > 0 else "SHORT"
    if live_dir != expected_direction.upper():
        raise HTTPException(
            status_code=409,
            detail=f"Position direction changed from {expected_direction} to {live_dir}. Re-calculate bracket levels.",
        )
    if abs(live_sz) != abs(expected_size):
        raise HTTPException(
            status_code=409,
            detail=f"Live position size changed from {abs(expected_size)} to {abs(live_sz)}. Refresh and re-preview.",
        )

    live_mark = to_decimal(match.get("mark_price"), "0")
    if live_mark <= 0:
        tk = client.get_ticker(str(match.get("product_symbol") or product_id))
        live_mark = to_decimal(tk.get("mark_price"), "0")

    open_orders = client.get_open_orders(product_id=product_id)
    return live_mark, open_orders


def submit_bracket_protection(
    db: Session,
    *,
    connection: ExchangeConnection,
    client: DeltaExchangeClient,
    product_id: int,
    symbol: str,
    expected_direction: str,
    expected_size: Decimal,
    stop_trigger: Decimal,
    take_profit_trigger: Decimal,
    stop_order_type: str,
    take_profit_order_type: str,
    stop_limit_price: Optional[Decimal],
    take_profit_limit_price: Optional[Decimal],
    trigger_method: TriggerMethod,
    whole_position_ack: bool,
    requested_dry_run: bool,
    confirm_production_live: bool,
    client_order_id: Optional[str] = None,
    preview_id: Optional[str] = None,
    snapshot_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Execute mandatory 15-step bracket placement workflow (`POST /v2/orders/bracket`)."""
    if not whole_position_ack:
        raise HTTPException(
            status_code=400,
            detail="You must acknowledge that a Delta bracket order closes 100% of the open contract position.",
        )

    cid = client_order_id or str(uuid.uuid4())
    existing_dup = (
        db.query(BracketOrder)
        .filter(BracketOrder.user_id == connection.user_id, BracketOrder.client_order_id == cid)
        .first()
    )
    if existing_dup:
        raise HTTPException(
            status_code=409,
            detail=f"Duplicate bracket submission rejected for idempotency key '{cid}' (status={existing_dup.status}).",
        )

    mode = _assert_execution_mode_permitted(connection, requested_dry_run, confirm_production_live)
    products = sync_products_catalog(db, client, connection.environment)
    spec = products.get(product_id)
    tick = spec.tick_size if spec else Decimal("0.01")

    live_mark, open_orders = _verify_position_unchanged_and_fresh(
        client,
        product_id=product_id,
        expected_direction=expected_direction,
        expected_size=expected_size,
        snapshot_at=snapshot_at,
        stale_limit_s=get_settings().delta_stale_seconds,
    )

    existing_bracket_id = _extract_bracket_order_id(open_orders, product_id)
    if existing_bracket_id:
        raise HTTPException(
            status_code=409,
            detail=f"An active protective order/bracket (#{existing_bracket_id}) already exists for {symbol}. Use Edit Bracket instead.",
        )

    errors = validate_bracket_levels(
        direction=expected_direction,
        reference_price=live_mark,
        stop_trigger=stop_trigger,
        take_profit_trigger=take_profit_trigger,
        tick_size=tick,
        stop_order_type=stop_order_type,
        stop_limit=stop_limit_price,
    )
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))

    sl_spec = BracketLegSpec(
        order_type="limit_order" if stop_order_type == "limit_order" else "market_order",
        stop_price=format(stop_trigger, "f"),
        limit_price=format(stop_limit_price, "f") if (stop_order_type == "limit_order" and stop_limit_price is not None) else None,
    )
    tp_spec = BracketLegSpec(
        order_type="limit_order" if take_profit_order_type == "limit_order" else "market_order",
        stop_price=format(take_profit_trigger, "f"),
        limit_price=format(take_profit_limit_price or take_profit_trigger, "f")
        if take_profit_order_type == "limit_order"
        else None,
    )
    delta_req = DeltaBracketCreateRequest(
        product_id=product_id,
        product_symbol=symbol,
        stop_loss_order=sl_spec,
        take_profit_order=tp_spec,
        bracket_stop_trigger_method=trigger_method,
    )
    payload_dict = delta_req.model_dump(exclude_none=True)

    bracket = BracketOrder(
        user_id=connection.user_id,
        connection_id=connection.id,
        preview_id=preview_id,
        client_order_id=cid,
        product_id=product_id,
        symbol=symbol,
        environment=connection.environment,
        execution_mode=mode,
        status="DRY_RUN_VALIDATED" if mode == "DRY_RUN" else "SUBMITTING",
        stop_loss_json=sl_spec.model_dump(exclude_none=True),
        take_profit_json=tp_spec.model_dump(exclude_none=True),
        trigger_method=trigger_method,
        whole_position_ack=whole_position_ack,
    )
    db.add(bracket)
    db.flush()

    if mode == "DRY_RUN":
        dry_resp = {
            "dry_run": True,
            "real_order_submitted": False,
            "endpoint": "POST /v2/orders/bracket",
            "validated_payload": payload_dict,
            "verified_live_mark_price": format(live_mark, "f"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        bracket.exchange_response_json = dry_resp
        db.add(
            ExecutionAttempt(
                bracket_order_id=bracket.id,
                user_id=connection.user_id,
                attempt_no=1,
                endpoint="/v2/orders/bracket",
                http_method="POST",
                request_payload_json=payload_dict,
                status_code=200,
                outcome="DRY_RUN",
                reconciled=True,
            )
        )
        db.add(
            VigilAuditEvent(
                user_id=connection.user_id,
                connection_id=connection.id,
                category="BRACKET",
                event_type="BRACKET_DRY_RUN_VALIDATED",
                is_simulation=True,
                summary=f"Dry-run validated whole-position bracket for {symbol} ({expected_direction} {expected_size})",
                details_json=dry_resp,
            )
        )
        db.commit()
        return {"bracket": _serialize_bracket(bracket)}

    # Real Testnet or Live Production submission
    try:
        resp = client.place_bracket_order(delta_req)
        result = resp.get("result") if isinstance(resp.get("result"), dict) else resp
        ex_id = str(result.get("id") or "") if isinstance(result, dict) else ""
        bracket.exchange_order_id = ex_id or None
        bracket.status = "ACTIVE"
        bracket.exchange_response_json = {"real_order_submitted": True, "delta_response": resp}
        db.add(
            ExecutionAttempt(
                bracket_order_id=bracket.id,
                user_id=connection.user_id,
                attempt_no=1,
                endpoint="/v2/orders/bracket",
                http_method="POST",
                request_payload_json=payload_dict,
                status_code=200,
                outcome="CONFIRMED",
                reconciled=True,
            )
        )
        db.add(
            VigilAuditEvent(
                user_id=connection.user_id,
                connection_id=connection.id,
                category="BRACKET",
                event_type="BRACKET_ORDER_CONFIRMED",
                is_simulation=False,
                summary=f"Delta confirmed bracket #{ex_id or 'submitted'} on {symbol} ({mode})",
                details_json={"exchange_order_id": ex_id, "mode": mode, "symbol": symbol},
            )
        )
        db.commit()
        return {"bracket": _serialize_bracket(bracket)}
    except DeltaAPIError as exc:
        outcome = "UNKNOWN_TIMEOUT" if exc.is_unknown_outcome else "REJECTED"
        reconciled_id: Optional[str] = None
        if exc.is_unknown_outcome:
            # Reconcile exchange state before ever considering a retry
            try:
                post_orders = client.get_open_orders(product_id=product_id)
                reconciled_id = _extract_bracket_order_id(post_orders, product_id)
                if reconciled_id:
                    bracket.exchange_order_id = reconciled_id
                    bracket.status = "ACTIVE_RECONCILED"
                else:
                    bracket.status = "UNKNOWN_NEEDS_RECONCILIATION"
            except DeltaAPIError:
                bracket.status = "UNKNOWN_NEEDS_RECONCILIATION"
        else:
            bracket.status = "REJECTED"

        bracket.exchange_response_json = {
            "error_code": exc.error_code,
            "message": exc.message,
            "reconciled_order_id": reconciled_id,
        }
        db.add(
            ExecutionAttempt(
                bracket_order_id=bracket.id,
                user_id=connection.user_id,
                attempt_no=1,
                endpoint="/v2/orders/bracket",
                http_method="POST",
                request_payload_json=payload_dict,
                status_code=exc.status_code,
                outcome=outcome,
                reconciled=bool(reconciled_id),
                error_detail=exc.message,
            )
        )
        db.add(
            VigilAuditEvent(
                user_id=connection.user_id,
                connection_id=connection.id,
                category="ERROR",
                event_type="BRACKET_SUBMISSION_RECONCILED" if reconciled_id else "BRACKET_SUBMISSION_FAILED",
                is_simulation=False,
                summary=f"Bracket request {outcome} on {symbol}: {exc.error_code}",
                details_json={"reconciled_order_id": reconciled_id, "error": exc.message},
            )
        )
        db.commit()
        if reconciled_id:
            return {"bracket": _serialize_bracket(bracket), "reconciled": True}
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def edit_existing_bracket(
    db: Session,
    *,
    connection: ExchangeConnection,
    client: DeltaExchangeClient,
    bracket_id: str,
    exchange_order_id: int,
    product_id: int,
    symbol: str,
    expected_direction: str,
    stop_trigger: Decimal,
    take_profit_trigger: Decimal,
    stop_order_type: str,
    take_profit_order_type: str,
    stop_limit_price: Optional[Decimal],
    take_profit_limit_price: Optional[Decimal],
    trigger_method: TriggerMethod,
    requested_dry_run: bool,
    confirm_production_live: bool,
) -> Dict[str, Any]:
    """Safely update an existing bracket order using PUT /v2/orders/bracket."""
    mode = _assert_execution_mode_permitted(connection, requested_dry_run, confirm_production_live)
    products = sync_products_catalog(db, client, connection.environment)
    spec = products.get(product_id)
    tick = spec.tick_size if spec else Decimal("0.01")

    ticker = client.get_ticker(symbol)
    live_mark = to_decimal(ticker.get("mark_price"), "0")
    errors = validate_bracket_levels(
        direction=expected_direction,
        reference_price=live_mark,
        stop_trigger=stop_trigger,
        take_profit_trigger=take_profit_trigger,
        tick_size=tick,
        stop_order_type=stop_order_type,
        stop_limit=stop_limit_price,
    )
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))

    sl_spec = BracketLegSpec(
        order_type="limit_order" if stop_order_type == "limit_order" else "market_order",
        stop_price=format(stop_trigger, "f"),
        limit_price=format(stop_limit_price, "f") if (stop_order_type == "limit_order" and stop_limit_price is not None) else None,
    )
    tp_spec = BracketLegSpec(
        order_type="limit_order" if take_profit_order_type == "limit_order" else "market_order",
        stop_price=format(take_profit_trigger, "f"),
        limit_price=format(take_profit_limit_price or take_profit_trigger, "f")
        if take_profit_order_type == "limit_order"
        else None,
    )
    upd_req = DeltaBracketUpdateRequest(
        id=exchange_order_id,
        product_id=product_id,
        stop_loss_order=sl_spec,
        take_profit_order=tp_spec,
        bracket_stop_trigger_method=trigger_method,
    )
    payload_dict = upd_req.model_dump(exclude_none=True)

    rec = (
        db.query(BracketOrder)
        .filter(BracketOrder.id == bracket_id, BracketOrder.user_id == connection.user_id)
        .first()
    )

    if mode == "DRY_RUN":
        dry_resp = {
            "dry_run": True,
            "real_order_submitted": False,
            "endpoint": "PUT /v2/orders/bracket",
            "validated_payload": payload_dict,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if rec:
            rec.stop_loss_json = sl_spec.model_dump(exclude_none=True)
            rec.take_profit_json = tp_spec.model_dump(exclude_none=True)
            rec.trigger_method = trigger_method
            rec.exchange_response_json = dry_resp
        db.add(
            VigilAuditEvent(
                user_id=connection.user_id,
                connection_id=connection.id,
                category="BRACKET",
                event_type="BRACKET_EDIT_DRY_RUN",
                is_simulation=True,
                summary=f"Dry-run validated bracket edit #{exchange_order_id} on {symbol}",
                details_json=dry_resp,
            )
        )
        db.commit()
        return {"updated": True, "mode": "DRY_RUN", "validated_payload": payload_dict}

    try:
        resp = client.update_bracket_order(upd_req)
    except DeltaAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if rec:
        rec.stop_loss_json = sl_spec.model_dump(exclude_none=True)
        rec.take_profit_json = tp_spec.model_dump(exclude_none=True)
        rec.trigger_method = trigger_method
        rec.status = "EDITED_ACTIVE"
        rec.exchange_response_json = {"real_order_submitted": True, "delta_response": resp}
    db.add(
        VigilAuditEvent(
            user_id=connection.user_id,
            connection_id=connection.id,
            category="BRACKET",
            event_type="BRACKET_ORDER_EDITED",
            is_simulation=False,
            summary=f"Updated bracket #{exchange_order_id} on {symbol} via PUT /v2/orders/bracket",
            details_json={"exchange_order_id": exchange_order_id, "mode": mode, "symbol": symbol},
        )
    )
    db.commit()
    return {"updated": True, "mode": mode, "delta_response": resp}


def _serialize_bracket(b: BracketOrder) -> Dict[str, Any]:
    return {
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
        "whole_position_ack": b.whole_position_ack,
        "exchange_response": b.exchange_response_json,
        "created_at": b.created_at.isoformat() if b.created_at else None,
        "updated_at": b.updated_at.isoformat() if b.updated_at else None,
    }

