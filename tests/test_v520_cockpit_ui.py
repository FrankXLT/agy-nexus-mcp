#!/usr/bin/env python3
"""tests/test_v520_cockpit_ui.py — v5.2.0 Wave 1 Unified Scope Cockpit DOM & JS VM Contracts."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"
PICTOGRAPH_RE = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
VM_FILES = [
    "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
    "v9_demo_adapter.js", "v9_projects_modal.js", "v9_pool_popover.js", "v9_cockpit_nav.js", "v9_handoff_drawer.js", "v9_handoffs_view.js", "v9_budget_limits.js",
]
WAVE2_VM_FILES = [
    "v9_table_sort.js", "v9_spark_bars.js", "v9_caliper_bars.js", "v9_billing_math.js", "v9_billing_client.js",
    "v9_pacer_math.js", "v9_quota_cards.js", "v9_project_view.js", "v9_analytics.js", "v9_markdown.js", "v9_workspace.js",
]

_NODE_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, clipWrites = [];
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
const unescHtml = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID_TAGS = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","polygon"]);
function matchOne(n, sel) {
  if (!n || !sel || n.nodeType !== 1) return false;
  if (/^[a-z0-9_-]+$/i.test(sel)) return n.tagName === sel.toUpperCase();
  if (sel.startsWith("#")) return n.id === sel.slice(1);
  if (sel.startsWith(".")) return n.classList.contains(sel.slice(1));
  const m = /^([a-z0-9_-]+)?\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(sel);
  if (!m || (m[1] && n.tagName !== m[1].toUpperCase())) return false;
  return m[3] !== undefined ? n.getAttribute(m[2]) === m[3] : (m[2] === "open" ? Boolean(n.open || n.getAttribute("open") !== null) : n.getAttribute(m[2]) !== null);
}
const matchesSel = (n, s) => splitSel(s).some((part) => matchOne(n, part));
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function parseHtmlFragment(html) {
  const root = { children: [] }, stack = [root], re = /<\/?([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g;
  let m;
  while ((m = re.exec(html))) {
    if (m[3] !== undefined) { stack[stack.length - 1].children.push({ nodeType: 3, textContent: unescHtml(m[3]), children: [] }); continue; }
    const raw = m[0], tag = m[1].toLowerCase(), attrStr = m[2] || "";
    if (raw.startsWith("</")) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; } continue; }
    const el = mkEl(tag, ""), are = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g;
    let am;
    while ((am = are.exec(attrStr))) { if (am[1] !== "/") el.setAttribute(am[1], unescHtml(am[2] ?? am[3] ?? am[4] ?? "")); }
    const par = stack[stack.length - 1];
    if (par.appendChild) par.appendChild(el); else par.children.push(el);
    if (!VOID_TAGS.has(tag) && !attrStr.trim().endsWith("/")) stack.push(el);
  }
  return root.children;
}
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), id: id || "", parentElement: null, children: [], _ev: ev,
    style: {}, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false, _text: "", _html: "",
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get options() { return this.children.filter((c) => c.tagName === "OPTION"); },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); },
    set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    get innerHTML() { return this._html; },
    set innerHTML(v) {
      this._html = String(v ?? ""); this._text = "";
      this.children = !this._html ? [] : (this._html.includes("<") ? parseHtmlFragment(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]);
      this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; });
    },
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
    removeAttribute(k) { delete attrs[k]; if (k === "open") node.open = false; if (k === "hidden") node.hidden = false; if (k === "disabled") node.disabled = false; },
    appendChild(c) { if (!c) return c; if (c.nodeType === 11) { c.children.forEach((k) => node.appendChild(k)); c.children = []; return c; } c.parentElement = node; node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    replaceChildren(...a) { node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    dispatchEvent(e) {
      let stop = false, cur = node;
      const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {});
      while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; }
    },
    click() { node.dispatchEvent({ type: "click", target: node }); },
    showModal() { node.open = true; attrs.open = ""; }, close() { node.open = false; delete attrs.open; },
    focus() { ctx.document.activeElement = node; }, select() {}, scrollIntoView() {},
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
  createDocumentFragment: () => ({ nodeType: 11, children: [], appendChild(c) { if (c) this.children.push(c); return c; } }),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener: (t, fn) => { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener: () => {},
  dispatchEvent: (e) => { const o = Object.assign({ target: document.activeElement || body, preventDefault() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise,
  DOMParser: class { parseFromString(html) { return { body: { querySelectorAll: () => [], innerHTML: html } }; } },
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; }, getComputedStyle: () => ({ getPropertyValue: () => "" }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async (t) => { clipWrites.push(String(t)); return true; } } },
  innerWidth: 1440, innerHeight: 900, location: { search: "?demo=1", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document,
  addEventListener: (t, fn) => { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener: () => {},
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
[
  "v9KpiGrid", "v9ScopedPacerBar", "v9ScopedPacerHost", "v9LiveQuotaCard", "v9EfficiencyCard", "v9ModelTableBody",
  "v9SubagentTableBody", "v9ProjTableWrap", "v9WireClientHost", "v9HealthBody", "v9PeriodTriggerLabel", "v9PeriodPickerBtn",
  "v9HeatHeading", "v9HeatHost", "v9HeatSummary", "v9ModelCadenceTag", "v9SubCadenceTag", "v9ProjPlotTitle", "v9ProjPlotLabel",
  "v9ProjCadenceTag", "v9ErrorsCard", "v9ProjSessionCtrl", "v9BillingKpiGrid", "v9BillingSecondaryPair", "v9BillingCard",
  "v9BillingBody", "v9BillingSub", "v9BillingFoot", "v9ApiBudgetCard", "v9ApiBudgetBody", "v9ApiBudgetSub", "v9ApiBudgetFoot",
  "v9ClientBillingHost", "v9HandoffsHost", "v9Toast",
].forEach((id) => seed("div", id));
seed("button", "v9ScopedPacerToggleBtn", elems.v9ScopedPacerBar, { "aria-expanded": "false" });
seed("select", "v9AnalyticsSessionSelect", elems.v9ProjSessionCtrl);
const docsV = seed("section", "v9DocsView");
["v9DocsScopeSub", "v9DocsSessionCtrl", "v9DocsSubbar", "v9DocsHomeRollup", "v9WsWorkbench", "v9WsSplit", "v9DocPane", "v9DocContent", "v9DocMeta", "v9GalPane", "v9GalGrid"].forEach((id) => seed("div", id, docsV));
seed("select", "v9DocsSessionSelect", elems.v9DocsSessionCtrl);
const subTabs = seed("div", "v9DocsSubTabs", elems.v9DocsSubbar);
["tasks", "plan", "handoff", "workflows", "captures"].forEach((p) => { const b = seed("button", "", subTabs, { role: "tab", "data-v9-doc-pill": p }); if (p === "plan") { b.classList.add("hidden"); b.hidden = true; } });
seed("input", "v9SplitWithCapturesChk", elems.v9DocsSubbar, { type: "checkbox" }).checked = true;
["v9CopySessBtn", "v9OpenCapturesBtn", "v9DocRawBtn", "v9DocPrintBtn"].forEach((id) => seed("button", id, elems.v9DocsSubbar));
seed("span", "v9CapturesBtnCount", elems.v9OpenCapturesBtn);
const cdlg = seed("dialog", "v9CapturesDialog"); seed("div", "v9CapturesDialogBody", cdlg); seed("h2", "v9CapturesTitle", cdlg); seed("button", "v9CapturesCloseBtn", cdlg);
const bdlg = seed("dialog", "v9BudgetLimitsDialog"), bform = seed("form", "v9BudgetLimitsForm", bdlg);
["v9Limit5hInput", "v9Limit7dInput"].forEach((id) => seed("input", id, bform));
seed("div", "v9BudgetLimitsError", bform); seed("button", "v9BudgetLimitsSaveBtn", bform);
seed("button", "v9BudgetLimitsCloseBtn", bdlg); seed("button", "v9BudgetLimitsCancelBtn", bdlg);
"""


