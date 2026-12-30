#!/usr/bin/env python3
"""tests/test_v554_speed_card_and_helium_routing.py — Release 5.5.4 Hermetic Regression Suite."""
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

from agy_nexus import handoff_templates, role_aliases, run_advisor, speed_telemetry, telemetry_scanner, web_routes  # noqa: E402
from scripts import build_web_bundles  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_v554_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Hermetically isolate HOME and AGY_* directories to tmp_path."""
    data_dir = tmp_path / "antigravity"
    bg_dir, cfg_dir = data_dir / "sidecar_data" / "ag-bridge-bg", tmp_path / "config"
    for d in (data_dir, bg_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AGY_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGY_CONFIG_DIR", str(cfg_dir))
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    return tmp_path


def test_helium_repo_scout_and_unlocked_rapid_prototyper(tmp_path: Path) -> None:
    """Verify Helium repo-scout spec, unlocked standalone rapid-prototyper, templates, and agent docs."""
    scout = role_aliases.CANONICAL_ROLE_SPECS["repo-scout"]
    assert scout["targetModel"] == "Gemini 4 Hydrogen" and scout["effort"] == "Medium"
    assert scout["default_model_key"] == "hydrogen" and scout["tool_class"] == "RO+Ex"

    single = run_advisor.choose_recommended_setup(handoff_mode="prototype", data_dir=tmp_path)
    assert single["worktree_recommendation"] == "Keep Worktree OFF"
    assert single["requires_worktree"] is False and single["worktree_optional"] is True
    assert single["standalone_scratch_allowed"] is True
    assert single["model"] == "Gemini Helium" and single["surgeon_role"] == "rapid-prototyper"

    parallel = run_advisor.choose_recommended_setup(handoff_mode="prototype", parallel_writer_active=True, data_dir=tmp_path)
    assert parallel["worktree_recommendation"] == "New Worktree ON"

    footer = handoff_templates.build_execution_lifecycle_footer("plan", "prototype", "Explore card spacing", partner_mode=False, target_agent_role="rapid-prototyper")
    existing = handoff_templates.build_existing_session_lifecycle_text("plan", "prototype", "Explore card spacing", "Verify locally.", partner_mode=False, target_agent_role="rapid-prototyper")
    for txt in (footer, existing):
        assert "Gemini 4 Hydrogen" in txt and "Gemini Helium" in txt and "Medium" in txt
        assert ("3–6" in txt or "3-6" in txt) and ("20–45" in txt or "20-45" in txt) and "lead-architect" in txt
        assert "standalone scratch" in txt and "isolated worktree optional" in txt
        assert "mandatory isolated worktree" not in txt.lower()

    scout_md = (ROOT_DIR / "agents" / "repo-scout.md").read_text(encoding="utf-8")
    assert 'targetModel: "Gemini 4 Hydrogen"' in scout_md and 'difficultyLevel: "Medium"' in scout_md
    proto_md = (ROOT_DIR / "agents" / "rapid-prototyper.md").read_text(encoding="utf-8")
    assert 'targetModel: "Gemini Helium"' in proto_md and "Keep Worktree OFF" in proto_md and "standalone scratch" in proto_md
    readme_md = (ROOT_DIR / "agents" / "README.md").read_text(encoding="utf-8")
    assert "repo-scout.md" in readme_md and "Gemini 4 Hydrogen" in readme_md and "Medium" in readme_md
    assert "without a mandatory worktree" in readme_md


def _write_hermetic_transcript(t_path: Path) -> None:
    """Write a multi-turn transcript JSONL exercising idle clamping, rework, failure, and effort."""
    rows = [
        {"type": "USER_INPUT", "created_at": "2026-12-26T10:00:00Z", "content": "Scout and patch"},
        {"type": "PLANNER_RESPONSE", "created_at": "2026-12-26T10:00:10Z", "model": "gemini-helium-medium", "input_tokens": 120, "cache_read_tokens": 40, "output_tokens": 30, "tool_calls": [{"name": "write_to_file", "arguments": {"TargetFile": "/ws/a.py", "CodeContent": "a\nb\nc"}}]},
        {"type": "PLANNER_RESPONSE", "created_at": "2026-12-26T10:08:20Z", "model": "gemini-helium-medium", "status": "ERROR", "input_tokens": 90, "cache_read_tokens": 20, "output_tokens": 15, "tool_calls": [{"name": "replace_file_content", "arguments": {"TargetFile": "/ws/a.py", "TargetContent": "a\nb", "ReplacementContent": "x"}}]},
        {"type": "PLANNER_RESPONSE", "created_at": "2026-12-26T10:08:35Z", "model": "gemini-helium-medium", "input_tokens": 80, "cache_read_tokens": 10, "output_tokens": 25, "tool_calls": [{"name": "replace_file_content", "arguments": {"TargetFile": "/ws/a.py", "TargetContent": "x", "ReplacementContent": "y\nz"}}]},
        {"type": "USER_INPUT", "created_at": "2026-12-26T10:15:00Z", "content": "Second turn"},
        {"type": "PLANNER_RESPONSE", "created_at": "2026-12-26T10:15:12Z", "model": "gemini-4-hydrogen-high", "input_tokens": 60, "cache_read_tokens": 10, "output_tokens": 20, "content": "Done"},
    ]
    t_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def test_speed_telemetry_scanner_and_aggregation(tmp_path: Path) -> None:
    """Verify v4 sub_turns scan, idle gap clamping, speed aggregation, cohorts, and stratification."""
    t_path = tmp_path / "transcript.jsonl"
    _write_hermetic_transcript(t_path)
    scan = telemetry_scanner._scan_single_transcript(
        t_path, 1798281000.0, t_path.stat().st_size, "hydrogen", "2026-12-01", None
    )
    assert telemetry_scanner.CACHE_VERSION == 12 and scan["scan_v"] == 5
    turns = scan["sub_turns"]
    assert len(turns) == 2

    req_keys = (
        "start_ts", "active_s", "model_key", "effort", "edit_ops", "rework_loops",
        "failed_steps", "gross_lines", "surv_lines", "date", "ts", "steps", "tokens", "cost_micros", "in_tok", "cache_tok",
    )
    for tr in turns:
        for k in req_keys:
            assert k in tr, f"missing sub_turn key: {k}"

    # Turn 1 deltas: 10s + min(490s, 180s) + 15s = 205.0s (idle gap clamped <= 180s per step)
    t0 = turns[0]
    assert t0["active_s"] == pytest.approx(205.0)
    assert t0["model_key"] == "helium" and t0["effort"] == "M"
    assert t0["edit_ops"] == 3 and t0["rework_loops"] == 1 and t0["failed_steps"] == 1
    assert t0["gross_lines"] == 6 and t0["surv_lines"] == 3
    assert t0["in_tok"] == 360 and t0["cache_tok"] == 70
    assert turns[1]["in_tok"] == 70 and turns[1]["cache_tok"] == 10

    now_ep = 1798281600.0
    mk_turn = lambda ds, ts_off, st, mk, ef, eo=0, rl=0, gl=0, sl=0, act=40.0, st_ts=None: {
        "date": ds, "ts": now_ep - ts_off, "active_s": act, "steps": st, "model_key": mk,
        "effort": ef, "edit_ops": eo, "rework_loops": rl, "failed_steps": 0, "gross_lines": gl, "surv_lines": sl,
        **({"start_ts": now_ep - st_ts} if st_ts is not None else {}),
    }
    conv_cache = {
        "c_scanned": scan,
        "c_scout": {"sub_turns": [mk_turn("2026-12-26", 600, 4, "helium", "M", act=0.0, st_ts=1200), mk_turn("2026-12-23", 200000, 8, "helium", "M")]},
        "c_auditor": {"sub_turns": [mk_turn("2026-12-10", 1200000, 6, "hydrogen", "L", act=30.0)]},
        "c_arch": {"sub_turns": [mk_turn("2026-12-26", 900, 10, "carbon", "H", act=90.0)]},
        "c_proto": {"sub_turns": [mk_turn("2026-12-25", 90000, 10, "hydrogen", "H", 4, 1, 20, 16, 50.0)]},
        "c_spec": {"sub_turns": [mk_turn("2026-12-24", 180000, 12, "hydrogen", "M", 2, 0, 10, 9, 60.0)]},
        "c_surg": {"sub_turns": [mk_turn("2026-12-26", 1800, 8, "hydrogen", "H", 3, 0, 15, 15, 48.0)]},
    }
    roles = {
        "c_scanned": ("gemini-surgeon", 300), "c_scout": ("repo-scout", 600), "c_auditor": ("test-auditor", 1200000),
        "c_arch": ("lead-architect", 900), "c_proto": ("rapid-prototyper", 90000), "c_spec": ("gemini-specialist", 180000),
        "c_surg": ("gemini-surgeon", 1800),
    }
    db_convs = {cid: {"is_subagent": True, "agent_name": r, "last_updated_ts": now_ep - off} for cid, (r, off) in roles.items()}
    payload = speed_telemetry.build_speed_first_pass_payload(
        conv_cache, db_convs, s_iso="2026-12-01", e_iso="2026-12-31", now_ep=now_ep, max_scatter_runs=6
    )
    by_role = {r["key"]: r for r in payload["by_role"]}
    by_model = {m["key"]: m for m in payload["by_model"]}
    assert set(by_role) >= {"gemini-surgeon", "repo-scout", "test-auditor", "lead-architect", "rapid-prototyper", "gemini-specialist"}
    assert set(by_model) >= {"helium", "hydrogen", "carbon"}
    assert "+" in by_model["hydrogen"]["active_roles_summary"]
    assert by_role["repo-scout"]["survival_is_fallback"] is True
    assert by_role["gemini-surgeon"]["survival_is_fallback"] is False
    assert by_role["repo-scout"]["clean_5h_pct"] == 100.0 and by_role["repo-scout"]["clean_7d_pct"] == 100.0
    assert by_role["repo-scout"]["sec_per_step"] == pytest.approx(220.0 / 12.0, abs=0.05)

    assert set(r["effort"] for r in payload["effort_medians"]["subagents"]) == {"L", "M", "H"}
    assert set(r["effort"] for r in payload["effort_medians"]["models"]) == {"L", "M", "H"}
    assert payload["scatter_mode"] == "individual" and payload["runs"] == []
    assert len(payload["scatter_runs"]) == 6
    r_idx = payload["scatter_cols"].index("r")
    r_tbl = payload["scatter_tables"]["r"]
    assert len({r_tbl[row[r_idx]] for row in payload["scatter_runs"]}) == len(by_role)


_NODE_DOM_SHIM = """
const assert = require("assert"), fs = require("fs"), vm = require("vm"), store = {};
function mkNode(tag, id) {
  const attrs = {}, cls = new Set(), ds = {}, listeners = {}, children = [];
  if (id) attrs.id = id;
  let _html = "";
  const node = {
    tagName: tag.toUpperCase(), style: {}, dataset: ds, clientWidth: 960, clientHeight: 280,
    offsetWidth: 240, offsetHeight: 160, textContent: "", isConnected: true, children,
    get id() { return attrs.id || ""; }, set id(v) { attrs.id = String(v); },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get firstChild() { return children[0] || null; },
    classList: { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), contains: (c) => cls.has(c) },
    setAttribute: (k, v) => { attrs[k] = String(v); if (k === "class") node.className = v; },
    getAttribute: (k) => (k === "class" ? node.className : (k in attrs ? attrs[k] : null)),
    removeAttribute: (k) => { delete attrs[k]; },
    appendChild: (ch) => { children.push(ch); return ch; },
    removeChild: (ch) => { const i = children.indexOf(ch); if (i >= 0) children.splice(i, 1); return ch; },
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
    click: () => { (listeners.click || []).forEach((fn) => fn({ stopPropagation: () => {}, target: node })); },
    contains: (t) => t === node || children.some((c) => c.contains && c.contains(t)),
    closest: () => null, focus: () => {}, getBoundingClientRect: () => ({ width: 960, height: 280 }),
  };
  node.toHtml = () => {
    const aStr = Object.entries(attrs).map(([k, v]) => ` ${k}="${v}"`).join("");
    const cStr = cls.size ? ` class="${node.className}"` : "";
    return `<${tag}${aStr}${cStr}>${children.length ? children.map((c) => c.toHtml()).join("") : node.textContent}</${tag}>`;
  };
  Object.defineProperty(node, "innerHTML", {
    get: () => _html,
    set: (val) => {
      _html = String(val || "");
      const parseBtns = (attr) => Array.from(_html.matchAll(new RegExp(`<button[^>]*${attr}="([^"]+)"`, "g"))).map((m) => { const b = mkNode("button"); b.setAttribute(attr, m[1]); return b; });
      const tblM = _html.match(/data-v9-table="([^"]+)"/);
      node._parsed = {
        "[data-speed-view]": parseBtns("data-speed-view"), "[data-speed-overlay]": parseBtns("data-speed-overlay"),
        "[data-speed-diff]": parseBtns("data-speed-diff"), "[data-speed-reset]": parseBtns("data-speed-reset"),
        "tbody tr[data-speed-key]": Array.from(_html.matchAll(/<tr[^>]*data-speed-key="([^"]+)"/g)).map((m) => { const tr = mkNode("tr"); tr.setAttribute("data-speed-key", m[1]); return tr; }),
        "#v9SpeedPlotHost": _html.includes('id="v9SpeedPlotHost"') ? mkNode("div", "v9SpeedPlotHost") : null,
        table: tblM ? Object.assign(mkNode("table"), { _tid: tblM[1] }) : null,
      };
    },
  });
  node.querySelectorAll = (sel) => (node._parsed && node._parsed[sel]) || [];
  node.querySelector = (sel) => sel === "#v9SpeedPlotHost" ? (node._parsed && node._parsed[sel]) : (sel.startsWith("table[") ? (node._parsed && node._parsed.table) : null);
  return node;
}
const cardEl = mkNode("article", "v9SpeedCard");
const ctx = {
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, Intl, WeakMap, WeakSet, Int32Array, Error,
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  document: {
    createElement: (t) => mkNode(t), createElementNS: (_ns, t) => mkNode(t),
    getElementById: (id) => (id === "v9SpeedCard" ? cardEl : (id === "v9SpeedPlotHost" ? cardEl.querySelector("#v9SpeedPlotHost") : null)),
    addEventListener: () => {}, querySelector: () => null, querySelectorAll: () => [],
  },
};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = { escHtml: (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])) };
ctx.V9 = ctx.AgyV9;
"""


def _run_speed_node_probe(tmp_path: Path) -> dict[str, Any]:
    """Execute a Node VM smoke probe across v9_table_sort, v9_demo_recent, v9_speed_runs, v9_speed_plot, and v9_speed_card."""
    node_bin = shutil.which("node")
    assert node_bin, "node binary is required for frontend speed card VM checks"
    loads = "\n".join(
        f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);'
        for f in ("v9_table_sort.js", "v9_demo_speed.js", "v9_demo_recent.js", "v9_speed_log.js", "v9_speed_trends.js", "v9_speed_runs.js", "v9_speed_plot.js", "v9_speed_card.js")
    )
    body = """
