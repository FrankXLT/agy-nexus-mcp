#!/usr/bin/env python3
"""tests/test_v540_wave2_git_cockpit_ui.py — v5.4.0 Git Cockpit UI Shell, Quiet CSS & Node VM Suite."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src" / "agy_nexus"
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"
DIST_DIR = V9_DIR / "dist"
PICTOGRAPH_RE = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")

GIT_ASSETS = ("v9/v9_git.css", "v9/v9_git_data.js", "v9/v9_git_graph.js", "v9/v9_git_inspector.js", "v9/v9_git_view.js")
MODULAR_BUDGET_FILES = (
    V9_DIR / "v9_git.css", V9_DIR / "v9_git_data.js", V9_DIR / "v9_git_graph.js", V9_DIR / "v9_git_inspector.js",
    V9_DIR / "v9_git_view.js", V9_DIR / "v9_cockpit_nav.js", V9_DIR / "v9_app.js", V9_DIR / "v9_demo_git.js", SRC_DIR / "web_routes.py",
)
VM_SCRIPTS = (
    "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
    "v9_demo_git.js", "v9_demo_adapter.js", "v9_projects_modal.js", "v9_cockpit_nav.js",
    "v9_git_data.js", "v9_git_graph.js", "v9_git_inspector.js", "v9_git_view.js",
)

_GIT_NODE_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, clipWrites = [], historyCalls = [];
let lastFocusCall = null;
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchPart(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const tokens = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!tokens || tokens.join("") !== part) return false;
  return tokens.every((tok) => {
    if (tok.startsWith("#")) return n.id === tok.slice(1);
    if (tok.startsWith(".")) return n.classList.contains(tok.slice(1));
    if (tok.startsWith("[")) {
      const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok);
      if (!m) return false;
      return m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : (m[1] === "open" ? Boolean(n.open || n.getAttribute("open") !== null) : n.getAttribute(m[1]) !== null);
    }
    return n.tagName === tok.toUpperCase();
  });
}
const matchesSel = (n, s) => splitSel(s).some((p) => matchPart(n, p));
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), id: id || "", parentElement: null, children: [], _ev: ev,
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false, selected: false, clientWidth: 0, _text: "",
    get firstChild() { return this.children[0] || null; },
    get options() { return this.children.filter((c) => c.tagName === "OPTION"); },
    get isConnected() { let c = this; while (c) { if (c === body || c === docEl) return true; c = c.parentElement; } return false; },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); },
    set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: {
      add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)),
      contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))),
    },
    setAttribute(k, v) {
      const s = String(v); attrs[k] = s;
      if (k === "id") { node.id = s; elems[s] = node; } if (k === "class") node.className = s;
      if (k === "open") node.open = true; if (k === "hidden") node.hidden = true; if (k === "disabled") node.disabled = true; if (k === "value") node.value = s;
    },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k === "open" ? Boolean(node.open || "open" in attrs) : (k === "hidden" ? Boolean(node.hidden || "hidden" in attrs) : k in attrs); },
    removeAttribute(k) { delete attrs[k]; if (k === "open") node.open = false; if (k === "hidden") node.hidden = false; if (k === "disabled") node.disabled = false; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    replaceChildren(...a) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    dispatchEvent(e) {
      let stop = false, cur = node;
      const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {});
      while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; }
    },
    click() { node.dispatchEvent({ type: "click", target: node }); },
    focus(opts) { ctx.document.activeElement = node; lastFocusCall = { id: node.getAttribute("data-node-id") || node.id || "", opts: opts || null }; },
    scrollIntoView() {},
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); },
    querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", "");
const document = {
  documentElement: docEl, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener: (t, fn) => { (docEv[t] = docEv[t] || []).push(fn); },
  dispatchEvent: (e) => { const o = Object.assign({ target: document.activeElement || body, preventDefault() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, Error,
  HTMLDialogElement: { prototype: {} },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async (t) => { clipWrites.push(String(t)); return true; } } },
  innerWidth: 1440, innerHeight: 900,
  location: { search: "?demo=1", hash: "#git", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState(_s, _t, u) { historyCalls.push(String(u)); } },
  document, addEventListener: (t, fn) => { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener: () => {},
  dispatchEvent: (e) => { (winEv[e.type] || []).forEach((f) => f(e)); },
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, attrs) => { const n = mkEl(tag, id); Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, v)); (parent || body).appendChild(n); return n; };
const topbar = seed("header", "v9Topbar");
["v9ProjectPickerBtn", "v9ClearProjectBtn", "v9PoolJumpBtn", "v9LaunchCardBtn"].forEach((id) => seed("button", id, topbar));
seed("span", "v9ProjectPickerDot", elems.v9ProjectPickerBtn); seed("span", "v9ProjectPickerText", elems.v9ProjectPickerBtn);
const row2 = seed("nav", "v9Row2Bar"), tabs = seed("div", "v9CockpitTabs", row2), mob = seed("nav", "v9MobileBottomNav");
["analytics", "billing", "handoffs", "relays", "docs", "git"].forEach((k) => {
  const cap = k[0].toUpperCase() + k.slice(1);
  seed("button", `v9Tab${cap}`, tabs, { role: "tab", "data-cockpit-tab": k });
  seed("button", `v9Bnav${cap}`, mob, { role: "tab", "data-cockpit-tab": k });
});
["v9BadgeHandoffs", "v9BadgeRelays", "v9BadgeDocs", "v9BadgeGit", "v9PeriodControlGroup", "v9MetricGroup", "v9Row2ContextPill", "v9OpenUploadBtn"].forEach((id) => seed("div", id, row2));
seed("a", "v9Row2RepoLink", row2);
["v9BnavBadgeHandoffs", "v9BnavBadgeRelays", "v9BnavBadgeDocs", "v9BnavBadgeGit"].forEach((id) => seed("span", id, mob));
const dlg = seed("dialog", "v9ProjectsDialog");
seed("input", "v9ProjectsSearchInput", dlg, { type: "search" }); seed("div", "v9ProjectsList", dlg, { role: "listbox" }); seed("button", "v9ProjectsCloseBtn", dlg);
const gitHost = seed("div", "v9GitHost", seed("section", "v9GitView"));
gitHost.clientWidth = 1040;
"""


