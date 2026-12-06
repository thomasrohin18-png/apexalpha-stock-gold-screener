const state = {
  tab: "screener",
  cat: "all",
  sig: "ALL",
  only80: false,
  selectedSymbol: "RELIANCE.NS",
  chartInterval: "1d",
  autoRefreshSec: 30,
  timerId: null,
  chartInstance: null,
};

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function signalBadge(action) {
  const a = String(action || "HOLD").toUpperCase();
  if (a.includes("BUY")) return `<span class="badge b-buy">${esc(a)}</span>`;
  if (a.includes("SELL") || a.includes("EXIT")) return `<span class="badge b-sell">${esc(a)}</span>`;
  return `<span class="badge b-hold">${esc(a)}</span>`;
}

function chgClass(val) {
  return Number(val) >= 0 ? "pos" : "neg";
}

function fmtChg(val) {
  const n = Number(val) || 0;
  return `${n >= 0 ? "+" : ""}${n.toFixed(2)}%`;
}

async function apiJson(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function switchTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".tab-btn, .mnav-btn").forEach((el) => {
    el.classList.toggle("active", el.dataset.tab === tab);
  });
  document.querySelectorAll(".tab-panel").forEach((el) => {
    el.style.display = el.id === `tab-${tab}` ? "block" : "none";
  });
  if (tab === "gold") loadGold();
  if (tab === "analyze") loadAnalysis(state.selectedSymbol, state.chartInterval);
}

function openModal(id) {
  document.getElementById(id).classList.add("open");
}
function closeModal(id) {
  document.getElementById(id).classList.remove("open");
}

async function loadPulse() {
  const strip = document.getElementById("pulse-strip");
  try {
    const data = await apiJson("/api/pulse");
    strip.innerHTML = data.items
      .map(
        (it) => `
      <div class="pulse-pill" onclick="openTicker('${esc(it.symbol)}')">
        <span class="muted">${esc(it.name)}</span>
        <strong>${Number(it.price).toLocaleString("en-IN")}</strong>
        <span class="${chgClass(it.change_pct)}">${fmtChg(it.change_pct)}</span>
      </div>`
      )
      .join("");
  } catch (e) {
    strip.innerHTML = `<div class="pulse-pill muted">Pulse unavailable</div>`;
  }
}

