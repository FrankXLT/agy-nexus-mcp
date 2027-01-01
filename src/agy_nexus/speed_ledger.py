#!/usr/bin/env python3
"""agy_nexus.speed_ledger — Archived Cost-Ledger Speed & Token Run Reconstruction."""
from __future__ import annotations

import math
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from agy_nexus import cost_ledger
from agy_nexus.model_pricing import classify_model_key, compute_step_cost_micros, split_estimated_tokens
from agy_nexus.role_aliases import CANONICAL_ROLE_SPECS, PARTNER_CANONICAL_ROLES, resolve_canonical_role
from agy_nexus.speed_cost import epoch_to_display_date
from agy_nexus.speed_helpers import _fin, _resolve_step_effort, _sint
from agy_nexus.speed_horizons import WINDOW_5H_S as _WINDOW_5H_S, WINDOW_7D_S as _WINDOW_7D_S

_RETIRED_MODEL_KEYS = frozenset({"argon", "flash_3_8", "gpt_oss_120b"})
_GENERIC_MODEL_ALIASES = frozenset({"", "pro", "flash", "flash_lite", "auto", "default", "inherit", "none", "null"})
_GOOGLE_LEAK_KEYS = frozenset({"argon", "carbon", "flash_3_8", "hydrogen", "neon", "helium"})
_EXPLICIT_PARTNER_KEYS = frozenset({"claude_opus_5_5", "claude_sonnet_5_5", "gpt_oss_120b"})
_NO_RW_FIELDS = {"rw": 0, "fp": 0.0, "sv": 0.0, "sf": True, "rl": 0, "fs": 0, "eo": 0, "_gl": 0, "_sl": 0}
_STAT_KEYS = ("steps", "tokens", "uncached_input_tokens", "cached_input_tokens", "output_tokens", "cost_usd_micros")


def guard_partner_model_key(role_key: str, raw_mk: str, norm_mk: str) -> str:
    """Prevent generic aliases and Google model keys from leaking onto Partner Pool roles."""
    if role_key not in PARTNER_CANONICAL_ROLES:
        return norm_mk
    raw_low = str(raw_mk or "").strip().lower().replace("-", "_")
    def_mk = str((CANONICAL_ROLE_SPECS.get(role_key) or {}).get("default_model_key") or "claude_sonnet_5_5")
    blocked = (_GOOGLE_LEAK_KEYS - {"helium"}) if role_key == "partner-backup" else _GOOGLE_LEAK_KEYS
    if norm_mk in blocked:
        return def_mk
    if raw_low in _GENERIC_MODEL_ALIASES and norm_mk not in _EXPLICIT_PARTNER_KEYS:
        return def_mk
    return norm_mk


def _display_tz() -> Any:
    """Return telemetry DISPLAY_TZ with UTC fallback."""
    try:
        from agy_nexus.telemetry_scanner import DISPLAY_TZ
        return DISPLAY_TZ
    except Exception:
        return timezone.utc


def _norm_display_day(raw: Any) -> str:
    """Normalize a date string or ISO timestamp into YYYY-MM-DD in DISPLAY_TZ."""
    if not (s := str(raw or "").strip()):
        return ""
    if "T" in s or "t" in s:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return ""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(_display_tz()).date().isoformat()
    try:
        return date.fromisoformat(s[:10]).isoformat()
    except ValueError:
        return ""


def _normalize_model_key(
    raw_mk: str, day_s: str, raw_role: str = "", *, role_key: str = "", is_sub: bool = False,
) -> str:
    """Normalize a model key while preserving pre-Dec-1 and retired model keys."""
    if not (raw_s := str(raw_mk or "").strip()):
        return ""
    raw_low = raw_s.lower()
    pre_dec1 = len(day_s) >= 10 and day_s[:10] < "2026-12-01"
    if raw_low in _RETIRED_MODEL_KEYS:
        norm = raw_low
    elif raw_low in ("flash", "flash_lite"):
        norm = "flash_3_8" if pre_dec1 else "hydrogen"
    elif raw_low == "pro":
        norm = "argon" if pre_dec1 else "carbon"
    else:
        norm = classify_model_key(raw_s, raw_role)
    return guard_partner_model_key(role_key, raw_s, norm) if is_sub else norm


