"""Technical indicator computation and historical strategy backtesting engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import numpy as np
import pandas as pd


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if np.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _wilder_rsi(close: pd.Series, period: int) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def _compute_supertrend(
    high: pd.Series, low: pd.Series, close: pd.Series, atr: pd.Series, multiplier: float = 3.0
) -> tuple[pd.Series, pd.Series]:
    hl2 = (high + low) / 2.0
    upper_basic = hl2 + multiplier * atr
    lower_basic = hl2 - multiplier * atr

    n = len(close)
    final_upper = upper_basic.to_numpy(dtype=float).copy()
    final_lower = lower_basic.to_numpy(dtype=float).copy()
    c_arr = close.to_numpy(dtype=float)
    direction = np.ones(n, dtype=int)  # 1 = bullish, -1 = bearish
    st_line = np.zeros(n, dtype=float)

    for i in range(1, n):
        if np.isnan(final_upper[i]) or np.isnan(final_lower[i]):
            direction[i] = direction[i - 1]
            st_line[i] = st_line[i - 1]
            continue

        if final_upper[i] < final_upper[i - 1] or c_arr[i - 1] > final_upper[i - 1]:
            pass
        else:
            final_upper[i] = final_upper[i - 1]

        if final_lower[i] > final_lower[i - 1] or c_arr[i - 1] < final_lower[i - 1]:
            pass
        else:
            final_lower[i] = final_lower[i - 1]

        prev_dir = direction[i - 1]
        if prev_dir == 1:
            if c_arr[i] < final_lower[i]:
                direction[i] = -1
                st_line[i] = final_upper[i]
            else:
                direction[i] = 1
                st_line[i] = final_lower[i]
        else:
            if c_arr[i] > final_upper[i]:
                direction[i] = 1
                st_line[i] = final_lower[i]
            else:
                direction[i] = -1
                st_line[i] = final_upper[i]

    return pd.Series(direction, index=close.index), pd.Series(st_line, index=close.index)


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Compute core technical indicators on an OHLCV DataFrame."""
    data = df.copy()
    close = data["Close"].astype(float)
    high = data["High"].astype(float)
    low = data["Low"].astype(float)
    vol = data["Volume"].astype(float) if "Volume" in data.columns else pd.Series(0.0, index=data.index)

    data["SMA5"] = close.rolling(5, min_periods=1).mean()
    data["SMA20"] = close.rolling(20, min_periods=1).mean()
    data["EMA9"] = close.ewm(span=9, adjust=False).mean()
    data["EMA20"] = close.ewm(span=20, adjust=False).mean()
    data["EMA50"] = close.ewm(span=50, adjust=False).mean()
    data["EMA200"] = close.ewm(span=200, adjust=False).mean()

    data["RSI14"] = _wilder_rsi(close, 14)
    data["RSI2"] = _wilder_rsi(close, 2)

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    data["MACD"] = ema12 - ema26
    data["MACD_Signal"] = data["MACD"].ewm(span=9, adjust=False).mean()
    data["MACD_Hist"] = data["MACD"] - data["MACD_Signal"]

    std20 = close.rolling(20, min_periods=1).std().fillna(0.0)
    data["BB_Upper"] = data["SMA20"] + 2.0 * std20
    data["BB_Lower"] = data["SMA20"] - 2.0 * std20
    bb_width = (data["BB_Upper"] - data["BB_Lower"]).replace(0.0, np.nan)
    data["BB_PctB"] = ((close - data["BB_Lower"]) / bb_width).fillna(0.5)

    prev_close = close.shift(1).fillna(close)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    data["ATR14"] = tr.ewm(alpha=1.0 / 14.0, adjust=False, min_periods=1).mean()

    # ADX(14)
    up_move = high.diff().fillna(0.0)
    down_move = (-low.diff()).fillna(0.0)
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    atr_safe = data["ATR14"].replace(0.0, np.nan)
    plus_di = 100.0 * pd.Series(plus_dm, index=data.index).ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr_safe
    minus_di = 100.0 * pd.Series(minus_dm, index=data.index).ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr_safe
    di_sum = (plus_di + minus_di).replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / di_sum
    data["ADX14"] = dx.ewm(alpha=1.0 / 14.0, adjust=False).mean().fillna(20.0)
    data["Plus_DI"] = plus_di.fillna(20.0)
    data["Minus_DI"] = minus_di.fillna(20.0)

    # Stochastic 14,3
    low14 = low.rolling(14, min_periods=1).min()
    high14 = high.rolling(14, min_periods=1).max()
    denom = (high14 - low14).replace(0.0, np.nan)
    data["Stoch_K"] = (100.0 * (close - low14) / denom).fillna(50.0)
    data["Stoch_D"] = data["Stoch_K"].rolling(3, min_periods=1).mean()

    # SuperTrend(10, 3)
    atr10 = tr.ewm(alpha=1.0 / 10.0, adjust=False, min_periods=1).mean()
    st_dir, st_val = _compute_supertrend(high, low, close, atr10, 3.0)
    data["SuperTrend_Dir"] = st_dir
    data["SuperTrend"] = st_val

    vol_sma20 = vol.rolling(20, min_periods=1).mean().replace(0.0, np.nan)
    data["Vol_Ratio"] = (vol / vol_sma20).fillna(1.0)
    return data


