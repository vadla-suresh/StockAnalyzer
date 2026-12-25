"""Auto-grades daily scan picks against subsequent OHLCV prices for transparent accuracy tracking."""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from db.database import Database
from engine.risk_charges import calculate_charges


def update_paper_trades(db: Database, daily_dfs: dict[str, pd.DataFrame]) -> int:
    """Evaluate all OPEN paper trades using actual subsequent daily bars."""
    open_trades = db.get_paper_trades(status="OPEN")
    if not open_trades:
        return 0

    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M")
    updated = 0

    for t in open_trades:
        sym = t["symbol"]
        df = daily_dfs.get(sym)
        if df is None or df.empty:
            continue

        scan_date = str(t["scan_date"])[:10]
        # Look strictly at bars AFTER scan_date (for morning/next-session forward test)
        sub = df[df.index.strftime("%Y-%m-%d") > scan_date]
        if sub.empty:
            continue

        direction = t["direction"].upper()
        is_long = direction == "LONG"
        entry = float(t["entry_price"])
        sl = float(t["stop_loss"])
        t1 = float(t["target_1"])
        t2 = float(t["target_2"])
        qty = int(t["quantity"])
        mode = t["mode"]
        horizon = int(t["horizon_days"] or (1 if mode == "INTRADAY" else 22))
        risk_inr = max(abs(entry - sl) * qty, 1e-6)

        triggered = False
        trig_date = t.get("triggered_date")
        status = "OPEN"
        exit_date = None
        exit_price = None

        for idx, bar in sub.head(horizon).iterrows():
            dt = idx.strftime("%Y-%m-%d")
            hi, lo, cl = float(bar["High"]), float(bar["Low"]), float(bar["Close"])

            if not triggered:
                # Entry triggered if price traded within 0.4% of planned entry
                if lo <= entry * 1.004 and hi >= entry * 0.996:
                    triggered = True
                    trig_date = dt
                else:
                    continue

            if is_long:
                if lo <= sl:
                    status, exit_date, exit_price = "STOP_LOSS", dt, sl
                    break
                if hi >= t2:
                    status, exit_date, exit_price = "TARGET_2", dt, t2
                    break
                if hi >= t1:
                    status, exit_date, exit_price = "TARGET_1", dt, t1
                    break
            else:
                if hi >= sl:
                    status, exit_date, exit_price = "STOP_LOSS", dt, sl
                    break
                if lo <= t2:
                    status, exit_date, exit_price = "TARGET_2", dt, t2
                    break
                if lo <= t1:
                    status, exit_date, exit_price = "TARGET_1", dt, t1
                    break

        if status == "OPEN" and len(sub) >= horizon:
            if not triggered:
                status = "NO_TRIGGER"
                exit_date = sub.index[horizon - 1].strftime("%Y-%m-%d")
                exit_price = entry
            else:
                last_bar = sub.iloc[horizon - 1]
                exit_date = sub.index[horizon - 1].strftime("%Y-%m-%d")
                exit_price = float(last_bar["Close"])
                gross = (exit_price - entry) * qty * (1 if is_long else -1)
                status = "EXPIRED_PROFIT" if gross > 0 else "EXPIRED_LOSS"

        updates: dict[str, Any] = {"last_checked": now_iso, "triggered_date": trig_date}
        if status != "OPEN" and exit_price is not None:
            if status == "NO_TRIGGER":
                gross_pnl = charges = net_pnl = r_mult = 0.0
            else:
                gross_pnl = (exit_price - entry) * qty * (1 if is_long else -1)
                if is_long:
                    charges = calculate_charges(entry, exit_price, qty, mode=mode)["total_charges"]
                else:
                    charges = calculate_charges(exit_price, entry, qty, mode=mode)["total_charges"]
                net_pnl = gross_pnl - charges
                r_mult = net_pnl / risk_inr

            updates.update(
                {
                    "status": status,
                    "exit_date": exit_date,
                    "exit_price": round(exit_price, 2),
                    "gross_pnl_inr": round(gross_pnl, 2),
                    "net_pnl_inr": round(net_pnl, 2),
                    "r_multiple": round(r_mult, 2),
                }
            )
            updated += 1
        db.update_paper_trade(t["id"], updates)

    return updated


def compute_journal_stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [t for t in trades if t["status"] not in {"OPEN", "NO_TRIGGER"}]
    open_cnt = sum(1 for t in trades if t["status"] == "OPEN")
    wins = [t for t in closed if (t.get("net_pnl_inr") or 0) > 0]
    losses = [t for t in closed if (t.get("net_pnl_inr") or 0) <= 0]
    net_pnl = sum((t.get("net_pnl_inr") or 0) for t in closed)
    win_rate = (len(wins) / len(closed) * 100.0) if closed else 0.0
    avg_r = (sum((t.get("r_multiple") or 0) for t in closed) / len(closed)) if closed else 0.0
    return {
        "total_logged": len(trades),
        "open_count": open_cnt,
        "closed_count": len(closed),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(win_rate, 1),
        "net_pnl_inr": round(net_pnl, 2),
        "avg_r_multiple": round(avg_r, 2),
    }