class _DomTreeBuilder(HTMLParser):
    """Build a lightweight HTML node tree for structural containment assertions."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: dict[str, Any] = {"tag": "__root__", "attrs": {}, "children": [], "text": [], "parent": None}
        self._stack: list[dict[str, Any]] = [self.root]
        self._void = {"meta", "link", "input", "br", "hr", "img"}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = {"tag": tag.lower(), "attrs": {k: (v or "") for k, v in attrs}, "children": [], "text": [], "parent": self._stack[-1]}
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


def _parse_html(html_text: str) -> dict[str, Any]:
    parser = _DomTreeBuilder(); parser.feed(html_text); parser.close()
    return parser.root


def _walk_nodes(node: dict[str, Any]) -> list[dict[str, Any]]:
    out = [node]
    for child in node["children"]:
        out.extend(_walk_nodes(child))
    return out


def _node_text(node: dict[str, Any]) -> str:
    return "".join("".join(n.get("text", [])) for n in _walk_nodes(node)).strip()


def _find_by_id(root: dict[str, Any], elem_id: str) -> dict[str, Any]:
    for n in _walk_nodes(root):
        if n["attrs"].get("id") == elem_id:
            return n
    raise AssertionError(f"Missing element #{elem_id}")


def _descendant_ids(node: dict[str, Any]) -> set[str]:
    return {n["attrs"]["id"] for n in _walk_nodes(node) if "id" in n["attrs"]}


def _run_cockpit_vm(tmp_path: Path, name: str, test_body: str, extra_files: list[str] | None = None) -> dict[str, Any]:
    """Execute a Node VM behavioral probe against DEMO_SNAPSHOT + cockpit modules."""
    load_paths = [str(WEB_DIR / "demo_snapshot.js"), *[str(V9_DIR / f) for f in [*VM_FILES, *(extra_files or [])]]]
    script = (
        _NODE_HARNESS
        + f"\n{json.dumps(load_paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9; V9.state.demoMode = true;\n"
        + "V9.state.bundle = V9.DemoAdapter.getDemoStatsBundle('month', 'to_date', 0);\n"
        + "V9.state.wsTree = V9.DemoAdapter.getDemoWorkspaceTree();\n" + test_body
    )
    probe = tmp_path / name; probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v520_static_bundle_and_line_budgets() -> None:
    """Verify web/v9/index.html == web/index.html, <=500L caps, 0 !important, 0 pictographs, and node --check."""
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    root_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert v9_html == root_html
    assert len(v9_html.splitlines()) <= 500

    js_files = sorted(V9_DIR.glob("*.js"))
    css_files = sorted(V9_DIR.glob("*.css"))
    assert js_files and css_files
    assert (V9_DIR / "v9_billing_client.js") in js_files
    assert (V9_DIR / "v9_billing_client.css") in css_files
    for path in js_files + css_files:
        text = path.read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 500, f"{path.name} exceeds 500 lines"
        assert not PICTOGRAPH_RE.search(text), f"Forbidden pictograph/emoji in {path.name}"
        if path.suffix == ".css":
            assert "!important" not in text, f"!important found in {path.name}"

    check_js = (
        "const { execFileSync } = require('child_process');"
        f"for (const f of {json.dumps([str(p) for p in js_files])}) execFileSync(process.execPath, ['--check', f]);"
    )
    proc = subprocess.run(["node", "-e", check_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_v520_cockpit_dom_hierarchy_contracts() -> None:
    """Verify Row 1 topbar, Row 2 bar, N4 bottom nav, Billing view, and single-subbar Docs view in web/v9/index.html."""
    tree = _parse_html((V9_DIR / "index.html").read_text(encoding="utf-8"))
    cockpit_css = (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8")
    assert "block-size: 46px" in cockpit_css and "block-size: 38px" in cockpit_css

    topbar_ids = _descendant_ids(_find_by_id(tree, "v9Topbar"))
    assert {"v9ProjectPickerBtn", "v9ClearProjectBtn", "v9PoolJumpBtn", "v9LaunchCardBtn", "v9NoticeBtn", "v9ProfileBtn"} <= topbar_ids
    for forbidden_id in ("v9HomeScopeBtn", "v9CrumbSep", "v9PeriodPickerBtn", "v9MetricGroup", "v9AnalyticsSessionSelect", "v9DocsSessionSelect", "v9AboutBtn", "v9SettingsBtn", "v9LockBtn"):
        assert forbidden_id not in topbar_ids
    profile_drawer_ids = _descendant_ids(_find_by_id(tree, "v9ProfileDrawer"))
    assert {"v9DrawerNavTabs", "v9OverlaySectionPicker", "v9SettingsPanelAppearance", "v9SettingsPanelSecurity", "v9SettingsPanelNotifications", "v9SettingsPanelBudget", "v9SettingsPriceBookBtn", "v9AboutHealthSection", "v9HealthDrawer", "v9HealthBody", "v9HealthSummary", "v9HealthDrawerTitle", "v9LockBtn", "v9DrawerNewsfeedSlot", "v9DrawerIssueSlot"} <= profile_drawer_ids

    row2 = _find_by_id(tree, "v9Row2Bar")
    tab_nodes = [n for n in _walk_nodes(_find_by_id(row2, "v9CockpitTabs")) if "data-cockpit-tab" in n["attrs"]]
    assert [n["attrs"].get("id") for n in tab_nodes] == ["v9TabAnalytics", "v9TabBilling", "v9TabHandoffs", "v9TabRelays", "v9TabDocs", "v9TabGit"]
    assert tab_nodes[0]["attrs"].get("aria-selected") == "true" and _node_text(_find_by_id(row2, "v9TabBilling")) == "Billing Metrics"
    assert {"v9PeriodControlGroup", "v9MetricGroup", "v9Row2ContextPill", "v9OpenUploadBtn", "v9Row2RepoLink"} <= _descendant_ids(row2)
    assert [n["attrs"].get("data-v9-metric") for n in _walk_nodes(_find_by_id(row2, "v9MetricGroup")) if "data-v9-metric" in n["attrs"]] == ["steps", "tokens"]
    assert [n["attrs"].get("data-cockpit-tab") for n in _walk_nodes(_find_by_id(tree, "v9MobileBottomNav")) if "data-cockpit-tab" in n["attrs"]] == ["analytics", "billing", "handoffs", "relays", "docs", "git"]

    analytics_view = _find_by_id(tree, "v9AnalyticsView")
    assert {"v9LiveQuotaCard", "v9ScopedPacerBar", "v9WireCard", "v9ErrorsCard"} <= _descendant_ids(analytics_view)
    assert "v9HealthDrawer" not in _descendant_ids(analytics_view)
    assert "v9AnalyticsSessionSelect" in _descendant_ids(_find_by_id(analytics_view, "v9ProjSessionCtrl"))
    model_ths = [n for n in _walk_nodes(_find_by_id(analytics_view, "v9ModelTableHead")) if n["tag"] == "th"]
    assert len(model_ths) == 4 and [n["attrs"].get("data-col") for n in model_ths] == ["model", "share", "calls", "tokens"]

    billing_view = _find_by_id(tree, "v9BillingView")
    assert {"v9BillingKpiGrid", "v9BillingSecondaryPair", "v9ClientBillingHost"} <= _descendant_ids(billing_view)
    assert "v9BillingCard" in _descendant_ids(_find_by_id(billing_view, "v9BillingSecondaryPair"))
    assert "v9ApiBudgetCard" not in _descendant_ids(tree)

    docs_view = _find_by_id(tree, "v9DocsView")
    docs_ids = _descendant_ids(docs_view)
    assert {"v9DocsSubbar", "v9DocsSubTabs"} <= docs_ids
    assert [n["attrs"].get("data-v9-doc-pill") for n in _walk_nodes(_find_by_id(docs_view, "v9DocsSubTabs")) if "data-v9-doc-pill" in n["attrs"]] == ["tasks", "plan", "handoff", "workflows", "captures"]
    assert "v9DocTabs" not in docs_ids and "v9DocTabs" not in _descendant_ids(tree)
    assert not any("v9-doc-hdr" in n["attrs"].get("class", "").split() for n in _walk_nodes(docs_view))
    assert "v9DocsSessionSelect" in _descendant_ids(_find_by_id(docs_view, "v9DocsSessionCtrl"))

    handoffs_ids, relays_ids = _descendant_ids(_find_by_id(tree, "v9HandoffsView")), _descendant_ids(_find_by_id(tree, "v9RelaysView"))
    for bad in ("v9AnalyticsSessionSelect", "v9DocsSessionSelect"):
        assert bad not in handoffs_ids and bad not in relays_ids


def test_v520_projects_modal_collect_shortcut_and_filter(tmp_path: Path) -> None:
    """Verify collectProjects fields, Ctrl+K vs editable guard, and search filtering."""
    body = r"""
