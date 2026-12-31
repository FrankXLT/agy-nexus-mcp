#!/usr/bin/env python3
"""tests/test_v560_billing_unification_and_retry.py — Release 5.6.0 Billing Unification, Retry & Coalescing Tests."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
V9_DIR = ROOT_DIR / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, fleet_index, speed_telemetry, stats_swr  # noqa: E402

_EXT_URL_RE = re.compile(r"https?://(?!www\.w3\.org/)", re.IGNORECASE)


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Hermetically isolate HOME and AGY_* directories to tmp_path."""
    data_dir = tmp_path / "antigravity"
    brain_dir = data_dir / "brain"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    cfg_dir = tmp_path / "config"
    db_file = data_dir / "conversation_summaries.db"
    for d in (data_dir, brain_dir, bg_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)
    for k, v in (("HOME", tmp_path), ("AGY_DATA_DIR", data_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_BG_DIR", bg_dir)):
        monkeypatch.setenv(k, str(v))
    for attr, val in (("AGY_DATA_DIR", data_dir), ("AGY_BRAIN_DIR", brain_dir), ("AGY_BG_DIR", bg_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_DB_FILE", db_file)):
        monkeypatch.setattr(cfg, attr, val, raising=False)
    return tmp_path


def _run_node(tmp_path: Path, name: str, code: str) -> dict[str, Any]:
    """Run a hermetic Node VM script and parse trailing JSON output."""
    node_bin = shutil.which("node")
    assert node_bin, "node binary is required for v560 Node VM tests"
    probe = tmp_path / name
    probe.write_text(code, encoding="utf-8")
    proc = subprocess.run([node_bin, str(probe)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node VM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _vm_prelude(files: tuple[str, ...], store_init: dict[str, str] | None = None) -> str:
    loads = "\n".join(f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);' for f in files)
    shim = r"""
const assert = require("assert"), fs = require("fs"), vm = require("vm"), store = __STORE_INIT__;
const VOID = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"]);
const SVG_VOID = new Set(["path","rect","circle","line","polygon","polyline"]);
const unesc = (s) => String(s || "").replace(/&(amp|lt|gt|quot|#39);/g, (m, e) => ({ amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'" }[e] || m));
function matchSingle(n, raw) {
  let s = String(raw || "").trim();
  if (!s || n.tagName === "TEXT") return false;
  const tm = s.match(/^([a-zA-Z0-9_-]+)/);
  if (tm) { if (n.tagName !== tm[1].toUpperCase()) return false; s = s.slice(tm[1].length); }
  while (s.length) {
    let m;
    if ((m = s.match(/^#([a-zA-Z0-9_-]+)/))) { if (n.id !== m[1]) return false; }
    else if ((m = s.match(/^\.([a-zA-Z0-9_-]+)/))) { if (!n.classList.contains(m[1])) return false; }
    else if ((m = s.match(/^\[([a-zA-Z0-9_-]+)(?:="([^"]*)")?\]/))) {
      const av = n.getAttribute(m[1]);
      if (m[2] !== undefined ? av !== m[2] : av === null) return false;
    } else return false;
    s = s.slice(m[0].length);
  }
  return true;
}
function parseSel(sel) {
  const alts = String(sel || "").split(",").map((x) => x.trim()).filter(Boolean);
  return (n) => alts.some((a) => matchSingle(n, a));
}
function setHtml(parent, html) {
  while (parent.children.length) parent.removeChild(parent.children[0]);
  parent._text = "";
  const s = String(html || ""), stack = [parent];
  const tokRe = /<!--[\s\S]*?-->|<\/([a-zA-Z0-9_-]+)\s*>|<([a-zA-Z0-9_-]+)([^>]*?)(\/?)>|([^<]+)/g;
  let m;
  while ((m = tokRe.exec(s)) !== null) {
    if (m[1]) { if (stack.length > 1) stack.pop(); }
    else if (m[2]) {
      const tag = m[2].toLowerCase(), el = mkNode(tag), selfClose = Boolean(m[4]) || VOID.has(tag);
      const attrRe = /([a-zA-Z0-9_:-]+)(?:\s*=\s*"([^"]*)"|\s*=\s*'([^']*)'|\s*=\s*([^\s>]+))?/g;
      let am;
      while ((am = attrRe.exec(m[3] || "")) !== null) {
        const k = am[1], v = am[2] ?? am[3] ?? am[4] ?? "";
        if (k === "style") String(v).split(";").forEach((p) => { const i = p.indexOf(":"); if (i > 0) el.style[p.slice(0, i).trim()] = p.slice(i + 1).trim(); });
        else el.setAttribute(k, unesc(v));
      }
      stack[stack.length - 1].appendChild(el);
      if (!selfClose) stack.push(el);
    } else if (m[5]) {
      const txt = unesc(m[5]);
      if (txt) { const t = mkNode("text"); t._text = txt; stack[stack.length - 1].appendChild(t); }
    }
  }
}
function mkNode(tag, id) {
  const attrs = {}, attrOrder = [], cls = new Set(), children = [], ls = {};
  if (id) { attrs.id = id; attrOrder.push("id"); }
  let _html = "";
  const node = {
    tagName: tag.toUpperCase(), style: {}, children, parentNode: null, _text: "", _ls: ls, clientWidth: 740, clientHeight: 280, isConnected: true, tabIndex: 0,
    _rect: { left: 20, top: 20, bottom: 36, width: 16, height: 16 },
    get id() { return attrs.id || ""; }, set id(v) { node.setAttribute("id", v); },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); if (!attrOrder.includes("class")) attrOrder.push("class"); },
    get textContent() { return node._text + children.map((c) => c.textContent).join(""); },
    set textContent(v) { while (children.length) node.removeChild(children[0]); node._text = String(v ?? ""); },
    get hidden() { return "hidden" in attrs; }, set hidden(v) { if (v) node.setAttribute("hidden", ""); else node.removeAttribute("hidden"); },
    get nextSibling() { const p = node.parentNode, i = p ? p.children.indexOf(node) : -1; return i >= 0 ? (p.children[i + 1] || null) : null; },
    get nextElementSibling() { return node.nextSibling; },
    get firstChild() { return children[0] || null; }, get firstElementChild() { return children[0] || null; },
    get outerHTML() {
      if (node.tagName === "TEXT") return node._text;
      const t = node.tagName.toLowerCase();
      const a = attrOrder.filter((k) => k === "class" ? cls.size > 0 : k in attrs).map((k) => ` ${k}="${k === "class" ? node.className : attrs[k]}"`).join("");
      if (!children.length && !node._text && SVG_VOID.has(t)) return `<${t}${a}/>`;
      return `<${t}${a}>${node._text}${children.map((c) => c.outerHTML).join("")}</${t}>`;
    },
    classList: { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), toggle: (c, f) => { const on = f !== undefined ? Boolean(f) : !cls.has(c); if (on) cls.add(c); else cls.delete(c); return on; }, contains: (c) => cls.has(c) },
    setAttribute: (k, v) => { if (!attrOrder.includes(k)) attrOrder.push(k); attrs[k] = String(v); if (k === "class") node.className = v; },
    getAttribute: (k) => (k === "class" ? node.className : (k in attrs ? attrs[k] : null)),
    removeAttribute: (k) => { delete attrs[k]; if (k === "class") cls.clear(); },
    appendChild: (ch) => { if (ch.parentNode) ch.parentNode.removeChild(ch); ch.parentNode = node; children.push(ch); return ch; },
    append: (...a) => a.forEach((x) => node.appendChild(typeof x === "string" ? Object.assign(mkNode("text"), { _text: x }) : x)),
    insertBefore: (ch, ref) => { if (ch.parentNode) ch.parentNode.removeChild(ch); const i = ref ? children.indexOf(ref) : -1; ch.parentNode = node; if (i >= 0) children.splice(i, 0, ch); else children.push(ch); return ch; },
    removeChild: (ch) => { const i = children.indexOf(ch); if (i >= 0) { children.splice(i, 1); ch.parentNode = null; } return ch; },
    remove: () => { if (node.parentNode) node.parentNode.removeChild(node); },
    replaceChildren: (...a) => { while (children.length) node.removeChild(children[0]); a.forEach((x) => node.appendChild(x)); },
    addEventListener: (ev, fn) => { (ls[ev] = ls[ev] || []).push(fn); },
    removeEventListener: (ev, fn) => { ls[ev] = (ls[ev] || []).filter((f) => f !== fn); },
    click: () => { let stop = false; const ev = { stopPropagation: () => { stop = true; }, preventDefault: () => {}, target: node }; let cur = node; while (cur && !stop) { ev.currentTarget = cur; (cur._ls?.click || []).slice().forEach((fn) => fn(ev)); cur = cur.parentNode; } },
    contains: (t) => t === node || children.some((c) => c.contains && c.contains(t)),
    closest: (sel) => { let c = node, p = parseSel(sel); while (c) { if (p(c)) return c; c = c.parentNode; } return null; },
    focus: () => {},
    getBoundingClientRect: () => (node.id === "v9PlotHelpPopover" ? { width: 300, height: 180, left: 0, top: 0 } : (node._rect || { width: 740, height: 280 })),
  };
  Object.defineProperty(node, "innerHTML", { get: () => _html || children.map((c) => c.outerHTML).join(""), set: (v) => { _html = String(v || ""); setHtml(node, _html); } });
  node.querySelectorAll = (sel) => {
    const walk = (r, p, acc = []) => { r.children.forEach((c) => { if (p(c)) acc.push(c); walk(c, p, acc); }); return acc; };
    const seen = new Set(), out = [];
    String(sel || "").split(",").map((a) => a.trim()).filter(Boolean).forEach((alt) => {
      let cur = [node];
      alt.split(/\s+/).forEach((part) => { const p = parseSel(part), nx = []; cur.forEach((r) => walk(r, p, nx)); cur = nx; });
      cur.forEach((el) => { if (!seen.has(el)) { seen.add(el); out.push(el); } });
    });
    return out;
  };
  node.querySelector = (s) => node.querySelectorAll(s)[0] || null;
  return node;
}
const docBody = mkNode("body"), docLs = {}, winLs = {};
const timers = new Map(); let nextTid = 1;
const ctx = {
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, WeakSet, JSON, RegExp, Intl, TypeError, Error,
  get innerWidth() { return 1440; }, get innerHeight() { return 900; },
  setTimeout: (fn, ms) => { const id = nextTid++; timers.set(id, { fn, ms, cleared: false }); return id; },
  clearTimeout: (id) => { const t = timers.get(id); if (t) t.cleared = true; },
  requestAnimationFrame: (fn) => { fn(); return 0; }, cancelAnimationFrame: () => {},
  addEventListener: (ev, fn) => { (winLs[ev] = winLs[ev] || []).push(fn); },
  removeEventListener: (ev, fn) => { winLs[ev] = (winLs[ev] || []).filter((f) => f !== fn); },
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  document: {
    body: docBody, documentElement: mkNode("html"), activeElement: null,
    createElement: (t) => mkNode(t), createElementNS: (_ns, t) => mkNode(t),
    createTextNode: (t) => Object.assign(mkNode("text"), { _text: String(t) }),
    getElementById: (id) => docBody.querySelector("#" + id),
    querySelector: (s) => docBody.querySelector(s), querySelectorAll: (s) => docBody.querySelectorAll(s),
    addEventListener: (ev, fn) => { (docLs[ev] = docLs[ev] || []).push(fn); },
    removeEventListener: (ev, fn) => { docLs[ev] = (docLs[ev] || []).filter((f) => f !== fn); },
  },
};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = { state: { metric: "steps", resolution: "1d", timeframe: "month", mode: "to_date", theme: "white", palette: "maritime" }, escHtml: (s) => String(s ?? ""), fmtNum: (n) => String(Math.round(Number(n || 0))), getActiveSpanTag: () => "MTD" };
ctx.V9 = ctx.AgyV9;
""".replace("__STORE_INIT__", json.dumps(store_init or {}))
    return shim + "\n" + loads + "\n"


def test_billing_unified_dom_icons_persistence_palette_and_scoped(tmp_path: Path) -> None:
    """Verify unified Daily Cost bar, 13px entity SVG icons, tab persistence, Top-10 palette, Other rollup, scoped view, PlotHelp & footer legends."""
    files = (
        "v9_ui_shared.js", "v9_project_palette.js", "v9_plot_help.js",
        "v9_billing_project_chart.js", "v9_billing_pool_chart.js", "v9_billing_client.js", "v9_billing_unified.js",
    )
    probe = _vm_prelude(files) + r"""
const kpiGrid = mkNode("div", "v9BillingKpiGrid");
const poolCard = mkNode("article", "v9BillingDailyPoolCard");
poolCard.appendChild(mkNode("div", "v9DailyPoolCostChart"));
poolCard.appendChild(mkNode("div", "v9DailyModelTableWrap"));
const secPair = mkNode("div", "v9BillingSecondaryPair");
const clientHost = mkNode("div", "v9ClientBillingHost");
[kpiGrid, poolCard, secPair, clientHost].forEach((n) => docBody.appendChild(n));

const oldHeavy = [0, 1].map((i) => ({
  project_id: "old_" + i, project_name: "Old " + i, window_steps: 9000 - i, last_updated_ts: 1000 + i,
  tokens: 90000 - i * 100, direct_api_usd: 90 - i, market_value_usd: 900 - i * 10, cost_share_pct: 30 - i,
}));
const newLight = Array.from({ length: 10 }, (_, i) => ({
  project_id: "new_" + i, project_name: "New " + i, window_steps: 20 + i, last_updated_ts: 2000 + i,
  tokens: 1000 + i * 10, direct_api_usd: 1 + i * 0.1, market_value_usd: 10 + i, cost_share_pct: 4,
}));
const allProjs = [...oldHeavy, ...newLight];
const bundle = {
  period: { label: "MTD", resolution: "1d", live: true },
  kpis: { window_tokens: 200000, window_cost_usd: 1900 },
  project_hierarchy: { dates: ["2026-12-26"], top_projects: [...oldHeavy, ...newLight.slice(0, 8)], other_projects: newLight.slice(8) },
  model_rate_card: [
    { model_key: "hydrogen", label: "Gemini 4 Hydrogen", uncached_input_tokens: 60000, cached_input_tokens: 20000, output_tokens: 20000, input_usd_per_1m: 1.25, cached_usd_per_1m: 0.3, output_usd_per_1m: 5.0, direct_api_usd: 10.0, market_value_usd: 120.0, actual_calls: 20 },
    { model_key: "carbon", label: "Gemini 4 Carbon", uncached_input_tokens: 30000, cached_input_tokens: 10000, output_tokens: 10000, input_usd_per_1m: 2.5, cached_usd_per_1m: 0.6, output_usd_per_1m: 10.0, direct_api_usd: 5.0, market_value_usd: 80.0, actual_calls: 10 },
    { model_key: "argon", label: "Gemini 4 Argon", deprecated: true, uncached_input_tokens: 5000, cached_input_tokens: 1000, output_tokens: 1000, input_usd_per_1m: 2.0, cached_usd_per_1m: 0.5, output_usd_per_1m: 8.0, direct_api_usd: 1.0, market_value_usd: 12.0, actual_calls: 3 },
  ],
  home_billing: {
    summary: { market_value_usd: 1900, direct_api_usd: 185, plan_usd: 199.99, credits_usd: 0 },
    project_cost_rows: allProjs,
    daily_cost_by_model: { dates: ["2026-12-26"], series: [{ model_key: "hydrogen", data: [120] }, { model_key: "carbon", data: [80] }, { model_key: "argon", data: [12] }] },
    daily_cost_by_project: { dates: ["2026-12-26"], series: allProjs.map((p) => ({ project_id: p.project_id, label: p.project_name, data: [p.market_value_usd] })) },
  },
};
ctx.V9.state.bundle = bundle;
ctx.V9.BillingClient.render(bundle);

const bar = docBody.querySelector("#v9BillingUnifiedBar");
assert.ok(bar && docBody.querySelector("#v9BillingUnifiedTitle").textContent === "Daily Cost");
assert.ok(bar.querySelector('[data-plot-help="billing"]'));
const tabModels = docBody.querySelector("#v9BuTabModels"), tabProjects = docBody.querySelector("#v9BuTabProjects");
assert.ok(tabModels && tabProjects);
[["models", tabModels], ["projects", tabProjects]].forEach(([k, btn]) => {
  const svg = btn.querySelector(".v9-entity-tab-svg");
  assert.ok(svg && svg.getAttribute("width") === "13" && svg.getAttribute("height") === "13");
  assert.strictEqual(svg.outerHTML, ctx.V9.ProjectPalette.getEntityTabIconMarkup(k));
});

const projCards = docBody.querySelectorAll("#v9HomeProjectsCard");
assert.strictEqual(projCards.length, 1);
assert.ok(poolCard.contains(projCards[0]) && !clientHost.contains(projCards[0]));
assert.ok(clientHost.classList.contains("is-bu-hosted"));

tabProjects.click();
assert.strictEqual(ctx.V9.BillingUnified.getTab(), "projects");
assert.strictEqual(store.agy_v9_billing_tab, "projects");
assert.ok(docBody.querySelector("#v9DailyPoolCostChart").hidden && docBody.querySelector("#v9DailyModelTableWrap").hidden);
assert.ok(!projCards[0].hidden && !projCards[0].classList.contains("is-bu-hidden"));

const PP = ctx.V9.ProjectPalette;
const verifyTop10Swatches = () => {
  const rows = docBody.querySelectorAll('table[data-v9-table="billing_projects"] tbody tr.v9-bill-proj-row');
  const prim = rows.filter((r) => !r.classList.contains("v9-proj-other-child"));
  assert.strictEqual(prim.length, 10);
  prim.forEach((r) => {
    const pid = r.getAttribute("data-bill-pid");
    assert.ok(pid.startsWith("new_"), "Expected recent project in Top 10, got " + pid);
    assert.strictEqual(r.querySelector(".v9-swatch-dot").style.background.toLowerCase(), PP.resolveProjectColor(bundle, pid).toLowerCase());
  });
};
verifyTop10Swatches();
docBody.querySelector('[data-bill-sort="billing_projects"][data-bill-key="project"]').click();
verifyTop10Swatches();

const rollupBtn = docBody.querySelector('tr[data-bill-rollup="other"] .v9-proj-rollup-btn');
assert.ok(rollupBtn && rollupBtn.textContent.includes("Other Projects (2)"));
rollupBtn.click();
const otherKids = docBody.querySelectorAll('table[data-v9-table="billing_projects"] tbody tr.v9-proj-other-child');
assert.strictEqual(otherKids.length, 2);
assert.deepStrictEqual(otherKids.map((r) => r.getAttribute("data-bill-pid")).sort(), ["old_0", "old_1"]);
otherKids.forEach((r) => {
  const bg = r.querySelector(".v9-swatch-dot").style.background.toLowerCase();
  assert.ok(bg === "#64748b" || bg === "#94a3b8");
});

const scopedBundle = Object.assign({}, bundle, { project_scope: { project_id: "new_0", project_name: "New 0" }, project_billing: { project_id: "new_0", project_name: "New 0", session_count: 1, session_cost_ledger: [] } });
ctx.V9.state.bundle = scopedBundle;
ctx.V9.BillingClient.render(scopedBundle);
assert.strictEqual(bar.querySelector(".v9-bu-tabs").hidden, true);
assert.strictEqual(clientHost.classList.contains("is-bu-hosted"), false);
assert.strictEqual(docBody.querySelector("#v9DailyPoolCostChart").hidden, false);
assert.strictEqual(docBody.querySelector("#v9DailyModelTableWrap").hidden, false);
assert.strictEqual(store.agy_v9_billing_tab, "projects");

ctx.V9.state.bundle = bundle;
const bHelp = ctx.V9.PlotHelp.getContent("billing");
assert.ok(bHelp.guides.includes("API Cost") && bHelp.guides.includes("Market Value") && bHelp.guides.includes("5h") && bHelp.guides.includes("7d"));
assert.strictEqual(ctx.V9.PlotHelp.open("billing"), true);
assert.ok(docBody.querySelector("#v9PlotHelpTitle").textContent.length > 0);
ctx.V9.PlotHelp.close(false);
assert.strictEqual(docBody.querySelector("#v9PlotHelpTitle").textContent, "");
docBody.querySelectorAll(".v9-plot-help-v").forEach((n) => assert.strictEqual(n.textContent, ""));

["daily_cost_models", "billing_projects"].forEach((k) => {
  const h = ctx.V9.UiShared.renderTableFooterLegend(k);
  assert.ok(h.includes('class="v9-lg-full"') && h.includes('class="v9-lg-short"'));
});
console.log(JSON.stringify({ ok: true }));
"""
    assert _run_node(tmp_path, "probe_billing_unified.js", probe)["ok"] is True


def test_boot_retry_backoff_and_transient_filter(tmp_path: Path) -> None:
    """Verify V9AuthBoot retry delays, transient error filtering, timer replacement/clear, and v9_app.js wiring."""
    probe = _vm_prelude(("v9_auth_boot.js",)) + r"""
const AB = ctx.window.V9AuthBoot;
assert.deepStrictEqual(Array.from(AB.BOOT_RETRY_DELAYS_MS), [1500, 3000]);
[new TypeError("Failed to fetch"), { status: 0 }, { status: 408 }, { status: 429 }, { status: 502 }, { status: 503 }, { status: 504 }]
  .forEach((e) => assert.strictEqual(AB.isTransientStatsError(e), true));
[null, { status: 400 }, { status: 401 }, { status: 403 }, { status: 404 }]
  .forEach((e) => assert.strictEqual(AB.isTransientStatsError(e), false));

let hits = 0;
assert.strictEqual(AB.scheduleBootRetry(() => { hits += 1; }, 0), 1500);
assert.strictEqual(timers.size, 1);
assert.strictEqual(AB.scheduleBootRetry(() => { hits += 1; }, 1), 3000);
assert.strictEqual(timers.get(1).cleared, true);
assert.strictEqual(timers.get(2).cleared, false);
assert.strictEqual(AB.scheduleBootRetry(() => { hits += 1; }, 2), 0);
assert.strictEqual(timers.get(2).cleared, true);

assert.strictEqual(AB.scheduleBootRetry(() => { hits += 1; }, 0), 1500);
AB.clearBootRetry();
assert.strictEqual(timers.get(3).cleared, true);
assert.strictEqual(hits, 0);
console.log(JSON.stringify({ ok: true }));
"""
    assert _run_node(tmp_path, "probe_boot_retry.js", probe)["ok"] is True

    app_js = (V9_DIR / "v9_app.js").read_text(encoding="utf-8")
    for token in ("clearBootRetry", "scheduleBootRetry", "bootRetryCount", "bootFetched = false", "gitReposBootPrefetched = false", "Reconnecting after restart"):
        assert token in app_js, f"Missing {token!r} in web/v9/v9_app.js"


@pytest.mark.asyncio
async def test_cold_stats_single_flight_and_ledger_double_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify cold SWR stats coalesces bypass_cache=False+True and fleet_index double-check runs refresh_ledger once."""
    stats_swr.clear_swr_cache()
    fleet_index.invalidate_fleet_index()
    try:
        ck = stats_swr.build_stats_cache_key(
            "current_month", "month", "to_date", 0, "", "", False, True,
            data_dir=cfg.AGY_DATA_DIR, brain_dir=cfg.AGY_BRAIN_DIR, db_file=cfg.AGY_DB_FILE,
            config_dir=cfg.AGY_CONFIG_DIR, bg_dir=cfg.AGY_BG_DIR,
        )
        b_kwargs = {"data_dir": cfg.AGY_DATA_DIR, "bg_dir": cfg.AGY_BG_DIR, "config_dir": cfg.AGY_CONFIG_DIR}
        calls = 0

        def _slow_builder(**_kw: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            time.sleep(0.06)
            return {"kpis": {"window_steps": 42}, "calls": calls}

        b0, b1 = await asyncio.gather(
            stats_swr.get_or_serve_stats_bytes(ck, build_fn=_slow_builder, build_kwargs=b_kwargs, bypass_cache=False),
            stats_swr.get_or_serve_stats_bytes(ck, build_fn=_slow_builder, build_kwargs=b_kwargs, bypass_cache=True),
        )
        assert calls == 1
        assert b0 == b1
        doc = json.loads(b0.decode("utf-8"))
        assert doc["ok"] is True and doc["calls"] == 1

        refresh_calls = 0

        def _slow_refresh(ledger: fleet_index.FleetLedger) -> fleet_index.FleetLedger:
            nonlocal refresh_calls
            refresh_calls += 1
            time.sleep(0.05)
            ledger.refresh_count += 1
            ledger.last_refresh_mono = time.monotonic()
            return ledger

        monkeypatch.setattr(fleet_index, "refresh_ledger", _slow_refresh)
        monkeypatch.setattr(fleet_index, "slice_bundle_from_ledger", lambda *_a, **_kw: {"ok": True, "sliced": True})
        monkeypatch.setattr(fleet_index, "enqueue_async_persist", lambda *_a, **_kw: 0)

        barrier = threading.Barrier(3)

        def _worker() -> dict[str, Any]:
            barrier.wait(timeout=5.0)
            return fleet_index.get_or_slice_stats_bundle(
                brain_dir=cfg.AGY_BRAIN_DIR, db_file=cfg.AGY_DB_FILE, config_dir=cfg.AGY_CONFIG_DIR,
                bg_dir=cfg.AGY_BG_DIR, data_dir=cfg.AGY_DATA_DIR, allow_stale_sidecars=True, persist_async=True,
            )

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _i: _worker(), range(3)))
        assert refresh_calls == 1
        assert all(r == {"ok": True, "sliced": True} for r in results)
    finally:
        stats_swr.clear_swr_cache()
        fleet_index.invalidate_fleet_index()


def test_speed_telemetry_passes_stripped_target_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify build_speed_first_pass_payload forwards stripped target_pid to build_project_and_session_speed."""
    captured: dict[str, Any] = {}

    def _fake_proj_sess(*_a: Any, **kw: Any) -> dict[str, Any]:
        captured.update(kw)
        return {"by_project": [], "by_session": [], "effort_medians_projects": [], "effort_medians_sessions": [], "project_runs": [], "session_runs": []}

    monkeypatch.setattr(speed_telemetry, "build_project_and_session_speed", _fake_proj_sess)
    speed_telemetry.build_speed_first_pass_payload(
        {}, {}, s_iso="2026-12-01", e_iso="2026-12-31", now_ep=1798281600.0, target_pid="  proj-alpha  ",
    )
    assert captured["target_pid"] == "proj-alpha"


def test_v560_polish_hygiene_and_budgets() -> None:
    """Verify 500L budgets, CSS/JS hygiene, SW cache version, and bundle/route registration."""
    budget_files = (
        "web/v9/v9_billing_unified.js", "web/v9/v9_billing_unified.css", "web/v9/v9_billing_client.js",
        "web/v9/v9_billing_project_chart.js", "web/v9/v9_plot_help.js", "web/v9/v9_ui_shared.js",
        "web/v9/v9_auth_boot.js", "web/v9/v9_app.js", "web/v9/v9_state.js",
        "src/agy_nexus/stats_swr.py", "src/agy_nexus/fleet_index.py", "src/agy_nexus/speed_telemetry.py", "src/agy_nexus/web_routes.py",
    )
    for rel in budget_files:
        n_lines = len((ROOT_DIR / rel).read_text(encoding="utf-8").splitlines())
        assert n_lines <= 500, f"{rel} exceeds 500 lines ({n_lines})"

    bu_css = (V9_DIR / "v9_billing_unified.css").read_text(encoding="utf-8")
    assert "!important" not in bu_css and not _EXT_URL_RE.search(bu_css)
    for token in ("@media (max-width: 480px)", "@media (max-width: 520px)", "flex-wrap: nowrap", "forced-colors: active", "prefers-reduced-motion: reduce"):
        assert token in bu_css, f"Missing {token!r} in v9_billing_unified.css"

    bu_js = (V9_DIR / "v9_billing_unified.js").read_text(encoding="utf-8")
    assert "innerHTML" not in bu_js and not _EXT_URL_RE.search(bu_js)

    assert "reg?.update?.()" in (V9_DIR / "v9_state.js").read_text(encoding="utf-8")
    assert 'CACHE_NAME = "agy-nexus-v5.6.4"' in (ROOT_DIR / "web" / "sw.js").read_text(encoding="utf-8")

    for reg_rel in ("scripts/build_web_bundles.py", "src/agy_nexus/web_routes.py"):
        txt = (ROOT_DIR / reg_rel).read_text(encoding="utf-8")
        assert "v9_billing_unified.css" in txt and "v9_billing_unified.js" in txt
