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

GIT_ASSETS = (
    "v9/v9_git.css", "v9/v9_git_rail.css",
    "v9/v9_git_data.js", "v9/v9_git_graph.js", "v9/v9_git_inspector.js", "v9/v9_git_rail.js", "v9/v9_git_view.js",
)
MODULAR_BUDGET_FILES = (
    V9_DIR / "v9_git.css", V9_DIR / "v9_git_rail.css",
    V9_DIR / "v9_git_data.js", V9_DIR / "v9_git_graph.js", V9_DIR / "v9_git_inspector.js",
    V9_DIR / "v9_git_rail.js", V9_DIR / "v9_git_view.js", V9_DIR / "v9_pool_popover.js", V9_DIR / "v9_cockpit_nav.js",
    V9_DIR / "v9_app.js", V9_DIR / "v9_demo_git.js",
    SRC_DIR / "web_routes.py", SRC_DIR / "git_topology.py", SRC_DIR / "git_web_routes.py",
    SRC_DIR / "stats_series.py", SRC_DIR / "web_boot.py",
)
VM_SCRIPTS = (
    "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
    "v9_demo_git.js", "v9_demo_adapter.js", "v9_projects_modal.js", "v9_pool_popover.js", "v9_cockpit_nav.js",
    "v9_git_data.js", "v9_git_graph.js", "v9_git_inspector.js", "v9_git_rail.js", "v9_git_view.js",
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
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, inert: false, disabled: false, selected: false, clientWidth: 0, _text: "",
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
      if (k === "open") node.open = true; if (k === "hidden") node.hidden = true; if (k === "inert") node.inert = true; if (k === "disabled") node.disabled = true; if (k === "value") node.value = s;
    },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k === "open" ? Boolean(node.open || "open" in attrs) : (k === "hidden" ? Boolean(node.hidden || "hidden" in attrs) : (k === "inert" ? Boolean(node.inert || "inert" in attrs) : k in attrs)); },
    removeAttribute(k) { delete attrs[k]; if (k === "open") node.open = false; if (k === "hidden") node.hidden = false; if (k === "inert") node.inert = false; if (k === "disabled") node.disabled = false; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    replaceChildren(...a) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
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
  removeEventListener: (t, fn) => { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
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

    for css_name in ("v9_git.css", "v9_git_rail.css"):
        css_text = (V9_DIR / css_name).read_text(encoding="utf-8")
        assert "!important" not in css_text, f"!important found in {css_name}"
        assert not re.search(r"in\s+oklch", css_text, re.IGNORECASE), f"in oklch found in {css_name}"
        assert "@layer views" in css_text and "@layer utilities" in css_text, f"Missing @layer in {css_name}"
        assert "prefers-reduced-motion: reduce" in css_text, f"Missing reduced-motion in {css_name}"
        assert css_text.isascii() and not PICTOGRAPH_RE.search(css_text), f"Non-ASCII or pictograph in {css_name}"
        if css_name == "v9_git.css":
            assert re.search(r"@media\s*\(max-width:\s*679px\).*?grid-template-columns:\s*repeat\(6,\s*minmax\(0,\s*1fr\)\)", css_text, re.DOTALL)

        for decl in re.findall(r"font-size\s*:\s*([^;}{]+)", css_text):
            val = decl.strip()
            if m := re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)px", val):
                assert float(m.group(1)) >= 11.0, f"Font size below 11px floor in {css_name}: {val}"
            elif m := re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)rem", val):
                assert float(m.group(1)) >= 0.6875, f"Font size below 11px rem floor in {css_name}: {val}"
            elif m := re.fullmatch(r"clamp\(\s*([0-9]+(?:\.[0-9]+)?)rem\b[^)]*\)", val):
                assert float(m.group(1)) >= 0.6875, f"Font size below 11px rem floor in {css_name}: {val}"
            else:
                assert val.startswith("var(--ts-"), f"Unexpected font-size token in {css_name}: {val}"

    git_js = [V9_DIR / f"v9_git_{part}.js" for part in ("data", "graph", "inspector", "rail", "view")]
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
    """Verify #v9GitKpiGrid 4-col KPI band, inline header actions, side-by-side workarea, diffContainer support, Wrap Lines, file badges, generated disclosure, and XSS safety."""
    body = r"""
const model = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp");
const pane = document.createElement("div"), diffBand = document.createElement("div");
diffBand.className = "v9-git-diff-band"; document.body.append(pane, diffBand);
const selT1 = V9.GitData.resolveNodeSelection(model, "wt_tip:wt_develop");
const diffRes = await V9.GitData.fetchDiff({ repo: "agy-nexus-mcp", worktree: "wt_develop", scope: "unstaged", path: "src/git_lease_scrubber.py" });
let openedDocsSid = "", bracketPicked = [], loadedOffset = null, switchedScope = "", toggleFilesClicks = 0;
V9.GitInspector.renderInspector(pane, {
  model, selection: selT1, diff: diffRes, diffScope: "unstaged", selectedPath: "src/git_lease_scrubber.py", diffContainer: diffBand,
  onToggleFiles: () => { toggleFilesClicks += 1; },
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
const snapKpiGrid = (root) => {
  const grid = root.querySelector("section#v9GitKpiGrid.v9-git-kpi-grid");
  const tile = (k) => grid?.querySelector(`[data-tile="${k}"]`);
  const readTile = (k) => {
    const el = tile(k);
    return {
      label: el?.querySelector(".va-kpi-gauge-label")?.textContent || "",
      pill: el?.querySelector(".v9-kpi-head-pill")?.textContent || "",
      val: el?.querySelector(".va-kpi-gauge-val")?.textContent || "",
      sub: el?.querySelector(".v9-kpi-foot")?.textContent || "",
      state: el?.getAttribute("data-state") || "",
    };
  };
  return {
    hasGrid: Boolean(grid),
    hasLegacyRibbon: Boolean(root.querySelector("section.v9-git-telemetry-ribbon")),
    tileCount: grid ? grid.children.length : 0,
    effort: readTile("session_effort"),
    tokens: readTile("session_tokens"),
    activity: readTile("branch_activity"),
    volume: readTile("branch_volume"),
    kpiBadges: grid ? grid.querySelectorAll(".v9-git-status-badge").length : -1,
    paneBadges: root.querySelectorAll(".v9-git-status-badge").length,
    inlineCopyBtn: Boolean(root.querySelector(".v9-git-insp-top-row")?.querySelector(".v9-git-actions-row")?.querySelector("[data-git-copy-sid]")),
    inlineDocsBtn: Boolean(root.querySelector(".v9-git-insp-top-row")?.querySelector(".v9-git-actions-row")?.querySelector("[data-git-open-docs]")),
  };
};
const devKpi = snapKpiGrid(pane);
const waWithBand = pane.querySelector(".v9-git-workarea");
const treeHeadText = waWithBand?.querySelector(".v9-git-tree-card")?.querySelector(".v9-git-tree-head")?.textContent || "";
const hideBtnText = waWithBand?.querySelector(".v9-git-files-toggle")?.textContent || "";
waWithBand?.querySelector(".v9-git-files-toggle")?.click();
const stagedPillText = pane.querySelector('[data-file-scope="staged"]')?.querySelector(".v9-git-file-meta")?.querySelector(".v9-git-status-letter")?.textContent || "";
const allFilePills = pane.querySelectorAll(".v9-git-file-meta").flatMap((m) => m.querySelectorAll(".v9-git-status-letter").map((p) => p.textContent)).filter((t) => t.length === 1);
pane.querySelector("[data-git-copy-sid]").click();
await Promise.resolve();
pane.querySelector("[data-git-open-docs]").click();
diffBand.querySelector('[data-diff-scope="staged"]').click();
const treeGroups = pane.querySelectorAll("details.v9-git-tree-group").length;
document.dispatchEvent({ type: "keydown", key: "]", target: pane });
document.dispatchEvent({ type: "keydown", key: "[", target: pane });
document.dispatchEvent({ type: "keydown", key: "]", target: document.createElement("input") });

const sidePane = document.createElement("div"); document.body.appendChild(sidePane);
V9.GitInspector.renderInspector(sidePane, {
  model, selection: selT1, diff: diffRes, diffScope: "unstaged", selectedPath: "src/git_lease_scrubber.py",
  filesCollapsed: false, onToggleFiles: () => {},
});
const sideWaOpen = sidePane.querySelector(".v9-git-workarea");
const sideOpenHasBoth = Boolean(sideWaOpen?.querySelector(".v9-git-tree-card")) && Boolean(sideWaOpen?.querySelector(".v9-git-diff-reader")) && sideWaOpen?.getAttribute("data-files-collapsed") === "false";
const sideRestoreOpen = sidePane.querySelectorAll(".v9-git-files-restore").length;
V9.GitInspector.renderInspector(sidePane, {
  model, selection: selT1, diff: diffRes, diffScope: "unstaged", selectedPath: "src/git_lease_scrubber.py",
  filesCollapsed: true, onToggleFiles: () => {},
});
const sideWaCollapsed = sidePane.querySelector(".v9-git-workarea");
const sideCollapsedAttr = sideWaCollapsed?.getAttribute("data-files-collapsed");
const sideRestoreText = sidePane.querySelector(".v9-git-files-restore")?.textContent || "";

const selSingle = V9.GitData.resolveNodeSelection(model, "f20b84c1");
V9.GitInspector.renderInspector(pane, { model, selection: selSingle, diffScope: "commit", diffContainer: diffBand });
const singleKpi = snapKpiGrid(pane);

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
const readerKids = diffBand.querySelector(".v9-git-diff-reader")?.children || [];
const bodyIdx = readerKids.findIndex((c) => c.classList.contains("v9-git-diff-body"));
const footerIdx = readerKids.findIndex((c) => c.classList.contains("v9-git-diff-footer") && c.classList.contains("is-truncated"));
const footerEl = diffBand.querySelector(".v9-git-diff-footer.is-truncated");
const genDisc = pane.querySelector("details.v9-git-gen-disclosure");
const unattrKpi = snapKpiGrid(pane);
const unattrMetaInline = pane.querySelector(".v9-git-meta-inline")?.textContent || "";
const treeBody = pane.querySelector(".v9-git-tree-body");
const commitFlatFiles = treeBody ? treeBody.children.filter((c) => c.classList.contains("v9-git-tree-list")).flatMap((l) => l.children.filter((b) => b.classList.contains("v9-git-file-btn")).map((b) => b.getAttribute("data-file-path"))) : [];
console.log(JSON.stringify({
  clipWrites, openedDocsSid, switchedScope, treeGroups, toggleFilesClicks, bracketPicked, loadedOffset,
  diffInPane, diffInBand, hunkTexts, hunkGutters, singleFileMetaCount, wrapBefore, wrapAfterOn, wrapAfterOff,
  devKpi, treeHeadText, hideBtnText, sideOpenHasBoth, sideRestoreOpen, sideCollapsedAttr, sideRestoreText,
  singleKpi, unattrKpi, unattrMetaInline, stagedPillText, allFilePills, commitFlatFiles,
  commitGroupTitles: pane.querySelectorAll("details.v9-git-tree-group").map((d) => d.querySelector("summary")?.textContent || ""),
  commitDiffScopes: diffBand.querySelectorAll("[data-diff-scope]").map((b) => b.getAttribute("data-diff-scope")),
  genOpen: genDisc?.open, genText: genDisc?.textContent || "",
  banners: [...pane.querySelectorAll(".v9-git-notice-banner"), ...diffBand.querySelectorAll(".v9-git-notice-banner")].map((b) => b.textContent),
  footerText: footerEl?.textContent || "",
  footerHasLoadMore: Boolean(footerEl?.querySelector("[data-git-load-more]")),
  footerAfterBody: bodyIdx >= 0 && footerIdx > bodyIdx,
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
    dev_k = out["devKpi"]
    assert dev_k["hasGrid"] is True and dev_k["hasLegacyRibbon"] is False and dev_k["tileCount"] == 4
    assert dev_k["effort"]["label"] == "Session Effort" and dev_k["effort"]["val"] == "196 steps"
    assert re.fullmatch(r"Context \d+%", dev_k["effort"]["pill"])
    assert dev_k["tokens"]["label"] == "Session Tokens" and re.search(r"Gemini \d+% \u00b7 Partner \d+% \u00b7 API \d+%", dev_k["tokens"]["sub"])
    assert dev_k["activity"]["label"] == "Branch Activity" and dev_k["activity"]["pill"] == "develop"
    assert re.search(r"\d+ sess \u00b7 \d+ commits", dev_k["activity"]["val"])
    assert dev_k["volume"]["label"] == "Branch Volume" and re.search(r"\+[\d,]+ and -[\d,]+ total lines", dev_k["volume"]["sub"])
    assert dev_k["kpiBadges"] == 0 and dev_k["paneBadges"] == 1
    assert dev_k["inlineCopyBtn"] is True and dev_k["inlineDocsBtn"] is True
    assert "Changed Files (5)" in out["treeHeadText"] and out["hideBtnText"] == "Hide Files" and out["toggleFilesClicks"] == 1
    assert out["sideOpenHasBoth"] is True and out["sideRestoreOpen"] == 0
    assert out["sideCollapsedAttr"] == "true" and out["sideRestoreText"] == "Show Files (5)"
    single_k = out["singleKpi"]
    assert single_k["hasGrid"] is True and single_k["kpiBadges"] == 0
    assert [single_k[k]["label"] for k in ("effort", "tokens", "activity", "volume")] == ["Session Effort", "Session Tokens", "Branch Activity", "Branch Volume"]
    assert out["unattrKpi"]["effort"]["state"] == "idle" and out["unattrKpi"]["effort"]["pill"] == "Unlinked"
    assert out["unattrKpi"]["effort"]["val"] == "0 steps" and "unlinked commit" in out["unattrMetaInline"].lower()
    assert out["stagedPillText"] == "A" and "S" not in out["allFilePills"] and set(out["allFilePills"]) <= {"M", "A", "D", "R", "U", "C"}
    assert out["commitGroupTitles"] == [] and out["commitFlatFiles"] == ["CHANGELOG.md"] and out["commitDiffScopes"] == []
    assert out["genOpen"] is False and "demo_snapshot.js" in out["genText"] and "app.min.js" in out["genText"]
    assert out["clipWrites"] == ["e82b4d90-51a4-4c7e-b39f-8a62d1070160"] and out["openedDocsSid"] == "e82b4d90-51a4-4c7e-b39f-8a62d1070160"
    assert out["switchedScope"] == "staged" and out["treeGroups"] >= 3
    assert len(out["bracketPicked"]) == 2 and out["loadedOffset"] == 50
    assert out["footerAfterBody"] is True and out["footerHasLoadMore"] is True
    assert "Diff truncated (50 of 120 lines shown)" in out["footerText"]
    joined_banners = "\n".join([*out["banners"], out["footerText"]])
    for expected in ("Sensitive file content redacted: sensitive_filename", "Sensitive patterns scrubbed (2)", "Binary file", "Diff truncated (50 of 120 lines shown)"):
        assert expected in joined_banners
    assert out["scriptCount"] == 0 and out["imgCount"] == 0
    assert out["hasLiteralXssTitle"] is True and "<script>alert(1)</script>" in out["diffCodeText"]


def test_v540_vm_git_view_rollup_filters_mobile_lifecycle(tmp_path: Path) -> None:
    """Verify GitView Home Rollup, Option A scoped shell, drawer filters, workarea files toggle, 390px mobile trigger, and reset."""
    body = r"""
