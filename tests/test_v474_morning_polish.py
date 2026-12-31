#!/usr/bin/env python3
"""tests/test_v474_morning_polish.py — AGY-Nexus v4.7.4 Morning Polish Regression Suite."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
V9_DIR = REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import ls_quota_probe, quota_history


def _run_node(
    tmp_path: Path, name: str, files: list[str], body: str, env: dict[str, str] | None = None,
) -> dict[str, Any]:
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
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v474_compact_share_header_and_css_gutter(tmp_path: Path) -> None:
    """Verify compact Share · 0–50%/0–75% headers, 4-table fallbacks, and CSS ellipsis/gutter/200px rules."""
    body = """
const CB = V9.CaliperBars;
const h50 = CB.formatShareHeaderHtml("MTD Share · 5h/7d", 50);
const h75 = CB.formatShareHeaderHtml("QTD Share · 5h/7d", 75);
const h100 = CB.formatShareHeaderHtml("Share · 5h/7d", 100);

delete V9.formatShareHeaderHtml;
if (V9.CaliperBars) delete V9.CaliperBars.formatShareHeaderHtml;
if (V9.SparkBars) delete V9.SparkBars.formatShareHeaderHtml;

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
console.log(JSON.stringify({ h50, h75, h100, mHead: mDom.th.innerHTML, sHead: sDom.th.innerHTML, pHtml, sessHtml: pWrap.innerHTML, sessTitle: pTitle.textContent }));
"""
    out = _run_node(
        tmp_path, "v474_hdr.cjs",
        ["v9_state.js", "v9_table_sort.js", "v9_spark_bars.js", "v9_caliper_bars.js", "v9_opposing_caliper.js", "v9_workload_tables.js", "v9_project_view.js"],
        body,
    )
    assert out["h50"] == '<span class="v9-th-lbl">MTD Share</span> <span class="v9-th-scale">· 0–50%</span>'
    assert out["h75"] == '<span class="v9-th-lbl">QTD Share</span> <span class="v9-th-scale">· 0–75%</span>'
    assert out["h100"] == '<span class="v9-th-lbl">Share · 5h/7d</span>'

    for tbl_html in (out["mHead"], out["sHead"], out["pHtml"]):
        assert 'class="v9-tps-col-bar v9-col-tps"' in tbl_html
        assert "Tok / Step" in tbl_html and 'class="v9-th-scale"' in tbl_html
        assert "v9-col-prog-740" in tbl_html
    assert "v9-col-prog-1024" not in out["mHead"] and "v9-col-prog-1024" not in out["sHead"]
    assert "v9-col-prog-1024" in out["pHtml"]
    assert "v9-spk-track" in out["pHtml"]
    assert "v9ProjModelBreakdownHost" not in out["sessHtml"] and "Project Sessions" in out["sessTitle"]

    rail_css = (V9_DIR / "v9_tables_and_rail.css").read_text(encoding="utf-8")
    sl_css = (V9_DIR / "v9_tables_singleline.css").read_text(encoding="utf-8")
    assert len(rail_css.splitlines()) <= 500 and len(sl_css.splitlines()) <= 500
    assert "!important" not in rail_css and "!important" not in sl_css
    tokens_css = (V9_DIR / "vendor" / "quiet-ui-tokens.css").read_text(encoding="utf-8")
    assert re.search(r"--ts-xs:\s*max\(11px,", tokens_css)
    assert re.search(r"\.v9-th-scale\s*\{[^}]*font-size:\s*var\(--ts-xs\)", rail_css, re.S)
    assert re.search(r"\.v9-th-sort\s*\{[^}]*overflow:\s*hidden;\s*text-overflow:\s*ellipsis", rail_css, re.S)
    assert re.search(r"\.v9-th-sort\s+\.v9-th-lbl\s*\{[^}]*min-inline-size:\s*0", rail_css, re.S)
    assert "padding-inline-end: 1rem;" in rail_css and "padding-inline-end: 1rem;" in sl_css
    assert "142px" not in sl_css and ':not([data-v9-table="models"])' not in sl_css
    assert sl_css.count("min-width: 220px; max-width: none;") >= 2
    assert "width: 40%; min-width: 200px; max-width: none;" in sl_css
    assert "width: 136px; inline-size: 136px; min-width: 136px;" in sl_css
    assert "width: 110px; inline-size: 110px; min-width: 110px;" in sl_css


def test_v474_local_clock_quota_timeline_and_weighted_carets(tmp_path: Path) -> None:
    """Verify multi-day quota timelines, TZ=America/New_York wall-clock alignment, zero-call omission, and weighted carets."""
    d1_st = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc).timestamp()
    d2_st = datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc).timestamp()
    d3_st = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc).timestamp()
    eval_ts = d3_st + 4.5 * 3600.0
    hist_doc = {
        "schema_version": 1,
        "retention_days": 35,
        "updated_epoch": eval_ts,
        "buckets": {
            "google_5h": {
                "id": "google_5h", "label": "Gemini 5h", "pool": "google", "window": "5h", "window_seconds": 18000,
                "last_obs": {"ts": eval_ts, "remaining_pct": 50.0, "standby": False, "has_active_reset": True, "reset_epoch": d3_st + 18000},
                "closed_cycles": [
                    {
                        "cycle_id": "g5_d1", "started_ts": d1_st, "close_ts": d1_st + 18000, "closed_reason": "natural_reset",
                        "points": [
                            {"epoch": d1_st + 600, "elapsed_hours": 0.17, "elapsed_pct": 3.3, "remaining_pct": 92.0},
                            {"epoch": d1_st + 7200, "elapsed_hours": 2.0, "elapsed_pct": 40.0, "remaining_pct": 70.0},
                        ],
                    },
                    {
                        "cycle_id": "g5_d2", "started_ts": d2_st, "close_ts": d2_st + 18000, "closed_reason": "natural_reset",
                        "points": [
                            {"ts": datetime.fromtimestamp(d2_st + 900, tz=timezone.utc).isoformat(), "elapsed_hours": 0.25, "elapsed_pct": 5.0, "remaining_pct": 88.0},
                            {"ts": datetime.fromtimestamp(d2_st + 5400, tz=timezone.utc).isoformat(), "elapsed_hours": 1.5, "elapsed_pct": 30.0, "remaining_pct": 64.0},
                        ],
                    },
                ],
                "active_cycle": {
                    "cycle_id": "g5_d3", "started_ts": d3_st, "reset_epoch": d3_st + 18000,
                    "points": [
                        {"elapsed_hours": 1.0, "elapsed_pct": 20.0, "remaining_pct": 80.0},
                        {"elapsed_hours": 3.0, "elapsed_pct": 60.0, "remaining_pct": 60.0},
                        {"elapsed_hours": 4.2, "elapsed_pct": 84.0, "remaining_pct": 50.0},
                    ],
                },
            }
        },
    }
    (tmp_path / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(hist_doc), encoding="utf-8")
    bins_resp = quota_history.build_quota_bins_response(tmp_path, now_ts=eval_ts)
    g5 = bins_resp["pools"]["google"]["5h"]
    assert len(g5["bins"]) == 10 and len(g5["time_bins"]) == 5
    ht, dt_tl = g5["hourly_timeline"], g5["daily_timeline"]
    assert len(ht) > 5 and len(dt_tl) >= 3
    assert [b["start_epoch"] for b in ht] == sorted(b["start_epoch"] for b in ht)
    assert [b["start_epoch"] for b in dt_tl] == sorted(b["start_epoch"] for b in dt_tl)
    for item in ht + dt_tl:
        assert {"start_epoch", "end_epoch", "start_iso", "end_iso", "avg_remaining_pct", "min_remaining_pct", "max_remaining_pct", "sample_count"} <= item.keys()

    body = """
