#!/usr/bin/env python3
"""tests/test_v563_wave2_wire_guard_and_log_kb.py -- Hermetic v5.6.3 Wave 2 regression suite."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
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

from agy_nexus import hygiene, telemetry_scanner, tools_ops, wire_time_buckets, wire_window  # noqa: E402

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, lsStore = {}, ssStore = {};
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
    value: "", hidden: false, disabled: false, isConnected: true, clientWidth: 920, clientHeight: 360, _text: "", _html: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; },
    set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseFrag(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k === "value") node.value = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k in attrs; }, removeAttribute(k) { delete attrs[k]; },
    appendChild(c) { if (!c) return c; c.parentElement = node; node.children.push(c); return c; },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const i = node.children.indexOf(ref); if (i >= 0) node.children.splice(i, 0, c); else node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; },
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
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""),
  querySelectorAll: (s) => walk(docEl).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener() {}, removeEventListener() {},
};
function ResizeObserverMock(cb) { this.cb = cb; } ResizeObserverMock.prototype.observe = function() {}; ResizeObserverMock.prototype.disconnect = function() {};
const mkStorage = (obj) => ({ get length() { return Object.keys(obj).length; }, key: (i) => Object.keys(obj)[i] ?? null, getItem: (k) => (k in obj ? obj[k] : null), setItem: (k, v) => { obj[k] = String(v); }, removeItem: (k) => { delete obj[k]; } });
const ctx = {
  URL, URLSearchParams, Intl, TextEncoder, encodeURIComponent, process, console, setTimeout, clearTimeout,
  requestAnimationFrame: (cb) => { cb(); return 1; }, cancelAnimationFrame: () => {},
  ResizeObserver: ResizeObserverMock, localStorage: mkStorage(lsStore), sessionStorage: mkStorage(ssStore),
  location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  innerWidth: 1440, innerHeight: 900, document, addEventListener() {}, removeEventListener() {},
};
ctx.window = ctx.globalThis = ctx; ctx.V9 = ctx.AgyV9 = {};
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


def _wire_sizes(raw: str) -> tuple[int, int]:
    return len(raw.encode("utf-8")), len(json.dumps(raw, ensure_ascii=False).encode("utf-8"))


def test_wave2_ops_wire_cap_and_nxl_scrubbing() -> None:
    """_enforce_ops_wire_cap preserves compact core keys, shrinks escape-inflated overflow, and scrubs nxl_ tokens."""
    tok = "nxl_" + "demo_secret_token_9876543210"
    compact_in = {"ok": True, "status": "RUNNING", "action": "status", "job_id": "job-42", "error": ""}
    compact_out = tools_ops._enforce_ops_wire_cap(compact_in)
    raw_b, esc_b = _wire_sizes(compact_out)
    assert raw_b < 18500 and esc_b < 19499
    assert json.loads(compact_out) == compact_in

    inflated_err = ('line="quote"\n' * 1800) + tok
    oversized = {
        "ok": False, "status": "FAILED", "action": "status", "job_id": "bg-api-99", "error": inflated_err,
        "background_api_jobs": [{"job_id": f"j{i}", "summary": "x" * 400, "token": tok} for i in range(40)],
        "job_metadata": {"notes": "detail\n" * 600, "lease": tok},
        "models": [{"name": f"m{i}", "desc": "y" * 300} for i in range(30)],
    }
    shrunk_out = tools_ops._enforce_ops_wire_cap(oversized)
    s_raw, s_esc = _wire_sizes(shrunk_out)
    assert s_raw < 18500 and s_esc <= 19499 and hygiene.within_wire_budget(shrunk_out, 18500, 19499)
    parsed = json.loads(shrunk_out)
    assert parsed["wire_compacted"] is True
    for k in ("ok", "status", "action", "job_id", "error"):
        assert k in parsed
    assert parsed["ok"] is False and parsed["status"] == "FAILED" and parsed["job_id"] == "bg-api-99"
    assert tok not in shrunk_out and "nxl_" not in shrunk_out

    for raw_sample in (
        json.dumps({"ok": True, "note": f"Bearer {tok}"}),
        {"ok": False, "error": f"Token leak {tok}"},
        json.dumps({"ok": False, "status": "UNSUPPORTED_ACTION", "error": f"Unsupported action '{tok}'."}),
    ):
        cleaned = tools_ops._enforce_ops_wire_cap(raw_sample)
        assert tok not in cleaned and "nxl_" not in cleaned
        assert hygiene.REDACTED_LEASE_TOKEN in cleaned
        assert hygiene.within_wire_budget(cleaned, 18500, 19499)


def test_wave2_ops_branches_wire_budget_and_zero_token_leak(tmp_path: Path, monkeypatch: Any) -> None:
    """NOT_FOUND, UNSUPPORTED_ACTION, missing session, and stop branches fit <19.5 KB and never leak nxl_ tokens."""
    bg_dir, brain_dir, pres_dir = (tmp_path / n for n in ("bg", "brain", "presence"))
    for d in (bg_dir, brain_dir, pres_dir):
        d.mkdir(parents=True, exist_ok=True)
    tok, lease = "nxl_" + "branch_lease_token_0123456789", {"project_id": "proj-alpha", "session_id": "conv-1", "scope": "read_handoff"}
    for attr, val in (
        ("_eff_bg", lambda: bg_dir), ("AGY_DB_FILE", tmp_path / "missing.db"),
        ("AGY_BRAIN_DIR", brain_dir), ("AGY_PRESENCE_DIR", pres_dir),
        ("resolve_conv_project_and_workspace", lambda sid, ws: ("proj-alpha", str(tmp_path), "main")),
        ("extract_pending_approval", lambda p: None),
    ):
        monkeypatch.setattr(tools_ops, attr, val)

    nf_out = tools_ops._resolve_bg_api_status("bg-api-missing99", bg_dir, lease)
    assert nf_out is not None and json.loads(nf_out)["status"] == "NOT_FOUND"
    assert "nxl_" not in nf_out and hygiene.within_wire_budget(nf_out, 18500, 19499)

    unsup_out = tools_ops._handle_job_status_or_tail(f"bad {tok}", "bg-api-1", 20, "last_7d", lease=lease)
    assert json.loads(unsup_out)["status"] == "UNSUPPORTED_ACTION"
    assert tok not in unsup_out and "nxl_" not in unsup_out and hygiene.REDACTED_LEASE_TOKEN in unsup_out
    assert hygiene.within_wire_budget(unsup_out, 18500, 19499)

    monkeypatch.setattr(tools_ops, "resolve_job_for_lease", lambda jid, l, bd: (None, "", None, {}, ""))
    miss_out = tools_ops._handle_job_status_or_tail("status", "", 20, "last_7d", lease=lease)
    miss_obj = json.loads(miss_out)
    assert miss_obj["ok"] is False and "No leased session" in miss_obj["error"]
    assert "nxl_" not in miss_out and hygiene.within_wire_budget(miss_out, 18500, 19499)

    job_file = bg_dir / "job-1.json"
    job_file.write_text(json.dumps({"job_id": "job-1", "token": tok}), encoding="utf-8")
    monkeypatch.setattr(tools_ops, "resolve_job_for_lease", lambda jid, l, bd: (None, "conv-1", job_file, {"job_id": "job-1", "token": tok}, "job-1"))
    stop_out = tools_ops._handle_job_status_or_tail("stop", "job-1", 20, "last_7d", lease=lease)
    stop_obj = json.loads(stop_out)
    assert stop_obj["ok"] is True and stop_obj["action"] == "stop" and "stopped_at" in json.loads(job_file.read_text(encoding="utf-8"))
    assert "nxl_" not in stop_out and hygiene.within_wire_budget(stop_out, 18500, 19499)


def test_wave2_backend_server_horizons() -> None:
    """Exact 100%-window span/last_7d/last_5h server_horizons with numeric keys and empty-window defaults."""
    assert wire_time_buckets.empty_wire_time_payload()["time_buckets"]["server_horizons"] == {}
    assert wire_window.summarize_wire_window([])["time_buckets"]["server_horizons"] == {}

    anchor = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
    iso = lambda dt: dt.isoformat().replace("+00:00", "Z")
    recs = [
        {"ts": iso(anchor - timedelta(hours=1)), "tool": "mcp_srv-alpha_op", "product": "Gemini Web / Cloud", "kb": 18.0, "duration_ms": 110.0},
        {"ts": iso(anchor - timedelta(hours=2)), "tool": "mcp_srv-alpha_op", "product": "Gemini Web / Cloud", "kb": 14.0, "duration_ms": 90.0},
        {"ts": iso(anchor - timedelta(days=2)), "tool": "mcp_srv-alpha_op", "product": "Gemini Web / Cloud", "kb": 10.0, "duration_ms": 50.0},
        {"ts": iso(anchor - timedelta(days=10)), "tool": "mcp_srv-alpha_op", "product": "Gemini Web / Cloud", "kb": 6.0, "duration_ms": 30.0},
        {"ts": iso(anchor - timedelta(days=12)), "tool": "mcp_srv-beta_op", "product": "Antigravity IDE", "kb": 4.0, "duration_ms": 20.0},
        {"ts": iso(anchor - timedelta(days=3)), "tool": "mcp_srv-gamma_op", "product": "Antigravity IDE", "kb": 7.0, "duration_ms": 40.0},
        {"ts": iso(anchor - timedelta(days=11)), "tool": "mcp_srv-gamma_op", "product": "Antigravity IDE", "kb": 3.0, "duration_ms": 10.0},
    ]
    summary = wire_window.summarize_wire_window(
        recs, start_date="2026-12-01", end_date="2026-12-20", limit=3,
        build_top_subtools_fn=telemetry_scanner._build_top_subtools,
        effective_product_fn=telemetry_scanner._effective_record_product,
    )
    assert list(summary["by_server"].keys()) == ["srv-alpha", "srv-gamma", "srv-beta"]
    sh = summary["time_buckets"]["server_horizons"]
    assert list(sh.keys()) == ["0", "1", "2"] and not any("srv-" in k for k in sh)
    assert sh["0"]["span"] == {"calls": 4, "p50_ms": 70.0, "p50_kb": 12.0}
    assert sh["0"]["last_7d"] == {"calls": 3, "p50_ms": 90.0, "p50_kb": 14.0}
    assert sh["0"]["last_5h"] == {"calls": 2, "p50_ms": 100.0, "p50_kb": 16.0}
    assert sh["1"]["span"] == {"calls": 2, "p50_ms": 25.0, "p50_kb": 5.0}
    assert sh["1"]["last_7d"] == {"calls": 1, "p50_ms": 40.0, "p50_kb": 7.0}
    assert sh["1"]["last_5h"] == {"calls": 0, "p50_ms": None, "p50_kb": None}
    assert sh["2"]["span"] == {"calls": 1, "p50_ms": 20.0, "p50_kb": 4.0}
    assert sh["2"]["last_7d"] == {"calls": 0, "p50_ms": None, "p50_kb": None}
    assert sh["2"]["last_5h"] == {"calls": 0, "p50_ms": None, "p50_kb": None}


def test_wave2_frontend_log_kb_and_toolbar() -> None:
    """Log-KB axis ticks/clamp, exact un-clamped tooltips, and Wave 2 bridge toolbar buttons."""
    res = _run_node(r"""
