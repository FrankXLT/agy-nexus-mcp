#!/usr/bin/env python3
"""agy_nexus.speed_telemetry — Per-Dispatch Subagent Speed, Prompt Cache & First-Pass Telemetry."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agy_nexus.model_pricing import (
    classify_model_key, classify_model_key_status, get_model_specs_map, is_model_sunset, split_estimated_tokens,
)
from agy_nexus.role_aliases import CANONICAL_ROLE_SPECS, READONLY_CANONICAL_ROLES, SUBAGENT_11_ROLES, resolve_canonical_role
from agy_nexus.speed_cost import epoch_to_display_date
from agy_nexus.speed_helpers import (
    DEFAULT_MAX_SCATTER_RUNS, _EFFORT_LABELS, _MAX_GAP_S, _fin, _load_tier_placeholder_map,
    _parse_iso_ts, _resolve_step_effort, _sint, finalize_turn_state, init_turn_state,
    resolve_scatter_bucket, step_turn_state,
)
from agy_nexus.speed_horizons import (
    SCATTER_KEYS as _SCATTER_KEYS, WINDOW_5H_S as _WINDOW_5H_S, WINDOW_7D_S as _WINDOW_7D_S,
    attach_horizons_to_cohort, attach_share_pcts, bucket_scatter_runs, build_project_and_session_speed,
    pack_individual_scatter_runs, stratified_scatter_runs as _stratified_scatter_runs, summarize_cohort as _summarize_cohort,
)

_SUBAGENT_KW = ("opus", "sonnet", "claude", "gpt", "120b", "neon", "hydrogen", "flash", "argon", "carbon", "helium")
_RETIRED_MODEL_KEYS = frozenset({"argon", "flash_3_8", "gpt_oss_120b"})
_PRE_DEC1_DEFAULTS = {"carbon": "argon", "hydrogen": "flash_3_8"}
_INVALID_MODEL_KEYS = frozenset({"", "unknown", "default", "inherit", "none", "null"})
_SUNSET_DATE = "2026-11-30"


def _deprecation_meta(mk: str) -> dict[str, Any]:
    """Return deprecated flag and sunset_date for a canonical model key."""
    dep = bool(is_model_sunset(mk))
    return {"deprecated": dep, "sunset_date": _SUNSET_DATE if dep else None}


def _resolve_root_cid(cid: str, db_convs: dict[str, dict[str, Any]]) -> str:
    cur, seen = cid, {cid}
    for _ in range(6):
        p_id = str((db_convs.get(cur) or {}).get("parent_id") or "")
        if not p_id or p_id in seen or p_id not in db_convs:
            break
        seen.add(p_id); cur = p_id
    return cur


def _resolve_fallback_model(
    cdata: dict[str, Any], raw_role: str, role_key: str, root_cid: str, day_s: str,
    parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str],
    *, is_subagent: bool = True,
) -> str:
    """Resolve fallback canonical model key with strict subagent, pre-Dec-1 historical, and main-chat precedence."""
    pre_dec1 = len(day_s) >= 10 and day_s[:10] < "2026-12-01"
    def pre_map(m: str) -> str:
        return _PRE_DEC1_DEFAULTS.get(m, m) if pre_dec1 else m
    raw_jm = str(cdata.get("job_model") or "").strip()
    jm = raw_jm.lower()
    raw_mk = "" if jm in ("", "auto", "default", "inherit", "none", "null") else raw_jm
    def _pick() -> str:
        if jm in ("flash", "flash_lite"): return "flash_3_8" if pre_dec1 else "hydrogen"
        if jm == "pro": return "argon" if pre_dec1 else "carbon"
        if jm in _RETIRED_MODEL_KEYS: return jm
        if jm and jm not in ("auto", "default", "inherit", "none", "null"):
            mk, ok = classify_model_key_status(jm, raw_role)
            if ok: return mk
        if is_subagent:
            r_low = raw_role.strip().lower()
            def norm_dec(m: str, src_txt: str = "") -> str:
                src_low = str(src_txt or "").lower()
                return "hydrogen" if (day_s >= "2026-12-01" and m == "flash_3_8" and "3.8" not in src_low and "3.6" not in src_low) else m
            if last_m := str(cdata.get("last_conv_model") or "").strip():
                if last_m.lower() in _RETIRED_MODEL_KEYS: return last_m.lower()
                if pre_dec1 and (lm_mk := classify_model_key(last_m, raw_role)) in _RETIRED_MODEL_KEYS: return lm_mk
            if pre_dec1 and any(k in r_low for k in _SUBAGENT_KW):
                return norm_dec(classify_model_key(r_low, r_low), src_txt=r_low)
            for rk_cand in (r_low, role_key.strip().lower()):
                if rk_cand and (tgt := agent_target_map.get(rk_cand)) and tgt != "inherit":
                    return pre_map(norm_dec(classify_model_key(tgt, raw_role), src_txt=f"{tgt} {r_low}"))
            if def_mk := str((CANONICAL_ROLE_SPECS.get(role_key) or {}).get("default_model_key") or "").strip(): return pre_map(def_mk)
            if any(k in r_low for k in _SUBAGENT_KW): return norm_dec(classify_model_key(r_low, r_low), src_txt=r_low)
            if root_cid and parent_model_map.get(root_cid): return pre_map(classify_model_key(parent_model_map[root_cid], raw_role))
            if main_mk and (not main_switch_date or day_s >= main_switch_date): return pre_map(classify_model_key(main_mk, raw_role))
            return "flash_3_8" if pre_dec1 else "hydrogen"
        if last_m := str(cdata.get("last_conv_model") or "").strip():
            return last_m.lower() if last_m.lower() in _RETIRED_MODEL_KEYS else classify_model_key(last_m, raw_role)
        if main_mk and (not main_switch_date or day_s >= main_switch_date): return pre_map(classify_model_key(main_mk, raw_role))
        return "flash_3_8" if pre_dec1 else "hydrogen"
    resolved_mk = _pick()
    if is_subagent:
        from agy_nexus.speed_ledger import guard_partner_model_key
        return guard_partner_model_key(role_key, raw_mk or resolved_mk, resolved_mk)
    return resolved_mk


def _build_run_record(
    t: dict[str, Any], *, role_key: str, raw_role: str, cdata: dict[str, Any], meta_ts: float,
    root_cid: str, now_ep: float, parent_model_map: dict[str, str], main_mk: str,
    main_switch_date: str, agent_target_map: dict[str, str], model_labels: dict[str, str],
    is_subagent: bool = True, pid: str = "", pname: str = "", stitle: str = "",
) -> dict[str, Any] | None:
    """Normalize a single sub_turn or synthetic conv sample into a run record."""
    steps = max(0, _sint(t.get("steps")))
    in_tok = max(0, _sint(t.get("in_tok")))
    cache_tok = max(0, min(in_tok, _sint(t.get("cache_tok"))))
    raw_out = t.get("out_tok") if t.get("out_tok") is not None else t.get("output_tokens")
    out_val = _sint(raw_out, -1)
    out_tok, tot_tok = (max(0, out_val) if out_val >= 0 else None), max(in_tok, max(0, _sint(t.get("tokens"))))
    if steps <= 0 and tot_tok <= 0 and (out_tok or 0) <= 0:
        return None
    day_s, meta_f = str(t.get("date") or ""), _fin(meta_ts, 0.0)
    ts = _fin(t.get("ts"), 0.0) or meta_f
    if ts <= 0.0 and len(day_s) >= 10:
        ts = _fin(_parse_iso_ts(f"{day_s[:10]}T12:00:00Z", 0.0), 0.0)
    active_s = max(0.0, _fin(t.get("active_s"), 0.0))
    if active_s <= 0.0 and "start_ts" in t:
        active_s = max(0.0, min(_MAX_GAP_S, ts - (_fin(t.get("start_ts"), 0.0) or ts)))
    sps, dm = (round(active_s / steps, 3) if steps > 0 else None), round(active_s / 60.0, 2) if active_s > 0.0 else None
    if active_s <= 0.0:
        sps = dm = None
    age_s = max(0.0, _fin(now_ep, 0.0) - ts)
    bucket = "5h" if age_s <= _WINDOW_5H_S else ("7d" if age_s <= _WINDOW_7D_S else "older")
    rw_loops, f_steps = max(0, _sint(t.get("rework_loops"))), max(0, _sint(t.get("failed_steps")))
    edit_ops, gross_l = max(0, _sint(t.get("edit_ops"))), max(0, _sint(t.get("gross_lines")))
    surv_l = max(0, min(gross_l, _sint(t.get("surv_lines"))))
    fp = round(max(0.0, min(100.0, 100.0 * (1.0 - (rw_loops / edit_ops)))), 1) if edit_ops > 0 else (0.0 if f_steps > 0 else 100.0)
    sv, sf = (round(surv_l / gross_l * 100.0, 1), False) if gross_l > 0 else (fp, True)
    ch = round(max(0.0, min(100.0, 100.0 * cache_tok / in_tok)), 1) if in_tok > 0 else None
    raw_mk = str(t.get("model_key") or "").strip()
    if raw_mk:
        raw_low, pre_dec1 = raw_mk.lower(), (len(day_s) >= 10 and day_s[:10] < "2026-12-01")
        if raw_low in _RETIRED_MODEL_KEYS: mk = raw_low
        elif raw_low in ("flash", "flash_lite"): mk = "flash_3_8" if pre_dec1 else "hydrogen"
        elif raw_low == "pro": mk = "argon" if pre_dec1 else "carbon"
        else: mk = classify_model_key(raw_mk, raw_role)
        if is_subagent:
            from agy_nexus.speed_ledger import guard_partner_model_key
            mk = guard_partner_model_key(role_key, raw_mk, mk)
    else:
        mk = _resolve_fallback_model(cdata, raw_role, role_key, root_cid, day_s, parent_model_map, main_mk, main_switch_date, agent_target_map, is_subagent=is_subagent)
    eff = _resolve_step_effort(str(t.get("effort") or raw_mk), str((CANONICAL_ROLE_SPECS.get(role_key) or {}).get("effort") or ""))
    return {
        "r": role_key, "m": mk, "ml": model_labels.get(mk, mk), "e": eff, "b": bucket,
        "ts": int(round(ts)), "st": steps, "sps": sps, "dm": dm, "rw": 1 if (rw_loops > 0 or f_steps > 0) else 0,
        "fp": fp, "sv": sv, "sf": sf, "rl": rw_loops, "fs": f_steps, "eo": edit_ops, "ch": ch,
        "_main": not is_subagent, "_active_s": active_s, "_gl": gross_l, "_sl": surv_l, "_age_s": age_s,
        "_in": in_tok, "_ch": cache_tok, "_out": out_tok, "_tok": tot_tok, "_pid": pid, "_pname": pname, "_cid": root_cid, "_stitle": stitle,
    }


def _turn_ts_for_day(ds: str, meta_ts: float) -> float:
    if meta_ts > 0.0 and epoch_to_display_date(meta_ts) == ds:
        return meta_ts
    try:
        from agy_nexus.telemetry_scanner import DISPLAY_TZ
        y, m, d = (int(p) for p in str(ds or "")[:10].split("-"))
        return float(datetime(y, m, d, 12, 0, 0, tzinfo=DISPLAY_TZ).timestamp())
    except (ImportError, TypeError, ValueError, OverflowError, OSError):
        return _fin(_parse_iso_ts(f"{str(ds or '')[:10]}T12:00:00Z", 0.0), 0.0) or meta_ts


def _allocate_proportional(total: int, weights: list[int], nonzero_mask: list[bool] | None = None) -> list[int]:
    if total <= 0 or not weights:
        return [0] * len(weights)
    eff_w = weights if sum(weights) > 0 else [1] * len(weights)
    w_sum = sum(eff_w)
    raw = [(total * w) / w_sum for w in eff_w]
    alloc = [int(x) for x in raw]
    for i in sorted(range(len(alloc)), key=lambda idx: (-(raw[idx] - alloc[idx]), -eff_w[idx], idx))[:total - sum(alloc)]:
        alloc[i] += 1
    if nonzero_mask and total >= sum(1 for f in nonzero_mask if f):
        for i, need in enumerate(nonzero_mask):
            if need and alloc[i] == 0 and (j := max(range(len(alloc)), key=lambda k: alloc[k])) >= 0 and alloc[j] > 1:
                alloc[j] -= 1; alloc[i] += 1
    return alloc


def _rw_payload(rw: dict[str, Any] | None, surv_fb: Any = 0) -> dict[str, int]:
    r = rw if isinstance(rw, dict) else {}
    return {"edit_ops": max(0, _sint(r.get("edit_ops"))), "rework_loops": max(0, _sint(r.get("rework_loops"))), "failed_steps": max(0, _sint(r.get("failed_tool_steps"))), "gross_lines": max(0, _sint(r.get("gross_edited_lines"))), "surv_lines": max(0, _sint(r.get("surviving_edited_lines") if rw is not None else surv_fb))}


def _build_synthetic_turn(cdata: dict[str, Any], in_days: list[str], d_steps: dict[str, Any], meta_ts: float, is_sub: bool) -> dict[str, Any]:
    """Construct a synthetic fallback turn from daily step, rework, model, and token-split caches."""
    day_rw = cdata.get("day_rework") if isinstance(cdata.get("day_rework"), dict) else {}
    rw_fb = cdata.get("rework_counters") if isinstance(cdata.get("rework_counters"), dict) else {}
    rw_days = [day_rw[ds] for ds in in_days if isinstance(day_rw.get(ds), dict)]
    day_msplits = cdata.get("day_model_token_splits") if isinstance(cdata.get("day_model_token_splits"), dict) else {}
    sp_days = [day_msplits[ds] for ds in in_days if isinstance(day_msplits.get(ds), dict) and day_msplits[ds]]
    u_sum = c_sum = out_sum = 0; has_out = False
    if sp_days:
        splits = [sp for dm in sp_days for sp in dm.values() if isinstance(sp, (list, tuple)) and len(sp) >= 2]
        u_sum, c_sum = sum(max(0, _sint(sp[0])) for sp in splits), sum(max(0, _sint(sp[1])) for sp in splits)
        out_splits = [max(0, _sint(sp[2])) for sp in splits if len(sp) >= 3]
        out_sum, has_out = sum(out_splits), bool(out_splits)
    elif isinstance(tb := cdata.get("token_breakdown"), (list, tuple)) and len(tb) >= 2:
        u_sum, c_sum, has_out = max(0, _sint(tb[0])), max(0, _sint(tb[1])), len(tb) >= 3
        out_sum = max(0, _sint(tb[2])) if has_out else 0
    day_toks = cdata.get("day_tokens") if isinstance(cdata.get("day_tokens"), dict) else {}
    tok_sum = max(sum(max(0, _sint(day_toks.get(ds))) for ds in in_days) if day_toks else 0, u_sum + c_sum + out_sum)
    dm_src = cdata.get("explicit_day_models") if isinstance(cdata.get("explicit_day_models"), dict) else (cdata.get("day_models") if not is_sub and isinstance(cdata.get("day_models"), dict) else {})
    m_agg: Counter[str] = Counter()
    for ds in in_days:
        if isinstance(dm_d := dm_src.get(ds), dict):
            for mk_r, cnt in dm_d.items():
                if (c_i := max(0, _sint(cnt))) > 0: m_agg[str(mk_r)] += c_i
    rw_sum = {k: sum(max(0, _sint(r.get(sk))) for r in rw_days) if rw_days else max(0, _sint(rw_fb.get(sk))) for k, sk in (("edit_ops", "edit_ops"), ("rework_loops", "rework_loops"), ("failed_steps", "failed_tool_steps"), ("gross_lines", "gross_edited_lines"))}
    surv_sum = sum(max(0, _sint(r.get("surviving_edited_lines"))) for r in rw_days) if rw_days else max(0, _sint(cdata.get("surviving_edited_lines")))
    return {"date": in_days[-1], "ts": meta_ts, "steps": sum(max(0, _sint(d_steps.get(ds))) for ds in in_days), "model_key": m_agg.most_common(1)[0][0] if m_agg else "", "in_tok": u_sum + c_sum, "cache_tok": c_sum, "out_tok": out_sum if has_out else None, "tokens": tok_sum, **rw_sum, "surv_lines": surv_sum}


def _build_synthetic_turns(cdata: dict[str, Any], in_days: list[str], d_steps: dict[str, Any], meta_ts: float, is_sub: bool) -> list[dict[str, Any]]:
    """Build 1 synthetic turn for subagent convs or per-(date, model) turns for main-chat convs."""
    if is_sub: return [_build_synthetic_turn(cdata, in_days, d_steps, meta_ts, True)]
    day_msplits = cdata.get("day_model_token_splits") if isinstance(cdata.get("day_model_token_splits"), dict) else {}
    day_mtoks = cdata.get("day_model_tokens") if isinstance(cdata.get("day_model_tokens"), dict) else {}
    dm_raw = cdata.get("day_models") if isinstance(cdata.get("day_models"), dict) and cdata.get("day_models") else (cdata.get("explicit_day_models") if isinstance(cdata.get("explicit_day_models"), dict) else {})
    day_toks = cdata.get("day_tokens") if isinstance(cdata.get("day_tokens"), dict) else {}
    day_rw = cdata.get("day_rework") if isinstance(cdata.get("day_rework"), dict) else {}
    rw_fb = cdata.get("rework_counters") if isinstance(cdata.get("rework_counters"), dict) else {}
    has_day_rw, turns = any(isinstance(day_rw.get(ds), dict) for ds in in_days), []
    for ds in in_days:
        day_st, day_tok, ts_d = max(0, _sint(d_steps.get(ds))), max(0, _sint(day_toks.get(ds))), _turn_ts_for_day(ds, meta_ts)
        sp_d, mt_d, dm_d = (day_msplits[ds] if isinstance(day_msplits.get(ds), dict) else {}), (day_mtoks[ds] if isinstance(day_mtoks.get(ds), dict) else {}), (dm_raw[ds] if isinstance(dm_raw.get(ds), dict) else {})
        m_rows: list[dict[str, Any]] = []
        for mk_r in sorted(set(sp_d) | set(mt_d) | set(dm_d)):
            sp = sp_d.get(mk_r); has_out = isinstance(sp, (list, tuple)) and len(sp) >= 3
            u_in, c_in = (max(0, _sint(sp[0])), max(0, _sint(sp[1]))) if isinstance(sp, (list, tuple)) and len(sp) >= 2 else (0, 0)
            out_t, mt_v, dm_st = (max(0, _sint(sp[2])) if has_out else 0), max(0, _sint(mt_d.get(mk_r))), max(0, _sint(dm_d.get(mk_r)))
            if (u_in + c_in + out_t) == 0 and mt_v > 0: u_in, c_in, out_t = split_estimated_tokens(mt_v); has_out = True
            if dm_st > 0 or (tok_m := max(mt_v, u_in + c_in + out_t)) > 0:
                m_rows.append({"mk": str(mk_r), "dm_st": dm_st, "u_in": u_in, "c_in": c_in, "out_t": out_t, "has_out": has_out, "tok": max(mt_v, u_in + c_in + out_t)})
        if not m_rows:
            u_i, c_i, out_i = split_estimated_tokens(day_tok) if day_tok > 0 else (0, 0, 0)
            day_turns = [{"date": ds, "ts": ts_d, "steps": day_st, "model_key": "", "in_tok": u_i + c_i, "cache_tok": c_i, "out_tok": out_i if day_tok > 0 else None, "tokens": day_tok, **_rw_payload(None)}]
        else:
            if sum(r["tok"] for r in m_rows) == 0 and day_tok > 0:
                for r, tk_s in zip(m_rows, _allocate_proportional(day_tok, [r["dm_st"] for r in m_rows])):
                    if tk_s > 0: r["u_in"], r["c_in"], r["out_t"] = split_estimated_tokens(tk_s); r["has_out"], r["tok"] = True, tk_s
            elif len(m_rows) == 1 and day_tok > m_rows[0]["tok"]:
                r0 = m_rows[0]
                du, dc, do = split_estimated_tokens(day_tok - (r0["u_in"] + r0["c_in"] + r0["out_t"]))
                r0["u_in"], r0["c_in"], r0["out_t"], r0["has_out"], r0["tok"] = r0["u_in"] + du, r0["c_in"] + dc, r0["out_t"] + do, True, day_tok
            dm_w = [r["dm_st"] for r in m_rows]
            st_alloc = _allocate_proportional(day_st, dm_w if sum(dm_w) > 0 else [r["tok"] for r in m_rows], [r["dm_st"] > 0 or r["tok"] > 0 for r in m_rows])
            day_turns = [{"date": ds, "ts": ts_d, "steps": st_m, "model_key": r["mk"], "in_tok": r["u_in"] + r["c_in"], "cache_tok": r["c_in"], "out_tok": r["out_t"] if r["has_out"] else None, "tokens": r["tok"], **_rw_payload(None)} for r, st_m in zip(m_rows, st_alloc) if st_m > 0 or r["tok"] > 0]
        if has_day_rw and isinstance(day_rw.get(ds), dict) and day_turns:
            day_turns[max(range(len(day_turns)), key=lambda i: (day_turns[i]["steps"], day_turns[i]["tokens"], -i))].update(_rw_payload(day_rw[ds]))
        turns.extend(day_turns)
    if turns and sum(t["tokens"] for t in turns) == 0 and isinstance(tb := cdata.get("token_breakdown"), (list, tuple)) and len(tb) >= 2:
        u_tb, c_tb, out_tb = max(0, _sint(tb[0])), max(0, _sint(tb[1])), max(0, _sint(tb[2])) if len(tb) >= 3 else 0
        if (u_tb + c_tb + out_tb) > 0 and (tw := [t["steps"] for t in turns]):
            for t, ui, ci, oi in zip(turns, _allocate_proportional(u_tb, tw), _allocate_proportional(c_tb, tw), _allocate_proportional(out_tb, tw)):
                t["in_tok"], t["cache_tok"], t["out_tok"], t["tokens"] = ui + ci, ci, (oi if len(tb) >= 3 else None), ui + ci + oi
    if turns and not has_day_rw and (rw_fb or _sint(cdata.get("surviving_edited_lines")) > 0):
        turns[max(range(len(turns)), key=lambda i: (turns[i]["steps"], turns[i]["tokens"], -i))].update(_rw_payload(rw_fb, cdata.get("surviving_edited_lines")))
    return turns


def _collect_window_runs(
    conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], *,
    s_iso: str, e_iso: str, now_ep: float, parent_model_map: dict[str, str],
    main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], model_labels: dict[str, str],
    projects_map: dict[str, dict[str, Any]] | None = None, target_pid: str = "",
) -> list[dict[str, Any]]:
    """Collect normalized run samples across subagent and main-chat conversations inside [s_iso, e_iso]."""
    from agy_nexus.stats_series import resolve_canonical_project
    runs: list[dict[str, Any]] = []
    pmap = projects_map or {}
    for cid, cdata in (conv_cache or {}).items():
        if not isinstance(cdata, dict):
            continue
        raw_meta = (db_convs or {}).get(cid)
        meta = raw_meta if isinstance(raw_meta, dict) else {}
        is_sub = bool(meta.get("is_subagent"))
        try:
            raw_role = str(meta.get("agent_name") or "subagent").strip() if is_sub else "swarm-orchestrator"
            role_key = (resolve_canonical_role(raw_role) or raw_role.lower() or "subagent") if is_sub else "swarm-orchestrator"
            root_cid = _resolve_root_cid(cid, db_convs or {}) if is_sub else cid
            raw_root = (db_convs or {}).get(root_cid)
            root_meta = raw_root if isinstance(raw_root, dict) else {}
            proj_meta = root_meta if (root_meta.get("project_id") or root_meta.get("workspace") or root_meta.get("workspace_path")) else meta
            if not proj_meta.get("workspace") and proj_meta.get("workspace_path"):
                proj_meta = {**proj_meta, "workspace": proj_meta.get("workspace_path")}
            pid, pname, _ = resolve_canonical_project(proj_meta, pmap)
            if target_pid and pid != target_pid:
                continue
            stitle = str(root_meta.get("title") or meta.get("title") or "").strip() or root_cid[:8]
            meta_ts = _fin(meta.get("last_updated_ts"), 0.0) or _parse_iso_ts(str(meta.get("last_modified") or ""), 0.0) or _fin(cdata.get("mtime"), 0.0)
            sub_turns = cdata.get("sub_turns")
            if isinstance(sub_turns, list) and sub_turns:
                turns = [t for t in sub_turns if isinstance(t, dict) and s_iso <= str(t.get("date") or "")[:10] <= e_iso]
            else:
                if not isinstance(d_steps := cdata.get("day_steps") or {}, dict):
                    continue
                if not (in_days := sorted(str(ds) for ds, st in d_steps.items() if s_iso <= str(ds) <= e_iso and _sint(st) > 0)):
                    continue
                turns = _build_synthetic_turns(cdata, in_days, d_steps, meta_ts, is_sub)
        except (TypeError, ValueError, OverflowError):
            continue
        for t in turns:
            try:
                if rec := _build_run_record(
                    t, role_key=role_key, raw_role=raw_role, cdata=cdata, meta_ts=meta_ts, root_cid=root_cid, now_ep=now_ep,
                    parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date,
                    agent_target_map=agent_target_map, model_labels=model_labels, is_subagent=is_sub,
                    pid=pid, pname=pname, stitle=stitle,
                ):
                    runs.append(rec)
            except (TypeError, ValueError, OverflowError):
                continue
    return runs


def _build_cohort_effort_rows(runs: list[dict[str, Any]], model_labels: dict[str, str], *, by_model: bool) -> list[dict[str, Any]]:
    """Build per-(role|model, effort) cohort rings excluding empty buckets."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for x in runs:
        if x["e"] in _EFFORT_LABELS: grouped.setdefault((x["m"] if by_model else x["r"], x["e"]), []).append(x)
    rows: list[dict[str, Any]] = []
    for (key, eff), items in grouped.items():
        coh = attach_horizons_to_cohort(_summarize_cohort(items), items)
        active_roles = [k for k, _ in sorted(Counter(x["r"] for x in items).items(), key=lambda kv: (-kv[1], kv[0]))]
        models = [k for k, _ in sorted(Counter(x["m"] for x in items).items(), key=lambda kv: (-kv[1], kv[0]))]
        lbl = f"{model_labels.get(key, key)} ({eff})" if by_model else f"{' '.join(w.capitalize() for w in key.split('-'))} ({eff})"
        head = {"model_key": key, "models": [key], "active_roles": active_roles} if by_model else {"role": key, "model_key": models[0], "active_roles": [key], "models": models}
        rows.append({"key": key, "label": lbl, "effort": eff, "effort_label": _EFFORT_LABELS[eff], "model_label": model_labels.get(head["model_key"], head["model_key"]), **(_deprecation_meta(head["model_key"]) if by_model else {"deprecated": False, "sunset_date": None}), **coh, **head})
    rows.sort(key=lambda r: (-r["runs"], r["key"], ("L", "M", "H").index(r["effort"])))
    return attach_share_pcts(rows, sum(_sint(r.get("runs_5h")) for r in rows), sum(_sint(r.get("runs_7d")) for r in rows))


