import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from backend.database.models import ExecutionEvent, MarketBar, Strategy, StrategyBaseline, Trade
from backend.database.repositories import GovernanceRepository, TelemetryRepository
from backend.validation.validators import (
    DatasetType,
    ValidationReport,
    load_dataframe_from_bytes,
    validate_and_normalize_dataframe,
)


class IngestionService:
    """Persists validated market bars, trades, and execution events and builds baselines."""

    def __init__(self, db: Session):
        self.db = db
        self.gov = GovernanceRepository(db)
        self.telemetry = TelemetryRepository(db)

    def preview_file(
        self,
        content: bytes,
        filename: str,
        dataset_type: Optional[DatasetType] = None,
    ) -> ValidationReport:
        df = load_dataframe_from_bytes(content, filename)
        _, report = validate_and_normalize_dataframe(df, dataset_type=dataset_type)
        return report

    def ingest_market_dataframe(
        self,
        strategy: Strategy,
        df: pd.DataFrame,
        user_id: Optional[str] = None,
        is_synthetic: bool = False,
        correlation_id: Optional[str] = None,
    ) -> Tuple[int, ValidationReport]:
        clean_df, report = validate_and_normalize_dataframe(df, dataset_type="market")
        if not report.valid:
            return 0, report

        existing_keys = {
            (r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp, r.symbol, r.expiry_date, r.strike, r.option_type)
            for r in self.telemetry.get_market_bars(strategy.id, limit=100000)
        }

        inserted = 0
        for row in clean_df.itertuples(index=False):
            ts = row.timestamp.to_pydatetime()
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            symbol = str(getattr(row, "symbol", strategy.instrument) or strategy.instrument)
            expiry = str(getattr(row, "expiry_date", "") or "")
            strike = float(getattr(row, "strike", 0.0) or 0.0)
            opt_type = str(getattr(row, "option_type", "") or "")
            inst_type = str(getattr(row, "instrument_type", "OPTION" if opt_type else "INDEX") or "INDEX")
            key = (ts, symbol, expiry, strike, opt_type)
            if key in existing_keys:
                continue
            existing_keys.add(key)

            bar = MarketBar(
                strategy_id=strategy.id,
                symbol=symbol,
                instrument_type=inst_type,
                expiry_date=expiry,
                strike=strike,
                option_type=opt_type,
                timestamp=ts,
                open=float(row.open),
                high=float(row.high),
                low=float(row.low),
                close=float(row.close),
                volume=float(row.volume),
                implied_volatility=_opt_float(getattr(row, "implied_volatility", None)),
                open_interest=_opt_float(getattr(row, "open_interest", None)),
                bid_ask_spread=_opt_float(getattr(row, "bid_ask_spread", None)),
                india_vix=_opt_float(getattr(row, "india_vix", None)),
                is_synthetic=is_synthetic or strategy.is_synthetic,
            )
            self.db.add(bar)
            inserted += 1

        strategy.last_heartbeat_at = datetime.now(timezone.utc)
        self.db.commit()

        self.gov.record_audit(
            event_type="MARKET_BAR_RECEIVED",
            user_id=user_id,
            strategy_id=strategy.id,
            correlation_id=correlation_id,
            details={
                "inserted_bars": inserted,
                "total_rows": report.total_rows,
                "duplicates_removed": report.duplicate_rows,
                "is_synthetic": is_synthetic or strategy.is_synthetic,
            },
        )
        return inserted, report

    def ingest_trades_dataframe(
        self,
        strategy: Strategy,
        df: pd.DataFrame,
        user_id: Optional[str] = None,
        is_synthetic: bool = False,
        create_baseline_if_missing: bool = True,
        correlation_id: Optional[str] = None,
    ) -> Tuple[int, ValidationReport]:
        dataset_type: DatasetType = "extended_trade" if "trade_id" in {c.lower() for c in df.columns} else "trade"
        clean_df, report = validate_and_normalize_dataframe(df, dataset_type=dataset_type)
        if not report.valid:
            return 0, report

        existing_trade_ids = {t.trade_id for t in self.telemetry.get_trades(strategy.id, limit=100000)}
        inserted = 0

        for idx, row in enumerate(clean_df.itertuples(index=False)):
            ts = row.timestamp.to_pydatetime()
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            raw_tid = getattr(row, "trade_id", None)
            tid = str(raw_tid) if raw_tid else f"TRD-{ts.strftime('%Y%m%d%H%M%S')}-{idx}"
            if tid in existing_trade_ids:
                continue
            existing_trade_ids.add(tid)

            trade = Trade(
                trade_id=tid,
                strategy_id=strategy.id,
                timestamp=ts,
                symbol=str(getattr(row, "symbol", strategy.instrument) or strategy.instrument),
                side=str(getattr(row, "side", "SHORT") or "SHORT"),
                quantity=float(getattr(row, "quantity", 1.0) or 1.0),
                entry_price=float(getattr(row, "entry_price", 0.0) or 0.0),
                exit_price=float(getattr(row, "exit_price", 0.0) or 0.0),
                gross_pnl=float(getattr(row, "gross_pnl", 0.0) or 0.0),
                net_pnl=float(getattr(row, "net_pnl", 0.0) or 0.0),
                trade_return=float(row.trade_return),
                fees=float(getattr(row, "fees", 0.0) or 0.0),
                slippage=float(getattr(row, "slippage", 0.0) or 0.0),
                is_synthetic=is_synthetic or strategy.is_synthetic,
            )
            self.db.add(trade)
            inserted += 1

        strategy.last_heartbeat_at = datetime.now(timezone.utc)
        self.db.commit()

        if create_baseline_if_missing and inserted > 0:
            self.ensure_baseline(strategy)

        self.gov.record_audit(
            event_type="TRADE_CLOSED",
            user_id=user_id,
            strategy_id=strategy.id,
            correlation_id=correlation_id,
            details={
                "inserted_trades": inserted,
                "dataset_type": dataset_type,
                "is_synthetic": is_synthetic or strategy.is_synthetic,
            },
        )
        return inserted, report

    def ingest_executions_dataframe(
        self,
        strategy: Strategy,
        df: pd.DataFrame,
        user_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> Tuple[int, ValidationReport]:
        clean_df, report = validate_and_normalize_dataframe(df, dataset_type="execution")
        if not report.valid:
            return 0, report

        existing_ids = {e.event_id for e in self.telemetry.get_execution_events(strategy.id, limit=100000)}
        inserted = 0
        for row in clean_df.itertuples(index=False):
            eid = str(row.event_id)
            if eid in existing_ids:
                continue
            existing_ids.add(eid)
            ts = row.timestamp.to_pydatetime()
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            ev = ExecutionEvent(
                event_id=eid,
                strategy_id=strategy.id,
                order_id=str(row.order_id),
                timestamp=ts,
                event_type=str(row.event_type),
                requested_quantity=float(row.requested_quantity),
                filled_quantity=float(row.filled_quantity),
                execution_price=float(row.execution_price),
                latency_ms=float(row.latency_ms),
                rejection_reason=None if pd.isna(row.rejection_reason) else str(row.rejection_reason),
            )
            self.db.add(ev)
            inserted += 1

        self.db.commit()
        self.gov.record_audit(
            event_type="EXECUTION_EVENTS_INGESTED",
            user_id=user_id,
            strategy_id=strategy.id,
            correlation_id=correlation_id,
            details={"inserted_events": inserted},
        )
        return inserted, report

    def ensure_baseline(
        self,
        strategy: Strategy,
        train_fraction: float = 0.4,
        force_recompute: bool = False,
    ) -> Optional[StrategyBaseline]:
        from backend.database.repositories import StrategyRepository

        srepo = StrategyRepository(self.db)
        existing = srepo.get_latest_baseline(strategy.id)
        trades = self.telemetry.get_trades(strategy.id, limit=100000)
        if len(trades) < 5:
            return existing

        prev_total = (existing.metadata_json or {}).get("total_trades_at_fit") if existing else None
        if existing and not force_recompute and prev_total == len(trades):
            return existing

        n_train = max(5, int(len(trades) * train_fraction))
        train_trades = trades[:n_train]
        returns = np.array([t.trade_return for t in train_trades], dtype=float)
        mean_ret = float(np.mean(returns))
        std_ret = float(max(np.std(returns, ddof=1) if len(returns) > 1 else np.std(returns), 1e-4))
        win_rate = float(np.mean(returns > 0))
        pos_sum = float(np.sum(returns[returns > 0]))
        neg_sum = float(abs(np.sum(returns[returns < 0])))
        profit_factor = float(pos_sum / neg_sum) if neg_sum > 1e-9 else (3.0 if pos_sum > 0 else 1.0)

        equity = np.cumprod(1.0 + returns)
        peaks = np.maximum.accumulate(equity)
        drawdowns = (peaks - equity) / np.maximum(peaks, 1e-9)
        max_dd = float(np.max(drawdowns) * 100.0) if len(drawdowns) else 0.0

        version = f"v{1 if not existing else int(existing.version.lstrip('v')) + 1}"
        now_utc = datetime.now(timezone.utc)
        if existing is not None:
            prev_ts = existing.created_at.replace(tzinfo=timezone.utc) if existing.created_at.tzinfo is None else existing.created_at
            if now_utc <= prev_ts:
                now_utc = prev_ts + timedelta(microseconds=1)

        baseline = StrategyBaseline(
            strategy_id=strategy.id,
            version=version,
            baseline_mean_return=mean_ret,
            baseline_std_return=std_ret,
            baseline_win_rate=win_rate,
            baseline_profit_factor=profit_factor,
            baseline_max_drawdown=max_dd,
            train_start=train_trades[0].timestamp,
            train_end=train_trades[-1].timestamp,
            sample_count=len(train_trades),
            created_at=now_utc,
            metadata_json={"train_fraction": train_fraction, "total_trades_at_fit": len(trades)},
        )
        self.db.add(baseline)
        self.db.commit()
        self.db.refresh(baseline)
        return baseline


def _opt_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        if pd.isna(val):
            return None
        return float(val)
    except (TypeError, ValueError):
        return None

