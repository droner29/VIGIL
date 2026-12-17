from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi import HTTPException

from backend.database.models import User
from backend.database.models_delta import ExchangeConnection
from backend.exchange.delta import DeltaExchangeClient
from backend.position_guard import (
    RiskCalculationInput,
    calculate_protection_plan,
    snap_to_tick,
    submit_bracket_protection,
)


def _make_user_and_conn(db, env="india_testnet", dry_run=True):
    user = User(email="guard@vigil.in", full_name="Guard Tester", password_hash="x")
    db.add(user)
    db.commit()
    db.refresh(user)
    conn = ExchangeConnection(
        user_id=user.id,
        environment=env,
        dry_run_default=dry_run,
        status="AUTHENTICATED",
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)
    return user, conn


def test_decimal_risk_calculations_long_and_short():
    assert snap_to_tick(Decimal("94123.74"), Decimal("0.5")) == Decimal("94123.5")
    assert snap_to_tick(Decimal("12.346"), Decimal("0.01")) == Decimal("12.35")

    long_plan = calculate_protection_plan(
        RiskCalculationInput(
            symbol="BTCUSD",
            product_id=27,
            direction="LONG",
            size=Decimal("200"),
            entry_price=Decimal("90000"),
            reference_price=Decimal("91000"),
            contract_value=Decimal("0.001"),
            tick_size=Decimal("0.5"),
            max_acceptable_loss_usd=Decimal("400"),
            volatility_pct=Decimal("48"),
            stop_order_type="limit_order",
        )
    )
    assert long_plan.is_valid is True
    assert long_plan.stop_trigger_price < Decimal("91000") < long_plan.take_profit_trigger_price
    assert long_plan.stop_limit_price is not None and long_plan.stop_limit_price <= long_plan.stop_trigger_price
    assert long_plan.stop_trigger_price % Decimal("0.5") == Decimal("0")
    assert long_plan.risk_reward_ratio >= Decimal("1.5")

    short_plan = calculate_protection_plan(
        RiskCalculationInput(
            symbol="BTCUSD",
            product_id=27,
            direction="SHORT",
            size=Decimal("200"),
            entry_price=Decimal("91000"),
            reference_price=Decimal("90500"),
            contract_value=Decimal("0.001"),
            tick_size=Decimal("0.5"),
            max_acceptable_loss_usd=Decimal("300"),
        )
    )
    assert short_plan.is_valid is True
    assert short_plan.take_profit_trigger_price < Decimal("90500") < short_plan.stop_trigger_price


