#!/usr/bin/env python3
"""tests/test_v560_final_polish.py — Release 5.6.0 Final Polish Comprehensive Regression Suite."""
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

from agy_nexus import difficulty_telemetry, speed_telemetry  # noqa: E402

_TIERS = ("H", "M", "L")
_EXT_URL_RE = re.compile(r"https?://(?!www\.w3\.org/)", re.IGNORECASE)


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Hermetically isolate HOME and AGY_* directories to tmp_path."""
    data_dir = tmp_path / "antigravity"
    bg_dir, cfg_dir = data_dir / "sidecar_data" / "ag-bridge-bg", tmp_path / "config"
    for d in (data_dir, bg_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)
    for k, v in (("HOME", tmp_path), ("AGY_DATA_DIR", data_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_BG_DIR", bg_dir)):
        monkeypatch.setenv(k, str(v))
    return tmp_path


def _run_node(tmp_path: Path, name: str, code: str) -> dict[str, Any]:
    """Run a hermetic Node VM script and parse trailing JSON output."""
    node_bin = shutil.which("node")
    assert node_bin, "node binary is required for v560 final polish VM tests"
    probe = tmp_path / name
    probe.write_text(code, encoding="utf-8")
    proc = subprocess.run([node_bin, str(probe)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node VM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _vm_prelude(files: tuple[str, ...], store_init: dict[str, str] | None = None) -> str:
    loads = "\n".join(f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);' for f in files)
    shim = r"""
