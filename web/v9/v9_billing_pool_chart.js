/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Cadence-Aware 3-Pool Daily Cost Stacked Bar Chart (Hourly / Daily / Weekly) */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const POOL_SPECS = [
    { key: "google", name: "Antigravity Gemini Pool", dotCls: "is-gemini", cssVar: "--v9-pool-gemini", lightFb: "#2563EB", darkFb: "#60A5FA" },
    { key: "partner", name: "Partner Pool", dotCls: "is-partner", cssVar: "--v9-pool-partner", lightFb: "#6D28D9", darkFb: "#A78BFA" },
    { key: "api", name: "Metered Gemini API", dotCls: "is-api", cssVar: "--v9-pool-api", altCssVar: "--v9-api-1", lightFb: "#D97706", darkFb: "#FBBF24" },
  ];

  let poolChart = null, poolRo = null, lastBundle = null, lastOpts = null, lastWidthPx = 0;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDark = () => String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round2 = (n) => Math.round(num(n, 0) * 100) / 100;
  const round4 = (n) => Math.round(num(n, 0) * 10000) / 10000;
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "#2563EB");

  function fmtAxisUsd(v) {
    const n = num(v, 0), abs = Math.abs(n), cents = Math.round(abs * 100), sign = n < 0 && cents > 0 ? "-" : "";
    if (cents === 0) return "$0";
    if (cents % 100 === 0) return `${sign}$${(cents / 100).toLocaleString("en-US")}`;
    return `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function resolvePoolColor(spec, dark) {
    const baseFb = dark ? spec.darkFb : spec.lightFb;
    const fb = spec.altCssVar ? readCss(spec.altCssVar, baseFb) : baseFb;
    return safeCol(readCss(spec.cssVar, fb));
  }

  function resolveCadence(src, dates, bundle) {
    const sh = num(src?.step_hours, 0), res = String(src?.resolution || "").trim().toLowerCase();
    if (sh === 1 || res === "1h" || res.includes("hour")) return { stepHours: 1, tag: "(Hourly)", label: "Hourly" };
    if (sh >= 168 || res.includes("week")) return { stepHours: 168, tag: "(Weekly)", label: "Weekly" };
    if (sh === 24 || res.includes("daily") || res.includes("24h")) return { stepHours: 24, tag: "(Daily)", label: "Daily" };
    if (dates.length && /\s\d{2}:\d{2}|T\d{2}:\d{2}/.test(String(dates[0] || ""))) return { stepHours: 1, tag: "(Hourly)", label: "Hourly" };
    const fbTag = V9.Analytics?.resolveCadenceTag?.(bundle) || "(Daily)";
    if (fbTag === "(Hourly)") return { stepHours: 1, tag: "(Hourly)", label: "Hourly" };
    if (fbTag === "(Weekly)") return { stepHours: 168, tag: "(Weekly)", label: "Weekly" };
    return { stepHours: 24, tag: "(Daily)", label: "Daily" };
  }

  function resolvePoolSeries(bundleOrSeries) {
    if (!bundleOrSeries || typeof bundleOrSeries !== "object") {
      return { dates: [], layers: { google: [], partner: [], api: [] }, totals: { google: 0, partner: 0, api: 0, all: 0 }, stepHours: 24, cadenceTag: "(Daily)", cadenceLabel: "Daily" };
    }
    const isDirect = Boolean(bundleOrSeries.layers && Array.isArray(bundleOrSeries.dates));
    const src = isDirect
      ? bundleOrSeries
      : (bundleOrSeries.project_scope
        ? (bundleOrSeries.project_billing?.daily_cost_by_pool || bundleOrSeries.daily_cost_by_pool || {})
        : (bundleOrSeries.home_billing?.daily_cost_by_pool || bundleOrSeries.daily_cost_by_pool || {}));
    const dates = Array.isArray(src.dates) ? src.dates.map((d) => String(d || "")) : [];
    const n = dates.length, rawLayers = src.layers && typeof src.layers === "object" ? src.layers : {}, layers = {};
    POOL_SPECS.forEach(({ key }) => {
      const arr = Array.isArray(rawLayers[key]) ? rawLayers[key] : [];
      layers[key] = Array.from({ length: n }, (_, i) => Math.max(0, round4(arr[i])));
    });
    const sumArr = (k) => round2(layers[k].reduce((acc, v) => acc + v, 0));
    const gTot = n ? sumArr("google") : round2(src.totals?.google);
    const pTot = n ? sumArr("partner") : round2(src.totals?.partner);
    const aTot = n ? sumArr("api") : round2(src.totals?.api);
    const cad = resolveCadence(src, dates, isDirect ? null : bundleOrSeries);
    return { dates, layers, totals: { google: gTot, partner: pTot, api: aTot, all: round2(gTot + pTot + aTot) }, stepHours: cad.stepHours, cadenceTag: cad.tag, cadenceLabel: cad.label };
  }

  function formatAxisBucketLabel(raw, stepHours, multiDay) {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (stepHours === 1) {
      const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s);
      if (m) {
        const clk = typeof V9.fmtClock === "function" ? (V9.fmtClock(`${m[1]}T${m[2]}:00`) || m[2]) : m[2];
        if (!multiDay) return clk;
        const dShort = V9.Charts?.formatShortDateLabel ? V9.Charts.formatShortDateLabel(m[1], true) : m[1].slice(5);
        return `${dShort} ${clk}`.trim();
      }
    }
    return V9.Charts?.formatShortDateLabel ? V9.Charts.formatShortDateLabel(s, true) : s.replace(/^(\d{4})-(\d{2}-\d{2})/, "$2");
  }

  function formatTooltipBucket(raw, stepHours) {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (stepHours === 1) {
      const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s);
      if (m) {
        const d = typeof V9.fmtDate === "function" ? (V9.fmtDate(m[1]) || m[1]) : m[1];
        const c = typeof V9.fmtClock === "function" ? (V9.fmtClock(`${m[1]}T${m[2]}:00`) || m[2]) : m[2];
        return `${d} ${c}`.trim();
      }
    }
    const dFmt = typeof V9.fmtDate === "function" ? (V9.fmtDate(s.slice(0, 10)) || s) : s;
    return stepHours >= 168 ? `Week of ${dFmt}` : dFmt;
  }

  function buildPoolTooltip(parsed, text, elev, spineCol, gridCol, axisFont) {
    return {
      trigger: "axis", renderMode: "html", axisPointer: { type: "shadow" }, confine: true,
      backgroundColor: elev, borderColor: spineCol, borderWidth: 1,
      extraCssText: "font-variant-numeric: tabular-nums;",
      textStyle: { color: text, fontSize: 12, fontFamily: axisFont },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : (params ? [params] : []);
        if (!list.length) return "";
        const idx = num(list[0].dataIndex, 0);
        const hdr = formatTooltipBucket(parsed.dates[idx] ?? list[0].axisValueLabel ?? list[0].name, parsed.stepHours);
        let total = 0;
        const rows = list.map((p) => {
          const val = Math.max(0, num(p?.value, 0));
          total += val;
          const dot = `<span style="display:inline-block;inline-size:8px;block-size:8px;border-radius:999px;background:${esc(safeCol(p?.color))};margin-inline-end:6px"></span>`;
          return `<div style="display:flex;align-items:center;justify-content:space-between;gap:14px;font-variant-numeric:tabular-nums"><span>${dot}${esc(p?.seriesName || "")}</span><strong>${esc(fmtUsd2(val))}</strong></div>`;
        }).join("");
        const totRow = `<div style="display:flex;align-items:center;justify-content:space-between;gap:14px;margin-block-start:4px;padding-block-start:4px;border-block-start:1px solid ${esc(gridCol)};font-weight:700;font-variant-numeric:tabular-nums"><span>Total</span><span>${esc(fmtUsd2(total))}</span></div>`;
        return `<div style="font-weight:700;margin-block-end:4px">${esc(hdr)}</div>${rows}${totRow}`;
      },
    };
  }

  function buildDailyPoolCostOption(bundleOrSeries, opts = {}) {
    const parsed = resolvePoolSeries(bundleOrSeries);
    if (!parsed.dates.length || parsed.totals.all <= 0) return null;
    const dark = isDark();
    const text = readCss("--text-primary", dark ? "#F1F5F9" : "#0F172A");
    const muted = readCss("--text-muted", dark ? "#94A3B8" : "#475569");
    const gridCol = readCss("--border-hairline", dark ? "#1E293B" : "#E2E8F0");
    const spineCol = readCss("--border-strong", dark ? "#334155" : "#CBD5E1");
    const elev = readCss("--bg-elevated", dark ? "#1E293B" : "#F8FAFC");
    const surface = readCss("--bg-surface", readCss("--v9-surface", dark ? "#0F1624" : "#FFFFFF"));
    const seamCol = readCss("--v9-bar-seam", surface);
    const axisFont = readCss("--font-mono", "monospace");
    const multiDay = new Set(parsed.dates.map((d) => String(d || "").slice(0, 10))).size > 1;
    const axisLabels = parsed.dates.map((d) => formatAxisBucketLabel(d, parsed.stepHours, multiDay));
    const widthPx = num(opts.widthPx, 0), barMaxW = parsed.stepHours === 1 ? 18 : (parsed.stepHours >= 168 ? 30 : 24);
    const hideSeams = parsed.dates.length > 48 || Number(widthPx || 0) < 560;
    let maxBin = 0;
    for (let i = 0; i < parsed.dates.length; i += 1) {
      maxBin = Math.max(maxBin, parsed.layers.google[i] + parsed.layers.partner[i] + parsed.layers.api[i]);
    }
    const series = POOL_SPECS.map((spec) => ({
      name: spec.name, type: "bar", stack: "pool_usd", barMaxWidth: barMaxW, emphasis: { focus: "series" },
      itemStyle: { color: resolvePoolColor(spec, dark), borderColor: seamCol, borderWidth: hideSeams ? 0 : 1, borderRadius: parsed.dates.length > 31 ? 0 : [1, 1, 0, 0] },
      data: parsed.layers[spec.key].slice(),
    }));
    return {
      animation: false, backgroundColor: "transparent",
      tooltip: buildPoolTooltip(parsed, text, elev, spineCol, gridCol, axisFont),
      legend: { show: false },
      grid: { left: maxBin >= 1000 ? 60 : 52, right: 16, top: 28, bottom: 26, containLabel: false },
      xAxis: {
        type: "category", data: axisLabels, axisLine: { lineStyle: { color: spineCol } }, axisTick: { show: false }, splitLine: { show: false },
        axisLabel: { color: muted, fontSize: 11, fontFamily: axisFont, hideOverlap: true, interval: widthPx > 0 && widthPx < 480 ? Math.max(1, Math.floor(parsed.dates.length / 3)) : "auto" },
      },
      yAxis: {
        type: "value", name: "USD", nameLocation: "end", nameGap: 10, nameTextStyle: { color: muted, fontSize: 11, fontFamily: axisFont },
        min: 0, splitNumber: 4, axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { color: muted, fontSize: 11, fontFamily: axisFont, margin: 8, formatter: fmtAxisUsd },
        splitLine: { lineStyle: { color: gridCol, type: "dashed" } },
      },
      series,
    };
  }

  function syncCardMeta(parsed, cardEl) {
    const subEl = getEl("v9DailyPoolSub") || cardEl?.querySelector?.("#v9DailyPoolSub") || null;
    if (subEl) subEl.textContent = `${parsed.cadenceTag} · ${fmtUsd2(parsed.totals.all)}`;
    const legendEl = getEl("v9DailyPoolLegend") || cardEl?.querySelector?.("#v9DailyPoolLegend") || null;
    if (legendEl) {
      legendEl.classList?.add?.("v9-pacer-legend", "v9-daily-pool-legend");
      legendEl.innerHTML = POOL_SPECS.map((s) => `<span class="v9-pool-leg-pill v9-spb-pill" data-pool="${esc(s.key)}"><span class="v9-pool-dot ${esc(s.dotCls)}" aria-hidden="true"></span><span>${esc(s.name)}</span><strong class="v9-mono-num">${esc(fmtUsd2(parsed.totals[s.key]))}</strong></span>`).join("");
    }
  }

  function ensureCardDom(opts) {
    const rawCard = opts?.cardEl || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost");
    const cardEl = rawCard && rawCard.id !== "v9DailyPoolCostChart" ? rawCard : null;
    let host = opts?.hostEl || getEl("v9DailyPoolCostChart") || cardEl?.querySelector?.("#v9DailyPoolCostChart") || (rawCard?.id === "v9DailyPoolCostChart" ? rawCard : null);
    if (cardEl && !host) {
      cardEl.innerHTML = `<div class="v9-card-head"><div class="v9-analytics-bar-grp"><h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Cost by Pool</h2><span id="v9DailyPoolSub" class="v9-card-sub"></span></div><div id="v9DailyPoolLegend" class="v9-pacer-legend v9-daily-pool-legend" aria-label="Cost pools"></div></div><div id="v9DailyPoolCostChart" class="v9-echarts-host v9-echarts-host-daily" aria-label="Daily cost by pool"></div>`;
      host = getEl("v9DailyPoolCostChart") || cardEl.querySelector?.("#v9DailyPoolCostChart") || null;
    }
    return { cardEl, host };
  }

  function disposeInstance() {
    if (poolRo) { poolRo.disconnect(); poolRo = null; }
    if (poolChart && typeof poolChart.isDisposed === "function" && !poolChart.isDisposed()) poolChart.dispose();
    poolChart = null;
  }

  function dispose() {
    disposeInstance();
    lastBundle = null; lastOpts = null; lastWidthPx = 0;
  }

  function attachResizeObserver(host) {
    if (poolRo || !host || typeof root.ResizeObserver !== "function") return;
    poolRo = new root.ResizeObserver(() => resize());
    poolRo.observe(host);
  }

  function renderFallbackSummary(host, parsed) {
    const slotLbl = parsed.stepHours === 1 ? "hours" : (parsed.stepHours >= 168 ? "weeks" : "days");
    const aria = `${parsed.cadenceLabel} cost by pool total ${fmtUsd2(parsed.totals.all)}`;
    host.innerHTML = `<div class="v9-warmup-box v9-pool-chart-fallback" role="img" aria-label="${esc(aria)}" style="flex-direction:column;gap:0.38rem;font-variant-numeric:tabular-nums"><strong style="color:var(--text-primary)">${esc(parsed.cadenceLabel)} Pool Cost · ${esc(fmtUsd2(parsed.totals.all))}</strong><span>Gemini ${esc(fmtUsd2(parsed.totals.google))} · Partner ${esc(fmtUsd2(parsed.totals.partner))} · API ${esc(fmtUsd2(parsed.totals.api))} (${parsed.dates.length} ${slotLbl})</span></div>`;
  }

  function renderDailyPoolCostChart(bundle, opts = {}) {
    lastBundle = bundle;
    lastOpts = opts;
    const parsed = resolvePoolSeries(bundle);
    const { cardEl, host } = ensureCardDom(opts);
    syncCardMeta(parsed, cardEl);
    if (!host) return null;
    const cw = num(host.clientWidth, 0), widthPx = cw > 0 ? cw : num(opts.widthPx, 0);
    const opt = buildDailyPoolCostOption(bundle, { ...opts, widthPx });
    if (!opt) {
      disposeInstance();
      host.innerHTML = '<div class="v9-warmup-box">No cost activity in this window.</div>';
      return null;
    }
    if (typeof root.echarts === "undefined" || typeof root.echarts.init !== "function") {
      disposeInstance();
      renderFallbackSummary(host, parsed);
      return opt;
    }
    if (host.clientWidth === 0 || host.clientHeight === 0) {
      attachResizeObserver(host);
      return opt;
    }
    if (host.querySelector?.(".v9-warmup-box")) host.innerHTML = "";
    if (!poolChart || poolChart.getDom?.() !== host || poolChart.isDisposed?.()) {
      disposeInstance();
      poolChart = root.echarts.init(host, null, { renderer: "svg" });
    }
    attachResizeObserver(host);
    poolChart.setOption(opt, true);
    lastWidthPx = widthPx;
    if (host.clientWidth > 0 && host.clientHeight > 0) poolChart.resize({ width: host.clientWidth, height: host.clientHeight });
    return opt;
  }

  function resize() {
    const host = lastOpts?.hostEl || getEl("v9DailyPoolCostChart");
    if (!host || host.clientWidth === 0 || host.clientHeight === 0) return;
    if (poolChart && !poolChart.isDisposed?.()) {
      const w = host.clientWidth, h = host.clientHeight;
      if (lastBundle && ((w < 560) !== (lastWidthPx < 560) || (w < 480) !== (lastWidthPx < 480))) {
        const opt = buildDailyPoolCostOption(lastBundle, { ...(lastOpts || {}), widthPx: w });
        if (opt) poolChart.setOption(opt, true);
        lastWidthPx = w;
      }
      poolChart.resize({ width: w, height: h });
    } else if (lastBundle) renderDailyPoolCostChart(lastBundle, lastOpts || {});
  }

  if (typeof root.addEventListener === "function" && !V9._v9PoolChartThemeBound) {
    V9._v9PoolChartThemeBound = true;
    const onThemeOrPalette = () => {
      if (lastBundle && (getEl("v9DailyPoolCostChart") || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost"))) {
        renderDailyPoolCostChart(lastBundle, lastOpts || {});
      }
    };
    ["v9-theme-changed", "v9-palette-changed"].forEach((ev) => root.addEventListener(ev, onThemeOrPalette));
  }

  V9.BillingPoolChart = { buildDailyPoolCostOption, renderDailyPoolCostChart, resize, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
