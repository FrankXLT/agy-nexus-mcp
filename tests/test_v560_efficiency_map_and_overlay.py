#!/usr/bin/env python3
"""tests/test_v560_efficiency_map_and_overlay.py — Release 5.6.0 Efficiency Map & Overlay Regression Suite."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR, WEB_DIR, V9_DIR = ROOT_DIR / "src", ROOT_DIR / "web", ROOT_DIR / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import web_routes  # noqa: E402
from scripts import build_web_bundles  # noqa: E402


def _run_node(tmp_path: Path, name: str, script: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "node executable is required for frontend VM checks"
    p = tmp_path / name
    p.write_text(script, encoding="utf-8")
    proc = subprocess.run([node_bin, str(p)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


class _Node:
    def __init__(self, tag: str, attrs: dict[str, str | None]) -> None:
        self.tag, self.attrs, self.children, self.text_parts = tag, attrs, [], []

    @property
    def id(self) -> str:
        return self.attrs.get("id") or ""

    @property
    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    @property
    def text(self) -> str:
        return "".join([*self.text_parts, *(c.text for c in self.children)]).strip()

    def walk(self) -> list[_Node]:
        return [self, *(n for c in self.children for n in c.walk())]

    def find_all(self, pred: Any) -> list[_Node]:
        return [n for n in self.walk() if pred(n)]

    def find_id(self, el_id: str) -> _Node | None:
        return next((n for n in self.walk() if n.id == el_id), None)


class _DomParser(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        n = _Node(tag.lower(), dict(attrs))
        self.stack[-1].children.append(n)
        if n.tag not in self.VOID:
            self.stack.append(n)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.stack[-1].children.append(_Node(tag.lower(), dict(attrs)))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx].tag == t:
                del self.stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        self.stack[-1].text_parts.append(data)


def _parse_html(text: str) -> _Node:
    p = _DomParser()
    p.feed(text)
    p.close()
    return p.root


def test_v560_static_hygiene_and_asset_parity() -> None:
    """Verify <=500 line caps, zero !important, CDN lock, bundle/PWA registration, parity, and shell CSS rules."""
    touched = [
        *(V9_DIR / f for f in (
            "v9_speed_plot.js", "v9_speed_card.js", "v9_speed_card.css", "v9_plot_help.js",
            "v9_overlay_shell.css", "v9_overlay_helpers.js", "index.html", "v9_corners.css",
            "v9_profile_drawer.js", "v9_toast.js", "v9_lease_ui.js", "v9_passkeys.js",
            "v9_settings.js", "v9_issue_tracker.js", "v9_notifications.js", "v9_about_modal.js",
        )),
        SRC_DIR / "agy_nexus" / "web_routes.py", ROOT_DIR / "scripts" / "build_web_bundles.py",
    ]
    for path in touched:
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 500, f"{path.relative_to(ROOT_DIR)} has {len(lines)} lines (>500)"
    for css_name in ("v9_overlay_shell.css", "v9_speed_card.css", "v9_corners.css"):
        assert "!important" not in (V9_DIR / css_name).read_text(encoding="utf-8"), f"!important in {css_name}"

    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert (WEB_DIR / "index.html").read_text(encoding="utf-8") == v9_html
    root = _parse_html(v9_html)
    ext = [
        u for n in root.find_all(lambda x: x.tag in {"script", "link"})
        for u in (n.attrs.get("src"), n.attrs.get("href")) if u and re.match(r"^(?:https?:)?//", u)
    ]
    assert ext == ["https://pulse.oaworkbench.org/v1/pulse-feed.js"]

    bundles = {name: files for name, _kind, files in build_web_bundles.BUNDLE_SPECS}
    assert "web/v9/v9_overlay_shell.css" in bundles["v9_studio_css"]
    assert "web/v9/v9_overlay_helpers.js" in bundles["v9_studio_js"]
    assert "v9/v9_overlay_shell.css" in web_routes.PWA_ASSETS and "v9/v9_overlay_helpers.js" in web_routes.PWA_ASSETS

    css = (V9_DIR / "v9_overlay_shell.css").read_text(encoding="utf-8")
    bare = re.search(r"(?<!\[open\])\bdialog#v9ProfileDrawer\s*\{([^}]*)\}", css)
    assert bare and not re.search(r"\bdisplay\s*:", bare.group(1))
    assert re.search(r"dialog#v9ProfileDrawer\[open\]\s*\{[^}]*\bdisplay\s*:\s*grid\b", css)
    assert re.search(r"dialog#v9ProfileDrawer:modal\s*\{[^}]*overscroll-behavior\s*:\s*contain", css)
    assert re.search(r"dialog#v9ProfileDrawer::backdrop\s*\{[^}]*overscroll-behavior\s*:\s*contain", css)
    assert "min(88vw, 1040px)" in css and "dvw" in css and "dvh" in css
    sheet = re.search(r"@media\s*\(max-width:\s*779px\)\s*\{([\s\S]*?)\n  \}", css)
    assert sheet and "100dvw" in sheet.group(1) and "100dvh" in sheet.group(1)


def test_efficiency_map_title_plot_help_and_locked_y_axis_vm(tmp_path: Path) -> None:
    """Verify Efficiency Map title/help for Cache Hit Rate (no preset select) and locked 0%-100% Y axis across all combinations."""
    node_script = f"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm"), store = {{}};
function mkEl(tag, id) {{
  const attrs = {{}}, cls = new Set(), listeners = {{}}, children = [];
  if (id) attrs.id = id;
  let _html = "";
  const node = {{
    tagName: tag.toUpperCase(), style: {{}}, dataset: {{}}, clientWidth: 920, clientHeight: 300, offsetWidth: 240, offsetHeight: 160, textContent: "", isConnected: true, children,
    get id() {{ return attrs.id || ""; }}, set id(v) {{ attrs.id = String(v); }},
    get className() {{ return Array.from(cls).join(" "); }}, set className(v) {{ cls.clear(); String(v || "").split(/\\s+/).filter(Boolean).forEach((c) => cls.add(c)); }},
    get firstChild() {{ return children[0] || null; }},
    classList: {{ add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), contains: (c) => cls.has(c) }},
    setAttribute: (k, v) => {{ attrs[k] = String(v); if (k === "class") node.className = v; }}, getAttribute: (k) => (k === "class" ? node.className : (k in attrs ? attrs[k] : null)),
    hasAttribute: (k) => k in attrs, removeAttribute: (k) => {{ delete attrs[k]; }}, appendChild: (c) => {{ children.push(c); return c; }},
    removeChild: (c) => {{ const i = children.indexOf(c); if (i >= 0) children.splice(i, 1); return c; }},
    addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    click: () => {{ (listeners.click || []).forEach((fn) => fn({{ stopPropagation: () => {{}}, target: node }})); }},
    change: () => {{ (listeners.change || []).forEach((fn) => fn({{ stopPropagation: () => {{}}, target: node }})); }},
    contains: (t) => t === node || children.some((c) => c.contains && c.contains(t)), closest: () => null, focus: () => {{}}, getBoundingClientRect: () => ({{ width: 920, height: 300 }}),
  }};
  Object.defineProperty(node, "innerHTML", {{
    get: () => _html,
    set: (val) => {{
      _html = String(val || "");
      const mkB = (a) => Array.from(_html.matchAll(new RegExp(`<button[^>]*${{a}}="([^"]+)"`, "g"))).map((m) => {{ const b = mkEl("button"); b.setAttribute(a, m[1]); return b; }});
      const tM = _html.match(/<h2[^>]*id="v9SpeedTitle"[^>]*>([\\s\\S]*?)<\\/h2>/), sM = _html.match(/<select[^>]*data-speed-preset-select="([^"]+)"/);
      const sEl = sM ? Object.assign(mkEl("select"), {{ value: "cache" }}) : null;
      if (sEl) sEl.setAttribute("data-speed-preset-select", sM[1]);
      node._q = {{ "[data-speed-view]": mkB("data-speed-view"), "[data-speed-overlay]": mkB("data-speed-overlay"), "[data-speed-preset-select]": sEl ? [sEl] : [], "#v9SpeedPlotHost": _html.includes('id="v9SpeedPlotHost"') ? mkEl("div", "v9SpeedPlotHost") : null, "#v9SpeedTitle": tM ? Object.assign(mkEl("h2", "v9SpeedTitle"), {{ textContent: tM[1].replace(/<[^>]+>/g, "") }}) : null }};
    }},
  }});
  node.querySelectorAll = (s) => (node._q && node._q[s]) || [];
  node.querySelector = (s) => (s === "#v9SpeedPlotHost" || s === "#v9SpeedTitle") ? (node._q && node._q[s]) || null : null;
  return node;
}}
const cardEl = mkEl("article", "v9SpeedCard");
const escMap = {{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }};
const ctx = {{
  window: null, globalThis: null, Math, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, Intl, console,
  V9: {{ escHtml: (s) => String(s ?? "").replace(/[&<>"']/g, (c) => escMap[c]) }},
  document: {{ readyState: "complete", body: mkEl("body"), createElement: (t) => mkEl(t), createElementNS: (_ns, t) => mkEl(t), getElementById: (id) => (id === "v9SpeedCard" ? cardEl : null), addEventListener() {{}}, querySelectorAll: () => [] }},
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
}};
ctx.AgyV9 = ctx.V9; ctx.window = ctx.globalThis = ctx;
for (const fp of {json.dumps([str(V9_DIR / f) for f in ("v9_table_sort.js", "v9_speed_log.js", "v9_speed_runs.js", "v9_speed_plot.js", "v9_speed_card.js", "v9_plot_help.js")])}) vm.runInNewContext(fs.readFileSync(fp, "utf-8"), ctx);
const mkRow = (k, lbl, c, eF) => ({{ key: k, [eF]: k, label: lbl, runs: 5, tokens: 2400, median_tokens: 2400, sps: 2.0, dur_min: 1.5, steps: 6, clean_pct: c, cache_pct: c, p25_clean: Math.max(0, c - 3), p75_clean: Math.min(100, c + 3), p25_cache: Math.max(0, c - 3), p75_cache: Math.min(100, c + 3), p25_sps: 1.2, p75_sps: 2.8, p25_steps: 4, p75_steps: 8, p25_dur_min: 1.0, p75_dur_min: 2.2 }});
const mkRun = (idF, k, c) => ({{ id: k + "_" + c, [idF]: k, e: "H", b: "5h", n: 1, tk: 2200, sps: 2.1, dm: 1.5, st: 6, fp: c, ch: c }});
const speedData = {{
  total_runs: 11, model_total_runs: 11, has_cache_data: true, bucket_label: "6h",
  by_role: [mkRow("gemini-surgeon", "Surgeon", 91, "role"), Object.assign(mkRow("repo-scout", "Scout", 0, "role"), {{ runs: 1 }})],
  by_model: [mkRow("hydrogen", "Hydrogen", 92, "model_key"), Object.assign(mkRow("helium", "Helium", 0, "model_key"), {{ runs: 1 }})],
  by_project: [mkRow("proj-a", "Proj A", 90, "project_id"), Object.assign(mkRow("proj-b", "Proj B", 0, "project_id"), {{ runs: 1 }})],
  by_session: [mkRow("sess-a", "Sess A", 94, "session_id"), Object.assign(mkRow("sess-b", "Sess B", 0, "session_id"), {{ runs: 1 }})],
  runs: [mkRun("r", "gemini-surgeon", 91), mkRun("r", "repo-scout", 0)], model_runs: [mkRun("m", "hydrogen", 92), mkRun("m", "helium", 0)],
  project_runs: [mkRun("p", "proj-a", 90), mkRun("p", "proj-b", 0)], session_runs: [mkRun("cid", "sess-a", 94), mkRun("cid", "sess-b", 0)],
  effort_medians: {{ subagents: [Object.assign(mkRow("gemini-surgeon", "Surgeon", 91, "role"), {{ effort: "H" }})], models: [Object.assign(mkRow("hydrogen", "Hydrogen", 92, "model_key"), {{ effort: "H" }})], projects: [Object.assign(mkRow("proj-a", "Proj A", 90, "project_id"), {{ effort: "H" }})], sessions: [Object.assign(mkRow("sess-a", "Sess A", 94, "session_id"), {{ effort: "H" }})] }},
}};
for (const v of [{{ btn: "models", scoped: null }}, {{ btn: "subagents", scoped: null }}, {{ btn: "projects", scoped: null }}, {{ btn: "projects", scoped: {{ project_id: "proj-a", project_name: "Proj A" }} }}]) {{
  ctx.AgyV9.SpeedCard.render({{ speed_first_pass: speedData, project_scope: v.scoped }});
  cardEl.querySelectorAll("[data-speed-view]").find((b) => b.getAttribute("data-speed-view") === v.btn).click();
  assert.strictEqual(cardEl.querySelector("#v9SpeedTitle").textContent, "Efficiency MapEfficiency Map");
  assert.ok(!cardEl.innerHTML.includes("Speed & First-Pass Success") && !cardEl.innerHTML.includes("Speed &amp; First-Pass Success"));
  assert.ok(cardEl.innerHTML.includes(">Runs</button>") && cardEl.innerHTML.includes(">Off</button>"));
  assert.strictEqual(cardEl.querySelectorAll("[data-speed-preset-select]").length, 0);
  assert.ok(!cardEl.innerHTML.includes("data-speed-preset-select") && !cardEl.innerHTML.includes("Task Difficulty & Pace") && !cardEl.innerHTML.includes("Task Difficulty &amp; Pace"));
}}
const help = ctx.AgyV9.PlotHelp.getContent("speed");
assert.ok(help.title.startsWith("Efficiency Map") && help.guides.includes("0%\\u2013100%") && help.guides.includes("Log Tokens") && help.guides.includes("Uncached Equivalent"));
const tightData = {{
  by_role: [mkRow("gemini-surgeon", "Surgeon", 88, "role"), mkRow("repo-scout", "Scout", 95, "role")],
  by_model: [mkRow("hydrogen", "Hydrogen", 89, "model_key"), mkRow("helium", "Helium", 94, "model_key")],
  by_project: [mkRow("proj-a", "Proj A", 88, "project_id"), mkRow("proj-b", "Proj B", 95, "project_id")],
  by_session: [mkRow("sess-a", "Sess A", 90, "session_id"), mkRow("sess-b", "Sess B", 93, "session_id")],
  runs: [mkRun("r", "gemini-surgeon", 88), mkRun("r", "repo-scout", 95)], model_runs: [mkRun("m", "hydrogen", 89), mkRun("m", "helium", 94)],
  project_runs: [mkRun("p", "proj-a", 88), mkRun("p", "proj-b", 95)], session_runs: [mkRun("cid", "sess-a", 90), mkRun("cid", "sess-b", 93)],
  effort_medians: speedData.effort_medians,
}};
const walk = (n, out = []) => {{ out.push(n); (n.children || []).forEach((c) => walk(c, out)); return out; }};
const soloByView = {{ models: "hydrogen", subagents: "gemini-surgeon", projects: "proj-a", sessions: "sess-a" }};
for (const dataset of [speedData, tightData]) for (const view of ["models", "subagents", "projects", "sessions"]) for (const yKey of ["cache"]) for (const overlay of ["scatter", "off"]) for (const soloKey of ["", soloByView[view]]) {{
  const host = mkEl("div");
  ctx.AgyV9.SpeedPlot.renderPlot(host, {{ data: dataset, view, overlay, xKey: "tokens", yKey, soloKey }});
  const all = walk(host), svg = all.find((n) => n.tagName === "SVG");
  assert.ok(svg && String(svg.getAttribute("aria-label") || "").startsWith("Efficiency Map: Cache Hit Rate % versus Tokens per Run (log scale)"));
  const yTicks = all.filter((n) => (n.getAttribute("class") || "").includes("v9-speed-tick-lbl")).map((n) => n.textContent).filter((t) => t.endsWith("%"));
  assert.deepStrictEqual(yTicks, ["0%", "25%", "50%", "75%", "100%"]);
  const caps = all.filter((n) => (n.getAttribute("class") || "").includes("v9-speed-axis-cap"));
  assert.strictEqual(Number(caps[0].getAttribute("y")), 12);
  assert.strictEqual(Number(caps[1].getAttribute("y")), Number(svg.getAttribute("height")) - 8);
  assert.strictEqual(all.filter((n) => n.getAttribute("data-clamped") === "low").length, 0);
  const spanRings = all.filter((n) => n.getAttribute("data-span-badge") === "S");
  assert.strictEqual(spanRings.length, soloKey ? 1 : 2);
  const dots = all.filter((n) => String(n.getAttribute("class") || "").split(/\\s+/).includes("v9-speed-dot"));
  assert.strictEqual(dots.length, overlay === "off" ? 0 : (soloKey ? 1 : 2));
}}
const noCacheHost = mkEl("div");
ctx.AgyV9.SpeedPlot.renderPlot(noCacheHost, {{ data: Object.assign({{}}, speedData, {{ has_cache_data: false }}), view: "models", overlay: "scatter" }});
assert.ok(walk(noCacheHost).some((n) => n.textContent === "No cache hit data in this window."));
console.log(JSON.stringify({{ ok: true }}));
"""
    assert _run_node(tmp_path, "test_v560_speed.cjs", node_script)["ok"] is True