async function loadScreener(forceRefresh = false) {
  const tbody = document.getElementById("screener-tbody");
  const mob = document.getElementById("screener-mobile");
  const statusEl = document.getElementById("screener-status");
  statusEl.innerHTML = `<span class="spinner"></span> Scanning NSE/BSE stocks & Gold strategies...`;

  try {
    const url = `/api/screener?category=${state.cat}&only_80_plus=${state.only80}&signal=${state.sig}&refresh=${forceRefresh}`;
    const data = await apiJson(url);
    statusEl.textContent = `Showing ${data.count} instruments • Last updated: ${new Date().toLocaleTimeString()}${
      state.only80 ? " • Filtered to ≥80% Backtest Win Rate" : ""
    }`;

    if (!data.items.length) {
      const emptyMsg = state.only80
        ? "No tickers in this filter currently have a ≥80% historical win-rate strategy. Toggle off the ≥80% filter or switch to All Assets."
        : "No instruments matched this filter.";
      tbody.innerHTML = `<tr><td colspan="9" class="muted">${emptyMsg}</td></tr>`;
      mob.innerHTML = `<div class="card muted">${emptyMsg}</div>`;
      return;
    }

    tbody.innerHTML = data.items
      .map(
        (r) => `
      <tr class="clickable" onclick="openTicker('${esc(r.symbol)}')">
        <td>
          <strong>${esc(r.symbol)}</strong>
          ${r.is_gold ? '<span class="badge b-80">GOLD</span>' : ""}
          <div class="muted" style="font-size:0.75rem;">${esc(r.name)}</div>
        </td>
        <td><strong>${esc(r.currency_symbol)}${Number(r.price).toLocaleString("en-IN")}</strong></td>
        <td class="${chgClass(r.change_pct)}"><strong>${fmtChg(r.change_pct)}</strong></td>
        <td>${signalBadge(r.action)}</td>
        <td>
          <div>${esc(r.best_strategy_name)}</div>
          <div style="font-size:0.76rem; margin-top:2px;">
            Win Rate: <strong>${r.best_strategy_win_rate}%</strong>
            ${r.has_80_plus_strategy ? '<span class="badge b-80">≥80% VERIFIED</span>' : '<span class="muted">(&lt;80%)</span>'}
          </div>
        </td>
        <td style="font-size:0.8rem;">${esc(r.trade_plan.entry_zone)}</td>
        <td style="font-size:0.8rem;">
          <span class="pos">T: ${esc(r.trade_plan.target_1)}</span><br/>
          <span class="neg">SL: ${esc(r.trade_plan.stop_loss)}</span>
        </td>
        <td>${r.rsi14}</td>
        <td>${r.pe_ratio ? r.pe_ratio + "x" : "—"}</td>
      </tr>`
      )
      .join("");

    mob.innerHTML = data.items
      .map(
        (r) => `
      <div class="stock-mcard" onclick="openTicker('${esc(r.symbol)}')">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
          <div>
            <strong>${esc(r.symbol)}</strong> ${r.is_gold ? '<span class="badge b-80">GOLD</span>' : ""}
            <div class="muted" style="font-size:0.77rem;">${esc(r.name)}</div>
          </div>
          <div style="text-align:right;">
            <strong>${esc(r.currency_symbol)}${Number(r.price).toLocaleString("en-IN")}</strong>
            <div class="${chgClass(r.change_pct)}" style="font-size:0.8rem;">${fmtChg(r.change_pct)}</div>
          </div>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; margin:8px 0; flex-wrap:wrap; gap:6px;">
          ${signalBadge(r.action)}
          ${
            r.has_80_plus_strategy
              ? `<span class="badge b-80">★ ${r.best_strategy_win_rate}% Win Rate</span>`
              : `<span class="badge b-hold">Best: ${r.best_strategy_win_rate}%</span>`
          }
        </div>
        <div class="muted" style="font-size:0.77rem; display:flex; justify-content:space-between;">
          <span>Entry: ${esc(r.trade_plan.entry_zone)}</span>
          <span>T: ${esc(r.trade_plan.target_1)} | SL: ${esc(r.trade_plan.stop_loss)}</span>
        </div>
      </div>`
      )
      .join("");
  } catch (err) {
    statusEl.innerHTML = `<span class="neg">Error: ${esc(err.message)}</span>`;
  }
}

