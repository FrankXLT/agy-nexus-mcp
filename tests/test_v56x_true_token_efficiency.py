"""Regression tests for v5.6.x True Token Efficiency (per-run tokens, log10 X-axis, equal-burn contours, trends, and showcase parity)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"

for _p in (str(SRC_DIR), str(REPO_ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from agy_nexus.speed_helpers import finalize_turn_state
from agy_nexus.speed_horizons import SCATTER_KEYS, bucket_scatter_runs, compute_horizon_stats, summarize_cohort
from agy_nexus.speed_telemetry import _build_run_record, _build_synthetic_turn, build_speed_first_pass_payload


def test_v56x_backend_per_run_tokens_iqr_horizons_and_slices() -> None:
    st = {"steps": 4, "in_tok": 1000, "cache_tok": 500, "tokens": -42, "active_s": 12.0, "ts": 1000.0, "start_ts": 988.0, "date": "2026-12-27", "edit_ops": 1, "rework_loops": 0, "failed_steps": 0, "gross_lines": 10, "surv_lines": 9}
    fin = finalize_turn_state(st)
    assert fin["tokens"] == 0

    syn = _build_synthetic_turn(
        {"day_tokens": {"2026-12-27": 45000}, "day_model_token_splits": {"2026-12-27": {"hydrogen": [5000, 30000, 10000]}}},
        ["2026-12-27"], {"2026-12-27": 4}, 1000.0, False,
    )
    assert syn["tokens"] == 45000 and syn["in_tok"] == 35000

    rec_fallback = _build_run_record(
        {"steps": 3, "in_tok": 12000, "cache_tok": 9000, "tokens": 0, "active_s": 9.0, "ts": 1000.0, "date": "2026-12-27", "edit_ops": 1, "rework_loops": 0, "failed_steps": 0, "gross_lines": 4, "surv_lines": 4},
        role_key="gemini-surgeon", raw_role="gemini-surgeon", cdata={}, meta_ts=1000.0,
        root_cid="cid-1", now_ep=1000.0, parent_model_map={}, main_mk="hydrogen",
        main_switch_date="", agent_target_map={}, model_labels={"hydrogen": "Gemini 4 Hydrogen"},
    )
    assert rec_fallback is not None and rec_fallback["_tok"] == 12000

    now_ep = 1_798_377_000.0
    items = [
        {"r": "gemini-surgeon", "m": "hydrogen", "ml": "Gemini 4 Hydrogen", "e": "medium", "b": "5h", "ts": now_ep - 600, "st": 10, "sps": 3.0, "dm": 0.5, "rw": 0, "fp": 100.0, "sv": 95.0, "sf": False, "rl": 0, "fs": 0, "eo": 2, "ch": 80.0, "_active_s": 30.0, "_gl": 10, "_sl": 9, "_age_s": 600.0, "_in": 10000, "_ch": 8000, "_tok": 10000},
        {"r": "gemini-surgeon", "m": "hydrogen", "ml": "Gemini 4 Hydrogen", "e": "medium", "b": "7d", "ts": now_ep - 90000, "st": 20, "sps": 4.0, "dm": 1.3, "rw": 0, "fp": 90.0, "sv": 90.0, "sf": False, "rl": 0, "fs": 0, "eo": 3, "ch": 85.0, "_active_s": 80.0, "_gl": 20, "_sl": 18, "_age_s": 90000.0, "_in": 50000, "_ch": 42500, "_tok": 50000},
        {"r": "gemini-surgeon", "m": "hydrogen", "ml": "Gemini 4 Hydrogen", "e": "medium", "b": "older", "ts": now_ep - 900000, "st": 40, "sps": 5.0, "dm": 3.3, "rw": 1, "fp": 70.0, "sv": 80.0, "sf": False, "rl": 1, "fs": 0, "eo": 4, "ch": 90.0, "_active_s": 200.0, "_gl": 40, "_sl": 32, "_age_s": 900000.0, "_in": 100000, "_ch": 90000, "_tok": 100000},
    ]
    summary = summarize_cohort(items)
    assert summary["total_tokens"] == 160000
    assert summary["tokens_per_run"] == 53333
    assert summary["median_tokens"] == 50000
    assert summary["p25_tokens"] <= summary["median_tokens"] <= summary["p75_tokens"]

    horizons = compute_horizon_stats(items)
    assert horizons["span"]["tokens_per_run"] == 53333
    assert horizons["7d"]["tokens_per_run"] == 30000
    assert horizons["5h"]["tokens_per_run"] == 10000

    assert "tk" in SCATTER_KEYS
    slices = bucket_scatter_runs(items, 86400, now_ep, {"hydrogen": "Gemini 4 Hydrogen"}, group_mode="role")
    assert slices and all(s["tk"] > 0 for s in slices)

    payload = build_speed_first_pass_payload({}, {}, s_iso="2026-12-01", e_iso="2026-12-27", now_ep=now_ep)
    assert payload["has_token_data"] is False


def test_v56x_speed_log_plot_trends_card_and_help_node_vm() -> None:
    files = [
        str(V9_DIR / "v9_speed_log.js"),
        str(V9_DIR / "v9_speed_difficulty.js"),
        str(V9_DIR / "v9_speed_trends.js"),
        str(V9_DIR / "v9_speed_runs.js"),
        str(V9_DIR / "v9_speed_plot.js"),
        str(V9_DIR / "v9_speed_card.js"),
        str(V9_DIR / "v9_plot_help.js"),
        str(V9_DIR / "v9_demo_speed.js"),
    ]
    js = f"""
