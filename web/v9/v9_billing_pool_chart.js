/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Cadence-Aware Daily Cost by Model Stacked Bar Chart & Breakdown Table */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const TABLE_ID = "daily_cost_models";
  const DEFAULT_SORT = { key: "market", dir: "desc" };
  let poolChart = null, poolRo = null, poolRoHost = null, lastBundle = null, lastOpts = null, lastWidthPx = 0, lastEffRes = "", lastSubDayAvail;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDark = () => String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round1 = (n) => Math.round(num(n, 0) * 10) / 10, round2 = (n) => Math.round(num(n, 0) * 100) / 100, round4 = (n) => Math.round(num(n, 0) * 10000) / 10000;
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const fmtRate = (v) => { const n = num(v, NaN); return Number.isFinite(n) ? `$${n.toFixed(n > 0 && n < 0.1 ? 3 : 2)}` : ""; };
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "#2563EB");
  const mutedColor = () => safeCol(readCss("--v9-sunset-muted", readCss("--text-muted", isDark() ? "#94A3B8" : "#64748B")));
  const slateColor = () => safeCol(V9.UiShared?.slateColor ? V9.UiShared.slateColor() : mutedColor());
  const depModelColor = (meta, idx) => safeCol(V9.getDeprecatedModelColor ? V9.getDeprecatedModelColor(meta, idx) : readCss("--v9-dep-0", isDark() ? "rgba(203, 213, 225, 0.22)" : "rgba(15, 23, 42, 0.26)"));
  const depGroupColor = () => safeCol(V9.getDeprecatedGroupColor ? V9.getDeprecatedGroupColor() : readCss("--v9-dep-group", isDark() ? "rgba(203, 213, 225, 0.18)" : "rgba(15, 23, 42, 0.22)"));
  const isModelDeprecated = (o) => Boolean(o && (o.is_deprecated || o.deprecated || o.is_sunset || o.is_retired));
  const normModelLabel = (raw, fb) => {
    const out = V9.UiShared?.normalizeModelLabel ? V9.UiShared.normalizeModelLabel(raw) : "";
    if (out) return out;
    const src = raw && typeof raw === "object" ? (raw.label || raw.short_label || raw.model_key || raw.key || "") : raw;
    return String(src || fb || "").trim();
  };
  const isMeteredFake = (mk, lbl) => {
    const k = String(mk || "").trim().toLowerCase(), l = String(lbl || "").trim().toLowerCase();
    return k === "__metered_api__" || k === "metered" || k === "api" || l === "metered gemini api" || l === "metered";
  };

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
    if (isModelDeprecated(meta)) return depModelColor(meta, idx);
    if (typeof V9.getModelColor === "function") return safeCol(V9.getModelColor(meta || mk, meta?.vendor_family || meta?.pool_key || meta?.pool, false));
    return safeCol(typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(idx) : "#2563EB");
  }

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const SUBDAY_RE = /(?:T|\s)\d{2}(?::\d{2})?$/;
  const hasHourly = (arr) => Array.isArray(arr) && arr.some((d) => SUBDAY_RE.test(String(d || "")));
  const slotUnit = (sh) => (sh === 1 ? "hours" : (sh < 24 ? `${sh}h buckets` : (sh === 48 ? "2-day buckets" : (sh === 336 ? "2-week buckets" : (sh >= 720 ? "months" : (sh >= 168 ? "weeks" : "days"))))));
  const fmtMonthBucket = (s) => { const mm = /^(\d{4})-(\d{2})/.exec(s); return mm && +mm[2] >= 1 && +mm[2] <= 12 ? `${MONTHS[+mm[2] - 1]} ${mm[1]}` : ""; };

  function isoMonday(ds) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ds || "").trim());
    if (!m) return String(ds || "").trim().slice(0, 10);
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    return d.toISOString().slice(0, 10);
  }

  function resolveCadence(src, dates, bundle) {
    const sh = num(src?.step_hours, 0), res = String(src?.resolution || src?.cadence || "").trim().toLowerCase();
    if (sh === 6 || res === "6h") return { stepHours: 6, tag: "(6h)", label: "6h" };
    if (sh === 12 || res === "12h") return { stepHours: 12, tag: "(12h)", label: "12h" };
    if (sh === 1 || res === "1h" || res.includes("hour") || dates.some((d) => /\d{2}:\d{2}/.test(String(d || "")))) return { stepHours: 1, tag: "(Hourly)", label: "Hourly" };
    if (sh === 48 || res === "2d") return { stepHours: 48, tag: "(2-Day)", label: "2-Day" };
    if (sh >= 720 || res === "1mo" || res.includes("month")) return { stepHours: 720, tag: "(Monthly)", label: "Monthly" };
    if (sh === 336 || res === "2w") return { stepHours: 336, tag: "(2-Week)", label: "2-Week" };
    if (sh >= 168 || res.includes("week")) return { stepHours: 168, tag: "(Weekly)", label: "Weekly" };
    if (sh === 24 || res.includes("daily") || res.includes("24h")) return { stepHours: 24, tag: "(Daily)", label: "Daily" };
    const fbTag = V9.Analytics?.resolveCadenceTag?.(bundle) || "(Daily)";
    return fbTag === "(Hourly)" ? { stepHours: 1, tag: "(Hourly)", label: "Hourly" } : (fbTag === "(Weekly)" ? { stepHours: 168, tag: "(Weekly)", label: "Weekly" } : { stepHours: 24, tag: "(Daily)", label: "Daily" });
  }

  const resolvePlotW = (PG, cw) => { const w = num(cw, 0) > 0 ? num(cw, 0) : num(getEl("v9DailyPoolCostChart")?.clientWidth, 0); return (PG.containerToPlotWidth ? PG.containerToPlotWidth(w) : (w > 0 ? Math.max(200, Math.round(w - 68)) : 0)) || (PG.measureActivePlotWidth ? PG.measureActivePlotWidth() : 0); };
  const resolveEffRes = (PG, bundle, plotW, subDay) => {
    const tf = V9.state?.timeframe || "month", mode = V9.state?.mode || "to_date", reqRes = (V9.state?.preferredResolution !== undefined ? V9.state.preferredResolution : V9.state?.resolution) || (PG.defaultResolutionFor ? PG.defaultResolutionFor(tf, mode, bundle, plotW) : "");
    return reqRes ? (PG.autoCoarsenResolution ? PG.autoCoarsenResolution(tf, mode, reqRes, plotW, { bundle, offset: V9.state?.offset || 0, ...(typeof subDay === "boolean" ? { subDayAvailable: subDay } : {}) }) : reqRes) : "";
  };
  function adaptivelyBinSeries(rawDates, rawLayers, keys, cad, bundle, plotWidth) {
    const dates = Array.isArray(rawDates) ? rawDates.map((d) => String(d || "").trim()) : [], n = dates.length;
    const cleanLayer = (k) => { const a = Array.isArray(rawLayers?.[k]) ? rawLayers[k] : []; return Array.from({ length: n }, (_, i) => Math.max(0, num(a[i], 0))); };
    if (!n) { const empty = {}; keys.forEach((k) => { empty[k] = []; }); return { dates: [], layers: empty, stepHours: cad.stepHours, cadenceTag: cad.tag, cadenceLabel: cad.label, effRes: "", subDayAvail: false }; }
    const PG = V9.PeriodGrid, subDayAvail = dates.some((d) => SUBDAY_RE.test(String(d || "")));
    const plotW = PG?.binSeries ? resolvePlotW(PG, plotWidth) : 0, effRes = PG?.binSeries ? resolveEffRes(PG, bundle, plotW, subDayAvail) : "";
    if (effRes) {
      const b = PG.binSeries(dates, rawLayers, keys, effRes, { plotWidth: plotW }), outLayers = {};
      keys.forEach((k) => { outLayers[k] = (Array.isArray(b.layers?.[k]) ? b.layers[k] : []).map(round4); });
      return { dates: b.dates || [], layers: outLayers, stepHours: b.stepHours || 24, cadenceTag: b.cadenceTag || "(Daily)", cadenceLabel: b.cadenceLabel || "Daily", effRes, subDayAvail };
    }
    const isHourly = cad.stepHours < 24 || dates.some((d) => /\d{2}:\d{2}/.test(d)), daySet = new Set(dates.map((d) => d.slice(0, 10)).filter(Boolean));
    const binDaily = isHourly && daySet.size >= 4 && daySet.size <= 420, binWeekly = (isHourly && daySet.size > 420) || (!isHourly && cad.stepHours < 168 && daySet.size > 420);
    if (!binDaily && !binWeekly) {
      const outLayers = {}; keys.forEach((k) => { outLayers[k] = cleanLayer(k).map(round4); });
      const eff = isHourly && cad.stepHours >= 24 ? { stepHours: 1, tag: "(Hourly)", label: "Hourly" } : cad;
      return { dates, layers: outLayers, stepHours: eff.stepHours, cadenceTag: eff.tag, cadenceLabel: eff.label, effRes: "", subDayAvail };
    }
    const weekly = binWeekly, buckets = new Map(), cols = keys.map(cleanLayer);
    for (let i = 0; i < n; i += 1) { const day = dates[i].slice(0, 10); if (!day) continue; const bKey = weekly ? isoMonday(day) : day, acc = buckets.get(bKey) || new Array(keys.length).fill(0); for (let j = 0; j < keys.length; j += 1) acc[j] += cols[j][i]; buckets.set(bKey, acc); }
    const outDates = Array.from(buckets.keys()).sort(), outLayers = {};
    keys.forEach((k, j) => { outLayers[k] = outDates.map((bk) => round4(buckets.get(bk)[j])); });
    return { dates: outDates, layers: outLayers, stepHours: weekly ? 168 : 24, cadenceTag: weekly ? "(Weekly)" : "(Daily)", cadenceLabel: weekly ? "Weekly" : "Daily", effRes: "", subDayAvail };
  }

  function resolveModelMeta(bundle, mk) {
    const lists = [bundle?.project_scope?.billing?.model_rate_card, bundle?.project_billing?.model_rate_card, bundle?.home_billing?.model_rate_card, bundle?.model_rate_card, bundle?.project_scope?.model_usage_vs_target, bundle?.model_usage_vs_target, bundle?.model_balance, bundle?.model_breakdown, bundle?.project_scope?.model_breakdown];
    let merged = null, dep = false;
    for (let i = lists.length - 1; i >= 0; i -= 1) {
      const hit = Array.isArray(lists[i]) ? lists[i].find((r) => r && (r.model_key === mk || r.key === mk)) : null;
      if (hit) { merged = Object.assign(merged || {}, hit); if (isModelDeprecated(hit)) dep = true; }
    }
    if (merged && dep) merged.deprecated = true;
    return merged;
  }

  function resolveModelSeries(bundle, plotWidth = 0) {
    const empty = { mode: "model", dates: [], models: [], totals: { all: 0 }, stepHours: 24, cadenceTag: "(Daily)", cadenceLabel: "Daily", effRes: "", subDayAvail: false };
    if (!bundle || typeof bundle !== "object") return empty;
    const isScoped = Boolean(bundle.project_scope), intentRes = V9.state?.preferredResolution !== undefined ? V9.state.preferredResolution : V9.state?.resolution, wantsSubDay = intentRes === "6h" || intentRes === "12h";
    const dcm = isScoped ? (bundle.project_billing?.daily_cost_by_model || bundle.project_scope?.billing?.daily_cost_by_model || bundle.daily_cost_by_model) : (bundle.home_billing?.daily_cost_by_model || bundle.daily_cost_by_model);
    const hasCL = (o) => Boolean(o && o.cost_layers && typeof o.cost_layers === "object" && Object.keys(o.cost_layers).length);
    const ms = isScoped ? (hasCL(bundle.project_scope?.model_series) ? bundle.project_scope.model_series : (bundle.model_series || bundle.project_scope?.model_series || {})) : (hasCL(bundle.model_series) ? bundle.model_series : (bundle.project_scope?.model_series || bundle.model_series || {}));
    const msCL = ms.cost_layers && typeof ms.cost_layers === "object" ? ms.cost_layers : {}, msLbl = ms.labels && typeof ms.labels === "object" ? ms.labels : {};
    const msKeys = Array.from(new Set([...(Array.isArray(ms.keys) ? ms.keys : []), ...Object.keys(msCL)])).filter((k) => Array.isArray(msCL[k]) && !isMeteredFake(k, msLbl[k]));
    const dcmOk = Boolean(dcm && Array.isArray(dcm.dates) && dcm.dates.length && Array.isArray(dcm.series) && dcm.series.length);
    const useMsSubDay = dcmOk && wantsSubDay && !hasHourly(dcm.dates) && hasHourly(ms.dates) && msKeys.length > 0;
    let src = null, rawDates = [], costLayers = {}, rawKeys = [], labels = {};
    if (dcmOk && !useMsSubDay) {
      src = dcm; rawDates = dcm.dates.map((d) => String(d || ""));
      dcm.series.forEach((s) => { const mk = String(s?.model_key || s?.key || "").trim(); if (!mk || !Array.isArray(s.data) || isMeteredFake(mk, s.label)) return; costLayers[mk] = s.data; rawKeys.push(mk); if (s.label) labels[mk] = s.label; });
    } else {
      src = ms; rawDates = Array.isArray(ms.dates) ? ms.dates.map((d) => String(d || "")) : [];
      costLayers = msCL; labels = msLbl; rawKeys = msKeys;
    }
    if (!rawDates.length || !rawKeys.length) return empty;
    const binned = adaptivelyBinSeries(rawDates, costLayers, rawKeys, resolveCadence(src, rawDates, bundle), bundle, plotWidth);
    const models = rawKeys.map((mk, idx) => {
      const data = binned.layers[mk] || [], total = round2(data.reduce((a, v) => a + v, 0));
      if (total <= 0 && !data.some((v) => v > 0)) return null;
      const meta = resolveModelMeta(bundle, mk), rawLbl = meta?.label || meta?.short_label || labels[mk] || mk;
      if (isMeteredFake(mk, rawLbl)) return null;
      const name = normModelLabel(rawLbl, mk);
      return { key: mk, name, legName: name, color: resolveModelColor(meta, mk, idx), data, total };
    }).filter(Boolean).sort((a, b) => b.total - a.total);
    return { mode: "model", dates: binned.dates, models, totals: { all: round2(models.reduce((a, m) => a + m.total, 0)) }, stepHours: binned.stepHours, cadenceTag: binned.cadenceTag, cadenceLabel: binned.cadenceLabel, effRes: binned.effRes || "", subDayAvail: binned.subDayAvail };
  }

  function formatAxisBucketLabel(raw, stepHours, multiDay) {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (stepHours < 24) {
      const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s);
      if (m) {
        const clk = typeof V9.fmtClock === "function" ? (V9.fmtClock(`${m[1]}T${m[2]}:00`) || m[2]) : m[2];
        if (!multiDay) return clk;
        const dShort = V9.Charts?.formatShortDateLabel ? V9.Charts.formatShortDateLabel(m[1], true) : m[1].slice(5);
        return `${dShort} ${clk}`.trim();
      }
    }
    if (stepHours >= 720) { const mo = fmtMonthBucket(s); if (mo) return mo; }
    return V9.Charts?.formatShortDateLabel ? V9.Charts.formatShortDateLabel(s, true) : s.replace(/^(\d{4})-(\d{2}-\d{2})/, "$2");
  }

  function formatTooltipBucket(raw, stepHours) {
    const s = String(raw || "").trim();
    if (!s) return "";
    if (stepHours < 24) {
      const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s);
      if (m) {
        const d = typeof V9.fmtDate === "function" ? (V9.fmtDate(m[1]) || m[1]) : m[1], c = typeof V9.fmtClock === "function" ? (V9.fmtClock(`${m[1]}T${m[2]}:00`) || m[2]) : m[2];
        return `${d} ${c}`.trim();
      }
    }
    if (stepHours >= 720) { const mo = fmtMonthBucket(s); if (mo) return mo; }
    const dFmt = typeof V9.fmtDate === "function" ? (V9.fmtDate(s.slice(0, 10)) || s) : s;
    if (stepHours >= 720) return `Month of ${dFmt}`;
    if (stepHours === 336) return `2 weeks of ${dFmt}`;
    if (stepHours >= 168) return `Week of ${dFmt}`;
    return stepHours === 48 ? `2-day of ${dFmt}` : dFmt;
  }

  function buildCostTooltip(parsed, text, elev, spineCol, gridCol, axisFont) {
    return {
      trigger: "axis", renderMode: "html", axisPointer: { type: "shadow" }, confine: true,
      backgroundColor: elev, borderColor: spineCol, borderWidth: 1, extraCssText: "font-variant-numeric: tabular-nums;",
      textStyle: { color: text, fontSize: sfs(12), fontFamily: axisFont },
      formatter: (params) => {
        const rawList = Array.isArray(params) ? params : (params ? [params] : []);
        if (!rawList.length) return "";
        const idx = num(rawList[0].dataIndex, 0), hdr = formatTooltipBucket(parsed.dates[idx] ?? rawList[0].axisValueLabel ?? rawList[0].name, parsed.stepHours);
        const active = rawList.length > 3 ? rawList.filter((p) => num(p?.value, 0) > 0) : rawList, list = active.length ? active : rawList;
        let total = 0;
        const rows = list.map((p) => {
          const val = Math.max(0, num(p?.value, 0)); total += val;
          const dot = `<span style="display:inline-block;inline-size:8px;block-size:8px;border-radius:999px;background:${esc(safeCol(p?.color))};margin-inline-end:6px"></span>`;
          return `<div style="display:flex;align-items:center;justify-content:space-between;gap:14px;font-variant-numeric:tabular-nums"><span>${dot}${esc(p?.seriesName || "")}</span><strong>${esc(fmtUsd2(val))}</strong></div>`;
        }).join("");
        const totRow = `<div style="display:flex;align-items:center;justify-content:space-between;gap:14px;margin-block-start:4px;padding-block-start:4px;border-block-start:1px solid ${esc(safeCol(gridCol))};font-weight:700;font-variant-numeric:tabular-nums"><span>Total</span><span>${esc(fmtUsd2(total))}</span></div>`;
        return `<div style="font-weight:700;margin-block-end:4px">${esc(hdr)}</div>${rows}${totRow}`;
      },
    };
  }

  function buildDailyModelCostOption(bundle, opts = {}, parsedArg = null) {
    const widthPx = num(opts.widthPx, 0), w = widthPx > 0 ? widthPx : 900, targetTicks = w < 440 ? 4 : w < 760 ? 6 : w < 1200 ? 9 : 12, parsed = parsedArg || resolveModelSeries(bundle, widthPx), dark = isDark();
    const defs = (parsed.models || []).map((m) => ({ name: normModelLabel(m.name, m.key), color: m.color, stack: "model_usd", data: m.data.slice() }));
    if (!parsed?.dates?.length || parsed.totals.all <= 0 || !defs.length) return null;
    const text = readCss("--text-primary", dark ? "#F1F5F9" : "#0F172A"), muted = readCss("--text-muted", dark ? "#94A3B8" : "#475569");
    const gridCol = readCss("--border-hairline", dark ? "#1E293B" : "#E2E8F0"), spineCol = readCss("--border-strong", dark ? "#334155" : "#CBD5E1");
    const elev = readCss("--bg-elevated", dark ? "#1E293B" : "#F8FAFC"), seamCol = readCss("--v9-bar-seam", readCss("--bg-surface", dark ? "#131720" : "#ffffff")), axisFont = readCss("--font-mono", "monospace");
    const multiDay = new Set(parsed.dates.map((d) => String(d || "").slice(0, 10))).size > 1, axisLabels = parsed.dates.map((d) => formatAxisBucketLabel(d, parsed.stepHours, multiDay));
    const barMaxW = parsed.stepHours < 24 ? 18 : (parsed.stepHours >= 168 ? 30 : 24);
    const fbSeam = V9.UiShared?.resolveBarSeamStyle ? V9.UiShared.resolveBarSeamStyle(seamCol) : { borderColor: seamCol, borderWidth: 1 };
    const ds = V9.UiShared?.resolveBarDensityStyle ? V9.UiShared.resolveBarDensityStyle(seamCol, parsed.dates.length, barMaxW) : (fbSeam.borderWidth === 0 ? { ...fbSeam, borderRadius: 0, barMaxWidth: null, barCategoryGap: "0%", barGap: "0%" } : { ...fbSeam, borderRadius: parsed.dates.length > 31 ? 0 : [1, 1, 0, 0], barMaxWidth: barMaxW });
    const layout = { ...(ds.barMaxWidth != null ? { barMaxWidth: ds.barMaxWidth } : {}), ...(ds.barCategoryGap !== undefined ? { barCategoryGap: ds.barCategoryGap } : {}), ...(ds.barGap !== undefined ? { barGap: ds.barGap } : {}) };
    let maxBin = 0;
    for (let i = 0; i < parsed.dates.length; i += 1) { let binSum = 0; for (let s = 0; s < defs.length; s += 1) binSum += num(defs[s].data[i], 0); if (binSum > maxBin) maxBin = binSum; }
    const rawSeries = defs.map((sd) => ({ name: sd.name, type: "bar", stack: sd.stack, ...layout, emphasis: { focus: "series" }, itemStyle: { color: sd.color, borderColor: ds.borderColor, borderWidth: ds.borderWidth, borderRadius: ds.borderRadius }, data: sd.data }));
    const sorted = V9.UiShared?.sortStackedSeriesLargestAtBottom ? V9.UiShared.sortStackedSeriesLargestAtBottom(rawSeries) : rawSeries.sort((a, b) => b.data.reduce((x, y) => x + num(y), 0) - a.data.reduce((x, y) => x + num(y), 0));
    const series = sorted.map((s) => ({ ...s, itemStyle: { ...(s.itemStyle || {}), borderColor: ds.borderColor, borderWidth: ds.borderWidth, borderRadius: ds.borderRadius } }));
    return {
      animation: false, backgroundColor: "transparent", tooltip: buildCostTooltip(parsed, text, elev, spineCol, gridCol, axisFont), legend: { show: false },
      grid: { left: maxBin >= 1000 ? 66 : 58, right: 16, top: 28, bottom: 26, containLabel: false },
      xAxis: { type: "category", data: axisLabels, axisLine: { lineStyle: { color: spineCol } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { color: muted, fontSize: sfs(11), fontFamily: axisFont, hideOverlap: true, interval: parsed.dates.length > targetTicks * 2 ? Math.max(1, Math.floor(parsed.dates.length / targetTicks)) : "auto" } },
      yAxis: { type: "value", name: "USD", nameLocation: "end", nameGap: 10, nameTextStyle: { color: muted, fontSize: sfs(11), fontFamily: axisFont }, min: 0, splitNumber: 4, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: muted, fontSize: sfs(11), fontFamily: axisFont, margin: 8, formatter: fmtAxisUsd }, splitLine: { lineStyle: { color: gridCol, type: "dashed" } } },
      series,
    };
  }

  function buildRateText(rc, u) {
    const inR = rc?.input_usd_per_1m ?? u?.input_usd_per_1m, caR = rc?.cached_usd_per_1m ?? u?.cached_usd_per_1m, outR = rc?.output_usd_per_1m ?? u?.output_usd_per_1m;
    if (inR != null && outR != null) return { rateText: `${fmtRate(inR)} / ${fmtRate(caR != null ? caR : num(inR, 0) * 0.25)} / ${fmtRate(outR)}`, rateSort: num(inR, 0) };
    const rawLbl = String(rc?.rate_label || u?.rate_label || "").trim();
    if (!rawLbl || /metered/i.test(rawLbl)) return { rateText: "\u2014", rateSort: -1 };
    return { rateText: rawLbl, rateSort: num((rawLbl.match(/\$?(\d+(?:\.\d+)?)/) || [])[1], 0) };
  }

  function buildModelTableRows(bundle, parsedArg = null) {
    if (!bundle || typeof bundle !== "object") return [];
    const parsed = parsedArg || resolveModelSeries(bundle), isScoped = Boolean(bundle.project_scope);
    const usageList = isScoped ? (Array.isArray(bundle.project_scope?.model_usage_vs_target) ? bundle.project_scope.model_usage_vs_target : (Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [])) : (Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : []);
    const rateList = isScoped ? ([bundle.project_scope?.billing?.model_rate_card, bundle.project_billing?.model_rate_card, bundle.model_rate_card].find((a) => Array.isArray(a) && a.length) || []) : ([bundle.home_billing?.model_rate_card, bundle.model_rate_card].find((a) => Array.isArray(a) && a.length) || []);
    const chartMap = new Map((parsed.models || []).map((m) => [m.key, m])), usageMap = new Map(), rateMap = new Map(), keys = [];
    const addKey = (k) => { if (k && !keys.includes(k) && !isMeteredFake(k, "")) keys.push(k); };
    usageList.forEach((r) => { const k = String(r?.model_key || r?.key || "").trim(); if (k) { usageMap.set(k, r); addKey(k); } });
    rateList.forEach((r) => { const k = String(r?.model_key || r?.key || "").trim(); if (k) { rateMap.set(k, r); addKey(k); } });
    (parsed.models || []).forEach((m) => addKey(m.key));
    const splitFor = (o) => {
      if (!o || (o.total_input_tokens == null && o.input_tokens == null && o.uncached_input_tokens == null && o.cached_input_tokens == null && o.output_tokens == null)) return null;
      const rawIn = o.total_input_tokens ?? o.input_tokens, inT = rawIn != null ? num(rawIn, 0) : (num(o.uncached_input_tokens, 0) + num(o.cached_input_tokens, 0)), outT = num(o.output_tokens, 0);
      return (inT > 0 || outT > 0) ? { inT, outT } : null;
    };
    const rows = keys.map((mk, idx) => {
      const u = usageMap.get(mk) || null, rc = rateMap.get(mk) || null, cm = chartMap.get(mk) || null, merged = { ...(u || {}), ...(rc || {}) };
      const rawLbl = rc?.label || u?.label || rc?.short_label || u?.short_label || cm?.name || mk;
      if (isMeteredFake(mk, rawLbl)) return null;
      const calls = Math.max(num(u?.actual_calls ?? u?.calls, 0), num(rc?.actual_calls ?? rc?.calls, 0));
      const tokens = Math.max(num(rc?.tokens ?? rc?.est_tokens, 0), num(u?.est_tokens ?? u?.tokens, 0));
      const sp = splitFor(rc) || splitFor(u);
      const inputTok = sp ? sp.inT : (tokens > 0 ? Math.round(tokens * 0.85) : 0);
      const outputTok = sp ? sp.outT : (tokens > 0 ? Math.max(0, tokens - inputTok) : 0);
      const directApiUsd = Math.max(round2(rc?.direct_api_usd ?? 0), round2(u?.direct_api_usd ?? 0));
      const ideUsd = Math.max(round2(rc?.ide_retail_usd ?? rc?.api_retail_usd ?? rc?.est_cost_usd ?? 0), round2(u?.ide_retail_usd ?? u?.api_retail_usd ?? u?.est_cost_usd ?? (u?.cost_usd_micros != null ? num(u.cost_usd_micros) / 1e6 : 0)));
      let marketUsd = Math.max(round2(rc?.market_value_usd ?? 0), round2(u?.market_value_usd ?? 0), round2(ideUsd + directApiUsd));
      if (marketUsd <= 0 && cm?.total > 0) marketUsd = round2(cm.total);
      const costUsd = round2(directApiUsd);
      if (calls <= 0 && marketUsd <= 0 && costUsd <= 0) return null;
      const { rateText, rateSort } = buildRateText(rc, u), isDep = isModelDeprecated(merged);
      const color = isDep ? depModelColor(merged, idx) : (cm?.color || resolveModelColor(merged, mk, idx));
      return { model_key: mk, label: normModelLabel(rawLbl, mk), color, is_deprecated: isDep, actual_calls: calls, tokens, input_tokens: inputTok, output_tokens: outputTok, rate_text: rateText, rate_sort: rateSort, cost_usd: costUsd, market_usd: marketUsd, raw_share_pct: num(u?.cost_share_pct ?? rc?.cost_share_pct, 0), raw: merged };
    }).filter(Boolean);
    const totMkt = rows.reduce((a, r) => a + r.market_usd, 0), totCost = rows.reduce((a, r) => a + r.cost_usd, 0);
    rows.forEach((r) => { r.cost_share_pct = totMkt > 0 ? round1((r.market_usd / totMkt) * 100) : (totCost > 0 ? round1((r.cost_usd / totCost) * 100) : round1(r.raw_share_pct)); });
    return rows;
  }

  function resolveLocalSort(tableId) {
    const st = (V9.state = V9.state || {});
    if (!st.tableSort || typeof st.tableSort !== "object") st.tableSort = {};
    if (!st.tableSort[tableId] || st.tableSort[tableId].key === "calls" || st.tableSort[tableId].key === "tokens") st.tableSort[tableId] = { ...DEFAULT_SORT };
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
      const cal = r.cal || CB.resolveCaliperShares(r.raw || {}, "cost", isLive);
      return CB.renderCaliperShareBar({ sharePct: r.cost_share_pct, last5hPct: cal.pct5, last7dPct: cal.pct7, prev5hPct: cal.prev5, prev7dPct: cal.prev7, live5h: cal.live5, live7d: cal.live7, color: r.color, scaleMax, spanTag, bundle });
    }
    const den = scaleMax > 0 ? scaleMax : 100, fill = Math.min(100, Math.max(0, (r.cost_share_pct / den) * 100));
    return `<span class="v9-inline-share"><span class="va-inline-bar" role="img" aria-label="${r.cost_share_pct.toFixed(1)}% market share"><span class="va-inline-bar-fill" style="inline-size:${fill.toFixed(1)}%;background:${esc(r.color)}"></span></span><span class="v9-inline-pct">${r.cost_share_pct.toFixed(1)}%</span></span>`;
  }

  function aggregateDeprecatedRows(depRows, isLive) {
    const CB = V9.CaliperBars;
    const agg = depRows.reduce((acc, r) => {
      const cal = CB?.resolveCaliperShares ? CB.resolveCaliperShares(r.raw || {}, "cost", isLive) : null;
      acc.cost_share_pct += num(r.cost_share_pct, 0); acc.input_tokens += num(r.input_tokens, 0); acc.output_tokens += num(r.output_tokens, 0);
      acc.cost_usd += num(r.cost_usd, 0); acc.market_usd += num(r.market_usd, 0);
      if (cal) { acc.pct5 += cal.pct5; acc.pct7 += cal.pct7; acc.prev5 += cal.prev5; acc.prev7 += cal.prev7; }
      return acc;
    }, { cost_share_pct: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0, market_usd: 0, pct5: 0, pct7: 0, prev5: 0, prev7: 0 });
    agg.cost_share_pct = round1(agg.cost_share_pct); agg.cost_usd = round2(agg.cost_usd); agg.market_usd = round2(agg.market_usd);
    agg.color = depGroupColor(); agg.cal = { live5: isLive, live7: isLive, pct5: agg.pct5, pct7: agg.pct7, prev5: agg.prev5, prev7: agg.prev7 };
    return agg;
  }

  function buildModelRowHtml(r, scaleMax, isLive, spanTag, bundle, extraCls, rowId) {
    const cls = ["v9-row-compact", extraCls].filter(Boolean).join(" "), idAttr = rowId ? ` id="${esc(rowId)}"` : "", hidAttr = extraCls && extraCls.includes("is-collapsed") ? " hidden" : "";
    return `<tr class="${cls}"${idAttr}${hidAttr}><td><span class="v9-swatch-dot" style="background:${esc(r.color)}"></span><span class="v9-cell-main">${esc(r.label)}</span></td><td class="v9-bar-cell">${renderCostShareCell(r, scaleMax, isLive, spanTag, bundle)}</td><td class="num v9-mono-num">${esc(fmtTok(r.input_tokens))}</td><td class="num v9-mono-num">${esc(fmtTok(r.output_tokens))}</td><td class="num v9-mono-num">${esc(r.rate_text)}</td><td class="num v9-mono-num">${esc(fmtUsd2(r.cost_usd))}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(r.market_usd))}</td></tr>`;
  }

  function buildDeprecatedSummaryHtml(depRows, agg, scaleMax, isLive, spanTag, bundle, isExp) {
    const ctrlIds = depRows.map((_, i) => `v9-bill-dep-model-${i}`).join(" "), namesTip = depRows.map((r) => r.label).filter(Boolean).join(", ");
    return `<tr class="v9-row-compact v9-deprecated-summary-row v9-expand-rollup-row" data-deprecated-summary="1"><td><div class="v9-tbl-name-wrap"><span class="v9-swatch-dot" style="background:${esc(agg.color)}"></span><button type="button" class="v9-deprecated-toggle-btn" aria-expanded="${isExp ? "true" : "false"}" aria-controls="${esc(ctrlIds)}" data-billing-dep-toggle="1" data-dep-count="${depRows.length}" title="${esc(namesTip)}">${isExp ? "\u25be" : "\u25b8"} Deprecated Models (${depRows.length})</button></div></td><td class="v9-bar-cell">${renderCostShareCell(agg, scaleMax, isLive, spanTag, bundle)}</td><td class="num v9-mono-num">${esc(fmtTok(agg.input_tokens))}</td><td class="num v9-mono-num">${esc(fmtTok(agg.output_tokens))}</td><td class="num v9-mono-num">\u2014</td><td class="num v9-mono-num">${esc(fmtUsd2(agg.cost_usd))}</td><td class="num v9-mono-num v9-bill-retail">${esc(fmtUsd2(agg.market_usd))}</td></tr>`;
  }

  function renderModelTable(wrap, bundle, parsedArg = null) {
    if (!wrap) return;
    const rows = buildModelTableRows(bundle, parsedArg), isLive = bundle?.live !== false && (!bundle?.period || bundle.period.live !== false);
    const spanTag = (typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag(bundle) : "") || "Span", CB = V9.CaliperBars, TS = V9.TableSort;
    const sorted = sortModelTableRows(rows, { model: { type: "text", get: (r) => r.label }, share: (r) => r.cost_share_pct * 1e6 + r.market_usd, input: (r) => r.input_tokens, output: (r) => r.output_tokens, rate: (r) => r.rate_sort, cost: (r) => r.cost_usd, market: (r) => r.market_usd });
    const activeRows = sorted.filter((r) => !r.is_deprecated), depRows = sorted.filter((r) => r.is_deprecated), isExp = Boolean(V9.state?.showBillingDeprecatedModels), depAgg = depRows.length ? aggregateDeprecatedRows(depRows, isLive) : null;
    const scalePts = (isExp ? activeRows.concat(depRows) : activeRows).map((r) => { const cal = CB?.resolveCaliperShares ? CB.resolveCaliperShares(r.raw || {}, "cost", isLive) : null; return { sharePct: r.cost_share_pct, last5hPct: cal?.pct5 || 0, last7dPct: cal?.pct7 || 0, prev5hPct: cal?.prev5 || 0, prev7dPct: cal?.prev7 || 0 }; });
    if (depAgg) scalePts.push({ sharePct: depAgg.cost_share_pct, last5hPct: depAgg.pct5, last7dPct: depAgg.pct7, prev5hPct: depAgg.prev5, prev7dPct: depAgg.prev7 });
    const maxPct = scalePts.reduce((m, p) => Math.max(m, p.sharePct || 0), 0), scaleMax = CB?.computeTableScaleMax ? CB.computeTableScaleMax(scalePts) : (maxPct <= 50 ? 50 : (maxPct <= 75 ? 75 : 100));
    const th = (key, label, opts = {}) => {
      if (TS?.thHtml) { resolveLocalSort(TABLE_ID); return TS.thHtml(TABLE_ID, key, label, opts); }
      return `<th scope="col"${opts.cls ? ` class="${esc(opts.cls)}"` : ""}><button type="button" class="v9-th-sort" data-sort-table="${TABLE_ID}" data-sort-key="${esc(key)}"><span class="v9-th-lbl">${esc(label)}</span></button></th>`;
    };
    const head = `<tr>${th("model", "Model", { type: "text" })}${th("share", "Market Share", { cls: "v9-col-share-caliper" })}${th("input", "Input", { cls: "num" })}${th("output", "Output", { cls: "num" })}${th("rate", "Market Rate", { cls: "num" })}${th("cost", "API Cost", { cls: "num" })}${th("market", "Market Value", { cls: "num" })}</tr>`;
    const parts = activeRows.map((r) => buildModelRowHtml(r, scaleMax, isLive, spanTag, bundle, "", ""));
    if (depRows.length) {
      parts.push(buildDeprecatedSummaryHtml(depRows, depAgg, scaleMax, isLive, spanTag, bundle, isExp));
      depRows.forEach((r, idx) => parts.push(buildModelRowHtml(r, scaleMax, isLive, spanTag, bundle, `v9-deprecated-child ${isExp ? "is-expanded" : "is-collapsed"}`, `v9-bill-dep-model-${idx}`)));
    }
    const body = parts.length ? parts.join("") : `<tr class="v9-empty-row"><td colspan="7" class="v9-cell-sub">No model cost activity in this window.</td></tr>`;
    const legendHtml = V9.UiShared?.renderTableFooterLegend ? (V9.UiShared.renderTableFooterLegend("daily_cost_models") || V9.UiShared.renderTableFooterLegend("billing_models")) : "";
    wrap.innerHTML = `<div class="v9-bill-table-scroll" role="region" tabindex="0" aria-label="Model cost breakdown"><table class="v9-table booktabs v9-bill-table" data-v9-table="${TABLE_ID}"><thead>${head}</thead><tbody>${body}</tbody></table></div>${legendHtml}`;
    const tbl = wrap.querySelector?.(`table[data-v9-table="${TABLE_ID}"]`) || null;
    tbl?.querySelector?.('button[data-billing-dep-toggle="1"]')?.addEventListener?.("click", (ev) => {
      ev?.stopPropagation?.();
      const st = (V9.state = V9.state || {}); st.showBillingDeprecatedModels = !st.showBillingDeprecatedModels;
      renderModelTable(wrap, lastBundle || bundle, parsedArg);
      wrap.querySelector?.('button[data-billing-dep-toggle="1"]')?.focus?.({ preventScroll: true });
    });
    if (tbl && TS?.bindSortHeaders) TS.bindSortHeaders(tbl, TABLE_ID, () => renderModelTable(wrap, lastBundle || bundle), () => activeRows.length);
    else if (tbl && typeof tbl.addEventListener === "function") {
      tbl.addEventListener("click", (ev) => {
        const btn = ev?.target?.closest?.(`button[data-sort-table="${TABLE_ID}"]`); if (!btn) return;
        const key = btn.getAttribute("data-sort-key") || "market", cur = resolveLocalSort(TABLE_ID);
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
      const nSeries = parsed?.models?.length || 0, prefix = spanTag && spanTag.toLowerCase() !== cadLbl.toLowerCase() ? `${spanTag} ${cadLbl}` : cadLbl;
      subEl.textContent = nSeries > 0 ? `${prefix} \u00b7 ${nSeries} ${nSeries === 1 ? "model" : "models"}` : prefix;
    }
    hideStaleEl(cardEl?.querySelector?.("#v9DailyCostModeGroup") || getEl("v9DailyCostModeGroup"));
    hideStaleEl(cardEl?.querySelector?.("#v9DailyPoolLegend") || getEl("v9DailyPoolLegend"));
  }

  function ensureCardDom(opts) {
    const rawCard = opts?.cardEl || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost"), cardEl = rawCard && rawCard.id !== "v9DailyPoolCostChart" ? rawCard : null;
    let host = opts?.hostEl || getEl("v9DailyPoolCostChart") || cardEl?.querySelector?.("#v9DailyPoolCostChart") || (rawCard?.id === "v9DailyPoolCostChart" ? rawCard : null);
    if (cardEl && !host) {
      cardEl.innerHTML = `<div class="v9-card-head"><div class="v9-analytics-bar-grp"><h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Cost by Model</h2><span id="v9DailyPoolSub" class="v9-card-sub"></span></div></div><div id="v9DailyPoolCostChart" class="v9-echarts-host v9-echarts-host-daily" aria-label="Daily cost by model chart"></div><div id="v9DailyModelTableWrap" class="v9-daily-model-table-wrap"></div>`;
      host = cardEl.querySelector?.("#v9DailyPoolCostChart") || getEl("v9DailyPoolCostChart") || null;
    }
    let tableWrap = cardEl?.querySelector?.("#v9DailyModelTableWrap") || getEl("v9DailyModelTableWrap") || null;
    if (!tableWrap && host && typeof document !== "undefined" && typeof document.createElement === "function") {
      tableWrap = document.createElement("div"); tableWrap.setAttribute("id", "v9DailyModelTableWrap"); tableWrap.setAttribute("class", "v9-daily-model-table-wrap");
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
  function dispose() { disposeInstance(); lastBundle = null; lastOpts = null; lastWidthPx = 0; lastEffRes = ""; lastSubDayAvail = undefined; }
  function attachResizeObserver(host) {
    if (!host || typeof root.ResizeObserver !== "function" || (poolRo && poolRoHost === host)) return;
    if (poolRo) { poolRo.disconnect(); poolRo = null; poolRoHost = null; }
    poolRoHost = host; poolRo = new root.ResizeObserver(() => resize()); poolRo.observe(host);
  }

  function renderFallbackSummary(host, parsed) {
    const slotLbl = slotUnit(parsed.stepHours);
    const parts = (parsed.models || []).slice(0, 5).map((m) => `${m.legName} ${fmtUsd2(m.total)}`);
    const aria = `${parsed.cadenceLabel} cost by model total ${fmtUsd2(parsed.totals.all)}`;
    host.innerHTML = `<div class="v9-warmup-box v9-pool-chart-fallback" role="img" aria-label="${esc(aria)}" style="flex-direction:column;gap:0.38rem;font-variant-numeric:tabular-nums"><strong style="color:var(--text-primary)">${esc(parsed.cadenceLabel)} Cost by Model \u00b7 ${esc(fmtUsd2(parsed.totals.all))}</strong><span>${esc(parts.join(" \u00b7 "))} (${parsed.dates.length} ${slotLbl})</span></div>`;
  }

  function renderDailyPoolCostChart(bundle, opts = {}) {
    lastBundle = bundle; lastOpts = opts;
    const { cardEl, host, tableWrap } = ensureCardDom(opts);
    const cw = host ? num(host.clientWidth, 0) : 0, widthPx = cw > 0 ? cw : num(opts.widthPx, 0);
    const parsed = resolveModelSeries(bundle, widthPx);
    syncCardMeta(parsed, cardEl, bundle); renderModelTable(tableWrap, bundle, parsed);
    if (!host) return null;
    const opt = buildDailyModelCostOption(bundle, { ...opts, widthPx }, parsed);
    if (!opt) { disposeInstance(); host.innerHTML = '<div class="v9-warmup-box">No cost activity in this window.</div>'; return null; }
    if (typeof root.echarts === "undefined" || typeof root.echarts.init !== "function") { disposeInstance(); renderFallbackSummary(host, parsed); return opt; }
    if (poolChart && poolChart.getDom?.() !== host) disposeInstance();
    if (host.clientWidth === 0 || host.clientHeight === 0) { attachResizeObserver(host); return opt; }
    if (host.querySelector?.(".v9-warmup-box")) host.innerHTML = "";
    if (!poolChart || poolChart.getDom?.() !== host || poolChart.isDisposed?.()) { disposeInstance(); poolChart = root.echarts.init(host, null, { renderer: "svg" }); }
    attachResizeObserver(host); poolChart.setOption(opt, true); lastWidthPx = widthPx; lastEffRes = parsed.effRes || ""; lastSubDayAvail = parsed.subDayAvail;
    if (host.clientWidth > 0 && host.clientHeight > 0) poolChart.resize({ width: host.clientWidth, height: host.clientHeight });
    return opt;
  }

  function resize() {
    let host = lastOpts?.hostEl;
    if (!host || host.isConnected === false) host = getEl("v9DailyPoolCostChart");
    if (!host || host.isConnected === false) return;
    const w = num(host.clientWidth, 0), h = num(host.clientHeight, 0);
    if (!(w > 0 && h > 0)) return;
    if (poolChart && !poolChart.isDisposed?.() && poolChart.getDom?.() === host) {
      const PG = V9.PeriodGrid, curEffRes = lastBundle && PG?.binSeries ? resolveEffRes(PG, lastBundle, resolvePlotW(PG, w), lastSubDayAvail) : "";
      if (lastBundle && (lastWidthPx <= 0 || (w < 480) !== (lastWidthPx < 480) || (curEffRes && curEffRes !== lastEffRes))) {
        const parsed = resolveModelSeries(lastBundle, w), opt = buildDailyModelCostOption(lastBundle, { ...(lastOpts || {}), widthPx: w }, parsed);
        if (opt) try { poolChart.setOption(opt, true); lastEffRes = parsed.effRes || curEffRes || ""; lastSubDayAvail = parsed.subDayAvail; } catch (_e) {}
      }
      lastWidthPx = w;
      try { poolChart.resize({ width: w, height: h }); } catch (_e) {}
    } else if (lastBundle) { try { renderDailyPoolCostChart(lastBundle, { ...(lastOpts || {}), hostEl: host }); } catch (_e) {} }
  }

  if (typeof root.addEventListener === "function" && V9._v9DailyPoolThemeWin !== root) {
    V9._v9DailyPoolThemeWin = root;
    const onThemeOrPalette = () => { if (lastBundle && (getEl("v9DailyPoolCostChart") || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost"))) renderDailyPoolCostChart(lastBundle, lastOpts || {}); };
    ["v9-theme-changed", "v9-palette-changed"].forEach((ev) => root.addEventListener(ev, onThemeOrPalette));
    let densityPending = false;
    const runDensity = () => {
      const cv = V9.state?.cockpitView;
      if (lastBundle && (!cv || cv === "billing" || cv === "analytics") && (lastOpts?.hostEl || getEl("v9DailyPoolCostChart") || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost"))) {
        renderDailyPoolCostChart(lastBundle, lastOpts || {});
        return;
      }
      resize();
    };
    const onDensity = () => {
      const raf = typeof root.requestAnimationFrame === "function" ? root.requestAnimationFrame.bind(root) : (typeof requestAnimationFrame === "function" ? requestAnimationFrame : null);
      if (!raf) { runDensity(); return; }
      if (densityPending) return;
      densityPending = true;
      let ran = false;
      try {
        raf(() => { ran = true; densityPending = false; runDensity(); });
      } catch (_e) { densityPending = false; }
      if (ran) densityPending = false;
    };
    root.addEventListener("v9-density-changed", onDensity);
  }

  V9.BillingPoolChart = { buildDailyModelCostOption, buildModelTableRows, renderDailyPoolCostChart, resize, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
