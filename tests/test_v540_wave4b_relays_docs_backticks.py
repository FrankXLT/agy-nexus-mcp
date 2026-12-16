#!/usr/bin/env python3
"""tests/test_v540_wave4b_relays_docs_backticks.py — Release 5-4 Pass 2B Regression Suite."""
from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")

PASS2B_PY_MODULES = (
    "src/agy_nexus/bucket_api.py", "src/agy_nexus/media_discovery.py", "src/agy_nexus/project_stats.py",
    "src/agy_nexus/relay_store.py", "src/agy_nexus/release_poller.py", "src/agy_nexus/sessions.py", "src/agy_nexus/stats_series.py",
)

PASS2B_WEB_MODULES = (
    "web/v9/v9_cockpit.css",
    "web/v9/v9_issue_tracker.js",
    "web/v9/v9_markdown.js",
    "web/v9/v9_profile_drawer.css",
    "web/v9/v9_profile_drawer.js",
    "web/v9/v9_projects_modal.js",
    "web/v9/v9_settings.css",
    "web/v9/v9_ui_shared.js",
    "web/v9/v9_workbench_chrome.css",
    "web/v9/v9_workspace.css",
    "web/v9/v9_workspace.js",
    "web/v9/v9_workspace_notes.css",
    "web/v9/v9_workspace_notes.js",
)

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {};
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const negs = [];
  const core = part.replace(/:not\(([^)]+)\)/gi, (_, inner) => { negs.push(inner.trim()); return ""; });
  if (core) {
    if (core !== "*") {
      const tokens = core.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
      if (!tokens || tokens.join("") !== core) return false;
      const ok = tokens.every((tok) => {
        if (tok.startsWith("#")) return n.id === tok.slice(1);
        if (tok.startsWith(".")) return n.classList.contains(tok.slice(1));
        if (tok.startsWith("[")) {
          const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok);
          if (!m) return false;
          if (m[2] !== undefined) return n.getAttribute(m[1]) === m[2];
          if (m[1] === "open" || m[1] === "hidden" || m[1] === "inert" || m[1] === "disabled") return Boolean(n[m[1]] || n.getAttribute(m[1]) !== null);
          return n.getAttribute(m[1]) !== null;
        }
        return n.tagName === tok.toUpperCase();
      });
      if (!ok) return false;
    }
  }
  return negs.every((sel) => (sel === ":disabled" ? !n.disabled : !matchSimple(n, sel)));
}
const matchesSel = (n, s) => splitSel(s).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) {
    while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement;
    if (!cur) return false;
    cur = cur.parentElement;
  }
  return true;
});
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function parseHtmlToNode(html, rootTag = "body") {
  const root = mkEl(rootTag, ""), stack = [root];
  const tokRe = /<!--[\s\S]*?-->|<\/([a-zA-Z0-9_-]+)>|<([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g;
  let m;
  while ((m = tokRe.exec(String(html || ""))) !== null) {
    if (m[1]) { if (stack.length > 1 && stack[stack.length - 1].tagName === m[1].toUpperCase()) stack.pop(); continue; }
    if (m[2]) {
      const tag = m[2], rawAttrs = m[3] || "", selfClose = /\/\s*$/.test(rawAttrs) || /^(?:input|img|br|hr)$/i.test(tag);
      const node = mkEl(tag, "");
      rawAttrs.replace(/([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g, (_a, k, v1, v2, v3) => {
        if (k !== "/") node.setAttribute(k, v1 ?? v2 ?? v3 ?? "");
      });
      stack[stack.length - 1].appendChild(node);
      if (!selfClose) stack.push(node);
      continue;
    }
    if (m[4]) stack[stack.length - 1].appendChild({ nodeType: 3, textContent: m[4], children: [] });
  }
  return root;
}
function serializeNode(n) {
  if (!n) return "";
  if (n.nodeType === 3) return String(n.textContent || "");
  if (n._html && !n.children.length) return n._html;
  const tag = n.tagName.toLowerCase();
  const attrs = Object.entries(n._attrs || {}).map(([k, v]) => (v === "" ? k : `${k}="${String(v).replace(/"/g, "&quot;")}"`)).join(" ");
  const open = attrs ? `<${tag} ${attrs}>` : `<${tag}>`;
  if (/^(?:input|img|br|hr)$/.test(tag)) return open;
  const inner = n.children.length ? n.children.map(serializeNode).join("") : (n._text || "");
  return `${open}${inner}</${tag}>`;
}
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, _attrs: attrs,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get firstChild() { return this.children[0] || null; },
    get options() { return this.children.filter((c) => c.tagName === "OPTION"); },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || (this.children.length ? this.children.map(serializeNode).join("") : ""); },
    set innerHTML(v) { this._html = String(v ?? ""); this.children = []; },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); },
    set textContent(v) { this._text = String(v ?? ""); this.children = []; this._html = ""; },
    get attributes() { return Object.entries(attrs).map(([name, value]) => ({ name, value })); },
    classList: {
      add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))),
    },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, inert: false, disabled: false,
    scrollLeft: 0, scrollTop: 0, clientWidth: 1024, scrollWidth: 1024,
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k in { open: 1, hidden: 1, inert: 1, disabled: 1 }) node[k] = true; if (k === "value") node.value = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return (k === "open" || k === "hidden" || k === "inert" || k === "disabled") ? Boolean(node[k] || k in attrs) : k in attrs; },
    removeAttribute(k) { delete attrs[k]; if (k in { open: 1, hidden: 1, inert: 1, disabled: 1 }) node[k] = false; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); if (node.id && elems[node.id] === node) delete elems[node.id]; },
    replaceChildren(...a) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node._text = ""; node._html = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, currentTarget: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { if (node.tagName === "INPUT" && node.type === "checkbox" && !node.disabled) node.checked = !node.checked; node.dispatchEvent({ type: "click", target: node }); if (node.tagName === "INPUT" && node.type === "checkbox") node.dispatchEvent({ type: "change", target: node }); },
    focus() { document.activeElement = node; }, blur() { if (document.activeElement === node) document.activeElement = body; },
    scrollIntoView() {}, showModal() { node.open = true; node.setAttribute("open", ""); }, close() { node.open = false; node.removeAttribute("open"); node.dispatchEvent({ type: "close", bubbles: false }); },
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
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { const o = Object.assign({ target: document.activeElement || body, preventDefault() {}, stopPropagation() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, Error, encodeURIComponent,
  DOMParser: function() { return { parseFromString: (html) => ({ body: parseHtmlToNode(html, "body") }) }; },
  HTMLDialogElement: { prototype: {} }, Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  getComputedStyle: () => ({ getPropertyValue: () => "" }), matchMedia: () => ({ matches: false }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 1280, innerHeight: 844, location: { search: "", hash: "#relays", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); },
  removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); }, dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  setTimeout, clearTimeout, setInterval, clearInterval, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, cls, attrs) => {
  const n = mkEl(tag, id);
  if (cls) n.className = cls;
  if (attrs) Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
  (parent || body).appendChild(n);
  return n;
};
"""


def _run_node_vm(tmp_path: Path, name: str, scripts: tuple[str, ...], body: str) -> dict[str, Any]:
    """Execute a Node VM probe against selected web/v9 modules."""
    load_paths = [str(V9_DIR / f) for f in scripts]
    probe_js = (
        _NODE_VM_BASE
        + f"\n{json.dumps(load_paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9;\n"
        + "(async () => {\n" + body + "\n})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });\n"
    )
    probe = tmp_path / name
    probe.write_text(probe_js, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _read_css(name: str) -> str:
    return (V9_DIR / name).read_text(encoding="utf-8")


def _extract_block(text: str, marker: str, start: int = 0) -> str:
    idx = text.find(marker, start)
    assert idx >= 0, f"Missing CSS marker: {marker}"
    brace = text.find("{", idx)
    assert brace >= 0, f"Missing '{{' after {marker}"
    depth = 0
    for pos in range(brace, len(text)):
        if text[pos] == "{":
            depth += 1
        elif text[pos] == "}":
            depth -= 1
            if depth == 0:
                return text[idx : pos + 1]
    raise AssertionError(f"Unclosed CSS block for {marker}")


def test_pass2b_line_budgets_and_hygiene() -> None:
    """Enforce <= 500L module cap, <= 100L Python functions, zero !important, zero emojis, and bundle parity."""
    for rel in (*PASS2B_PY_MODULES, *PASS2B_WEB_MODULES, "tests/test_v540_wave4b_relays_docs_backticks.py"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500 lines ({len(lines)}L)"
        assert not EMOJI_RE.search(text), f"{rel} contains non-ASCII emoji"
        if rel in PASS2B_WEB_MODULES:
            assert "!important" not in text, f"{rel} contains !important"
        if rel.endswith(".py"):
            tree = ast.parse(text, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    span = int(node.end_lineno or node.lineno) - int(node.lineno) + 1
                    assert span <= 100, f"{rel}:{node.name} exceeded 100 lines ({span}L)"

    root_html = (WEB_DIR / "index.html").read_bytes()
    v9_html = (V9_DIR / "index.html").read_bytes()
    assert root_html == v9_html, "web/index.html and web/v9/index.html diverged"
    manifest = json.loads((V9_DIR / "dist" / "bundle_manifest.json").read_text(encoding="utf-8"))
    html_text = v9_html.decode("utf-8")
    for key in ("v9_studio_css", "v9_studio_js"):
        assert manifest["bundles"][key]["web_path"] in html_text, f"Missing {key} bundle path in index.html"


def test_pass2b_relays_no_status_accordion(tmp_path: Path) -> None:
    """Verify Relays removes the Project Status accordion while keeping toolbar, filters, and #v9RelayDrawer intact."""
    for rel in ("web/v9/v9_workspace_notes.js", "web/v9/v9_workspace_notes.css", "web/v9/v9_workbench_chrome.css"):
        src = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for forbidden in (".v9-ws-notes-status-board", ".v9-ws-notes-status-strip", ".v9-ws-notes-status-card", "buildStatusStrip"):
            assert forbidden not in src, f"{rel} still references {forbidden}"

    res = _run_node_vm(
        tmp_path,
        "relays_clean_inbox.js",
        ("v9_state.js", "v9_ui_shared.js", "v9_relay_drawer.js", "v9_workspace_notes.js"),
        r"""
const view = seed("section", "v9RelaysView", body, "v9-cockpit-stage");
const host = seed("div", "v9RelaysHost", view, "v9-ws-notes-panel");
V9.state.demoMode = true;
const bundle = {
  ok: true,
  project_statuses: [
    { project_id: "alpha", project_name: "Alpha", working_on_now: "Pass 2B", up_next: "Verify", is_stale: false },
    { project_id: "beta", project_name: "Beta", working_on_now: "Ship", up_next: "Tag", is_stale: true },
  ],
  messages: [
    { id: "n1", scope: "directed", sender_project_id: "alpha", target_project_ids: ["beta"], my_status: "unseen", summary: "Review Pass 2B", content: "Details for n1", age: "2m" },
    { id: "n2", scope: "gemini", sender_project_id: "alpha", target_project_ids: ["gemini"], is_gemini_request: true, my_status: "read", summary: "@gemini audit", content: "Audit body", age: "5m" },
  ],
  counts: { unread_count: 1, directed_count: 1, gemini_count: 1 },
};
V9.DemoDocs = { getDemoWorkspaceNotesBundle: () => bundle };

const snap = (label) => {
  const main = host.querySelector(".v9-ws-relays-main");
  const childClasses = main ? main.children.map((c) => c.className) : [];
  return {
    label,
    childClasses,
    statusBoardCount: host.querySelectorAll(".v9-ws-notes-status-board, .v9-ws-notes-status-strip, .v9-ws-notes-status-card").length,
    statusSummaryCount: host.querySelectorAll("details").filter((d) => /Project Status/i.test(d.textContent || "")).length,
    rows: host.querySelectorAll(".v9-ws-notes-row").length,
  };
};

V9.state.soloProject = "";
V9.WorkspaceNotes.render(host, bundle);
const home = snap("home");

V9.state.soloProject = "alpha";
V9.WorkspaceNotes.render(host, bundle);
const scoped = snap("scoped");

const gemBtn = host.querySelector('[data-v9-notes-scope="gemini"]');
gemBtn.click();
await new Promise((r) => setTimeout(r, 0));
const gemRows = host.querySelectorAll(".v9-ws-notes-row").length;
const gemPressed = host.querySelector('[data-v9-notes-scope="gemini"]')?.getAttribute("aria-pressed");

host.querySelector(".v9-ws-notes-row").click();
const drawer = document.getElementById("v9RelayDrawer");
const drawerOpen = Boolean(drawer && drawer.classList.contains("is-open") && !drawer.hidden);
const drawerTitle = drawer?.querySelector("#v9RelayDrawerTitle")?.textContent || "";
drawer?.querySelector("[data-relay-close]")?.click();
const drawerClosed = Boolean(drawer && !drawer.classList.contains("is-open") && drawer.hidden);

console.log(JSON.stringify({ home, scoped, gemRows, gemPressed, drawerOpen, drawerTitle, drawerClosed }));
""",
    )
    for snap in (res["home"], res["scoped"]):
        assert snap["statusBoardCount"] == 0 and snap["statusSummaryCount"] == 0
        classes = snap["childClasses"]
        assert len(classes) >= 2 and classes[0] == "v9-ws-notes-toolbar" and classes[1] == "v9-ws-notes-list"
        assert snap["rows"] == 2
    assert res["gemRows"] == 1 and res["gemPressed"] == "true"
    assert res["drawerOpen"] is True and res["drawerTitle"] == "@gemini audit" and res["drawerClosed"] is True


