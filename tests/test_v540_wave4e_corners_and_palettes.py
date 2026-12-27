#!/usr/bin/env python3
"""tests/test_v540_wave4e_corners_and_palettes.py -- Release 5-4 Pass 4 Corners & Four-Palette Suite."""
from __future__ import annotations

import json, math, re, subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR, V9_DIR = REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")
PALETTES = ("maritime", "fjord", "jade", "telemetry")
PASS4_FILES = (
    "web/v9/v9_corners.css", "web/v9/v9_palettes.css", "web/v9/v9_state.js",
    "web/v9/v9_settings.js", "web/v9/v9_app.js", "web/v9/v9_live_quota.js",
    "web/v9/v9_ui_shared.js", "web/v9/index.html", "web/index.html",
)
PASS4_CSS_FILES = (
    "web/v9/v9_corners.css", "web/v9/v9_palettes.css", "web/v9/vendor/quiet-ui-tokens.css",
    "web/v9/v9_shell.css", "web/v9/v9_cockpit.css", "web/v9/v9_settings.css", "web/v9/v9_catalog_banner.css",
    "web/v9/v9_analytics.css", "web/v9/v9_errors_drawer.css", "web/v9/v9_git_rail.css",
    "web/v9/v9_tables_and_rail.css", "web/v9/v9_tables_singleline.css", "web/v9/v9_profile_drawer.css",
    "web/v9/v9_billing_client.css",
)


def _wcag_contrast(fg_hex: str, bg_hex: str) -> float:
    def _lum(hx: str) -> float:
        cs = [int(hx.lstrip("#")[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in cs]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    l1, l2 = _lum(fg_hex), _lum(bg_hex)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def _oklab_dist(h1: str, h2: str) -> float:
    def _lab(hx: str) -> tuple[float, float, float]:
        r, g, b = [int(hx.lstrip("#")[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lr, lg, lb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
        l = (0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb) ** (1 / 3)
        m = (0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb) ** (1 / 3)
        s = (0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb) ** (1 / 3)
        return (
            (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s) * 100.0,
            (1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s) * 100.0,
            (0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s) * 100.0,
        )

    return math.sqrt(sum((a - b) ** 2 for a, b in zip(_lab(h1), _lab(h2))))


def _extract_css_block(css_text: str, marker: str) -> str:
    idx = css_text.find(marker)
    assert idx != -1, f"Missing CSS block marker: {marker}"
    open_b = css_text.find("{", idx)
    assert open_b != -1
    depth = 0
    for pos in range(open_b, len(css_text)):
        if css_text[pos] == "{":
            depth += 1
        elif css_text[pos] == "}":
            depth -= 1
            if depth == 0:
                return css_text[open_b + 1 : pos]
    raise AssertionError(f"Unclosed CSS block for {marker}")


def _parse_palette_vars(blk: str) -> dict[str, str]:
    raw = dict(re.findall(r"(--v9-[a-z0-9-]+)\s*:\s*([^;]+);", blk))

    def _res(val: str, seen: frozenset[str] = frozenset()) -> str:
        m = re.fullmatch(r"var\((--v9-[a-z0-9-]+)(?:,\s*([^)]+))?\)", val.strip())
        if not m or m.group(1) in seen or m.group(1) not in raw:
            return val.strip()
        return _res(raw[m.group(1)], seen | {m.group(1)})

    return {k: _res(v) for k, v in raw.items()}


_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, cssVars = {}, rafQueue = [];
let nextRafId = 1;
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const negs = [], core = part.replace(/:not\(([^)]+)\)/gi, (_, x) => { negs.push(x.trim()); return ""; });
  if (core && core !== "*") {
    const toks = core.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
    if (!toks || toks.join("") !== core) return false;
    const ok = toks.every((tok) => tok.startsWith("#") ? n.id === tok.slice(1) : (tok.startsWith(".") ? n.classList.contains(tok.slice(1)) : (tok.startsWith("[") ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === tok.toUpperCase())));
    if (!ok) return false;
  }
  return negs.every((sel) => (sel === ":disabled" ? !n.disabled : !matchSimple(n, sel)));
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
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, removeProperty(k) { delete styleObj[k]; }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get nextSibling() { const k = this.parentElement?.children; const i = k ? k.indexOf(this) : -1; return i >= 0 && i + 1 < k.length ? k[i + 1] : null; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false,
    scrollLeft: 0, scrollTop: 0, scrollWidth: 0, clientWidth: 480, clientHeight: 200, _text: "", _html: "",
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); this.children = []; },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k in { open: 1, hidden: 1, disabled: 1 }) node[k] = true; if (k === "value") node.value = s; if (k.startsWith("data-")) node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())] = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return (k in { open: 1, hidden: 1, disabled: 1 }) ? Boolean(node[k] || k in attrs) : k in attrs; },
    removeAttribute(k) { delete attrs[k]; if (k in { open: 1, hidden: 1, disabled: 1 }) node[k] = false; if (k.startsWith("data-")) delete node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())]; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const idx = ref ? node.children.indexOf(ref) : -1; if (idx >= 0) node.children.splice(idx, 0, c); else node.children.push(c); return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", ""), head = mkEl("head", "");
