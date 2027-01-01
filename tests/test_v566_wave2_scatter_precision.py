"""Release 5.6.6 Wave 2 regression tests for sub-ms wire latency, byte-exact KB, 0.001s pace, and hydration ordering."""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
V9_DIR = ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def _run_node(tmp_path: Path, name: str, script: str) -> dict[str, Any]:
    path = tmp_path / name
    path.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(path)], capture_output=True, text=True, check=False, timeout=20)
    assert proc.returncode == 0, f"node failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_middleware_fractional_wire_latency_and_floor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify BridgeCompatMiddleware uses perf_counter for 0.01ms latency, 0.0 floor, and epoch t0."""
    import agy_nexus.config as cfg
    import agy_nexus.middleware as mw_mod

    recorded: list[dict[str, Any]] = []
    seen_t0: list[float] = []
    perf_vals = iter([100.0, 100.00042, 200.0, 199.999])

    async def target_app(_scope: dict[str, Any], receive: Any, send: Any) -> None:
        await receive()
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"jsonrpc":"2.0","id":1,"result":{}}', "more_body": False})

    mw = mw_mod.BridgeCompatMiddleware(target_app)
    orig_proxy = mw._proxy_post_and_log

    async def spy_proxy(scope: Any, receive: Any, send: Any, app: Any, method: str, headers: Any, t0: float, t0_perf: float | None = None) -> None:
        seen_t0.append(t0)
        await orig_proxy(scope, receive, send, app, method, headers, t0, t0_perf=t0_perf)

    monkeypatch.setattr(mw, "_proxy_post_and_log", spy_proxy)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", tmp_path)
    monkeypatch.setattr(mw_mod.time, "time", lambda: 1700000000.25)
    monkeypatch.setattr(mw_mod.time, "perf_counter", lambda: next(perf_vals))
    monkeypatch.setattr(mw_mod, "record_wire_telemetry", lambda ev, _bg: recorded.append(dict(ev)))
    monkeypatch.setattr(mw_mod, "record_doorway_event_best_effort", lambda *a, **kw: None)
    monkeypatch.setattr(mw_mod, "handle_web_request", lambda *a, **kw: asyncio.sleep(0, result=False))

    async def _invoke() -> None:
        payload = b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"mcp_test_ping"}}'
        msgs = [{"type": "http.request", "body": payload, "more_body": False}]
        scope = {"type": "http", "method": "POST", "path": "/mcp", "query_string": b"", "headers": []}
        await mw(scope, lambda: asyncio.sleep(0, result=msgs[0]), lambda _m: asyncio.sleep(0))
        await mw(scope, lambda: asyncio.sleep(0, result=msgs[0]), lambda _m: asyncio.sleep(0))

    asyncio.run(_invoke())
    assert seen_t0 == [1700000000.25, 1700000000.25]
    assert [r["ms"] for r in recorded] == [0.42, 0.0]


