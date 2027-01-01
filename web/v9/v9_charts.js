/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- 1-Col Daily ECharts Spine Stack, >=1100px Secondary Pair & Full-Width Wire */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const chartMap = new Map(), resizeMap = new Map(), pendingMap = new Map(), bidirOptMap = new Map();
  const PRIMARY_CHART_IDS = ["v9ModelChart", "v9SubagentChart", "v9ProjectChart"];
  const OPTIONAL_CHART_IDS = ["v9CadenceChart", "v9WireScatterWrap"];
  const boundModelCharts = typeof WeakSet === "function" ? new WeakSet() : null;
  let layoutSyncRaf = 0, densityRaf = 0, syncingLayout = false, legendSoloModel = "", modelLabelToKey = {};
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "#2563EB");
  const isDarkTheme = () => String((typeof document !== "undefined" && (document?.documentElement?.dataset?.theme || document?.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const isHostMeasurable = (host) => Boolean(host && !host.closest?.("[hidden],.is-wlu-hidden") && host.clientWidth > 0 && host.clientHeight > 0);
  const isDeferredHost = (el) => Boolean(el && typeof el.closest === "function" && el.closest('[data-v9-below-fold="1"]'));
  const isLiveAuth = (st = V9.state) => V9.isLiveAuthenticated?.() ?? Boolean(st && !st.demoMode && (st.sessionUnlocked || st.passphrase));
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));

  function clearWatcher(map, id) { const u = map.get(id); if (typeof u === "function") u(); map.delete(id); }

  function disposeChartEntry(id) { const ex = chartMap.get(id); if (ex && !ex.isDisposed()) ex.dispose(); chartMap.delete(id); bidirOptMap.delete(id); clearWatcher(resizeMap, id); }
  function measureSizeDelta(host, chart) {
    const w = Math.round(host.clientWidth || 0), h = Math.round(host.clientHeight || 0);
    const cw = chart?.getWidth ? Math.round(chart.getWidth() || 0) : 0, ch = chart?.getHeight ? Math.round(chart.getHeight() || 0) : 0;
    return { w, h, mismatch: cw <= 0 || ch <= 0 || Math.abs(cw - w) > 1 || Math.abs(ch - h) > 1 };
  }
  function ensureChartSize(host, chart) {
    if (!chart || chart.isDisposed() || !isHostMeasurable(host)) return;
    const { w, h, mismatch } = measureSizeDelta(host, chart); if (mismatch) chart.resize({ width: w, height: h });
  }
  function scheduleLayoutSync() {
    if (layoutSyncRaf) return;
    layoutSyncRaf = requestAnimationFrame(() => { layoutSyncRaf = 0; if (V9.state.bundle) syncChartsOnLayout(V9.state.bundle); });
  }
  function bindHostWatcher(map, id, host, handler) {
    clearWatcher(map, id); if (!host) return;
    const ro = typeof window.ResizeObserver === "function" ? new window.ResizeObserver(handler) : null;
    if (ro) ro.observe(host); window.addEventListener("resize", handler);
    map.set(id, () => { if (ro) ro.disconnect(); window.removeEventListener("resize", handler); });
  }
  function watchUntilVisible(id, host) {
    bindHostWatcher(pendingMap, id, host, () => { if (host.isConnected !== false && isHostMeasurable(host)) { clearWatcher(pendingMap, id); scheduleLayoutSync(); } });
  }
  function attachResizeWatcher(id, host, chart) {
    bindHostWatcher(resizeMap, id, host, () => {
      if (!chart || chart.isDisposed() || host.isConnected === false || !isHostMeasurable(host)) return;
      const { w, h, mismatch } = measureSizeDelta(host, chart);
      if (mismatch) {
        chart.resize({ width: w, height: h });
        const bOpt = bidirOptMap.get(id);
        if (bOpt?.independentYSpan && V9.BidirectionalPlot?.syncBidirectionalGutters) { if (bOpt._bidirMeta) { bOpt._bidirMeta.chartWidthPx = w; bOpt._bidirMeta.heightPx = h; } V9.BidirectionalPlot.syncBidirectionalGutters(bOpt, w); chart.setOption({ grid: bOpt.grid, graphic: bOpt.graphic }, false); }
        if (V9.state.bundle) scheduleRealign();
      }
    });
  }

  function getOrInitChart(id) {
    const host = document.getElementById(id);
    if (!host || typeof window.echarts === "undefined") return null;
    if (!isHostMeasurable(host)) {
      disposeChartEntry(id);
      watchUntilVisible(id, host);
      return null;
    }
    clearWatcher(pendingMap, id);
    let chart = chartMap.get(id);
    if (chart && chart.getDom && chart.getDom() === host && !chart.isDisposed()) {
      ensureChartSize(host, chart); if (!resizeMap.has(id)) attachResizeWatcher(id, host, chart); return chart;
    }
    disposeChartEntry(id); chart = window.echarts.init(host, null, { renderer: "svg" });
    chartMap.set(id, chart); ensureChartSize(host, chart); attachResizeWatcher(id, host, chart);
    return chart;
  }

  function readThemeTokens() {
    const dark = isDarkTheme(), surface = readCss("--bg-surface", readCss("--v9-surface", dark ? "#0F172A" : "#FFFFFF"));
    return {
      text: readCss("--text-primary", dark ? "#F1F5F9" : "#0F172A"), sub: readCss("--text-secondary", dark ? "#CBD5E1" : "#334155"),
      muted: readCss("--text-muted", dark ? "#94A3B8" : "#475569"), grid: readCss("--border-hairline", dark ? "#1E293B" : "#E2E8F0"),
      spine: readCss("--border-strong", dark ? "#334155" : "#CBD5E1"), surface, seam: readCss("--v9-bar-seam", dark ? "#0F1624" : "#FFFFFF"), barSeam: readCss("--v9-bar-seam", surface),
      elev: readCss("--bg-elevated", dark ? "#1E293B" : "#F8FAFC"),
      danger: readCss("--v9-alert-brick", readCss("--status-danger", dark ? "#F87171" : "#B91C1C")),
      accent: readCss("--v9-accent-focus", readCss("--accent-primary", dark ? "#60A5FA" : "#2563EB")),
      heat1: readCss("--v9-heat-1", "#DBEAFE"), heat2: readCss("--v9-heat-2", "#93C5FD"),
      heat3: readCss("--v9-heat-3", "#2563EB"), heat4: readCss("--v9-heat-4", "#1E3A8A"),
      chart1: readCss("--v9-chart-1", dark ? "#60A5FA" : "#2563EB"), chart2: readCss("--v9-chart-2", dark ? "#2DD4BF" : "#0D9488"),
      chart3: readCss("--v9-chart-3", dark ? "#A78BFA" : "#6D28D9"),
    };
  }

  function isoWeekMonday(dayIso) {
    const parts = String(dayIso || "").split("-").map(Number);
    if (parts.length !== 3 || !Number.isFinite(parts[0])) return dayIso;
    const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    dt.setUTCDate(dt.getUTCDate() - ((dt.getUTCDay() + 6) % 7));
    return dt.toISOString().slice(0, 10);
  }

  function trimLeadingTrailingZeroBins(dates, layersObj, keys, keepEmpty = false) {
    const kList = Array.isArray(keys) ? keys : [], n = Array.isArray(dates) ? dates.length : 0;
    let first = -1, last = -1;
    for (let i = 0; i < n; i += 1) {
      let sum = 0;
      for (let j = 0; j < kList.length; j += 1) { const v = Number(layersObj?.[kList[j]]?.[i] || 0); if (Number.isFinite(v)) sum += v; }
      if (sum > 0) { if (first === -1) first = i; last = i; }
    }
    if (first === -1) {
      const keep = Boolean(keepEmpty) && n > 0 && n <= 35, out = {};
      kList.forEach((k) => { out[k] = keep ? (Array.isArray(layersObj?.[k]) ? layersObj[k].slice(0, n) : Array(n).fill(0)) : []; });
      return { dates: keep ? dates.slice() : [], layers: out };
    }
    const sliced = {};
    kList.forEach((k) => { sliced[k] = Array.isArray(layersObj?.[k]) ? layersObj[k].slice(first, last + 1) : []; });
    return { dates: dates.slice(first, last + 1), layers: sliced };
  }

  const toPlotW = (cw) => { const n = Number(cw || 0); return n > 0 ? (V9.PeriodGrid?.containerToPlotWidth ? V9.PeriodGrid.containerToPlotWidth(n) : Math.max(200, Math.round(n - 68))) : 0; };

  function binSeriesForDisplay(rawDates, layersObj, keys, keepEmpty = false, opts = {}) {
    const dates = Array.isArray(rawDates) ? rawDates : [];
    if (!dates.length) return { dates: [], layers: layersObj || {}, binNote: "" };
    const PG = V9.PeriodGrid;
    if (PG && typeof PG.binSeries === "function") {
      const st = V9.state || {}, tf = st.timeframe || "month", mode = st.mode || "to_date";
      const plotW = (Number(opts?.plotWidth) > 0 ? Number(opts.plotWidth) : 0) || (Number(opts?.containerWidth) > 0 ? toPlotW(opts.containerWidth) : 0) || PG.measureActivePlotWidth?.() || 0;
      const subDayAvailable = dates.some((d) => /(?:T|\s)\d{2}(?::\d{2})?$/.test(String(d || "")));
      const reqRes = (st.preferredResolution !== undefined ? st.preferredResolution : st.resolution) || PG.defaultResolutionFor(tf, mode, st.bundle, plotW);
      const effRes = PG.autoCoarsenResolution(tf, mode, reqRes, plotW, { bundle: st.bundle, offset: st.offset || 0, subDayAvailable });
      return PG.binSeries(dates, layersObj, keys, effRes, { keepEmpty, plotWidth: plotW });
    }
    const daySet = new Set();
    let hasHours = false;
    dates.forEach((d) => { const s = String(d || ""); if (/\s\d{2}:00$/.test(s)) hasHours = true; daySet.add(s.slice(0, 10)); });
    if (daySet.size <= 3 && hasHours) return { dates, layers: layersObj || {}, binNote: "1h" };
    const useWeeks = daySet.size > 420, bucketIdx = new Map(), outDates = [], outLayers = {};
    (keys || []).forEach((k) => { outLayers[k] = []; });
    dates.forEach((d, idx) => {
      const dayIso = String(d || "").slice(0, 10), bKey = useWeeks ? isoWeekMonday(dayIso) : dayIso;
      let bi = bucketIdx.get(bKey);
      if (bi === undefined) { bi = outDates.length; bucketIdx.set(bKey, bi); outDates.push(bKey); (keys || []).forEach((k) => outLayers[k].push(0)); }
      (keys || []).forEach((k) => { const arr = layersObj && layersObj[k]; if (Array.isArray(arr)) outLayers[k][bi] += Number(arr[idx] || 0); });
    });
    const trimmed = trimLeadingTrailingZeroBins(outDates, outLayers, keys, keepEmpty);
    return { dates: trimmed.dates, layers: trimmed.layers, binNote: useWeeks ? "weekly" : "daily" };
  }

  const shortenDisplayDate = (s) => String(s || "").replace(/^(\d{4})-(\d{2}-\d{2})(?=$|\s)/, "$2").replace(/^([A-Za-z]{3}\s+\d{1,2}),\s+\d{4}(?=$|\s)/, "$1").replace(/^(\d{1,2}\s+[A-Za-z]{3})\s+\d{4}(?=$|\s)/, "$1");
  function formatShortDateLabel(raw, shortAxis = true) {
    const s = String(raw || ""), isHr = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(s), isDay = /^\d{4}-\d{2}-\d{2}$/.test(s);
    if (!isHr && !isDay) return s;
    if (typeof V9.fmtDate === "function") {
      const dStr = String(V9.fmtDate(s.slice(0, 10)) || "").trim();
      if (dStr) {
        const dOut = shortAxis ? shortenDisplayDate(dStr) : dStr;
        if (!isHr) return dOut;
        const cStr = typeof V9.fmtClock === "function" ? (V9.fmtClock(`${s.slice(0, 10)}T${s.slice(11, 16)}:00`) || s.slice(11, 16)) : s.slice(11, 13);
        return `${dOut} ${cStr}`.trim();
      }
    }
    return isHr ? s.slice(5, 13) : s.slice(5);
  }

  function buildStackedSeriesList(keys, layersObj, labelsMap, colorsMap, soloKey, tokens) {
    const activeKeys = soloKey ? keys.filter((k) => k === soloKey) : keys;
    const fbCol = (i) => (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(i) : "#2563EB");
    const binCount = activeKeys.reduce((mx, k) => Math.max(mx, Array.isArray(layersObj?.[k]) ? layersObj[k].length : 0), 0);
    const tok = tokens && (tokens.barSeam || tokens.surface) ? tokens : readThemeTokens(), seam = tok.barSeam || tok.surface || (isDarkTheme() ? "#0F172A" : "#FFFFFF");
    const fbSeam = V9.UiShared?.resolveBarSeamStyle ? V9.UiShared.resolveBarSeamStyle(seam) : { borderColor: seam, borderWidth: 1 };
    const ds = V9.UiShared?.resolveBarDensityStyle ? V9.UiShared.resolveBarDensityStyle(seam, binCount, 28) : (fbSeam.borderWidth === 0 ? { ...fbSeam, borderRadius: 0, barMaxWidth: null, barCategoryGap: "0%", barGap: "0%" } : { ...fbSeam, borderRadius: binCount > 31 ? 0 : [1, 1, 0, 0], barMaxWidth: 28 });
    const layout = { ...(ds.barMaxWidth != null ? { barMaxWidth: ds.barMaxWidth } : {}), ...(ds.barCategoryGap !== undefined ? { barCategoryGap: ds.barCategoryGap } : {}), ...(ds.barGap !== undefined ? { barGap: ds.barGap } : {}) };
    return activeKeys.map((k, idx) => ({
      name: labelsMap[k] || k, type: "bar", stack: "total", large: true, ...layout, emphasis: { focus: "series" },
      itemStyle: { color: colorsMap[k] || fbCol(idx), borderColor: ds.borderColor, borderWidth: ds.borderWidth, borderRadius: ds.borderRadius },
      data: Array.isArray(layersObj[k]) ? layersObj[k] : [],
    }));
  }

  function sortStacked(list) {
    if (typeof V9.UiShared?.sortStackedSeriesLargestAtBottom === "function") return V9.UiShared.sortStackedSeriesLargestAtBottom(list);
    if (!Array.isArray(list)) return [];
    const sum = (s) => (Array.isArray(s?.data) ? s.data.reduce((a, v) => a + (Number(v) || 0), 0) : 0);
    const bars = list.filter((s) => s?.type === "bar").sort((a, b) => sum(b) - sum(a));
    let bi = 0;
    return list.map((s) => (s?.type === "bar" ? bars[bi++] : s));
  }
  const normModelLbl = (raw) => (typeof V9.UiShared?.normalizeModelLabel === "function" ? V9.UiShared.normalizeModelLabel(raw) : String(raw ?? ""));
  const resolveProjCol = (p, b, idx, rawList) => (p?.is_rollup ? (V9.ProjectPalette?.grayscaleColor?.() || V9.UiShared?.slateColor?.() || "#64748B") : (V9.ProjectPalette?.resolveProjectColor?.(b, p?.project_id || p, p, rawList) || (typeof V9.UiShared?.resolveProjectColor === "function" ? V9.UiShared.resolveProjectColor(p, b) : (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(p?.color_slot != null ? p.color_slot : idx) : "#2563EB"))));

  function makeStackedBarOption(dates, seriesList, unitLabel, t, widthPx) {
    const formatted = dates.map((d) => formatShortDateLabel(d, false)), axisFont = readCss("--font-mono", "monospace"), isCost = unitLabel === "USD", w = widthPx > 0 ? widthPx : 900, targetTicks = w < 440 ? 4 : w < 760 ? 6 : w < 1200 ? 9 : 12;
    const fmtVal = (v) => (isCost ? (typeof V9.fmtUsd === "function" ? V9.fmtUsd(v) : `$${Number(v || 0).toFixed(2)}`) : (typeof V9.fmtNum === "function" ? V9.fmtNum(v) : String(Math.round(Number(v || 0)))));
    return { animation: false, backgroundColor: "transparent", tooltip: { trigger: "axis", renderMode: "richText", axisPointer: { type: "shadow" }, confine: true, backgroundColor: t.elev, borderColor: t.spine, borderWidth: 1, valueFormatter: fmtVal, textStyle: { color: t.text, fontSize: sfs(12), fontFamily: axisFont } }, legend: { show: false }, grid: { left: 52, right: 16, top: 32, bottom: 28, containLabel: false }, xAxis: { type: "category", data: formatted, axisLine: { lineStyle: { color: t.spine } }, axisTick: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, hideOverlap: true, interval: formatted.length > targetTicks * 2 ? Math.max(1, Math.floor(formatted.length / targetTicks)) : "auto", formatter: shortenDisplayDate } }, yAxis: { type: "value", name: unitLabel, nameLocation: "end", nameGap: 12, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, splitNumber: 4, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, margin: 8, formatter: fmtVal }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } }, series: seriesList };
  }
  const isLivePeriodBundle = (b) => b?.live !== false && (!b?.period || (b.period.live !== false && Number(b.period.offset || 0) >= 0));
  const hasBinStamp = (tb) => Boolean(tb && typeof tb === "object" && (tb.start_iso ?? tb.end_iso ?? tb.bucket ?? tb.date ?? tb.ts ?? tb.epoch ?? tb.start_ts ?? tb.start_epoch ?? tb.end_epoch) != null);
  function extractExplicitBins(payload) {
    if (!payload || typeof payload !== "object") return null; let found = false;
    const mapEntry = (e) => { if (!e || typeof e !== "object") return e; const next = { ...e }; ["time_bins", "hourly_timeline", "daily_timeline"].forEach((f) => { if (Array.isArray(e[f])) { const k = e[f].filter(hasBinStamp); if (k.length) found = true; next[f] = k; } }); return next; };
    const out = { ...payload };
    if (payload.pools && typeof payload.pools === "object") out.pools = Object.fromEntries(Object.entries(payload.pools).filter(([, w]) => w && typeof w === "object").map(([pk, w]) => [pk, Object.fromEntries(Object.entries(w).map(([wk, e]) => [wk, mapEntry(e)]))]));
    if (payload.windows && typeof payload.windows === "object") out.windows = Object.fromEntries(Object.entries(payload.windows).map(([wk, l]) => [wk, Array.isArray(l) ? l.map(mapEntry) : l]));
    return found ? out : null;
  }
  function bindModelLegendSolo(chart) {
    if (!chart || typeof chart.on !== "function" || (boundModelCharts && boundModelCharts.has(chart))) return;
    if (boundModelCharts) boundModelCharts.add(chart);
    chart.on("legendselectchanged", (ev) => {
      const sel = (ev && ev.selected) || {}, allLbls = Object.keys(modelLabelToKey), active = allLbls.filter((lbl) => sel[lbl] === true), next = active.length === 1 && allLbls.length > 1 ? modelLabelToKey[active[0]] : "";
      if (next !== legendSoloModel) { legendSoloModel = next; const cur = V9.state?.bundle || null; if (cur && (isLivePeriodBundle(cur) || extractExplicitBins(V9.state?.quotaBinsCache))) renderModelChart(cur); }
    });
  }
  const MODEL_COLOR_FALLBACKS = [[/(^|_)carbon($|_)/, "--v9-g-1", "#2563EB", "#60A5FA"], [/(^|_)neon($|_)/, "--v9-g-2", "#0284C7", "#38BDF8"], [/(^|_)hydrogen($|_)/, "--v9-g-3", "#0D9488", "#2DD4BF"], [/(^|_)(claude_opus_5_5|opus)($|_)/, "--v9-p-1", "#6D28D9", "#A78BFA"], [/(^|_)(claude_sonnet_5_5|sonnet)($|_)/, "--v9-p-2", "#8B5CF6", "#C4B5FD"]];

  function resolveModelSeriesColor(modelKey, meta, stepIdx) {
    const keyStr = String(modelKey || meta?.model_key || meta?.key || "");
    const vendor = String(meta?.vendor_family ?? meta?.pool_key ?? meta?.pool ?? "");
    const isDep = Boolean(meta?.is_deprecated || meta?.deprecated || meta?.is_sunset || meta?.is_retired);
    const dark = isDarkTheme(), pick = (cssName, lightFb, darkFb) => readCss(cssName, dark ? darkFb : lightFb);
    if (isDep) return safeCol(typeof V9.getDeprecatedModelColor === "function" ? V9.getDeprecatedModelColor(keyStr, stepIdx) : pick("--v9-dep-0", "rgba(15, 23, 42, 0.26)", "rgba(203, 213, 225, 0.22)"));
    if (typeof V9.getModelColor === "function") return safeCol(V9.getModelColor(meta && (meta.model_key || meta.key) ? meta : keyStr, vendor, false));
    const keyNorm = keyStr.toLowerCase().replace(/[\s.-]+/g, "_");
    if (/(argon|flash_3_8|3_8_flash|gpt_oss|gemini_3_pro|gemini_3_flash|deprecated|retired)/.test(keyNorm)) return pick("--v9-dep-0", "rgba(15, 23, 42, 0.26)", "rgba(203, 213, 225, 0.22)");
    const hit = MODEL_COLOR_FALLBACKS.find(([re]) => re.test(keyNorm));
    if (hit) return pick(hit[1], hit[2], hit[3]);
    const vendorLow = vendor.toLowerCase();
    if (/(partner|claude|anthropic)/.test(vendorLow) || /(claude|opus|sonnet|haiku|anthropic|partner)/.test(keyNorm)) return pick("--v9-p-1", "#6D28D9", "#A78BFA");
    if (/(google|gemini)/.test(vendorLow) || /(gemini|google|flash|pro|ultra)/.test(keyNorm)) return pick("--v9-g-1", "#2563EB", "#60A5FA");
    return pick("--v9-sunset-muted", "#64748B", "#94A3B8");
  }

  const PARTNER_POOL_RE = /claude|partner|sonnet|opus|haiku|gpt|anthropic|openai/i;
  const isPartnerPool = (mk, meta) => {
    const ps = String(meta?.pool_key || meta?.pool || meta?.vendor_family || "");
    return ps ? /claude|partner|anthropic|openai/i.test(ps) : PARTNER_POOL_RE.test(String(mk || ""));
  };

  function buildCaretWeights(datesLen, mKeys, layers, mPools, modelRows, soloKey, useCost, useTok) {
    const totalKeys = soloKey ? [soloKey] : mKeys, slotTotals = [], slotPoolWeights = [], poolWeights = { google: 0, claude: 0 };
    for (let i = 0; i < datesLen; i += 1) {
      let tot = 0;
      const sw = { google: 0, claude: 0 };
      totalKeys.forEach((k) => { tot += Math.max(0, Number(layers?.[k]?.[i] || 0)); });
      mKeys.forEach((k) => { const v = Number(layers?.[k]?.[i] || 0); if (v > 0) sw[mPools[k] || "google"] += v; });
      slotTotals.push(tot); slotPoolWeights.push(sw);
    }
    modelRows.forEach((r) => {
      if (!r) return;
      const v = Number(useCost ? (r.est_cost_usd ?? r.cost_usd ?? r.window_cost_usd ?? r.cost_share_pct ?? 0) : (useTok ? (r.est_tokens ?? r.tokens ?? r.window_tokens ?? r.token_share_pct ?? 0) : (r.actual_calls ?? r.steps ?? r.window_steps ?? r.actual_pct ?? 0)));
      if (v > 0) poolWeights[isPartnerPool(r.model_key || r.key, r) ? "claude" : "google"] += v;
    });
    return { slotTotals, slotPoolWeights, poolWeights };
  }

  const sumArrPos = (a) => (Array.isArray(a) ? a.reduce((acc, v) => { const n = Number(v); return acc + (Number.isFinite(n) && n > 0 ? n : 0); }, 0) : 0);
  const calcActiveAvg = (list, n) => {
    let sum = 0, cnt = 0;
    for (let i = 0; i < n; i += 1) { let s0 = 0; list.forEach((s) => { const v = Number(s?.data?.[i]); if (Number.isFinite(v) && v > 0) s0 += v; }); if (s0 > 0) { sum += s0; cnt += 1; } }
    return cnt > 0 ? sum / cnt : 0;
  };
  function buildBidirOpt(BP, rawDates, keys, tokRaw, stpRaw, labelsMap, colorsMap, depMap, soloKey, keepEmpty, t, fullW, hostId) {
    const plotW = toPlotW(fullW), dLayers = {}, dKeys = [];
    keys.forEach((k) => { dLayers[`t:${k}`] = Array.isArray(tokRaw?.[k]) ? tokRaw[k] : []; dLayers[`s:${k}`] = Array.isArray(stpRaw?.[k]) ? stpRaw[k] : []; dKeys.push(`t:${k}`, `s:${k}`); });
    const binned = binSeriesForDisplay(rawDates, dLayers, dKeys, keepEmpty, { plotWidth: plotW });
    const bDates = binned.dates || [], labels = bDates.map((d) => formatShortDateLabel(d, true)), bucketMeta = bDates.map((d) => ({ label: formatShortDateLabel(d, false), rawDate: d }));
    const prefs = V9.WorkloadUnified?.getBidirPrefs?.() || V9.state?.bidirOpts || {}, hideDep = Boolean(prefs.hideDeprecated), mode = prefs.mode === "combined" ? "combined" : "by_model";
    const fbCol = (i) => (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(i) : "#2563EB"), effSolo = mode === "combined" ? "" : (soloKey || "");
    const orderedKeys = keys.map((k, idx) => ({ k, idx, dep: Boolean(depMap?.[k]), tok: sumArrPos(binned.layers?.[`t:${k}`]) })).sort((a, b) => (a.dep !== b.dep ? (a.dep ? 1 : -1) : (b.tok - a.tok || a.idx - b.idx)));
    const mk = (pfx) => orderedKeys.map(({ k, idx, dep }) => ({ key: k, name: labelsMap[k] || k, color: colorsMap[k] || fbCol(idx), data: binned.layers?.[`${pfx}:${k}`] || [], deprecated: dep }));
    const tokS = mk("t"), stpS = mk("s"), vis = (a) => a.filter((s) => (!hideDep || !s.deprecated) && (!effSolo || s.key === effSolo));
    const host = document.getElementById(hostId), hPx = host && host.clientHeight > 0 ? Math.round(host.clientHeight) : 0;
    const opt = BP.buildOption({ labels, bucketMeta, tokensSeries: tokS, stepsSeries: stpS, mode, showAvg: prefs.showAvg !== false, hideDeprecated: hideDep, soloKey: soloKey || "", activeAvgTokens: calcActiveAvg(vis(tokS), bDates.length), activeAvgSteps: calcActiveAvg(vis(stpS), bDates.length), chartWidthPx: fullW, heightPx: hPx, dark: isDarkTheme(), cssTokens: { surface: t.surface, text: t.text, muted: t.muted, gridLine: t.grid, spine: t.spine, accent: t.accent, accent2: t.chart2 } });
    opt._rawDates = bDates; opt._binned = binned;
    return opt;
  }
  function attachModelQuotaCaret(optModel, b, mKeys, mPools, modelRows, effectiveSolo, isLivePeriod, t, fullW, layersForW, useTokW, datesRef, binned, BP) {
    const st = (V9.state = V9.state || {}), QC = V9.QuotaCaret; if (!QC) return;
    QC.bindCaretToggle?.(() => { if (st.bundle) renderModelChart(st.bundle); });
    const explicitBins = isLivePeriod ? null : extractExplicitBins(st.quotaBinsCache), cw = buildCaretWeights(datesRef.length, mKeys, layersForW, mPools, modelRows, effectiveSolo, false, useTokW);
    const hideDots = Boolean(binned.hideDots || V9.PeriodGrid?.shouldHideDotsForBars?.(datesRef.length, toPlotW(fullW)));
    const overlay = (isLivePeriod || explicitBins) ? QC.buildChartOverlay?.(datesRef, t, { soloModel: effectiveSolo, bundle: b, stepHours: binned.stepHours || (binned.binNote === "1h" ? 1 : 24), hideDots, isLivePeriod, ...cw, ...(explicitBins ? { binsPayload: explicitBins } : {}) }) : null;
    if (overlay && overlay.rightYAxis && overlay.scatterSeries) {
      if (BP) { optModel.yAxis.push({ ...overlay.rightYAxis, gridIndex: 0 }); optModel.series.push({ ...overlay.scatterSeries, xAxisIndex: 0, yAxisIndex: 2, _bidirRole: "overlay" }); if (optModel._bidirMeta) optModel._bidirMeta.hasOverlay = true; BP.syncBidirectionalGutters(optModel, fullW); }
      else { optModel.yAxis = [optModel.yAxis, overlay.rightYAxis]; optModel.series.push(overlay.scatterSeries); optModel.grid.right = Math.max(Number(optModel.grid?.right || 16), 44); }
    } else if (isLivePeriod && !st.demoMode && !st.quotaBinsCache && st.modelCaretMode !== "off" && isLiveAuth(st)) {
      QC.fetchQuotaBins?.(false, () => { const cur = st.bundle || null; if (cur && isLivePeriodBundle(cur) && (!st.surfaceView || st.surfaceView === "analytics")) renderModelChart(cur); });
    }
  }
  function buildModelChartOption(b, metric, t, fullW, unit, BP) {
    const st = (V9.state = V9.state || {}), useTok = metric === "tokens", isLivePeriod = isLivePeriodBundle(b);
    const mSeries = b.model_series || {}, mKeys = mSeries.keys || [], modelRows = [b.model_usage_vs_target, b.model_balance, b.model_breakdown, b.project_scope?.model_breakdown].find((a) => Array.isArray(a) && a.length) || [];
    const mLabels = {}, mColors = {}, lblToKey = {}, mPools = {}, mDep = {};
    mKeys.forEach((k, idx) => { const meta = modelRows.find((m) => m && (m.model_key === k || m.key === k)), rawLbl = meta ? (meta.label || meta.short_label || k) : k; mLabels[k] = normModelLbl(rawLbl) || rawLbl; mColors[k] = resolveModelSeriesColor(k, meta, idx); lblToKey[mLabels[k]] = k; mPools[k] = isPartnerPool(k, meta) ? "claude" : "google"; mDep[k] = Boolean(meta?.is_deprecated || meta?.deprecated || meta?.is_sunset || meta?.is_retired); });
    modelLabelToKey = lblToKey;
    if (st.soloModel && !mKeys.includes(st.soloModel)) st.soloModel = "";
    if (legendSoloModel && !mKeys.includes(legendSoloModel)) legendSoloModel = "";
    const effectiveSolo = st.soloModel || legendSoloModel;
    if (BP?.buildOption) {
      const optM = buildBidirOpt(BP, mSeries.dates || [], mKeys, mSeries.token_layers || {}, mSeries.layers || {}, mLabels, mColors, mDep, effectiveSolo, Boolean(b?.project_scope), t, fullW, "v9ModelChart");
      const tL = {}, sL = {}; mKeys.forEach((k) => { tL[k] = optM._binned.layers?.[`t:${k}`] || []; sL[k] = optM._binned.layers?.[`s:${k}`] || []; });
      const hasTok = mKeys.some((k) => sumArrPos(tL[k]) > 0);
      attachModelQuotaCaret(optM, b, mKeys, mPools, modelRows, effectiveSolo, isLivePeriod, t, fullW, hasTok ? tL : sL, hasTok, optM._rawDates, optM._binned, BP);
      delete optM._binned; return optM;
    }
    const mRawLayers = useTok ? (mSeries.token_layers || mSeries.layers || {}) : (mSeries.layers || {}), mBinned = binSeriesForDisplay(mSeries.dates || [], mRawLayers, mKeys, Boolean(b?.project_scope), { plotWidth: toPlotW(fullW) });
    const optModel = makeStackedBarOption(mBinned.dates, buildStackedSeriesList(mKeys, mBinned.layers, mLabels, mColors, st.soloModel, t), unit, t, fullW); optModel.yUnit = `model_${unit}`;
    attachModelQuotaCaret(optModel, b, mKeys, mPools, modelRows, effectiveSolo, isLivePeriod, t, fullW, mBinned.layers, useTok, mBinned.dates, mBinned, null);
    optModel.series = sortStacked(optModel.series); return optModel;
  }
  function buildPrimaryDailyOptions(b, metric, t, fullW) {
    const st = (V9.state = V9.state || {}), BP = V9.BidirectionalPlot?.buildOption ? V9.BidirectionalPlot : null, useTok = !BP && metric === "tokens", unit = useTok ? "tokens" : "steps", plotW = toPlotW(fullW);
    const mDates = (b.model_series && b.model_series.dates) || [], optModel = buildModelChartOption(b, metric, t, fullW, unit, BP);
    const sSeries = b.subagent_series || {}, sKeys = sSeries.keys || [], sColors = {}, subMeta = {}, normRole = (r) => (typeof V9.resolveCanonicalRole === "function" ? (V9.resolveCanonicalRole(r) || r) : r);
    (b.subagent_list || b.project_scope?.subagent_list || []).forEach((item) => { if (item && item.role) { const rk = normRole(item.role); if (!subMeta[rk] || item.role === rk) subMeta[rk] = item; } });
    sKeys.forEach((k, idx) => { sColors[k] = typeof V9.getRolePoolColor === "function" ? V9.getRolePoolColor(subMeta[normRole(k)] || subMeta[k] || k) : (V9.getSeriesColor ? V9.getSeriesColor(idx) : "#2563EB"); });
    if (st.soloSubagent && !sKeys.includes(st.soloSubagent)) st.soloSubagent = "";
    let optSub, optProj;
    if (BP) {
      optSub = buildBidirOpt(BP, sSeries.dates || mDates, sKeys, sSeries.token_layers || {}, sSeries.layers || {}, {}, sColors, {}, st.soloSubagent, Boolean(b?.project_scope), t, fullW, "v9SubagentChart"); delete optSub._binned;
      if (b.project_scope && b.project_sessions_series) {
        const pss = b.project_sessions_series, keys = pss.keys || [], lbls = pss.labels || {}, cMap = pss.colors || {}, sPools = pss.session_pools || {}, dLbl = {}, cols = {}, sMap = new Map();
        (pss.sessions || []).forEach((s) => { if (s?.conversation_id) sMap.set(s.conversation_id, s); if (s?.session_id) sMap.set(s.session_id, s); });
        keys.forEach((k, idx) => { const f = String(lbls[k] || k); dLbl[k] = f.length > 26 ? `${f.slice(0, 24)}..` : f; cols[k] = k === "__other_sessions__" ? "#94A3B8" : (typeof V9.getSessionPoolColor === "function" ? V9.getSessionPoolColor(sPools[k] ? { dominant_pool: sPools[k] } : (sMap.get(k) || { dominant_pool: "google" }), idx) : V9.getSeriesColor(cMap[k] !== undefined ? cMap[k] : idx)); });
        optProj = buildBidirOpt(BP, pss.dates || mDates, keys, pss.token_layers || {}, pss.layers || {}, dLbl, cols, {}, st.soloProject && keys.includes(st.soloProject) ? st.soloProject : "", true, t, fullW, "v9ProjectChart"); delete optProj._binned;
      } else {
        const pHier = b.project_hierarchy || {}, oth = pHier.other_projects, hasAny = (p) => (Array.isArray(p?.steps_series) && p.steps_series.some((v) => Number(v || 0) > 0)) || (Array.isArray(p?.tokens_series) && p.tokens_series.some((v) => Number(v || 0) > 0));
        const rawProjs = [...(pHier.top_projects || []), ...(Array.isArray(oth) ? oth : (Array.isArray(oth?.projects) && oth.projects.some((p) => !p?.is_rollup && (Array.isArray(p?.steps_series) || Array.isArray(p?.tokens_series))) ? oth.projects.filter((p) => p && !p.is_rollup) : (oth && typeof oth === "object" ? [oth] : [])))];
        const pKeys = [], pLabels = {}, pColors = {}, pTok = {}, pStp = {};
        rawProjs.forEach((p, idx) => { if (!p || !p.project_id || pStp[p.project_id] || (p.is_rollup && !hasAny(p)) || (!Array.isArray(p.steps_series) && !Array.isArray(p.tokens_series))) return; pKeys.push(p.project_id); pLabels[p.project_id] = p.project_name || p.project_id; pColors[p.project_id] = resolveProjCol(p, b, idx, rawProjs); pTok[p.project_id] = Array.isArray(p.tokens_series) ? p.tokens_series : []; pStp[p.project_id] = Array.isArray(p.steps_series) ? p.steps_series : []; });
        optProj = buildBidirOpt(BP, pHier.dates || mDates, pKeys, pTok, pStp, pLabels, pColors, {}, st.soloProject && pKeys.includes(st.soloProject) ? st.soloProject : "", false, t, fullW, "v9ProjectChart"); delete optProj._binned;
      }
    } else {
      const sBinned = binSeriesForDisplay(sSeries.dates || mDates, useTok ? (sSeries.token_layers || sSeries.layers || {}) : (sSeries.layers || {}), sKeys, Boolean(b?.project_scope), { plotWidth: plotW });
      optSub = makeStackedBarOption(sBinned.dates, sortStacked(buildStackedSeriesList(sKeys, sBinned.layers, {}, sColors, st.soloSubagent, t)), unit, t, fullW); optSub.yUnit = `subagent_${unit}`;
      if (b.project_scope && b.project_sessions_series && V9.ProjectView?.buildProjectSessionsChartOption) { optProj = V9.ProjectView.buildProjectSessionsChartOption(b, metric, t, fullW, { makeStackedBarOption, binSeriesForDisplay: (d, l, k, ke, o) => binSeriesForDisplay(d, l, k, ke, { plotWidth: plotW, ...(o || {}) }), buildStackedSeriesList }); if (Array.isArray(optProj?.series)) optProj.series = sortStacked(optProj.series); }
      else {
        const pHier = b.project_hierarchy || {}, oth = pHier.other_projects, getArr = (p) => (useTok ? p?.tokens_series : p?.steps_series);
        const rawProjs = [...(pHier.top_projects || []), ...(Array.isArray(oth) ? oth : (Array.isArray(oth?.projects) && oth.projects.some((p) => !p?.is_rollup && Array.isArray(getArr(p))) ? oth.projects.filter((p) => p && !p.is_rollup) : (oth && typeof oth === "object" ? [oth] : [])))];
        const pKeys = [], pLabels = {}, pColors = {}, pRawLayers = {};
        rawProjs.forEach((p, idx) => { const arr = getArr(p); if (!p || !p.project_id || pRawLayers[p.project_id] || !Array.isArray(arr) || (p.is_rollup && !arr.some((v) => Number(v || 0) > 0))) return; pKeys.push(p.project_id); pLabels[p.project_id] = p.project_name || p.project_id; pColors[p.project_id] = resolveProjCol(p, b, idx, rawProjs); pRawLayers[p.project_id] = arr; });
        const pBinned = binSeriesForDisplay(pHier.dates || mDates, pRawLayers, pKeys, false, { plotWidth: plotW });
        optProj = makeStackedBarOption(pBinned.dates, sortStacked(buildStackedSeriesList(pKeys, pBinned.layers, pLabels, pColors, "", t)), unit, t, fullW); optProj.yUnit = `project_${unit}`;
      }
    }
    const wu = V9.WorkloadUnified?.applyDifficultyToChart ? V9.WorkloadUnified : null;
    if (!wu) return [optModel, optSub, optProj];
    return [wu.applyDifficultyToChart("models", optModel, b, BP ? null : metric, t, fullW), wu.applyDifficultyToChart("subagents", optSub, b, BP ? null : metric, t, fullW), wu.applyDifficultyToChart(b.project_scope ? "sessions" : "projects", optProj, b, BP ? null : metric, t, fullW)];
  }

  function buildWireScatterOption(b, t, cardW) {
    if (V9.WireCard?.buildWireOption) return V9.WireCard.buildWireOption(b, t, cardW);
    if (V9.WireCard?.buildWireScatterOption) return V9.WireCard.buildWireScatterOption(b, t, cardW);
    const wt = b.wire_telemetry || {}, calls = (Array.isArray(wt.window_calls) && wt.window_calls.length) ? wt.window_calls : (Array.isArray(wt.recent_calls) ? wt.recent_calls : []);
    if (!calls.length) return { warmupCount: 0, opt: null };
    const HS_RE = /^(?:\[rpc:)?(?:prompts\/list|resources\/list|tools\/list|initialize|notifications\/|ping(?=$|[\]\s:]))/i;
    const isHs = (c) => Boolean(c && typeof c === "object" && (c.is_handshake === true || c.isHandshake === true || [c.rpc, c.tool, c.subtool, c.method, c.server].some((f) => { const s = String(f ?? "").trim(); return s === "-" || HS_RE.test(s); })));
    const xMin = V9.WireTime && typeof V9.WireTime.resolveMsFloor === "function" ? V9.WireTime.resolveMsFloor(calls) : (calls.some((c) => { if (!c || typeof c !== "object" || isHs(c)) return false; const raw = c.duration_ms ?? c.ms ?? c.latency_ms; if (raw == null || typeof raw === "boolean" || (typeof raw === "string" && raw.trim() === "")) return false; const v = Number(raw); return Number.isFinite(v) && v > 0 && v < 0.95; }) ? 0.2 : 1);
    const n = calls.length, isLarge = n >= 600, symSz = n > 2000 ? 4 : (n > 500 ? 5.5 : 9), narrow = Number(cardW || 600) < 480, axisFont = readCss("--font-mono", "monospace");
    const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
    const blueCol = t.chart1 || (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(0) : "#2563EB"), tealCol = t.chart2 || (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(1) : "#0D9488");
    const pts = [], idePts = [], webPts = [], overPts = []; let maxKb = 0;
    const num = (x) => (typeof x === "number" ? x : (typeof x === "string" && x.trim() !== "" ? Number(x) : NaN));
    for (let i = 0; i < n; i += 1) {
      const c = calls[i], r0 = num(c?.duration_ms ?? c?.ms ?? c?.latency_ms), rawMs = Number.isFinite(r0) ? Math.max(0, r0) : xMin, ms = Math.max(xMin, rawMs), bVal = num(c?.bytes), kVal = num(c?.kb ?? c?.bytes_kb), kb = (Number.isFinite(bVal) && bVal >= 0) ? bVal / 1024 : (Number.isFinite(kVal) && kVal >= 0 ? kVal : 0);
      if (kb > maxKb) maxKb = kb;
      const prod = String(c?.product || c?.client || ""), isWeb = /(?:web|cloud|gemini)/i.test(prod) && !/antigravity|\bide\b/i.test(prod), product = prod ? (isWeb ? "Gemini Web / Cloud" : (/antigravity|\bide\b/i.test(prod) ? "Antigravity IDE" : prod)) : "MCP Client";
      const col = isWeb ? tealCol : blueCol, overCap = isWeb && (c?.under_20kb_budget === false || kb > 20), tool = c?.tool || c?.rpc || "rpc";
      if (!isLarge) pts.push({ value: [ms, kb, rawMs], tool, product, itemStyle: overCap ? { color: col, borderColor: t.danger, borderWidth: 1.5 } : { color: col } });
      else { (isWeb ? webPts : idePts).push({ value: [ms, kb, rawMs], tool, product }); if (overCap) overPts.push({ value: [ms, kb, rawMs], tool, product, itemStyle: { color: col, borderColor: t.danger, borderWidth: 1.5 } }); }
    }
    const showCap = maxKb >= 14, yRaw = showCap ? Math.max(22, Math.ceil(maxKb * 1.15)) : (maxKb > 0 ? Math.max(0.1, maxKb * 1.15) : 1), yBase = yRaw / 6, yPow = 10 ** Math.floor(Math.log10(yBase || 1)), yF = yBase / yPow, yStep = (yF > 5 ? 10 : yF > 2 ? 5 : yF > 1 ? 2 : 1) * yPow;
    const ySc = window.QuietSvgLayout?.niceScale125 ? window.QuietSvgLayout.niceScale125(0, yRaw, { targetTicks: 7, includeZero: true }) : { max: Number((Math.ceil(yRaw / yStep - 1e-9) * yStep).toFixed(10)), step: Number(yStep.toFixed(10)) };
    const capLine = showCap ? { silent: true, symbol: "none", lineStyle: { color: t.danger, type: "dashed", width: 1.4 }, data: [{ yAxis: 20, label: { formatter: "20 KB cap", position: "insideEndTop", distance: 6, color: t.danger, fontSize: sfs(11), fontWeight: 600, backgroundColor: t.surface, borderColor: t.danger, borderWidth: 1, padding: [2, 6], borderRadius: 3, textBorderColor: t.surface, textBorderWidth: 3 } }] } : undefined;
    const wireSeries = isLarge ? { name: "Antigravity IDE", type: "scatter", symbolSize: symSz, large: true, largeThreshold: 600, progressive: 0, itemStyle: { color: blueCol }, data: idePts, ...(capLine ? { markLine: capLine } : {}) } : { type: "scatter", symbolSize: symSz, large: false, largeThreshold: 600, progressive: 0, data: pts, ...(capLine ? { markLine: capLine } : {}) };
    return { warmupCount: n, opt: { animation: false, independentXSpan: true, yUnit: "wire_kb", backgroundColor: "transparent", legend: { show: true, top: 2, right: 12, itemWidth: 8, itemHeight: 8, icon: "circle", selectedMode: false, textStyle: { color: t.sub, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont }, data: ["Antigravity IDE", "Gemini Web / Cloud"] }, tooltip: { trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: sfs(12) }, formatter: (p) => { const d = p?.data || {}, v = Array.isArray(d) ? d : (Array.isArray(d.value) ? d.value : [xMin, 0]), msR = Number(d.rawMs ?? v[2] ?? v[0] ?? 0), msV = Number.isFinite(msR) ? Math.max(0, msR) : 0, msTxt = msV < 100 ? Number(msV.toFixed(2)) : Math.round(msV); return `<strong>${esc(d.tool || v[3] || "rpc")}</strong><br>${esc(d.product || v[4] || "MCP Client")}<br>${Number(v[1] || 0).toFixed(2)} KB \u00b7 ${msTxt} ms`; } }, grid: { left: narrow ? 48 : 54, right: narrow ? 42 : 44, top: 34, bottom: 44, containLabel: false }, xAxis: { type: "log", name: "latency", nameLocation: "middle", nameGap: 24, min: xMin, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { lineStyle: { color: t.spine } }, axisLabel: { color: t.muted, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont, hideOverlap: true, formatter: (v) => { const n0 = Number(v || 0); return n0 >= 1000 ? `${Number((n0 / 1000).toFixed(2))}s` : (n0 > 0 && n0 < 1 ? (xMin < 1 ? `${Number(n0.toFixed(2))}ms` : "") : (n0 <= 0 ? "0" : `${Math.round(n0)}ms`)); } }, splitLine: { show: false } }, yAxis: { type: "value", name: "KB", nameGap: 12, min: 0, max: ySc.max, interval: ySc.step, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, margin: 8, hideOverlap: true }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } }, series: isLarge ? [wireSeries, { name: "Gemini Web / Cloud", type: "scatter", symbolSize: symSz, large: true, largeThreshold: 600, progressive: 0, itemStyle: { color: tealCol }, data: webPts }, ...(overPts.length ? [{ type: "scatter", symbolSize: Math.max(symSz + 2, 6), data: overPts, z: 4 }] : [])] : [wireSeries, { name: "Antigravity IDE", type: "scatter", data: [], itemStyle: { color: blueCol }, silent: true, tooltip: { show: false } }, { name: "Gemini Web / Cloud", type: "scatter", data: [], itemStyle: { color: tealCol }, silent: true, tooltip: { show: false } }] } };
  }

  let alignTimer = null;
  function scheduleRealign() {
    clearTimeout(alignTimer);
    alignTimer = setTimeout(() => { if (V9.state?.bundle && (!V9.state.cockpitView || V9.state.cockpitView === "analytics") && (!V9.state.surfaceView || V9.state.surfaceView === "analytics")) renderAllCharts(V9.state.bundle); }, 60);
  }
  function syncSecondaryAlignmentDom(isTwoUp) {
    const pairs = [document.getElementById("v9SecondaryPair"), document.getElementById("v9BillingSecondaryPair")].filter(Boolean), cadCard = document.getElementById("v9CadenceCard"), billCard = document.getElementById("v9BillingCard");
    if (isTwoUp) { pairs.forEach((p) => p.setAttribute("data-plot-align", "secondary-row")); cadCard?.removeAttribute("data-plot-align"); billCard?.removeAttribute("data-plot-align"); }
    else { pairs.forEach((p) => p.removeAttribute("data-plot-align")); cadCard?.setAttribute("data-plot-align", "cadence-solo"); billCard?.setAttribute("data-plot-align", "eff-solo"); }
  }
  function disposeOrRenderHost(hostId, opt, emptyMsg) {
    const host = document.getElementById(hostId);
    if (!host) return;
    const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s ?? ""));
    if (!opt) { disposeChartEntry(hostId); clearWatcher(pendingMap, hostId); host.innerHTML = `<div class="v9-warmup-box">${esc(emptyMsg)}</div>`; return; }
    if (host.querySelector(".v9-warmup-box")) host.innerHTML = "";
    const ch = getOrInitChart(hostId);
    if (ch) { if (isHostMeasurable(host)) ensureChartSize(host, ch); ch.setOption(opt, true); }
  }
  function highlightSeries(chartId, seriesName, on) {
    const ch = chartMap.get(chartId);
    if (!ch || ch.isDisposed() || !seriesName) return;
    ch.dispatchAction({ type: on ? "highlight" : "downplay", seriesName });
  }
  function mountPrimaryOptions(b, tokens, widthPx) {
    const t = tokens || readThemeTokens(), host1 = PRIMARY_CHART_IDS.map((id) => document.getElementById(id)).find((h) => isHostMeasurable(h)) || document.getElementById("v9ModelChart");
    const fullW = widthPx || Math.max(280, Math.round((host1 && host1.clientWidth) || (window.innerWidth - 48)));
    const opts = buildPrimaryDailyOptions(b, null, t, fullW), legacy = opts.filter((o) => o && !o.independentYSpan), BP = V9.BidirectionalPlot;
    if (legacy.length && window.QuietEChartsDefaults?.alignSharedAxes) window.QuietEChartsDefaults.alignSharedAxes(legacy, { containerWidth: window.innerWidth });
    [["v9ModelChart", opts[0]], ["v9SubagentChart", opts[1]], ["v9ProjectChart", opts[2]]].forEach(([id, opt]) => {
      const host = document.getElementById(id), ch = getOrInitChart(id); if (!opt) { bidirOptMap.delete(id); return; }
      if (opt.independentYSpan && BP?.syncBidirectionalGutters) {
        const w = isHostMeasurable(host) ? Math.round(host.clientWidth) : fullW;
        if (opt._bidirMeta && isHostMeasurable(host) && host.clientHeight > 0) opt._bidirMeta.heightPx = Math.round(host.clientHeight);
        BP.syncBidirectionalGutters(opt, w); bidirOptMap.set(id, opt);
      } else bidirOptMap.delete(id);
      if (ch) { if (id === "v9ModelChart") bindModelLegendSolo(ch); if (isHostMeasurable(host)) ensureChartSize(host, ch); ch.setOption(opt, true); }
    });
    return { t, fullW, optModel: opts[0] };
  }
  const renderModelChart = (b) => (b ? mountPrimaryOptions(b, readThemeTokens(), 0).optModel : null);
  function renderWireChart(b, tokens, cardW) {
    const wireHost = document.getElementById("v9WireScatterWrap");
    if (!b || isDeferredHost(wireHost)) return null;
    const t = tokens || readThemeTokens(), host1 = document.getElementById("v9ModelChart");
    const fullW = cardW || Math.max(280, Math.round((wireHost && wireHost.clientWidth) || (host1 && host1.clientWidth) || (window.innerWidth - 48)));
    const wirePkg = buildWireScatterOption(b, t, fullW);
    disposeOrRenderHost("v9WireScatterWrap", wirePkg.opt, wirePkg.emptyMsg || "Warming up \u2014 0 samples collected");
    return wirePkg;
  }
  function resolveCadenceAutoText(hh, b) {
    const CR = V9.CadenceRhythm || window?.V9CadenceRhythm;
    if (CR?.computeAutoSummaryText) return CR.computeAutoSummaryText(CR.resolveModeData ? CR.resolveModeData(hh, b) : hh);
    const raw = Number(hh?.automated_pct ?? 0);
    return `${Number.isFinite(raw) && raw > 0 ? Math.min(100, Math.round(raw)) : 0}% automated`;
  }
  function resolveCadencePkg(b, t, cadW) {
    const CL = V9.CadenceLinear, hh = b?.hourly_horizons;
    if (CL?.buildOption && hh && typeof hh === "object") {
      const cp = V9.WorkloadUnified?.getCadencePrefs?.() || V9.state?.cadenceOpts || {};
      const mRows = [b.model_usage_vs_target, b.model_balance, b.model_breakdown].find((a) => Array.isArray(a) && a.length) || [], cmap = {};
      Object.keys(hh.by_model || {}).forEach((k, i) => { cmap[k] = resolveModelSeriesColor(k, mRows.find((r) => r && (r.model_key === k || r.key === k)), i); });
      const days = Number(hh.active_days_count || 0), baseSub = `Tokens \u2191 \u00b7 Steps \u2193 \u00b7 00h\u201323h${days > 0 ? ` \u00b7 ${days}d` : ""}`;
      const autoTxt = resolveCadenceAutoText(hh, b), subNote = autoTxt && !/\bautomated\b/i.test(baseSub) ? `${baseSub} \u00b7 ${autoTxt}` : baseSub;
      return { opt: CL.buildOption(hh, { ...cp, bundle: b, chartWidthPx: cadW, dark: isDarkTheme(), modelColorMap: cmap }), subNote, footNote: "" };
    }
    return V9.Billing ? V9.Billing.buildCadenceWhiskerOption(b, "steps", t, cadW, { bundle: b }) : { opt: null, subNote: "", footNote: "" };
  }
  function renderAllCharts(b) {
    if (!b) { V9.Burndown?.dispose?.(); return; }
    const { t, fullW } = mountPrimaryOptions(b, readThemeTokens(), 0);
    const cadHost = document.getElementById("v9CadenceChart"), isTwoUp = window.innerWidth >= 1100;
    syncSecondaryAlignmentDom(isTwoUp);
    if (!isDeferredHost(cadHost)) {
      const cadW = Math.max(260, Math.round((cadHost && cadHost.clientWidth) || (isTwoUp ? fullW / 2 : fullW)));
      const cadPkg = resolveCadencePkg(b, t, cadW);
      disposeOrRenderHost("v9CadenceChart", cadPkg.opt, "Hourly activity breakdown unavailable");
      const cadSub = document.getElementById("v9CadenceSub"), cadFoot = document.getElementById("v9CadenceFoot");
      if (cadSub) cadSub.textContent = cadPkg.subNote;
      if (cadFoot) { const foot = cadPkg.footNote || ""; cadFoot.textContent = foot; cadFoot.hidden = !foot; cadFoot.classList?.toggle?.("hidden", !foot); }
      V9.WorkloadUnified?.syncCadenceCard?.(b);
    }
    renderWireChart(b, t, fullW); V9.Burndown?.renderBurndown?.(b);
  }
  function hostNeedsSync(id, optional) {
    const host = document.getElementById(id);
    if (!isHostMeasurable(host) || (optional && isDeferredHost(host))) return false;
    if (optional && host.querySelector(".v9-warmup-box") && !pendingMap.has(id)) return false;
    const ch = chartMap.get(id);
    if (!ch || ch.isDisposed() || (ch.getDom && ch.getDom() !== host)) return true;
    return measureSizeDelta(host, ch).mismatch;
  }
  function syncChartsOnLayout(b) {
    if (!b || (V9.state?.cockpitView && V9.state.cockpitView !== "analytics") || (V9.state?.surfaceView && V9.state.surfaceView !== "analytics") || syncingLayout) return;
    if (layoutSyncRaf) { cancelAnimationFrame(layoutSyncRaf); layoutSyncRaf = 0; }
    if (!PRIMARY_CHART_IDS.some((id) => hostNeedsSync(id, false)) && !OPTIONAL_CHART_IDS.some((id) => hostNeedsSync(id, true))) return;
    try { syncingLayout = true; renderAllCharts(b); } finally { syncingLayout = false; }
  }
  function disposeAll() {
    clearTimeout(alignTimer);
    if (layoutSyncRaf) { cancelAnimationFrame(layoutSyncRaf); layoutSyncRaf = 0; } if (densityRaf && typeof cancelAnimationFrame === "function") { cancelAnimationFrame(densityRaf); densityRaf = 0; }
    legendSoloModel = ""; modelLabelToKey = {}; bidirOptMap.clear(); V9.QuotaCaret?.clearCache?.();
    [pendingMap, resizeMap].forEach((m) => { m.forEach((fn) => { if (typeof fn === "function") fn(); }); m.clear(); });
    chartMap.forEach((c) => { if (c && !c.isDisposed()) c.dispose(); });
    chartMap.clear(); V9.Burndown?.dispose?.();
  }

  const isAnalyticsActive = () => Boolean(V9.state?.bundle && (!V9.state.cockpitView || V9.state.cockpitView === "analytics") && (!V9.state.surfaceView || V9.state.surfaceView === "analytics"));
  const runDensityRealign = () => { densityRaf = 0; if (!isAnalyticsActive()) return; try { renderAllCharts(V9.state.bundle); } catch (_e) {} };
  if (window && typeof window.addEventListener === "function" && V9._v9ChartsListenersWin !== window) {
    V9._v9ChartsListenersWin = window;
    window.addEventListener("v9-palette-changed", () => { if (isAnalyticsActive()) scheduleRealign(); });
    window.addEventListener("v9-density-changed", () => { const raf = typeof window.requestAnimationFrame === "function" ? window.requestAnimationFrame.bind(window) : (typeof requestAnimationFrame === "function" ? requestAnimationFrame : null); if (densityRaf) return; let ran = false; if (!raf) { runDensityRealign(); return; } try { densityRaf = raf(() => { ran = true; runDensityRealign(); }); if (ran) densityRaf = 0; } catch (_e) { densityRaf = 0; } });
  }

  V9.Charts = { renderAllCharts, renderModelChart, renderWireChart, syncChartsOnLayout, disposeAll, scheduleRealign, highlightSeries, readThemeTokens, extractExplicitBins, binSeriesForDisplay, trimLeadingTrailingZeroBins, buildPrimaryDailyOptions, formatShortDateLabel };
})();
