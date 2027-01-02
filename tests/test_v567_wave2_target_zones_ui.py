#!/usr/bin/env python3
"""Hermetic v5.6.7 Wave 2 UI and CSS regression tests for Approved Target Zones."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
V9_DIR = REPO_ROOT / "web" / "v9"

_V9_FILES = (
    "v9_table_sort.js", "v9_subagent_shared.js", "v9_speed_runs.js", "v9_speed_trends.js",
    "v9_task_size_buckets.js", "v9_task_size_data.js", "v9_task_size_zones.js",
    "v9_task_size_lanes.js", "v9_task_size_typical.js", "v9_task_size_table.js", "v9_task_size_card.js",
)

_NODE_VM_SHIM = r"""
const fs = require("fs"), vm = require("vm"), elems = {}, docEv = {}, winEv = {}, lsStore = {};
const walk = (r, out = []) => { for (const c of (r && r.children) || []) { out.push(c); walk(c, out); } return out; };
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const toks = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!toks || toks.join("") !== part) return false;
  return toks.every((t) => t[0] === "#" ? n.id === t.slice(1) : t[0] === "." ? n.classList.contains(t.slice(1))
    : t[0] === "[" ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(t); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === t.toUpperCase());
}
const matchesSel = (n, s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean).some((p) => {
  const pts = p.split(/\s+/).filter(Boolean); if (!pts.length || !matchSimple(n, pts[pts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = pts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, pts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
const unesc = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","line","polygon"]);
function parseFrag(html) {
  const root = { children: [] }, stack = [root], re = /<\/?([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g; let m;
  while ((m = re.exec(html))) {
    if (m[3] !== undefined) { stack[stack.length - 1].children.push({ nodeType: 3, textContent: unesc(m[3]), children: [] }); continue; }
    const raw = m[0], tag = m[1].toLowerCase(), attrStr = m[2] || "";
    if (raw.startsWith("</")) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; } continue; }
    const el = mkEl(tag, ""), are = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g; let am;
    while ((am = are.exec(attrStr))) { if (am[1] !== "/") el.setAttribute(am[1], unesc(am[2] ?? am[3] ?? am[4] ?? "")); }
    const par = stack[stack.length - 1]; if (par.appendChild) par.appendChild(el); else par.children.push(el);
    if (!VOID.has(tag) && !attrStr.trim().endsWith("/")) stack.push(el);
  }
  return root.children;
}
function mkEl(tag = "div", id = "", nodeType = 1) {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, style: {}, dataset: {},
    value: "", hidden: false, disabled: false, isConnected: true, clientWidth: 920, clientHeight: 360, _text: "", _html: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get firstElementChild() { return this.children.find((c) => c.nodeType === 1) || null; }, get childNodes() { return this.children; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; },
    set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseFrag(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k.startsWith("data-")) node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())] = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k in attrs; }, removeAttribute(k) { delete attrs[k]; },
    contains(o) { for (let c = o; c; c = c.parentElement) if (c === node) return true; return false; },
    getBoundingClientRect() { return { left: 0, top: 0, width: node.clientWidth || 920, height: node.clientHeight || 360, right: node.clientWidth || 920, bottom: node.clientHeight || 360 }; },
    appendChild(c) { if (!c) return c; if (c.nodeType === 11) { c.children.slice().forEach((x) => node.appendChild(x)); c.children = []; return c; } c.parentElement = node; node.children.push(c); return c; },
    insertBefore(c, ref) { if (!c) return c; const idx = ref ? node.children.indexOf(ref) : -1; if (idx < 0) return node.appendChild(c); c.parentElement = node; node.children.splice(idx, 0, c); return c; },
    replaceChildren(...ns) { node.children = []; ns.forEach((n) => { if (n) node.appendChild(n); }); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() {},
    closest(s) { for (let c = node; c; c = c.parentElement) if (matchesSel(c, s)) return c; return null; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (tag === "canvas") node.getContext = () => null;
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), head = mkEl("head", "v9Head"), docEl = mkEl("html", "");
docEl.appendChild(head); docEl.appendChild(body);
const document = {
  documentElement: docEl, head, body, readyState: "complete",
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createDocumentFragment: () => mkEl("#fragment", "", 11), createTextNode: (t) => ({ nodeType: 3, textContent: String(t), children: [] }),
  querySelectorAll: (s) => walk(docEl).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); },
};
function DOMParser() {}
DOMParser.prototype.parseFromString = (html) => { const b = mkEl("body", ""); b.innerHTML = String(html || ""); return { body: b }; };
const ctx = {
  URL, URLSearchParams, Intl, encodeURIComponent, console, process, setTimeout, clearTimeout, queueMicrotask, DOMParser,
  assert: require("node:assert/strict"), document, devicePixelRatio: 1,
  localStorage: { getItem: (k) => (k in lsStore ? lsStore[k] : null), setItem: (k, v) => { lsStore[k] = String(v); }, removeItem: (k) => { delete lsStore[k]; } },
  getComputedStyle: () => ({ paddingLeft: "0", paddingRight: "0", getPropertyValue: () => "" }),
  HTMLElement: { prototype: { popover: "" } }, innerWidth: 1440, innerHeight: 900,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); },
};
ctx.window = ctx.globalThis = ctx; ctx.V9 = ctx.AgyV9 = {};
ctx.seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
vm.createContext(ctx);
"""

_VM_MIGRATION_JS = r"""
  localStorage.setItem("agy_v9_task_size_card", JSON.stringify({ v: 2, showZones: false, showLimits: true }));
  __V9_LIST__.forEach(loadV9);

  // 1. State v2 -> v3 migration
  const initState = V9.TaskSizeCard.getState();
  assert.equal(initState.v, 3);
  assert.equal(initState.showZones, true);
  assert.equal("showLimits" in initState, false);
  const persisted = JSON.parse(localStorage.getItem("agy_v9_task_size_card"));
  assert.equal(persisted.v, 3);
  assert.equal(persisted.showZones, true);
  assert.equal("showLimits" in persisted, false);
