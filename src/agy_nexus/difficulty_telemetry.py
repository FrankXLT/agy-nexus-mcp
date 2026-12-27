#!/usr/bin/env python3
"""agy_nexus.difficulty_telemetry — H/M/L Difficulty Workload Breakdown Across Models, Subagents, Projects & Sessions."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
import math
from typing import Any

from agy_nexus.model_pricing import classify_model_key, get_model_specs_map
from agy_nexus.role_aliases import CANONICAL_ROLE_SPECS, resolve_canonical_role
from agy_nexus.speed_helpers import _fin, _parse_iso_ts, _resolve_step_effort, _sint
from agy_nexus.speed_telemetry import _RETIRED_MODEL_KEYS, _resolve_fallback_model
from agy_nexus.stats_series import MODEL_SHORT_LABELS, resolve_canonical_project, resolve_root_conversation
from agy_nexus.telemetry_scanner import DISPLAY_TZ

_TIERS: tuple[str, ...] = ("H", "M", "L")


def _empty_bucket(n_bins: int) -> dict[str, Any]:
    """Return a zero-initialized H/M/L workload bucket with bin-aligned series."""
    return {
        "steps": 0, "tokens": 0, "cost_micros": 0, "runs": 0,
        "series_steps": [0] * n_bins, "series_tokens": [0] * n_bins, "series_cost": [0] * n_bins,
        "steps_5h": 0, "tokens_5h": 0, "cost_micros_5h": 0, "runs_5h": 0,
        "steps_7d": 0, "tokens_7d": 0, "cost_micros_7d": 0, "runs_7d": 0,
    }


def _add_to_bucket(
    by_key: dict[str, dict[str, dict[str, Any]]], key: str, tier: str, n_bins: int,
    bin_idx: int | None, steps: int, tokens: int, cost_micros: int, runs: int = 1,
    *, in_5h: bool = False, in_7d: bool = False,
) -> None:
    """Ensure key/tier bucket exists and accumulate turn totals, rolling windows, plus bin series."""
    tmap = by_key.get(key)
    if tmap is None:
        tmap = by_key[key] = {t: _empty_bucket(n_bins) for t in _TIERS}
    b = tmap[tier]
    b["steps"] += steps
    b["tokens"] += tokens
    b["cost_micros"] += cost_micros
    b["runs"] += runs
    if in_5h:
        b["steps_5h"] += steps
        b["tokens_5h"] += tokens
        b["cost_micros_5h"] += cost_micros
        b["runs_5h"] += runs
    if in_7d:
        b["steps_7d"] += steps
        b["tokens_7d"] += tokens
        b["cost_micros_7d"] += cost_micros
        b["runs_7d"] += runs
    if bin_idx is not None and 0 <= bin_idx < len(b["series_steps"]):
        b["series_steps"][bin_idx] += steps
        b["series_tokens"][bin_idx] += tokens
        b["series_cost"][bin_idx] += cost_micros


def _alloc_int(total: int, weights: list[int]) -> list[int]:
    """Split a non-negative integer total proportionally across weights with exact sum."""
    n = len(weights)
    if n == 0 or total <= 0:
        return [0] * n
    pos_w = [max(0, w) for w in weights]
    w_sum = sum(pos_w)
    if w_sum <= 0:
        return [total] + [0] * (n - 1)
    parts = [(total * w) // w_sum for w in pos_w]
    if (rem := total - sum(parts)) > 0:
        for i in sorted(range(n), key=lambda k: (-pos_w[k], k))[:rem]:
            parts[i] += 1
    return parts


def _parse_slot_ts(slot_key: str, fallback_ts: float = 0.0) -> float:
    """Convert 'YYYY-MM-DDTHH' in DISPLAY_TZ to UTC epoch seconds."""
    s = str(slot_key or "").strip()
    if len(s) >= 13 and s[10] in ("T", " ") and s[11:13].isdigit():
        try:
            return datetime.strptime(f"{s[:10]} {s[11:13]}", "%Y-%m-%d %H").replace(tzinfo=DISPLAY_TZ).timestamp()
        except ValueError:
            pass
    if len(s) >= 10:
        return _fin(_parse_iso_ts(f"{s[:10]}T12:00:00Z", fallback_ts), fallback_ts)
    return fallback_ts


def _build_bin_index(
    dates: list[str], slot_groups: list[list[str]] | None,
) -> tuple[dict[str, int], dict[str, int], dict[str, list[tuple[int, int]]]]:
    """Build slot_1h -> bin_idx, daily date -> bin_idx, and per-day bin lists."""
    n_bins = len(dates)
    slot_idx: dict[str, int] = {}
    day_only_idx: dict[str, int] = {}
    day_bins: dict[str, list[tuple[int, int]]] = {}
    for idx, grp in enumerate(slot_groups or ()):
        if idx >= n_bins:
            break
        if isinstance(grp, (list, tuple)):
            for sk in grp:
                if sk_s := str(sk or "").strip():
                    slot_idx[sk_s] = idx
    for idx, raw_lbl in enumerate(dates):
        lbl = str(raw_lbl or "").strip()
        if len(lbl) == 10 and lbl[4] == "-" and lbl[7] == "-":
            day_only_idx.setdefault(lbl, idx)
            day_bins.setdefault(lbl, []).append((-1, idx))
        elif len(lbl) >= 13 and lbl[4] == "-" and lbl[7] == "-" and lbl[10] in (" ", "T") and lbl[11:13].isdigit():
            d_part, hr_i = lbl[:10], int(lbl[11:13])
            slot_idx.setdefault(f"{d_part}T{hr_i:02d}", idx)
            day_bins.setdefault(d_part, []).append((hr_i, idx))
        elif len(lbl) >= 10 and lbl[4] == "-" and lbl[7] == "-":
            day_bins.setdefault(lbl[:10], []).append((-1, idx))
    return slot_idx, day_only_idx, day_bins


def _ts_to_loc(ts: float) -> datetime | None:
    """Convert finite epoch seconds to DISPLAY_TZ datetime, returning None on invalid/overflowing timestamps."""
    if ts <= 0.0:
        return None
    try:
        return datetime.fromtimestamp(ts, tz=DISPLAY_TZ)
    except (ValueError, OverflowError, OSError):
        return None


def _resolve_bin_idx(
    day_s: str, ts: float, slot_idx: dict[str, int],
    day_only_idx: dict[str, int], day_bins: dict[str, list[tuple[int, int]]],
) -> int | None:
    """Resolve a turn's (date, ts) into an exact bin index in 0..len(dates)-1."""
    s1, ts_day, ts_hr = "", day_s, 12
    if (dt_loc := _ts_to_loc(ts)) is not None:
        ts_day, ts_hr = dt_loc.strftime("%Y-%m-%d"), dt_loc.hour
        s1 = f"{ts_day}T{ts_hr:02d}"
    elif day_s:
        s1 = f"{day_s}T12"
    if s1 and s1 in slot_idx and (not day_s or ts_day == day_s):
        return slot_idx[s1]
    if day_s and day_s in day_only_idx:
        return day_only_idx[day_s]
    if day_s and (bins := day_bins.get(day_s)):
        if len(bins) == 1:
            return bins[0][1]
        if dt_loc is not None and ts_day == day_s:
            return min(bins, key=lambda pair: (abs(pair[0] - ts_hr) if pair[0] >= 0 else 99, pair[1]))[1]
        return bins[-1][1]
    return slot_idx.get(s1) if s1 else None


