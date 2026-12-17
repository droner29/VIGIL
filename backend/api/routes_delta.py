"""Authenticated Delta Exchange v2 Integration & Interactive Overnight Risk Guard routes for VIGIL."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.api.auth import get_current_user
from backend.database.models import User

router = APIRouter(prefix="/api/v1/delta", tags=["Delta Exchange"])

DELTA_PUBLIC_INDIA_URL = "https://api.india.delta.exchange"

DELTA_ENV_URLS: Dict[str, str] = {
    "india_live": DELTA_PUBLIC_INDIA_URL,
    "india_testnet": "https://cdn-ind.testnet.deltaex.org",
    "global_live": "https://api.delta.exchange",
}

# Server-side credential vault & telemetry state (secrets NEVER leave backend)
_USER_DELTA_CREDS: Dict[str, Dict[str, str]] = {}
_USER_DELTA_STATE: Dict[str, Dict[str, Any]] = {}
_MARKET_CACHE: Dict[str, tuple[float, Any]] = {}
_ACTION_PROPOSALS: Dict[str, List[Dict[str, Any]]] = {}
_ORDER_HISTORY: Dict[str, List[Dict[str, Any]]] = {}


class DeltaCredentialsPayload(BaseModel):
    delta_env: Literal["india_live", "india_testnet", "global_live"] = "india_live"
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    dry_run: bool = True


class OvernightGuardRequest(BaseModel):
    delta_env: Literal["india_live", "india_testnet", "global_live"] = "india_live"
    symbol: str = "BTCUSD"
    position_size: int = Field(default=200, description="Positive=LONG, Negative=SHORT")
    entry_price: Optional[float] = None
    leverage: float = Field(default=10.0, ge=1.0, le=100.0)
    max_overnight_loss_usd: float = Field(default=300.0, gt=0)
    volatility_scenario: Literal["live", "macro_event", "high_vol_spike"] = "live"
    risk_tolerance: Literal["conservative", "balanced", "aggressive"] = "balanced"


class OrderProposalRequest(BaseModel):
    delta_env: Literal["india_live", "india_testnet", "global_live"] = "india_live"
    symbol: str
    product_id: int
    recommended_action: Literal["Monitor", "Notify", "Reduce position", "Hedge", "Flatten"]
    side: Literal["buy", "sell"]
    size: int = Field(ge=1, le=100000)
    order_type: Literal["limit_order", "market_order"] = "limit_order"
    limit_price: Optional[float] = None
    reduce_only: bool = False
    triggered_risk: str
    reason: str
    position_impact: str


class OrderApprovalRequest(BaseModel):
    dry_run: bool = True
    note: str = ""


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _snap_to_tick(price: float, tick_raw: Any) -> float:
    tick = _to_float(tick_raw, 0.01)
    if tick <= 0:
        tick = 0.01
    d_p = Decimal(str(price))
    d_t = Decimal(str(tick)).normalize()
    steps = (d_p / d_t).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return float((steps * d_t).normalize())


def _sign_delta_request(
    api_key: str,
    api_secret: str,
    method: str,
    path: str,
    params: Optional[Dict[str, Any]] = None,
    body_str: str = "",
) -> Dict[str, str]:
    ts = str(int(time.time()))
    qs = f"?{urlencode(params)}" if params else ""
    payload = f"{method.upper()}{ts}{path}{qs}{body_str}"
    sig = hmac.new(api_secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "api-key": api_key,
        "timestamp": ts,
        "signature": sig,
        "User-Agent": "vigil-delta-bridge/1.0",
        "Content-Type": "application/json",
    }


def _delta_public_get(delta_env: str, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    """
    Keyless unauthenticated public GET against Delta Exchange.
    Never attaches api-key, api-secret, or HMAC signature headers.
    Defaults to https://api.india.delta.exchange for India public market data.
    """
    base = DELTA_ENV_URLS.get(delta_env, DELTA_PUBLIC_INDIA_URL)
    headers = {"User-Agent": "vigil-delta-platform/2.0"}
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(f"{base}{path}", params=params, headers=headers)
        if resp.status_code == 429:
            raise HTTPException(status_code=429, detail="Delta Exchange public API rate limit reached. Retrying shortly.")
        resp.raise_for_status()
        data = resp.json()
        return data.get("result")
    except httpx.HTTPError as exc:
        if base != DELTA_PUBLIC_INDIA_URL:
            try:
                with httpx.Client(timeout=10.0) as client:
                    resp = client.get(f"{DELTA_PUBLIC_INDIA_URL}{path}", params=params, headers=headers)
                    resp.raise_for_status()
                    return resp.json().get("result")
            except httpx.HTTPError:
                pass
        raise HTTPException(status_code=502, detail=f"Delta market data unavailable: {exc}") from exc


def _delta_private_request(
    delta_env: str,
    api_key: str,
    api_secret: str,
    method: str,
    path: str,
    params: Optional[Dict[str, Any]] = None,
    body: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    base = DELTA_ENV_URLS.get(delta_env, DELTA_ENV_URLS["india_live"])
    body_str = json.dumps(body, separators=(",", ":")) if body is not None else ""
    headers = _sign_delta_request(api_key, api_secret, method, path, params=params, body_str=body_str)
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(local_address="0.0.0.0"),
            timeout=12.0,
        ) as client:
            resp = client.request(
                method=method.upper(),
                url=f"{base}{path}",
                params=params,
                content=body_str if body is not None else None,
                headers=headers,
            )
        if resp.status_code == 429:
            raise HTTPException(status_code=429, detail="Delta Exchange rate limit exceeded. Wait a few seconds and retry.")
        data = resp.json()
        if resp.status_code >= 400 or not data.get("success", True):
            err = data.get("error") or {}
            if isinstance(err, dict) and err.get("code") == "ip_not_whitelisted_for_api_key":
                ip = (err.get("context") or {}).get("client_ip", "unknown")
                raise HTTPException(
                    status_code=401,
                    detail=f"IP {ip} is not whitelisted for this Delta API key. Add {ip} in Delta Exchange -> AlgoHub -> Manage API Keys.",
                )
            raise HTTPException(status_code=400, detail=f"Delta API error ({resp.status_code}): {data}")
        return data
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Delta private API request failed: {exc}") from exc


def _get_tickers_cached(delta_env: str, underlying: str, force: bool = False) -> tuple[List[Dict[str, Any]], bool]:
    key = f"{delta_env}:{underlying.upper()}"
    cached = _MARKET_CACHE.get(key)
    if not force and cached and (time.monotonic() - cached[0]) < 8.0:
        return cached[1], False
    try:
        res = _delta_public_get(
            delta_env,
            "/v2/tickers",
            params={"contract_types": "perpetual_futures,call_options,put_options", "underlying_asset_symbols": underlying.upper()},
        )
        tickers = res if isinstance(res, list) else []
        _MARKET_CACHE[key] = (time.monotonic(), tickers)
        return tickers, False
    except HTTPException:
        if cached:
            return cached[1], True
        raise


@router.get("/status")
def get_delta_status(current_user: User = Depends(get_current_user)):
    creds = _USER_DELTA_CREDS.get(current_user.id, {})
    state = _USER_DELTA_STATE.get(current_user.id, {})
    key = creds.get("api_key", "")
    masked = f"{key[:4]}••••{key[-4:]}" if len(key) >= 8 else ("Configured" if key else None)
    return {
        "has_credentials": bool(creds.get("api_key") and creds.get("api_secret")),
        "api_key_masked": masked,
        "delta_env": creds.get("delta_env", "india_live"),
        "dry_run": creds.get("dry_run", True),
        "connection_status": state.get("connection_status", "PUBLIC_ONLY"),
        "last_sync_at": state.get("last_sync_at"),
        "last_error": state.get("last_error"),
        "balances": state.get("balances", []),
        "positions": state.get("positions", []),
        "open_orders": state.get("open_orders", []),
    }


@router.post("/credentials")
def save_delta_credentials(
    payload: DeltaCredentialsPayload,
    current_user: User = Depends(get_current_user),
):
    existing = _USER_DELTA_CREDS.get(current_user.id, {})
    api_key = (payload.api_key or "").strip() or existing.get("api_key", "")
    api_secret = (payload.api_secret or "").strip() or existing.get("api_secret", "")
    _USER_DELTA_CREDS[current_user.id] = {
        "delta_env": payload.delta_env,
        "api_key": api_key,
        "api_secret": api_secret,
        "dry_run": payload.dry_run,
    }
    return get_delta_status(current_user)


@router.get("/markets")
def get_delta_markets(
    delta_env: str = Query(default="india_live"),
    underlying: str = Query(default="BTC"),
    force_refresh: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
):
    t0 = time.perf_counter()
    tickers, stale = _get_tickers_cached(delta_env, underlying, force=force_refresh)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    perps = [t for t in tickers if t.get("contract_type") == "perpetual_futures"]
    opts = [t for t in tickers if t.get("contract_type") in ("call_options", "put_options")]
    opts.sort(key=lambda x: _to_float(x.get("turnover_usd")), reverse=True)
    return {
        "delta_env": delta_env,
        "public_api_base": DELTA_ENV_URLS.get(delta_env, DELTA_PUBLIC_INDIA_URL),
        "requires_api_key": False,
        "underlying": underlying.upper(),
        "market_status": "STALE_CACHE" if stale else "CONNECTED",
        "latency_ms": latency_ms,
        "synced_at": datetime.now(UTC).isoformat(),
        "total_instruments": len(tickers),
        "perpetuals": perps[:10],
        "options": opts[:35],
    }


@router.get("/public/tickers/{symbol}")
def get_public_ticker_by_symbol(symbol: str):
    """Keyless public ticker (GET /v2/tickers/{symbol}) directly from Delta India API."""
    t0 = time.perf_counter()
    res = _delta_public_get("india_live", f"/v2/tickers/{symbol}")
    if not isinstance(res, dict):
        raise HTTPException(status_code=404, detail=f"Ticker '{symbol}' not found on Delta India Exchange.")
    return {
        "source": "DELTA_INDIA_PUBLIC",
        "base_url": DELTA_PUBLIC_INDIA_URL,
        "requires_api_key": False,
        "symbol": symbol,
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "synced_at": datetime.now(UTC).isoformat(),
        "ticker": res,
    }


@router.get("/public/tickers")
def list_public_tickers(
    underlying: str = Query(default="BTC"),
    contract_types: str = Query(default="perpetual_futures,futures,call_options,put_options"),
):
    """Keyless public tickers endpoint (no API key, no signature, no IP whitelist required)."""
    t0 = time.perf_counter()
    res = _delta_public_get(
        "india_live",
        "/v2/tickers",
        params={"contract_types": contract_types, "underlying_asset_symbols": underlying.upper()},
    )
    items = res if isinstance(res, list) else []
    return {
        "source": "DELTA_INDIA_PUBLIC",
        "base_url": DELTA_PUBLIC_INDIA_URL,
        "requires_api_key": False,
        "underlying": underlying.upper(),
        "count": len(items),
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "synced_at": datetime.now(UTC).isoformat(),
        "items": items,
    }


@router.get("/public/orderbook/{symbol}")
def get_public_orderbook(symbol: str):
    """Keyless public L2 order book (GET /v2/l2orderbook/{symbol}) from Delta India API."""
    t0 = time.perf_counter()
    res = _delta_public_get("india_live", f"/v2/l2orderbook/{symbol}")
    if not isinstance(res, dict):
        raise HTTPException(status_code=404, detail=f"Order book unavailable for '{symbol}'.")
    return {
        "source": "DELTA_INDIA_PUBLIC",
        "base_url": DELTA_PUBLIC_INDIA_URL,
        "requires_api_key": False,
        "symbol": symbol,
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "synced_at": datetime.now(UTC).isoformat(),
        "buy": (res.get("buy") or [])[:10],
        "sell": (res.get("sell") or [])[:10],
        "last_updated_at": res.get("last_updated_at"),
    }


@router.get("/public/candles")
def get_public_candles(
    symbol: str = Query(default="BTCUSD"),
    resolution: str = Query(default="1h"),
    hours_back: int = Query(default=24, ge=1, le=720),
):
    """Keyless public OHLC candles (GET /v2/history/candles) from Delta India API."""
    t0 = time.perf_counter()
    end_s = int(datetime.now(UTC).timestamp())
    start_s = end_s - hours_back * 3600
    res = _delta_public_get(
        "india_live",
        "/v2/history/candles",
        params={"resolution": resolution, "symbol": symbol, "start": start_s, "end": end_s},
    )
    items = res if isinstance(res, list) else []
    return {
        "source": "DELTA_INDIA_PUBLIC",
        "base_url": DELTA_PUBLIC_INDIA_URL,
        "requires_api_key": False,
        "symbol": symbol,
        "resolution": resolution,
        "count": len(items),
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "synced_at": datetime.now(UTC).isoformat(),
        "candles": items,
    }


@router.get("/public/options-chain")
def get_public_options_chain(
    underlying: str = Query(default="BTC"),
    expiry_date: Optional[str] = Query(default=None),
):
    """Keyless public options chain from Delta India API (calls & puts filtered by underlying)."""
    t0 = time.perf_counter()
    res = _delta_public_get(
        "india_live",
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
            it for it in items if target in str(it.get("expiry_date") or "") or target in str(it.get("symbol") or "")
        ]
    calls = [it for it in items if it.get("contract_type") == "call_options"]
    puts = [it for it in items if it.get("contract_type") == "put_options"]
    return {
        "source": "DELTA_INDIA_PUBLIC",
        "base_url": DELTA_PUBLIC_INDIA_URL,
        "requires_api_key": False,
        "underlying": underlying.upper(),
        "calls_count": len(calls),
        "puts_count": len(puts),
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "synced_at": datetime.now(UTC).isoformat(),
        "calls": calls[:30],
        "puts": puts[:30],
    }


@router.get("/public/products")
def get_public_products(
    contract_types: str = Query(default="perpetual_futures,futures,call_options,put_options"),
):
    """Keyless public instruments catalog (GET /v2/products) from Delta India API."""
    t0 = time.perf_counter()
    res = _delta_public_get(
        "india_live",
        "/v2/products",
        params={"contract_types": contract_types, "states": "live"},
    )
    items = res if isinstance(res, list) else []
    return {
        "source": "DELTA_INDIA_PUBLIC",
        "base_url": DELTA_PUBLIC_INDIA_URL,
        "requires_api_key": False,
        "count": len(items),
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "synced_at": datetime.now(UTC).isoformat(),
        "products": items[:100],
    }


@router.get("/egress-ip")
def get_backend_egress_ip(current_user: User = Depends(get_current_user)):
    """Report backend outbound IPv4 address for Delta API Key IP whitelisting diagnostics."""
    try:
        with httpx.Client(transport=httpx.HTTPTransport(local_address="0.0.0.0"), timeout=6.0) as client:
            resp = client.get("https://api.ipify.org")
            ip = resp.text.strip()
        return {
            "outbound_ipv4": ip,
            "whitelist_hint": f"Add {ip} in Delta Exchange -> AlgoHub -> API Keys -> Edit if hosting from a static Indian IP.",
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Unable to determine backend outbound IPv4: {exc}") from exc


@router.post("/sync")
def sync_delta_account(
    payload: DeltaCredentialsPayload,
    current_user: User = Depends(get_current_user),
):
    existing = _USER_DELTA_CREDS.get(current_user.id, {})
    api_key = (payload.api_key or "").strip() or existing.get("api_key", "")
    api_secret = (payload.api_secret or "").strip() or existing.get("api_secret", "")

    _USER_DELTA_CREDS[current_user.id] = {
        "delta_env": payload.delta_env,
        "api_key": api_key,
        "api_secret": api_secret,
        "dry_run": payload.dry_run,
    }

    if not api_key or not api_secret:
        _USER_DELTA_STATE[current_user.id] = {
            "connection_status": "PUBLIC_ONLY",
            "last_sync_at": datetime.now(UTC).isoformat(),
            "last_error": None,
            "balances": [],
            "positions": [],
            "open_orders": [],
        }
        return get_delta_status(current_user)

    try:
        balances = _delta_private_request(payload.delta_env, api_key, api_secret, "GET", "/v2/wallet/balances").get("result", [])
        raw_positions = _delta_private_request(payload.delta_env, api_key, api_secret, "GET", "/v2/positions/margined").get("result", [])
        open_orders = _delta_private_request(payload.delta_env, api_key, api_secret, "GET", "/v2/orders", params={"state": "open"}).get("result", [])
        positions = []
        for p in raw_positions:
            sz = _to_float(p.get("size"))
            if sz == 0:
                continue
            positions.append(
                {
                    "product_id": p.get("product_id"),
                    "symbol": p.get("product_symbol") or p.get("symbol"),
                    "size": int(sz) if sz.is_integer() else sz,
                    "direction": "LONG" if sz > 0 else "SHORT",
                    "entry_price": _to_float(p.get("entry_price")),
                    "mark_price": _to_float(p.get("mark_price")),
                    "margin": _to_float(p.get("margin")),
                    "unrealized_pnl": _to_float(p.get("unrealized_pnl")),
                }
            )
        _USER_DELTA_STATE[current_user.id] = {
            "connection_status": "AUTHENTICATED",
            "last_sync_at": datetime.now(UTC).isoformat(),
            "last_error": None,
            "balances": balances,
            "positions": positions,
            "open_orders": open_orders,
        }
        return get_delta_status(current_user)
    except HTTPException as exc:
        _USER_DELTA_STATE[current_user.id] = {
            "connection_status": "ERROR",
            "last_sync_at": datetime.now(UTC).isoformat(),
            "last_error": exc.detail,
            "balances": [],
            "positions": [],
            "open_orders": [],
        }
        raise


@router.post("/overnight-guard")
def run_overnight_guard(
    req: OvernightGuardRequest,
    current_user: User = Depends(get_current_user),
):
    pos_ticker = _delta_public_get(req.delta_env, f"/v2/tickers/{req.symbol}")
    if not isinstance(pos_ticker, dict):
        raise HTTPException(status_code=404, detail=f"Instrument '{req.symbol}' not found on Delta Exchange.")

    underlying = str(pos_ticker.get("underlying_asset_symbol") or "BTC").upper()
    all_tickers, stale = _get_tickers_cached(req.delta_env, underlying)
    hedge_ticker = next(
        (
            t
            for t in all_tickers
            if t.get("contract_type") == "perpetual_futures" and t.get("underlying_asset_symbol") == underlying
        ),
        pos_ticker,
    )

    # Fetch 72h 1h candles from Delta
    end_ts = int(datetime.now(UTC).timestamp())
    start_ts = int((datetime.now(UTC) - timedelta(hours=72)).timestamp())
    try:
        candles = _delta_public_get(
            req.delta_env,
            "/v2/history/candles",
            params={"resolution": "1h", "symbol": f"{underlying}USD", "start": start_ts, "end": end_ts},
        )
        candles = candles if isinstance(candles, list) else []
    except HTTPException:
        candles = []

    ordered = sorted(candles, key=lambda x: _to_float(x.get("time")))
    closes = [_to_float(c.get("close")) for c in ordered if _to_float(c.get("close")) > 0]
    realized_vol_pct = 52.0
    if len(closes) >= 6:
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
        if len(rets) >= 3:
            mean_r = sum(rets) / len(rets)
            var = sum((r - mean_r) ** 2 for r in rets) / max(1, len(rets) - 1)
            realized_vol_pct = round(max(12.0, min(220.0, math.sqrt(var) * math.sqrt(24 * 365) * 100.0)), 2)

    mark_price = _to_float(pos_ticker.get("mark_price")) or _to_float(pos_ticker.get("spot_price"))
    spot_price = _to_float(pos_ticker.get("spot_price"), mark_price)
    ref_price = mark_price or spot_price
    entry_price = req.entry_price or ref_price
    contract_value = _to_float(pos_ticker.get("contract_value"), 0.001)
    quotes = pos_ticker.get("quotes") or {}
    greeks = pos_ticker.get("greeks") or {}
    is_option = str(pos_ticker.get("contract_type")) in ("call_options", "put_options")
    delta_unit = _to_float(greeks.get("delta"), 1.0 if not is_option else 0.4)

    mark_iv = _to_float(quotes.get("mark_iv") or pos_ticker.get("mark_vol"), 0.0) if is_option else 0.0
    if is_option and (mark_iv <= 0 or mark_iv > 5.0):
        mark_iv = realized_vol_pct / 100.0
    implied_vol_pct = round(mark_iv * 100.0, 2) if is_option else None

    scenario_mult = {"live": 1.0, "macro_event": 1.65, "high_vol_spike": 1.45}[req.volatility_scenario]
    tolerance_mult = {"conservative": 0.75, "balanced": 1.0, "aggressive": 1.25}[req.risk_tolerance]
    effective_limit = round(req.max_overnight_loss_usd * tolerance_mult, 2)

    eff_vol = (max(realized_vol_pct, implied_vol_pct) if implied_vol_pct is not None else realized_vol_pct) / 100.0 * scenario_mult
    overnight_sigma = eff_vol * math.sqrt(12.0 / 8760.0)

    notional_exposure = round(abs(req.position_size) * contract_value * ref_price, 2)
    directional_exposure = round(notional_exposure * abs(delta_unit), 2)
    est_var_95 = round(directional_exposure * overnight_sigma * 1.645, 2)
    est_tail_99 = round(directional_exposure * overnight_sigma * 2.326, 2)

    breaches = est_var_95 > effective_limit and req.position_size != 0
    hedge_qty = 0
    hedge_side = "sell" if (req.position_size * delta_unit) > 0 else "buy"
    post_hedge_var = est_var_95
    post_intervention_exposure = directional_exposure
    recommended_action = "Monitor"
    proposed_order = None

    if breaches:
        t_cv = _to_float(hedge_ticker.get("contract_value"), contract_value)
        t_px = _snap_to_tick(_to_float(hedge_ticker.get("mark_price"), ref_price), hedge_ticker.get("tick_size"))
        target_var = effective_limit * 0.45
        frac = max(0.25, min(1.0, 1.0 - (target_var / max(1.0, est_var_95))))
        hedge_qty = max(1, int(round((directional_exposure * frac) / max(1e-6, t_cv * ref_price))))
        is_same = hedge_ticker["symbol"] == req.symbol
        if is_same:
            hedge_qty = min(abs(req.position_size), hedge_qty)

        recommended_action = "Flatten" if frac >= 0.95 and is_same else ("Reduce position" if is_same else "Hedge")
        post_hedge_var = round(est_var_95 * (1.0 - frac) + est_var_95 * 0.08, 2)
        post_intervention_exposure = round(directional_exposure * (1.0 - frac), 2)
        proposed_order = {
            "symbol": hedge_ticker["symbol"],
            "product_id": int(hedge_ticker["product_id"]),
            "recommended_action": recommended_action,
            "side": hedge_side,
            "size": hedge_qty,
            "order_type": "limit_order",
            "limit_price": t_px,
            "reduce_only": is_same,
            "tick_size": _to_float(hedge_ticker.get("tick_size"), 0.01),
            "triggered_risk": f"Overnight 95% VaR (${est_var_95:,.2f}) exceeds effective limit (${effective_limit:,.2f})",
            "reason": f"Live 72h RV {realized_vol_pct}%{f' & IV {implied_vol_pct}%' if implied_vol_pct is not None else ''} under '{req.volatility_scenario}' scenario exceed {req.risk_tolerance} overnight budget.",
            "position_impact": f"Reduces directional exposure from ${directional_exposure:,.2f} to ${post_intervention_exposure:,.2f} and overnight VaR to ${post_hedge_var:,.2f}.",
        }
    elif est_var_95 > effective_limit * 0.8:
        recommended_action = "Notify"

    direction = "LONG" if req.position_size > 0 else ("SHORT" if req.position_size < 0 else "FLAT")
    return {
        "data_source": "STALE_CACHE" if stale else f"LIVE_DELTA_{req.delta_env.upper()}",
        "is_hypothetical_simulation": True,
        "symbol": req.symbol,
        "direction": direction,
        "mark_price": round(mark_price, 4),
        "entry_price": round(entry_price, 4),
        "notional_exposure_usd": notional_exposure,
        "directional_exposure_usd": directional_exposure,
        "is_option": is_option,
        "realized_vol_pct": realized_vol_pct,
        "implied_vol_pct": implied_vol_pct,
        "estimated_var_95_usd": est_var_95,
        "estimated_tail_99_usd": est_tail_99,
        "effective_limit_usd": effective_limit,
        "post_hedge_var_usd": post_hedge_var,
        "post_intervention_exposure_usd": post_intervention_exposure,
        "hedge_quantity": hedge_qty,
        "risk_status": "CRITICAL_BREACH" if breaches else ("WARNING" if recommended_action == "Notify" else "HEALTHY"),
        "recommended_action": recommended_action,
        "proposed_order": proposed_order,
    }


@router.post("/orders/propose")
def propose_delta_order(
    req: OrderProposalRequest,
    current_user: User = Depends(get_current_user),
):
    proposal = {
        "id": str(uuid.uuid4())[:8],
        "created_at": datetime.now(UTC).isoformat(),
        "status": "PENDING_APPROVAL",
        **req.model_dump(),
        "execution_response": None,
    }
    _ACTION_PROPOSALS.setdefault(current_user.id, []).insert(0, proposal)
    return proposal


@router.post("/orders/{proposal_id}/approve")
def approve_and_submit_delta_order(
    proposal_id: str,
    payload: OrderApprovalRequest,
    current_user: User = Depends(get_current_user),
):
    proposals = _ACTION_PROPOSALS.get(current_user.id, [])
    prop = next((p for p in proposals if p["id"] == proposal_id), None)
    if not prop:
        raise HTTPException(status_code=404, detail="Order proposal not found.")
    if prop["status"] != "PENDING_APPROVAL":
        raise HTTPException(status_code=409, detail=f"Proposal already '{prop['status']}'.")

    # Validate precision against live Delta ticker
    ticker = _delta_public_get(prop["delta_env"], f"/v2/tickers/{prop['symbol']}")
    limit_px = prop.get("limit_price")
    if prop["order_type"] == "limit_order" and limit_px is not None and isinstance(ticker, dict):
        limit_px = _snap_to_tick(float(limit_px), ticker.get("tick_size"))
        prop["limit_price"] = limit_px

    creds = _USER_DELTA_CREDS.get(current_user.id, {})
    body = {
        "product_id": prop["product_id"],
        "size": prop["size"],
        "side": prop["side"],
        "order_type": prop["order_type"],
        **({"limit_price": str(limit_px)} if prop["order_type"] == "limit_order" and limit_px is not None else {}),
        **({"reduce_only": True} if prop.get("reduce_only") else {}),
    }

    if payload.dry_run or not (creds.get("api_key") and creds.get("api_secret")):
        prop["status"] = "EXECUTED_DRY_RUN"
        prop["execution_response"] = {
            "mode": "SIGNED_DRY_RUN",
            "real_order_submitted": False,
            "validated_payload": body,
            "note": payload.note or "Approved in Signed Dry-Run mode — no live order transmitted to Delta Exchange.",
            "timestamp": datetime.now(UTC).isoformat(),
        }
        _ORDER_HISTORY.setdefault(current_user.id, []).insert(0, prop)
        return prop

    resp = _delta_private_request(
        prop["delta_env"],
        creds["api_key"],
        creds["api_secret"],
        "POST",
        "/v2/orders",
        body=body,
    )
    prop["status"] = "EXECUTED_LIVE"
    prop["execution_response"] = {
        "mode": prop["delta_env"].upper(),
        "real_order_submitted": True,
        "delta_api_response": resp,
        "timestamp": datetime.now(UTC).isoformat(),
    }
    _ORDER_HISTORY.setdefault(current_user.id, []).insert(0, prop)
    return prop


@router.post("/orders/{proposal_id}/reject")
def reject_delta_order(
    proposal_id: str,
    current_user: User = Depends(get_current_user),
):
    proposals = _ACTION_PROPOSALS.get(current_user.id, [])
    prop = next((p for p in proposals if p["id"] == proposal_id), None)
    if not prop:
        raise HTTPException(status_code=404, detail="Order proposal not found.")
    prop["status"] = "REJECTED"
    return prop


@router.get("/orders/history")
def list_delta_order_history(current_user: User = Depends(get_current_user)):
    return {
        "proposals": _ACTION_PROPOSALS.get(current_user.id, [])[:30],
        "executions": _ORDER_HISTORY.get(current_user.id, [])[:30],
    }

