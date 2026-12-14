#!/usr/bin/env python3
"""tests/test_v540_wave3e_responsive_polish.py — v5.4.0 Wave 3E Responsive Polish Regression Suite."""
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

WAVE3E_MODULES = (
    "web/v9/v9_git_rail.css",
    "web/v9/v9_git.css",
    "web/v9/v9_workspace_notes.css",
    "web/v9/v9_tables_singleline.css",
    "web/v9/v9_workbench_chrome.css",
    "web/v9/v9_cockpit.css",
    "web/v9/v9_git_inspector.js",
    "web/v9/v9_live_quota.js",
    "web/v9/v9_burndown.js",
)

VM_SCRIPTS = (
    "v9_ui_shared.js", "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js",
    "v9_demo_recent.js", "v9_demo_git.js", "v9_demo_adapter.js", "v9_cockpit_nav.js", "v9_pacer_math.js",
    "v9_burndown.js", "v9_quota_cards.js", "v9_live_quota.js", "v9_git_data.js", "v9_git_graph.js",
    "v9_git_inspector.js", "v9_git_rail.js", "v9_git_view.js",
)

_NODE_VM_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {};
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
      if (m[2] !== undefined) return n.getAttribute(m[1]) === m[2];
      if (m[1] === "open" || m[1] === "hidden" || m[1] === "inert") return Boolean(n[m[1]] || n.getAttribute(m[1]) !== null);
      return n.getAttribute(m[1]) !== null;
    }
    return n.tagName === tok.toUpperCase();
  });
}
const matchesSel = (n, s) => splitSel(s).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchPart(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) {
    while (cur && !matchPart(cur, parts[i])) cur = cur.parentElement;
    if (!cur) return false;
    cur = cur.parentElement;
  }
  return true;
});
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get isConnected() { let c = this; while (c) { if (c === body || c === docEl) return true; c = c.parentElement; } return false; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, inert: false, disabled: false, selected: false, clientWidth: 480, _text: "", _html: "",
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
    hasAttribute(k) { return (k === "open" || k === "hidden" || k === "inert") ? Boolean(node[k] || k in attrs) : k in attrs; },
    removeAttribute(k) { delete attrs[k]; if (k in { open: 1, hidden: 1, inert: 1, disabled: 1 }) node[k] = false; },
    appendChild(c) { if (!c) return c; if (c.nodeType === 11) { const k = c.children.slice(); c.children = []; k.forEach((x) => node.appendChild(x)); return c; } if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); if (node.id && elems[node.id] === node) delete elems[node.id]; },
    replaceChildren(...a) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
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
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, Error, encodeURIComponent,
  HTMLDialogElement: { prototype: {} }, Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; }, getComputedStyle: () => ({ getPropertyValue: () => "" }),
  matchMedia: (q) => ({ matches: /819px/.test(String(q)) ? ctx.innerWidth < 820 : false }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 390, innerHeight: 844, location: { search: "?demo=1", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); },
  removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); }, dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
