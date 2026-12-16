#!/usr/bin/env python3
"""tests/test_v540_pass6_mobile_polish.py -- v5.4.0 Pass 6 Mobile Polish & Responsive CSS/VM Regressions."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"
PICTOGRAPH_RE = re.compile(r"[\u2713\u2715\u25c0\u25b6\u2b07\u2726\U0001F300-\U0001FAFF]")

PASS6_WEB_FILES = (
    "v9_cockpit.css",
    "v9_catalog_banner.css",
    "v9_git.css",
    "v9_corners.css",
    "v9_workbench_chrome.css",
    "v9_quota_cards.css",
    "v9_tables_and_rail.css",
    "v9_workspace.css",
    "v9_analytics.css",
    "v9_pool_popover.js",
)


def _read_v9(name: str) -> str:
    return (V9_DIR / name).read_text(encoding="utf-8")


def _extract_brace_block(text: str, marker_re: str) -> str:
    m = re.search(marker_re, text)
    assert m is not None, f"Missing block: {marker_re}"
    open_idx = text.find("{", m.end() - 1)
    assert open_idx != -1, f"Missing opening brace for: {marker_re}"
    depth = 0
    for idx in range(open_idx, len(text)):
        if text[idx] == "{":
            depth += 1
        elif text[idx] == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : idx]
    raise AssertionError(f"Unclosed brace block for: {marker_re}")


def _run_pool_popover_vm(tmp_path: Path) -> dict[str, Any]:
    """Run Node VM probe verifying v9_pool_popover.js compact/full pill formatting and resize sync."""
    pool_js = str(V9_DIR / "v9_pool_popover.js")
    script = r"""
const fs = require("fs"), vm = require("vm");
const winEv = {}, attrs = {}, rafQ = [];
let rafId = 0;
const flushRaf = () => { while (rafQ.length) rafQ.shift()(); };
const btn = {
  id: "v9PoolJumpBtn", innerHTML: "", classes: new Set(["hidden"]),
  classList: {
    add: (...a) => a.forEach((c) => btn.classes.add(c)),
    remove: (...a) => a.forEach((c) => btn.classes.delete(c)),
    contains: (c) => btn.classes.has(c),
  },
  setAttribute: (k, v) => { attrs[k] = String(v); },
  getAttribute: (k) => (k in attrs ? attrs[k] : null),
  removeAttribute: (k) => { delete attrs[k]; },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl,
  setTimeout, clearTimeout,
  requestAnimationFrame: (fn) => { rafQ.push(fn); return ++rafId; },
  cancelAnimationFrame: () => {},
  addEventListener: (t, fn) => { (winEv[t] = winEv[t] || []).push(fn); },
  AgyV9: { state: { sessionUnlocked: true } },
  document: { getElementById: (id) => (id === "v9PoolJumpBtn" ? btn : null), addEventListener: () => {}, querySelector: () => null },
};
ctx.window = ctx;
ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync(POOL_JS, "utf8"), ctx);
const bundle = {
  quota_and_pools: {
    pools: {
      google: { bucket_5h: { remaining_pct: 98 } },
      claude: { bucket_5h: { remaining_pct: 100 } },
    },
  },
};
const V9 = ctx.AgyV9;
V9.PoolPopover.syncPill(bundle, null);
const unsetHtml = btn.innerHTML;
const unsetAria = btn.getAttribute("aria-label");

ctx.innerWidth = 390;
V9.PoolPopover.syncPill(bundle, null);
const narrowHtml = btn.innerHTML;

ctx.innerWidth = 1440;
(winEv.resize || []).forEach((fn) => fn());
flushRaf();
const wideAfterResizeHtml = btn.innerHTML;

ctx.innerWidth = 390;
(winEv.resize || []).forEach((fn) => fn());
flushRaf();
const narrowAfterResizeHtml = btn.innerHTML;

