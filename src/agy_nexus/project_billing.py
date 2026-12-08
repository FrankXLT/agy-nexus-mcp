#!/usr/bin/env python3
"""agy_nexus.project_billing — Per-Project Cost Attribution, Cache Savings & Rate Cards."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import re
from typing import Any

from agy_nexus import gemini_budget
from agy_nexus.model_pricing import resolve_rate_epoch, split_estimated_tokens
from agy_nexus.pool_cost_series import build_daily_cost_by_pool, build_daily_cost_by_project, compute_project_three_pool_splits
from agy_nexus.telemetry_scanner import DISPLAY_TZ

MICRO_PER_USD = 1_000_000.0


def _non_neg_int(val: Any) -> int:
    try: return 0 if (isinstance(val, bool) or val is None) else max(0, int(val))
    except (TypeError, ValueError, OverflowError): return 0


def _non_neg_float(val: Any) -> float:
    try: return max(0.0, num) if (num := (0.0 if (isinstance(val, bool) or val is None) else float(val))) == num else 0.0
    except (TypeError, ValueError, OverflowError): return 0.0


def _normalize_proj_key(raw: Any) -> str:
    return s[3:].strip() if (s := str(raw or "").strip().lower()).startswith("ws:") else s


def _slugify(raw: Any) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", str(raw or "").strip()).strip("-")[:64]


def _project_slug(proj: dict[str, Any]) -> str:
    if raw := str(proj.get("slug") or "").strip(): return _slugify(raw)
    ws_list = [str(w) for w in (proj.get("workspaces") or ()) if w] or ([str(proj["workspace_path"])] if proj.get("workspace_path") else [])
    if ws_list:
        w0 = ws_list[0].rstrip("/")
        if raw_s := (Path(w0).parent.name if "/worktrees/" in w0 else Path(w0).name): return _slugify(raw_s)
    return _slugify(str(proj.get("project_id") or proj.get("project_name") or "").lower())


def _cache_hit_pct(uncached_in: int, cached_in: int) -> float:
    return round((cached_in / denom) * 100.0, 1) if (denom := uncached_in + cached_in) > 0 else 0.0


def compute_cache_savings_micros(model_key: str, date_iso: str, cached_input_tokens: int, *, bg_dir: Path | None = None) -> int:
    """Compute micro-USD saved by prompt caching vs uncached input pricing for a model/date."""
    if (cached := max(0, int(cached_input_tokens or 0))) <= 0: return 0
    ep = resolve_rate_epoch(model_key, date_iso, forecast=False, bg_dir=bg_dir)
    return round(cached * max(0, int(ep.get("input_micros") or 0) - int(ep.get("cache_read_micros") or 0)) / 1_000_000)


def sum_project_direct_api_micros(
    *, bg_dir: Path | None = None, start_d: date, end_d: date, now_ep: float,
) -> tuple[dict[str, int], dict[str, int], int]:
    """Sum settled gemini_budget ledger entries in [start_d, end_d] (local TZ) by project and conversation."""
    by_project: dict[str, int] = {}
    by_conv: dict[str, int] = {}
    total_metered_micros = 0
    try: doc = gemini_budget.get_ledger_entries_and_limits(bg_dir=bg_dir, now_ts=now_ep)
    except Exception: return by_project, by_conv, 0
    entries = doc.get("entries") if isinstance(doc, dict) else None
    if not isinstance(entries, list): return by_project, by_conv, 0
    s_ep = datetime(start_d.year, start_d.month, start_d.day, 0, 0, 0, tzinfo=DISPLAY_TZ).timestamp()
    e_ep = datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59, 999999, tzinfo=DISPLAY_TZ).timestamp()
    for entry in entries:
        if not isinstance(entry, dict) or (ep := gemini_budget._entry_ts(entry)) <= 0.0 or not (s_ep <= ep <= e_ep): continue
        micros = _non_neg_int(entry.get("micros"))
        total_metered_micros += micros
        raw_proj = str(entry.get("project_id") or entry.get("pid") or "").strip()
        raw_ws = str(entry.get("workspace_slug") or entry.get("slug") or entry.get("ws_slug") or "").strip() or (Path(str(entry["workspace"]).rstrip("/")).name if entry.get("workspace") else "")
        if p_key := _normalize_proj_key(raw_proj or raw_ws): by_project[p_key] = by_project.get(p_key, 0) + micros
        if cid := str(entry.get("conversation_id") or "").strip(): by_conv[cid] = by_conv.get(cid, 0) + micros
    return by_project, by_conv, total_metered_micros


def _enrich_single_model_row(
    row: dict[str, Any], *, date_iso: str, model_tok_splits: dict[str, list[int]] | None,
    model_cache_savings: dict[str, int] | None, bg_dir: Path | None,
) -> dict[str, Any]:
    mk = str(row.get("model_key") or "hydrogen")
    ep = resolve_rate_epoch(mk, date_iso, forecast=False, bg_dir=bg_dir)
    in_rate, ca_rate, out_rate = (round(_non_neg_int(ep.get(k)) / MICRO_PER_USD, 4) for k in ("input_micros", "cache_read_micros", "output_micros"))
    est_tokens = _non_neg_int(row.get("est_tokens") if row.get("est_tokens") is not None else row.get("tokens"))
    sp = (model_tok_splits or {}).get(mk)
    if isinstance(sp, (list, tuple)) and len(sp) >= 3:
        u_in, c_in, out_t = _non_neg_int(sp[0]), _non_neg_int(sp[1]), _non_neg_int(sp[2])
    elif row.get("uncached_input_tokens") is not None or row.get("cached_input_tokens") is not None:
        u_in, c_in, out_t = _non_neg_int(row.get("uncached_input_tokens")), _non_neg_int(row.get("cached_input_tokens")), _non_neg_int(row.get("output_tokens"))
    else:
        u_in, c_in, out_t = split_estimated_tokens(est_tokens)
    sav_micros = _non_neg_int(model_cache_savings[mk]) if (model_cache_savings is not None and mk in model_cache_savings) else compute_cache_savings_micros(mk, date_iso, c_in, bg_dir=bg_dir)
    est_cost = _non_neg_float(row.get("est_cost_usd")) if row.get("est_cost_usd") is not None else (_non_neg_int(row.get("cost_usd_micros")) / MICRO_PER_USD)
    enriched = {
        "input_usd_per_1m": in_rate, "cached_usd_per_1m": ca_rate, "output_usd_per_1m": out_rate,
        "effective_from": str(ep.get("effective_from") or ""), "is_override": bool(ep.get("is_override") or ep.get("note") == "Configured override"),
        "uncached_input_tokens": u_in, "cached_input_tokens": c_in, "output_tokens": out_t,
        "cache_hit_pct": _cache_hit_pct(u_in, c_in), "cache_savings_usd": round(sav_micros / MICRO_PER_USD, 2), "api_retail_usd": round(est_cost, 2),
    }
    row.update(enriched)
    return {
        "model_key": mk, "label": str(row.get("label") or mk), "short_label": str(row.get("short_label") or mk),
        "pool": str(row.get("pool") or ""), "pool_key": str(row.get("pool_key") or "google"),
        "vendor_family": str(row.get("vendor_family") or ""), "quota_group": str(row.get("quota_group") or ""),
        "rate_label": str(row.get("rate_label") or f"${in_rate:.2f}/${out_rate:.2f}"),
        "actual_calls": _non_neg_int(row.get("actual_calls")), "est_tokens": est_tokens, "tokens": est_tokens,
        "est_cost_usd": enriched["api_retail_usd"], "cost_share_pct": round(_non_neg_float(row.get("cost_share_pct")), 1),
        "token_share_pct": round(_non_neg_float(row.get("token_share_pct")), 1), "deprecated": bool(row.get("deprecated")),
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


def _flatten_active_projects(top_projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen_pids, flat = set(), []
    for item in top_projects or []:
        if not isinstance(item, dict): continue
        is_other = item.get("project_id") == "__other_projects__" or bool(item.get("is_rollup"))
        children = item.get("projects") if is_other and isinstance(item.get("projects"), list) and item.get("projects") else [item]
        for proj in children:
            if isinstance(proj, dict) and (pid := str(proj.get("project_id") or "")) and pid not in seen_pids:
                seen_pids.add(pid); flat.append(proj)
    return flat


def _match_project_api_micros(projects: list[dict[str, Any]], direct_api_by_proj: dict[str, int]) -> dict[str, int]:
    matched: dict[str, int] = {}
    if not direct_api_by_proj: return matched
    consumed, norm_keys = set(), {str(k): _normalize_proj_key(k) for k in direct_api_by_proj}
    def _claim(pid: str, cands: tuple[str, ...]) -> None:
        cand_set = {c for c in cands if c}
        for raw_k, val in direct_api_by_proj.items():
            if (rk := str(raw_k)) not in consumed and (rk in cand_set or norm_keys[rk] in cand_set):
                matched[pid] = matched.get(pid, 0) + _non_neg_int(val); consumed.add(rk)
    for proj in projects:
        pid = str(proj.get("project_id") or "")
        _claim(pid, (pid, pid.lower(), _normalize_proj_key(pid)))
    for proj in projects:
        pid, slug = str(proj.get("project_id") or ""), _project_slug(proj)
        _claim(pid, (slug, slug.lower(), _slugify(proj.get("project_name")).lower()))
    return matched


def _reconcile_pool_rounding(rows: list[dict[str, Any]], field: str, target_total: float) -> None:
    if not rows or target_total <= 0.0 or sum(r["pool_share_pct"] for r in rows) <= 0.0: return
    if abs(diff := round(round(target_total, 2) - sum(r[field] for r in rows), 2)) >= 0.005:
        idx = max(range(len(rows)), key=lambda i: (rows[i]["pool_share_pct"], rows[i]["api_retail_value_usd"], rows[i]["steps"]))
        rows[idx][field] = round(max(0.0, rows[idx][field] + diff), 2)


def build_home_project_cost_rows(
    top_projects: list[dict[str, Any]], *, plan_usd: float, credits_usd: float,
    direct_api_by_proj: dict[str, int], cache_savings_by_proj: dict[str, float] | None = None,
    tokens_split_by_proj: dict[str, tuple[int, int]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build Client & Project Cost Breakdown rows and a matching fleet allocation index."""
    candidates = _flatten_active_projects(top_projects)
    api_matched = _match_project_api_micros(candidates, direct_api_by_proj)
    active: list[tuple[dict[str, Any], int, int, float, int]] = []
    for proj in candidates:
        pid, steps, tokens = str(proj.get("project_id") or ""), _non_neg_int(proj.get("window_steps")), _non_neg_int(proj.get("window_tokens"))
        retail = _non_neg_int(proj.get("window_cost_micros")) / MICRO_PER_USD if proj.get("window_cost_micros") is not None else _non_neg_float(proj.get("window_cost_usd"))
        api_m = api_matched.get(pid, 0)
        if steps > 0 or tokens > 0 or retail > 0.0 or api_m > 0: active.append((proj, steps, tokens, retail, api_m))

    total_retail, total_steps = sum(x[3] for x in active), sum(x[1] for x in active)
    eff_plan, eff_credits = _non_neg_float(plan_usd), _non_neg_float(credits_usd)
    split_map, sav_map, rows = tokens_split_by_proj or {}, cache_savings_by_proj or {}, []
    for proj, steps, tokens, retail, api_m in active:
        pid, slug = str(proj.get("project_id") or ""), _project_slug(proj)
        share = (retail / total_retail) if total_retail > 0.0 else ((steps / total_steps) if total_steps > 0 else 0.0)
        sp = split_map.get(pid) or split_map.get(_normalize_proj_key(pid)) or split_map.get(slug)
        u_in, c_in = (_non_neg_int(sp[0]), _non_neg_int(sp[1])) if isinstance(sp, (list, tuple)) and len(sp) >= 2 else split_estimated_tokens(tokens)[:2]
        sav_val = sav_map.get(pid) if pid in sav_map else sav_map.get(_normalize_proj_key(pid), sav_map.get(slug, proj.get("cache_savings_usd")))
        rows.append({
            "project_id": pid, "project_name": str(proj.get("project_name") or pid), "slug": slug,
            "color_slot": int(proj.get("color_slot") or 0), "repo_provider": str(proj.get("repo_provider") or ""),
            "repo_label": str(proj.get("repo_label") or ""), "repo_url": str(proj.get("repo_url") or ""),
            "steps": steps, "tokens": tokens, "cached_tokens": c_in, "cache_hit_pct": _cache_hit_pct(u_in, c_in),
            "pool_share_pct": round(share * 100.0, 1), "pct_of_total_cost": 0.0, "direct_api_usd": round(api_m / MICRO_PER_USD, 2),
            "allocated_plan_usd": round(eff_plan * share, 2), "allocated_credits_usd": round(eff_credits * share, 2),
            "allocated_plan_share_usd": 0.0, "true_allocated_cost_usd": 0.0,
            "api_retail_value_usd": round(retail, 2), "cache_savings_usd": round(_non_neg_float(sav_val), 2),
        })

    _reconcile_pool_rounding(rows, "allocated_plan_usd", eff_plan)
    _reconcile_pool_rounding(rows, "allocated_credits_usd", eff_credits)
    for row in rows:
        row["allocated_plan_share_usd"] = round(row["allocated_plan_usd"] + row["allocated_credits_usd"], 2)
        row["true_allocated_cost_usd"] = round(row["allocated_plan_share_usd"] + row["direct_api_usd"], 2)
    total_true = sum(r["true_allocated_cost_usd"] for r in rows)
    for row in rows: row["pct_of_total_cost"] = round((row["true_allocated_cost_usd"] / total_true) * 100.0, 1) if total_true > 0.0 else 0.0
    rows.sort(key=lambda r: (-r["true_allocated_cost_usd"], -r["api_retail_value_usd"], -r["steps"], r["project_id"]))

    alloc_keys = ("allocated_plan_usd", "allocated_credits_usd", "allocated_plan_share_usd", "direct_api_usd", "true_allocated_cost_usd", "pool_share_pct", "pct_of_total_cost", "api_retail_value_usd", "cache_savings_usd")
    return rows, {r["project_id"]: {k: r[k] for k in alloc_keys} for r in rows}


