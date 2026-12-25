"""Daily Self-Learning Engine — Tracks predictions, grades real outcomes, and adapts scores.

Every trading day:
  1. Logs forecasts for top intraday stocks into SQLite `forecast_log`.
  2. Grades previous forecasts against ACTUAL NSE OHLC bars (`dir_correct`, `in_band`, `error_pct`).
  3. Updates `symbol_memory` with each stock's real live reliability:
       - Stocks that consistently outperform/stay accurate earn up to +10 score bonus.
       - Stocks that repeatedly disappoint/break bands get up to -12 penalty.
  4. Intraday scanner & predictor read `symbol_memory` automatically so the system improves daily!
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from db.database import Database


def log_forecast(db: Database, fc: dict[str, Any], forecast_date: str | None = None) -> None:
    """Save a forecast snapshot for future grading (one row per symbol per date)."""
    if not fc or not fc.get("ok"):
        return
    fdate = forecast_date or datetime.now().strftime("%Y-%m-%d")
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO forecast_log (
                forecast_date, symbol, scenario_gap_pct, predicted_bias, chance_up_pct,
                predicted_open, predicted_low, predicted_high, predicted_close, dip_time, peak_time, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING')
            ON CONFLICT(forecast_date, symbol) DO UPDATE SET
                predicted_bias = excluded.predicted_bias,
                chance_up_pct = excluded.chance_up_pct,
                predicted_open = excluded.predicted_open,
                predicted_low = excluded.predicted_low,
                predicted_high = excluded.predicted_high,
                predicted_close = excluded.predicted_close,
                dip_time = excluded.dip_time,
                peak_time = excluded.peak_time
            WHERE forecast_log.status = 'PENDING'
            """,
            (
                fdate,
                fc["symbol"].upper(),
                float(fc.get("scenario_gap_pct", 0.0)),
                str(fc.get("bias", "")),
                float(fc.get("chance_up_pct", 50.0)),
                float(fc.get("anchor_open", 0.0)),
                float(fc.get("expected_low", 0.0)),
                float(fc.get("expected_high", 0.0)),
                float(fc.get("expected_close", 0.0)),
                str(fc.get("dip_time", "")),
                str(fc.get("peak_time", "")),
            ),
        )


def grade_pending_forecasts(db: Database, daily_dfs: dict[str, pd.DataFrame]) -> int:
    """Grade all PENDING forecast rows using actual completed OHLC bars."""
    with db.connect() as conn:
        pending = conn.execute("SELECT * FROM forecast_log WHERE status = 'PENDING'").fetchall()
    if not pending:
        return 0

    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M")
    graded = 0
    touched_syms: set[str] = set()

    for row in pending:
        sym = row["symbol"]
        df = daily_dfs.get(sym)
        if df is None or df.empty:
            continue
        fdate = str(row["forecast_date"])[:10]
        # Match actual bar on forecast_date (if market finished) or next session if logged off-hours
        matches = df[df.index.strftime("%Y-%m-%d") >= fdate]
        if matches.empty:
            continue
        bar = matches.iloc[0]
        actual_o = float(bar["Open"])
        actual_h = float(bar["High"])
        actual_l = float(bar["Low"])
        actual_c = float(bar["Close"])
        if actual_c <= 0 or actual_o <= 0:
            continue

        pred_up = float(row["chance_up_pct"] or 50.0) >= 50.0
        actual_up = actual_c >= actual_o
        dir_correct = 1 if (pred_up == actual_up) else 0
        pred_lo = float(row["predicted_low"] or 0.0)
        pred_hi = float(row["predicted_high"] or 0.0)
        in_band = 1 if (actual_l >= pred_lo * 0.995 and actual_h <= pred_hi * 1.005) else 0
        pred_c = float(row["predicted_close"] or actual_c)
        err_pct = abs(actual_c - pred_c) / actual_c * 100.0

        with db.connect() as conn:
            conn.execute(
                """
                UPDATE forecast_log
                SET status='GRADED', actual_open=?, actual_low=?, actual_high=?, actual_close=?,
                    dir_correct=?, in_band=?, error_pct=?, graded_at=?
                WHERE id=?
                """,
                (
                    round(actual_o, 2), round(actual_l, 2), round(actual_h, 2), round(actual_c, 2),
                    dir_correct, in_band, round(err_pct, 2), now_iso, row["id"],
                ),
            )
        graded += 1
        touched_syms.add(sym)

    if touched_syms:
        refresh_symbol_memory(db, list(touched_syms))
    return graded


