#!/usr/bin/env python3
"""tests/test_v540_wave5_stage_billing_pacer_and_typography.py -- Release 5-4 Wave 5 Contracts."""
from __future__ import annotations

import json, math, re, subprocess, sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR, V9_DIR = REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")
PALETTES = ("maritime", "fjord", "jade", "telemetry")


def _wcag_contrast(fg_hex: str, bg_hex: str) -> float:
    def _lum(hx: str) -> float:
        cs = [int(hx.lstrip("#")[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in cs]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    l1, l2 = _lum(fg_hex), _lum(bg_hex)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def _blend_hex(fg_hex: str, bg_hex: str, alpha: float) -> str:
    fg = [int(fg_hex.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)]
    bg = [int(bg_hex.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)]
    return "#{:02X}{:02X}{:02X}".format(*(round(alpha * f + (1.0 - alpha) * b) for f, b in zip(fg, bg)))


def _oklab_dist(h1: str, h2: str) -> float:
    def _lab(hx: str) -> tuple[float, float, float]:
        rgb = [int(hx.lstrip("#")[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lr, lg, lb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        l, m, s = ((0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb) ** (1 / 3), (0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb) ** (1 / 3), (0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb) ** (1 / 3))
        return ((0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s) * 100.0, (1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s) * 100.0, (0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s) * 100.0)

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
        return val.strip() if (not m or m.group(1) in seen or m.group(1) not in raw) else _res(raw[m.group(1)], seen | {m.group(1)})

    return {k: _res(v) for k, v in raw.items()}


_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, sStore = {}, cssVars = {}, rafQueue = [], timerQueue = [];
let nextRafId = 1, nextTimerId = 1, rootFontSize = "16px";
const unescHtml = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID_TAGS = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","polygon"]);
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
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, removeProperty(k) { delete styleObj[k]; }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get nextSibling() { const k = this.parentElement?.children; const i = k ? k.indexOf(this) : -1; return i >= 0 && i + 1 < k.length ? k[i + 1] : null; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false,
    isConnected: true, scrollLeft: 0, scrollTop: 0, scrollWidth: 0, clientWidth: 480, clientHeight: 200, _text: "", _html: "",
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; },
    set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseHtmlFragment(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k in { open: 1, hidden: 1, disabled: 1 }) node[k] = true; if (k === "value") node.value = s; if (k.startsWith("data-")) node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())] = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return (k in { open: 1, hidden: 1, disabled: 1 }) ? Boolean(node[k] || k in attrs) : k in attrs; },
    removeAttribute(k) { delete attrs[k]; if (k in { open: 1, hidden: 1, disabled: 1 }) node[k] = false; if (k.startsWith("data-")) delete node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())]; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const idx = ref ? node.children.indexOf(ref) : -1; if (idx >= 0) node.children.splice(idx, 0, c); else node.children.push(c); return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; }, scrollIntoView() {},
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
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).concat(walk(head)).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { const o = Object.assign({ target: document.activeElement || body, preventDefault() {}, stopPropagation() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  URL, URLSearchParams, Intl, encodeURIComponent, process, console,
  HTMLDialogElement: { prototype: { closedBy: "any" } }, Headers: function(h) { return Object.assign({}, h || {}); },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); }, CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  getComputedStyle: () => ({ get fontSize() { return rootFontSize; }, getPropertyValue: (k) => (k === "font-size" ? rootFontSize : (cssVars[k] || "")) }),
  matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: (k) => (k in sStore ? sStore[k] : null), setItem: (k, v) => { sStore[k] = String(v); }, removeItem: (k) => { delete sStore[k]; } }, navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 1280, innerHeight: 840, location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, scrollTo() {},
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  requestAnimationFrame: (fn) => { const id = nextRafId++; rafQueue.push({ id, fn }); return id; }, cancelAnimationFrame: (id) => { const i = rafQueue.findIndex((x) => x.id === id); if (i >= 0) rafQueue.splice(i, 1); },
  setTimeout: (fn) => { const id = nextTimerId++; timerQueue.push({ id, fn }); return id; }, clearTimeout: (id) => { const i = timerQueue.findIndex((x) => x.id === id); if (i >= 0) timerQueue.splice(i, 1); },
  setInterval: () => 0, clearInterval() {},
};
ctx.window = ctx.globalThis = ctx;
ctx.seed = (tag, id, parent, cls, attrs) => { const n = mkEl(tag, id); if (cls) n.className = cls; if (attrs) Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); (parent || body).appendChild(n); return n; };
ctx.flushTimers = () => { const run = timerQueue.splice(0, timerQueue.length); run.forEach((x) => x.fn()); return run.length; };
ctx.cssVars = cssVars;
ctx.setRootFontSize = (v) => { rootFontSize = v; };
vm.createContext(ctx);
"""


def _run_node_script(script_body: str) -> dict[str, Any]:
    full_js = (
        f'{_NODE_VM_BASE}\nconst loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);\nctx.loadV9 = loadV9;\n'
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_wave5_git_rounded_filter_pill_and_stage_width_tiers() -> None:
    """Verify Git filter pill ::before suppression, wide stage width tiers, Git scoped full-bleed, & Heatmap scaling."""
    git_css, cor_css = (V9_DIR / "v9_git.css").read_text(encoding="utf-8"), (V9_DIR / "v9_corners.css").read_text(encoding="utf-8")
    ana_css, cockpit_css = (V9_DIR / "v9_analytics.css").read_text(encoding="utf-8"), (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8")
    wb_css = (V9_DIR / "v9_workbench_chrome.css").read_text(encoding="utf-8")

    desk_blk = _extract_css_block(git_css, ".v9-git-home-filter .va-tb-btn::before")
    assert "content: none;" in desk_blk and "display: none;" in desk_blk
    mob_blk = _extract_css_block(git_css, "@media (max-width: 767px), (pointer: coarse)")
    assert "content: none;" in _extract_css_block(mob_blk, ".v9-git-home-filter .va-tb-btn::before")
    assert "border-radius: var(--radius-trough" in _extract_css_block(git_css, ".v9-git-home-filter {")
    assert "border-radius: var(--radius-trough-pill" in _extract_css_block(git_css, ".v9-git-home-filter .va-tb-btn {")
    cor_before = _extract_css_block(cor_css, '[data-corners="subtle"] .v9-git-home-filter .va-tb-btn::before')
    assert "content: none;" in cor_before and "display: none;" in cor_before and '[data-corners="rounded"] .v9-git-home-filter .va-tb-btn::before' in cor_css

    assert "--v9-stage-max: 1480px;" in _extract_css_block(ana_css, ":root {")
    assert "--v9-stage-max: 1920px;" in _extract_css_block(ana_css, "@media (min-width: 2200px)")
    assert "--v9-stage-max: 2240px;" in _extract_css_block(ana_css, "@media (min-width: 3200px)")
    for name, css_txt in (("v9_analytics.css", ana_css), ("v9_cockpit.css", cockpit_css), ("v9_workbench_chrome.css", wb_css), ("v9_corners.css", cor_css)):
        assert "var(--v9-stage-max, 1480px)" in css_txt, f"Missing --v9-stage-max in {name}"
    assert "max-inline-size: none;" in _extract_css_block(wb_css, "#v9GitView.v9-cockpit-stage:has(.v9-git-scoped-shell)")
    assert "max-inline-size: none;" in _extract_css_block(cor_css, ':root:is([data-corners="subtle"], [data-corners="rounded"]) #v9GitView.v9-cockpit-stage:has(.v9-git-scoped-shell)')

    hm_out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_heatmap.js");
const V9 = window.AgyV9, host = seed("div", "v9HeatHost", document.body); host.clientWidth = 0;
const g53 = {}, g80 = {};
for (const vw of [1440, 2400, 3400]) { window.innerWidth = vw; g53[vw] = V9.Heatmap.resolveGridGeometry(53, host); g80[vw] = V9.Heatmap.resolveGridGeometry(80, host); }
const series = Array.from({ length: 371 }, (_, i) => ({ date: new Date(Date.UTC(2025, 0, 6 + i)).toISOString().slice(0, 10), weekday: i % 7, steps: (i % 5) + 1, tokens: 100, sessions: 1, level: (i % 4) + 1, future: false, in_window: true }));
const bundle = { period: { horizon_mode: "rolling", start_date: "2025-11-01", end_date: "2026-01-11" }, heatmap_series: series };
V9.state.bundle = bundle; window.innerWidth = 1440; V9.Heatmap.renderHeatmap(bundle);
const beforeW = Number((host.innerHTML.match(/viewBox="0 0 (\d+)/) || [])[1] || 0);
window.innerWidth = 3400; window.dispatchEvent({ type: "resize" }); flushTimers();
console.log(JSON.stringify({ g53, g80, beforeW, afterW: Number((host.innerHTML.match(/viewBox="0 0 (\d+)/) || [])[1] || 0) }));
""")
    g53, g80 = hm_out["g53"], hm_out["g80"]
    assert all(g["cellPx"] <= 18 for g in (*g53.values(), *g80.values()))
    assert g53["1440"]["cellPx"] == 18 and g53["2400"]["cellPx"] == 18 and g80["1440"]["cellPx"] < g80["2400"]["cellPx"] <= g80["3400"]["cellPx"]
    assert g80["1440"]["gridW"] < g80["2400"]["gridW"] <= g80["3400"]["gridW"] and hm_out["afterW"] >= hm_out["beforeW"] > 0


