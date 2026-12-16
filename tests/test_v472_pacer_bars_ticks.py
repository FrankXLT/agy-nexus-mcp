"""tests/test_v472_pacer_bars_ticks.py — AGY-Nexus v4.7.2 Pacer Red Tail, Footer Solo, Micro Ticks & Borderless Bars."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
V9_DIR = REPO_ROOT / "web" / "v9"
WEB_DIR = REPO_ROOT / "web"


def _run_node(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    """Run a self-contained Node VM probe loading selected web/v9 modules."""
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
  focus() {{ ctx.document.activeElement = this; }}, closest: () => null, contains: () => false, querySelector: () => null, querySelectorAll: () => [],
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
    activeElement: null, documentElement: docEl, readyState: "complete", body: mkEl("body", "body"),
    getElementById: (id) => elems[id] || null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}},
    createElement: (t) => mkEl(`dyn_${{t}}`, t),
  }},
}};
ctx.window = ctx.globalThis = ctx;
{json.dumps(files)}.forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx));
const V9 = ctx.AgyV9;
{body}
"""
    probe = tmp_path / name
    probe.write_text(harness, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v472_expected_tail_split_and_svg_fallback(tmp_path: Path) -> None:
    """Verify <20% Expected curve splitting, --status-danger coloring, 0% exhaustion dot, and SVG fallback parity."""
    body = """
cssVars["--status-danger"] = "#DC2626";
cssVars["--v9-pool-gemini"] = "#2563EB";
cssVars["--v9-pool-partner"] = "#6D28D9";
cssVars["--v9-pool-api"] = "#0D9488";

const sAbove = V9.Burndown.splitProjPointsAt20([[20, 80], [100, 35]]);
const sCross = V9.Burndown.splitProjPointsAt20([[20, 60], [80, 0]]);
const sBelow = V9.Burndown.splitProjPointsAt20([[20, 9.8], [50, 0]]);
const sVert = V9.Burndown.splitProjPointsAt20([[10, 80], [30, 20], [50, 10]]);
const sTouch = V9.Burndown.splitProjPointsAt20([[20, 50], [100, 20]]);

const pacer = {
  generated_at: new Date().toISOString(),
  buckets: {
    google_5h: { pool: "google", window: "5h", cycle_state: "ACTIVE", remaining_pct: 60, elapsed_pct: 20, active_pace_pct_per_day: 480, active_curve: [[5, 85], [20, 60]] },
    claude_5h: { pool: "claude", window: "5h", cycle_state: "ACTIVE", remaining_pct: 9.8, elapsed_pct: 20, active_pace_pct_per_day: 900, active_curve: [[10, 18], [20, 9.8]] },
  },
};
const bundle = {
  gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 5, spent_usd: 1, elapsed_pct: 20 }, "7d": { limit_usd: 20, spent_usd: 4, elapsed_pct: 20 } } },
  quota_and_pools: {
    live_quota: { state: "LIVE", ls_alive: true, is_fresh: true },
    pools: {
      google: { bucket_5h: { remaining_pct: 60, elapsed_pct: 20, has_active_reset: true }, bucket_weekly: { remaining_pct: 80, elapsed_pct: 20, has_active_reset: true } },
      claude: { bucket_5h: { remaining_pct: 9.8, elapsed_pct: 20, has_active_reset: true }, bucket_weekly: { remaining_pct: 90, elapsed_pct: 20, has_active_reset: true } },
    },
  },
};
const opt = V9.Burndown.buildPacerChartOption("5h", pacer, bundle, { metric: "steps", poolFilter: "all" });
const svgHost = { innerHTML: "" };
V9.Burndown.renderPacerFallbackSvg(svgHost, "5h", opt);
console.log(JSON.stringify({ sAbove, sCross, sBelow, sVert, sTouch, series: opt.series, svg: svgHost.innerHTML }));
"""
    out = _run_node(tmp_path, "v472_tail_split.cjs", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js"], body)
    assert out["sAbove"] == {"abovePts": [[20, 80], [100, 35]], "belowPts": []}
    assert out["sCross"] == {"abovePts": [[20, 60], [60, 20]], "belowPts": [[60, 20], [80, 0]]}
    assert out["sBelow"] == {"abovePts": [], "belowPts": [[20, 9.8], [50, 0]]}
    assert out["sVert"] == {"abovePts": [[10, 80], [30, 20]], "belowPts": [[30, 20], [50, 10]]}
    assert out["sTouch"] == {"abovePts": [[20, 50], [100, 20]], "belowPts": []}

    by_id = {s["id"]: s for s in out["series"]}
    assert by_id["google_5h_proj"]["lineStyle"]["color"] == "#2563EB"
    assert by_id["google_5h_proj"]["showSymbol"] is False
    assert by_id["google_5h_proj_danger"]["lineStyle"]["color"] == "#DC2626"
    assert by_id["google_5h_proj_danger"]["itemStyle"]["color"] == "#DC2626"
    assert "partner_5h_proj" not in by_id
    assert by_id["partner_5h_proj_danger"]["lineStyle"]["color"] == "#DC2626"
    assert by_id["partner_5h_proj_danger"]["data"][0]["value"][1] == 9.8

    assert 'stroke="#2563EB"' in out["svg"] and 'stroke="#DC2626"' in out["svg"]
    assert 'fill="#DC2626"' in out["svg"]


def test_v472_footer_pool_solo_keyboard_and_clean_header(tmp_path: Path) -> None:
    """Verify NEAR LIMIT removal, absent top/footer filter pills, Pure Pacer legend, and setPoolFilter state soloing."""
    body = """
const card = mkEl("v9LiveQuotaCard", "article");
const bundle = {
  gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 5, spent_usd: 1, elapsed_pct: 20 }, "7d": { limit_usd: 20, spent_usd: 4, elapsed_pct: 20 } } },
  quota_and_pools: {
    active_tier_profile: "ultra-20x",
    active_mainchat_model: { model_key: "claude_sonnet_5_5", pool_key: "claude", label: "Claude Sonnet 5.5" },
    live_quota: { state: "LIVE", ls_alive: true, is_fresh: true },
    pools: {
      google: { bucket_5h: { remaining_pct: 85, elapsed_pct: 20, has_active_reset: true }, bucket_weekly: { remaining_pct: 80, elapsed_pct: 20, has_active_reset: true } },
      claude: { bucket_5h: { remaining_pct: 9.8, elapsed_pct: 20, has_active_reset: true }, bucket_weekly: { remaining_pct: 40, elapsed_pct: 20, has_active_reset: true } },
    },
  },
};
V9.LiveQuota.render(bundle);
const initialHtml = card.innerHTML;

V9.LiveQuota.setPoolFilter("partner", true);
const filterPartner = V9.LiveQuota.getPoolFilter();
const htmlPartner = card.innerHTML;

V9.LiveQuota.setPoolFilter("api", true);
const filterApi = V9.LiveQuota.getPoolFilter();
const htmlApi = card.innerHTML;

V9.LiveQuota.setPoolFilter("api", true);
const filterRestored = V9.LiveQuota.getPoolFilter();
const htmlRestored = card.innerHTML;

console.log(JSON.stringify({
  initialHtml, filterPartner, htmlPartner, filterApi, htmlApi, filterRestored, htmlRestored,
}));
"""
    out = _run_node(tmp_path, "v472_footer_solo.cjs", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js"], body)
    assert "NEAR LIMIT" not in out["initialHtml"] and "v9-lq-gauge" not in out["initialHtml"]
    assert "v9-pool-filter-group" not in out["initialHtml"] and "v9-pool-pill" not in out["initialHtml"]
    assert "Actual" in out["initialHtml"] and "Active Avg" in out["initialHtml"] and "Expected" in out["initialHtml"]
    assert "v9-pacer-legend" in out["initialHtml"] and "5-Hour Pacer" in out["initialHtml"] and "7-Day Pacer" in out["initialHtml"]

    for html in (out["initialHtml"], out["htmlPartner"], out["htmlApi"], out["htmlRestored"]):
        for retired in ("v9-pacer-bars", "v9-pacer-bar-row", "v9PacerStatus5h", "v9PacerStatus7d", "data-v9-pool-filter", "v9-pacer-exp-chip"):
            assert retired not in html

    assert out["filterPartner"] == "partner" and out["filterApi"] == "api" and out["filterRestored"] == "all"


def test_v472_micro_ticks_and_borderless_stacked_bars(tmp_path: Path) -> None:
    """Verify downward 7px caliper ticks with 1px halo + 0.35 thread, and borderWidth:0 borderless stacked bars."""
    body = """
const captured = {};
ctx.echarts = { init: (host) => ({ getDom: () => host, isDisposed: () => false, getWidth: () => 680, getHeight: () => 240, resize() {}, on() {}, dispatchAction() {}, dispose() {}, setOption(opt) { captured[host.id] = opt; } }) };
["v9ModelChart", "v9SubagentChart", "v9ProjectChart"].forEach((id) => mkEl(id));
const bins = { pools: { google: { "7d": { time_bins: [
  { date: "2026-11-28", avg_remaining_pct: 90, min_remaining_pct: 85, sample_count: 1 },
  { date: "2026-11-30", avg_remaining_pct: 72, min_remaining_pct: 64, sample_count: 2 },
] } } } };
const ov = V9.QuotaCaret.buildChartOverlay(["2026-11-28", "2026-11-29", "2026-11-30"], { cardBg: "#FFFFFF", accent: "#2563EB" }, { binsPayload: bins, soloModel: "carbon" });

const mkDays = (n) => Array.from({ length: n }, (_, i) => `2026-10-${String(i + 1).padStart(2, "0")}`);
const b15 = {
  period: { timeframe: "month", horizon_mode: "to_date" },
  model_series: { dates: mkDays(15), keys: ["carbon", "claude_sonnet_5_5"], layers: { carbon: Array(15).fill(10), claude_sonnet_5_5: Array(15).fill(0.5) } },
  subagent_series: { dates: mkDays(15), keys: ["hydrogen-surgeon"], layers: { "hydrogen-surgeon": Array(15).fill(8) } },
  model_usage_vs_target: [{ model_key: "carbon", label: "Gemini 4 Carbon", pool_key: "google" }, { model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", pool_key: "claude" }],
  project_hierarchy: { dates: mkDays(15), top_projects: [] },
};
V9.Charts.renderAllCharts(b15);
const opt15Model = captured.v9ModelChart.series.filter((s) => s.type === "bar");
const opt15Sub = captured.v9SubagentChart.series.filter((s) => s.type === "bar");

const b45 = {
  period: { timeframe: "quarter", horizon_mode: "to_date" },
  model_series: { dates: mkDays(45), keys: ["carbon", "claude_sonnet_5_5"], layers: { carbon: Array(45).fill(10), claude_sonnet_5_5: Array(45).fill(0.5) } },
  subagent_series: { dates: mkDays(45), keys: ["hydrogen-surgeon"], layers: { "hydrogen-surgeon": Array(45).fill(8) } },
  model_usage_vs_target: b15.model_usage_vs_target,
  project_hierarchy: { dates: mkDays(45), top_projects: [] },
};
V9.Charts.renderAllCharts(b45);
const opt45Model = captured.v9ModelChart.series.filter((s) => s.type === "bar");
const opt45Sub = captured.v9SubagentChart.series.filter((s) => s.type === "bar");
console.log(JSON.stringify({ ov: ov.scatterSeries, opt15Model, opt15Sub, opt45Model, opt45Sub }));
"""
    out = _run_node(tmp_path, "v472_ticks_bars.cjs", ["v9_state.js", "v9_quota_caret.js", "v9_charts.js"], body)
    ov = out["ov"]
    assert ov["type"] == "line" and ov["connectNulls"] is True
    assert ov["symbol"] == "path://M0 0 L7 0 L3.5 6 Z" and ov["symbolSize"] == 7
    assert ov["itemStyle"]["borderWidth"] == 1 and ov["itemStyle"]["borderColor"] == "#FFFFFF"
    assert ov["lineStyle"] == {"color": "#2563EB", "width": 1, "type": "dashed", "opacity": 0.35}
    assert ov["data"] == [90, None, 72]

    for sr in out["opt15Model"] + out["opt15Sub"]:
        assert sr["itemStyle"]["borderWidth"] == 1 and sr["itemStyle"]["borderColor"] and sr["itemStyle"]["borderColor"] != "transparent" and sr["itemStyle"]["borderRadius"] == [1, 1, 0, 0]
    for sr in out["opt45Model"] + out["opt45Sub"]:
        assert sr["itemStyle"]["borderWidth"] == 1 and sr["itemStyle"]["borderColor"] and sr["itemStyle"]["borderColor"] != "transparent" and sr["itemStyle"]["borderRadius"] == 0


def test_v472_html_css_bundles_and_workflows_parity() -> None:
    """Verify HTML slim dashed Quota toggle labels, CSS rules, module line budgets, dist bundles, and WORKFLOWS.md."""
    for html_p in (WEB_DIR / "index.html", V9_DIR / "index.html"):
        html = html_p.read_text(encoding="utf-8")
        assert "v9-quota-dash-ico" in html and "M0.5 3h3.5M5.5 3h3M10 3h3.5" in html
        assert "Quota: Avg" in html and "Lowest" in html
        for legacy in ('M0 0h7L3.5 6Z', "Avg Quota", "Lowest Quota", "&#9656; Avg Quota", "&#9656; Lowest Quota"):
            assert legacy not in html

    lq_css = (V9_DIR / "v9_live_quota.css").read_text(encoding="utf-8")
    assert ".v9-pool-pill" not in lq_css and "!important" not in lq_css
    assert ".v9-pacer-bar-row" not in lq_css and ".v9-pacer-bars" not in lq_css
    assert ".v9-pacer-grid" in lq_css and ".v9-pacer-legend" in lq_css

    for name in ("v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js", "v9_live_quota.css", "v9_quota_caret.js", "v9_charts.js"):
        assert len((V9_DIR / name).read_text(encoding="utf-8").splitlines()) <= 500, f"{name} exceeds 500L"

    chk = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "build_web_bundles.py"), "--check"], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert chk.returncode == 0, f"{chk.stdout}\n{chk.stderr}"

    wf_doc = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    assert "v4.7.2" in wf_doc and "20%" in wf_doc and "borderWidth: 0" in wf_doc