"""

_VM_BUNDLE_JS = r"""
  // 2. Render timed & untimed subagent lanes
  const rows = [
    {
      key: "gemini-surgeon", label: "Gemini Surgeon", runs: 5, editable_runs: 5, clean_runs: 5, retry_runs: 0,
      clean_pct: 100, timed_runs: 5, avg_steps: 24, steps_q: [10, 15, 24, 40, 80],
      dur_s_q: [20, 30, 48, 80, 160], sps_q: [1.0, 1.5, 2.0, 2.5, 3.0], median_sps: 2.0, horizons: {}, efforts: {},
    },
    {
      key: "test-auditor", label: "Test Auditor", runs: 2, editable_runs: 2, clean_runs: 2, retry_runs: 0,
      clean_pct: 100, timed_runs: 0, avg_steps: 20, steps_q: [10, 15, 20, 25, 30],
      dur_s_q: null, sps_q: null, median_sps: null, horizons: {}, efforts: {},
    },
    {
      key: "repo-scout", label: "Repo Scout", runs: 4, editable_runs: 4, clean_runs: 4, retry_runs: 0,
      clean_pct: 100, timed_runs: 3, avg_steps: 14, steps_q: [5, 8, 14, 22, 35],
      dur_s_q: [20, 32, 57, 90, 140], sps_q: [3.2, 3.6, 4.1, 4.5, 5.1], median_sps: 4.1, horizons: {}, efforts: {},
    },
    {
      key: "rapid-prototyper", label: "Rapid Prototyper", runs: 3, editable_runs: 3, clean_runs: 3, retry_runs: 0,
      clean_pct: 100, timed_runs: 3, avg_steps: 22, steps_q: [12, 16, 22, 30, 45],
      dur_s_q: [24, 32, 44, 60, 90], sps_q: [1.5, 1.8, 2.0, 2.2, 2.5], median_sps: 2.0, horizons: {}, efforts: {},
    },
    {
      key: "custom-alpha", label: "Custom Alpha", runs: 10, editable_runs: 10, clean_runs: 9, retry_runs: 1,
      clean_pct: 90, timed_runs: 10, avg_steps: 18, steps_q: [6, 10, 18, 25, 40],
      dur_s_q: [12, 20, 36, 50, 80], sps_q: [1.2, 1.6, 2.0, 2.4, 3.0], median_sps: 2.0, horizons: {}, efforts: {},
    },
    {
      key: "custom-beta", label: "Custom Beta", runs: 30, editable_runs: 30, clean_runs: 28, retry_runs: 2,
      clean_pct: 93.3, timed_runs: 30, avg_steps: 20, steps_q: [8, 12, 20, 30, 48],
      dur_s_q: [16, 24, 40, 60, 96], sps_q: [1.1, 1.5, 2.0, 2.3, 2.8], median_sps: 2.0, horizons: {}, efforts: {},
    },
  ];
  const zones = [
    {
      id: "subagents:target_zone:gemini-surgeon", entity_key: "gemini-surgeon", severity: "target",
      rule: "target_zone", label: "Approved target zone", x_min: 10, x_max: 120, y_band: "full",
      y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35, base_sps: 2.0, is_untimed: false,
      affected_runs: 3, total_runs: 5, share_pct: 60.0, in_bounds_s: 4, in_bounds_ratio: 3, timed_runs: 5,
      left_runs: 1, right_runs: 0, above_s: 0, above_ratio: 1,
      below_min_runs: 1, over_max_runs: 0, slow_pace_s_runs: 0, fast_pace_s_runs: 0,
      slow_pace_ratio_runs: 1, fast_pace_ratio_runs: 0, contributors: [],
      lever: "Keep within 10-120 steps.", evidence: "3 of 5 runs (60.0%).",
    },
    {
      id: "subagents:target_zone:test-auditor", entity_key: "test-auditor", severity: "target",
      rule: "target_zone", label: "Approved target zone", x_min: 2, x_max: 120, y_band: "centerline",
      y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35, base_sps: null, is_untimed: true,
      affected_runs: 2, total_runs: 2, share_pct: 100.0, in_bounds_s: 2, in_bounds_ratio: 2, timed_runs: 0,
      below_min_runs: 0, over_max_runs: 0, left_runs: 0, right_runs: 0, contributors: [],
      lever: "Target corridor 2-120.", evidence: "2 of 2 runs (100.0%).",
    },
    {
      id: "subagents:target_zone:repo-scout", entity_key: "repo-scout", severity: "target",
      rule: "target_zone", label: "Approved target zone", x_min: 5, x_max: 55, y_band: "full",
      y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35, base_sps: 4.1, is_untimed: false,
      affected_runs: 4, total_runs: 4, share_pct: 100.0, in_bounds_s: 4, in_bounds_ratio: 4, timed_runs: 3,
      below_min_runs: 0, over_max_runs: 0, slow_pace_s_runs: 0, fast_pace_s_runs: 0,
      slow_pace_ratio_runs: 0, fast_pace_ratio_runs: 0, contributors: [],
      lever: "Keep within 5-55 steps.", evidence: "4 of 4 runs (100.0%).",
    },
    {
      id: "subagents:target_zone:custom-alpha", entity_key: "custom-alpha", severity: "target",
      rule: "target_zone", label: "Approved target zone", x_min: 2, x_max: 60, y_band: "full",
      y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35, base_sps: 2.0, is_untimed: false,
      affected_runs: 6, total_runs: 10, share_pct: 60.0, in_bounds_s: 9, in_bounds_ratio: 6, timed_runs: 10,
      below_min_runs: 1, over_max_runs: 1, slow_pace_s_runs: 0, fast_pace_s_runs: 0,
      slow_pace_ratio_runs: 2, fast_pace_ratio_runs: 0, contributors: [], lever: "", evidence: "",
    },
    {
      id: "subagents:target_zone:custom-beta", entity_key: "custom-beta", severity: "target",
      rule: "target_zone", label: "Approved target zone", x_min: 2, x_max: 60, y_band: "full",
      y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35, base_sps: 2.0, is_untimed: false,
      affected_runs: 26, total_runs: 30, share_pct: 86.7, in_bounds_s: 27, in_bounds_ratio: 26, timed_runs: 30,
      below_min_runs: 2, over_max_runs: 1, slow_pace_s_runs: 0, fast_pace_s_runs: 0,
      slow_pace_ratio_runs: 1, fast_pace_ratio_runs: 0, contributors: [], lever: "", evidence: "",
    },
  ];
  const scatterRuns = [
    [0, 0, "M", "5h", 1700000000, 20, 2.0, 0.6, 0, 100, 0],
    [0, 0, "M", "5h", 1700000000, 30, 2.0, 1.0, 0, 100, 0],
    [0, 0, "M", "5h", 1700000000, 40, 2.0, 1.3, 0, 100, 0],
    [0, 0, "M", "5h", 1700000000, 5,  2.0, 0.2, 0, 100, 0],
    [0, 0, "M", "5h", 1700000000, 25, 3.0, 1.2, 0, 100, 0],
    [1, 0, "M", "5h", 1700000000, 15, null, null, 0, 100, 0],
    [1, 0, "M", "5h", 1700000000, 25, null, null, 0, 100, 0],
    [2, 0, "M", "5h", 1700000000, 12, 4.1, 0.8, 0, 100, 0],
    [2, 0, "M", "5h", 1700000000, 18, null, null, 0, 100, 0],
  ];
  const bundle = {
    speed_first_pass: {
      scatter_mode: "individual",
      scatter_cols: ["r","m","e","b","ts","st","sps","dm","rw","fp","mn"],
      scatter_tables: { r: ["gemini-surgeon", "test-auditor", "repo-scout"], m: ["hydrogen"] },
      scatter_runs: scatterRuns,
      task_size_summary: { schema_version: 1, views: {
        subagents: { total_runs: 54, timed_runs: 51, rows, buckets: [], zones },
        models: { total_runs: 0, rows: [], buckets: [], zones: [] },
        projects: { total_runs: 0, rows: [], buckets: [], zones: [] },
        sessions: { total_runs: 0, rows: [], buckets: [], zones: [] },
      } },
    },
  };
  const card = seed("article", "v9TaskSizeCard");
  V9.TaskSizeCard.render(bundle, {});