def _build_session_ledger_row(
    sess: dict[str, Any], rs: dict[str, Any], *, direct_micros: int, date_iso: str, bg_dir: Path | None,
) -> dict[str, Any] | None:
    if not (cid := str(sess.get("conversation_id") or "")): return None
    w_steps = _non_neg_int(sess.get("window_steps") if sess.get("window_steps") is not None else rs.get("win_steps"))
    w_tokens = _non_neg_int(sess.get("window_tokens") if sess.get("window_tokens") is not None else rs.get("win_tokens"))
    direct_usd = round(_non_neg_int(direct_micros) / MICRO_PER_USD, 2)
    if w_steps <= 0 and w_tokens <= 0 and direct_usd <= 0.0: return None

    cost_m = _non_neg_int(sess.get("window_cost_micros") if sess.get("window_cost_micros") is not None else rs.get("win_cost_micros"))
    retail_usd = round(cost_m / MICRO_PER_USD, 2) if cost_m > 0 else round(_non_neg_float(sess.get("window_cost_usd")), 2)
    src = sess if (sess.get("uncached_input_tokens") is not None or sess.get("cached_input_tokens") is not None) else rs
    sp = sess.get("tok_split") or rs.get("tok_split")
    if src.get("uncached_input_tokens") is not None or src.get("cached_input_tokens") is not None:
        u_in, c_in, out_t = _non_neg_int(src.get("uncached_input_tokens")), _non_neg_int(src.get("cached_input_tokens")), _non_neg_int(src.get("output_tokens"))
    elif isinstance(sp, (list, tuple)) and len(sp) >= 3:
        u_in, c_in, out_t = _non_neg_int(sp[0]), _non_neg_int(sp[1]), _non_neg_int(sp[2])
    else: u_in, c_in, out_t = split_estimated_tokens(w_tokens)

    if sess.get("cache_savings_usd") is not None: sav_usd = round(_non_neg_float(sess.get("cache_savings_usd")), 2)
    elif rs.get("cache_savings_micros") is not None: sav_usd = round(_non_neg_int(rs.get("cache_savings_micros")) / MICRO_PER_USD, 2)
    else:
        mk = str(sess.get("model_key") or rs.get("dominant_model_key") or "hydrogen")
        sav_usd = round(compute_cache_savings_micros(mk, date_iso, c_in, bg_dir=bg_dir) / MICRO_PER_USD, 2)
    ws_path = str(sess.get("workspace_path") or "")
    return {
        "conversation_id": cid, "short_id": str(sess.get("short_id") or cid[:8]), "title": str(sess.get("title") or cid[:8]),
        "wave_label": str(sess.get("wave_label") or sess.get("mode") or ("WORKTREE" if "/worktrees/" in ws_path else "MAIN TREE")),
        "updated_at": str(sess.get("last_updated") or sess.get("updated_at") or ""), "last_updated_ts": _non_neg_float(sess.get("last_updated_ts")),
        "steps": w_steps, "tokens": w_tokens, "uncached_input_tokens": u_in, "cached_input_tokens": c_in, "output_tokens": out_t,
        "cache_hit_pct": _cache_hit_pct(u_in, c_in), "direct_api_usd": direct_usd,
        "api_retail_value_usd": retail_usd, "cache_savings_usd": sav_usd,
        "status": str(sess.get("status") or "IDLE"), "is_running": bool(sess.get("is_running")),
    }


