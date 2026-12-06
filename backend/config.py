"""Configuration, watchlists, and runtime API key settings."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Curated liquid Indian NSE blue-chips & momentum leaders for the default Screener
INDIAN_STOCK_UNIVERSE = [
    {"symbol": "RELIANCE.NS", "name": "Reliance Industries", "sector": "Energy & Telecom"},
    {"symbol": "TCS.NS", "name": "Tata Consultancy Services", "sector": "IT Services"},
    {"symbol": "HDFCBANK.NS", "name": "HDFC Bank", "sector": "Banking"},
    {"symbol": "ICICIBANK.NS", "name": "ICICI Bank", "sector": "Banking"},
    {"symbol": "INFY.NS", "name": "Infosys", "sector": "IT Services"},
    {"symbol": "SBIN.NS", "name": "State Bank of India", "sector": "Banking"},
    {"symbol": "BHARTIARTL.NS", "name": "Bharti Airtel", "sector": "Telecom"},
    {"symbol": "ITC.NS", "name": "ITC Limited", "sector": "FMCG"},
    {"symbol": "LT.NS", "name": "Larsen & Toubro", "sector": "Infrastructure"},
    {"symbol": "HINDUNILVR.NS", "name": "Hindustan Unilever", "sector": "FMCG"},
    {"symbol": "BAJFINANCE.NS", "name": "Bajaj Finance", "sector": "NBFC"},
    {"symbol": "AXISBANK.NS", "name": "Axis Bank", "sector": "Banking"},
    {"symbol": "SUNPHARMA.NS", "name": "Sun Pharma", "sector": "Pharma"},
    {"symbol": "MARUTI.NS", "name": "Maruti Suzuki", "sector": "Auto"},
    {"symbol": "TITAN.NS", "name": "Titan Company", "sector": "Consumer & Jewellery"},
    {"symbol": "HAL.NS", "name": "Hindustan Aeronautics", "sector": "Defence"},
    {"symbol": "BEL.NS", "name": "Bharat Electronics", "sector": "Defence"},
    {"symbol": "WIPRO.NS", "name": "Wipro", "sector": "IT Services"},
    {"symbol": "ADANIENT.NS", "name": "Adani Enterprises", "sector": "Conglomerate"},
    {"symbol": "KOTAKBANK.NS", "name": "Kotak Mahindra Bank", "sector": "Banking"},
    {"symbol": "NTPC.NS", "name": "NTPC Limited", "sector": "Power"},
    {"symbol": "TRENT.NS", "name": "Trent Limited", "sector": "Retail"},
]

GOLD_INSTRUMENTS = [
    {"symbol": "GOLDBEES.NS", "name": "Nippon India ETF Gold BeES (NSE)", "sector": "Indian Gold ETF"},
    {"symbol": "GC=F", "name": "COMEX Gold Futures (Global Spot Proxy)", "sector": "Global Gold"},
    {"symbol": "GLD", "name": "SPDR Gold Shares ETF (Global)", "sector": "Global Gold ETF"},
    {"symbol": "GOLDCASE.NS", "name": "Zerodha Gold ETF (NSE)", "sector": "Indian Gold ETF"},
    {"symbol": "SILVERBEES.NS", "name": "Nippon India Silver ETF (NSE)", "sector": "Indian Silver ETF"},
]

INDICES_UNIVERSE = [
    {"symbol": "^NSEI", "name": "NIFTY 50", "sector": "Indian Index"},
    {"symbol": "^BSESN", "name": "SENSEX", "sector": "Indian Index"},
    {"symbol": "^INDIAVIX", "name": "India VIX", "sector": "Volatility"},
]


class RuntimeSettings:
    """In-memory runtime settings initialized from environment variables."""

    def __init__(self) -> None:
        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
        self.finnhub_api_key: str = os.getenv("FINNHUB_API_KEY", "").strip()
        self.twelvedata_api_key: str = os.getenv("TWELVEDATA_API_KEY", "").strip()
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip()

    def status(self) -> dict[str, object]:
        return {
            "gemini_configured": bool(self.gemini_api_key),
            "gemini_model": self.gemini_model,
            "finnhub_configured": bool(self.finnhub_api_key),
            "twelvedata_configured": bool(self.twelvedata_api_key),
        }


settings = RuntimeSettings()
