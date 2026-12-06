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
    """Verify initial scrollY <= 2 and tab-switch scroll reset when tabs are active."""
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
  const vis = (el) => {{
    if (!el) return false;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }};
  const tA = document.getElementById("v9TabAnalytics");
  const tW = document.getElementById("v9TabWorkspace");
  const shouldTab = tabFlag === true ? Boolean(tA && tW) : (tabFlag !== false && vis(tA) && vis(tW));
  if (shouldTab) {{
    const onAnal = tA.getAttribute("aria-selected") === "true" || tA.classList.contains("active");
    const orig = onAnal ? tA : tW;
    const target = onAnal ? tW : tA;
    try {{ window.scrollTo({{top: 480, behavior: "instant"}}); }} catch (_e) {{ window.scrollTo(0, 480); }}
    target.click();
    await new Promise((r) => setTimeout(r, 80));
    const yAfter = window.scrollY || window.pageYOffset || 0;
    if (yAfter > 2) {{
      out.push({{check: "tab_switch_scroll_reset", measured: "scrollY=" + Math.round(yAfter) + "->" + target.id}});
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
