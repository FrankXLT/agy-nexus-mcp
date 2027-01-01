/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Speed Difficulty Marks, Project Swatches & Solo Horizon Trend Vector */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const PROJ_SWATCH_LIGHT = Object.freeze([
    "#2563EB", "#0D9488", "#4F46E5", "#D97706", "#E11D48", "#7C3AED",
    "#059669", "#0284C7", "#EA580C", "#C026D3", "#65A30D", "#9F1239",
  ]);
  const PROJ_SWATCH_DARK = Object.freeze([
    "#60A5FA", "#2DD4BF", "#818CF8", "#FBBF24", "#FB7185", "#A78BFA",
    "#34D399", "#38BDF8", "#FB923C", "#E879F9", "#A3E635", "#F472B6",
  ]);
  const SPAN_MAP = Object.freeze({
    wtd: "WTD", mtd: "MTD", qtd: "QTD", ytd: "YTD", "7d": "7d", "last 7d": "7d",
    "30d": "30d", "last 30d": "30d", "90d": "90d", "last 90d": "90d", "52w": "52w",
    "1d": "Today", today: "Today",
  });
  const SPAN_LETTER_MAP = Object.freeze({
    ytd: "Y", "52w": "Y", year: "Y", "1y": "Y", "last year": "Y", last_year: "Y",
    qtd: "Q", "90d": "Q", quarter: "Q", "1q": "Q", "last 90d": "Q", last_90d: "Q",
    mtd: "M", "30d": "M", month: "M", "1mo": "M", "last month": "M", last_month: "M", current_month: "M",
    "last 30d": "M", last_30d: "M",
    wtd: "W", "7d": "W", week: "W", "1w": "W", "last 7d": "W", last_7d: "W",
    today: "D", "1d": "D", day: "D",
  });
  const TOK_KEYS = ["median_tokens", "tokens_per_run", "tokens", "tk", "tok"];
  const COST_KEYS = ["median_cost_usd", "avg_cost_usd", "cost_usd", "cost_per_run", "cu", "cost"];
  const TREND_METRIC_KEYS = Object.freeze({
    sps: ["sec_per_step", "sps", "median_sps"],
    dur_min: ["median_dur_min", "dur_min", "dm", "median_min"],
    steps: ["avg_steps", "steps", "st", "steps_per_run"],
    tokens: TOK_KEYS,
    tokens_per_run: TOK_KEYS,
    cu: COST_KEYS,
    cost: COST_KEYS,
    cost_usd: COST_KEYS,
    median_cost_usd: COST_KEYS,
    avg_cost_usd: ["avg_cost_usd", "median_cost_usd", "cost_usd", "cost_per_run", "cu", "cost"],
    cost_per_run: COST_KEYS,
    clean: ["clean_pct", "clean", "fp", "first_pass_clean_pct"],
    cache: ["cache_pct", "cache", "ch", "cache_hit_pct", "cache_hit_rate_pct"],
    survival: ["survival_pct", "survival", "sv", "survival_7d_pct"],
    rework: ["rework_rate_pct", "rework", "rework_pct"],
  });
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;
  const OTHER_IDS = new Set(["__other__", "__other_projects__", "__other_sessions__"]);
  const SLATE_HEX = new Set(["#64748b", "#94a3b8"]);
  const H_RANK = Object.freeze({ span: 0, "7d": 1, "5h": 2 });

  const getSL = () => root.V9SpeedLog || V9.SpeedLog || null;
  const fin = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
  const safeCol = (c, fb = "var(--accent-primary)") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);
  const isDarkTheme = () => {
    const th = String((typeof document !== "undefined" && (document.documentElement?.dataset?.theme || document.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").trim().toLowerCase();
    return th.startsWith("dark");
  };
  const hashSlot = (s) => {
    let h = 2166136261;
    const str = String(s || "");
    for (let i = 0; i < str.length; i += 1) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return Math.abs(h) % 12;
  };
  const isSlateColor = (c) => {
    const low = String(c || "").trim().toLowerCase();
    if (!low) return true;
    if (SLATE_HEX.has(low)) return true;
    const sl = typeof V9.UiShared?.slateColor === "function" ? String(V9.UiShared.slateColor() || "").trim().toLowerCase() : "";
    return Boolean(sl && low === sl);
  };

  function parseSoloKey(soloKey) {
    const raw = String(soloKey == null ? "" : soloKey).trim();
    if (!raw) return { entityKey: "", tier: "" };
    const sep = raw.lastIndexOf("::");
    if (sep > 0) {
      const maybeTier = raw.slice(sep + 2).trim().toUpperCase();
      if (maybeTier === "H" || maybeTier === "M" || maybeTier === "L") {
        return { entityKey: raw.slice(0, sep), tier: maybeTier };
      }
    }
    return { entityKey: raw, tier: "" };
  }

  function resolveProjectSwatch(opts, key, view, item, cohort) {
    const o = opts || {}, k = String(key || "").trim();
    const dark = isDarkTheme(), pal = dark ? PROJ_SWATCH_DARK : PROJ_SWATCH_LIGHT;
    const slotRaw = o.projectRankMap?.get?.(k) ?? fin(cohort?._idx ?? item?._idx ?? cohort?.color_slot ?? item?.color_slot);
    const slot = slotRaw != null && slotRaw >= 0 ? Math.trunc(slotRaw) % 12 : hashSlot(k);
    if (OTHER_IDS.has(k)) {
      return safeCol(typeof V9.UiShared?.slateColor === "function" ? V9.UiShared.slateColor() : (dark ? "#94A3B8" : "#64748B"));
    }
    if (view === "sessions") {
      if (typeof V9.getSessionPoolColor === "function") {
        const sc = V9.getSessionPoolColor(cohort || item || k, slot);
        if (sc) return safeCol(sc, pal[slot]);
      }
      return pal[slot];
    }
    if (typeof V9.UiShared?.resolveProjectColor === "function") {
      const pc = V9.UiShared.resolveProjectColor(o.bundle, k, cohort || item);
      if (pc && !isSlateColor(pc)) return safeCol(pc, pal[slot]);
    }
    return pal[slot];
  }

  function renderDifficultyDot(svgEl, attrs, tier, isSplit, recencyOp, col, isDep, isDim) {
    const a = Object.assign({}, attrs);
    const t = String(tier || "").trim().toUpperCase();
    const is5h = Number(a.r || 0) >= 3.7 || a["data-bucket"] === "5h";
    const op = isDim ? "0.06" : String(recencyOp || "0.16");
    if (!isSplit || t === "H" || !t) {
      a.fill = col;
      a["fill-opacity"] = op;
      a.stroke = isDep ? col : "var(--bg-surface)";
      a["stroke-width"] = isDep ? (isDim ? "0.6" : "1") : (is5h && !isDim ? "0.6" : "0");
      if (isDep) a["stroke-dasharray"] = "2 2";
      if (isSplit) a["data-diff-geom"] = "solid";
      return svgEl("circle", a);
    }
    // Punch-out surface fill keeps faded High dots visually distinct from fresh M/L rings.
    a.fill = "var(--bg-surface)";
    a["fill-opacity"] = isDim ? "0" : "1";
    a.stroke = col;
    a["stroke-opacity"] = op;
    if (t === "M") {
      a.r = is5h ? "4.1" : "3.6";
      a["stroke-width"] = "1.6";
      a["data-diff-geom"] = "hollow-solid";
    } else {
      a.r = is5h ? "4.2" : "3.7";
      a["stroke-width"] = "1.45";
      a["stroke-dasharray"] = "2.2 1.8";
      a["data-diff-geom"] = "hollow-dashed";
    }
    return svgEl("circle", a);
  }

  function applyEffortRingStyle(cAttrs, tier, isDep, isSpanCenter = false) {
    const t = String(tier || "").trim().toUpperCase();
    if (isSpanCenter || t === "Y" || t === "Q" || t === "W" || t === "D" || t === "S" || t === "SPAN") {
      cAttrs["stroke-width"] = "1.9";
      if (isDep) cAttrs["stroke-dasharray"] = "2 2";
      else delete cAttrs["stroke-dasharray"];
      return cAttrs;
    }
    cAttrs["stroke-width"] = t === "H" ? "2.4" : (t === "L" ? "1.45" : "1.6");
    if (isDep || t === "L") cAttrs["stroke-dasharray"] = "2 2";
    return cAttrs;
  }

  function resolveSpanTag(bundle) {
    if (typeof V9.getActiveSpanTag === "function") {
      const got = String(V9.getActiveSpanTag(bundle || V9.state) || "").trim();
      if (got) return got;
    }
    const p = (bundle && typeof bundle === "object" ? (bundle.period || bundle) : null) || V9.state || {};
    const tok = String(p.preset || p.kind || p.label || "").trim().toLowerCase();
    if (SPAN_MAP[tok]) return SPAN_MAP[tok];
    if (tok === "custom") return String(p.short_label || p.label || "Custom").trim() || "Custom";
    const tf = String(p.timeframe || "").trim().toLowerCase(), hm = String(p.horizon_mode || p.mode || "").trim().toLowerCase();
    const dTag = { 1: "Today", 7: "7d", 30: "30d", 90: "90d" }[Number(p.days)];
    if ((hm === "rolling" || (!tf && hm !== "to_date")) && dTag) return dTag;
    if (hm === "rolling") return { week: "7d", month: "30d", quarter: "90d", year: "52w" }[tf] || "Span";
    return { week: "WTD", month: "MTD", quarter: "QTD", year: "YTD" }[tf] || (String(p.short_label || p.label || "").trim() || "Span");
  }

  function resolveSpanLetter(bundle) {
    const mapSpan = (k) => (k && Object.prototype.hasOwnProperty.call(SPAN_LETTER_MAP, k) ? SPAN_LETTER_MAP[k] : "");
    if (typeof bundle === "string") {
      return mapSpan(bundle.trim().toLowerCase()) || "S";
    }
    const p = (bundle && typeof bundle === "object" ? (bundle.period || bundle) : null) || V9.state?.period || V9.state || {};
    const cands = [p.preset, p.kind, p.label, p.short_label, p.timeframe];
    for (let i = 0; i < cands.length; i += 1) {
      const hit = mapSpan(String(cands[i] == null ? "" : cands[i]).trim().toLowerCase());
      if (hit) return hit;
    }
    const tag = resolveSpanTag(bundle);
    return mapSpan(tag.toLowerCase()) || "S";
  }

  function readTrendMetric(obj, axisKey) {
    if (!obj || typeof obj !== "object") return null;
    const keys = TREND_METRIC_KEYS[axisKey] || [axisKey];
    for (let i = 0; i < keys.length; i += 1) {
      const v = fin(obj[keys[i]]);
      if (v != null) return v;
    }
    if (axisKey === "rework") {
      const fp = fin(obj.clean_pct ?? obj.fp);
      if (fp != null) return Math.max(0, Math.min(100, Number((100 - fp).toFixed(1))));
    }
    return null;
  }

  function buildTrendStops(soloItem, xKey, yKey, bundle) {
    if (!soloItem || typeof soloItem !== "object") return [];
    const hz = soloItem.horizons && typeof soloItem.horizons === "object" ? soloItem.horizons : {};
    const spanLetter = resolveSpanLetter(bundle);
    const defs = [
      { key: "span", label: spanLetter, raw: hz.span || soloItem, requirePosRuns: false },
      { key: "7d", label: "7d", raw: hz["7d"], requirePosRuns: true },
      { key: "5h", label: "5h", raw: hz["5h"], requirePosRuns: true },
    ];
    const SL = getSL();
    const isLogX = Boolean(SL?.isLogTokKey?.(xKey) || SL?.isLogUsdKey?.(xKey) || xKey === "tokens" || xKey === "tokens_per_run" || xKey === "tok" || xKey === "tk");
    const isLogY = Boolean(SL?.isLogSpsKey?.(yKey) || SL?.isLogUsdKey?.(yKey));
    const valid = [];
    defs.forEach((d) => {
      if (!d.raw || typeof d.raw !== "object") return;
      const runs = fin(d.raw.runs);
      if (d.requirePosRuns && (runs == null || runs <= 0)) return;
      if (!d.requirePosRuns && runs != null && runs <= 0) return;
      const x = readTrendMetric(d.raw, xKey), y = readTrendMetric(d.raw, yKey);
      if (x == null || y == null || (isLogX && x <= 0) || (isLogY && y <= 0)) return;
      valid.push({ key: d.key, label: d.label, x, y, runs, raw: d.raw, mergedKeys: [d.key] });
    });
    const out = [];
    valid.forEach((s) => {
      const prev = out[out.length - 1];
      const sameRuns = prev && prev.runs != null && s.runs != null && Math.round(prev.runs) === Math.round(s.runs);
      const xNear = prev && (isLogX ? Math.abs(Math.log10(s.x) - Math.log10(prev.x)) <= 0.01 : Math.abs(s.x - prev.x) <= 0.1);
      const yNear = prev && (isLogY ? Math.abs(Math.log10(s.y) - Math.log10(prev.y)) <= 0.01 : Math.abs(s.y - prev.y) <= 0.15);
      const near = prev && xNear && yNear;
      if (sameRuns && near && (prev.key === "span" || s.key === "5h")) {
        prev.mergedKeys.push(s.key);
        if (H_RANK[s.key] >= H_RANK[prev.key]) {
          prev.key = s.key;
          if (s.key === "7d" && prev.mergedKeys.includes("span")) {
            prev.label = spanLetter === "W" ? "W" : spanLetter + "\u00b77d";
          } else if (s.key === "5h") {
            prev.label = prev.mergedKeys.includes("span") ? (spanLetter === "W" ? "W\u00b75h" : spanLetter + "\u00b75h") : "5h";
          } else {
            prev.label = s.label;
          }
          prev.x = s.x; prev.y = s.y; prev.raw = s.raw;
        }
        return;
      }
      out.push(s);
    });
    return out;
  }

  function getTrendPuckRadius(pt) {
    return String(pt?.label || "").length > 2 ? 12 : (pt?.key === "5h" ? 9.5 : 9);
  }

  function pickLabelPos(pt, allPts, r, bounds) {
    const pts = Array.isArray(allPts) ? allPts : [];
    let minDist = Infinity;
    for (let i = 0; i < pts.length; i += 1) {
      if (pts[i] === pt) continue;
      const d = Math.hypot(pts[i].px - pt.px, pts[i].py - pt.py);
      if (d < minDist) minDist = d;
    }
    const label = String(pt?.label || "");
    if ((label.length <= 2 && minDist >= 22) || (label.length > 2 && r >= 12 && minDist >= 26)) {
      return { x: pt.px, y: pt.py, anchor: "middle", inside: true };
    }
    const off = r + 8.5;
    if (!bounds || fin(bounds.x0) == null || fin(bounds.x1) == null || fin(bounds.y0) == null || fin(bounds.y1) == null) {
      return { x: pt.px, y: pt.py - off, anchor: "middle", inside: false };
    }
    const halfW = label.length * 3.2;
    const minX = Math.min(bounds.x0, bounds.x1) + 2, maxX = Math.max(bounds.x0, bounds.x1) - 2;
    const minY = Math.min(bounds.y0, bounds.y1) + 6, maxY = Math.max(bounds.y0, bounds.y1) - 6;
    const cands = [
      { x: pt.px, y: pt.py - off, anchor: "middle" },
      { x: pt.px + off, y: pt.py, anchor: "start" },
      { x: pt.px, y: pt.py + off + 2, anchor: "middle" },
      { x: pt.px - off, y: pt.py, anchor: "end" },
    ];
    let best = null, bestScore = -1;
    cands.forEach((c) => {
      const left = c.anchor === "start" ? c.x : (c.anchor === "end" ? c.x - halfW * 2 : c.x - halfW);
      const right = c.anchor === "start" ? c.x + halfW * 2 : (c.anchor === "end" ? c.x : c.x + halfW);
      if (left < minX || right > maxX || c.y < minY || c.y > maxY) return;
      let score = Infinity;
      for (let i = 0; i < pts.length; i += 1) {
        if (pts[i] === pt) continue;
        score = Math.min(score, Math.hypot(pts[i].px - c.x, pts[i].py - c.y));
      }
      if (score > bestScore) { bestScore = score; best = c; }
    });
    if (!best) {
      const loX = minX + halfW, hiX = maxX - halfW;
      best = {
        x: loX <= hiX ? Math.max(loX, Math.min(hiX, cands[0].x)) : (minX + maxX) / 2,
        y: Math.max(minY, Math.min(maxY, cands[0].y)),
        anchor: cands[0].anchor,
      };
    }
    return Object.assign(best, { inside: false });
  }

  function drawTrendConnector(svgEl, grp, a, b, col, opts) {
    if (!a || !b) return null;
    const o = opts || {};
    const ar = fin(a.r) ?? getTrendPuckRadius(a);
    const br = fin(b.r) ?? getTrendPuckRadius(b);
    const minGap = fin(o.minGap) ?? 4;
    const dx = b.px - a.px, dy = b.py - a.py, len = Math.hypot(dx, dy);
    if (!Number.isFinite(len) || len <= ar + br + minGap) return null;
    const ux = dx / len, uy = dy / len;
    const sx = a.px + ux * (ar + 1.2), sy = a.py + uy * (ar + 1.2);
    const ex = b.px - ux * (br + 1.4), ey = b.py - uy * (br + 1.4);
    let target = grp;
    if (o.segClass) {
      const segAttrs = { class: o.segClass };
      if (typeof o.onSegment === "function") {
        segAttrs.tabindex = "0";
        segAttrs.role = "button";
        segAttrs["aria-label"] = typeof o.segAriaLabel === "function"
          ? o.segAriaLabel(a, b)
          : (o.segAriaLabel || `${a.label} to ${b.label} trend`);
      }
      target = svgEl("g", segAttrs);
    }
    if (o.contrastHalo) {
      target.appendChild(svgEl("line", {
        x1: sx, y1: sy, x2: ex, y2: ey, stroke: "var(--bg-surface)",
        "stroke-width": "3.6", "stroke-linecap": "round", "stroke-opacity": "0.92",
        fill: "none", class: o.haloClass || "v9-ts-trend-halo",
      }));
    }
    target.appendChild(svgEl("line", {
      x1: sx, y1: sy, x2: ex, y2: ey, stroke: col,
      "stroke-opacity": o.lineOpacity != null ? String(o.lineOpacity) : "0.52",
      "stroke-width": "1.35", "stroke-dasharray": "2.2 2.2",
      class: o.lineClass || "v9-speed-trend-line",
    }));
    const bx = ex - ux * 5.2, by = ey - uy * 5.2, px = -uy * 2.6, py = ux * 2.6;
    const pts = `${ex.toFixed(1)},${ey.toFixed(1)} ${(bx + px).toFixed(1)},${(by + py).toFixed(1)} ${(bx - px).toFixed(1)},${(by - py).toFixed(1)}`;
    const arrowAttrs = {
      points: pts, fill: col,
      "fill-opacity": o.arrowOpacity != null ? String(o.arrowOpacity) : (b.key === "5h" ? "0.95" : "0.72"),
      class: o.arrowClass || "v9-speed-trend-arrow",
    };
    if (o.arrowStroke) {
      arrowAttrs.stroke = o.arrowStroke;
      arrowAttrs["stroke-width"] = "0.7";
      arrowAttrs["stroke-linejoin"] = "round";
    }
    target.appendChild(svgEl("polygon", arrowAttrs));
    const hitR = fin(o.hitRadius);
    if (hitR != null && hitR > 0) {
      target.appendChild(svgEl("line", {
        x1: sx, y1: sy, x2: ex, y2: ey, stroke: "transparent",
        "stroke-width": String(hitR * 2), "stroke-linecap": "round",
        class: o.hitClass || "v9-ts-trend-hit",
      }));
    }
    if (o.segClass) {
      grp.appendChild(target);
      if (typeof o.onSegment === "function") o.onSegment(target, a, b);
      return target;
    }
    return grp;
  }

  function renderTrendPuck(svgEl, pt, ctx) {
    const c = ctx || {};
    const key = pt.key || "span";
    const r = fin(pt.r) ?? getTrendPuckRadius(pt);
    const col = c.col || "var(--accent-primary)";
    const isDep = Boolean(c.isDep);
    const ringAttrs = {
      cx: pt.px, cy: pt.py, r: String(r), fill: "var(--bg-surface)", "fill-opacity": "0.98",
      stroke: col,
      "stroke-opacity": c.strokeOpacity != null ? String(c.strokeOpacity) : (key === "span" ? "0.72" : (key === "7d" ? "0.86" : "1")),
      "stroke-width": c.strokeWidth != null ? String(c.strokeWidth) : (key === "5h" ? "2.2" : (key === "7d" ? "1.7" : "1.5")),
      class: c.ringClass || ("v9-speed-trend-ring is-" + key + (isDep ? " is-dep" : "")),
      "data-speed-horizon": key,
    };
    if ((key === "span" && !c.solidSpan) || c.dashed || c.isDep) {
      ringAttrs["stroke-dasharray"] = typeof c.dashed === "string" ? c.dashed : "2.5 2";
    }
    const gAttrs = {
      class: c.grpClass || ("v9-speed-trend-stop is-" + key + (isDep ? " is-dep" : "")),
      tabindex: "0", role: "button",
    };
    if (c.dataAttrs && typeof c.dataAttrs === "object") {
      Object.keys(c.dataAttrs).forEach((k) => {
        if (c.dataAttrs[k] != null) gAttrs[k] = String(c.dataAttrs[k]);
      });
    }
    if (c.ariaLabel != null && c.ariaLabel !== "") gAttrs["aria-label"] = String(c.ariaLabel);
    if (pt.clamped && gAttrs["data-clamped"] == null) gAttrs["data-clamped"] = String(pt.clamped);
    const sg = svgEl("g", gAttrs);
    const hitR = fin(c.hitRadius);
    if (hitR != null && hitR > 0) {
      const hitAttrs = { cx: pt.px, cy: pt.py, r: String(Math.max(r, hitR)), fill: "transparent" };
      if (c.hitClass) hitAttrs.class = c.hitClass;
      sg.appendChild(svgEl("circle", hitAttrs));
    }
    sg.appendChild(svgEl("circle", ringAttrs));
    const lp = c.insideOnly
      ? { x: pt.px, y: pt.py, anchor: "middle", inside: true }
      : pickLabelPos(pt, Array.isArray(c.allPts) ? c.allPts : [pt], r, c.bounds);
    const lblBase = c.lblClass || ("v9-speed-trend-lbl is-" + key);
    const txt = svgEl("text", {
      x: lp.x, y: lp.y, "text-anchor": lp.anchor, "dominant-baseline": "central",
      class: lblBase + (lp.inside ? " is-inside" : " is-outside"),
    });
    txt.textContent = String(pt.label == null ? "" : pt.label);
    sg.appendChild(txt);
    return sg;
  }

  function drawSoloHorizonTrend(svgEl, parentG, soloItem, ctx) {
    const stops = buildTrendStops(soloItem, ctx.xKey, ctx.yKey, ctx.opts?.bundle || ctx.bundle || ctx.opts?.data);
    if (!stops.length) return false;
    const col = ctx.col || "var(--accent-primary)", ek = ctx.ek || "", isDep = Boolean(ctx.isDep);
    const title = String(ctx.label || soloItem.label || soloItem.name || ek || "Cohort");
    const grp = svgEl("g", { class: "v9-speed-trend-grp", "data-solo-trend": "1" });
    const minX = Math.min(ctx.x0, ctx.x1), maxX = Math.max(ctx.x0, ctx.x1);
    const minY = Math.min(ctx.y0, ctx.y1), maxY = Math.max(ctx.y0, ctx.y1);
    const pts = stops.map((s) => {
      const rawX = ctx.sx?.(s.x), rawY = ctx.sy?.(s.y);
      if (rawX == null || !Number.isFinite(rawX) || rawY == null || !Number.isFinite(rawY)) return null;
      const px = Math.max(minX, Math.min(maxX, rawX));
      const py = Math.max(minY, Math.min(maxY, rawY));
      const r = getTrendPuckRadius(s);
      const xEdge = rawX < minX ? "low" : (rawX > maxX ? "high" : "");
      const yEdge = rawY > maxY ? "low" : (rawY < minY ? "high" : "");
      return Object.assign({}, s, { px, py, r, clamped: xEdge || yEdge || "" });
    }).filter(Boolean);
    if (!pts.length) return false;
    for (let i = 0; i < pts.length - 1; i += 1) drawTrendConnector(svgEl, grp, pts[i], pts[i + 1], col);
    pts.forEach((pt) => {
      const runsLbl = pt.runs != null ? Math.round(pt.runs) + " runs" : "runs";
      const sg = renderTrendPuck(svgEl, pt, {
        col, isDep, allPts: pts,
        bounds: { x0: ctx.x0, x1: ctx.x1, y0: ctx.y0, y1: ctx.y1 },
        dataAttrs: { "data-solo": "1", "data-speed-horizon": pt.key },
        ariaLabel: title + " " + pt.label + " horizon (" + runsLbl + ")",
      });
      const id = "horizon:" + ctx.view + ":" + (ctx.soloKey || ek) + ":" + pt.key;
      const item = Object.assign({}, soloItem, pt.raw, { _horizon: pt.key, _horizonLabel: pt.label, _mergedKeys: pt.mergedKeys, _horizonRaw: pt.raw });
      const entry = {
        id, kind: "horizon", title: title + " \u00b7 " + pt.label,
        subline: pt.mergedKeys.length > 1 ? "Horizon trend (" + pt.mergedKeys.join(" + ") + ")" : "Horizon trend (" + pt.label + ")",
        item, cohort: soloItem, x: pt.px, y: pt.py, entityKey: ctx.soloKey || ek,
        color: col, deprecated: isDep, plotW: ctx.w, plotH: ctx.h,
      };
      ctx.entries.set(id, entry);
      ctx.bindMark(sg, entry, ctx.hostEl, ctx.opts, ctx.token);
      grp.appendChild(sg);
    });
    parentG.appendChild(grp);
    return true;
  }

  V9.SpeedTrends = {
    PROJ_SWATCH_LIGHT, PROJ_SWATCH_DARK, parseSoloKey, resolveProjectSwatch,
    renderDifficultyDot, applyEffortRingStyle, resolveSpanTag, resolveSpanLetter,
    buildTrendStops, getTrendPuckRadius, pickLabelPos, drawTrendConnector,
    renderTrendPuck, drawSoloHorizonTrend,
  };
})(typeof window !== "undefined" ? window : globalThis);
