"""Post-hydration Docs wait, Subagent Workload scroll/DOM checks, and Release 5.4.2 live spec."""
from __future__ import annotations

import inspect, json, math, time
from typing import Any

MAX_LIVE_CHECK_FAILURES = 8
_MAX_ACTION_WAIT_S = 60.0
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


def _clamp_finite_s(
    raw: Any, default: float, minimum: float = 0.0, maximum: float = _MAX_ACTION_WAIT_S,
) -> float:
    """Parse raw seconds as a finite float clamped to [minimum, maximum], raising ValueError otherwise."""
    if isinstance(raw, bool):
        raise ValueError(f"invalid duration: {raw!r}")
    try:
        val = float(default if raw is None else raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid duration: {raw!r}") from exc
    if not math.isfinite(val):
        raise ValueError(f"non-finite duration: {raw!r}")
    return max(minimum, min(maximum, val))


def _safe_timeout_s(raw: Any, default: float, maximum: float = _MAX_ACTION_WAIT_S) -> float:
    """Parse timeout seconds using _clamp_finite_s, falling back to clamped default on invalid input."""
    try:
        fb = _clamp_finite_s(default, 8.0, 0.01, maximum)
    except ValueError:
        fb = min(maximum, 8.0)
    try:
        return _clamp_finite_s(raw, fb, 0.01, maximum)
    except ValueError:
        return fb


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
    dl = time.monotonic() + _safe_timeout_s(raw_to, timeout_s)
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
    dl = time.monotonic() + _safe_timeout_s(cfg.get("hydration_timeout_s"), timeout_s)
    while not cdp.eval_js(f"(() => {{ {_IS_VIS_JS} return isVis(document.querySelector({json.dumps(wait_sel)})); }})()"):
        if time.monotonic() >= dl:
            return [{"check": "post_wait_timeout", "viewport": vp_label, "measured": wait_sel[:80]}]
        time.sleep(min(poll_s, max(0.0, dl - time.monotonic())))
    return []


_RUNNER_SAFE_TYPES = frozenset({"localStorage", "click", "wait_selector", "wait_ms", "eval"})


def smart_hydration_js_probe(*, check_svg: bool = True, check_wire: str = "near") -> str:
    """Return a JS probe checking deferred smart-loader flags, loading pills, and visible chart SVGs."""
    chk = "true" if check_svg else "false"
    wire_mode = json.dumps(str(check_wire or "near").strip().lower())
    return f"""(() => {{
  const isShown = (el) => {{
    if (!el || (el.classList && el.classList.contains("hidden"))) return false;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") return false;
    if (el.offsetParent === null && cs.position !== "fixed") return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }};
  const isHostVis = (el) => {{
    if (!el || (el.classList && el.classList.contains("hidden"))) return false;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") return false;
    return el.offsetParent !== null || cs.position === "fixed";
  }};
  const wireMode = {wire_mode};
  const wireCard = document.getElementById("v9WireCard");
  const wireNear = (() => {{
    if (wireMode === "always") return true;
    if (wireMode !== "near") return false;
    if (!wireCard || !isShown(wireCard)) return false;
    const r = wireCard.getBoundingClientRect();
    return r.bottom > -350 && r.top < (window.innerHeight || 0) + 350;
  }})();
  const V9 = window.AgyV9 || window.V9 || {{}};
  const b = (V9 && V9.state && V9.state.bundle) ? V9.state.bundle : null;
  const scatterDef = Boolean(b && b.speed_first_pass && b.speed_first_pass.scatter_deferred === true);
  const wireDef = Boolean(wireNear && b && b.wire_telemetry && b.wire_telemetry.wire_deferred === true);
  const scatterPill = Array.from(document.querySelectorAll(".v9-scatter-loading-pill")).some(isShown);
  const wireNote = Boolean(wireNear && Array.from(document.querySelectorAll(".v9-wire-loading-note")).some(isShown));
  const speedHost = document.getElementById("v9SpeedPlotHost");
  const wireHost = document.getElementById("v9WireScatterWrap");
  const checkSvg = {chk};
  const speedSvgMiss = Boolean(checkSvg && isHostVis(speedHost) && !speedHost.querySelector("svg"));
  const wireSvgMiss = Boolean(wireNear && checkSvg && isHostVis(wireHost) && !wireHost.querySelector("svg"));
  const why = [
    scatterDef && "scatter_deferred",
    wireDef && "wire_deferred",
    scatterPill && "scatter_loading_pill",
    wireNote && "wire_loading_note",
    speedSvgMiss && "speed_svg_missing",
    wireSvgMiss && "wire_svg_missing",
  ].filter(Boolean);
  return {{ready: why.length === 0, why}};
}})()"""


def wait_for_smart_hydration(
    cdp: Any, entry: dict[str, Any], vp_label: str,
    *, timeout_s: float = 8.0, poll_s: float = 0.15, settle_s: float = 0.2,
    check_wire: str = "near",
) -> list[dict[str, str]]:
    """Wait until smart-loader deferred flags, loading pills, and active chart SVGs settle."""
    cfg = entry or {}
    raw_to = cfg.get("smart_hydration_timeout_s")
    if raw_to is None:
        raw_to = cfg.get("hydration_timeout_s")
    dl = time.monotonic() + _safe_timeout_s(raw_to, timeout_s)
    wire_mode = str(cfg.get("check_wire") or check_wire)
    js = smart_hydration_js_probe(check_svg=True, check_wire=wire_mode)
    last_why = "timeout"
    while True:
        res = cdp.eval_js(js)
        if isinstance(res, dict):
            if res.get("ready") is True:
                if settle_s > 0:
                    time.sleep(settle_s)
                return []
            raw_why = res.get("why")
            last_why = (", ".join(map(str, raw_why)) if isinstance(raw_why, list) else str(raw_why or "")) or "smart_deferred"
        if time.monotonic() >= dl:
            break
        if poll_s > 0:
            time.sleep(min(poll_s, max(0.0, dl - time.monotonic())))
    return [{"check": "unhydrated_smart_charts", "viewport": vp_label, "measured": (last_why or "timeout")[:140]}]


def _invoke_wait_fn(
    wait_fn: Any, cdp: Any, cfg: dict[str, Any], vp_label: str,
    *, spec: dict[str, Any] | None = None, smart_hyd: bool, timeout_s: float, poll_s: float, settle_s: float,
) -> tuple[list[dict[str, str]], bool]:
    """Invoke a caller-supplied wait_fn compatibly and report whether it handled smart hydration."""
    eff_spec = spec if isinstance(spec, dict) else {}
    try:
        params = inspect.signature(wait_fn).parameters
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    except (TypeError, ValueError):
        params, has_varkw = {}, False
    kwargs: dict[str, Any] = {k: v for k, v in (("timeout_s", timeout_s), ("poll_s", poll_s), ("settle_s", settle_s)) if has_varkw or k in params}
    handled_smart = bool(has_varkw or "wait_smart_hydration" in params)
    if handled_smart:
        kwargs["wait_smart_hydration"] = smart_hyd
    if has_varkw or "_run_post_hooks" in params:
        kwargs["_run_post_hooks"] = False
    if "spec" in params and params["spec"].kind == inspect.Parameter.KEYWORD_ONLY:
        kwargs["spec"] = eff_spec
    pos = [p for p in params.values() if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD) and p.name not in kwargs]
    if len(pos) >= 4:
        res = wait_fn(cdp, cfg, eff_spec, vp_label, **kwargs)
    elif len(pos) == 3:
        res = wait_fn(cdp, cfg, vp_label, **kwargs)
    elif len(pos) == 2:
        res = wait_fn(cdp, cfg, **kwargs)
    elif len(pos) == 1:
        res = wait_fn(cdp, **kwargs)
    else:
        res = wait_fn(**kwargs)
    return (list(res) if isinstance(res, list) else []), handled_smart