class _DomTreeBuilder(HTMLParser):
    """Lightweight HTML parser for DOM structure assertions."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: dict[str, Any] = {"tag": "__root__", "attrs": {}, "children": [], "text": []}
        self._stack: list[dict[str, Any]] = [self.root]
        self._void = {"meta", "link", "input", "br", "hr", "img", "use", "path", "circle", "rect"}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = {"tag": tag.lower(), "attrs": {k: (v or "") for k, v in attrs}, "children": [], "text": []}
        self._stack[-1]["children"].append(node)
        if tag.lower() not in self._void:
            self._stack.append(node)

    def handle_data(self, data: str) -> None:
        self._stack[-1]["text"].append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx]["tag"] == t:
                del self._stack[idx:]
                break


def _walk_nodes(node: dict[str, Any]) -> list[dict[str, Any]]:
    out = [node]
    for child in node["children"]:
        out.extend(_walk_nodes(child))
    return out


def _find_by_id(root: dict[str, Any], elem_id: str) -> dict[str, Any]:
    for n in _walk_nodes(root):
        if n["attrs"].get("id") == elem_id:
            return n
    raise AssertionError(f"Missing element #{elem_id}")


def _run_git_vm(tmp_path: Path, name: str, test_body: str) -> dict[str, Any]:
    """Execute a Node VM behavioral probe against DEMO_SNAPSHOT and Git Cockpit modules."""
    load_paths = [str(WEB_DIR / "demo_snapshot.js"), *[str(V9_DIR / f) for f in VM_SCRIPTS]]
    script = (
        _GIT_NODE_HARNESS
        + f"\n{json.dumps(load_paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9; V9.state.demoMode = true;\n"
        + "V9.state.bundle = V9.DemoAdapter.getDemoStatsBundle('month', 'to_date', 0);\n"
        + "V9.state.wsTree = V9.DemoAdapter.getDemoWorkspaceTree();\n"
        + "(async () => {\n" + test_body + "\n})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });\n"
    )
    probe = tmp_path / name
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v540_html_shell_sprite_and_asset_registration() -> None:
    """Verify 6-tab Row-2 & bottom dock, #v9GitView/#v9GitHost, <3KB sprite, PWA_ASSETS, BUNDLE_SPECS, and dist."""
    html_text = (V9_DIR / "index.html").read_text(encoding="utf-8")
    parser = _DomTreeBuilder()
    parser.feed(html_text)
    parser.close()
    tree = parser.root

    row2_tabs = [n for n in _walk_nodes(_find_by_id(tree, "v9CockpitTabs")) if "data-cockpit-tab" in n["attrs"]]
    assert [n["attrs"].get("id") for n in row2_tabs] == [
        "v9TabAnalytics", "v9TabBilling", "v9TabHandoffs", "v9TabRelays", "v9TabDocs", "v9TabGit",
    ]
    mob_tabs = [n for n in _walk_nodes(_find_by_id(tree, "v9MobileBottomNav")) if "data-cockpit-tab" in n["attrs"]]
    assert [n["attrs"].get("id") for n in mob_tabs] == [
        "v9BnavAnalytics", "v9BnavBilling", "v9BnavHandoffs", "v9BnavRelays", "v9BnavDocs", "v9BnavGit",
    ]
    git_view = _find_by_id(tree, "v9GitView")
    assert "v9GitHost" in {n["attrs"].get("id") for n in _walk_nodes(git_view)}

    sprite_match = re.search(r'<svg\s+class="v9-icon-sprite"[^>]*>.*?</svg>', html_text, re.DOTALL)
    assert sprite_match is not None
    sprite_block = sprite_match.group(0)
    assert 'id="fa-git-branch"' in sprite_block
    assert len(sprite_block.encode("utf-8")) < 3072

    routes_src = (SRC_DIR / "web_routes.py").read_text(encoding="utf-8")
    assert len(routes_src.splitlines()) <= 500
    for asset in GIT_ASSETS:
        assert f'"{asset}"' in routes_src, f"{asset} missing from web_routes.py PWA_ASSETS"

    build_src = (REPO_ROOT / "scripts" / "build_web_bundles.py").read_text(encoding="utf-8")
    for asset in GIT_ASSETS:
        assert f'"web/{asset}"' in build_src, f"web/{asset} missing from BUNDLE_SPECS"

    manifest = json.loads((DIST_DIR / "bundle_manifest.json").read_text(encoding="utf-8"))
    js_bundle_path = DIST_DIR / manifest["bundles"]["v9_studio_js"]["filename"]
    css_bundle_path = DIST_DIR / manifest["bundles"]["v9_studio_css"]["filename"]
    assert js_bundle_path.is_file() and css_bundle_path.is_file()
    js_bundle = js_bundle_path.read_text(encoding="utf-8")
    assert "v9GitView" in js_bundle and "GitData" in js_bundle


