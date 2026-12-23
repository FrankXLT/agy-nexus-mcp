#!/usr/bin/env python3
"""agy_nexus.billing_reconcile — Canonical Market Value, Direct API Attribution & USD Reconciliation."""
from __future__ import annotations

from bisect import bisect_right
from datetime import date, datetime
from pathlib import Path
import re
from typing import Any

from agy_nexus import gemini_budget
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.model_pricing import classify_model_key, get_model_specs_map, is_model_sunset, resolve_rate_epoch, split_estimated_tokens
from agy_nexus.pool_cost_series import _aggregate_ms_if_needed, _resolve_cadence_and_dates
from agy_nexus.telemetry_scanner import DISPLAY_TZ

MICRO_PER_USD = 1_000_000.0
_VENDOR_BY_POOL = {"google": "Google", "claude": "Anthropic", "gpt_oss": "OpenAI"}

def _nni(v: Any) -> int:
    try: return 0 if (isinstance(v, bool) or v is None) else max(0, int(v))
    except (TypeError, ValueError, OverflowError): return 0

def _nnf(v: Any) -> float:
    try: return max(0.0, n) if (n := (0.0 if (isinstance(v, bool) or v is None) else float(v))) == n else 0.0
    except (TypeError, ValueError, OverflowError): return 0.0

def _norm_pk(raw: Any) -> str:
    return s[3:].strip() if (s := str(raw or "").strip().lower()).startswith("ws:") else s

def _slugify(raw: Any) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", str(raw or "").strip()).strip("-")[:64]

def _cache_hit_pct(u_in: int, c_in: int) -> float:
    return round((c_in / d) * 100.0, 1) if (d := u_in + c_in) > 0 else 0.0

def _project_slug(proj: dict[str, Any]) -> str:
    if raw := str(proj.get("slug") or "").strip(): return _slugify(raw)
    ws = [str(w) for w in (proj.get("workspaces") or ()) if w] or ([str(proj["workspace_path"])] if proj.get("workspace_path") else [])
    if ws:
        w0 = _strip_ws_uri(ws[0])
        if w0 and (rs := (Path(w0).parent.name if "/worktrees/" in w0 else Path(w0).name)): return _slugify(rs)
    return _slugify(str(proj.get("project_id") or proj.get("project_name") or "").lower())

def _ws_candidates(raw_ws: Any) -> tuple[str, ...]:
    w = _strip_ws_uri(str(raw_ws or ""))
    if not w: return ()
    cands = [w, w.lower(), Path(w).name, Path(w).name.lower()]
    parts = [p for p in w.split("/") if p and p != ".git"]
    if "worktrees" in parts:
        idx = parts.index("worktrees")
        if idx > 0 and parts[idx - 1] not in ("antigravity", ".gemini", "worktrees"): cands.append(parts[idx - 1].lower())
        if idx + 1 < len(parts): cands.append(parts[idx + 1].lower())
    return tuple(dict.fromkeys(c for c in cands if c))

