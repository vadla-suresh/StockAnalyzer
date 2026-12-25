"""Curated Indian market universe, sectors, and global intermarket tickers."""
from __future__ import annotations

# Key Indian benchmarks (yfinance symbols)
BENCHMARKS = {
    "NIFTY 50": "^NSEI",
    "BANK NIFTY": "^NSEBANK",
    "INDIA VIX": "^INDIAVIX",
    "SENSEX": "^BSESN",
    "NIFTY MIDCAP 100": "^CRSLDX",  # fallback Nifty 500 if midcap index unavailable
}

# NSE Sector indices (yfinance symbols)
SECTOR_INDICES = {
    "IT": "^CNXIT",
    "BANK": "^NSEBANK",
    "AUTO": "^CNXAUTO",
    "PHARMA": "^CNXPHARMA",
    "FMCG": "^CNXFMCG",
    "METAL": "^CNXMETAL",
    "ENERGY": "^CNXENERGY",
    "REALTY": "^CNXREALTY",
    "PSU BANK": "^CNXPSUBANK",
    "INFRA": "^CNXINFRA",
    "MEDIA": "^CNXMEDIA",
}

# Global cues & intermarket drivers
GLOBAL_TICKERS = {
    "S&P 500": {"ticker": "^GSPC", "group": "US", "impact": "Positive risk-on cue"},
    "NASDAQ": {"ticker": "^IXIC", "group": "US", "impact": "Key cue for Indian IT"},
    "DOW JONES": {"ticker": "^DJI", "group": "US", "impact": "Broad US bluechip cue"},
    "NIKKEI 225": {"ticker": "^N225", "group": "Asia", "impact": "Asian morning sentiment"},
    "HANG SENG": {"ticker": "^HSI", "group": "Asia", "impact": "China/EM metals cue"},
    "BRENT CRUDE": {"ticker": "BZ=F", "group": "Commodity", "impact": "Rising hurts India CAD/paints/tyres; helps ONGC"},
    "GOLD": {"ticker": "GC=F", "group": "Commodity", "impact": "Safe-haven barometer"},
    "USD/INR": {"ticker": "INR=X", "group": "FX", "impact": "Weak INR helps IT/Pharma, pressures FIIs"},
    "DXY (Dollar Idx)": {"ticker": "DX-Y.NYB", "group": "FX", "impact": "Strong dollar pressures EM flows"},
    "US 10Y Yield": {"ticker": "^TNX", "group": "Rates", "impact": "Rising yields pressure growth/IT"},
}

