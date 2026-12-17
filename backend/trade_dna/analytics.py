"""Execution analytics engine for Trade DNA derived strictly from persisted Delta fills."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.database.models_delta import DeltaFill, FillSyncState
from backend.trade_dna.accounting import to_decimal


def _period_cutoff(period: str) -> Optional[datetime]:
    now = datetime.now(timezone.utc)
    mapping = {
        "7d": now - timedelta(days=7),
        "30d": now - timedelta(days=30),
        "90d": now - timedelta(days=90),
    }
    return mapping.get(period.lower())


def compute_trade_dna_summary(
    db: Session,
    user_id: str,
    *,
    period: str = "30d",
    symbol: Optional[str] = None,
    contract_type: Optional[str] = None,
    connection_id: Optional[str] = None,
) -> Dict[str, Any]:
    q = db.query(DeltaFill).filter(DeltaFill.user_id == user_id)
    if connection_id:
        q = q.filter(DeltaFill.connection_id == connection_id)
    cutoff = _period_cutoff(period)
    if cutoff is not None:
        q = q.filter(DeltaFill.executed_at >= cutoff)
    if symbol and symbol.upper() != "ALL":
        q = q.filter(DeltaFill.symbol == symbol)
    if contract_type and contract_type.upper() != "ALL":
        q = q.filter(DeltaFill.contract_type == contract_type)

    fills: List[DeltaFill] = q.order_by(DeltaFill.executed_at_us.asc(), DeltaFill.exchange_fill_id.asc()).all()

    sync_q = db.query(FillSyncState).filter(FillSyncState.user_id == user_id)
    if connection_id:
        sync_q = sync_q.filter(FillSyncState.connection_id == connection_id)
    sync_state = sync_q.first()

    # Collect available filter values for user regardless of current filter
    all_symbols = sorted(
        {r[0] for r in db.query(DeltaFill.symbol).filter(DeltaFill.user_id == user_id).distinct().all() if r[0]}
    )
    all_types = sorted(
        {r[0] for r in db.query(DeltaFill.contract_type).filter(DeltaFill.user_id == user_id).distinct().all() if r[0]}
    )

    if not fills:
        return {
            "period": period,
            "symbol_filter": symbol or "ALL",
            "contract_type_filter": contract_type or "ALL",
            "available_symbols": all_symbols,
            "available_contract_types": all_types,
            "sync_status": {
                "status": sync_state.last_sync_status if sync_state else "NEVER_SYNCED",
                "last_sync_at": sync_state.last_sync_at.isoformat() if (sync_state and sync_state.last_sync_at) else None,
                "total_fills_synced": sync_state.total_fills_synced if sync_state else 0,
                "error_message": sync_state.error_message if sync_state else None,
            },
            "summary": {
                "execution_count": 0,
                "buy_count": 0,
                "sell_count": 0,
                "maker_count": 0,
                "taker_count": 0,
                "maker_share_pct": 0.0,
                "taker_share_pct": 0.0,
                "trading_notional_usd": 0.0,
                "gross_realized_pnl": 0.0,
                "total_commissions": 0.0,
                "net_realized_pnl": 0.0,
                "fee_to_notional_bps": 0.0,
                "taker_fee_share_pct": 0.0,
                "max_loss_streak": 0,
                "liquidation_events": 0,
                "unsupported_fills_count": 0,
                "avg_executions_per_active_day": 0.0,
                "active_trading_days": 0,
                "avg_price_slippage_bps": None,
            },
            "pnl_curve": [],
            "period_performance": [],
            "instrument_breakdown": [],
            "activity_by_day": [],
            "exceptional_fills": [],
            "recent_fills": [],
        }

    buy_count = 0
    sell_count = 0
    maker_count = 0
    taker_count = 0
    maker_fees = Decimal("0")
    taker_fees = Decimal("0")
    total_notional = Decimal("0")
    total_commissions = Decimal("0")
    gross_pnl_total = Decimal("0")
    net_pnl_total = Decimal("0")
    validated_count = 0
    unsupported_count = 0
    liquidation_count = 0
    slippage_samples_bps: List[float] = []

    current_loss_streak = 0
    max_loss_streak = 0

    by_symbol: Dict[str, Dict[str, Any]] = {}
    by_day: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"date": "", "executions": 0, "gross_pnl": 0.0, "fees": 0.0, "net_pnl": 0.0, "notional_usd": 0.0}
    )
    pnl_curve: List[Dict[str, Any]] = []
    cum_net = Decimal("0")
    cum_gross = Decimal("0")
    cum_fees = Decimal("0")
    exceptional_candidates: List[Dict[str, Any]] = []

    for f in fills:
        side = f.side.lower()
        if side == "buy":
            buy_count += 1
        else:
            sell_count += 1

        role = f.role.lower()
        comm = to_decimal(f.commission_str, "0")
        total_commissions += comm
        if role == "maker":
            maker_count += 1
            maker_fees += comm
        else:
            taker_count += 1
            taker_fees += comm

        notional = Decimal(str(f.notional_usd))
        total_notional += notional

        if f.is_liquidation:
            liquidation_count += 1

        # Slippage: execution price vs order limit price (if present)
        slip_bps: Optional[float] = None
        if f.order_price_str:
            op = to_decimal(f.order_price_str, "0")
            ep = to_decimal(f.price_str, "0")
            if op > 0 and ep > 0:
                raw_bps = float(((ep - op) / op) * Decimal("10000"))
                # Positive = paid worse price (higher on buy, lower on sell)
                slip_bps = round(raw_bps if side == "buy" else -raw_bps, 2)
                slippage_samples_bps.append(slip_bps)

        inst = by_symbol.setdefault(
            f.symbol,
            {
                "symbol": f.symbol,
                "contract_type": f.contract_type or "unknown",
                "settling_asset": f.settling_asset,
                "executions": 0,
                "buy_count": 0,
                "sell_count": 0,
                "maker_count": 0,
                "taker_count": 0,
                "notional_usd": 0.0,
                "gross_pnl": 0.0,
                "fees": 0.0,
                "net_pnl": 0.0,
                "liquidation_events": 0,
                "unsupported_count": 0,
                "accounting_status": f.accounting_status,
            },
        )
        inst["executions"] += 1
        inst["buy_count" if side == "buy" else "sell_count"] += 1
        inst["maker_count" if role == "maker" else "taker_count"] += 1
        inst["notional_usd"] = round(inst["notional_usd"] + float(notional), 2)
        inst["fees"] = round(inst["fees"] + float(comm), 6)
        if f.is_liquidation:
            inst["liquidation_events"] += 1

        day_key = f.executed_at.astimezone(timezone.utc).strftime("%Y-%m-%d")
        d_rec = by_day[day_key]
        d_rec["date"] = day_key
        d_rec["executions"] += 1
        d_rec["fees"] = round(d_rec["fees"] + float(comm), 6)
        d_rec["notional_usd"] = round(d_rec["notional_usd"] + float(notional), 2)

        cum_fees += comm
        if f.accounting_status == "VALIDATED" and f.reconstructed_gross_pnl is not None and f.net_pnl is not None:
            validated_count += 1
            gp = Decimal(str(f.reconstructed_gross_pnl))
            npnl = Decimal(str(f.net_pnl))
            gross_pnl_total += gp
            net_pnl_total += npnl
            cum_gross += gp
            cum_net += npnl
            inst["gross_pnl"] = round(inst["gross_pnl"] + float(gp), 6)
            inst["net_pnl"] = round(inst["net_pnl"] + float(npnl), 6)
            d_rec["gross_pnl"] = round(d_rec["gross_pnl"] + float(gp), 6)
            d_rec["net_pnl"] = round(d_rec["net_pnl"] + float(npnl), 6)

            # Loss streak measured across closing executions with non-zero gross P&L
            if gp < 0:
                current_loss_streak += 1
                max_loss_streak = max(max_loss_streak, current_loss_streak)
            elif gp > 0:
                current_loss_streak = 0
        else:
            unsupported_count += 1
            inst["unsupported_count"] += 1
            inst["accounting_status"] = "UNSUPPORTED"

        pnl_curve.append(
            {
                "timestamp": f.executed_at.isoformat(),
                "label": f.executed_at.strftime("%b %d %H:%M"),
                "symbol": f.symbol,
                "cumulative_net_pnl": round(float(cum_net), 4),
                "cumulative_gross_pnl": round(float(cum_gross), 4),
                "cumulative_fees": round(float(cum_fees), 4),
            }
        )

        # Exceptional execution flagging (liquidation, large loss, large fee, or material slippage)
        reasons = []
        if f.is_liquidation:
            reasons.append("LIQUIDATION_ACTIVITY")
        if f.net_pnl is not None and f.net_pnl < -25.0:
            reasons.append("LARGE_NET_LOSS")
        if float(comm) > 5.0:
            reasons.append("HIGH_COMMISSION")
        if slip_bps is not None and abs(slip_bps) > 15.0:
            reasons.append("ELEVATED_SLIPPAGE")
        if reasons:
            exceptional_candidates.append(
                {
                    "exchange_fill_id": f.exchange_fill_id,
                    "symbol": f.symbol,
                    "side": f.side,
                    "size": f.size_str,
                    "price": f.price_str,
                    "commission": f.commission_str,
                    "net_pnl": f.net_pnl,
                    "slippage_bps": slip_bps,
                    "reasons": reasons,
                    "executed_at": f.executed_at.isoformat(),
                }
            )

    n = len(fills)
    active_days = len(by_day)
    fee_bps = float((total_commissions / total_notional) * Decimal("10000")) if total_notional > 0 else 0.0
    taker_fee_pct = float((taker_fees / total_commissions) * Decimal("100")) if total_commissions > 0 else 0.0

    period_perf = sorted(by_day.values(), key=lambda x: x["date"])
    inst_list = sorted(by_symbol.values(), key=lambda x: x["fees"], reverse=True)

    recent_serialized = [
        {
            "id": f.id,
            "exchange_fill_id": f.exchange_fill_id,
            "exchange_order_id": f.exchange_order_id,
            "symbol": f.symbol,
            "contract_type": f.contract_type,
            "side": f.side,
            "size": f.size_str,
            "price": f.price_str,
            "order_price": f.order_price_str,
            "commission": f.commission_str,
            "settling_asset": f.settling_asset,
            "role": f.role,
            "fill_type": f.fill_type,
            "is_liquidation": f.is_liquidation,
            "accounting_mode": f.accounting_mode,
            "accounting_status": f.accounting_status,
            "reconstructed_gross_pnl": f.reconstructed_gross_pnl,
            "net_pnl": f.net_pnl,
            "resulting_position_size": f.resulting_position_size,
            "executed_at": f.executed_at.isoformat(),
        }
        for f in reversed(fills[-100:])
    ]

    return {
        "period": period,
        "symbol_filter": symbol or "ALL",
        "contract_type_filter": contract_type or "ALL",
        "available_symbols": all_symbols,
        "available_contract_types": all_types,
        "sync_status": {
            "status": sync_state.last_sync_status if sync_state else "SYNCED",
            "last_sync_at": sync_state.last_sync_at.isoformat() if (sync_state and sync_state.last_sync_at) else None,
            "total_fills_synced": sync_state.total_fills_synced if sync_state else n,
            "error_message": sync_state.error_message if sync_state else None,
        },
        "summary": {
            "execution_count": n,
            "buy_count": buy_count,
            "sell_count": sell_count,
            "maker_count": maker_count,
            "taker_count": taker_count,
            "maker_share_pct": round((maker_count / n) * 100.0, 1),
            "taker_share_pct": round((taker_count / n) * 100.0, 1),
            "trading_notional_usd": round(float(total_notional), 2),
            "gross_realized_pnl": round(float(gross_pnl_total), 4),
            "total_commissions": round(float(total_commissions), 4),
            "net_realized_pnl": round(float(net_pnl_total), 4),
            "fee_to_notional_bps": round(fee_bps, 2),
            "taker_fee_share_pct": round(taker_fee_pct, 1),
            "max_loss_streak": max_loss_streak,
            "liquidation_events": liquidation_count,
            "unsupported_fills_count": unsupported_count,
            "avg_executions_per_active_day": round(n / max(1, active_days), 2),
            "active_trading_days": active_days,
            "avg_price_slippage_bps": round(sum(slippage_samples_bps) / len(slippage_samples_bps), 2)
            if slippage_samples_bps
            else None,
        },
        "pnl_curve": pnl_curve[-120:],
        "period_performance": period_perf[-60:],
        "instrument_breakdown": inst_list,
        "activity_by_day": [{"date": p["date"], "executions": p["executions"], "notional_usd": p["notional_usd"]} for p in period_perf[-30:]],
        "exceptional_fills": list(reversed(exceptional_candidates[-15:])),
        "recent_fills": recent_serialized,
    }
