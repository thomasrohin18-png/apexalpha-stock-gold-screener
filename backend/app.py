"""FastAPI backend serving the AI Stock & Gold Screener PWA and quantitative APIs."""

from __future__ import annotations

import base64
import io
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd
import qrcode
import qrcode.image.svg
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .analysis import analyze_custom_news, compute_valuation, fetch_news_and_sentiment
from .config import BASE_DIR, GOLD_INSTRUMENTS, INDIAN_STOCK_UNIVERSE, settings
from .market_data import (
    clear_cache,
    fetch_gold_macro_context,
    fetch_market_bundle,
    fetch_market_pulse,
    is_gold_symbol,
    search_tickers,
)
from .strategies import backtest_strategies, build_technical_summary, compute_indicators

STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="ApexAlpha AI — Indian Stock & Gold Screener",
    description="Real-time/near-realtime NSE/BSE Stock & Gold Screener with >80% Backtest Filter, Valuation, People Sentiment, and AI News Impact.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class NewsImpactRequest(BaseModel):
    symbol: str = Field(..., min_length=1)
    headline: str = Field(..., min_length=5, max_length=2000)


class SettingsUpdateRequest(BaseModel):
    gemini_api_key: str | None = None
    twelvedata_api_key: str | None = None
    gemini_model: str | None = None


def _df_to_chart_series(df: pd.DataFrame) -> dict[str, list[dict[str, Any]]]:
    """Convert OHLCV + indicator DataFrame into Lightweight Charts JSON arrays."""
    candles: list[dict[str, Any]] = []
    ema20: list[dict[str, Any]] = []
    ema50: list[dict[str, Any]] = []
    ema200: list[dict[str, Any]] = []

    seen_ts: set[int] = set()
    for idx, row in df.iterrows():
        ts = int(pd.Timestamp(idx).timestamp())
        if ts in seen_ts:
            continue
        seen_ts.add(ts)
        o, h, l, c = float(row["Open"]), float(row["High"]), float(row["Low"]), float(row["Close"])
        if any(pd.isna(v) for v in (o, h, l, c)):
            continue
        candles.append({"time": ts, "open": round(o, 2), "high": round(h, 2), "low": round(l, 2), "close": round(c, 2)})
        if pd.notna(row.get("EMA20")):
            ema20.append({"time": ts, "value": round(float(row["EMA20"]), 2)})
        if pd.notna(row.get("EMA50")):
            ema50.append({"time": ts, "value": round(float(row["EMA50"]), 2)})
        if pd.notna(row.get("EMA200")):
            ema200.append({"time": ts, "value": round(float(row["EMA200"]), 2)})

    return {"candles": candles, "ema20": ema20, "ema50": ema50, "ema200": ema200}


def _scan_one_item(item: dict[str, str]) -> dict[str, Any] | None:
    try:
        bundle = fetch_market_bundle(item["symbol"], interval="1d")
        ind_df = compute_indicators(bundle["daily_df"])
        strategies, _ = backtest_strategies(ind_df)
        tech = build_technical_summary(ind_df, strategies)
        info = bundle.get("info") or {}
        pe = info.get("trailingPE")
        return {
            "symbol": bundle["symbol"],
            "name": item.get("name") or bundle["name"],
            "sector": item.get("sector", "Equity"),
            "is_gold": is_gold_symbol(bundle["symbol"]),
            "currency_symbol": bundle["currency_symbol"],
            "price": bundle["price"],
            "change": bundle["change"],
            "change_pct": bundle["change_pct"],
            "action": tech["action"],
            "trend": tech["trend"],
            "rsi14": tech["indicators"]["rsi14"],
            "rsi2": tech["indicators"]["rsi2"],
            "supertrend": tech["indicators"]["supertrend"],
            "has_80_plus_strategy": tech["has_80_plus_strategy"],
            "verified_80_count": tech["verified_80_count"],
            "best_strategy_name": tech["best_strategy_name"],
            "best_strategy_win_rate": tech["best_strategy_win_rate"],
            "trade_plan": tech["trade_plan"],
            "pe_ratio": round(float(pe), 1) if pe else None,
            "technical_score": tech["technical_score"],
        }
    except Exception:
        return None


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "settings": settings.status()}


@app.get("/api/pulse")
def get_pulse() -> dict[str, Any]:
    return {"items": fetch_market_pulse()}


@app.get("/api/search")
def search(q: str = Query(default="", max_length=60)) -> dict[str, Any]:
    return {"results": search_tickers(q)}


@app.get("/api/screener")
def get_screener(
    category: str = Query(default="all", pattern="^(all|stocks|gold)$"),
    only_80_plus: bool = Query(default=False),
    signal: str = Query(default="ALL", pattern="^(ALL|BUY|SELL|HOLD)$"),
    refresh: bool = Query(default=False),
) -> dict[str, Any]:
    if refresh:
        clear_cache()

    universe: list[dict[str, str]] = []
    if category in ("all", "gold"):
        universe.extend(GOLD_INSTRUMENTS)
    if category in ("all", "stocks"):
        universe.extend(INDIAN_STOCK_UNIVERSE)

    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_scan_one_item, universe):
            if res is not None:
                rows.append(res)

    if only_80_plus:
        rows = [r for r in rows if r["has_80_plus_strategy"]]

    if signal == "BUY":
        rows = [r for r in rows if "BUY" in r["action"]]
    elif signal == "SELL":
        rows = [r for r in rows if "SELL" in r["action"]]
    elif signal == "HOLD":
        rows = [r for r in rows if r["action"] == "HOLD"]

    action_rank = {"STRONG BUY": 5, "BUY": 4, "STRONG SELL": 3, "SELL": 2, "HOLD": 1}
    rows.sort(
        key=lambda r: (
            action_rank.get(r["action"], 0),
            r["has_80_plus_strategy"],
            r["best_strategy_win_rate"],
            abs(r["technical_score"]),
        ),
        reverse=True,
    )
    return {"count": len(rows), "only_80_plus": only_80_plus, "items": rows}


