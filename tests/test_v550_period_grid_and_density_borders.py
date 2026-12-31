#!/usr/bin/env python3
"""tests/test_v550_period_grid_and_density_borders.py -- Release 5.6.0 Regression Suite."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from agy_nexus.hygiene import WIRE_INNER_CAP_BYTES, within_wire_budget
from agy_nexus.stats_series import build_base_slot_grid
from agy_nexus.web_routes import PWA_ASSETS

REPO_ROOT = Path(__file__).resolve().parents[1]
V9_DIR = REPO_ROOT / "web" / "v9"
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, sStore = {}, cssVars = {}, rafQueue = [], timerQueue = [];
let nextRafId = 1, nextTimerId = 1, rootFontSize = "16px";
const unescHtml = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID_TAGS = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"]);
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const negs = [], core = part.replace(/:not\(([^)]+)\)/gi, (_, x) => { negs.push(x.trim()); return ""; });
  if (core && core !== "*") {
    const toks = core.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
    if (!toks || toks.join("") !== core) return false;
    const ok = toks.every((tok) => tok.startsWith("#") ? n.id === tok.slice(1) : (tok.startsWith(".") ? n.classList.contains(tok.slice(1)) : (tok.startsWith("[") ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === tok.toUpperCase())));
    if (!ok) return false;
  }
  return negs.every((sel) => (sel === ":disabled" ? !n.disabled : !matchSimple(n, sel)));
}
const matchesSel = (n, s) => splitSel(s).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function parseHtmlFragment(html) {
  const root = { children: [] }, stack = [root], re = /<\/?([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g;
  let m;
  while ((m = re.exec(html))) {
    if (m[3] !== undefined) { stack[stack.length - 1].children.push({ nodeType: 3, textContent: unescHtml(m[3]), children: [] }); continue; }
    const raw = m[0], tag = m[1].toLowerCase(), attrStr = m[2] || "";
    if (raw.startsWith("</")) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; } continue; }
    const el = mkEl(tag, ""), are = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g;
    let am;
    while ((am = are.exec(attrStr))) { if (am[1] !== "/") el.setAttribute(am[1], unescHtml(am[2] ?? am[3] ?? am[4] ?? "")); }
    const par = stack[stack.length - 1];
    if (par.appendChild) par.appendChild(el); else par.children.push(el);
    if (!VOID_TAGS.has(tag) && !attrStr.trim().endsWith("/")) stack.push(el);
  }
  return root.children;
}
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, removeProperty(k) { delete styleObj[k]; }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get nextSibling() { const k = this.parentElement?.children; const i = k ? k.indexOf(this) : -1; return i >= 0 && i + 1 < k.length ? k[i + 1] : null; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false,
    isConnected: true, scrollLeft: 0, scrollTop: 0, scrollWidth: 0, clientWidth: 480, clientHeight: 200, _text: "", _html: "",
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; },
    set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseHtmlFragment(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k in { open: 1, hidden: 1, disabled: 1 }) node[k] = true; if (k === "value") node.value = s; if (k.startsWith("data-")) node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())] = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return (k in { open: 1, hidden: 1, disabled: 1 }) ? Boolean(node[k] || k in attrs) : k in attrs; },
    removeAttribute(k) { delete attrs[k]; if (k in { open: 1, hidden: 1, disabled: 1 }) node[k] = false; if (k.startsWith("data-")) delete node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())]; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const idx = ref ? node.children.indexOf(ref) : -1; if (idx >= 0) node.children.splice(idx, 0, c); else node.children.push(c); return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; }, scrollIntoView() {},
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", ""), head = mkEl("head", "");
const document = {
  documentElement: docEl, head, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).concat(walk(head)).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { const o = Object.assign({ target: document.activeElement || body, preventDefault() {}, stopPropagation() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  URL, URLSearchParams, Intl, encodeURIComponent, process, console,
  HTMLDialogElement: { prototype: { closedBy: "any" } }, Headers: function(h) { return Object.assign({}, h || {}); },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); }, CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  getComputedStyle: () => ({ get fontSize() { return rootFontSize; }, getPropertyValue: (k) => (k === "font-size" ? rootFontSize : (cssVars[k] || "")) }),
  matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: (k) => (k in sStore ? sStore[k] : null), setItem: (k, v) => { sStore[k] = String(v); }, removeItem: (k) => { delete sStore[k]; } }, navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 1280, innerHeight: 840, location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, scrollTo() {}, ResizeObserver: function() { return { observe() {}, disconnect() {} }; },
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  requestAnimationFrame: (fn) => { const id = nextRafId++; rafQueue.push({ id, fn }); return id; }, cancelAnimationFrame: (id) => { const i = rafQueue.findIndex((x) => x.id === id); if (i >= 0) rafQueue.splice(i, 1); },
  setTimeout: (fn) => { const id = nextTimerId++; timerQueue.push({ id, fn }); return id; }, clearTimeout: (id) => { const i = timerQueue.findIndex((x) => x.id === id); if (i >= 0) timerQueue.splice(i, 1); },
  setInterval: () => 0, clearInterval() {},
};
ctx.window = ctx.globalThis = ctx;
ctx.seed = (tag, id, parent, cls, attrs) => { const n = mkEl(tag, id); if (cls) n.className = cls; if (attrs) Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); (parent || body).appendChild(n); return n; };
ctx.flushTimers = () => { const run = timerQueue.splice(0, timerQueue.length); run.forEach((x) => x.fn()); return run.length; };
ctx.flushRaf = () => { const run = rafQueue.splice(0, rafQueue.length); run.forEach((x) => x.fn()); return run.length; };
ctx.cssVars = cssVars;
ctx.setRootFontSize = (v) => { rootFontSize = v; };
vm.createContext(ctx);
"""


