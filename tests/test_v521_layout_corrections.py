#!/usr/bin/env python3
"""tests/test_v521_layout_corrections.py — v5.2.1 Layout & Visual Corrections Regression Suite."""
from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import re
import subprocess
import sys

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
REPO_ROOT = TESTS_DIR.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from agy_nexus import pool_cost_series, project_billing, web_routes  # noqa: E402
from test_v520_cockpit_ui import PICTOGRAPH_RE, V9_DIR, WEB_DIR, _descendant_ids, _find_by_id, _node_text, _parse_html, _run_cockpit_vm, _walk_nodes  # noqa: E402
from test_v521_visual_reclamation import RECLAMATION_VM_FILES  # noqa: E402

LAYOUT_VM_FILES = [*RECLAMATION_VM_FILES, "v9_settings.js", "v9_quota_caret.js"]


def test_v521_modularity_asset_sync_and_dom_order() -> None:
    """Verify #2/#3/#6/#9: <=500L caps, bundle/PWA sync, HTML parity, 0 !important, Analytics order, no stale controls."""
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    root_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert v9_html == root_html and len(v9_html.splitlines()) <= 500

    js_files = sorted(V9_DIR.glob("*.js"))
    css_files = sorted(V9_DIR.glob("*.css"))
    py_files = sorted((REPO_ROOT / "src" / "agy_nexus").glob("*.py"))
    assert js_files and css_files and py_files
    for path in js_files + css_files + py_files:
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 500, f"{path.relative_to(REPO_ROOT)} exceeds 500L ({len(lines)})"
    for path in js_files + css_files:
        txt = path.read_text(encoding="utf-8")
        assert not PICTOGRAPH_RE.search(txt), f"Pictograph/emoji in {path.name}"
        if path.suffix == ".css":
            assert "!important" not in txt, f"!important in {path.name}"

    assert "v9/v9_billing_project_chart.js" in web_routes.PWA_ASSETS
    bundles_src = (REPO_ROOT / "scripts" / "build_web_bundles.py").read_text(encoding="utf-8")
    assert '"web/v9/v9_billing_project_chart.js"' in bundles_src
    manifest = json.loads((V9_DIR / "dist" / "bundle_manifest.json").read_text(encoding="utf-8"))
    assert "web/v9/v9_billing_project_chart.js" in manifest["bundles"]["v9_studio_js"]["sources"]

    tree = _parse_html(v9_html)
    # 1. Daily Cost strictly By Model; 2. Break-Even always open; 3. Consolidated Tile 4 & clean Settings
    for forbidden in ("v9DailyCostModeGroup", "v9DailyPoolLegend", "v9ApiBudgetCard", "v9MonthlyPacerInput", "v9ApiPacer28dInput"):
        assert forbidden not in v9_html
    assert "v9-plan-compare-details" not in v9_html
    assert "Metered API Burn" not in v9_html
    assert '<h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Cost by Model</h2>' in v9_html
    assert v9_html.index('id="v9DailyPoolCostChart"') < v9_html.index('id="v9DailyModelTableWrap"')

    settings_budget_panel = _find_by_id(tree, "v9SettingsPanelBudget")
    panel_txt = _node_text(settings_budget_panel)
    panel_ids = {n["attrs"].get("id", "") for n in _walk_nodes(settings_budget_panel)}
    assert "Monthly API Pacer" not in panel_txt and "28d" not in panel_txt and "28-day" not in panel_txt
    assert not any("28d" in eid.lower() or "monthlypacer" in eid.lower() for eid in panel_ids)

    # 6. Analytics top-to-bottom DOM order (#v9HealthDrawer moved to #v9ProfileDrawer -> #v9AboutHealthSection)
    order_ids = [
        "v9KpiGrid", "v9HeatSection", "v9ScopedPacerBar", "v9LiveQuotaCard",
        "v9DailyStack", "v9WireCard", "v9ErrorsCard", "v9CadenceCard", "v9EfficiencyCard",
    ]
    positions = [v9_html.index(f'id="{eid}"') for eid in order_ids]
    assert positions == sorted(positions), f"Analytics DOM order mismatch: {list(zip(order_ids, positions))}"
    assert "v9HealthDrawer" not in _descendant_ids(_find_by_id(tree, "v9AnalyticsView"))
    assert "v9HealthDrawer" in _descendant_ids(_find_by_id(tree, "v9ProfileDrawer"))
    assert "v9HealthDrawer" in _descendant_ids(_find_by_id(tree, "v9AboutHealthSection"))

    # 4. Zero Est $ in Analytics table headers
    for head_id in ("v9ModelTableHead", "v9SubagentTableHead"):
        head_node = _find_by_id(tree, head_id)
        assert "Est $" not in _node_text(head_node)
        assert all(n["attrs"].get("data-col") != "cost" for n in _walk_nodes(head_node))

    # Check node syntax on chart modules
    for fname in ("v9_billing_pool_chart.js", "v9_billing_project_chart.js", "v9_billing_client.js"):
        proc = subprocess.run(["node", "--check", str(V9_DIR / fname)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr


def test_v521_backend_daily_cost_by_project_and_attach_parity() -> None:
    """Verify #4 backend build_daily_cost_by_project (hourly/daily/weekly, Top N + Other, attach_project_billing)."""
    tz = pool_cost_series.DISPLAY_TZ
    now_ep = datetime(2026, 12, 7, 15, 0, tzinfo=tz).timestamp()

    projects = [
        {"project_id": f"p-{i}", "project_name": f"Project {i}", "window_steps": 100 - i * 5, "window_tokens": 10_000, "window_cost_usd": float(80 - i * 7), "cost_series": [(80 - i * 7) * 0.4, (80 - i * 7) * 0.6], "dominant_pool": "partner" if i % 3 == 0 else "google"}
        for i in range(8)
    ]
    other_rollup = {"project_id": "__other_projects__", "is_rollup": True, "projects_count": 2, "window_cost_usd": 12.0, "cost_series": [4.0, 8.0]}

    # Daily with Top 6 + Other (2 tail projects + 2 rollup projects = 4 in Other)
    ms_daily = {"dates": ["2026-12-06", "2026-12-07"], "step_hours": 24, "resolution": "daily", "keys": ["hydrogen", "claude_sonnet_5_5"], "cost_layers": {"hydrogen": [100.0, 200.0], "claude_sonnet_5_5": [20.0, 40.0]}}
    d_res = pool_cost_series.build_daily_cost_by_project(
        {"dates": ["2026-12-06", "2026-12-07"], "step_hours": 24, "top_projects": projects, "other_projects": other_rollup},
        None,
        model_series=ms_daily,
        start_d="2026-12-06",
        end_d="2026-12-07",
        now_ep=now_ep,
        top_n=6,
    )
    assert d_res["cadence"] == "daily" and d_res["step_hours"] == 24 and d_res["top_n"] == 6
    assert len(d_res["series"]) == 6 and [s["project_id"] for s in d_res["series"]] == [f"p-{i}" for i in range(6)]
    assert d_res["other_series"] is not None and d_res["other_series"]["project_id"] == "__other__"
    assert d_res["other_series"]["project_count"] == 4 and d_res["total_projects"] == 10
    expected_other_tot = round((80 - 6 * 7) + (80 - 7 * 7) + 12.0, 2)
    assert round(d_res["other_series"]["total_usd"], 2) == expected_other_tot

    # Hourly (<= 3 days, 1h bins)
    h_dates = [f"2026-12-07 {h:02d}:00" for h in range(6)]
    h_res = pool_cost_series.build_daily_cost_by_project(
        {"top_projects": projects[:3]},
        None,
        model_series={"dates": h_dates, "step_hours": 1, "resolution": "hourly", "keys": ["hydrogen"], "cost_layers": {"hydrogen": [1.0] * 6}},
        start_d="2026-12-07",
        end_d="2026-12-07",
        now_ep=now_ep,
    )
    assert h_res["cadence"] == "hourly" and h_res["step_hours"] == 1 and len(h_res["dates"]) == 6

    # Daily (<= 420 days stays daily) and Weekly (> 420 days daily bins auto-aggregated to weekly)
    d100_dates = [date.fromordinal(date(2026, 8, 1).toordinal() + i).isoformat() for i in range(100)]
    d100_res = pool_cost_series.build_daily_cost_by_project(
        {"top_projects": projects[:3]},
        None,
        model_series={"dates": d100_dates, "step_hours": 24, "resolution": "daily", "keys": ["hydrogen"], "cost_layers": {"hydrogen": [2.0] * 100}},
        start_d=d100_dates[0],
        end_d=d100_dates[-1],
        now_ep=now_ep,
    )
    assert d100_res["cadence"] == "daily" and d100_res["step_hours"] == 24 and len(d100_res["dates"]) == 100

    w_dates = [date.fromordinal(date(2025, 8, 1).toordinal() + i).isoformat() for i in range(450)]
    w_res = pool_cost_series.build_daily_cost_by_project(
        {"top_projects": projects[:3]},
        None,
        model_series={"dates": w_dates, "step_hours": 24, "resolution": "daily", "keys": ["hydrogen"], "cost_layers": {"hydrogen": [2.0] * 450}},
        start_d=w_dates[0],
        end_d=w_dates[-1],
        now_ep=now_ep,
    )
    assert w_res["cadence"] == "weekly" and w_res["step_hours"] == 168 and len(w_res["dates"]) < 450

    # attach_project_billing parity
    bundle = {
        "kpis": {"active_days": 2, "window_tokens": 80_000, "window_cost_usd": 456.0},
        "period": {"active_days": 2, "total_days": 30},
        "billing_comparison": {"effective_plan_cost_usd": 199.99, "credits_purchased_usd": 0.0, "api_metered_usd": 0.0, "est_api_retail_usd": 456.0, "est_api_only_usd": 456.0},
        "model_usage_vs_target": [{"model_key": "hydrogen", "label": "Gemini 4 Hydrogen", "actual_calls": 100, "est_tokens": 80_000, "est_cost_usd": 456.0, "pool_key": "google"}],
        "model_series": ms_daily,
        "subagent_list": [],
        "project_hierarchy": {"top_projects": projects, "other_projects": other_rollup},
    }
    project_billing.attach_project_billing(bundle, start_d=date(2026, 12, 6), end_d=date(2026, 12, 7), now_ep=now_ep)
    hb = bundle["home_billing"]
    dcp = hb["daily_cost_by_project"]
    assert dcp["cadence"] == "daily" and dcp["top_n"] == 10 and len(dcp["series"]) == 8
    assert dcp["other_series"] is None
    assert {r["project_id"] for r in hb["project_cost_rows"]} >= {s["project_id"] for s in dcp["series"]}


def test_v521_billing_daily_model_breakeven_tile4_and_projects_plot_table(tmp_path: Path) -> None:
    """Verify #1, #2, #3, #4, #7 on Billing view (Home + Scoped) in Node VM."""
    probe = r"""
const billView = seed("section", "v9BillingView");
billView.appendChild(elems.v9BillingKpiGrid);
const poolCard = seed("article", "v9BillingDailyPoolCard", billView);
poolCard.innerHTML = '<div class="v9-card-head"><div class="v9-analytics-bar-grp"><h2 id="v9DailyPoolTitle" class="v9-card-title">Daily Cost by Model</h2><span id="v9DailyPoolSub" class="v9-card-sub"></span></div></div><div id="v9DailyPoolCostChart" class="v9-echarts-host"></div><div id="v9DailyModelTableWrap"></div>';
Object.assign(elems, {
  v9DailyPoolTitle: poolCard.querySelector("#v9DailyPoolTitle"),
  v9DailyPoolSub: poolCard.querySelector("#v9DailyPoolSub"),
  v9DailyPoolCostChart: poolCard.querySelector("#v9DailyPoolCostChart"),
  v9DailyModelTableWrap: poolCard.querySelector("#v9DailyModelTableWrap"),
});
billView.appendChild(elems.v9BillingSecondaryPair);
elems.v9BillingSecondaryPair.appendChild(elems.v9BillingCard);
const billTitle = seed("h2", "v9BillingTitle", elems.v9BillingCard);
elems.v9BillingCard.appendChild(elems.v9BillingBody);
elems.v9BillingCard.appendChild(elems.v9BillingFoot);
billView.appendChild(elems.v9ClientBillingHost);

let diffCalls = 0;
V9.CatalogBanner = { openDiffModal() { diffCalls += 1; } };
const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
V9.state.bundle = homeB;
V9.Billing.renderBillingCard(homeB);
V9.BillingClient.render(homeB);

// 1. Daily Cost strictly By Model (Home)
const hasModeGroupHome = Boolean(document.getElementById("v9DailyCostModeGroup"));
const hasSetCostMode = typeof V9.BillingPoolChart.setCostChartMode === "function";
const dailyTitleHome = elems.v9DailyPoolTitle.textContent;
const activeSeam = String(V9.Charts?.readThemeTokens?.()?.barSeam || "").trim().toLowerCase();
const isSeamOk = (s) => {
  const bc = String(s.itemStyle?.borderColor || "").trim().toLowerCase();
  return s.itemStyle?.borderWidth === 1 && bc !== "transparent" && (bc === "#ffffff" || bc === "#0b1120" || (Boolean(activeSeam) && bc === activeSeam));
};
const homeModelOpt = V9.BillingPoolChart.buildDailyModelCostOption(homeB, { widthPx: 900 });
const homeChartBorderOk = Boolean(homeModelOpt && (homeModelOpt.series || []).length >= 1) && (homeModelOpt.series || []).filter((s) => s.type === "bar").every((s) => s.itemStyle?.borderRadius === 0);
const homeChartColors = Object.fromEntries((homeModelOpt?.series || []).filter((s) => s.type === "bar").map((s) => [s.name, s.itemStyle.color]));
const modelTbl = elems.v9DailyModelTableWrap.querySelector('table[data-v9-table="daily_cost_models"]');
const modelThs = modelTbl ? modelTbl.querySelectorAll("th").map((th) => th.textContent.replace(/\s+/g, " ").trim()) : [];
const modelBodyRows = modelTbl ? (modelTbl.querySelector("tbody")?.querySelectorAll(".v9-opp-row") || []).map((tr) => {
  const dot = tr.querySelector(".v9-opp-swatch, .v9-swatch-dot");
  const bg = (/background:\s*([^;"']+)/i.exec(dot?.getAttribute("style") || "") || [])[1] || "";
  return {
    name: tr.querySelector(".v9-opp-lbl, .v9-opp-lbl-full, .v9-cell-main")?.textContent?.trim() || "",
    dotBg: bg.trim(),
    hasBar: Boolean(tr.querySelector('.v9-tps-track, [data-caliper="1"], .v9-spk-track, .va-inline-bar')),
    cellsCount: tr.querySelectorAll("td").length,
  };
}) : [];
const poolOrderOk = poolCard.innerHTML.indexOf("v9DailyPoolCostChart") < poolCard.innerHTML.indexOf("v9DailyModelTableWrap");

// 2. Break-Even always open (4 tiers, no details)
const hasBreakEvenDetails = Boolean(elems.v9BillingBody.querySelector(".v9-plan-compare-details, details"));
const tierTbl = elems.v9BillingBody.querySelector('table[data-v9-table="billing_tiers"]');
const tierIds = tierTbl ? tierTbl.querySelectorAll("tr[data-tier-id]").map((tr) => tr.getAttribute("data-tier-id")) : [];

// 3. Tile 4 API Governance (clean KPI tile) & relocated #v9SettingsPriceBookBtn in #v9ProfileDrawer
const drawer = seed("dialog", "v9ProfileDrawer");
const settingsPriceBtn = seed("button", "v9SettingsPriceBookBtn", drawer);
settingsPriceBtn.textContent = "Price Book & Model Diff";
V9.ProfileDrawer.init({ skipSwitch: true });
const tile4 = elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="api_gov"]');
const hasBurnTile = Boolean(elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="burn"]'));
const tile4Bars = tile4 ? tile4.querySelectorAll('[role="progressbar"]').map((el) => el.getAttribute("aria-label")) : [];
const hasLegacyTile4PriceBtn = Boolean(tile4 && tile4.querySelector("#v9ApiPriceBookBtn"));
const hasSettingsPriceBtn = Boolean(drawer.querySelector("#v9SettingsPriceBookBtn"));
const hasEditBtn = Boolean(document.getElementById("v9ApiEditLimitsBtn") && elems.v9BillingKpiGrid.contains(document.getElementById("v9ApiEditLimitsBtn")));
settingsPriceBtn.click();

// 4. Home Projects Plot-Over-Table + Top-10 inline Other Projects rollup + swatch parity + zero inline repo tags
const projCard = elems.v9HomeProjectsCard || document.getElementById("v9HomeProjectsCard");
const projChartEl = projCard.querySelector("#v9ProjectCostOverTimeChart");
const projScrollEl = projCard.querySelector(".v9-bill-table-scroll");
const projChildIdxChart = projCard.children.indexOf(projChartEl);
const projChildIdxTable = projCard.children.indexOf(projScrollEl);
const rowsBeforeExpand = projCard.querySelectorAll("tr[data-bill-pid]").map((tr) => ({
  pid: tr.getAttribute("data-bill-pid"),
  dot: ((/background:\s*([^;"']+)/i.exec(tr.querySelector(".v9-swatch-dot")?.getAttribute("style") || "") || [])[1] || "").trim(),
}));
const hasDetachedExpandBtn = Boolean(projCard.querySelector("#v9ProjectsExpandBtn"));
const expBtnBefore = projCard.querySelector(".v9-proj-rollup-btn");
const expBtnInfoBefore = { text: expBtnBefore?.textContent || "", expanded: expBtnBefore?.getAttribute("aria-expanded") };
const hasInlineRepoTags = Boolean(projCard.querySelector(".v9-bill-provider-pill, .v9-repo-tag-quiet, [data-repo-provider]"));
const projOpt = V9.BillingProjectChart.buildProjectCostOption(homeB, null, { widthPx: 900 });
const projChartBorderOk = (projOpt?.series || []).every(isSeamOk);
const projColorMap = V9.BillingProjectChart.resolveProjectColorMap(homeB, null, 10);

expBtnBefore?.click();
const projCardExpanded = document.getElementById("v9HomeProjectsCard");
const rowsAfterExpand = projCardExpanded.querySelectorAll("tr[data-bill-pid]").length;
const expBtnAfter = projCardExpanded.querySelector(".v9-proj-rollup-btn");
const expBtnInfoAfter = { text: expBtnAfter?.textContent || "", expanded: expBtnAfter?.getAttribute("aria-expanded") };
expBtnAfter?.click();
const rowsAfterCollapse = document.getElementById("v9HomeProjectsCard").querySelectorAll("tr[data-bill-pid]").length;

// 1b. Scoped Daily Cost by Model table parity
const scopedB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");
V9.state.bundle = scopedB;
V9.BillingClient.render(scopedB);
const scopedModelTbl = elems.v9DailyModelTableWrap.querySelector('table[data-v9-table="daily_cost_models"]');
const scopedModelRows = scopedModelTbl ? (scopedModelTbl.querySelector("tbody")?.querySelectorAll(".v9-opp-row") || []).length : 0;
const scopedHasHomeCard = Boolean(elems.v9ClientBillingHost.querySelector("#v9HomeProjectsCard"));

console.log(JSON.stringify({
  hasModeGroupHome, hasSetCostMode, dailyTitleHome, homeChartBorderOk, homeChartColors,
  modelThs, modelBodyRows, poolOrderOk, hasBreakEvenDetails, tierIds,
  hasTile4: Boolean(tile4), hasBurnTile, tile4Bars, hasLegacyTile4PriceBtn, hasSettingsPriceBtn, hasEditBtn, diffCalls,
  projOrderOk: projChildIdxChart >= 0 && projChildIdxChart < projChildIdxTable,
  rowsBeforeExpand, hasDetachedExpandBtn, expBtnInfoBefore, hasInlineRepoTags, projChartBorderOk, projColorMap,
  rowsAfterExpand, expBtnInfoAfter, rowsAfterCollapse,
  scopedModelRows, scopedHasHomeCard,
}));
"""
    res = _run_cockpit_vm(tmp_path, "v521_layout_billing.cjs", probe, extra_files=[*LAYOUT_VM_FILES, "v9_period_grid.js", "v9_bidirectional_plot.js", "v9_opposing_caliper.js", "v9_profile_drawer.js"])
    assert not res["hasModeGroupHome"] and not res["hasSetCostMode"]
    assert res["dailyTitleHome"] == "Daily Workload & Cost by Model" and res["homeChartBorderOk"] and res["poolOrderOk"]
    assert len(res["modelThs"]) == 9 and "Model" in res["modelThs"][0] and "Tok / Step" in res["modelThs"][1]
    assert res["modelThs"][2:] == ["Tokens", "Steps", "Input", "Output", "Market Rate", "Direct API $", "Market Value"]
    assert len(res["modelBodyRows"]) >= 1 and all(r["dotBg"] and r["hasBar"] and r["cellsCount"] == 9 for r in res["modelBodyRows"])
    for r in res["modelBodyRows"]:
        if r["name"] in res["homeChartColors"]:
            assert r["dotBg"] == res["homeChartColors"][r["name"]]

    assert not res["hasBreakEvenDetails"]
    assert res["tierIds"] == ["google_ai_ultra_20x", "google_ai_ultra_5x", "google_ai_pro", "google_ai_plus"]

    assert res["hasTile4"] and not res["hasBurnTile"] and res["tile4Bars"] == []
    assert not res["hasLegacyTile4PriceBtn"] and res["hasSettingsPriceBtn"] and not res["hasEditBtn"] and res["diffCalls"] == 1

    assert res["projOrderOk"] and not res["hasInlineRepoTags"] and res["projChartBorderOk"]
    assert not res["hasDetachedExpandBtn"] and len(res["rowsBeforeExpand"]) == 10
    assert res["expBtnInfoBefore"]["expanded"] == "false" and "Other Projects (" in res["expBtnInfoBefore"]["text"]
    assert res["rowsAfterExpand"] > 10 and res["expBtnInfoAfter"]["expanded"] == "true" and "Other Projects (" in res["expBtnInfoAfter"]["text"]
    assert res["rowsAfterCollapse"] == 10
    for row in res["rowsBeforeExpand"]:
        if row["pid"] in res["projColorMap"]:
            assert row["dot"] == res["projColorMap"][row["pid"]]

    assert res["scopedModelRows"] >= 1 and not res["scopedHasHomeCard"]


def test_v521_analytics_zero_est_pure_pacers_zero_seams_and_repo_svg(tmp_path: Path) -> None:
    """Verify #4 (zero Est $ in Analytics live+demo), #5 (pure pacers), #7 (zero seams), #8 (repo SVG icon)."""
    probe = r"""
seed("div", "v9ModelPlotSub"); seed("div", "v9SubPlotSub"); seed("div", "v9ModelTableLegend"); seed("div", "v9SubagentTableLegend");
seed("div", "v9ProjFoot"); seed("div", "v9ProjPlotSub"); seed("div", "v9ErrorInsight", elems.v9ErrorsCard);
elems.v9ProjPlotTitle.appendChild(elems.v9ProjPlotLabel);
const mTbl = seed("table", ""); mTbl.setAttribute("data-v9-table", "models"); mTbl.appendChild(seed("thead", "v9ModelTableHead")); mTbl.appendChild(elems.v9ModelTableBody);
const sTbl = seed("table", ""); sTbl.setAttribute("data-v9-table", "subagents"); sTbl.appendChild(seed("thead", "v9SubagentTableHead")); sTbl.appendChild(elems.v9SubagentTableBody);

const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
const scopedB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");

// 4. Zero Est $ across Analytics tables (Home & Scoped Demo + Live-shaped bundle)
V9.state.bundle = homeB;
V9.WorkloadTables.renderModelSection(homeB);
V9.WorkloadTables.renderSubagentSection(homeB);
V9.ProjectView.renderTopProjectsTable(homeB);
const homeTablesHtml = mTbl.innerHTML + sTbl.innerHTML + elems.v9ProjTableWrap.innerHTML;
const homeTopRepoTags = elems.v9ProjTableWrap.querySelectorAll(".v9-bill-provider-pill, .v9-repo-tag-quiet, [data-repo-provider]").length;

V9.state.bundle = scopedB;
V9.WorkloadTables.renderModelSection(scopedB);
V9.WorkloadTables.renderSubagentSection(scopedB);
V9.ProjectView.renderProjectSessionsCard(scopedB);
const scopedTablesHtml = mTbl.innerHTML + sTbl.innerHTML + elems.v9ProjTableWrap.innerHTML;

// 5. Pure 5h & 7d Pacer plots (Home & Scoped)
V9.state.bundle = homeB;
V9.LiveQuota.render(homeB);
V9.LiveQuota.render(homeB); // verify syncExistingDom path too
const pacerHome = {
  chips: elems.v9LiveQuotaCard.querySelectorAll(".v9-pacer-exp-chip").length,
  bars: elems.v9LiveQuotaCard.querySelectorAll(".v9-pacer-bars, .v9-pacer-bar-row, .v9-pacer-track").length,
  status5h: Boolean(document.getElementById("v9PacerStatus5h")),
  status7d: Boolean(document.getElementById("v9PacerStatus7d")),
  titles: elems.v9LiveQuotaCard.querySelectorAll(".v9-pacer-title").map((h) => h.textContent.trim()),
};

// 7. 1px card-surface segment dividers in v9_charts.js & zero-stroke SVG bars in v9_errors_card.js
const seamTokens = V9.Charts.readThemeTokens();
const activeSeam = String(seamTokens?.barSeam || seamTokens?.surface || "").trim().toLowerCase();
const [mOpt, sOpt, pOpt] = V9.Charts.buildPrimaryDailyOptions(homeB, "steps", seamTokens, 900);
const [, , sessOpt] = V9.Charts.buildPrimaryDailyOptions(scopedB, "steps", seamTokens, 900);
const checkNoSeam = (opt) => (opt?.series || []).filter((s) => s.type === "bar").every((s) => {
  const bc = String(s.itemStyle?.borderColor || "").trim().toLowerCase();
  return s.itemStyle?.borderWidth === 1 && bc !== "transparent" && (bc === "#ffffff" || bc === "#0b1120" || (Boolean(activeSeam) && bc === activeSeam));
});
V9.ErrorsCard.render(homeB);
const errRects = elems.v9ErrorsCard.querySelectorAll(".v9-err-plot-bar");
const errRectsClean = errRects.length > 0 && errRects.every((r) => r.getAttribute("stroke") === "none" && r.getAttribute("stroke-width") === "0");
const errHasSeamVar = elems.v9ErrorsCard.innerHTML.includes("--v9-bar-seam");

// 8. #v9Row2RepoLink SVG icon (Home hidden vs GitHub scoped vs GitLab live scoped)
V9.CockpitNav.bindEvents({});
V9.state.soloProject = ""; V9.state.bundle = homeB; V9.CockpitNav.syncChrome({ view: "analytics" });
const repoHome = { hidden: elems.v9Row2RepoLink.classList.contains("hidden"), href: elems.v9Row2RepoLink.getAttribute("href") };

V9.CockpitNav.selectProjectScope("agy-nexus-mcp");
V9.state.bundle = scopedB; V9.CockpitNav.syncChrome({ view: "analytics" });
const ghSvg = elems.v9Row2RepoLink.querySelector("svg");
const repoGh = {
  hidden: elems.v9Row2RepoLink.classList.contains("hidden"),
  href: elems.v9Row2RepoLink.getAttribute("href"),
  provider: elems.v9Row2RepoLink.getAttribute("data-provider"),
  ariaLabel: elems.v9Row2RepoLink.getAttribute("aria-label"),
  text: elems.v9Row2RepoLink.textContent.trim(),
  svgW: ghSvg?.getAttribute("width"), svgH: ghSvg?.getAttribute("height"), svgAriaHidden: ghSvg?.getAttribute("aria-hidden"),
  hasPath: Boolean(ghSvg?.querySelector("path")?.getAttribute("d")),
};

// Live mode GitLab project
V9.state.demoMode = false;
V9.state.bundle = {
  project_hierarchy: { top_projects: [{ project_id: "gl-proj", project_name: "GitLab Repo", repo_provider: "gitlab", repo_url: "https://gitlab.example.com/team/gl-proj", window_steps: 10 }] },
  project_scope: { project_id: "gl-proj", project_name: "GitLab Repo", repo_provider: "gitlab", repo_url: "https://gitlab.example.com/team/gl-proj" },
};
V9.CockpitNav.selectProjectScope("gl-proj");
const glSvg = elems.v9Row2RepoLink.querySelector("svg");
const repoGl = {
  hidden: elems.v9Row2RepoLink.classList.contains("hidden"),
  href: elems.v9Row2RepoLink.getAttribute("href"),
  provider: elems.v9Row2RepoLink.getAttribute("data-provider"),
  ariaLabel: elems.v9Row2RepoLink.getAttribute("aria-label"),
  text: elems.v9Row2RepoLink.textContent.trim(),
  svgW: glSvg?.getAttribute("width"), svgH: glSvg?.getAttribute("height"), svgAriaHidden: glSvg?.getAttribute("aria-hidden"),
  hasPath: Boolean(glSvg?.querySelector("path")?.getAttribute("d")),
};

// 3b. Settings -> Budget & System: no Monthly API Pacer / 28d controls
const origCreate = document.createElement.bind(document);
const addAppend = (n) => {
  if (n && !n.append) n.append = (...args) => args.forEach((a) => n.appendChild(typeof a === "string" ? document.createTextNode(a) : addAppend(a)));
  return n;
};
document.createElement = (t) => addAppend(origCreate(t));
const sbForm = addAppend(seed("form", "v9SettingsBudgetForm"));
const sbPanel = addAppend(seed("div", "v9SettingsPanelBudget"));
sbPanel.appendChild(sbForm);
seed("input", "v9SettingsLimit5h", sbForm);
seed("input", "v9SettingsLimit7d", sbForm);
seed("div", "v9SettingsBudgetErr", sbForm);
seed("button", "v9SettingsBudgetSaveBtn", sbForm);
seed("span", "v9SettingsBudgetSaved", sbForm);
V9.Settings.syncUI({ skipPasskeys: true });
const settingsBudgetText = sbPanel.textContent;

console.log(JSON.stringify({
  homeTablesHtml, scopedTablesHtml, homeTopRepoTags,
  pacerHome,
  seamsOk: [checkNoSeam(mOpt), checkNoSeam(sOpt), checkNoSeam(pOpt), checkNoSeam(sessOpt)],
  errRectsClean, errHasSeamVar,
  repoHome, repoGh, repoGl, settingsBudgetText,
}));
"""
    res = _run_cockpit_vm(tmp_path, "v521_layout_analytics.cjs", probe, extra_files=LAYOUT_VM_FILES)
    for html_str in (res["homeTablesHtml"], res["scopedTablesHtml"]):
        assert "Est $" not in html_str and 'data-col="cost"' not in html_str and 'data-sort-key="cost"' not in html_str
    assert res["homeTopRepoTags"] == 0

    assert res["pacerHome"] == {
        "chips": 0, "bars": 0, "status5h": False, "status7d": False, "titles": ["5-Hour Pacer", "7-Day Pacer"],
    }

    assert res["seamsOk"] == [True, True, True, True]
    assert res["errRectsClean"] and not res["errHasSeamVar"]

    assert res["repoHome"] == {"hidden": True, "href": None}
    assert res["repoGh"] == {
        "hidden": False, "href": "https://github.com/FrankXLT/agy-nexus-mcp", "provider": "github",
        "ariaLabel": "Open GitHub repository", "text": "", "svgW": "16", "svgH": "16", "svgAriaHidden": "true", "hasPath": True,
    }
    assert res["repoGl"] == {
        "hidden": False, "href": "https://gitlab.example.com/team/gl-proj", "provider": "gitlab",
        "ariaLabel": "Open GitLab repository", "text": "", "svgW": "16", "svgH": "16", "svgAriaHidden": "true", "hasPath": True,
    }
    assert "Monthly API Pacer" not in res["settingsBudgetText"] and "28d" not in res["settingsBudgetText"]

    # Also verify CSS rules have zero stale pacer bar styles / zero !important
    lq_css = (V9_DIR / "v9_live_quota.css").read_text(encoding="utf-8")
    assert ".v9-pacer-bars" not in lq_css and ".v9-pacer-exp-chip" not in lq_css
    assert not re.search(r"!important", lq_css)
