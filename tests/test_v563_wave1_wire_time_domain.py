#!/usr/bin/env python3
"""tests/test_v563_wave1_wire_time_domain.py -- Hermetic v5.6.3 Wave 1 wire time-domain test suite."""
from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web" / "v9"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for p in (SRC_DIR, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import export_depersonalized_showcase as showcase_exporter  # noqa: E402
from agy_nexus import telemetry_scanner, wire_time_buckets, wire_window  # noqa: E402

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


def test_wave1_backend_resolutions_empty_and_missing_ts() -> None:
    """resolve_base_res tiers, empty-window zeros, and ep=None timestamp exclusion parity."""
    assert wire_time_buckets.resolve_base_res("2026-12-01", "2026-12-01") == "1h"
    assert wire_time_buckets.resolve_base_res("2026-12-01", "2026-12-08") == "1h"
    assert wire_time_buckets.resolve_base_res("2026-12-01", "2026-12-09") == "6h"
    assert wire_time_buckets.resolve_base_res("2026-01-01", "2026-04-15") == "6h"
    assert wire_time_buckets.resolve_base_res("2026-01-01", "2026-04-16") == "1d"
    assert wire_time_buckets.resolve_base_res("", "bad-date") == "6h"

    empty = wire_window.summarize_wire_window([])
    assert empty["window_anchor_ts"] == 0.0
    assert empty["recency_summary"]["5h"]["calls"] == 0 and empty["recency_summary"]["7d"]["calls"] == 0
    assert empty["time_buckets"] == {"base_res": "6h", "available_res": [], "by_res": {}, "by_server_res": {}, "by_subtool_res": {}, "server_horizons": {}}

    no_ts_only = [{"tool": "praxis_search", "product": "Antigravity IDE", "bytes": 4096, "kb": 4.0, "duration_ms": 12.0}]
    res_nots = wire_window.summarize_wire_window(no_ts_only)
    assert res_nots["total_recorded_calls"] == 1 and len(res_nots["top_subtools"]) == 1
    assert res_nots["window_anchor_ts"] == 0.0 and res_nots["recency_summary"]["5h"]["calls"] == 0
    assert res_nots["time_buckets"]["available_res"] == []

    mixed = [
        {"ts": "2026-12-20T10:00:00Z", "tool": "mcp_agy-nexus_alpha", "product": "Gemini Mobile", "bytes": 8192, "kb": 8.0, "duration_ms": 20.0},
        {"tool": "mcp_agy-nexus_alpha", "product": "Gemini Mobile", "bytes": 8192, "kb": 8.0, "duration_ms": 30.0},
        {"ts": None, "tool": "praxis_search", "product": "Antigravity IDE", "bytes": 4096, "kb": 4.0, "duration_ms": 10.0},
    ]
    res_mix = wire_window.summarize_wire_window(mixed)
    assert res_mix["total_recorded_calls"] == 3 and len(res_mix["top_subtools"]) == 2
    assert res_mix["recency_summary"]["5h"]["calls"] == 1 and res_mix["recency_summary"]["7d"]["calls"] == 1
    base_res = res_mix["time_buckets"]["available_res"][0]
    b_data = res_mix["time_buckets"]["by_res"][base_res]
    assert sum(b_data["ide_calls"]) + sum(b_data["gem_ok_calls"]) + sum(b_data["gem_over_calls"]) == 1