def _anchor_ts(ds: str, mtime: float, raw_ts: Any = None) -> int:
    """Anchor run timestamp to explicit ts, same-day mtime, or noon in DISPLAY_TZ."""
    try:
        d = date.fromisoformat(ds)
    except ValueError:
        return 0
    ds_norm = d.isoformat()
    if raw_ts is not None and (ts_f := _fin(raw_ts, 0.0)) > 0.0 and epoch_to_display_date(ts_f) == ds_norm:
        return int(round(ts_f))
    mtime_f = _fin(mtime, 0.0)
    if mtime_f > 0.0 and epoch_to_display_date(mtime_f) == ds_norm:
        return int(round(mtime_f))
    return int(round(datetime(d.year, d.month, d.day, 12, 0, 0, tzinfo=_display_tz()).timestamp()))


def _build_by_date_model(
    entry: dict[str, Any], s_iso: str, e_iso: str, raw_role: str,
    *, role_key: str = "", is_sub: bool = False,
) -> tuple[dict[str, dict[str, dict[str, int]]], dict[str, dict[str, int]], dict[str, int]]:
    """Build normalized in-window by_date_model lookup plus per-model and overall window totals."""
    by_dm: dict[str, dict[str, dict[str, int]]] = {}
    win_by_m: dict[str, dict[str, int]] = {}
    win_tot = {k: 0 for k in _STAT_KEYS[:5]}
    if not isinstance(raw_bdm := entry.get("by_date_model"), dict):
        return by_dm, win_by_m, win_tot
    for ds_raw, dmap in raw_bdm.items():
        ds_norm = _norm_display_day(ds_raw)
        if not (ds_norm and s_iso <= ds_norm <= e_iso and isinstance(dmap, dict)):
            continue
        day_out = by_dm.setdefault(ds_norm, {})
        for mk_raw, mv in dmap.items():
            if not isinstance(mv, dict):
                continue
            mk_raw_s = str(mk_raw or "")
            mk_orig = _normalize_model_key(mk_raw_s, ds_norm, raw_role) or (
                "argon" if ds_norm < "2026-12-01" else classify_model_key("", raw_role)
            )
            mk = guard_partner_model_key(role_key, mk_raw_s, mk_orig) if is_sub else mk_orig
            rewritten = is_sub and mk != mk_orig
            dst = day_out.setdefault(mk, {k: 0 for k in _STAT_KEYS})
            wm_dst = win_by_m.setdefault(mk, {k: 0 for k in _STAT_KEYS})
            if rewritten:
                dst["_rewritten"] = wm_dst["_rewritten"] = 1
            for k in _STAT_KEYS:
                val = 0 if (rewritten and k == "cost_usd_micros") else max(0, _sint(mv.get(k)))
                dst[k] += val
                wm_dst[k] += val
                if k in win_tot:
                    win_tot[k] += val
    return by_dm, win_by_m, win_tot


def _dominant_model(model_map: dict[str, dict[str, int]] | None) -> str:
    """Pick model key with highest (steps, tokens) among active models."""
    if not model_map:
        return ""
    cands = [(mk, mv) for mk, mv in model_map.items() if mv.get("steps", 0) > 0 or mv.get("tokens", 0) > 0]
    if not cands:
        return ""
    return min(cands, key=lambda kv: (-kv[1].get("steps", 0), -kv[1].get("tokens", 0), kv[0]))[0]


