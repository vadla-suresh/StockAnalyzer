# 📊 StockAnalyzer Pro — Free Indian NSE Market Strategist

A complete, **100% free-of-cost**, broker-independent stock market analysis system built for **Indian equities (NSE/BSE)** and tailored for a **₹10,000 capital** account.

Covers **both**:
1. **Intraday Trading** — Gap/RVOL/NR7/Pivot/30m ORB/VWAP watchlist with exact Entry, SL, Targets & same-day exit rules.
2. **Swing / Delivery Trading (1 Week – 1 Month)** — Multi-timeframe trend (Weekly + Daily), Relative Strength vs NIFTY 50, Volume Breakouts / EMA20 Pullbacks / VCP Squeezes, NSE EOD **Delivery % accumulation**, fundamentals & upcoming earnings warnings.

---

## Quick Start (30 seconds)

1. Double-click **`start_dashboard.bat`** (or run `python -m streamlit run app.py`).
2. Your browser opens `http://localhost:8501`.
3. Click **🚀 Run Live Market Scan** in the sidebar.
4. *(Optional)* Copy `.env.example` to `.env` to add free **Telegram Bot**, **Gmail SMTP**, or **Gemini API** keys.

---

## What It Includes (Built Like a Top Market Strategist)

- **Top-Down Market Regime Filter** — NIFTY 50, Bank Nifty, India VIX volatility regime, market breadth (A/D ratio, % > EMA20/50/200), global macro cues (S&P 500, NASDAQ, Nikkei, Hang Seng, Brent Crude, Gold, USD/INR, DXY, US 10Y), and NSE FII/DII flows.
- **Sector Rotation Engine** — 10 NSE sector indices ranked by 1W/1M Relative Strength vs NIFTY so longs come from **leading** sectors and intraday shorts from **lagging** sectors.
- **Free News & Catalyst Intelligence** — Aggregates Economic Times, Moneycontrol, Livemint & Google News RSS feeds, matches tickers, tags catalysts (`EARNINGS`, `ORDER_WIN`, `ANALYST_CALL`, `REGULATORY`, `CAPEX_EXPANSION`, etc.), and scores sentiment locally (no paid API required).
- **Exact Indian Tax, Brokerage & DP Charge Math** — Calculates brokerage, STT, NSE transaction fee, SEBI fee, Stamp Duty, GST, and flat **₹15.93 DP charge** on delivery sells. Shows exact **breakeven %** and **net ₹ P&L** at T1, T2, and SL!
- **₹10,000 Capital Guardrails** — Automatic affordability filter (skips ₹20,000/share stocks), max 1.5% risk per trade, intraday daily stop (3%), sector diversification cap (max 2 picks/sector), and small-delivery DP-charge drag warnings.
- **Deep-Dive Analyzer** — Type **any** NSE ticker to inspect candlestick + EMA20/50/200 + S/R levels, Pivots, Weekly trend, Fundamentals, News, and an instant sized trade plan.
- **Strategy Backtester** — Tests swing strategies over 1–3 years of free history **including slippage & exact charges**, compared against buy-and-hold.
- **Auto Paper-Trade Journal** — Automatically logs every daily pick and grades it against actual future OHLC prices (`TARGET_1`, `TARGET_2`, `STOP_LOSS`, `EXPIRED`) to measure real live accuracy!
- **Headless Automation & Alerts** — Daily HTML + Markdown briefings saved to `reports/`, free Telegram Bot & Gmail SMTP alerts, and Windows Task Scheduler script (`scripts/setup_scheduler.ps1`) for Mon–Fri **8:40 AM**, **9:35 AM**, and **4:30 PM IST**.
- **Pluggable Broker Adapter Template** — Ready at `providers/broker_adapter_template.py` so you can later plug in free live feeds from **Angel One SmartAPI**, **Upstox API**, or **FYERS API v3** with zero rewrite.

---

## Setting Up Free Alerts (Optional)

### Telegram Bot Alerts (2 minutes, free forever)
1. Message **`@BotFather`** on Telegram → `/newbot` → copy your **Bot Token**.
2. Send any message to your new bot, then message **`@userinfobot`** to get your numeric **Chat ID**.
3. Put `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`.

### Gmail Email Alerts (2 minutes, free forever)
1. Enable 2-Step Verification on your Google Account.
2. Create an **App Password** at Google Account → Security → App Passwords.
3. Put `SMTP_USER`, `SMTP_APP_PASSWORD`, and `EMAIL_TO` in `.env`.

### Automated Daily Schedule (Windows)
Run in PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File "C:\Users\MOHAN\Documents\StockAnalyzer\scripts\setup_scheduler.ps1"
```

---

## Golden Discipline Rules for ₹10,000 Capital
1. **Paper trade for 2–4 weeks first** using the built-in Journal before deploying real cash.
2. Never risk more than **1–2% (₹100–₹200)** per trade.
3. For **Delivery**, try to keep each position **≥ ₹2,500–₹3,500** so flat ₹15.93 DP charges don't eat your profit.
4. Respect **earnings warnings** and **India VIX spikes (>20)**—sitting in cash is a smart trade!
5. This software is for **research & educational decision-support only**, not SEBI-registered investment advice.
