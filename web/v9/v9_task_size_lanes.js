/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Task Size SVG Helpers, Scales, Tooltip & Renderer Facade */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const TIP_ID = "v9TsTooltip";
  const STEPS_DOMAIN = Object.freeze([1, 600]);
  const STEPS_TICKS = Object.freeze([1, 2, 5, 10, 20, 50, 100, 200, 500]);
  const TIME_DOMAIN = Object.freeze([5, 1800]);
  const TIME_TICKS = Object.freeze([5, 15, 30, 60, 120, 300, 600, 1800]);
  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  const toNum = (v) => (v != null && typeof v !== "boolean" && (typeof v !== "string" || v.trim() !== "") ? Number(v) : NaN);
  const VALID_COL_RE = /^(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|(?:rgba?|hsla?|oklab)\([0-9a-zA-Z.,\s%/+-]+\)))?\)|(?:rgba?|hsla?|oklab)\([0-9a-zA-Z.,\s%/+-]+\)|color-mix\([^;{}():"'\\]*(?:(?:var\(--[a-zA-Z0-9_-]+\)|(?:rgba?|hsla?|oklab)\([0-9a-zA-Z.,\s%/+-]+\))[^;{}():"'\\]*)*\))$/;
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--text-primary)");
  let tipEl = null, tipBound = false;

  function htmlEl(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }
  function svgEl(tag, attrs, text) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      const keys = Object.keys(attrs);
      for (let i = 0; i < keys.length; i += 1) if (attrs[keys[i]] != null) node.setAttribute(keys[i], String(attrs[keys[i]]));
    }
    if (text != null) node.textContent = String(text);
    return node;
  }
  function buildLogScale(x0, x1, domain, ticks, formatTick) {
    const a = Number.isFinite(toNum(x0)) ? toNum(x0) : 0, b = Number.isFinite(toNum(x1)) ? toNum(x1) : 0;
    const minPx = Math.min(a, b), maxPx = Math.max(a, b);
    const logLo = Math.log10(domain[0]), logHi = Math.log10(domain[1]), denom = Math.max(logHi - logLo, 1e-9);
    const xPos = (v) => {
      const n = toNum(v);
      if (!Number.isFinite(n) || n <= domain[0]) return a;
      if (n >= domain[1]) return b;
      return clamp(a + ((Math.log10(n) - logLo) / denom) * (b - a), minPx, maxPx);
    };
    return { x0: a, x1: b, domain, ticks, logLo, logHi, xPos, formatTick };
  }
  function buildStepsScale(x0, x1) {
    if (typeof V9.SpeedDifficulty?.buildStepsXScale === "function") return V9.SpeedDifficulty.buildStepsXScale(x0, x1);
    return buildLogScale(x0, x1, STEPS_DOMAIN, STEPS_TICKS, (v) => String(Math.round(v)));
  }
  function buildTimeScale(x0, x1) {
    return buildLogScale(x0, x1, TIME_DOMAIN, TIME_TICKS, (s) => (s < 60 ? `${s}s` : `${Math.round(s / 60)}m`));
  }
  function filterTicks(ticks, scale, minGapPx) {
    const gap = Number.isFinite(toNum(minGapPx)) ? toNum(minGapPx) : 34;
    const list = Array.isArray(ticks) ? ticks : [];
    const pos = typeof scale?.xPos === "function" ? (t) => scale.xPos(t) : (typeof scale === "function" ? scale : () => 0);
    const out = [];
    let lastX = -Infinity;
    for (let i = 0; i < list.length; i += 1) {
      const x = pos(list[i]);
      if (x - lastX >= gap) { out.push(list[i]); lastX = x; }
    }
    return out;
  }
  function hideTooltip() { if (tipEl) tipEl.hidden = true; }
  function ensureTooltip() {
    if (typeof document === "undefined" || !document.body) return null;
    if (!tipEl || !tipEl.isConnected) {
      tipEl = document.getElementById(TIP_ID) || htmlEl("div", "v9-ts-tooltip");
      tipEl.id = TIP_ID; tipEl.setAttribute("role", "tooltip"); tipEl.hidden = true;
      if (!tipEl.isConnected) document.body.appendChild(tipEl);
    }
    if (!tipBound) {
      tipBound = true;
      document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") hideTooltip(); });
      document.addEventListener("scroll", hideTooltip, { passive: true, capture: true });
    }
    return tipEl;
  }
  function appendTipLine(tip, item) {
    if (Array.isArray(item)) {
      const line = htmlEl("div", ""), k = htmlEl("span", "", item[0] ?? ""), v = htmlEl("span", "", item[1] ?? "");
      Object.assign(line.style, { display: "flex", justifyContent: "space-between", gap: "10px" });
      k.style.color = "var(--text-muted)";
      Object.assign(v.style, { fontFamily: "var(--font-mono)", color: safeCol(item[2]) });
      line.appendChild(k); line.appendChild(v); tip.appendChild(line);
    } else if (item && typeof item === "object" && "label" in item) {
      appendTipLine(tip, [item.label, item.value, item.color]);
    } else if (item != null && String(item)) {
      const note = htmlEl("div", "", String(item));
      Object.assign(note.style, { marginTop: "3px", fontSize: "0.92em", color: "var(--text-muted)" });
      tip.appendChild(note);
    }
  }
  function showTooltip(evt, lines, title) {
    const tip = ensureTooltip();
    if (!tip) return;
    tip.textContent = "";
    if (title) {
      const head = htmlEl("div", "", title);
      Object.assign(head.style, { fontWeight: "700", marginBottom: "3px", color: "var(--text-primary)" });
      tip.appendChild(head);
    }
    if (Array.isArray(lines)) for (let i = 0; i < lines.length; i += 1) appendTipLine(tip, lines[i]);
    tip.hidden = false;
    const vw = typeof window !== "undefined" ? window.innerWidth : 390, vh = typeof window !== "undefined" ? window.innerHeight : 700;
    const tr = tip.getBoundingClientRect(), tw = tr.width || 220, th = tr.height || 120;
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
  V9.TaskSizeLanes = {
    SVG_NS, svgEl, htmlEl, showTooltip, hideTooltip, buildStepsScale, buildTimeScale, filterTicks,
    renderSwimlaneScatter: (...args) => V9.TaskSizeTypical?.renderSwimlaneScatter?.(...args),
    renderTypicalRange: (...args) => V9.TaskSizeTypical?.renderSwimlaneScatter?.(...args),
  };
})();