V9.CockpitNav.bindEvents({ onSelectProject: () => V9.GitView.init() });
V9.state.soloProject = "";
await V9.GitView.init(elems.v9GitHost);
const demoRepos = (await V9.GitData.fetchRepos("")).repos, rowEls = elems.v9GitHost.querySelectorAll(".v9-git-repo-row");
const rollupRows = rowEls.length;
const repoById = new Map(demoRepos.map((r) => [String(r.project_id || r.repo_id || ""), r]));
const hotFlags = rowEls.map((el) => el.classList.contains("is-active") || el.classList.contains("is-dirty"));
const sortedHotFirst = !hotFlags.some((v, i) => i > 0 && v && !hotFlags[i - 1]);
const noInspectBtns = elems.v9GitHost.querySelectorAll(".v9-git-inspect-btn").length === 0;
const noShortShaOnRows = rowEls.every((el) => { const r = repoById.get(el.getAttribute("data-git-inspect")); const sha = r?.summary?.short_sha; return !sha || !el.textContent.includes(sha); });
const zeroSignalOmitted = !/(?:\b0 sessions|\+0 \/ -0|\b1 worktrees?\b)/.test(elems.v9GitHost.textContent);
const activeClassAccurate = rowEls.every((el) => { const r = repoById.get(el.getAttribute("data-git-inspect")); return el.classList.contains("is-active") === (Number(r?.summary?.active_sessions_count || 0) > 0); });
const inlineRollupMetaOk = rowEls.every((el) => Boolean(el.querySelector(".v9-git-repo-left")) && Boolean(el.querySelector(".v9-git-repo-right")) && el.querySelectorAll(".v9-git-pill.is-clean").length === 0);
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
const shell = stage?.querySelector(".v9-git-scoped-shell");
const mainStage = shell?.querySelector("section.v9-git-main-stage");
const railHost = shell?.querySelector(".v9-git-rail-host");
const drawerHost = shell?.querySelector(".v9-git-drawer-host");
const mobTrigHost = shell?.querySelector(".v9-git-mobile-trigger-host");
const drawerEl = drawerHost?.querySelector("aside.v9-git-drawer");
const shellStructure = {
  hasShell: Boolean(shell), childCount: shell ? shell.children.length : 0,
  hasRailHost: Boolean(railHost), hasMobHost: Boolean(mobTrigHost),
  hasMainStage: Boolean(mainStage), hasDrawerHost: Boolean(drawerHost),
  hasInspectorWorkarea: Boolean(mainStage?.querySelector(".v9-git-workarea")?.querySelector(".v9-git-diff-reader")),
  hasScrim: Boolean(drawerHost?.querySelector(".v9-git-drawer-scrim")),
  hasDrawer: Boolean(drawerEl),
  drawerClosedInert: Boolean(drawerEl?.hasAttribute("inert")) && drawerEl?.getAttribute("data-open") === "false",
};
const railCountInit = railHost?.querySelector(".v9-git-rail-count")?.textContent || "";
const railHdrLbl = railHost?.querySelector(".v9-git-rail-header-lbl")?.textContent || "";
const totalRowsBefore = drawerHost.querySelectorAll(".v9-git-commit-row").length;
const statusSel = elems.v9GitHost.querySelector('select[aria-label="Status filter"]');
statusSel.value = "active"; statusSel.dispatchEvent(new ctx.Event("change"));
const rowsAfterActive = drawerHost.querySelectorAll(".v9-git-commit-row").length;
const railCountActive = railHost?.querySelector(".v9-git-rail-count")?.textContent || "";
const statusSel2 = elems.v9GitHost.querySelector('select[aria-label="Status filter"]');
statusSel2.value = "all"; statusSel2.dispatchEvent(new ctx.Event("change"));
const rowsAfterAll = drawerHost.querySelectorAll(".v9-git-commit-row").length;

elems.v9GitHost.querySelector(".v9-git-files-toggle").click();
const waAfterCollapse = elems.v9GitHost.querySelector(".v9-git-workarea").getAttribute("data-files-collapsed");
const restoreBtn = elems.v9GitHost.querySelector(".v9-git-files-restore");
const restoreText = restoreBtn?.textContent || "";
restoreBtn.click();
const waAfterRestore = elems.v9GitHost.querySelector(".v9-git-workarea").getAttribute("data-files-collapsed");

ctx.innerWidth = 1280;
const railHdrBtn = elems.v9GitHost.querySelector(".v9-git-rail-header-btn");
railHdrBtn.click();
const railOpenState = {
  open: elems.v9GitHost.querySelector("aside.v9-git-drawer").getAttribute("data-open"),
  inert: elems.v9GitHost.querySelector("aside.v9-git-drawer").hasAttribute("inert"),
  expanded: elems.v9GitHost.querySelector(".v9-git-rail-header-btn")?.getAttribute("aria-expanded"),
};
elems.v9GitHost.querySelector(".v9-git-rail-header-btn").click();
const railClosedState = {
  open: elems.v9GitHost.querySelector("aside.v9-git-drawer").getAttribute("data-open"),
  inert: elems.v9GitHost.querySelector("aside.v9-git-drawer").hasAttribute("inert"),
  expanded: elems.v9GitHost.querySelector(".v9-git-rail-header-btn")?.getAttribute("aria-expanded"),
};
const deskBtn = elems.v9GitHost.querySelector("[data-git-toggle-timeline]");
const timelineBtnText = deskBtn?.textContent || "";
deskBtn.click();
const deskDrawer = elems.v9GitHost.querySelector("aside.v9-git-drawer");
const deskOpenState = {
  open: deskDrawer.getAttribute("data-open"),
  inert: deskDrawer.hasAttribute("inert"),
  expanded: elems.v9GitHost.querySelector("[data-git-toggle-timeline]")?.getAttribute("aria-expanded"),
};
elems.v9GitHost.querySelector("[data-git-toggle-timeline]").click();
const deskClosedState = {
  open: elems.v9GitHost.querySelector("aside.v9-git-drawer").getAttribute("data-open"),
  inert: elems.v9GitHost.querySelector("aside.v9-git-drawer").hasAttribute("inert"),
  expanded: elems.v9GitHost.querySelector("[data-git-toggle-timeline]")?.getAttribute("aria-expanded"),
};

ctx.innerWidth = 390;
const mobBtn = elems.v9GitHost.querySelector("[data-git-toggle-timeline]");
mobBtn.click();
const curDrawer = elems.v9GitHost.querySelector("aside.v9-git-drawer");
const mobOpenState = {
  open: curDrawer.getAttribute("data-open"),
  inert: curDrawer.hasAttribute("inert"),
  expanded: elems.v9GitHost.querySelector("[data-git-toggle-timeline]")?.getAttribute("aria-expanded"),
};
const commitRow = curDrawer.querySelector('.v9-git-commit-row[data-node-id="c30e71a8"]');
commitRow.focus(); commitRow.click();
await new Promise((r) => setTimeout(r, 20));
const mobAfterSelect = {
  open: elems.v9GitHost.querySelector("aside.v9-git-drawer").getAttribute("data-open"),
  inert: elems.v9GitHost.querySelector("aside.v9-git-drawer").hasAttribute("inert"),
  inspTitle: elems.v9GitHost.querySelector(".v9-git-insp-title")?.textContent || "",
};
const laneChip = elems.v9GitHost.querySelector('.v9-git-lane-chip[data-lane="2"]');
laneChip.click();
const lanePressed = elems.v9GitHost.querySelector('.v9-git-lane-chip[data-lane="2"]').getAttribute("aria-pressed");
elems.v9GitHost.querySelector('.v9-git-lane-chip[data-lane="2"]').click();

