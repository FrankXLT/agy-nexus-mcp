#!/usr/bin/env python3
"""tests/test_v560_unified_workload_and_scatter.py — Release 5.6.0 Hermetic Regression Suite."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
V9_DIR = ROOT_DIR / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import difficulty_telemetry, speed_telemetry, web_routes  # noqa: E402
from scripts import build_web_bundles  # noqa: E402

_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_TIERS = ("H", "M", "L")
_HZ_KEYS = ("runs", "clean_pct", "cache_pct", "survival_pct", "rework_rate_pct", "sec_per_step", "median_dur_min", "avg_steps")


@pytest.fixture(autouse=True)
def _isolate_v560_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Hermetically isolate HOME and AGY_* directories to tmp_path."""
    data_dir = tmp_path / "antigravity"
    bg_dir, cfg_dir = data_dir / "sidecar_data" / "ag-bridge-bg", tmp_path / "config"
    for d in (data_dir, bg_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)
    for k, v in (("HOME", tmp_path), ("AGY_DATA_DIR", data_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_BG_DIR", bg_dir)):
        monkeypatch.setenv(k, str(v))
    return tmp_path


def _run_node(tmp_path: Path, script_name: str, js_code: str) -> dict[str, Any]:
    """Execute a hermetic Node VM probe and return parsed JSON from stdout."""
    node_bin = shutil.which("node")
    assert node_bin, "node binary is required for v560 frontend VM regression checks"
    probe = tmp_path / script_name
    probe.write_text(js_code, encoding="utf-8")
    proc = subprocess.run([node_bin, str(probe)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node VM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_difficulty_telemetry_sub_turns_legacy_and_reconciliation() -> None:
    """Verify sub_turns, legacy slot/day fallbacks, retired models, scoped sessions, NaN safety, and L+M+H reconciliation."""
    dates = ["2026-11-28", "2026-12-20", "2026-12-21"]
    projects_map = {"proj_alpha": {"name": "Alpha Engine", "workspace_paths": ["/ws/alpha"]}, "proj_beta": {"name": "Beta Core", "workspace_paths": ["/ws/beta"]}}
    db_convs = {
        "root_a1": {"project_id": "proj_alpha", "title": "Alpha Session 1", "last_updated_ts": 1797854400.0},
        "sub_a1": {"is_subagent": True, "parent_id": "root_a1", "agent_name": "repo-scout", "project_id": "proj_alpha"},
        "sub_a2": {"is_subagent": True, "parent_id": "root_a1", "agent_name": "gemini-surgeon", "project_id": "proj_alpha"},
        "leg_slot": {"is_subagent": True, "parent_id": "root_a1", "agent_name": "lead-architect", "project_id": "proj_alpha"},
        "leg_day": {"project_id": "proj_beta", "title": "Beta Legacy", "last_updated_ts": 1797854400.0},
        "bad_conv": {"is_subagent": True, "parent_id": "root_a1", "agent_name": "test-auditor", "project_id": "proj_alpha"},
    }
    conv_cache = {
        "root_a1": {"sub_turns": [{"date": "2026-12-20", "ts": 1797854400.0, "steps": 6, "tokens": 600, "cost_micros": 1200, "model_key": "gpt_oss_120b", "effort": "M"}]},
        "sub_a1": {"sub_turns": [
            {"date": "2026-12-20", "ts": 1797854400.0, "steps": 4, "tokens": 200, "cost_micros": 400, "model_key": "helium", "effort": "L"},
            {"date": "2026-12-21", "ts": 1797940800.0, "steps": 5, "tokens": 300, "cost_micros": 500, "model_key": "flash_3_8", "effort": "M"},
        ]},
        "sub_a2": {"sub_turns": [{"date": "2026-12-21", "ts": 1797940800.0, "steps": 8, "tokens": 900, "cost_micros": 2100, "model_key": "argon", "effort": "H"}]},
        "leg_slot": {"slot_1h_steps": {"2026-11-28T10": 10}, "slot_1h_tokens": {"2026-11-28T10": 1000}, "slot_1h_cost_micros": {"2026-11-28T10": 3000}, "slot_1h_models": {"2026-11-28T10": {"pro": 3, "flash": 2}}},
        "leg_day": {"day_steps": {"2026-12-20": 7}, "day_tokens": {"2026-12-20": 700}, "day_cost_micros": {"2026-12-20": 1400}, "day_models": {"2026-12-20": {"carbon": 4, "hydrogen": 3}}},
        "bad_conv": {"mtime": float("nan"), "sub_turns": [
            {"date": "2026-12-21", "ts": float("nan"), "steps": None, "tokens": float("inf"), "cost_micros": "oops", "model_key": "hydrogen", "effort": "L"},
            {"date": "2026-12-21", "ts": float("inf"), "steps": 3, "tokens": 90, "cost_micros": 180, "model_key": "hydrogen", "effort": "L"},
        ]},
    }
    unscoped = difficulty_telemetry.build_difficulty_workload_payload(conv_cache=conv_cache, db_convs=db_convs, projects_map=projects_map, dates=dates, s_iso="2026-11-28", e_iso="2026-12-21")
    assert "sessions" not in unscoped and json.dumps(unscoped, allow_nan=False)
    for retired in ("argon", "flash_3_8", "gpt_oss_120b"):
        assert retired in unscoped["models"]["by_key"]
    assert set(unscoped["projects"]["keys"]) == {"proj_alpha", "proj_beta"}

    scoped = difficulty_telemetry.build_difficulty_workload_payload(conv_cache=conv_cache, db_convs=db_convs, projects_map=projects_map, dates=dates, s_iso="2026-11-28", e_iso="2026-12-21", target_pid="proj_alpha")
    json.dumps(scoped, allow_nan=False)
    assert set(scoped["projects"]["keys"]) == {"proj_alpha"} and set(scoped["sessions"]["keys"]) == {"root_a1"}

    for payload in (unscoped, scoped):
        for sec_name in ("models", "subagents", "projects", *(["sessions"] if "sessions" in payload else [])):
            for key, tmap in payload[sec_name]["by_key"].items():
                for metric, series_k in (("steps", "series_steps"), ("tokens", "series_tokens"), ("cost_micros", "series_cost")):
                    assert sum(tmap[t][metric] for t in _TIERS) == sum(sum(tmap[t][series_k]) for t in _TIERS), f"{sec_name}.{key}.{metric}"
                    for b_idx in range(len(dates)):
                        assert all(tmap[t][series_k][b_idx] >= 0 for t in _TIERS)

    alpha = scoped["projects"]["by_key"]["proj_alpha"]
    assert sum(alpha[t]["steps"] for t in _TIERS) == 36 and sum(alpha[t]["tokens"] for t in _TIERS) == 3090
    assert [sum(alpha[t]["series_steps"][i] for t in _TIERS) for i in range(3)] == [10, 10, 16]


def test_speed_horizons_projects_sessions_and_all_presets() -> None:
    """Verify schema_version==2, multi-horizon preset metrics, 5h=None gating, project/session slices, and NaN safety."""
    now_ep = 1798281600.0
    projects_map = {"proj_a": {"name": "Project Alpha", "workspace_paths": ["/ws/a"]}, "proj_b": {"name": "Project Beta", "workspace_paths": ["/ws/b"]}}
    p_hier = {"top_projects": [{"project_id": "proj_a", "color_slot": 0}, {"project_id": "proj_b", "color_slot": 3}]}
    db_convs = {
        "s_a1": {"title": "Alpha Active", "project_id": "proj_a", "last_updated_ts": now_ep - 600},
        "sub_a1": {"is_subagent": True, "parent_id": "s_a1", "agent_name": "gemini-surgeon", "project_id": "proj_a", "last_updated_ts": now_ep - 600},
        "s_a2": {"title": "Alpha Older", "project_id": "proj_a", "last_updated_ts": now_ep - 200000},
        "sub_a2": {"is_subagent": True, "parent_id": "s_a2", "agent_name": "repo-scout", "project_id": "proj_a", "last_updated_ts": now_ep - 200000},
        "s_b1": {"title": "Beta 7d Only", "project_id": "proj_b", "last_updated_ts": now_ep - 172800},
        "sub_b1": {"is_subagent": True, "parent_id": "s_b1", "agent_name": "test-auditor", "project_id": "proj_b", "last_updated_ts": now_ep - 172800},
    }
    conv_cache = {
        "sub_a1": {"sub_turns": [{"date": "2026-12-26", "ts": now_ep - 600, "active_s": 32.0, "steps": 8, "model_key": "hydrogen", "effort": "H", "edit_ops": 4, "rework_loops": 1, "failed_steps": 0, "gross_lines": 20, "surv_lines": 18, "in_tok": 1000, "cache_tok": 800}]},
        "sub_a2": {"sub_turns": [{"date": "2026-12-24", "ts": now_ep - 200000, "active_s": 18.0, "steps": 6, "model_key": "helium", "effort": "M", "edit_ops": 2, "rework_loops": 0, "failed_steps": 0, "gross_lines": 10, "surv_lines": 9, "in_tok": 500, "cache_tok": 400}]},
        "sub_b1": {"sub_turns": [{"date": "2026-12-24", "ts": now_ep - 172800, "active_s": 24.0, "steps": 6, "model_key": "carbon", "effort": "L", "edit_ops": 0, "rework_loops": 0, "failed_steps": 0, "gross_lines": 0, "surv_lines": 0, "in_tok": 400, "cache_tok": 300}]},
    }
    unscoped = speed_telemetry.build_speed_first_pass_payload(conv_cache, db_convs, s_iso="2026-12-01", e_iso="2026-12-31", now_ep=now_ep, projects_map=projects_map, p_hier=p_hier)
    assert unscoped["schema_version"] == 2 and unscoped["scatter_mode"] == "individual" and unscoped["runs"] == [] and unscoped["model_runs"] == [] and unscoped["project_runs"] == [] and unscoped["session_runs"] == [] and unscoped["by_session"] == [] and len(unscoped["scatter_tables"]["p"]) >= 2 and len(unscoped["scatter_runs"]) == 3
    json.dumps(unscoped, allow_nan=False)

    scoped = speed_telemetry.build_speed_first_pass_payload(conv_cache, db_convs, s_iso="2026-12-01", e_iso="2026-12-31", now_ep=now_ep, projects_map=projects_map, target_pid="proj_a", p_hier=p_hier)
    assert scoped["schema_version"] == 2 and scoped["scatter_mode"] == "individual" and scoped["session_runs"] == [] and len(scoped["scatter_tables"]["c"]) == 2 and len(scoped["scatter_runs"]) == 2
    json.dumps(scoped, allow_nan=False)

    for grp in (scoped["by_role"], scoped["by_model"], scoped["by_project"], scoped["by_session"], *scoped["effort_medians"].values()):
        assert grp
        for row in grp:
            hz = row.get("horizons")
            assert isinstance(hz, dict) and set(hz.keys()) == {"span", "7d", "5h"}
            for hk in ("span", "7d", "5h"):
                if hk == "5h" and row.get("runs_5h", 0) == 0:
                    assert hz[hk] is None
                elif hz[hk] is not None:
                    for mk in _HZ_KEYS:
                        assert mk in hz[hk]
    pmap_all = {p["key"]: p for p in unscoped["by_project"]}
    assert pmap_all["proj_a"]["color_slot"] == 0 and pmap_all["proj_b"]["color_slot"] == 3 and pmap_all["proj_b"]["horizons"]["5h"] is None
    assert [p["key"] for p in scoped["by_project"]] == ["proj_a"]
    smap = {s["key"]: s for s in scoped["by_session"]}
    assert smap["s_a2"]["horizons"]["5h"] is None and smap["s_a1"]["horizons"]["5h"] is not None


_WLU_VM_SHIM = r"""
const assert = require("assert"), fs = require("fs"), vm = require("vm"), store = {};
const parseSel = (sel) => {
  const s = String(sel || "").trim();
  if (s.startsWith("#")) return (n) => n.id === s.slice(1);
  if (s.startsWith(".")) return (n) => n.classList.contains(s.slice(1));
  const m = s.match(/^\[([a-zA-Z0-9_-]+)(?:="([^"]*)")?\]$/);
  if (m) return (n) => (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.getAttribute(m[1]) !== null);
  return (n) => n.tagName === s.toUpperCase();
};
function mkNode(tag, id) {
  const attrs = {}, cls = new Set(), ls = {}, children = [];
  if (id) attrs.id = id;
  const node = {
    tagName: tag.toUpperCase(), style: {}, children, parentNode: null, _text: "",
    get id() { return attrs.id || ""; }, set id(v) { attrs.id = String(v); },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get textContent() { return children.length ? children.map((c) => c.textContent).join("") : node._text; },
    set textContent(v) { while (children.length) node.removeChild(children[0]); node._text = String(v ?? ""); },
    get hidden() { return "hidden" in attrs; }, set hidden(v) { if (v) attrs.hidden = ""; else delete attrs.hidden; },
    get firstChild() { return children[0] || null; }, get firstElementChild() { return children[0] || null; },
    get nextSibling() { const p = node.parentNode, i = p ? p.children.indexOf(node) : -1; return i >= 0 ? (p.children[i + 1] || null) : null; },
    get nextElementSibling() { return node.nextSibling; },
    classList: { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), contains: (c) => cls.has(c) },
    setAttribute: (k, v) => { attrs[k] = String(v); if (k === "class") node.className = v; if (k === "id") attrs.id = String(v); },
    getAttribute: (k) => (k === "class" ? node.className : (k in attrs ? attrs[k] : null)),
    removeAttribute: (k) => { delete attrs[k]; },
    appendChild: (ch) => { if (ch.parentNode) ch.parentNode.removeChild(ch); ch.parentNode = node; children.push(ch); return ch; },
    append: (...args) => args.forEach((a) => node.appendChild(typeof a === "string" ? Object.assign(mkNode("text"), { textContent: a }) : a)),
    insertBefore: (ch, ref) => { if (ch.parentNode) ch.parentNode.removeChild(ch); const i = ref ? children.indexOf(ref) : -1; ch.parentNode = node; if (i >= 0) children.splice(i, 0, ch); else children.push(ch); return ch; },
    removeChild: (ch) => { const i = children.indexOf(ch); if (i >= 0) { children.splice(i, 1); ch.parentNode = null; } return ch; },
    replaceChildren: (...a) => { while (children.length) node.removeChild(children[0]); a.forEach((x) => node.appendChild(x)); },
    addEventListener: (ev, fn) => { (ls[ev] = ls[ev] || []).push(fn); },
    click: () => (ls.click || []).forEach((fn) => fn({ stopPropagation: () => {}, preventDefault: () => {}, target: node })),
    closest: (sel) => { let c = node, p = parseSel(sel); while (c) { if (p(c)) return c; c = c.parentNode; } return null; },
    focus: () => {},
  };
  node.querySelectorAll = (sel) => {
    const walk = (r, p, acc = []) => { r.children.forEach((c) => { if (p(c)) acc.push(c); walk(c, p, acc); }); return acc; };
    let cur = [node];
    String(sel || "").trim().split(/\s+/).forEach((part) => { const p = parseSel(part), nx = []; cur.forEach((r) => walk(r, p, nx)); cur = nx; });
    return cur;
  };
  node.querySelector = (sel) => node.querySelectorAll(sel)[0] || null;
  return node;
}
const rootDoc = mkNode("body"), stack = mkNode("div", "v9DailyStack"); rootDoc.appendChild(stack);
function mkPanel(cardId, chartId, tbodyId, cols) {
  const card = mkNode("article", cardId), chart = mkNode("div", chartId), wrap = mkNode("div", tbodyId ? "" : "v9ProjTableWrap");
  const tbl = mkNode("table"), thead = mkNode("thead"), tr = mkNode("tr");
  const ths = cols.map((c) => { const th = mkNode("th"); th.setAttribute("data-col", c); tr.appendChild(th); return th; });
  thead.appendChild(tr); tbl.tHead = { rows: [{ cells: ths }] };
  const tbody = mkNode("tbody", tbodyId || ""); tbl.appendChild(thead); tbl.appendChild(tbody);
  card.appendChild(chart); wrap.appendChild(tbl); card.appendChild(wrap); stack.appendChild(card);
}
mkPanel("v9ModelCard", "v9ModelChart", "v9ModelTableBody", ["model", "share", "calls", "steps"]);
mkPanel("v9SubCard", "v9SubagentChart", "v9SubagentTableBody", ["role", "share", "runs", "steps_per_run", "model", "steps"]);
mkPanel("v9ProjCard", "v9ProjectChart", "", ["name", "age", "sessions", "share", "steps", "actions"]);
const resizeCalls = [], renderCalls = []; let rafCount = 0;
const ctx = {
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, Intl,
  requestAnimationFrame: (fn) => { rafCount += 1; fn(); return rafCount; },
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
  echarts: { getInstanceByDom: (h) => ({ resize: () => resizeCalls.push(h.id) }) },
  document: { documentElement: mkNode("html"), createElement: (t) => mkNode(t), createElementNS: (_ns, t) => mkNode(t), createTextNode: (t) => Object.assign(mkNode("text"), { textContent: String(t) }), getElementById: (id) => rootDoc.querySelector("#" + id), querySelector: (s) => rootDoc.querySelector(s), querySelectorAll: (s) => rootDoc.querySelectorAll(s) },
};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = { state: { metric: "steps", resolution: "1d" }, fmtNum: (n) => String(Math.round(Number(n || 0))), Charts: { renderAllCharts: (b) => renderCalls.push(b) }, WorkloadTables: { renderModelSection: () => {}, renderSubagentSection: () => {} }, ProjectView: { renderProjectsOrSessionsCard: () => {} } };
ctx.V9 = ctx.AgyV9;
"""


def test_unified_workload_switcher_bridge_and_difficulty_split_vm(tmp_path: Path) -> None:
    """Verify Unified Workload switcher, DOM invariants, rAF resize, Combined/Split chart & 1-to-1 table expansion."""
    wlu_files = ("v9_project_palette.js", "v9_workload_diff.js", "v9_bidirectional_plot.js", "v9_workload_unified.js")
    load_js = "\n".join(f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);' for f in wlu_files)
    probe_js = r"""
const baseBundle = {
  model_series: { dates: ["2026-12-20", "2026-12-21"], keys: ["hydrogen", "carbon"], layers: { hydrogen: [10, 20], carbon: [6, 9] } },
  subagent_series: { dates: ["2026-12-20", "2026-12-21"], keys: ["repo-scout"], layers: { "repo-scout": [8, 12] } },
  project_hierarchy: { dates: ["2026-12-20", "2026-12-21"], top_projects: [{ project_id: "p1", project_name: "Alpha", window_steps: 25, active_sessions_count: 1, total_sessions: 2, steps_series: [10, 15] }] },
  model_usage_vs_target: [{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", calls: 15, steps: 30 }, { model_key: "carbon", label: "Gemini 4 Carbon", calls: 8, steps: 15 }],
  subagent_list: [{ role: "repo-scout", runs: 4, steps: 20, dominant_model_key: "helium" }],
  difficulty_workload: {
    models: { hydrogen: { dates: ["2026-12-20", "2026-12-21"], H: [2, 6], M: [5, 10], L: [3, 4] }, carbon: { dates: ["2026-12-20", "2026-12-21"], H: [4, 5], M: [1, 3], L: [1, 1] } },
    subagents: { "repo-scout": { dates: ["2026-12-20", "2026-12-21"], H: [1, 3], M: [4, 6], L: [3, 3] } },
    projects: { p1: { dates: ["2026-12-20", "2026-12-21"], H: [3, 5], M: [4, 6], L: [3, 4] } },
  },
};
const WLU = ctx.AgyV9.WorkloadUnified;
WLU.init(baseBundle, () => {});
assert.strictEqual(stack.children[0].id, "v9WorkloadUnifiedBar");
assert.deepStrictEqual(stack.children.filter((c) => c.tagName === "ARTICLE").map((c) => c.id), ["v9ModelCard", "v9SubCard", "v9ProjCard"]);
const tabBtns = stack.querySelector("#v9WorkloadUnifiedBar").querySelectorAll('[role="tab"]');
assert.deepStrictEqual(tabBtns.map((b) => b.textContent), ["Models", "Subagents", "Projects"]);
assert.strictEqual(ctx.document.getElementById("v9ModelCard").hidden, false);
assert.strictEqual(ctx.document.getElementById("v9SubCard").hidden, true);
assert.strictEqual(ctx.document.getElementById("v9ProjCard").hidden, true);

const mCard = ctx.document.getElementById("v9ModelCard"), mHost = ctx.document.getElementById("v9ModelChart"), mCtrlHost = mCard.querySelector(".v9-bidir-controls-host"), mCtrl = mCard.querySelector(".v9-bidir-controls");
assert.strictEqual(mCard.querySelector(".v9-wlu-bridge"), null);
assert.ok(mCtrlHost && mCtrl && mHost.nextElementSibling === mCtrlHost && mCard.children.indexOf(mHost) < mCard.children.indexOf(mCtrlHost) && mCard.children.indexOf(mCtrlHost) < mCard.children.indexOf(mCard.children[mCard.children.length - 1]));
assert.strictEqual(mCtrl.querySelector('[data-value="split"]').textContent, "L-M-H");

const baseOpt = { xAxis: { data: ["2026-12-20", "2026-12-21"] }, series: [{ name: "Gemini 4 Hydrogen", type: "bar", data: [10, 20], itemStyle: { color: "#2563EB" } }, { name: "Gemini 4 Carbon", type: "bar", data: [6, 9], itemStyle: { color: "#0D9488" } }] };
assert.strictEqual(WLU.applyDifficultyToChart("models", baseOpt, baseBundle, "steps", {}, 800), baseOpt);

tabBtns[1].click();
assert.strictEqual(ctx.document.getElementById("v9ModelCard").hidden, true);
assert.strictEqual(ctx.document.getElementById("v9SubCard").hidden, false);
assert.ok(rafCount >= 1 && resizeCalls.includes("v9SubagentChart"));
assert.deepStrictEqual(stack.children.filter((c) => c.tagName === "ARTICLE").map((c) => c.id), ["v9ModelCard", "v9SubCard", "v9ProjCard"]);

WLU.sync(Object.assign({}, baseBundle, { project_scope: { project_id: "p1" } }));
assert.deepStrictEqual(tabBtns.map((b) => b.textContent), ["Models", "Subagents", "Sessions"]);
WLU.sync(baseBundle);
tabBtns[0].click();

mCtrlHost.querySelector('[data-value="split"]').click();
const splitOpt = WLU.applyDifficultyToChart("models", baseOpt, baseBundle, "steps", {}, 800);
assert.strictEqual(splitOpt.series.length, 6);
assert.ok(splitOpt.series[2].name.endsWith("Low") && splitOpt.series[2].itemStyle.decal && !splitOpt.series[0].itemStyle.decal && !splitOpt.series[1].itemStyle.decal);
for (let i = 0; i < 2; i += 1) {
  assert.strictEqual(splitOpt.series[0].data[i] + splitOpt.series[1].data[i] + splitOpt.series[2].data[i], baseOpt.series[0].data[i]);
  assert.strictEqual(splitOpt.series[3].data[i] + splitOpt.series[4].data[i] + splitOpt.series[5].data[i], baseOpt.series[1].data[i]);
}
const demoOpt = WLU.applyDifficultyToChart("models", baseOpt, Object.assign({}, baseBundle, { difficulty_workload: null }), "steps", {}, 800);
assert.strictEqual(demoOpt.series.length, 6);
assert.ok(demoOpt.series[2].itemStyle.decal && demoOpt.series[0].data[0] + demoOpt.series[1].data[0] + demoOpt.series[2].data[0] === baseOpt.series[0].data[0]);

const mRows = ctx.document.getElementById("v9ModelTableBody").children;
assert.strictEqual(mRows.length, 6);
mRows.forEach((tr) => assert.strictEqual(tr.children.length, 4));
mRows[0].click();
assert.strictEqual(ctx.AgyV9.state.soloModel, "hydrogen");
assert.strictEqual(mRows.filter((r) => r.classList.contains("is-solo")).length, 3);
assert.strictEqual(mRows.filter((r) => r.classList.contains("is-dim")).length, 3);
console.log(JSON.stringify({ ok: true }));
"""
    assert _run_node(tmp_path, "probe_wlu.js", _WLU_VM_SHIM + "\n" + load_js + "\n" + probe_js)["ok"] is True


_SPEED_V560_SHIM = r"""
const assert = require("assert"), fs = require("fs"), vm = require("vm"), store = {};
function matchSimple(n, sel) {
  if (sel.startsWith("#")) return n.id === sel.slice(1);
  if (sel.startsWith(".") && !sel.includes("[")) return sel.slice(1).split(".").every((c) => n.classList.contains(c));
  const m = sel.match(/^(?:([a-zA-Z0-9_-]+)|(\.[a-zA-Z0-9_.-]+))?\[([a-zA-Z0-9_-]+)(?:="([^"]*)")?\]$/);
  if (m) {
    if (m[1] && n.tagName !== m[1].toUpperCase()) return false;
    if (m[2] && !m[2].slice(1).split(".").every((c) => n.classList.contains(c))) return false;
    return m[4] !== undefined ? n.getAttribute(m[3]) === m[4] : n.getAttribute(m[3]) !== null;
  }
  return n.tagName === sel.toUpperCase();
}
function mkNode(tag, id) {
  const attrs = {}, cls = new Set(), ds = {}, ls = {}, children = [];
  if (id) attrs.id = id;
  let _html = "";
  const node = {
    tagName: tag.toUpperCase(), style: {}, dataset: ds, clientWidth: 960, clientHeight: 280, offsetWidth: 240, offsetHeight: 160, textContent: "", isConnected: true, children, parentNode: null,
    get id() { return attrs.id || ""; }, set id(v) { attrs.id = String(v); },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get firstChild() { return children[0] || null; },
    classList: { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), contains: (c) => cls.has(c) },
    setAttribute: (k, v) => { attrs[k] = String(v); if (k === "class") node.className = v; },
    getAttribute: (k) => (k === "class" ? node.className : (k in attrs ? attrs[k] : null)),
    removeAttribute: (k) => { delete attrs[k]; },
    appendChild: (ch) => { ch.parentNode = node; children.push(ch); return ch; },
    removeChild: (ch) => { const i = children.indexOf(ch); if (i >= 0) { children.splice(i, 1); ch.parentNode = null; } return ch; },
    addEventListener: (ev, fn) => { (ls[ev] = ls[ev] || []).push(fn); },
    dispatchEvent: (ev) => (ls[ev.type] || []).forEach((fn) => fn(Object.assign({ stopPropagation: () => {}, preventDefault: () => {}, target: node }, ev))),
    click: () => (ls.click || []).forEach((fn) => fn({ stopPropagation: () => {}, preventDefault: () => {}, target: node })),
    contains: (t) => t === node || children.some((c) => c.contains && c.contains(t)),
    closest: () => null, focus: () => {}, getBoundingClientRect: () => ({ width: 960, height: 280 }),
  };
  node.toHtml = () => `<${tag}${Object.entries(attrs).map(([k, v]) => ` ${k}="${v}"`).join("")}${cls.size ? ` class="${node.className}"` : ""}>${children.length ? children.map((c) => c.toHtml()).join("") : node.textContent}</${tag}>`;
  const walkAll = (root, sel, acc = []) => {
    const parts = String(sel || "").trim().split(/\s+/);
    const step = (cur, idx) => cur.children.forEach((c) => { if (matchSimple(c, parts[idx])) { if (idx === parts.length - 1) acc.push(c); else step(c, idx + 1); } step(c, idx); });
    step(root, 0); return acc;
  };
  Object.defineProperty(node, "innerHTML", {
    get: () => _html,
    set: (val) => {
      _html = String(val || "");
      const parseBtns = (attr) => Array.from(_html.matchAll(new RegExp(`<button[^>]*${attr}="([^"]+)"[^>]*>([\\s\\S]*?)<\\/button>`, "g"))).map((m) => { const b = mkNode("button"); b.setAttribute(attr, m[1]); b.textContent = m[2].replace(/<[^>]+>/g, "").trim(); return b; });
      const sels = Array.from(_html.matchAll(/<select[^>]*data-speed-preset-select="([^"]*)"[^>]*>([\s\S]*?)<\/select>/g)).map((m) => {
        const sel = mkNode("select"); sel.setAttribute("data-speed-preset-select", m[1]);
        sel.options = Array.from(m[2].matchAll(/<option[^>]*value="([^"]*)"([^>]*)>([^<]*)<\/option>/g)).map((om) => ({ value: om[1], textContent: om[3], selected: /\bselected\b/.test(om[2]) }));
        sel.value = (sel.options.find((o) => o.selected) || sel.options[0] || {}).value || "";
        return sel;
      });
      const tblM = _html.match(/data-v9-table="([^"]+)"/);
      node._parsed = {
        "[data-speed-view]": parseBtns("data-speed-view"), "[data-speed-overlay]": parseBtns("data-speed-overlay"),
        "[data-speed-preset-select]": sels, '[data-speed-preset-select="1"]': sels,
        "[data-speed-diff]": parseBtns("data-speed-diff"), "[data-speed-reset]": parseBtns("data-speed-reset"),
        "tbody tr[data-speed-key]": Array.from(_html.matchAll(/<tr[^>]*data-speed-key="([^"]+)"/g)).map((m) => { const tr = mkNode("tr"); tr.setAttribute("data-speed-key", m[1]); return tr; }),
        "#v9SpeedPlotHost": _html.includes('id="v9SpeedPlotHost"') ? mkNode("div", "v9SpeedPlotHost") : null,
        table: tblM ? Object.assign(mkNode("table"), { _tid: tblM[1] }) : null,
      };
    },
  });
  node.querySelectorAll = (sel) => (node._parsed && node._parsed[sel]) || walkAll(node, sel);
  node.querySelector = (sel) => (sel === "#v9SpeedPlotHost" ? (node._parsed && node._parsed[sel]) : (sel.startsWith("table[") ? (node._parsed && node._parsed.table) : node.querySelectorAll(sel)[0] || null));
  return node;
}
const cardEl = mkNode("article", "v9SpeedCard");
const ctx = {
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, Intl, WeakMap, WeakSet,
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  document: { documentElement: mkNode("html"), createElement: (t) => mkNode(t), createElementNS: (_ns, t) => mkNode(t), getElementById: (id) => (id === "v9SpeedCard" ? cardEl : (id === "v9SpeedPlotHost" ? cardEl.querySelector("#v9SpeedPlotHost") : null)), addEventListener: () => {}, querySelector: () => null, querySelectorAll: () => [] },
};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = { state: { workloadTab: "models" }, escHtml: (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])) };
ctx.V9 = ctx.AgyV9;
"""


def test_speed_card_projects_sessions_fill_ring_and_solo_trends_vm(tmp_path: Path) -> None:
    """Verify SpeedCard Projects/Sessions, 10 chromatic + 5 neutral rings, L/M/H marks, select presets & solo trends."""
    files = ("v9_demo_speed.js", "v9_ui_shared.js", "v9_project_palette.js", "v9_speed_log.js", "v9_speed_trends.js", "v9_speed_runs.js", "v9_speed_plot.js", "v9_speed_card.js")
    loads = "\n".join(f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);' for f in files)
    probe_js = r"""
const topProjects = Array.from({ length: 10 }, (_, i) => ({ project_id: "p_" + String(i + 1).padStart(2, "0"), project_name: "Project " + (i + 1), color_slot: i, window_steps: 420 - i * 10, active_sessions_count: 3, total_sessions: 5, last_7d: { steps: 140 - i * 4 }, last_5h: { steps: i === 2 ? 0 : 35 } }));
const otherProjects = Array.from({ length: 5 }, (_, j) => ({ project_id: "p_" + String(11 + j).padStart(2, "0"), project_name: "Project " + (11 + j), color_slot: 10 + j, window_steps: 260 - j * 8, active_sessions_count: 2, total_sessions: 3, last_7d: { steps: 80 }, last_5h: { steps: 20 } }));
const basePayload = {
  generated_at: "2026-12-26T12:00:00Z", period: { preset: "mtd", label: "MTD" },
  subagent_list: [
    { role: "gemini-surgeon", label: "Gemini Surgeon", runs: 22, steps: 340, dominant_model_key: "hydrogen", last_5h: { steps: 45 }, last_7d: { steps: 190 } },
    { role: "repo-scout", label: "Repo Scout", runs: 16, steps: 180, dominant_model_key: "helium", last_5h: { steps: 0 }, last_7d: { steps: 85 } },
    { role: "lead-architect", label: "Lead Architect", runs: 10, steps: 150, dominant_model_key: "carbon", last_5h: { steps: 20 }, last_7d: { steps: 95 } },
  ],
  project_hierarchy: { top_projects: topProjects, other_projects: otherProjects },
};
ctx.V9.DemoSpeed.decorateSpeed(basePayload);
ctx.V9.SpeedCard.render(basePayload);

const viewBtns = cardEl.querySelectorAll("[data-speed-view]");
assert.deepStrictEqual(viewBtns.map((b) => b.getAttribute("data-speed-view")), ["models", "subagents", "projects"]);
assert.deepStrictEqual(viewBtns.map((b) => b.textContent), ["Models", "Subagents", "Projects"]);
viewBtns[2].click();
assert.strictEqual(ctx.AgyV9.state.workloadTab, "models");

assert.deepStrictEqual(cardEl.querySelectorAll("[data-speed-overlay]").map((b) => b.textContent), ["Runs", "Off"]);
assert.strictEqual(cardEl.querySelectorAll("tbody tr[data-speed-key]").length, 15);
cardEl.querySelectorAll("[data-speed-overlay]").find((b) => b.getAttribute("data-speed-overlay") === "off").click();
const offRingGrps = cardEl.querySelector("#v9SpeedPlotHost").querySelectorAll(".v9-speed-ring");
const offRings = cardEl.querySelector("#v9SpeedPlotHost").querySelectorAll(".v9-speed-ring circle");
assert.ok(offRings.length === 15 && offRingGrps.every((g) => g.getAttribute("data-span-badge") === "M"));
const palSet = new Set(ctx.V9.UiShared.PROJECT_PALETTE_LIGHT.map((s) => s.toUpperCase()));
const strokes = offRings.map((c) => String(c.getAttribute("stroke") || "").toUpperCase());
const chroma = strokes.filter((s) => palSet.has(s)), grays = strokes.filter((s) => !palSet.has(s));
assert.strictEqual(chroma.length, 10); assert.strictEqual(new Set(chroma).size, 10); assert.strictEqual(grays.length, 5);
grays.forEach((hex) => {
  const m = hex.match(/^#([0-9A-F]{2})([0-9A-F]{2})([0-9A-F]{2})$/); assert.ok(m, "expected hex gray: " + hex);
  const rgb = [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)]; assert.ok(Math.max(...rgb) - Math.min(...rgb) <= 16, "expected neutral gray: " + hex);
});
cardEl.querySelectorAll("[data-speed-overlay]").find((b) => b.getAttribute("data-speed-overlay") === "scatter").click();

const htmlComb = cardEl.innerHTML, plotComb = cardEl.querySelector("#v9SpeedPlotHost").toHtml();
assert.ok(htmlComb.indexOf('id="v9SpeedPlotHost"') < htmlComb.indexOf('class="v9-speed-bridge-bar"') && htmlComb.indexOf('class="v9-speed-bridge-bar"') < htmlComb.indexOf("<table"));
["0.95", "0.45", "0.16"].forEach((op) => assert.ok(plotComb.includes(`fill-opacity="${op}"`), "missing op " + op));

cardEl.querySelectorAll("[data-speed-diff]").find((b) => b.getAttribute("data-speed-diff") === "split").click();
assert.strictEqual(cardEl.querySelectorAll("tbody tr[data-speed-key]").length, 45);
const phSplit = cardEl.querySelector("#v9SpeedPlotHost");
const hDots = phSplit.querySelectorAll('[data-diff-geom="solid"]'), mDots = phSplit.querySelectorAll('[data-diff-geom="hollow-solid"]'), lDots = phSplit.querySelectorAll('[data-diff-geom="hollow-dashed"]');
assert.ok(hDots.length > 0 && mDots.length > 0 && lDots.length > 0);
assert.ok(mDots.every((d) => d.getAttribute("fill") === "var(--bg-surface)" && d.getAttribute("fill-opacity") === "1"));
assert.ok(lDots.every((d) => d.getAttribute("fill") === "var(--bg-surface)" && d.getAttribute("fill-opacity") === "1" && d.getAttribute("stroke-dasharray")));

cardEl.querySelectorAll("[data-speed-diff]").find((b) => b.getAttribute("data-speed-diff") === "combined").click();
cardEl.querySelector("#v9SpeedPlotHost").querySelectorAll(".v9-speed-ring")[0].click();
assert.ok(ctx.V9.SpeedCard.getState().soloKey);
for (const pid of ["cache", "pace"]) {
  const sel = cardEl.querySelector('[data-speed-preset-select="1"]');
  assert.ok(sel, "missing preset select"); assert.deepStrictEqual(sel.options.map((o) => o.value), ["cache", "pace"]);
  sel.value = pid; sel.dispatchEvent({ type: "change" }); assert.strictEqual(ctx.V9.SpeedCard.getState().preset, pid);
  const ph = cardEl.querySelector("#v9SpeedPlotHost"), tGrp = ph.querySelector('.v9-speed-trend-grp[data-solo-trend="1"]');
  const lines = tGrp ? tGrp.querySelectorAll(".v9-speed-trend-line") : [];
  assert.ok(tGrp && lines.length >= 1, `missing trend line for ${pid}`);
  assert.ok(ph.querySelectorAll(".v9-speed-dot.is-dim").length === 0 && ph.querySelectorAll(".v9-speed-ring").length === 0);
  const rings = tGrp.querySelectorAll(".v9-speed-trend-ring");
  assert.ok(rings.some((r) => r.classList.contains("is-span")) && rings.some((r) => r.classList.contains("is-7d")) && rings.some((r) => r.classList.contains("is-5h")));
  const vb = ph.querySelector("svg").getAttribute("viewBox").split(" ").map(Number);
  rings.forEach((r) => { const cx = Number(r.getAttribute("cx")), cy = Number(r.getAttribute("cy")); assert.ok(cx >= 48 && cx <= vb[2] - 20 && cy >= 30 && cy <= vb[3] - 42); });
}
cardEl.querySelectorAll("tbody tr[data-speed-key]").find((tr) => tr.getAttribute("data-speed-key") === "p_03").click();
const ph3 = cardEl.querySelector("#v9SpeedPlotHost"), p3Rings = ph3.querySelectorAll(".v9-speed-trend-ring");
assert.ok(p3Rings.some((r) => r.classList.contains("is-span")) && p3Rings.some((r) => r.classList.contains("is-7d")) && !p3Rings.some((r) => r.classList.contains("is-5h")));
assert.ok(ph3.querySelectorAll(".v9-speed-dot.is-dim").length === 0 && ph3.querySelectorAll(".v9-speed-ring").length === 0);

const scopedPayload = Object.assign({}, basePayload, { speed_first_pass: null, project_scope: { project_id: "p_01", project_name: "Project 1", sessions: [{ conversation_id: "sess_1", title: "Session One", window_steps: 90, runs: 8, last_updated_ts: 1798281000 }, { conversation_id: "sess_2", title: "Session Two", window_steps: 45, runs: 4, last_updated_ts: 1798180000 }] } });
ctx.V9.DemoSpeed.decorateSpeed(scopedPayload); ctx.V9.SpeedCard.render(scopedPayload);
assert.strictEqual(cardEl.querySelectorAll("[data-speed-view]")[2].textContent, "Sessions");
assert.strictEqual(cardEl.querySelectorAll("tbody tr[data-speed-key]").length, 2);
console.log(JSON.stringify({ ok: true }));
"""
    assert _run_node(tmp_path, "probe_speed_v560.js", _SPEED_V560_SHIM + "\n" + loads + "\n" + probe_js)["ok"] is True


def test_v560_asset_registration_line_budgets_and_css_hygiene() -> None:
    """Verify bundle/PWA/selftest registration, <=500L budgets, zero !important, zero innerHTML, and zero emojis."""
    pwa_req = ("v9/v9_workload_unified.css", "v9/v9_workload_unified.js", "v9/v9_speed_trends.js", "v9/v9_project_palette.js", "v9/v9_plot_help.js", "v9/v9_plot_help.css", "v9/v9_workload_diff.js")
    for asset in pwa_req:
        assert asset in web_routes.PWA_ASSETS, f"{asset} missing from PWA_ASSETS"

    bundle_map = {name: set(srcs) for name, _ext, srcs in build_web_bundles.BUNDLE_SPECS}
    assert {"web/v9/v9_workload_unified.css", "web/v9/v9_plot_help.css"} <= bundle_map["v9_studio_css"]
    assert {"web/v9/v9_workload_unified.js", "web/v9/v9_speed_trends.js", "web/v9/v9_project_palette.js", "web/v9/v9_plot_help.js", "web/v9/v9_workload_diff.js"} <= bundle_map["v9_studio_js"]

    selftest_txt = (SRC_DIR / "agy_nexus" / "selftest_runner.py").read_text(encoding="utf-8")
    for js_asset in ("v9/v9_workload_unified.js", "v9/v9_speed_trends.js", "v9/v9_project_palette.js", "v9/v9_plot_help.js", "v9/v9_workload_diff.js"):
        assert f'"{js_asset}"' in selftest_txt, f"{js_asset} missing from selftest_runner"

    budget_files = (
        SRC_DIR / "agy_nexus" / "difficulty_telemetry.py", SRC_DIR / "agy_nexus" / "speed_horizons.py",
        V9_DIR / "v9_workload_unified.css", V9_DIR / "v9_workload_unified.js", V9_DIR / "v9_workload_diff.js",
        V9_DIR / "v9_project_palette.js", V9_DIR / "v9_plot_help.js", V9_DIR / "v9_plot_help.css",
        V9_DIR / "v9_speed_trends.js", V9_DIR / "v9_speed_plot.js", V9_DIR / "v9_speed_card.js", V9_DIR / "v9_speed_card.css", V9_DIR / "v9_demo_speed.js",
    )
    for path in budget_files:
        txt = path.read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 500, f"{path.name} exceeds 500L"
        if path.suffix in (".js", ".css"):
            assert not _EMOJI_RE.search(txt), f"Emoji/pictograph found in {path.name}"

    assert len(Path(__file__).read_text(encoding="utf-8").splitlines()) <= 480
    for css_name in ("v9_workload_unified.css", "v9_speed_card.css", "v9_plot_help.css"):
        assert "!important" not in (V9_DIR / css_name).read_text(encoding="utf-8")
    for js_name in ("v9_speed_trends.js", "v9_speed_plot.js", "v9_workload_unified.js", "v9_workload_diff.js", "v9_project_palette.js", "v9_plot_help.js"):
        assert "innerHTML" not in (V9_DIR / js_name).read_text(encoding="utf-8")
