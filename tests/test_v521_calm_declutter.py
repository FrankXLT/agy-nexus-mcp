#!/usr/bin/env python3
"""tests/test_v521_calm_declutter.py — v5.2.1 Calm Declutter backend and VM regression contracts."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sys

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
REPO_ROOT = TESTS_DIR.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from agy_nexus import pool_cost_series, project_stats, relay_bus  # noqa: E402
from test_v520_cockpit_ui import _run_cockpit_vm  # noqa: E402
from test_v521_visual_reclamation import RECLAMATION_VM_FILES  # noqa: E402


def test_v521_calm_declutter_backend_contracts(tmp_path: Path) -> None:
    """Verify v5.2.1 Calm Declutter backend: bell dedupe, adaptive binning, and dominant pool/Gemini sessions."""
    # 1. Bell Dedupe (Python relay_bus)
    bg_bell = tmp_path / "bg_bell"
    r1 = relay_bus.publish_event("build_status", "Build Ready", "step 1", dedupe_key="build:app", cooldown_s=0, bg_dir=bg_bell, dispatch_async=False, now=1000.0)
    r2 = relay_bus.publish_event("build_status", "Build Ready", "step 2", dedupe_key="build:app", cooldown_s=0, bg_dir=bg_bell, dispatch_async=False, now=1001.0)
    notices = relay_bus.list_notices(bg_dir=bg_bell)
    assert len(notices) == 1 and notices[0]["body"] == "step 2" and notices[0]["id"] == r1["notice"]["id"] == r2["notice"]["id"]
    notices_path = bg_bell / relay_bus.NOTICES_FILENAME
    doc = json.loads(notices_path.read_text(encoding="utf-8"))
    doc["notices"].append({"id": "ntc_tel", "seq": 99, "ts": 1002.0, "event": "telemetry_refresh", "title": "Refresh", "dismissed": False})
    notices_path.write_text(json.dumps(doc), encoding="utf-8")
    assert [n["id"] for n in relay_bus.list_notices(bg_dir=bg_bell)] == [r2["notice"]["id"]]
    assert relay_bus.dismiss_notice(r2["notice"]["id"], bg_dir=bg_bell)["ok"] is True
    assert relay_bus.list_notices(bg_dir=bg_bell) == []

    # 2. Adaptive Binning (Python pool_cost_series)
    tz = pool_cost_series.DISPLAY_TZ
    now_ep = datetime(2026, 12, 7, 23, 0, tzinfo=tz).timestamp()
    h168 = [f"2026-12-0{d} {h:02d}:00" for d in range(1, 8) for h in range(24)]
    b168 = pool_cost_series.build_daily_cost_by_pool(
        {"dates": h168, "step_hours": 1, "resolution": "hourly", "keys": ["hydrogen"], "cost_layers": {"hydrogen": [1.0] * 168}},
        [], start_d="2026-12-01", end_d="2026-12-07", now_ep=now_ep, direct_api_entries=[],
    )
    assert b168["resolution"] == "daily" and b168["step_hours"] == 24 and len(b168["dates"]) == 7 and b168["totals"]["google"] == 168.0
    h48 = [f"2026-12-0{d} {h:02d}:00" for d in (6, 7) for h in range(24)]
    b48 = pool_cost_series.build_daily_cost_by_pool(
        {"dates": h48, "step_hours": 1, "resolution": "hourly", "keys": ["hydrogen"], "cost_layers": {"hydrogen": [0.5] * 48}},
        [], start_d="2026-12-06", end_d="2026-12-07", now_ep=now_ep, direct_api_entries=[],
    )
    assert b48["resolution"] == "hourly" and b48["step_hours"] == 1 and len(b48["dates"]) == 48
    d95_dates = [(date(2026, 9, 1) + timedelta(days=i)).isoformat() for i in range(95)]
    b95 = pool_cost_series.build_daily_cost_by_pool(
        {"dates": d95_dates, "step_hours": 24, "resolution": "daily", "keys": ["hydrogen"], "cost_layers": {"hydrogen": [1.0] * 95}},
        [], start_d=d95_dates[0], end_d=d95_dates[-1], now_ep=now_ep, direct_api_entries=[],
    )
    assert b95["resolution"] == "daily" and b95["step_hours"] == 24 and len(b95["dates"]) == 95
    d450_dates = [(date(2025, 9, 1) + timedelta(days=i)).isoformat() for i in range(450)]
    b450 = pool_cost_series.build_daily_cost_by_pool(
        {"dates": d450_dates, "step_hours": 24, "resolution": "daily", "keys": ["hydrogen"], "cost_layers": {"hydrogen": [1.0] * 450}},
        [], start_d=d450_dates[0], end_d=d450_dates[-1], now_ep=now_ep, direct_api_entries=[],
    )
    assert b450["resolution"] == "weekly" and b450["step_hours"] == 168 and len(b450["dates"]) < 450

    # 3. Dominant Pool & Gemini Sessions (Python project_stats)
    ps_series = project_stats.build_project_sessions_series(
        {"sessions": [
            {"conversation_id": "s-gem", "title": "Gemini", "window_steps": 30, "dominant_model_key": "hydrogen"},
            {"conversation_id": "s-ptn", "title": "Partner", "window_steps": 20, "dominant_model_key": "claude_sonnet_5_5"},
            {"conversation_id": "s-api", "title": "Direct API", "window_steps": 10, "is_direct_api": True, "dominant_model_key": "carbon"},
        ]},
        ["2026-12-07"], [["2026-12-07"]], 24, "daily", {}, {}, {},
    )
    assert ps_series["session_pools"] == {"s-gem": "google", "s-ptn": "partner", "s-api": "api"}


def test_v521_calm_declutter_frontend_vm_contracts(tmp_path: Path) -> None:
    """Verify v5.2.1 Calm Declutter JS VM: bell dedupe, adaptive binning, pool/session colors, Wire x-axis & drift button."""
    probe = r"""