seed("div", "v9GitHost");
const spb = seed("div", "v9ScopedPacerBar", body, "v9-scoped-pacer-bar v9-card hidden");
seed("div", "v9ScopedPacerHost", spb); seed("button", "v9ScopedPacerToggleBtn", spb); seed("section", "v9LiveQuotaCard", body, "v9-card");
"""


def _run_wave3e_vm(tmp_path: Path, name: str, body: str) -> dict[str, Any]:
    """Execute a self-contained Node VM probe against the Wave 3E v9 frontend modules."""
    load_paths = [str(WEB_DIR / "demo_snapshot.js"), *[str(V9_DIR / f) for f in VM_SCRIPTS]]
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


def _extract_block(text: str, marker: str) -> str:
    idx = text.find(marker)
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


def test_wave3e_line_budgets_and_hygiene() -> None:
    """Enforce <= 500L cap, zero !important, and zero non-ASCII emojis on all Wave 3E modules."""
    assert len(WAVE3E_MODULES) == 9
    for rel in WAVE3E_MODULES:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500 lines ({len(lines)}L)"
        assert "!important" not in text, f"{rel} contains !important"
        assert not EMOJI_RE.search(text), f"{rel} contains non-ASCII emoji"


def test_wave3e_css_responsive_rules() -> None:
    """Verify Wave 3E CSS rules across git rail, git view, workspace notes, tables, chrome, and cockpit."""
    rail = _read_css("v9_git_rail.css")
    m_drawer = re.search(r"(?m)^\s*\.v9-git-drawer\s*\{[^}]+\}", rail)
    assert m_drawer is not None, "Missing standalone .v9-git-drawer rule"
    drawer_base = m_drawer.group(0)
    assert ("width: 100%" in drawer_base or "inline-size: 100%" in drawer_base) and "border-left: 0" in drawer_base
    assert "480px" in _extract_block(rail, "@media (min-width: 820px)")
    filters_blk = _extract_block(rail, ":is(#v9GitView, body) .v9-git-drawer-filters")
    assert "calc(33.33% - 6px)" in rail and "180px" in rail and "flex: 0 0 auto" in rail
    assert "calc(33.33% - 6px)" in filters_blk and "180px" in _extract_block(rail, ":is(#v9GitView, body) .v9-git-drawer-filters :is(input")
    assert "flex: 0 0 auto" in _extract_block(rail, ":is(#v9GitView, body) .v9-git-drawer-filters .v9-git-reset-btn")
    file_btn_blk = _extract_block(rail, ".v9-git-workarea .v9-git-file-btn")
    assert "flex-wrap: nowrap" in file_btn_blk and "min-block-size: 32px" in file_btn_blk
    assert "flex-shrink: 0" in _extract_block(rail, ".v9-git-workarea .v9-git-file-meta")

    git_css = _read_css("v9_git.css")
    assert "white-space: nowrap" in _extract_block(git_css, ".v9-git-file-flag {")
    git_utils = git_css[git_css.index("@layer utilities") :]
    coarse_blk = _extract_block(git_utils, "@media (max-width: 767px), (pointer: coarse)")
    assert "#v9GitView .v9-git-home-filter" in coarse_blk and "28px" in coarse_blk and "24px" in coarse_blk
    assert ".v9-git-workarea .v9-git-file-btn" in coarse_blk and "min-block-size: 32px" in coarse_blk

    notes_css = _read_css("v9_workspace_notes.css")
    code_blk = _extract_block(notes_css, ":is(.v9-ho-md code:not(pre code), .v9-ho-inline-code)")
    assert "box-decoration-break: clone" in code_blk and "-webkit-box-decoration-break: clone" in code_blk
    list_blk = _extract_block(notes_css, ":is(.v9-ho-md :is(ul, ol), .v9-ho-md-list)")
    assert "padding-inline-start: 0" in list_blk and "list-style: none" in list_blk

    tbl_css = _read_css("v9_tables_singleline.css")
    dep_blk = _extract_block(tbl_css, '.v9-table[data-v9-table="models"] .v9-deprecated-toggle-btn')
    assert 'daily_cost_models' in dep_blk and "display: inline-block" in dep_blk and "text-overflow: ellipsis" in dep_blk
    mob_tbl = _extract_block(tbl_css, "@media (max-width: 639px)")
    assert ".v9-table-scroll" in mob_tbl and "overflow-x: auto" in mob_tbl
    assert "8rem" in mob_tbl and "110px" in mob_tbl and "82px" in mob_tbl and "flex-direction: column" in mob_tbl

    chrome_css = _read_css("v9_workbench_chrome.css")
    chrome_utils = chrome_css[chrome_css.index("@layer utilities") :]
    cockpit_css = _read_css("v9_cockpit.css")
    assert '.v9-git-metrics-toggle[aria-expanded="true"]' in chrome_css
    assert "#v9ScopedPacerHost[hidden], #v9ScopedPacerHost.hidden" in chrome_utils
    assert "display: none" in _extract_block(chrome_utils, "#v9ScopedPacerHost[hidden]")
    assert "calc(88px + env(safe-area-inset-bottom, 0px))" in _extract_block(cockpit_css, "@media (max-width: 679px)")
    mob_679 = _extract_block(chrome_utils, "@media (max-width: 679px)")
    assert "padding-block-end: 2.75rem" in mob_679
    assert "#v9ScopedPacerHost:not(.hidden):not([hidden])" in mob_679
    assert not re.search(r"#v9ScopedPacerHost\s*\{", mob_679)
    assert "var(--font-sans)" in _extract_block(chrome_utils, "@media (max-width: 430px)")


def test_wave3e_git_metrics_strip_toggle_and_summary(tmp_path: Path) -> None:
    """Verify Git Metrics strip starts collapsed with caret/summary, expands on click, and restores summary on collapse."""
    body = r"""
