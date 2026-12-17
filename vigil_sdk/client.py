"""Lightweight Python telemetry & pre-trade gate SDK for integrating external bots with VIGIL."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx


class VigilTelemetryClient:
    """Zero-source-upload REST SDK for sending execution/heartbeat telemetry and checking VIGIL order gates."""

    def __init__(
        self,
        base_url: str,
        api_token: str,
        strategy_id: str,
        strategy_version: str = "1.0.0",
        timeout: float = 5.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_token = api_token
        self.strategy_id = strategy_id
        self.strategy_version = strategy_version
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "User-Agent": "vigil-python-sdk/1.0",
        }

    def emit_events(self, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        payload = {"strategy_id": self.strategy_id, "events": events}
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(f"{self.base_url}/api/v1/telemetry/events", json=payload, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    def emit_fill(
        self,
        *,
        instrument: str,
        order_id: str,
        fill_id: str,
        side: str,
        requested_quantity: float,
        filled_quantity: float,
        execution_price: float,
        trade_return: Optional[float] = None,
        strategy_pnl: Optional[float] = None,
        fees: float = 0.0,
        slippage: float = 0.0,
        latency_ms: float = 0.0,
        client_order_id: str = "",
        event_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self.emit_events(
            [
                {
                    "event_id": event_id or f"fill-{fill_id}-{uuid.uuid4().hex[:6]}",
                    "strategy_version": self.strategy_version,
                    "event_type": "FILL",
                    "instrument": instrument,
                    "order_id": order_id,
                    "client_order_id": client_order_id,
                    "fill_id": fill_id,
                    "side": side,
                    "requested_quantity": requested_quantity,
                    "filled_quantity": filled_quantity,
                    "execution_price": execution_price,
                    "trade_return": trade_return,
                    "strategy_pnl": strategy_pnl,
                    "fees": fees,
                    "slippage": slippage,
                    "execution_latency_ms": latency_ms,
                    "event_timestamp": datetime.now(timezone.utc).isoformat(),
                }
            ]
        )

    def emit_heartbeat(self, instrument: str, running_status: str = "RUNNING") -> Dict[str, Any]:
        return self.emit_events(
            [
                {
                    "event_id": f"hb-{uuid.uuid4().hex[:12]}",
                    "strategy_version": self.strategy_version,
                    "event_type": "HEARTBEAT",
                    "instrument": instrument,
                    "strategy_running_status": running_status,
                    "event_timestamp": datetime.now(timezone.utc).isoformat(),
                }
            ]
        )

    def check_order_intent(
        self,
        *,
        instrument: str,
        proposed_exposure_ratio: float = 1.0,
        order_intent: str = "NEW_ENTRY",
    ) -> Dict[str, Any]:
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                f"{self.base_url}/api/v1/policy/check-intent",
                json={
                    "strategy_id": self.strategy_id,
                    "instrument": instrument,
                    "proposed_exposure_ratio": proposed_exposure_ratio,
                    "order_intent": order_intent,
                },
                headers=self._headers(),
            )
            resp.raise_for_status()
            return resp.json()

