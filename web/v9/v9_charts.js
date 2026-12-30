/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- 1-Col Daily ECharts Spine Stack, >=1100px Secondary Pair & Full-Width Wire */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const chartMap = new Map(), resizeMap = new Map(), pendingMap = new Map();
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

  function disposeChartEntry(id) { const ex = chartMap.get(id); if (ex && !ex.isDisposed()) ex.dispose(); chartMap.delete(id); clearWatcher(resizeMap, id); }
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
      if (mismatch) { chart.resize({ width: w, height: h }); if (V9.state.bundle) scheduleRealign(); }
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
    return {
      animation: false, backgroundColor: "transparent",
      tooltip: { trigger: "axis", renderMode: "richText", axisPointer: { type: "shadow" }, confine: true, backgroundColor: t.elev, borderColor: t.spine, borderWidth: 1, valueFormatter: fmtVal, textStyle: { color: t.text, fontSize: sfs(12), fontFamily: axisFont } },
      legend: { show: false },
      grid: { left: 52, right: 16, top: 32, bottom: 28, containLabel: false },
      xAxis: { type: "category", data: formatted, axisLine: { lineStyle: { color: t.spine } }, axisTick: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, hideOverlap: true, interval: formatted.length > targetTicks * 2 ? Math.max(1, Math.floor(formatted.length / targetTicks)) : "auto", formatter: shortenDisplayDate } },
      yAxis: {
        type: "value", name: unitLabel, nameLocation: "end", nameGap: 12, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont },
        splitNumber: 4, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, margin: 8, formatter: fmtVal },
        splitLine: { lineStyle: { color: t.grid, type: "dashed" } },
      },
      series: seriesList,
    };
  }

  const isLivePeriodBundle = (b) => b?.live !== false && (!b?.period || (b.period.live !== false && Number(b.period.offset || 0) >= 0));
  const hasBinStamp = (tb) => Boolean(tb && typeof tb === "object" && (tb.start_iso ?? tb.end_iso ?? tb.bucket ?? tb.date ?? tb.ts ?? tb.epoch ?? tb.start_ts ?? tb.start_epoch ?? tb.end_epoch) != null);
  function extractExplicitBins(payload) {
    if (!payload || typeof payload !== "object") return null;
    let found = false;
    const mapEntry = (e) => {
      if (!e || typeof e !== "object") return e;
      const next = { ...e };
      ["time_bins", "hourly_timeline", "daily_timeline"].forEach((f) => {
        if (Array.isArray(e[f])) { const k = e[f].filter(hasBinStamp); if (k.length) found = true; next[f] = k; }
      });
      return next;
    };
    const out = { ...payload };
    if (payload.pools && typeof payload.pools === "object") out.pools = Object.fromEntries(Object.entries(payload.pools).filter(([, w]) => w && typeof w === "object").map(([pk, w]) => [pk, Object.fromEntries(Object.entries(w).map(([wk, e]) => [wk, mapEntry(e)]))]));
    if (payload.windows && typeof payload.windows === "object") out.windows = Object.fromEntries(Object.entries(payload.windows).map(([wk, l]) => [wk, Array.isArray(l) ? l.map(mapEntry) : l]));
    return found ? out : null;
  }

  function bindModelLegendSolo(chart) {
    if (!chart || typeof chart.on !== "function" || (boundModelCharts && boundModelCharts.has(chart))) return;
    if (boundModelCharts) boundModelCharts.add(chart);
    chart.on("legendselectchanged", (ev) => {
      const sel = (ev && ev.selected) || {}, allLbls = Object.keys(modelLabelToKey), active = allLbls.filter((lbl) => sel[lbl] === true);
      const next = active.length === 1 && allLbls.length > 1 ? modelLabelToKey[active[0]] : "";
      if (next !== legendSoloModel) {
        legendSoloModel = next;
        const cur = V9.state?.bundle || null;
        if (cur && (isLivePeriodBundle(cur) || extractExplicitBins(V9.state?.quotaBinsCache))) renderModelChart(cur);
      }
    });
  }

  const MODEL_COLOR_FALLBACKS = [
    [/(^|_)carbon($|_)/, "--v9-g-1", "#2563EB", "#60A5FA"],
    [/(^|_)neon($|_)/, "--v9-g-2", "#0284C7", "#38BDF8"],
    [/(^|_)hydrogen($|_)/, "--v9-g-3", "#0D9488", "#2DD4BF"],
    [/(^|_)(claude_opus_5_5|opus)($|_)/, "--v9-p-1", "#6D28D9", "#A78BFA"],
    [/(^|_)(claude_sonnet_5_5|sonnet)($|_)/, "--v9-p-2", "#8B5CF6", "#C4B5FD"],
  ];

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

  function buildModelChartOption(b, metric, t, fullW, unit) {
    const st = (V9.state = V9.state || {}), useCost = metric === "cost", useTok = metric === "tokens", isLivePeriod = isLivePeriodBundle(b);
    const mSeries = b.model_series || {}, mKeys = mSeries.keys || [];
    const mRawLayers = useCost ? (mSeries.cost_layers || mSeries.token_layers || mSeries.layers || {}) : (useTok ? (mSeries.token_layers || mSeries.layers || {}) : (mSeries.layers || {}));
    const plotW = toPlotW(fullW);
    const mBinned = binSeriesForDisplay(mSeries.dates || [], mRawLayers, mKeys, Boolean(b?.project_scope), { plotWidth: plotW });
    const modelRows = [b.model_usage_vs_target, b.model_balance, b.model_breakdown, b.project_scope?.model_breakdown].find((a) => Array.isArray(a) && a.length) || [];
    const mLabels = {}, mColors = {}, lblToKey = {}, mPools = {};
    mKeys.forEach((k, idx) => {
      const meta = modelRows.find((m) => m && (m.model_key === k || m.key === k)), rawLbl = meta ? (meta.label || meta.short_label || k) : k;
      mLabels[k] = normModelLbl(rawLbl) || rawLbl; mColors[k] = resolveModelSeriesColor(k, meta, idx);
      lblToKey[mLabels[k]] = k; mPools[k] = isPartnerPool(k, meta) ? "claude" : "google";
    });
    modelLabelToKey = lblToKey;
    if (st.soloModel && !mKeys.includes(st.soloModel)) st.soloModel = "";
    if (legendSoloModel && !mKeys.includes(legendSoloModel)) legendSoloModel = "";
    const effectiveSolo = st.soloModel || legendSoloModel;
    const optModel = makeStackedBarOption(mBinned.dates, buildStackedSeriesList(mKeys, mBinned.layers, mLabels, mColors, st.soloModel, t), unit, t, fullW);
    optModel.yUnit = `model_${unit}`;
    const QC = V9.QuotaCaret;
    if (QC) {
      QC.bindCaretToggle?.(() => { if (st.bundle) renderModelChart(st.bundle); });
      const explicitBins = isLivePeriod ? null : extractExplicitBins(st.quotaBinsCache);
      const cw = buildCaretWeights(mBinned.dates.length, mKeys, mBinned.layers, mPools, modelRows, effectiveSolo, useCost, useTok);
      const hideDots = Boolean(mBinned.hideDots || V9.PeriodGrid?.shouldHideDotsForBars?.(mBinned.dates.length, plotW));
      const overlay = (isLivePeriod || explicitBins) ? QC.buildChartOverlay?.(mBinned.dates, t, { soloModel: effectiveSolo, bundle: b, stepHours: mBinned.stepHours || (mBinned.binNote === "1h" ? 1 : 24), hideDots, isLivePeriod, ...cw, ...(explicitBins ? { binsPayload: explicitBins } : {}) }) : null;
      if (overlay && overlay.rightYAxis && overlay.scatterSeries) {
        optModel.yAxis = [optModel.yAxis, overlay.rightYAxis]; optModel.series.push(overlay.scatterSeries);
        optModel.grid.right = Math.max(Number(optModel.grid?.right || 16), 44);
      } else if (isLivePeriod && !st.demoMode && !st.quotaBinsCache && st.modelCaretMode !== "off" && isLiveAuth(st)) {
        QC.fetchQuotaBins?.(false, () => { const cur = st.bundle || null; if (cur && isLivePeriodBundle(cur) && (!st.surfaceView || st.surfaceView === "analytics")) renderModelChart(cur); });
      }
    }
    optModel.series = sortStacked(optModel.series);
    return optModel;
  }

  function buildPrimaryDailyOptions(b, metric, t, fullW) {
    const st = (V9.state = V9.state || {}), useCost = metric === "cost", useTok = metric === "tokens", unit = useCost ? "USD" : (useTok ? "tokens" : "steps"), plotW = toPlotW(fullW);
    const mDates = (b.model_series && b.model_series.dates) || [], optModel = buildModelChartOption(b, metric, t, fullW, unit);
    const sSeries = b.subagent_series || {}, sKeys = sSeries.keys || [], sColors = {}, subMeta = {}, normRole = (r) => (typeof V9.resolveCanonicalRole === "function" ? (V9.resolveCanonicalRole(r) || r) : r);
    (b.subagent_list || b.project_scope?.subagent_list || []).forEach((item) => { if (item && item.role) { const rk = normRole(item.role); if (!subMeta[rk] || item.role === rk) subMeta[rk] = item; } });
    const sRawLayers = useCost ? (sSeries.cost_layers || sSeries.token_layers || sSeries.layers || {}) : (useTok ? (sSeries.token_layers || sSeries.layers || {}) : (sSeries.layers || {}));
    const sBinned = binSeriesForDisplay(sSeries.dates || mDates, sRawLayers, sKeys, Boolean(b?.project_scope), { plotWidth: plotW });
    sKeys.forEach((k, idx) => { sColors[k] = typeof V9.getRolePoolColor === "function" ? V9.getRolePoolColor(subMeta[normRole(k)] || subMeta[k] || k) : (V9.getSeriesColor ? V9.getSeriesColor(idx) : "#2563EB"); });
    if (st.soloSubagent && !sKeys.includes(st.soloSubagent)) st.soloSubagent = "";
    const optSub = makeStackedBarOption(sBinned.dates, sortStacked(buildStackedSeriesList(sKeys, sBinned.layers, {}, sColors, st.soloSubagent, t)), unit, t, fullW);
    optSub.yUnit = `subagent_${unit}`;
    let optProj;
    if (b.project_scope && b.project_sessions_series && V9.ProjectView?.buildProjectSessionsChartOption) {
      const binProj = (d, l, k, ke, o) => binSeriesForDisplay(d, l, k, ke, { plotWidth: plotW, ...(o || {}) });
      optProj = V9.ProjectView.buildProjectSessionsChartOption(b, metric, t, fullW, { makeStackedBarOption, binSeriesForDisplay: binProj, buildStackedSeriesList });
      if (Array.isArray(optProj?.series)) optProj.series = sortStacked(optProj.series);
    } else {
      const pHier = b.project_hierarchy || {}, oth = pHier.other_projects, getArr = (p) => (useCost ? (p?.cost_series || p?.tokens_series) : (useTok ? p?.tokens_series : p?.steps_series));
      const rawProjs = [...(pHier.top_projects || []), ...(Array.isArray(oth) ? oth : (Array.isArray(oth?.projects) && oth.projects.some((p) => !p?.is_rollup && Array.isArray(getArr(p))) ? oth.projects.filter((p) => p && !p.is_rollup) : (oth && typeof oth === "object" ? [oth] : [])))];
      const pKeys = [], pLabels = {}, pColors = {}, pRawLayers = {};
      rawProjs.forEach((p, idx) => {
        if (!p || !p.project_id || pRawLayers[p.project_id]) return;
        const arr = getArr(p);
        if (!Array.isArray(arr) || (p.is_rollup && !arr.some((v) => Number(v || 0) > 0))) return;
        pKeys.push(p.project_id); pLabels[p.project_id] = p.project_name || p.project_id;
        pColors[p.project_id] = resolveProjCol(p, b, idx, rawProjs); pRawLayers[p.project_id] = arr;
      });
      const pBinned = binSeriesForDisplay(pHier.dates || mDates, pRawLayers, pKeys, false, { plotWidth: plotW });
      optProj = makeStackedBarOption(pBinned.dates, sortStacked(buildStackedSeriesList(pKeys, pBinned.layers, pLabels, pColors, "", t)), unit, t, fullW);
      optProj.yUnit = `project_${unit}`;
    }
    const wu = V9.WorkloadUnified?.applyDifficultyToChart ? V9.WorkloadUnified : null;
    if (!wu) return [optModel, optSub, optProj];
    return [wu.applyDifficultyToChart("models", optModel, b, metric, t, fullW), wu.applyDifficultyToChart("subagents", optSub, b, metric, t, fullW), wu.applyDifficultyToChart(b.project_scope ? "sessions" : "projects", optProj, b, metric, t, fullW)];
  }

  function buildWireScatterOption(b, t, cardW) {
    if (V9.WireCard?.buildWireOption) return V9.WireCard.buildWireOption(b, t, cardW);
    if (V9.WireCard?.buildWireScatterOption) return V9.WireCard.buildWireScatterOption(b, t, cardW);
    const wt = b.wire_telemetry || {}, calls = (Array.isArray(wt.window_calls) && wt.window_calls.length) ? wt.window_calls : (Array.isArray(wt.recent_calls) ? wt.recent_calls : []);
    if (!calls.length) return { warmupCount: 0, opt: null };
    const n = calls.length, isLarge = n >= 600, symSz = n > 2000 ? 4 : (n > 500 ? 5.5 : 9), narrow = Number(cardW || 600) < 480, axisFont = readCss("--font-mono", "monospace");
    const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
    const blueCol = t.chart1 || (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(0) : "#2563EB"), tealCol = t.chart2 || (typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(1) : "#0D9488");
    const pts = [], idePts = [], webPts = [], overPts = []; let maxKb = 0;
    for (let i = 0; i < n; i += 1) {
      const c = calls[i], r0 = Number(c?.duration_ms ?? c?.ms), rawMs = Number.isFinite(r0) ? r0 : 1, ms = Math.max(1, rawMs || 1), kb = Number(c?.kb ?? c?.bytes_kb ?? (c?.bytes != null ? Number(c.bytes) / 1024 : 0)) || 0;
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
    const series = isLarge ? [wireSeries, { name: "Gemini Web / Cloud", type: "scatter", symbolSize: symSz, large: true, largeThreshold: 600, progressive: 0, itemStyle: { color: tealCol }, data: webPts }, ...(overPts.length ? [{ type: "scatter", symbolSize: Math.max(symSz + 2, 6), data: overPts, z: 4 }] : [])] : [wireSeries, { name: "Antigravity IDE", type: "scatter", data: [], itemStyle: { color: blueCol }, silent: true, tooltip: { show: false } }, { name: "Gemini Web / Cloud", type: "scatter", data: [], itemStyle: { color: tealCol }, silent: true, tooltip: { show: false } }];
    return { warmupCount: n, opt: { animation: false, independentXSpan: true, yUnit: "wire_kb", backgroundColor: "transparent", legend: { show: true, top: 2, right: 12, itemWidth: 8, itemHeight: 8, icon: "circle", selectedMode: false, textStyle: { color: t.sub, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont }, data: ["Antigravity IDE", "Gemini Web / Cloud"] }, tooltip: { trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: sfs(12) }, formatter: (p) => { const d = p?.data || {}, v = Array.isArray(d) ? d : (Array.isArray(d.value) ? d.value : [1, 0]); return `<strong>${esc(d.tool || v[3] || "rpc")}</strong><br>${esc(d.product || v[4] || "MCP Client")}<br>${Number(v[1] || 0).toFixed(2)} KB \u00b7 ${Math.round(Number(d.rawMs ?? v[2] ?? v[0] ?? 0))} ms`; } }, grid: { left: narrow ? 48 : 54, right: narrow ? 42 : 44, top: 34, bottom: 44, containLabel: false }, xAxis: { type: "log", name: "latency", nameLocation: "middle", nameGap: 24, min: 1, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { lineStyle: { color: t.spine } }, axisLabel: { color: t.muted, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont, hideOverlap: true, formatter: (v) => { const n0 = Number(v || 0); return n0 >= 1000 ? `${Number((n0 / 1000).toFixed(2))}s` : (Math.round(n0) === 0 ? "0" : `${Math.round(n0)}ms`); } }, splitLine: { show: false } }, yAxis: { type: "value", name: "KB", nameGap: 12, min: 0, max: ySc.max, interval: ySc.step, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, margin: 8, hideOverlap: true }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } }, series } };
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
    const opM = V9.state?.metric === "tokens" ? "tokens" : "steps", [optModel, optSub, optProj] = buildPrimaryDailyOptions(b, opM, t, fullW);
    if (window.QuietEChartsDefaults?.alignSharedAxes) window.QuietEChartsDefaults.alignSharedAxes([optModel, optSub, optProj], { containerWidth: window.innerWidth });
    [["v9ModelChart", optModel], ["v9SubagentChart", optSub], ["v9ProjectChart", optProj]].forEach(([id, opt]) => {
      const host = document.getElementById(id), ch = getOrInitChart(id);
      if (ch) {
        if (id === "v9ModelChart") bindModelLegendSolo(ch);
        if (isHostMeasurable(host)) ensureChartSize(host, ch);
        ch.setOption(opt, true);
      }
    });
    return { t, fullW, optModel };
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

  function renderAllCharts(b) {
    if (!b) { V9.Burndown?.dispose?.(); return; }
    const { t, fullW } = mountPrimaryOptions(b, readThemeTokens(), 0);
    const cadHost = document.getElementById("v9CadenceChart"), isTwoUp = window.innerWidth >= 1100;
    syncSecondaryAlignmentDom(isTwoUp);
    if (!isDeferredHost(cadHost)) {
      const cadW = Math.max(260, Math.round((cadHost && cadHost.clientWidth) || (isTwoUp ? fullW / 2 : fullW)));
      const opM = V9.state?.metric === "tokens" ? "tokens" : "steps", cadPkg = V9.Billing ? V9.Billing.buildCadenceWhiskerOption(b, opM, t, cadW) : { opt: null, subNote: "", footNote: "" };
      disposeOrRenderHost("v9CadenceChart", cadPkg.opt, "Hourly activity breakdown unavailable");
      const cadSub = document.getElementById("v9CadenceSub"), cadFoot = document.getElementById("v9CadenceFoot");
      if (cadSub) cadSub.textContent = cadPkg.subNote;
      if (cadFoot) { const foot = cadPkg.footNote || ""; cadFoot.textContent = foot; cadFoot.hidden = !foot; cadFoot.classList?.toggle?.("hidden", !foot); }
    }
    renderWireChart(b, t, fullW);
    V9.Burndown?.renderBurndown?.(b);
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
    legendSoloModel = ""; modelLabelToKey = {}; V9.QuotaCaret?.clearCache?.();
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
