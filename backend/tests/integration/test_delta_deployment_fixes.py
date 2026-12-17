import json
import httpx
import pytest

from backend.api import routes_delta
from backend.exchange.delta.client import DeltaAPIError, DeltaExchangeClient, create_public_india_client
from backend.exchange.delta.schemas import DeltaBracketCreateRequest


def _register_and_headers(client, email: str = "delta-fix@vigil-risk.in"):
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Delta Fix Tester", "password": "StrongPassword#2026"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_1_and_2_public_ticker_candles_orderbook_options_products_work_without_credentials(test_client, monkeypatch):
    """
    Tests 1 & 2:
    Public ticker, candles, L2 order book, options-chain, and products hit https://api.india.delta.exchange
    WITHOUT api-key, api-secret, signature, or IP whitelisting.
    """
    captured_calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_calls.append({"url": str(request.url), "headers": dict(request.headers)})
        assert "api-key" not in {k.lower() for k in request.headers.keys()}
        assert "signature" not in {k.lower() for k in request.headers.keys()}
        assert str(request.url).startswith("https://api.india.delta.exchange")

        path = request.url.path
        if path == "/v2/tickers/BTCUSD":
            return httpx.Response(200, json={"success": True, "result": {"symbol": "BTCUSD", "mark_price": "45120.5", "spot_price": "45100.0", "contract_type": "perpetual_futures", "underlying_asset_symbol": "BTC", "contract_value": "0.001"}})
        if path == "/v2/l2orderbook/BTCUSD":
            return httpx.Response(200, json={"success": True, "result": {"buy": [{"price": "45119.0", "size": 12}], "sell": [{"price": "45121.0", "size": 8}], "last_updated_at": 1734400000000000}})
        if path == "/v2/history/candles":
            return httpx.Response(200, json={"success": True, "result": [{"time": 1734400000, "open": 45000, "high": 45200, "low": 44900, "close": 45120, "volume": 500}]})
        if path == "/v2/tickers":
            return httpx.Response(200, json={"success": True, "result": [
                {"symbol": "C-BTC-46000-261226", "contract_type": "call_options", "underlying_asset_symbol": "BTC", "mark_price": "920.0", "turnover_usd": "120000"},
                {"symbol": "P-BTC-44000-261226", "contract_type": "put_options", "underlying_asset_symbol": "BTC", "mark_price": "810.0", "turnover_usd": "95000"},
            ]})
        if path == "/v2/products":
            return httpx.Response(200, json={"success": True, "result": [{"id": 27, "symbol": "BTCUSD", "contract_type": "perpetual_futures", "tick_size": "0.5"}]})
        return httpx.Response(404, json={"success": False})

    transport = httpx.MockTransport(handler)
    orig_client = httpx.Client
    monkeypatch.setattr(routes_delta.httpx, "Client", lambda *a, **kw: orig_client(transport=transport))

    client, _ = test_client

    # Unauthenticated direct public routes (no VIGIL Bearer token AND no Delta API keys)
    t_res = client.get("/api/v1/delta/public/tickers/BTCUSD")
    assert t_res.status_code == 200
    assert t_res.json()["requires_api_key"] is False
    assert t_res.json()["base_url"] == "https://api.india.delta.exchange"
    assert t_res.json()["ticker"]["mark_price"] == "45120.5"

    ob_res = client.get("/api/v1/delta/public/orderbook/BTCUSD")
    assert ob_res.status_code == 200
    assert ob_res.json()["buy"][0]["price"] == "45119.0"

    c_res = client.get("/api/v1/delta/public/candles?symbol=BTCUSD&resolution=1h&hours_back=24")
    assert c_res.status_code == 200
    assert len(c_res.json()["candles"]) == 1

    opt_res = client.get("/api/v1/delta/public/options-chain?underlying=BTC")
    assert opt_res.status_code == 200
    assert opt_res.json()["calls_count"] == 1
    assert opt_res.json()["puts_count"] == 1

    prod_res = client.get("/api/v1/delta/public/products")
    assert prod_res.status_code == 200
    assert prod_res.json()["products"][0]["symbol"] == "BTCUSD"

    # Also verify DeltaExchangeClient factory keyless client methods
    pub_client = create_public_india_client()
    pub_client._client_factory = lambda timeout, ipv4: httpx.Client(transport=transport)
    assert pub_client.get_ticker("BTCUSD")["symbol"] == "BTCUSD"
    assert pub_client.get_orderbook("BTCUSD")["sell"][0]["price"] == "45121.0"
    assert len(pub_client.get_options_chain("BTC")) == 2
    assert len(captured_calls) >= 7


def test_3_public_market_data_accessible_from_deployed_cross_origin_website(test_client, monkeypatch):
    """Test 3: Cross-origin deployed frontend receives CORS headers and keyless public market data."""
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("VIGIL_CORS_ORIGIN_REGEX", raising=False)
    from backend.config.settings import get_settings

    get_settings.cache_clear()
    orig_client = httpx.Client
    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200,
            json={"success": True, "result": {"symbol": "BTCUSD", "mark_price": "45200.0"}},
        )
    )
    monkeypatch.setattr(routes_delta.httpx, "Client", lambda *a, **kw: orig_client(transport=transport))

    from fastapi.testclient import TestClient
    from backend.api.main import create_app

    try:
        app = create_app()
        with TestClient(app) as c:
            res = c.get(
                "/api/v1/delta/public/tickers/BTCUSD",
                headers={"Origin": "https://vigil-frontend.onrender.com"},
            )
            assert res.status_code == 200
            assert res.headers.get("access-control-allow-origin") == "https://vigil-frontend.onrender.com"
            assert res.json()["ticker"]["symbol"] == "BTCUSD"
    finally:
        get_settings.cache_clear()