seed("div", "v9WireScatterWrap");
const pCard = seed("article", "v9BillingDailyPoolCard");
seed("h2", "v9DailyPoolTitle", pCard); seed("div", "v9DailyPoolSub", pCard); seed("div", "v9DailyPoolLegend", pCard); seed("div", "v9DailyPoolCostChart", pCard);

const deduped = V9.Notifications.dedupeNotices([
  { id: "n1", seq: 1, ts: 100, event: "build_status", title: "Build", body: "v1", dedupe_key: "build:app" },
  { id: "n2", seq: 2, ts: 200, event: "build_status", title: "Build", body: "v2", dedupe_key: "build:app" },
  { id: "n3", seq: 3, ts: 300, event: "telemetry_refresh", title: "Telemetry" },
  { id: "n4", seq: 4, ts: 400, event: "quota_alert", title: "Old", dismissed: true },
]);

const h168 = [];
for (let d = 1; d <= 7; d += 1) for (let h = 0; h < 24; h += 1) h168.push(`2026-12-0${d} ${String(h).padStart(2, "0")}:00`);
const h48 = h168.slice(0, 48);
const d95 = Array.from({ length: 95 }, (_, i) => {
  const dt = new Date(Date.UTC(2026, 8, 1 + i));
  return dt.toISOString().slice(0, 10);
});
const d450 = Array.from({ length: 450 }, (_, i) => {
  const dt = new Date(Date.UTC(2025, 8, 1 + i));
  return dt.toISOString().slice(0, 10);
});
const mkModelBundle = (dates, stepHours, resolution) => ({
  model_series: {
    dates,
    step_hours: stepHours,
    resolution,
    keys: ["hydrogen"],
    cost_layers: { hydrogen: dates.map(() => 1) },
  },
  model_usage_vs_target: [
    { model_key: "hydrogen", label: "Gemini 4 Hydrogen", actual_calls: dates.length, est_tokens: dates.length * 1000, est_cost_usd: dates.length },
  ],
});
const countModelRows = () => {
  const tbl = pCard.querySelector('table[data-v9-table="daily_cost_models"]');
  const tb = tbl && tbl.querySelector("tbody");
  return tb ? tb.querySelectorAll(".v9-opp-row, .v9-row-compact").length : 0;
};
const xLen = (opt) => (Array.isArray(opt?.xAxis) ? (opt.xAxis[0]?.data?.length ?? 0) : (opt?.xAxis?.data?.length ?? 0));
const opt168 = V9.BillingPoolChart.renderDailyPoolCostChart(mkModelBundle(h168, 1, "hourly"));
const sub168 = elems.v9DailyPoolSub.textContent;
const tblRows168 = countModelRows();
const opt48 = V9.BillingPoolChart.renderDailyPoolCostChart(mkModelBundle(h48, 1, "hourly"));
const sub48 = elems.v9DailyPoolSub.textContent;
const tblRows48 = countModelRows();
const opt95 = V9.BillingPoolChart.renderDailyPoolCostChart(mkModelBundle(d95, 24, "daily"));
const sub95 = elems.v9DailyPoolSub.textContent;
const tblRows95 = countModelRows();
const opt450 = V9.BillingPoolChart.renderDailyPoolCostChart(mkModelBundle(d450, 24, "daily"));
const sub450 = elems.v9DailyPoolSub.textContent;
const tblRows450 = countModelRows();
const dq168 = V9.DemoQuota.buildDailyCostByPool({ model_series: { dates: h168, step_hours: 1, keys: ["hydrogen"], cost_layers: { hydrogen: h168.map(() => 1) } }, model_usage_vs_target: [] });
const dq48 = V9.DemoQuota.buildDailyCostByPool({ model_series: { dates: h48, step_hours: 1, keys: ["hydrogen"], cost_layers: { hydrogen: h48.map(() => 1) } }, model_usage_vs_target: [] });
const dq95 = V9.DemoQuota.buildDailyCostByPool({ model_series: { dates: d95.map((d) => `${d} 12:00`), step_hours: 1, keys: ["hydrogen"], cost_layers: { hydrogen: d95.map(() => 1) } }, model_usage_vs_target: [] });
const dq450 = V9.DemoQuota.buildDailyCostByPool({ model_series: { dates: d450.map((d) => `${d} 12:00`), step_hours: 1, keys: ["hydrogen"], cost_layers: { hydrogen: d450.map(() => 1) } }, model_usage_vs_target: [] });
const demoMonthRes = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0).daily_cost_by_pool.resolution;