const document = {
  documentElement: docEl, head, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""),
  querySelectorAll: (s) => walk(body).concat(walk(head)).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { const o = Object.assign({ target: document.activeElement || body, preventDefault() {}, stopPropagation() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, Error, encodeURIComponent,
  HTMLDialogElement: { prototype: { closedBy: "any" } }, Headers: function(h) { return Object.assign({}, h || {}); },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); }, CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  getComputedStyle: () => ({ getPropertyValue: (k) => cssVars[k] || "" }), matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} }, navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 1280, innerHeight: 840, location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, scrollTo() {},
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  requestAnimationFrame: (fn) => { const id = nextRafId++; rafQueue.push({ id, fn }); return id; }, cancelAnimationFrame: (id) => { const i = rafQueue.findIndex((x) => x.id === id); if (i >= 0) rafQueue.splice(i, 1); },
  setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, cls, attrs) => { const n = mkEl(tag, id); if (cls) n.className = cls; if (attrs) Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); (parent || body).appendChild(n); return n; };
const flushRaf = () => { const run = rafQueue.splice(0, rafQueue.length); run.forEach((x) => x.fn(16)); return run.length; };
"""


def _run_node_script(script_body: str) -> dict[str, Any]:
    full_js = (
        _NODE_VM_BASE
        + "\nconst loadV9 = (f) => vm.runInNewContext(fs.readFileSync("
        + json.dumps(str(V9_DIR))
        + ' + "/" + f, "utf8"), ctx);\n(async () => {\n'
        + script_body
        + "\n})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_wave4e_hygiene_zero_important_emojis_and_registration() -> None:
    """Verify <=500L budgets (v9_state<=200, self<=450), zero !important/emojis, and asset registration."""
    for rel in PASS4_FILES:
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        lines, cap = len(txt.splitlines()), (200 if rel == "web/v9/v9_state.js" else 500)
        assert lines <= cap, f"{rel} exceeded {cap} lines ({lines})"
        assert not EMOJI_RE.findall(txt), f"Emoji/pictograph found in {rel}"

    self_txt = Path(__file__).read_text(encoding="utf-8")
    assert len(self_txt.splitlines()) <= 450, "Test file exceeded 450-line budget"
    assert not EMOJI_RE.findall(self_txt)

    for rel in PASS4_CSS_FILES:
        assert "!important" not in (REPO_ROOT / rel).read_text(encoding="utf-8"), f"Forbidden !important in {rel}"
    assert (WEB_DIR / "index.html").read_text(encoding="utf-8") == (V9_DIR / "index.html").read_text(encoding="utf-8")

    b_txt = (REPO_ROOT / "scripts/build_web_bundles.py").read_text(encoding="utf-8")
    m_spec = re.search(r'\("v9_studio_css",\s*"css",\s*\((.*?)\)\)', b_txt, re.DOTALL)
    assert m_spec
    spec_items = re.findall(r'"(web/v9/[^"]+)"', m_spec.group(1))
    assert spec_items.index("web/v9/v9_corners.css") > spec_items.index("web/v9/v9_workbench_chrome.css")

    wr_txt = (REPO_ROOT / "src/agy_nexus/web_routes.py").read_text(encoding="utf-8")
    m_pwa = re.search(r"PWA_ASSETS:\s*dict\[str,\s*bytes\]\s*=\s*\{(.*?)\n\}", wr_txt, re.DOTALL)
    assert m_pwa
    pwa_css = re.findall(r'"(v9/[^"]+\.css)"', m_pwa.group(1))
    assert pwa_css.index("v9/v9_corners.css") > pwa_css.index("v9/v9_workbench_chrome.css")

    sources = json.loads((V9_DIR / "dist/bundle_manifest.json").read_text(encoding="utf-8"))["bundles"]["v9_studio_css"]["sources"]
    assert sources.index("web/v9/v9_corners.css") > sources.index("web/v9/v9_workbench_chrome.css")


def test_wave4e_corners_boot_hydration_and_settings_dom() -> None:
    """Verify HTML default data-corners='sharp', <head> hydration script, and #v9CornersGroup UI."""
    html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert re.search(r'<html\b[^>]*\bdata-corners="sharp"', html)
    head_m = re.search(r"<head>.*?<script>(.*?)</script>.*?</head>", html, re.DOTALL)
    assert head_m and "nexus_v9_corners" in head_m.group(1) and '"sharp"' in head_m.group(1)

    out = _run_node_script(f"""
seed("meta", "", head, "", {{ name: "theme-color", content: "#FFFFFF" }});
seed("meta", "", head, "", {{ name: "color-scheme", content: "light" }});
const res = {{}};
for (const v of [null, "sharp", "subtle", "rounded", "soft", "bogus"]) {{
  if (v === null) delete store.nexus_v9_corners; else store.nexus_v9_corners = v;
  docEl.removeAttribute("data-corners");
  vm.runInNewContext({json.dumps(head_m.group(1))}, ctx);
  res[String(v)] = docEl.getAttribute("data-corners");
}}
console.log(JSON.stringify(res));
""")
    assert out == {"null": "sharp", "sharp": "sharp", "subtle": "subtle", "rounded": "rounded", "soft": "sharp", "bogus": "sharp"}

    app_m = re.search(r'<(?:div|section) id="v9SettingsPanelAppearance"[^>]*>(.*?)<(?:div|section) id="v9SettingsPanelSecurity"', html, re.DOTALL)
    assert app_m
    app_html = app_m.group(1)
    assert 0 < app_html.find('id="v9DensityGroup"') < app_html.find('id="v9CornersGroup"')
    grp_m = re.search(r'<div id="v9CornersGroup"[^>]*>(.*?)</div>', app_html, re.DOTALL)
    assert grp_m
    assert re.findall(r'<button[^>]*data-v9-corners="([^"]+)"[^>]*aria-pressed="([^"]+)"', grp_m.group(1)) == [
        ("sharp", "true"), ("subtle", "false"), ("rounded", "false"),
    ]