def test_wave1_backend_full_window_10k_privacy_and_recency() -> None:
    """10,500 records fidelity, privacy-safe numeric keys, non-mutating recency enrichment & subtools parity."""
    anchor = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
    recs: list[dict[str, Any]] = []
    for i in range(10500):
        dt = anchor - timedelta(minutes=i % 4320)
        is_gem = (i % 3) != 0
        is_over = is_gem and (i % 5 == 0)
        recs.append({
            "ts": dt.isoformat().replace("+00:00", "Z"),
            "rpc": "tools/call",
            "tool": "mcp_srv-alpha_gem_op" if is_gem else "praxis_outline",
            "product": "Gemini Web / Cloud MCP" if is_gem else "Antigravity IDE (Praxis MCP)",
            "bytes": 24576 if is_over else 6144,
            "kb": 24.0 if is_over else 6.0,
            "under_20kb_budget": not is_over,
            "duration_ms": 15.0 + (i % 40),
        })

    summary = wire_window.summarize_wire_window(
        recs, start_date="2026-12-17", end_date="2026-12-20", limit=10000,
        build_top_subtools_fn=telemetry_scanner._build_top_subtools,
        effective_product_fn=telemetry_scanner._effective_record_product,
    )
    assert summary["total_recorded_calls"] == 10500
    assert len(summary["window_calls"]) == 10000 and summary["plotted_calls_count"] == 10000 and summary["truncated"] is True

    tb = summary["time_buckets"]
    base_res = tb["available_res"][0]
    assert tb["base_res"] == base_res == "1h"
    b = tb["by_res"][base_res]
    assert sum(b["ide_calls"]) + sum(b["gem_ok_calls"]) + sum(b["gem_over_calls"]) == 10500

    for res in tb["available_res"]:
        srv_keys = list(tb["by_server_res"][res].keys())
        sub_keys = list(tb["by_subtool_res"][res].keys())
        assert srv_keys and all(k.isdigit() for k in srv_keys)
        assert sub_keys and all(k.isdigit() for k in sub_keys)
        assert all(len(row) == 16 for rows in list(tb["by_server_res"][res].values()) + list(tb["by_subtool_res"][res].values()) for row in rows)
        assert not any("srv-alpha" in k or "agy-praxis" in k or "gem_op" in k for k in srv_keys + sub_keys)

    parity_recs = recs[:200]
    assert wire_window.build_top_subtools(parity_recs, telemetry_scanner._effective_record_product) == telemetry_scanner._build_top_subtools(parity_recs)

    base_subtools = wire_window.build_top_subtools(parity_recs, telemetry_scanner._effective_record_product)
    snap = json.loads(json.dumps(base_subtools))
    matched = [(wire_window._parse_record_dt(r, timezone.utc)[1], r) for r in parity_recs]
    enriched = wire_time_buckets.enrich_subtools_recency(
        base_subtools, matched, anchor.timestamp(), total_calls=len(parity_recs),
        eff_prod=telemetry_scanner._effective_record_product, classify_transport_fn=wire_window.classify_wire_transport,
        parse_subtool_fn=wire_window._default_parse_subtool_key, rec_kb_fn=wire_window._rec_kb,
        rec_under_20kb_fn=wire_window._rec_under_20kb, percentile_fn=wire_window._percentile,
    )
    assert base_subtools == snap
    by_disp = {r["display_name"]: r for r in enriched}
    ide_row = by_disp["agy-praxis:praxis_outline"]
    gem_row = by_disp["srv-alpha:gem_op"]
    assert "share_pct" in ide_row and ide_row["last_5h"]["gem_under_20kb_pct"] is None and ide_row["last_7d"]["gem_under_20kb_pct"] is None
    assert gem_row["last_5h"]["gem_under_20kb_pct"] is not None and gem_row["last_7d"]["calls"] > 0


def test_wave1_backend_bucket_cap_timezone_and_monday_1w() -> None:
    """Multi-year span caps at <=420 1w buckets; display_tz + Monday-aligned 1w binning."""
    long_recs = [
        {"ts": "2015-01-05T12:00:00Z", "tool": "praxis_search", "product": "Antigravity IDE", "bytes": 1024, "kb": 1.0, "duration_ms": 5.0},
        {"ts": "2026-12-21T12:00:00Z", "tool": "praxis_search", "product": "Antigravity IDE", "bytes": 1024, "kb": 1.0, "duration_ms": 5.0},
    ]
    long_sum = wire_window.summarize_wire_window(long_recs, start_date="2015-01-01", end_date="2026-12-31")
    assert long_sum["time_buckets"]["base_res"] == "1w" and long_sum["time_buckets"]["available_res"] == ["1w"]
    dates_1w = long_sum["time_buckets"]["by_res"]["1w"]["dates"]
    assert len(dates_1w) == wire_time_buckets.MAX_WIRE_BUCKETS == 420
    assert all(datetime.fromisoformat(d).date().weekday() == 0 for d in dates_1w)

    tz_m5 = timezone(timedelta(hours=-5))
    boundary_rec = [{"ts": "2026-12-14T03:00:00Z", "tool": "praxis_search", "product": "Antigravity IDE", "bytes": 2048, "kb": 2.0, "duration_ms": 10.0}]
    res_utc = wire_window.summarize_wire_window(boundary_rec, start_date="2026-01-01", end_date="2026-12-20", display_tz=timezone.utc)
    res_est = wire_window.summarize_wire_window(boundary_rec, start_date="2026-01-01", end_date="2026-12-20", display_tz=tz_m5)
    w_utc = res_utc["time_buckets"]["by_res"]["1w"]
    w_est = res_est["time_buckets"]["by_res"]["1w"]
    empty_i = w_utc["ide_calls"].index(0)
    assert w_utc["p50_ms"][empty_i] is None and w_utc["p95_kb"][empty_i] is None and w_utc["gem_p50_ms"][empty_i] is None
    utc_hit = w_utc["dates"][w_utc["ide_calls"].index(1)]
    est_hit = w_est["dates"][w_est["ide_calls"].index(1)]
    assert utc_hit == "2026-12-14" and est_hit == "2026-12-07"
    assert datetime.fromisoformat(utc_hit).date().weekday() == 0 and datetime.fromisoformat(est_hit).date().weekday() == 0

    ep_ok = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    sub55 = [{"server": "s", "subtool": f"t{i}"} for i in range(55)]
    matched55 = [(1e15, {"tool": "mcp_s_t0", "product": "Gemini Mobile", "kb": 8.0, "duration_ms": 10.0})] + [(ep_ok, {"tool": f"mcp_s_t{i}", "product": "Gemini Mobile", "kb": 8.0, "duration_ms": 10.0}) for i in range(55)]
    cap_kw = dict(start_date="2026-12-20", end_date="2026-12-20", display_tz=timezone.utc, eff_prod=telemetry_scanner._effective_record_product, classify_transport_fn=wire_window.classify_wire_transport, parse_subtool_fn=wire_window._default_parse_subtool_key, rec_kb_fn=wire_window._rec_kb, rec_under_20kb_fn=wire_window._rec_under_20kb, percentile_fn=wire_window._percentile, by_server={"s": {}}, top_subtools=sub55)
    assert wire_time_buckets.compute_wire_time_payload([matched55[0]], **cap_kw)["time_buckets"]["available_res"] == []
    cap_tb = wire_time_buckets.compute_wire_time_payload(matched55, **cap_kw)["time_buckets"]
    assert len(cap_tb["by_subtool_res"][cap_tb["base_res"]]) == wire_time_buckets.MAX_SUBTOOL_BUCKETS == 48
    assert all(len(r) == 16 for rows in cap_tb["by_subtool_res"][cap_tb["base_res"]].values() for r in rows)