@dataclass
class TradeResult:
    entry_idx: int
    exit_idx: int
    side: str
    return_pct: float


def _summarize_trades(
    trades: list[TradeResult],
    name: str,
    side: str,
    description: str,
    current_signal: str,
    trigger_reason: str,
) -> dict[str, Any]:
    total = len(trades)
    if total == 0:
        return {
            "name": name,
            "side": side,
            "description": description,
            "win_rate": 0.0,
            "total_trades": 0,
            "wins": 0,
            "losses": 0,
            "avg_return_pct": 0.0,
            "profit_factor": 0.0,
            "max_drawdown_pct": 0.0,
            "meets_80_threshold": False,
            "current_signal": current_signal,
            "trigger_reason": trigger_reason,
        }

    returns = np.array([t.return_pct for t in trades], dtype=float)
    wins = int(np.sum(returns > 0))
    losses = total - wins
    win_rate = round(float(wins / total * 100.0), 1)
    avg_ret = round(float(np.mean(returns)), 2)

    gross_profit = float(np.sum(returns[returns > 0]))
    gross_loss = float(abs(np.sum(returns[returns < 0])))
    if gross_loss > 0:
        profit_factor = round(gross_profit / gross_loss, 2)
    else:
        profit_factor = round(gross_profit if gross_profit > 0 else 1.0, 2)

    equity = np.cumprod(1.0 + returns / 100.0)
    peaks = np.maximum.accumulate(equity)
    drawdowns = (equity - peaks) / peaks * 100.0
    max_dd = round(float(abs(np.min(drawdowns))), 2)

    return {
        "name": name,
        "side": side,
        "description": description,
        "win_rate": win_rate,
        "total_trades": total,
        "wins": wins,
        "losses": losses,
        "avg_return_pct": avg_ret,
        "profit_factor": profit_factor,
        "max_drawdown_pct": max_dd,
        "meets_80_threshold": bool(win_rate >= 80.0 and total >= 5),
        "current_signal": current_signal,
        "trigger_reason": trigger_reason,
    }


