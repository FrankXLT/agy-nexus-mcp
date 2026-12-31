"""tests/test_v471_polish.py — AGY-Nexus v4.7.1 Polish & Hardening Verification Suite."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
V9_DIR = REPO_ROOT / "web" / "v9"
for _p in (SRC_DIR, SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import check_model_drift as drift_mod  # noqa: E402
from agy_nexus import ascii_default, cost_ledger, error_telemetry, model_drift, model_pricing, stats_metrics, wire_schemas  # noqa: E402


def _run_node_v9(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    """Execute a Node VM harness preloading selected web/v9 modules with a lightweight DOM."""
    harness = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, cssVars = {{}}, store = {{}};
const mkEl = (id, tag = "div") => (elems[id] = elems[id] || {{
  id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", open: false, hidden: false, disabled: false,
  style: {{}}, attrs: {{ id }}, dataset: {{}}, children: [], clientWidth: 680, clientHeight: 240,
  classList: {{ _s: new Set(), add(c){{this._s.add(c);}}, remove(c){{this._s.delete(c);}}, toggle(c,f){{f===undefined?(this._s.has(c)?this._s.delete(c):this._s.add(c)):(f?this._s.add(c):this._s.delete(c));}}, contains(c){{return this._s.has(c);}} }},
  _ev: {{}}, addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
  dispatchEvent(ev) {{ (this._ev[ev.type] || []).forEach((f) => f(ev)); }},
  setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }}, removeAttribute(k) {{ delete this.attrs[k]; }},
  closest: () => null, contains: () => false, querySelector: () => null, querySelectorAll: () => [],
}});
const docEl = {{ dataset: {{ theme: "white" }}, setAttribute(k, v) {{ if (k === "data-theme") this.dataset.theme = String(v); }}, getAttribute(k) {{ return k === "data-theme" ? this.dataset.theme : null; }} }};
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, WeakSet, WeakMap,
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
  getComputedStyle: () => ({{ getPropertyValue: (n) => cssVars[n] || "" }}),
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}} }},
  innerWidth: 1280, innerHeight: 900,
  location: {{ search: "", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState() {{}} }}, addEventListener() {{}}, removeEventListener() {{}}, dispatchEvent() {{}},
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {{}},
  document: {{
    documentElement: docEl, readyState: "complete", body: mkEl("body", "body"),
    getElementById: mkEl, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}},
    createElement: (t) => mkEl(`dyn_${{t}}`, t),
  }},
}};
ctx.window = ctx.globalThis = ctx;
{json.dumps(files)}.forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx));
const V9 = ctx.AgyV9;
{body}
"""
    target = tmp_path / name
    target.write_text(harness, encoding="utf-8")
    proc = subprocess.run(["node", str(target)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node probe failed ({name}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v471_drift_filter_and_readonly_sidecar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify sunset exclusion, Dec 1+ lagging carbon $2/$10 suppression, active drift, and read-only sidecar filtering."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(drift_mod, "probe_or_read_quota_snapshot", lambda *_a, **_k: {
        "is_fresh": True, "source": "cache",
        "client_model_configs": [
            {"label": "Argon", "modelOrAlias": {"model": "gemini-4-argon-unmapped"}},
            {"label": "Flash 3.8", "modelOrAlias": {"model": "gemini-3.8-flash-unmapped"}},
            {"label": "GPT-OSS", "modelOrAlias": {"model": "gpt-oss-120b-unmapped"}},
            {"label": "Carbon", "modelOrAlias": {"model": "MODEL_PLACEHOLDER_M427"}},
        ],
    })

    def _fake_http(url: str, **_kw: Any) -> tuple[bool, Any, str]:
        if "generativelanguage" in url:
            return True, {"models": [{"name": "models/gemini-3.8-flash-unmapped"}, {"name": "models/gemini-4-argon-unmapped"}]}, ""
        if "models.dev" in url:
            return True, {
                "google": {"models": {
                    "gemini-4-carbon": {"cost": {"input": 2.0, "output": 10.0}},
                    "gemini-4-argon": {"cost": {"input": 99.0, "output": 199.0}},
                    "gemini-3.8-flash": {"cost": {"input": 99.0, "output": 199.0}},
                }},
                "openai": {"models": {"gpt-oss-120b": {"cost": {"input": 9.0, "output": 9.0}}}},
                "anthropic": {"models": {"claude-opus-5-5": {"cost": {"input": 4.0, "output": 20.0}}}},
            }, ""
        return True, {"gemini-4-carbon": {}, "gemini-3.8-flash": {}}, ""

    class _Dec1DT(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> "_Dec1DT":
            return cls(2026, 12, 1, 6, 45, tzinfo=tz or timezone.utc)

    monkeypatch.setattr(drift_mod, "_http_get_json", _fake_http)
    monkeypatch.setattr(drift_mod, "datetime", _Dec1DT)

    rep_ok = drift_mod.run_drift_check(bg_dir=tmp_path)
    assert rep_ok["status"] == "OK" and rep_ok["drift_count"] == 0 and rep_ok["findings"] == []
    assert rep_ok["sources"]["models_dev"]["lagging_public_rates"] == 1

    # Carbon $5/$25 OR active claude_opus_5_5 delta must still flag RATE_DRIFT
    monkeypatch.setattr(drift_mod, "_http_get_json", lambda url, **_k: (
        (True, {"google": {"models": {"gemini-4-carbon": {"cost": {"input": 5.0, "output": 25.0}}}}}, "")
        if "models.dev" in url else _fake_http(url)
    ))
    rep_carb = drift_mod.run_drift_check(bg_dir=tmp_path)
    assert rep_carb["status"] == "DRIFT_DETECTED" and rep_carb["drift_count"] == 1
    assert rep_carb["findings"][0]["type"] == "RATE_DRIFT" and "carbon" in rep_carb["findings"][0]["model"]

    monkeypatch.setattr(drift_mod, "_http_get_json", lambda url, **_k: (
        (True, {"google": {"models": {"gemini-4-carbon": {"cost": {"input": 2.0, "output": 10.0}}}},
                "anthropic": {"models": {"claude-opus-5-5": {"cost": {"input": 6.0, "output": 30.0}}}}}, "")
        if "models.dev" in url else _fake_http(url)
    ))
    rep_opus = drift_mod.run_drift_check(bg_dir=tmp_path)
    assert rep_opus["status"] == "DRIFT_DETECTED" and rep_opus["drift_count"] == 1
    assert rep_opus["findings"][0]["type"] == "RATE_DRIFT" and "claude_opus_5_5" in rep_opus["findings"][0]["model"]

    # Stale sidecar JSON is filtered read-only without mutating disk
    sidecar = tmp_path / "model_drift_status.json"
    stale_payload = {
        "status": "DRIFT_DETECTED", "checked_at": "2026-12-01T01:45:00+00:00", "drift_count": 4,
        "summary": "4 drift finding(s)", "findings": [
            {"type": "RATE_DRIFT", "model": "argon", "detail": "sunset argon"},
            {"type": "RATE_DRIFT", "model": "flash_3_8", "detail": "sunset flash"},
            {"type": "RATE_DRIFT", "model": "gpt_oss_120b", "detail": "sunset gpt"},
            {"type": "RATE_DRIFT", "model": "carbon (gemini-4-carbon)", "detail": "Catalog $4.00/$20.00 vs models.dev $2.00/$10.00"},
        ],
    }
    raw_disk = json.dumps(stale_payload)
    sidecar.write_text(raw_disk, encoding="utf-8")
    mtime_before = sidecar.stat().st_mtime_ns
    read_ok = cost_ledger.read_model_drift_status(tmp_path)
    assert read_ok["status"] == "OK" and read_ok["drift_count"] == 0 and read_ok["findings"] == []
    assert sidecar.read_text(encoding="utf-8") == raw_disk and sidecar.stat().st_mtime_ns == mtime_before


def test_v471_drift_active_non_sunset_and_detail_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify gemini-4-flash/gpt-5 are not sunset-suppressed and free-text detail 'argon' keeps active findings."""
    assert model_drift.is_sunset_identifier("gemini-4-flash", "2026-12-01") is False
    assert model_drift.is_sunset_identifier("gpt-5", "2026-12-01") is False
    assert model_drift.is_sunset_identifier("gemini-4-argon", "2026-12-01") is True

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(drift_mod, "probe_or_read_quota_snapshot", lambda *_a, **_k: {
        "is_fresh": True, "source": "cache",
        "client_model_configs": [
            {"label": "Gemini 4 Flash", "modelOrAlias": {"model": "gemini-4-flash"}},
            {"label": "GPT-5", "modelOrAlias": {"model": "gpt-5"}},
        ],
    })
    monkeypatch.setattr(drift_mod, "_http_get_json", lambda url, **_k: (
        (True, {"models": [{"name": "models/gemini-4-flash"}]}, "")
        if "generativelanguage" in url else (False, None, "offline")
    ))
    rep = drift_mod.run_drift_check(bg_dir=tmp_path)
    assert rep["status"] == "DRIFT_DETECTED"
    assert {(f["source"], f["model"]) for f in rep["findings"]} == {
        ("antigravity_ls", "gemini-4-flash"), ("antigravity_ls", "gpt-5"), ("gemini_api", "gemini-4-flash"),
    }

    kept = model_drift.filter_drift_findings([
        {"type": "NEW_API_MODEL", "model": "gemini-4-flash", "detail": "argon"},
        {"type": "UNKNOWN_MODEL_ID", "model": "custom-new-id", "detail": "argon"},
    ], "2026-12-01")
    assert [f["model"] for f in kept] == ["gemini-4-flash", "custom-new-id"]


def test_v471_wire_schemas_enabled_only_and_dedup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify enabled-only MCP schema footprint filtering, alias dedup, symlink confinement, and AGY_CONFIG_DIR precedence."""
    data_dir = tmp_path / "data"
    cfg_dir = tmp_path / "config"
    mcp_dir = data_dir / "mcp"
    data_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "plugins" / "gemini-api").mkdir(parents=True)
    (cfg_dir / "plugins" / "gemini-api" / "mcp_config.json").write_text(json.dumps({"mcpServers": {"gemini-api-docs": {}}}), encoding="utf-8")
    (cfg_dir / "config.json").write_text(json.dumps({"plugins": {
        "data-agent-kit-plugin": {"enabled": False}, "science": {"enabled": False}, "gemini-api": {"enabled": True},
    }}), encoding="utf-8")
    (data_dir / "mcp_config.json").write_text(json.dumps({"mcpServers": {"agy-nexus-mcp": {"enabled": True}, "manual-off": {"enabled": False}}}), encoding="utf-8")

    for srv, sz in (("data-agent-kit-plugin", 400), ("data-agent-kit-plugin_helper", 400), ("science", 500),
                    ("manual-off", 300), ("agy-nexus-mcp", 800), ("gemini-api_gemini-api-docs", 600), ("gemini-api-docs", 600)):
        sd = mcp_dir / srv
        sd.mkdir(parents=True)
        (sd / "tool.json").write_text("x" * sz, encoding="utf-8")

    sc = wire_schemas.collect_mcp_server_schemas(data_dir=data_dir, include_live_local=False)
    names = [r["server"] for r in sc["servers"]]
    assert sc["source_filter"] == "enabled_only" and sc["disabled_excluded"] == 5
    assert "data-agent-kit-plugin" not in names and "data-agent-kit-plugin_helper" not in names
    assert "science" not in names and "manual-off" not in names
    assert "agy-nexus-mcp" in names and len([n for n in names if "gemini-api" in n]) == 1

    # AGY_CONFIG_DIR override takes precedence over adjacent config/config.json
    ov_cfg = tmp_path / "override_cfg"
    ov_cfg.mkdir(parents=True)
    (ov_cfg / "config.json").write_text(json.dumps({"plugins": {"science": {"enabled": True}, "gemini-api": {"enabled": False}}}), encoding="utf-8")
    monkeypatch.setenv("AGY_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGY_CONFIG_DIR", str(ov_cfg))
    ov = wire_schemas.collect_mcp_server_schemas(data_dir=data_dir, include_live_local=False)
    ov_names = {r["server"] for r in ov["servers"]}
    assert "science" in ov_names and "gemini-api-docs" not in ov_names and "gemini-api_gemini-api-docs" not in ov_names

    # Missing config files keep unfiltered behavior; escaped symlinks and traversal/. manifests are rejected
    bare_data, outside_mcp = tmp_path / "bare" / "data", tmp_path / "outside_mcp.json"
    outside_mcp.write_text(json.dumps({"mcpServers": {"data-agent-kit-plugin": {"enabled": True}}}), encoding="utf-8")
    for srv in ("data-agent-kit-plugin", "science", "gemini-api-docs"):
        sd = bare_data / "mcp" / srv
        sd.mkdir(parents=True)
        (sd / "tool.json").write_text("x" * 200, encoding="utf-8")
    (bare_data / "mcp_config.json").symlink_to(outside_mcp)
    unfilt = wire_schemas.collect_mcp_server_schemas(data_dir=bare_data, include_live_local=False)
    assert unfilt["source_filter"] == "unfiltered" and unfilt["disabled_excluded"] == 0
    assert {r["server"] for r in unfilt["servers"]} == {"data-agent-kit-plugin", "science", "gemini-api-docs"}

    (cfg_dir / "plugins" / "mcp_config.json").write_text(json.dumps({"mcpServers": {"dot-srv": {}}}), encoding="utf-8")
    (tmp_path / "esc_plug").mkdir()
    (tmp_path / "esc_plug" / "mcp_config.json").write_text(json.dumps({"mcpServers": {"esc-srv": {}}}), encoding="utf-8")
    (cfg_dir / "plugins" / "esc-plug").symlink_to(tmp_path / "esc_plug")
    (cfg_dir / "plugins" / "link-cfg").mkdir()
    (cfg_dir / "plugins" / "link-cfg" / "mcp_config.json").symlink_to(outside_mcp)
    for bad_p in (".", "../config", "esc-plug", "link-cfg"):
        assert wire_schemas._load_plugin_mcp_servers(cfg_dir / "plugins", bad_p) == set()


def test_v471_error_telemetry_and_vendor_family(tmp_path: Path) -> None:
    """Verify bare 'budget' comment classification vs BUDGET_LOW/401/403 and vendor_family output."""
    assert error_telemetry.classify_error_category("", "user canceled while checking budget") == "canceled_interrupted"
    assert error_telemetry.classify_error_category("user canceled while checking budget", "") == "canceled_interrupted"
    assert error_telemetry.classify_error_category("", "BUDGET_LOW") == "auth_budget_offline"
    assert error_telemetry.classify_error_category("", "Gemini API Budget headroom below $1") == "auth_budget_offline"
    assert error_telemetry.classify_error_category("401", "Unauthorized") == "auth_budget_offline"
    assert error_telemetry.classify_error_category("401", "token limit exceeded") == "auth_budget_offline"
    assert error_telemetry.classify_error_category("403", "Permission denied") == "auth_budget_offline"

    specs = model_pricing.get_model_specs_map()
    agg = {"model_totals": {"carbon": 10, "claude_opus_5_5": 5}, "model_tokens": {"carbon": 1000, "claude_opus_5_5": 500},
           "model_cost": {"carbon": 1000, "claude_opus_5_5": 500}, "model_fore": {}, "s1_mod_steps": {}, "s1_mod_toks": {}, "s1_mod_cost": {}}
    rows = stats_metrics.build_model_comparison_rows(
        agg, {}, "2026-12-01", set(), False,
        canonical_keys=["carbon", "neon", "hydrogen", "claude_opus_5_5", "claude_sonnet_5_5", "gpt_oss_120b"],
        specs=specs, short_labels={k: str(specs[k].get("short_label", k)) for k in specs},
        resolve_rate_epoch_fn=lambda _mk, _d, **_kw: {"input_micros": 1_000_000, "output_micros": 2_000_000}, bg_dir=tmp_path)
    vf = {r["model_key"]: r["vendor_family"] for r in rows}
    assert vf == {"carbon": "google", "neon": "google", "hydrogen": "google", "claude_opus_5_5": "partner", "claude_sonnet_5_5": "partner", "gpt_oss_120b": "partner"}


def test_v471_calibrator_active_pool_python_and_node(tmp_path: Path) -> None:
    """Verify ascii_default.summarize_calibrator factual quota % left and V9.Billing clean billing surface."""
    calibrator = {"fleet_session_averages": {"avg_steps": 120.0, "avg_touched_files": 4.0, "avg_diff_lines": 80.0}, "quota_projection": {"windows": {
        "google.5h": {"pool": "google", "window": "5h", "calibration_status": "CALIBRATED", "remaining_pct": 90.0},
        "google.weekly": {"pool": "google", "window": "weekly", "calibration_status": "CALIBRATED", "remaining_pct": 77.0},
        "partner.5h": {"pool": "partner", "window": "5h", "calibration_status": "CALIBRATED", "remaining_pct": 95.0},
        "partner.weekly": {"pool": "partner", "window": "weekly", "calibration_status": "CALIBRATED", "remaining_pct": 88.0},
    }}}
    q_google = {"active_mainchat_model": {"model_key": "carbon", "pool_key": "google"}}
    q_partner = {"active_mainchat_model": {"model_key": "claude_sonnet_5_5", "pool_key": "claude"}}

    s_g = ascii_default.summarize_calibrator(calibrator, q_google)
    s_p = ascii_default.summarize_calibrator(calibrator, q_partner)
    assert s_g is not None and s_g["window_key"] == "google.weekly" and s_g["rem_pct"] == 77.0 and s_g["window_label"] == "Google weekly"
    assert s_g["quota_label"] == "Google weekly 77% left"
    assert s_p is not None and s_p["pool_key"] == "partner" and s_p["window_key"] == "partner.weekly" and s_p["rem_pct"] == 88.0 and s_p["window_label"] == "Partner weekly"
    assert s_p["quota_label"] == "Partner weekly 88% left"

    out = _run_node_v9(tmp_path, "v471_calibrator.cjs", ["v9_state.js", "v9_billing.js", "v9_billing_math.js", "v9_billing_client.js"], """
const hasResolveCalibrator = typeof V9.Billing.resolveCalibratorSummary === "function";
const billBundle = {
  period: { timeframe: "month", horizon_mode: "to_date" },
  kpis: { active_days: 3, window_cost_usd: 320 },
  quota_and_pools: { active_tier_profile: "ultra-20x" },
  billing_comparison: { active_profile: "ultra-20x", current_usage_usd: 320, tiers: [{ id: "google_ai_ultra_20x", label: "Google AI Ultra (20x)", monthly_usd: 199.99, is_current_plan: true }] },
};
V9.Billing.renderBillingCard(billBundle);
V9.BillingClient.render(billBundle);
console.log(JSON.stringify({ hasResolveCalibrator, billHtml: mkEl("v9BillingBody").innerHTML, billKpiHtml: mkEl("v9BillingKpiGrid").innerHTML }));
""")
    assert out["hasResolveCalibrator"] is False
    assert "v9-billing-table" in out["billHtml"] and "v9-tier-cur-pill" in out["billHtml"] and "Google AI Ultra (20x)" in out["billHtml"]
    assert "v9-billing-status-bar" not in out["billHtml"] and "Net Savings:" not in out["billHtml"]
    assert "MTD Net Savings" in out["billKpiHtml"] and "MTD Actual Spend" in out["billKpiHtml"]
    assert "Local Calibrator" not in out["billHtml"] and "clean sess left" not in out["billHtml"]


def test_v471_node_colors_caret_halo_workload_table_and_span(tmp_path: Path) -> None:
    """Verify V9.getModelColor tokens, QuotaCaret 2px cardBg halos, Model 5-col Workload table & QTD span legends."""
    body = """
Object.assign(cssVars, {
  "--v9-g-1": "VAR_G1", "--v9-g-2": "VAR_G2", "--v9-g-3": "VAR_G3",
  "--v9-p-1": "VAR_P1", "--v9-p-2": "VAR_P2", "--v9-sunset-muted": "VAR_SUNSET",
  "--v9-series-3": "VAR_S3_ARGON", "--v9-series-5": "VAR_S5_HYDROGEN", "--v9-series-6": "VAR_S6_FLASH", "--v9-pool-api": "VAR_API",
});
const colors = {
  carbon: V9.getModelColor("carbon"), neon: V9.getModelColor("neon"), helium: V9.getModelColor("helium"), hydrogen: V9.getModelColor("hydrogen"),
  opus: V9.getModelColor("claude_opus_5_5"), sonnet: V9.getModelColor("claude_sonnet_5_5"),
  argon: V9.getModelColor("argon"), flash: V9.getModelColor("flash_3_8"), gpt: V9.getModelColor("gpt_oss_120b"),
  depObj: V9.getModelColor({ model_key: "custom_x", is_deprecated: true }), depLegacy: V9.getModelColor({ key: "legacy_2_5", deprecated: true }),
};
const bins = { pools: { google: { "7d": { time_bins: [{ date: "2026-12-01", avg_remaining_pct: 82, min_remaining_pct: 80, sample_count: 2 }] } } } };
docEl.dataset.theme = "white"; cssVars["--bg-surface"] = "#FAFAFA";
const ovLight = V9.QuotaCaret.buildChartOverlay(["2026-12-01"], { cardBg: "#FAFAFA" }, { binsPayload: bins, soloModel: "carbon" });
docEl.dataset.theme = "dark"; cssVars["--bg-surface"] = "#0F1624";
const ovDark = V9.QuotaCaret.buildChartOverlay(["2026-12-01"], { cardBg: "#0F1624" }, { binsPayload: bins, soloModel: "carbon" });

const thead = { innerHTML: "", dataset: {}, querySelector: () => null, querySelectorAll: () => [], rows: [] };
const modelTable = { tHead: thead, dataset: {}, addEventListener() {} };
const tbody = mkEl("v9ModelTableBody", "tbody");
tbody.closest = (sel) => (sel === "table" ? modelTable : null);
const bundle = {
  period: { timeframe: "quarter", horizon_mode: "to_date" },
  model_series: { dates: ["2026-12-01"], keys: ["carbon", "neon", "hydrogen", "claude_opus_5_5", "claude_sonnet_5_5", "argon"], layers: { carbon: [10], neon: [5], hydrogen: [4], claude_opus_5_5: [3], claude_sonnet_5_5: [2], argon: [1] } },
  model_usage_vs_target: [
    { model_key: "carbon", label: "Gemini 4 Carbon", pool: "Google", pool_key: "google", vendor_family: "google", actual_calls: 10, actual_pct: 40, target_pct: 40, est_tokens: 1000, est_cost_usd: 1.0, rate_label: "$4/$20", last_5h: { steps_pct: 40 }, last_7d: { steps_pct: 40 } },
    { model_key: "neon", label: "Gemini 4 Neon", pool: "Google", pool_key: "google", vendor_family: "google", actual_calls: 5, actual_pct: 20, target_pct: 20, est_tokens: 500, est_cost_usd: 0.5, rate_label: "$2/$10" },
    { model_key: "hydrogen", label: "Gemini 4 Hydrogen", pool: "Google", pool_key: "google", vendor_family: "google", actual_calls: 4, actual_pct: 16, target_pct: 20, est_tokens: 400, est_cost_usd: 0.4, rate_label: "$1/$5" },
    { model_key: "claude_opus_5_5", label: "Claude Opus 5.5", pool: "Partner", pool_key: "claude", vendor_family: "partner", actual_calls: 3, actual_pct: 12, target_pct: 10, est_tokens: 300, est_cost_usd: 0.6, rate_label: "$4/$20" },
    { model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", pool: "Partner", pool_key: "claude", vendor_family: "partner", actual_calls: 2, actual_pct: 8, target_pct: 10, est_tokens: 200, est_cost_usd: 0.3, rate_label: "$3/$15" },
    { model_key: "argon", label: "Gemini 4 Argon", pool: "Google", pool_key: "google", vendor_family: "google", actual_calls: 1, actual_pct: 4, target_pct: 0, est_tokens: 100, est_cost_usd: 0.1, rate_label: "$4/$20", deprecated: true },
  ],
};
const chartOpt = V9.Charts.renderModelChart(bundle);
V9.WorkloadTables.renderModelSection(bundle);
const caliperHtml = V9.CaliperBars.renderCaliperShareBar({ sharePct: 40, targetPct: 40, last5hPct: 35, last7dPct: 30, color: "#3B82F6", bundle });
console.log(JSON.stringify({
  colors, chartCols: chartOpt.series.map((s) => s.itemStyle.color),
  ovLight: { bw: ovLight.scatterSeries.itemStyle.borderWidth, bc: ovLight.scatterSeries.itemStyle.borderColor, ebw: ovLight.scatterSeries.emphasis.itemStyle.borderWidth, ebc: ovLight.scatterSeries.emphasis.itemStyle.borderColor },
  ovDark: { bw: ovDark.scatterSeries.itemStyle.borderWidth, bc: ovDark.scatterSeries.itemStyle.borderColor, ebw: ovDark.scatterSeries.emphasis.itemStyle.borderWidth, ebc: ovDark.scatterSeries.emphasis.itemStyle.borderColor },
  theadHtml: thead.innerHTML, tbodyHtml: tbody.innerHTML, legendHtml: mkEl("v9ModelTableLegend").innerHTML, caliperHtml,
}));
"""
    files = ["v9_state.js", "v9_ui_shared.js", "v9_table_sort.js", "v9_spark_bars.js", "v9_caliper_bars.js", "v9_opposing_caliper.js", "v9_quota_caret.js", "v9_workload_tables.js", "v9_charts.js", "v9_analytics.js"]
    out = _run_node_v9(tmp_path, "v471_colors_tables.cjs", files, body)
    c = out["colors"]
    assert c["carbon"] == "VAR_G1" and c["neon"] == "VAR_G2" and c["helium"] == "VAR_G3" and c["hydrogen"] == "VAR_S5_HYDROGEN"
    assert c["opus"] == "VAR_P1" and c["sonnet"] == "VAR_P2"
    assert c["argon"] == "VAR_S3_ARGON" and c["flash"] == "VAR_S6_FLASH" and c["gpt"] == "VAR_API"
    assert c["depObj"] == "rgba(15, 23, 42, 0.10)" and c["depLegacy"] == "rgba(15, 23, 42, 0.10)"
    assert "VAR_S3_ARGON" not in out["chartCols"] and "VAR_S6_FLASH" not in out["chartCols"]
    assert out["ovLight"] == {"bw": 1, "bc": "#FAFAFA", "ebw": 1, "ebc": "#FAFAFA"}
    assert out["ovDark"] == {"bw": 1, "bc": "#0F1624", "ebw": 1, "ebc": "#0F1624"}

    clean_thead = re.sub(r'<span class="v9-th-scale">.*?</span>', "", out["theadHtml"])
    headers = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r'<span class="v9-th-lbl">(.*?)</span>', clean_thead)]
    assert headers == ["Model", "Tok / Step", "Tokens", "Steps", "Tok %", "Step %", "Calls", "Errors"]
    assert "· 0–50%" not in out["theadHtml"]
    dep_row = re.search(r'<tr[^>]*class="v9-opp-dep-row[^"]*"[^>]*>(.*?)</tr>', out["tbodyHtml"], re.S)
    assert dep_row is not None and "colspan" not in dep_row.group(1)
    assert "Deprecated (1)" in dep_row.group(1)
    assert len(re.findall(r"<td\b", dep_row.group(1))) == 8
    assert "Window Tok / Step" in out["legendHtml"]
    assert 'title="QTD: 40.0%' in out["caliperHtml"] and "Window:" not in out["caliperHtml"]