V9.CockpitNav.bindEvents({});
const projects = V9.ProjectsModal.collectProjects(V9.state.bundle, V9.state.wsTree, V9.state.notesData);
const agy = projects.find((p) => /agy-nexus-mcp|agy nexus/i.test(p.project_name || p.project_id));
const priv = projects.find((p) => !p.repo_provider && p.project_id !== agy.project_id);
const inp = document.createElement("input"), ta = document.createElement("textarea");
document.body.appendChild(inp); document.body.appendChild(ta);
inp.focus(); document.dispatchEvent({ type: "keydown", key: "k", target: inp });
const openAfterInput = Boolean(elems.v9ProjectsDialog.open);
ta.focus(); document.dispatchEvent({ type: "keydown", key: "k", target: ta });
const openAfterTextarea = Boolean(elems.v9ProjectsDialog.open);
document.body.focus(); document.dispatchEvent({ type: "keydown", key: "k", ctrlKey: true, target: document.body });
const openAfterCtrlK = Boolean(elems.v9ProjectsDialog.open);
const allRows = elems.v9ProjectsList.children.map((r) => r.getAttribute("data-proj-pick"));
elems.v9ProjectsSearchInput.value = "agy nexus"; elems.v9ProjectsSearchInput.dispatchEvent({ type: "input" });
const filteredRows = elems.v9ProjectsList.children.map((r) => r.getAttribute("data-proj-pick"));
console.log(JSON.stringify({ projCount: projects.length, agy, priv, openAfterInput, openAfterTextarea, openAfterCtrlK, allRowsCount: allRows.length, filteredRows }));
"""
    out = _run_cockpit_vm(tmp_path, "v520_projects_modal.cjs", body)
    assert out["projCount"] >= 10
    assert {"repo_provider", "active_staged_handoffs", "unread_relays", "capture_count"} <= set(out["agy"])
    assert out["agy"]["repo_provider"] == "github" and out["priv"]["repo_provider"] == "" and out["priv"]["repo_url"] == ""
    assert not out["openAfterInput"] and not out["openAfterTextarea"] and out["openAfterCtrlK"]
    assert len(out["filteredRows"]) < out["allRowsCount"] and out["agy"]["project_id"] in out["filteredRows"]


def test_v520_project_scope_repo_link_and_home_return(tmp_path: Path) -> None:
    """Verify selecting agy-nexus-mcp keeps Billing tab visible, jumpToQuotaPacers when scoped, private repo redaction, and Home return."""
    body = r"""