def _normalize_post_action(raw: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Normalize shorthand/alias post-action dicts into canonical {'type': kind, ...} payloads."""
    kind = str(raw.get("type") or "").strip()
    if not kind:
        kind = next((a for a in ("click_selector", "click", "wait_selector", "wait_ms", "select", "eval", "js", "localStorage") if a in raw), "")
    if kind in ("click", "click_selector"):
        sel = str(raw.get("selector") or raw.get("click_selector") or (raw["click"] if isinstance(raw.get("click"), str) else "")).strip()
        return "click", {"type": "click", "selector": sel}
    if kind in ("eval", "js"):
        script = raw["script"] if "script" in raw else (raw["js"] if "js" in raw else raw.get("eval"))
        if not isinstance(script, str) or not script.strip():
            raise ValueError("eval action requires a non-empty string script")
        return "eval", {"type": "eval", "script": script}
    if kind == "wait_selector":
        sel = str(raw.get("selector") if raw.get("selector") is not None else (raw.get("wait_selector") if raw.get("wait_selector") is not None else "")).strip()
        timeout_ms = _clamp_finite_s(raw.get("timeout_ms"), 5000.0, 10.0, _MAX_ACTION_WAIT_S * 1000.0)
        return "wait_selector", {"type": "wait_selector", "selector": sel, "timeout_ms": timeout_ms}
    if kind == "wait_ms":
        raw_ms = raw["ms"] if "ms" in raw else raw.get("wait_ms")
        ms = _clamp_finite_s(raw_ms, 0.0, 0.0, _MAX_ACTION_WAIT_S * 1000.0)
        return "wait_ms", {"type": "wait_ms", "ms": ms}
    if kind == "localStorage":
        src = raw["localStorage"] if isinstance(raw.get("localStorage"), dict) else raw
        key = raw["key"] if "key" in raw else src["key"]
        if key is None:
            raise KeyError("key")
        val = raw.get("value", src.get("value", ""))
        return "localStorage", {"type": "localStorage", "key": str(key), "value": str("" if val is None else val)}
    if kind == "select":
        sel = str(raw.get("selector") or raw.get("select") or "").strip()
        val = str("" if raw.get("value") is None else raw.get("value"))
        return "select", {"type": "select", "selector": sel, "value": val}
    return kind, ({**raw, "type": kind} if kind else dict(raw))


def _run_post_actions(
    cdp: Any, actions: Any, vp_label: str, *, action_runner: Any = None,
) -> list[dict[str, str]]:
    """Execute post-hydration interactive actions sequentially via action_runner or CDP helpers."""
    if not isinstance(actions, list) or not actions:
        return []
    failures: list[dict[str, str]] = []
    for raw in actions:
        if not isinstance(raw, dict):
            failures.append({"check": "invalid_post_action", "viewport": vp_label, "measured": repr(raw)[:80]})
            continue
        err_kind = str(raw.get("type") or "").strip() or next(
            (a for a in ("click_selector", "click", "wait_selector", "wait_ms", "select", "eval", "js", "localStorage") if a in raw),
            "post",
        )
        err_kind = {"click_selector": "click", "js": "eval"}.get(err_kind, err_kind)
        try:
            kind, norm = _normalize_post_action(raw)
            if action_runner is not None and kind in _RUNNER_SAFE_TYPES:
                res = action_runner(cdp, [norm], vp_label)
                if isinstance(res, list):
                    failures.extend(res)
                continue
            if kind == "click":
                sel = norm["selector"]
                if not sel or not cdp.eval_js(f"(() => {{ const el = document.querySelector({json.dumps(sel)}); if (!el) return false; el.click(); return true; }})()"):
                    failures.append({"check": "click_missing", "viewport": vp_label, "measured": (sel or "empty")[:80]})
            elif kind == "wait_selector":
                sel = norm["selector"]
                dl = time.monotonic() + _clamp_finite_s(norm.get("timeout_ms"), 5000.0, 10.0, _MAX_ACTION_WAIT_S * 1000.0) / 1000.0
                while not sel or not cdp.eval_js(f"Boolean(document.querySelector({json.dumps(sel)}))"):
                    if not sel or time.monotonic() >= dl:
                        failures.append({"check": "wait_selector_timeout", "viewport": vp_label, "measured": (sel or "empty")[:80]})
                        break
                    time.sleep(min(0.1, max(0.0, dl - time.monotonic())))
            elif kind == "wait_ms":
                time.sleep(_clamp_finite_s(norm.get("ms"), 0.0, 0.0, _MAX_ACTION_WAIT_S * 1000.0) / 1000.0)
            elif kind == "eval":
                cdp.eval_js(norm["script"])
            elif kind == "select":
                sel, val = norm["selector"], norm["value"]
                ok = bool(sel) and cdp.eval_js(
                    f"(() => {{ const el = document.querySelector({json.dumps(sel)}); if (!el) return false; "
                    f"el.value = {json.dumps(val)}; el.dispatchEvent(new Event('input', {{bubbles: true}})); "
                    f"el.dispatchEvent(new Event('change', {{bubbles: true}})); return true; }})()"
                )
                if not ok:
                    failures.append({"check": "select_missing", "viewport": vp_label, "measured": (sel or "empty")[:80]})
            elif kind == "localStorage":
                cdp.eval_js(f"localStorage.setItem({json.dumps(norm['key'])}, {json.dumps(norm['value'])});")
            elif kind:
                failures.append({"check": "unknown_action", "viewport": vp_label, "measured": kind[:80]})
        except (KeyError, TypeError, ValueError, RuntimeError, OverflowError) as exc:
            failures.append({"check": f"action_{err_kind or 'post'}", "viewport": vp_label, "measured": str(exc)[:100]})
    return failures


def has_post_hydration_hooks(cfg: dict[str, Any]) -> bool:
    """Return True when entry explicitly requests post-hydration clicks, waits, actions, or scrolling."""
    entry = cfg or {}
    if any(bool(entry.get(k)) for k in ("wait_docs_hydration", "click_docs_tab", "post_click_selector", "post_wait_selector", "expand_selector", "scroll_selector", "wait_smart_hydration")):
        return True
    post_actions = entry.get("post_actions")
    return isinstance(post_actions, list) and len(post_actions) > 0


def _apply_expand_and_scroll(
    cdp: Any, expand_sel: str, scroll_sel: str, vp_label: str, *, settle_s: float = 0.0,
) -> list[dict[str, str]]:
    """Optionally click expand_selector and scroll scroll_selector below fixed header bars."""
    if not expand_sel and not scroll_sel:
        return []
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
        return [{"check": "scroll_target_missing", "viewport": vp_label, "measured": str(res.get("missing") or scroll_sel)[:100]}]
    if settle_s > 0:
        time.sleep(settle_s)
    return []


def prepare_post_hydration_entry(
    cdp: Any, entry: dict[str, Any], vp_or_wait: Any = "", vp_label: str | None = None,
    *, wait_fn: Any = None, action_runner: Any = None, docs_active: bool = False,
    spec: dict[str, Any] | None = None, timeout_s: float = 8.0, poll_s: float = 0.15,
    settle_s: float = 0.2, wait_smart_hydration: bool | None = None,
) -> list[dict[str, str]]:
    """Wait for smart-loader hydration, then run post-hydration clicks, Docs polling, post_actions, and scrolling."""
    cfg = entry or {}
    eff_wait = vp_or_wait if callable(vp_or_wait) and wait_fn is None else wait_fn
    eff_vp = vp_label if vp_label is not None else ("" if callable(vp_or_wait) else str(vp_or_wait or ""))
    smart_hyd = bool(cfg.get("wait_smart_hydration") if wait_smart_hydration is None else wait_smart_hydration)
    expand_sel = str(cfg.get("expand_selector") or "").strip()
    scroll_sel = str(cfg.get("scroll_selector") or "").strip()
    is_wire_scroll = bool(scroll_sel and ("#v9WireCard" in scroll_sel or "wire" in scroll_sel.lower()))
    failures: list[dict[str, str]] = []
    handled_smart = False
    if callable(eff_wait):
        w_fails, handled_smart = _invoke_wait_fn(
            eff_wait, cdp, cfg, eff_vp, spec=spec, smart_hyd=smart_hyd,
            timeout_s=timeout_s, poll_s=poll_s, settle_s=settle_s,
        )
        if w_fails:
            failures.extend(w_fails)
            return failures
    if is_wire_scroll:
        pre_fails = _apply_expand_and_scroll(cdp, "", scroll_sel, eff_vp, settle_s=0.0)
        if pre_fails:
            failures.extend(pre_fails)
            return failures
    if smart_hyd and (not handled_smart or is_wire_scroll):
        s_fails = wait_for_smart_hydration(cdp, cfg, eff_vp, timeout_s=timeout_s, poll_s=poll_s, settle_s=settle_s)
        if s_fails:
            failures.extend(s_fails)
            return failures
    failures.extend(_wait_post_click_selector(cdp, cfg, eff_vp, timeout_s=timeout_s, poll_s=poll_s))
    want_docs = bool(cfg.get("wait_docs_hydration") or cfg.get("click_docs_tab") or cfg.get("check_docs_hydration") or docs_active)
    if want_docs and cfg.get("check_docs_hydration") is not False and cfg.get("wait_docs_hydration") is not False:
        failures.extend(wait_for_docs_hydration(cdp, cfg, eff_vp, timeout_s=timeout_s, poll_s=poll_s, settle_s=settle_s))
    failures.extend(_run_post_actions(cdp, cfg.get("post_actions"), eff_vp, action_runner=action_runner))
    failures.extend(_apply_expand_and_scroll(cdp, expand_sel, scroll_sel, eff_vp, settle_s=settle_s))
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