const livePayload = { subagent_list: [{ role: "repo-scout", runs: 5, steps: 40 }], speed_first_pass: { total_runs: 77, by_role: [], by_model: [], runs: [] } };
ctx.V9.DemoRecent.decorateSpeed(livePayload);
assert.strictEqual(livePayload.speed_first_pass.total_runs, 77);
const mkDemo = () => ({
  generated_at: "2026-12-26T12:00:00Z",
  subagent_list: [
    { role: "repo-scout", label: "Repo Scout", runs: 12, steps: 140, dominant_model_key: "helium", last_5h: { steps: 20 }, last_7d: { steps: 80 } },
    { role: "gemini-surgeon", label: "Gemini Surgeon", runs: 18, steps: 320, dominant_model_key: "hydrogen", last_5h: { steps: 40 }, last_7d: { steps: 180 } },
    { role: "test-auditor", label: "Test Auditor", runs: 9, steps: 90, dominant_model_key: "hydrogen", last_5h: { steps: 15 }, last_7d: { steps: 50 } },
    { role: "lead-architect", label: "Lead Architect", runs: 6, steps: 110, dominant_model_key: "carbon", last_5h: { steps: 0 }, last_7d: { steps: 40 } },
  ],
});
const d1 = ctx.V9.DemoRecent.decorateSpeed(mkDemo()), d2 = ctx.V9.DemoRecent.decorateSpeed(mkDemo());
assert.deepStrictEqual(d1.speed_first_pass, d2.speed_first_pass);
ctx.V9.SpeedCard.render(d1);
const scatterHtml = cardEl.innerHTML, scatterPlotHtml = cardEl.querySelector("#v9SpeedPlotHost").toHtml();
cardEl.querySelectorAll("[data-speed-view]").find((b) => b.getAttribute("data-speed-view") === "models").click();
const modelsHtml = cardEl.innerHTML;
cardEl.querySelectorAll("[data-speed-diff]").find((b) => b.getAttribute("data-speed-diff") === "split").click();
const splitPlotHtml = cardEl.querySelector("#v9SpeedPlotHost").toHtml();
cardEl.querySelectorAll("[data-speed-overlay]").find((b) => b.getAttribute("data-speed-overlay") === "off").click();
const offPlotHtml = cardEl.querySelector("#v9SpeedPlotHost").toHtml();
cardEl.querySelectorAll("tbody tr[data-speed-key]")[0].click();
const soloHtml = cardEl.innerHTML;
cardEl.querySelectorAll("[data-speed-reset]")[0].click();
const resetHtml = cardEl.innerHTML;
console.log(JSON.stringify({ scatterHtml, scatterPlotHtml, modelsHtml, splitPlotHtml, offPlotHtml, soloHtml, resetHtml }));
"""
    probe = tmp_path / "probe_speed_card.js"
    probe.write_text(_NODE_DOM_SHIM + "\n" + loads + "\n" + body, encoding="utf-8")
    proc = subprocess.run([node_bin, str(probe)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_frontend_speed_card_plot_and_bundle_parity(tmp_path: Path) -> None:
    """Verify HTML parity, asset/bundle registration, static invariants, and Node VM SpeedCard behavior."""
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    web_html = (ROOT_DIR / "web" / "index.html").read_text(encoding="utf-8")
    assert web_html == v9_html
    for html in (v9_html, web_html):
        assert html.index("v9DailyStack") < html.index("v9SpeedCard") < html.index("v9WireCard")
    for asset in ("v9/v9_demo_speed.js", "v9/v9_speed_card.css", "v9/v9_speed_log.js", "v9/v9_speed_trends.js", "v9/v9_speed_runs.js", "v9/v9_speed_plot.js", "v9/v9_speed_card.js"):
        assert asset in web_routes.PWA_ASSETS
    bundle_map = {name: set(srcs) for name, _ext, srcs in build_web_bundles.BUNDLE_SPECS}
    assert "web/v9/v9_speed_card.css" in bundle_map["v9_studio_css"]
    assert {"web/v9/v9_demo_speed.js", "web/v9/v9_speed_log.js", "web/v9/v9_speed_trends.js", "web/v9/v9_speed_runs.js", "web/v9/v9_speed_plot.js", "web/v9/v9_speed_card.js"} <= bundle_map["v9_studio_js"]

    css_txt = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8")
    plot_txt = (V9_DIR / "v9_speed_plot.js").read_text(encoding="utf-8")
    card_txt = (V9_DIR / "v9_speed_card.js").read_text(encoding="utf-8")
    for fname, txt in (("v9_speed_card.css", css_txt), ("v9_speed_plot.js", plot_txt), ("v9_speed_card.js", card_txt)):
        assert len(txt.splitlines()) <= 500, f"{fname} exceeds 500L"
    assert "!important" not in css_txt and "innerHTML" not in plot_txt
    for forbidden in ("best-in-class", "current vs proposed", "target zone"):
        for txt in (css_txt, plot_txt, card_txt, v9_html):
            assert forbidden not in txt.lower()

    out = _run_speed_node_probe(tmp_path)
    assert "Efficiency Map" in out["scatterHtml"] and "Speed &amp; First-Pass Success" not in out["scatterHtml"] and "Speed & First-Pass Success" not in out["scatterHtml"]
    assert ">Runs<" in out["scatterHtml"] and ">Off<" in out["scatterHtml"] and ">Combined<" in out["scatterHtml"] and ">L-M-H<" in out["scatterHtml"]
    assert "inset-inline-start:76.0%" in out["scatterHtml"] and "94% guide" in out["scatterHtml"]
    assert len(re.findall(r"<th\b", out["scatterHtml"])) == 9 and ">Cache %<" in out["scatterHtml"] and ">Rework<" in out["scatterHtml"]
    for op in ('fill-opacity="0.95"', 'fill-opacity="0.45"', 'fill-opacity="0.16"'):
        assert op in out["scatterPlotHtml"]
    assert 'data-span-badge="S"' in out["scatterPlotHtml"] and ">S</text>" in out["scatterPlotHtml"] and 'r="8"' in out["scatterPlotHtml"]
    for tier in (">L</text>", ">M</text>", ">H</text>"):
        assert tier in out["splitPlotHtml"]
    assert "Efficiency Map" in out["modelsHtml"] and "Speed &amp; First-Pass Success" not in out["modelsHtml"] and "Speed & First-Pass Success" not in out["modelsHtml"]
    assert ">Active Roles<" in out["modelsHtml"] and ">Cache %<" in out["modelsHtml"] and ">Rework<" in out["modelsHtml"]
    assert "v9-speed-ring" in out["splitPlotHtml"] and 'r="7"' in out["splitPlotHtml"] and "v9-speed-dot" in out["splitPlotHtml"] and "v9-speed-bubble" not in out["splitPlotHtml"] and "v9-speed-whisker-grp" not in out["splitPlotHtml"]
    assert "v9-speed-ring" in out["offPlotHtml"] and 'r="7"' in out["offPlotHtml"] and "v9-speed-bubble" not in out["offPlotHtml"] and "v9-speed-whisker-grp" not in out["offPlotHtml"] and "v9-speed-dot" not in out["offPlotHtml"]
    assert "Show All" in out["soloHtml"] and "Show All" not in out["resetHtml"]
    for leg_cls in re.findall(r"v9-speed-leg-[a-z-]+", card_txt):
        assert f".{leg_cls}" in css_txt, f"Missing CSS rule for .{leg_cls}"
    assert "v9-speed-lg-" not in card_txt
    assert "dispose" in plot_txt and "tabindex" in plot_txt and "v9SpeedYSelect" not in plot_txt and "v9SpeedXSelect" not in plot_txt
    assert "v9-speed-axis-cap" in plot_txt and "v9-speed-bridge-bar" in card_txt and ".v9-speed-bridge-bar {" in css_txt


def test_v554_p1_regressions() -> None:
    """Verify protected-branch prototype worktree guard, NaN/Inf JSON safety, and cohort median alignment."""
    healthy_q = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 85.0}}, "claude": {"bucket_weekly": {"remaining_pct": 90.0}}}}
    p_main = run_advisor.choose_recommended_setup(quota_info=healthy_q, handoff_mode="prototype", branch="main")
    assert p_main["worktree_recommendation"] == "New Worktree ON" and p_main["requires_worktree"] is True
    p_dev = run_advisor.choose_recommended_setup(quota_info=healthy_q, handoff_mode="prototype", branch="develop")
    assert p_dev["worktree_recommendation"] == "Keep Worktree OFF" and p_dev["requires_worktree"] is False

    bad_cache = {"c1": {"mtime": float("nan"), "sub_turns": [{"date": "2026-12-20", "ts": float("nan"), "start_ts": float("inf"), "active_s": float("inf"), "steps": 4, "edit_ops": 4, "rework_loops": 1, "failed_steps": 0, "gross_lines": 10, "surv_lines": 8}, {"date": "2026-12-20", "ts": "oops", "steps": "bad"}]}}
    bad_db = {"c1": {"is_subagent": True, "agent_name": "gemini-surgeon", "last_updated_ts": float("nan")}}
    res = speed_telemetry.build_speed_first_pass_payload(bad_cache, bad_db, s_iso="2026-12-01", e_iso="2026-12-26", now_ep=1798317600.0)
    json.dumps(res, allow_nan=False)
    assert res["total_runs"] == 1
    row = res["by_role"][0]
    assert row["p25_clean_pct"] <= row["median_clean_pct"] <= row["p75_clean_pct"]
    assert row["p25_survival_pct"] <= row["median_survival_pct"] <= row["p75_survival_pct"]