def test_wave1_frontend_wire_time_primitives_and_presets() -> None:
    """v9_wire_time.js: recency fade, median clamping, drift trails, and volume/kb_env/ms_env presets."""
    res = _run_node(r"""
loadV9("v9_caliper_bars.js"); loadV9("v9_wire_time.js"); loadV9("v9_wire_card.js");
const wt = V9.WireTime, anc = Date.parse("2026-12-20T12:00:00Z");
const tiers = {
  recent: wt.resolveRecencyTier({ ts: "2026-12-20T10:00:00Z" }, anc),
  week: wt.resolveRecencyTier({ ts: "2026-12-18T12:00:00Z" }, anc),
  older: wt.resolveRecencyTier({ ts: "2026-12-01T12:00:00Z" }, anc),
  missing: wt.resolveRecencyTier({}, anc),
};
const med = wt.computeMedianPoint([{ duration_ms: 0, kb: 4 }, { duration_ms: 0.2, kb: 6 }]);
const callsByKey = new Map([["srv:toolA", [{ ts: "2026-12-01T10:00:00Z", duration_ms: 20, kb: 5 }, { ts: "2026-12-18T10:00:00Z", duration_ms: 60, kb: 12 }, { ts: "2026-12-20T10:00:00Z", duration_ms: 140, kb: 22 }]]]);
const topByKey = new Map([["srv:toolA", { server: "srv<bad>", subtool: "toolA<script>", calls: 3, p50_ms: 60, p50_kb: 12, last_7d: { calls: 2, p50_ms: 100, p50_kb: 17 }, last_5h: { calls: 1, p50_ms: 140, p50_kb: 22 } }]]);
const driftOn = wt.buildDriftTrajectorySeries([{ key: "srv:toolA", server: "srv<bad>", subtool: "toolA<script>" }], callsByKey, topByKey, anc, null, { spanLabel: "M" });
const driftOff = wt.buildDriftTrajectorySeries(["srv:toolA"], callsByKey, topByKey, anc, null, { showTrails: false });
const driftTip = driftOn[1].tooltip.formatter({ data: driftOn[1].data[0] });
const bucketRows = [
  { ts: anc - 7200e3, date: "2026-12-20 10:00", ide_calls: 2, gem_ok_calls: 1, gem_over_calls: 0, p50_kb: 8, p95_kb: 16, p50_ms: 20, p95_ms: 45, gem_p50_kb: 8, gem_p95_kb: 16 },
  { ts: anc - 3600e3, date: "2026-12-20 11:00", ide_calls: 1, gem_ok_calls: 1, gem_over_calls: 1, p50_kb: 10, p95_kb: 24, p50_ms: 25, p95_ms: 80, gem_p50_kb: 12, gem_p95_kb: 24 },
];
const callsEnv = [
  { ts: anc - 1000e3, tool: "mcp_srv_a", product: "Gemini Web / Cloud", kb: 10, duration_ms: 20, under_20kb_budget: true },
  { ts: anc - 3600e3 * 48, tool: "mcp_srv_a", product: "Gemini Web / Cloud", kb: 28, duration_ms: 40, under_20kb_budget: false },
  { ts: anc - 86400e3 * 12, tool: "praxis_b", product: "Antigravity IDE", kb: 5, duration_ms: 15, under_20kb_budget: true },
];
const wireTb = { anchor_ts: anc, window_calls: callsEnv, time_buckets: { base_res: "1h", resolutions: ["1h"], subtool_keys: ["srv:a", "agy-praxis:praxis_b"], by_res: { "1h": bucketRows }, by_subtool_res: { "1h": { "0": bucketRows, "1": bucketRows } } } };
const volKb = wt.buildTimeSeriesOption(wireTb, { timePreset: "volume", timeOverlay: "p95_kb" }).opt;
const volMs = wt.buildTimeSeriesOption(wireTb, { timePreset: "volume", timeOverlay: "p95_ms" }).opt;
const volOff = wt.buildTimeSeriesOption(wireTb, { timePreset: "volume", timeOverlay: "off" }).opt;
const volMulti = wt.buildTimeSeriesOption(wireTb, { timePreset: "volume", selectedKeys: ["srv:a", "agy-praxis:praxis_b"] }).opt;
const volFallback = wt.buildTimeSeriesOption({ anchor_ts: anc, window_calls: callsEnv }, { timePreset: "volume", timeRes: "1h" }).opt;
const kbLog = wt.buildTimeSeriesOption({ anchor_ts: anc, window_calls: [{ ts: anc - 600e3, tool: "mcp_srv_a", product: "Gemini Mobile", kb: 25, duration_ms: 30 }, { ts: anc - 86400e3 * 12, tool: "mcp_srv_a", product: "Gemini Mobile", kb: 12, duration_ms: 20 }] }, { timePreset: "kb_env", transportFilter: "gemini_cap" }).opt;
const kbHigh = wt.buildTimeSeriesOption({ anchor_ts: anc, window_calls: [{ ts: anc - 600e3, tool: "mcp_srv_a", product: "Gemini Mobile", kb: 75, duration_ms: 30 }] }, { timePreset: "kb_env", transportFilter: "gemini_cap" }).opt;
const kbNoCalls = wt.buildTimeSeriesOption(wireTb, { timePreset: "kb_env", showCalls: false }).opt;
const tbHtml = wt.buildBridgeToolbarHtml({ viewMode: "scatter", servers: [{ name: "agy-praxis", calls: 2, kb: 10 }, { name: "agy-nexus", calls: 2, kb: 32 }], showCalls: true, showTrails: true });
const spikeCalls = [
  { ts: anc - 10800e3, tool: "mcp_srv_a", product: "Gemini Mobile", kb: 5, duration_ms: 10 },
  { ts: anc - 7200e3, tool: "mcp_srv_a", product: "Gemini Mobile", kb: 5, duration_ms: 15 },
  { ts: anc - 3600e3, tool: "mcp_srv_a", product: "Gemini Mobile", kb: 5, duration_ms: 12 },
  { ts: anc, tool: "mcp_srv_a", product: "Gemini Mobile", kb: 5, duration_ms: 5000 },
];
const msLog = wt.buildTimeSeriesOption({ anchor_ts: anc, window_calls: spikeCalls }, { timePreset: "ms_env", timeRes: "1h", showCalls: true }).opt;
const msNoCalls = wt.buildTimeSeriesOption({ anchor_ts: anc, window_calls: spikeCalls }, { timePreset: "ms_env", timeRes: "1h", showCalls: false }).opt;
console.log(JSON.stringify({
  tiers, med, driftOffLen: driftOff.length, driftTip, driftTypes: driftOn.map((s) => s.type),
  driftPt: driftOn[1].data.map((d) => ({ horizonLabel: d.horizonLabel, isDriftStop: d.isDriftStop, isMedian: d.isMedian })),
  volNames: volKb.series.map((s) => s.name), volStacks: volKb.series.filter((s) => s.type === "bar").map((s) => s.stack),
  volAxes: [volKb.yAxis.length, volMs.yAxis.length, volOff.yAxis.length],
  volOvNames: [volKb.series[volKb.series.length - 1].name, volMs.series[volMs.series.length - 1].name],
  volMultiNames: volMulti.series.map((s) => s.name), volMultiStacks: volMulti.series.map((s) => s.stack),
  volFallbackCalls: volFallback.series.filter((s) => s.type === "bar").reduce((a, s) => a + s.data.reduce((x, y) => x + y, 0), 0),
  kbLogX: kbLog.xAxis.type, kbLogAx: { type: kbLog.yAxis.type, min: kbLog.yAxis.min, max: kbLog.yAxis.max, name: kbLog.yAxis.name },
  kbHighAx: { type: kbHigh.yAxis.type, min: kbHigh.yAxis.min, max: kbHigh.yAxis.max, name: kbHigh.yAxis.name },
  kbMarkLine: kbLog.series[kbLog.series.length - 1].markLine.data[0].yAxis,
  kbMarkLbl: kbLog.series[kbLog.series.length - 1].markLine.data[0].label.formatter,
  kbDotOps: kbLog.series.filter((s) => s.type === "scatter").flatMap((s) => s.data.map((d) => d.itemStyle.opacity)),
  kbNoCallsTypes: kbNoCalls.series.map((s) => s.type), tbHtml,
  msX: msLog.xAxis.type, msY: msLog.yAxis.type,
  msLineStyles: msLog.series.filter((s) => s.type === "line").map((s) => ({ name: s.name, type: s.lineStyle?.type || "solid" })),
  msNoCallsTypes: msNoCalls.series.map((s) => s.type),
}));
""")
    assert res["tiers"]["recent"]["opacity"] == 0.95 and res["tiers"]["week"]["opacity"] == 0.45
    assert res["tiers"]["older"]["opacity"] == 0.16 and res["tiers"]["missing"]["opacity"] == 0.95
    assert res["med"]["ms"] == 0.2
    assert res["driftTypes"] == ["lines", "scatter"] and res["driftOffLen"] == 0
    assert all(p["isDriftStop"] is True and p["isMedian"] is True and p["horizonLabel"] for p in res["driftPt"])
    assert "<script>" not in res["driftTip"] and "&lt;script&gt;" in res["driftTip"] and "&lt;bad&gt;" in res["driftTip"]
    assert res["volNames"][:3] == ["Local IDE", "Gemini \u226420 KB", "Gemini >20 KB"]
    assert all(st == "wire" for st in res["volStacks"]) and res["volAxes"] == [2, 2, 1]
    assert res["volOvNames"] == ["P95 KB", "P95 ms"]
    assert res["volMultiNames"] == ["a", "praxis_b"] and res["volMultiStacks"] == ["wire", "wire"]
    assert res["volFallbackCalls"] == 3
    assert res["kbLogX"] == "time" and res["kbLogAx"] == {"type": "log", "min": 0.1, "max": 50, "name": "KB (log)"}
    assert res["kbHighAx"]["type"] == "log" and res["kbHighAx"]["min"] == 0.1 and res["kbHighAx"]["max"] >= 100 and res["kbHighAx"]["name"] == "KB (log)"
    assert res["kbMarkLine"] == 20 and res["kbMarkLbl"] == "20 KB Gemini cap"
    assert sorted(res["kbDotOps"]) == [0.16, 0.95] and res["kbNoCallsTypes"] == ["line", "line"]
    for tok in ("All", "agy-nexus", "agy-praxis", "Calls", "Off", "Trajectories"):
        assert tok in res["tbHtml"]
    for old_tok in ("Auto-Zoom", "Full Scale", "Gemini Cap"):
        assert old_tok not in res["tbHtml"]
    assert res["msX"] == "time" and res["msY"] == "log" and res["msNoCallsTypes"] == ["line", "line"]
    assert res["msLineStyles"] == [{"name": "P50 ms", "type": "solid"}, {"name": "P95 ms", "type": "dashed"}]


