#!/usr/bin/env python3
"""agy_nexus.cost_ledger — Effective-Dated cost_ledger.json Persistence, Drift Status & Hourly Whiskers."""
from __future__ import annotations

from datetime import date, timedelta
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from agy_nexus.cost_ledger_slots import (
    accumulate_day_model_to_6h_slots, extract_day_slot_6h,
    extract_session_day_weights, init_s1_buckets, resolve_effective_now,
)
from agy_nexus.file_lock import LOCK_EX, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.model_drift import (
    filter_drift_findings as filter_drift_findings,
    is_lagging_carbon_public_rate as is_lagging_carbon_public_rate,
    normalize_drift_status,
)
from agy_nexus.model_pricing import (
    classify_model_key, compute_step_cost_micros, get_canonical_model_keys,
    resolve_rate_epoch, split_estimated_tokens,
)
from agy_nexus.role_aliases import resolve_canonical_role
from agy_nexus.speed_cost import epoch_to_display_date
from agy_nexus.stats_metrics import fold_subagent_run_sample, init_subagent_role_record

LEDGER_VERSION = 1
_LEDGER_LOCK = threading.Lock()


def compute_cache_savings_micros(
    model_key: str, date_iso: str, cached_input_tokens: int, *, bg_dir: Path | None = None,
) -> int:
    """Compute micro-USD saved by cached input tokens versus uncached input pricing."""
    c_tok = max(0, int(cached_input_tokens or 0))
    if c_tok <= 0:
        return 0
    rate = resolve_rate_epoch(model_key, date_iso, forecast=False, bg_dir=bg_dir)
    diff = max(0, int(rate.get("input_micros") or 0) - int(rate.get("cache_read_micros") or 0))
    return round(c_tok * diff / 1_000_000)


