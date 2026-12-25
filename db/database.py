"""SQLite storage for StockAnalyzer (zero setup, local file)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from config import DB_PATH


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS prices_daily (
    symbol TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    volume REAL,
    delivery_pct REAL,
    PRIMARY KEY (symbol, trade_date)
);

CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL,
    scan_date TEXT NOT NULL,
    mode TEXT NOT NULL,
    capital_inr REAL NOT NULL,
    regime_label TEXT,
    regime_score REAL,
    nifty_close REAL,
    nifty_change_pct REAL,
    vix REAL,
    regime_json TEXT,
    global_json TEXT,
    sectors_json TEXT,
    fii_dii_json TEXT,
    summary_text TEXT
);

CREATE TABLE IF NOT EXISTS picks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    scan_date TEXT NOT NULL,
    mode TEXT NOT NULL,           -- 'INTRADAY' or 'SWING'
    direction TEXT NOT NULL,      -- 'LONG' or 'SHORT'
    symbol TEXT NOT NULL,
    name TEXT,
    sector TEXT,
    score REAL NOT NULL,
    confidence TEXT,
    setup_type TEXT,
    ltp REAL,
    entry_low REAL,
    entry_high REAL,
    entry_mid REAL,
    stop_loss REAL,
    target_1 REAL,
    target_2 REAL,
    risk_reward REAL,
    horizon TEXT,
    quantity INTEGER,
    position_value REAL,
    max_risk_inr REAL,
    est_charges_inr REAL,
    breakeven_pct REAL,
    net_t1_inr REAL,
    net_t2_inr REAL,
    net_sl_inr REAL,
    expected_move_pct REAL,
    earnings_warning TEXT,
    invalidation TEXT,
    reasons_json TEXT,
    metrics_json TEXT,
    news_json TEXT,
    FOREIGN KEY (scan_id) REFERENCES scans(id)
);

CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pick_id INTEGER NOT NULL UNIQUE,
    scan_date TEXT NOT NULL,
    mode TEXT NOT NULL,
    direction TEXT NOT NULL,
    symbol TEXT NOT NULL,
    setup_type TEXT,
    score REAL,
    entry_price REAL,
    stop_loss REAL,
    target_1 REAL,
    target_2 REAL,
    quantity INTEGER,
    est_charges_inr REAL,
    horizon_days INTEGER,
    status TEXT NOT NULL DEFAULT 'OPEN',  -- OPEN, NO_TRIGGER, TARGET_1, TARGET_2, STOP_LOSS, EXPIRED_PROFIT, EXPIRED_LOSS
    triggered_date TEXT,
    exit_date TEXT,
    exit_price REAL,
    gross_pnl_inr REAL,
    net_pnl_inr REAL,
    r_multiple REAL,
    last_checked TEXT,
    FOREIGN KEY (pick_id) REFERENCES picks(id)
);

CREATE TABLE IF NOT EXISTS news_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    source TEXT,
    title TEXT NOT NULL,
    link TEXT UNIQUE,
    summary TEXT,
    symbols_json TEXT,
    sector TEXT,
    catalyst TEXT,
    sentiment_score REAL,
    sentiment_label TEXT
);

CREATE TABLE IF NOT EXISTS fii_dii (
    trade_date TEXT PRIMARY KEY,
    fii_buy REAL,
    fii_sell REAL,
    fii_net REAL,
    dii_buy REAL,
    dii_sell REAL,
    dii_net REAL,
    fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS kv_cache (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS forecast_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    forecast_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    scenario_gap_pct REAL,
    predicted_bias TEXT,
    chance_up_pct REAL,
    predicted_open REAL,
    predicted_low REAL,
    predicted_high REAL,
    predicted_close REAL,
    dip_time TEXT,
    peak_time TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING',  -- PENDING, GRADED
    actual_open REAL,
    actual_low REAL,
    actual_high REAL,
    actual_close REAL,
    dir_correct INTEGER,
    in_band INTEGER,
    error_pct REAL,
    graded_at TEXT,
    UNIQUE(forecast_date, symbol)
);

CREATE TABLE IF NOT EXISTS symbol_memory (
    symbol TEXT PRIMARY KEY,
    samples INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    win_rate_pct REAL NOT NULL DEFAULT 50.0,
    avg_error_pct REAL NOT NULL DEFAULT 0.0,
    band_hit_pct REAL NOT NULL DEFAULT 0.0,
    score_adjustment REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_picks_date_mode ON picks(scan_date, mode);
CREATE INDEX IF NOT EXISTS idx_paper_status ON paper_trades(status);
CREATE INDEX IF NOT EXISTS idx_news_fetched ON news_items(fetched_at);
"""