const cockpitDemo = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp"), fitWrap = ctx.document.createElement("div");
fitWrap.clientWidth = 340; const fit340 = Number(V9.GitGraph.renderGraph(fitWrap, cockpitDemo, {}).svg.getAttribute("width"));
fitWrap.clientWidth = 780; const fit780 = Number(V9.GitGraph.renderGraph(fitWrap, cockpitDemo, {}).svg.getAttribute("width"));
const unkOut = V9.GitGraph.renderGraph(fitWrap, { branches: [{ name: "main", lane: 0 }], uncommitted_nodes: [{ node_id: "wt_tip:w", branch: "main", lane: 0, author: { name: "Local Worktree", initials: "" } }], commits: [{ sha: "c1", branch: "main", lane: 0, author: { name: "Unknown", initials: "" }, attribution: { author: { name: "Ada", initials: "AD" } } }] }, {});
V9.GitView.onThemeChange();
const childrenBeforeReset = elems.v9GitHost.children.length;
V9.GitView.reset();
console.log(JSON.stringify({
  rollupRows, sortedHotFirst, noInspectBtns, noShortShaOnRows, zeroSignalOmitted, activeClassAccurate, inlineRollupMetaOk, demoHomeGitBadge, demoDirtySum, synthGitBadge,
  scopedProject, shellStructure, railCountInit, railHdrLbl, railCountActive, railOpenState, railClosedState, totalRowsBefore, rowsAfterActive, rowsAfterAll,
  waAfterCollapse, restoreText, waAfterRestore, timelineBtnText, deskOpenState, deskClosedState, mobOpenState, mobAfterSelect, lanePressed, fit340, fit780, unkText: unkOut.svg.textContent || "",
  childrenBeforeReset, childrenAfterReset: elems.v9GitHost.children.length,
}));
"""
    out = _run_git_vm(tmp_path, "v540_view_lifecycle.cjs", body)
    assert out["rollupRows"] == 10 and out["sortedHotFirst"] is True and out["noInspectBtns"] is True and out["noShortShaOnRows"] is True
    assert out["zeroSignalOmitted"] is True and out["activeClassAccurate"] is True and out["inlineRollupMetaOk"] is True
    assert out["synthGitBadge"] == 2 and 1 <= out["demoHomeGitBadge"] < out["demoDirtySum"]
    assert out["scopedProject"] == "agy-nexus-mcp"
    sh = out["shellStructure"]
    assert sh["hasShell"] and sh["childCount"] == 3 and sh["hasMainStage"] and sh["hasDrawerHost"]
    assert sh["hasRailHost"] is True and sh["hasMobHost"] is False and sh["hasInspectorWorkarea"]
    assert sh["hasScrim"] and sh["hasDrawer"] and sh["drawerClosedInert"] is True
    assert out["railHdrLbl"] == "Timeline" and re.fullmatch(r"\d+", out["railCountInit"])
    assert re.fullmatch(rf"{out['rowsAfterActive']}/\d+", out["railCountActive"])
    assert out["railOpenState"] == {"open": "true", "inert": False, "expanded": "true"}
    assert out["railClosedState"] == {"open": "false", "inert": True, "expanded": "false"}
    assert 0 < out["rowsAfterActive"] < out["totalRowsBefore"] and out["rowsAfterAll"] == out["totalRowsBefore"]
    assert out["waAfterCollapse"] == "true" and out["restoreText"].startswith("Show Files (") and out["waAfterRestore"] == "false"
    assert re.fullmatch(r"Timeline \(\d+\)", out["timelineBtnText"])
    assert out["deskOpenState"] == {"open": "true", "inert": False, "expanded": "true"}
    assert out["deskClosedState"] == {"open": "false", "inert": True, "expanded": "false"}
    assert out["mobOpenState"] == {"open": "true", "inert": False, "expanded": "true"}
    assert out["mobAfterSelect"]["open"] == "false" and out["mobAfterSelect"]["inert"] is True
    assert "persist collaborator pin comments" in out["mobAfterSelect"]["inspTitle"]
    assert out["lanePressed"] == "true"
    assert out["fit340"] <= 340 and out["fit780"] <= 780 and "UN" not in out["unkText"] and "LW" not in out["unkText"] and "AD" in out["unkText"]
    assert out["childrenBeforeReset"] > 0 and out["childrenAfterReset"] == 0


def test_v540_vm_git_rail_hover_tap_pin_legend_buckets(tmp_path: Path) -> None:
    """Verify 140ms hover-intent, tap open, >=1440px Pin, Escape/scrim/select close, compact legend, time buckets, and destroy()."""
    body = r"""
ctx.innerWidth = 1440;
const now = Date.now();
const longSubj = "feat(git-rail): verify full untruncated multi-line commit subjects remain intact inside the slide-out drawer without ellipsis clamping";
const syntheticModel = {
  repo_id: "rail-test", default_branch: "main", head_branch: "main",
  branches: [
    { name: "main", lane: 0, is_base: true },
    { name: "develop", lane: 1, worktree_id: "wt_dev" },
    { name: "feat/ui-rail", lane: 2 },
    { name: "origin/dependabot/npm_and_yarn/lodash-4.17.21", lane: 0, is_remote: true },
    { name: "origin/dependabot/pip/urllib3-2.2.0", lane: 0, is_remote: true },
    { name: "origin/feat/remote-extra", lane: 3, is_remote: true },
  ],
  worktrees: [{ worktree_id: "wt_dev", branch: "develop", dirty_count: 1, is_main: false }],
  uncommitted_nodes: [{ node_id: "wt_tip:wt_dev", worktree_id: "wt_dev", branch: "develop", lane: 1, is_working_tip: true, dirty_files_total: 1, subject: "wip(develop): active working tree", authored_at: new Date(now - 300000).toISOString() }],
  commits: [
    { sha: "c_today_01", branch: "main", lane: 0, subject: longSubj, authored_at: new Date(now - 1800000).toISOString(), parents: ["c_yest_01"] },
    { sha: "c_yest_01", branch: "main", lane: 0, subject: "Yesterday commit", authored_at: new Date(now - 24 * 3600000).toISOString(), parents: ["c_week_01"] },
    { sha: "c_week_01", branch: "main", lane: 0, subject: "Last week commit", authored_at: new Date(now - 3 * 86400000).toISOString(), parents: ["c_mon_01"] },
    { sha: "c_mon_01", branch: "main", lane: 0, subject: "Last month commit", authored_at: new Date(now - 15 * 86400000).toISOString(), parents: ["c_old_01"] },
    { sha: "c_old_01", branch: "main", lane: 0, subject: "Older commit", authored_at: new Date(now - 45 * 86400000).toISOString(), parents: [] },
  ],
};
const part = V9.GitRail.partitionBranchesForLegend(syntheticModel, {});
const railHost = document.createElement("div"), drawerHost = document.createElement("div"), mobHost = document.createElement("div");
document.body.append(railHost, drawerHost, mobHost);
let selectedLog = [], toggleLog = [];
V9.GitRail.renderRailAndDrawer({ railHost, drawerHost, mobileTriggerHost: mobHost }, {
  model: syntheticModel, selectedId: "wt_tip:wt_dev",
  onSelectNode: (_raw, row) => selectedLog.push(row.id),
  onToggleOpen: (open, src) => toggleLog.push([open, src]),
});
const panel = railHost.querySelector(".v9-git-rail-panel"), hdrBtn = railHost.querySelector(".v9-git-rail-header-btn");
const drawer = drawerHost.querySelector("aside.v9-git-drawer"), scrim = drawerHost.querySelector(".v9-git-drawer-scrim");
const initialClosed = drawer.getAttribute("data-open") === "false" && drawer.hasAttribute("inert");

panel.dispatchEvent({ type: "pointerenter", pointerType: "mouse", bubbles: false });
const openAt0ms = drawer.getAttribute("data-open");
await new Promise((r) => setTimeout(r, 170));
const openAt170ms = drawer.getAttribute("data-open"), inertAt170ms = drawer.hasAttribute("inert");
panel.dispatchEvent({ type: "pointerleave", pointerType: "mouse", bubbles: false });
await new Promise((r) => setTimeout(r, 250));
const openAfterLeave = drawer.getAttribute("data-open"), inertAfterLeave = drawer.hasAttribute("inert");

hdrBtn.click();
const openAfterTap = drawer.getAttribute("data-open");
scrim.click();
const openAfterScrim = drawer.getAttribute("data-open");

hdrBtn.click();
document.dispatchEvent({ type: "keydown", key: "Escape" });
const openAfterEsc = drawer.getAttribute("data-open");

hdrBtn.click();
drawer.querySelector('.v9-git-commit-row[data-node-id="c_today_01"]').click();
const openAfterUnpinnedSelect = drawer.getAttribute("data-open");

const pinBtn = drawer.querySelector(".v9-git-drawer-pin");
pinBtn.click();
const pinnedState = { open: drawer.getAttribute("data-open"), pinned: drawer.getAttribute("data-pinned"), label: pinBtn.textContent };
drawer.querySelector('.v9-git-commit-row[data-node-id="c_yest_01"]').click();
const openAfterPinnedSelect = drawer.getAttribute("data-open");
document.dispatchEvent({ type: "keydown", key: "Escape" });
const openAfterPinnedEsc = drawer.getAttribute("data-open");
pinBtn.click();
document.dispatchEvent({ type: "keydown", key: "Escape" });
const openAfterUnpinEsc = drawer.getAttribute("data-open");

const bucketLabels = drawer.querySelectorAll(".v9-git-time-label").map((n) => n.textContent);
const subjTexts = drawer.querySelectorAll(".v9-git-commit-subj").map((n) => n.textContent);
const rowPills = drawer.querySelectorAll(".v9-git-commit-row").reduce((acc, r) => acc + r.querySelectorAll(".v9-git-pill").length, 0);
const dirtyRowText = drawer.querySelector('.v9-git-commit-row[data-node-id="wt_tip:wt_dev"]')?.querySelector(".v9-git-commit-dirty")?.textContent || "";
const cleanCommitDirty = drawer.querySelector('.v9-git-commit-row[data-node-id="c_today_01"]')?.querySelector(".v9-git-commit-dirty");
const moreLegBtn = drawer.querySelector(".v9-git-legend-more");
const moreBefore = { text: moreLegBtn?.textContent || "", collapsedChips: drawer.querySelectorAll(".v9-git-lane-chip.is-collapsed-item").length };
moreLegBtn.click();
const moreBtnAfter = drawer.querySelector(".v9-git-legend-more");
const moreAfter = { text: moreBtnAfter?.textContent || "", expanded: moreBtnAfter?.getAttribute("aria-expanded"), collapsedChips: drawer.querySelectorAll(".v9-git-lane-chip.is-collapsed-item").length };

