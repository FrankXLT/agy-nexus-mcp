#!/usr/bin/env python3
"""
agy_nexus.stats_aggregator — Live Conversation, Orphaned Subagent & Archived Cost Ledger Aggregation Helpers.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from agy_nexus.cost_ledger import collect_archived_ledger_totals, compute_cache_savings_micros
from agy_nexus.hygiene import resolve_package_resource_dir
from agy_nexus.inventory import parse_markdown_frontmatter
from agy_nexus.media_discovery import parse_iso_epoch
from agy_nexus.model_pricing import classify_model_key, classify_model_key_status, compute_step_cost_micros, get_canonical_model_keys, split_estimated_tokens
from agy_nexus.stats_budget_views import READONLY_SUBAGENT_ROLES, empty_rework_counters, extract_window_rework, is_read_only_agent_frontmatter, merge_rework_into
from agy_nexus.stats_metrics import fold_subagent_run_sample, init_subagent_role_record, merge_subagent_role_stats, slot_key_epoch
from agy_nexus.stats_series import resolve_root_conversation, resolve_subagent_model
from agy_nexus.telemetry_scanner import DISPLAY_TZ, normalize_workspace_name, to_1h_slot


def load_db_conversations(db_file: Path) -> dict[str, dict[str, Any]]:
    """Read conversation_summaries SQLite table safely and propagate parent workspaces."""
    from agy_nexus.sessions import pick_primary_workspace_uri

    db_convs: dict[str, dict[str, Any]] = {}
    if not db_file.exists(): return db_convs
    try:
        conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True, timeout=3.0)
        try:
            conn.row_factory = sqlite3.Row
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(conversation_summaries)").fetchall()}
            proj_col = ", project_id" if "project_id" in cols else ""
            agent_col = ", agent_name" if "agent_name" in cols else ""
            killed_col = ", killed" if "killed" in cols else ""
            rows = conn.execute(f"SELECT conversation_id, title, step_count, last_modified_time, workspace_uris, status, parent_conversation_id{agent_col}{proj_col}{killed_col} FROM conversation_summaries").fetchall()
        finally:
            conn.close()
        for r in rows:
            cid, pid = str(r["conversation_id"]), str(r["parent_conversation_id"] or "")
            agent_name = str(r["agent_name"] or "").strip() if "agent_name" in cols else ""
            uris = json.loads(r["workspace_uris"] or "[]") if isinstance(r["workspace_uris"], str) and r["workspace_uris"].startswith("[") else []
            title_str = str(r["title"] or cid[:8])
            db_convs[cid] = {
                "title": title_str, "step_count": int(r["step_count"] or 0), "last_modified": str(r["last_modified_time"] or ""),
                "workspace": pick_primary_workspace_uri(uris, title_str), "status": str(r["status"] or "IDLE"),
                "is_subagent": bool(pid), "parent_id": pid, "agent_name": agent_name or "subagent",
                "project_id": str(r["project_id"] or "") if "project_id" in cols else "", "killed": bool(r["killed"]) if "killed" in cols else False,
            }
        for info in db_convs.values():
            if p_obj := db_convs.get(info["parent_id"]):
                if p_obj.get("workspace"): info["workspace"] = p_obj["workspace"]
                if p_obj.get("project_id") and not info.get("project_id"): info["project_id"] = p_obj["project_id"]
    except Exception:
        pass
    return db_convs


_SUNSET_MODEL_KEYS = frozenset({"argon", "flash_3_8", "gpt_oss_120b"})


def _is_sunset_override(fm: dict[str, Any], stem: str) -> bool:
    tgt, raw_m = str(fm.get("targetModel") or "").strip(), str(fm.get("model") or "").strip().lower()
    if tgt: return any(classify_model_key(p.strip(), stem) in _SUNSET_MODEL_KEYS for p in tgt.split("/") if p.strip())
    if raw_m == "inherit": return False
    return classify_model_key(raw_m or stem, stem) in _SUNSET_MODEL_KEYS


def _iter_agent_frontmatter(agy_config_dir: Path) -> list[tuple[str, str, dict[str, Any]]]:
    by_role, repo_roles = {}, set()
    repo_agents, user_agents = resolve_package_resource_dir("agents", __file__), agy_config_dir / "agents"
    for is_user, root in ((False, repo_agents), (True, user_agents)):
        if not root.is_dir() or (is_user and repo_agents.is_dir() and root.resolve() == repo_agents.resolve()): continue
        for md_path in sorted(root.glob("*.md")):
            if md_path.name.lower() == "readme.md": continue
            try: fm, _ = parse_markdown_frontmatter(md_path.read_text(encoding="utf-8", errors="replace"))
            except OSError: continue
            stem, f_stem = str(fm.get("name") or md_path.stem).strip().lower(), md_path.stem.lower()
            if is_user and (f_stem in repo_roles or stem in repo_roles) and _is_sunset_override(fm, stem): continue
            by_role[f_stem] = (stem, f_stem, fm)
            if not is_user: repo_roles.update((f_stem, stem))
    return list(by_role.values())


def _resolve_sub_conv_model(
    cdata: dict[str, Any], agent_role: str, root_cid: str, parent_model_map: dict[str, str],
    main_mk: str, main_switch_date: str, day_or_slot: str, agent_target_map: dict[str, str],
) -> tuple[str, bool]:
    day_s, jm = (day_or_slot or "")[:10], str(cdata.get("job_model") or "").strip().lower()
    if jm in ("flash", "flash_lite"): return ("hydrogen" if day_s >= "2026-12-01" else "flash_3_8"), False
    if jm == "pro": return ("carbon" if day_s >= "2026-12-01" else "argon"), False
    if jm and jm not in ("auto", "default", "inherit", "none", "null"):
        mk, ok = classify_model_key_status(jm, agent_role)
        if ok: return mk, False
    smk, is_inh = resolve_subagent_model(agent_role, root_cid, parent_model_map, main_mk, main_switch_date, day_or_slot, agent_target_map)
    r_low = (agent_role or "").strip().lower()
    if day_s >= "2026-12-01" and smk == "flash_3_8" and "3.8" not in r_low and "3.6" not in r_low: return "hydrogen", False
    return smk, is_inh


def load_agent_target_map(agy_config_dir: Path) -> dict[str, str]:
    """Map subagent names from tracked agents/*.md and user AGY_CONFIG_DIR/agents/*.md to model keys."""
    out: dict[str, str] = {}
    for stem, file_stem, fm in _iter_agent_frontmatter(agy_config_dir):
        raw_m = str(fm.get("model") or "").strip().lower()
        tgt = str(fm.get("targetModel") or "").strip()
        val = "inherit" if raw_m == "inherit" else classify_model_key(tgt if (tgt and "/" not in tgt) else (raw_m or stem), stem)
        out[stem] = out[file_stem] = val
    return out


def load_agent_role_specs(agy_config_dir: Path) -> dict[str, dict[str, Any]]:
    """Parse both intended targetModel(s) and YAML runtime model mode for intended-vs-actual adjudication."""
    from agy_nexus.model_pricing import get_model_specs_map

    short_map = {k: str(v.get("short_label") or k) for k, v in get_model_specs_map().items()}
    out: dict[str, dict[str, Any]] = {}
    for stem, file_stem, fm in _iter_agent_frontmatter(agy_config_dir):
        raw_m, tgt = str(fm.get("model") or "").strip().lower(), str(fm.get("targetModel") or "").strip()
        parts = [p.strip() for p in tgt.split("/") if p.strip()] if tgt else []
        keys = [classify_model_key(p, stem) for p in parts] if parts else ([] if raw_m == "inherit" else [classify_model_key(raw_m or stem, stem)])
        uniq_keys = list(dict.fromkeys(keys))
        raw_main, raw_sub = fm.get("mainAgent"), fm.get("subagent")
        is_main = raw_main if isinstance(raw_main, bool) else str(raw_main or "").strip().lower() in ("true", "1", "yes")
        sub_ok = raw_sub if isinstance(raw_sub, bool) else str(raw_sub or "").strip().lower() not in ("false", "0", "no")
        is_ro = is_read_only_agent_frontmatter(stem, fm)
        out[stem] = out[file_stem] = {
            "yaml_model": raw_m, "is_inherit": raw_m == "inherit", "intended_model_keys": uniq_keys,
            "intended_model_key": (uniq_keys[0] if uniq_keys else ""),
            "intended_model_label": (" / ".join(short_map.get(k, k) for k in uniq_keys) if uniq_keys else ""),
            "is_main_agent": is_main, "is_subagent": (not is_main) and sub_ok, "is_read_only": is_ro,
        }
    return out


def init_agg_state() -> dict[str, Any]:
    """Initialize 8-model aggregation accumulators for live, orphaned, archived & unmapped usage."""
    m_keys = get_canonical_model_keys()
    return {
        "subagent_roles": {}, "role_model_votes": {}, "role_inherited": {}, "unmapped_models": {},
        "model_totals": {mk: 0 for mk in m_keys}, "model_tokens": {mk: 0 for mk in m_keys},
        "model_cost": {mk: 0 for mk in m_keys}, "model_fore": {mk: 0 for mk in m_keys}, "tok_split": [0, 0, 0],
        "model_tok_splits": {mk: [0, 0, 0] for mk in m_keys}, "model_cache_savings": {mk: 0 for mk in m_keys},
        "daily_steps": {}, "daily_tools": {}, "daily_tokens": {}, "daily_cost": {}, "daily_sessions": {},
        "s1_tot_steps": {}, "s1_tot_toks": {}, "s1_tot_cost": {}, "ws_map": {},
        "s1_mod_steps": {mk: {} for mk in m_keys}, "s1_mod_toks": {mk: {} for mk in m_keys}, "s1_mod_cost": {mk: {} for mk in m_keys},
        "s1_sub_steps": {}, "s1_sub_toks": {}, "s1_sub_cost": {}, "s1_ws_steps": {}, "root_sess_stats": {}, "archived_projects": {},
        "active_parent_convs": 0, "win_touched_files": 0, "win_diff_lines": 0, "window_steps": 0, "window_tools": 0,
        "rework_counters": empty_rework_counters(), "rework_summary": empty_rework_counters(),
        "surviving_edited_lines": 0, "has_survival_data": False, "_edited_file_hashes": set(),
    }


def _fold_slot_metrics(
    agg: dict[str, Any], cdata: dict[str, Any], r_stat: dict[str, Any], *, s_iso: str, e_iso: str, is_sub: bool, agent_role: str,
    root_cid: str, ws_name: str, parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], bg_dir: Path,
) -> None:
    s1_st_src, s1_tk_src = cdata.get("slot_1h_steps") or cdata.get("slot_steps") or {}, cdata.get("slot_1h_tokens") or {}
    s1_cs_src, s1_ps_src = cdata.get("slot_1h_cost_micros") or {}, cdata.get("slot_1h_planner_splits") or {}
    has_cost_slots = "slot_1h_cost_micros" in cdata
    est_base_mk = classify_model_key(str(cdata.get("last_conv_model") or main_mk or "hydrogen"))
    exp_days = cdata.get("explicit_day_models") or {}
    s1_mods, s1_mtoks, s1_mc_src = cdata.get("slot_1h_models") or {}, cdata.get("slot_1h_model_tokens") or {}, cdata.get("slot_1h_model_cost_micros") or {}
    exp_day_keys: dict[str, set[str]] = {
        ds_k: {classify_model_key(k) for k, v in em.items() if int(v) > 0}
        for ds_k, em in exp_days.items() if is_sub and isinstance(em, dict) and em
    } if isinstance(exp_days, dict) else {}

    for sl_k, sl_cnt in s1_st_src.items():
        if not (s_iso <= sl_k[:10] <= e_iso):
            continue
        agg["s1_tot_steps"][sl_k] = agg["s1_tot_steps"].get(sl_k, 0) + sl_cnt
        agg["s1_ws_steps"].setdefault(ws_name, {})[sl_k] = agg["s1_ws_steps"].get(ws_name, {}).get(sl_k, 0) + sl_cnt
        r_stat["s1_steps"][sl_k] = r_stat["s1_steps"].get(sl_k, 0) + sl_cnt
        if is_sub:
            agg["s1_sub_steps"].setdefault(agent_role, {})[sl_k] = agg["s1_sub_steps"].get(agent_role, {}).get(sl_k, 0) + sl_cnt
            smk = _resolve_sub_conv_model(cdata, agent_role, root_cid, parent_model_map, main_mk, main_switch_date, sl_k, agent_target_map)[0]
            ek, m_sl = exp_day_keys.get(sl_k[:10]), s1_mods.get(sl_k)
            if ek and isinstance(m_sl, dict) and m_sl:
                for mk_r, mv in m_sl.items():
                    dst_mk = mk_n if (mk_n := classify_model_key(mk_r)) in ek else smk
                    agg["s1_mod_steps"].setdefault(dst_mk, {})[sl_k] = agg["s1_mod_steps"].get(dst_mk, {}).get(sl_k, 0) + int(mv)
            else:
                agg["s1_mod_steps"].setdefault(smk, {})[sl_k] = agg["s1_mod_steps"].get(smk, {}).get(sl_k, 0) + sl_cnt

    for sl_k, sl_tk in s1_tk_src.items():
        if not (s_iso <= sl_k[:10] <= e_iso):
            continue
        sl_tk_i = int(sl_tk)
        agg["s1_tot_toks"][sl_k], r_stat["s1_toks"][sl_k] = agg["s1_tot_toks"].get(sl_k, 0) + sl_tk_i, r_stat["s1_toks"].get(sl_k, 0) + sl_tk_i
        if is_sub:
            smk = _resolve_sub_conv_model(cdata, agent_role, root_cid, parent_model_map, main_mk, main_switch_date, sl_k, agent_target_map)[0]
            agg["s1_sub_toks"].setdefault(agent_role, {})[sl_k] = agg["s1_sub_toks"].get(agent_role, {}).get(sl_k, 0) + sl_tk_i
            ek, mt_sl, mc_sl = exp_day_keys.get(sl_k[:10]), s1_mtoks.get(sl_k), s1_mc_src.get(sl_k)
            if ek and isinstance(mt_sl, dict) and mt_sl:
                sl_cs = 0
                for mk_r, mtv in mt_sl.items():
                    mk_n, mtv_i = classify_model_key(mk_r), int(mtv)
                    dst_mk = mk_n if mk_n in ek else smk
                    c_add = int(mc_sl[mk_r]) if (dst_mk == mk_n and isinstance(mc_sl, dict) and mk_r in mc_sl) else compute_step_cost_micros(dst_mk, sl_k[:10], *split_estimated_tokens(mtv_i), bg_dir=bg_dir)
                    agg["s1_mod_toks"].setdefault(dst_mk, {})[sl_k] = agg["s1_mod_toks"].get(dst_mk, {}).get(sl_k, 0) + mtv_i
                    agg["s1_mod_cost"].setdefault(dst_mk, {})[sl_k] = agg["s1_mod_cost"].get(dst_mk, {}).get(sl_k, 0) + c_add
                    sl_cs += c_add
            else:
                agg["s1_mod_toks"].setdefault(smk, {})[sl_k] = agg["s1_mod_toks"].get(smk, {}).get(sl_k, 0) + sl_tk_i
                ps_row = s1_ps_src.get(sl_k)
                if has_cost_slots and smk == est_base_mk: sl_cs = int(s1_cs_src.get(sl_k, 0))
                elif isinstance(ps_row, list) and len(ps_row) == 3: sl_cs = compute_step_cost_micros(smk, sl_k[:10], int(ps_row[0]), int(ps_row[1]), int(ps_row[2]), bg_dir=bg_dir)
                else: sl_cs = 0 if has_cost_slots else compute_step_cost_micros(smk, sl_k[:10], *split_estimated_tokens(sl_tk_i), bg_dir=bg_dir)
                agg["s1_mod_cost"].setdefault(smk, {})[sl_k] = agg["s1_mod_cost"].get(smk, {}).get(sl_k, 0) + sl_cs
            agg["s1_sub_cost"].setdefault(agent_role, {})[sl_k] = agg["s1_sub_cost"].get(agent_role, {}).get(sl_k, 0) + sl_cs
        else:
            sl_cs = int(s1_cs_src[sl_k]) if has_cost_slots else compute_step_cost_micros(est_base_mk, sl_k[:10], *split_estimated_tokens(sl_tk_i), bg_dir=bg_dir)
        agg["s1_tot_cost"][sl_k], r_stat["s1_cost"][sl_k] = agg["s1_tot_cost"].get(sl_k, 0) + sl_cs, r_stat["s1_cost"].get(sl_k, 0) + sl_cs

    if not is_sub:
        for sl_k, m_dict in s1_mods.items():
            if s_iso <= sl_k[:10] <= e_iso and isinstance(m_dict, dict):
                for mk_r, mv in m_dict.items():
                    agg["s1_mod_steps"].setdefault(classify_model_key(mk_r), {})[sl_k] = agg["s1_mod_steps"].get(classify_model_key(mk_r), {}).get(sl_k, 0) + int(mv)
        for sl_k, mt_dict in s1_mtoks.items():
            if s_iso <= sl_k[:10] <= e_iso and isinstance(mt_dict, dict):
                slot_c = s1_mc_src.get(sl_k) if isinstance(s1_mc_src, dict) else None
                for mk_r, mtv in mt_dict.items():
                    mk, mtv_i = classify_model_key(mk_r), int(mtv)
                    c_add = int(slot_c[mk_r]) if (isinstance(slot_c, dict) and mk_r in slot_c) else compute_step_cost_micros(mk, sl_k[:10], *split_estimated_tokens(mtv_i), bg_dir=bg_dir)
                    agg["s1_mod_toks"].setdefault(mk, {})[sl_k] = agg["s1_mod_toks"].get(mk, {}).get(sl_k, 0) + mtv_i
                    agg["s1_mod_cost"].setdefault(mk, {})[sl_k] = agg["s1_mod_cost"].get(mk, {}).get(sl_k, 0) + c_add


def _extract_day_split(sp: Any, tok_count: int) -> tuple[int, int, int]:
    """Return non-negative (uncached_in, cached_in, output) from explicit split or fallback estimate."""
    if isinstance(sp, (list, tuple)) and len(sp) == 3:
        u_in, c_in, out_t = max(0, int(sp[0] or 0)), max(0, int(sp[1] or 0)), max(0, int(sp[2] or 0))
        if (u_in + c_in + out_t) > 0 or tok_count <= 0:
            return u_in, c_in, out_t
    return split_estimated_tokens(tok_count)


def _sess_model_row(r_stat: dict[str, Any], mk: str) -> dict[str, int]:
    return r_stat["model_splits"].setdefault(mk, {"steps": 0, "tokens": 0, "uncached_in": 0, "cached_in": 0, "output": 0, "cost_micros": 0, "cache_savings_micros": 0})


def _add_model_split_usage(
    agg: dict[str, Any], r_stat: dict[str, Any], mk: str, date_iso: str,
    tokens: int, u_in: int, c_in: int, out_t: int, cost_micros: int,
    *, steps: int = 0, bg_dir: Path | None = None,
) -> None:
    """Fold per-model token splits, costs, and cache savings into agg and parent root_sess_stats."""
    cs_sav = compute_cache_savings_micros(mk, date_iso, c_in, bg_dir=bg_dir)
    for sp_dst in (agg["tok_split"], agg["model_tok_splits"].setdefault(mk, [0, 0, 0]), r_stat["tok_split"]):
        sp_dst[0], sp_dst[1], sp_dst[2] = sp_dst[0] + u_in, sp_dst[1] + c_in, sp_dst[2] + out_t
    agg["model_cache_savings"][mk] = agg["model_cache_savings"].get(mk, 0) + cs_sav
    r_stat["cache_savings_micros"] += cs_sav
    if cost_micros:
        r_stat["model_cost_micros"][mk] = r_stat["model_cost_micros"].get(mk, 0) + cost_micros
    ms_row = _sess_model_row(r_stat, mk)
    ms_row["steps"], ms_row["tokens"], ms_row["uncached_in"] = ms_row["steps"] + steps, ms_row["tokens"] + tokens, ms_row["uncached_in"] + u_in
    ms_row["cached_in"], ms_row["output"], ms_row["cost_micros"], ms_row["cache_savings_micros"] = ms_row["cached_in"] + c_in, ms_row["output"] + out_t, ms_row["cost_micros"] + cost_micros, ms_row["cache_savings_micros"] + cs_sav


def _fold_day_models_and_cost(
    agg: dict[str, Any], cdata: dict[str, Any], *, s_iso: str, e_iso: str, is_sub: bool, agent_role: str, root_cid: str,
    parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], bg_dir: Path, r_stat: dict[str, Any] | None = None,
) -> int:
    r_dst = r_stat if r_stat is not None else _ensure_root_sess_stat(agg, root_cid)
    has_day_cost = "day_cost_micros" in cdata
    dc_days, df_days, dsp_days = cdata.get("day_model_cost_micros") or {}, cdata.get("day_model_forecast_micros") or {}, cdata.get("day_model_token_splits") or {}
    if has_day_cost and not is_sub:
        for ds, dc in (cdata.get("day_cost_micros") or {}).items(): agg["daily_cost"][ds] = agg["daily_cost"].get(ds, 0) + int(dc)
    elif is_sub:
        for ds, dtk_map in (cdata.get("day_model_tokens") or {}).items():
            if not (s_iso <= ds <= e_iso) and isinstance(dtk_map, dict):
                smk_o = _resolve_sub_conv_model(cdata, agent_role, root_cid, parent_model_map, main_mk, main_switch_date, ds, agent_target_map)[0]
                dc_o, dsp_o = dc_days.get(ds) or {}, dsp_days.get(ds) or {}
                for mk_r, mtok in dtk_map.items():
                    u_in, c_in, out_t = _extract_day_split(dsp_o.get(mk_r), max(0, int(mtok or 0)))
                    mc_o = int(dc_o[mk_r]) if (classify_model_key(mk_r) == smk_o and mk_r in dc_o) else compute_step_cost_micros(smk_o, ds, u_in, c_in, out_t, bg_dir=bg_dir)
                    agg["daily_cost"][ds] = agg["daily_cost"].get(ds, 0) + mc_o

    exp_days = cdata.get("explicit_day_models") or {}
    for ds, dm_map in (cdata.get("day_models") or {}).items():
        if not (s_iso <= ds <= e_iso and isinstance(dm_map, dict)): continue
        if is_sub:
            smk, is_inh = _resolve_sub_conv_model(cdata, agent_role, root_cid, parent_model_map, main_mk, main_switch_date, ds, agent_target_map)
            exp_m = exp_days.get(ds) if isinstance(exp_days, dict) else None
            votes_dst, exp_cnt = agg["role_model_votes"].setdefault(agent_role, {}), 0
            if isinstance(exp_m, dict) and exp_m:
                for mk_r, mv in exp_m.items():
                    mk, mv_i = classify_model_key(mk_r), max(0, int(mv or 0))
                    agg["model_totals"][mk], votes_dst[mk] = agg["model_totals"].get(mk, 0) + mv_i, votes_dst.get(mk, 0) + mv_i
                    _sess_model_row(r_dst, mk)["steps"] += mv_i
                    exp_cnt += mv_i
            rem_cnt = max(0, sum(int(v) for v in dm_map.values()) - exp_cnt)
            if rem_cnt > 0:
                agg["model_totals"][smk], votes_dst[smk] = agg["model_totals"].get(smk, 0) + rem_cnt, votes_dst.get(smk, 0) + rem_cnt
                _sess_model_row(r_dst, smk)["steps"] += rem_cnt
                if is_inh: agg["role_inherited"][agent_role] = True
        else:
            for mk_r, mv in dm_map.items():
                mk, mv_i = classify_model_key(mk_r), max(0, int(mv or 0))
                agg["model_totals"][mk] = agg["model_totals"].get(mk, 0) + mv_i
                _sess_model_row(r_dst, mk)["steps"] += mv_i

    win_cost, covered_days = 0, set()
    for ds, dtk_map in (cdata.get("day_model_tokens") or {}).items():
        if not (s_iso <= ds <= e_iso and isinstance(dtk_map, dict)): continue
        exp_m = exp_days.get(ds) if (is_sub and isinstance(exp_days, dict)) else None
        exp_keys = {classify_model_key(k) for k, v in exp_m.items() if int(v) > 0} if isinstance(exp_m, dict) and exp_m else set()
        smk = _resolve_sub_conv_model(cdata, agent_role, root_cid, parent_model_map, main_mk, main_switch_date, ds, agent_target_map)[0] if is_sub else ""
        dc_map, df_map, dsp_map = dc_days.get(ds) or {}, df_days.get(ds) or {}, dsp_days.get(ds) or {}
        for mk_r, mtok in dtk_map.items():
            covered_days.add(ds)
            mk_raw_c = classify_model_key(mk_r)
            mk_c, mtok_i = (mk_raw_c if (not is_sub or mk_raw_c in exp_keys) else smk), max(0, int(mtok or 0))
            agg["model_tokens"][mk_c] = agg["model_tokens"].get(mk_c, 0) + mtok_i
            u_in, c_in, out_t = _extract_day_split(dsp_map.get(mk_r), mtok_i)
            same_mk = (not is_sub) or (mk_raw_c == mk_c)
            mc_v = int(dc_map[mk_r]) if (same_mk and mk_r in dc_map) else compute_step_cost_micros(mk_c, ds, u_in, c_in, out_t, bg_dir=bg_dir)
            mf_v = int(df_map[mk_r]) if (same_mk and mk_r in df_map) else compute_step_cost_micros(mk_c, ds, u_in, c_in, out_t, forecast=True, bg_dir=bg_dir)
            agg["model_cost"][mk_c], agg["model_fore"][mk_c] = agg["model_cost"].get(mk_c, 0) + mc_v, agg["model_fore"].get(mk_c, 0) + mf_v
            _add_model_split_usage(agg, r_dst, mk_c, ds, mtok_i, u_in, c_in, out_t, mc_v, bg_dir=bg_dir)
            win_cost += mc_v
            if not has_day_cost or is_sub: agg["daily_cost"][ds] = agg["daily_cost"].get(ds, 0) + mc_v
    for ds, raw_dtok in (cdata.get("day_tokens") or {}).items():
        if not (s_iso <= ds <= e_iso) or ds in covered_days or (day_toks := max(0, int(raw_dtok or 0))) <= 0: continue
        dm_d = (cdata.get("day_models") or {}).get(ds)
        mk_fb = _resolve_sub_conv_model(cdata, agent_role, root_cid, parent_model_map, main_mk, main_switch_date, ds, agent_target_map)[0] if is_sub else (
            classify_model_key(max(dm_d.items(), key=lambda kv: int(kv[1] or 0))[0]) if isinstance(dm_d, dict) and dm_d else classify_model_key(str(cdata.get("last_conv_model") or main_mk or "hydrogen"))
        )
        u_in, c_in, out_t = split_estimated_tokens(day_toks)
        mc_v = max(0, int((cdata.get("day_cost_micros") or {}).get(ds) or 0)) if (has_day_cost and not is_sub and ds in (cdata.get("day_cost_micros") or {})) else compute_step_cost_micros(mk_fb, ds, u_in, c_in, out_t, bg_dir=bg_dir)
        mf_v = compute_step_cost_micros(mk_fb, ds, u_in, c_in, out_t, forecast=True, bg_dir=bg_dir)
        agg["model_tokens"][mk_fb], agg["model_cost"][mk_fb], agg["model_fore"][mk_fb] = agg["model_tokens"].get(mk_fb, 0) + day_toks, agg["model_cost"].get(mk_fb, 0) + mc_v, agg["model_fore"].get(mk_fb, 0) + mf_v
        if not has_day_cost or is_sub: agg["daily_cost"][ds] = agg["daily_cost"].get(ds, 0) + mc_v
        _add_model_split_usage(agg, r_dst, mk_fb, ds, day_toks, u_in, c_in, out_t, mc_v, bg_dir=bg_dir)
        win_cost += mc_v
    return win_cost


def _ensure_root_sess_stat(agg: dict[str, Any], root_cid: str) -> dict[str, Any]:
    return agg["root_sess_stats"].setdefault(root_cid, {
        "win_steps": 0, "win_tools": 0, "win_tokens": 0, "win_cost_micros": 0, "win_touched_files": 0, "win_diff_lines": 0,
        "sub_runs": 0, "s1_steps": {}, "s1_toks": {}, "s1_cost": {}, "rework_counters": empty_rework_counters(), "surviving_edited_lines": 0,
        "has_survival_data": False, "_edited_file_hashes": set(), "tok_split": [0, 0, 0], "cache_savings_micros": 0, "model_splits": {}, "model_cost_micros": {},
    })


def fold_live_conversations(
    agg: dict[str, Any], conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], *,
    s_iso: str, e_iso: str, parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], bg_dir: Path,
) -> None:
    """Fold cached/scanned live conversations into daily, 1h slot, model, rework, and workspace accumulators."""
    from agy_nexus.catalog_report import fold_unmapped_models

    for cid, cdata in conv_cache.items():
        fold_unmapped_models(agg["unmapped_models"], cdata.get("unmapped_models"), s_iso, e_iso)
        meta = db_convs.get(cid, {})
        is_sub, agent_role = bool(meta.get("is_subagent")), str(meta.get("agent_name") or "subagent")
        root_cid = resolve_root_conversation(cid, db_convs) if is_sub else cid
        root_meta = db_convs.get(root_cid, meta)
        ws_name = normalize_workspace_name(root_meta.get("workspace") or meta.get("workspace") or "") or "unassigned"
        win_steps, win_toks = 0, 0
        for ds, cnt in (cdata.get("day_steps") or {}).items():
            agg["daily_steps"][ds] = agg["daily_steps"].get(ds, 0) + cnt
            agg["daily_sessions"].setdefault(ds, set()).add(root_cid)
            if s_iso <= ds <= e_iso: win_steps += cnt
        for ds, tok_c in (cdata.get("day_tokens") or {}).items():
            agg["daily_tokens"][ds] = agg["daily_tokens"].get(ds, 0) + tok_c
            if s_iso <= ds <= e_iso: win_toks += tok_c
        for ds, tcnt in (cdata.get("day_tools") or {}).items(): agg["daily_tools"][ds] = agg["daily_tools"].get(ds, 0) + tcnt
        win_tools = sum(int(tcnt or 0) for ds, tcnt in (cdata.get("day_tools") or {}).items() if s_iso <= ds <= e_iso)
        win_tf = sum(int(v or 0) for ds, v in (cdata.get("day_touched_files") or {}).items() if s_iso <= ds <= e_iso)
        win_dl = sum(int(v or 0) for ds, v in (cdata.get("day_diff_lines") or {}).items() if s_iso <= ds <= e_iso)
        r_stat = _ensure_root_sess_stat(agg, root_cid)
        r_stat["win_steps"], r_stat["win_tools"], r_stat["win_tokens"] = r_stat["win_steps"] + win_steps, r_stat["win_tools"] + win_tools, r_stat["win_tokens"] + win_toks
        r_stat["win_touched_files"], r_stat["win_diff_lines"] = r_stat["win_touched_files"] + win_tf, r_stat["win_diff_lines"] + win_dl
        agg["window_steps"], agg["window_tools"] = agg["window_steps"] + win_steps, agg["window_tools"] + win_tools
        agg["win_touched_files"], agg["win_diff_lines"] = agg["win_touched_files"] + win_tf, agg["win_diff_lines"] + win_dl
        if is_sub and win_steps > 0: r_stat["sub_runs"] += 1
        _fold_slot_metrics(agg, cdata, r_stat, s_iso=s_iso, e_iso=e_iso, is_sub=is_sub, agent_role=agent_role, root_cid=root_cid, ws_name=ws_name, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, bg_dir=bg_dir)
        win_cost = _fold_day_models_and_cost(agg, cdata, s_iso=s_iso, e_iso=e_iso, is_sub=is_sub, agent_role=agent_role, root_cid=root_cid, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, bg_dir=bg_dir, r_stat=r_stat)
        r_stat["win_cost_micros"] += win_cost
        if win_steps > 0:
            rw_src, surv_src, has_surv, f_hashes = extract_window_rework(cdata, s_iso, e_iso)
            merge_rework_into(agg, rw_src, surv=surv_src, has_surv=has_surv, file_hashes=f_hashes)
            merge_rework_into(r_stat, rw_src, surv=surv_src, has_surv=has_surv, file_hashes=f_hashes)
            we = agg["ws_map"].setdefault(ws_name, {"workspace": ws_name, "sessions": 0, "steps": 0, "tokens": 0, "cost_usd_micros": 0})
            if not is_sub:
                we["sessions"] += 1; agg["active_parent_convs"] += 1
            else:
                rec = agg["subagent_roles"].setdefault(agent_role, init_subagent_role_record())
                run_ts = (float(meta.get("last_updated_ts") or 0.0) or parse_iso_epoch(str(meta.get("last_modified") or "")) or float(cdata.get("mtime") or 0.0) or slot_key_epoch(cdata.get("slot_1h_steps"), DISPLAY_TZ))
                sub_turns = cdata.get("sub_turns")
                if isinstance(sub_turns, list) and sub_turns:
                    for t in sub_turns:
                        if isinstance(t, dict) and s_iso <= str(t.get("date") or "") <= e_iso:
                            t_st = int(t["steps"])
                            fold_subagent_run_sample(rec, t_st, int(t["tokens"]), int(t["cost_micros"]), run_ts=float(t.get("ts") or run_ts), over_120=(t_st > 120))
                else:
                    fold_subagent_run_sample(rec, win_steps, win_toks, win_cost, run_ts=run_ts, over_120=(win_steps > 120))
                merge_rework_into(rec, rw_src, surv=surv_src, has_surv=has_surv, file_hashes=f_hashes)
            we["steps"], we["tokens"], we["cost_usd_micros"] = we["steps"] + win_steps, we["tokens"] + win_toks, we["cost_usd_micros"] + win_cost


def _merge_archived_projects(dst: dict[str, dict[str, Any]], src: dict[str, dict[str, Any]] | None) -> None:
    """Merge per-project archived cost_ledger buckets into agg['archived_projects']."""
    for pid, ap in (src or {}).items():
        if pid not in dst: dst[pid] = dict(ap); continue
        dp = dst[pid]
        for fk in ("win_steps", "win_tokens", "win_cost_micros", "cache_savings_micros"): dp[fk] = int(dp.get(fk) or 0) + int(ap.get(fk) or 0)
        for i in range(3): dp["tok_split"][i] += int(ap["tok_split"][i])
        for sk in ("s1_steps", "s1_toks", "s1_cost", "model_cost_micros"):
            for km, vm in (ap.get(sk) or {}).items(): dp[sk][km] = dp[sk].get(km, 0) + int(vm)
        for mk, mv in (ap.get("model_splits") or {}).items():
            pms = dp["model_splits"].setdefault(mk, {"steps": 0, "tokens": 0, "uncached_in": 0, "cached_in": 0, "output": 0, "cost_micros": 0, "cache_savings_micros": 0})
            for fk, fv in mv.items(): pms[fk] += int(fv)
        for wp in ap.get("workspaces") or ():
            if wp and wp not in dp["workspaces"]: dp["workspaces"].append(wp)
        dp["sessions"].extend(ap.get("sessions") or ())


def fold_direct_api_tokens(agg: dict[str, Any], api_summary: dict[str, Any] | None, *, s_iso: str = "", e_iso: str = "") -> None:
    """Fold windowed direct API entry tokens (when populated) into daily, model, 1h slot & split accumulators."""
    for e in (api_summary or {}).get("entries") or ():
        tok, ds = max(0, int(e.get("tokens") or 0)), str(e.get("date_iso") or "")
        if tok <= 0 or not ds or (s_iso and not (s_iso <= ds <= e_iso)): continue
        mk = classify_model_key(str(e.get("model_key") or "hydrogen"))
        u_in, c_in, out_t = max(0, int(e.get("in") or 0)), max(0, int(e.get("cached") or 0)), max(0, int(e.get("out") or 0))
        if (u_in + c_in + out_t) == 0: u_in, c_in, out_t = split_estimated_tokens(tok)
        sl_k = to_1h_slot("", float(e["ts"]))[1] if e.get("ts") else f"{ds}T12"
        agg["daily_tokens"][ds], agg["model_tokens"][mk] = agg["daily_tokens"].get(ds, 0) + tok, agg["model_tokens"].get(mk, 0) + tok
        agg["s1_tot_toks"][sl_k] = agg["s1_tot_toks"].get(sl_k, 0) + tok
        agg["s1_mod_toks"].setdefault(mk, {})[sl_k] = agg["s1_mod_toks"].get(mk, {}).get(sl_k, 0) + tok
        for sp_dst in (agg["tok_split"], agg["model_tok_splits"].setdefault(mk, [0, 0, 0])):
            sp_dst[0], sp_dst[1], sp_dst[2] = sp_dst[0] + u_in, sp_dst[1] + c_in, sp_dst[2] + out_t


def fold_orphaned_and_archived(
    agg: dict[str, Any], db_convs: dict[str, dict[str, Any]], conv_cache: dict[str, dict[str, Any]], ledger: dict[str, Any], full_live_cids: set[str], *,
    s_iso: str, e_iso: str, target_pid: str, parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], bg_dir: Path, projects_map: dict[str, dict[str, Any]] | None = None,
) -> int:
    """Fold SQLite-only subagents plus pruned conversations persisted in cost_ledger.json."""
    ledger_convs = raw_lc if isinstance(raw_lc := (ledger.get("conversations") if isinstance(ledger, dict) else None), dict) else {}
    for cid, meta in db_convs.items():
        l_entry = ledger_convs.get(cid)
        has_arch_bdm = isinstance(l_entry, dict) and isinstance(bdm := l_entry.get("by_date_model"), dict) and any(isinstance(dm, dict) and any(isinstance(mv, dict) for mv in dm.values()) for dm in bdm.values())
        if not (meta.get("is_subagent") and cid not in conv_cache and cid not in full_live_cids and not has_arch_bdm and int(meta.get("step_count") or 0) > 0): continue
        d_str, s1_str, _ = to_1h_slot(str(meta.get("last_modified") or ""), time.time())
        if not (len(d_str) == 10 and s_iso <= d_str <= e_iso): continue
        role, st_c = str(meta.get("agent_name") or "subagent"), int(meta["step_count"])
        tok_est = st_c * 380
        u_in, c_in, out_t = split_estimated_tokens(tok_est)
        root_cid = resolve_root_conversation(cid, db_convs)
        ws_n = normalize_workspace_name((db_convs.get(root_cid) or meta).get("workspace") or "") or "unassigned"
        smk, is_inh = _resolve_sub_conv_model({}, role, root_cid, parent_model_map, main_mk, main_switch_date, d_str, agent_target_map)
        from agy_nexus.role_aliases import resolve_canonical_role
        from agy_nexus.speed_ledger import guard_partner_model_key
        smk = guard_partner_model_key(resolve_canonical_role(role) or role.lower(), smk, smk)
        cm, fm = compute_step_cost_micros(smk, d_str, u_in, c_in, out_t, bg_dir=bg_dir), compute_step_cost_micros(smk, d_str, u_in, c_in, out_t, forecast=True, bg_dir=bg_dir)
        agg["daily_steps"][d_str], agg["daily_tokens"][d_str], agg["daily_cost"][d_str] = agg["daily_steps"].get(d_str, 0) + st_c, agg["daily_tokens"].get(d_str, 0) + tok_est, agg["daily_cost"].get(d_str, 0) + cm
        agg["s1_tot_steps"][s1_str], agg["s1_tot_toks"][s1_str], agg["s1_tot_cost"][s1_str] = agg["s1_tot_steps"].get(s1_str, 0) + st_c, agg["s1_tot_toks"].get(s1_str, 0) + tok_est, agg["s1_tot_cost"].get(s1_str, 0) + cm
        for s_map, key_m, v_add in (("s1_sub_steps", role, st_c), ("s1_sub_toks", role, tok_est), ("s1_sub_cost", role, cm), ("s1_ws_steps", ws_n, st_c), ("s1_mod_steps", smk, st_c), ("s1_mod_toks", smk, tok_est), ("s1_mod_cost", smk, cm)):
            agg[s_map].setdefault(key_m, {})[s1_str] = agg[s_map].get(key_m, {}).get(s1_str, 0) + v_add
        r_stat = _ensure_root_sess_stat(agg, root_cid)
        r_stat["win_steps"], r_stat["win_tokens"], r_stat["win_cost_micros"], r_stat["sub_runs"] = r_stat["win_steps"] + st_c, r_stat["win_tokens"] + tok_est, r_stat["win_cost_micros"] + cm, r_stat["sub_runs"] + 1
        r_stat["s1_steps"][s1_str], r_stat["s1_toks"][s1_str], r_stat["s1_cost"][s1_str] = r_stat["s1_steps"].get(s1_str, 0) + st_c, r_stat["s1_toks"].get(s1_str, 0) + tok_est, r_stat["s1_cost"].get(s1_str, 0) + cm
        rec = agg["subagent_roles"].setdefault(role, init_subagent_role_record())
        fold_subagent_run_sample(rec, st_c, tok_est, cm, run_ts=(float(meta.get("last_updated_ts") or 0.0) or parse_iso_epoch(str(meta.get("last_modified") or ""))), over_120=(st_c > 120))
        merge_rework_into(rec, None)
        we = agg["ws_map"].setdefault(ws_n, {"workspace": ws_n, "sessions": 0, "steps": 0, "tokens": 0, "cost_usd_micros": 0})
        we["steps"], we["tokens"], we["cost_usd_micros"] = we["steps"] + st_c, we["tokens"] + tok_est, we["cost_usd_micros"] + cm
        agg["model_totals"][smk], agg["model_tokens"][smk] = agg["model_totals"].get(smk, 0) + st_c, agg["model_tokens"].get(smk, 0) + tok_est
        agg["model_cost"][smk], agg["model_fore"][smk] = agg["model_cost"].get(smk, 0) + cm, agg["model_fore"].get(smk, 0) + fm
        _add_model_split_usage(agg, r_stat, smk, d_str, tok_est, u_in, c_in, out_t, cm, steps=st_c, bg_dir=bg_dir)
        agg["role_model_votes"].setdefault(role, {})[smk] = agg["role_model_votes"].get(role, {}).get(smk, 0) + st_c
        if is_inh: agg["role_inherited"][role] = True

    arch = collect_archived_ledger_totals(ledger, full_live_cids, s_iso, e_iso, allowed_project_id=target_pid, bg_dir=bg_dir, projects_map=projects_map)
    for k_src, k_dst in (("model_steps", "model_totals"), ("model_tokens", "model_tokens"), ("model_cost_micros", "model_cost"), ("model_forecast_micros", "model_fore"), ("model_cache_savings", "model_cache_savings"), ("day_steps", "daily_steps"), ("day_tokens", "daily_tokens"), ("day_cost_micros", "daily_cost"), ("out_of_window_daily_cost", "daily_cost"), ("s1_tot_steps", "s1_tot_steps"), ("s1_tot_toks", "s1_tot_toks"), ("s1_tot_cost", "s1_tot_cost")):
        for mk, mv in (arch.get(k_src) or {}).items(): agg[k_dst][mk] = agg[k_dst].get(mk, 0) + int(mv)
    for k_nest in ("s1_mod_steps", "s1_mod_toks", "s1_mod_cost", "s1_sub_steps", "s1_sub_toks", "s1_sub_cost", "s1_ws_steps", "role_model_votes"):
        for ok, smap in (arch.get(k_nest) or {}).items():
            dst_s = agg[k_nest].setdefault(ok, {})
            for sl_k, sv in smap.items(): dst_s[sl_k] = dst_s.get(sl_k, 0) + int(sv)
    for mk, sp_v in (arch.get("model_tok_splits") or {}).items():
        dst_sp = agg["model_tok_splits"].setdefault(mk, [0, 0, 0])
        for idx in range(3): dst_sp[idx] += int(sp_v[idx])
    for ws_n, aw in (arch.get("ws_map") or {}).items():
        we = agg["ws_map"].setdefault(ws_n, {"workspace": ws_n, "sessions": 0, "steps": 0, "tokens": 0, "cost_usd_micros": 0})
        we["sessions"], we["steps"], we["tokens"], we["cost_usd_micros"] = we["sessions"] + int(aw.get("sessions") or 0), we["steps"] + int(aw.get("steps") or 0), we["tokens"] + int(aw.get("tokens") or 0), we["cost_usd_micros"] + int(aw.get("cost_usd_micros") or 0)
    for role_k, asr in (arch.get("subagent_roles") or {}).items():
        merge_subagent_role_stats(agg["subagent_roles"].setdefault(role_k, init_subagent_role_record()), asr)
    for idx in range(3): agg["tok_split"][idx] += int(arch["token_split"][idx])
    _merge_archived_projects(agg["archived_projects"], arch.get("archived_projects"))
    return int(arch["archived_convs"])
