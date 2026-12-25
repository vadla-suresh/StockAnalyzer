"""Free RSS news aggregator, stock/catalyst tagger, local sentiment scorer, and optional Gemini brief."""
from __future__ import annotations

import logging
import re
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote_plus

import feedparser
from bs4 import BeautifulSoup

from config import settings
from db.database import Database
from providers.universe import CLEAN_UNIVERSE

logger = logging.getLogger(__name__)

# Free Indian & Global financial RSS feeds (no API keys needed)
MARKET_FEEDS: list[tuple[str, str]] = [
    ("Economic Times Markets", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
    ("Economic Times Stocks", "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms"),
    ("Livemint Markets", "https://www.livemint.com/rss/markets"),
    ("Moneycontrol Top", "https://www.moneycontrol.com/rss/MCtopnews.xml"),
    ("Google News India Stocks", "https://news.google.com/rss/search?q=NSE+OR+Nifty+OR+Sensex+stock+market+India&hl=en-IN&gl=IN&ceid=IN:en"),
]

# Catalyst rules
CATALYST_PATTERNS: list[tuple[str, list[str]]] = [
    ("EARNINGS", [r"\bq[1-4]\b", r"\bearnings\b", r"\bresults?\b", r"\bnet profit\b", r"\brevenue\b", r"\bebitda\b"]),
    ("ORDER_WIN", [r"\border win\b", r"\bbags? (?:rs|₹|crore|order|contract)", r"\bcontract\b", r"\bdeal win\b", r"\btender\b"]),
    ("ANALYST_CALL", [r"\bbuy rating\b", r"\bupgrade\b", r"\bdowngrade\b", r"\btarget price\b", r"\binitiate\b", r"\bunderperform\b", r"\boutperform\b"]),
    ("REGULATORY", [r"\bsebi\b", r"\brbi\b", r"\bpenalty\b", r"\bfine\b", r"\bprobe\b", r"\binvestigation\b", r"\busfda\b", r"\bform 483\b", r"\bnotice\b"]),
    ("CAPEX_EXPANSION", [r"\bacquisition\b", r"\bmerger\b", r"\bexpansion\b", r"\bcapex\b", r"\blaunch(?:es|ed)?\b", r"\bnew plant\b", r"\bjoint venture\b"]),
    ("CORPORATE_ACTION", [r"\bdividend\b", r"\bbuyback\b", r"\bbonus\b", r"\bstock split\b", r"\bqip\b", r"\bblock deal\b", r"\bbulk deal\b", r"\bpromoter\b"]),
    ("MACRO", [r"\binflation\b", r"\bgdp\b", r"\bfed\b", r"\binterest rate\b", r"\brepo rate\b", r"\btariff\b", r"\bcrude\b", r"\brupee\b", r"\bfii\b", r"\bdii\b"]),
]

# Financial sentiment lexicon (weighted)
BULL_WORDS: dict[str, float] = {
    "surge": 2.0, "surges": 2.0, "rally": 2.0, "rallies": 2.0, "soar": 2.2, "jump": 1.6,
    "jumps": 1.6, "beat": 2.0, "beats": 2.0, "upgrade": 2.4, "upgraded": 2.4, "outperform": 2.0,
    "bullish": 2.2, "record high": 2.4, "all-time high": 2.4, "strong": 1.3, "growth": 1.2,
    "profit rises": 2.2, "profit jumps": 2.4, "bags order": 2.5, "order win": 2.5, "wins order": 2.5,
    "buyback": 1.8, "dividend": 1.2, "expansion": 1.4, "approval": 1.8, "gains": 1.4,
    "boost": 1.5, "positive": 1.2, "recovery": 1.3, "breakout": 1.8, "inflows": 1.8,
}

BEAR_WORDS: dict[str, float] = {
    "crash": -2.5, "plunge": -2.4, "plunges": -2.4, "slump": -2.2, "slumps": -2.2, "tumble": -2.0,
    "fall": -1.4, "falls": -1.4, "drop": -1.5, "drops": -1.5, "miss": -2.0, "misses": -2.0,
    "downgrade": -2.4, "downgraded": -2.4, "underperform": -2.0, "bearish": -2.2, "weak": -1.4,
    "loss": -1.8, "net loss": -2.5, "profit falls": -2.2, "profit drops": -2.2, "penalty": -2.2,
    "fine": -1.8, "probe": -2.2, "fraud": -3.0, "default": -3.0, "warning": -1.8, "concern": -1.2,
    "outflows": -1.8, "sell-off": -2.0, "selloff": -2.0, "cuts guidance": -2.6, "recall": -2.2,
    "ban": -2.0, "pressure": -1.2, "decline": -1.5, "headwind": -1.4,
}

NEGATIONS = {"not", "no", "never", "despite", "without", "fails", "unable"}

# Build lookup aliases for ticker matching
def _build_aliases() -> list[tuple[str, str, str, re.Pattern[str]]]:
    aliases: list[tuple[str, str, str, re.Pattern[str]]] = []
    # Explicit common nicknames for better recall
    extra = {
        "RELIANCE": ["Reliance", "RIL"],
        "HDFCBANK": ["HDFC Bank"],
        "ICICIBANK": ["ICICI Bank"],
        "SBIN": ["SBI", "State Bank"],
        "TCS": ["TCS", "Tata Consultancy"],
        "INFY": ["Infosys"],
        "BHARTIARTL": ["Airtel", "Bharti Airtel"],
        "M&M": ["Mahindra & Mahindra", "M&M"],
        "BAJFINANCE": ["Bajaj Finance"],
        "HINDUNILVR": ["HUL", "Hindustan Unilever"],
        "LT": ["L&T", "Larsen & Toubro"],
        "SUNPHARMA": ["Sun Pharma"],
        "HAL": ["HAL", "Hindustan Aeronautics"],
        "BEL": ["Bharat Electronics"],
        "ONGC": ["ONGC"],
        "NTPC": ["NTPC"],
        "ITC": ["ITC"],
        "ZOMATO": ["Zomato"],
        "DMART": ["DMart", "Avenue Supermarts"],
        "INDIGO": ["IndiGo", "InterGlobe"],
    }
    for sym, name, sec in CLEAN_UNIVERSE:
        terms = set(extra.get(sym, []))
        # Add clean company name & symbol if >= 3 chars and not generic
        short_name = name.replace(" Industries", "").replace(" India", "").replace(" Limited", "").strip()
        if len(short_name) >= 4:
            terms.add(short_name)
        if len(sym) >= 4 and sym not in {"TECHM", "VBL", "LODHA"}:
            terms.add(sym)
        if terms:
            escaped = sorted((re.escape(t) for t in terms), key=len, reverse=True)
            pat = re.compile(r"\b(?:" + "|".join(escaped) + r")\b", re.IGNORECASE)
            aliases.append((sym, name, sec, pat))
    return aliases


TICKER_ALIASES = _build_aliases()


def _clean_html(text: str) -> str:
    if not text:
        return ""
    if "<" not in text:
        return re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+", " ", BeautifulSoup(text, "html.parser").get_text(" ")).strip()


def score_sentiment(text: str) -> tuple[float, str]:
    """Return sentiment score in [-100, +100] and label."""
    low = text.lower()
    total = 0.0

    for phrase, weight in BULL_WORDS.items():
        if phrase in low:
            # Simple negation check right before phrase
            idx = low.find(phrase)
            prefix = low[max(0, idx - 22) : idx].split()
            if any(w in NEGATIONS for w in prefix[-3:]):
                total -= weight * 0.6
            else:
                total += weight

    for phrase, weight in BEAR_WORDS.items():
        if phrase in low:
            idx = low.find(phrase)
            prefix = low[max(0, idx - 22) : idx].split()
            if any(w in NEGATIONS for w in prefix[-3:]):
                total -= weight * 0.4
            else:
                total += weight

    score = max(-100.0, min(100.0, total * 18.0))
    if score >= 20:
        label = "BULLISH"
    elif score <= -20:
        label = "BEARISH"
    else:
        label = "NEUTRAL"
    return round(score, 1), label


def tag_catalyst(text: str) -> str:
    low = text.lower()
    for cat, patterns in CATALYST_PATTERNS:
        for p in patterns:
            if re.search(p, low):
                return cat
    return "GENERAL"


def match_symbols(text: str) -> tuple[list[str], str | None]:
    matched: list[str] = []
    sector: str | None = None
    for sym, _name, sec, pat in TICKER_ALIASES:
        if pat.search(text):
            matched.append(sym)
            if sector is None:
                sector = sec
    return matched[:6], sector


def _parse_entry_date(entry: Any) -> str:
    raw = entry.get("published") or entry.get("updated") or ""
    if not raw:
        return ""
    try:
        dt = parsedate_to_datetime(raw)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(raw)[:19]


def fetch_market_news(db: Database | None = None, max_per_feed: int = 20) -> list[dict[str, Any]]:
    """Fetch, deduplicate, tag, score, and persist market-wide RSS news."""
    items: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for source, url in MARKET_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:max_per_feed]:
                title = _clean_html(entry.get("title", ""))
                if not title:
                    continue
                norm = re.sub(r"[^a-z0-9]", "", title.lower())[:70]
                if norm in seen_titles:
                    continue
                seen_titles.add(norm)
                summary = _clean_html(entry.get("summary", ""))[:320]
                blob = f"{title}. {summary}"
                syms, sector = match_symbols(blob)
                s_score, s_label = score_sentiment(blob)
                items.append(
                    {
                        "published_at": _parse_entry_date(entry),
                        "source": source,
                        "title": title,
                        "link": entry.get("link", ""),
                        "summary": summary,
                        "symbols": syms,
                        "sector": sector,
                        "catalyst": tag_catalyst(blob),
                        "sentiment_score": s_score,
                        "sentiment_label": s_label,
                    }
                )
        except Exception as exc:
            logger.debug("Feed failed %s: %s", source, exc)

    if db and items:
        db.insert_news(items)
    return items