V9.CockpitNav.bindEvents({}); V9.CockpitNav.syncChrome({ view: "billing" });
const projects = V9.ProjectsModal.collectProjects(V9.state.bundle, V9.state.wsTree, V9.state.notesData);
const agy = projects.find((p) => /agy-nexus-mcp|agy nexus/i.test(p.project_name || p.project_id));
const priv = projects.find((p) => !p.repo_provider && p.project_id !== agy.project_id);
V9.ProjectsModal.open();
const agyRow = elems.v9ProjectsList.children.find((r) => r.getAttribute("data-proj-pick") === agy.project_id);
agyRow.dispatchEvent({ type: "click", target: agyRow });
const afterAgy = {
  soloProject: V9.state.soloProject, dlgOpen: Boolean(elems.v9ProjectsDialog.open),
  repoHref: elems.v9Row2RepoLink.getAttribute("href"), repoHidden: elems.v9Row2RepoLink.classList.contains("hidden"),
  tabBillingHidden: elems.v9TabBilling.classList.contains("hidden") || Boolean(elems.v9TabBilling.hidden),
  tabBillingDisabled: Boolean(elems.v9TabBilling.disabled), poolPillHidden: elems.v9PoolJumpBtn.classList.contains("hidden"),
};
elems.v9LiveQuotaCard.classList.add("hidden"); elems.v9ScopedPacerToggleBtn.setAttribute("aria-expanded", "false");
const pacerView = V9.CockpitNav.jumpToQuotaPacers();
const afterPacerJump = { pacerView, soloProject: V9.state.soloProject, cockpitView: V9.state.cockpitView, lqHidden: elems.v9LiveQuotaCard.classList.contains("hidden"), toggleExp: elems.v9ScopedPacerToggleBtn.getAttribute("aria-expanded") };
[...(V9.state.bundle.project_hierarchy?.top_projects || []), ...(V9.state.wsTree?.projects || [])]
  .filter((p) => p && p.project_id === priv.project_id).forEach((p) => { p.repo_provider = "gitlab"; p.repo_url = "https://gitlab.internal.lan/team/secret-ingestor.git"; });