hdrBtn.click();
const toggleCountBeforeDestroy = toggleLog.length;
V9.GitRail.destroy();
document.dispatchEvent({ type: "keydown", key: "Escape" });
const toggleCountAfterDestroy = toggleLog.length;
console.log(JSON.stringify({
  partPrimary: part.primary.map((b) => b.name), partCollapsed: part.collapsed.map((b) => b.name),
  initialClosed, openAt0ms, openAt170ms, inertAt170ms, openAfterLeave, inertAfterLeave,
  openAfterTap, openAfterScrim, openAfterEsc, openAfterUnpinnedSelect,
  pinnedState, openAfterPinnedSelect, openAfterPinnedEsc, openAfterUnpinEsc,
  bucketLabels, hasFullLongSubj: subjTexts.includes(longSubj), rowPills, dirtyRowText, hasCleanCommitDirty: Boolean(cleanCommitDirty), moreBefore, moreAfter,
  selectedLog, destroyIgnoredEsc: toggleCountBeforeDestroy === toggleCountAfterDestroy,
}));
"""
    out = _run_git_vm(tmp_path, "v540_git_rail.cjs", body)
    assert set(out["partPrimary"]) == {"main", "develop", "feat/ui-rail"}
    assert "origin/dependabot/npm_and_yarn/lodash-4.17.21" in out["partCollapsed"]
    assert "origin/dependabot/pip/urllib3-2.2.0" in out["partCollapsed"]
    assert out["initialClosed"] is True and out["openAt0ms"] == "false"
    assert out["openAt170ms"] == "true" and out["inertAt170ms"] is False
    assert out["openAfterLeave"] == "false" and out["inertAfterLeave"] is True
    assert out["openAfterTap"] == "true" and out["openAfterScrim"] == "false"
    assert out["openAfterEsc"] == "false" and out["openAfterUnpinnedSelect"] == "false"
    assert out["pinnedState"] == {"open": "true", "pinned": "true", "label": "Pinned"}
    assert out["openAfterPinnedSelect"] == "true" and out["openAfterPinnedEsc"] == "true" and out["openAfterUnpinEsc"] == "false"
    assert out["bucketLabels"] == ["Today", "Yesterday", "Last Week", "Last Month", "Older"]
    assert out["hasFullLongSubj"] is True
    assert out["rowPills"] == 0 and out["dirtyRowText"] == "1 uncommitted" and out["hasCleanCommitDirty"] is False
    assert out["moreBefore"] == {"text": "+3", "collapsedChips": 0}
    assert out["moreAfter"] == {"text": "Less", "expanded": "true", "collapsedChips": 3}
    assert out["selectedLog"] == ["c_today_01", "c_yest_01"] and out["destroyIgnoredEsc"] is True


def test_v540_vm_boot_badge_parity_and_demo_rollup(tmp_path: Path) -> None:
    """Verify bootDoc git_rollup sets Home Analytics badge, liveGitBadgesByPid preserves Home badge across scope switches, and DemoGit active_repo_count matches primary repos."""
    body = r"""
V9.state.bundle = null; V9.state.wsTree = null; V9.state.notesData = null; V9.state.soloProject = "";
V9.state.bootDoc = { git_rollup: { available: true, active_repo_count: 13, dirty_repo_count: 13 } };
const bootSync = V9.CockpitNav.syncChrome({ view: "analytics" });
const badgeFromBoot = { count: bootSync.counts.git, tab: elems.v9BadgeGit.textContent, bnav: elems.v9BnavBadgeGit.textContent };

V9.CockpitNav.updateGitBadgeCount(13, "");
V9.state.soloProject = "agy-nexus-mcp";
V9.CockpitNav.updateGitBadgeCount(2, "agy-nexus-mcp");
const scopedBadge = elems.v9BadgeGit.textContent;
V9.state.bootDoc = null;
V9.state.soloProject = "";
const backHomeSync = V9.CockpitNav.syncChrome({ view: "analytics" });
const homePreserved = { count: backHomeSync.counts.git, tab: elems.v9BadgeGit.textContent, bnav: elems.v9BnavBadgeGit.textContent };

const demoRepos = V9.DemoGit.getDemoGitRepos().repos;
const expectedHot = V9.CockpitNav.countHotPrimaryRepos(demoRepos);
const decorated = V9.DemoGit.decorateHierarchyWithGit({}, {});
console.log(JSON.stringify({
  badgeFromBoot, scopedBadge, homePreserved, expectedHot,
  decoratedActiveRepos: decorated.git_rollup?.active_repo_count ?? -1,
}));
"""
    out = _run_git_vm(tmp_path, "v540_boot_badge_parity.cjs", body)
    assert out["badgeFromBoot"] == {"count": 13, "tab": "13", "bnav": "13"}
    assert out["scopedBadge"] == "2"
    assert out["homePreserved"] == {"count": 13, "tab": "13", "bnav": "13"}
    assert out["expectedHot"] > 0 and out["decoratedActiveRepos"] == out["expectedHot"]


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
const mockCards = elems.v9GitHost.querySelectorAll(".v9-git-repo-row"), mockActiveFlags = mockCards.map((c) => c.classList.contains("is-active"));
const unbornCardMeta = mockCards[1]?.querySelector(".v9-git-unborn")?.textContent || "", dupSubs = elems.v9GitHost.querySelectorAll(".v9-git-repo-sub").map((n) => n.textContent);
const hasHomeCounts = elems.v9GitHost.textContent.includes("3 repositories") && elems.v9GitHost.textContent.includes("2 worktrees") && !elems.v9GitHost.textContent.includes("1 branches");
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
const staleHomeBlocked = !elems.v9GitHost.textContent.includes("STALE_HOME_SENTINEL") && elems.v9GitHost.querySelectorAll(".v9-git-repo-row").length === 10;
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
  nrTop, nrSum, mockActiveFlags, unbornCardMeta, dupSubs, hasHomeCounts, hunkMetaCount, hunkCodes, untrackedTabActive, pickedUntrackedScope,
  genOpenPersisted, switchedRepoClean, staleSwitchBlocked, staleHomeBlocked, mobHomeHidden, mobScopedHidden, deskVisible, authCards403,
}));
"""
    out = _run_git_vm(tmp_path, "v540_view_p1_contracts.cjs", body)
    assert out["nrTop"]["unborn"] is True and out["nrTop"]["summary"]["unborn"] is True and out["nrTop"]["summary"]["additions"] == 42 and out["nrTop"]["summary"]["deletions"] == 7 and out["nrTop"]["summary"]["short_sha"] == "abc1234"
    assert out["nrSum"]["unborn"] is False and out["nrSum"]["summary"]["additions"] == 120 and out["nrSum"]["summary"]["deletions"] == 18 and out["nrSum"]["summary"]["short_sha"] == "def5678"
    assert out["mockActiveFlags"] == [True, False, False] and out["unbornCardMeta"] == "No commits yet" and out["hasHomeCounts"] is True and out["dupSubs"] == ["devops/infra-a", "devops/infra-b"]
    assert out["hunkMetaCount"] == 0 and "--- comment" in out["hunkCodes"] and "+++ expr" in out["hunkCodes"]
    assert out["untrackedTabActive"] is True and out["pickedUntrackedScope"] == "untracked" and out["genOpenPersisted"] is True
    assert out["switchedRepoClean"] is True and out["staleSwitchBlocked"] is True and out["staleHomeBlocked"] is True
    assert out["mobHomeHidden"] is True and out["mobScopedHidden"] is True and out["deskVisible"] is True and out["authCards403"] is True
    for rel in ("web/v9/v9_demo_git.js", "scripts/showcase_git_fixtures.py"): assert all(x not in (REPO_ROOT / rel).read_text(encoding="utf-8") for x in ("10000000-", "Gemini 3", "Claude 4."))


def test_v540_vm_git_quadrant_fixes_wave2c(tmp_path: Path) -> None:
    """Verify Wave 2C Fixes 1-6 + Option A CSS breakpoints across GitGraph stubs, Inspector layout/pagination/defaults, sibling disclosure, and rail CSS."""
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
const effortBadges = pane.querySelector("#v9GitKpiGrid")?.querySelectorAll(".v9-git-status-badge").length || 0;
const metaInline = pane.querySelector(".v9-git-meta-inline")?.textContent || "";
const treeSibling = Boolean(pane.querySelector(".v9-git-workarea")?.children.some((c) => c.classList.contains("v9-git-tree-card")))
  && !pane.querySelector("#v9GitKpiGrid")?.querySelector(".v9-git-tree-card");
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
V9.GitInspector.renderInspector(pane, {
  model, selection: V9.GitData.resolveNodeSelection(model, "c30e71a8"), diffScope: "commit",
  commitFiles: Array.from({ length: 18 }, (_, i) => ({ path: `src/cf${i}.py`, status: "modified", added: 2, deleted: 1 })),
  diffContainer: diffBand,
});
const moreCommitFilesText = pane.querySelector(".v9-git-files-more-btn")?.textContent || "";
const origRepos = V9.GitData.fetchRepos, origCockpit = V9.GitData.fetchProjectCockpit, origDiff = V9.GitData.fetchDiff;
let autoDiffArgs = null, commitAutoArgs = null;
V9.GitData.fetchRepos = async () => ({ repos: [
  { project_id: "agy-nexus-mcp", repo_id: "agy-nexus-mcp", project_name: "AGY Nexus", summary: { available: true, active_branch: "develop", active_sessions_count: 1 } },
  { project_id: "quiet-ui-skills", repo_id: "quiet-ui-skills", project_name: "Quiet UI", summary: { available: true, active_branch: "main", active_sessions_count: 0 } },
  { project_id: "ws:sibling-repo", repo_id: "ws:sibling-repo", project_name: "Sibling Repo", summary: { available: true, active_branch: "main", active_sessions_count: 0 } },
] });
V9.GitData.fetchProjectCockpit = async () => Object.assign({}, model, {
  status: { worktree_id: "wt_develop", staged: [{ path: "web/v9/dist/app.min.js", status: "added" }, { path: "src/staged_src.py", status: "added" }], modified: [{ path: "src/mod_src.py", status: "modified" }], untracked: [], conflicted: [] },
});
V9.GitData.fetchDiff = async (args) => {
  if (args.scope === "commit") {
    commitAutoArgs = { scope: args.scope, commit: args.commit, path: args.path };
    return {
      diff_text: "@@ -1,1 +1,1 @@\n+dist",
      files: [
        { path: "web/v9/dist/app.min.js", status: "modified", added: 1, deleted: 0, diff_text: "@@ -1,1 +1,1 @@\n+dist" },
        { path: "src/authored_commit.py", status: "modified", added: 4, deleted: 1, diff_text: "@@ -1,1 +1,1 @@\n+authored" },
      ],
    };
  }
  autoDiffArgs = { scope: args.scope, path: args.path };
  return { diff_text: "@@ -1,1 +1,1 @@\n+staged" };
};
V9.state.soloProject = ""; await V9.GitView.init(elems.v9GitHost);
const primaryCards = elems.v9GitHost.querySelector(".v9-git-stage").children.find((c) => c.classList.contains("v9-git-repo-list")).querySelectorAll(".v9-git-repo-row").length;
const sibDisc = elems.v9GitHost.querySelector("details.v9-git-sibling-disclosure");
const sibOpen = sibDisc?.open, sibCards = sibDisc ? sibDisc.querySelectorAll(".v9-git-repo-row").length : 0;
V9.state.soloProject = "agy-nexus-mcp"; await V9.GitView.init(elems.v9GitHost);
const autoStagedActive = elems.v9GitHost.querySelector('[data-diff-scope="staged"]')?.classList.contains("is-active") === true;
const autoDiffPath = elems.v9GitHost.querySelector(".v9-git-diff-path")?.textContent || "";

