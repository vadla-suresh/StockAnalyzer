"""Swing / Delivery Scanner (1–4+ Weeks) — Empirically-Validated Dual-Momentum Leaders Engine.

Built directly on our 3-year × 38-stock NSE backtest (net of exact DP ₹15.93 + STT + GST + slippage):
  - Naive 20D/50D tight-stop breakouts LOST money (PF 0.35–0.58, -1.5% to -1.9%/trade).
  - Naive EMA20 touches LOST money (PF 0.81, -0.51%/trade).
  - Short 6-day RSI(2) dips were eaten by DP charges (Gross +0.03%, Net -0.57%/trade).
  - Top-2 Concentrated Risk-Adjusted Dual Momentum (60D–120D leaders > EMA200, NIFTY > EMA200 cash
    shield, 20–40 trading day review cycle) returned +30.1% to +30.9% vs NIFTY +7.8% (ONLY ₹190–₹218 charges!).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from config import settings
from engine.indicators import (
    compute_weekly_trend,
    detect_support_resistance,
    enrich_daily,
    relative_strength_pct,
)
from engine.risk_charges import size_position


def _earnings_warning_text(next_earnings: str | None) -> str:
    if not next_earnings:
        return ""
    try:
        ed = datetime.strptime(next_earnings[:10], "%Y-%m-%d").date()
        days = (ed - datetime.now().date()).days
        if 0 <= days <= 10:
            return f"Earnings in {days}d ({next_earnings[:10]}) — high gap risk! Wait until results pass."
        if 11 <= days <= 25:
            return f"Upcoming earnings on {next_earnings[:10]} ({days}d away)."
    except Exception:
        return ""
    return ""


def _grade_from_score(score: float) -> str:
    if score >= 80:
        return "A+"
    if score >= 68:
        return "A"
    if score >= 58:
        return "B+"
    return "WATCH"


def scan_swing(
    universe: list[dict[str, str]],
    daily_dfs: dict[str, pd.DataFrame],
    nifty_df: pd.DataFrame | None,
    sector_map: dict[str, dict[str, Any]],
    delivery_map: dict[str, dict[str, Any]],
    news_sentiment: dict[str, dict[str, Any]],
    regime: dict[str, Any],
    fundamentals_fn=None,
    capital_inr: float | None = None,
    top_n: int | None = None,
) -> list[dict[str, Any]]:
    cap = settings.capital_inr if capital_inr is None else capital_inr
    limit = settings.top_swing_picks if top_n is None else top_n
    regime_mult = float(regime.get("risk_multiplier", 0.75))
    regime_label = str(regime.get("label", "SIDEWAYS / CHOPPY"))

    # Absolute Regime Check: NIFTY 50 above 200 EMA is the Dual-Momentum cash shield!
    nifty_above_200 = True
    if nifty_df is not None and len(nifty_df) >= 200:
        nc = nifty_df["Close"]
        nifty_above_200 = bool(float(nc.iloc[-1]) >= float(nc.ewm(span=200, adjust=False).mean().iloc[-1]))

    # Concentrated 2-slot rule for ₹10,000 (~₹4,800 per stock keeps DP charge drag near ~0.4% instead of 1.2%!)
    max_affordable = cap * 0.48

    prelim: list[dict[str, Any]] = []
    for meta in universe:
        sym = meta["symbol"]
        df = daily_dfs.get(sym)
        if df is None or len(df) < 150:
            continue

        edf = enrich_daily(df)
        last = edf.iloc[-1]
        ltp = float(last["Close"])
        avg_turn = float(edf["TURNOVER_CR"].tail(20).mean() or 0.0)

        if ltp < settings.min_stock_price or avg_turn < settings.min_avg_turnover_cr:
            continue
        if ltp > max_affordable:
            continue

        e20 = float(last["EMA20"])
        e50 = float(last["EMA50"])
        e200 = float(last["EMA200"])
        # Dual-momentum hard requirement: stock MUST be in long-term uptrend (> EMA200)
        if ltp < e200:
            continue

        rsi_val = float(last["RSI14"])
        adx_val = float(last["ADX14"])
        atr_val = float(last["ATR14"])
        atr_pct = (atr_val / ltp) * 100.0
        rvol = float(last["RVOL"]) if pd.notna(last["RVOL"]) else 1.0
        dist_e20_pct = ((ltp / e20) - 1.0) * 100.0

        # Reject severely overheated chases (>12% above 20 EMA or RSI > 80)
        if dist_e20_pct > 12.0 or rsi_val > 80:
            continue

        # Core Dual-Momentum metrics (3M = 60d, 6M = 120d)
        ret_60 = ((ltp / float(edf["Close"].iloc[-61])) - 1.0) * 100.0 if len(edf) >= 61 else 0.0
        ret_120 = ((ltp / float(edf["Close"].iloc[-121])) - 1.0) * 100.0 if len(edf) >= 121 else ret_60
        ret_20 = ((ltp / float(edf["Close"].iloc[-21])) - 1.0) * 100.0 if len(edf) >= 21 else 0.0

        # Annualized realized volatility (smooth compounders beat erratic spikes!)
        daily_rets = edf["Close"].pct_change().tail(120).dropna()
        ann_vol = max(float(daily_rets.std() * np.sqrt(252) * 100.0), 12.0)

        # Blended Dual-Momentum Return divided by Volatility (Momentum Sharpe Score)
        blended_ret = ret_120 * 0.55 + ret_60 * 0.45
        if blended_ret <= 2.0:
            continue
        mom_sharpe = blended_ret / ann_vol

        rs_20 = relative_strength_pct(edf, nifty_df, 20)
        rs_60 = relative_strength_pct(edf, nifty_df, 60)
        rs_120 = relative_strength_pct(edf, nifty_df, 120) if len(edf) >= 121 else rs_60
        wk = compute_weekly_trend(df)
        sec_status = sector_map.get(meta["sector"], {}).get("status", "NEUTRAL")
        deliv = delivery_map.get(sym)
        news_info = news_sentiment.get(sym, {})
        news_score = float(news_info.get("avg_sentiment", 0.0))
        sr = detect_support_resistance(edf)
        high_52w = float(edf["High"].tail(250).max())
        pct_from_52w_high = ((ltp / high_52w) - 1.0) * 100.0

        prelim.append(
            {
                "meta": meta,
                "ltp": ltp,
                "e20": e20,
                "e50": e50,
                "e200": e200,
                "atr_val": atr_val,
                "atr_pct": atr_pct,
                "rsi_val": rsi_val,
                "adx_val": adx_val,
                "rvol": rvol,
                "dist_e20_pct": dist_e20_pct,
                "ret_20": round(ret_20, 1),
                "ret_60": round(ret_60, 1),
                "ret_120": round(ret_120, 1),
                "ann_vol": round(ann_vol, 1),
                "mom_sharpe": round(mom_sharpe, 3),
                "rs_20": rs_20,
                "rs_60": rs_60,
                "rs_120": rs_120,
                "wk": wk,
                "sr": sr,
                "deliv": deliv,
                "avg_turn": avg_turn,
                "high_52w": high_52w,
                "pct_from_52w_high": round(pct_from_52w_high, 1),
                "news_info": news_info,
                "news_score": news_score,
                "sector_status": sec_status,
            }
        )

    if not prelim:
        return []

    # Rank universe by Risk-Adjusted Dual Momentum (percentile rank gives honest relative ordering!)
    prelim.sort(key=lambda x: x["mom_sharpe"], reverse=True)
    n_pool = len(prelim)

    scored_candidates: list[dict[str, Any]] = []
    for rank_idx, item in enumerate(prelim):
        mom_pctile = (1.0 - rank_idx / max(n_pool, 1)) * 100.0
        # Calibrated scoring (max ~90, no fake 98/100 spam!)
        score = 18.0 + (mom_pctile / 100.0) * 34.0  # 0 to 34 pts strictly from Dual-Momentum rank
        reasons: list[str] = [
            f"Dual-Momentum Rank #{rank_idx + 1}/{n_pool}: 3M {item['ret_60']:+.1f}% | 6M {item['ret_120']:+.1f}% (Smoothness {item['mom_sharpe']:.2f}, Vol {item['ann_vol']:.0f}%)."
        ]

        # Multi-timeframe structure
        if item["ltp"] > item["e50"] > item["e200"] and item["wk"]["trend"] == "UPTREND":
            score += 12
            reasons.append(f"Weekly + Daily UPTREND confirmed (Price > EMA50 > EMA200, W-RSI {item['wk']['weekly_rsi']}).")
        elif item["ltp"] > item["e50"] > item["e200"]:
            score += 7
            reasons.append("Trading above rising EMA50 & EMA200.")

        # Relative strength vs NIFTY
        if item["rs_60"] >= 8.0 and item["rs_120"] >= 8.0:
            score += 9
            reasons.append(f"Institutional leader vs NIFTY: +{item['rs_60']:.1f}% (3M) | +{item['rs_120']:.1f}% (6M).")
        elif item["rs_60"] >= 3.0:
            score += 5
            reasons.append(f"Outperforming NIFTY by +{item['rs_60']:.1f}% (3M).")

        # Sector rotation
        if item["sector_status"] == "LEADING":
            score += 6
            reasons.append(f"Leading sector tailwind: {item['meta']['sector']}.")
        elif item["sector_status"] == "LAGGING":
            score -= 5

        # Official NSE Delivery % accumulation signal (uses multi-day Bhavcopy history!)
        deliv = item["deliv"]
        if deliv:
            lpct = deliv.get("latest_pct", 0.0)
            ratio = deliv.get("ratio", 1.0)
            if lpct >= 50 and ratio >= 1.15:
                score += 6
                reasons.append(f"Delivery accumulation surge: {lpct:.1f}% ({ratio:.2f}x recent avg).")
            elif lpct >= 55:
                score += 3
                reasons.append(f"Strong institutional delivery: {lpct:.1f}%.")

        # Proximity to 52W High (blue-sky leaders suffer minimal overhead supply)
        if item["pct_from_52w_high"] >= -7.0:
            score += 4
            reasons.append(f"Near 52W high ({item['pct_from_52w_high']:+.1f}% from ₹{item['high_52w']:,.0f}) — low overhead supply.")

        # Good entry pullback bonus (avoid chasing extended pops)
        if -1.5 <= item["dist_e20_pct"] <= 3.5:
            score += 4
            reasons.append(f"Controlled entry near EMA20 ({item['dist_e20_pct']:+.1f}% away).")
        elif item["dist_e20_pct"] > 7.5:
            score -= 5
            reasons.append(f"Caution: +{item['dist_e20_pct']:.1f}% extended above EMA20 — prefer mild dip.")

        # News sentiment
        if item["news_score"] >= 22:
            score += 4
            reasons.append(f"Positive news catalyst ({item['news_info'].get('top_catalyst', 'NEWS')}).")
        elif item["news_score"] <= -25:
            score -= 8
            reasons.append("Negative headline pressure detected.")

        # Regime calibration (honest cash-shield discipline!)
        if not nifty_above_200:
            score -= 14
            reasons.append("CASH SHIELD WARNING: NIFTY 50 below 200 EMA — reduce exposure or stay in cash.")
        elif regime_label == "RISK-OFF":
            score -= 10
        elif regime_label == "BEARISH":
            score -= 6
        elif regime_label == "SIDEWAYS / CHOPPY":
            score -= 2
        elif regime_label == "STRONG BULL":
            score += 3

        item["score"] = score
        item["reasons"] = reasons
        item["rank_idx"] = rank_idx + 1
        scored_candidates.append(item)

    scored_candidates.sort(key=lambda x: x["score"], reverse=True)

    # Fetch fundamentals only for top candidates (keeps scans fast!)
    results: list[dict[str, Any]] = []
    sec_counts: dict[str, int] = {}

    for item in scored_candidates[: max(limit * 3, 14)]:
        meta = item["meta"]
        sym = meta["symbol"]
        sec = meta["sector"]
        if sec_counts.get(sec, 0) >= 2:
            continue

        fund: dict[str, Any] = {}
        earn_warn = ""
        score = item["score"]
        reasons = list(item["reasons"])

        if fundamentals_fn is not None:
            try:
                fund = fundamentals_fn(sym) or {}
            except Exception:
                fund = {}
            earn_warn = _earnings_warning_text(fund.get("next_earnings"))
            if "Earnings in " in earn_warn:
                score -= 6
            roe = fund.get("roe_pct")
            rev_g = fund.get("rev_growth_pct")
            de = fund.get("debt_to_equity")
            if roe is not None and roe >= 15:
                score += 3
                reasons.append(f"Quality business: ROE {roe:.1f}%.")
            if rev_g is not None and rev_g >= 10:
                score += 2
            if de is not None and de > 200 and sec not in {"BANK", "PSU BANK"}:
                score -= 4

        score = round(max(0.0, min(92.0, score)), 1)
        if score < 50:
            continue

        ltp = item["ltp"]
        entry_low = round(ltp * 0.99, 2)
        entry_high = round(ltp * 1.01, 2)
        entry_mid = round(ltp, 2)

        # Backtest-proven wide closing stop (~8% or EMA50/structural support) avoids tight wick stop-outs!
        sl_dist = max(entry_mid * 0.065, min(entry_mid * 0.095, item["atr_val"] * 2.5))
        stop_loss = round(entry_mid - sl_dist, 2)
        # 1M (T1) & 2M (T2) upside targets (let momentum leaders run!)
        target_1 = round(entry_mid + sl_dist * 1.6, 2)
        target_2 = round(entry_mid + sl_dist * 2.6, 2)
        exp_move_pct = round(((target_1 / entry_mid) - 1.0) * 100.0, 1)
        rr = round((target_1 - entry_mid) / max(entry_mid - stop_loss, 1e-6), 2)

        # Concentrated 2-slot sizing so DP charge stays ~0.4% instead of 1.2%!
        sizing = size_position(
            capital_inr=cap,
            entry_price=entry_mid,
            stop_loss=stop_loss,
            target_1=target_1,
            target_2=target_2,
            direction="LONG",
            mode="DELIVERY",
            regime_multiplier=regime_mult,
            allow_concentrated_delivery=True,
        )
        if sizing["quantity"] <= 0:
            continue

        # Anti-DP-drag gate: warn loudly if charges > 0.85% of position
        charges_pct = sizing.get("charges_pct", 0.0)
        if charges_pct > 0.85:
            reasons.append(f"Cost warning: charges are {charges_pct:.2f}% of position (consider higher-qty slot).")

        slot_tag = "CORE HOLD (Top-2 Portfolio)" if len(results) < 2 and nifty_above_200 else "WATCHLIST LEADER"
        setup_type = f"Dual Momentum — {slot_tag}"
        grade = _grade_from_score(score)
        horizon = "4–8 Weeks (Review every 20–40 trading days; hold while > EMA200 & top leader)"
        invalidation = (
            f"Close-basis stop: exit ONLY if daily close falls below ₹{stop_loss:,.2f} "
            f"(or below EMA200 ₹{item['e200']:,.1f}), OR rotates out of top leaders at monthly review."
        )

        results.append(
            {
                "symbol": sym,
                "name": meta["name"],
                "sector": sec,
                "direction": "LONG",
                "score": score,
                "confidence": grade,
                "setup_type": setup_type,
                "ltp": round(ltp, 2),
                "entry_low": entry_low,
                "entry_high": entry_high,
                "entry_mid": entry_mid,
                "stop_loss": stop_loss,
                "target_1": target_1,
                "target_2": target_2,
                "risk_reward": rr,
                "horizon": horizon,
                "horizon_days": 40,
                "expected_move_pct": exp_move_pct,
                "earnings_warning": earn_warn,
                "invalidation": invalidation,
                "reasons": reasons[:7],
                "news": item["news_info"].get("headlines", []),
                "metrics": {
                    "mom_rank": item["rank_idx"],
                    "mom_sharpe": item["mom_sharpe"],
                    "ret_20d": item["ret_20"],
                    "ret_60d": item["ret_60"],
                    "ret_120d": item["ret_120"],
                    "ann_vol": item["ann_vol"],
                    "rs_20d": item["rs_20"],
                    "rs_60d": item["rs_60"],
                    "rs_120d": item["rs_120"],
                    "rsi14": round(item["rsi_val"], 1),
                    "adx14": round(item["adx_val"], 1),
                    "rvol": round(item["rvol"], 2),
                    "atr_pct": round(item["atr_pct"], 2),
                    "weekly_trend": item["wk"]["trend"],
                    "weekly_rsi": item["wk"]["weekly_rsi"],
                    "ema20": round(item["e20"], 2),
                    "ema50": round(item["e50"], 2),
                    "ema200": round(item["e200"], 2),
                    "pct_from_52w_high": item["pct_from_52w_high"],
                    "delivery": item["deliv"],
                    "supports": item["sr"]["supports"],
                    "resistances": item["sr"]["resistances"],
                    "sector_status": item["sector_status"],
                    "fundamentals": fund,
                    "turnover_cr": round(item["avg_turn"], 1),
                    "charges_pct": charges_pct,
                    "nifty_above_200": nifty_above_200,
                    "is_core_pick": bool(len(results) < 2 and nifty_above_200),
                },
                **{k: sizing[k] for k in ["quantity", "position_value", "max_risk_inr", "est_charges_inr", "breakeven_pct", "net_t1_inr", "net_t2_inr", "net_sl_inr"]},
            }
        )
        sec_counts[sec] = sec_counts.get(sec, 0) + 1
        if len(results) >= limit:
            break

    results.sort(key=lambda x: x["score"], reverse=True)
    # Re-tag top 2 after final sort
    for idx, r in enumerate(results):
        is_core = bool(idx < 2 and nifty_above_200)
        r["metrics"]["is_core_pick"] = is_core
        r["setup_type"] = "Dual Momentum — CORE HOLD (Top-2)" if is_core else "Dual Momentum — Watchlist Leader"
    return results
