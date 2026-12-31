"""tests/test_v500_charts_and_heatmap.py — Wave 2 W2-E Stacked Bar Zero-Trim & Calendar-Year Heatmap Suite."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
V9_DIR = REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import polyglot_outline


def _run_node(tmp_path: Path, name: str, files: list[str], body: str) -> dict:
    probe = tmp_path / name
    loads = "\n".join(
        f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);'
        for f in files
    )
    script = f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const store = {{}};
const elems = {{}};
const mkEl = (id, tag = "div") => {{
  if (elems[id]) return elems[id];
  const attrs = {{}}, cls = new Set(), ds = {{}}, listeners = {{}};
  const el = {{
    id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", value: "", clientWidth: 960, clientHeight: 260,
    style: {{}}, dataset: ds,
    classList: {{
      add: (...c) => c.forEach((x) => cls.add(x)),
      remove: (...c) => c.forEach((x) => cls.delete(x)),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))),
      contains: (c) => cls.has(c),
    }},
    getAttribute: (k) => (k === "class" ? Array.from(cls).join(" ") : (attrs[k] !== undefined ? attrs[k] : null)),
    setAttribute: (k, v) => {{ attrs[k] = String(v); }},
    removeAttribute: (k) => {{ delete attrs[k]; }},
    addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    closest: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
  }};
  elems[id] = el;
  return el;
}};
const ctx = {{
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, Intl, URLSearchParams, WeakSet, WeakMap,
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => {{ fn(); return 1; }}, cancelAnimationFrame: () => {{}},
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  sessionStorage: {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }},
  innerWidth: 1440, location: {{ search: "", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState: () => {{}} }}, addEventListener: () => {{}}, removeEventListener: () => {{}}, dispatchEvent: () => {{}},
  CustomEvent: function(type, init) {{ return {{ type, detail: init && init.detail }}; }},
  document: {{
    documentElement: {{ dataset: {{ theme: "white" }}, getAttribute: () => "white", setAttribute: () => {{}} }},
    readyState: "complete",
    getElementById: (id) => mkEl(id),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {{}},
  }},
}};
ctx.window = ctx.globalThis = ctx;
{loads}
{body}
"""
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v500_charts_zero_trimming_intermixed_all_zero_and_locale(tmp_path: Path) -> None:
    """Stacked bars trim leading/trailing zero bins across Model/Subagent/Project, preserve intermixed zeros, handle all-zero safely, and honor V9.fmtDate/V9.fmtNum."""
    body = """
const V9 = ctx.AgyV9;
const C = V9.Charts;
const t = C.readThemeTokens();

// 1. Daily trimming: leading zeros, intermixed zero, trailing zeros
const dDays = ["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06", "2026-10-07"];
const dRes = C.binSeriesForDisplay(dDays, { carbon: [0, 0, 4, 0, 6, 0, 0], neon: [0, 0, 0, 0, 2, 0, 0] }, ["carbon", "neon"]);

// 2. Multi-week trimming (126 days <= 420 daily bucket cap -> daily): 3 leading zero weeks, intermixed zero days, 2 trailing zero weeks
const wDays = [];
const wCarbon = [];
const wNeon = [];
const startW = new Date(Date.UTC(2026, 0, 5)); // Mon Jan 5, 2026
for (let i = 0; i < 18 * 7; i++) {
  const wk = Math.floor(i / 7);
  const iso = new Date(startW.getTime() + i * 86400000).toISOString().slice(0, 10);
  wDays.push(iso);
  wCarbon.push(i % 7 === 0 && (wk === 3 || wk === 5 || wk === 14) ? 10 : 0);
  wNeon.push(i % 7 === 1 && wk === 5 ? 4 : 0);
}
const wRes = C.binSeriesForDisplay(wDays, { carbon: wCarbon, neon: wNeon }, ["carbon", "neon"]);

// 3. All-zero safety (both non-empty keys and empty keys)
const zRes = C.binSeriesForDisplay(dDays, { carbon: [0, 0, 0, 0, 0, 0, 0] }, ["carbon"]);
const zEmptyKeys = C.binSeriesForDisplay(dDays, {}, []);

// 4. End-to-end buildPrimaryDailyOptions across Model, Subagent, Project (plus project_sessions_series) + all-zero bundle
const captured = {};
ctx.echarts = {
  init: (host) => ({
    getDom: () => host, isDisposed: () => false, getWidth: () => 900, getHeight: () => 260,
    resize() {}, on() {}, dispatchAction() {}, dispose() {}, setOption(opt) { captured[host.id] = opt; },
  }),
};
const bundle = {
  period: { timeframe: "month", horizon_mode: "to_date" },
  model_series: {
    dates: dDays, keys: ["carbon", "neon"],
    layers: { carbon: [0, 0, 5, 0, 7, 0, 0], neon: [0, 0, 0, 0, 3, 0, 0] },
    token_layers: { carbon: [0, 0, 12.5, 0, 18.0, 0, 0], neon: [0, 0, 0, 0, 4.25, 0, 0] },
  },
  subagent_series: {
    dates: dDays, keys: ["neon-surgeon"],
    layers: { "neon-surgeon": [0, 0, 0, 9, 0, 2, 0] },
    token_layers: { "neon-surgeon": [0, 0, 0, 3.5, 0, 1.2, 0] },
  },
  project_hierarchy: {
    dates: dDays,
    top_projects: [{
      project_id: "p1", project_name: "Nexus", color_slot: 0,
      steps_series: [0, 8, 0, 0, 1, 0, 0],
      tokens_series: [0, 4.5, 0, 0, 0.5, 0, 0],
    }],
  },
};
V9.state.metric = "tokens";
V9.setDisplayPrefs({ dateFormat: "dmy", usdStyle: "cents" });
const [optModel, optSub, optProj] = C.buildPrimaryDailyOptions(bundle, "tokens", t, 900);
const modelNumTip = optModel.tooltip.valueFormatter(1234.5);
const modelNumY = optModel.yAxis.axisLabel.formatter(1234.5);

// 5. All-zero bundle renders cleanly without throwing
const zeroBundle = {
  period: { timeframe: "month", horizon_mode: "to_date" },
  model_series: { dates: dDays, keys: ["carbon"], layers: { carbon: Array(7).fill(0) } },
  subagent_series: { dates: dDays, keys: ["s1"], layers: { s1: Array(7).fill(0) } },
  project_hierarchy: { dates: dDays, top_projects: [{ project_id: "p1", project_name: "Empty", steps_series: Array(7).fill(0) }] },
};
C.renderAllCharts(zeroBundle);

// 6. Scoped project sessions chart also trims via binSeriesForDisplay
const scopedBundle = {
  period: { timeframe: "month", horizon_mode: "to_date" },
  model_series: bundle.model_series,
  subagent_series: bundle.subagent_series,
  project_scope: { project_id: "p1" },
  project_sessions_series: {
    dates: dDays, keys: ["s1"], labels: { s1: "Sess 1" }, colors: { s1: 0 },
    layers: { s1: [0, 0, 3, 0, 4, 0, 0] },
    token_layers: { s1: [0, 0, 1.5, 0, 2.0, 0, 0] },
  },
};
const [, , optScopedProj] = C.buildPrimaryDailyOptions(scopedBundle, "steps", t, 900);

// 7. Custom V9.fmtDate & V9.fmtNum overrides respected in tooltip & yAxis
V9.fmtDate = (iso) => `FMT(${iso})`;
V9.fmtNum = (val) => `NUM[${Number(val).toFixed(1)}]`;
const [optCustom] = C.buildPrimaryDailyOptions(bundle, "tokens", t, 900);

console.log(JSON.stringify({
  dRes, wLen: wRes.dates.length, wFirst: wRes.dates[0], wLast: wRes.dates[wRes.dates.length - 1], wNote: wRes.binNote,
  wIntermixedSum: wRes.layers.carbon[1] + wRes.layers.neon[1],
  zRes, zEmptyKeys,
  modelX: optModel.xAxis.data, modelTick0: optModel.xAxis.axisLabel.formatter(optModel.xAxis.data[0]),
  modelCarbon: optModel.series[0].data, modelNeon: optModel.series[1].data,
  modelNumTip, modelNumY,
  subX: optSub.xAxis.data, subData: optSub.series[0].data,
  projX: optProj.xAxis.data, projData: optProj.series[0].data,
  scopedProjX: optScopedProj.xAxis.data, scopedProjData: optScopedProj.series[0].data,
  zeroCapturedX: captured.v9ModelChart.xAxis.data,
  customX: optCustom.xAxis.data, customNum: optCustom.tooltip.valueFormatter(9.5),
}));
"""
    out = _run_node(tmp_path, "v500_charts.cjs", ["v9_state.js", "v9_analytics_state.js", "v9_project_view.js", "v9_charts.js"], body)

    assert out["dRes"]["dates"] == ["2026-10-03", "2026-10-04", "2026-10-05"]
    assert out["dRes"]["layers"]["carbon"] == [4, 0, 6]
    assert out["dRes"]["layers"]["neon"] == [0, 0, 2]
    assert out["wNote"] == "daily" and out["wLen"] == 78
    assert out["wFirst"] == "2026-01-26" and out["wLast"] == "2026-04-13"
    assert out["wIntermixedSum"] == 0
    assert out["zRes"] == {"dates": [], "layers": {"carbon": []}, "binNote": "daily"}
    assert out["zEmptyKeys"] == {"dates": [], "layers": {}, "binNote": "daily"}

    assert out["modelX"] == ["3 Oct 2026", "4 Oct 2026", "5 Oct 2026"]
    assert out["modelTick0"] == "3 Oct"
    assert out["modelCarbon"] == [12.5, 0, 18.0]
    assert out["modelNeon"] == [0, 0, 4.25]
    assert out["modelNumTip"] == "1,235" and out["modelNumY"] == "1,235"

    assert out["subX"] == ["4 Oct 2026", "5 Oct 2026", "6 Oct 2026"]
    assert out["subData"] == [3.5, 0, 1.2]
    assert out["projX"] == ["2 Oct 2026", "3 Oct 2026", "4 Oct 2026", "5 Oct 2026"]
    assert out["projData"] == [4.5, 0, 0, 0.5]
    assert out["scopedProjX"] == ["3 Oct 2026", "4 Oct 2026", "5 Oct 2026"]
    assert out["scopedProjData"] == [3, 0, 4]
    assert out["zeroCapturedX"] == []
    assert out["customX"] == ["FMT(2026-10-03)", "FMT(2026-10-04)", "FMT(2026-10-05)"]
    assert out["customNum"] == "NUM[9.5]"


