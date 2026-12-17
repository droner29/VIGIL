import httpx

from backend.exchange.delta import DeltaExchangeClient


def test_full_v2_trade_dna_and_position_guard_isolation_and_workflows(test_client, monkeypatch):
    client, _SessionLocal = test_client

    # Health & readiness
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["allow_production_orders"] is False
    assert h.headers.get("X-Content-Type-Options") == "nosniff"
    assert h.headers.get("X-Frame-Options") == "DENY"
    assert client.get("/api/ready").status_code == 200

    # Mock Delta HTTP calls cleanly inside routes
    live_fills = [
        {
            "id": "df-1",
            "order_id": "do-1",
            "product_id": 27,
            "product_symbol": "BTCUSD",
            "contract_type": "perpetual_futures",
            "side": "buy",
            "size": 100,
            "price": "90000",
            "commission": "2.0",
            "settling_asset_symbol": "USD",
            "role": "taker",
            "fill_type": "normal",
            "created_at": "2026-12-15T10:00:00Z",
        },
        {
            "id": "df-2",
            "order_id": "do-2",
            "product_id": 27,
            "product_symbol": "BTCUSD",
            "contract_type": "perpetual_futures",
            "side": "sell",
            "size": 50,
            "price": "91000",
            "commission": "1.5",
            "settling_asset_symbol": "USD",
            "role": "taker",
            "fill_type": "normal",
            "created_at": "2026-12-16T10:00:00Z",
        },
    ]
    state = {"brackets_created": 0}

    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/v2/products" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": [
                        {
                            "id": 27,
                            "symbol": "BTCUSD",
                            "contract_type": "perpetual_futures",
                            "contract_value": "0.001",
                            "tick_size": "0.5",
                            "settling_asset": {"symbol": "USD"},
                            "quoting_asset": {"symbol": "USD"},
                            "underlying_asset": {"symbol": "BTC"},
                            "is_quanto": False,
                            "state": "live",
                        }
                    ],
                },
            )
        if "/v2/wallet/balances" in url:
            return httpx.Response(200, json={"success": True, "result": [{"asset_symbol": "USD", "balance": "12500.0"}]})
        if "/v2/fills" in url:
            return httpx.Response(200, json={"success": True, "result": live_fills, "meta": {"after": None}})
        if "/v2/positions/margined" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": [
                        {
                            "product_id": 27,
                            "product_symbol": "BTCUSD",
                            "size": 50,
                            "entry_price": "90000",
                            "mark_price": "91200",
                            "unrealized_pnl": "60",
                            "margin": "450",
                        }
                    ],
                },
            )
        if "/v2/tickers/BTCUSD" in url:
            return httpx.Response(200, json={"success": True, "result": {"symbol": "BTCUSD", "mark_price": "91200", "spot_price": "91190"}})
        if "/v2/history/candles" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": [
                        {"time": 1000 + i * 3600, "high": 91500 + i * 10, "low": 90900 + i * 10, "close": 91100 + i * 10}
                        for i in range(10)
                    ],
                },
            )
        if "/v2/orders/bracket" in url and request.method == "POST":
            state["brackets_created"] += 1
            return httpx.Response(200, json={"success": True, "result": {"id": 777001, "state": "open"}})
        if "/v2/orders/bracket" in url and request.method == "PUT":
            return httpx.Response(200, json={"success": True, "result": {"id": 777001, "state": "updated"}})
        if "/v2/orders" in url:
            return httpx.Response(200, json={"success": True, "result": []})
        return httpx.Response(404, json={})

    def patched_factory(timeout: float, _ipv4: bool) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(mock_handler), timeout=timeout)

    monkeypatch.setattr("backend.exchange.delta.client._make_client", patched_factory)
    # Also ensure build_client_for_connection uses patched factory
    orig_init = DeltaExchangeClient.__init__

    def _patched_init(self, *args, **kwargs):
        kwargs.setdefault("client_factory", patched_factory)
        orig_init(self, *args, **kwargs)

    monkeypatch.setattr(DeltaExchangeClient, "__init__", _patched_init)

    # User 1 registers (receives HttpOnly cookie + JWT)
    r1 = client.post(
        "/api/auth/register",
        json={"email": "trader1@vigil.in", "full_name": "Trader One", "password": "StrongPassword#2026"},
    )
    assert r1.status_code == 201
    assert "vigil_session" in r1.cookies
    hdr1 = {"Authorization": f"Bearer {r1.json()['access_token']}"}

    # User 2 registers for isolation checks
    r2 = client.post(
        "/api/auth/register",
        json={"email": "trader2@vigil.in", "full_name": "Trader Two", "password": "StrongPassword#2026"},
    )
    hdr2 = {"Authorization": f"Bearer {r2.json()['access_token']}"}

    # Connect Delta Testnet with secret
    conn_res = client.post(
        "/api/delta/connect",
        headers=hdr1,
        json={
            "environment": "india_testnet",
            "api_key": "TestKeyABCDEF1234",
            "api_secret": "ULTRA_SECRET_DO_NOT_LEAK",
            "dry_run_default": True,
            "verify_now": True,
        },
    )
    assert conn_res.status_code == 200
    body_text = conn_res.text
    assert "ULTRA_SECRET_DO_NOT_LEAK" not in body_text
    assert conn_res.json()["api_key_masked"] == "Test••••1234"
    assert conn_res.json()["connected"] is True

    # Sync Trade DNA fills
    sync_res = client.post("/api/trade-dna/sync", headers=hdr1, json={})
    assert sync_res.status_code == 200
    assert sync_res.json()["sync"]["inserted_fills"] == 2

    dna_summary = client.get("/api/trade-dna/summary?period=all&symbol=BTCUSD", headers=hdr1)
    assert dna_summary.status_code == 200
    assert dna_summary.json()["summary"]["execution_count"] == 2
    assert dna_summary.json()["summary"]["gross_realized_pnl"] == 50.0  # (91000-90000)*50*0.001 = 50.0

    # User 2 sees zero fills
    dna_other = client.get("/api/trade-dna/summary?period=all", headers=hdr2)
    assert dna_other.json()["summary"]["execution_count"] == 0

    # User 1 fetches live positions & cross-user position check fails cleanly for User 2
    pos_res = client.get("/api/positions", headers=hdr1)
    assert pos_res.status_code == 200
    pos = pos_res.json()["positions"][0]
    snap_id = pos["snapshot_id"]
    assert client.get(f"/api/positions/{snap_id}", headers=hdr2).status_code == 403

    # Preview protection
    prev = client.post(
        "/api/guard/preview",
        headers=hdr1,
        json={
            "environment": "india_testnet",
            "product_id": 27,
            "symbol": "BTCUSD",
            "direction": "LONG",
            "size": "50",
            "entry_price": "90000",
            "reference_price": "91200",
            "max_acceptable_loss_usd": "100",
            "trigger_method": "mark_price",
        },
    )
    assert prev.status_code == 200
    p_data = prev.json()
    assert p_data["is_valid"] is True

    # Submit dry-run bracket first
    dry_b = client.post(
        "/api/guard/brackets",
        headers=hdr1,
        json={
            "environment": "india_testnet",
            "preview_id": p_data["preview_id"],
            "product_id": 27,
            "symbol": "BTCUSD",
            "expected_direction": "LONG",
            "expected_size": "50",
            "stop_trigger_price": p_data["stop_trigger_price"],
            "take_profit_trigger_price": p_data["take_profit_trigger_price"],
            "stop_order_type": "market_order",
            "take_profit_order_type": "limit_order",
            "take_profit_limit_price": p_data["take_profit_limit_price"],
            "trigger_method": "mark_price",
            "whole_position_ack": True,
            "dry_run": True,
            "snapshot_at": pos["snapshot_at"],
        },
    )
    assert dry_b.status_code == 200
    assert dry_b.json()["bracket"]["status"] == "DRY_RUN_VALIDATED"
    assert state["brackets_created"] == 0

    # Turn off dry-run default on connection for testnet execution, then submit & edit bracket on Testnet
    client.post(
        "/api/delta/connect",
        headers=hdr1,
        json={"environment": "india_testnet", "dry_run_default": False, "verify_now": False},
    )
    live_b = client.post(
        "/api/guard/brackets",
        headers=hdr1,
        json={
            "environment": "india_testnet",
            "product_id": 27,
            "symbol": "BTCUSD",
            "expected_direction": "LONG",
            "expected_size": "50",
            "stop_trigger_price": p_data["stop_trigger_price"],
            "take_profit_trigger_price": p_data["take_profit_trigger_price"],
            "stop_order_type": "market_order",
            "take_profit_order_type": "limit_order",
            "take_profit_limit_price": p_data["take_profit_limit_price"],
            "trigger_method": "mark_price",
            "whole_position_ack": True,
            "dry_run": False,
            "snapshot_at": pos["snapshot_at"],
        },
    )
    assert live_b.status_code == 200
    assert state["brackets_created"] == 1
    b_id = live_b.json()["bracket"]["id"]
    ex_id = int(live_b.json()["bracket"]["exchange_order_id"])

    edit_b = client.put(
        f"/api/guard/brackets/{b_id}",
        headers=hdr1,
        json={
            "exchange_order_id": ex_id,
            "product_id": 27,
            "symbol": "BTCUSD",
            "expected_direction": "LONG",
            "stop_trigger_price": p_data["stop_trigger_price"],
            "take_profit_trigger_price": p_data["take_profit_trigger_price"],
            "stop_order_type": "market_order",
            "take_profit_order_type": "limit_order",
            "take_profit_limit_price": p_data["take_profit_limit_price"],
            "trigger_method": "mark_price",
            "dry_run": False,
        },
    )
    assert edit_b.status_code == 200
    assert edit_b.json()["updated"] is True

    # Audit & Business Impact distinguish simulated vs real
    audit = client.get("/api/audit", headers=hdr1).json()["events"]
    assert any(ev["is_simulation"] is True for ev in audit)
    assert any(ev["is_simulation"] is False for ev in audit)

    impact = client.get("/api/business-impact", headers=hdr1).json()["measured_product_usage"]
    assert impact["fills_ingested"] == 2
    assert impact["dry_run_brackets_validated"] == 1
    assert impact["live_or_testnet_brackets_confirmed"] == 1

    # Disconnect wipes credentials
    disc = client.delete("/api/delta/disconnect", headers=hdr1)
    assert disc.status_code == 200
    assert client.get("/api/delta/status", headers=hdr1).json()["has_credentials"] is False

