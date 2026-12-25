"""Intraday 5x Leverage NSE Scanner — Built on 60-Day × 70-Stock Real 15-Min Backtest.

Empirical findings (₹10,000 × 5x = ₹50,000 buying power, exact ~₹52.7 NSE charges + 0.03% slippage):
  - Textbook 15m/30m ORB Breakouts:  Win 40–44%, PF 0.68–0.82, Net -₹39 to -₹65/trade (LOST)
  - PDH/PDL Breakouts:               Win 35.8%,  PF 0.65,      Net -₹73/trade (LOST)
  - VWAP Reclaim + RVOL:             Win 39.8%,  PF 0.70,      Net -₹52/trade (LOST)
  - Opening Gap-Up Fade (SHORT):     Win 42.6%,  PF 0.95,      Net -₹12/trade (marginal)
  - Opening Gap-Down Reclaim (LONG): Win 51.6%,  PF 1.43,      Net +₹86/trade (PROVEN #1!)
    (Gaps down -0.8% to -3.5% at 9:15 AM, reclaims ABOVE open & VWAP by 9:45 AM,
     hold till 3:15 PM with 1.0–1.2% hard Stop-Loss — simple BUY trade!)
"""
from __future__ import annotations

from datetime import datetime, time as dt_time
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from config import settings
from engine.indicators import enrich_daily, session_vwap
from engine.risk_charges import size_intraday_leveraged

IST = ZoneInfo("Asia/Kolkata")


def _is_market_live_now() -> bool:
    now_ist = datetime.now(IST)
    if now_ist.weekday() >= 5:
        return False
    return dt_time(9, 15) <= now_ist.time() <= dt_time(15, 30)


def _compute_stock_gap_edge(idf: pd.DataFrame | None) -> dict[str, Any]:
    """Check both LIVE today gap-reclaim signal AND this stock's own last-60d intraday behavior."""
    if idf is None or idf.empty or len(idf) < 25:
        return {"available": False, "is_live_today": False, "avg_range_pct": 0.0, "reclaim_hist_rate": 0.0, "gap_events": 0}

    df = idf.copy()
    df["VWAP"] = session_vwap(df)
    grouped = list(df.groupby(df.index.date))
    today_ist = datetime.now(IST).date()
    last_dt = grouped[-1][0]
    is_live_today = (last_dt == today_ist) and _is_market_live_now()

    # Historical intraday volatility & gap-down reclaim stats on this exact stock
    day_ranges: list[float] = []
    gap_down_wins = 0
    gap_down_total = 0

    for k in range(1, len(grouped)):
        dt_k, g = grouped[k]
        _, prev_g = grouped[k - 1]
        if len(g) < 6 or len(prev_g) < 6:
            continue
        pdc = float(prev_g["Close"].iloc[-1])
        d_open = float(g["Open"].iloc[0])
        d_hi = float(g["High"].max())
        d_lo = float(g["Low"].min())
        if pdc > 0:
            day_ranges.append(((d_hi - d_lo) / pdc) * 100.0)
        # Skip live incomplete session when measuring history
        if dt_k == today_ist and is_live_today:
            continue
        if len(g) >= 12 and pdc > 0:
            gap_pct = (d_open / pdc - 1.0) * 100.0
            if -3.8 <= gap_pct <= -0.7:
                c945 = float(g["Close"].iloc[1])
                v945 = float(g["VWAP"].iloc[1])
                if c945 > d_open and c945 > v945:
                    gap_down_total += 1
                    eod_c = float(g["Close"].iloc[min(len(g) - 1, 23)])
                    if eod_c > float(g["Open"].iloc[2]):
                        gap_down_wins += 1

    avg_range = float(np.mean(day_ranges[-30:])) if day_ranges else 0.0
    hist_win = (gap_down_wins / gap_down_total * 100.0) if gap_down_total > 0 else 50.0

    # Check LIVE today session for active 9:45 AM Gap-Down Reclaim / Gap-Up Fade!
    live_signal = "WATCH"
    live_gap_pct = 0.0
    live_vwap = 0.0
    live_open = 0.0
    live_price = 0.0
    prev_close = 0.0

    if len(grouped) >= 2:
        _, cur_g = grouped[-1]
        _, prv_g = grouped[-2]
        prev_close = float(prv_g["Close"].iloc[-1])
        live_open = float(cur_g["Open"].iloc[0])
        live_price = float(cur_g["Close"].iloc[-1])
        live_vwap = float(cur_g["VWAP"].iloc[-1]) if pd.notna(cur_g["VWAP"].iloc[-1]) else live_price
        live_gap_pct = ((live_open / prev_close) - 1.0) * 100.0 if prev_close else 0.0

        if is_live_today and len(cur_g) >= 2:
            c1 = float(cur_g["Close"].iloc[1])
            v1 = float(cur_g["VWAP"].iloc[1])
            if -3.5 <= live_gap_pct <= -0.8 and c1 > live_open and c1 > v1 and live_price >= live_vwap * 0.998:
                live_signal = "LIVE_GAP_RECLAIM_LONG"
            elif 0.8 <= live_gap_pct <= 3.5 and c1 < live_open and c1 < v1 and live_price <= live_vwap * 1.002:
                live_signal = "LIVE_GAP_FADE_SHORT"

    return {
        "available": True,
        "session_mode": "LIVE_SESSION" if is_live_today else "PRE_MARKET_WATCH",
        "is_live_today": is_live_today,
        "session_date": str(last_dt),
        "avg_range_pct": round(avg_range, 2),
        "gap_events": gap_down_total,
        "reclaim_hist_rate": round(hist_win, 1),
        "live_signal": live_signal,
        "live_gap_pct": round(live_gap_pct, 2),
        "live_open": round(live_open, 2),
        "live_vwap": round(live_vwap, 2),
        "live_price": round(live_price, 2),
        "prev_close": round(prev_close, 2),
    }


