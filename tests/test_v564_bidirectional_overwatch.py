#!/usr/bin/env python3
"""tests/test_v564_bidirectional_overwatch.py — v5.6.4 Bidirectional Overwatch Contract Suite."""
from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
V9_DIR = REPO_ROOT / "web" / "v9"
WEB_DIR = REPO_ROOT / "web"

for _p in (TESTS_DIR, REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from agy_nexus.web_routes import PWA_ASSETS  # noqa: E402
from test_v520_cockpit_ui import _NODE_HARNESS  # noqa: E402

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\U0001F900-\U0001F9FF🔒✦⬇◀▶✓✕]")
COMPANION_FILES = (
    "web/v9/v9_bidirectional.css",
    "web/v9/v9_bidirectional_plot.js",
    "web/v9/v9_opposing_caliper.js",
    "web/v9/v9_cadence_linear.js",
    "web/v9/v9_cadence_rhythm.css",
    "web/v9/v9_cadence_rhythm.js",
    "web/v9/v9_demo_cadence.js",
)


def _load_bundle_specs() -> dict[str, tuple[str, tuple[str, ...]]]:
    spec = importlib.util.spec_from_file_location("build_web_bundles", REPO_ROOT / "scripts" / "build_web_bundles.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {name: (kind, files) for name, kind, files in mod.BUNDLE_SPECS}


def _run_node_vm(tmp_path: Path, name: str, rel_files: list[str], body: str) -> dict[str, Any]:
    paths = [str(REPO_ROOT / rf) for rf in rel_files]
    script = (
        _NODE_HARNESS
        + "\nconst window = ctx;\n"
        + f"{json.dumps(paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9;\n"
        + body
    )
    probe = tmp_path / name
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"VM {name} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_metric_group_retired_and_core_controls_preserved() -> None:
    """#v9MetricGroup and data-v9-metric are retired while core controls and table hooks remain."""
    for rel in ("web/v9/index.html", "web/v9/v9_cockpit_nav.js", "web/v9/v9_cockpit.css", "web/v9/v9_shell.css", "web/v9/v9_app.js"):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "v9MetricGroup" not in txt, f"Retired #v9MetricGroup found in {rel}"
        assert "data-v9-metric" not in txt, f"Retired data-v9-metric found in {rel}"
    html_txt = (V9_DIR / "index.html").read_text(encoding="utf-8")
    for req_id in ("v9PeriodControlGroup", "v9CadenceDaypartRibbon", "v9ModelTableBody"):
        assert f'id="{req_id}"' in html_txt, f"Missing required #{req_id} in web/v9/index.html"


def test_bundle_specs_and_pwa_assets_registration() -> None:
    """Companion CSS/JS modules are registered in BUNDLE_SPECS, PWA_ASSETS, and selftest js_checks."""
    specs = _load_bundle_specs()
    css_list = list(specs["v9_studio_css"][1])
    js_list = list(specs["v9_studio_js"][1])

    bidir_css, rhythm_css = "web/v9/v9_bidirectional.css", "web/v9/v9_cadence_rhythm.css"
    assert bidir_css in css_list and rhythm_css in css_list
    assert css_list.index(rhythm_css) > css_list.index(bidir_css)
    for prior_css in ("web/v9/v9_tables_singleline.css", "web/v9/v9_billing_unified.css"):
        assert css_list.index(bidir_css) > css_list.index(prior_css), f"{bidir_css} must load after {prior_css}"

    js_companions = (
        "web/v9/v9_bidirectional_plot.js", "web/v9/v9_opposing_caliper.js",
        "web/v9/v9_demo_cadence.js", "web/v9/v9_cadence_rhythm.js", "web/v9/v9_cadence_linear.js",
    )
    js_consumers = ("web/v9/v9_charts.js", "web/v9/v9_billing.js", "web/v9/v9_billing_pool_chart.js", "web/v9/v9_workload_tables.js", "web/v9/v9_workload_unified.js")
    for comp in js_companions:
        assert comp in js_list
        for cons in js_consumers:
            assert js_list.index(comp) < js_list.index(cons), f"{comp} must load before {cons}"

    pwa_keys = list(PWA_ASSETS.keys())
    assert PWA_ASSETS.get("v9/v9_bidirectional.css", b"").startswith(b"text/css")
    assert PWA_ASSETS.get("v9/v9_cadence_rhythm.css", b"").startswith(b"text/css")
    assert pwa_keys.index("v9/v9_cadence_rhythm.css") > pwa_keys.index("v9/v9_bidirectional.css")
    for prior in ("v9/v9_tables_singleline.css", "v9/v9_billing_unified.css"):
        assert pwa_keys.index("v9/v9_bidirectional.css") > pwa_keys.index(prior)
    pwa_js = ("v9/v9_bidirectional_plot.js", "v9/v9_opposing_caliper.js", "v9/v9_demo_cadence.js", "v9/v9_cadence_rhythm.js", "v9/v9_cadence_linear.js")
    for comp in pwa_js:
        assert PWA_ASSETS.get(comp, b"").startswith(b"application/javascript")
        for cons in ("v9/v9_charts.js", "v9/v9_billing.js", "v9/v9_billing_pool_chart.js", "v9/v9_workload_tables.js", "v9/v9_workload_unified.js"):
            assert pwa_keys.index(comp) < pwa_keys.index(cons)

    st_src = (REPO_ROOT / "src" / "agy_nexus" / "selftest_runner.py").read_text(encoding="utf-8")
    js_checks: tuple[str, ...] | None = None
    for node in ast.walk(ast.parse(st_src)):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "js_checks" for t in node.targets):
            val = ast.literal_eval(node.value)
            if isinstance(val, tuple):
                js_checks = val
                break
    assert js_checks is not None
    for comp in pwa_js:
        assert comp in js_checks, f"Missing {comp} in selftest_runner.py js_checks"


