#!/usr/bin/env python3
"""tests/test_v562_plot_guide_plain_and_svgs.py -- Hermetic Wave 10B regression suite."""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, V9_DIR, DOCS_ASSETS_DIR = REPO_ROOT / "src", REPO_ROOT / "web" / "v9", REPO_ROOT / "docs" / "assets"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus.web_routes import PWA_ASSETS  # noqa: E402

CARD_KEYS = ("heatmap", "quota", "workload", "billing", "billing_scatter", "speed", "task_size", "wire", "cidr_radar", "errors", "cadence")
BANNED_STRINGS = (
    "First-Pass Speed", "7d Code Survival", "Rework Drag", "Spread", "Unified Timeline Grammar",
    "Caliper Share Carets", "Within-Hue Stepping", "Disconnect Hop Clarity", "LS/Container Restarts",
    "polyglot_outline", "cohort totals", "Operator", "Plain-Language", "Everyday Meaning",
    "Human-Readable", "Effective Uncached",
)
STD_HEADERS = ("What You Are Looking At", "How to Read Trends in 3 Seconds", "What to Try When It Shifts")
DIAGRAM_FILES = {
    "scatter_contours": "trend-scatter-contours.svg",
    "share_triangles": "trend-share-triangles.svg",
    "quota_pacer": "trend-quota-pacer.svg",
    "wire_ceiling": "trend-wire-ceiling.svg",
}
WAVE10B_FILES = (
    "web/v9/v9_plot_guide_data.js", "web/v9/v9_plot_help.js", "web/v9/v9_plot_guide_modal.js",
    "web/v9/v9_plot_trend_svgs.js", "web/v9/v9_plot_help.css", "web/v9/v9_speed_card.css",
    "web/v9/v9_billing_pool_chart.js", "web/v9/v9_subagent_shared.js", "web/v9/v9_billing_scatter.js",
    "src/agy_nexus/web_routes.py", "src/agy_nexus/selftest_runner.py",
    "scripts/build_web_bundles.py", "scripts/build_github_showcase.py",
    "docs/assets/trend-scatter-contours.svg", "docs/assets/trend-share-triangles.svg",
    "docs/assets/trend-quota-pacer.svg", "docs/assets/trend-wire-ceiling.svg",
    "tests/test_v562_plot_guide_plain_and_svgs.py",
)

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {};
const walk = (r, out = []) => { for (const c of (r && r.children) || []) { out.push(c); walk(c, out); } return out; };
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const toks = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!toks || toks.join("") !== part) return false;
  return toks.every((tok) => tok.startsWith("#") ? n.id === tok.slice(1) : (tok.startsWith(".") ? n.classList.contains(tok.slice(1)) : (tok.startsWith("[") ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === tok.toUpperCase())));
}
const matchesSel = (n, s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, removeProperty(k) { delete styleObj[k]; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], style: styleObj, dataset: {},
    value: "", hidden: false, disabled: false, isConnected: true, clientWidth: 920, clientHeight: 360, offsetWidth: 240, offsetHeight: 160, _text: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k in attrs; }, removeAttribute(k) { delete attrs[k]; },
    appendChild(c) { if (!c) return c; c.parentElement = node; node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { const o = Object.assign({ target: node, preventDefault() {}, stopPropagation() {} }, e || {}); (ev[o.type] || []).forEach((f) => f(o)); },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; }, scrollIntoView() {},
    getBoundingClientRect() { return { left: 100, top: 100, right: 132, bottom: 132, width: 32, height: 32 }; },
    matches(sel) { return sel === ":popover-open" ? Boolean(node._popOpen) : matchesSel(node, sel); },
    showPopover() { node._popOpen = true; }, hidePopover() { node._popOpen = false; },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), head = mkEl("head", "v9Head"), docEl = mkEl("html", "");
docEl.appendChild(head); docEl.appendChild(body);
const document = {
  documentElement: docEl, head, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(docEl).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
};
const ctx = {
  URL, URLSearchParams, Intl, console, setTimeout, clearTimeout,
  requestAnimationFrame: (cb) => { cb(); return 1; }, cancelAnimationFrame: () => {},
  assert: require("node:assert/strict"), HTMLElement: { prototype: { popover: "" } },
  innerWidth: 1440, innerHeight: 900, document,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
};
ctx.window = ctx.globalThis = ctx; ctx.V9 = ctx.AgyV9 = {}; ctx.mkEl = mkEl; ctx.walk = walk;
vm.createContext(ctx);
"""


def _run_node(script_body: str) -> dict[str, Any]:
    full_js = (
        f'{_NODE_VM_BASE}\nconst loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);\n'
        f"ctx.loadV9 = loadV9;\n"
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _extract_bundle_specs() -> dict[str, tuple[str, ...]]:
    tree = ast.parse((REPO_ROOT / "scripts" / "build_web_bundles.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "BUNDLE_SPECS":
            raw = ast.literal_eval(node.value)
            return {name: tuple(files) for name, _ext, files in raw}
    raise AssertionError("BUNDLE_SPECS not found in scripts/build_web_bundles.py")


def test_plot_guide_banned_strings_and_plain_copy() -> None:
    """All 11 Plot Guide entries, variants, and FB_CARDS/FB_VARIANTS contain zero banned strings."""
    for rel in ("web/v9/v9_plot_guide_data.js", "web/v9/v9_plot_help.js", "web/v9/v9_plot_guide_modal.js"):
        src = (REPO_ROOT / rel).read_text(encoding="utf-8")
        hits = [term for term in BANNED_STRINGS if term in src.replace("Pace Spread", "")]
        assert not hits, f"{rel} contains banned terms: {hits}"

    res = _run_node(r"""
