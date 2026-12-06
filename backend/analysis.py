"""Stock & Gold Valuation, People Sentiment, Live News, and AI Price-Impact Engine."""

from __future__ import annotations

import json
import math
import re
from typing import Any
from urllib.parse import quote_plus

import feedparser
import yfinance as yf
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from .config import settings
from .market_data import fetch_gold_macro_context, is_gold_symbol

_ANALYZER = SentimentIntensityAnalyzer()
_ANALYZER.lexicon.update(
    {
        "surge": 2.4,
        "surges": 2.4,
        "rally": 2.2,
        "rallies": 2.2,
        "breakout": 2.3,
        "upgrade": 2.5,
        "upgraded": 2.5,
        "outperform": 2.1,
        "buyback": 2.2,
        "dividend": 1.6,
        "beat": 2.0,
        "beats": 2.0,
        "order win": 2.6,
        "record profit": 2.8,
        "rate cut": 2.2,
        "safe haven": 1.8,
        "central bank buying": 2.4,
        "bullish": 2.5,
        "accumulate": 1.8,
        "downgrade": -2.6,
        "downgraded": -2.6,
        "underperform": -2.1,
        "miss": -2.0,
        "misses": -2.0,
        "slump": -2.4,
        "plunge": -2.8,
        "crash": -3.1,
        "bearish": -2.5,
        "fraud": -3.5,
        "penalty": -2.2,
        "sebi": -0.6,
        "rate hike": -2.0,
        "import duty hike": -1.6,
        "dilution": -1.8,
        "layoff": -1.4,
        "default": -3.0,
        "loss": -1.9,
        "debt": -0.8,
    }
)


def _num(val: Any) -> float | None:
    try:
        if val is None:
            return None
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _fmt_mcap(mcap: float | None, currency: str) -> str:
    if not mcap or mcap <= 0:
        return "N/A"
    if currency == "INR":
        crore = mcap / 1e7
        if crore >= 100000:
            return f"₹{crore / 100000:.2f} Lakh Cr"
        return f"₹{crore:,.0f} Cr"
    if mcap >= 1e12:
        return f"${mcap / 1e12:.2f}T"
    if mcap >= 1e9:
        return f"${mcap / 1e9:.2f}B"
    return f"${mcap / 1e6:,.0f}M"


