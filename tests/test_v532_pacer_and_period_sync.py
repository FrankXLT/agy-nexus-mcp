"""UTC regression and Node-VM behavioral checks for v5.3.2 Full 0h-to-Now Pacer Lines & Period-Switch Live Timer Sync."""
from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from agy_nexus import quota_curve, stats_swr  # noqa: E402

WEB_V9 = REPO_ROOT / "web" / "v9"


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


def test_v532_module_line_and_function_budgets() -> None:
    """Enforce <= 500L module cap on every modified file and <= 100L per modified Python function."""
    for rel in (
        "src/agy_nexus/quota_curve.py",
        "src/agy_nexus/stats_swr.py",
        "web/v9/v9_pacer_math.js",
        "web/v9/v9_burndown.js",
        "web/v9/v9_live_quota.js",
        "web/v9/v9_app.js",
        "web/v9/v9_demo_adapter.js",
        "web/v9/v9_demo_quota.js",
    ):
        lines = (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500L cap ({len(lines)} lines)"

    for rel in ("src/agy_nexus/quota_curve.py", "src/agy_nexus/stats_swr.py"):
        tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno:
                span = node.end_lineno - node.lineno + 1
                assert span <= 100, f"{rel}:{node.name} exceeded 100L ({span} lines)"


def test_v532_quota_curve_early_prefix_and_subhour_5h_backfill(monkeypatch: pytest.MonkeyPatch) -> None:
    """Under UTC, anchor prefix drops >0.5% elapsed and bridge >15m drops on 5h without bridging 30m gaps on 7d."""
    monkeypatch.setenv("TZ", "UTC")
    base_ep = datetime(2026, 12, 11, 10, 0, 0, tzinfo=timezone.utc).timestamp()

    # 1.82% elapsed on 5h (~5.5m) with late spend must still anchor (0.0, 100.0).
    pts_early = [
        {"ts": datetime.fromtimestamp(base_ep + 0.0182 * 18000, tz=timezone.utc).isoformat(), "elapsed_pct": 1.82, "remaining_pct": 100.0},
        {"ts": datetime.fromtimestamp(base_ep + 0.90 * 18000, tz=timezone.utc).isoformat(), "elapsed_pct": 90.0, "remaining_pct": 95.0},
    ]
    out_early, did_bf = quota_curve.backfill_cycle_points(
        pts_early, base_ep, 18000.0,
        hourly_steps={round(base_ep + 4 * 3600, 1): 12},
    )
    assert did_bf is True
    assert out_early[0]["elapsed_pct"] == 0.0 and out_early[0]["remaining_pct"] == 100.0

    # 30m cross-hour gap (1800s > 900s = 5% of 5h, spanning 10:45..11:15) bridges at 11:00 on 5h window.
    pts_5h = [
        {"ts": datetime.fromtimestamp(base_ep + 2700, tz=timezone.utc).isoformat(), "elapsed_pct": 15.0, "remaining_pct": 100.0},
        {"ts": datetime.fromtimestamp(base_ep + 4500, tz=timezone.utc).isoformat(), "elapsed_pct": 25.0, "remaining_pct": 94.0},
    ]
    out_5h, did_5h = quota_curve.backfill_cycle_points(
        pts_5h, base_ep, 18000.0,
        hourly_steps={base_ep + 5400: 10},
    )
    assert did_5h is True and any(p.get("is_backfilled") for p in out_5h)

    # 30m cross-hour gap (1800s <= 3600s) stays unbridged on 7d window.
    pts_7d = [
        {"ts": datetime.fromtimestamp(base_ep + 2700, tz=timezone.utc).isoformat(), "elapsed_pct": round(2700 / 6048, 3), "remaining_pct": 100.0},
        {"ts": datetime.fromtimestamp(base_ep + 4500, tz=timezone.utc).isoformat(), "elapsed_pct": round(4500 / 6048, 3), "remaining_pct": 94.0},
    ]
    out_7d, did_7d = quota_curve.backfill_cycle_points(
        pts_7d, base_ep, 604800.0,
        hourly_steps={base_ep + 5400: 10},
    )
    assert did_7d is False and len(out_7d) == 2


def test_v532_pacer_math_full_window_100pct_and_late_drop_curves(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify full 0h->now Partner 100% lines, late-drop Gemini 95% lead-ins, >15m fallbacks, flat100 stroke split, and demo origin."""
    monkeypatch.setenv("TZ", "UTC")
    body = """
const PM = V9.PacerMath, BD = V9.Burndown, DQ = V9.DemoQuota, DA = V9.DemoAdapter;
const fut = new Date(Date.now() + 3600e3).toISOString();
const isoNow = new Date().toISOString();

const pacerDoc = {
  generated_at: isoNow,
  buckets: {
    claude_5h: {
      id: "claude_5h", pool: "claude", window: "5h", cycle_state: "ACTIVE", standby: false, cold_start: false,
      early_refill_detected: false, elapsed_pct: 80, remaining_pct: 100, reset_time: fut,
      active_curve: [[0, 100], [20, 100], [45, 100]],
    },
    google_5h: {
      id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, cold_start: false,
      early_refill_detected: false, elapsed_pct: 97, remaining_pct: 95, reset_time: fut,
      active_curve: [{ elapsed_pct: 90, remaining_pct: 100 }, { elapsed_pct: 97, remaining_pct: 95 }],
    },
  },
  api: {
    "5h": { limit_usd: 5, spent_usd: 0, headroom_usd: 5, elapsed_pct: 80, reset_time: fut, series: [[0, 100], [80, 100]] },
  },
};
const bundle = {
  generated_at: isoNow,
  quota_and_pools: { pools: { google: { bucket_5h: { remaining_pct: 95, reset_time: fut, has_active_reset: true } }, claude: { bucket_5h: { remaining_pct: 100, reset_time: fut, has_active_reset: true } } } },
  gemini_api_budget: { configured: true, windows: pacerDoc.api },
};

const partnerMod = PM.computeIdePacerModel("5h", "partner", pacerDoc, bundle);
const googleMod = PM.computeIdePacerModel("5h", "google", pacerDoc, bundle);

// Fallback without active_curve beyond 15m (el = 65%, rem = 95% and el = 72%, rem = 100% active)
const fbBundle = {
  quota_and_pools: {
    pools: {
      google: { bucket_5h: { remaining_pct: 95, reset_time: fut, has_active_reset: true, standby: false } },
      claude: { bucket_5h: { remaining_pct: 100, reset_time: fut, has_active_reset: true, standby: false } },
    },
    pacer_summary: {
      buckets: {
        google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "COLD_START", standby: false, elapsed_pct: 65, remaining_pct: 95, reset_time: fut },
        claude_5h: { id: "claude_5h", pool: "claude", window: "5h", cycle_state: "COLD_START", standby: false, elapsed_pct: 72, remaining_pct: 100, reset_time: fut },
      },
    },
  },
};
const fbGoogle = PM.computeIdePacerModel("5h", "google", null, fbBundle);
const fbPartner = PM.computeIdePacerModel("5h", "partner", null, fbBundle);

// Flat 100% stroke separation when Partner (active 100%) + API (100%) overlap
const partnerOnly100Doc = {
  generated_at: isoNow,
  buckets: { claude_5h: pacerDoc.buckets.claude_5h, google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 80, remaining_pct: 50, reset_time: fut, active_curve: [[0, 100], [80, 50]] } },
  api: pacerDoc.api,
};
const optFlat = BD.buildPacerChartOption("5h", partnerOnly100Doc, bundle, { poolFilter: "all" });
const pAct = optFlat.series.find((s) => s.id === "partner_5h_actual");
const aAct = optFlat.series.find((s) => s.id === "api_5h_actual");