def test_stale_drift_duplicate_bracket_and_timeout_reconciliation(test_client):
    _client, SessionLocal = test_client
    db = SessionLocal()
    user, conn = _make_user_and_conn(db, env="india_testnet", dry_run=False)

    state = {"live_size": 200, "open_orders": [], "post_behavior": "confirm", "post_calls": 0}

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
        if "/v2/positions/margined" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": [
                        {
                            "product_id": 27,
                            "product_symbol": "BTCUSD",
                            "size": state["live_size"],
                            "entry_price": "90000",
                            "mark_price": "91000",
                            "unrealized_pnl": "200",
                            "margin": "900",
                        }
                    ],
                },
            )
        if "/v2/orders/bracket" in url and request.method == "POST":
            state["post_calls"] += 1
            if state["post_behavior"] == "timeout_landed":
                state["open_orders"] = [{"id": 88123, "product_id": 27, "bracket_stop_loss_price": "89000"}]
                raise httpx.ReadTimeout("Simulated network timeout", request=request)
            return httpx.Response(200, json={"success": True, "result": {"id": 99001, "state": "open"}})
        if "/v2/orders" in url:
            return httpx.Response(200, json={"success": True, "result": state["open_orders"]})
        return httpx.Response(404, json={})

    client = DeltaExchangeClient(
        "india_testnet",
        "k",
        "s",
        client_factory=lambda t, _ipv4: httpx.Client(transport=httpx.MockTransport(handler), timeout=t),
    )

    # 1. Whole-position acknowledgment required
    with pytest.raises(HTTPException) as e1:
        submit_bracket_protection(
            db,
            connection=conn,
            client=client,
            product_id=27,
            symbol="BTCUSD",
            expected_direction="LONG",
            expected_size=Decimal("200"),
            stop_trigger=Decimal("89500"),
            take_profit_trigger=Decimal("94000"),
            stop_order_type="market_order",
            take_profit_order_type="limit_order",
            stop_limit_price=None,
            take_profit_limit_price=Decimal("94000"),
            trigger_method="mark_price",
            whole_position_ack=False,
            requested_dry_run=True,
            confirm_production_live=False,
        )
    assert e1.value.status_code == 400

    # 2. Stale position snapshot rejected (>15s)
    with pytest.raises(HTTPException) as e2:
        submit_bracket_protection(
            db,
            connection=conn,
            client=client,
            product_id=27,
            symbol="BTCUSD",
            expected_direction="LONG",
            expected_size=Decimal("200"),
            stop_trigger=Decimal("89500"),
            take_profit_trigger=Decimal("94000"),
            stop_order_type="market_order",
            take_profit_order_type="limit_order",
            stop_limit_price=None,
            take_profit_limit_price=Decimal("94000"),
            trigger_method="mark_price",
            whole_position_ack=True,
            requested_dry_run=True,
            confirm_production_live=False,
            snapshot_at=datetime.now(timezone.utc) - timedelta(seconds=60),
        )
    assert e2.value.status_code == 409

    # 3. Drifted live position size rejected
    state["live_size"] = 250
    with pytest.raises(HTTPException) as e3:
        submit_bracket_protection(
            db,
            connection=conn,
            client=client,
            product_id=27,
            symbol="BTCUSD",
            expected_direction="LONG",
            expected_size=Decimal("200"),
            stop_trigger=Decimal("89500"),
            take_profit_trigger=Decimal("94000"),
            stop_order_type="market_order",
            take_profit_order_type="limit_order",
            stop_limit_price=None,
            take_profit_limit_price=Decimal("94000"),
            trigger_method="mark_price",
            whole_position_ack=True,
            requested_dry_run=True,
            confirm_production_live=False,
        )
    assert e3.value.status_code == 409
    state["live_size"] = 200

    # 4. Dry-run never calls POST /v2/orders/bracket
    dry_res = submit_bracket_protection(
        db,
        connection=conn,
        client=client,
        product_id=27,
        symbol="BTCUSD",
        expected_direction="LONG",
        expected_size=Decimal("200"),
        stop_trigger=Decimal("89500"),
        take_profit_trigger=Decimal("94000"),
        stop_order_type="market_order",
        take_profit_order_type="limit_order",
        stop_limit_price=None,
        take_profit_limit_price=Decimal("94000"),
        trigger_method="mark_price",
        whole_position_ack=True,
        requested_dry_run=True,
        confirm_production_live=False,
        client_order_id="cid-dry-1",
    )
    assert dry_res["bracket"]["status"] == "DRY_RUN_VALIDATED"
    assert state["post_calls"] == 0

    # 5. Timeout reconciles active bracket without blind retry
    state["post_behavior"] = "timeout_landed"
    rec_res = submit_bracket_protection(
        db,
        connection=conn,
        client=client,
        product_id=27,
        symbol="BTCUSD",
        expected_direction="LONG",
        expected_size=Decimal("200"),
        stop_trigger=Decimal("89500"),
        take_profit_trigger=Decimal("94000"),
        stop_order_type="market_order",
        take_profit_order_type="limit_order",
        stop_limit_price=None,
        take_profit_limit_price=Decimal("94000"),
        trigger_method="mark_price",
        whole_position_ack=True,
        requested_dry_run=False,
        confirm_production_live=False,
        client_order_id="cid-live-timeout-1",
    )
    assert state["post_calls"] == 1
    assert rec_res["reconciled"] is True
    assert rec_res["bracket"]["exchange_order_id"] == "88123"
    assert rec_res["bracket"]["status"] == "ACTIVE_RECONCILED"

    # 6. Subsequent create blocked because an active bracket now exists on Delta
    with pytest.raises(HTTPException) as e_dup:
        submit_bracket_protection(
            db,
            connection=conn,
            client=client,
            product_id=27,
            symbol="BTCUSD",
            expected_direction="LONG",
            expected_size=Decimal("200"),
            stop_trigger=Decimal("89500"),
            take_profit_trigger=Decimal("94000"),
            stop_order_type="market_order",
            take_profit_order_type="limit_order",
            stop_limit_price=None,
            take_profit_limit_price=Decimal("94000"),
            trigger_method="mark_price",
            whole_position_ack=True,
            requested_dry_run=False,
            confirm_production_live=False,
            client_order_id="cid-second-2",
        )
    assert e_dup.value.status_code == 409

    db.close()

