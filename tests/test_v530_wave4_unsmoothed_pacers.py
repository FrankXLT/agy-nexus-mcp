"""Regression and Node-VM behavioral checks for Release v5.3 Wave 4 (Unsmoothed 5h/7d Quota Pacers & Flat Idle Plateaus)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from agy_nexus import gemini_budget, quota_history  # noqa: E402
from agy_nexus.quota_pacer_period import _display_tz  # noqa: E402

WEB_V9 = REPO_ROOT / "web" / "v9"
DISPLAY_TZ = _display_tz()


def _run_node(tmp_path: Path, name: str, files: list[str], body: str) -> dict:
    loads = "\n".join(
        f"vm.runInContext(fs.readFileSync({json.dumps(str(WEB_V9 / f))}, 'utf8'), ctx);"
        for f in files
    )
    script = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, store = {{}};
const mkEl = (id, tag = "div") => (elems[id] = elems[id] || {{
  id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", hidden: false, style: {{}},
  attrs: {{ id }}, dataset: {{}}, children: [], clientWidth: 440, clientHeight: 168,
  setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return this.attrs[k] ?? null; }},
  removeAttribute(k) {{ delete this.attrs[k]; }},
  classList: {{ add() {{}}, remove() {{}}, toggle() {{}}, contains() {{ return false; }} }},
  querySelectorAll() {{ return []; }}, querySelector() {{ return null; }},
  closest() {{ return null; }}, addEventListener() {{}}, appendChild(c) {{ this.children.push(c); return c; }},
}});
const doc = {{
  documentElement: {{ getAttribute: () => "dark", dataset: {{ theme: "dark" }} }},
  getElementById: (id) => elems[id] || null,
  createElement: (tag) => mkEl(`anon_${{Object.keys(elems).length}}`, tag),
  querySelectorAll: () => [],
}};
const ctx = vm.createContext({{
  console, Date, Math, Number, String, Array, Object, Set, Map, JSON, RegExp, isFinite, URLSearchParams, URL,
  document: doc, location: {{ search: "", hash: "", hostname: "localhost" }}, navigator: {{}},
  localStorage: {{ getItem: (k) => store[k] ?? null, setItem: (k, v) => {{ store[k] = String(v); }} }},
  setTimeout, clearTimeout, addEventListener() {{}}, removeEventListener() {{}},
}});
ctx.window = ctx; ctx.globalThis = ctx; ctx.mkEl = mkEl;
{loads}
vm.runInContext({json.dumps(body)}, ctx);
"""
    p = tmp_path / name
    p.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(p)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v530_wave4_module_line_budgets_and_no_smooth_tokens() -> None:
    """Enforce <= 500L module caps and verify smoothMonotone / buildSmoothSvgPath are absent."""
    for rel in (
        "src/agy_nexus/quota_history.py",
        "src/agy_nexus/gemini_budget.py",
        "web/v9/v9_burndown.js",
        "web/v9/v9_pacer_math.js",
    ):
        lines = (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500L cap ({len(lines)} lines)"

    bd_js = (WEB_V9 / "v9_burndown.js").read_text(encoding="utf-8")
    assert "smoothMonotone" not in bd_js
    assert "buildSmoothSvgPath" not in bd_js


def test_v530_wave4_unsmoothed_echarts_and_linear_svg_paths(tmp_path: Path) -> None:
    """Verify every 5h/7d pacer ECharts series sets smooth: false, legacy burndown sets smooth: false, and fallback SVGs use L-only commands."""
    body = """
const fut = new Date(Date.now() + 7200e3).toISOString();
const pacerDoc = {
  buckets: {
    google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 65, remaining_pct: 45, reset_time: fut, active_pace_pct_per_day: 240, trailing_pace_pct_per_day: 180, active_curve: [[0, 100], [20, 100], [25, 70], [55, 70], [65, 45]] },
    claude_5h: { id: "claude_5h", pool: "claude", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 65, remaining_pct: 60, reset_time: fut, active_pace_pct_per_day: 160, trailing_pace_pct_per_day: 120, active_curve: [[0, 100], [30, 100], [35, 60], [65, 60]] },
    google_weekly: { id: "google_weekly", pool: "google", window: "7d", cycle_state: "ACTIVE", standby: false, elapsed_pct: 40, remaining_pct: 55, reset_time: fut, active_pace_pct_per_day: 24, trailing_pace_pct_per_day: 18, active_curve: [[0, 100], [15, 100], [18, 70], [35, 70], [40, 55]] },
    claude_weekly: { id: "claude_weekly", pool: "claude", window: "7d", cycle_state: "ACTIVE", standby: false, elapsed_pct: 40, remaining_pct: 75, reset_time: fut, active_pace_pct_per_day: 12, trailing_pace_pct_per_day: 8, active_curve: [[0, 100], [25, 100], [28, 75], [40, 75]] },
  },
  api: {
    "5h": { limit_usd: 5, spent_usd: 2, headroom_usd: 3, elapsed_pct: 65, clock_mode: "synced_google", reset_time: fut, series: [{ elapsed_pct: 0, remaining_usd: 5 }, { elapsed_pct: 40, remaining_usd: 5 }, { elapsed_pct: 40, remaining_usd: 3 }, { elapsed_pct: 65, remaining_usd: 3 }] },
    "7d": { limit_usd: 20, spent_usd: 6, headroom_usd: 14, elapsed_pct: 40, clock_mode: "synced_google", reset_time: fut, series: [{ elapsed_pct: 0, remaining_usd: 20 }, { elapsed_pct: 20, remaining_usd: 20 }, { elapsed_pct: 20, remaining_usd: 14 }, { elapsed_pct: 40, remaining_usd: 14 }] },
  },
};
const bundle = {
  gemini_api_budget: { configured: true, state: "OK", windows: pacerDoc.api },
  quota_and_pools: { live_quota: { state: "LIVE", ls_alive: true, is_fresh: true }, pools: { google: { bucket_5h: { remaining_pct: 45, reset_time: fut }, bucket_weekly: { remaining_pct: 55, reset_time: fut } }, claude: { bucket_5h: { remaining_pct: 60, reset_time: fut }, bucket_weekly: { remaining_pct: 75, reset_time: fut } } } },
};
const opt5 = V9.Burndown.buildPacerChartOption("5h", pacerDoc, bundle, { metric: "steps", poolFilter: "all" });
const opt7 = V9.Burndown.buildPacerChartOption("7d", pacerDoc, bundle, { metric: "steps", poolFilter: "all" });
const svg5 = mkEl("svg5"), svg7 = mkEl("svg7");
V9.Burndown.renderPacerFallbackSvg(svg5, "5h", opt5);
V9.Burndown.renderPacerFallbackSvg(svg7, "7d", opt7);

let legacyOpt = null;
window.echarts = { init: () => ({ setOption(o) { legacyOpt = o; }, isDisposed: () => false, dispose() {} }) };
mkEl("v9BurndownCard"); mkEl("v9BurndownChart");
V9.Burndown.renderBurndown({ quota_and_pools: { burndown: { windows: { "5h": [{ id: "google_5h", pool: "google", window: "5h", points: [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 25, remaining_pct: 100 }, { elapsed_pct: 30, remaining_pct: 70 }] }] } } } });
console.log(JSON.stringify({ opt5Series: opt5.series, opt7Series: opt7.series, svg5: svg5.innerHTML, svg7: svg7.innerHTML, legacySeries: legacyOpt?.series || [] }));
"""
    out = _run_node(tmp_path, "wave4_unsmoothed.cjs", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js"], body)

    for win_label, series in (("5h", out["opt5Series"]), ("7d", out["opt7Series"])):
        actual_ids = {s["id"] for s in series if s["id"].endswith("_actual")}
        assert actual_ids == {f"google_{win_label}_actual", f"partner_{win_label}_actual", f"api_{win_label}_actual"}
        for sr in series:
            assert sr.get("smooth") is False, f"{sr['id']} must set smooth: false"
            assert "smoothMonotone" not in sr, f"{sr['id']} must not define smoothMonotone"

    assert len(out["legacySeries"]) == 1
    assert out["legacySeries"][0].get("smooth") is False
    assert "smoothMonotone" not in out["legacySeries"][0]

    for svg_html in (out["svg5"], out["svg7"]):
        d_attrs = re.findall(r'<path d="([^"]+)"', svg_html)
        assert len(d_attrs) >= 3
        for d in d_attrs:
            assert " L" in d, f"Expected straight polyline L segments in {d}"
            assert "C" not in d, f"Unexpected Bezier curve command C in {d}"


def test_v530_wave4_backfill_flat_idle_plateaus(tmp_path: Path) -> None:
    """Verify 5h and 7d backfill anchors flat horizontal plateaus before active hours and into earliest live snapshots."""
    # Case A: 7d cycle starting at 00:00 with overnight idle 00..02, active 02..03, idle 03..06, active 06..07, idle 07..12 -> snapshot at 12:00 (60%)
    t0 = datetime(2026, 12, 1, 0, 0, tzinfo=DISPLAY_TZ).timestamp()
    earliest_ep = t0 + 12 * 3600.0
    eval_ep = t0 + 14 * 3600.0
    reset_ep = t0 + 7 * 86400.0
    bg_dir = tmp_path / "bg_7d"
    bg_dir.mkdir()
    doc7 = {
        "schema_version": 1, "retention_days": 400, "updated_epoch": eval_ep,
        "buckets": {
            "google_weekly": {
                "id": "google_weekly", "label": "Gemini 7d", "pool": "google", "window": "7d", "window_seconds": 604800,
                "last_obs": {"ts": eval_ep, "remaining_pct": 60.0, "reset_epoch": reset_ep, "elapsed_pct": round((14 / 168) * 100, 2), "standby": False},
                "active_cycle": {
                    "cycle_id": "g7_idle", "started_ts": t0, "reset_epoch": reset_ep, "opened_by_early_refill": False,
                    "points": [{"ts": quota_history._iso_utc(earliest_ep), "epoch": earliest_ep, "elapsed_hours": 12.0, "elapsed_pct": round((12 / 168) * 100, 2), "remaining_pct": 60.0, "used_pct": 40.0}],
                },
                "closed_cycles": [],
            },
        },
    }
    (bg_dir / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(doc7), encoding="utf-8")
    slot_02 = datetime.fromtimestamp(t0 + 2 * 3600 + 60, tz=DISPLAY_TZ).strftime("%Y-%m-%dT%H")
    slot_06 = datetime.fromtimestamp(t0 + 6 * 3600 + 60, tz=DISPLAY_TZ).strftime("%Y-%m-%dT%H")
    (bg_dir / "nexus_stats_cache.json").write_text(
        json.dumps({"conversations": {"c1": {"slot_1h_models": {slot_02: {"carbon": 10}, slot_06: {"carbon": 30}}}}}),
        encoding="utf-8",
    )
    b7 = quota_history.build_pacer_response(bg_dir, now_ts=eval_ep)["buckets"]["google_weekly"]
    assert b7["backfilled"] is True
    curve7 = [(p["elapsed_hours"], p["remaining_pct"]) for p in b7["active_curve"]]
    assert curve7 == [
        (0.0, 100.0),
        (2.0, 100.0),
        (3.0, 90.0),
        (6.0, 90.0),
        (7.0, 60.0),
        (12.0, 60.0),
    ]

    # Case B: 5h Partner cycle with idle 10..11, active 11..12, idle 12..13:30 -> snapshot at 13:30 (50%)
    p0 = datetime(2026, 12, 2, 10, 0, tzinfo=DISPLAY_TZ).timestamp()
    p_early = p0 + 3.5 * 3600.0
    p_eval = p0 + 4.0 * 3600.0
    p_rst = p0 + 5.0 * 3600.0
    bg5 = tmp_path / "bg_5h"
    bg5.mkdir()
    doc5 = {
        "schema_version": 1, "retention_days": 400, "updated_epoch": p_eval,
        "buckets": {
            "claude_5h": {
                "id": "claude_5h", "label": "Partner 5h", "pool": "claude", "window": "5h", "window_seconds": 18000,
                "last_obs": {"ts": p_eval, "remaining_pct": 50.0, "reset_epoch": p_rst, "elapsed_pct": 80.0, "standby": False},
                "active_cycle": {
                    "cycle_id": "p5_idle", "started_ts": p0, "reset_epoch": p_rst, "opened_by_early_refill": False,
                    "points": [{"ts": quota_history._iso_utc(p_early), "epoch": p_early, "elapsed_hours": 3.5, "elapsed_pct": 70.0, "remaining_pct": 50.0, "used_pct": 50.0}],
                },
                "closed_cycles": [],
            },
        },
    }
    (bg5 / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(doc5), encoding="utf-8")
    slot_11 = datetime.fromtimestamp(p0 + 3600 + 60, tz=DISPLAY_TZ).strftime("%Y-%m-%dT%H")
    (bg5 / "nexus_stats_cache.json").write_text(
        json.dumps({"conversations": {"c1": {"slot_1h_models": {slot_11: {"claude_sonnet_5_5": 25}}}}}),
        encoding="utf-8",
    )
    b5 = quota_history.build_pacer_response(bg5, now_ts=p_eval)["buckets"]["claude_5h"]
    assert b5["backfilled"] is True
    assert [(p["elapsed_hours"], p["remaining_pct"]) for p in b5["active_curve"]] == [
        (0.0, 100.0),
        (1.0, 100.0),
        (2.0, 50.0),
        (3.5, 50.0),
    ]


def test_v530_wave4_corner_preserving_downsampling() -> None:
    """Verify _downsample_points preserves flat-to-drop and drop-to-flat corners alongside endpoints."""
    pts: list[dict[str, float]] = []
    for i in range(400):
        rem = 100.0 if i < 150 else (75.0 if i < 301 else 50.0)
        pts.append({"ts": 1_800_000_000.0 + i * 60.0, "elapsed_hours": round(i / 60.0, 4), "elapsed_pct": round((i / 399.0) * 100.0, 2), "remaining_pct": rem})

    for cap in (quota_history.MAX_ACTIVE_POINTS, quota_history.MAX_CLOSED_CYCLE_POINTS):
        out = quota_history._downsample_points(pts, cap)
        assert 6 <= len(out) <= cap
        assert out[0] is pts[0] and out[-1] is pts[-1]
        kept_ts = {p["ts"] for p in out}
        for corner_idx in (149, 150, 300, 301):
            assert pts[corner_idx]["ts"] in kept_ts, f"Corner index {corner_idx} dropped at cap={cap}"

    # When corners exceed cap - 2, length stays bounded at cap and retains endpoints + largest drops
    stair = [{"ts": float(i), "remaining_pct": float(100 - (i // 2))} for i in range(60)]
    capped = quota_history._downsample_points(stair, 12)
    assert len(capped) == 12
    assert capped[0] is stair[0] and capped[-1] is stair[-1]


def test_v530_wave4_metered_api_spend_plateaus(tmp_path: Path) -> None:
    """Verify Metered API 5h and 7d spend series and JS activePts hold flat pre-spend plateaus."""
    start = 1_800_000_000.0
    for secs, lim_micros in ((18000, 5_000_000), (604800, 20_000_000)):
        e1 = start + secs * 0.40
        e2 = start + secs * 0.75
        now = start + secs * 0.90
        ledger = {
            "entries": [
                {"ts": e1, "micros": int(lim_micros * 0.20)},
                {"ts": e2, "micros": int(lim_micros * 0.30)},
            ],
            "holds": [{"id": "h1", "micros": int(lim_micros * 0.05)}],
        }
        s = gemini_budget._spend_series(ledger, now, secs, lim_micros, window_start=start)
        lim_usd = round(lim_micros / 1_000_000, 4)
        assert s == [
            {"elapsed_pct": 0.0, "remaining_usd": lim_usd},
            {"elapsed_pct": 40.0, "remaining_usd": lim_usd},
            {"elapsed_pct": 40.0, "remaining_usd": round(lim_usd * 0.80, 4)},
            {"elapsed_pct": 75.0, "remaining_usd": round(lim_usd * 0.80, 4)},
            {"elapsed_pct": 75.0, "remaining_usd": round(lim_usd * 0.50, 4)},
            {"elapsed_pct": 90.0, "remaining_usd": round(lim_usd * 0.50, 4)},
            {"elapsed_pct": 90.0, "remaining_usd": round(lim_usd * 0.45, 4)},
        ]

    # Two settled calls rounding to identical elapsed_pct keep one pre-spend corner and combined post-spend drop
    same_x_ledger = {
        "entries": [
            {"ts": start + 18000 * 0.40, "micros": 1_000_000},
            {"ts": start + 18000 * 0.40 + 0.5, "micros": 500_000},
        ],
        "holds": [],
    }
    s_same = gemini_budget._spend_series(same_x_ledger, start + 18000 * 0.80, 18000, 5_000_000, window_start=start)
    assert s_same == [
        {"elapsed_pct": 0.0, "remaining_usd": 5.0},
        {"elapsed_pct": 40.0, "remaining_usd": 5.0},
        {"elapsed_pct": 40.0, "remaining_usd": 3.5},
        {"elapsed_pct": 80.0, "remaining_usd": 3.5},
    ]

    # JS buildApiActivePts / computeApiPacerModel preserves flat plateaus for both 5h and 7d
    body = """
const fut = new Date(Date.now() + 3600e3).toISOString();
const b = {
  gemini_api_budget: {
    configured: true, state: "OK",
    windows: {
      "5h": { limit_usd: 5, spent_usd: 1.5, headroom_usd: 3.5, elapsed_pct: 80, clock_mode: "synced_google", reset_time: fut, series: [{ elapsed_pct: 0, remaining_usd: 5 }, { elapsed_pct: 40, remaining_usd: 5 }, { elapsed_pct: 40, remaining_usd: 3.5 }, { elapsed_pct: 80, remaining_usd: 3.5 }] },
      "7d": { limit_usd: 20, spent_usd: 4, headroom_usd: 16, elapsed_pct: 60, clock_mode: "synced_google", reset_time: fut, series: [{ elapsed_pct: 0, remaining_usd: 20 }, { elapsed_pct: 30, remaining_usd: 16 }] },
    },
  },
};
console.log(JSON.stringify({ m5: V9.PacerMath.computeApiPacerModel("5h", b), m7: V9.PacerMath.computeApiPacerModel("7d", b) }));
"""
    js_out = _run_node(tmp_path, "wave4_api_plateaus.cjs", ["v9_state.js", "v9_pacer_math.js"], body)
    assert js_out["m5"]["activePts"] == [[0, 100], [40, 100], [40, 70], [80, 70]]
    assert js_out["m7"]["activePts"] == [[0, 100], [30, 100], [30, 80], [60, 80]]