elems.v9GitHost.querySelector('.v9-git-commit-row[data-node-id="c30e71a8"]').click();
await new Promise((r) => setTimeout(r, 20));
const commitAutoDiffPath = elems.v9GitHost.querySelector(".v9-git-diff-path")?.textContent || "";
const commitAutoActiveFile = elems.v9GitHost.querySelector(".v9-git-file-btn.is-active")?.getAttribute("data-file-path") || "";

const shellEl = elems.v9GitHost.querySelector(".v9-git-scoped-shell");
const waEl = shellEl?.querySelector(".v9-git-workarea");
if (waEl && typeof waEl.style.removeProperty !== "function") waEl.style.removeProperty = (k) => { delete waEl.style[k]; };
elems.v9Row2Bar.getBoundingClientRect = () => ({ top: 44, bottom: 97, height: 53, left: 0, right: 1280, width: 1280 });
if (shellEl) shellEl.getBoundingClientRect = () => ({ top: 97, bottom: 890, height: 793, left: 20, right: 1240, width: 1220 });
if (waEl) waEl.getBoundingClientRect = () => ({ top: 245, bottom: 890, height: 645, left: 20, right: 1164, width: 1144 });
ctx.innerWidth = 1280; ctx.innerHeight = 900; ctx.scrollY = 0;
V9.GitRail.syncLayoutGeometry();
const geomDesk = {
  stickyTop: shellEl?.style.getPropertyValue("--v9-git-sticky-top") || "",
  drawerRight: shellEl?.style.getPropertyValue("--v9-git-drawer-right") || "",
  workareaH: waEl?.style.getPropertyValue("--v9-git-workarea-h") || "",
};
ctx.innerHeight = 400;
V9.GitRail.syncLayoutGeometry();
const geomMinWorkareaH = waEl?.style.getPropertyValue("--v9-git-workarea-h") || "";
ctx.innerWidth = 390; ctx.innerHeight = 900;
V9.GitRail.syncLayoutGeometry();
const geomMobWorkareaH = waEl?.style.getPropertyValue("--v9-git-workarea-h") || "";
ctx.innerWidth = 1440; delete elems.v9Row2Bar.getBoundingClientRect;

V9.GitData.fetchRepos = origRepos; V9.GitData.fetchProjectCockpit = origCockpit; V9.GitData.fetchDiff = origDiff; V9.GitView.reset();
console.log(JSON.stringify({
  stubDx: stubM ? Number(stubM[3]) - Number(stubM[1]) : -1, stubDy: stubM ? Number(stubM[4]) - Number(stubM[2]) : -1, stubDash: stubEdge?.dash || "",
  inspTitle, badgeCount, effortBadges, metaInline, treeSibling, commitTabs, wrapNoPill, tipTabs, moreFilesText, stagedAfterExpand, moreCommitFilesText,
  autoDiffArgs, autoStagedActive, autoDiffPath, commitAutoArgs, commitAutoDiffPath, commitAutoActiveFile, primaryCards, sibOpen, sibCards,
  geomDesk, geomMinWorkareaH, geomMobWorkareaH,
}));
"""
    out = _run_git_vm(tmp_path, "v540_wave2c_fixes.cjs", body)
    assert out["stubDx"] == 0 and out["stubDy"] == 12 and out["stubDash"] == "4 3"
    assert "persist collaborator pin comments" in out["inspTitle"] and out["badgeCount"] == 1 and out["effortBadges"] == 0
    assert "\u00b7" in out["metaInline"] and out["treeSibling"] is True and out["commitTabs"] == []
    assert out["wrapNoPill"] is True and out["tipTabs"] == ["unstaged", "staged"]
    assert out["moreFilesText"] == "Show 18 more staged files" and out["stagedAfterExpand"] == 28
    assert out["moreCommitFilesText"] == "Show 8 more commit files" and "files files" not in out["moreCommitFilesText"]
    assert out["autoDiffArgs"] == {"scope": "staged", "path": "src/staged_src.py"} and out["autoStagedActive"] is True and out["autoDiffPath"] == "src/staged_src.py"
    assert out["commitAutoArgs"] == {"scope": "commit", "commit": "c30e71a8", "path": ""}
    assert out["commitAutoDiffPath"] == "src/authored_commit.py" and out["commitAutoActiveFile"] == "src/authored_commit.py"
    assert out["primaryCards"] == 2 and out["sibOpen"] is False and out["sibCards"] == 1
    assert out["geomDesk"] == {"stickyTop": "97px", "drawerRight": "40px", "workareaH": "654px"}
    assert out["geomMinWorkareaH"] == "320px" and out["geomMobWorkareaH"] == ""
    git_css = (V9_DIR / "v9_git.css").read_text(encoding="utf-8")
    rail_css = (V9_DIR / "v9_git_rail.css").read_text(encoding="utf-8")
    assert re.search(r"\.v9-git-inspector-pane\s*\{[^}]*border:\s*none[^}]*background:\s*transparent", git_css, re.S)
    assert re.search(r"\.v9-git-wrap-btn\s*\{[^}]*block-size:\s*28px", git_css, re.S) and re.search(r"\.v9-git-filter-ctrl\s*\{[^}]*block-size:\s*28px", git_css, re.S)
    assert ".v9-git-repo-list" in git_css and "button.v9-git-repo-row" in git_css
    assert re.search(r"#v9GitKpiGrid\.v9-git-kpi-grid\s*\{[^}]*repeat\(4,\s*minmax\(0,\s*1fr\)\)", rail_css, re.S)
    assert re.search(r"@media\s*\(max-width:\s*759px\)\s*\{(?:[^{}]|\{[^{}]*\})*#v9GitKpiGrid\.v9-git-kpi-grid[^{]*\{\s*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)", rail_css, re.S)
    for css_txt in (git_css, rail_css):
        assert not re.search(r"#v9MobileBottomNav[^{]*\.v9-bnav-(?:badge|tab)\b", css_txt)
        assert ".v9-bnav-badge" not in css_txt and ".v9-bnav-tab" not in css_txt
    assert re.search(r"@media\s*\(min-width:\s*768px\)\s*\{(?:[^{}]|\{[^{}]*\})*\.v9-git-workarea\s*\{[^}]*minmax\(240px,\s*260px\)[^}]*var\(--v9-git-workarea-h,\s*calc\(100dvh\s*-\s*245px\)\)", rail_css, re.S)
    m_860 = re.search(r"@media\s*\(min-width:\s*860px\)\s*\{((?:[^{}]|\{[^{}]*\})*)\}", rail_css, re.S)
    assert m_860 is not None
    blk_860 = m_860.group(1)
    assert re.search(r"\.v9-git-scoped-shell\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)\s*72px;", blk_860, re.S)
    assert re.search(r"\.v9-git-insp-head\s+\[data-git-toggle-timeline\],\s*\.v9-git-insp-head\s+\.v9-git-timeline-btn\s*\{\s*display:\s*none;\s*\}", blk_860, re.S)
    assert re.search(r"\.v9-git-drawer-scrim\s*\{\s*display:\s*none;\s*\}", blk_860, re.S)
    assert re.search(r"\.v9-git-rail-panel\s*\{[^}]*inset-block-start:\s*var\(--v9-git-sticky-top,\s*97px\);", blk_860, re.S)
    assert re.search(r"\.v9-git-drawer\s*\{[^}]*inset-block-start:\s*var\(--v9-git-sticky-top,\s*97px\);[^}]*min\(440px,\s*calc\(100vw\s*-\s*24px\)\)[^}]*z-index:\s*35;", blk_860, re.S)
    m_1025 = re.search(r"@media\s*\(min-width:\s*1025px\)\s*\{((?:[^{}]|\{[^{}]*\})*)\}", rail_css, re.S)
    assert m_1025 is not None
    blk_1025 = m_1025.group(1)
    assert re.search(r"\.v9-git-scoped-shell\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)\s*76px;", blk_1025, re.S)
    assert re.search(r"\.v9-git-drawer\s*\{[^}]*inline-size:\s*480px;\s*width:\s*480px;", blk_1025, re.S)
    assert re.search(r"@media\s*\(min-width:\s*1440px\)\s*\{.*?\.v9-git-drawer-pin", rail_css, re.S)
    assert re.search(r"\.v9-git-insp-head\s+\.v9-git-pill\.is-wave\s*\{[^}]*overflow-wrap:\s*anywhere", rail_css, re.S)
    cockpit_css = (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8")
    assert re.search(r"#v9MobileBottomNav\.v9-bottom-nav\s+\.v9-bnav-badge\s*\{[^}]*inset-block-start:\s*2px;[^}]*inset-inline-start:\s*calc\(50%\s*\+\s*8px\);[^}]*inset-inline-end:\s*auto;", cockpit_css, re.S)


def test_v540_wave2c_normalize_repo_is_registered_and_css_dock(tmp_path: Path) -> None:
    """Verify normalizeRepo preserves explicit is_registered=false and Git CSS files omit duplicate dock badge/tab rules."""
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
    for css_name in ("v9_git.css", "v9_git_rail.css"):
        css_txt = (V9_DIR / css_name).read_text(encoding="utf-8")
        assert not re.search(r"#v9MobileBottomNav[^{]*\.v9-bnav-(?:badge|tab)\b", css_txt)
        assert ".v9-bnav-badge" not in css_txt and ".v9-bnav-tab" not in css_txt
    cockpit_css = (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8")
    assert "#v9MobileBottomNav.v9-bottom-nav .v9-bnav-tab" in cockpit_css
    assert "#v9MobileBottomNav.v9-bottom-nav .v9-bnav-badge" in cockpit_css


def test_v540_vm_wave2d_git_cockpit_regressions(tmp_path: Path) -> None:
    """Verify ancestor display:none focus fallback, filtered commitLimit 30->45, reload unpin keeps open, registered rollup retention, and scoped updateGitBadgeCount(null)."""
    body = r"""
// 1. Ancestor display:none in isElVisible on 390px closing drawer focuses visible mobile trigger
const model = await V9.GitData.fetchProjectCockpit("agy-nexus-mcp");
const railHost = document.createElement("div"), drawerHost = document.createElement("div"), mobHost = document.createElement("div");
railHost.className = "v9-git-rail-host"; drawerHost.className = "v9-git-drawer-host"; mobHost.className = "v9-git-mobile-trigger-host";
document.body.append(railHost, drawerHost, mobHost);
const origGetComputedStyle = ctx.getComputedStyle;
ctx.getComputedStyle = (el) => {
  if (el && el.classList && el.classList.contains("v9-git-rail-host")) {
    return { display: "none", visibility: "visible", getPropertyValue: () => "" };
  }
  return { display: "block", visibility: "visible", getPropertyValue: () => "" };
};
ctx.innerWidth = 390;
V9.GitRail.renderRailAndDrawer({ railHost, drawerHost, mobileTriggerHost: mobHost }, { model, selectedId: "wt_tip:wt_develop" });
const hdrBtn = railHost.querySelector(".v9-git-rail-header-btn"), mobBtn = mobHost.querySelector(".v9-git-mobile-timeline-btn");
const drawerEl = drawerHost.querySelector("aside.v9-git-drawer"), closeBtn = drawerEl.querySelector(".v9-git-drawer-close");
hdrBtn.click();
closeBtn.focus();
closeBtn.click();
const focusAfterClose = {
  notInDrawer: !drawerEl.contains(document.activeElement),
  notHiddenRail: document.activeElement !== hdrBtn && !railHost.contains(document.activeElement),
  isMobBtn: document.activeElement === mobBtn,
};
mobBtn.click();
drawerEl.querySelector(".v9-git-commit-row").focus();
document.dispatchEvent({ type: "keydown", key: "Escape" });
const focusAfterMobEsc = document.activeElement === mobBtn && !drawerEl.contains(document.activeElement);
ctx.getComputedStyle = origGetComputedStyle;
V9.GitRail.destroy();