async function loadGold() {
  const box = document.getElementById("gold-content");
  box.innerHTML = `<div class="card"><span class="spinner"></span> Analyzing MCX/Spot Gold, USD/INR & Gold BeES strategies...</div>`;
  try {
    const data = await apiJson("/api/gold");
    const m = data.macro;
    const g = data.primary_indian_gold;
    const tp = g.technical.trade_plan;

    box.innerHTML = `
      <div class="card">
        <div class="card-title">
          <span>🪙 Indian & Global Gold Live Timing Dashboard</span>
          ${signalBadge(g.technical.action)}
        </div>
        <div class="grid-4" style="margin-bottom:12px;">
          <div class="metric-box">
            <div class="metric-label">Spot Gold INR / 10g (24K Ref)</div>
            <div class="metric-val" style="color:var(--amber);">₹${Number(m.spot_inr_per_10g).toLocaleString("en-IN")}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">Est. Landed MCX / 10g Ref</div>
            <div class="metric-val">₹${Number(m.mcx_est_inr_per_10g).toLocaleString("en-IN")}</div>
          </div>
          <div class="metric-box">
            <div class="metric-label">COMEX Gold ($/oz)</div>
            <div class="metric-val">$${Number(m.comex_gold_usd_oz).toLocaleString("en-US")} <span class="${chgClass(m.comex_change_pct)}" style="font-size:0.78rem;">${fmtChg(m.comex_change_pct)}</span></div>
          </div>
          <div class="metric-box">
            <div class="metric-label">USD / INR & Macro Bias</div>
            <div class="metric-val">₹${m.usd_inr} <span class="badge b-blue" style="font-size:0.7rem;">${esc(m.macro_bias)}</span></div>
          </div>
        </div>
        <div class="grid-4">
          <div class="metric-box"><div class="metric-label">Gold BeES (NSE)</div><div class="metric-val">₹${g.price}</div></div>
          <div class="metric-box"><div class="metric-label">Buy/Entry Zone</div><div class="metric-val pos">₹${esc(tp.entry_zone)}</div></div>
          <div class="metric-box"><div class="metric-label">Target 1 / Target 2</div><div class="metric-val pos">₹${tp.target_1} / ₹${tp.target_2}</div></div>
          <div class="metric-box"><div class="metric-label">Stop Loss (R:R ${esc(tp.risk_reward)})</div><div class="metric-val neg">₹${tp.stop_loss}</div></div>
        </div>
      </div>

      <div class="card">
        <div class="card-title"><span>Gold & Silver Instruments — When to Buy / Sell</span></div>
        <div style="display:flex; flex-direction:column; gap:10px;">
          ${data.instruments
            .map(
              (it) => `
            <div class="stock-mcard" onclick="openTicker('${esc(it.symbol)}')">
              <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div>
                  <strong>${esc(it.symbol)}</strong> — <span class="muted">${esc(it.name)}</span>
                </div>
                <div style="display:flex; align-items:center; gap:8px;">
                  <strong>${esc(it.currency_symbol)}${Number(it.price).toLocaleString("en-IN")}</strong>
                  <span class="${chgClass(it.change_pct)}">${fmtChg(it.change_pct)}</span>
                  ${signalBadge(it.action)}
                </div>
              </div>
              <div class="muted" style="font-size:0.8rem; margin-top:6px; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px;">
                <span>Best Strategy: <strong>${esc(it.best_strategy_name)} (${it.best_strategy_win_rate}%)</strong> ${
                  it.has_80_plus_strategy ? '<span class="badge b-80">≥80%</span>' : ""
                }</span>
                <span>Entry: ${esc(it.trade_plan.entry_zone)} | Target: ${it.trade_plan.target_1} | SL: ${it.trade_plan.stop_loss}</span>
              </div>
            </div>`
            )
            .join("")}
        </div>
      </div>

      <div class="card">
        <div class="card-title"><span>Gold Backtested Strategies (GOLDBEES.NS — 3Y History)</span></div>
        ${renderStrategiesHtml(g.strategies)}
      </div>
    `;
  } catch (err) {
    box.innerHTML = `<div class="card neg">Error loading Gold dashboard: ${esc(err.message)}</div>`;
  }
}

function renderStrategiesHtml(strategies) {
  if (!strategies || !strategies.length) return `<p class="muted">Insufficient history for backtest.</p>`;
  return `
    <div style="display:flex; flex-direction:column; gap:10px;">
      ${strategies
        .map(
          (s) => `
        <div class="metric-box">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
            <div>
              <strong>${esc(s.name)}</strong>
              ${s.meets_80_threshold ? '<span class="badge b-80">★ ≥80% VERIFIED BACKTEST</span>' : ""}
            </div>
            <div style="display:flex; align-items:center; gap:8px;">
              <span class="badge b-blue">Win Rate: ${s.win_rate}% (${s.wins}/${s.total_trades})</span>
              ${signalBadge(s.current_signal)}
            </div>
          </div>
          <div class="muted" style="font-size:0.8rem; margin-top:5px;">${esc(s.description)}</div>
          <div style="font-size:0.8rem; margin-top:6px; display:flex; gap:14px; flex-wrap:wrap;">
            <span>Avg Return/Trade: <strong class="${chgClass(s.avg_return_pct)}">${s.avg_return_pct >= 0 ? "+" : ""}${s.avg_return_pct}%</strong></span>
            <span>Profit Factor: <strong>${s.profit_factor}</strong></span>
            <span>Max Drawdown: <strong class="neg">-${s.max_drawdown_pct}%</strong></span>
          </div>
          <div style="font-size:0.79rem; color:#cbd5e1; margin-top:4px;">📌 <strong>Now:</strong> ${esc(s.trigger_reason)}</div>
        </div>`
        )
        .join("")}
    </div>`;
}