def test_wave4e_node_vm_corners_state_settings_and_app_sync() -> None:
    """Verify V9.applyCorners, #v9CornersGroup toggles, fallback dispatch, and v9_app.js boot/layout hooks."""
    out = _run_node_script(r"""
const dlg = seed("dialog", "v9ProfileDrawer", body, "v9-profile-drawer");
const pSet = seed("section", "v9DrawerPanelSettings", dlg, "v9-drawer-panel", { "data-drawer-panel": "settings" });
const sApp = seed("div", "v9SettingsPanelAppearance", pSet, "v9-settings-panel", { role: "tabpanel" });
const cGrp = seed("div", "v9CornersGroup", sApp, "v9-app-seg", { role: "group" });
const bSh = seed("button", "v9CornerSharp", cGrp, "v9-app-btn", { type: "button", "data-v9-corners": "sharp", "aria-pressed": "true" });
const bSu = seed("button", "v9CornerSubtle", cGrp, "v9-app-btn", { type: "button", "data-v9-corners": "subtle", "aria-pressed": "false" });
const bRo = seed("button", "v9CornerRounded", cGrp, "v9-app-btn", { type: "button", "data-v9-corners": "rounded", "aria-pressed": "false" });
const evs = [];
ctx.addEventListener("v9-corners-changed", (ev) => evs.push(ev?.detail?.corners ?? null));
const snap = (k) => ({ st: V9.state.corners, attr: docEl.getAttribute("data-corners"), ls: store.nexus_v9_corners || null, pressed: [bSh.getAttribute("aria-pressed"), bSu.getAttribute("aria-pressed"), bRo.getAttribute("aria-pressed")], evs: evs.slice(k) });

loadV9("v9_state.js");
const V9 = ctx.AgyV9, initSnap = snap(0);
V9.applyCorners("subtle"); const afterSubtle = snap(0);
V9.applyCorners("rounded"); const afterRounded = snap(1);
V9.applyCorners("sharp"); const afterSharp = snap(2);
V9.applyCorners("bad_val"); const afterBad = snap(3);

loadV9("v9_settings.js"); V9.Settings.bindEvents();
let base = evs.length; bSu.click(); const clickSubtle = snap(base);
base = evs.length; bRo.click(); const clickRounded = snap(base);
base = evs.length; bSh.click(); const clickSharp = snap(base);
delete V9.applyCorners; V9.Settings.bindEvents();
base = evs.length; bRo.click(); const fallbackRounded = snap(base);
console.log(JSON.stringify({ initSnap, afterSubtle, afterRounded, afterSharp, afterBad, clickSubtle, clickRounded, clickSharp, fallbackRounded }));
""")
    assert out["initSnap"] == {"st": "sharp", "attr": "sharp", "ls": None, "pressed": ["true", "false", "false"], "evs": []}
    assert out["afterSubtle"] == {"st": "subtle", "attr": "subtle", "ls": "subtle", "pressed": ["false", "true", "false"], "evs": ["subtle"]}
    assert out["afterRounded"] == {"st": "rounded", "attr": "rounded", "ls": "rounded", "pressed": ["false", "false", "true"], "evs": ["rounded"]}
    assert out["afterSharp"] == {"st": "sharp", "attr": "sharp", "ls": "sharp", "pressed": ["true", "false", "false"], "evs": ["sharp"]}
    assert out["afterBad"] == {"st": "sharp", "attr": "sharp", "ls": "sharp", "pressed": ["true", "false", "false"], "evs": ["sharp"]}
    assert out["clickSubtle"] == out["afterSubtle"] and out["clickRounded"] == out["afterRounded"]
    assert out["clickSharp"] == out["afterSharp"] and out["fallbackRounded"] == out["afterRounded"]

    app_out = _run_node_script(r"""
store.nexus_v9_corners = "rounded";
seed("section", "v9AuthOverlay", body); seed("div", "v9AppShell", body); seed("section", "v9AnalyticsView", body);
loadV9("v9_state.js");
const V9 = ctx.AgyV9;
let hmCalls = 0, syncCalls = 0, realignCalls = 0, pacerCalls = 0, wireCalls = 0, billCalls = 0;
V9.Heatmap = { renderHeatmap() { hmCalls += 1; } };
V9.Charts = { syncChartsOnLayout() { syncCalls += 1; }, scheduleRealign() { realignCalls += 1; }, renderWireChart() { wireCalls += 1; } };
V9.LiveQuota = { resizePacerCharts() { pacerCalls += 1; } };
V9.BillingClient = { resizeCharts() { billCalls += 1; } };
loadV9("v9_app.js");
const bootAttr = docEl.getAttribute("data-corners");
V9.state.bundle = { period: {} }; V9.state.cockpitView = "analytics"; V9.state.surfaceView = "analytics";
ctx.dispatchEvent(new ctx.CustomEvent("v9-corners-changed", { detail: { corners: "subtle" } })); flushRaf();
const afterAnalytics = { hmCalls, syncCalls, realignCalls, pacerCalls };
V9.state.cockpitView = "billing"; V9.state.surfaceView = "billing";
ctx.dispatchEvent(new ctx.CustomEvent("v9-corners-changed", { detail: { corners: "sharp" } })); flushRaf();
console.log(JSON.stringify({ bootAttr, afterAnalytics, afterBilling: { wireCalls, billCalls } }));
""")
    assert app_out == {"bootAttr": "rounded", "afterAnalytics": {"hmCalls": 1, "syncCalls": 1, "realignCalls": 1, "pacerCalls": 1}, "afterBilling": {"wireCalls": 1, "billCalls": 1}}


