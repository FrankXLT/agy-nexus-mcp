#!/usr/bin/env python3
"""tests/test_v562_wave10e_wire_gemini_cap_and_monthly_pill.py -- Hermetic Wave 10E regression suite."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import handoff_wire_budget, telemetry_scanner, wire_window  # noqa: E402

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, lsStore = {}, ssStore = {};
const unesc = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","line","polygon"]);
const walk = (r, out = []) => { for (const c of (r && r.children) || []) { out.push(c); walk(c, out); } return out; };
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const toks = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!toks || toks.join("") !== part) return false;
  return toks.every((tok) => tok.startsWith("#") ? n.id === tok.slice(1) : (tok.startsWith(".") ? n.classList.contains(tok.slice(1)) : (tok.startsWith("[") ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === tok.toUpperCase())));
}
const matchesSel = (n, s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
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
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, style: {}, dataset: {},
    value: "", hidden: false, disabled: false, isConnected: true, clientWidth: 920, clientHeight: 360, offsetWidth: 240, offsetHeight: 160, _text: "", _html: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; },
    set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseFrag(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k === "value") node.value = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k in attrs; }, removeAttribute(k) { delete attrs[k]; },
    appendChild(c) { if (!c) return c; c.parentElement = node; node.children.push(c); return c; },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const i = node.children.indexOf(ref); if (i >= 0) node.children.splice(i, 0, c); else node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; },
    getBoundingClientRect() { return { width: node.clientWidth || 920, height: node.clientHeight || 360 }; },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), head = mkEl("head", "v9Head"), docEl = mkEl("html", "");
docEl.appendChild(head); docEl.appendChild(body);
const document = {
  documentElement: docEl, head, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  querySelectorAll: (s) => walk(docEl).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
};
function ResizeObserverMock(cb) { this.cb = cb; } ResizeObserverMock.prototype.observe = function() {}; ResizeObserverMock.prototype.disconnect = function() {};
const makeStorage = (obj) => ({ get length() { return Object.keys(obj).length; }, key: (i) => Object.keys(obj)[i] ?? null, getItem: (k) => (k in obj ? obj[k] : null), setItem: (k, v) => { obj[k] = String(v); }, removeItem: (k) => { delete obj[k]; } });
const ctx = {
  URL, URLSearchParams, Intl, TextEncoder, encodeURIComponent, process, console, setTimeout, clearTimeout,
  requestAnimationFrame: (cb) => { cb(); return 1; }, cancelAnimationFrame: () => {},
  assert: require("node:assert/strict"), ResizeObserver: ResizeObserverMock, HTMLElement: { prototype: { popover: "" } },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  localStorage: makeStorage(lsStore), sessionStorage: makeStorage(ssStore),
  location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" }, history: { replaceState() {} },
  innerWidth: 1440, innerHeight: 900, document,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
};
ctx.window = ctx.globalThis = ctx;
ctx.V9 = ctx.AgyV9 = {};
ctx.seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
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


def test_wave10e_wire_window_transport_percentile_and_subtools() -> None:
    """Backend wire_window + telemetry_scanner: transport classification, percentiles, priority sampling, subtools parity."""
    for prod in ("Gemini Mobile", "Gemini Web / Cloud MCP", "Gemini MCP Client"):
        assert wire_window.classify_wire_transport(prod) == "gemini_cap"
    for prod in ("Antigravity IDE (Praxis MCP)", "Antigravity IDE", "Web Dashboard", "antigravity_ide"):
        assert wire_window.classify_wire_transport(prod) == "local_ide"

    assert wire_window._percentile([], 50.0) == 0.0
    assert wire_window._percentile([42.0], 95.0) == 42.0
    assert wire_window._percentile([10.0, 20.0, 30.0, 40.0], 50.0) == 25.0
    assert wire_window._percentile([10.0, 20.0, 30.0, 40.0], 95.0) == 38.5
    assert wire_window._percentile([10.0, 20.0, 30.0], 50.0) == 20.0
    assert wire_window._percentile([10.0, 20.0, 30.0], 95.0) == 29.0

    recs: list[dict[str, Any]] = []
    for i in range(60):
        recs.append({"ts": f"2026-12-20T00:{i:02d}:00Z", "rpc": "tools/call", "tool": "praxis_search", "product": "Antigravity IDE (Praxis MCP)", "bytes": 51200, "kb": 50.0, "under_20kb_budget": False, "duration_ms": 20.0 + i})
    for i in range(8):
        recs.append({"ts": f"2026-12-20T01:{i:02d}:00Z", "rpc": "tools/call", "tool": "mcp_agy-nexus_heavy", "product": "Gemini Web / Cloud MCP", "bytes": 25600, "kb": 25.0, "under_20kb_budget": False, "duration_ms": 100.0 + i * 10})
    for i in range(12):
        recs.append({"ts": f"2026-12-20T02:{i:02d}:00Z", "rpc": "tools/call", "tool": "mcp_agy-nexus_light", "product": "Gemini Mobile", "bytes": 4096, "kb": 4.0, "under_20kb_budget": True, "duration_ms": 10.0 + i})

    summary = wire_window.summarize_wire_window(recs, limit=20, build_top_subtools_fn=telemetry_scanner._build_top_subtools, effective_product_fn=telemetry_scanner._effective_record_product)
    assert summary["total_recorded_calls"] == 80 and summary["plotted_calls_count"] == 20 and summary["truncated"] is True
    wcalls = summary["window_calls"]
    assert len(wcalls) == 20
    assert all("server" in c and "transport" in c for c in wcalls)
    gem_over_sampled = [c for c in wcalls if c["transport"] == "gemini_cap" and c["kb"] > 20.0]
    assert len(gem_over_sampled) == 8  # 100% of gemini_cap >20 KB preserved despite 60 local_ide >20 KB flood
    assert summary["gemini_calls"] == 20 and summary["gemini_over_20kb_calls"] == 8 and summary["gemini_compliance_pct"] == 60.0
    assert summary["local_ide_calls"] == 60 and summary["local_ide_over_20kb_calls"] == 60
    assert summary["by_server"]["agy-praxis"]["calls"] == 60 and summary["by_server"]["agy-praxis"]["transport"] == "local_ide"
    assert summary["by_server"]["agy-nexus"]["calls"] == 20 and summary["by_server"]["agy-nexus"]["gemini_over_20kb_calls"] == 8

    # Mixed + Gemini-only + Local-only subtools & delegation parity
    sub_recs = [
        {"tool": "mcp_agy-nexus_mixed_tool", "product": "Gemini Web / Cloud MCP", "bytes": 24576, "kb": 24.0, "under_20kb_budget": False, "duration_ms": 80.0},
        {"tool": "mcp_agy-nexus_mixed_tool", "product": "Gemini Mobile", "bytes": 8192, "kb": 8.0, "under_20kb_budget": True, "duration_ms": 40.0},
        {"tool": "mcp_agy-nexus_mixed_tool", "product": "Antigravity IDE", "bytes": 40960, "kb": 40.0, "under_20kb_budget": False, "duration_ms": 10.0},
        {"tool": "mcp_agy-nexus_mixed_tool", "product": "Antigravity IDE", "bytes": 10240, "kb": 10.0, "under_20kb_budget": True, "duration_ms": 20.0},
        {"tool": "praxis_outline", "product": "Antigravity IDE (Praxis MCP)", "bytes": 61440, "kb": 60.0, "under_20kb_budget": False, "duration_ms": 15.0},
        {"tool": "mcp_agy-nexus_gem_only", "product": "Gemini MCP Client", "bytes": 22528, "kb": 22.0, "under_20kb_budget": False, "duration_ms": 50.0},
    ]
    rows_ts = telemetry_scanner._build_top_subtools(sub_recs)
    rows_ww = wire_window.build_top_subtools(sub_recs, telemetry_scanner._effective_record_product)
    assert rows_ts == rows_ww
    by_key = {r["display_name"]: r for r in rows_ts}
    mx = by_key["agy-nexus:mixed_tool"]
    assert mx["transport"] == "mixed" and mx["max_kb"] == 40.0 and mx["p50_kb"] == 17.0 and mx["p95_kb"] == 37.6
    assert mx["p50_ms"] == 30.0 and mx["p95_ms"] == 74.0 and mx["gemini_under_20kb_pct"] == 50.0 and mx["gemini_over_20kb_count"] == 1
    assert by_key["agy-praxis:praxis_outline"]["transport"] == "local_ide" and by_key["agy-praxis:praxis_outline"]["gemini_under_20kb_pct"] is None
    assert by_key["agy-nexus:gem_only"]["transport"] == "gemini_cap" and by_key["agy-nexus:gem_only"]["gemini_under_20kb_pct"] == 0.0 and by_key["agy-nexus:gem_only"]["gemini_over_20kb_count"] == 1


def test_wave10e_handoff_wire_budget_and_ast_guard() -> None:
    """Backend handoff_wire_budget + handoff.py: fast path, Stages 1-5 escaping-heavy cap, immutability, AST check."""
    small = {"ok": True, "status": "DONE", "token": "nxl_secret_token_1234567890"}
    small_snap = json.loads(json.dumps(small))
    fast_s = handoff_wire_budget.serialize_handoff_response(small)
    fast_d = json.loads(fast_s)
    assert "wire_compacted" not in fast_d and "nxl_" not in fast_s and "[REDACTED_LEASE_TOKEN]" in fast_s and small == small_snap

    esc_heavy = ('"\\\n\t' * 2500) + "nxl_abcdefghijklmnopqrstuvwxyz"
    bloated = {
        "ok": True, "status": "RESUMED", "handoff_id": "hf-10e", "conv_id": "conv-10e", "workspace_path": "/ws/proj",
        "handoff_file": "/ws/proj/hf.md", "persisted_bytes": 99999, "error": esc_heavy,
        "bridge_response": {"ok": True, "raw": "R" * 9000, "stdout": "S" * 9000, "extra_blob": "E" * 5000},
        "api_run": {"ok": True, "run_id": "run-1", "output": "O" * 9000, "summary": "U" * 9000},
        "recommended_setup": {"model": "gemini-3", "effort": "High", "reason": "X" * 3000, "extra": "Y" * 3000},
        "customization_scope_info": {"big": "Z" * 5000}, "workflow_preview": "W" * 5000, "baton_preview": "B" * 5000,
        "advisories": ["A" * 2000 for _ in range(8)],
        "execution_mode_advisory": esc_heavy, "handoff_advisory": esc_heavy, "assistant_guidance": esc_heavy,
        "suggested_actions": {"phase": "done", "prompt": "P" * 4000, "followup_xml": "<xml>" + ("F" * 6000) + "</xml>"},
        "launch_card": {"title": "Card", "prompt": "C" * 5000, "body": esc_heavy},
    }
    snap = json.loads(json.dumps(bloated))
    for stage_payload in (
        {**bloated, "error": "", "assistant_guidance": "short", "launch_card": {"title": "Card", "body": "B" * 800}},
        bloated,  # forces Stage 5 minimal + proportional escaping-safe trimming
    ):
        out_s = handoff_wire_budget.serialize_handoff_response(stage_payload)
        raw_bytes = len(out_s.encode("utf-8"))
        esc_bytes = len(json.dumps(out_s, ensure_ascii=False).encode("utf-8"))
        assert raw_bytes < 19500 and esc_bytes < 19500, f"raw={raw_bytes} esc={esc_bytes}"
        assert "nxl_" not in out_s
        assert json.loads(out_s)["wire_compacted"] is True
    assert bloated == snap  # caller dict NOT mutated

    handoff_src = (REPO_ROOT / "src" / "agy_nexus" / "handoff.py").read_text(encoding="utf-8")
    tree = ast.parse(handoff_src)
    imports_serializer = any(
        isinstance(n, ast.ImportFrom) and n.module == "agy_nexus.handoff_wire_budget" and any(a.name == "serialize_handoff_response" for a in n.names)
        for n in ast.walk(tree)
    )
    assert imports_serializer
    assert not re.search(r"return\s+json\.dumps\(\s*scrub_nxl_tokens\([^)]*\)\s*,\s*indent\s*=\s*2", handoff_src)


def test_wave10e_frontend_wire_card_scatter_filters_and_xss() -> None:
    """Frontend v9_wire_card.js + v9_charts.js + v9_analytics.js: colors, zoom, pills, sorting, solo/multi, single init, XSS."""
    res = _run_node(r"""