loadV9("v9_caliper_bars.js"); loadV9("v9_wire_time.js"); loadV9("v9_wire_card.js");
const wt = V9.WireTime, wc = V9.WireCard, anc = Date.parse("2026-12-20T12:00:00Z");
const ax300 = wt.buildLogKbAxis(250), ticks300 = ax300.axisTick.customValues, clamped05 = wt.clampLogKb(0.05);
const calls = [
  { ts: anc - 600e3, tool: "mcp_agy-nexus_ping_tiny", server: "agy-nexus", product: "Gemini Mobile", kb: 0.05, duration_ms: 15, under_20kb_budget: true },
  { ts: anc - 900e3, tool: "praxis_tiny", server: "agy-praxis", product: "Antigravity IDE", kb: 0.12, duration_ms: 25, under_20kb_budget: true },
  { ts: anc - 1200e3, tool: "praxis_zero", server: "agy-praxis", product: "Antigravity IDE", kb: 0.0, duration_ms: 12, under_20kb_budget: true },
];
const scOpt = wc.buildWireScatterOption({ wire_telemetry: { window_anchor_ts: anc / 1000, window_calls: calls } }).opt;
const allPts = scOpt.series.filter((s) => s.type === "scatter").flatMap((s) => s.data || []);
const tipFor = (kbVal) => { const pt = allPts.find((p) => Math.abs(p.rawKb - kbVal) < 1e-6); return { y: pt.value[1], tip: scOpt.tooltip.formatter({ data: pt }) }; };
const kbEnvOpt = wt.buildTimeSeriesOption({ anchor_ts: anc, window_calls: calls }, { timePreset: "kb_env", timeRes: "1h" }).opt;
const envPt05 = kbEnvOpt.series.filter((s) => s.type === "scatter").flatMap((s) => s.data || []).find((p) => Math.abs(p.rawVal - 0.05) < 1e-6);
const envTip05 = kbEnvOpt.tooltip.formatter({ seriesName: "Gemini \u226420 KB", value: envPt05.value, data: envPt05 });
const servers = [{ name: "agy-praxis", calls: 120, kb: 410 }, { name: "agy-nexus", calls: 80, kb: 2048 }];
const tb0 = wt.buildBridgeToolbarHtml({ viewMode: "scatter", servers, selectedKeys: [], showCalls: true, showTrails: true });
const tb2 = wt.buildBridgeToolbarHtml({ viewMode: "scatter", servers, selectedKeys: ["k1", "k2"], showCalls: true, showTrails: true });
const box = document.createElement("div"); box.innerHTML = tb0;
const btns = Array.from(box.querySelectorAll("button")).map((b) => ({ text: b.textContent, title: b.getAttribute("title"), srv: b.getAttribute("data-wire-server") }));
console.log(JSON.stringify({ ax: { type: ax300.type, logBase: ax300.logBase, min: ax300.min, name: ax300.name }, ticks300, clamped05, t05: tipFor(0.05), t12: tipFor(0.12), t00: tipFor(0.0), envTip05, tb0, tb2, btns }));
""")
    assert res["ax"] == {"type": "log", "logBase": 10, "min": 0.1, "name": "KB (log)"}
    assert 300 in res["ticks300"] and 200 not in res["ticks300"] and res["clamped05"] == 0.1
    assert res["t05"]["y"] == 0.1 and "0.05 KB" in res["t05"]["tip"]
    assert res["t12"]["y"] == 0.12 and "0.12 KB" in res["t12"]["tip"]
    assert res["t00"]["y"] == 0.1 and "0.00 KB" in res["t00"]["tip"]
    assert "0.05 KB" in res["envTip05"]
    assert [b["text"] for b in res["btns"]] == ["All", "agy-nexus", "agy-praxis", "Calls", "Off", "Trajectories", "Off"]
    nex_btn = next(b for b in res["btns"] if b["srv"] == "agy-nexus")
    assert nex_btn["text"] == "agy-nexus" and "80 calls" in nex_btn["title"] and "2.0 MB" in nex_btn["title"]
    for forbidden in ("Auto-Zoom", "Full Scale", "Gemini Cap", "Local IDE"):
        assert forbidden not in res["tb0"]
    assert "Clear (" not in res["tb0"] and "Clear (2)" in res["tb2"]


def test_wave2_frontend_option_a_trajectories_and_show_calls() -> None:
    """Option A server trails at rest, server filter single trail, 1-to-1 multi-select colors, and showCalls=false."""
    res = _run_node(r"""