async function loadAnalysis(symbol, interval = "1d") {
  state.selectedSymbol = symbol;
  state.chartInterval = interval;
  const box = document.getElementById("analyze-content");
  box.innerHTML = `<div class="card"><span class="spinner"></span> Running full technical, valuation, sentiment & news analysis for <strong>${esc(symbol)}</strong>...</div>`;

  try {
    const d = await apiJson(`/api/analyze/${encodeURIComponent(symbol)}?interval=${interval}`);
    const t = d.technical;
    const tp = t.trade_plan;
    const ind = t.indicators;
    const v = d.valuation;
    const s = d.sentiment;

    box.innerHTML = `
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px;">
          <div>
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <h2 style="margin:0; font-size:1.3rem;">${esc(d.symbol)}</h2>
              <span class="badge b-blue">${esc(d.market_status.market)}</span>
              ${t.has_80_plus_strategy ? '<span class="badge b-80">★ ≥80% Strategy Available</span>' : ""}
            </div>
            <div class="muted" style="font-size:0.85rem; margin-top:3px;">${esc(d.name)} • ${esc(d.feed_source)} • ${esc(d.market_status.ist_time)}</div>
          </div>
          <div style="text-align:right;">
            <div style="font-size:1.55rem; font-weight:800;">${esc(d.currency_symbol)}${Number(d.price).toLocaleString("en-IN")}</div>
            <div class="${chgClass(d.change_pct)}" style="font-weight:700;">
              ${d.change >= 0 ? "+" : ""}${d.change} (${fmtChg(d.change_pct)}) &nbsp; ${signalBadge(t.action)}
            </div>
          </div>
        </div>

        <div class="grid-4" style="margin-top:14px;">
          <div class="metric-box"><div class="metric-label">Recommended Entry Zone</div><div class="metric-val">${esc(d.currency_symbol)}${esc(tp.entry_zone)}</div></div>
          <div class="metric-box"><div class="metric-label">Target 1 / Target 2</div><div class="metric-val pos">${esc(d.currency_symbol)}${tp.target_1} / ${esc(d.currency_symbol)}${tp.target_2}</div></div>
          <div class="metric-box"><div class="metric-label">Stop Loss</div><div class="metric-val neg">${esc(d.currency_symbol)}${tp.stop_loss}</div></div>
          <div class="metric-box"><div class="metric-label">Risk : Reward | Trend</div><div class="metric-val">${esc(tp.risk_reward)} • ${esc(t.trend)}</div></div>
        </div>
      </div>

      <!-- CHART -->
      <div class="card">
        <div class="card-title">
          <span>📈 Live Price Chart + EMA 20/50/200 + Historical Strategy Signals</span>
          <div style="display:flex; gap:6px;">
            ${["1d", "1h", "15m", "5m"]
              .map(
                (iv) =>
                  `<button class="chip ${interval === iv ? "active" : ""}" onclick="loadAnalysis('${esc(d.symbol)}','${iv}')">${iv.toUpperCase()}</button>`
              )
              .join("")}
          </div>
        </div>
        <div id="tv-chart"></div>
      </div>

      <!-- VALUATION + PEOPLE SENTIMENT -->
      <div class="grid-2">
        <div class="card">
          <div class="card-title">
            <span>💎 Valuation & Fair Value</span>
            <span class="badge ${v.valuation_status.includes("Under") ? "b-buy" : v.valuation_status.includes("Over") ? "b-sell" : "b-blue"}">${esc(v.valuation_status)}</span>
          </div>
          <p style="font-size:0.84rem; margin-top:0;">${esc(v.summary)}</p>
          <div class="grid-3" style="margin-bottom:10px;">
            ${Object.entries(v.metrics)
              .map(
                ([k, val]) => `
              <div class="metric-box">
                <div class="metric-label">${esc(k)}</div>
                <div class="metric-val" style="font-size:0.88rem;">${esc(val)}</div>
              </div>`
              )
              .join("")}
          </div>
          <ul class="muted" style="font-size:0.8rem; padding-left:18px; margin:0;">
            ${v.notes.map((n) => `<li>${esc(n)}</li>`).join("")}
          </ul>
        </div>

        <div class="card">
          <div class="card-title">
            <span>👥 People & Market Sentiment</span>
            <span class="badge ${s.sentiment_score >= 56 ? "b-buy" : s.sentiment_score <= 44 ? "b-sell" : "b-hold"}">${s.sentiment_score}/100 (${esc(s.sentiment_label)})</span>
          </div>
          <div style="font-size:0.82rem; display:flex; justify-content:space-between;">
            <span class="pos">Bullish ${s.breakdown.bullish_pct}%</span>
            <span class="muted">Neutral ${s.breakdown.neutral_pct}%</span>
            <span class="neg">Bearish ${s.breakdown.bearish_pct}%</span>
          </div>
          <div class="sent-bar">
            <div style="width:${s.breakdown.bullish_pct}%; background:var(--green);"></div>
            <div style="width:${s.breakdown.neutral_pct}%; background:#64748b;"></div>
            <div style="width:${s.breakdown.bearish_pct}%; background:var(--red);"></div>
          </div>
          <div class="grid-2" style="margin:10px 0;">
            <div class="metric-box">
              <div class="metric-label">Retail Crowd Mood</div>
              <div class="metric-val" style="font-size:0.84rem;">${esc(s.crowd_mood)}</div>
            </div>
            <div class="metric-box">
              <div class="metric-label">Analyst Consensus (${s.analyst_consensus.analyst_count} analysts)</div>
              <div class="metric-val" style="font-size:0.84rem;">${esc(s.analyst_consensus.rating)} ${
                s.analyst_consensus.institutional_pct != null ? `• Inst: ${s.analyst_consensus.institutional_pct}%` : ""
              }</div>
            </div>
          </div>
          <div style="font-size:0.82rem; font-weight:700; margin:10px 0 4px;">Latest News & Price Impact (${s.news_count})</div>
          <div style="max-height:280px; overflow-y:auto;">
            ${
              s.news.length
                ? s.news
                    .map(
                      (n) => `
                  <div class="news-item">
                    <a class="news-link" href="${esc(n.link)}" target="_blank" rel="noopener">${esc(n.title)}</a>
                    <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-top:4px; font-size:0.75rem;">
                      <span class="muted">${esc(n.source)}</span>
                      <span class="badge ${n.sentiment === "Bullish" ? "b-buy" : n.sentiment === "Bearish" ? "b-sell" : "b-hold"}">${esc(n.impact_direction)} (${esc(n.impact_strength)})</span>
                      <span class="muted">Est: ${esc(n.expected_move_pct)}</span>
                    </div>
                  </div>`
                    )
                    .join("")
                : `<p class="muted" style="font-size:0.82rem;">No recent headlines returned.</p>`
            }
          </div>
        </div>
      </div>

      <!-- STRATEGIES -->
      <div class="card">
        <div class="card-title">
          <span>🎯 Defined Market Strategies — 3-Year Historical Backtest</span>
          <span class="muted" style="font-size:0.78rem;">Strategies with ≥80% historical win rate & ≥5 trades earn the ★ Verified badge</span>
        </div>
        ${renderStrategiesHtml(d.strategies)}
      </div>

      <!-- TECHNICALS -->
      <div class="card">
        <div class="card-title"><span>📐 Technical Indicators & Pivot Support/Resistance</span></div>
        <div class="grid-4">
          <div class="metric-box"><div class="metric-label">RSI(14) / RSI(2)</div><div class="metric-val">${ind.rsi14} / ${ind.rsi2}</div></div>
          <div class="metric-box"><div class="metric-label">MACD / Signal</div><div class="metric-val">${ind.macd} / ${ind.macd_signal}</div></div>
          <div class="metric-box"><div class="metric-label">SuperTrend (10,3)</div><div class="metric-val ${ind.supertrend === "Bullish" ? "pos" : "neg"}">${esc(ind.supertrend)} (${ind.supertrend_level})</div></div>
          <div class="metric-box"><div class="metric-label">ADX(14) / Vol Ratio</div><div class="metric-val">${ind.adx14} / ${ind.vol_ratio}x</div></div>
          <div class="metric-box"><div class="metric-label">EMA 20 / 50 / 200</div><div class="metric-val" style="font-size:0.85rem;">${ind.ema20} / ${ind.ema50} / ${ind.ema200}</div></div>
          <div class="metric-box"><div class="metric-label">Bollinger %B / ATR(14)</div><div class="metric-val">${ind.bb_pct_b} / ${ind.atr14}</div></div>
          <div class="metric-box"><div class="metric-label">Supports (S1 / S2)</div><div class="metric-val pos">${ind.support_1} / ${ind.support_2}</div></div>
          <div class="metric-box"><div class="metric-label">Resistances (R1 / R2)</div><div class="metric-val neg">${ind.resistance_1} / ${ind.resistance_2}</div></div>
        </div>
      </div>
    `;

    renderChart(d.chart);
  } catch (err) {
    box.innerHTML = `<div class="card neg">Could not load analysis for ${esc(symbol)}: ${esc(err.message)}</div>`;
  }
}