def test_companion_file_size_and_style_hygiene() -> None:
    """Enforce <=500L, zero !important, zero innerHTML, zero emojis/non-ASCII CSS, and zero Operator wording."""
    for rel in COMPANION_FILES:
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 500, f"{rel} exceeds 500 lines"
        assert "!important" not in txt.lower(), f"!important forbidden in {rel}"
        assert "innerhtml" not in txt.lower(), f"innerHTML forbidden in {rel}"
        assert not EMOJI_RE.search(txt), f"Emoji/pictograph forbidden in {rel}"
        if rel.endswith(".css"):
            assert txt.isascii(), f"Non-ASCII character forbidden in CSS {rel}"
    operator_scope = (*COMPANION_FILES, "web/v9/v9_plot_help.js", "web/v9/v9_plot_guide_data.js", "docs/WORKFLOWS.md", "docs/workflows/wf_03_06_09_studio_and_site.md")
    for rel in operator_scope:
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert not re.search(r"\boperator\b", txt, re.IGNORECASE), f"Forbidden 'Operator' wording in {rel}"


def test_bidirectional_plot_vm_contracts(tmp_path: Path) -> None:
    """Verify V9.BidirectionalPlot zero-gap grids, inverted axis, overlays, QuotaCaret tooltip, and no market fallback."""
    probe = r"""
const labels = ["D1", "D2", "D3"];
const baseCfg = {
  labels, isBilling: true, valuationMode: "market", showAvg: true,
  activeAvgTokens: 2000, activeAvgSteps: 40, chartWidthPx: 920, heightPx: 320,
  tokensSeries: [{ key: "m1", name: "Gemini", color: "#2563EB", data: [1000, 2500, -5] }],
  stepsSeries: [{ key: "m1", name: "Gemini", color: "#0D9488", data: [20, 50, -3] }],
  overlaySeries: [
    { mode: "market", label: "Market Value", data: [1.5, 3.2, 2.1] },
    { mode: "direct", label: "Direct API $", data: [0.4, 0.9, 0.6] },
  ],
};
const mkt = V9.BidirectionalPlot.buildOption(baseCfg);
const dir = V9.BidirectionalPlot.buildOption({ ...baseCfg, valuationMode: "direct" });
const dirMissing = V9.BidirectionalPlot.buildOption({
  ...baseCfg, valuationMode: "direct",
  overlaySeries: [{ mode: "market", label: "Market Value", data: [1.5, 3.2, 2.1] }],
});
const analyticsOpt = V9.BidirectionalPlot.buildOption({ ...baseCfg, isBilling: false, overlaySeries: undefined });
analyticsOpt.yAxis.push({ type: "value", gridIndex: 0, position: "right", min: 0, max: 100 });
analyticsOpt.series.push({
  id: "v9ModelQuotaCaret", name: "Avg Quota", type: "line", xAxisIndex: 0, yAxisIndex: 2, _bidirRole: "overlay",
  tooltip: { valueFormatter: (v) => `${Number(v).toFixed(1)}% remaining (Avg Quota)` },
  data: [64.5, 42.0, null],
});
if (analyticsOpt._bidirMeta) analyticsOpt._bidirMeta.hasOverlay = true;
const analyticsTip = analyticsOpt.tooltip.formatter([{ dataIndex: 0, axisValueLabel: "D1" }]);
const diffOpt = V9.BidirectionalPlot.applyDifficultyStacks(mkt, {
  tokens: { low: [100, 200, 300], mid: [400, 500, 600], high: [700, 800, 900] },
  steps: { low: [5, 10, 15], mid: [10, 15, 20], high: [15, 20, 25] },
}, "");
const summarize = (o) => ({
  independentYSpan: o.independentYSpan,
  grid: o.grid.map((g) => ({ top: g.top, height: g.height })),
  yInv1: o.yAxis[1]?.inverse,
  yCount: o.yAxis.length,
  y2Pos: o.yAxis[2]?.position || null,
  link: o.axisPointer?.link,
  bars: o.series.filter((s) => s.type === "bar").map((s) => ({ key: s._bidirKey, stack: s.stack, yIdx: s.yAxisIndex, data: s.data })),
  overlays: o.series.filter((s) => s.type === "line").map((s) => ({ name: s.name, yIdx: s.yAxisIndex })),
});
console.log(JSON.stringify({ mkt: summarize(mkt), dir: summarize(dir), dirMissing: summarize(dirMissing), diff: summarize(diffOpt), analyticsTip }));
"""
    res = _run_node_vm(tmp_path, "bidir_plot.js", ["web/v9/v9_bidirectional_plot.js"], probe)
    mkt, dir_opt, dir_missing, diff = res["mkt"], res["dir"], res["dirMissing"], res["diff"]

    assert mkt["independentYSpan"] is True
    assert mkt["grid"][0]["top"] + mkt["grid"][0]["height"] == mkt["grid"][1]["top"]
    assert mkt["yInv1"] is True
    assert mkt["link"] == [{"xAxisIndex": "all"}]
    assert mkt["yCount"] == 3 and mkt["y2Pos"] == "right"
    assert mkt["overlays"] == [{"name": "Market Value", "yIdx": 2}]
    assert dir_opt["overlays"] == [{"name": "Direct API $", "yIdx": 2}]
    assert dir_missing["overlays"] == [] and dir_missing["yCount"] == 2
    assert "64.5%" in res["analyticsTip"]
    for bar in mkt["bars"]:
        assert all(isinstance(v, (int, float)) and v >= 0 for v in bar["data"])

    tok_stacks = [b for b in diff["bars"] if b["yIdx"] == 0]
    stp_stacks = [b for b in diff["bars"] if b["yIdx"] == 1]
    assert len(tok_stacks) == 3 and all(b["stack"] == "tokens_pos" for b in tok_stacks)
    assert len(stp_stacks) == 3 and all(b["stack"] == "steps_neg" for b in stp_stacks)
    assert diff["overlays"] == [{"name": "Market Value", "yIdx": 2}]