def test_telemetry_scanner_precision_and_legacy_whole_ms(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify record_wire_telemetry preserves 2dp ms, 3dp kb, and zero jitter on legacy whole-int rows."""
    import agy_nexus.telemetry_scanner as ts_mod
    import agy_nexus.wire_window as ww_mod

    monkeypatch.setattr(ts_mod, "WIRE_TELEMETRY_RING", [])
    e1 = ts_mod.record_wire_telemetry({"tool": "mcp_test_a", "bytes": 256, "ms": 0.42}, tmp_path)
    e2 = ts_mod.record_wire_telemetry({"tool": "mcp_test_b", "bytes": 100, "ms": 3.2}, tmp_path)
    assert e1["duration_ms"] == 0.42 and e1["bytes"] == 256 and e1["kb"] == 0.25
    assert e2["duration_ms"] == 3.2 and e2["bytes"] == 100 and e2["kb"] == 0.098

    legacy = {"tool": "mcp_test_legacy", "bytes": 1024, "duration_ms": 12, "product": "Antigravity IDE"}
    enriched = ww_mod._enrich_window_call(legacy, lambda r: str(r.get("product") or ""))
    assert enriched["duration_ms"] == 12
    top = ww_mod.build_top_subtools([legacy], lambda r: str(r.get("product") or ""))
    assert top[0]["p50_ms"] == 12.0 and top[0]["avg_ms"] == 12.0 and top[0]["max_ms"] == 12.0


def test_wire_window_kb_precedence_and_time_buckets_pcts() -> None:
    """Verify bytes/1024 precedence, invalid bytes fallback, 0.01ms latency, and bucket percentiles."""
    import agy_nexus.wire_time_buckets as wtb_mod
    import agy_nexus.wire_window as ww_mod

    assert ww_mod._rec_kb({"bytes": 102, "kb": 0.5}) == 0.1
    assert ww_mod._rec_kb({"bytes": 0, "kb": 0.5}) == 0.0
    assert ww_mod._rec_kb({"bytes": True, "kb": 0.5}) == 0.5
    assert ww_mod._rec_kb({"bytes": -4, "kb": 0.4}) == 0.4
    assert ww_mod._rec_kb({"bytes": float("nan"), "kb": 0.3}) == 0.3
    assert ww_mod._rec_kb({"bytes": float("inf"), "kb": 0.25}) == 0.25

    recs = [
        {"tool": "mcp_srv_fast", "bytes": 102, "kb": 0.5, "duration_ms": 0.01, "product": "Antigravity IDE"},
        {"tool": "mcp_srv_fast", "bytes": 256, "kb": 9.9, "duration_ms": 0.42, "product": "Antigravity IDE"},
    ]
    enr0 = ww_mod._enrich_window_call(recs[0], lambda r: str(r["product"]))
    assert enr0["kb"] == 0.1 and enr0["duration_ms"] == 0.01
    top = ww_mod.build_top_subtools(recs, lambda r: str(r["product"]))
    assert len(top) == 1
    assert top[0]["avg_kb"] == 0.175 and top[0]["p50_kb"] == 0.175
    assert top[0]["p50_ms"] == 0.21 and top[0]["p95_ms"] == 0.4 and top[0]["avg_ms"] == 0.21
    p50_m, p95_m, p50_k, p95_k = wtb_mod._compute_pcts([0.01, 0.42, 3.21], [0.098, 0.125, 0.25], ww_mod._percentile)
    assert (p50_m, p95_m, p50_k, p95_k) == (0.42, 2.93, 0.125, 0.237)


def test_backend_pace_three_decimal_precision() -> None:
    """Verify 0.001s pace precision across speed_helpers, speed_telemetry, speed_horizons, and speed_ledger."""
    import agy_nexus.speed_helpers as sh_mod
    import agy_nexus.speed_horizons as shz_mod
    import agy_nexus.speed_ledger as sl_mod
    import agy_nexus.speed_telemetry as st_mod

    fin_turn = sh_mod.finalize_turn_state({"steps": 3, "active_s": 0.4624, "ts": 100.0, "start_ts": 99.0, "model_key": "hydrogen"})
    assert fin_turn["active_s"] == 0.462

    run_rec = st_mod._build_run_record(
        {"steps": 3, "active_s": 0.462, "ts": 1700000000.0, "model_key": "hydrogen", "in_tok": 100, "cache_tok": 50, "tokens": 120},
        role_key="gemini-surgeon", raw_role="gemini-surgeon", cdata={}, meta_ts=1700000000.0,
        root_cid="cid-1", now_ep=1700000010.0, parent_model_map={}, main_mk="hydrogen",
        main_switch_date="2026-12-01", agent_target_map={}, model_labels={"hydrogen": "Hydrogen"},
    )
    assert run_rec is not None and run_rec["sps"] == 0.154

    items = [
        {"r": "gemini-surgeon", "m": "hydrogen", "e": "H", "b": "5h", "ts": 1700000000, "st": 3, "sps": 0.154, "dm": 0.01, "rw": 0, "fp": 100.0, "sv": 100.0, "sf": False, "rl": 0, "fs": 0, "eo": 0, "ch": 50.0, "_active_s": 0.462, "_age_s": 10.0, "_in": 100, "_ch": 50, "_tok": 120, "_gl": 0, "_sl": 0, "_pid": "p1", "_pname": "Proj1", "_cid": "c1", "_stitle": "S1"},
        {"r": "gemini-surgeon", "m": "hydrogen", "e": "H", "b": "5h", "ts": 1700000005, "st": 3, "sps": 0.342, "dm": 0.02, "rw": 0, "fp": 100.0, "sv": 100.0, "sf": False, "rl": 0, "fs": 0, "eo": 0, "ch": 50.0, "_active_s": 1.026, "_age_s": 5.0, "_in": 100, "_ch": 50, "_tok": 120, "_gl": 0, "_sl": 0, "_pid": "p1", "_pname": "Proj1", "_cid": "c1", "_stitle": "S1"},
    ]
    assert shz_mod._horizon_slice(items)["sec_per_step"] == 0.248
    coh = shz_mod.summarize_cohort(items)
    assert coh["sec_per_step"] == 0.248 and coh["p25_sps"] == 0.201 and coh["p75_sps"] == 0.295
    b_runs = shz_mod.bucket_scatter_runs(items, 21600, 1700000010.0, {"hydrogen": "Hydrogen"})
    assert b_runs[0]["sps"] == 0.248
    packed = shz_mod.pack_individual_scatter_runs(items, max_scatter_runs=10)
    sps_idx = packed["scatter_cols"].index("sps")
    assert sorted(row[sps_idx] for row in packed["scatter_runs"]) == [0.154, 0.342]

    meta = {"role_key": "gemini-surgeon", "raw_role": "gemini-surgeon", "is_sub": True, "pid": "p1", "pname": "P1", "root_cid": "c1", "stitle": "S1", "mtime": 1700000000.0, "now_ep": 1700000010.0, "model_labels": {"hydrogen": "Hydrogen", "claude_sonnet_4_5": "Sonnet"}}
    turns = [
        {"date": "2026-12-10", "ts": 1700000000.0, "steps": 3, "active_s": 0.462, "tokens": 100, "model_key": "hydrogen"},
        {"date": "2026-12-10", "ts": 1700000005.0, "steps": 5, "tokens": 200, "model_key": "claude-sonnet-4-5"},
    ]
    win_tot = {"uncached_input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}
    case_a = sl_mod._build_case_a_runs(turns, meta, s_iso="2026-12-01", e_iso="2026-12-31", by_dm={}, win_by_m={}, win_tot=win_tot)
    assert case_a[0]["sps"] == 0.154 and case_a[1]["sps"] is None


def test_frontend_wire_time_card_and_charts_node(tmp_path: Path) -> None:
    """Verify v9_wire_time.js, v9_wire_card.js, and v9_charts.js adaptive 1ms/0.2ms floors, bytes precedence, and 0ms handling."""
    wire_files = [str(V9_DIR / "v9_wire_time.js"), str(V9_DIR / "v9_wire_card.js")]
    charts_file = str(V9_DIR / "v9_charts.js")
    script = f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const mkEl = (tag) => ({{
  tagName: String(tag || "DIV").toUpperCase(), children: [], attrs: {{}}, style: {{}},
  clientWidth: 800, clientHeight: 320, innerHTML: "", textContent: "",
  classList: {{ add() {{}}, remove() {{}}, toggle() {{}}, contains: () => false }},
  setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return this.attrs[k] ?? null; }},
  closest: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}},
}});
const ctx = {{
  window: null, globalThis: null, Math, Number, String, Array, Object, Boolean, Set, Map, WeakSet, JSON, RegExp, Date, console,
  setTimeout, clearTimeout, addEventListener() {{}}, removeEventListener() {{}},
  document: {{ documentElement: {{ dataset: {{}} }}, createElement: (t) => mkEl(t), getElementById: () => null, querySelectorAll: () => [] }},
  V9: {{ escHtml: (s) => String(s ?? "") }},
}};
ctx.AgyV9 = ctx.V9; ctx.window = ctx.globalThis = ctx;
for (const fp of {json.dumps(wire_files)}) vm.runInNewContext(fs.readFileSync(fp, "utf-8"), ctx);

const WT = ctx.V9.WireTime, WC = ctx.V9.WireCard;
assert.strictEqual(WT.LOG_MS_FLOOR, 0.2);
assert.strictEqual(WT.LOG_MS_DEFAULT_FLOOR, 1);
assert.strictEqual(WT.LOG_KB_FLOOR, 0.1);
assert.strictEqual(WT.resolveMsFloor([]), 1);
assert.strictEqual(WT.resolveMsFloor([{{ tool: "mcp_srv_a", duration_ms: 0 }}, {{ tool: "mcp_srv_b", duration_ms: 1 }}]), 1);
assert.strictEqual(WT.resolveMsFloor([{{ tool: "mcp_srv_a", duration_ms: 0.95 }}]), 1);
assert.strictEqual(WT.resolveMsFloor([{{ tool: "tools/list", duration_ms: 0.42 }}]), 1);
assert.strictEqual(WT.resolveMsFloor([{{ tool: "mcp_srv_b", duration_ms: 0.42 }}]), 0.2);
assert.strictEqual(WT.getMsTicks(1).includes(0.2), false);
assert.strictEqual(WT.getMsTicks(1)[0], 1);
assert.strictEqual(WT.getMsTicks(0.2)[0], 0.2);
assert.strictEqual(WT.fmtMs(0.42), "0.42");
assert.strictEqual(WT.fmtMs(3.2), "3.2");
assert.strictEqual(WT.fmtMs(125.4), "125");
assert.strictEqual(WT.computeMedianPoint([{{ bytes: 128, kb: 0.5, duration_ms: 0.42 }}]).kb, 0.125);
assert.strictEqual(WT.computeMedianPoint([{{ bytes: 0, kb: 0.5, duration_ms: 0 }}]).kb, 0);

const calls = [
  {{ tool: "mcp_srv_a", product: "Antigravity IDE", bytes: 128, kb: 0.5, duration_ms: 0 }},
  {{ tool: "mcp_srv_b", product: "Gemini Web", bytes: 0, kb: 0.5, duration_ms: 0.42 }},
];
const pkg = WC.buildWireScatterOption({{ wire_telemetry: {{ window_calls: calls }} }}, null, 800);
assert.strictEqual(pkg.opt.xAxis.min, 0.2);
assert.strictEqual(pkg.opt.xAxis.axisTick.customValues.includes(0.2), true);
assert.strictEqual(pkg.opt.yAxis.min, 0.1);
assert.ok(pkg.opt.series.some((s) => s.markLine && s.markLine.data && s.markLine.data[0] && s.markLine.data[0].yAxis === 20));
const pts = pkg.opt.series.filter((s) => s.type === "scatter" && Array.isArray(s.data)).flatMap((s) => s.data);
const p0 = pts.find((p) => p.tool === "mcp_srv_a"), p1 = pts.find((p) => p.tool === "mcp_srv_b");
assert.strictEqual(p0.rawKb, 0.125);
assert.strictEqual(p0.rawMs, 0);
assert.strictEqual(p0.value[0], 0.2);
assert.strictEqual(p0.value[1], 0.125);
assert.strictEqual(p1.rawKb, 0);
assert.strictEqual(p1.rawMs, 0.42);
assert.strictEqual(p1.value[1], 0.1);
assert.ok(pkg.opt.tooltip.formatter({{ data: p0 }}).includes("0.13 KB") && pkg.opt.tooltip.formatter({{ data: p0 }}).includes("0 ms"));
assert.ok(pkg.opt.tooltip.formatter({{ data: p1 }}).includes("0.00 KB") && pkg.opt.tooltip.formatter({{ data: p1 }}).includes("0.42 ms"));

const legacyCalls = [
  {{ tool: "mcp_srv_a", product: "Antigravity IDE", bytes: 128, kb: 0.5, duration_ms: 0 }},
  {{ tool: "mcp_srv_b", product: "Gemini Web", bytes: 25600, kb: 25, duration_ms: 12 }},
];
const legacyPkg = WC.buildWireScatterOption({{ wire_telemetry: {{ window_calls: legacyCalls }} }}, null, 800);
assert.strictEqual(legacyPkg.opt.xAxis.min, 1);
assert.strictEqual(legacyPkg.opt.xAxis.axisTick.customValues.includes(0.2), false);
assert.strictEqual(legacyPkg.opt.xAxis.axisLabel.customValues.includes(0.2), false);
assert.strictEqual(legacyPkg.opt.xAxis.axisLabel.customValues[0], 1);
assert.strictEqual(legacyPkg.opt.yAxis.min, 0.1);
const legacyPts = legacyPkg.opt.series.filter((s) => s.type === "scatter" && Array.isArray(s.data)).flatMap((s) => s.data);
const lp0 = legacyPts.find((p) => p.tool === "mcp_srv_a");
assert.strictEqual(lp0.rawMs, 0);
assert.strictEqual(lp0.value[0], 1);

const drift = WT.buildDriftTrajectorySeries(["srv:fast"], new Map([["srv:fast", []]]), new Map([["srv:fast", {{ server: "srv", subtool: "fast", calls: 3, p50_ms: 0.05, p50_kb: 0.01 }}]]), 0, null, {{ mode: "subtool", resting: false, useLogKb: true }});
const ring = drift.find((s) => s.type === "scatter").data[0];
assert.strictEqual(ring.value[0], 0.2);
assert.strictEqual(ring.value[1], 0.1);
const legacyDrift = WT.buildDriftTrajectorySeries(["srv:leg"], new Map([["srv:leg", []]]), new Map([["srv:leg", {{ server: "srv", subtool: "leg", calls: 3, p50_ms: 0, p50_kb: 0.01 }}]]), 0, null, {{ mode: "subtool", resting: false, useLogKb: true }});
const legacyRing = legacyDrift.find((s) => s.type === "scatter").data[0];
assert.strictEqual(legacyRing.value[0], 1);
assert.strictEqual(legacyRing.value[1], 0.1);

let capturedOpt = null;
const wrapEl = mkEl("div");
const ctx2 = {{
  window: null, globalThis: null, Math, Number, String, Array, Object, Boolean, Set, Map, WeakSet, JSON, RegExp, Date, console,
  setTimeout, clearTimeout, addEventListener() {{}}, removeEventListener() {{}},
  requestAnimationFrame: (fn) => {{ fn(); return 1; }}, cancelAnimationFrame() {{}},
  echarts: {{ init: (host) => ({{ getDom: () => host, isDisposed: () => false, getWidth: () => 800, getHeight: () => 320, resize() {{}}, setOption(o) {{ capturedOpt = o; }}, dispose() {{}} }}) }},
  document: {{ documentElement: {{ dataset: {{}} }}, createElement: (t) => mkEl(t), getElementById: (id) => (id === "v9WireScatterWrap" ? wrapEl : null), querySelectorAll: () => [] }},
  V9: {{ escHtml: (s) => String(s ?? "") }},
}};
ctx2.AgyV9 = ctx2.V9; ctx2.window = ctx2.globalThis = ctx2;
vm.runInNewContext(fs.readFileSync({json.dumps(charts_file)}, "utf-8"), ctx2);
const legacyFbPkg = ctx2.V9.Charts.renderWireChart({{ wire_telemetry: {{ window_calls: legacyCalls }} }}, null, 800);
assert.strictEqual(capturedOpt.xAxis.min, 1);
assert.strictEqual(legacyFbPkg.opt.xAxis.min, 1);
assert.strictEqual(capturedOpt.xAxis.axisLabel.formatter(0.2), "");
assert.strictEqual(capturedOpt.series[0].data[0].value[0], 1);
const fbPkg = ctx2.V9.Charts.renderWireChart({{ wire_telemetry: {{ window_calls: calls }} }}, null, 800);
assert.strictEqual(capturedOpt.xAxis.min, 0.2);
assert.strictEqual(fbPkg.opt.xAxis.min, 0.2);
assert.strictEqual(capturedOpt.xAxis.axisLabel.formatter(0.2), "0.2ms");
const fbPts = capturedOpt.series[0].data;
assert.strictEqual(fbPts[0].value[0], 0.2);
assert.strictEqual(fbPts[0].value[1], 0.125);
assert.strictEqual(fbPts[0].value[2], 0);
assert.strictEqual(fbPts[1].value[1], 0);
assert.strictEqual(fbPts[1].value[2], 0.42);
console.log(JSON.stringify({{ ok: true }}));
"""
    assert _run_node(tmp_path, "test_v566_wire.cjs", script)["ok"] is True


def test_frontend_speed_difficulty_and_contour_overlaps_node(tmp_path: Path) -> None:
    """Verify v9_speed_difficulty.js 0.2s-60s scales, clamping, 0 pill overlaps, and unblended SpeedCard cache preset."""
    speed_files = [str(V9_DIR / f) for f in ("v9_speed_difficulty.js", "v9_speed_log.js", "v9_speed_runs.js", "v9_speed_plot.js", "v9_speed_card.js")]
    script = f"""
const assert = require("assert"), fs = require("fs"), vm = require("vm");
const mkEl = (tag) => {{
  const node = {{
    tagName: String(tag || "DIV").toUpperCase(), children: [], attrs: {{}}, style: {{}},
    clientWidth: 860, innerHTML: "", textContent: "",
    classList: {{ add() {{}}, remove() {{}}, toggle() {{}}, contains: () => false }},
    setAttribute(k, v) {{ this.attrs[k] = String(v); }},
    getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }},
    appendChild(c) {{ this.children.push(c); return c; }},
    removeChild(c) {{ const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); }},
    addEventListener() {{}}, querySelector: (s) => (s === "#v9SpeedPlotHost" ? node._plotHost || null : null), querySelectorAll: () => [],
  }};
  return node;
}};
const cardEl = mkEl("article"); cardEl._plotHost = mkEl("div");
const ctx = {{
  window: null, globalThis: null, Math, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, Intl, console,
  document: {{ readyState: "complete", body: mkEl("body"), createElement: (t) => mkEl(t), createElementNS: (_ns, t) => mkEl(t), getElementById: (id) => (id === "v9SpeedCard" ? cardEl : null), addEventListener() {{}}, querySelectorAll: () => [] }},
  V9: {{ escHtml: (s) => String(s ?? "") }},
}};
ctx.AgyV9 = ctx.V9; ctx.window = ctx.globalThis = ctx;
for (const fp of {json.dumps(speed_files)}) vm.runInNewContext(fs.readFileSync(fp, "utf-8"), ctx);

const SD = ctx.V9.SpeedDifficulty, SL = ctx.V9.SpeedLog;
assert.deepStrictEqual(Array.from(SD.STEPS_DOMAIN), [1, 600]);
assert.deepStrictEqual(Array.from(SD.STEPS_TICKS), [1, 2, 5, 10, 20, 50, 100, 200, 500]);
assert.deepStrictEqual(Array.from(SD.SPS_DIFF_DOMAIN), [0.2, 60]);
assert.deepStrictEqual(Array.from(SD.SPS_DIFF_TICKS), [0.2, 0.5, 1, 2, 5, 10, 20, 30, 60]);
assert.strictEqual(SD.formatSpsVal(0.154), "0.154s");
assert.strictEqual(SD.formatSpsVal(null), "\\u2014");
assert.strictEqual(SD.formatSpsTick(0.25), "0.25s");
assert.strictEqual(SL.fmtSpsTick(0.25), "0.25s");

const speedData = {{
  total_runs: 3, bucket_label: "6h",
  by_role: [
    {{ key: "gemini-surgeon", role: "gemini-surgeon", label: "Surgeon", runs: 2, sps: 0.154, dur_min: 0.2, steps: 10, clean_pct: 100, cache_pct: 90 }},
    {{ key: "repo-scout", role: "repo-scout", label: "Scout", runs: 1, sps: null, dur_min: null, steps: 8, clean_pct: 100, cache_pct: 80 }},
  ],
  runs: [
    {{ id: "r0", r: "gemini-surgeon", e: "H", b: "5h", st: 10, sps: 0.154, dm: 0.1, tok: 1200, fp: 100, ch: 90 }},
    {{ id: "r1", r: "gemini-surgeon", e: "H", b: "5h", st: 10, sps: 0.2, dm: 0.1, tok: 1600, fp: 100, ch: 90 }},
    {{ id: "r2", r: "gemini-surgeon", e: "H", b: "5h", st: 10, sps: 0.342, dm: 0.1, tok: 2000, fp: 100, ch: 90 }},
  ],
  effort_medians: {{ subagents: [] }},
}};
ctx.V9.SpeedCard.render({{ speed_first_pass: speedData }});
assert.strictEqual(ctx.V9.SpeedCard.getState().preset, "cache");
assert.strictEqual(cardEl.innerHTML.includes("data-speed-preset"), false);
assert.ok(cardEl.innerHTML.includes("0.154s") && cardEl.innerHTML.includes("\\u2014"));
const walk = (n, out = []) => {{ out.push(n); (n.children || []).forEach((c) => walk(c, out)); return out; }};

for (const w of [390, 860, 1440]) {{
  const h = w < 520 ? 250 : (w < 900 ? 310 : 520);
  const x0 = 48, x1 = w - 20, y0 = 46, y1 = h - 42;
  const xScale = SD.buildStepsXScale(x0, x1);
  const yScale = SD.buildDifficultyYScale(y0, y1);
  const cLow = yScale.clampY(0.154), cMin = yScale.clampY(0.2), cMid = yScale.clampY(0.342), cHigh = yScale.clampY(75);
  assert.strictEqual(cLow.edge, "low");
  assert.strictEqual(cLow.clampedLow, true);
  assert.strictEqual(cLow.value, 0.2);
  assert.strictEqual(cLow.y, y1);
  assert.strictEqual(cMin.edge, null);
  assert.strictEqual(cMin.clampedLow, false);
  assert.strictEqual(cMid.edge, null);
  assert.strictEqual(cMid.value, 0.342);
  assert.strictEqual(cHigh.edge, "high");
  assert.strictEqual(cHigh.clampedHigh, true);
  assert.strictEqual(cHigh.value, 60);
  assert.strictEqual(xScale.clampX(10).edge, null);

  const svg = ctx.document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const contourCount = SD.renderIsoDurationContours(svg, null, xScale, yScale, {{ x0, x1, y0, y1 }}, {{ enabled: true }});
  assert.strictEqual(contourCount, 4);
  const all = walk(svg);
  const lines = all.filter((n) => n.tagName === "LINE" && String(n.getAttribute("class") || "").includes("v9-iso-line"));
  assert.strictEqual(lines.length, 4);
  const pills = all.filter((n) => n.tagName === "RECT" && String(n.getAttribute("class") || "").includes("v9-iso-pill-bg"))
    .map((n) => ({{ x: Number(n.getAttribute("x")), y: Number(n.getAttribute("y")), w: Number(n.getAttribute("width")), h: Number(n.getAttribute("height")) }}));
  assert.strictEqual(pills.length, 4);
  for (let i = 0; i < pills.length; i += 1) {{
    for (let j = i + 1; j < pills.length; j += 1) {{
      const a = pills[i], b = pills[j];
      assert.strictEqual(!(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y), false);
    }}
  }}
}}
console.log(JSON.stringify({{ ok: true }}));
"""
    assert _run_node(tmp_path, "test_v566_speed.cjs", script)["ok"] is True


def test_visual_matrix_post_hydration_ordering() -> None:
    """Verify has_post_hydration_hooks and that prepare_post_hydration_entry finishes smart probe before post_actions."""
    import agy_nexus.visual_matrix_live as vml_mod

    assert vml_mod.has_post_hydration_hooks({"wait_smart_hydration": True}) is True
    assert vml_mod.has_post_hydration_hooks({"post_actions": [{"click": "#btn"}]}) is True
    assert vml_mod.has_post_hydration_hooks({}) is False

    events: list[str] = []
    probe_state = {"calls": 0}

    class FakeCdp:
        def eval_js(self, js: str) -> Any:
            if "scatter_deferred" in js:
                probe_state["calls"] += 1
                events.append(f"probe:{probe_state['calls']}")
                return {"ready": probe_state["calls"] >= 2, "why": ["scatter_deferred"] if probe_state["calls"] < 2 else []}
            if "document.querySelector" in js and "#myBtn" in js:
                events.append("click:#myBtn")
                return True
            events.append("other")
            return True

    failures = vml_mod.prepare_post_hydration_entry(FakeCdp(), {"wait_smart_hydration": True, "post_actions": [{"click": "#myBtn"}]}, "desktop", timeout_s=1.0, poll_s=0.0, settle_s=0.0)
    assert failures == [] and events == ["probe:1", "probe:2", "click:#myBtn"]