def test_4_5_7_private_fills_positions_and_testnet_bracket_via_indian_backend():
    """
    Tests 4, 5 & 7:
    Private authenticated endpoints (/v2/fills, /v2/positions/margined, POST /v2/orders/bracket)
    must include signed headers from backend only against Indian endpoint host.
    """
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append({"path": request.url.path, "headers": dict(request.headers), "host": request.url.host})
        assert "api-key" in request.headers
        assert "signature" in request.headers
        assert "timestamp" in request.headers
        if request.url.path == "/v2/fills":
            return httpx.Response(200, json={"success": True, "result": [{"id": 101, "symbol": "BTCUSD", "side": "buy", "size": 5}], "meta": {"after": None}})
        if request.url.path == "/v2/positions/margined":
            return httpx.Response(200, json={"success": True, "result": [{"product_id": 27, "product_symbol": "BTCUSD", "size": 5, "entry_price": "44900"}]})
        if request.url.path == "/v2/orders/bracket":
            body = json.loads(request.content.decode("utf-8"))
            assert body["product_id"] == 27
            return httpx.Response(200, json={"success": True, "result": {"id": 99001, "state": "open"}})
        return httpx.Response(404, json={"success": False})

    transport = httpx.MockTransport(handler)
    client = DeltaExchangeClient(
        delta_env="india_testnet",
        api_key="test-key-1234",
        api_secret="test-secret-abcd",
        client_factory=lambda timeout, ipv4: httpx.Client(transport=transport),
    )

    fills_page = client.get_fills_page(page_size=50)
    assert fills_page["result"][0]["id"] == 101

    positions = client.get_positions_margined()
    assert positions[0]["product_symbol"] == "BTCUSD"

    bracket = client.place_bracket_order(
        DeltaBracketCreateRequest(
            product_id=27,
            product_symbol="BTCUSD",
            stop_loss_order={"order_type": "market_order", "stop_price": "44000"},
            take_profit_order={"order_type": "limit_order", "stop_price": "46500", "limit_price": "46500"},
            bracket_stop_trigger_method="mark_price",
        )
    )
    assert bracket["result"]["id"] == 99001
    assert all("testnet.deltaex.org" in call["host"] for call in seen)


def test_6_and_8_invalid_whitelist_clearly_handled_while_public_data_keeps_working(test_client, monkeypatch):
    """
    Tests 6 & 8:
    When Delta rejects private auth with ip_not_whitelisted_for_api_key, backend surfaces exact client_ip guidance
    AND public market data endpoints (/public/*, /markets) continue returning live market data without interruption.
    """
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v2/wallet") or "api-key" in {k.lower() for k in request.headers.keys()}:
            return httpx.Response(
                401,
                json={
                    "success": False,
                    "error": {
                        "code": "ip_not_whitelisted_for_api_key",
                        "context": {"client_ip": "13.232.100.45"},
                    },
                },
            )
        if request.url.path == "/v2/tickers/BTCUSD":
            return httpx.Response(200, json={"success": True, "result": {"symbol": "BTCUSD", "mark_price": "45300.0"}})
        if request.url.path == "/v2/tickers":
            return httpx.Response(
                200,
                json={"success": True, "result": [{"symbol": "BTCUSD", "contract_type": "perpetual_futures", "underlying_asset_symbol": "BTC", "mark_price": "45300.0"}]},
            )
        return httpx.Response(404, json={"success": False})

    transport = httpx.MockTransport(handler)
    orig_client = httpx.Client
    monkeypatch.setattr(routes_delta.httpx, "Client", lambda *a, **kw: orig_client(transport=transport))
    routes_delta._MARKET_CACHE.clear()

    client, _ = test_client
    headers = _register_and_headers(client)

    # Trigger private sync with non-whitelisted server IP -> clear 401 guidance referencing IP & AlgoHub
    sync_res = client.post(
        "/api/v1/delta/sync",
        headers=headers,
        json={"delta_env": "india_live", "api_key": "k1", "api_secret": "s1", "dry_run": True},
    )
    assert sync_res.status_code == 401
    assert "13.232.100.45" in sync_res.json()["detail"]
    assert "not whitelisted" in sync_res.json()["detail"]

    st = client.get("/api/v1/delta/status", headers=headers).json()
    assert st["connection_status"] == "ERROR"
    assert "13.232.100.45" in str(st["last_error"])

    # Public market data MUST still work immediately afterward without credentials or IP whitelisting!
    pub_ticker = client.get("/api/v1/delta/public/tickers/BTCUSD")
    assert pub_ticker.status_code == 200
    assert pub_ticker.json()["ticker"]["mark_price"] == "45300.0"

    mkt_res = client.get("/api/v1/delta/markets?delta_env=india_live&underlying=BTC&force_refresh=true", headers=headers)
    assert mkt_res.status_code == 200
    assert mkt_res.json()["market_status"] == "CONNECTED"
    assert mkt_res.json()["requires_api_key"] is False
