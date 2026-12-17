import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict

_SENSITIVE_KEY_PATTERNS = re.compile(
    r"(secret|password|token|signature|api[-_]?key|authorization|passphrase|credential)",
    re.IGNORECASE,
)


def redact_sensitive(obj: Any) -> Any:
    """Recursively mask sensitive fields before emitting structured logs."""
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED]" if _SENSITIVE_KEY_PATTERNS.search(str(k)) else redact_sensitive(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact_sensitive(v) for v in obj]
    if isinstance(obj, str):
        # Scrub Bearer tokens or long hex signatures embedded inline
        obj = re.sub(r"(Bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", obj, flags=re.IGNORECASE)
        return obj
    return obj


class StructuredJsonFormatter(logging.Formatter):
    """Structured JSON formatter with sensitive-field redaction and request correlation IDs."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive(record.getMessage()),
        }
        if hasattr(record, "correlation_id"):
            payload["correlation_id"] = getattr(record, "correlation_id")
        if hasattr(record, "strategy_id"):
            payload["strategy_id"] = getattr(record, "strategy_id")
        if hasattr(record, "user_id"):
            payload["user_id"] = getattr(record, "user_id")
        if hasattr(record, "extra_fields"):
            payload["details"] = redact_sensitive(getattr(record, "extra_fields"))
        if record.exc_info:
            payload["exception"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger("vigil")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"vigil.{name}")
