/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Cadence-Aware Daily Cost by Model Stacked Bar Chart & Breakdown Table */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const TABLE_ID = "daily_cost_models";
  const DEFAULT_SORT = { key: "cost", dir: "desc" };
  let poolChart = null, poolRo = null, poolRoHost = null, lastBundle = null, lastOpts = null, lastWidthPx = 0;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDark = () => String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round1 = (n) => Math.round(num(n, 0) * 10) / 10;
  const round2 = (n) => Math.round(num(n, 0) * 100) / 100;
  const round4 = (n) => Math.round(num(n, 0) * 10000) / 10000;
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(num(n, 0)).toLocaleString("en-US"));
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const fmtRate = (v) => { const n = num(v, NaN); return Number.isFinite(n) ? `$${n.toFixed(n > 0 && n < 0.1 ? 3 : 2)}` : ""; };
  const safeCol = (c) => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : "#2563EB");
  const mutedColor = () => safeCol(readCss("--v9-sunset-muted", readCss("--text-muted", isDark() ? "#94A3B8" : "#64748B")));
  const resolveApiColor = (dark) => safeCol(readCss("--v9-pool-api", readCss("--v9-api-1", dark ? "#FBBF24" : "#D97706")));

  function fmtTok(v) {
    if (typeof V9.fmtTok === "function") return V9.fmtTok(v);
    const n = num(v, 0), a = Math.abs(n);
    if (a === 0) return "0";
    if (a >= 1e9) return `${(n / 1e9).toFixed(2).replace(/\.00$/, "")}B`;
    if (a >= 1e6) return `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M`;
    return a >= 1e3 ? `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}K` : String(Math.round(n));
  }

  function fmtAxisUsd(v) {
    const n = num(v, 0), abs = Math.abs(n), cents = Math.round(abs * 100), sign = n < 0 && cents > 0 ? "-" : "";
    if (cents === 0) return "$0";
    if (cents % 100 === 0) return `${sign}$${(cents / 100).toLocaleString("en-US")}`;
    return `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function resolveModelColor(meta, mk, idx) {
    if (typeof V9.getModelColor === "function") {
      const dep = Boolean(meta?.deprecated ?? meta?.is_deprecated ?? meta?.is_sunset ?? meta?.is_retired);
      return safeCol(V9.getModelColor(meta || mk, meta?.vendor_family || meta?.pool_key || meta?.pool, dep));
    }
    return safeCol(typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(idx) : "#2563EB");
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

  function bucketLookupKey(raw, stepHours) {
    const s = String(raw || "").trim();
    if (stepHours === 1) { const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2})/.exec(s); return m ? `${m[1]} ${m[2]}` : s; }
    return stepHours >= 168 ? isoMonday(s) : s.slice(0, 10);
  }

  function resolveApiCostSeries(bundle) {
    const empty = { dates: [], data: [], total: 0, directApiUsd: 0, stepHours: 24, cadenceTag: "(Daily)", cadenceLabel: "Daily" };
    if (!bundle || typeof bundle !== "object") return empty;
    const isScoped = Boolean(bundle.project_scope);
    const dcp = isScoped
      ? (bundle.project_billing?.daily_cost_by_pool || bundle.project_scope?.daily_cost_by_pool || bundle.daily_cost_by_pool || {})
      : (bundle.home_billing?.daily_cost_by_pool || bundle.daily_cost_by_pool || {});
    const directApiUsd = round2(isScoped
      ? num(bundle.project_billing?.direct_api_usd ?? bundle.project_scope?.billing?.direct_api_usd ?? dcp.totals?.api, 0)
      : num(bundle.home_billing?.summary?.direct_api_usd ?? dcp.totals?.api, 0));
    const rawDates = Array.isArray(dcp.dates) ? dcp.dates.map((d) => String(d || "")) : [];
    const rawApi = Array.isArray(dcp.api_series) ? dcp.api_series : (Array.isArray(dcp.layers?.api) ? dcp.layers.api : []);
    if (!rawDates.length || !rawApi.length) return { ...empty, directApiUsd };
    const binned = adaptivelyBinSeries(rawDates, { api: rawApi }, ["api"], resolveCadence(dcp, rawDates, bundle));
    const data = binned.layers.api || [];
    const total = round2(data.reduce((a, v) => a + v, 0));
    return { dates: binned.dates, data, total, directApiUsd: Math.max(directApiUsd, total), stepHours: binned.stepHours, cadenceTag: binned.cadenceTag, cadenceLabel: binned.cadenceLabel };
  }

  function resolveModelMeta(bundle, mk) {
    const lists = [
      bundle?.project_scope?.billing?.model_rate_card, bundle?.project_billing?.model_rate_card,
      bundle?.home_billing?.model_rate_card, bundle?.model_rate_card,
      bundle?.project_scope?.model_usage_vs_target, bundle?.model_usage_vs_target,
      bundle?.model_balance, bundle?.model_breakdown, bundle?.project_scope?.model_breakdown,
    ];
    for (let i = 0; i < lists.length; i += 1) {
      const hit = Array.isArray(lists[i]) ? lists[i].find((r) => r && (r.model_key === mk || r.key === mk)) : null;
      if (hit) return hit;
    }
    return null;
  }

  function resolveModelSeries(bundle) {
    const empty = { mode: "model", dates: [], models: [], apiData: [], apiTotal: 0, directApiUsd: 0, totals: { all: 0 }, stepHours: 24, cadenceTag: "(Daily)", cadenceLabel: "Daily" };
    if (!bundle || typeof bundle !== "object") return empty;
    const hasCL = (o) => Boolean(o && o.cost_layers && typeof o.cost_layers === "object" && Object.keys(o.cost_layers).length);
    const ms = bundle.project_scope
      ? (hasCL(bundle.project_scope?.model_series) ? bundle.project_scope.model_series : (bundle.model_series || bundle.project_scope?.model_series || {}))
      : (hasCL(bundle.model_series) ? bundle.model_series : (bundle.project_scope?.model_series || bundle.model_series || {}));
    const apiInfo = resolveApiCostSeries(bundle);
    const rawDates = Array.isArray(ms.dates) ? ms.dates.map((d) => String(d || "")) : [];
    const costLayers = ms.cost_layers && typeof ms.cost_layers === "object" ? ms.cost_layers : {};
    const rawKeys = Array.from(new Set([...(Array.isArray(ms.keys) ? ms.keys : []), ...Object.keys(costLayers)])).filter((k) => Array.isArray(costLayers[k]));
    if (!rawDates.length || !rawKeys.length) {
      return (apiInfo.dates.length && apiInfo.total > 0)
        ? { ...empty, dates: apiInfo.dates, apiData: apiInfo.data.slice(), apiTotal: apiInfo.total, directApiUsd: apiInfo.directApiUsd, totals: { all: apiInfo.total }, stepHours: apiInfo.stepHours, cadenceTag: apiInfo.cadenceTag, cadenceLabel: apiInfo.cadenceLabel }
        : { ...empty, directApiUsd: apiInfo.directApiUsd, stepHours: apiInfo.stepHours, cadenceTag: apiInfo.cadenceTag, cadenceLabel: apiInfo.cadenceLabel };
    }
    const binned = adaptivelyBinSeries(rawDates, costLayers, rawKeys, resolveCadence(ms, rawDates, bundle)), apiMap = new Map();
    if (apiInfo.total > 0) apiInfo.dates.forEach((d, i) => { const bk = bucketLookupKey(d, binned.stepHours); apiMap.set(bk, (apiMap.get(bk) || 0) + num(apiInfo.data[i], 0)); });
    let apiData = binned.dates.map((d) => round4(apiMap.get(bucketLookupKey(d, binned.stepHours)) || 0));
    if (apiInfo.total > 0 && apiData.every((v) => v <= 0) && apiInfo.dates.length === binned.dates.length) apiData = apiInfo.data.slice();
    const apiTotal = round2(apiData.reduce((a, v) => a + v, 0));
    const models = rawKeys.map((mk, idx) => {
      const data = binned.layers[mk] || [], total = round2(data.reduce((a, v) => a + v, 0));
      if (total <= 0 && !data.some((v) => v > 0)) return null;
      const meta = resolveModelMeta(bundle, mk), col = resolveModelColor(meta, mk, idx);
      return { key: mk, name: String(meta?.label || meta?.short_label || ms.labels?.[mk] || mk), legName: String(meta?.short_label || meta?.label || ms.labels?.[mk] || mk), color: col, data, total };
    }).filter(Boolean).sort((a, b) => b.total - a.total);
    return { mode: "model", dates: binned.dates, models, apiData, apiTotal, directApiUsd: apiInfo.directApiUsd, totals: { all: round2(models.reduce((a, m) => a + m.total, 0) + apiTotal) }, stepHours: binned.stepHours, cadenceTag: binned.cadenceTag, cadenceLabel: binned.cadenceLabel };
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

  function buildCostTooltip(parsed, text, elev, spineCol, gridCol, axisFont) {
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

  function buildDailyModelCostOption(bundle, opts = {}, parsedArg = null) {
    const parsed = parsedArg || resolveModelSeries(bundle), dark = isDark();
    const defs = parsed.models.map((m) => ({ name: m.name, color: m.color, stack: "model_usd", data: m.data.slice() }));
    if (parsed.apiTotal > 0 || parsed.apiData?.some((v) => v > 0)) defs.push({ name: "Metered Gemini API", color: resolveApiColor(dark), stack: "model_usd", data: parsed.apiData.slice() });
    if (!parsed?.dates?.length || parsed.totals.all <= 0 || !defs.length) return null;
    const text = readCss("--text-primary", dark ? "#F1F5F9" : "#0F172A"), muted = readCss("--text-muted", dark ? "#94A3B8" : "#475569");
    const gridCol = readCss("--border-hairline", dark ? "#1E293B" : "#E2E8F0"), spineCol = readCss("--border-strong", dark ? "#334155" : "#CBD5E1");
    const elev = readCss("--bg-elevated", dark ? "#1E293B" : "#F8FAFC"), axisFont = readCss("--font-mono", "monospace");
    const multiDay = new Set(parsed.dates.map((d) => String(d || "").slice(0, 10))).size > 1;
    const axisLabels = parsed.dates.map((d) => formatAxisBucketLabel(d, parsed.stepHours, multiDay));
    const widthPx = num(opts.widthPx, 0), barMaxW = parsed.stepHours === 1 ? 18 : (parsed.stepHours >= 168 ? 30 : 24);
    const radius = parsed.dates.length > 31 ? 0 : [1, 1, 0, 0];
    let maxBin = 0;
    for (let i = 0; i < parsed.dates.length; i += 1) {
      let binSum = 0;
      for (let s = 0; s < defs.length; s += 1) binSum += num(defs[s].data[i], 0);
      if (binSum > maxBin) maxBin = binSum;
    }
    const series = defs.map((sd) => ({ name: sd.name, type: "bar", stack: sd.stack, barMaxWidth: barMaxW, emphasis: { focus: "series" }, itemStyle: { color: sd.color, borderColor: "transparent", borderWidth: 0, borderRadius: radius }, data: sd.data }));
    return {
      animation: false, backgroundColor: "transparent", tooltip: buildCostTooltip(parsed, text, elev, spineCol, gridCol, axisFont), legend: { show: false },
      grid: { left: maxBin >= 1000 ? 60 : 52, right: 16, top: 28, bottom: 26, containLabel: false },
      xAxis: { type: "category", data: axisLabels, axisLine: { lineStyle: { color: spineCol } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { color: muted, fontSize: 11, fontFamily: axisFont, hideOverlap: true, interval: widthPx > 0 && widthPx < 480 ? Math.max(1, Math.floor(parsed.dates.length / 3)) : "auto" } },
      yAxis: { type: "value", name: "USD", nameLocation: "end", nameGap: 10, nameTextStyle: { color: muted, fontSize: 11, fontFamily: axisFont }, min: 0, splitNumber: 4, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: muted, fontSize: 11, fontFamily: axisFont, margin: 8, formatter: fmtAxisUsd }, splitLine: { lineStyle: { color: gridCol, type: "dashed" } } },
      series,
    };
  }

  function buildModelTableRows(bundle, parsedArg = null) {
    if (!bundle || typeof bundle !== "object") return [];
    const parsed = parsedArg || resolveModelSeries(bundle), isScoped = Boolean(bundle.project_scope);
    const usageList = isScoped
      ? (Array.isArray(bundle.project_scope?.model_usage_vs_target) ? bundle.project_scope.model_usage_vs_target : (Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : []))
      : (Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : []);
    const rateList = isScoped
      ? ([bundle.project_scope?.billing?.model_rate_card, bundle.project_billing?.model_rate_card, bundle.model_rate_card].find((a) => Array.isArray(a) && a.length) || [])
      : ([bundle.home_billing?.model_rate_card, bundle.model_rate_card].find((a) => Array.isArray(a) && a.length) || []);

    const chartMap = new Map((parsed.models || []).map((m) => [m.key, m]));
    const usageMap = new Map(), rateMap = new Map(), keys = [];
    const addKey = (k) => { if (k && !keys.includes(k)) keys.push(k); };
    usageList.forEach((r) => { const k = String(r?.model_key || r?.key || "").trim(); if (k) { usageMap.set(k, r); addKey(k); } });
    rateList.forEach((r) => { const k = String(r?.model_key || r?.key || "").trim(); if (k) { rateMap.set(k, r); addKey(k); } });
    (parsed.models || []).forEach((m) => addKey(m.key));

    const rows = keys.map((mk, idx) => {
      const u = usageMap.get(mk) || null, rc = rateMap.get(mk) || null, cm = chartMap.get(mk) || null;
      const merged = { ...(u || {}), ...(rc || {}) };
      const label = String(rc?.label || u?.label || rc?.short_label || u?.short_label || cm?.name || mk);
      const calls = num(u?.actual_calls ?? rc?.actual_calls, 0);
      const tokens = num(u?.est_tokens ?? u?.tokens ?? rc?.est_tokens ?? rc?.tokens, 0);
      let costUsd = round2(rc?.api_retail_usd ?? rc?.est_cost_usd ?? u?.api_retail_usd ?? u?.est_cost_usd ?? (u?.cost_usd_micros != null ? num(u.cost_usd_micros) / 1e6 : 0));
      if (costUsd <= 0 && cm?.total > 0) costUsd = round2(cm.total);
      if (costUsd <= 0 && calls <= 0 && tokens <= 0) return null;
      const inR = rc?.input_usd_per_1m ?? u?.input_usd_per_1m, caR = rc?.cached_usd_per_1m ?? u?.cached_usd_per_1m, outR = rc?.output_usd_per_1m ?? u?.output_usd_per_1m;
      let rateText = "—", rateSort = -1;
      if (inR != null && outR != null) {
        const cVal = caR != null ? caR : num(inR, 0) * 0.25;
        rateText = `${fmtRate(inR)} / ${fmtRate(cVal)} / ${fmtRate(outR)}`;
        rateSort = num(inR, 0);
      } else if (rc?.rate_label || u?.rate_label) {
        rateText = String(rc?.rate_label || u?.rate_label);
        rateSort = num((rateText.match(/\$?(\d+(?:\.\d+)?)/) || [])[1], 0);
      }
      const isDep = Boolean(merged.deprecated ?? merged.is_deprecated ?? merged.is_sunset ?? merged.is_retired);
      const color = cm?.color || (isDep ? mutedColor() : resolveModelColor(merged, mk, idx));
      return { model_key: mk, label, color, actual_calls: calls, tokens, rate_text: rateText, rate_sort: rateSort, cost_usd: costUsd, raw_share_pct: num(u?.cost_share_pct ?? rc?.cost_share_pct, 0), is_api: false, raw: merged };
    }).filter(Boolean);

    const apiUsd = parsed.apiTotal > 0 ? parsed.apiTotal : round2(parsed.directApiUsd);
    if (apiUsd > 0) {
      const hasApiSeries = parsed.apiTotal > 0 || parsed.apiData?.some((v) => v > 0);
      rows.push({ model_key: "__metered_api__", label: "Metered Gemini API", color: hasApiSeries ? resolveApiColor(isDark()) : mutedColor(), actual_calls: 0, tokens: 0, rate_text: "Metered", rate_sort: -1, cost_usd: apiUsd, raw_share_pct: 0, is_api: true, raw: {} });
    }
    const totCost = rows.reduce((a, r) => a + r.cost_usd, 0);
    rows.forEach((r) => { r.cost_share_pct = totCost > 0 ? round1((r.cost_usd / totCost) * 100) : round1(r.raw_share_pct); });
    return rows;
  }

  function resolveLocalSort(tableId) {
    const st = (V9.state = V9.state || {});
    if (!st.tableSort || typeof st.tableSort !== "object") st.tableSort = {};
    if (!st.tableSort[tableId]) st.tableSort[tableId] = { ...DEFAULT_SORT };
    return V9.TableSort?.getSort ? V9.TableSort.getSort(tableId) : st.tableSort[tableId];
  }

  function sortModelTableRows(rows, extractors) {
    if (V9.TableSort?.sortItems) { resolveLocalSort(TABLE_ID); return V9.TableSort.sortItems(rows, TABLE_ID, extractors); }
    const cur = resolveLocalSort(TABLE_ID), spec = extractors[cur.key], getVal = typeof spec === "function" ? spec : spec?.get;
    if (typeof getVal !== "function") return rows.slice();
    const isText = spec?.type === "text", f = cur.dir === "asc" ? 1 : -1;
    return rows.map((item, idx) => ({ item, idx, v: getVal(item) })).sort((a, b) => {
      const c = isText ? String(a.v || "").localeCompare(String(b.v || ""), undefined, { numeric: true, sensitivity: "base" }) : (num(a.v, 0) - num(b.v, 0));
      return c !== 0 ? c * f : a.idx - b.idx;
    }).map((e) => e.item);
  }

  function renderCostShareCell(r, scaleMax, isLive, spanTag, bundle) {
    const CB = V9.CaliperBars;
    if (CB?.renderCaliperShareBar && CB?.resolveCaliperShares) {
      const cal = CB.resolveCaliperShares(r.raw || {}, "cost", isLive);
      return CB.renderCaliperShareBar({ sharePct: r.cost_share_pct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7, live5h: cal.live5, live7d: cal.live7, color: r.color, scaleMax, spanTag, bundle });
    }
    const den = scaleMax > 0 ? scaleMax : 100, fill = Math.min(100, Math.max(0, (r.cost_share_pct / den) * 100));
    return `<span class="v9-inline-share"><span class="va-inline-bar" role="img" aria-label="${r.cost_share_pct.toFixed(1)}% cost share"><span class="va-inline-bar-fill" style="inline-size:${fill.toFixed(1)}%;background:${esc(r.color)}"></span></span><span class="v9-inline-pct">${r.cost_share_pct.toFixed(1)}%</span></span>`;
  }

  function renderModelTable(wrap, bundle, parsedArg = null) {
    if (!wrap) return;
    const rows = buildModelTableRows(bundle, parsedArg), isLive = bundle?.live !== false && (!bundle?.period || bundle.period.live !== false);
    const spanTag = (typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag(bundle) : "") || "Span";
    const CB = V9.CaliperBars, TS = V9.TableSort;
    const scalePts = rows.map((r) => {
      const cal = CB?.resolveCaliperShares ? CB.resolveCaliperShares(r.raw || {}, "cost", isLive) : null;
      return { sharePct: r.cost_share_pct, last5hPct: cal?.pct5 || 0, last7dPct: cal?.pct7 || 0, prev5hPct: cal?.prev5 || 0, prev7dPct: cal?.prev7 || 0 };
    });
    const maxPct = rows.reduce((m, r) => Math.max(m, r.cost_share_pct), 0);
    const scaleMax = CB?.computeTableScaleMax ? CB.computeTableScaleMax(scalePts) : (maxPct <= 50 ? 50 : (maxPct <= 75 ? 75 : 100));
    const sorted = sortModelTableRows(rows, {
      model: { type: "text", get: (r) => r.label }, share: (r) => r.cost_share_pct * 1e6 + r.cost_usd,
      calls: (r) => r.actual_calls, tokens: (r) => r.tokens, rate: (r) => r.rate_sort, cost: (r) => r.cost_usd,
    });
    const th = (key, label, opts = {}) => {
      if (TS?.thHtml) { resolveLocalSort(TABLE_ID); return TS.thHtml(TABLE_ID, key, label, opts); }
      const cls = opts.cls ? ` class="${esc(opts.cls)}"` : "", sc = opts.scale ? `<span class="v9-th-scale">${esc(opts.scale)}</span>` : "";
      return `<th scope="col"${cls}><button type="button" class="v9-th-sort" data-sort-table="${TABLE_ID}" data-sort-key="${esc(key)}"><span class="v9-th-lbl">${esc(label)}</span>${sc}</button></th>`;
    };
    const head = `<tr>${th("model", "Model", { type: "text" })}${th("share", "Cost Share", { cls: "v9-col-share-caliper", scale: ` · 0–${scaleMax}%` })}${th("calls", "Calls", { cls: "num" })}${th("tokens", "Tokens", { cls: "num" })}${th("rate", "Rate", { cls: "num" })}${th("cost", "Cost", { cls: "num" })}</tr>`;
    const body = sorted.length ? sorted.map((r) => {
      const callsTxt = r.is_api && r.actual_calls <= 0 ? "—" : fmtNum(r.actual_calls), tokTxt = r.is_api && r.tokens <= 0 ? "—" : fmtTok(r.tokens);
      return `<tr class="v9-row-compact"><td><span class="v9-swatch-dot" style="background:${esc(r.color)}"></span><span class="v9-cell-main">${esc(r.label)}</span></td><td class="v9-bar-cell">${renderCostShareCell(r, scaleMax, isLive, spanTag, bundle)}</td><td class="num v9-mono-num">${esc(callsTxt)}</td><td class="num v9-mono-num">${esc(tokTxt)}</td><td class="num v9-mono-num">${esc(r.rate_text)}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(r.cost_usd))}</td></tr>`;
    }).join("") : `<tr class="v9-empty-row"><td colspan="6" class="v9-cell-sub">No model cost activity in this window.</td></tr>`;

    wrap.innerHTML = `<div class="v9-bill-table-scroll" role="region" tabindex="0" aria-label="Model cost breakdown"><table class="v9-table booktabs v9-bill-table" data-v9-table="${TABLE_ID}"><thead>${head}</thead><tbody>${body}</tbody></table></div>`;
    const tbl = wrap.querySelector?.(`table[data-v9-table="${TABLE_ID}"]`) || null;
    if (tbl && TS?.bindSortHeaders) TS.bindSortHeaders(tbl, TABLE_ID, () => renderModelTable(wrap, lastBundle || bundle), () => sorted.length);
    else if (tbl && typeof tbl.addEventListener === "function") {
      tbl.addEventListener("click", (ev) => {
        const btn = ev?.target?.closest?.(`button[data-sort-table="${TABLE_ID}"]`);
        if (!btn) return;
        const key = btn.getAttribute("data-sort-key") || "cost", cur = resolveLocalSort(TABLE_ID);
        if (cur.key === key) cur.dir = cur.dir === "asc" ? "desc" : "asc"; else { cur.key = key; cur.dir = key === "model" ? "asc" : "desc"; }
        renderModelTable(wrap, lastBundle || bundle);
      });
    }
  }

  function hideStaleEl(el) { if (el) { el.innerHTML = ""; el.hidden = true; if (el.style) el.style.display = "none"; } }

  function syncCardMeta(parsed, cardEl, bundle) {
    const titleEl = cardEl?.querySelector?.("#v9DailyPoolTitle") || getEl("v9DailyPoolTitle") || null;
    if (titleEl) titleEl.textContent = "Daily Cost by Model";
    const subEl = cardEl?.querySelector?.("#v9DailyPoolSub") || getEl("v9DailyPoolSub") || null;
    if (subEl) {
      const spanTag = typeof V9.getActiveSpanTag === "function" ? String(V9.getActiveSpanTag(bundle) || "").trim() : "", cadLbl = parsed?.cadenceLabel || "Daily";
      const nSeries = (parsed?.models?.length || 0) + (parsed?.apiTotal > 0 ? 1 : 0);
      const prefix = spanTag && spanTag.toLowerCase() !== cadLbl.toLowerCase() ? `${spanTag} ${cadLbl}` : cadLbl;
      subEl.textContent = nSeries > 0 ? `${prefix} · ${nSeries} ${nSeries === 1 ? "model" : "models"}` : prefix;
    }
    hideStaleEl(cardEl?.querySelector?.("#v9DailyCostModeGroup") || getEl("v9DailyCostModeGroup"));
    hideStaleEl(cardEl?.querySelector?.("#v9DailyPoolLegend") || getEl("v9DailyPoolLegend"));
  }

  function ensureCardDom(opts) {
    const rawCard = opts?.cardEl || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost");
    const cardEl = rawCard && rawCard.id !== "v9DailyPoolCostChart" ? rawCard : null;
    let host = opts?.hostEl || getEl("v9DailyPoolCostChart") || cardEl?.querySelector?.("#v9DailyPoolCostChart") || (rawCard?.id === "v9DailyPoolCostChart" ? rawCard : null);
    if (cardEl && !host) {
      cardEl.innerHTML = `<div class="v9-card-head"><div class="v9-analytics-bar-grp"><h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Cost by Model</h2><span id="v9DailyPoolSub" class="v9-card-sub"></span></div></div><div id="v9DailyPoolCostChart" class="v9-echarts-host v9-echarts-host-daily" aria-label="Daily cost by model chart"></div><div id="v9DailyModelTableWrap" class="v9-daily-model-table-wrap"></div>`;
      host = cardEl.querySelector?.("#v9DailyPoolCostChart") || getEl("v9DailyPoolCostChart") || null;
    }
    let tableWrap = cardEl?.querySelector?.("#v9DailyModelTableWrap") || getEl("v9DailyModelTableWrap") || null;
    if (!tableWrap && host && typeof document !== "undefined" && typeof document.createElement === "function") {
      tableWrap = document.createElement("div");
      tableWrap.setAttribute("id", "v9DailyModelTableWrap");
      tableWrap.setAttribute("class", "v9-daily-model-table-wrap");
      if (host.parentNode && typeof host.parentNode.insertBefore === "function") host.parentNode.insertBefore(tableWrap, host.nextSibling || null);
      else if (cardEl && typeof cardEl.appendChild === "function") cardEl.appendChild(tableWrap);
    }
    return { cardEl, host, tableWrap };
  }

  function disposeInstance() {
    if (poolRo) { poolRo.disconnect(); poolRo = null; }
    poolRoHost = null;
    if (poolChart && typeof poolChart.isDisposed === "function" && !poolChart.isDisposed()) poolChart.dispose();
    poolChart = null;
  }
  function dispose() { disposeInstance(); lastBundle = null; lastOpts = null; lastWidthPx = 0; }
  function attachResizeObserver(host) {
    if (!host || typeof root.ResizeObserver !== "function") return;
    if (poolRo && poolRoHost === host) return;
    if (poolRo) { poolRo.disconnect(); poolRo = null; poolRoHost = null; }
    poolRoHost = host;
    poolRo = new root.ResizeObserver(() => resize());
    poolRo.observe(host);
  }

  function renderFallbackSummary(host, parsed) {
    const slotLbl = parsed.stepHours === 1 ? "hours" : (parsed.stepHours >= 168 ? "weeks" : "days");
    const parts = (parsed.models || []).slice(0, 5).map((m) => `${m.legName} ${fmtUsd2(m.total)}`);
    if (parsed.apiTotal > 0) parts.push(`API ${fmtUsd2(parsed.apiTotal)}`);
    const aria = `${parsed.cadenceLabel} cost by model total ${fmtUsd2(parsed.totals.all)}`;
    host.innerHTML = `<div class="v9-warmup-box v9-pool-chart-fallback" role="img" aria-label="${esc(aria)}" style="flex-direction:column;gap:0.38rem;font-variant-numeric:tabular-nums"><strong style="color:var(--text-primary)">${esc(parsed.cadenceLabel)} Cost by Model · ${esc(fmtUsd2(parsed.totals.all))}</strong><span>${esc(parts.join(" · "))} (${parsed.dates.length} ${slotLbl})</span></div>`;
  }

  function renderDailyPoolCostChart(bundle, opts = {}) {
    lastBundle = bundle; lastOpts = opts;
    const parsed = resolveModelSeries(bundle), { cardEl, host, tableWrap } = ensureCardDom(opts);
    syncCardMeta(parsed, cardEl, bundle);
    renderModelTable(tableWrap, bundle, parsed);
    if (!host) return null;
    const cw = num(host.clientWidth, 0), widthPx = cw > 0 ? cw : num(opts.widthPx, 0);
    const opt = buildDailyModelCostOption(bundle, { ...opts, widthPx }, parsed);
    if (!opt) { disposeInstance(); host.innerHTML = '<div class="v9-warmup-box">No cost activity in this window.</div>'; return null; }
    if (typeof root.echarts === "undefined" || typeof root.echarts.init !== "function") { disposeInstance(); renderFallbackSummary(host, parsed); return opt; }
    if (poolChart && poolChart.getDom?.() !== host) disposeInstance();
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
    if (poolChart && !poolChart.isDisposed?.() && poolChart.getDom?.() === host) {
      const w = host.clientWidth, h = host.clientHeight;
      if (lastBundle && (w < 480) !== (lastWidthPx < 480)) {
        const opt = buildDailyModelCostOption(lastBundle, { ...(lastOpts || {}), widthPx: w });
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

  V9.BillingPoolChart = { buildDailyModelCostOption, buildModelTableRows, renderDailyPoolCostChart, resize, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
