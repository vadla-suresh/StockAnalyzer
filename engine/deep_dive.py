"""Full single-stock Deep-Dive Analyzer for ANY NSE symbol."""
from __future__ import annotations

from typing import Any

import pandas as pd

from config import settings
from db.database import Database
from engine.indicators import (
    classic_pivots,
    compute_weekly_trend,
    detect_candle_pattern,
    detect_support_resistance,
    enrich_daily,
    is_inside_day,
    is_nr7,
    relative_strength_pct,
    session_vwap,
)
from engine.news_sentiment import fetch_stock_news
from engine.risk_charges import size_position
from providers.yfinance_provider import YFinanceProvider


def analyze_single_stock(
    symbol: str,
    db: Database | None = None,
    capital_inr: float | None = None,
    mode: str = "DELIVERY",
) -> dict[str, Any]:
    sym = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
    cap = settings.capital_inr if capital_inr is None else capital_inr
    provider = YFinanceProvider(db=db)

    daily = provider.fetch_daily_single(sym, period="2y")
    if daily is None or daily.empty or len(daily) < 30:
        return {"ok": False, "error": f"Could not fetch sufficient price data for '{sym}.NS'. Check the NSE ticker spelling."}

    nifty = provider.fetch_daily_single("^NSEI", period="1y")
    intraday = provider.fetch_intraday_single(sym, interval="15m", period="5d")
    fund = provider.fetch_fundamentals(sym)
    company_name = fund.get("name") or sym
    news = fetch_stock_news(sym, company_name=company_name, limit=8)

    edf = enrich_daily(daily)
    last = edf.iloc[-1]
    prev = edf.iloc[-2]
    ltp = float(last["Close"])
    chg_1d = ((ltp / float(prev["Close"])) - 1.0) * 100.0
    chg_1w = ((ltp / float(edf["Close"].iloc[-6])) - 1.0) * 100.0 if len(edf) >= 6 else 0.0
    chg_1m = ((ltp / float(edf["Close"].iloc[-22])) - 1.0) * 100.0 if len(edf) >= 22 else 0.0
    chg_3m = ((ltp / float(edf["Close"].iloc[-65])) - 1.0) * 100.0 if len(edf) >= 65 else 0.0

    wk = compute_weekly_trend(daily)
    sr = detect_support_resistance(edf)
    pivots = classic_pivots(float(prev["High"]), float(prev["Low"]), float(prev["Close"]))
    rs_20 = relative_strength_pct(edf, nifty, 20)
    rs_60 = relative_strength_pct(edf, nifty, 60)
    candle = detect_candle_pattern(edf)
    nr7 = is_nr7(edf)
    inside = is_inside_day(edf)
    atr_val = float(last["ATR14"])
    atr_pct = (atr_val / ltp) * 100.0
    rsi_val = float(last["RSI14"])
    adx_val = float(last["ADX14"])
    rvol = float(last["RVOL"]) if pd.notna(last["RVOL"]) else 1.0
    e20, e50, e200 = float(last["EMA20"]), float(last["EMA50"]), float(last["EMA200"])

    # Verdict scorecard (0-100)
    score = 50.0
    bull_points: list[str] = []
    risk_points: list[str] = []

    if ltp > e20 > e50 > e200:
        score += 18
        bull_points.append("Full bullish moving-average alignment (Price > EMA20 > EMA50 > EMA200).")
    elif ltp < e20 < e50 < e200:
        score -= 18
        risk_points.append("Full bearish alignment (Price < EMA20 < EMA50 < EMA200).")
    elif ltp > e50:
        score += 8
        bull_points.append("Price holding above 50 EMA.")
    else:
        score -= 8
        risk_points.append("Price trading below 50 EMA.")

    if wk["trend"] == "UPTREND":
        score += 8
        bull_points.append(f"Weekly timeframe in UPTREND (RSI {wk['weekly_rsi']}).")
    elif wk["trend"] == "DOWNTREND":
        score -= 8
        risk_points.append(f"Weekly timeframe in DOWNTREND (RSI {wk['weekly_rsi']}).")

    if rs_20 >= 2.0:
        score += 7
        bull_points.append(f"Outperforming NIFTY by +{rs_20:.1f}% over 1M.")
    elif rs_20 <= -2.0:
        score -= 7
        risk_points.append(f"Lagging NIFTY by {rs_20:.1f}% over 1M.")

    if 48 <= rsi_val <= 68:
        score += 5
        bull_points.append(f"Healthy momentum RSI ({rsi_val:.1f}).")
    elif rsi_val >= 75:
        score -= 5
        risk_points.append(f"Overbought RSI ({rsi_val:.1f}) — pullback risk before entry.")
    elif rsi_val <= 30:
        risk_points.append(f"Oversold RSI ({rsi_val:.1f}) — watch for reversal confirmation.")

    if rvol >= 1.3:
        bull_points.append(f"Elevated volume ({rvol:.2f}x 20-day avg).")
    if nr7 or inside:
        bull_points.append("Narrow volatility compression (NR7/Inside Day) — breakout watch.")

    avg_sent = sum(n["sentiment_score"] for n in news) / len(news) if news else 0.0
    if avg_sent >= 20:
        score += 6
        bull_points.append(f"Positive news sentiment (+{avg_sent:.0f}/100).")
    elif avg_sent <= -20:
        score -= 6
        risk_points.append(f"Negative news sentiment ({avg_sent:.0f}/100).")

    score = round(max(0.0, min(100.0, score)), 1)
    if score >= 70:
        verdict = "BULLISH / BUY BIAS"
    elif score >= 55:
        verdict = "CONSTRUCTIVE / WATCH"
    elif score >= 42:
        verdict = "NEUTRAL / WAIT"
    else:
        verdict = "BEARISH / AVOID LONGS"

    # Build instant trade plan for selected mode
    if mode.upper() == "INTRADAY":
        sl_dist = max(ltp * 0.008, min(ltp * 0.018, atr_val * 0.55))
    else:
        sl_dist = max(ltp * 0.032, min(ltp * 0.075, atr_val * 1.6))
    direction = "LONG" if score >= 45 else "SHORT"
    if direction == "LONG":
        stop_loss = round(ltp - sl_dist, 2)
        target_1 = round(ltp + sl_dist * 1.8, 2)
        target_2 = round(ltp + sl_dist * 2.8, 2)
    else:
        stop_loss = round(ltp + sl_dist, 2)
        target_1 = round(ltp - sl_dist * 1.8, 2)
        target_2 = round(ltp - sl_dist * 2.8, 2)

    sizing = size_position(
        capital_inr=cap,
        entry_price=ltp,
        stop_loss=stop_loss,
        target_1=target_1,
        target_2=target_2,
        direction=direction,
        mode=mode,
    )

    if intraday is not None and not intraday.empty:
        intraday = intraday.copy()
        intraday["VWAP"] = session_vwap(intraday)

    deliv_info = db.get_latest_delivery_map().get(sym) if db else None

    return {
        "ok": True,
        "symbol": sym,
        "name": company_name,
        "ltp": round(ltp, 2),
        "chg_1d": round(chg_1d, 2),
        "chg_1w": round(chg_1w, 2),
        "chg_1m": round(chg_1m, 2),
        "chg_3m": round(chg_3m, 2),
        "score": score,
        "verdict": verdict,
        "direction": direction,
        "candle": candle,
        "nr7": nr7,
        "inside_day": inside,
        "rsi14": round(rsi_val, 1),
        "adx14": round(adx_val, 1),
        "atr_pct": round(atr_pct, 2),
        "rvol": round(rvol, 2),
        "rs_20": rs_20,
        "rs_60": rs_60,
        "weekly": wk,
        "sr": sr,
        "pivots": pivots,
        "ema20": round(e20, 2),
        "ema50": round(e50, 2),
        "ema200": round(e200, 2),
        "bull_points": bull_points,
        "risk_points": risk_points,
        "fundamentals": fund,
        "delivery": deliv_info,
        "news": news,
        "avg_news_sentiment": round(avg_sent, 1),
        "trade_plan": {
            "mode": mode.upper(),
            "direction": direction,
            "entry": round(ltp, 2),
            "stop_loss": stop_loss,
            "target_1": target_1,
            "target_2": target_2,
            "rr": round(abs(target_1 - ltp) / max(abs(ltp - stop_loss), 1e-6), 2),
            **sizing,
        },
        "daily_df": edf,
        "intraday_df": intraday,
    }