def _run_node_script(script_body: str) -> dict[str, Any]:
    full_js = (
        f'{_NODE_VM_BASE}\nconst loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);\nctx.loadV9 = loadV9;\n'
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v550_period_grid_constants_elapsed_days_and_dpi_muting() -> None:
    """Verify 3x7 PeriodGrid constants, To Date vs Rolling elapsed days, 390px DPI muting & auto-coarsen."""
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_period_grid.js");
const PG = window.AgyV9.PeriodGrid;
const jan15 = new Date("2026-01-15T12:00:00Z"), dec22 = new Date("2026-12-22T12:00:00Z");
const ytdJan15 = {
  days: PG.computeElapsedDays("year", "to_date", null, 0, jan15),
  c6h: PG.evaluateCellState("year", "to_date", "6h", 1000, { nowDate: jan15 }),
  c12h: PG.evaluateCellState("year", "to_date", "12h", 1000, { nowDate: jan15 }),
};
const ytdDec22 = {
  days: PG.computeElapsedDays("year", "to_date", null, 0, dec22),
  c6h: PG.evaluateCellState("year", "to_date", "6h", 1000, { nowDate: dec22 }),
  c12h: PG.evaluateCellState("year", "to_date", "12h", 1000, { nowDate: dec22 }),
};
const mtd1mo = PG.evaluateCellState("month", "to_date", "1mo", 1000, { nowDate: dec22 });
const rollingDays = {
  month: PG.computeElapsedDays("month", "rolling", null, 0, dec22),
  quarter: PG.computeElapsedDays("quarter", "rolling", null, 0, dec22),
  year: PG.computeElapsedDays("year", "rolling", null, 0, dec22),
};
const phoneW = 290, phoneWMax = 322;
const phoneYear = Object.fromEntries(PG.ROWS.map((r) => [r, PG.evaluateCellState("year", "to_date", r, phoneW, { nowDate: dec22 })]));
const phoneYear322 = PG.evaluateCellState("year", "to_date", "1w", phoneWMax, { nowDate: dec22 });
const foldW = 740;
const foldRoll6h = PG.evaluateCellState("month", "rolling", "6h", foldW, { nowDate: dec22 });
const foldMtd6h = PG.evaluateCellState("month", "to_date", "6h", foldW, { nowDate: dec22 });
const foldRoll12h = PG.evaluateCellState("month", "rolling", "12h", foldW, { nowDate: dec22 });
const phoneYearRoll1w = PG.evaluateCellState("year", "rolling", "1w", phoneW, { nowDate: dec22 });
const coarsened = Object.fromEntries(["6h", "12h", "1d", "2d"].map((r) => [r, PG.autoCoarsenResolution("year", "to_date", r, phoneW, { nowDate: dec22 })]));
const mtdCoarsen1mo = PG.autoCoarsenResolution("month", "to_date", "1mo", phoneW, { nowDate: dec22 });
console.log(JSON.stringify({
  cols: PG.COLUMNS, rows: PG.ROWS, colLabels: PG.COL_LABELS,
  ytdJan15, ytdDec22, mtd1mo, rollingDays, phoneYear, phoneYear322,
  foldRoll6h, foldMtd6h, foldRoll12h, phoneYearRoll1w, coarsened, mtdCoarsen1mo,
}));
""")
    assert out["cols"] == ["month", "quarter", "year"]
    assert out["rows"] == ["6h", "12h", "1d", "2d", "1w", "2w", "1mo"]
    assert out["colLabels"]["to_date"] == {"month": "MTD", "quarter": "QTD", "year": "YTD"}
    assert out["colLabels"]["rolling"] == {"month": "30d", "quarter": "90d", "year": "52w"}

    assert out["ytdJan15"]["days"] == 15
    assert out["ytdJan15"]["c6h"]["muted"] is False and out["ytdJan15"]["c12h"]["muted"] is False
    assert out["ytdDec22"]["days"] == 356
    assert out["ytdDec22"]["c6h"]["muted"] is True and ">92d" in out["ytdDec22"]["c6h"]["reason"]
    assert out["ytdDec22"]["c12h"]["muted"] is True and ">92d" in out["ytdDec22"]["c12h"]["reason"]
    assert out["mtd1mo"]["days"] == 22 and out["mtd1mo"]["bucketCount"] == 1 and out["mtd1mo"]["muted"] is True

    assert out["rollingDays"] == {"month": 30, "quarter": 91, "year": 364}
    py = out["phoneYear"]
    assert py["1w"]["muted"] is False and py["1w"]["hideDots"] is True and 5.0 <= py["1w"]["pitch"] < 8.0
    assert out["phoneYear322"]["muted"] is False and out["phoneYear322"]["hideDots"] is True
    assert out["foldRoll6h"]["bucketCount"] == 120 and out["foldRoll6h"]["muted"] is True and 4.4 <= out["foldRoll6h"]["barWidth"] <= 4.5
    assert out["foldMtd6h"]["bucketCount"] == 88 and out["foldMtd6h"]["muted"] is False and 6.0 <= out["foldMtd6h"]["barWidth"] <= 6.1
    assert out["foldRoll12h"]["bucketCount"] == 60 and out["foldRoll12h"]["muted"] is False and 8.8 <= out["foldRoll12h"]["barWidth"] <= 8.95
    assert out["phoneYearRoll1w"]["bucketCount"] == 52 and out["phoneYearRoll1w"]["muted"] is False and out["phoneYearRoll1w"]["hideDots"] is True
    for r in ("6h", "12h", "1d", "2d"):
        assert py[r]["muted"] is True
        assert out["coarsened"][r] == "1w"
    assert out["mtdCoarsen1mo"] in ("12h", "1d", "2d", "1w", "2w")


def test_v550_seven_resolution_rebinning_and_caret_dot_hide() -> None:
    """Verify 7-res binSeries, chart/billing 6h/12h daily fallback, and QuotaCaret hideDots symbol sizing."""
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_period_grid.js");
loadV9("v9_quota_caret.js"); loadV9("v9_project_view.js"); loadV9("v9_bidirectional_plot.js"); loadV9("v9_charts.js");
loadV9("v9_billing_pool_chart.js"); loadV9("v9_billing_project_chart.js");
const V9 = window.AgyV9, PG = V9.PeriodGrid;
const xLen = (opt) => (Array.isArray(opt?.xAxis) ? opt.xAxis[0].data.length : opt.xAxis.data.length);
const hrDates = [], hrA = [], hrB = [], hrCostA = [], hrCostB = [];
for (let d = 0; d < 32; d += 1) {
  const iso = new Date(Date.UTC(2026, 0, 15 + d)).toISOString().slice(0, 10);
  for (let h = 0; h < 24; h += 6) {
    hrDates.push(`${iso} ${String(h).padStart(2, "0")}:00`);
    hrA.push(10); hrB.push(5); hrCostA.push(1.5); hrCostB.push(0.5);
  }
}
const all7 = {};
for (const r of PG.ROWS) {
  const b = PG.binSeries(hrDates, { a: hrA, b: hrB }, ["a", "b"], r, { plotWidth: 800 });
  all7[r] = { len: b.dates.length, stepHours: b.stepHours, binNote: b.binNote, sumA: b.layers.a.reduce((x, y) => x + y, 0), sumB: b.layers.b.reduce((x, y) => x + y, 0) };
}
const dailyDates = Array.from({ length: 14 }, (_, i) => new Date(Date.UTC(2026, 1, 1 + i)).toISOString().slice(0, 10));
const dailyFb6h = PG.binSeries(dailyDates, { a: dailyDates.map(() => 4) }, ["a"], "6h", { plotWidth: 800 });
const dailyFb12h = PG.binSeries(dailyDates, { a: dailyDates.map(() => 4) }, ["a"], "12h", { plotWidth: 800 });

V9.state.timeframe = "month"; V9.state.mode = "to_date"; V9.state.resolution = "6h";
const dVals = dailyDates.map(() => 10), dUsd = dailyDates.map(() => 2.5);
const dailyBundle = {
  period: { timeframe: "month", horizon_mode: "to_date", start_date: dailyDates[0], end_date: dailyDates[13], live: true },
  model_series: { dates: dailyDates, keys: ["gemini_hydrogen"], layers: { gemini_hydrogen: dVals }, cost_layers: { gemini_hydrogen: dUsd } },
  subagent_series: { dates: dailyDates, keys: ["hydrogen-surgeon"], layers: { "hydrogen-surgeon": dVals } },
  project_hierarchy: { dates: dailyDates, top_projects: [{ project_id: "p1", project_name: "Alpha", steps_series: dVals, cost_series: dUsd }] },
  home_billing: {
    daily_cost_by_model: { dates: dailyDates, series: [{ model_key: "gemini_hydrogen", label: "Hydrogen", data: dUsd }] },
    daily_cost_by_project: { dates: dailyDates, series: [{ project_id: "p1", label: "Alpha", data: dUsd }] },
  },
};
V9.state.bundle = dailyBundle;
const t = V9.Charts.readThemeTokens();
const [optM, optS, optP] = V9.Charts.buildPrimaryDailyOptions(dailyBundle, "steps", t, 900);
const scopedBundle = Object.assign({}, dailyBundle, {
  project_scope: { project_id: "p1", project_name: "Alpha" },
  project_sessions_series: { dates: dailyDates, keys: ["s1"], labels: { s1: "Sess 1" }, layers: { s1: dVals } },
});
V9.state.bundle = scopedBundle;
const [, , optPS] = V9.Charts.buildPrimaryDailyOptions(scopedBundle, "steps", t, 900);
const poolDailyFb = V9.BillingPoolChart.buildDailyModelCostOption(dailyBundle, { widthPx: 900 });
const projDailyFb = V9.BillingProjectChart.buildProjectCostOption(dailyBundle, { widthPx: 900 });

const subDayBundle = {
  period: { timeframe: "month", horizon_mode: "to_date", start_date: "2026-01-15", end_date: "2026-02-15", live: true },
  model_series: { dates: hrDates, keys: ["gemini_hydrogen"], layers: { gemini_hydrogen: hrA }, cost_layers: { gemini_hydrogen: hrCostA } },
  project_hierarchy: { dates: hrDates, top_projects: [{ project_id: "p1", project_name: "Alpha", cost_series: hrCostA }] },
  home_billing: {
    daily_cost_by_model: { dates: dailyDates, series: [{ model_key: "gemini_hydrogen", label: "Hydrogen", data: dUsd }] },
    daily_cost_by_project: { dates: dailyDates, series: [{ project_id: "p1", label: "Alpha", data: dUsd }] },
  },
};
V9.state.bundle = subDayBundle;
const poolMsSub = V9.BillingPoolChart.buildDailyModelCostOption(subDayBundle, { widthPx: 1600 });
const projHierSub = V9.BillingProjectChart.buildProjectCostOption(subDayBundle, { widthPx: 1600 });
const poolMsSubNarrow = V9.BillingPoolChart.buildDailyModelCostOption(subDayBundle, { widthPx: 900 });
const projHierSubNarrow = V9.BillingProjectChart.buildProjectCostOption(subDayBundle, { widthPx: 900 });

const binsPayload = { pools: { google: { "7d": { daily_timeline: dailyDates.map((dt) => ({ date: dt, avg_remaining_pct: 80, min_remaining_pct: 75, sample_count: 3 })) } } } };
const ovHide = V9.QuotaCaret.buildChartOverlay(dailyDates, t, { hideDots: true, binsPayload, stepHours: 24, soloModel: "gemini_hydrogen" });
const ovShow = V9.QuotaCaret.buildChartOverlay(dailyDates, t, { hideDots: false, binsPayload, stepHours: 24, soloModel: "gemini_hydrogen" });
console.log(JSON.stringify({
  all7, dailyFb6h, dailyFb12h,
  counts: { m: xLen(optM), s: xLen(optS), p: xLen(optP), ps: xLen(optPS) },
  poolDailyLen: xLen(poolDailyFb), projDailyLen: xLen(projDailyFb),
  poolSubLen: xLen(poolMsSub), projSubLen: xLen(projHierSub),
  poolSubNarrowLen: xLen(poolMsSubNarrow), projSubNarrowLen: xLen(projHierSubNarrow),
  ovHide: { showSymbol: ovHide.scatterSeries.showSymbol, showAllSymbol: ovHide.scatterSeries.showAllSymbol, symbolSize: ovHide.scatterSeries.symbolSize },
  ovShow: { showSymbol: ovShow.scatterSeries.showSymbol, showAllSymbol: ovShow.scatterSeries.showAllSymbol, symbolSize: ovShow.scatterSeries.symbolSize },
}));
""")
    expected_steps = {"6h": 6, "12h": 12, "1d": 24, "2d": 48, "1w": 168, "2w": 336, "1mo": 720}
    for r, sh in expected_steps.items():
        entry = out["all7"][r]
        assert entry["stepHours"] == sh and entry["binNote"] == r
        assert entry["sumA"] == 1280 and entry["sumB"] == 640
    assert out["all7"]["6h"]["len"] == 128 and out["all7"]["12h"]["len"] == 64 and out["all7"]["1d"]["len"] == 32
    assert out["all7"]["1mo"]["len"] == 2
    assert out["dailyFb6h"]["stepHours"] == 24 and out["dailyFb6h"]["binNote"] == "1d"
    assert out["dailyFb12h"]["stepHours"] == 24 and out["dailyFb12h"]["binNote"] == "1d"
    assert out["counts"] == {"m": 14, "s": 14, "p": 14, "ps": 14}
    assert out["poolDailyLen"] == 14 and out["projDailyLen"] == 14
    assert out["poolSubLen"] == 128 and out["projSubLen"] == 128
    assert out["poolSubNarrowLen"] == 64 and out["projSubNarrowLen"] == 64
    assert out["ovHide"] == {"showSymbol": False, "showAllSymbol": False, "symbolSize": 0}
    assert out["ovShow"] == {"showSymbol": True, "showAllSymbol": True, "symbolSize": 7}