def _build_effort_medians(sub_runs: list[dict[str, Any]], all_runs: list[dict[str, Any]], model_labels: dict[str, str]) -> dict[str, list[dict[str, Any]]]:
    """Build per-cohort L/M/H effort median rings for subagents and models."""
    return {"subagents": _build_cohort_effort_rows(sub_runs, model_labels, by_model=False), "models": _build_cohort_effort_rows(all_runs, model_labels, by_model=True)}


def _choose_bucket_size(s_iso: str, e_iso: str, step_hours: int | None = None, resolution: str = "") -> tuple[int, str]:
    """Choose time slice seconds and label from resolution, step_hours, or window span."""
    s_ep, e_ep = _parse_iso_ts(f"{str(s_iso or '')[:10]}T00:00:00Z", 0.0), _parse_iso_ts(f"{str(e_iso or '')[:10]}T00:00:00Z", 0.0)
    return resolve_scatter_bucket((int(round((e_ep - s_ep) / 86400.0)) + 1) if (s_ep > 0.0 and e_ep >= s_ep) else 30, step_hours, resolution)


def _bucket_scatter_runs(runs: list[dict[str, Any]], bucket_s: int, now_ep: float, model_labels: dict[str, str], *, by_model: bool = False) -> list[dict[str, Any]]:
    """Aggregate runs into continuous time-bucketed slices by (role|model, effort, time_bucket)."""
    return bucket_scatter_runs(runs, bucket_s, now_ep, model_labels, group_mode="model" if by_model else "role")