def distribute_cents_by_micros(weights: list[int], target_cents: int) -> list[float]:
    """Allocate exact integer cents across weights via largest-remainder rounding."""
    if not (n := len(weights)): return []
    safe_w = [max(0, int(w)) for w in weights]
    if target_cents <= 0 or (tot_w := sum(safe_w)) <= 0: return [0.0] * n
    floors = [(target_cents * w) // tot_w for w in safe_w]
    rems = [(target_cents * w) % tot_w for w in safe_w]
    if (diff := target_cents - sum(floors)) > 0:
        for i in sorted(range(n), key=lambda i: (-rems[i], -safe_w[i], i))[:diff]: floors[i] += 1
    return [round(c / 100.0, 2) for c in floors]

def _collect_hierarchy_projects(p_hier: dict[str, Any] | None, extra: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    seen, out, srcs = set(), [], [*(extra or ())]
    if isinstance(p_hier, dict):
        srcs.extend(p_hier.get("top_projects") or ())
        if isinstance(p_hier.get("other_projects"), dict): srcs.append(p_hier["other_projects"])
        srcs.extend([*(p_hier.get("idle_projects") or ()), *(p_hier.get("projects") or ())])
    for item in srcs:
        if not isinstance(item, dict): continue
        is_r = item.get("project_id") == "__other_projects__" or bool(item.get("is_rollup"))
        for p in (item.get("projects") if (is_r and isinstance(item.get("projects"), list)) else ([item] if not is_r else [])):
            if isinstance(p, dict) and (pid := str(p.get("project_id") or "")) and pid not in seen: seen.add(pid); out.append(p)
    return out

def _build_project_matchers(projects: list[dict[str, Any]]) -> list[tuple[str, set[str], set[str], set[str]]]:
    out = []
    for p in projects:
        if not (pid := str(p.get("project_id") or "")): continue
        id_k = {k for k in (pid, pid.lower(), _norm_pk(pid)) if k}
        ws_p: set[str] = set()
        sl_k: set[str] = {k for k in (str(p.get("slug") or "").strip(), _project_slug(p), str(p.get("project_name") or "").strip()) if k}
        sl_k |= {k.lower() for k in list(sl_k)} | {_slugify(k).lower() for k in list(sl_k) if _slugify(k)}
        for w in [*(p.get("workspaces") or ()), p.get("workspace_path")]:
            for c in _ws_candidates(w):
                if "/" in c or "\\" in c: ws_p.add(c)
                else: sl_k.update(x for x in (c, c.lower(), _slugify(c).lower()) if x)
        out.append((pid, id_k, ws_p, sl_k))
    return out

def _match_entry_project(entry: dict[str, Any], matchers: list[tuple[str, set[str], set[str], set[str]]]) -> str:
    if not matchers: return ""
    if raw_pid := str(entry.get("project_id") or "").strip():
        pc = {k for k in (raw_pid, raw_pid.lower(), _norm_pk(raw_pid)) if k}
        for pid, id_k, _ws, _sl in matchers:
            if id_k & pc: return pid
    ep, es = set(), set()
    for w in (entry.get("workspace_path"), entry.get("workspace")):
        for c in _ws_candidates(w): (ep if ("/" in c or "\\" in c) else es).add(c)
    if ep:
        for pid, _id, ws_p, _sl in matchers:
            if ws_p & ep: return pid
    for s in (entry.get("workspace_slug"), raw_pid):
        if st := str(s or "").strip(): es.update(x for x in (st, st.lower(), _norm_pk(st), _slugify(st).lower()) if x)
    if es:
        for pid, id_k, _ws, sl_k in matchers:
            if (id_k | sl_k) & es: return pid
    return ""

def _summarize_normalized_entries(entries: list[dict[str, Any]], matchers: list[tuple[str, set[str], set[str], set[str]]]) -> dict[str, Any]:
    by_model: dict[str, dict[str, int]] = {}; by_conv: dict[str, int] = {}; by_proj: dict[str, int] = {}; by_pt: dict[str, dict[str, int]] = {}
    tot_m = tot_in = tot_ca = tot_out = unattr_m = 0
    for it in entries:
        m, in_t, c_t, out_t, toks, mk = it["micros"], it["in"], it["cached"], it["out"], it["tokens"], it["model_key"]
        tot_m += m; tot_in += in_t; tot_ca += c_t; tot_out += out_t
        mb = by_model.setdefault(mk, {"micros": 0, "in": 0, "cached": 0, "out": 0, "tokens": 0, "calls": 0})
        mb["micros"] += m; mb["in"] += in_t; mb["cached"] += c_t; mb["out"] += out_t; mb["tokens"] += toks; mb["calls"] += 1
        if it["conversation_id"]: by_conv[it["conversation_id"]] = by_conv.get(it["conversation_id"], 0) + m
        mpid = _match_entry_project(it, matchers) if matchers else _norm_pk(it["project_id"] or it["workspace_slug"] or (Path(it["workspace_path"] or it["workspace"]).name if (it["workspace_path"] or it["workspace"]) else ""))
        if mpid:
            by_proj[mpid] = by_proj.get(mpid, 0) + m
            pt = by_pt.setdefault(mpid, {"in": 0, "cached": 0, "out": 0, "tokens": 0})
            pt["in"] += in_t; pt["cached"] += c_t; pt["out"] += out_t; pt["tokens"] += toks
        else: unattr_m += m
    return {"entries": entries, "total_micros": tot_m, "total_usd": round(tot_m / MICRO_PER_USD, 2), "uncached_input_tokens": tot_in, "cached_input_tokens": tot_ca, "output_tokens": tot_out, "total_tokens": tot_in + tot_ca + tot_out, "by_model": by_model, "by_conv": by_conv, "by_project": by_proj, "by_project_tokens": by_pt, "unattributed_micros": unattr_m}

def get_window_direct_api_summary(
    bg_dir: Path | None, start_d: date, end_d: date, *,
    now_ep: float | None = None, direct_api_entries: Any = None, project_hierarchy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Load, filter ([start_d, end_d] in DISPLAY_TZ), normalize, and aggregate direct Gemini API entries."""
    if direct_api_entries is not None:
        raw_entries = direct_api_entries.get("entries") if isinstance(direct_api_entries, dict) else list(direct_api_entries or ())
    else:
        eff_now = float(now_ep) if now_ep is not None else datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59, tzinfo=DISPLAY_TZ).timestamp()
        try: raw_entries = (gemini_budget.get_ledger_entries_and_limits(bg_dir=bg_dir, now_ts=eff_now) or {}).get("entries") or []
        except Exception: raw_entries = []
    norm: list[dict[str, Any]] = []
    for raw in raw_entries or ():
        if not isinstance(raw, dict): continue
        ep = gemini_budget._entry_ts(raw)
        if ep <= 0.0:
            for k in ("ts", "created_at", "timestamp"):
                if p := gemini_budget._parse_utc_epoch(raw.get(k)): ep = p; break
        if ep <= 0.0 or not (start_d <= (dt_loc := datetime.fromtimestamp(ep, tz=DISPLAY_TZ)).date() <= end_d): continue
        micros = _nni(raw.get("micros"))
        if micros == 0 and raw.get("usd") is not None: micros = round(_nnf(raw.get("usd")) * MICRO_PER_USD)
        in_t, c_t, out_t = _nni(raw.get("in") or raw.get("uncached_input_tokens")), _nni(raw.get("cached") or raw.get("cached_input_tokens")), _nni(raw.get("out") or raw.get("output_tokens"))
        norm.append({
            "ts": ep, "date_iso": dt_loc.date().isoformat(), "micros": micros, "in": in_t, "cached": c_t, "out": out_t, "tokens": in_t + c_t + out_t,
            "model_key": classify_model_key(str(raw.get("model") or raw.get("model_key") or raw.get("kind") or "hydrogen")),
            "project_id": str(raw.get("project_id") or raw.get("pid") or "").strip(), "workspace": str(raw.get("workspace") or "").strip(),
            "workspace_path": str(raw.get("workspace_path") or "").strip(), "workspace_slug": str(raw.get("workspace_slug") or raw.get("slug") or raw.get("ws_slug") or "").strip(),
            "conversation_id": str(raw.get("conversation_id") or raw.get("conv_id") or "").strip(),
        })
    return _summarize_normalized_entries(norm, _build_project_matchers(_collect_hierarchy_projects(project_hierarchy)))

def filter_direct_api_summary_for_project(summary: dict[str, Any] | None, project_meta: dict[str, Any]) -> dict[str, Any]:
    """Filter a window direct API summary down to entries belonging to a single scoped project."""
    matchers = _build_project_matchers([project_meta])
    return _summarize_normalized_entries([dict(e) for e in ((summary or {}).get("entries") or ()) if _match_entry_project(e, matchers)], matchers)

def _new_model_card_stub(mk: str, spec: dict[str, Any], date_iso: str, bg_dir: Path | None) -> dict[str, Any]:
    ep = resolve_rate_epoch(mk, date_iso, forecast=False, bg_dir=bg_dir)
    in_r, ca_r, out_r = (round(_nni(ep.get(k)) / MICRO_PER_USD, 4) for k in ("input_micros", "cache_read_micros", "output_micros"))
    pk = str(spec.get("pool_key") or "google")
    return {
        "model_key": mk, "label": str(spec.get("label") or mk), "short_label": str(spec.get("short_label") or mk),
        "pool": str(spec.get("pool_label") or ("Antigravity Gemini Pool" if pk == "google" else "Partner Pool")), "pool_key": pk,
        "vendor_family": _VENDOR_BY_POOL.get(pk, ""), "quota_group": str(spec.get("quota_group") or ""), "rate_label": f"${in_r:.2f}/${out_r:.2f}",
        "actual_calls": 0, "est_tokens": 0, "tokens": 0, "est_cost_usd": 0.0, "cost_share_pct": 0.0, "token_share_pct": 0.0,
        "deprecated": bool(is_model_sunset(mk, date_iso)), "sunset_date": spec.get("sunset_date"), "replacement_models": list(spec.get("replacement_models") or ()),
        "input_usd_per_1m": in_r, "cached_usd_per_1m": ca_r, "output_usd_per_1m": out_r, "effective_from": str(ep.get("effective_from") or ""),
        "is_override": bool(ep.get("is_override") or ep.get("note") == "Configured override"), "uncached_input_tokens": 0, "cached_input_tokens": 0,
        "output_tokens": 0, "cache_hit_pct": 0.0, "cache_savings_usd": 0.0, "api_retail_usd": 0.0, "ide_retail_micros": 0,
    }

def reconcile_model_rate_card(
    rate_card: list[dict[str, Any]], direct_api_summary: dict[str, Any] | None, *, end_d: date | None = None, bg_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Fold direct API spend & tokens onto real model rows with exact integer-cent reconciliation."""
    date_iso, specs = (end_d or datetime.now(DISPLAY_TZ).date()).isoformat(), get_model_specs_map() or {}
    by_model, rows = (direct_api_summary or {}).get("by_model") or {}, [dict(r) for r in (rate_card or ()) if isinstance(r, dict)]
    seen = {str(r.get("model_key") or "") for r in rows}
    for mk, mb in by_model.items():
        if mk not in seen and (_nni(mb.get("micros")) > 0 or _nni(mb.get("tokens")) > 0):
            rows.append(_new_model_card_stub(mk, specs.get(mk) or {}, date_iso, bg_dir)); seen.add(mk)
    if not rows: return []
    for r in rows:
        mb = by_model.get(str(r.get("model_key") or "hydrogen")) or {}
        ide_m = _nni(r.get("ide_retail_micros")) if r.get("ide_retail_micros") is not None else (_nni(r.get("cost_usd_micros")) if r.get("cost_usd_micros") is not None else round(_nnf(r.get("est_cost_usd") if r.get("est_cost_usd") is not None else r.get("api_retail_usd")) * MICRO_PER_USD))
        api_m, ide_tok, api_tok = _nni(mb.get("micros")), _nni(r.get("tokens") if r.get("tokens") is not None else r.get("est_tokens")), _nni(mb.get("tokens"))
        u_in, c_in, out_t = _nni(r.get("uncached_input_tokens")) + _nni(mb.get("in")), _nni(r.get("cached_input_tokens")) + _nni(mb.get("cached")), _nni(r.get("output_tokens")) + _nni(mb.get("out"))
        tot_tok = ide_tok + api_tok if (ide_tok > 0 or api_tok > 0) else (u_in + c_in + out_t)
        r.update({"ide_retail_micros": ide_m, "direct_api_micros": api_m, "market_value_micros": ide_m + api_m, "uncached_input_tokens": u_in, "cached_input_tokens": c_in, "output_tokens": out_t, "input_tokens": u_in + c_in, "total_input_tokens": u_in + c_in, "ide_tokens": ide_tok, "direct_api_tokens": api_tok, "tokens": tot_tok, "est_tokens": tot_tok, "cache_hit_pct": _cache_hit_pct(u_in, c_in)})
    tot_ide_m, tot_api_m, tot_tok = sum(r["ide_retail_micros"] for r in rows), sum(r["direct_api_micros"] for r in rows), sum(r["tokens"] for r in rows)
    tot_mkt_m = tot_ide_m + tot_api_m
    ide_u = distribute_cents_by_micros([r["ide_retail_micros"] for r in rows], round(round(tot_ide_m / MICRO_PER_USD, 2) * 100))
    api_u = distribute_cents_by_micros([r["direct_api_micros"] for r in rows], round(round(tot_api_m / MICRO_PER_USD, 2) * 100))
    mkt_u = distribute_cents_by_micros([r["market_value_micros"] for r in rows], round(round(tot_mkt_m / MICRO_PER_USD, 2) * 100))
    for i, r in enumerate(rows):
        r["ide_retail_usd"] = r["api_retail_usd"] = r["est_cost_usd"] = ide_u[i]
        r["direct_api_usd"], r["cost_usd"], r["market_value_usd"] = api_u[i], api_u[i], mkt_u[i]
        r["cost_share_pct"] = round((r["market_value_micros"] / tot_mkt_m) * 100.0, 1) if tot_mkt_m > 0 else 0.0
        r["token_share_pct"] = round((r["tokens"] / tot_tok) * 100.0, 1) if tot_tok > 0 else 0.0
    rows.sort(key=lambda r: (-r["market_value_usd"], -r["api_retail_usd"], -r["tokens"], r["model_key"]))
    return rows

def reconcile_project_cost_rows(
    projects: list[dict[str, Any]], direct_api_summary: dict[str, Any] | None, *,
    plan_usd: float = 0.0, credits_usd: float = 0.0, total_ide_retail_micros: int | None = None,
    direct_api_by_proj: dict[str, int] | None = None, cache_savings_by_proj: dict[str, float] | None = None,
    tokens_split_by_proj: dict[str, tuple[int, ...]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Attribute direct API spend/tokens onto projects with exact 0.00 USD market-value reconciliation."""
    entries, matchers = (direct_api_summary or {}).get("entries") or (), _build_project_matchers(projects)
    api_m_pid: dict[str, int] = {}; api_t_pid: dict[str, dict[str, int]] = {}; unattr_api_m = 0
    if entries:
        for e in entries:
            m = _nni(e.get("micros"))
            if pid := _match_entry_project(e, matchers):
                api_m_pid[pid] = api_m_pid.get(pid, 0) + m
                pt = api_t_pid.setdefault(pid, {"in": 0, "cached": 0, "out": 0})
                pt["in"] += _nni(e.get("in")); pt["cached"] += _nni(e.get("cached")); pt["out"] += _nni(e.get("out"))
            else: unattr_api_m += m
    elif direct_api_by_proj:
        for rk, val in direct_api_by_proj.items():
            if pid := _match_entry_project({"project_id": rk, "workspace_slug": rk}, matchers): api_m_pid[pid] = api_m_pid.get(pid, 0) + _nni(val)
            else: unattr_api_m += _nni(val)
    active = []
    for p in projects:
        pid, steps, ide_tok = str(p.get("project_id") or ""), _nni(p.get("window_steps")), _nni(p.get("window_tokens"))
        ide_m = _nni(p.get("window_cost_micros")) if p.get("window_cost_micros") is not None else round(_nnf(p.get("window_cost_usd")) * MICRO_PER_USD)
        api_m, at = api_m_pid.get(pid, 0), api_t_pid.get(pid) or {"in": 0, "cached": 0, "out": 0}
        if steps > 0 or ide_tok > 0 or ide_m > 0 or api_m > 0 or (at["in"] + at["cached"] + at["out"]) > 0: active.append((p, steps, ide_tok, ide_m, api_m, at))
    sum_ide_m, sum_api_m = sum(x[3] for x in active), sum(x[4] for x in active)
    tot_api_m = _nni((direct_api_summary or {}).get("total_micros")) if entries else (sum_api_m + unattr_api_m)
    unattr_api_m = max(0, tot_api_m - sum_api_m)
    has_ide_t = total_ide_retail_micros is not None and sum_ide_m <= total_ide_retail_micros
    eff_ide_tot = total_ide_retail_micros if has_ide_t else sum_ide_m
    unattr_ide_m = max(0, eff_ide_tot - sum_ide_m) if has_ide_t else 0
    ide_u = distribute_cents_by_micros([*[x[3] for x in active], unattr_ide_m], round(round(eff_ide_tot / MICRO_PER_USD, 2) * 100))
    api_u = distribute_cents_by_micros([*[x[4] for x in active], unattr_api_m], round(round(tot_api_m / MICRO_PER_USD, 2) * 100))
    mkt_u = distribute_cents_by_micros([*[x[3] + x[4] for x in active], unattr_ide_m + unattr_api_m], round(round((eff_ide_tot + tot_api_m) / MICRO_PER_USD, 2) * 100))
    alloc_w = [x[3] for x in active] if sum_ide_m > 0 else [x[1] for x in active]
    plan_u, cred_u = distribute_cents_by_micros(alloc_w, round(_nnf(plan_usd) * 100)), distribute_cents_by_micros(alloc_w, round(_nnf(credits_usd) * 100))
    tot_aw, tot_mkt_m, split_map, sav_map, rows = sum(alloc_w), sum(x[3] + x[4] for x in active), tokens_split_by_proj or {}, cache_savings_by_proj or {}, []
    for i, (p, steps, ide_tok, ide_m, api_m, at) in enumerate(active):
        pid, slug = str(p.get("project_id") or ""), _project_slug(p)
        sp = split_map.get(pid) or split_map.get(_norm_pk(pid)) or split_map.get(slug)
        if isinstance(sp, (list, tuple)) and len(sp) >= 2: u_ide, c_ide = _nni(sp[0]), _nni(sp[1]); o_ide = _nni(sp[2]) if len(sp) >= 3 else max(0, ide_tok - u_ide - c_ide)
        else: u_ide, c_ide, o_ide = split_estimated_tokens(ide_tok)
        u_in, c_in, out_t, api_tok = u_ide + at["in"], c_ide + at["cached"], o_ide + at["out"], at["in"] + at["cached"] + at["out"]
        sav_val = sav_map.get(pid) if pid in sav_map else sav_map.get(_norm_pk(pid), sav_map.get(slug, p.get("cache_savings_usd")))
        plan_sh = round(plan_u[i] + cred_u[i], 2)
        rows.append({
            "project_id": pid, "project_name": str(p.get("project_name") or pid), "slug": slug, "color_slot": int(p.get("color_slot") or 0),
            "repo_provider": str(p.get("repo_provider") or ""), "repo_label": str(p.get("repo_label") or ""), "repo_url": str(p.get("repo_url") or ""),
            "steps": steps, "ide_tokens": ide_tok, "direct_api_tokens": api_tok, "tokens": ide_tok + api_tok,
            "uncached_input_tokens": u_in, "cached_input_tokens": c_in, "cached_tokens": c_in, "output_tokens": out_t, "input_tokens": u_in + c_in,
            "cache_hit_pct": _cache_hit_pct(u_in, c_in), "pool_share_pct": round((alloc_w[i] / tot_aw) * 100.0, 1) if tot_aw > 0 else 0.0,
            "pct_of_total_cost": 0.0, "cost_share_pct": round(((ide_m + api_m) / tot_mkt_m) * 100.0, 1) if tot_mkt_m > 0 else 0.0,
            "direct_api_usd": api_u[i], "cost_usd": api_u[i], "allocated_plan_usd": plan_u[i], "allocated_credits_usd": cred_u[i],
            "allocated_plan_share_usd": plan_sh, "true_allocated_cost_usd": round(plan_sh + api_u[i], 2),
            "ide_retail_usd": ide_u[i], "api_retail_value_usd": ide_u[i], "market_value_usd": mkt_u[i], "cache_savings_usd": round(_nnf(sav_val), 2),
        })
    tot_true = sum(r["true_allocated_cost_usd"] for r in rows)
    for r in rows: r["pct_of_total_cost"] = round((r["true_allocated_cost_usd"] / tot_true) * 100.0, 1) if tot_true > 0.0 else 0.0
    rows.sort(key=lambda r: (-r["true_allocated_cost_usd"], -r["market_value_usd"], -r["steps"], r["project_id"]))
    ak = ("allocated_plan_usd", "allocated_credits_usd", "allocated_plan_share_usd", "direct_api_usd", "true_allocated_cost_usd", "pool_share_pct", "pct_of_total_cost", "api_retail_value_usd", "ide_retail_usd", "market_value_usd", "cache_savings_usd")
    meta = {"unattributed_api_micros": unattr_api_m, "unattributed_api_usd": api_u[-1] if active else round(unattr_api_m / MICRO_PER_USD, 2), "unattributed_ide_micros": unattr_ide_m, "unattributed_market_value_usd": mkt_u[-1] if active else round((eff_ide_tot + tot_api_m) / MICRO_PER_USD, 2)}
    return rows, {r["project_id"]: {k: r[k] for k in ak} for r in rows}, meta

def build_daily_cost_by_model(
    model_series: dict[str, Any] | None, model_usage_rows: list[dict[str, Any]] | None, *,
    direct_api_summary: dict[str, Any] | None = None, bg_dir: Path | None = None, start_d: date, end_d: date,
    now_ep: float | None = None, period: Any = None, project_id: str = "", project_aliases: tuple[str, ...] | list[str] = (), direct_api_entries: Any = None,
) -> dict[str, Any]:
    """Build cadence-aware daily/hourly/weekly stacked cost series per real model (IDE + Direct API)."""
    eff_now = float(now_ep) if now_ep is not None else datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59, tzinfo=DISPLAY_TZ).timestamp()
    eff_ms = _aggregate_ms_if_needed(model_series)
    cadence, step_hours, dates = _resolve_cadence_and_dates(eff_ms, start_d, end_d, eff_now, period)
    n_bins = len(dates)
    ide_layers: dict[str, list[float]] = {}
    if isinstance(eff_ms, dict) and isinstance(eff_ms.get("cost_layers"), dict):
        for mk, vals in eff_ms["cost_layers"].items():
            if isinstance(vals, (list, tuple)): ide_layers[str(mk)] = [(_nnf(vals[i]) if i < len(vals) else 0.0) for i in range(n_bins)]
    if sum(sum(v) for v in ide_layers.values()) <= 0.0 and model_usage_rows and n_bins > 0:
        for r in model_usage_rows:
            if isinstance(r, dict) and (mk := str(r.get("model_key") or "")) and (ret := _nnf(r.get("ide_retail_usd") if r.get("ide_retail_usd") is not None else (r.get("est_cost_usd") if r.get("est_cost_usd") is not None else r.get("api_retail_usd")))) > 0.0:
                ide_layers[mk] = [ret / n_bins] * n_bins
    if direct_api_summary is None or direct_api_entries is not None:
        direct_api_summary = get_window_direct_api_summary(bg_dir, start_d, end_d, now_ep=eff_now, direct_api_entries=direct_api_entries)
    scope_m = _build_project_matchers([{"project_id": project_id, "workspaces": list(project_aliases or ())}]) if project_id else []
    h_idx = {(l[:10], int(l[11:13])): i for i, l in enumerate(dates) if step_hours == 1 and len(l) >= 13 and l[11:13].isdigit()}
    d_idx = {l[:10]: i for i, l in enumerate(dates) if step_hours == 24 and len(l) >= 10}
    w_starts = [date.fromisoformat(l[:10]) for l in dates] if step_hours == 168 else []
    api_bins: dict[str, list[int]] = {}
    for e in (direct_api_summary or {}).get("entries") or ():
        if scope_m and not _match_entry_project(e, scope_m): continue
        dt_l = datetime.fromtimestamp(float(e["ts"]), tz=DISPLAY_TZ)
        idx = h_idx.get((dt_l.strftime("%Y-%m-%d"), dt_l.hour)) if step_hours == 1 else (d_idx.get(dt_l.strftime("%Y-%m-%d")) if step_hours == 24 else (pos if 0 <= (pos := bisect_right(w_starts, dt_l.date()) - 1) < n_bins else None))
        if idx is not None and (mk := str(e.get("model_key") or "")): api_bins.setdefault(mk, [0] * n_bins)[idx] += _nni(e.get("micros"))
    specs, r_lbl = get_model_specs_map() or {}, {str(r.get("model_key") or ""): str(r.get("label") or r.get("short_label") or "") for r in (model_usage_rows or ()) if isinstance(r, dict)}
    ms_lbl = (eff_ms.get("labels") if isinstance(eff_ms, dict) and isinstance(eff_ms.get("labels"), dict) else {})
    series: list[dict[str, Any]] = []
    for mk in dict.fromkeys([*ide_layers.keys(), *api_bins.keys()]):
        ide_arr, api_arr = ide_layers.get(mk) or [0.0] * n_bins, [m / MICRO_PER_USD for m in (api_bins.get(mk) or [0] * n_bins)]
        comb = [round(ide_arr[i] + api_arr[i], 4) for i in range(n_bins)]
        ide_u, api_u = round(sum(ide_arr), 2), round(sum(api_arr), 2)
        if (tot_u := round(ide_u + api_u, 2)) <= 0.0 and not any(v > 0.0 for v in comb): continue
        series.append({"model_key": mk, "label": r_lbl.get(mk) or str(ms_lbl.get(mk) or "") or str((specs.get(mk) or {}).get("label") or mk), "total_usd": tot_u, "direct_api_usd": api_u, "ide_retail_usd": ide_u, "data": comb})
    series.sort(key=lambda s: (-s["total_usd"], s["model_key"]))
    tot_ide, tot_api = round(sum(s["ide_retail_usd"] for s in series), 2), round(sum(s["direct_api_usd"] for s in series), 2)
    return {"cadence": cadence, "step_hours": step_hours, "dates": dates, "keys": [s["model_key"] for s in series], "labels": {s["model_key"]: s["label"] for s in series}, "series": series, "totals": {"ide_retail_usd": tot_ide, "direct_api_usd": tot_api, "market_value_usd": round(tot_ide + tot_api, 2), "all": round(tot_ide + tot_api, 2)}}


def strip_direct_api_usage(
    model_rows: list[dict[str, Any]], api_by_m: dict[str, Any], splits: dict[str, list[int]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, list[int]] | None, int]:
    """Strip direct API tokens from shallow copies of model_rows and splits, returning (ide_rows, ide_splits, ide_tok_sum)."""
    ide_rows: list[dict[str, Any]] = []
    for r in model_rows:
        mb = (api_by_m.get(str(r.get("model_key") or "")) or {}) if isinstance(api_by_m, dict) else {}
        api_tok, api_in, api_ca, api_out = _nni(mb.get("tokens")), _nni(mb.get("in")), _nni(mb.get("cached")), _nni(mb.get("out"))
        base_tok = _nni(r["est_tokens"] if r.get("est_tokens") is not None else r.get("tokens"))
        nr = {**r, "est_tokens": max(0, base_tok - api_tok)}
        if "tokens" in nr:
            nr["tokens"] = max(0, _nni(nr.get("tokens")) - api_tok)
        for dst_k, sub_v in (("uncached_input_tokens", api_in), ("cached_input_tokens", api_ca), ("output_tokens", api_out)):
            if dst_k in nr:
                nr[dst_k] = max(0, _nni(nr.get(dst_k)) - sub_v)
        has_split_in = ("uncached_input_tokens" in nr) or ("cached_input_tokens" in nr)
        in_tot = (_nni(nr.get("uncached_input_tokens")) + _nni(nr.get("cached_input_tokens"))) if has_split_in else None
        for in_k in ("input_tokens", "total_input_tokens"):
            if in_k in nr:
                nr[in_k] = in_tot if in_tot is not None else max(0, _nni(nr.get(in_k)) - api_in - api_ca)
        ide_rows.append(nr)
    ide_splits = {
        mk: [max(0, _nni(sp[0]) - _nni((api_by_m.get(mk) or {}).get("in"))), max(0, _nni(sp[1]) - _nni((api_by_m.get(mk) or {}).get("cached"))), max(0, _nni(sp[2]) - _nni((api_by_m.get(mk) or {}).get("out")))]
        for mk, sp in splits.items()
    } if isinstance(splits, dict) else splits
    return ide_rows, ide_splits, sum(r["est_tokens"] for r in ide_rows)

