import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List, Set

from fastapi import WebSocket


EVENT_TYPES = {
    "MARKET_BAR_RECEIVED",
    "MARKET_BAR_VALIDATED",
    "MARKET_FEATURES_UPDATED",
    "REGIME_CHANGED",
    "TRADE_CLOSED",
    "STRATEGY_DECAY_DETECTED",
    "HEALTH_GRADE_CHANGED",
    "POLICY_EVALUATED",
    "ACTION_REQUESTED",
    "ACTION_APPROVED",
    "ACTION_REJECTED",
    "ACTION_EXECUTED",
    "INCIDENT_CREATED",
    "AUTOPSY_GENERATED",
    "DATA_STALE",
    "DATA_UNAVAILABLE",
}


class InternalEventBus:
    """In-process event bus & WebSocket connection broadcaster."""

    def __init__(self) -> None:
        self.connections: Set[WebSocket] = set()
        self.recent_events: List[Dict[str, Any]] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    def publish_sync(self, event_type: str, strategy_id: str | None = None, payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
        event = {
            "event_type": event_type,
            "strategy_id": strategy_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload or {},
        }
        self.recent_events.append(event)
        if len(self.recent_events) > 200:
            self.recent_events = self.recent_events[-200:]

        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.broadcast(event))
        except RuntimeError:
            pass
        return event

    async def broadcast(self, event: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws in list(self.connections):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.connections.discard(ws)


event_bus = InternalEventBus()