def _resolve_turn_model(
    raw_mk: str, *, cdata: dict[str, Any], raw_role: str, role_key: str, root_cid: str,
    day_s: str, parent_model_map: dict[str, str], main_mk: str, main_switch_date: str,
    agent_target_map: dict[str, str], is_sub: bool,
) -> str:
    """Resolve canonical model key while preserving retired model keys."""
    if raw_s := str(raw_mk or "").strip():
        raw_low = raw_s.lower()
        pre_dec1 = len(day_s) >= 10 and day_s[:10] < "2026-12-01"
        if raw_low in _RETIRED_MODEL_KEYS:
            return raw_low
        if raw_low in ("flash", "flash_lite"):
            return "flash_3_8" if pre_dec1 else "hydrogen"
        if raw_low == "pro":
            return "argon" if pre_dec1 else "carbon"
        return classify_model_key(raw_s, raw_role)
    return _resolve_fallback_model(
        cdata, raw_role, role_key, root_cid, day_s,
        parent_model_map, main_mk, main_switch_date, agent_target_map, is_subagent=is_sub,
    )


def _resolve_turn_effort(raw_effort: str, raw_mk: str, role_key: str, cdata: dict[str, Any]) -> str:
    """Map turn effort to 'H', 'M', or 'L', falling back to canonical role effort or 'M'."""
    role_eff = str((CANONICAL_ROLE_SPECS.get(role_key) or {}).get("effort") or "")
    eff = _resolve_step_effort(str(raw_effort or ""), "")
    if not eff:
        eff = _resolve_step_effort(str(raw_mk or ""), role_eff)
    if not eff:
        eff = _resolve_step_effort(str(cdata.get("job_model") or ""), role_eff)
    return eff if eff in _TIERS else "M"