def test_pass2b_docs_hairline_and_picker_isolation() -> None:
    """Assert 480px picker scroll is modal-scoped and #v9DocsView uses flush 1px hairline parity across themes."""
    cockpit_css = _read_css("v9_cockpit.css")
    chrome_css = _read_css("v9_workbench_chrome.css")
    ws_css = _read_css("v9_workspace.css")

    for name, txt in (("v9_cockpit.css", cockpit_css), ("v9_workbench_chrome.css", chrome_css), ("v9_workspace.css", ws_css)):
        assert not re.search(r"(?:^|[,{])\s*\.v9-proj-list\s*\{", txt, re.M), f"{name} has bare .v9-proj-list rule"

    modal_blk = _extract_block(cockpit_css, ".v9-proj-modal-list, dialog#v9ProjectsDialog .v9-proj-list, .v9-proj-modal-body .v9-proj-list")
    assert "max-block-size: min(60dvh, 480px)" in modal_blk and "overscroll-behavior: contain" in modal_blk

    for sel in ("#v9DocsHeader", "#v9DocsSubbar", "#v9DocsHomeRollup > .v9-proj-row.is-home-row"):
        blk = _extract_block(cockpit_css, sel)
        assert "border-radius: 0" in blk and "1px solid var(--border-subtle)" in blk

    assert ".v9-cockpit-stage:is(#v9AnalyticsView, #v9BillingView, #v9HandoffsView, #v9RelaysView, #v9DocsView, #v9GitView)" in chrome_css
    rollup_list = _extract_block(chrome_css, "#v9DocsHomeRollup .v9-proj-list {")
    for prop in ("max-block-size: none", "overflow: visible", "gap: 0", "padding: 0", "1px solid var(--border-subtle)"):
        assert prop in rollup_list

    for sel, hairline in (
        ("#v9DocsHeader {", "1px solid var(--border-subtle)"),
        ("#v9DocsSubbar {", "1px solid var(--border-subtle)"),
        ("#v9DocsHomeRollup > .v9-proj-row.is-home-row {", "1px solid var(--border-subtle)"),
        ("#v9DocsHomeRollup .v9-proj-list > .v9-proj-row {", "1px solid var(--border-hairline)"),
    ):
        blk = _extract_block(chrome_css, sel)
        assert "border-radius: 0" in blk and hairline in blk

    dark_blk = _extract_block(chrome_css, ':is([data-theme="dark"], [data-theme="dark-paper"]) :is(#v9DocsView, #v9DocsHeader, #v9DocsSubbar, #v9DocsHomeRollup > .v9-proj-row.is-home-row, #v9DocsHomeRollup .v9-proj-list)')
    assert "var(--v9-git-divider)" in dark_blk
    assert ":is([data-theme=\"dark\"], [data-theme=\"dark-paper\"]) #v9DocsHomeRollup .v9-proj-list > .v9-proj-row { border-block-end-color: var(--v9-git-divider); }" in chrome_css

    fc_blk = _extract_block(chrome_css, "@media (forced-colors: active)")
    assert "#v9DocsView, #v9DocsHeader, #v9DocsSubbar, #v9DocsHomeRollup > .v9-proj-row.is-home-row, #v9DocsHomeRollup .v9-proj-list, #v9DocsHomeRollup .v9-proj-list > .v9-proj-row" in fc_blk
    assert "border-color: CanvasText" in fc_blk
    assert "#v9DocsSubbar, .v9-docs-subbar" in ws_css