def _ref_token_split(
    t_date: str, mk: str, by_dm: dict[str, dict[str, dict[str, int]]],
    win_by_m: dict[str, dict[str, int]], win_tot: dict[str, int],
) -> tuple[int, int, int] | None:
    """Find first non-zero (uncached, cached, output) reference from date+model, date, or window."""
    day_m = by_dm.get(t_date) or {}
    cands: list[dict[str, int]] = []
    if mk and isinstance(day_m.get(mk), dict):
        cands.append(day_m[mk])
    if day_m:
        cands.append({k: sum(v[k] for v in day_m.values()) for k in _STAT_KEYS[2:5]})
    if mk and isinstance(win_by_m.get(mk), dict):
        cands.append(win_by_m[mk])
    cands.append(win_tot)
    for c in cands:
        u, ca, o = c["uncached_input_tokens"], c["cached_input_tokens"], c["output_tokens"]
        if (u + ca + o) > 0:
            return u, ca, o
    return None


def _resolve_turn_tokens(
    t: dict[str, Any], t_date: str, mk: str, by_dm: dict[str, dict[str, dict[str, int]]],
    win_by_m: dict[str, dict[str, int]], win_tot: dict[str, int],
) -> tuple[int, int, int | None, int]:
    """Resolve (in_tok, cache_tok, out_tok, tot_tok) for an archived subagent turn."""
    in_tok = max(0, _sint(t.get("in_tok")))
    cache_tok = max(0, min(in_tok, _sint(t.get("cache_tok"))))
    raw_out = t.get("out_tok") if t.get("out_tok") is not None else t.get("output_tokens")
    out_val = _sint(raw_out, -1)
    out_tok: int | None = max(0, out_val) if out_val >= 0 else None
    tok = max(in_tok + (out_tok or 0), max(0, _sint(t.get("tokens"))))
    if in_tok == 0 and tok > 0 and (est_tok := max(0, tok - (out_tok or 0))) > 0:
        ref = _ref_token_split(t_date, mk, by_dm, win_by_m, win_tot)
        if out_tok is not None:
            if ref and (ref_in := ref[0] + ref[1]) > 0:
                ref_u = ref[0]
            else:
                ref_u, ref_c, _ = split_estimated_tokens(est_tok)
                ref_in = ref_u + ref_c
            u_in = min(est_tok, max(0, int(round(est_tok * ref_u / ref_in)))) if ref_in > 0 else est_tok
            c_in, out_t = est_tok - u_in, out_tok
        elif ref:
            ref_u, ref_c, ref_o = ref
            ref_sum = ref_u + ref_c + ref_o
            u_in = min(est_tok, max(0, int(round(est_tok * ref_u / ref_sum))))
            c_in = min(est_tok - u_in, max(0, int(round(est_tok * ref_c / ref_sum))))
            out_t = max(0, est_tok - u_in - c_in)
        else:
            u_in, c_in, out_t = split_estimated_tokens(est_tok)
        in_tok, cache_tok = u_in + c_in, c_in
        if out_tok is None:
            out_tok = out_t
        tok = max(tok, in_tok + out_tok)
    return in_tok, cache_tok, out_tok, tok


def _assemble_run_record(
    meta: dict[str, Any], *, mk: str, eff: str, ts: int, st: int, sps: float | None, dm: float | None,
    active_s: float, rw_fields: dict[str, Any], in_tok: int, cache_tok: int, out_tok: int | None,
    tok: int, cost_micros: int = 0, no_rw: bool = False,
) -> dict[str, Any]:
    """Assemble normalized archived speed run record matching _build_run_record schema."""
    age_s = max(0.0, meta["now_ep"] - float(ts))
    bucket = "5h" if age_s <= _WINDOW_5H_S else ("7d" if age_s <= _WINDOW_7D_S else "older")
    ch = round(max(0.0, min(100.0, 100.0 * cache_tok / in_tok)), 1) if in_tok > 0 else None
    rec: dict[str, Any] = {
        "r": meta["role_key"], "m": mk, "ml": meta["model_labels"].get(mk, mk), "e": eff, "b": bucket,
        "ts": ts, "st": st, "sps": sps, "dm": dm, **rw_fields, "ch": ch,
        "_main": not meta["is_sub"], "_active_s": active_s, "_age_s": age_s,
        "_in": in_tok, "_ch": cache_tok, "_out": out_tok, "_tok": tok,
        "_pid": meta["pid"], "_pname": meta["pname"], "_cid": meta["root_cid"], "_stitle": meta["stitle"], "_arch": True,
    }
    if no_rw:
        rec["_no_rw"] = True
    if cost_micros > 0:
        rec["_cu_fixed"] = round(cost_micros / 1_000_000.0, 6)
    return rec


