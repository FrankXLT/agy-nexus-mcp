#!/usr/bin/env python3
"""tests/test_v521_ui_lock_contract.py — Wave-0 v5.2.1 Declarative UI_LOCK & Math Invariants Suite."""
from __future__ import annotations

from datetime import datetime
import html
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from typing import Any

import pytest

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
REPO_ROOT = TESTS_DIR.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from agy_nexus import config as cfg, stats, stats_series, telemetry_scanner  # noqa: E402
from test_v520_cockpit_ui import VM_FILES, V9_DIR, WEB_DIR, _NODE_HARNESS, _descendant_ids, _find_by_id, _node_text, _parse_html, _walk_nodes  # noqa: E402
from test_v521_layout_corrections import LAYOUT_VM_FILES  # noqa: E402

UI_LOCK: dict[str, Any] = json.loads((TESTS_DIR / "ui_lock_5_2_1.json").read_text(encoding="utf-8"))


def _norm_hdr(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _resolve_vm_paths(extra_files: list[str] | None = None, *, include_app: bool = False) -> list[str]:
    ordered = [*VM_FILES, *LAYOUT_VM_FILES, "v9_heatmap.js", "v9_about_modal.js"]
    for opt in ("v9_ui_shared.js", "v9_profile_drawer.js", "v9_analytics_state.js", "v9_period_grid.js", "v9_bidirectional_plot.js", "v9_opposing_caliper.js", "v9_cadence_linear.js"):
        if (V9_DIR / opt).is_file() and opt not in ordered:
            idx = ordered.index("v9_charts.js") if "v9_charts.js" in ordered and opt in ("v9_bidirectional_plot.js", "v9_opposing_caliper.js", "v9_cadence_linear.js", "v9_analytics_state.js", "v9_period_grid.js") else 1
            ordered.insert(idx, opt)
    for f in (extra_files or ()):
        if f not in ordered:
            ordered.append(f)
    if include_app and "v9_app.js" not in ordered:
        ordered.append("v9_app.js")
    seen, out = set(), [str(WEB_DIR / "demo_snapshot.js")]
    for f in ordered:
        if f not in seen and (V9_DIR / f).is_file():
            seen.add(f)
            out.append(str(V9_DIR / f))
    return out


def _run_lock_vm(
    tmp_path: Path,
    name: str,
    test_body: str,
    *,
    extra_files: list[str] | None = None,
    include_app: bool = False,
) -> dict[str, Any]:
    load_paths = _resolve_vm_paths(extra_files=extra_files, include_app=include_app)
    preamble = r"""
const window = ctx, scrollCalls = [];
ctx.scrollTo = (x, y) => scrollCalls.push([x, y]);
ctx.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
ctx.HTMLDialogElement = function() {};
ctx.HTMLDialogElement.prototype = { showModal() { this.open = true; }, close() { this.open = false; } };
ctx.fetch = async () => ({ ok: false, status: 404, json: async () => ({}) });
docEl.scrollTop = 0;
const seedAnalyticsAndBilling = () => {
  const av = seed("section", "v9AnalyticsView"), bv = seed("section", "v9BillingView");
  av.appendChild(elems.v9KpiGrid); av.appendChild(seed("section", "v9HeatSection", av));
  av.appendChild(elems.v9LiveQuotaCard);
  const ds = seed("div", "v9DailyStack", av);
  const mc = seed("article", "v9ModelCard", ds), sc = seed("article", "v9SubCard", ds), pc = seed("article", "v9ProjCard", ds);
  seed("div", "v9ModelPlotSub", mc); seed("div", "v9ModelTableLegend", mc);
  const mTbl = seed("table", "", mc, { "data-v9-table": "models" }); mTbl.tHead = seed("thead", "v9ModelTableHead", mTbl); mTbl.appendChild(elems.v9ModelTableBody);
  seed("div", "v9SubPlotSub", sc); seed("div", "v9SubagentTableLegend", sc);
  const sTbl = seed("table", "", sc, { "data-v9-table": "subagents" }); sTbl.tHead = seed("thead", "v9SubagentTableHead", sTbl); sTbl.appendChild(elems.v9SubagentTableBody);
  pc.appendChild(elems.v9ProjPlotTitle); elems.v9ProjPlotTitle.appendChild(elems.v9ProjPlotLabel);
  seed("div", "v9ProjPlotSub", pc); pc.appendChild(elems.v9ProjTableWrap); seed("div", "v9ProjFoot", pc);
  const wc = seed("article", "v9WireCard", av);
  seed("div", "v9WireSub", wc); seed("div", "v9WireScatterWrap", wc); wc.appendChild(elems.v9WireClientHost);
  const wd = seed("details", "v9WireCallsDrawer", wc); seed("summary", "", wd).textContent = "Recent MCP Wire Calls"; seed("div", "v9WireCallsHost", wd);
  av.appendChild(elems.v9ErrorsCard); seed("div", "v9ErrorInsight", elems.v9ErrorsCard); av.appendChild(elems.v9EfficiencyCard);
  bv.appendChild(elems.v9BillingKpiGrid);
  const poolCard = seed("article", "v9BillingDailyPoolCard", bv);
  poolCard.innerHTML = '<div class="v9-card-head"><h2 id="v9DailyPoolTitle">Daily Cost by Model</h2><span id="v9DailyPoolSub"></span></div><div id="v9DailyPoolCostChart"></div><div id="v9DailyModelTableWrap"></div>';
  Object.assign(elems, { v9DailyPoolTitle: poolCard.querySelector("#v9DailyPoolTitle"), v9DailyPoolSub: poolCard.querySelector("#v9DailyPoolSub"), v9DailyPoolCostChart: poolCard.querySelector("#v9DailyPoolCostChart"), v9DailyModelTableWrap: poolCard.querySelector("#v9DailyModelTableWrap") });
  bv.appendChild(elems.v9BillingSecondaryPair); elems.v9BillingSecondaryPair.appendChild(elems.v9BillingCard);
  seed("h2", "v9BillingTitle", elems.v9BillingCard); elems.v9BillingCard.appendChild(elems.v9BillingBody); elems.v9BillingCard.appendChild(elems.v9BillingFoot);
  bv.appendChild(elems.v9ClientBillingHost); seed("section", "v9HandoffsView"); seed("section", "v9RelaysView");
};
"""
    script = (
        _NODE_HARNESS + preamble
        + f"\n{json.dumps(load_paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9; V9.state.demoMode = true; seedAnalyticsAndBilling();\n"
        + "V9.state.bundle = V9.DemoAdapter.getDemoStatsBundle('month', 'to_date', 0);\n"
        + "V9.state.wsTree = V9.DemoAdapter.getDemoWorkspaceTree();\n" + test_body
    )
    probe = tmp_path / name
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"VM {name} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_ui_lock_cat1_chrome_drawer_and_card_order() -> None:
    """Enforce Topbar/ProfileDrawer consolidation, relocated Health drawer, card order, and Row 2 chrome."""
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert v9_html == (WEB_DIR / "index.html").read_text(encoding="utf-8")
    tree = _parse_html(v9_html)
    ch = UI_LOCK["chrome"]

    top_ids = _descendant_ids(_find_by_id(tree, ch["topbar_id"]))
    for fid in ch["topbar_forbidden_ids"]:
        assert fid not in top_ids, f"#{fid} must NOT live inside #{ch['topbar_id']}"
    for rid in ch["topbar_required_ids"]:
        assert rid in top_ids, f"#{rid} missing inside #{ch['topbar_id']}"

    drawer = _find_by_id(tree, ch["profile_drawer_id"])
    drawer_ids = _descendant_ids(drawer)
    for rid in ch["profile_drawer_required_ids"]:
        assert rid in drawer_ids, f"#{rid} missing inside #{ch['profile_drawer_id']}"
    drawer_txt = _node_text(drawer).lower()
    assert "user profile" in drawer_txt, "Profile drawer must display 'User Profile' (Item 17)"
    assert not re.search(r"\boperator\b", drawer_txt), f"Forbidden visible 'operator' text in #v9ProfileDrawer: {drawer_txt!r}"
    budget_txt = _node_text(_find_by_id(drawer, "v9SettingsPanelBudget")).lower()
    for bad in ch["profile_drawer_forbidden_budget_text"]:
        assert bad.lower() not in budget_txt, f"Forbidden budget text {bad!r} in #v9SettingsPanelBudget"

    assert ch["health_drawer_id"] not in _descendant_ids(_find_by_id(tree, ch["analytics_view_id"]))
    for key in ("analytics_ordered_card_ids", "daily_stack_ordered_ids", "billing_ordered_ids"):
        pos = [v9_html.index(f'id="{cid}"') for cid in ch[key]]
        assert pos == sorted(pos), f"DOM order mismatch for {key}: {ch[key]}"
    assert ch["billing_secondary_child_id"] in _descendant_ids(_find_by_id(tree, "v9BillingSecondaryPair"))

    p_btn, p_lbl = _find_by_id(tree, ch["period_trigger_id"]), _find_by_id(tree, ch["period_trigger_label_id"])
    assert any(n["tag"] == "svg" and "v9-caret-down" not in n["attrs"].get("class", "") for n in _walk_nodes(p_btn))
    for n in (p_btn, p_lbl):
        assert not set(n["attrs"].get("class", "").split()).intersection(ch["period_trigger_forbidden_classes"])

    if ch.get("metric_group_id"):
        metric_grp = _find_by_id(tree, ch["metric_group_id"])
        short_txts = [_node_text(n).lower() for n in _walk_nodes(metric_grp) if "v9-metric-short" in n["attrs"].get("class", "").split()]
        for bad_s in ch["metric_group_forbidden_short_texts"]:
            assert bad_s not in short_txts
    else:
        assert "v9MetricGroup" not in _descendant_ids(tree), "#v9MetricGroup retired in v5.6.4 must be absent"
        assert "v9PeriodControlGroup" in _descendant_ids(_find_by_id(tree, "v9Row2Bar"))


def test_ui_lock_cat1_runtime_tiles_and_scroll_lock(tmp_path: Path) -> None:
    """Enforce Tile 4 removals, scoped billing declutter, Home Projects card host, and zero scroll reset."""
    probe = r"""
const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
const scopedB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");
V9.QuotaCards.renderFourTileSummaryStrip(homeB, "steps");
const tile4 = document.getElementById("v9UseInIdeCard");
const anTile4 = { exists: Boolean(tile4), hasLaunchBtn: Boolean(tile4?.querySelector("#v9UseInIdeBtn")), text: tile4?.textContent || "" };
V9.state.bundle = homeB;
V9.BillingClient.render(homeB);
const billTile4 = elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="api_gov"]');
const homeBill = {
  hasHomeProjectsCard: Boolean(elems.v9ClientBillingHost.querySelector("#v9HomeProjectsCard")),
  hasApiGovBars: Boolean(billTile4?.querySelector('.v9-api-gov-bars, [role="progressbar"]')),
  hasPriceBookBtn: Boolean(billTile4?.querySelector("#v9ApiPriceBookBtn")),
};
V9.state.bundle = scopedB;
V9.BillingClient.render(scopedB);
const scopedHostText = elems.v9ClientBillingHost.textContent || "";
const scopedHasCopyBtn = Boolean(elems.v9ClientBillingHost.querySelector("#v9CopyClientSummaryBtn"));
document.documentElement.scrollTop = 420; scrollCalls.length = 0;
V9.switchView("billing", { skipUrlSync: true });
const afterBillScroll = { top: document.documentElement.scrollTop, calls: scrollCalls.slice() };
document.documentElement.scrollTop = 310; scrollCalls.length = 0;
V9.switchView("analytics", { skipUrlSync: true });
const afterAnScroll = { top: document.documentElement.scrollTop, calls: scrollCalls.slice() };
console.log(JSON.stringify({ anTile4, homeBill, scopedHostText, scopedHasCopyBtn, afterBillScroll, afterAnScroll }));
"""
    res = _run_lock_vm(tmp_path, "cat1_runtime.cjs", probe, include_app=True)
    ch = UI_LOCK["chrome"]
    assert res["anTile4"]["exists"] and not res["anTile4"]["hasLaunchBtn"]
    for bad in ch["analytics_tile4_forbidden_text"]:
        assert bad not in res["anTile4"]["text"]
    assert res["homeBill"]["hasHomeProjectsCard"]
    assert not res["homeBill"]["hasApiGovBars"] and not res["homeBill"]["hasPriceBookBtn"]
    assert not res["scopedHasCopyBtn"]
    for txt in ch["scoped_billing_forbidden_texts"]:
        assert txt not in res["scopedHostText"]
    assert res["afterBillScroll"] == {"top": 420, "calls": []}
    assert res["afterAnScroll"] == {"top": 310, "calls": []}


# =============================================================================
# 2. EXACT TABLE COLUMN HEADINGS & NEGATIVE GUARDRAILS
# =============================================================================

def _assert_opposing_caliper_headers(actual: list[str], entity_label: str, *, is_billing: bool = False) -> None:
    norm = [_norm_hdr(h) for h in actual]
    el = entity_label.lower()
    allowed_entity = (el, "role") if el == "subagent" else (el,)
    assert norm and norm[0] in allowed_entity, f"Entity col mismatch: got {actual[0]!r}, expected {entity_label!r}"
    assert len(norm) >= 4 and norm[1].startswith("tok / step"), f"Unexpected Wave 3 trend-bar header: {actual[1]!r}"
    assert norm[2:4] == ["tokens", "steps"], f"Unexpected core trend cols: {actual[2:4]!r}"
    if is_billing:
        assert len(norm) == 9, f"Expected 9 billing trend-bar cols, got {actual}"
        assert norm[4:] == ["input", "output", "market rate", "direct api $", "market value"], (
            f"Unexpected billing tail cols: {actual[4:]!r}"
        )
    elif el in ("subagent", "role"):
        assert len(norm) == 8, f"Expected 8 subagent trend-bar cols, got {actual}"
        assert norm[4:] == ["runs", "avg steps", "model", "errors"], f"Unexpected subagent tail cols: {actual[4:]!r}"
    elif el in ("project", "session"):
        assert len(norm) == 9, f"Expected 9 {el} trend-bar cols, got {actual}"
        if el == "project":
            assert norm[4:] == ["sessions", "age", "errors", "tok %", "actions"], (
                f"Unexpected project tail cols: {actual[4:]!r}"
            )
    else:
        assert len(norm) in (8, 9), f"Expected 8-9 model trend-bar cols, got {actual}"
        tail_no_cache = [h for h in norm[4:] if h != "cache %"]
        assert tail_no_cache == ["tok %", "step %", "calls", "errors"], f"Unexpected model tail cols: {actual[4:]!r}"


def test_ui_lock_cat2_table_headers_and_guardrails(tmp_path: Path) -> None:
    """Enforce exact table column schemas, negative guardrails, expandable rollups, and Wire sub-tools."""
    probe = r"""
const b = JSON.parse(JSON.stringify(V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0)));
b.subagent_list = (b.subagent_list || []).concat([
  { role: "tail-role-a", role_mode: "RW", runs: 2, steps: 24, tokens: 4800, share_pct: 1.2, avg_steps_per_run: 12, dominant_model_key: "hydrogen", dominant_model_label: "Gemini 4 Hydrogen" },
  { role: "tail-role-b", role_mode: "RO", runs: 1, steps: 10, tokens: 2000, share_pct: 0.5, avg_steps_per_run: 10, dominant_model_key: "carbon", dominant_model_label: "Gemini 4 Carbon" },
]);
while ((b.project_hierarchy?.top_projects || []).length < 9) {
  const n = b.project_hierarchy.top_projects.length + 1;
  b.project_hierarchy.top_projects.push({ project_id: `tail-p-${n}`, project_name: `Tail Project ${n}`, window_steps: 20 + n, window_tokens: 4000 + n * 100, window_cost_usd: 1.5, share_pct: 0.8, active_sessions_count: 1, total_sessions: 1, last_updated_ts: 1765000000 });
}
b.model_usage_vs_target = (b.model_usage_vs_target || []).concat([
  { model_key: "unused_zero", label: "Unused Zero Model", actual_calls: 0, est_tokens: 0, est_cost_usd: 0, api_retail_usd: 0, pool_key: "google" },
  { model_key: "argon", label: "Gemini 3.8 Argon", actual_calls: 4, est_tokens: 1200, est_cost_usd: 0.4, api_retail_usd: 0.4, pool_key: "google", deprecated: true },
]);
const thTexts = (tbl) => (tbl?.querySelector("thead")?.querySelectorAll("th") || []).map((th) => th.textContent.replace(/\s+/g, " ").trim());
V9.state.bundle = b;
V9.WorkloadTables.renderModelSection(b); V9.WorkloadTables.renderSubagentSection(b); V9.ProjectView.renderTopProjectsTable(b);
const mTbl = document.querySelector('table[data-v9-table="models"]');
const sTbl = document.querySelector('table[data-v9-table="subagents"]');
const pTbl = document.querySelector('table[data-v9-table="projects"]');
const subModels = (sTbl?.querySelector("tbody")?.querySelectorAll("tr") || []).map((tr) => tr.querySelector(".v9-opp-sub")?.textContent?.trim() || "");
const out = {
  workload: { modelThs: thTexts(mTbl), modelHtml: mTbl?.innerHTML || "", subThs: thTexts(sTbl), subText: sTbl?.textContent || "", subModels, projThs: thTexts(pTbl), projText: pTbl?.textContent || "" },
};
V9.Billing.renderBillingCard(b); V9.BillingClient.render(b); V9.Analytics?.renderWireSection?.(b);
const dmTbl = elems.v9DailyModelTableWrap.querySelector('table[data-v9-table="daily_cost_models"]');
const btTbl = elems.v9BillingBody.querySelector('table[data-v9-table="billing_tiers"]');
const bpTbl = elems.v9ClientBillingHost.querySelector('table[data-v9-table="billing_projects"]');
const dmRows = (dmTbl?.querySelector("tbody")?.querySelectorAll("tr") || []).map((tr) => ({
  text: tr.textContent.replace(/\s+/g, " ").trim(),
  steps: tr.querySelectorAll("td")[3]?.textContent?.trim() || "",
  hasDot: Boolean(tr.querySelector(".v9-opp-swatch, .v9-swatch-dot")),
}));
out.billing = {
  dmThs: thTexts(dmTbl), dmRows, btThs: thTexts(btTbl), btTierCount: btTbl ? btTbl.querySelectorAll("tr[data-tier-id]").length : 0,
  btHasDetails: Boolean(elems.v9BillingBody.querySelector("details, .v9-plan-compare-details")),
  bpThs: thTexts(bpTbl), bpText: bpTbl?.textContent || "", bpHasPoolStack: Boolean(bpTbl?.querySelector(".v9-pool-cost-stack")),
  hasDetachedExpandBtn: Boolean(document.getElementById("v9ProjectsExpandBtn")), wireCardText: document.getElementById("v9WireCard")?.textContent || "",
};
console.log(JSON.stringify(out));
"""
    res = _run_lock_vm(tmp_path, "cat2_tables.cjs", probe)
    tbl_cfg = UI_LOCK["tables"]
    w = res["workload"]
    _assert_opposing_caliper_headers(w["modelThs"], "Model", is_billing=False)
    assert "est $" not in w["modelHtml"].lower()
    _assert_opposing_caliper_headers(w["subThs"], "Subagent", is_billing=False)
    for bad in tbl_cfg["subagent_workload"]["forbidden_anywhere"]:
        assert bad not in w["subText"].lower(), f"Forbidden {bad!r} in Subagent Workload"
    assert tbl_cfg["subagent_workload"]["require_other_roles_prefix"] in w["subText"]
    for ml in w["subModels"]:
        if any(tok in ml for tok in ("Hydrogen", "Carbon", "Argon", "Neon")):
            assert "Gemini 4 " in ml or "Gemini 3" in ml, f"Short model label missing Gemini prefix: {ml!r}"
    _assert_opposing_caliper_headers(w["projThs"], "Project", is_billing=False)
    for bad in tbl_cfg["top_projects"]["forbidden_anywhere"]:
        assert bad not in w["projText"].lower(), f"Forbidden {bad!r} in Top Projects"
    assert tbl_cfg["top_projects"]["require_other_projects_prefix"] in w["projText"]

    bill = res["billing"]
    _assert_opposing_caliper_headers(bill["dmThs"], "Model", is_billing=True)
    for r in bill["dmRows"]:
        assert "metered gemini api" not in r["text"].lower() and "metered" not in r["text"].lower()
        assert not (r["steps"] == "0" and "$0.00" in r["text"]), f"Zero-step zero-dollar row rendered: {r['text']}"
        if "deprecated" in r["text"].lower():
            assert r["hasDot"], "Deprecated summary row missing swatch dot"
    assert [_norm_hdr(x) for x in bill["btThs"]] == tbl_cfg["billing_tiers"]["exact_headers"]
    assert bill["btTierCount"] == tbl_cfg["billing_tiers"]["required_tier_count"] and not bill["btHasDetails"]
    assert [_norm_hdr(x) for x in bill["bpThs"]] == tbl_cfg["billing_projects"]["exact_headers"]
    assert not bill["bpHasPoolStack"] and not bill["hasDetachedExpandBtn"]
    assert tbl_cfg["billing_projects"]["require_other_projects_prefix"] in bill["bpText"]
    w_spec = tbl_cfg["top_mcp_subtools"]
    assert w_spec["required_title"] in bill["wireCardText"] and w_spec["forbidden_title"] not in bill["wireCardText"]


# =============================================================================
# 3. COLOR DOMAIN LOCK & 4. STACKING, HEATMAP, LOG WIRE SCATTER
# =============================================================================

def test_ui_lock_cat3_color_domain_lock(tmp_path: Path) -> None:
    """Verify V9.UiShared.resolveProjectColor locks 10 distinct colors across all project surfaces."""
    probe = r"""
const hasApi = typeof V9.UiShared?.resolveProjectColor === "function";
if (!hasApi) { console.log(JSON.stringify({ hasApi })); return; }
const b = JSON.parse(JSON.stringify(V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0)));
const topP = Array.from({ length: 12 }, (_, i) => ({
  project_id: `p-${i}`, project_name: `Project ${i}`, window_steps: 1000 - i * 50, window_tokens: 50000 - i * 2000,
  window_cost_usd: 50 - i * 3, share_pct: 10 - i * 0.5, active_sessions_count: 2, total_sessions: 2, last_updated_ts: 1765000000,
}));
b.project_hierarchy.top_projects = topP;
b.home_billing.project_cost_rows = topP.map((p) => ({ ...p, steps: p.window_steps, tokens: p.window_tokens, market_value_usd: p.window_cost_usd, direct_api_usd: 0, true_allocated_cost_usd: p.window_cost_usd }));
V9.state.bundle = b;
const topColors = topP.slice(0, 10).map((p) => V9.UiShared.resolveProjectColor(p, b));
const otherCols = [V9.UiShared.resolveProjectColor("__other__", b), V9.UiShared.resolveProjectColor("__other_projects__", b)];
V9.ProjectView.renderTopProjectsTable(b); V9.BillingClient.render(b); V9.ProjectsModal?.open?.(b);
const grabDots = (host, sel) => Object.fromEntries((host?.querySelectorAll(sel) || []).map((el) => [
  el.getAttribute("data-bill-pid") || el.getAttribute("data-proj-id") || el.getAttribute("data-project-id") || el.getAttribute("data-solo-key") || "",
  ((/background:\s*([^;"']+)/i.exec(el.querySelector(".v9-swatch-dot, .v9-opp-swatch")?.getAttribute("style") || "") || [])[1] || "").trim(),
]).filter(([k]) => k));
console.log(JSON.stringify({
  hasApi, topColors, otherCols,
  topTblDots: grabDots(document.getElementById("v9ProjTableBody"), "tr[data-proj-row], tr[data-solo-key]"),
  billTblDots: grabDots(document.getElementById("v9ClientBillingHost"), "tr[data-bill-pid]"),
  modalDots: grabDots(document.getElementById("v9ProjectsList"), "[data-proj-id], [data-project-id]"),
}));
"""
    res = _run_lock_vm(tmp_path, "cat3_colors.cjs", probe)
    assert res["hasApi"], "V9.UiShared.resolveProjectColor must be defined"
    assert len(set(res["topColors"])) == UI_LOCK["color_domain"]["distinct_top_projects"]
    assert res["otherCols"][0] == res["otherCols"][1] and res["otherCols"][0] not in res["topColors"]
    for i in range(10):
        pid, col = f"p-{i}", res["topColors"][i]
        assert res["topTblDots"].get(pid) == col and res["billTblDots"].get(pid) == col
        if pid in res["modalDots"]:
            assert res["modalDots"][pid] == col


def test_ui_lock_cat4_stacking_seams_heatmap_and_wire_scatter(tmp_path: Path) -> None:
    """Verify bottom-up largest-first stacking, 1px card-surface seam border, 52w mobile heatmap w/o $, and log wire scatter."""
    probe = r"""
const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0), t = V9.Charts.readThemeTokens();
const [mOpt, sOpt, pOpt] = V9.Charts.buildPrimaryDailyOptions(homeB, null, t, 900);
const dmOpt = V9.BillingPoolChart.buildDailyModelCostOption(homeB, { widthPx: 900 });
const bpOpt = V9.BillingProjectChart.buildProjectCostOption(homeB, null, { widthPx: 900 });
const sumArr = (a) => (Array.isArray(a) ? a.reduce((s, v) => s + Number(v || 0), 0) : 0);
const isDesc = (arr) => arr.every((v, i) => i === 0 || arr[i - 1] >= v - 1e-6);
const depKeys = new Set(
  [...(homeB.home_billing?.model_rate_card || []), ...(homeB.model_usage_vs_target || [])]
    .filter((r) => r && r.deprecated)
    .flatMap((r) => [r.model_key, r.label].filter(Boolean))
);
const checkStack = (opt, checkBidirDesc = true) => {
  const bars = (opt?.series || []).filter((s) => s.type === "bar");
  if (opt?.independentYSpan) {
    const tokBars = bars.filter((s) => s.yAxisIndex === 0), stpBars = bars.filter((s) => s.yAxisIndex === 1);
    const tokTotals = tokBars.map((s) => sumArr(s.data)), stpTotals = stpBars.map((s) => sumArr(s.data));
    const nonDepTokTotals = tokBars
      .filter((s) => !depKeys.has(s._bidirKey) && !depKeys.has(s.name))
      .map((s) => sumArr(s.data));
    const tokKeys = tokBars.map((s) => s._bidirKey || s.name);
    const stpKeys = stpBars.map((s) => s._bidirKey || s.name);
    const alignedOrder = tokKeys.length === stpKeys.length && tokKeys.every((k, i) => k === stpKeys[i]);
    return {
      bidir: true, count: Math.min(tokBars.length, stpBars.length),
      desc: !checkBidirDesc || (isDesc(nonDepTokTotals) && alignedOrder),
      seamBorder: Boolean(opt.grid?.length >= 2 && opt.yAxis?.[1]?.inverse === true),
      totals: { tokTotals, stpTotals, nonDepTokTotals, tokKeys, stpKeys },
    };
  }
  const totals = bars.map((s) => sumArr(s.data));
  return { bidir: false, count: bars.length, desc: isDesc(totals), seamBorder: bars.every((s) => s.itemStyle?.borderWidth === 1 && Boolean(s.itemStyle?.borderColor) && s.itemStyle.borderColor !== "transparent"), totals };
};
V9.ErrorsCard.render(homeB);
const errRects = elems.v9ErrorsCard.querySelectorAll(".v9-err-plot-bar");
const errClean = errRects.length > 0 && errRects.every((r) => r.getAttribute("stroke-width") === "0");

window.innerWidth = 390; V9.state.heatPinned = false;
const heatResults = {};
for (const tf of ["month", "quarter", "year"]) {
  const hb = V9.DemoAdapter.getDemoStatsBundle(tf, "to_date", 0);
  V9.state.bundle = hb; V9.Heatmap.renderHeatmap(hb);
  const host = document.getElementById("v9HeatHost"), sumEl = document.getElementById("v9HeatSummary");
  const cols = host.querySelectorAll(".v9-heat-col").length || Number((/repeat\((\d+),/.exec(host.innerHTML) || [])[1] || 0);
  heatResults[tf] = { cols, hasUsd: [host.innerHTML, sumEl?.textContent || ""].some((x) => x.includes("$")) };
}
const wireB = JSON.parse(JSON.stringify(homeB));
wireB.wire_telemetry = Object.assign({}, wireB.wire_telemetry || {}, {
  recent_calls: Array.from({ length: 30 }, (_, i) => ({
    tool: i % 3 === 0 ? "web_search" : "polyglot_search", product: i % 3 === 0 ? "Gemini Web / Cloud" : "Antigravity IDE",
    duration_ms: 15 + i * 40, kb: 1.2 + (i % 7) * 0.8, under_20kb_budget: true,
  })),
});
const wireOpt = V9.Charts.renderWireChart ? V9.Charts.renderWireChart(wireB)?.opt : null;
console.log(JSON.stringify({
  stacks: { model: checkStack(mOpt), subagent: checkStack(sOpt), projects: checkStack(pOpt), daily_cost_models: checkStack(dmOpt, false), billing_projects: checkStack(bpOpt) },
  errClean, heatResults, wireXType: wireOpt?.xAxis?.type || null, wirePts: wireOpt?.series?.[0]?.data?.length || 0,
}));
"""
    res = _run_lock_vm(tmp_path, "cat4_charts.cjs", probe)
    for k, st in res["stacks"].items():
        assert st["count"] > 0 and st["seamBorder"], f"Stack/bidirectional check failed for {k}: {st}"
        assert st["desc"], f"Bottom-up largest-first stacking failed for {k}: {st['totals']}"
    assert res["errClean"]
    ch_cfg = UI_LOCK["charts"]
    for tf, hr in res["heatResults"].items():
        assert hr["cols"] >= ch_cfg["heatmap_min_weeks"], f"Mobile 390px heatmap trimmed in {tf}: {hr['cols']}w"
        assert not hr["hasUsd"], f"Heatmap in {tf} leaked '$'"
    assert res["wireXType"] == ch_cfg["wire_scatter_x_axis_type"]
    assert res["wirePts"] >= ch_cfg["wire_scatter_min_points"]


def _write_cat5_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path, Path]:
    data_dir, brain_dir, cfg_dir, bg_dir = (tmp_path / p for p in ("data", "brain", "cfg", "bg"))
    for d in (data_dir, brain_dir, cfg_dir / "projects", bg_dir):
        d.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "mcp_config.json").write_text("{}", encoding="utf-8")
    for pid, name in (("proj-live", "Live Project"), ("proj-arch", "Archived Project")):
        (cfg_dir / "projects" / f"{pid}.json").write_text(json.dumps({"id": pid, "name": name, "projectResources": {"resources": [{"folderUri": f"file://{tmp_path}/ws/{pid}"}]}}), encoding="utf-8")

    db_file = data_dir / "conversation_summaries.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, step_count INTEGER, last_modified_time TEXT, workspace_uris TEXT, status TEXT, parent_conversation_id TEXT, agent_name TEXT, project_id TEXT)")
    ws_uri = json.dumps([f"file://{tmp_path}/ws/proj-live"])
    conn.execute("INSERT INTO conversation_summaries VALUES ('cid-parent', 'Main Chat', 4, '2026-12-06T12:00:00Z', ?, 'IDLE', '', '', 'proj-live')", (ws_uri,))
    conn.execute("INSERT INTO conversation_summaries VALUES ('cid-sub', 'Subagent Run', 30, '2026-12-06T13:00:00Z', ?, 'IDLE', 'cid-parent', 'hydrogen-surgeon', 'proj-live')", (ws_uri,))
    conn.commit(); conn.close()

    for cid, lines in [
        ("cid-parent", [
            {"type": "USER_INPUT", "created_at": "2026-12-06T11:55:00Z", "content": "Inspect live project"},
            {"type": "PLANNER_RESPONSE", "created_at": "2026-12-06T11:56:00Z", "model": "Gemini 4 Hydrogen", "input_tokens": 1000, "cache_read_tokens": 200, "output_tokens": 300},
            {"type": "GENERIC", "created_at": "2026-12-06T11:57:00Z", "content": "non-planner tool output"},
        ]),
        ("cid-sub", [
            *([{"type": "SYSTEM_MESSAGE", "created_at": "2026-12-06T12:00:00Z", "content": "Turn 1"}] + [{"type": "PLANNER_RESPONSE", "created_at": f"2026-12-06T12:{1 + i:02d}:00Z", "model": "Gemini 4 Hydrogen", "input_tokens": 400, "cache_read_tokens": 100, "output_tokens": 100} for i in range(11)]),
            *([{"type": "SYSTEM_MESSAGE", "created_at": "2026-12-06T12:30:00Z", "content": "Turn 2"}] + [{"type": "PLANNER_RESPONSE", "created_at": f"2026-12-06T12:{31 + i:02d}:00Z", "model": "Gemini 4 Hydrogen", "input_tokens": 500, "cache_read_tokens": 150, "output_tokens": 120} for i in range(17)]),
        ]),
    ]:
        tdir = brain_dir / cid / ".system_generated" / "logs"
        tdir.mkdir(parents=True, exist_ok=True)
        (tdir / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    (bg_dir / "cost_ledger.json").write_text(json.dumps({
        "ledger_version": 1,
        "conversations": {
            "cid-archived": {
                "conversation_id": "cid-archived", "title": "Archived Work", "project_id": "proj-arch", "project_name": "Archived Project",
                "workspace": "proj-arch", "is_subagent": False,
                "by_date_model": {"2026-12-03": {"carbon": {"steps": 6, "tokens": 12000, "uncached_input_tokens": 6000, "cached_input_tokens": 4000, "output_tokens": 2000, "cost_usd_micros": 180000}}},
            }
        },
    }), encoding="utf-8")
    ep = datetime(2026, 12, 6, 12, 0, tzinfo=telemetry_scanner.DISPLAY_TZ).timestamp()
    (bg_dir / "gemini_api_budget.json").write_text(json.dumps({
        "version": 1, "limits_micros": {"5h": 5_000_000, "7d": 20_000_000}, "holds": [],
        "entries": [{"ts": ep, "micros": 1_250_000, "workspace_slug": "proj-live", "model_key": "hydrogen"}, {"ts": ep + 60, "micros": 750_000, "model_key": "neon"}],
    }), encoding="utf-8")
    wire_lines = [
        json.dumps({"ts": "2026-12-06T12:10:00Z", "rpc": "tools/call", "tool": "polyglot_search" if i % 2 == 0 else "web_search", "product": "Antigravity IDE" if i % 2 == 0 else "Gemini Web / Cloud", "bytes": 1200 + i * 80, "kb": round((1200 + i * 80) / 1024, 2), "est_tokens": 350, "under_20kb_budget": True, "duration_ms": 20 + i * 15})
        for i in range(24)
    ]
    (bg_dir / "mcp_telemetry_ledger.jsonl").write_text("\n".join(wire_lines) + "\n", encoding="utf-8")
    return data_dir, brain_dir, db_file, cfg_dir, bg_dir


def test_ui_lock_cat5_backend_reconciliation_and_invariants(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Enforce backend token, archived cost_ledger, direct API/market value USD, subagent split, and wire invariants."""
    data_dir, brain_dir, db_file, cfg_dir, bg_dir = _write_cat5_fixture(tmp_path)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(telemetry_scanner, "WIRE_TELEMETRY_RING", [])

    class _FixedDt(stats.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 6, 15, 0, 0, tzinfo=tz)

    monkeypatch.setattr(stats, "datetime", _FixedDt)
    monkeypatch.setattr(stats, "get_code_health_summary", lambda *_a, **_kw: {"version": {"installed": "5.2.1", "status": "up_to_date"}})

    b = stats.build_nexus_stats_bundle(
        data_dir=data_dir, brain_dir=brain_dir, db_file=db_file, agy_config_dir=cfg_dir, bg_dir=bg_dir,
        timeframe="month", horizon_mode="to_date", anchor_date="2026-12-06", include_ascii=False,
    )
    inv = UI_LOCK["math_invariants"]
    tol = inv["usd_tolerance"]
    k_tok = b["kpis"]["window_tokens"]
    m_tok = sum(r["est_tokens"] for r in b["model_usage_vs_target"])
    ms_tok = sum(sum(v) for v in (b["model_series"].get("token_layers") or {}).values())
    rc_tok = sum(r["tokens"] for r in b["home_billing"]["model_rate_card"])
    assert k_tok == m_tok == ms_tok == rc_tok, f"Token mismatch: kpis={k_tok}, model={m_tok}, series={ms_tok}, rc={rc_tok}"

    hier_pids = {p["project_id"] for p in b["project_hierarchy"].get("top_projects") or []}
    hb_pids = {r["project_id"] for r in b["home_billing"].get("project_cost_rows") or []}
    assert "proj-arch" in hier_pids and "proj-arch" in hb_pids

    hb = b["home_billing"]
    rc = hb["model_rate_card"]
    assert abs(sum(r["direct_api_usd"] for r in rc) - hb["summary"]["direct_api_usd"]) <= tol
    rc_mkt = sum(r["market_value_usd"] for r in rc)
    proj_mkt = sum(r["market_value_usd"] for r in hb["project_cost_rows"]) + hb["unattributed_market_value_usd"]
    assert abs(rc_mkt - hb["summary"]["market_value_usd"]) <= tol and abs(rc_mkt - proj_mkt) <= tol

    sub = next(r for r in b["subagent_list"] if r["role"] == "gemini-surgeon")
    assert sub["runs"] == inv["subagent_expected_runs"] and sub["max_steps_per_run"] < inv["subagent_max_steps_lt"]
    assert str(sub.get("dominant_model_label") or "").startswith("Gemini 4 ")
    wt = b["wire_telemetry"]
    assert len(wt.get("recent_calls") or []) >= inv["wire_min_window_calls"]
    assert isinstance(wt.get("top_subtools"), list) and len(wt["top_subtools"]) > 0


def test_ui_lock_cat5_demo_snapshot_math_and_schema(tmp_path: Path) -> None:
    """Enforce math & schema invariants on Demo VM bundle (demo_snapshot + v9_demo_quota + v9_demo_adapter)."""
    probe = r"""
const b = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
const sum = (arr, fn) => (arr || []).reduce((s, x) => s + Number(fn(x) || 0), 0);
const hb = b.home_billing || {}, rc = hb.model_rate_card || [], pr = hb.project_cost_rows || [];
console.log(JSON.stringify({
  kTok: Number(b.kpis?.window_tokens || 0), mTok: sum(b.model_usage_vs_target, (r) => r.est_tokens),
  msTok: Object.values(b.model_series?.token_layers || {}).reduce((s, a) => s + sum(a, (v) => v), 0), rcTok: sum(rc, (r) => r.tokens),
  rcDirect: sum(rc, (r) => r.direct_api_usd), sumDirect: Number(hb.summary?.direct_api_usd ?? -1),
  rcMarket: sum(rc, (r) => r.market_value_usd), sumMarket: Number(hb.summary?.market_value_usd ?? -1),
  projMarket: sum(pr, (r) => r.market_value_usd) + Number(hb.unattributed_market_value_usd ?? 0),
  subModels: (b.subagent_list || []).map((r) => String(r.dominant_model_label || "")),
  topSubtoolsLen: Array.isArray(b.wire_telemetry?.top_subtools) ? b.wire_telemetry.top_subtools.length : -1,
}));
"""
    res = _run_lock_vm(tmp_path, "cat5_demo.cjs", probe)
    tol = UI_LOCK["math_invariants"]["usd_tolerance"]
    assert res["kTok"] == res["mTok"] == res["msTok"] == res["rcTok"]
    assert res["sumDirect"] >= 0 and abs(res["rcDirect"] - res["sumDirect"]) <= tol
    assert res["sumMarket"] >= 0 and abs(res["rcMarket"] - res["sumMarket"]) <= tol and abs(res["rcMarket"] - res["projMarket"]) <= tol
    assert res["topSubtoolsLen"] > 0
    for lbl in res["subModels"]:
        if any(tok in lbl for tok in ("Hydrogen", "Carbon", "Argon", "Neon")):
            assert lbl.startswith("Gemini 4 ") or lbl.startswith("Gemini 3")


def _parse_usd(raw: str) -> float:
    cleaned = re.sub(r"[\s,$]", "", str(raw or ""))
    assert re.fullmatch(r"-?\d+(?:\.\d+)?", cleaned), f"Invalid USD cell text: {raw!r}"
    return float(cleaned)


def _extract_css_rules(css_text: str) -> list[tuple[str, str, list[str]]]:
    clean = re.sub(r"/\*.*?\*/", "", css_text, flags=re.S)
    rules: list[tuple[str, str, list[str]]] = []
    at_stack: list[str] = []
    buf: list[str] = []
    i, n = 0, len(clean)
    while i < n:
        ch = clean[i]
        if ch == "{":
            hdr = " ".join("".join(buf).split())
            buf.clear()
            if hdr.startswith("@"):
                at_stack.append(hdr)
            else:
                depth, start = 1, i + 1
                i += 1
                while i < n and depth > 0:
                    if clean[i] == "{":
                        depth += 1
                    elif clean[i] == "}":
                        depth -= 1
                    i += 1
                rules.append((hdr, " ".join(clean[start:i - 1].split()), list(at_stack)))
                continue
        elif ch == "}":
            if at_stack:
                at_stack.pop()
            buf.clear()
        else:
            buf.append(ch)
        i += 1
    return rules


def test_ui_lock_cat5_direct_api_only_marginal_cost_tables(tmp_path: Path) -> None:
    """Enforce Direct-API-only marginal Cost invariant in Daily Cost by Model and Client & Project Breakdown."""
    probe = r"""
const hb = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
V9.state.metric = "steps"; V9.state.bundle = hb; V9.state.showBillingDeprecatedModels = false;
V9.Billing.renderBillingCard(hb); V9.BillingClient.render(hb);
const dmTbl = elems.v9DailyModelTableWrap.querySelector('table[data-v9-table="daily_cost_models"]');
const bpTbl = elems.v9ClientBillingHost.querySelector('table[data-v9-table="billing_projects"]');
const colIdx = (tbl, names) => (tbl?.querySelector("thead")?.querySelectorAll("th") || []).findIndex((th) => names.includes(th.textContent.replace(/\s+/g, " ").trim().toLowerCase()));
const dmCostIdx = colIdx(dmTbl, ["direct api $", "api cost"]), dmMktIdx = colIdx(dmTbl, ["market value"]);
const bpCostIdx = colIdx(bpTbl, ["api cost", "direct api $"]), bpMktIdx = colIdx(bpTbl, ["market value"]);
const dmAll = dmTbl?.querySelector("tbody")?.querySelectorAll("tr") || [];
const dmRows = dmAll.filter((tr) => !tr.classList.contains("v9-opp-empty") && !tr.classList.contains("is-deprecated-child") && !tr.classList.contains("v9-deprecated-child")).map((tr) => {
  const tds = tr.querySelectorAll("td");
  return {
    label: (tds[0]?.querySelector(".v9-opp-lbl, .v9-cell-main")?.textContent || tds[0]?.textContent || "").replace(/\s+/g, " ").trim(),
    costText: (dmCostIdx >= 0 ? tds[dmCostIdx]?.textContent || "" : "").trim(),
    marketText: (dmMktIdx >= 0 ? tds[dmMktIdx]?.textContent || "" : "").trim(),
    isDepSummary: tr.classList.contains("v9-opp-dep-row") || tr.classList.contains("v9-deprecated-summary-row"),
  };
});
const bpAll = bpTbl?.querySelector("tbody")?.querySelectorAll("tr") || [];
const bpRows = bpAll.filter((tr) => (tr.classList.contains("v9-bill-proj-row") && !tr.classList.contains("v9-proj-other-child")) || tr.classList.contains("v9-proj-rollup-row")).map((tr) => {
  const tds = tr.querySelectorAll("td");
  return {
    pid: tr.getAttribute("data-bill-pid") || "",
    name: (tds[0]?.textContent || "").replace(/\s+/g, " ").trim(),
    costText: (bpCostIdx >= 0 ? tds[bpCostIdx]?.textContent || "" : "").trim(),
    marketText: (bpMktIdx >= 0 ? tds[bpMktIdx]?.textContent || "" : "").trim(),
    isRollup: tr.classList.contains("v9-proj-rollup-row"),
  };
});
const rc = hb.home_billing?.model_rate_card || [], pr = hb.home_billing?.project_cost_rows || [];
const scopedDemo = pr[0]?.project_id ? V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, pr[0].project_id) : null;
const scopedCard = (scopedDemo?.project_billing?.model_rate_card || []).map((r) => ({ label: r.label, cost_usd: Number(r.cost_usd ?? -1), direct_api_usd: Number(r.direct_api_usd ?? -2) }));
console.log(JSON.stringify({
  summary: hb.home_billing?.summary || {},
  unattrApi: Number(hb.home_billing?.unattributed_api_usd || 0),
  unattrMkt: Number(hb.home_billing?.unattributed_market_value_usd || 0),
  zeroApiModels: rc.filter((r) => !r.deprecated && Number(r.direct_api_usd || 0) === 0 && Number(r.market_value_usd || 0) > 0).map((r) => String(r.label || r.model_key)),
  zeroApiPids: pr.filter((r) => Number(r.direct_api_usd || 0) === 0 && Number(r.market_value_usd || 0) > 0).map((r) => String(r.project_id)),
  dmRows, bpRows, scopedCard,
}));
"""
    res = _run_lock_vm(tmp_path, "cat5_direct_api_tables.cjs", probe)
    tol = UI_LOCK["math_invariants"]["usd_tolerance"]
    summ = res["summary"]
    assert float(summ["plan_usd"]) > 0, f"Demo month/to_date must have plan_usd > 0, got {summ}"
    direct_api = float(summ["direct_api_usd"])
    market_val = float(summ["market_value_usd"])

    dm_rows = res["dmRows"]
    matched_zero_models = [r for r in dm_rows if not r["isDepSummary"] and r["label"] in res["zeroApiModels"]]
    assert matched_zero_models, "Expected at least one pure IDE-pool model row in daily_cost_models"
    for r in matched_zero_models:
        assert r["costText"] == "$0.00", f"Pure IDE-pool model {r['label']!r} leaked non-zero Cost {r['costText']!r}"
    assert abs(sum(_parse_usd(r["costText"]) for r in dm_rows) - direct_api) <= tol
    assert abs(sum(_parse_usd(r["marketText"]) for r in dm_rows) - market_val) <= tol

    bp_rows = res["bpRows"]
    matched_zero_projs = [r for r in bp_rows if not r["isRollup"] and r["pid"] in res["zeroApiPids"]]
    assert matched_zero_projs, "Expected at least one pure IDE-pool project row in billing_projects"
    for r in matched_zero_projs:
        assert r["costText"] == "$0.00", f"Pure IDE-pool project {r['name']!r} leaked non-zero Cost {r['costText']!r}"
    assert abs(sum(_parse_usd(r["costText"]) for r in bp_rows) + res["unattrApi"] - direct_api) <= tol
    assert abs(sum(_parse_usd(r["marketText"]) for r in bp_rows) + res["unattrMkt"] - market_val) <= tol
    assert res["scopedCard"] and all(abs(r["cost_usd"] - r["direct_api_usd"]) <= 0.001 for r in res["scopedCard"])


def test_ui_lock_cat4_calendar_heatmap_full_year_and_geometry(tmp_path: Path) -> None:
    """Enforce full-year Dec 31 cells in MTD/QTD/YTD at 1440px/390px, >=20px desktop cells, and CSS scroll alignment."""
    probe = r"""
const out = { viewports: {}, geom: {} };
for (const vw of [1440, 390]) {
  window.innerWidth = vw; V9.state.heatPinned = false;
  out.viewports[vw] = {};
  for (const tf of ["month", "quarter", "year"]) {
    const hb = V9.DemoAdapter.getDemoStatsBundle(tf, "to_date", 0);
    V9.state.bundle = hb; V9.Heatmap.renderHeatmap(hb);
    const host = document.getElementById("v9HeatHost");
    const vis = host.querySelectorAll(".v9-heat-cell").filter((el) => Boolean(el.getAttribute("data-date")) && !el.classList.contains("is-future"));
    out.viewports[vw][tf] = {
      visibleCount: vis.length,
      hasDec31: vis.some((el) => el.getAttribute("data-date") === "2026-12-31"),
    };
  }
}
window.innerWidth = 1440;
out.geom.desktop = V9.Heatmap.resolveGridGeometry(53, { clientWidth: 1360 });
window.innerWidth = 860;
out.geom.foldable = V9.Heatmap.resolveGridGeometry(53, { clientWidth: 800 });
window.innerWidth = 390;
out.geom.mobile = V9.Heatmap.resolveGridGeometry(53, { clientWidth: 360 });
console.log(JSON.stringify(out));
"""
    res = _run_lock_vm(tmp_path, "cat4_heatmap_full_year.cjs", probe)
    ch = UI_LOCK["charts"]
    for vw in (ch["heatmap_desktop_width_px"], ch["heatmap_mobile_width_px"]):
        for tf in ("month", "quarter", "year"):
            cell_res = res["viewports"][str(vw)][tf]
            assert cell_res["visibleCount"] >= ch["heatmap_calendar_min_visible_cells"], f"{vw}px {tf}/to_date cells={cell_res['visibleCount']}"
            assert cell_res["hasDec31"], f"{vw}px {tf}/to_date missing visible {ch['heatmap_calendar_required_date']}"
    desk = res["geom"]["desktop"]
    assert desk["cellPx"] >= ch["heatmap_desktop_min_cell_px"] and desk["gridW"] >= ch["heatmap_desktop_min_grid_w"], f"Desktop geom {desk}"
    for key in ("foldable", "mobile"):
        g = res["geom"][key]
        assert g["cellPx"] + g["gapPx"] >= ch["heatmap_narrow_min_pitch_px"], f"Narrow pitch too small ({key}): {g}"

    analytics_css = (V9_DIR / UI_LOCK["css_contracts"]["analytics_css"]).read_text(encoding="utf-8")
    for sel, body, _at in _extract_css_rules(analytics_css):
        if ".v9-heat-scroll" in sel:
            assert not re.search(r"justify-content\s*:\s*flex-end", body), f".v9-heat-scroll uses flex-end: {body}"


def test_ui_lock_cat1_full_width_breakeven_single_column() -> None:
    """Enforce single-column .v9-secondary-pair / #v9BillingSecondaryPair at >=1100px in v9_analytics.css."""
    css_cfg = UI_LOCK["css_contracts"]
    an_rules = _extract_css_rules((V9_DIR / css_cfg["analytics_css"]).read_text(encoding="utf-8"))
    for sel, body, at in an_rules:
        if any(t in sel for t in css_cfg["secondary_pair_selectors"]):
            assert not re.search(r"grid-template-columns\s*:\s*repeat\(\s*2\b", body), (
                f"2-col secondary-pair rule at {at}: {sel} -> {body}"
            )
    assert any(".v9-secondary-pair" in sel and re.search(r"minmax\(\s*0\s*,\s*1fr\s*\)", body) for sel, body, _at in an_rules)


def test_ui_lock_cat1_wide_caliper_tracks() -> None:
    """Enforce wide caliper tracks (>=38% or max-inline-size: none) in v9_billing_client.css."""
    css_cfg = UI_LOCK["css_contracts"]
    bc_rules = _extract_css_rules((V9_DIR / css_cfg["billing_client_css"]).read_text(encoding="utf-8"))
    cal_bodies = [body for sel, body, _at in bc_rules if any(t in sel for t in css_cfg["caliper_selectors"])]
    assert cal_bodies, "Missing caliper rules in v9_billing_client.css"
    for body in cal_bodies:
        for bad_w in css_cfg["forbidden_caliper_widths"]:
            assert not re.search(rf"(?:max-)?inline-size\s*:\s*{re.escape(bad_w)}\b", body), (
                f"Locked caliper width {bad_w} in {body}"
            )
    wide_ok = any(
        re.search(r"max-inline-size\s*:\s*none", b)
        or any(float(p) >= css_cfg["min_caliper_pct"] for p in re.findall(r"(\d+(?:\.\d+)?)%", b))
        for b in cal_bodies
    )
    assert wide_ok, "v9_billing_client.css caliper column must allow wide >=38% or max-inline-size: none tracks"


def test_ui_lock_cat1_live_quota_3col_pacer_legend(tmp_path: Path) -> None:
    """Enforce 3-col pool legend (Gemini Pool, Partner Pool, Metered API with %/state pills; no $) in JS & CSS."""
    css_cfg, ch = UI_LOCK["css_contracts"], UI_LOCK["chrome"]
    lq_rules = _extract_css_rules((V9_DIR / css_cfg["live_quota_css"]).read_text(encoding="utf-8"))
    has_grid = any(
        css_cfg["footer_legend_selector"] in sel
        and re.search(r"grid-template-columns\s*:\s*repeat\(\s*3\s*,\s*minmax\(\s*0\s*,\s*1fr\s*\)\s*\)", body)
        and any(re.search(r"min-width\s*:\s*640px", a) for a in at)
        for sel, body, at in lq_rules
    )
    assert has_grid, "v9_live_quota.css must define repeat(3, minmax(0, 1fr)) on .v9-lq-footer-legend at >=640px"

    probe = r"""
const b = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
V9.state.bundle = b; V9.LiveQuota.render(b);
const f = document.getElementById("v9LiveQuotaFooter");
console.log(JSON.stringify({ cls: f?.className || "", text: (f?.textContent || "").replace(/\s+/g, " ").trim(), cols: f ? f.children.length : 0 }));
"""
    lq_res = _run_lock_vm(tmp_path, "cat1_lq_footer.cjs", probe)
    assert "v9-lq-footer-legend" in lq_res["cls"] and lq_res["cols"] >= 3
    for token in [*ch["live_quota_footer_pools"], *ch["live_quota_footer_metrics"]]:
        assert token in lq_res["text"], f"Missing {token!r} in #v9LiveQuotaFooter: {lq_res['text']!r}"
    for pool in ch["live_quota_footer_pools"]:
        assert re.search(rf"{re.escape(pool)}\s+\d+%", lq_res["text"]), (
            f"Missing live % pill for {pool!r} in #v9LiveQuotaFooter: {lq_res['text']!r}"
        )
    assert "reset in" not in lq_res["text"]
    for forbidden in ch["live_quota_footer_forbidden_tokens"]:
        assert forbidden not in lq_res["text"], (
            f"#v9LiveQuotaFooter must NOT contain {forbidden!r}: {lq_res['text']!r}"
        )


def test_ui_lock_cat1_quiet_row2_chrome() -> None:
    """Enforce quiet tab badges (no --accent-primary) and disabled ::before underline on Row 2 .va-tb-group buttons."""
    css_cfg = UI_LOCK["css_contracts"]
    cockpit_css = (V9_DIR / css_cfg["cockpit_css"]).read_text(encoding="utf-8")
    shell_css = (V9_DIR / css_cfg["shell_css"]).read_text(encoding="utf-8")
    all_rules = _extract_css_rules(cockpit_css) + _extract_css_rules(shell_css)
    for sel, body, _at in _extract_css_rules(cockpit_css):
        if css_cfg["tab_badge_active_selector"] in sel:
            assert css_cfg["tab_badge_forbidden_token"] not in body, f"Active tab badge uses accent token: {body}"
    metric_id = UI_LOCK["chrome"].get("metric_group_id")
    if metric_id:
        metric_override = any(
            f"#{metric_id}" in sel
            and "::before" in sel
            and re.search(r"(?:display\s*:\s*none|content\s*:\s*none|border-block-end\s*:\s*(?:0|none))", body)
            for sel, body, _at in all_rules
        )
        assert metric_override, f"#{metric_id} active button must override/disable ::before accent underline"
    else:
        assert "#v9MetricGroup" not in cockpit_css and "#v9MetricGroup" not in shell_css, "#v9MetricGroup CSS must be retired"
        row2_tb_override = any(
            "#v9Row2Right" in sel and ".va-tb-group" in sel and "::before" in sel
            and re.search(r"(?:display\s*:\s*none|content\s*:\s*none|border-block-end\s*:\s*(?:0|none))", body)
            for sel, body, _at in all_rules
        )
        assert row2_tb_override, "#v9Row2Right .va-tb-group .va-tb-btn must override/disable ::before accent underline"


def test_ui_lock_cat1_dashed_quota_caret_toggle() -> None:
    """Enforce dashed-line SVG & 'Quota: Avg' / 'Lowest' / 'Off' labels on #v9ModelCaretToggle."""
    ch = UI_LOCK["chrome"]
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert v9_html == (WEB_DIR / "index.html").read_text(encoding="utf-8")
    toggle = _find_by_id(_parse_html(v9_html), ch["model_caret_toggle_id"])
    toggle_nodes = _walk_nodes(toggle)
    svgs = [n for n in toggle_nodes if n["tag"] == "svg"]
    assert len(svgs) >= 2 and all(
        ch["model_caret_forbidden_svg_path"] not in n["attrs"].get("d", "")
        for n in toggle_nodes if n["tag"] == "path"
    )
    has_dashed = any(
        "stroke-dasharray" in n["attrs"] or len(re.findall(r"M\s*\d", n["attrs"].get("d", ""))) >= 2
        for n in toggle_nodes if n["tag"] in ("svg", "path", "line")
    )
    assert has_dashed, "#v9ModelCaretToggle SVG must use dashed-line stroke geometry"
    btn_labels = [" ".join(_node_text(n).split()) for n in toggle_nodes if n["tag"] == "button"]
    assert btn_labels == ch["model_caret_labels"], f"Caret toggle labels {btn_labels} != {ch['model_caret_labels']}"


# =============================================================================
# WAVE 2 — 17-ITEM 3-VIEWPORT POLISH & USER RENAME CONTRACTS
# =============================================================================

def _read_v9(filename: str) -> str:
    return (V9_DIR / filename).read_text(encoding="utf-8")


def _px_vals(body: str, prop_re: str) -> list[float]:
    return [float(m) for m in re.findall(rf"(?:^|[;\s])(?:{prop_re})\s*:\s*(\d+(?:\.\d+)?)px\b", body)]


def _rem_vals(body: str, prop_re: str) -> list[float]:
    return [float(m) for m in re.findall(rf"(?:^|[;\s])(?:{prop_re})\s*:\s*(\d+(?:\.\d+)?)rem\b", body)]


def _has_at(at: list[str], pat: str) -> bool:
    return any(re.search(pat, a) for a in at)


def _in_range(vals: list[float], lo: float, hi: float) -> bool:
    return any(lo <= v <= hi for v in vals)


def test_ui_lock_wave2_controls_row2_and_popovers(tmp_path: Path) -> None:
    """Enforce Items 1, 2, 3: 30-32px Row 2 & sub-tab scale, mobile timeframe & Handoffs/Relays collapse, unclipped popovers."""
    w2 = UI_LOCK["wave2"]["controls"]
    cockpit_rules = _extract_css_rules(_read_v9("v9_cockpit.css"))
    shell_rules = _extract_css_rules(_read_v9("v9_shell.css"))
    ws_rules = _extract_css_rules(_read_v9("v9_workspace.css"))
    notes_rules = _extract_css_rules(_read_v9("v9_workspace_notes.css"))
    banner_rules = _extract_css_rules(_read_v9("v9_catalog_banner.css"))

    assert any(
        "#v9Row2Bar" in sel and not _has_at(at, "@media") and w2["row2_min_block_size_px"] in _px_vals(body, r"(?:min-)?block-size|height")
        for sel, body, at in cockpit_rules
    ), "#v9Row2Bar must set min-block-size: 42px"

    glo, ghi = w2["tb_group_range_px"]
    blo, bhi = w2["tb_btn_range_px"]
    r2_grp_rules = [(sel, body, at) for sel, body, at in cockpit_rules if ("#v9Row2Right .va-tb-group" in sel or "#v9Row2Right #v9MetricGroup" in sel) and ".va-tb-btn" not in sel]
    assert r2_grp_rules and any(_in_range(_px_vals(b, r"(?:min-|max-)?block-size|height"), glo, ghi) for _, b, _ in r2_grp_rules)
    for sel, body, at in r2_grp_rules:
        vals = _px_vals(body, r"(?:min-|max-)?block-size|height")
        for bad in w2["forbidden_row2_group_sizes_px"]:
            assert bad not in vals, f"Forbidden Row 2 group size {bad}px in {sel} ({at}): {body}"

    r2_btn_rules = [(sel, body, at) for sel, body, at in cockpit_rules if "#v9Row2Right" in sel and ".va-tb-btn" in sel]
    assert r2_btn_rules and any(_in_range(_px_vals(b, r"(?:min-|max-)?block-size|height"), blo, bhi) for _, b, _ in r2_btn_rules)
    for sel, body, at in r2_btn_rules:
        vals = _px_vals(body, r"(?:min-|max-)?block-size|height")
        for bad in w2["forbidden_row2_mobile_btn_sizes_px"]:
            assert bad not in vals, f"Forbidden Row 2 inner btn size {bad}px in {sel} ({at}): {body}"

    r2_trough_rules = [
        (sel, body, at)
        for sel, body, at in (cockpit_rules + shell_rules)
        if ("#v9Row2Right .va-tb-group" in sel or "#v9MetricGroup" in sel) and ".va-tb-btn" not in sel and "::before" not in sel
    ]
    assert any(
        re.search(r"box-shadow\s*:\s*[^;]*inset", body)
        or re.search(r"border(?:-color|-width|-style)?\s*:(?!\s*(?:none|0)\b)", body)
        for _, body, _ in r2_trough_rules
    ), "#v9Row2Right .va-tb-group must use inset box-shadow or border matching .v9-caret-seg"
    assert any(".va-tb-btn" in sel and "::after" in sel for sel, _b, _at in (cockpit_rules + shell_rules)), ".va-tb-btn::after halo rule must be preserved"
    assert any(_has_at(at, r"forced-colors") and ".va-tb-btn" in sel for sel, _b, at in (cockpit_rules + shell_rules)), "forced-colors rule for .va-tb-btn must be preserved"

    seg_rules = [(sel, body, at) for sel, body, at in (shell_rules + cockpit_rules) if ".v9-seg-btn" in sel and "v9-settings" not in sel]
    assert any(_in_range(_px_vals(b, r"(?:min-)?block-size|height"), blo, ghi) for _, b, _ in seg_rules)
    assert not any(22 in _px_vals(b, r"(?:min-)?block-size|height") for _, b, _ in seg_rules), "Benchmark .v9-seg-btn must not stay 22px"

    subbar_keys = ("#v9DocsSubbar", ".v9-ws-subnav", ".v9-ws-notes-toolbar", ".v9-ws-notes-filters")
    sub_rules = [(sel, body, at) for sel, body, at in (cockpit_rules + ws_rules + notes_rules) if any(k in sel for k in subbar_keys)]
    assert any(_in_range(_px_vals(b, r"(?:min-)?block-size|height"), *w2["subbar_range_px"]) for _, b, _ in sub_rules)
    for sel, body, at in sub_rules:
        assert w2["forbidden_mobile_pill_px"] not in _px_vals(body, r"min-block-size|block-size|height"), f"44px pill bloat in {sel} ({at}): {body}"

    for sel, body, at in cockpit_rules:
        if _has_at(at, r"max-width\s*:\s*430px") and "#v9PeriodTriggerLabel" in sel:
            assert not re.search(r"display\s*:\s*none", body), f"#v9PeriodTriggerLabel hidden at <=430px: {body}"
        if _has_at(at, r"max-width\s*:\s*679px") and ".v9-period-popover" in sel:
            assert re.search(r"transform\s*:\s*none", body) and "translateX(-50%)" not in body, f"Mobile period popover must use transform:none: {body}"

    z_ok = any(
        ("#v9Topbar" in sel or "#v9Row2Bar" in sel) and re.search(r"z-index\s*:\s*(\d+)", body)
        and int(re.search(r"z-index\s*:\s*(\d+)", body).group(1)) >= w2["popover_open_min_z"]
        for sel, body, _at in (cockpit_rules + shell_rules + banner_rules)
    )
    assert z_ok, "#v9Topbar / #v9Row2Bar must raise z-index >= 70 when popovers open"

    probe = r"""
const patchPop = (id) => {
  const el = elems[id] || seed("div", id);
  el.getBoundingClientRect = () => ({ left: 10, right: 200, top: 48, bottom: 240, width: 190, height: 192 });
  if (!el.style.removeProperty) el.style.removeProperty = (k) => { delete el.style[k]; };
  return el;
};
const isHidden = (el) => Boolean(el.classList.contains("hidden") || el.hidden || el.style?.display === "none");
const r2 = seed("nav", "v9Row2Bar"), r2r = seed("div", "v9Row2Right", r2);
const ctxPill = elems.v9Row2ContextPill || seed("div", "v9Row2ContextPill", r2);
r2.appendChild(ctxPill);
seed("div", "v9PeriodControlGroup", r2r);
const nWrap = seed("div", "v9NoticeWrap"), nBtn = seed("button", "v9NoticeBtn", nWrap);
const nPop = patchPop("v9NoticePopover"); nPop.classList.add("hidden"); nWrap.appendChild(nPop);
const pWrap = seed("div", "v9PeriodWrap", r2r), pBtn = seed("button", "v9PeriodPickerBtn", pWrap);
const pPop = patchPop("v9PeriodPopover"); pPop.classList.add("hidden"); pWrap.appendChild(pPop);
window.innerWidth = 1440;
V9.CockpitNav.syncChrome({ view: "handoffs" });
const pillHiddenHandoffs = isHidden(ctxPill);
V9.CockpitNav.syncChrome({ view: "relays" });
const pillHiddenRelays = isHidden(ctxPill);
V9.CockpitNav.syncChrome({ view: "docs" });
const pillVisibleDocs = !isHidden(ctxPill);
window.innerWidth = 390;
V9.CockpitNav.syncChrome({ view: "handoffs" });
const hCollapsed = r2.classList.contains("hidden") || r2.hidden || r2.classList.contains("is-mobile-hidden") || r2.style?.display === "none";
V9.CockpitNav.syncChrome({ view: "relays" });
const relCollapsed = r2.classList.contains("hidden") || r2.hidden || r2.classList.contains("is-mobile-hidden") || r2.style?.display === "none";
V9.CatalogBanner?.bindEvents?.();
V9._periodPopover?.openPeriodPopover?.(false);
const pWasOpen = !pPop.classList.contains("hidden");
V9.CatalogBanner?.openPopover?.();
const nOpenedClosedP = !nPop.classList.contains("hidden") && pPop.classList.contains("hidden");
V9._periodPopover?.openPeriodPopover?.(false);
const pOpenedClosedN = !pPop.classList.contains("hidden") && nPop.classList.contains("hidden");
console.log(JSON.stringify({ pillHiddenHandoffs, pillHiddenRelays, pillVisibleDocs, hCollapsed, relCollapsed, pWasOpen, nOpenedClosedP, pOpenedClosedN, nPos: nPop.style?.position || "", pPos: pPop.style?.position || "" }));
"""
    res = _run_lock_vm(tmp_path, "wave2_controls_popovers.cjs", probe, extra_files=["v9_catalog_banner.js"], include_app=True)
    assert res["pillHiddenHandoffs"] and res["pillHiddenRelays"] and res["pillVisibleDocs"], (
        f"#v9Row2ContextPill must hide on handoffs/relays and stay visible on docs at 1440px: {res}"
    )
    assert (res["hCollapsed"] and res["relCollapsed"]) or any(
        "#v9Row2Bar" in sel and "handoffs" in sel and "relays" in sel
        and re.search(r"display\s*:\s*none", body) and _has_at(at, r"max-width\s*:\s*679px")
        for sel, body, at in cockpit_rules
    ), "Mobile <=679px Row 2 must collapse on handoffs/relays without collapsing 680px+"
    assert not any(_has_at(at, r"max-width\s*:\s*767px") and "#v9Row2Bar" in sel for sel, _b, at in cockpit_rules), "Row 2 collapse must NOT cover 680-767px"
    assert res["pWasOpen"] and res["nOpenedClosedP"] and res["pOpenedClosedN"], f"Sibling popovers must mutually close: {res}"
    banner_js, app_js, period_grid_js = _read_v9("v9_catalog_banner.js"), _read_v9("v9_app.js"), _read_v9("v9_period_grid.js")
    assert "fixed" in banner_js or res["nPos"] == "fixed"
    assert "fixed" in app_js or "fixed" in period_grid_js or res["pPos"] == "fixed"


def test_ui_lock_wave2_profile_drawer_density_and_user_rename(tmp_path: Path) -> None:
    """Enforce Items 4, 5, 6, 17: User rename, studio-density drawer/settings, no vunknown, 4-col health, masked leases, Newsfeed/Issue."""
    w2 = UI_LOCK["wave2"]["profile_and_rename"]
    v9_html = _read_v9("index.html")
    v9_html_plain = html.unescape(v9_html)
    tree = _parse_html(v9_html)
    for req in w2["required_ui_strings"]:
        assert req in v9_html_plain, f"Missing required User wording {req!r} in web/v9/index.html"
    for cid in ("v9ProfileDrawer", "v9AuthOverlay"):
        txt = _node_text(_find_by_id(tree, cid)).lower()
        assert not re.search(rf"\b{w2['forbidden_word']}\b", txt), f"Visible {w2['forbidden_word']!r} in #{cid}: {txt!r}"
    assert f'value="{w2["allowed_internal_id"]}"' in v9_html
    assert not re.search(rf"\b{w2['forbidden_word']}\b", _read_v9("v9_profile_drawer.js"), re.I)
    wf_doc = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    assert not re.search(rf"\b{w2['forbidden_word']}\b", wf_doc, re.I), "docs/WORKFLOWS.md still contains 'operator'"

    pd_rules = _extract_css_rules(_read_v9("v9_profile_drawer.css"))
    st_rules = _extract_css_rules(_read_v9("v9_settings.css"))
    pk_rules = _extract_css_rules(_read_v9("v9_passkeys.css"))
    nf_rules = _extract_css_rules(_read_v9("v9_notifications.css"))

    assert any(".v9-drawer-tabs" in sel and any(v >= w2["drawer_tabs_min_pad_end_rem"] for v in _rem_vals(body, r"padding-inline-end")) for sel, body, _ in pd_rules)
    dlo, dhi = w2["drawer_tab_range_px"]
    assert any(
        re.search(r"\.v9-drawer-tabs\b[^,{]*\bbutton\b|\.v9-drawer-tab\b", sel)
        and _in_range(_px_vals(body, r"(?:min-)?block-size|height"), dlo, dhi)
        for sel, body, _ in pd_rules
    ), f".v9-drawer-tabs button height must be in {w2['drawer_tab_range_px']}px"
    assert any("#v9ProfileDrawerCloseBtn" in sel and w2["close_btn_px"] in _px_vals(body, r"(?:min-)?block-size|height") for sel, body, _ in pd_rules)
    assert any("#v9LockBtn" in sel and _in_range(_px_vals(body, r"(?:min-)?block-size|height"), *w2["lock_btn_range_px"]) for sel, body, _ in (pd_rules + st_rules))
    assert not any(
        "#v9LockBtn" in sel and re.search(r"(?:inline-size|width)\s*:\s*100%", body)
        for sel, body, _ in (pd_rules + st_rules)
    ), "#v9LockBtn must NOT stretch to inline-size: 100%"
    assert any(
        (".v9-profile-drawer-footer" in sel or ".v9-profile-footer" in sel)
        and re.search(r"justify-content\s*:\s*flex-end", body)
        for sel, body, _ in (pd_rules + st_rules)
    ), "Profile drawer footer must use justify-content: flex-end"
    assert any(".v9-settings-tab" in sel and w2["settings_subtab_px"] in _px_vals(body, r"(?:min-)?block-size|height") for sel, body, _ in st_rules)
    assert not any(".v9-settings-tab" in sel and 44 in _px_vals(body, r"min-block-size|block-size") for sel, body, _ in st_rules)
    app_seg_rules = [(sel, body, at) for sel, body, at in (st_rules + pd_rules) if ".v9-app-seg" in sel and ".v9-app-btn" not in sel]
    assert any(re.search(r"display\s*:\s*inline-grid", body) for _, body, _ in app_seg_rules), ".v9-app-seg must use display: inline-grid"
    assert not any(
        re.search(r"(?:inline-size|width)\s*:\s*100%", body)
        or re.search(r"grid-template-columns\s*:\s*repeat\(\s*3\s*,\s*(?:1fr|minmax\([^)]*1fr\))\s*\)", body)
        for _, body, _ in app_seg_rules
    ), ".v9-app-seg must not stretch across 100% with repeat(3, ...1fr)"
    assert any(".v9-app-btn" in sel and _in_range(_px_vals(body, r"(?:min-)?block-size|height"), *w2["compact_control_range_px"]) for sel, body, _ in st_rules)
    assert "v9-setting-row" in v9_html, ".v9-setting-row must exist in web/v9/index.html"
    assert any(
        ".v9-setting-row" in sel and re.search(r"justify-content\s*:\s*space-between", body)
        for sel, body, _ in st_rules
    ), ".v9-setting-row in v9_settings.css must use justify-content: space-between"
    assert any(".v9-switch" in sel and w2["switch_size_px"][0] in _px_vals(body, r"inline-size|width") and w2["switch_size_px"][1] in _px_vals(body, r"block-size|height") for sel, body, _ in st_rules)
    assert w2["palette_dot_px"] == 8
    assert any(".v9-pal-dot" in sel and w2["palette_dot_px"] in _px_vals(body, r"inline-size|block-size|width|height") for sel, body, _ in st_rules)
    pal_card_rules = [
        (sel, body, at)
        for sel, body, at in st_rules
        if re.search(r"\.v9-pal-card\b", sel) and "::" not in sel
    ]
    assert pal_card_rules, "Missing .v9-pal-card rule in v9_settings.css"
    assert all(
        not any(v > 46 for v in _px_vals(body, r"(?:min-)?(?:block-size|height)"))
        for _, body, _ in pal_card_rules
    ), ".v9-pal-card must not exceed 46px min-block-size"
    assert any(
        _in_range(_px_vals(body, r"(?:min-)?(?:block-size|height)"), 28, 46)
        or any(v <= 0.45 for v in _rem_vals(body, r"padding(?:-block(?:-start|-end)?|-top|-bottom)?"))
        or any(v <= 8 for v in _px_vals(body, r"padding(?:-block(?:-start|-end)?|-top|-bottom)?"))
        for _, body, _ in pal_card_rules
    ), ".v9-pal-card must tighten min-block-size <= 46px or padding"
    for sel, body, at in st_rules:
        if ".v9-pal-tag" in sel:
            assert not re.search(r"white-space\s*:\s*normal", body), f".v9-pal-tag wraps at {at}: {body}"
    for fname, rules in (("v9_passkeys.css", pk_rules), ("v9_notifications.css", nf_rules)):
        assert any(_in_range(_px_vals(b, r"(?:min-)?block-size|height"), *w2["compact_control_range_px"]) for _, b, _ in rules), f"{fname} missing 24-28px compact rules"
        assert not any(44 in _px_vals(b, r"min-block-size|block-size") for s, b, _ in rules if any(k in s for k in (".v9-pk-", ".v9-notif-", ".v9-lease-", ".v9-select", ".v9-nav-btn"))), f"44px bloat in {fname}"

    probe = r"""
const pdDlg = seed("dialog", "v9ProfileDrawer");
["profile", "settings", "about", "newsfeed", "issue"].forEach((s) => {
  const tab = seed("button", `v9DrawerTab_${s}`, pdDlg, { "data-drawer-tab": s });
  const pan = seed("section", `v9DrawerPanel_${s}`, pdDlg, { "data-drawer-panel": s });
  if (s === "newsfeed") seed("div", "v9DrawerNewsfeedSlot", pan).innerHTML = "<p>feed slot</p>";
  if (s === "issue") seed("div", "v9DrawerIssueSlot", pan).innerHTML = "<p>report slot</p>";
});
seed("span", "v9AboutInstalled"); const lat = seed("span", "v9AboutLatest"); seed("span", "v9AboutBadge");
seed("div", "v9AboutNotes"); seed("span", "v9AboutNotesSource");
V9.AboutModal.render({ version_info: { installed_version: "5.2.1", latest_tag: "unknown", latest_version: "unknown" } });
const hSec = seed("section", "v9AboutHealthSection"); seed("span", "v9HealthDrawerTitle", hSec); seed("span", "v9HealthSummary", hSec);
const hBody = seed("div", "v9HealthBody", hSec);
V9.ProfileDrawer.renderHealthDrawer({
  code_health: { modular_hygiene: { compliant_500: 10, total_modules: 12, watchlist_and_exceptions: [{ name: "src/agy_nexus/session_status.py", lines: 480, symbols: 22, long_functions: 0, status: "ok" }] }, polyglot_health: { total_symbols: 500 } },
  routing_telemetry: { active_slots: 4 }, backup_321: { status_label: "SYNCED" },
});
const hThs = hBody.querySelectorAll("th").map((x) => x.textContent.trim());
const hCol0 = hBody.querySelector("tbody")?.querySelector("td")?.textContent?.trim() || "";
const lList = seed("div", "v9LeasesList"); seed("span", "v9LeaseTierSummary");
V9.LeaseUI.renderLeaseSection([{ lease_id: "l-1", match_code: "M9K2", token_prefix: "nxl_secret_tok", scope: "read_only", standing: true, session_count: 1 }], null, null, {}, {});
V9.ProfileDrawer.switchSection("newsfeed");
const nfHtml = document.getElementById("v9DrawerNewsfeedSlot").innerHTML;
const nfText = document.getElementById("v9DrawerNewsfeedSlot").textContent;
V9.ProfileDrawer.switchSection("issue");
const isHtml = document.getElementById("v9DrawerIssueSlot").innerHTML;
const isText = document.getElementById("v9DrawerIssueSlot").textContent;
console.log(JSON.stringify({ latest: lat.textContent, hThs, hCol0, leaseText: lList.textContent, nfHtml, nfText, isHtml, isText }));
"""
    res = _run_lock_vm(tmp_path, "wave2_profile_drawer.cjs", probe, extra_files=["v9_lease_ui.js", "v9_passkeys.js"])
    assert res["latest"].strip() and all(bad not in res["latest"].lower() for bad in w2["forbidden_about_latest"]), f"Bad #v9AboutLatest: {res['latest']!r}"
    assert res["hThs"] == w2["health_headers"], f"Health table cols {res['hThs']} != {w2['health_headers']}"
    assert "session_status.py" in res["hCol0"] and w2["health_stripped_prefix"] not in res["hCol0"]
    assert w2["lease_match_code"] in res["leaseText"] and w2["lease_secret_prefix"] not in res["leaseText"]
    for stub in w2["forbidden_stub_texts"]:
        assert stub not in res["nfText"].lower() and stub not in res["isText"].lower() and stub not in v9_html.lower()
    assert any(k in res["nfText"].lower() for k in ("release", "price book", "catalog", "5.2.1"))
    assert "github.com" in res["isHtml"].lower() and any(k in res["isText"].lower() for k in ("issue", "diagnostic", "5.2.1"))


def test_ui_lock_wave2_analytics_heatmap_tables_and_scoped(tmp_path: Path) -> None:
    """Enforce Items 7, 8, 9, 10: dual-pinned heatmap rails, non-wrapping subtools, model mobile fit, no err chevron, Peak Dec D."""
    w2 = UI_LOCK["wave2"]["analytics_and_tables"]
    probe = r"""
const b = JSON.parse(JSON.stringify(V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0)));
window.innerWidth = 1440; V9.state.bundle = b; V9.Heatmap.renderHeatmap(b);
const host = document.getElementById("v9HeatHost");
const rails = host.querySelector(".v9-heat-rails"), scroll = host.querySelector(".v9-heat-scroll");
const leftRail = host.querySelector(".v9-heat-dow-left"), rightRail = host.querySelector(".v9-heat-dow-right");
const geomDesk = V9.Heatmap.resolveGridGeometry(53, { clientWidth: 1360 });
const geomFold = V9.Heatmap.resolveGridGeometry(53, { clientWidth: 800 });
const geomMob = V9.Heatmap.resolveGridGeometry(53, { clientWidth: 360 });
const yb = JSON.parse(JSON.stringify(V9.DemoAdapter.getDemoStatsBundle("year", "to_date", 0)));
V9.Heatmap.renderHeatmap(yb);
const monthsEl = host.querySelector(".v9-heat-months");
const yScroll = host.querySelector(".v9-heat-scroll");
const clipCheck = {
  hasMonthsEl: Boolean(monthsEl),
  hasClipApi: typeof V9.Heatmap.syncMonthClip === "function",
  at200_120_hidden: false,
  at200_240_visible: false,
  at0_0_visible: false,
};
if (monthsEl && yScroll) {
  const labels = Array.from(monthsEl.children || []);
  const mkLbl = () => { const s = document.createElement("span"); s.className = "v9-heat-month"; monthsEl.appendChild(s); return s; };
  const l0 = labels[0] || mkLbl(), l1 = labels[1] || mkLbl(), l2 = labels[2] || mkLbl();
  const prepLbl = (el, x) => {
    el.offsetWidth = 24; el.offsetLeft = x;
    el.style.left = `${x}px`; el.style.insetInlineStart = `${x}px`;
    el.dataset.x = String(x);
    el.getBoundingClientRect = () => ({ left: x - yScroll.scrollLeft, right: x - yScroll.scrollLeft + 24, width: 24 });
  };
  prepLbl(l0, 0); prepLbl(l1, 120); prepLbl(l2, 240);
  yScroll.clientWidth = 320;
  yScroll.getBoundingClientRect = () => ({ left: 0, right: 320, width: 320 });
  const triggerClip = () => {
    if (typeof V9.Heatmap.syncMonthClip === "function") V9.Heatmap.syncMonthClip(host);
    yScroll.dispatchEvent({ type: "scroll", target: yScroll, bubbles: false });
    if (typeof yScroll.onscroll === "function") yScroll.onscroll({ type: "scroll", target: yScroll });
  };
  const isHiddenLbl = (el) => Boolean(
    el.hidden || el.classList.contains("hidden") || el.classList.contains("is-clipped") || el.classList.contains("is-hidden")
    || el.style?.visibility === "hidden" || el.style?.display === "none" || String(el.style?.opacity) === "0"
  );
  yScroll.scrollLeft = 200;
  triggerClip();
  clipCheck.at200_120_hidden = isHiddenLbl(l1);
  clipCheck.at200_240_visible = !isHiddenLbl(l2);
  yScroll.scrollLeft = 0;
  triggerClip();
  clipCheck.at0_0_visible = !isHiddenLbl(l0);
}
V9.state.bundle = b;
b.error_summary = Object.assign({}, b.error_summary || {}, {
  total_errors: 5, total_calls: 200,
  stream_drops: { total: 2, by_hop: {} },
  by_category: [{ key: "timeout_stream_drop", count: 2, pct_of_calls: 1.0, sources: ["ide"] }],
});
V9.ErrorsCard.render(b);
const errRow = elems.v9ErrorsCard.querySelector("tbody")?.querySelector('[data-v9-open-drops="1"]') || elems.v9ErrorsCard.querySelector("tbody")?.querySelector("tr");
const cadRes = V9.Billing.buildCadenceWhiskerOption(b, "steps", V9.Charts.readThemeTokens(), 900);
const scopedB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");
V9.ProjectView.renderProjectKpis(scopedB);
console.log(JSON.stringify({
  hasRails: Boolean(rails && leftRail && rightRail && scroll),
  railsContainKids: Boolean(rails && rails.contains(leftRail) && rails.contains(scroll) && rails.contains(rightRail)),
  railsOutsideScroll: Boolean(scroll && !scroll.contains(leftRail) && !scroll.contains(rightRail)),
  geomDesk, geomFold, geomMob, clipCheck,
  errHtml: errRow?.innerHTML || "", errText: errRow?.textContent || "",
  cadSub: cadRes?.subNote || "", kpiText: elems.v9KpiGrid.textContent || "",
}));
"""
    res = _run_lock_vm(tmp_path, "wave2_analytics.cjs", probe)
    assert res["hasRails"] and res["railsContainKids"] and res["railsOutsideScroll"], f"Heatmap rails broken: {res}"
    assert 16 <= res["geomDesk"]["cellPx"] <= 18 and res["geomDesk"]["gridW"] >= 1100
    assert res["geomFold"]["cellPx"] + res["geomFold"]["gapPx"] >= 11
    assert res["geomMob"]["cellPx"] + res["geomMob"]["gapPx"] >= 11
    assert res["clipCheck"]["hasMonthsEl"], f"Heatmap missing {w2['heatmap_months_selector']}: {res['clipCheck']}"
    assert res["clipCheck"]["at200_120_hidden"], f"Scrolled-past month label x=120 must hide at scrollLeft=200: {res['clipCheck']}"
    assert res["clipCheck"]["at200_240_visible"], f"Visible month label x=240 must remain visible at scrollLeft=200: {res['clipCheck']}"
    assert res["clipCheck"]["at0_0_visible"], f"Month label x=0 must remain visible at scrollLeft=0: {res['clipCheck']}"
    assert w2["errors_forbidden_chevron"] not in res["errText"] and "v9-err-chev" not in res["errHtml"]
    for bad in w2["cadence_forbidden_substrings"]:
        assert bad not in res["cadSub"], f"Forbidden cadence subtitle {bad!r}: {res['cadSub']!r}"
    assert all(bad not in _read_v9("v9_charts.js") for bad in w2["cadence_forbidden_substrings"])
    assert w2["project_peak_forbidden_prefix"] not in res["kpiText"] and re.search(r"Peak [A-Z][a-z]{2} \d{1,2}(?!\d)", res["kpiText"])

    an_rules = _extract_css_rules(_read_v9("v9_analytics.css"))
    tbl_rules = _extract_css_rules(_read_v9("v9_tables_singleline.css"))
    cat_rules = _extract_css_rules(_read_v9("v9_catalog_banner.css"))

    assert any(".v9-heat-dow-right" in sel and re.search(r"display\s*:\s*none", body) and _has_at(at, r"max-width\s*:\s*767px") for sel, body, at in an_rules)
    assert any(
        w2["heatmap_months_selector"] in sel and re.search(r"overflow(?:-x)?\s*:\s*hidden", body)
        for sel, body, _at in an_rules
    ), f"{w2['heatmap_months_selector']} must set overflow: hidden in v9_analytics.css"
    for sel, body, at in tbl_rules:
        if _has_at(at, r"max-width\s*:\s*639px") and "#v9WireCallsHost" in sel and "overflow-wrap: anywhere" in body:
            pytest.fail(f"#v9WireCallsHost still wraps anywhere at <=639px: {sel} -> {body}")
    assert any(
        ("top_mcp_subtools" in sel or "#v9WireCallsHost" in sel) and "white-space: nowrap" in body
        and any(v >= w2["subtools_min_col1_px"] for v in _px_vals(body, r"min-inline-size|min-width"))
        for sel, body, at in (tbl_rules + an_rules) if _has_at(at, r"max-width\s*:\s*639px")
    ), "Sub-tools col 1 must enforce nowrap and min-inline-size >= 170px at <=639px"
    assert any(
        '[data-v9-table="models"]' in sel and (".v9-col-share-caliper" in sel or ".v9-bar-cell" in sel or 'data-col="share"' in sel)
        for sel, _b, at in tbl_rules if _has_at(at, r"max-width\s*:\s*639px")
    ), "[data-v9-table='models'] must tune col1 + share at <=639px to prevent CALLS slicing"
    if w2["forbidden_adj_redirected_and_diverged"]:
        for sel, body, _at in cat_rules:
            if 'data-adj="diverged"' in sel or 'data-adj="redirected"' in sel:
                assert not re.search(r"font-weight\s*:\s*(?:600|700)\b", body), f"carbon-sentinel adj pill uses bold weight: {sel} -> {body}"
                if ".is-plain" in sel or ".v9-sub-adj-mobile" in sel:
                    assert not re.search(r"color\s*:\s*var\(--text-primary\)", body), f"plain/mobile adj pill uses --text-primary: {sel} -> {body}"
    assert any(
        '[data-v9-table="sessions"]' in sel and _has_at(at, r"max-width\s*:\s*1099px")
        and any(v <= w2["sessions_share_max_narrow_px"] for v in _px_vals(body, r"min-inline-size|min-width"))
        for sel, body, at in tbl_rules
    ), "[data-v9-table='sessions'] share col must compact <160px at <=1099px"


def test_ui_lock_wave2_billing_other_projects_and_titles(tmp_path: Path) -> None:
    """Enforce Items 11, 12, 13: 860px billing fit, MKT VALUE & ledger clamp, mobile break-even scroll, Slate child rows & friendly names."""
    w2 = UI_LOCK["wave2"]["billing_and_projects"]
    bc_rules = _extract_css_rules(_read_v9("v9_billing_client.css"))
    an_rules = _extract_css_rules(_read_v9("v9_analytics.css"))
    tr_rules = _extract_css_rules(_read_v9("v9_tables_and_rail.css"))

    assert any(
        (".v9-col-share-caliper" in sel or ".v9-bar-cell" in sel)
        and _has_at(at, r"min-width\s*:\s*768px") and _has_at(at, r"max-width\s*:\s*1150px")
        and any(0 < v <= w2["tablet_caliper_max_px"] for v in _px_vals(body, r"(?:min-|max-)?(?:inline-size|width)"))
        for sel, body, at in bc_rules
    ), f"v9_billing_client.css must compact .v9-col-share-caliper / .v9-bar-cell <={w2['tablet_caliper_max_px']}px for 768-1150px"
    assert any(
        "daily_cost_models" in sel and ":last-child" in sel
        and _has_at(at, r"min-width\s*:\s*768px") and _has_at(at, r"max-width\s*:\s*1150px")
        and re.search(r"min-(?:inline-size|width)\s*:\s*0(?:px|rem)?\b", body)
        for sel, body, at in bc_rules
    ), "v9_billing_client.css must override daily_cost_models :last-child min-inline-size: 0 for 768-1150px"
    assert any(
        "daily_cost_models" in sel and ":first-child" in sel
        and _has_at(at, r"max-width\s*:\s*639px")
        and any(0 < v <= w2["daily_model_mobile_col1_max_px"] for v in _px_vals(body, r"max-inline-size|max-width"))
        for sel, body, at in bc_rules
    ), f"v9_billing_client.css must cap daily_cost_models :first-child <={w2['daily_model_mobile_col1_max_px']}px at <=639px"
    assert any(
        "daily_cost_models" in sel
        and ("nth-child(2)" in sel or ".v9-col-share-caliper" in sel or ".v9-bar-cell" in sel or 'data-col="share"' in sel)
        and _has_at(at, r"max-width\s*:\s*639px")
        for sel, _body, at in bc_rules
    ), "v9_billing_client.css must frame daily_cost_models Col 2 share at <=639px"
    assert any(
        ".v9-ledger-title" in sel and not _has_at(at, r"max-width\s*:\s*639px")
        and "text-overflow: ellipsis" in body and "overflow: hidden" in body
        and bool(_px_vals(body, r"max-inline-size|max-width") or _rem_vals(body, r"max-inline-size|max-width"))
        for sel, body, at in bc_rules
    ), ".v9-ledger-title must clamp with ellipsis outside <=639px"
    assert any(
        ".v9-billing-table" in sel and _has_at(at, r"max-width\s*:\s*639px")
        and any(v >= w2["mobile_billing_table_min_px"] for v in _px_vals(body, r"min-inline-size|min-width"))
        for sel, body, at in an_rules
    ), ".v9-billing-table must scroll with min-inline-size >= 500px at <640px"
    assert any(
        ".v9-proj-other-child" in sel and (w2["other_child_indent_rem"] in _rem_vals(body, r"padding-inline-start|padding-left") or 24 in _px_vals(body, r"padding-inline-start|padding-left"))
        for sel, body, _at in (tr_rules + bc_rules)
    ), ".v9-proj-other-child must indent 1.5rem (24px)"

    probe = r"""
const homeB = JSON.parse(JSON.stringify(V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0)));
const twelve = Array.from({ length: 12 }, (_, i) => ({
  project_id: `p-${i}`, project_name: `Project ${i}`, color_slot: i % 3,
  window_steps: 1000 - i * 40, window_tokens: 40000 - i * 1500, window_cost_usd: 50 - i * 2,
  share_pct: 8 - i * 0.4, active_sessions_count: 1, total_sessions: 1, last_updated_ts: 1765000000,
}));
homeB.project_hierarchy.top_projects = twelve;
homeB.home_billing.project_cost_rows = twelve.map((p) => ({ ...p, steps: p.window_steps, tokens: p.window_tokens, market_value_usd: p.window_cost_usd, direct_api_usd: 0 }));
V9.state.bundle = homeB; V9.state.showOtherProjects = true;
V9.ProjectView.renderTopProjectsTable(homeB);
V9.BillingClient.render(homeB);
elems.v9ClientBillingHost.querySelector(".v9-proj-rollup-btn")?.click?.();
const grabChildCols = (root) => (root?.querySelectorAll(".v9-proj-other-child, .is-deprecated-child") || []).map((tr) => (tr.querySelector(".v9-swatch-dot, .v9-opp-swatch")?.getAttribute("style") || "").toLowerCase());
const topChildCols = grabChildCols(document.getElementById("v9ProjTableBody"));
const billChildCols = grabChildCols(elems.v9ClientBillingHost);
const scopedB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");
V9.BillingClient.render(scopedB);
const ledTbl = elems.v9ClientBillingHost.querySelector('table[data-v9-table="billing_sessions"]');
const ledThs = ledTbl?.querySelector("thead")?.querySelectorAll("th") || [];
const lastTh = ledThs[ledThs.length - 1];
const ledHide = lastTh?.querySelector?.(".v9-hide-sm")?.textContent || "";
const ledShow = lastTh?.querySelector?.(".v9-show-sm")?.textContent || "";
console.log(JSON.stringify({ ledHide, ledShow, topChildCols, billChildCols }));
"""
    res = _run_lock_vm(tmp_path, "wave2_billing.cjs", probe)
    assert res["ledHide"] == w2["billing_sessions_full_hdr"], f"Expected .v9-hide-sm={w2['billing_sessions_full_hdr']!r}, got {res}"
    assert res["ledShow"] == w2["billing_sessions_compact_hdr"], f"Expected .v9-show-sm={w2['billing_sessions_compact_hdr']!r}, got {res}"
    assert res["topChildCols"] and all(any(hx in st for hx in w2["other_child_slate_hex"]) for st in res["topChildCols"])
    assert res["billChildCols"] and all(any(hx in st for hx in w2["other_child_slate_hex"]) for st in res["billChildCols"])

    pmap = {"proj-oaw": {"name": w2["canonical_project_name"], "workspace_paths": ["/workspace/open-agentic-workbench"]}}
    _, pname_ws, _ = stats_series.resolve_canonical_project({"project_id": w2["canonical_project_slug"]}, pmap)
    _, pname_slug, _ = stats_series.resolve_canonical_project({"project_id": "open-agentic-workbench"}, pmap)
    assert pname_ws == w2["canonical_project_name"], f"Expected {w2['canonical_project_name']!r}, got {pname_ws!r}"
    assert pname_slug == w2["canonical_project_name"], f"Expected {w2['canonical_project_name']!r}, got {pname_slug!r}"


def test_ui_lock_wave2_handoffs_relays_docs_and_auth(tmp_path: Path) -> None:
    """Enforce Items 14, 15, 16: Handoffs loading/ellipsis, Wave 3C Relays drawer & single top-bar scope, list bottom pad, 860px gallery, mobile auth card."""
    w2 = UI_LOCK["wave2"]["handoffs_relays_docs_auth"]
    notes_rules = _extract_css_rules(_read_v9("v9_workspace_notes.css"))
    cockpit_rules = _extract_css_rules(_read_v9("v9_cockpit.css"))
    ws_rules = _extract_css_rules(_read_v9("v9_workspace.css"))
    shell_rules = _extract_css_rules(_read_v9("v9_shell.css"))

    probe = r"""
ctx.document.removeEventListener = ctx.document.removeEventListener || (() => {});
ctx.matchMedia = (q) => ({ matches: String(q || "").includes("819") && Number(ctx.innerWidth || 0) < 820, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });

const host = seed("div", "v9HandoffsHost");
V9.state.demoMode = false; V9.state.sessionUnlocked = true;
V9.state.notesData = null; V9.state.wsTree = null; V9.state.wsTreeLoading = true;
V9.HandoffsView.render(host);
const loadingText = host.textContent || "";
V9.state.wsTreeLoading = false;
const longTitle = Array.from({ length: 30 }, () => "wordalpha").join(" ");
V9.state.notesData = {
  handoff_tickets: [
    { handoff_id: "h-1", title: longTitle, status: "STAGED", summary: "Brief summary" },
    { handoff_id: "h-2", title: "Second Handoff", status: "IN_WORK" },
  ],
};
V9.HandoffsView.render(host);
const legacyHoCards = (host.querySelectorAll(".v9-handoff-card") || []).length;
const hoRows = host.querySelectorAll(".v9-ho-row") || [];
const hoRowClasses = hoRows.map((r) => r.className || "");
const renderedSum = hoRows[0]?.querySelector(".v9-ws-notes-summary")?.textContent || "";

ctx.innerWidth = 860;
hoRows[0]?.click();
const hoDrawer = host.querySelector("#v9HandoffDrawer");
const hoMain = host.querySelector(".v9-handoffs-main");
const hoScrim = host.querySelector(".v9-ho-scrim");
const hoDeskOpen = Boolean(V9.HandoffDrawer?.isOpen?.());
const hoDeskAriaModal = hoDrawer?.getAttribute("aria-modal") || "";
const hoDeskMainInert = Boolean(hoMain && (hoMain.inert || hoMain.getAttribute("inert") !== null));
const hoDeskScrimOpen = Boolean(hoScrim && hoScrim.classList.contains("is-open") && !hoScrim.hidden);
const hoDeskTitle = hoDrawer?.querySelector("#v9HandoffDrawerTitle")?.textContent || "";
const hoActionBtns = (hoDrawer?.querySelector(".v9-ws-relay-actions")?.querySelectorAll("button") || []).map((b) => b.className || "");

hoRows[1]?.click();
const hoDeskTitleSecond = hoDrawer?.querySelector("#v9HandoffDrawerTitle")?.textContent || "";

ctx.innerWidth = 390;
ctx.dispatchEvent({ type: "resize" });
const hoMobAriaModal = hoDrawer?.getAttribute("aria-modal") || "";
const hoMobMainInert = Boolean(hoMain && (hoMain.inert || hoMain.getAttribute("inert") !== null));
const hoMobScrimOpen = Boolean(hoScrim && hoScrim.classList.contains("is-open") && !hoScrim.hidden);
V9.HandoffDrawer?.close?.({ restoreFocus: false });
const hoClosedAfter = !V9.HandoffDrawer?.isOpen?.();

const relaysHost = seed("div", "v9RelaysHost", elems.v9RelaysView);
const noteBundle = {
  ok: true,
  active_projects: [{ project_id: "agy-nexus-mcp", label: "agy-nexus-mcp", count: 2 }],
  project_statuses: [{ project_id: "agy-nexus-mcp", project_name: "agy-nexus-mcp", working_on_now: "Wave 3C", up_next: "Verify" }],
  handoff_tickets: [{ ticket_id: "t-1", project_id: "agy-nexus-mcp", status: "STAGED", title: "Finish cutover", age: "1h ago" }],
  messages: [
    {
      id: "n-1", kind: "FYI", area: "ui", summary: "Relay test one", scope: "oaw", recipient_count: 2,
      sender_project_id: "agy-nexus-mcp", sender_tag: "@agy-nexus-mcp", what_and_why: "Body one",
      my_status: "unseen", counts: { read: 0, skipped: 0, unseen: 1 },
    },
    {
      id: "n-2", kind: "HANDOFF", area: "ui", summary: "Relay test two", scope: "directed", recipient_count: 1,
      sender_project_id: "agy-nexus-mcp", sender_tag: "@agy-nexus-mcp", what_and_why: "Body two",
      my_status: "unseen", counts: { read: 0, skipped: 0, unseen: 1 },
    },
  ],
  counts: { active_30d_count: 2, unread_count: 2, directed_count: 1, stale_count: 0, superseded_count: 0, active_projects_count: 1 },
};
ctx.fetch = async () => ({ ok: true, status: 200, json: async () => noteBundle });
V9.apiFetch = async () => noteBundle;
V9.state.soloProject = "";
(async () => {
  await V9.WorkspaceNotes.loadAndRender(relaysHost);
  const sel = relaysHost.querySelector("#v9WsNotesProjSelect");
  const hasProjChip = Boolean(relaysHost.querySelector(".v9-ws-notes-proj-chip"));
  const unreadChk = relaysHost.querySelector("#v9WsNotesUnreadChk");
  const historyChk = relaysHost.querySelector("#v9WsNotesHistoryChk");
  const unreadInSwitch = Boolean(unreadChk && unreadChk.closest(".v9-switch-pill")?.tagName === "LABEL");
  const historyInSwitch = Boolean(historyChk && historyChk.closest(".v9-switch-pill")?.tagName === "LABEL");
  const statusBoard = relaysHost.querySelector(".v9-ws-notes-status-board");
  const statusBoardOpen = Boolean(statusBoard && statusBoard.open);
  const rows = relaysHost.querySelectorAll(".v9-ws-notes-row") || [];
  const unscopedTitle = relaysHost.querySelector(".v9-ws-notes-title")?.textContent || "";

  ctx.innerWidth = 860;
  rows[0]?.click();
  const drawer = relaysHost.querySelector("#v9RelayDrawer");
  const mainEl = relaysHost.querySelector(".v9-ws-relays-main");
  const scrimEl = relaysHost.querySelector(".v9-ws-relay-scrim");
  const deskOpen = Boolean(V9.RelayDrawer?.isOpen?.());
  const deskAriaModal = drawer?.getAttribute("aria-modal") || "";
  const deskMainInert = Boolean(mainEl && (mainEl.inert || mainEl.getAttribute("inert") !== null));
  const deskScrimOpen = Boolean(scrimEl && scrimEl.classList.contains("is-open") && !scrimEl.hidden);
  const deskTitleFirst = drawer?.querySelector("#v9RelayDrawerTitle")?.textContent || "";

  rows[1]?.click();
  const deskTitleSecond = drawer?.querySelector("#v9RelayDrawerTitle")?.textContent || "";

  ctx.innerWidth = 390;
  ctx.dispatchEvent({ type: "resize" });
  const mobAriaModal = drawer?.getAttribute("aria-modal") || "";
  const mobMainInert = Boolean(mainEl && (mainEl.inert || mainEl.getAttribute("inert") !== null));
  const mobScrimOpen = Boolean(scrimEl && scrimEl.classList.contains("is-open") && !scrimEl.hidden);
  V9.RelayDrawer?.close?.({ restoreFocus: false });

  V9.state.soloProject = "agy-nexus-mcp";
  await V9.WorkspaceNotes.loadAndRender(relaysHost);
  const scopedTitle = relaysHost.querySelector(".v9-ws-notes-title")?.textContent || "";
  const scopedHasProjSelect = Boolean(relaysHost.querySelector("#v9WsNotesProjSelect"));

  console.log(JSON.stringify({
    loadingText, legacyHoCards, hoRowClasses, renderedSum, fullLen: longTitle.length,
    hoDeskOpen, hoDeskAriaModal, hoDeskMainInert, hoDeskScrimOpen, hoDeskTitle, hoDeskTitleSecond,
    hoActionBtns, hoMobAriaModal, hoMobMainInert, hoMobScrimOpen, hoClosedAfter,
    relaysHtml: relaysHost.innerHTML || "",
    hasProjSelect: Boolean(sel),
    hasProjChip, unreadInSwitch, historyInSwitch,
    hasStatusBoard: Boolean(statusBoard), statusBoardOpen,
    rowCount: rows.length, unscopedTitle, scopedTitle, scopedHasProjSelect,
    deskOpen, deskAriaModal, deskMainInert, deskScrimOpen, deskTitleFirst, deskTitleSecond,
    mobAriaModal, mobMainInert, mobScrimOpen,
  }));
})().catch((e) => { console.error(e); process.exit(1); });
"""
    res = _run_lock_vm(tmp_path, "wave2_handoffs.cjs", probe, extra_files=["v9_handoff_drawer.js", "v9_relay_drawer.js", "v9_workspace_notes.js"])
    assert w2["handoffs_empty_race_forbidden"] not in res["loadingText"]
    assert "loading" in res["loadingText"].lower()
    assert res["legacyHoCards"] == 0, f"Deleted .v9-handoff-card must stay removed: {res['legacyHoCards']}"
    assert len(res["hoRowClasses"]) == 2 and all(
        w2["handoffs_inbox_row_class"] in c and "v9-ws-notes-row" in c for c in res["hoRowClasses"]
    ), f"Expected 2 Wave 3D .{w2['handoffs_inbox_row_class']} (.v9-ws-notes-row) rows: {res['hoRowClasses']}"
    r_sum = " ".join(res["renderedSum"].split())
    assert len(r_sum) == res["fullLen"] and not r_sum.endswith("..."), (
        f"Handoff title in .v9-ws-notes-summary must preserve full text in DOM for CSS ellipsis: len={len(r_sum)} vs {res['fullLen']}: {r_sum!r}"
    )
    assert res["hoDeskOpen"] and res["hoDeskAriaModal"] == "false" and not res["hoDeskMainInert"] and not res["hoDeskScrimOpen"], (
        f"At >=820px, #{w2['handoffs_drawer_id']} must open non-modal leaving left inbox clickable: {res}"
    )
    assert " ".join(res["hoDeskTitle"].split()) == r_sum and res["hoDeskTitleSecond"] == "Second Handoff", (
        f"Clicking .{w2['handoffs_inbox_row_class']} at >=820px must open/update #{w2['handoffs_drawer_id']}: {res}"
    )
    assert res["hoMobAriaModal"] == "true" and res["hoMobMainInert"] and res["hoMobScrimOpen"] and res["hoClosedAfter"], (
        f"At <820px, #{w2['handoffs_drawer_id']} must switch to modal sheet with scrim & inert main: {res}"
    )
    assert res["hoActionBtns"], f"#{w2['handoffs_drawer_id']} must render action buttons in .v9-ws-relay-actions"
    assert all("v9-card-action-btn" in cls and "v9-btn-primary" not in cls for cls in res["hoActionBtns"]), (
        f"#{w2['handoffs_drawer_id']} .v9-ws-relay-actions buttons must use .v9-card-action-btn (not .v9-btn-primary): {res['hoActionBtns']}"
    )

    assert any(
        ".v9-ws-notes-summary" in s
        and re.search(r"white-space\s*:\s*nowrap", b)
        and re.search(r"overflow\s*:\s*hidden", b)
        and re.search(r"text-overflow\s*:\s*ellipsis", b)
        for s, b, _ in notes_rules
    ), ".v9-ws-notes-summary must apply nowrap + overflow:hidden + text-overflow:ellipsis"
    assert any(
        ".v9-ws-relay-actions" in s
        and re.search(r"display\s*:\s*flex", b)
        and re.search(r"align-items\s*:\s*center", b)
        for s, b, _ in notes_rules
    ), ".v9-ws-relay-actions must define flex action bar layout in slide-out drawer"

    handoffs_js = _read_v9("v9_handoffs_view.js")
    handoff_drawer_js = _read_v9("v9_handoff_drawer.js")
    notes_js = _read_v9("v9_workspace_notes.js")
    drawer_js = _read_v9("v9_relay_drawer.js")
    notes_css = _read_v9("v9_workspace_notes.css")
    for forbidden_ho in w2["handoffs_forbidden_legacy_classes"]:
        assert forbidden_ho not in handoffs_js and forbidden_ho not in handoff_drawer_js and forbidden_ho not in notes_css, (
            f"Deleted Handoffs class {forbidden_ho!r} must stay removed in Wave 3D 2-line + drawer mode"
        )
    assert "v9-ws-notes-toolbar" in notes_js and any(".v9-ws-notes-toolbar" in s for s, _b, _ in notes_rules), (
        ".v9-ws-notes-toolbar must exist in v9_workspace_notes.js and v9_workspace_notes.css"
    )
    assert w2["relays_forbidden_pill_class"] not in notes_js and w2["relays_forbidden_pill_class"] not in res["relaysHtml"], (
        f"Forbidden Relays pill class {w2['relays_forbidden_pill_class']!r} still present"
    )
    forbidden_sel = w2["relays_forbidden_proj_select_id"]
    assert forbidden_sel not in notes_js and not res["hasProjSelect"] and not res["scopedHasProjSelect"] and not res["hasProjChip"], (
        f"Relays must use single Row 1 top-bar scope without #{forbidden_sel} or .v9-ws-notes-proj-chip"
    )
    assert res["unscopedTitle"] == "Relays" and res["scopedTitle"] == "AGY Nexus MCP · Relays", (
        f"Unexpected Relays top-bar scope titles: {res['unscopedTitle']!r} / {res['scopedTitle']!r}"
    )
    assert res["unreadInSwitch"] and res["historyInSwitch"], (
        "Relays #v9WsNotesUnreadChk and #v9WsNotesHistoryChk must sit inside <label class='...v9-switch-pill...'>"
    )

    assert w2["relays_status_board_removed"] is True
    assert not res["hasStatusBoard"], "Superseded Relays Project Status board must stay removed"
    assert not any(".v9-ws-notes-status-board" in s for s, _b, _ in notes_rules) and "v9-ws-notes-status-board" not in notes_js, (
        "Superseded .v9-ws-notes-status-board CSS and JS must stay removed"
    )
    assert any(
        ".v9-ws-notes-section-summary" in s and re.search(r"list-style\s*:\s*none", b)
        for s, b, _ in notes_rules
    ), ".v9-ws-notes-section-summary must set list-style: none"
    assert any(
        ".v9-ws-notes-section-summary" in s and "::before" in s
        for s, _b, _ in notes_rules
    ), ".v9-ws-notes-section-summary::before chevron rule must exist"

    assert w2["relays_slide_out_drawer_mode"] is True
    for forbidden_cls in w2["relays_forbidden_legacy_classes"]:
        assert forbidden_cls not in notes_js and forbidden_cls not in drawer_js and forbidden_cls not in notes_css, (
            f"Superseded Relay class {forbidden_cls!r} must stay removed in Wave 3C slide-out drawer mode"
        )
    assert res["rowCount"] == 2, f"Expected 2 dense .{w2['relays_inbox_row_class']} inbox rows, got {res['rowCount']}"
    assert res["deskOpen"] and res["deskAriaModal"] == "false" and not res["deskMainInert"] and not res["deskScrimOpen"], (
        f"At >=820px, #{w2['relays_drawer_id']} must open non-modal leaving left inbox clickable: {res}"
    )
    assert res["deskTitleFirst"] == "Relay test one" and res["deskTitleSecond"] == "Relay test two", (
        f"Clicking left inbox row at >=820px must update #{w2['relays_drawer_id']}: {res}"
    )
    assert res["mobAriaModal"] == "true" and res["mobMainInert"] and res["mobScrimOpen"], (
        f"At <820px, #{w2['relays_drawer_id']} must switch to full-width modal sheet with scrim & inert main: {res}"
    )

    assert any(".v9-ws-notes-list" in s and "flex-direction: column" in b for s, b, _ in notes_rules)
    assert any(f".{w2['relays_inbox_row_class']}" in s for s, _b, _ in notes_rules)
    assert any(
        ".v9-ws-relay-drawer" in s and _has_at(at, rf"min-width\s*:\s*{w2['relays_drawer_split_min_width_px']}px")
        and re.search(r"position\s*:\s*sticky", b)
        for s, b, at in notes_rules
    ), f".v9-ws-relay-drawer must dock sticky right at >= {w2['relays_drawer_split_min_width_px']}px"
    assert any(
        ".v9-ws-relay-drawer" in s and _has_at(at, rf"max-width\s*:\s*{w2['relays_drawer_sheet_max_width_px']}px")
        and re.search(r"position\s*:\s*fixed", b) and re.search(r"inline-size\s*:\s*100%", b)
        for s, b, at in notes_rules
    ), f".v9-ws-relay-drawer must render full-width fixed sheet at <= {w2['relays_drawer_sheet_max_width_px']}px"
    assert any(
        ".v9-ws-relay-drawer .v9-card-action-btn" in s and f"{w2['relays_quiet_action_height_px']}px" in b
        for s, b, _ in notes_rules
    ), "Relay drawer action pills must stay 28px quiet outline pills"
    assert any(".v9-ws-notes-code" in s and "white-space: pre-wrap" in b and "overflow-wrap: anywhere" in b for s, b, _ in notes_rules)

    min_pad = w2["scroll_list_min_bottom_pad_rem"]
    assert any((".v9-proj-list" in s or ".v9-proj-modal-list" in s) and any(v >= min_pad for v in _rem_vals(b, r"padding-block-end|padding-bottom")) for s, b, _ in cockpit_rules)
    assert any((".v9-doc-body" in s or ".v9-gal-body" in s) and any(v >= min_pad for v in _rem_vals(b, r"padding-block-end|padding-bottom")) for s, b, _ in ws_rules)
    assert any("#v9GalPane" in s and _has_at(at, r"min-width\s*:\s*760px") and _has_at(at, r"max-width\s*:\s*1279px") for s, _b, at in ws_rules)
    assert any(".v9-auth-wrap" in s and _has_at(at, r"max-width\s*:\s*679px") and "border" in b for s, b, at in shell_rules)