// 2. Filtered Show older commits increases commitLimit (30 -> 45) instead of shrinking
const now = Date.now();
const commits50 = Array.from({ length: 50 }, (_, i) => ({
  sha: `c${String(i).padStart(7, "0")}`,
  branch: i < 5 ? "feat/target" : "main",
  lane: i < 5 ? 1 : 0,
  subject: i < 5 ? `target match ${i}` : `noise commit ${i}`,
  authored_at: new Date(now - (i + 1) * 60000).toISOString(),
  parents: i < 49 ? [`c${String(i + 1).padStart(7, "0")}`] : [],
}));
const filtModel = {
  repo_id: "limit-test", default_branch: "main", head_branch: "main",
  branches: [{ name: "main", lane: 0 }, { name: "feat/target", lane: 1 }],
  uncommitted_nodes: [], commits: commits50,
};
const rHost2 = document.createElement("div"), dHost2 = document.createElement("div"), mHost2 = document.createElement("div");
document.body.append(rHost2, dHost2, mHost2);
const limitCalls = [];
V9.GitRail.renderRailAndDrawer({ railHost: rHost2, drawerHost: dHost2, mobileTriggerHost: mHost2 }, {
  model: filtModel, commitLimit: 30, searchQuery: "target match",
  onShowOlderCommits: (info) => limitCalls.push(info.commitLimit),
});
const filteredRowCount = dHost2.querySelectorAll(".v9-git-commit-row").length;
dHost2.querySelector(".v9-git-more-btn").click();
V9.GitRail.destroy();

// 3. Unpinning persisted-pinned drawer after reload keeps drawer open until dismissed
ctx.innerWidth = 1440;
ctx.localStorage.setItem("nexus_v9_git_drawer_pinned", "1");
V9.GitView.reset();
V9.state.soloProject = "agy-nexus-mcp";
await V9.GitView.init(elems.v9GitHost);
const pinDrawer = elems.v9GitHost.querySelector("aside.v9-git-drawer");
const reloadedPinnedState = {
  open: pinDrawer.getAttribute("data-open"),
  pinned: pinDrawer.getAttribute("data-pinned"),
  inert: pinDrawer.hasAttribute("inert"),
};
pinDrawer.querySelector(".v9-git-drawer-pin").click();
const afterUnpinState = {
  open: pinDrawer.getAttribute("data-open"),
  pinned: pinDrawer.getAttribute("data-pinned"),
  inert: pinDrawer.hasAttribute("inert"),
  stored: ctx.localStorage.getItem("nexus_v9_git_drawer_pinned"),
};
pinDrawer.querySelector(".v9-git-drawer-close").click();
const afterDismissState = {
  open: pinDrawer.getAttribute("data-open"),
  pinned: pinDrawer.getAttribute("data-pinned"),
  inert: pinDrawer.hasAttribute("inert"),
};
V9.GitView.reset();
ctx.localStorage.removeItem("nexus_v9_git_drawer_pinned");

// 4. partitionRollupRepos keeps is_registered: true un-sessioned repos in primaryRepos even when collectProjects >= 3
const origFetchRepos = V9.GitData.fetchRepos, origBundle = V9.state.bundle;
V9.state.soloProject = "";
V9.state.bundle = {
  project_hierarchy: {
    top_projects: [
      { project_id: "sess-a", project_name: "Sess A", window_steps: 100, running_count: 1 },
      { project_id: "sess-b", project_name: "Sess B", window_steps: 80, running_count: 0 },
      { project_id: "sess-c", project_name: "Sess C", window_steps: 50, running_count: 0 },
    ],
  },
};
V9.GitData.fetchRepos = async () => ({
  repos: [
    { project_id: "sess-a", repo_id: "sess-a", project_name: "Sess A", is_registered: true, summary: { available: true, active_branch: "main", active_sessions_count: 1 } },
    { project_id: "sess-b", repo_id: "sess-b", project_name: "Sess B", is_registered: true, summary: { available: true, active_branch: "main", active_sessions_count: 0 } },
    { project_id: "sess-c", repo_id: "sess-c", project_name: "Sess C", is_registered: true, summary: { available: true, active_branch: "main", active_sessions_count: 0 } },
    { project_id: "reg-unsess", repo_id: "reg-unsess", project_name: "Registered Unsessioned", is_registered: true, summary: { available: true, active_branch: "main", active_sessions_count: 0 } },
    { project_id: "ws:sib-unreg", repo_id: "ws:sib-unreg", project_name: "Sibling Unregistered", is_registered: false, summary: { available: true, active_branch: "main", active_sessions_count: 0 } },
  ],
});
await V9.GitView.init(elems.v9GitHost);
const primaryGrid = elems.v9GitHost.querySelector(".v9-git-stage").children.find((c) => c.classList.contains("v9-git-repo-list"));
const primaryInspectIds = primaryGrid.querySelectorAll("[data-git-inspect]").map((b) => b.getAttribute("data-git-inspect"));
const sibDisc = elems.v9GitHost.querySelector("details.v9-git-sibling-disclosure");
const sibInspectIds = sibDisc ? sibDisc.querySelectorAll("[data-git-inspect]").map((b) => b.getAttribute("data-git-inspect")) : [];
V9.GitData.fetchRepos = origFetchRepos; V9.state.bundle = origBundle; V9.GitView.reset();

// 5. updateGitBadgeCount(null) clears all liveGitBadgesByPid entries when scoped
V9.state.bundle = null; V9.state.wsTree = null; V9.state.notesData = null; V9.state.bootDoc = null;
V9.state.soloProject = "";
V9.CockpitNav.updateGitBadgeCount(13, "");
V9.state.soloProject = "agy-nexus-mcp";
V9.CockpitNav.updateGitBadgeCount(2, "agy-nexus-mcp");
const badgeBeforeClear = elems.v9BadgeGit.textContent;
V9.CockpitNav.updateGitBadgeCount(null);
const badgeScopedAfterNull = elems.v9BadgeGit.textContent;
V9.state.soloProject = "";
const homeAfterNullSync = V9.CockpitNav.syncChrome({ view: "analytics" });
const homeBadgeAfterNull = { count: homeAfterNullSync.counts.git, tab: elems.v9BadgeGit.textContent, bnav: elems.v9BnavBadgeGit.textContent };

V9.CockpitNav.updateGitBadgeCount(9, "");
V9.state.soloProject = "agy-nexus-mcp";
V9.CockpitNav.updateGitBadgeCount(4, "agy-nexus-mcp");
V9.CockpitNav.updateGitBadgeCount(null, "agy-nexus-mcp");
const scopedAfterExplicitNull = elems.v9BadgeGit.textContent;
V9.state.soloProject = "";
const homeAfterExplicitSync = V9.CockpitNav.syncChrome({ view: "analytics" });
const homeBadgeAfterExplicit = { count: homeAfterExplicitSync.counts.git, tab: elems.v9BadgeGit.textContent };

console.log(JSON.stringify({
  focusAfterClose, focusAfterMobEsc, filteredRowCount, limitCalls,
  reloadedPinnedState, afterUnpinState, afterDismissState,
  primaryInspectIds, sibInspectIds,
  badgeBeforeClear, badgeScopedAfterNull, homeBadgeAfterNull,
  scopedAfterExplicitNull, homeBadgeAfterExplicit,
}));
"""
    out = _run_git_vm(tmp_path, "v540_wave2d_regressions.cjs", body)
    assert out["focusAfterClose"] == {"notInDrawer": True, "notHiddenRail": True, "isMobBtn": True}
    assert out["focusAfterMobEsc"] is True
    assert out["filteredRowCount"] == 5 and out["limitCalls"] == [45]
    assert out["reloadedPinnedState"] == {"open": "true", "pinned": "true", "inert": False}
    assert out["afterUnpinState"] == {"open": "true", "pinned": "false", "inert": False, "stored": "0"}
    assert out["afterDismissState"] == {"open": "false", "pinned": "false", "inert": True}
    assert out["primaryInspectIds"] == ["sess-a", "reg-unsess", "sess-b", "sess-c"]
    assert out["sibInspectIds"] == ["ws:sib-unreg"]
    assert out["badgeBeforeClear"] == "2" and out["badgeScopedAfterNull"] == "0"
    assert out["homeBadgeAfterNull"] == {"count": 0, "tab": "0", "bnav": "0"}
    assert out["scopedAfterExplicitNull"] == "0" and out["homeBadgeAfterExplicit"] == {"count": 9, "tab": "9"}


def test_v540_vm_wave2e_dual_review_regressions(tmp_path: Path) -> None:
    """Verify detached-child outside-click, filtered rail re-render counts/SVG, touch pointerup+click, desktop focus preservation, and singular 1-file label."""
    body = r"""
const origCockpit = V9.GitData.fetchProjectCockpit, origDiff = V9.GitData.fetchDiff, origGCS = ctx.getComputedStyle;
const now = Date.now();
const commits35 = Array.from({ length: 35 }, (_, i) => ({
  sha: `d${String(i).padStart(7, "0")}`,
  branch: i < 5 ? "feat/a" : "main",
  lane: i < 5 ? 2 : 0,
  subject: i < 5 ? `target match ${i}` : `base commit ${i}`,
  authored_at: new Date(now - (i + 1) * 60000).toISOString(),
  parents: i < 34 ? [`d${String(i + 1).padStart(7, "0")}`] : [],
}));
const regModel = {
  repo_id: "agy-nexus-mcp", default_branch: "main", head_branch: "main",
  branches: [
    { name: "main", lane: 0, is_base: true },
    { name: "develop", lane: 1 },
    { name: "feat/a", lane: 2 },
    { name: "origin/dependabot/pkg-1", lane: 0, is_remote: true },
    { name: "origin/dependabot/pkg-2", lane: 0, is_remote: true },
    { name: "origin/feat/remote-x", lane: 3, is_remote: true },
  ],
  uncommitted_nodes: [],
  commits: commits35,
};