V9.applyTheme("white");
const gemProjLight = V9.getProjectPoolColor({ project_id: "gem-only", pool_breakdown: { google_pct: 100, partner_pct: 0, api_pct: 0 } });
const gemSessLight = [0, 1, 2, 3, 4].map((i) => V9.getSessionPoolColor({ dominant_pool: "google", dominant_model_key: "hydrogen", window_steps: 20 }, i));
const ptnSessLight = V9.getSessionPoolColor({ dominant_pool: "partner", dominant_model_key: "claude_sonnet_5_5", window_steps: 20 }, 0);
V9.applyTheme("dark");
const gemProjDark = V9.getProjectPoolColor({ project_id: "gem-only", pool_breakdown: { google_pct: 100, partner_pct: 0, api_pct: 0 } });
const gemSessDark = [0, 1, 2, 3, 4].map((i) => V9.getSessionPoolColor({ dominant_pool: "google", dominant_model_key: "hydrogen", window_steps: 20 }, i));
V9.applyTheme("white");

const wireBundle = { wire_telemetry: { recent_calls: [{ tool: "get_nexus_stats", kb: 4.2, duration_ms: 1500 }] } };
const wireDesk = V9.Charts.renderWireChart(wireBundle, V9.Charts.readThemeTokens(), 900);
const wireNarrow = V9.Charts.renderWireChart(wireBundle, V9.Charts.readThemeTokens(), 360);
const wireFmt = wireDesk.opt.xAxis.axisLabel.formatter;
const wireTicks = [0, 450, 1000, 1500].map((v) => wireFmt(v));

let diffCalls = 0;
V9.CatalogBanner = { openDiffModal(p) { diffCalls += 1; } };
const govBase = {
  pricing_catalog: { catalog_version: "v5.2.1", catalog_revision: 3 },
  gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 5, spent_usd: 1 }, "7d": { limit_usd: 20, spent_usd: 4 } } },
  model_drift_status: { status: "DRIFT_DETECTED", drift_count: 2 },
};
const drawer = seed("dialog", "v9ProfileDrawer");
const settingsPriceBtn = seed("button", "v9SettingsPriceBookBtn", drawer);
settingsPriceBtn.textContent = "Price Book & Model Diff";
V9.state.bundle = govBase;
V9.ProfileDrawer.init({ skipSwitch: true });
V9.BillingClient.render(govBase);
const tile4Drift = elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="api_gov"]');
const tile4HasOldPriceBtn = Boolean(tile4Drift?.querySelector("#v9ApiPriceBookBtn"));
const tile4HasBars = Boolean(tile4Drift?.querySelector('.v9-api-gov-bars, [role="progressbar"]'));
const tile4HasEditBtn = Boolean(elems.v9BillingKpiGrid.querySelector("#v9ApiEditLimitsBtn"));
const settingsPriceBtnTxt = drawer.querySelector("#v9SettingsPriceBookBtn")?.textContent || "";
settingsPriceBtn.click();
V9.ApiBudget.render(govBase);
const driftFootTxt = elems.v9ApiBudgetFoot.textContent || "";

