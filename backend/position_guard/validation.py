"""Decimal tick-size snapping and order direction validation for Position Guard."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional


def snap_to_tick(price: Decimal, tick_size: Decimal) -> Decimal:
    tick = tick_size if tick_size > 0 else Decimal("0.01")
    steps = (price / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    snapped = (steps * tick).normalize()
    # Avoid scientific notation (e.g. Decimal('1E+2'))
    return Decimal(format(snapped, "f"))


def is_tick_aligned(price: Decimal, tick_size: Decimal) -> bool:
    if tick_size <= 0:
        return True
    rem = price % tick_size
    return rem == Decimal("0")


def validate_bracket_levels(
    *,
    direction: str,
    reference_price: Decimal,
    stop_trigger: Decimal,
    take_profit_trigger: Decimal,
    tick_size: Decimal,
    stop_order_type: str = "market_order",
    stop_limit: Optional[Decimal] = None,
) -> List[str]:
    errors: List[str] = []
    if reference_price <= 0:
        errors.append("Current market reference price must be strictly positive.")
    if stop_trigger <= 0 or take_profit_trigger <= 0:
        errors.append("Stop trigger and take-profit trigger prices must be positive.")
    if not is_tick_aligned(stop_trigger, tick_size):
        errors.append(f"Stop trigger {stop_trigger} is not aligned to product tick size {tick_size}.")
    if not is_tick_aligned(take_profit_trigger, tick_size):
        errors.append(f"Take-profit trigger {take_profit_trigger} is not aligned to product tick size {tick_size}.")

    dir_u = direction.upper()
    if dir_u == "LONG":
        if stop_trigger >= reference_price:
            errors.append(f"For a LONG position, stop trigger ({stop_trigger}) must sit BELOW current price ({reference_price}).")
        if take_profit_trigger <= reference_price:
            errors.append(f"For a LONG position, take-profit trigger ({take_profit_trigger}) must sit ABOVE current price ({reference_price}).")
        if stop_order_type == "limit_order" and stop_limit is not None:
            if stop_limit > stop_trigger:
                errors.append("For a LONG stop-limit exit, limit price should be at or below stop trigger.")
            if not is_tick_aligned(stop_limit, tick_size):
                errors.append(f"Stop limit price {stop_limit} is not aligned to tick size {tick_size}.")
    elif dir_u == "SHORT":
        if stop_trigger <= reference_price:
            errors.append(f"For a SHORT position, stop trigger ({stop_trigger}) must sit ABOVE current price ({reference_price}).")
        if take_profit_trigger >= reference_price:
            errors.append(f"For a SHORT position, take-profit trigger ({take_profit_trigger}) must sit BELOW current price ({reference_price}).")
        if stop_order_type == "limit_order" and stop_limit is not None:
            if stop_limit < stop_trigger:
                errors.append("For a SHORT stop-limit exit, limit price should be at or above stop trigger.")
            if not is_tick_aligned(stop_limit, tick_size):
                errors.append(f"Stop limit price {stop_limit} is not aligned to tick size {tick_size}.")
    else:
        errors.append(f"Unsupported position direction '{direction}'.")

    return errors