def test_wave4e_concentric_radius_tokens_and_flush_sharp_invariant() -> None:
    """Verify quiet-ui-tokens corner dial stops, scoped v9_corners.css rules, and zero max(2px,...) trough clamps."""
    tok_css = (V9_DIR / "vendor/quiet-ui-tokens.css").read_text(encoding="utf-8")
    sharp_blk = _extract_css_block(tok_css, ':root[data-corners="sharp"]')
    subtle_blk = _extract_css_block(tok_css, ':root[data-corners="subtle"]')
    rounded_blk = _extract_css_block(tok_css, ':root[data-corners="rounded"]')
    for tok in ("--radius-card: 0px;", "--radius-sm: 0px;", "--radius-xs: 0px;", "--radius-inner: 0px;", "--radius-trough-pill: 0px;"):
        assert tok in sharp_blk, f"Missing {tok} in sharp tokens"
    assert "--radius-card: 6px;" in subtle_blk and "--radius-sm: 4px;" in subtle_blk
    assert "--radius-card: 12px;" in rounded_blk and "--radius-sm: 8px;" in rounded_blk

    cor_css = (V9_DIR / "v9_corners.css").read_text(encoding="utf-8")
    assert "--pane-radius: var(--radius-card, 0px);" in cor_css and "--pane-radius: var(--radius-card);" in cor_css
    assert "border-radius: var(--radius-inner);" in cor_css
    for rule_m in re.finditer(r"([^{}]+)\{[^{}]*border-(?:[a-z-]+-)?radius\s*:\s*([^;]+);", cor_css):
        sel, val = rule_m.group(1).strip(), rule_m.group(2).strip()
        if sel == "#v9PoolPopover":
            assert val == "var(--radius-card)"
        else:
            assert ':root:is([data-corners="subtle"], [data-corners="rounded"])' in sel, f"Unscoped radius rule: {sel}"

    drawer_props = ("border-start-start-radius: var(--pane-radius);", "border-end-start-radius: var(--pane-radius);", "border-start-end-radius: 0;", "border-end-end-radius: 0;")
    for mq, sel, props in (
        ("min-width: 780px", "dialog#v9ProfileDrawer", ("border-radius: var(--pane-radius);", "overflow: hidden;")),
        ("min-width: 680px", "dialog.v9-drops-drawer", drawer_props),
        ("max-width: 779px", "dialog#v9ProfileDrawer", ("border-radius: 0;",)),
        ("max-width: 679px", "dialog.v9-drops-drawer", ("border-radius: 0;",)),
    ):
        blks = re.findall(rf"@media \({re.escape(mq)}\)\s*\{{(.*?)\n  \}}", cor_css, re.DOTALL)
        rules = [m.group(1) for b in blks for m in re.finditer(rf"{re.escape(sel)}[^{{]*\{{([^}}]*)\}}", b)]
        assert any(all(p in r for p in props) for r in rules), f"Missing {sel} rules in @media ({mq})"

    for fname, marker in (
        ("v9_shell.css", ".va-tb-group .va-tb-btn"), ("v9_shell.css", ".v9-seg-btn {"),
        ("v9_cockpit.css", "#v9Row2Right .va-tb-group .va-tb-btn"),
        ("v9_settings.css", ".v9-app-btn, .v9-seg .v9-seg-btn"),
        ("v9_catalog_banner.css", ".v9-topbar .v9-topbar-right .va-tb-group .va-tb-btn"),
    ):
        txt = (V9_DIR / fname).read_text(encoding="utf-8")
        assert "max(2px" not in txt, f"Forbidden max(2px,...) clamp in {fname}"
        assert "border-radius: var(--radius-trough-pill" in _extract_css_block(txt, marker), f"Missing --radius-trough-pill in {fname} {marker}"


