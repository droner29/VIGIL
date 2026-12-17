"""Decimal-safe deterministic risk & bracket calculation engine for Adaptive Position Guard."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from math import sqrt
from typing import List, Literal, Optional

from backend.position_guard.validation import snap_to_tick, validate_bracket_levels


def compute_atr_and_vol_from_candles(candles: List[dict]) -> tuple[Decimal, Optional[Decimal]]:
    """Compute annualized realized volatility (%) and latest 14-period ATR from Delta OHLCV candles."""
    ordered = sorted(
        [c for c in candles if c.get("close") and float(c["close"]) > 0],
        key=lambda x: float(x.get("time") or 0),
    )
    if len(ordered) < 4:
        return Decimal("45.00"), None

    closes = [float(c["close"]) for c in ordered]
    rets = []
    for i in range(1, len(closes)):
        if closes[i - 1] > 0:
            rets.append((closes[i] - closes[i - 1]) / closes[i - 1])
    vol_pct = Decimal("45.00")
    if len(rets) >= 3:
        mean_r = sum(rets) / len(rets)
        var = sum((r - mean_r) ** 2 for r in rets) / max(1, len(rets) - 1)
        ann = max(10.0, min(250.0, sqrt(var) * sqrt(24 * 365) * 100.0))
        vol_pct = Decimal(str(round(ann, 2)))

    trs = []
    for i in range(1, len(ordered)):
        h = float(ordered[i].get("high") or ordered[i]["close"])
        l = float(ordered[i].get("low") or ordered[i]["close"])
        prev_c = closes[i - 1]
        tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
        if tr > 0:
            trs.append(tr)
    atr: Optional[Decimal] = None
    if trs:
        window = trs[-14:]
        atr = Decimal(str(round(sum(window) / len(window), 4)))
    return vol_pct, atr


@dataclass(frozen=True)
class RiskCalculationInput:
    symbol: str
    product_id: int
    direction: Literal["LONG", "SHORT"]
    size: Decimal
    entry_price: Decimal
    reference_price: Decimal
    contract_value: Decimal
    tick_size: Decimal
    accounting_mode: str = "LINEAR_FIFO"
    max_acceptable_loss_usd: Decimal = Decimal("250")
    volatility_pct: Decimal = Decimal("45.0")
    atr_value: Optional[Decimal] = None
    risk_preference: Literal["conservative", "balanced", "aggressive"] = "balanced"
    trigger_method: Literal["mark_price", "last_traded_price", "spot_price"] = "mark_price"
    stop_order_type: Literal["market_order", "limit_order"] = "market_order"
    take_profit_order_type: Literal["limit_order", "market_order"] = "limit_order"
    limit_slippage_bps: Decimal = Decimal("25")
    custom_stop_trigger: Optional[Decimal] = None
    custom_take_profit_trigger: Optional[Decimal] = None


@dataclass
class RiskCalculationOutput:
    symbol: str
    product_id: int
    direction: str
    size: Decimal
    entry_price: Decimal
    reference_price: Decimal
    tick_size: Decimal
    notional_exposure_usd: Decimal
    post_protection_planned_risk_usd: Decimal
    stop_trigger_price: Decimal
    stop_limit_price: Optional[Decimal]
    take_profit_trigger_price: Decimal
    take_profit_limit_price: Optional[Decimal]
    potential_loss_usd: Decimal
    potential_reward_usd: Decimal
    risk_reward_ratio: Decimal
    warnings: List[str] = field(default_factory=list)
    validation_errors: List[str] = field(default_factory=list)
    is_valid: bool = True


def _position_pnl_magnitude(
    mode: str,
    direction: str,
    size: Decimal,
    entry_price: Decimal,
    target_price: Decimal,
    contract_value: Decimal,
) -> Decimal:
    abs_sz = abs(size)
    if mode == "INVERSE_FIFO" and entry_price > 0 and target_price > 0:
        inv_diff = (
            (Decimal("1") / entry_price - Decimal("1") / target_price)
            if direction == "LONG"
            else (Decimal("1") / target_price - Decimal("1") / entry_price)
        )
        # Convert coin PnL into approximate USD at target_price
        return abs_sz * contract_value * inv_diff * target_price
    diff = (target_price - entry_price) if direction == "LONG" else (entry_price - target_price)
    return abs_sz * contract_value * diff


def calculate_protection_plan(inp: RiskCalculationInput) -> RiskCalculationOutput:
    abs_size = abs(inp.size)
    tick = inp.tick_size if inp.tick_size > 0 else Decimal("0.01")
    cv = inp.contract_value if inp.contract_value > 0 else Decimal("1")

    if inp.accounting_mode == "INVERSE_FIFO":
        notional = abs_size * cv
    else:
        notional = abs_size * inp.reference_price * cv
    notional = notional.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    pref_cfg = {
        "conservative": (Decimal("0.80"), Decimal("1.80")),
        "balanced": (Decimal("1.00"), Decimal("2.20")),
        "aggressive": (Decimal("1.25"), Decimal("2.60")),
    }[inp.risk_preference]
    stop_mult, rr_target = pref_cfg

    # Max loss implied stop distance per unit contract
    denom = abs_size * cv if abs_size > 0 and cv > 0 else Decimal("1")
    if inp.accounting_mode == "INVERSE_FIFO":
        pct_budget = min(Decimal("0.25"), (inp.max_acceptable_loss_usd / max(Decimal("1"), notional)))
        loss_dist = inp.reference_price * pct_budget
    else:
        loss_dist = inp.max_acceptable_loss_usd / denom

    # Daily sigma move from annualized realized vol
    daily_vol = (inp.volatility_pct / Decimal("100")) / Decimal("19.104973")
    vol_dist = inp.reference_price * max(Decimal("0.005"), daily_vol) * stop_mult
    if inp.atr_value and inp.atr_value > 0:
        atr_dist = inp.atr_value * Decimal("1.8") * stop_mult
        vol_dist = min(vol_dist, atr_dist) if vol_dist > 0 else atr_dist

    # Choose the tighter (safer) stop distance bounded by at least 2 ticks
    raw_dist = min(loss_dist, vol_dist) if loss_dist > 0 else vol_dist
    min_dist = tick * Decimal("4")
    if raw_dist < min_dist:
        raw_dist = min_dist

    if inp.custom_stop_trigger is not None:
        stop_trigger = snap_to_tick(inp.custom_stop_trigger, tick)
    else:
        raw_stop = (inp.reference_price - raw_dist) if inp.direction == "LONG" else (inp.reference_price + raw_dist)
        stop_trigger = snap_to_tick(max(tick, raw_stop), tick)

    risk_dist = abs(inp.reference_price - stop_trigger)
    if risk_dist < tick:
        risk_dist = min_dist

    if inp.custom_take_profit_trigger is not None:
        tp_trigger = snap_to_tick(inp.custom_take_profit_trigger, tick)
    else:
        reward_dist = risk_dist * rr_target
        raw_tp = (inp.reference_price + reward_dist) if inp.direction == "LONG" else max(tick, inp.reference_price - reward_dist)
        tp_trigger = snap_to_tick(max(tick, raw_tp), tick)

    # Distinct limit prices when stop_limit / limit order types are selected
    slip = inp.limit_slippage_bps / Decimal("10000")
    stop_limit: Optional[Decimal] = None
    if inp.stop_order_type == "limit_order":
        raw_sl_lim = stop_trigger * (Decimal("1") - slip) if inp.direction == "LONG" else stop_trigger * (Decimal("1") + slip)
        stop_limit = snap_to_tick(max(tick, raw_sl_lim), tick)

    tp_limit: Optional[Decimal] = None
    if inp.take_profit_order_type == "limit_order":
        tp_limit = tp_trigger

    sl_pnl = _position_pnl_magnitude(inp.accounting_mode, inp.direction, abs_size, inp.reference_price, stop_trigger, cv)
    tp_pnl = _position_pnl_magnitude(inp.accounting_mode, inp.direction, abs_size, inp.reference_price, tp_trigger, cv)

    est_loss = abs(sl_pnl).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    est_reward = max(Decimal("0"), tp_pnl).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    rr_ratio = (est_reward / est_loss).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if est_loss > 0 else Decimal("0.00")

    warnings: List[str] = [
        "Whole-position constraint: A Delta Exchange bracket closes 100% of the open contract position (only 1 active bracket allowed per contract).",
        "Execution disclosure: A stop trigger activates an order when crossed; market gaps, volatility, or book depth can still cause fill slippage worse than the trigger price.",
    ]
    if est_loss > inp.max_acceptable_loss_usd:
        warnings.append(
            f"Estimated loss at stop (${est_loss}) exceeds your max acceptable loss budget (${inp.max_acceptable_loss_usd}). Tighten stop trigger or reduce size."
        )
    if inp.stop_order_type == "limit_order":
        warnings.append(
            f"Stop-limit leg uses trigger {stop_trigger} and worst-fill limit {stop_limit}; fast gaps past {stop_limit} may leave the stop unfilled."
        )

    errors = validate_bracket_levels(
        direction=inp.direction,
        reference_price=inp.reference_price,
        stop_trigger=stop_trigger,
        take_profit_trigger=tp_trigger,
        tick_size=tick,
        stop_order_type=inp.stop_order_type,
        stop_limit=stop_limit,
    )

    return RiskCalculationOutput(
        symbol=inp.symbol,
        product_id=inp.product_id,
        direction=inp.direction,
        size=abs_size,
        entry_price=inp.entry_price,
        reference_price=inp.reference_price,
        tick_size=tick,
        notional_exposure_usd=notional,
        post_protection_planned_risk_usd=est_loss,
        stop_trigger_price=stop_trigger,
        stop_limit_price=stop_limit,
        take_profit_trigger_price=tp_trigger,
        take_profit_limit_price=tp_limit,
        potential_loss_usd=est_loss,
        potential_reward_usd=est_reward,
        risk_reward_ratio=rr_ratio,
        warnings=warnings,
        validation_errors=errors,
        is_valid=(len(errors) == 0),
    )