def test_opposing_caliper_vm_contracts(tmp_path: Path) -> None:
    """Verify V9.OpposingCaliper formatting, canonical caliper/drift/overallAvg parity, progressive 390/740/1024 columns, and XSS escaping."""
    probe = r"""
const OC = V9.OpposingCaliper;
const tps = {
  k5: OC.formatTokPerStep(15000, 3), zero: OC.formatTokPerStep(0, 4), zero1: OC.formatTokPerStep(0),
  neg: OC.formatTokPerStep(-5), nan: OC.formatTokPerStep(NaN), div0: OC.formatTokPerStep(100, 0), nil: OC.formatTokPerStep(null, 5),
};
const scale25k = OC.computeOpposingScale([
  { tok_per_step: 22000, last_5h: { live: true, tokens: 240000, steps: 10 } },
  { isDeprecatedGroup: true, collapsed: true, tok_per_step: 950000 },
], true);
const scale100k = OC.computeOpposingScale([
  { tok_per_step: 31000, last_7d: { live: true, tokens: 640000, steps: 10 } },
], true);
const overallAvg = OC.computeOverallAvg([
  { tokens: 120000, steps: 10 },
  { tokens: 80000, steps: 10 },
  { isDeprecatedGroup: true, collapsed: true, tokens: 9000000, steps: 10 },
]);
const overallAvgEmpty = OC.computeOverallAvg([{ tokens: 1000, steps: 0 }]);
const rowBase = {
  label: '<img src=x onerror="alert(1)">',
  color: 'red;background:url(javascript:1)" onclick="alert(1)',
  steps_pct: 35, tokens_pct: 60, tokens: 120000, steps: 400, calls: 80, errors: 2,
  market_value_usd: 12.5, direct_api_usd: 3.25,
};
const colsSummary = (kind, extraRow) => OC.getColumns(kind, extraRow ? [rowBase, extraRow] : [rowBase]).map((c) => ({ key: c.key, label: c.label, cls: c.cls }));
const htmlModels = OC.renderTableHtml({ kind: "models", tableId: "tModels", rows: [rowBase] });
const htmlModelsAvg = OC.renderTableHtml({ kind: "models", tableId: "tModelsAvg", rows: [{ ...rowBase, label: "Gemini", color: "#2563EB", last_5h: { live: true, tokens: 12000, steps: 20 }, last_7d: { live: true, tokens: 10000, steps: 20 } }] });
const htmlBilling = OC.renderTableHtml({ kind: "billing_models", tableId: "tBill", rows: [rowBase] });
const bar = (row, live = true, opts = undefined) => OC.renderTrendBarHtml(row, { max: 25000 }, live, opts);
const bars = {
  heavier: bar({ tok_per_step: 10000, last_7d: { live: true, tokens: 100000, steps: 10 }, last_5h: { live: true, tokens: 112000, steps: 10 } }, true, { overallAvg: 12500 }),
  leaner: bar({ tok_per_step: 10000, last_5h: { live: true, tokens: 90000, steps: 10 } }),
  neutral: bar({ tok_per_step: 10000, last_5h: { live: true, tokens: 100000, steps: 10 } }),
  driftShown: bar({
    tok_per_step: 10000,
    last_5h: { live: true, tokens: 120000, steps: 10 }, prev_5h: { live: true, tokens: 100000, steps: 10 },
    last_7d: { live: true, tokens: 100000, steps: 10 }, prev_7d: { live: true, tokens: 80000, steps: 10 },
  }),
  driftHidden: bar({
    tok_per_step: 10000,
    last_5h: { live: true, tokens: 102000, steps: 10 }, prev_5h: { live: true, tokens: 100000, steps: 10 },
    last_7d: { live: true, tokens: 100000, steps: 10 }, prev_7d: { live: true, tokens: 98000, steps: 10 },
  }),
  zeroStepSub: bar({ tok_per_step: 10000, last_7d: { live: true, tokens: 5000, steps: 0 }, last_5h: { live: true, tokens: 5000, steps: 0 } }),
  nonLiveSub: bar({ tok_per_step: 10000, last_7d: { live: false, tokens: 50000, steps: 10 }, last_5h: { live: false, tokens: 50000, steps: 10 } }),
  histBundle: bar({ tok_per_step: 10000, last_7d: { live: true, tokens: 50000, steps: 10 }, last_5h: { live: true, tokens: 120000, steps: 10 } }, false),
  nullWinCell: OC.renderCellHtml({ label: "Gemini", tok_per_step: 10000, last_5h: null, last_7d: null }, { max: 25000 }, true),
};
console.log(JSON.stringify({
  tps, scale25k, scale100k, overallAvg, overallAvgEmpty, htmlModels, htmlModelsAvg, htmlBilling, bars,
  colsModelsNoCache: colsSummary("models"),
  colsModelsCache: colsSummary("models", { ...rowBase, has_real_cache_telemetry: true, cache_hit_pct: 42 }),
  colsSubagents: colsSummary("subagents"),
  colsProjects: colsSummary("projects"),
  colsBilling: colsSummary("billing_models"),
}));
"""
    res = _run_node_vm(tmp_path, "opposing_caliper.js", ["web/v9/v9_opposing_caliper.js"], probe)
    assert res["tps"] == {
        "k5": "5k", "zero": "\u2014", "zero1": "\u2014", "neg": "\u2014", "nan": "\u2014", "div0": "\u2014", "nil": "\u2014",
    }
    assert res["scale25k"] == {"max": 25000}
    assert res["scale100k"] == {"max": 100000}
    assert res["overallAvg"] == 10000
    assert res["overallAvgEmpty"] is None

    bars = res["bars"]
    for b_html in bars.values():
        assert 'class="v9-spk v9-spk-inline" data-caliper="1"' in b_html
        assert "v9-spk-track" in b_html and "v9-spk-rail is-scaled" in b_html
        assert "v9-caliper-midtick" in b_html and "v9-caliper-endcap" in b_html and "v9-spk-val" in b_html
        for legacy in ("v9-tps-track", "v9-tps-tick7", "v9-tps-caret5", "v9-tps-fill", "v9-tps-val", "is-heavier", "is-leaner", "is-neutral"):
            assert legacy not in b_html

    assert "v9-caliper-7d" in bars["heavier"] and "v9-caliper-5h" in bars["heavier"]
    assert "v9-whisk-avg" in bars["heavier"] and "Overall Avg: 12.5k" in bars["heavier"]
    assert "v9-caliper-5h" in bars["leaner"] and "v9-caliper-7d" not in bars["leaner"]
    assert "v9-caliper-5h" in bars["neutral"] and "v9-caliper-7d" not in bars["neutral"]
    assert "v9-caliper-tether is-5h" in bars["driftShown"] and "v9-caliper-prev is-5h" in bars["driftShown"]
    assert "v9-caliper-tether is-7d" in bars["driftShown"] and "v9-caliper-prev is-7d" in bars["driftShown"]
    assert "prev 5h: 10k" in bars["driftShown"] and "prev 7d: 8k" in bars["driftShown"]
    assert "v9-caliper-tether" not in bars["driftHidden"] and "v9-caliper-prev" not in bars["driftHidden"]
    for quiet_key in ("zeroStepSub", "nonLiveSub", "histBundle", "nullWinCell"):
        assert "v9-caliper-7d" not in bars[quiet_key] and "v9-caliper-5h" not in bars[quiet_key]

    assert [c["key"] for c in res["colsModelsNoCache"] if "v9-col-prog-" not in c["cls"]] == ["label", "tok_per_step", "tokens", "steps"]
    assert [c["key"] for c in res["colsModelsNoCache"] if "v9-col-prog-740" in c["cls"]] == ["tokens_pct", "steps_pct", "calls", "errors"]
    assert [c["key"] for c in res["colsModelsNoCache"] if "v9-col-prog-1024" in c["cls"]] == []
    assert "cache_hit_pct" not in [c["key"] for c in res["colsModelsNoCache"]]
    assert [c["key"] for c in res["colsModelsCache"] if "v9-col-prog-1024" in c["cls"]] == ["cache_hit_pct"]
    assert [c["key"] for c in res["colsSubagents"]] == ["label", "tok_per_step", "tokens", "steps", "runs", "avg_steps", "dominant_model", "errors"]
    assert [c["key"] for c in res["colsProjects"]] == ["label", "tok_per_step", "tokens", "steps", "sessions", "age", "errors", "tokens_pct", "actions"]
    assert [c["key"] for c in res["colsBilling"]] == ["label", "tok_per_step", "tokens", "steps", "input_tokens", "output_tokens", "rate", "direct_api_usd", "market_value_usd"]

    m_html, m_avg_html, b_html = res["htmlModels"], res["htmlModelsAvg"], res["htmlBilling"]
    assert "Cache %" not in m_html
    assert "v9-whisk-avg" in m_avg_html and "Overall Avg:" in m_avg_html
    assert "v9-col-prog-740" in m_html and "v9-col-prog-1024" not in m_html
    assert "v9-col-prog-740" in b_html and "v9-col-prog-1024" in b_html
    for h in (m_html, b_html):
        assert "v9-col-prog-860" not in h and "v9-col-prog-1440" not in h and "v9-col-prog-1100" not in h
        assert "Tok / Step" in h and "v9-th-scale" in h
        assert "<img" not in h and '"onerror=' not in h and '"onclick=' not in h and "javascript:" not in h
        assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in h
        assert "background:var(--accent-primary, #2563EB)" in h
    assert "Calls" in m_html and "Errors" in m_html
    assert "Market Value" in b_html and "Direct API $" in b_html