console.log(JSON.stringify({
  deduped,
  len168: xLen(opt168), sub168, tblRows168,
  len48: xLen(opt48), sub48, tblRows48,
  len95: xLen(opt95), sub95, tblRows95,
  len450: xLen(opt450), sub450, tblRows450,
  dq168: [dq168.resolution, dq168.step_hours, dq168.dates.length],
  dq48: [dq48.resolution, dq48.step_hours, dq48.dates.length],
  dq95: [dq95.resolution, dq95.step_hours, dq95.dates.length],
  dq450: [dq450.resolution, dq450.step_hours, dq450.dates.length < 450],
  demoMonthRes,
  gemProjLight, gemSessLight, ptnSessLight, gemProjDark, gemSessDark,
  wireRightDesk: wireDesk.opt.grid.right, wireRightNarrow: wireNarrow.opt.grid.right, wireTicks,
  tile4HasOldPriceBtn, tile4HasBars, tile4HasEditBtn, settingsPriceBtnTxt, driftFootTxt, diffCalls,
}));
"""
    res = _run_cockpit_vm(tmp_path, "v521_declutter.js", probe, extra_files=[*RECLAMATION_VM_FILES, "v9_bidirectional_plot.js", "v9_opposing_caliper.js", "v9_notifications.js", "v9_profile_drawer.js"])
    assert len(res["deduped"]) == 1 and res["deduped"][0]["seq"] == 2 and res["deduped"][0]["body"] == "v2"
    assert res["len168"] == 7 and "Daily" in res["sub168"] and "1 model" in res["sub168"] and res["tblRows168"] == 1
    assert res["len48"] == 48 and "Hourly" in res["sub48"] and "1 model" in res["sub48"] and res["tblRows48"] == 1
    assert res["len95"] == 95 and "Daily" in res["sub95"] and "1 model" in res["sub95"] and res["tblRows95"] == 1
    assert res["len450"] < 450 and "Weekly" in res["sub450"] and "1 model" in res["sub450"] and res["tblRows450"] == 1
    assert res["dq168"] == ["daily", 24, 7] and res["dq48"] == ["hourly", 1, 48] and res["dq95"] == ["daily", 24, 95] and res["dq450"] == ["weekly", 168, True]
    assert res["demoMonthRes"] == "daily"
    partner_purples = {"#6D28D9", "#8B5CF6", "#A78BFA", "#C4B5FD"}
    assert res["gemProjLight"] in ("#3B82F6", "#2563EB") and res["gemProjLight"] not in partner_purples
    assert res["gemProjDark"] == "#60A5FA" and res["gemProjDark"] not in partner_purples
    assert res["gemSessLight"] == ["#2563EB", "#0284C7", "#0D9488", "#3B82F6", "#64748B"]
    assert res["gemSessDark"] == ["#60A5FA", "#38BDF8", "#2DD4BF", "#93C5FD", "#94A3B8"]
    assert not (partner_purples & set(res["gemSessLight"] + res["gemSessDark"]))
    assert res["ptnSessLight"] == "#6D28D9"
    assert res["wireRightDesk"] >= 42 and res["wireRightNarrow"] >= 42
    assert res["wireTicks"] == ["0", "450ms", "1s", "1.5s"]
    assert not res["tile4HasOldPriceBtn"] and not res["tile4HasBars"] and not res["tile4HasEditBtn"]
    assert res["settingsPriceBtnTxt"] == "Price Book & Model Diff" and "drift" not in res["driftFootTxt"].lower()
    assert res["diffCalls"] == 1
