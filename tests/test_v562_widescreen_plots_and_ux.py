#!/usr/bin/env python3
"""tests/test_v562_widescreen_plots_and_ux.py -- Hermetic v5.6.4 Contracts (D1-D6)."""
from __future__ import annotations

import json, re, subprocess
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from agy_nexus.pool_cost_series import _aggregate_ms_if_needed
from agy_nexus.stream_drops import enrich_bundle_error_counts
from agy_nexus.web_routes import PWA_ASSETS

REPO_ROOT = Path(__file__).resolve().parents[1]
V9_DIR = REPO_ROOT / "web" / "v9"
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")


def _extract_css_block(css_text: str, marker: str) -> str:
    idx = css_text.find(marker)
    assert idx != -1, f"Missing CSS block marker: {marker}"
    open_b = css_text.find("{", idx)
    assert open_b != -1
    depth = 0
    for pos in range(open_b, len(css_text)):
        if css_text[pos] == "{":
            depth += 1
        elif css_text[pos] == "}":
            depth -= 1
            if depth == 0:
                return css_text[open_b + 1 : pos]
    raise AssertionError(f"Unclosed CSS block for {marker}")


_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, sStore = {}, rafQueue = [], timerQueue = [], roList = [];
let nextRafId = 1, nextTimerId = 1;
const unescHtml = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID_TAGS = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","line"]);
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
const matchesSel = (n, s) => splitSel(s).some((p) => { const parts = p.split(/\s+/).filter(Boolean); if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false; let cur = n.parentElement; for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; } return true; });
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function parseHtmlFragment(html) {
  const root = { children: [] }, stack = [root], re = /<\/?([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g; let m;
  while ((m = re.exec(html))) {
    if (m[3] !== undefined) { stack[stack.length - 1].children.push({ nodeType: 3, textContent: unescHtml(m[3]), children: [] }); continue; }
    const raw = m[0], tag = m[1].toLowerCase(), attrStr = m[2] || "";
    if (raw.startsWith("</")) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; } continue; }
    const el = mkEl(tag, ""), are = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g; let am;
    while ((am = are.exec(attrStr))) { if (am[1] !== "/") el.setAttribute(am[1], unescHtml(am[2] ?? am[3] ?? am[4] ?? "")); }
    const par = stack[stack.length - 1]; if (par.appendChild) par.appendChild(el); else par.children.push(el);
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
    get parentNode() { return this.parentElement; }, get childNodes() { return this.children; }, get firstChild() { return this.children[0] || null; },
    get firstElementChild() { return this.children.find((c) => c && c.nodeType === 1) || null; },
    get nextSibling() { const k = this.parentElement?.children; const i = k ? k.indexOf(this) : -1; return i >= 0 && i + 1 < k.length ? k[i + 1] : null; },
    get nextElementSibling() { const k = this.parentElement?.children; if (!k) return null; for (let i = k.indexOf(this) + 1; i < k.length; i++) if (k[i]?.nodeType === 1) return k[i]; return null; },
    get tHead() { return this.children.find((c) => c.tagName === "THEAD") || null; },
    get rows() { return this.children.filter((c) => c.tagName === "TR"); },
    get cells() { return this.children.filter((c) => c.tagName === "TH" || c.tagName === "TD"); },
    get options() { return this.children.filter((c) => c.tagName === "OPTION"); },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false,
    isConnected: true, scrollLeft: 0, scrollTop: 0, scrollWidth: 0, clientWidth: 640, clientHeight: 200, offsetWidth: 0, offsetHeight: 0, _text: "", _html: "",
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
    replaceChildren(...items) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node.append(...items); },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const idx = ref ? node.children.indexOf(ref) : -1; if (idx >= 0) node.children.splice(idx, 0, c); else node.children.push(c); return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; },
    scrollIntoView(arg) { node._scrolledIntoView = arg || true; },
    getBoundingClientRect() { return node._rect || { left: 100, top: 100, right: 100 + (node.clientWidth || 16), bottom: 100 + (node.clientHeight || 16), width: node.clientWidth || 16, height: node.clientHeight || 16 }; },
    matches(sel) { return sel === ":popover-open" ? Boolean(node._popOpen) : matchesSel(node, sel); },
    showPopover() { node._popOpen = true; }, hidePopover() { node._popOpen = false; }, showModal() { node.open = true; }, close() { node.open = false; },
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
function ResizeObserverMock(cb) { this.cb = cb; this.targets = []; this.disconnected = false; roList.push(this); }
ResizeObserverMock.prototype.observe = function(el) { this.targets.push(el); }; ResizeObserverMock.prototype.disconnect = function() { this.disconnected = true; };
const ctx = {
  URL, URLSearchParams, Intl, encodeURIComponent, process, console, ResizeObserver: ResizeObserverMock,
  HTMLElement: { prototype: { popover: "" } }, HTMLDialogElement: { prototype: { closedBy: "any" } },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); }, CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  getComputedStyle: () => ({ fontSize: "16px", getPropertyValue: () => "" }), matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: (k) => (k in sStore ? sStore[k] : null), setItem: (k, v) => { sStore[k] = String(v); }, removeItem: (k) => { delete sStore[k]; } },
  navigator: { clipboard: { writeText: async () => true } }, innerWidth: 1440, innerHeight: 900,
  location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" }, history: { replaceState() {} }, document, scrollTo() {},
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  requestAnimationFrame: (fn) => { const id = nextRafId++; rafQueue.push({ id, fn }); return id; }, cancelAnimationFrame: (id) => { const i = rafQueue.findIndex((x) => x.id === id); if (i >= 0) rafQueue.splice(i, 1); },
  setTimeout: (fn) => { const id = nextTimerId++; timerQueue.push({ id, fn }); return id; }, clearTimeout: (id) => { const i = timerQueue.findIndex((x) => x.id === id); if (i >= 0) timerQueue.splice(i, 1); },
  setInterval: () => 0, clearInterval() {},
};
ctx.window = ctx.globalThis = ctx;
ctx.seed = (tag, id, parent, cls, attrs) => { const n = mkEl(tag, id); if (cls) n.className = cls; if (attrs) Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); (parent || body).appendChild(n); return n; };
ctx.flushRaf = () => { const run = rafQueue.splice(0, rafQueue.length); run.forEach((x) => x.fn()); return run.length; };
ctx.flushTimers = () => { const run = timerQueue.splice(0, timerQueue.length); run.forEach((x) => x.fn()); return run.length; };
ctx.roList = roList;
vm.createContext(ctx);
"""


def _run_node(script_body: str) -> dict[str, Any]:
    full_js = (
        f'{_NODE_VM_BASE}\nconst loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);\nctx.loadV9 = loadV9;\n'
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_d1_widescreen_plots_heatmap_cap_and_resize_observers() -> None:
    """D1: Wide-screen CSS heights + landscape guard, <=18px heatmap cap, Errors SVG RO & ECharts height RO."""
    css = (V9_DIR / "v9_widescreen_plots.css").read_text(encoding="utf-8")
    assert "!important" not in css and not EMOJI_RE.findall(css)
    views_blk = _extract_css_block(css, "@layer views {")
    for mq, d_h, c_h, p_h, s_h, e_r in (
        ("@media (min-width: 1100px)", "360px", "320px", "240px", "400px", "minmax(160px, 200px) auto"),
        ("@media (min-width: 1440px)", "400px", "360px", "276px", "460px", "minmax(190px, 224px) auto"),
        ("@media (min-width: 2200px)", "440px", "390px", "300px", "520px", "minmax(210px, 240px) auto"),
    ):
        blk = _extract_css_block(views_blk, mq)
        assert f"block-size: {d_h}" in blk and f"block-size: {c_h}" in blk and f"block-size: {p_h}" in blk and f"min-height: {s_h}" in blk and e_r in blk
    land_blk = _extract_css_block(_extract_css_block(css, "@layer utilities {"), "@media (max-height: 480px)")
    assert "dvh" in land_blk and "min-height: 230px" in land_blk and "minmax(78px, 110px)" in land_blk
    heat_gap_blk = _extract_css_block(_extract_css_block(css, "@layer utilities {"), "@media (max-width: 1199px)")
    assert ".v9-heat-scroll" in heat_gap_blk and "padding-block-end: 8px" in heat_gap_blk

    out = _run_node(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_heatmap.js");
loadV9("v9_errors_card.js"); loadV9("vendor/echarts-layout-defaults.js");
const V9 = window.AgyV9, heatHost = seed("div", "v9HeatHost", document.body); heatHost.clientWidth = 0;
const hm = {};
for (const vw of [1440, 2200, 2560]) { window.innerWidth = vw; hm[vw] = { g53: V9.Heatmap.resolveGridGeometry(53, heatHost), g80: V9.Heatmap.resolveGridGeometry(80, heatHost) }; }
const errHost = seed("section", "v9ErrorsCard", document.body);
V9.ErrorsCard.render({ error_summary: { total_errors: 4, total_calls: 100, success_rate_pct: 96.0, daily_stacked: [{ date: "2026-12-26", total: 2, rate_limit_429: 2 }, { date: "2026-12-27", total: 2, timeout_stream_drop: 2 }], by_category: [] } });
const chartEl = errHost.querySelector("#v9ErrorChart"), initVb = chartEl.querySelector("svg.v9-err-strip").getAttribute("viewBox"), initHtml = chartEl.innerHTML;
const errRo = roList[roList.length - 1];
chartEl.querySelector(".v9-err-plot-canvas").clientWidth = 960; chartEl.querySelector(".v9-err-plot-canvas").clientHeight = 210;
errRo.cb(); flushRaf();
const vbWide = chartEl.querySelector("svg.v9-err-strip").getAttribute("viewBox");
chartEl.querySelector(".v9-err-plot-canvas").clientWidth = 960; chartEl.querySelector(".v9-err-plot-canvas").clientHeight = 240;
errRo.cb(); flushRaf();
const vbTall = chartEl.querySelector("svg.v9-err-strip").getAttribute("viewBox");
const ecHost = seed("div", "ecTestHost", document.body); ecHost.clientWidth = 800; ecHost.clientHeight = 320;
const resizeCalls = [];
const stopEc = window.QuietEChartsDefaults.observeChartResize(ecHost, { resize(arg) { resizeCalls.push(arg); }, isDisposed: () => false });
ecHost.clientHeight = 400; roList[roList.length - 1].cb(); flushRaf(); stopEc();
console.log(JSON.stringify({ hm, hasPar: initHtml.includes("preserveAspectRatio"), initVb, vbWide, vbTall, resizeCalls }));
""")
    for vw in ("1440", "2200", "2560"):
        assert out["hm"][vw]["g53"]["cellPx"] == 18 and out["hm"][vw]["g80"]["cellPx"] <= 18
    assert not out["hasPar"] and out["initVb"] == "0 0 640 200" and out["vbWide"] == "0 0 960 210" and out["vbTall"] == "0 0 960 240"
    assert out["resizeCalls"] == [{"width": 800, "height": 400}]


