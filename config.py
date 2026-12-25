"""Central configuration for StockAnalyzer."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
REPORTS_DIR = BASE_DIR / "reports"
DB_PATH = DATA_DIR / "stock_analyzer.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# Load .env if present
load_dotenv(BASE_DIR / ".env")


def _float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    capital_inr: float = _float("CAPITAL_INR", 10000.0)
    intraday_leverage: float = _float("INTRADAY_LEVERAGE", 5.0)
    max_intraday_daily_loss_inr: float = _float("MAX_INTRADAY_DAILY_LOSS_INR", 500.0)
    max_risk_pct: float = _float("MAX_RISK_PCT_PER_TRADE", 1.5)
    daily_max_loss_pct: float = _float("DAILY_MAX_LOSS_PCT", 3.0)
    weekly_dd_alert_pct: float = _float("WEEKLY_DRAWDOWN_ALERT_PCT", 5.0)
    max_intraday_positions: int = _int("MAX_INTRADAY_POSITIONS", 2)  # Max 1–2 focused trades/day to stop fee bleed!
    max_swing_positions: int = _int("MAX_SWING_POSITIONS", 2)  # Concentrated 2 slots (~₹4,800 ea on ₹10k) cuts DP charge drag!

    # Indian equity brokerage/statutory rates (NSE)
    intraday_brokerage_pct: float = _float("INTRADAY_BROKERAGE_PCT", 0.0003)
    intraday_brokerage_cap: float = _float("INTRADAY_BROKERAGE_CAP", 20.0)
    delivery_brokerage_flat: float = _float("DELIVERY_BROKERAGE_FLAT", 0.0)
    dp_charge_with_gst: float = _float("DP_CHARGE_WITH_GST", 15.93)

    # Scanner filters
    scan_universe: str = os.getenv("SCAN_UNIVERSE", "NIFTY100").strip().upper()
    min_stock_price: float = _float("MIN_STOCK_PRICE", 30.0)
    min_avg_turnover_cr: float = _float("MIN_AVG_TURNOVER_CR", 10.0)
    top_intraday_picks: int = _int("TOP_INTRADAY_PICKS", 6)
    top_swing_picks: int = _int("TOP_SWING_PICKS", 6)

    # Alerts
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    smtp_host: str = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    smtp_port: int = _int("SMTP_PORT", 587)
    smtp_user: str = os.getenv("SMTP_USER", "").strip()
    smtp_app_password: str = os.getenv("SMTP_APP_PASSWORD", "").strip()
    email_to: str = os.getenv("EMAIL_TO", "").strip()

    # Optional Gemini narrative layer (only activates if GEMINI_API_KEY and ENABLE_GEMINI_BRIEF=1)
    enable_gemini_brief: bool = os.getenv("ENABLE_GEMINI_BRIEF", "0").strip() == "1"
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

    # Data provider ("public" default; ready for "angelone"/"upstox"/"fyers")
    data_provider: str = os.getenv("DATA_PROVIDER", "public").strip().lower()


settings = Settings()

# Market hours (IST)
MARKET_OPEN_STR = "09:15"
MARKET_CLOSE_STR = "15:30"
TIMEZONE = "Asia/Kolkata"

# User-Agent for public feeds
HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