def _resolve_role_target_model(
    rk: str, dom_mk: str, agent_target_map: dict[str, str], specs_map: dict[str, Any],
) -> tuple[bool, str]:
    """Return (is_registered, primary_model_key) preferring active target model for canonical subagent roles."""
    if rk not in SUBAGENT_11_ROLES or rk not in CANONICAL_ROLE_SPECS:
        return False, dom_mk
    raw_tgt = str(agent_target_map.get(rk) or "").strip()
    if raw_tgt and raw_tgt.lower() != "inherit":
        cand_mk, tgt_ok = classify_model_key_status(raw_tgt, "")
        if raw_tgt in specs_map or tgt_ok:
            return True, cand_mk
    return True, str(CANONICAL_ROLE_SPECS[rk]["default_model_key"])


def build_speed_first_pass_payload(
    conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], *,
    s_iso: str, e_iso: str, now_ep: float, parent_model_map: dict[str, str] | None = None,
    main_mk: str = "hydrogen", main_switch_date: str = "", agent_target_map: dict[str, str] | None = None,
    short_labels: dict[str, str] | None = None, max_scatter_runs: int = DEFAULT_MAX_SCATTER_RUNS,
    step_hours: int | None = None, resolution: str = "",
    projects_map: dict[str, dict[str, Any]] | None = None, target_pid: str = "", p_hier: dict[str, Any] | None = None,
    bg_dir: Path | str | None = None, ledger: dict[str, Any] | None = None, live_cids: set[str] | frozenset[str] | None = None,
    agent_role_specs: dict[str, Any] | None = None, agy_config_dir: Path | None = None,
) -> dict[str, Any]:
    """Aggregate subagent, model, project & session speed, cache hit rate, first-pass clean %, survival %, and scatter slices."""
    from agy_nexus.speed_cost import attach_billing_cohorts, attach_run_costs
    from agy_nexus.speed_ledger import collect_archived_speed_runs, collect_orphaned_speed_runs
    specs_map = get_model_specs_map()
    model_labels = {mk: str(sp.get("label") or sp.get("short_label") or mk) for mk, sp in specs_map.items()}
    if short_labels:
        model_labels.update({k: str(v) for k, v in short_labels.items() if v})
    norm_target_pid = str(target_pid or "").strip()
    p_map, t_map = parent_model_map or {}, agent_target_map or {}
    all_runs = _collect_window_runs(
        conv_cache, db_convs, s_iso=s_iso, e_iso=e_iso, now_ep=now_ep,
        parent_model_map=p_map, main_mk=main_mk, main_switch_date=main_switch_date,
        agent_target_map=t_map, model_labels=model_labels, projects_map=projects_map, target_pid=norm_target_pid,
    )
    eff_live_cids = set(live_cids or ()) | set((conv_cache or {}).keys())
    if isinstance(ledger, dict) and ledger.get("conversations"):
        all_runs.extend(collect_archived_speed_runs(ledger, eff_live_cids, s_iso=s_iso, e_iso=e_iso, now_ep=now_ep, projects_map=projects_map, model_labels=model_labels, target_pid=norm_target_pid, bg_dir=bg_dir))
    all_runs.extend(collect_orphaned_speed_runs(
        db_convs, eff_live_cids, ledger, s_iso=s_iso, e_iso=e_iso, now_ep=now_ep,
        projects_map=projects_map, model_labels=model_labels, target_pid=norm_target_pid,
        parent_model_map=p_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=t_map, bg_dir=bg_dir,
    ))
    sub_runs = [x for x in all_runs if not x["_main"]]
    by_role_groups: dict[str, list[dict[str, Any]]] = {}
    by_model_groups: dict[str, list[dict[str, Any]]] = {}
    for x in sub_runs:
        by_role_groups.setdefault(x["r"], []).append(x)
    for x in all_runs:
        by_model_groups.setdefault(x["m"], []).append(x)

    def _valid_mk(mk: str) -> bool:
        m = str(mk or "").strip()
        return bool(m) and m.lower() not in _INVALID_MODEL_KEYS and m in model_labels

    by_role: list[dict[str, Any]] = []
    for rk, items in sorted(by_role_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        spec = CANONICAL_ROLE_SPECS.get(rk) or {}
        raw_m_cnt, e_cnt = Counter(str(x.get("m") or "").strip() for x in items), Counter(x["e"] for x in items if x["e"])
        m_cnt = {mk: cnt for mk, cnt in raw_m_cnt.items() if cnt > 0 and _valid_mk(mk)}
        dom_mk = sorted(m_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if m_cnt else sorted(raw_m_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        dom_eff = sorted(e_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if e_cnt else _resolve_step_effort("", str(spec.get("effort") or ""))
        is_reg, primary_mk = _resolve_role_target_model(rk, dom_mk, t_map, specs_map)
        extra_model_count = len(set(m_cnt) - ({primary_mk} if _valid_mk(primary_mk) else set()))
        primary_lbl = model_labels.get(primary_mk, primary_mk)
        by_role.append({
            "key": rk, "label": " ".join(w.capitalize() for w in rk.split("-")), "effort": dom_eff, "effort_label": _EFFORT_LABELS.get(dom_eff, ""),
            "is_registered": is_reg, "target_model_key": primary_mk, "target_model_label": primary_lbl, "dominant_model_key": dom_mk,
            "extra_model_count": extra_model_count, "model_key": primary_mk, "model_label": primary_lbl,
            "recent_models": [{"model_key": mk, "label": model_labels.get(mk, mk), "runs": cnt, "pct": round((cnt / len(items)) * 100.0, 1)} for mk, cnt in sorted(m_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:6]],
            "pool": str(spec.get("pool") or (specs_map.get(primary_mk) or {}).get("pool_key") or ""),
            "is_read_only": (rk in READONLY_CANONICAL_ROLES) or str(spec.get("tool_class") or "").upper().startswith("RO"),
            "deprecated": False, "sunset_date": None, **attach_horizons_to_cohort(_summarize_cohort(items), items),
        })
    attach_share_pcts(by_role, sum(_sint(r.get("runs_5h")) for r in by_role), sum(_sint(r.get("runs_7d")) for r in by_role))

    by_model: list[dict[str, Any]] = []
    for mk, items in sorted(by_model_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        r_cnt, e_cnt = Counter(x["r"] for x in items), Counter(x["e"] for x in items if x["e"])
        dom_eff = sorted(e_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if e_cnt else ""
        active_roles, ml = [rk for rk, _ in sorted(r_cnt.items(), key=lambda kv: (-kv[1], kv[0]))], model_labels.get(mk, mk)
        by_model.append({
            "key": mk, "label": ml, "effort": dom_eff, "effort_label": _EFFORT_LABELS.get(dom_eff, ""), "model_key": mk, "model_label": ml,
            "pool": str((specs_map.get(mk) or {}).get("pool_key") or ""),
            "is_read_only": (all(rk in READONLY_CANONICAL_ROLES for rk in active_roles) and all(x["eo"] == 0 and x["_gl"] == 0 for x in items)) if active_roles else False,
            "active_roles": active_roles, "active_roles_summary": ", ".join(active_roles[:3]) + (f" +{len(active_roles) - 3}" if len(active_roles) > 3 else ""),
            **_deprecation_meta(mk), **attach_horizons_to_cohort(_summarize_cohort(items), items),
        })
    attach_share_pcts(by_model, sum(_sint(r.get("runs_5h")) for r in by_model), sum(_sint(r.get("runs_7d")) for r in by_model))

    cost_meta = attach_run_costs(all_runs, bg_dir=bg_dir)
    bucket_s, bucket_lbl = _choose_bucket_size(s_iso, e_iso, step_hours, resolution=resolution)
    proj_sess = build_project_and_session_speed(all_runs, db_convs=db_convs, projects_map=projects_map, model_labels=model_labels, bucket_s=bucket_s, now_ep=now_ep, max_scatter_runs=max_scatter_runs, target_pid=norm_target_pid, p_hier=p_hier, include_legacy_slices=False)
    packed = pack_individual_scatter_runs(all_runs, max_scatter_runs=max_scatter_runs)
    effort_medians = {**_build_effort_medians(sub_runs, all_runs, model_labels), "projects": proj_sess["effort_medians_projects"], "sessions": proj_sess["effort_medians_sessions"]}
    payload = {
        "schema_version": 2, "window_start": s_iso, "window_end": e_iso, "generated_ts": int(round(_fin(now_ep, 0.0))),
        "total_runs": len(sub_runs), "model_total_runs": len(all_runs),
        "runs_5h": sum(1 for x in sub_runs if x["_age_s"] <= _WINDOW_5H_S), "runs_7d": sum(1 for x in sub_runs if x["_age_s"] <= _WINDOW_7D_S),
        "has_duration_data": any(x["_active_s"] > 0.0 for x in all_runs), "has_survival_data": any(not x["sf"] for x in all_runs),
        "has_cache_data": any(x["_in"] > 0 for x in all_runs), "has_token_data": any(_sint(x.get("_tok")) > 0 for x in all_runs),
        "has_cost_data": cost_meta["has_cost_data"], "total_cost_usd": cost_meta["total_cost_usd"], "total_cache_saved_usd": cost_meta["total_cache_saved_usd"],
        "deprecated_model_count": sum(1 for r in by_model if r["deprecated"]), "deprecated_role_count": sum(1 for r in by_role if r["deprecated"]),
        "bucket_seconds": bucket_s, "bucket_label": bucket_lbl, "by_role": by_role, "by_model": by_model,
        "by_project": proj_sess["by_project"], "by_session": proj_sess["by_session"], "effort_medians": effort_medians,
        **packed, "runs": [], "model_runs": [], "project_runs": [], "session_runs": [],
    }
    from agy_nexus.task_size_telemetry import attach_task_size_summary
    attach_billing_cohorts(payload, sub_runs, all_runs)
    attach_task_size_summary(payload, sub_runs, all_runs, model_labels=model_labels, db_convs=db_convs, agent_role_specs=agent_role_specs, agy_config_dir=agy_config_dir, is_single_project=bool(norm_target_pid))
    return payload

def reconcile_subagent_model_badges(bundle: dict[str, Any]) -> dict[str, Any]:
    """Reconcile extra_model_count across subagent_list and speed_first_pass.by_role without inventing fake models."""
    if not isinstance(bundle, dict): return bundle
    specs_map = get_model_specs_map()
    is_valid = lambda mk: bool(m := str(mk or "").strip()) and m.lower() not in _INVALID_MODEL_KEYS and m in specs_map
    canon = lambda r: (resolve_canonical_role(s) or s.lower()) if (s := str(r or "").strip()) else ""
    sfp = bundle.get("speed_first_pass") if isinstance(bundle.get("speed_first_pass"), dict) else {}
    br_by_rk, br_keys = {}, {}
    for row in (sfp.get("by_role") if isinstance(sfp.get("by_role"), list) else []):
        if not isinstance(row, dict) or not (rk := canon(row.get("key") or row.get("role"))): continue
        prim = str(row.get("target_model_key") or row.get("model_key") or row.get("dominant_model_key") or "").strip()
        if isinstance(rm_list := row.get("recent_models"), list):
            row["recent_models"] = [m for m in rm_list if isinstance(m, dict) and _sint(m.get("runs")) > 0 and is_valid(m.get("model_key"))]
            br_keys[rk] = {str(m["model_key"]).strip() for m in row["recent_models"]}
            row["extra_model_count"] = len(br_keys[rk] - ({prim} if is_valid(prim) else set()))
        else: row["extra_model_count"] = max(0, _sint(row.get("extra_model_count")))
        br_by_rk[rk] = row
    for s_row in (bundle.get("subagent_list") if isinstance(bundle.get("subagent_list"), list) else []):
        if not isinstance(s_row, dict) or not (rk := canon(s_row.get("role") or s_row.get("key"))): continue
        if isinstance(rm_dict := s_row.get("recent_models"), dict):
            for wl in rm_dict.values():
                if isinstance(wl, list): wl[:] = [m for m in wl if isinstance(m, dict) and (_sint(m.get("steps")) > 0 or _sint(m.get("runs")) > 0) and is_valid(m.get("model_key") or m.get("key"))]
        s_has_sh, s_keys = isinstance(s_row.get("actual_model_shares"), list), set()
        if s_has_sh:
            s_row["actual_model_shares"] = [sh for sh in s_row["actual_model_shares"] if isinstance(sh, dict) and _sint(sh.get("steps")) > 0 and is_valid(sh.get("key"))]
            s_keys = {str(sh["key"]).strip() for sh in s_row["actual_model_shares"]}
        s_prim = str(s_row.get("target_model_key") or s_row.get("model_key") or s_row.get("dominant_model_key") or "").strip()
        if (br_row := br_by_rk.get(rk)) is not None:
            eff_prim = str(br_row.get("target_model_key") or br_row.get("model_key") or br_row.get("dominant_model_key") or "").strip() or s_prim
            s_row["extra_model_count"] = br_row["extra_model_count"] = len((br_keys.get(rk, set()) | s_keys) - ({eff_prim} if is_valid(eff_prim) else set())) if (rk in br_keys or s_has_sh) else max(0, _sint(br_row.get("extra_model_count")))
        elif s_has_sh: s_row["extra_model_count"] = len(s_keys - ({s_prim} if is_valid(s_prim) else set()))
        else: s_row["extra_model_count"] = max(0, _sint(s_row.get("extra_model_count")))
    return bundle
