"""Decimal-safe, product-specific FIFO fill & P&L accounting engine for Trade DNA."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Deque, Dict, List, Optional, Tuple


def to_decimal(value: object, default: str = "0") -> Decimal:
    if value is None or value == "":
        return Decimal(default)
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal(default)


def quantize_pnl(val: Decimal, places: int = 8) -> Decimal:
    exp = Decimal("10") ** (-places)
    return val.quantize(exp, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ProductSpec:
    product_id: int
    symbol: str
    contract_type: str
    contract_value: Decimal
    tick_size: Decimal
    settling_asset: str
    quoting_asset: str
    underlying_asset: str
    is_quanto: bool = False


@dataclass(frozen=True)
class FillAccountingInput:
    fill_id: str
    product_id: int
    symbol: str
    side: str  # "buy" | "sell"
    size: Decimal
    price: Decimal
    commission: Decimal
    executed_at_us: int
    exchange_pnl: Optional[Decimal] = None


@dataclass
class FillAccountingResult:
    fill_id: str
    accounting_mode: str  # LINEAR_FIFO | INVERSE_FIFO | UNSUPPORTED
    accounting_status: str  # VALIDATED | UNSUPPORTED
    notional_usd: Decimal
    reconstructed_gross_pnl: Optional[Decimal]
    net_pnl: Optional[Decimal]
    resulting_position_size: Decimal
    status_reason: Optional[str] = None


@dataclass
class _FifoLot:
    side: str  # "buy" | "sell"
    qty: Decimal
    entry_price: Decimal


SUPPORTED_CONTRACT_TYPES = {"perpetual_futures", "futures", "call_options", "put_options"}


def classify_accounting_mode(spec: Optional[ProductSpec]) -> Tuple[str, Optional[str]]:
    """Determine authoritative contract-specific accounting adapter."""
    if spec is None:
        return "UNSUPPORTED", "Missing product specification from Delta Exchange"
    if spec.is_quanto:
        return "UNSUPPORTED", f"Quanto settlement for {spec.symbol} is explicitly unsupported for authoritative P&L"
    if spec.contract_type not in SUPPORTED_CONTRACT_TYPES:
        return "UNSUPPORTED", f"Contract type '{spec.contract_type}' is unsupported"

    settling = (spec.settling_asset or "").upper()
    quoting = (spec.quoting_asset or "").upper()
    underlying = (spec.underlying_asset or "").upper()

    # Inverse coin-margined futures settle in the underlying asset while quoting fiat/stablecoin
    if settling and underlying and settling == underlying and quoting != settling:
        return "INVERSE_FIFO", None

    # Linear USD/USDT-settled futures, perpetuals, and options (standard on Delta India)
    if settling in ("USD", "USDT", "USDC", "INR") or quoting == settling:
        return "LINEAR_FIFO", None

    return "UNSUPPORTED", f"Unsupported settlement/quote currency pair ({settling}/{quoting})"


def _close_lot_pnl(
    mode: str,
    lot_side: str,
    closed_qty: Decimal,
    entry_price: Decimal,
    exit_price: Decimal,
    contract_value: Decimal,
) -> Decimal:
    if mode == "LINEAR_FIFO":
        diff = (exit_price - entry_price) if lot_side == "buy" else (entry_price - exit_price)
        return diff * closed_qty * contract_value
    if mode == "INVERSE_FIFO":
        if entry_price <= 0 or exit_price <= 0:
            return Decimal("0")
        inv_diff = (Decimal("1") / entry_price - Decimal("1") / exit_price) if lot_side == "buy" else (
            Decimal("1") / exit_price - Decimal("1") / entry_price
        )
        return closed_qty * contract_value * inv_diff
    return Decimal("0")


def reconstruct_fills_accounting(
    fills: List[FillAccountingInput],
    products_by_id: Dict[int, ProductSpec],
    products_by_symbol: Optional[Dict[str, ProductSpec]] = None,
) -> Dict[str, FillAccountingResult]:
    """Reconstruct authoritative FIFO P&L per fill across partials, scale-ins, exits, and reversals."""
    ordered = sorted(fills, key=lambda f: (f.executed_at_us, f.fill_id))
    lots_by_product: Dict[int, Deque[_FifoLot]] = {}
    net_qty_by_product: Dict[int, Decimal] = {}
    results: Dict[str, FillAccountingResult] = {}
    by_sym = products_by_symbol or {}

    for f in ordered:
        spec = products_by_id.get(f.product_id) or by_sym.get(f.symbol)
        mode, reason = classify_accounting_mode(spec)
        side = f.side.lower().strip()
        signed = f.size if side == "buy" else -f.size
        cv = spec.contract_value if spec else Decimal("1")

        # Notional calculation
        if mode == "INVERSE_FIFO":
            notional = (f.size * cv) if f.price > 0 else Decimal("0")
        else:
            notional = f.size * f.price * cv

        if mode == "UNSUPPORTED" or f.size <= 0 or f.price < 0:
            results[f.fill_id] = FillAccountingResult(
                fill_id=f.fill_id,
                accounting_mode="UNSUPPORTED",
                accounting_status="UNSUPPORTED",
                notional_usd=quantize_pnl(abs(notional), 4),
                reconstructed_gross_pnl=None,
                net_pnl=None,
                resulting_position_size=net_qty_by_product.get(f.product_id, Decimal("0")),
                status_reason=reason or "Invalid fill size or price",
            )
            continue

        q = lots_by_product.setdefault(f.product_id, deque())
        remaining = f.size
        gross_pnl = Decimal("0")

        # Match against opposite-direction open FIFO lots (handles partials, exits, and full reversals)
        while remaining > 0 and q and q[0].side != side:
            open_lot = q[0]
            matched = min(remaining, open_lot.qty)
            gross_pnl += _close_lot_pnl(mode, open_lot.side, matched, open_lot.entry_price, f.price, cv)
            open_lot.qty -= matched
            remaining -= matched
            if open_lot.qty <= 0:
                q.popleft()

        if remaining > 0:
            q.append(_FifoLot(side=side, qty=remaining, entry_price=f.price))

        new_pos = net_qty_by_product.get(f.product_id, Decimal("0")) + signed
        net_qty_by_product[f.product_id] = new_pos

        gross_q = quantize_pnl(gross_pnl, 8)
        net_q = quantize_pnl(gross_pnl - f.commission, 8)

        results[f.fill_id] = FillAccountingResult(
            fill_id=f.fill_id,
            accounting_mode=mode,
            accounting_status="VALIDATED",
            notional_usd=quantize_pnl(abs(notional), 4),
            reconstructed_gross_pnl=gross_q,
            net_pnl=net_q,
            resulting_position_size=new_pos,
            status_reason=None,
        )

    return results