def test_wave4e_four_palettes_wcag_oklab_and_html_dots() -> None:
    """Verify WCAG >=4.5:1 primary accents, Jade green, Fjord vs Telemetry separation, OKLab distances, and HTML dots."""
    pal_css = (V9_DIR / "v9_palettes.css").read_text(encoding="utf-8")
    layered_css, unlayered_css = pal_css.split("/* Unlayered accent", 1)
    html = (V9_DIR / "index.html").read_text(encoding="utf-8")

    parsed: dict[str, dict[str, dict[str, str]]] = {"light": {}, "dark": {}}
    for mode, mk in (("light", lambda p: f'[data-palette="{p}"]'), ("dark", lambda p: f'[data-theme="dark"][data-palette="{p}"]')):
        bgs = ("#FFFFFF", "#F6F4EF") if mode == "light" else ("#161513", "#090D16")
        for pal in PALETTES:
            vars_map = _parse_palette_vars(_extract_css_block(layered_css, mk(pal)))
            un_vars = _parse_palette_vars(_extract_css_block(unlayered_css, mk(pal)))
            parsed[mode][pal] = vars_map
            for k in ("--v9-g-1", "--v9-pool-gemini", "--v9-pool-api"):
                assert un_vars[k] == vars_map[k]
            for bg in bgs:
                assert _wcag_contrast(vars_map["--v9-g-1"], bg) >= 4.5, f"{mode} {pal} --v9-g-1 failed >=4.5:1 on {bg}"

            adj = [_oklab_dist(vars_map[f"--v9-series-{i}"], vars_map[f"--v9-series-{i + 1}"]) for i in range(7)]
            assert min(adj) >= 3.8, f"{mode} {pal} adjacent series OKLab too close: {min(adj):.2f}"
            mw = [vars_map[k] for k in ("--v9-g-1", "--v9-g-2", "--v9-g-3", "--v9-series-3", "--v9-series-6", "--v9-p-1", "--v9-p-2", "--v9-api-1")]
            assert min(_oklab_dist(mw[i], mw[j]) for i in range(len(mw)) for j in range(i + 1, len(mw))) >= 3.8

        f_v, t_v = parsed[mode]["fjord"], parsed[mode]["telemetry"]
        assert f_v["--v9-g-2"] != t_v["--v9-g-2"]
        deltas = [_oklab_dist(f_v[f"--v9-heat-{i}"], t_v[f"--v9-heat-{i}"]) for i in range(1, 5)]
        assert sum(deltas) / 4.0 >= 6.0 and sum(deltas[:3]) / 3.0 >= 6.0 and sum(deltas[1:]) / 3.0 >= 6.0

        jg = parsed[mode]["jade"]["--v9-g-1"]
        r, g, b = [int(jg.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)]
        assert jg not in ("#1D4ED8", "#2563EB", "#60A5FA") and g > r and g >= b

    for pal in PALETTES:
        m = re.search(rf'<button[^>]*data-v9-palette="{pal}"[^>]*>(.*?)</button>', html, re.DOTALL)
        assert m
        dots = [hx.upper() for hx in re.findall(r'style="background:(#[0-9A-Fa-f]{6})"', m.group(1))]
        expected = [parsed["light"][pal][k].upper() for k in ("--v9-g-1", "--v9-g-2", "--v9-g-3", "--v9-p-1", "--v9-p-2", "--v9-api-1")]
        assert dots == expected, f"HTML dot mismatch for {pal}: {dots} != {expected}"


