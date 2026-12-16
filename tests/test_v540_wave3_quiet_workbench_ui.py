#!/usr/bin/env python3
"""tests/test_v540_wave3_quiet_workbench_ui.py — v5.4.0 Wave 3 Cross-Tab Quiet UI Regression Suite."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import subprocess

from agy_nexus.web_routes import PWA_ASSETS

REPO_ROOT = Path(__file__).resolve().parents[1]
V9_DIR = REPO_ROOT / "web" / "v9"
SRC_WEB_ROUTES = REPO_ROOT / "src" / "agy_nexus" / "web_routes.py"
PICTOGRAPH_RE = re.compile(r"[\u2600-\u27BF\U0001F300-\U0001FAFF🔒✦⬇◀▶✓✕]")

_WAVE3_NODE_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, clipWrites = [];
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
      return m ? (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : (m[1] === "open" ? Boolean(n.open || n.getAttribute("open") !== null) : (m[1] === "hidden" ? Boolean(n.hidden || n.getAttribute("hidden") !== null) : (m[1] === "inert" ? Boolean(n.inert || n.getAttribute("inert") !== null) : n.getAttribute(m[1]) !== null)))) : false;
    }
    return n.tagName === tok.toUpperCase();
  });
}
const matchesSel = (n, s) => splitSel(s).some((p) => matchPart(n, p));
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { gap: "", setProperty(k, v) { styleObj[k] = String(v); }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get isConnected() { let c = this; while (c) { if (c === body || c === docEl) return true; c = c.parentElement; } return false; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, inert: false, disabled: false, selected: false, clientWidth: 480, _text: "", _html: "",
    get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); this.children = []; },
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
    appendChild(c) { if (c && c.nodeType === 11) { (c.children || []).forEach((k) => node.appendChild(k)); return c; } if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); if (node.id && elems[node.id] === node) delete elems[node.id]; },
    replaceChildren(...a) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) {
      let stop = false, cur = node;
      const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {});
      while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; }
    },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; }, blur() { if (document.activeElement === node) document.activeElement = body; }, scrollIntoView() {},
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", "");
const document = {
  documentElement: docEl, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createDocumentFragment: () => ({ nodeType: 11, children: [], appendChild(c) { if (c) this.children.push(c); return c; } }),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { const o = Object.assign({ target: document.activeElement || body, preventDefault() {}, stopPropagation() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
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
  location: { search: "?demo=1", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
seed("div", "v9RelaysHost"); seed("div", "v9HandoffsHost"); seed("div", "v9GitHost"); seed("div", "v9GitInspHost"); seed("div", "v9KpiGrid");
const spb = seed("div", "v9ScopedPacerBar", body, "v9-scoped-pacer-bar v9-card hidden");
seed("div", "v9ScopedPacerHost", spb); seed("button", "v9ScopedPacerToggleBtn", spb); seed("section", "v9LiveQuotaCard", body, "v9-card");
"""

VM_SCRIPTS = (
    "v9_ui_shared.js", "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
    "v9_demo_git.js", "v9_demo_adapter.js", "v9_projects_modal.js", "v9_pool_popover.js", "v9_cockpit_nav.js", "v9_table_sort.js", "v9_spark_bars.js",
    "v9_caliper_bars.js", "v9_pacer_math.js", "v9_burndown.js", "v9_quota_cards.js", "v9_live_quota.js", "v9_project_view.js",
    "v9_relay_drawer.js", "v9_workspace_notes.js", "v9_handoff_drawer.js", "v9_handoffs_view.js", "v9_git_data.js", "v9_git_graph.js", "v9_git_inspector.js", "v9_git_rail.js", "v9_git_view.js",
)


def _read_css(name: str) -> str:
    return (V9_DIR / name).read_text(encoding="utf-8")


