"""Top-down Market Regime, Global Cues, Breadth, and Sector Rotation Engine."""
from __future__ import annotations

from typing import Any

import pandas as pd

from engine.indicators import ema, relative_strength_pct, rsi


def analyze_global_cues(global_dfs: dict[str, pd.DataFrame], ticker_meta: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for label, meta in ticker_meta.items():
        df = global_dfs.get(label)
        if df is None or len(df) < 2:
            continue
        last = float(df["Close"].iloc[-1])
        prev = float(df["Close"].iloc[-2])
        chg_pct = ((last / prev) - 1.0) * 100.0 if prev else 0.0
        chg_5d = ((last / float(df["Close"].iloc[-6])) - 1.0) * 100.0 if len(df) >= 6 else 0.0
        rows.append(
            {
                "name": label,
                "group": meta["group"],
                "last": round(last, 2),
                "change_pct": round(chg_pct, 2),
                "change_5d_pct": round(chg_5d, 2),
                "impact": meta["impact"],
                "date": df.index[-1].strftime("%Y-%m-%d"),
            }
        )
    return rows


def analyze_sector_rotation(
    sector_dfs: dict[str, pd.DataFrame], nifty_df: pd.DataFrame | None
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for sec, df in sector_dfs.items():
        if df is None or len(df) < 25:
            continue
        close = df["Close"]
        last = float(close.iloc[-1])
        chg_1d = ((last / float(close.iloc[-2])) - 1.0) * 100.0
        chg_1w = ((last / float(close.iloc[-6])) - 1.0) * 100.0 if len(df) >= 6 else 0.0
        chg_1m = ((last / float(close.iloc[-22])) - 1.0) * 100.0 if len(df) >= 22 else 0.0
        rs_1w = relative_strength_pct(df, nifty_df, 5) if nifty_df is not None else 0.0
        rs_1m = relative_strength_pct(df, nifty_df, 20) if nifty_df is not None else 0.0
        e20 = float(ema(close, 20).iloc[-1])
        e50 = float(ema(close, 50).iloc[-1]) if len(df) >= 50 else e20
        r = float(rsi(close, 14).iloc[-1])
        score = rs_1m * 0.6 + rs_1w * 0.4 + (1.5 if last > e20 else -1.5)
        if score >= 2.0 and last > e20:
            status = "LEADING"
        elif score <= -2.0 and last < e20:
            status = "LAGGING"
        else:
            status = "NEUTRAL"
        out.append(
            {
                "sector": sec,
                "close": round(last, 2),
                "chg_1d_pct": round(chg_1d, 2),
                "chg_1w_pct": round(chg_1w, 2),
                "chg_1m_pct": round(chg_1m, 2),
                "rs_1w": rs_1w,
                "rs_1m": rs_1m,
                "rsi": round(r, 1),
                "above_ema20": bool(last > e20),
                "above_ema50": bool(last > e50),
                "rank_score": round(score, 2),
                "status": status,
            }
        )
    out.sort(key=lambda x: x["rank_score"], reverse=True)
    return out


def compute_market_breadth(daily_dfs: dict[str, pd.DataFrame]) -> dict[str, Any]:
    adv = dec = unch = above20 = above50 = above200 = total = 0
    for df in daily_dfs.values():
        if df is None or len(df) < 25:
            continue
        total += 1
        c = df["Close"]
        last = float(c.iloc[-1])
        prev = float(c.iloc[-2])
        if last > prev * 1.0005:
            adv += 1
        elif last < prev * 0.9995:
            dec += 1
        else:
            unch += 1
        if last >= float(ema(c, 20).iloc[-1]):
            above20 += 1
        if len(df) >= 50 and last >= float(ema(c, 50).iloc[-1]):
            above50 += 1
        if len(df) >= 120 and last >= float(ema(c, 200).iloc[-1]):
            above200 += 1

    if total == 0:
        return {"total": 0, "adv": 0, "dec": 0, "ad_ratio": 1.0, "pct_above_ema20": 50.0, "pct_above_ema50": 50.0, "pct_above_ema200": 50.0}
    return {
        "total": total,
        "adv": adv,
        "dec": dec,
        "unch": unch,
        "ad_ratio": round(adv / max(dec, 1), 2),
        "pct_above_ema20": round((above20 / total) * 100.0, 1),
        "pct_above_ema50": round((above50 / total) * 100.0, 1),
        "pct_above_ema200": round((above200 / total) * 100.0, 1),
    }


def evaluate_market_regime(
    bench_dfs: dict[str, pd.DataFrame],
    breadth: dict[str, Any],
    global_cues: list[dict[str, Any]],
    fii_dii: list[dict[str, Any]],
) -> dict[str, Any]:
    """Produce composite Market Regime score (0-100) and strategist action guidance."""
    nifty = bench_dfs.get("NIFTY 50")
    bnf = bench_dfs.get("BANK NIFTY")
    vix_df = bench_dfs.get("INDIA VIX")

    score = 50.0
    notes: list[str] = []

    nifty_close = nifty_chg = nifty_rsi = None
    nifty_date = ""
    if nifty is not None and len(nifty) >= 25:
        nc = nifty["Close"]
        nifty_close = round(float(nc.iloc[-1]), 2)
        nifty_chg = round(((float(nc.iloc[-1]) / float(nc.iloc[-2])) - 1.0) * 100.0, 2)
        nifty_date = nifty.index[-1].strftime("%Y-%m-%d")
        e20 = float(ema(nc, 20).iloc[-1])
        e50 = float(ema(nc, 50).iloc[-1]) if len(nifty) >= 50 else e20
        e200 = float(ema(nc, 200).iloc[-1]) if len(nifty) >= 150 else e50
        nifty_rsi = round(float(rsi(nc, 14).iloc[-1]), 1)

        if nifty_close > e20:
            score += 8
            notes.append("NIFTY 50 is trading above its 20 EMA (short-term bullish).")
        else:
            score -= 8
            notes.append("NIFTY 50 is below its 20 EMA (short-term pressure).")

        if nifty_close > e50:
            score += 7
            notes.append("NIFTY 50 holds above its 50 EMA (healthy swing structure).")
        else:
            score -= 7
            notes.append("NIFTY 50 slipped below its 50 EMA (caution for swing longs).")

        if nifty_close > e200:
            score += 5
        else:
            score -= 5
            notes.append("NIFTY 50 is below its 200 EMA (bearish macro trend).")

    bnf_close = bnf_chg = None
    if bnf is not None and len(bnf) >= 2:
        bnf_close = round(float(bnf["Close"].iloc[-1]), 2)
        bnf_chg = round(((float(bnf["Close"].iloc[-1]) / float(bnf["Close"].iloc[-2])) - 1.0) * 100.0, 2)

    vix = None
    vix_regime = "NORMAL"
    if vix_df is not None and not vix_df.empty:
        vix = round(float(vix_df["Close"].iloc[-1]), 2)
        if vix < 13:
            vix_regime = "LOW_VOL"
            score += 5
            notes.append(f"India VIX is calm ({vix}) — clean breakout environment.")
        elif vix <= 18:
            vix_regime = "NORMAL"
        elif vix <= 23:
            vix_regime = "ELEVATED"
            score -= 8
            notes.append(f"India VIX elevated ({vix}) — cut position size & widen stops carefully.")
        else:
            vix_regime = "HIGH_RISK"
            score -= 18
            notes.append(f"India VIX spike ({vix}) — high intraday whipsaw risk! Favor cash/small size.")

    # Breadth impact
    pct50 = breadth.get("pct_above_ema50", 50.0)
    pct20 = breadth.get("pct_above_ema20", 50.0)
    if pct20 >= 65:
        score += 8
        notes.append(f"Strong breadth: {pct20}% of universe above 20 EMA.")
    elif pct20 <= 35:
        score -= 8
        notes.append(f"Weak breadth: only {pct20}% of universe above 20 EMA.")
    if pct50 >= 60:
        score += 5
    elif pct50 <= 35:
        score -= 5

    # Global cue bias
    us_chgs = [g["change_pct"] for g in global_cues if g["group"] == "US"]
    if us_chgs:
        avg_us = sum(us_chgs) / len(us_chgs)
        if avg_us >= 0.7:
            score += 4
            notes.append(f"Global risk-on: US indices avg +{avg_us:.2f}%.")
        elif avg_us <= -0.7:
            score -= 4
            notes.append(f"Global risk-off: US indices avg {avg_us:.2f}%.")

    crude = next((g for g in global_cues if "BRENT" in g["name"]), None)
    if crude and crude["change_pct"] >= 2.5:
        score -= 3
        notes.append(f"Brent crude jumped +{crude['change_pct']:.2f}% (headwind for India).")

    # FII/DII bias
    if fii_dii:
        latest_flow = fii_dii[0]
        fii_net = float(latest_flow.get("fii_net") or 0.0)
        dii_net = float(latest_flow.get("dii_net") or 0.0)
        if fii_net > 500:
            score += 4
            notes.append(f"FIIs net buyers (+₹{fii_net:,.0f} Cr) on {latest_flow['trade_date']}.")
        elif fii_net < -1500:
            score -= 5
            notes.append(f"Heavy FII selling (₹{fii_net:,.0f} Cr) on {latest_flow['trade_date']}.")
        if dii_net > 1000:
            notes.append(f"DIIs absorbing supply (+₹{dii_net:,.0f} Cr).")

    score = round(max(0.0, min(100.0, score)), 1)

    if score >= 70 and vix_regime != "HIGH_RISK":
        label = "STRONG BULL"
        risk_multiplier = 1.0
        stance = "Favor LONG breakouts & pullbacks in leading sectors. Avoid counter-trend shorts."
    elif score >= 56 and vix_regime != "HIGH_RISK":
        label = "BULLISH"
        risk_multiplier = 0.85
        stance = "Selective LONG setups in strong sectors with defined stops."
    elif score >= 44:
        label = "SIDEWAYS / CHOPPY"
        risk_multiplier = 0.65
        stance = "Reduce size & trade quick levels. Focus on relative-strength winners and tight stops."
    elif score >= 30:
        label = "BEARISH"
        risk_multiplier = 0.5
        stance = "Defensive mode: avoid chasing swing longs; focus on intraday shorts or cash."
    else:
        label = "RISK-OFF"
        risk_multiplier = 0.25
        stance = "Capital preservation! Sitting in cash beats forcing low-odds trades."

    return {
        "score": score,
        "label": label,
        "risk_multiplier": risk_multiplier,
        "stance": stance,
        "nifty_close": nifty_close,
        "nifty_change_pct": nifty_chg,
        "nifty_rsi": nifty_rsi,
        "nifty_date": nifty_date,
        "banknifty_close": bnf_close,
        "banknifty_change_pct": bnf_chg,
        "vix": vix,
        "vix_regime": vix_regime,
        "breadth": breadth,
        "notes": notes,
    }
