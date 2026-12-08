#!/usr/bin/env python3
"""tests/test_v521_ui_lock_contract.py — Wave-0 v5.2.1 Declarative UI_LOCK & Math Invariants Suite."""
from __future__ import annotations

from datetime import datetime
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

from agy_nexus import config as cfg, stats, telemetry_scanner  # noqa: E402
from test_v520_cockpit_ui import VM_FILES, V9_DIR, WEB_DIR, _NODE_HARNESS, _descendant_ids, _find_by_id, _node_text, _parse_html, _walk_nodes  # noqa: E402
from test_v521_layout_corrections import LAYOUT_VM_FILES  # noqa: E402

UI_LOCK: dict[str, Any] = json.loads((TESTS_DIR / "ui_lock_5_2_1.json").read_text(encoding="utf-8"))


def _norm_hdr(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _resolve_vm_paths(extra_files: list[str] | None = None, *, include_app: bool = False) -> list[str]:
    ordered = [*VM_FILES, *LAYOUT_VM_FILES, "v9_heatmap.js", "v9_about_modal.js"]
    for opt in ("v9_ui_shared.js", "v9_profile_drawer.js"):
        if (V9_DIR / opt).is_file() and opt not in ordered:
            ordered.insert(1, opt)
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


def _run_lock_vm(tmp_path: Path, name: str, test_body: str, *, include_app: bool = False) -> dict[str, Any]:
    load_paths = _resolve_vm_paths(include_app=include_app)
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
    assert "operator" in _node_text(drawer).lower() or any("profile-header" in n["attrs"].get("class", "") for n in _walk_nodes(drawer))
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

    metric_grp = _find_by_id(tree, ch["metric_group_id"])
    short_txts = [_node_text(n).lower() for n in _walk_nodes(metric_grp) if "v9-metric-short" in n["attrs"].get("class", "").split()]
    for bad_s in ch["metric_group_forbidden_short_texts"]:
        assert bad_s not in short_txts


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

def _assert_metric_table_headers(actual: list[str], spec: dict[str, Any], metric: str) -> None:
    assert len(actual) == spec["exact_count"], f"Expected {spec['exact_count']} cols, got {actual}"
    norm = [_norm_hdr(h) for h in actual]
    expected = [*spec["base_headers"], metric, *(spec.get("tail_headers") or [])]
    other_metric = "tokens" if metric == "steps" else "steps"
    assert other_metric not in norm, f"Forbidden inactive metric col {other_metric!r} in {norm}"
    for i, exp in enumerate(expected):
        if exp == "share":
            assert norm[i] == "share" or norm[i].startswith("share · "), f"Unexpected Share header: {actual[i]!r}"
            if "share_allowed_suffix" in spec and "·" in norm[i]:
                assert spec["share_allowed_suffix"] in norm[i], f"Disallowed Share suffix: {actual[i]!r}"
        else:
            assert norm[i] == exp, f"Col {i} mismatch: got {actual[i]!r}, expected {exp!r}"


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
const out = { byMetric: {} };
for (const metric of ["steps", "tokens"]) {
  V9.state.metric = metric; V9.state.bundle = b;
  V9.WorkloadTables.renderModelSection(b); V9.WorkloadTables.renderSubagentSection(b); V9.ProjectView.renderTopProjectsTable(b);
  const mTbl = document.querySelector('table[data-v9-table="models"]');
  const sTbl = document.querySelector('table[data-v9-table="subagents"]');
  const pTbl = document.querySelector('table[data-v9-table="projects"]');
  const subModels = (sTbl?.querySelector("tbody")?.querySelectorAll("tr") || []).map((tr) => tr.querySelectorAll("td")[4]?.textContent?.trim() || "");
  out.byMetric[metric] = { modelThs: thTexts(mTbl), modelHtml: mTbl?.innerHTML || "", subThs: thTexts(sTbl), subText: sTbl?.textContent || "", subModels, projThs: thTexts(pTbl), projText: pTbl?.textContent || "" };
}
V9.state.metric = "steps"; V9.state.bundle = b;
V9.Billing.renderBillingCard(b); V9.BillingClient.render(b); V9.Analytics?.renderWireSection?.(b);
const dmTbl = elems.v9DailyModelTableWrap.querySelector('table[data-v9-table="daily_cost_models"]');
const btTbl = elems.v9BillingBody.querySelector('table[data-v9-table="billing_tiers"]');
const bpTbl = elems.v9ClientBillingHost.querySelector('table[data-v9-table="billing_projects"]');
const dmRows = (dmTbl?.querySelector("tbody")?.querySelectorAll("tr") || []).map((tr) => ({ text: tr.textContent.replace(/\s+/g, " ").trim(), calls: tr.querySelectorAll("td")[2]?.textContent?.trim() || "", hasDot: Boolean(tr.querySelector(".v9-swatch-dot")) }));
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
    for metric in ("steps", "tokens"):
        m = res["byMetric"][metric]
        _assert_metric_table_headers(m["modelThs"], tbl_cfg["model_workload"], metric)
        assert "est $" not in m["modelHtml"].lower()
        _assert_metric_table_headers(m["subThs"], tbl_cfg["subagent_workload"], metric)
        for bad in tbl_cfg["subagent_workload"]["forbidden_anywhere"]:
            assert bad not in m["subText"].lower(), f"Forbidden {bad!r} in Subagent Workload"
        assert tbl_cfg["subagent_workload"]["require_other_roles_prefix"] in m["subText"]
        for ml in m["subModels"]:
            if any(tok in ml for tok in ("Hydrogen", "Carbon", "Argon", "Neon")):
                assert "Gemini 4 " in ml or "Gemini 3" in ml, f"Short model label missing Gemini prefix: {ml!r}"
        _assert_metric_table_headers(m["projThs"], tbl_cfg["top_projects"], metric)
        for bad in tbl_cfg["top_projects"]["forbidden_anywhere"]:
            assert bad not in m["projText"].lower(), f"Forbidden {bad!r} in Top Projects"
        assert tbl_cfg["top_projects"]["require_other_projects_prefix"] in m["projText"]

    bill = res["billing"]
    assert [_norm_hdr(x) for x in bill["dmThs"]] == tbl_cfg["daily_cost_models"]["exact_headers"]
    for r in bill["dmRows"]:
        assert "metered gemini api" not in r["text"].lower() and "metered" not in r["text"].lower()
        assert not (r["calls"] == "0" and "$0.00" in r["text"]), f"Zero-call zero-dollar row rendered: {r['text']}"
        if "deprecated" in r["text"].lower():
            assert r["hasDot"], "Deprecated summary row missing .v9-swatch-dot"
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
  el.getAttribute("data-bill-pid") || el.getAttribute("data-proj-id") || el.getAttribute("data-project-id") || "",
  ((/background:\s*([^;"']+)/i.exec(el.querySelector(".v9-swatch-dot")?.getAttribute("style") || "") || [])[1] || "").trim(),
]).filter(([k]) => k));
console.log(JSON.stringify({
  hasApi, topColors, otherCols,
  topTblDots: grabDots(document.getElementById("v9ProjTableBody"), "tr[data-proj-row]"),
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
    """Verify bottom-up largest-first stacking, borderWidth:0, 52w mobile heatmap w/o $, and log wire scatter."""
    probe = r"""
const homeB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0), t = V9.Charts.readThemeTokens();
const [mOpt, sOpt, pOpt] = V9.Charts.buildPrimaryDailyOptions(homeB, "steps", t, 900);
const dmOpt = V9.BillingPoolChart.buildDailyModelCostOption(homeB, { widthPx: 900 });
const bpOpt = V9.BillingProjectChart.buildProjectCostOption(homeB, null, { widthPx: 900 });
const sumArr = (a) => (Array.isArray(a) ? a.reduce((s, v) => s + Number(v || 0), 0) : 0);
const checkStack = (opt) => {
  const bars = (opt?.series || []).filter((s) => s.type === "bar"), totals = bars.map((s) => sumArr(s.data));
  return { count: bars.length, desc: totals.every((v, i) => i === 0 || totals[i - 1] >= v - 1e-6), zeroBorder: bars.every((s) => s.itemStyle?.borderWidth === 0), totals };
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
  stacks: { model: checkStack(mOpt), subagent: checkStack(sOpt), projects: checkStack(pOpt), daily_cost_models: checkStack(dmOpt), billing_projects: checkStack(bpOpt) },
  errClean, heatResults, wireXType: wireOpt?.xAxis?.type || null, wirePts: wireOpt?.series?.[0]?.data?.length || 0,
}));
"""
    res = _run_lock_vm(tmp_path, "cat4_charts.cjs", probe)
    for k, st in res["stacks"].items():
        assert st["count"] > 0 and st["zeroBorder"], f"Zero-border check failed for {k}: {st}"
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

    sub = next(r for r in b["subagent_list"] if r["role"] == "hydrogen-surgeon")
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
const dmAll = dmTbl?.querySelector("tbody")?.querySelectorAll("tr") || [];
const dmRows = dmAll.filter((tr) => tr.classList.contains("v9-row-compact") && !tr.classList.contains("v9-deprecated-child")).map((tr) => {
  const tds = tr.querySelectorAll("td");
  return {
    label: (tds[0]?.querySelector(".v9-cell-main")?.textContent || tds[0]?.textContent || "").replace(/\s+/g, " ").trim(),
    costText: (tds[5]?.textContent || "").trim(), marketText: (tds[6]?.textContent || "").trim(),
    isDepSummary: tr.classList.contains("v9-deprecated-summary-row"),
  };
});
const bpAll = bpTbl?.querySelector("tbody")?.querySelectorAll("tr") || [];
const bpRows = bpAll.filter((tr) => (tr.classList.contains("v9-bill-proj-row") && !tr.classList.contains("v9-proj-other-child")) || tr.classList.contains("v9-proj-rollup-row")).map((tr) => {
  const tds = tr.querySelectorAll("td");
  return {
    pid: tr.getAttribute("data-bill-pid") || "",
    name: (tds[0]?.textContent || "").replace(/\s+/g, " ").trim(),
    costText: (tds[4]?.textContent || "").trim(), marketText: (tds[5]?.textContent || "").trim(),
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
    """Enforce 3-col pool legend (Gemini Pool, Partner Pool, Metered API with 5h/7d) in JS & CSS."""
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


def test_ui_lock_cat1_quiet_row2_chrome() -> None:
    """Enforce quiet tab badges (no --accent-primary) and disabled ::before underline on #v9MetricGroup."""
    css_cfg = UI_LOCK["css_contracts"]
    cockpit_css = (V9_DIR / css_cfg["cockpit_css"]).read_text(encoding="utf-8")
    shell_css = (V9_DIR / css_cfg["shell_css"]).read_text(encoding="utf-8")
    for sel, body, _at in _extract_css_rules(cockpit_css):
        if css_cfg["tab_badge_active_selector"] in sel:
            assert css_cfg["tab_badge_forbidden_token"] not in body, f"Active tab badge uses accent token: {body}"
    metric_override = any(
        "#v9MetricGroup" in sel
        and "::before" in sel
        and re.search(r"(?:display\s*:\s*none|content\s*:\s*none|border-block-end\s*:\s*(?:0|none))", body)
        for sel, body, _at in (_extract_css_rules(cockpit_css) + _extract_css_rules(shell_css))
    )
    assert metric_override, "#v9MetricGroup active button must override/disable ::before accent underline"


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


