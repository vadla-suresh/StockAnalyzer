"""Mobile-First Native-Feel Dashboard for My Stock Helper (₹10,000 Intraday 5x + Safe Hold)."""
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
    page_title="My Stock Helper",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Plotly mobile config: prevents accidental pinch/zoom traps while thumb-scrolling!
PLOT_CFG = {"displayModeBar": False, "responsive": True}

# Mobile-First CSS (Groww / Kite style clean bright cards, responsive 2-col grid on phones)
st.markdown(
    """
    <style>
      .stApp { background-color: #f4f6f9; overflow-x: hidden; }
      .block-container {
        padding-top: 0.75rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
        max-width: 1120px !important;
      }

      /* Prevent tiny cramped fonts / auto-zoom on mobile inputs */
      input, select, textarea { font-size: 16px !important; }
      div.stButton > button {
        min-height: 44px;
        border-radius: 12px;
        font-weight: 700;
        font-size: 14.5px;
      }

      /* Clean scrollable native-style pill tabs */
      .stTabs [data-baseweb="tab-list"] {
        gap: 6px;
        overflow-x: auto;
        flex-wrap: nowrap;
        padding-bottom: 4px;
        -webkit-overflow-scrolling: touch;
        scrollbar-width: none;
      }
      .stTabs [data-baseweb="tab-list"]::-webkit-scrollbar { display: none; }
      .stTabs [data-baseweb="tab"] {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 99px;
        padding: 8px 14px;
        font-weight: 700;
        font-size: 13.5px;
        white-space: nowrap;
        min-height: 40px;
      }
      .stTabs [aria-selected="true"] {
        background: #0f172a !important;
        color: #ffffff !important;
        border-color: #0f172a !important;
      }

      /* App Top Brand Bar */
      .brand-bar {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        margin-bottom: 10px;
      }
      .brand-title { font-size: 20px; font-weight: 900; color: #0f172a; line-height: 1.2; }
      .brand-meta { font-size: 12px; color: #64748b; font-weight: 600; }

      /* Hero Banner */
      .hero {
        border-radius: 14px;
        padding: 14px 16px;
        margin-bottom: 12px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
      }
      .hero-green { background: #ecfdf5; border: 1.5px solid #10b981; color: #064e3b; }
      .hero-yellow { background: #fffbeb; border: 1.5px solid #f59e0b; color: #78350f; }
      .hero-red { background: #fef2f2; border: 1.5px solid #ef4444; color: #7f1d1d; }
      .hero-title { font-size: 17.5px; font-weight: 800; line-height: 1.3; margin-bottom: 3px; }
      .hero-sub { font-size: 13.5px; line-height: 1.45; }

      /* Info / Truth Banner */
      .truth-box {
        background: #eff6ff;
        border: 1px solid #93c5fd;
        border-radius: 12px;
        padding: 12px 14px;
        margin: 8px 0 14px 0;
        color: #1e3a8a;
        font-size: 13px;
        line-height: 1.5;
      }

      /* Stock Card */
      .stock-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 14px;
        padding: 14px 16px;
        margin-bottom: 12px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
      }
      .plan-card {
        background: #ffffff;
        border: 2px solid #10b981;
        border-radius: 14px;
        padding: 14px 16px;
        margin: 8px 0 14px 0;
      }
      .stock-header {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        flex-wrap: wrap;
        gap: 6px;
        margin-bottom: 10px;
        padding-bottom: 8px;
        border-bottom: 1px solid #f1f5f9;
      }
      .stock-name { font-size: 19px; font-weight: 900; color: #0f172a; }
      .stock-company { font-size: 12.5px; color: #64748b; display: block; margin-top: 2px; }
      .badge-row { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
      .badge-buy { background: #dcfce7; color: #166534; padding: 3px 9px; border-radius: 99px; font-size: 11px; font-weight: 700; }
      .badge-live { background: #dbeafe; color: #1d4ed8; padding: 3px 9px; border-radius: 99px; font-size: 11px; font-weight: 700; }
      .badge-short { background: #fee2e2; color: #991b1b; padding: 3px 9px; border-radius: 99px; font-size: 11px; font-weight: 700; }
      .badge-top { background: #fef9c3; color: #854d0e; padding: 3px 9px; border-radius: 99px; font-size: 11px; font-weight: 700; }
      .stars { font-size: 13px; font-weight: 700; color: #0f172a; white-space: nowrap; }

      /* Responsive Grid: 5-across on desktop, crisp 2-col on phones! */
      .step-grid {
        display: grid;
        grid-template-columns: repeat(5, minmax(0, 1fr));
        gap: 8px;
        margin-bottom: 10px;
      }
      .step-grid-3 {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 8px;
        margin-bottom: 10px;
      }
      .step-grid-4 {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 8px;
        margin-bottom: 10px;
      }
      .step-tile {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 9px 10px;
        min-width: 0;
      }
      .step-tile-profit { background: #f0fdf4; border-color: #bbf7d0; }
      .step-tile-stop { background: #fef2f2; border-color: #fecaca; }
      .step-tile-blue { background: #eff6ff; border-color: #bfdbfe; }
      .step-label { font-size: 10.5px; font-weight: 800; color: #64748b; text-transform: uppercase; letter-spacing: 0.25px; }
      .step-value { font-size: 17px; font-weight: 900; color: #0f172a; margin: 2px 0; line-height: 1.2; word-break: break-word; }
      .step-sub { font-size: 11.5px; color: #475569; line-height: 1.3; }
      .step-sub-green { font-size: 11.5px; color: #15803d; font-weight: 700; line-height: 1.3; }
      .step-sub-red { font-size: 11.5px; color: #b91c1c; font-weight: 700; line-height: 1.3; }

      .info-strip {
        background: #f1f5f9;
        border-radius: 10px;
        padding: 10px 12px;
        font-size: 13px;
        color: #334155;
        line-height: 1.45;
        margin-top: 8px;
      }
      .power-pill {
        display: inline-block;
        background: #0f172a;
        color: #f8fafc;
        padding: 4px 10px;
        border-radius: 99px;
        font-size: 12px;
        font-weight: 700;
      }

      /* Mobile Breakpoint (phones 320px–680px) */
      @media (max-width: 680px) {
        .block-container {
          padding-left: 0.6rem !important;
          padding-right: 0.6rem !important;
          padding-top: 0.5rem !important;
        }
        .brand-title { font-size: 18px; }
        .hero { padding: 12px 13px; }
        .hero-title { font-size: 15.5px; }
        .hero-sub { font-size: 13px; }
        .stock-card { padding: 12px 12px; border-radius: 12px; }
        .stock-name { font-size: 17.5px; }
        .step-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
        .step-grid-3 { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
        .step-grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
        /* Make last odd tile span cleanly full width on mobile */
        .step-grid > .step-tile:last-child:nth-child(odd),
        .step-grid-3 > .step-tile:last-child:nth-child(odd) {
          grid-column: span 2;
        }
        .step-value { font-size: 16px; }
        .stTabs [data-baseweb="tab"] {
          padding: 7px 11px;
          font-size: 12.5px;
        }
      }
    </style>
    """,
    unsafe_allow_html=True,
)