"""

_VM_CONTROLS_AND_RATIO_JS = r"""
  // 3. Controls & split stage stacking checks
  const zBtn = card.querySelector('button[data-ts-toggle="zones"]');
  assert.ok(zBtn && zBtn.textContent === "Target Zones" && zBtn.getAttribute("aria-pressed") === "true");
  assert.equal(card.querySelector('button[data-ts-toggle="limits"]'), null);
  assert.equal(card.querySelectorAll("button").find((b) => /limits/i.test(b.textContent || "")), undefined);
  assert.equal(card.querySelectorAll(".v9-ts-limit-line, .v9-ts-limit-pin, defs pattern").length, 0);
  assert.equal(card.querySelectorAll(".v9-ts-zone-legend .v9-ts-rework-legend, .v9-ts-zone-legend .v9-speed-leg-item").length, 1);
  assert.ok(card.querySelector(".v9-ts-zone-legend .v9-ts-legend-target-swatch"));
  assert.ok((card.querySelector(".v9-ts-zone-legend").textContent || "").includes("Target zone"));

  const stage = card.querySelector(".v9-ts-scatter-stage");
  assert.ok(stage && stage.children.length === 3);
  const [underlaySvg, scatterCanvas, scatterSvg] = stage.children;
  assert.ok(underlaySvg.tagName === "SVG" && underlaySvg.classList.contains("v9-ts-zone-underlay"));
  assert.ok(scatterCanvas.tagName === "CANVAS" && scatterCanvas.classList.contains("v9-ts-scatter-canvas"));
  assert.ok(scatterSvg.tagName === "SVG" && scatterSvg.classList.contains("v9-ts-scatter-svg"));
  const gsFill = underlaySvg.querySelector('rect.v9-ts-zone-fill.v9-ts-zone-target[data-zone-key="gemini-surgeon"]');
  const rsFill = underlaySvg.querySelector('rect.v9-ts-zone-fill.v9-ts-zone-target[data-zone-key="repo-scout"]');
  assert.ok(gsFill && rsFill && gsFill.getAttribute("pointer-events") === "none");

  // 4. Timed vs mixed vs untimed geometry, hollow frame below trend layer, & hover sync
  const laneOf = (k) => card.querySelector(`.v9-ts-lane-row[data-ts-key="${k}"]`);
  const gsLane = laneOf("gemini-surgeon");
  const gsRects = Array.from(gsLane.children).filter((c) => c.tagName === "RECT");
  const hitIdx = gsRects.findIndex((r) => r.classList.contains("v9-ts-zone-hit"));
  const frameIdx = gsRects.findIndex((r) => r.classList.contains("v9-ts-zone-frame") && r.classList.contains("v9-ts-zone-target"));
  assert.ok(hitIdx >= 0 && frameIdx > hitIdx);
  const gsHit = gsRects[hitIdx], gsFrame = gsRects[frameIdx];
  assert.equal(gsFrame.getAttribute("fill"), "none");
  assert.equal(gsFrame.getAttribute("pointer-events"), "stroke");
  const svgKids = Array.from(scatterSvg.children);
  assert.ok(svgKids.indexOf(gsLane) < svgKids.findIndex((c) => c.classList.contains("v9-ts-trend-layer")));

  const laneBottomOf = (ln) => { const bg = ln.querySelector('rect[fill="transparent"]'); return parseFloat(bg.getAttribute("y")) + parseFloat(bg.getAttribute("height")); };
  const hRatio = parseFloat(gsFrame.getAttribute("height"));
  assert.ok(Math.abs((parseFloat(gsFrame.getAttribute("y")) + hRatio) - (laneBottomOf(gsLane) - 3)) < 0.2);
  const ratioLabel = gsFrame.getAttribute("aria-label") || "";
  assert.ok(ratioLabel.includes("10\u2013120 steps") && ratioLabel.includes("<= 2.70s/st"));
  assert.ok(ratioLabel.includes("60.0% (3/5 runs in zone)") && ratioLabel.includes("Left (small): 1") && ratioLabel.includes("Above (slow): 1"));

  const taLane = laneOf("test-auditor");
  assert.ok(taLane.querySelector(".v9-ts-zone-bracket") && taLane.querySelector(".v9-ts-zone-bracket").querySelectorAll("line").length === 3);
  assert.ok(taLane.querySelector("rect.v9-ts-zone-rect.v9-ts-zone-target.is-centerline"));

  const rsLane = laneOf("repo-scout");
  assert.equal(rsLane.querySelector(".v9-ts-zone-bracket"), null);
  const rsRail = rsLane.querySelector(".v9-ts-untimed-rail");
  assert.ok(rsRail);
  const rsFrame = rsLane.querySelector("rect.v9-ts-zone-rect.v9-ts-zone-frame.v9-ts-zone-target");
  const rsBotExp = Math.min(laneBottomOf(rsLane) - 9.5, parseFloat(rsRail.getAttribute("y1")) - 4);
  assert.ok(rsFrame && Math.abs((parseFloat(rsFrame.getAttribute("y")) + parseFloat(rsFrame.getAttribute("height"))) - rsBotExp) < 0.2);

  // Hover sync + peer transition without flicker + corridor tooltip copy
  gsFrame.dispatchEvent({ type: "pointerenter", bubbles: false, clientX: 300, clientY: 120 });
  assert.equal(gsFrame.classList.contains("is-hovered"), true);
  assert.equal(gsFill.classList.contains("is-hovered"), true);
  assert.equal(rsFill.classList.contains("is-hovered"), false);
  const tipEl = document.getElementById("v9TsTooltip");
  assert.ok(tipEl && tipEl.hidden === false);
  const tipCorr = tipEl.querySelector(".v9-ts-zone-tip-corridor").textContent;
  assert.ok(tipCorr.includes("fast runs included") && !/-2\.0s|0\.5[\u00d7x]/.test(tipCorr));
  assert.ok(tipEl.querySelector(".v9-ts-zone-tip-range").textContent.includes("10\u2013120 steps"));
  assert.ok(tipEl.querySelector(".v9-ts-zone-tip-oob").textContent.includes("Left (small): 1"));
  gsFrame.dispatchEvent({ type: "pointerleave", bubbles: false, relatedTarget: gsHit });
  assert.equal(gsFrame.classList.contains("is-hovered"), true);
  assert.equal(gsFill.classList.contains("is-hovered"), true);
  assert.equal(tipEl.hidden, false);
  gsHit.dispatchEvent({ type: "pointerleave", bubbles: false, relatedTarget: null });
  assert.equal(gsFrame.classList.contains("is-hovered"), false);
  assert.equal(gsFill.classList.contains("is-hovered"), false);
  assert.equal(tipEl.hidden, true);
