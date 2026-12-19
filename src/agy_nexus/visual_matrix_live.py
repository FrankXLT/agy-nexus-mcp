"""Post-hydration Docs wait, Subagent Workload scroll/DOM checks, and Release 5.4.2 live spec."""
from __future__ import annotations

import json, time
from typing import Any

MAX_LIVE_CHECK_FAILURES = 8
_LEGACY_CHEMICAL_ROLES: tuple[str, ...] = (
    "argon-architect", "flash-scout", "flash-auditor", "flash-surgeon",
    "hydrogen-surgeon", "neon-surgeon", "argon-surgeon", "claude-specialist",
    "pool-failover", "carbon-sentinel", "argon-sentinel", "claude-sentinel",
)
_IS_VIS_JS = (
    'const isVis = (el) => Boolean(el && !el.classList.contains("hidden") && '
    'getComputedStyle(el).display !== "none" && getComputedStyle(el).visibility !== "hidden" && '
    'el.getClientRects().length > 0);'
)


def _normalize_failures(raw: Any, vp_label: str) -> list[dict[str, str]]:
    """Normalize eval_js check output into bounded failure dicts."""
    items = raw.get("failures") if isinstance(raw, dict) else (raw if isinstance(raw, list) else None)
    if not isinstance(items, list):
        return []
    out: list[dict[str, str]] = []
    for item in items:
        if isinstance(item, dict) and item.get("check"):
            out.append({"check": str(item["check"]), "viewport": vp_label, "measured": str(item.get("measured", ""))[:140]})
        if len(out) >= MAX_LIVE_CHECK_FAILURES:
            break
    return out


def check_subagent_workload_dom(cdp: Any, entry: dict[str, Any], vp_label: str) -> list[dict[str, str]]:
    """Verify Subagent Workload table has zero legacy chemical roles and zero horizontal clipping."""
    cfg = entry or {}
    if not cfg.get("check_subagent_roles"):
        return []
    raw_req = cfg.get("required_subagent_roles")
    req_list = [raw_req] if isinstance(raw_req, str) else list(raw_req or [])
    req_clean = [str(r).strip().lower() for r in req_list if str(r).strip()]
    legacy_json, req_json = json.dumps(list(_LEGACY_CHEMICAL_ROLES)), json.dumps(req_clean)
    js = f"""(() => {{
  const out = [];
  const tbody = document.getElementById("v9SubagentTableBody");
  if (!tbody) return [{{check: "subagent_table_missing", measured: "#v9SubagentTableBody"}}];
  const allRows = Array.from(tbody.querySelectorAll("tr"));
  const roleRows = allRows.filter((tr) => !tr.classList.contains("v9-empty-row"));
  if (!roleRows.length) return [{{check: "subagent_rows_empty", measured: "0 rows"}}];
  const seen = new Set();
  const rowTexts = [];
  for (const tr of roleRows) {{
    const attrRole = (tr.getAttribute("data-solo-sub") || "").trim().toLowerCase();
    if (attrRole) seen.add(attrRole);
    const cellTxt = ((tr.querySelector("td[data-col='role'] .v9-cell-main") || tr.querySelector("td"))?.textContent || "").trim().toLowerCase();
    if (cellTxt) {{ seen.add(cellTxt); rowTexts.push(cellTxt); }}
  }}
  const legacyHit = {legacy_json}.filter((r) => seen.has(r) || rowTexts.some((t) => new RegExp("(^|[^a-z0-9-])" + r + "([^a-z0-9-]|$)").test(t)));
  if (legacyHit.length) out.push({{check: "legacy_chemical_role", measured: legacyHit.join(",")}});
  const missing = {req_json}.filter((r) => !seen.has(r));
  if (missing.length) out.push({{check: "missing_canonical_role", measured: missing.join(",")}});
  const tbl = tbody.closest("table"), wrap = tbl && (tbl.closest(".v9-table-scroll, .va-table-wrap") || tbl.parentElement), card = tbl && tbl.closest(".v9-card, .va-card");
  if (card && card.clientWidth > 0 && card.scrollWidth > card.clientWidth + 4) out.push({{check: "subagent_card_clipping", measured: card.scrollWidth + ">" + card.clientWidth}});
  const ox = wrap ? getComputedStyle(wrap).overflowX : "";
  if (tbl && wrap && wrap.clientWidth > 0 && (ox === "hidden" || ox === "clip") && tbl.scrollWidth > wrap.clientWidth + 4) {{
    out.push({{check: "subagent_table_clipping", measured: tbl.scrollWidth + ">" + wrap.clientWidth}});
  }}
  return out;
}})()"""
    return _normalize_failures(cdp.eval_js(js), vp_label)


