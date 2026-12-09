#!/usr/bin/env python3
"""agy_nexus.project_billing — Per-Project Cost Attribution, Cache Savings & Rate Cards."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from agy_nexus.billing_reconcile import (
    MICRO_PER_USD,
    _build_project_matchers,
    _cache_hit_pct,
    _collect_hierarchy_projects,
    _match_entry_project,
    _nnf,
    _nni,
    _norm_pk,
    _project_slug,
    build_daily_cost_by_model,
    filter_direct_api_summary_for_project,
    get_window_direct_api_summary,
    reconcile_model_rate_card,
    reconcile_project_cost_rows,
)
from agy_nexus.model_pricing import resolve_rate_epoch, split_estimated_tokens
from agy_nexus.pool_cost_series import build_daily_cost_by_pool, build_daily_cost_by_project, compute_project_three_pool_splits
from agy_nexus.telemetry_scanner import DISPLAY_TZ

_non_neg_int, _non_neg_float, _normalize_proj_key = _nni, _nnf, _norm_pk


def compute_cache_savings_micros(model_key: str, date_iso: str, cached_input_tokens: int, *, bg_dir: Path | None = None) -> int:
    """Compute micro-USD saved by prompt caching vs uncached input pricing for a model/date."""
    if (cached := max(0, int(cached_input_tokens or 0))) <= 0: return 0
    ep = resolve_rate_epoch(model_key, date_iso, forecast=False, bg_dir=bg_dir)
    return round(cached * max(0, int(ep.get("input_micros") or 0) - int(ep.get("cache_read_micros") or 0)) / 1_000_000)


def sum_project_direct_api_micros(
    *, bg_dir: Path | None = None, start_d: date, end_d: date, now_ep: float,
) -> tuple[dict[str, int], dict[str, int], int]:
    """Sum settled gemini_budget ledger entries in [start_d, end_d] (local TZ) by project and conversation."""
    s = get_window_direct_api_summary(bg_dir, start_d, end_d, now_ep=now_ep)
    return s["by_project"], s["by_conv"], s["total_micros"]


def _enrich_single_model_row(
    row: dict[str, Any], *, date_iso: str, model_tok_splits: dict[str, list[int]] | None,
    model_cache_savings: dict[str, int] | None, bg_dir: Path | None,
) -> dict[str, Any]:
    mk = str(row.get("model_key") or "hydrogen")
    ep = resolve_rate_epoch(mk, date_iso, forecast=False, bg_dir=bg_dir)
    in_rate, ca_rate, out_rate = (round(_nni(ep.get(k)) / MICRO_PER_USD, 4) for k in ("input_micros", "cache_read_micros", "output_micros"))
    est_tokens = _nni(row.get("est_tokens") if row.get("est_tokens") is not None else row.get("tokens"))
    sp = (model_tok_splits or {}).get(mk)
    if isinstance(sp, (list, tuple)) and len(sp) >= 3:
        u_in, c_in, out_t = _nni(sp[0]), _nni(sp[1]), _nni(sp[2])
    elif row.get("uncached_input_tokens") is not None or row.get("cached_input_tokens") is not None:
        u_in, c_in, out_t = _nni(row.get("uncached_input_tokens")), _nni(row.get("cached_input_tokens")), _nni(row.get("output_tokens"))
    else:
        u_in, c_in, out_t = split_estimated_tokens(est_tokens)
    sav_micros = _nni(model_cache_savings[mk]) if (model_cache_savings is not None and mk in model_cache_savings) else compute_cache_savings_micros(mk, date_iso, c_in, bg_dir=bg_dir)
    cost_m = _nni(row.get("cost_usd_micros")) if row.get("cost_usd_micros") is not None else round(_nnf(row.get("est_cost_usd")) * MICRO_PER_USD)
    est_cost = _nnf(row.get("est_cost_usd")) if row.get("est_cost_usd") is not None else (cost_m / MICRO_PER_USD)
    enriched = {
        "input_usd_per_1m": in_rate, "cached_usd_per_1m": ca_rate, "output_usd_per_1m": out_rate,
        "effective_from": str(ep.get("effective_from") or ""), "is_override": bool(ep.get("is_override") or ep.get("note") == "Configured override"),
        "uncached_input_tokens": u_in, "cached_input_tokens": c_in, "output_tokens": out_t,
        "input_tokens": u_in + c_in, "total_input_tokens": u_in + c_in,
        "cache_hit_pct": _cache_hit_pct(u_in, c_in), "cache_savings_usd": round(sav_micros / MICRO_PER_USD, 2),
        "api_retail_usd": round(est_cost, 2), "ide_retail_micros": cost_m, "cost_usd_micros": cost_m,
    }
    row.update(enriched)
    return {
        "model_key": mk, "label": str(row.get("label") or mk), "short_label": str(row.get("short_label") or mk),
        "pool": str(row.get("pool") or ""), "pool_key": str(row.get("pool_key") or "google"),
        "vendor_family": str(row.get("vendor_family") or ""), "quota_group": str(row.get("quota_group") or ""),
        "rate_label": str(row.get("rate_label") or f"${in_rate:.2f}/${out_rate:.2f}"),
        "actual_calls": _nni(row.get("actual_calls")), "est_tokens": est_tokens, "tokens": est_tokens,
        "est_cost_usd": enriched["api_retail_usd"], "cost_share_pct": round(_nnf(row.get("cost_share_pct")), 1),
        "token_share_pct": round(_nnf(row.get("token_share_pct")), 1), "deprecated": bool(row.get("deprecated")),
        "sunset_date": row.get("sunset_date"), "replacement_models": list(row.get("replacement_models") or ()), **enriched,
    }


def build_model_rate_card(
    model_rows: list[dict[str, Any]], *, end_d: date | None = None, model_tok_splits: dict[str, list[int]] | None = None,
    model_cache_savings: dict[str, int] | None = None, bg_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Build formatted per-model rate card rows sorted descending by api_retail_usd then tokens."""
    date_iso = (end_d or datetime.now(DISPLAY_TZ).date()).isoformat()
    cards = [_enrich_single_model_row(r, date_iso=date_iso, model_tok_splits=model_tok_splits, model_cache_savings=model_cache_savings, bg_dir=bg_dir) for r in (model_rows or []) if isinstance(r, dict)]
    cards.sort(key=lambda r: (-r["api_retail_usd"], -r["est_tokens"], r["model_key"]))
    return cards