console.log(JSON.stringify({ unsetHtml, unsetAria, narrowHtml, wideAfterResizeHtml, narrowAfterResizeHtml }));
""".replace("POOL_JS", json.dumps(pool_js))
    probe = tmp_path / "pass6_pool_popover.cjs"
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v540_pass6_budgets_purity_and_index_parity() -> None:
    """Verify <=500L budgets, 0 !important, 0 pictographs, and web/v9/index.html == web/index.html."""
    for name in PASS6_WEB_FILES:
        text = _read_v9(name)
        lines = text.splitlines()
        assert len(lines) <= 500, f"{name} exceeded 500 lines ({len(lines)})"
        assert not re.search(r"!\s*important", text, re.I), f"{name} contains !important"
        assert not PICTOGRAPH_RE.search(text), f"{name} contains pictograph/emoji"
    assert (V9_DIR / "index.html").read_text(encoding="utf-8") == (WEB_DIR / "index.html").read_text(encoding="utf-8")


def test_v540_pass6_target1_topbar_profile_notice_and_pool_pill_vm(tmp_path: Path) -> None:
    """Target 1: unsigned profile button border/size, notice badge offset, and compact/full pool pill VM."""
    cockpit_util = _extract_brace_block(_read_v9("v9_cockpit.css"), r"@layer\s+utilities\s*\{")
    mob_679 = _extract_brace_block(cockpit_util, r"@media\s*\(max-width:\s*679px\)\s*\{")
    assert re.search(
        r"#v9Topbar\s+#v9ProfileBtn\.v9-profile-btn:not\(\.v9-profile-btn--signed\)\s*\{[^}]*"
        r"inline-size:\s*28px;[^}]*block-size:\s*28px;[^}]*padding:\s*0;[^}]*border:\s*1px solid var\(--border-subtle\);",
        mob_679,
        re.S,
    )
    assert re.search(
        r"#v9Topbar\s+#v9ProfileBtn:not\(\.v9-profile-btn--signed\)\s+\.v9-profile-avatar:not\(\.hidden\)\s*\{[^}]*"
        r"inline-size:\s*16px;[^}]*block-size:\s*16px;",
        mob_679,
        re.S,
    )
    assert re.search(
        r"#v9Topbar\s+\.v9-notice-badge\s*\{[^}]*inset-block-start:\s*-4px;[^}]*inset-inline-end:\s*-4px;[^}]*min-inline-size:\s*14px;[^}]*block-size:\s*14px;",
        mob_679,
        re.S,
    )
    cat_util = _extract_brace_block(_read_v9("v9_catalog_banner.css"), r"@layer\s+utilities\s*\{")
    assert re.search(
        r"#v9Topbar\s+\.v9-notice-badge\s*\{[^}]*inset-block-start:\s*-4px;[^}]*inset-inline-end:\s*-4px;[^}]*min-inline-size:\s*14px;[^}]*block-size:\s*14px;",
        cat_util,
        re.S,
    )

    out = _run_pool_popover_vm(tmp_path)
    assert "Gemini 98% \u00b7 Partner 100%" in out["unsetHtml"]
    assert out["unsetAria"].startswith("Gemini 98% \u00b7 Partner 100%")
    assert "G 98% \u00b7 P 100%" in out["narrowHtml"]
    assert "Gemini 98%" not in out["narrowHtml"]
    assert "Gemini 98% \u00b7 Partner 100%" in out["wideAfterResizeHtml"]
    assert "G 98% \u00b7 P 100%" in out["narrowAfterResizeHtml"]


def test_v540_pass6_target2_bnav_shoulder_and_6view_bottom_clearance() -> None:
    """Target 2: .v9-bnav-badge shoulder offset solely in v9_cockpit.css and <=679px clearance on all 6 views."""
    cockpit_css = _read_v9("v9_cockpit.css")
    assert re.search(
        r"#v9MobileBottomNav\.v9-bottom-nav\s+\.v9-bnav-badge\s*\{[^}]*"
        r"inset-block-start:\s*2px;[^}]*inset-inline-start:\s*calc\(50%\s*\+\s*8px\);[^}]*inset-inline-end:\s*auto;",
        cockpit_css,
        re.S,
    )
    for git_css in ("v9_git.css", "v9_git_rail.css"):
        assert ".v9-bnav-badge" not in _read_v9(git_css)

    views = ("#v9AnalyticsView", "#v9BillingView", "#v9HandoffsView", "#v9RelaysView", "#v9DocsView", "#v9GitView")
    for fname in ("v9_corners.css", "v9_workbench_chrome.css"):
        util = _extract_brace_block(_read_v9(fname), r"@layer\s+utilities\s*\{")
        mob = _extract_brace_block(util, r"@media\s*\(max-width:\s*679px\)\s*\{")
        for view in views:
            assert view in mob, f"{view} missing in {fname} <=679px block"
        assert ".v9-git-main-stage" in mob
        assert re.search(r"padding-block-end:\s*calc\(64px\s*\+\s*env\(safe-area-inset-bottom,\s*0px\)\)", mob)


def test_v540_pass6_target3_git_filter_4sided_active_border() -> None:
    """Target 3: active #v9GitView .v9-git-home-filter .va-tb-btn sets 4-sided accent border in v9_git.css and v9_corners.css."""
    for fname in ("v9_git.css", "v9_corners.css"):
        util = _extract_brace_block(_read_v9(fname), r"@layer\s+utilities\s*\{")
        assert re.search(
            r"#v9GitView\s+\.v9-git-home-filter\s+\.va-tb-btn:is\(\[aria-pressed=\"true\"\],\s*\.is-active\):not\(\[aria-pressed=\"false\"\]\)\s*\{[^}]*"
            r"border:\s*1px solid var\(--accent-primary\);[^}]*"
            r"border-inline-end-color:\s*var\(--accent-primary\);[^}]*"
            r"border-block-end-color:\s*var\(--accent-primary\);",
            util,
            re.S,
        ), f"4-sided active border missing in {fname}"