V9.CockpitNav.selectProjectScope(priv.project_id);
const afterPriv = { repoHidden: elems.v9Row2RepoLink.classList.contains("hidden"), repoHref: elems.v9Row2RepoLink.getAttribute("href") };
elems.v9ClearProjectBtn.click();
const afterClearPid = V9.state.soloProject, billView = V9.CockpitNav.selectView("billing");
const afterHomeBilling = { billView, soloProject: V9.state.soloProject, cockpitView: V9.state.cockpitView, tabBillingHidden: elems.v9TabBilling.classList.contains("hidden") || Boolean(elems.v9TabBilling.hidden), tabBillingSelected: elems.v9TabBilling.getAttribute("aria-selected"), poolPillHidden: elems.v9PoolJumpBtn.classList.contains("hidden") };
console.log(JSON.stringify({ agyId: agy.project_id, afterAgy, afterPacerJump, afterPriv, afterClearPid, afterHomeBilling }));
"""
    out = _run_cockpit_vm(tmp_path, "v520_project_scope.cjs", body)
    assert out["afterAgy"] == {"soloProject": out["agyId"], "dlgOpen": False, "repoHref": "https://github.com/FrankXLT/agy-nexus-mcp", "repoHidden": False, "tabBillingHidden": False, "tabBillingDisabled": False, "poolPillHidden": False}
    assert out["afterPacerJump"] == {"pacerView": "analytics", "soloProject": out["agyId"], "cockpitView": "analytics", "lqHidden": False, "toggleExp": "true"}
    assert out["afterPriv"] == {"repoHidden": True, "repoHref": None}
    assert out["afterClearPid"] == ""
    assert out["afterHomeBilling"] == {"billView": "billing", "soloProject": "", "cockpitView": "billing", "tabBillingHidden": False, "tabBillingSelected": "true", "poolPillHidden": False}


def test_v520_home_only_pools_clamping_budget_render_and_viewport_nav(tmp_path: Path) -> None:
    """Verify pools->billing normalization, Period/Metric Row 2 visibility, V9.ApiBudget.render USD cards, and 390px N4 vs 1440px R2."""
    body = r"""