def test_overlay_three_group_html_structure() -> None:
    """Verify 3-group/9-section overlay HTML hierarchy, mobile picker parity, and no nested settings tablist."""
    root = _parse_html((V9_DIR / "index.html").read_text(encoding="utf-8"))
    assert root.find_id("v9SettingsTablist") is None
    drawer = root.find_id("v9ProfileDrawer")
    assert drawer is not None and drawer.tag == "dialog"
    groups = drawer.find_all(lambda n: "v9-rail-group" in n.classes)
    assert [g.find_all(lambda n: "v9-rail-group-label" in n.classes)[0].text for g in groups] == ["Account and Access", "Settings", "System and Community"]
    tabs = drawer.find_all(lambda n: n.attrs.get("role") == "tab" and "data-drawer-tab" in n.attrs)
    exp = [("profile", "Profile and Passkeys"), ("leases", "Active Leases"), ("appearance", "Appearance"), ("security", "Security and Timeouts"), ("budget", "Budget and Pricing"), ("notifications", "Notifications"), ("updates", "Updates and Health"), ("newsfeed", "Newsfeed"), ("support", "Support and Glossary")]
    assert [(t.attrs["data-drawer-tab"], t.text) for t in tabs] == exp
    picker = drawer.find_id("v9OverlaySectionPicker")
    assert picker is not None
    optgroups = [c for c in picker.children if c.tag == "optgroup"]
    assert [og.attrs.get("label") for og in optgroups] == ["Account and Access", "Settings", "System and Community"]
    assert [(o.attrs.get("value"), o.text) for og in optgroups for o in og.children if o.tag == "option"] == exp
    budget, about = drawer.find_id("v9SettingsPanelBudget"), drawer.find_id("v9DrawerPanelAbout")
    assert budget is not None and budget.find_id("v9SettingsUpdateCheck") is None and budget.find_id("v9SettingsUpdateStatus") is None
    assert about is not None and about.attrs.get("data-drawer-panel") == "updates"
    for req_id in ("v9SettingsUpdateCheck", "v9SettingsUpdateStatus", "v9AboutRefreshBtn", "v9AboutUpgradeCmd", "v9AboutHealthSection"):
        assert about.find_id(req_id) is not None, f"Missing {req_id} in #v9DrawerPanelAbout"
    cl = about.find_id("v9ChangelogDetails")
    assert cl is not None and cl.tag == "details" and "open" not in cl.attrs
    panels = {p.attrs.get("data-drawer-panel"): p for p in drawer.find_all(lambda n: "data-drawer-panel" in n.attrs)}
    assert panels["profile"].find_id("v9ProfilePasskeysMount") is not None and panels["leases"].find_id("v9ActiveLeasesMount") is not None
    assert panels["security"].find_id("v9SecurityTimeoutsMount") is not None and panels["support"].find_id("v9MetricGlossary") is not None
    footer = next(n for n in drawer.children if n.tag == "footer" and "v9-profile-footer" in n.classes)
    assert footer.find_id("v9LockBtn") is not None


