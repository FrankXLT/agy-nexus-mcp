/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Task Size Swimlane Pace-Deviation Scatter (Canvas + SVG) */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const STEPS_ZONES = Object.freeze([
    { lo: 1, hi: 15.5, label: "Quick" }, { lo: 15.5, hi: 55.5, label: "Normal" },
    { lo: 55.5, hi: 120.5, label: "Big" }, { lo: 120.5, hi: 600, label: "Huge" },
  ]);
  const EFF_NORM = Object.freeze({ L: "L", LOW: "L", M: "M", MED: "M", MEDIUM: "M", H: "H", HIGH: "H", XHIGH: "H", XH: "H" });
  const SUFFIX_RE = /\s*[\u00b7\u2022]\s*(?:Low|Med|Medium|High|XHigh|XH)$/i;
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const RECENCY_ALPHA = Object.freeze([0.92, 0.50, 0.22]);
  const H_RANK = Object.freeze({ span: 0, "7d": 1, "5h": 2 });
  const MAX_LANE_DOTS = 4000, RATIO_CLAMP = 1.1, HIT_RADIUS = 10, LANE_PAD = 7;
  let svgSeq = 0;

  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : null);
  const fin = (v) => (v != null && typeof v !== "boolean" && (typeof v !== "string" || v.trim() !== "") && Number.isFinite(Number(v)) ? Number(v) : null);
  const finPos = (v) => { const n = fin(v); return n != null && n > 0 ? n : null; };
  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  const normEff = (v) => EFF_NORM[String(v == null ? "" : v).trim().toUpperCase()] || "";
  const fmtNum = (v) => { const n = Math.max(0, Math.round(Number(v) || 0)); return typeof V9.fmtNum === "function" ? V9.fmtNum(n) : n.toLocaleString("en-US"); };
  const fmtStep = (v) => { const n = fin(v); return n == null || n < 0 ? "\u2014" : (n >= 10 || Math.abs(n - Math.round(n)) < 0.05 ? fmtNum(Math.round(n)) : String(Math.round(n * 10) / 10)); };
  const fmtDelta = (v) => (Math.abs(v - Math.round(v)) < 0.05 ? String(Math.round(v)) : v.toFixed(1));

  function fmtDur(sec) {
    if (typeof V9.TaskSizeBuckets?.formatRunTime === "function") return V9.TaskSizeBuckets.formatRunTime(sec);
    const n = finPos(sec); if (n == null) return "\u2014"; if (n < 1) return "<1s";
    const t = Math.round(n); if (t < 60) return `${t}s`;
    if (t < 3600) { const m = Math.floor(t / 60), s = t % 60; return s > 0 ? `${m}m ${String(s).padStart(2, "0")}s` : `${m}m`; }
    return `${Math.floor(t / 3600)}h ${String(Math.floor((t % 3600) / 60)).padStart(2, "0")}m`;
  }
  function fmtSps(v) {
    if (typeof V9.TaskSizeBuckets?.formatTimePerStep === "function") return V9.TaskSizeBuckets.formatTimePerStep(v);
    const n = finPos(v); return n == null ? "\u2014" : (n < 1 ? `${n.toFixed(2)}s` : `${n.toFixed(1)}s`);
  }
  function resolveCssColor(raw, cs, fallback) {
    let c = safeCol(raw) || fallback;
    for (let d = 0; d < 4 && c && c.startsWith("var("); d += 1) {
      const m = /^var\(\s*(--[a-zA-Z0-9_-]+)(?:\s*,\s*(.+))?\)$/.exec(c);
      if (!m) break;
      c = safeCol(cs ? cs.getPropertyValue(m[1]).trim() : "") || safeCol(m[2]) || fallback;
    }
    return c || fallback;
  }
  function sanitizeQ(raw) {
    if (!Array.isArray(raw) || raw.length < 5 || finPos(raw[2]) == null) return null;
    const q = [];
    for (let i = 0; i < 5; i += 1) { const n = fin(raw[i]); if (n == null || n < 0) return null; q.push(i === 0 ? n : Math.max(q[i - 1], n)); }
    return q[2] > 0 ? q : null;
  }
  const isRowFocused = (row, fkRaw) => { if (!fkRaw) return false; const fk = String(fkRaw); return row.key === fk || (!fk.includes("::") && (row.baseKey || row.key || "") === fk); };
  function laneColor(row, cfg, idx) {
    const direct = safeCol(cfg.colorByKey?.[row.key]) || safeCol(cfg.colorByKey?.[row.baseKey]) || safeCol(row?.color);
    if (direct) return direct;
    const dim = cfg.dim || row?.dim || (row?.project_id ? "projects" : (row?.model_key ? "models" : (row?.role ? "subagents" : "")));
    return (typeof V9.TaskSizeData?.getEntityColor === "function" && safeCol(V9.TaskSizeData.getEntityColor(row, dim, cfg.bundle, cfg.depCtx, idx))) || "var(--ts-usual)";
  }
  const estWidth = (str) => { let w = 0; for (let i = 0; i < str.length; i += 1) w += /[ilI1.,:;|!' ]/.test(str[i]) ? 3.8 : (/[mwMWGQ@]/.test(str[i]) ? 9.2 : (/[A-Z0-9]/.test(str[i]) ? 7.4 : 6.3)); return w; };
  function fitName(raw, maxW) {
    const s = String(raw || ""); if (estWidth(s) <= maxW) return s;
    let out = ""; for (let i = 0; i < s.length && estWidth(`${out}${s[i]}\u2026`) <= maxW; i += 1) out += s[i];
    return `${out.trimEnd() || s.slice(0, 2)}\u2026`;
  }
  function getRowRuns(runsMap, row) {
    if (!runsMap) return [];
    const isMapLike = typeof runsMap.get === "function" && typeof runsMap.has === "function";
    const get = (k) => (isMapLike ? runsMap.get(k) : (typeof runsMap === "object" ? runsMap[k] : null));
    const direct = get(row.key);
    if (Array.isArray(direct)) return direct;
    if (row.baseKey && row.baseKey !== row.key) {
      const base = get(row.baseKey), eff = normEff(row.effortKey);
      if (Array.isArray(base)) return eff ? base.filter((r) => r && normEff(r.e) === eff) : base;
    }
    return [];
  }
  function normalizeRuns(rawRuns) {
    const out = [];
    for (let i = 0; i < rawRuns.length; i += 1) {
      const r = rawRuns[i], st = r && typeof r === "object" ? finPos(r.st) : null;
      if (st == null) continue;
      const dur = finPos(r.dur_s ?? r.dur ?? r._active_s) ?? (finPos(r.dm) != null ? finPos(r.dm) * 60 : null);
      const sps = Object.hasOwn(r, "sps") && r.sps != null ? finPos(r.sps) : (dur != null ? dur / st : null);
      const b = r.b === 0 || r.b === "5h" ? 0 : (r.b === 1 || r.b === "7d" ? 1 : 2);
      out.push({ st, sps, dur: dur ?? (sps != null ? sps * st : null), b, rw: r.rw === true || (typeof r.rw === "number" && r.rw > 0) });
    }
    return out;
  }
  function sampleLaneRuns(runs) {
    if (runs.length <= MAX_LANE_DOTS) return runs;
    const priority = [], rest = [];
    for (let i = 0; i < runs.length; i += 1) (runs[i].rw || runs[i].b === 0 ? priority : rest).push(runs[i]);
    const cap = Math.max(0, MAX_LANE_DOTS - priority.length);
    if (rest.length <= cap) return priority.concat(rest);
    const out = priority.slice();
    for (let k = 0; k < cap; k += 1) out.push(rest[Math.floor((k * rest.length) / cap)]);
    return out;
  }
  function medianSpsFromRuns(runs) {
    const vals = runs.map((r) => r.sps).filter((v) => v != null).sort((a, b) => a - b);
    if (!vals.length) return null;
    const mid = Math.floor(vals.length / 2);
    return vals.length % 2 ? vals[mid] : (vals[mid - 1] + vals[mid]) / 2;
  }
  function computeMaxDelta(row, baseSps) {
    if (!(baseSps > 0)) return 2;
    const q = sanitizeQ(row?.sps_q), raw = q ? Math.max(Math.abs(q[4] - baseSps), Math.abs(baseSps - q[0])) : 0;
    return clamp(Math.max(1.5, Math.ceil(raw * 2) / 2), 1.5, 8);
  }
  const projectY = (val, lim, cy, halfSpan) => (!Number.isFinite(val) || !(lim > 0) ? cy : cy - (clamp(val, -lim, lim) / lim) * halfSpan);
  function devY(sps, baseSps, cy, halfSpan, devMode, maxDelta) {
    if (!(sps > 0) || !(baseSps > 0) || !Number.isFinite(sps) || !Number.isFinite(baseSps)) return cy;
    return devMode === "seconds" ? projectY(sps - baseSps, Number.isFinite(maxDelta) && maxDelta > 0 ? maxDelta : 1.5, cy, halfSpan) : projectY(Math.log2(sps / baseSps), RATIO_CLAMP, cy, halfSpan);
  }
  function drawBackdrop(svg, svgEl, filterTicks, scale, isNarrow, plotLeft, plotRight, plotTop, plotBottom, devMode) {
    let lastEnd = -Infinity;
    for (let i = 0; i < STEPS_ZONES.length; i += 1) {
      const z = STEPS_ZONES[i], xA = scale.xPos(z.lo), zw = Math.max(0, scale.xPos(z.hi) - xA), w = estWidth(z.label) + 4;
      const cx = clamp(xA + zw / 2, plotLeft + w / 2, Math.max(plotLeft + w / 2, plotRight - w / 2));
      if (zw >= 20 && cx - w / 2 >= lastEnd + 5 && cx + w / 2 <= plotRight + 2) {
        svg.appendChild(svgEl("text", { class: "v9-ts-zone-lbl", x: cx.toFixed(1), y: plotTop - 8, "text-anchor": "middle" }, z.label));
        lastEnd = cx + w / 2;
      }
    }
    svg.appendChild(svgEl("text", { class: "v9-ts-zone-lbl", x: plotRight + 4, y: plotTop - 8, "text-anchor": "start" }, devMode === "seconds" ? "\u0394s" : "vs 1\u00d7"));
    const ticks = filterTicks(scale.ticks, scale, isNarrow ? 30 : 38);
    for (let i = 0; i < ticks.length; i += 1) {
      const tx = scale.xPos(ticks[i]).toFixed(1);
      svg.appendChild(svgEl("line", { class: "v9-ts-grid", x1: tx, y1: plotTop, x2: tx, y2: plotBottom }));
      svg.appendChild(svgEl("text", { class: "v9-ts-axis-lbl", x: tx, y: plotBottom + 15, "text-anchor": "middle" }, scale.formatTick(ticks[i])));
    }
    const x35 = scale.xPos(35);
    svg.appendChild(svgEl("line", { class: "v9-ts-guide-35", x1: x35.toFixed(1), y1: plotTop, x2: x35.toFixed(1), y2: plotBottom }));
    if (ticks.every((t) => Math.abs(scale.xPos(t) - x35) >= 20)) svg.appendChild(svgEl("text", { class: "v9-ts-axis-lbl", x: x35.toFixed(1), y: plotBottom + 15, "text-anchor": "middle" }, "35"));
    svg.appendChild(svgEl("line", { class: "v9-ts-divider", x1: plotLeft, y1: plotBottom, x2: plotRight, y2: plotBottom }));
    svg.appendChild(svgEl("text", { class: "v9-ts-axis-lbl", x: ((plotLeft + plotRight) / 2).toFixed(1), y: plotBottom + 31, "text-anchor": "middle" }, "Steps per run (log scale)"));
  }
  function drawLaneCanvas(ctx, lane, scale, devMode, showRework, surfaceCol, reworkCol, dotR, isNarrow, hits) {
    const { runs, baseSps, cy, untimedY, halfSpan, maxDelta, canvasCol, dimMul } = lane;
    const byTier = [[], [], []], rwList = [];
    for (let i = 0; i < runs.length; i += 1) {
      const r = runs[i], x = scale.xPos(r.st), timed = r.sps != null && baseSps > 0;
      const y = timed ? devY(r.sps, baseSps, cy, halfSpan, devMode, maxDelta) : untimedY;
      byTier[r.b].push({ x, y, timed, r });
      if (showRework && r.rw) rwList.push({ x, y });
    }
    for (let b = 2; b >= 0; b -= 1) {
      const pts = byTier[b], alpha = RECENCY_ALPHA[b] * dimMul;
      if (!pts.length) continue;
      ctx.save();
      for (let i = 0; i < pts.length; i += 1) {
        const p = pts[i];
        hits.push({ x: p.x, y: p.y, run: p.r, lane });
        ctx.beginPath();
        if (p.timed) { ctx.arc(p.x, p.y, dotR, 0, Math.PI * 2); ctx.globalAlpha = alpha; ctx.fillStyle = canvasCol; ctx.fill(); }
        else { ctx.arc(p.x, p.y, 2.3, 0, Math.PI * 2); ctx.globalAlpha = 1; ctx.fillStyle = surfaceCol; ctx.fill(); ctx.globalAlpha = alpha; ctx.strokeStyle = canvasCol; ctx.lineWidth = 1.2; ctx.stroke(); }
      }
      ctx.restore();
    }
    if (showRework && rwList.length) {
      const rwCount = rwList.length;
      const rwAlpha = Math.max(0.34, Math.min(0.82, 0.82 - Math.min(0.46, Math.log10(Math.max(1, rwCount)) * 0.22))) * (dimMul > 0.5 ? 1 : 0.35);
      ctx.save(); ctx.globalAlpha = rwAlpha; ctx.strokeStyle = reworkCol; ctx.lineWidth = isNarrow ? 1.05 : 1.25;
      const rwRad = isNarrow ? 3.3 : 3.5;
      for (let i = 0; i < rwList.length; i += 1) { ctx.beginPath(); ctx.arc(rwList[i].x, rwList[i].y, rwRad, 0, Math.PI * 2); ctx.stroke(); }
      ctx.restore();
    }
  }
  function positionTip(evt, tip) {
    const vw = typeof root.innerWidth === "number" ? root.innerWidth : 390, vh = typeof root.innerHeight === "number" ? root.innerHeight : 700;
    const tr = tip.getBoundingClientRect?.() || { width: 220, height: 120 }, tw = tr.width || 220, th = tr.height || 120;
    let ax = vw / 2, ay = vh / 2;
    if (evt && typeof evt.clientX === "number" && (evt.clientX > 0 || evt.clientY > 0)) { ax = evt.clientX; ay = evt.clientY; }
    else {
      const el = evt?.getBoundingClientRect ? evt : (evt?.currentTarget?.getBoundingClientRect ? evt.currentTarget : evt?.target);
      if (el?.getBoundingClientRect) { const br = el.getBoundingClientRect(); ax = br.left + br.width / 2; ay = br.top; }
    }
    const left = ax + 12 + tw > vw - 12 ? ax - tw - 12 : ax + 12;
    const top = ay - th - 12 < 12 ? ay + 14 : ay - th - 12;
    tip.style.left = `${Math.round(clamp(left, 12, Math.max(12, vw - tw - 12)))}px`;
    tip.style.top = `${Math.round(clamp(top, 12, Math.max(12, vh - th - 12)))}px`;
  }
  function showZoneTip(L, a, b, c) {
    if (Array.isArray(b)) { L.showTooltip(a, b, c); return; }
    const ev = a && (typeof a.clientX === "number" || a.target || a.currentTarget) ? a : b;
    const z = ev === a ? b : a;
    if (!z) return;
    if (typeof V9.TaskSizeZones?.renderZoneTooltip === "function") {
      L.showTooltip(ev, [], "");
      const tipEl = typeof document !== "undefined" ? document.getElementById("v9TsTooltip") : null;
      if (tipEl) { tipEl.textContent = ""; V9.TaskSizeZones.renderZoneTooltip(tipEl, z); positionTip(ev, tipEl); }
      return;
    }
    L.showTooltip(ev, [[z.rule || "Zone", z.lever || ""]], z.label || "Target Zone");
  }
  const selectLaneZones = (zones, rowKey) => (Array.isArray(zones) && rowKey != null && rowKey !== "" ? zones.filter((z) => z && typeof z === "object" && z.entity_key === rowKey) : []);
  function drawLaneSvg(g, L, lane, scale, width, plotLeft, plotRight, isNarrow, cfg, tipState, puckDrawn) {
    const svgEl = L.svgEl;
    const { row, rawName, eff, baseSps, laneTop, laneH, cy, halfSpan, maxDelta, stepsQ, spsQ, color, focused, dimMul } = lane;
    const laneBottom = laneTop + laneH, rightEdge = plotLeft - 8, nameY = cy - (isNarrow ? 6.5 : 7), subY = cy + (isNarrow ? 8.5 : 9);
    g.appendChild(svgEl("title", null, rawName));
    g.appendChild(svgEl("rect", { x: 0, y: laneTop, width, height: laneH, fill: "transparent" }));
    g.appendChild(svgEl("line", { class: "v9-ts-centerline", x1: plotLeft, y1: cy.toFixed(1), x2: plotRight, y2: cy.toFixed(1) }));
    if (lane.hasTimed && lane.hasUntimed) {
      const uy = (laneBottom - 5.5).toFixed(1);
      g.appendChild(svgEl("line", { class: "v9-ts-untimed-rail", x1: plotLeft, y1: uy, x2: plotRight, y2: uy, stroke: "var(--text-muted)", "stroke-opacity": "0.28", "stroke-dasharray": "2 3", "stroke-width": "1" }));
    }
    const dispRaw = eff ? rawName.replace(SUFFIX_RE, "") : rawName;
    const maxNameW = isNarrow ? Math.min(88, rightEdge - (eff ? 26 : 8)) : (rightEdge - (eff ? 26 : 8));
    if (eff) {
      const bx = rightEdge - 14;
      g.appendChild(svgEl("rect", { class: "v9-ts-effort-badge", x: bx.toFixed(1), y: (nameY - 7).toFixed(1), width: "14", height: "14", rx: "2", ry: "2", fill: "var(--bg-elevated)", stroke: focused ? color : "var(--border-strong, var(--border-subtle))", "stroke-width": "1" }));
      g.appendChild(svgEl("text", { class: "v9-ts-axis-lbl", x: (bx + 7).toFixed(1), y: nameY.toFixed(1), "text-anchor": "middle", "dominant-baseline": "central", fill: focused ? "var(--text-primary)" : "var(--text-secondary)", "font-weight": "700" }, eff));
    }
    g.appendChild(svgEl("text", { class: "v9-ts-lane-lbl", x: (eff ? rightEdge - 19 : rightEdge).toFixed(1), y: nameY.toFixed(1), "text-anchor": "end", "dominant-baseline": "central", fill: focused ? "var(--text-primary)" : "var(--text-secondary)", "font-weight": focused ? "700" : "500" }, fitName(dispRaw, maxNameW)));
    g.appendChild(svgEl("text", { class: "v9-ts-lane-sub", x: rightEdge.toFixed(1), y: subY.toFixed(1), "text-anchor": "end", "dominant-baseline": "central" }, baseSps != null ? `${fmtSps(baseSps)}/st` : "no timer"));
    const yHi = cfg.devMode === "seconds" ? cy - halfSpan : cy - (1 / RATIO_CLAMP) * halfSpan, yLo = cfg.devMode === "seconds" ? cy + halfSpan : cy + (1 / RATIO_CLAMP) * halfSpan;
    const dStr = fmtDelta(maxDelta), rail = !(baseSps > 0) ? [[cy, "\u2014"]] : (cfg.devMode === "seconds" ? [[yHi, `+${dStr}s`], [cy, "0"], [yLo, `-${dStr}s`]] : [[yHi, "2\u00d7"], [cy, "1\u00d7"], [yLo, "\u00bd\u00d7"]]);
    for (let k = 0; k < rail.length; k += 1) g.appendChild(svgEl("text", { class: "v9-ts-rail-lbl", x: (plotRight + 4).toFixed(1), y: rail[k][0].toFixed(1), "text-anchor": "start", "dominant-baseline": "central" }, rail[k][1]));
    if (cfg.showZones && typeof V9.TaskSizeZones?.renderZones === "function") {
      const rowKey = row.key != null ? row.key : lane.key, laneZones = selectLaneZones(cfg.zones, rowKey);
      if (laneZones.length) {
        const md = Number.isFinite(maxDelta) && maxDelta > 0 ? maxDelta : 1.5;
        V9.TaskSizeZones.renderZones(g, svgEl, row.key != null ? row : Object.assign({}, row, { key: rowKey }), { laneTop, laneBottom, cy, plotLeft, plotRight }, laneZones, (v) => scale.xPos(v), {
          patternPrefix: cfg.patternPrefix, isNarrow, devMode: cfg.devMode, baseSps, hasTimed: baseSps > 0 && (lane.hasTimed || row.timed_runs !== 0), hasUntimed: lane.hasUntimed, untimedY: lane.untimedY, underlayLayer: lane.underlaySvg, cy, laneTop, laneBottom, halfSpan, maxDelta, rowRuns: lane.runs,
          yForDelta: (d) => projectY(d, md, cy, halfSpan), yForRatio: (r) => (r > 0 && Number.isFinite(r) ? projectY(Math.log2(r), RATIO_CLAMP, cy, halfSpan) : cy),
          onTip: (a, b, c) => { tipState.zone = true; showZoneTip(L, a, b, c); }, onHideTip: () => { tipState.zone = false; L.hideTooltip(); },
        });
      }
    }
    if (cfg.showEnvelope && stepsQ && spsQ && spsQ[1] > 0 && spsQ[3] > 0 && baseSps > 0) {
      const x1 = scale.xPos(stepsQ[1]), x3 = scale.xPos(stepsQ[3]), bw = Math.max(4, x3 - x1);
      const bx = x3 - x1 < 4 ? clamp(scale.xPos(stepsQ[2]) - 2, plotLeft, Math.max(plotLeft, plotRight - 4)) : x1;
      const yA = devY(spsQ[3], baseSps, cy, halfSpan, cfg.devMode, maxDelta), yB = devY(spsQ[1], baseSps, cy, halfSpan, cfg.devMode, maxDelta);
      const rawH = Math.abs(yB - yA), bh = Math.max(4, rawH), by = rawH < 4 ? clamp((yA + yB) / 2 - 2, laneTop + LANE_PAD, laneBottom - LANE_PAD - 4) : Math.min(yA, yB);
      g.appendChild(svgEl("rect", { class: "v9-ts-envelope", x: bx.toFixed(1), y: by.toFixed(1), width: bw.toFixed(1), height: bh.toFixed(1), rx: "2", ry: "2", fill: color, stroke: color, "stroke-opacity": "0.45" }));
    }
    if (cfg.showEnvelope && stepsQ && !puckDrawn) g.appendChild(svgEl("circle", { class: "v9-ts-median-ring", cx: scale.xPos(stepsQ[2]).toFixed(1), cy: cy.toFixed(1), r: "4", fill: "var(--bg-surface)", stroke: color }));
  }
  const spanLetterOf = (bundle) => (typeof V9.SpeedTrends?.resolveSpanLetter === "function" ? V9.SpeedTrends.resolveSpanLetter(bundle) : "S");
  const puckRadius = (pt) => (typeof V9.SpeedTrends?.getTrendPuckRadius === "function" ? V9.SpeedTrends.getTrendPuckRadius(pt) : (String(pt?.label || "").length > 2 ? 12 : (pt?.key === "5h" ? 9.5 : 9)));
  function mergeTrendPt(prev, s, sl) {
    const keys = Array.isArray(s.merged) ? s.merged : [s.key];
    for (let k = 0; k < keys.length; k += 1) if (!prev.merged.includes(keys[k])) prev.merged.push(keys[k]);
    if (H_RANK[s.key] >= H_RANK[prev.key]) {
      prev.key = s.key;
      if (s.key === "7d" && prev.merged.includes("span")) prev.label = sl === "W" ? "W" : `${sl}\u00b77d`;
      else if (s.key === "5h") prev.label = prev.merged.includes("span") ? `${sl}\u00b75h` : "5h";
      else prev.label = s.label;
      prev.rawX = s.rawX; prev.rawY = s.rawY; prev.st = s.st; prev.sps = s.sps; prev.runs = s.runs;
    }
    prev.r = puckRadius(prev);
  }
  function buildTrendPts(lane, scale, plotLeft, plotRight, devMode, bundle) {
    const { row, baseSps, stepsQ, laneTop, laneH, cy, halfSpan, maxDelta } = lane;
    if (!(baseSps > 0)) return null;
    const sl = spanLetterOf(bundle), hz = row.horizons && typeof row.horizons === "object" ? row.horizons : {};
    const defs = [{ key: "span", label: sl, raw: hz.span }, { key: "7d", label: "7d", raw: hz["7d"] }, { key: "5h", label: "5h", raw: hz["5h"] }];
    const laneBottom = laneTop + laneH, valid = [];
    const clampPt = (p) => {
      const r = puckRadius(p); p.r = r;
      p.px = clamp(p.rawX, plotLeft + r, Math.max(plotLeft + r, plotRight - r));
      const yMin = laneTop + r + 1.5; p.py = clamp(p.rawY, yMin, Math.max(yMin, laneBottom - r - 1.5));
      return p;
    };
    for (let i = 0; i < defs.length; i += 1) {
      const d = defs[i], raw = d.raw;
      if (!raw || typeof raw !== "object") continue;
      const runs = fin(raw.runs), st = finPos(raw.p50_steps), sps = finPos(raw.p50_sps);
      if ((d.key !== "span" && runs != null && runs <= 0) || st == null || sps == null) continue;
      valid.push(clampPt({ key: d.key, label: d.label, st, sps, runs, rawX: clamp(scale.xPos(st), plotLeft, plotRight), rawY: devY(sps, baseSps, cy, halfSpan, devMode, maxDelta), merged: [d.key] }));
    }
    if (!valid.length && finPos(stepsQ?.[2]) != null) {
      const st = stepsQ[2];
      valid.push(clampPt({ key: "span", label: sl, st, sps: baseSps, runs: fin(row.runs), rawX: clamp(scale.xPos(st), plotLeft, plotRight), rawY: devY(baseSps, baseSps, cy, halfSpan, devMode, maxDelta), merged: ["span"] }));
    }
    if (!valid.length) return null;
    const baseStop = { key: valid[0].key, st: valid[0].st, sps: valid[0].sps, runs: valid[0].runs };
    const out = [];
    for (let i = 0; i < valid.length; i += 1) {
      const s = valid[i], prev = out[out.length - 1];
      const sameRuns = prev && prev.runs != null && s.runs != null && Math.round(prev.runs) === Math.round(s.runs);
      const near = prev && Math.hypot(s.px - prev.px, s.py - prev.py) < prev.r + s.r;
      if (prev && (sameRuns || near)) { mergeTrendPt(prev, s, sl); clampPt(prev); }
      else out.push(s);
    }
    for (let i = out.length - 1; i > 0; i -= 1) {
      const hit = out.findIndex((q, j) => j < i && Math.hypot(out[i].px - q.px, out[i].py - q.py) < out[i].r + q.r);
      if (hit >= 0) { mergeTrendPt(out[hit], out[i], sl); out[i] = clampPt(out[hit]); out.splice(hit, 1); }
    }
    return { pts: out, baseStop, spanLetter: sl };
  }
  function trendTipData(lane, stopLabel, pt, baseStop, spanLetter) {
    const baseSt = baseStop?.st > 0 ? baseStop.st : null, baseSps = baseStop?.sps > 0 ? baseStop.sps : lane.baseSps;
    const sPct = baseSt ? ((pt.st - baseSt) / baseSt) * 100 : null, pPct = baseSps > 0 ? ((pt.sps - baseSps) / baseSps) * 100 : null;
    const fmtPct = (v) => (v == null || !Number.isFinite(v) ? "\u2014" : `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`);
    const isBase = pt.key === "span" && pt.merged?.length === 1;
    const deltaStr = isBase ? "0.0% (baseline)" : `${fmtPct(sPct)} steps, ${fmtPct(pPct)} pace`;
    const deltaCol = !isBase && pPct != null ? (pPct > 10 ? "var(--ts-retry)" : (pPct < -10 ? "var(--ts-usual)" : null)) : null;
    return { title: `${lane.rawName} \u00b7 ${stopLabel}`, lines: [["Steps median", fmtStep(pt.st)], ["Pace median", `${fmtSps(pt.sps)}/st`], ["Runs", pt.runs != null ? fmtNum(pt.runs) : "\u2014"], [`vs ${spanLetter || "S"}`, deltaStr, deltaCol]] };
  }
  function bindTrendTip(el, L, tipState, tipData) {
    el.addEventListener("pointerenter", (ev) => { tipState.trend = true; L.showTooltip(ev, tipData.lines, tipData.title); });
    el.addEventListener("pointermove", (ev) => { tipState.trend = true; L.showTooltip(ev, tipData.lines, tipData.title); });
    el.addEventListener("pointerleave", () => { tipState.trend = false; L.hideTooltip(); });
    el.addEventListener("pointercancel", () => { tipState.trend = false; L.hideTooltip(); });
    el.addEventListener("focus", () => L.showTooltip(el, tipData.lines, tipData.title));
    el.addEventListener("blur", L.hideTooltip);
    el.addEventListener("click", (ev) => { ev.stopPropagation(); L.showTooltip(ev, tipData.lines, tipData.title); });
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); ev.stopPropagation(); L.showTooltip(el, tipData.lines, tipData.title); }
      else if (ev.key === " ") { ev.preventDefault(); ev.stopPropagation(); }
    });
    el.addEventListener("keyup", (ev) => { if (ev.key === " ") { ev.preventDefault(); ev.stopPropagation(); L.showTooltip(el, tipData.lines, tipData.title); } });
  }
  function drawTrendConn(svgEl, grp, a, b, col, onSegment, segAriaLabel, dimmed) {
    const active = !dimmed && typeof onSegment === "function";
    const ariaFn = typeof segAriaLabel === "function" ? segAriaLabel : () => (segAriaLabel || `${a.label} to ${b.label} trend`);
    if (typeof V9.SpeedTrends?.drawTrendConnector === "function") {
      return V9.SpeedTrends.drawTrendConnector(svgEl, grp, a, b, col, {
        minGap: 3, segClass: "v9-ts-trend-seg", haloClass: "v9-ts-trend-halo", lineClass: "v9-ts-trend-line",
        lineOpacity: "0.86", contrastHalo: true, arrowClass: "v9-ts-trend-arrow", arrowStroke: "var(--bg-surface)",
        hitRadius: 5, hitClass: "v9-ts-trend-hit", onSegment: active ? onSegment : null, segAriaLabel: active ? ariaFn : null,
      });
    }
    const dx = b.px - a.px, dy = b.py - a.py, len = Math.hypot(dx, dy);
    if (!Number.isFinite(len) || len <= a.r + b.r + 3) return null;
    const ux = dx / len, uy = dy / len, sx = a.px + ux * (a.r + 1.2), sy = a.py + uy * (a.r + 1.2), ex = b.px - ux * (b.r + 1.4), ey = b.py - uy * (b.r + 1.4);
    const bx = ex - ux * 5.2, by = ey - uy * 5.2, px = -uy * 2.6, py = ux * 2.6;
    const cg = svgEl("g", active ? { class: "v9-ts-trend-seg", tabindex: "0", role: "button", "aria-label": ariaFn(a, b) } : { class: "v9-ts-trend-seg" });
    cg.appendChild(svgEl("line", { class: "v9-ts-trend-halo", x1: sx.toFixed(1), y1: sy.toFixed(1), x2: ex.toFixed(1), y2: ey.toFixed(1), stroke: "var(--bg-surface)", "stroke-width": "3.6", "stroke-linecap": "round", "stroke-opacity": "0.92", fill: "none" }));
    cg.appendChild(svgEl("line", { class: "v9-ts-trend-line", x1: sx.toFixed(1), y1: sy.toFixed(1), x2: ex.toFixed(1), y2: ey.toFixed(1), stroke: col, "stroke-dasharray": "2.2 2.2", "stroke-width": "1.35", "stroke-linecap": "round", "stroke-opacity": "0.86", fill: "none" }));
    cg.appendChild(svgEl("polygon", { class: "v9-ts-trend-arrow", points: `${ex.toFixed(1)},${ey.toFixed(1)} ${(bx + px).toFixed(1)},${(by + py).toFixed(1)} ${(bx - px).toFixed(1)},${(by - py).toFixed(1)}`, fill: col, "fill-opacity": b.key === "5h" ? "0.95" : "0.72", stroke: "var(--bg-surface)", "stroke-width": "0.7", "stroke-linejoin": "round" }));
    cg.appendChild(svgEl("line", { class: "v9-ts-trend-hit", x1: sx.toFixed(1), y1: sy.toFixed(1), x2: ex.toFixed(1), y2: ey.toFixed(1), stroke: "transparent", "stroke-width": "10", "stroke-linecap": "round" }));
    grp.appendChild(cg); if (active) onSegment(cg, a, b); return cg;
  }
  function renderPuck(svgEl, pt, ctx) {
    if (typeof V9.SpeedTrends?.renderTrendPuck === "function") {
      const sg = V9.SpeedTrends.renderTrendPuck(svgEl, pt, ctx);
      if (ctx.dimmed) { sg.removeAttribute?.("tabindex"); sg.removeAttribute?.("role"); }
      return sg;
    }
    const r = pt.r, key = pt.key || "span", gAttrs = Object.assign({ class: ctx.grpClass }, ctx.dimmed ? null : { tabindex: "0", role: "button", "aria-label": ctx.ariaLabel }, ctx.dataAttrs);
    const sg = svgEl("g", gAttrs);
    if (ctx.hitRadius > 0) sg.appendChild(svgEl("circle", { cx: pt.px, cy: pt.py, r: String(Math.max(r, ctx.hitRadius)), fill: "transparent", class: ctx.hitClass || null }));
    const ringAttrs = { cx: pt.px, cy: pt.py, r: String(r), fill: "var(--bg-surface)", "fill-opacity": "0.98", stroke: ctx.col, "stroke-opacity": String(ctx.strokeOpacity ?? (key === "span" ? 0.72 : (key === "7d" ? 0.86 : 1))), "stroke-width": String(ctx.strokeWidth ?? (key === "5h" ? 2.2 : (key === "7d" ? 1.7 : 1.5))), class: ctx.ringClass, "data-speed-horizon": key };
    if (ctx.dashed || ctx.isDep || (key === "span" && !ctx.solidSpan)) ringAttrs["stroke-dasharray"] = typeof ctx.dashed === "string" ? ctx.dashed : "2.5 2";
    sg.appendChild(svgEl("circle", ringAttrs));
    sg.appendChild(svgEl("text", { x: pt.px, y: pt.py, "text-anchor": "middle", "dominant-baseline": "central", class: `${ctx.lblClass} is-inside` }, String(pt.label ?? "")));
    return sg;
  }
  function drawLaneTrend(trendLayer, svgEl, L, lane, scale, plotLeft, plotRight, cfg, tipState) {
    const col = lane.color, isDep = Boolean(lane.row.deprecated), sl = spanLetterOf(cfg.bundle), dimmed = lane.dimMul < 1;
    const grp = svgEl("g", { class: "v9-ts-trend-grp", opacity: dimmed ? String(lane.dimMul) : null, "data-dim": dimmed ? "1" : null, "aria-hidden": dimmed ? "true" : null });
    if (!cfg.showTrajectories) {
      const st = finPos(lane.stepsQ?.[2]) ?? finPos(lane.row.horizons?.span?.p50_steps), sps = finPos(lane.baseSps) ?? finPos(lane.row.horizons?.span?.p50_sps);
      if (st == null) return false;
      const isSplit = cfg.effortMode === "split" && Boolean(lane.eff), tier = isSplit ? lane.eff : "", label = isSplit ? tier : sl, r = 9;
      const yMin = lane.laneTop + r + 1.5, rawY = sps != null && lane.baseSps > 0 ? devY(sps, lane.baseSps, lane.cy, lane.halfSpan, cfg.devMode, lane.maxDelta) : lane.cy;
      const pt = { key: "span", label, px: clamp(scale.xPos(st), plotLeft + r, Math.max(plotLeft + r, plotRight - r)), py: clamp(rawY, yMin, Math.max(yMin, lane.laneTop + lane.laneH - r - 1.5)), r, st, sps, runs: fin(lane.row.runs), merged: ["span"] };
      const sw = isSplit ? (tier === "H" ? "2.2" : (tier === "L" ? "1.45" : "1.65")) : "1.9", dashed = tier === "L" || isDep ? "2 2" : false;
      const tCls = isSplit ? (tier === "H" ? "is-high" : (tier === "L" ? "is-low" : "is-med")) : "is-span";
      const sg = renderPuck(svgEl, pt, { col, isDep, solidSpan: !dashed, dashed, dimmed, strokeWidth: sw, strokeOpacity: "0.95", hitRadius: r + 1.5, grpClass: `v9-ts-trend-stop is-center ${tCls}`, ringClass: `v9-ts-trend-ring is-center ${tCls}`, lblClass: `v9-ts-trend-lbl is-center ${tCls}`, dataAttrs: isSplit ? { "data-ts-horizon": "span", "data-ts-tier": tier } : { "data-ts-horizon": "span" }, ariaLabel: `${lane.rawName} ${label} median ${fmtStep(st)} steps, ${sps != null ? `${fmtSps(sps)}/st` : "no timer"}`, insideOnly: true });
      if (!dimmed) bindTrendTip(sg, L, tipState, trendTipData(lane, label, pt, { st, sps }, sl));
      grp.appendChild(sg); trendLayer.appendChild(grp); return true;
    }
    const built = buildTrendPts(lane, scale, plotLeft, plotRight, cfg.devMode, cfg.bundle);
    if (!built) return false;
    const { pts, baseStop, spanLetter } = built;
    const onSeg = dimmed ? null : (segG, a, b) => bindTrendTip(segG, L, tipState, trendTipData(lane, `${a.label} \u2192 ${b.label}`, b, baseStop, spanLetter));
    const segLabel = (a, b) => `${lane.rawName} trend ${a.label} to ${b.label}`;
    for (let i = 0; i < pts.length - 1; i += 1) drawTrendConn(svgEl, grp, pts[i], pts[i + 1], col, onSeg, segLabel, dimmed);
    for (let i = 0; i < pts.length; i += 1) {
      const pt = pts[i], mCls = String(pt.label || "").length > 2 ? " is-merged" : "";
      const sg = renderPuck(svgEl, { key: pt.key, label: pt.label, px: pt.px, py: pt.py, r: pt.r, mergedKeys: pt.merged }, { col, isDep, dashed: isDep && pt.key !== "span" ? "2 2" : false, dimmed, hitRadius: pt.r + 1.5, grpClass: `v9-ts-trend-stop is-${pt.key}`, ringClass: `v9-ts-trend-ring is-${pt.key}`, lblClass: `v9-ts-trend-lbl is-${pt.key}${mCls}`, dataAttrs: { "data-ts-horizon": pt.key }, ariaLabel: `${lane.rawName} ${pt.label} median ${fmtStep(pt.st)} steps, ${fmtSps(pt.sps)}/st`, insideOnly: true });
      if (!dimmed) bindTrendTip(sg, L, tipState, trendTipData(lane, pt.label, pt, baseStop, spanLetter));
      grp.appendChild(sg);
    }
    trendLayer.appendChild(grp); return true;
  }
  function buildDotTooltip(hit) {
    const { run, lane } = hit, base = lane.baseSps;
    let devStr = "no timer", devCol = null;
    if (run.sps != null && base > 0) {
      const diff = run.sps - base, absD = Math.abs(diff);
      devStr = `${diff >= 0 ? "+" : "-"}${absD >= 0.1 || absD === 0 ? absD.toFixed(1) : absD.toFixed(2)}s/st (${(run.sps / base).toFixed(2)}\u00d7)`;
      if (diff > base * 0.25) devCol = "var(--ts-retry)";
    }
    return { title: lane.rawName, lines: [["Steps", fmtStep(run.st)], ["Pace", run.sps != null ? `${fmtSps(run.sps)}/st` : "\u2014"], ["Baseline", base > 0 ? `${fmtSps(base)}/st` : "no timer"], ["Deviation", devStr, devCol], ["Duration", run.dur > 0 ? fmtDur(run.dur) : "\u2014"], ["State", run.rw ? "Rework" : "Clean", run.rw ? "var(--ts-retry)" : null]] };
  }
  function bindStageEvents(svg, L, lanes, laneHits, plotTop, laneH, width, totalH, onFocus, tipState) {
    const toPt = (ev) => { const br = svg.getBoundingClientRect?.(); return br && br.width && br.height ? { x: ((ev.clientX - br.left) / br.width) * width, y: ((ev.clientY - br.top) / br.height) * totalH } : null; };
    const findHit = (pt) => {
      const li = Math.floor((pt.y - plotTop) / laneH);
      let best = null, bestD2 = HIT_RADIUS * HIT_RADIUS;
      for (let idx = Math.max(0, li - 1); idx <= Math.min(laneHits.length - 1, li + 1); idx += 1) {
        const list = laneHits[idx];
        for (let j = 0; j < list.length; j += 1) { const dx = list[j].x - pt.x, dy = list[j].y - pt.y, d2 = dx * dx + dy * dy; if (d2 <= bestD2) { bestD2 = d2; best = list[j]; } }
      }
      return best;
    };
    svg.addEventListener("pointermove", (ev) => {
      if (tipState.trend) return;
      const pt = toPt(ev), hit = pt ? findHit(pt) : null;
      if (hit) { const t = buildDotTooltip(hit); L.showTooltip(ev, t.lines, t.title); }
      else if (!tipState.zone) L.hideTooltip();
    });
    svg.addEventListener("pointerleave", () => { tipState.zone = false; tipState.trend = false; L.hideTooltip(); });
    svg.addEventListener("pointercancel", () => { tipState.zone = false; tipState.trend = false; L.hideTooltip(); });
    svg.addEventListener("click", (ev) => {
      if (tipState.trend) return;
      const pt = toPt(ev), hit = pt ? findHit(pt) : null;
      if (hit) { const t = buildDotTooltip(hit); L.showTooltip(ev, t.lines, t.title); return; }
      const li = pt ? Math.floor((pt.y - plotTop) / laneH) : -1;
      if (li >= 0 && li < lanes.length && typeof onFocus === "function") { L.hideTooltip(); onFocus(lanes[li].key, lanes[li].rawName); }
    });
  }
  function renderSwimlaneScatter(container, rows, opts) {
    const L = V9.TaskSizeLanes;
    if (!container || !L) return;
    L.hideTooltip(); container.textContent = "";
    const inShell = Boolean(container.classList?.contains("v9-speed-plot-shell") || container.closest?.(".v9-speed-plot-shell"));
    const host = inShell ? container : L.htmlEl("div", "v9-speed-plot-shell");
    if (!inShell) container.appendChild(host);
    const rawCfg = opts && typeof opts === "object" ? opts : {}, list = Array.isArray(rows) ? rows.filter((r) => r && typeof r === "object") : [];
    if (!list.length) { const n = L.htmlEl("div", "v9-ts-empty-note", rawCfg.emptyMessage || "No tasks match these filters. Turn off Hide <10 Runs or pick a wider timeframe."); n.setAttribute("role", "status"); host.appendChild(n); return; }
    const patternPrefix = `v9-ts-z${(svgSeq += 1)}`;
    const cfg = { dim: rawCfg.dim || "", effortMode: rawCfg.effortMode === "split" ? "split" : "combined", bundle: rawCfg.bundle, depCtx: rawCfg.depCtx, colorByKey: rawCfg.colorByKey, devMode: rawCfg.devMode === "seconds" ? "seconds" : "ratio", showEnvelope: rawCfg.showEnvelope !== false, showTrajectories: rawCfg.showTrajectories !== false, showRework: Boolean(rawCfg.showRework), showZones: Boolean(rawCfg.showZones), zones: Array.isArray(rawCfg.zones) ? rawCfg.zones : [], patternPrefix };
    const width = Math.max(280, Math.round(Number(rawCfg.containerWidth) || container.clientWidth || container.getBoundingClientRect?.().width || 680));
    const isNarrow = width < 600, laneH = isNarrow ? 46 : 52, plotLeft = isNarrow ? 112 : 168;
    const rightPad = rawCfg.devMode === "seconds" ? 46 : 40, plotRight = Math.max(plotLeft + 120, width - rightPad);
    const plotTop = 24, plotBottom = plotTop + list.length * laneH, totalH = plotBottom + 38, halfSpan = laneH / 2 - LANE_PAD;
    const scale = L.buildStepsScale(plotLeft, plotRight), hasFocus = Boolean(rawCfg.focusedKey), tipState = { zone: false, trend: false };
    const stage = L.htmlEl("div", "v9-ts-scatter-stage"), canvas = document.createElement("canvas");
    Object.assign(stage.style, { position: "relative", width: "100%", aspectRatio: `${width} / ${totalH}` });
    canvas.className = "v9-ts-scatter-canvas"; canvas.setAttribute("aria-hidden", "true");
    const dpr = Math.max(1, Math.min(3, Number(root.devicePixelRatio) || 1, Math.sqrt(16000000 / Math.max(1, width * totalH))));
    canvas.width = Math.round(width * dpr); canvas.height = Math.round(totalH * dpr);
    const underlaySvg = L.svgEl("svg", { class: "v9-ts-zone-underlay", viewBox: `0 0 ${width} ${totalH}`, "aria-hidden": "true" });
    const svg = L.svgEl("svg", { class: "v9-ts-scatter-svg", viewBox: `0 0 ${width} ${totalH}`, role: "group", "aria-label": `Pace deviation scatter across ${list.length} groups` });
    stage.appendChild(underlaySvg); stage.appendChild(canvas); stage.appendChild(svg);
    if (rawCfg.scatterPending) { const hint = L.htmlEl("div", "v9-ts-pending-hint", "Loading run timing..."); hint.setAttribute("role", "status"); Object.assign(hint.style, { position: "absolute", top: "2px", right: `${rightPad + 4}px` }); stage.appendChild(hint); }
    host.appendChild(stage);
    const cs = typeof root.getComputedStyle === "function" ? root.getComputedStyle(host) : null;
    const surfaceCol = resolveCssColor("var(--bg-surface)", cs, "#FFFFFF"), reworkCol = resolveCssColor("var(--ts-retry)", cs, "#C2410C");
    const ctx = typeof canvas.getContext === "function" ? canvas.getContext("2d") : null;
    if (ctx) { ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, width, totalH); }
    drawBackdrop(svg, L.svgEl, L.filterTicks, scale, isNarrow, plotLeft, plotRight, plotTop, plotBottom, cfg.devMode);
    const laneBases = list.map((row, i) => {
      const laneTop = plotTop + i * laneH, cy = laneTop + laneH / 2, runs = sampleLaneRuns(normalizeRuns(getRowRuns(rawCfg.runsMap, row)));
      const stepsQ = sanitizeQ(row.steps_q), spsQ = sanitizeQ(row.sps_q), baseSps = finPos(row.median_sps) ?? finPos(spsQ?.[2]) ?? finPos(row.sps) ?? medianSpsFromRuns(runs);
      const hasTimed = baseSps > 0 && runs.some((r) => r.sps != null), hasUntimed = runs.some((r) => r.sps == null), untimedY = hasTimed && hasUntimed ? laneTop + laneH - 5.5 : cy;
      return { row, key: row.key || row.baseKey || "", rawName: String(row.label || row.key || ""), eff: normEff(row.effortKey || row.effort), runs, stepsQ, spsQ, baseSps, hasTimed, hasUntimed, untimedY, focused: isRowFocused(row, rawCfg.focusedKey), ownDelta: computeMaxDelta(row, baseSps) };
    });
    const sharedMaxDelta = laneBases.reduce((m, b) => (b.baseSps > 0 ? Math.max(m, b.ownDelta) : m), 0) || 2;
    const focusedCount = laneBases.filter((b) => b.focused).length;
    const focusedTimedMax = focusedCount > 1 ? (laneBases.reduce((m, b) => (b.focused && b.baseSps > 0 ? Math.max(m, b.ownDelta) : m), 0) || sharedMaxDelta) : sharedMaxDelta;
    const lanes = [], laneHits = [], trendLayer = L.svgEl("g", { class: "v9-ts-trend-layer" });
    for (let i = 0; i < laneBases.length; i += 1) {
      const b = laneBases[i], { row, focused } = b, laneTop = plotTop + i * laneH, cy = laneTop + laneH / 2;
      const maxDelta = hasFocus && focused ? (focusedCount === 1 ? b.ownDelta : focusedTimedMax) : sharedMaxDelta;
      const color = laneColor(row, cfg, i), lane = Object.assign(b, { maxDelta, laneTop, laneH, cy, halfSpan, color, canvasCol: resolveCssColor(color, cs, "#1D4ED8"), dimMul: hasFocus && !focused ? 0.18 : 1, underlaySvg });
      const hits = []; lanes.push(lane); laneHits.push(hits);
      if (i > 0) svg.appendChild(L.svgEl("line", { class: "v9-ts-divider", x1: 0, y1: laneTop, x2: width, y2: laneTop }));
      if (ctx) drawLaneCanvas(ctx, lane, scale, cfg.devMode, cfg.showRework, surfaceCol, reworkCol, isNarrow ? 1.7 : 2.0, isNarrow, hits);
      const g = L.svgEl("g", { class: `v9-ts-lane-row${focused ? " is-solo" : (hasFocus ? " is-dim" : "")}`, tabindex: "0", role: "button", "data-ts-key": lane.key, "data-max-delta": String(maxDelta), "aria-pressed": hasFocus ? (focused ? "true" : "false") : null, "aria-label": `${lane.rawName}: ${fmtNum(row.runs)} runs, baseline ${b.baseSps != null ? `${fmtSps(b.baseSps)}/st` : "no timer"}` });
      const puckDrawn = drawLaneTrend(trendLayer, L.svgEl, L, lane, scale, plotLeft, plotRight, cfg, tipState);
      drawLaneSvg(g, L, lane, scale, width, plotLeft, plotRight, isNarrow, cfg, tipState, puckDrawn);
      g.addEventListener("keydown", (ev) => { if ((ev.key === "Enter" || ev.key === " ") && typeof rawCfg.onFocus === "function") { ev.preventDefault(); L.hideTooltip(); rawCfg.onFocus(lane.key, lane.rawName); } });
      g.addEventListener("blur", L.hideTooltip);
      svg.appendChild(g);
    }
    svg.appendChild(trendLayer);
    bindStageEvents(svg, L, lanes, laneHits, plotTop, laneH, width, totalH, rawCfg.onFocus, tipState);
  }
  V9.TaskSizeTypical = { renderSwimlaneScatter, renderTypicalRange: renderSwimlaneScatter };
})();