def _split_item_by_models(
    day_s: str, ts: float, st: int, tk: int, cs: int,
    m_counts: Any, m_toks: Any, m_cost: Any,
) -> list[dict[str, Any]]:
    """Split one legacy slot or day aggregate across its model counts proportionally."""
    mc_d = m_counts if isinstance(m_counts, dict) else {}
    pos_m = [(str(k), max(0, _sint(v))) for k, v in mc_d.items() if max(0, _sint(v)) > 0]
    if not pos_m:
        return [{"date": day_s, "ts": ts, "steps": st, "tokens": tk, "cost_micros": cs, "model_key": "", "effort": ""}]
    weights = [v for _, v in pos_m]
    st_parts = _alloc_int(st, weights)
    mt_d = m_toks if isinstance(m_toks, dict) else {}
    mc_map = m_cost if isinstance(m_cost, dict) else {}
    raw_tks = [max(0, _sint(mt_d.get(mk))) for mk, _ in pos_m]
    raw_css = [max(0, _sint(mc_map.get(mk))) for mk, _ in pos_m]
    tk_parts = raw_tks if sum(raw_tks) > 0 else _alloc_int(tk, weights)
    cs_parts = raw_css if sum(raw_css) > 0 else _alloc_int(cs, weights)
    return [
        {"date": day_s, "ts": ts, "steps": st_parts[i], "tokens": tk_parts[i], "cost_micros": cs_parts[i], "model_key": mk_r, "effort": ""}
        for i, (mk_r, _) in enumerate(pos_m)
    ]