let initCalls = 0, lastOption = null, lastSetOpts = [];
const chartInst = {
  _disposed: false,
  getDom: () => document.getElementById("v9WireScatterWrap"),
  isDisposed: () => chartInst._disposed,
  getWidth: () => 920, getHeight: () => 360,
  resize() {},
  setOption(opt) { lastOption = opt; lastSetOpts.push(opt); },
  dispose() { chartInst._disposed = true; },
};
window.echarts = { init: (host) => { initCalls += 1; chartInst._disposed = false; return chartInst; } };
V9.state = { metric: "steps", timeframe: "month", mode: "to_date" };
V9.escHtml = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
V9.fmtNum = (n) => Math.round(Number(n || 0)).toLocaleString("en-US");
V9.fmtBytes = (b) => `${Math.round(Number(b || 0))} B`;
V9.getSeriesColor = (i) => (i === 1 ? "#059669" : "#2563EB");

const card = seed("section", "v9WireCard", document.body);
seed("h3", "v9WireTitle", card);
seed("div", "v9WireSub", card);
seed("div", "v9WireScatterWrap", card);
seed("div", "v9WireClientHost", card);
const drawer = seed("details", "v9WireCallsDrawer", card);
const sum = seed("summary", "", drawer); sum.textContent = "Top MCP Sub-Tools";
seed("div", "v9WireCallsHost", drawer);