const fs = require("fs"), vm = require("vm"), assert = require("assert");
function makeEl(tag, ns) {{
  const attrs = {{}}, children = [];
  return {{
    tagName: tag, namespaceURI: ns || "", attrs, children, childNodes: children, textContent: "", style: {{}}, dataset: {{}},
    className: "",
    classList: {{ add() {{}}, remove() {{}}, contains() {{ return false; }} }},
    setAttribute(k, v) {{ attrs[k] = String(v); }},
    getAttribute(k) {{ return attrs[k]; }},
    appendChild(c) {{ children.push(c); return c; }},
    insertBefore(c, r) {{ children.push(c); return c; }},
    addEventListener() {{}}, removeEventListener() {{}},
    querySelector() {{ return null; }}, querySelectorAll() {{ return []; }},
    getBoundingClientRect() {{ return {{ width: 640, height: 320, left: 0, top: 0 }}; }},
  }};
}}
const ctx = {{
  console, Math, Date, Number, String, Boolean, Array, Object, Set, Map, JSON, RegExp, isNaN, isFinite,
  parseFloat, parseInt, AbortController: class {{ constructor() {{ this.signal = {{}}; }} abort() {{}} }},
  HTMLElement: function HTMLElement() {{}},
  localStorage: {{ getItem() {{ return null; }}, setItem() {{}} }},
  requestAnimationFrame: (fn) => fn(),
  document: {{
    createElement: (t) => makeEl(t),
    createElementNS: (ns, t) => makeEl(t, ns),
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {{}},
  }},
}};
ctx.window = ctx; ctx.globalThis = ctx;
vm.createContext(ctx);
for (const f of {json.dumps(files)}) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);

const SL = ctx.V9SpeedLog;
assert.strictEqual(SL.isLogTokKey("tokens"), true);
assert.strictEqual(SL.isLogSpsKey("sps"), true);
assert.strictEqual(SL.isLogSpsKey("sec_per_step"), true);
assert.strictEqual(SL.isLogSpsKey("median_sps"), true);
assert.strictEqual(SL.isLogSpsKey("cache"), false);
assert.strictEqual(SL.isCacheTokView("tokens", "cache", "cache"), true);
assert.strictEqual(SL.isCacheTokView("tokens", "sps", "pace"), false);
assert.strictEqual(SL.fmtTokCompact(10000), "10k");
assert.strictEqual(SL.fmtTokCompact(1000000), "1M");
for (const [v, exp] of [[0.25, "0.25s"], [0.5, "0.5s"], [1, "1s"], [2.5, "2.5s"], [10, "10s"], [20, "20s"], [60, "60s"], [null, "--"]]) {{
  assert.strictEqual(SL.fmtSpsTick(v), exp);
}}
assert.ok(Math.abs(SL.effectiveUncachedLoad(100000, 80) - 28000) < 1e-6);
assert.strictEqual(SL.effectiveUncachedLoad(100000, 0), 100000);
assert.strictEqual(SL.effectiveUncachedLoad(100000, 100), 10000);

