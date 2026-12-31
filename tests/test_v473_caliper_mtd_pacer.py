#!/usr/bin/env python3
"""tests/test_v473_caliper_mtd_pacer.py — AGY-Nexus v4.7.3 Caliper Ruler, MTD Plots, Pacer Burndowns & 6 Polish Fixes."""
from __future__ import annotations

from datetime import date, datetime
import html as html_mod
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
V9_DIR = REPO_ROOT / "web" / "v9"
WEB_DIR = REPO_ROOT / "web"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import ascii_default, config as cfg, cost_ledger, gemini_budget, handoff_queue, lane_guard, model_pricing, quota_history, relay_store, stream_drops
from agy_nexus.error_telemetry import CATEGORY_KEYS, ERROR_CATEGORIES
from agy_nexus.telemetry_scanner import DISPLAY_TZ


def _run_node(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    """Run a self-contained Node VM probe loading selected web/v9 modules."""
    harness = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, cssVars = {{}}, store = {{}};
const mkEl = (id, tag = "div") => (elems[id] = elems[id] || {{
  id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", open: false, hidden: false, disabled: false,
  style: {{}}, attrs: {{ id }}, dataset: {{}}, children: [], clientWidth: 680, clientHeight: 240, tHead: null,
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


def test_v473_caliper_nice_ceiling_and_shared_scales(tmp_path: Path) -> None:
    """Verify 50/75/100 nice-ceiling scaleMax, pure label headers, prev tether suppression, and 4-table parity."""
    body = """
const CB = V9.CaliperBars;
const s50a = CB.computeTableScaleMax([{ sharePct: 40, targetPct: 50, last5hPct: 48, prev5hPct: 49 }]);
const s50b = CB.computeTableScaleMax([{ share_pct: 12, last_7d: { pct: 50 }, prev_7d: { share_pct: 45 } }]);
const s75a = CB.computeTableScaleMax([{ sharePct: 12, last5hPct: 51 }]);
const s75b = CB.computeTableScaleMax([{ prev7dPct: 75 }]);
const s100a = CB.computeTableScaleMax([{ targetPct: 76 }]);
const s100b = CB.computeTableScaleMax([{ prev5hPct: 82 }]);

const hdr50 = CB.formatShareHeaderHtml("MTD Share · 5h/7d", 50);
const hdr75 = CB.formatShareHeaderHtml("Share · 5h/7d", 75);
const hdr100 = CB.formatShareHeaderHtml("Share · 5h/7d", 100);

const barScaled = CB.renderCaliperShareBar({ sharePct: 40, targetPct: 25, last5hPct: 35, prev5hPct: 30, scaleMax: 50, color: "#2563EB", spanTag: "MTD" });
const barSmallQuiet = CB.renderCaliperShareBar({ sharePct: 8, last5hPct: 9.0, prev5hPct: 7.5, last7dPct: 10.0, prev7dPct: 8.6, scaleMax: 50, color: "#2563EB" });
const barSmallJump = CB.renderCaliperShareBar({ sharePct: 8, last5hPct: 11.0, prev5hPct: 7.5, scaleMax: 50, color: "#2563EB" });
const barLargeQuiet = CB.renderCaliperShareBar({ sharePct: 12, last5hPct: 13.0, prev5hPct: 12.2, scaleMax: 50, color: "#2563EB" });

const mkTbl = (bodyId, tblId) => {
  const th = mkEl(`${tblId}_head`, "thead"), tbl = mkEl(`${tblId}_tbl`, "table"), tb = mkEl(bodyId, "tbody");
  tbl.tHead = th; tbl.dataset.v9Table = tblId; tb.closest = (s) => (s === "table" ? tbl : null);
  return { th, tb };
};
const mDom = mkTbl("v9ModelTableBody", "models"), sDom = mkTbl("v9SubagentTableBody", "subagents");
const pWrap = mkEl("v9ProjTableWrap"), pTitle = mkEl("v9ProjPlotTitle");

const bundle = {
  period: { timeframe: "month", horizon_mode: "to_date", label: "MTD" },
  kpis: { window_steps: 100, window_tokens: 1000, window_cost_usd: 1.0 },
  quota_and_pools: { pools: { google: { status: "HEALTHY" } } },
  model_usage_vs_target: [
    { model_key: "carbon", label: "Gemini 4 Carbon", pool_key: "google", actual_calls: 42, actual_pct: 42, target_pct: 40, est_tokens: 420, est_cost_usd: 0.4, last_5h: { steps_pct: 48, live: true }, last_7d: { steps_pct: 38, live: true } },
    { model_key: "hydrogen", label: "Gemini 4 Hydrogen", pool_key: "google", actual_calls: 38, actual_pct: 38, target_pct: 35, est_tokens: 380, est_cost_usd: 0.4, last_5h: { steps_pct: 30, live: true }, last_7d: { steps_pct: 34, live: true } },
    { model_key: "sonnet", label: "Claude Sonnet 5.5", pool_key: "partner", actual_calls: 20, actual_pct: 20, target_pct: 25, est_tokens: 200, est_cost_usd: 0.2, last_5h: { steps_pct: 22, live: true }, last_7d: { steps_pct: 28, live: true } },
  ],
  subagent_list: [
    { role: "gemini-surgeon", runs: 5, steps: 60, share_pct: 60, tokens: 500, est_cost_usd: 0.5, dominant_model_label: "Gemini Helium", last_5h: { steps_pct: 55, live: true }, last_7d: { steps_pct: 58, live: true } },
    { role: "gemini-specialist", runs: 4, steps: 40, share_pct: 40, tokens: 300, est_cost_usd: 0.3, dominant_model_label: "Gemini 4 Neon", last_5h: { steps_pct: 45, live: true }, last_7d: { steps_pct: 42, live: true } },
  ],
  project_hierarchy: {
    dates: ["2026-12-01"], active_projects_count: 2, idle_projects_count: 0,
    top_projects: [
      { project_id: "p1", project_name: "Alpha", window_steps: 45, share_pct: 45, window_tokens: 450, window_cost_usd: 0.5, active_sessions_count: 2, total_sessions: 3, last_5h: { steps_pct: 48, live: true }, last_7d: { steps_pct: 40, live: true } },
      { project_id: "p2", project_name: "Beta", window_steps: 35, share_pct: 35, window_tokens: 350, window_cost_usd: 0.3, active_sessions_count: 1, total_sessions: 2, last_5h: { steps_pct: 32, live: true }, last_7d: { steps_pct: 36, live: true } },
    ],
  },
};
V9.WorkloadTables.renderModelSection(bundle);
V9.WorkloadTables.renderSubagentSection(bundle);
V9.ProjectView.renderTopProjectsTable(bundle, {});
const pHtml = pWrap.innerHTML;
V9.ProjectView.renderProjectSessionsCard({
  ...bundle,
  project_scope: { project_id: "p1", project_name: "Alpha", active_sessions_count: 0, total_sessions: 0 },
  project_sessions_series: { sessions: [] },
  model_breakdown: [
    { model_key: "carbon", label: "Gemini 4 Carbon", pool_key: "google", steps: 62, steps_pct: 62, tokens: 600, cost_usd: 0.6, last_5h: { steps_pct: 65, live: true }, last_7d: { steps_pct: 60, live: true } },
    { model_key: "sonnet", label: "Claude Sonnet 5.5", pool_key: "partner", steps: 38, steps_pct: 38, tokens: 400, cost_usd: 0.4, last_5h: { steps_pct: 35, live: true }, last_7d: { steps_pct: 40, live: true } },
  ],
}, {});
console.log(JSON.stringify({
  scales: [s50a, s50b, s75a, s75b, s100a, s100b],
  hdr50, hdr75, hdr100, barScaled, barSmallQuiet, barSmallJump, barLargeQuiet,
  mHead: mDom.th.innerHTML, mBody: mDom.tb.innerHTML,
  sHead: sDom.th.innerHTML, sBody: sDom.tb.innerHTML,
  pHtml, sessHtml: pWrap.innerHTML, sessTitle: pTitle.textContent,
}));
"""
    out = _run_node(
        tmp_path, "v473_calipers.cjs",
        ["v9_state.js", "v9_table_sort.js", "v9_spark_bars.js", "v9_caliper_bars.js", "v9_opposing_caliper.js", "v9_workload_tables.js", "v9_project_view.js"],
        body,
    )
    assert out["scales"] == [50, 50, 75, 75, 100, 100]
    assert out["hdr50"] == '<span class="v9-th-lbl">MTD Share</span> <span class="v9-th-scale">· 0–50%</span>'
    assert out["hdr75"] == '<span class="v9-th-lbl">Share</span> <span class="v9-th-scale">· 0–75%</span>'
    assert out["hdr100"] == '<span class="v9-th-lbl">Share · 5h/7d</span>'

    scaled = out["barScaled"]
    assert 'v9-spk-rail is-scaled" data-scale-max="50"' in scaled
    assert "v9-caliper-midtick" in scaled and "v9-caliper-endcap" in scaled
    assert "inline-size:80.0%" in scaled and "inset-inline-start:50.0%" in scaled

    assert "v9-caliper-prev" not in out["barSmallQuiet"] and "v9-caliper-tether" not in out["barSmallQuiet"]
    assert "v9-caliper-prev" in out["barSmallJump"] and "v9-caliper-tether" in out["barSmallJump"]
    assert "v9-caliper-prev" in out["barLargeQuiet"] and "v9-caliper-tether" in out["barLargeQuiet"]

    assert 'class="v9-tps-col-bar v9-col-tps"' in out["mHead"] and "Tok / Step" in out["mHead"] and 'class="v9-th-scale"' in out["mHead"] and "v9-col-prog-740" in out["mHead"] and "v9-col-prog-1024" not in out["mHead"] and "v9-spk-track" in out["mBody"]
    assert 'class="v9-tps-col-bar v9-col-tps"' in out["sHead"] and "Tok / Step" in out["sHead"] and 'class="v9-th-scale"' in out["sHead"] and "v9-col-prog-740" in out["sHead"] and "v9-col-prog-1024" not in out["sHead"] and "v9-spk-track" in out["sBody"]
    assert 'class="v9-tps-col-bar v9-col-tps"' in out["pHtml"] and "Tok / Step" in out["pHtml"] and 'class="v9-th-scale"' in out["pHtml"] and "v9-col-prog-740" in out["pHtml"] and "v9-col-prog-1024" in out["pHtml"] and "v9-spk-track" in out["pHtml"] and 'data-col="cost"' not in out["pHtml"]
    assert "v9ProjModelBreakdownHost" not in out["sessHtml"] and 'data-col="cost"' not in out["sessHtml"] and "Project Sessions" in out["sessTitle"]


def test_v473_mtd_error_summary_granularity() -> None:
    """Verify stream_drops.aggregate_error_summary emits 24 hourly buckets on 1d/2d spans and daily buckets on 7d."""
    now_dt = datetime(2026, 12, 1, 14, 30, tzinfo=DISPLAY_TZ)
    ev = {"category": "rate_limit_429", "ts": now_dt.timestamp(), "model_key": "carbon", "source": "ide"}
    kw = dict(eff_tz=DISPLAY_TZ, now_ep=now_dt.timestamp(), total_calls=100, error_categories=ERROR_CATEGORIES, category_keys=CATEGORY_KEYS, db_convs={}, specs={})

    res_1d = stream_drops.aggregate_error_summary([ev], start_d=date(2026, 12, 1), end_d=date(2026, 12, 1), **kw)
    assert res_1d["granularity"] == "hourly"
    assert len(res_1d["daily_stacked"]) == 24
    assert res_1d["daily_stacked"][0]["date"] == "2026-12-01 00:00"
    assert res_1d["daily_stacked"][-1]["date"] == "2026-12-01 23:00"
    assert res_1d["daily_stacked"][14]["rate_limit_429"] == 1

    res_2d = stream_drops.aggregate_error_summary([ev], start_d=date(2026, 11, 30), end_d=date(2026, 12, 1), **kw)
    assert res_2d["granularity"] == "hourly"
    assert len(res_2d["daily_stacked"]) == 24
    assert res_2d["daily_stacked"][0]["date"] == "2026-11-30 00:00"
    assert res_2d["daily_stacked"][1]["date"] == "2026-11-30 02:00"
    assert res_2d["daily_stacked"][-1]["date"] == "2026-12-01 22:00"

    res_7d = stream_drops.aggregate_error_summary([ev], start_d=date(2026, 11, 25), end_d=date(2026, 12, 1), **kw)
    assert res_7d["granularity"] == "daily"
    assert len(res_7d["daily_stacked"]) == 7
    assert res_7d["daily_stacked"][-1]["date"] == "2026-12-01"


def test_v473_mtd_errors_strip_and_billing_whisker(tmp_path: Path) -> None:
    """Verify 24-slot hourly errors strip <=20px width + distinct labels, and 1-day MTD dashed Active Avg whisker."""
    body = """
const card = mkEl("v9ErrorsCard", "article");
const slots = Array.from({ length: 24 }, (_, h) => ({
  date: `2026-12-01 ${String(h).padStart(2, "0")}:00`,
  total: h === 14 ? 3 : 0, rate_limit_429: h === 14 ? 3 : 0,
  provider_overload_5xx: 0, timeout_stream_drop: 0, context_token_limit: 0, auth_budget_offline: 0,
}));
V9.ErrorsCard.render({
  error_summary: {
    granularity: "hourly", total_errors: 3, total_calls: 120, success_rate_pct: 97.56,
    daily_stacked: slots, stream_drops: { total: 0, by_hop: {} }, canceled_interrupted: { total: 0 },
    by_category: [{ key: "rate_limit_429", count: 3, pct_of_calls: 2.5, sources: ["ide"], top_models: [{ label: "Carbon" }], last_seen_ts: Date.now() / 1000 }],
  },
});

const rows = Array.from({ length: 24 }, (_, h) => ({ min: h === 14 ? 10 : 0, avg: h === 14 ? 10 : 0, max: h === 14 ? 10 : 0, last_24h: h === 14 ? 10 : 0, active_days: h === 14 ? 1 : 0 }));
const mtdBundle = {
  period: { timeframe: "month", horizon_mode: "to_date", start_date: "2026-12-01", end_date: "2026-12-01", total_days: 1 },
  kpis: { active_days: 1 },
  hourly_whiskers: { hours: Array.from({ length: 24 }, (_, h) => `${String(h).padStart(2, "0")}h`), active_days_count: 1, has_last_24h: true, steps: rows, tokens: rows, cost: rows },
};
const whisker = V9.Billing.buildCadenceWhiskerOption(mtdBundle, "steps", { text: "#0F172A", sub: "#334155", muted: "#475569", spine: "#CBD5E1", grid: "#E2E8F0", elev: "#F8FAFC", surface: "#FFF" }, 680);
console.log(JSON.stringify({ errHtml: card.innerHTML, whisker }));
"""
    out = _run_node(tmp_path, "v473_mtd_plots.cjs", ["v9_state.js", "v9_errors_card.js", "v9_billing.js"], body)
    widths = [float(w) for w in re.findall(r'<rect[^>]*\bwidth="([0-9.]+)"', out["errHtml"])]
    assert widths and all(w <= 20.0 for w in widths)
    xlabels = re.findall(r'<span class="v9-err-plot-xlabel[^"]*">([^<]+)</span>', out["errHtml"])
    assert len(xlabels) == 3 and len(set(xlabels)) == 3 and xlabels == ["00:00", "12:00", "23:00"]
    assert all("12-01" not in lbl for lbl in xlabels)
    yticks = re.findall(r'<span class="v9-err-plot-ytick[^"]*">([^<]+)</span>', out["errHtml"])
    assert yticks == ["3", "1.5", "0"]
    grid_lines = re.findall(r'<line class="v9-err-plot-grid"[^>]*stroke-dasharray="3 3"[^>]*/>', out["errHtml"])
    assert len(grid_lines) == 4
    assert 'class="v9-err-plot-bar"' in out["errHtml"] and 'stroke-width="1"' in out["errHtml"]

    series = out["whisker"]["opt"]["series"]
    assert len(series) == 1
    assert series[0]["name"] == "Active Avg" and series[0]["type"] == "line"
    assert series[0]["lineStyle"]["type"] == "dashed" and series[0]["symbol"] == "circle"
    leg_names = [d["name"] for d in out["whisker"]["opt"]["legend"]["data"]]
    assert leg_names == ["Active Avg"]


def test_v473_pacer_backfill_and_api_monotonic(tmp_path: Path) -> None:
    """Verify quota_history backfill with telemetry/0-step/early_refill and monotonic _spend_series."""
    base_ep = datetime(2026, 12, 1, 10, 0, tzinfo=DISPLAY_TZ).timestamp()
    eval_ep = base_ep + 3 * 3600.0
    reset_ep = base_ep + 5 * 3600.0
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir()

    def _seed_hist(early_refill: bool) -> None:
        doc = {
            "schema_version": 1, "retention_days": 35, "updated_epoch": eval_ep,
            "buckets": {
                "google_5h": {
                    "id": "google_5h", "label": "Gemini 5h", "pool": "google", "window": "5h", "window_seconds": 18000,
                    "last_obs": {"ts": eval_ep, "remaining_pct": 60.0, "reset_epoch": reset_ep, "elapsed_pct": 60.0, "standby": False},
                    "active_cycle": {
                        "cycle_id": "g5_1", "started_ts": base_ep, "reset_epoch": reset_ep, "opened_by_early_refill": early_refill,
                        "points": [{"ts": quota_history._iso_utc(base_ep + 7200), "epoch": base_ep + 7200, "elapsed_hours": 2.0, "elapsed_pct": 40.0, "remaining_pct": 60.0, "used_pct": 40.0}],
                    },
                    "closed_cycles": [],
                },
            },
        }
        (bg_dir / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(doc), encoding="utf-8")

    # 1. With telemetry slot_1h_models steps between started_ts and earliest_ts
    _seed_hist(early_refill=False)
    slot_a = datetime.fromtimestamp(base_ep + 600, tz=DISPLAY_TZ).strftime("%Y-%m-%dT%H")
    slot_b = datetime.fromtimestamp(base_ep + 4200, tz=DISPLAY_TZ).strftime("%Y-%m-%dT%H")
    (bg_dir / "nexus_stats_cache.json").write_text(json.dumps({"conversations": {"c1": {"slot_1h_models": {slot_a: {"carbon": 10}, slot_b: {"carbon": 30}}}}}), encoding="utf-8")
    p_tel = quota_history.build_pacer_response(bg_dir, now_ts=eval_ep)["buckets"]["google_5h"]
    assert p_tel["backfilled"] is True
    assert (p_tel["active_curve"][0]["elapsed_pct"], p_tel["active_curve"][0]["remaining_pct"], p_tel["active_curve"][0]["is_backfilled"]) == (0.0, 100.0, True)
    assert len(p_tel["active_curve"]) == 4 and p_tel["active_curve"][1]["remaining_pct"] == 90.0 and p_tel["active_curve"][2]["remaining_pct"] == 60.0

    # 2. With 0 telemetry steps -> clean [0.0, 100.0] anchor
    (bg_dir / "nexus_stats_cache.json").write_text(json.dumps({"conversations": {}}), encoding="utf-8")
    p_clean = quota_history.build_pacer_response(bg_dir, now_ts=eval_ep)["buckets"]["google_5h"]
    assert p_clean["backfilled"] is True
    assert len(p_clean["active_curve"]) == 2 and (p_clean["active_curve"][0]["elapsed_pct"], p_clean["active_curve"][0]["remaining_pct"]) == (0.0, 100.0)

    # 3. With opened_by_early_refill=True -> backfill skipped
    _seed_hist(early_refill=True)
    p_early = quota_history.build_pacer_response(bg_dir, now_ts=eval_ep)["buckets"]["google_5h"]
    assert p_early["backfilled"] is False and p_early["early_refill_detected"] is True
    assert p_early["active_curve"][0]["elapsed_pct"] == 40.0

    # 3b. Verify QUOTA_HISTORY_FILENAME & quota_history_35d.json fallback migration
    assert quota_history.QUOTA_HISTORY_FILENAME == "quota_history_400d.json"
    (legacy_dir := tmp_path / "bg_legacy").mkdir()
    (legacy_dir / "quota_history_35d.json").write_text((bg_dir / quota_history.QUOTA_HISTORY_FILENAME).read_text(encoding="utf-8"), encoding="utf-8")
    assert quota_history.build_pacer_response(legacy_dir, now_ts=eval_ep)["buckets"]["google_5h"]["active_curve"][0]["elapsed_pct"] == 40.0

    # 4. gemini_budget._spend_series monotonically downward as older spend ages out
    now = 1_800_000_000.0
    secs, lim = 18000, 5_000_000
    ledger = {"entries": [{"ts": now - secs + 60, "micros": 2_000_000}, {"ts": now - 1800, "micros": 1_000_000}], "holds": []}
    s1 = gemini_budget._spend_series(ledger, now, secs, lim)
    s2 = gemini_budget._spend_series(ledger, now + 120, secs, lim)  # older spend aged out
    for series in (s1, s2):
        assert series[0] == {"elapsed_pct": 0.0, "remaining_usd": 5.0}
        assert all(series[i]["remaining_usd"] <= series[i - 1]["remaining_usd"] for i in range(1, len(series)))
    assert s1[-1] == {"elapsed_pct": 100.0, "remaining_usd": 2.0}
    assert s2[-1] == {"elapsed_pct": 100.0, "remaining_usd": 4.0}


def test_v473_burndown_standby_api_and_sanitize(tmp_path: Path) -> None:
    """Verify Partner 5h STANDBY curve, monotonic computeApiPacerModel, and sanitizeCurvePairs backfill anchor."""
    body = """
const BD = V9.Burndown;
const pacerDoc = {
  buckets: {
    google_5h: { pool: "google", window: "5h", cycle_state: "ACTIVE", remaining_pct: 80, elapsed_pct: 20, active_curve: [[0, 100], [20, 80]] },
    claude_5h: { pool: "claude", window: "5h", cycle_state: "STANDBY", standby: true, remaining_pct: 100, elapsed_pct: 0, active_curve: [] },
  },
};
const bundle = {
  gemini_api_budget: {
    configured: true, state: "OK",
    windows: { "5h": { limit_usd: 5, spent_usd: 2, elapsed_pct: 40, series: [[10, 60], [20, 85], [40, 60]] } },
  },
};
const sbMod = BD.computeIdePacerModel("5h", "partner", pacerDoc, bundle);
const optSolo = BD.buildPacerChartOption("5h", pacerDoc, bundle, { poolFilter: "partner" });
const apiMod = BD.computeApiPacerModel("5h", bundle);
const keptBf = BD.sanitizeCurvePairs([{ elapsed_pct: 0, remaining_pct: 100, is_backfilled: true }, { elapsed_pct: 40, remaining_pct: 60 }], { earlyRefill: false });
const strippedEr = BD.sanitizeCurvePairs([[0, 100], [40, 60]], { earlyRefill: true });
console.log(JSON.stringify({ sbMod, optSolo, apiMod, keptBf, strippedEr }));
"""
    out = _run_node(tmp_path, "v473_burndown.cjs", ["v9_state.js", "v9_pacer_math.js", "v9_burndown.js"], body)
    sb = out["sbMod"]
    assert sb["state"] == "STANDBY" and sb["hasData"] is True and sb["activePts"] == [[0, 100], [100, 100]]
    assert any(s["id"] == "partner_5h_actual" and s["data"][1]["value"] == [100, 100] for s in out["optSolo"]["series"])

    api_pts = out["apiMod"]["activePts"]
    assert api_pts[0] == [0, 100]
    assert all(api_pts[i][1] <= api_pts[i - 1][1] for i in range(1, len(api_pts)))
    assert out["keptBf"] == [[0, 100], [40, 60]]
    assert out["strippedEr"] == [[40, 60]]


def test_v473_polish_fixes_tables_colors_calibrator_billing_kpi(tmp_path: Path) -> None:
    """Verify polish fixes (1)–(5): Subagent 9-col parity, series colors, Calibrator precedence, active_days/4-tier, 820-960px & tiles."""
    # Static HTML/CSS checks for (1), (2), (4), (5)
    for html_p in (V9_DIR / "index.html", WEB_DIR / "index.html"):
        html = html_p.read_text(encoding="utf-8")
        m = re.search(r'<thead id="v9SubagentTableHead"><tr>(.*?)</tr></thead>', html)
        assert m and [html_mod.unescape(h) for h in re.findall(r"<th[^>]*>([^<]+)</th>", m.group(1))] == [
            "Role", "Tok / Step", "Tokens", "Steps", "Runs", "Avg Steps", "Model", "Errors"
        ]

    pal_css = (V9_DIR / "v9_palettes.css").read_text(encoding="utf-8")
    for line in pal_css.splitlines():
        if "--v9-series-3" in line or "--v9-series-6" in line:
            for bad in ("#B45309", "#FBBF24", "#E11D48", "#FB7185"):
                assert bad not in line.upper()

    tbl_css = (V9_DIR / "v9_tables_singleline.css").read_text(encoding="utf-8")
    assert "inline-size: 64px; min-inline-size: 64px;" in tbl_css
    assert "overflow-x: auto; overflow-y: visible;" in tbl_css

    shell_css = (V9_DIR / "v9_shell.css").read_text(encoding="utf-8")
    assert "@media (min-width: 820px) and (max-width: 960px)" in shell_css
    assert "data-v9-metric" not in shell_css and "v9MetricGroup" not in shell_css
    assert ".v9-topbar .v9-brand-text { position: absolute;" in shell_css

    # JS VM checks for (1)-(5)
    body = """
const forbidden = new Set(["#B45309", "#FBBF24", "#E11D48", "#FB7185"]);
const colorsBad = [];
["white", "paper", "dark-paper", "dark"].forEach((th) => {
  ctx.document.documentElement.dataset.theme = th; V9.state.theme = th;
  for (let i = 0; i < 8; i++) { const c = String(V9.getSeriesColor(i)).toUpperCase(); if (forbidden.has(c)) colorsBad.push([th, i, c]); }
});
ctx.document.documentElement.dataset.theme = "white"; V9.state.theme = "white";

const subTbl = mkEl("sub_tbl", "table"), subHead = mkEl("sub_head", "thead"), subBody = mkEl("v9SubagentTableBody", "tbody");
subTbl.tHead = subHead; subBody.closest = (s) => (s === "table" ? subTbl : null);
V9.WorkloadTables.renderSubagentSection({ subagent_list: [{ role: "hydrogen-surgeon", runs: 2, steps: 20, share_pct: 100, tokens: 100, est_cost_usd: 0.1 }] });

const hasResolveCalibrator = typeof V9.Billing.resolveCalibratorSummary === "function";

const billBody = mkEl("v9BillingBody");
V9.Billing.renderBillingCard({
  period: { timeframe: "month", horizon_mode: "to_date" }, kpis: { active_days: 3, window_cost_usd: 40 },
  quota_and_pools: { active_tier_profile: "ultra-20x" },
  billing_comparison: { active_profile: "ultra-20x", tiers: [
    { id: "plus", label: "Google AI Plus", window_cost_usd: 7.99 }, { id: "pro", label: "Google AI Pro", window_cost_usd: 19.99 },
    { id: "ultra", label: "Google AI Ultra", window_cost_usd: 124.99 }, { id: "ultra-20x", label: "Google AI Ultra 20x", window_cost_usd: 249.99 },
  ] },
});

const kpiGrid = mkEl("v9KpiGrid");
V9.QuotaCards.renderFourTileSummaryStrip({
  kpis: { window_steps: 10, window_tokens: 100, window_cost_usd: 1, active_days: 1 }, period: { total_days: 1 },
  quota_and_pools: { active_tier_profile: "ultra-20x", active_mainchat_model: "Gemini 4 Carbon", pools: { google: { call_share_pct: 90 }, claude: { call_share_pct: 10 } } },
  error_summary: { by_category: [{ key: "rate_limit_429", count: 2 }] },
}, "steps");

console.log(JSON.stringify({ colorsBad, subHead: subHead.innerHTML, hasResolveCalibrator, billHtml: billBody.innerHTML, kpiHtml: kpiGrid.innerHTML }));
"""
    out = _run_node(tmp_path, "v473_polish.cjs", ["v9_state.js", "v9_table_sort.js", "v9_spark_bars.js", "v9_caliper_bars.js", "v9_opposing_caliper.js", "v9_workload_tables.js", "v9_billing.js", "v9_quota_cards.js"], body)
    assert out["colorsBad"] == []
    assert re.findall(r'data-sort-key="([^"]+)"', out["subHead"]) == ["label", "tok_per_step", "tokens", "steps", "runs", "avg_steps", "dominant_model", "errors"]
    assert 'class="v9-tps-col-bar v9-col-tps"' in out["subHead"] and "Tok / Step" in out["subHead"]
    assert out["hasResolveCalibrator"] is False
    assert out["billHtml"].count("</tr>") == 5 and 'v9-plan-compare-details' not in out["billHtml"] and 'data-v9-table="billing_tiers"' in out["billHtml"] and all(t in out["billHtml"] for t in ("Google AI Plus", "Google AI Pro", "Google AI Ultra", "Google AI Ultra 20x"))
    assert "v9-billing-inactive-row" not in out["billHtml"] and " hidden" not in out["billHtml"]
    assert 'class="v9-kpi-lbl-short" aria-hidden="true">Pool Headroom</span>' in out["kpiHtml"]
    assert 'class="v9-ide-rate-sub"' in out["kpiHtml"] and "Recent rate limit: 2 in window" in out["kpiHtml"]

    # Python checks for (3) summarize_calibrator and (4) active_days + 4-tier pricing
    uc_py = {"quota_projection": {"calibration_status": "CALIBRATED", "windows": {"google.weekly": {"calibration_status": "CALIBRATED", "remaining_pct": 42.0}, "partner.weekly": {"calibration_status": "CALIBRATED", "remaining_pct": 7.0}}}}
    py_share = ascii_default.summarize_calibrator(uc_py, {"active_mainchat_model": "claude_sonnet_5_5", "pools": {"google": {"call_share_pct": 75}, "claude": {"call_share_pct": 25}}})
    py_adv = ascii_default.summarize_calibrator(uc_py, {"active_mainchat_model": "claude_sonnet_5_5", "pools": {}}, run_advisor={"recommended_setup": {"pool": "google"}})
    assert py_share["active_pool"] == "google" and py_share["rem_pct"] == 42.0 and py_adv["active_pool"] == "google" and py_adv["rem_pct"] == 42.0

    hw = cost_ledger.compute_hourly_whiskers({"2026-12-01T10": 5}, {}, {}, date(2026, 12, 1), date(2026, 12, 3), date(2026, 12, 3), 12, active_days_count=3)
    assert hw["hourly_days_count"] == 1 and hw["active_days_count"] == 3
    bc = model_pricing.build_billing_comparison(10_000_000, 10_000_000, active_days=3)
    assert len(bc["tiers"]) == 4


def test_v473_relay_project_status_ticket_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify _build_project_statuses_list & list_relay_headers fall back to IN_WORK/STAGED/COMPLETED tickets over stale manual status."""
    bg_dir, cfg_dir, data_dir = tmp_path / "bg", tmp_path / "cfg", tmp_path / "data"
    (cfg_dir / "projects").mkdir(parents=True)
    bg_dir.mkdir(parents=True)
    data_dir.mkdir(parents=True)
    for mod in (cfg, lane_guard, relay_store, handoff_queue):
        for attr, val in (("AGY_BG_DIR", bg_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_DATA_DIR", data_dir)):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)

    for slug in ("alpha-proj", "beta-proj", "gamma-proj"):
        ws = tmp_path / "ws" / slug
        ws.mkdir(parents=True)
        (cfg_dir / "projects" / f"pid-{slug}.json").write_text(
            json.dumps({"id": f"pid-{slug}", "name": slug, "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws}"}}]}}),
            encoding="utf-8",
        )

    now = 1_800_000_000.0
    # Mint IN_WORK + STAGED + COMPLETED tickets (now_ts > stale manual updated_ts)
    handoff_queue.record_handoff_ticket(bg_dir, full_markdown="body", chars_written=4, repo_slug="alpha-proj", title="Active Wave", project_id="pid-alpha-proj", initial_status="IN_WORK")
    handoff_queue.record_handoff_ticket(bg_dir, full_markdown="body", chars_written=4, repo_slug="beta-proj", title="Staged Wave", project_id="pid-beta-proj", initial_status="STAGED")
    handoff_queue.record_handoff_ticket(bg_dir, full_markdown="body", chars_written=4, repo_slug="gamma-proj", title="Done Wave", project_id="pid-gamma-proj", initial_status="COMPLETED")

    stale_ts = 1_000_000_000.0
    doc = {
        "messages": [],
        "project_statuses": {
            "pid-alpha-proj": {"project_id": "pid-alpha-proj", "slug": "alpha-proj", "working_on_now": "Old manual", "updated_ts": stale_ts},
            "pid-beta-proj": {"project_id": "pid-beta-proj", "slug": "beta-proj", "working_on_now": "Old manual", "updated_ts": stale_ts},
            "pid-gamma-proj": {"project_id": "pid-gamma-proj", "slug": "gamma-proj", "working_on_now": "Fresh manual", "updated_ts": 4_000_000_000.0},
        },
    }
    (bg_dir / "relay_messages.json").write_text(json.dumps(doc), encoding="utf-8")

    rows = {r["project_id"]: r for r in relay_store._build_project_statuses_list(doc, now, config_dir=cfg_dir, bg_dir=bg_dir)}
    assert rows["pid-alpha-proj"]["working_on_now"].startswith("In work (alpha-proj-01): Active Wave")
    assert rows["pid-beta-proj"]["working_on_now"].startswith("Staged (beta-proj-01): Staged Wave")
    assert rows["pid-gamma-proj"]["working_on_now"] == "Fresh manual"

    # Flip gamma-proj manual status to stale -> falls back to COMPLETED ticket via list_relay_headers
    doc["project_statuses"]["pid-gamma-proj"]["updated_ts"] = stale_ts
    (bg_dir / "relay_messages.json").write_text(json.dumps(doc), encoding="utf-8")
    hdr_res = relay_store.list_relay_headers("alpha-proj", now_ts=now, config_dir=cfg_dir, bg_dir=bg_dir)
    by_pid = {r["project_id"]: r for r in hdr_res["project_statuses"]}
    assert by_pid["pid-gamma-proj"]["working_on_now"].startswith("Idle — completed gamma-proj-01: Done Wave")
    hdr_opt_out = relay_store.list_relay_headers("alpha-proj", now_ts=now, config_dir=cfg_dir, bg_dir=bg_dir, include_statuses=False)
    assert hdr_opt_out["project_statuses"] == []
    assert relay_store._safe_int("not-an-int") == 0


def test_v473_dual_review_remediation_guards(tmp_path: Path) -> None:
    """Verify P1 multi-day isSingleTodaySpan guards and W2 SparkBars scaleMax forwarding."""
    body = """
const equalHourMax = {
  kpis: { active_days: 3 }, period: { timeframe: "month", start_date: "2026-12-01", end_date: "2026-12-03", total_days: 3 },
  hourly_whiskers: { hours: ["10h", "11h"], has_last_24h: true, active_days_count: 3, hourly_days_count: 2, steps: [{ active_days: 2, min: 10, avg: 15, max: 20, last_24h: 20 }] },
};
const archivedOnlyEmpty = {
  kpis: { active_days: 3 }, period: { timeframe: "month", start_date: "2026-12-01", end_date: "2026-12-03", total_days: 3 },
  hourly_whiskers: { hours: ["10h"], has_last_24h: true, active_days_count: 3, hourly_days_count: 0, steps: [{ active_days: 0, min: 0, avg: 0, max: 0, last_24h: 0 }] },
};
const twoDayHeatmap = {
  kpis: { active_days: 2 }, period: { timeframe: "month", start_date: "2026-12-01", end_date: "2026-12-02", total_days: 2 },
  heatmap_series: [{ date: "2026-12-01", steps: 10, in_window: true }, { date: "2026-12-02", steps: 12, in_window: true }],
  hourly_whiskers: { hours: ["10h"], has_last_24h: true, active_days_count: 2, steps: [{ active_days: 1, min: 10, avg: 10, max: 10, last_24h: 10 }] },
};
const cadEqual = V9.Billing.buildCadenceWhiskerOption(equalHourMax, "steps", { text: "#000", sub: "#333", muted: "#666", spine: "#ccc", grid: "#eee", surface: "#fff", elev: "#f8f8f8" }, 600);
const cadEmpty = V9.Billing.buildCadenceWhiskerOption(archivedOnlyEmpty, "steps", { text: "#000", sub: "#333", muted: "#666", spine: "#ccc", grid: "#eee", surface: "#fff", elev: "#f8f8f8" }, 600);
const cadTwo = V9.Billing.buildCadenceWhiskerOption(twoDayHeatmap, "steps", { text: "#000", sub: "#333", muted: "#666", spine: "#ccc", grid: "#eee", surface: "#fff", elev: "#f8f8f8" }, 600);
const caret5 = V9.SparkBars.renderModelCaretBar({ actualPct: 40, targetPct: 30 }, "#1D4ED8", "steps", true, { scaleMax: 50, spanTag: "MTD" });
const caret3 = V9.SparkBars.renderModelCaretBar({ actual_pct: 40, target_pct: 30 }, "#1D4ED8", { scaleMax: 50, spanTag: "MTD" });
console.log(JSON.stringify({ s1: cadEqual.opt.series.map((s) => s.name), s2: cadEmpty.opt.series.map((s) => s.name), s3: cadTwo.opt.series.map((s) => s.name), caret5, caret3 }));
"""
    out = _run_node(tmp_path, "v473_remed.cjs", ["v9_state.js", "v9_caliper_bars.js", "v9_spark_bars.js", "v9_billing.js"], body)
    assert "Min–Max Range" in out["s1"] and "Min–Max Range" in out["s2"] and "Min–Max Range" in out["s3"]
    assert 'data-scale-max="50"' in out["caret5"] and "is-scaled" in out["caret5"] and "40.0%" in out["caret5"]
    assert 'data-scale-max="50"' in out["caret3"] and "is-scaled" in out["caret3"] and "40.0%" in out["caret3"]