def test_d2_top_edge_contour_labels_and_speed_heights() -> None:
    """D2: Top-edge contour labels at y=39 < y0=46, Cache Hit Rate fallback for legacy pace opts, topPad=30 when contours hidden, narrow/wide & height tiers."""
    out = _run_node(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_speed_log.js"); loadV9("v9_speed_plot.js");
const V9 = window.AgyV9, host = seed("div", "v9SpeedPlotHost", document.body);
const data = {
  by_role: [{ key: "lead-architect", label: "lead-architect", runs: 5, tokens: 120000, cache: 70, sps: 0.6 }, { key: "gemini-surgeon", label: "gemini-surgeon", runs: 5, tokens: 300000, cache: 65, sps: 25 }],
  runs: [{ id: "r1", r: "lead-architect", tokens: 20000, cache: 50, sps: 0.6, b: "5h", e: "H" }, { id: "r2", r: "gemini-surgeon", tokens: 800000, cache: 80, sps: 25, b: "7d", e: "M" }],
  effort_medians: { subagents: [] },
};
const renderAt = (w, extra = {}) => {
  host.clientWidth = w;
  V9.SpeedPlot.renderPlot(host, Object.assign({ data, view: "subagents", xKey: "tokens", yKey: "cache", preset: "cache" }, extra));
  const svg = host.querySelector("svg.v9-speed-svg");
  const yCap = svg.querySelectorAll(".v9-speed-axis-cap").map((n) => ({ txt: n.textContent, y: Number(n.getAttribute("y")) }));
  const lbls = svg.querySelectorAll(".v9-speed-contour-lbl").map((n) => ({ txt: n.textContent, x: Number(n.getAttribute("x")), y: Number(n.getAttribute("y")), anchor: n.getAttribute("text-anchor") }));
  const yTicks = svg.querySelectorAll(".v9-speed-tick-lbl").filter((n) => n.getAttribute("text-anchor") === "end").map((n) => n.textContent);
  const grids = svg.querySelectorAll(".v9-speed-grid-line").map((n) => Number(n.getAttribute("y1")));
  return { h: Number(svg.getAttribute("height")), yCap, lbls, yTicks, topGridY: Math.min(...grids) };
};
const wide = renderAt(960), narrow = renderAt(420), hiddenC = renderAt(960, { showContours: false }), paceLegacy = renderAt(960, { yKey: "sps", preset: "pace" });
const heights = [420, 700, 960, 1300, 1600].map((w) => renderAt(w).h);
const dom = V9.SpeedLog.computeLogDomain([20000, 800000]);
const parseTok = (txt) => { const m = /^([0-9.]+)(k|M)?\b/.exec(txt); return m ? Number(m[1]) * (m[2] === "M" ? 1e6 : (m[2] === "k" ? 1e3 : 1)) : 0; };
const expectedXs = wide.lbls.map((l) => Number(dom.sx(10 * parseTok(l.txt), 48, 940).toFixed(1)));
console.log(JSON.stringify({ wide, narrow, hiddenC, paceLegacy, heights, expectedXs }));
""")
    wide, narrow, hiddenC, paceLegacy = out["wide"], out["narrow"], out["hiddenC"], out["paceLegacy"]
    assert wide["topGridY"] == 46 and wide["yCap"][0]["y"] == 12 and wide["yCap"][0]["txt"] == "Cache Hit Rate %" and len(wide["lbls"]) >= 2
    assert all(l["y"] == 39 and l["y"] < wide["topGridY"] and "uncached eq" in l["txt"] for l in wide["lbls"])
    for lbl, ex in zip(wide["lbls"], out["expectedXs"]):
        assert lbl["x"] == (936 if lbl["anchor"] == "end" else ex)
    sorted_lbls = sorted(wide["lbls"], key=lambda l: l["x"])
    assert all(b["x"] - a["x"] > 24 for a, b in zip(sorted_lbls, sorted_lbls[1:]))
    assert len(narrow["lbls"]) >= 1 and all(l["y"] == 39 and l["txt"].endswith(" eq") and "uncached eq" not in l["txt"] for l in narrow["lbls"])
    assert hiddenC["lbls"] == [] and hiddenC["topGridY"] == 30 and out["heights"] == [250, 310, 400, 460, 520]
    assert paceLegacy["topGridY"] == 46 and paceLegacy["yCap"][0]["txt"] == "Cache Hit Rate %" and len(paceLegacy["lbls"]) >= 2 and paceLegacy["yTicks"] == wide["yTicks"]


def test_d3_dedicated_errors_column_tables_unified_and_python_enrichment() -> None:
    """D3: Models/Subagents/Projects/Sessions ERRORS column, L-M-H cell alignment & enrich_bundle_error_counts."""
    bundle: dict[str, Any] = {
        "model_usage_vs_target": [{"model_key": "gemini_4_hydrogen", "label": "Gemini 4 Hydrogen", "actual_calls": 40, "steps": 80, "est_tokens": 4000, "actual_pct": 100}],
        "subagent_list": [{"role": "flash-surgeon", "runs": 8, "steps": 50, "tokens": 2500, "dominant_model_label": "Gemini 4 Hydrogen"}],
        "sessions": [{"conversation_id": "sess-1", "window_steps": 50}],
        "project_hierarchy": {
            "top_projects": [{"project_id": "p1", "project_name": "Alpha", "window_steps": 100, "window_tokens": 5000, "active_sessions_count": 1, "total_sessions": 1, "sessions": [{"conversation_id": "sess-1", "title": "Main", "window_steps": 50, "window_tokens": 2500, "project_id": "p1"}]}],
            "other_projects": {"is_rollup": True, "window_steps": 20, "projects": [{"project_id": "p2", "project_name": "Beta", "window_steps": 20}], "sessions": [{"conversation_id": "sess-2", "window_steps": 20, "project_id": "p2"}]},
            "idle_projects": [{"project_id": "p3", "project_name": "Idle", "window_steps": 0, "sessions": []}],
        },
    }
    enrich_bundle_error_counts(bundle, {"by_model": {"gemini_4_hydrogen": {"error_count": 2}}, "by_role": {"gemini-surgeon": {"error_count": 3}}, "by_project": {"p1": {"error_count": 4}, "p2": {"error_count": 1}}, "by_session": {"sess-1": {"error_count": 4}, "sess-2": {"error_count": 1}}})
    assert bundle["model_usage_vs_target"][0]["error_count"] == 2 and bundle["model_usage_vs_target"][0]["error_rate_pct"] == 5.0
    assert bundle["subagent_list"][0]["error_count"] == 3 and bundle["subagent_list"][0]["error_rate_pct"] == 6.0
    assert bundle["sessions"][0]["error_count"] == 4 and bundle["sessions"][0]["error_rate_pct"] == 8.0
    p1, other = bundle["project_hierarchy"]["top_projects"][0], bundle["project_hierarchy"]["other_projects"]
    assert p1["error_count"] == 4 and p1["error_rate_pct"] == 4.0 and p1["sessions"][0]["error_count"] == 4
    assert other["projects"][0]["error_count"] == 1 and other["projects"][0]["error_rate_pct"] == 5.0 and other["sessions"][0]["error_count"] == 1

    out = _run_node(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_table_sort.js");
loadV9("v9_opposing_caliper.js"); loadV9("v9_workload_diff.js"); loadV9("v9_workload_tables.js"); loadV9("v9_project_view.js"); loadV9("v9_workload_unified.js");
const V9 = window.AgyV9, stack = seed("div", "v9DailyStack", document.body);
const mCard = seed("article", "v9ModelCard", stack); seed("div", "v9ModelChart", mCard);
const mTbl = seed("table", "", mCard, "v9-table", { "data-v9-table": "models" }); seed("thead", "", mTbl); seed("tbody", "v9ModelTableBody", mTbl);
const sCard = seed("article", "v9SubCard", stack); seed("div", "v9SubagentChart", sCard);
const sTbl = seed("table", "", sCard, "v9-table", { "data-v9-table": "subagents" }); seed("thead", "", sTbl); seed("tbody", "v9SubagentTableBody", sTbl);
const pCard = seed("article", "v9ProjCard", stack); seed("div", "v9ProjectChart", pCard); seed("div", "v9ProjTableWrap", pCard);
const b = {
  period: { resolution: "1d" },
  model_usage_vs_target: [{ model_key: "m_low", label: "Model Low", actual_calls: 20, steps: 20, est_tokens: 1000, actual_pct: 60, error_count: 1 }, { model_key: "m_hi", label: "Model High", actual_calls: 10, steps: 10, est_tokens: 500, actual_pct: 40, error_count: 7 }],
  subagent_list: [{ role: "repo-scout", runs: 5, steps: 20, tokens: 800, error_count: 0, dominant_model_label: "Model Low" }, { role: "gemini-surgeon", runs: 4, steps: 40, tokens: 2000, error_count: 6, dominant_model_label: "Model High" }],
  project_hierarchy: { top_projects: [{ project_id: "p1", project_name: "Alpha", window_steps: 90, window_tokens: 4000, active_sessions_count: 1, total_sessions: 2, error_count: 5, sessions: [{ conversation_id: "c1", title: "S1", window_steps: 90, window_tokens: 4000, error_count: 5 }] }, { project_id: "p2", project_name: "Beta", window_steps: 30, window_tokens: 1000, active_sessions_count: 1, total_sessions: 1, error_count: 0, sessions: [] }] },
  difficulty_workload: {
    models: { m_low: { H: { steps: 10, calls: 10, error_count: 1 }, L: { steps: 10, calls: 10, error_count: 0 } }, m_hi: { H: { steps: 10, calls: 10, error_count: 7 } } },
    subagents: { "repo-scout": { H: { steps: 10, calls: 2, error_count: 0 }, L: { steps: 10, calls: 3, error_count: 0 } }, "gemini-surgeon": { H: { steps: 40, calls: 4, error_count: 6 } } },
    projects: { p1: { H: { steps: 50, calls: 1, error_count: 4 }, L: { steps: 40, calls: 1, error_count: 1 } } },
    sessions: { c1: { H: { steps: 50, calls: 1, error_count: 3 }, L: { steps: 40, calls: 1, error_count: 2 } } },
  },
};
const sortKeyCols = (tbl) => Array.from(tbl.tHead.rows[0].cells).map((th) => th.querySelector("[data-sort-key]")?.getAttribute("data-sort-key") || "");
const colText = (tbl, row, key) => { const idx = sortKeyCols(tbl).indexOf(key); return idx >= 0 && row.cells[idx] ? row.cells[idx].textContent.trim() : ""; };
V9.TableSort.setSort("models", "errors", "desc"); V9.TableSort.setSort("subagents", "errors", "desc"); V9.TableSort.setSort("projects", "errors", "desc");
V9.WorkloadTables.renderModelSection(b); V9.WorkloadTables.renderSubagentSection(b); V9.ProjectView.renderTopProjectsTable(b, {});
const mRow0 = mTbl.querySelectorAll("tbody tr")[0], sRow0 = sTbl.querySelectorAll("tbody tr")[0], pTbl = document.querySelector('#v9ProjTableWrap table[data-v9-table="projects"]'), pRow0 = pTbl.querySelectorAll("tbody tr")[0];
const mSortAfter = V9.TableSort.getSort("models").key, sSortAfter = V9.TableSort.getSort("subagents").key, pSortAfter = V9.TableSort.getSort("projects").key;
const mCalls = colText(mTbl, mRow0, "calls"), mErr = colText(mTbl, mRow0, "errors");
const sColKeys = sortKeyCols(sTbl), sRuns = colText(sTbl, sRow0, "runs"), sErr = colText(sTbl, sRow0, "errors");
const pErr = colText(pTbl, pRow0, "errors");
V9.WorkloadUnified.init(b, () => {}, {}); V9.WorkloadUnified.setDifficulty("split");
V9.WorkloadUnified.setTab("models"); const mSplitCells = document.querySelectorAll("#v9ModelTableBody tr")[0].cells.length, mSplitErrs = document.querySelectorAll('#v9ModelTableBody tr [data-col="errors"] .v9-inline-err-pill').map((n) => n.textContent);
V9.WorkloadUnified.setTab("subagents"); const sSplitRow0 = document.querySelectorAll("#v9SubagentTableBody tr")[0], sSplitCells = sSplitRow0.cells.length, sSplitRuns = sSplitRow0.querySelector('[data-col="runs"]')?.textContent?.trim() || "", sSplitErrs = document.querySelectorAll('#v9SubagentTableBody tr [data-col="errors"] .v9-inline-err-pill').map((n) => n.textContent);
V9.WorkloadUnified.setTab("projects"); const pSplitCells = document.querySelectorAll("#v9ProjTableBody tr")[0].cells.length;
const scopedB = Object.assign({}, b, { project_scope: { project_id: "p1", project_name: "Alpha" }, project_sessions_series: { sessions: [{ conversation_id: "c1", title: "S1", window_steps: 90, window_tokens: 4000, error_count: 5 }], labels: { c1: "S1" } } });
V9.TableSort.setSort("sessions", "errors", "desc"); V9.WorkloadUnified.setDifficulty("combined"); V9.ProjectView.renderProjectSessionsCard(scopedB, {});
const sessSortAfter = V9.TableSort.getSort("sessions").key, sessCols = document.querySelectorAll('#v9ProjTableWrap table[data-v9-table="sessions"] thead th').length;
V9.WorkloadUnified.sync(scopedB, () => {}, {}); V9.WorkloadUnified.setDifficulty("split");
const sessSplitCells = document.querySelectorAll("#v9ProjSessionTableBody tr")[0].cells.length;
console.log(JSON.stringify({ mTh: mTbl.tHead.rows[0].cells.length, mSortAfter, mCalls, mErr, sTh: sTbl.tHead.rows[0].cells.length, sSortAfter, sColKeys, sRuns, sErr, pTh: pTbl.tHead.rows[0].cells.length, pSortAfter, pErr, mSplitCells, mSplitErrs, sSplitCells, sSplitRuns, sSplitErrs, pSplitCells, sessSortAfter, sessCols, sessSplitCells }));
""")
    assert out["mTh"] == 8 and out["mSortAfter"] == "errors" and out["mCalls"] == "10" and out["mErr"] == "7"
    assert out["sTh"] == 8 and out["sSortAfter"] == "errors" and out["sColKeys"] == ["label", "tok_per_step", "tokens", "steps", "runs", "avg_steps", "dominant_model", "errors"] and out["sRuns"] == "4" and out["sErr"] == "6"
    assert out["pTh"] == 9 and out["pSortAfter"] == "errors" and out["pErr"] == "5"
    assert out["mSplitCells"] == 8 and out["mSplitErrs"] == ["7", "1"] and out["sSplitCells"] == 8 and out["sSplitRuns"] == "1" and out["sSplitErrs"] == ["6"] and out["pSplitCells"] == 9
    assert out["sessSortAfter"] == "errors" and out["sessCols"] == 9 and out["sessSplitCells"] == 9