def _load_bundle_specs() -> dict[str, tuple[str, ...]]:
    spec = importlib.util.spec_from_file_location("build_web_bundles", REPO_ROOT / "scripts" / "build_web_bundles.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {key: srcs for key, _ext, srcs in mod.BUNDLE_SPECS}


def _run_wave3_vm(tmp_path: Path, name: str, body: str) -> dict[str, Any]:
    """Execute a Node VM probe against Wave 3/3C modules and return parsed JSON."""
    load_paths = [str(REPO_ROOT / "web" / "demo_snapshot.js"), *[str(V9_DIR / f) for f in VM_SCRIPTS]]
    probe_js = (
        _WAVE3_NODE_HARNESS
        + f"\n{json.dumps(load_paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9;\n"
        + "(async () => {\n" + body + "\n})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });\n"
    )
    probe = tmp_path / (name if name.endswith(".cjs") else f"{name}.cjs")
    probe.write_text(probe_js, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v540_wave3_hygiene_and_size_budget() -> None:
    """Verify <=500 non-trailing line budgets, zero !important, zero pictographs, and asset registration."""
    budget_files = sorted([*V9_DIR.glob("*.js"), *V9_DIR.glob("*.css"), *V9_DIR.glob("*.html"), SRC_WEB_ROUTES])
    assert {V9_DIR / "v9_pool_popover.js", V9_DIR / "v9_relay_drawer.js", V9_DIR / "v9_handoff_drawer.js", V9_DIR / "v9_workbench_chrome.css", V9_DIR / "v9_cockpit.css"}.issubset(set(budget_files))
    for path in budget_files:
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) <= 500, f"{path.relative_to(REPO_ROOT)} exceeds 500 lines ({len(lines)})"
        if path.suffix in {".js", ".css", ".html"}:
            assert "!important" not in text, f"!important found in {path.relative_to(REPO_ROOT)}"
            assert not PICTOGRAPH_RE.search(text), f"Pictograph/emoji found in {path.relative_to(REPO_ROOT)}"

    assert "v9/v9_workbench_chrome.css" in PWA_ASSETS and "v9/v9_relay_drawer.js" in PWA_ASSETS and "v9/v9_handoff_drawer.js" in PWA_ASSETS
    specs = _load_bundle_specs()
    assert "web/v9/v9_workbench_chrome.css" in specs["v9_studio_css"] and "web/v9/v9_relay_drawer.js" in specs["v9_studio_js"] and "web/v9/v9_handoff_drawer.js" in specs["v9_studio_js"]
    manifest = json.loads((V9_DIR / "dist" / "bundle_manifest.json").read_text(encoding="utf-8"))
    css_bundle, js_bundle = manifest["bundles"]["v9_studio_css"], manifest["bundles"]["v9_studio_js"]
    assert "web/v9/v9_workbench_chrome.css" in css_bundle.get("sources", [])
    assert "web/v9/v9_relay_drawer.js" in js_bundle.get("sources", []) and "web/v9/v9_handoff_drawer.js" in js_bundle.get("sources", [])
    idx_v9 = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert css_bundle["filename"] in idx_v9 and idx_v9 == (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")


def test_v540_wave3_css_workbench_contracts() -> None:
    """Verify Wave 3/3D CSS rules for KPI grids, pacer bar, Relays/Handoffs drawer, and Git declutter."""
    chrome, quota, billing = _read_css("v9_workbench_chrome.css"), _read_css("v9_quota_cards.css"), _read_css("v9_billing_client.css")
    cockpit, git_css, git_rail = _read_css("v9_cockpit.css"), _read_css("v9_git.css"), _read_css("v9_git_rail.css")
    notes_css = _read_css("v9_workspace_notes.css")
    for css in (chrome, quota, billing):
        assert "grid-template-columns: repeat(4, minmax(0, 1fr))" in css
        assert "@media (max-width: 759px)" in css and "grid-template-columns: repeat(2, minmax(0, 1fr))" in css
        assert "white-space: normal; overflow: visible; text-overflow: clip;" in css and '[data-state="warn"]' in css
    assert "border-inline-start: 1px solid var(--border-hairline)" in chrome
    assert 'border-color: var(--border-subtle); background: var(--bg-elevated); color: var(--status-warn)' in chrome

    assert '#v9PeriodPickerBtn:not([aria-expanded="true"])' in chrome and '#v9PeriodPickerBtn[aria-expanded="true"]' in chrome
    assert "#v9ScopedPacerBar :is(.v9-spb-pill, .v9-scoped-pacer-pill)" in chrome and "border: 0; border-radius: 0; background: transparent;" in chrome
    assert "#v9ScopedPacerBar.v9-scoped-pacer-bar" in chrome and "color: var(--text-secondary); font-weight: 500;" in chrome
    assert "color: var(--status-warn)" in chrome and "color: var(--status-danger)" in chrome
    assert "#v9ScopedPacerToggleBtn" in chrome and "min-block-size: 28px; block-size: 28px;" in chrome
    assert ".v9-pacer-api-chip" not in chrome
    assert "#v9ScopedPacerBar :is(.v9-spb-pill, .v9-scoped-pacer-pill)" in cockpit and "border: 0; border-radius: 0; background: transparent;" in cockpit

    assert ".v9-git-repo-row" in git_css and ".v9-git-repo-row" in chrome
    assert ".v9-git-inspect-btn" not in git_css and ".v9-git-rollup-inline" not in git_css
    assert ".v9-git-hdr-sub" in git_css and "max-inline-size: none; overflow: visible; text-overflow: clip;" in git_css
    assert "20ch" not in git_css and "14ch" not in git_css
    assert ".v9-git-status-letter" in git_css and "border: 0; border-radius: 0;" in git_css and "background: transparent;" in git_css
    assert ".v9-git-diff-footer" in git_css and ".v9-git-diff-footer" in chrome
    for dead_tok in (".v9-git-metrics-strip", ".v9-git-metrics-toggle", ".v9-git-metrics-summary", ".v9-git-metrics-caret"):
        assert dead_tok not in git_rail and dead_tok not in chrome
    assert "#v9GitView .v9-git-insp-head + #v9GitKpiGrid.v9-git-kpi-grid" in chrome and "border-block-start: 0;" in chrome
    assert "#v9GitView .v9-git-insp-head + #v9GitKpiGrid.v9-git-kpi-grid" in git_rail and "border-block-start: 0;" in git_rail
    assert re.search(r"@media\s*\(max-width:\s*859px\)\s*\{(?:[^{}]|\{[^{}]*\})*body:has\(#v9GitView:not\(\.hidden\)\s*\.v9-git-drawer\[data-open=\"true\"\]:not\(\[data-pinned=\"true\"\]\)\)\s*\{\s*overflow:\s*hidden;\s*\}", git_rail, re.S)
    assert re.search(r"@media\s*\(min-width:\s*768px\)\s*\{(?:[^{}]|\{[^{}]*\})*\.v9-git-diff-body\s*\{[^}]*max-height:\s*none;\s*max-block-size:\s*none;", git_rail, re.S)
    assert re.search(r"@media\s*\(max-width:\s*759px\)\s*\{(?:[^{}]|\{[^{}]*\})*\.v9-git-kpi-tok\s*\{\s*white-space:\s*nowrap;\s*\}", git_rail, re.S)
    assert re.search(r"@media\s*\(max-width:\s*759px\)\s*\{(?:[^{}]|\{[^{}]*\})*\.v9-git-kpi-tok\s*\{\s*white-space:\s*nowrap;\s*\}", chrome, re.S)
    assert re.search(r"\.v9-git-tree-head\s*\{[^}]*min-block-size:\s*40px;", git_rail, re.S)
    assert re.search(r"\.v9-git-files-toggle[^{]*\{[^}]*block-size:\s*26px;\s*min-block-size:\s*26px;", git_rail, re.S)
    assert re.search(r"@media\s*\(max-width:\s*759px\)\s*\{(?:[^{}]|\{[^{}]*\})*#v9GitKpiGrid\.v9-git-kpi-grid[^{]*\{\s*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\);", git_rail, re.S)
    assert re.search(r"#v9GitView\.v9-cockpit-stage:has\(\.v9-git-scoped-shell\)\s*\{[^}]*max-inline-size:\s*none;", chrome, re.S)
    assert re.search(r"#v9GitView\.v9-cockpit-stage:has\(\.v9-git-scoped-shell\)\s*\{[^}]*max-inline-size:\s*none;", git_rail, re.S)
    assert re.search(r"@media\s*\(max-width:\s*920px\)\s*\{(?:[^{}]|\{[^{}]*\})*#v9GitKpiGrid\.v9-git-kpi-grid[^{]*\{\s*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\);", git_rail, re.S)
    assert re.search(r'@media\s*\(min-width:\s*860px\)\s*\{(?:[^{}]|\{[^{}]*\})*\[data-rail-open="true"\]\s+\.v9-git-rail-panel[^{]*\{\s*visibility:\s*hidden;\s*pointer-events:\s*none;\s*\}', git_rail, re.S)
    assert "@media (min-width: 820px)" in notes_css and "@media (max-width: 819px)" in notes_css
    assert "@container relays-main" in notes_css
    assert re.search(r"\.v9-ws-notes-ref-main[^{]*\{[^}]*border:\s*0;", notes_css, re.S)
    assert ".v9-ws-relay-drawer" in notes_css and "min-block-size: 46px;" in notes_css


def test_v540_wave3_node_vm_dom_contracts(tmp_path: Path) -> None:
    """Verify Relays, Handoffs, Git, and Analytics DOM contracts in Node VM."""
    body = r"""
V9.state.demoMode = true;
const bundle = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
V9.state.bundle = bundle; V9.state.wsTree = V9.DemoAdapter.getDemoWorkspaceTree();

// 1. Relays (v9_workspace_notes.js + v9_relay_drawer.js)
const relaysHost = document.getElementById("v9RelaysHost");
V9.WorkspaceNotes.render(relaysHost, {
  ok: true, project_statuses: [], counts: { unread: 1 },
  messages: [{ id: "relay-1", kind: "relay", summary: "Wave 3 relay check", my_status: "unseen", what_and_why: "Check quiet controls.", created_at: "2026-12-13T10:00:00Z",
    receipt_details: { read: [{ project_id: "p1", project_name: "Alpha" }], skipped: [{ project_id: "p2", project_name: "Beta" }], unseen: [{ project_id: "p3", project_name: "Gamma" }] } }],
});
relaysHost.querySelector(".v9-ws-notes-row").click();
const relayBtns = relaysHost.querySelectorAll("[data-relay-action]"), relayDisc = relaysHost.querySelector(".v9-ws-notes-receipts-disc");
const relaysRes = {
  labels: relayBtns.map((b) => b.textContent), hasAccent: relayBtns.some((b) => b.getAttribute("data-tone") === "accent"),
  hasUnreadDot: Boolean(relaysHost.querySelector(".v9-ws-notes-unread-dot")), discClosed: Boolean(relayDisc && relayDisc.open === false),
  discSummary: relayDisc ? (relayDisc.querySelector("summary")?.textContent || "") : "", receiptChips: relaysHost.querySelectorAll(".v9-ws-notes-receipt-chip").length,
};

// 2. Handoffs (v9_handoffs_view.js + v9_handoff_drawer.js)
const handoffsHost = document.getElementById("v9HandoffsHost");
V9.state.notesData = { handoff_tickets: [
  { handoff_id: "h-dup", project_id: "alpha", project_name: "Alpha", status: "STAGED", title: "v5-4-0 Wave 3: Cross-Tab Quiet Workbench", summary: "v5.4.0 Wave 3 Cross-Tab Quiet Workbench" },
  { handoff_id: "h-keep", project_id: "alpha", project_name: "Alpha", status: "IN_WORK", title: "Audit pacer contrast", summary: "Verify dark-paper separator contrast." },
] };
V9.state.soloProject = ""; V9.HandoffsView.render(handoffsHost);
const countsEl = handoffsHost.querySelector(".v9-handoffs-counts");
const countsText = countsEl?.textContent || "", countsBadges = countsEl ? countsEl.querySelectorAll(".v9-ws-notes-badge").length : -1;
const hasList = Boolean(handoffsHost.querySelector(".v9-ws-notes-list"));
const hoRows = handoffsHost.querySelectorAll(".v9-ho-row");
const alphaRow = handoffsHost.querySelector('[data-handoff-id="h-dup"]');
const unscopedRowHasAlpha = (alphaRow?.textContent || "").includes("Alpha");
alphaRow?.click();
const drawerEl = handoffsHost.querySelector("#v9HandoffDrawer");
const drawerOpen = Boolean(V9.HandoffDrawer.isOpen() && drawerEl && !drawerEl.hidden);
const drawerActionLabels = drawerEl ? drawerEl.querySelectorAll("[data-handoff-action]").map((b) => b.textContent) : [];
drawerEl?.querySelector("[data-handoff-close]")?.click();
V9.state.soloProject = "alpha"; V9.HandoffsView.render(handoffsHost);
const scopedTitle = handoffsHost.querySelector(".v9-handoffs-title")?.textContent || "";

// 3. Git (v9_git_view.js, v9_git_inspector.js) & 4. Analytics (v9_project_view.js, v9_live_quota.js)
(async () => {
  V9.state.soloProject = ""; const gitHost = document.getElementById("v9GitHost");
  await V9.GitView.init(gitHost);
  const repoRows = gitHost.querySelectorAll(".v9-git-repo-row");
  const repoRowCount = repoRows.length, inspectBtnCount = gitHost.querySelectorAll(".v9-git-inspect-btn").length;
  const dirtyPills = gitHost.querySelectorAll(".v9-git-pill.is-dirty").map((p) => p.textContent);
  const cleanTokens = gitHost.querySelectorAll(".v9-git-clean-lbl").filter((t) => t.textContent === "Clean").length;
  const clickedPid = repoRows[0]?.getAttribute("data-git-inspect") || "";
  repoRows[0]?.click();
  const clickedScope = V9.state.soloProject || "";
  V9.state.soloProject = "";
  const inspHost = document.getElementById("v9GitInspHost");
  V9.GitInspector.renderInspector(inspHost, {
    selection: { kind: "commit", id: "abc1234", branch_name: "main", branch: { name: "main", sessions: [] },
      node: { sha: "abc1234", short_sha: "abc1234", subject: "Wave 3 commit", attribution: { conversation_id: "sess-12345678", effort: { steps: 120, tokens: 5000, tool_calls: 9, quota_pool_split: { google_pct: 55, partner_pct: 30, hosted_pct: 15 } } } } },
    model: { rollover_seam_steps: 700, status: {} }, commitFiles: [{ path: "web/v9/v9_git.css", status: "modified", added: 8, deleted: 3 }],
    diffScope: "commit", diff: { diff_text: "@@ -1 +1 @@\n+ok\n", files: [{ path: "web/v9/v9_git.css" }] },
  });
  const metaInline = inspHost.querySelector(".v9-git-meta-inline")?.textContent || "";
  const metricsToggleCount = inspHost.querySelectorAll(".v9-git-metrics-toggle").length;
  const metricsStripCount = inspHost.querySelectorAll(".v9-git-metrics-strip").length;
  const gitKpi = inspHost.querySelector("#v9GitKpiGrid");
  const kpiVisibleImmediately = Boolean(gitKpi && !gitKpi.hidden && !gitKpi.classList.contains("hidden"));
  const kpiTileCount = gitKpi ? gitKpi.children.length : 0;
  const branchActTokTexts = (gitKpi?.querySelector('[data-tile="branch_activity"]')?.querySelectorAll(".v9-git-kpi-tok") || []).map((n) => n.textContent);
  const poolSplit = gitKpi?.querySelector('[data-tile="session_tokens"]')?.querySelector(".v9-kpi-foot")?.textContent || "";
  const kpiLabels = gitKpi?.querySelectorAll(".va-kpi-gauge-label").map((n) => n.textContent) || [];
  const treeDetails = (inspHost.querySelector(".v9-git-tree-body")?.querySelectorAll("details") || []).filter((d) => d.classList.contains("v9-git-tree-group")).length;
  const openDocsBtn = inspHost.querySelector("[data-git-open-docs]");
  const timelineBtn = inspHost.querySelector("[data-git-toggle-timeline]");

  const scopedBundle = Object.assign({}, bundle, { project_scope: { project_id: "alpha", project_name: "Alpha", total_sessions: 2, active_sessions_count: 1, context_budget: { rollover_seam_steps: 700, max_session_steps: 850 }, share_of_workstation_pct: 42 } });
  V9.ProjectView.renderProjectKpis(scopedBundle);
  const kpiHtml = document.getElementById("v9KpiGrid").innerHTML;
  V9.LiveQuota.render(scopedBundle);
  const bar = document.getElementById("v9ScopedPacerBar");
  console.log(JSON.stringify({
    relaysRes, handoffsRes: { countsText, countsBadges, hasList, rowCount: hoRows.length, unscopedRowHasAlpha, drawerOpen, drawerActionLabels, scopedTitle },
    gitRes: { repoRowCount, inspectBtnCount, dirtyPills, cleanTokens, clickedPid, clickedScope, metaInline, metricsToggleCount, metricsStripCount, kpiVisibleImmediately, kpiTileCount, branchActTokTexts, poolSplit, kpiLabels, treeDetails, openDocsText: openDocsBtn?.textContent || "", openDocsCls: openDocsBtn?.className || "", openDocsTone: openDocsBtn?.getAttribute("data-tone") || "", timelineText: timelineBtn?.textContent || "" },
    analyticsRes: { kpiHtml, barFlat: bar.classList.contains("is-flat"), barHasCard: bar.classList.contains("v9-card"), barHidden: bar.classList.contains("hidden") },
  }));
})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });
"""
    res = _run_wave3_vm(tmp_path, "wave3_vm_probe.js", body)

    r = res["relaysRes"]
    assert {"Mark Read", "Skip", "Copy Note"}.issubset(set(r["labels"])) and not r["hasAccent"]
    assert r["hasUnreadDot"] and r["discClosed"] and r["receiptChips"] == 3
    assert "1 read" in r["discSummary"] and "1 skipped" in r["discSummary"] and "1 unseen" in r["discSummary"]
    h = res["handoffsRes"]
    assert re.fullmatch(r"\d+ staged \u00b7 \d+ in work \u00b7 \d+ shown", h["countsText"]) and h["countsBadges"] == 0
    assert h["hasList"] and h["rowCount"] >= 2 and h["unscopedRowHasAlpha"] and h["drawerOpen"]
    assert h["drawerActionLabels"] == ["Copy Run Prompt", "Copy Brief", "Open Docs"] and h["scopedTitle"] == "alpha \u00b7 Handoffs"
    g = res["gitRes"]
    assert g["repoRowCount"] >= 1 and g["inspectBtnCount"] == 0 and g["clickedPid"] and g["clickedScope"] == g["clickedPid"]
    assert "\u00b7" in g["metaInline"] and g["dirtyPills"] and all(int(p.split()[0]) > 0 for p in g["dirtyPills"]) and g["cleanTokens"] >= 1
    assert g["metricsToggleCount"] == 0 and g["metricsStripCount"] == 0
    assert g["kpiVisibleImmediately"] and g["kpiTileCount"] == 4
    assert len(g["branchActTokTexts"]) == 2 and g["branchActTokTexts"][0].endswith("sess") and g["branchActTokTexts"][1].endswith("commits")
    assert g["kpiLabels"] == ["Session Effort", "Session Tokens", "Branch Activity", "Branch Volume"]
    assert "Gemini 55% \u00b7 Partner 30% \u00b7 API 15%" in g["poolSplit"] and g["treeDetails"] == 0
    assert g["openDocsText"] == "Docs" and "is-primary" not in g["openDocsCls"] and g["openDocsTone"] != "accent"
    assert g["timelineText"].startswith("Timeline (")
    a = res["analyticsRes"]
    assert "is-calm-border" in a["kpiHtml"] and 'data-state="nominal"' in a["kpiHtml"] and "700+ Steps" in a["kpiHtml"] and "New chat suggested" in a["kpiHtml"] and "Project Throughput" in a["kpiHtml"] and "v9-kpi-head-pill" in a["kpiHtml"]
    assert a["barFlat"] and not a["barHasCard"] and not a["barHidden"]


def test_v540_wave3b_dark_dividers_and_boot_reset_summary() -> None:
    """Verify Wave 3B dark zone dividers, thin dark scrollbars, and boot quota reset/429 metadata."""
    from agy_nexus.web_boot import _extract_quota_summary

    chrome, cockpit = _read_css("v9_workbench_chrome.css"), _read_css("v9_cockpit.css")
    for tok in ('[data-theme="dark"]', '[data-theme="dark-paper"]', "--v9-git-divider", "#v9Row2Bar", ".v9-git-insp-head", "#v9GitKpiGrid", ".v9-git-kpi-grid", ".v9-git-tree-card", ".v9-git-diff-hdr", ".v9-git-rail-panel", ".v9-git-rail-header-btn", ".v9-git-diff-footer", ".v9-git-repo-row"):
        assert tok in chrome
    assert ':root:is([data-theme="dark"], [data-theme="dark-paper"])' in chrome and "color-scheme: dark;" in chrome and "scrollbar-width: thin;" in chrome
    assert ".v9-heat-scroll" in chrome and ".v9-git-drawer-timeline" in chrome and "@supports not (scrollbar-color: auto)" in chrome
    assert ".v9-pool-cap-dot" in chrome and "inline-size: 6px; block-size: 6px;" in chrome
    assert not re.search(r"#v9Topbar\s+\.v9-pool-jump-pill\s*\{[^}]*display:\s*none", cockpit)

    qs = _extract_quota_summary(
        {"pools": {"google": {"bucket_5h": {"remaining_pct": 96, "reset_time": "2026-12-14T01:00:00Z"}, "cooldown_remaining_seconds": 45, "last_429_ts": 1700000100.0}, "claude": {"bucket_5h": {"remaining_pct": 100, "reset_time": "2026-12-14T02:00:00Z"}}}},
        api_budget={"configured": True, "state": "CAP REACHED", "spend_cap_reached": True, "spend_cap_latch": {"reset_time": "2027-01-01T08:00:00Z"}},
    )
    assert qs["google_5h_reset_time"] == "2026-12-14T01:00:00Z" and qs["partner_5h_reset_time"] == "2026-12-14T02:00:00Z"
    assert qs["cooldown_remaining_seconds"] == 45 and qs["last_429_ts"] == 1700000100.0 and qs["api_configured"] is True
    qs_bad = _extract_quota_summary({"pools": {"google": {"last_429_ts": "not-a-ts"}}}, api_budget={"configured": False, "state": "Not configured"})
    assert qs_bad["last_429_ts"] is None and qs_bad["api_configured"] is False


def _run_wave3b_vm_probe(tmp_path: Path) -> dict[str, Any]:
    """Run headless Node VM assertions covering pool popover, analytics wording, and Git copy."""
    body = r"""
V9.state.demoMode = false; V9.state.sessionUnlocked = true;
const topbar = seed("header", "v9Topbar"), topRight = seed("div", "v9TopbarRight", topbar);
const pillBtn = seed("button", "v9PoolJumpBtn", topRight, "v9-pool-jump-pill");
[["v9NoticePopover", "v9NoticeBtn"], ["v9PeriodPopover", "v9PeriodPickerBtn"], ["v9ProjectPopover", "v9ProjectPickerBtn"]].forEach(([pid, bid]) => {
  seed("div", pid, topRight, "v9-popover"); seed("button", bid, topRight).setAttribute("aria-expanded", "true");
});
const railHost = seed("div", "v9GitRailHost"), drawerHost = seed("div", "v9GitDrawerHost"), mobHost = seed("div", "v9GitMobHost"), graphHost = seed("div", "v9GitGraphHost");
const futIso = new Date(Date.now() + 3 * 3600000).toISOString(), baseB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
const b = Object.assign({}, baseB, {
  quota_and_pools: { active_tier_profile: "ultra-20x", live_quota: { state: "LIVE", ls_alive: true, is_fresh: true }, pools: {
    google: { bucket_5h: { remaining_pct: 96, has_active_reset: true, reset_time: futIso }, bucket_weekly: { remaining_pct: 98, has_active_reset: false } },
    claude: { bucket_5h: { remaining_pct: 100, has_active_reset: false }, bucket_weekly: { remaining_pct: 100, has_active_reset: false } },
  } },
  gemini_api_budget: { configured: true, state: "CAP REACHED", spend_cap_reached: true, spend_cap_latch: { is_capped: true, reset_time: "2027-01-01T08:00:00Z" } },
  error_telemetry: { last_429_ts: Date.now() - 120000, total_429_count: 1 },
});
V9.state.bundle = b; V9.state.wsTree = V9.DemoAdapter.getDemoWorkspaceTree();
let jumpCalls = 0; V9.CockpitNav.bindEvents({ onJumpToQuotaPacers: () => { jumpCalls += 1; } });
const snapPill = () => ({ hidden: pillBtn.classList.contains("hidden"), html: pillBtn.innerHTML, aria: pillBtn.getAttribute("aria-label") || "", ideState: pillBtn.getAttribute("data-ide-state"), tone: pillBtn.getAttribute("data-tone") });
V9.state.soloProject = ""; V9.CockpitNav.syncChrome({ view: "analytics" }); const homePill = snapPill();
V9.state.soloProject = "alpha"; V9.CockpitNav.syncChrome({ view: "analytics" }); const scopedPill = snapPill();
pillBtn.click();
const pop = document.getElementById("v9PoolPopover");
const popOpenHtml = pop ? pop.innerHTML : "", popWasOpen = Boolean(pop && !pop.classList.contains("hidden"));
const sibsClosed = ["v9NoticePopover", "v9PeriodPopover", "v9ProjectPopover"].every((id) => elems[id].classList.contains("hidden"))
  && ["v9NoticeBtn", "v9PeriodPickerBtn", "v9ProjectPickerBtn"].every((id) => elems[id].getAttribute("aria-expanded") === "false");
pop.dispatchEvent({ type: "click", target: { id: "v9PoolPopJumpBtn", closest: (s) => (s === "#v9PoolPopJumpBtn" ? { id: "v9PoolPopJumpBtn" } : null) } });
const popClosedAfterJump = Boolean(pop && pop.classList.contains("hidden"));
V9.state.soloProject = ""; V9.QuotaCards.renderFourTileSummaryStrip(b); const homeKpiHtml = elems.v9KpiGrid.innerHTML;
const bCool = Object.assign({}, b, { quota_and_pools: Object.assign({}, b.quota_and_pools, { pools: Object.assign({}, b.quota_and_pools.pools, { google: Object.assign({}, b.quota_and_pools.pools.google, { cooldown_remaining_seconds: 45 }) }) }) });
V9.QuotaCards.renderFourTileSummaryStrip(bCool); const coolKpiHtml = elems.v9KpiGrid.innerHTML;
const mcpWire = { protocol_handshakes: { mcp_servers: [{ scope: "workspace", project_ids: ["alpha"], tool_count: 5, schema_kb: 1.2 }, { scope: "global", tool_count: 10, schema_kb: 2.5 }] } };
const scOver = Object.assign({}, b, { wire_telemetry: mcpWire, project_scope: { project_id: "alpha", project_name: "Alpha", total_sessions: 2, active_sessions_count: 1, context_budget: { rollover_seam_steps: 700, max_session_steps: 850 }, share_of_workstation_pct: 42 } });
V9.ProjectView.renderProjectKpis(scOver); const pvOverHtml = elems.v9KpiGrid.innerHTML;
V9.LiveQuota.render(scOver); if (elems.v9ScopedPacerHost.innerHTML !== "") throw new Error("Expected expanded pacer legend to stay hidden");
document.getElementById("v9ScopedPacerToggleBtn").click();
const pacerBarHtml = document.getElementById("v9ScopedPacerBar").innerHTML + elems.v9ScopedPacerHost.innerHTML;
const scOk = Object.assign({}, scOver, { project_scope: Object.assign({}, scOver.project_scope, { context_budget: { rollover_seam_steps: 700, max_session_steps: 350 } }) });
V9.ProjectView.renderProjectKpis(scOk); const pvOkHtml = elems.v9KpiGrid.innerHTML;
(async () => {
  const origFetch = V9.GitData.fetchRepos;
  V9.GitData.fetchRepos = async () => ({ repos: [
    { project_id: "alpha", project_name: "Alpha", is_registered: true, summary: { dirty_count: 2, active_sessions_count: 1, branch_count: 2, active_branch: "main", short_sha: "abc1234" } },
    { project_id: "beta", project_name: "Beta", is_registered: true, summary: { unborn: true, branch_count: 0, dirty_count: 0 } },
  ] });
  V9.state.soloProject = ""; await V9.GitView.init(elems.v9GitHost); V9.GitData.fetchRepos = origFetch;
  V9.GitInspector.renderInspector(elems.v9GitInspHost, {
    selection: { kind: "commit", id: "abc1234", branch_name: "main", branch: { name: "main", sessions: [] },
      node: { sha: "abc1234", short_sha: "abc1234", subject: "Wave 3B", attribution: { conversation_id: "sess-12345678", effort: { steps: 120, context_budget: { rollover_seam_steps: 700, pct: 17 }, tokens: 5000, tool_calls: 9, quota_pool_split: { google_pct: 55, partner_pct: 30, hosted_pct: 15 } } } } },
    model: { rollover_seam_steps: 700, status: {} }, commitFiles: [{ path: "web/v9/v9_pool_popover.js", status: "modified", added: 8, deleted: 3 }],
    diffScope: "commit", diff: { diff_text: "@@ -1 +1 @@\n+ok\n", files: [{ path: "web/v9/v9_pool_popover.js" }] },
    timelineOpen: false, onToggleTimeline: () => {},
  });
  const gModel = {
    repo_id: "alpha", branches: [{ name: "main", lane: 0 }, { name: "feat/x", lane: 1 }],
    worktrees: [{ worktree_id: "wt_main", branch: "main", is_main: true, dirty_count: 2 }, { worktree_id: "wt_feat", branch: "feat/x", is_main: false, dirty_count: 1 }],
    uncommitted_nodes: [{ node_id: "wt_tip:wt_main", worktree_id: "wt_main", branch: "main", lane: 0, is_working_tip: true, is_dirty: true, dirty_count: 2, parents: ["abc1234"] }],
    commits: [{ sha: "abc1234", short_sha: "abc1234", branch: "main", lane: 0, subject: "Wave 3B", parents: [] }],
  };
  V9.GitRail.renderRailAndDrawer({ drawerHost }, { model: gModel }); V9.GitGraph.renderGraph(graphHost, gModel, {});
  const textOf = (el) => el.innerHTML || el.textContent || "";
  console.log(JSON.stringify({
    homePill, scopedPill, popOpenHtml, popWasOpen, sibsClosed, jumpCalls, popClosedAfterJump,
    homeKpiHtml, coolKpiHtml, pvOverHtml, pvOkHtml, pacerBarHtml,
    gitHtml: [textOf(elems.v9GitHost), textOf(elems.v9GitInspHost), textOf(drawerHost), textOf(graphHost)].join("\n"),
  }));
})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });
"""
    return _run_wave3_vm(tmp_path, "wave3b_vm_probe.js", body)


def test_v540_wave3b_calm_pool_popover_and_everyday_wording(tmp_path: Path) -> None:
    """Verify calm monochrome topbar pool popover, parity KPIs, and everyday Git/Analytics copy."""
    res = _run_wave3b_vm_probe(tmp_path)
    for pill in (res["homePill"], res["scopedPill"]):
        assert not pill["hidden"] and "Gemini 96% \u00b7 Partner 100% \u00b7 API Cap" in pill["aria"]
        assert "v9-pool-cap-dot" in pill["html"] and pill["ideState"] == "nominal" and pill["tone"] is None
    assert res["popWasOpen"] and res["sibsClosed"] and res["jumpCalls"] == 1 and res["popClosedAfterJump"]
    pop_html = res["popOpenHtml"]
    for s in ("Gemini IDE", "Partner IDE", "Metered Gemini API", "Recent IDE Rate Limit", "5h reset in ", "Resets Jan 1"):
        assert s in pop_html
    assert "Gemini 96% \u00b7 Partner 100%" in res["homeKpiHtml"] and "API Cap" in res["homeKpiHtml"] and ">OK<" not in res["homeKpiHtml"]
    assert "Gemini 96% \u00b7 Partner 100%" in res["coolKpiHtml"] and "Cooldown" in res["coolKpiHtml"]
    assert "Steps and Tools" in res["homeKpiHtml"] and "Tokens and Cache" in res["homeKpiHtml"]
    assert "Project Throughput" in res["pvOverHtml"] and "Tokens and Cache" in res["pvOverHtml"]
    pb = res["pacerBarHtml"]
    assert "Gemini Pool" in pb and "Partner Pool" in pb and "Metered API" in pb
    assert "%" not in pb and "$" not in pb and "API Cap resets" not in pb
    assert pb.index("Gemini Pool") < pb.index("Partner Pool") < pb.index("Metered API")

    pv_all = res["pvOverHtml"] + "\n" + res["pvOkHtml"]
    for s in ("700+ Steps", "New chat suggested", "Project Throughput", "Context ", "Project", "Global", "project", "global tools"):
        assert s in pv_all
    for bad in ("Over Seam", "Rollover due", "WS", "Glb"):
        assert bad not in pv_all

    gh = res["gitHtml"]
    for s in ("uncommitted", "with local changes", "No commits yet", "worktree", "main worktree", "Timeline (", "Context ", "Gemini ", "Partner "):
        assert s in gh
    for bad in (" dirty", "active/dirty", "unborn", "Tier 1", "Tier 2", "Tier 3", "ctx "):
        assert bad not in gh