@app.get("/api/gold")
def get_gold_dashboard() -> dict[str, Any]:
    macro = fetch_gold_macro_context()
    items: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=5) as ex:
        for res in ex.map(_scan_one_item, GOLD_INSTRUMENTS):
            if res is not None:
                items.append(res)

    # Full analysis of primary Indian Gold ETF (GOLDBEES.NS) and COMEX Gold (GC=F)
    primary_detail = get_full_analysis("GOLDBEES.NS", interval="1d")
    return {
        "macro": macro,
        "instruments": items,
        "primary_indian_gold": primary_detail,
    }


@app.get("/api/analyze/{symbol}")
def get_full_analysis(symbol: str, interval: str = Query(default="1d", pattern="^(1d|1h|15m|5m)$")) -> dict[str, Any]:
    try:
        bundle = fetch_market_bundle(symbol, interval=interval)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Market data error: {exc}") from exc

    daily_ind = compute_indicators(bundle["daily_df"])
    strategies, raw_markers = backtest_strategies(daily_ind)
    tech = build_technical_summary(daily_ind, strategies)
    valuation = compute_valuation(bundle, tech)
    sentiment = fetch_news_and_sentiment(bundle, tech)

    chart_df = compute_indicators(bundle["chart_df"])
    chart_series = _df_to_chart_series(chart_df)

    # Map historical backtest markers onto daily chart timestamps
    chart_markers: list[dict[str, Any]] = []
    if interval == "1d" and not chart_df.empty:
        daily_len = len(daily_ind)
        chart_len = len(chart_df)
        offset = daily_len - chart_len
        for m in raw_markers:
            c_idx = m["idx"] - offset
            if 0 <= c_idx < chart_len:
                ts = int(pd.Timestamp(chart_df.index[c_idx]).timestamp())
                is_buy = m["side"] == "BUY"
                chart_markers.append(
                    {
                        "time": ts,
                        "position": "belowBar" if is_buy else "aboveBar",
                        "color": "#10b981" if is_buy else "#ef4444",
                        "shape": "arrowUp" if is_buy else "arrowDown",
                        "text": m["side"],
                    }
                )
        chart_markers.sort(key=lambda x: x["time"])

    return {
        "symbol": bundle["symbol"],
        "name": bundle["name"],
        "is_gold": is_gold_symbol(bundle["symbol"]),
        "currency": bundle["currency"],
        "currency_symbol": bundle["currency_symbol"],
        "price": bundle["price"],
        "prev_close": bundle["prev_close"],
        "change": bundle["change"],
        "change_pct": bundle["change_pct"],
        "high_52w": bundle["high_52w"],
        "low_52w": bundle["low_52w"],
        "feed_source": bundle["feed_source"],
        "market_status": bundle["market_status"],
        "technical": tech,
        "strategies": strategies,
        "valuation": valuation,
        "sentiment": sentiment,
        "chart": {**chart_series, "markers": chart_markers, "interval": interval},
    }


@app.post("/api/analyze-news")
def post_analyze_news(req: NewsImpactRequest) -> dict[str, Any]:
    try:
        bundle = fetch_market_bundle(req.symbol, interval="1d")
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    daily_ind = compute_indicators(bundle["daily_df"])
    strategies, _ = backtest_strategies(daily_ind)
    tech = build_technical_summary(daily_ind, strategies)
    valuation = compute_valuation(bundle, tech)
    return analyze_custom_news(req.symbol, req.headline, bundle, tech, valuation)


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return settings.status()


@app.post("/api/settings")
def update_settings(req: SettingsUpdateRequest) -> dict[str, Any]:
    if req.gemini_api_key is not None:
        settings.gemini_api_key = req.gemini_api_key.strip()
    if req.twelvedata_api_key is not None:
        settings.twelvedata_api_key = req.twelvedata_api_key.strip()
    if req.gemini_model:
        settings.gemini_model = req.gemini_model.strip()
    clear_cache()
    return {"ok": True, "settings": settings.status()}


def _detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


@app.get("/api/network-info")
def network_info(request: Request) -> dict[str, Any]:
    port = request.url.port or 8000
    lan_ip = _detect_lan_ip()
    host_header = request.headers.get("host", f"localhost:{port}")
    is_cloud = not any(h in host_header for h in ("localhost", "127.0.0.1", lan_ip))
    phone_url = f"{request.url.scheme}://{host_header}" if is_cloud else f"http://{lan_ip}:{port}"

    qr = qrcode.QRCode(box_size=6, border=2)
    qr.add_data(phone_url)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    svg_text = buf.getvalue().decode("utf-8").replace(
        "<svg ",
        '<svg style="background:#ffffff;padding:10px;border-radius:12px;" ',
        1,
    )
    qr_b64 = base64.b64encode(svg_text.encode("utf-8")).decode("ascii")

    return {
        "local_url": f"http://localhost:{port}",
        "phone_url": phone_url,
        "lan_ip": lan_ip,
        "is_cloud": is_cloud,
        "qr_data_uri": f"data:image/svg+xml;base64,{qr_b64}",
    }


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/manifest.json")
def serve_manifest() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/sw.js")
def serve_sw() -> FileResponse:
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