def compute_valuation(bundle: dict[str, Any], tech: dict[str, Any]) -> dict[str, Any]:
    """Compute equity fundamental valuation OR Gold macro valuation."""
    sym = bundle["symbol"]
    price = float(bundle["price"])
    currency = bundle["currency"]
    csym = bundle["currency_symbol"]
    info = bundle.get("info") or {}

    if is_gold_symbol(sym):
        macro = fetch_gold_macro_context()
        h52 = float(bundle["high_52w"])
        l52 = float(bundle["low_52w"])
        pct_52w = round(((price - l52) / max(h52 - l52, 1e-6)) * 100.0, 1)
        ema200 = float(tech["indicators"]["ema200"] or price)
        dist_ema200 = round(((price - ema200) / max(ema200, 1e-6)) * 100.0, 1)

        gsr = macro["gold_silver_ratio"]
        if pct_52w < 45 and dist_ema200 < 5:
            status = "Undervalued / Accumulation Zone"
        elif pct_52w > 88 and dist_ema200 > 14:
            status = "Stretched / Overbought Zone"
        else:
            status = "Fairly Valued in Uptrend"

        notes = [
            f"52-Week Range Position: {pct_52w}% ({csym}{l52:,.2f} - {csym}{h52:,.2f})",
            f"Distance from 200-EMA Fair Trend: {dist_ema200:+.1f}%",
            f"Gold/Silver Ratio: {gsr}x ({'Gold relatively expensive vs Silver' if gsr > 82 else 'Balanced precious metals ratio'})",
            f"Estimated Spot INR/10g: ₹{macro['spot_inr_per_10g']:,.0f} (Est. Landed MCX Ref: ₹{macro['mcx_est_inr_per_10g']:,.0f} @ USD/INR ₹{macro['usd_inr']})",
        ]
        return {
            "is_gold": True,
            "valuation_status": status,
            "fair_value": round(ema200 * 1.04, 2),
            "upside_pct": round(((ema200 * 1.04 - price) / max(price, 1e-6)) * 100.0, 1),
            "summary": "Gold valuation tracks real yields, USD/INR depreciation, central bank demand, and 200-EMA trend mean.",
            "metrics": {
                "52W Position": f"{pct_52w}%",
                "Dist. vs 200-EMA": f"{dist_ema200:+.1f}%",
                "COMEX Spot": f"${macro['comex_gold_usd_oz']:,.2f}/oz",
                "Spot INR / 10g": f"₹{macro['spot_inr_per_10g']:,.0f}",
                "USD / INR": f"₹{macro['usd_inr']:.2f}",
                "Gold/Silver Ratio": f"{gsr}x",
                "US DXY Index": f"{macro['dxy']} ({macro['dxy_change_pct']:+.2f}%)",
                "US 10Y Yield": f"{macro['us10y_yield']}%",
            },
            "notes": notes,
            "macro": macro,
        }

    # Equity Valuation
    pe = _num(info.get("trailingPE"))
    fpe = _num(info.get("forwardPE"))
    peg = _num(info.get("pegRatio")) or _num(info.get("trailingPegRatio"))
    pb = _num(info.get("priceToBook"))
    ps = _num(info.get("priceToSalesTrailing12Months"))
    ev_ebitda = _num(info.get("enterpriseToEbitda"))
    roe = _num(info.get("returnOnEquity"))
    margin = _num(info.get("profitMargins"))
    de = _num(info.get("debtToEquity"))
    div_yield = _num(info.get("dividendYield"))
    eps = _num(info.get("trailingEps"))
    fwd_eps = _num(info.get("forwardEps"))
    bvps = _num(info.get("bookValue"))
    mcap = _num(info.get("marketCap"))
    target_mean = _num(info.get("targetMeanPrice"))
    target_high = _num(info.get("targetHighPrice"))
    target_low = _num(info.get("targetLowPrice"))
    rev_growth = _num(info.get("revenueGrowth"))
    earn_growth = _num(info.get("earningsGrowth"))

    # Blended Fair Value Calculation
    fv_estimates: list[float] = []
    if target_mean and target_mean > 0:
        fv_estimates.append(target_mean)
    if eps and eps > 0 and bvps and bvps > 0:
        graham = math.sqrt(22.5 * eps * bvps)
        fv_estimates.append(graham)
    if fwd_eps and fwd_eps > 0:
        fair_mult = 22.0 if (roe and roe > 0.16) else 17.0
        fv_estimates.append(fwd_eps * fair_mult)

    fair_value = round(sum(fv_estimates) / len(fv_estimates), 2) if fv_estimates else round(price, 2)
    upside_pct = round(((fair_value - price) / max(price, 1e-6)) * 100.0, 1)

    score = 0
    notes: list[str] = []
    if pe is not None:
        if pe < 18:
            score += 2
            notes.append(f"Attractive Trailing P/E of {pe:.1f}x (<18x value threshold).")
        elif pe > 42:
            score -= 2
            notes.append(f"Expensive Trailing P/E of {pe:.1f}x (>42x growth premium).")
        else:
            notes.append(f"Moderate Trailing P/E of {pe:.1f}x.")
    if fpe is not None and pe is not None and fpe < pe:
        score += 1
        notes.append(f"Forward P/E ({fpe:.1f}x) < Trailing P/E ({pe:.1f}x), indicating expected earnings growth.")
    if peg is not None:
        if 0 < peg < 1.3:
            score += 2
            notes.append(f"Favorable PEG Ratio ({peg:.2f}) indicates growth at reasonable price.")
        elif peg > 2.5:
            score -= 1
            notes.append(f"Elevated PEG Ratio ({peg:.2f}) prices in high future growth.")
    if roe is not None:
        if roe > 0.18:
            score += 1
            notes.append(f"Strong capital efficiency with ROE at {roe * 100:.1f}%.")
        elif roe < 0.08:
            score -= 1
            notes.append(f"Low ROE ({roe * 100:.1f}%) limits compounding power.")
    if de is not None and de > 120:
        score -= 1
        notes.append(f"Higher leverage with Debt/Equity at {de:.1f}%.")
    if upside_pct >= 12:
        score += 2
    elif upside_pct <= -12:
        score -= 2

    if upside_pct >= 10 or score >= 3:
        status = "Undervalued"
    elif upside_pct <= -10 or score <= -3:
        status = "Overvalued"
    else:
        status = "Fairly Valued"

    def _f(x: float | None, suf: str = "", mult: float = 1.0, dec: int = 1) -> str:
        if x is None:
            return "N/A"
        return f"{x * mult:.{dec}f}{suf}"

    return {
        "is_gold": False,
        "valuation_status": status,
        "fair_value": fair_value,
        "upside_pct": upside_pct,
        "analyst_target_mean": round(target_mean, 2) if target_mean else None,
        "analyst_target_high": round(target_high, 2) if target_high else None,
        "analyst_target_low": round(target_low, 2) if target_low else None,
        "summary": (
            f"Blended fair value estimate is {csym}{fair_value:,.2f} ({upside_pct:+.1f}% vs current price), "
            f"classifying {bundle['symbol']} as {status}."
        ),
        "metrics": {
            "Market Cap": _fmt_mcap(mcap, currency),
            "Trailing P/E": _f(pe, "x"),
            "Forward P/E": _f(fpe, "x"),
            "PEG Ratio": _f(peg, "", 1.0, 2),
            "Price / Book": _f(pb, "x", 1.0, 2),
            "EV / EBITDA": _f(ev_ebitda, "x"),
            "ROE": _f(roe, "%", 100.0),
            "Profit Margin": _f(margin, "%", 100.0),
            "Debt / Equity": _f(de, "%"),
            "Dividend Yield": _f(div_yield, "%", 100.0 if (div_yield and div_yield < 0.25) else 1.0, 2),
            "Rev. Growth (YoY)": _f(rev_growth, "%", 100.0),
            "Earnings Growth": _f(earn_growth, "%", 100.0),
        },
        "notes": notes or ["Fundamental multiples limited for this instrument; rely on technical & macro metrics."],
    }


