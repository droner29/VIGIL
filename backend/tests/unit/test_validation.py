import pandas as pd
import pytest

from backend.validation.validators import validate_and_normalize_dataframe


def test_market_validation_sorts_deduplicates_and_rejects_bad_ohlc():
    df = pd.DataFrame(
        [
            {"timestamp": "2026-01-02T09:20:00Z", "open": 24000, "high": 24050, "low": 23980, "close": 24020, "volume": 1000},
            {"timestamp": "2026-01-02T09:15:00Z", "open": 23950, "high": 24010, "low": 23940, "close": 24000, "volume": 1200},
            {"timestamp": "2026-01-02T09:15:00Z", "open": 23950, "high": 24010, "low": 23940, "close": 24000, "volume": 1200},
            # Invalid high < low
            {"timestamp": "2026-01-02T09:25:00Z", "open": 24010, "high": 23900, "low": 24000, "close": 23950, "volume": 500},
        ]
    )
    clean_df, report = validate_and_normalize_dataframe(df, dataset_type="market")
    assert report.accepted_rows == 2
    assert report.duplicate_rows == 1
    assert report.invalid_rows == 1
    assert report.sorted_chronologically is True
    assert clean_df["timestamp"].iloc[0] < clean_df["timestamp"].iloc[1]


def test_options_expiry_isolation_and_contract_validation():
    df = pd.DataFrame(
        [
            {
                "timestamp": "2026-01-02T09:15:00Z",
                "symbol": "NIFTY26JAN24500CE",
                "expiry_date": "2026-01-29",
                "strike": 24500,
                "option_type": "CE",
                "open": 120,
                "high": 125,
                "low": 115,
                "close": 122,
                "volume": 5000,
            },
            {
                "timestamp": "2026-01-02T09:15:00Z",
                "symbol": "NIFTY26FEB24500CE",
                "expiry_date": "2026-02-26",
                "strike": 24500,
                "option_type": "CE",
                "open": 220,
                "high": 225,
                "low": 215,
                "close": 221,
                "volume": 3000,
            },
        ]
    )
    _, report_warn = validate_and_normalize_dataframe(df, dataset_type="market", require_single_expiry=False)
    assert report_warn.valid is True
    assert len(report_warn.distinct_expiries) == 2
    assert any("expiries" in w.lower() for w in report_warn.warnings)

    _, report_strict = validate_and_normalize_dataframe(df, dataset_type="market", require_single_expiry=True)
    assert report_strict.valid is False