def test_wave5_palettes_contrast_oklab_and_html_dot_parity() -> None:
    """Verify Fjord Dark #CBB2F0 alpha contrast, Jade Dark OKLab>=14, Telemetry accents, HTML dots & PALETTE_FALLBACKS."""
    layered_css, unlayered_css = (V9_DIR / "v9_palettes.css").read_text(encoding="utf-8").split("/* Unlayered accent", 1)
    html = (V9_DIR / "index.html").read_text(encoding="utf-8")

    fjord_dark = _parse_palette_vars(_extract_css_block(layered_css, '[data-theme="dark"][data-palette="fjord"]'))
    assert fjord_dark["--v9-p-1"].upper() == "#CBB2F0" and fjord_dark["--v9-series-2"].upper() == "#CBB2F0"
    for bg in ("#252421", "#1C1B19", "#0F1624"):
        for alpha in (0.55, 0.72):
            assert _wcag_contrast(_blend_hex("#CBB2F0", bg, alpha), bg) >= 3.5

    jade_dark = _parse_palette_vars(_extract_css_block(layered_css, '[data-theme="dark"][data-palette="jade"]'))
    assert jade_dark["--v9-g-1"].upper() == "#34D399" and jade_dark["--v9-g-2"].upper() == "#129D90"
    assert _parse_palette_vars(_extract_css_block(unlayered_css, '[data-theme="dark"][data-palette="jade"]'))["--v9-g-2"].upper() == "#129D90"
    assert _oklab_dist("#129D90", "#34D399") >= 14.0

    tel_l = _parse_palette_vars(_extract_css_block(layered_css, '[data-palette="telemetry"]'))
    tel_d = _parse_palette_vars(_extract_css_block(layered_css, '[data-theme="dark"][data-palette="telemetry"]'))
    assert tel_l["--v9-g-2"].upper() == "#D55E00" and tel_d["--v9-g-2"].upper() == "#FB713A"
    assert _parse_palette_vars(_extract_css_block(unlayered_css, '[data-palette="telemetry"]'))["--v9-g-2"].upper() == "#D55E00"
    assert _parse_palette_vars(_extract_css_block(unlayered_css, '[data-theme="dark"][data-palette="telemetry"]'))["--v9-g-2"].upper() == "#FB713A"

    for pal in PALETTES:
        m = re.search(rf'<button[^>]*data-v9-palette="{pal}"[^>]*>(.*?)</button>', html, re.DOTALL)
        assert m
        dots = [hx.upper() for hx in re.findall(r'class="v9-pal-dot" style="background:(#[0-9A-Fa-f]{6})"', m.group(1))]
        l_vars = _parse_palette_vars(_extract_css_block(layered_css, f'[data-palette="{pal}"]'))
        assert dots == [l_vars[k].upper() for k in ("--v9-g-1", "--v9-g-2", "--v9-g-3", "--v9-p-1", "--v9-p-2", "--v9-api-1")]

    fb_out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js");
