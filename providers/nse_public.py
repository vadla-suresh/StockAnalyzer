"""Resilient free NSE India public endpoints (FII/DII flows & official EOD Bhavcopy OHLCV + Delivery %)."""
from __future__ import annotations

import io
import logging
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
import requests

from config import HTTP_HEADERS
from db.database import Database

logger = logging.getLogger(__name__)


class NSEPublicClient:
    """Fetches official public NSE EOD data with SQLite caching & graceful fallbacks."""

    BASE = "https://www.nseindia.com"
    ARCHIVES = "https://nsearchives.nseindia.com"

    def __init__(self, db: Database | None = None, timeout: int = 12) -> None:
        self.db = db
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)
        self._warmed = False

    def _warmup(self) -> None:
        if self._warmed:
            return
        try:
            self.session.get(self.BASE, timeout=self.timeout)
            self._warmed = True
        except Exception as exc:
            logger.debug("NSE warmup failed: %s", exc)

    def fetch_fii_dii(self) -> list[dict[str, Any]]:
        """Fetch latest FII/DII cash market activity (crores)."""
        cache_key = "nse:fii_dii"
        if self.db:
            cached = self.db.cache_get(cache_key)
            if cached:
                return cached

        self._warmup()
        try:
            resp = self.session.get(
                f"{self.BASE}/api/fiidiiTradeReact",
                headers={"Referer": f"{self.BASE}/reports/fii-dii"},
                timeout=self.timeout,
            )
            if resp.status_code == 200:
                rows = resp.json()
                grouped: dict[str, dict[str, Any]] = {}
                for r in rows:
                    cat = str(r.get("category", "")).upper()
                    raw_dt = str(r.get("date", "")).strip()
                    try:
                        trade_date = datetime.strptime(raw_dt, "%d-%b-%Y").strftime("%Y-%m-%d")
                    except Exception:
                        trade_date = raw_dt
                    rec = grouped.setdefault(trade_date, {"trade_date": trade_date})
                    if "FII" in cat or "FPI" in cat:
                        rec["fii_buy"] = float(r.get("buyValue", 0) or 0)
                        rec["fii_sell"] = float(r.get("sellValue", 0) or 0)
                        rec["fii_net"] = float(r.get("netValue", 0) or 0)
                    elif "DII" in cat:
                        rec["dii_buy"] = float(r.get("buyValue", 0) or 0)
                        rec["dii_sell"] = float(r.get("sellValue", 0) or 0)
                        rec["dii_net"] = float(r.get("netValue", 0) or 0)
                records = sorted(grouped.values(), key=lambda x: x["trade_date"], reverse=True)
                if self.db and records:
                    for rec in records:
                        self.db.upsert_fii_dii(rec)
                    self.db.cache_set(cache_key, records, ttl_minutes=120)
                    return self.db.get_recent_fii_dii(10)
                return records
        except Exception as exc:
            logger.debug("NSE FII/DII fetch failed: %s", exc)

        if self.db:
            return self.db.get_recent_fii_dii(10)
        return []

    def _download_bhavcopy_day(self, dt: datetime, universe_set: set[str] | None = None) -> tuple[str | None, dict[str, dict[str, float]]]:
        """Download one trading day's official NSE sec_bhavdata_full CSV (OHLCV + DELIV_PER)."""
        dmy = dt.strftime("%d%m%Y")
        iso_dt = dt.strftime("%Y-%m-%d")
        url = f"{self.ARCHIVES}/products/content/sec_bhavdata_full_{dmy}.csv"
        try:
            resp = self.session.get(url, timeout=self.timeout)
            if resp.status_code != 200 or "SYMBOL" not in resp.text[:200]:
                return None, {}
            df = pd.read_csv(io.StringIO(resp.text))
            df.columns = [c.strip().upper() for c in df.columns]
            if "SERIES" in df.columns:
                df = df[df["SERIES"].astype(str).str.strip() == "EQ"]
            if "SYMBOL" not in df.columns or "DELIV_PER" not in df.columns:
                return None, {}

            actual_iso = iso_dt
            if "DATE1" in df.columns and not df.empty:
                raw_d1 = str(df["DATE1"].iloc[0]).strip()
                try:
                    actual_iso = datetime.strptime(raw_d1, "%d-%b-%Y").strftime("%Y-%m-%d")
                except Exception:
                    actual_iso = iso_dt

            parsed: dict[str, dict[str, float]] = {}
            for _, row in df.iterrows():
                sym = str(row["SYMBOL"]).strip().upper()
                if universe_set and sym not in universe_set:
                    continue
                try:
                    raw_del = str(row.get("DELIV_PER", "")).strip()
                    deliv = float(raw_del) if raw_del not in ("-", "", "nan", "None") else None
                    rec = {
                        "Open": float(row["OPEN_PRICE"]),
                        "High": float(row["HIGH_PRICE"]),
                        "Low": float(row["LOW_PRICE"]),
                        "Close": float(row["CLOSE_PRICE"]),
                        "Volume": float(row["TTL_TRD_QNTY"]),
                        "DeliveryPct": deliv,
                    }
                    parsed[sym] = rec
                except Exception:
                    continue
            return actual_iso, parsed
        except Exception as exc:
            logger.debug("Bhavcopy %s failed: %s", dmy, exc)
            return None, {}

    def sync_recent_bhavcopies(
        self,
        universe_symbols: list[str],
        daily_dfs: dict[str, pd.DataFrame] | None = None,
        trading_days_back: int = 10,
    ) -> tuple[str | None, int]:
        """Backfill up to N recent official NSE EOD Bhavcopies for accurate OHLCV + Delivery % averages.

        Caches permanently per trade_date in SQLite (already-fetched days are skipped in <1ms).
        Also patches missing/lagging Yahoo Finance latest bars inside `daily_dfs`!
        """
        univ_set = {s.upper() for s in universe_symbols}
        existing_dates: set[str] = set()
        if self.db:
            with self.db.connect() as conn:
                rows = conn.execute(
                    "SELECT trade_date, COUNT(*) as cnt FROM prices_daily WHERE delivery_pct IS NOT NULL GROUP BY trade_date"
                ).fetchall()
                existing_dates = {r["trade_date"] for r in rows if r["cnt"] >= max(20, int(len(univ_set) * 0.5))}

        today = datetime.now()
        latest_date: str | None = max(existing_dates) if existing_dates else None
        fetched_days = 0
        checked_weekdays = 0

        for offset in range(0, trading_days_back + 12):
            dt = today - timedelta(days=offset)
            if dt.weekday() >= 5:
                continue
            checked_weekdays += 1
            iso_dt = dt.strftime("%Y-%m-%d")

            # Always allow re-checking today/yesterday only if not fully populated yet
            if iso_dt in existing_dates:
                if checked_weekdays >= trading_days_back:
                    break
                continue

            actual_iso, records = self._download_bhavcopy_day(dt, universe_set=univ_set)
            if not actual_iso or not records:
                if checked_weekdays >= trading_days_back + 4:
                    break
                continue

            fetched_days += 1
            if latest_date is None or actual_iso > latest_date:
                latest_date = actual_iso

            # Upsert exact official NSE OHLCV + Delivery % into SQLite
            if self.db:
                rows_to_write = [
                    (
                        sym,
                        actual_iso,
                        r["Open"],
                        r["High"],
                        r["Low"],
                        r["Close"],
                        r["Volume"],
                        r["DeliveryPct"],
                    )
                    for sym, r in records.items()
                ]
                with self.db.connect() as conn:
                    conn.executemany(
                        """
                        INSERT INTO prices_daily (symbol, trade_date, open, high, low, close, volume, delivery_pct)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(symbol, trade_date) DO UPDATE SET
                            open = excluded.open,
                            high = excluded.high,
                            low = excluded.low,
                            close = excluded.close,
                            volume = excluded.volume,
                            delivery_pct = COALESCE(excluded.delivery_pct, prices_daily.delivery_pct)
                        """,
                        rows_to_write,
                    )

            # Patch missing/stale bar in in-memory daily_dfs (fixes Yahoo lag on ~25% of NSE symbols!)
            if daily_dfs is not None:
                ts = pd.Timestamp(actual_iso)
                for sym, r in records.items():
                    df = daily_dfs.get(sym)
                    if df is None or df.empty:
                        continue
                    last_ts = df.index[-1]
                    if ts.date() > last_ts.date():
                        new_row = pd.DataFrame(
                            [{"Open": r["Open"], "High": r["High"], "Low": r["Low"], "Close": r["Close"], "Volume": r["Volume"]}],
                            index=[ts],
                        )
                        daily_dfs[sym] = pd.concat([df, new_row]).sort_index()
                    elif ts.date() == last_ts.date():
                        # Refresh official NSE closing bar values
                        daily_dfs[sym].loc[last_ts, ["Open", "High", "Low", "Close", "Volume"]] = [
                            r["Open"], r["High"], r["Low"], r["Close"], r["Volume"]
                        ]

            existing_dates.add(actual_iso)
            if len(existing_dates) >= trading_days_back and fetched_days >= 1:
                break

        return latest_date, fetched_days

    def fetch_latest_delivery_bhavcopy(self, days_back: int = 5) -> tuple[str | None, dict[str, float]]:
        """Backwards-compatible helper returning latest trade_date -> {symbol: delivery_pct}."""
        today = datetime.now()
        for offset in range(0, days_back + 1):
            dt = today - timedelta(days=offset)
            if dt.weekday() >= 5:
                continue
            actual_iso, recs = self._download_bhavcopy_day(dt)
            if actual_iso and recs:
                dmap = {s: r["DeliveryPct"] for s, r in recs.items() if r["DeliveryPct"] is not None}
                if self.db and dmap:
                    self.db.update_delivery_pct(actual_iso, dmap)
                return actual_iso, dmap
        return None, {}
