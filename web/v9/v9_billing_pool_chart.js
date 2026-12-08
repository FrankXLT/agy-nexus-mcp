/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Cadence-Aware Pool & Model Daily Cost Stacked Bar Chart (Hourly / Daily / Weekly) */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const POOL_SPECS = [
    { key: "google", name: "Antigravity Gemini Pool", legName: "Gemini", dotCls: "is-gemini", cssVar: "--v9-pool-gemini", lightFb: "#2563EB", darkFb: "#60A5FA" },
    { key: "partner", name: "Partner Pool", legName: "Partner", dotCls: "is-partner", cssVar: "--v9-pool-partner", lightFb: "#6D28D9", darkFb: "#A78BFA" },
    { key: "api", name: "Metered Gemini API", legName: "API", dotCls: "is-api", cssVar: "--v9-pool-api", altCssVar: "--v9-api-1", lightFb: "#D97706", darkFb: "#FBBF24" },
  ];

  const boundCards = typeof WeakSet === "function" ? new WeakSet() : null;
  let poolChart = null, poolRo = null, lastBundle = null, lastOpts = null, lastWidthPx = 0, costChartMode = "pool";

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDark = () => String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round2 = (n) => Math.round(num(n, 0) * 100) / 100;
  const round4 = (n) => Math.round(num(n, 0) * 10000) / 10000;
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "#2563EB");

  const fmtLegendUsd = (v) => { const n = num(v, 0), abs = Math.abs(n), s = n < 0 ? "-" : ""; return abs >= 100 ? `${s}$${Math.round(abs).toLocaleString("en-US")}` : `${s}$${round2(abs).toFixed(2)}`; };

  function fmtAxisUsd(v) {
    const n = num(v, 0), abs = Math.abs(n), cents = Math.round(abs * 100), sign = n < 0 && cents > 0 ? "-" : "";
    if (cents === 0) return "$0";
    if (cents % 100 === 0) return `${sign}$${(cents / 100).toLocaleString("en-US")}`;
    return `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function resolvePoolColor(spec, dark) {
    const baseFb = dark ? spec.darkFb : spec.lightFb, fb = spec.altCssVar ? readCss(spec.altCssVar, baseFb) : baseFb;
    return safeCol(readCss(spec.cssVar, fb));
  }

  function isoMonday(ds) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ds || "").trim());
    if (!m) return String(ds || "").trim().slice(0, 10);
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    return d.toISOString().slice(0, 10);
  }

  function resolveCadence(src, dates, bundle) {
    const sh = num(src?.step_hours, 0), res = String(src?.resolution || "").trim().toLowerCase();
    if (sh === 1 || res === "1h" || res.includes("hour") || dates.some((d) => /\d{2}:\d{2}/.test(String(d || "")))) return { stepHours: 1, tag: "(Hourly)", label: "Hourly" };
    if (sh >= 168 || res.includes("week")) return { stepHours: 168, tag: "(Weekly)", label: "Weekly" };
    if (sh === 24 || res.includes("daily") || res.includes("24h")) return { stepHours: 24, tag: "(Daily)", label: "Daily" };
    const fbTag = V9.Analytics?.resolveCadenceTag?.(bundle) || "(Daily)";
    return fbTag === "(Hourly)" ? { stepHours: 1, tag: "(Hourly)", label: "Hourly" } : (fbTag === "(Weekly)" ? { stepHours: 168, tag: "(Weekly)", label: "Weekly" } : { stepHours: 24, tag: "(Daily)", label: "Daily" });
  }

  function adaptivelyBinSeries(rawDates, rawLayers, keys, cad) {
    const dates = Array.isArray(rawDates) ? rawDates.map((d) => String(d || "").trim()) : [], n = dates.length;
    const cleanLayer = (k) => { const a = Array.isArray(rawLayers?.[k]) ? rawLayers[k] : []; return Array.from({ length: n }, (_, i) => Math.max(0, num(a[i], 0))); };
    if (!n) {
      const empty = {}; keys.forEach((k) => { empty[k] = []; });
      return { dates: [], layers: empty, stepHours: cad.stepHours, cadenceTag: cad.tag, cadenceLabel: cad.label };
    }
    const isHourly = cad.stepHours === 1 || dates.some((d) => /\d{2}:\d{2}/.test(d));
    const daySet = new Set(dates.map((d) => d.slice(0, 10)).filter(Boolean));
    const binDaily = isHourly && daySet.size >= 4 && daySet.size <= 92;
    const binWeekly = (isHourly && daySet.size > 92) || (!isHourly && cad.stepHours < 168 && daySet.size > 92);
    if (!binDaily && !binWeekly) {
      const outLayers = {}; keys.forEach((k) => { outLayers[k] = cleanLayer(k).map(round4); });
      const eff = isHourly ? { stepHours: 1, tag: "(Hourly)", label: "Hourly" } : (cad.stepHours >= 168 ? { stepHours: 168, tag: "(Weekly)", label: "Weekly" } : { stepHours: 24, tag: "(Daily)", label: "Daily" });
      return { dates, layers: outLayers, stepHours: eff.stepHours, cadenceTag: eff.tag, cadenceLabel: eff.label };
    }
    const weekly = binWeekly, buckets = new Map(), cols = keys.map(cleanLayer);
    for (let i = 0; i < n; i += 1) {
      const day = dates[i].slice(0, 10); if (!day) continue;
      const bKey = weekly ? isoMonday(day) : day, acc = buckets.get(bKey) || new Array(keys.length).fill(0);
      for (let j = 0; j < keys.length; j += 1) acc[j] += cols[j][i];
      buckets.set(bKey, acc);
    }
    const outDates = Array.from(buckets.keys()).sort(), outLayers = {};
    keys.forEach((k, j) => { outLayers[k] = outDates.map((bk) => round4(buckets.get(bk)[j])); });
    return { dates: outDates, layers: outLayers, stepHours: weekly ? 168 : 24, cadenceTag: weekly ? "(Weekly)" : "(Daily)", cadenceLabel: weekly ? "Weekly" : "Daily" };
  }

  function resolvePoolSeries(bundleOrSeries) {
    if (!bundleOrSeries || typeof bundleOrSeries !== "object") {
      return { mode: "pool", dates: [], layers: { google: [], partner: [], api: [] }, totals: { google: 0, partner: 0, api: 0, all: 0 }, stepHours: 24, cadenceTag: "(Daily)", cadenceLabel: "Daily" };
    }
    const isDirect = Boolean(bundleOrSeries.layers && Array.isArray(bundleOrSeries.dates));
    const src = isDirect ? bundleOrSeries : (bundleOrSeries.project_scope ? (bundleOrSeries.project_billing?.daily_cost_by_pool || bundleOrSeries.daily_cost_by_pool || {}) : (bundleOrSeries.home_billing?.daily_cost_by_pool || bundleOrSeries.daily_cost_by_pool || {}));
    const rawDates = Array.isArray(src.dates) ? src.dates.map((d) => String(d || "")) : [], rawLayers = src.layers && typeof src.layers === "object" ? src.layers : {};
    const binned = adaptivelyBinSeries(rawDates, rawLayers, ["google", "partner", "api"], resolveCadence(src, rawDates, isDirect ? null : bundleOrSeries));
    const sumArr = (k) => round2(binned.layers[k].reduce((acc, v) => acc + v, 0)), hasBins = binned.dates.length > 0;
    const gTot = hasBins ? sumArr("google") : round2(src.totals?.google), pTot = hasBins ? sumArr("partner") : round2(src.totals?.partner), aTot = hasBins ? sumArr("api") : round2(src.totals?.api);
    return { mode: "pool", dates: binned.dates, layers: binned.layers, totals: { google: gTot, partner: pTot, api: aTot, all: round2(gTot + pTot + aTot) }, stepHours: binned.stepHours, cadenceTag: binned.cadenceTag, cadenceLabel: binned.cadenceLabel };
  }

  function bucketLookupKey(raw, stepHours) {
    const s = String(raw || "").trim();
    if (stepHours === 1) { const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2})/.exec(s); return m ? `${m[1]} ${m[2]}` : s; }
    return stepHours >= 168 ? isoMonday(s) : s.slice(0, 10);
  }

  function resolveModelMeta(bundle, mk) {
    const lists = [bundle?.project_billing?.model_rate_card, bundle?.home_billing?.model_rate_card, bundle?.model_rate_card, bundle?.model_usage_vs_target, bundle?.model_balance, bundle?.model_breakdown, bundle?.project_scope?.model_breakdown];
    for (let i = 0; i < lists.length; i += 1) {
      const hit = Array.isArray(lists[i]) ? lists[i].find((r) => r && (r.model_key === mk || r.key === mk)) : null;
      if (hit) return hit;
    }
    return null;
  }

  function resolveModelSeries(bundle) {
    const empty = { mode: "model", dates: [], models: [], apiData: [], apiTotal: 0, totals: { all: 0 }, stepHours: 24, cadenceTag: "(Daily)", cadenceLabel: "Daily" };
    if (!bundle || typeof bundle !== "object") return empty;
    const hasCL = (o) => Boolean(o && o.cost_layers && typeof o.cost_layers === "object" && Object.keys(o.cost_layers).length);
    const ms = bundle.project_scope ? (hasCL(bundle.project_scope?.model_series) ? bundle.project_scope.model_series : (bundle.model_series || bundle.project_scope?.model_series || {})) : (hasCL(bundle.model_series) ? bundle.model_series : (bundle.project_scope?.model_series || bundle.model_series || {}));
    const poolParsed = resolvePoolSeries(bundle), rawDates = Array.isArray(ms.dates) ? ms.dates.map((d) => String(d || "")) : [];
    const costLayers = ms.cost_layers && typeof ms.cost_layers === "object" ? ms.cost_layers : {};
    const rawKeys = Array.from(new Set([...(Array.isArray(ms.keys) ? ms.keys : []), ...Object.keys(costLayers)])).filter((k) => Array.isArray(costLayers[k]));
    if (!rawDates.length || !rawKeys.length) {
      return (poolParsed.dates.length && poolParsed.totals.api > 0)
        ? { ...empty, dates: poolParsed.dates, apiData: poolParsed.layers.api.slice(), apiTotal: poolParsed.totals.api, totals: { all: poolParsed.totals.api }, stepHours: poolParsed.stepHours, cadenceTag: poolParsed.cadenceTag, cadenceLabel: poolParsed.cadenceLabel }
        : { ...empty, stepHours: poolParsed.stepHours, cadenceTag: poolParsed.cadenceTag, cadenceLabel: poolParsed.cadenceLabel };
    }
    const binned = adaptivelyBinSeries(rawDates, costLayers, rawKeys, resolveCadence(ms, rawDates, bundle)), apiMap = new Map();
    if (poolParsed.totals.api > 0) poolParsed.dates.forEach((d, i) => { const bk = bucketLookupKey(d, binned.stepHours); apiMap.set(bk, (apiMap.get(bk) || 0) + num(poolParsed.layers.api[i], 0)); });
    let apiData = binned.dates.map((d) => round4(apiMap.get(bucketLookupKey(d, binned.stepHours)) || 0));
    if (poolParsed.totals.api > 0 && apiData.every((v) => v <= 0) && poolParsed.dates.length === binned.dates.length) apiData = poolParsed.layers.api.slice();
    const apiTotal = round2(apiData.reduce((a, v) => a + v, 0));
    const models = rawKeys.map((mk, idx) => {
      const data = binned.layers[mk] || [], total = round2(data.reduce((a, v) => a + v, 0));
      if (total <= 0 && !data.some((v) => v > 0)) return null;
      const meta = resolveModelMeta(bundle, mk), col = safeCol(typeof V9.getModelColor === "function" ? V9.getModelColor(meta || mk) : (V9.getSeriesColor ? V9.getSeriesColor(idx) : "#2563EB"));
      return { key: mk, name: String(meta?.label || meta?.short_label || ms.labels?.[mk] || mk), legName: String(meta?.short_label || meta?.label || ms.labels?.[mk] || mk), color: col, data, total };
    }).filter(Boolean).sort((a, b) => b.total - a.total);
    return { mode: "model", dates: binned.dates, models, apiData, apiTotal, totals: { all: round2(models.reduce((a, m) => a + m.total, 0) + apiTotal) }, stepHours: binned.stepHours, cadenceTag: binned.cadenceTag, cadenceLabel: binned.cadenceLabel };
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
        const rawList = Array.isArray(params) ? params : (params ? [params] : []);
        if (!rawList.length) return "";
        const idx = num(rawList[0].dataIndex, 0);
        const hdr = formatTooltipBucket(parsed.dates[idx] ?? rawList[0].axisValueLabel ?? rawList[0].name, parsed.stepHours);
        const active = rawList.length > 3 ? rawList.filter((p) => num(p?.value, 0) > 0) : rawList;
        const list = active.length ? active : rawList;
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

  function buildStackedCostOption(parsed, seriesDefs, opts = {}) {
    if (!parsed?.dates?.length || parsed.totals.all <= 0 || !seriesDefs.length) return null;
    const dark = isDark(), text = readCss("--text-primary", dark ? "#F1F5F9" : "#0F172A"), muted = readCss("--text-muted", dark ? "#94A3B8" : "#475569");
    const gridCol = readCss("--border-hairline", dark ? "#1E293B" : "#E2E8F0"), spineCol = readCss("--border-strong", dark ? "#334155" : "#CBD5E1");
    const elev = readCss("--bg-elevated", dark ? "#1E293B" : "#F8FAFC"), surface = readCss("--bg-surface", readCss("--v9-surface", dark ? "#0F1624" : "#FFFFFF"));
    const seamCol = readCss("--v9-bar-seam", surface), axisFont = readCss("--font-mono", "monospace");
    const multiDay = new Set(parsed.dates.map((d) => String(d || "").slice(0, 10))).size > 1;
    const axisLabels = parsed.dates.map((d) => formatAxisBucketLabel(d, parsed.stepHours, multiDay));
    const widthPx = num(opts.widthPx, 0), barMaxW = parsed.stepHours === 1 ? 18 : (parsed.stepHours >= 168 ? 30 : 24);
    const hideSeams = parsed.dates.length > 48 || Number(widthPx || 0) < 560, radius = parsed.dates.length > 31 ? 0 : [1, 1, 0, 0];
    let maxBin = 0;
    for (let i = 0; i < parsed.dates.length; i += 1) {
      let binSum = 0;
      for (let s = 0; s < seriesDefs.length; s += 1) binSum += num(seriesDefs[s].data[i], 0);
      if (binSum > maxBin) maxBin = binSum;
    }
    const series = seriesDefs.map((sd) => ({ name: sd.name, type: "bar", stack: sd.stack || "cost_usd", barMaxWidth: barMaxW, emphasis: { focus: "series" }, itemStyle: { color: sd.color, borderColor: seamCol, borderWidth: hideSeams ? 0 : 1, borderRadius: radius }, data: sd.data }));
    return {
      animation: false, backgroundColor: "transparent", tooltip: buildPoolTooltip(parsed, text, elev, spineCol, gridCol, axisFont), legend: { show: false },
      grid: { left: maxBin >= 1000 ? 60 : 52, right: 16, top: 28, bottom: 26, containLabel: false },
      xAxis: { type: "category", data: axisLabels, axisLine: { lineStyle: { color: spineCol } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { color: muted, fontSize: 11, fontFamily: axisFont, hideOverlap: true, interval: widthPx > 0 && widthPx < 480 ? Math.max(1, Math.floor(parsed.dates.length / 3)) : "auto" } },
      yAxis: { type: "value", name: "USD", nameLocation: "end", nameGap: 10, nameTextStyle: { color: muted, fontSize: 11, fontFamily: axisFont }, min: 0, splitNumber: 4, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: muted, fontSize: 11, fontFamily: axisFont, margin: 8, formatter: fmtAxisUsd }, splitLine: { lineStyle: { color: gridCol, type: "dashed" } } },
      series,
    };
  }

  function buildDailyModelCostOption(bundle, opts = {}, parsedArg = null) {
    const parsed = parsedArg || resolveModelSeries(bundle), dark = isDark();
    const defs = parsed.models.map((m) => ({ name: m.name, color: m.color, stack: "model_usd", data: m.data.slice() }));
    if (parsed.apiTotal > 0 || parsed.apiData?.some((v) => v > 0)) defs.push({ name: POOL_SPECS[2].name, color: resolvePoolColor(POOL_SPECS[2], dark), stack: "model_usd", data: parsed.apiData.slice() });
    return buildStackedCostOption(parsed, defs, opts);
  }

  function buildDailyPoolCostOption(bundleOrSeries, opts = {}) {
    if (opts?.mode === "model") return buildDailyModelCostOption(bundleOrSeries, opts);
    const parsed = resolvePoolSeries(bundleOrSeries), dark = isDark();
    const defs = POOL_SPECS.map((spec) => ({ name: spec.name, color: resolvePoolColor(spec, dark), stack: "pool_usd", data: parsed.layers[spec.key].slice() }));
    return buildStackedCostOption(parsed, defs, opts);
  }

  function buildLegendHtml(parsed) {
    const sep = '<span class="v9-pool-leg-sep" aria-hidden="true">·</span>';
    if (parsed?.mode === "model") {
      const items = (parsed.models || []).slice(0, 5).map((m) => `<span class="v9-pool-leg-item" data-model="${esc(m.key)}"><span class="v9-pool-dot" style="background:${esc(m.color)}" aria-hidden="true"></span><span>${esc(m.legName)}</span> <strong class="v9-mono-num">${esc(fmtLegendUsd(m.total))}</strong></span>`);
      if (parsed.apiTotal > 0 || parsed.apiData?.some((v) => v > 0)) items.push(`<span class="v9-pool-leg-item" data-pool="api"><span class="v9-pool-dot is-api" aria-hidden="true"></span><span>API</span> <strong class="v9-mono-num">${esc(fmtLegendUsd(parsed.apiTotal))}</strong></span>`);
      return items.join(sep);
    }
    return POOL_SPECS.map((s) => `<span class="v9-pool-leg-item" data-pool="${esc(s.key)}"><span class="v9-pool-dot ${esc(s.dotCls)}" aria-hidden="true"></span><span>${esc(s.legName)}</span> <strong class="v9-mono-num">${esc(fmtLegendUsd(parsed.totals[s.key]))}</strong></span>`).join(sep);
  }

  function syncModeButtons(cardEl, mode) {
    const grp = cardEl?.querySelector?.("#v9DailyCostModeGroup") || getEl("v9DailyCostModeGroup") || null;
    grp?.querySelectorAll?.("[data-cost-mode]")?.forEach((btn) => btn.setAttribute?.("aria-pressed", btn.getAttribute?.("data-cost-mode") === mode ? "true" : "false"));
  }

  function syncCardMeta(parsed, cardEl, mode = costChartMode) {
    const titleEl = cardEl?.querySelector?.("#v9DailyPoolTitle") || getEl("v9DailyPoolTitle") || null;
    if (titleEl) titleEl.textContent = "Daily Cost";
    const subEl = cardEl?.querySelector?.("#v9DailyPoolSub") || getEl("v9DailyPoolSub") || null;
    if (subEl) subEl.textContent = parsed.cadenceTag;
    syncModeButtons(cardEl, mode);
    const legendEl = cardEl?.querySelector?.("#v9DailyPoolLegend") || getEl("v9DailyPoolLegend") || null;
    if (legendEl) { legendEl.classList?.add?.("v9-pacer-legend", "v9-daily-pool-legend"); legendEl.innerHTML = buildLegendHtml(parsed); }
  }

  function bindCardEvents(cardEl) {
    if (!cardEl || typeof cardEl.addEventListener !== "function") return;
    if (boundCards) { if (boundCards.has(cardEl)) return; boundCards.add(cardEl); }
    else if (cardEl._v9CostModeBound) return;
    else cardEl._v9CostModeBound = true;
    cardEl.addEventListener("click", (ev) => {
      const t = ev?.target, btn = t?.closest?.("[data-cost-mode]") || (t?.getAttribute?.("data-cost-mode") ? t : null);
      const next = btn?.getAttribute?.("data-cost-mode");
      if (next === "pool" || next === "model") setCostChartMode(next);
    });
  }

  const modeBtnsHtml = (mode) => `<button type="button" class="va-tb-btn" data-cost-mode="pool" aria-pressed="${mode === "pool" ? "true" : "false"}">By Pool</button><button type="button" class="va-tb-btn" data-cost-mode="model" aria-pressed="${mode === "model" ? "true" : "false"}">By Model</button>`;

  function ensureCardDom(opts) {
    const rawCard = opts?.cardEl || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost");
    const cardEl = rawCard && rawCard.id !== "v9DailyPoolCostChart" ? rawCard : null;
    let host = opts?.hostEl || getEl("v9DailyPoolCostChart") || cardEl?.querySelector?.("#v9DailyPoolCostChart") || (rawCard?.id === "v9DailyPoolCostChart" ? rawCard : null);
    if (cardEl && !host) {
      cardEl.innerHTML = `<div class="v9-card-head"><div class="v9-analytics-bar-grp"><h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Cost</h2><span id="v9DailyPoolSub" class="v9-card-sub"></span></div><div id="v9DailyCostModeGroup" class="va-tb-group v9-pool-mode-toggle" role="group" aria-label="Daily cost grouping">${modeBtnsHtml(costChartMode)}</div><div id="v9DailyPoolLegend" class="v9-pacer-legend v9-daily-pool-legend" aria-label="Cost breakdown"></div></div><div id="v9DailyPoolCostChart" class="v9-echarts-host v9-echarts-host-daily" aria-label="Daily cost chart"></div>`;
      host = cardEl.querySelector?.("#v9DailyPoolCostChart") || getEl("v9DailyPoolCostChart") || null;
    } else if (cardEl && !(cardEl.querySelector?.("#v9DailyCostModeGroup") || getEl("v9DailyCostModeGroup")) && typeof document !== "undefined" && typeof document.createElement === "function") {
      const grp = document.createElement("div");
      grp.setAttribute("id", "v9DailyCostModeGroup"); grp.setAttribute("class", "va-tb-group v9-pool-mode-toggle");
      grp.setAttribute("role", "group"); grp.setAttribute("aria-label", "Daily cost grouping"); grp.innerHTML = modeBtnsHtml(costChartMode);
      const head = cardEl.querySelector?.(".v9-card-head") || null, leg = (head || cardEl).querySelector?.("#v9DailyPoolLegend") || null;
      if (head && leg && typeof head.insertBefore === "function") head.insertBefore(grp, leg);
      else if (head && typeof head.appendChild === "function") head.appendChild(grp);
      else if (leg && leg.parentNode && typeof leg.parentNode.insertBefore === "function") leg.parentNode.insertBefore(grp, leg);
      else if (typeof cardEl.appendChild === "function") cardEl.appendChild(grp);
    }
    bindCardEvents(cardEl);
    return { cardEl, host };
  }

  function disposeInstance() {
    if (poolRo) { poolRo.disconnect(); poolRo = null; }
    if (poolChart && typeof poolChart.isDisposed === "function" && !poolChart.isDisposed()) poolChart.dispose();
    poolChart = null;
  }

  function dispose() { disposeInstance(); lastBundle = null; lastOpts = null; lastWidthPx = 0; }

  function attachResizeObserver(host) {
    if (poolRo || !host || typeof root.ResizeObserver !== "function") return;
    poolRo = new root.ResizeObserver(() => resize());
    poolRo.observe(host);
  }

  function renderFallbackSummary(host, parsed) {
    const slotLbl = parsed.stepHours === 1 ? "hours" : (parsed.stepHours >= 168 ? "weeks" : "days"), isMod = parsed.mode === "model";
    const parts = isMod ? (parsed.models || []).slice(0, 5).map((m) => `${m.legName} ${fmtUsd2(m.total)}`) : [];
    if (isMod && parsed.apiTotal > 0) parts.push(`API ${fmtUsd2(parsed.apiTotal)}`);
    const detail = isMod ? parts.join(" · ") : `Gemini ${fmtUsd2(parsed.totals.google)} · Partner ${fmtUsd2(parsed.totals.partner)} · API ${fmtUsd2(parsed.totals.api)}`;
    const aria = `${parsed.cadenceLabel} cost by ${isMod ? "model" : "pool"} total ${fmtUsd2(parsed.totals.all)}`;
    host.innerHTML = `<div class="v9-warmup-box v9-pool-chart-fallback" role="img" aria-label="${esc(aria)}" style="flex-direction:column;gap:0.38rem;font-variant-numeric:tabular-nums"><strong style="color:var(--text-primary)">${esc(parsed.cadenceLabel)} ${isMod ? "Model" : "Pool"} Cost · ${esc(fmtUsd2(parsed.totals.all))}</strong><span>${esc(detail)} (${parsed.dates.length} ${slotLbl})</span></div>`;
  }

  const getCostChartMode = () => costChartMode;
  function setCostChartMode(mode, reRender = true) {
    costChartMode = String(mode || "").trim().toLowerCase() === "model" ? "model" : "pool";
    syncModeButtons(lastOpts?.cardEl || getEl("v9BillingDailyPoolCard"), costChartMode);
    if (reRender && lastBundle) renderDailyPoolCostChart(lastBundle, lastOpts || {});
    return costChartMode;
  }

  function renderDailyPoolCostChart(bundle, opts = {}) {
    lastBundle = bundle; lastOpts = opts;
    if (opts?.mode === "pool" || opts?.mode === "model") costChartMode = opts.mode;
    const mode = costChartMode, parsed = mode === "model" ? resolveModelSeries(bundle) : resolvePoolSeries(bundle);
    const { cardEl, host } = ensureCardDom(opts);
    syncCardMeta(parsed, cardEl, mode);
    if (!host) return null;
    const cw = num(host.clientWidth, 0), widthPx = cw > 0 ? cw : num(opts.widthPx, 0);
    const opt = mode === "model" ? buildDailyModelCostOption(bundle, { ...opts, widthPx }, parsed) : buildDailyPoolCostOption(bundle, { ...opts, widthPx });
    if (!opt) { disposeInstance(); host.innerHTML = '<div class="v9-warmup-box">No cost activity in this window.</div>'; return null; }
    if (typeof root.echarts === "undefined" || typeof root.echarts.init !== "function") { disposeInstance(); renderFallbackSummary(host, parsed); return opt; }
    if (host.clientWidth === 0 || host.clientHeight === 0) { attachResizeObserver(host); return opt; }
    if (host.querySelector?.(".v9-warmup-box")) host.innerHTML = "";
    if (!poolChart || poolChart.getDom?.() !== host || poolChart.isDisposed?.()) { disposeInstance(); poolChart = root.echarts.init(host, null, { renderer: "svg" }); }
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
        const opt = costChartMode === "model" ? buildDailyModelCostOption(lastBundle, { ...(lastOpts || {}), widthPx: w }) : buildDailyPoolCostOption(lastBundle, { ...(lastOpts || {}), widthPx: w });
        if (opt) poolChart.setOption(opt, true);
        lastWidthPx = w;
      }
      poolChart.resize({ width: w, height: h });
    } else if (lastBundle) renderDailyPoolCostChart(lastBundle, lastOpts || {});
  }

  if (typeof root.addEventListener === "function" && !V9._v9PoolChartThemeBound) {
    V9._v9PoolChartThemeBound = true;
    const onThemeOrPalette = () => {
      if (lastBundle && (getEl("v9DailyPoolCostChart") || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost"))) renderDailyPoolCostChart(lastBundle, lastOpts || {});
    };
    ["v9-theme-changed", "v9-palette-changed"].forEach((ev) => root.addEventListener(ev, onThemeOrPalette));
  }

  V9.BillingPoolChart = { buildDailyPoolCostOption, renderDailyPoolCostChart, setCostChartMode, getCostChartMode, resize, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
