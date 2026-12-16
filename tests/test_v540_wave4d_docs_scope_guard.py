#!/usr/bin/env python3
"""tests/test_v540_wave4d_docs_scope_guard.py -- Release 5-4 Pass 3B Docs Scope Guard."""
from __future__ import annotations

from html.parser import HTMLParser
import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, store = {};
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  if (part === "*") return true;
  const toks = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!toks || toks.join("") !== part) return false;
  return toks.every((tok) => {
    if (tok.startsWith("#")) return n.id === tok.slice(1);
    if (tok.startsWith(".")) return n.classList.contains(tok.slice(1));
    if (tok.startsWith("[")) {
      const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok);
      return m ? (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.getAttribute(m[1]) !== null) : false;
    }
    return n.tagName === tok.toUpperCase();
  });
}
const matchesSel = (n, s) => splitSel(s).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [],
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get options() { return this.tagName === "SELECT" ? this.children.filter((c) => c.tagName === "OPTION") : []; },
    style: {}, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false, _text: "", _html: "",
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = []; },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k === "value") node.value = s; if (k.startsWith("data-")) node.dataset[k.slice(5)] = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    appendChild(c) { if (!c) return c; c.parentElement = node; node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    click() { (ev.click || []).forEach((f) => f({ type: "click", target: node, currentTarget: node, preventDefault() {}, stopPropagation() {} })); },
    showModal() { node.open = true; }, close() { node.open = false; },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", "");
const document = { documentElement: docEl, body, readyState: "complete", getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null, addEventListener() {} };
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakMap, Promise, Error, encodeURIComponent,
  HTMLDialogElement: { prototype: { closedBy: "any" } }, Headers: function(h) { return Object.assign({}, h || {}); },
  FormData: function() { this.append = () => {}; }, CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  DOMParser: function() { return { parseFromString: (html) => ({ body: { innerHTML: String(html || ""), querySelectorAll: () => [] } }) }; },
  getComputedStyle: () => ({ getPropertyValue: () => "" }), matchMedia: () => ({ matches: false }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} }, navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 1280, innerHeight: 840, location: { search: "", hash: "#docs", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, print() {}, addEventListener() {}, dispatchEvent() {}, setTimeout: () => 0, clearTimeout() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
"""


class _IdClassParser(HTMLParser):
    """Collect element ID -> class token list from static HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.classes_by_id: dict[str, list[str]] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if attr_map.get("id"):
            self.classes_by_id[attr_map["id"]] = (attr_map.get("class") or "").split()


def _run_node_script(script_body: str) -> dict[str, Any]:
    """Execute a Node VM harness via `node -e` and parse the final JSON line."""
    full_js = (
        _NODE_VM_BASE
        + "\nconst loadV9 = (f) => vm.runInNewContext(fs.readFileSync("
        + json.dumps(str(V9_DIR))
        + ' + "/" + f, "utf8"), ctx);\n'
        + "(async () => {\n"
        + script_body
        + "\n})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


_DOCS_DOM_SEED = r"""
const docsView = seed("section", "v9DocsView", body, "v9-ws-wrap hidden");
const hdr = seed("header", "v9DocsHeader", docsView);
seed("span", "v9DocsScopeSub", hdr, "v9-card-sub");
const sessCtrl = seed("div", "v9DocsSessionCtrl", hdr, "v9-session-ctrl hidden");
seed("select", "v9DocsSessionSelect", sessCtrl, "v9-select");
const subbar = seed("div", "v9DocsSubbar", docsView, "hidden");
const rollup = seed("div", "v9DocsHomeRollup", docsView, "hidden");
const bench = seed("div", "v9WsWorkbench", docsView, "v9-workbench-shell hidden");
const split = seed("div", "v9WsSplit", bench, "v9-ws-split");
const docPane = seed("article", "v9DocPane", split, "va-pane");
const docContent = seed("div", "v9DocContent", docPane, "v9-md-prose");
seed("div", "v9DocMeta", docPane, "v9-doc-foot");
const galPane = seed("article", "v9GalPane", split, "va-pane");
seed("div", "v9GalGrid", galPane, "v9-gal-grid");
seed("dialog", "v9CapturesDialog", body, "v9-captures-dialog");
const snap = () => ({
  subbarHidden: subbar.classList.contains("hidden"),
  benchHidden: bench.classList.contains("hidden"),
  sessCtrlHidden: sessCtrl.classList.contains("hidden"),
  rollupHidden: rollup.classList.contains("hidden"),
  scopeSub: ctx.document.getElementById("v9DocsScopeSub").textContent,
});
"""

_TREE_PAYLOAD_JS = r"""
const treePayload = {
  selected_session: "sess-alpha-1",
  projects: [
    { project_id: "proj-alpha", project_name: "Project Alpha", capture_count: 1, sessions: [{ conversation_id: "sess-alpha-1", title: "Alpha Sync", step_count: 12, last_updated_ts: 1700000200, artifacts: [{ name: "task.md", rel_path: "task.md" }] }] },
    { project_id: "proj-beta", project_name: "Project Beta", capture_count: 0, sessions: [{ conversation_id: "sess-beta-1", title: "Beta Audit", step_count: 5, last_updated_ts: 1700000100, artifacts: [{ name: "task.md", rel_path: "task.md" }] }] },
  ],
};
"""


def test_wave4d_static_html_docs_scope_defaults() -> None:
    """Verify static HTML docs containers start hidden and v9_workspace.js / v9_app.js / v9_cockpit_nav.js stay <= 500 lines with zero emojis."""
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    root_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert v9_html == root_html
    for label, raw_html in (("web/v9/index.html", v9_html), ("web/index.html", root_html)):
        parser = _IdClassParser()
        parser.feed(raw_html)
        for el_id in ("v9DocsSubbar", "v9WsWorkbench", "v9DocsSessionCtrl", "v9DocsHomeRollup"):
            assert "hidden" in parser.classes_by_id.get(el_id, []), f"{label} #{el_id} missing initial hidden class"
    for js_name in ("v9_workspace.js", "v9_app.js", "v9_cockpit_nav.js"):
        src = (V9_DIR / js_name).read_text(encoding="utf-8")
        assert len(src.splitlines()) <= 500, f"{js_name} exceeded 500 lines"
        assert not EMOJI_RE.search(src), f"{js_name} contains emoji"


def test_wave4d_synchronous_prefetch_docs_scope_guard() -> None:
    """Verify synchronous frame-one docs scope guard across pending fetch, inspect/scope, reset, and error."""
    script = _DOCS_DOM_SEED + _TREE_PAYLOAD_JS + r"""
["v9_state.js", "v9_ui_shared.js", "v9_markdown.js", "v9_workspace.js"].forEach(loadV9);
const V9 = ctx.window.AgyV9;
let resolveTree, rejectTree;
V9.apiFetch = async (url) => {
  if (url.startsWith("/web/api/workspace/tree")) return new Promise((res, rej) => { resolveTree = res; rejectTree = rej; });
  if (url.includes("/bucket")) {
    const cid = decodeURIComponent(url.split("/sessions/")[1].split("/")[0]);
    return { conversation_id: cid, project_id: "proj-alpha", artifacts: [{ name: "task.md", rel_path: "task.md" }], visual_artifacts: [] };
  }
  if (url.includes("/file")) return { rel_path: "task.md", content: "# Alpha Task\n- [x] Ready", size: 22 };
  throw new Error("Unexpected URL: " + url);
};

V9.state.sessionUnlocked = true; V9.state.soloProject = ""; V9.state.cockpitView = "docs";
const p1 = V9.Workspace.initWorkspace(false);
const aPre = Object.assign(snap(), { loadingTxt: rollup.querySelector(".v9-docs-loading")?.textContent || "" });
resolveTree(treePayload);
await p1;
const aPost = Object.assign(snap(), { rowCount: rollup.querySelectorAll(".v9-proj-row").length });

await V9.Workspace.selectSession("sess-alpha-1");
const bInspect = snap();
V9.state.soloProject = "proj-alpha";
await V9.Workspace.initWorkspace(false);
const bScoped = snap();

V9.state.soloProject = "";
const p2 = V9.Workspace.initWorkspace(true);
const cPre = snap();
resolveTree(treePayload);
await p2;
V9.Workspace.resetSensitiveState();
const cReset = snap();

V9.state.wsTree = null; V9.state.soloProject = "";
const p3 = V9.Workspace.initWorkspace(true);
rejectTree(new Error("Tree offline"));
await p3;
const dErr = Object.assign(snap(), { rollupTxt: rollup.textContent, hasLoading: Boolean(rollup.querySelector(".v9-docs-loading")) });

console.log(JSON.stringify({ aPre, aPost, bInspect, bScoped, cPre, cReset, dErr }));
"""
    res = _run_node_script(script)
    a_pre, a_post = res["aPre"], res["aPost"]
    assert a_pre["subbarHidden"] and a_pre["benchHidden"] and a_pre["sessCtrlHidden"]
    assert not a_pre["rollupHidden"]
    assert a_pre["scopeSub"] == "All Projects Rollup"
    assert "Loading" in a_pre["loadingTxt"]
    assert a_post["rowCount"] >= 2
    assert a_post["subbarHidden"] and a_post["benchHidden"] and a_post["sessCtrlHidden"]

    b_inspect, b_scoped = res["bInspect"], res["bScoped"]
    assert not b_inspect["subbarHidden"] and not b_inspect["benchHidden"] and not b_inspect["rollupHidden"]
    assert b_scoped["rollupHidden"]
    assert not b_scoped["subbarHidden"] and not b_scoped["benchHidden"] and not b_scoped["sessCtrlHidden"]

    c_pre, c_reset = res["cPre"], res["cReset"]
    assert c_pre["subbarHidden"] and c_pre["benchHidden"] and c_pre["sessCtrlHidden"] and not c_pre["rollupHidden"]
    assert c_reset["subbarHidden"] and c_reset["benchHidden"] and c_reset["rollupHidden"] and c_reset["sessCtrlHidden"]

    d_err = res["dErr"]
    assert "Tree offline" in d_err["rollupTxt"] and not d_err["hasLoading"]
    assert d_err["subbarHidden"] and d_err["benchHidden"]


def test_wave4d_inflight_bucket_race_and_clear_home_inspect() -> None:
    """Verify in-flight selectSession race abort, hydrateActiveDoc guard, clearHomeInspect, and CockpitNav scope round-trip."""
    script = _DOCS_DOM_SEED + _TREE_PAYLOAD_JS + r"""
ctx.requestAnimationFrame = () => 0;
const navHost = seed("div", "v9Row2Bar", body);
["v9Row2Right", "v9CockpitTabs", "v9MobileBottomNav", "v9ProjectPickerBtn", "v9ProjectPickerText", "v9ProjectPickerDot", "v9ClearProjectBtn", "v9BrandLink", "v9Row2ContextPill", "v9PoolJumpBtn", "v9OpenUploadBtn", "v9Row2RepoLink"].forEach((id) => seed(id === "v9Row2RepoLink" ? "a" : "div", id, navHost));
["v9_state.js", "v9_ui_shared.js", "v9_markdown.js", "v9_workspace.js", "v9_cockpit_nav.js"].forEach(loadV9);
const V9 = ctx.window.AgyV9;
let appActions = null;
const origBindEvents = V9.CockpitNav.bindEvents;
V9.CockpitNav.bindEvents = (a) => { appActions = a; return origBindEvents(a); };
V9.DemoAdapter = { getDemoStatsBundle: () => ({ kpis: {} }) };
ctx.fetch = V9.fetch = async () => ({ ok: true, async json() { return { kpis: {} }; } });
loadV9("v9_app.js");

let deferBucket = false, resolveBucket = null, bucketFetches = 0;
V9.apiFetch = async (url) => {
  if (url.startsWith("/web/api/workspace/tree")) return treePayload;
  if (url.includes("/bucket")) {
    bucketFetches += 1;
    if (deferBucket) return new Promise((res) => { resolveBucket = res; });
    const cid = decodeURIComponent(url.split("/sessions/")[1].split("/")[0]);
    return { conversation_id: cid, project_id: "proj-alpha", artifacts: [{ name: "task.md", rel_path: "task.md" }], visual_artifacts: [] };
  }
  if (url.includes("/file")) return { rel_path: "task.md", content: "# Alpha Task\n- [x] Ready", size: 22 };
  if (url.startsWith("/web/api/stats") || url.startsWith("/web/api/boot")) return {};
  return {};
};

V9.state.sessionUnlocked = true; V9.state.cockpitView = "docs";
V9.state.wsTree = treePayload; V9.state.soloProject = "proj-alpha"; V9.state.bucket = null;
deferBucket = true;
const pRace = V9.Workspace.selectSession("sess-alpha-1");
V9.state.soloProject = "";
await V9.Workspace.initWorkspace(false);
resolveBucket({ conversation_id: "sess-alpha-1", artifacts: [{ name: "task.md", rel_path: "task.md" }], visual_artifacts: [] });
await Promise.resolve();
await pRace;
const raceRes = Object.assign(snap(), { bucketIsNull: V9.state.bucket === null });

V9.state.soloProject = ""; V9.state.selectedSession = "sess-alpha-1"; V9.state.bucket = null;
docContent.innerHTML = ""; bucketFetches = 0;
await V9.Workspace.hydrateActiveDoc();
const hydNull = Object.assign(snap(), { docEmpty: docContent.innerHTML === "", bucketFetches });

V9.state.bucket = { conversation_id: "sess-alpha-1", artifacts: [{ name: "task.md", rel_path: "task.md" }], visual_artifacts: [] };
docContent.innerHTML = "";
await V9.Workspace.hydrateActiveDoc();
const hydStale = Object.assign(snap(), { docEmpty: docContent.innerHTML === "" });

deferBucket = false; V9.state.bucket = null; V9.state.soloProject = "";
await V9.Workspace.selectSession("sess-alpha-1");
const afterInspect = Object.assign(snap(), { bucketCid: V9.state.bucket && V9.state.bucket.conversation_id });

V9.Workspace.clearHomeInspect();
await V9.Workspace.initWorkspace(false);
const afterClear = Object.assign(snap(), { bucketCid: V9.state.bucket && V9.state.bucket.conversation_id });

bucketFetches = 0;
await appActions.openSessionWorkspace("sess-alpha-1");
const afterReopen = Object.assign(snap(), { bucketFetches, bucketCid: V9.state.bucket && V9.state.bucket.conversation_id });

V9.openProjectScope("proj-alpha", "analytics");
V9.openProjectScope("", "docs");
await V9.Workspace.initWorkspace(false);
const afterScopeClear = snap();

V9.state.soloProject = ""; V9.state.cockpitView = "docs"; V9.state.bucket = null;
await V9.Workspace.initWorkspace(false);
await V9.Workspace.selectSession("sess-alpha-1");
const navInspect = snap();
V9.CockpitNav.selectProjectScope("proj-alpha", { view: "analytics" });
const navScoped = { solo: V9.state.soloProject, view: V9.state.cockpitView };
V9.CockpitNav.selectProjectScope("", { view: "analytics" });
V9.CockpitNav.selectView("docs");
await V9.Workspace.initWorkspace(false);
const navDocs = Object.assign(snap(), { solo: V9.state.soloProject, view: V9.state.cockpitView });

console.log(JSON.stringify({ raceRes, hydNull, hydStale, afterInspect, afterClear, afterReopen, afterScopeClear, navInspect, navScoped, navDocs }));
"""
    res = _run_node_script(script)
    assert res["raceRes"]["bucketIsNull"]
    assert res["raceRes"]["subbarHidden"] and res["raceRes"]["benchHidden"]

    assert res["hydNull"]["subbarHidden"] and res["hydNull"]["benchHidden"]
    assert res["hydNull"]["docEmpty"] and res["hydNull"]["bucketFetches"] == 0
    assert res["hydStale"]["subbarHidden"] and res["hydStale"]["benchHidden"] and res["hydStale"]["docEmpty"]

    assert not res["afterInspect"]["subbarHidden"] and not res["afterInspect"]["benchHidden"]
    assert res["afterInspect"]["bucketCid"] == "sess-alpha-1"
    assert res["afterClear"]["subbarHidden"] and res["afterClear"]["benchHidden"]
    assert res["afterClear"]["bucketCid"] == "sess-alpha-1"
    assert not res["afterReopen"]["subbarHidden"] and not res["afterReopen"]["benchHidden"]
    assert res["afterReopen"]["bucketFetches"] >= 1 and res["afterReopen"]["bucketCid"] == "sess-alpha-1"
    assert res["afterScopeClear"]["subbarHidden"] and res["afterScopeClear"]["benchHidden"]

    assert not res["navInspect"]["subbarHidden"] and not res["navInspect"]["benchHidden"]
    assert res["navScoped"] == {"solo": "proj-alpha", "view": "analytics"}
    assert res["navDocs"]["solo"] == "" and res["navDocs"]["view"] == "docs"
    assert res["navDocs"]["subbarHidden"] and res["navDocs"]["benchHidden"] and not res["navDocs"]["rollupHidden"]

