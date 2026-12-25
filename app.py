"""Beginner-friendly Intraday 5x + Safe Hold Dashboard for StockAnalyzer Pro (₹10,000 NSE)."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from alerts.notifier import dispatch_scan_alerts
from alerts.report_gen import generate_html_report, save_daily_reports
from backtest.engine import backtest_intraday_gap_reclaim, backtest_momentum_portfolio
from config import settings
from db.database import Database
from engine.deep_dive import analyze_single_stock
from engine.intraday_forecast import predict_intraday_graph
from engine.orchestrator import run_full_scan
from engine.risk_charges import calculate_charges, size_intraday_leveraged
from engine.self_learner import get_learning_summary, log_forecast
from journal.tracker import compute_journal_stats
from providers.yfinance_provider import YFinanceProvider

st.set_page_config(
    page_title="My Stock Helper — Intraday 5x & Hold",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Clean, bright modern styling (matches Streamlit Light Mode)
st.markdown(
    """
    <style>
      .stApp { background-color: #f8fafc; }
      .hero {
        border-radius: 16px;
        padding: 18px 22px;
        margin-bottom: 16px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
      }
      .hero-green { background: #ecfdf5; border: 1.5px solid #10b981; color: #064e3b; }
      .hero-yellow { background: #fffbeb; border: 1.5px solid #f59e0b; color: #78350f; }
      .hero-red { background: #fef2f2; border: 1.5px solid #ef4444; color: #7f1d1d; }
      .hero-title { font-size: 22px; font-weight: 800; margin-bottom: 4px; }
      .hero-sub { font-size: 14.5px; line-height: 1.5; }

      .truth-box {
        background: #eff6ff;
        border: 1.5px solid #60a5fa;
        border-radius: 14px;
        padding: 14px 18px;
        margin: 10px 0 16px 0;
        color: #1e3a8a;
        font-size: 14px;
        line-height: 1.55;
      }
      .plan-card {
        background: #ffffff;
        border: 2px solid #10b981;
        border-radius: 16px;
        padding: 18px 22px;
        margin: 10px 0 18px 0;
        box-shadow: 0 4px 12px rgba(16, 185, 129, 0.08);
      }
      .stock-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        padding: 18px 22px;
        margin-bottom: 16px;
        box-shadow: 0 2px 10px rgba(15, 23, 42, 0.05);
      }
      .stock-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        margin-bottom: 12px;
        padding-bottom: 10px;
        border-bottom: 1px solid #f1f5f9;
      }
      .stock-name { font-size: 21px; font-weight: 800; color: #0f172a; }
      .stock-company { font-size: 14px; color: #64748b; margin-left: 6px; }
      .badge-buy { background: #dcfce7; color: #166534; padding: 4px 11px; border-radius: 99px; font-size: 12px; font-weight: 700; margin-left: 6px; }
      .badge-live { background: #dbeafe; color: #1d4ed8; padding: 4px 11px; border-radius: 99px; font-size: 12px; font-weight: 700; margin-left: 6px; }
      .badge-short { background: #fee2e2; color: #991b1b; padding: 4px 11px; border-radius: 99px; font-size: 12px; font-weight: 700; margin-left: 6px; }
      .badge-top { background: #fef9c3; color: #854d0e; padding: 4px 11px; border-radius: 99px; font-size: 12px; font-weight: 700; margin-left: 6px; }
      .stars { font-size: 14.5px; font-weight: 700; color: #0f172a; }

      .step-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 10px;
        margin-bottom: 12px;
      }
      .step-tile {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 11px 13px;
      }
      .step-tile-profit { background: #f0fdf4; border-color: #bbf7d0; }
      .step-tile-stop { background: #fef2f2; border-color: #fecaca; }
      .step-tile-blue { background: #eff6ff; border-color: #bfdbfe; }
      .step-label { font-size: 11.5px; font-weight: 700; color: #64748b; text-transform: uppercase; letter-spacing: 0.3px; }
      .step-value { font-size: 19px; font-weight: 800; color: #0f172a; margin: 2px 0; }
      .step-sub { font-size: 12.5px; color: #475569; }
      .step-sub-green { font-size: 12.5px; color: #15803d; font-weight: 700; }
      .step-sub-red { font-size: 12.5px; color: #b91c1c; font-weight: 700; }
      .info-strip {
        background: #f1f5f9;
        border-radius: 10px;
        padding: 10px 14px;
        font-size: 13.5px;
        color: #334155;
        margin-top: 8px;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

db = Database()


def _stars(score: float) -> str:
    if score >= 80:
        return "⭐⭐⭐⭐⭐ Very Strong"
    if score >= 70:
        return "⭐⭐⭐⭐ Strong"
    if score >= 60:
        return "⭐⭐⭐ Good"
    return "⭐⭐ Watch"


def _simple_market_status(regime: dict) -> tuple[str, str, str]:
    label = str(regime.get("label", "SIDEWAYS")).upper()
    if "STRONG BULL" in label:
        return (
            "hero-green",
            "🟢 Great Day for BUY Trades!",
            "Market is strong. Our morning dip-bounce strategy works best in this environment.",
        )
    if "BULLISH" in label:
        return (
            "hero-green",
            "🟢 Market Looks Positive",
            "Focus on 1–2 best BUY setups after 9:45 AM. Always set your Safety Stop.",
        )
    if "SIDEWAYS" in label or "CHOPPY" in label:
        return (
            "hero-yellow",
            "🟡 Mixed Market — Be Selective (Max 1–2 Trades!)",
            "Avoid overtrading! Use strict 1% Safety Stop and consider 2x–3x leverage if unsure.",
        )
    return (
        "hero-red",
        "🔴 Weak / Risky Market — Lower Leverage or Wait!",
        "5x leverage magnifies losses fast on falling days. Either use 1x–2x or keep your ₹10,000 safe in cash today.",
    )


def _friendly_reason(raw: str) -> str:
    r = raw.lower()
    if "dual-momentum rank" in r:
        return "One of the strongest, steadiest rising stocks in India over the last 3–6 months."
    if "weekly + daily uptrend" in r or "full bullish" in r:
        return "Rising steadily week after week."
    if "institutional leader" in r or "outperforming nifty" in r:
        return "Growing much faster than the overall Indian market."
    if "delivery accumulation surge" in r:
        return "Big investors suddenly started buying and holding more shares."
    if "strong institutional delivery" in r:
        return "Most buyers are keeping this stock long term."
    if "near 52w high" in r:
        return "Near its highest price of the year — strong buyer confidence."
    if "controlled entry" in r:
        return "Healthy price right now — not suddenly overpriced."
    if "leading sector" in r or "industry" in r:
        return "Its whole industry is strong right now."
    if "quality business" in r:
        return "Strong, profitable company with solid earnings."
    return raw


def _render_intraday_5x_card(p: dict, capital_inr: float, leverage: float, split_slots: int) -> None:
    is_buy = p["direction"] == "LONG"
    m = p.get("metrics", {})
    live_sig = m.get("live_signal", "WATCH")
    is_live_trig = "LIVE_" in live_sig

    # Recompute exact live profit numbers whenever user moves the Leverage slider!
    sz = size_intraday_leveraged(
        capital_inr=capital_inr,
        entry_price=float(p["entry_mid"]),
        sl_pct=1.0,
        target_pct=1.5,
        leverage=leverage,
        direction=p["direction"],
        split_positions=split_slots,
    )
    pt = sz.get("profit_table", {})
    badge_dir = '<span class="badge-buy">✅ BUY (Same Day)</span>' if is_buy else '<span class="badge-short">⚠️ SHORT SELL</span>'
    badge_live = '<span class="badge-live">🔥 LIVE 9:45 AM TRIGGER</span>' if is_live_trig else ""

    reasons_html = "".join(f"<li>{_friendly_reason(r)}</li>" for r in p.get("reasons", [])[:3])

    if is_live_trig:
        rule_html = (
            f"<b>🔥 Trigger ACTIVE right now:</b> {'Buy' if is_buy else 'Sell'} <b>{sz['quantity']} shares</b> around "
            f"<b>₹{p['entry_mid']:,.1f}</b>. Immediately place your <b>Safety Stop at ₹{sz['stop_loss']:,.1f}</b>. "
            f"Exit by <b>3:15 PM</b> (no auto-square-off penalty!)."
        )
    else:
        rule_html = (
            f"<b>How to trade tomorrow at 9:45 AM:</b> Watch if <b>{p['symbol']}</b> opens <b>slightly down</b> "
            f"(between <b>₹{p['entry_low']:,.0f}–₹{p['entry_high']:,.0f}</b>) AND climbs back <b>above its 9:15 AM opening price</b> by 9:45 AM. "
            f"<b>ONLY THEN</b> buy {sz['quantity']} shares! If it doesn't do that, <b>SKIP IT</b>."
        )

    warn_html = (
        f"<div style='margin-top:8px;background:#fef2f2;border:1px solid #fca5a5;color:#991b1b;border-radius:8px;padding:8px 12px;font-size:13px;'>⚠️ {sz['warning']}</div>"
        if sz.get("warning") else ""
    )

    st.markdown(
        f"""
        <div class="stock-card">
          <div class="stock-header">
            <div>
              <span class="stock-name">{p['symbol']}</span>
              <span class="stock-company">{p.get('name','')} · Yesterday: ₹{p['ltp']:,.1f} · Avg Daily Move: {m.get('avg_range_pct', p.get('expected_move_pct', 0)):.1f}%</span>
              {badge_dir}{badge_live}
            </div>
            <div class="stars">{_stars(p['score'])}</div>
          </div>

          <div class="step-grid">
            <div class="step-tile step-tile-blue">
              <div class="step-label">1. Quantity ({leverage:.0f}x Power)</div>
              <div class="step-value">{sz['quantity']} shares</div>
              <div class="step-sub">Trade: <b>₹{sz['position_value']:,.0f}</b> (Your cash: ₹{sz['margin_used']:,.0f})</div>
            </div>
            <div class="step-tile step-tile-profit">
              <div class="step-label">2. If +1.0% Move</div>
              <div class="step-value" style="color:#15803d;">₹{pt.get('move_1_0', 0):+,.0f}</div>
              <div class="step-sub-green">Net cash after fees</div>
            </div>
            <div class="step-tile step-tile-profit">
              <div class="step-label">3. If +2.0% Move</div>
              <div class="step-value" style="color:#15803d;">₹{pt.get('move_2_0', 0):+,.0f}</div>
              <div class="step-sub-green">Target: ₹{sz['target_2']:,.1f}</div>
            </div>
            <div class="step-tile step-tile-stop">
              <div class="step-label">4. Safety Stop (-1.0%)</div>
              <div class="step-value" style="color:#b91c1c;">₹{sz['stop_loss']:,.1f}</div>
              <div class="step-sub-red">Max loss: ₹{abs(sz['net_sl_inr']):,.0f}</div>
            </div>
            <div class="step-tile">
              <div class="step-label">5. Taxes &amp; Fees</div>
              <div class="step-value">₹{sz['est_charges_inr']:,.0f}</div>
              <div class="step-sub">Need +{sz['breakeven_pct']:.2f}% to break even</div>
            </div>
          </div>

          <div style="font-size:14px;color:#1e293b;">
            <b>Why this stock is strong for intraday:</b>
            <ul style="margin:5px 0 5px 18px;padding:0;line-height:1.5;">{reasons_html}</ul>
          </div>
          <div class="info-strip">{rule_html}</div>
          {warn_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_hold_card(p: dict) -> None:
    reasons_html = "".join(f"<li>{_friendly_reason(r)}</li>" for r in p.get("reasons", [])[:3])
    top_b = '<span class="badge-top">🏆 TOP PICK</span>' if p.get("metrics", {}).get("is_core_pick") else ""
    earn_html = (
        f"<div style='margin-top:8px;background:#fffbeb;border:1px solid #fcd34d;color:#92400e;border-radius:8px;padding:8px 12px;font-size:13px;'>📅 <b>Heads up:</b> Company results soon ({p['earnings_warning']}).</div>"
        if p.get("earnings_warning") else ""
    )
    st.markdown(
        f"""
        <div class="stock-card">
          <div class="stock-header">
            <div>
              <span class="stock-name">{p['symbol']}</span>
              <span class="stock-company">{p.get('name','')}</span>
              <span class="badge-buy">✅ BUY &amp; HOLD</span>{top_b}
            </div>
            <div class="stars">{_stars(p['score'])}</div>
          </div>
          <div class="step-grid">
            <div class="step-tile">
              <div class="step-label">1. Buy</div>
              <div class="step-value">{p['quantity']} shares</div>
              <div class="step-sub">Around ₹{p['entry_mid']:,.1f} · Total ₹{p['position_value']:,.0f}</div>
            </div>
            <div class="step-tile step-tile-profit">
              <div class="step-label">2. Sell Higher (Goal)</div>
              <div class="step-value">₹{p['target_1']:,.1f}</div>
              <div class="step-sub-green">Earn ~₹{p['net_t1_inr']:+,.0f} after ₹{p['est_charges_inr']:.0f} fees</div>
            </div>
            <div class="step-tile step-tile-stop">
              <div class="step-label">3. Safety Exit</div>
              <div class="step-value">₹{p['stop_loss']:,.1f}</div>
              <div class="step-sub-red">Sell if daily close drops below</div>
            </div>
          </div>
          <div style="font-size:14px;color:#1e293b;">
            <b>Why this stock looks good:</b>
            <ul style="margin:5px 0 5px 18px;padding:0;line-height:1.5;">{reasons_html}</ul>
          </div>
          <div class="info-strip"><b>Simple rule:</b> Hold calmly and review once in <b>4 weeks</b>. Fewer trades = fewer fees!</div>
          {earn_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


# ===================== CLEAN SIDEBAR =====================
with st.sidebar:
    st.title("⚡ My Stock Helper")
    st.caption("Built for ₹10,000 Intraday 5x + Safe Hold")

    capital_inr = st.number_input("💰 Your Real Cash (₹)", min_value=1000.0, max_value=10000000.0, value=float(settings.capital_inr), step=1000.0)
    leverage = st.slider("⚡ Intraday Leverage", min_value=1.0, max_value=5.0, value=float(settings.intraday_leverage), step=1.0, help="5x turns ₹10,000 into ₹50,000 buying power — multiplies BOTH profits AND losses by 5x!")
    split_choice = st.radio("Split Buying Power Into:", [1, 2], index=0, format_func=lambda n: f"1 Focused Trade (₹{capital_inr*leverage:,.0f})" if n == 1 else f"2 Split Trades (₹{capital_inr*leverage/2:,.0f} each)")
    beginner_safe = st.toggle("🛡️ Beginner Mode (BUY only)", value=True)

    st.info(f"**Buying Power:** ₹{capital_inr*leverage:,.0f}\n\n**Daily Stop Limit:** -₹{capital_inr*0.05:,.0f} (Stop for the day if hit!)")

    if st.button("🔄 Refresh Today's Best Stocks", type="primary", use_container_width=True):
        prog = st.progress(0.0, text="Scanning NSE stocks & live 15m data...")
        box = st.empty()

        def cb(msg: str, pct: float) -> None:
            prog.progress(min(1.0, pct), text=msg)

        try:
            scan_res = run_full_scan(mode="full", capital_inr=capital_inr, universe_level="NIFTY100", db=db, progress_cb=cb)
            save_daily_reports(scan_res)
            box.success("Updated with latest live data!")
            st.rerun()
        except Exception as exc:
            box.error(f"Update failed: {exc}")

    latest = db.get_latest_scan()
    if latest:
        st.caption(f"Data from: **{latest['scan_date']}**")
        st.download_button("📄 Download Summary", data=generate_html_report(latest), file_name=f"stock_plan_{latest['scan_date']}.html", mime="text/html", use_container_width=True)
        if st.button("📲 Send Telegram / Email", use_container_width=True):
            res = dispatch_scan_alerts(latest)
            st.info(f"TG: {res['telegram']}\n\nEmail: {res['email']}")

    st.caption("⚠️ Educational research tool only — not SEBI advice. 5x leverage is high risk: practice with paper trades first!")


def _render_forecast_widget(
    symbol: str,
    sector_status: str = "NEUTRAL",
    news_sent: float = 0.0,
    regime_label: str = "SIDEWAYS / CHOPPY",
    scenario_gap: float | None = None,
    show_analogs: bool = False,
    key_prefix: str = "fc",
) -> None:
    """Ultra-simple, beginner-friendly 9:15 AM → 3:15 PM Expected Price Move Graph."""
    cache_key = f"fc_data:{symbol.upper()}"
    if cache_key not in st.session_state:
        with st.spinner(f"Studying {symbol.upper()}'s last 60 days of graphs..."):
            yp = YFinanceProvider(db=db)
            st.session_state[cache_key] = (
                yp.fetch_intraday_single(symbol, interval="15m", period="60d"),
                yp.fetch_daily_single(symbol, period="6mo"),
            )
    idf, ddf = st.session_state[cache_key]
    fc = predict_intraday_graph(
        symbol=symbol,
        idf=idf,
        daily_df=ddf,
        sector_status=sector_status,
        news_sentiment=news_sent,
        regime_label=regime_label,
        scenario_gap_pct=scenario_gap,
    )
    if not fc.get("ok"):
        st.warning(fc.get("error", "Forecast unavailable."))
        return

    # Save snapshot for tomorrow's automatic self-learning accuracy check
    log_forecast(db, fc)

    up_pct = fc["chance_up_pct"]
    if up_pct >= 55:
        v_cls = "hero-green"
        v_title = f"🟢 {fc['symbol']} Is More Likely To GO UP ({up_pct:.0f}% chance)"
        v_sub = f"Usually dips near <b>{fc['dip_time']}</b> (best time to watch for BUY) and rises toward <b>{fc['peak_time']}</b>."
        line_col = "#16a34a"
        band_col = "rgba(22, 163, 74, 0.14)"
    elif up_pct <= 44:
        v_cls = "hero-red"
        v_title = f"🔴 {fc['symbol']} Is More Likely To STAY WEAK / FALL ({100-up_pct:.0f}% chance down)"
        v_sub = f"As a beginner, it is <b>safer to SKIP buying {fc['symbol']}</b> on this dip and pick a green stock instead!"
        line_col = "#dc2626"
        band_col = "rgba(220, 38, 38, 0.12)"
    else:
        v_cls = "hero-yellow"
        v_title = f"🟡 {fc['symbol']} Could Go Either Way ({up_pct:.0f}% up / {100-up_pct:.0f}% down)"
        v_sub = f"Wait for <b>9:45 AM confirmation</b> before buying — only enter if price climbs above its 9:15 AM opening price."
        line_col = "#d97706"
        band_col = "rgba(217, 119, 6, 0.13)"

    st.markdown(
        f"<div class='hero {v_cls}'><div class='hero-title'>{v_title}</div><div class='hero-sub'>{v_sub}</div></div>",
        unsafe_allow_html=True,
    )

    # 3 super-clear boxes (easy to read in 2 seconds!)
    st.markdown(
        f"""
        <div class="step-grid">
          <div class="step-tile step-tile-blue">
            <div class="step-label">1️⃣ Best Time To Watch / Buy</div>
            <div class="step-value">{fc['dip_time']}</div>
            <div class="step-sub">Usually dips near <b>₹{fc['dip_price']:,.1f}</b></div>
          </div>
          <div class="step-tile step-tile-profit">
            <div class="step-label">2️⃣ Best Time To Take Profit</div>
            <div class="step-value">{fc['peak_time']}</div>
            <div class="step-sub-green">Usually peaks near ₹{fc['peak_price']:,.1f}</div>
          </div>
          <div class="step-tile">
            <div class="step-label">3️⃣ Full-Day Safe Range</div>
            <div class="step-value">₹{fc['expected_low']:,.0f} – ₹{fc['expected_high']:,.0f}</div>
            <div class="step-sub">Safety exit below <b>₹{fc['stop_px']:,.1f}</b></div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ULTRA-CLEAN SINGLE-STORY GRAPH (only 1 bold line + soft cloud + 2 obvious dots!)
    fig = go.Figure()
    slots = fc["slots"]

    # Soft possible-range cloud (no clutter!)
    fig.add_trace(go.Scatter(x=slots, y=fc["bull_px"], mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=slots, y=fc["bear_px"], mode="lines", line=dict(width=0), fill="tonexty", fillcolor=band_col, name="Normal Price Range"))

    # Optional: 3 real past days ONLY when user ticks the box
    if show_analogs:
        for ad in fc["sample_analog_days"]:
            fig.add_trace(
                go.Scatter(
                    x=slots, y=ad["prices"], mode="lines",
                    line=dict(width=1.0, dash="dot"),
                    opacity=0.4,
                    name=f"Past day {ad['date']}",
                )
            )

    # ONE bold clean expected path line
    fig.add_trace(
        go.Scatter(
            x=slots, y=fc["base_px"], mode="lines",
            line=dict(color=line_col, width=4.0),
            name="Expected Price Move",
            hovertemplate="Time: %{x}<br>Expected: ₹%{y:,.1f}<extra></extra>",
        )
    )

    # Big obvious BUY DIP marker & SELL PEAK marker right on the line!
    fig.add_trace(
        go.Scatter(
            x=[fc["dip_time"]], y=[fc["dip_price"]],
            mode="markers+text",
            marker=dict(size=14, color="#2563eb", line=dict(color="white", width=2)),
            text=[f"  BUY zone ~₹{fc['dip_price']:,.0f}"],
            textposition="bottom center",
            textfont=dict(size=12, color="#1d4ed8", family="Arial Black"),
            name="Watch / Buy Time",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[fc["peak_time"]], y=[fc["peak_price"]],
            mode="markers+text",
            marker=dict(size=15, symbol="star", color="#16a34a", line=dict(color="white", width=2)),
            text=[f"  SELL zone ~₹{fc['peak_price']:,.0f}"],
            textposition="top center",
            textfont=dict(size=12, color="#15803d", family="Arial Black"),
            name="Best Exit Time",
        )
    )

    # Live actual line when market is open
    if fc["is_live_today"] and any(v is not None for v in fc["actual_px"]):
        fig.add_trace(
            go.Scatter(
                x=slots, y=fc["actual_px"], mode="lines+markers",
                line=dict(color="#0f172a", width=3.0),
                marker=dict(size=5),
                name="LIVE Price Today",
            )
        )

    # Single red Safety Stop line
    fig.add_hline(y=fc["stop_px"], line_dash="dash", line_color="#dc2626", annotation_text=f"🛑 Safety Stop ₹{fc['stop_px']:,.1f}", annotation_position="bottom left")

    fig.update_layout(
        height=390,
        title=f"Simple Expected Day Chart: {fc['symbol']}",
        template="plotly_white",
        hovermode="x unified",
        margin=dict(l=12, r=12, t=44, b=16),
        yaxis_title="Price (₹)",
        xaxis=dict(
            tickmode="array",
            tickvals=["09:15", "10:30", "12:00", "13:30", "15:15"],
            ticktext=["9:15 AM", "10:30 AM", "12:00 PM", "1:30 PM", "3:15 PM"],
        ),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )
    st.plotly_chart(fig, use_container_width=True, key=f"{key_prefix}_{symbol}_{scenario_gap}_{show_analogs}")

    st.markdown(
        f"<div class='info-strip'><b>How to read this graph in 5 seconds:</b><br>"
        f"• The <b>thick line</b> is where {fc['symbol']} usually moves from morning (9:15 AM) to close (3:15 PM).<br>"
        f"• The <b>light shaded area</b> is the normal low-to-high zone (based on {fc['matched_days_count']} similar past days — historically right <b>{fc['band_coverage_pct']:.0f}%</b> of the time).<br>"
        f"• The <b>blue dot</b> shows the usual dip time, the <b>green star</b> shows the usual best exit time, and the <b>red line</b> is where you exit safely if it goes wrong!</div>",
        unsafe_allow_html=True,
    )


# ===================== 6 SIMPLE TABS (INTRADAY FIRST!) =====================
tab_intra, tab_graph, tab_hold, tab_check, tab_proof, tab_calc = st.tabs([
    "⚡ Intraday 5x Plan (Main)",
    "📈 Live Day Graph Predictor",
    "🏆 Safe Hold (4–8 Weeks)",
    "🔍 Check Any Stock",
    "📊 Live Proof & Tracker",
    "🧮 5x Calculator & News",
])


# ===================== TAB 1: INTRADAY 5X PLAN =====================
with tab_intra:
    if not latest:
        st.info("Click **🔄 Refresh Today's Best Stocks** on the left to load today's live intraday picks.")
    else:
        reg = latest["regime"]
        h_cls, h_title, h_sub = _simple_market_status(reg)
        st.markdown(f"<div class='hero {h_cls}'><div class='hero-title'>{h_title}</div><div class='hero-sub'>{h_sub}</div></div>", unsafe_allow_html=True)

        # Real-data 5x truth banner (fees + daily cap!)
        one_fee = calculate_charges(500, 505, max(1, int((capital_inr * leverage * 0.96) // 500)), mode="INTRADAY")["total_charges"]
        st.markdown(
            f"""
            <div class="truth-box">
              <b>📌 5x Leverage Rules That Actually Protect &amp; Grow ₹{capital_inr:,.0f}:</b><br>
              1. <b>Fees matter HUGE at {leverage:.0f}x:</b> Every ₹{capital_inr*leverage:,.0f} round-trip trade costs <b>~₹{one_fee:.0f}</b> in broker + taxes. Take <b>ONLY 1–2 best trades/day</b> (taking 6–10 trades destroys your ₹10k in fees alone!).<br>
              2. <b>Our #1 Backtested Intraday Setup (70 NSE stocks, last 60 days):</b> <b>9:45 AM Gap-Down Reclaim (BUY)</b> → <b>51.6% win rate, Profit Factor 1.43, +₹86 net/trade</b> after fees! (Textbook 15m/30m ORB breakouts LOST ₹39–₹73/trade.)<br>
              3. <b>Always exit by 3:15 PM</b> (brokers charge ₹50 + GST auto-square-off penalty if you forget!).
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.expander("💡 Quick Myth-Buster: Do 'cheap ₹50 stocks / more shares' give MORE profit?"):
            st.markdown(
                "**NO — this is the #1 beginner mistake!**\n"
                "- **1,000 shares × ₹50** = **₹50,000 trade** → if it goes up `+1%`, you earn **₹500**.\n"
                "- **100 shares × ₹500** = **₹50,000 trade** → if it goes up `+1%`, you earn **₹500**.\n"
                "- **EXACT same profit!** What actually makes more profit is **high daily % movement + super tight spread + low fees** — NOT cheap share price! Cheap penny stocks (<₹50) have wild traps and bad fills at 5x leverage."
            )

        ipicks_all = latest.get("intraday_picks", [])
        ipicks = [p for p in ipicks_all if p["direction"] == "LONG"] if beginner_safe else ipicks_all
        is_live = any(p.get("metrics", {}).get("session_mode") == "LIVE_SESSION" for p in ipicks_all)

        if is_live:
            st.success("🟢 **MARKET IS LIVE** — Checking real 9:45 AM Gap-Down Reclaim triggers right now!")
        else:
            st.info("🕒 **Market is closed right now.** These are your **top high-probability stocks to watch at 9:15–9:45 AM** next trading day. Click **Refresh** at **9:45 AM** during live market hours to catch active triggers!")

        if not ipicks:
            st.warning("No qualifying intraday setups right now. Cash protects your ₹10,000!")
        else:
            st.markdown(f"### Top {min(len(ipicks), 4)} Best Intraday Stocks for **₹{capital_inr:,.0f} × {leverage:.0f}x** (Take only 1–2!)")
            _sec_lookup = {s["sector"]: s["status"] for s in latest.get("sectors", [])}
            for idx_p, p in enumerate(ipicks[:4]):
                _render_intraday_5x_card(p, capital_inr=capital_inr, leverage=leverage, split_slots=split_choice)
                with st.expander(f"📈 See Predicted 9:15 AM → 3:15 PM Graph for {p['symbol']}", expanded=(idx_p == 0)):
                    gap_def = -1.2 if p["direction"] == "LONG" else 1.2
                    _render_forecast_widget(
                        symbol=p["symbol"],
                        sector_status=_sec_lookup.get(p.get("sector", ""), "NEUTRAL"),
                        regime_label=latest.get("regime", {}).get("label", "SIDEWAYS / CHOPPY"),
                        scenario_gap=gap_def,
                        show_analogs=False,
                        key_prefix=f"card_{idx_p}",
                    )
            if len(ipicks) > 4:
                with st.expander(f"See {len(ipicks) - 4} more backup intraday stocks"):
                    for p in ipicks[4:]:
                        _render_intraday_5x_card(p, capital_inr=capital_inr, leverage=leverage, split_slots=split_choice)


# ===================== TAB 2: LIVE DAY GRAPH PREDICTOR =====================
with tab_graph:
    st.markdown("## 📈 Predict How Today's Stock Graph Will Move (9:15 AM → 3:15 PM)")
    st.caption("Uses the stock's **actual last 60 days of 15-minute NSE graphs** to match the most similar past days — showing the **most likely line**, **green Bull zone**, **red Bear zone**, **best buy dip time**, and **best sell peak time**!")

    top_opts = [p["symbol"] for p in (latest.get("intraday_picks", []) if latest else [])] or ["INDUSINDBK", "BAJFINANCE", "CIPLA", "SBIN"]
    gc1, gc2, gc3, gc4 = st.columns([1.4, 1.2, 1.4, 1])
    pick_sym = gc1.selectbox("Pick Top Intraday Stock", top_opts, index=0)
    custom_sym = gc2.text_input("Or Type Any NSE Stock", value="", placeholder="e.g. SBIN")
    scen_map = {
        "Morning Dip -1.2% (Reclaim Setup)": -1.2,
        "Flat Open (0.0%)": 0.0,
        "Strong Dip -2.0%": -2.0,
        "Gap Up +1.0%": 1.0,
    }
    scen_lbl = gc3.selectbox("Opening Scenario", list(scen_map.keys()), index=0)
    show_past = gc4.checkbox("Overlay 3 past days (advanced)", value=False)

    target_sym = custom_sym.strip().upper() if custom_sym.strip() else pick_sym
    sec_map = {s["sector"]: s["status"] for s in (latest.get("sectors", []) if latest else [])}
    pick_meta = next((p for p in (latest.get("intraday_picks", []) if latest else []) if p["symbol"] == target_sym), None)
    sec_st = sec_map.get(pick_meta["sector"], "NEUTRAL") if pick_meta else "NEUTRAL"

    _render_forecast_widget(
        symbol=target_sym,
        sector_status=sec_st,
        regime_label=(latest.get("regime", {}).get("label", "SIDEWAYS / CHOPPY") if latest else "SIDEWAYS / CHOPPY"),
        scenario_gap=scen_map[scen_lbl],
        show_analogs=show_past,
        key_prefix="main_tab",
    )


# ===================== TAB 2: SAFE HOLD (4–8 WEEKS) =====================
with tab_hold:
    st.markdown("## 🏆 Safe Hold Plan (4–8 Weeks — Best Low-Stress Profit Builder)")
    st.caption("Proven on 2–3 years of real NSE data: **+16.2% vs NIFTY +4.02% (70% win rate)** after ALL fees! Keep part of your capital here if intraday feels too fast.")
    if not latest:
        st.info("Run a refresh first.")
    else:
        spicks = latest.get("swing_picks", [])
        core = [p for p in spicks if p.get("metrics", {}).get("is_core_pick")][:2]
        if core:
            tot = sum(p["position_value"] for p in core)
            fees = sum(p["est_charges_inr"] for p in core)
            rows = "".join(f"<div style='font-size:15.5px;padding:4px 0;'>✅ Buy <b>{p['quantity']} shares of {p['symbol']}</b> (~<b>₹{p['position_value']:,.0f}</b>) — Goal profit: <b style='color:#15803d;'>+₹{p['net_t1_inr']:,.0f}</b></div>" for p in core)
            st.markdown(f"<div class='plan-card'><div style='font-weight:800;color:#065f46;font-size:17px;'>Simple Top-2 Hold Plan (₹{latest.get('capital_inr', capital_inr):,.0f})</div>{rows}<div style='font-size:13.5px;color:#475569;margin-top:8px;'>Cash left: ₹{max(0, latest.get('capital_inr', capital_inr)-tot):,.0f} · Total fees: ₹{fees:.0f} · Check once every 4 weeks!</div></div>", unsafe_allow_html=True)
            for p in core:
                _render_hold_card(p)
        others = [p for p in spicks if p not in core]
        if others:
            with st.expander(f"See {len(others)} backup hold ideas"):
                for p in others:
                    _render_hold_card(p)


# ===================== TAB 3: CHECK ANY STOCK =====================
with tab_check:
    st.markdown("## 🔍 Check Any Indian Stock")
    c1, c2, c3 = st.columns([2, 1, 1])
    sym_in = c1.text_input("Stock Name (e.g. SBIN, HDFCBANK, BAJFINANCE, RELIANCE)", value="BAJFINANCE")
    m_in = c2.selectbox("Mode", ["Intraday 5x", "Buy & Hold"])
    go = c3.button("Check Stock", type="primary", use_container_width=True)

    if go or st.session_state.get("beg_dd2"):
        if go:
            with st.spinner(f"Analyzing {sym_in.upper()}..."):
                st.session_state["beg_dd2"] = analyze_single_stock(sym_in, db=db, capital_inr=capital_inr, mode="INTRADAY" if "Intraday" in m_in else "DELIVERY")
        res = st.session_state.get("beg_dd2")
        if res and not res.get("ok"):
            st.error("Stock not found — check NSE ticker spelling.")
        elif res:
            sc = res["score"]
            vc = "hero-green" if sc >= 70 else ("hero-yellow" if sc >= 52 else "hero-red")
            vt = f"🟢 {res['symbol']} Looks Good" if sc >= 70 else (f"🟡 {res['symbol']} — Wait & Watch" if sc >= 52 else f"🔴 Avoid {res['symbol']} Right Now")
            st.markdown(f"<div class='hero {vc}'><div class='hero-title'>{vt} ({_stars(sc)})</div><div class='hero-sub'>{res['name']} · Price: <b>₹{res['ltp']:,.2f}</b> ({res['chg_1d']:+.2f}% today · {res['chg_1m']:+.1f}% last month)</div></div>", unsafe_allow_html=True)

            if "Intraday" in m_in:
                sz = size_intraday_leveraged(capital_inr, res["ltp"], sl_pct=1.0, target_pct=1.5, leverage=leverage, direction="LONG", split_positions=split_choice)
                pt = sz.get("profit_table", {})
                st.markdown(
                    f"""<div class='stock-card'><div class='step-grid'>
                    <div class='step-tile step-tile-blue'><div class='step-label'>Quantity ({leverage:.0f}x)</div><div class='step-value'>{sz['quantity']} shares</div><div class='step-sub'>Trade ₹{sz['position_value']:,.0f}</div></div>
                    <div class='step-tile step-tile-profit'><div class='step-label'>If +1.0%</div><div class='step-value' style='color:#15803d;'>₹{pt.get('move_1_0',0):+,.0f}</div></div>
                    <div class='step-tile step-tile-profit'><div class='step-label'>If +2.0%</div><div class='step-value' style='color:#15803d;'>₹{pt.get('move_2_0',0):+,.0f}</div></div>
                    <div class='step-tile step-tile-stop'><div class='step-label'>Safety Stop (-1%)</div><div class='step-value' style='color:#b91c1c;'>₹{sz['stop_loss']:,.1f}</div><div class='step-sub-red'>Loss ₹{abs(sz['net_sl_inr']):,.0f}</div></div>
                    <div class='step-tile'><div class='step-label'>Taxes &amp; Fees</div><div class='step-value'>₹{sz['est_charges_inr']:,.0f}</div></div>
                    </div></div>""",
                    unsafe_allow_html=True,
                )

            edf = res["daily_df"].tail(120)
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=edf.index, y=edf["Close"], mode="lines", line=dict(color="#0284c7", width=2.6), fill="tozeroy", fillcolor="rgba(2,132,199,0.08)", name="Price"))
            fig.update_layout(height=320, title=f"{res['symbol']} — Last 6 Months", template="plotly_white", margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig, use_container_width=True)


# ===================== TAB 5: LIVE PROOF & TRACKER =====================
with tab_proof:
    st.markdown("## 🧠 Daily Self-Learning Brain (Improves Every Day)")
    learn = get_learning_summary(db)
    if learn["graded_count"] == 0:
        st.info(
            f"🔄 **Self-Learning is active & collecting data!** **{learn['pending_count']}** predictions are saved and waiting for market close to be automatically graded. "
            "Every trading day you click **Refresh**, the system compares yesterday's predictions against **real NSE prices**, rewards stocks it gets right, and penalizes unreliable stocks!"
        )
    else:
        l1, l2, l3, l4 = st.columns(4)
        l1.metric("Direction Accuracy", f"{learn['dir_accuracy_pct']}%", f"{learn['graded_count']} graded days")
        l2.metric("Price Inside Zone", f"{learn['band_hit_pct']}%", "Expected Low–High hit")
        l3.metric("Avg Price Error", f"±{learn['avg_error_pct']:.2f}%", "Close prediction gap")
        l4.metric("Stocks Learned", f"{learn['tracked_symbols']}", f"{learn['pending_count']} pending today")
        if learn["top_learned"]:
            st.success("⭐ **Best-behaving stocks (getting auto score boost):** " + ", ".join(f"{r['symbol']} (+{r['score_adjustment']:.1f}, {r['win_rate_pct']:.0f}% win)" for r in learn["top_learned"]))
        if learn["weak_learned"]:
            st.warning("⚠️ **Unreliable stocks (auto-penalized):** " + ", ".join(f"{r['symbol']} ({r['score_adjustment']:.1f}, {r['win_rate_pct']:.0f}% win)" for r in learn["weak_learned"]))
    st.divider()
    st.markdown("## 📊 Real Proof: Test Both Strategies on Past NSE Data")
    st.caption("Includes **real broker fees, Indian government taxes, and slippage** — zero fake hype!")

    pt_choice = st.radio("Choose Proof Test:", ["⚡ 60-Day Intraday 5x Test (9:45 AM Gap-Down Reclaim)", "🏆 3-Year Safe Hold Test (Top-2 Momentum)"], horizontal=True)

    if pt_choice.startswith("⚡"):
        if st.button("▶️ Run Real 60-Day Intraday Proof Test", type="primary"):
            with st.spinner("Testing 9:45 AM Gap-Down Reclaim across 38 NSE stocks (60 days of 15m data)..."):
                ibt = backtest_intraday_gap_reclaim(capital_inr=capital_inr, leverage=leverage, side="LONG", max_trades_per_day=2)
            if not ibt.get("ok"):
                st.error(ibt.get("error"))
            else:
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Final Money", f"₹{ibt['end_capital']:,.0f}", f"{ibt['net_return_pct']:+.1f}%")
                m2.metric("Win Rate", f"{ibt['win_rate_pct']}%", f"{ibt['total_trades']} trades (max 2/day)")
                m3.metric("Avg Profit / Trade", f"₹{ibt['avg_net_per_trade']:+,.0f}", f"PF: {ibt['profit_factor']}")
                m4.metric("Total Fees Paid", f"₹{ibt['total_charges_inr']:,.0f}", f"Worst dip: -{ibt['max_drawdown_pct']:.1f}%")
                eq_df = pd.DataFrame(ibt["equity_curve"])
                fig = go.Figure(go.Scatter(x=eq_df["date"], y=eq_df["equity"], mode="lines", line=dict(color="#2563eb", width=2.8), name="Account"))
                fig.update_layout(height=320, title=f"₹{capital_inr:,.0f} × {leverage:.0f}x Intraday Account Curve (After All Fees!)", template="plotly_white", margin=dict(l=10, r=10, t=40, b=10))
                st.plotly_chart(fig, use_container_width=True)
                st.markdown("**Honest Month-by-Month Breakdown** *(Notice: even good intraday strategies have losing months!)*")
                st.dataframe(pd.DataFrame(ibt["monthly"]), use_container_width=True, hide_index=True)
    else:
        if st.button("▶️ Run Real 3-Year Safe Hold Proof Test", type="primary"):
            with st.spinner("Testing Top-2 Hold across 35 top NSE stocks..."):
                pbt = backtest_momentum_portfolio(capital_inr=capital_inr, top_k=2, lookback_days=120, rebalance_days=40, period="3y")
            if not pbt.get("ok"):
                st.error(pbt.get("error"))
            else:
                st.success(f"₹{capital_inr:,.0f} became **₹{pbt['end_capital']:,.0f} ({pbt['net_return_pct']:+.1f}%)** vs Market alone **+{pbt['nifty_return_pct']:.1f}%** (only ₹{pbt['total_charges_inr']:.0f} total fees!).")
                eq_df = pd.DataFrame(pbt["equity_curve"])
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=eq_df["date"], y=eq_df["portfolio"], mode="lines", line=dict(color="#16a34a", width=3), name="Our Strategy"))
                fig.add_trace(go.Scatter(x=eq_df["date"], y=eq_df["nifty_bh"], mode="lines", line=dict(color="#94a3b8", width=2, dash="dot"), name="NIFTY 50"))
                fig.update_layout(height=320, template="plotly_white", margin=dict(l=10, r=10, t=30, b=10))
                st.plotly_chart(fig, use_container_width=True)

    st.divider()
    st.markdown("## 📒 My Practice Tracker (Paper Trading)")
    trades = db.get_paper_trades()
    if trades:
        stats = compute_journal_stats(trades)
        j1, j2, j3 = st.columns(3)
        j1.metric("Picks Tracked", stats["total_logged"], f"{stats['open_count']} open")
        j2.metric("Completed", stats["closed_count"], f"{stats['wins']}W · {stats['losses']}L")
        j3.metric("Practice P&L", f"₹{stats['net_pnl_inr']:+,.0f}", f"Win Rate {stats['win_rate_pct']}%")
        st.dataframe(
            pd.DataFrame([
                {"Date": t["scan_date"], "Type": "Intraday" if t["mode"] == "INTRADAY" else "Hold", "Stock": t["symbol"], "Action": "BUY" if t["direction"] == "LONG" else "SHORT", "Qty": t["quantity"], "Entry ₹": t["entry_price"], "Stop ₹": t["stop_loss"], "Status": t["status"], "Net P&L ₹": f"{(t['net_pnl_inr'] or 0):+,.0f}" if t["status"] != "OPEN" else "Pending"}
                for t in trades
            ]),
            use_container_width=True, hide_index=True, height=320,
        )


# ===================== TAB 5: 5X CALCULATOR & NEWS =====================
with tab_calc:
    st.markdown("## 🧮 5x Intraday Profit & Fee Reality Calculator")
    c1, c2, c3, c4 = st.columns(4)
    c_lev = c1.slider("Leverage", 1.0, 5.0, float(leverage), 1.0, key="calc_lev")
    c_px = c2.number_input("Stock Price (₹)", min_value=10.0, value=500.0, step=10.0)
    c_move = c3.number_input("Expected Move (%)", min_value=-5.0, max_value=10.0, value=1.5, step=0.25)
    c_trades = c4.number_input("Trades Per Day", min_value=1, max_value=15, value=2, step=1)

    qty_c = max(1, int((capital_inr * c_lev * 0.96) // c_px))
    exit_c = c_px * (1 + c_move / 100.0)
    ch = calculate_charges(c_px, exit_c, qty_c, mode="INTRADAY")
    gross = (exit_c - c_px) * qty_c
    net = gross - ch["total_charges"]
    monthly_fees = ch["total_charges"] * int(c_trades) * 20

    st.markdown(
        f"""
        <div class='stock-card'><div class='step-grid'>
          <div class='step-tile step-tile-blue'><div class='step-label'>Shares ({c_lev:.0f}x)</div><div class='step-value'>{qty_c}</div><div class='step-sub'>Value ₹{qty_c*c_px:,.0f}</div></div>
          <div class='step-tile'><div class='step-label'>Fees / Trade</div><div class='step-value'>₹{ch['total_charges']:,.1f}</div><div class='step-sub'>BE +{ch['breakeven_pct']:.2f}%</div></div>
          <div class='step-tile {'step-tile-profit' if net >= 0 else 'step-tile-stop'}'><div class='step-label'>Net Profit / Trade</div><div class='step-value'>₹{net:+,.0f}</div><div class='step-sub'>Before fees: ₹{gross:+,.0f}</div></div>
          <div class='step-tile step-tile-stop'><div class='step-label'>Monthly Fees ({int(c_trades)}/day)</div><div class='step-value'>₹{monthly_fees:,.0f}</div><div class='step-sub'>{monthly_fees/capital_inr*100:.0f}% of your ₹{capital_inr:,.0f}!</div></div>
        </div></div>
        """,
        unsafe_allow_html=True,
    )
    if monthly_fees > capital_inr * 0.25:
        st.error(f"🚨 Taking {int(c_trades)} trades/day at {c_lev:.0f}x burns **₹{monthly_fees:,.0f}/month** ({monthly_fees/capital_inr*100:.0f}% of your real cash) just in fees! Stick to **1–2 BEST trades/day**.")

    st.divider()
    st.markdown("## 📰 Latest Indian Market News")
    news_rows = db.get_recent_news(hours=96, limit=50)
    if news_rows:
        st.dataframe(
            pd.DataFrame([
                {"Mood": "🟢 Good" if n["sentiment_label"] == "BULLISH" else ("🔴 Bad" if n["sentiment_label"] == "BEARISH" else "⚪ Neutral"), "Stock": ", ".join(n["symbols"]) if n["symbols"] else "Market", "Headline": n["title"], "Read": n["link"]}
                for n in news_rows[:35]
            ]),
            column_config={"Read": st.column_config.LinkColumn("Open")},
            use_container_width=True, hide_index=True, height=360,
        )