def _assert_python_backtick_sanitization(tmp_path: Path) -> None:
    """Verify Python backtick cleaners keep intact pairs and strip mid-backtick cuts."""
    from agy_nexus import bucket_api, media_discovery, project_stats, release_poller, sessions

    assert media_discovery.clean_truncated_backticks("Keep `foo()` and ``bar`` intact") == "Keep `foo()` and ``bar`` intact"
    cut_240 = media_discovery.clean_truncated_backticks(f"{'a' * 220} `unterminated_token_cut", 240)
    assert "`" not in cut_240 and len(cut_240) <= 240 and "unterminated" in cut_240
    cut_200 = release_poller.sanitize_release_text(f"Note `ok` then {'b' * 185} `dangling_cut", max_len=200)
    assert cut_200.endswith("...") and cut_200.count("`") == 2 and "`ok`" in cut_200

    task_md = tmp_path / "task.md"
    task_md.write_text("- [ ] Verify `clean_ok` and trailing `broken_tick\n", encoding="utf-8")
    preview, counts = sessions._parse_task_checklist(task_md)
    assert counts["unchecked"] == 1 and "`clean_ok`" in preview and preview.count("`") == 2

    long_raw = f"Keep `ok` and {'z' * 225} `cut_at_limit"
    cockpit = bucket_api._tree_project_cockpit(
        {"project_id": "alpha", "project_name": "Alpha"},
        [{"conversation_id": "s1", "title": long_raw, "is_running": True}],
        [], {"unread_by_project": {}, "working_by_project": {}}, 0,
    )
    assert len(cockpit["working_on_now"]) <= 240 and cockpit["working_on_now"].count("`") == 2

    picked = project_stats._pick_working_on_now({"sessions": [{"conversation_id": "s1", "title": long_raw, "is_running": True}]}, {}, "alpha", "alpha", "Alpha", [])
    assert len(picked) <= 240 and picked.count("`") == 2

    from agy_nexus import relay_store, stats_series
    assert media_discovery.clean_truncated_backticks("Use ``x`y`` and `cut") == "Use ``x`y`` and cut"
    assert media_discovery.clean_truncated_backticks("foo ` ` bar `ok`") == "foo bar `ok`"
    assert stats_series._pick_working_on_now([{"conversation_id": "s1", "title": long_raw, "is_running": True}], {}, "alpha", "Alpha", []).count("`") == 2
    rs_entry = relay_store._ticket_to_status_entry("alpha", {"ticket_id": "alpha-1", "status": "IN_WORK", "title": long_raw}, {"handoff_id": "alpha-2", "title": long_raw}, {}, {}, 100.0, 120.0)
    assert len(rs_entry["working_on_now"]) <= 240 and rs_entry["working_on_now"].count("`") == 2 and rs_entry["up_next"].count("`") == 2