const dom = SL.computeLogDomain([3000, 15000, 120000, 400000]);
assert.ok(dom.ticks.length >= 2 && dom.ticks.length <= 6);
assert.strictEqual(dom.sx(0, 48, 600), null);
assert.strictEqual(dom.sx(-50, 48, 600), null);
assert.ok(dom.sx(10000, 48, 600) < dom.sx(100000, 48, 600));

const spsDom = SL.computeSpsLogDomain([0.5, 2, 18, 55]);
assert.ok(spsDom.ticks.length >= 2 && spsDom.ticks.length <= 6);
assert.ok(spsDom.ticks.every((t) => SL.fmtSpsTick(t).endsWith("s")));
assert.strictEqual(spsDom.sy(0, 30, 260), null);
assert.strictEqual(spsDom.sy(-1, 30, 260), null);
assert.ok(spsDom.sy(1, 30, 260) > spsDom.sy(20, 30, 260));
assert.ok(SL.computeSpsLogDomain([2.0]).ticks.length >= 2);

const levels = SL.pickContourLevels(dom.lo, dom.hi);
assert.ok(levels.length >= 2 && levels.length <= 3, "Expected 2-3 equal-burn contour levels");

const svg = makeEl("svg", "http://www.w3.org/2000/svg");
const layer = SL.renderEqualBurnContours(svg, {{
  x0: 48, x1: 600, y0: 30, y1: 260, loTok: dom.lo, hiTok: dom.hi,
  sx: (v) => dom.sx(v, 48, 600), sy: (pct) => 260 - (pct / 100) * 230,
}});
assert.ok(layer && layer.children.some((c) => c.attrs.class === "v9-speed-contour"));
assert.ok(layer.children.some((c) => c.attrs.class === "v9-speed-contour-lbl" && c.textContent.endsWith(" uncached eq")));

const T = ctx.V9.SpeedTrends;
for (const [inp, exp] of [
  ["ytd", "Y"], [{{ period: {{ preset: "52w" }} }}, "Y"], [{{ period: {{ timeframe: "year", horizon_mode: "to_date" }} }}, "Y"],
  ["qtd", "Q"], [{{ period: {{ preset: "90d" }} }}, "Q"], [{{ period: {{ timeframe: "quarter", horizon_mode: "to_date" }} }}, "Q"],
  ["mtd", "M"], [{{ period: {{ preset: "30d" }} }}, "M"], [{{ period: {{ timeframe: "month", horizon_mode: "to_date" }} }}, "M"],
  ["wtd", "W"], [{{ period: {{ preset: "7d" }} }}, "W"], [{{ period: {{ timeframe: "week", horizon_mode: "to_date" }} }}, "W"],
  ["today", "D"], [{{ period: {{ preset: "1d" }} }}, "D"],
  ["Dec 2026", "S"], [{{ period: {{ label: "Dec 2026" }} }}, "S"],
]) {{
  assert.strictEqual(T.resolveSpanLetter(inp), exp, "resolveSpanLetter failed for " + JSON.stringify(inp));
}}

const offsetItem = {{ runs: 30, clean_pct: 90, cache_pct: 80, tokens_per_run: 100000, sec_per_step: 4.0, horizons: {{ span: {{ runs: 30, cache_pct: 80, tokens_per_run: 100000, sec_per_step: 4.0 }}, "7d": {{ runs: 12, cache_pct: 72, tokens_per_run: 80000, sec_per_step: 2.0 }}, "5h": {{ runs: 4, cache_pct: 64, tokens_per_run: 35000, sec_per_step: 0.8 }} }} }};
const stops = T.buildTrendStops(offsetItem, "tokens", "cache", {{ period: {{ label: "MTD" }} }});
assert.strictEqual(stops.length, 3, "Expected distinct log-token stops 100k -> 80k -> 35k");
assert.strictEqual(JSON.stringify(stops.map((s) => s.label)), JSON.stringify(["M", "7d", "5h"]));
assert.strictEqual(JSON.stringify(T.buildTrendStops(offsetItem, "tokens", "cache", {{ period: {{ label: "QTD" }} }}).map((s) => s.label)), JSON.stringify(["Q", "7d", "5h"]));
assert.strictEqual(JSON.stringify(T.buildTrendStops(offsetItem, "tokens", "cache", {{ period: {{ label: "YTD" }} }}).map((s) => s.label)), JSON.stringify(["Y", "7d", "5h"]));
const spsStops = T.buildTrendStops(offsetItem, "tokens", "sps", {{ period: {{ label: "Dec 2026" }} }});
assert.strictEqual(JSON.stringify(spsStops.map((s) => s.label)), JSON.stringify(["S", "7d", "5h"]));
assert.strictEqual(JSON.stringify(spsStops.map((s) => s.y)), JSON.stringify([4.0, 2.0, 0.8]));