loadV9("v9_plot_guide_data.js");
loadV9("v9_plot_trend_svgs.js");
loadV9("v9_plot_guide_modal.js");
loadV9("v9_plot_help.js");

const data = V9.PlotGuideData;
assert.deepStrictEqual(Array.from(data.ORDER), ["heatmap", "quota", "workload", "billing", "billing_scatter", "speed", "task_size", "wire", "cidr_radar", "errors", "cadence"]);
assert.deepStrictEqual(Array.from(V9.PlotHelp.CARD_KEYS), Array.from(data.ORDER));
assert.strictEqual(data.resolveEntry("speed", "pace").activeVariant, "cache");
assert.strictEqual(data.resolveEntry("speed", "pace").variantLabel, "Cache Hit Rate");
assert.strictEqual(data.ENTRIES.task_size.title, "Step Scale & Pace Deviation");
assert.ok(JSON.stringify(data.ENTRIES.wire).includes("1ms / 0.2ms"));

const corpus = [];
for (const key of data.ORDER) {
  const base = data.ENTRIES[key];
  assert.ok(base && base.title, `missing entry ${key}`);
  corpus.push(JSON.stringify(data.resolveEntry(key, {})));
  if (base.variants) {
    for (const vk of Object.keys(base.variants)) corpus.push(JSON.stringify(data.resolveEntry(key, { variant: vk, scopeLabel: "Demo Project" })));
  }
  corpus.push(JSON.stringify(V9.PlotHelp.getContent(key)));
}
const variantChecks = [
  ["workload", () => { V9.WorkloadUnified = { getTab: () => "projects", getDifficulty: () => "lmh" }; }],
  ["workload", () => { V9.WorkloadUnified = { getTab: () => "sessions", getDifficulty: () => "combined" }; }],
  ["billing", () => { V9.BillingUnified = { getTab: () => "projects" }; }],
  ["billing_scatter", () => { V9.BillingScatter = { getState: () => ({ preset: "cache_cost", overlay: "runs", soloKey: "m1" }) }; }],
  ["speed", () => { V9.SpeedCard = { getState: () => ({ preset: "pace", difficulty: "lmh", overlay: "off" }) }; }],
  ["task_size", () => {}],
];
for (const [k, setup] of variantChecks) { setup(); corpus.push(JSON.stringify(V9.PlotHelp.getContent(k))); }

// Exercise FB_CARDS and FB_VARIANTS fallback path when PlotGuideData is absent.
delete V9.PlotGuideData;
assert.strictEqual(V9.PlotHelp.getContent("task_size").title, "Step Scale & Pace Deviation");
assert.ok(JSON.stringify(V9.PlotHelp.getContent("wire")).includes("1ms / 0.2ms"));
for (const key of V9.PlotHelp.CARD_KEYS) corpus.push(JSON.stringify(V9.PlotHelp.getContent(key)));
for (const [k, setup] of variantChecks) { setup(); corpus.push(JSON.stringify(V9.PlotHelp.getContent(k))); }

console.log(JSON.stringify({ count: corpus.length, joined: corpus.join("\n") }));
""")
    assert res["count"] >= 22
    joined_clean = res["joined"].replace("Pace Spread", "")
    hits = [term for term in BANNED_STRINGS if term in joined_clean]
    assert not hits, f"Rendered Plot Guide content contains banned terms: {hits}"


def test_standardized_three_question_headers_and_no_innerhtml() -> None:
    """Standardized 3-question headers appear in help & modal, with zero innerHTML in modal & SVG builder."""
    help_src = (V9_DIR / "v9_plot_help.js").read_text(encoding="utf-8")
    modal_src = (V9_DIR / "v9_plot_guide_modal.js").read_text(encoding="utf-8")
    svgs_src = (V9_DIR / "v9_plot_trend_svgs.js").read_text(encoding="utf-8")
    for h in STD_HEADERS:
        assert h in help_src and h in modal_src
    assert "innerHTML" not in modal_src and "innerHTML" not in svgs_src

    res = _run_node(r"""