def _assert_node_inline_code_and_newsfeed(tmp_path: Path) -> None:
    """Verify Node VM inline-code cleaners, Markdown XSS guards, rollups, and Newsfeed cards."""
    res_drawer = _run_node_vm(
        tmp_path, "newsfeed_drawer_only.js", ("v9_state.js", "v9_ui_shared.js", "v9_profile_drawer.js"),
        r"""
const slot = seed("div", "v9DrawerNewsfeedSlot", body, "v9-drawer-slot");
V9.state.releaseInfo = { installed_version: "5.4.0", notes: "- Fixed `v9_profile_drawer.js` and **table-layout** with `cut_tick\n- Broken **bold" };
V9.state.bundle = { catalog_sync: { effective_revision: 2, upstream_revision: 2, diff: { summary_lines: ["Updated `pricing.json` baseline"] } } };
V9.ProfileDrawer.renderNewsfeedCard();
console.log(JSON.stringify({ html: slot.innerHTML }));
""",
    )
    assert '<code class="v9-about-code">v9_profile_drawer.js</code>' in res_drawer["html"]
    assert '<code class="v9-about-code">pricing.json</code>' in res_drawer["html"]
    assert "<strong>table-layout</strong>" in res_drawer["html"]
    assert "`" not in res_drawer["html"] and "**" not in res_drawer["html"]

    res = _run_node_vm(
        tmp_path, "inline_code_vm.js",
        ("v9_state.js", "v9_ui_shared.js", "v9_markdown.js", "v9_projects_modal.js", "v9_workspace.js", "v9_profile_drawer.js", "v9_issue_tracker.js"),
        r"""
const docContent = seed("div", "v9DocContent", body, "v9-md-prose");
const rollup = seed("div", "v9DocsHomeRollup", body, "");
const newsSlot = seed("div", "v9DrawerNewsfeedSlot", body, "v9-drawer-slot");
const stripped = V9.UiShared.stripUnpairedBackticks("Keep `a` and ``b`` drop `cut");
const emptySkip = V9.UiShared.stripUnpairedBackticks("foo ` ` bar `baz`");
const cleaned = V9.UiShared.cleanInlineCodeText("Run `pytest -q` before `cut");
const formatted = V9.UiShared.formatInlineCodeHtml("Use `safe` and ``x`y`` **bold** <script>alert(1)</script> `cut **", "v9-about-code");
V9.Markdown.renderDocument({ content: "Inline `alpha`, ``a`b``, drop `cut <script>alert(1)</script> [bad](javascript:alert(1))", rel_path: "a.md", size: 64 }, null);
const mdHtml = docContent.innerHTML;
V9.state.demoMode = true; V9.state.soloProject = "";
const demoTree = { projects: [{ project_id: "alpha", project_name: "Alpha", working_on_now: "Fix `clean()` and `cut", sessions: [{ conversation_id: "s1", title: "Run `tests()` on `cut", step_count: 5 }] }] };
V9.state.wsTree = demoTree;
await V9.Workspace.initWorkspace(false);
const rollupTask = rollup.querySelector(".v9-proj-list .v9-proj-row-task")?.textContent || "";
V9.ProjectsModal.renderProjectRows("", { project_hierarchy: { projects: demoTree.projects } });
const modalTask = document.querySelector('#v9ProjectsDialog [data-proj-pick="alpha"] .v9-proj-row-task')?.textContent || "";
V9.Demo = {
  getCommunityPulse: async () => ({
    live: false,
    release: { version: "5.4.0", release_notes: "- Ship `v9_ui_shared.js` and **bold** `dangling" },
    catalog: { effective_revision: 3, upstream_revision: 3, diff: { summary_lines: ["Synced `models.json` `cut"] } },
    items: [{ title: "Patch `v9_cockpit.css`", summary: "Fix **overflow** and `cut", url: "https://example.com/1" }],
  }),
};
await V9.IssueTracker.renderNewsfeed({ forceRefresh: true });
const pulseHost = document.createElement("div"); pulseHost.id = "v9DrawerOawPulse";
const shTitle = document.createElement("h3"); shTitle.className = "pulse-title"; shTitle.textContent = "Full `0h`-to-Now & **Bold**";
const shSum = document.createElement("p"); shSum.className = "pulse-summary"; shSum.textContent = "Fix `sanitizeCurvePairs` <script>x</script> and `cut";
pulseHost.shadowRoot = { _ch: [], querySelector: (s) => (s.includes("style") ? pulseHost.shadowRoot._ch[0] || null : shTitle), querySelectorAll: () => [shTitle, shSum], appendChild: (n) => pulseHost.shadowRoot._ch.push(n) };
const shUpdated = V9.UiShared.enhanceShadowCode(pulseHost.shadowRoot, ".pulse-title, .pulse-summary", "v9-about-code");
console.log(JSON.stringify({ stripped, emptySkip, cleaned, formatted, mdHtml, rollupTask, modalTask, newsHtml: newsSlot.innerHTML, shUpdated, shHtml: `${shTitle.innerHTML}|${shSum.innerHTML}` }));
""",
    )
    assert res["stripped"] == "Keep `a` and ``b`` drop cut" and res["emptySkip"] == "foo bar `baz`" and res["cleaned"] == "Run pytest -q before cut"
    assert '<code class="v9-about-code">safe</code>' in res["formatted"] and '<code class="v9-about-code">x`y</code>' in res["formatted"]
    assert "<strong>bold</strong>" in res["formatted"] and "<script>" not in res["formatted"] and "**" not in res["formatted"]
    assert "<code>alpha</code>" in res["mdHtml"] and "<code>a`b</code>" in res["mdHtml"] and "<script>" not in res["mdHtml"] and "javascript:" not in res["mdHtml"] and "`cut" not in res["mdHtml"]
    assert res["rollupTask"] == "Run tests() on cut" and "`" not in res["rollupTask"] and res["modalTask"] == "Fix clean() and cut" and "`" not in res["modalTask"]
    assert '<code class="v9-about-code">v9_ui_shared.js</code>' in res["newsHtml"] and '<code class="v9-about-code">models.json</code>' in res["newsHtml"]
    assert "<strong>bold</strong>" in res["newsHtml"] and "<strong>overflow</strong>" in res["newsHtml"] and "`" not in res["newsHtml"] and "**" not in res["newsHtml"]
    assert res["shUpdated"] == 2 and '<code class="v9-about-code">0h</code>' in res["shHtml"] and '<code class="v9-about-code">sanitizeCurvePairs</code>' in res["shHtml"]
    assert "<script>" not in res["shHtml"] and "`" not in res["shHtml"] and "**" not in res["shHtml"]