def test_v471_node_live_quota_burndown_kpi_billing_analytics_and_errors(tmp_path: Path) -> None:
    """Verify LiveQuota bars/100%, 36h blend, KPI tiles, NEAR LIMIT, Billing cadence/pill, Analytics, and ErrorsCard."""
    body = """
const lqBundle = {
  period: { timeframe: "month", horizon_mode: "to_date", total_days: 1, start_date: "2026-12-01", end_date: "2026-12-01", active_days: 1 },
  kpis: { window_steps: 120, window_tool_calls: 300, window_tokens: 500000, cached_input_tokens: 400000, uncached_input_tokens: 100000, window_cost_usd: 400.0, total_conversations: 4, active_days: 1 },
  model_usage_vs_target: [{ model_key: "carbon", label: "Gemini 4 Carbon", pool: "Google", pool_key: "google", actual_calls: 90, actual_pct: 90, target_pct: 90, est_tokens: 450000, est_cost_usd: 360 }],
  pool_split_recent: { live: true, "7d": { steps: { google_pct: 89.2, partner_pct: 10.8 } } },
  quota_and_pools: {
    active_tier_profile: "ultra-20x", active_mainchat_model: { model_key: "carbon", pool_key: "google", label: "Gemini 4 Carbon" },
    live_quota: { state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 5 },
    pools: {
      google: { status: "COOLDOWN_429", total_429_count: 0, bucket_5h: { remaining_pct: 100, elapsed_pct: 0, has_active_reset: false, early_refill_detected: true }, bucket_weekly: { remaining_pct: 77, elapsed_pct: 20, has_active_reset: true, reset_time: new Date(Date.now()+86400e3).toISOString() }, burn_5h: { steps: 0, tokens: 0, cost_usd: 0 }, burn_7d: { steps: 120, tokens: 500000, cost_usd: 400 } },
      claude: { status: "HEALTHY", total_429_count: 0, bucket_5h: { remaining_pct: 100, elapsed_pct: 0, has_active_reset: false }, bucket_weekly: { remaining_pct: 10, elapsed_pct: 10, has_active_reset: true, reset_time: new Date(Date.now()+86400e3).toISOString() }, burn_5h: { steps: 0, tokens: 0, cost_usd: 0 }, burn_7d: { steps: 0, tokens: 0, cost_usd: 0 } },
    },
  },
  billing_comparison: { active_profile: "ultra-20x", tiers: [{ id: "google_ai_ultra_20x", label: "Google AI Ultra (20x)", monthly_usd: 199.99, value_multiplier: 2.0 }] },
  hourly_whiskers: { hours: ["00h", "01h"], has_last_24h: true, active_days_count: 1, steps: [{ active_days: 1, min: 10, avg: 10, max: 10, last_24h: 10 }, { active_days: 0, min: 0, avg: 0, max: 0, last_24h: 0 }] },
  wire_telemetry: { recent_calls: [], total_recorded_calls: 0, protocol_handshakes: { calls: 1, bytes: 1200, total_servers: 1, total_tools: 4, total_schema_tokens: 300, total_schema_kb: 1.2, schema_servers: [{ server: "agy-nexus-mcp", tool_count: 4, schema_tokens: 300, schema_kb: 1.2 }] } },
  error_summary: { total_errors: 2, total_calls: 100, success_rate_pct: 98.0, by_category: [{ key: "timeout_stream_drop", count: 2, pct_of_calls: 2.0, sources: ["ide"], last_seen_ts: Date.now()/1000 }], stream_drops: { total: 2, by_hop: {} }, daily_stacked: [] },
  run_advisor: {
    recommended_setup: { model: "Gemini 4 Carbon", pool: "Gemini IDE Pool", ide_mode: "Plan", why: "Gemini IDE Pool weekly remaining is 77% with healthy headroom." },
    launch_card: "Tab 1 · Gemini 4 Carbon · Plan",
  },
};
V9.LiveQuota.render(lqBundle);
const lqHtml = mkEl("v9LiveQuotaCard").innerHTML;
V9.Analytics.renderKpiCards(lqBundle);
const kpiHtml = mkEl("v9KpiGrid").innerHTML;
const stInactive10 = V9.QuotaCards.computeOverallQuotaStatus(lqBundle).pillHtml;
lqBundle.quota_and_pools.pools.google.bucket_5h.remaining_pct = 22;
const stActive22 = V9.QuotaCards.computeOverallQuotaStatus(lqBundle).pillHtml;
lqBundle.quota_and_pools.pools.google.bucket_5h.remaining_pct = 19.5;
const stActive19 = V9.QuotaCards.computeOverallQuotaStatus(lqBundle).pillHtml;

const blend12 = V9.Burndown.projectCurveTail([[0, 100], [(12 / 168) * 100, 92]], null, 168);
const blendGentle = V9.Burndown.projectCurveTail([[0, 100], [(12 / 168) * 100, 96]], 14, 168, { calibrated: false });

const cadToday = V9.Billing.buildCadenceWhiskerOption(lqBundle, "steps", { text: "#000", sub: "#333", muted: "#666", spine: "#ccc", grid: "#eee", surface: "#fff", elev: "#f8f8f8" }, 600);
const multiBundle = Object.assign({}, lqBundle, {
  period: { timeframe: "week", horizon_mode: "to_date", start_date: "2026-11-29", end_date: "2026-12-01", total_days: 3 },
  hourly_whiskers: { hours: ["00h", "01h"], has_last_24h: true, active_days_count: 3, steps: [{ active_days: 3, min: 5, avg: 10, max: 20, last_24h: 12 }, { active_days: 0, min: 0, avg: 0, max: 0, last_24h: 0 }] },
});
const cadMulti = V9.Billing.buildCadenceWhiskerOption(multiBundle, "steps", { text: "#000", sub: "#333", muted: "#666", spine: "#ccc", grid: "#eee", surface: "#fff", elev: "#f8f8f8" }, 600);
V9.Billing.renderBillingCard(lqBundle);
const billHtml = mkEl("v9BillingBody").innerHTML;
V9.BillingClient.render(lqBundle);
const billKpiHtml = mkEl("v9BillingKpiGrid").innerHTML;

const cadTagHourly = V9.Analytics.resolveCadenceTag({ period: { timeframe: "month", total_days: 1 }, model_series: { dates: ["2026-12-01 08:00", "2026-12-01 09:00"] } });
const cadTagDaily = V9.Analytics.resolveCadenceTag({ period: { timeframe: "month" }, model_series: { dates: ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"] } });
const cadTagWeekly = V9.Analytics.resolveCadenceTag({ period: { timeframe: "year", total_days: 120 }, model_series: { dates: Array.from({ length: 95 }, (_, i) => `2026-${String(Math.floor(i/28)+1).padStart(2,"0")}-${String((i%28)+1).padStart(2,"0")}`) } });

const wireDrawer = mkEl("v9WireCallsDrawer", "details");
V9.Analytics.renderWireSection(lqBundle);
const wireClient0 = mkEl("v9WireClientHost").innerHTML, drawerHidden0 = wireDrawer.hidden, drawerOpen0 = wireDrawer.open, drawerAttr0 = wireDrawer.getAttribute("hidden");
mkEl("v9WireClientHost").dispatchEvent({ type: "click", target: { id: "v9WireShowAllBtn" } });
const wireClient0Expanded = mkEl("v9WireClientHost").innerHTML;
V9.Analytics.renderWireSection({ wire_telemetry: { recent_calls: [{ tool: "polyglot_search", kb: 2.1, duration_ms: 8, under_20kb_budget: true }] } });
const drawerHidden1 = wireDrawer.hidden;

V9.ErrorsCard.render(lqBundle);
const errHtml = mkEl("v9ErrorsCard").innerHTML;
console.log(JSON.stringify({
  lqHtml, kpiHtml, stInactive10, stActive22, stActive19, blend12, blendGentle,
  cadToday: { sub: cadToday.subNote, foot: cadToday.footNote, sNames: cadToday.opt.series.map((s) => s.name), lNames: cadToday.opt.legend.data.map((d) => d.name), seriesTypes: cadToday.opt.series.map((s) => s.type) },
  cadMulti: { sub: cadMulti.subNote, sNames: cadMulti.opt.series.map((s) => s.name), lNames: cadMulti.opt.legend.data.map((d) => d.name) },
  billHtml, billKpiHtml, cadTagHourly, cadTagDaily, cadTagWeekly, wireClient0, wireClient0Expanded, drawerHidden0, drawerOpen0, drawerAttr0, drawerHidden1, errHtml,
}));
"""
    files = ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js", "v9_billing.js", "v9_billing_math.js", "v9_billing_client.js", "v9_analytics.js", "v9_errors_card.js"]
    out = _run_node_v9(tmp_path, "v471_polish_ui.cjs", files, body)

    assert "v9-pacer-grid" in out["lqHtml"] and "v9-pacer-legend" in out["lqHtml"] and "v9-pacer-bars" not in out["lqHtml"] and "v9-pacer-badge" not in out["lqHtml"] and "v9-pacer-exp-chip" not in out["lqHtml"]
    assert out["blend12"]["expPct"] == 0.0 and 80.0 < out["blend12"]["exhaustX"] < 95.0
    assert 20.0 < out["blendGentle"]["expPct"] < 45.0 and out["blendGentle"]["exhaustX"] is None
    assert "Live Pool Headroom" in out["kpiHtml"] and "Gemini 77% (7d) · Partner 10% (7d)" in out["kpiHtml"] and ">Cooldown<" in out["kpiHtml"] and "IDE Cooldown" in out["kpiHtml"]
    assert "2.0x Ultra" in out["billKpiHtml"] and "MTD Market Value" in out["billKpiHtml"]
    ide_tile = out["kpiHtml"].split('data-tile="use_in_ide"')[1]
    assert "Active IDE Model" in ide_tile and "Launch Card" not in ide_tile and "v9UseInIdeBtn" not in ide_tile
    assert "Gemini 4 Carbon" in ide_tile and "Gemini IDE Pool" in ide_tile
    assert "Cooldown active" in ide_tile
    assert "\n" not in ide_tile.split("v9-kpi-foot")[1]
    assert out["stInactive10"] == "Cooldown" and out["stActive22"] == "LOW LEFT" and out["stActive19"] == "NEAR LIMIT"

    ct, cm = out["cadToday"], out["cadMulti"]
    assert ct["foot"] == ""
    assert "1 active day" in ct["sub"] and "1 active days" not in ct["sub"] and "+ Last 24h" not in ct["sub"]
    assert ct["sNames"] == ["Active Avg"] and ct["lNames"] == ["Active Avg"] and ct["seriesTypes"] == ["line"]
    assert "+ Last 24h" not in cm["sub"] and "3 active days" in cm["sub"] and cm["sNames"] == ["Min–Max Range", "Active Avg", "Last 24h"]
    assert "Google AI Ultra (20x)" in out["billHtml"] and '<span class="v9-tier-cur-pill">Current</span>' in out["billHtml"]

    assert (out["cadTagHourly"], out["cadTagDaily"], out["cadTagWeekly"]) == ("(Hourly)", "(Daily)", "(Weekly)")
    assert "v9-wire-strip" in out["wireClient0"] and "v9-wire-loaded-card" in out["wireClient0"]
    assert "Configured IDE MCP Servers" in out["wireClient0"] and "<table" not in out["wireClient0"]
    assert "<table" in out["wireClient0Expanded"] and "<p" not in out["wireClient0Expanded"]
    assert out["drawerHidden0"] is True and out["drawerOpen0"] is False and out["drawerAttr0"] == "" and out["drawerHidden1"] is False
    assert 'class="v9-err-row-btn"' in out["errHtml"] and "v9-err-chev" not in out["errHtml"] and "▸" not in out["errHtml"] and "v9-err-summary-strip" in out["errHtml"]