def test_cadence_linear_vm_contracts(tmp_path: Path) -> None:
    """Verify V9.CadenceLinear + CadenceRhythm + DemoCadence mode defaults, 5h reset pin, non-live suppressions, 7d/5h, and IQR bands."""
    probe = r"""
const CL = V9.CadenceLinear;
const arr24 = (fn) => Array.from({ length: 24 }, (_, h) => fn(h));
const mkHorizons = (isLive, allLowDays, extra) => ({
  is_live: isLive, has_last_7d: true, has_last_5h: true, now_hour: 14,
  active_days_by_hour: arr24((h) => (allLowDays ? 2 : (h < 12 ? 2 : 6))),
  totals: {
    tokens: { span_avg: arr24((h) => 1000 + h * 10), last_7d_avg: arr24(() => 900), last_5h: arr24((h) => (h >= 10 && h <= 14 ? 1200 : null)), p25: arr24(() => 700), p75: arr24(() => 1400) },
    steps: { span_avg: arr24((h) => 20 + h), last_7d_avg: arr24(() => 18), last_5h: arr24((h) => (h >= 10 && h <= 14 ? 25 : null)), p25: arr24(() => 12), p75: arr24(() => 30) },
  },
  ...(extra || {}),
});
const inspect = (opt) => ({
  independentYSpan: opt.independentYSpan,
  grid: opt.grid.map((g) => ({ top: g.top, height: g.height })),
  yInv1: opt.yAxis[1]?.inverse,
  hasNow: opt.series.some((s) => s.markLine && s.markLine.label?.formatter === "Now"),
  hasResetLine: opt.series.some((s) => s.markLine?.data?.some((d) => d.name === "5h Reset")),
  hasResetArea: opt.series.some((s) => s.markArea?.data?.some((p) => p[0]?.name === "Pre-reset Window")),
  seriesNames: opt.series.map((s) => s.name),
  has7d: opt.series.some((s) => s.name === "Tokens 7d Avg" || s.name === "Steps 7d Avg"),
  has5h: opt.series.some((s) => s.name === "Tokens Last 5h" || s.name === "Steps Last 5h"),
  series7d: opt.series.filter((s) => /7d Avg$/.test(s.name || "")).map((s) => ({ name: s.name, lineType: s.lineStyle?.type, emphasis: s.emphasis })),
  bandHours: opt.series.filter((s) => /P25/.test(s.name || "")).map((s) => s.data.map((pt) => pt[0])),
});
const filterHorizons = mkHorizons(true, false);
filterHorizons.totals.tokens.last_5h = [0, null, -5, false, true, NaN, 42, 0.5, ...Array(16).fill(null)];
filterHorizons.totals.steps.last_5h = [0, null, -1, false, true, NaN, 3, 1.5, ...Array(16).fill(null)];
const filterOpt = CL.buildOption(filterHorizons, {});
const pts5h = {
  tok: filterOpt.series.find((s) => s.name === "Tokens Last 5h")?.data.slice(0, 8),
  stp: filterOpt.series.find((s) => s.name === "Steps Last 5h")?.data.slice(0, 8),
};
const readCtrl = (st) => {
  const h = document.createElement("div");
  const modeCalls = [];
  CL.renderControls(h, st, { onMode: (m) => modeCalls.push(m) });
  const btns = h.querySelectorAll(".v9-speed-seg-btn").map((b) => ({ text: b.textContent, active: b.classList.contains("is-active"), pressed: b.getAttribute("aria-pressed") }));
  const byModelBtn = h.querySelectorAll(".v9-speed-seg-btn").find((b) => b.textContent === "By Model");
  if (byModelBtn) byModelBtn.click();
  return { text: (h.children[0]?.children || []).map((c) => c.textContent).join(" | "), btns, modeCalls };
};
const resetMeta = { daypart_id: "afternoon", reset_hour: 16, reset_minute: 30, hour_float: 16.5, remaining_seconds: 5400, is_ahead_today: true };
const demoBundle = { quota_and_pools: { live_quota: { source: "demo_showcase" } } };
const demoH = mkHorizons(true, false, { next_5h_reset: resetMeta, by_model: { gemini: { label: "Gemini 3", tokens_span_avg: arr24(() => 500), steps_span_avg: arr24(() => 10) } } });
console.log(JSON.stringify({
  live: inspect(CL.buildOption(mkHorizons(true, false, { next_5h_reset: resetMeta }), { showBands: true })),
  hist: inspect(CL.buildOption(mkHorizons(false, false, { next_5h_reset: resetMeta }), { showBands: true })),
  nullLive: inspect(CL.buildOption(mkHorizons(null, false), { showBands: true })),
  strFalse: inspect(CL.buildOption(mkHorizons("false", false), { showBands: true })),
  lowDays: inspect(CL.buildOption(mkHorizons(true, true), { showBands: true })),
  demoRhythm: inspect(CL.buildOption(demoH, { bundle: demoBundle })),
  demoByModel: inspect(CL.buildOption(demoH, { mode: "model", bundle: demoBundle })),
  pts5h,
  ctrlDefaultMode: readCtrl({ showBands: false }),
  ctrlModel: readCtrl({ mode: "model", showBands: false }),
  ctrlStrFalse: readCtrl({ mode: "model", showBands: false, is_live: "false", has_last_7d: true, has_last_5h: true }),
  ctrlLiveNoWin: readCtrl({ mode: "model", showBands: false, is_live: true }),
}));
"""
    vm_files = ["web/v9/v9_demo_cadence.js", "web/v9/v9_cadence_rhythm.js", "web/v9/v9_cadence_linear.js"]
    res = _run_node_vm(tmp_path, "cadence_linear.js", vm_files, probe)
    live, hist, null_live, str_false, low = res["live"], res["hist"], res["nullLive"], res["strFalse"], res["lowDays"]

    assert live["independentYSpan"] is True and live["yInv1"] is True
    assert live["grid"][0]["top"] == "16%" and live["grid"][0]["height"] == "35%"
    assert live["grid"][1]["top"] == "51%" and live["grid"][1]["height"] == "35%"
    assert live["hasNow"] is True and live["has7d"] is True and live["has5h"] is True
    assert live["hasResetLine"] is True and live["hasResetArea"] is True
    assert live["bandHours"] == [list(range(12, 24)), list(range(12, 24))]
    assert len(live["series7d"]) == 2
    for s7 in live["series7d"]:
        assert s7["lineType"] == "dashed"
        assert s7["emphasis"] == {"scale": False, "itemStyle": {"opacity": 0}}

    assert res["pts5h"]["tok"] == [None, None, None, None, None, None, 42, 0.5]
    assert res["pts5h"]["stp"] == [None, None, None, None, None, None, 3, 1.5]
    for non_live in (hist, null_live, str_false):
        assert non_live["hasNow"] is False and non_live["has7d"] is False and non_live["has5h"] is False
        assert non_live["hasResetLine"] is False and non_live["hasResetArea"] is False

    for expected_s in ("Manual / Interactive \u00b7 Tokens", "Automated \u00b7 Tokens", "Manual / Interactive \u00b7 Steps", "Automated \u00b7 Steps"):
        assert expected_s in res["demoRhythm"]["seriesNames"]
    assert "Gemini 3 \u00b7 Tokens" in res["demoByModel"]["seriesNames"]
    assert "Automated \u00b7 Tokens" not in res["demoByModel"]["seriesNames"]

    c_def = res["ctrlDefaultMode"]
    assert c_def["btns"][:2] == [
        {"text": "Manual vs. Automated", "active": True, "pressed": "true"},
        {"text": "By Model", "active": False, "pressed": "false"},
    ]
    assert c_def["modeCalls"] == ["model"]
    assert "Live" not in res["ctrlModel"]["text"] and "Historical" in res["ctrlModel"]["text"]
    assert "Live" not in res["ctrlStrFalse"]["text"] and "Historical" in res["ctrlStrFalse"]["text"]
    assert "7d" not in res["ctrlLiveNoWin"]["text"] and "5h" not in res["ctrlLiveNoWin"]["text"]
    assert low["bandHours"] == [[], []]