def _extract_legacy_turns(
    cdata: dict[str, Any], *, s_iso: str, e_iso: str, meta_ts: float,
) -> list[dict[str, Any]]:
    """Build synthetic turn records from legacy slot_1h_steps / day_models caches."""
    s1_steps = cdata.get("slot_1h_steps") if isinstance(cdata.get("slot_1h_steps"), dict) else {}
    dm_src = cdata.get("day_models") if isinstance(cdata.get("day_models"), dict) and cdata.get("day_models") else (
        cdata.get("explicit_day_models") if isinstance(cdata.get("explicit_day_models"), dict) else {}
    )
    d_toks = cdata.get("day_tokens") if isinstance(cdata.get("day_tokens"), dict) else {}
    d_cost = cdata.get("day_cost_micros") if isinstance(cdata.get("day_cost_micros"), dict) else {}
    in_slots = sorted(
        (str(sk), max(0, _sint(st))) for sk, st in s1_steps.items()
        if len(str(sk)) >= 10 and max(0, _sint(st)) > 0
        and (not s_iso or str(sk)[:10] >= s_iso) and (not e_iso or str(sk)[:10] <= e_iso)
    )
    turns: list[dict[str, Any]] = []
    if in_slots:
        s1_toks = cdata.get("slot_1h_tokens") if isinstance(cdata.get("slot_1h_tokens"), dict) else {}
        s1_cost = cdata.get("slot_1h_cost_micros") if isinstance(cdata.get("slot_1h_cost_micros"), dict) else {}
        s1_models = cdata.get("slot_1h_models") if isinstance(cdata.get("slot_1h_models"), dict) else {}
        s1_mtoks = cdata.get("slot_1h_model_tokens") if isinstance(cdata.get("slot_1h_model_tokens"), dict) else {}
        s1_mcost = cdata.get("slot_1h_model_cost_micros") if isinstance(cdata.get("slot_1h_model_cost_micros"), dict) else {}
        day_slot_sums: dict[str, int] = {}
        for sk, st in in_slots:
            day_slot_sums[sk[:10]] = day_slot_sums.get(sk[:10], 0) + st
        for sk, sl_st in in_slots:
            day_s = sk[:10]
            day_sum = max(1, day_slot_sums.get(day_s, sl_st))
            sl_tk = max(0, _sint(s1_toks[sk])) if sk in s1_toks else (max(0, _sint(d_toks.get(day_s))) * sl_st) // day_sum
            sl_cs = max(0, _sint(s1_cost[sk])) if sk in s1_cost else (max(0, _sint(d_cost.get(day_s))) * sl_st) // day_sum
            m_src = s1_models.get(sk) if isinstance(s1_models.get(sk), dict) else dm_src.get(day_s)
            turns.extend(_split_item_by_models(day_s, _parse_slot_ts(sk, meta_ts), sl_st, sl_tk, sl_cs, m_src, s1_mtoks.get(sk), s1_mcost.get(sk)))
        return turns
    d_steps = cdata.get("day_steps") if isinstance(cdata.get("day_steps"), dict) else {}
    d_mtoks = cdata.get("day_model_tokens") if isinstance(cdata.get("day_model_tokens"), dict) else {}
    d_mcost = cdata.get("day_model_cost_micros") if isinstance(cdata.get("day_model_cost_micros"), dict) else {}
    for day_s in sorted({str(k)[:10] for k in (*dm_src.keys(), *d_steps.keys()) if len(str(k)) >= 10}):
        if (s_iso and day_s < s_iso) or (e_iso and day_s > e_iso):
            continue
        d_st, d_tk, d_cs = max(0, _sint(d_steps.get(day_s))), max(0, _sint(d_toks.get(day_s))), max(0, _sint(d_cost.get(day_s)))
        items = _split_item_by_models(day_s, _parse_slot_ts(f"{day_s}T12", meta_ts), d_st, d_tk, d_cs, dm_src.get(day_s), d_mtoks.get(day_s), d_mcost.get(day_s))
        turns.extend(it for it in items if it["steps"] > 0 or it["tokens"] > 0 or it["cost_micros"] > 0)
    return turns


def _pct1(num: int, den: int) -> float:
    """Return percentage rounded to 1 decimal place, or 0.0 when denominator is 0."""
    return round((num * 100.0) / den, 1) if den > 0 else 0.0


def _build_window_summary(
    steps: int, tokens: int, cost_micros: int, runs: int,
    tot_steps: int, tot_tokens: int, tot_cost: int, tot_runs: int, is_live: bool,
) -> dict[str, Any]:
    """Build normalized 5h or 7d summary dict with share percentages against section totals."""
    steps_pct = _pct1(steps, tot_steps)
    return {
        "steps": steps, "tokens": tokens, "cost_micros": cost_micros, "runs": runs,
        "steps_pct": steps_pct, "tokens_pct": _pct1(tokens, tot_tokens),
        "cost_pct": _pct1(cost_micros, tot_cost), "runs_pct": _pct1(runs, tot_runs),
        "share_pct": steps_pct, "live": is_live,
    }


