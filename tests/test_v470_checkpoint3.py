"""tests/test_v470_checkpoint3.py — AGY-Nexus v4.7.0 Checkpoint 3 Verification Suite."""
from __future__ import annotations

import ast, asyncio, gzip, json, os, re, subprocess, sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import model_pricing, stats_metrics, stats_recent, web_routes, wire_schemas
from agy_nexus.telemetry_scanner import DISPLAY_TZ
import agy_nexus.config as cfg


async def _call_asgi(path: str, *, method: str = "GET", raw_qs: str = "", headers: list[tuple[bytes, bytes]] | None = None) -> tuple[bool, int, dict[str, str], bytes]:
    sent: list[dict[str, Any]] = []

    async def _receive() -> dict[str, Any]:
        return {"type": "http.disconnect"}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    handled = await web_routes.handle_web_request({"type": "http", "method": method, "path": path, "headers": headers or [], "client": ("127.0.0.1", 50000)}, _receive, _send, WEB_DIR, path, method, headers or [], raw_qs=raw_qs)
    start = next((m for m in sent if m.get("type") == "http.response.start"), {})
    hdrs = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}
    out_body = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return handled, int(start.get("status", 0)), hdrs, out_body


def _run_node(tmp_path: Path, name: str, script: str) -> dict[str, Any]:
    target = tmp_path / name
    target.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(target)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node probe failed ({name}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v470_backend_wire_schemas_deprecated_and_drops_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify wire_schemas safety/rollup, deprecated/sunset pruning, and /web/api/errors/drops ASGI contracts."""
    data_dir, mcp_dir, outside = tmp_path / "data", tmp_path / "data" / "mcp", tmp_path / "outside"
    outside.mkdir(parents=True)
    (outside / "secret.json").write_text('{"secret": 1}' * 50, encoding="utf-8")
    (mcp_dir / ".hidden").mkdir(parents=True)
    (mcp_dir / ".hidden" / "ignored.json").write_text("{}" * 40, encoding="utf-8")
    os.symlink(outside, mcp_dir / "esc_dir")
    for idx, (name, sz) in enumerate((("srv_alpha", 400), ("srv_beta", 800), ("srv_gamma", 200))):
        sd = mcp_dir / name
        sd.mkdir(parents=True)
        (sd / "tool_a.json").write_text("x" * sz, encoding="utf-8")
        (sd / ".dot.json").write_text("x" * 999, encoding="utf-8")
        os.symlink(outside / "secret.json", sd / "esc.json")
        if idx == 1:
            (sd / "instructions.md").write_text("y" * 200, encoding="utf-8")
    tl_recs = [
        {"rpc": "tools/list", "bytes": 1600, "doorway": "nexus"},
        {"tool": "[rpc:tools/list]", "bytes": 2400, "doorway": "praxis"},
    ]
    sc = wire_schemas.collect_mcp_server_schemas(data_dir=data_dir, tl_records=tl_recs, max_servers=3)
    assert sc["total_servers"] == 5 and ".hidden" not in str(sc) and "esc_dir" not in str(sc)
    assert [r["server"] for r in sc["servers"]] == ["agy-praxis-mcp", "agy-nexus-mcp", "srv_beta"]
    assert sc["servers"][0]["measured_runtime"] is True and sc["servers"][0]["schema_bytes"] == 2400 and sc["servers"][0]["schema_kb"] == 2.3
    assert sc["servers"][2]["schema_bytes"] == 1000 and sc["servers"][2]["tools_list_bytes"] == 800 and sc["servers"][2]["schema_kb"] == 1.0
    assert "schema_tokens" not in sc["servers"][0] and "schema_tokens" not in sc["servers"][2]
    assert sc["other_servers"] == {"count": 2, "tool_count": 2, "schema_bytes": 600, "schema_kb": 0.6}
    assert sc["global_mcp_summary"]["server_count"] == 5 and sc["workspace_mcp_summary"]["server_count"] == 0

    specs = model_pricing.get_model_specs_map()
    agg = {
        "model_totals": {"carbon": 10, "argon": 4}, "model_tokens": {"carbon": 1000, "argon": 400},
        "model_cost": {"carbon": 50000, "argon": 20000}, "model_fore": {}, "s1_mod_steps": {}, "s1_mod_toks": {}, "s1_mod_cost": {},
    }
    rows = stats_metrics.build_model_comparison_rows(
        agg, {}, "2026-12-01", set(), False,
        canonical_keys=["carbon", "neon", "argon", "flash_3_8", "gpt_oss_120b"], specs=specs,
        short_labels={k: str(specs[k].get("short_label", k)) for k in specs},
        resolve_rate_epoch_fn=lambda _mk, _d, **_kw: {"input_micros": 1_000_000, "output_micros": 2_000_000}, bg_dir=tmp_path,
    )
    by_k = {r["model_key"]: r for r in rows}
    assert by_k["argon"]["deprecated"] is True and by_k["argon"]["sunset_date"] == "2026-11-30"
    assert by_k["argon"]["replacement_models"] == ["carbon", "neon"] and by_k["carbon"]["deprecated"] is False
    bundle = {"model_usage_vs_target": rows, "subagent_list": [], "project_hierarchy": {"top_projects": [], "idle_projects": []}}
    stats_recent.enrich_bundle_with_recent_windows(
        bundle, conv_cache={}, db_convs={}, ledger=None, full_live_cids=set(), tree_bundle={}, projects_map={},
        now_loc=datetime(2026, 12, 1, 12, 0, tzinfo=DISPLAY_TZ), tf="month", offset=0, target_pid="",
        parent_model_map={}, main_mk="carbon", main_switch_date="2026-12-01", agent_target_map={}, bg_dir=tmp_path,
    )
    kept = {r["model_key"] for r in bundle["model_usage_vs_target"]}
    assert {"carbon", "neon", "argon"} <= kept and "flash_3_8" not in kept and "gpt_oss_120b" not in kept

    monkeypatch.setattr(cfg, "AGY_BG_DIR", tmp_path)
    monkeypatch.setattr(web_routes, "AGY_BG_DIR", tmp_path)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "ok")
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    monkeypatch.setattr(web_routes, "_authorized_web_request", lambda h, **_kw: dict(h).get(b"x-nexus-passphrase") == b"ok")
    warm_drops = [{"ts": 1700000000 + i, "conv_id": f"c{i}", "hop": "provider_stream_reset"} for i in range(30)]
    warm = json.dumps({"period": {"key": "current_month"}, "error_summary": {
        "total_errors": 30, "total_calls": 100,
        "stream_drops": {"total": 30, "by_hop": {"provider_stream_reset": {"count": 30, "pct": 100.0}},
                         "waste_breakdown": {"zero_waste_pre_token": 10, "mid_stream_prefix_waste": 20}, "recent_drops": warm_drops},
        "canceled_interrupted": {"total": 4, "stop_or_abort": 3, "tool_failures": 1},
    }}).encode("utf-8")
    web_routes._stats_cache_put(web_routes._build_stats_cache_key("current_month", "", "", 0, "", "", True, False), warm, web_routes._STATS_CACHE_GEN)

    async def _probe() -> None:
        _, st401, _, b401 = await _call_asgi("/web/api/errors/drops")
        assert st401 == 401 and json.loads(b401)["locked"] is True
        _, st405, _, _ = await _call_asgi("/web/api/errors/drops", method="DELETE", headers=[(b"x-nexus-passphrase", b"ok")])
        assert st405 == 405
        _, st200, hdr200, b200 = await _call_asgi("/web/api/errors/drops", headers=[(b"x-nexus-passphrase", b"ok"), (b"accept-encoding", b"gzip")])
        assert st200 == 200 and hdr200.get("content-encoding") == "gzip"
        doc = json.loads(gzip.decompress(b200))
        assert doc["ok"] is True and doc["canceled_interrupted"]["total"] == 4
        sd = doc["stream_drops"]
        assert sd["total"] == 30 and "by_hop" in sd and "waste_breakdown" in sd and len(sd["recent_drops"]) == 25

    asyncio.run(_probe())


def test_v470_node_vm_kpi_formatting_and_pacer_curves(tmp_path: Path) -> None:
    """Verify short spans, heatmap day pluralization, USD formatting, 4-tile rules, NEAR LIMIT <20%, LiveQuota, and Burndown curves."""
    script = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}};
const mkEl = (id) => (elems[id] = elems[id] || {{
  id, innerHTML: "", textContent: "", style: {{}}, attrs: {{}}, dataset: {{}}, clientWidth: 640, clientHeight: 216,
  classList: {{ _s: new Set(), add(c){{this._s.add(c);}}, remove(c){{this._s.delete(c);}}, toggle(c,f){{f===undefined?(this._s.has(c)?this._s.delete(c):this._s.add(c)):(f?this._s.add(c):this._s.delete(c));}}, contains(c){{return this._s.has(c);}} }},
  setAttribute(k,v){{this.attrs[k]=String(v);}}, getAttribute(k){{return this.attrs[k]||null;}}, removeAttribute(k){{delete this.attrs[k];}},
  addEventListener(){{}}, querySelector: ()=>null, querySelectorAll: ()=>[], closest: ()=>null, contains: ()=>false,
}});
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, WeakSet, WeakMap,
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
  localStorage: {{ getItem: () => null, setItem() {{}} }}, sessionStorage: {{ getItem: () => null, setItem() {{}} }},
  innerWidth: 1280, location: {{ search: "", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState() {{}} }}, addEventListener() {{}}, removeEventListener() {{}}, dispatchEvent() {{}}, setTimeout, clearTimeout,
  document: {{ documentElement: {{ dataset: {{}}, setAttribute() {{}}, getAttribute: () => "white" }}, readyState: "complete", getElementById: mkEl, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}} }},
}};
ctx.window = ctx.globalThis = ctx;
["v9_state.js", "v9_spark_bars.js", "v9_caliper_bars.js", "v9_quota_cards.js", "v9_project_view.js", "v9_analytics.js", "v9_heatmap.js", "v9_pacer_math.js", "v9_burndown.js", "v9_demo_quota.js", "v9_live_quota.js"].forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx));
const V9 = ctx.AgyV9;
const mkHeat = (nAct) => Array.from({{ length: 7 }}, (_, i) => ({{ date: `2026-12-0${{i+1}}`, steps: i < nAct ? 10 : 0, tokens: 0, cost_usd: 0, in_window: true, future: false }}));
V9.Heatmap.renderHeatmap({{ period: {{ timeframe: "month" }}, heatmap_series: mkHeat(1) }});
const heat1 = mkEl("v9HeatSummary").textContent;
V9.Heatmap.renderHeatmap({{ period: {{ timeframe: "month" }}, heatmap_series: mkHeat(2) }});
const heat2 = mkEl("v9HeatSummary").textContent;
const bundle = {{
  period: {{ total_days: 30 }},
  kpis: {{ window_steps: 200, window_tool_calls: 600, window_tokens: 1000000, cached_input_tokens: 750000, uncached_input_tokens: 250000, window_cost_usd: 420, total_conversations: 6, active_days: 8 }},
  model_usage_vs_target: [{{ model_key: "carbon", label: "Gemini 4 Carbon", pool: "Google", pool_key: "google", actual_calls: 180, actual_pct: 90, target_pct: 90, est_tokens: 900000, est_cost_usd: 380 }}, {{ model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", pool: "Partner", pool_key: "claude", actual_calls: 20, actual_pct: 10, target_pct: 10, est_tokens: 100000, est_cost_usd: 40 }}],
  pool_split_recent: {{ live: true, "7d": {{ steps: {{ google_pct: 89.2, partner_pct: 10.8 }} }} }},
  gemini_api_budget: {{ configured: true, state: "OK", windows: {{ "5h": {{ limit_usd: 5, spent_usd: 1 }}, "7d": {{ limit_usd: 20, spent_usd: 4 }} }} }},
  quota_and_pools: {{
    active_tier_profile: "ultra-20x", active_mainchat_model: {{ model_key: "carbon", pool_key: "google", label: "Gemini 4 Carbon" }},
    live_quota: {{ state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 10 }},
    pools: {{
      google: {{ status: "HEALTHY", total_429_count: 0, bucket_5h: {{ remaining_pct: 22.0, elapsed_pct: 40, has_active_reset: true, reset_time: new Date(Date.now()+7200e3).toISOString() }}, bucket_weekly: {{ remaining_pct: 77.0, elapsed_pct: 30, has_active_reset: true, reset_time: new Date(Date.now()+86400e3).toISOString() }}, burn_5h: {{ steps: 50, tokens: 1000, cost_usd: 2 }}, burn_7d: {{ steps: 200, tokens: 5000, cost_usd: 20 }} }},
      claude: {{ status: "HEALTHY", total_429_count: 0, bucket_5h: {{ remaining_pct: 100, elapsed_pct: 0, has_active_reset: false }}, bucket_weekly: {{ remaining_pct: 10, elapsed_pct: 20, has_active_reset: true, reset_time: new Date(Date.now()+86400e3).toISOString() }}, burn_5h: {{ steps: 0, tokens: 0, cost_usd: 0 }}, burn_7d: {{ steps: 20, tokens: 500, cost_usd: 5 }} }},
    }},
  }},
  run_advisor: {{
    recommended_setup: {{ model: "Gemini 4 Carbon", pool: "Gemini IDE Pool", ide_mode: "Plan", why: "Google weekly remaining is 77% with healthy headroom." }},
    launch_card: "Tab 1 · Gemini 4 Carbon · Plan",
  }},
}};
V9.Analytics.renderKpiCards(bundle);
const kpiHtml = mkEl("v9KpiGrid").innerHTML;
const statusInactiveLow = V9.QuotaCards.computeOverallQuotaStatus(bundle).pillHtml;
bundle.quota_and_pools.pools.google.bucket_5h.remaining_pct = 19.5;
const statusActiveNear = V9.QuotaCards.computeOverallQuotaStatus(bundle).pillHtml;
V9.LiveQuota.render(bundle);
const lqHtml = mkEl("v9LiveQuotaCard").innerHTML;
const svgHost = {{ innerHTML: "" }};
const opt5 = V9.Burndown.buildPacerChartOption("5h", null, bundle, {{ metric: "steps", poolFilter: "all" }});
opt5.series = [{{ id: "g_5h_actual", lineStyle: {{ color: "#1D4ED8", width: 2, type: "solid" }}, z: 3, data: [[10, 95], [30, 88], [55, 75]] }}, {{ id: "g_5h_proj", lineStyle: {{ color: "#1D4ED8", width: 1.7, type: "dashed" }}, z: 2, data: [[55, 75], [100, 50]] }}];
V9.Burndown.renderPacerFallbackSvg(svgHost, "5h", opt5);
const trimmedFlat = V9.Burndown.sanitizeCurvePairs([[0, 100], [10, 100], [20, 100], [30, 92]]);
const keptAnchor = V9.Burndown.sanitizeCurvePairs([[0, 100], [12, 95]]);
const trimmedJump = V9.Burndown.sanitizeCurvePairs([[0, 100], [12, 95]], {{ earlyRefill: true }});
const projLowAvg = V9.Burndown.projectCurveTail([[1.0, 95.5], [2.0, 95.0]], 2, 168);
const projHighAvg = V9.Burndown.projectCurveTail([[1.0, 95.5], [2.0, 95.0]], 12, 168);
console.log(JSON.stringify({{
  shortSpan: V9.Analytics.formatShortSpan("2026-12-01", "2026-12-01"),
  heat1, heat2,
  usd: [V9.fmtUsd(150), V9.fmtUsd(150.4), V9.fmtUsd(1234.5), V9.fmtUsd(4.2)],
  bud: [V9.fmtBudgetUsd(4), V9.fmtBudgetUsd(4.29)],
  kpiHtml, statusInactiveLow, statusActiveNear, lqHtml, svg: svgHost.innerHTML,
  trimmedFlat, keptAnchor, trimmedJump, projLowExp: projLowAvg.expPct, projHighExp: projHighAvg.expPct,
}}));
"""
    out = _run_node(tmp_path, "v470_kpi_pacers.cjs", script)
    assert out["shortSpan"] == "Dec 1"
    assert "1 active day in window" in out["heat1"] and "2 active days in window" in out["heat2"]
    assert out["usd"] == ["$150", "$150.40", "$1,234.50", "$4.20"] and out["bud"] == ["$4", "$4.29"]
    assert "Live Pool Headroom" in out["kpiHtml"] and "Google 22% · Partner 10%" in out["kpiHtml"] and "Resets in " in out["kpiHtml"]
    assert "API Retail Equivalent" not in out["kpiHtml"]
    ide_tile = out["kpiHtml"].split('data-tile="use_in_ide"')[1]
    assert "Use in IDE" in ide_tile and "Launch Card" in ide_tile
    assert "Gemini 4 Carbon" in ide_tile and "Gemini IDE Pool" in ide_tile
    assert "Model &amp; Mode" in ide_tile and "Gemini 4 Carbon · Plan" in ide_tile and "Google 77% wk · Partner 10% wk" in ide_tile
    assert "Ultra" not in ide_tile
    assert out["statusInactiveLow"] == "LOW LEFT" and out["statusActiveNear"] == "NEAR LIMIT"
    lq = out["lqHtml"]
    panel_7d = lq.split('data-pacer-win="7d"')[1]
    head_7d, footer_7d = panel_7d.split('id="v9PacerStatus7d"')
    assert "v9-pacer-exp-chip" in head_7d and ("0% in " in head_7d or "Est " in head_7d) and "220 steps" in head_7d
    assert "% left" not in head_7d and "77% · " not in head_7d
    assert "v9-pacer-bar-row" in footer_7d and "77% · " in footer_7d and "10% · " in footer_7d and "$16 of $20" in footer_7d
    assert "v9-pacer-bar-row" in lq and ">100%<" in lq and "4w API:" not in lq and "v9-pacer-track" in lq and "100% left" not in lq and "77% left" not in lq
    for banned in ("Standby", "Paused", "Cold Start", "v9BudgetLimitsBtn"):
        assert banned not in lq
    assert "C" in out["svg"] and out["svg"].count("<circle") == 1
    assert out["trimmedFlat"] == [[20, 100], [30, 92]] and out["keptAnchor"] == [[0, 100], [12, 95]] and out["trimmedJump"] == [[12, 95]]
    assert 0 < out["projHighExp"] < out["projLowExp"] < 95


def _build_caret_tables_drawer_script() -> str:
    return f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, store = {{}};
const mkEl = (id, tag = "div") => (elems[id] = elems[id] || {{
  id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", open: false, hidden: false, disabled: false,
  style: {{}}, attrs: {{ id }}, dataset: {{}}, children: [], clientWidth: 680, clientHeight: 260,
  classList: {{ _s: new Set(), add(c){{this._s.add(c);}}, remove(c){{this._s.delete(c);}}, toggle(c,f){{f===undefined?(this._s.has(c)?this._s.delete(c):this._s.add(c)):(f?this._s.add(c):this._s.delete(c));}}, contains(c){{return this._s.has(c);}} }},
  _ev: {{}}, addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
  dispatchEvent(ev) {{ (this._ev[ev.type] || []).forEach((f) => f(ev)); }},
  setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }}, removeAttribute(k) {{ delete this.attrs[k]; }},
  appendChild(c) {{ this.children.push(c); if (c.id) elems[c.id] = c; return c; }},
  focus() {{ ctx.document.activeElement = this; }}, showModal() {{ this.open = true; }}, close() {{ this.open = false; this.dispatchEvent({{ type: "close" }}); }},
  getBoundingClientRect: () => ({{ top: 1800, bottom: 2000, height: 200 }}),
  closest: () => null, contains: () => false, querySelector: (s) => (s === "#v9DropsDrawerCloseBtn" ? elems.v9DropsDrawerCloseBtn || null : null), querySelectorAll: () => [],
}});
let ioCb = null;
class FakeIO {{ constructor(cb) {{ ioCb = cb; }} observe() {{}} unobserve() {{}} }}
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, WeakSet, WeakMap,
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }}, IntersectionObserver: FakeIO, innerWidth: 1280, innerHeight: 900,
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}} }},
  location: {{ search: "", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState() {{}} }}, addEventListener() {{}}, removeEventListener() {{}}, dispatchEvent() {{}}, setTimeout, clearTimeout,
  requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {{}},
  echarts: {{ init: (host) => ({{ getDom: () => host, isDisposed: () => false, getWidth: () => 680, getHeight: () => 260, resize() {{}}, on() {{}}, dispatchAction() {{}}, dispose() {{}}, setOption() {{}} }}) }},
  document: {{
    activeElement: null, body: mkEl("body", "body"), documentElement: {{ dataset: {{}}, setAttribute() {{}}, getAttribute: () => "white" }}, readyState: "complete",
    getElementById: (id) => (id === "v9DropsDrawer" ? (elems[id] || null) : (elems[id] || mkEl(id))),
    querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}}, createElement: (t) => mkEl(`dyn_${{t}}`, t),
  }},
}};
ctx.window = ctx.globalThis = ctx;
["v9_state.js", "v9_table_sort.js", "v9_spark_bars.js", "v9_caliper_bars.js", "v9_quota_cards.js", "v9_quota_caret.js", "v9_demo_quota.js", "v9_project_view.js", "v9_workload_tables.js", "v9_billing.js", "v9_errors_card.js", "v9_errors_drawer.js", "v9_charts.js", "v9_analytics.js"].forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx));
const V9 = ctx.AgyV9;
V9.saveModelCaretMode("lowest");
const caretSaved = V9.loadModelCaretMode(), bins = V9.DemoQuota.getQuotaBins(); V9.state.demoMode = true;
V9.QuotaCaret.setBinsForTest({{
  pools: {{
    google: {{ "7d": {{ daily_timeline: [{{ date: "2026-03-02", min_remaining_pct: 40, avg_remaining_pct: 45, sample_count: 2 }}, {{ date: "2026-03-03", min_remaining_pct: 35, avg_remaining_pct: 38, sample_count: 2 }}] }} }},
    claude: {{ "7d": {{ daily_timeline: [{{ date: "2026-03-02", min_remaining_pct: 90, avg_remaining_pct: 92, sample_count: 2 }}, {{ date: "2026-03-03", min_remaining_pct: 85, avg_remaining_pct: 88, sample_count: 2 }}] }} }},
  }},
}});
const b = {{
  period: {{ timeframe: "year", horizon_mode: "to_date", label: "2026" }},
  velocity_series: {{ dates: ["2026-01-01", "2026-03-02", "2026-03-03"], values: [0, 5, 8], token_values: [0, 50, 80], cost_values: [0, 1, 2] }},
  model_series: {{ dates: ["2026-01-01", "2026-03-02", "2026-03-03"], keys: ["carbon", "claude_sonnet_5_5"], layers: {{ carbon: [0, 4, 6], claude_sonnet_5_5: [0, 1, 2] }} }},
  subagent_series: {{ dates: ["2026-01-01", "2026-03-02", "2026-03-03"], keys: [], layers: {{}} }},
  project_hierarchy: {{ dates: ["2026-01-01", "2026-03-02", "2026-03-03"], top_projects: [{{ project_id: "p1", project_name: "Alpha", window_steps: 10, window_tokens: 100, window_cost_usd: 1.5, steps_series: [0, 5, 5], tokens_series: [0, 50, 50], cost_series: [0, 1, 0.5] }}], idle_projects: [] }},
  model_usage_vs_target: [{{ model_key: "carbon", label: "Gemini 4 Carbon", pool: "Google", pool_key: "google", actual_calls: 10, actual_pct: 80, target_pct: 90, est_tokens: 100, est_cost_usd: 1.0, deprecated: false }}, {{ model_key: "argon", label: "Gemini 4 Argon", pool: "Google", pool_key: "google", actual_calls: 2, actual_pct: 10, target_pct: 0, est_tokens: 20, est_cost_usd: 0.2, deprecated: true, sunset_date: "2026-11-30" }}, {{ model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", pool: "Partner", pool_key: "claude", actual_calls: 1, actual_pct: 10, target_pct: 10, est_tokens: 10, est_cost_usd: 0.3, deprecated: false }}],
  subagent_list: [{{ role: "hydrogen-surgeon", runs: 2, steps: 20, tokens: 200, est_cost_usd: 0.5, max_steps_per_run: 140, over_120_runs: 1, is_registered: true, is_inherited: true, dominant_model_key: "hydrogen", dominant_model_label: "Hydrogen 4 (inherit)" }}],
  billing_comparison: {{ active_profile: "ultra-20x", tiers: [{{ id: "ultra-20x", label: "Ultra 20x", monthly_usd: 199.99 }}, {{ id: "pro", label: "AI Pro", monthly_usd: 19.99, is_inactive: true, window_cost_usd: 0 }}] }},
  wire_telemetry: {{ recent_calls: [{{ tool: "ping", kb: 4.5, duration_ms: 12, under_20kb_budget: true }}], protocol_handshakes: {{ calls: 1, bytes: 400, total_servers: 1, total_tools: 3, total_schema_bytes: 410, total_schema_kb: 0.4, global_mcp_summary: {{ server_count: 1, tool_count: 3, schema_bytes: 410, schema_kb: 0.4 }}, workspace_mcp_summary: {{ server_count: 0, tool_count: 0, schema_bytes: 0, schema_kb: 0.0 }}, mcp_servers: [{{ server: "agy-nexus-mcp", scope: "global", tool_count: 3, tools_list_bytes: 410, schema_bytes: 410, schema_kb: 0.4 }}] }} }},
  error_summary: {{ total_errors: 2, total_calls: 20, success_rate_pct: 90.0, by_category: [{{ key: "timeout_stream_drop", count: 1 }}],
    stream_drops: {{ total: 1, by_hop: {{ ls_or_container_restart: {{ count: 1, pct: 100 }}, idle_stream_cliff_30_120s: {{ count: 0, pct: 0 }}, headless_launcher_cap_240s: {{ count: 0, pct: 0 }}, provider_stream_reset: {{ count: 0, pct: 0 }} }},
      waste_breakdown: {{ zero_waste_pre_token: 1, mid_stream_prefix_waste: 0, wasted_prompt_tokens: 0, wasted_output_tokens: 0 }},
      recent_drops: [{{ title: "<script>xss</script>", detail: "<img onerror=alert(1)>", hop: "ls_or_container_restart", waste_class: "zero_waste_pre_token", prompt_tokens: 500 }}] }},
    canceled_interrupted: {{ total: 2, stop_or_abort: 2, tool_failures: 0, recent: [] }} }},
}};
V9.state.bundle = b;
const hasApplyYtdTrim = "applyYtdTrim" in V9.Analytics;
const mOptAll = V9.Charts.renderModelChart(b);
V9.state.soloModel = "claude_sonnet_5_5";
const mOptPartner = V9.Charts.renderModelChart(b);
V9.state.soloModel = "";
const wireSmall = V9.Charts.renderWireChart(b), wireBig = V9.Charts.renderWireChart({{ wire_telemetry: {{ recent_calls: [{{ tool: "big", kb: 16.0, duration_ms: 20, under_20kb_budget: true }}] }} }});
["v9SecondaryPair", "v9BillingCard", "v9WireCard", "v9ErrorsCard", "v9HealthDrawer"].forEach((id) => mkEl(id));
V9.Analytics.renderAnalytics(b);
const deferredAttrBefore = elems.v9WireCard.getAttribute("data-v9-below-fold"), wireClientBefore = elems.v9WireClientHost.innerHTML;
ioCb([{{ isIntersecting: true, target: elems.v9WireCard }}, {{ isIntersecting: true, target: elems.v9SecondaryPair }}, {{ isIntersecting: true, target: elems.v9ErrorsCard }}, {{ isIntersecting: true, target: elems.v9HealthDrawer }}]);
const deferredAttrAfter = elems.v9WireCard.getAttribute("data-v9-below-fold"), wireClientAfter = elems.v9WireClientHost.innerHTML;
elems.v9WireClientHost.dispatchEvent({{ type: "click", target: {{ id: "v9WireShowAllBtn" }} }});
const wireClientExpanded = elems.v9WireClientHost.innerHTML;
const hasYtdTrimBtn = Boolean(elems.v9YtdTrimBtn && elems.v9YtdTrimBtn._v9YtdClick), cadenceDaily = elems.v9ModelCadenceTag.textContent;
V9.Analytics.syncCadenceTags({{ model_series: {{ resolution: "weekly", dates: [] }} }});
const cadenceWeekly = elems.v9ModelCadenceTag.textContent;
const modHtml = elems.v9ModelTableBody.innerHTML, subHtml = elems.v9SubagentTableBody.innerHTML, projHtml = elems.v9ProjTableWrap.innerHTML, billHtml = elems.v9BillingBody.innerHTML, errCardHtml = elems.v9ErrorsCard.innerHTML;
const trig = mkEl("v9OpenDropsDrawerBtn", "button"), dlg = V9.ErrorsDrawer.open({{ triggerEl: trig, bundle: b }});
const dlgHtml = dlg.innerHTML, dlgOpen = dlg.open;
dlg.dispatchEvent({{ type: "keydown", key: "Escape", preventDefault() {{}}, stopPropagation() {{}} }});
console.log(JSON.stringify({{
  caretSaved, storeCaret: store.nexus_v9_model_caret, hasDemoBins: Boolean(bins.pools.google["5h"] && bins.pools.claude["7d"]),
  rightYMax: mOptAll.yAxis[1]?.max, scatterSym: mOptAll.series[mOptAll.series.length - 1]?.symbol,
  scatterAll: mOptAll.series[mOptAll.series.length - 1]?.data, scatterPartner: mOptPartner.series[mOptPartner.series.length - 1]?.data,
  wireSmallMax: wireSmall.opt.yAxis.max, wireSmallCap: Boolean(wireSmall.opt.series[0].markLine),
  wireBigMax: wireBig.opt.yAxis.max, wireBigCap: Boolean(wireBig.opt.series[0].markLine),
  hasApplyYtdTrim, hasYtdTrimBtn, cadenceDaily, cadenceWeekly,
  deferredAttrBefore, deferredAttrAfter, wireClientBefore, wireClientAfter, wireClientExpanded, modHtml, subHtml, projHtml, billHtml, errCardHtml,
  dlgTag: dlg.tagName, dlgClosedBy: dlg.getAttribute("closedby"), dlgRole: dlg.getAttribute("role"), dlgAriaModal: dlg.getAttribute("aria-modal"),
  dlgOpenBeforeEsc: dlgOpen, dlgOpenAfterEsc: dlg.open, focusRestored: ctx.document.activeElement === trig, dlgHtml,
}}));
"""


def test_v470_node_vm_caret_ytd_trim_singleline_tables_and_drawer(tmp_path: Path) -> None:
    """Verify QuotaCaret, retired YTD trim absence, cadence tags, wire schemas/IO, single-line tables, Billing toggle, and ErrorsDrawer."""
    out = _run_node(tmp_path, "v470_caret_tables_drawer.cjs", _build_caret_tables_drawer_script())
    assert out["caretSaved"] == "lowest" and out["storeCaret"] == "lowest" and out["hasDemoBins"] is True
    assert out["rightYMax"] == 100 and out["scatterSym"].startswith("path://")
    assert out["scatterAll"] != out["scatterPartner"]
    assert out["wireSmallMax"] is None and out["wireSmallCap"] is False
    assert out["wireBigMax"] >= 22 and out["wireBigCap"] is True
    assert out["hasApplyYtdTrim"] is False and out["hasYtdTrimBtn"] is False
    assert out["cadenceDaily"] == "(Daily)" and out["cadenceWeekly"] == "(Weekly)"
    assert out["deferredAttrBefore"] == "1" and out["deferredAttrAfter"] is None
    assert out["wireClientBefore"] == "" and "Configured IDE MCP Servers" in out["wireClientAfter"] and "agy-nexus-mcp" in out["wireClientExpanded"]
    assert "Deprecated Models (1)" in out["modHtml"]
    assert "&gt;cap" in out["subHtml"] and ">inh<" in out["subHtml"]
    assert "v9-col-actions-sticky" in out["projHtml"] and "#fa-chart-line" in out["projHtml"] and "#fa-folder-open" in out["projHtml"]
    assert out["projHtml"].index("v9-table-legend-host") < out["projHtml"].index("v9-table-scroll")
    assert "v9-plan-compare-details" in out["billHtml"] and "v9-billing-toggle-btn" in out["billHtml"].split("v9-plan-compare-details", 1)[1] and "Inactive Tiers (1)" in out["billHtml"].split("v9-plan-compare-details", 1)[1]
    assert "v9OpenDropsDrawerBtn" in out["errCardHtml"] and "v9-err-summary-strip" in out["errCardHtml"] and "Canceled" in out["errCardHtml"]
    assert out["dlgTag"] == "DIALOG" and out["dlgClosedBy"] == "any" and out["dlgRole"] is None and out["dlgAriaModal"] is None
    assert out["dlgOpenBeforeEsc"] is True and out["dlgOpenAfterEsc"] is False and out["focusRestored"] is True
    for txt in ("LS / Container Restart", "Idle Stream Cliff", "Headless Cap (240s)", "Provider Stream Reset", "Canceled or Interrupted", "&lt;script&gt;xss&lt;/script&gt;", "&lt;img onerror=alert(1)&gt;"):
        assert txt in out["dlgHtml"]
    assert "<script>xss</script>" not in out["dlgHtml"]


def test_v470_css_html_pwa_parity_and_budgets() -> None:
    """Verify Checkpoint 3 CSS rules, Crisp Telemetry tag, <=500L/<=100L budgets, zero !important/emojis, and PWA_ASSETS."""
    shell_css = (V9_DIR / "v9_shell.css").read_text(encoding="utf-8")
    assert "@media (min-width: 820px)" in shell_css and "max-width: 819px" in shell_css
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert "Crisp Telemetry" in v9_html and "High-Contrast" in v9_html
    settings_css = (V9_DIR / "v9_settings.css").read_text(encoding="utf-8")
    assert "padding-block-end: max(3rem" in settings_css and "padding-inline: 0.75rem" in settings_css
    lq_css = (V9_DIR / "v9_live_quota.css").read_text(encoding="utf-8")
    assert "grid-template-columns: minmax(6.8rem, 8.8rem) minmax(3.25rem, 1fr) auto" in lq_css
    all_v9_css = "\n".join(p.read_text(encoding="utf-8") for p in V9_DIR.glob("*.css"))
    assert ".v9-pacer-track" in all_v9_css and ".v9-ytd-trim-btn" not in all_v9_css
    assert ".v9-pacer-track" not in v9_html and ".v9-ytd-trim-btn" not in v9_html
    tbl_css = (V9_DIR / "v9_tables_singleline.css").read_text(encoding="utf-8")
    for frag in ("height: 40px", "190px", "inline-size: 64px", "border-collapse: separate"):
        assert frag in tbl_css
    ed_css = (V9_DIR / "v9_errors_drawer.css").read_text(encoding="utf-8")
    ed_js = (V9_DIR / "v9_errors_drawer.js").read_text(encoding="utf-8")
    assert "overscroll-behavior: contain" in ed_css and 'closedby="any"' in v9_html and '"closedby", "any"' in ed_js

    new_assets = ("v9/v9_errors_drawer.css", "v9/v9_errors_drawer.js", "v9/v9_quota_caret.js", "v9/v9_tables_singleline.css", "v9/v9_workload_tables.js")
    for rel in new_assets:
        assert rel in web_routes.PWA_ASSETS and (WEB_DIR / rel).is_file(), f"Missing PWA asset: {rel}"

    cp3_py = {"wire_schemas.py", "stats_metrics.py", "stats_recent.py", "telemetry_scanner.py", "web_boot.py", "web_routes.py", "stream_drops.py", "error_telemetry.py"}
    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    for py_p in sorted((SRC_DIR / "agy_nexus").glob("*.py")):
        txt = py_p.read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 500, f"{py_p.name} > 500L"
        assert "quota pacing" not in txt.lower(), f"'quota pacing' in {py_p.name}"
        if py_p.name in cp3_py:
            assert not pictograph_re.search(txt), f"Pictograph in {py_p.name}"
            for node in ast.walk(ast.parse(txt)):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    assert ((node.end_lineno or node.lineno) - node.lineno + 1) <= 100, f"{py_p.name}:{node.name} > 100L"
    for web_p in [*V9_DIR.glob("*.js"), *V9_DIR.glob("*.css"), V9_DIR / "index.html"]:
        txt = web_p.read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 500, f"{web_p.name} > 500L"
        assert "quota pacing" not in txt.lower() and not pictograph_re.search(txt), f"Banned text in {web_p.name}"
        if web_p.suffix == ".css":
            assert "!important" not in txt, f"!important in {web_p.name}"