def _atomic_write_json_600(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fd = -1
            json.dump(payload, fh, separators=(",", ":"), ensure_ascii=False)
        os.replace(tmp_name, target)
    except Exception:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_cost_ledger(bg_dir: Path) -> dict[str, Any]:
    """Read persistent sidecar cost_ledger.json (or return an empty v1 ledger)."""
    lpath = bg_dir / "cost_ledger.json"
    if lpath.is_file():
        try:
            data = json.loads(lpath.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("ledger_version") == LEDGER_VERSION:
                data.setdefault("conversations", {})
                return data
        except Exception:
            pass
    return {"ledger_version": LEDGER_VERSION, "conversations": {}}


def read_model_drift_status(bg_dir: Path) -> dict[str, Any]:
    """Read latest 01:45 AM model drift status JSON without failing if absent."""
    dpath = bg_dir / "model_drift_status.json"
    if dpath.is_file():
        try:
            data = json.loads(dpath.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return normalize_drift_status(data, bg_dir=bg_dir)
        except Exception:
            pass
    return {"status": "NOT_RUN", "checked_at": "", "drift_count": 0, "summary": "Drift check not yet run", "findings": []}


def build_conv_ledger_entry(
    cid: str,
    cdata: dict[str, Any],
    *,
    title: str = "",
    project_id: str = "",
    project_name: str = "",
    workspace: str = "",
    is_subagent: bool = False,
    parent_id: str = "",
    agent_name: str = "",
    resolved_model: str = "",
    bg_dir: Path | None = None,
) -> dict[str, Any]:
    """Build deterministic date x model ledger summary for one scanned conversation."""
    from agy_nexus.speed_ledger import guard_partner_model_key

    role_key = resolve_canonical_role(agent_name) if is_subagent else ""
    by_date_model: dict[str, dict[str, dict[str, int]]] = {}
    by_slot_6h: dict[str, dict[str, int]] = {}
    day_models = cdata.get("day_models") or {}
    day_mtoks = cdata.get("day_model_tokens") or {}
    day_mcost = cdata.get("day_model_cost_micros") or {}
    day_mfore = cdata.get("day_model_forecast_micros") or {}
    day_msplits = cdata.get("day_model_token_splits") or {}
    all_days = set(day_models.keys()) | set(day_mtoks.keys()) | set(day_mcost.keys())
    for ds in sorted(all_days):
        dm = day_models.get(ds) or {}
        dtk = day_mtoks.get(ds) or {}
        dc = day_mcost.get(ds) or {}
        df = day_mfore.get(ds) or {}
        dsp = day_msplits.get(ds) or {}
        m_set = set(dm.keys()) | set(dtk.keys()) | set(dc.keys())
        if not m_set:
            continue
        day_out: dict[str, dict[str, int]] = {}
        for mk_raw in sorted(m_set):
            mk_orig = classify_model_key(mk_raw)
            mk = resolved_model or mk_orig
            if is_subagent:
                mk = guard_partner_model_key(role_key, mk if resolved_model else mk_raw, mk)
            sp = dsp.get(mk_raw) or [0, 0, 0]
            tok = int(dtk.get(mk_raw, 0))
            u_in, c_in, out_t = int(sp[0]), int(sp[1]), int(sp[2])
            if (u_in + c_in + out_t) == 0 and tok > 0:
                u_in, c_in, out_t = split_estimated_tokens(tok)
            same_mk = mk == mk_orig
            cm = int(dc.get(mk_raw, 0)) if (same_mk and mk_raw in dc) else compute_step_cost_micros(mk, ds, u_in, c_in, out_t, bg_dir=bg_dir)
            fm = int(df.get(mk_raw, 0)) if (same_mk and mk_raw in df) else compute_step_cost_micros(mk, ds, u_in, c_in, out_t, forecast=True, bg_dir=bg_dir)
            prev = day_out.setdefault(mk, {
                "steps": 0, "tokens": 0, "uncached_input_tokens": 0,
                "cached_input_tokens": 0, "output_tokens": 0,
                "cost_usd_micros": 0, "forecast_cost_usd_micros": 0,
            })
            prev["steps"] += int(dm.get(mk_raw, 0))
            prev["tokens"] += tok
            prev["uncached_input_tokens"] += u_in
            prev["cached_input_tokens"] += c_in
            prev["output_tokens"] += out_t
            prev["cost_usd_micros"] += cm
            prev["forecast_cost_usd_micros"] += fm
        by_date_model[ds] = day_out
        if slot_6h := extract_day_slot_6h(cdata, ds):
            by_slot_6h[ds] = slot_6h
    out: dict[str, Any] = {
        "conversation_id": cid, "title": title or cid[:8], "project_id": project_id,
        "project_name": project_name, "workspace": workspace, "is_subagent": bool(is_subagent),
        "parent_id": parent_id, "agent_name": agent_name,
        "mtime": cdata.get("mtime", 0), "size": cdata.get("size", 0), "by_date_model": by_date_model,
    }
    if by_slot_6h:
        out["by_slot_6h"] = by_slot_6h
    if is_subagent and isinstance(cdata.get("sub_turns"), list):
        out["sub_turns"] = list(cdata["sub_turns"])
    return out


def merge_and_persist_cost_ledger(
    bg_dir: Path,
    conv_cache: dict[str, dict[str, Any]],
    db_convs: dict[str, dict[str, Any]] | None = None,
    *,
    projects_map: dict[str, dict[str, Any]] | None = None,
    parent_model_map: dict[str, str] | None = None,
    main_mk: str = "carbon",
    main_switch_date: str = "",
    agent_target_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Atomically merge live conv_cache into persistent cost_ledger.json with canonical metadata."""
    from agy_nexus.speed_ledger import guard_partner_model_key
    from agy_nexus.stats_series import (
        normalize_workspace_name,
        resolve_canonical_project,
        resolve_root_conversation,
        resolve_subagent_model,
    )

    eff_main_mk = str(main_mk or "carbon")
    db_map, pmap = db_convs or {}, projects_map or {}
    pmod, atmap = parent_model_map or {}, agent_target_map or {}
    bg_dir.mkdir(parents=True, exist_ok=True)
    lock_path = bg_dir / ".cost_ledger.lock"
    with _LEDGER_LOCK, open(lock_path, "a+", encoding="utf-8") as lf:
        flock(lf, LOCK_EX)
        try:
            safe_fchmod_600(lf.fileno())
        except OSError:
            pass
        try:
            ledger = load_cost_ledger(bg_dir)
            convs, dirty = ledger.setdefault("conversations", {}), False
            for cid, cdata in conv_cache.items():
                meta = db_map.get(cid, {})
                is_sub = bool(meta.get("is_subagent"))
                root_cid = resolve_root_conversation(cid, db_map) if is_sub else cid
                root_meta = db_map.get(root_cid, meta)
                merged_meta = root_meta if (root_meta.get("project_id") or root_meta.get("workspace")) else meta
                can_pid, can_pname, can_ws = resolve_canonical_project(merged_meta, pmap)
                ws_short = normalize_workspace_name(can_ws) or "unassigned"
                if can_pid == "ws:unassigned" and not can_ws:
                    can_pid = str((convs.get(cid) or {}).get("project_id") or can_pid)
                existing = convs.get(cid)
                mtime, fsize = cdata.get("mtime", 0), cdata.get("size", 0)
                if (
                    existing and existing.get("mtime") == mtime and existing.get("size") == fsize
                    and existing.get("project_id") == can_pid and existing.get("workspace_short") == ws_short
                    and (not is_sub or "sub_turns" in existing or not cdata.get("sub_turns"))
                ):
                    continue
                role = str(meta.get("agent_name") or "subagent")
                res_mk = ""
                if is_sub:
                    role_key = resolve_canonical_role(role)
                    last_day = max((cdata.get("day_steps") or {"": 0}).keys(), default="")
                    res_mk = resolve_subagent_model(role, root_cid, pmod, eff_main_mk, main_switch_date, last_day, atmap)[0]
                    res_mk = guard_partner_model_key(role_key, res_mk, res_mk)
                entry = build_conv_ledger_entry(
                    cid, cdata,
                    title=str(meta.get("title") or (existing or {}).get("title") or cid[:8]),
                    project_id=can_pid, project_name=can_pname,
                    workspace=can_ws or str((existing or {}).get("workspace") or ""),
                    is_subagent=is_sub, parent_id=str(meta.get("parent_id") or ""),
                    agent_name=role if is_sub else "", resolved_model=res_mk, bg_dir=bg_dir,
                )
                entry["workspace_short"] = ws_short
                convs[cid] = entry
                dirty = True
            if dirty or not (bg_dir / "cost_ledger.json").is_file():
                _atomic_write_json_600(bg_dir / "cost_ledger.json", ledger)
            return ledger
        finally:
            flock(lf, LOCK_UN)


def _resolve_archived_project_meta(entry: dict[str, Any], projects_map: dict[str, dict[str, Any]] | None) -> tuple[str, str, str]:
    """Resolve canonical (project_id, project_name, workspace) for an archived ledger entry."""
    from agy_nexus.stats_series import normalize_workspace_name, resolve_canonical_project

    pmap = projects_map or {}
    raw_pid = str(entry.get("project_id") or "").strip()
    raw_pname = str(entry.get("project_name") or "").strip()
    raw_ws = str(entry.get("workspace") or "").strip()
    if raw_pid and not raw_pid.startswith("ws:"):
        p_info = pmap.get(raw_pid) or {}
        if not raw_ws and (p_paths := p_info.get("workspace_paths") or []):
            raw_ws = str(p_paths[0])
        pname = raw_pname or str(p_info.get("name") or "") or normalize_workspace_name(raw_ws) or raw_pid
        return raw_pid, pname, raw_ws
    pid, pname, wpath = resolve_canonical_project({"project_id": "", "workspace": raw_ws}, pmap)
    return pid, (raw_pname or pname), wpath


def _fold_archived_subagent_turns(
    sr: dict[str, Any], entry: dict[str, Any], conv_st: int, conv_tk: int, conv_cm: int, s_iso: str, e_iso: str,
) -> None:
    """Fold stored per-dispatch sub_turns into subagent role stats, or fall back to whole-conv sample."""
    turns, run_ts = entry.get("sub_turns"), float(entry.get("mtime") or 0.0)
    mtime_day = epoch_to_display_date(run_ts) if run_ts > 0.0 else ""
    if isinstance(turns, list) and turns:
        matched = 0
        for t in turns:
            if not isinstance(t, dict):
                continue
            t_ts = float(t.get("ts") or run_ts)
            t_date = str(t.get("date") or "")[:10] or (epoch_to_display_date(t_ts) if t_ts > 0.0 else mtime_day)
            if not (t_date and s_iso <= t_date <= e_iso):
                continue
            t_st, t_tk, t_cm = int(t.get("steps") or 0), int(t.get("tokens") or 0), int(t.get("cost_micros") or 0)
            if t_st <= 0 and t_tk <= 0:
                continue
            fold_subagent_run_sample(sr, t_st, t_tk, t_cm, run_ts=t_ts, over_120=(t_st > 120))
            matched += 1
        if matched > 0:
            return
    fold_subagent_run_sample(sr, conv_st, conv_tk, conv_cm, run_ts=run_ts, over_120=(conv_st > 120))


def _fold_archived_project_entry(
    archived_projects: dict[str, dict[str, Any]], cid: str, entry: dict[str, Any],
    pid: str, pname: str, wpath: str, ws_n: str, is_sub: bool,
    conv_st: int, conv_tk: int, conv_cm: int, conv_sav: int, c_split: list[int],
    c_s1_st: dict[str, int], c_s1_tk: dict[str, int], c_s1_cs: dict[str, int],
    c_mod_cost: dict[str, int], c_mod_splits: dict[str, dict[str, int]],
) -> None:
    """Fold one in-window archived conversation into its canonical archived_projects bucket."""
    ap = archived_projects.setdefault(pid, {"project_id": pid, "project_name": pname, "workspace": wpath, "workspaces": [wpath] if wpath else [], "win_steps": 0, "win_tokens": 0, "win_cost_micros": 0, "s1_steps": {}, "s1_toks": {}, "s1_cost": {}, "sessions": [], "model_cost_micros": {}, "model_splits": {}, "tok_split": [0, 0, 0], "cache_savings_micros": 0})
    if wpath and wpath not in ap["workspaces"]:
        ap["workspaces"].append(wpath)
    ap["win_steps"], ap["win_tokens"], ap["win_cost_micros"], ap["cache_savings_micros"] = ap["win_steps"] + conv_st, ap["win_tokens"] + conv_tk, ap["win_cost_micros"] + conv_cm, ap["cache_savings_micros"] + conv_sav
    for i in range(3): ap["tok_split"][i] += c_split[i]
    for dst_k, src_m in (("s1_steps", c_s1_st), ("s1_toks", c_s1_tk), ("s1_cost", c_s1_cs), ("model_cost_micros", c_mod_cost)):
        for k_m, v_m in src_m.items(): ap[dst_k][k_m] = ap[dst_k].get(k_m, 0) + v_m
    for mk_k, mv_m in c_mod_splits.items():
        pms = ap["model_splits"].setdefault(mk_k, {"steps": 0, "tokens": 0, "uncached_in": 0, "cached_in": 0, "output": 0, "cost_micros": 0, "cache_savings_micros": 0})
        for fk, fv in mv_m.items(): pms[fk] += fv
    if not is_sub:
        ap["sessions"].append({"conversation_id": cid, "short_id": cid[:8], "title": str(entry.get("title") or cid[:8]), "project_id": pid, "project_name": pname, "workspace_path": wpath, "workspace_short": ws_n, "status": "ARCHIVED", "is_running": False, "is_pinned": False, "is_retired": True, "window_steps": conv_st, "window_tokens": conv_tk, "window_cost_micros": conv_cm, "window_cost_usd": round(conv_cm / 1_000_000.0, 4), "step_count": conv_st, "last_updated_ts": float(entry.get("mtime") or 0.0), "s1_steps": c_s1_st, "s1_toks": c_s1_tk, "s1_cost": c_s1_cs})


def collect_archived_ledger_totals(
    ledger: dict[str, Any],
    live_cids: set[str],
    s_iso: str,
    e_iso: str,
    *,
    allowed_project_id: str = "",
    bg_dir: Path | None = None,
    projects_map: dict[str, dict[str, Any]] | None = None,
    today_iso: str = "",
    now_hour: int | None = None,
) -> dict[str, Any]:
    """Aggregate historical spend, 6h/1h slot series, and project totals from pruned ledger entries."""
    from agy_nexus.speed_ledger import guard_partner_model_key

    eff_today, eff_hour = resolve_effective_now(today_iso, now_hour)
    convs, m_keys = ledger.get("conversations") or {}, get_canonical_model_keys()
    model_steps, model_tokens = {k: 0 for k in m_keys}, {k: 0 for k in m_keys}
    model_cost, model_fore = {k: 0 for k in m_keys}, {k: 0 for k in m_keys}
    model_tok_splits, model_cache_savings = {k: [0, 0, 0] for k in m_keys}, {k: 0 for k in m_keys}
    day_steps, day_tokens, day_cost, out_day_cost = {}, {}, {}, {}
    s1 = init_s1_buckets(m_keys)
    ws_map: dict[str, dict[str, Any]] = {}
    subagent_roles: dict[str, dict[str, Any]] = {}
    role_model_votes: dict[str, dict[str, int]] = {}
    archived_projects: dict[str, dict[str, Any]] = {}
    split_tot, archived_convs = [0, 0, 0], 0
    for cid, entry in convs.items():
        if cid in live_cids or not isinstance(entry, dict):
            continue
        pid, pname, wpath = _resolve_archived_project_meta(entry, projects_map)
        if allowed_project_id and pid != allowed_project_id:
            continue
        ws_n = str(entry.get("workspace_short") or "").strip() or (Path(wpath).name if wpath else "unassigned")
        is_sub, role = bool(entry.get("is_subagent")), str(entry.get("agent_name") or "subagent")
        role_key = resolve_canonical_role(role) if is_sub else ""
        used, conv_st, conv_tk, conv_cm, conv_sav = False, 0, 0, 0, 0
        c_s1_st, c_s1_tk, c_s1_cs, c_mod_cost, c_mod_splits, c_split = {}, {}, {}, {}, {}, [0, 0, 0]
        for ds, dmap in (entry.get("by_date_model") or {}).items():
            if not isinstance(dmap, dict):
                continue
            in_win = s_iso <= ds <= e_iso
            slot_w = extract_session_day_weights(entry, ds) if in_win else None
            for mk_raw, mv in dmap.items():
                if not isinstance(mv, dict):
                    continue
                cm = int(mv.get("cost_usd_micros") or 0)
                if not in_win:
                    out_day_cost[ds] = out_day_cost.get(ds, 0) + cm
                    continue
                mk_orig = classify_model_key(mk_raw)
                mk = guard_partner_model_key(role_key, mk_raw, mk_orig) if is_sub else mk_orig
                st, tk, fm = int(mv.get("steps") or 0), max(0, int(mv.get("tokens") or 0)), int(mv.get("forecast_cost_usd_micros") or 0)
                if any(mv.get(k) is not None for k in ("uncached_input_tokens", "cached_input_tokens", "output_tokens")):
                    u_in, c_in, out_t = max(0, int(mv.get("uncached_input_tokens") or 0)), max(0, int(mv.get("cached_input_tokens") or 0)), max(0, int(mv.get("output_tokens") or 0))
                    if (u_in + c_in + out_t) == 0 and tk > 0: u_in, c_in, out_t = split_estimated_tokens(tk)
                else: u_in, c_in, out_t = split_estimated_tokens(tk)
                if is_sub and mk != mk_orig:
                    cm = compute_step_cost_micros(mk, ds, u_in, c_in, out_t, bg_dir=bg_dir)
                    fm = compute_step_cost_micros(mk, ds, u_in, c_in, out_t, forecast=True, bg_dir=bg_dir)
                cs_sav = compute_cache_savings_micros(mk, ds, c_in, bg_dir=bg_dir)
                model_steps[mk], model_tokens[mk], model_cost[mk], model_fore[mk] = model_steps.get(mk, 0) + st, model_tokens.get(mk, 0) + tk, model_cost.get(mk, 0) + cm, model_fore.get(mk, 0) + fm
                ms_slot = model_tok_splits.setdefault(mk, [0, 0, 0])
                ms_slot[0], ms_slot[1], ms_slot[2] = ms_slot[0] + u_in, ms_slot[1] + c_in, ms_slot[2] + out_t
                model_cache_savings[mk] = model_cache_savings.get(mk, 0) + cs_sav
                day_steps[ds], day_tokens[ds], day_cost[ds] = day_steps.get(ds, 0) + st, day_tokens.get(ds, 0) + tk, day_cost.get(ds, 0) + cm
                accumulate_day_model_to_6h_slots(
                    s1, (c_s1_st, c_s1_tk, c_s1_cs), ds, mk, ws_n, role, is_sub,
                    st, tk, cm, fm, slot_weights=slot_w, today_iso=eff_today, now_hour=eff_hour,
                )
                if is_sub and st > 0 and str(mk_raw or "").strip().lower() not in (inv := ("", "unknown", "default", "inherit", "none", "null")) and mk and mk.lower() not in inv:
                    role_model_votes.setdefault(role, {})[mk] = role_model_votes.get(role, {}).get(mk, 0) + st
                c_mod_cost[mk] = c_mod_cost.get(mk, 0) + cm
                cms = c_mod_splits.setdefault(mk, {"steps": 0, "tokens": 0, "uncached_in": 0, "cached_in": 0, "output": 0, "cost_micros": 0, "cache_savings_micros": 0})
                cms["steps"] += st; cms["tokens"] += tk; cms["uncached_in"] += u_in; cms["cached_in"] += c_in; cms["output"] += out_t; cms["cost_micros"] += cm; cms["cache_savings_micros"] += cs_sav
                split_tot[0], split_tot[1], split_tot[2] = split_tot[0] + u_in, split_tot[1] + c_in, split_tot[2] + out_t
                c_split[0], c_split[1], c_split[2] = c_split[0] + u_in, c_split[1] + c_in, c_split[2] + out_t
                conv_st, conv_tk, conv_cm, conv_sav, used = conv_st + st, conv_tk + tk, conv_cm + cm, conv_sav + cs_sav, True
        if used:
            we = ws_map.setdefault(ws_n, {"workspace": ws_n, "sessions": 0, "steps": 0, "tokens": 0, "cost_usd_micros": 0})
            if not is_sub: archived_convs += 1; we["sessions"] += 1
            else: _fold_archived_subagent_turns(subagent_roles.setdefault(role, init_subagent_role_record()), entry, conv_st, conv_tk, conv_cm, s_iso, e_iso)
            we["steps"], we["tokens"], we["cost_usd_micros"] = we["steps"] + conv_st, we["tokens"] + conv_tk, we["cost_usd_micros"] + conv_cm
            _fold_archived_project_entry(archived_projects, cid, entry, pid, pname, wpath, ws_n, is_sub, conv_st, conv_tk, conv_cm, conv_sav, c_split, c_s1_st, c_s1_tk, c_s1_cs, c_mod_cost, c_mod_splits)
    return {
        "archived_convs": archived_convs, "model_steps": model_steps, "model_tokens": model_tokens,
        "model_cost_micros": model_cost, "model_forecast_micros": model_fore,
        "model_tok_splits": model_tok_splits, "model_cache_savings": model_cache_savings,
        "day_steps": day_steps, "day_tokens": day_tokens, "day_cost_micros": day_cost,
        "out_of_window_daily_cost": out_day_cost, "ws_map": ws_map, "subagent_roles": subagent_roles,
        "role_model_votes": role_model_votes, "token_split": split_tot, **s1,
        "archived_projects": archived_projects,
    }


def compute_hourly_whiskers(
    s1_steps: dict[str, int],
    s1_toks: dict[str, int],
    s1_cost_micros: dict[str, int],
    start_d: date,
    end_d: date,
    today_d: date,
    now_hour: int,
    active_days_count: int | None = None,
) -> dict[str, Any]:
    """Compute active-day 00h-23h Min/Avg/Max whiskers plus trailing 24h dot across steps, tokens, and USD."""
    s_iso, e_iso = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    today_iso = today_d.strftime("%Y-%m-%d")
    yest_iso = (today_d - timedelta(days=1)).strftime("%Y-%m-%d")
    has_l24 = start_d <= today_d <= end_d

    active_day_hours: dict[str, dict[int, tuple[int, int, int]]] = {}
    for sl_k in set(s1_steps.keys()) | set(s1_toks.keys()) | set(s1_cost_micros.keys()):
        if len(sl_k) < 13 or sl_k[10] != "T":
            continue
        ds = sl_k[:10]
        if not (s_iso <= ds <= e_iso):
            continue
        try:
            hr = int(sl_k[11:13])
        except ValueError:
            continue
        if not (0 <= hr <= 23):
            continue
        st = int(s1_steps.get(sl_k, 0))
        tk = int(s1_toks.get(sl_k, 0))
        cm = int(s1_cost_micros.get(sl_k, 0))
        if st > 0 or tk > 0 or cm > 0:
            active_day_hours.setdefault(ds, {})[hr] = (st, tk, cm)

    def _summarize(metric_idx: int, as_usd: bool = False) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for h in range(24):
            obs = [day_map[h][metric_idx] for day_map in active_day_hours.values() if h in day_map]
            slot_24 = f"{today_iso}T{h:02d}" if h <= now_hour else f"{yest_iso}T{h:02d}"
            in_win_l24 = has_l24 and (s_iso <= slot_24[:10] <= e_iso)
            l24_raw = (
                int(s1_steps.get(slot_24, 0))
                if metric_idx == 0
                else (int(s1_toks.get(slot_24, 0)) if metric_idx == 1 else int(s1_cost_micros.get(slot_24, 0)))
            ) if in_win_l24 else None
            if not obs:
                mn, av, mx = 0, 0, 0
            else:
                mn, av, mx = min(obs), sum(obs) / len(obs), max(obs)
            if as_usd:
                rows.append({
                    "min": round(mn / 1_000_000.0, 4),
                    "avg": round(av / 1_000_000.0, 4),
                    "max": round(mx / 1_000_000.0, 4),
                    "last_24h": round(l24_raw / 1_000_000.0, 4) if l24_raw is not None else None,
                    "active_days": len(obs),
                })
            else:
                rows.append({
                    "min": int(mn),
                    "avg": round(av, 1),
                    "max": int(mx),
                    "last_24h": int(l24_raw) if l24_raw is not None else None,
                    "active_days": len(obs),
                })
        return rows

    hourly_days_count = len(active_day_hours)
    eff_active_days = (
        max(hourly_days_count, int(active_days_count))
        if active_days_count is not None and int(active_days_count) > 0
        else hourly_days_count
    )
    return {
        "hours": [f"{h:02d}h" for h in range(24)],
        "active_days_count": eff_active_days,
        "hourly_days_count": hourly_days_count,
        "has_last_24h": has_l24,
        "steps": _summarize(0, as_usd=False),
        "tokens": _summarize(1, as_usd=False),
        "cost": _summarize(2, as_usd=True),
    }
