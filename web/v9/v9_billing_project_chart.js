/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Cadence-Aware Stacked Project Cost Over Time Bar Chart */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const FALLBACK_SERIES = ["#2563EB", "#0EA5E9", "#0D9488", "#6D28D9", "#D97706", "#DC2626", "#4F46E5", "#059669"];
  let projChart = null, projRo = null, projRoHost = null, lastState = null, lastWidthPx = 0;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDark = () => String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round2 = (n) => Math.round(num(n, 0) * 100) / 100;
  const round4 = (n) => Math.round(num(n, 0) * 10000) / 10000;
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "#2563EB");
  const seriesColor = (idx) => safeCol(typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(idx) : FALLBACK_SERIES[Math.abs(Math.trunc(num(idx, 0))) % FALLBACK_SERIES.length]);
  const otherColor = () => safeCol(readCss("--text-muted", readCss("--border-strong", isDark() ? "#94A3B8" : "#64748B")));

  function fmtAxisUsd(v) {
    const n = num(v, 0), abs = Math.abs(n), cents = Math.round(abs * 100), sign = n < 0 && cents > 0 ? "-" : "";
    if (cents === 0) return "$0";
    if (cents % 100 === 0) return `${sign}$${(cents / 100).toLocaleString("en-US")}`;
    return `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function isoMonday(ds) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ds || "").trim());
    if (!m) return String(ds || "").trim().slice(0, 10);
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    return d.toISOString().slice(0, 10);
  }

  function resolveCadence(src, dates, bundle) {
    const sh = num(src?.step_hours, 0), cad = String(src?.cadence || src?.resolution || "").trim().toLowerCase();
    if (sh === 1 || cad === "1h" || cad.includes("hour") || dates.some((d) => /\d{2}:\d{2}/.test(String(d || "")))) return { stepHours: 1, label: "Hourly" };
    if (sh >= 168 || cad.includes("week")) return { stepHours: 168, label: "Weekly" };
    if (sh === 24 || cad.includes("daily") || cad.includes("24h")) return { stepHours: 24, label: "Daily" };
    const fbTag = V9.Analytics?.resolveCadenceTag?.(bundle) || "(Daily)";
    return fbTag === "(Hourly)" ? { stepHours: 1, label: "Hourly" } : (fbTag === "(Weekly)" ? { stepHours: 168, label: "Weekly" } : { stepHours: 24, label: "Daily" });
  }

  function adaptivelyBin(rawDates, rawLayers, keys, cad) {
    const dates = Array.isArray(rawDates) ? rawDates.map((d) => String(d || "").trim()) : [], n = dates.length;
    const clean = (k) => { const a = Array.isArray(rawLayers?.[k]) ? rawLayers[k] : []; return Array.from({ length: n }, (_, i) => Math.max(0, num(a[i], 0))); };
    if (!n) return { dates: [], layers: {}, stepHours: cad.stepHours, cadenceLabel: cad.label };
    const isHourly = cad.stepHours === 1 || dates.some((d) => /\d{2}:\d{2}/.test(d));
    const daySet = new Set(dates.map((d) => d.slice(0, 10)).filter(Boolean));
    const binDaily = isHourly && daySet.size >= 4 && daySet.size <= 92;
    const binWeekly = (isHourly && daySet.size > 92) || (!isHourly && cad.stepHours < 168 && daySet.size > 92);
    if (!binDaily && !binWeekly) {
      const out = {}; keys.forEach((k) => { out[k] = clean(k).map(round4); });
      const eff = isHourly ? { stepHours: 1, label: "Hourly" } : (cad.stepHours >= 168 ? { stepHours: 168, label: "Weekly" } : { stepHours: 24, label: "Daily" });
      return { dates, layers: out, stepHours: eff.stepHours, cadenceLabel: eff.label };
    }
    const weekly = binWeekly, buckets = new Map(), cols = keys.map(clean);
    for (let i = 0; i < n; i += 1) {
      const day = dates[i].slice(0, 10); if (!day) continue;
      const bKey = weekly ? isoMonday(day) : day, acc = buckets.get(bKey) || new Array(keys.length).fill(0);
      for (let j = 0; j < keys.length; j += 1) acc[j] += cols[j][i];
      buckets.set(bKey, acc);
    }
    const outDates = Array.from(buckets.keys()).sort(), outLayers = {};
    keys.forEach((k, j) => { outLayers[k] = outDates.map((bk) => round4(buckets.get(bk)[j])); });
    return { dates: outDates, layers: outLayers, stepHours: weekly ? 168 : 24, cadenceLabel: weekly ? "Weekly" : "Daily" };
  }

  function buildFleetCurve(bundle, nBins) {
    if (nBins <= 0) return [];
    const dcp = bundle?.home_billing?.daily_cost_by_pool || bundle?.daily_cost_by_pool;
    if (dcp?.layers && Array.isArray(dcp.dates) && dcp.dates.length === nBins) {
      const g = dcp.layers.google || [], p = dcp.layers.partner || [];
      return Array.from({ length: nBins }, (_, i) => Math.max(0, num(g[i], 0) + num(p[i], 0)));
    }
    const ms = bundle?.model_series;
    if (ms?.cost_layers && Array.isArray(ms.dates) && ms.dates.length === nBins) {
      const arr = new Array(nBins).fill(0);
      Object.values(ms.cost_layers).forEach((vals) => { if (Array.isArray(vals)) for (let i = 0; i < nBins; i += 1) arr[i] += Math.max(0, num(vals[i], 0)); });
      return arr;
    }
    return new Array(nBins).fill(1);
  }

  function resolveFallbackFromHierarchy(bundle, projectsRows, effTopN) {
    const pHier = bundle?.project_hierarchy && typeof bundle.project_hierarchy === "object" ? bundle.project_hierarchy : {};
    const rowsIn = Array.isArray(projectsRows) && projectsRows.length ? projectsRows : (Array.isArray(bundle?.home_billing?.project_cost_rows) ? bundle.home_billing.project_cost_rows : []);
    const srcDates = [pHier.dates, bundle?.model_series?.dates, bundle?.home_billing?.daily_cost_by_pool?.dates, bundle?.daily_cost_by_pool?.dates].find((a) => Array.isArray(a) && a.length) || [];
    if (!srcDates.length) return { dates: [], series: [], otherSeries: null, tailIds: [], totalUsd: 0, stepHours: 24, cadenceLabel: "Daily" };

    const n = srcDates.length, curve = buildFleetCurve(bundle, n), curveSum = curve.reduce((a, v) => a + v, 0);
    const alloc = (tot) => (tot <= 0 ? new Array(n).fill(0) : (curveSum > 0 ? curve.map((c) => round4(tot * (c / curveSum))) : new Array(n).fill(round4(tot / n))));
    const hierMap = new Map(), rowMap = new Map(), ids = [];
    const addId = (id) => { const k = String(id || "").trim(); if (k && k !== "__other_projects__" && !ids.includes(k)) ids.push(k); };
    (pHier.top_projects || []).forEach((p) => { if (p?.project_id) { hierMap.set(String(p.project_id), p); addId(p.project_id); } });
    rowsIn.forEach((r) => { if (r?.project_id) { rowMap.set(String(r.project_id), r); addId(r.project_id); } });

    const items = ids.map((pid) => {
      const hp = hierMap.get(pid), r = rowMap.get(pid);
      const label = String(r?.project_name || r?.label || hp?.project_name || hp?.label || pid);
      const rawData = Array.isArray(hp?.cost_series) && hp.cost_series.length ? Array.from({ length: n }, (_, i) => Math.max(0, num(hp.cost_series[i], 0))) : alloc(num(r?.api_retail_value_usd ?? r?.window_cost_usd ?? hp?.window_cost_usd, 0));
      const total = round2(rawData.reduce((a, v) => a + v, 0));
      return total > 0 ? { project_id: pid, label, data: rawData, total } : null;
    }).filter(Boolean).sort((a, b) => b.total - a.total || a.label.localeCompare(b.label));

    const top = items.slice(0, effTopN), tail = items.slice(effTopN), tailIds = tail.map((t) => t.project_id);
    const oh = pHier.other_projects && typeof pHier.other_projects === "object" ? pHier.other_projects : null;
    const ohSeries = Array.isArray(oh?.cost_series) ? Array.from({ length: n }, (_, i) => Math.max(0, num(oh.cost_series[i], 0))) : alloc(num(oh?.window_cost_usd, 0));
    const otherData = Array.from({ length: n }, (_, i) => round4(ohSeries[i] + tail.reduce((s, t) => s + t.data[i], 0)));
    const otherTot = round2(otherData.reduce((a, v) => a + v, 0));

    const layerMap = {};
    top.forEach((it) => { layerMap[it.project_id] = it.data; });
    if (otherTot > 0) layerMap.__other__ = otherData;
    const cadSrc = pHier.dates?.length ? pHier : (bundle?.model_series?.dates?.length ? bundle.model_series : bundle?.home_billing?.daily_cost_by_pool);
    const binned = adaptivelyBin(srcDates, layerMap, Object.keys(layerMap), resolveCadence(cadSrc, srcDates, bundle));
    const series = top.map((it, idx) => ({ project_id: it.project_id, label: it.label, color: seriesColor(idx), data: binned.layers[it.project_id] || [], total: it.total }));
    const otherSeries = otherTot > 0 ? { project_id: "__other__", label: "Other", color: otherColor(), data: binned.layers.__other__ || [], total: otherTot } : null;
    return { dates: binned.dates, series, otherSeries, tailIds, totalUsd: round2(series.reduce((a, s) => a + s.total, 0) + (otherSeries?.total || 0)), stepHours: binned.stepHours, cadenceLabel: binned.cadenceLabel };
  }

  function resolveProjectSeries(bundle, projectsRows, topN = 6) {
    const effTopN = Math.max(1, Math.trunc(num(topN, 6)));
    const dcp = bundle?.home_billing?.daily_cost_by_project || bundle?.daily_cost_by_project;
    if (!dcp || !Array.isArray(dcp.dates) || !dcp.dates.length || !Array.isArray(dcp.series) || !dcp.series.length) {
      return resolveFallbackFromHierarchy(bundle, projectsRows, effTopN);
    }
    const rawDates = dcp.dates.map((d) => String(d || "")), n = rawDates.length;
    const valid = dcp.series.filter((s) => s && s.project_id && Array.isArray(s.data)).map((s) => ({
      project_id: String(s.project_id), label: String(s.label || s.project_id),
      data: Array.from({ length: n }, (_, i) => Math.max(0, num(s.data[i], 0))),
    })).filter((s) => s.data.some((v) => v > 0));
    const top = valid.slice(0, effTopN), tail = valid.slice(effTopN), tailIds = tail.map((t) => t.project_id);
    const rawOther = Array.isArray(dcp.other_series?.data) ? dcp.other_series.data : [];
    const otherData = Array.from({ length: n }, (_, i) => round4(Math.max(0, num(rawOther[i], 0)) + tail.reduce((s, t) => s + t.data[i], 0)));
    const hasOther = otherData.some((v) => v > 0);
    const layerMap = {};
    top.forEach((s) => { layerMap[s.project_id] = s.data; });
    if (hasOther) layerMap.__other__ = otherData;
    const binned = adaptivelyBin(rawDates, layerMap, Object.keys(layerMap), resolveCadence(dcp, rawDates, bundle));
    const series = top.map((s, idx) => {
      const data = binned.layers[s.project_id] || [];
      return { project_id: s.project_id, label: s.label, color: seriesColor(idx), data, total: round2(data.reduce((a, v) => a + v, 0)) };
    });
    const oData = binned.layers.__other__ || [], oTot = round2(oData.reduce((a, v) => a + v, 0));
    const otherSeries = hasOther && oTot > 0 ? { project_id: "__other__", label: "Other", color: otherColor(), data: oData, total: oTot } : null;
    return { dates: binned.dates, series, otherSeries, tailIds, totalUsd: round2(series.reduce((a, s) => a + s.total, 0) + (otherSeries?.total || 0)), stepHours: binned.stepHours, cadenceLabel: binned.cadenceLabel };
  }

  function resolveProjectColorMap(bundle, rows, topN = 6) {
    const srcBundle = bundle && !bundle.home_billing && !bundle.project_hierarchy && Array.isArray(bundle.series) && Array.isArray(bundle.dates)
      ? { home_billing: { daily_cost_by_project: bundle } }
      : bundle;
    const parsed = resolveProjectSeries(srcBundle, rows, topN), map = {}, oCol = otherColor();
    parsed.series.forEach((s, idx) => { map[s.project_id] = seriesColor(idx); });
    map.__other__ = oCol;
    map.__other_projects__ = oCol;
    parsed.tailIds.forEach((pid) => { if (!map[pid]) map[pid] = oCol; });
    const allRows = Array.isArray(rows) ? rows : (Array.isArray(bundle?.home_billing?.project_cost_rows) ? bundle.home_billing.project_cost_rows : []);
    allRows.forEach((r) => { const pid = String(r?.project_id || "").trim(); if (pid && !map[pid]) map[pid] = oCol; });
    (bundle?.project_hierarchy?.top_projects || []).forEach((p) => { const pid = String(p?.project_id || "").trim(); if (pid && !map[pid]) map[pid] = oCol; });
    return map;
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

  function buildTooltip(parsed, text, elev, spineCol, gridCol, axisFont) {
    return {
      trigger: "axis", renderMode: "html", axisPointer: { type: "shadow" }, confine: true,
      backgroundColor: elev, borderColor: spineCol, borderWidth: 1, extraCssText: "font-variant-numeric: tabular-nums;",
      textStyle: { color: text, fontSize: 12, fontFamily: axisFont },
      formatter: (params) => {
        const rawList = Array.isArray(params) ? params : (params ? [params] : []);
        if (!rawList.length) return "";
        const idx = num(rawList[0].dataIndex, 0);
        const hdr = formatTooltipBucket(parsed.dates[idx] ?? rawList[0].axisValueLabel ?? rawList[0].name, parsed.stepHours);
        const active = rawList.filter((p) => num(p?.value, 0) > 0), list = active.length ? active : rawList;
        let total = 0;
        const rows = list.map((p) => {
          const val = Math.max(0, num(p?.value, 0)); total += val;
          const dot = `<span style="display:inline-block;inline-size:8px;block-size:8px;border-radius:999px;background:${esc(safeCol(p?.color))};margin-inline-end:6px"></span>`;
          return `<div style="display:flex;align-items:center;justify-content:space-between;gap:14px;font-variant-numeric:tabular-nums"><span>${dot}${esc(p?.seriesName || "")}</span><strong>${esc(fmtUsd2(val))}</strong></div>`;
        }).join("");
        return `<div style="font-weight:700;margin-block-end:4px">${esc(hdr)}</div>${rows}<div style="display:flex;align-items:center;justify-content:space-between;gap:14px;margin-block-start:4px;padding-block-start:4px;border-block-start:1px solid ${esc(gridCol)};font-weight:700;font-variant-numeric:tabular-nums"><span>Total</span><span>${esc(fmtUsd2(total))}</span></div>`;
      },
    };
  }

  function buildProjectCostOption(bundle, projectsRows, opts = {}, parsedArg = null) {
    const parsed = parsedArg || resolveProjectSeries(bundle, projectsRows, opts?.topN ?? 6);
    const defs = parsed.series.map((s) => ({ name: s.label, color: s.color, data: s.data }));
    if (parsed.otherSeries) defs.push({ name: parsed.otherSeries.label, color: parsed.otherSeries.color, data: parsed.otherSeries.data });
    if (!parsed.dates.length || parsed.totalUsd <= 0 || !defs.length) return null;
    const dark = isDark(), text = readCss("--text-primary", dark ? "#F1F5F9" : "#0F172A"), muted = readCss("--text-muted", dark ? "#94A3B8" : "#475569");
    const gridCol = readCss("--border-hairline", dark ? "#1E293B" : "#E2E8F0"), spineCol = readCss("--border-strong", dark ? "#334155" : "#CBD5E1");
    const elev = readCss("--bg-elevated", dark ? "#1E293B" : "#F8FAFC"), axisFont = readCss("--font-mono", "monospace");
    const multiDay = new Set(parsed.dates.map((d) => String(d || "").slice(0, 10))).size > 1;
    const axisLabels = parsed.dates.map((d) => formatAxisBucketLabel(d, parsed.stepHours, multiDay));
    const widthPx = num(opts?.widthPx, 0), barMaxW = parsed.stepHours === 1 ? 18 : (parsed.stepHours >= 168 ? 30 : 24);
    const radius = parsed.dates.length > 31 ? 0 : [1, 1, 0, 0];
    let maxBin = 0;
    for (let i = 0; i < parsed.dates.length; i += 1) {
      let s = 0;
      for (let j = 0; j < defs.length; j += 1) s += num(defs[j].data[i], 0);
      if (s > maxBin) maxBin = s;
    }
    return {
      animation: false, backgroundColor: "transparent", tooltip: buildTooltip(parsed, text, elev, spineCol, gridCol, axisFont), legend: { show: false },
      grid: { left: maxBin >= 1000 ? 60 : 52, right: 16, top: 28, bottom: 26, containLabel: false },
      xAxis: { type: "category", data: axisLabels, axisLine: { lineStyle: { color: spineCol } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { color: muted, fontSize: 11, fontFamily: axisFont, hideOverlap: true, interval: widthPx > 0 && widthPx < 480 ? Math.max(1, Math.floor(parsed.dates.length / 3)) : "auto" } },
      yAxis: { type: "value", name: "USD", nameLocation: "end", nameGap: 10, nameTextStyle: { color: muted, fontSize: 11, fontFamily: axisFont }, min: 0, splitNumber: 4, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: muted, fontSize: 11, fontFamily: axisFont, margin: 8, formatter: fmtAxisUsd }, splitLine: { lineStyle: { color: gridCol, type: "dashed" } } },
      series: defs.map((sd) => ({ name: sd.name, type: "bar", stack: "proj_usd", barMaxWidth: barMaxW, emphasis: { focus: "series" }, itemStyle: { color: sd.color, borderColor: "transparent", borderWidth: 0, borderRadius: radius }, data: sd.data })),
    };
  }

  function disposeInstance() {
    if (projRo) { projRo.disconnect(); projRo = null; }
    projRoHost = null;
    if (projChart && typeof projChart.isDisposed === "function" && !projChart.isDisposed()) projChart.dispose();
    projChart = null;
  }

  function dispose() { disposeInstance(); lastState = null; lastWidthPx = 0; }

  function attachResizeObserver(host) {
    if (!host || typeof root.ResizeObserver !== "function") return;
    if (projRo && projRoHost === host) return;
    if (projRo) { projRo.disconnect(); projRo = null; projRoHost = null; }
    projRoHost = host;
    projRo = new root.ResizeObserver(() => resize());
    projRo.observe(host);
  }

  function render(arg1, arg2, arg3, arg4 = 6) {
    let hostEl = arg1, bundle = arg2, projectsRows = arg3, topN = arg4;
    const isBundleFirst = arg1 && typeof arg1 === "object" && !arg1.nodeType && typeof arg1.tagName !== "string" && typeof arg1.querySelector !== "function" && (arg1.home_billing || arg1.project_hierarchy || arg1.period || arg1.model_series || arg1.daily_cost_by_project || arg1.project_scope || arg1.kpis || arg2 == null || (arg2 && typeof arg2 === "object" && (arg2.hostEl || arg2.cardEl)));
    if (isBundleFirst) {
      bundle = arg1;
      const o = arg2 && typeof arg2 === "object" ? arg2 : {};
      hostEl = o.hostEl || o.cardEl?.querySelector?.("#v9ProjectCostOverTimeChart") || getEl("v9ProjectCostOverTimeChart");
      projectsRows = o.projectsRows;
      topN = o.topN ?? 6;
    }
    const host = typeof hostEl === "string" ? getEl(hostEl) : hostEl;
    lastState = { hostEl: host, bundle, projectsRows, topN };
    if (!host) return null;
    const parsed = resolveProjectSeries(bundle, projectsRows, topN);
    const widthPx = num(host.clientWidth, 0);
    const opt = buildProjectCostOption(bundle, projectsRows, { topN, widthPx }, parsed);
    if (!opt) { disposeInstance(); host.innerHTML = '<div class="v9-warmup-box">No project cost activity in this window.</div>'; return null; }
    if (typeof root.echarts === "undefined" || typeof root.echarts.init !== "function") {
      disposeInstance();
      const parts = parsed.series.slice(0, 4).map((s) => `${s.label} ${fmtUsd2(s.total)}`);
      if (parsed.otherSeries) parts.push(`Other ${fmtUsd2(parsed.otherSeries.total)}`);
      host.innerHTML = `<div class="v9-warmup-box v9-pool-chart-fallback" role="img" aria-label="Project cost over time ${esc(fmtUsd2(parsed.totalUsd))}" style="flex-direction:column;gap:0.38rem;font-variant-numeric:tabular-nums"><strong style="color:var(--text-primary)">${esc(parsed.cadenceLabel)} Project Cost · ${esc(fmtUsd2(parsed.totalUsd))}</strong><span>${esc(parts.join(" · "))}</span></div>`;
      return opt;
    }
    if (projChart && projChart.getDom?.() !== host) disposeInstance();
    if (host.clientWidth === 0 || host.clientHeight === 0) { attachResizeObserver(host); return opt; }
    if (host.querySelector?.(".v9-warmup-box")) host.innerHTML = "";
    if (!projChart || projChart.getDom?.() !== host || projChart.isDisposed?.()) { disposeInstance(); projChart = root.echarts.init(host, null, { renderer: "svg" }); }
    attachResizeObserver(host);
    projChart.setOption(opt, true);
    lastWidthPx = widthPx;
    if (host.clientWidth > 0 && host.clientHeight > 0) projChart.resize({ width: host.clientWidth, height: host.clientHeight });
    return opt;
  }

  function resize() {
    const host = lastState?.hostEl;
    if (!host || host.clientWidth === 0 || host.clientHeight === 0) return;
    if (projChart && !projChart.isDisposed?.() && projChart.getDom?.() === host) {
      const w = host.clientWidth, h = host.clientHeight;
      if (lastState?.bundle && (w < 480) !== (lastWidthPx < 480)) {
        const opt = buildProjectCostOption(lastState.bundle, lastState.projectsRows, { topN: lastState.topN, widthPx: w });
        if (opt) projChart.setOption(opt, true);
        lastWidthPx = w;
      }
      projChart.resize({ width: w, height: h });
    } else if (lastState?.bundle) render(host, lastState.bundle, lastState.projectsRows, lastState.topN);
  }

  if (typeof root.addEventListener === "function" && !V9._v9ProjectChartThemeBound) {
    V9._v9ProjectChartThemeBound = true;
    const onThemeOrPalette = () => { if (lastState?.hostEl && lastState?.bundle) render(lastState.hostEl, lastState.bundle, lastState.projectsRows, lastState.topN); };
    ["v9-theme-changed", "v9-palette-changed"].forEach((ev) => root.addEventListener(ev, onThemeOrPalette));
  }

  V9.BillingProjectChart = { buildProjectCostOption, resolveProjectColorMap, render, resize, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