const overlapItem = {{ runs: 10, cache_pct: 80, tokens_per_run: 100000, sec_per_step: 2.5, horizons: {{ span: {{ runs: 10, cache_pct: 80, tokens_per_run: 100000, sec_per_step: 2.5 }}, "7d": {{ runs: 10, cache_pct: 80, tokens_per_run: 100000, sec_per_step: 2.5 }} }} }};
for (const [lbl, exp] of [["MTD", "M\u00b77d"], ["QTD", "Q\u00b77d"], ["YTD", "Y\u00b77d"], ["WTD", "W"], ["Dec 2026", "S\u00b77d"]]) {{
  const merged = T.buildTrendStops(overlapItem, "tokens", "cache", {{ period: {{ label: lbl }} }});
  assert.strictEqual(merged.length, 1);
  assert.strictEqual(merged[0].label, exp);
  const mergedSps = T.buildTrendStops(overlapItem, "tokens", "sps", {{ period: {{ label: lbl }} }});
  assert.strictEqual(mergedSps.length, 1);
  assert.strictEqual(mergedSps[0].label, exp);
}}
const zeroTokItem = {{ runs: 10, tokens_per_run: 0, cache_pct: 80, horizons: {{ span: {{ runs: 10, tokens_per_run: 0, cache_pct: 80 }}, "5h": {{ runs: 2, tokens_per_run: 25000, cache_pct: 70 }} }} }};
assert.strictEqual(JSON.stringify(T.buildTrendStops(zeroTokItem, "tokens", "cache", {{ period: {{ label: "MTD" }} }}).map((s) => s.label)), JSON.stringify(["5h"]));

const helpTxt = JSON.stringify(ctx.V9.PlotHelp.getContent("speed"));
assert.ok(helpTxt.includes("Cache Hit Rate") && helpTxt.includes("Efficiency Map"));

