/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Bidirectional Daily Workload & Cost by Model Chart & Opposing Caliper Table */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const TABLE_ID = "daily_cost_models";
  const DEFAULT_SORT = { key: "tokens", dir: "desc" };
  const LEGACY_SORT_MAP = { market: "market_value_usd", cost: "direct_api_usd", model: "label", calls: "steps" };
  const SORT_LABELS = { label: "Model", share: "Opposing Share", tokens: "Tokens", steps: "Steps", tok_per_step: "Tok / Step", input_tokens: "Input", output_tokens: "Output", rate: "Market Rate", market_value_usd: "Market Value", direct_api_usd: "Direct API $" };
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const SUBDAY_RE = /(?:T|\s)\d{2}(?::\d{2})?$/;
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;

  const uiState = { mode: "by_model", showAvg: false, hideDeprecated: false, valuationMode: "market", soloKey: "" };
  let poolChart = null, poolRo = null, poolRoHost = null, lastBundle = null, lastOpts = null, lastParsed = null, lastOpt = null, lastWidthPx = 0, lastEffRes = "", lastSubDayAvail;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDark = () => String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const num = (v, fb = 0) => { const n = Number(v); return v !== "" && v != null && typeof v !== "boolean" && Number.isFinite(n) ? n : fb; };
  const round1 = (n) => Math.round(num(n, 0) * 10) / 10, round2 = (n) => Math.round(num(n, 0) * 100) / 100, round4 = (n) => Math.round(num(n, 0) * 10000) / 10000;
  const sumArr = (a) => (Array.isArray(a) ? a.reduce((acc, v) => acc + Math.max(0, num(v, 0)), 0) : 0);
  const fmtUsd2 = (v) => `$${round2(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const safeCol = (c, fb = "#2563EB") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);
  const depModelColor = (meta, idx) => safeCol(V9.getDeprecatedModelColor ? V9.getDeprecatedModelColor(meta, idx) : readCss("--v9-dep-0", isDark() ? "rgba(203, 213, 225, 0.28)" : "rgba(15, 23, 42, 0.26)"));
  const isModelDeprecated = (o) => Boolean(o && (o.is_deprecated || o.deprecated || o.is_sunset || o.is_retired));
  const isMeteredFake = (mk, lbl) => { const k = String(mk || "").trim().toLowerCase(), l = String(lbl || "").trim().toLowerCase(); return k === "__metered_api__" || k === "metered" || k === "api" || l === "metered gemini api" || l === "metered"; };
  const normModelLabel = (raw, fb) => (V9.UiShared?.normalizeModelLabel ? V9.UiShared.normalizeModelLabel(raw) : "") || String((raw && typeof raw === "object" ? (raw.label || raw.short_label || raw.model_key || raw.key) : raw) || fb || "").trim();
  const fmtTok = (v) => {
    if (V9.BidirectionalPlot?.formatCompactTokens) return V9.BidirectionalPlot.formatCompactTokens(v);
    const n = num(v, 0), a = Math.abs(n);
    return a === 0 ? "0" : (a >= 1e9 ? `${(n / 1e9).toFixed(2).replace(/\.00$/, "")}B` : (a >= 1e6 ? `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M` : (a >= 1e3 ? `${(n / 1e3).toFixed(1).replace(/\.0$/, "")}K` : String(Math.round(n)))));
  };
  const resolveModelColor = (meta, mk, idx) => (isModelDeprecated(meta) ? depModelColor(meta, idx) : (typeof V9.getModelColor === "function" ? safeCol(V9.getModelColor(meta || mk, meta?.vendor_family || meta?.pool_key || meta?.pool, false)) : safeCol(typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(idx) : "#2563EB")));
  const hasHourly = (arr) => Array.isArray(arr) && arr.some((d) => SUBDAY_RE.test(String(d || "")));
  const hasAnyLayer = (o) => Boolean(o && ((o.token_layers && Object.keys(o.token_layers).length) || (o.layers && Object.keys(o.layers).length) || (o.cost_layers && Object.keys(o.cost_layers).length)));
  const slotUnit = (sh) => (sh === 1 ? "hours" : (sh < 24 ? `${sh}h buckets` : (sh === 48 ? "2-day buckets" : (sh === 336 ? "2-week buckets" : (sh >= 720 ? "months" : (sh >= 168 ? "weeks" : "days"))))));
  const fmtMonthBucket = (s) => { const mm = /^(\d{4})-(\d{2})/.exec(s); return mm && +mm[2] >= 1 && +mm[2] <= 12 ? `${MONTHS[+mm[2] - 1]} ${mm[1]}` : ""; };
  const normHourKey = (s) => { const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2})/.exec(String(s || "").trim()); return m ? `${m[1]}T${m[2]}` : String(s || "").trim().slice(0, 10); };
  const isoMonday = (ds) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ds || "").trim()); if (!m) return String(ds || "").trim().slice(0, 10); const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])); d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7)); return d.toISOString().slice(0, 10); };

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
    const buckets = new Map(), cols = keys.map(cleanLayer);
    for (let i = 0; i < n; i += 1) { const day = dates[i].slice(0, 10); if (!day) continue; const bKey = binWeekly ? isoMonday(day) : day, acc = buckets.get(bKey) || new Array(keys.length).fill(0); for (let j = 0; j < keys.length; j += 1) acc[j] += cols[j][i]; buckets.set(bKey, acc); }
    const outDates = Array.from(buckets.keys()).sort(), outLayers = {};
    keys.forEach((k, j) => { outLayers[k] = outDates.map((bk) => round4(buckets.get(bk)[j])); });
    return { dates: outDates, layers: outLayers, stepHours: binWeekly ? 168 : 24, cadenceTag: binWeekly ? "(Weekly)" : "(Daily)", cadenceLabel: binWeekly ? "Weekly" : "Daily", effRes: "", subDayAvail };
  }

  function alignArrayToDates(srcDates, srcArr, targetDates, targetStepHours) {
    const n = targetDates.length;
    if (!n || !Array.isArray(srcArr) || !srcArr.length) return new Array(n).fill(0);
    const sDates = Array.isArray(srcDates) ? srcDates.map((d) => String(d || "").trim()) : [];
    if (!sDates.length || (sDates.length === n && sDates.every((d, i) => d === targetDates[i]))) return Array.from({ length: n }, (_, i) => Math.max(0, num(srcArr[i], 0)));
    const tgtSubDay = targetStepHours < 24 || hasHourly(targetDates), weekly = targetStepHours >= 168;
    if (tgtSubDay && !hasHourly(sDates)) {
      const byDay = new Map(), counts = new Map();
      sDates.forEach((d, i) => { const day = d.slice(0, 10); if (day) byDay.set(day, (byDay.get(day) || 0) + Math.max(0, num(srcArr[i], 0))); });
      targetDates.forEach((d) => { const day = d.slice(0, 10); if (day) counts.set(day, (counts.get(day) || 0) + 1); });
      return targetDates.map((d) => { const day = d.slice(0, 10), c = counts.get(day) || 0; return c > 0 ? round4((byDay.get(day) || 0) / c) : 0; });
    }
    const keyFn = tgtSubDay ? normHourKey : (weekly ? (d) => isoMonday(d.slice(0, 10)) : (d) => d.slice(0, 10)), acc = new Map();
    sDates.forEach((d, i) => { const k = keyFn(d); if (k) acc.set(k, (acc.get(k) || 0) + Math.max(0, num(srcArr[i], 0))); });
    return targetDates.map((d) => round4(acc.get(keyFn(d)) || 0));
  }

  function allocateTotalByWeights(totalUsd, weights, n) {
    const tot = Math.max(0, num(totalUsd, 0)), wSum = sumArr(weights);
    return (tot <= 0 || n <= 0 || wSum <= 0) ? new Array(Math.max(0, n)).fill(0) : Array.from({ length: n }, (_, i) => round4(tot * (Math.max(0, num(weights[i], 0)) / wSum)));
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

  function buildDailyBuckets(dates, models, stepHours, poolDirectArr) {
    const hasPoolDir = Array.isArray(poolDirectArr) && poolDirectArr.some((v) => v > 0);
    return dates.map((d, i) => {
      let tok = 0, stp = 0, mkt = 0, dir = 0; const byModel = {};
      models.forEach((m) => {
        const mt = Math.max(0, num(m.tokensData?.[i], 0)), ms = Math.max(0, num(m.stepsData?.[i], 0)), mm = Math.max(0, num(m.marketData?.[i], 0)), md = Math.max(0, num(m.directData?.[i], 0));
        tok += mt; stp += ms; mkt += mm; dir += md;
        if (mt > 0 || ms > 0 || mm > 0 || md > 0) byModel[m.key] = { tokens: Math.round(mt), steps: Math.round(ms), market_value_usd: round4(mm), direct_api_usd: round4(md) };
      });
      const dirVal = hasPoolDir ? round4(Math.max(0, num(poolDirectArr[i], 0))) : round4(dir);
      return { date: d, label: formatTooltipBucket(d, stepHours), tokens: Math.round(tok), steps: Math.round(stp), market_value_usd: round4(mkt), direct_api_usd: dirVal, marketValue: round4(mkt), directApi: dirVal, by_model: byModel };
    });
  }

  function resolveModelSeries(bundle, plotWidth = 0) {
    const empty = { mode: "model", dates: [], models: [], buckets: [], totals: { all: 0, market_value_usd: 0, direct_api_usd: 0, tokens: 0, steps: 0 }, stepHours: 24, cadenceTag: "(Daily)", cadenceLabel: "Daily", effRes: "", subDayAvail: false, dirFromPool: false };
    if (!bundle || typeof bundle !== "object") return empty;
    const isScoped = Boolean(bundle.project_scope), intentRes = V9.state?.preferredResolution !== undefined ? V9.state.preferredResolution : V9.state?.resolution, wantsSubDay = intentRes === "6h" || intentRes === "12h";
    const dcm = isScoped ? (bundle.project_billing?.daily_cost_by_model || bundle.project_scope?.billing?.daily_cost_by_model || bundle.daily_cost_by_model) : (bundle.home_billing?.daily_cost_by_model || bundle.daily_cost_by_model);
    const dcp = isScoped ? (bundle.project_billing?.daily_cost_by_pool || bundle.project_scope?.billing?.daily_cost_by_pool || bundle.daily_cost_by_pool) : (bundle.home_billing?.daily_cost_by_pool || bundle.daily_cost_by_pool);
    const ms = isScoped ? (hasAnyLayer(bundle.project_scope?.model_series) ? bundle.project_scope.model_series : (bundle.model_series || bundle.project_scope?.model_series || {})) : (hasAnyLayer(bundle.model_series) ? bundle.model_series : (bundle.project_scope?.model_series || bundle.model_series || {}));
    const msDates = Array.isArray(ms.dates) ? ms.dates.map((d) => String(d || "").trim()) : [], msLbl = ms.labels && typeof ms.labels === "object" ? ms.labels : {};
    const dcmOk = Boolean(dcm && Array.isArray(dcm.dates) && dcm.dates.length && Array.isArray(dcm.series)), dcmDates = dcmOk ? dcm.dates.map((d) => String(d || "").trim()) : [];
    const useMsDates = !dcmOk || (wantsSubDay && !hasHourly(dcmDates) && hasHourly(msDates)), src = useMsDates ? ms : dcm, rawDates = useMsDates ? msDates : dcmDates;
    if (!rawDates.length) return empty;
    const cad = resolveCadence(src, rawDates, bundle), dcmMap = new Map(), keyOrder = [], labels = { ...msLbl };
    const addKey = (k, lbl) => { const mk = String(k || "").trim(); if (!mk || isMeteredFake(mk, lbl || labels[mk]) || keyOrder.includes(mk)) return; keyOrder.push(mk); if (lbl) labels[mk] = lbl; };
    if (dcmOk) dcm.series.forEach((s) => { const mk = String(s?.model_key || s?.key || "").trim(); if (!mk || isMeteredFake(mk, s?.label)) return; dcmMap.set(mk, s); addKey(mk, s?.label); });
    [...(Array.isArray(ms.keys) ? ms.keys : []), ...Object.keys(ms.token_layers || {}), ...Object.keys(ms.layers || {}), ...Object.keys(ms.cost_layers || {})].forEach((k) => addKey(k, msLbl[k]));
    if (!keyOrder.length) return empty;
    const packedLayers = {}, packedKeys = []; let hasExplicitDir = false;
    keyOrder.forEach((mk) => {
      const ds = dcmMap.get(mk), meta = resolveModelMeta(bundle, mk);
      const mArr = ds && Array.isArray(ds.data) ? alignArrayToDates(dcmDates, ds.data, rawDates, cad.stepHours) : alignArrayToDates(msDates, ms.cost_layers?.[mk], rawDates, cad.stepHours);
      const tArr = ds && Array.isArray(ds.token_data || ds.tokens) ? alignArrayToDates(dcmDates, ds.token_data || ds.tokens, rawDates, cad.stepHours) : alignArrayToDates(msDates, ms.token_layers?.[mk], rawDates, cad.stepHours);
      const sArr = ds && Array.isArray(ds.step_data || ds.steps) ? alignArrayToDates(dcmDates, ds.step_data || ds.steps, rawDates, cad.stepHours) : alignArrayToDates(msDates, ms.layers?.[mk], rawDates, cad.stepHours);
      const dArr = ds && Array.isArray(ds.direct_api_data) ? (hasExplicitDir = true, alignArrayToDates(dcmDates, ds.direct_api_data, rawDates, cad.stepHours)) : allocateTotalByWeights(Math.max(num(ds?.direct_api_usd, 0), num(meta?.direct_api_usd, 0)), mArr.some((v) => v > 0) ? mArr : (tArr.some((v) => v > 0) ? tArr : sArr), rawDates.length);
      packedLayers[`t:${mk}`] = tArr; packedLayers[`s:${mk}`] = sArr; packedLayers[`m:${mk}`] = mArr; packedLayers[`d:${mk}`] = dArr; packedKeys.push(`t:${mk}`, `s:${mk}`, `m:${mk}`, `d:${mk}`);
    });
    const usePoolDir = !hasExplicitDir && Array.isArray(dcp?.layers?.api) && Array.isArray(dcp?.dates) && dcp.dates.length > 0;
    if (usePoolDir) { packedLayers.__pool_dir__ = alignArrayToDates(dcp.dates, dcp.layers.api, rawDates, cad.stepHours); packedKeys.push("__pool_dir__"); }
    const binned = adaptivelyBinSeries(rawDates, packedLayers, packedKeys, cad, bundle, plotWidth);
    const models = keyOrder.map((mk, idx) => {
      const tokensData = binned.layers[`t:${mk}`] || [], stepsData = binned.layers[`s:${mk}`] || [], marketData = binned.layers[`m:${mk}`] || [], directData = binned.layers[`d:${mk}`] || [];
      const totalTokens = Math.round(sumArr(tokensData)), totalSteps = Math.round(sumArr(stepsData)), total = round2(sumArr(marketData)), totalDirect = round2(sumArr(directData));
      if (totalTokens <= 0 && totalSteps <= 0 && total <= 0 && totalDirect <= 0) return null;
      const meta = resolveModelMeta(bundle, mk), rawLbl = meta?.label || meta?.short_label || labels[mk] || mk;
      if (isMeteredFake(mk, rawLbl)) return null;
      const name = normModelLabel(rawLbl, mk);
      return { key: mk, name, legName: name, color: resolveModelColor(meta, mk, idx), is_deprecated: isModelDeprecated(meta), tokensData, stepsData, marketData, directData, data: marketData, total, totalTokens, totalSteps, totalDirect };
    }).filter(Boolean).sort((a, b) => (b.total - a.total) || (b.totalTokens - a.totalTokens) || (b.totalSteps - a.totalSteps));
    const poolDirBinned = usePoolDir ? binned.layers.__pool_dir__ : null, dirFromPool = Boolean(poolDirBinned && poolDirBinned.some((v) => v > 0));
    const buckets = buildDailyBuckets(binned.dates, models, binned.stepHours, dirFromPool ? poolDirBinned : null);
    const sumMkt = round2(buckets.reduce((a, b) => a + b.market_value_usd, 0)), sumDir = round2(buckets.reduce((a, b) => a + b.direct_api_usd, 0));
    const sumTok = Math.round(buckets.reduce((a, b) => a + b.tokens, 0)), sumStp = Math.round(buckets.reduce((a, b) => a + b.steps, 0));
    return { mode: "model", dates: binned.dates, models, buckets, totals: { all: sumMkt, market_value_usd: sumMkt, direct_api_usd: sumDir, tokens: sumTok, steps: sumStp }, stepHours: binned.stepHours, cadenceTag: binned.cadenceTag, cadenceLabel: binned.cadenceLabel, effRes: binned.effRes || "", subDayAvail: binned.subDayAvail, dirFromPool };
  }

  function formatAxisBucketLabel(raw, stepHours, multiDay) {
    const s = String(raw || "").trim(); if (!s) return "";
    if (stepHours < 24) {
      const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s);
      if (m) {
        const clk = typeof V9.fmtClock === "function" ? (V9.fmtClock(`${m[1]}T${m[2]}:00`) || m[2]) : m[2];
        return multiDay ? `${V9.Charts?.formatShortDateLabel ? V9.Charts.formatShortDateLabel(m[1], true) : m[1].slice(5)} ${clk}`.trim() : clk;
      }
    }
    if (stepHours >= 720) { const mo = fmtMonthBucket(s); if (mo) return mo; }
    return V9.Charts?.formatShortDateLabel ? V9.Charts.formatShortDateLabel(s, true) : s.replace(/^(\d{4})-(\d{2}-\d{2})/, "$2");
  }

  function formatTooltipBucket(raw, stepHours) {
    const s = String(raw || "").trim(); if (!s) return "";
    if (stepHours < 24) {
      const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s);
      if (m) return `${typeof V9.fmtDate === "function" ? (V9.fmtDate(m[1]) || m[1]) : m[1]} ${typeof V9.fmtClock === "function" ? (V9.fmtClock(`${m[1]}T${m[2]}:00`) || m[2]) : m[2]}`.trim();
    }
    if (stepHours >= 720) { const mo = fmtMonthBucket(s); if (mo) return `Month of ${mo}`; }
    const dFmt = typeof V9.fmtDate === "function" ? (V9.fmtDate(s.slice(0, 10)) || s) : s;
    return stepHours === 336 ? `2 weeks of ${dFmt}` : (stepHours >= 168 ? `Week of ${dFmt}` : (stepHours === 48 ? `2-day of ${dFmt}` : dFmt));
  }

  const effectiveSoloKey = (models) => (uiState.soloKey && (Array.isArray(models) ? models : []).some((m) => m.key === uiState.soloKey && (!uiState.hideDeprecated || !m.is_deprecated)) ? uiState.soloKey : "");

  function buildDailyModelCostOption(bundle, opts = {}, parsedArg = null) {
    const BP = V9.BidirectionalPlot; if (!BP || typeof BP.buildOption !== "function") return null;
    const widthPx = num(opts.widthPx, 0) > 0 ? num(opts.widthPx, 0) : 900, parsed = parsedArg || resolveModelSeries(bundle, widthPx);
    const models = Array.isArray(parsed?.models) ? parsed.models : [], dates = Array.isArray(parsed?.dates) ? parsed.dates : [];
    if (!dates.length || !models.length) return null;
    const hideDep = opts.hideDeprecated !== undefined ? Boolean(opts.hideDeprecated) : uiState.hideDeprecated;
    const mode = opts.mode || uiState.mode, showAvg = opts.showAvg !== undefined ? Boolean(opts.showAvg) : uiState.showAvg;
    const valMode = opts.valuationMode || uiState.valuationMode, soloKey = opts.soloKey !== undefined ? String(opts.soloKey || "") : effectiveSoloKey(models);
    const effSolo = mode === "combined" ? "" : soloKey;
    const visModels = models.filter((m) => (!hideDep || !m.is_deprecated) && (!effSolo || m.key === effSolo)), n = dates.length;
    const tokSums = new Array(n).fill(0), stpSums = new Array(n).fill(0), mktCurve = new Array(n).fill(0), dirCurve = new Array(n).fill(0);
    const srcBuckets = Array.isArray(parsed.buckets) ? parsed.buckets : [];
    for (let i = 0; i < n; i += 1) {
      let hasModDir = false;
      visModels.forEach((m) => {
        tokSums[i] += Math.max(0, num(m.tokensData?.[i], 0)); stpSums[i] += Math.max(0, num(m.stepsData?.[i], 0));
        mktCurve[i] += Math.max(0, num((m.marketData || m.data)?.[i], 0));
        const dv = Math.max(0, num(m.directData?.[i], 0)); if (dv > 0) hasModDir = true; dirCurve[i] += dv;
      });
      if (!hideDep && !effSolo && srcBuckets[i]) {
        if (mktCurve[i] <= 0 && num(srcBuckets[i].market_value_usd, 0) > 0) mktCurve[i] = num(srcBuckets[i].market_value_usd, 0);
        if ((parsed.dirFromPool || !hasModDir) && num(srcBuckets[i].direct_api_usd, 0) > 0) dirCurve[i] = num(srcBuckets[i].direct_api_usd, 0);
      }
      mktCurve[i] = round4(mktCurve[i]); dirCurve[i] = round4(dirCurve[i]);
    }
    if (!tokSums.some((v) => v > 0) && !stpSums.some((v) => v > 0) && !mktCurve.some((v) => v > 0) && !dirCurve.some((v) => v > 0) && num(parsed.totals?.all, 0) <= 0) return null;
    const activeBuckets = tokSums.reduce((c, v, i) => c + (v > 0 || stpSums[i] > 0 ? 1 : 0), 0);
    const multiDay = new Set(dates.map((d) => String(d || "").slice(0, 10))).size > 1, axisLabels = dates.map((d) => formatAxisBucketLabel(d, num(parsed.stepHours, 24), multiDay));
    const dark = isDark(), mktCol = safeCol(readCss("--text-primary", dark ? "#E2E8F0" : "#1E293B")), dirCol = safeCol(readCss("--v9-chart-3", readCss("--accent-secondary", dark ? "#FBBF24" : "#B45309")));
    const opt = BP.buildOption({
      labels: axisLabels, isBilling: true, mode, showAvg, hideDeprecated: hideDep, valuationMode: valMode, soloKey: effSolo,
      tokensSeries: models.map((m) => ({ key: m.key, name: m.name, color: m.color, deprecated: Boolean(m.is_deprecated), data: Array.isArray(m.tokensData) ? m.tokensData : new Array(n).fill(0) })),
      stepsSeries: models.map((m) => ({ key: m.key, name: m.name, color: m.color, deprecated: Boolean(m.is_deprecated), data: Array.isArray(m.stepsData) ? m.stepsData : new Array(n).fill(0) })),
      overlaySeries: [{ mode: "market", name: "Market Value", color: mktCol, data: mktCurve }, { mode: "direct", name: "Direct API $", color: dirCol, data: dirCurve }],
      bucketMeta: dates.map((d, i) => ({ label: srcBuckets[i]?.label || formatTooltipBucket(d, num(parsed.stepHours, 24)), marketValue: mktCurve[i], directApi: dirCurve[i] })),
      activeAvgTokens: activeBuckets > 0 ? sumArr(tokSums) / activeBuckets : 0, activeAvgSteps: activeBuckets > 0 ? sumArr(stpSums) / activeBuckets : 0,
      chartWidthPx: widthPx, heightPx: num(opts.heightPx, 0), dark,
    });
    if (opt) { opt.independentYSpan = true; if (typeof BP.syncBidirectionalGutters === "function") BP.syncBidirectionalGutters(opt, widthPx); }
    return opt;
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
    const extract = V9.BillingMath?.extractBillingRowFields;
    const rows = keys.map((mk, idx) => {
      const u = usageMap.get(mk) || null, rc = rateMap.get(mk) || null, cm = chartMap.get(mk) || null, merged = { ...(u || {}), ...(rc || {}) };
      const rawLbl = rc?.label || u?.label || rc?.short_label || u?.short_label || cm?.name || mk;
      if (isMeteredFake(mk, rawLbl)) return null;
      const dSteps = Math.max(num(u?.actual_calls ?? u?.calls ?? u?.steps, 0), num(rc?.actual_calls ?? rc?.calls ?? rc?.steps, 0), num(cm?.totalSteps, 0)), dTok = Math.max(num(rc?.tokens ?? rc?.est_tokens, 0), num(u?.est_tokens ?? u?.tokens, 0), num(cm?.totalTokens, 0));
      const bf = extract ? extract(rc, u, cm) : { input_tokens: null, cached_input_tokens: null, output_tokens: null, input_usd_per_1m: null, cached_usd_per_1m: null, output_usd_per_1m: null, steps: dSteps, tokens: dTok, direct_api_usd: Math.max(round2(rc?.direct_api_usd ?? 0), round2(u?.direct_api_usd ?? 0), round2(cm?.totalDirect ?? 0)), market_value_usd: Math.max(round2(rc?.market_value_usd ?? 0), round2(u?.market_value_usd ?? 0), round2(cm?.total ?? 0)), tok_per_step: dSteps > 0 && dTok > 0 ? dTok / dSteps : null, last_5h: u?.last_5h || rc?.last_5h || null, last_7d: u?.last_7d || rc?.last_7d || null };
      if (bf.tokens <= 0 && bf.steps <= 0 && bf.market_value_usd <= 0 && bf.direct_api_usd <= 0) return null;
      const isDep = isModelDeprecated(merged), color = isDep ? depModelColor(merged, idx) : (cm?.color || resolveModelColor(merged, mk, idx));
      const shortRaw = String(rc?.short_label || u?.short_label || "").trim(), label = normModelLabel(rawLbl, mk);
      return {
        model_key: mk, solo_key: mk, label, short_label: shortRaw && shortRaw !== label ? shortRaw : "", color,
        is_deprecated: isDep, deprecated: isDep, actual_calls: bf.steps, ...bf,
        rate_in: bf.input_usd_per_1m, rate_cache: bf.cached_usd_per_1m, rate_out: bf.output_usd_per_1m,
        cost_usd: bf.direct_api_usd, market_usd: bf.market_value_usd,
        prev_5h: u?.prev_5h || rc?.prev_5h || null, prev_7d: u?.prev_7d || rc?.prev_7d || null,
        raw_share_pct: num(u?.cost_share_pct ?? rc?.cost_share_pct, 0), raw: merged,
      };
    }).filter(Boolean);
    const totTok = rows.reduce((a, r) => a + r.tokens, 0), totStp = rows.reduce((a, r) => a + r.steps, 0);
    const totMkt = rows.reduce((a, r) => a + r.market_usd, 0), totCost = rows.reduce((a, r) => a + r.cost_usd, 0);
    rows.forEach((r) => {
      r.tokens_pct = totTok > 0 ? round1((r.tokens / totTok) * 100) : 0;
      r.steps_pct = totStp > 0 ? round1((r.steps / totStp) * 100) : 0;
      r.cost_share_pct = totMkt > 0 ? round1((r.market_usd / totMkt) * 100) : (totCost > 0 ? round1((r.cost_usd / totCost) * 100) : round1(r.raw_share_pct));
    });
    return rows;
  }

  function resolveLocalSort(tableId) {
    const st = (V9.state = V9.state || {}); if (!st.tableSort || typeof st.tableSort !== "object") st.tableSort = {};
    const cur = st.tableSort[tableId];
    if (!cur || !cur.key) st.tableSort[tableId] = { ...DEFAULT_SORT };
    else if (LEGACY_SORT_MAP[cur.key]) st.tableSort[tableId] = { key: LEGACY_SORT_MAP[cur.key], dir: cur.dir === "asc" ? "asc" : "desc" };
    return V9.TableSort?.getSort ? V9.TableSort.getSort(tableId) : st.tableSort[tableId];
  }

  function sortModelTableRows(rows) {
    const ex = {
      label: { type: "text", get: (r) => r.label },
      share: (r) => { const t = Math.max(0, Number(r.tokens) || 0); return Math.round((Number(r.tokens_pct || 0) + Number(r.steps_pct || 0)) * 1e4) + (t > 0 ? t / (t + 1e6) : 0); },
      tokens: (r) => r.tokens, steps: (r) => r.steps,
      tok_per_step: (r) => (Number(r.steps) > 0 && Number(r.tokens) > 0 ? (Number.isFinite(Number(r.tok_per_step)) && Number(r.tok_per_step) > 0 ? Number(r.tok_per_step) : Number(r.tokens) / Number(r.steps)) : null),
      input_tokens: (r) => r.input_tokens, output_tokens: (r) => r.output_tokens,
      rate: (r) => r.input_usd_per_1m ?? r.output_usd_per_1m, market_value_usd: (r) => r.market_usd, direct_api_usd: (r) => r.cost_usd,
    };
    const cur = resolveLocalSort(TABLE_ID);
    if (V9.TableSort?.sortItems) return V9.TableSort.sortItems(rows, TABLE_ID, ex);
    const spec = ex[cur.key], getVal = typeof spec === "function" ? spec : spec?.get; if (typeof getVal !== "function") return rows.slice();
    const isText = spec?.type === "text", f = cur.dir === "asc" ? 1 : -1;
    return rows.map((item, idx) => ({ item, idx, v: getVal(item) })).sort((a, b) => {
      if (isText) {
        const c = String(a.v || "").localeCompare(String(b.v || ""), undefined, { numeric: true, sensitivity: "base" });
        return c !== 0 ? c * f : a.idx - b.idx;
      }
      const av = a.v, bv = b.v;
      const aMiss = av == null || av === "" || typeof av === "boolean" || Array.isArray(av) || !Number.isFinite(Number(av));
      const bMiss = bv == null || bv === "" || typeof bv === "boolean" || Array.isArray(bv) || !Number.isFinite(Number(bv));
      if (aMiss && bMiss) return a.idx - b.idx;
      if (aMiss) return 1;
      if (bMiss) return -1;
      const c = Number(av) - Number(bv);
      return c !== 0 ? c * f : a.idx - b.idx;
    }).map((e) => e.item);
  }

  function renderModelTable(tableTarget, bundle, parsedArg = null) {
    if (!tableTarget) return;
    const OC = V9.OpposingCaliper, sorted = sortModelTableRows(buildModelTableRows(bundle, parsedArg));
    const bundleLive = bundle?.live !== false && (!bundle?.period || bundle.period.live !== false);
    const soloKey = effectiveSoloKey((parsedArg || lastParsed)?.models || sorted.map((r) => ({ key: r.model_key, is_deprecated: r.is_deprecated })));
    const legendHtml = V9.UiShared?.renderTableFooterLegend ? (V9.UiShared.renderTableFooterLegend("billing_models") || "") : "";
    if (!OC?.renderTableHtml) { tableTarget.innerHTML = `<div class="v9-warmup-box">Opposing caliper renderer unavailable.</div>`; return; }
    tableTarget.innerHTML = OC.renderTableHtml({
      kind: "billing_models", tableId: TABLE_ID, caption: "Daily workload and cost by model", rows: sorted, bundleLive, soloKey, sortState: resolveLocalSort(TABLE_ID),
      showDeprecated: !uiState.hideDeprecated, expandedDeprecated: Boolean(V9.state?.showBillingDeprecatedModels), emptyText: "No model workload or cost activity in this window.",
    }) + legendHtml;
    OC.bindTableEvents?.(tableTarget, {
      onSort: (colKey) => {
        const defDir = colKey === "label" ? "asc" : "desc";
        const next = V9.TableSort?.setSort ? V9.TableSort.setSort(TABLE_ID, colKey, defDir) : (() => { const c = resolveLocalSort(TABLE_ID); if (c.key === colKey) c.dir = c.dir === "asc" ? "desc" : "asc"; else { c.key = colKey; c.dir = defDir; } return c; })();
        renderModelTable(tableTarget, lastBundle || bundle, lastParsed || parsedArg);
        const statusEl = getEl("v9SortStatus"); if (statusEl) statusEl.textContent = `Sorted by ${SORT_LABELS[colKey] || colKey}, ${next.dir === "asc" ? "ascending" : "descending"}, ${sorted.length} rows`;
        if (typeof colKey === "string" && /^[a-z0-9_]+$/i.test(colKey)) tableTarget.querySelector?.(`button[data-sort-table="${TABLE_ID}"][data-sort-key="${colKey}"]`)?.focus?.({ preventScroll: true });
      },
      onToggleDeprecated: () => {
        const st = (V9.state = V9.state || {}); st.showBillingDeprecatedModels = !st.showBillingDeprecatedModels;
        renderModelTable(tableTarget, lastBundle || bundle, lastParsed || parsedArg);
        tableTarget.querySelector?.(".v9-opp-dep-toggle")?.focus?.({ preventScroll: true });
      },
      onSolo: (key) => {
        const next = uiState.soloKey === key ? "" : key; uiState.soloKey = next;
        if (next && uiState.mode === "combined") uiState.mode = "by_model";
        if (lastBundle) renderDailyPoolCostChart(lastBundle, lastOpts || {});
        const nodes = tableTarget.querySelectorAll ? Array.from(tableTarget.querySelectorAll("tr.v9-opp-row")) : [];
        nodes.find((tr) => tr.getAttribute("data-solo-key") === key)?.focus?.({ preventScroll: true });
      },
    });
  }

  function hideStaleEl(el) { if (el) { el.innerHTML = ""; el.hidden = true; if (el.style) el.style.display = "none"; } }
  function syncCardMeta(parsed, cardEl, bundle) {
    const titleEl = cardEl?.querySelector?.("#v9DailyPoolTitle") || getEl("v9DailyPoolTitle") || null;
    if (titleEl) titleEl.textContent = "Daily Workload & Cost by Model";
    const subEl = cardEl?.querySelector?.("#v9DailyPoolSub") || getEl("v9DailyPoolSub") || null;
    if (subEl) {
      const spanTag = typeof V9.getActiveSpanTag === "function" ? String(V9.getActiveSpanTag(bundle) || "").trim() : "", cadLbl = parsed?.cadenceLabel || "Daily";
      const nSeries = parsed?.models?.length || 0, solo = effectiveSoloKey(parsed?.models), prefix = spanTag && spanTag.toLowerCase() !== cadLbl.toLowerCase() ? `${spanTag} ${cadLbl}` : cadLbl;
      const countTxt = nSeries > 0 ? (solo ? `1 solo / ${nSeries} models` : `${nSeries} ${nSeries === 1 ? "model" : "models"}`) : "";
      subEl.textContent = countTxt ? `${prefix} \u00b7 ${countTxt}` : prefix;
    }
    hideStaleEl(cardEl?.querySelector?.("#v9DailyCostModeGroup") || getEl("v9DailyCostModeGroup"));
    hideStaleEl(cardEl?.querySelector?.("#v9DailyPoolLegend") || getEl("v9DailyPoolLegend"));
  }

  function ensureCardDom(opts) {
    const rawCard = opts?.cardEl || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost"), cardEl = rawCard && rawCard.id !== "v9DailyPoolCostChart" ? rawCard : null;
    let host = opts?.hostEl || getEl("v9DailyPoolCostChart") || cardEl?.querySelector?.("#v9DailyPoolCostChart") || (rawCard?.id === "v9DailyPoolCostChart" ? rawCard : null);
    if (cardEl && !host) {
      cardEl.innerHTML = `<div class="v9-card-head"><div class="v9-analytics-bar-grp"><h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Workload &amp; Cost by Model</h2><span id="v9DailyPoolSub" class="v9-card-sub"></span></div></div><div id="v9DailyPoolCostChart" class="v9-echarts-host v9-echarts-host-daily" aria-label="Daily workload and cost by model chart"></div><div id="v9DailyModelTableWrap" class="v9-daily-model-table-wrap"></div>`;
      host = cardEl.querySelector?.("#v9DailyPoolCostChart") || getEl("v9DailyPoolCostChart") || null;
    }
    const mkDiv = (id, cls) => { const d = document.createElement("div"); if (d.setAttribute) { d.setAttribute("id", id); d.setAttribute("class", cls); } else { d.id = id; d.className = cls; } return d; };
    const canMk = typeof document !== "undefined" && typeof document.createElement === "function";
    let tableWrap = cardEl?.querySelector?.("#v9DailyModelTableWrap") || getEl("v9DailyModelTableWrap") || null;
    if (!tableWrap && host && canMk) { tableWrap = mkDiv("v9DailyModelTableWrap", "v9-daily-model-table-wrap"); if (host.parentNode?.insertBefore) host.parentNode.insertBefore(tableWrap, host.nextSibling || null); else cardEl?.appendChild?.(tableWrap); }
    let controlsEl = tableWrap?.querySelector?.("#v9DailyPoolControls") || cardEl?.querySelector?.("#v9DailyPoolControls") || getEl("v9DailyPoolControls") || null;
    let tableTarget = tableWrap?.querySelector?.("#v9DailyModelTableInner") || null;
    if (tableWrap && canMk && typeof tableWrap.appendChild === "function") {
      if (!controlsEl) { controlsEl = mkDiv("v9DailyPoolControls", "v9-bidir-controls-host"); tableWrap.appendChild(controlsEl); }
      if (!tableTarget) { tableTarget = mkDiv("v9DailyModelTableInner", "v9-daily-model-table-inner"); tableWrap.appendChild(tableTarget); }
    }
    return { cardEl, host, tableWrap, controlsEl, tableTarget: tableTarget || tableWrap };
  }

  function renderControlsBar(controlsEl) {
    const BP = V9.BidirectionalPlot; if (!controlsEl || !BP?.renderControlBar) return;
    const redraw = () => { if (lastBundle) renderDailyPoolCostChart(lastBundle, lastOpts || {}); };
    BP.renderControlBar(controlsEl, { ...uiState, soloKey: effectiveSoloKey(lastParsed?.models), isBilling: true }, {
      onMode: (val) => { uiState.mode = val === "combined" ? "combined" : "by_model"; redraw(); },
      onShowAvg: (val) => { uiState.showAvg = Boolean(val); redraw(); },
      onHideDeprecated: (val) => {
        uiState.hideDeprecated = Boolean(val);
        if (uiState.hideDeprecated && uiState.soloKey && (lastParsed?.models || []).some((m) => m.key === uiState.soloKey && m.is_deprecated)) uiState.soloKey = "";
        redraw();
      },
      onValuationMode: (val) => { uiState.valuationMode = val; redraw(); },
    });
  }

  function disposeInstance() { if (poolRo) { poolRo.disconnect(); poolRo = null; } poolRoHost = null; if (poolChart?.isDisposed && !poolChart.isDisposed()) poolChart.dispose(); poolChart = null; }
  function dispose() { disposeInstance(); lastBundle = null; lastOpts = null; lastParsed = null; lastOpt = null; lastWidthPx = 0; lastEffRes = ""; lastSubDayAvail = undefined; }
  function attachResizeObserver(host) {
    if (!host || typeof root.ResizeObserver !== "function" || (poolRo && poolRoHost === host)) return;
    if (poolRo) { poolRo.disconnect(); poolRo = null; poolRoHost = null; }
    poolRoHost = host; poolRo = new root.ResizeObserver(() => resize()); poolRo.observe(host);
  }

  function renderFallbackSummary(host, parsed) {
    const parts = (parsed.models || []).slice(0, 5).map((m) => `${m.legName} ${fmtTok(m.totalTokens)} tok / ${m.totalSteps} steps (${fmtUsd2(m.total)})`);
    const aria = `${parsed.cadenceLabel} workload and cost total ${fmtTok(parsed.totals.tokens)} tokens, ${parsed.totals.steps} steps, ${fmtUsd2(parsed.totals.all)}`;
    host.innerHTML = `<div class="v9-warmup-box v9-pool-chart-fallback" role="img" aria-label="${esc(aria)}" style="flex-direction:column;gap:0.38rem;font-variant-numeric:tabular-nums"><strong style="color:var(--text-primary)">${esc(parsed.cadenceLabel)} Workload &amp; Cost \u00b7 ${esc(fmtTok(parsed.totals.tokens))} tok / ${esc(String(parsed.totals.steps))} steps \u00b7 ${esc(fmtUsd2(parsed.totals.all))}</strong><span>${esc(parts.join(" \u00b7 "))} (${parsed.dates.length} ${slotUnit(parsed.stepHours)})</span></div>`;
  }

  function renderDailyPoolCostChart(bundle, opts = {}) {
    lastBundle = bundle; lastOpts = opts;
    const { cardEl, host, controlsEl, tableTarget } = ensureCardDom(opts);
    const cw = host ? num(host.clientWidth, 0) : 0, widthPx = cw > 0 ? cw : num(opts.widthPx, 0);
    const ch = host ? num(host.clientHeight, 0) : 0, heightPx = num(opts.heightPx, 0) > 0 ? num(opts.heightPx, 0) : ch;
    const parsed = resolveModelSeries(bundle, widthPx); lastParsed = parsed;
    syncCardMeta(parsed, cardEl, bundle); renderControlsBar(controlsEl); renderModelTable(tableTarget, bundle, parsed);
    if (!host) return null;
    const opt = buildDailyModelCostOption(bundle, { ...opts, widthPx, heightPx }, parsed); lastOpt = opt;
    if (!opt) { disposeInstance(); host.innerHTML = '<div class="v9-warmup-box">No workload or cost activity in this window.</div>'; return null; }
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
    let host = lastOpts?.hostEl; if (!host || host.isConnected === false) host = getEl("v9DailyPoolCostChart");
    if (!host || host.isConnected === false) return;
    const w = num(host.clientWidth, 0), h = num(host.clientHeight, 0); if (!(w > 0 && h > 0)) return;
    if (poolChart && !poolChart.isDisposed?.() && poolChart.getDom?.() === host) {
      const PG = V9.PeriodGrid, curEffRes = lastBundle && PG?.binSeries ? resolveEffRes(PG, lastBundle, resolvePlotW(PG, w), lastSubDayAvail) : "";
      if (lastBundle && (lastWidthPx <= 0 || (w <= 480) !== (lastWidthPx <= 480) || (curEffRes && curEffRes !== lastEffRes))) {
        const parsed = resolveModelSeries(lastBundle, w), opt = buildDailyModelCostOption(lastBundle, { ...(lastOpts || {}), widthPx: w, heightPx: h }, parsed);
        if (opt) try { lastParsed = parsed; lastOpt = opt; poolChart.setOption(opt, true); lastEffRes = parsed.effRes || curEffRes || ""; lastSubDayAvail = parsed.subDayAvail; } catch (_e) {}
      } else if (lastOpt && V9.BidirectionalPlot?.syncBidirectionalGutters) {
        try {
          if (lastOpt._bidirMeta) { lastOpt._bidirMeta.chartWidthPx = w; lastOpt._bidirMeta.heightPx = h; }
          V9.BidirectionalPlot.syncBidirectionalGutters(lastOpt, w); poolChart.setOption({ grid: lastOpt.grid, graphic: lastOpt.graphic }, false);
        } catch (_e) {}
      }
      lastWidthPx = w;
      try { poolChart.resize({ width: w, height: h }); } catch (_e) {}
    } else if (lastBundle) { try { renderDailyPoolCostChart(lastBundle, { ...(lastOpts || {}), hostEl: host }); } catch (_e) {} }
  }

  if (typeof root.addEventListener === "function" && V9._v9DailyPoolThemeWin !== root) {
    V9._v9DailyPoolThemeWin = root;
    const hasDom = () => Boolean(getEl("v9DailyPoolCostChart") || getEl("v9BillingDailyPoolCard") || getEl("v9DailyPoolHost"));
    const redraw = () => { if (lastBundle && (lastOpts?.hostEl || hasDom())) renderDailyPoolCostChart(lastBundle, lastOpts || {}); };
    ["v9-theme-changed", "v9-palette-changed"].forEach((ev) => root.addEventListener(ev, () => { if (lastBundle && hasDom()) renderDailyPoolCostChart(lastBundle, lastOpts || {}); }));
    let densityPending = false;
    const runDensity = () => { const cv = V9.state?.cockpitView; if (lastBundle && (!cv || cv === "billing" || cv === "analytics") && (lastOpts?.hostEl || hasDom())) redraw(); else resize(); };
    root.addEventListener("v9-density-changed", () => {
      const raf = typeof root.requestAnimationFrame === "function" ? root.requestAnimationFrame.bind(root) : (typeof requestAnimationFrame === "function" ? requestAnimationFrame : null);
      if (!raf) { runDensity(); return; }
      if (densityPending) return;
      densityPending = true; let ran = false;
      try { raf(() => { ran = true; densityPending = false; runDensity(); }); } catch (_e) { densityPending = false; }
      if (ran) densityPending = false;
    });
  }

  V9.BillingPoolChart = { buildDailyModelCostOption, buildModelTableRows, renderDailyPoolCostChart, resize, dispose };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