def fetch_stock_news(symbol: str, company_name: str = "", limit: int = 8) -> list[dict[str, Any]]:
    """Fetch targeted recent Google News RSS items for a specific NSE stock."""
    q = f"{company_name or symbol} NSE stock"
    url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"
    out: list[dict[str, Any]] = []
    try:
        feed = feedparser.parse(url)
        for entry in feed.entries[:limit]:
            title = _clean_html(entry.get("title", ""))
            if not title:
                continue
            summary = _clean_html(entry.get("summary", ""))[:240]
            blob = f"{title}. {summary}"
            s_score, s_label = score_sentiment(blob)
            out.append(
                {
                    "published_at": _parse_entry_date(entry),
                    "source": entry.get("source", {}).get("title", "Google News") if isinstance(entry.get("source"), dict) else "Google News",
                    "title": title,
                    "link": entry.get("link", ""),
                    "catalyst": tag_catalyst(blob),
                    "sentiment_score": s_score,
                    "sentiment_label": s_label,
                    "symbols": [symbol.upper()],
                }
            )
    except Exception as exc:
        logger.debug("Stock news failed for %s: %s", symbol, exc)
    return out


def compute_symbol_sentiment(news_items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Aggregate sentiment & top catalyst per symbol."""
    bucket: dict[str, list[dict[str, Any]]] = {}
    for it in news_items:
        for sym in it.get("symbols", []):
            bucket.setdefault(sym, []).append(it)
    out: dict[str, dict[str, Any]] = {}
    for sym, rows in bucket.items():
        avg_score = sum(float(r.get("sentiment_score", 0.0)) for r in rows) / len(rows)
        label = "BULLISH" if avg_score >= 18 else ("BEARISH" if avg_score <= -18 else "NEUTRAL")
        catalysts = [r["catalyst"] for r in rows if r.get("catalyst") and r["catalyst"] != "GENERAL"]
        out[sym] = {
            "count": len(rows),
            "avg_sentiment": round(avg_score, 1),
            "label": label,
            "top_catalyst": catalysts[0] if catalysts else "GENERAL",
            "headlines": [
                {"title": r["title"], "link": r.get("link", ""), "sentiment": r.get("sentiment_label", "NEUTRAL"), "catalyst": r.get("catalyst", "GENERAL")}
                for r in rows[:3]
            ],
        }
    return out


def optional_gemini_brief(prompt_context: str) -> str | None:
    """Optional free-tier Gemini strategist summary if explicitly enabled via ENABLE_GEMINI_BRIEF=1."""
    if not settings.enable_gemini_brief or not settings.gemini_api_key:
        return None
    try:
        from google import genai  # type: ignore

        client = genai.Client(api_key=settings.gemini_api_key)
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=(
                "You are a senior Indian NSE stock market strategist advising a disciplined trader "
                "with ₹10,000 capital. Summarize the following daily scan in 5-7 crisp bullet points: "
                "market regime, best sectors, top intraday idea, top swing/delivery idea, key risk warning, "
                "and remind them to respect stops/charges. Be concise and objective (no hype/guarantees).\n\n"
                f"{prompt_context}"
            ),
        )
        return (resp.text or "").strip() or None
    except Exception as exc:
        logger.debug("Optional Gemini brief failed: %s", exc)
        return None