const V9 = window.AgyV9, docEl = document.documentElement;
const b10 = { project_hierarchy: { top_projects: Array.from({ length: 10 }, (_, i) => ({ project_id: `p${i}` })) } }, fb = {};
for (const [mode, th] of [["light", "white"], ["dark", "dark"]]) {
  fb[mode] = {};
  for (const pal of ["fjord", "jade", "telemetry"]) {
    docEl.setAttribute("data-theme", th); docEl.setAttribute("data-palette", pal);
    V9.state.theme = th; V9.state.palette = pal;
    fb[mode][pal] = Array.from({ length: 10 }, (_, i) => V9.UiShared.resolveProjectColor(b10, `p${i}`).toUpperCase());
  }
}
console.log(JSON.stringify(fb));
""")
    for mode, mk in (("light", lambda p: f'[data-palette="{p}"]'), ("dark", lambda p: f'[data-theme="dark"][data-palette="{p}"]')):
        for pal in ("fjord", "jade", "telemetry"):
            vars_map = _parse_palette_vars(_extract_css_block(layered_css, mk(pal)))
            assert fb_out[mode][pal] == [vars_map[f"--v9-series-{i}"].upper() for i in range(10)]


def test_wave5_1px_stacked_seams_and_errors_svg_stroke_none() -> None:
    """Verify stacked bar builders emit 1px/0px seams, dailyModel emits bidirectional tokens_pos+steps_neg bars, and Errors SVG keeps stroke=none."""
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_charts.js"); loadV9("v9_billing_project_chart.js"); loadV9("v9_errors_card.js");
const V9 = window.AgyV9, docEl = document.documentElement;
docEl.setAttribute("data-theme", "white"); docEl.setAttribute("data-palette", "maritime");
cssVars["--bg-surface"] = "#FFFFFF"; cssVars["--v9-bar-seam"] = "#FFFFFF";
const d5 = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"];
const bundle = {
  model_series: { dates: d5, keys: ["hydrogen", "carbon"], layers: { hydrogen: [2, 3, 4, 5, 6], carbon: [1, 2, 1, 2, 1] }, cost_layers: { hydrogen: [2, 2, 2, 2, 2], carbon: [1, 1, 1, 1, 1] } },
  subagent_series: { dates: d5, keys: ["builder", "reviewer"], layers: { builder: [3, 4, 5, 2, 1], reviewer: [1, 1, 2, 1, 1] } },
  project_hierarchy: { dates: d5, top_projects: [{ project_id: "p1", project_name: "Alpha", steps_series: [5, 4, 3, 2, 1], cost_series: [2, 2, 1, 1, 1] }, { project_id: "p2", project_name: "Beta", steps_series: [2, 3, 2, 3, 2], cost_series: [1, 1, 1, 1, 1] }] },
  daily_cost_by_project: { dates: d5, series: [{ project_id: "p1", label: "Alpha", data: [2, 2, 1, 1, 1] }, { project_id: "p2", label: "Beta", data: [1, 1, 1, 1, 1] }] },
  error_summary: { total_errors: 4, total_calls: 100, success_rate_pct: 96, by_category: [{ key: "rate_limit", count: 4, pct_of_calls: 4 }], daily_stacked: [{ date: "2026-12-01", rate_limit: 2, auth_budget_offline: 1, total: 3 }, { date: "2026-12-02", rate_limit: 1, total: 1 }] },
};
const errCard = seed("article", "v9ErrorsCard", document.body), res = {};
const borders = (opt) => (opt?.series || []).filter((s) => s.type === "bar").map((s) => ({ w: s.itemStyle?.borderWidth, c: s.itemStyle?.borderColor }));
const bidirBars = (opt) => (opt?.series || []).filter((s) => s.type === "bar").map((s) => ({ stack: s.stack, role: s._bidirRole, y: s.yAxisIndex, r: s.itemStyle?.borderRadius }));
for (const dens of ["d2", "d3"]) {
  docEl.setAttribute("data-density", dens); V9.state.density = dens;
  const [optM, optS, optP] = V9.Charts.buildPrimaryDailyOptions(bundle, "steps", V9.Charts.readThemeTokens(), 900);
  const optBProj = V9.BillingProjectChart.buildProjectCostOption(bundle, { widthPx: 900 });
  V9.ErrorsCard.render(bundle);
  const rects = errCard.querySelectorAll("rect.v9-err-plot-bar");
  res[dens] = { model: borders(optM), subagent: borders(optS), projects: borders(optP), dailyProj: borders(optBProj), errCount: rects.length, errStrokeNone: rects.every((r) => r.getAttribute("stroke") === "none" && r.getAttribute("stroke-width") === "0") };
}
loadV9("v9_bidirectional_plot.js"); loadV9("v9_billing_pool_chart.js");
for (const dens of ["d2", "d3"]) { docEl.setAttribute("data-density", dens); V9.state.density = dens; res[dens].dailyModel = bidirBars(V9.BillingPoolChart.buildDailyModelCostOption(bundle, { widthPx: 900 })); }
console.log(JSON.stringify(res));
""")
    for dens, exp in (("d2", {"w": 1, "c": "#FFFFFF"}), ("d3", {"w": 0, "c": "transparent"})):
        for key in ("model", "subagent", "projects", "dailyProj"):
            assert len(out[dens][key]) == 2 and all(item == exp for item in out[dens][key]), f"{dens}.{key}: {out[dens][key]}"
        assert out[dens]["dailyModel"] == [{"stack": "tokens_pos", "role": "tokens", "y": 0, "r": 0}] * 2 + [{"stack": "steps_neg", "role": "steps", "y": 1, "r": 0}] * 2, f"{dens}.dailyModel: {out[dens]['dailyModel']}"
        assert out[dens]["errCount"] >= 2 and out[dens]["errStrokeNone"]


