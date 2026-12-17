"""Incremental cursor-paginated Delta Exchange /v2/fills ingestion & product sync."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.database.models_delta import (
    DeltaFill,
    DeltaProduct,
    ExchangeConnection,
    FillSyncState,
    VigilAuditEvent,
)
from backend.exchange.delta.client import DeltaExchangeClient
from backend.exchange.delta.schemas import DeltaAPIError
from backend.trade_dna.accounting import (
    FillAccountingInput,
    ProductSpec,
    reconstruct_fills_accounting,
    to_decimal,
)

# Safe 60-second microsecond overlap window prevents skipping boundary fills across incremental syncs
INCREMENTAL_OVERLAP_US = 60 * 1_000_000


def _parse_iso_to_dt_and_us(raw: Any) -> tuple[datetime, int]:
    if isinstance(raw, (int, float)):
        val = int(raw)
        us = val if val > 10_000_000_000_000 else (val * 1000 if val > 10_000_000_000 else val * 1_000_000)
        return datetime.fromtimestamp(us / 1_000_000, tz=timezone.utc), us
    s = str(raw or "").strip()
    if s.isdigit():
        return _parse_iso_to_dt_and_us(int(s))
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), int(dt.timestamp() * 1_000_000)
    except ValueError:
        now = datetime.now(timezone.utc)
        return now, int(now.timestamp() * 1_000_000)


def sync_products_catalog(
    db: Session,
    client: DeltaExchangeClient,
    environment: str,
    force_refresh: bool = False,
) -> Dict[int, ProductSpec]:
    """Fetch live product specs from Delta and upsert into `products` table."""
    try:
        raw_products = client.list_products(force_refresh=force_refresh)
        now = datetime.now(timezone.utc)
        existing_map = {
            row.product_id: row
            for row in db.query(DeltaProduct).filter(DeltaProduct.environment == environment).all()
        }
        for p in raw_products:
            pid = int(p.get("id") or 0)
            if pid <= 0:
                continue
            settling = str(((p.get("settling_asset") or {}) if isinstance(p.get("settling_asset"), dict) else {}).get("symbol") or "USD")
            quoting = str(((p.get("quoting_asset") or {}) if isinstance(p.get("quoting_asset"), dict) else {}).get("symbol") or "USD")
            underlying = str(((p.get("underlying_asset") or {}) if isinstance(p.get("underlying_asset"), dict) else {}).get("symbol") or "BTC")
            row = existing_map.get(pid)
            sanitized_meta = {
                "id": pid,
                "symbol": p.get("symbol"),
                "contract_type": p.get("contract_type"),
                "contract_value": str(p.get("contract_value") or "1"),
                "tick_size": str(p.get("tick_size") or "0.01"),
                "settling_asset": settling,
                "quoting_asset": quoting,
                "underlying_asset": underlying,
                "is_quanto": bool(p.get("is_quanto", False)),
                "impact_size": p.get("impact_size"),
            }
            if row is None:
                row = DeltaProduct(
                    environment=environment,
                    product_id=pid,
                    symbol=str(p.get("symbol") or f"PROD-{pid}"),
                    contract_type=str(p.get("contract_type") or ""),
                    contract_value=str(p.get("contract_value") or "1"),
                    tick_size=str(p.get("tick_size") or "0.01"),
                    settling_asset=settling,
                    quoting_asset=quoting,
                    underlying_asset=underlying,
                    is_quanto=bool(p.get("is_quanto", False)),
                    state=str(p.get("state") or "live"),
                    raw_meta_json=sanitized_meta,
                    synced_at=now,
                )
                db.add(row)
                existing_map[pid] = row
            else:
                row.symbol = str(p.get("symbol") or row.symbol)
                row.contract_type = str(p.get("contract_type") or row.contract_type)
                row.contract_value = str(p.get("contract_value") or row.contract_value)
                row.tick_size = str(p.get("tick_size") or row.tick_size)
                row.settling_asset = settling
                row.quoting_asset = quoting
                row.underlying_asset = underlying
                row.is_quanto = bool(p.get("is_quanto", False))
                row.state = str(p.get("state") or "live")
                row.raw_meta_json = sanitized_meta
                row.synced_at = now
        db.commit()
    except DeltaAPIError:
        db.rollback()
        # Fall back cleanly to persisted products if Delta public catalog temporarily fails

    return load_product_specs(db, environment)


def load_product_specs(db: Session, environment: str) -> Dict[int, ProductSpec]:
    rows = db.query(DeltaProduct).filter(DeltaProduct.environment == environment).all()
    out: Dict[int, ProductSpec] = {}
    for r in rows:
        out[r.product_id] = ProductSpec(
            product_id=r.product_id,
            symbol=r.symbol,
            contract_type=r.contract_type,
            contract_value=to_decimal(r.contract_value, "1"),
            tick_size=to_decimal(r.tick_size, "0.01"),
            settling_asset=r.settling_asset,
            quoting_asset=r.quoting_asset,
            underlying_asset=r.underlying_asset,
            is_quanto=r.is_quanto,
        )
    return out


def _recompute_connection_accounting(
    db: Session,
    connection: ExchangeConnection,
    products_by_id: Dict[int, ProductSpec],
) -> None:
    rows = (
        db.query(DeltaFill)
        .filter(DeltaFill.connection_id == connection.id)
        .order_by(DeltaFill.executed_at_us.asc(), DeltaFill.exchange_fill_id.asc())
        .all()
    )
    if not rows:
        return
    by_sym = {s.symbol: s for s in products_by_id.values()}
    inputs = [
        FillAccountingInput(
            fill_id=r.id,
            product_id=r.product_id,
            symbol=r.symbol,
            side=r.side,
            size=to_decimal(r.size_str, "0"),
            price=to_decimal(r.price_str, "0"),
            commission=to_decimal(r.commission_str, "0"),
            executed_at_us=r.executed_at_us,
            exchange_pnl=to_decimal(r.exchange_pnl_str) if r.exchange_pnl_str is not None else None,
        )
        for r in rows
    ]
    computed = reconstruct_fills_accounting(inputs, products_by_id, by_sym)
    for r in rows:
        res = computed.get(r.id)
        if not res:
            continue
        r.accounting_mode = res.accounting_mode
        r.accounting_status = res.accounting_status
        r.notional_usd = float(res.notional_usd)
        r.reconstructed_gross_pnl = float(res.reconstructed_gross_pnl) if res.reconstructed_gross_pnl is not None else None
        r.net_pnl = float(res.net_pnl) if res.net_pnl is not None else None
        r.resulting_position_size = str(res.resulting_position_size)
    db.commit()


def sync_connection_fills(
    db: Session,
    connection: ExchangeConnection,
    client: DeltaExchangeClient,
    *,
    start_time_us: Optional[int] = None,
    end_time_us: Optional[int] = None,
    product_ids: Optional[str] = None,
    contract_types: Optional[str] = None,
    full_resync: bool = False,
    max_pages: int = 20,
) -> Dict[str, Any]:
    """Incrementally sync GET /v2/fills using microsecond epochs & cursor pagination, then run FIFO accounting."""
    sync_state = db.query(FillSyncState).filter(FillSyncState.connection_id == connection.id).first()
    if not sync_state:
        sync_state = FillSyncState(
            connection_id=connection.id,
            user_id=connection.user_id,
            last_sync_status="IN_PROGRESS",
        )
        db.add(sync_state)
        db.commit()

    products_by_id = sync_products_catalog(db, client, connection.environment)

    effective_start_us = start_time_us
    if effective_start_us is None and not full_resync and sync_state.last_fill_timestamp_us:
        effective_start_us = max(0, int(sync_state.last_fill_timestamp_us) - INCREMENTAL_OVERLAP_US)

    existing_ids = {
        row[0]
        for row in db.query(DeltaFill.exchange_fill_id).filter(DeltaFill.connection_id == connection.id).all()
    }

    inserted_count = 0
    skipped_duplicates = 0
    pages_fetched = 0
    after_cursor: Optional[str] = None
    max_ts_us = sync_state.last_fill_timestamp_us or 0

    try:
        while pages_fetched < max_pages:
            page = client.get_fills_page(
                start_time_us=effective_start_us,
                end_time_us=end_time_us,
                after=after_cursor,
                page_size=50,
                product_ids=product_ids,
                contract_types=contract_types,
            )
            pages_fetched += 1
            items = page.get("result") or []
            if not isinstance(items, list) or not items:
                break

            new_rows: List[DeltaFill] = []
            for raw in items:
                ext_id = str(raw.get("id") or "").strip()
                if not ext_id:
                    continue
                if ext_id in existing_ids:
                    skipped_duplicates += 1
                    continue
                existing_ids.add(ext_id)

                pid = int(raw.get("product_id") or 0)
                spec = products_by_id.get(pid)
                symbol = str(raw.get("product_symbol") or raw.get("symbol") or (spec.symbol if spec else f"PROD-{pid}"))
                ctype = str(raw.get("contract_type") or (spec.contract_type if spec else ""))
                dt, ts_us = _parse_iso_to_dt_and_us(raw.get("created_at"))
                if ts_us > max_ts_us:
                    max_ts_us = ts_us

                meta = raw.get("meta_data") if isinstance(raw.get("meta_data"), dict) else {}
                fill_type = str(raw.get("fill_type") or "normal")
                liq_fee = to_decimal(meta.get("liquidation_fee_deto"), "0")
                is_liq = ("liquidation" in fill_type.lower()) or (liq_fee > Decimal("0"))
                comm_dec = to_decimal(raw.get("commission"), "0")
                order_px_raw = raw.get("order_price")

                new_rows.append(
                    DeltaFill(
                        user_id=connection.user_id,
                        connection_id=connection.id,
                        exchange_fill_id=ext_id,
                        exchange_order_id=str(raw.get("order_id") or ""),
                        product_id=pid,
                        symbol=symbol,
                        contract_type=ctype,
                        side=str(raw.get("side") or "buy").lower(),
                        size_str=str(raw.get("size") or "0"),
                        price_str=str(raw.get("price") or "0"),
                        order_price_str=str(order_px_raw) if order_px_raw not in (None, "") else None,
                        commission_str=str(comm_dec),
                        settling_asset=str(raw.get("settling_asset_symbol") or (spec.settling_asset if spec else "USD")),
                        role=str(raw.get("role") or "taker").lower(),
                        fill_type=fill_type,
                        exchange_pnl_str=str(raw.get("pnl")) if raw.get("pnl") not in (None, "") else None,
                        is_liquidation=is_liq,
                        executed_at_us=ts_us,
                        executed_at=dt,
                        commission_float=float(comm_dec),
                    )
                )

            if new_rows:
                db.add_all(new_rows)
                db.commit()
                inserted_count += len(new_rows)

            meta_page = page.get("meta") if isinstance(page.get("meta"), dict) else {}
            next_after = meta_page.get("after")
            if not next_after or len(items) < 50:
                break
            after_cursor = str(next_after)

        _recompute_connection_accounting(db, connection, products_by_id)

        total_rows = db.query(DeltaFill).filter(DeltaFill.connection_id == connection.id).count()
        sync_state.last_cursor = after_cursor
        sync_state.last_fill_timestamp_us = max_ts_us or sync_state.last_fill_timestamp_us
        sync_state.last_sync_at = datetime.now(timezone.utc)
        sync_state.last_sync_status = "SYNCED"
        sync_state.total_fills_synced = total_rows
        sync_state.error_message = None

        db.add(
            VigilAuditEvent(
                user_id=connection.user_id,
                connection_id=connection.id,
                category="SYNC",
                event_type="TRADE_DNA_FILLS_SYNCED",
                is_simulation=False,
                summary=f"Synced {inserted_count} new fills ({skipped_duplicates} duplicates skipped, {pages_fetched} API pages)",
                details_json={
                    "environment": connection.environment,
                    "inserted": inserted_count,
                    "duplicates_skipped": skipped_duplicates,
                    "pages_fetched": pages_fetched,
                    "total_fills": total_rows,
                },
            )
        )
        db.commit()

        return {
            "status": "SYNCED",
            "inserted_fills": inserted_count,
            "duplicates_skipped": skipped_duplicates,
            "pages_fetched": pages_fetched,
            "total_fills": total_rows,
            "last_sync_at": sync_state.last_sync_at.isoformat() if sync_state.last_sync_at else None,
        }
    except DeltaAPIError as exc:
        db.rollback()
        sync_state = db.query(FillSyncState).filter(FillSyncState.connection_id == connection.id).first()
        if sync_state:
            sync_state.last_sync_status = "ERROR"
            sync_state.error_message = exc.message
            sync_state.last_sync_at = datetime.now(timezone.utc)
        db.add(
            VigilAuditEvent(
                user_id=connection.user_id,
                connection_id=connection.id,
                category="ERROR",
                event_type="TRADE_DNA_SYNC_FAILED",
                is_simulation=False,
                summary=f"Fill sync failed: {exc.error_code}",
                details_json={"error_code": exc.error_code, "message": exc.message},
            )
        )
        db.commit()
        raise