def test_v550_density_tied_bar_borders_live_rerender() -> None:
    """Verify d2 1px seam vs d3/d4 0px transparent bar borders and live v9-density-changed rerenders."""
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_period_grid.js");
loadV9("v9_charts.js"); loadV9("v9_billing_pool_chart.js"); loadV9("v9_billing_project_chart.js");
const V9 = window.AgyV9;
const stackedIds = ["v9ModelChart", "v9SubagentChart", "v9ProjectChart", "v9ProjectCostOverTimeChart"];
const chartIds = [...stackedIds, "v9DailyPoolCostChart"];
const hosts = {}, calls = {};
chartIds.forEach((id) => {
  const el = seed("div", id, document.body);
  el.clientWidth = 720; el.clientHeight = 240;
  hosts[id] = el; calls[id] = [];
});
window.echarts = {
  init(dom) {
    let disposed = false;
    return {
      getDom: () => dom, getWidth: () => dom.clientWidth, getHeight: () => dom.clientHeight,
      isDisposed: () => disposed, dispose() { disposed = true; }, resize() {}, on() {}, dispatchAction() {},
      setOption(opt) { calls[dom.id].push(opt); },
    };
  },
};
const dates = ["2026-12-18", "2026-12-19", "2026-12-20", "2026-12-21"];
const vals = [10, 20, 15, 25], usd = [1.2, 2.4, 1.8, 3.0];
const bundle = {
  period: { timeframe: "month", horizon_mode: "to_date", start_date: dates[0], end_date: dates[3], live: true },
  model_series: { dates, keys: ["gemini_hydrogen"], layers: { gemini_hydrogen: vals }, token_layers: { gemini_hydrogen: vals.map((v) => v * 100) }, cost_layers: { gemini_hydrogen: usd } },
  subagent_series: { dates, keys: ["hydrogen-surgeon"], layers: { "hydrogen-surgeon": vals } },
  project_hierarchy: { dates, top_projects: [{ project_id: "p1", project_name: "Alpha", steps_series: vals, cost_series: usd }] },
  home_billing: {
    daily_cost_by_model: { dates, series: [{ model_key: "gemini_hydrogen", label: "Hydrogen", data: usd }] },
    daily_cost_by_project: { dates, series: [{ project_id: "p1", label: "Alpha", data: usd }] },
  },
};
V9.state.bundle = bundle; V9.state.cockpitView = "analytics"; V9.state.surfaceView = "analytics";
const grabBorders = (opt) => opt.series.filter((s) => s.type === "bar").map((s) => ({
  w: s.itemStyle.borderWidth, c: s.itemStyle.borderColor, rad: s.itemStyle.borderRadius,
  maxW: s.barMaxWidth ?? null, catGap: s.barCategoryGap ?? null, gap: s.barGap ?? null, catGapUndef: s.barCategoryGap === undefined,
}));
const snapStatic = () => {
  const t = V9.Charts.readThemeTokens(), [m, s, p] = V9.Charts.buildPrimaryDailyOptions(bundle, "steps", t, 720);
  const proj = V9.BillingProjectChart.buildProjectCostOption(bundle, { widthPx: 720 });
  return { m: grabBorders(m), s: grabBorders(s), p: grabBorders(p), proj: grabBorders(proj), seam: t.barSeam };
};
V9.applyDensity("d2");
const d2Static = snapStatic();
V9.Charts.renderAllCharts(bundle);
V9.BillingProjectChart.render(bundle, { hostEl: hosts.v9ProjectCostOverTimeChart });
const countsAfterInit = Object.fromEntries(stackedIds.map((id) => [id, calls[id].length]));