def test_d4_matrix_unlock_1y1d_1qtr6h_borderless_and_python_agg() -> None:
    """D4: MAX_RENDERABLE_BUCKETS=420, 1y@1d & 1qtr@6h unlocked >=760px, borderless >120 bins & 420d Python agg."""
    out = _run_node(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_period_grid.js");
const PG = window.AgyV9.PeriodGrid, UI = window.AgyV9.UiShared, nowDate = new Date("2026-12-27T12:00:00Z");
const evalAt = (tf, mode, res, w) => PG.evaluateCellState(tf, mode, res, w, { nowDate });
const wide = { yRoll: evalAt("year", "rolling", "1d", 800), yTd: evalAt("year", "to_date", "1d", 1440), qRoll: evalAt("quarter", "rolling", "6h", 760), qTd: evalAt("quarter", "to_date", "6h", 2560) };
const narrow = { yPhone: evalAt("year", "rolling", "1d", 290), yFold: evalAt("year", "rolling", "1d", 740), qPhone: evalAt("quarter", "rolling", "6h", 290), qFold: evalAt("quarter", "rolling", "6h", 740) };
window.AgyV9.state.density = "d2";
console.log(JSON.stringify({ cap: PG.MAX_RENDERABLE_BUCKETS, wide, narrow, dense364: UI.resolveBarDensityStyle("#ffffff", 364, 28), norm30: UI.resolveBarDensityStyle("#ffffff", 30, 28) }));
""")
    assert out["cap"] == 420
    assert all(not cell["muted"] for cell in out["wide"].values()) and all(cell["muted"] for cell in out["narrow"].values())
    assert out["dense364"] == {"borderColor": "transparent", "borderWidth": 0, "barCategoryGap": "0%", "barGap": "0%", "borderRadius": 0, "barMaxWidth": None}
    assert out["norm30"]["borderWidth"] == 1 and out["norm30"]["borderColor"] == "#ffffff"

    start = date(2025, 11, 1)
    ms_420 = {"resolution": "daily", "step_hours": 24, "dates": [(start + timedelta(days=i)).isoformat() for i in range(420)], "layers": {"m1": [1] * 420}}
    ms_421 = {"resolution": "daily", "step_hours": 24, "dates": [(start + timedelta(days=i)).isoformat() for i in range(421)], "layers": {"m1": [1] * 421}}
    ms_100h = {"resolution": "hourly", "step_hours": 1, "dates": [f"{(start + timedelta(days=i)).isoformat()} 00:00" for i in range(100)], "layers": {"m1": [2] * 100}}
    agg420, agg421, agg100h = _aggregate_ms_if_needed(ms_420), _aggregate_ms_if_needed(ms_421), _aggregate_ms_if_needed(ms_100h)
    assert agg420 is not None and agg420["step_hours"] == 24 and len(agg420["dates"]) == 420
    assert agg421 is not None and agg421["step_hours"] == 168 and agg421["resolution"] == "weekly"
    assert agg100h is not None and agg100h["step_hours"] == 24 and agg100h["resolution"] == "daily" and len(agg100h["dates"]) == 100


def test_d5_efficiency_map_projects_actions_and_sticky_css() -> None:
    """D5: Efficiency Map -> Projects sticky Actions header + 2 buttons, empty rollup, stopPropagation & border-collapse."""
    blk = _extract_css_block((V9_DIR / "v9_tables_singleline.css").read_text(encoding="utf-8"), '.v9-speed-table[data-v9-table="speed_projects"]')
    assert "border-collapse: separate;" in blk and "border-spacing: 0;" in blk

    out = _run_node(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_table_sort.js");
loadV9("v9_speed_actions.js"); loadV9("v9_speed_plot.js"); loadV9("v9_speed_card.js");
const V9 = window.AgyV9, card = seed("article", "v9SpeedCard", document.body);
const bundle = { speed_first_pass: { total_runs: 10, by_project: [{ project_id: "proj-a", label: "Project Alpha", runs: 8, clean_pct: 95, cache_pct: 60, sec_per_step: 4.2, median_dur_min: 3.1, active_sessions_count: 2 }], runs: [{ id: "r1", p: "proj-a", clean: 95, sps: 4.2, b: "5h" }], effort_medians: { projects: [] } } };
const acts = { openProjectAnalytics: (pid) => { V9._actScoped = pid; }, openProjectWorkspace: (pid) => { V9._actWs = pid; } };
V9.SpeedCard.render(bundle, acts);
card.querySelector('[data-speed-view="projects"]').click();
V9.SpeedCard.render(bundle, acts);
const stickyTh = card.querySelector('table[data-v9-table="speed_projects"] thead th.v9-col-actions-sticky')?.textContent || "";
const scopeBtn = card.querySelector('[data-proj-scope-id="proj-a"]'), wsBtn = card.querySelector('[data-proj-ws-id="proj-a"]');
scopeBtn.click(); const soloAfterScope = V9.SpeedCard.getState().soloKey;
wsBtn.click(); const soloAfterWs = V9.SpeedCard.getState().soloKey;
console.log(JSON.stringify({ stickyTh, hasScope: Boolean(scopeBtn), hasWs: Boolean(wsBtn), scoped: V9._actScoped, ws: V9._actWs, soloAfterScope, soloAfterWs, rollupCell: V9.SpeedActions.cellHtml({ is_rollup: true, key: "__other__" }) }));
""")
    assert out["stickyTh"] == "Actions" and out["hasScope"] and out["hasWs"] and out["scoped"] == "proj-a" and out["ws"] == "proj-a"
    assert out["soloAfterScope"] == "" and out["soloAfterWs"] == "" and out["rollupCell"] == '<td class="v9-col-actions-sticky"></td>'


