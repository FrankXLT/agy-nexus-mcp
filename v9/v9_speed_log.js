/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Log-Scaled Tokens & Equal-Burn Cache Contours */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const LOG_TOK_KEYS = new Set(["tokens", "tok", "tk", "tokens_per_run"]);
  const LOG_SPS_KEYS = new Set(["sps", "sec_per_step", "median_sps"]);
  const LOG_USD_KEYS = new Set(["cu", "cost", "cost_usd", "avg_cost_usd", "median_cost_usd", "cost_per_run"]);
  const CONTOUR_CANDIDATES = Object.freeze([
    1000, 2000, 5000, 10000, 20000, 50000, 100000,
    200000, 500000, 1000000, 2000000, 5000000, 10000000,
  ]);
  const SPS_TICKS = Object.freeze([0.2, 0.25, 0.5, 1, 2, 5, 10, 20, 60, 120, 180, 300, 600]);
  const SPS_EXT_TICKS = Object.freeze([1200, 1800, 3600]);
  const USD_TICKS = Object.freeze([0.0001, 0.0003, 0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30, 100, 300, 1000]);
  const RATE_CONTOUR_CANDIDATES = Object.freeze([0.1, 0.25, 1, 5, 15, 50, 150]);
  const LABEL_GAP = 10;
  const CONTOUR_STEPS = 28;
  const MIN_LOG_LO = 2;
  const MIN_SPS_LOG = Math.log10(0.2);
  const MAX_SPS_LOG = Math.log10(180);
  const MIN_USD_LOG = -4;
  const DEFAULT_DOMAIN = Object.freeze([1000, 100000]);
  const DEFAULT_SPS_DOMAIN = Object.freeze([0.2, 20]);
  const DEFAULT_USD_DOMAIN = Object.freeze([0.001, 1]);

  const fin = (v) => (v != null && typeof v !== "boolean" && (typeof v !== "string" || v.trim() !== "") && Number.isFinite(Number(v)) ? Number(v) : null);
  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  const clamp01 = (v) => { const n = fin(v); return n == null ? 0 : clamp(n, 0, 1); };
  const isLogTokKey = (k) => LOG_TOK_KEYS.has(String(k || "").trim().toLowerCase());
  const isLogSpsKey = (k) => LOG_SPS_KEYS.has(String(k || "").trim().toLowerCase());
  const isLogUsdKey = (k) => LOG_USD_KEYS.has(String(k || "").trim().toLowerCase());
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
    if (a >= 999.5e6) {
      const b = a / 1e9;
      return sign + b.toFixed(2).replace(/\.?0+$/, "") + "B";
    }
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

  function fmtSpsTick(v) {
    const n = fin(v);
    if (n == null || n < 0) return "--";
    return n < 1
      ? (n.toFixed(3).replace(/\.?0+$/, "") || "0") + "s"
      : (n >= 10 || Math.abs(n % 1) < 0.05 ? Math.round(n) + "s" : n.toFixed(1) + "s");
  }

  function posExtent(vals, fallback) {
    const pos = [];
    if (Array.isArray(vals)) {
      for (let i = 0; i < vals.length; i += 1) {
        const n = fin(vals[i]);
        if (n != null && n > 0) pos.push(n);
      }
    }
    const src = pos.length ? pos : fallback;
    let minV = src[0], maxV = src[0];
    for (let i = 1; i < src.length; i += 1) {
      if (src[i] < minV) minV = src[i];
      if (src[i] > maxV) maxV = src[i];
    }
    return { minV, maxV };
  }

  function expandAndTrimTicks(pool, logLo, logHi, minLog, preferDecade) {
    let lo = logLo, hi = logHi;
    let ticks = pool.filter((t) => { const lt = Math.log10(t); return lt >= lo - 1e-9 && lt <= hi + 1e-9; });
    if (ticks.length < 2) {
      let prevIdx = -1, nextIdx = pool.length;
      for (let i = 0; i < pool.length; i += 1) {
        const lt = Math.log10(pool[i]);
        if (lt < lo - 1e-9) prevIdx = i;
        else if (lt > hi + 1e-9 && nextIdx === pool.length) nextIdx = i;
      }
      while (ticks.length < 2 && (prevIdx >= 0 || nextIdx < pool.length)) {
        const dPrev = prevIdx >= 0 ? lo - Math.log10(pool[prevIdx]) : Infinity;
        const dNext = nextIdx < pool.length ? Math.log10(pool[nextIdx]) - hi : Infinity;
        if (prevIdx >= 0 && dPrev <= dNext) {
          ticks.unshift(pool[prevIdx]);
          lo = Math.max(minLog, Math.min(lo, Math.log10(pool[prevIdx])));
          prevIdx -= 1;
        } else {
          ticks.push(pool[nextIdx]);
          hi = Math.max(hi, Math.log10(pool[nextIdx]));
          nextIdx += 1;
        }
      }
    }
    if (preferDecade && ticks.length > 6) {
      const dec = ticks.filter((t) => { const lt = Math.log10(t); return Math.abs(lt - Math.round(lt)) < 1e-6; });
      if (dec.length >= 2) ticks = dec;
    }
    while (ticks.length > 6) {
      let dropIdx = 1, bestSpan = Infinity;
      for (let i = 1; i < ticks.length - 1; i += 1) {
        const span = Math.log10(ticks[i + 1]) - Math.log10(ticks[i - 1]);
        if (span <= bestSpan) { bestSpan = span; dropIdx = i; }
      }
      ticks.splice(dropIdx, 1);
    }
    return { ticks, logLo: lo, logHi: hi };
  }

  function computeSpsLogDomain(vals) {
    const { minV, maxV } = posExtent(vals, DEFAULT_SPS_DOMAIN);
    const rawLo = Math.max(MIN_SPS_LOG, Math.log10(minV));
    const rawHi = Math.max(rawLo, Math.log10(maxV));
    const pad = Math.max(0.08, (rawHi - rawLo) * 0.08);
    const hiCap = maxV > 180 ? Math.log10(maxV) + pad : MAX_SPS_LOG;
    const baseLo = Math.max(MIN_SPS_LOG, rawLo - pad);
    const baseHi = Math.min(hiCap, Math.max(baseLo + 0.08, rawHi + pad));
    const pool = maxV > 600 ? SPS_TICKS.concat(SPS_EXT_TICKS) : SPS_TICKS;
    const { ticks, logLo, logHi } = expandAndTrimTicks(pool, baseLo, baseHi, MIN_SPS_LOG, false);
    const lo = Math.pow(10, logLo), hi = Math.pow(10, logHi);
    const denom = Math.max(logHi - logLo, 1e-9);
    const sy = (val, y0, y1) => {
      const n = fin(val), a = fin(y0), b = fin(y1);
      if (n == null || n <= 0 || a == null || b == null) return null;
      const top = Math.min(a, b), bot = Math.max(a, b);
      return top + (1 - (Math.log10(n) - logLo) / denom) * (bot - top);
    };
    return { lo, hi, logLo, logHi, ticks, sy };
  }

  function fmtUsdTick(v) {
    const n = fin(v);
    if (n == null) return "--";
    if (n === 0) return "$0";
    const sign = n < 0 ? "-" : "", a = Math.abs(n);
    if (a >= 1) return sign + "$" + (Math.abs(a - Math.round(a)) < 1e-6 ? Math.round(a) : a.toFixed(2).replace(/\.00$/, ""));
    if (a >= 0.01) return sign + "$" + a.toFixed(2);
    if (a >= 0.001) return sign + "$" + a.toFixed(3);
    if (a >= 0.0001) return sign + "$" + a.toFixed(4);
    return (n < 0 ? "-<" : "<") + "$0.0001";
  }

  function fmtUsdCompact(v) {
    const n = fin(v);
    if (n == null) return "--";
    if (n === 0) return "$0";
    const sign = n < 0 ? "-" : "", a = Math.abs(n);
    if (a < 0.0001) return (n < 0 ? "-<" : "<") + "$0.0001";
    if (a < 0.01) return sign + "$" + a.toFixed(4);
    if (a < 1) return sign + "$" + a.toFixed(3);
    if (a < 100) return sign + "$" + a.toFixed(2);
    return sign + "$" + (a >= 1000 ? Math.round(a).toLocaleString("en-US") : a.toFixed(1).replace(/\.0$/, ""));
  }

  function fmtRatePer1m(r) {
    const n = fin(r);
    if (n == null || n < 0) return "--";
    if (n >= 1) return "$" + (Math.abs(n - Math.round(n)) < 1e-6 ? Math.round(n) : n.toFixed(2).replace(/\.?0+$/, "")) + "/1M";
    return "$" + n.toFixed(2) + "/1M";
  }

  function buildUsdPool(logLo, logHi) {
    if (logLo >= MIN_USD_LOG && logHi <= 3) return USD_TICKS;
    const out = [], e0 = Math.max(MIN_USD_LOG, Math.floor(logLo) - 1), e1 = Math.ceil(logHi) + 1;
    for (let e = e0; e <= e1; e += 1) {
      const b = Math.pow(10, e);
      out.push(Number((1 * b).toPrecision(2)), Number((3 * b).toPrecision(2)));
    }
    return out.filter((t) => t >= 0.0001);
  }

  function computeUsdLogDomain(vals) {
    const { minV, maxV } = posExtent(vals, DEFAULT_USD_DOMAIN);
    const rawLo = Math.log10(minV), rawHi = Math.max(rawLo, Math.log10(maxV));
    const pad = Math.max(0.12, (rawHi - rawLo) * 0.08);
    const baseLo = Math.max(MIN_USD_LOG, rawLo - pad), baseHi = Math.max(baseLo + 0.12, rawHi + pad);
    const { ticks, logLo, logHi } = expandAndTrimTicks(buildUsdPool(baseLo, baseHi), baseLo, baseHi, MIN_USD_LOG, true);
    const lo = Math.pow(10, logLo), hi = Math.pow(10, logHi);
    const denom = Math.max(logHi - logLo, 1e-9);
    const sx = (val, x0, x1) => {
      const n = fin(val), a = fin(x0), b = fin(x1);
      if (n == null || n <= 0 || a == null || b == null) return null;
      const left = Math.min(a, b), right = Math.max(a, b);
      return left + ((Math.log10(n) - logLo) / denom) * (right - left);
    };
    const sy = (val, y0, y1) => {
      const n = fin(val), a = fin(y0), b = fin(y1);
      if (n == null || n <= 0 || a == null || b == null) return null;
      const top = Math.min(a, b), bot = Math.max(a, b);
      return top + (1 - (Math.log10(n) - logLo) / denom) * (bot - top);
    };
    return { lo, hi, logLo, logHi, ticks, mapX: sx, sx, sy };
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
    const topLo = lo * 1.04, topHi = hi * 0.99;
    const topExit = CONTOUR_CANDIDATES.filter((e) => {
      const topTok = e * 10;
      return topTok >= topLo && topTok <= topHi && curveSpansPlot(e, lo, hi, domSpan);
    });
    if (topExit.length) return selectEvenLogLevels(topExit, 3);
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

  function placeTopLabel(text, topX, x0, x1, placed, minGap) {
    const plotL = x0 + 4, plotR = x1 - 4;
    if (!(plotR > plotL)) return null;
    const estW = text.length * 6.2 + 4;
    if (estW > plotR - plotL) return null;
    const half = estW / 2;
    let anchor = "middle", lx = clamp(topX, plotL, plotR), left = lx - half, right = lx + half;
    if (left < plotL) { anchor = "start"; lx = plotL; left = plotL; right = plotL + estW; }
    else if (right > plotR) { anchor = "end"; lx = plotR; right = plotR; left = plotR - estW; }
    const center = (left + right) / 2, gap = minGap != null ? minGap : 0;
    if (placed.some((p) => (gap > 0 && Math.abs(center - p.center) < gap) || (left < p.right + LABEL_GAP && right + LABEL_GAP > p.left))) return null;
    const span = { x: lx, center, anchor, left, right };
    placed.push(span);
    return span;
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
    const isNarrow = ctx.isNarrow != null ? Boolean(ctx.isNarrow) : (fin(ctx.w) != null ? fin(ctx.w) : x1 + 20) < 560;
    const labelY = y0 - 7, layer = mk("g", { class: "v9-speed-contour-layer", "aria-hidden": "true" });
    const placed = [];
    let drawn = 0;
    for (let li = 0; li < levels.length; li += 1) {
      const E = levels[li], topTok = E * 10;
      const tStart = Math.max(loTok, E), tEnd = Math.min(hiTok, topTok);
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
      if (topTok >= loTok && topTok <= hiTok) {
        const topX = fin(ctx.sx(topTok, x0, x1));
        if (topX != null) {
          const text = fmtTokCompact(E) + (isNarrow ? " eq" : " uncached eq");
          const lp = placeTopLabel(text, clamp(topX, x0, x1), x0, x1, placed);
          if (lp) {
            const lbl = mk("text", { class: "v9-speed-contour-lbl", x: lp.x.toFixed(1), y: labelY.toFixed(1), "text-anchor": lp.anchor });
            lbl.textContent = text;
            layer.appendChild(lbl);
          }
        }
      }
    }
    if (!drawn) return null;
    svgEl.appendChild(layer);
    return layer;
  }

  function clipRateLine(rate, loTok, hiTok, loUsd, hiUsd, sx, sy, x0, x1, y0, y1) {
    const ratio = rate / 1e6, hits = [], eps = 1e-9;
    const addHit = (tok, usd, isTop) => {
      const px = fin(sx(tok, x0, x1)), py = fin(sy(usd, y0, y1));
      if (px == null || py == null) return;
      const cx = clamp(px, x0, x1), cy = clamp(py, y0, y1);
      for (let i = 0; i < hits.length; i += 1) {
        if (Math.hypot(hits[i].x - cx, hits[i].y - cy) < 0.5) { if (isTop) hits[i].isTop = true; return; }
      }
      hits.push({ x: cx, y: cy, isTop });
    };
    const uL = loTok * ratio, uR = hiTok * ratio, tB = loUsd / ratio, tT = hiUsd / ratio;
    if (uL >= loUsd * (1 - eps) && uL <= hiUsd * (1 + eps)) addHit(loTok, clamp(uL, loUsd, hiUsd), false);
    if (uR >= loUsd * (1 - eps) && uR <= hiUsd * (1 + eps)) addHit(hiTok, clamp(uR, loUsd, hiUsd), false);
    if (tB >= loTok * (1 - eps) && tB <= hiTok * (1 + eps)) addHit(clamp(tB, loTok, hiTok), loUsd, false);
    if (tT >= loTok * (1 - eps) && tT <= hiTok * (1 + eps)) addHit(clamp(tT, loTok, hiTok), hiUsd, true);
    if (hits.length < 2 || Math.hypot(hits[1].x - hits[0].x, hits[1].y - hits[0].y) < 1) return null;
    const topHit = hits.find((h) => h.isTop);
    return { x1: hits[0].x, y1: hits[0].y, x2: hits[1].x, y2: hits[1].y, topX: topHit ? topHit.x : null };
  }

  function renderRatePer1mContours(svgEl, opts) {
    if (!svgEl || !opts || typeof opts.sx !== "function" || typeof opts.sy !== "function") return null;
    const x0 = fin(opts.x0), x1 = fin(opts.x1), y0 = fin(opts.y0), y1 = fin(opts.y1);
    const loTok = fin(opts.loTok), hiTok = fin(opts.hiTok), loUsd = fin(opts.loUsd), hiUsd = fin(opts.hiUsd);
    if (x0 == null || x1 == null || y0 == null || y1 == null || !(x1 > x0 && y1 > y0)) return null;
    if (loTok == null || hiTok == null || loUsd == null || hiUsd == null || !(loTok > 0 && hiTok > loTok && loUsd > 0 && hiUsd > loUsd)) return null;
    const mk = typeof opts.svgCreate === "function" ? opts.svgCreate : defaultSvgCreate;
    const isNarrow = opts.isNarrow != null ? Boolean(opts.isNarrow) : (fin(opts.w) != null ? fin(opts.w) : x1 + 20) < 560;
    const minGap = isNarrow ? 44 : 58, labelY = y0 - 7, placed = [];
    const layer = mk("g", { class: "v9-speed-contour-layer", "aria-hidden": "true" });
    let drawn = 0;
    for (let i = 0; i < RATE_CONTOUR_CANDIDATES.length; i += 1) {
      const rate = RATE_CONTOUR_CANDIDATES[i];
      const seg = clipRateLine(rate, loTok, hiTok, loUsd, hiUsd, opts.sx, opts.sy, x0, x1, y0, y1);
      if (!seg) continue;
      layer.appendChild(mk("line", { class: "v9-speed-contour v9-speed-contour-line", x1: seg.x1.toFixed(1), y1: seg.y1.toFixed(1), x2: seg.x2.toFixed(1), y2: seg.y2.toFixed(1) }));
      drawn += 1;
      if (seg.topX != null) {
        const text = fmtRatePer1m(rate);
        const lp = placeTopLabel(text, clamp(seg.topX, x0, x1), x0, x1, placed, minGap);
        if (lp) {
          const lbl = mk("text", { class: "v9-speed-contour-lbl", x: lp.x.toFixed(1), y: labelY.toFixed(1), "text-anchor": lp.anchor });
          lbl.textContent = text;
          layer.appendChild(lbl);
        }
      }
    }
    if (!drawn) return null;
    svgEl.appendChild(layer);
    return layer;
  }

  const api = Object.freeze({
    isLogTokKey, isLogSpsKey, isLogUsdKey, isCacheTokView, clamp01, effectiveUncachedLoad,
    fmtTokCompact, fmtSpsTick, fmtUsdTick, fmtUsdCompact, fmtRatePer1m,
    USD_TICKS, RATE_CONTOUR_CANDIDATES,
    computeLogDomain, computeSpsLogDomain, computeUsdLogDomain,
    pickContourLevels, renderEqualBurnContours, renderRatePer1mContours,
  });

  V9.SpeedLog = api;
  root.V9SpeedLog = api;
})(typeof window !== "undefined" ? window : globalThis);