const host = document.getElementById("v9GitHost");
const node = {
  node_id: "wt_tip:wt1", worktree_id: "wt1", branch: "main", is_working_tip: true, is_dirty: true, subject: "Polish",
  attribution: { conversation_id: "sid-1234", effort: { steps: 42, tool_calls: 7, tokens: 12500, context_budget: { pct: 12 } } },
};
const branch = { name: "main", session_count: 2, commit_count: 5, steps: 90, tokens: 24000, sessions: [{ conversation_id: "sid-1234" }] };
const model = { head_branch: "main", rollover_seam_steps: 700, status: { counts: { total: 1, modified: 1 }, staged: [], modified: [{ path: "a.py", status: "modified", added: 3, deleted: 1 }], untracked: [], conflicted: [] } };
V9.GitInspector.renderInspector(host, { selection: { kind: "uncommitted", id: "wt_tip:wt1", node, branch, branch_name: "main" }, model, selectedPath: "a.py", diff: { ok: true, path: "a.py", diff_text: "@@ -1 +1 @@\n-a\n+b\n" } });
const snap = () => {
  const btn = host.querySelector(".v9-git-metrics-toggle"), strip = host.querySelector(".v9-git-metrics-strip");
  const sum = host.querySelector(".v9-git-metrics-summary"), grid = document.getElementById("v9GitKpiGrid");
  return {
    hasCaret: Boolean(btn?.querySelector(".v9-git-metrics-caret")), expandedAttr: btn?.getAttribute("aria-expanded"),
    stripExpanded: Boolean(strip?.classList.contains("is-expanded")),
    sumHidden: Boolean(sum?.hidden), sumClsHidden: Boolean(sum?.classList.contains("hidden")), sumText: sum?.textContent || "",
    gridHidden: Boolean(grid?.hidden), gridClsHidden: Boolean(grid?.classList.contains("hidden")),
  };
};
const init = snap();
host.querySelector(".v9-git-metrics-toggle").click();
const expanded = snap();
host.querySelector(".v9-git-metrics-toggle").click();
const collapsed = snap();
console.log(JSON.stringify({ init, expanded, collapsed }));
"""
    out = _run_wave3e_vm(tmp_path, "wave3e_metrics.cjs", body)
    i, e, c = out["init"], out["expanded"], out["collapsed"]
    assert i["hasCaret"] and i["expandedAttr"] == "false" and i["stripExpanded"] is False
    assert i["sumHidden"] is False and i["sumClsHidden"] is False and "42 steps" in i["sumText"]
    assert i["gridHidden"] is True and i["gridClsHidden"] is True
    assert e["expandedAttr"] == "true" and e["stripExpanded"] is True
    assert e["sumHidden"] is True and e["sumClsHidden"] is True
    assert e["gridHidden"] is False and e["gridClsHidden"] is False
    assert c["expandedAttr"] == "false" and c["stripExpanded"] is False
    assert c["sumHidden"] is False and c["sumClsHidden"] is False and c["sumText"] == i["sumText"]
    assert c["gridHidden"] is True and c["gridClsHidden"] is True


def test_wave3e_scoped_pacer_legend_dedup(tmp_path: Path) -> None:
    """Verify Scoped Pacer hides #v9ScopedPacerHost and adds .is-expanded when expanded, deduplicating the 3-dot legend."""
    body = r"""
V9.state.demoMode = false; V9.state.sessionUnlocked = true;
const bundle = Object.assign({}, V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0), { project_scope: { project_id: "alpha", project_name: "Alpha" } });
V9.LiveQuota.render(bundle);
const bar = document.getElementById("v9ScopedPacerBar"), spHost = document.getElementById("v9ScopedPacerHost");
const btn = document.getElementById("v9ScopedPacerToggleBtn"), card = document.getElementById("v9LiveQuotaCard");
const snap = () => ({
  barExpanded: bar.classList.contains("is-expanded"), btnExpanded: btn.getAttribute("aria-expanded"),
  hostHiddenProp: Boolean(spHost.hidden), hostHiddenCls: spHost.classList.contains("hidden"), hostHtml: spHost.innerHTML,
  hostDots: (spHost.innerHTML.match(/class="v9-pool-dot\b/g) || []).length,
  cardHidden: card.classList.contains("hidden"), hasFooter: card.innerHTML.includes('id="v9LiveQuotaFooter"'),
  footerDots: (card.innerHTML.match(/class="v9-pool-dot\b/g) || []).length,
});
const before = snap();
btn.click();
const expanded = snap();
btn.click();
const collapsed = snap();
console.log(JSON.stringify({ before, expanded, collapsed }));
"""
    out = _run_wave3e_vm(tmp_path, "wave3e_scoped_pacer.cjs", body)
    b, e, c = out["before"], out["expanded"], out["collapsed"]
    assert b["barExpanded"] is False and b["btnExpanded"] == "false"
    assert b["hostHiddenProp"] is False and b["hostHiddenCls"] is False and b["hostDots"] == 3 and b["cardHidden"] is True
    assert e["barExpanded"] is True and e["btnExpanded"] == "true"
    assert e["hostHiddenProp"] is True and e["hostHiddenCls"] is True and e["hostHtml"] == ""
    assert e["cardHidden"] is False and e["hasFooter"] is True and e["footerDots"] == 3
    assert c["barExpanded"] is False and c["hostHiddenProp"] is False and c["hostDots"] == 3 and c["cardHidden"] is True


