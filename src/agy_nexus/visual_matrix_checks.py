"""Behavioral CDP DOM assertions for the pure-Python visual matrix runner."""
from __future__ import annotations

import json
from typing import Any

MAX_CHECK_FAILURES = 8


def _extract_failures(raw: Any, vp_label: str) -> list[dict[str, str]]:
    """Normalize eval_js check output into bounded failure dicts."""
    items = raw.get("failures") if isinstance(raw, dict) else (raw if isinstance(raw, list) else None)
    if not isinstance(items, list):
        return []
    out: list[dict[str, str]] = []
    for item in items:
        if isinstance(item, dict) and item.get("check"):
            out.append({
                "check": str(item["check"]),
                "viewport": vp_label,
                "measured": str(item.get("measured", ""))[:140],
            })
        if len(out) >= MAX_CHECK_FAILURES:
            break
    return out


def _check_scroll_reset(cdp: Any, entry: dict[str, Any], vp_label: str) -> list[dict[str, str]]:
    """Verify initial scrollY <= 2 and tab-switch scroll reset across cockpit/legacy tabs."""
    allow_init = json.dumps(bool(entry.get("allow_initial_scroll")))
    raw_flag = entry.get("check_tab_scroll_reset")
    tab_flag = "null" if raw_flag is None else json.dumps(bool(raw_flag))
    js = f"""(async () => {{
  const out = [];
  const allowInit = {allow_init};
  const tabFlag = {tab_flag};
  const y0 = window.scrollY || window.pageYOffset || 0;
  if (!allowInit && y0 > 2) {{
    out.push({{check: "initial_scroll_nonzero", measured: "scrollY=" + Math.round(y0)}});
  }}
  const byId = (id) => document.getElementById(id);
  const q = (sel) => document.querySelector(sel);
  const qAll = (sel) => Array.from(document.querySelectorAll(sel));
  const vis = (el) => {{
    if (!el || el.disabled || el.getAttribute("aria-hidden") === "true") return false;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }};
  const deskA = byId("v9TabAnalytics"), deskB = byId("v9TabBilling"), deskD = byId("v9TabDocs"), deskG = byId("v9TabGit"), deskW = byId("v9TabWorkspace");
  const mobA = byId("v9BnavAnalytics") || q('#v9MobileBottomNav [data-cockpit-tab="analytics"]');
  const mobB = byId("v9BnavBilling") || q('#v9MobileBottomNav [data-cockpit-tab="billing"]');
  const mobD = byId("v9BnavDocs") || q('#v9MobileBottomNav [data-cockpit-tab="docs"]');
  const mobG = byId("v9BnavGit") || q('#v9MobileBottomNav [data-cockpit-tab="git"]');
  const genA = qAll('[data-cockpit-tab="analytics"]').find(vis) || q('[data-cockpit-tab="analytics"]');
  const genB = qAll('[data-cockpit-tab="billing"]').find(vis) || q('[data-cockpit-tab="billing"]');
  const genD = qAll('[data-cockpit-tab="docs"]').find(vis) || q('[data-cockpit-tab="docs"]');
  const genG = qAll('[data-cockpit-tab="git"]').find(vis) || q('[data-cockpit-tab="git"]');
  const pairs = [[deskA, deskD], [deskA, deskB], [deskA, deskG], [deskA, deskW], [mobA, mobD], [mobA, mobB], [mobA, mobG], [genA, genD], [genA, genB], [genA, genG]].filter(([a, b]) => a && b && a !== b);
  const chosen = pairs.find(([a, b]) => vis(a) && vis(b)) || (tabFlag === true ? pairs[0] : null);
  if (tabFlag !== false && chosen) {{
    const [tA, tB] = chosen;
    const isSel = (el) => Boolean(el) && (el.getAttribute("aria-selected") === "true" || el.classList.contains("active") || el.classList.contains("is-active"));
    const host = tA.closest('[role="tablist"]') || tA.parentElement;
    const sib = host ? Array.from(host.querySelectorAll('[role="tab"], [data-cockpit-tab], button')).find((el) => vis(el) && isSel(el)) : null;
    const orig = isSel(tA) ? tA : (isSel(tB) ? tB : (sib || tA));
    const target = orig === tB ? tA : tB;
    try {{ window.scrollTo({{top: 480, behavior: "instant"}}); }} catch (_e) {{ window.scrollTo(0, 480); }}
    target.click();
    await new Promise((r) => setTimeout(r, 80));
    const yAfter = window.scrollY || window.pageYOffset || 0;
    if (yAfter > 2) {{
      const tid = target.id || target.getAttribute("data-cockpit-tab") || "tab";
      out.push({{check: "tab_switch_scroll_reset", measured: "scrollY=" + Math.round(yAfter) + "->" + tid}});
    }}
    orig.click();
    await new Promise((r) => setTimeout(r, 40));
    try {{ window.scrollTo({{top: y0, behavior: "instant"}}); }} catch (_e) {{ window.scrollTo(0, y0); }}
  }}
  return out;
}})()"""
    return _extract_failures(cdp.eval_js(js), vp_label)