def test_d6_rich_popovers_plot_guide_deeplink_and_asset_registrations() -> None:
    """D6: 11 PlotGuideData cards (with task_size), zero-innerHTML modal, 420px popover + Settings deep-link, anchor scroll & registrations."""
    assert "innerHTML" not in (V9_DIR / "v9_plot_guide_modal.js").read_text(encoding="utf-8")
    assert "inline-size: min(420px, calc(100vw - 24px));" in _extract_css_block((V9_DIR / "v9_plot_help.css").read_text(encoding="utf-8"), ".v9-plot-help-pop {")

    out = _run_node(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js");
loadV9("v9_plot_guide_data.js"); loadV9("v9_plot_guide_modal.js"); loadV9("v9_plot_help.js"); loadV9("v9_profile_drawer.js");
const V9 = window.AgyV9, titleEl = seed("h2", "v9ErrorsTitle", document.body); titleEl.textContent = "Errors";
const dlg = seed("dialog", "v9ProfileDrawer", document.body), drawerBody = seed("div", "", dlg, "v9-drawer-body"); drawerBody.scrollTop = 180;
seed("button", "", dlg, "", { "data-drawer-tab": "support" }); seed("section", "", dlg, "", { "data-drawer-panel": "profile" });
const supPanel = seed("section", "", dlg, "", { "data-drawer-panel": "support", hidden: "" }), guideHost = seed("div", "v9PlotGuideHost", supPanel);
V9.PlotGuide.render(guideHost);
const cardIds = guideHost.querySelectorAll("article.v9-pg-card").map((n) => n.id);
V9.PlotGuide.scrollToCard("plot-guide-errors");
const errCard = document.getElementById("plot-guide-errors"), highlightedBefore = errCard.classList.contains("is-guide-highlighted");
flushTimers(); const highlightedAfter = errCard.classList.contains("is-guide-highlighted");
V9.SpeedCard = { getState: () => ({ preset: "cache", overlay: "scatter", difficulty: "combined" }) };
const helpBtn = V9.PlotHelp.attach("errors", titleEl);
V9.PlotHelp.open("speed", helpBtn);
const pop = document.getElementById("v9PlotHelpPopover"), popMaxW = pop.style.maxWidth, speedFormula = pop.querySelector(".v9-plot-help-formula-expr")?.textContent || "";
V9.PlotHelp.open("errors", helpBtn);
const linkTxt = pop.querySelector(".v9-plot-help-guide-link")?.textContent || "";
pop.querySelector(".v9-plot-help-guide-link").click(); flushRaf();
const paceEntry = V9.PlotGuideData.resolveEntry("speed", "pace");
const taskSizeEntry = V9.PlotGuideData.resolveEntry("task_size", "");
const wireEntry = V9.PlotGuideData.resolveEntry("wire", "");
const formulas = Object.fromEntries(["quota", "billing", "speed", "wire"].map((k) => [k, Boolean(V9.PlotGuideData.resolveEntry(k, k === "speed" ? "cache" : "").formula?.expr)]));
console.log(JSON.stringify({ order: V9.PlotGuideData.ORDER, helpKeys: V9.PlotHelp.CARD_KEYS, cardIds, highlightedBefore, highlightedAfter, popMaxW, speedFormula, linkTxt, drawerOpen: dlg.open, supHidden: supPanel.hidden, scrollAfterAnchor: drawerBody.scrollTop, scrolled: Boolean(errCard._scrolledIntoView), formulas, paceVariant: { activeVariant: paceEntry.activeVariant, label: paceEntry.variantLabel, formula: paceEntry.formula }, taskSizeTitle: taskSizeEntry?.title || "", wireJson: JSON.stringify(wireEntry) }));
""")
    assert out["order"] == out["helpKeys"] and len(out["order"]) == 11 and "cidr_radar" in out["order"] and "errors" in out["order"] and "billing_scatter" in out["order"]
    assert out["order"].index("task_size") == out["order"].index("speed") + 1 and out["order"].index("wire") == out["order"].index("task_size") + 1
    assert out["cardIds"] == [f"plot-guide-{k}" for k in out["order"]] and out["highlightedBefore"] and not out["highlightedAfter"]
    assert out["popMaxW"] == "min(420px, calc(100vw - 24px))" and "Tokens" in out["speedFormula"] and out["linkTxt"] == "Open Full Plot Guide in Settings \u2192"
    assert out["drawerOpen"] and not out["supHidden"] and out["scrollAfterAnchor"] == 180 and out["scrolled"] and all(out["formulas"].values())
    assert out["paceVariant"] == {
        "activeVariant": "cache",
        "label": "Cache Hit Rate",
        "formula": {"label": "Uncached Equivalent", "expr": "Tokens \u00d7 (1 \u2212 0.9 \u00d7 CacheRate)"},
    }
    assert out["taskSizeTitle"] == "Step Scale & Pace Deviation" and "1ms / 0.2ms" in out["wireJson"]

    bundles_src = (REPO_ROOT / "scripts" / "build_web_bundles.py").read_text(encoding="utf-8")
    selftest_src = (REPO_ROOT / "src" / "agy_nexus" / "selftest_runner.py").read_text(encoding="utf-8")
    for css_rel in ("v9/v9_widescreen_plots.css", "v9/v9_plot_help.css"):
        assert css_rel in PWA_ASSETS and f"web/{css_rel}" in bundles_src
    for js_rel in ("v9/v9_plot_guide_data.js", "v9/v9_plot_guide_modal.js", "v9/v9_plot_help.js", "v9/v9_speed_actions.js", "v9/v9_speed_runs.js"):
        assert js_rel in PWA_ASSETS and f"web/{js_rel}" in bundles_src and f'"{js_rel}"' in selftest_src

    speed_css = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8")
    assert "!important" not in speed_css and not EMOJI_RE.findall(speed_css)
    bridge_blk = _extract_css_block(speed_css, ".v9-speed-bridge-bar {")
    assert "flex-wrap: wrap;" in bridge_blk and "max-block-size: none;" in bridge_blk and "overflow: visible;" in bridge_blk
    mobile_bridge_blk = _extract_css_block(_extract_css_block(speed_css, "@media (max-width: 480px) {"), ".v9-speed-bridge-bar {")
    assert "block-size: auto;" in mobile_bridge_blk and "max-block-size: none;" in mobile_bridge_blk