def test_pass2b_inline_code_sanitization_and_newsfeed(tmp_path: Path) -> None:
    """Verify paired backticks survive while mid-backtick truncations are stripped across Python and Node VM."""
    _assert_python_backtick_sanitization(tmp_path)
    _assert_node_inline_code_and_newsfeed(tmp_path)


def test_pass2b_health_table_overflow_fix() -> None:
    """Assert v9_profile_drawer.css keeps Pass 2A touch scroll and enforces fixed table + Newsfeed code pills."""
    css = _read_css("v9_profile_drawer.css")
    settings_css = _read_css("v9_settings.css")
    utils = _extract_block(css, "@layer utilities {")

    wrap_blk = _extract_block(utils, "dialog#v9ProfileDrawer :is(.v9-health-table-wrap, #v9HealthBody .v9-table-scroll, #v9HealthBody .va-table-wrap)")
    for prop in ("max-block-size: none", "overflow-x: auto", "overflow-y: hidden", "overscroll-behavior: auto", "touch-action: pan-x pan-y"):
        assert prop in wrap_blk

    tbl_blk = _extract_block(utils, "dialog#v9ProfileDrawer #v9HealthBody table {")
    for prop in ("table-layout: fixed", "inline-size: 100%", "max-inline-size: 100%", "border-collapse: collapse"):
        assert prop in tbl_blk

    cell_blk = _extract_block(utils, "dialog#v9ProfileDrawer #v9HealthBody :is(th, td) {")
    assert "min-inline-size: 0" in cell_blk and "padding: 0.3rem 0.22rem" in cell_blk
    for col in (":first-child", ":nth-child(2)", ":nth-child(3):not(:last-child)", ":nth-child(3):last-child", ":nth-child(4)"):
        assert f"dialog#v9ProfileDrawer #v9HealthBody :is(th, td){col}" in utils

    pill_blk = _extract_block(utils, "dialog#v9ProfileDrawer #v9HealthBody .v9-status-tag,")
    assert "max-inline-size: 100%" in pill_blk and ".v9-health-pill" in pill_blk

    code_blk = _extract_block(css, "#v9DrawerNewsfeedSlot code,")
    for prop in ("overflow-wrap: anywhere", "word-break: break-word", "box-decoration-break: clone", "border: 1px solid var(--v9-drawer-border)", "border-radius: var(--radius-xs)"):
        assert prop in code_blk
    assert ".v9-about-code, #v9AboutNotes code {" in settings_css and "#v9DrawerNewsfeedSlot code" not in _extract_block(settings_css, ".v9-about-code, #v9AboutNotes code {")
    assert ".v9-about-code, #v9AboutNotes code" in _extract_block(settings_css, "@media (forced-colors: active) {")
    assert "activeRenderedView = applyViewState(" in (V9_DIR / "v9_app.js").read_text(encoding="utf-8")