def test_v540_quiet_ui_css_and_modular_budgets() -> None:
    """Verify <=500L modular budgets, Quiet UI CSS invariants, zero innerHTML, and node --check."""
    for path in MODULAR_BUDGET_FILES:
        lines = len(path.read_text(encoding="utf-8").splitlines())
        assert lines <= 500, f"{path.name} has {lines} lines (>500)"

    css_text = (V9_DIR / "v9_git.css").read_text(encoding="utf-8")
    assert "!important" not in css_text
    assert not re.search(r"in\s+oklch", css_text, re.IGNORECASE)
    assert "@layer views" in css_text and "@layer utilities" in css_text
    assert "prefers-reduced-motion: reduce" in css_text
    assert re.search(r"@media\s*\(max-width:\s*679px\).*?grid-template-columns:\s*repeat\(6,\s*minmax\(0,\s*1fr\)\)", css_text, re.DOTALL)
    assert css_text.isascii() and not PICTOGRAPH_RE.search(css_text)

    for decl in re.findall(r"font-size\s*:\s*([^;}{]+)", css_text):
        val = decl.strip()
        if m := re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)px", val):
            assert float(m.group(1)) >= 11.0, f"Font size below 11px floor: {val}"
        elif m := re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)rem", val):
            assert float(m.group(1)) >= 0.6875, f"Font size below 11px rem floor: {val}"
        else:
            assert val.startswith("var(--ts-"), f"Unexpected font-size token: {val}"

    git_js = [V9_DIR / f"v9_git_{part}.js" for part in ("data", "graph", "inspector", "view")]
    for path in git_js:
        text = path.read_text(encoding="utf-8")
        assert not PICTOGRAPH_RE.search(text), f"Pictograph found in {path.name}"
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML"):
            assert bad not in text, f"{bad} found in {path.name}"
    check_js = (
        "const { execFileSync } = require('child_process');"
        f"for (const f of {json.dumps([str(p) for p in git_js])}) execFileSync(process.execPath, ['--check', f]);"
    )
    proc = subprocess.run(["node", "-e", check_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_v540_vm_hash_routing_and_git_data(tmp_path: Path) -> None:
    """Verify #git/branches routing, GitData demo+live normalization, filterGraphModel, and 401 propagation."""
    body = r"""
const hashGit = V9.normalizeCockpitHash("#git");
const hashBr = V9.normalizeCockpitHash("branches");
const wsView = V9.WorkspacesState.normalizeCockpitView("", "#git");
const setView = V9.WorkspacesState.setCockpitView("git");
V9.syncUrlState();
const cockpitDemo = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp");
const allFilt = V9.GitData.filterGraphModel(cockpitDemo, { branchRef: "all", ownerMode: "all" });
const actFilt = V9.GitData.filterGraphModel(cockpitDemo, { branchRef: "all", ownerMode: "active" });
const sessFilt = V9.GitData.filterGraphModel(cockpitDemo, { branchRef: "all", ownerMode: "session:c39f72e1-64b8-4d09-a2c5-9e81b4700204" });
const dpFilt = V9.GitData.filterGraphModel(cockpitDemo, { branchRef: "all", ownerMode: "author:DP" });
const brFilt = V9.GitData.filterGraphModel(cockpitDemo, { branchRef: "wt:wt_feat_lanes", ownerMode: "all" });
const namedBrFilt = V9.GitData.filterGraphModel(cockpitDemo, { branchRef: "feat/git-lanes", ownerMode: "all" });

V9.state.demoMode = false; V9.GitData.clearCache();
let unauthMsgs = [];
V9.handleUnauthorized = (m) => unauthMsgs.push(m);
V9.apiFetch = async (path) => {
  if (path.includes("/topology")) return { ok: true, repo_id: "r1", branches: [{ name: "main", lane: 0 }], commits: [
    { sha: "tip1", is_working_tip: true, worktree_id: "wt1", branch: "main", lane: 0, author_name: "Maya Lin" },
    { sha: "abc12345", parents: [], branch: "main", lane: 0, author_name: "Devon Park", subject: "live commit" },
  ], uncommitted_nodes: [] };
  if (path.includes("/branches")) return { ok: true, branches: [{ name: "main", lane: 0 }], collaborators: [{ name: "Maya Lin", initials: "ML" }, { name: "Devon Park", initials: "DP" }] };
  return { ok: true, staged: [], modified: [], untracked: [], conflicted: [], files: [] };
};
const liveModel = await V9.GitData.fetchProjectCockpit({ repo: "r1" });

V9.GitData.clearCache();
V9.apiFetch = async () => ({ ok: false, locked: true, error: "Locked" });
let err401 = null;
try { await V9.GitData.fetchRepos("r1", { force: true }); } catch (e) { err401 = { status: e.status, auth: e.authRequired }; }

console.log(JSON.stringify({
  hashGit, hashBr, wsView, setView, lastHist: historyCalls[historyCalls.length - 1],
  demoTips: cockpitDemo.uncommitted_nodes.length,
  demoCommitsHaveTip: cockpitDemo.commits.some((c) => c.is_working_tip),
  collabs: cockpitDemo.collaborators.map((c) => c.name),
  allCount: allFilt.matched_node_ids.length, actCount: actFilt.matched_node_ids.length,
  sessIds: sessFilt.commits.map((c) => c.sha), dpIds: dpFilt.commits.map((c) => c.sha),
  dpAuthors: dpFilt.commits.map((c) => c.author?.initials),
  brWorktrees: brFilt.commits.map((c) => c.worktree_id), namedBrNames: namedBrFilt.branches.map((b) => b.name),
  liveTipCount: liveModel.uncommitted_nodes.length, liveTipFlag: liveModel.uncommitted_nodes[0]?.is_working_tip,
  liveCommitTipFlag: liveModel.commits[0]?.is_working_tip, liveCollabs: liveModel.collaborators.map((c) => c.name),
  err401, unauthCount: unauthMsgs.length,
}));
"""
    out = _run_git_vm(tmp_path, "v540_routing_data.cjs", body)
    assert out["hashGit"] == "git" and out["hashBr"] == "git"
    assert out["wsView"] == "git" and out["setView"] == "git" and out["lastHist"].endswith("#git")
    assert out["demoTips"] >= 1 and not out["demoCommitsHaveTip"]
    assert {"Maya Lin", "Devon Park"} <= set(out["collabs"])
    assert 0 < out["actCount"] < out["allCount"]
    assert out["sessIds"] == ["c30e71a8"]
    assert "c30e71a8" in out["dpIds"] and out["dpAuthors"] and all(a == "DP" for a in out["dpAuthors"])
    assert out["brWorktrees"] and all(w == "wt_feat_lanes" for w in out["brWorktrees"])
    assert out["namedBrNames"] == ["feat/git-lanes"]
    assert out["liveTipCount"] == 1 and out["liveTipFlag"] is True and out["liveCommitTipFlag"] is False
    assert {"Maya Lin", "Devon Park"} <= set(out["liveCollabs"])
    assert out["err401"] == {"status": 401, "auth": True} and out["unauthCount"] >= 1


def test_v540_vm_git_graph_svg_and_keyboard_nav(tmp_path: Path) -> None:
    """Verify GitGraph SVG rails, pagination, IDLE tip fallback, commit age, pills, keyboard nav, and empty state."""
    body = r"""
const model = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp");
const host = document.createElement("div"); host.clientWidth = 840; document.body.appendChild(host);
let selectedNodes = [];
const gOut = V9.GitGraph.renderGraph(host, model, { onSelectNode: (raw) => selectedNodes.push(raw.node_id || raw.sha) });
const railEls = host.querySelectorAll(".v9-git-rail"), svgH = Number(gOut.svg.getAttribute("height"));
const railSpans = railEls.map((r) => [Number(r.getAttribute("y1")), Number(r.getAttribute("y2"))]);
const edges = host.querySelectorAll(".v9-git-edge").map((e) => e.getAttribute("d") || "");
const hasBezier = edges.some((d) => /\sC\s/.test(d)), tipRings = host.querySelectorAll(".v9-git-tip-ring").length;
const nodes = host.querySelectorAll(".v9-git-node"), commitAges = host.querySelectorAll(".v9-git-commit-age").map((n) => n.textContent);
const t1 = nodes.find((n) => n.getAttribute("data-node-id") === "f20b84c1");
const t2 = nodes.find((n) => n.getAttribute("data-node-id") === "c30e71a8");
const t3 = nodes.find((n) => n.getAttribute("data-node-id") === "a10c532e");
nodes[0].focus(); nodes[0].dispatchEvent({ type: "keydown", key: "ArrowDown" });
const focusedAfterDown = document.activeElement?.getAttribute("data-node-id") || "";
document.activeElement.dispatchEvent({ type: "keydown", key: "Enter" });
const pressedAfterEnter = document.activeElement?.getAttribute("aria-pressed");
const pageHost = document.createElement("div"); pageHost.clientWidth = 840;
const manyCommits = Array.from({ length: 20 }, (_, i) => ({
  sha: `c00000${String(i).padStart(2, "0")}`, branch: "main", lane: 0, subject: `commit ${i}`,
  authored_at: new Date(Date.now() - (i + 1) * 3600000).toISOString(), parents: i < 19 ? [`c00000${String(i + 1).padStart(2, "0")}`] : [],
}));
const dirtyTipOut = V9.GitGraph.renderGraph(pageHost, {
  branches: [{ name: "main", lane: 0 }],
  uncommitted_nodes: [{ node_id: "wt_tip:w1", branch: "main", lane: 0, is_working_tip: true, dirty_files_total: 2, is_dirty: true }],
  commits: manyCommits,
}, {});
const initialPageCount = pageHost.querySelectorAll(".v9-git-node").length;
const moreBtn = pageHost.querySelector(".v9-git-more-btn"), moreBtnText = moreBtn?.textContent || "";
moreBtn.click();
const expandedPageCount = pageHost.querySelectorAll(".v9-git-node").length;
const emptyHost = document.createElement("div");
V9.GitGraph.renderGraph(emptyHost, { lanes: [], branches: [], commits: [], uncommitted_nodes: [] }, {});
console.log(JSON.stringify({
  rails: railEls.length, svgH, railSpans, edgeCount: edges.length, hasBezier, tipRings,
  ageCount: commitAges.length, nodeCount: nodes.length, agesNonEmpty: commitAges.every(Boolean),
  initialPageCount, moreBtnText, expandedPageCount, moreGoneAfterExpand: !pageHost.querySelector(".v9-git-more-btn"),
  dirtyTipStatus: dirtyTipOut.rows[0]?.status || "",
  t1SessionPills: t1.querySelectorAll(".v9-git-svg-pill.is-session").length,
  t2WavePills: t2.querySelectorAll(".v9-git-svg-pill.is-wave").length,
  t3SessionPills: t3.querySelectorAll(".v9-git-svg-pill.is-session").length,
  firstId: nodes[0].getAttribute("data-node-id"), secondId: nodes[1].getAttribute("data-node-id"),
  focusedAfterDown, pressedAfterEnter, selectedNodes, emptyMsg: emptyHost.querySelector(".v9-git-graph-empty")?.textContent || "",
}));
"""
    out = _run_git_vm(tmp_path, "v540_graph.cjs", body)
    assert out["rails"] >= 4 and out["edgeCount"] >= 4 and out["hasBezier"] is True and out["tipRings"] >= 1
    assert all(38 <= y1 <= y2 < out["svgH"] for y1, y2 in out["railSpans"])
    assert any(y1 == y2 for y1, y2 in out["railSpans"])
    assert out["ageCount"] == out["nodeCount"] and out["agesNonEmpty"] is True
    assert out["initialPageCount"] == 15 and "Show older commits" in out["moreBtnText"]
    assert out["expandedPageCount"] == 21 and out["moreGoneAfterExpand"] is True
    assert out["dirtyTipStatus"] == "IDLE"
    assert out["t1SessionPills"] == 1 and out["t2WavePills"] == 1 and out["t3SessionPills"] == 0
    assert out["focusedAfterDown"] == out["secondId"] and out["pressedAfterEnter"] == "true"
    assert out["selectedNodes"] == [out["secondId"]] and "No commits" in out["emptyMsg"]


def test_v540_vm_git_inspector_effort_diff_security(tmp_path: Path) -> None:
    """Verify effort card unification, diffContainer, @@/header cleanup, Wrap Lines, file badges, generated disclosure, and XSS safety."""
    body = r"""
const model = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp");
const pane = document.createElement("div"), diffBand = document.createElement("div");
diffBand.className = "v9-git-diff-band"; document.body.append(pane, diffBand);
const selT1 = V9.GitData.resolveNodeSelection(model, "wt_tip:wt_develop");
const diffRes = await V9.GitData.fetchDiff({ repo: "agy-nexus-mcp", worktree: "wt_develop", scope: "unstaged", path: "src/git_lease_scrubber.py" });
let openedDocsSid = "", bracketPicked = [], loadedOffset = null, switchedScope = "";
V9.GitInspector.renderInspector(pane, {
  model, selection: selT1, diff: diffRes, diffScope: "unstaged", selectedPath: "src/git_lease_scrubber.py", diffContainer: diffBand,
  onOpenDocs: (sid) => { openedDocsSid = sid; }, onSelectFile: (f, sc) => bracketPicked.push([f.path, sc]),
  onSelectScope: (sc) => { switchedScope = sc; }, onLoadMoreDiff: (off) => { loadedOffset = off; },
});
const diffInPane = pane.querySelectorAll(".v9-git-diff-reader").length;
const diffInBand = diffBand.querySelectorAll(".v9-git-diff-reader").length;
const hunkTexts = diffBand.querySelectorAll(".v9-git-diff-line.is-hunk").map((n) => n.querySelector(".v9-git-diff-code")?.textContent || "");
const hunkGutters = diffBand.querySelectorAll(".v9-git-diff-line.is-hunk").map((n) => n.querySelector(".v9-git-diff-ln")?.textContent || "");
const singleFileMetaCount = diffBand.querySelectorAll(".v9-git-diff-line.is-meta").length;
const wrapBtn = diffBand.querySelector(".v9-git-wrap-btn");
const wrapBefore = diffBand.querySelector(".v9-git-diff-body").classList.contains("is-wrapped");
wrapBtn.click();
const wrapAfterOn = diffBand.querySelector(".v9-git-diff-body").classList.contains("is-wrapped");
wrapBtn.click();
const wrapAfterOff = diffBand.querySelector(".v9-git-diff-body").classList.contains("is-wrapped");
const devEffortCards = pane.querySelectorAll(".v9-git-stats-card").map((c) => ({
  title: c.querySelector(".v9-git-stats-title")?.textContent || "", hasBudget: Boolean(c.querySelector(".v9-git-ctx-bar")),
}));
const stagedPillText = pane.querySelector('[data-file-scope="staged"]')?.querySelector(".v9-git-file-meta")?.querySelector(".v9-git-pill")?.textContent || "";
const allFilePills = pane.querySelectorAll(".v9-git-file-meta").flatMap((m) => m.querySelectorAll(".v9-git-pill").map((p) => p.textContent)).filter((t) => t.length === 1);
pane.querySelector("[data-git-copy-sid]").click();
await Promise.resolve();
pane.querySelector("[data-git-open-docs]").click();
diffBand.querySelector('[data-diff-scope="staged"]').click();
const treeGroups = pane.querySelectorAll("details.v9-git-tree-group").length;
const ctxHead = pane.querySelector(".v9-git-ctx-head")?.textContent || "";
const poolSegs = ["is-google", "is-partner", "is-api"].map((c) => pane.querySelectorAll(`.v9-git-pool-seg.${c}`).length);
document.dispatchEvent({ type: "keydown", key: "]", target: pane });
document.dispatchEvent({ type: "keydown", key: "[", target: pane });
document.dispatchEvent({ type: "keydown", key: "]", target: document.createElement("input") });

const selSingle = V9.GitData.resolveNodeSelection(model, "f20b84c1");
V9.GitInspector.renderInspector(pane, { model, selection: selSingle, diffScope: "commit", diffContainer: diffBand });
const singleEffortCards = pane.querySelectorAll(".v9-git-stats-card").map((c) => ({
  title: c.querySelector(".v9-git-stats-title")?.textContent || "", hasBudget: Boolean(c.querySelector(".v9-git-ctx-bar")),
}));

const selT3 = V9.GitData.resolveNodeSelection(model, "a10c532e");
const xssStr = '<script>alert(1)</script><img src=x onerror=alert(2)>';
selT3.node.subject = xssStr;
V9.GitInspector.renderInspector(pane, {
  model, selection: selT3, diffScope: "commit", diffContainer: diffBand,
  commitFiles: [
    { path: "CHANGELOG.md", status: "modified", added: 10, deleted: 2 },
    { path: "web/demo_snapshot.js", status: "modified", added: 5, deleted: 1 },
    { path: "web/v9/dist/app.min.js", status: "modified", added: 1, deleted: 0 },
  ],
  diff: { diff_text: `@@ -1,1 +1,1 @@\n+${xssStr}`, redacted: true, is_sensitive: true, redaction_reason: "sensitive_filename", secrets_scrubbed: 2, is_binary: true, truncated: true, returned_lines: 50, total_lines: 120, next_offset_lines: 50 },
  onLoadMoreDiff: (off) => { loadedOffset = off; },
});
diffBand.querySelector("[data-git-load-more]").click();
const genDisc = pane.querySelector("details.v9-git-gen-disclosure");
console.log(JSON.stringify({
  clipWrites, openedDocsSid, switchedScope, treeGroups, ctxHead, poolSegs, bracketPicked, loadedOffset,
  diffInPane, diffInBand, hunkTexts, hunkGutters, singleFileMetaCount, wrapBefore, wrapAfterOn, wrapAfterOff,
  devEffortCards, singleEffortCards, stagedPillText, allFilePills,
  commitGroupTitles: pane.querySelectorAll("details.v9-git-tree-group").map((d) => d.querySelector("summary")?.textContent || ""),
  commitDiffScopes: diffBand.querySelectorAll("[data-diff-scope]").map((b) => b.getAttribute("data-diff-scope")),
  genOpen: genDisc?.open, genText: genDisc?.textContent || "",
  banners: [...pane.querySelectorAll(".v9-git-notice-banner"), ...diffBand.querySelectorAll(".v9-git-notice-banner")].map((b) => b.textContent),
  scriptCount: pane.querySelectorAll("script").length + diffBand.querySelectorAll("script").length,
  imgCount: pane.querySelectorAll("img").length + diffBand.querySelectorAll("img").length,
  hasLiteralXssTitle: pane.textContent.includes(xssStr),
  diffCodeText: diffBand.querySelectorAll(".v9-git-diff-code").map((c) => c.textContent).join("\n"),
}));
"""
    out = _run_git_vm(tmp_path, "v540_inspector.cjs", body)
    assert out["diffInPane"] == 0 and out["diffInBand"] == 1 and out["singleFileMetaCount"] == 0
    assert out["hunkTexts"] and all(h.startswith("@@") and "@@" in h[2:] for h in out["hunkTexts"])
    assert out["hunkGutters"] == [""] * len(out["hunkTexts"])
    assert out["wrapBefore"] is False and out["wrapAfterOn"] is True and out["wrapAfterOff"] is False
    assert out["devEffortCards"] == [
        {"title": "Selected Session Effort", "hasBudget": True},
        {"title": "Branch Phase Total (develop)", "hasBudget": False},
    ]
    assert out["singleEffortCards"] == [{"title": "Session & Branch Effort", "hasBudget": True}]
    assert out["stagedPillText"] == "A" and "S" not in out["allFilePills"] and set(out["allFilePills"]) <= {"M", "A", "D", "R", "U", "C"}
    assert out["commitGroupTitles"] == ["Commit Files1"] and out["commitDiffScopes"] == []
    assert out["genOpen"] is False and "demo_snapshot.js" in out["genText"] and "app.min.js" in out["genText"]
    assert out["clipWrites"] == ["e82b4d90-51a4-4c7e-b39f-8a62d1070160"] and out["openedDocsSid"] == "e82b4d90-51a4-4c7e-b39f-8a62d1070160"
    assert out["switchedScope"] == "staged" and out["treeGroups"] >= 3 and "700" in out["ctxHead"]
    assert out["poolSegs"] == [2, 2, 2] and len(out["bracketPicked"]) == 2 and out["loadedOffset"] == 50
    joined_banners = "\n".join(out["banners"])
    for expected in ("Unattributed commit", "Sensitive file content redacted: sensitive_filename", "Sensitive patterns scrubbed (2)", "Binary file", "Diff truncated (50 of 120 lines shown)"):
        assert expected in joined_banners
    assert out["scriptCount"] == 0 and out["imgCount"] == 0
    assert out["hasLiteralXssTitle"] is True and "<script>alert(1)</script>" in out["diffCodeText"]


def test_v540_vm_git_view_rollup_filters_mobile_lifecycle(tmp_path: Path) -> None:
    """Verify GitView Home Rollup, nav badge, Status select, diff-band placement, 390px mobile pane, and reset."""
    body = r"""
V9.CockpitNav.bindEvents({ onSelectProject: () => V9.GitView.init() });
V9.state.soloProject = "";
await V9.GitView.init(elems.v9GitHost);
const demoRepos = (await V9.GitData.fetchRepos("")).repos, cardEls = elems.v9GitHost.querySelectorAll(".v9-git-rollup-card");
const rollupCards = cardEls.length;
const allHaveShortSha = demoRepos.every((r, i) => Boolean(r.summary?.unborn) || (cardEls[i]?.querySelector(".v9-git-rollup-meta")?.textContent || "").includes(r.summary.short_sha));
const zeroSignalOmitted = !/(?:\b0 sessions|\+0 \/ -0|\b1 worktrees?\b)/.test(elems.v9GitHost.textContent);
const activeClassAccurate = demoRepos.every((r, i) => cardEls[i]?.classList.contains("is-active") === (Number(r.summary?.active_sessions_count || 0) > 0));
const demoHomeGitBadge = V9.CockpitNav.computeBadgeCounts(V9.state.bundle, V9.state.wsTree, null, "").git;
const demoDirtySum = Number(V9.state.bundle?.project_hierarchy?.git_rollup?.dirty_count || 0);
const synthGitBadge = V9.CockpitNav.computeBadgeCounts({ project_hierarchy: { top_projects: [
  { project_id: "r1", git_summary: { dirty_count: 7, active_sessions_count: 1 } },
  { project_id: "r2", git_summary: { dirty_count: 4, active_sessions_count: 0 } },
  { project_id: "r3", git_summary: { dirty_count: 0, active_sessions_count: 0 } },
] } }, null, null, "").git;
elems.v9GitHost.querySelector('[data-git-inspect="agy-nexus-mcp"]').click();
await new Promise((r) => setTimeout(r, 20));
const scopedProject = V9.state.soloProject, stage = elems.v9GitHost.querySelector(".v9-git-stage");
const split = elems.v9GitHost.querySelector(".v9-git-split"), diffBand = elems.v9GitHost.querySelector(".v9-git-diff-band");
const diffBandBelowSplit = stage.children.indexOf(diffBand) > stage.children.indexOf(split) && Boolean(diffBand?.querySelector(".v9-git-diff-reader")) && !split.querySelector(".v9-git-diff-reader");
const initCollapsed = split.getAttribute("data-inspector-collapsed"), totalNodesBefore = elems.v9GitHost.querySelectorAll(".v9-git-node").length;
const statusSel = elems.v9GitHost.querySelector('select[aria-label="Status filter"]');
statusSel.value = "active"; statusSel.dispatchEvent(new ctx.Event("change"));
const dimmedAfterActive = elems.v9GitHost.querySelectorAll(".v9-git-node.is-dimmed").length;
const statusSel2 = elems.v9GitHost.querySelector('select[aria-label="Status filter"]');
statusSel2.value = "all"; statusSel2.dispatchEvent(new ctx.Event("change"));
const dimmedAfterAll = elems.v9GitHost.querySelectorAll(".v9-git-node.is-dimmed").length;
elems.v9GitHost.querySelector(".v9-git-collapse-btn").click();
const afterCollapse = elems.v9GitHost.querySelector(".v9-git-split").getAttribute("data-inspector-collapsed");
const colExpandedAttr = elems.v9GitHost.querySelector(".v9-git-collapse-btn").getAttribute("aria-expanded");
ctx.innerWidth = 390;
const targetNode = elems.v9GitHost.querySelector('[data-node-id="c30e71a8"]');
targetNode.focus(); targetNode.click();
await new Promise((r) => setTimeout(r, 20));
const mobileStageInsp = elems.v9GitHost.querySelector(".v9-git-stage").getAttribute("data-mobile-pane");
const mobilePaneInsp = elems.v9GitHost.querySelector(".v9-git-split").getAttribute("data-mobile-pane");
elems.v9GitHost.querySelector(".v9-git-mobile-back-btn").click();
const mobileStageGraph = elems.v9GitHost.querySelector(".v9-git-stage").getAttribute("data-mobile-pane");
const mobilePaneGraph = elems.v9GitHost.querySelector(".v9-git-split").getAttribute("data-mobile-pane");
const focusAfterBack = lastFocusCall;
elems.v9GitHost.querySelector('.v9-git-lane-pill[data-lane="2"]').click();
const lanePressed = elems.v9GitHost.querySelector('.v9-git-lane-pill[data-lane="2"]').getAttribute("aria-pressed");
elems.v9GitHost.querySelector('.v9-git-lane-pill[data-lane="2"]').click();
const cockpitDemo = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp"), fitWrap = ctx.document.createElement("div");
fitWrap.clientWidth = 340; const fit340 = Number(V9.GitGraph.renderGraph(fitWrap, cockpitDemo, {}).svg.getAttribute("width"));
fitWrap.clientWidth = 780; const fit780 = Number(V9.GitGraph.renderGraph(fitWrap, cockpitDemo, {}).svg.getAttribute("width"));
const unkOut = V9.GitGraph.renderGraph(fitWrap, { branches: [{ name: "main", lane: 0 }], uncommitted_nodes: [{ node_id: "wt_tip:w", branch: "main", lane: 0, author: { name: "Local Worktree", initials: "" } }], commits: [{ sha: "c1", branch: "main", lane: 0, author: { name: "Unknown", initials: "" }, attribution: { author: { name: "Ada", initials: "AD" } } }] }, {});
V9.GitView.onThemeChange();
const childrenBeforeReset = elems.v9GitHost.children.length;
V9.GitView.reset();
console.log(JSON.stringify({
  rollupCards, allHaveShortSha, zeroSignalOmitted, activeClassAccurate, demoHomeGitBadge, demoDirtySum, synthGitBadge,
  scopedProject, diffBandBelowSplit, initCollapsed, totalNodesBefore, dimmedAfterActive, dimmedAfterAll, afterCollapse, colExpandedAttr,
  mobileStageInsp, mobilePaneInsp, mobileStageGraph, mobilePaneGraph, focusAfterBack, lanePressed, fit340, fit780, unkText: unkOut.svg.textContent || "",
  childrenBeforeReset, childrenAfterReset: elems.v9GitHost.children.length,
}));
"""
    out = _run_git_vm(tmp_path, "v540_view_lifecycle.cjs", body)
    assert out["rollupCards"] == 10 and out["allHaveShortSha"] is True and out["zeroSignalOmitted"] is True and out["activeClassAccurate"] is True
    assert out["synthGitBadge"] == 2 and 1 <= out["demoHomeGitBadge"] < out["demoDirtySum"]
    assert out["scopedProject"] == "agy-nexus-mcp" and out["diffBandBelowSplit"] is True and out["initCollapsed"] == "false" and out["afterCollapse"] == "true" and out["colExpandedAttr"] == "false"
    assert 0 < out["dimmedAfterActive"] < out["totalNodesBefore"] and out["dimmedAfterAll"] == 0
    assert out["mobileStageInsp"] == "inspector" and out["mobilePaneInsp"] == "inspector" and out["mobileStageGraph"] == "graph" and out["mobilePaneGraph"] == "graph"
    assert out["focusAfterBack"] == {"id": "c30e71a8", "opts": {"preventScroll": True}} and out["lanePressed"] == "true"
    assert out["fit340"] <= 340 and out["fit780"] <= 780 and "UN" not in out["unkText"] and "LW" not in out["unkText"] and "AD" in out["unkText"]
    assert out["childrenBeforeReset"] > 0 and out["childrenAfterReset"] == 0


def test_v540_vm_git_view_wave2b_p1_contracts(tmp_path: Path) -> None:
    """Verify mock rollup, normalizeRepo P1 fields, hunk header/gen disclosure/untracked scope, diffSeq guard, and mobile Row 2 collapse."""
    body = r"""
const origFetchRepos = V9.GitData.fetchRepos, origFetchCockpit = V9.GitData.fetchProjectCockpit, origFetchDiff = V9.GitData.fetchDiff, origDemoRepos = V9.DemoAdapter.getDemoGitRepos;
V9.DemoAdapter.getDemoGitRepos = () => ({ ok: true, demo: true, repos: [{ project_id: "u1", unborn: true, additions: 42, deletions: 7, short_sha: "abc1234" }, { project_id: "u2", summary: { unborn: false, additions: 120, deletions: 18, head_sha: "def5678901" } }] });
const [nrTop, nrSum] = (await V9.GitData.fetchRepos("", { force: true })).repos;
V9.DemoAdapter.getDemoGitRepos = origDemoRepos; V9.GitData.clearCache(); V9.state.soloProject = "";
V9.GitData.fetchRepos = async () => ({ repos: [
  { project_id: "p1", repo_id: "p1::infra-a", project_name: "Network Ops", slug: "p1-a", display_path: "/ws/devops/infra-a", summary: { available: true, active_branch: "main", branch_count: 1, worktree_count: 2, active_sessions_count: 1 } },
  { project_id: "p1", repo_id: "p1::infra-b", project_name: "Network Ops", slug: "p1-b", display_path: "/ws/devops/infra-b", summary: { available: true, active_branch: "main", branch_count: 2, worktree_count: 1, active_sessions_count: 0 } },
  { project_id: "p2", repo_id: "p2::unborn", project_name: "Fresh Init", slug: "p2-unborn", display_path: "/ws/devops/fresh", summary: { available: true, unborn: true, active_branch: "main", branch_count: 1, worktree_count: 1, active_sessions_count: 0 } },
] });
await V9.GitView.init(elems.v9GitHost);
const mockCards = elems.v9GitHost.querySelectorAll(".v9-git-rollup-card"), mockActiveFlags = mockCards.map((c) => c.classList.contains("is-active"));
const unbornCardMeta = mockCards[2]?.querySelector(".v9-git-rollup-meta")?.textContent || "", dupSubs = elems.v9GitHost.querySelectorAll(".v9-git-rollup-sub").map((n) => n.textContent);
const hasSingleBranch = elems.v9GitHost.textContent.includes("1 branch") && !elems.v9GitHost.textContent.includes("1 branches");
V9.GitData.fetchRepos = origFetchRepos;
const cockpit = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp"), selTip = V9.GitData.resolveNodeSelection(cockpit, cockpit.uncommitted_nodes[0]);
cockpit.status = { worktree_id: cockpit.status?.worktree_id || "wt_main", staged: [], modified: [{ path: "web/v9/dist/app.min.js", status: "modified", added: 1, deleted: 0 }], untracked: [{ path: "notes.txt", status: "untracked", added: 3, deleted: 0 }], conflicted: [] };
const p2 = ctx.document.createElement("div"), d2 = ctx.document.createElement("div"); let pickedUntrackedScope = "";
const hunkDiff = { diff_text: "diff --git a/notes.txt b/notes.txt\nindex 111..222 100644\n--- a/notes.txt\n+++ b/notes.txt\n@@ -1,2 +1,2 @@\n--- comment\n+++ expr" };
const inspOpts = { model: cockpit, selection: selTip, diffScope: "untracked", selectedPath: "notes.txt", diffContainer: d2, diff: hunkDiff, onSelectFile: (_f, sc) => { pickedUntrackedScope = sc; } };
V9.GitInspector.renderInspector(p2, inspOpts);
const hunkMetaCount = d2.querySelectorAll(".v9-git-diff-line.is-meta").length, hunkCodes = d2.querySelectorAll(".v9-git-diff-code").map((c) => c.textContent);
const untrackedTabActive = d2.querySelector('[data-diff-scope="unstaged"]')?.classList.contains("is-active") === true;
p2.querySelectorAll("details.v9-git-tree-group").find((g) => (g.querySelector("summary")?.textContent || "").startsWith("Untracked"))?.querySelector(".v9-git-file-btn")?.click();
const disc1 = p2.querySelector("details.v9-git-gen-disclosure"); disc1.open = true; disc1.dispatchEvent(new ctx.Event("toggle"));
V9.GitInspector.renderInspector(p2, Object.assign({}, inspOpts, { diff: { diff_text: "@@ -1,1 +1,1 @@\n+re-rendered" } }));
const genOpenPersisted = Boolean(p2.querySelector("details.v9-git-gen-disclosure")?.open);
let resolveStaleSwitch, resolveStaleHome, callIdx = 0;
V9.GitData.fetchDiff = () => (++callIdx === 1 ? new Promise((r) => { resolveStaleSwitch = r; }) : Promise.resolve({ diff_text: "@@ -1,1 +1,1 @@\n+FRESH_DIFF" }));
V9.state.soloProject = "agy-nexus-mcp"; await V9.GitView.init(elems.v9GitHost);
V9.state.soloProject = "quiet-ui-skills"; await V9.GitView.init(elems.v9GitHost);
const switchedRepoClean = elems.v9GitHost.textContent.includes("q140a11") && !elems.v9GitHost.textContent.includes("e82b4d90");
resolveStaleSwitch({ diff_text: "@@ -1,1 +1,1 @@\n+STALE_SWITCH_SENTINEL" }); await new Promise((r) => setTimeout(r, 15));
const staleSwitchBlocked = !elems.v9GitHost.textContent.includes("STALE_SWITCH_SENTINEL") && elems.v9GitHost.textContent.includes("FRESH_DIFF");
V9.GitData.fetchDiff = () => new Promise((r) => { resolveStaleHome = r; });
V9.state.soloProject = "agy-nexus-mcp"; await V9.GitView.init(elems.v9GitHost);
V9.state.soloProject = ""; await V9.GitView.init(elems.v9GitHost);
resolveStaleHome({ diff_text: "@@ -1,1 +1,1 @@\n+STALE_HOME_SENTINEL" }); await new Promise((r) => setTimeout(r, 15));
const staleHomeBlocked = !elems.v9GitHost.textContent.includes("STALE_HOME_SENTINEL") && elems.v9GitHost.querySelectorAll(".v9-git-rollup-card").length === 10;
V9.GitData.fetchDiff = origFetchDiff;
ctx.innerWidth = 390; V9.state.soloProject = ""; V9.CockpitNav.syncChrome({ view: "git" });
const mobHomeHidden = elems.v9Row2Bar.classList.contains("is-mobile-hidden") && elems.v9Row2Bar.getAttribute("aria-hidden") === "true" && elems.v9Row2Bar.hidden === true;
V9.state.soloProject = "agy-nexus-mcp"; V9.CockpitNav.syncChrome({ view: "git" });
const mobScopedHidden = elems.v9Row2Bar.classList.contains("is-mobile-hidden") && elems.v9Row2Bar.getAttribute("aria-hidden") === "true" && elems.v9Row2Bar.hidden === true;
ctx.innerWidth = 1440; V9.CockpitNav.syncChrome({ view: "git" });
const deskVisible = !elems.v9Row2Bar.classList.contains("is-mobile-hidden") && elems.v9Row2Bar.hidden === false;
V9.GitData.fetchProjectCockpit = async () => ({ repo_id: "p3", branches: [{ name: "main", lane: 0 }], worktrees: [{ worktree_id: "wt_b", branch: "main" }], status: { worktree_id: "wt_a", files: [] }, uncommitted_nodes: [{ node_id: "wt_tip:wt_b", worktree_id: "wt_b", branch: "main", lane: 0, is_working_tip: true }], commits: [] });
V9.state.soloProject = "p3"; await V9.GitView.init(elems.v9GitHost);
V9.GitData.fetchProjectCockpit = async () => { const e = new Error("Forbidden"); e.status = 403; e.authRequired = true; throw e; };
elems.v9GitHost.querySelector('[data-node-id="wt_tip:wt_b"]').click(); await new Promise((r) => setTimeout(r, 20));
const authCards403 = elems.v9GitHost.textContent.includes("Sign in / Unlock to view live Git repositories");
V9.GitData.fetchProjectCockpit = origFetchCockpit; V9.GitView.reset();
console.log(JSON.stringify({
  nrTop, nrSum, mockActiveFlags, unbornCardMeta, dupSubs, hasSingleBranch, hunkMetaCount, hunkCodes, untrackedTabActive, pickedUntrackedScope,
  genOpenPersisted, switchedRepoClean, staleSwitchBlocked, staleHomeBlocked, mobHomeHidden, mobScopedHidden, deskVisible, authCards403,
}));
"""
    out = _run_git_vm(tmp_path, "v540_view_p1_contracts.cjs", body)
    assert out["nrTop"]["unborn"] is True and out["nrTop"]["summary"]["unborn"] is True and out["nrTop"]["summary"]["additions"] == 42 and out["nrTop"]["summary"]["deletions"] == 7 and out["nrTop"]["summary"]["short_sha"] == "abc1234"
    assert out["nrSum"]["unborn"] is False and out["nrSum"]["summary"]["additions"] == 120 and out["nrSum"]["summary"]["deletions"] == 18 and out["nrSum"]["summary"]["short_sha"] == "def5678"
    assert out["mockActiveFlags"] == [True, False, False] and out["unbornCardMeta"] == "unborn" and out["hasSingleBranch"] is True and out["dupSubs"] == ["devops/infra-a", "devops/infra-b"]
    assert out["hunkMetaCount"] == 0 and "--- comment" in out["hunkCodes"] and "+++ expr" in out["hunkCodes"]
    assert out["untrackedTabActive"] is True and out["pickedUntrackedScope"] == "untracked" and out["genOpenPersisted"] is True
    assert out["switchedRepoClean"] is True and out["staleSwitchBlocked"] is True and out["staleHomeBlocked"] is True
    assert out["mobHomeHidden"] is True and out["mobScopedHidden"] is True and out["deskVisible"] is True and out["authCards403"] is True
    for rel in ("web/v9/v9_demo_git.js", "scripts/showcase_git_fixtures.py"): assert all(x not in (REPO_ROOT / rel).read_text(encoding="utf-8") for x in ("10000000-", "Gemini 3", "Claude 4."))


def test_v540_vm_git_quadrant_fixes_wave2c(tmp_path: Path) -> None:
    """Verify Wave 2C Fixes 1-6 across GitGraph stubs, Inspector layout/pagination/defaults, sibling disclosure, and CSS."""
    body = r"""
const gHost = document.createElement("div"); gHost.clientWidth = 720;
V9.GitGraph.renderGraph(gHost, {
  branches: [{ name: "main", lane: 0 }, { name: "feat/stub", lane: 1 }], uncommitted_nodes: [],
  commits: [
    { sha: "m1000001", branch: "main", lane: 0, subject: "main tip", parents: ["m1000000"] },
    { sha: "f1000001", branch: "feat/stub", lane: 1, subject: "unmerged stub", parents: [] },
    { sha: "m1000000", branch: "main", lane: 0, subject: "base", parents: [] },
  ],
}, {});
const stubEdge = gHost.querySelectorAll(".v9-git-edge.is-continuity").map((e) => ({ d: e.getAttribute("d") || "", dash: e.getAttribute("stroke-dasharray") || "" }))
  .find((e) => /^M (\d+(?:\.\d+)?) (\d+(?:\.\d+)?) L \1 (\d+(?:\.\d+)?)$/.test(e.d));
const stubM = stubEdge ? /^M (\d+(?:\.\d+)?) (\d+(?:\.\d+)?) L (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)$/.exec(stubEdge.d) : null;
const model = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp");
const pane = document.createElement("div"), diffBand = document.createElement("div");
V9.GitInspector.renderInspector(pane, { model, selection: V9.GitData.resolveNodeSelection(model, "c30e71a8"), diffScope: "commit", diffContainer: diffBand });
const inspTitle = pane.querySelector(".v9-git-insp-title")?.textContent || "";
const badgeCount = pane.querySelectorAll(".v9-git-status-badge").length;
const effortBadges = pane.querySelectorAll(".v9-git-stats-card").flatMap((c) => c.querySelectorAll(".v9-git-status-badge")).length;
const metaInline = pane.querySelector(".v9-git-meta-inline")?.textContent || "";
const treeSibling = pane.children.some((c) => c.classList.contains("v9-git-tree-card")) && !pane.querySelector(".v9-git-stats-card")?.querySelector(".v9-git-tree-card");
const commitTabs = diffBand.querySelectorAll("[data-diff-scope]").map((b) => b.getAttribute("data-diff-scope"));
const tipModel = Object.assign({}, model, { status: {
  worktree_id: "wt_develop", staged: Array.from({ length: 28 }, (_, i) => ({ path: `src/f${i}.py`, status: "added", added: 1, deleted: 0 })),
  modified: [{ path: "src/mod.py", status: "modified", added: 1, deleted: 0 }], untracked: [], conflicted: [],
} });
V9.GitInspector.renderInspector(pane, { model: tipModel, selection: V9.GitData.resolveNodeSelection(tipModel, "wt_tip:wt_develop"), diffScope: "staged", diffContainer: diffBand });
const wrapNoPill = !diffBand.querySelector(".v9-git-wrap-btn").classList.contains("v9-git-filter-pill");
const tipTabs = diffBand.querySelectorAll("[data-diff-scope]").map((b) => b.getAttribute("data-diff-scope"));
const moreFilesText = pane.querySelector(".v9-git-files-more-btn")?.textContent || "";
pane.querySelector(".v9-git-files-more-btn").click();
const stagedAfterExpand = pane.querySelectorAll('[data-file-scope="staged"]').length;
const origRepos = V9.GitData.fetchRepos, origCockpit = V9.GitData.fetchProjectCockpit, origDiff = V9.GitData.fetchDiff;
let autoDiffArgs = null;
V9.GitData.fetchRepos = async () => ({ repos: [
  { project_id: "agy-nexus-mcp", repo_id: "agy-nexus-mcp", project_name: "AGY Nexus", summary: { available: true, active_branch: "develop", active_sessions_count: 1 } },
  { project_id: "quiet-ui-skills", repo_id: "quiet-ui-skills", project_name: "Quiet UI", summary: { available: true, active_branch: "main", active_sessions_count: 0 } },
  { project_id: "ws:sibling-repo", repo_id: "ws:sibling-repo", project_name: "Sibling Repo", summary: { available: true, active_branch: "main", active_sessions_count: 0 } },
] });
V9.GitData.fetchProjectCockpit = async () => Object.assign({}, model, {
  status: { worktree_id: "wt_develop", staged: [{ path: "web/v9/dist/app.min.js", status: "added" }, { path: "src/staged_src.py", status: "added" }], modified: [{ path: "src/mod_src.py", status: "modified" }], untracked: [], conflicted: [] },
});
V9.GitData.fetchDiff = async (args) => { autoDiffArgs = { scope: args.scope, path: args.path }; return { diff_text: "@@ -1,1 +1,1 @@\n+staged" }; };
V9.state.soloProject = ""; await V9.GitView.init(elems.v9GitHost);
const primaryCards = elems.v9GitHost.querySelector(".v9-git-stage").children.find((c) => c.classList.contains("v9-git-rollup-grid")).querySelectorAll(".v9-git-rollup-card").length;
const sibDisc = elems.v9GitHost.querySelector("details.v9-git-sibling-disclosure");
const sibOpen = sibDisc?.open, sibCards = sibDisc ? sibDisc.querySelectorAll(".v9-git-rollup-card").length : 0;
V9.state.soloProject = "agy-nexus-mcp"; await V9.GitView.init(elems.v9GitHost);
const autoStagedActive = elems.v9GitHost.querySelector('[data-diff-scope="staged"]')?.classList.contains("is-active") === true;
const autoDiffPath = elems.v9GitHost.querySelector(".v9-git-diff-path")?.textContent || "";
V9.GitData.fetchRepos = origRepos; V9.GitData.fetchProjectCockpit = origCockpit; V9.GitData.fetchDiff = origDiff; V9.GitView.reset();
console.log(JSON.stringify({
  stubDx: stubM ? Number(stubM[3]) - Number(stubM[1]) : -1, stubDy: stubM ? Number(stubM[4]) - Number(stubM[2]) : -1, stubDash: stubEdge?.dash || "",
  inspTitle, badgeCount, effortBadges, metaInline, treeSibling, commitTabs, wrapNoPill, tipTabs, moreFilesText, stagedAfterExpand,
  autoDiffArgs, autoStagedActive, autoDiffPath, primaryCards, sibOpen, sibCards,
}));
"""
    out = _run_git_vm(tmp_path, "v540_wave2c_fixes.cjs", body)
    assert out["stubDx"] == 0 and out["stubDy"] == 12 and out["stubDash"] == "4 3"
    assert "persist collaborator pin comments" in out["inspTitle"] and out["badgeCount"] == 1 and out["effortBadges"] == 0
    assert "\u00b7" in out["metaInline"] and out["treeSibling"] is True and out["commitTabs"] == []
    assert out["wrapNoPill"] is True and out["tipTabs"] == ["unstaged", "staged"]
    assert out["moreFilesText"] == "Show 18 more staged files" and out["stagedAfterExpand"] == 28
    assert out["autoDiffArgs"] == {"scope": "staged", "path": "src/staged_src.py"} and out["autoStagedActive"] is True and out["autoDiffPath"] == "src/staged_src.py"
    assert out["primaryCards"] == 2 and out["sibOpen"] is False and out["sibCards"] == 1
    git_css = (V9_DIR / "v9_git.css").read_text(encoding="utf-8")
    assert re.search(r"\.v9-git-inspector-pane\s*\{[^}]*border:\s*none[^}]*background:\s*transparent", git_css, re.S)
    assert re.search(r"\.v9-git-wrap-btn\s*\{[^}]*block-size:\s*28px", git_css, re.S) and re.search(r"\.v9-git-filter-ctrl\s*\{[^}]*block-size:\s*28px", git_css, re.S)
    assert re.search(r"\.v9-git-stats-grid\s*\{[^}]*repeat\(2,\s*minmax\(0,\s*1fr\)\)", git_css, re.S)
    assert re.search(r"@media\s*\(min-width:\s*1100px\)\s*\{(?:[^{}]|\{[^{}]*\})*\.v9-git-stats-grid\s*\{\s*grid-template-columns:\s*repeat\(3,\s*minmax\(0,\s*1fr\)\)", git_css, re.S)
    cockpit_css = (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8")
    assert re.search(r"#v9MobileBottomNav\.v9-bottom-nav\s+\.v9-bnav-badge\s*\{[^}]*inset-block-start:\s*1px;[^}]*calc\(50%\s*-\s*27px\)", cockpit_css, re.S)


def test_v540_wave2c_normalize_repo_is_registered_and_css_dock(tmp_path: Path) -> None:
    """Verify normalizeRepo preserves explicit is_registered=false and v9_git.css omits duplicate dock badge/tab rules."""
    body = r"""
const rawRepos = [
  { project_id: "agy-nexus-mcp", is_registered: false },
  { project_id: "agy-nexus-mcp" },
  { project_id: "ws:other" },
];
let norm;
if (typeof V9.GitData.normalizeRepo === "function") {
  norm = rawRepos.map((r) => V9.GitData.normalizeRepo(r));
} else {
  const origDemo = V9.state.demoMode, origApi = V9.apiFetch;
  V9.state.demoMode = false;
  V9.apiFetch = async () => ({ ok: true, repos: rawRepos });
  V9.GitData.clearCache();
  try { norm = (await V9.GitData.fetchRepos("", { force: true })).repos; }
  finally { V9.state.demoMode = origDemo; V9.apiFetch = origApi; V9.GitData.clearCache(); }
}
console.log(JSON.stringify({ flags: norm.map((r) => r.is_registered) }));
"""
    out = _run_git_vm(tmp_path, "v540_wave2c_is_registered.cjs", body)
    assert out["flags"] == [False, True, False]
    git_css = (V9_DIR / "v9_git.css").read_text(encoding="utf-8")
    assert not re.search(r"#v9MobileBottomNav[^{]*\.v9-bnav-(?:badge|tab)\b", git_css)
    assert ".v9-bnav-badge" not in git_css and ".v9-bnav-tab" not in git_css
    cockpit_css = (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8")
    assert "#v9MobileBottomNav.v9-bottom-nav .v9-bnav-tab" in cockpit_css
    assert "#v9MobileBottomNav.v9-bottom-nav .v9-bnav-badge" in cockpit_css