V9.applyDensity("d3");
flushRaf();
const countsAfterD3 = Object.fromEntries(stackedIds.map((id) => [id, calls[id].length]));
const d3Live = Object.fromEntries(stackedIds.map((id) => [id, grabBorders(calls[id][calls[id].length - 1])]));

V9.state.density = "d4"; document.documentElement.setAttribute("data-density", "d4");
const d4Static = snapStatic();

V9.applyDensity("d2");
flushRaf();
const countsAfterD2 = Object.fromEntries(stackedIds.map((id) => [id, calls[id].length]));
const d2Live = Object.fromEntries(stackedIds.map((id) => [id, grabBorders(calls[id][calls[id].length - 1])]));

loadV9("v9_bidirectional_plot.js");
const poolOpt = V9.BillingPoolChart.buildDailyModelCostOption(bundle, { widthPx: 720 });
V9.BillingPoolChart.renderDailyPoolCostChart(bundle, { hostEl: hosts.v9DailyPoolCostChart });
const poolInit = calls.v9DailyPoolCostChart.length;
V9.applyDensity("d3"); flushRaf();
const poolAfterD3 = calls.v9DailyPoolCostChart.length;
V9.state.density = "d4"; document.documentElement.setAttribute("data-density", "d4");
V9.applyDensity("d2"); flushRaf();
const poolAfterD2 = calls.v9DailyPoolCostChart.length;
const poolBars = (poolOpt?.series || []).filter((s) => s.type === "bar").map((s) => ({
  stack: s.stack, role: s._bidirRole, y: s.yAxisIndex, r: s.itemStyle?.borderRadius,
}));
const dimsUnchanged = chartIds.every((id) => hosts[id].clientWidth === 720 && hosts[id].clientHeight === 240);