def test_wave1_frontend_wire_card_dom_integration_and_xss() -> None:
    """V9.WireCard mock DOM integration: header, plot shell, bridge bar, share carets, legend, single init, XSS."""
    res = _run_node(r"""
let initCalls = 0; const setCalls = [];
const chartInst = {
  _disposed: false, getDom: () => document.getElementById("v9WireScatterWrap"), isDisposed: () => chartInst._disposed,
  getWidth: () => 920, getHeight: () => 360, resize() {},
  setOption(opt, notMerge) { setCalls.push({ opt, notMerge }); }, dispose() { chartInst._disposed = true; },
};
window.echarts = { init: () => { initCalls += 1; chartInst._disposed = false; return chartInst; } };
V9.escHtml = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
const card = seed("section", "v9WireCard", document.body);
seed("h3", "v9WireTitle", card); seed("div", "v9WireSub", card);
seed("div", "v9WireScatterWrap", card); seed("div", "v9WireClientHost", card);
const drawer = seed("details", "v9WireCallsDrawer", card);
seed("summary", "", drawer).textContent = "Top MCP Sub-Tools";
seed("div", "v9WireCallsHost", drawer);

loadV9("v9_caliper_bars.js"); loadV9("v9_wire_time.js"); loadV9("v9_wire_card.js");
const anc = Date.parse("2026-12-20T12:00:00Z");
const bundle = {
  wire_telemetry: {
    window_anchor_ts: anc / 1000, total_recorded_calls: 4, plotted_calls_count: 4,
    gemini_calls: 2, gemini_over_20kb_calls: 1, local_ide_calls: 2,
    by_server: { "bad<srv>": { calls: 2, kb: 32 }, "agy-praxis": { calls: 2, kb: 10 } },
    top_subtools: [
      { server: "bad<srv>", subtool: "op<script>x</script>", calls: 2, share_pct: 50, last_5h: { share_pct: 60 }, last_7d: { share_pct: 40 }, p50_ms: 40, p95_ms: 80, p50_kb: 16, p95_kb: 24, gemini_calls: 2, local_ide_calls: 0, gemini_over_20kb_count: 1, gemini_under_20kb_pct: 50 },
      { server: "agy-praxis", subtool: "praxis_search", calls: 2, share_pct: 50, last_5h: { share_pct: 40 }, last_7d: { share_pct: 60 }, p50_ms: 15, p95_ms: 25, p50_kb: 5, p95_kb: 8, gemini_calls: 0, local_ide_calls: 2, gemini_over_20kb_count: 0, gemini_under_20kb_pct: null },
    ],
    window_calls: [
      { ts: anc - 600e3, tool: "mcp_bad<srv>_op<script>x</script>", server: "bad<srv>", product: "Gemini Web / Cloud", kb: 24, duration_ms: 80, under_20kb_budget: false },
      { ts: anc - 7200e3, tool: "mcp_bad<srv>_op<script>x</script>", server: "bad<srv>", product: "Gemini Mobile", kb: 8, duration_ms: 40, under_20kb_budget: true },
      { ts: anc - 3600e3, tool: "praxis_search", server: "agy-praxis", product: "Antigravity IDE", kb: 5, duration_ms: 15, under_20kb_budget: true },
      { ts: anc - 86400e3 * 2, tool: "praxis_search", server: "agy-praxis", product: "Antigravity IDE", kb: 5, duration_ms: 25, under_20kb_budget: true },
    ],
  },
};

V9.WireCard.renderWireSection(bundle);
const cardOrder = card.children.map((c) => c.className || c.id);
const headBtns = Array.from(card.querySelectorAll("[data-wire-view]")).map((b) => b.textContent);
const scatterCtrlHtml = document.getElementById("v9WireControlsHost").innerHTML;
card.querySelector('[data-wire-view="time"]').click();
const preSel = card.querySelector("[data-wire-preset]");
preSel.value = "kb_env"; preSel.dispatchEvent({ type: "change", target: preSel });
const kbType = setCalls[setCalls.length - 1].opt.xAxis.type;
preSel.value = "ms_env"; preSel.dispatchEvent({ type: "change", target: preSel });
const msOpt = setCalls[setCalls.length - 1].opt;
const callsHostKids = document.getElementById("v9WireCallsHost").children.map((c) => c.tagName + "." + c.className);
const callsHtml = document.getElementById("v9WireCallsHost").innerHTML;
const ctrlHtml = document.getElementById("v9WireControlsHost").innerHTML;

console.log(JSON.stringify({
  initCalls, notMergeAll: setCalls.every((c) => c.notMerge === true), setCount: setCalls.length,
  cardOrder, headBtns, kbType, msSeriesNames: msOpt.series.map((s) => s.name),
  hasShareCol: Boolean(card.querySelector("th.v9-wire-col-share")) && Boolean(card.querySelector("td.v9-wire-col-share")),
  has5hCaret: Boolean(card.querySelector(".v9-caliper-5h")), has7dCaret: Boolean(card.querySelector(".v9-caliper-7d")),
  bridgeBarsCount: card.querySelectorAll(".v9-wire-bridge-bar").length,
  callsHostKids, callsHtml, scatterCtrlHtml, ctrlHtml,
}));
""")
    assert res["initCalls"] == 1 and res["notMergeAll"] is True and res["setCount"] >= 4
    assert res["headBtns"] == ["Scatter", "Over Time"]
    order = res["cardOrder"]
    i_head = next(i for i, c in enumerate(order) if "v9-wire-head" in c)
    i_plot = next(i for i, c in enumerate(order) if "v9-wire-plot-shell" in c)
    i_ctrl = next(i for i, c in enumerate(order) if "v9-wire-ctrl-slot" in c)
    i_draw = next(i for i, c in enumerate(order) if "v9WireCallsDrawer" in c)
    assert i_plot == i_head + 1 and i_plot < i_ctrl < i_draw
    assert res["bridgeBarsCount"] == 1
    assert res["hasShareCol"] and res["has5hCaret"] and res["has7dCaret"]
    assert res["callsHostKids"][0].startswith("TABLE.") and "v9-wire-footer-legend" in res["callsHostKids"][1]
    assert res["kbType"] == "time" and any("P50 ms" in n for n in res["msSeriesNames"])
    assert all(tok in res["scatterCtrlHtml"] for tok in ("All", "agy-praxis", "Calls", "Off", "Trajectories"))
    assert all(old not in res["scatterCtrlHtml"] and old not in res["ctrlHtml"] for old in ("Auto-Zoom", "Full Scale", "Gemini Cap"))
    assert "agy-praxis" in res["callsHtml"] and "agy-nexus" in res["callsHtml"]
    assert "<script>" not in res["callsHtml"] and "&lt;script&gt;" in res["callsHtml"]
    assert "<srv>" not in res["ctrlHtml"] and "&lt;srv&gt;" in res["ctrlHtml"]