V9.CockpitNav.bindEvents({});
const normPoolsScoped = V9.CockpitNav.normalizeCockpitView("pools", true), normBillingScoped = V9.CockpitNav.normalizeCockpitView("billing", true);
const normPoolsHome = V9.CockpitNav.normalizeCockpitView("pools", false), wsNormPools = V9.WorkspacesState.normalizeCockpitView("pools", "", true, "");
const visState = (pid, v) => { V9.state.soloProject = pid; V9.CockpitNav.syncChrome({ view: v }); return { periodHidden: elems.v9PeriodControlGroup.classList.contains("hidden"), metricHidden: elems.v9MetricGroup.classList.contains("hidden") }; };
const agy = V9.ProjectsModal.collectProjects(V9.state.bundle, V9.state.wsTree, V9.state.notesData)[0];
const chromeVis = { homeAnalytics: visState("", "analytics"), homeBilling: visState("", "billing"), homeDocs: visState("", "docs"), scopedAnalytics: visState(agy.project_id, "analytics"), scopedBilling: visState(agy.project_id, "billing") };
V9.ApiBudget.render(V9.state.bundle);
const budgetHtml = elems.v9ApiBudgetBody.innerHTML, budgetSub = elems.v9ApiBudgetSub.innerHTML;
ctx.innerWidth = 390; ctx.dispatchEvent({ type: "resize" }); const nav390 = document.documentElement.getAttribute("data-effective-nav");
ctx.innerWidth = 1440; ctx.dispatchEvent({ type: "resize" }); const nav1440 = document.documentElement.getAttribute("data-effective-nav");
console.log(JSON.stringify({ normPoolsScoped, normBillingScoped, normPoolsHome, wsNormPools, chromeVis, budgetHtml, budgetSub, nav390, nav1440 }));
"""
    out = _run_cockpit_vm(tmp_path, "v520_clamping_budget_nav.cjs", body)
    assert out["normPoolsScoped"] == "billing" and out["normBillingScoped"] == "billing" and out["normPoolsHome"] == "billing" and out["wsNormPools"] == "billing"
    assert out["chromeVis"] == {
        "homeAnalytics": {"periodHidden": False, "metricHidden": False}, "homeBilling": {"periodHidden": False, "metricHidden": True},
        "homeDocs": {"periodHidden": True, "metricHidden": True}, "scopedAnalytics": {"periodHidden": False, "metricHidden": False}, "scopedBilling": {"periodHidden": False, "metricHidden": True},
    }
    assert "5h Window" in out["budgetHtml"] and "7d Weekly" in out["budgetHtml"] and 'role="progressbar"' in out["budgetHtml"] and 'id="v9ApiEditLimitsBtn"' in out["budgetHtml"]
    assert "$" in out["budgetHtml"] and "$" in out["budgetSub"] and out["nav390"] == "n4" and out["nav1440"] == "r2"


def test_v520_handoffs_view_history_filter_and_copy_prompt(tmp_path: Path) -> None:
    """Verify HandoffsView hides COMPLETED by default, reveals on #v9HandoffsHistoryChk, filters, and copies prompt."""
    body = r"""
(async () => {
  const host = elems.v9HandoffsHost; V9.state.soloProject = ""; V9.HandoffsView.render(host);
  const cardsDefault = host.querySelectorAll(".v9-ho-row").map((c) => ({ id: c.getAttribute("data-handoff-id"), status: c.getAttribute("data-status") }));
  const chk = elems.v9HandoffsHistoryChk; chk.checked = true; chk.dispatchEvent({ type: "change" });
  const cardsHistory = host.querySelectorAll(".v9-ho-row").map((c) => ({ id: c.getAttribute("data-handoff-id"), status: c.getAttribute("data-status") }));
  const rawMap = new Map();
  for (const t of (V9.state.wsTree.queue.tickets || [])) rawMap.set(t.handoff_id, t);
  for (const p of (V9.state.wsTree.projects || [])) {
    for (const t of (p.staged_handoffs || [])) {
      if (!rawMap.has(t.handoff_id)) rawMap.set(t.handoff_id, Object.assign({ project_id: p.project_id, project_name: p.project_name, repo_slug: p.repo_slug || p.slug || "" }, t));
    }
  }
  const allTickets = Array.from(rawMap.values());
  const projs = V9.ProjectsModal.collectProjects();
  const activeProj = projs.find((p) => (V9.state.wsTree.projects.find((wp) => wp.project_id === p.project_id)?.staged_handoffs || []).some((t) => t.status !== "COMPLETED" && t.status !== "SUPERSEDED"));
  const mixProj = projs.find((p) => {
    const hs = (V9.state.wsTree.projects.find((wp) => wp.project_id === p.project_id)?.staged_handoffs || []);
    return hs.some((t) => t.status === "COMPLETED") && hs.length >= 2;
  });
  const filteredActive = V9.HandoffsView.filterTickets(allTickets, { soloProject: activeProj.project_id, showHistory: false }).map((t) => ({ id: t.handoff_id, status: t.status }));
  const filteredMixActive = V9.HandoffsView.filterTickets(allTickets, { soloProject: mixProj.project_id, showHistory: false }).map((t) => ({ id: t.handoff_id, status: t.status }));
  const filteredMixHistory = V9.HandoffsView.filterTickets(allTickets, { soloProject: mixProj.project_id, showHistory: true }).map((t) => t.handoff_id);
  const mixSlug = (V9.state.wsTree.projects.find((wp) => wp.project_id === mixProj.project_id)?.staged_handoffs || [])[0].handoff_id.replace(/-\d+$/, "-");
  const actSlug = (V9.state.wsTree.projects.find((wp) => wp.project_id === activeProj.project_id)?.staged_handoffs || [])[0].handoff_id.replace(/-\d+$/, "-");
  host.querySelector(".v9-ho-row").click();
  const drawer = document.getElementById("v9HandoffDrawer");
  const drawerOpen = Boolean(drawer && !drawer.hidden && drawer.classList.contains("is-open"));
  const copyPromptBtn = drawer ? (drawer.querySelector('[data-handoff-action="copy-prompt"]') || drawer.querySelectorAll("button").find((b) => b.textContent === "Copy Run Prompt")) : null;
  copyPromptBtn.click();
  await new Promise((r) => setTimeout(r, 0));
  console.log(JSON.stringify({ cardsDefault, cardsHistory, actSlug, mixSlug, filteredActive, filteredMixActive, filteredMixHistory, drawerOpen, clipWrites, toast: elems.v9Toast.textContent }));
})();
"""
    out = _run_cockpit_vm(tmp_path, "v520_handoffs_view.cjs", body)
    assert out["cardsDefault"] and all(c["status"] not in {"COMPLETED", "SUPERSEDED"} for c in out["cardsDefault"])
    assert any(c["status"] == "COMPLETED" for c in out["cardsHistory"]) and len(out["cardsHistory"]) > len(out["cardsDefault"])
    assert out["filteredActive"] and all(t["id"].startswith(out["actSlug"]) and t["status"] not in {"COMPLETED", "SUPERSEDED"} for t in out["filteredActive"])
    assert all(t["status"] not in {"COMPLETED", "SUPERSEDED"} and t["id"].startswith(out["mixSlug"]) for t in out["filteredMixActive"])
    assert out["filteredMixHistory"] and len(out["filteredMixHistory"]) > len(out["filteredMixActive"]) and all(tid.startswith(out["mixSlug"]) for tid in out["filteredMixHistory"])
    assert out["drawerOpen"] and len(out["clipWrites"]) == 1 and out["clipWrites"][0].startswith("Continue handoff ") and out["toast"] == "Copied run prompt"


