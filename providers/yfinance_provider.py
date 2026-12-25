"""Free public market data provider powered by yfinance with SQLite caching."""
from __future__ import annotations

import logging
import time
from typing import Any

import pandas as pd
import yfinance as yf

from config import DATA_DIR
from db.database import Database
from providers.base import MarketDataProvider
from providers.universe import nse_to_yf

logger = logging.getLogger(__name__)

# Avoid Windows permission warning on default py-yfinance TzCache folder
try:
    _yf_cache = DATA_DIR / "yf_cache"
    _yf_cache.mkdir(parents=True, exist_ok=True)
    yf.set_tz_cache_location(str(_yf_cache))
except Exception:
    pass


def _normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        lvl0 = {str(x) for x in out.columns.get_level_values(0)}
        lvl1 = {str(x) for x in out.columns.get_level_values(1)}
        if "Close" in lvl0:
            out.columns = out.columns.get_level_values(0)
        elif "Close" in lvl1:
            out.columns = out.columns.get_level_values(1)
        else:
            out.columns = out.columns.get_level_values(-1)
    # Deduplicate any repeated column names
    out = out.loc[:, ~out.columns.duplicated()]
    keep = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in out.columns]
    if len(keep) < 4:
        return pd.DataFrame()
    out = out[keep].copy()
    if "Volume" not in out.columns:
        out["Volume"] = 0.0
    out = out.dropna(subset=["Close"])
    if out.empty:
        return pd.DataFrame()
    # Convert tz-aware index to IST naive for clean plotting/grouping
    if getattr(out.index, "tz", None) is not None:
        try:
            out.index = out.index.tz_convert("Asia/Kolkata").tz_localize(None)
        except Exception:
            out.index = out.index.tz_localize(None)
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out


