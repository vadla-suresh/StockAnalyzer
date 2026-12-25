"""Abstract data provider interface for pluggable public/broker backends."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd


class MarketDataProvider(ABC):
    """Implement this interface to plug in Angel One SmartAPI, Upstox, or FYERS v3."""

    @abstractmethod
    def fetch_daily_batch(self, symbols: list[str], period: str = "1y") -> dict[str, pd.DataFrame]:
        """Return mapping of NSE symbol -> Daily OHLCV DataFrame."""

    @abstractmethod
    def fetch_intraday_batch(
        self, symbols: list[str], interval: str = "15m", period: str = "5d"
    ) -> dict[str, pd.DataFrame]:
        """Return mapping of NSE symbol -> Intraday OHLCV DataFrame."""

    @abstractmethod
    def fetch_daily_single(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        """Return Daily OHLCV DataFrame for one NSE symbol."""

    @abstractmethod
    def fetch_intraday_single(
        self, symbol: str, interval: str = "15m", period: str = "15d"
    ) -> pd.DataFrame:
        """Return Intraday OHLCV DataFrame for one NSE symbol."""

    @abstractmethod
    def fetch_fundamentals(self, symbol: str) -> dict[str, Any]:
        """Return basic fundamental metrics & upcoming earnings date for one NSE symbol."""