const demoPacer = DQ.buildDemoPacerPayload({
  period: { key: "current_month" },
  quota_and_pools: { pools: { claude: { bucket_5h: { remaining_pct: 100, elapsed_pct: 75, reset_time: fut, has_active_reset: true, standby: false } } } },
});
const demoPts = demoPacer?.buckets?.claude_5h?.active_curve || [];
window.AgyDemoSnapshot = { bundles: { current_month: { period: { key: "current_month", active_days: 5 }, quota_and_pools: { pools: { claude: { bucket_5h: { remaining_pct: 100, offset_seconds: 4500, has_active_reset: true, standby: false } }, google: { bucket_5h: { remaining_pct: 80, offset_seconds: 10800, has_active_reset: true, standby: false } } } } } } };
const demoBundle = DA.getDemoStatsBundle("month", "to_date", 0);
const demoAdPts = demoBundle?.quota_and_pools?.burndown?.windows?.["5h"]?.find((e) => e.pool === "claude")?.points || [];
console.log(JSON.stringify({ partnerMod, googleMod, fbGoogle, fbPartner, pType: pAct?.lineStyle?.type, aType: aAct?.lineStyle?.type, demoPts, demoAdPts }));
"""
    out = _run_node(tmp_path, "v532_pacer_curves.cjs", ["v9_state.js", "v9_pacer_math.js", "v9_burndown.js", "v9_demo_quota.js", "v9_demo_adapter.js"], body)
    assert out["partnerMod"]["activePts"] == [[0, 100], [20, 100], [45, 100], [80, 100]]
    assert out["googleMod"]["activePts"][0] == [0, 100] and out["googleMod"]["activePts"][-1] == [97, 95]
    assert out["fbGoogle"]["activePts"] == [[0, 100], [65, 95]]
    assert out["fbPartner"]["activePts"] == [[0, 100], [72, 100]]
    assert out["pType"] == "solid" and isinstance(out["aType"], list)
    assert out["demoPts"][0]["elapsed_pct"] == 0 and out["demoPts"][-1]["elapsed_pct"] == 75
    assert out["demoAdPts"][0]["elapsed_pct"] == 0 and out["demoAdPts"][-1]["elapsed_pct"] == 75


def test_v532_cross_period_live_timer_sync_monotonicity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure older cached period bundles never overwrite newer live 5h countdowns/remaining% while period Avg stays accurate."""
    monkeypatch.setenv("TZ", "UTC")
    body = """
const PM = V9.PacerMath, BD = V9.Burndown, ST = V9.state;
const now = Date.now();
const tOldIso = new Date(now - 120e3).toISOString();
const tNewIso = new Date(now).toISOString();
const tPacerIso = new Date(now + 30e3).toISOString();
const rstOld = new Date(now + 3600e3).toISOString();
const rstNew = new Date(now + 10800e3).toISOString();
const rstLatest = new Date(now + 14400e3).toISOString();

const mtdFresh = {
  generated_at: tNewIso,
  period: { key: "current_month", timeframe: "month", horizon_mode: "to_date", offset: 0 },
  quota_and_pools: {
    live_quota: { state: "LIVE", is_fresh: true, captured_at: tNewIso },
    pools: {
      google: { bucket_5h: { remaining_pct: 84, used_pct: 16, reset_time: rstNew, has_active_reset: true, standby: false } },
      claude: { bucket_5h: { remaining_pct: 100, used_pct: 0, reset_time: rstNew, has_active_reset: true, standby: false } },
    },
    pacer_summary: {
      generated_at: tNewIso, period: { key: "current_month" },
      buckets: { google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 40, remaining_pct: 84, reset_time: rstNew, period_avg_pace_pct_per_day: 96.0 } },
      api: { "5h": { elapsed_pct: 40, remaining_pct: 90, reset_time: rstNew, period_avg_pace_pct_per_day: 42.0 } },
    },
  },
  gemini_api_budget: { configured: true, state: "Active", windows: { "5h": { elapsed_pct: 40, remaining_pct: 90, reset_time: rstNew } } },
};

const ytdCachedOlder = {
  generated_at: tOldIso,
  period: { key: "current_year", timeframe: "year", horizon_mode: "to_date", offset: 0 },
  quota_and_pools: {
    live_quota: { state: "LIVE", is_fresh: true, captured_at: tOldIso },
    pools: {
      google: { bucket_5h: { remaining_pct: 99, used_pct: 1, reset_time: rstOld, has_active_reset: true, standby: false } },
      claude: { bucket_5h: { remaining_pct: 100, used_pct: 0, reset_time: null, has_active_reset: false, standby: true } },
    },
    pacer_summary: {
      generated_at: tOldIso, period: { key: "current_year" },
      buckets: { google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 80, remaining_pct: 99, reset_time: rstOld, period_avg_pace_pct_per_day: 24.0 } },
      api: { "5h": { elapsed_pct: 80, remaining_pct: 100, reset_time: rstOld, period_avg_pace_pct_per_day: 11.0 } },
    },
  },
  gemini_api_budget: { configured: true, state: "Active", windows: { "5h": { elapsed_pct: 80, remaining_pct: 100, reset_time: rstOld } } },
};

BD.syncLiveQuotaOnBundle(mtdFresh, ST);
const ytdSynced = BD.syncLiveQuotaOnBundle(ytdCachedOlder, ST);

// Merging pacerDoc from MTD onto YTD view keeps MTD live timer while showing YTD period_avg
const pacerDocLatest = {
  generated_at: tPacerIso, _periodSig: "timeframe=month",
  buckets: {
    google_5h: { id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 20, remaining_pct: 80, reset_time: rstLatest, period_avg_pace_pct_per_day: 96.0, active_curve: [[0, 100], [20, 80]] },
  },
  api: { "5h": { elapsed_pct: 20, remaining_pct: 85, reset_time: rstLatest, period_avg_pace_pct_per_day: 42.0 } },
};
const afterPacerBnd = BD.applyPacerSnapshotToBundle(pacerDocLatest, ytdSynced, ST);
const mergedView = BD.mergePacerPeriodView(pacerDocLatest, ytdCachedOlder);

// Stale pacerDoc (tOldIso) must not beat fresher bundle (tPacerIso) inside resolvePacerBucket
const resolvedBkt = PM.resolvePacerBucket("5h", "google", { generated_at: tOldIso, buckets: ytdCachedOlder.quota_and_pools.pacer_summary.buckets }, afterPacerBnd);

console.log(JSON.stringify({ ytdSynced, afterPacerBnd, mergedView, resolvedBkt, rstNew, rstLatest }));
"""
    out = _run_node(tmp_path, "v532_period_sync.cjs", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js"], body)
    ys = out["ytdSynced"]
    assert ys["period"]["key"] == "current_year"
    assert ys["quota_and_pools"]["pools"]["google"]["bucket_5h"]["remaining_pct"] == 84
    assert ys["quota_and_pools"]["pools"]["google"]["bucket_5h"]["reset_time"] == out["rstNew"]
    assert ys["quota_and_pools"]["pools"]["claude"]["bucket_5h"]["standby"] is False
    assert ys["quota_and_pools"]["pacer_summary"]["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] == 24.0
    assert ys["gemini_api_budget"]["windows"]["5h"]["reset_time"] == out["rstNew"]

    apb = out["afterPacerBnd"]
    assert apb["quota_and_pools"]["pools"]["google"]["bucket_5h"]["remaining_pct"] == 80
    assert apb["quota_and_pools"]["pools"]["google"]["bucket_5h"]["reset_time"] == out["rstLatest"]
    assert apb["gemini_api_budget"]["windows"]["5h"]["reset_time"] == out["rstLatest"]

    mv = out["mergedView"]
    assert mv["buckets"]["google_5h"]["period_avg_pace_pct_per_day"] == 24.0
    assert mv["buckets"]["google_5h"]["remaining_pct"] == 80
    assert out["resolvedBkt"]["remaining_pct"] == 80 and out["resolvedBkt"]["reset_time"] == out["rstLatest"]


def test_v532_stats_swr_expired_reset_refresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify stats_swr refreshes cached entries when reset_epoch expired in memory even if quota_sig didn't change."""
    monkeypatch.setenv("TZ", "UTC")
    bg_dir = tmp_path / "bg"
    data_dir = tmp_path / "data"
    bg_dir.mkdir(parents=True)
    data_dir.mkdir(parents=True)

    now_ep = time.time()
    past_iso = datetime.fromtimestamp(now_ep - 120.0, tz=timezone.utc).isoformat()
    fresh_iso = datetime.fromtimestamp(now_ep - 5.0, tz=timezone.utc).isoformat()
    from agy_nexus import ls_quota_probe
    (bg_dir / ls_quota_probe.SNAPSHOT_FILENAME).write_text(
        json.dumps({
            "schema_version": 1,
            "ls_alive": True,
            "captured_at": fresh_iso,
            "captured_epoch": now_ep - 5.0,
            "last_live_at": fresh_iso,
            "last_live_epoch": now_ep - 5.0,
            "pools": {"google": {"bucket_5h": {"remaining_pct": 85.0, "reset_time": past_iso, "reset_epoch": now_ep - 120.0, "has_active_reset": True}}},
        }),
        encoding="utf-8",
    )
    (bg_dir / "quota_history_400d.json").write_text(json.dumps({"schema_version": 2, "buckets": {}}), encoding="utf-8")

    exp_bundle = {
        "period": {"key": "current_year", "timeframe": "year", "horizon_mode": "to_date", "offset": 0, "anchor_date": "2026-12-11"},
        "quota_and_pools": {
            "pools": {"google": {"bucket_5h": {"remaining_pct": 85.0, "reset_time": past_iso, "reset_epoch": now_ep - 120.0, "has_active_reset": True, "standby": False}}, "claude": {}},
            "pacer_summary": {"buckets": {}, "api": {}},
        },
        "gemini_api_budget": {"configured": True, "state": "Active", "windows": {"5h": {"remaining_usd": 4.0, "limit_usd": 5.0, "reset_time": past_iso, "reset_epoch": now_ep - 120.0}}},
    }
    assert stats_swr._bundle_has_expired_reset(exp_bundle, now_ep) is True

    future_iso = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    ok_bundle = {
        "quota_and_pools": {"pools": {"google": {"bucket_5h": {"remaining_pct": 85.0, "reset_time": future_iso, "reset_epoch": now_ep + 10800.0, "has_active_reset": True, "standby": False}}}},
        "gemini_api_budget": {"configured": True, "windows": {"5h": {"reset_time": future_iso, "reset_epoch": now_ep + 10800.0}}},
    }
    assert stats_swr._bundle_has_expired_reset(ok_bundle, now_ep) is False

    stats_swr.clear_swr_cache()
    key = ("v532_exp", "year", "to_date", 0)
    calls: list[int] = []

    def _build(**_kw):
        calls.append(1)
        return exp_bundle

    sig = stats_swr.get_quota_signature(bg_dir, data_dir)
    stats_swr._swr_cache_put(key, exp_bundle, stats_swr._serialize_bundle(exp_bundle), sig, time.monotonic(), stats_swr._SWR_CACHE_GEN)
    raw = asyncio.run(stats_swr.get_or_serve_stats_bytes(key, build_fn=_build, build_kwargs={"bg_dir": str(bg_dir), "data_dir": str(data_dir)}, stats_ttl=60.0))
    parsed = json.loads(raw.decode("utf-8"))
    assert calls == []
    assert parsed["quota_and_pools"]["pools"]["google"]["bucket_5h"]["standby"] is True
    assert parsed["quota_and_pools"]["pools"]["google"]["bucket_5h"]["remaining_pct"] == 100.0


def test_v532_release_metadata_parity() -> None:
    """Verify release metadata, roadmap Shipped entry, and changelog ordering."""
    import agy_nexus
    assert agy_nexus.__version__ == "5.6.2"
    assert 'version = "5.6.2"' in (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    srv = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert srv["version"] == "5.6.2" and srv["packages"][0]["identifier"].endswith(":5.6.2")
    ch = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [5.6.2]" in ch and "## [5.6.1]" in ch and "## [5.6.0]" in ch and "## [5.5.3]" in ch and "## [5.5.2]" in ch and "## [5.4.6]" in ch and "## [5.4.3]" in ch and "## [5.4.1]" in ch and "## [5.4.0]" in ch and ch.index("## [5.6.2]") < ch.index("## [5.6.1]") < ch.index("## [5.6.0]") < ch.index("## [5.5.3]") < ch.index("## [5.5.2]") < ch.index("## [5.4.6]") < ch.index("## [5.4.3]") < ch.index("## [5.4.1]") < ch.index("## [5.4.0]") < ch.index("## [5.3.2]") < ch.index("## [5.3.1]")
    rm = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    shipped = rm.split("## [Shipped]", 1)[1].split("## [Planned]", 1)[0]
    planned = rm.split("## [Planned]", 1)[1]
    assert "### NEXUS-5.6.2" in shipped and "### NEXUS-5.6.1" in shipped and "### NEXUS-5.6.0" in shipped and "### NEXUS-5.5.3" in shipped and "### NEXUS-5.5.2" in shipped and "### NEXUS-5.4.6" in shipped and "### NEXUS-5.4.3" in shipped and "### NEXUS-5.4.1" in shipped and "### NEXUS-5.4.0" in shipped and "### NEXUS-5.3.2" in shipped and "### NEXUS-5.3.1" in shipped
    assert "### NEXUS-6.0.0" in planned and "### NEXUS-5.6.2" not in planned and "### NEXUS-5.6.1" not in planned and "### NEXUS-5.6.0" not in planned and "### NEXUS-5.5.3" not in planned and "### NEXUS-5.5.2" not in planned and "### NEXUS-5.4.6" not in planned and "### NEXUS-5.4.3" not in planned and "### NEXUS-5.4.1" not in planned and "### NEXUS-5.4.0" not in planned and "### NEXUS-5.3.2" not in planned


def test_v532_null_period_no_leak_and_standby_freshness(tmp_path: Path) -> None:
    """Verify explicit null period pace/totals never inherit from a fresher cached period, STANDBY wins when newer, and NaN/empty elapsed falls back to reset_time."""
    now_ms = int(time.time() * 1000)
    t_old = datetime.fromtimestamp((now_ms - 600000) / 1000.0, tz=timezone.utc).isoformat()
    t_new = datetime.fromtimestamp((now_ms - 10000) / 1000.0, tz=timezone.utc).isoformat()
    rst_future = datetime.fromtimestamp((now_ms + 7200000) / 1000.0, tz=timezone.utc).isoformat()
    body = f"""
const BD = AgyV9.Burndown, PM = AgyV9.PacerMath, ST = AgyV9.state;
const tOld = {json.dumps(t_old)}, tNew = {json.dumps(t_new)}, rstF = {json.dumps(rst_future)};
const mtdSnapSource = {{
  generated_at: tNew,
  period: {{ key: "current_month", timeframe: "month", horizon_mode: "to_date", offset: 0 }},
  quota_and_pools: {{
    live_quota: {{ state: "LIVE", is_fresh: true, captured_at: tNew }},
    pools: {{ google: {{ bucket_5h: {{ remaining_pct: 70, used_pct: 30, reset_time: rstF, has_active_reset: true, standby: false }} }} }},
    pacer_summary: {{
      generated_at: tNew,
      buckets: {{
        google_5h: {{ id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 40, remaining_pct: 70, reset_time: rstF, period_avg_pace_pct_per_day: 60.0, period_sample_count: 8, cumulative_used_pct: 120.0, period_cumulative_used_pct: 120.0, active_cycle_count: 3, closed_cycles: [{{ active_pace_pct_per_day: 60.0 }}] }},
        claude_5h: {{ id: "claude_5h", pool: "claude", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 40, remaining_pct: 80, reset_time: rstF, period_avg_pace_pct_per_day: 30.0, cumulative_used_pct: 50.0, active_cycle_count: 2 }},
      }},
      api: {{ "5h": {{ elapsed_pct: 40, remaining_pct: 90, reset_time: rstF, period_avg_pace_pct_per_day: 18.0, active_windows_count: 4 }} }},
    }},
  }},
  gemini_api_budget: {{ configured: true, state: "OK", windows: {{ "5h": {{ elapsed_pct: 40, remaining_pct: 90, reset_time: rstF, period_avg_pace_pct_per_day: 18.0, active_windows_count: 4 }} }} }},
}};
const lastMonthQuiet = {{
  generated_at: tOld,
  period: {{ key: "last_month", timeframe: "month", horizon_mode: "to_date", offset: -1 }},
  quota_and_pools: {{
    live_quota: {{ state: "LIVE", is_fresh: true, captured_at: tOld }},
    pools: {{ google: {{ bucket_5h: {{ remaining_pct: 99, used_pct: 1, reset_time: rstF, has_active_reset: true, standby: false }} }} }},
    pacer_summary: {{
      generated_at: tOld,
      buckets: {{
        google_5h: {{ id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: 10, remaining_pct: 99, reset_time: rstF, period_avg_pace_pct_per_day: null, period_sample_count: 0, cumulative_used_pct: null, period_cumulative_used_pct: null, active_cycle_count: 0, closed_cycles: [] }},
      }},
      api: {{ "5h": {{ elapsed_pct: 10, remaining_pct: 100, reset_time: rstF, period_avg_pace_pct_per_day: null, active_windows_count: 0 }} }},
    }},
  }},
  gemini_api_budget: {{ configured: true, state: "OK", windows: {{ "5h": {{ elapsed_pct: 10, remaining_pct: 100, reset_time: rstF, period_avg_pace_pct_per_day: null, active_windows_count: 0 }} }} }},
}};
BD.syncLiveQuotaOnBundle(mtdSnapSource, ST);
const syncedLast = BD.syncLiveQuotaOnBundle(lastMonthQuiet, ST);

// Null buckets/api in mergePacerPeriodView should not throw
const safeMerged = BD.mergePacerPeriodView({{ generated_at: tNew, buckets: null, api: null }}, lastMonthQuiet);

// Newer STANDBY pacerDoc must not be rolled back by older active rawBk
const sbDoc = {{ generated_at: tNew, buckets: {{ google_5h: {{ id: "google_5h", pool: "google", window: "5h", cycle_state: "STANDBY", standby: true, elapsed_pct: 0, remaining_pct: 100, reset_time: null, active_curve: [] }} }} }};
const oldActiveBnd = {{ quota_and_pools: {{ live_quota: {{ captured_at: tOld }}, pools: {{ google: {{ bucket_5h: {{ remaining_pct: 65, reset_time: rstF, has_active_reset: true, standby: false }} }} }} }} }};
const resolvedSb = PM.resolvePacerBucket("5h", "google", sbDoc, oldActiveBnd);

// Blank/NaN elapsed_pct falls back to reset_time (~60% elapsed on 5h window with 2h remaining)
const ideBlankEl = PM.computeIdePacerModel("5h", "google", {{ buckets: {{ google_5h: {{ id: "google_5h", pool: "google", window: "5h", cycle_state: "ACTIVE", standby: false, elapsed_pct: "", remaining_pct: 80, reset_time: rstF, active_curve: [] }} }} }}, null);

console.log(JSON.stringify({{ syncedLast, safeMerged, resolvedSb, ideBlankEl }}));
"""
    out = _run_node(tmp_path, "v532_null_period.cjs", ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js"], body)
    g5 = out["syncedLast"]["quota_and_pools"]["pacer_summary"]["buckets"]["google_5h"]
    c5 = out["syncedLast"]["quota_and_pools"]["pacer_summary"]["buckets"]["claude_5h"]
    assert g5["remaining_pct"] == 70
    assert g5["period_avg_pace_pct_per_day"] is None
    assert g5["cumulative_used_pct"] is None
    assert g5["active_cycle_count"] == 0
    assert c5.get("period_avg_pace_pct_per_day") is None
    assert c5.get("cumulative_used_pct") is None
    assert out["syncedLast"]["quota_and_pools"]["pacer_summary"]["api"]["5h"]["period_avg_pace_pct_per_day"] is None
    assert out["syncedLast"]["gemini_api_budget"]["windows"]["5h"]["period_avg_pace_pct_per_day"] is None
    assert out["safeMerged"]["buckets"] is None and out["safeMerged"]["api"] is None
    assert out["resolvedSb"]["standby"] is True and out["resolvedSb"]["cycle_state"] == "STANDBY"
    assert out["ideBlankEl"]["elapsedPct"] > 50.0


def test_v532_stats_swr_cached_default_bundle_and_bool_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify _bkt_expired rejects bool/NaN reset_epoch and get_cached_default_bundle refreshes expired active resets."""
    monkeypatch.setenv("TZ", "UTC")
    assert stats_swr._bkt_expired({"reset_epoch": True}, time.time()) is False
    assert stats_swr._bkt_expired({"reset_epoch": float("nan")}, time.time()) is False

    bg_dir = tmp_path / "bg"
    data_dir = tmp_path / "data"
    bg_dir.mkdir(parents=True)
    data_dir.mkdir(parents=True)
    now_ep = time.time()
    past_iso = datetime.fromtimestamp(now_ep - 180.0, tz=timezone.utc).isoformat()
    fresh_iso = datetime.fromtimestamp(now_ep - 5.0, tz=timezone.utc).isoformat()
    from agy_nexus import ls_quota_probe
    (bg_dir / ls_quota_probe.SNAPSHOT_FILENAME).write_text(
        json.dumps({"schema_version": 1, "ls_alive": True, "captured_at": fresh_iso, "captured_epoch": now_ep - 5.0, "last_live_at": fresh_iso, "last_live_epoch": now_ep - 5.0, "pools": {"google": {"bucket_5h": {"remaining_pct": 85.0, "reset_time": past_iso, "reset_epoch": now_ep - 180.0, "has_active_reset": True}}}}),
        encoding="utf-8",
    )
    (bg_dir / "quota_history_400d.json").write_text(json.dumps({"schema_version": 2, "buckets": {}}), encoding="utf-8")
    exp_bnd = {
        "period": {"key": "current_month", "timeframe": "month", "horizon_mode": "to_date", "offset": 0, "anchor_date": "2026-12-11"},
        "quota_and_pools": {"pools": {"google": {"bucket_5h": {"remaining_pct": 85.0, "reset_time": past_iso, "reset_epoch": now_ep - 180.0, "has_active_reset": True, "standby": False}}, "claude": {}}, "pacer_summary": {"buckets": {}, "api": {}}},
    }
    stats_swr.clear_swr_cache()
    ck = stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, data_dir=data_dir, brain_dir=tmp_path, db_file=tmp_path / "db.sqlite", config_dir=tmp_path, bg_dir=bg_dir)
    stats_swr._swr_cache_put(ck, exp_bnd, stats_swr._serialize_bundle(exp_bnd), stats_swr.get_quota_signature(bg_dir, data_dir), time.monotonic(), stats_swr._SWR_CACHE_GEN)
    boot_bnd = stats_swr.get_cached_default_bundle(data_dir=data_dir, brain_dir=tmp_path, db_file=tmp_path / "db.sqlite", config_dir=tmp_path, bg_dir=bg_dir)
    assert boot_bnd is not None
    assert boot_bnd["quota_and_pools"]["pools"]["google"]["bucket_5h"]["standby"] is True
    assert boot_bnd["quota_and_pools"]["pools"]["google"]["bucket_5h"]["remaining_pct"] == 100.0