console.log(JSON.stringify({ d2Static, d4Static, countsAfterInit, countsAfterD3, countsAfterD2, d3Live, d2Live, poolInit, poolAfterD3, poolAfterD2, poolBars, poolBidir: Boolean(poolOpt?.independentYSpan), dimsUnchanged }));
""")
    assert out["dimsUnchanged"] is True
    seam = out["d2Static"]["seam"].lower()
    for key in ("m", "s", "p", "proj"):
        for x in out["d2Static"][key]:
            assert x["w"] == 1 and x["c"].lower() == seam and x["rad"] == [1, 1, 0, 0]
            assert isinstance(x["maxW"], (int, float)) and x["maxW"] > 0 and x["catGap"] == "22%" and x["catGapUndef"] is False and x["gap"] is None
        assert out["d4Static"][key] == [{"w": 0, "c": "transparent", "rad": 0, "maxW": None, "catGap": "12%", "gap": "0%", "catGapUndef": False}]
    for cid in ("v9ModelChart", "v9SubagentChart", "v9ProjectChart", "v9ProjectCostOverTimeChart"):
        assert out["countsAfterD3"][cid] > out["countsAfterInit"][cid] and out["countsAfterD2"][cid] > out["countsAfterD3"][cid]
        assert out["d3Live"][cid] == [{"w": 0, "c": "transparent", "rad": 0, "maxW": None, "catGap": "12%", "gap": "0%", "catGapUndef": False}]
        for x in out["d2Live"][cid]:
            assert x["w"] == 1 and x["c"].lower() == seam and x["rad"] == [1, 1, 0, 0]
            assert isinstance(x["maxW"], (int, float)) and x["maxW"] > 0 and x["catGap"] == "22%" and x["catGapUndef"] is False and x["gap"] is None
    assert out["poolBidir"] is True
    assert out["poolAfterD3"] > out["poolInit"] and out["poolAfterD2"] > out["poolAfterD3"]
    assert out["poolBars"] == [{"stack": "tokens_pos", "role": "tokens", "y": 0, "r": 0}, {"stack": "steps_neg", "role": "steps", "y": 1, "r": 0}]


def test_v550_clamp_popover_to_viewport() -> None:
    """Verify clampPopoverToViewport keeps popovers >=12px from both viewport edges across 390..1440px."""
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_period_grid.js");
const PG = window.AgyV9.PeriodGrid, vws = [390, 680, 780, 800, 820, 860, 1440], popW = 304, results = [];
const wrap = seed("div", "v9PeriodWrap", document.body), pop = seed("div", "v9PeriodPopover", wrap, "v9-popover v9-period-popover");
pop.clientWidth = popW; pop.offsetWidth = popW; pop.offsetParent = wrap;
const numPx = (v) => (v != null && v !== "" && v !== "auto" ? parseFloat(v) : NaN);
for (const vw of vws) {
  window.innerWidth = vw; document.documentElement.clientWidth = vw; window.visualViewport = { width: vw };
  for (const side of ["left", "right"]) {
    const pLeft = side === "left" ? 20 : vw - 90, pRight = side === "left" ? 100 : vw - 10;
    const baseLeft = side === "left" ? pRight - popW : pLeft;
    wrap.getBoundingClientRect = () => ({ left: pLeft, right: pRight, width: pRight - pLeft, top: 44, bottom: 76, height: 32 });
    Object.keys(pop.style).forEach((k) => { if (typeof pop.style[k] !== "function") delete pop.style[k]; });
    pop.getBoundingClientRect = () => {
      const s = pop.style, isFix = (s.position || s.getPropertyValue("position")) === "fixed";
      const oL = isFix ? 0 : pLeft, oR = isFix ? vw : pRight;
      const lv = numPx(s.left || s["inset-inline-start"] || s.insetInlineStart || s["inset-inline"] || s.insetInline);
      const rv = numPx(s.right || s["inset-inline-end"] || s.insetInlineEnd);
      let x = Number.isFinite(lv) ? oL + lv : (Number.isFinite(rv) ? oR - rv - popW : baseLeft);
      const tm = /translateX\(\s*([+-]?[\d.]+)px\s*\)/i.exec(s.transform || s.getPropertyValue("transform") || "");
      if (tm) x += parseFloat(tm[1]);
      return { left: x, right: x + popW, width: popW, top: 82, bottom: 382, height: 300 };
    };
    PG.clampPopoverToViewport(pop);
    const r = pop.getBoundingClientRect();
    results.push({ vw, side, left: r.left, right: r.right });
  }
}
console.log(JSON.stringify({ results }));
""")
    assert len(out["results"]) == 14
    for row in out["results"]:
        assert row["left"] >= 12 and row["right"] <= row["vw"] - 12, f"Popover out of bounds: {row}"



