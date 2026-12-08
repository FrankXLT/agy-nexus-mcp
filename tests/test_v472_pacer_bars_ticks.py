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
    """Verify NEAR LIMIT removal, absent top filter pills, interactive footer rows, Enter/Space soloing & focus retention."""
    body = """
const card = mkEl("v9LiveQuotaCard", "article");
const footerRows = {};
const syncSubs = () => {
  const html = card.innerHTML;
  [["v9LiveQuotaHeadLeft", "v9LiveQuotaStatus", "v9PacerToolbar"], ["v9PacerHead5h", "v9PacerHead7d"], ["v9PacerStatus5h", "v9PacerStatus7d"], ["v9PacerHost5h", "v9PacerHost7d"]].flat().forEach((id) => {
    const m = new RegExp(`id="${id}"[^>]*>([\\\\s\\\\S]*?)</div>`).exec(html);
    if (m) mkEl(id).innerHTML = m[1];
  });
  if (elems.v9PacerHost5h && elems.v9PacerHost7d) {
    card.contains = (el) => Boolean(el && (el.id === "v9PacerHost5h" || el.id === "v9PacerHost7d"));
  }
};
card.querySelectorAll = (sel) => {
  if (sel !== "[data-v9-pool-filter]") return [];
  const out = [];
  [["5h", "v9PacerStatus5h"], ["7d", "v9PacerStatus7d"]].forEach(([wk, sid]) => {
    const html = elems[sid]?.innerHTML || "";
    const re = /class="([^"]*)"[^>]*data-v9-pool-filter="(google|partner|api)"/g;
    let m;
    while ((m = re.exec(html)) !== null) {
      const pk = m[2], key = `${wk}:${pk}`;
      const row = mkEl(`row_${wk}_${pk}`, "div");
      row.attrs["data-v9-pool-filter"] = pk;
      row.closest = (s) => (s === "[data-pacer-win]" ? { getAttribute: () => wk } : null);
      footerRows[key] = row;
      out.push(row);
    }
  });
  return out;
};
card.querySelector = (sel) => {
  const m = /\\[data-pacer-win="(5h|7d)"\\]\\s*\\[data-v9-pool-filter="(google|partner|api)"\\]/.exec(sel || "");
  return m ? footerRows[`${m[1]}:${m[2]}`] || null : null;
};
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
syncSubs();
V9.LiveQuota.render(bundle);

// Solo Partner via Enter on 5h footer row
const p5Row = footerRows["5h:partner"];
p5Row.focus();
p5Row.dispatchEvent({ type: "keydown", key: "Enter", preventDefault() {} });
const filterAfterEnter = V9.LiveQuota.getPoolFilter();
const focusAfterEnter = ctx.document.activeElement?.getAttribute?.("data-v9-pool-filter");
const footer5AfterEnter = elems.v9PacerStatus5h.innerHTML;
const footer7AfterEnter = elems.v9PacerStatus7d.innerHTML;

// Switch solo to Gemini API via Space keydown+keyup on 7d footer row
const a7Row = footerRows["7d:api"];
a7Row.focus();
a7Row.dispatchEvent({ type: "keydown", key: " ", preventDefault() {} });
a7Row.dispatchEvent({ type: "keyup", key: " ", preventDefault() {} });
const filterAfterSpace = V9.LiveQuota.getPoolFilter();
const footer5AfterSpace = elems.v9PacerStatus5h.innerHTML;

// Tap again to restore all
footerRows["7d:api"].dispatchEvent({ type: "click" });
const filterRestored = V9.LiveQuota.getPoolFilter();
const footer5Restored = elems.v9PacerStatus5h.innerHTML;

console.log(JSON.stringify({
  initialHtml, filterAfterEnter, focusAfterEnter, footer5AfterEnter, footer7AfterEnter,
  filterAfterSpace, footer5AfterSpace, filterRestored, footer5Restored,
}));
"""
    out = _run_node(tmp_path, "v472_footer_solo.cjs", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js"], body)
    assert "NEAR LIMIT" not in out["initialHtml"] and "v9-lq-gauge" not in out["initialHtml"]
    assert "v9-pool-filter-group" not in out["initialHtml"] and "v9-pool-pill" not in out["initialHtml"]
    assert "Actual" in out["initialHtml"] and "Active Avg" in out["initialHtml"] and "Expected" in out["initialHtml"]

    assert out["filterAfterEnter"] == "partner" and out["focusAfterEnter"] == "partner"
    for f_html in (out["footer5AfterEnter"], out["footer7AfterEnter"]):
        assert 'class="v9-pacer-bar-row is-active" role="button" tabindex="0" data-v9-pool-filter="partner" aria-pressed="true"' in f_html
        assert 'class="v9-pacer-bar-row is-muted" role="button" tabindex="0" data-v9-pool-filter="google" aria-pressed="false"' in f_html
        assert 'class="v9-pacer-bar-row is-muted" role="button" tabindex="0" data-v9-pool-filter="api" aria-pressed="false"' in f_html

    assert out["filterAfterSpace"] == "api"
    assert 'is-active" role="button" tabindex="0" data-v9-pool-filter="api" aria-pressed="true"' in out["footer5AfterSpace"]
    assert out["filterRestored"] == "all" and "is-muted" not in out["footer5Restored"] and "is-active" not in out["footer5Restored"]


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
        assert sr["itemStyle"]["borderWidth"] == 1 and sr["itemStyle"]["borderColor"] == "#FFFFFF" and sr["itemStyle"]["borderRadius"] == [1, 1, 0, 0]
    for sr in out["opt45Model"] + out["opt45Sub"]:
        assert sr["itemStyle"]["borderWidth"] == 1 and sr["itemStyle"]["borderColor"] == "#FFFFFF" and sr["itemStyle"]["borderRadius"] == 0


def test_v472_html_css_bundles_and_workflows_parity() -> None:
    """Verify HTML downward caret toggle labels, CSS rules, module line budgets, dist bundles, and WORKFLOWS.md."""
    for html_p in (WEB_DIR / "index.html", V9_DIR / "index.html"):
        html = html_p.read_text(encoding="utf-8")
        assert 'M0 0h7L3.5 6Z' in html and "Avg Quota" in html and "Lowest Quota" in html
        assert "&#9656; Avg Quota" not in html and "&#9656; Lowest Quota" not in html

    lq_css = (V9_DIR / "v9_live_quota.css").read_text(encoding="utf-8")
    assert ".v9-pool-pill" not in lq_css and "!important" not in lq_css
    assert ".v9-pacer-bar-row.is-muted { opacity: 0.45; }" in lq_css
    assert ".v9-pacer-bar-row:focus-visible" in lq_css
    assert "min-block-size: 24px" in lq_css

    for name in ("v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js", "v9_live_quota.css", "v9_quota_caret.js", "v9_charts.js"):
        assert len((V9_DIR / name).read_text(encoding="utf-8").splitlines()) <= 500, f"{name} exceeds 500L"

    chk = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "build_web_bundles.py"), "--check"], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert chk.returncode == 0, f"{chk.stdout}\n{chk.stderr}"

    wf_doc = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    assert "v4.7.2" in wf_doc and "20%" in wf_doc and "borderWidth: 0" in wf_doc