function renderChart(chartData) {
  const el = document.getElementById("tv-chart");
  if (!el || typeof LightweightCharts === "undefined") return;
  el.innerHTML = "";
  const chart = LightweightCharts.createChart(el, {
    layout: { background: { color: "#0f172a" }, textColor: "#94a3b8" },
    grid: { vertLines: { color: "rgba(148,163,184,0.08)" }, horzLines: { color: "rgba(148,163,184,0.08)" } },
    timeScale: { timeVisible: true, borderColor: "rgba(148,163,184,0.2)" },
    rightPriceScale: { borderColor: "rgba(148,163,184,0.2)" },
  });

  const candleSeries = chart.addCandlestickSeries({
    upColor: "#10b981",
    downColor: "#ef4444",
    borderVisible: false,
    wickUpColor: "#10b981",
    wickDownColor: "#ef4444",
  });
  candleSeries.setData(chartData.candles || []);
  if (chartData.markers && chartData.markers.length) {
    candleSeries.setMarkers(chartData.markers);
  }

  const ema20 = chart.addLineSeries({ color: "#38bdf8", lineWidth: 1, title: "EMA20" });
  ema20.setData(chartData.ema20 || []);
  const ema50 = chart.addLineSeries({ color: "#f59e0b", lineWidth: 1, title: "EMA50" });
  ema50.setData(chartData.ema50 || []);
  const ema200 = chart.addLineSeries({ color: "#a855f7", lineWidth: 2, title: "EMA200" });
  ema200.setData(chartData.ema200 || []);

  chart.timeScale().fitContent();
  state.chartInstance = chart;
}

