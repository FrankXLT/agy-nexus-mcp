/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Difficulty & Pace Log-Log Scales, Iso-Duration Contours & Routing Fit */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const STEPS_DOMAIN = Object.freeze([1, 600]);
  const STEPS_TICKS = Object.freeze([1, 2, 5, 10, 20, 50, 100, 200, 500]);
  const SPS_DIFF_DOMAIN = Object.freeze([0.2, 60]);
  const SPS_DIFF_TICKS = Object.freeze([0.2, 0.5, 1, 2, 5, 10, 20, 30, 60]);
  const ISO_DURATION_CONTOURS = Object.freeze([
    Object.freeze({ sec: 30, label: "30s" }),
    Object.freeze({ sec: 120, label: "2m" }),
    Object.freeze({ sec: 600, label: "10m" }),
    Object.freeze({ sec: 1800, label: "30m" }),
  ]);

  const PILL_HEIGHT = 14, PILL_GAP = 6, PILL_MIN_W = 24, PILL_CHAR_W = 6.2, PILL_PAD_X = 8;
  const EDGE_EPS = 1e-9;
  const FLAGSHIP_RE = /(?:^|[^a-z0-9])(carbon|opus|sonnet|argon|pro)(?:$|[^a-z0-9])/;
  const NON_FLAGSHIP_RE = /(?:^|[^a-z0-9])(hydrogen|helium|flash|lite|nano|mini|low|haiku)(?:$|[^a-z0-9])/;

  const fin = (v) => (v != null && typeof v !== "boolean" && (typeof v !== "string" || v.trim() !== "") && Number.isFinite(Number(v)) ? Number(v) : null);
  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);

  function isDifficultyPaceView(view) {
    return Boolean(view && (view.xKey === "steps" || view.id === "pace"));
  }

  function isLogStepsKey(key) {
    const k = String(key || "").trim().toLowerCase();
    return k === "steps" || k === "avg_steps";
  }

  function formatStepsTick(v) {
    const n = fin(v);
    return n == null ? "--" : String(Math.round(n));
  }

  function formatSpsTick(v) {
    const n = fin(v);
    if (n == null || n < 0) return "--";
    if (n < 1) return (n.toFixed(3).replace(/\.?0+$/, "") || "0") + "s";
    if (n >= 10 || Math.abs(n - Math.round(n)) < 0.05) return Math.round(n) + "s";
    return n.toFixed(1).replace(/\.0$/, "") + "s";
  }

  function formatSpsVal(v) {
    const n = fin(v);
    if (n == null || n <= 0) return "\u2014";
    return (n < 9.9995 ? n.toFixed(3) : n.toFixed(1)) + "s";
  }

  function formatDurationSec(sec) {
    const n = fin(sec);
    if (n == null || n <= 0) return "--";
    const total = Math.round(n);
    if (total <= 0) return "<1s";
    if (total < 60) return total + "s";
    if (total < 3600) {
      const m = Math.floor(total / 60), s = total % 60;
      return s > 0 ? m + "m " + String(s).padStart(2, "0") + "s" : m + "m";
    }
    const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60);
    return h + "h " + String(m).padStart(2, "0") + "m";
  }

  function buildStepsXScale(x0, x1) {
    const a = fin(x0) != null ? fin(x0) : 0;
    const b = fin(x1) != null ? fin(x1) : 0;
    const minPx = Math.min(a, b), maxPx = Math.max(a, b);
    const lo = STEPS_DOMAIN[0], hi = STEPS_DOMAIN[1];
    const logLo = Math.log10(lo), logHi = Math.log10(hi);
    const denom = Math.max(logHi - logLo, EDGE_EPS);

    function clampX(v) {
      if (v === Infinity || (typeof v === "string" && v.trim() === "Infinity") || (v != null && typeof v !== "boolean" && Number(v) === Infinity)) return { x: b, value: hi, edge: "high", clampedLow: false, clampedHigh: true };
      const n = fin(v);
      if (n == null || n < lo) return { x: a, value: lo, edge: "low", clampedLow: true, clampedHigh: false };
      if (n > hi) return { x: b, value: hi, edge: "high", clampedLow: false, clampedHigh: true };
      const x = clamp(a + ((Math.log10(n) - logLo) / denom) * (b - a), minPx, maxPx);
      return { x: Number.isFinite(x) ? x : a, value: n, edge: null, clampedLow: false, clampedHigh: false };
    }

    const xPos = (v) => clampX(v).x;
    return { x0: a, x1: b, domain: STEPS_DOMAIN, ticks: STEPS_TICKS, logLo, logHi, formatTick: formatStepsTick, clampX, clampXPos: xPos, xPos };
  }

  function buildDifficultyYScale(y0, y1) {
    const a = fin(y0) != null ? fin(y0) : 0;
    const b = fin(y1) != null ? fin(y1) : 0;
    const minPx = Math.min(a, b), maxPx = Math.max(a, b);
    const lo = SPS_DIFF_DOMAIN[0], hi = SPS_DIFF_DOMAIN[1];
    const logLo = Math.log10(lo), logHi = Math.log10(hi);
    const denom = Math.max(logHi - logLo, EDGE_EPS);

    function clampY(v) {
      if (v === Infinity || (typeof v === "string" && v.trim() === "Infinity") || (v != null && typeof v !== "boolean" && Number(v) === Infinity)) return { y: a, value: hi, edge: "high", clampedLow: false, clampedHigh: true };
      const n = fin(v);
      if (n == null || n < lo) return { y: b, value: lo, edge: "low", clampedLow: true, clampedHigh: false };
      if (n > hi) return { y: a, value: hi, edge: "high", clampedLow: false, clampedHigh: true };
      const y = clamp(b + ((Math.log10(n) - logLo) / denom) * (a - b), minPx, maxPx);
      return { y: Number.isFinite(y) ? y : b, value: n, edge: null, clampedLow: false, clampedHigh: false };
    }

    const yPos = (v) => clampY(v).y;
    return { y0: a, y1: b, domain: SPS_DIFF_DOMAIN, ticks: SPS_DIFF_TICKS, logLo, logHi, formatTick: formatSpsTick, clampY, clampYPos: yPos, yPos };
  }

  function resolveBounds(xScale, yScale, bounds) {
    const bx0 = bounds && fin(bounds.x0) != null ? fin(bounds.x0) : (xScale ? fin(xScale.x0) : null);
    const bx1 = bounds && fin(bounds.x1) != null ? fin(bounds.x1) : (xScale ? fin(xScale.x1) : null);
    const by0 = bounds && fin(bounds.y0) != null ? fin(bounds.y0) : (yScale ? fin(yScale.y0) : null);
    const by1 = bounds && fin(bounds.y1) != null ? fin(bounds.y1) : (yScale ? fin(yScale.y1) : null);
    if (bx0 == null || bx1 == null || by0 == null || by1 == null) return null;
    const left = Math.min(bx0, bx1), right = Math.max(bx0, bx1);
    const top = Math.min(by0, by1), bottom = Math.max(by0, by1);
    return right > left && bottom > top ? { left, right, top, bottom } : null;
  }

  function validDomain(scale, fallback) {
    const d = scale && Array.isArray(scale.domain) && scale.domain.length === 2 ? scale.domain : fallback;
    const lo = fin(d[0]), hi = fin(d[1]);
    return lo != null && hi != null && lo > 0 && hi > lo ? [lo, hi] : null;
  }

  function computeIsoSegment(sec, xScale, yScale, bounds) {
    const s = fin(sec);
    if (s == null || s <= 0 || !xScale || !yScale) return null;
    if (typeof xScale.xPos !== "function" || typeof yScale.yPos !== "function") return null;
    const rect = resolveBounds(xScale, yScale, bounds);
    const xDom = validDomain(xScale, STEPS_DOMAIN);
    const yDom = validDomain(yScale, SPS_DIFF_DOMAIN);
    if (!rect || !xDom || !yDom) return null;

    const [xLo, xHi] = xDom, [yLo, yHi] = yDom;
    const hits = [];
    const addHit = (steps, sps, edge) => {
      const px = fin(xScale.xPos(steps)), py = fin(yScale.yPos(sps));
      if (px == null || py == null) return;
      const cx = clamp(px, rect.left, rect.right), cy = clamp(py, rect.top, rect.bottom);
      for (let i = 0; i < hits.length; i += 1) {
        if (Math.hypot(hits[i].x - cx, hits[i].y - cy) < 0.5) {
          if (edge === "top" || (edge === "left" && hits[i].edge !== "top")) hits[i].edge = edge;
          return;
        }
      }
      hits.push({ x: cx, y: cy, steps, sps, edge });
    };

    const spsL = s / xLo, spsR = s / xHi, stT = s / yHi, stB = s / yLo;
    if (spsL >= yLo * (1 - EDGE_EPS) && spsL <= yHi * (1 + EDGE_EPS)) addHit(xLo, clamp(spsL, yLo, yHi), "left");
    if (stT >= xLo * (1 - EDGE_EPS) && stT <= xHi * (1 + EDGE_EPS)) addHit(clamp(stT, xLo, xHi), yHi, "top");
    if (stB >= xLo * (1 - EDGE_EPS) && stB <= xHi * (1 + EDGE_EPS)) addHit(clamp(stB, xLo, xHi), yLo, "bottom");
    if (spsR >= yLo * (1 - EDGE_EPS) && spsR <= yHi * (1 + EDGE_EPS)) addHit(xHi, clamp(spsR, yLo, yHi), "right");

    if (hits.length < 2) return null;
    hits.sort((a, b) => (Math.abs(a.x - b.x) > 0.5 ? a.x - b.x : a.y - b.y));
    const entry = hits[0], exit = hits[hits.length - 1];
    if (Math.hypot(exit.x - entry.x, exit.y - entry.y) < 1) return null;
    return {
      sec: s, x1: entry.x, y1: entry.y, x2: exit.x, y2: exit.y,
      entryEdge: entry.edge, exitEdge: exit.edge,
      entrySteps: entry.steps, entrySps: entry.sps, exitSteps: exit.steps, exitSps: exit.sps,
    };
  }

  function makeSvgCreator(svgEl, opts) {
    if (opts && typeof opts.svgCreate === "function") return opts.svgCreate;
    const doc = (svgEl && svgEl.ownerDocument) || (typeof document !== "undefined" ? document : null);
    return (tag, attrs) => {
      if (!doc || typeof doc.createElementNS !== "function") return null;
      const node = doc.createElementNS(SVG_NS, tag);
      if (attrs) {
        const keys = Object.keys(attrs);
        for (let i = 0; i < keys.length; i += 1) {
          if (attrs[keys[i]] != null) node.setAttribute(keys[i], String(attrs[keys[i]]));
        }
      }
      return node;
    };
  }

  function layoutAxisPills(items, minPos, maxPos, posKey, sizeKey) {
    if (!items.length) return;
    items.sort((a, b) => a[posKey] - b[posKey]);
    for (let i = 1; i < items.length; i += 1) {
      const floor = items[i - 1][posKey] + items[i - 1][sizeKey] + PILL_GAP;
      if (items[i][posKey] < floor) items[i][posKey] = floor;
    }
    const last = items[items.length - 1];
    if (last[posKey] + last[sizeKey] > maxPos) {
      last[posKey] = Math.max(minPos, maxPos - last[sizeKey]);
      for (let i = items.length - 2; i >= 0; i -= 1) {
        const ceil = items[i + 1][posKey] - items[i][sizeKey] - PILL_GAP;
        if (items[i][posKey] > ceil) items[i][posKey] = Math.max(minPos, ceil);
      }
    }
    for (let i = 0; i < items.length; i += 1) {
      items[i][posKey] = clamp(items[i][posKey], minPos, Math.max(minPos, maxPos - items[i][sizeKey]));
    }
  }

  function placeContourPill(seg, label, rect, topPillY, leftMinY) {
    const w = Math.max(PILL_MIN_W, Math.ceil(label.length * PILL_CHAR_W + PILL_PAD_X));
    const maxX = Math.max(rect.left, rect.right - w);
    const maxY = Math.max(leftMinY, rect.bottom - PILL_HEIGHT - 2);
    if (seg.entryEdge === "top") {
      return { axis: "top", pill: { sec: seg.sec, label, w, h: PILL_HEIGHT, x: clamp(seg.x1 - w / 2, rect.left, maxX), y: topPillY } };
    }
    if (seg.entryEdge === "left") {
      return { axis: "left", pill: { sec: seg.sec, label, w, h: PILL_HEIGHT, x: Math.min(rect.left + 6, maxX), y: clamp(seg.y1 - PILL_HEIGHT / 2, leftMinY, maxY) } };
    }
    if (seg.entryEdge === "right") {
      return { axis: "left", pill: { sec: seg.sec, label, w, h: PILL_HEIGHT, x: Math.max(rect.left, rect.right - w - 6), y: clamp(seg.y1 - PILL_HEIGHT / 2, leftMinY, maxY) } };
    }
    return { axis: "top", pill: { sec: seg.sec, label, w, h: PILL_HEIGHT, x: clamp(seg.x1 - w / 2, rect.left, maxX), y: Math.max(rect.top + 2, rect.bottom - PILL_HEIGHT - 4) } };
  }

  function appendIsoPills(layer, mk, topPills, leftPills, rect, leftMinY) {
    layoutAxisPills(topPills, rect.left, rect.right, "x", "w");
    layoutAxisPills(leftPills, leftMinY, rect.bottom - 2, "y", "h");
    const pills = topPills.concat(leftPills);
    for (let i = 0; i < pills.length; i += 1) {
      const p = pills[i];
      const bg = mk("rect", {
        class: "v9-iso-pill-bg", x: p.x.toFixed(1), y: p.y.toFixed(1),
        width: p.w.toFixed(1), height: p.h.toFixed(1), rx: "3", ry: "3", "data-iso-sec": String(p.sec),
      });
      const txt = mk("text", {
        class: "v9-iso-pill", x: (p.x + p.w / 2).toFixed(1), y: (p.y + p.h / 2).toFixed(1),
        "text-anchor": "middle", "dominant-baseline": "central", "data-iso-sec": String(p.sec),
      });
      if (bg) layer.appendChild(bg);
      if (txt) {
        txt.textContent = p.label;
        layer.appendChild(txt);
      }
    }
  }

  function renderIsoDurationContours(svgEl, targetG, xScale, yScale, bounds, opts) {
    if (opts && opts.enabled === false) return 0;
    const host = targetG || svgEl;
    const rect = resolveBounds(xScale, yScale, bounds);
    if (!host || !rect) return 0;
    const mk = makeSvgCreator(svgEl && svgEl.ownerDocument ? svgEl : host, opts);
    const list = opts && Array.isArray(opts.contours) ? opts.contours : ISO_DURATION_CONTOURS;
    const showLabels = !(opts && opts.showLabels === false);
    const layer = targetG || mk("g", { class: "v9-iso-layer", "aria-hidden": "true" });
    if (!layer) return 0;

    const insideTop = rect.top < PILL_HEIGHT + 4;
    const topPillY = insideTop ? rect.top + 2 : rect.top - PILL_HEIGHT - 2;
    const leftMinY = insideTop ? rect.top + PILL_HEIGHT + 5 : rect.top + 2;
    const topPills = [], leftPills = [];
    let count = 0;

    for (let i = 0; i < list.length; i += 1) {
      const item = list[i];
      if (!item) continue;
      const seg = computeIsoSegment(item.sec, xScale, yScale, bounds);
      if (!seg) continue;
      const line = mk("line", {
        class: "v9-iso-line", x1: seg.x1.toFixed(1), y1: seg.y1.toFixed(1),
        x2: seg.x2.toFixed(1), y2: seg.y2.toFixed(1), "data-iso-sec": String(seg.sec),
      });
      if (!line) continue;
      layer.appendChild(line);
      count += 1;
      if (showLabels) {
        const label = item.label != null ? String(item.label) : formatDurationSec(seg.sec);
        const placed = placeContourPill(seg, label, rect, topPillY, leftMinY);
        (placed.axis === "top" ? topPills : leftPills).push(placed.pill);
      }
    }

    if (showLabels && count > 0) appendIsoPills(layer, mk, topPills, leftPills, rect, leftMinY);
    if (!targetG && count > 0 && typeof host.appendChild === "function") host.appendChild(layer);
    return count;
  }

  function isFlagshipSpec(tier, modelKey, roleKey) {
    const hay = [tier, modelKey, roleKey].map((v) => String(v || "").toLowerCase()).join(" ");
    if (!hay.trim() || NON_FLAGSHIP_RE.test(hay)) return false;
    return FLAGSHIP_RE.test(hay);
  }

  function evaluateRoutingFit(input) {
    const row = input && typeof input === "object" ? input : {};
    const steps = fin(row.steps), sps = fin(row.sps), rawDur = fin(row.durSec);
    const dur = rawDur != null && rawDur > 0 ? rawDur : (steps != null && steps > 0 && sps != null && sps > 0 ? steps * sps : null);
    if (isFlagshipSpec(row.tier, row.modelKey, row.roleKey) && steps != null && steps > 0 && steps < 15 && dur != null && dur > 0 && dur < 120) {
      return { status: "overkill", tone: "warn", label: "Flagship overkill", reason: "<15 steps and <2m wall-clock on flagship tier" };
    }
    if ((steps != null && steps > 180) || (dur != null && dur > 1200)) {
      return { status: "heavy", tone: "info", label: "Heavy wave", reason: ">180 steps or >20m wall-clock; check wave split" };
    }
    if (steps != null && steps > 0 && sps != null && sps > 0) {
      return { status: "fit", tone: "ok", label: "Balanced fit", reason: "Steps and pace align with duration contour" };
    }
    return { status: "neutral", tone: "muted", label: "No duration data", reason: "" };
  }

  const api = Object.freeze({
    STEPS_DOMAIN, STEPS_TICKS, SPS_DIFF_DOMAIN, SPS_DIFF_TICKS, ISO_DURATION_CONTOURS,
    isDifficultyPaceView, isLogStepsKey, formatStepsTick, formatSpsTick, formatSpsVal, formatDurationSec,
    buildStepsXScale, buildDifficultyYScale, computeIsoSegment, renderIsoDurationContours, evaluateRoutingFit,
  });

  V9.SpeedDifficulty = api;
  root.V9SpeedDifficulty = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