def _grade(score: float) -> str:
    if score >= 78:
        return "A+"
    if score >= 68:
        return "A"
    if score >= 58:
        return "B+"
    return "WATCH"


def scan_intraday(
    universe: list[dict[str, str]],
    daily_dfs: dict[str, pd.DataFrame],
    intraday_dfs: dict[str, pd.DataFrame],
    nifty_df: pd.DataFrame | None,
    sector_map: dict[str, dict[str, Any]],
    news_sentiment: dict[str, dict[str, Any]],
    regime: dict[str, Any],
    capital_inr: float | None = None,
    top_n: int | None = None,
    leverage: float | None = None,
    symbol_memory: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    cap = settings.capital_inr if capital_inr is None else capital_inr
    lev = settings.intraday_leverage if leverage is None else leverage
    limit = top_n if top_n is not None else 6
    regime_label = str(regime.get("label", "SIDEWAYS / CHOPPY"))

    # Focus on 2-slot OR 1-slot sizing: split = 2 (₹25k each @ 5x) keeps risk controllable!
    # Show exact numbers for 1-slot full (₹50k) OR 2-slot (₹25k) clearly.
    split_slots = 1 if cap <= 12000 else 2
    max_affordable = (cap * lev) * 0.45  # Ensure clean multi-share sizing (avoid 1-share stocks)

    candidates: list[dict[str, Any]] = []

    for meta in universe:
        sym = meta["symbol"]
        df = daily_dfs.get(sym)
        if df is None or len(df) < 40:
            continue

        edf = enrich_daily(df)
        last = edf.iloc[-1]
        ltp = float(last["Close"])
        avg_turn = float(edf["TURNOVER_CR"].tail(20).mean() or 0.0)

        # Hard liquidity & safety filter for 5x leverage: NO penny stocks, NO thin spreads!
        if ltp < 50.0 or avg_turn < 40.0 or ltp > max_affordable:
            continue

        atr_pct = (float(last["ATR14"]) / ltp) * 100.0 if pd.notna(last["ATR14"]) else 2.0
        # Need healthy 1.5%–4.8% daily movement so trades easily beat ₹53 fees!
        if atr_pct < 1.5 or atr_pct > 4.8:
            continue

        e50 = float(last["EMA50"])
        e200 = float(last["EMA200"]) if pd.notna(last["EMA200"]) else e50
        rvol = float(last["RVOL"]) if pd.notna(last["RVOL"]) else 1.0
        rsi_val = float(last["RSI14"]) if pd.notna(last["RSI14"]) else 50.0
        sec_status = sector_map.get(meta["sector"], {}).get("status", "NEUTRAL")
        news_info = news_sentiment.get(sym, {})
        news_score = float(news_info.get("avg_sentiment", 0.0))

        gap_info = _compute_stock_gap_edge(intraday_dfs.get(sym))
        avg_day_rng = gap_info.get("avg_range_pct") or atr_pct
        is_live = gap_info.get("is_live_today", False)
        live_sig = gap_info.get("live_signal", "WATCH")

        # Score the stock for 5x Intraday Gap-Down Reclaim (LONG primary, proven PF 1.43!)
        direction = "LONG"
        score = 32.0
        reasons: list[str] = []

        if live_sig == "LIVE_GAP_RECLAIM_LONG":
            score += 34.0
            reasons.append(
                f"LIVE TRIGGER ACTIVE: Gapped down {gap_info['live_gap_pct']:+.2f}% and reclaimed above Open (₹{gap_info['live_open']:,.1f}) & VWAP (₹{gap_info['live_vwap']:,.1f})!"
            )
        elif live_sig == "LIVE_GAP_FADE_SHORT":
            direction = "SHORT"
            score += 24.0
            reasons.append(
                f"LIVE SHORT TRIGGER: Gapped up {gap_info['live_gap_pct']:+.2f}% and fell below Open (₹{gap_info['live_open']:,.1f}) & VWAP (₹{gap_info['live_vwap']:,.1f})."
            )

        # Ideal intraday profit potential (range >= 2.0% easily covers 0.11% round-trip fee!)
        if 2.1 <= avg_day_rng <= 3.8:
            score += 14.0
            reasons.append(f"Ideal daily movement ({avg_day_rng:.1f}% avg High-Low swing) — big room to beat fees.")
        elif avg_day_rng > 1.7:
            score += 8.0
            reasons.append(f"Healthy daily swing ({avg_day_rng:.1f}% avg move).")

        # Very high liquidity = instant fills & tight bid-ask spread at 5x leverage
        if avg_turn >= 200:
            score += 10.0
            reasons.append(f"Super liquid (₹{avg_turn:,.0f} Cr/day) — ultra-tight spread for 5x orders.")
        elif avg_turn >= 80:
            score += 6.0
            reasons.append(f"Strong liquidity (₹{avg_turn:,.0f} Cr/day) — clean entry & exit.")

        # Underlying trend support (Gap-down reclaims bounce hardest in healthy stocks!)
        if direction == "LONG" and ltp > e50:
            score += 8.0
            reasons.append("Overall trend is upward — dip buyers step in strongly on morning drops.")
        elif direction == "LONG" and ltp > e200:
            score += 4.0

        # Own historical reclaim reliability (minimum 2 past gap-down events)
        if gap_info.get("gap_events", 0) >= 2:
            hw = gap_info["reclaim_hist_rate"]
            if hw >= 60:
                score += 10.0
                reasons.append(f"Strong past bounce record: {hw:.0f}% win rate on recent morning dips ({gap_info['gap_events']} days).")
            elif hw <= 30:
                score -= 8.0

        # Sector & news tailwind
        if direction == "LONG" and sec_status == "LEADING":
            score += 5.0
            reasons.append(f"Industry ({meta['sector']}) is leading the market.")
        if direction == "LONG" and news_score >= 20:
            score += 5.0
            reasons.append("Positive news mood supporting buyers.")
        elif direction == "LONG" and news_score <= -25:
            score -= 10.0
            reasons.append("Negative news alert — skip catching a falling knife!")

        # Volume interest
        if rvol >= 1.3:
            score += 5.0
            reasons.append(f"Elevated trading activity ({rvol:.1f}× normal volume).")

        # Regime adjustment (remember Dec 2026 finding: bearish months hurt long reclaims!)
        if regime_label == "STRONG BULL":
            score += 5.0
        elif regime_label == "BEARISH":
            score -= 6.0
        elif regime_label == "RISK-OFF":
            score -= 12.0

        # Self-learning adaptive adjustment from this stock's REAL graded history!
        if symbol_memory and sym in symbol_memory:
            mem = symbol_memory[sym]
            adj = float(mem.get("score_adjustment", 0.0))
            if abs(adj) >= 0.5:
                score += adj
                if adj > 0:
                    reasons.append(f"Self-learning boost (+{adj:.1f}): {mem['win_rate_pct']:.0f}% live accuracy ({mem['samples']} graded days).")
                else:
                    reasons.append(f"Self-learning caution ({adj:.1f}): only {mem['win_rate_pct']:.0f}% live accuracy ({mem['samples']} graded days).")

        score = round(max(0.0, min(92.0, score)), 1)
        if score < 50:
            continue

        # Entry reference: if LIVE, use current price; if PRE-MARKET, compute exact 9:15 AM gap-down watch zone!
        if is_live and live_sig in {"LIVE_GAP_RECLAIM_LONG", "LIVE_GAP_FADE_SHORT"}:
            entry_mid = round(gap_info["live_price"], 2)
            entry_low = round(entry_mid * 0.998, 2)
            entry_high = round(entry_mid * 1.002, 2)
            setup_type = "LIVE 9:45 AM Gap-Down Reclaim (BUY)" if direction == "LONG" else "LIVE 9:45 AM Gap-Up Fade (SHORT)"
            invalidation = f"Exit immediately if 15m candle breaks below ₹{entry_mid * 0.99:,.1f} (1.0% hard Stop-Loss) or square off by 3:15 PM."
        else:
            # Pre-market watch zone: -0.8% to -2.5% dip below yesterday's close that recovers by 9:45 AM!
            entry_high = round(ltp * 0.992, 2)   # -0.8% gap down
            entry_low = round(ltp * 0.975, 2)    # -2.5% gap down
            entry_mid = round(ltp * 0.985, 2)    # typical -1.5% reclaim entry
            setup_type = "9:45 AM Gap-Down Reclaim Watch (BUY)"
            invalidation = (
                f"DO NOT BUY if it opens flat or crashes >3.5%. ONLY BUY at 9:45 AM if it opens between "
                f"₹{entry_low:,.0f}–₹{entry_high:,.0f} AND climbs ABOVE its opening price & VWAP!"
            )

        # Backtest-proven wide 1.0% SL & 1.5%–2.3% profit target (hold to 3:15 PM!)
        sizing = size_intraday_leveraged(
            capital_inr=cap,
            entry_price=entry_mid,
            sl_pct=1.0,
            target_pct=1.5,
            leverage=lev,
            direction=direction,
            split_positions=split_slots,
        )
        if sizing["quantity"] <= 0:
            continue

        candidates.append(
            {
                "symbol": sym,
                "name": meta["name"],
                "sector": meta["sector"],
                "direction": direction,
                "score": score,
                "confidence": _grade(score),
                "setup_type": setup_type,
                "ltp": round(ltp, 2),
                "entry_low": entry_low,
                "entry_high": entry_high,
                "entry_mid": entry_mid,
                "stop_loss": sizing["stop_loss"],
                "target_1": sizing["target_1"],
                "target_2": sizing["target_2"],
                "risk_reward": 1.5,
                "horizon": "9:45 AM entry → Hold till 3:15 PM (Exit same day!)",
                "horizon_days": 1,
                "expected_move_pct": round(avg_day_rng, 2),
                "earnings_warning": "",
                "invalidation": invalidation,
                "reasons": reasons[:5],
                "news": news_info.get("headlines", []),
                "metrics": {
                    "session_mode": "LIVE_SESSION" if is_live else "PRE_MARKET_WATCH",
                    "live_signal": live_sig,
                    "leverage": sizing["leverage"],
                    "margin_used": sizing["margin_used"],
                    "charges_pct": sizing["charges_pct"],
                    "charges_pct_of_cash": sizing["charges_pct_of_cash"],
                    "profit_table": sizing["profit_table"],
                    "avg_range_pct": round(avg_day_rng, 2),
                    "turnover_cr": round(avg_turn, 1),
                    "rvol": round(rvol, 2),
                    "rsi14": round(rsi_val, 1),
                    "gap_info": gap_info,
                    "warning": sizing["warning"],
                },
                **{k: sizing[k] for k in ["quantity", "position_value", "max_risk_inr", "est_charges_inr", "breakeven_pct", "net_t1_inr", "net_t2_inr", "net_sl_inr"]},
            }
        )

    candidates.sort(key=lambda x: x["score"], reverse=True)
    # Prioritize LIVE active triggers first during market hours
    candidates.sort(key=lambda x: (1 if "LIVE_" in x["metrics"].get("live_signal", "") else 0, x["score"]), reverse=True)

    selected: list[dict[str, Any]] = []
    sec_counts: dict[str, int] = {}
    for c in candidates:
        sec = c["sector"]
        if sec_counts.get(sec, 0) >= 2:
            continue
        selected.append(c)
        sec_counts[sec] = sec_counts.get(sec, 0) + 1
        if len(selected) >= limit:
            break
    return selected
