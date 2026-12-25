"""End-to-end daily scan orchestrator tying all engines together."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Callable

from config import settings
from db.database import Database
from engine.intraday_scanner import scan_intraday
from engine.news_sentiment import (
    compute_symbol_sentiment,
    fetch_market_news,
    optional_gemini_brief,
)
from engine.regime import (
    analyze_global_cues,
    analyze_sector_rotation,
    compute_market_breadth,
    evaluate_market_regime,
)
from engine.intraday_forecast import predict_intraday_graph
from engine.self_learner import (
    get_symbol_adjustments,
    grade_pending_forecasts,
    log_forecast,
)
from engine.swing_scanner import scan_swing
from journal.tracker import update_paper_trades
from providers.nse_public import NSEPublicClient
from providers.universe import BENCHMARKS, GLOBAL_TICKERS, SECTOR_INDICES, get_universe
from providers.yfinance_provider import YFinanceProvider

logger = logging.getLogger(__name__)


def _build_deterministic_summary(
    regime: dict[str, Any],
    sectors: list[dict[str, Any]],
    intraday_picks: list[dict[str, Any]],
    swing_picks: list[dict[str, Any]],
    capital_inr: float,
) -> str:
    leading = [s["sector"] for s in sectors if s["status"] == "LEADING"][:3]
    lagging = [s["sector"] for s in sectors if s["status"] == "LAGGING"][:2]
    lines = [
        f"• Market Regime: {regime['label']} (Score {regime['score']}/100) — NIFTY 50: {regime.get('nifty_close')} ({regime.get('nifty_change_pct'):+.2f}%), India VIX: {regime.get('vix')} ({regime.get('vix_regime')})."
        if regime.get("nifty_change_pct") is not None
        else f"• Market Regime: {regime['label']} (Score {regime['score']}/100).",
        f"• Strategy Stance: {regime['stance']}",
        f"• Sector Leaders: {', '.join(leading) if leading else 'Mixed'} | Laggards: {', '.join(lagging) if lagging else 'None clear'}.",
    ]
    if intraday_picks:
        top_i = intraday_picks[0]
        lines.append(
            f"• Top Intraday Idea ({top_i['metrics'].get('leverage', settings.intraday_leverage):.0f}x): "
            f"{top_i['symbol']} ({top_i['direction']}, {top_i['confidence']} · {top_i['score']}) — "
            f"{top_i['setup_type']} | Qty {top_i['quantity']} (₹{top_i['position_value']:,.0f} trade, ₹{top_i['est_charges_inr']:.0f} fee)."
        )
    else:
        lines.append("• Intraday: No high-probability setups passed strict filters — cash is a valid position today.")
    if swing_picks:
        core = [p for p in swing_picks if p.get("metrics", {}).get("is_core_pick")][:2]
        if len(core) == 2:
            total_alloc = sum(p["position_value"] for p in core)
            cash_left = max(0.0, capital_inr - total_alloc)
            lines.append(
                f"• 🏆 Top-2 ₹{capital_inr:,.0f} Portfolio Plan (Dual Momentum, review every 4–8w): "
                f"Buy {core[0]['quantity']}× {core[0]['symbol']} (₹{core[0]['position_value']:,.0f}, {core[0]['confidence']}) + "
                f"{core[1]['quantity']}× {core[1]['symbol']} (₹{core[1]['position_value']:,.0f}, {core[1]['confidence']}) "
                f"| Cash Reserve: ₹{cash_left:,.0f} | Total Est. Charges: ₹{core[0]['est_charges_inr']+core[1]['est_charges_inr']:.0f}."
            )
        else:
            top_s = swing_picks[0]
            lines.append(
                f"• Top Swing/Delivery Leader: {top_s['symbol']} ({top_s['confidence']} · {top_s['score']}/100) — "
                f"Entry ₹{top_s['entry_mid']}, Close-SL ₹{top_s['stop_loss']}, T1 ₹{top_s['target_1']} (Qty {top_s['quantity']})."
            )
    else:
        lines.append("• Swing/Delivery: Cash Shield active / no qualifying momentum leaders — hold cash.")
    lines.append(
        f"• ₹{capital_inr:,.0f} Risk Guardrail: Max ₹{capital_inr * settings.max_risk_pct / 100:,.0f} risk/trade, stop trading intraday if down ₹{capital_inr * settings.daily_max_loss_pct / 100:,.0f} on the day."
    )
    return "\n".join(lines)


def run_full_scan(
    mode: str = "full",
    capital_inr: float | None = None,
    universe_level: str | None = None,
    db: Database | None = None,
    progress_cb: Callable[[str, float], None] | None = None,
) -> dict[str, Any]:
    """Run complete top-down market analysis and save scan + picks + paper trades."""
    cap = settings.capital_inr if capital_inr is None else capital_inr
    univ_lvl = universe_level or settings.scan_universe
    database = db or Database()
    provider = YFinanceProvider(db=database)
    nse = NSEPublicClient(db=database)

    def step(msg: str, pct: float) -> None:
        logger.info("[%.0f%%] %s", pct * 100, msg)
        if progress_cb:
            progress_cb(msg, pct)

    step("Loading NSE universe...", 0.05)
    universe = get_universe(univ_lvl)
    symbols = [u["symbol"] for u in universe]

    step("Fetching global macro cues & Indian benchmarks...", 0.15)
    bench_dfs = provider.fetch_raw_tickers_daily(BENCHMARKS, period="1y")
    global_ticker_map = {k: v["ticker"] for k, v in GLOBAL_TICKERS.items()}
    global_dfs = provider.fetch_raw_tickers_daily(global_ticker_map, period="1mo")
    sector_dfs = provider.fetch_raw_tickers_daily(SECTOR_INDICES, period="6mo")

    step("Fetching FII/DII flows...", 0.28)
    fii_dii = nse.fetch_fii_dii()

    step(f"Downloading daily OHLCV for {len(symbols)} liquid NSE stocks...", 0.40)
    daily_dfs = provider.fetch_daily_batch(symbols, period="1y")

    step("Syncing official NSE EOD Bhavcopy (OHLCV + 10D Delivery %) & market news...", 0.56)
    deliv_date, fetched_bhav = nse.sync_recent_bhavcopies(symbols, daily_dfs=daily_dfs, trading_days_back=10)
    logger.info("NSE Bhavcopy synced through %s (%d new files fetched)", deliv_date, fetched_bhav)
    delivery_map = database.get_latest_delivery_map()
    news_items = fetch_market_news(db=database, max_per_feed=22)
    recent_news = database.get_recent_news(hours=72, limit=180)
    sym_sentiment = compute_symbol_sentiment(recent_news)

    step("Computing Market Regime, breadth & sector rotation...", 0.66)
    nifty_df = bench_dfs.get("NIFTY 50")
    global_cues = analyze_global_cues(global_dfs, GLOBAL_TICKERS)
    sectors = analyze_sector_rotation(sector_dfs, nifty_df)
    sector_map = {s["sector"]: s for s in sectors}
    breadth = compute_market_breadth(daily_dfs)
    regime = evaluate_market_regime(bench_dfs, breadth, global_cues, fii_dii)

    # Grade previous forecasts first so today's scan immediately benefits from latest accuracy memory!
    forecasts_graded = grade_pending_forecasts(database, daily_dfs)
    sym_mem = get_symbol_adjustments(database)

    intraday_picks: list[dict[str, Any]] = []
    if mode.lower() in {"full", "morning", "post_open", "intraday"}:
        step("Fetching 15-min intraday candles for VWAP/ORB confirmation...", 0.76)
        # Fetch intraday for stocks passing quick daily affordability check
        affordable = [
            s for s in symbols
            if s in daily_dfs and not daily_dfs[s].empty and 50.0 <= float(daily_dfs[s]["Close"].iloc[-1]) <= (cap * settings.intraday_leverage) * 0.45
        ]
        intraday_dfs = provider.fetch_intraday_batch(affordable[:90], interval="15m", period="60d")
        step("Scoring Intraday 5x Gap-Down Reclaim setups (with self-learning memory)...", 0.83)
        intraday_picks = scan_intraday(
            universe=universe,
            daily_dfs=daily_dfs,
            intraday_dfs=intraday_dfs,
            nifty_df=nifty_df,
            sector_map=sector_map,
            news_sentiment=sym_sentiment,
            regime=regime,
            capital_inr=cap,
            leverage=settings.intraday_leverage,
            symbol_memory=sym_mem,
        )
        # Auto-log today's predicted intraday graph for each shortlisted pick (graded next session!)
        fc_dt = regime.get("nifty_date") or datetime.now().strftime("%Y-%m-%d")
        for p in intraday_picks:
            s_name = p["symbol"]
            fc = predict_intraday_graph(
                symbol=s_name,
                idf=intraday_dfs.get(s_name),
                daily_df=daily_dfs.get(s_name),
                sector_status=sector_map.get(p["sector"], {}).get("status", "NEUTRAL"),
                news_sentiment=float(sym_sentiment.get(s_name, {}).get("avg_sentiment", 0.0)),
                regime_label=str(regime.get("label", "SIDEWAYS / CHOPPY")),
                scenario_gap_pct=-1.2 if p["direction"] == "LONG" else 1.2,
            )
            if fc.get("ok"):
                log_forecast(database, fc, forecast_date=fc_dt)

    swing_picks: list[dict[str, Any]] = []
    if mode.lower() in {"full", "evening", "morning", "swing"}:
        step("Scoring Swing / Delivery setups (1w–1m, RS, Delivery%, Fundamentals)...", 0.90)
        swing_picks = scan_swing(
            universe=universe,
            daily_dfs=daily_dfs,
            nifty_df=nifty_df,
            sector_map=sector_map,
            delivery_map=delivery_map,
            news_sentiment=sym_sentiment,
            regime=regime,
            fundamentals_fn=provider.fetch_fundamentals,
            capital_inr=cap,
        )

    # Auto-grade prior paper trades against newly fetched daily bars
    step("Grading open paper trades against actual prices...", 0.95)
    graded_count = update_paper_trades(database, daily_dfs)

    summary_text = _build_deterministic_summary(regime, sectors, intraday_picks, swing_picks, cap)
    ai_context = f"{summary_text}\nGlobal cues: {global_cues[:5]}\nFII/DII: {fii_dii[:2]}"
    ai_brief = optional_gemini_brief(ai_context)
    if ai_brief:
        summary_text = f"{ai_brief}\n\n---\n{summary_text}"

    scan_date = regime.get("nifty_date") or datetime.now().strftime("%Y-%m-%d")
    scan_id = database.save_scan(
        mode=mode.upper(),
        scan_date=scan_date,
        capital_inr=cap,
        regime=regime,
        global_cues=global_cues,
        sectors=sectors,
        fii_dii=fii_dii,
        summary_text=summary_text,
        intraday_picks=intraday_picks,
        swing_picks=swing_picks,
    )

    step("Scan complete!", 1.0)
    return {
        "scan_id": scan_id,
        "scan_date": scan_date,
        "run_at": datetime.now().isoformat(),
        "mode": mode.upper(),
        "capital_inr": cap,
        "regime": regime,
        "global_cues": global_cues,
        "sectors": sectors,
        "fii_dii": fii_dii,
        "delivery_date": deliv_date,
        "news_fetched": len(news_items),
        "paper_trades_graded": graded_count,
        "forecasts_graded": forecasts_graded,
        "summary_text": summary_text,
        "intraday_picks": intraday_picks,
        "swing_picks": swing_picks,
    }
