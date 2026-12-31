#!/usr/bin/env python3
"""tests/test_v521_visual_reclamation.py — v5.2.1 5-Pillar Visual Reclamation Regression Suite."""
from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import re
import sys

import pytest

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
REPO_ROOT = TESTS_DIR.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from agy_nexus import fleet_index, pool_cost_series, project_billing, project_stats, telemetry_scanner, tier_billing, tools_ops, web_boot  # noqa: E402
from test_v520_cockpit_ui import PICTOGRAPH_RE, V9_DIR, WAVE2_VM_FILES, WEB_DIR, _run_cockpit_vm  # noqa: E402

RECLAMATION_VM_FILES = [
    "v9_ui_shared.js",
    "v9_pool_popover.js",
    *WAVE2_VM_FILES,
    "v9_charts.js", "v9_workload_tables.js", "v9_efficiency_card.js", "v9_errors_card.js",
    "v9_burndown.js", "v9_live_quota.js", "v9_billing_pool_chart.js", "v9_billing_project_chart.js", "v9_billing.js",
]

PALETTE_LIGHT_HEX = {
    "maritime": ("#B45309", "#D97706"), "fjord": ("#9A5B13", "#B87D2B"),
    "jade": ("#A16207", "#CA8A04"), "telemetry": ("#9E5800", "#D97706"),
}
PALETTE_DARK_HEX = {
    "maritime": ("#FBBF24", "#F59E0B"), "fjord": ("#E6B35A", "#D49B42"),
    "jade": ("#FACC15", "#F59E0B"), "telemetry": ("#F59E0B", "#E69F00"),
}