"""

_VM_SECONDS_TOOLTIP_TOGGLE_JS = r"""
  // 5. Table in_bounds_pct column, dynamic Ratio<->Seconds, weighted Other Roles, sorting nulls last
  const thCols = Array.from(card.querySelectorAll("thead th[data-col]")).map((th) => th.getAttribute("data-col"));
  assert.equal(thCols.indexOf("in_bounds_pct"), thCols.indexOf("rework_runs") - 1);
  const subCell = (k) => Array.from(card.querySelectorAll("tbody tr.v9-row-click")).find((tr) => tr.dataset.rowKey === k).querySelector('td[data-col="in_bounds_pct"]');
  assert.equal(subCell("gemini-surgeon").textContent, "60.0%");
  assert.ok(["Under floor: 1", "Over cap: 0", "Slow: 1"].every((t) => subCell("gemini-surgeon").title.includes(t)));
  const otherCell = () => card.querySelector('tbody tr[data-sub-rollup="other"] td[data-col="in_bounds_pct"]');
  assert.equal(otherCell().textContent, "80.0%");
  assert.ok(["Under floor: 3", "Over cap: 2", "Slow: 3"].every((t) => otherCell().title.includes(t)));

  const ibSortBtn = card.querySelector('th[data-col="in_bounds_pct"] button[data-sort-key="in_bounds_pct"]');
  ibSortBtn.click();
  const primaryOrder = () => Array.from(card.querySelectorAll("tbody tr.v9-row-click")).map((tr) => tr.dataset.rowKey);
  assert.deepEqual(primaryOrder(), ["test-auditor", "repo-scout", "gemini-surgeon", "rapid-prototyper"]);
  ibSortBtn.click();
  assert.deepEqual(primaryOrder(), ["gemini-surgeon", "test-auditor", "repo-scout", "rapid-prototyper"]);

  // Switch to Seconds mode: updates table + SVG zone height
  card.querySelector('[data-ts-dev="seconds"]').click();
  assert.equal(subCell("gemini-surgeon").textContent, "80.0%");
  assert.ok(subCell("gemini-surgeon").title.includes("Slow: 0"));
  assert.equal(otherCell().textContent, "90.0%");
  const gsSecFrame = laneOf("gemini-surgeon").querySelector("rect.v9-ts-zone-rect.v9-ts-zone-frame.v9-ts-zone-target");
  const hSec = parseFloat(gsSecFrame.getAttribute("height"));
  assert.notEqual(hSec, hRatio);
  const secLabel = gsSecFrame.getAttribute("aria-label") || "";
  assert.ok(secLabel.includes("10\u2013120 steps") && secLabel.includes("<= 3.50s/st") && secLabel.includes("80.0% (4/5 runs in zone)"));

  // Models/Projects/Sessions table column presence & formatting
  const tblHost = seed("div", "v9TsExtraTbl");
  const mZone = [{ entity_key: "hydrogen", rule: "target_zone", x_min: 4, x_max: 120, y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35, in_bounds_ratio: 7, in_bounds_s: 8, total_runs: 10, below_min_runs: 1, over_max_runs: 1, slow_pace_ratio_runs: 1, slow_pace_s_runs: 0 }];
  V9.TaskSizeTable.renderTable(tblHost, [{ key: "hydrogen", label: "Hydrogen", runs: 10, steps_q: [4, 12, 30, 60, 100], sps_q: [1, 1.5, 2, 2.5, 3], median_sps: 2 }], { dim: "models", zones: mZone, devMode: "ratio" });
  const mCols = Array.from(tblHost.querySelectorAll("thead th[data-col]")).map((th) => th.getAttribute("data-col"));
  assert.equal(mCols.indexOf("in_bounds_pct"), mCols.indexOf("rework_runs") - 1);
  assert.equal(tblHost.querySelector('tbody td[data-col="in_bounds_pct"]').textContent, "70.0%");
  for (const d of ["projects", "sessions"]) {
    V9.TaskSizeTable.renderTable(tblHost, [{ key: "x1", label: "X1", runs: 5 }], { dim: d, zones: [] });
    assert.equal(tblHost.querySelector('[data-col="in_bounds_pct"]'), null);
  }

  // 6. Fast-floor resolveZoneGeometry (no rail vs mixed untimed rail, ignoring y_min_s/y_min_ratio)
  const yDeltaFn = (d) => 100 - (d / 2.0) * 18, yRatioFn = (r) => 100 - (Math.log2(r) / 1.1) * 18;
  const gBounds = { plotLeft: 168, plotRight: 880, laneTop: 74, laneBottom: 126, cy: 100 };
  const xId = (v) => 168 + v;
  const gSec = V9.TaskSizeZones.resolveZoneGeometry(zones[0], gBounds, xId, { devMode: "seconds", yForDelta: yDeltaFn, yForRatio: yRatioFn });
  const gRat = V9.TaskSizeZones.resolveZoneGeometry(zones[0], gBounds, xId, { devMode: "ratio", yForDelta: yDeltaFn, yForRatio: yRatioFn });
  assert.ok(Math.abs(gSec.y - yDeltaFn(1.5)) < 1e-6 && Math.abs((gSec.y + gSec.height) - 123) < 1e-6);
  assert.ok(Math.abs(gRat.y - yRatioFn(1.35)) < 1e-6 && Math.abs((gRat.y + gRat.height) - 123) < 1e-6);
  const gMixed = V9.TaskSizeZones.resolveZoneGeometry(zones[0], gBounds, xId, { devMode: "ratio", hasUntimed: true, untimedY: 114, yForDelta: yDeltaFn, yForRatio: yRatioFn });
  assert.ok(Math.abs((gMixed.y + gMixed.height) - Math.min(126 - 9.5, 114 - 4)) < 1e-6);
  const zFloorOverride = Object.assign({}, zones[0], { y_min_s: -9.0, y_min_ratio: 0.1 });
  const gSecAlt = V9.TaskSizeZones.resolveZoneGeometry(zFloorOverride, gBounds, xId, { devMode: "seconds", yForDelta: yDeltaFn, yForRatio: yRatioFn });
  const gRatAlt = V9.TaskSizeZones.resolveZoneGeometry(zFloorOverride, gBounds, xId, { devMode: "ratio", yForDelta: yDeltaFn, yForRatio: yRatioFn });
  assert.ok(Math.abs(gSecAlt.height - gSec.height) < 1e-6 && Math.abs(gRatAlt.height - gRat.height) < 1e-6);

  // 7. Tooltip live rowRuns fallback (fast runs included, no -2.0s / 0.5x)
  const bareZone = { entity_key: "gemini-surgeon", rule: "target_zone", x_min: 10, x_max: 120, y_band: "full", y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35, base_sps: 2.0 };
  const liveRows = [{ st: 20, sps: 2.0 }, { st: 30, sps: 0.4 }, { st: 25, sps: 3.0 }, { st: 5, sps: 2.0 }, { st: 140, sps: 2.0 }];
  const liveRatioTip = V9.TaskSizeZones.buildZoneTooltip(bareZone, { devMode: "ratio", baseSps: 2.0, rowLabel: "Gemini Surgeon", rowRuns: liveRows });
  assert.ok(liveRatioTip.corridor.includes("<= 2.70s/st") && liveRatioTip.corridor.includes("fast runs included") && !/-2\.0s|0\.5[\u00d7x]/.test(liveRatioTip.corridor));
  assert.equal(liveRatioTip.share, "40.0% (2/5 runs in zone)");
  assert.equal(liveRatioTip.oob, "Left (small): 1 \u00b7 Right (over cap): 1 \u00b7 Above (slow): 1");
  const liveSecTip = V9.TaskSizeZones.buildZoneTooltip(bareZone, { devMode: "seconds", baseSps: 2.0, rowLabel: "Gemini Surgeon", rowRuns: liveRows });
  assert.ok(liveSecTip.corridor.includes("<= 3.50s/st") && liveSecTip.corridor.includes("fast runs included") && !/-2\.0s|0\.5[\u00d7x]/.test(liveSecTip.corridor));
  assert.equal(liveSecTip.share, "60.0% (3/5 runs in zone)");
  assert.equal(liveSecTip.oob, "Left (small): 1 \u00b7 Right (over cap): 1");

  // 8. Toggling Target Zones OFF removes fills, hits, frames, & brackets cleanly
  zBtn.click();
  assert.equal(card.querySelector('button[data-ts-toggle="zones"]').getAttribute("aria-pressed"), "false");
  assert.equal(V9.TaskSizeCard.getState().showZones, false);
  assert.equal(card.querySelectorAll("rect.v9-ts-zone-rect, rect.v9-ts-zone-fill, rect.v9-ts-zone-hit, .v9-ts-zone-bracket").length, 0);
  assert.equal(card.querySelector(".v9-ts-zone-legend"), null);
  console.log(JSON.stringify({ ok: true }));
