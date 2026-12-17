from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, List

import pandas as pd


class MarketDataProvider(ABC):
    """Abstract interface for historical and live Indian market data providers."""

    provider_name: str = "BASE"
    supports_live_feed: bool = False

    @abstractmethod
    def fetch_historical_bars(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        timeframe: str = "5m",
    ) -> pd.DataFrame:
        raise NotImplementedError

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        raise NotImplementedError


class HistoricalCSVProvider(MarketDataProvider):
    """Local historical CSV/Parquet dataset provider."""

    provider_name = "CSV_HISTORICAL"
    supports_live_feed = False

    def fetch_historical_bars(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        timeframe: str = "5m",
    ) -> pd.DataFrame:
        raise NotImplementedError("Use IngestionService.ingest_market_file for uploaded CSV/Parquet files.")

    def health_check(self) -> Dict[str, Any]:
        return {"provider": self.provider_name, "status": "READY", "mode": "OFFLINE_HISTORICAL"}


class BrokerFeedAdapterStub(MarketDataProvider):
    """
    Placeholder adapter interface for Indian broker feeds (Zerodha Kite, Dhan, Upstox).
    Credentials and undocumented endpoints are intentionally omitted until configured.
    """

    supports_live_feed = True

    def __init__(self, provider_name: str = "ZERODHA_KITE"):
        self.provider_name = provider_name

    def fetch_historical_bars(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        timeframe: str = "5m",
    ) -> pd.DataFrame:
        raise NotImplementedError(
            f"{self.provider_name} live/historical API requires valid user-supplied API credentials and SDK setup."
        )

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_name,
            "status": "NOT_CONFIGURED",
            "mode": "CREDENTIALS_REQUIRED",
        }


def list_supported_providers() -> List[Dict[str, Any]]:
    return [
        HistoricalCSVProvider().health_check(),
        BrokerFeedAdapterStub("ZERODHA_KITE").health_check(),
        BrokerFeedAdapterStub("DHAN").health_check(),
        BrokerFeedAdapterStub("UPSTOX").health_check(),
    ]