def test_wave1_mode_a_frontend_and_showcase_regressions() -> None:
    """Mode A: renderWireChart->buildWireOption, columnar+sparse 16-tuples, naive dates, >=600 tiers, metaWire gate, showcase."""
    res = _run_node(r"""
const setCalls = [];
window.echarts = { init: () => ({ _disposed: false, getDom: () => document.getElementById("v9WireScatterWrap"), isDisposed() { return this._disposed; }, getWidth: () => 920, getHeight: () => 360, resize() {}, setOption(opt, nm) { setCalls.push({ opt, nm }); }, dispose() { this._disposed = true; } }) };
const card = seed("section", "v9WireCard", document.body);
seed("h3", "v9WireTitle", card); seed("div", "v9WireSub", card); seed("div", "v9WireScatterWrap", card); seed("div", "v9WireClientHost", card);
const drw = seed("details", "v9WireCallsDrawer", card); seed("summary", "", drw); seed("div", "v9WireCallsHost", drw);
loadV9("v9_caliper_bars.js"); loadV9("v9_wire_time.js"); loadV9("v9_wire_card.js"); loadV9("v9_charts.js");
const wt = V9.WireTime, anc = Date.parse("2026-12-30T12:00:00Z");
const mk16 = (b, ic, gok, gov, m5, m9, k5, k9) => [b, ic, gok, gov, m5, m9, k5, k9, ic ? m5 : null, ic ? m9 : null, (gok + gov) ? m5 : null, (gok + gov) ? m9 : null, ic ? k5 : null, ic ? k9 : null, (gok + gov) ? k5 : null, (gok + gov) ? k9 : null];
const colWire = {
  window_anchor_ts: anc / 1000, total_recorded_calls: 5, by_server: { srvA: { calls: 3, kb: 30 }, srvB: { calls: 2, kb: 20 } },
  top_subtools: [{ server: "srvA", subtool: "t1", calls: 3 }, { server: "srvB", subtool: "t2", calls: 2 }],
  window_calls: [{ ts: anc - 600e3, server: "srvA", tool: "mcp_srvA_t1", product: "Antigravity IDE", kb: 8, duration_ms: 18 }, { ts: anc - 600e3, server: "srvA", tool: "mcp_srvA_t1", product: "Gemini Web / Cloud", kb: 12, duration_ms: 20 }, { ts: anc - 600e3, server: "srvB", tool: "mcp_srvB_t2", product: "Gemini Web / Cloud", kb: 12, duration_ms: 25 }],
  time_buckets: {
    base_res: "6h", available_res: ["6h", "1d"],
    by_res: { "6h": { dates: ["2026-12-30 00:00", "2026-12-30 06:00"], ide_calls: [2, 1], gem_ok_calls: [1, 1], gem_over_calls: [0, 0], p50_kb: [10, 12], p95_kb: [18, 19], p50_ms: [20, 25], p95_ms: [40, 50] }, "1d": { dates: ["2026-12-30"], ide_calls: [3], gem_ok_calls: [2], gem_over_calls: [0], p50_kb: [10], p95_kb: [19], p50_ms: [22], p95_ms: [50] } },
    by_server_res: { "6h": { "0": [mk16(0, 2, 0, 0, 18, 30, 8, 12), mk16(1, 0, 1, 0, 30, 50, 14, 19)], "1": [mk16(0, 0, 1, 0, 25, 40, 12, 18), mk16(1, 1, 0, 0, 20, 35, 10, 14)] } },
    by_subtool_res: { "6h": { "0": [mk16(0, 2, 0, 0, 18, 30, 8, 12), mk16(1, 0, 1, 0, 30, 50, 14, 19)], "1": [mk16(0, 0, 1, 0, 25, 40, 12, 18), mk16(1, 1, 0, 0, 20, 35, 10, 14)] } },
  },
};
const multiOpt = wt.buildTimeSeriesOption(colWire, { timePreset: "volume", selectedKeys: ["srvA:t1", "srvB:t2"] }).opt, dayOpt = wt.buildTimeSeriesOption(colWire, { timePreset: "volume", timeRes: "1d" }).opt, srvOpt = wt.buildTimeSeriesOption(colWire, { timePreset: "volume", serverFilter: "srvA" }).opt;
const colBundle = { wire_telemetry: colWire }; V9.WireCard.renderWireSection(colBundle); card.querySelector('[data-wire-view="time"]').click();
setCalls.length = 0; V9.Charts.renderWireChart(colBundle); const delegatedX = setCalls[0]?.opt?.xAxis?.type;
const ages = [3600e3, 2 * 86400e3, 10 * 86400e3], calls600 = Array.from({ length: 600 }, (_, i) => ({ ts: anc - ages[i % 3], server: i % 2 ? "srvA" : "agy-praxis", tool: i % 2 ? "mcp_srvA_t1" : "praxis_search", product: i % 2 ? "Gemini Web / Cloud" : "Antigravity IDE", kb: 12, duration_ms: 25, under_20kb_budget: true }));
const largeB = { wire_telemetry: { window_anchor_ts: anc / 1000, total_recorded_calls: 600, by_server: { srvA: { calls: 300, p50_ms: 25, p50_kb: 99 }, "agy-praxis": { calls: 300, p50_ms: 25, p50_kb: 12 } }, top_subtools: [{ server: "srvA", subtool: "t1", calls: 300, p50_ms: 25, p50_kb: 99 }], window_calls: calls600 } };
V9.WireCard.resetState(); V9.WireCard.renderWireSection(largeB); const allOpt = setCalls[setCalls.length - 1].opt;
card.querySelector('[data-wire-server="srvA"]').click(); const srvAOpt = setCalls[setCalls.length - 1].opt; card.querySelector('[data-wire-server=""]').click();
const projOpt = V9.WireCard.buildWireScatterOption({ ...largeB, project_scope: { project_id: "p1", workspace_mcp_servers: ["srvA"] } }).opt;
const ringKbs = (o) => (o.series.find((s) => s.name === "Median Trajectory")?.data || []).filter((d) => d.key === "srvA").map((d) => d.p50Kb), ringKeys = (o) => (o.series.find((s) => s.name === "Median Trajectory")?.data || []).map((d) => d.key);
const tierOps = (o, nm) => o.series.filter((s) => s.name === nm && s.large === true).map((s) => s.itemStyle.opacity).sort((a, b) => a - b);
console.log(JSON.stringify({ multiX: multiOpt.xAxis.data, multiData: multiOpt.series.map((s) => s.data), dayX: dayOpt.xAxis.data, srvBars: srvOpt.series.slice(0, 2).map((s) => s.data), delegatedX, ideOps: tierOps(allOpt, "Antigravity IDE"), gemOps: tierOps(allOpt, "Gemini Web / Cloud"), srvARingKeys: ringKeys(srvAOpt), srvAIde: srvAOpt.series.some((s) => s.name === "Antigravity IDE"), metaAll: ringKbs(allOpt), metaProj: ringKbs(projOpt) }));
""")
    assert res["delegatedX"] == "category" and res["multiX"] == ["Dec 30 00:00", "Dec 30 06:00"] and res["dayX"] == ["Dec 30"]
    assert all("NaN" not in lbl for lbl in res["multiX"] + res["dayX"])
    assert res["multiData"] == [[2, 1], [1, 1]] and res["srvBars"] == [[2, 0], [0, 1]]
    assert res["ideOps"] == [0.16, 0.45, 0.95] and res["gemOps"] == [0.16, 0.45, 0.95]
    assert set(res["srvARingKeys"]) == {"srvA"} and res["srvAIde"] is False and 99 in res["metaAll"] and 99 not in res["metaProj"]

    dp = showcase_exporter.ShowcaseDepersonalizer()
    dep_wt = showcase_exporter._depersonalize_wire_telemetry({"by_server": {"priv-srv-b": {"calls": 10}, "priv-srv-a": {"calls": 5}}, "top_subtools": [{"server": "priv-srv-b", "subtool": "op_z", "display_name": "priv-srv-b:op_z", "calls": 10}, {"server": "priv-srv-a", "subtool": "op_a", "display_name": "priv-srv-a:op_a", "calls": 5}]}, dp)
    srv_keys = list(dep_wt["by_server"].keys())
    assert not any(k in srv_keys for k in ("priv-srv-b", "priv-srv-a")) and [v["calls"] for v in dep_wt["by_server"].values()] == [10, 5]
    assert [r["server"] for r in dep_wt["top_subtools"]] == srv_keys and [r["calls"] for r in dep_wt["top_subtools"]] == [10, 5]
    assert [r["display_name"] for r in dep_wt["top_subtools"]] == [f"{srv_keys[0]}:op_z", f"{srv_keys[1]}:op_a"]


