#!/usr/bin/env python3
"""tests/test_v566_wave1_difficulty_and_rhythm.py — Hermetic Wave 1 Difficulty, Execution Mode, Rhythm & Showcase Suite."""
from __future__ import annotations

import json, math, shutil, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, SCRIPTS_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "scripts", REPO_ROOT / "web" / "v9"
for _p in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_nexus.execution_mode as em
import export_depersonalized_showcase as eds

_NODE_MINI_DOM = """
const fs = require("fs");
function makeMiniDom(theme = "light") {
  function makeNode(tag, text = "") {
    const attrs = {}, listeners = {};
    return {
      tagName: String(tag).toUpperCase(), className: "", _text: text, style: {},
      children: [], listeners,
      get firstChild() { return this.children[0] || null; },
      get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") : this._text; },
      set textContent(v) { this.children = []; this._text = v == null ? "" : String(v); },
      appendChild(c) { if (c) this.children.push(c); return c; },
      removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); return c; },
      setAttribute(k, v) { attrs[k] = String(v); },
      getAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
      addEventListener(t, fn) { (listeners[t] ||= []).push(fn); },
    };
  }
  const doc = {
    documentElement: { dataset: { theme }, getAttribute: (k) => (k === "data-theme" ? theme : null) },
    createElement: (tag) => makeNode(tag),
    createElementNS: (_ns, tag) => makeNode(tag),
    createTextNode: (txt) => makeNode("#text", String(txt)),
  };
  return { doc, makeNode };
}
function findAll(node, pred, out = []) {
  if (!node) return out;
  if (pred(node)) out.push(node);
  for (const ch of node.children || []) findAll(ch, pred, out);
  return out;
}
const hasCls = (n, cls) => String(n.className || "").split(/\\s+/).includes(cls);
"""