def test_wave4e_node_vm_live_quota_and_project_session_colors() -> None:
    """Verify LiveQuota pool colors/unsafe fallbacks and UiShared PALETTE_FALLBACKS vs CSS --v9-series-0..9."""
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_live_quota.js");
const V9 = ctx.AgyV9;
const setEnv = (theme, pal, vars) => {
  docEl.setAttribute("data-theme", theme); docEl.setAttribute("data-palette", pal);
  V9.state.theme = theme; V9.state.palette = pal;
  Object.keys(cssVars).forEach((k) => delete cssVars[k]); Object.assign(cssVars, vars || {});
};
const sampleOpt = () => ({ grid: {}, xAxis: {}, yAxis: {}, series: [{ id: "google_5h", name: "Gemini", lineStyle: {}, itemStyle: {} }, { id: "partner_5h", name: "Partner", lineStyle: {}, itemStyle: {} }, { id: "api_5h", name: "API", lineStyle: {}, itemStyle: {} }] });

setEnv("white", "jade", { "--v9-pool-gemini": "#047857", "--v9-pool-partner": "#701A75", "--v9-pool-api": "#A16207" });
const jLight = V9.LiveQuota.tunePacerOption(sampleOpt(), 440, document, {});
setEnv("dark", "jade", { "--v9-pool-gemini": "#34D399", "--v9-pool-partner": "#E879F9", "--v9-pool-api": "#FACC15" });
const jDark = V9.LiveQuota.tunePacerOption(sampleOpt(), 440, document, {});
setEnv("white", "maritime", { "--v9-pool-gemini": "expression(alert(1))", "--v9-pool-partner": "javascript:alert(1)", "--v9-pool-api": "javascript:void(0)" });
const unsafeLight = V9.LiveQuota.tunePacerOption(sampleOpt(), 440, document, { poolGemini: "expression(1)", poolPartner: "javascript:bad()", poolApi: "expression(2)" });
setEnv("dark", "maritime", { "--v9-pool-gemini": "javascript:alert(1)", "--v9-pool-partner": "expression(alert(1))", "--v9-pool-api": "expression(0)" });
const unsafeDark = V9.LiveQuota.tunePacerOption(sampleOpt(), 440, document, {});