const setCalls = [];
window.echarts = { init: () => ({ _disposed: false, getDom: () => document.getElementById("v9WireScatterWrap"), isDisposed() { return this._disposed; }, getWidth: () => 920, getHeight: () => 360, resize() {}, setOption(opt) { setCalls.push(opt); }, dispose() { this._disposed = true; } }) };
const card = seed("section", "v9WireCard", document.body);
seed("h3", "v9WireTitle", card); seed("div", "v9WireSub", card); seed("div", "v9WireScatterWrap", card); seed("div", "v9WireClientHost", card);
const drw = seed("details", "v9WireCallsDrawer", card); seed("summary", "", drw); seed("div", "v9WireCallsHost", drw);
loadV9("v9_caliper_bars.js"); loadV9("v9_wire_time.js"); loadV9("v9_wire_card.js");
const anc = Date.parse("2026-12-20T12:00:00Z"), mkCall = (ageH, srv, sub, prod, kb, ms) => ({ ts: anc - ageH * 3600e3, tool: srv === "agy-nexus" ? `mcp_agy-nexus_${sub}` : sub, server: srv, product: prod, kb, duration_ms: ms, under_20kb_budget: kb <= 20 });
const calls = [
  mkCall(1, "agy-nexus", "send_handoff_and_resume", "Gemini Web / Cloud", 16, 120),
  mkCall(48, "agy-nexus", "send_handoff_and_resume", "Gemini Web / Cloud", 10, 60),
  mkCall(240, "agy-nexus", "manage_background_run", "Gemini Web / Cloud", 6, 30),
  mkCall(2, "agy-praxis", "polyglot_outline", "Antigravity IDE", 12, 80),
  mkCall(72, "agy-praxis", "polyglot_outline", "Antigravity IDE", 7, 45),
  mkCall(260, "agy-praxis", "praxis_search", "Antigravity IDE", 4, 20),
];
const bundle = {
  wire_telemetry: {
    window_anchor_ts: anc / 1000, total_recorded_calls: 6, plotted_calls_count: 6,
    by_server: { "agy-nexus": { calls: 3, kb: 32, transport: "gemini_cap" }, "agy-praxis": { calls: 3, kb: 23, transport: "local_ide" } },
    top_subtools: [
      { server: "agy-nexus", subtool: "send_handoff_and_resume", calls: 2, share_pct: 33.3, p50_ms: 90, p95_ms: 120, p50_kb: 13, p95_kb: 16, gemini_calls: 2, local_ide_calls: 0, gemini_over_20kb_count: 0, gemini_under_20kb_pct: 100 },
      { server: "agy-praxis", subtool: "polyglot_outline", calls: 2, share_pct: 33.3, p50_ms: 62.5, p95_ms: 80, p50_kb: 9.5, p95_kb: 12, gemini_calls: 0, local_ide_calls: 2, gemini_over_20kb_count: 0, gemini_under_20kb_pct: null },
    ],
    time_buckets: {
      base_res: "1d", available_res: ["1d"], by_res: { "1d": { dates: ["2026-12-20"], ide_calls: [3], gem_ok_calls: [3], gem_over_calls: [0], p50_kb: [8], p95_kb: [16], p50_ms: [50], p95_ms: [120] } },
      server_horizons: {
        "0": { transport: "gemini_cap", span: { calls: 3, p50_ms: 60, p50_kb: 10 }, last_7d: { calls: 2, p50_ms: 90, p50_kb: 13 }, last_5h: { calls: 1, p50_ms: 120, p50_kb: 16 } },
        "1": { transport: "local_ide", span: { calls: 3, p50_ms: 45, p50_kb: 7 }, last_7d: { calls: 2, p50_ms: 62.5, p50_kb: 9.5 }, last_5h: { calls: 1, p50_ms: 80, p50_kb: 12 } },
      },
    },
    window_calls: calls,
  },
};
V9.WireCard.resetState(); V9.WireCard.renderWireSection(bundle);
const restOpt = setCalls[setCalls.length - 1];
const ringsOf = (o) => (o.series.find((s) => s.name === "Median Trajectory")?.data || []).map((d) => ({ key: d.key, isServer: d.isServer, horizon: d.horizonLabel, color: d.itemStyle.borderColor }));
card.querySelector('[data-wire-server="agy-nexus"]').click();
const nexOpt = setCalls[setCalls.length - 1];
card.querySelector('[data-wire-server=""]').click();
card.querySelector('tr[data-wire-key="agy-nexus:send_handoff_and_resume"]').click();
card.querySelector('tr[data-wire-key="agy-praxis:polyglot_outline"]').click();
const multiOpt = setCalls[setCalls.length - 1];
const rowCol = (k) => { const s = card.querySelector(`tr[data-wire-key="${k}"]`)?.getAttribute("style") || ""; const m = /--wire-sel-color:\s*([^;]+)/.exec(s); return m ? m[1].trim() : null; };
const scCol = (nm) => multiOpt.series.find((s) => s.name === nm)?.itemStyle?.color || null;
const ringCol = (k) => multiOpt.series.find((s) => s.name === "Median Trajectory")?.data?.find((d) => d.key === k)?.itemStyle?.borderColor || null;
const nexMatch = [scCol("send_handoff_and_resume"), ringCol("agy-nexus:send_handoff_and_resume"), rowCol("agy-nexus:send_handoff_and_resume")];
const praxisMatch = [scCol("polyglot_outline"), ringCol("agy-praxis:polyglot_outline"), rowCol("agy-praxis:polyglot_outline")];
card.querySelector('[data-wire-clear="1"]').click();
card.querySelector('[data-wire-calls="0"]').click();
const noCallsOpt = setCalls[setCalls.length - 1];
const nonRingDots = noCallsOpt.series.filter((s) => s.type === "scatter" && s.name !== "Median Trajectory").reduce((a, s) => a + (s.data?.length || 0), 0);
const capMark = noCallsOpt.series.find((s) => s.markLine)?.markLine?.data?.[0] || null;
console.log(JSON.stringify({
  restRings: ringsOf(restOpt), nexRings: ringsOf(nexOpt), nexMatch, praxisMatch,
  nonRingDots, hasTrailsNoCalls: noCallsOpt.series.some((s) => s.name === "Median Trajectory" && s.data.length > 0), capMark,
}));
""")
    rest_rings = res["restRings"]
    assert rest_rings and all(r["isServer"] is True for r in rest_rings)
    assert sorted({r["key"] for r in rest_rings}) == ["agy-nexus", "agy-praxis"]
    assert {r["color"] for r in rest_rings} == {"#059669", "#2563EB"}
    assert [r["horizon"] for r in rest_rings if r["key"] == "agy-nexus"] == ["M", "7d", "5h"]
    assert {r["key"] for r in res["nexRings"]} == {"agy-nexus"}
    assert len(set(res["nexMatch"])) == 1 and res["nexMatch"][0] is not None
    assert len(set(res["praxisMatch"])) == 1 and res["praxisMatch"][0] is not None
    assert res["nexMatch"][0] != res["praxisMatch"][0]
    assert res["nonRingDots"] == 0 and res["hasTrailsNoCalls"] is True
    assert res["capMark"]["yAxis"] == 20 and res["capMark"]["label"]["formatter"] == "20 KB Gemini cap"


def test_wave2_files_line_limits_and_hygiene() -> None:
    """All Wave 2 touched files stay <= 500L with 0 CSS !important, 0 emojis, and 0 banned term."""
    emoji_re, banned_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]"), re.compile(r"\b" + "oper" + r"ator\b", re.I)
    targets = [
        SRC_DIR / "agy_nexus" / "tools_ops.py", SRC_DIR / "agy_nexus" / "wire_time_buckets.py",
        V9_DIR / "v9_wire_time.js", V9_DIR / "v9_wire_card.js", V9_DIR / "v9_wire_card.css",
        V9_DIR / "v9_plot_help.js", V9_DIR / "v9_plot_guide_data.js",
        REPO_ROOT / "docs" / "WORKFLOWS.md", REPO_ROOT / "docs" / "workflows" / "wf_03_06_09_studio_and_site.md",
        Path(__file__),
    ]
    for p in targets:
        txt, limit = p.read_text(encoding="utf-8"), (420 if p == Path(__file__) else 500)
        assert len(txt.splitlines()) <= limit, f"{p.name} exceeds {limit}L"
        assert not emoji_re.findall(txt), f"emoji found in {p.name}"
        assert not banned_re.findall(txt), f"banned term found in {p.name}"
        if p.suffix == ".css":
            assert "!important" not in txt, f"!important found in {p.name}"
