/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — 1-Col Daily ECharts Spine Stack, >=1100px Secondary Pair & Full-Width Wire */
(() => {
  const V9 = window.AgyV9;
  const chartMap = new Map();
  const resizeMap = new Map();
  const pendingMap = new Map();
  const PRIMARY_CHART_IDS = ["v9ModelChart", "v9SubagentChart", "v9ProjectChart"];
  const OPTIONAL_CHART_IDS = ["v9CadenceChart", "v9WireScatterWrap"];
  const boundModelCharts = typeof WeakSet === "function" ? new WeakSet() : null;
  let layoutSyncRaf = 0, syncingLayout = false, legendSoloModel = "", modelLabelToKey = {};

  function isHostMeasurable(host) {
    return Boolean(host && host.clientWidth > 0 && host.clientHeight > 0);
  }
  const trimBundle = (b) => V9.Analytics?.applyYtdTrim?.(b) || b;
  function isDeferredHost(el) {
    return Boolean(el && typeof el.closest === "function" && el.closest('[data-v9-below-fold="1"]'));
  }

  function clearWatcher(map, id) {
    const unsub = map.get(id);
    if (typeof unsub === "function") unsub();
    map.delete(id);
  }

  function disposeChartEntry(id) {
    const existing = chartMap.get(id);
    if (existing && !existing.isDisposed()) existing.dispose();
    chartMap.delete(id);
    clearWatcher(resizeMap, id);
  }

  function measureSizeDelta(host, chart) {
    const w = Math.round(host.clientWidth || 0);
    const h = Math.round(host.clientHeight || 0);
    const cw = chart && chart.getWidth ? Math.round(chart.getWidth() || 0) : 0;
    const ch = chart && chart.getHeight ? Math.round(chart.getHeight() || 0) : 0;
    return { w, h, mismatch: cw <= 0 || ch <= 0 || Math.abs(cw - w) > 1 || Math.abs(ch - h) > 1 };
  }

  function ensureChartSize(host, chart) {
    if (!chart || chart.isDisposed() || !isHostMeasurable(host)) return;
    const { w, h, mismatch } = measureSizeDelta(host, chart);
    if (mismatch) chart.resize({ width: w, height: h });
  }

  function scheduleLayoutSync() {
    if (layoutSyncRaf) return;
    layoutSyncRaf = requestAnimationFrame(() => {
      layoutSyncRaf = 0;
      if (V9.state.bundle) syncChartsOnLayout(trimBundle(V9.state.bundle));
    });
  }

  function bindHostWatcher(map, id, host, handler) {
    clearWatcher(map, id);
    if (!host) return;
    const ro = typeof window.ResizeObserver === "function" ? new window.ResizeObserver(handler) : null;
    if (ro) ro.observe(host);
    window.addEventListener("resize", handler);
    map.set(id, () => {
      if (ro) ro.disconnect();
      window.removeEventListener("resize", handler);
    });
  }

  function watchUntilVisible(id, host) {
    bindHostWatcher(pendingMap, id, host, () => {
      if (host.isConnected === false || !isHostMeasurable(host)) return;
      clearWatcher(pendingMap, id);
      scheduleLayoutSync();
    });
  }

  function attachResizeWatcher(id, host, chart) {
    bindHostWatcher(resizeMap, id, host, () => {
      if (!chart || chart.isDisposed() || host.isConnected === false || !isHostMeasurable(host)) return;
      const { w, h, mismatch } = measureSizeDelta(host, chart);
      if (mismatch) {
        chart.resize({ width: w, height: h });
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
      ensureChartSize(host, chart);
      if (!resizeMap.has(id)) attachResizeWatcher(id, host, chart);
      return chart;
    }
    disposeChartEntry(id);
    chart = window.echarts.init(host, null, { renderer: "svg" });
    chartMap.set(id, chart);
    ensureChartSize(host, chart);
    attachResizeWatcher(id, host, chart);
    return chart;
  }

  function readThemeTokens() {
    const surface = V9.cssVar("--bg-surface", "#FFFFFF");
    return {
      text: V9.cssVar("--text-primary", "#0F172A"), sub: V9.cssVar("--text-secondary", "#334155"),
      muted: V9.cssVar("--text-muted", "#475569"), grid: V9.cssVar("--border-hairline", "#E2E8F0"),
      spine: V9.cssVar("--border-strong", "#CBD5E1"), surface, barSeam: V9.cssVar("--v9-bar-seam", surface),
      elev: V9.cssVar("--bg-elevated", "#F8FAFC"),
      danger: V9.cssVar("--v9-alert-brick", V9.cssVar("--status-danger", "#B91C1C")),
      accent: V9.cssVar("--v9-accent-focus", V9.cssVar("--accent-primary", "#2563EB")),
      heat1: V9.cssVar("--v9-heat-1", "#DBEAFE"), heat2: V9.cssVar("--v9-heat-2", "#93C5FD"),
      heat3: V9.cssVar("--v9-heat-3", "#2563EB"), heat4: V9.cssVar("--v9-heat-4", "#1E3A8A"),
      chart1: V9.cssVar("--v9-chart-1", "#2563EB"), chart2: V9.cssVar("--v9-chart-2", "#0D9488"),
      chart3: V9.cssVar("--v9-chart-3", "#6D28D9"),
    };
  }

  function isoWeekMonday(dayIso) {
    const parts = String(dayIso || "").split("-").map(Number);
    if (parts.length !== 3 || !Number.isFinite(parts[0])) return dayIso;
    const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    const shift = (dt.getUTCDay() + 6) % 7;
    dt.setUTCDate(dt.getUTCDate() - shift);
    return dt.toISOString().slice(0, 10);
  }

  function binSeriesForDisplay(rawDates, layersObj, keys) {
    const dates = Array.isArray(rawDates) ? rawDates : [];
    if (!dates.length) return { dates: [], layers: layersObj || {}, binNote: "" };
    const daySet = new Set();
    let hasHours = false;
    dates.forEach((d) => {
      const s = String(d || "");
      if (/\s\d{2}:00$/.test(s)) hasHours = true;
      daySet.add(s.slice(0, 10));
    });
    if (daySet.size <= 3 && hasHours) {
      return { dates, layers: layersObj || {}, binNote: "1h" };
    }
    const useWeeks = daySet.size > 92;
    const bucketIdx = new Map();
    const outDates = [];
    const outLayers = {};
    (keys || []).forEach((k) => { outLayers[k] = []; });

    dates.forEach((d, idx) => {
      const dayIso = String(d || "").slice(0, 10);
      const bKey = useWeeks ? isoWeekMonday(dayIso) : dayIso;
      let bi = bucketIdx.get(bKey);
      if (bi === undefined) {
        bi = outDates.length;
        bucketIdx.set(bKey, bi);
        outDates.push(bKey);
        (keys || []).forEach((k) => outLayers[k].push(0));
      }
      (keys || []).forEach((k) => {
        const arr = layersObj && layersObj[k];
        if (Array.isArray(arr)) outLayers[k][bi] += Number(arr[idx] || 0);
      });
    });
    return { dates: outDates, layers: outLayers, binNote: useWeeks ? "weekly" : "daily" };
  }

  function formatShortDateLabel(raw) {
    const s = String(raw || "");
    if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(s)) return s.slice(5, 13);
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s.slice(5);
    return s;
  }

  function buildStackedSeriesList(keys, layersObj, labelsMap, colorsMap, soloKey, tokens) {
    const activeKeys = soloKey ? keys.filter((k) => k === soloKey) : keys;
    const t = tokens || readThemeTokens();
    const seamColor = t.barSeam || t.surface || "#FFFFFF";
    return activeKeys.map((k, idx) => ({
      name: labelsMap[k] || k,
      type: "bar",
      stack: "total",
      large: true,
      barMaxWidth: 28,
      emphasis: { focus: "series" },
      itemStyle: { color: colorsMap[k] || V9.getSeriesColor(idx), borderColor: seamColor, borderWidth: 1, borderRadius: [1, 1, 0, 0] },
      data: Array.isArray(layersObj[k]) ? layersObj[k] : [],
    }));
  }

  function makeStackedBarOption(dates, seriesList, unitLabel, t, widthPx) {
    const formatted = dates.map(formatShortDateLabel);
    const axisFont = V9.cssVar("--font-mono", "monospace");
    const isCost = unitLabel === "USD";
    const fmtVal = (v) => (isCost ? V9.fmtUsd(v) : V9.fmtNum(v));
    return {
      animation: false,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        renderMode: "richText",
        axisPointer: { type: "shadow" },
        confine: true,
        backgroundColor: t.elev,
        borderColor: t.spine,
        borderWidth: 1,
        valueFormatter: fmtVal,
        textStyle: { color: t.text, fontSize: 12, fontFamily: axisFont },
      },
      legend: { show: false },
      grid: { left: 52, right: 16, top: 32, bottom: 28, containLabel: false },
      xAxis: {
        type: "category",
        data: formatted,
        axisLine: { lineStyle: { color: t.spine } },
        axisTick: { show: false },
        axisLabel: {
          color: t.muted,
          fontSize: 11,
          fontFamily: axisFont,
          hideOverlap: true,
          interval: widthPx < 440 ? Math.max(1, Math.floor(formatted.length / 4)) : "auto",
        },
      },
      yAxis: {
        type: "value",
        name: unitLabel,
        nameLocation: "end",
        nameGap: 12,
        nameTextStyle: { color: t.muted, fontSize: 11, fontFamily: axisFont },
        splitNumber: 4,
        axisLine: { show: false },
        axisLabel: { color: t.muted, fontSize: 11, fontFamily: axisFont, margin: 8, formatter: fmtVal },
        splitLine: { lineStyle: { color: t.grid, type: "dashed" } },
      },
      series: seriesList,
    };
  }

  const isLivePeriodBundle = (b) => b?.live !== false && (!b?.period || (b.period.live !== false && Number(b.period.offset || 0) >= 0));
  const hasBinStamp = (tb) => Boolean(tb && typeof tb === "object" && (tb.start_iso ?? tb.end_iso ?? tb.bucket ?? tb.date ?? tb.ts ?? tb.start_ts ?? tb.start_epoch ?? tb.end_epoch) != null);
  function extractExplicitBins(payload) {
    if (!payload || typeof payload !== "object") return null;
    let found = false;
    const mapEntry = (e) => { if (!e || !Array.isArray(e.time_bins)) return e; const k = e.time_bins.filter(hasBinStamp); if (k.length) found = true; return { ...e, time_bins: k }; };
    const out = { ...payload };
    if (payload.pools && typeof payload.pools === "object") out.pools = Object.fromEntries(Object.entries(payload.pools).filter(([, w]) => w && typeof w === "object").map(([pk, w]) => [pk, Object.fromEntries(Object.entries(w).map(([wk, e]) => [wk, mapEntry(e)]))]));
    if (payload.windows && typeof payload.windows === "object") out.windows = Object.fromEntries(Object.entries(payload.windows).map(([wk, l]) => [wk, Array.isArray(l) ? l.map(mapEntry) : l]));
    return found ? out : null;
  }

  function bindModelLegendSolo(chart) {
    if (!chart || typeof chart.on !== "function" || (boundModelCharts && boundModelCharts.has(chart))) return;
    if (boundModelCharts) boundModelCharts.add(chart);
    chart.on("legendselectchanged", (ev) => {
      const sel = (ev && ev.selected) || {}, allLbls = Object.keys(modelLabelToKey);
      const active = allLbls.filter((lbl) => sel[lbl] === true);
      const next = active.length === 1 && allLbls.length > 1 ? modelLabelToKey[active[0]] : "";
      if (next !== legendSoloModel) {
        legendSoloModel = next;
        const cur = V9.state.bundle ? trimBundle(V9.state.bundle) : null;
        if (cur && (isLivePeriodBundle(cur) || extractExplicitBins(V9.state?.quotaBinsCache))) renderModelChart(cur);
      }
    });
  }

  function buildModelChartOption(b, metric, t, fullW, unit) {
    const useCost = metric === "cost", useTok = metric === "tokens", isLivePeriod = isLivePeriodBundle(b);
    const mSeries = b.model_series || {}, mKeys = mSeries.keys || [];
    const mRawLayers = useCost ? (mSeries.cost_layers || mSeries.token_layers || mSeries.layers || {}) : (useTok ? (mSeries.token_layers || mSeries.layers || {}) : (mSeries.layers || {}));
    const mBinned = binSeriesForDisplay(mSeries.dates || [], mRawLayers, mKeys);
    const mLabels = {}, mColors = {}, lblToKey = {};
    mKeys.forEach((k, idx) => {
      const meta = (b.model_usage_vs_target || []).find((m) => m.model_key === k);
      mLabels[k] = meta ? meta.label : k;
      mColors[k] = V9.getSeriesColor(idx);
      lblToKey[mLabels[k]] = k;
    });
    modelLabelToKey = lblToKey;
    if (V9.state.soloModel && !mKeys.includes(V9.state.soloModel)) V9.state.soloModel = "";
    if (legendSoloModel && !mKeys.includes(legendSoloModel)) legendSoloModel = "";
    const effectiveSolo = V9.state.soloModel || legendSoloModel;
    const optModel = makeStackedBarOption(mBinned.dates, buildStackedSeriesList(mKeys, mBinned.layers, mLabels, mColors, V9.state.soloModel, t), unit, t, fullW);
    optModel.yUnit = `model_${unit}`;
    const QC = V9.QuotaCaret;
    if (QC) {
      QC.bindCaretToggle?.(() => { if (V9.state.bundle) renderModelChart(trimBundle(V9.state.bundle)); });
      const explicitBins = isLivePeriod ? null : extractExplicitBins(V9.state?.quotaBinsCache);
      const overlay = (isLivePeriod || explicitBins) ? QC.buildChartOverlay?.(mBinned.dates, t, { soloModel: effectiveSolo, bundle: b, stepHours: mBinned.binNote === "1h" ? 1 : 24, isLivePeriod, ...(explicitBins ? { binsPayload: explicitBins } : {}) }) : null;
      if (overlay && overlay.rightYAxis && overlay.scatterSeries) {
        optModel.yAxis = [optModel.yAxis, overlay.rightYAxis];
        optModel.series.push(overlay.scatterSeries);
        optModel.grid.right = Math.max(Number(optModel.grid?.right || 16), 44);
      } else if (isLivePeriod && !V9.state.demoMode && !V9.state.quotaBinsCache && V9.state.modelCaretMode !== "off" && V9.state.passphrase) {
        QC.fetchQuotaBins?.(false, () => { const cur = V9.state.bundle ? trimBundle(V9.state.bundle) : null; if (cur && isLivePeriodBundle(cur) && (!V9.state.surfaceView || V9.state.surfaceView === "analytics")) renderModelChart(cur); });
      }
    }
    return optModel;
  }

  function buildPrimaryDailyOptions(b, metric, t, fullW) {
    const useCost = metric === "cost", useTok = metric === "tokens", unit = useCost ? "USD" : (useTok ? "tokens" : "steps");
    const mDates = (b.model_series && b.model_series.dates) || [];
    const optModel = buildModelChartOption(b, metric, t, fullW, unit);
    const sSeries = b.subagent_series || {}, sKeys = sSeries.keys || [];
    const sRawLayers = useCost
      ? (sSeries.cost_layers || sSeries.token_layers || sSeries.layers || {})
      : (useTok ? (sSeries.token_layers || sSeries.layers || {}) : (sSeries.layers || {}));
    const sBinned = binSeriesForDisplay(sSeries.dates || mDates, sRawLayers, sKeys), sColors = {};
    sKeys.forEach((k, idx) => { sColors[k] = V9.getSeriesColor(idx); });
    if (V9.state.soloSubagent && !sKeys.includes(V9.state.soloSubagent)) V9.state.soloSubagent = "";
    const optSub = makeStackedBarOption(sBinned.dates, buildStackedSeriesList(sKeys, sBinned.layers, {}, sColors, V9.state.soloSubagent, t), unit, t, fullW);
    optSub.yUnit = `subagent_${unit}`;
    let optProj;
    if (b.project_scope && b.project_sessions_series && V9.ProjectView?.buildProjectSessionsChartOption) {
      optProj = V9.ProjectView.buildProjectSessionsChartOption(b, metric, t, fullW, { makeStackedBarOption, binSeriesForDisplay, buildStackedSeriesList });
    } else {
      const pHier = b.project_hierarchy || {}, projs = pHier.top_projects || [], pKeys = projs.map((p) => p.project_id);
      const pLabels = {}, pColors = {}, pRawLayers = {};
      projs.forEach((p, idx) => {
        pLabels[p.project_id] = p.project_name;
        pColors[p.project_id] = V9.getSeriesColor(p.color_slot != null ? p.color_slot : idx);
        const arr = useCost ? (p.cost_series || p.tokens_series) : (useTok ? p.tokens_series : p.steps_series);
        if (Array.isArray(arr)) pRawLayers[p.project_id] = arr;
      });
      const pBinned = binSeriesForDisplay(pHier.dates || mDates, pRawLayers, pKeys);
      optProj = makeStackedBarOption(pBinned.dates, buildStackedSeriesList(pKeys, pBinned.layers, pLabels, pColors, "", t), unit, t, fullW);
      optProj.yUnit = `project_${unit}`;
    }
    return [optModel, optSub, optProj];
  }

  function buildWireScatterOption(b, t, cardW) {
    const calls = (b.wire_telemetry && Array.isArray(b.wire_telemetry.recent_calls)) ? b.wire_telemetry.recent_calls : [];
    if (calls.length === 0) return { warmupCount: 0, opt: null };
    const narrow = Number(cardW || 600) < 480, axisFont = V9.cssVar("--font-mono", "monospace");
    const pts = calls.map((c) => ({
      value: [Number(c.duration_ms || 0), Number(c.kb || 0)], tool: c.tool || c.rpc || "rpc", product: c.product || "",
      itemStyle: { color: c.under_20kb_budget === false ? t.danger : V9.getSeriesColor(0) },
    }));
    const maxKb = pts.reduce((m, p) => Math.max(m, Number(p.value[1] || 0)), 0), showCap = maxKb >= 14;
    const wireSeries = { type: "scatter", symbolSize: 9, data: pts };
    if (showCap) {
      wireSeries.markLine = {
        silent: true, symbol: "none", lineStyle: { color: t.danger, type: "dashed", width: 1.4 },
        data: [{
          yAxis: 20,
          label: {
            formatter: "20 KB cap", position: "insideEndTop", distance: 6, color: t.danger, fontSize: 11, fontWeight: 600,
            backgroundColor: t.surface, borderColor: t.danger, borderWidth: 1, padding: [2, 6], borderRadius: 3, textBorderColor: t.surface, textBorderWidth: 3,
          },
        }],
      };
    }
    const opt = {
      animation: false, independentXSpan: true, yUnit: "wire_kb", backgroundColor: "transparent",
      tooltip: {
        trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: 12 },
        formatter: (p) => `${V9.escHtml(p.data.tool)}<br>${p.data.value[1].toFixed(2)} KB · ${Math.round(p.data.value[0])} ms`,
      },
      grid: { left: narrow ? 48 : 54, right: narrow ? 22 : 20, top: 32, bottom: 44, containLabel: false },
      xAxis: {
        type: "value", name: "latency (ms)", nameLocation: "middle", nameGap: 24, min: 0, splitNumber: narrow ? 3 : 5,
        max: (v) => Math.max(100, Math.ceil(v.max * 1.1)), nameTextStyle: { color: t.muted, fontSize: 11, fontFamily: axisFont },
        axisLine: { lineStyle: { color: t.spine } }, axisLabel: { color: t.muted, fontSize: narrow ? 10 : 11, fontFamily: axisFont, hideOverlap: true }, splitLine: { show: false },
      },
      yAxis: {
        type: "value", name: "KB", nameGap: 12, min: 0, max: showCap ? Math.max(22, Math.ceil(maxKb * 1.15)) : (maxKb > 0 ? null : 1),
        nameTextStyle: { color: t.muted, fontSize: 11, fontFamily: axisFont }, axisLine: { show: false },
        axisLabel: { color: t.muted, fontSize: 11, fontFamily: axisFont, margin: 8, hideOverlap: true },
        splitLine: { lineStyle: { color: t.grid, type: "dashed" } },
      },
      series: [wireSeries],
    };
    return { warmupCount: calls.length, opt };
  }

  let alignTimer = null;
  function scheduleRealign() {
    clearTimeout(alignTimer);
    alignTimer = setTimeout(() => {
      if (!V9.state.bundle) return;
      if (V9.state.surfaceView && V9.state.surfaceView !== "analytics") return;
      renderAllCharts(trimBundle(V9.state.bundle));
    }, 60);
  }

  function syncSecondaryAlignmentDom(isTwoUp) {
    const pairEl = document.getElementById("v9SecondaryPair"), cadCard = document.getElementById("v9CadenceCard"), billCard = document.getElementById("v9BillingCard");
    if (isTwoUp) { pairEl?.setAttribute("data-plot-align", "secondary-row"); cadCard?.removeAttribute("data-plot-align"); billCard?.removeAttribute("data-plot-align"); }
    else { pairEl?.removeAttribute("data-plot-align"); cadCard?.setAttribute("data-plot-align", "cadence-solo"); billCard?.setAttribute("data-plot-align", "eff-solo"); }
  }

  function disposeOrRenderHost(hostId, opt, emptyMsg) {
    const host = document.getElementById(hostId);
    if (!host) return;
    if (!opt) { disposeChartEntry(hostId); clearWatcher(pendingMap, hostId); host.innerHTML = `<div class="v9-warmup-box">${V9.escHtml(emptyMsg)}</div>`; return; }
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
    const t = tokens || readThemeTokens(), host1 = document.getElementById("v9ModelChart");
    const fullW = widthPx || Math.max(280, Math.round((host1 && host1.clientWidth) || (window.innerWidth - 48)));
    const [optModel, optSub, optProj] = buildPrimaryDailyOptions(b, V9.state.metric, t, fullW);
    if (window.QuietEChartsDefaults?.alignSharedAxes) {
      window.QuietEChartsDefaults.alignSharedAxes([optModel, optSub, optProj], { containerWidth: window.innerWidth });
    }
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

  function renderModelChart(b) {
    if (!b) return null;
    return mountPrimaryOptions(b, readThemeTokens(), 0).optModel;
  }

  function renderWireChart(b, tokens, cardW) {
    if (!b || isDeferredHost(document.getElementById("v9WireScatterWrap"))) return null;
    const t = tokens || readThemeTokens(), host1 = document.getElementById("v9ModelChart");
    const fullW = cardW || Math.max(280, Math.round((host1 && host1.clientWidth) || (window.innerWidth - 48)));
    const wirePkg = buildWireScatterOption(b, t, fullW);
    disposeOrRenderHost("v9WireScatterWrap", wirePkg.opt, "Warming up — 0 samples collected");
    return wirePkg;
  }

  function renderAllCharts(b) {
    if (!b) { V9.Burndown?.dispose?.(); return; }
    const { t, fullW } = mountPrimaryOptions(b, readThemeTokens(), 0);
    const cadHost = document.getElementById("v9CadenceChart"), isTwoUp = window.innerWidth >= 1100;
    syncSecondaryAlignmentDom(isTwoUp);
    if (!isDeferredHost(cadHost)) {
      const cadW = Math.max(260, Math.round((cadHost && cadHost.clientWidth) || (isTwoUp ? fullW / 2 : fullW)));
      const cadPkg = V9.Billing ? V9.Billing.buildCadenceWhiskerOption(b, V9.state.metric, t, cadW) : { opt: null, subNote: "", footNote: "" };
      disposeOrRenderHost("v9CadenceChart", cadPkg.opt, "Hourly activity breakdown unavailable");
      const cadSub = document.getElementById("v9CadenceSub"), cadFoot = document.getElementById("v9CadenceFoot");
      if (cadSub) cadSub.textContent = cadPkg.subNote;
      if (cadFoot) cadFoot.textContent = cadPkg.footNote;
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
    if (!b || (V9.state.surfaceView && V9.state.surfaceView !== "analytics") || syncingLayout) return;
    if (layoutSyncRaf) { cancelAnimationFrame(layoutSyncRaf); layoutSyncRaf = 0; }
    if (!PRIMARY_CHART_IDS.some((id) => hostNeedsSync(id, false)) && !OPTIONAL_CHART_IDS.some((id) => hostNeedsSync(id, true))) return;
    try { syncingLayout = true; renderAllCharts(b); } finally { syncingLayout = false; }
  }

  function disposeAll() {
    clearTimeout(alignTimer);
    if (layoutSyncRaf) { cancelAnimationFrame(layoutSyncRaf); layoutSyncRaf = 0; }
    legendSoloModel = "";
    modelLabelToKey = {};
    V9.QuotaCaret?.clearCache?.();
    [pendingMap, resizeMap].forEach((m) => { m.forEach((fn) => { if (typeof fn === "function") fn(); }); m.clear(); });
    chartMap.forEach((c) => { if (c && !c.isDisposed()) c.dispose(); });
    chartMap.clear();
    V9.Burndown?.dispose?.();
  }

  if (typeof window.addEventListener === "function") {
    window.addEventListener("v9-palette-changed", () => {
      if (V9.state?.bundle && (!V9.state.surfaceView || V9.state.surfaceView === "analytics")) scheduleRealign();
    });
  }

  V9.Charts = { renderAllCharts, renderModelChart, renderWireChart, syncChartsOnLayout, disposeAll, scheduleRealign, highlightSeries, readThemeTokens };
})();