db = Database()

# Shared mobile+desktop state
if "capital_inr" not in st.session_state:
    st.session_state["capital_inr"] = float(settings.capital_inr)
if "leverage" not in st.session_state:
    st.session_state["leverage"] = float(settings.intraday_leverage)
if "split_choice" not in st.session_state:
    st.session_state["split_choice"] = 1
if "beginner_safe" not in st.session_state:
    st.session_state["beginner_safe"] = True


def _stars(score: float) -> str:
    if score >= 80:
        return "⭐⭐⭐⭐⭐ Top"
    if score >= 70:
        return "⭐⭐⭐⭐ Strong"
    if score >= 60:
        return "⭐⭐⭐ Good"
    return "⭐⭐ Watch"


def _simple_market_status(regime: dict) -> tuple[str, str, str]:
    label = str(regime.get("label", "SIDEWAYS")).upper()
    if "STRONG BULL" in label:
        return "hero-green", "🟢 Great Day for BUY Trades!", "Market is strong — focus on 1–2 top BUY setups."
    if "BULLISH" in label:
        return "hero-green", "🟢 Market Looks Positive", "Buy selectively after 9:45 AM with Safety Stop."
    if "SIDEWAYS" in label or "CHOPPY" in label:
        return "hero-yellow", "🟡 Mixed Market — Max 1–2 Trades!", "Use strict Safety Stop & consider 2x–3x leverage."
    return "hero-red", "🔴 Weak Market — Lower Leverage or Wait!", "5x magnifies losses on down days. Protect your cash."


def _friendly_reason(raw: str) -> str:
    r = raw.lower()
    if "dual-momentum rank" in r:
        return "Top steady riser in India (last 3–6 months)."
    if "weekly + daily uptrend" in r or "full bullish" in r:
        return "Rising steadily week after week."
    if "institutional leader" in r or "outperforming nifty" in r:
        return "Growing faster than the overall market."
    if "delivery accumulation surge" in r:
        return "Big investors suddenly holding more shares."
    if "strong institutional delivery" in r:
        return "Most buyers are holding long term."
    if "near 52w high" in r:
        return "Near its 1-year high — strong confidence."
    if "controlled entry" in r:
        return "Healthy price — not overpriced right now."
    if "leading sector" in r or "industry" in r:
        return "Its whole industry is strong right now."
    if "quality business" in r:
        return "Profitable company with strong earnings."
    return raw


def _run_refresh_scan(cap: float) -> None:
    prog = st.progress(0.0, text="Scanning NSE stocks & 15m charts...")
    box = st.empty()

    def cb(msg: str, pct: float) -> None:
        prog.progress(min(1.0, pct), text=msg)

    try:
        scan_res = run_full_scan(mode="full", capital_inr=cap, universe_level="NIFTY100", db=db, progress_cb=cb)
        save_daily_reports(scan_res)
        # Clear cached forecasts so new prices redraw cleanly
        for k in list(st.session_state.keys()):
            if k.startswith("fc_data:"):
                del st.session_state[k]
        box.success("Updated with latest live data!")
        st.rerun()
    except Exception as exc:
        box.error(f"Update failed: {exc}")


# ===================== MOBILE-FIRST TOP BAR =====================
latest = db.get_latest_scan()
last_dt_txt = f"Data: {latest['scan_date']}" if latest else "Tap Refresh to start"
cap_now = st.session_state["capital_inr"]
lev_now = st.session_state["leverage"]
split_now = st.session_state["split_choice"]
safe_now = st.session_state["beginner_safe"]