def _build_case_a_runs(
    turns: list[Any], meta: dict[str, Any], *, s_iso: str, e_iso: str,
    by_dm: dict[str, dict[str, dict[str, int]]], win_by_m: dict[str, dict[str, int]], win_tot: dict[str, int],
) -> list[dict[str, Any]]:
    """Build archived run records from matched in-window sub_turns (Case A)."""
    runs: list[dict[str, Any]] = []
    role_eff = str((CANONICAL_ROLE_SPECS.get(meta["role_key"]) or {}).get("effort") or "")
    for t in turns:
        if not isinstance(t, dict):
            continue
        t_date = _norm_display_day(t.get("date"))
        if not t_date and (t_ts := _fin(t.get("ts"), 0.0)) > 0.0:
            t_date = epoch_to_display_date(t_ts)
        st, tok_raw = max(0, _sint(t.get("steps"))), max(0, _sint(t.get("tokens")))
        if not (t_date and s_iso <= t_date <= e_iso) or (st <= 0 and tok_raw <= 0):
            continue
        raw_mk = str(t.get("model_key") or "")
        mk = _normalize_model_key(raw_mk, t_date, meta["raw_role"], role_key=meta["role_key"], is_sub=meta["is_sub"])
        if not mk:
            dom_mk = _dominant_model(by_dm.get(t_date)) or _dominant_model(win_by_m)
            mk = dom_mk or ("argon" if t_date < "2026-12-01" else classify_model_key("", meta["raw_role"]))
            if meta["is_sub"]:
                mk = guard_partner_model_key(meta["role_key"], dom_mk or raw_mk, mk)
        in_tok, cache_tok, out_tok, tok = _resolve_turn_tokens(t, t_date, mk, by_dm, win_by_m, win_tot)
        active_s = max(0.0, _fin(t.get("active_s"), 0.0))
        sps = round(active_s / max(1, st), 3) if (active_s > 0.0 and st > 0) else None
        dm = round(active_s / 60.0, 2) if active_s > 0.0 else None
        has_rw = any(
            t.get(k) is not None and math.isfinite(_fin(t.get(k), math.nan))
            for k in ("edit_ops", "rework_loops", "failed_steps")
        )
        if has_rw:
            rl, fs = max(0, _sint(t.get("rework_loops"))), max(0, _sint(t.get("failed_steps")))
            eo, gl = max(0, _sint(t.get("edit_ops"))), max(0, _sint(t.get("gross_lines")))
            sl = max(0, min(gl, _sint(t.get("surv_lines"))))
            fp = round(max(0.0, min(100.0, 100.0 * (1.0 - (rl / eo)))), 1) if eo > 0 else (0.0 if fs > 0 else 100.0)
            sv, sf = (round(sl / gl * 100.0, 1), False) if gl > 0 else (fp, True)
            rw_fields = {"rw": 1 if (rl > 0 or fs > 0) else 0, "fp": fp, "sv": sv, "sf": sf, "rl": rl, "fs": fs, "eo": eo, "_gl": gl, "_sl": sl}
        else:
            rw_fields = dict(_NO_RW_FIELDS)
        has_bdm_cost = (
            ((by_dm.get(t_date) or {}).get(mk) or {}).get("cost_usd_micros", 0) > 0
            or (win_by_m.get(mk) or {}).get("cost_usd_micros", 0) > 0
        )
        has_tokens = tok > 0 or in_tok > 0 or (out_tok or 0) > 0
        raw_orig = _normalize_model_key(raw_mk, t_date, meta["raw_role"]) if raw_mk else mk
        bdm_rw = bool(((by_dm.get(t_date) or {}).get(mk) or {}).get("_rewritten") or (win_by_m.get(mk) or {}).get("_rewritten"))
        rewritten_turn = meta["is_sub"] and (bdm_rw or (bool(raw_mk) and raw_orig != mk))
        cm = 0 if (rewritten_turn or (has_bdm_cost and has_tokens)) else (max(0, _sint(t.get("cost_micros"))) if t.get("cost_micros") is not None else 0)
        eff = _resolve_step_effort("", str(t.get("effort") or "")) or _resolve_step_effort("", role_eff)
        runs.append(_assemble_run_record(
            meta, mk=mk, eff=eff, ts=_anchor_ts(t_date, meta["mtime"], t.get("ts")), st=st, sps=sps, dm=dm,
            active_s=active_s, rw_fields=rw_fields, in_tok=in_tok, cache_tok=cache_tok, out_tok=out_tok,
            tok=tok, cost_micros=cm, no_rw=not has_rw,
        ))
    return runs