"""


def _run_node(script_body: str) -> dict[str, Any]:
    """Execute a JS snippet in a clean Node VM with the V9 DOM shim loaded."""
    full_js = (
        f'{_NODE_VM_SHIM}\nconst loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);\nctx.loadV9 = loadV9;\n'
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False, timeout=20)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_frontend_target_zones_migration_svg_tooltips_and_toggle() -> None:
    """Verify v2->v3 migration, fast-floor split stacking, hover sync, in_bounds_pct table, tooltips, and toggle."""
    script = _VM_MIGRATION_JS.replace("__V9_LIST__", json.dumps(_V9_FILES)) + _VM_BUNDLE_JS + _VM_CONTROLS_AND_RATIO_JS + _VM_SECONDS_TOOLTIP_TOGGLE_JS
    assert _run_node(script)["ok"] is True


def test_v9_task_size_css_target_zones_themes_forced_colors_and_padding() -> None:
    """Verify CSS z-index layering, hollow zone frame, 50-55% rest stroke across 4 themes, forced-colors, and zero !important."""
    css = (V9_DIR / "v9_task_size.css").read_text(encoding="utf-8")
    assert "!important" not in css
    for cls, z_idx in ((".v9-ts-zone-underlay", 0), (".v9-ts-scatter-canvas", 1), (".v9-ts-scatter-svg", 2)):
        m = re.search(rf"{re.escape(cls)}\s*\{{[^}}]*z-index:\s*{z_idx}\s*;", css)
        assert m is not None, f"Expected {cls} z-index: {z_idx}"
    fm = re.search(r"\.v9-ts-zone-rect\.v9-ts-zone-frame\s*\{([^}]+)\}", css)
    assert fm is not None
    for prop in ("fill: none", "stroke-width: 1.25", "pointer-events: stroke"):
        assert prop in fm.group(1), f"Missing {prop} on .v9-ts-zone-rect.v9-ts-zone-frame"

    required_tokens = ("--v9-ts-zone-target-fill", "--v9-ts-zone-target-stroke", "--v9-ts-zone-target-hover-fill", "--v9-ts-zone-target-hover-stroke", "--v9-ts-zone-target-ink")
    theme_blocks: list[tuple[str, str]] = []
    white_m = re.search(r"^\s*:is\(#v9TaskSizeCard,\s*\.v9-task-size-card\)\s*\{([^}]+)\}", css, re.M)
    assert white_m is not None
    theme_blocks.append(("default", white_m.group(1)))
    for theme in ("paper", "dark", "dark-paper"):
        tm = re.search(rf'\[data-theme="{theme}"\]\s*:is\(#v9TaskSizeCard,\s*\.v9-task-size-card\)\s*\{{([^}}]+)\}}', css)
        assert tm is not None, f'Missing [data-theme="{theme}"] target zone token block'
        theme_blocks.append((theme, tm.group(1)))
    for tname, block in theme_blocks:
        for tok in required_tokens:
            assert tok in block, f"Missing {tok} in theme {tname}"
        sm = re.search(r"--v9-ts-zone-target-stroke:\s*rgba\([^)]+,\s*([0-9.]+)\)", block)
        assert sm is not None and 0.50 <= float(sm.group(1)) <= 0.55, f"Expected 50-55% rest stroke alpha in {tname}"

    # Verify :not() uses zero-specificity :where() and excludes .is-centerline so untimed rows and forced-colors focus rings win
    for pat in (
        r"\.v9-ts-zone-rect\.v9-ts-zone-target:where\(:not\(\.v9-ts-zone-frame\):not\(\.is-centerline\)\)\s*\{",
        r"\.v9-ts-zone-rect\.v9-ts-zone-target:where\(:not\(\.v9-ts-zone-frame\):not\(\.is-centerline\)\):focus-visible\s*\{",
    ):
        assert re.search(pat, css) is not None, f"Missing zero-specificity guard: {pat}"
    assert re.search(r"\.v9-ts-zone-rect\.v9-ts-zone-target:not\(\.v9-ts-zone-frame\)(?!\))", css) is None

    fc_start = css.index("@media (forced-colors: active)")
    fc_brace = css.index("{", fc_start)
    depth = 0
    fc_end = fc_brace
    for idx in range(fc_brace, len(css)):
        if css[idx] == "{":
            depth += 1
        elif css[idx] == "}":
            depth -= 1
            if depth == 0:
                fc_end = idx + 1
                break
    fc_block = css[fc_start:fc_end]
    for tok in required_tokens:
        assert tok in fc_block, f"Missing {tok} in @media (forced-colors: active)"
    assert ".v9-ts-zone-rect.v9-ts-zone-target:where(:not(.v9-ts-zone-frame):not(.is-centerline))" in fc_block
    assert ".v9-ts-zone-rect.v9-ts-zone-target:focus-visible { outline: 2px solid Highlight; outline-offset: -2px; }" in fc_block
    assert ".v9-ts-zone-bracket" in fc_block

    mq_tail = css[css.index("@media (min-width: 740px) and (max-width: 1080px)"):css.index("@media (max-width: 900px)")]
    rules = re.findall(r"([^{}]+)\{([^{}]+)\}", mq_tail)
    def _last_pad(col_name: str, prop: str) -> float:
        vals: list[float] = []
        for sel, body in rules:
            parts = [p for p in re.split(r",(?![^(]*\))", sel) if 'data-v9-table="ts_projects"' not in p]
            if any(f'[data-col="{col_name}"]' in p for p in parts):
                m = re.search(rf"{prop}:\s*([0-9.]+)rem", body)
                if m:
                    vals.append(float(m.group(1)))
        assert vals, f"Missing {prop} for non-ts_projects [data-col={col_name!r}]"
        return vals[-1]
    assert 12.0 <= (_last_pad("in_bounds_pct", "padding-inline-end") + _last_pad("rework_runs", "padding-inline-start")) * 16.0 <= 16.0
    assert 14.0 <= (_last_pad("rework_runs", "padding-inline-end") + _last_pad("context", "padding-inline-start")) * 16.0 <= 16.0