window.openTicker = function (symbol) {
  state.selectedSymbol = symbol;
  document.getElementById("news-symbol").value = symbol;
  switchTab("analyze");
};

// Search autocomplete
let searchTimeout = null;
document.getElementById("global-search").addEventListener("input", (e) => {
  clearTimeout(searchTimeout);
  const q = e.target.value.trim();
  const dd = document.getElementById("search-dropdown");
  if (!q) {
    dd.style.display = "none";
    return;
  }
  searchTimeout = setTimeout(async () => {
    try {
      const data = await apiJson(`/api/search?q=${encodeURIComponent(q)}`);
      if (!data.results.length) {
        dd.style.display = "none";
        return;
      }
      dd.innerHTML = data.results
        .map(
          (r) => `
        <div class="search-item" onclick="selectSearch('${esc(r.symbol)}')">
          <div><strong>${esc(r.symbol)}</strong> <span class="muted">${esc(r.name)}</span></div>
          <span class="badge b-blue">${esc(r.exchange)}</span>
        </div>`
        )
        .join("");
      dd.style.display = "block";
    } catch {
      dd.style.display = "none";
    }
  }, 250);
});

document.getElementById("global-search").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    const val = e.target.value.trim();
    if (val) {
      document.getElementById("search-dropdown").style.display = "none";
      openTicker(val);
    }
  }
});