def test_overlay_helpers_node_vm(tmp_path: Path) -> None:
    """Verify V9.OverlayHelpers section aliases, lease filtering, prose/XSS split, and toast dismiss persistence."""
    script = f"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm"), store = {{}}, events = [];
function mkEl(tag) {{
  const attrs = {{}}, cls = new Set(), listeners = {{}}, children = [];
  const node = {{
    tagName: tag.toUpperCase(), dataset: {{}}, textContent: "", children,
    get className() {{ return Array.from(cls).join(" "); }}, set className(v) {{ cls.clear(); String(v || "").split(/\\s+/).filter(Boolean).forEach((c) => cls.add(c)); }},
    classList: {{ add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))), contains: (c) => cls.has(c) }},
    setAttribute: (k, v) => {{ attrs[k] = String(v); }}, getAttribute: (k) => (k in attrs ? attrs[k] : null), hasAttribute: (k) => k in attrs,
    appendChild: (c) => {{ children.push(c); return c; }}, addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    click: () => {{ (listeners.click || []).forEach((fn) => fn({{ target: node }})); }},
    querySelector: (s) => (s === '[data-toast-dismiss-card="1"]' ? children.find((c) => c.getAttribute("data-toast-dismiss-card") === "1") || null : null), querySelectorAll: () => [],
  }};
  return node;
}}
const ctx = {{ window: null, globalThis: null, Math, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, console, document: {{ createElement: mkEl }}, CustomEvent: function(t, o) {{ this.type = t; this.detail = o?.detail; }}, dispatchEvent: (e) => events.push(e), localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }} }} }};
ctx.window = ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_overlay_helpers.js"))}, "utf-8"), ctx);
const H = ctx.AgyV9.OverlayHelpers;
for (const [k, exp] of [["settings","appearance"],["about","updates"],["health","updates"],["issue","support"],["glossary","support"],["account","profile"],["active-leases","leases"],["timeouts","security"],["pricing","budget"],["alerts","notifications"],["news","newsfeed"],["unknown","profile"]]) assert.strictEqual(H.resolveSectionId(k), exp);
const leases = [{{ lease_id: "l1", project_name: "Alpha", standing: true }}, {{ lease_id: "l2", project_name: "Beta", standing: false }}];
const pending = [{{ request_id: "r1", project_name: "Alpha Pending", match_code: "AA11" }}, {{ request_id: "r2", project_name: "Gamma", match_code: "GG22" }}];
assert.deepStrictEqual(H.filterLeases(leases, "", "all", pending).map((x) => x.lease_id), ["l1", "l2"]);
assert.deepStrictEqual(H.filterLeases(leases, "", "standing", pending).map((x) => x.lease_id), ["l1"]);
assert.deepStrictEqual(H.filterLeases(leases, "beta", "timed", pending).map((x) => x.lease_id), ["l2"]);
assert.deepStrictEqual(H.filterLeases(leases, "alpha", "pending", pending).map((x) => x.request_id), ["r1"]);
const split = H.splitProseAndTechnical(["Faster layout polish", "Updated `src/agy_nexus/web_routes.py` with --strict-mode"]);
assert.strictEqual(split.prose[0], "Faster layout polish"); assert.strictEqual(split.technical.length, 1);
const html = H.buildTechDetailsHtml(["<script>alert(1)</script>"]);
assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;") && !html.includes("<script>"));
const mount = mkEl("div");
assert.strictEqual(H.getToastDismissSeconds(), 8);
const card = H.renderAutoDismissCard(mount), btns = card.children[0].children[1].children;
assert.deepStrictEqual(btns.map((b) => b.getAttribute("data-toast-dismiss")), ["8", "15", "30", "0"]);
for (const [idx, sec] of [[1, 15], [2, 30], [3, 0], [0, 8]]) {{ btns[idx].click(); assert.strictEqual(H.getToastDismissSeconds(), sec); assert.strictEqual(btns[idx].getAttribute("aria-pressed"), "true"); }}
assert.strictEqual(events.length, 4);
console.log(JSON.stringify({{ ok: true }}));
"""
    assert _run_node(tmp_path, "test_v560_helpers.cjs", script)["ok"] is True