class YFinanceProvider(MarketDataProvider):
    """Default 100% free public data provider."""

    def __init__(self, db: Database | None = None, batch_size: int = 35) -> None:
        self.db = db
        self.batch_size = batch_size

    def _download_chunk(
        self, yf_tickers: list[str], period: str, interval: str
    ) -> dict[str, pd.DataFrame]:
        result: dict[str, pd.DataFrame] = {}
        if not yf_tickers:
            return result
        try:
            raw = yf.download(
                tickers=yf_tickers,
                period=period,
                interval=interval,
                group_by="ticker",
                auto_adjust=True,
                progress=False,
                threads=True,
            )
        except Exception as exc:
            logger.warning("yfinance batch download failed (%s): %s", interval, exc)
            return result

        if raw is None or raw.empty:
            return result

        if len(yf_tickers) == 1:
            t0 = yf_tickers[0]
            if isinstance(raw.columns, pd.MultiIndex):
                lvl0 = set(raw.columns.get_level_values(0))
                lvl1 = set(raw.columns.get_level_values(1))
                if t0 in lvl0:
                    df = _normalize_ohlcv(raw[t0])
                elif t0 in lvl1:
                    df = _normalize_ohlcv(raw.xs(t0, level=1, axis=1))
                else:
                    df = _normalize_ohlcv(raw)
            else:
                df = _normalize_ohlcv(raw)
            if not df.empty:
                result[t0] = df
            return result

        if isinstance(raw.columns, pd.MultiIndex):
            lvl0 = set(raw.columns.get_level_values(0))
            lvl1 = set(raw.columns.get_level_values(1))
            for t in yf_tickers:
                try:
                    if t in lvl0:
                        sub = _normalize_ohlcv(raw[t])
                    elif t in lvl1:
                        sub = _normalize_ohlcv(raw.xs(t, level=1, axis=1))
                    else:
                        continue
                    if not sub.empty:
                        result[t] = sub
                except Exception:
                    continue
        return result

    def fetch_daily_batch(self, symbols: list[str], period: str = "1y") -> dict[str, pd.DataFrame]:
        yf_map = {nse_to_yf(s): s for s in symbols}
        tickers = list(yf_map.keys())
        out: dict[str, pd.DataFrame] = {}
        for i in range(0, len(tickers), self.batch_size):
            chunk = tickers[i : i + self.batch_size]
            res = self._download_chunk(chunk, period=period, interval="1d")
            for yt, df in res.items():
                sym = yf_map[yt]
                out[sym] = df
                if self.db is not None and not sym.startswith("^") and "=" not in sym:
                    try:
                        # Store last 120 bars for journal/delivery tracking
                        self.db.upsert_daily_prices(sym, df.tail(120))
                    except Exception as exc:
                        logger.debug("DB upsert failed for %s: %s", sym, exc)
            if i + self.batch_size < len(tickers):
                time.sleep(0.35)
        return out

    def fetch_intraday_batch(
        self, symbols: list[str], interval: str = "15m", period: str = "5d"
    ) -> dict[str, pd.DataFrame]:
        yf_map = {nse_to_yf(s): s for s in symbols}
        tickers = list(yf_map.keys())
        out: dict[str, pd.DataFrame] = {}
        for i in range(0, len(tickers), 25):
            chunk = tickers[i : i + 25]
            res = self._download_chunk(chunk, period=period, interval=interval)
            for yt, df in res.items():
                out[yf_map[yt]] = df
            if i + 25 < len(tickers):
                time.sleep(0.35)
        return out

    def fetch_raw_tickers_daily(
        self, ticker_dict: dict[str, str], period: str = "6mo"
    ) -> dict[str, pd.DataFrame]:
        """Fetch indices/global tickers keyed by friendly label."""
        inv = {v: k for k, v in ticker_dict.items()}
        tickers = list(inv.keys())
        out: dict[str, pd.DataFrame] = {}
        for i in range(0, len(tickers), 20):
            chunk = tickers[i : i + 20]
            res = self._download_chunk(chunk, period=period, interval="1d")
            for yt, df in res.items():
                out[inv[yt]] = df
        return out

    def fetch_daily_single(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        res = self._download_chunk([nse_to_yf(symbol)], period=period, interval="1d")
        return next(iter(res.values()), pd.DataFrame())

    def fetch_intraday_single(
        self, symbol: str, interval: str = "15m", period: str = "15d"
    ) -> pd.DataFrame:
        res = self._download_chunk([nse_to_yf(symbol)], period=period, interval=interval)
        return next(iter(res.values()), pd.DataFrame())

    def fetch_fundamentals(self, symbol: str) -> dict[str, Any]:
        cache_key = f"fund:{symbol.upper()}"
        if self.db is not None:
            cached = self.db.cache_get(cache_key)
            if cached is not None:
                return cached

        yf_sym = nse_to_yf(symbol)
        info: dict[str, Any] = {}
        try:
            tk = yf.Ticker(yf_sym)
            raw = tk.info or {}
            # Upcoming earnings date (warning against binary event risk)
            next_earnings = None
            try:
                cal = tk.calendar
                if isinstance(cal, dict) and cal.get("Earnings Date"):
                    ed = cal["Earnings Date"]
                    if isinstance(ed, list) and ed:
                        next_earnings = str(ed[0])[:10]
                    else:
                        next_earnings = str(ed)[:10]
            except Exception:
                next_earnings = None

            mcap = raw.get("marketCap")
            info = {
                "symbol": symbol.upper(),
                "name": raw.get("longName") or raw.get("shortName") or symbol.upper(),
                "sector_yf": raw.get("sector") or "",
                "industry": raw.get("industry") or "",
                "market_cap_cr": round(mcap / 1e7, 1) if mcap else None,
                "pe": round(raw["trailingPE"], 2) if raw.get("trailingPE") else None,
                "forward_pe": round(raw["forwardPE"], 2) if raw.get("forwardPE") else None,
                "pb": round(raw["priceToBook"], 2) if raw.get("priceToBook") else None,
                "roe_pct": round(raw["returnOnEquity"] * 100, 1) if raw.get("returnOnEquity") is not None else None,
                "debt_to_equity": round(raw["debtToEquity"], 1) if raw.get("debtToEquity") is not None else None,
                "rev_growth_pct": round(raw["revenueGrowth"] * 100, 1) if raw.get("revenueGrowth") is not None else None,
                "eps_growth_pct": round(raw["earningsGrowth"] * 100, 1) if raw.get("earningsGrowth") is not None else None,
                "div_yield_pct": round(raw["dividendYield"] * 100, 2) if raw.get("dividendYield") is not None else None,
                "beta": round(raw["beta"], 2) if raw.get("beta") is not None else None,
                "fifty_two_wk_high": raw.get("fiftyTwoWeekHigh"),
                "fifty_two_wk_low": raw.get("fiftyTwoWeekLow"),
                "target_mean_price": raw.get("targetMeanPrice"),
                "recommendation": raw.get("recommendationKey"),
                "next_earnings": next_earnings,
            }
        except Exception as exc:
            logger.debug("Fundamentals fetch failed for %s: %s", symbol, exc)
            info = {"symbol": symbol.upper(), "name": symbol.upper()}

        if self.db is not None:
            self.db.cache_set(cache_key, info, ttl_minutes=720)
        return info