loadV9("v9_plot_guide_data.js");
loadV9("v9_plot_trend_svgs.js");
loadV9("v9_plot_guide_modal.js");
loadV9("v9_plot_help.js");

const trig = mkEl("button", "trigSpeed");
document.body.appendChild(trig);
assert.strictEqual(V9.PlotHelp.open("speed", trig), true);
const popHeaders = document.getElementById("v9PlotHelpPopover").querySelectorAll("h4.v9-plot-help-k").map((n) => n.textContent);

const host = mkEl("div", "v9PlotGuideHost");
document.body.appendChild(host);
V9.PlotGuide.render(host);
const cards = host.querySelectorAll("article.v9-pg-card");
const cardHeaders = cards.map((c) => c.querySelectorAll("h6.v9-pg-sec-label").map((n) => n.textContent));
const svgCount = host.querySelectorAll("svg.v9-pg-trend-svg").length;
console.log(JSON.stringify({ popHeaders, cardCount: cards.length, cardHeaders, svgCount }));
""")
    assert res["popHeaders"] == list(STD_HEADERS)
    assert res["cardCount"] == 11
    assert res["svgCount"] == 6
    assert all(h == list(STD_HEADERS) for h in res["cardHeaders"])


def test_plot_trend_svgs_node_vm_rendering_and_constraints() -> None:
    """Node VM renders valid <svg> trees for all 4 keys, maps cards, keeps unique markers & text >= 11."""
    res = _run_node(r"""
loadV9("v9_plot_trend_svgs.js");
const PTS = V9.PlotTrendSvgs;
assert.deepStrictEqual(Array.from(PTS.DIAGRAM_KEYS), ["scatter_contours", "share_triangles", "quota_pacer", "wire_ceiling"]);
const mapExpect = {
  speed: "scatter_contours", billing_scatter: "scatter_contours", "#plot-guide-speed": "scatter_contours",
  workload: "share_triangles", billing: "share_triangles", quota: "quota_pacer", wire: "wire_ceiling",
  heatmap: null, task_size: null, errors: null, cadence: null, unknown: null,
};
for (const [k, exp] of Object.entries(mapExpect)) assert.strictEqual(PTS.diagramKeyForCard(k), exp, `bad mapping for ${k}`);