class Database:
    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # ---------- KV Cache ----------
    def cache_get(self, key: str) -> Any | None:
        now_iso = datetime.now().isoformat()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value_json, expires_at FROM kv_cache WHERE key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] < now_iso:
                conn.execute("DELETE FROM kv_cache WHERE key = ?", (key,))
                return None
            return json.loads(row["value_json"])

    def cache_set(self, key: str, value: Any, ttl_minutes: int = 360) -> None:
        expires = (datetime.now() + timedelta(minutes=ttl_minutes)).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO kv_cache (key, value_json, expires_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    expires_at = excluded.expires_at
                """,
                (key, json.dumps(value, default=str), expires),
            )

    # ---------- Daily Prices ----------
    def upsert_daily_prices(self, symbol: str, df: pd.DataFrame) -> None:
        if df is None or df.empty:
            return
        rows = []
        for idx, r in df.iterrows():
            dt = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
            rows.append(
                (
                    symbol,
                    dt,
                    float(r["Open"]) if pd.notna(r.get("Open")) else None,
                    float(r["High"]) if pd.notna(r.get("High")) else None,
                    float(r["Low"]) if pd.notna(r.get("Low")) else None,
                    float(r["Close"]) if pd.notna(r.get("Close")) else None,
                    float(r["Volume"]) if pd.notna(r.get("Volume")) else None,
                    float(r["DeliveryPct"]) if "DeliveryPct" in r and pd.notna(r.get("DeliveryPct")) else None,
                )
            )
        with self.connect() as conn:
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
                rows,
            )

    def update_delivery_pct(self, trade_date: str, delivery_map: dict[str, float]) -> int:
        if not delivery_map:
            return 0
        updated = 0
        with self.connect() as conn:
            for sym, pct in delivery_map.items():
                cur = conn.execute(
                    "UPDATE prices_daily SET delivery_pct = ? WHERE symbol = ? AND trade_date = ?",
                    (float(pct), sym, trade_date),
                )
                updated += cur.rowcount
        return updated

    def get_latest_delivery_map(self) -> dict[str, dict[str, Any]]:
        """Returns latest known delivery % and 20-day avg delivery % per symbol."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT symbol, trade_date, delivery_pct
                FROM prices_daily
                WHERE delivery_pct IS NOT NULL
                ORDER BY symbol, trade_date DESC
                """
            ).fetchall()
        out: dict[str, list[tuple[str, float]]] = {}
        for r in rows:
            out.setdefault(r["symbol"], [])
            if len(out[r["symbol"]]) < 20:
                out[r["symbol"]].append((r["trade_date"], float(r["delivery_pct"])))
        summary = {}
        for sym, vals in out.items():
            latest_dt, latest_pct = vals[0]
            avg_pct = sum(v for _, v in vals) / len(vals)
            summary[sym] = {
                "date": latest_dt,
                "latest_pct": round(latest_pct, 2),
                "avg_pct": round(avg_pct, 2),
                "ratio": round(latest_pct / avg_pct, 2) if avg_pct > 0 else 1.0,
            }
        return summary

    # ---------- FII / DII ----------
    def upsert_fii_dii(self, record: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO fii_dii (trade_date, fii_buy, fii_sell, fii_net, dii_buy, dii_sell, dii_net, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    fii_buy=excluded.fii_buy, fii_sell=excluded.fii_sell, fii_net=excluded.fii_net,
                    dii_buy=excluded.dii_buy, dii_sell=excluded.dii_sell, dii_net=excluded.dii_net,
                    fetched_at=excluded.fetched_at
                """,
                (
                    record["trade_date"],
                    record.get("fii_buy"),
                    record.get("fii_sell"),
                    record.get("fii_net"),
                    record.get("dii_buy"),
                    record.get("dii_sell"),
                    record.get("dii_net"),
                    datetime.now().isoformat(),
                ),
            )

    def get_recent_fii_dii(self, limit: int = 10) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM fii_dii ORDER BY trade_date DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------- News ----------
    def insert_news(self, items: list[dict[str, Any]]) -> int:
        if not items:
            return 0
        now_iso = datetime.now().isoformat()
        inserted = 0
        with self.connect() as conn:
            for it in items:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO news_items
                    (published_at, fetched_at, source, title, link, summary, symbols_json, sector, catalyst, sentiment_score, sentiment_label)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        it.get("published_at"),
                        now_iso,
                        it.get("source"),
                        it.get("title"),
                        it.get("link"),
                        it.get("summary", ""),
                        json.dumps(it.get("symbols", [])),
                        it.get("sector"),
                        it.get("catalyst"),
                        float(it.get("sentiment_score", 0.0)),
                        it.get("sentiment_label", "NEUTRAL"),
                    ),
                )
                inserted += cur.rowcount
        return inserted

    def get_recent_news(self, hours: int = 72, symbol: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM news_items
                WHERE fetched_at >= ?
                ORDER BY COALESCE(published_at, fetched_at) DESC
                LIMIT ?
                """,
                (cutoff, limit * 3 if symbol else limit),
            ).fetchall()
        results = []
        for r in rows:
            d = dict(r)
            d["symbols"] = json.loads(d.pop("symbols_json") or "[]")
            if symbol and symbol.upper() not in d["symbols"]:
                continue
            results.append(d)
            if len(results) >= limit:
                break
        return results

    # ---------- Scans & Picks ----------
    def save_scan(
        self,
        mode: str,
        scan_date: str,
        capital_inr: float,
        regime: dict[str, Any],
        global_cues: list[dict[str, Any]],
        sectors: list[dict[str, Any]],
        fii_dii: list[dict[str, Any]],
        summary_text: str,
        intraday_picks: list[dict[str, Any]],
        swing_picks: list[dict[str, Any]],
    ) -> int:
        run_at = datetime.now().isoformat()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO scans
                (run_at, scan_date, mode, capital_inr, regime_label, regime_score,
                 nifty_close, nifty_change_pct, vix, regime_json, global_json,
                 sectors_json, fii_dii_json, summary_text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_at,
                    scan_date,
                    mode,
                    capital_inr,
                    regime.get("label"),
                    regime.get("score"),
                    regime.get("nifty_close"),
                    regime.get("nifty_change_pct"),
                    regime.get("vix"),
                    json.dumps(regime, default=str),
                    json.dumps(global_cues, default=str),
                    json.dumps(sectors, default=str),
                    json.dumps(fii_dii, default=str),
                    summary_text,
                ),
            )
            scan_id = cur.lastrowid

            all_picks = [(p, "INTRADAY") for p in intraday_picks] + [(p, "SWING") for p in swing_picks]
            for p, pmode in all_picks:
                pcur = conn.execute(
                    """
                    INSERT INTO picks (
                        scan_id, scan_date, mode, direction, symbol, name, sector,
                        score, confidence, setup_type, ltp, entry_low, entry_high,
                        entry_mid, stop_loss, target_1, target_2, risk_reward,
                        horizon, quantity, position_value, max_risk_inr, est_charges_inr,
                        breakeven_pct, net_t1_inr, net_t2_inr, net_sl_inr,
                        expected_move_pct, earnings_warning, invalidation,
                        reasons_json, metrics_json, news_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        scan_id,
                        scan_date,
                        pmode,
                        p["direction"],
                        p["symbol"],
                        p.get("name", p["symbol"]),
                        p.get("sector", ""),
                        float(p["score"]),
                        p.get("confidence", "MEDIUM"),
                        p.get("setup_type", ""),
                        float(p["ltp"]),
                        float(p["entry_low"]),
                        float(p["entry_high"]),
                        float(p["entry_mid"]),
                        float(p["stop_loss"]),
                        float(p["target_1"]),
                        float(p["target_2"]),
                        float(p["risk_reward"]),
                        p.get("horizon", ""),
                        int(p.get("quantity", 0)),
                        float(p.get("position_value", 0.0)),
                        float(p.get("max_risk_inr", 0.0)),
                        float(p.get("est_charges_inr", 0.0)),
                        float(p.get("breakeven_pct", 0.0)),
                        float(p.get("net_t1_inr", 0.0)),
                        float(p.get("net_t2_inr", 0.0)),
                        float(p.get("net_sl_inr", 0.0)),
                        float(p.get("expected_move_pct", 0.0)),
                        p.get("earnings_warning", ""),
                        p.get("invalidation", ""),
                        json.dumps(p.get("reasons", []), default=str),
                        json.dumps(p.get("metrics", {}), default=str),
                        json.dumps(p.get("news", []), default=str),
                    ),
                )
                pick_id = pcur.lastrowid

                # Auto-create paper trade if quantity > 0 and not already logged today for same symbol+mode
                existing = conn.execute(
                    "SELECT id FROM paper_trades WHERE scan_date = ? AND symbol = ? AND mode = ?",
                    (scan_date, p["symbol"], pmode),
                ).fetchone()
                if not existing and int(p.get("quantity", 0)) > 0:
                    horizon_days = 1 if pmode == "INTRADAY" else int(p.get("horizon_days", 20))
                    conn.execute(
                        """
                        INSERT INTO paper_trades (
                            pick_id, scan_date, mode, direction, symbol, setup_type,
                            score, entry_price, stop_loss, target_1, target_2,
                            quantity, est_charges_inr, horizon_days, status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
                        """,
                        (
                            pick_id,
                            scan_date,
                            pmode,
                            p["direction"],
                            p["symbol"],
                            p.get("setup_type", ""),
                            float(p["score"]),
                            float(p["entry_mid"]),
                            float(p["stop_loss"]),
                            float(p["target_1"]),
                            float(p["target_2"]),
                            int(p.get("quantity", 0)),
                            float(p.get("est_charges_inr", 0.0)),
                            horizon_days,
                        ),
                    )
        return scan_id

    def get_latest_scan(self) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return None
        return self._hydrate_scan(row)

    def list_scans(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, run_at, scan_date, mode, regime_label, regime_score, nifty_close, nifty_change_pct, vix FROM scans ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_scan_by_id(self, scan_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
        if not row:
            return None
        return self._hydrate_scan(row)

    def _hydrate_scan(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["regime"] = json.loads(d.pop("regime_json") or "{}")
        d["global_cues"] = json.loads(d.pop("global_json") or "[]")
        d["sectors"] = json.loads(d.pop("sectors_json") or "[]")
        d["fii_dii"] = json.loads(d.pop("fii_dii_json") or "[]")
        with self.connect() as conn:
            prows = conn.execute(
                "SELECT * FROM picks WHERE scan_id = ? ORDER BY mode, score DESC",
                (d["id"],),
            ).fetchall()
        intraday, swing = [], []
        for pr in prows:
            pd_ = dict(pr)
            pd_["reasons"] = json.loads(pd_.pop("reasons_json") or "[]")
            pd_["metrics"] = json.loads(pd_.pop("metrics_json") or "{}")
            pd_["news"] = json.loads(pd_.pop("news_json") or "[]")
            if pd_["mode"] == "INTRADAY":
                intraday.append(pd_)
            else:
                swing.append(pd_)
        d["intraday_picks"] = intraday
        d["swing_picks"] = swing
        return d

    # ---------- Paper Trades ----------
    def get_paper_trades(self, status: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM paper_trades WHERE status = ? ORDER BY scan_date DESC, id DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM paper_trades ORDER BY scan_date DESC, id DESC"
                ).fetchall()
        return [dict(r) for r in rows]

    def update_paper_trade(self, trade_id: int, updates: dict[str, Any]) -> None:
        if not updates:
            return
        cols = ", ".join(f"{k} = ?" for k in updates.keys())
        vals = list(updates.values()) + [trade_id]
        with self.connect() as conn:
            conn.execute(f"UPDATE paper_trades SET {cols} WHERE id = ?", vals)