// Demo fallback emits positive tk + p25_tokens/p75_tokens + horizon tokens_per_run
const demoPayload = {{
  subagent_list: [{{ role: "gemini-surgeon", runs: 20, runs_7d: 10, runs_5h: 3, tokens: 400000, avg_tokens_per_run: 20000, rework_runs: 2 }}],
  model_usage_vs_target: [{{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", est_tokens: 400000 }}],
  project_hierarchy: {{ top_projects: [] }},
}};
ctx.V9DemoSpeed.decorateSpeed(demoPayload);
const r0 = demoPayload.speed_first_pass.by_role[0];
assert.ok(r0.tokens_per_run > 0 && r0.p25_tokens > 0 && r0.p75_tokens > r0.p25_tokens);
assert.ok(r0.horizons.span.tokens_per_run > 0);
assert.strictEqual(demoPayload.speed_first_pass.scatter_mode, "individual");
assert.ok(demoPayload.speed_first_pass.scatter_runs.length > 0);
assert.strictEqual(demoPayload.speed_first_pass.runs.length, 0);
const tkIdx = demoPayload.speed_first_pass.scatter_cols.indexOf("tk");
assert.ok(tkIdx >= 0 && demoPayload.speed_first_pass.scatter_runs.every((r) => r[tkIdx] > 0));

// Contours toggle: default ON on Cache Efficiency; hides when showContours=false
const hostOn = makeEl("div"), hostOff = makeEl("div");
hostOn.clientWidth = 640; hostOff.clientWidth = 640;
const plotData = {{
  by_role: [
    {{ key: "gemini-surgeon", label: "Gemini Surgeon", runs: 20, cache_pct: 82, clean_pct: 90, sps: 3.1, avg_steps: 24, tokens_per_run: 50000 }},
    {{ key: "test-auditor", label: "Test Auditor", runs: 15, cache_pct: 88, clean_pct: 95, sps: 2.0, avg_steps: 65, tokens_per_run: 300000 }},
  ],
  runs: [
    {{ r: "gemini-surgeon", b: "5h", ch: 82, fp: 90, sps: 3.1, st: 24, tk: 50000 }},
    {{ r: "test-auditor", b: "7d", ch: 88, fp: 95, sps: 2.0, st: 65, tk: 300000 }},
  ],
}};
const hasContourLayer = (h) => h.children.some((c) => c.tagName === "svg" && c.children.some((g) => g.attrs.class === "v9-speed-contour-layer" || g.attrs.class === "v9-speed-contours"));
ctx.V9.SpeedPlot.renderPlot(hostOn, {{ data: plotData, view: "subagents", xKey: "tokens", yKey: "cache", preset: "cache", showContours: true }});
ctx.V9.SpeedPlot.renderPlot(hostOff, {{ data: plotData, view: "subagents", xKey: "tokens", yKey: "cache", preset: "cache", showContours: false }});
assert.strictEqual(hasContourLayer(hostOn), true, "Contours must render by default on Cache Efficiency");
assert.strictEqual(hasContourLayer(hostOff), false, "Contours must hide when showContours=false");
const xTicksOf = (h) => {{
  const svg = h.children.find((c) => c.tagName === "svg");
  const tg = svg && svg.children.find((g) => g.attrs.class === "v9-speed-tick-layer");
  const lbls = tg ? tg.children.filter((el) => el.attrs.class === "v9-speed-tick-lbl" && Number.isFinite(Number(el.attrs.y))) : [];
  if (!lbls.length) return [];
  const maxY = Math.max(...lbls.map((el) => Number(el.attrs.y)));
  return lbls.filter((el) => Math.abs(Number(el.attrs.y) - maxY) < 0.5).map((el) => el.textContent);
}};
const decData = {{
  by_role: [{{ key: "gemini-surgeon", label: "Surgeon", runs: 5, sps: 3.0, cache_pct: null, tokens_per_run: 50000 }}, {{ key: "test-auditor", label: "Auditor", runs: 5, sps: 0, cache_pct: 80, tokens_per_run: 50000 }}],
  by_model: [{{ key: "carbon", label: "Carbon", runs: 10, sps: 2.0, cache_pct: 80, tokens_per_run: 50000 }}],
  model_runs: [{{ r: "gemini-surgeon", m: "carbon", b: "5h", ch: null, fp: 90, sps: 3.0, tk: 20000000 }}, {{ r: "test-auditor", m: "carbon", b: "7d", ch: 85, fp: 95, sps: 0, tk: 1000 }}],
  runs: [{{ r: "gemini-surgeon", b: "5h", ch: null, fp: 90, sps: 3.0, tk: 20000000 }}, {{ r: "test-auditor", b: "7d", ch: 85, fp: 95, sps: 0, tk: 1000 }}],
}};
const hostDecS = makeEl("div"), hostDecM = makeEl("div"); hostDecS.clientWidth = 760; hostDecM.clientWidth = 760;
ctx.V9.SpeedPlot.renderPlot(hostDecS, {{ data: decData, view: "subagents", xKey: "tokens", yKey: "cache", preset: "cache", showContours: true }});
ctx.V9.SpeedPlot.renderPlot(hostDecM, {{ data: decData, view: "models", xKey: "tokens", yKey: "cache", preset: "cache", showContours: true }});
const xtS = xTicksOf(hostDecS), xtM = xTicksOf(hostDecM);
assert.ok(xtS.length >= 2 && JSON.stringify(xtS) === JSON.stringify(xtM), "X ticks must stay identical across views despite null Y values: " + JSON.stringify({{ xtS, xtM }}));
assert.strictEqual(ctx.V9.SpeedCard.getState().preset, "cache", "Default preset must be cache");
assert.strictEqual(ctx.V9.SpeedCard.getState().showContours, true, "Default showContours must be true");

// Persisted OFF in localStorage v9_speed_show_contours survives reload; all legacy presets force to "cache"; "spread" sanitizes to "scatter"
for (const legacy of ["pace", "execution_pace", "task_difficulty", "difficulty", "first_pass", "survival", "rework"]) {{
  const lsStore = {{ v9_speed_show_contours: "0", agy_v9_speed_card: JSON.stringify({{ overlay: "spread", preset: legacy }}) }};
  const card2 = makeEl("article");
  const ctx2 = Object.assign({{}}, ctx, {{
    localStorage: {{ getItem: (k) => (k in lsStore ? lsStore[k] : null), setItem: (k, v) => {{ lsStore[k] = String(v); }} }},
    document: Object.assign({{}}, ctx.document, {{ getElementById: (id) => (id === "v9SpeedCard" ? card2 : null) }}),
  }});
  ctx2.window = ctx2; ctx2.globalThis = ctx2; ctx2.AgyV9 = {{}}; ctx2.V9 = ctx2.AgyV9;
  vm.createContext(ctx2);
  vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_speed_card.js"))}, "utf8"), ctx2);
  assert.strictEqual(ctx2.V9.SpeedCard.getState().preset, "cache", "Legacy preset must migrate to cache: " + legacy);
  assert.strictEqual(ctx2.V9.SpeedCard.getState().effectivePreset, "cache", "effectivePreset must be cache: " + legacy);
  assert.strictEqual(JSON.parse(lsStore.agy_v9_speed_card).preset, "cache", "localStorage preset must rewrite to cache: " + legacy);
  assert.strictEqual(ctx2.V9.SpeedCard.getState().showContours, false, "Reload must restore v9_speed_show_contours=0");
  assert.strictEqual(ctx2.V9.SpeedCard.getState().overlay, "scatter", "Saved spread must sanitize to scatter");
  if (legacy === "first_pass") {{
    const plotHost2 = makeEl("div");
    card2.querySelector = (s) => (s === "#v9SpeedPlotHost" ? plotHost2 : null);
    ctx2.V9.SpeedCard.render({{ speed_first_pass: Object.assign({{ total_runs: 35 }}, plotData) }});
    assert.strictEqual(ctx2.V9.SpeedCard.getState().effectivePreset, "cache", "effectivePreset must be cache when cache data exists");
    assert.ok(!card2.innerHTML.includes("data-speed-preset-select") && !card2.innerHTML.includes('value="first_pass"'));
    assert.ok(card2.innerHTML.includes('data-speed-overlay="scatter"') && card2.innerHTML.includes('>Runs<'));
    assert.ok(card2.innerHTML.includes('data-speed-overlay="off"') && card2.innerHTML.includes('>Off<'));
    assert.ok(!card2.innerHTML.includes('data-speed-overlay="spread"') && !card2.innerHTML.includes('>Spread<'));
    ctx2.V9.SpeedCard.render({{ speed_first_pass: Object.assign({{ total_runs: 35, has_cache_data: false }}, plotData) }});
    assert.strictEqual(ctx2.V9.SpeedCard.getState().effectivePreset, "cache", "effectivePreset stays cache when has_cache_data=false");
    assert.ok(!card2.innerHTML.includes("data-speed-preset-select") && plotHost2.innerHTML.includes("No cache hit data in this window."));
    const hostEmpty = makeEl("div"); hostEmpty.clientWidth = 640;
    ctx.V9.SpeedPlot.renderPlot(hostEmpty, {{ data: Object.assign({{ has_cache_data: false }}, plotData), view: "subagents" }});
    assert.ok(hostEmpty.children.some((c) => c.className === "v9-speed-empty" && c.textContent === "No cache hit data in this window."));
  }}
}}
console.log("VM_OK");
"""
    proc = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    assert "VM_OK" in proc.stdout


def test_v56x_registration_budgets_and_demo_snapshot_tokens() -> None:
    from agy_nexus.web_routes import PWA_ASSETS
    import build_web_bundles as bwb

    assert "v9/v9_speed_log.js" in PWA_ASSETS and "v9/v9_speed_runs.js" in PWA_ASSETS
    studio_sources = next(srcs for name, _kind, srcs in bwb.BUNDLE_SPECS if name == "v9_studio_js")
    assert "web/v9/v9_speed_log.js" in studio_sources and "web/v9/v9_speed_runs.js" in studio_sources
    selftest_txt = (SRC_DIR / "agy_nexus" / "selftest_runner.py").read_text(encoding="utf-8")
    assert "v9/v9_speed_log.js" in selftest_txt and "v9/v9_speed_runs.js" in selftest_txt

    # Phase 3 Uncached Equivalent labels, Contours toggle & 390px Show All toolbar fit guards
    card_js = (V9_DIR / "v9_speed_card.js").read_text(encoding="utf-8")
    plot_js = (V9_DIR / "v9_speed_plot.js").read_text(encoding="utf-8")
    help_js = (V9_DIR / "v9_plot_help.js").read_text(encoding="utf-8")
    card_css = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8")
    assert "Uncached equivalent contours: equal full-price token burn (cached = 10%, uncached = 100%; down-left = leaner)" in card_js
    assert "1 dot = 1 run" in card_js and "data-speed-contours-toggle" in card_js and "v9_speed_show_contours" in card_js
    bridge_sec = card_js.split("function buildBridgeBarHtml", 1)[1].split("function renderTableHtml", 1)[0]
    legend_sec = card_js.split("function renderFooterLegendHtml", 1)[1].split("function rerenderActive", 1)[0]
    assert "data-speed-contours-toggle" in bridge_sec and "data-speed-contours-toggle" not in legend_sec
    assert 'ovBtn("scatter", "Runs")' in bridge_sec and 'ovBtn("off", "Off")' in bridge_sec
    assert '"spread"' not in card_js and "Spread" not in bridge_sec
    assert '"Uncached Equivalent"' in plot_js and "Effective Uncached Load" not in plot_js and "o.showContours !== false" in plot_js
    assert 'replace(/[\\s.-]+/g, "_")' in plot_js
    assert "Uncached Equivalent" in help_js and "Effective Uncached" not in help_js
    assert "st.effectivePreset || st.preset" in help_js
    assert "@media (max-width: 440px)" in card_css and ".v9-speed-leg-contour" in card_css and ".v9-speed-contour-toggle" in card_css

    for p in (
        SRC_DIR / "agy_nexus" / "speed_helpers.py",
        SRC_DIR / "agy_nexus" / "speed_horizons.py",
        SRC_DIR / "agy_nexus" / "speed_telemetry.py",
        V9_DIR / "v9_speed_log.js",
        V9_DIR / "v9_speed_difficulty.js",
        V9_DIR / "v9_speed_difficulty.css",
        V9_DIR / "v9_speed_runs.js",
        V9_DIR / "v9_speed_plot.js",
        V9_DIR / "v9_speed_trends.js",
        V9_DIR / "v9_speed_card.js",
        V9_DIR / "v9_speed_card.css",
        V9_DIR / "v9_demo_speed.js",
        V9_DIR / "v9_plot_help.js",
    ):
        lines = p.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 500, f"{p.name} exceeded 500L ({len(lines)}L)"
        if p.suffix in {".js", ".css"}:
            txt = "\n".join(lines)
            assert "!important" not in txt, f"!important found in {p.name}"
            assert "Operator" not in txt, f"Operator found in {p.name}"
            if p.name in {"v9_speed_log.js", "v9_speed_difficulty.js", "v9_speed_runs.js", "v9_speed_plot.js", "v9_speed_trends.js"}:
                assert "innerHTML" not in txt, f"innerHTML found in {p.name}"

    snap_js = (
        "const fs=require('fs'), vm=require('vm');"
        f"const ctx={{window:{{}}}}; vm.runInNewContext(fs.readFileSync({json.dumps(str(WEB_DIR / 'demo_snapshot.js'))},'utf8'), ctx);"
        "const bs=ctx.window.DEMO_SNAPSHOT.bundles;"
        "const out=Object.entries(bs).map(([k,b])=>{const s=b.speed_first_pass||{},tkIdx=(s.scatter_cols||[]).indexOf('tk');return {k,hasTok:Boolean(s.has_token_data),roleTok:(s.by_role?.[0]?.tokens_per_run||0),p25:(s.by_role?.[0]?.p25_tokens||0),p75:(s.by_role?.[0]?.p75_tokens||0),sliceTk:(s.scatter_mode==='individual'&&tkIdx>=0?(s.scatter_runs?.[0]?.[tkIdx]||0):(s.runs?.[0]?.tk||0))};});"
        "console.log(JSON.stringify(out));"
    )
    proc = subprocess.run(["node", "-e", snap_js], capture_output=True, text=True, check=True)
    rows = json.loads(proc.stdout.strip())
    assert len(rows) == 7
    for row in rows:
        if row["hasTok"]:
            assert row["roleTok"] > 0 and row["p75"] >= row["p25"] > 0 and row["sliceTk"] > 0, row
    assert any(row["hasTok"] for row in rows)