const assert = require("assert"), fs = require("fs"), vm = require("vm"), store = __STORE_INIT__;
let vw = 1440, vh = 900;
function parseSel(sel) {
  const s = String(sel || "").trim();
  if (s.startsWith("#")) return (n) => n.id === s.slice(1);
  if (s.startsWith(".")) return (n) => n.classList.contains(s.slice(1));
  const m = s.match(/^\[([a-zA-Z0-9_-]+)(?:="([^"]*)")?\]$/);
  return m ? (n) => (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.getAttribute(m[1]) !== null) : (n) => n.tagName === s.toUpperCase();
}
function mkNode(tag, id) {
  const attrs = {}, cls = new Set(), children = [], ls = {}, style = { setProperty: (k, v) => { style[k] = String(v); } };
  if (id) attrs.id = id;
  let _html = "";
  const node = {
    tagName: tag.toUpperCase(), style, children, parentNode: null, _text: "", clientWidth: 740, clientHeight: 280, isConnected: true, tabIndex: 0,
    _rect: { left: 20, top: 20, bottom: 36, width: 16, height: 16 },
    get id() { return attrs.id || ""; }, set id(v) { attrs.id = String(v); },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get textContent() { return children.length ? children.map((c) => c.textContent).join("") : node._text; },
    set textContent(v) { while (children.length) node.removeChild(children[0]); node._text = String(v ?? ""); },
    get hidden() { return "hidden" in attrs; }, set hidden(v) { if (v) attrs.hidden = ""; else delete attrs.hidden; },
    get nextSibling() { const p = node.parentNode, i = p ? p.children.indexOf(node) : -1; return i >= 0 ? (p.children[i + 1] || null) : null; },
    get nextElementSibling() { return node.nextSibling; },
    get firstChild() { return children[0] || null; }, get firstElementChild() { return children[0] || null; },
    classList: { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), toggle: (c, f) => (f ? cls.add(c) : cls.delete(c)), contains: (c) => cls.has(c) },
    setAttribute: (k, v) => { attrs[k] = String(v); if (k === "class") node.className = v; if (k === "id") attrs.id = String(v); },
    getAttribute: (k) => (k === "class" ? node.className : (k in attrs ? attrs[k] : null)),
    removeAttribute: (k) => { delete attrs[k]; },
    appendChild: (ch) => { if (ch.parentNode) ch.parentNode.removeChild(ch); ch.parentNode = node; children.push(ch); return ch; },
    append: (...a) => a.forEach((x) => node.appendChild(typeof x === "string" ? Object.assign(mkNode("text"), { textContent: x }) : x)),
    insertBefore: (ch, ref) => { if (ch.parentNode) ch.parentNode.removeChild(ch); const i = ref ? children.indexOf(ref) : -1; ch.parentNode = node; if (i >= 0) children.splice(i, 0, ch); else children.push(ch); return ch; },
    removeChild: (ch) => { const i = children.indexOf(ch); if (i >= 0) { children.splice(i, 1); ch.parentNode = null; } return ch; },
    replaceChildren: (...a) => { while (children.length) node.removeChild(children[0]); a.forEach((x) => node.appendChild(x)); },
    addEventListener: (ev, fn) => { (ls[ev] = ls[ev] || []).push(fn); },
    removeEventListener: (ev, fn) => { ls[ev] = (ls[ev] || []).filter((f) => f !== fn); },
    click: () => (ls.click || []).forEach((fn) => fn({ stopPropagation: () => {}, preventDefault: () => {}, target: node })),
    contains: (t) => t === node || children.some((c) => c.contains && c.contains(t)),
    closest: (sel) => { let c = node, p = parseSel(sel); while (c) { if (p(c)) return c; c = c.parentNode; } return null; },
    focus: () => {},
    getBoundingClientRect: () => (node.id === "v9PlotHelpPopover" ? { width: 300, height: 180, left: 0, top: 0 } : (node._rect || { width: 740, height: 280 })),
  };
  Object.defineProperty(node, "innerHTML", { get: () => _html, set: (v) => { _html = String(v || ""); } });
  node.querySelectorAll = (sel) => {
    const walk = (r, p, acc = []) => { r.children.forEach((c) => { if (p(c)) acc.push(c); walk(c, p, acc); }); return acc; };
    let cur = [node];
    String(sel || "").trim().split(/\s+/).forEach((part) => { const p = parseSel(part), nx = []; cur.forEach((r) => walk(r, p, nx)); cur = nx; });
    return cur;
  };
  node.querySelector = (s) => node.querySelectorAll(s)[0] || null;
  return node;
}
const docBody = mkNode("body"), stack = mkNode("div", "v9DailyStack"), speedCard = mkNode("article", "v9SpeedCard"), plotHost = mkNode("div", "v9SpeedPlotHost");
const docLs = {}, winLs = {};
docBody.appendChild(stack); docBody.appendChild(speedCard); docBody.appendChild(plotHost);
[["v9ModelCard", "v9ModelChart", "v9ModelTableBody", ["model", "share", "calls", "steps"]],
 ["v9SubCard", "v9SubagentChart", "v9SubagentTableBody", ["role", "share", "runs", "steps_per_run", "model", "steps"]],
 ["v9ProjCard", "v9ProjectChart", "", ["name", "age", "sessions", "share", "steps", "actions"]]].forEach(([cid, chid, tid, cols]) => {
  const c = mkNode("article", cid), ch = mkNode("div", chid), tbl = mkNode("table"), th = mkNode("thead"), tr = mkNode("tr");
  cols.forEach((col) => { const thc = mkNode("th"); thc.setAttribute("data-col", col); tr.appendChild(thc); });
  th.appendChild(tr); tbl.tHead = { rows: [{ cells: tr.children }] };
  tbl.appendChild(th); tbl.appendChild(mkNode("tbody", tid)); c.appendChild(ch); c.appendChild(tbl); stack.appendChild(c);
});
const ctx = {
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, Intl,
  get innerWidth() { return vw; }, get innerHeight() { return vh; },
  addEventListener: (ev, fn) => { (winLs[ev] = winLs[ev] || []).push(fn); },
  removeEventListener: (ev, fn) => { winLs[ev] = (winLs[ev] || []).filter((f) => f !== fn); },
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
  document: {
    body: docBody, documentElement: mkNode("html"), activeElement: null,
    createElement: (t) => mkNode(t), createElementNS: (_ns, t) => mkNode(t),
    createTextNode: (t) => Object.assign(mkNode("text"), { textContent: String(t) }),
    getElementById: (id) => docBody.querySelector("#" + id),
    querySelector: (s) => docBody.querySelector(s), querySelectorAll: (s) => docBody.querySelectorAll(s),
    addEventListener: (ev, fn) => { (docLs[ev] = docLs[ev] || []).push(fn); },
    removeEventListener: (ev, fn) => { docLs[ev] = (docLs[ev] || []).filter((f) => f !== fn); },
  },
};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = { state: { metric: "steps", resolution: "1d", theme: "white", palette: "maritime" }, escHtml: (s) => String(s ?? ""), fmtNum: (n) => String(Math.round(Number(n || 0))) };
ctx.V9 = ctx.AgyV9;
""".replace("__STORE_INIT__", json.dumps(store_init or {}))
    return shim + "\n" + loads + "\n"


def test_backend_shares_dominant_subagent_models_and_recency_sorting() -> None:
    """Verify 5h/7d shares (live vs non-live), subagent tier models, project_last_ts, recency sort, and NaN safety."""
    now_ep = 1798281600.0
    dates = ["2026-12-20", "2026-12-26"]
    projects_map = {
        "p_old_heavy": {"name": "Old Heavy", "workspace_paths": ["/ws/old"]},
        "p_new_light": {"name": "New Light", "workspace_paths": ["/ws/new"]},
    }
    db_convs = {
        "s_old": {"title": "Old Heavy Root", "project_id": "p_old_heavy", "last_updated_ts": now_ep - 500000},
        "sub_old_1": {"is_subagent": True, "parent_id": "s_old", "agent_name": "gemini-surgeon", "project_id": "p_old_heavy"},
        "s_new": {"title": "New Light Root", "project_id": "p_new_light", "last_updated_ts": now_ep - 300},
        "sub_new_1": {"is_subagent": True, "parent_id": "s_new", "agent_name": "gemini-surgeon", "project_id": "p_new_light"},
        "sub_new_2": {"is_subagent": True, "parent_id": "s_new", "agent_name": "repo-scout", "project_id": "p_new_light"},
    }
    conv_cache = {
        "sub_old_1": {"sub_turns": [
            {"date": "2026-12-20", "ts": now_ep - 500000, "active_s": 40.0, "steps": 20, "tokens": 2000, "cost_micros": 4000, "model_key": "carbon", "effort": "H", "edit_ops": 5, "rework_loops": 0, "in_tok": 1000, "cache_tok": 800},
            {"date": "2026-12-20", "ts": now_ep - 500000, "active_s": 30.0, "steps": 15, "tokens": 1500, "cost_micros": 3000, "model_key": "hydrogen", "effort": "M", "edit_ops": 4, "rework_loops": 0, "in_tok": 800, "cache_tok": 600},
            {"date": "2026-12-20", "ts": now_ep - 500000, "active_s": 20.0, "steps": 10, "tokens": 1000, "cost_micros": 2000, "model_key": "helium", "effort": "L", "edit_ops": 2, "rework_loops": 0, "in_tok": 500, "cache_tok": 300},
        ]},
        "sub_new_1": {"sub_turns": [{"date": "2026-12-26", "ts": now_ep - 300, "active_s": 12.0, "steps": 6, "tokens": 600, "cost_micros": 1200, "model_key": "hydrogen", "effort": "M", "edit_ops": 2, "rework_loops": 0, "in_tok": 400, "cache_tok": 300}]},
        "sub_new_2": {"sub_turns": [{"date": "2026-12-26", "ts": now_ep - 600, "active_s": 8.0, "steps": 4, "tokens": 400, "cost_micros": 800, "model_key": "helium", "effort": "L", "edit_ops": 0, "rework_loops": 0, "in_tok": 300, "cache_tok": 200}]},
    }
    dw_live = difficulty_telemetry.build_difficulty_workload_payload(
        conv_cache=conv_cache, db_convs=db_convs, projects_map=projects_map, dates=dates,
        s_iso="2026-12-01", e_iso="2026-12-31", target_pid="p_new_light", now_ep=now_ep,
    )
    json.dumps(dw_live, allow_nan=False)
    assert "project_last_ts" in dw_live and dw_live["project_last_ts"]["p_new_light"] == round(now_ep - 300, 3)
    for sec in ("models", "subagents", "projects", "sessions"):
        sum_5h = sum_7d = 0.0
        for key, tmap in dw_live[sec]["by_key"].items():
            assert set(tmap.keys()) == set(_TIERS), f"Polluted tier keys in {sec}.{key}"
            for t in _TIERS:
                b = tmap[t]
                assert b["last_5h"]["live"] is True and b["last_7d"]["live"] is True
                assert b["share_5h_pct"] == b["last_5h"]["steps_pct"] and b["share_7d_pct"] == b["last_7d"]["steps_pct"]
                sum_5h += b["share_5h_pct"]
                sum_7d += b["share_7d_pct"]
        assert abs(sum_5h - 100.0) <= 0.5 and abs(sum_7d - 100.0) <= 0.5

    dw_full = difficulty_telemetry.build_difficulty_workload_payload(
        conv_cache=conv_cache, db_convs=db_convs, projects_map=projects_map, dates=dates,
        s_iso="2026-12-01", e_iso="2026-12-31", now_ep=now_ep,
    )
    assert dw_full["project_last_ts"]["p_new_light"] > dw_full["project_last_ts"]["p_old_heavy"]
    sg_tiers = dw_full["subagents"]["by_key"]["gemini-surgeon"]
    assert sg_tiers["H"]["dominant_model_key"] == "carbon" and sg_tiers["H"]["dominant_model_label"]
    assert sg_tiers["M"]["dominant_model_key"] == "hydrogen" and sg_tiers["M"]["dominant_model_label"]
    assert sg_tiers["L"]["dominant_model_key"] == "helium" and sg_tiers["L"]["dominant_model_label"]

    dw_nonlive = difficulty_telemetry.build_difficulty_workload_payload(
        conv_cache=conv_cache, db_convs=db_convs, projects_map=projects_map, dates=dates,
        s_iso="2026-12-01", e_iso="2026-12-31", now_ep=0.0,
    )
    for sec in ("models", "subagents", "projects"):
        for tmap in dw_nonlive[sec]["by_key"].values():
            for t in _TIERS:
                assert tmap[t]["last_5h"]["live"] is False and tmap[t]["last_7d"]["live"] is False
                assert tmap[t]["share_5h_pct"] == 0.0 and tmap[t]["share_7d_pct"] == 0.0

    sp_all = speed_telemetry.build_speed_first_pass_payload(
        conv_cache, db_convs, s_iso="2026-12-01", e_iso="2026-12-31", now_ep=now_ep,
        projects_map=projects_map,
    )
    json.dumps(sp_all, allow_nan=False)
    assert [p["key"] for p in sp_all["by_project"]] == ["p_new_light", "p_old_heavy"]
    sp = speed_telemetry.build_speed_first_pass_payload(
        conv_cache, db_convs, s_iso="2026-12-01", e_iso="2026-12-31", now_ep=now_ep,
        projects_map=projects_map, target_pid="p_new_light",
    )
    json.dumps(sp, allow_nan=False)
    assert [p["key"] for p in sp["by_project"]] == ["p_new_light"]
    for grp in (sp_all["by_role"], sp_all["by_model"], sp_all["by_project"], sp["by_session"], *sp["effort_medians"].values()):
        for row in grp:
            assert isinstance(row.get("share_5h_pct"), (int, float)) and isinstance(row.get("share_7d_pct"), (int, float))
        assert abs(sum(r["share_5h_pct"] for r in grp) - 100.0) <= 0.5 and abs(sum(r["share_7d_pct"] for r in grp) - 100.0) <= 0.5
    for row in sp_all["effort_medians"]["subagents"]:
        assert row.get("model_key") and row.get("model_label")


def test_switchers_svg_icons_mobile_collapse_and_css_rules(tmp_path: Path) -> None:
    """Verify inline 13px SVG switcher tabs, zero external URLs, and CSS mobile/fusion/bridge rules."""
    for css_name in ("v9_plot_help.css", "v9_workload_unified.css", "v9_speed_card.css"):
        txt = (V9_DIR / css_name).read_text(encoding="utf-8")
        assert "!important" not in txt
        assert not _EXT_URL_RE.search(txt), f"Unexpected external URL in {css_name}"

    help_css = (V9_DIR / "v9_plot_help.css").read_text(encoding="utf-8")
    wlu_css = (V9_DIR / "v9_workload_unified.css").read_text(encoding="utf-8")
    spd_css = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8")
    assert "@media (max-width: 480px)" in help_css and ".v9-entity-tab-lbl" in help_css and "clip-path: inset(50%)" in help_css
    assert "#v9DailyStack.is-wlu-unified > article > .v9-card-head { display: none; }" in wlu_css
    for css, cls in ((wlu_css, ".v9-wlu-bridge"), (spd_css, ".v9-speed-bridge-bar")):
        assert cls in css and "flex-wrap: nowrap" in css and "block-size: 28px" in css and "block-size: 24px" in css
        assert "block-size: 26px" in css and "block-size: 22px" in css

    assert not _EXT_URL_RE.search((V9_DIR / "v9_project_palette.js").read_text(encoding="utf-8"))
    probe = _vm_prelude(("v9_project_palette.js", "v9_workload_diff.js", "v9_workload_unified.js", "v9_speed_runs.js", "v9_speed_card.js")) + r"""
