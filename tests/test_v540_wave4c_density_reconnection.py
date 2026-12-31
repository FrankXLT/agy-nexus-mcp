#!/usr/bin/env python3
"""tests/test_v540_wave4c_density_reconnection.py -- Release 5-4 Pass 3 Density Reconnection Suite."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")

PASS3_JS_FILES = (
    "web/v9/v9_state.js",
    "web/v9/v9_settings.js",
    "web/v9/v9_live_quota.js",
    "web/v9/v9_charts.js",
    "web/v9/v9_billing_pool_chart.js",
    "web/v9/v9_billing_project_chart.js",
    "web/v9/v9_billing_client.js",
    "web/v9/v9_app.js",
)

PASS3_CSS_FILES = (
    "web/v9/v9_tables_singleline.css",
    "web/v9/v9_tables_and_rail.css",
    "web/v9/v9_analytics.css",
    "web/v9/v9_billing_client.css",
    "web/v9/v9_live_quota.css",
    "web/v9/v9_efficiency_card.css",
    "web/v9/v9_quota_cards.css",
    "web/v9/v9_catalog_banner.css",
    "web/v9/v9_workbench_chrome.css",
    "web/v9/v9_cockpit.css",
    "web/v9/v9_workspace.css",
    "web/v9/v9_workspace_notes.css",
    "web/v9/v9_git.css",
    "web/v9/v9_git_rail.css",
)

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, rafQueue = [], timerQueue = [];
let nextRafId = 1, nextTimerId = 1, scrollToCalls = 0;
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const negs = [], core = part.replace(/:not\(([^)]+)\)/gi, (_, x) => { negs.push(x.trim()); return ""; });
  if (core && core !== "*") {
    const toks = core.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
    if (!toks || toks.join("") !== core) return false;
    const ok = toks.every((tok) => {
      if (tok.startsWith("#")) return n.id === tok.slice(1);
      if (tok.startsWith(".")) return n.classList.contains(tok.slice(1));
      if (tok.startsWith("[")) {
        const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok);
        if (!m) return false;
        if (m[2] !== undefined) return n.getAttribute(m[1]) === m[2];
        if (m[1] in { open: 1, hidden: 1, inert: 1, disabled: 1 }) return Boolean(n[m[1]] || n.getAttribute(m[1]) !== null);
        return n.getAttribute(m[1]) !== null;
      }
      return n.tagName === tok.toUpperCase();
    });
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
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, removeProperty(k) { delete styleObj[k]; }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get nextSibling() { if (!this.parentElement) return null; const k = this.parentElement.children; const i = k.indexOf(this); return i >= 0 && i + 1 < k.length ? k[i + 1] : null; },
    get isConnected() { let c = this; while (c) { if (c === body || c === docEl) return true; c = c.parentElement; } return false; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, inert: false, disabled: false,
    scrollLeft: 0, scrollTop: 0, scrollWidth: 0, clientWidth: 480, clientHeight: 200, offsetLeft: 0, offsetWidth: 0, _text: "", _html: "",
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); this.children = []; },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: {
      add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))),
    },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k in { open: 1, hidden: 1, inert: 1, disabled: 1 }) node[k] = true; if (k === "value") node.value = s; if (k.startsWith("data-")) { node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())] = s; } },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return (k in { open: 1, hidden: 1, inert: 1, disabled: 1 }) ? Boolean(node[k] || k in attrs) : k in attrs; },
    removeAttribute(k) { delete attrs[k]; if (k in { open: 1, hidden: 1, inert: 1, disabled: 1 }) node[k] = false; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const idx = ref ? node.children.indexOf(ref) : -1; if (idx >= 0) node.children.splice(idx, 0, c); else node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); if (node.id && elems[node.id] === node) delete elems[node.id]; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); },
    focus() { document.activeElement = node; }, blur() { if (document.activeElement === node) document.activeElement = body; },
    getBoundingClientRect() { return { left: 0, top: 0, right: node.clientWidth || 0, bottom: node.clientHeight || 0, width: node.clientWidth || 0, height: node.clientHeight || 0 }; },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", "");
const document = {
  documentElement: docEl, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { const o = Object.assign({ target: document.activeElement || body, preventDefault() {}, stopPropagation() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, Error, encodeURIComponent,
  HTMLDialogElement: { prototype: { closedBy: "any" } }, Headers: function(h) { return Object.assign({}, h || {}); },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  getComputedStyle: () => ({ getPropertyValue: () => "" }), matchMedia: () => ({ matches: false }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 1280, innerHeight: 840, location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, scrollTo() { scrollToCalls += 1; },
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  requestAnimationFrame: (fn) => { const id = nextRafId++; rafQueue.push({ id, fn }); return id; },
  cancelAnimationFrame: (id) => { const i = rafQueue.findIndex((x) => x.id === id); if (i >= 0) rafQueue.splice(i, 1); },
  setTimeout: (fn) => { const id = nextTimerId++; timerQueue.push({ id, fn }); return id; },
  clearTimeout: (id) => { const i = timerQueue.findIndex((x) => x.id === id); if (i >= 0) timerQueue.splice(i, 1); },
  setInterval: () => 0, clearInterval() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, cls, attrs) => { const n = mkEl(tag, id); if (cls) n.className = cls; if (attrs) Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); (parent || body).appendChild(n); return n; };
const flushRaf = () => { const run = rafQueue.splice(0, rafQueue.length); run.forEach((x) => x.fn(16)); return run.length; };
const flushTimers = () => { const run = timerQueue.splice(0, timerQueue.length); run.forEach((x) => x.fn()); return run.length; };
"""

