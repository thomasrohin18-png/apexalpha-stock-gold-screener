"""Real-time / near real-time market data loader with TTL caching and Indian Gold conversion."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from typing import Any

import httpx
import numpy as np
import pandas as pd
import yfinance as yf

from .config import GOLD_INSTRUMENTS, INDIAN_STOCK_UNIVERSE, INDICES_UNIVERSE, settings

IST = timezone(timedelta(hours=5, minutes=30))

_CACHE: dict[str, tuple[float, Any]] = {}


def _cache_get(key: str, ttl: float) -> Any | None:
    item = _CACHE.get(key)
    if item and (time.time() - item[0]) < ttl:
        return item[1]
    return None


def _cache_set(key: str, value: Any) -> Any:
    _CACHE[key] = (time.time(), value)
    return value


def clear_cache() -> None:
    _CACHE.clear()


def is_gold_symbol(symbol: str) -> bool:
    s = symbol.upper()
    return any(k in s for k in ("GC=F", "XAU", "GLD", "GOLDBEES", "GOLDCASE", "SILVERBEES", "SI=F", "GOLD"))


def market_clock_status(symbol: str) -> dict[str, Any]:
    now_ist = datetime.now(IST)
    s = symbol.upper()
    if s in ("GC=F", "XAUUSD=X", "SI=F", "DX-Y.NYB"):
        is_weekend = now_ist.weekday() == 5 or (now_ist.weekday() == 6 and now_ist.hour < 3)
        return {
            "market": "Global COMEX / Spot",
            "is_open": not is_weekend,
            "session": "24h Mon-Fri Global Session" if not is_weekend else "Weekend Closed",
            "ist_time": now_ist.strftime("%d %b %Y, %I:%M %p IST"),
        }
    if s.endswith(".NS") or s.endswith(".BO") or s.startswith("^NSE") or s.startswith("^BSESN") or s == "^INDIAVIX":
        is_weekday = now_ist.weekday() < 5
        mins = now_ist.hour * 60 + now_ist.minute
        open_mins = 9 * 60 + 15
        close_mins = 15 * 60 + 30
        is_open = is_weekday and (open_mins <= mins <= close_mins)
        return {
            "market": "NSE / BSE India",
            "is_open": is_open,
            "session": "Market Open (9:15 AM - 3:30 PM IST)" if is_open else "After-Hours / Closed",
            "ist_time": now_ist.strftime("%d %b %Y, %I:%M %p IST"),
        }
    return {
        "market": "Global Exchange",
        "is_open": now_ist.weekday() < 5,
        "session": "Live / Delayed Feed",
        "ist_time": now_ist.strftime("%d %b %Y, %I:%M %p IST"),
    }


def normalize_symbol(raw: str) -> str:
    s = raw.strip().upper()
    if not s:
        return "RELIANCE.NS"
    aliases = {
        "GOLD": "GC=F",
        "XAUUSD": "GC=F",
        "XAU": "GC=F",
        "GLD": "GLD",
        "GOLDBEES": "GOLDBEES.NS",
        "NIFTY": "^NSEI",
        "NIFTY50": "^NSEI",
        "SENSEX": "^BSESN",
        "SILVER": "SI=F",
        "SILVERBEES": "SILVERBEES.NS",
    }
    if s in aliases:
        return aliases[s]
    if any(ch in s for ch in (".", "=", "^", "-")):
        return s

    # Check known Indian watchlist first
    for item in INDIAN_STOCK_UNIVERSE + GOLD_INSTRUMENTS:
        if item["symbol"].split(".")[0] == s:
            return item["symbol"]

    # Try NSE suffix first if not already suffixed, fallback to bare symbol
    cached_ns = _cache_get(f"resolve:{s}", 3600)
    if cached_ns:
        return cached_ns

    try:
        test_ns = yf.Ticker(f"{s}.NS").history(period="5d", interval="1d")
        if test_ns is not None and not test_ns.empty:
            return _cache_set(f"resolve:{s}", f"{s}.NS")
    except Exception:
        pass
    return _cache_set(f"resolve:{s}", s)


def _fetch_twelvedata_quote(symbol: str) -> float | None:
    if not settings.twelvedata_api_key:
        return None
    td_sym = symbol.replace(".NS", ":NSE").replace(".BO", ":BSE")
    if symbol == "XAUUSD=X":
        td_sym = "XAU/USD"
    try:
        with httpx.Client(timeout=4.0) as client:
            r = client.get(
                "https://api.twelvedata.com/price",
                params={"symbol": td_sym, "apikey": settings.twelvedata_api_key},
            )
            data = r.json()
            if "price" in data:
                return float(data["price"])
    except Exception:
        pass
    return None


def _clean_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [col[0] for col in out.columns]
    for col in ("Open", "High", "Low", "Close"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    if "Volume" not in out.columns:
        out["Volume"] = 0.0
    else:
        out["Volume"] = pd.to_numeric(out["Volume"], errors="coerce").fillna(0.0)
    out = out.dropna(subset=["Close", "High", "Low", "Open"])
    return out


def fetch_market_bundle(symbol: str, interval: str = "1d") -> dict[str, Any]:
    """Fetch daily (3y) for strategy backtesting + optional intraday + live quote."""
    sym = normalize_symbol(symbol)
    cache_key = f"bundle:{sym}:{interval}"
    cached = _cache_get(cache_key, 45.0)
    if cached is not None:
        return cached

    ticker = yf.Ticker(sym)
    daily_df = _clean_ohlcv(ticker.history(period="3y", interval="1d", auto_adjust=True))
    if daily_df.empty:
        daily_df = _clean_ohlcv(ticker.history(period="1y", interval="1d", auto_adjust=True))
    if daily_df.empty:
        raise ValueError(f"No market data found for symbol '{sym}'. Try adding .NS (NSE) or .BO (BSE).")

    # Intraday for chart or freshest quote
    intraday_df = pd.DataFrame()
    if interval in ("5m", "15m", "1h"):
        period = "5d" if interval in ("5m", "15m") else "1mo"
        intraday_df = _clean_ohlcv(ticker.history(period=period, interval=interval, auto_adjust=True))

    # Latest live price check (fast_info + optional TwelveData + intraday close)
    latest_price = float(daily_df["Close"].iloc[-1])
    prev_close = float(daily_df["Close"].iloc[-2]) if len(daily_df) > 1 else latest_price
    feed_source = "Yahoo Finance (Daily/Near-Realtime)"

    try:
        fi = ticker.fast_info
        lp = getattr(fi, "last_price", None) or (fi.get("lastPrice") if isinstance(fi, dict) else None)
        pc = getattr(fi, "previous_close", None) or (fi.get("previousClose") if isinstance(fi, dict) else None)
        if lp and np.isfinite(float(lp)) and float(lp) > 0:
            latest_price = float(lp)
        if pc and np.isfinite(float(pc)) and float(pc) > 0:
            prev_close = float(pc)
    except Exception:
        pass

    if not intraday_df.empty:
        intra_last = float(intraday_df["Close"].iloc[-1])
        if np.isfinite(intra_last) and intra_last > 0:
            latest_price = intra_last
            feed_source = f"Yahoo Finance ({interval} Intraday)"

    td_price = _fetch_twelvedata_quote(sym)
    if td_price is not None:
        latest_price = td_price
        feed_source = "TwelveData Real-Time"

    # Patch last bar close if live quote moved
    if abs(latest_price - float(daily_df["Close"].iloc[-1])) / max(latest_price, 1e-6) < 0.15:
        daily_df.iloc[-1, daily_df.columns.get_loc("Close")] = latest_price
        if latest_price > float(daily_df["High"].iloc[-1]):
            daily_df.iloc[-1, daily_df.columns.get_loc("High")] = latest_price
        if latest_price < float(daily_df["Low"].iloc[-1]):
            daily_df.iloc[-1, daily_df.columns.get_loc("Low")] = latest_price

    change = latest_price - prev_close
    change_pct = (change / prev_close * 100.0) if prev_close > 0 else 0.0

    # Metadata (cached longer)
    info = _cache_get(f"info:{sym}", 600.0)
    if info is None:
        try:
            raw_info = ticker.info or {}
            info = _cache_set(f"info:{sym}", raw_info)
        except Exception:
            info = {}

    currency = info.get("currency") or ("INR" if sym.endswith((".NS", ".BO")) else "USD")
    name = info.get("shortName") or info.get("longName") or sym

    # 52W stats from daily_df as reliable fallback
    df_52w = daily_df.tail(252)
    high_52w = float(info.get("fiftyTwoWeekHigh") or df_52w["High"].max())
    low_52w = float(info.get("fiftyTwoWeekLow") or df_52w["Low"].min())

    bundle = {
        "symbol": sym,
        "name": name,
        "currency": currency,
        "currency_symbol": "₹" if currency == "INR" else "$",
        "price": round(latest_price, 2),
        "prev_close": round(prev_close, 2),
        "change": round(change, 2),
        "change_pct": round(change_pct, 2),
        "high_52w": round(high_52w, 2),
        "low_52w": round(low_52w, 2),
        "feed_source": feed_source,
        "market_status": market_clock_status(sym),
        "daily_df": daily_df,
        "chart_df": intraday_df if not intraday_df.empty else daily_df.tail(180),
        "info": info,
    }
    return _cache_set(cache_key, bundle)


def fetch_gold_macro_context() -> dict[str, Any]:
    """Fetch macro drivers affecting Gold & Indian Gold prices (USD/INR, DXY, US10Y, Silver)."""
    cached = _cache_get("gold_macro", 90.0)
    if cached is not None:
        return cached

    tickers = {"gold_usd": "GC=F", "usdinr": "INR=X", "silver": "SI=F", "dxy": "DX-Y.NYB", "us10y": "^TNX"}
    results: dict[str, dict[str, float]] = {}

    def _get(key: str, sym: str) -> tuple[str, dict[str, float]]:
        try:
            h = _clean_ohlcv(yf.Ticker(sym).history(period="1mo", interval="1d"))
            if not h.empty:
                curr = float(h["Close"].iloc[-1])
                prev = float(h["Close"].iloc[-2]) if len(h) > 1 else curr
                chg = (curr - prev) / prev * 100.0 if prev else 0.0
                return key, {"price": round(curr, 2), "change_pct": round(chg, 2)}
        except Exception:
            pass
        return key, {"price": 0.0, "change_pct": 0.0}

    with ThreadPoolExecutor(max_workers=5) as ex:
        for f in [ex.submit(_get, k, v) for k, v in tickers.items()]:
            k, val = f.result()
            results[k] = val

    gold_usd = results["gold_usd"]["price"]
    usdinr = results["usdinr"]["price"] or 84.5
    silver = results["silver"]["price"] or 30.0
    dxy_chg = results["dxy"]["change_pct"]
    us10y = results["us10y"]["price"]

    spot_inr_10g = round((gold_usd * usdinr / 31.1034768) * 10.0, 0) if gold_usd > 0 else 0.0
    # Approximate landed MCX / Indian retail reference (+~6% customs duty + 3% GST proxy noted clearly)
    mcx_est_10g = round(spot_inr_10g * 1.06, 0) if spot_inr_10g > 0 else 0.0
    gold_silver_ratio = round(gold_usd / silver, 1) if silver > 0 else 0.0

    macro_bias = "Bullish" if (dxy_chg <= 0 or results["usdinr"]["change_pct"] > 0) else "Mixed / Dollar Headwind"
    data = {
        "comex_gold_usd_oz": gold_usd,
        "comex_change_pct": results["gold_usd"]["change_pct"],
        "usd_inr": usdinr,
        "usd_inr_change_pct": results["usdinr"]["change_pct"],
        "spot_inr_per_10g": spot_inr_10g,
        "mcx_est_inr_per_10g": mcx_est_10g,
        "silver_usd_oz": silver,
        "gold_silver_ratio": gold_silver_ratio,
        "dxy": results["dxy"]["price"],
        "dxy_change_pct": dxy_chg,
        "us10y_yield": us10y,
        "macro_bias": macro_bias,
    }
    return _cache_set("gold_macro", data)


def fetch_market_pulse() -> list[dict[str, Any]]:
    """Fetch top index benchmarks (NIFTY 50, SENSEX, India VIX, Gold)."""
    cached = _cache_get("market_pulse", 60.0)
    if cached is not None:
        return cached

    items = INDICES_UNIVERSE + [
        {"symbol": "GC=F", "name": "COMEX Gold ($/oz)", "sector": "Commodity"},
        {"symbol": "GOLDBEES.NS", "name": "Gold BeES (NSE)", "sector": "Gold ETF"},
        {"symbol": "INR=X", "name": "USD / INR", "sector": "Forex"},
    ]

    def _one(item: dict[str, str]) -> dict[str, Any]:
        try:
            h = _clean_ohlcv(yf.Ticker(item["symbol"]).history(period="5d", interval="1d"))
            if not h.empty:
                p = float(h["Close"].iloc[-1])
                prev = float(h["Close"].iloc[-2]) if len(h) > 1 else p
                chg = (p - prev) / prev * 100.0 if prev else 0.0
                return {**item, "price": round(p, 2), "change_pct": round(chg, 2)}
        except Exception:
            pass
        return {**item, "price": 0.0, "change_pct": 0.0}

    with ThreadPoolExecutor(max_workers=6) as ex:
        out = list(ex.map(_one, items))
    return _cache_set("market_pulse", out)


def search_tickers(query: str) -> list[dict[str, str]]:
    """Search local Indian/Gold watchlist + Yahoo Finance live autocomplete."""
    q = query.strip()
    if not q:
        return (GOLD_INSTRUMENTS + INDIAN_STOCK_UNIVERSE)[:15]

    ql = q.lower()
    matches: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in GOLD_INSTRUMENTS + INDIAN_STOCK_UNIVERSE + INDICES_UNIVERSE:
        if ql in item["symbol"].lower() or ql in item["name"].lower() or ql in item["sector"].lower():
            matches.append({"symbol": item["symbol"], "name": item["name"], "exchange": item["sector"]})
            seen.add(item["symbol"])

    # Query Yahoo Finance search endpoint for any stock globally or in NSE/BSE
    try:
        with httpx.Client(timeout=4.0, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = client.get(
                "https://query2.finance.yahoo.com/v1/finance/search",
                params={"q": q, "quotesCount": 8, "newsCount": 0},
            )
            if resp.status_code == 200:
                for quote in resp.json().get("quotes", []):
                    sym = quote.get("symbol")
                    if not sym or sym in seen:
                        continue
                    name = quote.get("shortname") or quote.get("longname") or sym
                    exch = quote.get("exchDisp") or quote.get("exchange") or ""
                    matches.append({"symbol": sym, "name": name, "exchange": exch})
                    seen.add(sym)
    except Exception:
        pass

    return matches[:12]