def _check_table_widths(cdp: Any, vp_label: str) -> list[dict[str, str]]:
    """Verify visible non-scrolling tables fill >= 92% of column width without collapsed cells."""
    js = """(() => {
  const out = [];
  for (const el of document.querySelectorAll("table")) {
    if (el.offsetParent === null) continue;
    if (el.getAttribute("data-v9-allow-narrow") === "1") continue;
    if (el.closest('[data-v9-allow-narrow="1"], .badge, .v9-badge, .pill, .v9-pill, .tag, .chip')) continue;
    const parentEl = el.parentElement;
    if (!parentEl || parentEl.clientWidth <= 0) continue;
    const pRect = parentEl.getBoundingClientRect();
    const tRect = el.getBoundingClientRect();
    if (tRect.width <= 0 || tRect.height <= 0) continue;
    const tblId = el.id ? ("#" + el.id) : (el.getAttribute("data-v9-table") || "table");
    if (pRect.width >= 260 && el.scrollWidth <= parentEl.clientWidth + 4) {
      const pcs = getComputedStyle(parentEl);
      const padX = (parseFloat(pcs.paddingLeft) || 0) + (parseFloat(pcs.paddingRight) || 0);
      const availW = Math.max(0, parentEl.clientWidth - padX);
      const minW = Math.floor(availW * 0.92);
      if (tRect.width < minW) {
        out.push({check: "table_width_underfill", measured: tblId + " " + Math.round(tRect.width) + "<" + minW});
      }
      for (const cell of el.querySelectorAll("th, td")) {
        const ccs = getComputedStyle(cell);
        if (cell.offsetParent === null || ccs.display === "none" || ccs.visibility === "hidden" || ccs.visibility === "collapse") continue;
        const txt = (cell.textContent || "").trim();
        if (!txt) continue;
        const cw = cell.getBoundingClientRect().width;
        if (cw < 8) {
          out.push({check: "table_column_collapse", measured: tblId + " cell=" + Math.round(cw) + "<8"});
          break;
        }
      }
    }
    if (out.length >= 8) break;
  }
  return out;
})()"""
    return _extract_failures(cdp.eval_js(js), vp_label)


def _check_inline_code(cdp: Any, vp_label: str) -> list[dict[str, str]]:
    """Verify visible inline <code> tokens wrap cleanly and do not overflow their block/card box."""
    js = """(() => {
  const out = [];
  for (const el of document.querySelectorAll("code")) {
    if (el.offsetParent === null || el.closest("pre")) continue;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    let box = el.parentElement;
    while (box && box !== document.body && box !== document.documentElement) {
      const bcs = getComputedStyle(box);
      if (bcs.display !== "inline" && bcs.display !== "contents") break;
      box = box.parentElement;
    }
    box = box || el.parentElement || document.documentElement;
    const elRect = el.getBoundingClientRect();
    const boxRect = box.getBoundingClientRect();
    if (elRect.width <= 0 || boxRect.width <= 0) continue;
    const txt = (el.textContent || "").trim();
    const canBreak = cs.overflowWrap === "anywhere" || cs.overflowWrap === "break-word" || cs.wordBreak === "break-word" || cs.wordBreak === "break-all";
    const overflowsBox = elRect.right > boxRect.right + 4;
    const clipsSelf = el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 4;
    if (overflowsBox || (txt.length >= 24 && !canBreak && clipsSelf)) {
      const tok = txt.slice(0, 24);
      out.push({check: "inline_code_overflow", measured: tok + " r=" + Math.round(elRect.right) + ">" + Math.round(boxRect.right)});
      if (out.length >= 8) break;
    }
  }
  return out;
})()"""
    return _extract_failures(cdp.eval_js(js), vp_label)


def _check_chapter_links(cdp: Any, vp_label: str) -> list[dict[str, str]]:
    """Verify visible internal <a href='#...'> chapter links resolve to existing DOM targets."""
    js = """(() => {
  const out = [];
  for (const a of document.querySelectorAll('a[href^="#"]')) {
    const cs = getComputedStyle(a);
    if (cs.display === "none" || cs.visibility === "hidden" || a.getClientRects().length === 0) continue;
    const raw = a.getAttribute("href") || "";
    if (raw.length <= 1 || raw.startsWith("#fa-")) continue;
    let id = raw.slice(1);
    try { id = decodeURIComponent(id); } catch (_e) {}
    if (!id) continue;
    const esc = (typeof CSS !== "undefined" && CSS.escape) ? CSS.escape(id) : id.replace(/["\\\\]/g, "\\\\$&");
    if (!document.getElementById(id) && !document.querySelector('[name="' + esc + '"]')) {
      out.push({check: "broken_chapter_link", measured: raw.slice(0, 80)});
      if (out.length >= 8) break;
    }
  }
  return out;
})()"""
    return _extract_failures(cdp.eval_js(js), vp_label)


def run_behavioral_dom_checks(cdp: Any, entry: dict[str, Any], vp_label: str) -> list[dict[str, str]]:
    """Execute pure-CDP behavioral DOM checks after screenshot capture."""
    cfg = entry or {}
    failures: list[dict[str, str]] = []
    failures.extend(_check_scroll_reset(cdp, cfg, vp_label))
    failures.extend(_check_table_widths(cdp, vp_label))
    failures.extend(_check_inline_code(cdp, vp_label))
    failures.extend(_check_chapter_links(cdp, vp_label))
    return failures