def test_wave5_symmetric_4kpi_scoped_billing_and_fallback_cache_hit() -> None:
    """Verify V9.BillingClient.render(scopedB) renders 4 KPI tiles, fallback cache_hit_pct>0, #v9ScopedLedgerCard, and no forbidden headings."""
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_billing_math.js");
loadV9("v9_billing_pool_chart.js"); loadV9("v9_billing_project_chart.js"); loadV9("v9_billing_client.js");
const V9 = window.AgyV9, kpiGrid = seed("section", "v9BillingKpiGrid", document.body), secPair = seed("div", "v9BillingSecondaryPair", document.body), host = seed("div", "v9ClientBillingHost", document.body);
const scopedB = {
  period: { timeframe: "month", horizon_mode: "to_date", label: "MTD" },
  project_scope: { project_id: "proj-alpha", project_name: "Alpha Workspace", sessions: [
    { conversation_id: "c1", short_id: "c1", title: "Session One", steps: 20, tokens: 100000, uncached_input_tokens: 60000, cached_input_tokens: 30000, output_tokens: 10000, window_cost_usd: 1.5, direct_api_usd: 0.25 },
    { conversation_id: "c2", short_id: "c2", title: "Session Two", steps: 10, tokens: 50000, uncached_input_tokens: 20000, cached_input_tokens: 20000, output_tokens: 10000, window_cost_usd: 0.75, direct_api_usd: 0.1 },
  ] },
  model_rate_card: [{ model_key: "carbon", label: "Gemini 4 Carbon", uncached_input_tokens: 80000, cached_input_tokens: 50000, output_tokens: 20000, input_usd_per_1m: 1.25, cached_usd_per_1m: 0.3, output_usd_per_1m: 5.0, api_retail_usd: 2.25 }],
  billing_comparison: { active_profile: "ultra-20x", effective_plan_cost_usd: 199.99, credits_purchased_usd: 0 },
  gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 5, spent_usd: 0.35 }, "7d": { limit_usd: 20, spent_usd: 0.35 } } },
};
const fb = V9.BillingClient.buildScopedFallback(scopedB); V9.BillingClient.render(scopedB);
const fb2 = V9.BillingClient.buildScopedFallback({ project_scope: { project_id: "p2", project_name: "P2" }, home_billing: { fleet_alloc_index: { p2: { api_retail_value_usd: 100, market_value_usd: 112, direct_api_usd: 12, cache_hit_pct: 91.5 } } }, model_rate_card: [{ model_key: "carbon", est_tokens: 10000, api_retail_usd: 100, direct_api_usd: 12, market_value_usd: 112 }] });
const fb3 = V9.BillingClient.buildScopedFallback({ project_scope: { project_id: "p3", project_name: "P3", cache_hit_pct: 91.5, sessions: [{ conversation_id: "s1", tokens: 10000, direct_api_usd: 12 }] }, model_rate_card: [{ model_key: "carbon", est_tokens: 10000, api_retail_usd: 100, direct_api_usd: 12, market_value_usd: 112 }] });
console.log(JSON.stringify({ fbCacheHit: fb.cache_hit_pct, fb2: [fb2.market_value_usd, fb2.cache_hit_pct], fb3: [fb3.market_value_usd, fb3.cache_hit_pct], kpiKeys: kpiGrid.querySelectorAll("[data-billing-kpi]").map((el) => el.getAttribute("data-billing-kpi")), tokTileText: kpiGrid.querySelector('[data-billing-kpi="proj_tokens"]')?.textContent || "", secHidden: secPair.hidden, hasLedger: Boolean(host.querySelector("#v9ScopedLedgerCard")), fullText: kpiGrid.textContent + " " + host.textContent }));
""")
    assert out["fbCacheHit"] > 0 and out["fb2"] == [112, 91.5] and out["fb3"] == [112, 91.5] and out["kpiKeys"] == ["proj_retail", "proj_actual", "proj_tokens", "api_gov"]
    assert "% cache" in out["tokTileText"] and "0.0% cache" not in out["tokTileText"]
    assert out["secHidden"] is True and out["hasLedger"] is True
    for bad in ("Project Unit Economics", "True Allocated Project Cost", "Prompt Cache Savings", "Project API Retail Value", "Project Model Rate Card Breakdown", "Client & Project Cost Breakdown", "Subscription Break-Even"):
        assert bad not in out["fullText"], f"Forbidden heading in scoped billing: {bad}"


def test_wave5_inline_scoped_pacer_dock_and_scroll_clearance() -> None:
    """Verify Fleet -> Scoped Collapsed -> Expanded -> Collapsed/Fleet/dispose pacer dock & CSS scroll clearance."""
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_pacer_math.js"); loadV9("v9_burndown.js"); loadV9("v9_quota_cards.js"); loadV9("v9_live_quota.js");
const V9 = window.AgyV9, bar = seed("section", "v9ScopedPacerBar", document.body, "v9-card v9-scoped-pacer-bar hidden"), host = seed("div", "v9ScopedPacerHost", bar, "v9-scoped-pacer-host");
const btn = seed("button", "v9ScopedPacerToggleBtn", bar, "v9-ghost-btn v9-ghost-btn-sm", { type: "button", "aria-expanded": "false" }); btn.textContent = "5h & 7d Pacers";
const card = seed("article", "v9LiveQuotaCard", document.body, "va-card v9-card v9-lq-card");
const snap = (tag) => ({
  tag, barHidden: Boolean(bar.hidden || bar.classList.contains("hidden")), hostHidden: Boolean(host.hidden || host.classList.contains("hidden")),
  hostDots: host.querySelectorAll(".v9-pool-dot").length, hostText: host.textContent, cardHidden: Boolean(card.hidden || card.classList.contains("hidden")),
  cardEmpty: card.innerHTML === "", btnParent: btn.parentElement?.id || "", btnText: btn.textContent, btnExp: btn.getAttribute("aria-expanded"),
  hasHeadRight: Boolean(document.getElementById("v9LiveQuotaHeadRight")),
});
const fleetB = { period: { label: "MTD" }, quota_and_pools: {} }, scopedB = { period: { label: "MTD" }, project_scope: { project_id: "p1", project_name: "Alpha" }, quota_and_pools: {} };
V9.LiveQuota.render(fleetB); const sFleet = snap("fleet");
V9.LiveQuota.render(scopedB); const sCollapsed = snap("collapsed");
btn.click(); const sExpanded = snap("expanded");
btn.click(); const sReCollapsed = snap("recollapsed");
btn.click(); V9.LiveQuota.render(fleetB); const sExpToFleet = snap("exp_to_fleet");
V9.LiveQuota.render(scopedB); btn.click(); V9.LiveQuota.dispose(); const sDisposed = snap("disposed");
console.log(JSON.stringify({ sFleet, sCollapsed, sExpanded, sReCollapsed, sExpToFleet, sDisposed }));
""")
    sf, sc, se = out["sFleet"], out["sCollapsed"], out["sExpanded"]
    assert sf["barHidden"] and sf["hostHidden"] and sf["hostDots"] == 0 and not sf["cardHidden"] and sf["btnParent"] == "v9ScopedPacerBar"
    assert not sc["barHidden"] and not sc["hostHidden"] and sc["hostDots"] == 3 and sc["cardHidden"]
    assert all(lbl in sc["hostText"] for lbl in ("Gemini Pool", "Partner Pool", "Metered API"))
    assert sc["btnParent"] == "v9ScopedPacerBar" and sc["btnText"] == "5h & 7d Pacers" and sc["btnExp"] == "false"
    assert se["barHidden"] and se["hostHidden"] and se["hostDots"] == 0 and not se["cardHidden"] and se["hasHeadRight"]
    assert se["btnParent"] == "v9LiveQuotaHeadRight" and se["btnText"] == "Hide Pacers" and se["btnExp"] == "true"
    for rescued in (out["sReCollapsed"], out["sExpToFleet"]):
        assert rescued["btnParent"] == "v9ScopedPacerBar" and rescued["btnExp"] == "false"
    assert out["sExpToFleet"]["barHidden"] and not out["sExpToFleet"]["cardHidden"]
    assert out["sDisposed"]["btnParent"] == "v9ScopedPacerBar" and out["sDisposed"]["barHidden"] and out["sDisposed"]["cardEmpty"]

    shell_css, cockpit_css = (V9_DIR / "v9_shell.css").read_text(encoding="utf-8"), (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8")
    ana_css, eff_css = (V9_DIR / "v9_analytics.css").read_text(encoding="utf-8"), (V9_DIR / "v9_efficiency_card.css").read_text(encoding="utf-8")
    for blk in (_extract_css_block(shell_css, "html {"), _extract_css_block(_extract_css_block(shell_css, "@media (max-width: 679px)"), "html {"), _extract_css_block(cockpit_css, "@layer utilities {\n  html {"), _extract_css_block(_extract_css_block(cockpit_css, "@media (min-width: 680px) {"), "html {"), _extract_css_block(_extract_css_block(cockpit_css, "@media (max-width: 679px)"), "html {")):
        assert "scroll-padding-top: 0;" in blk
    assert "--v9-sticky-clearance: 108px;" in _extract_css_block(ana_css, ":root {")
    assert "--v9-sticky-clearance: 120px;" in _extract_css_block(_extract_css_block(ana_css, "@media (max-width: 679px)"), ":root {")
    assert ".v9-sr-anchor { scroll-margin-top: var(--v9-sticky-clearance, 108px); }" in ana_css
    assert "scroll-margin-top: max(180px, var(--v9-sticky-clearance, 108px));" in _extract_css_block(shell_css, ".v9-sr-anchor {")
    assert "scroll-margin-top: var(--v9-sticky-clearance, 108px);" in _extract_css_block(eff_css, ".v9-kpi-pulse {")


def test_wave5_pass5b_billing_cockpit_and_scope_name_cache() -> None:
    """Verify Pass 5B billing >=1151px uncap, compact 680-980px Row 2 & Upload aria-label, and CockpitNav UUID cache."""
    bill_1151 = _extract_css_block((V9_DIR / "v9_billing_client.css").read_text(encoding="utf-8"), "@media (min-width: 1151px)")
    assert 'table.v9-bill-table[data-v9-table="daily_cost_models"] :is(th, td):first-child' in bill_1151
    assert "min-inline-size: clamp(210px" in bill_1151 and ".v9-deprecated-toggle-btn" in bill_1151 and "max-inline-size: 100%" in bill_1151

    cockpit_css, html = (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8"), (V9_DIR / "index.html").read_text(encoding="utf-8")
    r2_680 = _extract_css_block(_extract_css_block(cockpit_css, "@media (min-width: 680px) {"), "#v9Row2Bar.v9-row2-bar {")
    assert "flex-wrap: nowrap;" in r2_680 and "block-size: 46px;" in r2_680
    c_980 = _extract_css_block(cockpit_css, "@media (min-width: 680px) and (max-width: 980px)")
    assert "display: none;" in _extract_css_block(c_980, "#v9Row2Right #v9OpenUploadBtn > span {")
    assert re.search(r'<button[^>]*id="v9OpenUploadBtn"[^>]*aria-label="Upload"', html)
    app_js = (V9_DIR / "v9_app.js").read_text(encoding="utf-8")
    assert "clearProjNameCache" in app_js.split("function lockAndReset", 1)[1].split("function ", 1)[0]
    assert "clearProjNameCache" in app_js.split('v9PreviewDemoBtn")?.addEventListener', 1)[1].split("});", 1)[0]

    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_cockpit_nav.js");
const V9 = window.AgyV9, uuid = "99999999-0000-4000-8000-000000000301";
const pickerTxt = seed("span", "v9ProjectPickerText", seed("button", "v9ProjectPickerBtn", document.body));
V9.state.soloProject = uuid; V9.state.bundle = null;
const uncached = V9.CockpitNav.resolveScopeDisplayName(uuid, null, V9.state);
V9.CockpitNav.syncChrome(); const beforeTxt = pickerTxt.textContent;
V9.state.bundle = { project_hierarchy: { top_projects: [{ project_id: uuid, project_name: "AGY Nexus MCP" }] } };
V9.CockpitNav.syncChrome(); const hydratedTxt = pickerTxt.textContent;
const cachedRaw = sessionStorage.getItem("nexus_v9_proj_names_v1");
V9.state.bundle = null; loadV9("v9_cockpit_nav.js");
V9.state.soloProject = uuid; V9.state.bundle = null;
const reloaded = V9.CockpitNav.resolveScopeDisplayName(uuid, null, V9.state);
V9.CockpitNav.syncChrome(); const reloadTxt = pickerTxt.textContent;
const ctor = V9.CockpitNav.resolveScopeDisplayName("constructor", null, {});
const demoIgn = V9.CockpitNav.resolveScopeDisplayName(uuid, null, { bundle: null, demoMode: true });
V9.CockpitNav.clearProjNameCache(); const cleared = sessionStorage.getItem("nexus_v9_proj_names_v1");
V9.state.cockpitView = "analytics"; window.scrollY = 240; window.scrollTo = (_x, y) => { window.scrollY = y; };
V9.CockpitNav.selectView("billing"); const scrollBil = window.scrollY;
V9.CockpitNav.selectView("git"); const scrollGit = window.scrollY;
console.log(JSON.stringify({ uncached, beforeTxt, hydratedTxt, cachedRaw, reloaded, reloadTxt, slug: V9.CockpitNav.resolveScopeDisplayName("demo-proj", null, { bundle: null }), ctor, demoIgn, cleared, scrollBil, scrollGit }));
""")
    assert out["uncached"] == "Loading project..." and out["beforeTxt"] == "Loading project..." and out["hydratedTxt"] == "AGY Nexus MCP" and "AGY Nexus MCP" in (out["cachedRaw"] or "")
    assert out["reloaded"] == "AGY Nexus MCP" and out["reloadTxt"] == "AGY Nexus MCP" and out["slug"] == "demo-proj"
    assert out["ctor"] == "constructor" and out["demoIgn"] == "Loading project..." and out["cleared"] is None and out["scrollBil"] == 240 and out["scrollGit"] == 0


def test_wave5_pass5b_api_curve_contrast_and_standby_opacity() -> None:
    """Verify White Metered API dot/curve #B45309 (~5:1) parity, tunePacerOption proj_danger preservation, and >=0.88 standby / >=0.92 rank-0 opacity."""
    lq_css = (V9_DIR / "v9_live_quota.css").read_text(encoding="utf-8")
    assert "var(--v9-pool-api, var(--v9-api-1, #B45309))" in _extract_css_block(lq_css, ".v9-pool-dot.is-api {") and _wcag_contrast("#B45309", "#FFFFFF") >= 4.5
    out = _run_node_script(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_pacer_math.js"); loadV9("v9_burndown.js"); loadV9("v9_quota_cards.js"); loadV9("v9_live_quota.js");
const V9 = window.AgyV9; document.documentElement.setAttribute("data-theme", "white"); V9.state.theme = "white";
const pDoc = { buckets: { google_5h: { id: "google_5h", pool: "google", window: "5h", standby: true }, claude_5h: { id: "claude_5h", pool: "claude", window: "5h", standby: true } } };
const b = { gemini_api_budget: { configured: true, state: "OK", windows: { "5h": { limit_usd: 10, spent_usd: 0, elapsed_pct: 40 } } } };
const bDanger = { gemini_api_budget: { configured: true, state: "RISK", windows: { "5h": { limit_usd: 10, spent_usd: 7, elapsed_pct: 30 } } } };
const optAll = V9.Burndown.buildPacerChartOption("5h", pDoc, b), optSb = V9.Burndown.buildPacerChartOption("5h", pDoc, b, { poolFilter: "google" });
const optTuned = V9.LiveQuota.tunePacerOption(V9.Burndown.buildPacerChartOption("5h", pDoc, bDanger), 480, document).opt;
const byId = (opt, id) => (opt.series || []).find((s) => s.id === id);
console.log(JSON.stringify({ poolApi: V9.Burndown.readThemeTokens(document).poolApi, apiCol: byId(optAll, "api_5h_actual")?.lineStyle?.color, r0Line: byId(optAll, "google_5h_actual")?.lineStyle?.opacity, r0Item: byId(optAll, "google_5h_actual")?.itemStyle?.opacity, sbLine: byId(optSb, "google_5h_actual")?.lineStyle?.opacity, dangerLine: byId(optTuned, "api_5h_proj_danger")?.lineStyle?.color, dangerItem: byId(optTuned, "api_5h_proj_danger")?.itemStyle?.color, tunedApiCol: byId(optTuned, "api_5h_actual")?.lineStyle?.color }));
""")
    assert out["poolApi"].upper() == "#B45309" and out["apiCol"].upper() == "#B45309" and out["r0Line"] >= 0.92 and out["r0Item"] >= 0.92 and out["sbLine"] >= 0.88
    assert out["dangerLine"] and out["dangerLine"].upper() != "#B45309" and out["dangerItem"] and out["dangerItem"].upper() != "#B45309" and out["tunedApiCol"].upper() == "#B45309"


def test_wave5_responsive_typography_floor_and_hygiene() -> None:
    """Verify zero small px font-size rules, title tokens, scaleFontPx floor, line budgets, HTML sync, and bundle check."""
    small_px_re = re.compile(r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)px")
    for p in sorted(V9_DIR.glob("*.css")):
        txt = p.read_text(encoding="utf-8")
        assert "!important" not in txt and not EMOJI_RE.findall(txt), f"Hygiene failure in {p.name}"
        bad_px = [m.group(0) for m in small_px_re.finditer(txt) if float(m.group(1)) <= 12.5]
        assert not bad_px, f"Small literal px font-size in {p.name}: {bad_px}"

    assert "font-size: var(--ts-base);" in _extract_css_block((V9_DIR / "v9_analytics.css").read_text(encoding="utf-8"), ".v9-card-title {")
    assert "font-size: var(--ts-nav);" in _extract_css_block((V9_DIR / "v9_live_quota.css").read_text(encoding="utf-8"), ".v9-pacer-title {")

    scale_out = _run_node_script(r"""
loadV9("v9_ui_shared.js");
const s = window.AgyV9.UiShared.scaleFontPx;
setRootFontSize("16px"); const at16 = { f10: s(10, 11), f105: s(10.5, 11), f12: s(12, 11) };
setRootFontSize("22px"); const at22 = { f10: s(10, 11), f105: s(10.5, 11), f12: s(12, 11) };
console.log(JSON.stringify({ at16, at22 }));
""")
    assert scale_out["at16"] == {"f10": 11, "f105": 11, "f12": 12} and scale_out["at22"]["f105"] >= 14 and scale_out["at22"]["f12"] >= 16

    for p in sorted(list(V9_DIR.glob("*.js")) + list(V9_DIR.glob("*.css")) + list(V9_DIR.glob("*.html"))):
        txt = p.read_text(encoding="utf-8")
        lines, cap = len(txt.splitlines()), (200 if p.name == "v9_state.js" else 500)
        assert lines <= cap, f"{p.name} exceeded {cap} lines ({lines})"
        if p.suffix in (".js", ".css"):
            assert not EMOJI_RE.findall(txt), f"Emoji found in {p.name}"

    assert len(Path(__file__).read_text(encoding="utf-8").splitlines()) <= 480
    assert (WEB_DIR / "index.html").read_text(encoding="utf-8") == (V9_DIR / "index.html").read_text(encoding="utf-8")
    chk = subprocess.run([sys.executable, str(REPO_ROOT / "scripts/build_web_bundles.py"), "--check"], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert chk.returncode == 0, f"build_web_bundles.py --check failed:\n{chk.stdout}\n{chk.stderr}"