# Curated high-liquidity Nifty 50 & Nifty Next 50 stocks: (symbol, company_name, sector)
STOCK_UNIVERSE: list[tuple[str, str, str]] = [
    # IT
    ("TCS", "Tata Consultancy Services", "IT"),
    ("INFY", "Infosys", "IT"),
    ("HCLTECH", "HCL Technologies", "IT"),
    ("WIPRO", "Wipro", "IT"),
    ("TECHM", "Tech Mahindra", "IT"),
    ("PERSISTENT", "Persistent Systems", "IT"),
    ("COFORGE", "Coforge", "IT"),
    # Private Banks & Financials
    ("HDFCBANK", "HDFC Bank", "BANK"),
    ("ICICIBANK", "ICICI Bank", "BANK"),
    ("KOTAKBANK", "Kotak Mahindra Bank", "BANK"),
    ("AXISBANK", "Axis Bank", "BANK"),
    ("INDUSINDBK", "IndusInd Bank", "BANK"),
    ("FEDERALBNK", "Federal Bank", "BANK"),
    ("IDFCFIRSTB", "IDFC First Bank", "BANK"),
    ("BAJFINANCE", "Bajaj Finance", "BANK"),
    ("BAJAJFINSV", "Bajaj Finserv", "BANK"),
    ("SHRIRAMFIN", "Shriram Finance", "BANK"),
    ("CHOLAFIN", "Cholamandalam Investment", "BANK"),
    ("SBILIFE", "SBI Life Insurance", "BANK"),
    ("HDFCLIFE", "HDFC Life Insurance", "BANK"),
    ("ICICIGI", "ICICI Lombard", "BANK"),
    ("JIOFIN", "Jio Financial Services", "BANK"),
    # PSU Banks
    ("SBIN", "State Bank of India", "PSU BANK"),
    ("BANKBARODA", "Bank of Baroda", "PSU BANK"),
    ("PNB", "Punjab National Bank", "PSU BANK"),
    ("CANBK", "Canara Bank", "PSU BANK"),
    ("UNIONBANK", "Union Bank of India", "PSU BANK"),
    # Auto
    ("MARUTI", "Maruti Suzuki", "AUTO"),
    ("M&M", "Mahindra & Mahindra", "AUTO"),
    ("BAJAJ-AUTO", "Bajaj Auto", "AUTO"),
    ("HEROMOTOCO", "Hero MotoCorp", "AUTO"),
    ("EICHERMOT", "Eicher Motors", "AUTO"),
    ("TVSMOTOR", "TVS Motor", "AUTO"),
    ("MOTHERSON", "Samvardhana Motherson", "AUTO"),
    ("BOSCHLTD", "Bosch India", "AUTO"),
    ("ASHOKLEY", "Ashok Leyland", "AUTO"),
    # Pharma & Healthcare
    ("SUNPHARMA", "Sun Pharma", "PHARMA"),
    ("DRREDDY", "Dr. Reddys Labs", "PHARMA"),
    ("CIPLA", "Cipla", "PHARMA"),
    ("DIVISLAB", "Divis Laboratories", "PHARMA"),
    ("APOLLOHOSP", "Apollo Hospitals", "PHARMA"),
    ("LUPIN", "Lupin", "PHARMA"),
    ("AUROPHARMA", "Aurobindo Pharma", "PHARMA"),
    ("ZYDUSLIFE", "Zydus Lifesciences", "PHARMA"),
    ("TORNTPHARM", "Torrent Pharma", "PHARMA"),
    # FMCG & Consumer
    ("ITC", "ITC", "FMCG"),
    ("HINDUNILVR", "Hindustan Unilever", "FMCG"),
    ("NESTLEIND", "Nestle India", "FMCG"),
    ("BRITANNIA", "Britannia Industries", "FMCG"),
    ("TATACONSUM", "Tata Consumer Products", "FMCG"),
    ("DABUR", "Dabur India", "FMCG"),
    ("GODREJCP", "Godrej Consumer Products", "FMCG"),
    ("MARICO", "Marico", "FMCG"),
    ("COLPAL", "Colgate-Palmolive India", "FMCG"),
    ("VARUNBEV", "Varun Beverages", "FMCG"),
    ("VBL", "Varun Beverages", "FMCG"),
    ("TRENT", "Trent", "FMCG"),
    ("TITAN", "Titan Company", "FMCG"),
    ("ASIANPAINT", "Asian Paints", "FMCG"),
    ("PIDILITIND", "Pidilite Industries", "FMCG"),
    ("DMART", "Avenue Supermarts", "FMCG"),
    # Metals & Mining
    ("TATASTEEL", "Tata Steel", "METAL"),
    ("JSWSTEEL", "JSW Steel", "METAL"),
    ("HINDALCO", "Hindalco Industries", "METAL"),
    ("COALINDIA", "Coal India", "METAL"),
    ("VEDL", "Vedanta", "METAL"),
    ("JINDALSTEL", "Jindal Steel & Power", "METAL"),
    ("NMDC", "NMDC", "METAL"),
    ("SAIL", "Steel Authority of India", "METAL"),
    ("NATIONALUM", "National Aluminium", "METAL"),
    # Energy / Power / Oil & Gas
    ("RELIANCE", "Reliance Industries", "ENERGY"),
    ("ONGC", "ONGC", "ENERGY"),
    ("NTPC", "NTPC", "ENERGY"),
    ("POWERGRID", "Power Grid Corp", "ENERGY"),
    ("BPCL", "Bharat Petroleum", "ENERGY"),
    ("IOC", "Indian Oil Corp", "ENERGY"),
    ("GAIL", "GAIL India", "ENERGY"),
    ("TATAPOWER", "Tata Power", "ENERGY"),
    ("ADANIGREEN", "Adani Green Energy", "ENERGY"),
    ("ADANIPOWER", "Adani Power", "ENERGY"),
    ("JSWENERGY", "JSW Energy", "ENERGY"),
    # Infra / Capital Goods / Defence / Telecom
    ("LT", "Larsen & Toubro", "INFRA"),
    ("ULTRACEMCO", "UltraTech Cement", "INFRA"),
    ("GRASIM", "Grasim Industries", "INFRA"),
    ("AMBUJACEM", "Ambuja Cements", "INFRA"),
    ("SHREECEM", "Shree Cement", "INFRA"),
    ("ADANIENT", "Adani Enterprises", "INFRA"),
    ("ADANIPORTS", "Adani Ports & SEZ", "INFRA"),
    ("BEL", "Bharat Electronics", "INFRA"),
    ("HAL", "Hindustan Aeronautics", "INFRA"),
    ("SIEMENS", "Siemens India", "INFRA"),
    ("ABB", "ABB India", "INFRA"),
    ("CGPOWER", "CG Power & Industrial", "INFRA"),
    ("HAVELLS", "Havells India", "INFRA"),
    ("POLYCAB", "Polycab India", "INFRA"),
    ("BHARTIARTL", "Bharti Airtel", "INFRA"),
    ("IRCTC", "IRCTC", "INFRA"),
    ("INDIGO", "InterGlobe Aviation", "INFRA"),
    ("BHEL", "Bharat Heavy Electricals", "INFRA"),
    # Realty
    ("DLF", "DLF", "REALTY"),
    ("GODREJPROP", "Godrej Properties", "REALTY"),
    ("OBEROIRLTY", "Oberoi Realty", "REALTY"),
    ("PRESTIGE", "Prestige Estates", "REALTY"),
    ("LODHA", "Macrotech Developers", "REALTY"),
]