st.markdown(
    f"""
    <div class="brand-bar">
      <div>
        <div class="brand-title">⚡ My Stock Helper</div>
        <div class="brand-meta">{last_dt_txt} · ₹{cap_now:,.0f} × {lev_now:.0f}x = <b>₹{cap_now*lev_now:,.0f}</b></div>
      </div>
      <div class="power-pill">Stop: -₹{cap_now*0.05:,.0f}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Visible big thumb-friendly Refresh + Quick Settings row (works right on phone — NO hidden sidebar needed!)
top_b1, top_b2 = st.columns([2, 1])
if top_b1.button("🔄 Refresh Stocks", type="primary", use_container_width=True, key="top_refresh"):
    _run_refresh_scan(cap_now)
with top_b2:
    if latest:
        st.download_button(
            "📄 Report",
            data=generate_html_report(latest),
            file_name=f"stock_plan_{latest['scan_date']}.html",
            mime="text/html",
            use_container_width=True,
            key="top_dl",
        )

with st.expander("⚙️ Change Money, Leverage & Alerts"):
    sc1, sc2 = st.columns(2)
    st.session_state["capital_inr"] = sc1.number_input(
        "My Cash (₹)", min_value=1000.0, max_value=10000000.0, value=cap_now, step=1000.0, key="m_cap"
    )
    st.session_state["leverage"] = sc2.slider(
        "Leverage (1x–5x)", min_value=1.0, max_value=5.0, value=lev_now, step=1.0, key="m_lev"
    )
    sc3, sc4 = st.columns(2)
    st.session_state["split_choice"] = sc3.radio(
        "Trades", [1, 2], index=0 if split_now == 1 else 1, horizontal=True,
        format_func=lambda n: "1 Trade" if n == 1 else "2 Split", key="m_split"
    )
    st.session_state["beginner_safe"] = sc4.toggle("BUY Only (Beginner)", value=safe_now, key="m_safe")
    if latest and st.button("📲 Send Alert to Telegram / Email", use_container_width=True, key="m_tg"):
        res = dispatch_scan_alerts(latest)
        st.info(f"TG: {res['telegram']}\n\nEmail: {res['email']}")

# Refresh local vars after expander updates
capital_inr = st.session_state["capital_inr"]
leverage = st.session_state["leverage"]
split_choice = st.session_state["split_choice"]
beginner_safe = st.session_state["beginner_safe"]


# ===================== OPTIONAL SIDEBAR (FOR DESKTOP) =====================
with st.sidebar:
    st.title("⚡ My Stock Helper")
    st.caption("Mobile-first NSE Trading Assistant")
    st.markdown(f"**Cash:** ₹{capital_inr:,.0f}\n\n**Leverage:** {leverage:.0f}x\n\n**Buying Power:** ₹{capital_inr*leverage:,.0f}")
    st.caption("Change settings directly inside **⚙️ Change Money, Leverage & Alerts** at the top of the app — works seamlessly on phone & PC!")
    st.divider()
    st.caption("⚠️ Educational research tool only — not SEBI financial advice. Practice on paper first!")


# ===================== CARD RENDERERS =====================
def _render_intraday_5x_card(p: dict) -> None:
    is_buy = p["direction"] == "LONG"
    m = p.get("metrics", {})
    is_live_trig = "LIVE_" in m.get("live_signal", "WATCH")

    sz = size_intraday_leveraged(
        capital_inr=capital_inr,
        entry_price=float(p["entry_mid"]),
        sl_pct=1.0,
        target_pct=1.5,
        leverage=leverage,
        direction=p["direction"],
        split_positions=split_choice,
    )
    pt = sz.get("profit_table", {})
    dir_badge = '<span class="badge-buy">✅ BUY Today</span>' if is_buy else '<span class="badge-short">⚠️ SHORT</span>'
    live_badge = '<span class="badge-live">🔥 LIVE 9:45 AM</span>' if is_live_trig else ""
    reasons_html = "".join(f"<li>{_friendly_reason(r)}</li>" for r in p.get("reasons", [])[:3])

    if is_live_trig:
        rule_html = (
            f"<b>🔥 LIVE NOW:</b> {'Buy' if is_buy else 'Sell'} <b>{sz['quantity']} sh</b> @ <b>₹{p['entry_mid']:,.1f}</b>. "
            f"Safety Stop: <b>₹{sz['stop_loss']:,.1f}</b>. Exit by <b>3:15 PM</b>!"
        )
    else:
        rule_html = (
            f"<b>9:45 AM Rule:</b> ONLY buy if it opens slightly down "
            f"(<b>₹{p['entry_low']:,.0f}–₹{p['entry_high']:,.0f}</b>) AND climbs back above its 9:15 AM open by 9:45 AM."
        )

    warn_html = (
        f"<div style='margin-top:8px;background:#fef2f2;border:1px solid #fca5a5;color:#991b1b;border-radius:8px;padding:7px 10px;font-size:12.5px;'>⚠️ {sz['warning']}</div>"
        if sz.get("warning") else ""
    )

    st.markdown(
        f"""
        <div class="stock-card">
          <div class="stock-header">
            <div>
              <span class="stock-name">{p['symbol']}</span>
              <span class="stock-company">{p.get('name','')} · ₹{p['ltp']:,.1f} · Avg move {m.get('avg_range_pct', 0):.1f}%/day</span>
              <div class="badge-row">{dir_badge}{live_badge}</div>
            </div>
            <div class="stars">{_stars(p['score'])}</div>
          </div>

          <div class="step-grid">
            <div class="step-tile step-tile-blue">
              <div class="step-label">1. Qty ({leverage:.0f}x)</div>
              <div class="step-value">{sz['quantity']} sh</div>
              <div class="step-sub">Trade ₹{sz['position_value']:,.0f}</div>
            </div>
            <div class="step-tile step-tile-profit">
              <div class="step-label">2. If +1.0%</div>
              <div class="step-value" style="color:#15803d;">₹{pt.get('move_1_0', 0):+,.0f}</div>
              <div class="step-sub-green">Net profit</div>
            </div>
            <div class="step-tile step-tile-profit">
              <div class="step-label">3. If +2.0%</div>
              <div class="step-value" style="color:#15803d;">₹{pt.get('move_2_0', 0):+,.0f}</div>
              <div class="step-sub-green">₹{sz['target_2']:,.1f}</div>
            </div>
            <div class="step-tile step-tile-stop">
              <div class="step-label">4. Stop (-1%)</div>
              <div class="step-value" style="color:#b91c1c;">₹{sz['stop_loss']:,.1f}</div>
              <div class="step-sub-red">Loss ₹{abs(sz['net_sl_inr']):,.0f}</div>
            </div>
            <div class="step-tile">
              <div class="step-label">5. Fees &amp; Tax</div>
              <div class="step-value">₹{sz['est_charges_inr']:,.0f}</div>
              <div class="step-sub">BE +{sz['breakeven_pct']:.2f}%</div>
            </div>
          </div>

          <div style="font-size:13.5px;color:#1e293b;">
            <b>Why this stock:</b>
            <ul style="margin:4px 0 4px 18px;padding:0;line-height:1.45;">{reasons_html}</ul>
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
        f"<div style='margin-top:8px;background:#fffbeb;border:1px solid #fcd34d;color:#92400e;border-radius:8px;padding:7px 10px;font-size:12.5px;'>📅 {p['earnings_warning']}</div>"
        if p.get("earnings_warning") else ""
    )
    st.markdown(
        f"""
        <div class="stock-card">
          <div class="stock-header">
            <div>
              <span class="stock-name">{p['symbol']}</span>
              <span class="stock-company">{p.get('name','')}</span>
              <div class="badge-row"><span class="badge-buy">✅ BUY &amp; HOLD</span>{top_b}</div>
            </div>
            <div class="stars">{_stars(p['score'])}</div>
          </div>
          <div class="step-grid-3">
            <div class="step-tile">
              <div class="step-label">1. Buy</div>
              <div class="step-value">{p['quantity']} sh</div>
              <div class="step-sub">~₹{p['entry_mid']:,.1f} · ₹{p['position_value']:,.0f}</div>
            </div>
            <div class="step-tile step-tile-profit">
              <div class="step-label">2. Profit Goal</div>
              <div class="step-value" style="color:#15803d;">₹{p['target_1']:,.1f}</div>
              <div class="step-sub-green">+₹{p['net_t1_inr']:,.0f} net</div>
            </div>
            <div class="step-tile step-tile-stop">
              <div class="step-label">3. Safety Exit</div>
              <div class="step-value" style="color:#b91c1c;">₹{p['stop_loss']:,.1f}</div>
              <div class="step-sub-red">Close-stop</div>
            </div>
          </div>
          <div style="font-size:13.5px;color:#1e293b;">
            <ul style="margin:4px 0 4px 18px;padding:0;line-height:1.45;">{reasons_html}</ul>
          </div>
          <div class="info-strip">Review once every <b>4 weeks</b>. Total est. fee: <b>₹{p['est_charges_inr']:.0f}</b>.</div>
          {earn_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_forecast_widget(
    symbol: str,
    sector_status: str = "NEUTRAL",
    news_sent: float = 0.0,
    regime_label: str = "SIDEWAYS / CHOPPY",
    scenario_gap: float | None = None,
    show_analogs: bool = False,
    key_prefix: str = "fc",
) -> None:
    cache_key = f"fc_data:{symbol.upper()}"
    if cache_key not in st.session_state:
        with st.spinner(f"Studying {symbol.upper()} (last 60 days)..."):
            yp = YFinanceProvider(db=db)
            st.session_state[cache_key] = (
                yp.fetch_intraday_single(symbol, interval="15m", period="60d"),
                yp.fetch_daily_single(symbol, period="6mo"),
            )
    idf, ddf = st.session_state[cache_key]
    fc = predict_intraday_graph(
        symbol=symbol, idf=idf, daily_df=ddf,
        sector_status=sector_status, news_sentiment=news_sent,
        regime_label=regime_label, scenario_gap_pct=scenario_gap,
    )
    if not fc.get("ok"):
        st.warning(fc.get("error", "Forecast unavailable."))
        return
    log_forecast(db, fc)

    up_pct = fc["chance_up_pct"]
    if up_pct >= 55:
        v_cls, line_col, band_col = "hero-green", "#16a34a", "rgba(22,163,74,0.14)"
        v_title = f"🟢 {fc['symbol']} Likely UP ({up_pct:.0f}%)"
        v_sub = f"Watch dip near <b>{fc['dip_time']}</b> · Peak near <b>{fc['peak_time']}</b>."
    elif up_pct <= 44:
        v_cls, line_col, band_col = "hero-red", "#dc2626", "rgba(220,38,38,0.12)"
        v_title = f"🔴 {fc['symbol']} Likely WEAK ({100-up_pct:.0f}% down)"
        v_sub = "Safer to <b>SKIP buying</b> this dip — pick a green stock!"
    else:
        v_cls, line_col, band_col = "hero-yellow", "#d97706", "rgba(217,119,6,0.13)"
        v_title = f"🟡 {fc['symbol']} Mixed ({up_pct:.0f}% up)"
        v_sub = "Wait for <b>9:45 AM</b> reclaim above open before buying."

    st.markdown(f"<div class='hero {v_cls}'><div class='hero-title'>{v_title}</div><div class='hero-sub'>{v_sub}</div></div>", unsafe_allow_html=True)

    st.markdown(
        f"""
        <div class="step-grid-3">
          <div class="step-tile step-tile-blue">
            <div class="step-label">1️⃣ Watch / Buy</div>
            <div class="step-value">{fc['dip_time']}</div>
            <div class="step-sub">~₹{fc['dip_price']:,.1f}</div>
          </div>
          <div class="step-tile step-tile-profit">
            <div class="step-label">2️⃣ Sell Peak</div>
            <div class="step-value">{fc['peak_time']}</div>
            <div class="step-sub-green">~₹{fc['peak_price']:,.1f}</div>
          </div>
          <div class="step-tile">
            <div class="step-label">3️⃣ Day Range</div>
            <div class="step-value">₹{fc['expected_low']:,.0f}–{fc['expected_high']:,.0f}</div>
            <div class="step-sub">Stop ₹{fc['stop_px']:,.1f}</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    fig = go.Figure()
    slots = fc["slots"]
    fig.add_trace(go.Scatter(x=slots, y=fc["bull_px"], mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=slots, y=fc["bear_px"], mode="lines", line=dict(width=0), fill="tonexty", fillcolor=band_col, name="Range"))
    if show_analogs:
        for ad in fc["sample_analog_days"]:
            fig.add_trace(go.Scatter(x=slots, y=ad["prices"], mode="lines", line=dict(width=1.0, dash="dot"), opacity=0.35, name=ad["date"]))
    fig.add_trace(go.Scatter(x=slots, y=fc["base_px"], mode="lines", line=dict(color=line_col, width=3.6), name="Expected"))
    fig.add_trace(go.Scatter(x=[fc["dip_time"]], y=[fc["dip_price"]], mode="markers", marker=dict(size=13, color="#2563eb", line=dict(color="white", width=2)), name=f"BUY {fc['dip_time']}"))
    fig.add_trace(go.Scatter(x=[fc["peak_time"]], y=[fc["peak_price"]], mode="markers", marker=dict(size=14, symbol="star", color="#16a34a", line=dict(color="white", width=2)), name=f"SELL {fc['peak_time']}"))
    if fc["is_live_today"] and any(v is not None for v in fc["actual_px"]):
        fig.add_trace(go.Scatter(x=slots, y=fc["actual_px"], mode="lines+markers", line=dict(color="#0f172a", width=2.8), marker=dict(size=4), name="LIVE"))
    fig.add_hline(y=fc["stop_px"], line_dash="dash", line_color="#dc2626", annotation_text=f"Stop ₹{fc['stop_px']:,.0f}", annotation_position="bottom left")

    fig.update_layout(
        height=310,
        dragmode=False,
        template="plotly_white",
        margin=dict(l=4, r=4, t=34, b=8),
        yaxis=dict(fixedrange=True, title=""),
        xaxis=dict(
            fixedrange=True,
            tickmode="array",
            tickvals=["09:15", "10:30", "12:00", "13:30", "15:15"],
            ticktext=["9:15", "10:30", "12PM", "1:30", "3:15"],
        ),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, font=dict(size=10.5)),
    )
    st.plotly_chart(fig, use_container_width=True, config=PLOT_CFG, key=f"{key_prefix}_{symbol}_{scenario_gap}_{show_analogs}")
    st.markdown(
        f"<div class='info-strip'><b>Quick Guide:</b> Thick line = usual move · Light shade = normal range "
        f"(<b>{fc['band_coverage_pct']:.0f}%</b> past hit) · <b>Blue dot</b> = dip · <b>Green star</b> = peak · <b>Red line</b> = stop.</div>",
        unsafe_allow_html=True,
    )