def _classify_headline_impact(headline: str, is_gold: bool) -> dict[str, Any]:
    """Classify sentiment and expected stock/gold price impact for a news headline."""
    vs = _ANALYZER.polarity_scores(headline)
    compound = vs["compound"]
    hl = headline.lower()

    drivers: list[str] = []
    if any(w in hl for w in ("earnings", "profit", "q1", "q2", "q3", "q4", "revenue", "margin", "ebitda")):
        drivers.append("Earnings & Margins")
    if any(w in hl for w in ("order", "contract", "deal", "launch", "expansion", "capex")):
        drivers.append("Order Book & Growth")
    if any(w in hl for w in ("rbi", "fed", "rate", "inflation", "cpi", "yield", "dollar", "rupee")):
        drivers.append("Macro & Interest Rates")
    if any(w in hl for w in ("sebi", "tax", "duty", "tariff", "regulator", "ban", "probe", "fine")):
        drivers.append("Regulatory / Policy")
    if any(w in hl for w in ("upgrade", "target", "brokerage", "buy", "sell", "downgrade")):
        drivers.append("Brokerage / Institutional Flow")
    if is_gold and any(w in hl for w in ("war", "conflict", "geopolit", "safe haven", "central bank", "etf")):
        drivers.append("Safe-Haven & Central Bank Demand")
    if not drivers:
        drivers.append("Market Sentiment & Momentum")

    # Gold inverse relationship with strong dollar/rate hikes
    if is_gold and any(w in hl for w in ("rate hike", "hawkish", "dollar surges", "strong dollar")):
        compound = min(compound, -0.35)
    elif is_gold and any(w in hl for w in ("rate cut", "dovish", "geopolit", "central bank buying", "inflation")):
        compound = max(compound, 0.35)

    if compound >= 0.22:
        direction = "Positive ↑"
        label = "Bullish"
    elif compound <= -0.22:
        direction = "Negative ↓"
        label = "Bearish"
    else:
        direction = "Neutral →"
        label = "Neutral"

    abs_c = abs(compound)
    if abs_c >= 0.55 or len(drivers) >= 2:
        strength = "High"
        move = "+2.0% to +5.0%" if compound > 0 else ("-2.0% to -5.0%" if compound < 0 else "±0.5% to 1.5%")
    elif abs_c >= 0.25:
        strength = "Medium"
        move = "+0.8% to +2.2%" if compound > 0 else ("-0.8% to -2.2%" if compound < 0 else "±0.3% to 1.0%")
    else:
        strength = "Low"
        move = "±0.2% to 0.8%"

    horizon = "Short-Term (1-5 Days)" if "Earnings & Margins" in drivers or "Macro & Interest Rates" in drivers else "Intraday to Multi-Day"
    if direction == "Positive ↑":
        why = f"Positive catalyst via {', '.join(drivers)}; tends to attract momentum & institutional buying."
    elif direction == "Negative ↓":
        why = f"Risk pressure via {', '.join(drivers)}; may trigger near-term profit booking or stop-losses."
    else:
        why = f"Informational update around {', '.join(drivers)}; price reaction likely muted unless volume spikes."

    return {
        "compound": round(compound, 3),
        "sentiment": label,
        "impact_direction": direction,
        "impact_strength": strength,
        "expected_move_pct": move,
        "horizon": horizon,
        "drivers": drivers,
        "why_it_matters": why,
    }


