#!/usr/bin/env python3
"""
agy_nexus.stats_recent — Rolling 5h / 7d Window Metrics, Subagent Recent Models,
Project Pool Splits & Single-Project Model Breakdown.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from agy_nexus.model_pricing import (
    SUNSET_REPLACEMENTS, classify_model_key, classify_model_key_status, compute_step_cost_micros,
    get_model_specs_map, is_model_sunset, resolve_rate_epoch, split_estimated_tokens,
)
from agy_nexus.project_stats import resolve_session_project_identity
from agy_nexus.stats_aggregator import _resolve_sub_conv_model
from agy_nexus.stats_metrics import _slot_set_for_epoch_span
from agy_nexus.stats_series import MODEL_SHORT_LABELS, resolve_canonical_project
from agy_nexus.stats_budget_views import build_pool_split_recent
from agy_nexus.telemetry_scanner import DISPLAY_TZ, to_1h_slot


_ROLLING_WINS = ("5h", "prev_5h", "7d", "prev_7d")
_SUNSET_MODEL_KEYS = frozenset(SUNSET_REPLACEMENTS)


def _resolve_job_model_key(cdata: dict[str, Any], day_s: str, role: str = "") -> str:
    """Resolve headless job-*.json model override with post-Nov-30 flash->hydrogen and pro->carbon mapping."""
    jm = str(cdata.get("job_model") or "").strip().lower()
    if jm in ("flash", "flash_lite"):
        return "hydrogen" if day_s >= "2026-12-01" else "flash_3_8"
    if jm == "pro":
        return "carbon" if day_s >= "2026-12-01" else "argon"
    if jm and jm not in ("auto", "default", "inherit", "none", "null"):
        mk, ok = classify_model_key_status(jm, "")
        return mk if ok else ""
    return ""


def _compute_rolling_windows(now_loc: datetime, display_tz: Any) -> dict[str, Any]:
    """Build trailing 5h, prev_5h, 7d, and prev_7d 1h-slot sets plus day-granularity fallback sets."""
    now_ep = now_loc.timestamp()
    today_d = now_loc.date()
    s5 = _slot_set_for_epoch_span(now_ep - 5 * 3600, now_ep, display_tz)
    sp5 = _slot_set_for_epoch_span(now_ep - 10 * 3600, now_ep - 5 * 3600, display_tz) - s5
    s7 = _slot_set_for_epoch_span(now_ep - 7 * 86400, now_ep, display_tz)
    sp7 = _slot_set_for_epoch_span(now_ep - 14 * 86400, now_ep - 7 * 86400, display_tz) - s7
    return {
        "now_ep": now_ep,
        "slots": {"5h": s5, "prev_5h": sp5, "7d": s7, "prev_7d": sp7},
        "days": {
            "5h": {today_d.strftime("%Y-%m-%d")},
            "prev_5h": {(today_d - timedelta(days=1)).strftime("%Y-%m-%d")},
            "7d": {(today_d - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)},
            "prev_7d": {(today_d - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7, 14)},
        },
    }


def _bump_triple(bucket: dict[str, list[int]], key: str, st: int, tk: int, cm: int) -> None:
    cur = bucket.setdefault(key, [0, 0, 0])
    cur[0], cur[1], cur[2] = cur[0] + int(st), cur[1] + int(tk), cur[2] + int(cm)


def _record_sample(
    acc: dict[str, Any], win_keys: tuple[str, ...], *,
    mk: str, pid: str, is_sub: bool, role: str, st: int, tk: int, cm: int,
) -> None:
    if st <= 0 and tk <= 0 and cm <= 0:
        return
    for wk in win_keys:
        _bump_triple(acc["mod"][wk], mk, st, tk, cm)
        if pid:
            _bump_triple(acc["proj"][wk], pid, st, tk, cm)
            _bump_triple(acc["proj_mods"][wk].setdefault(pid, {}), mk, st, tk, cm)
        if is_sub and role:
            _bump_triple(acc["sub"][wk], role, st, tk, cm)
            _bump_triple(acc["sub_mods"][wk].setdefault(role, {}), mk, st, tk, cm)


def _fold_conv_buckets(
    acc: dict[str, Any], cdata: dict[str, Any], *,
    use_slots: bool, key_sets: dict[str, set[str]],
    is_sub: bool, role: str, root_cid: str, pid: str,
    parent_model_map: dict[str, str], main_mk: str, main_switch_date: str,
    agent_target_map: dict[str, str], bg_dir: Path,
    all_keys: set[str] | None = None,
) -> None:
    """Fold either 1h-slot or day-granularity buckets for one conversation across rolling windows."""
    pfx = "slot_1h" if use_slots else "day"
    st_map, tk_map, cs_map = cdata.get(f"{pfx}_steps") or {}, cdata.get(f"{pfx}_tokens") or {}, cdata.get(f"{pfx}_cost_micros") or {}
    ps_map = cdata.get("slot_1h_planner_splits") or {} if use_slots else {}
    m_map, mt_map, mc_map = cdata.get(f"{pfx}_models") or {}, cdata.get(f"{pfx}_model_tokens") or {}, cdata.get(f"{pfx}_model_cost_micros") or {}
    has_cost, has_exp, exp_days = (f"{pfx}_cost_micros" in cdata), ("explicit_day_models" in cdata), (cdata.get("explicit_day_models") or {})
    base_mk = classify_model_key(str(cdata.get("last_conv_model") or main_mk or "hydrogen"))
    if all_keys is None:
        all_keys = set().union(*key_sets.values())

    for bk in (set(st_map) | set(tk_map) | set(m_map) | set(mt_map)) & all_keys:
        wins = tuple(wk for wk in _ROLLING_WINS if bk in key_sets[wk])
        day_s = bk[:10]
        md_s = m_map.get(bk) if isinstance(m_map.get(bk), dict) else None
        md_t = mt_map.get(bk) if isinstance(mt_map.get(bk), dict) else None
        md_c = mc_map.get(bk) if isinstance(mc_map.get(bk), dict) else None
        jm_mk = _resolve_job_model_key(cdata, day_s, role if is_sub else "")
        ek = {classify_model_key(k) for k, v in (exp_days.get(day_s) or {}).items() if int(v) > 0} if isinstance(exp_days.get(day_s), dict) else set()

        if is_sub:
            smk = _resolve_sub_conv_model(cdata, role, root_cid, parent_model_map, main_mk, main_switch_date, bk, agent_target_map)[0]
            if (md_s or md_t) and (ek or not has_exp):
                for mk_r in set(md_s or {}) | set(md_t or {}):
                    mk_n = classify_model_key(mk_r)
                    dst_mk = (mk_n if mk_n in ek else smk) if has_exp else (jm_mk or mk_n)
                    st_v, tk_v = int((md_s or {}).get(mk_r) or 0), int((md_t or {}).get(mk_r) or 0)
                    cm_v = int(md_c[mk_r]) if (md_c is not None and mk_r in md_c and dst_mk == mk_n) else (
                        compute_step_cost_micros(dst_mk, day_s, *split_estimated_tokens(tk_v), bg_dir=bg_dir) if tk_v > 0 else 0
                    )
                    _record_sample(acc, wins, mk=dst_mk, pid=pid, is_sub=True, role=role, st=st_v, tk=tk_v, cm=cm_v)
                continue
            st_v, tk_v = int(st_map.get(bk) or 0), int(tk_map.get(bk) or 0)
            if has_cost and (not use_slots or smk == base_mk):
                cm_v = int(cs_map.get(bk) or 0)
            elif use_slots and isinstance(ps_map.get(bk), list) and len(ps_map[bk]) == 3:
                sp = ps_map[bk]
                cm_v = compute_step_cost_micros(smk, day_s, int(sp[0]), int(sp[1]), int(sp[2]), bg_dir=bg_dir)
            else:
                cm_v = 0 if (use_slots and has_cost) else (compute_step_cost_micros(smk, day_s, *split_estimated_tokens(tk_v), bg_dir=bg_dir) if tk_v > 0 else 0)
            _record_sample(acc, wins, mk=smk, pid=pid, is_sub=True, role=role, st=st_v, tk=tk_v, cm=cm_v)
            continue

        if md_s or md_t:
            raw_keys = sorted(set(md_s or {}) | set(md_t or {}))
            ex_st = int(st_map.get(bk) or 0) if not md_s else 0
            ex_tk = int(tk_map.get(bk) or 0) if not md_t else 0
            for idx, mk_r in enumerate(raw_keys):
                mk_n = classify_model_key(mk_r)
                mk = jm_mk if (jm_mk and ((has_exp and mk_n not in ek) or not has_exp)) else mk_n
                st_v = int((md_s or {}).get(mk_r) or (ex_st if idx == 0 else 0))
                tk_v = int((md_t or {}).get(mk_r) or (ex_tk if idx == 0 else 0))
                if md_c is not None and mk_r in md_c and mk == mk_n:
                    cm_v = int(md_c[mk_r])
                elif has_cost and len(raw_keys) == 1 and bk in cs_map and mk == mk_n:
                    cm_v = int(cs_map[bk])
                else:
                    cm_v = compute_step_cost_micros(mk, day_s, *split_estimated_tokens(tk_v), bg_dir=bg_dir) if tk_v > 0 else 0
                _record_sample(acc, wins, mk=mk, pid=pid, is_sub=False, role=role, st=st_v, tk=tk_v, cm=cm_v)
        else:
            eff_base = jm_mk or base_mk
            st_v, tk_v = int(st_map.get(bk) or 0), int(tk_map.get(bk) or 0)
            cm_v = int(cs_map[bk]) if (has_cost and bk in cs_map and eff_base == base_mk) else (compute_step_cost_micros(eff_base, day_s, *split_estimated_tokens(tk_v), bg_dir=bg_dir) if tk_v > 0 else 0)
            _record_sample(acc, wins, mk=eff_base, pid=pid, is_sub=False, role=role, st=st_v, tk=tk_v, cm=cm_v)


def _fold_orphaned_and_ledger_recent(
    acc: dict[str, Any], *,
    db_convs: dict[str, dict[str, Any]], conv_cache: dict[str, dict[str, Any]],
    ledger: dict[str, Any] | None, full_live_cids: set[str],
    live_sess_map: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]],
    win_spec: dict[str, Any], target_pid: str, parent_model_map: dict[str, str],
    main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], bg_dir: Path,
) -> None:
    """Fold SQLite-only subagents and day-granularity archived cost_ledger entries."""
    slots_map, days_map, now_ep = win_spec["slots"], win_spec["days"], win_spec["now_ep"]
    all_slots = set().union(*slots_map.values())
    all_days = set().union(*days_map.values())
    for cid, meta in db_convs.items():
        if not (meta.get("is_subagent") and cid not in conv_cache and int(meta.get("step_count") or 0) > 0):
            continue
        d_str, s1_str, _ = to_1h_slot(str(meta.get("last_modified") or ""), now_ep)
        if s1_str not in all_slots:
            continue
        wins = tuple(wk for wk in _ROLLING_WINS if s1_str in slots_map[wk])
        role, st_c = str(meta.get("agent_name") or "subagent"), int(meta["step_count"])
        tok_est = st_c * 380
        root_cid, pid, _, _ = resolve_session_project_identity(cid, db_convs, live_sess_map, projects_map)
        if target_pid and pid != target_pid:
            continue
        smk = _resolve_sub_conv_model({}, role, root_cid, parent_model_map, main_mk, main_switch_date, d_str, agent_target_map)[0]
        cm = compute_step_cost_micros(smk, d_str, *split_estimated_tokens(tok_est), bg_dir=bg_dir)
        _record_sample(acc, wins, mk=smk, pid=pid, is_sub=True, role=role, st=st_c, tk=tok_est, cm=cm)

    for cid, entry in ((ledger or {}).get("conversations") or {}).items():
        if cid in full_live_cids or not isinstance(entry, dict):
            continue
        pid = str(entry.get("project_id") or "") or resolve_canonical_project({"workspace": entry.get("workspace") or ""}, projects_map)[0]
        if target_pid and pid != target_pid:
            continue
        is_sub, role = bool(entry.get("is_subagent")), str(entry.get("agent_name") or "subagent")
        for ds, dmap in (entry.get("by_date_model") or {}).items():
            if ds not in all_days or not isinstance(dmap, dict):
                continue
            wins = tuple(wk for wk in _ROLLING_WINS if ds in days_map[wk])
            for mk_raw, mv in dmap.items():
                if isinstance(mv, dict):
                    _record_sample(
                        acc, wins, mk=classify_model_key(mk_raw), pid=pid, is_sub=is_sub, role=role,
                        st=int(mv.get("steps") or 0), tk=int(mv.get("tokens") or 0), cm=int(mv.get("cost_usd_micros") or 0),
                    )


def _window_obj(st: int, tk: int, cm: int, tot_st: int, tot_tk: int, tot_cm: int, *, is_live: bool) -> dict[str, Any]:
    return {
        "steps": int(st), "tokens": int(tk), "cost_micros": int(cm),
        "cost_usd": round(int(cm) / 1_000_000.0, 4),
        "steps_pct": round((st / tot_st) * 100.0, 1) if tot_st > 0 else 0.0,
        "tokens_pct": round((tk / tot_tk) * 100.0, 1) if tot_tk > 0 else 0.0,
        "cost_pct": round((cm / tot_cm) * 100.0, 1) if tot_cm > 0 else 0.0,
        "share_pct": round((st / tot_st) * 100.0, 1) if tot_st > 0 else 0.0,
        "live": is_live,
    }


def _model_rate_and_pool(
    mk: str, specs: dict[str, dict[str, Any]], *, cm: int, date_iso: str = "", bg_dir: Path | None = None, include_pool: bool = True,
) -> dict[str, Any]:
    """Build api_retail_usd/est_cost_usd, pool/pool_key, and per-1M rate fields for recent model rows."""
    retail = round(max(0, int(cm)) / 1_000_000.0, 2)
    out: dict[str, Any] = {"est_cost_usd": retail, "api_retail_usd": retail}
    if include_pool:
        raw_pk = str((specs.get(mk) or {}).get("pool_key") or "google").lower()
        is_g = raw_pk == "google"
        out["pool_key"], out["pool"] = ("google" if is_g else raw_pk), ("Google" if is_g else "Partner")
    if specs or bg_dir is not None:
        ep = resolve_rate_epoch(mk, date_iso, forecast=False, bg_dir=bg_dir)
        out["input_usd_per_1m"] = round(max(0, int(ep.get("input_micros") or 0)) / 1_000_000.0, 4)
        out["cached_usd_per_1m"] = round(max(0, int(ep.get("cache_read_micros") or 0)) / 1_000_000.0, 4)
        out["output_usd_per_1m"] = round(max(0, int(ep.get("output_micros") or 0)) / 1_000_000.0, 4)
    return out


def _enrich_breakdown_items(items: list[Any], specs: dict[str, dict[str, Any]], *, date_iso: str, bg_dir: Path | None) -> None:
    for item in items:
        if isinstance(item, dict) and (mk := str(item.get("model_key") or "")):
            cm = int(item.get("cost_micros") if item.get("cost_micros") is not None else (item.get("cost_usd_micros") or 0))
            for k, v in _model_rate_and_pool(mk, specs, cm=cm, date_iso=date_iso, bg_dir=bg_dir, include_pool=True).items():
                item.setdefault(k, v)


def _top_models_list(
    mod_map: dict[str, list[int]], specs: dict[str, dict[str, Any]], *,
    limit: int = 5, include_pool: bool = True, date_iso: str = "", bg_dir: Path | None = None,
) -> list[dict[str, Any]]:
    items = sorted(((mk, v) for mk, v in (mod_map or {}).items() if v[0] > 0 or v[1] > 0), key=lambda kv: (-kv[1][0], -kv[1][1], -kv[1][2], kv[0]))
    tot_st, tot_tk = sum(v[0] for _, v in items), sum(v[1] for _, v in items)
    return [
        {
            "model_key": mk, "label": MODEL_SHORT_LABELS.get(mk, str((specs.get(mk) or {}).get("short_label") or mk)),
            "steps": int(st), "tokens": int(tk), "cost_micros": int(cm),
            "pct": round((st / tot_st) * 100.0, 1) if tot_st > 0 else (round((tk / tot_tk) * 100.0, 1) if tot_tk > 0 else 0.0),
            **_model_rate_and_pool(mk, specs, cm=cm, date_iso=date_iso, bg_dir=bg_dir, include_pool=include_pool),
        }
        for mk, (st, tk, cm) in items[:limit]
    ]


def _build_pool_split_window(mod_map: dict[str, list[int]], specs: dict[str, dict[str, Any]], *, date_iso: str = "", bg_dir: Path | None = None) -> dict[str, Any]:
    g_st = g_tk = g_cm = p_st = p_tk = p_cm = 0
    for mk, (st, tk, cm) in (mod_map or {}).items():
        if str((specs.get(mk) or {}).get("pool_key") or "google").lower() == "google":
            g_st, g_tk, g_cm = g_st + int(st), g_tk + int(tk), g_cm + int(cm)
        else:
            p_st, p_tk, p_cm = p_st + int(st), p_tk + int(tk), p_cm + int(cm)
    tot_st, tot_tk = g_st + p_st, g_tk + p_tk
    g_pct = round((g_st / tot_st) * 100.0, 1) if tot_st > 0 else (round((g_tk / tot_tk) * 100.0, 1) if tot_tk > 0 else 0.0)
    p_pct = round(max(0.0, 100.0 - g_pct), 1) if (tot_st > 0 or tot_tk > 0) else 0.0
    return {
        "google_pct": g_pct, "partner_pct": p_pct, "google_steps": g_st, "partner_steps": p_st,
        "google_tokens": g_tk, "partner_tokens": p_tk, "google_cost_micros": g_cm, "partner_cost_micros": p_cm,
        "top_models": _top_models_list(mod_map, specs, include_pool=True, date_iso=date_iso, bg_dir=bg_dir),
    }


def _attach_row_windows(
    bundle: dict[str, Any], acc: dict[str, Any], specs: dict[str, dict[str, Any]], *, is_live: bool, date_iso: str = "", bg_dir: Path | None = None,
) -> None:
    def _tot(bucket: str) -> dict[str, list[int]]:
        return {wk: [sum(v[i] for v in acc[bucket][wk].values()) for i in range(3)] for wk in _ROLLING_WINS}

    def _fill(row: dict[str, Any], bucket: str, key: str, tot: dict[str, list[int]]) -> None:
        for dst, wk in (("last_5h", "5h"), ("prev_5h", "prev_5h"), ("last_7d", "7d"), ("prev_7d", "prev_7d")):
            row[dst] = _window_obj(*acc[bucket][wk].get(key, [0, 0, 0]), *tot[wk], is_live=is_live)

    mod_tot, sub_tot, proj_tot = _tot("mod"), _tot("sub"), _tot("proj")
    kept_models: list[dict[str, Any]] = []
    for row in bundle.get("model_usage_vs_target") or []:
        mk = str(row.get("model_key") or "")
        _fill(row, "mod", mk, mod_tot)
        is_dep = bool(row.get("deprecated")) or (mk in _SUNSET_MODEL_KEYS) or is_model_sunset(mk)
        if is_dep:
            row["deprecated"] = True
            sp = specs.get(mk) or {}
            row.setdefault("sunset_date", str(sp.get("sunset_date") or sp.get("sunset_on") or "2026-11-30"))
            row.setdefault("replacement_models", list(SUNSET_REPLACEMENTS.get(mk, ())))
        else:
            row.setdefault("deprecated", False)
            row.setdefault("sunset_date", None)
            row.setdefault("replacement_models", [])
        has_use = any((
            int(row.get("actual_calls") or 0) > 0, int(row.get("est_tokens") or 0) > 0, int(row.get("cost_usd_micros") or 0) > 0,
            *(int((row.get(k) or {}).get("steps") or 0) > 0 or int((row.get(k) or {}).get("tokens") or 0) > 0 for k in ("last_5h", "prev_5h", "last_7d", "prev_7d")),
        ))
        if (not is_dep) or has_use:
            kept_models.append(row)
    bundle["model_usage_vs_target"] = kept_models

    for row in bundle.get("subagent_list") or []:
        rk = str(row.get("role") or "")
        _fill(row, "sub", rk, sub_tot)
        row["recent_models"] = {
            "5h": _top_models_list(acc["sub_mods"]["5h"].get(rk, {}), specs, date_iso=date_iso, bg_dir=bg_dir),
            "7d": _top_models_list(acc["sub_mods"]["7d"].get(rk, {}), specs, date_iso=date_iso, bg_dir=bg_dir),
        }

    p_hier = bundle.get("project_hierarchy") or {}
    for proj in [*(p_hier.get("top_projects") or []), *(p_hier.get("idle_projects") or [])]:
        pid = str(proj.get("project_id") or "")
        _fill(proj, "proj", pid, proj_tot)
        proj["recent_pool_split"] = {
            "5h": _build_pool_split_window(acc["proj_mods"]["5h"].get(pid, {}), specs, date_iso=date_iso, bg_dir=bg_dir),
            "7d": _build_pool_split_window(acc["proj_mods"]["7d"].get(pid, {}), specs, date_iso=date_iso, bg_dir=bg_dir),
        }


def enrich_bundle_with_recent_windows(
    bundle: dict[str, Any], *,
    conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]],
    ledger: dict[str, Any] | None, full_live_cids: set[str], tree_bundle: dict[str, Any],
    projects_map: dict[str, dict[str, Any]], now_loc: datetime, tf: str, offset: int, target_pid: str,
    parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], bg_dir: Path,
) -> None:
    """Attach rolling last_5h/prev_5h/last_7d/prev_7d rows, recent_models, recent_pool_split, model_breakdown, and live flag."""
    is_live = not (str(tf).strip().lower() == "month" and int(offset) < 0)
    bundle["live"] = is_live
    if isinstance(bundle.get("period"), dict):
        bundle["period"]["live"] = is_live

    live_sess_map = {str(s["conversation_id"]): s for tp in (tree_bundle.get("projects") or []) for s in (tp.get("sessions") or []) if s.get("conversation_id")}
    win_spec = _compute_rolling_windows(now_loc, DISPLAY_TZ)
    all_slot_keys = set().union(*win_spec["slots"].values())
    all_day_keys = set().union(*win_spec["days"].values())
    acc: dict[str, Any] = {k: {wk: {} for wk in _ROLLING_WINS} for k in ("mod", "sub", "sub_mods", "proj", "proj_mods")}
    for cid, cdata in conv_cache.items():
        use_slots = bool(cdata.get("slot_1h_steps") or cdata.get("slot_1h_models") or cdata.get("slot_1h_model_tokens"))
        ak = all_slot_keys if use_slots else all_day_keys
        pfx = "slot_1h" if use_slots else "day"
        if not any(m and not ak.isdisjoint(m) for m in (cdata.get(f"{pfx}_steps"), cdata.get(f"{pfx}_tokens"), cdata.get(f"{pfx}_models"), cdata.get(f"{pfx}_model_tokens"))):
            continue
        meta = db_convs.get(cid, {})
        is_sub, role = bool(meta.get("is_subagent")), str(meta.get("agent_name") or "subagent")
        root_cid, pid, _, _ = resolve_session_project_identity(cid, db_convs, live_sess_map, projects_map)
        _fold_conv_buckets(
            acc, cdata, use_slots=use_slots, key_sets=(win_spec["slots"] if use_slots else win_spec["days"]),
            is_sub=is_sub, role=role, root_cid=root_cid, pid=pid,
            parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date,
            agent_target_map=agent_target_map, bg_dir=bg_dir, all_keys=ak,
        )
    _fold_orphaned_and_ledger_recent(
        acc, db_convs=db_convs, conv_cache=conv_cache, ledger=ledger, full_live_cids=full_live_cids,
        live_sess_map=live_sess_map, projects_map=projects_map, win_spec=win_spec, target_pid=target_pid,
        parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date,
        agent_target_map=agent_target_map, bg_dir=bg_dir,
    )
    specs, date_iso = get_model_specs_map(), now_loc.date().isoformat()
    _attach_row_windows(bundle, acc, specs, is_live=is_live, date_iso=date_iso, bg_dir=bg_dir)
    bundle["pool_split_recent"] = build_pool_split_recent(acc["mod"], specs, is_live=is_live)

    if target_pid:
        rate_keys = ("pool", "pool_key", "est_cost_usd", "api_retail_usd", "input_usd_per_1m", "cached_usd_per_1m", "output_usd_per_1m")
        breakdown = [
            {
                "model_key": r["model_key"], "label": r.get("label") or r["model_key"], "short_label": r.get("short_label") or r["model_key"],
                "steps": int(r.get("actual_calls") or 0), "actual_calls": int(r.get("actual_calls") or 0),
                "tokens": int(r.get("est_tokens") or 0), "est_tokens": int(r.get("est_tokens") or 0),
                "cost_micros": int(r.get("cost_usd_micros") or 0),
                "cost_usd": float(r["est_cost_usd"]) if r.get("est_cost_usd") is not None else round(int(r.get("cost_usd_micros") or 0) / 1_000_000.0, 2),
                "steps_pct": float(r.get("actual_pct") or 0.0), "tokens_pct": float(r.get("token_share_pct") or 0.0),
                "cost_pct": float(r.get("cost_share_pct") or 0.0), "share_pct": float(r.get("actual_pct") or 0.0),
                "last_5h": r["last_5h"], "prev_5h": r["prev_5h"], "last_7d": r["last_7d"], "prev_7d": r["prev_7d"],
                **{k: r[k] for k in rate_keys if r.get(k) is not None},
            }
            for r in (bundle.get("model_usage_vs_target") or [])
            if any((int(r.get("actual_calls") or 0), int(r.get("est_tokens") or 0), int(r.get("cost_usd_micros") or 0), int((r.get("last_5h") or {}).get("steps") or 0), int((r.get("last_7d") or {}).get("steps") or 0)))
        ]
        _enrich_breakdown_items(breakdown, specs, date_iso=date_iso, bg_dir=bg_dir)
        breakdown.sort(key=lambda x: (-x["steps"], -x["tokens"], -x["cost_micros"], x["model_key"]))
        bundle["model_breakdown"] = breakdown
        if isinstance(bundle.get("project_scope"), dict):
            bundle["project_scope"]["model_breakdown"] = breakdown
    elif isinstance(bundle.get("model_breakdown"), dict):
        for wk in ("last_5h", "last_7d"):
            if isinstance(bundle["model_breakdown"].get(wk), list):
                _enrich_breakdown_items(bundle["model_breakdown"][wk], specs, date_iso=date_iso, bg_dir=bg_dir)
    elif isinstance(bundle.get("model_breakdown"), list):
        _enrich_breakdown_items(bundle["model_breakdown"], specs, date_iso=date_iso, bg_dir=bg_dir)