def test_cadence_daypart_table_vm_contracts(tmp_path: Path) -> None:
    """Verify 4-row Daypart Booktabs Table, Automated % column, 5h Reset badge compatibility, focus/reset, aria-sort, zero aria-live."""
    probe = r"""
const CL = V9.CadenceLinear;
const arr24 = (fn) => Array.from({ length: 24 }, (_, h) => fn(h));
const horizons = {
  is_live: true, has_last_7d: true, has_last_5h: true, now_hour: 14,
  next_5h_reset: { daypart_id: "afternoon", reset_hour: 16, reset_minute: 30, hour_float: 16.5, remaining_seconds: 5400, is_ahead_today: true },
  totals: {
    tokens: {
      span_avg: arr24((h) => (h < 6 ? 600 : h < 12 ? 1200 : h === 14 ? 3000 : h < 18 ? 1800 : 600)),
      steps: undefined,
      last_7d_avg: arr24((h) => (h < 6 ? 0 : h < 12 ? 1500 : h < 18 ? 1800 : 600)),
      last_5h: arr24((h) => (h >= 12 && h <= 14 ? 500 : (h >= 10 && h <= 11 ? 0 : null))),
    },
    steps: {
      span_avg: arr24(() => 12),
      last_7d_avg: arr24((h) => (h < 6 ? 0 : 12)),
      last_5h: arr24((h) => (h >= 12 && h <= 14 ? 10 : (h >= 10 && h <= 11 ? 0 : null))),
    },
  },
  by_model: {
    gemini: { label: "Gemini 3", tokens_span_avg: arr24((h) => (h >= 12 && h < 18 ? 2000 : 400)), steps_span_avg: arr24(() => 10) },
    claude: { label: "Claude", tokens_span_avg: arr24((h) => (h >= 12 && h < 18 ? 100 : 800)), steps_span_avg: arr24(() => 5) },
  },
};
const host = document.createElement("div");
const selected = [];
CL.renderDaypartRibbon(host, horizons, null, (dpId) => selected.push(dpId), {});
const dpTable = host.querySelector(".v9-dp-table");
const rowInfo = (root) => Array.from(root.querySelectorAll(".v9-dp-row")).map((tr) => {
  const tds = tr.children, rst = tr.querySelector(".v9-dp-reset");
  return {
    id: tr.getAttribute("data-daypart"), cls: tr.className,
    now: Boolean(tr.querySelector(".v9-dp-now")),
    reset: rst ? { text: rst.textContent, title: rst.getAttribute("title") } : null,
    quiet: Boolean(tr.querySelector(".v9-dp-quiet")),
    avgTok: tds[2]?.textContent, avgStp: tds[3]?.textContent, delta: tds[4]?.textContent,
    last5h: tds[5]?.textContent, has5hCls: tds[5]?.classList.contains("v9-dp-last5h"),
    peakHr: tds[6]?.textContent, topModel: tds[7]?.textContent, hasDot: Boolean(tds[7]?.querySelector(".v9-dp-dot")),
    autoCol: tds[8]?.getAttribute("data-col"), autoText: tds[8]?.querySelector(".v9-dp-auto-pct")?.textContent,
    autoFillW: tds[8]?.querySelector(".v9-dp-auto-fill")?.style?.width || null,
  };
});
const headers = host.querySelectorAll("th").map((th) => ({ col: th.getAttribute("data-col"), text: th.querySelector(".v9-th-lbl")?.textContent }));
const initRows = rowInfo(host);
const initAriaSort = host.querySelectorAll("th[aria-sort]").map((th) => th.querySelector(".v9-sort-btn")?.getAttribute("data-sort-key"));
const initAriaLive = host.querySelectorAll("[aria-live]").length;
host.querySelector('button[data-sort-key="avg_tok_hr"]').click();
const sortedAriaSort = host.querySelectorAll("th[aria-sort]").map((th) => [th.querySelector(".v9-sort-btn")?.getAttribute("data-sort-key"), th.getAttribute("aria-sort")]);
host.querySelector('tr[data-daypart="afternoon"]').click();
CL.renderDaypartRibbon(host, horizons, "afternoon", (dpId) => selected.push(dpId), {});
const focusedRows = rowInfo(host);
host.querySelector('tr[data-daypart="afternoon"]').click();
const dpLegend = host.querySelector(".v9-table-footer-legend");
const spkEl = dpTable?.querySelector(".v9-spk"), railEl = dpTable?.querySelector(".v9-spk-rail");
const dpCaliper = {
  hasInline: Boolean(spkEl && spkEl.classList.contains("v9-spk-inline") && spkEl.getAttribute("data-caliper") === "1"),
  hasTrack: Boolean(dpTable?.querySelector(".v9-spk-track")),
  hasRail: Boolean(railEl && railEl.classList.contains("is-scaled")),
  hasWhisk: Boolean(dpTable?.querySelector(".v9-whisk-avg")),
  has5h: Boolean(dpTable?.querySelector(".v9-caliper-5h")),
  has7d: Boolean(dpTable?.querySelector(".v9-caliper-7d")),
  hasVal: Boolean(dpTable?.querySelector(".v9-spk-val")),
  legendLabel: dpLegend?.getAttribute("aria-label"), legendText: dpLegend?.textContent,
};
const demoHost = document.createElement("div");
CL.renderDaypartRibbon(demoHost, { ...horizons, is_live: false }, null, null, { bundle: { quota_and_pools: { live_quota: { source: "demo_showcase" } } } });
const demoRows = rowInfo(demoHost);
const demoLegend = demoHost.querySelector(".v9-table-footer-legend")?.textContent;
const ctrlHost = document.createElement("div");
let resetCalls = 0;
CL.renderControls(ctrlHost, { mode: "model", showBands: false, is_live: true }, {});
const noResetBtn = Boolean(ctrlHost.querySelector(".v9-cadence-reset"));
CL.renderControls(ctrlHost, { mode: "model", showBands: false, is_live: true, focusDaypart: "afternoon" }, { onResetFocus: () => { resetCalls += 1; } });
const resetBtn = ctrlHost.querySelector(".v9-cadence-reset"), resetText = resetBtn ? resetBtn.textContent : null;
const ctrlAriaLive = ctrlHost.querySelectorAll("[aria-live]").length;
if (resetBtn) resetBtn.click();
console.log(JSON.stringify({ tableTag: dpTable?.tagName, headers, dpCaliper, initRows, demoRows, demoLegend, initAriaSort, initAriaLive, sortedAriaSort, focusedRows, selected, noResetBtn, resetText, resetCalls, ctrlAriaLive }));
"""
    vm_files = ["web/v9/v9_opposing_caliper.js", "web/v9/v9_demo_cadence.js", "web/v9/v9_cadence_rhythm.js", "web/v9/v9_cadence_linear.js"]
    res = _run_node_vm(tmp_path, "cadence_dayparts.js", vm_files, probe)
    assert res["tableTag"] == "TABLE"
    assert res["headers"][-1] == {"col": "auto_pct", "text": "Automated %"}
    dp_cal = res["dpCaliper"]
    assert dp_cal["hasInline"] and dp_cal["hasTrack"] and dp_cal["hasRail"]
    assert dp_cal["hasWhisk"] and dp_cal["has5h"] and dp_cal["has7d"] and dp_cal["hasVal"]
    assert dp_cal["legendLabel"] == "Daypart bar key"
    for key_lbl in ("Window Tok / Step", "Overall Avg", "5h caret", "7d caret", "0% automated", "Tap row to focus 6h"):
        assert key_lbl in (dp_cal["legendText"] or "")
    by_id = {r["id"]: r for r in res["initRows"]}
    assert [r["id"] for r in res["initRows"]] == ["overnight", "morning", "afternoon", "evening"]
    assert by_id["overnight"]["avgTok"] == "600" and by_id["overnight"]["avgStp"] == "12"
    assert by_id["morning"]["avgTok"] == "1.2k" and by_id["afternoon"]["avgTok"] == "2k"
    assert by_id["overnight"]["quiet"] is True and by_id["overnight"]["delta"] == "Quiet"
    assert not by_id["morning"]["quiet"] and not by_id["afternoon"]["quiet"]
    assert by_id["afternoon"]["now"] is True and not any(by_id[k]["now"] for k in ("overnight", "morning", "evening"))
    assert by_id["afternoon"]["reset"] == {"text": "5h Reset", "title": "5h Reset at 16:30"}
    assert all(by_id[k]["reset"] is None for k in ("overnight", "morning", "evening"))
    assert all(r["autoCol"] == "auto_pct" and r["autoText"] == "0%" for r in res["initRows"])
    assert by_id["afternoon"]["has5hCls"] is True and by_id["afternoon"]["last5h"] == "\u21911.5k \u00b7 \u219330"
    for quiet_5h in ("overnight", "morning", "evening"):
        assert by_id[quiet_5h]["has5hCls"] is False and by_id[quiet_5h]["last5h"] == "\u2014"
    assert by_id["afternoon"]["peakHr"] == "14h"
    assert by_id["afternoon"]["topModel"] == "Gemini 3" and by_id["afternoon"]["hasDot"] is True
    assert all(r["reset"] is None and int(r["autoText"].rstrip("%")) > 0 and r["autoFillW"] != "0%" for r in res["demoRows"])
    assert "% automated" in (res["demoLegend"] or "") and "0% automated" not in (res["demoLegend"] or "")
    assert res["initAriaSort"] == ["order"]
    assert res["sortedAriaSort"] == [["avg_tok_hr", "descending"]]
    assert res["initAriaLive"] == 0 and res["ctrlAriaLive"] == 0
    assert res["selected"] == ["afternoon", None]
    f_by_id = {r["id"]: r for r in res["focusedRows"]}
    assert "is-focused" in f_by_id["afternoon"]["cls"]
    assert all("is-dimmed" in f_by_id[k]["cls"] for k in ("overnight", "morning", "evening"))
    assert res["noResetBtn"] is False and res["resetText"] == "All 24 Hours" and res["resetCalls"] == 1