loadV9("v9_wire_card.js");
loadV9("v9_charts.js");
loadV9("v9_analytics.js");

const calls = [
  { tool: "praxis_search", server: "agy-praxis", product: "Antigravity IDE (Praxis MCP)", kb: 220.0, duration_ms: 45, under_20kb_budget: false },
  { tool: "praxis_search", server: "agy-praxis", product: "Antigravity IDE (Praxis MCP)", kb: 60.0, duration_ms: 25, under_20kb_budget: false },
  { tool: "mcp_agy-nexus_alpha", server: "agy-nexus", product: "Gemini Web / Cloud MCP", kb: 12.0, duration_ms: 100, under_20kb_budget: true },
  { tool: "mcp_agy-nexus_alpha", server: "agy-nexus", product: "Gemini Web / Cloud MCP", kb: 24.5, duration_ms: 160, under_20kb_budget: false },
  { tool: "mcp_agy-nexus_<script>x</script>", server: "agy-nexus", product: "Gemini Mobile", kb: 8.0, duration_ms: 30, under_20kb_budget: true },
  { tool: "mcp_agy-nexus_<script>x</script>", server: "agy-nexus", product: "Gemini Mobile", kb: 10.0, duration_ms: 50, under_20kb_budget: true },
];
const bundle = {
  wire_telemetry: {
    total_recorded_calls: 6, plotted_calls_count: 6, truncated: false,
    gemini_calls: 4, gemini_over_20kb_calls: 1, local_ide_calls: 2,
    by_server: { "agy-praxis": { calls: 2, kb: 280 }, "agy-nexus": { calls: 4, kb: 54.5 } },
    window_calls: calls,
  },
};