window.selectSearch = function (sym) {
  document.getElementById("search-dropdown").style.display = "none";
  document.getElementById("global-search").value = sym;
  openTicker(sym);
};

// Tab clicks
document.querySelectorAll(".tab-btn, .mnav-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

// Screener filter chips
document.querySelectorAll("[data-cat]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("[data-cat]").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.cat = btn.dataset.cat;
    loadScreener();
  });
});

document.querySelectorAll("[data-sig]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("[data-sig]").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.sig = btn.dataset.sig;
    loadScreener();
  });
});

document.getElementById("toggle-80").addEventListener("click", (e) => {
  state.only80 = !state.only80;
  e.target.classList.toggle("active", state.only80);
  loadScreener();
});

document.getElementById("btn-refresh-screener").addEventListener("click", () => loadScreener(true));

// News Impact Simulator
document.getElementById("news-preset").addEventListener("change", (e) => {
  if (e.target.value) document.getElementById("news-text").value = e.target.value;
});

document.getElementById("btn-run-news-ai").addEventListener("click", async () => {
  const symbol = document.getElementById("news-symbol").value.trim() || "RELIANCE.NS";
  const headline = document.getElementById("news-text").value.trim();
  const resBox = document.getElementById("news-ai-result");
  if (headline.length < 5) {
    resBox.innerHTML = `<div class="card neg">Please enter a news headline or snippet (at least 5 characters).</div>`;
    return;
  }
  resBox.innerHTML = `<div class="card"><span class="spinner"></span> Analyzing price impact for <strong>${esc(symbol)}</strong>...</div>`;
  try {
    const r = await apiJson("/api/analyze-news", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol, headline }),
    });
    const isPos = r.impact_direction.includes("Positive");
    const isNeg = r.impact_direction.includes("Negative");
    resBox.innerHTML = `
      <div class="card">
        <div class="card-title">
          <span>🔮 Price-Impact Forecast: ${esc(r.symbol)}</span>
          <span class="badge ${isPos ? "b-buy" : isNeg ? "b-sell" : "b-hold"}">${esc(r.impact_direction)} • ${esc(r.impact_strength)} Impact</span>
        </div>
        <div class="muted" style="font-size:0.78rem; margin-bottom:10px;">Engine: ${esc(r.engine)}</div>
        <div class="grid-3" style="margin-bottom:12px;">
          <div class="metric-box"><div class="metric-label">Expected Short-Term Move</div><div class="metric-val ${isPos ? "pos" : isNeg ? "neg" : ""}">${esc(r.estimated_move_pct)}</div></div>
          <div class="metric-box"><div class="metric-label">Key Drivers</div><div class="metric-val" style="font-size:0.84rem;">${esc((r.key_drivers || []).join(", "))}</div></div>
          <div class="metric-box"><div class="metric-label">Action Guidance</div><div class="metric-val" style="font-size:0.82rem;">${esc(r.action_guidance)}</div></div>
        </div>
        <div class="grid-2">
          <div class="metric-box"><div class="metric-label">Intraday Reaction</div><div style="font-size:0.85rem;">${esc(r.intraday_outlook)}</div></div>
          <div class="metric-box"><div class="metric-label">3-10 Day Swing Outlook</div><div style="font-size:0.85rem;">${esc(r.swing_outlook)}</div></div>
        </div>
        <div class="metric-box" style="margin-top:10px;">
          <div class="metric-label">Fundamental Impact & Risks to Watch</div>
          <div style="font-size:0.85rem;">${esc(r.fundamental_impact)}<br/><span class="muted">⚠️ ${esc(r.risks_to_watch)}</span></div>
        </div>
      </div>`;
  } catch (err) {
    resBox.innerHTML = `<div class="card neg">Error: ${esc(err.message)}</div>`;
  }
});

