/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Log-Scaled Tokens & Equal-Burn Cache Contours */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const LOG_TOK_KEYS = new Set(["tokens", "tok", "tk", "tokens_per_run"]);
  const CONTOUR_CANDIDATES = Object.freeze([
    1000, 2000, 5000, 10000, 20000, 50000, 100000,
    200000, 500000, 1000000, 2000000, 5000000, 10000000,
  ]);
  const LABEL_FRACS = Object.freeze([0.62, 0.5, 0.74, 0.36, 0.84, 0.22, 0.92, 0.12]);
  const CONTOUR_STEPS = 28;
  const MIN_LOG_LO = 2;
  const DEFAULT_DOMAIN = Object.freeze([1000, 100000]);

  const fin = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  const clamp01 = (v) => { const n = fin(v); return n == null ? 0 : clamp(n, 0, 1); };
  const isLogTokKey = (k) => LOG_TOK_KEYS.has(String(k || "").trim().toLowerCase());
  const isCacheTokView = (xKey, yKey, _preset) => isLogTokKey(xKey) && String(yKey || "").toLowerCase() === "cache";

  function effectiveUncachedLoad(tokens, cachePct) {
    const t = fin(tokens);
    if (t == null || t <= 0) return 0;
    const c = fin(cachePct), eff = t * ((10 - 9 * clamp01((c != null ? c : 0) / 100)) / 10);
    return Number.isFinite(eff) && eff > 0 ? eff : 0;
  }

  function fmtTokCompact(v) {
    const n = fin(v);
    if (n == null) return "--";
    const sign = n < 0 ? "-" : "";
    const a = Math.abs(n);
    if (a >= 999500) {
      const m = a / 1e6;
      return sign + (m < 10 ? m.toFixed(1).replace(/\.0$/, "") : String(Math.round(m))) + "M";
    }
    if (a >= 1e3) {
      const k = a / 1e3;
      return sign + (a < 1e4 ? k.toFixed(1).replace(/\.0$/, "") : String(Math.round(k))) + "k";
    }
    return sign + String(Math.round(a));
  }

  function buildLogCandidates(minExp, maxExp, mults) {
    const out = [];
    for (let e = minExp; e <= maxExp; e += 1) {
      const base = Math.pow(10, e);
      for (let i = 0; i < mults.length; i += 1) {
        const val = Math.round(mults[i] * base);
        if (val >= 100) out.push(val);
      }
    }
    return out;
  }

  function computeLogDomain(vals) {
    const pos = [];
    if (Array.isArray(vals)) {
      for (let i = 0; i < vals.length; i += 1) {
        const n = fin(vals[i]);
        if (n != null && n > 0) pos.push(n);
      }
    }
    const src = pos.length ? pos : DEFAULT_DOMAIN;
    let minV = src[0], maxV = src[0];
    for (let i = 1; i < src.length; i += 1) {
      if (src[i] < minV) minV = src[i];
      if (src[i] > maxV) maxV = src[i];
    }
    const rawLo = Math.max(MIN_LOG_LO, Math.log10(minV));
    const rawHi = Math.max(rawLo, Math.log10(maxV));
    const pad = Math.max(0.12, (rawHi - rawLo) * 0.08);
    let logLo = Math.max(MIN_LOG_LO, rawLo - pad);
    let logHi = Math.max(logLo + 0.12, rawHi + pad);

    const mults = logHi - logLo < 1.4 ? [1, 2, 5] : [1, 3];
    const cands = buildLogCandidates(Math.max(MIN_LOG_LO, Math.floor(logLo) - 1), Math.ceil(logHi) + 1, mults);
    let ticks = cands.filter((t) => { const lt = Math.log10(t); return lt >= logLo - 1e-9 && lt <= logHi + 1e-9; });

    if (ticks.length < 2) {
      let prev = null, next = null;
      for (let i = 0; i < cands.length; i += 1) {
        const lt = Math.log10(cands[i]);
        if (lt < logLo - 1e-9) prev = cands[i];
        else if (lt > logHi + 1e-9 && next == null) next = cands[i];
      }
      if (prev != null && prev >= 100) {
        ticks.unshift(prev);
        logLo = Math.max(MIN_LOG_LO, Math.min(logLo, Math.log10(prev)));
      }
      if (next != null) {
        ticks.push(next);
        logHi = Math.max(logHi, Math.log10(next));
      }
    }

    if (ticks.length > 6) {
      const dec = ticks.filter((t) => { const lt = Math.log10(t); return Math.abs(lt - Math.round(lt)) < 1e-6; });
      if (dec.length >= 2) ticks = dec;
    }
    if (ticks.length > 6) {
      const step = Math.ceil((ticks.length - 1) / 5);
      const slim = [];
      for (let i = 0; i < ticks.length; i += step) slim.push(ticks[i]);
      ticks = slim;
    }

    const lo = Math.pow(10, logLo), hi = Math.pow(10, logHi);
    const denom = Math.max(logHi - logLo, 1e-9);
    const sx = (val, x0, x1) => {
      const n = fin(val), a = fin(x0), b = fin(x1);
      if (n == null || n <= 0 || a == null || b == null) return null;
      return clamp(a + ((Math.log10(n) - logLo) / denom) * (b - a), Math.min(a, b), Math.max(a, b));
    };
    return { lo, hi, logLo, logHi, ticks, sx };
  }

  function curveSpansPlot(level, loTok, hiTok, domLogSpan) {
    const t0 = Math.max(loTok, level), t1 = Math.min(hiTok, level * 10);
    if (!(t1 > t0)) return false;
    const c0 = clamp01((1 - level / t0) / 0.9);
    const c1 = clamp01((1 - level / t1) / 0.9);
    return Math.abs(c1 - c0) >= 0.08 || Math.log10(t1) - Math.log10(t0) >= Math.max(0.05, domLogSpan * 0.08);
  }

  function selectEvenLogLevels(list, count) {
    if (list.length <= count) return list.slice();
    const minL = Math.log10(list[0]);
    const span = Math.log10(list[list.length - 1]) - minL;
    const fracs = list.length >= 6 ? [0.22, 0.5, 0.78] : [0, 0.5, 1];
    const used = new Set(), picked = [];
    for (let f = 0; f < fracs.length && picked.length < count; f += 1) {
      const target = minL + fracs[f] * span;
      let bestIdx = -1, bestDist = Infinity;
      for (let i = 0; i < list.length; i += 1) {
        if (used.has(i)) continue;
        const d = Math.abs(Math.log10(list[i]) - target);
        if (d < bestDist) { bestDist = d; bestIdx = i; }
      }
      if (bestIdx >= 0) { used.add(bestIdx); picked.push(list[bestIdx]); }
    }
    return picked.sort((a, b) => a - b);
  }

  function pickContourLevels(loTok, hiTok) {
    const lo = fin(loTok), hi = fin(hiTok);
    if (lo == null || hi == null || lo <= 0 || hi <= lo) return [];
    const domSpan = Math.log10(hi) - Math.log10(lo);
    const effLo = lo * 0.25, effHi = hi * 0.7;
    const preferred = CONTOUR_CANDIDATES.filter((e) => e >= effLo && e <= effHi && curveSpansPlot(e, lo, hi, domSpan));
    const pool = preferred.length >= 2
      ? preferred
      : CONTOUR_CANDIDATES.filter((e) => e > lo * 0.1 && e < hi && curveSpansPlot(e, lo, hi, domSpan));
    return pool.length ? selectEvenLogLevels(pool, 3) : [];
  }

  function defaultSvgCreate(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      const keys = Object.keys(attrs);
      for (let i = 0; i < keys.length; i += 1) {
        if (attrs[keys[i]] != null) node.setAttribute(keys[i], String(attrs[keys[i]]));
      }
    }
    return node;
  }

  function pickLabelPoint(pts, bounds, placed) {
    const minX = bounds.x0 + 6, maxX = Math.max(minX, bounds.x1 - 104);
    const minY = bounds.y0 + 14, maxY = Math.max(minY, bounds.y1 - 8);
    for (let i = 0; i < LABEL_FRACS.length; i += 1) {
      const pt = pts[clamp(Math.round((pts.length - 1) * LABEL_FRACS[i]), 0, pts.length - 1)];
      const lx = clamp(pt.x + 3, minX, maxX);
      const ly = clamp(pt.y - 4, minY, maxY);
      if (!placed.some((p) => Math.abs(lx - p.x) < 108 && Math.abs(ly - p.y) < 14)) return { x: lx, y: ly };
    }
    return null;
  }

  function renderEqualBurnContours(svgEl, ctx) {
    if (!svgEl || !ctx || typeof ctx.sx !== "function" || typeof ctx.sy !== "function") return null;
    const x0 = fin(ctx.x0), x1 = fin(ctx.x1), y0 = fin(ctx.y0), y1 = fin(ctx.y1);
    const loTok = fin(ctx.loTok), hiTok = fin(ctx.hiTok);
    if (x0 == null || x1 == null || y0 == null || y1 == null || !(x1 > x0 && y1 > y0)) return null;
    if (loTok == null || hiTok == null || !(loTok > 0 && hiTok > loTok)) return null;
    const levels = pickContourLevels(loTok, hiTok);
    if (!levels.length) return null;

    const mk = typeof ctx.svgCreate === "function" ? ctx.svgCreate : defaultSvgCreate;
    const layer = mk("g", { class: "v9-speed-contour-layer", "aria-hidden": "true" });
    const placed = [], bounds = { x0, x1, y0, y1 };
    let drawn = 0;

    for (let li = 0; li < levels.length; li += 1) {
      const E = levels[li];
      const tStart = Math.max(loTok, E), tEnd = Math.min(hiTok, E * 10);
      if (!(tEnd > tStart)) continue;
      const logA = Math.log10(tStart), logB = Math.log10(tEnd), pts = [];
      for (let s = 0; s <= CONTOUR_STEPS; s += 1) {
        const tok = Math.pow(10, logA + (logB - logA) * (s / CONTOUR_STEPS));
        const pct = clamp((1 - E / tok) / 0.9, 0, 1) * 100;
        const rx = fin(ctx.sx(tok, x0, x1)), ry = fin(ctx.sy(pct, y0, y1));
        if (rx != null && ry != null) pts.push({ x: clamp(rx, x0, x1), y: clamp(ry, y0, y1) });
      }
      if (pts.length < 2) continue;
      let d = "M" + pts[0].x.toFixed(1) + "," + pts[0].y.toFixed(1);
      for (let i = 1; i < pts.length; i += 1) d += "L" + pts[i].x.toFixed(1) + "," + pts[i].y.toFixed(1);
      layer.appendChild(mk("path", { class: "v9-speed-contour", d }));
      drawn += 1;
      const lp = pickLabelPoint(pts, bounds, placed);
      if (lp) {
        placed.push(lp);
        const lbl = mk("text", { class: "v9-speed-contour-lbl", x: lp.x.toFixed(1), y: lp.y.toFixed(1) });
        lbl.textContent = fmtTokCompact(E) + " uncached eq";
        layer.appendChild(lbl);
      }
    }
    if (!drawn) return null;
    svgEl.appendChild(layer);
    return layer;
  }

  const api = Object.freeze({
    isLogTokKey,
    isCacheTokView,
    clamp01,
    effectiveUncachedLoad,
    fmtTokCompact,
    computeLogDomain,
    pickContourLevels,
    renderEqualBurnContours,
  });

  V9.SpeedLog = api;
  root.V9SpeedLog = api;
})(typeof window !== "undefined" ? window : globalThis);