V9.Analytics.renderWireSection(bundle);
const allOpt = lastOption;
const allSub = document.getElementById("v9WireSub").textContent;
const callsHtml = document.getElementById("v9WireCallsHost").innerHTML;
const ctrlHtml = document.getElementById("v9WireControlsHost").innerHTML;

// Test Server pill filter (agy-nexus vs agy-praxis vs All) and native Log KB Y-axis
card.querySelector('[data-wire-server="agy-nexus"]').click();
const nexusRows = card.querySelectorAll("tr[data-wire-key]").length;
const nexusYAxis = lastOption.yAxis;
card.querySelector('[data-wire-server="agy-praxis"]').click();
const praxisRows = card.querySelectorAll("tr[data-wire-key]").length;
card.querySelector('[data-wire-server=""]').click();
const allResetRows = card.querySelectorAll("tr[data-wire-key]").length;

// Test sortable headers
card.querySelector('[data-wire-sort="p95Ms"]').click();
const firstAfterMsSort = card.querySelector("tr[data-wire-key]").getAttribute("data-wire-key");
card.querySelector('[data-wire-sort="p95Kb"]').click();
const firstAfterKbSort = card.querySelector("tr[data-wire-key]").getAttribute("data-wire-key");
card.querySelector('[data-wire-sort="gemUnder20Pct"]').click();
const firstAfterGemSort = card.querySelector("tr[data-wire-key]").getAttribute("data-wire-key");

