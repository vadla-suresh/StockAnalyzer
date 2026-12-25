"""Optional plug-in template for free live-data broker APIs.

Currently supported by design (zero rewrite to scanners/UI):
  1. Angel One SmartAPI  (Free API + Free Live/Historical Data, TOTP daily login)
  2. Upstox API          (Free API + Free Live Data, OAuth daily token)
  3. FYERS API v3        (Free API + Free Live/Historical Data, OAuth daily token)

To enable later:
  - Install the broker SDK (e.g. `smartapi-python` / `upstox-python-sdk` / `fyers-apiv3`)
  - Implement the 5 methods below inheriting from MarketDataProvider
  - Set DATA_PROVIDER=angelone (or upstox/fyers) in .env
  - Wire it in `engine/orchestrator.py`
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from providers.base import MarketDataProvider


class BrokerAdapterTemplate(MarketDataProvider):
    """Skeleton adapter — replace method bodies with your chosen broker SDK."""

    def fetch_daily_batch(self, symbols: list[str], period: str = "1y") -> dict[str, pd.DataFrame]:
        raise NotImplementedError("Configure Angel One / Upstox / FYERS credentials first.")

    def fetch_intraday_batch(
        self, symbols: list[str], interval: str = "15m", period: str = "5d"
    ) -> dict[str, pd.DataFrame]:
        raise NotImplementedError("Configure Angel One / Upstox / FYERS credentials first.")

    def fetch_daily_single(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        raise NotImplementedError("Configure Angel One / Upstox / FYERS credentials first.")

    def fetch_intraday_single(
        self, symbol: str, interval: str = "15m", period: str = "15d"
    ) -> pd.DataFrame:
        raise NotImplementedError("Configure Angel One / Upstox / FYERS credentials first.")

    def fetch_fundamentals(self, symbol: str) -> dict[str, Any]:
        # Brokers rarely expose fundamentals; delegate to YFinanceProvider
        raise NotImplementedError("Delegate fundamentals to YFinanceProvider.")
