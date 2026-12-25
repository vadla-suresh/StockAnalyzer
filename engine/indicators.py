"""Pure pandas/numpy technical indicator library for NSE equity analysis."""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window=window, min_periods=window).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100.0 - (100.0 / (1.0 + rs))
    return out.fillna(50.0)


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[pd.Series, pd.Series, pd.Series]:
    macd_line = ema(series, fast) - ema(series, slow)
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["Close"].shift(1)
    tr1 = df["High"] - df["Low"]
    tr2 = (df["High"] - prev_close).abs()
    tr3 = (df["Low"] - prev_close).abs()
    return pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    tr = true_range(df)
    return tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def adx(df: pd.DataFrame, period: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    high = df["High"]
    low = df["Low"]
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = pd.Series(np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=df.index)

    tr_s = true_range(df).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    plus_di = 100.0 * (plus_dm.ewm(alpha=1 / period, min_periods=period, adjust=False).mean() / tr_s.replace(0, np.nan))
    minus_di = 100.0 * (minus_dm.ewm(alpha=1 / period, min_periods=period, adjust=False).mean() / tr_s.replace(0, np.nan))
    dx = 100.0 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan))
    adx_val = dx.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    return adx_val.fillna(0.0), plus_di.fillna(0.0), minus_di.fillna(0.0)


def bollinger(series: pd.Series, window: int = 20, num_std: float = 2.0) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    mid = sma(series, window)
    std = series.rolling(window=window, min_periods=window).std()
    upper = mid + num_std * std
    lower = mid - num_std * std
    width_pct = ((upper - lower) / mid.replace(0, np.nan)) * 100.0
    return mid, upper, lower, width_pct


def session_vwap(intraday_df: pd.DataFrame) -> pd.Series:
    """Intraday VWAP resetting each trading session."""
    if intraday_df.empty:
        return pd.Series(dtype=float)
    tp = (intraday_df["High"] + intraday_df["Low"] + intraday_df["Close"]) / 3.0
    vol = intraday_df["Volume"].fillna(0.0).clip(lower=0.0)
    dates = intraday_df.index.date
    pv = (tp * vol).groupby(dates).cumsum()
    cv = vol.groupby(dates).cumsum().replace(0, np.nan)
    return (pv / cv).ffill()


def classic_pivots(high: float, low: float, close: float) -> dict[str, float]:
    pp = (high + low + close) / 3.0
    r1 = 2 * pp - low
    s1 = 2 * pp - high
    r2 = pp + (high - low)
    s2 = pp - (high - low)
    return {
        "PP": round(pp, 2),
        "R1": round(r1, 2),
        "R2": round(r2, 2),
        "S1": round(s1, 2),
        "S2": round(s2, 2),
    }


def enrich_daily(df: pd.DataFrame) -> pd.DataFrame:
    """Add full suite of daily indicators to an OHLCV DataFrame."""
    out = df.copy()
    close = out["Close"]
    out["EMA9"] = ema(close, 9)
    out["EMA20"] = ema(close, 20)
    out["EMA50"] = ema(close, 50)
    out["EMA200"] = ema(close, 200)
    out["SMA20"] = sma(close, 20)
    out["RSI14"] = rsi(close, 14)
    m, ms, mh = macd(close)
    out["MACD"] = m
    out["MACD_SIGNAL"] = ms
    out["MACD_HIST"] = mh
    out["ATR14"] = atr(out, 14)
    out["ATR_PCT"] = (out["ATR14"] / close.replace(0, np.nan)) * 100.0
    adx_v, pdi, mdi = adx(out, 14)
    out["ADX14"] = adx_v
    out["PLUS_DI"] = pdi
    out["MINUS_DI"] = mdi
    _, bb_u, bb_l, bb_w = bollinger(close, 20, 2.0)
    out["BB_UPPER"] = bb_u
    out["BB_LOWER"] = bb_l
    out["BB_WIDTH"] = bb_w
    out["VOL_SMA20"] = sma(out["Volume"], 20)
    out["RVOL"] = out["Volume"] / out["VOL_SMA20"].replace(0, np.nan)
    out["TURNOVER_CR"] = (out["Close"] * out["Volume"]) / 1e7
    out["RANGE"] = out["High"] - out["Low"]
    return out


def compute_weekly_trend(df: pd.DataFrame) -> dict[str, str | float | bool]:
    """Resample daily OHLCV to weekly bars to verify higher-timeframe alignment."""
    if df is None or len(df) < 60:
        return {"trend": "UNKNOWN", "weekly_rsi": 50.0, "above_wema10": False, "above_wema20": False}
    w = (
        df.resample("W-FRI")
        .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
        .dropna(subset=["Close"])
    )
    if len(w) < 12:
        return {"trend": "UNKNOWN", "weekly_rsi": 50.0, "above_wema10": False, "above_wema20": False}
    w_ema10 = ema(w["Close"], 10).iloc[-1]
    w_ema20 = ema(w["Close"], 20).iloc[-1]
    w_rsi = float(rsi(w["Close"], 14).iloc[-1])
    last_c = float(w["Close"].iloc[-1])
    above10 = last_c >= w_ema10
    above20 = last_c >= w_ema20
    if above10 and above20 and w_ema10 >= w_ema20:
        trend = "UPTREND"
    elif (not above10) and (not above20) and w_ema10 < w_ema20:
        trend = "DOWNTREND"
    else:
        trend = "TRANSITION"
    return {
        "trend": trend,
        "weekly_rsi": round(w_rsi, 1),
        "above_wema10": bool(above10),
        "above_wema20": bool(above20),
    }


