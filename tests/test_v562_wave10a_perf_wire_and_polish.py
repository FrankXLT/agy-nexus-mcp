#!/usr/bin/env python3
"""tests/test_v562_wave10a_perf_wire_and_polish.py -- Hermetic Wave 10A regression suite."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import cost_ledger, speed_telemetry, telemetry_scanner, wire_schemas, wire_window  # noqa: E402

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
    get src() { return attrs.src || ""; }, set src(v) { attrs.src = String(v || ""); },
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


def test_wave10a_demo_loader_swr_and_app_load_stats() -> None:
    """Wave 10A: on-demand demo loader paths/retry, slimBundleForWarmCache, writeWarmStats budget & loadStats await."""
    res = _run_node(r"""
loadV9("v9_auth_boot.js");
loadV9("v9_demo_loader.js");

const p1 = V9.ensureDemoSnapshotLoaded();
const s1 = document.head.querySelector('script[data-v9-demo-loader="1"]');
assert.ok(s1 && s1.async === true && s1.getAttribute("fetchpriority") === "low");
assert.ok(s1.src.startsWith("/web/demo_snapshot.js?v="), s1.src);
s1.dispatchEvent({ type: "error" });
let errMsg = "";
try { await p1; } catch (e) { errMsg = e.message; }
assert.ok(errMsg.includes("failed"), errMsg);
assert.strictEqual(document.head.querySelector('script[data-v9-demo-loader="1"]'), null);

const p2 = V9.ensureDemoSnapshotLoaded();
const s2 = document.head.querySelector('script[data-v9-demo-loader="1"]');
assert.ok(s2 && s2 !== s1);
window.DEMO_SNAPSHOT = { bundles: { month_to_date: { kpis: {} } } };
s2.dispatchEvent({ type: "load" });
assert.strictEqual(await p2, true);
assert.strictEqual(s2.getAttribute("data-v9-demo-status"), "loaded");

const beforeCnt = document.head.children.length;
assert.strictEqual(await V9.ensureDemoSnapshotLoaded(), true);
assert.strictEqual(document.head.children.length, beforeCnt);

delete window.DEMO_SNAPSHOT;
window.location.pathname = "/repo/demo/";
window.location.hostname = "example.github.io";
window.AGY_STATIC_SHOWCASE = true;
loadV9("v9_demo_loader.js");
const p3 = V9.ensureDemoSnapshotLoaded();
const scripts = document.head.querySelectorAll('script[data-v9-demo-loader="1"]');
const s3 = scripts[scripts.length - 1];
assert.ok(s3.src.startsWith("../demo_snapshot.js?v="), s3.src);
window.DEMO_SNAPSHOT = { bundles: { ok: 1 } };
s3.dispatchEvent({ type: "load" });
assert.strictEqual(await p3, true);

const liveBundle = {
  ascii: "BIG_ASCII", difficulty_workload: { heavy: [1, 2, 3] }, kpis: { window_steps: 42 },
  speed_first_pass: { total_runs: 10, has_cost_data: true, scatter_runs: [[1, 2, 3]], runs: [{ r: "a" }], model_runs: [{ m: "x" }], project_runs: [{ p: "p1" }], session_runs: [{ cid: "c1" }], effort_medians: { models: [{ k: 1 }] } },
  wire_telemetry: { total_recorded_calls: 90, window_calls: [{ kb: 1 }], recent_calls: [{ kb: 1 }], calls: [{ kb: 1 }], points: [[1, 2]] },
  project_hierarchy: { top_projects: [{ project_id: "p1", sessions: [{ conversation_id: "s1" }], files: ["a.py"], commits: ["c1"] }], idle_projects: [{ project_id: "p2", sessions: [{ conversation_id: "s2" }] }] },
  model_series: { dates: ["2026-12-01"], keys: ["hydrogen"], layers: { hydrogen: [5] } },
};
const slim = V9AuthBoot.slimBundleForWarmCache(liveBundle);
assert.strictEqual(slim._slim_warm, true);
assert.strictEqual("ascii" in slim, false);
assert.strictEqual("difficulty_workload" in slim, false);
assert.deepStrictEqual(slim.speed_first_pass.scatter_runs, []);
assert.deepStrictEqual(slim.wire_telemetry.window_calls, []);
assert.deepStrictEqual(slim.wire_telemetry.recent_calls, []);
assert.deepStrictEqual(slim.wire_telemetry.calls, []);
assert.deepStrictEqual(slim.wire_telemetry.points, []);
assert.deepStrictEqual(slim.project_hierarchy.top_projects[0].sessions, []);
assert.deepStrictEqual(slim.project_hierarchy.idle_projects[0].sessions, []);
assert.strictEqual(liveBundle._slim_warm, undefined);
assert.strictEqual(liveBundle.ascii, "BIG_ASCII");
assert.strictEqual(liveBundle.speed_first_pass.scatter_runs.length, 1);
assert.strictEqual(liveBundle.wire_telemetry.window_calls.length, 1);
assert.strictEqual(liveBundle.project_hierarchy.top_projects[0].sessions.length, 1);