const allMarkerIds = [];
for (const key of PTS.DIAGRAM_KEYS) {
  for (let pass = 0; pass < 2; pass += 1) {
    const svg = PTS.buildDiagram(key);
    assert.ok(svg && svg.tagName === "SVG", `expected <svg> for ${key}`);
    assert.strictEqual(svg.getAttribute("viewBox"), "0 0 640 220");
    assert.strictEqual(svg.getAttribute("role"), "img");
    const nodes = walk(svg);
    const title = nodes.find((n) => n.tagName === "TITLE");
    assert.ok(title && title.textContent.trim().length > 0, `missing <title> in ${key}`);
    const markers = nodes.filter((n) => n.tagName === "MARKER").map((n) => n.getAttribute("id")).filter(Boolean);
    const markerSet = new Set(markers);
    assert.strictEqual(markerSet.size, markers.length, `duplicate marker inside ${key}`);
    for (const id of markers) allMarkerIds.push(id);
    for (const n of nodes) {
      const me = n.getAttribute("marker-end");
      if (me) {
        const m = /^url\(#([^)]+)\)$/.exec(me);
        assert.ok(m && markerSet.has(m[1]), `dangling marker-end ${me} in ${key}`);
      }
      if (n.tagName === "TEXT") {
        const fs = Number(n.getAttribute("font-size"));
        assert.ok(Number.isFinite(fs) && fs >= 11, `font-size < 11 (${fs}) in ${key}`);
      }
    }
  }
}
assert.strictEqual(new Set(allMarkerIds).size, allMarkerIds.length, "marker IDs must be unique across repeated renders");
console.log(JSON.stringify({ totalMarkerIds: allMarkerIds.length }));
""")
    assert res["totalMarkerIds"] >= 10


def test_standalone_trend_svgs_xml_and_dark_mode() -> None:
    """Standalone docs/assets/trend-*.svg parse as XML with viewBox, role=img, title, and dark-mode CSS."""
    ns = "{http://www.w3.org/2000/svg}"
    for key, fname in DIAGRAM_FILES.items():
        svg_path = DOCS_ASSETS_DIR / fname
        assert svg_path.is_file(), f"Missing standalone SVG: {fname}"
        root = ET.parse(svg_path).getroot()
        assert root.tag == f"{ns}svg"
        assert root.attrib.get("viewBox") == "0 0 640 220"
        assert root.attrib.get("role") == "img"
        title = root.find(f"{ns}title")
        assert title is not None and (title.text or "").strip(), f"{fname}: missing <title>"
        styles = "\n".join((el.text or "") for el in root.findall(f".//{ns}style"))
        assert "@media (prefers-color-scheme: dark)" in styles, f"{fname}: missing dark CSS ({key})"
        for txt_el in root.findall(f".//{ns}text"):
            if (fs_raw := txt_el.attrib.get("font-size")) is not None:
                assert float(fs_raw) >= 11.0, f"{fname}: font-size {fs_raw} < 11"


def test_wave10b_asset_registrations_and_polish_contracts() -> None:
    """Asset registrations, *.svg showcase copy, syncBidirectionalGutters sizing, dur_min width, and summarizeOtherModels."""
    assert "v9/v9_plot_trend_svgs.js" in PWA_ASSETS
    assert "web/v9/v9_plot_trend_svgs.js" in _extract_bundle_specs()["v9_studio_js"]
    assert '"v9/v9_plot_trend_svgs.js"' in (SRC_DIR / "agy_nexus" / "selftest_runner.py").read_text(encoding="utf-8")
    showcase_src = (REPO_ROOT / "scripts" / "build_github_showcase.py").read_text(encoding="utf-8")
    assert '"*.svg"' in showcase_src and "assets_out" in showcase_src

    pool_src = (V9_DIR / "v9_billing_pool_chart.js").read_text(encoding="utf-8")
    bidir_src = (V9_DIR / "v9_bidirectional_plot.js").read_text(encoding="utf-8")
    assert "BP.syncBidirectionalGutters" in pool_src and "V9.BidirectionalPlot?.syncBidirectionalGutters" in pool_src
    assert "function syncBidirectionalGutters(" in bidir_src and "syncBidirectionalGutters" in bidir_src
    speed_css = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8")
    assert re.search(r'th\[data-col="dur_min"\]\s*\{[^}]*min-inline-size:\s*6\.75rem', speed_css)
    assert "V9.SubagentShared?.summarizeOtherModels" in (V9_DIR / "v9_billing_scatter.js").read_text(encoding="utf-8")

    res = _run_node(r"""
loadV9("v9_bidirectional_plot.js");
loadV9("v9_billing_pool_chart.js");
loadV9("v9_subagent_shared.js");
const mkParsed = (v) => ({ dates: ["2026-12-27"], stepHours: 24, totals: { all: v }, models: [{ name: "M1", key: "m1", color: "#2563eb", data: [v] }] });
const optWide = V9.BillingPoolChart.buildDailyModelCostOption({}, { widthPx: 900 }, mkParsed(400));
assert.strictEqual(optWide.grid.length, 2);
assert.strictEqual(optWide.grid[0].left, 54);
assert.strictEqual(optWide.grid[1].left, 54);
assert.strictEqual(optWide.grid[0].right, 56);
assert.strictEqual(optWide.grid[0].containLabel, false);
const optNarrow = V9.BillingPoolChart.buildDailyModelCostOption({}, { widthPx: 400 }, mkParsed(1250));
assert.strictEqual(optNarrow.grid[0].left, 42);
assert.strictEqual(optNarrow.grid[1].left, 42);
assert.strictEqual(optNarrow.grid[0].right, 48);
V9.BidirectionalPlot.syncBidirectionalGutters(optWide, 400);
assert.strictEqual(optWide.grid[0].left, 42);
assert.strictEqual(optWide.grid[1].left, 42);

const sum = V9.SubagentShared.summarizeOtherModels([
  { dominant_model_label: "Model Alpha", runs: 2 },
  { dominant_model_label: "Model Beta", runs: 7 },
  { dominant_model_label: "Model Alpha", runs: 3 },
]);
assert.deepStrictEqual(sum, { label: "Model Beta", extraCount: 1, tip: "Model Beta, Model Alpha" });
console.log(JSON.stringify({ ok: true }));
""")
    assert res["ok"] is True


def test_wave10b_line_budgets_and_no_important() -> None:
    """All Wave 10B touched/created files stay <= 500L (test <= 400L) and CSS uses zero !important."""
    for rel in WAVE10B_FILES:
        path = REPO_ROOT / rel
        assert path.is_file(), f"Missing Wave 10B file: {rel}"
        lines = len(path.read_text(encoding="utf-8").splitlines())
        cap = 400 if rel.startswith("tests/") else 500
        assert lines <= cap, f"{rel} has {lines} lines (limit {cap})"
    for css_name in ("v9_plot_help.css", "v9_speed_card.css"):
        assert "!important" not in (V9_DIR / css_name).read_text(encoding="utf-8"), f"{css_name} has !important"
