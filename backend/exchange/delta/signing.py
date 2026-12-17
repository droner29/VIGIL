"""Official Delta Exchange v2 HMAC-SHA256 canonical signing."""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any, Dict, Mapping, Optional
from urllib.parse import urlencode


def build_query_string(params: Optional[Mapping[str, Any]]) -> str:
    """Build deterministic URL query string matching exact HTTP request transmission."""
    if not params:
        return ""
    filtered = [(str(k), str(v)) for k, v in params.items() if v is not None and v != ""]
    if not filtered:
        return ""
    return f"?{urlencode(filtered)}"


def build_canonical_prehash(
    method: str,
    timestamp: str,
    path: str,
    query_string: str = "",
    body_str: str = "",
) -> str:
    """Exact prehash: METHOD + timestamp + path + query_string + body_string."""
    return f"{method.upper()}{timestamp}{path}{query_string}{body_str}"


def sign_delta_request(
    api_key: str,
    api_secret: str,
    method: str,
    path: str,
    params: Optional[Mapping[str, Any]] = None,
    body_str: str = "",
    timestamp: Optional[str] = None,
) -> tuple[Dict[str, str], str]:
    """Generate fresh Delta auth headers alongside canonical query string.

    Returns `(headers, query_string)`. Note: never log returned headers or signature.
    """
    ts = timestamp or str(int(time.time()))
    qs = build_query_string(params)
    prehash = build_canonical_prehash(method, ts, path, qs, body_str)
    signature = hmac.new(api_secret.encode("utf-8"), prehash.encode("utf-8"), hashlib.sha256).hexdigest()
    headers = {
        "api-key": api_key,
        "timestamp": ts,
        "signature": signature,
        "User-Agent": "vigil-delta-platform/2.0",
        "Content-Type": "application/json",
    }
    return headers, qs

