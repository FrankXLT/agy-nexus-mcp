/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Linear 00h-23h Dual Zero-Gap Bidirectional Cadence Horizon Chart */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const DAYPART_DEFS = [
    { id: "overnight", label: "Overnight", range: "00\u201305h", hours: [0, 5] },
    { id: "morning", label: "Morning", range: "06\u201311h", hours: [6, 11] },
    { id: "afternoon", label: "Afternoon", range: "12\u201317h", hours: [12, 17] },
    { id: "evening", label: "Evening", range: "18\u201323h", hours: [18, 23] },
  ];
  const DAYPART_IDS = new Set(DAYPART_DEFS.map((d) => d.id));
  const DP_COLS = [
    ["order", "Daypart", "", "asc"], ["tok_per_step", "Tok / Step", "v9-tps-col-bar v9-col-tps", "desc"],
    ["avg_tok_hr", "Avg Tok/hr", "v9-num", "desc"], ["avg_stp_hr", "Avg Steps/hr", "v9-num", "desc"],
    ["delta_7d", "7d Avg \u0394", "v9-num v9-col-prog-740", "desc"], ["last_5h", "Last 5h", "v9-num v9-col-prog-740", "desc"],
    ["peak_hr", "Peak Hr", "v9-num v9-col-prog-1024", "asc"], ["top_model", "Top Model", "v9-col-prog-1024", "asc"],
    ["auto_pct", "Automated %", "v9-num v9-dp-auto-col", "desc"],
  ].map(([key, label, cls, defaultDir]) => ({ key, label, cls, defaultDir }));
  const hostSortState = new WeakMap();
  const PALETTE = ["#2563eb", "#0891b2", "#0d9488", "#d97706", "#be123c", "#4f46e5", "#65a30d", "#ea580c"];
  const CONCRETE_COL_RE = /^(#[0-9a-fA-F]{3,8}|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const EMPTY_MSG = "Hourly breakdown unavailable for this view";

  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const safeCol = (c, fb = "#2563eb") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);
  const safeCanvasCol = (c, fb) => (typeof c === "string" && CONCRETE_COL_RE.test(c.trim()) ? c.trim() : fb);
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));
  const escHtml = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
  const isDomDark = () => String((typeof document !== "undefined" && (document?.documentElement?.dataset?.theme || document?.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const clearEl = (el) => { while (el && el.firstChild) el.removeChild(el.firstChild); };
  const fmtHour = (h) => `${String(Math.max(0, Math.min(23, Math.round(h)))).padStart(2, "0")}h`;
  const numOrNull = (v) => (typeof v === "number" ? (Number.isFinite(v) ? v : null) : (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null));
  const numOr0 = (v) => { const n = numOrNull(v); return n != null && n > 0 ? n : 0; };
  const getDaypartForHour = (h) => DAYPART_DEFS.find((d) => h >= d.hours[0] && h <= d.hours[1]) || DAYPART_DEFS[0];
  const makeEl = (tag, cls, text) => { const el = document.createElement(tag); if (cls) el.className = cls; if (text != null) el.textContent = text; return el; };
  const normalizeMode = (m) => (m === "model" ? "model" : (m === "combined" ? "combined" : "rhythm"));
  const getCR = () => V9.CadenceRhythm || null;
  const resolveBundle = (h, optB) => (optB !== undefined ? optB : (V9.state?.bundle?.hourly_horizons === h ? V9.state.bundle : null));
  const safeArr24 = (arr) => Array.from({ length: 24 }, (_, i) => (Array.isArray(arr) ? numOrNull(arr[i]) : null));
  function sumSlice(arr24, lo, hi) {
    let seen = false, sum = 0;
    for (let h = lo; h <= hi; h += 1) { const n = numOrNull(arr24[h]); if (n != null) { seen = true; if (n > 0) sum += n; } }
    return seen ? sum : null;
  }
  function applyDemoHorizons(horizons, bundle) {
    const demo = V9.DemoCadence;
    if (!horizons || typeof horizons !== "object" || horizons.has_automated || bundle?.quota_and_pools?.live_quota?.source !== "demo_showcase" || typeof demo?.applyIfDemo !== "function") return horizons;
    const out = demo.applyIfDemo(horizons, bundle);
    return out && typeof out === "object" ? out : horizons;
  }
  function getModeData(horizons, bundle) {
    const CR = getCR();
    if (CR?.resolveModeData) return CR.resolveModeData(horizons, bundle);
    const eff = applyDemoHorizons(horizons, bundle);
    return { hasAutomated: false, automatedPct: 0, manualTok: safeArr24(eff?.totals?.tokens?.span_avg).map(numOr0), autoTok: new Array(24).fill(0), manualStp: safeArr24(eff?.totals?.steps?.span_avg).map(numOr0), autoStp: new Array(24).fill(0), isDemoMixed: false };
  }
  const getResetPin = (horizons, bundle) => (horizons && typeof horizons === "object" && horizons.is_live === true ? (getCR()?.resolveNextResetPin?.(horizons, bundle) || null) : null);

  function resolveTheme(darkOpt) {
    const domDark = isDomDark(), isDark = typeof darkOpt === "boolean" ? darkOpt : domDark, useCss = typeof darkOpt !== "boolean" || darkOpt === domDark;
    const tok = (k, d, l) => (useCss ? safeCol(readCss(k, isDark ? d : l), isDark ? d : l) : (isDark ? d : l));
    const cTok = (k, d, l) => (useCss ? safeCanvasCol(readCss(k, isDark ? d : l), isDark ? d : l) : (isDark ? d : l));
    return {
      isDark, text: tok("--text-primary", "#f1f5f9", "#0f172a"), muted: tok("--text-secondary", "#94a3b8", "#475569"),
      surface: tok("--bg-surface", "#131722", "#ffffff"), border: tok("--border-subtle", "rgba(148,163,184,0.22)", "rgba(15,23,42,0.12)"),
      borderStrong: tok("--border-strong", "rgba(148,163,184,0.42)", "rgba(15,23,42,0.28)"),
      accent: tok("--accent-primary", "#60a5fa", "#2563eb"), accentAlt: tok("--accent-secondary", "#38bdf8", "#0284c7"),
      manual: cTok("--v9-cadence-manual", "#60a5fa", "#2563eb"), auto: cTok("--v9-cadence-auto", "#2dd4bf", "#0f766e"),
      resetLine: cTok("--v9-cadence-reset", "#fbbf24", "#92400e"), tooltipBg: tok("--bg-elevated", "#181d2b", "#ffffff"),
      avg7d: tok("--text-primary", "#e2e8f0", "#334155"), beacon: isDark ? "#7c3aed" : "#6d28d9", nowLine: isDark ? "#38bdf8" : "#0284c7",
      bandFill: isDark ? "rgba(148,163,184,0.20)" : "rgba(71,85,105,0.16)", bandBorder: isDark ? "rgba(203,213,225,0.52)" : "rgba(71,85,105,0.40)",
      zoneAlt: isDark ? "rgba(148,163,184,0.065)" : "rgba(15,23,42,0.032)", zoneFocus: isDark ? "rgba(96,165,250,0.13)" : "rgba(37,99,235,0.085)",
      fontSans: useCss ? readCss("--font-sans", "Inter, system-ui, sans-serif") : "Inter, system-ui, sans-serif",
      fontMono: useCss ? readCss("--font-mono", "ui-monospace, monospace") : "ui-monospace, monospace",
    };
  }
  function fmtCompact(v) {
    const n = numOrNull(v); if (n == null) return "\u2014";
    const abs = Math.abs(n); if (abs === 0) return "0";
    if (abs >= 1e9) return `${(n / 1e9).toFixed(1).replace(/\.0$/, "")}B`;
    if (abs >= 1e6) return `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M`;
    if (abs >= 1e3) return `${(n / 1e3).toFixed(abs >= 1e4 ? 0 : 1).replace(/\.0$/, "")}k`;
    return abs < 10 && n % 1 !== 0 ? n.toFixed(1) : String(Math.round(n));
  }
  const fmtTipVal = (v) => { const n = numOrNull(v); return n == null ? "\u2014" : (Math.abs(n) >= 1e5 ? fmtCompact(n) : (Math.abs(n) >= 10 || n % 1 === 0 ? Math.round(n).toLocaleString("en-US") : n.toFixed(1))); };
  const fmtPctDelta = (pct) => { const n = numOrNull(pct); if (n == null) return "\u2014"; const r = Math.round(n); return `${r > 0 ? "+" : ""}${r}%`; };
  function niceMax(rawMax) {
    if (!Number.isFinite(rawMax) || rawMax <= 0) return 10;
    const scaled = Math.max(1, rawMax * 1.12), exp = Math.pow(10, Math.floor(Math.log10(scaled))), f = scaled / exp;
    return Math.max(1, (f <= 1 ? 1 : f <= 2 ? 2 : f <= 3 ? 3 : f <= 4 ? 4 : f <= 5 ? 5 : f <= 6 ? 6 : f <= 8 ? 8 : 10) * exp);
  }

  function resolveTopModel(byModel, lo, hi, colorMap, orderedKeys) {
    if (!byModel || typeof byModel !== "object" || !orderedKeys.length) return null;
    const cmap = colorMap && typeof colorMap === "object" ? colorMap : {};
    let bestKey = "", bestSum = 0;
    orderedKeys.forEach((mk) => {
      const arr = safeArr24(byModel[mk]?.tokens_span_avg); let sum = 0;
      for (let h = lo; h <= hi; h += 1) sum += numOr0(arr[h]);
      if (sum > bestSum) { bestSum = sum; bestKey = mk; }
    });
    if (!bestKey || bestSum <= 0) return null;
    const e = byModel[bestKey], rawLbl = typeof e.label === "string" && e.label ? e.label : bestKey, fb = PALETTE[Math.max(0, orderedKeys.indexOf(bestKey)) % PALETTE.length];
    return { key: bestKey, label: V9.UiShared?.normalizeModelLabel ? (V9.UiShared.normalizeModelLabel(rawLbl) || rawLbl) : rawLbl, color: safeCol(cmap[bestKey] || fb, fb) };
  }
  function resolveModels(byModel, mode, soloKey, colorMap) {
    if (mode !== "model" || !byModel || typeof byModel !== "object") return [];
    const cmap = colorMap && typeof colorMap === "object" ? colorMap : {}, keys = Object.keys(byModel).filter((k) => byModel[k] && typeof byModel[k] === "object");
    if (!keys.length) return [];
    const hasSolo = typeof soloKey === "string" && soloKey && Object.prototype.hasOwnProperty.call(byModel, soloKey);
    const isDep = (k) => Boolean(byModel[k].deprecated || byModel[k].is_deprecated || byModel[k].isDeprecated || byModel[k].is_sunset || byModel[k].is_retired);
    const sumTok = (k) => safeArr24(byModel[k].tokens_span_avg).reduce((acc, v) => acc + numOr0(v), 0);
    const chosen = hasSolo ? [soloKey] : keys.slice().sort((a, b) => (Number(isDep(a)) - Number(isDep(b))) || (sumTok(b) - sumTok(a)));
    return chosen.map((key, idx) => { const e = byModel[key], fb = PALETTE[idx % PALETTE.length]; return { key, label: typeof e.label === "string" && e.label ? e.label : key, color: safeCol(cmap[key] || fb, fb), tok: safeArr24(e.tokens_span_avg), stp: safeArr24(e.steps_span_avg) }; });
  }
  function resolveDayparts(horizons, colorMap, bundle) {
    const effBundle = resolveBundle(horizons, bundle), eff = applyDemoHorizons(horizons, effBundle), md = getModeData(eff, effBundle), byId = new Map();
    (Array.isArray(eff?.dayparts) ? eff.dayparts : []).forEach((d) => { if (d && typeof d.id === "string") byId.set(d.id, d); });
    const isLive = eff?.is_live === true, has7d = isLive && eff?.has_last_7d === true, has5h = isLive && eff?.has_last_5h === true;
    const nowRaw = isLive ? numOrNull(eff?.now_hour) : null, tok = eff?.totals?.tokens || {}, stp = eff?.totals?.steps || {};
    const tokSpan24 = safeArr24(tok.span_avg), stpSpan24 = safeArr24(stp.span_avg), tok7d24 = safeArr24(tok.last_7d_avg), stp7d24 = safeArr24(stp.last_7d_avg), tok5h24 = safeArr24(tok.last_5h), stp5h24 = safeArr24(stp.last_5h);
    const orderedKeys = resolveModels(eff?.by_model, "model", null, colorMap).map((m) => m.key);
    return DAYPART_DEFS.map((def, order) => {
      const r = byId.get(def.id) || {}, rLo = numOrNull(r.hours?.[0]), rHi = numOrNull(r.hours?.[1]);
      const okHrs = Array.isArray(r.hours) && r.hours.length === 2 && rLo != null && rHi != null && rLo >= 0 && rHi <= 23 && rLo <= rHi;
      const lo = okHrs ? Math.floor(rLo) : def.hours[0], hi = okHrs ? Math.floor(rHi) : def.hours[1], hoursCount = Math.max(1, hi - lo + 1);
      const tRaw = numOrNull(r.tokens_span_avg) ?? sumSlice(tokSpan24, lo, hi), sRaw = numOrNull(r.steps_span_avg) ?? sumSlice(stpSpan24, lo, hi);
      const tokSum = tRaw != null ? Math.max(0, tRaw) : null, stpSum = sRaw != null ? Math.max(0, sRaw) : null, dTps = numOrNull(r.tok_per_step);
      const tps = dTps != null && dTps > 0 ? dTps : (stpSum != null && stpSum > 0 && tokSum != null && tokSum > 0 ? tokSum / stpSum : 0);
      const t7 = has7d ? sumSlice(tok7d24, lo, hi) : null, s7 = has7d ? sumSlice(stp7d24, lo, hi) : null, t5 = has5h ? sumSlice(tok5h24, lo, hi) : null, s5 = has5h ? sumSlice(stp5h24, lo, hi) : null;
      const t7Val = t7 != null ? t7 : (has7d ? numOrNull(r.tokens_7d_avg) : null), isQuiet = has7d && t7Val === 0, rawDelta = has7d && !isQuiet ? numOrNull(r.tokens_7d_delta_pct) : null;
      const deltaPct = isQuiet || !has7d ? null : (rawDelta != null ? rawDelta : (tokSum != null && tokSum > 0 && t7Val != null ? ((t7Val - tokSum) / tokSum) * 100 : null));
      const tok5Pos = has5h && t5 != null && t5 > 0 ? t5 : 0, stp5Pos = has5h && s5 != null && s5 > 0 ? s5 : 0;
      const dAuto = numOrNull(r.automated_pct ?? r.automatedPct ?? r.auto_pct ?? r.autoPct), mT = sumSlice(md.manualTok, lo, hi) || 0, aT = sumSlice(md.autoTok, lo, hi) || 0, mS = sumSlice(md.manualStp, lo, hi) || 0, aS = sumSlice(md.autoStp, lo, hi) || 0;
      const slicePct = mT + aT > 0 ? (aT / (mT + aT)) * 100 : (mS + aS > 0 ? (aS / (mS + aS)) * 100 : 0);
      const automated_pct = md.hasAutomated ? Math.round(Math.max(0, Math.min(100, dAuto != null ? dAuto : slicePct)) * 10) / 10 : 0;
      let peakHr = null, peakVal = 0;
      for (let h = lo; h <= hi; h += 1) { const v = numOr0(tokSpan24[h]); if (v > peakVal) { peakVal = v; peakHr = h; } }
      return {
        id: def.id, order, label: typeof r.label === "string" && r.label ? r.label : def.label, range: def.range, hours: [lo, hi],
        isNow: isLive && nowRaw != null && nowRaw >= lo && nowRaw <= hi, tokens_span_avg: tokSum, steps_span_avg: stpSum,
        avg_tok_hr: tokSum != null ? tokSum / hoursCount : null, avg_stp_hr: stpSum != null ? stpSum / hoursCount : null, tokens: tokSum, steps: stpSum, tok_per_step: tps,
        last_7d: has7d && s7 != null && s7 > 0 && t7 != null && t7 > 0 ? { live: true, tokens: t7, steps: s7 } : { live: false },
        last_5h: has5h && s5 != null && s5 > 0 && t5 != null && t5 > 0 ? { live: true, tokens: t5, steps: s5 } : { live: false },
        isQuiet, deltaPct, tok5Pos, stp5Pos, has5hActivity: has5h && (tok5Pos > 0 || stp5Pos > 0), peakHr, automated_pct, topModel: resolveTopModel(eff?.by_model, lo, hi, colorMap, orderedKeys),
      };
    });
  }

  const isValidHorizons = (h) => Boolean(h && typeof h === "object" && h.totals && typeof h.totals === "object" && !(Array.isArray(h.hours) && h.hours.length === 0) && (Array.isArray(h.totals.tokens?.span_avg) || Array.isArray(h.totals.steps?.span_avg)));
  const buildEmptyOption = (theme) => ({ independentYSpan: true, yUnit: "cadence_bidirectional", animation: false, grid: [], xAxis: [], yAxis: [], series: [], graphic: [{ type: "text", left: "center", top: "middle", silent: true, style: { text: EMPTY_MSG, fill: theme.muted, fontSize: sfs(12), fontFamily: theme.fontSans } }] });
  function buildContext(eff, opts, bundle) {
    const o = opts || {}, theme = resolveTheme(o.dark), mode = normalizeMode(o.mode), isLive = eff.is_live === true, nowRaw = isLive ? numOrNull(eff.now_hour) : null;
    const widthPx = Number.isFinite(Number(o.chartWidthPx)) && Number(o.chartWidthPx) > 0 ? Number(o.chartWidthPx) : 800;
    const focusDp = typeof o.focusDaypart === "string" && DAYPART_IDS.has(o.focusDaypart) ? o.focusDaypart : null, tok = eff.totals.tokens || {}, stp = eff.totals.steps || {};
    return {
      CR: getCR(), theme, rhythmTheme: { isDark: theme.isDark, surface: theme.surface, muted: theme.muted, fontSans: theme.fontSans },
      widthPx, isNarrow: widthPx < 480, isMid: widthPx >= 480 && widthPx < 960, mode, modeData: getModeData(eff, bundle), resetPin: getResetPin(eff, bundle),
      showBands: Boolean(o.showBands), focusDp, focusDef: focusDp ? DAYPART_DEFS.find((d) => d.id === focusDp) : null,
      isLive, show7d: isLive && eff.has_last_7d === true, show5h: isLive && eff.has_last_5h === true, nowHour: nowRaw != null ? Math.max(0, Math.min(23, Math.round(nowRaw))) : null,
      activeByHour: safeArr24(eff.active_days_by_hour).map((v) => (v != null && v >= 0 ? Math.floor(v) : 0)), hours: Array.from({ length: 24 }, (_, i) => fmtHour(i)),
      modelEntries: resolveModels(eff.by_model, mode, o.soloKey, o.modelColorMap),
      tokSpan: safeArr24(tok.span_avg), stpSpan: safeArr24(stp.span_avg), tok7d: safeArr24(tok.last_7d_avg), stp7d: safeArr24(stp.last_7d_avg),
      tok5h: safeArr24(tok.last_5h), stp5h: safeArr24(stp.last_5h), tokP25: safeArr24(tok.p25), tokP75: safeArr24(tok.p75), stpP25: safeArr24(stp.p25), stpP75: safeArr24(stp.p75),
    };
  }
  function buildZoneSeries(ctx, gridIdx, showLabels) {
    // Hidden value xAxis (0..24) aligns markArea strictly to slot edges without OrdinalScale rounding.
    const data = DAYPART_DEFS.map((dp, idx) => {
      const isFocus = ctx.focusDp === dp.id, color = isFocus ? ctx.theme.zoneFocus : (idx % 2 === 0 ? ctx.theme.zoneAlt : "rgba(0,0,0,0)");
      const label = showLabels ? { show: true, position: "insideTop", distance: 5, color: isFocus ? ctx.theme.accent : ctx.theme.muted, fontSize: sfs(11), fontWeight: isFocus ? 600 : 400, fontFamily: ctx.theme.fontSans, opacity: isFocus ? 0.95 : 0.72 } : { show: false };
      return [{ name: showLabels ? dp.label : "", xAxis: dp.hours[0], itemStyle: { color }, label }, { xAxis: dp.hours[1] + 1 }];
    });
    return { name: gridIdx === 0 ? "Dayparts Upper" : "Dayparts Lower", type: "line", xAxisIndex: gridIdx + 2, yAxisIndex: gridIdx, silent: true, animation: false, symbol: "none", data: [], tooltip: { show: false }, markArea: { silent: true, data }, z: 0 };
  }
  function buildCursorMarkLine(ctx, showLabel) {
    const data = [], hasNow = ctx.isLive && ctx.nowHour != null;
    if (hasNow) data.push({ name: "Now", xAxis: ctx.nowHour });
    const rLines = ctx.resetPin && ctx.CR?.buildResetMarkLines ? ctx.CR.buildResetMarkLines(ctx.resetPin, ctx.nowHour, ctx.rhythmTheme) : [];
    rLines.forEach((it) => data.push(showLabel ? it : { name: it.name, xAxis: it.xAxis, lineStyle: it.lineStyle, label: { show: false } }));
    if (!data.length) return undefined;
    const nh = hasNow ? ctx.nowHour : 12, align = nh <= 1 ? "left" : (nh >= 22 ? "right" : "center");
    const label = showLabel && hasNow ? { show: true, formatter: "Now", position: "end", distance: nh <= 2 ? 4 : 10, align, verticalAlign: "bottom", backgroundColor: ctx.theme.surface, padding: [1, 3], borderRadius: 2, color: ctx.theme.nowLine, fontSize: sfs(11), fontWeight: 600, fontFamily: ctx.theme.fontSans } : { show: false };
    return { symbol: ["none", "none"], silent: true, animation: false, lineStyle: { color: ctx.theme.nowLine, width: 1.5, type: "dashed" }, label, data };
  }
  function buildResetArea(ctx) {
    const ra = ctx.resetPin && ctx.CR?.buildResetMarkArea ? ctx.CR.buildResetMarkArea(ctx.resetPin, ctx.nowHour, ctx.rhythmTheme) : [];
    return Array.isArray(ra) && ra.length >= 2 ? { silent: true, animation: false, label: { show: false }, data: [ra] } : undefined;
  }
  function buildBandSeries(ctx, p25, p75, axisIdx, name) {
    const pts = [];
    for (let h = 0; h < 24; h += 1) if (ctx.activeByHour[h] >= 4 && p25[h] != null && p75[h] != null) pts.push([h, Math.min(p25[h], p75[h]), Math.max(p25[h], p75[h])]);
    return {
      name, type: "custom", xAxisIndex: axisIdx, yAxisIndex: axisIdx, silent: true, z: 4, tooltip: { show: false }, encode: { x: 0, y: [1, 2] }, data: pts,
      renderItem(_params, api) {
        const h = api.value(0), lo = api.value(1), hi = api.value(2); if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
        const pLo = api.coord([h, lo]), pHi = api.coord([h, hi]), top = Math.min(pLo[1], pHi[1]), height = Math.max(1.5, Math.max(pLo[1], pHi[1]) - top);
        const bw = Math.max(4, Math.min(18, Math.abs(api.size([1, 0])[0] || 12) * 0.54)), x = pLo[0] - bw / 2;
        return { type: "group", children: [
          { type: "rect", shape: { x, y: top, width: bw, height }, style: { fill: ctx.theme.bandFill } },
          { type: "line", shape: { x1: x, y1: top, x2: x + bw, y2: top }, style: { stroke: ctx.theme.bandBorder, lineWidth: 1 } },
          { type: "line", shape: { x1: x, y1: top + height, x2: x + bw, y2: top + height }, style: { stroke: ctx.theme.bandBorder, lineWidth: 1 } },
        ] };
      },
    };
  }
  const build5hPoints = (vals) => (Array.isArray(vals) ? vals : []).map((v) => { const n = numOrNull(v); return n != null && n > 0 ? n : null; });
  function computeMaxima(ctx) {
    let maxTok = 0, maxStp = 0, md = ctx.modeData;
    for (let h = 0; h < 24; h += 1) {
      const sTok = ctx.mode === "rhythm" ? (md.hasAutomated ? numOr0(md.manualTok[h]) + numOr0(md.autoTok[h]) : Math.max(numOr0(md.manualTok[h]), numOr0(ctx.tokSpan[h]))) : (ctx.modelEntries.length ? ctx.modelEntries.reduce((a, m) => a + numOr0(m.tok[h]), 0) : numOr0(ctx.tokSpan[h]));
      const sStp = ctx.mode === "rhythm" ? (md.hasAutomated ? numOr0(md.manualStp[h]) + numOr0(md.autoStp[h]) : Math.max(numOr0(md.manualStp[h]), numOr0(ctx.stpSpan[h]))) : (ctx.modelEntries.length ? ctx.modelEntries.reduce((a, m) => a + numOr0(m.stp[h]), 0) : numOr0(ctx.stpSpan[h]));
      const bOk = ctx.showBands && ctx.activeByHour[h] >= 4;
      maxTok = Math.max(maxTok, sTok, ctx.show7d ? numOr0(ctx.tok7d[h]) : 0, ctx.show5h ? numOr0(ctx.tok5h[h]) : 0, bOk ? Math.max(numOr0(ctx.tokP25[h]), numOr0(ctx.tokP75[h])) : 0);
      maxStp = Math.max(maxStp, sStp, ctx.show7d ? numOr0(ctx.stp7d[h]) : 0, ctx.show5h ? numOr0(ctx.stp5h[h]) : 0, bOk ? Math.max(numOr0(ctx.stpP25[h]), numOr0(ctx.stpP75[h])) : 0);
    }
    return { maxTok: niceMax(maxTok), maxStp: niceMax(maxStp) };
  }
  function buildBarSeries(ctx) {
    const out = [buildZoneSeries(ctx, 0, !ctx.isNarrow), buildZoneSeries(ctx, 1, false)];
    const markLineTop = buildCursorMarkLine(ctx, true), markLineBottom = buildCursorMarkLine(ctx, false), area = buildResetArea(ctx);
    const barAttach = (isTop, attach) => (attach ? { ...(isTop ? (markLineTop ? { markLine: markLineTop } : {}) : (markLineBottom ? { markLine: markLineBottom } : {})), ...(area ? { markArea: area } : {}) } : {});
    if (ctx.mode === "rhythm" && ctx.CR?.buildRhythmSeries) {
      const barOpts = { barMaxWidth: 26, stackTok: "cad_tok", stackStp: "cad_stp", ...(markLineTop ? { markLineTop } : {}), ...(markLineBottom ? { markLineBottom } : {}), ...(area ? { markAreaTop: area, markAreaBottom: area } : {}) };
      // yAxis[1] keeps inverse:true for zero-gap mirroring; normalize CR's signed Step magnitudes back to >= 0.
      ctx.CR.buildRhythmSeries({ modeData: ctx.modeData, focusDaypart: ctx.focusDp, theme: ctx.rhythmTheme, barOpts }).forEach((s) => {
        out.push(s.yAxisIndex !== 1 ? s : { ...s, data: (s.data || []).map((pt) => (pt && typeof pt === "object" ? { ...pt, value: Math.abs(numOrNull(pt.value) || 0) } : Math.abs(numOrNull(pt) || 0))) });
      });
      return out;
    }
    const items = ctx.modelEntries.length ? ctx.modelEntries : [{ key: "combined", label: ctx.mode === "rhythm" ? "Manual / Interactive" : "Combined", color: ctx.mode === "rhythm" ? ctx.theme.manual : ctx.theme.accent, tok: ctx.tokSpan, stp: ctx.stpSpan }];
    const single = items.length === 1, barPt = (v, h, op) => ({ value: numOr0(v), itemStyle: { opacity: ctx.focusDef && (h < ctx.focusDef.hours[0] || h > ctx.focusDef.hours[1]) ? 0.28 : op } });
    items.forEach((m, idx) => {
      out.push({ name: `${m.label} \u00b7 Tokens`, type: "bar", stack: "cad_tok", xAxisIndex: 0, yAxisIndex: 0, barMaxWidth: 26, z: 2, itemStyle: { color: m.color, opacity: 0.9, borderRadius: single ? [2, 2, 0, 0] : [0, 0, 0, 0] }, data: m.tok.map((v, h) => barPt(v, h, 0.9)), ...barAttach(true, idx === 0) });
      out.push({ name: `${m.label} \u00b7 Steps`, type: "bar", stack: "cad_stp", xAxisIndex: 1, yAxisIndex: 1, barMaxWidth: 26, z: 2, itemStyle: { color: single ? (ctx.mode === "rhythm" ? ctx.theme.manual : ctx.theme.accentAlt) : m.color, opacity: 0.65, borderRadius: single ? [0, 0, 2, 2] : [0, 0, 0, 0] }, data: m.stp.map((v, h) => barPt(v, h, 0.65)), ...barAttach(false, idx === 0) });
    });
    return out;
  }
  function buildOverlaySeries(ctx) {
    const out = [];
    if (ctx.showBands) { out.push(buildBandSeries(ctx, ctx.tokP25, ctx.tokP75, 0, "Tokens P25\u2013P75")); out.push(buildBandSeries(ctx, ctx.stpP25, ctx.stpP75, 1, "Steps P25\u2013P75")); }
    if (ctx.show7d) {
      const lineStyle = { type: "dashed", width: 1.8, color: ctx.theme.avg7d }, emphasis = { scale: false, itemStyle: { opacity: 0 } };
      out.push({ name: "Tokens 7d Avg", type: "line", xAxisIndex: 0, yAxisIndex: 0, symbol: "circle", symbolSize: 4, showSymbol: false, lineStyle, emphasis, itemStyle: { color: ctx.theme.avg7d }, data: ctx.tok7d, z: 5 });
      out.push({ name: "Steps 7d Avg", type: "line", xAxisIndex: 1, yAxisIndex: 1, symbol: "circle", symbolSize: 4, showSymbol: false, lineStyle, emphasis, itemStyle: { color: ctx.theme.avg7d }, data: ctx.stp7d, z: 5 });
    }
    if (ctx.show5h) {
      const itemStyle = { color: ctx.theme.beacon, borderColor: ctx.theme.surface, borderWidth: 1.5, opacity: 1 }, sym = ctx.isNarrow ? 6 : 8;
      out.push({ name: "Tokens Last 5h", type: "scatter", xAxisIndex: 0, yAxisIndex: 0, symbolSize: sym, itemStyle, data: build5hPoints(ctx.tok5h), z: 7 });
      out.push({ name: "Steps Last 5h", type: "scatter", xAxisIndex: 1, yAxisIndex: 1, symbolSize: sym, itemStyle, data: build5hPoints(ctx.stp5h), z: 7 });
    }
    return out;
  }

  function tipRow(label, val, color) {
    const dot = color ? `<span style="display:inline-block;width:6px;height:6px;border-radius:999px;background:${safeCol(color)};margin-right:5px;vertical-align:middle"></span>` : "";
    return `<div style="display:flex;justify-content:space-between;gap:12px;line-height:1.45"><span>${dot}${escHtml(label)}</span><span style="font-variant-numeric:tabular-nums;font-weight:500">${escHtml(val)}</span></div>`;
  }
  function buildTooltipFormatter(ctx) {
    const block = (title, titleCol, spanLbl, spanVal, spanCol, manArr, autoArr, a7, a5, p25, p75, h, okBand, isMix) => {
      const lines = [`<div style="font-weight:600;color:${safeCol(titleCol)};margin-top:3px">${escHtml(title)}</div>`];
      if (isMix) { lines.push(tipRow("Manual / Interactive", fmtTipVal(manArr[h]), ctx.theme.manual)); lines.push(tipRow("Automated", fmtTipVal(autoArr[h]), ctx.theme.auto)); lines.push(tipRow("Total", fmtTipVal(numOr0(manArr[h]) + numOr0(autoArr[h])), null)); }
      else lines.push(tipRow(spanLbl, fmtTipVal(spanVal), spanCol));
      const v5 = numOrNull(a5[h]);
      if (ctx.show7d) lines.push(tipRow("7d Avg", fmtTipVal(a7[h]), ctx.theme.avg7d));
      if (ctx.show5h && v5 != null && v5 > 0) lines.push(tipRow("Last 5h", fmtTipVal(v5), ctx.theme.beacon));
      lines.push(tipRow("P25\u2013P75", okBand && p25[h] != null && p75[h] != null ? `${fmtTipVal(p25[h])}\u2013${fmtTipVal(p75[h])}` : "n<4", null));
      return lines.join("");
    };
    return (params) => {
      const hRaw = (Array.isArray(params) ? params[0] : params)?.dataIndex, h = Number.isInteger(hRaw) ? Math.max(0, Math.min(23, hRaw)) : 0;
      const nDays = ctx.activeByHour[h] || 0, isMix = ctx.mode === "rhythm" && ctx.modeData.hasAutomated, solo = ctx.modelEntries.length === 1 && ctx.mode === "model" ? ctx.modelEntries[0] : null;
      const tokAvg = isMix ? numOr0(ctx.modeData.manualTok[h]) + numOr0(ctx.modeData.autoTok[h]) : (solo ? solo.tok[h] : ctx.tokSpan[h]);
      const stpAvg = isMix ? numOr0(ctx.modeData.manualStp[h]) + numOr0(ctx.modeData.autoStp[h]) : (solo ? solo.stp[h] : ctx.stpSpan[h]);
      const tps = numOr0(stpAvg) > 0 ? fmtTipVal(numOr0(tokAvg) / numOr0(stpAvg)) : "\u2014", sep = safeCol(ctx.theme.border);
      const resetNote = ctx.resetPin ? ([ctx.resetPin.clockLabel, ctx.resetPin.tomorrowNote].filter(Boolean).join(" ") || "Scheduled") : "";
      const spanLbl = solo ? solo.label : (ctx.mode === "rhythm" ? "Manual / Interactive" : "Span Avg"), spanCol = solo ? solo.color : (ctx.mode === "rhythm" ? ctx.theme.manual : ctx.theme.accent);
      const hdr = `<div style="font-weight:600;margin-bottom:3px;border-bottom:1px solid ${sep};padding-bottom:3px">${escHtml(fmtHour(h))} \u00b7 ${escHtml(getDaypartForHour(h).label)}${ctx.isLive && ctx.nowHour === h ? " \u00b7 Now" : ""}</div>`;
      const pinRow = ctx.resetPin ? tipRow("5h Reset", ctx.resetPin.resetHour === h ? `${resetNote} (this hr)` : resetNote, ctx.theme.resetLine) : "";
      const ftr = `<div style="margin-top:4px;padding-top:3px;border-top:1px solid ${sep};color:${safeCol(ctx.theme.muted)};display:flex;justify-content:space-between;gap:12px"><span>Tok / Step: ${escHtml(tps)}</span><span>active_days: ${escHtml(nDays)}</span></div>`;
      return `<div style="font-family:${escHtml(ctx.theme.fontSans)};font-size:${sfs(11)}px;min-width:184px">${hdr}${block("\u2191 Tokens/hr", spanCol, spanLbl, tokAvg, spanCol, ctx.modeData.manualTok, ctx.modeData.autoTok, ctx.tok7d, ctx.tok5h, ctx.tokP25, ctx.tokP75, h, nDays >= 4, isMix)}${block("\u2193 Steps/hr", ctx.theme.muted, spanLbl, stpAvg, solo ? solo.color : (ctx.mode === "rhythm" ? ctx.theme.manual : ctx.theme.accentAlt), ctx.modeData.manualStp, ctx.modeData.autoStp, ctx.stp7d, ctx.stp5h, ctx.stpP25, ctx.stpP75, h, nDays >= 4, isMix)}${pinRow}${ftr}</div>`;
    };
  }

  function buildOption(horizons, opts) {
    if (!isValidHorizons(horizons)) return buildEmptyOption(resolveTheme(opts?.dark));
    const bundle = resolveBundle(horizons, opts?.bundle), eff = applyDemoHorizons(horizons, bundle);
    const ctx = buildContext(eff, opts, bundle), { maxTok: tokMax, maxStp: stpMax } = computeMaxima(ctx);
    const gutterLeft = ctx.isNarrow ? 44 : 56, gutterRight = ctx.isNarrow ? 12 : 18;
    const tickFn = (i) => (ctx.isNarrow ? i % 6 === 0 : (ctx.isMid ? i % 3 === 0 : i % 2 === 0));
    const splitLine = { show: true, lineStyle: { color: ctx.theme.border, type: "dashed", width: 1 } };
    const nameStyle = { align: "left", color: ctx.theme.muted, fontSize: sfs(11), fontWeight: 600, fontFamily: ctx.theme.fontSans, padding: [0, 0, 0, -gutterLeft + 6] };
    const tokNameGap = (ctx.isLive && ctx.nowHour != null && ctx.nowHour <= 2) || (ctx.resetPin != null && ctx.resetPin.resetHour <= 2) ? 20 : 8;
    return {
      independentYSpan: true, yUnit: "cadence_bidirectional", animation: true, animationDuration: 220,
      axisPointer: { link: [{ xAxisIndex: "all" }], lineStyle: { color: ctx.theme.borderStrong, width: 1 } },
      tooltip: { trigger: "axis", confine: true, backgroundColor: ctx.theme.tooltipBg, borderColor: ctx.theme.borderStrong, borderWidth: 1, textStyle: { color: ctx.theme.text, fontSize: sfs(11), fontFamily: ctx.theme.fontSans }, formatter: buildTooltipFormatter(ctx) },
      grid: [{ left: gutterLeft, right: gutterRight, top: "16%", height: "35%", containLabel: false }, { left: gutterLeft, right: gutterRight, top: "51%", height: "35%", containLabel: false }],
      xAxis: [
        { type: "category", gridIndex: 0, data: ctx.hours, boundaryGap: true, position: "bottom", axisLine: { show: true, onZero: false, lineStyle: { color: ctx.theme.borderStrong, width: 1 } }, axisTick: { show: false }, axisLabel: { show: false }, splitLine: { show: false } },
        { type: "category", gridIndex: 1, data: ctx.hours, boundaryGap: true, position: "bottom", axisLine: { show: true, lineStyle: { color: ctx.theme.border, width: 1 } }, axisTick: { show: true, alignWithLabel: true, length: 3, lineStyle: { color: ctx.theme.border } }, axisLabel: { show: true, interval: tickFn, hideOverlap: true, margin: 6, color: ctx.theme.muted, fontSize: sfs(11), fontFamily: ctx.theme.fontMono }, splitLine: { show: false } },
        { type: "value", gridIndex: 0, min: 0, max: 24, show: false, silent: true, axisPointer: { show: false } },
        { type: "value", gridIndex: 1, min: 0, max: 24, show: false, silent: true, axisPointer: { show: false } },
      ],
      yAxis: [
        { type: "value", gridIndex: 0, min: 0, max: tokMax, interval: tokMax / 2, name: "\u2191 Tokens/hr", nameLocation: "end", nameGap: tokNameGap, nameTextStyle: nameStyle, axisLabel: { color: ctx.theme.muted, fontSize: sfs(11), fontFamily: ctx.theme.fontMono, formatter: (v) => (v === 0 ? "0" : fmtCompact(v)) }, axisLine: { show: false }, axisTick: { show: false }, splitLine },
        { type: "value", gridIndex: 1, min: 0, max: stpMax, interval: stpMax / 2, inverse: true, name: "", axisLabel: { color: ctx.theme.muted, fontSize: sfs(11), fontFamily: ctx.theme.fontMono, formatter: (v) => (v === 0 ? "" : fmtCompact(Math.abs(v))) }, axisLine: { show: false }, axisTick: { show: false }, splitLine },
      ],
      graphic: [{ id: "cadence-steps-label", type: "text", left: gutterLeft + 6, bottom: "15.5%", silent: true, z: 10, style: { text: "\u2193 Steps/hr", fill: ctx.theme.muted, backgroundColor: ctx.theme.surface, opacity: 0.92, padding: [2, 5], borderRadius: 3, fontSize: sfs(11), fontWeight: 600, fontFamily: ctx.theme.fontSans } }],
      series: [...buildBarSeries(ctx), ...buildOverlaySeries(ctx)],
    };
  }

  const dpSortVal = (dp, key) => ({ tok_per_step: dp.tok_per_step > 0 ? dp.tok_per_step : null, avg_tok_hr: dp.avg_tok_hr, avg_stp_hr: dp.avg_stp_hr, delta_7d: dp.isQuiet ? -100 : dp.deltaPct, last_5h: dp.has5hActivity ? (dp.tok5Pos > 0 ? dp.tok5Pos : dp.stp5Pos) : null, peak_hr: dp.peakHr, top_model: dp.topModel ? dp.topModel.label : null, auto_pct: dp.automated_pct }[key] ?? (key === "order" ? dp.order : null));
  const nextDaypartSort = (cur, col) => (col.key === "order" ? { key: "order", dir: "asc" } : (cur.key !== col.key ? { key: col.key, dir: col.defaultDir } : (cur.dir === col.defaultDir ? { key: col.key, dir: col.defaultDir === "asc" ? "desc" : "asc" } : { key: "order", dir: "asc" })));
  const sortDaypartRows = (rows, s) => {
    const { key, dir } = s || { key: "order", dir: "asc" };
    return rows.slice().sort((a, b) => {
      const va = dpSortVal(a, key), vb = dpSortVal(b, key);
      if (va == null || vb == null) return (va == null) === (vb == null) ? a.order - b.order : (va == null ? 1 : -1);
      return (dir === "asc" ? 1 : -1) * (key === "top_model" ? String(va).localeCompare(String(vb)) : va - vb) || (a.order - b.order);
    });
  };
  function makeSvgIcon(cls, w, h, paths) {
    if (typeof document === "undefined" || typeof document.createElementNS !== "function") return null;
    const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), attrs = (el, o) => Object.keys(o).forEach((k) => el.setAttribute(k, o[k]));
    attrs(svg, { ...(cls ? { class: cls } : {}), width: String(w), height: String(h), viewBox: `0 0 ${w === 10 ? 12 : w} ${h === 10 ? 12 : h}`, fill: "none", "aria-hidden": "true" });
    paths.forEach((pAttrs) => { const p = document.createElementNS(ns, "path"); attrs(p, pAttrs); svg.appendChild(p); });
    return svg;
  }
  const makeSortInd = () => makeSvgIcon("v9-sort-ind", 10, 10, [["v9-sort-up", "M3 4.8L6 2L9 4.8"], ["v9-sort-dn", "M3 7.2L6 10L9 7.2"]].map(([c, d]) => ({ class: c, d, stroke: "currentColor", "stroke-width": "1.5", "stroke-linecap": "round", "stroke-linejoin": "round" })));
  const makeCaretSvg = (kind) => makeSvgIcon("", 8, 6, [kind === "5h" ? { d: "M4 5.5L0.5 0.5H7.5L4 5.5Z", fill: "currentColor" } : { d: "M4 0.7L7.3 5.3H0.7L4 0.7Z", fill: "var(--bg-surface)", stroke: "currentColor", "stroke-width": "1.2", "stroke-linejoin": "round" }]);
  function computeDaypartOverallAvg(rows) {
    let tokSum = 0, stpSum = 0;
    (Array.isArray(rows) ? rows : []).forEach((r) => { const t = numOrNull(r?.tokens_span_avg ?? r?.tokens), s = numOrNull(r?.steps_span_avg ?? r?.steps); if (t != null && t > 0 && s != null && s > 0) { tokSum += t; stpSum += s; } });
    return stpSum > 0 && tokSum > 0 ? tokSum / stpSum : null;
  }
  function buildDaypartLegendDom(trendCtx) {
    const leg = makeEl("div", "v9-table-footer-legend"); leg.setAttribute("role", "note"); leg.setAttribute("aria-label", "Daypart bar key");
    [["tps-fill", "Window Tok / Step"], ["cal-avg", "Overall Avg"], ["cal5h", "5h caret", "5h"], ["cal7d", "7d caret", "7d"]].forEach(([cls, lbl, kind]) => {
      const item = makeEl("span", "v9-lg-item"), sw = makeEl("span", `v9-lg-sw is-${cls}`); sw.setAttribute("aria-hidden", "true");
      if (kind) { const svg = makeCaretSvg(kind); if (svg) sw.appendChild(svg); }
      item.appendChild(sw); item.appendChild(document.createTextNode(lbl)); leg.appendChild(item);
    });
    if (trendCtx?.CR?.computeAutoSummaryText) leg.appendChild(makeEl("span", "v9-lg-item", trendCtx.CR.computeAutoSummaryText(trendCtx.modeData)));
    leg.appendChild(makeEl("span", "v9-lg-hint", "Tap row to focus 6h"));
    return leg;
  }
  function buildDaypartRow(dp, hasFocus, focusDaypart, trendCtx, onSelectDaypart) {
    const active = hasFocus && focusDaypart === dp.id, toggle = () => { if (typeof onSelectDaypart === "function") onSelectDaypart(active ? null : dp.id); };
    const tr = makeEl("tr", active ? "v9-dp-row is-focused" : (hasFocus ? "v9-dp-row is-dimmed" : "v9-dp-row"));
    tr.setAttribute("data-daypart", dp.id); tr.setAttribute("tabindex", "0"); tr.setAttribute("aria-label", `${active ? "Clear focus on" : "Focus"} ${dp.label} ${dp.range}`);
    tr.addEventListener("click", toggle);
    tr.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " " || ev.key === "Spacebar") { ev.preventDefault(); toggle(); } });
    const tdName = makeEl("td", ""), top = makeEl("div", ""), isResetDp = Boolean(trendCtx.resetPin && trendCtx.resetPin.daypartId === dp.id);
    top.appendChild(makeEl("span", "", dp.label));
    if (dp.isNow || isResetDp) {
      top.appendChild(document.createTextNode(" "));
      const badges = makeEl("span", "v9-dp-badges");
      if (dp.isNow) badges.appendChild(makeEl("span", "v9-dp-now", "Now"));
      if (isResetDp) { const rb = trendCtx.CR?.buildResetBadgeEl ? trendCtx.CR.buildResetBadgeEl(trendCtx.resetPin) : makeEl("span", "v9-dp-reset", "5h Reset"); if (rb) badges.appendChild(rb); }
      top.appendChild(badges);
    }
    const autoRounded = Math.round(dp.automated_pct || 0), rangeEl = makeEl("div", "v9-dp-range", dp.range);
    rangeEl.appendChild(document.createTextNode(" ")); rangeEl.appendChild(makeEl("span", autoRounded > 0 ? "v9-dp-sub-auto is-active" : "v9-dp-sub-auto", `${autoRounded}% auto`));
    tdName.appendChild(top); tdName.appendChild(rangeEl);
    const tdTps = makeEl("td", "v9-num v9-tps-col-bar v9-col-tps");
    if (trendCtx.oc?.buildTrendBarDom && trendCtx.scale) tdTps.appendChild(trendCtx.oc.buildTrendBarDom(dp, trendCtx.scale, trendCtx.isLive, trendCtx.barOpts));
    else { const w = makeEl("div", "v9-tps-cell"); w.appendChild(makeEl("span", "v9-tps-val tabular-nums", dp.tok_per_step > 0 ? fmtCompact(dp.tok_per_step) : "\u2014")); tdTps.appendChild(w); }
    const tdTok = makeEl("td", "v9-num", dp.avg_tok_hr != null ? fmtCompact(dp.avg_tok_hr) : "\u2014"), tdStp = makeEl("td", "v9-num", dp.avg_stp_hr != null ? fmtCompact(dp.avg_stp_hr) : "\u2014");
    if (dp.avg_tok_hr != null) tdTok.setAttribute("title", `${Math.round(dp.avg_tok_hr).toLocaleString("en-US")} tok/hr`);
    if (dp.avg_stp_hr != null) tdStp.setAttribute("title", `${Math.round(dp.avg_stp_hr).toLocaleString("en-US")} steps/hr`);
    const tdDel = makeEl("td", "v9-num v9-col-prog-740");
    if (dp.isQuiet) tdDel.appendChild(makeEl("span", "v9-dp-quiet", "Quiet")); else tdDel.textContent = dp.deltaPct != null ? fmtPctDelta(dp.deltaPct) : "\u2014";
    const td5h = makeEl("td", dp.has5hActivity ? "v9-num v9-col-prog-740 v9-dp-last5h" : "v9-num v9-col-prog-740", dp.has5hActivity ? `\u2191${fmtCompact(dp.tok5Pos)} \u00b7 \u2193${fmtCompact(dp.stp5Pos)}` : "\u2014");
    const tdPeak = makeEl("td", "v9-num v9-col-prog-1024", dp.peakHr != null ? fmtHour(dp.peakHr) : "\u2014"), tdMdl = makeEl("td", "v9-col-prog-1024");
    if (dp.topModel) { const dot = makeEl("span", "v9-dp-dot"); dot.setAttribute("aria-hidden", "true"); dot.style.backgroundColor = safeCol(dp.topModel.color); dot.style.marginInlineEnd = "0.3rem"; tdMdl.appendChild(dot); tdMdl.appendChild(document.createTextNode(dp.topModel.label)); } else tdMdl.textContent = "\u2014";
    const tdAuto = trendCtx.CR?.buildAutoPctCell ? trendCtx.CR.buildAutoPctCell(dp, trendCtx.modeData.hasAutomated) : makeEl("td", "v9-num v9-dp-auto-cell", `${autoRounded}%`);
    if (tdAuto && !tdAuto.getAttribute?.("data-col")) tdAuto.setAttribute("data-col", "auto_pct");
    [tdName, tdTps, tdTok, tdStp, tdDel, td5h, tdPeak, tdMdl, tdAuto].forEach((td) => { if (td) tr.appendChild(td); });
    return tr;
  }
  function renderDaypartRibbon(hostEl, horizons, focusDaypart, onSelectDaypart, opts) {
    if (!hostEl) return;
    clearEl(hostEl); hostEl.setAttribute("role", "region"); hostEl.setAttribute("aria-label", "Activity by 6-hour daypart");
    if (!isValidHorizons(horizons)) { hostEl.appendChild(makeEl("div", "v9-cadence-empty", EMPTY_MSG)); return; }
    const CR = getCR(), bundle = resolveBundle(horizons, opts?.bundle), eff = applyDemoHorizons(horizons, bundle);
    const sortState = hostSortState.get(hostEl) || { key: "order", dir: "asc" }, isLive = eff.is_live === true, hasFocus = typeof focusDaypart === "string" && DAYPART_IDS.has(focusDaypart);
    const rows = resolveDayparts(eff, opts?.modelColorMap, bundle), oc = V9.OpposingCaliper || (typeof window !== "undefined" ? window.V9?.OpposingCaliper : null), overallAvg = computeDaypartOverallAvg(rows);
    let scale = oc?.computeTrendScale ? oc.computeTrendScale(rows, isLive) : null;
    if (overallAvg != null && overallAvg > 0 && scale && (!(scale.max > 0) || overallAvg > scale.max)) {
      const nextScale = oc?.computeTrendScale ? oc.computeTrendScale([...rows, { tok_per_step: overallAvg }], isLive) : null;
      scale = nextScale && nextScale.max >= overallAvg ? nextScale : { ...scale, max: niceMax(overallAvg) };
    }
    const barOpts = { ...(opts?.trendBarOpts || {}) };
    if (opts?.color && !Object.prototype.hasOwnProperty.call(barOpts, "color")) barOpts.color = opts.color;
    if (overallAvg != null) barOpts.overallAvg = overallAvg;
    const trendCtx = { CR, modeData: getModeData(eff, bundle), resetPin: getResetPin(eff, bundle), oc, isLive, scale, barOpts };
    const table = makeEl("table", "v9-dp-table"); table.appendChild(makeEl("caption", "v9-sr-only", "Activity by 6-hour daypart"));
    const thead = makeEl("thead", ""), headTr = makeEl("tr", "");
    DP_COLS.forEach((col) => {
      const th = makeEl("th", col.cls); th.setAttribute("scope", "col");
      if (col.key === "auto_pct") th.setAttribute("data-col", "auto_pct");
      if (sortState.key === col.key) th.setAttribute("aria-sort", sortState.dir === "asc" ? "ascending" : "descending");
      const btn = makeEl("button", "v9-sort-btn"); btn.type = "button"; btn.setAttribute("aria-description", "Sortable"); btn.setAttribute("data-sort-key", col.key); btn.appendChild(makeEl("span", "v9-th-lbl", col.label));
      if (col.key === "tok_per_step" && trendCtx.scale?.max > 0) {
        const lbl = oc?.formatCompact ? oc.formatCompact(trendCtx.scale.max) : fmtCompact(trendCtx.scale.max);
        btn.appendChild(makeEl("span", "v9-th-scale", `0\u2013${lbl}`)); btn.setAttribute("aria-label", `Sort by tokens per step, scale 0 to ${lbl}`);
      }
      const ind = makeSortInd(); if (ind) btn.appendChild(ind);
      btn.addEventListener("click", () => { hostSortState.set(hostEl, nextDaypartSort(sortState, col)); renderDaypartRibbon(hostEl, horizons, focusDaypart, onSelectDaypart, opts); hostEl.querySelector?.(`button[data-sort-key="${col.key}"]`)?.focus?.({ preventScroll: true }); });
      th.appendChild(btn); headTr.appendChild(th);
    });
    thead.appendChild(headTr); table.appendChild(thead);
    const tbody = makeEl("tbody", ""); sortDaypartRows(rows, sortState).forEach((dp) => tbody.appendChild(buildDaypartRow(dp, hasFocus, focusDaypart, trendCtx, onSelectDaypart)));
    table.appendChild(tbody); hostEl.appendChild(table); hostEl.appendChild(buildDaypartLegendDom(trendCtx));
    if (eff.has_6h_interpolated) { const pct = numOrNull(eff.interpolated_6h_share_pct); hostEl.appendChild(makeEl("p", "v9-cadence-interp-note", pct != null && pct > 0 ? `Includes 6h-bucketed archive slots (${Math.round(pct)}%)` : "Includes 6h-bucketed archive slots")); }
  }
  function makeSegGroup(label, items) {
    const group = makeEl("div", "v9-speed-view-seg"); group.setAttribute("role", "group"); group.setAttribute("aria-label", label);
    items.forEach(({ text, active, onClick }) => { const btn = makeEl("button", active ? "v9-speed-seg-btn is-active" : "v9-speed-seg-btn", text); btn.type = "button"; btn.setAttribute("aria-pressed", active ? "true" : "false"); btn.addEventListener("click", onClick); group.appendChild(btn); });
    return group;
  }
  function renderControls(hostEl, state, handlers) {
    if (!hostEl) return;
    clearEl(hostEl);
    const st = state || {}, hd = handlers || {}, mode = normalizeMode(st.mode), showBands = Boolean(st.showBands);
    const isLive = (st.isLive ?? st.is_live) === true, has7d = (st.hasLast7d ?? st.has_last_7d) === true, has5h = (st.hasLast5h ?? st.has_last_5h) === true;
    const bar = makeEl("div", "v9-bidir-controls v9-cadence-toolbar");
    bar.appendChild(makeSegGroup("Cadence stack mode", [{ text: "Manual vs. Automated", active: mode === "rhythm", onClick: () => hd.onMode?.("rhythm") }, { text: "By Model", active: mode === "model", onClick: () => hd.onMode?.("model") }]));
    bar.appendChild(makeSegGroup("Typical spread bands", [{ text: "P25\u2013P75", active: showBands, onClick: () => hd.onShowBands?.(true) }, { text: "Off", active: !showBands, onClick: () => hd.onShowBands?.(false) }]));
    const liveParts = [has7d ? "7d" : null, has5h ? "5h" : null].filter(Boolean).join(" & ");
    bar.appendChild(makeEl("span", isLive ? "v9-cadence-status is-live" : "v9-cadence-status is-historical", isLive ? (liveParts ? `Live \u00b7 ${liveParts}` : "Live \u00b7 Span Avg") : "Historical \u00b7 Span Avg"));
    if (typeof st.focusDaypart === "string" && DAYPART_IDS.has(st.focusDaypart)) {
      const reset = makeEl("button", "v9-cadence-reset is-active", "All 24 Hours");
      reset.type = "button"; reset.setAttribute("aria-label", "Reset daypart focus to all 24 hours"); reset.addEventListener("click", () => hd.onResetFocus?.()); bar.appendChild(reset);
    }
    hostEl.appendChild(bar);
  }

  V9.CadenceLinear = {
    buildOption, renderDaypartRibbon, renderControls, resolveDayparts,
    resolveModeData: (h, b) => getModeData(h, resolveBundle(h, b)),
    resolveNextResetPin: (h, b) => getResetPin(h, resolveBundle(h, b)),
  };
})();