def test_v520_wave2_billing_client_and_analytics_split(tmp_path: Path) -> None:
    """Verify Home & Scoped BillingClient KPIs, row click scoping, and Analytics KPI Card 3 split."""
    body = r"""
(async () => {
  V9.CockpitNav.bindEvents({}); V9.CockpitNav.selectView("billing"); V9.Analytics.renderKpiCards(V9.state.bundle);
  const homeAnalyticsKpi = elems.v9KpiGrid.textContent, homeCard3 = elems.v9KpiGrid.querySelector('[data-tile="headroom"]')?.textContent || "";
  let scopeCalls = [];
  V9.BillingClient.render(V9.state.bundle, { onSelectProject: (pid, opts) => { scopeCalls.push({ pid, view: opts?.view || opts }); V9.CockpitNav.selectProjectScope(pid, { view: "billing" }); } });
  const homeBillKpis = elems.v9BillingKpiGrid.textContent, homeSecHidden = Boolean(elems.v9BillingSecondaryPair.hidden || elems.v9BillingSecondaryPair.classList.contains("hidden"));
  const govCard = elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="api_gov"]');
  const tile4Gov = {
    hasApiGov: Boolean(govCard),
    hasBurnKey: Boolean(elems.v9BillingKpiGrid.querySelector('[data-billing-kpi="burn"]')),
    hasGovBars: Boolean(govCard && govCard.querySelector(".v9-api-gov-bars")),
    bars: govCard ? govCard.querySelectorAll('[role="progressbar"]').map((b) => b.getAttribute("aria-label")) : [],
    hasPriceBtn: Boolean(govCard && govCard.querySelector("#v9ApiPriceBookBtn")),
    hasEditBtn: Boolean(elems.v9BillingKpiGrid.querySelector("#v9ApiEditLimitsBtn")),
  };
  const firstRow = elems.v9ClientBillingHost.querySelector("tr[data-bill-pid]"), pickedPid = firstRow.getAttribute("data-bill-pid");
  firstRow.click();
  const scopedBundle = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, pickedPid);
  V9.Analytics.renderKpiCards(scopedBundle);
  const scopedAnalyticsKpi = elems.v9KpiGrid.textContent, scopedCard3 = elems.v9KpiGrid.querySelector('[data-tile="session_health"]')?.textContent || "";
  V9.BillingClient.render(scopedBundle);
  const scopedBillKpis = elems.v9BillingKpiGrid.textContent, scopedHostTxt = elems.v9ClientBillingHost.textContent;
  const scopedSecHidden = Boolean(elems.v9BillingSecondaryPair.hidden || elems.v9BillingSecondaryPair.classList.contains("hidden"));
  const hasCopySummaryBtn = Boolean(elems.v9CopyClientSummaryBtn || elems.v9ClientBillingHost.querySelector("#v9CopyClientSummaryBtn"));
  console.log(JSON.stringify({ homeAnalyticsKpi, homeCard3, scopedAnalyticsKpi, scopedCard3, homeBillKpis, tile4Gov, homeSecHidden, scopeCalls, afterClickView: V9.state.cockpitView, afterClickPid: V9.state.soloProject, scopedBillKpis, scopedHostTxt, scopedSecHidden, hasCopySummaryBtn }));
})();
"""
    out = _run_cockpit_vm(tmp_path, "v520_wave2_billing_client.cjs", body, extra_files=WAVE2_VM_FILES)
    for lbl in ("Market Value", "Actual Spend", "Net Savings", "Metered API"):
        assert lbl in out["homeBillKpis"]
    assert "Metered API Burn" not in out["homeBillKpis"]
    assert out["tile4Gov"] == {"hasApiGov": True, "hasBurnKey": False, "hasGovBars": False, "bars": [], "hasPriceBtn": False, "hasEditBtn": False}
    assert not out["homeSecHidden"] and len(out["scopeCalls"]) == 1 and out["afterClickView"] == "billing" and out["afterClickPid"] == out["scopeCalls"][0]["pid"]
    assert out["scopedSecHidden"]
    assert "Project Market Value" in out["scopedBillKpis"]
    for forbidden_lbl in ("Project Unit Economics", "True Allocated Project Cost", "Prompt Cache Savings", "Project API Retail Value"):
        assert forbidden_lbl not in out["scopedBillKpis"]
    assert "Session & Wave Cost Ledger" in out["scopedHostTxt"] and "Project Model Rate Card Breakdown" not in out["scopedHostTxt"]
    assert not out["hasCopySummaryBtn"]
    assert "Live Pool Headroom" in out["homeCard3"] and "API Retail" not in out["homeAnalyticsKpi"]
    assert "Session & Context Health" in out["scopedCard3"] and "API Retail" not in out["scopedAnalyticsKpi"]