def enrich_model_rate_rows(
    model_rows: list[dict[str, Any]], *, end_d: date, model_tok_splits: dict[str, list[int]] | None = None,
    model_cache_savings: dict[str, int] | None = None, bg_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Attach live rate-epoch rates, token splits, cache savings, and retail USD to model rows."""
    return build_model_rate_card(model_rows, end_d=end_d, model_tok_splits=model_tok_splits, model_cache_savings=model_cache_savings, bg_dir=bg_dir)


def build_home_project_cost_rows(
    top_projects: list[dict[str, Any]], *, plan_usd: float, credits_usd: float,
    direct_api_by_proj: dict[str, int], cache_savings_by_proj: dict[str, float] | None = None,
    tokens_split_by_proj: dict[str, tuple[int, ...]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build Client & Project Cost Breakdown rows and a matching fleet allocation index."""
    candidates = _collect_hierarchy_projects(None, extra=top_projects)
    rows, alloc_idx, _meta = reconcile_project_cost_rows(
        candidates, None, plan_usd=plan_usd, credits_usd=credits_usd,
        direct_api_by_proj=direct_api_by_proj, cache_savings_by_proj=cache_savings_by_proj, tokens_split_by_proj=tokens_split_by_proj,
    )
    return rows, alloc_idx


def _build_session_ledger_row(
    sess: dict[str, Any], rs: dict[str, Any], *, direct_micros: int, date_iso: str, bg_dir: Path | None,
) -> dict[str, Any] | None:
    if not (cid := str(sess.get("conversation_id") or "")): return None
    w_steps = _nni(sess.get("window_steps") if sess.get("window_steps") is not None else rs.get("win_steps"))
    w_tokens = _nni(sess.get("window_tokens") if sess.get("window_tokens") is not None else rs.get("win_tokens"))
    direct_usd = round(_nni(direct_micros) / MICRO_PER_USD, 2)
    if w_steps <= 0 and w_tokens <= 0 and direct_usd <= 0.0: return None

    cost_m = _nni(sess.get("window_cost_micros") if sess.get("window_cost_micros") is not None else rs.get("win_cost_micros"))
    retail_usd = round(cost_m / MICRO_PER_USD, 2) if cost_m > 0 else round(_nnf(sess.get("window_cost_usd")), 2)
    src = sess if (sess.get("uncached_input_tokens") is not None or sess.get("cached_input_tokens") is not None) else rs
    sp = sess.get("tok_split") or rs.get("tok_split")
    if src.get("uncached_input_tokens") is not None or src.get("cached_input_tokens") is not None:
        u_in, c_in, out_t = _nni(src.get("uncached_input_tokens")), _nni(src.get("cached_input_tokens")), _nni(src.get("output_tokens"))
    elif isinstance(sp, (list, tuple)) and len(sp) >= 3:
        u_in, c_in, out_t = _nni(sp[0]), _nni(sp[1]), _nni(sp[2])
    else: u_in, c_in, out_t = split_estimated_tokens(w_tokens)

    if sess.get("cache_savings_usd") is not None: sav_usd = round(_nnf(sess.get("cache_savings_usd")), 2)
    elif rs.get("cache_savings_micros") is not None: sav_usd = round(_nni(rs.get("cache_savings_micros")) / MICRO_PER_USD, 2)
    else:
        mk = str(sess.get("model_key") or rs.get("dominant_model_key") or "hydrogen")
        sav_usd = round(compute_cache_savings_micros(mk, date_iso, c_in, bg_dir=bg_dir) / MICRO_PER_USD, 2)
    ws_path = str(sess.get("workspace_path") or "")
    return {
        "conversation_id": cid, "short_id": str(sess.get("short_id") or cid[:8]), "title": str(sess.get("title") or cid[:8]),
        "wave_label": str(sess.get("wave_label") or sess.get("mode") or ("WORKTREE" if "/worktrees/" in ws_path else "MAIN TREE")),
        "updated_at": str(sess.get("last_updated") or sess.get("updated_at") or ""), "last_updated_ts": _nnf(sess.get("last_updated_ts")),
        "steps": w_steps, "tokens": w_tokens, "uncached_input_tokens": u_in, "cached_input_tokens": c_in, "output_tokens": out_t,
        "cache_hit_pct": _cache_hit_pct(u_in, c_in), "direct_api_usd": direct_usd,
        "api_retail_value_usd": retail_usd, "market_value_usd": round(retail_usd + direct_usd, 2),
        "cache_savings_usd": sav_usd, "status": str(sess.get("status") or "IDLE"), "is_running": bool(sess.get("is_running")),
    }


def build_scoped_project_billing(
    *, project_meta: dict[str, Any], period: dict[str, Any], root_sess_stats: dict[str, dict[str, Any]],
    project_sessions: list[dict[str, Any]], model_rows: list[dict[str, Any]],
    fleet_alloc: dict[str, Any] | None, direct_api_by_conv: dict[str, int],
    bg_dir: Path | None = None, end_d: date | None = None, direct_api_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build scoped project billing KPIs, per-session cost ledger, and reconciled model rate card."""
    if (eff_end_d := end_d) is None:
        raw_end = str((period or {}).get("end_date") or "")[:10]
        try: eff_end_d = date.fromisoformat(raw_end) if raw_end else datetime.now(DISPLAY_TZ).date()
        except ValueError: eff_end_d = datetime.now(DISPLAY_TZ).date()
    proj_api = filter_direct_api_summary_for_project(direct_api_summary, project_meta) if direct_api_summary is not None else None
    rate_card = reconcile_model_rate_card(build_model_rate_card(model_rows, end_d=eff_end_d, bg_dir=bg_dir), proj_api, end_d=eff_end_d, bg_dir=bg_dir)
    ledger, seen_cids, date_iso = [], set(), eff_end_d.isoformat()
    for sess in project_sessions or []:
        if isinstance(sess, dict) and (cid := str(sess.get("conversation_id") or "")) and cid not in seen_cids:
            seen_cids.add(cid)
            if row := _build_session_ledger_row(sess, (root_sess_stats or {}).get(cid) or {}, direct_micros=(direct_api_by_conv or {}).get(cid, 0), date_iso=date_iso, bg_dir=bg_dir): ledger.append(row)
    ledger.sort(key=lambda r: (-r["last_updated_ts"], -r["steps"], r["conversation_id"]))
    alloc, sess_count = fleet_alloc or {}, len(ledger)
    steps = sum(r["steps"] for r in ledger) or _nni(project_meta.get("window_steps")) or sum(m["actual_calls"] for m in rate_card)
    retail_usd = round(sum(m["ide_retail_usd"] for m in rate_card) if rate_card else (sum(r["api_retail_value_usd"] for r in ledger) or _nnf(alloc.get("api_retail_value_usd"))), 2)
    alloc_plan, alloc_credits = round(_nnf(alloc.get("allocated_plan_usd")), 2), round(_nnf(alloc.get("allocated_credits_usd")), 2)
    direct_api = round(_nnf(alloc["direct_api_usd"]) if "direct_api_usd" in alloc else (sum(m["direct_api_usd"] for m in rate_card) if rate_card else sum(r["direct_api_usd"] for r in ledger)), 2)
    market_val = round(sum(m["market_value_usd"] for m in rate_card), 2) if rate_card else round(retail_usd + direct_api, 2)
    true_cost = round(alloc_plan + alloc_credits + direct_api, 2)
    cache_sav = round(sum(m["cache_savings_usd"] for m in rate_card) if rate_card else sum(r["cache_savings_usd"] for r in ledger), 2)
    u_sum = sum(m["uncached_input_tokens"] for m in rate_card) if rate_card else sum(r["uncached_input_tokens"] for r in ledger)
    c_sum = sum(m["cached_input_tokens"] for m in rate_card) if rate_card else sum(r["cached_input_tokens"] for r in ledger)
    return {
        "project_id": str(project_meta.get("project_id") or ""), "project_name": str(project_meta.get("project_name") or ""),
        "slug": _project_slug(project_meta), "pool_share_pct": round(_nnf(alloc.get("pool_share_pct")), 1),
        "ide_retail_usd": retail_usd, "api_retail_value_usd": retail_usd, "allocated_plan_usd": alloc_plan,
        "allocated_credits_usd": alloc_credits, "allocated_plan_share_usd": round(alloc_plan + alloc_credits, 2),
        "direct_api_usd": direct_api, "market_value_usd": market_val, "unattributed_market_value_usd": 0.0,
        "true_allocated_cost_usd": true_cost, "cache_savings_usd": cache_sav, "cache_hit_pct": _cache_hit_pct(u_sum, c_sum),
        "session_count": sess_count, "steps": steps, "tokens": sum(m["tokens"] for m in rate_card) if rate_card else sum(r["tokens"] for r in ledger),
        "cost_per_session_usd": round(true_cost / sess_count, 2) if sess_count > 0 else 0.0,
        "cost_per_1k_steps_usd": round((true_cost / steps) * 1000.0, 2) if steps > 0 else 0.0,
        "retail_per_session_usd": round(retail_usd / sess_count, 2) if sess_count > 0 else 0.0,
        "retail_per_1k_steps_usd": round((retail_usd / steps) * 1000.0, 2) if steps > 0 else 0.0,
        "session_cost_ledger": ledger, "model_rate_card": rate_card,
    }


def _build_role_cost_rows(subagent_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    tot_cost = sum(_nnf(r.get("est_cost_usd")) if r.get("est_cost_usd") is not None else (_nni(r.get("cost_usd_micros")) / MICRO_PER_USD) for r in (subagent_list or []) if isinstance(r, dict))
    for r in subagent_list or []:
        if not isinstance(r, dict): continue
        cost_m = _nni(r.get("cost_usd_micros"))
        retail = round(_nnf(r.get("est_cost_usd")) if r.get("est_cost_usd") is not None else (cost_m / MICRO_PER_USD), 2)
        rows.append({
            "role": str(r.get("role") or ""), "role_mode": str(r.get("role_mode") or "RW"),
            "runs": _nni(r.get("runs")), "steps": _nni(r.get("steps")), "tokens": _nni(r.get("tokens")),
            "cost_usd_micros": cost_m, "api_retail_usd": retail, "share_pct": round(_nnf(r.get("share_pct")), 1),
            "cost_share_pct": round((retail / tot_cost) * 100.0, 1) if tot_cost > 0.0 else 0.0,
            "avg_cost_usd_per_run": round(_nnf(r.get("avg_cost_usd_per_run")), 4),
            "dominant_model_key": str(r.get("dominant_model_key") or ""), "dominant_model_label": str(r.get("dominant_model_label") or ""),
        })
    rows.sort(key=lambda r: (-r["api_retail_usd"], -r["steps"], r["role"]))
    return rows


def _collect_scoped_sessions(project_scope: dict[str, Any], p_hier: dict[str, Any], target_pid: str) -> list[dict[str, Any]]:
    by_cid: dict[str, dict[str, Any]] = {}
    for pg in [*(p_hier.get("top_projects") or ()), *(p_hier.get("idle_projects") or ()), *(([p_hier["other_projects"]] if isinstance(p_hier.get("other_projects"), dict) else []))]:
        if isinstance(pg, dict) and str(pg.get("project_id") or "") == target_pid:
            for s in pg.get("sessions") or ():
                if isinstance(s, dict) and (cid := str(s.get("conversation_id") or "")): by_cid[cid] = s
    for s in project_scope.get("sessions") or ():
        if isinstance(s, dict) and (cid := str(s.get("conversation_id") or "")) and cid not in by_cid: by_cid[cid] = s
    return list(by_cid.values())


def _extract_proj_splits_and_savings(p_hier: dict[str, Any], root_sess_stats: dict[str, Any] | None, end_d: date, bg_dir: Path | None) -> tuple[dict[str, tuple[int, int, int]], dict[str, float]]:
    """Derive per-project (uncached_in, cached_in, out_tokens) splits and cache savings USD from window sessions."""
    splits_by_proj: dict[str, tuple[int, int, int]] = {}; savings_by_proj: dict[str, float] = {}
    if not isinstance(p_hier, dict) or not isinstance(root_sess_stats, dict) or not root_sess_stats: return splits_by_proj, savings_by_proj
    buckets: list[tuple[str, Any]] = []
    for pg in [*(p_hier.get("top_projects") or ()), *(p_hier.get("idle_projects") or ()), *([p_hier["other_projects"]] if isinstance(p_hier.get("other_projects"), dict) else [])]:
        if not isinstance(pg, dict): continue
        if pg.get("project_id") == "__other_projects__" or pg.get("is_rollup"):
            buckets.extend((str(op.get("project_id") or ""), op.get("sessions") or ()) for op in (pg.get("projects") or ()) if isinstance(op, dict))
            buckets.extend((str(s.get("project_id") or ""), (s,)) for s in (pg.get("sessions") or ()) if isinstance(s, dict))
        else: buckets.append((str(pg.get("project_id") or ""), pg.get("sessions") or ()))
    acc, date_iso = {}, end_d.isoformat()
    for pid, sess_iter in buckets:
        if not pid: continue
        st = acc.setdefault(pid, [0, 0, 0, 0, False, False, set()])
        for s in sess_iter:
            if not isinstance(s, dict) or not (cid := str(s.get("conversation_id") or "")) or cid in st[6]: continue
            st[6].add(cid)
            if not isinstance(rs := root_sess_stats.get(cid), dict) or not rs: continue
            sp, s_split, c_in = rs.get("tok_split"), False, 0
            if isinstance(sp, (list, tuple)) and len(sp) >= 2:
                st[0] += _nni(sp[0]); c_in = _nni(sp[1]); st[1] += c_in; st[2] += (_nni(sp[2]) if len(sp) >= 3 else 0); s_split = True
            elif rs.get("uncached_input_tokens") is not None or rs.get("cached_input_tokens") is not None:
                st[0] += _nni(rs.get("uncached_input_tokens")); c_in = _nni(rs.get("cached_input_tokens")); st[1] += c_in; st[2] += _nni(rs.get("output_tokens")); s_split = True
            st[4] = st[4] or s_split
            if rs.get("cache_savings_micros") is not None: st[3] += _nni(rs.get("cache_savings_micros")); st[5] = True
            elif s_split: st[3] += compute_cache_savings_micros(str(s.get("model_key") or rs.get("dominant_model_key") or "hydrogen"), date_iso, c_in, bg_dir=bg_dir) if c_in > 0 else 0; st[5] = True
    for pid, st in acc.items():
        if st[4]: splits_by_proj[pid] = (st[0], st[1], st[2])
        if st[5]: savings_by_proj[pid] = round(st[3] / MICRO_PER_USD, 2)
    return splits_by_proj, savings_by_proj


def _fleet_ctx_to_projects(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    p_meta, p_retail, p_steps, p_tokens, p_colors = (ctx.get(k) if isinstance(ctx.get(k), dict) else {} for k in ("proj_meta", "proj_retail_micros", "proj_steps", "proj_tokens", "color_slots"))
    return [{
        "project_id": pid, "project_name": str((pm := p_meta.get(pid) if isinstance(p_meta.get(pid), dict) else {}).get("project_name") or pid),
        "slug": str(pm.get("slug") or ""), "workspace_path": str(pm.get("workspace_path") or ""), "workspaces": list(pm.get("workspaces") or ()),
        "color_slot": int(p_colors.get(pid, pm.get("color_slot", 0)) or 0), "repo_provider": str(pm.get("repo_provider") or ""),
        "repo_label": str(pm.get("repo_label") or ""), "repo_url": str(pm.get("repo_url") or ""),
        "window_steps": _nni(p_steps.get(pid, pm.get("window_steps"))), "window_tokens": _nni(p_tokens.get(pid, pm.get("window_tokens"))),
        "window_cost_micros": _nni(p_retail.get(pid, pm.get("window_cost_micros"))),
    } for pid in dict.fromkeys([*p_meta.keys(), *p_retail.keys(), *p_steps.keys()])]


def _collect_proj_model_costs(top_list: list[dict[str, Any]], root_sess_stats: dict[str, Any] | None) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}; rss = root_sess_stats if isinstance(root_sess_stats, dict) else {}
    def _fold(pid: str, m_map: Any) -> None:
        if not pid or not isinstance(m_map, dict): return
        dst = out.setdefault(pid, {})
        for mk, v in m_map.items():
            if (amt := _nnf(v.get("cost_micros") or v.get("est_cost_usd") or v.get("tokens") or v.get("steps")) if isinstance(v, dict) else _nnf(v)) > 0.0:
                dst[str(mk)] = dst.get(str(mk), 0.0) + amt
    def _fold_sess(pid: str, s: dict[str, Any]) -> None:
        rs = rss.get(str(s.get("conversation_id") or "")) or {}
        if mm := (s.get("model_cost_micros") or s.get("model_splits") or rs.get("model_cost_micros") or rs.get("model_splits")): _fold(pid, mm)
        elif mk := str(s.get("model_key") or s.get("dominant_model_key") or rs.get("dominant_model_key") or "").strip():
            _fold(pid, {mk: _nnf(s.get("window_cost_micros") or s.get("window_cost_usd") or s.get("window_tokens") or s.get("window_steps"))})
    for pg in top_list or ():
        if not isinstance(pg, dict): continue
        if pg.get("project_id") == "__other_projects__" or pg.get("is_rollup"):
            for cp in pg.get("projects") or ():
                if isinstance(cp, dict) and (cpid := str(cp.get("project_id") or "")):
                    _fold(cpid, cp.get("model_cost_micros") or cp.get("model_splits"))
                    for s in cp.get("sessions") or ():
                        if isinstance(s, dict): _fold_sess(cpid, s)
            for s in pg.get("sessions") or ():
                if isinstance(s, dict) and (spid := str(s.get("project_id") or "")): _fold_sess(spid, s)
        elif pid := str(pg.get("project_id") or ""):
            _fold(pid, pg.get("model_cost_micros") or pg.get("model_splits"))
            for s in pg.get("sessions") or ():
                if isinstance(s, dict): _fold_sess(pid, s)
    return out


def _build_home_billing_payload(
    *, p_hier: dict[str, Any], billing_cmp: dict[str, Any], rate_card: list[dict[str, Any]],
    role_cost_rows: list[dict[str, Any]], direct_api_summary: dict[str, Any], ctx: dict[str, Any],
    is_scoped: bool, root_sess_stats: dict[str, Any] | None = None, end_d: date | None = None,
    bg_dir: Path | None = None, model_rows: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if is_scoped and isinstance(ctx.get("home_billing"), dict):
        return (hb := dict(ctx["home_billing"])), (ctx.get("fleet_alloc_index") or hb.get("fleet_alloc_index") or {})
    plan_usd = _nnf(billing_cmp.get("effective_plan_cost_usd") if billing_cmp.get("effective_plan_cost_usd") is not None else billing_cmp.get("active_plan_usd"))
    credits_usd = _nnf(billing_cmp.get("credits_purchased_usd"))
    tot_api_m = _nni(direct_api_summary.get("total_micros"))
    src_hier = ctx.get("project_hierarchy") if (is_scoped and isinstance(ctx.get("project_hierarchy"), dict)) else p_hier
    has_fleet_ctx = bool(ctx.get("top_projects") or ctx.get("proj_meta") or ctx.get("proj_retail_micros") or ctx.get("proj_steps"))
    if ctx.get("top_projects"):
        top_list = [*ctx["top_projects"], *([ctx["other_projects"]] if isinstance(ctx.get("other_projects"), dict) and ctx["other_projects"] not in ctx["top_projects"] else [])]
    elif ctx.get("proj_meta") or ctx.get("proj_retail_micros") or ctx.get("proj_steps"):
        top_list = _fleet_ctx_to_projects(ctx)
    else:
        top_list = [*list(src_hier.get("top_projects") or ()), *([src_hier["other_projects"]] if isinstance(src_hier.get("other_projects"), dict) and src_hier["other_projects"] not in (src_hier.get("top_projects") or ()) else []), *list(src_hier.get("idle_projects") or ())]
    candidates = _collect_hierarchy_projects(None, extra=top_list)
    eff_splits, eff_savings = ctx.get("tokens_split_by_proj"), ctx.get("cache_savings_by_proj")
    if (eff_splits is None or eff_savings is None) and root_sess_stats:
        d_splits, d_savings = _extract_proj_splits_and_savings({"top_projects": top_list} if ctx.get("top_projects") else src_hier, root_sess_stats, end_d or datetime.now(DISPLAY_TZ).date(), bg_dir)
        eff_splits, eff_savings = (d_splits if eff_splits is None else eff_splits), (d_savings if eff_savings is None else eff_savings)

    has_fleet_rc = (not is_scoped) or isinstance(ctx.get("model_rate_card"), list) or isinstance(ctx.get("model_usage_vs_target"), list)
    fleet_rc = ctx["model_rate_card"] if (is_scoped and isinstance(ctx.get("model_rate_card"), list)) else (
        reconcile_model_rate_card(enrich_model_rate_rows(ctx["model_usage_vs_target"], end_d=end_d or datetime.now(DISPLAY_TZ).date(), bg_dir=bg_dir), direct_api_summary, end_d=end_d, bg_dir=bg_dir)
        if (is_scoped and isinstance(ctx.get("model_usage_vs_target"), list)) else rate_card
    )
    tot_ide_m = sum(_nni(r.get("ide_retail_micros")) for r in fleet_rc) if (has_fleet_rc and fleet_rc) else None
    proj_cost_rows, fleet_alloc_index, recon = reconcile_project_cost_rows(
        candidates, direct_api_summary, plan_usd=_nnf(ctx.get("plan_usd", plan_usd)), credits_usd=_nnf(ctx.get("credits_usd", credits_usd)),
        total_ide_retail_micros=tot_ide_m, cache_savings_by_proj=eff_savings, tokens_split_by_proj=eff_splits,
    )
    proj_mcost = _collect_proj_model_costs(top_list, root_sess_stats)
    for r in proj_cost_rows:
        if r["project_id"] in proj_mcost: r["model_cost_micros"] = proj_mcost[r["project_id"]]
    compute_project_three_pool_splits(proj_cost_rows, (ctx.get("model_usage_vs_target") if is_scoped else None) or model_rows or [], by_proj_api_micros=None)
    for r in proj_cost_rows: r.pop("model_cost_micros", None)
    if isinstance(ctx.get("fleet_alloc_index"), dict): fleet_alloc_index = ctx["fleet_alloc_index"]

    api_metered_usd = round(sum(r["direct_api_usd"] for r in fleet_rc), 2) if (has_fleet_rc and fleet_rc and tot_api_m > 0) else round(_nnf(billing_cmp.get("api_metered_usd")) if billing_cmp.get("api_metered_usd") is not None else (tot_api_m / MICRO_PER_USD), 2)
    api_retail_usd = round(sum(r["ide_retail_usd"] for r in fleet_rc), 2) if (has_fleet_rc and fleet_rc) else (round(sum(r["api_retail_value_usd"] for r in proj_cost_rows), 2) if (is_scoped and has_fleet_ctx and proj_cost_rows) else round(_nnf(billing_cmp.get("est_api_retail_usd") or billing_cmp.get("api_retail_equivalent_usd") or billing_cmp.get("historical_usd")), 2))
    market_val_usd = round(sum(r["market_value_usd"] for r in fleet_rc), 2) if (has_fleet_rc and fleet_rc) else round(sum(r["market_value_usd"] for r in proj_cost_rows) + recon["unattributed_market_value_usd"], 2)
    actual_spend_usd = round(plan_usd + credits_usd + api_metered_usd, 2)
    est_api_only_usd = round(api_retail_usd + api_metered_usd, 2) if (is_scoped and not has_fleet_rc) else round(_nnf(billing_cmp.get("est_api_only_usd") or (api_retail_usd + api_metered_usd)), 2)
    net_savings_usd = round(est_api_only_usd - actual_spend_usd, 2)
    cache_savings_usd = round(sum(_nnf(r.get("cache_savings_usd")) for r in proj_cost_rows), 2) if (is_scoped and not has_fleet_rc) else round(sum(_nnf(m.get("cache_savings_usd")) for m in fleet_rc), 2)
    hb = {
        "summary": {
            "plan_usd": round(plan_usd, 2), "credits_usd": round(credits_usd, 2), "direct_api_usd": api_metered_usd,
            "actual_spend_usd": actual_spend_usd, "api_retail_value_usd": api_retail_usd, "market_value_usd": market_val_usd,
            "est_api_only_usd": est_api_only_usd, "net_savings_usd": net_savings_usd,
            "cache_savings_usd": cache_savings_usd,
            "unattributed_api_usd": recon["unattributed_api_usd"], "unattributed_market_value_usd": recon["unattributed_market_value_usd"],
            "active_projects_count": len(proj_cost_rows),
        },
        "market_value_usd": market_val_usd, "direct_api_usd": api_metered_usd,
        "unattributed_api_usd": recon["unattributed_api_usd"], "unattributed_market_value_usd": recon["unattributed_market_value_usd"],
        "project_cost_rows": proj_cost_rows, "model_rate_card": fleet_rc, "role_cost_rows": role_cost_rows, "fleet_alloc_index": fleet_alloc_index,
    }
    return hb, fleet_alloc_index


def attach_project_billing(
    out: dict[str, Any], *, start_d: date, end_d: date, now_ep: float,
    root_sess_stats: dict[str, Any] | None = None, model_tok_splits: dict[str, list[int]] | None = None,
    model_cache_savings: dict[str, int] | None = None, fleet_billing_ctx: dict[str, Any] | None = None, bg_dir: Path | None = None,
) -> dict[str, Any]:
    """Attach reconciled home_billing, model_rate_card, daily_cost_by_model, and project_billing."""
    p_hier = out.get("project_hierarchy") or {}
    ctx = fleet_billing_ctx or {}
    project_scope = out.get("project_scope") if isinstance(out.get("project_scope"), dict) else None
    fleet_hier = ctx.get("project_hierarchy") if (project_scope is not None and isinstance(ctx.get("project_hierarchy"), dict)) else p_hier
    api_summary = get_window_direct_api_summary(bg_dir, start_d, end_d, now_ep=now_ep, project_hierarchy=fleet_hier)
    api_entries = api_summary["entries"]
    model_rows = out.get("model_usage_vs_target") or []
    raw_rc = enrich_model_rate_rows(model_rows, end_d=end_d, model_tok_splits=model_tok_splits, model_cache_savings=model_cache_savings, bg_dir=bg_dir)
    rc_api = filter_direct_api_summary_for_project(api_summary, project_scope) if project_scope is not None else api_summary
    out["model_rate_card"] = (rate_card := reconcile_model_rate_card(raw_rc, rc_api, end_d=end_d, bg_dir=bg_dir))

    home_billing, fleet_alloc_index = _build_home_billing_payload(
        p_hier=p_hier, billing_cmp=out.get("billing_comparison") or {}, rate_card=rate_card,
        role_cost_rows=_build_role_cost_rows(out.get("subagent_list") or []), direct_api_summary=api_summary,
        ctx=ctx, is_scoped=project_scope is not None, root_sess_stats=root_sess_stats, end_d=end_d, bg_dir=bg_dir, model_rows=model_rows,
    )
    eff_ms = ctx.get("model_series") if project_scope is not None else out.get("model_series")
    eff_mr = ctx.get("model_usage_vs_target") if project_scope is not None else model_rows
    if not isinstance(home_billing.get("daily_cost_by_pool"), dict):
        home_billing["daily_cost_by_pool"] = ctx.get("daily_cost_by_pool") if isinstance(ctx.get("daily_cost_by_pool"), dict) else build_daily_cost_by_pool(
            eff_ms, eff_mr, bg_dir=bg_dir, start_d=start_d, end_d=end_d, now_ep=now_ep, period=out.get("period"), project_id="", direct_api_entries=api_entries,
        )
    if not isinstance(home_billing.get("daily_cost_by_project"), dict):
        if not (dcp := ctx.get("daily_cost_by_project")):
            matchers = _build_project_matchers(_collect_hierarchy_projects(fleet_hier))
            direct_api_by_proj: dict[str, dict[str, float]] = {}
            for e in api_entries:
                if not isinstance(e, dict): continue
                if (micros := _nni(e.get("micros"))) <= 0 or (ep := float(e.get("ts") or 0.0)) <= 0.0: continue
                if pid := _match_entry_project(e, matchers):
                    sl_k = datetime.fromtimestamp(ep, tz=DISPLAY_TZ).strftime("%Y-%m-%dT%H")
                    proj_bins = direct_api_by_proj.setdefault(pid, {})
                    proj_bins[sl_k] = proj_bins.get(sl_k, 0.0) + (micros / MICRO_PER_USD)
            dcp = build_daily_cost_by_project(
                fleet_hier, home_billing.get("project_cost_rows"), daily_cost_by_pool=home_billing.get("daily_cost_by_pool"),
                model_series=eff_ms, model_usage_rows=eff_mr, start_d=start_d, end_d=end_d, now_ep=now_ep,
                period=out.get("period"), top_n=10, direct_api_by_project=direct_api_by_proj,
            )
        home_billing["daily_cost_by_project"] = dcp
    if not isinstance(home_billing.get("daily_cost_by_model"), dict):
        home_billing["daily_cost_by_model"] = ctx.get("daily_cost_by_model") if isinstance(ctx.get("daily_cost_by_model"), dict) else build_daily_cost_by_model(
            eff_ms, home_billing.get("model_rate_card") or eff_mr, direct_api_summary=api_summary,
            bg_dir=bg_dir, start_d=start_d, end_d=end_d, now_ep=now_ep, period=out.get("period"),
        )
    out["home_billing"] = home_billing

    if project_scope is not None:
        target_pid = str(project_scope.get("project_id") or "")
        fleet_alloc = fleet_alloc_index.get(target_pid) or fleet_alloc_index.get(_norm_pk(target_pid))
        pb = build_scoped_project_billing(
            project_meta=project_scope, period=out.get("period") or {}, root_sess_stats=root_sess_stats or {},
            project_sessions=_collect_scoped_sessions(project_scope, p_hier, target_pid), model_rows=model_rows,
            fleet_alloc=fleet_alloc, direct_api_by_conv=api_summary["by_conv"], bg_dir=bg_dir, end_d=end_d, direct_api_summary=api_summary,
        )
        compute_project_three_pool_splits([pb], model_rows)
        aliases = tuple(str(a) for a in (target_pid, project_scope.get("slug"), project_scope.get("project_name"), _project_slug(project_scope), project_scope.get("workspace_path"), *(project_scope.get("workspaces") or ())) if a)
        pb["daily_cost_by_pool"] = build_daily_cost_by_pool(
            out.get("model_series"), model_rows, bg_dir=bg_dir, start_d=start_d, end_d=end_d,
            now_ep=now_ep, period=out.get("period"), project_id=target_pid, direct_api_entries=api_entries, project_aliases=aliases,
        )
        pb["daily_cost_by_model"] = build_daily_cost_by_model(
            out.get("model_series"), pb.get("model_rate_card") or model_rows, direct_api_summary=api_summary,
            bg_dir=bg_dir, start_d=start_d, end_d=end_d, now_ep=now_ep, period=out.get("period"), project_id=target_pid, project_aliases=aliases,
        )
        out["project_billing"] = pb
    return out