def backtest_strategies(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Run 5 quantitative strategies on historical bars and evaluate today's signals."""
    n = len(df)
    if n < 60:
        return [], []

    close = df["Close"].to_numpy(dtype=float)
    high = df["High"].to_numpy(dtype=float)
    low = df["Low"].to_numpy(dtype=float)
    sma5 = df["SMA5"].to_numpy(dtype=float)
    sma20 = df["SMA20"].to_numpy(dtype=float)
    ema20 = df["EMA20"].to_numpy(dtype=float)
    ema50 = df["EMA50"].to_numpy(dtype=float)
    ema200 = df["EMA200"].to_numpy(dtype=float)
    rsi2 = df["RSI2"].to_numpy(dtype=float)
    rsi14 = df["RSI14"].to_numpy(dtype=float)
    pct_b = df["BB_PctB"].to_numpy(dtype=float)
    st_dir = df["SuperTrend_Dir"].to_numpy(dtype=int)
    atr = df["ATR14"].to_numpy(dtype=float)
    macd_hist = df["MACD_Hist"].to_numpy(dtype=float)
    adx = df["ADX14"].to_numpy(dtype=float)

    start = min(200, max(30, n // 4))
    markers: list[dict[str, Any]] = []

    # 1. Connors RSI-2 Uptrend Pullback (High win-rate mean reversion)
    t1: list[TradeResult] = []
    i = start
    while i < n - 1:
        if close[i] > ema200[i] and rsi2[i] < 15.0:
            entry = close[i]
            exit_idx = min(i + 10, n - 1)
            for j in range(i + 1, min(i + 11, n)):
                ret_j = (close[j] - entry) / entry * 100.0
                if close[j] > sma5[j] or rsi2[j] > 72.0 or ret_j <= -4.5:
                    exit_idx = j
                    break
            ret = (close[exit_idx] - entry) / entry * 100.0 - 0.1  # 0.1% slippage/brokerage
            t1.append(TradeResult(i, exit_idx, "BUY", ret))
            markers.append({"idx": i, "side": "BUY", "strategy": "Connors RSI-2"})
            i = exit_idx + 1
        else:
            i += 1

    sig1 = "BUY" if (close[-1] > ema200[-1] and rsi2[-1] < 18.0) else ("EXIT/TAKE PROFIT" if rsi2[-1] > 80.0 else "HOLD")
    reason1 = (
        f"Price ({close[-1]:.2f}) > 200 EMA ({ema200[-1]:.2f}) & RSI(2)={rsi2[-1]:.1f}"
        if sig1 == "BUY"
        else f"RSI(2) at {rsi2[-1]:.1f}; entry triggers when RSI(2) < 18 in uptrend"
    )
    s1 = _summarize_trades(
        t1,
        "Connors RSI-2 Uptrend Pullback",
        "LONG",
        "Buys sharp 2-day oversold dips (RSI-2 < 15) above 200-EMA; exits on rebound above 5-SMA.",
        sig1,
        reason1,
    )

    # 2. Bollinger Lower-Band + RSI Snapback
    t2: list[TradeResult] = []
    i = start
    while i < n - 1:
        if pct_b[i] < 0.08 and rsi14[i] < 40.0 and close[i] > ema200[i] * 0.93:
            entry = close[i]
            exit_idx = min(i + 14, n - 1)
            for j in range(i + 1, min(i + 15, n)):
                ret_j = (close[j] - entry) / entry * 100.0
                if close[j] >= sma20[j] or ret_j >= 4.5 or ret_j <= -4.5:
                    exit_idx = j
                    break
            ret = (close[exit_idx] - entry) / entry * 100.0 - 0.1
            t2.append(TradeResult(i, exit_idx, "BUY", ret))
            i = exit_idx + 1
        else:
            i += 1

    sig2 = "BUY" if (pct_b[-1] < 0.12 and rsi14[-1] < 42.0 and close[-1] > ema200[-1] * 0.92) else "HOLD"
    reason2 = (
        f"Near Lower Bollinger (%B={pct_b[-1]:.2f}) & RSI(14)={rsi14[-1]:.1f}"
        if sig2 == "BUY"
        else f"Bollinger %B={pct_b[-1]:.2f}, RSI(14)={rsi14[-1]:.1f}; buy zone %B < 0.12"
    )
    s2 = _summarize_trades(
        t2,
        "Bollinger Band Snapback",
        "LONG",
        "Buys statistical lower-band exhaustion (%B < 0.08, RSI < 40) and takes profit at 20-SMA mean.",
        sig2,
        reason2,
    )

    # 3. SuperTrend + EMA(20) Trend Pullback
    t3: list[TradeResult] = []
    i = start
    while i < n - 1:
        near_ema20 = abs(close[i] - ema20[i]) / max(close[i], 1e-6) < 0.015 or (low[i] <= ema20[i] <= high[i])
        if st_dir[i] == 1 and ema20[i] > ema50[i] and near_ema20 and close[i] >= ema20[i] * 0.99:
            entry = close[i]
            tp = entry + 2.0 * atr[i]
            sl = entry - 1.5 * atr[i]
            exit_idx = min(i + 15, n - 1)
            for j in range(i + 1, min(i + 16, n)):
                if high[j] >= tp:
                    exit_idx = j
                    ret = (tp - entry) / entry * 100.0 - 0.1
                    break
                if low[j] <= sl or st_dir[j] == -1:
                    exit_idx = j
                    ret = (min(close[j], sl) - entry) / entry * 100.0 - 0.1
                    break
            else:
                ret = (close[exit_idx] - entry) / entry * 100.0 - 0.1
            t3.append(TradeResult(i, exit_idx, "BUY", ret))
            i = exit_idx + 1
        else:
            i += 1

    near_now = abs(close[-1] - ema20[-1]) / max(close[-1], 1e-6) < 0.02
    sig3 = "BUY" if (st_dir[-1] == 1 and ema20[-1] > ema50[-1] and near_now) else ("SELL" if st_dir[-1] == -1 else "HOLD")
    reason3 = (
        f"SuperTrend Bullish + EMA20 > EMA50 pullback test"
        if sig3 == "BUY"
        else ("SuperTrend turned Bearish" if sig3 == "SELL" else f"SuperTrend {'Bullish' if st_dir[-1]==1 else 'Bearish'}, awaiting EMA20 pullback")
    )
    s3 = _summarize_trades(
        t3,
        "SuperTrend + EMA20 Pullback",
        "LONG",
        "Buys pullbacks to 20-EMA inside confirmed SuperTrend & 20/50 EMA uptrends (2x ATR target).",
        sig3,
        reason3,
    )

    # 4. Golden Trend RSI-14 Dip + MACD Turn
    t4: list[TradeResult] = []
    i = start
    while i < n - 1:
        if ema50[i] > ema200[i] and rsi14[i] < 48.0 and macd_hist[i] > macd_hist[i - 1] and adx[i] >= 16.0:
            entry = close[i]
            exit_idx = min(i + 18, n - 1)
            for j in range(i + 1, min(i + 19, n)):
                ret_j = (close[j] - entry) / entry * 100.0
                if rsi14[j] > 60.0 or ret_j >= 4.0 or ret_j <= -4.5:
                    exit_idx = j
                    break
            ret = (close[exit_idx] - entry) / entry * 100.0 - 0.1
            t4.append(TradeResult(i, exit_idx, "BUY", ret))
            i = exit_idx + 1
        else:
            i += 1

    sig4 = (
        "BUY"
        if (ema50[-1] > ema200[-1] and rsi14[-1] < 50.0 and macd_hist[-1] > macd_hist[-2])
        else "HOLD"
    )
    reason4 = (
        f"Golden Cross (50>200 EMA), RSI(14)={rsi14[-1]:.1f} & MACD momentum curling up"
        if sig4 == "BUY"
        else f"EMA50 {'>' if ema50[-1]>ema200[-1] else '<'} EMA200, RSI(14)={rsi14[-1]:.1f}"
    )
    s4 = _summarize_trades(
        t4,
        "Golden Cross Momentum Dip",
        "LONG",
        "Buys shallow RSI dips when 50-EMA > 200-EMA and MACD histogram turns positive.",
        sig4,
        reason4,
    )

    # 5. Overbought / Bearish Distribution Sell Signal
    t5: list[TradeResult] = []
    i = start
    while i < n - 1:
        overbought_bear = (close[i] < ema200[i] and rsi2[i] > 88.0) or (
            st_dir[i] == -1 and st_dir[i - 1] == 1 and rsi14[i] < 48.0
        )
        if overbought_bear:
            entry = close[i]
            exit_idx = min(i + 10, n - 1)
            for j in range(i + 1, min(i + 11, n)):
                short_ret = (entry - close[j]) / entry * 100.0
                if short_ret >= 3.5 or short_ret <= -4.5 or rsi2[j] < 20.0:
                    exit_idx = j
                    break
            ret = (entry - close[exit_idx]) / entry * 100.0 - 0.1
            t5.append(TradeResult(i, exit_idx, "SELL", ret))
            markers.append({"idx": i, "side": "SELL", "strategy": "Distribution / Breakdown"})
            i = exit_idx + 1
        else:
            i += 1

    sell_now = (close[-1] < ema200[-1] and rsi2[-1] > 85.0) or (
        st_dir[-1] == -1 and pct_b[-1] < 0.25 and macd_hist[-1] < 0
    ) or (pct_b[-1] > 1.02 and rsi14[-1] > 74.0)
    sig5 = "SELL" if sell_now else "HOLD"
    reason5 = (
        f"Bearish pressure / overbought exhaustion (RSI14={rsi14[-1]:.1f}, RSI2={rsi2[-1]:.1f}, %B={pct_b[-1]:.2f})"
        if sig5 == "SELL"
        else f"No active breakdown or extreme overbought sell trigger (RSI14={rsi14[-1]:.1f})"
    )
    s5 = _summarize_trades(
        t5,
        "Overbought / Breakdown Exit",
        "SHORT/EXIT",
        "Signals Sell/Exit on rallies into 200-EMA resistance (RSI-2 > 88) or SuperTrend bearish breakdowns.",
        sig5,
        reason5,
    )

    strategies = [s1, s2, s3, s4, s5]
    # Sort by meets_80_threshold desc, then win_rate desc
    strategies.sort(key=lambda x: (x["meets_80_threshold"], x["win_rate"], x["total_trades"]), reverse=True)
    return strategies, markers[-20:]


def build_technical_summary(df: pd.DataFrame, strategies: list[dict[str, Any]]) -> dict[str, Any]:
    """Build current technical levels, Pivot S/R, and composite Buy/Sell action."""
    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else last

    price = _safe_float(last["Close"])
    prev_close = _safe_float(prev["Close"], price)
    atr = max(_safe_float(last["ATR14"], price * 0.015), price * 0.005)
    ema20 = _safe_float(last["EMA20"], price)
    ema50 = _safe_float(last["EMA50"], price)
    ema200 = _safe_float(last["EMA200"], price)
    rsi14 = _safe_float(last["RSI14"], 50.0)
    rsi2 = _safe_float(last["RSI2"], 50.0)
    macd = _safe_float(last["MACD"], 0.0)
    macd_sig = _safe_float(last["MACD_Signal"], 0.0)
    macd_hist = _safe_float(last["MACD_Hist"], 0.0)
    bb_upper = _safe_float(last["BB_Upper"], price * 1.04)
    bb_lower = _safe_float(last["BB_Lower"], price * 0.96)
    pct_b = _safe_float(last["BB_PctB"], 0.5)
    adx = _safe_float(last["ADX14"], 20.0)
    st_dir = int(last["SuperTrend_Dir"])
    st_val = _safe_float(last["SuperTrend"], price * 0.97)
    vol_ratio = _safe_float(last["Vol_Ratio"], 1.0)

    # Classic Pivot Points from previous bar
    p_high = _safe_float(prev["High"], price)
    p_low = _safe_float(prev["Low"], price)
    pivot = (p_high + p_low + prev_close) / 3.0
    r1 = 2.0 * pivot - p_low
    s1 = 2.0 * pivot - p_high
    r2 = pivot + (p_high - p_low)
    s2 = pivot - (p_high - p_low)

    # Multi-factor technical score (-100 to +100)
    score = 0.0
    score += 18.0 if price > ema200 else -18.0
    score += 12.0 if price > ema50 else -12.0
    score += 10.0 if price > ema20 else -10.0
    score += 15.0 if st_dir == 1 else -15.0
    score += 10.0 if macd > macd_sig else -10.0
    if rsi14 < 32:
        score += 12.0  # oversold bounce potential
    elif rsi14 > 75:
        score -= 14.0  # overbought risk
    elif 45 <= rsi14 <= 65:
        score += 8.0

    verified_80 = [s for s in strategies if s["meets_80_threshold"]]
    active_buys = [s for s in strategies if s["current_signal"] == "BUY"]
    active_sells = [s for s in strategies if s["current_signal"] in ("SELL", "EXIT/TAKE PROFIT")]

    verified_buy_80 = [s for s in verified_80 if s["current_signal"] == "BUY"]
    verified_sell_80 = [s for s in verified_80 if s["current_signal"] in ("SELL", "EXIT/TAKE PROFIT")]

    if verified_buy_80:
        action = "STRONG BUY" if len(verified_buy_80) >= 2 or score >= 30 else "BUY"
    elif verified_sell_80:
        action = "STRONG SELL" if len(verified_sell_80) >= 2 or score <= -30 else "SELL"
    elif len(active_buys) >= 2 and score >= 15:
        action = "BUY"
    elif len(active_sells) >= 1 and score <= -15:
        action = "SELL"
    elif score >= 45 and rsi14 < 68:
        action = "BUY"
    elif score <= -45:
        action = "SELL"
    else:
        action = "HOLD"

    if action in ("STRONG BUY", "BUY"):
        entry_low = round(min(price, max(s1, price - 0.5 * atr)), 2)
        entry_high = round(price * 1.003, 2)
        stop_loss = round(max(0.01, min(s1 - 0.5 * atr, price - 1.8 * atr)), 2)
        target_1 = round(max(r1, price + 2.0 * atr), 2)
        target_2 = round(max(r2, price + 3.5 * atr), 2)
        risk = max(price - stop_loss, 1e-4)
        reward = max(target_1 - price, 0.0)
    elif action in ("STRONG SELL", "SELL"):
        entry_low = round(price * 0.997, 2)
        entry_high = round(max(price, min(r1, price + 0.5 * atr)), 2)
        stop_loss = round(max(r1 + 0.5 * atr, price + 1.8 * atr), 2)
        target_1 = round(max(0.01, min(s1, price - 2.0 * atr)), 2)
        target_2 = round(max(0.01, min(s2, price - 3.5 * atr)), 2)
        risk = max(stop_loss - price, 1e-4)
        reward = max(price - target_1, 0.0)
    else:
        entry_low = round(max(0.01, s1), 2)
        entry_high = round(price, 2)
        stop_loss = round(max(0.01, s2), 2)
        target_1 = round(r1, 2)
        target_2 = round(r2, 2)
        risk = max(price - stop_loss, 1e-4)
        reward = max(target_1 - price, 0.0)

    rr = round(reward / risk, 2) if risk > 0 else 1.0
    if action in ("STRONG BUY", "BUY"):
        matching = [s for s in strategies if s["side"] == "LONG" and s["current_signal"] == "BUY"]
        if not matching:
            matching = [s for s in strategies if s["side"] == "LONG"]
        best_strat = matching[0] if matching else (strategies[0] if strategies else None)
    elif action in ("STRONG SELL", "SELL"):
        matching = [s for s in strategies if s["current_signal"] in ("SELL", "EXIT/TAKE PROFIT")]
        best_strat = matching[0] if matching else (strategies[0] if strategies else None)
    else:
        best_strat = strategies[0] if strategies else None

    return {
        "action": action,
        "technical_score": round(float(max(-100.0, min(100.0, score))), 1),
        "trend": "Bullish" if (price > ema50 and st_dir == 1) else ("Bearish" if (price < ema50 and st_dir == -1) else "Sideways / Mixed"),
        "has_80_plus_strategy": len(verified_80) > 0,
        "verified_80_count": len(verified_80),
        "best_strategy_name": best_strat["name"] if best_strat else "N/A",
        "best_strategy_win_rate": best_strat["win_rate"] if best_strat else 0.0,
        "trade_plan": {
            "entry_zone": f"{entry_low:,.2f} - {entry_high:,.2f}",
            "target_1": target_1,
            "target_2": target_2,
            "stop_loss": stop_loss,
            "risk_reward": f"1 : {rr}",
        },
        "indicators": {
            "rsi14": round(rsi14, 1),
            "rsi2": round(rsi2, 1),
            "macd": round(macd, 3),
            "macd_signal": round(macd_sig, 3),
            "macd_hist": round(macd_hist, 3),
            "ema20": round(ema20, 2),
            "ema50": round(ema50, 2),
            "ema200": round(ema200, 2),
            "bb_upper": round(bb_upper, 2),
            "bb_lower": round(bb_lower, 2),
            "bb_pct_b": round(pct_b, 2),
            "atr14": round(atr, 2),
            "adx14": round(adx, 1),
            "supertrend": "Bullish" if st_dir == 1 else "Bearish",
            "supertrend_level": round(st_val, 2),
            "vol_ratio": round(vol_ratio, 2),
            "pivot": round(pivot, 2),
            "support_1": round(s1, 2),
            "support_2": round(s2, 2),
            "resistance_1": round(r1, 2),
            "resistance_2": round(r2, 2),
        },
    }