def test_v520_wave2_docs_single_subbar_hydration(tmp_path: Path) -> None:
    """Verify Docs single subbar, Plan pill visibility, and initWorkspace/theme-change auto-hydration."""
    body = r"""
(async () => {
  const agy = V9.ProjectsModal.collectProjects(V9.state.bundle, V9.state.wsTree, V9.state.notesData).find((p) => /agy-nexus-mcp|agy nexus/i.test(p.project_name || p.project_id));
  V9.state.soloProject = agy.project_id; V9.state.cockpitView = "docs"; await V9.Workspace.initWorkspace(false);
  const pills = elems.v9DocsSubTabs.querySelectorAll("[data-v9-doc-pill]").map((b) => b.getAttribute("data-v9-doc-pill"));
  const planBtn = elems.v9DocsSubTabs.querySelector('[data-v9-doc-pill="plan"]'), firstSid = V9.state.bucket?.conversation_id || "", firstDocHtml = elems.v9DocContent.innerHTML;
  const planVisWithPlan = { hidden: Boolean(planBtn.hidden || planBtn.classList.contains("hidden")), disabled: Boolean(planBtn.disabled) };
  V9.state.bucket = { ...V9.state.bucket, artifacts: [{ name: "task.md", rel_path: "task.md", size: 120 }] };
  await V9.Workspace.hydrateActiveDoc();
  const planVisWithoutPlan = { hidden: Boolean(planBtn.hidden || planBtn.classList.contains("hidden")), disabled: Boolean(planBtn.disabled) };
  elems.v9DocContent.innerHTML = ""; await V9.Workspace.initWorkspace(false); const rehydratedOnSameSid = elems.v9DocContent.innerHTML;
  elems.v9DocContent.innerHTML = ""; ctx.dispatchEvent(new ctx.CustomEvent("v9-theme-changed", { detail: { theme: "dark" } }));
  await new Promise((r) => setTimeout(r, 10)); const rehydratedOnTheme = elems.v9DocContent.innerHTML;
  console.log(JSON.stringify({ pills, firstSid, hasFirstDoc: Boolean(firstDocHtml.trim()), planVisWithPlan, planVisWithoutPlan, hasSameSidHydration: Boolean(rehydratedOnSameSid.trim()), hasThemeHydration: Boolean(rehydratedOnTheme.trim()) }));
})();
"""
    out = _run_cockpit_vm(tmp_path, "v520_wave2_docs.cjs", body, extra_files=WAVE2_VM_FILES)
    assert out["pills"] == ["tasks", "plan", "handoff", "workflows", "captures"] and out["firstSid"] and out["hasFirstDoc"]
    assert out["planVisWithPlan"] == {"hidden": False, "disabled": False} and out["planVisWithoutPlan"] == {"hidden": True, "disabled": True}
    assert out["hasSameSidHydration"] and out["hasThemeHydration"]
