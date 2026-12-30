#!/usr/bin/env python3
"""tests/test_v494_pacer_and_budget.py — AGY-Nexus v4.9.4 Pacer, 400d History & Two-Window API Budget Suite."""
from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, V9_DIR, WEB_DIR = REPO_ROOT / "src", REPO_ROOT / "web" / "v9", REPO_ROOT / "web"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (  # noqa: E402
    budget_web_api, config as cfg, gemini_budget, ls_quota_probe,
    praxis_guards, quota_history, quota_pacer_period, stats as stats_mod,
    stats_budget_views, stats_swr, web_boot,
)
from agy_nexus.telemetry_scanner import DISPLAY_TZ  # noqa: E402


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
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, WeakSet, WeakMap, Promise,
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
  getComputedStyle: () => ({{ getPropertyValue: (n) => cssVars[n] || "" }}),
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}} }}, innerWidth: 1280, innerHeight: 900,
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


def _iso_utc(ep: float) -> str:
    return datetime.fromtimestamp(ep, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def test_v494_quota_history_migration_and_400d_retention(tmp_path: Path) -> None:
    """Verify legacy 35d->400d migration, 0600 file mode, and 400-day retention pruning."""
    assert quota_history.RETENTION_DAYS == 400
    assert quota_history.QUOTA_HISTORY_FILENAME == "quota_history_400d.json"
    assert quota_history.LEGACY_QUOTA_HISTORY_FILENAME == "quota_history_35d.json"

    now_ep = datetime(2026, 12, 3, 15, 0, 0, tzinfo=timezone.utc).timestamp()
    kept_close, stale_close = now_ep - 100 * 86400, now_ep - 410 * 86400
    legacy_doc = {
        "schema_version": 1, "retention_days": 35,
        "buckets": {"google_weekly": {"closed_cycles": [
            {"cycle_id": "too_old", "started_ts": stale_close - 86400, "close_ts": stale_close, "active_pace_pct_per_day": 8.0, "points": [{"elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0}, {"elapsed_hours": 24.0, "elapsed_pct": 14.3, "remaining_pct": 92.0}]},
            {"cycle_id": "kept_100d", "started_ts": kept_close - 86400, "close_ts": kept_close, "active_pace_pct_per_day": 14.5, "points": [{"elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0}, {"elapsed_hours": 24.0, "elapsed_pct": 14.3, "remaining_pct": 85.5}]},
        ]}},
    }
    (tmp_path / quota_history.LEGACY_QUOTA_HISTORY_FILENAME).write_text(json.dumps(legacy_doc), encoding="utf-8")
    loaded = quota_history.load_quota_history(tmp_path, now_ts=now_ep)
    assert [c["cycle_id"] for c in loaded["buckets"]["google_weekly"]["closed_cycles"]] == ["kept_100d"]

    snap = {"ls_alive": True, "pools": {"google": {
        "bucket_5h": {"remaining_pct": 80.0, "reset_time": _iso_utc(now_ep + 10800), "has_active_reset": True},
        "bucket_weekly": {"remaining_pct": 90.0, "reset_time": _iso_utc(now_ep + 86400), "has_active_reset": True},
    }}}
    res = quota_history.record_quota_history_snapshot(snap, tmp_path, now_ts=now_ep)
    hist_400 = tmp_path / quota_history.QUOTA_HISTORY_FILENAME
    assert res["recorded"] is True and res["retention_days"] == 400 and hist_400.is_file()
    assert stat.S_IMODE(hist_400.stat().st_mode) == 0o600
    migrated = json.loads(hist_400.read_text(encoding="utf-8"))
    assert [c["cycle_id"] for c in migrated["buckets"]["google_weekly"]["closed_cycles"]] == ["kept_100d"]


def test_v494_period_scoping_and_400d_bridging(tmp_path: Path) -> None:
    """Verify MTD/QTD/YTD/52w/offset=-1 cycle filtering, zero synthetic bridging, and idle-window skipping."""
    eval_ts = datetime(2026, 12, 3, 15, 0, 0, tzinfo=DISPLAY_TZ).timestamp()

    def _cyc(cid: str, dt: datetime, pace: float, end_rem: float) -> dict[str, Any]:
        s_ts, c_ts = dt.timestamp(), (dt + timedelta(hours=5)).timestamp()
        return {
            "cycle_id": cid, "started_ts": s_ts, "started_at": _iso_utc(s_ts),
            "close_ts": c_ts, "closed_at": _iso_utc(c_ts), "closed_reason": "natural_reset",
            "early_refill": False, "closed_elapsed_hours": 5.0, "closed_elapsed_pct": 100.0, "active_pace_pct_per_day": pace,
            "points": [{"ts": s_ts, "elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0}, {"ts": c_ts, "elapsed_hours": 5.0, "elapsed_pct": 100.0, "remaining_pct": end_rem}],
        }

    hist = quota_history._empty_history_doc()
    hist["buckets"]["google_5h"]["closed_cycles"] = [
        _cyc("aug_cyc", datetime(2026, 8, 10, 10, 0, tzinfo=DISPLAY_TZ), 60.0, 87.5),
        _cyc("nov_cyc", datetime(2026, 11, 15, 10, 0, tzinfo=DISPLAY_TZ), 180.0, 62.5),
        _cyc("dec_cyc", datetime(2026, 12, 1, 10, 0, tzinfo=DISPLAY_TZ), 120.0, 75.0),
        _cyc("dec_zero", datetime(2026, 12, 2, 10, 0, tzinfo=DISPLAY_TZ), 0.0, 100.0),
    ]
    (tmp_path / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(hist), encoding="utf-8")

    mtd = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts, timeframe="month", horizon_mode="to_date")
    qtd = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts, timeframe="quarter", horizon_mode="to_date")
    ytd = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts, timeframe="year", horizon_mode="to_date")
    w52 = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts, timeframe="year", horizon_mode="rolling")
    prev_m = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts, timeframe="month", horizon_mode="to_date", offset=-1)
    idle_m = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts, timeframe="month", horizon_mode="to_date", offset=-2)

    assert [c["cycle_id"] for c in mtd["buckets"]["google_5h"]["closed_cycles"]] == ["dec_cyc", "dec_zero"]
    assert [c["cycle_id"] for c in qtd["buckets"]["google_5h"]["closed_cycles"]] == ["nov_cyc", "dec_cyc", "dec_zero"]
    assert [c["cycle_id"] for c in prev_m["buckets"]["google_5h"]["closed_cycles"]] == ["nov_cyc"]
    assert not hasattr(quota_pacer_period, "_CONSERVATIVE_PCT_PER_STEP")
    assert not hasattr(quota_pacer_period, "_bridge_prehistory_paces")
    assert mtd["buckets"]["google_5h"]["active_cycle_count"] == 1
    assert mtd["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] == 120.0
    assert qtd["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] == 150.0
    assert ytd["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] == 120.0
    assert w52["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] == 120.0
    assert prev_m["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] == 180.0
    assert ytd["buckets"]["google_5h"]["bridged_cycles_count"] == 0
    assert w52["buckets"]["google_5h"]["bridged_cycles_count"] == 0
    assert {x["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] for x in (mtd, qtd, ytd, w52, prev_m)} == {120.0, 150.0, 180.0}
    assert idle_m["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] is None
    assert idle_m["buckets"]["google_5h"]["bridged_cycles_count"] == 0


def test_v494_midcycle_backfill_and_trailing_pace(tmp_path: Path) -> None:
    """Verify mid-cycle 9.8% probe prepends [0, 100] and distinguishes flat vs dropping trailing pace."""
    eval_ts = datetime(2026, 12, 3, 18, 0, 0, tzinfo=timezone.utc).timestamp()
    reset_ts, t1 = eval_ts + 3600.0, eval_ts - 7200.0
    snap_1 = {"ls_alive": True, "pools": {
        "google": {"bucket_5h": {"remaining_pct": 9.8, "reset_time": _iso_utc(reset_ts), "has_active_reset": True}},
        "claude": {"bucket_5h": {"remaining_pct": 29.8, "reset_time": _iso_utc(reset_ts), "has_active_reset": True}},
    }}
    quota_history.record_quota_history_snapshot(snap_1, tmp_path, now_ts=t1)
    one_probe = quota_history.build_pacer_response(tmp_path, now_ts=t1)["buckets"]["google_5h"]
    assert one_probe["backfilled"] is True and one_probe["cold_start"] is False
    assert one_probe["active_curve"][0]["elapsed_pct"] == 0.0 and one_probe["active_curve"][0]["remaining_pct"] == 100.0
    assert one_probe["active_pace_pct_per_day"] > 0.0

    snap_2 = {"ls_alive": True, "pools": {
        "google": {"bucket_5h": {"remaining_pct": 9.8, "reset_time": _iso_utc(reset_ts), "has_active_reset": True}},
        "claude": {"bucket_5h": {"remaining_pct": 9.8, "reset_time": _iso_utc(reset_ts), "has_active_reset": True}},
    }}
    quota_history.record_quota_history_snapshot(snap_2, tmp_path, now_ts=eval_ts)
    two_probe = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts)
    assert two_probe["buckets"]["google_5h"]["active_pace_pct_per_day"] > 0.0
    assert two_probe["buckets"]["google_5h"]["trailing_pace_pct_per_day"] == 0.0
    assert two_probe["buckets"]["claude_5h"]["trailing_pace_pct_per_day"] > 0.0


def test_v494_two_window_budget_retention_and_28d_compat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify two-window (5h/7d) defaults, 400-day ledger retention, and graceful 28d ignore."""
    monkeypatch.setattr(cfg, "AGY_BG_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert gemini_budget.WINDOWS == {"5h": 18000, "7d": 604800}
    assert gemini_budget.DEFAULT_LIMITS_MICROS == {"5h": 5_000_000, "7d": 20_000_000}
    assert gemini_budget.HISTORY_RETENTION_DAYS == 400

    now_ep = datetime(2026, 12, 3, 15, 0, 0, tzinfo=timezone.utc).timestamp()
    disk_ledger = {
        "version": 1, "limits_micros": {"5h": 6_000_000, "7d": 22_000_000, "28d": 70_000_000},
        "entries": [{"ts": now_ep - 402 * 86400, "micros": 100_000}, {"ts": now_ep - 399 * 86400, "micros": 250_000}],
        "holds": [],
    }
    (tmp_path / gemini_budget.LEDGER_NAME).write_text(json.dumps(disk_ledger), encoding="utf-8")
    read_back = gemini_budget.get_ledger_entries_and_limits(bg_dir=tmp_path, now_ts=now_ep)
    assert set(read_back["limits_micros"]) == {"5h", "7d"}
    assert len(read_back["entries"]) == 1 and read_back["entries"][0]["micros"] == 250_000

    updated = gemini_budget.set_limits({"5h": 8, "7d": 25, "28d": 70}, bg_dir=tmp_path)
    assert set(updated["windows"]) == {"5h", "7d"}
    assert updated["windows"]["5h"]["limit_usd"] == 8.0 and updated["windows"]["7d"]["limit_usd"] == 25.0
    with pytest.raises(ValueError, match="No limits supplied"):
        gemini_budget.set_limits({"28d": 70}, bg_dir=tmp_path)
    with pytest.raises(ValueError, match="Unknown budget window"):
        gemini_budget.set_limits({"5h": 8, "30d": 10}, bg_dir=tmp_path)


def test_v494_synced_google_clock_and_web_apis(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Google Pool clock sync, Standby/offline fallback, budget_web_api, pacer query params, and receipt."""
    monkeypatch.setattr(cfg, "AGY_BG_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "good")
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.delenv("AGY_TRUSTED_PROXIES", raising=False)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)

    now_ep = datetime(2026, 12, 3, 15, 0, 0, tzinfo=timezone.utc).timestamp()
    rt5, rt7 = now_ep + 10800.0, now_ep + 5 * 86400.0
    ledger = {
        "version": 1, "limits_micros": dict(gemini_budget.DEFAULT_LIMITS_MICROS),
        "entries": [{"ts": now_ep - 3 * 3600, "micros": 1_500_000}, {"ts": now_ep - 1800, "micros": 1_250_000}],
        "holds": [],
    }
    (tmp_path / gemini_budget.LEDGER_NAME).write_text(json.dumps(ledger), encoding="utf-8")
    live_qi = {"is_fresh": True, "pools": {"google": {
        "bucket_5h": {"has_active_reset": True, "standby": False, "reset_epoch": rt5, "reset_time": _iso_utc(rt5)},
        "bucket_weekly": {"has_active_reset": True, "standby": False, "reset_epoch": rt7, "reset_time": _iso_utc(rt7)},
    }}}
    synced = gemini_budget.get_budget_status(now_ts=now_ep, quota_info=live_qi, bg_dir=tmp_path)
    w5, w7 = synced["windows"]["5h"], synced["windows"]["7d"]
    assert w5["clock_mode"] == "synced_google" and w5["elapsed_pct"] == pytest.approx(40.0, abs=0.01)
    assert w5["reset_time"] == _iso_utc(rt5) and w5["spent_usd"] == 1.25
    assert w7["clock_mode"] == "synced_google" and w7["elapsed_pct"] == pytest.approx(28.57, abs=0.02)
    assert w7["reset_time"] == _iso_utc(rt7) and w7["spent_usd"] == 2.75

    standby_qi = {"is_fresh": True, "pools": {"google": {"bucket_5h": {"has_active_reset": False, "standby": True}, "bucket_weekly": {"has_active_reset": False, "standby": True}}}}
    for fb in (
        gemini_budget.get_budget_status(now_ts=now_ep, quota_info=standby_qi, bg_dir=tmp_path),
        gemini_budget.get_budget_status(now_ts=now_ep, quota_info={"is_fresh": False, "pools": live_qi["pools"]}, bg_dir=tmp_path),
    ):
        assert fb["windows"]["5h"]["clock_mode"] == "rolling_fallback" and fb["windows"]["5h"]["elapsed_pct"] == 100.0 and fb["windows"]["5h"]["reset_time"] is None

    sent: list[dict[str, Any]] = []

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    async def call_budget(body_obj: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        sent.clear()
        raw = json.dumps(body_obj).encode()
        async def recv() -> dict[str, Any]: return {"type": "http.request", "body": raw, "more_body": False}
        await budget_web_api.handle_budget_api_request([(b"x-nexus-passphrase", b"good")], "POST", recv, send, scope={"type": "http", "method": "POST", "client": ("127.0.0.1", 50001)})
        return sent[0]["status"], json.loads(sent[1]["body"])

    monkeypatch.setattr(budget_web_api, "_safe_quota_snapshot", lambda: live_qi)
    st_ok, pay_ok = asyncio.run(call_budget({"limits_usd": {"5h": 9, "7d": 30, "28d": 99}}))
    assert st_ok == 200 and set(pay_ok["windows"]) == {"5h", "7d"} and pay_ok["windows"]["5h"]["limit_usd"] == 9.0
    assert asyncio.run(call_budget({"limits_usd": {"28d": 99}}))[0] == 400

    monkeypatch.setattr(web_boot, "probe_or_read_quota_snapshot", lambda *_a, **_kw: None)
    sent.clear()
    asyncio.run(web_boot.handle_quota_pacer_request([], tmp_path, send, raw_qs="timeframe=year&horizon_mode=to_date&offset=-1&anchor_date=2026-12-01"))
    pacer_res = json.loads(sent[1]["body"])
    assert pacer_res["period"]["timeframe"] == "year" and pacer_res["period"]["horizon_mode"] == "to_date"
    assert pacer_res["period"]["offset"] == -1 and pacer_res["period"]["anchor_date"] == "2026-12-01"
    assert "Gemini API Budget:" in praxis_guards.build_wave_complete_receipt({"handoff_id": "H-494", "wave_label": "Wave 4A"})["summary"]


def test_v494_stdlib_isolation_without_fastmcp(tmp_path: Path) -> None:
    """Verify ls_quota_probe, quota_history, and quota_pacer_period import and run stdlib-only without fastmcp."""
    sys_py = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
    iso_bg = tmp_path / "iso_bg"
    iso_bg.mkdir()
    script_path = tmp_path / "iso_probe.py"
    script_path.write_text("\n".join([
        "import sys",
        "from pathlib import Path",
        "class _BlockFastMcp:",
        "    def find_spec(self, name, path=None, target=None):",
        "        if name == 'fastmcp' or name.startswith('fastmcp.'):",
        "            raise ImportError('fastmcp blocked')",
        "sys.meta_path.insert(0, _BlockFastMcp())",
        "from agy_nexus import ls_quota_probe, quota_history, quota_pacer_period",
        f"bg = Path({json.dumps(str(iso_bg))})",
        "snap = ls_quota_probe.write_quota_snapshot(bg, {'schema_version': 1, 'ls_alive': True, 'pools': {'google': {'bucket_5h': {'remaining_pct': 88.0}}}, 'client_model_configs': []})",
        "rec = quota_history.record_quota_history_snapshot(snap, bg, now_ts=1796310000.0)",
        "loaded = quota_history.load_quota_history(bg, now_ts=1796310000.0)",
        "bins = quota_history.build_quota_bins_response(bg, snapshot=snap, now_ts=1796310000.0)",
        "bounds = quota_pacer_period.resolve_pacer_bounds(1796310000.0, start_d='2026-12-01', end_d='2026-12-03')",
        "assert snap['ls_alive'] is True and rec['recorded'] is True and loaded['retention_days'] == 400 and bins['retention_days'] == 400 and bounds['timeframe'] == 'custom'",
        "assert 'fastmcp' not in sys.modules",
    ]) + "\n", encoding="utf-8")
    proc = subprocess.run([sys_py, str(script_path)], env={"PYTHONPATH": str(SRC_DIR), "PATH": os.environ.get("PATH", "")}, capture_output=True, text=True, check=False, timeout=15)
    assert proc.returncode == 0, f"Stdlib isolation failed:\n{proc.stderr}"


def test_v494_frontend_pacer_math_and_sync(tmp_path: Path) -> None:
    """Verify JS PacerMath (X-intercept, 35-37h continuity, 0-trail dampener, <20% red, exhaust cap, API sync, Demo)."""
    body = """
const PM = V9.PacerMath, BD = V9.Burndown, LQ = V9.LiveQuota, DQ = V9.DemoQuota;
const avgPts = PM.buildAvgCurvePts(960, 5);
const zeroSkipMod = PM.computeIdePacerModel("5h", "google", { buckets: { google_5h: {
  id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, cold_start: false,
  elapsed_pct: 40, remaining_pct: 60, active_curve: [[0, 100], [40, 60]],
  closed_cycles: [{ active_pace_pct_per_day: 0 }, { active_pace_pct_per_day: 240 }],
}}}, {});
const exp35 = PM.projectCurveTail([[0, 100], [10, 96], [(35/168)*100, 90]], 8, 168, { trailingPacePctPerDay: 10 }).expPct;
const exp36 = PM.projectCurveTail([[0, 100], [10, 96], [(36/168)*100, 89.5]], 8, 168, { trailingPacePctPerDay: 10 }).expPct;
const exp37 = PM.projectCurveTail([[0, 100], [10, 96], [(37/168)*100, 89]], 8, 168, { trailingPacePctPerDay: 10 }).expPct;
const idleProj = PM.projectCurveTail([[0, 100], [50, 9.8], [80, 9.8]], 120, 5, { trailingPacePctPerDay: 0 });
const idleSplit = PM.splitProjPointsAt20(idleProj.projPts);
const descSplit = PM.splitProjPointsAt20([[60, 35], [100, 5]]);
const optDanger = BD.buildPacerChartOption("5h", { buckets: { google_5h: {
  id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", elapsed_pct: 60, remaining_pct: 35,
  active_curve: [[0, 100], [60, 35]], period_avg_pace_pct_per_day: 360, trailing_pace_pct_per_day: 360,
}}}, {});
const exBundle = { quota_and_pools: { pools: { google: { bucket_5h: { remaining_pct: 20, elapsed_pct: 50, has_active_reset: true }, burn_5h: { steps: 800, tokens: 80000, cost_usd: 4.0 } } } } };
const exPacer = { buckets: { google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, cold_start: false, elapsed_pct: 50, remaining_pct: 20, active_curve: [[0, 100], [50, 20]], period_avg_pace_pct_per_day: 384, trailing_pace_pct_per_day: 384 } } };
const projSteps = PM.computeWindowProjection("5h", exPacer, exBundle, "steps", "google");
const projTokens = PM.computeWindowProjection("5h", exPacer, exBundle, "tokens", "google");
const projCost = PM.computeWindowProjection("5h", exPacer, exBundle, "cost", "google");
const futureIso = new Date(Date.now() + 2 * 3600 * 1000 + 30000).toISOString();
const syncPacer = {
  generated_at: "2026-12-03T15:00:00Z",
  buckets: { google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", elapsed_pct: 42.5, remaining_pct: 80, reset_time: futureIso, active_curve: [[0, 100], [42.5, 80]], period_avg_pace_pct_per_day: 120, trailing_pace_pct_per_day: 96 } },
  api: { "5h": { window: "5h", limit_usd: 5, spent_usd: 0, headroom_usd: 5, elapsed_pct: 42.5, reset_time: futureIso, clock_mode: "synced_google", period_avg_pace_pct_per_day: 24, trailing_pace_pct_per_day: 12, series: [{ elapsed_pct: 0, remaining_usd: 5 }, { elapsed_pct: 42.5, remaining_usd: 5 }] } },
};
const syncBundle = {
  gemini_api_budget: { configured: true, state: "OK", windows: { "5h": syncPacer.api["5h"], "7d": { limit_usd: 20, spent_usd: 0, headroom_usd: 20, elapsed_pct: 100, clock_mode: "rolling_fallback", series: [{ elapsed_pct: 0, remaining_usd: 20 }, { elapsed_pct: 100, remaining_usd: 20 }] } } },
  quota_and_pools: { live_quota: { state: "LIVE", ls_alive: true, is_fresh: true }, pools: { google: { bucket_5h: { remaining_pct: 80, elapsed_pct: 42.5, reset_time: futureIso, has_active_reset: true } } }, pacer_summary: { generated_at: syncPacer.generated_at } },
};
const apiMod = PM.computeApiPacerModel("5h", syncPacer, syncBundle);
const apiResetTxt = LQ.formatPacerResetText(apiMod);
const card = mkEl("v9LiveQuotaCard");
V9.state.demoMode = false; V9.state.pacerData = syncPacer;
LQ.render(syncBundle);
const cardHtml = card.innerHTML;
V9.state.demoMode = true;
V9.state.timeframe = "month"; const dMonth = DQ.buildDemoPacerPayload({});
V9.state.timeframe = "year"; const dYear = DQ.buildDemoPacerPayload({});
const sbPacer = { buckets: { google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "STANDBY", standby: true }, claude_5h: { id: "claude_5h", pool: "claude", window: "5h", cycle_state: "STANDBY", standby: true } }, api: { "5h": { limit_usd: 5, spent_usd: 0, headroom_usd: 5, elapsed_pct: 100, clock_mode: "rolling_fallback", reset_time: null } } };
const sbProj = PM.computeWindowProjection("5h", sbPacer, { gemini_api_budget: { configured: true, state: "OK", windows: { "5h": sbPacer.api["5h"] } }, quota_and_pools: { pools: { google: {}, claude: {} } } }, "cost", "all");
console.log(JSON.stringify({
  avgPts, zeroAvgPts: zeroSkipMod.avgPts, exp35, exp36, exp37, idleProj, idleBelow: idleSplit.belowPts, descSplit,
  dangerIds: optDanger.series.map((s) => s.id), sbProj: { isStandby: sbProj.isStandby, curRem: sbProj.curRem, resetTime: sbProj.resetTime },
  projSteps: projSteps.projectedMetricValue, projTokens: projTokens.projectedMetricValue, projCost: projCost.projectedMetricValue,
  exhaustX: projSteps.pools.google.exhaustX, apiMod, apiResetTxt, cardHtml,
  demoMonthPace: dMonth.buckets.google_weekly.period_avg_pace_pct_per_day, demoYearPace: dYear.buckets.google_weekly.period_avg_pace_pct_per_day,
  demoApiMonth: dMonth.api["7d"].period_avg_pace_pct_per_day, demoApiYear: dYear.api["7d"].period_avg_pace_pct_per_day,
}));
"""
    res = _run_node(tmp_path, "pacer_v494.js", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js", "v9_demo_quota.js"], body)
    assert res["avgPts"] == [[0, 100], [50, 0]] and res["zeroAvgPts"] == [[0, 100], [100, 50]]
    assert 20.0 < res["exp37"] < res["exp36"] < res["exp35"] < 60.0
    assert abs(res["exp36"] - res["exp35"]) < 3.0 and abs(res["exp37"] - res["exp36"]) < 3.0
    assert res["idleProj"]["expPct"] == 9.8 and res["idleProj"]["projPts"] == [[80, 9.8], [100, 9.8]] and res["idleBelow"] == []
    assert res["descSplit"]["abovePts"] == [[60, 35], [80, 20]] and res["descSplit"]["belowPts"] == [[80, 20], [100, 5]]
    assert "google_5h_proj_danger" in res["dangerIds"] and res["exhaustX"] is not None and res["exhaustX"] < 100
    assert res["projSteps"] == 800 and res["projTokens"] == 80000 and res["projCost"] == 4.0
    assert res["apiMod"]["clockMode"] == "synced_google" and res["apiMod"]["activePts"][-1][0] == 42.5
    assert len(res["apiMod"]["avgPts"]) >= 2 and len(res["apiMod"]["projPts"]) >= 2
    assert "v9-lq-head" in res["cardHtml"] and "v9-pacer-svg" in res["cardHtml"]
    assert "5-Hour Pacer" in res["cardHtml"] and "7-Day Pacer" in res["cardHtml"]
    for removed_tok in ("v9-pacer-track", "v9-pacer-bars", "v9-pacer-exp-chip", "4w API:"):
        assert removed_tok not in res["cardHtml"]
    assert res["apiMod"]["headroomUsd"] == 5 and res["apiMod"]["limitUsd"] == 5
    assert re.search(r"^(?:2h \d+m|1h 5\dm)$", res["apiResetTxt"])
    assert res["demoMonthPace"] > res["demoYearPace"] and res["demoApiMonth"] > res["demoApiYear"]
    assert res["sbProj"] == {"isStandby": True, "curRem": 100, "resetTime": None}


def test_v494_clutter_removal_and_module_line_budgets() -> None:
    """Assert removed YTD trim / 28d controls are absent from sources and modified modules obey line caps."""
    banned = ("#v9YtdTrimBtn", "v9YtdTrimBtn", "applyYtdTrim", ".v9-ytd-trim-btn", "v9Limit28dInput", "v9SettingsLimit28d")
    source_files = [p for p in WEB_DIR.rglob("*") if p.is_file() and p.suffix in {".html", ".css", ".js"} and "dist" not in p.parts and "vendor" not in p.parts]
    assert source_files
    for fp in source_files:
        txt = fp.read_text(encoding="utf-8")
        for tok in banned:
            assert tok not in txt, f"Banned token {tok!r} still present in {fp.relative_to(REPO_ROOT)}"
    py_caps = {
        "src/agy_nexus/quota_history.py": 500, "src/agy_nexus/quota_pacer_period.py": 500, "src/agy_nexus/gemini_budget.py": 500,
        "src/agy_nexus/budget_web_api.py": 500, "src/agy_nexus/praxis_guards.py": 500, "src/agy_nexus/stats_budget_views.py": 500,
        "src/agy_nexus/ls_quota_probe.py": 500, "src/agy_nexus/web_boot.py": 500, "src/agy_nexus/web_routes.py": 500, "src/agy_nexus/stats.py": 450,
    }
    js_caps = {
        "web/v9/v9_pacer_math.js": 500, "web/v9/v9_quota_cards.js": 500, "web/v9/v9_burndown.js": 500, "web/v9/v9_live_quota.js": 500,
        "web/v9/v9_demo_quota.js": 500, "web/v9/v9_state.js": 500, "web/v9/v9_budget_limits.js": 500, "web/v9/v9_settings.js": 500,
    }
    for rel, cap in {**py_caps, **js_caps}.items():
        assert len((REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()) <= cap, f"{rel} exceeded {cap} lines"
    for rel in py_caps:
        tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno is not None:
                assert (node.end_lineno - node.lineno + 1) <= 100, f"{rel}:{node.name} exceeds 100 lines"


def test_v494_wave5a_frontend_merge_and_budget_sync(tmp_path: Path) -> None:
    """Verify mergeApiWindow pace scaling + clock precedence (via computeApiPacerModel) and v9-budget-changed sync."""
    body = """
(async () => {
  const PM = V9.PacerMath, LQ = V9.LiveQuota, pacer10 = { api: { "5h": { limit_usd: 10, period_avg_pace_pct_per_day: 480, trailing_pace_pct_per_day: 240, elapsed_pct: 90, clock_mode: "synced_google", reset_time: "2026-12-03T16:00:00Z" } } };
  const scaled = PM.computeApiPacerModel("5h", pacer10, { gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 20, spent_usd: 2, headroom_usd: 18, elapsed_pct: 25, clock_mode: "synced_google", reset_time: "2026-12-03T18:00:00Z", series: [{ elapsed_pct: 0, remaining_usd: 20 }, { elapsed_pct: 25, remaining_usd: 18 }] } } } });
  const unscaled = PM.computeApiPacerModel("5h", pacer10, { gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 10, spent_usd: 1, headroom_usd: 9, elapsed_pct: 25, clock_mode: "synced_google", reset_time: "2026-12-03T18:00:00Z", series: [{ elapsed_pct: 0, remaining_usd: 10 }, { elapsed_pct: 25, remaining_usd: 9 }] } } } });
  const rolledOver = PM.computeApiPacerModel("5h", { api: { "5h": { limit_usd: 20, elapsed_pct: 98, clock_mode: "rolling_fallback", reset_time: "2026-12-03T16:00:00Z" } } },
    { gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 20, spent_usd: 0, headroom_usd: 20, elapsed_pct: 100, clock_mode: "rolling_fallback", reset_time: null } } } });
  const fallbackClock = PM.computeApiPacerModel("5h", { api: { "5h": { limit_usd: 20, elapsed_pct: 61.5, clock_mode: "synced_google", reset_time: "2026-12-03T17:00:00Z" } } },
    { gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 20, spent_usd: 0, headroom_usd: 20, elapsed_pct: null } } } });
  const winEv = {}, fetches = [], budgetEvts = []; let warmClears = 0;
  ctx.addEventListener = (t, fn) => { (winEv[t] = winEv[t] || []).push(fn); };
  ctx.dispatchEvent = (ev) => { (winEv[ev.type] || []).forEach((fn) => fn(ev)); };
  ctx.addEventListener("v9-budget-changed", (ev) => { budgetEvts.push({ detail: ev.detail, pacerNull: V9.state.pacerData === null, warmClears }); });
  V9.AuthBoot = ctx.V9AuthBoot = { clearWarmStats: () => { warmClears += 1; } };
  V9.apiFetch = async (url, opts) => {
    fetches.push({ url, method: opts?.method || "GET" });
    return url.includes("/web/api/quota/pacer") ? { ok: true, generated_at: "2026-12-03T15:05:00Z", buckets: {}, api: { "5h": { limit_usd: 12 } } }
      : { ok: true, windows: { "5h": { limit_usd: 11, headroom_usd: 11 }, "7d": { limit_usd: 33, headroom_usd: 33 } } };
  };
  mkEl("v9LiveQuotaCard"); V9.state.demoMode = false; V9.state.sessionUnlocked = true;
  V9.state.bundle = { gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 5, headroom_usd: 5 }, "7d": { limit_usd: 20, headroom_usd: 20 } } }, quota_and_pools: { live_quota: { state: "LIVE", ls_alive: true, is_fresh: true }, pools: { google: {} }, pacer_summary: { generated_at: "2026-12-03T15:00:00Z" } } };
  LQ.render(V9.state.bundle); await new Promise((r) => setTimeout(r, 0));
  fetches.length = 0; warmClears = 0; budgetEvts.length = 0; V9.state.pacerData = { stale: true, buckets: {} };
  ctx.dispatchEvent(new ctx.CustomEvent("v9-budget-changed", { detail: { src: "manual" } }));
  const afterEvtPacerNull = V9.state.pacerData === null, afterEvtWarm = warmClears;
  await new Promise((r) => setTimeout(r, 0)); const afterEvtFetches = fetches.map((f) => f.url);
  mkEl("v9SettingsDialog"); const sForm = mkEl("v9SettingsBudgetForm", "form");
  mkEl("v9SettingsLimit5h", "input").value = "11"; mkEl("v9SettingsLimit7d", "input").value = "33";
  V9.Settings.bindEvents(); fetches.length = 0; warmClears = 0; budgetEvts.length = 0; V9.state.pacerData = { stale: "settings", buckets: {} };
  sForm.dispatchEvent({ type: "submit", preventDefault() {} }); await new Promise((r) => setTimeout(r, 0));
  const settingsEvt = budgetEvts[0] || null;
  mkEl("v9Limit5hInput", "input").value = "12"; mkEl("v9Limit7dInput", "input").value = "36";
  fetches.length = 0; warmClears = 0; budgetEvts.length = 0; V9.state.pacerData = { stale: "dialog", buckets: {} };
  await V9.BudgetLimits.handleSave({ preventDefault() {} }); const limitsEvt = budgetEvts[0] || null;
  console.log(JSON.stringify({ scaled, unscaled, rolledOver, fallbackClock, afterEvtPacerNull, afterEvtWarm, afterEvtFetches, settingsEvt, limitsEvt }));
})();
"""
    res = _run_node(tmp_path, "wave5a_sync.js", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js", "v9_budget_limits.js", "v9_settings.js"], body)
    assert res["scaled"]["avgPts"] == [[0, 100], [100, 50]] and res["unscaled"]["avgPts"] == [[0, 100], [100, 0]]
    assert res["scaled"]["expPct"] > res["unscaled"]["expPct"]
    assert res["scaled"]["elapsedPct"] == 25 and res["scaled"]["resetTime"] == "2026-12-03T18:00:00Z" and res["scaled"]["clockMode"] == "synced_google"
    assert res["rolledOver"]["elapsedPct"] == 100 and res["rolledOver"]["clockMode"] == "rolling_fallback" and res["rolledOver"]["resetTime"] is None
    assert res["fallbackClock"]["elapsedPct"] == 61.5 and res["fallbackClock"]["clockMode"] == "synced_google" and res["fallbackClock"]["resetTime"] == "2026-12-03T17:00:00Z"
    assert res["afterEvtPacerNull"] is True and res["afterEvtWarm"] >= 1
    assert any(u.startswith("/web/api/quota/pacer") for u in res["afterEvtFetches"])
    assert res["settingsEvt"] is not None and res["settingsEvt"]["pacerNull"] is True and res["settingsEvt"]["warmClears"] >= 1
    assert res["limitsEvt"] is not None and res["limitsEvt"]["pacerNull"] is True and res["limitsEvt"]["warmClears"] >= 1


def test_v494_wave5a_backend_invariants(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Wave 5A backend fixes: pacer bounds metadata, early-refill close, legacy ts, offset clamp, ls_alive, receipt."""
    eval_ts = datetime(2026, 12, 3, 15, 0, 0, tzinfo=timezone.utc).timestamp()
    bounds = quota_pacer_period.resolve_pacer_bounds(eval_ts, timeframe="month", horizon_mode="to_date", start_d="2026-12-01", end_d="2026-12-02")
    assert bounds["timeframe"] == "month" and bounds["horizon_mode"] == "to_date"

    t0 = eval_ts - 3600.0
    closed = quota_history._close_cycle({
        "cycle_id": "er_1", "started_ts": t0, "opened_by_early_refill": True,
        "points": [
            {"ts": t0 + 1800.0, "elapsed_hours": 0.5, "elapsed_pct": 10.0, "remaining_pct": 60.0},
            {"ts": t0 + 3600.0, "elapsed_hours": 1.0, "elapsed_pct": 20.0, "remaining_pct": 40.0},
        ],
    }, "5h", t0 + 3600.0, "natural_reset", False)
    assert closed is not None and closed["opened_by_early_refill"] is True and closed["points"][0]["elapsed_pct"] == 10.0 and closed["active_pace_pct_per_day"] == 960.0
    er_bg = tmp_path / "er_close_bg"
    er_bg.mkdir()
    er_hist = quota_history._empty_history_doc()
    er_hist["buckets"]["google_5h"]["closed_cycles"] = [closed]
    (er_bg / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(er_hist), encoding="utf-8")
    assert quota_history.build_pacer_response(er_bg, now_ts=eval_ts, timeframe="month", horizon_mode="to_date")["buckets"]["google_5h"]["period_cumulative_used_pct"] == 20.0
    legacy_b = quota_history._build_pacer_bucket("google_5h", {"window": "5h", "closed_cycles": [{"cycle_id": "leg_1", "started_ts": t0, "close_ts": t0 + 1800.0, "points": []}]}, eval_ts)
    assert legacy_b["closed_cycles"][0]["started_at"] == _iso_utc(t0) and legacy_b["closed_cycles"][0]["closed_at"] == _iso_utc(t0 + 1800.0)

    today_d = datetime(2026, 12, 3, tzinfo=timezone.utc).date()
    assert stats_mod._resolve_window_bounds("current_month", "month", "to_date", 99999999, "", today_d)[7] == 120
    assert stats_mod._resolve_window_bounds("current_month", "year", "rolling", -99999999, "", today_d)[7] == -120
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(web_boot, "probe_or_read_quota_snapshot", lambda *_a, **_kw: None)
    async def send(msg: dict[str, Any]) -> None: sent.append(msg)
    asyncio.run(web_boot.handle_quota_pacer_request([], tmp_path, send, raw_qs="timeframe=month&horizon_mode=to_date&offset=99999999&anchor_date=2026-12-03"))
    assert sent[0]["status"] == 200 and json.loads(sent[1]["body"])["period"]["offset"] == 120

    dead_snap = {"live_quota": {"ls_alive": False}, "pools": {"google": {"bucket_5h": {"has_active_reset": True, "standby": False, "reset_epoch": eval_ts + 3600.0}}}}
    assert gemini_budget._load_google_pool(dead_snap, bg_dir=tmp_path, now=eval_ts) == {}

    monkeypatch.setattr(stats_budget_views, "safe_gemini_api_budget", lambda: {"configured": True, "state": "OK", "windows": {"7d": {"headroom_usd": 12.34, "remaining_usd": 99.99}}})
    assert "$12.34 remaining" in praxis_guards.build_wave_complete_receipt({"handoff_id": "H-5A"})["summary"]


def test_v494_early_refill_monotonic_duration_weighted_pacing(tmp_path: Path) -> None:
    """Verify duration-weighted period pace and monotonic cumulative burn across an early_refill boundary."""
    eval_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=DISPLAY_TZ).timestamp()
    t0 = eval_ts - 106.4 * 3600.0
    t_refill = t0 + 103.0 * 3600.0
    rt_ep = t_refill + 168.0 * 3600.0

    hist = quota_history._empty_history_doc()
    hist["buckets"]["google_weekly"]["closed_cycles"] = [{
        "cycle_id": "er_long_pre",
        "started_ts": t0,
        "started_at": _iso_utc(t0),
        "close_ts": t_refill,
        "closed_at": _iso_utc(t_refill),
        "closed_reason": "early_refill",
        "early_refill": True,
        "closed_elapsed_hours": 103.0,
        "closed_elapsed_pct": round((103.0 / 168.0) * 100.0, 2),
        "active_pace_pct_per_day": 15.52,
        "points": [
            {"ts": t0, "elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0},
            {"ts": t0 + 50.0 * 3600.0, "elapsed_hours": 50.0, "elapsed_pct": 29.76, "remaining_pct": 55.0},
            {"ts": t_refill, "elapsed_hours": 103.0, "elapsed_pct": 61.31, "remaining_pct": 33.4},
        ],
    }]
    hist["buckets"]["google_weekly"]["active_cycle"] = {
        "cycle_id": "er_short_post",
        "started_ts": t_refill,
        "reset_epoch": rt_ep,
        "reset_time": _iso_utc(rt_ep),
        "opened_by_early_refill": True,
        "points": [
            {"ts": t_refill, "elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0},
            {"ts": eval_ts - 1800.0, "elapsed_hours": 2.9, "elapsed_pct": 1.73, "remaining_pct": 97.7},
            {"ts": eval_ts, "elapsed_hours": 3.4, "elapsed_pct": 2.02, "remaining_pct": 98.5},
        ],
    }
    hist["buckets"]["google_weekly"]["last_obs"] = {
        "ts": eval_ts, "remaining_pct": 98.5, "reset_epoch": rt_ep,
        "reset_time": _iso_utc(rt_ep), "has_active_reset": True, "standby": False,
    }
    (tmp_path / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(hist), encoding="utf-8")

    pacer = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts, timeframe="month", horizon_mode="to_date")
    gw = pacer["buckets"]["google_weekly"]
    assert gw["period_cumulative_used_pct"] == 68.9
    assert gw["cumulative_used_pct"] == 68.9
    assert gw["active_cycle_count"] == 2
    assert gw["period_avg_pace_pct_per_day"] == pytest.approx(15.54, abs=0.05)

    # Even if a post-refill 2.3% drop happens in just 0.5h (110.4%/day instantaneous), duration-weighting prevents inflation
    hist["buckets"]["google_weekly"]["active_cycle"]["points"] = [
        {"ts": t_refill, "elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0},
        {"ts": t_refill + 0.5 * 3600.0, "elapsed_hours": 0.5, "elapsed_pct": 0.3, "remaining_pct": 97.7},
    ]
    hist["buckets"]["google_weekly"]["last_obs"]["ts"] = t_refill + 0.5 * 3600.0
    hist["buckets"]["google_weekly"]["last_obs"]["remaining_pct"] = 97.7
    (tmp_path / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(hist), encoding="utf-8")
    burst_pacer = quota_history.build_pacer_response(tmp_path, now_ts=t_refill + 0.5 * 3600.0, timeframe="month", horizon_mode="to_date")
    bw = burst_pacer["buckets"]["google_weekly"]
    assert bw["period_cumulative_used_pct"] == 68.9
    assert bw["period_avg_pace_pct_per_day"] < 17.0


def test_v494_stitched_early_refill_quota_bins(tmp_path: Path) -> None:
    """Verify build_stitched_window_samples + build_quota_bins_response stitch 5h and 7d early_refill chains across time bins."""
    eval_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
    t0_7d = eval_ts - 180.0 * 3600.0
    t_er_7d = t0_7d + 100.0 * 3600.0  # ~Day 4.17 (4d-5d bin)

    cyc_7d_1 = {
        "cycle_id": "w_er_1", "started_ts": t0_7d, "close_ts": t_er_7d,
        "closed_reason": "early_refill", "early_refill": True,
        "points": [
            {"ts": t0_7d, "elapsed_hours": 0.0, "remaining_pct": 100.0},
            {"ts": t0_7d + 25.0 * 3600.0, "elapsed_hours": 25.0, "remaining_pct": 85.0},
            {"ts": t_er_7d, "elapsed_hours": 100.0, "remaining_pct": 33.4},
        ],
    }
    cyc_7d_2 = {
        "cycle_id": "w_er_2", "started_ts": t_er_7d, "opened_by_early_refill": True,
        "points": [
            {"ts": t_er_7d, "elapsed_hours": 0.0, "remaining_pct": 100.0},
            {"ts": t0_7d + 105.0 * 3600.0, "elapsed_hours": 5.0, "remaining_pct": 97.7},
            {"ts": t0_7d + 125.0 * 3600.0, "elapsed_hours": 25.0, "remaining_pct": 90.0},
            {"ts": t0_7d + 150.0 * 3600.0, "elapsed_hours": 50.0, "remaining_pct": 82.0},
            {"ts": t0_7d + 172.0 * 3600.0, "elapsed_hours": 72.0, "remaining_pct": 75.0},
        ],
    }
    stitched_7d = quota_pacer_period.build_stitched_window_samples([cyc_7d_1, cyc_7d_2], "7d")
    assert [round(s[1], 1) for s in stitched_7d] == [0.0, 25.0, 100.0, 100.0, 105.0, 125.0, 150.0, 4.0]
    assert [s[2] for s in stitched_7d] == [100.0, 85.0, 33.4, 33.4, 31.1, 23.4, 15.4, 100.0]

    t0_5h = eval_ts - 6.0 * 3600.0
    t_er_5h = t0_5h + 2.5 * 3600.0
    cyc_5h_1 = {
        "cycle_id": "h5_er_1", "started_ts": t0_5h, "close_ts": t_er_5h,
        "closed_reason": "early_refill", "early_refill": True,
        "points": [
            {"ts": t0_5h, "elapsed_hours": 0.0, "remaining_pct": 100.0},
            {"ts": t_er_5h, "elapsed_hours": 2.5, "remaining_pct": 60.0},
        ],
    }
    cyc_5h_2 = {
        "cycle_id": "h5_er_2", "started_ts": t_er_5h, "opened_by_early_refill": True,
        "points": [
            {"ts": t_er_5h, "elapsed_hours": 0.0, "remaining_pct": 100.0},
            {"ts": t0_5h + 3.5 * 3600.0, "elapsed_hours": 1.0, "remaining_pct": 90.0},
            {"ts": t0_5h + 4.5 * 3600.0, "elapsed_hours": 2.0, "remaining_pct": 80.0},
            {"ts": t0_5h + 5.5 * 3600.0, "elapsed_hours": 3.0, "remaining_pct": 70.0},
        ],
    }
    stitched_5h = quota_pacer_period.build_stitched_window_samples([cyc_5h_1, cyc_5h_2], "5h")
    assert [round(s[1], 1) for s in stitched_5h] == [0.0, 2.5, 2.5, 3.5, 4.5, 0.5]
    assert [s[2] for s in stitched_5h] == [100.0, 60.0, 60.0, 50.0, 40.0, 100.0]

    hist = quota_history._empty_history_doc()
    hist["buckets"]["google_weekly"]["closed_cycles"] = [cyc_7d_1]
    hist["buckets"]["google_weekly"]["active_cycle"] = cyc_7d_2
    hist["buckets"]["google_5h"]["closed_cycles"] = [cyc_5h_1]
    hist["buckets"]["google_5h"]["active_cycle"] = cyc_5h_2
    (tmp_path / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(hist), encoding="utf-8")

    bins_res = quota_history.build_quota_bins_response(tmp_path, now_ts=eval_ts)
    tb_7d = {b["time_label"]: b for b in bins_res["pools"]["google"]["7d"]["time_bins"]}
    assert tb_7d["4d-5d"]["sample_count"] == 3
    assert tb_7d["5d-6d"]["sample_count"] == 1
    assert tb_7d["6d-7d"]["sample_count"] == 1
    assert tb_7d["0d-1d"]["sample_count"] == 2  # 0h start + post-168h roll (4h), never 105h/125h/150h

    tb_5h = {b["time_label"]: b for b in bins_res["pools"]["google"]["5h"]["time_bins"]}
    assert tb_5h["2h-3h"]["sample_count"] == 2
    assert tb_5h["3h-4h"]["sample_count"] == 1
    assert tb_5h["4h-5h"]["sample_count"] == 1
    assert tb_5h["0h-1h"]["sample_count"] == 2  # 0h start + post-5h roll (0.5h)


def test_v494_expired_active_rollover_and_standby_stitch_gap(tmp_path: Path) -> None:
    """Expired unclosed active_cycle retains burn/pace on STANDBY rollover, and standby gaps do not stitch."""
    eval_ts = datetime(2026, 12, 8, 12, 0, 0, tzinfo=DISPLAY_TZ).timestamp()
    t0 = eval_ts - 170.0 * 3600.0
    rt_ep = eval_ts - 2.0 * 3600.0  # eval_ts >= rt_ep + 60 -> STANDBY rollover in _build_pacer_bucket

    hist = quota_history._empty_history_doc()
    hist["buckets"]["google_weekly"]["active_cycle"] = {
        "cycle_id": "exp_act", "started_ts": t0, "reset_epoch": rt_ep, "reset_time": _iso_utc(rt_ep),
        "points": [{"ts": t0, "elapsed_hours": 0.0, "remaining_pct": 100.0}, {"ts": t0 + 48.0 * 3600.0, "elapsed_hours": 48.0, "remaining_pct": 76.0}],
    }
    hist["buckets"]["google_weekly"]["last_obs"] = {"ts": t0 + 48.0 * 3600.0, "remaining_pct": 76.0, "reset_epoch": rt_ep, "has_active_reset": True, "standby": False}
    (tmp_path / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(hist), encoding="utf-8")

    gw = quota_history.build_pacer_response(tmp_path, now_ts=eval_ts, timeframe="month", horizon_mode="to_date")["buckets"]["google_weekly"]
    assert gw["standby"] is True and gw["cycle_state"] == "STANDBY"
    assert gw["period_cumulative_used_pct"] == 24.0 and gw["period_avg_pace_pct_per_day"] == 12.0

    cyc_er = {"cycle_id": "er_pre_gap", "started_ts": t0, "close_ts": t0 + 2.0 * 3600.0, "closed_reason": "early_refill", "early_refill": True, "points": [{"ts": t0, "remaining_pct": 100.0}, {"ts": t0 + 2.0 * 3600.0, "remaining_pct": 60.0}]}
    cyc_nat = {"cycle_id": "nat_post_gap", "started_ts": t0 + 10.0 * 3600.0, "opened_by_early_refill": False, "points": [{"ts": t0 + 10.0 * 3600.0, "remaining_pct": 100.0}, {"ts": t0 + 11.0 * 3600.0, "remaining_pct": 80.0}]}
    stitched = quota_pacer_period.build_stitched_window_samples([cyc_er, cyc_nat], "5h")
    assert [round(s[1], 1) for s in stitched] == [0.0, 2.0, 0.0, 1.0]
    assert [s[2] for s in stitched] == [100.0, 60.0, 100.0, 80.0]


def test_v494_spend_cap_reached_overlay_summary_and_ui_surface(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Cap Reached latch propagates through stats_swr, web_boot._extract_quota_summary, and v9 UI resolvers."""
    bg_dir, data_dir = tmp_path / "bg", tmp_path / "data"
    bg_dir.mkdir()
    data_dir.mkdir()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-cap")
    now_ep = datetime.now(timezone.utc).timestamp()
    latch = gemini_budget.record_spend_cap_latch(reason="Monthly spending cap exceeded", source="test", bg_dir=bg_dir)
    reset_iso = latch["reset_time"]
    pools = {
        "google": {"bucket_5h": {"remaining_pct": 84.0, "elapsed_pct": 40.0, "has_active_reset": True, "reset_time": reset_iso}},
        "claude": {"bucket_5h": {"remaining_pct": 92.0, "elapsed_pct": 20.0, "has_active_reset": True, "reset_time": reset_iso}},
    }
    (bg_dir / "live_quota_snapshot.json").write_text(json.dumps({
        "schema_version": 1, "ls_alive": True, "last_live_epoch": now_ep, "captured_epoch": now_ep, "pools": pools,
    }), encoding="utf-8")
    bundle = {
        "gemini_api_budget": gemini_budget.get_budget_status(bg_dir=bg_dir),
        "quota_and_pools": {"live_quota": {"state": "LIVE", "ls_alive": True, "is_fresh": True}, "pools": pools, "pacer_summary": {}},
    }
    overlaid = stats_swr.overlay_live_quota_on_bundle(bundle, bg_dir=bg_dir, data_dir=data_dir)
    gab = overlaid["gemini_api_budget"]
    assert gab["state"] == "Cap Reached" and gab["spend_cap_reached"] is True and gab["api_budget_ok"] is False

    qs = web_boot._extract_quota_summary(overlaid["quota_and_pools"], api_budget=gab, bg_dir=bg_dir)
    assert qs["api_rem_pct"] == 0.0 and qs["api_cap_reached"] is True and qs["api_cap_reset_time"] == reset_iso

    node_body = f"""
const bundle = {json.dumps(overlaid)}, qs = {json.dumps(qs)};
const poolBtn = mkEl("v9PoolJumpBtn", "button"), kpiGrid = mkEl("v9BillingKpiGrid"), clientHost = mkEl("v9ClientBillingHost");
V9.state.soloProject = "demo";
V9.state.bundle = bundle;
V9.state.bootDoc = {{ quota_summary: qs }};
V9.CockpitNav.syncChrome();
const navText = poolBtn.textContent, navTone = poolBtn.getAttribute("data-tone");
const navHtml = poolBtn.innerHTML, navAria = poolBtn.getAttribute("aria-label");
const navApiCap = poolBtn.getAttribute("data-api-cap"), navIdeState = poolBtn.getAttribute("data-ide-state");
const budgetPill = V9.ApiBudget.resolveBudgetPill(bundle.gemini_api_budget);
V9.BillingClient.render(bundle);
const govHtml = kpiGrid.innerHTML;
const footerHtml = V9.LiveQuota.renderPoolFooterLegendHtml(bundle);
console.log(JSON.stringify({{ navText, navTone, navHtml, navAria, navApiCap, navIdeState, budgetPill, govHtml, footerHtml }}));
"""
    res = _run_node(
        tmp_path, "cap_reached_ui.js",
        ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js",
         "v9_budget_limits.js", "v9_billing_math.js", "v9_billing_client.js", "v9_pool_popover.js", "v9_cockpit_nav.js"],
        node_body,
    )
    assert "Gemini 84% \u00b7 Partner 92% \u00b7 API Cap" in (res["navAria"] or "")
    assert "v9-pool-cap-dot" in res["navHtml"]
    assert res["navApiCap"] == "true"
    assert res["navIdeState"] == "nominal"
    assert res["navTone"] is None
    assert res["budgetPill"] == {"state": "crit", "label": "Monthly Cap"}
    assert 'data-gov-state="crit">Monthly Cap</span>' in res["govHtml"]
    assert all(lbl in res["footerHtml"] for lbl in ("Gemini Pool", "Partner Pool", "Metered API"))
    assert "84%" in res["footerHtml"] and "92%" in res["footerHtml"] and "0% \u00b7 Monthly Cap" in res["footerHtml"]
    assert all(tok not in res["footerHtml"] for tok in ("$", "Cap Reached", "reset in"))


def test_swr_budget_signature_and_scoped_pill_cap_reached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify SWR quota signature invalidation, cached bundle overlay + reset expiry, and color-only scoped pacer legend."""
    from agy_nexus import gemini_spend_latch

    bg_dir, data_dir, brain_dir, config_dir = tmp_path / "bg", tmp_path / "data", tmp_path / "brain", tmp_path / "cfg"
    for d in (bg_dir, data_dir, brain_dir, config_dir):
        d.mkdir()
    db_file = tmp_path / "db.sqlite"
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-swr")
    now_ep = time.time()
    _, reset_iso = gemini_spend_latch.next_monthly_pst_reset_epoch(now_ep)
    pools = {
        "google": {"bucket_5h": {"remaining_pct": 84.0, "elapsed_pct": 40.0, "has_active_reset": True, "reset_time": reset_iso}},
        "claude": {"bucket_5h": {"remaining_pct": 92.0, "elapsed_pct": 20.0, "has_active_reset": True, "reset_time": reset_iso}},
    }
    (bg_dir / "live_quota_snapshot.json").write_text(json.dumps({
        "schema_version": 1, "ls_alive": True, "last_live_epoch": now_ep, "captured_epoch": now_ep, "pools": pools,
    }), encoding="utf-8")

    stats_swr.clear_swr_cache()
    try:
        gemini_budget.set_limits({"5h": 5.0}, bg_dir=bg_dir)
        sig_ok = stats_swr.get_quota_signature(bg_dir, data_dir)
        cached_bundle = {
            "gemini_api_budget": gemini_budget.get_budget_status(bg_dir=bg_dir),
            "quota_and_pools": {"live_quota": {"state": "LIVE", "ls_alive": True, "is_fresh": True}, "pools": pools, "pacer_summary": {}},
        }
        ck = stats_swr.build_stats_cache_key(
            "current_month", "month", "to_date", 0, "", "", False, True,
            data_dir=data_dir, brain_dir=brain_dir, db_file=db_file, config_dir=config_dir, bg_dir=bg_dir,
        )
        stats_swr._swr_cache_put(ck, cached_bundle, stats_swr._serialize_bundle(cached_bundle), sig_ok, time.monotonic(), stats_swr._SWR_CACHE_GEN)

        gemini_budget.record_spend_cap_latch(reason="Monthly spending cap exceeded", source="test", bg_dir=bg_dir)
        sig_latched = stats_swr.get_quota_signature(bg_dir, data_dir)
        assert sig_latched != sig_ok

        overlaid = stats_swr.get_cached_default_bundle(data_dir, bg_dir, brain_dir=brain_dir, db_file=db_file, config_dir=config_dir)
        assert overlaid is not None and overlaid["gemini_api_budget"]["state"] == "Cap Reached"
        assert overlaid["gemini_api_budget"]["spend_cap_reached"] is True
        reset_ep = overlaid["gemini_api_budget"]["spend_cap_latch"]["reset_epoch"]
        assert stats_swr._bundle_has_expired_reset(overlaid, reset_ep - 10.0) is False
        assert stats_swr._bundle_has_expired_reset(overlaid, reset_ep + 1.0) is True

        gemini_budget.set_limits({"5h": 5.0}, bg_dir=bg_dir)
        assert stats_swr.get_quota_signature(bg_dir, data_dir) != sig_latched
    finally:
        stats_swr.clear_swr_cache()

    node_body = """
const c1 = V9.LiveQuota.renderScopedPacerHtml({ gemini_api_budget: { configured: true, spend_cap_reached: true, state: "OK", windows: { "5h": { limit_usd: 5.0, spent_usd: 0.0, headroom_usd: 5.0, headroom_ok: true } } } });
const c2 = V9.LiveQuota.renderScopedPacerHtml({ gemini_api_budget: { configured: true, spend_cap_reached: false, state: "Cap Reached", windows: { "5h": { limit_usd: 5.0, spent_usd: 0.0, headroom_usd: 5.0, headroom_ok: true } } } });
const c3 = V9.LiveQuota.renderScopedPacerHtml({ gemini_api_budget: { configured: true, spend_cap_reached: true, state: "Cap Reached", windows: {} } });
console.log(JSON.stringify({ c1, c2, c3 }));
"""
    res = _run_node(
        tmp_path, "scoped_pill_cap.js",
        ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js"],
        node_body,
    )
    for k in ("c1", "c2", "c3"):
        assert all(p in res[k] for p in ('data-pool="google"', 'data-pool="partner"', 'data-pool="api"'))
        assert all(lbl in res[k] for lbl in ("Gemini Pool", "Partner Pool", "Metered API"))
        assert all(bad not in res[k] for bad in ('data-tone="fault"', "API Cap reached", "v9-pool-cap-dot", "$", "%"))