const bundle = { project_hierarchy: { top_projects: [{ project_id: "p0" }, { project_id: "p1" }] } };
setEnv("white", "maritime", { "--v9-series-0": "#112233", "--v9-series-1": "#445566" });
const marProj = [V9.UiShared.resolveProjectColor(bundle, "p0"), V9.UiShared.resolveProjectColor(bundle, "p1")];
setEnv("white", "fjord", { "--v9-series-0": "#355C7D", "--v9-series-1": "#2E7D6B", "--v9-g-1": "#355C7D", "--v9-g-2": "#5E7599" });
const fjordProj = [V9.UiShared.resolveProjectColor(bundle, "p0"), V9.UiShared.resolveProjectColor(bundle, "p1")];
const fjordSess = [V9.getSessionPoolColor({ dominant_pool: "google", window_steps: 5 }, 0), V9.getSessionPoolColor({ dominant_pool: "google", window_steps: 5 }, 1)];
setEnv("white", "jade", { "--v9-series-0": "#047857", "--v9-g-1": "#047857" });
const jadeProj0 = V9.UiShared.resolveProjectColor(bundle, "p0"), jadeSess0 = V9.getSessionPoolColor({ dominant_pool: "google", window_steps: 5 }, 0);
setEnv("dark", "telemetry", { "--v9-series-0": "#56B4E9", "--v9-g-1": "#56B4E9" });
const telProj0 = V9.UiShared.resolveProjectColor(bundle, "p0"), telSess0 = V9.getSessionPoolColor({ dominant_pool: "google", window_steps: 5 }, 0);