# Deduplicate keeping first occurrence (e.g. VBL vs VARUNBEV)
_SEEN: set[str] = set()
CLEAN_UNIVERSE: list[tuple[str, str, str]] = []
for _sym, _name, _sec in STOCK_UNIVERSE:
    if _sym == "VARUNBEV":
        continue  # NSE ticker is VBL
    if _sym not in _SEEN:
        _SEEN.add(_sym)
        CLEAN_UNIVERSE.append((_sym, _name, _sec))

STOCK_META: dict[str, dict[str, str]] = {
    sym: {"symbol": sym, "name": name, "sector": sec}
    for sym, name, sec in CLEAN_UNIVERSE
}

NIFTY50_CORE = [
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "BHARTIARTL", "INFY", "SBIN",
    "ITC", "HINDUNILVR", "LT", "BAJFINANCE", "HCLTECH", "MARUTI", "SUNPHARMA",
    "M&M", "KOTAKBANK", "AXISBANK", "ULTRACEMCO", "NTPC", "TITAN", "ONGC",
    "ADANIENT", "ADANIPORTS", "POWERGRID", "COALINDIA", "TATASTEEL", "JSWSTEEL",
    "ASIANPAINT", "BAJAJFINSV", "NESTLEIND", "GRASIM", "HINDALCO", "WIPRO",
    "TECHM", "BAJAJ-AUTO", "CIPLA", "DRREDDY", "DIVISLAB", "EICHERMOT",
    "HEROMOTOCO", "APOLLOHOSP", "BPCL", "TATACONSUM", "BRITANNIA", "INDUSINDBK",
    "SBILIFE", "HDFCLIFE", "SHRIRAMFIN", "TRENT", "BEL",
]


def get_universe(level: str = "NIFTY100") -> list[dict[str, str]]:
    lvl = (level or "NIFTY100").upper()
    if lvl == "NIFTY50":
        return [STOCK_META[s] for s in NIFTY50_CORE if s in STOCK_META]
    return [STOCK_META[s] for s, _, _ in CLEAN_UNIVERSE]


def nse_to_yf(symbol: str) -> str:
    s = symbol.strip().upper()
    if s.startswith("^") or "=" in s or s.endswith(".NS") or s.endswith(".BO"):
        return s
    return f"{s}.NS"


def yf_to_nse(ticker: str) -> str:
    t = ticker.strip().upper()
    if t.endswith(".NS") or t.endswith(".BO"):
        return t[:-3]
    return t
