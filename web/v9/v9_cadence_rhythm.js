/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Cadence Rhythm: Mode Stacking, 5h Reset Pin & Automated Share */
(function initCadenceRhythm(root) {
  "use strict";
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const DAYPART_DEFS = [
    { id: "overnight", hours: [0, 5] }, { id: "morning", hours: [6, 11] },
    { id: "afternoon", hours: [12, 17] }, { id: "evening", hours: [18, 23] },
  ];
  const DAYPART_IDS = new Set(DAYPART_DEFS.map((d) => d.id));
  const POOL_ORDER = ["google", "claude"];
  const CONCRETE_COL_RE = /^(#[0-9a-fA-F]{3,8}|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;

  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const safeCol = (c, fb = "#2563eb") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);
  const safeCanvasCol = (c, fb) => (typeof c === "string" && CONCRETE_COL_RE.test(c.trim()) ? c.trim() : fb);
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const pad2 = (n) => String(clamp(Math.floor(n), 0, 59)).padStart(2, "0");
  const zeros24 = () => new Array(24).fill(0);

  function numOrNull(v) {
    if (typeof v === "number") return Number.isFinite(v) ? v : null;
    if (typeof v === "string" && v.trim() !== "") { const n = Number(v); return Number.isFinite(n) ? n : null; }
    return null;
  }
  const numOr0 = (v) => { const n = numOrNull(v); return n != null && n > 0 ? n : 0; };
  function isDomDark() {
    if (typeof document === "undefined") return String(V9.state?.theme || "").startsWith("dark");
    const html = document.documentElement;
    return String(html?.dataset?.theme || html?.getAttribute?.("data-theme") || V9.state?.theme || "").startsWith("dark");
  }
  function makeEl(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }
  function safeNonNeg24(arr) {
    const out = new Array(24);
    for (let i = 0; i < 24; i += 1) out[i] = Array.isArray(arr) ? numOr0(arr[i]) : 0;
    return out;
  }
  function sumArr(arr) {
    let total = 0;
    for (let i = 0; i < arr.length; i += 1) total += numOr0(arr[i]);
    return total;
  }
  function daypartIdForHour(h) {
    const hr = clamp(Math.floor(h), 0, 23);
    const found = DAYPART_DEFS.find((d) => hr >= d.hours[0] && hr <= d.hours[1]);
    return found ? found.id : "overnight";
  }

  function resolveRhythmTheme(themeOpt) {
    const domDark = isDomDark(), obj = themeOpt && typeof themeOpt === "object" ? themeOpt : null;
    const isDark = typeof themeOpt === "boolean" ? themeOpt : (typeof obj?.isDark === "boolean" ? obj.isDark : domDark);
    const useCss = isDark === domDark;
    const tok = (key, dFb, lFb) => { const fb = isDark ? dFb : lFb; return useCss ? safeCanvasCol(readCss(key, fb), fb) : fb; };
    return {
      isDark,
      manual: safeCanvasCol(obj?.manual, tok("--v9-cadence-manual", "#60a5fa", "#2563eb")),
      auto: safeCanvasCol(obj?.auto, tok("--v9-cadence-auto", "#2dd4bf", "#0f766e")),
      resetLine: safeCanvasCol(obj?.resetLine || obj?.reset, tok("--v9-cadence-reset", "#fbbf24", "#92400e")),
      resetAreaBg: isDark ? "rgba(251, 191, 36, 0.09)" : "rgba(180, 83, 9, 0.06)",
      resetAreaOpacity: isDark ? 0.09 : 0.06,
      surface: safeCol(obj?.surface, tok("--bg-surface", "#131722", "#ffffff")),
      muted: safeCol(obj?.muted, tok("--text-secondary", "#94a3b8", "#475569")),
      fontSans: obj?.fontSans || (useCss ? readCss("--font-sans", "Inter, system-ui, sans-serif") : "Inter, system-ui, sans-serif"),
    };
  }

  function resolveModeData(horizons, bundle) {
    let eff = horizons && typeof horizons === "object" ? horizons : null;
    const isDemoShowcase = bundle?.quota_and_pools?.live_quota?.source === "demo_showcase";
    const demoMod = V9.DemoCadence;
    if (eff && isDemoShowcase && !eff.has_automated && demoMod && typeof demoMod.applyIfDemo === "function") {
      const applied = demoMod.applyIfDemo(eff, bundle);
      if (applied && typeof applied === "object") eff = applied;
    }
    const totTok = safeNonNeg24(eff?.totals?.tokens?.span_avg);
    const totStp = safeNonNeg24(eff?.totals?.steps?.span_avg);
    const byMode = eff?.by_mode && typeof eff.by_mode === "object" ? eff.by_mode : null;
    const autoNode = byMode?.automated && typeof byMode.automated === "object" ? byMode.automated : null;
    const manNode = byMode?.manual && typeof byMode.manual === "object" ? byMode.manual : null;
    const emptyRes = (mT, mS) => ({ hasAutomated: false, automatedPct: 0, manualTok: mT, autoTok: zeros24(), manualStp: mS, autoStp: zeros24(), isDemoMixed: false });
    if (!autoNode) return emptyRes(totTok, totStp);

    const autoTok = safeNonNeg24(autoNode.tokens_span_avg), autoStp = safeNonNeg24(autoNode.steps_span_avg);
    const autoTokSum = sumArr(autoTok), autoStpSum = sumArr(autoStp);
    if (autoTokSum + autoStpSum <= 0) {
      return emptyRes(manNode ? safeNonNeg24(manNode.tokens_span_avg) : totTok, manNode ? safeNonNeg24(manNode.steps_span_avg) : totStp);
    }
    const manualTok = manNode ? safeNonNeg24(manNode.tokens_span_avg) : totTok.map((v, i) => Math.max(0, v - autoTok[i]));
    const manualStp = manNode ? safeNonNeg24(manNode.steps_span_avg) : totStp.map((v, i) => Math.max(0, v - autoStp[i]));
    const combTok = sumArr(manualTok) + autoTokSum, combStp = sumArr(manualStp) + autoStpSum;
    const rawPct = combTok > 0 ? (autoTokSum / combTok) * 100 : (combStp > 0 ? (autoStpSum / combStp) * 100 : 0);
    const automatedPct = Math.round(clamp(Number.isFinite(rawPct) ? rawPct : 0, 0, 100) * 10) / 10;
    const isDemoMixed = Boolean(isDemoShowcase && (eff !== horizons || eff.is_demo_mixed || eff.demo_mixed || eff._demo_mixed));
    return { hasAutomated: true, automatedPct, manualTok, autoTok, manualStp, autoStp, isDemoMixed };
  }

  function makePinObj(resetHour, resetMinute, hourFloat, daypartId, remainingSeconds, isAheadToday) {
    return {
      resetHour, resetMinute, hourFloat, daypartId, remainingSeconds, isAheadToday,
      tomorrowNote: isAheadToday ? "" : "Tomorrow",
      clockLabel: `${pad2(resetHour)}:${pad2(resetMinute)}`,
    };
  }

  function normalizeHorizonsReset(raw, horizons) {
    if (!raw || typeof raw !== "object") return null;
    const rh = numOrNull(raw.reset_hour ?? raw.resetHour), hf = numOrNull(raw.hour_float ?? raw.hourFloat);
    if (rh == null || rh < 0 || rh > 23 || hf == null || hf < 0 || hf > 24) return null;
    const resetHour = Math.floor(rh), hourFloat = clamp(hf, 0, 24);
    const rmRaw = numOrNull(raw.reset_minute ?? raw.resetMinute);
    const resetMinute = rmRaw != null && rmRaw >= 0 && rmRaw <= 59
      ? Math.floor(rmRaw) : clamp(Math.round((hourFloat - Math.floor(hourFloat)) * 60), 0, 59);
    const dpRaw = typeof raw.daypart_id === "string" ? raw.daypart_id : raw.daypartId;
    const daypartId = typeof dpRaw === "string" && DAYPART_IDS.has(dpRaw) ? dpRaw : daypartIdForHour(resetHour);
    const remRaw = numOrNull(raw.remaining_seconds ?? raw.remainingSeconds);
    const remainingSeconds = remRaw != null ? Math.max(0, Math.round(remRaw)) : null;
    const nowHr = numOrNull(horizons?.now_hour);
    const isAheadToday = typeof raw.is_ahead_today === "boolean" ? raw.is_ahead_today
      : (typeof raw.isAheadToday === "boolean" ? raw.isAheadToday : (nowHr != null ? hourFloat > nowHr : true));
    return makePinObj(resetHour, resetMinute, hourFloat, daypartId, remainingSeconds, isAheadToday);
  }

  function resolveNextResetPin(horizons, bundle) {
    if (!horizons || typeof horizons !== "object" || horizons.is_live !== true) return null;
    const fromHorizons = normalizeHorizonsReset(horizons.next_5h_reset, horizons);
    if (fromHorizons) return fromHorizons;
    const pools = bundle?.quota_and_pools?.pools;
    if (!pools || typeof pools !== "object") return null;
    const nowMs = Date.now(), nowDt = new Date(nowMs);
    for (let i = 0; i < POOL_ORDER.length; i += 1) {
      const bkt = pools[POOL_ORDER[i]]?.bucket_5h;
      if (!bkt || bkt.has_active_reset !== true || bkt.standby || typeof bkt.reset_time !== "string") continue;
      const trimmed = bkt.reset_time.trim();
      const resetMs = trimmed ? Date.parse(trimmed) : NaN;
      if (!Number.isFinite(resetMs) || resetMs <= nowMs) continue;
      const dt = new Date(resetMs), resetHour = dt.getHours(), resetMinute = dt.getMinutes();
      const hourFloat = clamp(Number((resetHour + resetMinute / 60).toFixed(4)), 0, 24);
      const sameDay = dt.getFullYear() === nowDt.getFullYear() && dt.getMonth() === nowDt.getMonth() && dt.getDate() === nowDt.getDate();
      return makePinObj(resetHour, resetMinute, hourFloat, daypartIdForHour(resetHour), Math.max(0, Math.round((resetMs - nowMs) / 1000)), sameDay && resetMs > nowMs);
    }
    return null;
  }

  function buildResetMarkLines(resetPin, nowHour, theme) {
    const rh = numOrNull(resetPin?.resetHour);
    if (!resetPin || rh == null) return [];
    const t = resolveRhythmTheme(theme), resetHr = clamp(Math.floor(rh), 0, 23), nowHr = numOrNull(nowHour);
    const nearNow = nowHr != null && Math.abs(resetHr - nowHr) <= 2;
    const clock = typeof resetPin.clockLabel === "string" && resetPin.clockLabel.trim() ? resetPin.clockLabel.trim() : "";
    const text = nearNow ? "5h Reset" : (clock ? `5h Reset ${clock}` : "5h Reset");
    const align = resetHr <= 2 ? "left" : (resetHr >= 21 ? "right" : "center");
    const distance = nearNow ? [0, 14] : (resetHr <= 2 ? 4 : 10);
    return [{
      name: "5h Reset", xAxis: resetHr,
      lineStyle: { color: t.resetLine, width: 1.5, type: "dashed" },
      label: {
        show: true, formatter: text, position: "end", distance, align, verticalAlign: "bottom",
        backgroundColor: t.surface, padding: [1, 3], borderRadius: 2, color: t.resetLine,
        fontSize: sfs(11), fontWeight: 600, fontFamily: t.fontSans,
      },
    }];
  }

  function buildResetMarkArea(resetPin, nowHour, theme) {
    const nowHr = numOrNull(nowHour), hf = numOrNull(resetPin?.hourFloat);
    if (!resetPin || !resetPin.isAheadToday || nowHr == null || hf == null || hf <= nowHr) return [];
    const t = resolveRhythmTheme(theme), x0 = clamp(nowHr, 0, 23);
    const rawEnd = numOrNull(resetPin.resetHour), x1 = clamp(rawEnd != null ? rawEnd : Math.floor(hf), 0, 23);
    return [{ name: "Pre-reset Window", xAxis: x0, label: { show: false }, itemStyle: { color: t.resetLine, opacity: t.resetAreaOpacity } }, { xAxis: Math.max(x0, x1) }];
  }

  function buildBarPoints(vals, focusDef, baseOp, isNeg, capRadii, outerVals) {
    const out = new Array(24);
    for (let h = 0; h < 24; h += 1) {
      const mag = numOr0(vals[h]), val = isNeg ? (mag === 0 ? 0 : -mag) : mag;
      const dimmed = focusDef && (h < focusDef.hours[0] || h > focusDef.hours[1]);
      const pt = { value: val, itemStyle: { opacity: dimmed ? Math.min(baseOp, 0.28) : baseOp } };
      if (capRadii && !(Array.isArray(outerVals) && numOr0(outerVals[h]) > 0)) pt.itemStyle.borderRadius = capRadii;
      out[h] = pt;
    }
    return out;
  }

  function makeBarSeries(cfg) {
    return {
      id: cfg.id, name: cfg.name, type: "bar", stack: cfg.stack, xAxisIndex: cfg.axis, yAxisIndex: cfg.axis,
      barMaxWidth: cfg.barMaxWidth, z: 2,
      itemStyle: { color: cfg.color, opacity: cfg.op, borderRadius: cfg.radius },
      data: buildBarPoints(cfg.vals, cfg.focusDef, cfg.op, cfg.isNeg, cfg.capRadii, cfg.outerVals),
      ...cfg.attach,
    };
  }

  function buildRhythmSeries(opts) {
    const o = opts || {}, md = o.modeData && typeof o.modeData === "object" ? o.modeData : {};
    const t = resolveRhythmTheme(o.theme), bo = o.barOpts && typeof o.barOpts === "object" ? o.barOpts : {};
    const barMaxWidth = numOrNull(bo.barMaxWidth) > 0 ? Number(bo.barMaxWidth) : 26;
    const focusDef = typeof o.focusDaypart === "string" && DAYPART_IDS.has(o.focusDaypart) ? DAYPART_DEFS.find((d) => d.id === o.focusDaypart) : null;
    const hasAuto = Boolean(md.hasAutomated), tokOp = 0.9, stpOp = 0.65;
    const tokStack = typeof bo.stackTok === "string" && bo.stackTok ? bo.stackTok : "cad_tok";
    const stpStack = typeof bo.stackStp === "string" && bo.stackStp ? bo.stackStp : "cad_stp";
    const topAttach = { ...(bo.markLineTop ? { markLine: bo.markLineTop } : {}), ...(bo.markAreaTop ? { markArea: bo.markAreaTop } : {}) };
    const botAttach = { ...(bo.markLineBottom ? { markLine: bo.markLineBottom } : {}), ...(bo.markAreaBottom ? { markArea: bo.markAreaBottom } : {}) };
    const topCap = [2, 2, 0, 0], botCap = [0, 0, 2, 2], flat = [0, 0, 0, 0];
    const manTok = hasAuto ? safeNonNeg24(md.manualTok) : safeNonNeg24(Array.isArray(o.tokPos) ? o.tokPos : md.manualTok);
    const manStp = hasAuto ? safeNonNeg24(md.manualStp) : safeNonNeg24(Array.isArray(o.stpNeg) ? o.stpNeg.map((v) => Math.abs(numOrNull(v) || 0)) : md.manualStp);

    if (!hasAuto) {
      return [
        makeBarSeries({ id: "cad-rhythm-manual-tok", name: "Manual / Interactive \u00b7 Tokens", stack: tokStack, axis: 0, barMaxWidth, color: t.manual, op: tokOp, radius: topCap, vals: manTok, focusDef, isNeg: false, capRadii: topCap, outerVals: null, attach: topAttach }),
        makeBarSeries({ id: "cad-rhythm-manual-stp", name: "Manual / Interactive \u00b7 Steps", stack: stpStack, axis: 1, barMaxWidth, color: t.manual, op: stpOp, radius: botCap, vals: manStp, focusDef, isNeg: true, capRadii: botCap, outerVals: null, attach: botAttach }),
      ];
    }
    const autoTok = safeNonNeg24(md.autoTok), autoStp = safeNonNeg24(md.autoStp);
    return [
      makeBarSeries({ id: "cad-rhythm-manual-tok", name: "Manual / Interactive \u00b7 Tokens", stack: tokStack, axis: 0, barMaxWidth, color: t.manual, op: tokOp, radius: flat, vals: manTok, focusDef, isNeg: false, capRadii: topCap, outerVals: autoTok, attach: topAttach }),
      makeBarSeries({ id: "cad-rhythm-auto-tok", name: "Automated \u00b7 Tokens", stack: tokStack, axis: 0, barMaxWidth, color: t.auto, op: tokOp, radius: topCap, vals: autoTok, focusDef, isNeg: false, capRadii: topCap, outerVals: null, attach: {} }),
      makeBarSeries({ id: "cad-rhythm-manual-stp", name: "Manual / Interactive \u00b7 Steps", stack: stpStack, axis: 1, barMaxWidth, color: t.manual, op: stpOp, radius: flat, vals: manStp, focusDef, isNeg: true, capRadii: botCap, outerVals: autoStp, attach: botAttach }),
      makeBarSeries({ id: "cad-rhythm-auto-stp", name: "Automated \u00b7 Steps", stack: stpStack, axis: 1, barMaxWidth, color: t.auto, op: stpOp, radius: botCap, vals: autoStp, focusDef, isNeg: true, capRadii: botCap, outerVals: null, attach: {} }),
    ];
  }

  function readDpAutoPct(dp, hasAutomated) {
    if (!hasAutomated || !dp || typeof dp !== "object") return 0;
    const direct = numOrNull(dp.automated_pct ?? dp.automatedPct ?? dp.auto_pct ?? dp.autoPct);
    if (direct != null) return clamp(direct, 0, 100);
    const autoTok = numOrNull(dp.auto_tokens ?? dp.automated_tokens), totTok = numOrNull(dp.tokens_span_avg ?? dp.tokens);
    return autoTok != null && autoTok > 0 && totTok != null && totTok > 0 ? clamp((autoTok / totTok) * 100, 0, 100) : 0;
  }

  function buildAutoPctCell(dp, hasAutomated) {
    if (typeof document === "undefined") return null;
    const pct = readDpAutoPct(dp, hasAutomated), rounded = Math.round(pct);
    const td = makeEl("td", "v9-dp-auto-cell");
    td.setAttribute("data-col", "auto_pct");
    td.setAttribute("aria-label", `${rounded}% automated`);
    td.setAttribute("title", `${rounded}% automated`);
    const wrap = makeEl("div", "v9-dp-auto-wrap"), track = makeEl("span", "v9-dp-auto-track");
    track.setAttribute("aria-hidden", "true");
    const fill = makeEl("span", "v9-dp-auto-fill");
    fill.style.width = `${clamp(pct, 0, 100).toFixed(1).replace(/\.0$/, "")}%`;
    track.appendChild(fill);
    wrap.appendChild(track);
    wrap.appendChild(makeEl("span", rounded <= 0 ? "v9-dp-auto-pct is-zero" : "v9-dp-auto-pct", `${rounded}%`));
    td.appendChild(wrap);
    return td;
  }

  function computeAutoSummaryText(modeData) {
    if (!modeData || !modeData.hasAutomated) return "0% automated";
    const raw = numOrNull(modeData.automatedPct);
    if (raw == null || raw <= 0) return "0% automated";
    const rounded = Math.round(clamp(raw, 0, 100));
    return rounded <= 0 ? "0% automated" : `${rounded}% automated`;
  }

  function buildResetBadgeEl(resetPin) {
    if (!resetPin || typeof document === "undefined") return null;
    const badge = makeEl("span", "v9-dp-reset", "5h Reset");
    const clock = typeof resetPin.clockLabel === "string" ? resetPin.clockLabel.trim() : "";
    const note = typeof resetPin.tomorrowNote === "string" ? resetPin.tomorrowNote.trim() : "";
    const title = clock && note ? `5h Reset at ${clock} (${note})` : (clock ? `5h Reset at ${clock}` : (note ? `5h Reset (${note})` : "Next 5h quota reset"));
    badge.setAttribute("title", title);
    badge.setAttribute("aria-label", title);
    return badge;
  }

  const api = {
    resolveModeData, resolveNextResetPin, buildResetMarkLines, buildResetMarkArea,
    buildRhythmSeries, buildAutoPctCell, computeAutoSummaryText, buildResetBadgeEl,
  };
  V9.CadenceRhythm = api;
  root.V9CadenceRhythm = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this));