const k1 = V9AuthBoot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0 });
liveBundle.model_series.layers.hydrogen = Array.from({ length: 80000 }, () => 123456);
assert.strictEqual(V9AuthBoot.writeWarmStats(k1, liveBundle), true);
const stored1 = sessionStorage.getItem(k1);
assert.ok(stored1 && stored1.length < 480000, "trimmed secondary series to stay < 480KB");
const readBack = V9AuthBoot.readWarmStats(k1);
assert.strictEqual(readBack._slim_warm, true);
assert.strictEqual(readBack.model_series, undefined);

const huge = { kpis: { pad: "x".repeat(490000) } };
const k2 = V9AuthBoot.buildStatsKey({ timeframe: "year", horizon_mode: "rolling", offset: 0 });
assert.strictEqual(V9AuthBoot.writeWarmStats(k2, huge), false);
assert.strictEqual(sessionStorage.getItem(k2), null);

const events = [];
delete window.DEMO_SNAPSHOT;
window.V9 = window.AgyV9 = {
  state: { demoMode: false, timeframe: "month", mode: "to_date", offset: 0, metric: "steps", resolution: "1d", cockpitView: "analytics", surfaceView: "analytics", openProjects: new Set(), showAllSessionsForProject: new Set(), projectCapturesLoaded: new Set(), projectCapturesPending: new Set() },
  urlParams: new URLSearchParams(), applyTheme() {}, applyDensity() {}, bindDialogLightDismiss() {}, syncUrlState() {}, getBasePath: () => "",
  ensureDemoSnapshotLoaded: () => new Promise((resolve) => {
    events.push("loader_start");
    setTimeout(() => { events.push("loader_done"); window.DEMO_SNAPSHOT = { bundles: { m: 1 } }; resolve(true); }, 5);
  }),
  DemoAdapter: { isPresetAvailable: () => true, getDemoStatsBundle: () => { events.push("get_bundle"); return { period: { timeframe: "month", horizon_mode: "to_date", offset: 0 }, kpis: {} }; } },
  Analytics: { renderAnalytics() {} }, Heatmap: { renderHeatmap() {} }, Charts: { renderAllCharts() {}, syncChartsOnLayout() {} },
};
loadV9("v9_app.js");
window.V9.state.demoMode = true;
assert.strictEqual(await window.V9.loadStats(), true);
assert.deepStrictEqual(events, ["loader_start", "loader_done", "get_bundle"]);
console.log(JSON.stringify({ ok: true }));
""")
    assert res["ok"] is True


def test_wave10a_wire_window_full_span_sampling_and_scoping(tmp_path: Path, monkeypatch: Any) -> None:
    """Wave 10A: full-span wire ledger streaming (>500 lines), TZ filtering, handshakes, over-cap preservation, scoping."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AGY_DATA_DIR", str(tmp_path / ".gemini" / "antigravity"))
    monkeypatch.setattr(telemetry_scanner, "WIRE_TELEMETRY_RING", [])
    wire_schemas.clear_wire_schema_cache()
    ny_tz = ZoneInfo("America/New_York")
    monkeypatch.setattr(telemetry_scanner, "DISPLAY_TZ", ny_tz)

    ledger = tmp_path / "mcp_telemetry_ledger.jsonl"
    lines: list[str] = []
    for idx in range(620):
        day = (idx % 10) + 1
        is_over = idx in (5, 77, 140, 222, 310, 415, 505, 610)
        n_bytes = 24576 if is_over else 2048
        lines.append(json.dumps({
            "ts": f"2026-12-{day:02d}T15:{idx % 60:02d}:00+00:00", "rpc": "tools/call",
            "tool": "mcp_serena_find_symbol" if (idx % 3 == 0 or (is_over and idx % 2 == 1)) else "polyglot_outline",
            "product": "Antigravity IDE" if idx % 2 == 0 else "Gemini Web / Cloud",
            "bytes": n_bytes, "kb": round(n_bytes / 1024.0, 2), "est_tokens": n_bytes // 4,
            "under_20kb_budget": not is_over, "duration_ms": 12.0 + (idx % 50),
            "project_id": "proj-alpha" if idx % 4 == 0 else "proj-beta",
            "conv_id": "cid-1" if idx % 5 == 0 else "cid-2",
            "workspace_path": "/ws/alpha" if idx % 6 == 0 else "/ws/beta",
        }))
    lines.extend([
        json.dumps({"ts": "2026-12-11T03:30:00Z", "rpc": "tools/call", "tool": "polyglot_search", "bytes": 4096, "kb": 4.0, "est_tokens": 1024, "under_20kb_budget": True, "duration_ms": 15.0, "project_id": "proj-alpha"}),
        json.dumps({"ts": "2026-11-29T12:00:00Z", "rpc": "tools/call", "tool": "polyglot_search", "bytes": 4096, "duration_ms": 10.0}),
        json.dumps({"ts": "2026-12-11T06:00:00Z", "rpc": "tools/call", "tool": "polyglot_search", "bytes": 4096, "duration_ms": 10.0}),
        json.dumps({"ts": "2026-12-05T12:00:00Z", "rpc": "tools/list", "tool": "[rpc:tools/list]", "bytes": 9000, "duration_ms": 2.0}),
        json.dumps({"ts": "2026-12-05T12:01:00Z", "rpc": "initialize", "tool": "initialize", "bytes": 512, "duration_ms": 1.0}),
        "{corrupt json line",
    ])
    ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")

    summary = telemetry_scanner.get_wire_telemetry_summary(
        tmp_path, limit=60, start_date="2026-12-01", end_date="2026-12-10", data_dir_override=tmp_path,
    )
    assert summary["total_recorded_calls"] == 621
    assert summary["plotted_calls_count"] == 60
    assert summary["truncated"] is True
    assert summary["max_kb"] == 24.0
    assert summary["budget_compliance_pct"] == round((613 / 621) * 100.0, 1)
    assert sum(r["calls"] for r in summary["top_subtools"]) == 621
    assert all(r["subtool"] not in ("tools/list", "[rpc:tools/list]", "initialize") for r in summary["top_subtools"])
    assert summary["gemini_over_20kb_calls"] == 4
    assert summary["local_ide_over_20kb_calls"] == 4
    gem_over_kept = [c for c in summary["window_calls"] if c["kb"] > 20.0 and c.get("transport") == "gemini_cap"]
    assert len(gem_over_kept) == 4
    assert len([c for c in summary["window_calls"] if c["kb"] > 20.0 and c.get("transport") == "local_ide"]) < 4

    recs = wire_window.load_merged_wire_records(tmp_path, [], full_ledger=True)
    scoped_pid = wire_window.summarize_wire_window(recs, start_date="2026-12-01", end_date="2026-12-10", project_id="proj-alpha", display_tz=ny_tz)
    assert scoped_pid["total_recorded_calls"] == 156
    scoped_combo = wire_window.summarize_wire_window(
        recs, start_date="2026-12-01", end_date="2026-12-10", project_id="proj-only-none",
        scoped_cids={"cid-1"}, scoped_workspaces={"/ws/alpha"}, display_tz=ny_tz,
    )
    assert scoped_combo["total_recorded_calls"] == 0
    untagged = [{"ts": "2026-12-05T15:00:00+00:00", "rpc": "tools/call", "tool": "t", "bytes": 100, "kb": 0.1, "duration_ms": 5, "session_id": "cid-1"}]
    assert wire_window.summarize_wire_window(untagged, start_date="2026-12-01", end_date="2026-12-10", project_id="proj-only-none", scoped_cids={"cid-1"}, display_tz=ny_tz)["total_recorded_calls"] == 1

    empty = wire_window.summarize_wire_window(recs, start_date="2025-01-01", end_date="2025-01-31", display_tz=ny_tz)
    assert empty["total_recorded_calls"] == 0 and empty["plotted_calls_count"] == 0 and empty["truncated"] is False
    assert empty["avg_kb"] == 0.0 and empty["max_kb"] == 0.0 and empty["total_mcp_tokens"] == 0
    assert empty["budget_compliance_pct"] == 100.0 and empty["by_product"] == {} and empty["top_subtools"] == [] and empty["window_calls"] == []