def _wcag_contrast(fg_hex: str, bg_hex: str) -> float:
    def _lum(hx: str) -> float:
        cs = [int(hx.lstrip("#")[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in cs]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    l1, l2 = _lum(fg_hex), _lum(bg_hex)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def _extract_css_block(css_text: str, marker: str) -> str:
    idx = css_text.find(marker)
    assert idx != -1, f"Missing CSS block marker: {marker}"
    open_b = css_text.find("{", idx)
    assert open_b != -1
    depth = 0
    for pos in range(open_b, len(css_text)):
        if css_text[pos] == "{":
            depth += 1
        elif css_text[pos] == "}":
            depth -= 1
            if depth == 0:
                return css_text[open_b + 1 : pos]
    raise AssertionError(f"Unclosed CSS block for {marker}")


def test_v521_static_palettes_html_and_line_budgets() -> None:
    """Verify 3-pool amber palette CSS, WCAG >= 3.0:1 contrast, 3+2+1 dots, HTML parity, & CSS caps."""
    pal_css = (V9_DIR / "v9_palettes.css").read_text(encoding="utf-8")
    assert "/* Unlayered accent" in pal_css
    layered_css, unlayered_css = pal_css.split("/* Unlayered accent", 1)
    for fname in ("v9_palettes.css", "v9_live_quota.css", "v9_burndown.js", "v9_budget_limits.js"):
        txt = (V9_DIR / fname).read_text(encoding="utf-8")
        assert "--tint-emerald-fg" not in txt, f"Forbidden --tint-emerald-fg green alias in {fname}"

    pal_blocks = {}
    for pal, (a1, a2) in PALETTE_LIGHT_HEX.items():
        for css_part in (layered_css, unlayered_css):
            blk = _extract_css_block(css_part, f'[data-palette="{pal}"]')
            assert f"--v9-api-1: {a1}" in blk and f"--v9-api-2: {a2}" in blk
            assert "--v9-pool-api: var(--v9-api-1)" in blk and "--v9-pool-api: var(--v9-g-3)" not in blk
        pal_blocks[pal] = _extract_css_block(layered_css, f'[data-palette="{pal}"]')
        for bg in ("#FFFFFF", "#EFECE5", "#E2E8F0"):
            assert _wcag_contrast(a1, bg) >= 3.0, f"{pal} {a1} failed >=3.0:1 on {bg}"
    for pal, (a1, a2) in PALETTE_DARK_HEX.items():
        for css_part in (layered_css, unlayered_css):
            blk = _extract_css_block(css_part, f'[data-theme="dark"][data-palette="{pal}"]')
            assert f"--v9-api-1: {a1}" in blk and f"--v9-api-2: {a2}" in blk
            assert "--v9-pool-api: var(--v9-api-1)" in blk and "--v9-pool-api: var(--v9-g-3)" not in blk

    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    root_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert v9_html == root_html and len(v9_html.splitlines()) <= 500
    assert "v9ProjModelBreakdownHost" not in v9_html and "Project Model Breakdown" not in v9_html
    kpi_idx = v9_html.find('id="v9BillingKpiGrid"')
    pool_idx = v9_html.find('id="v9BillingDailyPoolCard"')
    sec_idx = v9_html.find('id="v9BillingSecondaryPair"')
    assert 0 < kpi_idx < pool_idx < sec_idx, "#v9BillingDailyPoolCard must sit directly below #v9BillingKpiGrid"

    for pal in ("maritime", "fjord", "jade", "telemetry"):
        m = re.search(rf'<button[^>]*data-v9-palette="{pal}"[^>]*>(.*?)</button>', v9_html, re.DOTALL)
        assert m, f"Missing palette button for {pal}"
        dots_html = m.group(1)
        assert dots_html.count("v9-pal-dot\"") == 6, f"Expected 3+2+1=6 dots for {pal}"
        assert dots_html.count("v9-pal-dots-sep") == 2, f"Expected 2 separators (3+2+1) for {pal}"
        dot_hexes = re.findall(r'style="background:(#[0-9A-Fa-f]{6})"', dots_html)
        assert len(dot_hexes) == 6 and dot_hexes[5].upper() == PALETTE_LIGHT_HEX[pal][0]
        assert all(hx.upper() in pal_blocks[pal].upper() for hx in dot_hexes[:5])

    analytics_css = (V9_DIR / "v9_analytics.css").read_text(encoding="utf-8")
    billing_css = (V9_DIR / "v9_billing_client.css").read_text(encoding="utf-8")
    assert '[data-mult-ok="false"]' in analytics_css
    assert "@media (forced-colors: active)" in unlayered_css
    assert "@media (forced-colors: active)" in analytics_css and "@media (forced-colors: active)" in billing_css

    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert len(changelog.splitlines()) <= 450
    assert "#v9EfficiencyCard" not in changelog.split("## [5.2.0]")[0]
    assert len((REPO_ROOT / "src/agy_nexus/stats.py").read_text(encoding="utf-8").splitlines()) <= 450
    assert len((REPO_ROOT / "src/agy_nexus/project_stats.py").read_text(encoding="utf-8").splitlines()) <= 500
    assert len((V9_DIR / "v9_billing_pool_chart.js").read_text(encoding="utf-8").splitlines()) <= 500
    assert len((V9_DIR / "v9_billing_project_chart.js").read_text(encoding="utf-8").splitlines()) <= 500
    assert len((V9_DIR / "v9_state.js").read_text(encoding="utf-8").splitlines()) <= 200
    for path in sorted(V9_DIR.glob("*.js")) + sorted(V9_DIR.glob("*.css")):
        text = path.read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 500, f"{path.name} exceeds 500L"
        assert not PICTOGRAPH_RE.search(text), f"Pictograph/emoji found in {path.name}"
        if path.suffix == ".css":
            assert "!important" not in text, f"!important found in {path.name}"


def test_v521_node_role_colors_subagent_parity_and_mwg_tables(tmp_path: Path) -> None:
    """Verify V9.getRolePoolColor bindings, chart/table swatch parity across sorts, & MWG table ARIA."""
    probe = r"""
seed("div", "v9ModelPlotSub"); seed("div", "v9SubPlotSub"); seed("div", "v9SubagentTableLegend");
seed("div", "v9ModelTableLegend");
const mTbl = seed("table", ""); mTbl.setAttribute("data-v9-table", "models"); mTbl.tHead = seed("thead", "", mTbl); mTbl.appendChild(elems.v9ModelTableBody);
const sTbl = seed("table", ""); sTbl.setAttribute("data-v9-table", "subagents"); sTbl.tHead = seed("thead", "", sTbl); sTbl.appendChild(elems.v9SubagentTableBody);
V9.applyTheme("white");
const roleMap = {
  "gemini-surgeon": V9.getRolePoolColor("gemini-surgeon"),
  "gemini-specialist": V9.getRolePoolColor("gemini-specialist"),
  "repo-scout": V9.getRolePoolColor("repo-scout"),
  "test-auditor": V9.getRolePoolColor("test-auditor"),
  "primary-sentinel": V9.getRolePoolColor("primary-sentinel"),
  "secondary-sentinel": V9.getRolePoolColor("secondary-sentinel"),
  "partner-sentinel": V9.getRolePoolColor("partner-sentinel"),
  "partner-backup": V9.getRolePoolColor("partner-backup"),
  "partner-specialist": V9.getRolePoolColor("partner-specialist"),
  "lead-architect": V9.getRolePoolColor("lead-architect"),
  "swarm-orchestrator": V9.getRolePoolColor("swarm-orchestrator"),
  "unreg-custom": V9.getRolePoolColor({ role: "unreg-custom", is_registered: false }),
  "deprecated-role": V9.getRolePoolColor({ role: "old-agent", bound_model_key: "gemini_2_0_flash" }),
};
const roles = ["gemini-surgeon", "gemini-specialist", "repo-scout", "test-auditor", "primary-sentinel", "secondary-sentinel", "partner-specialist", "partner-backup"];
const b = V9.state.bundle;
b.subagent_series = {
  dates: ["2026-12-01", "2026-12-02", "2026-12-03"],
  keys: roles,
  layers: Object.fromEntries(roles.map((r, i) => [r, [10 + i, 20 + i, 30 + i]])),
};
b.subagent_list = roles.map((r, i) => ({
  role: r, runs: 5 + i, steps: 100 + i * 20, tokens: 50000 + i * 1000,
  steps_pct: 12.5, tokens_pct: 12.5, is_registered: true,
}));
const [, optSub] = V9.Charts.buildPrimaryDailyOptions(b, "steps", V9.Charts.readThemeTokens(), 900);
const chartCols = Object.fromEntries(optSub.series.map((s) => [s.name, s.itemStyle.color]));
const extractDotCols = () => {
  const out = {};
  elems.v9SubagentTableBody.querySelectorAll("tr[data-solo-key]").forEach((tr) => {
    const role = tr.getAttribute("data-solo-key");
    const dot = tr.querySelector(".v9-opp-swatch, .v9-swatch-dot");
    const m = /background:\s*([^;"']+)/i.exec(dot?.getAttribute("style") || "");
    if (role && m) out[role] = m[1].trim();
  });
  return out;
};
V9.WorkloadTables.renderSubagentSection(b);
const dotsDefault = extractDotCols();
V9.TableSort.setSort("subagents", "runs", "asc");
V9.WorkloadTables.renderSubagentSection(b);
const dotsSortedRuns = extractDotCols();
V9.TableSort.setSort("subagents", "name", "asc");
V9.WorkloadTables.renderSubagentSection(b);
const dotsSortedRole = extractDotCols();

b.model_usage_vs_target = [
  { model_key: "hydrogen", label: "Gemini 4 Hydrogen", actual_calls: 120, est_tokens: 400000, est_cost_usd: 12.5, actual_pct: 60, target_pct: 50, error_count: 3, error_rate_pct: 2.5 },
  { model_key: "carbon", label: "Gemini 4 Carbon", actual_calls: 80, est_tokens: 200000, est_cost_usd: 8.0, actual_pct: 40, target_pct: 50, error_count: 0, error_rate_pct: 0 },
];
const readModelSnapshot = () => ({
  ths: (mTbl.querySelector("thead") || mTbl).querySelectorAll("th").map((th) => {
    const btn = th.querySelector("button[data-sort-key]");
    return {
      col: th.getAttribute("data-col") || btn?.getAttribute("data-sort-key") || "",
      scope: th.getAttribute("scope"),
      ariaSort: th.getAttribute("aria-sort"),
      sortable: Boolean(th.querySelector("button")),
      label: th.textContent.trim(),
    };
  }),
  rows: elems.v9ModelTableBody.querySelectorAll("tr")
    .filter((tr) => !tr.classList.contains("v9-deprecated-summary-row") && !tr.classList.contains("v9-deprecated-child") && !tr.classList.contains("v9-opp-dep-row") && !tr.classList.contains("is-deprecated-child"))
    .map((tr) => {
      const tds = tr.querySelectorAll("td");
      const callsTd = tr.querySelector('td[data-col="calls"]') || tds[6];
      const errsTd = tr.querySelector('td[data-col="errors"]') || tds[7];
      const errPill = errsTd ? errsTd.querySelector(".v9-inline-err-pill") : null;
      return {
        key: tr.getAttribute("data-solo-key") || tr.getAttribute("data-solo-model") || "",
        tdColsCount: tds.length,
        callsTxt: callsTd ? callsTd.textContent.trim() : "",
        callsHasErrPill: Boolean(callsTd && callsTd.querySelector(".v9-inline-err-pill")),
        errTxt: errPill ? errPill.textContent.trim() : (errsTd ? errsTd.textContent.trim() : ""),
      };
    }),
});
V9.state.metric = "steps";
V9.WorkloadTables.renderModelSection(b);
const modSteps = readModelSnapshot();
V9.state.metric = "tokens";
V9.WorkloadTables.renderModelSection(b);
const modTokens = readModelSnapshot();
V9.state.metric = "steps";
const subThs = (sTbl.querySelector("thead") || sTbl).querySelectorAll("th").map((th) => ({ scope: th.getAttribute("scope"), ariaSort: th.getAttribute("aria-sort"), sortable: Boolean(th.querySelector("button")) }));
const modThs = modSteps.ths;
const modelRows = modSteps.rows;
console.log(JSON.stringify({ roleMap, chartCols, dotsDefault, dotsSortedRuns, dotsSortedRole, modelRows, subThs, modThs, modTokThs: modTokens.ths, modelTokRows: modTokens.rows }));
"""
    res = _run_cockpit_vm(tmp_path, "v521_colors.js", probe, extra_files=[*RECLAMATION_VM_FILES, "v9_opposing_caliper.js"])
    rm = res["roleMap"]
    assert rm["gemini-surgeon"] == "#0D9488"
    assert rm["repo-scout"] == "rgba(15, 23, 42, 0.16)"
    assert rm["test-auditor"] == "rgba(15, 23, 42, 0.24)"
    assert rm["gemini-specialist"] == "#1D4ED8"
    assert rm["secondary-sentinel"] == "#3B6998"
    assert rm["primary-sentinel"] == "#BE123C"
    assert rm["lead-architect"] == "#991B1B"
    assert rm["swarm-orchestrator"] == "#D9480F"
    assert rm["partner-specialist"] == "#0284C7"
    assert rm["partner-backup"] == "#5B7CFA"
    assert rm["partner-sentinel"] == "#4338CA"
    assert rm["unreg-custom"] == "rgba(15, 23, 42, 0.12)" and rm["deprecated-role"] == "rgba(15, 23, 42, 0.12)"
    for r in ("gemini-surgeon", "gemini-specialist", "repo-scout", "test-auditor", "primary-sentinel", "secondary-sentinel", "partner-specialist", "partner-backup"):
        assert rm[r] != "rgba(15, 23, 42, 0.12)"
        assert res["chartCols"][r] == rm[r]
        assert res["dotsDefault"][r] == rm[r]
        assert res["dotsSortedRuns"][r] == rm[r]
        assert res["dotsSortedRole"][r] == rm[r]
    expected_cols = ["label", "tok_per_step", "tokens", "steps", "tokens_pct", "steps_pct", "calls", "errors"]
    assert [th["col"] for th in res["modThs"]] == expected_cols
    assert res["modThs"][6]["label"] == "Calls" and res["modThs"][7]["label"] == "Errors"
    assert all(th["col"] not in ("delta", "pool", "rate", "cost") for th in res["modThs"])
    assert len(res["modelRows"]) == 2
    assert all(mr["tdColsCount"] == len(expected_cols) for mr in res["modelRows"])
    assert [th["col"] for th in res["modTokThs"]] == expected_cols
    assert all(mr["tdColsCount"] == len(expected_cols) for mr in res["modelTokRows"])
    by_mk = {mr["key"]: mr for mr in res["modelRows"]}
    assert by_mk["hydrogen"]["errTxt"] == "3" and by_mk["carbon"]["errTxt"] == "0"
    assert by_mk["hydrogen"]["callsTxt"] == "120" and by_mk["carbon"]["callsTxt"] == "80"
    assert not by_mk["hydrogen"]["callsHasErrPill"] and not by_mk["carbon"]["callsHasErrPill"]
    for ths in (res["subThs"], res["modThs"], res["modTokThs"]):
        assert all(th["scope"] == "col" for th in ths)
        assert sum(1 for th in ths if th["ariaSort"] in ("ascending", "descending")) == 1


def test_v521_scoped_dual_graphs_sessions_and_split_bars(tmp_path: Path) -> None:
    """Verify scoped dual Model+Subagent graphs (incl <=35d zero bins), standalone Project Sessions, & 3-pool splits."""
    probe = r"""
elems.v9ProjPlotTitle.appendChild(elems.v9ProjPlotLabel);
seed("div", "v9ProjFoot"); seed("div", "v9ProjPlotSub"); seed("button", "v9AnalyticsCopySessBtn", elems.v9ProjSessionCtrl);
const scoped = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");
V9.state.bundle = scoped;
const [mOpt, sOpt, pOpt] = V9.Charts.buildPrimaryDailyOptions(scoped, "steps", V9.Charts.readThemeTokens(), 920);
const zeroDates = Array.from({ length: 14 }, (_, i) => `2026-12-${String(i + 1).padStart(2, "0")}`);
const zeroScoped = JSON.parse(JSON.stringify(scoped));
zeroScoped.model_series = { dates: zeroDates.slice(), keys: ["hydrogen", "carbon"], layers: { hydrogen: zeroDates.map(() => 0), carbon: zeroDates.map(() => 0) } };
zeroScoped.subagent_series = { dates: zeroDates.slice(), keys: ["gemini-surgeon"], layers: { "gemini-surgeon": zeroDates.map(() => 0) } };
const [zmOpt, zsOpt] = V9.Charts.buildPrimaryDailyOptions(zeroScoped, "steps", V9.Charts.readThemeTokens(), 920);

V9.ProjectView.renderProjectSessionsCard(scoped);
const sessTitle = elems.v9ProjPlotLabel.textContent;
const sessHtml = elems.v9ProjTableWrap.innerHTML;
const sessThs = (elems.v9ProjTableWrap.querySelector("thead") || elems.v9ProjTableWrap).querySelectorAll("th").map((th) => ({ scope: th.getAttribute("scope"), ariaSort: th.getAttribute("aria-sort") }));

const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
V9.state.bundle = homeB;
const extractBg = (el) => {
  const m = /background:\s*([^;"']+)/i.exec(el?.getAttribute?.("style") || "");
  return m ? m[1].trim().toUpperCase() : "";
};
V9.ProjectView.renderTopProjectsTable(homeB);
const topProjCaliperBars = elems.v9ProjTableWrap.querySelectorAll('[data-caliper="1"]').length;
const topProjSplitBars = elems.v9ProjTableWrap.querySelectorAll(".v9-pool-split-bar, .v9-pool-seg, .v9-pool-cost-stack").length;
const topProjColorMatch = elems.v9ProjTableWrap.querySelectorAll("tr[data-proj-row]").map((tr) => {
  const pid = tr.getAttribute("data-proj-id") || "";
  const fillCol = extractBg(tr.querySelector(".v9-spk-fill"));
  const expCol = String(V9.UiShared.resolveProjectColor(homeB, pid) || "").trim().toUpperCase();
  return { pid, fillCol, expCol, ok: Boolean(fillCol && expCol && fillCol === expCol) };
});

seed("div", "v9SortStatus");
const billHost = elems.v9ClientBillingHost, origQs = billHost.querySelector.bind(billHost), origQsa = billHost.querySelectorAll.bind(billHost);
billHost.querySelector = (s) => {
  const ms = [...String(s).matchAll(/\[([^\]=]+)="([^"]*)"\]/g)];
  return ms.length > 1 ? (origQsa("button").find((b) => ms.every((m) => b.getAttribute(m[1]) === m[2])) || null) : origQs(s);
};
V9.BillingClient.render(homeB);
const billCaliperBars = billHost.querySelectorAll('[data-caliper="1"]').length;
const billSplitBars = billHost.querySelectorAll(".v9-pool-split-bar, .v9-pool-seg, .v9-pool-cost-stack").length;
const billColorMatch = billHost.querySelectorAll("tr[data-bill-pid]").map((tr) => {
  const pid = tr.getAttribute("data-bill-pid") || "";
  const fillCol = extractBg(tr.querySelector(".v9-spk-fill"));
  const expCol = String(V9.UiShared.resolveProjectColor(homeB, pid) || "").trim().toUpperCase();
  return { pid, fillCol, expCol, ok: Boolean(fillCol && expCol && fillCol === expCol) };
});
const preSortBtn = origQsa("button").find((b) => b.getAttribute("data-bill-key") === "project");
preSortBtn.click();
const sortActiveRebound = document.activeElement !== preSortBtn && document.activeElement?.tagName === "BUTTON";
const sortActiveKey = document.activeElement?.getAttribute?.("data-bill-key") || "";
const sortStatusText = elems.v9SortStatus.textContent;

console.log(JSON.stringify({
  scopedSubSeriesLen: (scoped.subagent_series?.keys || []).length,
  scopedSubListLen: (scoped.subagent_list || []).length,
  hasDailyCostByPool: Boolean(scoped.daily_cost_by_pool && scoped.daily_cost_by_pool.totals),
  hasPoolSplitsOnTop: (homeB.project_hierarchy?.top_projects || []).every((p) => p.google_pct != null && p.partner_pct != null && p.api_pct != null),
  mOptUnit: mOpt.yUnit, sOptUnit: sOpt.yUnit, pOptUnit: pOpt.yUnit,
  mDatesLen: mOpt.xAxis.data.length, sDatesLen: sOpt.xAxis.data.length,
  zmDatesLen: zmOpt.xAxis.data.length, zsDatesLen: zsOpt.xAxis.data.length,
  sessTitle, hasBrokenHost: sessHtml.includes("v9ProjModelBreakdownHost") || sessHtml.includes("Project Model Breakdown"),
  sessThs, topProjCaliperBars, topProjSplitBars, topProjColorMatch,
  billCaliperBars, billSplitBars, billColorMatch,
  sortActiveRebound, sortActiveKey, sortStatusText,
}));
"""
    res = _run_cockpit_vm(tmp_path, "v521_scoped.js", probe, extra_files=RECLAMATION_VM_FILES)
    assert res["scopedSubSeriesLen"] > 0 and res["scopedSubListLen"] > 0
    assert res["hasDailyCostByPool"] and res["hasPoolSplitsOnTop"]
    assert res["mOptUnit"] == "model_steps" and res["sOptUnit"] == "subagent_steps" and res["pOptUnit"] == "session_steps"
    assert res["mDatesLen"] > 0 and res["sDatesLen"] > 0
    assert res["zmDatesLen"] == 14 and res["zsDatesLen"] == 14
    assert res["sessTitle"] == "Project Sessions" and not res["hasBrokenHost"]
    assert res["sessThs"] and all(th["scope"] == "col" for th in res["sessThs"])
    assert any(th["ariaSort"] in ("ascending", "descending") for th in res["sessThs"])
    assert res["topProjCaliperBars"] > 0 and res["topProjSplitBars"] == 0
    assert res["topProjColorMatch"] and all(r["ok"] for r in res["topProjColorMatch"])
    assert res["billCaliperBars"] > 0 and res["billSplitBars"] == 0
    assert res["billColorMatch"] and all(r["ok"] for r in res["billColorMatch"])
    assert res["sortActiveRebound"] and res["sortActiveKey"] == "project"
    assert "Sorted by Project" in res["sortStatusText"] and "ascending" in res["sortStatusText"]


def test_v521_stat_strips_and_net_savings_reconciliation(tmp_path: Path) -> None:
    """Verify flattened stat strips, no resting active Tile 1, & exact cent reconciliation across Py + JS."""
    py_cmp = tier_billing.compute_tier_billing_comparison(
        180_000_000, 195_000_000, window_days=30, active_days=12, active_profile="ultra-20x",
        credits_purchased_usd=25.0, effective_plan_cost_usd=200.0, api_metered_usd=18.5,
    )
    py_bundle = {
        "kpis": {"active_days": 12, "window_tokens": 5_000_000, "window_cost_usd": 180.0},
        "period": {"active_days": 12, "total_days": 30},
        "billing_comparison": py_cmp,
        "model_usage_vs_target": [{"model_key": "hydrogen", "label": "Gemini 4 Hydrogen", "actual_calls": 100, "est_tokens": 5_000_000, "est_cost_usd": 180.0, "pool_key": "google"}],
        "subagent_list": [], "project_hierarchy": {"top_projects": []},
    }
    bg_bill = tmp_path / "bg_billing"
    bg_bill.mkdir(parents=True, exist_ok=True)
    ep_bill = datetime(2026, 12, 7, 10, 0, tzinfo=telemetry_scanner.DISPLAY_TZ).timestamp()
    (bg_bill / "gemini_api_budget.json").write_text(json.dumps({
        "version": 1, "limits_micros": {"5h": 5_000_000, "7d": 50_000_000}, "holds": [],
        "entries": [{"ts": ep_bill, "micros": 18_500_000, "model_key": "hydrogen"}],
    }), encoding="utf-8")
    project_billing.attach_project_billing(
        py_bundle, start_d=date(2026, 12, 1), end_d=date(2026, 12, 7),
        now_ep=datetime(2026, 12, 7, 12, tzinfo=telemetry_scanner.DISPLAY_TZ).timestamp(), bg_dir=bg_bill,
    )
    hb_sum = py_bundle["home_billing"]["summary"]
    expected_py_net = round(float(py_cmp["est_api_only_usd"]) - (200.0 + 25.0 + 18.5), 2)
    assert round(float(py_cmp["net_savings_usd"]), 2) == expected_py_net
    assert round(float(hb_sum["net_savings_usd"]), 2) == expected_py_net
    assert round(float(hb_sum["market_value_usd"]), 2) == round(float(py_cmp["market_value_usd"]), 2)

    probe = r"""
seed("div", "v9ErrorInsight", elems.v9ErrorsCard);
const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
V9.state.bundle = homeB;
V9.QuotaCards.renderFourTileSummaryStrip(homeB);
const homeTile1Active = elems.v9KpiGrid.querySelector('[data-tile="steps"]')?.getAttribute("data-active-metric");

const scoped = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");
V9.state.bundle = scoped;
V9.ProjectView.renderProjectKpis(scoped);
const scopedTile1Active = elems.v9KpiGrid.querySelector('[data-tile="steps"]')?.getAttribute("data-active-metric");
const scopedCards = elems.v9KpiGrid.querySelectorAll(".v9-kpi-card");
const scopedAllHeadPills = scopedCards.length === 4 && scopedCards.every((c) => Boolean(c.querySelector(".v9-kpi-head-pill")));

V9.EfficiencyCard.render(homeB);
const effEl = elems.v9EfficiencyCard.querySelector(".v9-eff-strip");
const hasEffStrip = Boolean(effEl && effEl.classList.contains("v9-stat-strip-4"));
V9.ErrorsCard.render(homeB);
const hasErrStrip = Boolean(elems.v9ErrorsCard.querySelector(".v9-err-stat-strip"));
V9.ApiBudget.render(homeB);
const hasGovStrip = Boolean(elems.v9ApiBudgetBody.querySelector(".v9-api-gov-strip"));
const hasGovFill = Boolean(elems.v9ApiBudgetBody.querySelector(".v9-api-gov-fill"));
const govNestedCards = elems.v9ApiBudgetBody.querySelectorAll(".va-kpi-gauge-card").length;

const pyBundle = __PY_BUNDLE__;
V9.state.bundle = pyBundle;
V9.Billing.renderBillingCard(pyBundle);
V9.BillingClient.render(pyBundle);
const hasStatusBar = Boolean(elems.v9BillingBody.querySelector(".v9-billing-status-bar"));
const hasCompareDetails = Boolean(elems.v9BillingBody.querySelector(".v9-plan-compare-details"));
const tierTbl = elems.v9BillingBody.querySelector('table[data-v9-table="billing_tiers"]');
const tierRowsCount = tierTbl ? tierTbl.querySelectorAll("tr[data-tier-id]").length : 0;
const hasDupSubgrid = Boolean(elems.v9BillingBody.querySelector(".v9-billing-kpis"));
const tile4Gov = elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="api_gov"]');
const tile4ThreeLines = Boolean(tile4Gov && tile4Gov.children.length === 3 && tile4Gov.querySelector(".v9-bill-kpi-head") && tile4Gov.querySelector(".v9-bill-kpi-val") && tile4Gov.querySelector(".v9-bill-kpi-sub"));
const tile4HasBars = Boolean(tile4Gov && (tile4Gov.querySelector(".v9-api-gov-bars") || tile4Gov.querySelector(".v9-api-gov-fill") || tile4Gov.querySelector('[role="progressbar"]')));
const tile4HasPriceBtn = Boolean(tile4Gov && tile4Gov.querySelector("#v9ApiPriceBookBtn"));
const tile4HasEditBtn = Boolean(elems.v9BillingKpiGrid.querySelector("#v9ApiEditLimitsBtn"));
const bmDef = V9.BillingMath.computeBillingModel(pyBundle);
const savCard = elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="savings"]');
const kpiNetTxt = savCard?.querySelector(".v9-bill-kpi-val")?.textContent || "";

V9.state.billingOverrides = { creditsPurchasedUsd: 50, effectivePlanCostUsd: 150, apiMeteredUsd: 10 };
V9.Billing.renderBillingCard(pyBundle);
V9.BillingClient.render(pyBundle);
const bmOvr = V9.BillingMath.computeBillingModel(pyBundle);
const ovrSavCard = elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="savings"]');
const ovrKpiNetTxt = ovrSavCard?.querySelector(".v9-bill-kpi-val")?.textContent || "";

V9.state.billingOverrides = { creditsPurchasedUsd: 0, effectivePlanCostUsd: 5000, apiMeteredUsd: 0 };
V9.Billing.renderBillingCard(pyBundle);
V9.BillingClient.render(pyBundle);
const bmZeroCred = V9.BillingMath.computeBillingModel(pyBundle).creditsPurchasedUsd;
const negSavPillEl = elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="savings"]')?.querySelector(".v9-bill-kpi-pill");
const negSavPill = negSavPillEl?.textContent || "", negSavMultOk = negSavPillEl?.getAttribute("data-mult-ok");
V9.state.billingOverrides = { creditsPurchasedUsd: null, effectivePlanCostUsd: 150, apiMeteredUsd: 10 };
const bmNullCred = V9.BillingMath.computeBillingModel(pyBundle).creditsPurchasedUsd;

console.log(JSON.stringify({
  homeTile1Active, scopedTile1Active, scopedAllHeadPills, hasEffStrip, hasErrStrip, hasGovStrip, hasGovFill, govNestedCards,
  hasStatusBar, hasCompareDetails, tierRowsCount, hasDupSubgrid, tile4ThreeLines, tile4HasBars, tile4HasPriceBtn, tile4HasEditBtn,
  bmDefNet: bmDef.netSavingsUsd, kpiNetTxt,
  bmOvrNet: bmOvr.netSavingsUsd, ovrKpiNetTxt,
  bmZeroCred, bmNullCred, negSavPill, negSavMultOk,
}));
""".replace("__PY_BUNDLE__", json.dumps(py_bundle))
    res = _run_cockpit_vm(tmp_path, "v521_strips.js", probe, extra_files=RECLAMATION_VM_FILES)
    assert res["homeTile1Active"] != "true" and res["scopedTile1Active"] != "true"
    assert res["scopedAllHeadPills"]
    assert res["hasEffStrip"] and res["hasErrStrip"] and res["hasGovStrip"] and res["hasGovFill"]
    assert res["govNestedCards"] == 0
    assert not res["hasStatusBar"] and not res["hasCompareDetails"] and res["tierRowsCount"] == 4 and not res["hasDupSubgrid"]
    assert res["tile4ThreeLines"] and not res["tile4HasBars"] and not res["tile4HasPriceBtn"] and not res["tile4HasEditBtn"]
    assert res["bmDefNet"] == expected_py_net
    exp_str = f"-${abs(expected_py_net):.2f}" if expected_py_net < 0 else f"+${expected_py_net:.2f}"
    assert exp_str in res["kpiNetTxt"]
    expected_ovr = round(float(py_cmp["est_api_only_usd"]) - float(py_cmp["api_metered_usd"]) + 10.0 - (150.0 + 50.0 + 10.0), 2)
    assert res["bmOvrNet"] == expected_ovr
    ovr_str = f"-${abs(expected_ovr):.2f}" if expected_ovr < 0 else f"+${expected_ovr:.2f}"
    assert ovr_str in res["ovrKpiNetTxt"]
    assert res["bmZeroCred"] == 0 and res["bmNullCred"] == 25.0
    assert "over Market" in res["negSavPill"] and "% saved" not in res["negSavPill"]
    assert res["negSavMultOk"] == "false"


def test_v521_pacer_errors_handshakes_and_daily_pool_cost(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Pacer track bars, G·P·API pill, errors plot chrome, handshake drops, & daily_cost_by_pool."""
    bg_dir = tmp_path / "bg_wire"
    bg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(telemetry_scanner, "WIRE_TELEMETRY_RING", [])
    telemetry_scanner.record_wire_telemetry({"rpc": "prompts/list", "tool": "[rpc:prompts/list]", "bytes": 400, "ms": 4}, bg_dir=bg_dir)
    telemetry_scanner.record_wire_telemetry({"rpc": "tools/call", "tool": "ping", "bytes": 120, "ms": 2}, bg_dir=bg_dir)
    telemetry_scanner.record_wire_telemetry({"rpc": "tools/call", "tool": "get_nexus_stats", "bytes": 2400, "ms": 18}, bg_dir=bg_dir)
    wt_sum = telemetry_scanner.get_wire_telemetry_summary(bg_dir, limit=25)
    assert len(wt_sum["recent_calls"]) == 1 and wt_sum["recent_calls"][0]["tool"] == "get_nexus_stats"
    wt_fast = fleet_index._wire_telemetry_fast(bg_dir, tmp_path, allow_stale=True)
    assert len(wt_fast["recent_calls"]) == 1 and wt_fast["recent_calls"][0]["tool"] == "get_nexus_stats"

    tools_ops_src = (REPO_ROOT / "src/agy_nexus/tools_ops.py").read_text(encoding="utf-8")
    drop_match = re.search(r"drop_keys\s*=\s*(\{[^}]+\})", tools_ops_src)
    assert drop_match, "Missing compact stats drop_keys set in tools_ops.py"
    for dk in ('"wire_telemetry"', '"daily_cost_by_pool"', '"home_billing"', '"project_billing"', '"model_rate_card"'):
        assert dk in drop_match.group(1), f"{dk} missing from compact stats drop_keys"

    tz = pool_cost_series.DISPLAY_TZ
    now_ep = datetime(2026, 12, 7, 14, 0, tzinfo=tz).timestamp()
    entries = [
        {"ts": datetime(2026, 12, 7, 10, 0, tzinfo=tz).timestamp(), "micros": 1_500_000, "project_id": "proj-a"},
        {"ts": datetime(2026, 12, 7, 10, 30, tzinfo=tz).timestamp(), "micros": 250_000, "project_id": "raw-pid-x", "workspace": "/code/worktrees/proj-a/wt1"},
        {"ts": datetime(2026, 12, 7, 11, 0, tzinfo=tz).timestamp(), "micros": 500_000, "project_id": "proj-b"},
    ]
    ms_daily = {"dates": ["2026-12-06", "2026-12-07"], "keys": ["hydrogen", "claude_sonnet_5_5"], "cost_layers": {"hydrogen": [4.0, 6.0], "claude_sonnet_5_5": [2.0, 3.0]}}
    d_home = pool_cost_series.build_daily_cost_by_pool(ms_daily, [], start_d="2026-12-06", end_d="2026-12-07", now_ep=now_ep, direct_api_entries=entries)
    d_scoped = pool_cost_series.build_daily_cost_by_pool(ms_daily, [], start_d="2026-12-06", end_d="2026-12-07", now_ep=now_ep, project_id="proj-a", direct_api_entries=entries)
    d_alias = pool_cost_series.build_daily_cost_by_pool(ms_daily, [], start_d="2026-12-06", end_d="2026-12-07", now_ep=now_ep, project_id="target-diff-pid", project_aliases=("proj-a",), direct_api_entries=entries)
    d_hourly = pool_cost_series.build_daily_cost_by_pool({"dates": ["2026-12-07 10:00", "2026-12-07 11:00"], "keys": ["hydrogen"], "cost_layers": {"hydrogen": [1.0, 2.0]}}, [], start_d="2026-12-07", end_d="2026-12-07", now_ep=now_ep, direct_api_entries=entries)
    d_weekly = pool_cost_series.build_daily_cost_by_pool({"resolution": "weekly", "step_hours": 168, "dates": ["2026-11-23", "2026-11-30", "2026-12-07"], "keys": ["hydrogen"], "cost_layers": {"hydrogen": [1.0, 2.0, 3.0]}}, [], start_d="2026-11-23", end_d="2026-12-07", now_ep=now_ep, direct_api_entries=entries)
    assert d_home["resolution"] == "daily" and d_home["totals"]["api"] == 2.25
    assert d_scoped["totals"]["api"] == 1.75 and d_alias["totals"]["api"] == 1.75
    assert d_hourly["resolution"] == "hourly" and d_weekly["resolution"] == "weekly"

    boot = web_boot.build_boot_summary_payload(data_dir=tmp_path, bg_dir=tmp_path, warm_bundle={
        "kpis": {"window_steps": 10, "window_tokens": 1000, "window_cost_usd": 1.0, "total_conversations": 1, "active_days": 1},
        "error_summary": {"total_errors": 0, "by_category": [], "canceled_interrupted": {"total": 0}},
        "quota_and_pools": {"pools": {"google": {"bucket_5h": {"remaining_pct": 90.0}, "bucket_weekly": {"remaining_pct": 95.0}}, "claude": {"bucket_5h": {"remaining_pct": 88.0}, "bucket_weekly": {"remaining_pct": 92.0}}}},
        "gemini_api_budget": {"configured": True, "state": "OK", "windows": {"5h": {"headroom_pct": 72.4}, "7d": {"limit_usd": 100.0, "spent_usd": 45.0}}},
    })
    assert boot["quota_summary"]["api_5h_rem"] == 72.4 and boot["quota_summary"]["api_7d_rem"] == 55.0 and boot["quota_summary"]["api_rem_pct"] == 55.0

    probe = r"""
seed("div", "v9ErrorInsight", elems.v9ErrorsCard);
seed("div", "v9WireSub"); seed("div", "v9WireCallsHost");
const wDrawer = seed("details", "v9WireCallsDrawer"); seed("summary", "", wDrawer);
const billView = seed("section", "v9BillingView");
billView.appendChild(elems.v9BillingKpiGrid);
const poolCard = seed("article", "v9BillingDailyPoolCard", billView);
seed("h2", "v9DailyPoolTitle", poolCard); seed("div", "v9DailyPoolSub", poolCard); seed("div", "v9DailyPoolLegend", poolCard); seed("div", "v9DailyPoolCostChart", poolCard);
billView.appendChild(elems.v9BillingSecondaryPair);

const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
V9.state.bundle = homeB;
V9.LiveQuota.render(homeB);
const hasPacerStatus5h = Boolean(document.getElementById("v9PacerStatus5h"));
const hasPacerStatus7d = Boolean(document.getElementById("v9PacerStatus7d"));
const pacerBarsCount = elems.v9LiveQuotaCard.querySelectorAll(".v9-pacer-bars, .v9-pacer-bar-row, .v9-pacer-track").length;
const pacerExpChipCount = elems.v9LiveQuotaCard.querySelectorAll(".v9-pacer-exp-chip").length;
const pacerPanels = elems.v9LiveQuotaCard.querySelectorAll(".v9-pacer-panel").map((p) => p.getAttribute("data-pacer-win"));

const scoped = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");
const scopedPillHtml = V9.LiveQuota.renderScopedPacerHtml(scoped);
scoped.gemini_api_budget = { state: "OK", configured: true, windows: { "5h": { limit_usd: 5.0, spent_usd: 0.0, headroom_usd: 5.0 }, "7d": { limit_usd: 20.0, spent_usd: 1.11, headroom_usd: 18.89 } } };
V9.state.bundle = scoped;
V9.state.soloProject = scoped.project_scope?.project_id || "agy-nexus-mcp";
V9.CockpitNav.syncChrome({ view: "analytics" });
const navPoolText = elems.v9PoolJumpBtn.textContent;
V9.state.soloProject = "";
V9.state.bundle = homeB;

V9.ErrorsCard.render(homeB);
const errWrap = Boolean(elems.v9ErrorsCard.querySelector(".v9-err-plot-wrap"));
const errYticks = elems.v9ErrorsCard.querySelectorAll(".v9-err-plot-ytick").length;
const errGrids = elems.v9ErrorsCard.querySelectorAll(".v9-err-plot-grid").length;
const errXlabels = elems.v9ErrorsCard.querySelectorAll(".v9-err-plot-xlabel").length;
const errBarSeam = elems.v9ErrorsCard.innerHTML.includes("--v9-bar-seam");
const errStrokeNone = elems.v9ErrorsCard.innerHTML.includes('stroke="none" stroke-width="0"');

const hsBundle = JSON.parse(JSON.stringify(homeB));
hsBundle.wire_telemetry = {
  total_recorded_calls: 1, avg_kb: 2.1, max_kb: 2.1, budget_compliance_pct: 100, by_product: {}, protocol_handshakes: {},
  recent_calls: [
    { ts: "2026-12-07T12:00:00Z", rpc: "prompts/list", tool: "[rpc:prompts/list]", kb: 0.4, duration_ms: 3 },
    { ts: "2026-12-07T12:00:01Z", rpc: "tools/call", tool: "ping", kb: 0.1, duration_ms: 1 },
    { ts: "2026-12-07T12:00:02Z", rpc: "tools/call", tool: "get_nexus_stats", kb: 2.1, duration_ms: 15 },
  ],
};
V9.Analytics.renderWireSection(hsBundle);
const wireRows = (elems.v9WireCallsHost.querySelector("tbody") || elems.v9WireCallsHost).querySelectorAll("tr").map((tr) => tr.textContent);

const poolOpt = V9.BillingPoolChart.renderDailyPoolCostChart(homeB);
const modelSeriesNames = (poolOpt?.series || []).filter((s) => s.type === "bar").map((s) => s.name);
const poolBidirRoles = [...new Set((poolOpt?.series || []).map((s) => s._bidirRole).filter(Boolean))];
const dailyPoolTitle = elems.v9DailyPoolTitle?.textContent || "";
const dailyPoolSub = elems.v9DailyPoolSub?.textContent || "";
const hasModeGroup = Boolean(document.getElementById("v9DailyCostModeGroup"));
const hasSetCostChartMode = typeof V9.BillingPoolChart.setCostChartMode === "function";
const legendHiddenEmpty = Boolean(elems.v9DailyPoolLegend.hidden && elems.v9DailyPoolLegend.innerHTML === "");
const modelTbl = poolCard.querySelector('table[data-v9-table="daily_cost_models"]');
const modelTableRowsCount = modelTbl ? (modelTbl.querySelector("tbody")?.querySelectorAll("tr") || []).length : 0;
const billChildren = billView.children.map((c) => c.id);
const d10 = Array.from({ length: 10 }, (_, i) => `2026-12-${String(i + 1).padStart(2, "0")}`);
const s10 = { model_series: { dates: d10, keys: ["hydrogen", "carbon"], cost_layers: { hydrogen: d10.map(() => 2), carbon: d10.map(() => 1) } } };
const barStyleSnap = (opt) => (opt?.series || []).filter((s) => s.type === "bar").map((s) => ({ role: s._bidirRole, br: s.itemStyle?.borderRadius, bw: s.itemStyle?.borderWidth ?? 0 }));
const bw900 = barStyleSnap(V9.BillingPoolChart.buildDailyModelCostOption(s10, { widthPx: 900 }));
const bw390 = barStyleSnap(V9.BillingPoolChart.buildDailyModelCostOption(s10, { widthPx: 390 }));
const d60 = Array.from({ length: 60 }, (_, i) => `2026-10-${String(i + 1).padStart(2, "0")}`);
const bw60d = barStyleSnap(V9.BillingPoolChart.buildDailyModelCostOption({ model_series: { dates: d60, keys: ["hydrogen", "carbon"], cost_layers: { hydrogen: d60.map(() => 1), carbon: d60.map(() => 0.5) } } }, { widthPx: 900 }));

console.log(JSON.stringify({
  hasPacerStatus5h, hasPacerStatus7d, pacerBarsCount, pacerExpChipCount, pacerPanels, scopedPillHtml, navPoolText,
  errWrap, errYticks, errGrids, errXlabels, errBarSeam, errStrokeNone, wireRows, modelSeriesNames, poolBidirRoles, billChildren,
  dailyPoolTitle, dailyPoolSub, hasModeGroup, hasSetCostChartMode, legendHiddenEmpty, modelTableRowsCount,
  bw900, bw390, bw60d,
}));
"""
    res = _run_cockpit_vm(tmp_path, "v521_p4.js", probe, extra_files=[*RECLAMATION_VM_FILES, "v9_period_grid.js", "v9_bidirectional_plot.js", "v9_opposing_caliper.js"])
    assert not res["hasPacerStatus5h"] and not res["hasPacerStatus7d"]
    assert res["pacerBarsCount"] == 0 and res["pacerExpChipCount"] == 0 and res["pacerPanels"] == ["5h", "7d"]
    assert all(lbl in res["scopedPillHtml"] for lbl in ("Gemini Pool", "Partner Pool", "Metered API"))
    assert all(bad not in res["scopedPillHtml"] for bad in ("%", "$", "5h"))
    assert "Gemini " in res["navPoolText"] and "Partner " in res["navPoolText"] and ("API " in res["navPoolText"] or "Cap" in res["navPoolText"])
    assert res["errWrap"] and res["errYticks"] == 3 and res["errGrids"] == 4 and res["errXlabels"] >= 2 and not res["errBarSeam"] and res["errStrokeNone"]
    assert len(res["wireRows"]) == 1 and "get_nexus_stats" in res["wireRows"][0]
    assert len(res["modelSeriesNames"]) >= 1 and "tokens" in res["poolBidirRoles"] and "steps" in res["poolBidirRoles"]
    assert res["dailyPoolTitle"] == "Daily Workload & Cost by Model" and "Daily" in res["dailyPoolSub"]
    assert not res["hasModeGroup"] and not res["hasSetCostChartMode"] and res["legendHiddenEmpty"] and res["modelTableRowsCount"] >= 1
    assert res["billChildren"].index("v9BillingDailyPoolCard") > res["billChildren"].index("v9BillingKpiGrid")
    for bws in (res["bw900"], res["bw390"], res["bw60d"]):
        assert len(bws) == 4 and all(b["br"] == 0 and b["bw"] == 0 for b in bws)