def fetch_news_and_sentiment(bundle: dict[str, Any], tech: dict[str, Any]) -> dict[str, Any]:
    """Fetch live news from Yahoo Finance + Google News RSS and compute people/market sentiment."""
    sym = bundle["symbol"]
    name = bundle["name"]
    gold = is_gold_symbol(sym)
    headlines: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    # 1. Yahoo Finance ticker news
    try:
        yf_news = yf.Ticker(sym).news or []
        for item in yf_news[:10]:
            content = item.get("content") if isinstance(item.get("content"), dict) else item
            title = (content.get("title") or item.get("title") or "").strip()
            if not title or title.lower() in seen_titles:
                continue
            seen_titles.add(title.lower())
            pub = (
                (content.get("provider") or {}).get("displayName")
                if isinstance(content.get("provider"), dict)
                else item.get("publisher")
            ) or "Yahoo Finance"
            link = (
                (content.get("canonicalUrl") or {}).get("url")
                if isinstance(content.get("canonicalUrl"), dict)
                else item.get("link")
            ) or "#"
            pub_date = content.get("pubDate") or item.get("providerPublishTime") or ""
            impact = _classify_headline_impact(title, gold)
            headlines.append(
                {
                    "title": title,
                    "source": pub,
                    "published": str(pub_date)[:16],
                    "link": link,
                    **impact,
                }
            )
    except Exception:
        pass

    # 2. Google News RSS (India edition for NSE/Gold context)
    try:
        clean_name = re.sub(r"\b(limited|ltd|inc|corp|etf|nse)\b", "", name, flags=re.I).strip()
        q = "gold price MCX XAUUSD India" if gold else f"{clean_name} stock NSE share price"
        rss_url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        feed = feedparser.parse(rss_url)
        for entry in feed.entries[:10]:
            title = entry.get("title", "").split(" - ")[0].strip()
            if not title or title.lower() in seen_titles:
                continue
            seen_titles.add(title.lower())
            source = entry.get("source", {}).get("title") if isinstance(entry.get("source"), dict) else "Google News"
            impact = _classify_headline_impact(title, gold)
            headlines.append(
                {
                    "title": title,
                    "source": source or "Google News",
                    "published": entry.get("published", "")[:16],
                    "link": entry.get("link", "#"),
                    **impact,
                }
            )
    except Exception:
        pass

    # Sentiment aggregation
    if headlines:
        bull = sum(1 for h in headlines if h["sentiment"] == "Bullish")
        bear = sum(1 for h in headlines if h["sentiment"] == "Bearish")
        neut = len(headlines) - bull - bear
        avg_comp = sum(h["compound"] for h in headlines) / len(headlines)
        bull_pct = round(bull / len(headlines) * 100.0, 1)
        bear_pct = round(bear / len(headlines) * 100.0, 1)
        neut_pct = round(100.0 - bull_pct - bear_pct, 1)
    else:
        avg_comp = 0.0
        bull_pct, neut_pct, bear_pct = 33.3, 33.4, 33.3

    # Combine news polarity + RSI/volume retail crowd mood
    rsi14 = float(tech["indicators"]["rsi14"])
    vol_ratio = float(tech["indicators"]["vol_ratio"])
    crowd_component = (rsi14 - 50.0) / 50.0 * 0.35
    combined = max(-1.0, min(1.0, avg_comp * 0.65 + crowd_component))
    score_100 = round((combined + 1.0) * 50.0, 1)

    if score_100 >= 68:
        label = "Very Bullish"
    elif score_100 >= 56:
        label = "Bullish"
    elif score_100 >= 44:
        label = "Neutral"
    elif score_100 >= 32:
        label = "Bearish"
    else:
        label = "Very Bearish"

    info = bundle.get("info") or {}
    rec_key = (info.get("recommendationKey") or "none").replace("_", " ").title()
    rec_mean = _num(info.get("recommendationMean"))
    analyst_count = int(_num(info.get("numberOfAnalystOpinions")) or 0)
    inst_held = _num(info.get("heldPercentInstitutions"))
    insider_held = _num(info.get("heldPercentInsiders"))

    if vol_ratio >= 1.6 and rsi14 >= 60:
        crowd_mood = "High Retail & Momentum FOMO (Volume Surge)"
    elif rsi14 <= 32:
        crowd_mood = "Fear / Capitulation (Contrarian Buy Watch)"
    elif vol_ratio >= 1.4 and rsi14 < 45:
        crowd_mood = "Heavy Distribution / Selling Pressure"
    else:
        crowd_mood = "Balanced Participation"

    return {
        "sentiment_score": score_100,
        "sentiment_label": label,
        "news_count": len(headlines),
        "breakdown": {
            "bullish_pct": bull_pct,
            "neutral_pct": neut_pct,
            "bearish_pct": bear_pct,
        },
        "crowd_mood": crowd_mood,
        "analyst_consensus": {
            "rating": rec_key if rec_key != "None" else ("Macro Driven" if gold else "No Coverage"),
            "mean_score_1_to_5": round(rec_mean, 2) if rec_mean else None,
            "analyst_count": analyst_count,
            "institutional_pct": round(inst_held * 100.0, 1) if inst_held is not None else None,
            "insider_pct": round(insider_held * 100.0, 1) if insider_held is not None else None,
        },
        "news": headlines[:12],
    }