def test_wave10a_speed_synthetic_turns_badges_and_ledger_votes() -> None:
    """Wave 10A: per-(ds, mk) synthetic turns without rework multiplication, badge parity & role_model_votes."""
    now_ep = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc).timestamp()
    main_cdata = {
        "day_steps": {"2026-12-18": 10},
        "day_models": {"2026-12-18": {"hydrogen": 7, "carbon": 3}},
        "day_model_token_splits": {"2026-12-18": {"hydrogen": [1400, 700, 350], "carbon": [600, 300, 150]}},
        "day_rework": {"2026-12-18": {"edit_ops": 5, "rework_loops": 2, "failed_tool_steps": 1, "gross_edited_lines": 40, "surviving_edited_lines": 32}},
    }
    turns = speed_telemetry._build_synthetic_turns(main_cdata, ["2026-12-18"], main_cdata["day_steps"], now_ep, is_sub=False)
    assert len(turns) == 2
    by_mk = {t["model_key"]: t for t in turns}
    assert by_mk["hydrogen"]["steps"] == 7 and by_mk["carbon"]["steps"] == 3
    assert sum(t["edit_ops"] for t in turns) == 5 and sum(t["rework_loops"] for t in turns) == 2 and sum(t["failed_steps"] for t in turns) == 1

    sub_turns = speed_telemetry._build_synthetic_turns(main_cdata, ["2026-12-18"], main_cdata["day_steps"], now_ep, is_sub=True)
    assert len(sub_turns) == 1 and sub_turns[0]["steps"] == 10

    bundle = {
        "subagent_list": [{"role": "gemini-surgeon", "target_model_key": "helium", "extra_model_count": 0, "actual_model_shares": [{"key": "helium", "steps": 10}, {"key": "hydrogen", "steps": 4}, {"key": "unknown", "steps": 2}]}],
        "speed_first_pass": {"by_role": [{"key": "gemini-surgeon", "target_model_key": "helium", "extra_model_count": 9, "recent_models": [{"model_key": "helium", "runs": 3}, {"model_key": "carbon", "runs": 1}, {"model_key": "neon", "runs": 0}]}]},
    }
    speed_telemetry.reconcile_subagent_model_badges(bundle)
    assert bundle["subagent_list"][0]["extra_model_count"] == 2
    assert bundle["speed_first_pass"]["by_role"][0]["extra_model_count"] == 2

    ledger = {"conversations": {"arch-sub-1": {"is_subagent": True, "agent_name": "gemini-surgeon", "project_id": "p1", "by_date_model": {"2026-12-10": {"helium": {"steps": 12, "tokens": 2000}, "hydrogen": {"steps": 4, "tokens": 800}}, "2026-11-01": {"argon": {"steps": 20, "tokens": 3000}}}}}}
    tot = cost_ledger.collect_archived_ledger_totals(ledger, set(), "2026-12-01", "2026-12-20")
    assert tot["role_model_votes"] == {"gemini-surgeon": {"helium": 12, "hydrogen": 4}}