def refresh_symbol_memory(db: Database, symbols: list[str] | None = None) -> None:
    """Recompute adaptive per-stock accuracy & paper-trade reliability bonus/penalty."""
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M")
    with db.connect() as conn:
        if symbols is None:
            s1 = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM forecast_log WHERE status='GRADED'").fetchall()]
            s2 = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM paper_trades WHERE status NOT IN ('OPEN','NO_TRIGGER')").fetchall()]
            target_syms = sorted(set(s1 + s2))
        else:
            target_syms = sorted(set(symbols))

        for sym in target_syms:
            frows = conn.execute(
                "SELECT dir_correct, in_band, error_pct FROM forecast_log WHERE symbol=? AND status='GRADED' ORDER BY id DESC LIMIT 30",
                (sym,),
            ).fetchall()
            trows = conn.execute(
                "SELECT net_pnl_inr FROM paper_trades WHERE symbol=? AND status NOT IN ('OPEN','NO_TRIGGER') ORDER BY id DESC LIMIT 20",
                (sym,),
            ).fetchall()

            total_n = len(frows) + len(trows)
            if total_n == 0:
                continue

            wins_f = sum(int(r["dir_correct"] or 0) for r in frows)
            wins_t = sum(1 for r in trows if float(r["net_pnl_inr"] or 0.0) > 0)
            win_rate = ((wins_f + wins_t) / total_n) * 100.0
            band_hit = (sum(int(r["in_band"] or 0) for r in frows) / len(frows) * 100.0) if frows else 0.0
            avg_err = (sum(float(r["error_pct"] or 0.0) for r in frows) / len(frows)) if frows else 0.0

            # Smooth shrinkage toward 50% so 1 lucky/unlucky day never causes extreme swings!
            # Full strength reached around ~8+ real graded samples.
            confidence_weight = min(1.0, total_n / 8.0)
            raw_adj = (win_rate - 50.0) * 0.25 * confidence_weight
            score_adj = round(max(-12.0, min(10.0, raw_adj)), 1)

            conn.execute(
                """
                INSERT INTO symbol_memory (symbol, samples, wins, win_rate_pct, avg_error_pct, band_hit_pct, score_adjustment, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    samples=excluded.samples, wins=excluded.wins, win_rate_pct=excluded.win_rate_pct,
                    avg_error_pct=excluded.avg_error_pct, band_hit_pct=excluded.band_hit_pct,
                    score_adjustment=excluded.score_adjustment, updated_at=excluded.updated_at
                """,
                (sym, total_n, wins_f + wins_t, round(win_rate, 1), round(avg_err, 2), round(band_hit, 1), score_adj, now_iso),
            )


def get_symbol_adjustments(db: Database) -> dict[str, dict[str, Any]]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM symbol_memory").fetchall()
    return {r["symbol"]: dict(r) for r in rows}


def get_learning_summary(db: Database) -> dict[str, Any]:
    """Return friendly summary metrics of the self-learning accuracy loop."""
    with db.connect() as conn:
        graded_rows = conn.execute(
            "SELECT dir_correct, in_band, error_pct FROM forecast_log WHERE status='GRADED'"
        ).fetchall()
        pending_cnt = conn.execute("SELECT COUNT(*) FROM forecast_log WHERE status='PENDING'").fetchone()[0]
        mem_rows = conn.execute("SELECT * FROM symbol_memory ORDER BY score_adjustment DESC").fetchall()

    n = len(graded_rows)
    if n == 0:
        return {
            "graded_count": 0,
            "pending_count": int(pending_cnt),
            "dir_accuracy_pct": None,
            "band_hit_pct": None,
            "avg_error_pct": None,
            "tracked_symbols": len(mem_rows),
            "top_learned": [],
            "weak_learned": [],
        }

    return {
        "graded_count": n,
        "pending_count": int(pending_cnt),
        "dir_accuracy_pct": round(sum(int(r["dir_correct"] or 0) for r in graded_rows) / n * 100.0, 1),
        "band_hit_pct": round(sum(int(r["in_band"] or 0) for r in graded_rows) / n * 100.0, 1),
        "avg_error_pct": round(sum(float(r["error_pct"] or 0.0) for r in graded_rows) / n, 2),
        "tracked_symbols": len(mem_rows),
        "top_learned": [dict(r) for r in mem_rows[:3] if r["score_adjustment"] > 0],
        "weak_learned": [dict(r) for r in reversed(mem_rows) if r["score_adjustment"] < 0][:3],
    }
