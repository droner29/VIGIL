from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from backend.config.settings import get_settings
from backend.database.models import Strategy


def check_feed_status(
    strategy: Strategy,
    latest_bar_ts: Optional[datetime],
    reference_now: Optional[datetime] = None,
    historical_mode_allowed: bool = True,
) -> Dict[str, str | bool | None]:
    """
    Evaluate feed heartbeat and staleness.
    Monitoring failure or missing feed must produce an explicit degraded state,
    never a healthy score.
    """
    settings = get_settings()
    now = reference_now or datetime.now(timezone.utc)

    if latest_bar_ts is None and strategy.last_heartbeat_at is None:
        return {
            "data_status": "DATA_UNAVAILABLE",
            "reason": "No market bars or heartbeat received for strategy.",
            "is_degraded": True,
        }

    # Historical CSV/synthetic strategies with ingested bars operate on historical timeline unless explicitly marked stale
    if historical_mode_allowed and strategy.data_provider in ("CSV_HISTORICAL", "SYNTHETIC_NSE"):
        if strategy.last_heartbeat_at is None and latest_bar_ts is None:
            return {"data_status": "DATA_UNAVAILABLE", "reason": "No historical dataset loaded.", "is_degraded": True}
        return {"data_status": "OK", "reason": "Historical dataset active.", "is_degraded": False}

    last_seen = strategy.last_heartbeat_at or latest_bar_ts
    if last_seen is None:
        return {"data_status": "DATA_UNAVAILABLE", "reason": "Heartbeat missing.", "is_degraded": True}

    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)

    if now - last_seen > timedelta(minutes=settings.stale_feed_minutes):
        return {
            "data_status": "DATA_STALE",
            "reason": f"Last heartbeat was {(now - last_seen).total_seconds() / 60:.1f} minutes ago.",
            "is_degraded": True,
        }
    return {"data_status": "OK", "reason": "Live heartbeat nominal.", "is_degraded": False}

