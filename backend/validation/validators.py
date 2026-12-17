from dataclasses import dataclass, field
from io import BytesIO
from typing import Any, Dict, List, Literal, Optional, Tuple

import numpy as np
import pandas as pd


DatasetType = Literal["market", "trade", "extended_trade", "execution"]


@dataclass
class ValidationReport:
    dataset_type: str
    valid: bool
    total_rows: int
    accepted_rows: int
    duplicate_rows: int
    missing_value_rows: int
    invalid_rows: int
    sorted_chronologically: bool
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    preview_rows: List[Dict[str, Any]] = field(default_factory=list)
    distinct_expiries: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dataset_type": self.dataset_type,
            "valid": self.valid,
            "total_rows": self.total_rows,
            "accepted_rows": self.accepted_rows,
            "duplicate_rows": self.duplicate_rows,
            "missing_value_rows": self.missing_value_rows,
            "invalid_rows": self.invalid_rows,
            "sorted_chronologically": self.sorted_chronologically,
            "warnings": self.warnings,
            "errors": self.errors,
            "preview_rows": self.preview_rows,
            "distinct_expiries": self.distinct_expiries,
        }


REQUIRED_COLUMNS: Dict[str, List[str]] = {
    "market": ["timestamp", "open", "high", "low", "close", "volume"],
    "trade": ["timestamp", "trade_return"],
    "extended_trade": [
        "trade_id",
        "strategy_id",
        "timestamp",
        "symbol",
        "side",
        "quantity",
        "entry_price",
        "exit_price",
        "gross_pnl",
        "net_pnl",
        "trade_return",
        "fees",
        "slippage",
    ],
    "execution": [
        "event_id",
        "strategy_id",
        "order_id",
        "timestamp",
        "event_type",
        "requested_quantity",
        "filled_quantity",
        "execution_price",
        "latency_ms",
        "rejection_reason",
    ],
}


def load_dataframe_from_bytes(content: bytes, filename: str) -> pd.DataFrame:
    lower = filename.lower()
    if lower.endswith(".parquet") or lower.endswith(".pq"):
        return pd.read_parquet(BytesIO(content))
    if lower.endswith(".csv"):
        return pd.read_csv(BytesIO(content))
    raise ValueError(f"Unsupported file format for '{filename}'. Only .csv and .parquet are supported.")


def detect_dataset_type(df: pd.DataFrame) -> DatasetType:
    cols = {c.strip().lower() for c in df.columns}
    if {"open", "high", "low", "close", "volume"}.issubset(cols):
        return "market"
    if {"order_id", "event_type", "requested_quantity", "filled_quantity"}.issubset(cols):
        return "execution"
    if {"trade_id", "entry_price", "exit_price", "net_pnl"}.issubset(cols):
        return "extended_trade"
    if {"timestamp", "trade_return"}.issubset(cols):
        return "trade"
    raise ValueError("Unable to infer dataset type from columns: " + ", ".join(sorted(cols)))


def _parse_timestamps(series: pd.Series) -> Tuple[pd.Series, int]:
    parsed = pd.to_datetime(series, utc=True, errors="coerce")
    invalid_count = int(parsed.isna().sum())
    return parsed, invalid_count


