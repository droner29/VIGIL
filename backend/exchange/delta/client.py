"""Hardened Delta Exchange API v2 HTTP client with rate-limit backoff & IPv4 transport."""

from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from backend.config.logging import get_logger
from backend.exchange.delta.schemas import (
    DeltaAPIError,
    DeltaBracketCreateRequest,
    DeltaBracketUpdateRequest,
    DeltaEnv,
)
from backend.exchange.delta.signing import build_query_string, sign_delta_request

logger = get_logger("delta_client")

DELTA_ENV_URLS: Dict[str, str] = {
    "india_testnet": "https://cdn-ind.testnet.deltaex.org",
    "india_live": "https://api.india.delta.exchange",
}

# Cache expires quickly to prevent stale market snapshots
_PRODUCT_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_TICKER_CACHE: Dict[str, Tuple[float, Any]] = {}


def _make_client(timeout: float, force_ipv4: bool = True) -> httpx.Client:
    if force_ipv4:
        try:
            return httpx.Client(transport=httpx.HTTPTransport(local_address="0.0.0.0"), timeout=timeout)
        except Exception:
            pass
    return httpx.Client(timeout=timeout)


class DeltaExchangeClient:
    """Server-side Delta Exchange v2 REST adapter (zero credentials leaked or queued)."""

    def __init__(
        self,
        delta_env: DeltaEnv = "india_testnet",
        api_key: str = "",
        api_secret: str = "",
        timeout_seconds: float = 12.0,
        client_factory: Optional[Callable[[float, bool], httpx.Client]] = None,
    ) -> None:
        if delta_env not in DELTA_ENV_URLS:
            raise ValueError(f"Unsupported Delta environment: {delta_env}")
        self.delta_env = delta_env
        self.base_url = DELTA_ENV_URLS[delta_env]
        self.api_key = api_key
        self.api_secret = api_secret
        self.timeout_seconds = timeout_seconds
        self._client_factory = client_factory or _make_client

    def _parse_error_payload(self, resp: httpx.Response) -> DeltaAPIError:
        retry_hdr = resp.headers.get("X-RATE-LIMIT-RESET") or resp.headers.get("Retry-After")
        retry_after: Optional[int] = None
        if retry_hdr:
            try:
                raw_r = float(retry_hdr)
                # Delta X-RATE-LIMIT-RESET may be epoch or delta seconds
                if raw_r > 1_000_000_000:
                    retry_after = max(1, int(raw_r - time.time()))
                else:
                    retry_after = max(1, int(raw_r))
            except ValueError:
                retry_after = None

        try:
            data = resp.json()
        except Exception:
            return DeltaAPIError(
                f"Delta Exchange returned HTTP {resp.status_code}",
                status_code=502 if resp.status_code >= 500 else resp.status_code,
                error_code="invalid_json",
                retry_after=retry_after,
            )

        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            code = str(err.get("code") or "delta_api_error")
            ctx = err.get("context") if isinstance(err.get("context"), dict) else {}
            if code == "ip_not_whitelisted_for_api_key":
                ip = str(ctx.get("client_ip") or "unknown")
                return DeltaAPIError(
                    f"Server outbound IP {ip} is not whitelisted for this Delta API key. Add {ip} in Delta AlgoHub.",
                    status_code=401,
                    error_code=code,
                    client_ip=ip,
                    raw_error={"code": code, "client_ip": ip},
                )
            if code in ("invalid_api_key", "SignatureExpired", "bad_signature", "unauthorized"):
                return DeltaAPIError(
                    f"Delta authentication failed ({code}). Verify API key, secret, environment, and permissions.",
                    status_code=401,
                    error_code=code,
                    raw_error={"code": code},
                )
            return DeltaAPIError(
                f"Delta API rejected request ({code}): {err.get('message') or data}",
                status_code=400 if resp.status_code < 500 else 502,
                error_code=code,
                retry_after=retry_after,
                raw_error={"code": code, "context": ctx},
            )
        return DeltaAPIError(
            f"Delta API error ({resp.status_code})",
            status_code=resp.status_code if resp.status_code < 500 else 502,
            retry_after=retry_after,
        )

    def public_get(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        max_retries: int = 2,
    ) -> Any:
        qs = build_query_string(params)
        url = f"{self.base_url}{path}{qs}"
        last_exc: Optional[Exception] = None
        for attempt in range(max_retries + 1):
            try:
                with self._client_factory(self.timeout_seconds, False) as client:
                    resp = client.get(url, headers={"User-Agent": "vigil-delta-platform/2.0"})
                if resp.status_code == 429:
                    err = self._parse_error_payload(resp)
                    if attempt < max_retries and (err.retry_after or 1) <= 5:
                        time.sleep(float(err.retry_after or 1))
                        continue
                    err.status_code = 429
                    raise err
                if resp.status_code >= 400:
                    raise self._parse_error_payload(resp)
                data = resp.json()
                return data.get("result")
            except DeltaAPIError:
                raise
            except (httpx.TimeoutException, httpx.HTTPError) as exc:
                last_exc = exc
                if attempt < max_retries:
                    time.sleep(0.4 * (2**attempt))
                    continue
                raise DeltaAPIError(
                    f"Delta public API unreachable ({path}): {exc}",
                    status_code=502,
                    error_code="network_error",
                ) from last_exc
        raise DeltaAPIError("Delta public request failed", status_code=502)

    def private_request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        retry_on_get_429: bool = True,
    ) -> Dict[str, Any]:
        if not self.api_key or not self.api_secret:
            raise DeltaAPIError("Delta API credentials are not configured.", status_code=401, error_code="missing_credentials")

        is_safe_get = method.upper() == "GET"
        body_str = json.dumps(body, separators=(",", ":")) if body is not None else ""
        max_attempts = 3 if is_safe_get else 1

        for attempt in range(max_attempts):
            headers, qs = sign_delta_request(
                api_key=self.api_key,
                api_secret=self.api_secret,
                method=method,
                path=path,
                params=params,
                body_str=body_str,
            )
            url = f"{self.base_url}{path}{qs}"
            try:
                with self._client_factory(self.timeout_seconds, True) as client:
                    resp = client.request(
                        method=method.upper(),
                        url=url,
                        content=body_str if body is not None else None,
                        headers=headers,
                    )
                if resp.status_code == 429:
                    err = self._parse_error_payload(resp)
                    wait_s = min(10, err.retry_after or (2**attempt))
                    if is_safe_get and retry_on_get_429 and attempt < max_attempts - 1:
                        logger.warning("Delta 429 rate limit hit on GET %s; backing off %ss", path, wait_s)
                        time.sleep(wait_s)
                        continue
                    err.status_code = 429
                    raise err
                if resp.status_code >= 400:
                    raise self._parse_error_payload(resp)
                data = resp.json()
                if isinstance(data, dict) and data.get("success") is False:
                    raise self._parse_error_payload(resp)
                return data if isinstance(data, dict) else {"success": True, "result": data}
            except DeltaAPIError:
                raise
            except httpx.TimeoutException as exc:
                # Never retry mutating requests automatically on timeout — outcome is unknown!
                if not is_safe_get:
                    raise DeltaAPIError(
                        f"Timed out awaiting Delta response for {method.upper()} {path}. Reconciliation required before retrying.",
                        status_code=504,
                        error_code="unknown_order_outcome_timeout",
                        is_unknown_outcome=True,
                    ) from exc
                if attempt < max_attempts - 1:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise DeltaAPIError(
                    f"Delta GET request timed out on {path}: {exc}",
                    status_code=504,
                    error_code="timeout",
                ) from exc
            except httpx.HTTPError as exc:
                if not is_safe_get:
                    raise DeltaAPIError(
                        f"Network interruption during {method.upper()} {path}. Verify exchange state before retrying.",
                        status_code=502,
                        error_code="unknown_order_outcome_network",
                        is_unknown_outcome=True,
                    ) from exc
                if attempt < max_attempts - 1:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise DeltaAPIError(
                    f"Delta private API transport failed: {exc}",
                    status_code=502,
                    error_code="transport_error",
                ) from exc
        raise DeltaAPIError("Delta request failed", status_code=502)

    # ----- High-level documented endpoints -----

    def list_products(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        cache_key = f"products:{self.delta_env}"
        cached = _PRODUCT_CACHE.get(cache_key)
        if not force_refresh and cached and (time.monotonic() - cached[0]) < 300.0:
            return cached[1]
        res = self.public_get(
            "/v2/products",
            params={
                "contract_types": "perpetual_futures,futures,call_options,put_options",
                "states": "live",
            },
        )
        products = res if isinstance(res, list) else []
        _PRODUCT_CACHE[cache_key] = (time.monotonic(), products)
        return products

    def get_ticker(self, symbol: str) -> Dict[str, Any]:
        key = f"ticker:{self.delta_env}:{symbol}"
        res = self.public_get(f"/v2/tickers/{symbol}")
        if not isinstance(res, dict):
            raise DeltaAPIError(f"Instrument '{symbol}' ticker unavailable on {self.delta_env}.", status_code=404)
        _TICKER_CACHE[key] = (time.monotonic(), res)
        return res

    def list_tickers(self, underlying: str = "BTC") -> List[Dict[str, Any]]:
        res = self.public_get(
            "/v2/tickers",
            params={
                "contract_types": "perpetual_futures,futures,call_options,put_options",
                "underlying_asset_symbols": underlying.upper(),
            },
        )
        return res if isinstance(res, list) else []

    def get_candles(self, symbol: str, resolution: str = "1h", hours_back: int = 72) -> List[Dict[str, Any]]:
        now_s = int(time.time())
        start_s = now_s - max(1, hours_back) * 3600
        res = self.public_get(
            "/v2/history/candles",
            params={"resolution": resolution, "symbol": symbol, "start": start_s, "end": now_s},
        )
        return res if isinstance(res, list) else []

    def get_orderbook(self, symbol: str) -> Dict[str, Any]:
        """Fetch keyless public Level-2 order book from Delta Exchange without API credentials."""
        res = self.public_get(f"/v2/l2orderbook/{symbol}")
        if not isinstance(res, dict):
            raise DeltaAPIError(f"Order book unavailable for '{symbol}' on {self.delta_env}.", status_code=404)
        return res

    def get_options_chain(self, underlying: str = "BTC", expiry_date: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch keyless public options chain (call & put tickers) without API credentials."""
        res = self.public_get(
            "/v2/tickers",
            params={
                "contract_types": "call_options,put_options",
                "underlying_asset_symbols": underlying.upper(),
            },
        )
        items = res if isinstance(res, list) else []
        if expiry_date:
            target = expiry_date.strip()
            items = [
                item
                for item in items
                if target in str(item.get("expiry_date") or "") or target in str(item.get("symbol") or "")
            ]
        return items

    def get_wallet_balances(self) -> List[Dict[str, Any]]:
        res = self.private_request("GET", "/v2/wallet/balances").get("result", [])
        return res if isinstance(res, list) else []

    def get_positions_margined(self) -> List[Dict[str, Any]]:
        res = self.private_request("GET", "/v2/positions/margined").get("result", [])
        return res if isinstance(res, list) else []

    def get_open_orders(self, product_id: Optional[int] = None) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"state": "open"}
        if product_id is not None:
            params["product_ids"] = str(product_id)
        res = self.private_request("GET", "/v2/orders", params=params).get("result", [])
        return res if isinstance(res, list) else []

    def get_fills_page(
        self,
        *,
        start_time_us: Optional[int] = None,
        end_time_us: Optional[int] = None,
        after: Optional[str] = None,
        before: Optional[str] = None,
        page_size: int = 50,
        product_ids: Optional[str] = None,
        contract_types: Optional[str] = None,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {"page_size": max(1, min(50, page_size))}
        if start_time_us is not None:
            params["start_time"] = int(start_time_us)
        if end_time_us is not None:
            params["end_time"] = int(end_time_us)
        if after:
            params["after"] = after
        if before:
            params["before"] = before
        if product_ids:
            params["product_ids"] = product_ids
        if contract_types:
            params["contract_types"] = contract_types
        return self.private_request("GET", "/v2/fills", params=params)

    def place_bracket_order(self, req: DeltaBracketCreateRequest) -> Dict[str, Any]:
        payload = req.model_dump(exclude_none=True)
        return self.private_request("POST", "/v2/orders/bracket", body=payload)

    def update_bracket_order(self, req: DeltaBracketUpdateRequest) -> Dict[str, Any]:
        payload = req.model_dump(exclude_none=True)
        return self.private_request("PUT", "/v2/orders/bracket", body=payload)


def create_public_india_client(timeout_seconds: float = 12.0) -> DeltaExchangeClient:
    """Return a keyless Delta India public market-data client (https://api.india.delta.exchange)."""
    return DeltaExchangeClient(
        delta_env="india_live",
        api_key="",
        api_secret="",
        timeout_seconds=timeout_seconds,
    )

