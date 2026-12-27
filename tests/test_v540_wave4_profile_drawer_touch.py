#!/usr/bin/env python3
"""tests/test_v540_wave4_profile_drawer_touch.py — Release 5-4 Profile Drawer Touch & Controls Regression Suite."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")

PASS2A_MODULES = (
    "web/v9/v9_profile_drawer.css",
    "web/v9/v9_settings.css",
    "web/v9/v9_profile_drawer_ext.css",
    "web/v9/v9_notifications.css",
    "web/v9/v9_passkeys.css",
    "web/v9/v9_profile_drawer.js",
    "web/v9/v9_settings.js",
    "web/v9/v9_notifications.js",
    "web/v9/v9_issue_markup.js",
)

VM_SCRIPTS = (
    "v9_profile_drawer.js",
    "v9_settings.js",
    "v9_notifications.js",
)

_NODE_VM_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {};
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const negs = [];
  const core = part.replace(/:not\(([^)]+)\)/gi, (_, inner) => { negs.push(inner.trim()); return ""; });
  if (core) {
    const tokens = core.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
    if (!tokens || tokens.join("") !== core) return false;
    const ok = tokens.every((tok) => {
      if (tok.startsWith("#")) return n.id === tok.slice(1);
      if (tok.startsWith(".")) return n.classList.contains(tok.slice(1));
      if (tok.startsWith("[")) {
        const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok);
        if (!m) return false;
        if (m[2] !== undefined) return n.getAttribute(m[1]) === m[2];
        if (m[1] === "open" || m[1] === "hidden" || m[1] === "inert" || m[1] === "disabled") {
          return Boolean(n[m[1]] || n.getAttribute(m[1]) !== null);
        }
        return n.getAttribute(m[1]) !== null;
      }
      return n.tagName === tok.toUpperCase();
    });
    if (!ok) return false;
  }
  return negs.every((sel) => {
    if (sel === ":disabled") return !n.disabled;
    return !matchSimple(n, sel);
  });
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
let scrollIntoViewCalls = 0;
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get nextSibling() { if (!this.parentElement) return null; const k = this.parentElement.children; const i = k.indexOf(this); return i >= 0 && i + 1 < k.length ? k[i + 1] : null; },
    get isConnected() { let c = this; while (c) { if (c === body || c === docEl) return true; c = c.parentElement; } return false; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, inert: false, disabled: false,
    scrollLeft: 0, scrollTop: 0, scrollWidth: 0, clientWidth: 480, offsetLeft: 0, offsetWidth: 0, _text: "", _html: "", _rect: null,
    get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); this.children = []; },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: {
      add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))),
    },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k in { open: 1, hidden: 1, inert: 1, disabled: 1 }) node[k] = true; if (k === "value") node.value = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return (k === "open" || k === "hidden" || k === "inert" || k === "disabled") ? Boolean(node[k] || k in attrs) : k in attrs; },
    removeAttribute(k) { delete attrs[k]; if (k in { open: 1, hidden: 1, inert: 1, disabled: 1 }) node[k] = false; },
    appendChild(c) { if (!c) return c; if (c.nodeType === 11) { const k = c.children.slice(); c.children = []; k.forEach((x) => node.appendChild(x)); return c; } if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const idx = ref ? node.children.indexOf(ref) : -1; if (idx >= 0) node.children.splice(idx, 0, c); else node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); if (node.id && elems[node.id] === node) delete elems[node.id]; },
    replaceChildren(...a) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() {
      if (node.tagName === "INPUT" && node.type === "checkbox" && !node.disabled) node.checked = !node.checked;
      node.dispatchEvent({ type: "click", target: node });
      if (node.tagName === "INPUT" && node.type === "checkbox") node.dispatchEvent({ type: "change", target: node });
    },
    focus() { document.activeElement = node; }, blur() { if (document.activeElement === node) document.activeElement = body; },
    scrollIntoView() { scrollIntoViewCalls += 1; },
    getBoundingClientRect() { return node._rect || { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; },
    showModal() { node.open = true; node.setAttribute("open", ""); },
    close() { node.open = false; node.removeAttribute("open"); node.dispatchEvent({ type: "close", bubbles: false }); },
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
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, Error, encodeURIComponent,
  HTMLDialogElement: { prototype: {} }, Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; }, getComputedStyle: () => ({ getPropertyValue: () => "" }),
  matchMedia: () => ({ matches: false }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 390, innerHeight: 844, location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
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
seed("button", "v9ProfileBtn", body, "v9-profile-btn");
const dlg = seed("dialog", "v9ProfileDrawer", body, "v9-profile-drawer");
dlg._rect = { left: 40, top: 0, right: 400, bottom: 844, width: 360, height: 844 };
const hdr = seed("header", "", dlg, "v9-profile-header");
seed("span", "v9ProfileAuthStatus", hdr, "v9-auth-slot");
seed("span", "v9ProfileReadinessPill", hdr, "v9-profile-readiness");
seed("button", "v9ProfileDrawerCloseBtn", hdr, "v9-nav-btn");
const dNav = seed("div", "v9DrawerNavTabs", dlg, "v9-drawer-tabs", { role: "tablist" });
dNav.clientWidth = 220; dNav.scrollWidth = 460;
[["profile", "v9DrawerTabProfile", 8, 64], ["settings", "v9DrawerTabSettings", 80, 72], ["about", "v9DrawerTabAbout", 160, 96], ["newsfeed", "v9DrawerTabNewsfeed", 264, 80], ["issue", "v9DrawerTabIssue", 352, 92]].forEach(([k, id, ol, ow], i) => {
  const b = seed("button", id, dNav, "v9-drawer-tab", { role: "tab", "data-drawer-tab": k, "aria-selected": i === 0 ? "true" : "false" });
  b.offsetLeft = ol; b.offsetWidth = ow;
});
const dBody = seed("div", "", dlg, "v9-drawer-body");
const pProf = seed("section", "v9DrawerPanelProfile", dBody, "v9-drawer-panel", { "data-drawer-panel": "profile" });
const pSet = seed("section", "v9DrawerPanelSettings", dBody, "v9-drawer-panel", { "data-drawer-panel": "settings", hidden: "" });
seed("section", "v9DrawerPanelAbout", dBody, "v9-drawer-panel", { "data-drawer-panel": "about", hidden: "" });
const pNews = seed("section", "v9DrawerPanelNewsfeed", dBody, "v9-drawer-panel", { "data-drawer-panel": "newsfeed", hidden: "" });
seed("div", "v9DrawerNewsfeedSlot", pNews, "v9-drawer-slot");
const pIss = seed("section", "v9DrawerPanelIssue", dBody, "v9-drawer-panel", { "data-drawer-panel": "issue", hidden: "" });
seed("div", "v9DrawerIssueSlot", pIss, "v9-drawer-slot");
const sList = seed("div", "v9SettingsTablist", pSet, "v9-settings-tabs", { role: "tablist" });
sList.clientWidth = 200; sList.scrollWidth = 420;
[["appearance", "v9SettingsTabAppearance", 8, 86], ["security", "v9SettingsTabSecurity", 102, 72], ["notifications", "v9SettingsTabNotifications", 182, 94], ["budget", "v9SettingsTabBudget", 284, 118]].forEach(([k, id, ol, ow], i) => {
  const b = seed("button", id, sList, "v9-settings-tab", { role: "tab", "data-v9-settings-tab": k, "aria-selected": i === 0 ? "true" : "false" });
  b.offsetLeft = ol; b.offsetWidth = ow;
});
const sPanels = seed("div", "v9SettingsPanels", pSet, "v9-settings-body");
const sApp = seed("div", "v9SettingsPanelAppearance", sPanels, "v9-settings-panel", { role: "tabpanel" });
const paperRow = seed("div", "v9PaperRow", sApp, "v9-setting-row");
const paperMeta = seed("div", "", paperRow, "v9-setting-meta");
const paperLbl = seed("label", "v9PaperLbl", paperMeta, "v9-settings-row-title", { for: "v9PaperSurfaceToggle" });
const paperHint = seed("span", "v9PaperHint", paperMeta, "v9-settings-hint");
paperHint.textContent = "Warm archival contrast";
const paperCtrl = seed("div", "", paperRow, "v9-setting-ctrl");
const paperSwitch = seed("input", "v9PaperSurfaceToggle", paperCtrl, "v9-switch", { type: "checkbox" });
paperSwitch.type = "checkbox";
seed("div", "v9SettingsPanelSecurity", sPanels, "v9-settings-panel", { role: "tabpanel", hidden: "" });
const sNotif = seed("div", "v9SettingsPanelNotifications", sPanels, "v9-settings-panel", { role: "tabpanel", hidden: "" });
seed("section", "v9SettingsNotificationsMount", sNotif, "v9-settings-section");
const sBud = seed("div", "v9SettingsPanelBudget", sPanels, "v9-settings-panel", { role: "tabpanel", hidden: "" });
seed("form", "v9SettingsBudgetForm", sBud, "v9-settings-section");
"""