def test_v540_pass6_target4_billing_header_wrap_and_scroll_cues() -> None:
    """Target 4: <=639px multi-line whole-word Billing header wrap and 4-layer scroll-edge cues."""
    tbl_util = _extract_brace_block(_read_v9("v9_tables_and_rail.css"), r"@layer\s+utilities\s*\{")
    mob_639 = _extract_brace_block(tbl_util, r"@media\s*\(max-width:\s*639px\)\s*\{")
    assert re.search(
        r"\.v9-th-sort\s+\.v9-th-lbl\s*\{[^}]*white-space:\s*normal;[^}]*word-break:\s*normal;[^}]*overflow-wrap:\s*normal;",
        mob_639,
        re.S,
    )
    assert re.search(
        r"\.v9-stage\s+:is\(\.v9-table-scroll,\s*\.v9-bill-table-scroll,\s*\.va-table-wrap\)\s*\{[^}]*"
        r"background-image:\s*linear-gradient\(to right,[^;]+,\s*linear-gradient\(to left,[^;]+,\s*"
        r"radial-gradient\([^;]+,\s*radial-gradient\([^;]+;[^}]*"
        r"background-attachment:\s*local,\s*local,\s*scroll,\s*scroll;",
        mob_639,
        re.S,
    )


def test_v540_pass6_target5_workspace_dialog_and_meta_wrapping() -> None:
    """Target 5: <=639px lightbox column stack and title/gallery/doc-meta wrap/ellipsis protections."""
    ws_util = _extract_brace_block(_read_v9("v9_workspace.css"), r"@layer\s+utilities\s*\{")
    mob_639 = _extract_brace_block(ws_util, r"@media\s*\(max-width:\s*639px\)\s*\{")
    assert re.search(r"#v9LightboxDialog\s+\.v9-dialog-hdr\s*\{[^}]*flex-direction:\s*column;", mob_639, re.S)
    assert re.search(r"#v9LbTitle\s*\{[^}]*overflow-wrap:\s*anywhere;[^}]*white-space:\s*normal;", mob_639, re.S)
    assert re.search(r"#v9CapturesTitle\s*\{[^}]*overflow-wrap:\s*anywhere;[^}]*white-space:\s*normal;", mob_639, re.S)
    assert re.search(r"\.v9-gal-name\s*\{[^}]*overflow:\s*hidden;[^}]*text-overflow:\s*ellipsis;[^}]*white-space:\s*nowrap;", mob_639, re.S)
    assert re.search(r"#v9DocMeta\s*\{[^}]*overflow-wrap:\s*anywhere;[^}]*white-space:\s*normal;", mob_639, re.S)


def test_v540_pass6_target6_landscape_short_viewport_clearance() -> None:
    """Target 6: landscape max-height: 480px unsticks Row 2, compacts topbar to 40px, and sets 56px clearance."""
    landscape_re = r"@media\s*\(max-height:\s*480px\)\s+and\s*\(orientation:\s*landscape\)\s*\{"
    cat_land = _extract_brace_block(_read_v9("v9_catalog_banner.css"), landscape_re)
    assert re.search(r"#v9Topbar\.v9-topbar\s*\{[^}]*block-size:\s*40px;", cat_land, re.S)
    assert re.search(r"#v9Row2Bar\.v9-row2-bar[^{]*\{[^}]*position:\s*static;", cat_land, re.S)

    ana_land = _extract_brace_block(_read_v9("v9_analytics.css"), landscape_re)
    assert "--v9-sticky-clearance: 56px;" in ana_land

    chrome_land = _extract_brace_block(_read_v9("v9_workbench_chrome.css"), landscape_re)
    assert re.search(r"\.v9-cockpit-stage\s+\.v9-card\s*\{[^}]*scroll-margin-top:\s*56px;[^}]*\}", chrome_land, re.S)
    assert re.search(
        r"(?:^|[\s;}])\.v9-sr-anchor\s*\{[^}]*scroll-margin-top:\s*max\(180px,\s*var\(--v9-sticky-clearance,\s*108px\)\);[^}]*\}",
        chrome_land,
        re.S,
    )