def detect_support_resistance(df: pd.DataFrame, lookback: int = 90) -> dict[str, list[float]]:
    """Simple swing-pivot S/R clustering."""
    sub = df.tail(lookback)
    if len(sub) < 15:
        return {"supports": [], "resistances": []}
    highs = sub["High"].values
    lows = sub["Low"].values
    last_c = float(sub["Close"].iloc[-1])
    piv_h, piv_l = [], []
    for i in range(2, len(sub) - 2):
        if highs[i] >= max(highs[i - 2 : i + 3]):
            piv_h.append(float(highs[i]))
        if lows[i] <= min(lows[i - 2 : i + 3]):
            piv_l.append(float(lows[i]))

    def cluster(levels: list[float], tol: float = 0.015) -> list[float]:
        if not levels:
            return []
        levels = sorted(levels)
        groups: list[list[float]] = [[levels[0]]]
        for lv in levels[1:]:
            if abs(lv - groups[-1][-1]) / groups[-1][-1] <= tol:
                groups[-1].append(lv)
            else:
                groups.append([lv])
        # Sort by touch count then proximity
        scored = sorted(groups, key=lambda g: (len(g), -abs(np.mean(g) - last_c)), reverse=True)
        return [round(float(np.mean(g)), 2) for g in scored[:4]]

    supports = sorted([s for s in cluster(piv_l) if s <= last_c * 1.005], reverse=True)
    resistances = sorted([r for r in cluster(piv_h) if r >= last_c * 0.995])
    return {"supports": supports[:3], "resistances": resistances[:3]}


def is_nr7(df: pd.DataFrame) -> bool:
    """True if latest session has the narrowest high-low range of the last 7 sessions."""
    if len(df) < 8:
        return False
    ranges = (df["High"] - df["Low"]).tail(7)
    return bool(ranges.iloc[-1] <= ranges.min() * 1.0001)


def is_inside_day(df: pd.DataFrame) -> bool:
    if len(df) < 3:
        return False
    cur = df.iloc[-1]
    prev = df.iloc[-2]
    return bool(cur["High"] <= prev["High"] and cur["Low"] >= prev["Low"])


def detect_candle_pattern(df: pd.DataFrame) -> str:
    if len(df) < 2:
        return "NONE"
    c = df.iloc[-1]
    p = df.iloc[-2]
    body = abs(c["Close"] - c["Open"])
    rng = max(c["High"] - c["Low"], 1e-6)
    upper_wick = c["High"] - max(c["Close"], c["Open"])
    lower_wick = min(c["Close"], c["Open"]) - c["Low"]
    bull = c["Close"] > c["Open"]
    pbull = p["Close"] > p["Open"]

    if bull and (not pbull) and c["Close"] >= p["Open"] and c["Open"] <= p["Close"] and body > abs(p["Close"] - p["Open"]):
        return "BULLISH_ENGULFING"
    if (not bull) and pbull and c["Open"] >= p["Close"] and c["Close"] <= p["Open"] and body > abs(p["Close"] - p["Open"]):
        return "BEARISH_ENGULFING"
    if lower_wick >= 2.0 * max(body, rng * 0.05) and upper_wick <= rng * 0.25:
        return "HAMMER"
    if upper_wick >= 2.0 * max(body, rng * 0.05) and lower_wick <= rng * 0.25:
        return "SHOOTING_STAR"
    if c["High"] <= p["High"] and c["Low"] >= p["Low"]:
        return "INSIDE_BAR"
    if body / rng >= 0.72:
        return "BULL_MARUBOZU" if bull else "BEAR_MARUBOZU"
    return "NONE"


def relative_strength_pct(stock_df: pd.DataFrame, bench_df: pd.DataFrame, lookback: int = 20) -> float:
    """Excess return of stock over benchmark over `lookback` sessions (%)."""
    if stock_df is None or bench_df is None or len(stock_df) <= lookback or len(bench_df) <= lookback:
        return 0.0
    s_ret = (stock_df["Close"].iloc[-1] / stock_df["Close"].iloc[-1 - lookback] - 1.0) * 100.0
    b_ret = (bench_df["Close"].iloc[-1] / bench_df["Close"].iloc[-1 - lookback] - 1.0) * 100.0
    return round(float(s_ret - b_ret), 2)