def test_wave4_css_bounds_and_concise_footer_legend(tmp_path: Path) -> None:
    """Verify v9_bidirectional.css 740/1024 breakpoints, caliper col bounds, .v9-dp-last5h specificity, and concise icon key."""
    css = (V9_DIR / "v9_bidirectional.css").read_text(encoding="utf-8")
    assert "!important" not in css.lower()
    assert "@media (min-width: 740px)" in css and "@media (min-width: 1024px)" in css
    assert css.index(".v9-dp-table tbody td.v9-dp-last5h") > css.index(".v9-dp-table tbody td {")
    assert "min-inline-size: 148px; max-inline-size: 176px;" in css
    assert "min-inline-size: 92px; max-inline-size: 112px;" in css
    probe = r"""
const leg = V9.UiShared.renderTableFooterLegend("models", "tokens", {});
console.log(JSON.stringify({ leg }));
"""
    res = _run_node_vm(tmp_path, "ui_shared_legend.js", ["web/v9/v9_ui_shared.js"], probe)
    leg = res["leg"]
    assert "v9-table-footer-legend" in leg
    for tok in ("Window Tok / Step", "Overall Avg", "5h caret", "7d caret", "Tap row to solo"):
        assert tok in leg
    assert "Amber" not in leg and "Teal" not in leg