def test_wave10a_billing_headers_log_domain_clamping_rings_and_subagent_col() -> None:
    """Wave 10A: Billing headers match Wave 3 OpposingCaliper / ui_lock, B tokens, $0.0001 floor, leftPad 64/58, clamped dots, collapsed rings, Model col."""
    ui_lock = json.loads((REPO_ROOT / "tests" / "ui_lock_5_2_1.json").read_text(encoding="utf-8"))
    expected_bp = ui_lock["tables"]["billing_projects"]["exact_headers"]

    res = _run_node(rf"""
loadV9("v9_speed_log.js");
loadV9("v9_subagent_shared.js");
loadV9("v9_opposing_caliper.js");
loadV9("v9_billing_pool_chart.js");
loadV9("v9_billing_client.js");
loadV9("v9_billing_scatter_plot.js");
loadV9("v9_speed_plot.js");
loadV9("v9_billing_scatter.js");

assert.strictEqual(V9.SpeedLog.fmtTokCompact(22172000000), "22.17B");
assert.strictEqual(V9.SpeedLog.fmtTokCompact(9660000000), "9.66B");
assert.strictEqual(V9.SpeedLog.fmtTokCompact(1480000000), "1.48B");
assert.strictEqual(V9.SpeedLog.fmtTokCompact(999499999), "999M");
assert.strictEqual(V9.SpeedLog.fmtUsdTick(5e-7), "<$0.0001");
const usdDom = V9.SpeedLog.computeUsdLogDomain([1e-7, 1e-5]);
assert.ok(usdDom.logLo >= -4 && usdDom.ticks[0] >= 0.0001 && usdDom.lo >= 0.0001 - 1e-12);

assert.strictEqual(V9.SubagentShared.formatAvgSteps(null), "\u2014");
assert.strictEqual(V9.SubagentShared.formatAvgSteps(5), "5");
assert.strictEqual(V9.SubagentShared.formatAvgSteps(5.24), "5.2");
assert.strictEqual(V9.SubagentShared.formatAvgSteps(125.6, (n) => `~${{Math.round(n)}}`), "~126");
assert.strictEqual(V9.SubagentShared.formatRoleCountText(3, 2, false), "3 roles \u00b7 +2 other");
assert.strictEqual(V9.SubagentShared.formatRoleCountText(1, 4, false), "1 role \u00b7 +4 other");
assert.strictEqual(V9.SubagentShared.formatRoleCountText(3, 2, true), "5 roles");
assert.strictEqual(V9.SubagentShared.formatRoleCountText(1, 0, false), "1 role");

seed("div", "v9BillingKpiGrid"); seed("div", "v9ClientBillingHost");
V9.BillingClient.render({{
  period: {{ timeframe: "month", horizon_mode: "to_date", live: true }}, kpis: {{ window_tokens: 5000000 }},
  home_billing: {{
    summary: {{ market_value_usd: 120, api_retail_value_usd: 100, direct_api_usd: 20, plan_usd: 199.99, credits_usd: 0 }},
    daily_cost_by_model: {{ dates: ["2026-12-01"], series: [{{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", data: [10] }}] }},
    model_rate_card: [{{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", actual_calls: 50, est_tokens: 1000000, input_usd_per_1m: 0.5, cached_usd_per_1m: 0.1, output_usd_per_1m: 2.0, ide_retail_usd: 10, direct_api_usd: 2, market_value_usd: 12 }}],
    project_cost_rows: [{{ project_id: "p1", project_name: "Alpha", tokens: 1000000, direct_api_usd: 2, api_retail_value_usd: 10, market_value_usd: 12, cost_share_pct: 100 }}],
  }},
}});
const normThs = (tbl) => Array.from(tbl.querySelectorAll("thead th")).map((th) => th.textContent.replace(/\s+/g, " ").trim().toLowerCase());
const dcmThs = normThs(document.querySelector('table[data-v9-table="daily_cost_models"]'));
assert.strictEqual(dcmThs.length, 9);
assert.ok(dcmThs[1].startsWith("tok / step"));
assert.deepStrictEqual([dcmThs[0], ...dcmThs.slice(2)], ["model", "tokens", "steps", "input", "output", "market rate", "direct api $", "market value"]);
assert.deepStrictEqual(normThs(document.querySelector('table[data-v9-table="billing_projects"]')), {json.dumps(expected_bp)});

const scatterData = {{
  has_cost_data: true,
  by_role: [
    {{ key: "gemini-surgeon", label: "Gemini Surgeon", runs: 4, runs_5h: 2, runs_7d: 2, median_tokens: 20000, tokens_per_run: 20000, median_cost_usd: 0.05, cost_usd: 0.2, avg_cost_usd: 0.05, clean_pct: 95, cache_pct: 80, sps: 1.5, dominant_model_key: "helium", dominant_model_label: "Gemini Helium", extra_model_count: 1 }},
    {{ key: "custom-unreg-role", label: "Custom Unreg Role", is_registered: false, runs: 2, runs_5h: 1, runs_7d: 1, median_tokens: 12000, tokens_per_run: 12000, median_cost_usd: 0.02, cost_usd: 0.04, avg_cost_usd: 0.02, clean_pct: 90, cache_pct: 70, sps: 2.0, dominant_model_key: "hydrogen", dominant_model_label: "Gemini 4 Hydrogen" }},
  ],
  runs: [
    {{ id: "r1", r: "gemini-surgeon", m: "helium", b: "5h", tk: 15000, cu: 5e-7, cs: 0.01, ch: 80, st: 4, sps: 1.5, clean: 100 }},
    {{ id: "r2", r: "gemini-surgeon", m: "helium", b: "7d", tk: 30000, cu: 0.05, cs: 0.02, ch: 85, st: 6, sps: 1.2, clean: 95 }},
  ],
}};
const plotHost = seed("div", "billPlotHost"); plotHost.clientWidth = 800;
V9.BillingScatterPlot.renderPlot(plotHost, {{ data: scatterData, view: "subagents", preset: "cost_tokens", otherRolesExpanded: false }});
assert.strictEqual(plotHost.querySelector(".v9-speed-axis-line").getAttribute("x1"), "64");
assert.strictEqual(plotHost.querySelectorAll('.v9-speed-dot[data-clamped="low"]').length, 1);
assert.strictEqual(plotHost.querySelectorAll(".v9-speed-ring").length, 1);
plotHost.clientWidth = 400;
V9.BillingScatterPlot.renderPlot(plotHost, {{ data: scatterData, view: "subagents", preset: "cost_tokens", otherRolesExpanded: true }});
assert.strictEqual(plotHost.querySelector(".v9-speed-axis-line").getAttribute("x1"), "58");
assert.strictEqual(plotHost.querySelectorAll(".v9-speed-ring").length, 2);

const speedHost = seed("div", "speedPlotHost"); speedHost.clientWidth = 800;
V9.SpeedPlot.renderPlot(speedHost, {{ data: scatterData, view: "subagents", xKey: "tokens", yKey: "clean", otherRolesExpanded: false }});
assert.strictEqual(speedHost.querySelectorAll(".v9-speed-ring").length, 1);
V9.SpeedPlot.renderPlot(speedHost, {{ data: scatterData, view: "subagents", xKey: "tokens", yKey: "clean", otherRolesExpanded: true }});
assert.strictEqual(speedHost.querySelectorAll(".v9-speed-ring").length, 2);

const billCard = seed("article", "v9BillingScatterCard");
V9.BillingScatter.render({{ billing_scatter: scatterData, period: {{ timeframe: "month", horizon_mode: "to_date", live: true }} }});
billCard.querySelector('[data-bill-scatter-view="subagents"]').click();
const subCols = Array.from(billCard.querySelectorAll("thead th")).map((th) => th.getAttribute("data-col"));
assert.strictEqual(subCols[0], "role"); assert.strictEqual(subCols[1], "model");
assert.ok(billCard.querySelector('tbody td[data-col="model"]')?.textContent.includes("+1"));
console.log(JSON.stringify({{ ok: true }}));
""")
    assert res["ok"] is True


