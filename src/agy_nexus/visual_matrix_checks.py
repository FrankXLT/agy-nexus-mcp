"""Behavioral CDP DOM assertions for the pure-Python visual matrix runner."""
from __future__ import annotations

import json, time
from typing import Any
from .visual_matrix_live import _normalize_failures as _extract_failures, _safe_timeout_s, build_v542_live_matrix_spec, check_subagent_workload_dom, has_post_hydration_hooks, prepare_post_hydration_entry, smart_hydration_js_probe, wait_for_docs_hydration

MAX_CHECK_FAILURES = 8


def _check_scroll_reset(cdp: Any, entry: dict[str, Any], vp_label: str) -> list[dict[str, str]]:
    """Verify initial scrollY <= 2 and tab-switch scroll reset across cockpit/legacy tabs."""
    allow_init = json.dumps(bool(entry.get("allow_initial_scroll") or str(entry.get("scroll_selector") or "").strip()))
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
    failures = check_subagent_workload_dom(cdp, cfg, vp_label)
    failures.extend(_check_scroll_reset(cdp, cfg, vp_label))
    failures.extend(_check_table_widths(cdp, vp_label))
    failures.extend(_check_inline_code(cdp, vp_label))
    failures.extend(_check_chapter_links(cdp, vp_label))
    return failures


def wait_for_studio_hydration(
    cdp: Any, entry: dict[str, Any], spec: dict[str, Any], vp_label: str,
    *, timeout_s: float = 8.0, poll_s: float = 0.15, settle_s: float = 0.25,
    wait_smart_hydration: bool = False, _run_post_hooks: bool = True,
) -> list[dict[str, str]]:
    """Wait for post-deadbolt Studio hydration and fail closed if still unhydrated."""
    cfg = entry or {}
    smart_hyd = bool(wait_smart_hydration or cfg.get("wait_smart_hydration"))
    if cfg.get("check_studio_hydration") is False or (not cfg.get("check_studio_hydration") and not (spec or {}).get("deadbolt_auth")):
        if _run_post_hooks and (has_post_hydration_hooks(cfg) or smart_hyd):
            return prepare_post_hydration_entry(cdp, cfg, vp_label, timeout_s=timeout_s, poll_s=poll_s, settle_s=settle_s, wait_smart_hydration=smart_hyd)
        return []
    dl = time.monotonic() + _safe_timeout_s(cfg.get("hydration_timeout_s"), timeout_s, 60.0)
    smart_js = smart_hydration_js_probe(check_svg=True) if smart_hyd else "({ready: true, why: []})"
    js = r"""(() => {
  const q = (id) => document.getElementById(id);
  const isHid = (el) => !el || el.classList.contains("hidden") || getComputedStyle(el).display === "none" || getComputedStyle(el).visibility === "hidden";
  const ov = q("v9AuthOverlay"), authHidden = !ov || ov.classList.contains("hidden") || getComputedStyle(ov).display === "none";
  if (ov && !authHidden) return {studio: true, ready: false, why: ["auth_overlay"]};
  const pk = q("v9ProjectPickerText"), pool = q("v9PoolJumpBtn"), mod = q("v9ModelTableBody"), shell = q("v9AppShell");
  if (!pk || !pool || !mod || !shell) return {studio: false};
  const V9 = window.AgyV9 || window.V9 || {}, demoOn = Boolean(V9 && V9.state && V9.state.demoMode);
  const shellVis = !isHid(shell), b = (V9 && V9.state && V9.state.bundle) ? V9.state.bundle : null, ph = b && b.project_hierarchy;
  const projKnown = ph ? (Number(ph.active_projects_count || 0) + Number(ph.idle_projects_count || 0) + (Array.isArray(ph.top_projects) ? ph.top_projects.length : 0)) : null;
  const pkTxt = (pk.textContent || "").trim(), pkCnt = Number((q("v9ProjectPickerBtn") && q("v9ProjectPickerBtn").getAttribute("data-projects-count")) || 0);
  const pkOk = projKnown === 0 ? true : (Boolean(pkTxt) && !/\(\s*0\s*\)$/.test(pkTxt) && (pkCnt > 0 || /\(\s*[1-9]\d*\s*\)$/.test(pkTxt) || !/\bAll Projects\b/i.test(pkTxt)));
  const poolTxt = (pool.textContent || "").trim(), poolOk = !isHid(pool) && Boolean(poolTxt) && !poolTxt.includes("--");
  const modRows = mod.querySelectorAll("tr").length, sub = q("v9SubagentTableBody"), subRows = sub ? sub.querySelectorAll("tr").length : 0;
  const hasModels = b ? (Array.isArray(b.model_usage_vs_target) && b.model_usage_vs_target.length > 0) : true;
  const rowsOk = !hasModels || modRows > 0 || subRows > 0, heat = q("v9HeatHost");
  const heatOk = !(b && Array.isArray(b.heatmap_series) && b.heatmap_series.length > 0 && heat) || heat.querySelectorAll(".v9-heat-cell").length > 0;
  const docsView = q("v9DocsView"), docsActive = Boolean(docsView && !isHid(docsView));
  const smart = __SMART_PROBE__;
  const smartOk = Boolean(smart && smart.ready);
  const why = [!authHidden && "auth_overlay", demoOn && "demo_mode", !shellVis && "shell_hidden", !pkOk && ("projects=" + pkTxt.slice(0, 24)), !poolOk && ("pool=" + (poolTxt || "empty").slice(0, 24)), !rowsOk && "rows=0", !heatOk && "heat=0", ...((smart && Array.isArray(smart.why)) ? smart.why : [])].filter(Boolean);
  return {studio: true, ready: !demoOn && authHidden && shellVis && pkOk && poolOk && rowsOk && heatOk && smartOk, docsActive, why};
})()""".replace("__SMART_PROBE__", smart_js)
    last_why = "timeout"
    while True:
        res = cdp.eval_js(js)
        if isinstance(res, dict):
            if res.get("studio") is False:
                if _run_post_hooks and (has_post_hydration_hooks(cfg) or smart_hyd):
                    return prepare_post_hydration_entry(cdp, cfg, vp_label, timeout_s=timeout_s, poll_s=poll_s, settle_s=settle_s, wait_smart_hydration=smart_hyd)
                return []
            if res.get("studio") is True and res.get("ready") is True:
                if settle_s > 0: time.sleep(settle_s)
                if _run_post_hooks:
                    wire_wait = smart_hyd and "wire" in str(cfg.get("scroll_selector") or "").lower()
                    return prepare_post_hydration_entry(cdp, cfg, vp_label, docs_active=bool(res.get("docsActive")), timeout_s=timeout_s, poll_s=poll_s, settle_s=settle_s, wait_smart_hydration=wire_wait)
                return []
            if res.get("studio") is True:
                raw_why = res.get("why")
                last_why = (", ".join(map(str, raw_why)) if isinstance(raw_why, list) else str(raw_why or "")) or "unhydrated"
        if time.monotonic() >= dl: break
        if poll_s > 0: time.sleep(min(poll_s, max(0.0, dl - time.monotonic())))
    return [{"check": "unhydrated_studio", "viewport": vp_label, "measured": (last_why or "timeout")[:140]}]