def build_scoped_project_billing(
    *, project_meta: dict[str, Any], period: dict[str, Any], root_sess_stats: dict[str, dict[str, Any]],
    project_sessions: list[dict[str, Any]], model_rows: list[dict[str, Any]],
    fleet_alloc: dict[str, Any] | None, direct_api_by_conv: dict[str, int],
    bg_dir: Path | None = None, end_d: date | None = None,
) -> dict[str, Any]:
    """Build scoped project billing KPIs, per-session cost ledger, and model rate card."""
    if (eff_end_d := end_d) is None:
        raw_end = str((period or {}).get("end_date") or "")[:10]
        try: eff_end_d = date.fromisoformat(raw_end) if raw_end else datetime.now(DISPLAY_TZ).date()
        except ValueError: eff_end_d = datetime.now(DISPLAY_TZ).date()
    rate_card = build_model_rate_card(model_rows, end_d=eff_end_d, bg_dir=bg_dir)
    ledger, seen_cids, date_iso = [], set(), eff_end_d.isoformat()
    for sess in project_sessions or []:
        if isinstance(sess, dict) and (cid := str(sess.get("conversation_id") or "")) and cid not in seen_cids:
            seen_cids.add(cid)
            if row := _build_session_ledger_row(sess, (root_sess_stats or {}).get(cid) or {}, direct_micros=(direct_api_by_conv or {}).get(cid, 0), date_iso=date_iso, bg_dir=bg_dir): ledger.append(row)
    ledger.sort(key=lambda r: (-r["last_updated_ts"], -r["steps"], r["conversation_id"]))
    alloc, sess_count = fleet_alloc or {}, len(ledger)
    steps = sum(r["steps"] for r in ledger) or _non_neg_int(project_meta.get("window_steps")) or sum(m["actual_calls"] for m in rate_card)
    retail_usd = round(sum(_non_neg_float(m.get("est_cost_usd") if m.get("est_cost_usd") is not None else m.get("api_retail_usd")) for m in (model_rows or [])) or sum(r["api_retail_value_usd"] for r in ledger) or _non_neg_float(alloc.get("api_retail_value_usd")), 2)
    alloc_plan, alloc_credits = round(_non_neg_float(alloc.get("allocated_plan_usd")), 2), round(_non_neg_float(alloc.get("allocated_credits_usd")), 2)
    direct_api = round(_non_neg_float(alloc["direct_api_usd"]) if "direct_api_usd" in alloc else sum(r["direct_api_usd"] for r in ledger), 2)
    true_cost = round(alloc_plan + alloc_credits + direct_api, 2)
    cache_sav = round(sum(m["cache_savings_usd"] for m in rate_card) if rate_card else sum(r["cache_savings_usd"] for r in ledger), 2)
    u_sum = sum(m["uncached_input_tokens"] for m in rate_card) if rate_card else sum(r["uncached_input_tokens"] for r in ledger)
    c_sum = sum(m["cached_input_tokens"] for m in rate_card) if rate_card else sum(r["cached_input_tokens"] for r in ledger)
    return {
        "project_id": str(project_meta.get("project_id") or ""), "project_name": str(project_meta.get("project_name") or ""),
        "slug": _project_slug(project_meta), "pool_share_pct": round(_non_neg_float(alloc.get("pool_share_pct")), 1),
        "api_retail_value_usd": retail_usd, "allocated_plan_usd": alloc_plan, "allocated_credits_usd": alloc_credits,
        "allocated_plan_share_usd": round(alloc_plan + alloc_credits, 2), "direct_api_usd": direct_api,
        "true_allocated_cost_usd": true_cost, "cache_savings_usd": cache_sav, "cache_hit_pct": _cache_hit_pct(u_sum, c_sum),
        "session_count": sess_count, "steps": steps,
        "cost_per_session_usd": round(true_cost / sess_count, 2) if sess_count > 0 else 0.0,
        "cost_per_1k_steps_usd": round((true_cost / steps) * 1000.0, 2) if steps > 0 else 0.0,
        "retail_per_session_usd": round(retail_usd / sess_count, 2) if sess_count > 0 else 0.0,
        "retail_per_1k_steps_usd": round((retail_usd / steps) * 1000.0, 2) if steps > 0 else 0.0,
        "session_cost_ledger": ledger, "model_rate_card": rate_card,
    }