// Tap-to-solo + 2-row multi-select comparison
const rows = card.querySelectorAll("tr[data-wire-key]");
rows[0].click();
const soloSeries = lastOption.series;
const clear1Text = card.querySelector("[data-wire-clear]").textContent;
card.querySelectorAll("tr[data-wire-key]")[1].click();
const multiSeries = lastOption.series;
const clear2Text = card.querySelector("[data-wire-clear]").textContent;
card.querySelector("[data-wire-clear]").click();

// Test gemMax=180 unclipped on native Log KB Y-axis via V9.Charts.renderWireChart
const bigGemOpt = V9.Charts.renderWireChart({
  wire_telemetry: {
    window_calls: [
      { tool: "mcp_agy-nexus_big", server: "agy-nexus", product: "Gemini Web / Cloud", kb: 180.0, duration_ms: 90, under_20kb_budget: false },
      { tool: "praxis_search", server: "agy-praxis", product: "Antigravity IDE", kb: 220.0, duration_ms: 30, under_20kb_budget: false },
    ],
  },
}).opt;

// XSS in tooltip formatter
const tipXss = allOpt.tooltip.formatter({ data: { value: [10, 5, 10], tool: "<script>alert(1)</script>", product: "<b>Gemini</b>" } });

console.log(JSON.stringify({
  initCalls, allSub, callsHtml, ctrlHtml, tipXss,
  allSeries: allOpt.series.map((s) => ({ name: s.name, z: s.z || 0, color: s.itemStyle?.color, markLine: s.markLine || null, data: s.data })),
  allYAxis: { type: allOpt.yAxis.type, min: allOpt.yAxis.min, max: allOpt.yAxis.max, name: allOpt.yAxis.name },
  nexusYAxis: { type: nexusYAxis.type, min: nexusYAxis.min, max: nexusYAxis.max, name: nexusYAxis.name },
  bigGemYAxis: { type: bigGemOpt.yAxis.type, min: bigGemOpt.yAxis.min, max: bigGemOpt.yAxis.max, name: bigGemOpt.yAxis.name },
  nexusRows, praxisRows, allResetRows, firstAfterMsSort, firstAfterKbSort, firstAfterGemSort,
  soloSeries: soloSeries.map((s) => ({ name: s.name, z: s.z || 0, opacity: s.itemStyle?.opacity, color: s.itemStyle?.color, data: s.data })),
  multiSeries: multiSeries.map((s) => ({ name: s.name, z: s.z || 0, opacity: s.itemStyle?.opacity, color: s.itemStyle?.color, data: s.data })),
  clear1Text, clear2Text,
}));
""")
    assert res["initCalls"] == 1
    by_name = {s["name"]: s for s in res["allSeries"]}
    ide_s, gem_s, ovr_s = by_name["Antigravity IDE"], by_name["Gemini Web / Cloud"], by_name["Gemini >20 KB"]
    assert ide_s["color"] == "#2563EB" and all("borderColor" not in (p.get("itemStyle") or {}) for p in ide_s["data"])
    assert gem_s["color"] == "#059669" and all(p["value"][1] <= 20 for p in gem_s["data"])
    assert ovr_s["z"] == 4 and ovr_s["color"] == "#B91C1C" and len(ovr_s["data"]) == 1
    assert ide_s["markLine"]["data"][0]["yAxis"] == 20
    assert ide_s["markLine"]["data"][0]["label"]["formatter"] == "20 KB Gemini cap"

    for ax in (res["allYAxis"], res["nexusYAxis"], res["bigGemYAxis"]):
        assert ax["type"] == "log" and ax["min"] == 0.1 and ax["max"] >= 50 and ax["name"] == "KB (log)"
    assert res["bigGemYAxis"]["max"] >= 180
    assert res["nexusRows"] == 2 and res["praxisRows"] == 1 and res["allResetRows"] == 3
    assert res["firstAfterMsSort"] == "agy-nexus:alpha"
    assert res["firstAfterKbSort"] == "agy-praxis:praxis_search"
    assert res["firstAfterGemSort"] == "agy-nexus:alpha"
    assert 'data-tone="muted"' in res["callsHtml"] and ">—<" in res["callsHtml"]
    assert 'is-warn" title="No 20 KB cap' not in res["callsHtml"] and 'is-fault" title="No 20 KB cap' not in res["callsHtml"]

    assert res["clear1Text"] == "Clear (1)" and res["clear2Text"] == "Clear (2)"
    solo_bg = next(s for s in res["soloSeries"] if s["name"] == "Other calls")
    solo_m = next(s for s in res["soloSeries"] if s["name"] in ("Median", "Median Trajectory"))
    assert solo_bg["opacity"] == 0.12 and solo_m["z"] >= 6
    assert any(p.get("label", {}).get("formatter") == "M" for p in solo_m["data"])
    multi_m = next(s for s in res["multiSeries"] if s["name"] in ("Median", "Median Trajectory"))
    sel_cols = [s["color"] for s in res["multiSeries"] if s["name"] not in ("Other calls", "Median", "Median Trajectory", "Drift Trails")]
    assert len(multi_m["data"]) >= 2 and len(set(sel_cols)) == 2
    assert "≤20 KB" in res["allSub"] and "1 over" in res["allSub"] and "(no 20 KB cap)" in res["allSub"]
    assert "<script>" not in res["callsHtml"] and "&lt;script&gt;" in res["callsHtml"]
    assert "<script>" not in res["ctrlHtml"] and "<script>" not in res["tipXss"] and "&lt;script&gt;" in res["tipXss"]


def test_wave10e_css_plot_help_and_hygiene() -> None:
    """CSS, plot help/guide markers, and hygiene across Wave 10E files (0 !important, 0 emojis, 0 'operator')."""
    css = (V9_DIR / "v9_wire_card.css").read_text(encoding="utf-8")
    assert "table-layout: fixed" in css
    assert re.search(r"@media\s*\(\s*max-width\s*:\s*639px\s*\)", css)

    for name in ("v9_plot_help.js", "v9_plot_guide_data.js"):
        txt = (V9_DIR / name).read_text(encoding="utf-8")
        for token in ("20 KB Gemini cap", "M", "P50", "P95"):
            assert token in txt, f"{name} missing {token}"

    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    wave10e_files = [
        SRC_DIR / "agy_nexus" / "wire_window.py", SRC_DIR / "agy_nexus" / "handoff_wire_budget.py", SRC_DIR / "agy_nexus" / "handoff.py",
        V9_DIR / "v9_wire_card.js", V9_DIR / "v9_wire_card.css", V9_DIR / "v9_charts.js", V9_DIR / "v9_analytics.js",
        V9_DIR / "v9_plot_help.js", V9_DIR / "v9_plot_guide_data.js", V9_DIR / "v9_billing_client.js", V9_DIR / "v9_budget_limits.js",
    ]
    for path in wave10e_files:
        txt = path.read_text(encoding="utf-8")
        assert "!important" not in txt, f"!important found in {path.name}"
        assert not emoji_re.findall(txt), f"emoji found in {path.name}"
        assert not re.findall(r"\boperator\b", txt, re.I), f"'operator' found in {path.name}"


def test_wave10e_billing_monthly_cap_corner_pill() -> None:
    """v9_billing_client.js + v9_budget_limits.js: Monthly Cap corner pill combined and standalone."""
    def _eval_cases(load_budget_limits: bool) -> dict[str, Any]:
        loader = 'loadV9("v9_budget_limits.js");\n' if load_budget_limits else ""
        return _run_node(loader + r"""