// Phone Link & QR Modal
document.getElementById("btn-phone").addEventListener("click", async () => {
  openModal("modal-phone");
  const body = document.getElementById("phone-modal-body");
  try {
    const info = await apiJson("/api/network-info");
    body.innerHTML = `
      <div style="text-align:center;">
        <img src="${info.qr_data_uri}" alt="Phone QR Code" style="border-radius:12px; border:1px solid var(--border); margin-bottom:10px;" />
        <div style="font-weight:700; margin-bottom:4px;">Mobile Link (Same Wi-Fi / Cloud):</div>
        <div class="metric-box" style="word-break:break-all; font-family:monospace; margin-bottom:10px;">${esc(info.phone_url)}</div>
        <button class="btn btn-primary" onclick="navigator.clipboard.writeText('${esc(info.phone_url)}')">📋 Copy Phone Link</button>
      </div>
      <div class="metric-box" style="margin-top:14px; font-size:0.8rem;">
        <strong>Want a permanent 24/7 link over mobile data (4G/5G)?</strong>
        <p class="muted" style="margin:6px 0 0;">
          This project includes <code>render.yaml</code> and <code>Dockerfile</code>. Push this folder to GitHub and deploy free on <strong>Render.com</strong> or <strong>Railway</strong> to get a permanent <code>https://your-app.onrender.com</code> phone link!
        </p>
      </div>`;
  } catch (err) {
    body.innerHTML = `<div class="neg">${esc(err.message)}</div>`;
  }
});

// Settings Modal
document.getElementById("btn-settings").addEventListener("click", async () => {
  openModal("modal-settings");
  try {
    const s = await apiJson("/api/settings");
    document.getElementById("inp-gemini-model").value = s.gemini_model || "gemini-4-hydrogen";
    document.getElementById("settings-msg").textContent =
      `Status: Gemini AI ${s.gemini_configured ? "✅ Connected" : "⚪ Optional (Using Built-in NLP)"} | TwelveData ${
        s.twelvedata_configured ? "✅ Connected" : "⚪ Using Yahoo Finance"
      }`;
  } catch {}
});

document.getElementById("btn-save-settings").addEventListener("click", async () => {
  const gemini_api_key = document.getElementById("inp-gemini").value;
  const twelvedata_api_key = document.getElementById("inp-td").value;
  const gemini_model = document.getElementById("inp-gemini-model").value;
  try {
    const payload = { gemini_model };
    if (gemini_api_key) payload.gemini_api_key = gemini_api_key;
    if (twelvedata_api_key) payload.twelvedata_api_key = twelvedata_api_key;
    const res = await apiJson("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    document.getElementById("settings-msg").textContent = res.settings.gemini_configured
      ? "✅ Saved! Gemini 4 AI active."
      : "✅ Settings saved!";
  } catch (err) {
    document.getElementById("settings-msg").textContent = `Error: ${err.message}`;
  }
});

// Live Auto-Refresh Cycle
function setupAutoRefresh() {
  if (state.timerId) clearInterval(state.timerId);
  if (state.autoRefreshSec > 0) {
    state.timerId = setInterval(() => {
      loadPulse();
      if (state.tab === "screener") loadScreener(false);
    }, state.autoRefreshSec * 1000);
  }
}

document.getElementById("btn-live").addEventListener("click", (e) => {
  if (state.autoRefreshSec === 30) {
    state.autoRefreshSec = 15;
    e.target.textContent = "⚡ Live: 15s";
  } else if (state.autoRefreshSec === 15) {
    state.autoRefreshSec = 0;
    e.target.textContent = "⏸ Live: Off";
  } else {
    state.autoRefreshSec = 30;
    e.target.textContent = "⚡ Live: 30s";
  }
  setupAutoRefresh();
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

loadPulse();
loadScreener();
setupAutoRefresh();