def test_wave10a_wire_scatter_option_and_demo_span_scaling() -> None:
    """Wave 10A: v9_charts buildWireScatterOption (0 / <600 / 10k + overCap) and v9_demo_recent span scaling."""
    res = _run_node(r"""
window.echarts = { init: () => ({ isDisposed: () => false, getDom: () => document.getElementById("v9WireScatterWrap"), getWidth: () => 920, getHeight: () => 340, resize() {}, setOption() {}, dispose() {} }) };
loadV9("v9_charts.js"); loadV9("v9_demo_recent.js");
const wrap = seed("div", "v9WireScatterWrap"); wrap.clientWidth = 920; wrap.clientHeight = 340;
seed("div", "v9ModelChart").clientWidth = 920;

const r0 = AgyV9.Charts.renderWireChart({ wire_telemetry: { window_calls: [] } });
assert.strictEqual(r0.warmupCount, 0); assert.strictEqual(r0.opt, null);

const smallCalls = Array.from({ length: 24 }, (_, i) => ({ duration_ms: 10 + i, kb: 2.5, product: i % 2 === 0 ? "Antigravity IDE" : "Gemini Web / Cloud", tool: "polyglot_outline", under_20kb_budget: true }));
const rSmall = AgyV9.Charts.renderWireChart({ wire_telemetry: { window_calls: smallCalls } });
assert.strictEqual(rSmall.warmupCount, 24); assert.strictEqual(rSmall.opt.series[0].large, false);

const largeCalls = Array.from({ length: 10000 }, (_, i) => ({ duration_ms: 5 + (i % 200), kb: i % 500 === 0 ? 24.5 : 3.2, product: (i % 500 === 0 || i % 2 === 1) ? "Gemini Web / Cloud" : "Antigravity IDE", tool: "mcp_serena_find_symbol", under_20kb_budget: i % 500 !== 0 }));
const rBig = AgyV9.Charts.renderWireChart({ wire_telemetry: { window_calls: largeCalls } });
assert.strictEqual(rBig.warmupCount, 10000);
assert.strictEqual(rBig.opt.series[0].large, true); assert.strictEqual(rBig.opt.series[1].large, true);
assert.strictEqual(rBig.opt.series.length, 3); assert.strictEqual(rBig.opt.series[2].data.length, 20); assert.strictEqual(rBig.opt.series[2].z, 4);

const ideHeavyCalls = Array.from({ length: 700 }, (_, i) => ({ duration_ms: 12 + (i % 40), kb: i % 20 === 0 ? 45 : 3.2, product: (i % 20 === 0 || i % 2 === 0) ? "Antigravity IDE" : "Gemini Web / Cloud", tool: "mcp_serena_find_symbol", under_20kb_budget: i % 20 !== 0 }));
const rIdeHeavy = AgyV9.Charts.renderWireChart({ wire_telemetry: { window_calls: ideHeavyCalls } });
assert.strictEqual(rIdeHeavy.opt.series.length, 2);

[[7, 48], [21, 160], [75, 420], [180, 900]].forEach(([days, exp]) => {
  const b = V9DemoRecent.decorate({ period: { timeframe: "month", total_days: days } });
  assert.strictEqual(b.wire_telemetry.window_calls.length, exp);
  assert.strictEqual(b.wire_telemetry.total_recorded_calls, exp);
});
console.log(JSON.stringify({ ok: true }));
""")
    assert res["ok"] is True


def test_wave10a_line_budget_guard() -> None:
    """Wave 10A: every source/web/script module (excluding demo_snapshot.js and dist/*) stays <= 500 lines."""
    globs = ("src/agy_nexus/*.py", "scripts/*.py", "web/*.html", "web/*.js", "web/site/*.html", "web/v9/*.js", "web/v9/*.css", "web/v9/*.html")
    checked = 0
    for pat in globs:
        for path in sorted(REPO_ROOT.glob(pat)):
            if path.name == "demo_snapshot.js":
                continue
            line_count = len(path.read_text(encoding="utf-8").splitlines())
            assert line_count <= 500, f"{path.relative_to(REPO_ROOT)} has {line_count} lines (> 500)"
            checked += 1
    assert checked >= 20