seed("div", "v9BillingKpiGrid", document.body);
seed("div", "v9ClientBillingHost", document.body);
V9.state = { timeframe: "month", mode: "to_date" };
loadV9("v9_billing_client.js");
function probe(gab) {
  V9.BillingClient.render({
    period: { timeframe: "month", horizon_mode: "to_date", label: "MTD" },
    kpis: { window_tokens: 1000 },
    home_billing: { summary: { plan_usd: 199.99, credits_usd: 0, direct_api_usd: 0, market_value_usd: 250 } },
    gemini_api_budget: gab,
  });
  const pill = document.getElementById("v9BillingKpiGrid").querySelector('[data-billing-kpi="api_gov"] .v9-bill-kpi-pill');
  const direct = V9.ApiBudget?.resolveBudgetPill ? V9.ApiBudget.resolveBudgetPill(gab, { spent: gab.windows["5h"].spent_usd }, { spent: gab.windows["7d"].spent_usd }) : null;
  return { state: pill.getAttribute("data-gov-state"), label: pill.textContent, direct };
}
const futureReset = new Date(Date.now() + 7 * 86400000).toISOString();
const monthlyZero = probe({ state: "CAP_REACHED", spend_cap_reached: true, spend_cap_latch: { scope: "monthly", reset_time: futureReset }, windows: { "5h": { limit_usd: 10, spent_usd: 0 }, "7d": { limit_usd: 50, spent_usd: 0 } } });
const monthlyNonZero = probe({ state: "CAP_REACHED", spend_cap_reached: true, spend_cap_latch: { scope: "monthly", reset_time: futureReset }, windows: { "5h": { limit_usd: 10, spent_usd: 2.5 }, "7d": { limit_usd: 50, spent_usd: 2.5 } } });
const scope5hZero = probe({ state: "CAP_REACHED", spend_cap_reached: true, spend_cap_latch: { scope: "5h", reset_time: futureReset }, windows: { "5h": { limit_usd: 10, spent_usd: 0 }, "7d": { limit_usd: 50, spent_usd: 0 } } });
console.log(JSON.stringify({ monthlyZero, monthlyNonZero, scope5hZero }));
""")

    for with_limits in (True, False):
        out = _eval_cases(with_limits)
        assert out["monthlyZero"]["state"] == "crit" and out["monthlyZero"]["label"] == "Monthly Cap"
        assert out["monthlyNonZero"]["state"] == "crit" and out["monthlyNonZero"]["label"] == "0% Cap Reached"
        assert out["scope5hZero"]["state"] == "crit" and out["scope5hZero"]["label"] == "0% Cap Reached"
        if with_limits:
            assert out["monthlyZero"]["direct"] == {"state": "crit", "label": "Monthly Cap"}
            assert out["monthlyNonZero"]["direct"] == {"state": "crit", "label": "0% Cap Reached"}
            assert out["scope5hZero"]["direct"] == {"state": "crit", "label": "0% Cap Reached"}


def test_wave10e_line_budget_guard() -> None:
    """Line budget guard: all Wave 10E source, doc, and test files <= 500L (test <= 490L)."""
    targets = [
        SRC_DIR / "agy_nexus" / "wire_window.py", SRC_DIR / "agy_nexus" / "telemetry_scanner.py",
        SRC_DIR / "agy_nexus" / "handoff_wire_budget.py", SRC_DIR / "agy_nexus" / "handoff.py",
        V9_DIR / "v9_wire_card.js", V9_DIR / "v9_wire_card.css", V9_DIR / "v9_charts.js", V9_DIR / "v9_analytics.js",
        V9_DIR / "v9_plot_help.js", V9_DIR / "v9_plot_guide_data.js", V9_DIR / "v9_billing_client.js", V9_DIR / "v9_budget_limits.js",
        REPO_ROOT / "docs" / "STUDIO_TOUR.md", REPO_ROOT / "docs" / "WORKFLOWS.md", REPO_ROOT / "docs" / "ROADMAP.md",
    ]
    for p in targets:
        lines = len(p.read_text(encoding="utf-8").splitlines())
        assert lines <= 500, f"{p.relative_to(REPO_ROOT)} has {lines} lines (> 500)"
    self_lines = len(Path(__file__).read_text(encoding="utf-8").splitlines())
    assert self_lines <= 490, f"{Path(__file__).name} has {self_lines} lines (> 490)"