// 1. Desktop >= 860px outside-click on detached re-rendered child inside open unpinned drawer stays OPEN; stage closes
ctx.innerWidth = 1280;
V9.GitData.fetchProjectCockpit = async () => regModel;
V9.GitData.fetchDiff = async () => ({ diff_text: "" });
V9.state.soloProject = "agy-nexus-mcp";
await V9.GitView.init(elems.v9GitHost);
const stage = elems.v9GitHost.querySelector(".v9-git-stage");
const hdrBtn = elems.v9GitHost.querySelector(".v9-git-rail-header-btn");
const drawer = elems.v9GitHost.querySelector("aside.v9-git-drawer");
const realClick = (el) => {
  const path = [];
  for (let p = el; p; p = p.parentElement) {
    if (p.nodeType === 1 && typeof p.matches !== "function") p.matches = (s) => p.closest(s) === p;
    path.push(p);
  }
  const ev = { type: "click", target: el, bubbles: true, preventDefault() {}, stopPropagation() { ev._stop = true; }, composedPath: () => path.slice() };
  for (const node of path) {
    if (ev._stop) break;
    ev.currentTarget = node;
    ((node._ev && node._ev.click) || []).slice().forEach((fn) => fn(ev));
  }
  if (!ev._stop) document.dispatchEvent(ev);
};
hdrBtn.click();
await new Promise((r) => setTimeout(r, 100));
const legMore = drawer.querySelector(".v9-git-legend-more");
realClick(legMore);
const openAfterLegMore = drawer.getAttribute("data-open");
const laneChip = drawer.querySelector('.v9-git-lane-chip[data-lane="2"]');
realClick(laneChip);
const openAfterLaneChip = drawer.getAttribute("data-open");
const laneChipReset = drawer.querySelector('.v9-git-lane-chip[data-lane="2"]');
realClick(laneChipReset);
const moreBtn = drawer.querySelector(".v9-git-more-btn");
realClick(moreBtn);
const openAfterMoreBtn = drawer.getAttribute("data-open");
realClick(stage);
const openAfterStage = drawer.getAttribute("data-open");

// 4. Desktop >= 860px commit selection from open unpinned drawer preserves focus on .v9-git-rail-header-btn when [data-git-toggle-timeline] is display:none
ctx.getComputedStyle = (el) => {
  const isHiddenToggle = Boolean(el && ((el.hasAttribute && el.hasAttribute("data-git-toggle-timeline")) || (el.classList && (el.classList.contains("v9-git-mobile-timeline-btn") || el.classList.contains("v9-git-mobile-trigger-host")))));
  return { display: isHiddenToggle ? "none" : "block", visibility: "visible", getPropertyValue: () => "" };
};
elems.v9GitHost.querySelector(".v9-git-rail-header-btn").click();
const rowToSel = elems.v9GitHost.querySelector('.v9-git-commit-row[data-node-id="d0000001"]');
rowToSel.focus();
rowToSel.click();
await new Promise((r) => setTimeout(r, 20));
const deskFocusAfterSelect = {
  open: elems.v9GitHost.querySelector("aside.v9-git-drawer").getAttribute("data-open"),
  activeIsRailHdr: document.activeElement === elems.v9GitHost.querySelector(".v9-git-rail-header-btn"),
  notInDrawer: !elems.v9GitHost.querySelector("aside.v9-git-drawer").contains(document.activeElement),
};
ctx.getComputedStyle = origGCS;
V9.GitView.reset();

// 2. V9.GitRail.renderRailAndDrawer preserves matchedSet filtered .v9-git-rail-count (N/M) and filtered SVG nodes across re-renders
const rH = document.createElement("div"), dH = document.createElement("div"), mH = document.createElement("div");
document.body.append(rH, dH, mH);
const renderFilt = (selId) => V9.GitRail.renderRailAndDrawer(
  { railHost: rH, drawerHost: dH, mobileTriggerHost: mH },
  { model: regModel, selectedId: selId, searchQuery: "target match", onSelectNode: (_raw, row) => renderFilt(row.id) }
);
renderFilt("d0000000");
const railCountBefore = rH.querySelector(".v9-git-rail-count")?.textContent || "";
const svgNodesBefore = rH.querySelector("svg")?.querySelectorAll(".v9-git-node").length || 0;
const svgDotsBefore = rH.querySelector("svg")?.querySelectorAll("circle").length || 0;
dH.querySelector('.v9-git-commit-row[data-node-id="d0000002"]').click();
const railCountAfter = rH.querySelector(".v9-git-rail-count")?.textContent || "";
const svgNodesAfter = rH.querySelector("svg")?.querySelectorAll(".v9-git-node").length || 0;
const svgDotsAfter = rH.querySelector("svg")?.querySelectorAll("circle").length || 0;
const filteredRowsAfter = dH.querySelectorAll(".v9-git-commit-row").length;

// 3. Touch pointerup followed by click on .v9-git-rail-header-btn opens then closes drawer cleanly
const rH3 = document.createElement("div"), dH3 = document.createElement("div"), mH3 = document.createElement("div");
document.body.append(rH3, dH3, mH3);
V9.GitRail.renderRailAndDrawer({ railHost: rH3, drawerHost: dH3, mobileTriggerHost: mH3 }, { model: regModel, selectedId: "d0000000" });
const hdrBtn3 = rH3.querySelector(".v9-git-rail-header-btn"), drawer3 = dH3.querySelector("aside.v9-git-drawer");
hdrBtn3.dispatchEvent({ type: "pointerup", pointerType: "touch" });
hdrBtn3.click();
const touchOpen = { open: drawer3.getAttribute("data-open"), inert: drawer3.hasAttribute("inert") };
hdrBtn3.dispatchEvent({ type: "pointerup", pointerType: "touch" });
hdrBtn3.click();
const touchClosed = { open: drawer3.getAttribute("data-open"), inert: drawer3.hasAttribute("inert") };
V9.GitRail.destroy();

// 5. Singular "Show 1 more commit file" when a commit has 11 changed files
const pane11 = document.createElement("div"), diff11 = document.createElement("div");
V9.GitInspector.renderInspector(pane11, {
  model: regModel,
  selection: V9.GitData.resolveNodeSelection(regModel, "d0000000"),
  diffScope: "commit",
  commitFiles: Array.from({ length: 11 }, (_, i) => ({ path: `src/sf${i}.py`, status: "modified", added: 1, deleted: 0 })),
  diffContainer: diff11,
});
const singularMoreText = pane11.querySelector(".v9-git-files-more-btn")?.textContent || "";

V9.GitData.fetchProjectCockpit = origCockpit;
V9.GitData.fetchDiff = origDiff;
ctx.innerWidth = 1440;
console.log(JSON.stringify({
  hasTargets: Boolean(legMore && laneChip && moreBtn),
  openAfterLegMore, openAfterLaneChip, openAfterMoreBtn, openAfterStage,
  deskFocusAfterSelect,
  railCountBefore, railCountAfter, svgNodesBefore, svgNodesAfter, svgDotsBefore, svgDotsAfter, filteredRowsAfter,
  touchOpen, touchClosed, singularMoreText,
}));
"""
    out = _run_git_vm(tmp_path, "v540_wave2e_dual_review.cjs", body)
    assert out["hasTargets"] is True
    assert out["openAfterLegMore"] == "true" and out["openAfterLaneChip"] == "true" and out["openAfterMoreBtn"] == "true"
    assert out["openAfterStage"] == "false"
    assert out["deskFocusAfterSelect"] == {"open": "false", "activeIsRailHdr": True, "notInDrawer": True}
    assert out["railCountBefore"] == "5/35" and out["railCountAfter"] == "5/35"
    assert out["svgNodesBefore"] == 5 and out["svgNodesAfter"] == 5 and out["svgDotsBefore"] == 15 and out["svgDotsAfter"] == 15
    assert out["filteredRowsAfter"] == 5
    assert out["touchOpen"] == {"open": "true", "inert": False}
    assert out["touchClosed"] == {"open": "false", "inert": True}
    assert out["singularMoreText"] == "Show 1 more commit file"


def test_v540_pass1b_full_width_flush_drawer_and_860px_kpi(tmp_path: Path) -> None:
    """Verify full-width Git cockpit stage, 860px rail hiding, 920px KPI 2x2 layout, 0px drawer offset, and Escape/Close focus restoration."""
    chrome_css = (V9_DIR / "v9_workbench_chrome.css").read_text(encoding="utf-8")
    rail_css = (V9_DIR / "v9_git_rail.css").read_text(encoding="utf-8")

    # a) Uncap #v9GitView with .v9-git-scoped-shell while keeping other cockpit stages at 1480px
    assert re.search(
        r"\.v9-cockpit-stage:is\(#v9AnalyticsView,\s*#v9BillingView,\s*#v9HandoffsView,\s*#v9RelaysView,\s*(?:#v9DocsView,\s*)?#v9GitView\)\s*\{[^}]*max-inline-size:\s*var\(--v9-stage-max,\s*1480px\);",
        chrome_css,
        re.S,
    )
    for css_txt in (chrome_css, rail_css):
        assert re.search(
            r"#v9GitView\.v9-cockpit-stage:has\(\.v9-git-scoped-shell\)\s*\{[^}]*inline-size:\s*100%;[^}]*max-inline-size:\s*none;[^}]*margin-inline:\s*0;",
            css_txt,
            re.S,
        )

    # b) @media (min-width: 860px) hides .v9-git-rail-panel when open while keeping .v9-git-rail-host display: block
    m_860 = re.search(r"@media\s*\(min-width:\s*860px\)\s*\{((?:[^{}]|\{[^{}]*\})*)\}", rail_css, re.S)
    assert m_860 is not None
    blk_860 = m_860.group(1)
    assert re.search(r"\.v9-git-rail-host\s*\{[^}]*display:\s*block;", blk_860, re.S)
    assert re.search(
        r'\.v9-git-scoped-shell\[data-rail-open="true"\]\s+\.v9-git-rail-panel,\s*'
        r'\.v9-git-scoped-shell:has\(>\s*\.v9-git-drawer-host\s+\.v9-git-drawer\[data-open="true"\]\)\s+\.v9-git-rail-panel\s*\{'
        r"\s*visibility:\s*hidden;\s*pointer-events:\s*none;\s*\}",
        blk_860,
        re.S,
    )

    # c) @media (max-width: 920px) sets #v9GitKpiGrid to 2 columns and keeps .v9-git-kpi-tok nowrap
    for css_txt in (rail_css, chrome_css):
        m_920 = re.search(r"@media\s*\(max-width:\s*920px\)\s*\{((?:[^{}]|\{[^{}]*\})*)\}", css_txt, re.S)
        assert m_920 is not None
        blk_920 = m_920.group(1)
        assert re.search(r"#v9GitKpiGrid[^{]*\{\s*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\);", blk_920, re.S)
        assert re.search(r"\.v9-git-kpi-tok\s*\{\s*white-space:\s*nowrap;\s*\}", blk_920, re.S)

    # d) Node VM: 0px scrollbar-gutter drawer offset + data-rail-open reset before Escape/Close focus restoration
    body = r"""
const origCockpit = V9.GitData.fetchProjectCockpit, origDiff = V9.GitData.fetchDiff, origGCS = ctx.getComputedStyle;
const now = Date.now();
const sampleModel = {
  repo_id: "sample-repo", default_branch: "main", head_branch: "main",
  branches: [{ name: "main", lane: 0, is_base: true }, { name: "feat/ui", lane: 1 }],
  uncommitted_nodes: [],
  commits: [
    { sha: "c0000001", branch: "feat/ui", lane: 1, subject: "feat commit", authored_at: new Date(now - 60000).toISOString(), parents: ["c0000000"] },
    { sha: "c0000000", branch: "main", lane: 0, subject: "init commit", authored_at: new Date(now - 120000).toISOString(), parents: [] },
  ],
};
ctx.innerWidth = 1905;
V9.GitData.fetchProjectCockpit = async () => sampleModel;
V9.GitData.fetchDiff = async () => ({ diff_text: "" });
V9.state.soloProject = "sample-repo";
await V9.GitView.init(elems.v9GitHost);