def _run_node(tmp_path: Path, filename: str, body: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for Wave 1 frontend verification"
    runner = tmp_path / filename
    runner.write_text(_NODE_MINI_DOM + body, encoding="utf-8")
    proc = subprocess.run([node_bin, str(runner)], capture_output=True, text=True, check=False, timeout=15)
    assert proc.returncode == 0, f"Node test {filename} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


# --- 1. Task Difficulty & Pace (v9_speed_difficulty.js) ---


def test_speed_difficulty_iso_contours_and_pill_layout(tmp_path: Path) -> None:
    """Verify exact log-log iso-duration contours (30s..30m) and zero-overlap margin pills at 390/860/1440px."""
    js_path = json.dumps(str(V9_DIR / "v9_speed_difficulty.js"))
    out = _run_node(tmp_path, "test_iso.cjs", f"""
const SD = require({js_path});
const xS = SD.buildStepsXScale(44, 780), yS = SD.buildDifficultyYScale(24, 280);
const bounds = {{ x0: 44, x1: 780, y0: 24, y1: 280 }};
const segs = [30, 120, 600, 1800].map((sec) => SD.computeIsoSegment(sec, xS, yS, bounds));
const widths = [390, 860, 1440].map((w) => {{
  const bx = {{ x0: 44, x1: w - 16, y0: 24, y1: 280 }};
  const xs = SD.buildStepsXScale(bx.x0, bx.x1), ys = SD.buildDifficultyYScale(bx.y0, bx.y1);
  const grp = {{ children: [], appendChild(n) {{ this.children.push(n); }} }};
  const count = SD.renderIsoDurationContours(null, grp, xs, ys, bx, {{
    svgCreate: (tag, attrs) => ({{ tag, attrs: attrs || {{}}, textContent: "" }}),
  }});
  const rects = grp.children.filter((n) => n.tag === "rect").map((n) => ({{
    sec: Number(n.attrs["data-iso-sec"]), x: parseFloat(n.attrs.x), y: parseFloat(n.attrs.y),
    w: parseFloat(n.attrs.width), h: parseFloat(n.attrs.height),
  }}));
  let overlaps = 0;
  for (let i = 0; i < rects.length; i += 1) {{
    for (let j = i + 1; j < rects.length; j += 1) {{
      const a = rects[i], b = rects[j];
      if (!(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y)) overlaps += 1;
    }}
  }}
  const topMarginOk = rects.filter((r) => r.y < bx.y0).every((r) => r.x >= bx.x0 && r.x + r.w <= bx.x1 && r.y >= 0);
  const leftMarginOk = rects.filter((r) => r.y >= bx.y0).every((r) => r.x >= bx.x0 && r.y + r.h <= bx.y1);
  return {{ w, count, rectCount: rects.length, overlaps, topMarginOk, leftMarginOk }};
}});
console.log(JSON.stringify({{ segs, widths }}));
""")
    for seg in out["segs"]:
        assert seg is not None
        sec = seg["sec"]
        assert abs(seg["entrySteps"] * seg["entrySps"] - sec) / sec <= 0.01
        assert abs(seg["exitSteps"] * seg["exitSps"] - sec) / sec <= 0.01
        assert 1 <= seg["entrySteps"] <= 600 and 1 <= seg["exitSteps"] <= 600
        assert 0.2 <= seg["entrySps"] <= 60 and 0.2 <= seg["exitSps"] <= 60
    for wr in out["widths"]:
        assert wr["count"] == 4 and wr["rectCount"] == 4
        assert wr["overlaps"] == 0 and wr["topMarginOk"] and wr["leftMarginOk"]


def test_speed_difficulty_routing_fit_helpers_and_clamping(tmp_path: Path) -> None:
    """Verify evaluateRoutingFit classifications, view/key/duration helpers, and log-log outlier clamping."""
    js_path = json.dumps(str(V9_DIR / "v9_speed_difficulty.js"))
    out = _run_node(tmp_path, "test_fit.cjs", f"""
const SD = require({js_path});
const overkill = [
  SD.evaluateRoutingFit({{ tier: "pro", steps: 8, sps: 5 }}),
  SD.evaluateRoutingFit({{ modelKey: "gemini-4-carbon", steps: 10, durSec: 60 }}),
  SD.evaluateRoutingFit({{ roleKey: "opus", steps: 12, sps: 4 }}),
  SD.evaluateRoutingFit({{ modelKey: "claude-sonnet-5.5", steps: 5, sps: 10 }}),
  SD.evaluateRoutingFit({{ modelKey: "argon", steps: 14, durSec: 119 }}),
];
const fit = [
  SD.evaluateRoutingFit({{ modelKey: "gemini-4-hydrogen", steps: 8, sps: 5 }}),
  SD.evaluateRoutingFit({{ modelKey: "gemini-helium", steps: 10, sps: 6 }}),
  SD.evaluateRoutingFit({{ tier: "flash", steps: 12, sps: 5 }}),
  SD.evaluateRoutingFit({{ tier: "pro", steps: 40, sps: 5 }}),
];
const heavy = [
  SD.evaluateRoutingFit({{ steps: 181, sps: 2 }}),
  SD.evaluateRoutingFit({{ steps: 50, durSec: 1201 }}),
];
const neutral = [
  SD.evaluateRoutingFit(null),
  SD.evaluateRoutingFit({{ steps: 0, sps: 5 }}),
  SD.evaluateRoutingFit({{ steps: 10, sps: 0 }}),
];
const xs = SD.buildStepsXScale(10, 110), ys = SD.buildDifficultyYScale(20, 220);
console.log(JSON.stringify({{
  overkill, fit, heavy, neutral,
  views: [SD.isDifficultyPaceView({{ xKey: "steps" }}), SD.isDifficultyPaceView({{ id: "pace" }}), SD.isDifficultyPaceView({{ xKey: "tokens" }})],
  keys: [SD.isLogStepsKey("steps"), SD.isLogStepsKey("AVG_STEPS"), SD.isLogStepsKey("tokens")],
  durs: [0, -2, NaN, Infinity, 0.3, 45, 120, 125, 3660].map((v) => SD.formatDurationSec(v)),
  xClamp: [0.2, 900, NaN, Infinity].map((v) => xs.clampX(v)),
  yClamp: [0.1, 120, NaN, Infinity].map((v) => ys.clampY(v)),
}}));
""")
    assert all(r["status"] == "overkill" and r["tone"] == "warn" for r in out["overkill"])
    assert all(r["status"] == "fit" and r["tone"] == "ok" for r in out["fit"])
    assert all(r["status"] == "heavy" and r["tone"] == "info" for r in out["heavy"])
    assert all(r["status"] == "neutral" and r["tone"] == "muted" for r in out["neutral"])
    assert out["views"] == [True, True, False]
    assert out["keys"] == [True, True, False]
    assert out["durs"] == ["--", "--", "--", "--", "<1s", "45s", "2m", "2m 05s", "1h 01m"]
    assert [(c["value"], c["clampedLow"], c["clampedHigh"]) for c in out["xClamp"]] == [
        (1, True, False), (600, False, True), (1, True, False), (600, False, True),
    ]
    assert [(c["value"], c["clampedLow"], c["clampedHigh"]) for c in out["yClamp"]] == [
        (0.2, True, False), (60, False, True), (0.2, True, False), (60, False, True),
    ]


def test_speed_plot_routing_fit_data_fit_attr(tmp_path: Path) -> None:
    """Verify SpeedDifficulty.evaluateRoutingFit statuses/tones and that SpeedPlot.renderPlot emits no Routing Fit badges."""
    sd_js, sp_js = json.dumps(str(V9_DIR / "v9_speed_difficulty.js")), json.dumps(str(V9_DIR / "v9_speed_plot.js"))
    out = _run_node(tmp_path, "test_fit_badge.cjs", f"""
const {{ doc, makeNode }} = makeMiniDom("light");
doc.addEventListener = () => {{}}; global.document = doc; global.window = global;
require({sd_js}); require({sp_js});
const rows = [
  {{ key: "gemini-4-carbon", label: "Carbon", steps: 8, sps: 5, runs: 10, clean: 90, tokens: 12000, cache: 84 }},
  {{ key: "heavy-model", label: "Heavy", steps: 220, sps: 6, runs: 10, clean: 80, tokens: 45000, cache: 78 }},
  {{ key: "gemini-4-hydrogen", label: "Hydrogen", steps: 20, sps: 4, runs: 10, clean: 95, tokens: 18000, cache: 82 }},
];
const fits = rows.map((r) => {{
  const fit = global.AgyV9.SpeedDifficulty.evaluateRoutingFit({{ modelKey: r.key, steps: r.steps, sps: r.sps }});
  return {{ status: fit.status, toneCls: "is-" + fit.tone }};
}});
const data = {{ by_model: rows }};
const plotPopovers = ["cohort:gemini-4-carbon", "cohort:heavy-model", "cohort:gemini-4-hydrogen"].map((popId) => {{
  const host = makeNode("div"); host.clientWidth = 860;
  global.AgyV9.SpeedPlot.renderPlot(host, {{ data, view: "models", xKey: "tokens", yKey: "cache", activePopoverId: popId }});
  return {{
    hasPopover: findAll(host, (n) => hasCls(n, "v9-speed-popover")).length > 0,
    fitBadgeCount: findAll(host, (n) => hasCls(n, "v9-speed-fit-badge")).length,
  }};
}});
console.log(JSON.stringify({{ fits, plotPopovers }}));
""")
    assert out["fits"] == [
        {"status": "overkill", "toneCls": "is-warn"},
        {"status": "heavy", "toneCls": "is-info"},
        {"status": "fit", "toneCls": "is-ok"},
    ]
    assert out["plotPopovers"] == [
        {"hasPopover": True, "fitBadgeCount": 0},
        {"hasPopover": True, "fitBadgeCount": 0},
        {"hasPopover": True, "fitBadgeCount": 0},
    ]


# --- 2. Execution-Mode Backend (src/agy_nexus/execution_mode.py) ---


def test_load_auto_cids_strict_memoization_and_corrupt_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify strict created_new_session is True, corrupt JSON tolerance, missing dir, and mtime invalidation."""
    monkeypatch.setattr(em, "_AUTO_CIDS_CACHE", {})
    assert em.load_auto_cids(tmp_path / "missing_dir") == set()

    bg = tmp_path / "bg"
    bg.mkdir()
    (bg / "job-01.json").write_text(json.dumps({"created_new_session": True, "conversation_id": "cid-auto-1"}))
    (bg / "job-02.json").write_text(json.dumps({"created_new_session": False, "conversation_id": "cid-manual-resume"}))
    (bg / "job-03.json").write_text(json.dumps({"created_new_session": "true", "conversation_id": "cid-str-true"}))
    (bg / "job-bad.json").write_text("{corrupt json", encoding="utf-8")
    (bg / "other.json").write_text(json.dumps({"created_new_session": True, "conversation_id": "cid-ignored"}))

    assert em.load_auto_cids(bg) == {"cid-auto-1"}
    (bg / "job-04.json").write_text(json.dumps({"created_new_session": True, "conversation_id": "cid-auto-2"}))
    assert em.load_auto_cids(bg) == {"cid-auto-1", "cid-auto-2"}


def test_collect_auto_s1_maps_inheritance_cycles_api_budget_and_clamping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify subagent lineage, cycle safety, 0-step API budget tokens, 6h archived ledger distribution, and clamping."""
    monkeypatch.setattr(em, "_AUTO_CIDS_CACHE", {})
    bg = tmp_path / "bg"
    bg.mkdir()
    (bg / "job-root.json").write_text(json.dumps({"created_new_session": True, "conversation_id": "cid-root"}))
    (bg / "job-arch.json").write_text(json.dumps({"created_new_session": True, "conversation_id": "cid-arch"}))

    ts_utc = datetime(2026, 4, 10, 14, 30, tzinfo=timezone.utc).timestamp()
    api_bud = bg / "gemini_api_budget.json"
    api_bud.write_text(json.dumps({"entries": [
        {"ts": ts_utc, "in": 200, "cached": 50, "out": 150},
        {"ts": 1e20, "tokens": 999},
        {"date_iso": "2026-04-10", "tokens": 300},
    ]}))

    conv_cache = {
        "cid-root": {"slot_1h_steps": {"2026-04-10T14": 10}, "slot_1h_tokens": {"2026-04-10T14": 1000}},
        "cid-child-p": {"parent_id": "cid-root", "slot_1h_steps": {"2026-04-10T14": 5}, "slot_1h_tokens": {"2026-04-10T14": 500}},
        "cid-child-r": {"root_cid": "cid-root", "slot_1h_steps": {"2026-04-10T15": 8}, "slot_1h_tokens": {"2026-04-10T15": 800}},
        "cid-cyc-a": {"parent_id": "cid-cyc-b", "slot_1h_steps": {"2026-04-10T16": 7}, "slot_1h_tokens": {"2026-04-10T16": 700}},
        "cid-cyc-b": {"parent_id": "cid-cyc-a", "slot_1h_steps": {"2026-04-10T16": 3}, "slot_1h_tokens": {"2026-04-10T16": 300}},
        "cid-manual": {"slot_1h_steps": {"2026-04-10T17": 20}, "slot_1h_tokens": {"2026-04-10T17": 2000}},
    }
    ledger_convs = [
        {"conversation_id": "cid-root", "by_date_model": {"2026-04-10": {"m": {"steps": 999, "tokens": 9999}}}},
        {"conversation_id": "cid-arch", "by_date_model": {"2026-04-09": {"m": {"steps": 100, "tokens": 4000}}}},
        {"conversation_id": "cid-arch-manual", "by_date_model": {"2026-04-09": {"m": {"steps": 50, "tokens": 2000}}}},
    ]
    s1_tot_steps = {
        "2026-04-10T14": 12, "2026-04-10T15": 20, "2026-04-10T17": 20,
        "2026-04-09T00": 200, "2026-04-09T06": 200, "2026-04-09T12": 200, "2026-04-09T18": 200,
    }
    s1_tot_toks = {
        "2026-04-10T14": 2500, "2026-04-10T12": 500, "2026-04-10T15": 600, "2026-04-10T17": 2000,
        "2026-04-09T00": 5000, "2026-04-09T06": 5000, "2026-04-09T12": 5000, "2026-04-09T18": 5000,
    }

    auto_st, auto_tk = em.collect_auto_s1_maps(
        conv_cache, s1_tot_steps, s1_tot_toks,
        bg_dir=bg, api_budget_path=api_bud, ledger_convs=ledger_convs, today_d="2026-04-10", tz="UTC",
    )
    assert auto_st["2026-04-10T14"] == 12  # 10 + 5 clamped to 12; live cid-root not double-counted
    assert auto_st["2026-04-10T15"] == 8
    assert "2026-04-10T12" not in auto_st  # API budget adds 0 steps
    assert "2026-04-10T16" not in auto_st and "2026-04-10T17" not in auto_st
    assert auto_tk["2026-04-10T14"] == 1900  # 1000 + 500 + 400 API tokens; 1e20 corrupt ts skipped
    assert auto_tk["2026-04-10T12"] == 300   # date_iso API fallback -> T12
    assert auto_tk["2026-04-10T15"] == 600   # 800 clamped to total 600
    assert sum(auto_st[f"2026-04-09T{s}"] for s in ("00", "06", "12", "18")) == 100
    assert sum(auto_tk[f"2026-04-09T{s}"] for s in ("00", "06", "12", "18")) == 4000
    for k, v in auto_st.items():
        assert 0 < v <= s1_tot_steps.get(k, 0)
    for k, v in auto_tk.items():
        assert 0 < v <= s1_tot_toks.get(k, 0)

    scoped_bud = bg / "scoped_budget.json"
    scoped_bud.write_text(json.dumps({"entries": [
        {"ts": ts_utc, "tokens": 400, "project_id": "proj-a"},
        {"ts": ts_utc, "tokens": 500, "project_id": "proj-b"},
        {"ts": 1e20, "tokens": 700, "project_id": "proj-a"},
    ]}))
    (bg / "job-arch-b.json").write_text(json.dumps({"created_new_session": True, "conversation_id": "cid-arch-b"}))
    scoped_ledger = [
        {"conversation_id": "cid-arch", "project_id": "proj-a", "by_date_model": {"2026-04-09": {"m": {"steps": 40, "tokens": 400}}}},
        {"conversation_id": "cid-arch-b", "project_id": "proj-b", "by_date_model": {"2026-04-09": {"m": {"steps": 80, "tokens": 800}}}},
    ]
    st_a, tk_a = em.collect_auto_s1_maps(
        {}, s1_tot_steps, s1_tot_toks, bg_dir=bg, api_budget_path=scoped_bud,
        ledger_convs=scoped_ledger, today_d="2026-04-10", tz="UTC", target_pid="proj-a",
    )
    assert tk_a.get("2026-04-10T14") == 400
    assert sum(st_a[f"2026-04-09T{s}"] for s in ("00", "06", "12", "18")) == 40
    assert sum(tk_a[f"2026-04-09T{s}"] for s in ("00", "06", "12", "18")) == 400


def test_resolve_next_5h_reset_pool_priority_and_midnight_wrap() -> None:
    """Verify Google-over-Claude priority, Claude fallback, standby None, and same-day vs past-midnight flags."""
    tz = ZoneInfo("America/New_York")
    now_eve = datetime(2026, 4, 10, 18, 30, tzinfo=tz).timestamp()
    res_same = em.resolve_next_5h_reset({"pools": {
        "google": {"bucket_5h": {"has_active_reset": True, "standby": False, "reset_epoch": now_eve + 15300}},
        "claude": {"bucket_5h": {"has_active_reset": True, "standby": False, "reset_epoch": now_eve + 3600}},
    }}, now_epoch=now_eve, display_tz=tz)
    assert res_same is not None and res_same["pool"] == "google"
    assert res_same["reset_hour"] == 22 and res_same["reset_minute"] == 45
    assert res_same["daypart_id"] == "evening" and res_same["is_ahead_today"] is True

    now_late = datetime(2026, 4, 10, 22, 30, tzinfo=tz).timestamp()
    res_wrap = em.resolve_next_5h_reset({"pools": {
        "google": {"bucket_5h": {"has_active_reset": False, "standby": True, "reset_epoch": now_late + 7200}},
        "claude": {"bucket_5h": {"has_active_reset": True, "standby": False, "reset_epoch": now_late + 13500}},
    }}, now_epoch=now_late, display_tz=tz)
    assert res_wrap is not None and res_wrap["pool"] == "claude"
    assert res_wrap["reset_hour"] == 2 and res_wrap["reset_minute"] == 15
    assert res_wrap["daypart_id"] == "overnight" and res_wrap["is_ahead_today"] is False

    assert em.resolve_next_5h_reset({"pools": {
        "google": {"bucket_5h": {"standby": True, "has_active_reset": False}},
        "claude": {"bucket_5h": {"standby": True, "has_active_reset": False}},
    }}, now_epoch=now_late, display_tz=tz) is None


# --- 3. Manual vs. Automated Rhythm (v9_demo_cadence, v9_cadence_rhythm, v9_cadence_linear) ---


def _cadence_loader_js() -> str:
    return "\n".join([
        "const { doc, makeNode } = makeMiniDom('light');",
        "global.document = doc; global.window = global;",
        "global.AgyV9 = { state: { theme: 'light' } }; global.V9 = global.AgyV9;",
        f"require({json.dumps(str(V9_DIR / 'v9_demo_cadence.js'))});",
        f"require({json.dumps(str(V9_DIR / 'v9_cadence_rhythm.js'))});",
        f"require({json.dumps(str(V9_DIR / 'v9_cadence_linear.js'))});",
        "const { DemoCadence, CadenceRhythm, CadenceLinear } = global.AgyV9;",
    ])


def test_rhythm_zero_pct_baseline_and_demo_conservation(tmp_path: Path) -> None:
    """Verify 0% auto live single-hue series and deterministic DemoCadence conservation."""
    out = _run_node(tmp_path, "test_rhythm_demo.cjs", _cadence_loader_js() + """
const tok = Array.from({ length: 24 }, (_, i) => (i + 1) * 100 + 0.5);
const stp = Array.from({ length: 24 }, (_, i) => i + 2);
const baseH = {
  is_live: true, has_automated: false, now_hour: 14,
  totals: { tokens: { span_avg: tok }, steps: { span_avg: stp } },
};
const liveBundle = { quota_and_pools: { live_quota: { source: "live" } } };
const demoBundle = { quota_and_pools: { live_quota: { source: "demo_showcase" } } };
const topOnlyDemo = { live_quota: { source: "demo_showcase" } };

const liveMode = CadenceRhythm.resolveModeData(baseH, liveBundle);
const topOnlyMode = CadenceRhythm.resolveModeData(baseH, topOnlyDemo);
const liveOpt = CadenceLinear.buildOption(baseH, { mode: "rhythm", bundle: liveBundle });
const liveBars = liveOpt.series.filter((s) => s.type === "bar").map((s) => s.id);
const host = makeNode("div");
CadenceLinear.renderDaypartRibbon(host, baseH, null, null, { bundle: liveBundle });
const legendText = findAll(host, (n) => hasCls(n, "v9-table-footer-legend"))[0]?.textContent || "";

const untouched = DemoCadence.applyIfDemo(baseH, liveBundle) === baseH;
const topOnlyUntouched = DemoCadence.applyIfDemo(baseH, topOnlyDemo) === baseH;
const d1 = DemoCadence.applyIfDemo(baseH, demoBundle);
const d2 = DemoCadence.applyIfDemo(baseH, demoBundle);
let maxTokErr = 0, maxStpErr = 0;
for (let h = 0; h < 24; h += 1) {
  maxTokErr = Math.max(maxTokErr, Math.abs(d1.by_mode.manual.tokens_span_avg[h] + d1.by_mode.automated.tokens_span_avg[h] - tok[h]));
  maxStpErr = Math.max(maxStpErr, Math.abs(d1.by_mode.manual.steps_span_avg[h] + d1.by_mode.automated.steps_span_avg[h] - stp[h]));
}
console.log(JSON.stringify({
  hasAuto: liveMode.hasAutomated, summaryText: CadenceRhythm.computeAutoSummaryText(liveMode),
  liveBars, legendHasZero: legendText.includes("0% automated"),
  untouched, topOnlyUntouched, topOnlyHasAuto: topOnlyMode.hasAutomated, topOnlyMixed: topOnlyMode.isDemoMixed,
  deterministic: JSON.stringify(d1) === JSON.stringify(d2),
  demoMixed: Boolean(d1.has_automated && d1._demo_mixed), maxTokErr, maxStpErr,
}));
""")
    assert out["hasAuto"] is False and out["summaryText"] == "0% automated"
    assert out["liveBars"] == ["cad-rhythm-manual-tok", "cad-rhythm-manual-stp"]
    assert out["legendHasZero"] is True and out["untouched"] is True
    assert out["topOnlyUntouched"] is True and out["topOnlyHasAuto"] is False and out["topOnlyMixed"] is False
    assert out["deterministic"] is True and out["demoMixed"] is True
    assert out["maxTokErr"] < 1e-9 and out["maxStpErr"] < 1e-9


def test_rhythm_reset_pin_same_day_midnight_wrap_and_non_live(tmp_path: Path) -> None:
    """Verify Now + 5h Reset side-by-side badges, forward vs wrapped markArea, Tomorrow note, and non-live suppression."""
    out = _run_node(tmp_path, "test_reset_pin.cjs", _cadence_loader_js() + """
const totals = { tokens: { span_avg: new Array(24).fill(500) }, steps: { span_avg: new Array(24).fill(10) } };
const sameH = {
  is_live: true, now_hour: 18, totals,
  next_5h_reset: { reset_hour: 22, reset_minute: 45, hour_float: 22.75, daypart_id: "evening", remaining_seconds: 15300, is_ahead_today: true },
};
const hostSame = makeNode("div");
CadenceLinear.renderDaypartRibbon(hostSame, sameH, null, null, {});
const eveRow = findAll(hostSame, (n) => n.tagName === "TR" && n.getAttribute("data-daypart") === "evening")[0];
const eveWrap = findAll(eveRow, (n) => hasCls(n, "v9-dp-badges"))[0];
const sameOpt = CadenceLinear.buildOption(sameH, { mode: "rhythm" });
const sameMarkLine = sameOpt.series.find((s) => s.markLine)?.markLine?.data || [];
const sameMarkArea = sameOpt.series.find((s) => s.type === "bar" && s.markArea)?.markArea?.data || [];

const wrapH = {
  is_live: true, now_hour: 22, totals,
  next_5h_reset: { reset_hour: 2, reset_minute: 15, hour_float: 2.25, daypart_id: "overnight", remaining_seconds: 13500, is_ahead_today: false },
};
const wrapPin = CadenceRhythm.resolveNextResetPin(wrapH, {});
const wrapOpt = CadenceLinear.buildOption(wrapH, { mode: "rhythm" });
const wrapAreas = wrapOpt.series.filter((s) => s.markArea && (s.markArea.data || []).some((pair) => pair[0]?.name === "Pre-reset Window"));
const wrapTipHtml = wrapOpt.tooltip.formatter({ dataIndex: 2 });

const histH = { ...sameH, is_live: false };
const undefH = { now_hour: 18, totals, next_5h_reset: sameH.next_5h_reset };
const histBundle = { quota_and_pools: { pools: { google: { bucket_5h: { has_active_reset: true, reset_time: new Date(Date.now() + 3600000).toISOString() } } } } };
const expBundle = { quota_and_pools: { pools: { google: { bucket_5h: { has_active_reset: true, reset_time: new Date(Date.now() - 60000).toISOString() } } } } };
const histPin = CadenceRhythm.resolveNextResetPin(histH, histBundle);
const undefPin = CadenceRhythm.resolveNextResetPin(undefH, histBundle);
const expPin = CadenceRhythm.resolveNextResetPin({ is_live: true, now_hour: 18, totals }, expBundle);
const histOpt = CadenceLinear.buildOption(histH, { mode: "rhythm", bundle: histBundle });
const hostHist = makeNode("div");
CadenceLinear.renderDaypartRibbon(hostHist, histH, null, null, { bundle: histBundle });
console.log(JSON.stringify({
  eveChildren: (eveWrap?.children || []).map((c) => ({ cls: c.className, txt: c.textContent, title: c.getAttribute("title") })),
  sameMarkLine: sameMarkLine.map((m) => ({ name: m.name, xAxis: m.xAxis })),
  sameAreaBounds: sameMarkArea[0] ? [sameMarkArea[0][0].name, sameMarkArea[0][0].xAxis, sameMarkArea[0][1].xAxis] : null,
  wrapTomorrowNote: wrapPin?.tomorrowNote, wrapAreaCount: wrapAreas.length, wrapTipHasTomorrow: wrapTipHtml.includes("Tomorrow"),
  histPin, undefPin, expPin, histResetMarkLines: histOpt.series.filter((s) => s.markLine && s.markLine.data.some((d) => d.name === "5h Reset")).length,
  histResetBadges: findAll(hostHist, (n) => hasCls(n, "v9-dp-reset")).length,
}));
""")
    assert out["eveChildren"] == [
        {"cls": "v9-dp-now", "txt": "Now", "title": None},
        {"cls": "v9-dp-reset", "txt": "5h Reset", "title": "5h Reset at 22:45"},
    ]
    assert out["sameMarkLine"] == [{"name": "Now", "xAxis": 18}, {"name": "5h Reset", "xAxis": 22}]
    assert out["sameAreaBounds"] == ["Pre-reset Window", 18, 22]
    assert out["wrapTomorrowNote"] == "Tomorrow" and out["wrapAreaCount"] == 0 and out["wrapTipHasTomorrow"] is True
    assert out["histPin"] is None and out["undefPin"] is None and out["expPin"] is None
    assert out["histResetMarkLines"] == 0 and out["histResetBadges"] == 0


# --- 4. Showcase Privacy Allowlist (scripts/export_depersonalized_showcase.py) ---


def test_sanitize_hourly_horizons_allowlist_and_strips_next_5h_reset() -> None:
    """Verify _sanitize_hourly_horizons keeps mode/daypart automated fields, clamps pct, and strips next_5h_reset."""
    dirty = {
        "is_live": False, "now_hour": 14, "has_automated": 1, "automated_pct": 142.345,
        "next_5h_reset": {"pool": "google", "reset_epoch": 1890000000.0, "reset_time": "2029-11-22T01:20:00Z"},
        "by_mode": {
            "manual": {"label": "Custom Secret Manual", "tokens_span_avg": [10.123, float("nan")], "steps_span_avg": [2, 3], "secret": "drop"},
            "automated": {"label": "Custom Auto", "tokens_span_avg": [5.5], "steps_span_avg": [1, float("inf")]},
            "extra_mode": {"label": "DropMe", "tokens_span_avg": [99]},
        },
        "dayparts": [{
            "id": "overnight", "label": "Overnight", "range": "00h-05h", "hours": [0, 5],
            "automated_tokens_span_avg": 50.256, "manual_tokens_span_avg": 40.0,
            "automated_steps_span_avg": 5, "automated_pct": -4.2, "is_reset": True, "leak_field": "drop",
        }],
    }
    clean = eds._sanitize_hourly_horizons(dirty, dp=None)
    assert clean is not None
    assert "next_5h_reset" not in clean
    assert "1890000000" not in json.dumps(clean) and "2029-11-22" not in json.dumps(clean)
    assert clean["has_automated"] is True and clean["automated_pct"] == 100.0
    assert set(clean["by_mode"].keys()) == {"manual", "automated"}
    assert clean["by_mode"]["manual"]["label"] == "Manual / Interactive"
    assert clean["by_mode"]["automated"]["label"] == "Automated"
    assert "secret" not in clean["by_mode"]["manual"]
    for mk in ("manual", "automated"):
        for ak in ("tokens_span_avg", "steps_span_avg"):
            arr = clean["by_mode"][mk][ak]
            assert len(arr) == 24 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in arr)
    dp0 = clean["dayparts"][0]
    assert dp0["is_reset"] is False and dp0["automated_pct"] == 0.0 and "leak_field" not in dp0
    assert dp0["automated_tokens_span_avg"] == 50.26 and dp0["manual_tokens_span_avg"] == 40.0
    assert dp0["automated_steps_span_avg"] == 5