def test_wave3e_narrow_mobile_pacer_axes_and_svg(tmp_path: Path) -> None:
    """Verify narrow 354px/382px pacer axis clearances, edge tick alignments, and fallback SVG anchor separation."""
    body = r"""
const bundle = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
const pacerDoc = V9.DemoQuota.buildDemoPacerPayload(bundle);
const probeWidth = (w) => ["5h", "7d"].map((wk) => {
  const built = V9.Burndown.buildPacerChartOption(wk, pacerDoc, bundle, { metric: "steps", widthPx: w });
  const tuned = V9.LiveQuota.tunePacerOption(built, w, document, V9.Burndown.readThemeTokens(document));
  return { wk, w, built, tuned: tuned.opt };
});
const svg5h = { innerHTML: "" }, svg7d = { innerHTML: "" };
V9.Burndown.renderPacerFallbackSvg(svg5h, "5h", probeWidth(354)[0].tuned, V9.Burndown.readThemeTokens(document));
V9.Burndown.renderPacerFallbackSvg(svg7d, "7d", probeWidth(382)[1].tuned, V9.Burndown.readThemeTokens(document));
console.log(JSON.stringify({ runs: [...probeWidth(354), ...probeWidth(382)], svg5h: svg5h.innerHTML, svg7d: svg7d.innerHTML }));
"""
    out = _run_wave3e_vm(tmp_path, "wave3e_axes.cjs", body)
    for item in out["runs"]:
        for opt in (item["built"], item["tuned"]):
            assert opt["grid"]["left"] >= 54
            assert opt["yAxis"]["nameGap"] >= 39
            assert opt["xAxis"]["axisLabel"]["margin"] >= 8 and opt["yAxis"]["axisLabel"]["margin"] >= 8
            assert opt["xAxis"]["axisLabel"]["alignMinLabel"] == "left"
            assert opt["xAxis"]["axisLabel"]["alignMaxLabel"] == "right"
    assert '<text x="54.0" y="188" text-anchor="start"' in out["svg5h"] and ">0h</text>" in out["svg5h"]
    assert '<text x="54.0" y="188" text-anchor="start"' in out["svg7d"] and ">0d</text>" in out["svg7d"]
    for svg in (out["svg5h"], out["svg7d"]):
        assert 'x="46" ' in svg and 'text-anchor="end"' in svg