const shell = elems.v9GitHost.querySelector(".v9-git-scoped-shell");
const hdrBtn = elems.v9GitHost.querySelector(".v9-git-rail-header-btn");
const drawer = elems.v9GitHost.querySelector("aside.v9-git-drawer");
const closeBtn = elems.v9GitHost.querySelector(".v9-git-drawer-close");

document.documentElement.clientWidth = 1920;
document.body.clientWidth = 1905;
shell.getBoundingClientRect = () => ({ left: 0, right: 1905, width: 1905, top: 97, bottom: 1080, height: 983 });
V9.GitRail.syncLayoutGeometry();
const drawerRightZeroGutter = shell.style.getPropertyValue("--v9-git-drawer-right");
document.documentElement.clientWidth = 0;
document.body.clientWidth = 0;
delete shell.getBoundingClientRect;

ctx.getComputedStyle = (el) => {
  const isHiddenToggle = Boolean(el && ((el.hasAttribute && el.hasAttribute("data-git-toggle-timeline")) || (el.classList && (el.classList.contains("v9-git-mobile-timeline-btn") || el.classList.contains("v9-git-mobile-trigger-host")))));
  const railHidden = Boolean(
    el && el.classList && el.classList.contains("v9-git-rail-panel")
    && el.closest?.(".v9-git-scoped-shell")?.getAttribute("data-rail-open") === "true"
  );
  return { display: isHiddenToggle ? "none" : "block", visibility: railHidden ? "hidden" : "visible", getPropertyValue: () => "" };
};

const origHdrFocus = hdrBtn.focus.bind(hdrBtn);
let railOpenAtEscapeFocus = null;
let railOpenAtCloseFocus = null;
hdrBtn.focus = (opts) => {
  if (railOpenAtEscapeFocus === null) railOpenAtEscapeFocus = shell.getAttribute("data-rail-open");
  else if (railOpenAtCloseFocus === null) railOpenAtCloseFocus = shell.getAttribute("data-rail-open");
  return origHdrFocus(opts);
};

hdrBtn.click();
const railOpenAfterOpen1 = shell.getAttribute("data-rail-open");
closeBtn.focus();
document.dispatchEvent({ type: "keydown", key: "Escape" });
const afterEscape = {
  railOpenAttr: shell.getAttribute("data-rail-open"),
  drawerOpen: drawer.getAttribute("data-open"),
  activeIsRailHdr: document.activeElement === hdrBtn,
  railOpenAtFocus: railOpenAtEscapeFocus,
};

hdrBtn.click();
const railOpenAfterOpen2 = shell.getAttribute("data-rail-open");
closeBtn.focus();
closeBtn.click();
const afterCloseBtn = {
  railOpenAttr: shell.getAttribute("data-rail-open"),
  drawerOpen: drawer.getAttribute("data-open"),
  activeIsRailHdr: document.activeElement === hdrBtn,
  railOpenAtFocus: railOpenAtCloseFocus,
};

hdrBtn.focus = origHdrFocus;
ctx.getComputedStyle = origGCS;
V9.GitView.reset();
V9.GitData.fetchProjectCockpit = origCockpit;
V9.GitData.fetchDiff = origDiff;
ctx.innerWidth = 1440;
console.log(JSON.stringify({
  drawerRightZeroGutter,
  railOpenAfterOpen1,
  afterEscape,
  railOpenAfterOpen2,
  afterCloseBtn,
}));
"""
    out = _run_git_vm(tmp_path, "v540_pass1b_flush_drawer.cjs", body)
    assert out["drawerRightZeroGutter"] == "0px"
    assert out["railOpenAfterOpen1"] == "true"
    assert out["afterEscape"] == {"railOpenAttr": "false", "drawerOpen": "false", "activeIsRailHdr": True, "railOpenAtFocus": "false"}
    assert out["railOpenAfterOpen2"] == "true"
    assert out["afterCloseBtn"] == {"railOpenAttr": "false", "drawerOpen": "false", "activeIsRailHdr": True, "railOpenAtFocus": "false"}


def test_v540_pass1b_pinned_close_focus_aria_and_hover_guard(tmp_path: Path) -> None:
    """Verify open focus moves to closeBtn, pinned close unpins & restores focus, focus exits before aria-hidden, and in-bounds pointerleave guard."""
    body = r"""
const origGCS = ctx.getComputedStyle;
const now = Date.now();
const sampleModel = {
  repo_id: "sample-repo", default_branch: "main", head_branch: "main",
  branches: [{ name: "main", lane: 0, is_base: true }, { name: "feat/ui", lane: 1 }],
  uncommitted_nodes: [],
  commits: [
    { sha: "c0000001", branch: "feat/ui", lane: 1, subject: "feat commit", authored_at: new Date(now - 60000).toISOString(), parents: ["c0000000"] },
    { sha: "c0000000", branch: "main", lane: 0, subject: "init commit", authored_at: new Date(now - 120000).toISOString(), parents: [] },
  ],
};
const shell = document.createElement("div");
shell.className = "v9-git-scoped-shell";
const railHost = document.createElement("div"); railHost.className = "v9-git-rail-host";
const drawerHost = document.createElement("div"); drawerHost.className = "v9-git-drawer-host";
const mobHost = document.createElement("div"); mobHost.className = "v9-git-mobile-trigger-host";
shell.append(railHost, drawerHost, mobHost);
document.body.appendChild(shell);

ctx.getComputedStyle = (el) => {
  const isDesk = (ctx.innerWidth || 1024) >= 860;
  const isMob = Boolean(el?.classList && (el.classList.contains("v9-git-mobile-timeline-btn") || el.classList.contains("v9-git-mobile-trigger-host")));
  const isRailHost = Boolean(el?.classList && el.classList.contains("v9-git-rail-host"));
  const railHidden = Boolean(isDesk && el?.classList?.contains("v9-git-rail-panel") && shell.getAttribute("data-rail-open") === "true");
  const hiddenDisplay = (isDesk && isMob) || (!isDesk && isRailHost);
  return { display: hiddenDisplay ? "none" : "block", visibility: railHidden ? "hidden" : "visible", getPropertyValue: () => "" };
};

ctx.innerWidth = 1440;
V9.GitRail.renderRailAndDrawer({ railHost, drawerHost, mobileTriggerHost: mobHost }, { model: sampleModel, selectedId: "c0000001" });
const panel = railHost.querySelector(".v9-git-rail-panel");
const hdrBtn = railHost.querySelector(".v9-git-rail-header-btn");
const drawer = drawerHost.querySelector("aside.v9-git-drawer");
const pinBtn = drawerHost.querySelector(".v9-git-drawer-pin");
const closeBtn = drawerHost.querySelector(".v9-git-drawer-close");
const mobBtn = mobHost.querySelector(".v9-git-mobile-timeline-btn");

// 1. Opening via hdrBtn, .v9-git-node, and .v9-git-mobile-timeline-btn moves focus to closeBtn
hdrBtn.focus(); hdrBtn.click();
const focusAfterHdrOpen = document.activeElement === closeBtn;
closeBtn.click();

const nodeEl = panel.querySelector('.v9-git-node[data-node-id="c0000000"]');
nodeEl.focus(); nodeEl.click();
const focusAfterNodeOpen = document.activeElement === closeBtn;
closeBtn.click();

ctx.innerWidth = 390;
mobBtn.focus(); mobBtn.click();
const focusAfterMobOpen = document.activeElement === closeBtn;
closeBtn.click();
const focusAfterMobClose = document.activeElement === mobBtn;

// 2. Closing a pinned drawer via closeBtn unpins & restores focus to hdrBtn
ctx.innerWidth = 1440;
hdrBtn.click();
pinBtn.click();
const pinnedAttrs = { drawer: drawer.getAttribute("data-pinned"), shell: shell.getAttribute("data-drawer-pinned") };
closeBtn.click();
const afterPinnedClose = {
  drawerOpen: drawer.getAttribute("data-open"), drawerPinned: drawer.getAttribute("data-pinned"),
  shellRailOpen: shell.getAttribute("data-rail-open"), shellDrawerPinned: shell.getAttribute("data-drawer-pinned"),
  activeIsHdr: document.activeElement === hdrBtn,
};

// 3. Focus leaves drawer BEFORE aria-hidden="true" / inert is applied on Escape & Close
const origDrawerSetAttr = drawer.setAttribute.bind(drawer);
const focusInsideAtAriaHidden = [];
drawer.setAttribute = (k, v) => {
  if (k === "aria-hidden" && String(v) === "true") focusInsideAtAriaHidden.push(drawer.contains(document.activeElement));
  return origDrawerSetAttr(k, v);
};
hdrBtn.click();
const escHadFocusInside = drawer.contains(document.activeElement);
document.dispatchEvent({ type: "keydown", key: "Escape" });
hdrBtn.click();
const closeHadFocusInside = drawer.contains(document.activeElement);
closeBtn.click();
drawer.setAttribute = origDrawerSetAttr;

// 4. Hover-open synthetic in-bounds pointerleave stays open; out-of-bounds closes
panel.getBoundingClientRect = () => ({ left: 1829, right: 1905, top: 100, bottom: 900, width: 76, height: 800 });
panel.dispatchEvent({ type: "pointerenter", pointerType: "mouse", bubbles: false });
await new Promise((r) => setTimeout(r, 170));
const hoverOpenAt170ms = drawer.getAttribute("data-open");
panel.dispatchEvent({ type: "pointerleave", pointerType: "mouse", clientX: 1870, clientY: 300, bubbles: false });
await new Promise((r) => setTimeout(r, 260));
const hoverAfterInBoundsLeave = drawer.getAttribute("data-open");
panel.dispatchEvent({ type: "pointerleave", pointerType: "mouse", clientX: 1400, clientY: 300, bubbles: false });
await new Promise((r) => setTimeout(r, 260));
const hoverAfterOutBoundsLeave = drawer.getAttribute("data-open");

delete panel.getBoundingClientRect;
V9.GitRail.destroy();
document.body.removeChild(shell);
ctx.getComputedStyle = origGCS;
ctx.innerWidth = 1440;
V9.GitView.reset();
console.log(JSON.stringify({
  focusAfterHdrOpen, focusAfterNodeOpen, focusAfterMobOpen, focusAfterMobClose,
  pinnedAttrs, afterPinnedClose,
  escHadFocusInside, closeHadFocusInside, focusInsideAtAriaHidden,
  hoverOpenAt170ms, hoverAfterInBoundsLeave, hoverAfterOutBoundsLeave,
}));
"""
    out = _run_git_vm(tmp_path, "v540_pass1b_pinned_close_hover.cjs", body)
    assert out["focusAfterHdrOpen"] is True and out["focusAfterNodeOpen"] is True
    assert out["focusAfterMobOpen"] is True and out["focusAfterMobClose"] is True
    assert out["pinnedAttrs"] == {"drawer": "true", "shell": "true"}
    assert out["afterPinnedClose"] == {"drawerOpen": "false", "drawerPinned": "false", "shellRailOpen": "false", "shellDrawerPinned": "false", "activeIsHdr": True}
    assert out["escHadFocusInside"] is True and out["closeHadFocusInside"] is True
    assert out["focusInsideAtAriaHidden"] == [False, False]
    assert out["hoverOpenAt170ms"] == "true"
    assert out["hoverAfterInBoundsLeave"] == "true"
    assert out["hoverAfterOutBoundsLeave"] == "false"