const b10 = { project_hierarchy: { top_projects: Array.from({ length: 10 }, (_, i) => ({ project_id: `p${i}` })) } }, fb = {};
for (const [mode, th] of [["light", "white"], ["dark", "dark"]]) {
  fb[mode] = {};
  for (const pal of ["fjord", "jade", "telemetry"]) { setEnv(th, pal, {}); fb[mode][pal] = Array.from({ length: 10 }, (_, i) => V9.UiShared.resolveProjectColor(b10, `p${i}`)); }
}

console.log(JSON.stringify({
  jLightTok: jLight.tokens, jDarkTok: jDark.tokens,
  jLightSeries: jLight.opt.series.map((s) => s.lineStyle.color), jDarkSeries: jDark.opt.series.map((s) => s.lineStyle.color),
  unsafeLightTok: unsafeLight.tokens, unsafeDarkTok: unsafeDark.tokens,
  unsafeLightSeries: unsafeLight.opt.series.map((s) => s.lineStyle.color), unsafeDarkSeries: unsafeDark.opt.series.map((s) => s.lineStyle.color),
  marProj, fjordProj, fjordSess, jadeProj0, jadeSess0, telProj0, telSess0, fb,
}));
""")
    assert out["jLightTok"] == {"poolGemini": "#047857", "poolPartner": "#701A75", "poolApi": "#A16207"}
    assert out["jLightSeries"] == ["#047857", "#701A75", "#A16207"]
    assert out["jDarkTok"] == {"poolGemini": "#34D399", "poolPartner": "#E879F9", "poolApi": "#FACC15"}
    assert out["jDarkSeries"] == ["#34D399", "#E879F9", "#FACC15"]
    assert out["unsafeLightTok"]["poolGemini"] == "#2563EB" and out["unsafeLightTok"]["poolPartner"] == "#6D28D9" and out["unsafeLightTok"]["poolApi"] in ("#D97706", "#B45309")
    assert out["unsafeLightSeries"] == [out["unsafeLightTok"]["poolGemini"], out["unsafeLightTok"]["poolPartner"], out["unsafeLightTok"]["poolApi"]]
    assert out["unsafeDarkTok"]["poolGemini"] == "#60A5FA" and out["unsafeDarkTok"]["poolPartner"] == "#A78BFA" and out["unsafeDarkTok"]["poolApi"] in ("#F59E0B", "#FBBF24")
    assert out["unsafeDarkSeries"] == [out["unsafeDarkTok"]["poolGemini"], out["unsafeDarkTok"]["poolPartner"], out["unsafeDarkTok"]["poolApi"]]
    assert out["marProj"] == ["#2563EB", "#0D9488"]
    assert out["fjordProj"] == ["#355C7D", "#2E7D6B"] and out["fjordSess"] == ["#355C7D", "#5E7599"]
    assert out["jadeProj0"] == "#047857" and out["jadeSess0"] == "#047857"
    assert out["telProj0"] == "#56B4E9" and out["telSess0"] == "#56B4E9"

    layered_css = (V9_DIR / "v9_palettes.css").read_text(encoding="utf-8").split("/* Unlayered accent", 1)[0]
    for mode, mk in (("light", lambda p: f'[data-palette="{p}"]'), ("dark", lambda p: f'[data-theme="dark"][data-palette="{p}"]')):
        for pal in ("fjord", "jade", "telemetry"):
            vars_map = _parse_palette_vars(_extract_css_block(layered_css, mk(pal)))
            assert [c.upper() for c in out["fb"][mode][pal]] == [vars_map[f"--v9-series-{i}"].upper() for i in range(10)], f"PALETTE_FALLBACKS mismatch: {mode} {pal}"