def _resolve_model_label(mk: str, specs: dict[str, dict[str, Any]]) -> str:
    """Resolve human-readable short model label from MODEL_SHORT_LABELS or model specs."""
    if lbl := MODEL_SHORT_LABELS.get(mk):
        return lbl
    spec = specs.get(mk)
    if isinstance(spec, dict):
        return str(spec.get("short_label") or spec.get("label") or mk)
    return mk


def _finalize_section(
    by_key: dict[str, dict[str, dict[str, Any]]], preferred_order: list[str] | None = None,
    *, is_live: bool = False, sub_tier_models: dict[tuple[str, str], Counter[str]] | None = None,
    specs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Filter empty keys, attach 5h/7d window shares (and subagent dominant models), and sort keys."""
    active: dict[str, dict[str, dict[str, Any]]] = {}
    totals: dict[str, tuple[int, int]] = {}
    g5, g7 = [0, 0, 0, 0], [0, 0, 0, 0]
    for key, tmap in by_key.items():
        st_sum = sum(tmap[t]["steps"] for t in _TIERS)
        cs_sum = sum(tmap[t]["cost_micros"] for t in _TIERS)
        if st_sum + cs_sum + sum(tmap[t]["tokens"] + tmap[t]["runs"] for t in _TIERS) > 0:
            active[key] = tmap
            totals[key] = (st_sum, cs_sum)
            for t in _TIERS:
                b = tmap[t]
                g5[0] += b["steps_5h"]
                g5[1] += b["tokens_5h"]
                g5[2] += b["cost_micros_5h"]
                g5[3] += b["runs_5h"]
                g7[0] += b["steps_7d"]
                g7[1] += b["tokens_7d"]
                g7[2] += b["cost_micros_7d"]
                g7[3] += b["runs_7d"]
    for key, tmap in active.items():
        for t in _TIERS:
            b = tmap[t]
            s5, tk5, c5, r5 = b.pop("steps_5h", 0), b.pop("tokens_5h", 0), b.pop("cost_micros_5h", 0), b.pop("runs_5h", 0)
            s7, tk7, c7, r7 = b.pop("steps_7d", 0), b.pop("tokens_7d", 0), b.pop("cost_micros_7d", 0), b.pop("runs_7d", 0)
            w5 = _build_window_summary(s5, tk5, c5, r5, g5[0], g5[1], g5[2], g5[3], is_live)
            w7 = _build_window_summary(s7, tk7, c7, r7, g7[0], g7[1], g7[2], g7[3], is_live)
            b["last_5h"], b["last_7d"] = w5, w7
            b["share_5h_pct"], b["share_7d_pct"] = w5["steps_pct"], w7["steps_pct"]
            if sub_tier_models is not None and (b["runs"] > 0 or b["steps"] > 0):
                if cnt := sub_tier_models.get((key, t)):
                    dom_mk = min(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0]
                    b["dominant_model_key"] = dom_mk
                    b["dominant_model_label"] = _resolve_model_label(dom_mk, specs or {})
    ordered, seen = [], set()
    for pk in preferred_order or ():
        if (k_s := str(pk or "").strip()) in active and k_s not in seen:
            ordered.append(k_s)
            seen.add(k_s)
    ordered.extend(sorted((k for k in active if k not in seen), key=lambda k: (-totals[k][0], -totals[k][1], k)))
    return {"keys": ordered, "by_key": {k: active[k] for k in ordered}}


def build_difficulty_workload_payload(
    conv_cache: dict[str, dict[str, Any]] | None = None, db_convs: dict[str, dict[str, Any]] | None = None,
    projects_map: dict[str, dict[str, Any]] | None = None, trimmed_days: list[str] | None = None,
    slot_groups: list[list[str]] | None = None, dates: list[str] | None = None, s_iso: str = "", e_iso: str = "",
    target_pid: str = "", parent_model_map: dict[str, str] | None = None, main_mk: str = "hydrogen",
    main_switch_date: str = "", agent_target_map: dict[str, str] | None = None,
    model_series: dict[str, Any] | None = None, subagent_series: dict[str, Any] | None = None,
    now_ep: float = 0.0,
) -> dict[str, Any]:
    """Build H/M/L difficulty workload distributions and aligned bin series for models, subagents, projects & sessions."""
    eff_dates = list(dates if dates is not None else ((model_series or {}).get("dates") or (subagent_series or {}).get("dates") or trimmed_days or ()))
    n_bins = len(eff_dates)
    s_iso_s, e_iso_s, eff_pid = str(s_iso or "").strip()[:10], str(e_iso or "").strip()[:10], str(target_pid or "").strip()
    eff_now = _fin(now_ep, 0.0)
    is_live = eff_now > 0.0
    slot_idx, day_only_idx, day_bins = _build_bin_index(eff_dates, slot_groups)
    db_map = db_convs if isinstance(db_convs, dict) else {}
    proj_map = projects_map if isinstance(projects_map, dict) else {}
    pm_map = parent_model_map if isinstance(parent_model_map, dict) else {}
    at_map = agent_target_map if isinstance(agent_target_map, dict) else {}
    mod_by_key, sub_by_key, proj_by_key, sess_by_key = {}, {}, {}, {}
    sub_tier_models: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    project_last_ts: dict[str, float] = {}

    for cid, cdata in (conv_cache or {}).items():
        if not isinstance(cdata, dict):
            continue
        meta = db_map.get(cid) if isinstance(db_map.get(cid), dict) else {}
        is_sub = bool(meta.get("is_subagent")) or bool(str(meta.get("parent_id") or "").strip())
        raw_role = str(meta.get("agent_name") or "subagent").strip() if is_sub else "swarm-orchestrator"
        role_key = (resolve_canonical_role(raw_role) or raw_role.lower() or "subagent") if is_sub else "swarm-orchestrator"
        root_cid = resolve_root_conversation(str(cid), db_map) if is_sub else str(cid)
        root_meta = db_map.get(root_cid) if isinstance(db_map.get(root_cid), dict) else meta
        eff_meta = dict(root_meta) if root_meta else dict(meta)
        for fk in ("workspace", "project_id"):
            if not eff_meta.get(fk) and meta.get(fk):
                eff_meta[fk] = meta[fk]
        pid, _, _ = resolve_canonical_project(eff_meta, proj_map)
        if eff_pid and pid != eff_pid:
            continue
        meta_ts = _fin(meta.get("last_updated_ts"), 0.0) or _parse_iso_ts(str(meta.get("last_modified") or ""), 0.0) or _fin(cdata.get("mtime"), 0.0)
        sub_turns = cdata.get("sub_turns")
        turns = [t for t in sub_turns if isinstance(t, dict)] if (isinstance(sub_turns, list) and sub_turns) else _extract_legacy_turns(cdata, s_iso=s_iso_s, e_iso=e_iso_s, meta_ts=meta_ts)
        for t in turns:
            steps, tokens, cost_micros = max(0, _sint(t.get("steps"))), max(0, _sint(t.get("tokens"))), max(0, _sint(t.get("cost_micros")))
            if steps <= 0 and tokens <= 0 and cost_micros <= 0:
                continue
            ts = _fin(t.get("ts"), 0.0) or meta_ts
            day_s = str(t.get("date") or "").strip()[:10] or (dt_loc.strftime("%Y-%m-%d") if (dt_loc := _ts_to_loc(ts)) is not None else "")
            if (s_iso_s and day_s and day_s < s_iso_s) or (e_iso_s and day_s and day_s > e_iso_s):
                continue
            bin_idx = _resolve_bin_idx(day_s, ts, slot_idx, day_only_idx, day_bins)
            if n_bins > 0 and bin_idx is None:
                continue
            raw_mk = str(t.get("model_key") or "").strip()
            mk = _resolve_turn_model(raw_mk, cdata=cdata, raw_role=raw_role, role_key=role_key, root_cid=root_cid, day_s=day_s, parent_model_map=pm_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=at_map, is_sub=is_sub)
            eff = _resolve_turn_effort(str(t.get("effort") or ""), raw_mk, role_key, cdata)
            in_5h = in_7d = False
            if is_live and ts > 0.0:
                age = eff_now - ts
                in_5h = -300.0 <= age <= 18000.0
                in_7d = -300.0 <= age <= 604800.0
            _add_to_bucket(mod_by_key, mk, eff, n_bins, bin_idx, steps, tokens, cost_micros, in_5h=in_5h, in_7d=in_7d)
            _add_to_bucket(proj_by_key, pid, eff, n_bins, bin_idx, steps, tokens, cost_micros, in_5h=in_5h, in_7d=in_7d)
            if math.isfinite(ts) and ts > 0.0:
                project_last_ts[pid] = max(project_last_ts.get(pid, 0.0), ts)
            if is_sub:
                _add_to_bucket(sub_by_key, role_key, eff, n_bins, bin_idx, steps, tokens, cost_micros, in_5h=in_5h, in_7d=in_7d)
                if mk:
                    sub_tier_models[(role_key, eff)][mk] += steps if steps > 0 else 1
            if eff_pid:
                _add_to_bucket(sess_by_key, root_cid, eff, n_bins, bin_idx, steps, tokens, cost_micros, in_5h=in_5h, in_7d=in_7d)

    specs = get_model_specs_map()
    payload: dict[str, Any] = {
        "schema_version": 1, "tiers": list(_TIERS), "dates": eff_dates,
        "models": _finalize_section(mod_by_key, list((model_series or {}).get("keys") or ()), is_live=is_live),
        "subagents": _finalize_section(sub_by_key, list((subagent_series or {}).get("keys") or ()), is_live=is_live, sub_tier_models=sub_tier_models, specs=specs),
        "projects": _finalize_section(proj_by_key, is_live=is_live),
        "project_last_ts": {k: round(v, 3) for k, v in project_last_ts.items()},
    }
    if eff_pid:
        payload["sessions"] = _finalize_section(sess_by_key, is_live=is_live)
    return payload


def attach_difficulty_workload(
    bundle: dict[str, Any], *, conv_cache: dict[str, dict[str, Any]] | None = None,
    db_convs: dict[str, dict[str, Any]] | None = None, projects_map: dict[str, dict[str, Any]] | None = None,
    trimmed_days: list[str] | None = None, slot_groups: list[list[str]] | None = None, dates: list[str] | None = None,
    s_iso: str = "", e_iso: str = "", target_pid: str = "", parent_model_map: dict[str, str] | None = None,
    main_mk: str = "hydrogen", main_switch_date: str = "", agent_target_map: dict[str, str] | None = None,
    model_series: dict[str, Any] | None = None, subagent_series: dict[str, Any] | None = None,
    now_ep: float = 0.0,
) -> dict[str, Any]:
    """Compute difficulty_workload payload and attach it to bundle['difficulty_workload']."""
    ms = model_series if model_series is not None else (bundle.get("model_series") if isinstance(bundle.get("model_series"), dict) else None)
    ss = subagent_series if subagent_series is not None else (bundle.get("subagent_series") if isinstance(bundle.get("subagent_series"), dict) else None)
    vel_dates = (bundle.get("velocity_series") or {}).get("dates") if isinstance(bundle.get("velocity_series"), dict) else None
    per = bundle.get("period") if isinstance(bundle.get("period"), dict) else {}
    payload = build_difficulty_workload_payload(
        conv_cache=conv_cache, db_convs=db_convs, projects_map=projects_map, trimmed_days=trimmed_days, slot_groups=slot_groups,
        dates=(dates if dates is not None else vel_dates), s_iso=s_iso or str(per.get("start_date") or ""), e_iso=e_iso or str(per.get("end_date") or ""),
        target_pid=target_pid, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date,
        agent_target_map=agent_target_map, model_series=ms, subagent_series=ss, now_ep=now_ep,
    )
    bundle["difficulty_workload"] = payload
    return payload