def test_wave1_asset_registration_and_hygiene_guards() -> None:
    """Asset order (v9_wire_time before v9_wire_card), line limits <=500L, zero !important/emojis/banned term."""
    bundles_tree = ast.parse((REPO_ROOT / "scripts" / "build_web_bundles.py").read_text(encoding="utf-8"))
    bundle_val = next(n.value for n in ast.walk(bundles_tree) if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "BUNDLE_SPECS")
    studio_js = next(ast.literal_eval(elt.elts[2]) for elt in bundle_val.elts if ast.literal_eval(elt.elts[0]) == "v9_studio_js")
    assert studio_js.index("web/v9/v9_wire_time.js") < studio_js.index("web/v9/v9_wire_card.js")

    routes_tree = ast.parse((SRC_DIR / "agy_nexus" / "web_routes.py").read_text(encoding="utf-8"))
    pwa_dict = next(n.value for n in ast.walk(routes_tree) if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "PWA_ASSETS")
    js_keys = [k for d in pwa_dict.values if isinstance(d, ast.DictComp) for k in ast.literal_eval(d.generators[0].iter)]
    assert js_keys.index("v9/v9_wire_time.js") < js_keys.index("v9/v9_wire_card.js")

    st_tree = ast.parse((SRC_DIR / "agy_nexus" / "selftest_runner.py").read_text(encoding="utf-8"))
    js_checks = next(ast.literal_eval(n.value) for n in ast.walk(st_tree) if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "js_checks" for t in n.targets))
    assert js_checks.index("v9/v9_wire_time.js") < js_checks.index("v9/v9_wire_card.js")

    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    banned_re = re.compile(r"\b" + "oper" + r"ator\b", re.I)
    targets = [
        SRC_DIR / "agy_nexus" / "wire_time_buckets.py", SRC_DIR / "agy_nexus" / "wire_window.py",
        V9_DIR / "v9_wire_time.js", V9_DIR / "v9_wire_card.js", V9_DIR / "v9_wire_card.css",
        V9_DIR / "v9_plot_help.js", V9_DIR / "v9_plot_guide_data.js", Path(__file__),
    ]
    for p in targets:
        txt = p.read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= (495 if p == Path(__file__) else 500), f"{p.name} exceeds line limit"
        assert not emoji_re.findall(txt), f"emoji in {p.name}"
        assert not banned_re.findall(txt), f"banned term in {p.name}"
        if p.suffix == ".css":
            assert "!important" not in txt, f"!important in {p.name}"