def validate_and_normalize_dataframe(
    df: pd.DataFrame,
    dataset_type: Optional[DatasetType] = None,
    require_single_expiry: bool = False,
) -> Tuple[pd.DataFrame, ValidationReport]:
    if df.empty:
        return df.copy(), ValidationReport(
            dataset_type=dataset_type or "unknown",
            valid=False,
            total_rows=0,
            accepted_rows=0,
            duplicate_rows=0,
            missing_value_rows=0,
            invalid_rows=0,
            sorted_chronologically=True,
            errors=["Uploaded dataset is empty."],
        )

    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]

    inferred_type: DatasetType = dataset_type or detect_dataset_type(df)
    required = REQUIRED_COLUMNS[inferred_type]
    missing_cols = [c for c in required if c not in df.columns]
    if missing_cols:
        return df, ValidationReport(
            dataset_type=inferred_type,
            valid=False,
            total_rows=len(df),
            accepted_rows=0,
            duplicate_rows=0,
            missing_value_rows=0,
            invalid_rows=len(df),
            sorted_chronologically=False,
            errors=[f"Missing required columns for {inferred_type}: {', '.join(missing_cols)}"],
        )

    total_rows = len(df)
    warnings: List[str] = []
    errors: List[str] = []

    parsed_ts, invalid_ts = _parse_timestamps(df["timestamp"])
    df["timestamp"] = parsed_ts
    if invalid_ts > 0:
        errors.append(f"{invalid_ts} row(s) have unparseable timestamps.")

    non_nullable = [c for c in required if c != "rejection_reason"]
    missing_mask = df[non_nullable].isna().any(axis=1)
    missing_value_rows = int(missing_mask.sum())
    if missing_value_rows > 0:
        warnings.append(f"Removed {missing_value_rows} row(s) with missing required values.")

    df = df.loc[~missing_mask].copy()

    invalid_rows = invalid_ts
    distinct_expiries: List[str] = []

    if inferred_type == "market":
        numeric_cols = ["open", "high", "low", "close", "volume"]
        for opt_num in ["strike", "implied_volatility", "open_interest", "bid_ask_spread", "india_vix"]:
            if opt_num in df.columns:
                numeric_cols.append(opt_num)
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        bad_num = df[["open", "high", "low", "close", "volume"]].isna().any(axis=1)
        bad_ohlc = (
            (df["open"] <= 0)
            | (df["high"] <= 0)
            | (df["low"] <= 0)
            | (df["close"] <= 0)
            | (df["volume"] < 0)
            | (df["high"] < df["low"])
            | (df["high"] < df["open"])
            | (df["high"] < df["close"])
            | (df["low"] > df["open"])
            | (df["low"] > df["close"])
        )
        bad_mask = bad_num | bad_ohlc
        bad_count = int(bad_mask.sum())
        if bad_count > 0:
            invalid_rows += bad_count
            errors.append(f"{bad_count} market bar(s) violate positive price or OHLC envelope constraints.")
            df = df.loc[~bad_mask].copy()

        # Options validation if option columns present
        if "option_type" in df.columns or "expiry_date" in df.columns or "strike" in df.columns:
            if "option_type" in df.columns:
                df["option_type"] = df["option_type"].fillna("").astype(str).str.strip().str.upper()
                bad_opt = ~df["option_type"].isin(["", "CE", "PE"])
                if bad_opt.any():
                    cnt = int(bad_opt.sum())
                    invalid_rows += cnt
                    errors.append(f"{cnt} row(s) have invalid option_type (must be CE or PE).")
                    df = df.loc[~bad_opt].copy()
            if "expiry_date" in df.columns:
                df["expiry_date"] = df["expiry_date"].fillna("").astype(str).str.strip()
                expiries = sorted({e for e in df["expiry_date"].tolist() if e})
                distinct_expiries = expiries
                if len(expiries) > 1:
                    msg = (
                        f"Multiple option expiries detected ({', '.join(expiries[:5])}). "
                        "Expiries are isolated per contract and never merged into one continuous series."
                    )
                    if require_single_expiry:
                        errors.append(msg)
                    else:
                        warnings.append(msg)
            if "strike" in df.columns:
                df["strike"] = df["strike"].fillna(0.0)
                bad_strike = df["strike"] < 0
                if bad_strike.any():
                    cnt = int(bad_strike.sum())
                    invalid_rows += cnt
                    errors.append(f"{cnt} row(s) have negative strike prices.")
                    df = df.loc[~bad_strike].copy()

        dedup_cols = [c for c in ["timestamp", "symbol", "expiry_date", "strike", "option_type"] if c in df.columns]
    elif inferred_type in ("trade", "extended_trade"):
        df["trade_return"] = pd.to_numeric(df["trade_return"], errors="coerce")
        bad_ret = df["trade_return"].isna() | ~np.isfinite(df["trade_return"])
        if bad_ret.any():
            cnt = int(bad_ret.sum())
            invalid_rows += cnt
            errors.append(f"{cnt} trade row(s) have invalid trade_return.")
            df = df.loc[~bad_ret].copy()
        if inferred_type == "extended_trade":
            for col in ["quantity", "entry_price", "exit_price", "gross_pnl", "net_pnl", "fees", "slippage"]:
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
            dedup_cols = ["trade_id"]
        else:
            dedup_cols = ["timestamp", "trade_return"]
    else:
        for col in ["requested_quantity", "filled_quantity", "execution_price", "latency_ms"]:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
        dedup_cols = ["event_id"]

    before_dedup = len(df)
    df = df.drop_duplicates(subset=dedup_cols, keep="first").copy()
    duplicate_rows = before_dedup - len(df)
    if duplicate_rows > 0:
        warnings.append(f"Removed {duplicate_rows} duplicate row(s) based on {dedup_cols}.")

    was_sorted = bool(df["timestamp"].is_monotonic_increasing) if len(df) > 1 else True
    if not was_sorted and len(df) > 1:
        warnings.append("Dataset was not chronologically sorted; rows have been sorted ascending by timestamp.")
    df = df.sort_values("timestamp", ascending=True).reset_index(drop=True)

    preview_df = df.head(10).copy()
    preview_df["timestamp"] = preview_df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    preview_df = preview_df.astype(object)
    preview_df = preview_df.where(pd.notnull(preview_df), None)
    preview_rows = [
        {k: (None if isinstance(v, float) and not np.isfinite(v) else v) for k, v in rec.items()}
        for rec in preview_df.to_dict(orient="records")
    ]

    report = ValidationReport(
        dataset_type=inferred_type,
        valid=(len(errors) == 0 and len(df) > 0),
        total_rows=total_rows,
        accepted_rows=len(df),
        duplicate_rows=duplicate_rows,
        missing_value_rows=missing_value_rows,
        invalid_rows=invalid_rows,
        sorted_chronologically=True,
        warnings=warnings,
        errors=errors,
        preview_rows=preview_rows,
        distinct_expiries=distinct_expiries,
    )
    return df, report

