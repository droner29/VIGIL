"""Canonical Parameter Registry & Deterministic Configuration Validator for VIGIL Strategy Tuner."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class ParameterSpec:
    key: str
    category: str  # position_risk | loss_protection | leverage_controls | execution_controls | volatility_aware
    label: str
    description: str
    value_type: str  # float | int | bool
    min_value: float
    max_value: float
    default_value: Any
    unit: str
    step: float
    requires_special_approval: bool = False
    tighter_direction: str = "lower"  # lower | higher | bool_true


PARAMETER_REGISTRY: Dict[str, ParameterSpec] = {
    # Position Risk
    "max_position_qty": ParameterSpec(
        key="max_position_qty",
        category="position_risk",
        label="Max Position Quantity",
        description="Maximum open contract or lot size allowed for this strategy at any point.",
        value_type="float",
        min_value=1.0,
        max_value=10000.0,
        default_value=50.0,
        unit="contracts",
        step=1.0,
        requires_special_approval=True,
        tighter_direction="lower",
    ),
    "max_position_notional": ParameterSpec(
        key="max_position_notional",
        category="position_risk",
        label="Max Position Notional",
        description="Maximum gross notional value permitted in a single open strategy position.",
        value_type="float",
        min_value=100.0,
        max_value=50000000.0,
        default_value=250000.0,
        unit="notional",
        step=1000.0,
        requires_special_approval=True,
        tighter_direction="lower",
    ),
    "max_risk_per_trade_pct": ParameterSpec(
        key="max_risk_per_trade_pct",
        category="position_risk",
        label="Max Risk Per Position",
        description="Maximum capital percentage risked on any individual strategy trade.",
        value_type="float",
        min_value=0.1,
        max_value=10.0,
        default_value=1.5,
        unit="%",
        step=0.1,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
    "max_instrument_exposure": ParameterSpec(
        key="max_instrument_exposure",
        category="position_risk",
        label="Max Instrument Exposure",
        description="Maximum gross exposure multiplier allocated to the target instrument.",
        value_type="float",
        min_value=0.1,
        max_value=5.0,
        default_value=1.0,
        unit="x",
        step=0.05,
        requires_special_approval=True,
        tighter_direction="lower",
    ),
    "max_portfolio_exposure": ParameterSpec(
        key="max_portfolio_exposure",
        category="position_risk",
        label="Max Portfolio Exposure",
        description="Aggregate strategy exposure ceiling relative to strategy capital budget.",
        value_type="float",
        min_value=0.1,
        max_value=5.0,
        default_value=1.2,
        unit="x",
        step=0.05,
        requires_special_approval=True,
        tighter_direction="lower",
    ),
    # Loss Protection
    "max_daily_loss_pct": ParameterSpec(
        key="max_daily_loss_pct",
        category="loss_protection",
        label="Max Daily Loss",
        description="Daily loss budget after which the strategy halts new entries until reset.",
        value_type="float",
        min_value=0.25,
        max_value=25.0,
        default_value=3.0,
        unit="%",
        step=0.25,
        requires_special_approval=True,
        tighter_direction="lower",
    ),
    "max_weekly_loss_pct": ParameterSpec(
        key="max_weekly_loss_pct",
        category="loss_protection",
        label="Max Weekly Loss",
        description="Rolling 7-day loss ceiling for strategy risk budgeting.",
        value_type="float",
        min_value=0.5,
        max_value=50.0,
        default_value=6.0,
        unit="%",
        step=0.5,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
    "max_drawdown_pct": ParameterSpec(
        key="max_drawdown_pct",
        category="loss_protection",
        label="Max Strategy Drawdown",
        description="Hard peak-to-trough drawdown limit triggering Grade E hard-limit protection.",
        value_type="float",
        min_value=0.5,
        max_value=60.0,
        default_value=8.0,
        unit="%",
        step=0.5,
        requires_special_approval=True,
        tighter_direction="lower",
    ),
    "max_consecutive_losses": ParameterSpec(
        key="max_consecutive_losses",
        category="loss_protection",
        label="Max Consecutive Losses",
        description="Consecutive losing trades before triggering a deterministic cooldown pause.",
        value_type="int",
        min_value=1,
        max_value=20,
        default_value=4,
        unit="trades",
        step=1,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
    "pause_threshold_health": ParameterSpec(
        key="pause_threshold_health",
        category="loss_protection",
        label="Pause Threshold Health Score",
        description="Minimum VIGIL health score below which strategy risk policy enforces pause/size-down.",
        value_type="float",
        min_value=20.0,
        max_value=80.0,
        default_value=45.0,
        unit="score",
        step=5.0,
        requires_special_approval=False,
        tighter_direction="higher",
    ),
    "recovery_cooldown_minutes": ParameterSpec(
        key="recovery_cooldown_minutes",
        category="loss_protection",
        label="Recovery Cooldown",
        description="Mandatory cooldown interval after a loss streak or policy intervention.",
        value_type="int",
        min_value=0,
        max_value=1440,
        default_value=30,
        unit="min",
        step=5,
        requires_special_approval=False,
        tighter_direction="higher",
    ),
    # Leverage Controls
    "max_leverage": ParameterSpec(
        key="max_leverage",
        category="leverage_controls",
        label="Max Leverage",
        description="Maximum permitted effective leverage for strategy positions.",
        value_type="float",
        min_value=1.0,
        max_value=25.0,
        default_value=5.0,
        unit="x",
        step=0.5,
        requires_special_approval=True,
        tighter_direction="lower",
    ),
    "volatility_exposure_scale": ParameterSpec(
        key="volatility_exposure_scale",
        category="volatility_aware",
        label="Volatility Exposure Scale",
        description="Exposure multiplier applied automatically when Regime Radar signals high volatility.",
        value_type="float",
        min_value=0.1,
        max_value=1.0,
        default_value=0.75,
        unit="x",
        step=0.05,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
    # Execution Controls
    "max_order_qty": ParameterSpec(
        key="max_order_qty",
        category="execution_controls",
        label="Max Order Quantity",
        description="Maximum slice size per individual order to limit market impact and slippage.",
        value_type="float",
        min_value=1.0,
        max_value=5000.0,
        default_value=25.0,
        unit="contracts",
        step=1.0,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
    "max_slippage_bps": ParameterSpec(
        key="max_slippage_bps",
        category="execution_controls",
        label="Max Slippage Tolerance",
        description="Maximum execution slippage threshold before order throttling/blocking.",
        value_type="float",
        min_value=1.0,
        max_value=150.0,
        default_value=18.0,
        unit="bps",
        step=1.0,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
    "min_liquidity_volume": ParameterSpec(
        key="min_liquidity_volume",
        category="execution_controls",
        label="Min Bar Liquidity",
        description="Minimum market bar volume required before submitting strategy entries.",
        value_type="float",
        min_value=100.0,
        max_value=1000000.0,
        default_value=5000.0,
        unit="units",
        step=500.0,
        requires_special_approval=False,
        tighter_direction="higher",
    ),
    "max_bid_ask_spread_bps": ParameterSpec(
        key="max_bid_ask_spread_bps",
        category="execution_controls",
        label="Max Bid-Ask Spread",
        description="Maximum orderbook spread tolerated before blocking passive/market fills.",
        value_type="float",
        min_value=1.0,
        max_value=200.0,
        default_value=25.0,
        unit="bps",
        step=1.0,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
    "max_order_retries": ParameterSpec(
        key="max_order_retries",
        category="execution_controls",
        label="Max Order Retries",
        description="Maximum retry attempts allowed for transient execution failures.",
        value_type="int",
        min_value=0,
        max_value=5,
        default_value=2,
        unit="retries",
        step=1,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
    "duplicate_order_guard": ParameterSpec(
        key="duplicate_order_guard",
        category="execution_controls",
        label="Duplicate Order Protection",
        description="Enforce deterministic idempotency keys preventing duplicate order submissions.",
        value_type="bool",
        min_value=0.0,
        max_value=1.0,
        default_value=True,
        unit="flag",
        step=1.0,
        requires_special_approval=False,
        tighter_direction="bool_true",
    ),
    "max_concurrent_positions": ParameterSpec(
        key="max_concurrent_positions",
        category="position_risk",
        label="Max Concurrent Positions",
        description="Maximum simultaneously open strategy legs or trades.",
        value_type="int",
        min_value=1,
        max_value=25,
        default_value=4,
        unit="positions",
        step=1,
        requires_special_approval=False,
        tighter_direction="lower",
    ),
}

DEFAULT_SUPPORTED_PARAMETERS: List[str] = [
    "max_position_qty",
    "max_position_notional",
    "max_risk_per_trade_pct",
    "max_instrument_exposure",
    "max_portfolio_exposure",
    "max_daily_loss_pct",
    "max_drawdown_pct",
    "max_consecutive_losses",
    "pause_threshold_health",
    "recovery_cooldown_minutes",
    "max_leverage",
    "volatility_exposure_scale",
    "max_order_qty",
    "max_slippage_bps",
    "max_order_retries",
    "duplicate_order_guard",
    "max_concurrent_positions",
]

# Crypto instruments can use fractional or higher contract counts and distinct leverage ceilings
INSTRUMENT_CONSTRAINTS: Dict[str, Dict[str, Tuple[float, float]]] = {
    "BTCUSD": {"max_leverage": (1.0, 20.0), "max_position_qty": (1.0, 5000.0)},
    "ETHUSD": {"max_leverage": (1.0, 20.0), "max_position_qty": (1.0, 5000.0)},
    "NIFTY 50": {"max_leverage": (1.0, 10.0), "max_position_qty": (1.0, 2500.0)},
    "BANK NIFTY": {"max_leverage": (1.0, 10.0), "max_position_qty": (1.0, 2500.0)},
}


def get_registry_catalog() -> List[Dict[str, Any]]:
    """Return serializable metadata for every registered risk configuration parameter."""
    return [
        {
            "key": spec.key,
            "category": spec.category,
            "label": spec.label,
            "description": spec.description,
            "value_type": spec.value_type,
            "min_value": spec.min_value,
            "max_value": spec.max_value,
            "default_value": spec.default_value,
            "unit": spec.unit,
            "step": spec.step,
            "requires_special_approval": spec.requires_special_approval,
        }
        for spec in PARAMETER_REGISTRY.values()
    ]


def build_default_config(strategy_risk_config: Optional[Dict[str, Any]] = None, supported_params: Optional[List[str]] = None) -> Dict[str, Any]:
    """Build normalized strategy configuration seeded from Strategy.risk_config_json + supported defaults."""
    rc = strategy_risk_config or {}
    supported = supported_params if supported_params is not None else list(DEFAULT_SUPPORTED_PARAMETERS)
    cfg: Dict[str, Any] = {}
    for key in supported:
        if key not in PARAMETER_REGISTRY:
            continue
        spec = PARAMETER_REGISTRY[key]
        if key == "max_drawdown_pct" and "max_drawdown_pct" in rc:
            cfg[key] = float(rc["max_drawdown_pct"])
        elif key == "max_instrument_exposure" and "max_position_exposure" in rc:
            cfg[key] = float(rc["max_position_exposure"])
        elif key == "recovery_cooldown_minutes" and "alert_cooldown_minutes" in rc:
            cfg[key] = int(rc["alert_cooldown_minutes"])
        else:
            cfg[key] = spec.default_value
    return cfg


def validate_proposed_configuration(
    proposed: Dict[str, Any],
    *,
    supported_parameters: List[str],
    instrument: str,
    environment: str = "PAPER",
    strategy_status: str = "ACTIVE",
    hard_limits: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """
    Validate candidate configuration strictly against parameter types, bounds,
    supported adapter schema, instrument constraints, environment limits, and invariants.
    Returns (is_valid, errors, normalized_config). Never permits partial application.
    """
    errors: List[str] = []
    normalized: Dict[str, Any] = {}

    if not proposed:
        return False, ["Proposed configuration cannot be empty."], {}

    supported_set = set(supported_parameters)
    unknown_or_unsupported = [k for k in proposed.keys() if k not in PARAMETER_REGISTRY or k not in supported_set]
    if unknown_or_unsupported:
        errors.append(
            f"Unsupported or unregistered parameters rejected: {', '.join(sorted(unknown_or_unsupported))}."
        )

    inst_bounds = INSTRUMENT_CONSTRAINTS.get(instrument.upper(), {})

    for key, val in proposed.items():
        if key not in PARAMETER_REGISTRY:
            continue
        if key not in supported_set:
            continue
        spec = PARAMETER_REGISTRY[key]

        if spec.value_type == "bool":
            if not isinstance(val, bool):
                errors.append(f"Parameter '{key}' requires a boolean value.")
                continue
            if environment.upper() == "LIVE" and key == "duplicate_order_guard" and val is False:
                errors.append("LIVE environment requires duplicate_order_guard to remain enabled.")
                continue
            normalized[key] = val
            continue

        if isinstance(val, bool) or not isinstance(val, (int, float)):
            errors.append(f"Parameter '{key}' requires a numeric ({spec.value_type}) value.")
            continue

        num_val = int(val) if spec.value_type == "int" else round(float(val), 4)
        if spec.value_type == "int" and float(val) != int(val):
            errors.append(f"Parameter '{key}' must be an integer without fractional part.")
            continue

        if num_val < spec.min_value or num_val > spec.max_value:
            errors.append(
                f"Parameter '{key}' value {num_val} outside permitted range [{spec.min_value}, {spec.max_value}]."
            )
            continue

        if key in inst_bounds:
            imin, imax = inst_bounds[key]
            if num_val < imin or num_val > imax:
                errors.append(
                    f"Parameter '{key}' value {num_val} violates instrument '{instrument}' limit [{imin}, {imax}]."
                )
                continue

        if environment.upper() == "LIVE":
            if key == "max_leverage" and num_val > 10.0:
                errors.append("LIVE environment caps max_leverage at 10.0x without institutional override.")
                continue
            if key == "duplicate_order_guard" and num_val is False:
                errors.append("LIVE environment requires duplicate_order_guard to remain enabled.")
                continue

        normalized[key] = num_val

    # Check user-defined hard limit ceilings if configured
    if hard_limits:
        for h_key, ceiling in hard_limits.items():
            if h_key in normalized and isinstance(normalized[h_key], (int, float)) and isinstance(ceiling, (int, float)):
                if float(normalized[h_key]) > float(ceiling):
                    errors.append(
                        f"Parameter '{h_key}' ({normalized[h_key]}) exceeds user hard ceiling ({ceiling})."
                    )

    # Cross-field risk invariants
    if "max_order_qty" in normalized and "max_position_qty" in normalized:
        if normalized["max_order_qty"] > normalized["max_position_qty"]:
            errors.append("max_order_qty cannot exceed max_position_qty.")

    if "max_daily_loss_pct" in normalized and "max_drawdown_pct" in normalized:
        if normalized["max_daily_loss_pct"] > normalized["max_drawdown_pct"]:
            errors.append("max_daily_loss_pct cannot exceed max_drawdown_pct.")

    if "max_weekly_loss_pct" in normalized and "max_drawdown_pct" in normalized:
        if normalized["max_weekly_loss_pct"] > normalized["max_drawdown_pct"] * 1.5:
            errors.append("max_weekly_loss_pct cannot exceed 1.5x max_drawdown_pct.")

    if "max_instrument_exposure" in normalized and "max_portfolio_exposure" in normalized:
        if normalized["max_instrument_exposure"] > normalized["max_portfolio_exposure"]:
            errors.append("max_instrument_exposure cannot exceed max_portfolio_exposure.")

    if strategy_status.upper() == "ARCHIVED":
        errors.append("Cannot modify configuration of an ARCHIVED strategy.")

    return len(errors) == 0, errors, (normalized if len(errors) == 0 else {})