def _build_role_cost_rows(subagent_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    tot_cost = sum(_non_neg_float(r.get("est_cost_usd")) if r.get("est_cost_usd") is not None else (_non_neg_int(r.get("cost_usd_micros")) / MICRO_PER_USD) for r in (subagent_list or []) if isinstance(r, dict))
    for r in subagent_list or []:
        if not isinstance(r, dict): continue
        cost_m = _non_neg_int(r.get("cost_usd_micros"))
        retail = round(_non_neg_float(r.get("est_cost_usd")) if r.get("est_cost_usd") is not None else (cost_m / MICRO_PER_USD), 2)
        rows.append({
            "role": str(r.get("role") or ""), "role_mode": str(r.get("role_mode") or "RW"),
            "runs": _non_neg_int(r.get("runs")), "steps": _non_neg_int(r.get("steps")), "tokens": _non_neg_int(r.get("tokens")),
            "cost_usd_micros": cost_m, "api_retail_usd": retail, "share_pct": round(_non_neg_float(r.get("share_pct")), 1),
            "cost_share_pct": round((retail / tot_cost) * 100.0, 1) if tot_cost > 0.0 else 0.0,
            "avg_cost_usd_per_run": round(_non_neg_float(r.get("avg_cost_usd_per_run")), 4),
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


def _extract_proj_splits_and_savings(p_hier: dict[str, Any], root_sess_stats: dict[str, Any] | None, end_d: date, bg_dir: Path | None) -> tuple[dict[str, tuple[int, int]], dict[str, float]]:
    """Derive per-project (uncached_in, cached_in) token splits and cache savings USD from window sessions."""
    splits_by_proj: dict[str, tuple[int, int]] = {}; savings_by_proj: dict[str, float] = {}
    if not isinstance(p_hier, dict) or not isinstance(root_sess_stats, dict) or not root_sess_stats: return splits_by_proj, savings_by_proj
    buckets: list[tuple[str, Any]] = []
    for pg in [*(p_hier.get("top_projects") or ()), *([p_hier["other_projects"]] if isinstance(p_hier.get("other_projects"), dict) else [])]:
        if not isinstance(pg, dict): continue
        if pg.get("project_id") == "__other_projects__" or pg.get("is_rollup"):
            buckets.extend((str(op.get("project_id") or ""), op.get("sessions") or ()) for op in (pg.get("projects") or ()) if isinstance(op, dict))
            buckets.extend((str(s.get("project_id") or ""), (s,)) for s in (pg.get("sessions") or ()) if isinstance(s, dict))
        else: buckets.append((str(pg.get("project_id") or ""), pg.get("sessions") or ()))
    acc, date_iso = {}, end_d.isoformat()
    for pid, sess_iter in buckets:
        if not pid: continue
        st = acc.setdefault(pid, [0, 0, 0, False, False, set()])
        for s in sess_iter:
            if not isinstance(s, dict) or not (cid := str(s.get("conversation_id") or "")) or cid in st[5]: continue
            st[5].add(cid)
            if not isinstance(rs := root_sess_stats.get(cid), dict) or not rs: continue
            sp, s_split, c_in = rs.get("tok_split"), False, 0
            if isinstance(sp, (list, tuple)) and len(sp) >= 2: st[0] += _non_neg_int(sp[0]); c_in = _non_neg_int(sp[1]); st[1] += c_in; s_split = True
            elif rs.get("uncached_input_tokens") is not None or rs.get("cached_input_tokens") is not None: st[0] += _non_neg_int(rs.get("uncached_input_tokens")); c_in = _non_neg_int(rs.get("cached_input_tokens")); st[1] += c_in; s_split = True
            st[3] = st[3] or s_split
            if rs.get("cache_savings_micros") is not None: st[2] += _non_neg_int(rs.get("cache_savings_micros")); st[4] = True
            elif s_split: st[2] += compute_cache_savings_micros(str(s.get("model_key") or rs.get("dominant_model_key") or "hydrogen"), date_iso, c_in, bg_dir=bg_dir) if c_in > 0 else 0; st[4] = True
    for pid, st in acc.items():
        if st[3]: splits_by_proj[pid] = (st[0], st[1])
        if st[4]: savings_by_proj[pid] = round(st[2] / MICRO_PER_USD, 2)
    return splits_by_proj, savings_by_proj


def _fleet_ctx_to_projects(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    p_meta, p_retail, p_steps, p_tokens, p_colors = (ctx.get(k) if isinstance(ctx.get(k), dict) else {} for k in ("proj_meta", "proj_retail_micros", "proj_steps", "proj_tokens", "color_slots"))
    return [{
        "project_id": pid, "project_name": str((pm := p_meta.get(pid) if isinstance(p_meta.get(pid), dict) else {}).get("project_name") or pid),
        "slug": str(pm.get("slug") or ""), "workspace_path": str(pm.get("workspace_path") or ""), "workspaces": list(pm.get("workspaces") or ()),
        "color_slot": int(p_colors.get(pid, pm.get("color_slot", 0)) or 0), "repo_provider": str(pm.get("repo_provider") or ""),
        "repo_label": str(pm.get("repo_label") or ""), "repo_url": str(pm.get("repo_url") or ""),
        "window_steps": _non_neg_int(p_steps.get(pid, pm.get("window_steps"))), "window_tokens": _non_neg_int(p_tokens.get(pid, pm.get("window_tokens"))),
        "window_cost_micros": _non_neg_int(p_retail.get(pid, pm.get("window_cost_micros"))),
    } for pid in dict.fromkeys([*p_meta.keys(), *p_retail.keys(), *p_steps.keys()])]


def _collect_proj_model_costs(top_list: list[dict[str, Any]], root_sess_stats: dict[str, Any] | None) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    rss = root_sess_stats if isinstance(root_sess_stats, dict) else {}
    def _fold(pid: str, m_map: Any) -> None:
        if not pid or not isinstance(m_map, dict): return
        dst = out.setdefault(pid, {})
        for mk, v in m_map.items():
            if (amt := _non_neg_float(v.get("cost_micros") or v.get("est_cost_usd") or v.get("tokens") or v.get("steps")) if isinstance(v, dict) else _non_neg_float(v)) > 0.0:
                dst[str(mk)] = dst.get(str(mk), 0.0) + amt
    def _fold_sess(pid: str, s: dict[str, Any]) -> None:
        rs = rss.get(str(s.get("conversation_id") or "")) or {}
        if mm := (s.get("model_cost_micros") or s.get("model_splits") or rs.get("model_cost_micros") or rs.get("model_splits")): _fold(pid, mm)
        elif mk := str(s.get("model_key") or s.get("dominant_model_key") or rs.get("dominant_model_key") or "").strip():
            _fold(pid, {mk: _non_neg_float(s.get("window_cost_micros") or s.get("window_cost_usd") or s.get("window_tokens") or s.get("window_steps"))})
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
    role_cost_rows: list[dict[str, Any]], by_proj_micros: dict[str, int], total_metered_micros: int,
    ctx: dict[str, Any], is_scoped: bool, root_sess_stats: dict[str, Any] | None = None,
    end_d: date | None = None, bg_dir: Path | None = None, model_rows: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if is_scoped and isinstance(ctx.get("home_billing"), dict):
        return (hb := dict(ctx["home_billing"])), (ctx.get("fleet_alloc_index") or hb.get("fleet_alloc_index") or {})
    plan_usd = _non_neg_float(billing_cmp.get("effective_plan_cost_usd") if billing_cmp.get("effective_plan_cost_usd") is not None else billing_cmp.get("active_plan_usd"))
    credits_usd = _non_neg_float(billing_cmp.get("credits_purchased_usd"))
    api_metered_usd = round(_non_neg_float(billing_cmp.get("api_metered_usd")) if billing_cmp.get("api_metered_usd") is not None else (total_metered_micros / MICRO_PER_USD), 2)
    api_retail_usd = round(_non_neg_float(billing_cmp.get("est_api_retail_usd") or billing_cmp.get("api_retail_equivalent_usd") or billing_cmp.get("historical_usd")), 2)
    src_hier = ctx.get("project_hierarchy") if (is_scoped and isinstance(ctx.get("project_hierarchy"), dict)) else p_hier
    has_fleet_ctx = bool(ctx.get("top_projects") or ctx.get("proj_meta") or ctx.get("proj_retail_micros") or ctx.get("proj_steps"))
    if ctx.get("top_projects"):
        top_list = [*ctx["top_projects"], *([ctx["other_projects"]] if isinstance(ctx.get("other_projects"), dict) and ctx["other_projects"] not in ctx["top_projects"] else [])]
    elif ctx.get("proj_meta") or ctx.get("proj_retail_micros") or ctx.get("proj_steps"):
        top_list = _fleet_ctx_to_projects(ctx)
    else:
        top_list = [*list(src_hier.get("top_projects") or ()), *([src_hier["other_projects"]] if isinstance(src_hier.get("other_projects"), dict) and src_hier["other_projects"] not in (src_hier.get("top_projects") or ()) else [])]
    eff_splits, eff_savings = ctx.get("tokens_split_by_proj"), ctx.get("cache_savings_by_proj")
    if (eff_splits is None or eff_savings is None) and root_sess_stats:
        d_splits, d_savings = _extract_proj_splits_and_savings({"top_projects": top_list} if ctx.get("top_projects") else src_hier, root_sess_stats, end_d or datetime.now(DISPLAY_TZ).date(), bg_dir)
        eff_splits, eff_savings = (d_splits if eff_splits is None else eff_splits), (d_savings if eff_savings is None else eff_savings)
    proj_cost_rows, fleet_alloc_index = build_home_project_cost_rows(
        top_list, plan_usd=_non_neg_float(ctx.get("plan_usd", plan_usd)), credits_usd=_non_neg_float(ctx.get("credits_usd", credits_usd)),
        direct_api_by_proj=by_proj_micros, cache_savings_by_proj=eff_savings, tokens_split_by_proj=eff_splits,
    )
    proj_mcost = _collect_proj_model_costs(top_list, root_sess_stats)
    for r in proj_cost_rows:
        if r["project_id"] in proj_mcost: r["model_cost_micros"] = proj_mcost[r["project_id"]]
    compute_project_three_pool_splits(proj_cost_rows, model_rows or [], by_proj_api_micros=by_proj_micros)
    for r in proj_cost_rows: r.pop("model_cost_micros", None)
    if isinstance(ctx.get("fleet_alloc_index"), dict): fleet_alloc_index = ctx["fleet_alloc_index"]
    if is_scoped and has_fleet_ctx and proj_cost_rows: api_retail_usd = round(sum(r["api_retail_value_usd"] for r in proj_cost_rows), 2)
    actual_spend_usd = round(plan_usd + credits_usd + api_metered_usd, 2)
    est_api_only_usd = round(_non_neg_float(billing_cmp.get("est_api_only_usd") or (api_retail_usd + api_metered_usd)), 2)
    net_savings_usd = round(est_api_only_usd - actual_spend_usd, 2)
    unattributed_usd = round(max(0.0, round(total_metered_micros / MICRO_PER_USD, 2) - round(sum(r["direct_api_usd"] for r in proj_cost_rows), 2)), 2)
    hb = {
        "summary": {
            "plan_usd": round(plan_usd, 2), "credits_usd": round(credits_usd, 2), "direct_api_usd": api_metered_usd,
            "actual_spend_usd": actual_spend_usd, "api_retail_value_usd": api_retail_usd,
            "est_api_only_usd": est_api_only_usd, "net_savings_usd": net_savings_usd,
            "cache_savings_usd": round(sum(m["cache_savings_usd"] for m in rate_card), 2),
            "unattributed_api_usd": unattributed_usd, "active_projects_count": len(proj_cost_rows),
        },
        "project_cost_rows": proj_cost_rows, "unattributed_api_usd": unattributed_usd, "model_rate_card": rate_card, "role_cost_rows": role_cost_rows, "fleet_alloc_index": fleet_alloc_index,
    }
    return hb, fleet_alloc_index


def attach_project_billing(
    out: dict[str, Any], *, start_d: date, end_d: date, now_ep: float,
    root_sess_stats: dict[str, Any] | None = None, model_tok_splits: dict[str, list[int]] | None = None,
    model_cache_savings: dict[str, int] | None = None, fleet_billing_ctx: dict[str, Any] | None = None, bg_dir: Path | None = None,
) -> dict[str, Any]:
    """Attach home_billing, model_rate_card, and (when scoped) project_billing onto a stats bundle."""
    by_proj_micros, by_conv_micros, total_metered_micros = sum_project_direct_api_micros(bg_dir=bg_dir, start_d=start_d, end_d=end_d, now_ep=now_ep)
    try: api_entries = (gemini_budget.get_ledger_entries_and_limits(bg_dir=bg_dir, now_ts=now_ep) or {}).get("entries") or []
    except Exception: api_entries = []
    model_rows = out.get("model_usage_vs_target") or []
    out["model_rate_card"] = (rate_card := enrich_model_rate_rows(model_rows, end_d=end_d, model_tok_splits=model_tok_splits, model_cache_savings=model_cache_savings, bg_dir=bg_dir))
    p_hier = out.get("project_hierarchy") or {}
    project_scope = out.get("project_scope") if isinstance(out.get("project_scope"), dict) else None
    home_billing, fleet_alloc_index = _build_home_billing_payload(
        p_hier=p_hier, billing_cmp=out.get("billing_comparison") or {}, rate_card=rate_card,
        role_cost_rows=_build_role_cost_rows(out.get("subagent_list") or []), by_proj_micros=by_proj_micros,
        total_metered_micros=total_metered_micros, ctx=fleet_billing_ctx or {}, is_scoped=project_scope is not None,
        root_sess_stats=root_sess_stats, end_d=end_d, bg_dir=bg_dir, model_rows=model_rows,
    )
    if not isinstance(home_billing.get("daily_cost_by_pool"), dict):
        ctx_dcp = (fleet_billing_ctx or {}).get("daily_cost_by_pool")
        home_billing["daily_cost_by_pool"] = ctx_dcp if isinstance(ctx_dcp, dict) else build_daily_cost_by_pool(
            (fleet_billing_ctx or {}).get("model_series") if project_scope is not None else out.get("model_series"),
            (fleet_billing_ctx or {}).get("model_usage_vs_target") if project_scope is not None else model_rows,
            bg_dir=bg_dir, start_d=start_d, end_d=end_d, now_ep=now_ep, period=out.get("period"), project_id="", direct_api_entries=api_entries,
        )
    if not isinstance(home_billing.get("daily_cost_by_project"), dict):
        home_billing["daily_cost_by_project"] = (fleet_billing_ctx or {}).get("daily_cost_by_project") or build_daily_cost_by_project((fleet_billing_ctx or {}).get("project_hierarchy") if project_scope is not None else p_hier, home_billing.get("project_cost_rows"), daily_cost_by_pool=home_billing.get("daily_cost_by_pool"), model_series=(fleet_billing_ctx or {}).get("model_series") if project_scope is not None else out.get("model_series"), model_usage_rows=(fleet_billing_ctx or {}).get("model_usage_vs_target") if project_scope is not None else model_rows, start_d=start_d, end_d=end_d, now_ep=now_ep, period=out.get("period"))
    out["home_billing"] = home_billing
    if project_scope is not None:
        target_pid = str(project_scope.get("project_id") or "")
        fleet_alloc = fleet_alloc_index.get(target_pid) or fleet_alloc_index.get(_normalize_proj_key(target_pid))
        pb = build_scoped_project_billing(
            project_meta=project_scope, period=out.get("period") or {}, root_sess_stats=root_sess_stats or {},
            project_sessions=_collect_scoped_sessions(project_scope, p_hier, target_pid), model_rows=model_rows,
            fleet_alloc=fleet_alloc, direct_api_by_conv=by_conv_micros, bg_dir=bg_dir, end_d=end_d,
        )
        compute_project_three_pool_splits([pb], model_rows)
        aliases = tuple(str(a) for a in (target_pid, project_scope.get("slug"), project_scope.get("project_name"), _project_slug(project_scope), project_scope.get("workspace_path"), *(project_scope.get("workspaces") or ())) if a)
        pb["daily_cost_by_pool"] = build_daily_cost_by_pool(
            out.get("model_series"), model_rows, bg_dir=bg_dir, start_d=start_d, end_d=end_d,
            now_ep=now_ep, period=out.get("period"), project_id=target_pid, direct_api_entries=api_entries, project_aliases=aliases,
        )
        out["project_billing"] = pb
    return out