_ECHARTS_STUB = r"""
const chartInstances = [];
ctx.echarts = {
  init(host) {
    const inst = {
      _host: host, _disposed: false, _w: host.clientWidth || 400, _h: host.clientHeight || 200, resizes: [],
      setOption() {}, isDisposed() { return inst._disposed; }, dispose() { inst._disposed = true; },
      resize(sz) { inst.resizes.push(sz || {}); if (sz && sz.width) inst._w = sz.width; if (sz && sz.height) inst._h = sz.height; },
      getWidth() { return inst._w; }, getHeight() { return inst._h; }, getDom() { return inst._host; }, on() {}, off() {}, dispatchAction() {},
    };
    chartInstances.push(inst); return inst;
  },
};
"""


def _run_node_script(script_body: str) -> dict[str, Any]:
    """Execute a Node VM harness via `node -e` and parse the final JSON line."""
    full_js = (
        _NODE_VM_BASE
        + "\nconst loadV9 = (f) => vm.runInNewContext(fs.readFileSync("
        + json.dumps(str(V9_DIR))
        + ' + "/" + f, "utf8"), ctx);\n'
        + "(async () => {\n"
        + script_body
        + "\n})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_wave4c_density_state_and_settings_persistence() -> None:
    """Verify root density state normalization, #v9DensityGroup toggles, stale-storage priority, and fallback dispatch."""
    script = r"""
const dlg = seed("dialog", "v9ProfileDrawer", body, "v9-profile-drawer");
const drawerBody = seed("div", "v9DrawerBody", dlg, "v9-drawer-body");
const pSet = seed("section", "v9DrawerPanelSettings", drawerBody, "v9-drawer-panel", { "data-drawer-panel": "settings" });
const sApp = seed("div", "v9SettingsPanelAppearance", pSet, "v9-settings-panel", { role: "tabpanel" });
seed("div", "v9SettingsPanelBudget", pSet, "v9-settings-panel", { role: "tabpanel", hidden: "" });
const dGrp = seed("div", "v9DensityGroup", sApp, "v9-app-seg", { role: "group" });
const d2Btn = seed("button", "v9DensityD2", dGrp, "v9-app-btn", { type: "button", "data-v9-density": "d2", "aria-pressed": "false" });
const d3Btn = seed("button", "v9DensityD3", dGrp, "v9-app-btn", { type: "button", "data-v9-density": "d3", "aria-pressed": "false" });
const evs = [];
ctx.addEventListener("v9-density-changed", (ev) => evs.push(ev?.detail?.density ?? null));
const snap = (k) => ({ state: V9.state.density, root: docEl.getAttribute("data-density"), ls: store.nexus_v9_density, d2: d2Btn.getAttribute("aria-pressed"), d3: d3Btn.getAttribute("aria-pressed"), evs: evs.slice(k), scrollTop: drawerBody.scrollTop, pk: passkeysCalls });

loadV9("v9_state.js");
const V9 = ctx.AgyV9, initDefault = V9.state.density;
let passkeysCalls = 0;
V9.applyDensity("d3"); const afterD3 = snap(0);
V9.applyDensity("d4"); const afterD4 = snap(1);
V9.applyDensity("bad"); const afterUnknown = snap(2);

V9.Passkeys = { refresh() { passkeysCalls += 1; }, syncSettingsSection() { passkeysCalls += 1; } };
loadV9("v9_settings.js");
V9.Settings.bindEvents();
store.nexus_v9_density = "d3"; V9.state.density = "d2";
V9.Settings.syncUI({ skipPasskeys: true });
const staleSync = { d2: d2Btn.getAttribute("aria-pressed"), d3: d3Btn.getAttribute("aria-pressed") };

drawerBody.scrollTop = 142;
let base = evs.length; d3Btn.click(); const clickD3 = snap(base);
base = evs.length; d2Btn.click(); const clickD2 = snap(base);
delete V9.applyDensity; V9.Settings.bindEvents();
base = evs.length; d3Btn.click(); const fallbackD3 = snap(base);
console.log(JSON.stringify({ initDefault, afterD3, afterD4, afterUnknown, staleSync, clickD3, clickD2, fallbackD3 }));
"""
    out = _run_node_script(script)
    assert out["initDefault"] == "d2"
    assert out["afterD3"] == {"state": "d3", "root": "d3", "ls": "d3", "d2": "false", "d3": "true", "evs": ["d3"], "scrollTop": 0, "pk": 0}
    assert out["afterD4"]["state"] == "d3" and out["afterD4"]["ls"] == "d3"
    assert out["afterUnknown"]["state"] == "d2" and out["afterUnknown"]["ls"] == "d2"
    assert out["staleSync"] == {"d2": "true", "d3": "false"}
    assert out["clickD3"] == {"state": "d3", "root": "d3", "ls": "d3", "d2": "false", "d3": "true", "evs": ["d3"], "scrollTop": 142, "pk": 0}
    assert out["clickD2"] == {"state": "d2", "root": "d2", "ls": "d2", "d2": "true", "d3": "false", "evs": ["d2"], "scrollTop": 142, "pk": 0}
    assert out["fallbackD3"] == {"state": "d3", "root": "d3", "ls": "d3", "d2": "false", "d3": "true", "evs": ["d3"], "scrollTop": 142, "pk": 0}


def test_wave4c_charts_and_pacer_coalesced_density_resize() -> None:
    """Verify coalesced rAF v9-density-changed sync across LiveQuota, Charts, Pool/Project Charts, and BillingClient."""
    script = _ECHARTS_STUB + r"""
const aView = seed("section", "v9AnalyticsView", body), lqCard = seed("article", "v9LiveQuotaCard", aView);
seed("div", "v9PacerHead5h", lqCard); const pHost5 = seed("div", "v9PacerHost5h", lqCard);
seed("div", "v9PacerHead7d", lqCard); const pHost7 = seed("div", "v9PacerHost7d", lqCard);
pHost5.clientWidth = pHost7.clientWidth = 420; pHost5.clientHeight = pHost7.clientHeight = 162;
const mHost = seed("div", "v9ModelChart", aView), sHost = seed("div", "v9SubagentChart", aView), jHost = seed("div", "v9ProjectChart", aView);
[mHost, sHost, jHost].forEach((h) => { h.clientWidth = 720; h.clientHeight = 240; });
const bView = seed("section", "v9BillingView", body);
const poolHost = seed("div", "v9DailyPoolCostChart", bView), projHost = seed("div", "v9ProjectCostOverTimeChart", bView);
[poolHost, projHost].forEach((h) => { h.clientWidth = 640; h.clientHeight = 240; });

loadV9("v9_state.js");
const V9 = ctx.AgyV9;
V9.Burndown = { readThemeTokens: () => ({}), buildPacerChartOption: () => ({ series: [{ id: "google_5h", data: [10, 20] }] }), renderBurndown() {}, dispose() {} };
V9.Billing = { buildCadenceWhiskerOption: () => ({ opt: null, subNote: "", footNote: "" }) };
["v9_bidirectional_plot.js", "v9_live_quota.js", "v9_charts.js", "v9_billing_pool_chart.js", "v9_billing_project_chart.js", "v9_billing_client.js"].forEach(loadV9);

const bundle = {
  period: { timeframe: "month", horizon_mode: "to_date" }, quota_and_pools: {},
  model_series: { dates: ["2026-12-10"], keys: ["carbon"], layers: { carbon: [5] }, cost_layers: { carbon: [1.5] }, labels: { carbon: "Gemini 4 Carbon" } },
  subagent_series: { dates: ["2026-12-10"], keys: ["surgeon"], layers: { surgeon: [5] } },
  project_series: { dates: ["2026-12-10"], keys: ["p1"], layers: { p1: [5] } },
  home_billing: { daily_cost_by_project: { dates: ["2026-12-10"], series: [{ project_id: "p1", project_name: "Demo", data: [1.5] }] } },
};
V9.state.bundle = bundle; V9.state.surfaceView = "analytics"; V9.state.demoMode = true;
V9.LiveQuota.render(bundle); V9.Charts.renderAllCharts(bundle);
V9.BillingPoolChart.renderDailyPoolCostChart(bundle, { hostEl: poolHost }); V9.BillingProjectChart.render(bundle, { hostEl: projHost });

chartInstances.forEach((c) => { c.resizes.length = 0; });
mHost.clientWidth = 748; pHost5.clientWidth = 440; poolHost.clientWidth = 668; projHost.clientWidth = 668;
ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d3" } }));
ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d3" } }));
const queuedRafBeforeFlush = rafQueue.length;
flushRaf();
const timersQueuedAfterRaf = timerQueue.length;
flushTimers();

const countR = (h) => chartInstances.find((c) => c._host === h).resizes.length;
const res = { p5: countR(pHost5), p7: countR(pHost7), m: countR(mHost), pool: countR(poolHost), proj: countR(projHost) };
chartInstances.forEach((c) => { c.resizes.length = 0; });
V9.BillingClient.resizeCharts();
console.log(JSON.stringify({
  hasResizePacer: typeof V9.LiveQuota.resizePacerCharts === "function",
  hasBillingResize: typeof V9.BillingClient.resizeCharts === "function",
  queuedRafBeforeFlush, timersQueuedAfterRaf, res, explicit: { pool: countR(poolHost), proj: countR(projHost) },
}));
"""
    out = _run_node_script(script)
    assert out["hasResizePacer"] is True and out["hasBillingResize"] is True
    assert out["queuedRafBeforeFlush"] == 5 and out["timersQueuedAfterRaf"] == 0
    assert all(out["res"][k] >= 1 for k in ("p5", "p7", "m", "pool", "proj"))
    assert out["explicit"] == {"pool": 1, "proj": 1}


def test_wave4c_chart_pacer_guards_and_isolation() -> None:
    """Verify view/sync-rAF guards, LiveQuota resize/IIFE dedupe guards, and sibling resize isolation."""
    script = _ECHARTS_STUB + r"""
let setOptCalls = 0, disposeCalls = 0; const origInit = ctx.echarts.init;
ctx.echarts.init = (h) => { const inst = origInit(h), oSet = inst.setOption, oDisp = inst.dispose; inst.setOption = (...a) => { setOptCalls += 1; return oSet(...a); }; inst.dispose = (...a) => { disposeCalls += 1; return oDisp(...a); }; return inst; };
const aView = seed("section", "v9AnalyticsView", body), lqCard = seed("article", "v9LiveQuotaCard", aView);
seed("div", "v9PacerHead5h", lqCard); const pHost5 = seed("div", "v9PacerHost5h", lqCard);
seed("div", "v9PacerHead7d", lqCard); const pHost7 = seed("div", "v9PacerHost7d", lqCard);
pHost5.clientWidth = pHost7.clientWidth = 420; pHost5.clientHeight = pHost7.clientHeight = 162;
const mHost = seed("div", "v9ModelChart", aView), sHost = seed("div", "v9SubagentChart", aView), jHost = seed("div", "v9ProjectChart", aView);
[mHost, sHost, jHost].forEach((h) => { h.clientWidth = 720; h.clientHeight = 240; });
const bView = seed("section", "v9BillingView", body), projHost = seed("div", "v9ProjectCostOverTimeChart", bView);
projHost.clientWidth = 640; projHost.clientHeight = 240;

loadV9("v9_state.js"); const V9 = ctx.AgyV9;
V9.Burndown = { readThemeTokens: () => ({}), buildPacerChartOption: () => ({ series: [{ id: "google_5h", data: [10, 20] }] }), renderBurndown() {}, dispose() {} };
V9.Billing = { buildCadenceWhiskerOption: () => ({ opt: null, subNote: "", footNote: "" }) };
["v9_live_quota.js", "v9_charts.js", "v9_billing_pool_chart.js", "v9_billing_project_chart.js", "v9_billing_client.js"].forEach(loadV9);
const listenersBefore = (winEv["v9-density-changed"] || []).length;
loadV9("v9_live_quota.js");
const listenersAfter = (winEv["v9-density-changed"] || []).length;

const bundle = {
  period: { timeframe: "month", horizon_mode: "to_date" }, quota_and_pools: {},
  model_series: { dates: ["2026-12-10"], keys: ["carbon"], layers: { carbon: [5] }, cost_layers: { carbon: [1.5] }, labels: { carbon: "Gemini 4 Carbon" } },
  subagent_series: { dates: ["2026-12-10"], keys: ["surgeon"], layers: { surgeon: [5] } },
  project_series: { dates: ["2026-12-10"], keys: ["p1"], layers: { p1: [5] } },
  home_billing: { daily_cost_by_project: { dates: ["2026-12-10"], series: [{ project_id: "p1", project_name: "Demo", data: [1.5] }] } },
};
V9.state.bundle = bundle; V9.state.surfaceView = "analytics"; V9.state.cockpitView = "analytics"; V9.state.demoMode = true;
V9.Charts.renderAllCharts(bundle); V9.LiveQuota.render(bundle); V9.BillingProjectChart.render(bundle, { hostEl: projHost });

mHost.clientWidth = 760; setOptCalls = 0; disposeCalls = 0;
V9.state.cockpitView = "handoffs"; ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d3" } })); flushRaf(); flushTimers();
const handoffsCalls = { setOptCalls, disposeCalls };
V9.state.cockpitView = "git"; ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d2" } })); flushRaf(); flushTimers();
V9.Charts.syncChartsOnLayout(bundle);
const gitCalls = { setOptCalls, disposeCalls };

const origRaf = ctx.requestAnimationFrame;
ctx.requestAnimationFrame = (fn) => { fn(16); return 1; };
V9.state.cockpitView = "analytics"; mHost.clientWidth = 780; setOptCalls = 0;
ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d3" } }));
const syncRaf1SetOpt = setOptCalls, syncRaf1Timers = flushTimers();
mHost.clientWidth = 800; setOptCalls = 0;
ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d2" } }));
const syncRaf2SetOpt = setOptCalls, syncRaf2Timers = flushTimers();
ctx.requestAnimationFrame = origRaf;

const pCount = (h) => chartInstances.filter((c) => c._host === h).reduce((s, c) => s + c.resizes.length, 0);
const clrResizes = () => chartInstances.forEach((c) => { c.resizes.length = 0; });
clrResizes(); lqCard.classList.add("hidden"); V9.LiveQuota.resizePacerCharts();
const hiddenPacerResizes = pCount(pHost5) + pCount(pHost7);
lqCard.classList.remove("hidden");

const p5Parent = pHost5.parentElement; p5Parent.removeChild(pHost5);
pHost7.clientWidth = 0; pHost7.clientHeight = 0;
clrResizes(); V9.LiveQuota.resizePacerCharts();
const disconnectedAndZeroResizes = pCount(pHost5) + pCount(pHost7);
pHost7.clientHeight = 162; V9.LiveQuota.resizePacerCharts();
const zeroWidthResizes = pCount(pHost7);
p5Parent.appendChild(pHost5); pHost7.clientWidth = 420;
clrResizes(); V9.LiveQuota.resizePacerCharts();
const restoredPacerResizes = { p5: pCount(pHost5), p7: pCount(pHost7) };

clrResizes(); projHost.clientWidth = 680;
V9.BillingPoolChart.resize = () => { throw new Error("pool resize failure"); };
V9.BillingClient.resizeCharts();
console.log(JSON.stringify({
  listenersBefore, listenersAfter, handoffsCalls, gitCalls,
  syncRaf1SetOpt, syncRaf1Timers, syncRaf2SetOpt, syncRaf2Timers,
  hiddenPacerResizes, disconnectedAndZeroResizes, zeroWidthResizes, restoredPacerResizes,
  projAfterPoolThrow: pCount(projHost),
}));
"""
    out = _run_node_script(script)
    assert out["listenersBefore"] == out["listenersAfter"]
    assert out["handoffsCalls"] == {"setOptCalls": 0, "disposeCalls": 0}
    assert out["gitCalls"] == {"setOptCalls": 0, "disposeCalls": 0}
    assert out["syncRaf1SetOpt"] > 0 and out["syncRaf1Timers"] == 0
    assert out["syncRaf2SetOpt"] > 0 and out["syncRaf2Timers"] == 0
    assert out["hiddenPacerResizes"] == 0 and out["disconnectedAndZeroResizes"] == 0 and out["zeroWidthResizes"] == 0
    assert out["restoredPacerResizes"] == {"p5": 1, "p7": 1}
    assert out["projAfterPoolThrow"] == 1


def test_wave4c_app_density_surface_routing_preserves_scroll() -> None:
    """Verify v9_app.js coalesces v9-density-changed resize sync per surfaceView without resetting scroll."""
    script = r"""
const dlg = seed("dialog", "v9ProfileDrawer", body, "v9-profile-drawer");
const drawerBody = seed("div", "v9DrawerBody", dlg, "v9-drawer-body");
drawerBody.scrollTop = 96;
loadV9("v9_state.js");
const V9 = ctx.AgyV9, calls = { heat: 0, syncLayout: 0, realign: 0, pacer: 0, wire: 0, billingResize: 0 };
V9.Heatmap = { renderHeatmap() { calls.heat += 1; }, reset() {} };
V9.Charts = { syncChartsOnLayout() { calls.syncLayout += 1; }, scheduleRealign() { calls.realign += 1; }, renderWireChart() { calls.wire += 1; }, renderAllCharts() {}, disposeAll() {} };
V9.LiveQuota = { resizePacerCharts() { calls.pacer += 1; }, render() {}, dispose() {} };
V9.BillingClient = { resizeCharts() { calls.billingResize += 1; }, render() {}, dispose() {} };
V9.DemoAdapter = { getDemoStatsBundle: () => ({ kpis: {} }) };
V9.Billing = { render() {}, renderBillingCard() {} };
V9.QuotaCards = { renderFourTileSummaryStrip() {}, renderBootSummary() {}, setIdePopoverOpen() {} };
V9.WorkloadTables = { render() {} }; V9.Analytics = { renderKpiCards() {}, renderDailySummary() {}, resetHydration() {} };
V9.CatalogBanner = { bindEvents() {}, refreshUi() {}, reset() {} }; V9.BudgetLimits = { bindEvents() {}, closeDialog() {} };
V9.Settings = { bindEvents() {}, closeDialog() {} }; V9.AboutModal = { bindEvents() {}, closeDialog() {} };
V9.ProfileDrawer = { init() {}, close() {}, renderHealthDrawer() {} }; V9.CockpitNav = { syncChrome() {}, updateGitBadgeCount() {} };
V9.Workspace = { syncResponsiveMode() {}, resetSensitiveState() {} }; V9.WorkspaceNotes = { reset() {} };
V9.HandoffsView = { reset() {} }; V9.GitView = { reset() {} };
V9.state.demoMode = true; ctx.fetch = V9.fetch = async () => ({ ok: true, async json() { return { kpis: {} }; } });

loadV9("v9_app.js"); flushRaf();
Object.keys(calls).forEach((k) => { calls[k] = 0; }); scrollToCalls = 0;
V9.state.bundle = { kpis: {} }; V9.state.cockpitView = "analytics"; V9.state.surfaceView = "analytics";
ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d3" } }));
ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d3" } }));
const analyticsRafCount = rafQueue.length; flushRaf();
const afterAnalytics = { calls: { ...calls }, scrollToCalls, drawerScrollTop: drawerBody.scrollTop };

Object.keys(calls).forEach((k) => { calls[k] = 0; });
V9.state.cockpitView = "billing"; V9.state.surfaceView = "billing";
ctx.dispatchEvent(new ctx.CustomEvent("v9-density-changed", { detail: { density: "d2" } }));
flushRaf();
const afterBilling = { calls: { ...calls }, scrollToCalls, drawerScrollTop: drawerBody.scrollTop };
console.log(JSON.stringify({ analyticsRafCount, afterAnalytics, afterBilling }));
"""
    out = _run_node_script(script)
    assert out["analyticsRafCount"] == 1
    assert out["afterAnalytics"] == {"calls": {"heat": 1, "syncLayout": 1, "realign": 1, "pacer": 1, "wire": 0, "billingResize": 0}, "scrollToCalls": 0, "drawerScrollTop": 96}
    assert out["afterBilling"] == {"calls": {"heat": 0, "syncLayout": 0, "realign": 0, "pacer": 0, "wire": 1, "billingResize": 1}, "scrollToCalls": 0, "drawerScrollTop": 96}


def test_wave4c_css_density_tokens_and_preservation() -> None:
    """Verify Pass 3 CSS density token bindings and structural/touch preservation invariants."""
    full_tokens = ("--density-card-pad", "--density-grid-gap", "--density-row-py", "--density-row-px")
    for rel in PASS3_CSS_FILES:
        css = (REPO_ROOT / rel).read_text(encoding="utf-8")
        expected = full_tokens[1:] if rel.endswith("v9_tables_singleline.css") else full_tokens
        for tok in expected:
            assert tok in css, f"{rel} missing {tok}"

    tbl_css = (V9_DIR / "v9_tables_singleline.css").read_text(encoding="utf-8")
    assert "calc(16px + var(--density-row-py" in tbl_css
    assert "height: 40px" not in tbl_css and "block-size: 40px" not in tbl_css

    chrome_css = (V9_DIR / "v9_workbench_chrome.css").read_text(encoding="utf-8")
    for frag in (
        ":is(#v9AnalyticsView, #v9BillingView) .v9-card",
        ":is(#v9AnalyticsView, #v9BillingView) .v9-card > :is(.v9-card-head, .v9-lq-head)",
        "#v9ScopedPacerBar.v9-scoped-pacer-bar",
        "#v9ScopedPacerToggleBtn { min-block-size: 28px; block-size: 28px;",
        ":is(#v9RelaysView, #v9HandoffsView) button.v9-ws-notes-row",
        "#v9DocsHeader {", "#v9DocsSubbar {", "#v9DocsHomeRollup .v9-proj-list",
        "max-block-size: none;", "border-radius: 0;", "1px solid var(--border-subtle)",
        "#v9GitView button.v9-git-repo-row",
        "#v9GitView .v9-git-commit-row, .v9-git-drawer .v9-git-commit-row",
        "@media (pointer: coarse)", "var(--res-touch-min, 44px)",
    ):
        assert frag in chrome_css, f"v9_workbench_chrome.css missing {frag}"

    notes_css = (V9_DIR / "v9_workspace_notes.css").read_text(encoding="utf-8")
    assert "min-block-size: 46px;" in notes_css and ".v9-ws-notes-status-" not in notes_css

    bill_css = (V9_DIR / "v9_billing_client.css").read_text(encoding="utf-8")
    dm_rule = re.search(r"\.v9-daily-model-table-wrap\s+tbody\s+td\s*\{([^}]+)\}", bill_css)
    assert dm_rule and "block-size: calc(16px + var(--density-row-py" in dm_rule.group(1) and "min-block-size: calc(16px + var(--density-row-py" in dm_rule.group(1)
    td_rule = re.search(r"([^{}]*table\.v9-bill-table\s+tbody\s+td[^{}]*)\{([^}]+)\}", bill_css)
    assert td_rule, "missing v9-bill-table tbody td rule"
    for sel in ("table.v9-bill-table tbody td", "table.v9-billing-projects tbody td", "#v9ClientBillingHost table.v9-table tbody td", "table.v9-billing-table tbody td"):
        assert sel in td_rule.group(1), f"v9_billing_client.css td rule missing {sel}"
    assert "block-size: calc(16px + var(--density-row-py" in td_rule.group(2) and "min-block-size: calc(16px + var(--density-row-py" in td_rule.group(2)
    sm_chunk = bill_css[bill_css.index("@media (max-width: 639px)") : bill_css.index("@media (min-width: 640px)")]
    assert re.search(r'table\.v9-bill-table\[data-v9-table="billing_sessions"\]\s+tbody\s+td\s*\{[^}]*block-size:\s*auto;', sm_chunk)


def test_wave4c_budgets_hygiene_and_workflows_parity() -> None:
    """Enforce <= 500L cap, zero !important in web/v9/*.css, bundle parity, and WORKFLOWS.md parity."""
    for rel in (*PASS3_JS_FILES, *PASS3_CSS_FILES, "tests/test_v540_wave4c_density_reconnection.py"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500 lines ({len(lines)}L)"
        assert not EMOJI_RE.search(text), f"{rel} contains non-ASCII emoji"

    for css_path in sorted(V9_DIR.glob("*.css")):
        assert "!important" not in css_path.read_text(encoding="utf-8"), f"{css_path.name} contains !important"

    assert (WEB_DIR / "index.html").read_bytes() == (V9_DIR / "index.html").read_bytes()
    manifest = json.loads((V9_DIR / "dist" / "bundle_manifest.json").read_text(encoding="utf-8"))
    html_text = (V9_DIR / "index.html").read_text(encoding="utf-8")
    for key in ("v9_studio_css", "v9_studio_js"):
        assert manifest["bundles"][key]["web_path"] in html_text

    wf_text = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    markers = ("## Common Terms Glossary", "## Workflow 3: WF-03", "## Workflow 4: WF-04", "## Workflow 6: WF-06", "## Workflow 10: WF-10", "## Workflow 12: WF-12")
    for marker in markers:
        pos = wf_text.index(marker)
        end = wf_text.find("\n## Workflow ", pos + 10)
        chunk = wf_text[pos : (end if end > 0 else len(wf_text))]
        assert "Balanced" in chunk and "d2" in chunk, f"{marker} missing Balanced (d2)"
        assert "Compact" in chunk and "d3" in chunk, f"{marker} missing Compact (d3)"