ctx.V9.WorkloadUnified.init({ model_series: { dates: ["2026-12-26"], keys: ["hydrogen"], layers: { hydrogen: [5] } } });
assert.ok(stack.classList.contains("is-wlu-unified"));
const wTabs = stack.querySelectorAll('[role="tab"]');
assert.strictEqual(wTabs.length, 3);
wTabs.forEach((b) => {
  const svg = b.querySelector(".v9-entity-tab-svg"), lbl = b.querySelector(".v9-entity-tab-lbl");
  assert.ok(svg && svg.getAttribute("width") === "13" && svg.getAttribute("height") === "13");
  assert.ok(lbl && lbl.textContent && b.getAttribute("aria-label") === lbl.textContent && b.getAttribute("title") === lbl.textContent);
});
ctx.V9.SpeedCard.render({ total_runs: 0 });
const sh = speedCard.innerHTML;
assert.ok(!/https?:\/\//i.test(sh));
assert.strictEqual((sh.match(/class="v9-entity-tab-svg" width="13" height="13"/g) || []).length, 3);
assert.strictEqual((sh.match(/class="v9-entity-tab-lbl"/g) || []).length, 3);
assert.ok(/data-speed-view="models"[^>]*aria-label="Models"[^>]*title="Models"/.test(sh));
console.log(JSON.stringify({ ok: true }));
"""
    assert _run_node(tmp_path, "probe_switchers.js", probe)["ok"] is True


def test_bridge_auto_hide_and_scatter_caption_clearance(tmp_path: Path) -> None:
    """Verify Workload/Speed bridge auto-hide without localStorage erasure, plus SVG caption clearance."""
    init_store = {
        "agy_v9_workload_diff": "split",
        "agy_v9_speed_card": json.dumps({"view": "models", "overlay": "scatter", "preset": "cache", "difficulty": "split", "showDeprecated": False}),
    }
    probe = _vm_prelude(("v9_project_palette.js", "v9_workload_diff.js", "v9_bidirectional_plot.js", "v9_workload_unified.js", "v9_speed_runs.js", "v9_speed_trends.js", "v9_speed_plot.js", "v9_speed_card.js"), init_store) + r"""
const caretEl = mkNode("div", "v9ModelCaretToggle"), sessCtrlEl = mkNode("div", "v9ProjSessionCtrl");
docBody.querySelector("#v9ModelCard").appendChild(caretEl); docBody.querySelector("#v9ProjCard").appendChild(sessCtrlEl);
const oneTierBundle = {
  model_series: { dates: ["2026-12-26"], keys: ["hydrogen"], layers: { hydrogen: [10] } },
  model_usage_vs_target: [{ model_key: "hydrogen", label: "Hydrogen", calls: 2, steps: 10 }],
  subagent_series: { dates: ["2026-12-26"], keys: ["repo-scout"], layers: { "repo-scout": [5] } },
  subagent_list: [{ role: "repo-scout", runs: 1, steps: 5 }],
  project_hierarchy: { dates: ["2026-12-26"], top_projects: [{ project_id: "p1", project_name: "P1", window_steps: 10, active_sessions_count: 1, total_sessions: 1, steps_series: [10] }] },
  difficulty_workload: {
    models: { by_key: { hydrogen: { H: { steps: 10, series_steps: [10] }, M: { steps: 0, series_steps: [0] }, L: { steps: 0, series_steps: [0] } } } },
    subagents: { by_key: { "repo-scout": { H: { steps: 0, series_steps: [0] }, M: { steps: 5, series_steps: [5] }, L: { steps: 0, series_steps: [0] } } } },
    projects: { by_key: { p1: { H: { steps: 5, series_steps: [5] }, M: { steps: 5, series_steps: [5] }, L: { steps: 0, series_steps: [0] } } } },
  },
};
const WLU = ctx.V9.WorkloadUnified;
WLU.init(oneTierBundle, () => {});
const mCard = stack.querySelector("#v9ModelCard"), mCtrl = mCard.querySelector(".v9-bidir-controls");
assert.strictEqual(mCard.querySelector(".v9-wlu-bridge"), null);
assert.strictEqual(mCtrl.querySelector('[data-value="split"]'), null);
assert.strictEqual(caretEl.hidden, false);
assert.strictEqual(caretEl.parentNode, mCtrl);
assert.strictEqual(store.agy_v9_workload_diff, "split");

WLU.setTab("subagents");
assert.strictEqual(caretEl.hidden, true);
assert.strictEqual(stack.querySelector("#v9SubCard").querySelector(".v9-bidir-controls").querySelector('[data-value="split"]'), null);

WLU.setTab("projects");
assert.strictEqual(sessCtrlEl.hidden, true);
WLU.sync(Object.assign({}, oneTierBundle, { project_scope: { project_id: "p1" }, project_sessions_series: { keys: ["c1"], labels: { c1: "S1" }, sessions: [{ conversation_id: "c1", window_steps: 10 }] } }));
assert.strictEqual(sessCtrlEl.hidden, false);
WLU.setTab("models");
assert.strictEqual(sessCtrlEl.hidden, true);
WLU.sync(Object.assign({}, oneTierBundle, { difficulty_workload: { models: { by_key: { hydrogen: { H: { steps: 6, series_steps: [6] }, M: { steps: 4, series_steps: [4] }, L: { steps: 0, series_steps: [0] } } } } } }));
assert.strictEqual(caretEl.hidden, true);
assert.ok(mCard.querySelector(".v9-bidir-controls").querySelector('[data-value="split"]'));

const spData = {
  total_runs: 5, model_total_runs: 5, has_cache_data: false,
  by_model: [{ key: "hydrogen", label: "Hydrogen", runs: 5, clean_pct: 95, cache_pct: 82, sec_per_step: 2.0, avg_steps: 10, tokens: 5000, effort: "M", deprecated: false }],
  by_role: [{ key: "repo-scout", label: "Repo Scout", runs: 5, clean_pct: 95, cache_pct: 82, sec_per_step: 2.0, avg_steps: 10, tokens: 5000, effort: "L", deprecated: false }],
  by_project: [{ key: "p1", label: "Project 1", runs: 5, clean_pct: 95, cache_pct: 82, sec_per_step: 2.0, avg_steps: 10, tokens: 5000, effort: "M", deprecated: true }],
  effort_medians: { models: [{ key: "hydrogen", effort: "M", runs: 5, clean_pct: 95, cache_pct: 82, sec_per_step: 2.0, avg_steps: 10, tokens: 5000 }], projects: [{ key: "p1", effort: "M", runs: 5, clean_pct: 95, cache_pct: 82, sec_per_step: 2.0, avg_steps: 10, tokens: 5000 }] },
  runs: [{ r: "repo-scout", m: "hydrogen", e: "M", b: "5h", st: 10, sps: 2.0, tk: 5000, fp: 95, ch: 82 }],
};
ctx.V9.SpeedCard.render({ speed_first_pass: spData });
const spHtml = speedCard.innerHTML;
assert.ok(!spHtml.includes("data-speed-preset-select") && !/<select\b/i.test(spHtml));
assert.ok(spHtml.includes("Efficiency Map") && spHtml.includes('data-col="cache_pct"') && spHtml.includes("Uncached equivalent contours"));
assert.ok(spHtml.includes(">Runs</button>") && spHtml.includes(">Off</button>"));
assert.strictEqual(JSON.parse(store.agy_v9_speed_card).preset, "cache");
assert.ok(!spHtml.includes("v9-speed-diff-seg") && !spHtml.includes("data-speed-dep-toggle") && !spHtml.includes("data-speed-reset"));

const spDep = Object.assign({}, spData, { has_cache_data: true, by_model: [spData.by_model[0], { key: "argon", label: "Argon", runs: 2, clean_pct: 90, cache_pct: 78, sec_per_step: 3.0, avg_steps: 12, tokens: 6000, effort: "H", deprecated: true }] });
ctx.V9.SpeedCard.render({ speed_first_pass: spDep });
assert.ok(speedCard.innerHTML.includes("data-speed-dep-toggle"));
speedCard.querySelector = (s) => (s === "#v9SpeedPlotHost" ? plotHost : null);
store.agy_v9_speed_card = JSON.stringify({ view: "projects", overlay: "off", preset: "pace", difficulty: "combined", showDeprecated: false });
vm.runInNewContext(fs.readFileSync(""" + json.dumps(str(V9_DIR / "v9_speed_card.js")) + r""", "utf-8"), ctx);
ctx.V9.SpeedCard.render({ speed_first_pass: spDep });
assert.ok(!speedCard.innerHTML.includes("data-speed-dep-toggle"), "Deprecated hidden on Projects view");
assert.ok(!speedCard.innerHTML.includes("data-speed-reset"), "Show All hidden before solo");
plotHost.querySelector(".v9-speed-ring").click();
assert.ok(ctx.V9.SpeedCard.getState().soloKey && speedCard.innerHTML.includes("data-speed-reset"), "Show All shown after solo");

ctx.V9.SpeedPlot.renderPlot(plotHost, {
  data: { by_model: [{ key: "hydrogen", label: "Hydrogen", runs: 10, clean_pct: 100, cache_pct: 80, tokens: 5000, sec_per_step: 2.0, horizons: { span: { runs: 10, clean_pct: 100, cache_pct: 80, tokens: 5000, sec_per_step: 2.0 }, "7d": null, "5h": null } }], model_runs: [{ m: "hydrogen", e: "H", b: "5h", sps: 2.0, fp: 100, tk: 5000, ch: 80 }], effort_medians: { models: [{ key: "hydrogen", effort: "H", runs: 10, clean_pct: 100, cache_pct: 80, tokens: 5000, sec_per_step: 2.0 }] } },
  view: "models", overlay: "scatter", xKey: "tokens", yKey: "cache", soloKey: "hydrogen",
});
const svg = plotHost.querySelector("svg"), vb = svg.getAttribute("viewBox").split(" ").map(Number);
const caps = svg.querySelectorAll(".v9-speed-axis-cap"), gridLines = svg.querySelectorAll(".v9-speed-grid-line"), tickLbls = svg.querySelectorAll(".v9-speed-tick-lbl");
const yCapY = Number(caps[0].getAttribute("y")), xCapY = Number(caps[1].getAttribute("y"));
const topGridY = Math.min(...gridLines.map((l) => Number(l.getAttribute("y1"))));
const ring = svg.querySelector(".v9-speed-trend-ring") || svg.querySelector(".v9-speed-ring circle");
const ringTop = Number(ring.getAttribute("cy")) - Number(ring.getAttribute("r"));
const maxXTickY = Math.max(...tickLbls.map((t) => Number(t.getAttribute("y"))));
assert.strictEqual(yCapY, 12);
assert.ok(yCapY < topGridY && yCapY < ringTop);
assert.ok(xCapY === vb[3] - 8 && xCapY > maxXTickY);
console.log(JSON.stringify({ ok: true }));
"""
    assert _run_node(tmp_path, "probe_bridge_svg.js", probe)["ok"] is True


def test_top10_recency_palette_parity_across_cards(tmp_path: Path) -> None:
    """Verify Top-10 most-recent projects (not heaviest) share exact swatches across Workload & Speed cards, rank 11+ grayscale."""
    probe = _vm_prelude(("v9_ui_shared.js", "v9_project_palette.js", "v9_speed_runs.js", "v9_speed_trends.js", "v9_speed_plot.js", "v9_speed_card.js")) + r"""
const oldHeavy = Array.from({ length: 4 }, (_, i) => ({ project_id: "old_" + i, project_name: "Old " + i, window_steps: 9000 - i, last_updated_ts: 1000 + i }));
const newLight = Array.from({ length: 10 }, (_, i) => ({ project_id: "new_" + i, project_name: "New " + i, window_steps: 20 + i, last_updated_ts: 2000 + i }));
const byProject = [...oldHeavy, ...newLight].map((p) => ({ key: p.project_id, project_id: p.project_id, label: p.project_name, runs: p.window_steps > 100 ? 90 : 2, clean_pct: 92, cache_pct: 85, tokens: 4000, median_tokens: 4000, sec_per_step: 2.5, last_updated_ts: p.last_updated_ts }));
const bundle = {
  project_hierarchy: { top_projects: [...oldHeavy, ...newLight.slice(0, 6)], other_projects: newLight.slice(6) },
  speed_first_pass: { total_runs: 400, by_project: byProject, project_runs: [], effort_medians: { projects: [] } },
};
const PP = ctx.V9.ProjectPalette, palLight = ctx.V9.UiShared.PROJECT_PALETTE_LIGHT.map((s) => s.toUpperCase());
newLight.slice().sort((a, b) => b.last_updated_ts - a.last_updated_ts).forEach((p, idx) => {
  assert.strictEqual(PP.resolveProjectColor(bundle, p.project_id).toUpperCase(), palLight[idx]);
});
oldHeavy.forEach((p) => {
  const c = PP.resolveProjectColor(bundle, p.project_id).toUpperCase(), m = c.match(/^#([0-9A-F]{2})([0-9A-F]{2})([0-9A-F]{2})$/);
  assert.ok(m);
  const rgb = [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)];
  assert.ok(Math.max(...rgb) - Math.min(...rgb) <= 16 && !palLight.includes(c));
});
ctx.V9.SpeedPlot.renderPlot(plotHost, { data: bundle.speed_first_pass, bundle, view: "projects", overlay: "off", xKey: "tokens", yKey: "cache" });
const rings = plotHost.querySelectorAll(".v9-speed-ring");
assert.strictEqual(rings.length, 14);
rings.forEach((g) => {
  const lbl = g.getAttribute("aria-label"), pid = lbl.startsWith("New ") ? "new_" + lbl.slice(4) : "old_" + lbl.slice(4);
  assert.strictEqual(g.querySelector("circle").getAttribute("stroke").toUpperCase(), PP.resolveProjectColor(bundle, pid).toUpperCase());
});
console.log(JSON.stringify({ ok: true }));
"""
    assert _run_node(tmp_path, "probe_palette_parity.js", probe)["ok"] is True


def test_carets_pruning_subagent_models_persistence_and_plot_help(tmp_path: Path) -> None:
    """Verify zero-row pruning, subagent tier model labels, 5h/7d carets, localStorage boot reset, and V9.PlotHelp."""
    init_store = {
        "agy_v9_workload_tab": "subagents", "agy_v9_workload_diff": "split",
        "agy_v9_speed_card": json.dumps({"view": "subagents", "overlay": "scatter", "preset": "cache", "difficulty": "split", "showDeprecated": True, "soloKey": "stale_solo", "popoverId": "stale_pop"}),
    }
    probe = _vm_prelude(("v9_project_palette.js", "v9_plot_help.js", "v9_workload_diff.js", "v9_opposing_caliper.js", "v9_workload_unified.js", "v9_speed_runs.js", "v9_speed_card.js"), init_store) + r"""
["v9HeatHeading", "v9LiveQuotaTitle", "v9SpeedTitle", "v9WireTitle", "v9CadenceTitle"].forEach((hid) => docBody.appendChild(mkNode("h2", hid)));
docBody.querySelector("#v9SubagentTableBody").closest("table").classList.add("v9-opp-table");
ctx.AgyV9.state.soloModel = "old_m"; ctx.AgyV9.state.soloSubagent = "old_s"; ctx.AgyV9.state.soloProject = "old_p";
assert.strictEqual(ctx.V9.SpeedCard.getState().soloKey, "");
assert.strictEqual(ctx.V9.SpeedCard.getState().popoverId, "");
assert.strictEqual(ctx.V9.SpeedCard.getState().preset, "cache");

const bundle = {
  project_scope: { project_name: "Alpha Scope" },
  subagent_series: { dates: ["2026-12-26"], keys: ["gemini-surgeon", "repo-scout"], layers: { "gemini-surgeon": [30], "repo-scout": [10] } },
  subagent_list: [
    { role: "gemini-surgeon", runs: 3, steps: 30, tokens: 30000, dominant_model_key: "carbon", dominant_model_label: "Carbon" },
    { role: "repo-scout", runs: 1, steps: 10, tokens: 10000, dominant_model_key: "helium", dominant_model_label: "Helium" },
  ],
  difficulty_workload: {
    subagents: { by_key: {
      "gemini-surgeon": {
        H: { steps: 15, tokens: 15000, runs: 1, series_steps: [15], series_tokens: [15000], dominant_model_key: "carbon", dominant_model_label: "Carbon", last_5h: { steps: 10, tokens: 12000, steps_pct: 50.0, live: true }, last_7d: { steps: 15, tokens: 15000, steps_pct: 40.0, live: true } },
        M: { steps: 10, tokens: 10000, runs: 1, series_steps: [10], series_tokens: [10000], dominant_model_key: "hydrogen", dominant_model_label: "Hydrogen", last_5h: { steps: 5, tokens: 5000, steps_pct: 25.0, live: true }, last_7d: { steps: 10, tokens: 10000, steps_pct: 25.0, live: true } },
        L: { steps: 5, tokens: 5000, runs: 1, series_steps: [5], series_tokens: [5000], dominant_model_key: "helium", dominant_model_label: "Helium", last_5h: { steps: 5, tokens: 5000, steps_pct: 25.0, live: true }, last_7d: { steps: 5, tokens: 5000, steps_pct: 15.0, live: true } },
      },
      "repo-scout": {
        H: { steps: 0, tokens: 0, runs: 0, series_steps: [0], series_tokens: [0], last_5h: { steps: 0, tokens: 0, steps_pct: 0.0, live: true }, last_7d: { steps: 0, tokens: 0, steps_pct: 0.0, live: true } },
        M: { steps: 0, tokens: 0, runs: 0, series_steps: [0], series_tokens: [0], last_5h: { steps: 0, tokens: 0, steps_pct: 0.0, live: true }, last_7d: { steps: 0, tokens: 0, steps_pct: 0.0, live: true } },
        L: { steps: 10, tokens: 10000, runs: 1, series_steps: [10], series_tokens: [10000], dominant_model_key: "helium", dominant_model_label: "Helium", last_5h: { steps: 0, tokens: 0, steps_pct: 0.0, live: true }, last_7d: { steps: 10, tokens: 10000, steps_pct: 20.0, live: true } },
      },
    } },
  },
};
ctx.V9.state.bundle = bundle;
ctx.V9.WorkloadUnified.init(bundle, () => {});
assert.strictEqual(ctx.V9.state.soloModel, "");
assert.strictEqual(ctx.V9.state.soloSubagent, "");
assert.strictEqual(ctx.V9.state.soloProject, "");

const subRows = docBody.querySelector("#v9SubagentTableBody").children;
assert.strictEqual(subRows.length, 4);
assert.deepStrictEqual(subRows.map((r) => r.children[4].textContent), ["Carbon", "Hydrogen", "Helium", "Helium"]);
assert.ok(subRows[0].querySelector(".v9-tps-col-bar") && subRows[0].querySelector(".v9-spk-track") && subRows[0].querySelector(".v9-whisk-avg") && subRows[0].querySelector(".v9-caliper-5h") && subRows[0].querySelector(".v9-caliper-7d"));

const attached = ctx.V9.PlotHelp.attachAll();
assert.deepStrictEqual(Object.keys(attached).sort(), ["cadence", "heatmap", "quota", "speed", "wire", "workload"]);
Object.values(attached).forEach((btn) => {
  const svg = btn.querySelector(".v9-info-btn-svg");
  assert.ok(svg && svg.getAttribute("width") === "16" && svg.getAttribute("height") === "16");
});
const cSubSplit = ctx.V9.PlotHelp.getContent("workload");
assert.ok(cSubSplit.answers.includes("Alpha Scope") && cSubSplit.guides.includes("L-M-H"));
ctx.V9.WorkloadUnified.setTab("models"); ctx.V9.WorkloadUnified.setDifficulty("combined");
const cModComb = ctx.V9.PlotHelp.getContent("workload");
assert.ok(cModComb.answers !== cSubSplit.answers && cModComb.guides.includes("Combined"));
const cSpd = ctx.V9.PlotHelp.getContent("speed");
assert.ok(/efficiency map.*cache hit rate/i.test(cSpd.title) && cSpd.answers.includes("L-M-H effort tiers") && cSpd.guides.includes("Uncached Equivalent") && cSpd.guides.includes("Locked Scales"));

for (const [w, h] of [[390, 844], [860, 1080], [1440, 900]]) {
  vw = w; vh = h;
  attached.speed._rect = { left: w - 24, top: h - 30, bottom: h - 14, width: 16, height: 16 };
  if (ctx.V9.PlotHelp.isOpen()) ctx.V9.PlotHelp.close(false);
  attached.speed.click();
  assert.strictEqual(ctx.V9.PlotHelp.isOpen(), true);
  const pop = docBody.querySelector("#v9PlotHelpPopover");
  const pl = parseInt(pop.style.left, 10), pt = parseInt(pop.style.top, 10);
  assert.ok(pl >= 8 && pl + 300 <= w - 8 && pt >= 8 && pt + 180 <= h - 8);
}
docLs.keydown.forEach((fn) => fn({ key: "Escape", preventDefault: () => {} }));
assert.strictEqual(ctx.V9.PlotHelp.isOpen(), false);
attached.workload.click();
assert.strictEqual(ctx.V9.PlotHelp.isOpen(), true);
docLs.pointerdown.forEach((fn) => fn({ target: docBody }));
assert.strictEqual(ctx.V9.PlotHelp.isOpen(), false);
console.log(JSON.stringify({ ok: true }));
"""
    assert _run_node(tmp_path, "probe_final_polish.js", probe)["ok"] is True
    assert len(Path(__file__).read_text(encoding="utf-8").splitlines()) <= 480