def test_v540_pass6_target7_kpi_header_tightening_and_pill_flex() -> None:
    """Target 7: 760px-1020px and @container <=240px KPI header tightening plus flex: 0 0 auto on head pills."""
    chrome_css = _read_v9("v9_workbench_chrome.css")
    assert re.search(r"#v9KpiGrid\s+\.v9-kpi-head-pill,\s*#v9BillingKpiGrid\s+\.v9-kpi-head-pill\s*\{\s*flex:\s*0 0 auto;", chrome_css)

    chrome_760_1020 = _extract_brace_block(chrome_css, r"@media\s*\(min-width:\s*760px\)\s+and\s*\(max-width:\s*1020px\)\s*\{")
    assert "padding-inline: 0.42rem;" in chrome_760_1020
    assert "font-size: 0.6875rem;" in chrome_760_1020
    assert re.search(r"\.v9-kpi-head-pill[^{]*\{[^}]*padding:\s*0\.04rem 0\.28rem;[^}]*font-size:\s*0\.625rem;", chrome_760_1020, re.S)

    quota_240 = _extract_brace_block(_read_v9("v9_quota_cards.css"), r"@container\s*\(max-width:\s*240px\)\s*\{")
    assert "padding-inline: 0.42rem;" in quota_240
    assert "font-size: 0.6875rem;" in quota_240
    assert re.search(r"\.v9-kpi-head-pill\s*\{[^}]*padding:\s*0\.04rem 0\.28rem;[^}]*font-size:\s*0\.625rem;", quota_240, re.S)


