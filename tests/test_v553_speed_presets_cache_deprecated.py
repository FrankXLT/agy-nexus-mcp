#!/usr/bin/env python3
"""tests/test_v553_speed_presets_cache_deprecated.py — Release 5.5.3 Speed Card Upgrade Suite."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR, V9_DIR = ROOT_DIR / "src", ROOT_DIR / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import speed_telemetry, telemetry_scanner  # noqa: E402


def _run_node(tmp_path: Path, name: str, script: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "node binary is required for SpeedCard VM checks"
    p = tmp_path / name
    p.write_text(script, encoding="utf-8")
    proc = subprocess.run([node_bin, str(p)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_speed_v2_cache_hit_and_deprecated_preservation(tmp_path: Path) -> None:
    """Verify schema_version=2 cache_pct/quartiles/ch and retired model preservation without carbon collapse."""
    now_ep = 1798281600.0
    t_path = tmp_path / "cache_tx.jsonl"
    rows = [
        {"type": "USER_INPUT", "created_at": "2026-12-26T09:00:00Z", "content": "Check cache"},
        {"type": "PLANNER_RESPONSE", "created_at": "2026-12-26T09:00:10Z", "model": "gemini-4-hydrogen-high", "input_tokens": 200, "cache_read_tokens": 800, "output_tokens": 40, "content": "Step 1"},
        {"type": "PLANNER_RESPONSE", "created_at": "2026-12-26T09:00:25Z", "model": "gemini-4-hydrogen-high", "input_tokens": 100, "cache_read_tokens": 900, "output_tokens": 20, "content": "Step 2"},
    ]
    t_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    scan = telemetry_scanner._scan_single_transcript(t_path, now_ep, t_path.stat().st_size, "hydrogen", "2026-12-01", None)
    assert scan["scan_v"] == 5 and scan["sub_turns"][0]["in_tok"] == 2000 and scan["sub_turns"][0]["cache_tok"] == 1700

    mk_t = lambda ds, ts_v, mk, ef, in_t, ch_t, eo=1, rl=0: {
        "date": ds, "ts": ts_v, "active_s": 30.0, "steps": 6, "model_key": mk, "effort": ef,
        "in_tok": in_t, "cache_tok": ch_t, "edit_ops": eo, "rework_loops": rl, "failed_steps": 0,
        "gross_lines": 10 if eo else 0, "surv_lines": 10 - rl if eo else 0,
    }
    conv_cache = {
        "c_h": scan,
        "c_arg": {"sub_turns": [mk_t("2026-11-20", now_ep - 86400 * 36, "argon", "H", 1000, 600)]},
        "c_fl": {"sub_turns": [mk_t("2026-11-18", now_ep - 86400 * 38, "flash_3_8", "L", 500, 250)]},
        "c_gpt": {"sub_turns": [mk_t("2026-11-15", now_ep - 86400 * 41, "gpt_oss_120b", "M", 1000, 400)]},
        "c_pre_fb": {"sub_turns": [mk_t("2026-11-12", now_ep - 86400 * 44, "", "H", 400, 200)]},
        "c_tiny_fail": {"sub_turns": [mk_t("2026-12-26", now_ep - 600, "helium", "M", 1000, 900, eo=1, rl=1)]},
    }
    db_convs = {
        "c_h": {"is_subagent": True, "agent_name": "gemini-surgeon", "last_updated_ts": now_ep - 300},
        "c_arg": {"is_subagent": False, "agent_name": "", "last_updated_ts": now_ep - 86400 * 36},
        "c_fl": {"is_subagent": True, "agent_name": "test-auditor", "last_updated_ts": now_ep - 86400 * 38},
        "c_gpt": {"is_subagent": True, "agent_name": "partner-backup", "last_updated_ts": now_ep - 86400 * 41},
        "c_pre_fb": {"is_subagent": False, "agent_name": "", "last_updated_ts": now_ep - 86400 * 44},
        "c_tiny_fail": {"is_subagent": True, "agent_name": "rapid-prototyper", "last_updated_ts": now_ep - 600},
    }
    p = speed_telemetry.build_speed_first_pass_payload(conv_cache, db_convs, s_iso="2026-11-01", e_iso="2026-12-31", now_ep=now_ep, main_mk="carbon")
    assert p["schema_version"] == 2 and p["has_cache_data"] is True
    assert p["deprecated_model_count"] == 3 and p["deprecated_role_count"] == 0
    assert all(r["deprecated"] is False and r["sunset_date"] is None for r in p["by_role"])

    by_m = {m["key"]: m for m in p["by_model"]}
    assert "carbon" not in by_m
    assert {"argon", "flash_3_8", "gpt_oss_120b", "hydrogen", "helium"} == set(by_m)
    assert by_m["hydrogen"]["cache_pct"] == pytest.approx(85.0)
    assert by_m["hydrogen"]["deprecated"] is False and by_m["hydrogen"]["sunset_date"] is None
    assert by_m["argon"]["deprecated"] is True and by_m["argon"]["sunset_date"] == "2026-11-30"
    assert by_m["argon"]["runs"] == 2  # c_arg + pre-Dec-1 fallback c_pre_fb
    assert by_m["argon"]["cache_pct"] == pytest.approx(800 / 1400 * 100.0, abs=0.1)
    assert by_m["flash_3_8"]["deprecated"] is True and by_m["gpt_oss_120b"]["deprecated"] is True
    assert p["scatter_mode"] == "individual" and p["runs"] == [] and p["model_runs"] == []
    cols = p["scatter_cols"]
    m_idx, ch_idx = cols.index("m"), cols.index("ch")
    m_tbl = p["scatter_tables"]["m"]
    assert len(p["scatter_runs"]) == 6
    assert all(row[ch_idx] is not None and 0.0 <= row[ch_idx] <= 100.0 for row in p["scatter_runs"])
    assert "argon" in m_tbl and any(m_tbl[row[m_idx]] == "argon" for row in p["scatter_runs"])
    assert all(m["p25_cache_pct"] <= m["median_cache_pct"] <= m["p75_cache_pct"] for m in p["by_model"])


def test_speed_presets_small_rings_outlier_guard_and_deprecated_toggle_vm(tmp_path: Path) -> None:
    """Verify single-purpose Cache Hit Rate card (no preset select), Cache %, Tokens log X, Span/effort rings, locked Y-axis, and Deprecated toggle."""
    css_txt = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8")
    assert ".v9-speed-bridge-bar {" in css_txt and "flex-wrap: wrap" in css_txt.split(".v9-speed-bridge-bar {", 1)[1].split("}", 1)[0]
    assert ".v9-bridge-select" in css_txt
    assert ".v9-speed-dep-btn, .v9-speed-contour-toggle {" in css_txt and ".v9-speed-dep-badge {" in css_txt
    assert ".is-preset-col" in css_txt and ".is-deprecated" in css_txt
    assert "v9-speed-bubble" not in css_txt and "v9SpeedYSelect" not in css_txt

    payload = {
        "schema_version": 2,
        "generated_at": "2026-12-26T12:00:00Z",
        "subagent_list": [
            {"role": "gemini-surgeon", "label": "Gemini Surgeon", "runs": 18, "steps": 300, "dominant_model_key": "hydrogen", "last_5h": {"steps": 40}, "last_7d": {"steps": 180}},
            {"role": "repo-scout", "label": "Repo Scout", "runs": 10, "steps": 120, "dominant_model_key": "helium", "last_5h": {"steps": 20}, "last_7d": {"steps": 60}},
        ],
        "model_usage_vs_target": [
            {"model_key": "argon", "label": "Gemini 4 Argon", "actual_calls": 180, "deprecated": True, "sunset_date": "2026-11-30"},
            {"model_key": "flash_3_8", "label": "Gemini 3.8 Flash", "actual_calls": 90, "deprecated": True, "sunset_date": "2026-11-30"},
        ],
    }
    loads = "\n".join(
        f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);'
        for f in ("v9_table_sort.js", "v9_demo_speed.js", "v9_demo_recent.js", "v9_speed_log.js", "v9_speed_trends.js", "v9_speed_runs.js", "v9_speed_difficulty.js", "v9_speed_plot.js", "v9_speed_card.js")
    )
    script = f"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm"), store = {{}};
function mkNode(tag, id) {{
  const attrs = {{}}, cls = new Set(), listeners = {{}}, children = [];
  if (id) attrs.id = id;
  let _html = "";
  const node = {{
    tagName: tag.toUpperCase(), style: {{}}, dataset: {{}}, clientWidth: 960, clientHeight: 280,
    offsetWidth: 240, offsetHeight: 160, textContent: "", children,
    get id() {{ return attrs.id || ""; }}, set id(v) {{ attrs.id = String(v); }},
    get className() {{ return Array.from(cls).join(" "); }},
    set className(v) {{ cls.clear(); String(v || "").split(/\\s+/).filter(Boolean).forEach((c) => cls.add(c)); }},
    get firstChild() {{ return children[0] || null; }},
    classList: {{ add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), contains: (c) => cls.has(c) }},
    setAttribute: (k, v) => {{ attrs[k] = String(v); if (k === "class") node.className = v; }},
    getAttribute: (k) => (k === "class" ? node.className : (k in attrs ? attrs[k] : null)),
    removeAttribute: (k) => {{ delete attrs[k]; }},
    appendChild: (ch) => {{ children.push(ch); return ch; }},
    removeChild: (ch) => {{ const i = children.indexOf(ch); if (i >= 0) children.splice(i, 1); return ch; }},
    addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    click: () => {{ (listeners.click || []).forEach((fn) => fn({{ stopPropagation: () => {{}}, target: node }})); }},
    change: () => {{ (listeners.change || []).forEach((fn) => fn({{ stopPropagation: () => {{}}, target: node }})); }},
    contains: (t) => t === node || children.some((c) => c.contains && c.contains(t)),
    closest: () => null, focus: () => {{}}, getBoundingClientRect: () => ({{ width: 960, height: 280 }}),
  }};
  node.toHtml = () => {{
    const aStr = Object.entries(attrs).map(([k, v]) => ` ${{k}}="${{v}}"`).join("");
    const cStr = cls.size ? ` class="${{node.className}}"` : "";
    return `<${{tag}}${{aStr}}${{cStr}}>${{children.length ? children.map((c) => c.toHtml()).join("") : node.textContent}}</${{tag}}>`;
  }};
  Object.defineProperty(node, "innerHTML", {{
    get: () => _html,
    set: (val) => {{
      _html = String(val || "");
      const parseBtns = (attr) => Array.from(_html.matchAll(new RegExp(`<button[^>]*${{attr}}="([^"]+)"`, "g"))).map((m) => {{ const b = mkNode("button"); b.setAttribute(attr, m[1]); return b; }});
      const presetSelMatch = _html.match(/<select[^>]*data-speed-preset-select="([^"]+)"/);
      const presetSels = presetSelMatch ? [Object.assign(mkNode("select"), {{ value: "cache" }})] : [];
      if (presetSels[0]) presetSels[0].setAttribute("data-speed-preset-select", presetSelMatch[1]);
      node._parsed = {{
        "[data-speed-view]": parseBtns("data-speed-view"), "[data-speed-overlay]": parseBtns("data-speed-overlay"),
        "[data-speed-diff]": parseBtns("data-speed-diff"), "[data-speed-preset-select]": presetSels,
        "[data-speed-dep-toggle]": parseBtns("data-speed-dep-toggle"),
        "#v9SpeedPlotHost": _html.includes('id="v9SpeedPlotHost"') ? mkNode("div", "v9SpeedPlotHost") : null,
      }};
    }},
  }});
  node.querySelectorAll = (sel) => (node._parsed && node._parsed[sel]) || [];
  node.querySelector = (sel) => sel === "#v9SpeedPlotHost" ? (node._parsed && node._parsed[sel]) : null;
  return node;
}}
const cardEl = mkNode("article", "v9SpeedCard");
const ctx = {{
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, WeakMap, WeakSet, Int32Array, Error, JSON, RegExp, Intl,
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  document: {{ createElement: mkNode, createElementNS: (_ns, t) => mkNode(t), getElementById: (id) => (id === "v9SpeedCard" ? cardEl : null), addEventListener() {{}}, querySelector: () => null, querySelectorAll: () => [] }},
}};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = {{ escHtml: (s) => String(s ?? "") }}; ctx.V9 = ctx.AgyV9;
{loads}
const demo = ctx.V9.DemoSpeed.decorateSpeed({json.dumps(payload)});
assert.strictEqual(demo.speed_first_pass.schema_version, 2);
assert.strictEqual(demo.speed_first_pass.deprecated_model_count, 2);
assert.strictEqual(demo.speed_first_pass.has_cache_data, true);
assert.strictEqual(demo.speed_first_pass.scatter_mode, "individual");
assert.strictEqual(demo.speed_first_pass.runs.length, 0);
assert.ok(demo.speed_first_pass.by_role.every((r) => typeof r.cache_pct === "number" && r.cache_pct >= 0 && r.cache_pct <= 100));
const unpackedModels = ctx.V9.SpeedRuns.unpackScatterRuns(demo.speed_first_pass, "models");
assert.ok(unpackedModels.length > 0 && unpackedModels.every((r) => typeof r.ch === "number" && typeof r.dep === "boolean"));

ctx.V9.SpeedCard.render(demo);
cardEl.querySelectorAll("[data-speed-view]").find((b) => b.getAttribute("data-speed-view") === "models").click();
const defModelsHtml = cardEl.innerHTML;
const defModelsPlot = cardEl.querySelector("#v9SpeedPlotHost").toHtml();
assert.ok(!defModelsHtml.includes('data-speed-key="argon"'));
assert.ok(defModelsHtml.includes("Deprecated (2)"));
assert.strictEqual(cardEl.querySelectorAll("[data-speed-preset-select]").length, 0);
assert.ok(!defModelsHtml.includes("data-speed-preset-select") && !defModelsHtml.includes("Task Difficulty & Pace") && !defModelsHtml.includes("Task Difficulty &amp; Pace"));
assert.ok(!defModelsHtml.includes("First-Pass Speed") && !defModelsHtml.includes("7d Code Survival") && !defModelsHtml.includes("Rework Drag"));
assert.ok(defModelsHtml.includes(">Runs<") && defModelsHtml.includes(">Off<") && !defModelsHtml.includes(">Spread<"));
assert.ok(/class="[^"]*v9-speed-bridge-bar[^"]*"/.test(defModelsHtml) && !defModelsHtml.includes("v9SpeedYSelect") && !defModelsHtml.includes("v9SpeedXSelect"));
assert.strictEqual(ctx.V9.SpeedCard.getState().preset, "cache");
const thHit = (defModelsHtml.match(/<th[^>]*is-preset-col[^>]*>[\\s\\S]*?<\\/th>/g) || []).join(" ");
assert.ok(thHit.includes("Cache %") && !thHit.includes("Sec / Step"));
assert.ok(defModelsPlot.includes("v9-speed-axis-cap") && defModelsPlot.includes("Cache Hit Rate %") && defModelsPlot.includes("Tokens per Run (log scale)") && !defModelsPlot.includes("Seconds per Step"));
assert.ok(defModelsHtml.includes("data-speed-contours-toggle") && defModelsHtml.includes("Uncached equivalent contours"));

cardEl.querySelectorAll("[data-speed-dep-toggle]")[0].click();
cardEl.querySelectorAll("[data-speed-overlay]").find((b) => b.getAttribute("data-speed-overlay") === "off").click();
const depOffHtml = cardEl.innerHTML, depOffPlot = cardEl.querySelector("#v9SpeedPlotHost").toHtml();
const rowKeys = Array.from(depOffHtml.matchAll(/data-speed-key="([^"]+)"/g)).map((m) => m[1]);
assert.ok(rowKeys.indexOf("argon") > rowKeys.indexOf("hydrogen") && rowKeys.indexOf("flash_3_8") > rowKeys.indexOf("helium"));
assert.ok(depOffHtml.includes("is-deprecated") && depOffHtml.includes("v9-speed-dep-badge") && depOffHtml.includes("var(--v9-dep-0, var(--text-muted))"));
assert.ok(depOffPlot.includes("v9-speed-ring") && depOffPlot.includes('data-span-badge="S"') && !depOffPlot.includes("v9-speed-dot") && !depOffPlot.includes("v9-speed-bubble") && !depOffPlot.includes("v9-speed-whisker-grp"));
assert.ok(depOffPlot.includes('r="8"') && depOffPlot.includes('stroke-dasharray="2 2"'));

cardEl.querySelectorAll("[data-speed-diff]").find((b) => b.getAttribute("data-speed-diff") === "split").click();
const depSplitOffPlot = cardEl.querySelector("#v9SpeedPlotHost").toHtml();
assert.ok(depSplitOffPlot.includes("v9-speed-ring") && depSplitOffPlot.includes('r="7"') && depSplitOffPlot.includes('stroke-dasharray="2 2"') && !depSplitOffPlot.includes("v9-speed-dot"));

// Locked 0% to 100% Y-axis: tiny sample (runs=1 at 0%) plots naturally on the baseline without clamping
const guardHost = mkNode("div");
ctx.V9.SpeedPlot.renderPlot(guardHost, {{
  data: {{
    by_role: [
      {{ key: "a", label: "A", runs: 12, effort: "H", tokens: 2000, cache_pct: 92 }},
      {{ key: "b", label: "B", runs: 10, effort: "M", tokens: 3000, cache_pct: 84 }},
      {{ key: "tiny", label: "Tiny", runs: 1, effort: "L", tokens: 4000, cache_pct: 0 }},
    ],
  }},
  view: "subagents", overlay: "off", xKey: "tokens", yKey: "cache",
}});
const guardHtml = guardHost.toHtml();
for (const tick of [">0%</text>", ">25%</text>", ">50%</text>", ">75%</text>", ">100%</text>"]) {{
  assert.ok(guardHtml.includes(tick), `Missing Y-axis tick ${{tick}}`);
}}
assert.ok(!guardHtml.includes('data-clamped="low"'));

const noCacheData = Object.assign({{}}, demo, {{ speed_first_pass: Object.assign({{}}, demo.speed_first_pass, {{ has_cache_data: false }}) }});
ctx.V9.SpeedCard.render(noCacheData);
assert.ok(cardEl.querySelector("#v9SpeedPlotHost").innerHTML.includes("No cache hit data in this window."));
const noCachePlot = mkNode("div");
ctx.V9.SpeedPlot.renderPlot(noCachePlot, {{ data: {{ has_cache_data: false, by_role: demo.speed_first_pass.by_role }}, view: "subagents", overlay: "off" }});
assert.ok(noCachePlot.toHtml().includes("No cache hit data in this window."));
console.log(JSON.stringify({{ ok: true }}));
"""
    assert _run_node(tmp_path, "test_v553_speed_vm.cjs", script)["ok"] is True