def _click_docs_tab_once(cdp: Any, cfg: dict[str, Any]) -> None:
    """Click the visible Docs & Captures tab once if v9DocsView is currently hidden."""
    if not cfg.get("click_docs_tab"):
        return
    cdp.eval_js(f"""(() => {{
  const q = (id) => document.getElementById(id);
  {_IS_VIS_JS}
  const view = q("v9DocsView");
  if (!view || isVis(view)) return false;
  const tab = [q("v9BnavDocs"), q("v9TabDocs"), document.querySelector('[data-cockpit-tab="docs"]')].find((el) => isVis(el))
    || q("v9TabDocs") || q("v9BnavDocs") || document.querySelector('[data-cockpit-tab="docs"]');
  if (tab) {{ tab.click(); return true; }}
  return false;
}})()""")


def wait_for_docs_hydration(
    cdp: Any, entry: dict[str, Any], vp_label: str,
    *, timeout_s: float = 8.0, poll_s: float = 0.15, settle_s: float = 0.2,
) -> list[dict[str, str]]:
    """Wait after clicking Docs & Captures until v9-docs-loading clears and hydrated rows render."""
    cfg = entry or {}
    if cfg.get("check_docs_hydration") is False or cfg.get("wait_docs_hydration") is False:
        return []
    raw_to = cfg.get("docs_hydration_timeout_s")
    if raw_to is None:
        raw_to = cfg.get("hydration_timeout_s")
    dl = time.monotonic() + max(0.01, float(timeout_s if raw_to is None else raw_to))
    _click_docs_tab_once(cdp, cfg)
    js = f"""(() => {{
  const q = (id) => document.getElementById(id);
  {_IS_VIS_JS}
  const view = q("v9DocsView");
  if (!view) return {{docs: false}};
  if (!isVis(view)) return {{docs: true, ready: false, why: ["docs_view_hidden"]}};
  const rollup = q("v9DocsHomeRollup"), bench = q("v9WsWorkbench"), docEl = q("v9DocContent"), galGrid = q("v9GalGrid");
  const loadingVis = Array.from(view.querySelectorAll(".v9-docs-loading")).some(isVis);
  const rollupTxt = isVis(rollup) ? ((rollup.innerText || rollup.textContent || "").trim()) : "";
  if (loadingVis || /Loading project docs/i.test(rollupTxt)) return {{docs: true, ready: false, why: ["v9-docs-loading"]}};
  const hasProjRows = Boolean(isVis(rollup) && Array.from(rollup.querySelectorAll(".v9-proj-list .v9-proj-row, .v9-proj-list > *")).some(isVis));
  const benchVis = bench ? isVis(bench) : true;
  const hasDocContent = Boolean(benchVis && isVis(docEl) && (docEl.children.length > 0 || (docEl.textContent || "").trim().length > 0));
  const hasGalCards = Boolean(benchVis && isVis(galGrid) && Array.from(galGrid.querySelectorAll(".v9-gal-card")).some(isVis));
  const hasScratchBars = Boolean(benchVis && Array.from(view.querySelectorAll(".v9-scratchpad-prompt-bar, [data-v9-scratchpad-batch], .v9-upload-ref-bar")).some(isVis));
  const ready = hasProjRows || hasDocContent || hasGalCards || hasScratchBars;
  return {{docs: true, ready, why: ready ? [] : ["docs_rows_pending"]}};
}})()"""
    last_why = "timeout"
    while True:
        res = cdp.eval_js(js)
        if isinstance(res, dict):
            if res.get("docs") is False:
                return []
            if res.get("docs") is True and res.get("ready") is True:
                if settle_s > 0:
                    time.sleep(settle_s)
                return []
            if res.get("docs") is True:
                raw_why = res.get("why")
                last_why = (", ".join(map(str, raw_why)) if isinstance(raw_why, list) else str(raw_why or "")) or "unhydrated"
        if time.monotonic() >= dl:
            break
        if poll_s > 0:
            time.sleep(min(poll_s, max(0.0, dl - time.monotonic())))
    return [{"check": "unhydrated_docs", "viewport": vp_label, "measured": (last_why or "timeout")[:140]}]


def _wait_post_click_selector(cdp: Any, cfg: dict[str, Any], vp_label: str, *, timeout_s: float = 8.0, poll_s: float = 0.15) -> list[dict[str, str]]:
    """Click optional post_click_selector after hydration and wait for post_wait_selector."""
    click_sel = str(cfg.get("post_click_selector") or "").strip()
    wait_sel = str(cfg.get("post_wait_selector") or "").strip()
    if not click_sel and not wait_sel:
        return []
    if click_sel:
        ok = cdp.eval_js(f"(() => {{ const el = document.querySelector({json.dumps(click_sel)}); if (!el) return false; el.click(); return true; }})()")
        if not ok:
            return [{"check": "post_click_missing", "viewport": vp_label, "measured": click_sel[:80]}]
    if not wait_sel:
        return []
    dl = time.monotonic() + max(0.01, float(cfg.get("hydration_timeout_s") or timeout_s))
    while not cdp.eval_js(f"(() => {{ {_IS_VIS_JS} return isVis(document.querySelector({json.dumps(wait_sel)})); }})()"):
        if time.monotonic() >= dl:
            return [{"check": "post_wait_timeout", "viewport": vp_label, "measured": wait_sel[:80]}]
        time.sleep(min(poll_s, max(0.0, dl - time.monotonic())))
    return []