def _run_lightbox_pins_vm(tmp_path: Path) -> dict[str, Any]:
    """Run Node VM probe verifying v9_lightbox_pins.js panel visibility and scope hint across auth/demo."""
    script = r"""
const fs = require("fs"), vm = require("vm");
function mkNode(tag, id = "") {
  const cls = new Set(), attrs = {}, ls = {}, kids = []; if (id) attrs.id = id;
  const setCls = (v) => { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); };
  const el = {
    tagName: tag.toUpperCase(), id, hidden: false, style: {}, dataset: {}, value: "", textContent: "", parentElement: null, children: kids,
    get firstChild() { return kids[0] || null; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { setCls(v); },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))), contains: (c) => cls.has(c) },
    setAttribute: (k, v) => { attrs[k] = String(v); if (k === "id") el.id = String(v); if (k === "class") setCls(v); },
    getAttribute: (k) => (k === "class" ? Array.from(cls).join(" ") : (attrs[k] ?? null)),
    appendChild: (c) => { c.parentElement = el; kids.push(c); return c; }, append: (...xs) => xs.forEach((x) => el.appendChild(x)),
    removeChild: (c) => { const i = kids.indexOf(c); if (i >= 0) { kids.splice(i, 1); c.parentElement = null; } return c; },
    remove: () => el.parentElement?.removeChild(el), insertAdjacentElement: (_p, c) => { el.parentElement?.appendChild(c); return c; },
    contains: (t) => el === t || kids.some((k) => k.contains(t)), closest: (s) => (s.includes("v9-pin-img") && el === imgEl ? imgEl : null),
    querySelector: () => null, querySelectorAll: () => [], focus: () => {},
    addEventListener: (ev, fn) => { (ls[ev] = ls[ev] || []).push(fn); }, removeEventListener: (ev, fn) => { ls[ev] = (ls[ev] || []).filter((f) => f !== fn); },
    dispatchEvent: (e) => { e.target = e.target || el; e.stopPropagation = e.stopPropagation || (() => {}); (ls[e.type] || []).slice().forEach((fn) => fn(e)); },
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 200, height: 100 }),
  };
  return el;
}
const root = mkNode("div", "root"), lbBody = mkNode("div", "v9LbBody"), stageEl = mkNode("div", "v9LbStage"), canvasEl = mkNode("div"), imgEl = mkNode("img", "v9LbImg"), overlayEl = mkNode("div");
canvasEl.classList.add("v9-pin-canvas"); imgEl.classList.add("v9-pin-img"); overlayEl.classList.add("v9-pin-overlay");
canvasEl.append(imgEl, overlayEl); stageEl.appendChild(canvasEl); lbBody.appendChild(stageEl); root.appendChild(lbBody);
const findId = (n, id) => (n.id === id ? n : n.children.reduce((h, c) => h || findId(c, id), null));
const ctx = { console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, URLSearchParams, Promise, setTimeout, clearTimeout, innerWidth: 390, matchMedia: () => ({ matches: true }), AgyV9: { state: { demoMode: false, sessionUnlocked: true } }, document: { documentElement: { dataset: { theme: "white" } }, activeElement: null, createElement: (t) => mkNode(t), getElementById: (id) => findId(root, id), addEventListener: (ev, fn) => root.addEventListener(ev, fn), removeEventListener: (ev, fn) => root.removeEventListener(ev, fn) } };
ctx.window = ctx; ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync(PINS_JS, "utf8"), ctx);
const V9 = ctx.AgyV9, preview = { name: "preview.png", url: "https://example.com/preview.png" };
V9.LightboxPins.mount({ mode: "single", item: preview, stageEl, bodyEl: lbBody, canvasEl, imgEl, overlayEl });
const insp = findId(root, "v9PinInspector"), comp = findId(root, "v9PinCompanionBody"), hint = findId(root, "v9PinScopeHint");
const live = { inspDisplay: insp.style.display, inspHidden: insp.classList.contains("hidden") && insp.hidden, compDisplay: comp.style.display, compHidden: comp.classList.contains("hidden") && comp.hidden, scopeHint: hint.textContent };
V9.state.demoMode = true;
V9.LightboxPins.mount({ mode: "single", item: { name: "preview2.png", url: "https://example.com/preview2.png" }, stageEl, bodyEl: lbBody, canvasEl, imgEl, overlayEl });
const demoHint = findId(root, "v9PinScopeHint").textContent;
canvasEl.dispatchEvent({ type: "pointerdown", button: 0, pointerId: 1, clientX: 80, clientY: 50, target: imgEl });
canvasEl.dispatchEvent({ type: "pointerup", button: 0, pointerId: 1, clientX: 80, clientY: 50, target: imgEl });
findId(root, "v9PinChipList").children[0].dispatchEvent({ type: "click" });
const selInsp = findId(root, "v9PinInspector");
console.log(JSON.stringify({ live, demoHint, selectedDisplay: selInsp.style.display, selectedHiddenClass: selInsp.classList.contains("hidden") }));
""".replace("PINS_JS", json.dumps(str(V9_DIR / "v9_lightbox_pins.js")))
    probe = tmp_path / "pass6b_lightbox_pins.cjs"
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v540_pass6b_pacer_wrap_and_table_thead_guards() -> None:
    """Pass 6B: <=430px pacer wrap/pill nowrap and <=639px table thead transparent guards."""
    chrome_util = _extract_brace_block(_read_v9("v9_workbench_chrome.css"), r"@layer\s+utilities\s*\{")
    mob_430 = _extract_brace_block(chrome_util, r"@media\s*\(max-width:\s*430px\)\s*\{")
    assert re.search(r"#v9ScopedPacerHost:not\(\.hidden\):not\(\[hidden\]\)\s*\{[^}]*min-inline-size:\s*0;[^}]*flex-wrap:\s*wrap;", mob_430, re.S)
    assert re.search(r"#v9ScopedPacerHost\s+\.v9-spb-pill[^{]*\{[^}]*white-space:\s*nowrap;[^}]*flex:\s*0 0 auto;", mob_430, re.S)
    tbl_util = _extract_brace_block(_read_v9("v9_tables_and_rail.css"), r"@layer\s+utilities\s*\{")
    mob_639 = _extract_brace_block(tbl_util, r"@media\s*\(max-width:\s*639px\)\s*\{")
    bg_rule = re.search(r"([^{};]*thead[^{]*)\{\s*background:\s*transparent;\s*\}", mob_639, re.S)
    assert bg_rule is not None and ":not(.v9-bill-table)" in bg_rule.group(1) and bg_rule.group(1).count(":not(.v9-col-actions-sticky)") >= 2


def test_v540_pass6b_lightbox_pins_visibility_and_scope_hint_vm(tmp_path: Path) -> None:
    """Pass 6B: lightbox pin inspector/companion stay hidden on 0-pin mount and scope hint respects auth/demo."""
    res = _run_lightbox_pins_vm(tmp_path)
    live = res["live"]
    assert live["inspDisplay"] == "none" and live["inspHidden"]
    assert live["compDisplay"] == "none" and live["compHidden"]
    assert live["scopeHint"] == "No pins" and "Demo preview pins" not in live["scopeHint"] and "sign in" not in live["scopeHint"]
    assert "Demo preview pins (sign in to persist)" in res["demoHint"]
    assert res["selectedDisplay"] == "flex" and not res["selectedHiddenClass"]
