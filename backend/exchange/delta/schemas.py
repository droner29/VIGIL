"""Typed schemas and structured error definitions for Delta Exchange API v2."""

from __future__ import annotations

from typing import Any, Dict, Literal, Optional
from pydantic import BaseModel, Field

DeltaEnv = Literal["india_testnet", "india_live"]
TriggerMethod = Literal["mark_price", "last_traded_price", "spot_price"]


class DeltaAPIError(Exception):
    """Sanitized, structured exception raised on Delta API failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        error_code: str = "delta_api_error",
        client_ip: Optional[str] = None,
        retry_after: Optional[int] = None,
        is_unknown_outcome: bool = False,
        raw_error: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.client_ip = client_ip
        self.retry_after = retry_after
        self.is_unknown_outcome = is_unknown_outcome
        self.raw_error = raw_error or {}


class BracketLegSpec(BaseModel):
    order_type: Literal["market_order", "limit_order"] = "market_order"
    stop_price: str
    limit_price: Optional[str] = None
    trail_amount: Optional[str] = None


class DeltaBracketCreateRequest(BaseModel):
    """Request schema matching Delta Exchange POST /v2/orders/bracket."""

    product_id: int = Field(gt=0)
    product_symbol: Optional[str] = None
    stop_loss_order: BracketLegSpec
    take_profit_order: BracketLegSpec
    bracket_stop_trigger_method: TriggerMethod = "mark_price"


class DeltaBracketUpdateRequest(BaseModel):
    """Request schema matching Delta Exchange PUT /v2/orders/bracket."""

    id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    stop_loss_order: Optional[BracketLegSpec] = None
    take_profit_order: Optional[BracketLegSpec] = None
    bracket_stop_trigger_method: TriggerMethod = "mark_price"

