import httpx

from backend.database.models import User
from backend.database.models_delta import DeltaFill, ExchangeConnection, FillSyncState
from backend.exchange.delta import DeltaExchangeClient
from backend.security.crypto import encrypt_secret
from backend.trade_dna.analytics import compute_trade_dna_summary
from backend.trade_dna.ingestion import sync_connection_fills
from backend.trade_dna.insights import generate_and_persist_insights


def test_fills_cursor_pagination_deduplication_and_insights(test_client):
    _client, SessionLocal = test_client
    db = SessionLocal()

    user = User(email="dna@vigil.in", full_name="DNA Tester", password_hash="x")
    db.add(user)
    db.commit()
    db.refresh(user)

    ct_k, n_k = encrypt_secret("test_key", aad=user.id)
    ct_s, n_s = encrypt_secret("test_secret", aad=user.id)
    conn = ExchangeConnection(
        user_id=user.id,
        environment="india_testnet",
        api_key_masked="test••••key",
        encrypted_api_key=ct_k,
        key_nonce_api_key=n_k,
        encrypted_api_secret=ct_s,
        key_nonce_api_secret=n_s,
        status="AUTHENTICATED",
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)

    # 55 fills split across 2 cursor pages (50 + 5), with multiple losing taker fills
    page1_fills = []
    base_ts = 1760000000000000  # microseconds
    for i in range(50):
        is_buy = (i % 2 == 0)
        px = "60000" if is_buy else "59000"
        page1_fills.append(
            {
                "id": f"fill-{i}",
                "order_id": f"ord-{i}",
                "product_id": 27,
                "product_symbol": "BTCUSD",
                "contract_type": "perpetual_futures",
                "side": "buy" if is_buy else "sell",
                "size": 10,
                "price": px,
                "order_price": "59500",
                "commission": "2.5",
                "settling_asset_symbol": "USD",
                "role": "taker",
                "fill_type": "normal",
                "created_at": str(base_ts + i * 1_000_000),
            }
        )
    page2_fills = []
    for i in range(50, 55):
        page2_fills.append(
            {
                "id": f"fill-{i}",
                "order_id": f"ord-{i}",
                "product_id": 27,
                "product_symbol": "BTCUSD",
                "contract_type": "perpetual_futures",
                "side": "sell" if i == 54 else "buy",
                "size": 10,
                "price": "58000",
                "commission": "3.0",
                "settling_asset_symbol": "USD",
                "role": "taker",
                "fill_type": "liquidation" if i == 54 else "normal",
                "created_at": str(base_ts + i * 1_000_000),
            }
        )

    recorded_queries = []

    def handler(request: httpx.Request) -> httpx.Response:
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
        if "/v2/fills" in url:
            recorded_queries.append(dict(request.url.params))
            after = request.url.params.get("after")
            if after == "cursor-page-2":
                return httpx.Response(200, json={"success": True, "result": page2_fills, "meta": {"after": None}})
            return httpx.Response(200, json={"success": True, "result": page1_fills, "meta": {"after": "cursor-page-2"}})
        return httpx.Response(404, json={})

    client = DeltaExchangeClient(
        "india_testnet",
        "k",
        "s",
        client_factory=lambda t, _ipv4: httpx.Client(transport=httpx.MockTransport(handler), timeout=t),
    )

    res1 = sync_connection_fills(db, conn, client)
    assert res1["inserted_fills"] == 55
    assert res1["pages_fetched"] == 2
    assert db.query(DeltaFill).filter(DeltaFill.connection_id == conn.id).count() == 55

    # Second incremental sync uses microsecond start_time with overlap and skips duplicates cleanly
    res2 = sync_connection_fills(db, conn, client)
    assert res2["inserted_fills"] == 0
    assert res2["duplicates_skipped"] == 55
    assert db.query(DeltaFill).filter(DeltaFill.connection_id == conn.id).count() == 55
    assert any("start_time" in q for q in recorded_queries)
    state = db.query(FillSyncState).filter(FillSyncState.connection_id == conn.id).first()
    assert state is not None and state.last_fill_timestamp_us == base_ts + 54_000_000

    summary = compute_trade_dna_summary(db, user.id, period="all", connection_id=conn.id)
    assert summary["summary"]["execution_count"] == 55
    assert summary["summary"]["taker_share_pct"] == 100.0
    assert summary["summary"]["liquidation_events"] == 1
    assert summary["summary"]["max_loss_streak"] >= 3

    insights = generate_and_persist_insights(db, user.id, summary, connection_id=conn.id)
    codes = {ins["insight_code"] for ins in insights}
    assert "TAKER_FEE_DOMINANCE" in codes
    assert "LIQUIDATION_ACTIVITY_DETECTED" in codes
    assert "CONSECUTIVE_LOSS_STREAK" in codes
    for ins in insights:
        assert len(ins["evidence_refs"]) >= 1

    db.close()