# ===================== 6 COMPACT MOBILE-FRIENDLY TABS =====================
tab_intra, tab_graph, tab_hold, tab_check, tab_proof, tab_calc = st.tabs([
    "⚡ 5x Plan",
    "📈 Graph",
    "🏆 Hold",
    "🔍 Check",
    "📊 Proof",
    "🧮 Calc",
])


# ===================== TAB 1: INTRADAY 5X =====================
with tab_intra:
    if not latest:
        st.info("Tap **🔄 Refresh Stocks** above to load today's picks.")
    else:
        reg = latest["regime"]
        h_cls, h_title, h_sub = _simple_market_status(reg)
        st.markdown(f"<div class='hero {h_cls}'><div class='hero-title'>{h_title}</div><div class='hero-sub'>{h_sub}</div></div>", unsafe_allow_html=True)

        one_fee = calculate_charges(500, 505, max(1, int((capital_inr * leverage * 0.96) // 500)), mode="INTRADAY")["total_charges"]
        st.markdown(
            f"<div class='truth-box'><b>⚡ {leverage:.0f}x Rules:</b> Max <b>1–2 trades/day</b> (~<b>₹{one_fee:.0f} fee</b> per ₹{capital_inr*leverage:,.0f} trade) · "
            f"Wait for <b>9:45 AM reclaim</b> · Always exit by <b>3:15 PM</b>.</div>",
            unsafe_allow_html=True,
        )

        ipicks_all = latest.get("intraday_picks", [])
        ipicks = [p for p in ipicks_all if p["direction"] == "LONG"] if beginner_safe else ipicks_all
        is_live = any(p.get("metrics", {}).get("session_mode") == "LIVE_SESSION" for p in ipicks_all)
        if is_live:
            st.success("🟢 **Market LIVE** — active 9:45 AM triggers shown first.")
        else:
            st.info("🕒 **Market closed** — watchlist for next 9:15–9:45 AM open.")

        if not ipicks:
            st.warning("No safe BUY intraday setups right now — cash protects your ₹10,000!")
        else:
            _sec_lookup = {s["sector"]: s["status"] for s in latest.get("sectors", [])}
            for idx_p, p in enumerate(ipicks[:4]):
                _render_intraday_5x_card(p)
                with st.expander(f"📈 Day Graph: {p['symbol']}", expanded=(idx_p == 0)):
                    _render_forecast_widget(
                        symbol=p["symbol"],
                        sector_status=_sec_lookup.get(p.get("sector", ""), "NEUTRAL"),
                        regime_label=reg.get("label", "SIDEWAYS / CHOPPY"),
                        scenario_gap=-1.2 if p["direction"] == "LONG" else 1.2,
                        show_analogs=False,
                        key_prefix=f"card_{idx_p}",
                    )


# ===================== TAB 2: DAY GRAPH PREDICTOR =====================
with tab_graph:
    top_opts = [p["symbol"] for p in (latest.get("intraday_picks", []) if latest else [])] or ["BAJFINANCE", "INDUSINDBK", "CIPLA", "SBIN"]
    gc1, gc2 = st.columns(2)
    pick_sym = gc1.selectbox("Top Pick", top_opts, index=0)
    custom_sym = gc2.text_input("Or Type Stock", value="", placeholder="SBIN")
    scen_map = {
        "Dip -1.2% (Reclaim)": -1.2,
        "Flat (0%)": 0.0,
        "Dip -2.0%": -2.0,
        "Gap Up +1%": 1.0,
    }
    gc3, gc4 = st.columns([2, 1])
    scen_lbl = gc3.selectbox("Open Scenario", list(scen_map.keys()), index=0)
    show_past = gc4.checkbox("Past 3d", value=False)

    t_sym = custom_sym.strip().upper() if custom_sym.strip() else pick_sym
    sec_map = {s["sector"]: s["status"] for s in (latest.get("sectors", []) if latest else [])}
    pm = next((p for p in (latest.get("intraday_picks", []) if latest else []) if p["symbol"] == t_sym), None)
    _render_forecast_widget(
        symbol=t_sym,
        sector_status=sec_map.get(pm["sector"], "NEUTRAL") if pm else "NEUTRAL",
        regime_label=(latest.get("regime", {}).get("label", "SIDEWAYS / CHOPPY") if latest else "SIDEWAYS / CHOPPY"),
        scenario_gap=scen_map[scen_lbl],
        show_analogs=show_past,
        key_prefix="main_tab",
    )


# ===================== TAB 3: SAFE HOLD =====================
with tab_hold:
    st.markdown("### 🏆 Safe Hold (4–8 Weeks)")
    st.caption("Proven +16.2% vs NIFTY +4.0% (70% win rate, tiny fees!).")
    if not latest:
        st.info("Tap Refresh first.")
    else:
        spicks = latest.get("swing_picks", [])
        core = [p for p in spicks if p.get("metrics", {}).get("is_core_pick")][:2]
        if core:
            tot = sum(p["position_value"] for p in core)
            fees = sum(p["est_charges_inr"] for p in core)
            rows = "".join(f"<div style='font-size:14.5px;padding:4px 0;'>✅ Buy <b>{p['quantity']} {p['symbol']}</b> (~<b>₹{p['position_value']:,.0f}</b>) → Goal <b style='color:#15803d;'>+₹{p['net_t1_inr']:,.0f}</b></div>" for p in core)
            st.markdown(f"<div class='plan-card'><div style='font-weight:800;color:#065f46;font-size:15.5px;'>Top-2 Hold Plan (₹{latest.get('capital_inr', capital_inr):,.0f})</div>{rows}<div style='font-size:12.5px;color:#475569;margin-top:6px;'>Cash left: ₹{max(0, latest.get('capital_inr', capital_inr)-tot):,.0f} · Fees: ₹{fees:.0f}</div></div>", unsafe_allow_html=True)
            for p in core:
                _render_hold_card(p)
        others = [p for p in spicks if p not in core]
        if others:
            with st.expander(f"See {len(others)} backup stocks"):
                for p in others:
                    _render_hold_card(p)


# ===================== TAB 4: CHECK ANY STOCK =====================
with tab_check:
    c1, c2 = st.columns([1.6, 1])
    sym_in = c1.text_input("NSE Stock Name", value="BAJFINANCE")
    m_in = c2.selectbox("Mode", ["Intraday", "Hold"])
    if st.button("🔍 Check Stock Now", type="primary", use_container_width=True) or st.session_state.get("mob_dd"):
        if sym_in.strip() and (not st.session_state.get("mob_dd") or st.session_state["mob_dd"].get("symbol") != sym_in.strip().upper()):
            with st.spinner(f"Checking {sym_in.upper()}..."):
                st.session_state["mob_dd"] = analyze_single_stock(sym_in, db=db, capital_inr=capital_inr, mode="INTRADAY" if m_in == "Intraday" else "DELIVERY")
        res = st.session_state.get("mob_dd")
        if res and not res.get("ok"):
            st.error("Stock not found — check NSE spelling.")
        elif res:
            sc = res["score"]
            vc = "hero-green" if sc >= 70 else ("hero-yellow" if sc >= 52 else "hero-red")
            vt = f"🟢 {res['symbol']} Looks Good" if sc >= 70 else (f"🟡 {res['symbol']} Wait & Watch" if sc >= 52 else f"🔴 Avoid {res['symbol']}")
            st.markdown(f"<div class='hero {vc}'><div class='hero-title'>{vt} · {_stars(sc)}</div><div class='hero-sub'>₹{res['ltp']:,.2f} ({res['chg_1d']:+.2f}% today · {res['chg_1m']:+.1f}% 1M)</div></div>", unsafe_allow_html=True)
            if m_in == "Intraday":
                sz = size_intraday_leveraged(capital_inr, res["ltp"], 1.0, 1.5, leverage, "LONG", split_choice)
                pt = sz.get("profit_table", {})
                st.markdown(
                    f"""<div class='stock-card'><div class='step-grid'>
                    <div class='step-tile step-tile-blue'><div class='step-label'>Qty ({leverage:.0f}x)</div><div class='step-value'>{sz['quantity']} sh</div></div>
                    <div class='step-tile step-tile-profit'><div class='step-label'>+1.0%</div><div class='step-value' style='color:#15803d;'>₹{pt.get('move_1_0',0):+,.0f}</div></div>
                    <div class='step-tile step-tile-profit'><div class='step-label'>+2.0%</div><div class='step-value' style='color:#15803d;'>₹{pt.get('move_2_0',0):+,.0f}</div></div>
                    <div class='step-tile step-tile-stop'><div class='step-label'>Stop (-1%)</div><div class='step-value' style='color:#b91c1c;'>₹{sz['stop_loss']:,.0f}</div></div>
                    <div class='step-tile'><div class='step-label'>Fees</div><div class='step-value'>₹{sz['est_charges_inr']:,.0f}</div></div>
                    </div></div>""",
                    unsafe_allow_html=True,
                )
            edf = res["daily_df"].tail(90)
            fig = go.Figure(go.Scatter(x=edf.index, y=edf["Close"], mode="lines", line=dict(color="#0284c7", width=2.6), fill="tozeroy", fillcolor="rgba(2,132,199,0.08)"))
            fig.update_layout(height=270, dragmode=False, template="plotly_white", margin=dict(l=4, r=4, t=24, b=8), yaxis=dict(fixedrange=True), xaxis=dict(fixedrange=True))
            st.plotly_chart(fig, use_container_width=True, config=PLOT_CFG)


# ===================== TAB 5: PROOF & TRACKER =====================
with tab_proof:
    learn = get_learning_summary(db)
    if learn["graded_count"] == 0:
        st.info(f"🧠 **Self-Learning Active:** {learn['pending_count']} forecasts saved for auto-grading next market close.")
    else:
        st.markdown(
            f"""<div class='stock-card'><div class='step-grid-4'>
            <div class='step-tile step-tile-blue'><div class='step-label'>Dir. Accuracy</div><div class='step-value'>{learn['dir_accuracy_pct']}%</div></div>
            <div class='step-tile step-tile-profit'><div class='step-label'>In Range</div><div class='step-value'>{learn['band_hit_pct']}%</div></div>
            <div class='step-tile'><div class='step-label'>Avg Error</div><div class='step-value'>±{learn['avg_error_pct']:.2f}%</div></div>
            <div class='step-tile'><div class='step-label'>Graded Days</div><div class='step-value'>{learn['graded_count']}</div></div>
            </div></div>""",
            unsafe_allow_html=True,
        )

    pt_choice = st.radio("Proof Test:", ["⚡ 60d Intraday 5x", "🏆 3y Safe Hold"], horizontal=True)
    if pt_choice.startswith("⚡"):
        if st.button("▶️ Run Intraday Test", type="primary", use_container_width=True):
            with st.spinner("Testing 38 NSE stocks..."):
                ibt = backtest_intraday_gap_reclaim(capital_inr=capital_inr, leverage=leverage, side="LONG", max_trades_per_day=2)
            if ibt.get("ok"):
                st.markdown(
                    f"""<div class='stock-card'><div class='step-grid-4'>
                    <div class='step-tile step-tile-profit'><div class='step-label'>Final Money</div><div class='step-value'>₹{ibt['end_capital']:,.0f}</div><div class='step-sub-green'>{ibt['net_return_pct']:+.1f}%</div></div>
                    <div class='step-tile'><div class='step-label'>Win Rate</div><div class='step-value'>{ibt['win_rate_pct']}%</div><div class='step-sub'>{ibt['total_trades']} trades</div></div>
                    <div class='step-tile'><div class='step-label'>Avg/Trade</div><div class='step-value'>₹{ibt['avg_net_per_trade']:+,.0f}</div></div>
                    <div class='step-tile step-tile-stop'><div class='step-label'>Fees Paid</div><div class='step-value'>₹{ibt['total_charges_inr']:,.0f}</div></div>
                    </div></div>""",
                    unsafe_allow_html=True,
                )
                eq_df = pd.DataFrame(ibt["equity_curve"])
                fig = go.Figure(go.Scatter(x=eq_df["date"], y=eq_df["equity"], mode="lines", line=dict(color="#2563eb", width=2.8)))
                fig.update_layout(height=270, dragmode=False, template="plotly_white", margin=dict(l=4, r=4, t=20, b=8), yaxis=dict(fixedrange=True), xaxis=dict(fixedrange=True))
                st.plotly_chart(fig, use_container_width=True, config=PLOT_CFG)
                st.dataframe(pd.DataFrame(ibt["monthly"]), use_container_width=True, hide_index=True)
    else:
        if st.button("▶️ Run 3-Year Hold Test", type="primary", use_container_width=True):
            with st.spinner("Testing 35 NSE stocks..."):
                pbt = backtest_momentum_portfolio(capital_inr=capital_inr, top_k=2, lookback_days=120, rebalance_days=40, period="3y")
            if pbt.get("ok"):
                st.success(f"₹{capital_inr:,.0f} → **₹{pbt['end_capital']:,.0f} ({pbt['net_return_pct']:+.1f}%)** vs Market **+{pbt['nifty_return_pct']:.1f}%**")
                eq_df = pd.DataFrame(pbt["equity_curve"])
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=eq_df["date"], y=eq_df["portfolio"], mode="lines", line=dict(color="#16a34a", width=2.8), name="Strategy"))
                fig.add_trace(go.Scatter(x=eq_df["date"], y=eq_df["nifty_bh"], mode="lines", line=dict(color="#94a3b8", width=1.8, dash="dot"), name="NIFTY"))
                fig.update_layout(height=270, dragmode=False, template="plotly_white", margin=dict(l=4, r=4, t=28, b=8), yaxis=dict(fixedrange=True), xaxis=dict(fixedrange=True), legend=dict(orientation="h", y=1.12))
                st.plotly_chart(fig, use_container_width=True, config=PLOT_CFG)

    trades = db.get_paper_trades()
    if trades:
        stats = compute_journal_stats(trades)
        st.markdown(f"**📒 Practice Tracker:** {stats['total_logged']} logged · {stats['wins']}W / {stats['losses']}L · P&L **₹{stats['net_pnl_inr']:+,.0f}**")
        st.dataframe(
            pd.DataFrame([
                {"Date": t["scan_date"], "Stock": t["symbol"], "Type": "5x" if t["mode"] == "INTRADAY" else "Hold", "Qty": t["quantity"], "Status": t["status"], "P&L": f"₹{(t['net_pnl_inr'] or 0):+,.0f}" if t["status"] != "OPEN" else "Open"}
                for t in trades
            ]),
            use_container_width=True, hide_index=True, height=280,
        )


# ===================== TAB 6: CALC & NEWS =====================
with tab_calc:
    st.markdown("### 🧮 5x Profit & Fee Calculator")
    c1, c2 = st.columns(2)
    c_lev = c1.slider("Leverage", 1.0, 5.0, float(leverage), 1.0, key="calc_lev")
    c_px = c2.number_input("Price (₹)", min_value=10.0, value=500.0, step=10.0)
    c3, c4 = st.columns(2)
    c_move = c3.number_input("Move %", min_value=-5.0, max_value=10.0, value=1.5, step=0.25)
    c_trades = c4.number_input("Trades/Day", min_value=1, max_value=15, value=2, step=1)

    qty_c = max(1, int((capital_inr * c_lev * 0.96) // c_px))
    exit_c = c_px * (1 + c_move / 100.0)
    ch = calculate_charges(c_px, exit_c, qty_c, mode="INTRADAY")
    gross = (exit_c - c_px) * qty_c
    net = gross - ch["total_charges"]
    mo_fees = ch["total_charges"] * int(c_trades) * 20

    st.markdown(
        f"""<div class='stock-card'><div class='step-grid-4'>
        <div class='step-tile step-tile-blue'><div class='step-label'>Shares</div><div class='step-value'>{qty_c}</div><div class='step-sub'>₹{qty_c*c_px:,.0f}</div></div>
        <div class='step-tile'><div class='step-label'>Fee/Trade</div><div class='step-value'>₹{ch['total_charges']:,.0f}</div></div>
        <div class='step-tile {'step-tile-profit' if net >= 0 else 'step-tile-stop'}'><div class='step-label'>Net Profit</div><div class='step-value'>₹{net:+,.0f}</div></div>
        <div class='step-tile step-tile-stop'><div class='step-label'>Fees/Month</div><div class='step-value'>₹{mo_fees:,.0f}</div></div>
        </div></div>""",
        unsafe_allow_html=True,
    )
    if mo_fees > capital_inr * 0.25:
        st.error(f"🚨 {int(c_trades)} trades/day burns **₹{mo_fees:,.0f}/month** ({mo_fees/capital_inr*100:.0f}% of your cash)!")

    st.markdown("### 📰 Latest News")
    news_rows = db.get_recent_news(hours=96, limit=30)
    if news_rows:
        for n in news_rows[:12]:
            icon = "🟢" if n["sentiment_label"] == "BULLISH" else ("🔴" if n["sentiment_label"] == "BEARISH" else "⚪")
            tag = ", ".join(n["symbols"]) if n["symbols"] else "Market"
            st.markdown(f"{icon} **{tag}** — [{n['title']}]({n['link']})")