def test_demo_adapter_clears_hourly_horizons_on_scoped_views(tmp_path: Path) -> None:
    """v9_demo_adapter.js clears raw.hourly_horizons = null when scoping to a project."""
    rel_files = [
        "web/demo_snapshot.js", "web/v9/v9_state.js", "web/v9/v9_workspaces_state.js",
        "web/v9/v9_demo_docs.js", "web/v9/v9_demo_quota.js", "web/v9/v9_demo_recent.js",
        "web/v9/v9_demo_cadence.js", "web/v9/v9_demo_adapter.js",
    ]
    probe = r"""
const snap = ctx.AgyDemoSnapshot || ctx.DEMO_SNAPSHOT;
Object.values(snap.bundles || {}).forEach((b) => {
  if (b && typeof b === "object") b.hourly_horizons = { is_live: true, totals: { tokens: { span_avg: Array(24).fill(1000) }, steps: { span_avg: Array(24).fill(10) } } };
});
const tree = V9.DemoAdapter.getDemoWorkspaceTree();
const pid = tree.projects[0].project_id;
const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
const scopedB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, pid);
const demoTag = { quota_and_pools: { live_quota: { source: "demo_showcase" } } };
const synthHome = V9.DemoCadence.applyIfDemo(homeB?.hourly_horizons, demoTag);
const synthScoped = V9.DemoCadence.applyIfDemo(scopedB?.hourly_horizons, demoTag);
console.log(JSON.stringify({
  homeHasHorizons: Boolean(homeB && homeB.hourly_horizons),
  homeAuto: Boolean(synthHome && synthHome.has_automated),
  scopedHorizons: scopedB ? scopedB.hourly_horizons : "missing",
  synthScoped,
}));
"""
    res = _run_node_vm(tmp_path, "demo_horizons.js", rel_files, probe)
    assert res["homeHasHorizons"] is True and res["homeAuto"] is True
    assert res["scopedHorizons"] is None and res["synthScoped"] is None