def has_post_hydration_hooks(cfg: dict[str, Any]) -> bool:
    """Return True when entry explicitly requests post-hydration clicks, waits, or scrolling."""
    return any(bool(cfg.get(k)) for k in ("wait_docs_hydration", "click_docs_tab", "post_click_selector", "post_wait_selector", "expand_selector", "scroll_selector"))


def prepare_post_hydration_entry(
    cdp: Any, entry: dict[str, Any], vp_label: str,
    *, docs_active: bool = False, timeout_s: float = 8.0, poll_s: float = 0.15, settle_s: float = 0.2,
) -> list[dict[str, str]]:
    """Run post-hydration tab click, Docs polling, optional rollup expansion, and scroll-into-view."""
    cfg = entry or {}
    failures = _wait_post_click_selector(cdp, cfg, vp_label, timeout_s=timeout_s, poll_s=poll_s)
    want_docs = bool(cfg.get("wait_docs_hydration") or cfg.get("click_docs_tab") or cfg.get("check_docs_hydration") or docs_active)
    if want_docs and cfg.get("check_docs_hydration") is not False and cfg.get("wait_docs_hydration") is not False:
        failures.extend(wait_for_docs_hydration(cdp, cfg, vp_label, timeout_s=timeout_s, poll_s=poll_s, settle_s=settle_s))
    expand_sel, scroll_sel = str(cfg.get("expand_selector") or "").strip(), str(cfg.get("scroll_selector") or "").strip()
    if not expand_sel and not scroll_sel:
        return failures
    res = cdp.eval_js(f"""(() => {{
  {_IS_VIS_JS}
  const expSel = {json.dumps(expand_sel)}, scrSel = {json.dumps(scroll_sel)};
  if (expSel) {{ const exp = document.querySelector(expSel); if (exp) exp.click(); }}
  if (!scrSel) return {{ok: true}};
  const target = document.querySelector(scrSel);
  if (!target || !isVis(target)) return {{ok: false, missing: scrSel}};
  const pad = ["v9Topbar", "v9Row2Bar"].map((id) => document.getElementById(id)).filter((n) => isVis(n)).reduce((s, n) => s + Math.ceil(n.getBoundingClientRect().height), 0) + 8;
  const top = Math.max(0, Math.round(target.getBoundingClientRect().top + (window.scrollY || window.pageYOffset || 0) - pad));
  window.scrollTo({{top, behavior: "instant"}});
  return {{ok: true, scrollY: window.scrollY || window.pageYOffset || 0}};
}})()""")
    if isinstance(res, dict) and res.get("ok") is False:
        failures.append({"check": "scroll_target_missing", "viewport": vp_label, "measured": str(res.get("missing") or scroll_sel)[:100]})
    elif settle_s > 0:
        time.sleep(settle_s)
    return failures


def build_v542_live_matrix_spec(base_url: str) -> dict[str, Any]:
    """Return the 4-group (16-plate) Release 5.4.2 live Deadbolt visual matrix spec."""
    base = str(base_url or "").rstrip("/")
    return {
        "base_url": base, "deadbolt_auth": True, "viewports": ["390x844", "1440x900"], "themes": ["light", "dark"],
        "watch_files": ["web/v9", "src/agy_nexus/visual_matrix.py", "src/agy_nexus/visual_matrix_checks.py", "src/agy_nexus/visual_matrix_live.py"],
        "entries": [
            {"name": "home_analytics", "path": "/web", "check_studio_hydration": True, "hydration_timeout_s": 15.0},
            {"name": "subagent_workload", "path": "/web?timeframe=quarter&horizon_mode=rolling", "check_studio_hydration": True, "hydration_timeout_s": 15.0, "expand_selector": '#v9SubCard .v9-sub-rollup-btn[aria-expanded="false"]', "scroll_selector": "#v9SubCard", "allow_initial_scroll": True, "check_subagent_roles": True},
            {"name": "billing", "path": "/web", "post_click_selector": "#v9TabBilling", "post_wait_selector": "#v9BillingKpiGrid .v9-kpi-card", "check_studio_hydration": True, "hydration_timeout_s": 15.0},
            {"name": "docs", "path": "/web", "click_docs_tab": True, "wait_docs_hydration": True, "check_studio_hydration": True, "hydration_timeout_s": 15.0, "docs_hydration_timeout_s": 35.0},
        ],
    }