def test_v550_backend_early_ytd_slots_and_wire_budget() -> None:
    """Verify early YTD (<=92d) 1h slots vs >92d/last_year/year_rolling 24h slots and <20KB wire cap."""
    days_15 = [f"2026-01-{d:02d}" for d in range(1, 16)]
    days_92 = [f"2026-{(i // 30) + 1:02d}-{(i % 28) + 1:02d}" for i in range(92)]
    days_93 = days_92 + ["2026-04-03"]

    lbls_15, _, step_15, res_15 = build_base_slot_grid("ytd", days_15, "2026-01-15", 12)
    assert step_15 == 1 and res_15 == "1h base slots" and len(lbls_15) == 14 * 24 + 13

    _, _, step_92, res_92 = build_base_slot_grid("ytd", days_92, "2026-04-02", 12)
    assert step_92 == 1 and res_92 == "1h base slots"

    lbls_93, _, step_93, res_93 = build_base_slot_grid("ytd", days_93, "2026-04-03", 12)
    assert step_93 == 24 and res_93 == "24h daily" and len(lbls_93) == 93

    for pk in ("last_year", "year_rolling"):
        _, _, step_yr, res_yr = build_base_slot_grid(pk, days_15, "2026-01-15", 12)
        assert step_yr == 24 and res_yr == "24h daily"

    assert WIRE_INNER_CAP_BYTES == 18500
    assert within_wire_budget("x" * WIRE_INNER_CAP_BYTES) is True
    assert within_wire_budget("x" * (WIRE_INNER_CAP_BYTES + 1)) is False
    assert len(json.dumps("x" * WIRE_INNER_CAP_BYTES, ensure_ascii=False).encode("utf-8")) < 20480