const QC = V9.QuotaCaret;
const mkHr = (iso, rem) => {
  const s = Date.parse(iso) / 1000;
  return { start_epoch: s, end_epoch: s + 3600, start_iso: iso, end_iso: new Date((s + 3600) * 1000).toISOString(), avg_remaining_pct: rem, min_remaining_pct: rem, max_remaining_pct: rem, sample_count: 1 };
};
const gBins = ["2026-12-02T01:00:00+00:00", "2026-12-02T02:00:00+00:00", "2026-12-02T03:00:00+00:00", "2026-12-02T04:00:00+00:00"].map((u) => mkHr(u, 50));
const pBins = ["2026-12-02T01:00:00+00:00", "2026-12-02T02:00:00+00:00", "2026-12-02T03:00:00+00:00", "2026-12-02T04:00:00+00:00"].map((u) => mkHr(u, 100));
const dDay = [{ start_epoch: Date.parse("2026-12-02T00:00:00+00:00") / 1000, end_epoch: Date.parse("2026-12-03T00:00:00+00:00") / 1000, start_iso: "2026-12-02T00:00:00+00:00", end_iso: "2026-12-03T00:00:00+00:00", avg_remaining_pct: 50, min_remaining_pct: 50, max_remaining_pct: 50, sample_count: 4 }];
const bins = {
  pools: {
    google: { "5h": { hourly_timeline: gBins, daily_timeline: dDay, time_bins: [] }, "7d": { hourly_timeline: gBins, daily_timeline: dDay, time_bins: [] } },
    claude: { "5h": { hourly_timeline: pBins, time_bins: [] }, "7d": { hourly_timeline: pBins, time_bins: [] } },
  },
  windows: { "5h": [{ pool: "google", hourly_timeline: gBins, daily_timeline: dDay, time_bins: [] }, { pool: "claude", hourly_timeline: pBins, time_bins: [] }] },
};
const hrDates = ["2026-12-01 20:00", "2026-12-01 21:00", "2026-12-02 01:00", "2026-12-02 02:00"];
const wOpts = { stepHours: 1, slotTotals: [10, 0, 5, 0], slotPoolWeights: [{ google: 9, claude: 1 }, { google: 0, claude: 0 }, { google: 1, claude: 0 }, { google: 0, claude: 0 }], omitZeroSlots: true };
const avgHr = QC.alignCaretSeries(hrDates, bins, { ...wOpts, mode: "avg" });
const lowHr = QC.alignCaretSeries(hrDates, bins, { ...wOpts, mode: "lowest" });
const dailyUnw = QC.alignCaretSeries(["2026-12-01", "2026-12-02"], bins, { stepHours: 24, mode: "avg" });
const dailyW = QC.alignCaretSeries(["2026-12-01", "2026-12-02"], bins, { stepHours: 24, mode: "avg", slotPoolWeights: [{ google: 9, claude: 1 }, { google: 0, claude: 0 }] });