def test_v500_heatmap_calendar_year_vs_rolling_and_locale(tmp_path: Path) -> None:
    """MTD/QTD/YTD normalize to Jan 1 - Dec 31 of end_date.year (with future placeholders); Rolling renders 52w ending today; V9.fmtDate/V9.fmtUsd honored."""
    body = """
const V9 = ctx.AgyV9;
const HM = V9.Heatmap;

// Partial cached snapshot: only Apr 1..Apr 15, 2026 provided
const partialApr = [];
for (let d = 1; d <= 15; d++) {
  const iso = `2026-04-${String(d).padStart(2, "0")}`;
  partialApr.push({ date: iso, weekday: (d + 1) % 7, steps: d * 100, tokens: d * 10000, cost_usd: d * 1.25, sessions: 2, in_window: true, future: false });
}

// 1. MTD/QTD/YTD pad cleanly to full Calendar Year 2026 (Mon 2025-12-29 .. Sun 2027-01-03)
const results = {};
for (const [tag, tf] of [["mtd", "month"], ["qtd", "quarter"], ["ytd", "year"]]) {
  V9.setDisplayPrefs({ dateFormat: "mdy", usdStyle: "auto" });
  const b = { period: { key: tag, timeframe: tf, horizon_mode: "to_date", start_date: "2026-04-01", end_date: "2026-04-15", anchor_date: "2026-04-15" }, heatmap_series: partialApr };
  const norm = HM.normalizeHeatmapSeries(partialApr, b);
  HM.renderHeatmap(b);
  const hostHtml = ctx.document.getElementById("v9HeatHost").innerHTML;
  const summaryTxt = ctx.document.getElementById("v9HeatSummary").textContent;
  const labels = Array.from(hostHtml.matchAll(/class="v9-heat-month-lbl"[^>]*>([^<]+)</g)).map((m) => m[1]);
  results[tag] = {
    first: norm.series[0].date, last: norm.series[norm.series.length - 1].date, len: norm.series.length,
    apr16: norm.series.find((x) => x.date === "2026-04-16"),
    jan1: norm.series.find((x) => x.date === "2026-01-01"),
    labels, summaryTxt, has53Grid: hostHtml.includes("grid-template-columns:repeat(53,"),
    hasMonSun: hostHtml.includes("<span>Mon</span>") && hostHtml.includes("<span>Sun</span>"),
  };
}

// 2. Rolling renders trailing 52 weeks ending today (even if given full Jan-Dec series!)
const full2026 = results.ytd.len === 371 ? HM.normalizeHeatmapSeries(partialApr, { period: { timeframe: "year", horizon_mode: "to_date", end_date: "2026-06-15", anchor_date: "2026-06-15" }, heatmap_series: partialApr }).series : [];
const rollBundle = {
  period: { key: "last_90d", timeframe: "quarter", horizon_mode: "rolling", start_date: "2026-03-17", end_date: "2026-06-15", anchor_date: "2026-06-15" },
  heatmap_series: full2026,
};
const rollNorm = HM.normalizeHeatmapSeries(full2026, rollBundle);
HM.renderHeatmap(rollBundle);
const rollSummary = ctx.document.getElementById("v9HeatSummary").textContent;
const rollHtml = ctx.document.getElementById("v9HeatHost").innerHTML;

// 3. Sunday-Jan-1 calendar year (2023) normalization check
const sun2023Norm = HM.normalizeHeatmapSeries([{ date: "2023-05-01", steps: 100, tokens: 1000, cost_usd: 1.0, future: false, in_window: true }], {
  period: { timeframe: "year", horizon_mode: "to_date", start_date: "2023-01-01", end_date: "2023-12-31", anchor_date: "2023-12-31" },
});

// 4. Mobile (390px) keeps >=52w full calendar grid (53w) with March visible, hidden weeks toggle, and no '$'
ctx.innerWidth = 390;
V9.state.heatPinned = false;
const marSeries = [{ date: "2026-03-10", steps: 250, tokens: 2500, cost_usd: 2.5, sessions: 1, future: false, in_window: true }];
HM.renderHeatmap({ period: { timeframe: "month", horizon_mode: "to_date", start_date: "2026-03-01", end_date: "2026-03-15", anchor_date: "2026-03-15" }, heatmap_series: marSeries });
const mobHtml = ctx.document.getElementById("v9HeatHost").innerHTML;
const mobWeeksBtnHidden = Boolean(ctx.document.getElementById("v9HeatWeeksBtn").hidden);

// 5. Locale formatter V9.fmtDate honored in formatCalendarDate, cell titles & inspect readout; '$' forbidden even if metric='cost'
ctx.innerWidth = 1440;
V9.state.heatPinned = false;
V9.setDisplayPrefs({ dateFormat: "dmy", usdStyle: "cents" });
V9.state.metric = "cost";
V9.state.heatSelectedDate = "2026-04-15";
HM.renderHeatmap({ period: { key: "current_month", timeframe: "month", horizon_mode: "to_date", start_date: "2026-04-01", end_date: "2026-04-15", anchor_date: "2026-04-15" }, heatmap_series: partialApr });
const dmyHtml = ctx.document.getElementById("v9HeatHost").innerHTML;
const dmyCalDate = HM.formatCalendarDate("2026-04-15");

V9.fmtDate = (iso) => `LOC(${iso})`;
V9.fmtUsd = (n) => `USD(${Number(n).toFixed(2)})`;
HM.renderHeatmap({ period: { key: "current_month", timeframe: "month", horizon_mode: "to_date", start_date: "2026-04-01", end_date: "2026-04-15", anchor_date: "2026-04-15" }, heatmap_series: partialApr });
const customHtml = ctx.document.getElementById("v9HeatHost").innerHTML;

console.log(JSON.stringify({
  results,
  rollLen: rollNorm.series.length, rollFirst: rollNorm.series[0].date, rollLast: rollNorm.series[rollNorm.series.length - 1].date,
  rollSummary, rollHas52Grid: rollHtml.includes("grid-template-columns:repeat(52,"),
  sun2023First: sun2023Norm.series[0].date, sun2023Last: sun2023Norm.series[sun2023Norm.series.length - 1].date, sun2023Len: sun2023Norm.series.length,
  mobHasMar10: mobHtml.includes('data-date="2026-03-10"'), mobHas53Grid: mobHtml.includes("grid-template-columns:repeat(53,"),
  mobWeeksBtnHidden, mobHasDollar: mobHtml.includes("$"),
  dmyCalDate, dmyHasDate: dmyHtml.includes("Wed, 15 Apr 2026"), dmyHasSteps: dmyHtml.includes("1,500 steps"), dmyHasDollar: dmyHtml.includes("$"),
  customHasDate: customHtml.includes("Wed, LOC(2026-04-15)"), customHasDollar: customHtml.includes("$") || customHtml.includes("USD("),
}));
"""
    out = _run_node(tmp_path, "v500_heatmap.cjs", ["v9_state.js", "v9_analytics_state.js", "v9_heatmap.js"], body)

    for tag in ("mtd", "qtd", "ytd"):
        r = out["results"][tag]
        assert r["first"] == "2025-12-29" and r["last"] == "2027-01-03" and r["len"] == 371
        assert r["apr16"]["future"] is True and r["apr16"]["level"] == -1
        assert r["jan1"]["future"] is False and r["jan1"]["level"] == 0 and r["jan1"]["in_window"] is False
        assert r["labels"] == ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        assert "2026 calendar (53w)" in r["summaryTxt"] and "15 active days in window" in r["summaryTxt"]
        assert r["has53Grid"] and r["hasMonSun"]

    assert out["rollLen"] == 364
    assert out["rollFirst"] == "2025-06-23" and out["rollLast"] == "2026-06-21"
    assert "Rolling 52w" in out["rollSummary"] and out["rollHas52Grid"]

    assert out["sun2023First"] == "2022-12-26" and out["sun2023Last"] == "2023-12-31" and out["sun2023Len"] == 371
    assert out["mobHasMar10"] and out["mobHas53Grid"] and out["mobWeeksBtnHidden"] and not out["mobHasDollar"]

    assert out["dmyCalDate"] == "Wed, 15 Apr 2026"
    assert out["dmyHasDate"] and out["dmyHasSteps"] and not out["dmyHasDollar"]
    assert out["customHasDate"] and not out["customHasDollar"]


def test_v500_owned_js_line_and_function_budgets() -> None:
    """Verify web/v9/v9_charts.js and web/v9/v9_heatmap.js stay <= 500 lines, <= 100L/fn, zero !important, zero emojis."""
    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    for fname in ("v9_charts.js", "v9_heatmap.js"):
        txt = (V9_DIR / fname).read_text(encoding="utf-8")
        lines = txt.splitlines()
        assert len(lines) <= 500, f"{fname} is {len(lines)} lines (> 500)"
        assert "!important" not in txt, f"!important found in {fname}"
        assert not pictograph_re.search(txt), f"Pictograph/emoji found in {fname}"
        _s, _f, syms = polyglot_outline.outline_code(".js", lines)
        over_100 = [sym["name"] for sym in syms if int(sym.get("lines") or 0) > 100]
        assert not over_100, f"{fname} functions > 100L: {over_100}"