def _build_case_b_runs(by_dm: dict[str, dict[str, dict[str, int]]], meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Build archived run records: 1 aggregated run per subagent conv, or per-(date, model) for main chat."""
    eff = _resolve_step_effort("", str((CANONICAL_ROLE_SPECS.get(meta["role_key"]) or {}).get("effort") or "")) if meta["is_sub"] else ""
    rw_fields = dict(_NO_RW_FIELDS)
    if meta["is_sub"]:
        tot_st = tot_tok_raw = tot_u_in = tot_c_in = tot_out = tot_cm = latest_ts = 0
        rewritten = False
        m_votes: dict[str, dict[str, int]] = {}
        for ds in sorted(by_dm):
            day_ts = _anchor_ts(ds, meta["mtime"])
            for mk_raw in sorted(by_dm[ds]):
                mv = by_dm[ds][mk_raw]
                st, tok_raw = mv["steps"], mv["tokens"]
                if st <= 0 and tok_raw <= 0:
                    continue
                mk = guard_partner_model_key(meta["role_key"], mk_raw, mk_raw)
                entry_rewritten = bool(mv.get("_rewritten")) or mk != mk_raw
                rewritten = rewritten or entry_rewritten
                u_in, c_in, out_t = mv["uncached_input_tokens"], mv["cached_input_tokens"], mv["output_tokens"]
                if (u_in + c_in + out_t) == 0 and tok_raw > 0:
                    u_in, c_in, out_t = split_estimated_tokens(tok_raw)
                tot_st += st
                tot_tok_raw += tok_raw
                tot_u_in += u_in
                tot_c_in += c_in
                tot_out += out_t
                if not entry_rewritten:
                    tot_cm += mv["cost_usd_micros"]
                latest_ts = max(latest_ts, day_ts)
                mv_slot = m_votes.setdefault(mk, {"steps": 0, "tokens": 0})
                mv_slot["steps"] += st
                mv_slot["tokens"] += tok_raw
        if tot_st <= 0 and tot_tok_raw <= 0:
            return []
        dom_mk = _dominant_model(m_votes)
        in_tok = tot_u_in + tot_c_in
        cache_tok = min(in_tok, tot_c_in)
        return [_assemble_run_record(
            meta, mk=dom_mk, eff=eff, ts=latest_ts, st=tot_st, sps=None, dm=None, active_s=0.0, rw_fields=rw_fields,
            in_tok=in_tok, cache_tok=cache_tok, out_tok=tot_out, tok=max(tot_tok_raw, in_tok + tot_out),
            cost_micros=0 if rewritten else tot_cm, no_rw=True,
        )]
    runs: list[dict[str, Any]] = []
    for ds in sorted(by_dm):
        ts = _anchor_ts(ds, meta["mtime"])
        for mk in sorted(by_dm[ds]):
            mv = by_dm[ds][mk]
            st, tok_raw = mv["steps"], mv["tokens"]
            if st <= 0 and tok_raw <= 0:
                continue
            u_in, c_in, out_t = mv["uncached_input_tokens"], mv["cached_input_tokens"], mv["output_tokens"]
            if (u_in + c_in + out_t) == 0 and tok_raw > 0:
                u_in, c_in, out_t = split_estimated_tokens(tok_raw)
            in_tok, cache_tok = u_in + c_in, min(u_in + c_in, c_in)
            runs.append(_assemble_run_record(
                meta, mk=mk, eff=eff, ts=ts, st=st, sps=None, dm=None, active_s=0.0, rw_fields=rw_fields,
                in_tok=in_tok, cache_tok=cache_tok, out_tok=out_t, tok=max(tok_raw, in_tok + out_t),
                cost_micros=mv["cost_usd_micros"], no_rw=True,
            ))
    return runs


def collect_archived_speed_runs(
    ledger: dict[str, Any] | None, live_cids: set[str] | frozenset[str], *,
    s_iso: str, e_iso: str, now_ep: float, projects_map: dict[str, dict[str, Any]] | None,
    model_labels: dict[str, str], target_pid: str = "", bg_dir: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Reconstruct normalized speed/cost run records from archived cost_ledger entries."""
    _ = bg_dir
    if not isinstance(ledger, dict) or not isinstance(convs := ledger.get("conversations"), dict):
        return []
    norm_tpid, now_f, runs = str(target_pid or "").strip(), _fin(now_ep, 0.0), []
    for cid, entry in convs.items():
        if cid in live_cids or not isinstance(entry, dict):
            continue
        pid, pname, _ = cost_ledger._resolve_archived_project_meta(entry, projects_map)
        if norm_tpid and pid != norm_tpid:
            continue
        is_sub = bool(entry.get("is_subagent"))
        raw_role = str(entry.get("agent_name") or "subagent").strip() if is_sub else "swarm-orchestrator"
        role_key = (resolve_canonical_role(raw_role) or raw_role.lower() or "subagent") if is_sub else "swarm-orchestrator"
        root_cid = (str(entry.get("parent_id") or "").strip() or str(cid)) if is_sub else str(cid)
        root_entry = convs.get(root_cid) if isinstance(convs.get(root_cid), dict) else {}
        if is_sub and root_entry and cost_ledger._resolve_archived_project_meta(root_entry, projects_map)[0] != pid:
            root_entry = {}
        meta = {
            "role_key": role_key, "raw_role": raw_role, "is_sub": is_sub, "pid": pid, "pname": pname,
            "root_cid": root_cid, "stitle": str(root_entry.get("title") or entry.get("title") or "").strip() or root_cid[:8],
            "mtime": _fin(entry.get("mtime"), 0.0), "now_ep": now_f, "model_labels": model_labels,
        }
        by_dm, win_by_m, win_tot = _build_by_date_model(entry, s_iso, e_iso, raw_role, role_key=role_key, is_sub=is_sub)
        sub_turns = entry.get("sub_turns")
        if is_sub and isinstance(sub_turns, list) and sub_turns:
            if case_a := _build_case_a_runs(sub_turns, meta, s_iso=s_iso, e_iso=e_iso, by_dm=by_dm, win_by_m=win_by_m, win_tot=win_tot):
                runs.extend(case_a)
                continue
        runs.extend(_build_case_b_runs(by_dm, meta))
    return runs


def collect_orphaned_speed_runs(
    db_convs: dict[str, dict[str, Any]] | None, live_cids: set[str] | frozenset[str], ledger: dict[str, Any] | None, *,
    s_iso: str, e_iso: str, now_ep: float, projects_map: dict[str, dict[str, Any]] | None,
    model_labels: dict[str, str], target_pid: str = "", parent_model_map: dict[str, str] | None = None,
    main_mk: str = "hydrogen", main_switch_date: str = "", agent_target_map: dict[str, str] | None = None,
    bg_dir: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Reconstruct 1-to-1 speed/cost runs for SQLite-only orphaned subagent conversations."""
    if not isinstance(db_convs, dict) or not db_convs:
        return []
    from agy_nexus.media_discovery import parse_iso_epoch
    from agy_nexus.stats_aggregator import _resolve_sub_conv_model
    from agy_nexus.stats_series import resolve_canonical_project, resolve_root_conversation
    from agy_nexus.telemetry_scanner import to_1h_slot

    ledger_convs = raw_lc if isinstance(raw_lc := (ledger.get("conversations") if isinstance(ledger, dict) else None), dict) else {}
    norm_tpid = str(target_pid or "").strip()
    now_f = _fin(now_ep, 0.0) or datetime.now(timezone.utc).timestamp()
    pmap, pmod, atmap = projects_map or {}, parent_model_map or {}, agent_target_map or {}
    eff_bg, rw_fields, runs = (Path(bg_dir) if bg_dir else None), dict(_NO_RW_FIELDS), []
    for cid, meta in db_convs.items():
        if not isinstance(meta, dict):
            continue
        l_entry = ledger_convs.get(cid)
        has_arch_bdm = (
            isinstance(l_entry, dict) and isinstance(bdm := l_entry.get("by_date_model"), dict)
            and any(isinstance(dm, dict) and any(isinstance(mv, dict) for mv in dm.values()) for dm in bdm.values())
        )
        st_c = _sint(meta.get("step_count"))
        if not (meta.get("is_subagent") and cid not in live_cids and not has_arch_bdm and st_c > 0):
            continue
        d_str, _, _ = to_1h_slot(str(meta.get("last_modified") or ""), now_f)
        if not (len(d_str) == 10 and s_iso <= d_str <= e_iso):
            continue
        root_cid = resolve_root_conversation(cid, db_convs)
        root_meta = db_convs.get(root_cid) if isinstance(db_convs.get(root_cid), dict) else meta
        merged_meta = root_meta if (root_meta.get("project_id") or root_meta.get("workspace")) else meta
        pid, pname, _ = resolve_canonical_project(merged_meta, pmap)
        if norm_tpid and pid != norm_tpid:
            continue
        raw_role = str(meta.get("agent_name") or "subagent").strip() or "subagent"
        role_key = resolve_canonical_role(raw_role) or raw_role.lower() or "subagent"
        smk_raw, _ = _resolve_sub_conv_model({}, raw_role, root_cid, pmod, main_mk, main_switch_date, d_str, atmap)
        smk = guard_partner_model_key(role_key, smk_raw, smk_raw)
        tok_est = st_c * 380
        u_in, c_in, out_t = split_estimated_tokens(tok_est)
        in_tok, cache_tok = u_in + c_in, min(u_in + c_in, c_in)
        cm = compute_step_cost_micros(smk, d_str, u_in, c_in, out_t, bg_dir=eff_bg)
        ts_raw = _fin(meta.get("last_updated_ts"), 0.0) or parse_iso_epoch(str(meta.get("last_modified") or ""))
        ts = int(round(ts_raw)) if ts_raw > 0.0 else _anchor_ts(d_str, 0.0)
        stitle = str(root_meta.get("title") or meta.get("title") or "").strip() or root_cid[:8]
        eff = _resolve_step_effort("", str((CANONICAL_ROLE_SPECS.get(role_key) or {}).get("effort") or ""))
        r_meta = {
            "role_key": role_key, "raw_role": raw_role, "is_sub": True, "pid": pid, "pname": pname,
            "root_cid": root_cid, "stitle": stitle, "mtime": ts_raw, "now_ep": now_f, "model_labels": model_labels,
        }
        runs.append(_assemble_run_record(
            r_meta, mk=smk, eff=eff, ts=ts, st=st_c, sps=None, dm=None, active_s=0.0, rw_fields=rw_fields,
            in_tok=in_tok, cache_tok=cache_tok, out_tok=out_t, tok=tok_est, cost_micros=cm, no_rw=True,
        ))
    return runs