const preserved = V9.Charts.extractExplicitBins(bins);
V9.state.quotaBinsCache = bins;
V9.state.modelCaretMode = "avg";
const histBundle = {
  live: false,
  period: { timeframe: "month", offset: -1, live: false },
  model_usage_vs_target: [
    { model_key: "carbon", label: "Gemini 4 Carbon", pool_key: "google", actual_calls: 9 },
    { model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", pool_key: "partner", actual_calls: 1 },
  ],
  model_series: { dates: hrDates, keys: ["carbon", "claude_sonnet_5_5"], layers: { carbon: [9, 0, 5, 0], claude_sonnet_5_5: [1, 0, 0, 0] } },
};
const mOpt = V9.Charts.renderModelChart(histBundle);
const caretSr = (mOpt?.series || []).find((s) => s.id === "v9ModelQuotaCaret");
console.log(JSON.stringify({ avgHr, lowHr, dailyUnw, dailyW, hasHr: Boolean(preserved?.pools?.google?.["5h"]?.hourly_timeline?.length), hasDay: Boolean(preserved?.pools?.google?.["5h"]?.daily_timeline?.length), caretData: caretSr?.data || null }));
"""
    ny_env = {**os.environ, "TZ": "America/New_York"}
    out = _run_node(tmp_path, "v474_tz.cjs", ["v9_state.js", "v9_quota_caret.js", "v9_charts.js"], body, env=ny_env)
    assert out["avgHr"] == [55.0, None, None, None]
    assert out["lowHr"] == [50, None, None, None]
    assert out["dailyUnw"] == [75, None]
    assert out["dailyW"] == [55.0, None]
    assert out["hasHr"] and out["hasDay"]
    assert out["caretData"] == [55.0, None, None, None]


def test_v474_expired_window_rollover_and_colocated_pacer_strokes(tmp_path: Path) -> None:
    """Verify expired 5h/7d rollover across backend/frontend (non-mutating on disk) and dashed-over-solid 100% strokes."""
    now_ep = 1_800_000_000.0
    past_iso = datetime.fromtimestamp(now_ep - 3600.0, tz=timezone.utc).isoformat()
    future_iso = datetime.fromtimestamp(now_ep + 14400.0, tz=timezone.utc).isoformat()
    snap_path = tmp_path / ls_quota_probe.SNAPSHOT_FILENAME
    raw_snap = {
        "schema_version": 1, "ls_alive": True, "captured_epoch": now_ep - 60.0, "last_live_epoch": now_ep - 60.0,
        "pools": {
            "google": {
                "bucket_5h": {"window": "5h", "remaining_pct": 85.0, "used_pct": 15.0, "reset_epoch": now_ep - 3600.0, "reset_time": past_iso, "has_active_reset": True, "standby": False},
                "bucket_weekly": {"window": "weekly", "remaining_pct": 70.0, "used_pct": 30.0, "reset_epoch": now_ep + 14400.0, "reset_time": future_iso, "has_active_reset": True, "standby": False},
            },
            "claude": {"bucket_5h": {"window": "5h", "remaining_pct": 100.0, "used_pct": 0.0, "has_active_reset": False, "standby": True}},
        },
        "burndown": {"series": {
            "google_5h": {"id": "google_5h", "pool": "google", "window": "5h", "remaining_pct": 85.0, "previous_remaining_pct": 92.0, "elapsed_pct": 90.0, "reset_time": past_iso, "standby": False, "cycle_state": "ACTIVE", "points": [{"elapsed_pct": 90.0, "remaining_pct": 85.0}]},
            "claude_5h": {"id": "claude_5h", "pool": "claude", "window": "5h", "remaining_pct": 100.0, "previous_remaining_pct": 80.0, "reset_time": None, "standby": True, "cycle_state": "STANDBY", "points": []},
        }},
        "client_model_configs": [
            {"modelOrAlias": {"model": "gemini-4-carbon"}, "label": "Gemini 4 Carbon", "remaining_pct": 85.0, "used_pct": 15.0, "reset_epoch": now_ep - 3600.0, "reset_time": past_iso, "has_active_reset": True, "standby": False, "quotaInfo": {"remainingFraction": 0.85, "resetTime": past_iso}},
            {"modelOrAlias": {"model": "claude-sonnet-5-5"}, "label": "Claude Sonnet 5.5", "remaining_pct": 60.0, "used_pct": 40.0, "reset_epoch": now_ep + 14400.0, "reset_time": future_iso, "has_active_reset": True, "standby": False, "quotaInfo": {"remainingFraction": 0.6, "resetTime": future_iso}},
        ],
    }
    snap_bytes = json.dumps(raw_snap).encode("utf-8")
    snap_path.write_bytes(snap_bytes)

    read_snap = ls_quota_probe.read_quota_snapshot(tmp_path, now_epoch=now_ep)
    assert snap_path.read_bytes() == snap_bytes
    g5 = read_snap["pools"]["google"]["bucket_5h"]
    assert g5["remaining_pct"] == 100.0 and g5["used_pct"] == 0.0 and g5["has_active_reset"] is False and g5["standby"] is True and g5["reset_time"] is None
    assert read_snap["burndown"]["series"]["google_5h"]["standby"] is True and read_snap["burndown"]["series"]["google_5h"]["previous_remaining_pct"] is None
    gw = read_snap["pools"]["google"]["bucket_weekly"]
    assert gw["remaining_pct"] == 70.0 and gw["has_active_reset"] is True and gw["standby"] is False
    assert read_snap["client_model_configs"][0]["remaining_pct"] == 100.0 and read_snap["client_model_configs"][0]["standby"] is True
    assert read_snap["client_model_configs"][1]["remaining_pct"] == 60.0 and read_snap["client_model_configs"][1]["has_active_reset"] is True

    # 60s live clock-skew grace: 30s past reset stays active; burndown STANDBY blocks stale previous_remaining_pct propagation
    skew_iso = datetime.fromtimestamp(now_ep - 30.0, tz=timezone.utc).isoformat()
    nb_skew = ls_quota_probe._normalize_bucket({"remainingFraction": 0.15, "resetTime": skew_iso, "window": "5h"}, "5h", now_ep)
    assert nb_skew["remaining_pct"] == 15.0 and nb_skew["has_active_reset"] is True and nb_skew["standby"] is False
    nb_exp = ls_quota_probe._normalize_bucket({"remainingFraction": 0.85, "resetTime": past_iso, "window": "5h"}, "5h", now_ep)
    nb_fut = ls_quota_probe._normalize_bucket({"remainingFraction": 0.85, "resetTime": future_iso, "window": "5h"}, "5h", now_ep)
    assert nb_exp["remaining_pct"] == 100.0 and nb_exp["used_pct"] == 0.0 and nb_exp["has_active_reset"] is False and nb_exp["standby"] is True and nb_exp["reset_time"] is None
    assert nb_fut["remaining_pct"] == 85.0 and nb_fut["has_active_reset"] is True and nb_fut["standby"] is False
    pools_prop = {"google": {"bucket_5h": {**g5}}, "claude": {"bucket_5h": {"remaining_pct": 100.0, "standby": True, "previous_remaining_pct": None}}}
    from agy_nexus import quota_burndown  # local check
    quota_burndown.propagate_previous_remaining_to_pools(pools_prop, read_snap)
    assert pools_prop["google"]["bucket_5h"]["previous_remaining_pct"] is None and pools_prop["claude"]["bucket_5h"]["previous_remaining_pct"] is None

    cfgs = ls_quota_probe._extract_sanitized_configs({"userStatus": {"cascadeModelConfigData": {"clientModelConfigs": [
        {"modelOrAlias": {"model": "MODEL_PLACEHOLDER_M437"}, "label": "Gemini 4 Carbon", "quotaInfo": {"remainingFraction": 0.85, "resetTime": past_iso}},
        {"modelOrAlias": {"model": "MODEL_PLACEHOLDER_M404"}, "label": "Claude Sonnet 5.5", "quotaInfo": {"remainingFraction": 0.6, "resetTime": future_iso}},
    ]}}}, now_ep)
    assert cfgs[0]["remaining_pct"] == 100.0 and cfgs[0]["has_active_reset"] is False and cfgs[0]["standby"] is True
    assert cfgs[1]["remaining_pct"] == 60.0 and cfgs[1]["has_active_reset"] is True and cfgs[1]["standby"] is False

    qh_dir = tmp_path / "qh"
    qh_dir.mkdir()
    real_now = datetime.now(timezone.utc).timestamp()
    real_past_iso = datetime.fromtimestamp(real_now - 3600.0, tz=timezone.utc).isoformat()
    (qh_dir / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps({
        "schema_version": 1, "retention_days": 35, "updated_epoch": real_now - 7200.0,
        "buckets": {
            "google_5h": {
                "id": "google_5h", "label": "Gemini 5h", "pool": "google", "window": "5h", "window_seconds": 18000,
                "last_obs": {"ts": real_now - 7200.0, "remaining_pct": 85.0, "reset_epoch": real_now - 3600.0, "reset_time": real_past_iso, "has_active_reset": True, "standby": False},
                "active_cycle": {"cycle_id": "g5_exp", "started_ts": real_now - 21600.0, "reset_epoch": real_now - 3600.0, "reset_time": real_past_iso, "points": [{"ts": real_now - 10800.0, "elapsed_hours": 3.0, "elapsed_pct": 60.0, "remaining_pct": 85.0}]},
                "closed_cycles": [],
            },
            "claude_5h": {
                "id": "claude_5h", "label": "Partner 5h", "pool": "claude", "window": "5h", "window_seconds": 18000,
                "last_obs": {"ts": now_ep - 30.0, "remaining_pct": 72.0, "reset_epoch": now_ep - 60.0, "reset_time": past_iso, "has_active_reset": True, "standby": False},
                "active_cycle": {"cycle_id": "c5_post", "started_ts": now_ep - 18060.0, "reset_epoch": now_ep - 60.0, "reset_time": past_iso, "points": [{"ts": now_ep - 30.0, "elapsed_hours": 1.0, "elapsed_pct": 20.0, "remaining_pct": 72.0}]},
                "closed_cycles": [],
            },
        },
    }), encoding="utf-8")
    pacer_offline = quota_history.build_pacer_response(qh_dir, now_ts=None)
    g5_pacer = pacer_offline["buckets"]["google_5h"]
    assert g5_pacer["cycle_state"] == "STANDBY" and g5_pacer["standby"] is True and g5_pacer["remaining_pct"] == 100.0 and g5_pacer["reset_time"] is None and g5_pacer["active_curve"] == []
    pacer_post = quota_history.build_pacer_response(qh_dir, now_ts=now_ep + 120.0)
    assert pacer_post["buckets"]["claude_5h"]["standby"] is False and pacer_post["buckets"]["claude_5h"]["remaining_pct"] == 72.0

    body = """
const past2h = new Date(Date.now() - 2 * 3600e3).toISOString();
const past1h = new Date(Date.now() - 3600e3).toISOString();
const skew30s = new Date(Date.now() - 30e3).toISOString();
const fut2h = new Date(Date.now() + 2 * 3600e3).toISOString();
const expBucket = { remaining_pct: 12, used_pct: 88, has_active_reset: true, reset_time: past2h, previous_remaining_pct: 40, window_seconds: 18000 };
const skewBucket = { remaining_pct: 12, used_pct: 88, has_active_reset: true, reset_time: skew30s, window_seconds: 18000 };
const remExp = V9.QuotaCards.resolveRemainingPct(expBucket);
const rstExp = V9.QuotaCards.formatCompactReset(expBucket);
const rowExp = V9.QuotaCards.renderQuotaWindowRow({ fullPrefix: "5h", shortPrefix: "5h", fullName: "Gemini 5h", bucket: expBucket, defaultWinSec: 18000, winType: "5h" });
const stExp = V9.QuotaCards.computeOverallQuotaStatus({
  quota_and_pools: {
    active_pool: "google",
    live_quota: { state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 5 },
    pools: { google: { bucket_5h: expBucket, bucket_weekly: { remaining_pct: 90, has_active_reset: true, reset_time: fut2h } } },
  },
});

const card = mkEl("v9LiveQuotaCard");
const expPacerDoc = {
  generated_at: "2026-12-02T10:00:00Z",
  buckets: {
    google_5h: { id: "google_5h", label: "Gemini 5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, remaining_pct: 85, elapsed_pct: 90, reset_time: past1h, active_curve: [{ elapsed_pct: 90, remaining_pct: 85 }] },
    claude_5h: { id: "claude_5h", label: "Partner 5h", pool: "claude", window: "5h", cycle_state: "STANDBY", standby: true, remaining_pct: 100, elapsed_pct: 0, reset_time: null, active_curve: [] },
  },
};
const activeNoResetDoc = {
  buckets: { google_5h: { id: "google_5h", label: "Gemini 5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, remaining_pct: 70, elapsed_pct: 40, reset_time: null, active_curve: [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 40, remaining_pct: 70 }] } },
};
const expBundle = {
  quota_and_pools: {
    active_pool: "google",
    live_quota: { state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 5 },
    pacer_summary: { generated_at: "2026-12-02T10:00:00Z" },
    pools: {
      google: { bucket_5h: { remaining_pct: 85, has_active_reset: true, reset_time: past1h }, burn_5h: { steps: 0, tokens: 0, cost_usd: 0 } },
      claude: { bucket_5h: { remaining_pct: 100, has_active_reset: false }, burn_5h: { steps: 0, tokens: 0, cost_usd: 0 } },
    },
  },
};
const modExp = V9.Burndown.computeIdePacerModel("5h", "google", expPacerDoc, expBundle);
const modActiveInheritedExpired = V9.Burndown.computeIdePacerModel("5h", "google", activeNoResetDoc, expBundle);
const skewRem = V9.QuotaCards.resolveRemainingPct(skewBucket);
V9.state.pacerData = expPacerDoc;
V9.LiveQuota.render(expBundle);
const lqHtml = card.innerHTML;

const colocPacerDoc = {
  buckets: {
    google_5h: { id: "google_5h", label: "Gemini 5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, remaining_pct: 60, elapsed_pct: 40, reset_time: fut2h, active_curve: [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 40, remaining_pct: 60 }] },
    claude_5h: { id: "claude_5h", label: "Partner 5h", pool: "claude", window: "5h", cycle_state: "STANDBY", standby: true, remaining_pct: 100, elapsed_pct: 0, reset_time: null, active_curve: [] },
  },
};
const colocBundle = {
  gemini_api_budget: { configured: true, state: "Active", windows: { "5h": { limit_usd: 10, spent_usd: 0, headroom_usd: 10, elapsed_pct: 50, series: [] } } },
  quota_and_pools: { pools: { google: { bucket_5h: { remaining_pct: 60, reset_time: fut2h } }, claude: { bucket_5h: { remaining_pct: 100 } } } },
};
const colocOpt = V9.Burndown.buildPacerChartOption("5h", colocPacerDoc, colocBundle, { poolFilter: "all" });
const pActual = colocOpt.series.find((s) => s.id === "partner_5h_actual");
const aActual = colocOpt.series.find((s) => s.id === "api_5h_actual");
const svgHost = mkEl("svgHost");
V9.Burndown.renderPacerFallbackSvg(svgHost, "5h", colocOpt);

console.log(JSON.stringify({
  remExp, rstExp, rowExp, skewRem, stExp: { pillHtml: stExp.pillHtml, pillState: stExp.pillState },
  modExp: { state: modExp.state, curRem: modExp.curRem, isStandby: modExp.isStandby },
  modActiveInheritedExpired: { state: modActiveInheritedExpired.state, curRem: modActiveInheritedExpired.curRem },
  lqHtml,
  pActual: { type: pActual?.lineStyle?.type, z: pActual?.z },
  aActual: { type: aActual?.lineStyle?.type, z: aActual?.z },
  svgHtml: svgHost.innerHTML,
}));
"""
    out = _run_node(tmp_path, "v474_roll.cjs", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js"], body)
    assert out["remExp"] == 100 and out["rstExp"]["short"] == "100%" and "Due" not in out["rowExp"] and "100%" in out["rowExp"]
    assert 'data-caret="prev"' not in out["rowExp"] and out["skewRem"] == 12
    assert out["stExp"]["pillHtml"] != "NEAR LIMIT" and out["stExp"]["pillState"] != "fault"
    assert out["modExp"] == {"state": "STANDBY", "curRem": 100, "isStandby": True}
    assert out["modActiveInheritedExpired"] == {"state": "ACTIVE", "curRem": 70}
    assert "No active cycle samples" in out["lqHtml"] and "v9-pacer-track" not in out["lqHtml"] and "100% left" not in out["lqHtml"] and "Due" not in out["lqHtml"] and "76% · 0 tok" not in out["lqHtml"]
    assert out["pActual"] == {"type": "solid", "z": 2}
    assert out["aActual"] == {"type": [7, 5], "z": 4}
    assert 'stroke-dasharray="7 5"' in out["svgHtml"]
    assert re.search(r'<path d="M[^"]+" fill="none" stroke="[^"]+" stroke-width="2\.3" stroke-opacity="0\.92" stroke-linecap="round"', out["svgHtml"])

    # Stale snapshot must not write pre-reset closure into quota_history_35d.json and rolls pacer_summary to STANDBY
    from agy_nexus import stats_budget_views  # local check
    stale_lq = {"ls_alive": True, "is_fresh": False}
    stale_snap = {"ls_alive": True, "pools": {"google": {"bucket_5h": {"remaining_pct": 85.0, "has_active_reset": True, "reset_time": real_past_iso}}}}
    stale_q_info: dict[str, Any] = {"live_quota": stale_lq, "pools": stale_snap["pools"]}
    before_bytes = (qh_dir / quota_history.QUOTA_HISTORY_FILENAME).read_bytes()
    stats_budget_views.record_and_attach_pacer_summary(stale_q_info, stale_snap, stale_lq, qh_dir)
    assert (qh_dir / quota_history.QUOTA_HISTORY_FILENAME).read_bytes() == before_bytes
    assert stale_q_info["pacer_summary"]["buckets"]["google_5h"]["cycle_state"] == "STANDBY" and stale_q_info["pacer_summary"]["buckets"]["google_5h"]["remaining_pct"] == 100.0


def test_v474_topbar_flush_alignment_line_budgets_and_bundles() -> None:
    """Verify flush topbar CSS controls, <=500L module line budgets, bundle check, and WORKFLOWS.md v4.7.4 coverage."""
    shell_css = (V9_DIR / "v9_shell.css").read_text(encoding="utf-8")
    banner_css = (V9_DIR / "v9_catalog_banner.css").read_text(encoding="utf-8")
    assert "!important" not in shell_css and "!important" not in banner_css

    for marker in (
        "@media (max-width: 679px)",
        "@media (min-width: 680px) and (max-width: 1099px)",
        "@media (pointer: coarse) and (min-width: 1100px)",
    ):
        idx = shell_css.index(marker)
        chunk = shell_css[idx:idx + 3000]
        assert "block-size: 30px" in chunk and "max-block-size: 30px" in chunk
        assert "inset: -3px -1px;" in chunk
    assert "block-size: 36px; min-block-size: 36px; max-block-size: 36px;" in shell_css
    assert "block-size: 36px; min-block-size: 36px; max-block-size: 36px;" in banner_css
    assert "block-size: 30px; min-block-size: 30px; max-block-size: 30px;" in banner_css
    assert "gap: 6px;" in shell_css and "gap: 0.35rem;" in shell_css and "gap: 0.32rem;" in shell_css
    assert "max-inline-size: 136px" not in shell_css and "max-inline-size: 150px" not in shell_css and "max-inline-size: 138px" not in shell_css
    assert "max-inline-size: none" in shell_css
    assert ".v9-topbar .v9-caret-down { flex-shrink: 0; }" in shell_css

    touched = [
        REPO_ROOT / "src/agy_nexus/quota_history.py",
        REPO_ROOT / "src/agy_nexus/quota_pacer_period.py",
        REPO_ROOT / "src/agy_nexus/ls_quota_probe.py",
        V9_DIR / "v9_caliper_bars.js",
        V9_DIR / "v9_workload_tables.js",
        V9_DIR / "v9_project_view.js",
        V9_DIR / "v9_quota_caret.js",
        V9_DIR / "v9_charts.js",
        V9_DIR / "v9_pacer_math.js",
        V9_DIR / "v9_burndown.js",
        V9_DIR / "v9_quota_cards.js",
        V9_DIR / "v9_live_quota.js",
        V9_DIR / "v9_tables_and_rail.css",
        V9_DIR / "v9_tables_singleline.css",
        V9_DIR / "v9_shell.css",
        V9_DIR / "v9_catalog_banner.css",
    ]
    for path in touched:
        assert len(path.read_text(encoding="utf-8").splitlines()) <= 500, f"{path} exceeded 500L"

    bundle_chk = subprocess.run([sys.executable, "scripts/build_web_bundles.py", "--check"], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert bundle_chk.returncode == 0, f"STDOUT:\n{bundle_chk.stdout}\nSTDERR:\n{bundle_chk.stderr}"

    wf_doc = (REPO_ROOT / "docs/WORKFLOWS.md").read_text(encoding="utf-8")
    for tok in ("v4.7.4", "0–50%", "hourly_timeline", "STANDBY", "inset: -3px -1px"):
        assert tok in wf_doc
