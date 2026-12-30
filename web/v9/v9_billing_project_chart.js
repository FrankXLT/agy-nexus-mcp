/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Cadence-Aware Stacked Project Cost Over Time Bar Chart */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const PAL_L = ["#2563EB", "#0D9488", "#4F46E5", "#D97706", "#E11D48", "#7C3AED", "#059669", "#0284C7", "#EA580C", "#C026D3"];
  const PAL_D = ["#60A5FA", "#2DD4BF", "#818CF8", "#FBBF24", "#FB7185", "#A78BFA", "#34D399", "#38BDF8", "#FB923C", "#E879F9"];
  const OTHER_IDS = new Set(["__other__", "__other_projects__", "__other_sessions__"]);
  let projChart = null, projRo = null, projRoHost = null, lastState = null, lastWidthPx = 0, lastEffRes = "", lastSubDayAvail;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDark = () => String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").trim().toLowerCase().startsWith("dark");
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round2 = (n) => Math.round(num(n, 0) * 100) / 100;
  const round4 = (n) => Math.round(num(n, 0) * 10000) / 10000;
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const safeCol = (c, fb = "#2563EB") => (typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsl\([0-9.,\s%]+\))$/.test(c.trim()) ? c.trim() : fb);
  const isBundleLike = (v) => Boolean(Array.isArray(v) ? v.length : (v && typeof v === "object" && (v.project_hierarchy || v.home_billing || v.daily_cost_by_project || (Array.isArray(v.series) && Array.isArray(v.dates)) || Array.isArray(v.projects))));
  const pickDates = (b, ps) => [b?.home_billing?.daily_cost_by_project?.dates, b?.daily_cost_by_project?.dates, b?.project_hierarchy?.dates, b?.model_series?.dates, ps?.daily_cost_by_pool?.dates, b?.home_billing?.daily_cost_by_pool?.dates, b?.daily_cost_by_pool?.dates].find((a) => Array.isArray(a) && a.length) || [];

  function resolveSlate() {
    const fb = isDark() ? "#94A3B8" : "#64748B";
    if (typeof V9.ProjectPalette?.slateColor === "function") return safeCol(V9.ProjectPalette.slateColor(), fb);
    if (typeof V9.ProjectPalette?.resolveProjectColor === "function") return safeCol(V9.ProjectPalette.resolveProjectColor(null, "__other__"), fb);
    return typeof V9.UiShared?.slateColor === "function" ? safeCol(V9.UiShared.slateColor(), fb) : safeCol(readCss("--v9-sunset-muted", readCss("--text-muted", fb)), fb);
  }
  function resolveColor(rowOrPid, bundle, rowsFb) {
    const src = isBundleLike(bundle) ? bundle : (Array.isArray(rowsFb) && rowsFb.length ? rowsFb : (bundle?.project_scope ? [bundle.project_scope] : bundle));
    const isObj = Boolean(rowOrPid && typeof rowOrPid === "object");
    const pid = String(isObj ? (rowOrPid.project_id ?? rowOrPid.id ?? "") : (rowOrPid ?? "")).trim();
    if (typeof V9.ProjectPalette?.resolveProjectColor === "function") {
      return safeCol(V9.ProjectPalette.resolveProjectColor(src, pid, { row: isObj ? rowOrPid : null, extraRows: rowsFb }));
    }
    if (typeof V9.UiShared?.resolveProjectColor === "function") return safeCol(V9.UiShared.resolveProjectColor(rowOrPid, src));
    if (!pid || OTHER_IDS.has(pid) || rowOrPid?.is_other || rowOrPid?.is_rollup) return resolveSlate();
    const raw = Array.isArray(src) ? src : (src?.project_hierarchy?.top_projects || src?.home_billing?.project_cost_rows || src?.home_billing?.daily_cost_by_project?.series || src?.daily_cost_by_project?.series || src?.series || []);
    const ranked = raw.filter((it) => { const id = String(it?.project_id ?? it?.id ?? "").trim(); return id && !OTHER_IDS.has(id) && !it?.is_rollup && !it?.is_other; });
    const pal = isDark() ? PAL_D : PAL_L, rank = ranked.findIndex((it) => String(it.project_id ?? it.id).trim() === pid);
    if (rank >= 0) return rank < 10 ? pal[rank] : resolveSlate();
    const slot = Number(rowOrPid?.color_slot);
    return Number.isFinite(slot) && slot >= 0 && slot < 10 ? pal[Math.trunc(slot)] : resolveSlate();
  }
  function sortBars(seriesList) {
    if (typeof V9.UiShared?.sortStackedSeriesLargestAtBottom === "function") return V9.UiShared.sortStackedSeriesLargestAtBottom(seriesList);
    const sum = (s) => (Array.isArray(s?.data) ? s.data.reduce((a, v) => a + num(v, 0), 0) : 0);
    return seriesList.map((s, idx) => {
      const borderWidth = s.itemStyle?.borderWidth ?? 0, borderColor = s.itemStyle?.borderColor ?? "transparent";
      return { idx, total: sum(s), s: Object.assign({}, s, { itemStyle: Object.assign({}, s.itemStyle || {}, { borderWidth, borderColor }) }) };
    }).sort((a, b) => (b.total - a.total) || (a.idx - b.idx)).map((e) => e.s);
  }
  function fmtAxisUsd(v) {
    const n = num(v, 0), cents = Math.round(Math.abs(n) * 100), sign = n < 0 && cents > 0 ? "-" : "";
    if (cents === 0) return "$0";
    return cents % 100 === 0 ? `${sign}$${(cents / 100).toLocaleString("en-US")}` : `${sign}$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  function isoMonday(ds) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ds || "").trim());
    if (!m) return String(ds || "").trim().slice(0, 10);
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    return d.toISOString().slice(0, 10);
  }
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const SUBDAY_RE = /(?:T|\s)\d{2}(?::\d{2})?$/;
  const hasHourly = (arr) => Array.isArray(arr) && arr.some((d) => SUBDAY_RE.test(String(d || "")));
  const fmtMonthBucket = (s) => { const mm = /^(\d{4})-(\d{2})/.exec(s); return mm && +mm[2] >= 1 && +mm[2] <= 12 ? `${MONTHS[+mm[2] - 1]} ${mm[1]}` : ""; };
  function resolveCadence(src, dates, bundle) {
    const sh = num(src?.step_hours, 0), cad = String(src?.cadence || src?.resolution || "").trim().toLowerCase();
    if (sh === 6 || cad === "6h") return { stepHours: 6, label: "6h" };
    if (sh === 12 || cad === "12h") return { stepHours: 12, label: "12h" };
    if (sh === 1 || cad === "1h" || cad.includes("hour") || dates.some((d) => /\d{2}:\d{2}/.test(String(d || "")))) return { stepHours: 1, label: "Hourly" };
    if (sh === 48 || cad === "2d") return { stepHours: 48, label: "2-Day" };
    if (sh >= 720 || cad === "1mo" || cad.includes("month")) return { stepHours: 720, label: "Monthly" };
    if (sh === 336 || cad === "2w") return { stepHours: 336, label: "2-Week" };
    if (sh >= 168 || cad.includes("week")) return { stepHours: 168, label: "Weekly" };
    if (sh === 24 || cad.includes("daily") || cad.includes("24h")) return { stepHours: 24, label: "Daily" };
    const fbTag = V9.Analytics?.resolveCadenceTag?.(bundle) || "(Daily)";
    return fbTag === "(Hourly)" ? { stepHours: 1, label: "Hourly" } : (fbTag === "(Weekly)" ? { stepHours: 168, label: "Weekly" } : { stepHours: 24, label: "Daily" });
  }
  const resolvePlotW = (PG, cw) => { const w = num(cw, 0) > 0 ? num(cw, 0) : num(getEl("v9ProjectCostOverTimeChart")?.clientWidth, 0); return (PG.containerToPlotWidth ? PG.containerToPlotWidth(w) : (w > 0 ? Math.max(200, Math.round(w - 68)) : 0)) || (PG.measureActivePlotWidth ? PG.measureActivePlotWidth() : 0); };
  const resolveEffRes = (PG, bundle, plotW, subDay) => {
    const tf = V9.state?.timeframe || "month", mode = V9.state?.mode || "to_date", reqRes = (V9.state?.preferredResolution !== undefined ? V9.state.preferredResolution : V9.state?.resolution) || (PG.defaultResolutionFor ? PG.defaultResolutionFor(tf, mode, bundle, plotW) : "");
    return reqRes ? (PG.autoCoarsenResolution ? PG.autoCoarsenResolution(tf, mode, reqRes, plotW, { bundle, offset: V9.state?.offset || 0, ...(typeof subDay === "boolean" ? { subDayAvailable: subDay } : {}) }) : reqRes) : "";
  };
  function adaptivelyBin(rawDates, rawLayers, keys, cad, bundle, plotWidth) {
    const dates = Array.isArray(rawDates) ? rawDates.map((d) => String(d || "").trim()) : [], n = dates.length;
    const clean = (k) => { const a = Array.isArray(rawLayers?.[k]) ? rawLayers[k] : []; return Array.from({ length: n }, (_, i) => Math.max(0, num(a[i], 0))); };
    if (!n) return { dates: [], layers: {}, stepHours: cad.stepHours, cadenceLabel: cad.label, effRes: "", subDayAvail: false };
    const PG = V9.PeriodGrid, subDayAvail = dates.some((d) => SUBDAY_RE.test(String(d || "")));
    const plotW = PG?.binSeries ? resolvePlotW(PG, plotWidth) : 0, effRes = PG?.binSeries ? resolveEffRes(PG, bundle, plotW, subDayAvail) : "";
    if (effRes) {
      const b = PG.binSeries(dates, rawLayers, keys, effRes, { plotWidth: plotW }), out = {};
      keys.forEach((k) => { out[k] = (Array.isArray(b.layers?.[k]) ? b.layers[k] : []).map(round4); });
      return { dates: b.dates || [], layers: out, stepHours: b.stepHours || 24, cadenceLabel: b.cadenceLabel || "Daily", effRes, subDayAvail };
    }
    const isHourly = cad.stepHours < 24 || dates.some((d) => /\d{2}:\d{2}/.test(d)), daySet = new Set(dates.map((d) => d.slice(0, 10)).filter(Boolean));
    const binDaily = isHourly && daySet.size >= 4 && daySet.size <= 420, binWeekly = (isHourly && daySet.size > 420) || (!isHourly && cad.stepHours < 168 && daySet.size > 420);
    if (!binDaily && !binWeekly) {
      const out = {}; keys.forEach((k) => { out[k] = clean(k).map(round4); });
      const eff = isHourly && cad.stepHours >= 24 ? { stepHours: 1, label: "Hourly" } : cad;
      return { dates, layers: out, stepHours: eff.stepHours, cadenceLabel: eff.label, effRes: "", subDayAvail };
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
    return { dates: outDates, layers: outLayers, stepHours: weekly ? 168 : 24, cadenceLabel: weekly ? "Weekly" : "Daily", effRes: "", subDayAvail };
  }
  function makeCurveAllocator(bundle, n) {
    let curve = new Array(n).fill(1);
    const dcp = bundle?.home_billing?.daily_cost_by_pool || bundle?.daily_cost_by_pool, ms = bundle?.model_series;
    if (dcp?.layers && Array.isArray(dcp.dates) && dcp.dates.length === n) curve = Array.from({ length: n }, (_, i) => Math.max(0, num(dcp.layers.google?.[i], 0) + num(dcp.layers.partner?.[i], 0)));
    else if (ms?.cost_layers && Array.isArray(ms.dates) && ms.dates.length === n) {
      curve = new Array(n).fill(0);
      Object.values(ms.cost_layers).forEach((vals) => { if (Array.isArray(vals)) for (let i = 0; i < n; i += 1) curve[i] += Math.max(0, num(vals[i], 0)); });
    }
    const cSum = curve.reduce((a, v) => a + v, 0);
    return (tot) => (tot <= 0 ? new Array(n).fill(0) : (cSum > 0 ? curve.map((c) => round4(tot * (c / cSum))) : new Array(n).fill(round4(tot / n))));
  }
  function packParsedSeries(rawDates, items, otherData, cadSrc, bundle, rowsFb, tailIds = [], plotWidth = 0) {
    const otherTotRaw = Array.isArray(otherData) ? otherData.reduce((a, v) => a + num(v, 0), 0) : 0, layerMap = {};
    items.forEach((it) => { layerMap[it.project_id] = it.data; });
    if (otherTotRaw > 0) layerMap.__other__ = otherData;
    const binned = adaptivelyBin(rawDates, layerMap, Object.keys(layerMap), resolveCadence(cadSrc, rawDates, bundle), bundle, plotWidth);
    const series = items.map((it) => { const d = binned.layers[it.project_id] || []; return { project_id: it.project_id, label: it.label, color: resolveColor(it, bundle, rowsFb), data: d, total: round2(d.reduce((a, v) => a + v, 0)) }; });
    const oData = binned.layers.__other__ || [], oTot = round2(oData.reduce((a, v) => a + v, 0));
    const otherSeries = otherTotRaw > 0 && oTot > 0 ? { project_id: "__other__", label: "Other", color: resolveSlate(), data: oData, total: oTot } : null;
    return { dates: binned.dates, series, otherSeries, tailIds, totalUsd: round2(series.reduce((a, s) => a + s.total, 0) + (otherSeries?.total || 0)), stepHours: binned.stepHours, cadenceLabel: binned.cadenceLabel, effRes: binned.effRes || "", subDayAvail: binned.subDayAvail };
  }
  function resolveMarketUsd(o, fb = null) {
    if (o?.market_value_usd != null && Number.isFinite(Number(o.market_value_usd))) return Math.max(0, num(o.market_value_usd, 0));
    const direct = num(o?.direct_api_usd, 0);
    if (direct > 0) return Math.max(0, round2(num(o?.api_retail_value_usd ?? o?.window_cost_usd ?? fb?.api_retail_value_usd ?? fb?.window_cost_usd, 0) + direct));
    const retail = o?.api_retail_value_usd ?? o?.window_cost_usd;
    if (retail != null && Number.isFinite(Number(retail))) return Math.max(0, num(retail, 0));
    return fb ? resolveMarketUsd(fb, null) : 0;
  }
  function resolveScopedProjectSeries(bundle, projectsRows, scopePid, plotWidth = 0) {
    const empty = { dates: [], series: [], otherSeries: null, tailIds: [], totalUsd: 0, stepHours: 24, cadenceLabel: "Daily", effRes: "", subDayAvail: false };
    const dcp = bundle?.home_billing?.daily_cost_by_project || bundle?.daily_cost_by_project, pHier = bundle?.project_hierarchy || {};
    const ps = bundle?.project_scope && typeof bundle.project_scope === "object" ? bundle.project_scope : null, aliases = new Set([scopePid]);
    const matches = (it) => Boolean(it && [it.project_id, it.id, it.slug, it.project_name, it.label].some((v) => v && aliases.has(String(v).trim())));
    if (ps && matches(ps)) [ps.project_id, ps.id, ps.slug, ps.project_name, ps.label].forEach((v) => { if (v) aliases.add(String(v).trim()); });
    const dcpHitRaw = Array.isArray(dcp?.dates) && dcp.dates.length && Array.isArray(dcp?.series) ? dcp.series.find((s) => s && !s.is_rollup && !s.is_other && matches(s) && Array.isArray(s.data)) : null;
    const oh = Array.isArray(pHier.other_projects) ? pHier.other_projects : (pHier.other_projects?.projects || []);
    const rowHit = [...(Array.isArray(projectsRows) ? projectsRows : []), ...(bundle?.home_billing?.project_cost_rows || [])].find((it) => it && !it.is_rollup && !it.is_other && matches(it));
    const hierHit = [...(pHier.top_projects || []), ...oh, ...(rowHit ? [rowHit] : []), ...(ps ? [ps] : [])].find((it) => it && !it.is_rollup && !it.is_other && matches(it));
    const intentRes = V9.state?.preferredResolution !== undefined ? V9.state.preferredResolution : V9.state?.resolution, wantsSubDay = intentRes === "6h" || intentRes === "12h";
    const useHierSubDay = Boolean(dcpHitRaw && wantsSubDay && !hasHourly(dcp.dates) && hasHourly(pHier.dates) && Array.isArray(hierHit?.cost_series) && hierHit.cost_series.length);
    const dcpHit = useHierSubDay ? null : dcpHitRaw, hit = dcpHit || hierHit;
    const srcDates = dcpHit ? dcp.dates.map((d) => String(d || "")) : (useHierSubDay ? pHier.dates.map((d) => String(d || "")) : pickDates(bundle, ps));
    if (!hit || !srcDates.length) return empty;
    const n = srcDates.length, arr = dcpHit ? dcpHit.data : (Array.isArray(hit.cost_series) && hit.cost_series.length ? hit.cost_series : (Array.isArray(hit.daily_costs) && hit.daily_costs.length ? hit.daily_costs : null));
    let rawData;
    if (arr) rawData = Array.from({ length: n }, (_, i) => Math.max(0, num(arr[i], 0)));
    else if (ps && matches(ps) && ps.daily_cost_by_pool?.layers && ps.daily_cost_by_pool?.dates?.length === n) {
      const l = ps.daily_cost_by_pool.layers; rawData = Array.from({ length: n }, (_, i) => round4(Math.max(0, num(l.google?.[i], 0) + num(l.partner?.[i], 0) + num(l.api?.[i], 0))));
    } else {
      const pb = bundle?.project_billing && typeof bundle.project_billing === "object" && (!bundle.project_billing.project_id || matches(bundle.project_billing)) ? bundle.project_billing : null;
      const mktSrc = [rowHit, pb, hit, ps].find((c) => c && ((c.market_value_usd != null && Number.isFinite(Number(c.market_value_usd))) || num(c.direct_api_usd, 0) > 0));
      rawData = makeCurveAllocator(bundle, n)(mktSrc ? resolveMarketUsd(mktSrc, hit || ps || pb) : resolveMarketUsd(hit, ps || pb));
    }
    const cadSrc = dcpHit ? dcp : (pHier.dates?.length ? pHier : (dcp?.dates?.length ? dcp : (bundle?.model_series?.dates?.length ? bundle.model_series : (ps?.daily_cost_by_pool || bundle?.home_billing?.daily_cost_by_pool))));
    const pid = String(hit.project_id || ps?.project_id || scopePid), label = String(hit.project_name || hit.label || ps?.project_name || pid);
    const res = packParsedSeries(srcDates, [Object.assign({}, hit, { project_id: pid, label, data: rawData })], null, cadSrc, bundle, projectsRows, [], plotWidth);
    return res.totalUsd > 0 ? res : Object.assign(empty, { dates: res.dates, stepHours: res.stepHours, cadenceLabel: res.cadenceLabel, effRes: res.effRes || "", subDayAvail: res.subDayAvail });
  }
  function rankChartItems(items, bundle, extraRows, tieCmp) {
    const rankMap = typeof V9.ProjectPalette?.rankProjects === "function" ? V9.ProjectPalette.rankProjects(bundle, extraRows) : null;
    if (rankMap && typeof rankMap.get === "function" && rankMap.size > 0) {
      return items.slice().sort((a, b) => {
        const ra = rankMap.has(a.project_id) ? rankMap.get(a.project_id) : 1e9;
        const rb = rankMap.has(b.project_id) ? rankMap.get(b.project_id) : 1e9;
        return (ra - rb) || (b.total - a.total) || tieCmp(a, b);
      });
    }
    return items.slice().sort((a, b) => (b.total - a.total) || tieCmp(a, b));
  }
  function resolveFallbackFromHierarchy(bundle, projectsRows, effTopN, plotWidth = 0) {
    const pHier = bundle?.project_hierarchy && typeof bundle.project_hierarchy === "object" ? bundle.project_hierarchy : {};
    const rowsIn = Array.isArray(projectsRows) && projectsRows.length ? projectsRows : (Array.isArray(bundle?.home_billing?.project_cost_rows) ? bundle.home_billing.project_cost_rows : []);
    const srcDates = [pHier.dates, bundle?.model_series?.dates, bundle?.home_billing?.daily_cost_by_pool?.dates, bundle?.daily_cost_by_pool?.dates].find((a) => Array.isArray(a) && a.length) || [];
    if (!srcDates.length) return { dates: [], series: [], otherSeries: null, tailIds: [], totalUsd: 0, stepHours: 24, cadenceLabel: "Daily", effRes: "", subDayAvail: false };
    const n = srcDates.length, alloc = makeCurveAllocator(bundle, n), hierMap = new Map(), rowMap = new Map(), ids = [];
    const addId = (id) => { const k = String(id || "").trim(); if (k && !OTHER_IDS.has(k) && !ids.includes(k)) ids.push(k); };
    (pHier.top_projects || []).forEach((p) => { if (p?.project_id && !p.is_rollup) { hierMap.set(String(p.project_id), p); addId(p.project_id); } });
    rowsIn.forEach((r) => { if (r?.project_id && !r.is_rollup) { rowMap.set(String(r.project_id), r); addId(r.project_id); } });
    const rawItems = ids.map((pid) => {
      const hp = hierMap.get(pid), r = rowMap.get(pid), arr = Array.isArray(hp?.cost_series) && hp.cost_series.length ? hp.cost_series : (Array.isArray(hp?.daily_costs) && hp.daily_costs.length ? hp.daily_costs : null);
      const rawData = arr ? Array.from({ length: n }, (_, i) => Math.max(0, num(arr[i], 0))) : alloc(resolveMarketUsd(r, hp));
      const total = round2(rawData.reduce((a, v) => a + v, 0));
      return total > 0 ? { project_id: pid, label: String(r?.project_name || r?.label || hp?.project_name || hp?.label || pid), color_slot: r?.color_slot ?? hp?.color_slot, data: rawData, total } : null;
    }).filter(Boolean);
    const items = rankChartItems(rawItems, bundle, rowsIn, (a, b) => a.label.localeCompare(b.label));
    const top = items.slice(0, effTopN), tail = items.slice(effTopN), oh = pHier.other_projects && typeof pHier.other_projects === "object" ? pHier.other_projects : null;
    const ohSeries = Array.isArray(oh?.cost_series) ? Array.from({ length: n }, (_, i) => Math.max(0, num(oh.cost_series[i], 0))) : alloc(resolveMarketUsd(oh));
    const otherData = Array.from({ length: n }, (_, i) => round4(ohSeries[i] + tail.reduce((s, t) => s + t.data[i], 0)));
    const cadSrc = pHier.dates?.length ? pHier : (bundle?.model_series?.dates?.length ? bundle.model_series : bundle?.home_billing?.daily_cost_by_pool);
    return packParsedSeries(srcDates, top, otherData, cadSrc, bundle, rowsIn, tail.map((t) => t.project_id), plotWidth);
  }
  function resolveProjectSeries(bundle, projectsRows, topN, scopePid = "", plotWidth = 0) {
    if (scopePid) return resolveScopedProjectSeries(bundle, projectsRows, scopePid, plotWidth);
    const dcp = bundle?.home_billing?.daily_cost_by_project || bundle?.daily_cost_by_project, effTopN = Math.max(1, Math.trunc(num(topN ?? dcp?.top_n, 10)));
    if (!dcp || !Array.isArray(dcp.dates) || !dcp.dates.length || !Array.isArray(dcp.series) || !dcp.series.length) return resolveFallbackFromHierarchy(bundle, projectsRows, effTopN, plotWidth);
    const pHier = bundle?.project_hierarchy && typeof bundle.project_hierarchy === "object" ? bundle.project_hierarchy : null;
    const wantsSubDay = V9.state?.resolution === "6h" || V9.state?.resolution === "12h";
    const hasHierCost = Boolean(pHier && hasHourly(pHier.dates) && ((Array.isArray(pHier.top_projects) && pHier.top_projects.some((p) => Array.isArray(p?.cost_series) && p.cost_series.length)) || (Array.isArray(pHier.other_projects?.cost_series) && pHier.other_projects.cost_series.length)));
    if (wantsSubDay && !hasHourly(dcp.dates) && hasHierCost) return resolveFallbackFromHierarchy(bundle, projectsRows, effTopN, plotWidth);
    const rawDates = dcp.dates.map((d) => String(d || "")), n = rawDates.length, rollups = [];
    const rawValid = dcp.series.filter((s) => s && s.project_id && Array.isArray(s.data)).map((s, idx) => {
      const pid = String(s.project_id).trim(), data = Array.from({ length: n }, (_, i) => Math.max(0, num(s.data[i], 0))), total = data.reduce((a, v) => a + v, 0);
      if (total <= 0) return null;
      if (OTHER_IDS.has(pid) || s.is_rollup || s.is_other) { rollups.push(data); return null; }
      return { project_id: pid, label: String(s.label || pid), color_slot: s.color_slot, data, total, idx };
    }).filter(Boolean);
    const valid = rankChartItems(rawValid, bundle, Array.isArray(projectsRows) && projectsRows.length ? projectsRows : dcp.series, (a, b) => a.idx - b.idx);
    const top = valid.slice(0, effTopN), tail = valid.slice(effTopN), rawOther = Array.isArray(dcp.other_series?.data) ? dcp.other_series.data : [];
    const otherData = Array.from({ length: n }, (_, i) => round4(Math.max(0, num(rawOther[i], 0)) + tail.reduce((s, t) => s + t.data[i], 0) + rollups.reduce((s, a) => s + a[i], 0)));
    return packParsedSeries(rawDates, top, otherData, dcp, bundle, projectsRows, tail.map((t) => t.project_id), plotWidth);
  }
  function resolveProjectColorMap(bundle, rows, topN) {
    const src = bundle && !bundle.home_billing && !bundle.project_hierarchy && Array.isArray(bundle.series) && Array.isArray(bundle.dates) ? { home_billing: { daily_cost_by_project: bundle } } : bundle;
    const parsed = resolveProjectSeries(src, rows, topN), map = {}, slate = resolveSlate();
    parsed.series.forEach((s) => { map[s.project_id] = s.color; });
    map.__other__ = slate; map.__other_projects__ = slate;
    const add = (it) => { const isObj = Boolean(it && typeof it === "object"), pid = String(isObj ? (it.project_id ?? it.id ?? "") : (it ?? "")).trim(); if (pid && !map[pid]) map[pid] = resolveColor(isObj ? it : pid, src, rows); };
    parsed.tailIds.forEach(add);
    (Array.isArray(rows) ? rows : (src?.home_billing?.project_cost_rows || [])).forEach(add);
    (src?.project_hierarchy?.top_projects || []).forEach(add);
    return map;
  }
  function formatAxisBucketLabel(raw, stepHours, multiDay) {
    const s = String(raw || "").trim(), m = stepHours < 24 ? /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s) : null;
    if (m) {
      const clk = typeof V9.fmtClock === "function" ? (V9.fmtClock(`${m[1]}T${m[2]}:00`) || m[2]) : m[2];
      return multiDay ? `${V9.Charts?.formatShortDateLabel ? V9.Charts.formatShortDateLabel(m[1], true) : m[1].slice(5)} ${clk}`.trim() : clk;
    }
    if (stepHours >= 720) { const mo = fmtMonthBucket(s); if (mo) return mo; }
    return s ? (V9.Charts?.formatShortDateLabel ? V9.Charts.formatShortDateLabel(s, true) : s.replace(/^(\d{4})-(\d{2}-\d{2})/, "$2")) : "";
  }
  function formatTooltipBucket(raw, stepHours) {
    const s = String(raw || "").trim(), m = stepHours < 24 ? /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s) : null;
    if (m) return `${typeof V9.fmtDate === "function" ? (V9.fmtDate(m[1]) || m[1]) : m[1]} ${typeof V9.fmtClock === "function" ? (V9.fmtClock(`${m[1]}T${m[2]}:00`) || m[2]) : m[2]}`.trim();
    if (stepHours >= 720) { const mo = fmtMonthBucket(s); if (mo) return mo; }
    const dFmt = s && typeof V9.fmtDate === "function" ? (V9.fmtDate(s.slice(0, 10)) || s) : s;
    if (!dFmt) return "";
    if (stepHours >= 720) return `Month of ${dFmt}`;
    if (stepHours === 336) return `2 weeks of ${dFmt}`;
    return stepHours >= 168 ? `Week of ${dFmt}` : (stepHours === 48 ? `2-day of ${dFmt}` : dFmt);
  }
  function buildTooltip(parsed, text, elev, spineCol, gridCol, axisFont) {
    return {
      trigger: "axis", renderMode: "html", axisPointer: { type: "shadow" }, confine: true,
      backgroundColor: elev, borderColor: spineCol, borderWidth: 1, extraCssText: "font-variant-numeric: tabular-nums;", textStyle: { color: text, fontSize: sfs(12), fontFamily: axisFont },
      formatter: (params) => {
        const rawList = Array.isArray(params) ? params : (params ? [params] : []);
        if (!rawList.length) return "";
        const idx = num(rawList[0].dataIndex, 0), hdr = formatTooltipBucket(parsed.dates[idx] ?? rawList[0].axisValueLabel ?? rawList[0].name, parsed.stepHours);
        const active = rawList.filter((p) => num(p?.value, 0) > 0), list = active.length ? active : rawList;
        let total = 0;
        const rows = list.map((p) => {
          const val = Math.max(0, num(p?.value, 0)); total += val;
          return `<div style="display:flex;align-items:center;justify-content:space-between;gap:14px;font-variant-numeric:tabular-nums"><span><span style="display:inline-block;inline-size:8px;block-size:8px;border-radius:999px;background:${esc(safeCol(p?.color))};margin-inline-end:6px"></span>${esc(p?.seriesName || "")}</span><strong>${esc(fmtUsd2(val))}</strong></div>`;
        }).join("");
        return `<div style="font-weight:700;margin-block-end:4px">${esc(hdr)}</div>${rows}<div style="display:flex;align-items:center;justify-content:space-between;gap:14px;margin-block-start:4px;padding-block-start:4px;border-block-start:1px solid ${esc(gridCol)};font-weight:700;font-variant-numeric:tabular-nums"><span>Total</span><span>${esc(fmtUsd2(total))}</span></div>`;
      },
    };
  }
  function unpackOptionArgs(bundle, scopeProjectId, optsArg) {
    const argObj = scopeProjectId && typeof scopeProjectId === "object" && !Array.isArray(scopeProjectId) ? scopeProjectId : null;
    const opts = optsArg && typeof optsArg === "object" ? optsArg : (argObj && argObj.project_id == null ? argObj : {});
    const projectsRows = Array.isArray(scopeProjectId) ? scopeProjectId : (Array.isArray(opts.projectsRows) ? opts.projectsRows : null);
    let scopePid = typeof scopeProjectId === "string" ? scopeProjectId.trim() : (argObj?.project_id != null ? String(argObj.project_id).trim() : "");
    if (!scopePid && typeof opts.scopeProjectId === "string") scopePid = opts.scopeProjectId.trim();
    if (!scopePid && bundle?.project_scope && typeof bundle.project_scope === "object") scopePid = String(bundle.project_scope.project_id || bundle.project_scope.id || bundle.project_scope.slug || "").trim();
    return { opts, projectsRows, scopePid };
  }
  function buildProjectCostOption(bundle, scopeProjectId, opts = null, parsedArg = null) {
    const u = unpackOptionArgs(bundle, scopeProjectId, opts), widthPx = num(u.opts.widthPx, 0), w = widthPx > 0 ? widthPx : 900, targetTicks = w < 440 ? 4 : w < 760 ? 6 : w < 1200 ? 9 : 12, parsed = parsedArg || resolveProjectSeries(bundle, u.projectsRows, u.opts.topN, u.scopePid, widthPx);
    const defs = parsed.series.map((s) => ({ name: s.label, color: s.color, data: s.data }));
    if (parsed.otherSeries) defs.push({ name: parsed.otherSeries.label, color: parsed.otherSeries.color, data: parsed.otherSeries.data });
    if (!parsed.dates.length || parsed.totalUsd <= 0 || !defs.length) return null;
    const dark = isDark(), text = readCss("--text-primary", dark ? "#F1F5F9" : "#0F172A"), muted = readCss("--text-muted", dark ? "#94A3B8" : "#475569");
    const gridCol = readCss("--border-hairline", dark ? "#1E293B" : "#E2E8F0"), spineCol = readCss("--border-strong", dark ? "#334155" : "#CBD5E1");
    const elev = readCss("--bg-elevated", dark ? "#1E293B" : "#F8FAFC"), seamCol = readCss("--v9-bar-seam", readCss("--bg-surface", dark ? "#131720" : "#ffffff")), axisFont = readCss("--font-mono", "monospace");
    const barMaxW = parsed.stepHours < 24 ? 18 : (parsed.stepHours >= 168 ? 30 : 24), fbRadius = parsed.dates.length > 31 ? 0 : [1, 1, 0, 0];
    const fbSeam = V9.UiShared?.resolveBarSeamStyle ? V9.UiShared.resolveBarSeamStyle(seamCol) : { borderColor: seamCol, borderWidth: 1 };
    const ds = V9.UiShared?.resolveBarDensityStyle
      ? V9.UiShared.resolveBarDensityStyle(seamCol, parsed.dates.length, barMaxW)
      : (fbSeam.borderWidth === 0 ? { ...fbSeam, borderRadius: 0, barMaxWidth: null, barCategoryGap: "0%", barGap: "0%" } : { ...fbSeam, borderRadius: fbRadius, barMaxWidth: barMaxW });
    const multiDay = new Set(parsed.dates.map((d) => String(d || "").slice(0, 10))).size > 1, axisLabels = parsed.dates.map((d) => formatAxisBucketLabel(d, parsed.stepHours, multiDay));
    const layoutProps = { ...(ds.barMaxWidth != null ? { barMaxWidth: ds.barMaxWidth } : {}) };
    if (ds.barCategoryGap != null) layoutProps.barCategoryGap = ds.barCategoryGap;
    if (ds.barGap != null) layoutProps.barGap = ds.barGap;
    const barStyle = { borderColor: ds.borderColor, borderWidth: ds.borderWidth, borderRadius: ds.borderRadius };
    let maxBin = 0;
    for (let i = 0; i < parsed.dates.length; i += 1) { let s = 0; for (let j = 0; j < defs.length; j += 1) s += num(defs[j].data[i], 0); if (s > maxBin) maxBin = s; }
    const rawSeries = defs.map((sd) => ({ name: sd.name, type: "bar", stack: "proj_usd", ...layoutProps, emphasis: { focus: "series" }, itemStyle: { color: sd.color, ...barStyle }, data: sd.data }));
    const series = sortBars(rawSeries).map((s) => ({ ...s, ...layoutProps, itemStyle: { ...(s.itemStyle || {}), ...barStyle } }));
    return {
      animation: false, backgroundColor: "transparent", tooltip: buildTooltip(parsed, text, elev, spineCol, gridCol, axisFont), legend: { show: false },
      grid: { left: maxBin >= 1000 ? 60 : 52, right: 16, top: 28, bottom: 26, containLabel: false },
      xAxis: { type: "category", data: axisLabels, axisLine: { lineStyle: { color: spineCol } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { color: muted, fontSize: sfs(11), fontFamily: axisFont, hideOverlap: true, interval: parsed.dates.length > targetTicks * 2 ? Math.max(1, Math.floor(parsed.dates.length / targetTicks)) : "auto" } },
      yAxis: { type: "value", name: "USD", nameLocation: "end", nameGap: 10, nameTextStyle: { color: muted, fontSize: sfs(11), fontFamily: axisFont }, min: 0, splitNumber: 4, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: muted, fontSize: sfs(11), fontFamily: axisFont, margin: 8, formatter: fmtAxisUsd }, splitLine: { lineStyle: { color: gridCol, type: "dashed" } } },
      series,
    };
  }
  function disposeInstance() { if (projRo) { projRo.disconnect(); projRo = null; } projRoHost = null; if (projChart && typeof projChart.isDisposed === "function" && !projChart.isDisposed()) projChart.dispose(); projChart = null; }
  function dispose() { disposeInstance(); lastState = null; lastWidthPx = 0; lastEffRes = ""; lastSubDayAvail = undefined; }
  function attachResizeObserver(host) { if (!host || typeof root.ResizeObserver !== "function" || (projRo && projRoHost === host)) return; if (projRo) { projRo.disconnect(); projRo = null; projRoHost = null; } projRoHost = host; projRo = new root.ResizeObserver(() => resize()); projRo.observe(host); }
  function render(arg1, arg2, arg3, arg4) {
    let hostEl = arg1, bundle = arg2, projectsRows = arg3, topN = arg4, scopeId = "";
    const isBundleFirst = arg1 && typeof arg1 === "object" && !arg1.nodeType && typeof arg1.tagName !== "string" && typeof arg1.querySelector !== "function" && (arg1.home_billing || arg1.project_hierarchy || arg1.period || arg1.model_series || arg1.daily_cost_by_project || arg1.project_scope || arg1.kpis || arg2 == null || (arg2 && typeof arg2 === "object" && (arg2.hostEl || arg2.cardEl)));
    if (isBundleFirst) {
      bundle = arg1; const o = arg2 && typeof arg2 === "object" ? arg2 : {};
      hostEl = o.hostEl || o.cardEl?.querySelector?.("#v9ProjectCostOverTimeChart") || getEl("v9ProjectCostOverTimeChart");
      projectsRows = o.projectsRows; topN = o.topN; scopeId = typeof o.scopeProjectId === "string" ? o.scopeProjectId.trim() : "";
    }
    const host = typeof hostEl === "string" ? getEl(hostEl) : hostEl;
    if (!scopeId && bundle?.project_scope && typeof bundle.project_scope === "object") scopeId = String(bundle.project_scope.project_id || bundle.project_scope.id || bundle.project_scope.slug || "").trim();
    lastState = { hostEl: host, bundle, projectsRows, topN, scopeId };
    if (!host) return null;
    const widthPx = num(host.clientWidth, 0), parsed = resolveProjectSeries(bundle, projectsRows, topN, scopeId, widthPx);
    const opt = buildProjectCostOption(bundle, scopeId || projectsRows, { topN, widthPx, projectsRows, scopeProjectId: scopeId }, parsed);
    if (!opt) { disposeInstance(); host.innerHTML = '<div class="v9-warmup-box">No project cost activity in this window.</div>'; return null; }
    if (typeof root.echarts === "undefined" || typeof root.echarts.init !== "function") {
      disposeInstance();
      const parts = parsed.series.slice(0, 4).map((s) => `${s.label} ${fmtUsd2(s.total)}`);
      if (parsed.otherSeries) parts.push(`Other ${fmtUsd2(parsed.otherSeries.total)}`);
      host.innerHTML = `<div class="v9-warmup-box v9-pool-chart-fallback" role="img" aria-label="Project cost over time ${esc(fmtUsd2(parsed.totalUsd))}" style="flex-direction:column;gap:0.38rem;font-variant-numeric:tabular-nums"><strong style="color:var(--text-primary)">${esc(parsed.cadenceLabel)} Project Cost \u00b7 ${esc(fmtUsd2(parsed.totalUsd))}</strong><span>${esc(parts.join(" \u00b7 "))}</span></div>`;
      return opt;
    }
    if (projChart && projChart.getDom?.() !== host) disposeInstance();
    if (host.clientWidth === 0 || host.clientHeight === 0) { attachResizeObserver(host); return opt; }
    if (host.querySelector?.(".v9-warmup-box")) host.innerHTML = "";
    if (!projChart || projChart.getDom?.() !== host || projChart.isDisposed?.()) { disposeInstance(); projChart = root.echarts.init(host, null, { renderer: "svg" }); }
    attachResizeObserver(host); projChart.setOption(opt, true); lastWidthPx = widthPx; lastEffRes = parsed.effRes || ""; lastSubDayAvail = parsed.subDayAvail;
    if (host.clientWidth > 0 && host.clientHeight > 0) { try { projChart.resize({ width: host.clientWidth, height: host.clientHeight }); } catch (_e) {} }
    return opt;
  }
  function resize() {
    let host = lastState?.hostEl;
    if (!host || host.isConnected === false) host = getEl("v9ProjectCostOverTimeChart");
    if (!host || host.isConnected === false) return;
    const w = num(host.clientWidth, 0), h = num(host.clientHeight, 0);
    if (!(w > 0 && h > 0)) return;
    if (projChart && !projChart.isDisposed?.() && projChart.getDom?.() === host) {
      const PG = V9.PeriodGrid, curEffRes = lastState?.bundle && PG?.binSeries ? resolveEffRes(PG, lastState.bundle, resolvePlotW(PG, w), lastSubDayAvail) : "";
      if (lastState?.bundle && (lastWidthPx <= 0 || (w < 480) !== (lastWidthPx < 480) || (curEffRes && curEffRes !== lastEffRes))) {
        const parsed = resolveProjectSeries(lastState.bundle, lastState.projectsRows, lastState.topN, lastState.scopeId, w);
        const opt = buildProjectCostOption(lastState.bundle, lastState.scopeId || lastState.projectsRows, { topN: lastState.topN, widthPx: w, projectsRows: lastState.projectsRows, scopeProjectId: lastState.scopeId }, parsed);
        if (opt) try { projChart.setOption(opt, true); lastEffRes = parsed.effRes || curEffRes || ""; lastSubDayAvail = parsed.subDayAvail; } catch (_e) {}
      }
      lastWidthPx = w;
      if (host.clientWidth > 0 && host.clientHeight > 0) { try { projChart.resize({ width: host.clientWidth, height: host.clientHeight }); } catch (_e) {} }
    } else if (lastState?.bundle) render(host, lastState.bundle, lastState.projectsRows, lastState.topN);
  }
  if (typeof root.addEventListener === "function" && V9._v9ProjectChartListenersWin !== root) {
    V9._v9ProjectChartListenersWin = root;
    const onThemeOrPalette = () => { if (lastState?.hostEl && lastState?.bundle) render(lastState.hostEl, lastState.bundle, lastState.projectsRows, lastState.topN); };
    ["v9-theme-changed", "v9-palette-changed"].forEach((ev) => root.addEventListener(ev, onThemeOrPalette));
    let densityPending = false;
    const runDensity = () => {
      const cv = V9.state?.cockpitView;
      if (lastState?.bundle && (!cv || cv === "billing" || cv === "analytics")) {
        const h = lastState.hostEl && lastState.hostEl.isConnected !== false ? lastState.hostEl : getEl("v9ProjectCostOverTimeChart");
        if (h) { render(lastState.bundle, { hostEl: h, projectsRows: lastState.projectsRows, topN: lastState.topN, scopeProjectId: lastState.scopeId }); return; }
      }
      resize();
    };
    const onDensity = () => {
      const raf = typeof root.requestAnimationFrame === "function" ? root.requestAnimationFrame.bind(root) : (typeof requestAnimationFrame === "function" ? requestAnimationFrame : null);
      if (!raf) { runDensity(); return; }
      if (densityPending) return;
      let ran = false;
      try {
        densityPending = true;
        raf(() => { ran = true; densityPending = false; runDensity(); });
      } catch (_e) {
        densityPending = false;
      }
      if (ran) densityPending = false;
    };
    root.addEventListener("v9-density-changed", onDensity);
  }
  V9.BillingProjectChart = { buildProjectCostOption, resolveProjectColorMap, render, resize, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