def test_v550_roadmap_6x_docs_and_hygiene_budgets() -> None:
    """Verify ROADMAP 5.5/6.x contracts, site docs Ch 10, bundle/PWA registration, and <=500L hygiene."""
    roadmap = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    shipped_idx, planned_idx = roadmap.index("## [Shipped]"), roadmap.index("## [Planned]")
    shipped_sec, planned_sec = roadmap[shipped_idx:planned_idx], roadmap[planned_idx:]
    assert "### NEXUS-5.6.4" in shipped_sec and "### NEXUS-5.6.1" in shipped_sec and "### NEXUS-5.6.0" in shipped_sec and "### NEXUS-5.6.4" not in planned_sec and "### NEXUS-5.6.1" not in planned_sec and "### NEXUS-5.6.0" not in planned_sec
    assert "### NEXUS-5.5.3" in shipped_sec and "### NEXUS-5.5.3" not in planned_sec
    assert "### NEXUS-5.5.2" in shipped_sec
    for heading in ("### NEXUS-6.0.0", "### NEXUS-6.1.0", "### NEXUS-6.2.0"):
        assert heading in planned_sec
    for phrase in ("Tier 1", "Tier 2", "Tier 3", "Agent Self-Rework", "Agent Code Survival", "Multi-Host LAN", "CI polling backoff", "XML chip"):
        assert phrase in planned_sec

    docs_builder = (REPO_ROOT / "scripts" / "site_docs_builder.py").read_text(encoding="utf-8")
    assert '"doc-roadmap", 10, GROUPS[3], "Roadmap (5.6 & 6.x)"' in docs_builder

    bundles_py = (REPO_ROOT / "scripts" / "build_web_bundles.py").read_text(encoding="utf-8")
    assert "web/v9/v9_period_grid.js" in bundles_py and "web/v9/v9_period_grid.css" in bundles_py
    assert "v9/v9_period_grid.js" in PWA_ASSETS and "v9/v9_period_grid.css" in PWA_ASSETS

    def _css_block(css: str, hdr_re: str) -> str:
        m = re.search(hdr_re + r"\s*\{", css)
        assert m, f"Missing CSS block: {hdr_re}"
        depth, i = 1, m.end()
        while i < len(css) and depth > 0:
            depth += (1 if css[i] == "{" else (-1 if css[i] == "}" else 0))
            i += 1
        return css[m.end():i - 1]

    pgrid_css = (V9_DIR / "v9_period_grid.css").read_text(encoding="utf-8")
    assert "!important" not in pgrid_css and not EMOJI_RE.search(pgrid_css)
    assert re.search(r"#v9PeriodWrap\s*\{[^}]*position:\s*relative\s*;", pgrid_css)
    pg_680 = _css_block(pgrid_css, r"@media\s*\(\s*min-width:\s*680px\s*\)")
    assert re.search(r"inset-inline-end:\s*0\b", pg_680) and re.search(r"inset-inline-start:\s*auto\b", pg_680)

    quota_css = (V9_DIR / "v9_quota_cards.css").read_text(encoding="utf-8")
    assert "!important" not in quota_css and not EMOJI_RE.search(quota_css)
    qc_960 = _css_block(quota_css, r"@media\s*\(\s*max-width:\s*960px\s*\)")
    assert "#v9KpiGrid" in qc_960 and "repeat(2, minmax(0, 1fr))" in qc_960

    core_modules = (
        "web/v9/v9_period_grid.js",
        "web/v9/v9_period_grid.css",
        "web/v9/v9_charts.js",
        "web/v9/v9_billing_pool_chart.js",
        "web/v9/v9_billing_project_chart.js",
        "web/v9/v9_quota_caret.js",
        "web/v9/v9_ui_shared.js",
        "web/v9/v9_project_view.js",
        "src/agy_nexus/stats_series.py",
        "src/agy_nexus/hygiene.py",
        "src/agy_nexus/web_routes.py",
    )
    for rel in core_modules:
        line_count = len((REPO_ROOT / rel).read_text(encoding="utf-8").splitlines())
        assert line_count <= 500, f"{rel} exceeded 500L hygiene budget ({line_count}L)"