def _run_node_vm(tmp_path: Path, name: str, body: str) -> dict[str, Any]:
    """Execute a self-contained Node VM probe against Pass 2A drawer, settings, and notifications modules."""
    load_paths = [str(V9_DIR / f) for f in VM_SCRIPTS]
    probe_js = (
        _NODE_VM_HARNESS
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


def test_pass2a_line_ceilings_and_hygiene() -> None:
    """Enforce <= 500L cap, zero !important, zero emojis, and byte-identical index.html bundle parity."""
    assert len(PASS2A_MODULES) == 9
    for rel in (*PASS2A_MODULES, "tests/test_v540_wave4_profile_drawer_touch.py"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500 lines ({len(lines)}L)"
        assert not EMOJI_RE.search(text), f"{rel} contains non-ASCII emoji"
        if rel in PASS2A_MODULES:
            assert "!important" not in text, f"{rel} contains !important"

    root_html = (WEB_DIR / "index.html").read_bytes()
    v9_html = (V9_DIR / "index.html").read_bytes()
    assert root_html == v9_html, "web/index.html and web/v9/index.html diverged"

    manifest = json.loads((V9_DIR / "dist" / "bundle_manifest.json").read_text(encoding="utf-8"))
    bundles = manifest["bundles"]
    html_text = v9_html.decode("utf-8")
    for key in ("v9_studio_css", "v9_studio_js"):
        web_path = bundles[key]["web_path"]
        assert web_path in html_text, f"index.html missing current {key} bundle: {web_path}"


def test_pass2a_css_scroll_chaining_and_touch_targets() -> None:
    """Verify Pass 2A vertical touch scroll uncaging, horizontal tab swiping, and coarse hit expansions."""
    drawer_css = _read_css("v9_profile_drawer.css")
    body_blk = _extract_block(drawer_css, ".v9-drawer-body,")
    assert "touch-action: pan-y;" in body_blk and "-webkit-overflow-scrolling: touch;" in body_blk
    assert "flex: 0 0 auto;" in _extract_block(drawer_css, "dialog#v9ProfileDrawer [data-drawer-panel] {")

    drawer_utils = drawer_css[drawer_css.index("@layer utilities") :]
    uncage_panels = _extract_block(drawer_utils, "dialog#v9ProfileDrawer :is(#v9SettingsPanels, #v9AboutBody, .v9-settings-body, .v9-about-body)")
    for prop in ("max-block-size: none;", "overflow: visible;", "overscroll-behavior: auto;", "touch-action: pan-y;"):
        assert prop in uncage_panels

    uncage_health = _extract_block(drawer_utils, "dialog#v9ProfileDrawer :is(.v9-health-table-wrap, #v9HealthBody .v9-table-scroll")
    assert "max-block-size: none;" in uncage_health
    assert "overflow-x: auto;" in uncage_health and "overflow-y: hidden;" in uncage_health
    assert "overscroll-behavior: auto;" in uncage_health and "touch-action: pan-x pan-y;" in uncage_health
    assert "overflow-wrap: anywhere;" in _extract_block(drawer_css, ".v9-drawer-card-list li {")

    uncage_notes = _extract_block(drawer_utils, "dialog#v9ProfileDrawer :is(#v9AboutNotes, .v9-release-notes)")
    for prop in ("max-block-size: none;", "overflow: visible;", "overscroll-behavior: auto;", "touch-action: pan-y;"):
        assert prop in uncage_notes

    drawer_tabs_base = _extract_block(drawer_css, ".v9-drawer-tabs,")
    assert "touch-action: pan-x;" in drawer_tabs_base and "overscroll-behavior-x: contain;" in drawer_tabs_base
    drawer_mob = _extract_block(drawer_utils, "@media (max-width: 640px), (pointer: coarse)")
    assert "padding-block: 6px;" in _extract_block(drawer_mob, "dialog#v9ProfileDrawer :is(.v9-drawer-tabs, .v9-drawer-nav)")
    assert "block-size: 32px;" in _extract_block(drawer_mob, "dialog#v9ProfileDrawer #v9DrawerNavTabs :is(.v9-drawer-tab, [data-drawer-tab]) {")
    assert "inset: -6px 0;" in _extract_block(drawer_mob, "dialog#v9ProfileDrawer #v9DrawerNavTabs :is(.v9-drawer-tab, [data-drawer-tab])::before")

    settings_css = _read_css("v9_settings.css")
    standalone_body = _extract_block(settings_css, "dialog#v9SettingsDialog .v9-settings-body {")
    assert "scrollbar-gutter: stable;" in standalone_body
    settings_tabs_base = _extract_block(settings_css, ".v9-settings-tabs {")
    assert "touch-action: pan-x pan-y;" in settings_tabs_base and "overscroll-behavior-x: contain;" in settings_tabs_base

    settings_utils = settings_css[settings_css.index("@layer utilities") :]
    settings_mob = _extract_block(settings_utils, "@media (max-width: 640px), (pointer: coarse)")
    assert "block-size: 28px;" in _extract_block(settings_mob, "dialog#v9ProfileDrawer #v9SettingsTablist .v9-settings-tab,")
    assert "padding-block: 8px;" in _extract_block(settings_mob, "dialog#v9ProfileDrawer :is(#v9SettingsTablist, .v9-settings-tabs) {")
    assert "inset: -8px 0;" in _extract_block(settings_mob, "dialog#v9ProfileDrawer :is(#v9SettingsTablist, .v9-settings-tabs) .v9-settings-tab::before")
    assert "inset: -11px 0;" in _extract_block(settings_mob, "dialog#v9ProfileDrawer :is(.v9-app-btn, .v9-seg .v9-seg-btn)::after")
    btn_expand_blk = _extract_block(settings_mob, "dialog#v9ProfileDrawer :is(#v9SettingsPriceBookBtn, #v9SettingsBudgetSaveBtn, #v9SettingsBillingResetBtn, #v9AboutRefreshBtn, #v9AboutCopyCmdBtn, .v9-about-link-btn, .v9-about-contrib-chip)::after")
    assert "inset: -9px -2px;" in btn_expand_blk
    assert "min-block-size: 44px;" in _extract_block(settings_mob, "dialog#v9ProfileDrawer .v9-pal-card {")
    assert "block-size: 36px;" in _extract_block(settings_mob, "dialog#v9ProfileDrawer .v9-settings-panel:not(#v9SettingsPanelSecurity) .v9-select {")

    ext_css = _read_css("v9_profile_drawer_ext.css")
    ext_utils = ext_css[ext_css.index("@layer utilities") :]
    assert "overflow: visible;" in _extract_block(ext_css, ".v9-caret-seg.v9-issue-subnav, .v9-issue-subnav {")
    assert "overflow: visible;" in _extract_block(ext_css, ".v9-markup-tools {")
    assert "overflow: visible;" in _extract_block(ext_utils, ".v9-issue-subnav, .v9-markup-tools {")
    pulse_blk = _extract_block(ext_css, ".v9-oaw-pulse-mount {")
    assert "overflow-x: clip;" in pulse_blk and "overflow-y: visible;" in pulse_blk and "touch-action: pan-y;" in pulse_blk
    ext_coarse = _extract_block(ext_utils, "@media (pointer: coarse) {")
    assert "inset: -11px 0;" in _extract_block(ext_coarse, ".v9-issue-subnav :is(button, .v9-caret-seg-btn)::after, .v9-markup-tools .v9-markup-btn::after")
    assert "#v9DrawerNewsfeedSlot .v9-card-action-btn::after" in ext_coarse and "#v9DrawerIssueSlot .v9-card-action-btn::after" in ext_coarse

    markup_js = (V9_DIR / "v9_issue_markup.js").read_text(encoding="utf-8")
    assert "overflow:visible;" in markup_js and "inset:-11px 0;" in markup_js
    assert "dialog.v9-markup-dialog .v9-markup-tools .v9-markup-btn::after" in markup_js

    notif_css = _read_css("v9_notifications.css")
    notif_coarse = _extract_block(notif_css[notif_css.index("@layer utilities") :], "@media (pointer: coarse)")
    assert "block-size: 24px;" in _extract_block(notif_coarse, ":is(#v9SettingsNotificationsMount, dialog#v9LeaseApprovalDialog) .v9-approval-pill {")
    assert "inset: -11px 0;" in _extract_block(notif_coarse, ".v9-approval-pill::after {")
    assert "block-size: 28px;" in _extract_block(notif_coarse, ":is(dialog#v9ProfileDrawer #v9SettingsPanelNotifications,")
    assert "inset: -9px -2px;" in _extract_block(notif_coarse, ".v9-notif-card .v9-nav-btn::after,")
    assert "block-size: 34px;" in _extract_block(notif_coarse, ":is(#v9SettingsNotificationsMount, .v9-notif-card) :is(.v9-input,")

    pk_css = _read_css("v9_passkeys.css")
    pk_coarse = _extract_block(pk_css[pk_css.index("@layer utilities") :], "@media (pointer: coarse)")
    assert "block-size: 24px;" in _extract_block(pk_coarse, ":is(#v9SettingsPasskeysMount, #v9ProfilePasskeysMount, #v9ActiveLeasesMount, #v9SecurityTimeoutsMount, .v9-passkeys-section) :is(.v9-lease-pill, .v9-approval-pill),")
    assert "inset: -11px 0;" in _extract_block(pk_coarse, ".v9-lease-pill::after,")
    assert "block-size: 28px;" in _extract_block(pk_coarse, ":is(dialog#v9ProfileDrawer #v9SettingsPanelSecurity,")
    pk_btn_after = _extract_block(pk_coarse, ":is(.v9-passkeys-section, #v9SettingsPasskeysMount, #v9ProfilePasskeysMount, #v9ActiveLeasesMount, #v9SecurityTimeoutsMount) :is(.v9-nav-btn, .v9-pk-btn, .v9-lease-btn)::after,")
    assert "inset: -9px -2px;" in pk_btn_after and ".v9-pk-lease-hdr .v9-nav-btn::after" in pk_btn_after
    assert "block-size: 34px;" in _extract_block(pk_coarse, ":is(#v9SettingsPasskeysMount, #v9ProfilePasskeysMount, #v9ActiveLeasesMount, #v9SecurityTimeoutsMount, .v9-passkeys-section)\n    :is(#v9PasskeyLabelInput,")


def test_pass2a_node_vm_drawer_tabs_and_backdrop(tmp_path: Path) -> None:
    """Verify horizontal drawer tab scroll, zero scrollIntoView calls, and backdrop pointerdown guard."""
    body = r"""
V9.state = { demoMode: false, sessionUnlocked: true, unlocked: true };
const drawer = document.getElementById("v9ProfileDrawer");
const drawerBody = drawer.querySelector(".v9-drawer-body");
const drawerNav = document.getElementById("v9DrawerNavTabs");

V9.ProfileDrawer.openSection("profile");
drawerBody.scrollTop = 240;
V9.ProfileDrawer.switchSection("issue");
const afterIssue = {
  scrollTop: drawerBody.scrollTop,
  drawerScrollLeft: drawerNav.scrollLeft,
  scrollIntoViewCalls,
  activeIssue: document.getElementById("v9DrawerTabIssue").getAttribute("aria-selected"),
};
V9.ProfileDrawer.switchSection("profile");
const afterBackProfile = { drawerScrollLeft: drawerNav.scrollLeft, scrollIntoViewCalls };

drawerBody.dispatchEvent({ type: "pointerdown", target: drawerBody, clientX: 200, clientY: 200 });
drawer.dispatchEvent({ type: "click", target: drawer, clientX: 10, clientY: 120 });
const openAfterInsideDragOut = V9.ProfileDrawer.isOpen();

drawer.dispatchEvent({ type: "pointerdown", target: drawer, clientX: 10, clientY: 120 });
drawer.dispatchEvent({ type: "click", target: drawer, clientX: 10, clientY: 120 });
const openAfterOutsideDownClick = V9.ProfileDrawer.isOpen();

V9.ProfileDrawer.openSection("settings");
drawer.dispatchEvent({ type: "click", target: drawer, clientX: 10, clientY: 120 });
const openAfterSyntheticClick = V9.ProfileDrawer.isOpen();

console.log(JSON.stringify({
  afterIssue, afterBackProfile, openAfterInsideDragOut, openAfterOutsideDownClick, openAfterSyntheticClick,
}));
"""
    out = _run_node_vm(tmp_path, "pass2a_drawer_vm.cjs", body)
    assert out["afterIssue"]["scrollTop"] == 0
    assert out["afterIssue"]["drawerScrollLeft"] > 0
    assert out["afterIssue"]["activeIssue"] == "true"
    assert out["afterBackProfile"]["drawerScrollLeft"] == 0
    assert out["afterBackProfile"]["scrollIntoViewCalls"] == 0
    assert out["openAfterInsideDragOut"] is True
    assert out["openAfterOutsideDownClick"] is False
    assert out["openAfterSyntheticClick"] is False


def test_pass2a_node_vm_settings_row_and_notifications_coalescing(tmp_path: Path) -> None:
    """Verify horizontal settings subtab scroll, switch-row hint delegation, and notification single-flight sync."""
    body = r"""
let fetchCount = 0;
const pendingResolvers = [];
ctx.fetch = async () => {
  fetchCount += 1;
  return new Promise((resolve) => {
    pendingResolvers.push((payload) => resolve({ ok: true, status: 200, async json() { return payload; } }));
  });
};
V9.state = { demoMode: false, sessionUnlocked: true, unlocked: true };
const settingsNav = document.getElementById("v9SettingsTablist");

V9.ProfileDrawer.openSection("settings");
V9.Settings.setActiveTab("budget");
const settingsBudgetScroll = settingsNav.scrollLeft;
V9.Settings.setActiveTab("appearance");
const settingsBackScroll = settingsNav.scrollLeft;
const scrollIntoViewAfterSettings = scrollIntoViewCalls;

const paperHint = document.getElementById("v9PaperHint");
const paperLbl = document.getElementById("v9PaperLbl");
const paperSwitch = document.getElementById("v9PaperSurfaceToggle");
let switchClicks = 0;
paperSwitch.addEventListener("click", () => { switchClicks += 1; });
paperHint.dispatchEvent({ type: "click", target: paperHint });
const afterHint1 = { checked: paperSwitch.checked, switchClicks };
paperHint.dispatchEvent({ type: "click", target: paperHint });
const afterHint2 = { checked: paperSwitch.checked, switchClicks };
paperLbl.dispatchEvent({ type: "click", target: paperLbl });
const afterLabelClick = { checked: paperSwitch.checked, switchClicks };

const mount = document.getElementById("v9SettingsNotificationsMount");
V9.Notifications.renderSettingsPanel();
const initialUrlInput = document.getElementById("v9WebhookUrl");
initialUrlInput.value = "https://hooks.example.test/draft";
initialUrlInput.focus();

const p1 = V9.Notifications.syncSettingsSection();
const p2 = V9.Notifications.syncSettingsSection();
const samePromise = p1 === p2;
const childrenDuringFetch = mount.children.length;
const fetchCountConcurrent = fetchCount;
pendingResolvers.shift()({ ok: true, triggers: {}, push: { subscriptions: [] }, webhook: { url: "https://hooks.example.test/server", enabled: true } });
await p1;
const keptInputWhileFocused = document.getElementById("v9WebhookUrl") === initialUrlInput;
const keptDraftValue = document.getElementById("v9WebhookUrl").value;

initialUrlInput.blur();
const p3 = V9.Notifications.syncSettingsSection();
pendingResolvers.shift()({ ok: true, triggers: {}, push: { subscriptions: [] }, webhook: { url: "https://hooks.example.test/server", enabled: true } });
await p3;
const updatedValueAfterBlur = document.getElementById("v9WebhookUrl").value;

console.log(JSON.stringify({
  settingsBudgetScroll, settingsBackScroll, scrollIntoViewAfterSettings,
  afterHint1, afterHint2, afterLabelClick, samePromise, childrenDuringFetch, fetchCountConcurrent,
  keptInputWhileFocused, keptDraftValue, fetchCountAfterBlur: fetchCount, updatedValueAfterBlur,
}));
"""
    out = _run_node_vm(tmp_path, "pass2a_settings_notif_vm.cjs", body)
    assert out["settingsBudgetScroll"] > 0
    assert out["settingsBackScroll"] == 0
    assert out["scrollIntoViewAfterSettings"] == 0
    assert out["afterHint1"] == {"checked": True, "switchClicks": 1}
    assert out["afterHint2"] == {"checked": False, "switchClicks": 2}
    assert out["afterLabelClick"] == {"checked": False, "switchClicks": 2}
    assert out["samePromise"] is True
    assert out["childrenDuringFetch"] > 0
    assert out["fetchCountConcurrent"] == 1
    assert out["keptInputWhileFocused"] is True
    assert out["keptDraftValue"] == "https://hooks.example.test/draft"
    assert out["fetchCountAfterBlur"] == 2
    assert out["updatedValueAfterBlur"] == "https://hooks.example.test/server"