def test_v471_css_contracts() -> None:
    """Verify v4.7.1 CSS breakpoint, spk-val width, unclipped Billing, and error button link styling contracts."""
    shell_css = (V9_DIR / "v9_shell.css").read_text(encoding="utf-8")
    assert "@media (min-width: 820px)" in shell_css and "@media (min-width: 680px) and (max-width: 819px)" in shell_css

    rail_css = (V9_DIR / "v9_tables_and_rail.css").read_text(encoding="utf-8")
    assert "3.5rem" not in rail_css
    spk_block = re.search(r"\.v9-spk-val\s*\{([^}]+)\}", rail_css)
    assert spk_block is not None and "min-inline-size: 2.5rem" in spk_block.group(1)

    analytics_css = (V9_DIR / "v9_analytics.css").read_text(encoding="utf-8")
    sec_block = re.search(r"\.v9-secondary-pair\s*>\s*(?:\.va-card|:is\(\.va-card,\s*\.v9-card\))\s*\{([^}]+)\}", analytics_css)
    assert sec_block is not None and "subgrid" not in sec_block.group(1) and "overflow: visible" in sec_block.group(1)
    assert "#v9BillingCard, #v9BillingBody { block-size: auto; min-block-size: 0; max-block-size: none; overflow: visible; }" in analytics_css

    err_css = (V9_DIR / "v9_errors_drawer.css").read_text(encoding="utf-8")
    assert ".v9-err-row-btn" in err_css and "text-decoration: none" in err_css

    qc_css = (V9_DIR / "v9_quota_cards.css").read_text(encoding="utf-8")
    chrome_css = (V9_DIR / "v9_workbench_chrome.css").read_text(encoding="utf-8")
    assert len(qc_css.splitlines()) <= 500 and len(chrome_css.splitlines()) <= 500
    assert "container-type: inline-size" in qc_css and ".v9-kpi-head-pill" in qc_css
    foot_block = re.search(r"\.v9-kpi-foot,\s*\.v9-kpi-sub\s*\{([^}]+)\}", qc_css)
    card_foot_block = re.search(r"\.v9-kpi-card\s+\.v9-kpi-foot\b[^{]*\{([^}]+)\}", qc_css)
    stage_foot_block = re.search(r"\.v9-stage\s+:is\(#v9KpiGrid[^)]*\)\s*:is\([^)]*\.v9-kpi-foot[^)]*\)\s*\{([^}]+)\}", qc_css)
    chrome_foot_block = re.search(r":is\(#v9KpiGrid,\s*#v9BillingKpiGrid\)\s*:is\([^)]*\.v9-kpi-foot[^)]*\)[^{]*\{([^}]+)\}", chrome_css)
    assert card_foot_block is not None and "white-space: nowrap" not in card_foot_block.group(1) and "text-overflow: ellipsis" not in card_foot_block.group(1)
    for blk in (foot_block, stage_foot_block, chrome_foot_block):
        assert blk is not None
        assert "white-space: normal" in blk.group(1) and "overflow: visible" in blk.group(1) and "text-overflow: clip" in blk.group(1)
        assert "white-space: nowrap" not in blk.group(1) and "text-overflow: ellipsis" not in blk.group(1)