def analyze_custom_news(
    symbol: str,
    news_text: str,
    bundle: dict[str, Any],
    tech: dict[str, Any],
    valuation: dict[str, Any],
) -> dict[str, Any]:
    """Predict how a specific news item or rumor affects the stock or Gold price."""
    gold = is_gold_symbol(symbol)

    if settings.gemini_api_key:
        try:
            from google import genai

            client = genai.Client(api_key=settings.gemini_api_key)
            context_payload = {
                "symbol": bundle["symbol"],
                "name": bundle["name"],
                "current_price": bundle["price"],
                "currency": bundle["currency"],
                "technical_action": tech["action"],
                "rsi14": tech["indicators"]["rsi14"],
                "trend": tech["trend"],
                "valuation_status": valuation["valuation_status"],
                "fair_value": valuation.get("fair_value"),
                "news_or_event": news_text,
            }
            prompt = (
                "You are an institutional Indian & Global equity/commodity market analyst. "
                "Analyze how the given news/event will affect this asset's price across intraday, "
                "short-term swing, and long-term fundamental horizons. Be realistic, balanced, and cite key risks.\n\n"
                f"Context JSON:\n{json.dumps(context_payload)}"
            )
            schema = {
                "type": "object",
                "properties": {
                    "impact_direction": {"type": "string", "enum": ["Positive ↑", "Negative ↓", "Neutral / Mixed ↔"]},
                    "impact_strength": {"type": "string", "enum": ["High", "Medium", "Low"]},
                    "estimated_move_pct": {"type": "string"},
                    "intraday_outlook": {"type": "string"},
                    "swing_outlook": {"type": "string"},
                    "fundamental_impact": {"type": "string"},
                    "action_guidance": {"type": "string"},
                    "key_drivers": {"type": "array", "items": {"type": "string"}},
                    "risks_to_watch": {"type": "string"},
                },
                "required": [
                    "impact_direction",
                    "impact_strength",
                    "estimated_move_pct",
                    "intraday_outlook",
                    "swing_outlook",
                    "fundamental_impact",
                    "action_guidance",
                    "key_drivers",
                    "risks_to_watch",
                ],
            }
            interaction = client.interactions.create(
                model=settings.gemini_model,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema,
                },
            )
            parsed = json.loads(interaction.output_text)
            parsed["engine"] = f"Gemini AI ({settings.gemini_model})"
            parsed["symbol"] = bundle["symbol"]
            return parsed
        except Exception as exc:
            fallback_note = f"Gemini API fallback ({type(exc).__name__}); using built-in financial impact model."
    else:
        fallback_note = "Built-in Financial NLP Engine (Add your Gemini API Key in Settings for deep LLM reasoning)."

    base = _classify_headline_impact(news_text, gold)
    rsi14 = float(tech["indicators"]["rsi14"])
    val_status = valuation["valuation_status"]

    if base["impact_direction"] == "Positive ↑":
        if rsi14 > 72 or "Overvalued" in val_status:
            guidance = (
                f"News is positive, but {bundle['symbol']} is already extended (RSI={rsi14:.1f}, {val_status}). "
                "Avoid chasing gap-ups; wait for pullback toward 20-EMA or Pivot Support before entering."
            )
        else:
            guidance = (
                f"Positive catalyst aligns with manageable technicals (RSI={rsi14:.1f}). "
                f"Watch opening volume confirmation above Pivot {tech['indicators']['pivot']} for a Buy setup."
            )
        swing = "Likely upward drift over 3-10 sessions if institutional volume confirms."
        fund = f"Supports earnings visibility / sentiment re-rating around {', '.join(base['drivers'])}."
    elif base["impact_direction"] == "Negative ↓":
        if rsi14 < 30:
            guidance = (
                f"Negative news on an already oversold asset (RSI={rsi14:.1f}). "
                "Do not catch a falling knife immediately; wait for reversal candle above S1 support."
            )
        else:
            guidance = (
                f"Downside risk heightened. Tighten stop-losses near {tech['trade_plan']['stop_loss']} "
                "and avoid fresh long entries until price stabilizes."
            )
        swing = "Potential weakness or consolidation over 3-10 sessions as market prices in the headline."
        fund = f"Creates near-term headwind on {', '.join(base['drivers'])}."
    else:
        guidance = "Headline appears largely priced in or low-impact. Follow technical strategy levels."
        swing = "Range-bound action expected unless follow-up management commentary emerges."
        fund = "Minimal change to core fair-value thesis."

    return {
        "symbol": bundle["symbol"],
        "engine": fallback_note,
        "impact_direction": base["impact_direction"],
        "impact_strength": base["impact_strength"],
        "estimated_move_pct": base["expected_move_pct"],
        "intraday_outlook": base["why_it_matters"],
        "swing_outlook": swing,
        "fundamental_impact": fund,
        "action_guidance": guidance,
        "key_drivers": base["drivers"],
        "risks_to_watch": f"Watch {bundle['symbol']} key Support ({tech['indicators']['support_1']}) and Resistance ({tech['indicators']['resistance_1']}), plus broader Nifty/Gold macro cues.",
    }
