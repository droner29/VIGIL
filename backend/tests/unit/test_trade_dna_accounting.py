from decimal import Decimal

from backend.trade_dna.accounting import (
    FillAccountingInput,
    ProductSpec,
    reconstruct_fills_accounting,
)


def test_linear_perp_scale_in_and_partial_exit_hand_calculated():
    spec = ProductSpec(
        product_id=27,
        symbol="BTCUSD",
        contract_type="perpetual_futures",
        contract_value=Decimal("0.001"),
        tick_size=Decimal("0.5"),
        settling_asset="USD",
        quoting_asset="USD",
        underlying_asset="BTC",
        is_quanto=False,
    )
    fills = [
        FillAccountingInput("f1", 27, "BTCUSD", "buy", Decimal("100"), Decimal("50000"), Decimal("2.5"), 1000),
        FillAccountingInput("f2", 27, "BTCUSD", "buy", Decimal("100"), Decimal("52000"), Decimal("2.6"), 2000),
        FillAccountingInput("f3", 27, "BTCUSD", "sell", Decimal("150"), Decimal("55000"), Decimal("4.125"), 3000),
    ]
    out = reconstruct_fills_accounting(fills, {27: spec})

    assert out["f1"].accounting_status == "VALIDATED"
    assert out["f1"].reconstructed_gross_pnl == Decimal("0")
    assert out["f1"].net_pnl == Decimal("-2.50000000")
    assert out["f1"].resulting_position_size == Decimal("100")

    assert out["f2"].resulting_position_size == Decimal("200")

    # (55000-50000)*100*0.001 + (55000-52000)*50*0.001 = 500 + 150 = 650
    assert out["f3"].reconstructed_gross_pnl == Decimal("650.00000000")
    assert out["f3"].net_pnl == Decimal("645.87500000")
    assert out["f3"].resulting_position_size == Decimal("50")


def test_short_position_and_single_fill_reversal():
    spec = ProductSpec(
        product_id=101,
        symbol="ETHUSD",
        contract_type="perpetual_futures",
        contract_value=Decimal("0.01"),
        tick_size=Decimal("0.05"),
        settling_asset="USD",
        quoting_asset="USD",
        underlying_asset="ETH",
    )
    fills = [
        FillAccountingInput("r1", 101, "ETHUSD", "sell", Decimal("40"), Decimal("3000"), Decimal("1.0"), 100),
        FillAccountingInput("r2", 101, "ETHUSD", "buy", Decimal("100"), Decimal("2800"), Decimal("2.0"), 200),
        FillAccountingInput("r3", 101, "ETHUSD", "sell", Decimal("60"), Decimal("2900"), Decimal("1.5"), 300),
    ]
    out = reconstruct_fills_accounting(fills, {101: spec})

    assert out["r1"].resulting_position_size == Decimal("-40")
    # Reversal closes 40 short: (3000 - 2800) * 40 * 0.01 = 80; opens +60 long @ 2800
    assert out["r2"].reconstructed_gross_pnl == Decimal("80.00000000")
    assert out["r2"].net_pnl == Decimal("78.00000000")
    assert out["r2"].resulting_position_size == Decimal("60")
    # Closes remaining 60 long: (2900 - 2800) * 60 * 0.01 = 60
    assert out["r3"].reconstructed_gross_pnl == Decimal("60.00000000")
    assert out["r3"].resulting_position_size == Decimal("0")


def test_inverse_future_and_explicit_unsupported_quanto():
    inv_spec = ProductSpec(
        product_id=501,
        symbol="BTCUSD_INV",
        contract_type="futures",
        contract_value=Decimal("1"),
        tick_size=Decimal("0.5"),
        settling_asset="BTC",
        quoting_asset="USD",
        underlying_asset="BTC",
    )
    quanto_spec = ProductSpec(
        product_id=999,
        symbol="ETH_QUANTO",
        contract_type="perpetual_futures",
        contract_value=Decimal("1"),
        tick_size=Decimal("0.05"),
        settling_asset="BTC",
        quoting_asset="USD",
        underlying_asset="ETH",
        is_quanto=True,
    )
    fills = [
        FillAccountingInput("i1", 501, "BTCUSD_INV", "buy", Decimal("10000"), Decimal("50000"), Decimal("0.001"), 100),
        FillAccountingInput("i2", 501, "BTCUSD_INV", "sell", Decimal("10000"), Decimal("100000"), Decimal("0.001"), 200),
        FillAccountingInput("q1", 999, "ETH_QUANTO", "buy", Decimal("10"), Decimal("3000"), Decimal("0.5"), 300),
    ]
    out = reconstruct_fills_accounting(fills, {501: inv_spec, 999: quanto_spec})

    # 10000 * (1/50000 - 1/100000) = 0.1 BTC
    assert out["i2"].accounting_mode == "INVERSE_FIFO"
    assert out["i2"].accounting_status == "VALIDATED"
    assert out["i2"].reconstructed_gross_pnl == Decimal("0.10000000")
    assert out["i2"].net_pnl == Decimal("0.09900000")

    assert out["q1"].accounting_status == "UNSUPPORTED"
    assert out["q1"].reconstructed_gross_pnl is None
    assert out["q1"].net_pnl is None

