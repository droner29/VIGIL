import hashlib
import hmac
import json
import logging

import httpx
import pytest

from backend.config.logging import StructuredJsonFormatter, redact_sensitive
from backend.exchange.delta import (
    DELTA_ENV_URLS,
    BracketLegSpec,
    DeltaAPIError,
    DeltaBracketCreateRequest,
    DeltaExchangeClient,
    build_canonical_prehash,
    build_query_string,
    sign_delta_request,
)
from backend.security.crypto import (
    decrypt_secret,
    encrypt_secret,
    hash_password_argon2,
    mask_api_key,
    verify_password_any,
)


def test_delta_canonical_signing_matches_spec():
    qs = build_query_string({"page_size": 50, "start_time": 1700000000000000})
    assert qs == "?page_size=50&start_time=1700000000000000"

    body = json.dumps({"product_id": 27, "bracket_stop_trigger_method": "mark_price"}, separators=(",", ":"))
    headers, returned_qs = sign_delta_request(
        api_key="test_key_123",
        api_secret="super_secret_456",
        method="POST",
        path="/v2/orders/bracket",
        params={"foo": "bar"},
        body_str=body,
        timestamp="1730000000",
    )
    assert returned_qs == "?foo=bar"
    expected_prehash = build_canonical_prehash("POST", "1730000000", "/v2/orders/bracket", "?foo=bar", body)
    expected_sig = hmac.new(b"super_secret_456", expected_prehash.encode("utf-8"), hashlib.sha256).hexdigest()
    assert headers["signature"] == expected_sig
    assert headers["api-key"] == "test_key_123"
    assert headers["timestamp"] == "1730000000"
    assert "User-Agent" in headers


def test_delta_environment_separation():
    assert DELTA_ENV_URLS["india_testnet"] == "https://cdn-ind.testnet.deltaex.org"
    assert DELTA_ENV_URLS["india_live"] == "https://api.india.delta.exchange"


def test_delta_post_timeout_never_blindly_retries_and_marks_unknown_outcome():
    calls = {"count": 0}

    def timeout_transport(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ReadTimeout("Timed out reading socket", request=request)

    def factory(timeout: float, _ipv4: bool) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(timeout_transport), timeout=timeout)

    client = DeltaExchangeClient(
        delta_env="india_testnet",
        api_key="k",
        api_secret="s",
        client_factory=factory,
    )
    req = DeltaBracketCreateRequest(
        product_id=27,
        stop_loss_order=BracketLegSpec(order_type="market_order", stop_price="85000"),
        take_profit_order=BracketLegSpec(order_type="limit_order", stop_price="96000", limit_price="96000"),
        bracket_stop_trigger_method="mark_price",
    )
    with pytest.raises(DeltaAPIError) as exc_info:
        client.place_bracket_order(req)

    assert calls["count"] == 1
    assert exc_info.value.is_unknown_outcome is True
    assert exc_info.value.error_code == "unknown_order_outcome_timeout"


def test_delta_ip_whitelist_and_429_handling():
    attempts = {"count": 0}

    def mock_handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if "/v2/fills" in str(request.url) and attempts["count"] == 1:
            return httpx.Response(
                429,
                headers={"X-RATE-LIMIT-RESET": "0"},
                json={"success": False, "error": {"code": "rate_limit_exceeded"}},
            )
        if "/v2/wallet/balances" in str(request.url):
            return httpx.Response(
                401,
                json={
                    "success": False,
                    "error": {
                        "code": "ip_not_whitelisted_for_api_key",
                        "context": {"client_ip": "152.67.10.22"},
                    },
                },
            )
        return httpx.Response(200, json={"success": True, "result": [{"id": "f1"}], "meta": {"after": None}})

    def factory(timeout: float, _ipv4: bool) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(mock_handler), timeout=timeout)

    client = DeltaExchangeClient("india_live", "k", "s", client_factory=factory)
    fills_res = client.get_fills_page(page_size=50)
    assert attempts["count"] == 2
    assert fills_res["result"][0]["id"] == "f1"

    with pytest.raises(DeltaAPIError) as exc:
        client.get_wallet_balances()
    assert exc.value.status_code == 401
    assert exc.value.client_ip == "152.67.10.22"


def test_aes256_gcm_vault_argon2_and_log_redaction():
    ct, nonce = encrypt_secret("delta_secret_value_999", aad="user-42")
    assert "delta_secret_value_999" not in ct
    assert decrypt_secret(ct, nonce, aad="user-42") == "delta_secret_value_999"
    with pytest.raises(Exception):
        decrypt_secret(ct, nonce, aad="wrong-user")

    assert mask_api_key("X0PKM7438WHHaXKxeAIA7kaADLNR3i") == "X0PK••••NR3i"

    hashed = hash_password_argon2("StrongPass#2026")
    assert hashed.startswith("$argon2")
    assert verify_password_any("StrongPass#2026", hashed) is True
    assert verify_password_any("wrong", hashed) is False

    scrubbed = redact_sensitive({"api_secret": "abc", "signature": "xyz", "msg": "Bearer secretToken123", "symbol": "BTCUSD"})
    assert scrubbed["api_secret"] == "[REDACTED]"
    assert scrubbed["signature"] == "[REDACTED]"
    assert "secretToken123" not in scrubbed["msg"]
    assert scrubbed["symbol"] == "BTCUSD"

    rec = logging.LogRecord("vigil.test", logging.INFO, "", 1, "Connected user", (), None)
    rec.extra_fields = {"api_key": "KEY12345"}
    formatted = StructuredJsonFormatter().format(rec)
    assert "KEY12345" not in formatted

