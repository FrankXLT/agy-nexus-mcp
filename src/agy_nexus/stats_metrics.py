#!/usr/bin/env python3
"""
agy_nexus.stats_metrics — Per-Run Subagent Range, Active-Day Project Range & Trailing-24h Helpers.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from agy_nexus.model_pricing import _BUILTIN_IMAGE_MODELS, SUNSET_REPLACEMENTS, classify_model_key_status, get_model_vendor_and_tier, resolve_rate_epoch
from agy_nexus.project_billing import enrich_model_rate_rows
from agy_nexus.role_aliases import CANONICAL_12_ROLES, CANONICAL_ROLE_SPECS, READONLY_CANONICAL_ROLES, SUBAGENT_11_ROLES, resolve_canonical_role
from agy_nexus.stats_budget_views import READONLY_SUBAGENT_ROLES, empty_rework_counters, extract_efficiency_fields, merge_rework_into
from agy_nexus.telemetry_scanner import DISPLAY_TZ


def compute_trailing_24h_slots(start_d: date, end_d: date, today: date, now_hour: int) -> tuple[bool, set[str]]:
    """Return (has_last_24h, slot_1h_keys) for the trailing 24 hours inside [start_d, end_d]."""
    if not (start_d <= today <= end_d):
        return False, set()
    s_iso, e_iso = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    today_iso = today.strftime("%Y-%m-%d")
    yest_iso = (today - timedelta(days=1)).strftime("%Y-%m-%d")
    slots: set[str] = set()
    for h in range(24):
        sl = f"{today_iso}T{h:02d}" if h <= now_hour else f"{yest_iso}T{h:02d}"
        if s_iso <= sl[:10] <= e_iso:
            slots.add(sl)
    return True, slots


def sum_slots_in_set(slot_map: dict[str, int] | None, slots: set[str]) -> int:
    """Sum integer slot counters for keys present in slots."""
    if not slot_map or not slots:
        return 0
    return sum(int(slot_map.get(sl, 0)) for sl in slots)


def slot_key_epoch(slot_map: dict[str, Any] | None, tz: Any) -> float:
    """Parse latest YYYY-MM-DDTHH slot key into epoch seconds as a chronological fallback."""
    if not slot_map:
        return 0.0
    valid = [str(k)[:13] for k in slot_map if len(str(k)) >= 13 and str(k)[10] == "T"]
    if not valid:
        return 0.0
    try:
        dt = datetime.strptime(max(valid), "%Y-%m-%dT%H").replace(tzinfo=tz)
        return dt.timestamp()
    except Exception:
        return 0.0


def _record_role_provenance(rec: dict[str, Any], role: str | None) -> str:
    """Resolve role to canonical form, update rec['role'], and record any legacy alias."""
    raw = str(role or "").strip()
    if not (canon := resolve_canonical_role(raw)):
        return ""
    rec["role"] = canon
    norm_raw = raw.lower().replace("_", "-")[:-3] if raw.lower().endswith(".md") else raw.lower().replace("_", "-")
    if norm_raw and norm_raw != canon and isinstance((aliases := rec.setdefault("legacy_aliases", [])), list) and norm_raw not in aliases:
        aliases.append(norm_raw)
    return canon


def init_subagent_role_record(role: str | None = None) -> dict[str, Any]:
    """Return a clean zero-initialized subagent role accumulator with per-run range tracking."""
    rec: dict[str, Any] = {
        "runs": 0, "steps": 0, "tokens": 0, "cost_usd_micros": 0, "errors": 0,
        "min_steps_per_run": 0, "max_steps_per_run": 0, "last_run_steps": 0,
        "min_tokens_per_run": 0, "max_tokens_per_run": 0, "last_run_tokens": 0,
        "min_cost_micros_per_run": 0, "max_cost_micros_per_run": 0, "last_run_cost_micros": 0,
        "over_120_runs": 0, "_latest_ts": -1.0, "legacy_aliases": [],
        "rework_counters": empty_rework_counters(), "surviving_edited_lines": 0, "has_survival_data": False, "_edited_file_hashes": set(),
    }
    if role:
        _record_role_provenance(rec, role)
    return rec


def fold_subagent_run_sample(
    rec: dict[str, Any], steps: int, tokens: int, cost_micros: int, *,
    run_ts: float = 0.0, over_120: bool = False, role: str | None = None, errors: int = 0,
) -> None:
    """Fold one subagent run into role totals, min/max per-run bounds, >120-step flag, and latest run."""
    if role:
        _record_role_provenance(rec, role)
    st_i, tk_i, cm_i = max(0, int(steps)), max(0, int(tokens)), max(0, int(cost_micros))
    prev_runs = int(rec.get("runs") or 0)
    rec["runs"], rec["steps"], rec["tokens"], rec["cost_usd_micros"] = prev_runs + 1, int(rec.get("steps") or 0) + st_i, int(rec.get("tokens") or 0) + tk_i, int(rec.get("cost_usd_micros") or 0) + cm_i
    if errors or "errors" in rec:
        rec["errors"] = int(rec.get("errors") or 0) + max(0, int(errors))
    if over_120 or st_i > 120:
        rec["over_120_runs"] = int(rec.get("over_120_runs") or 0) + 1
    for k_min, k_max, val in (("min_steps_per_run", "max_steps_per_run", st_i), ("min_tokens_per_run", "max_tokens_per_run", tk_i), ("min_cost_micros_per_run", "max_cost_micros_per_run", cm_i)):
        if prev_runs == 0:
            rec[k_min], rec[k_max] = val, val
        else:
            p_min, p_max = rec.get(k_min), rec.get(k_max)
            rec[k_min] = val if p_min is None else min(int(p_min), val)
            rec[k_max] = val if p_max is None else max(int(p_max), val)
    ts_val = float(run_ts or 0.0)
    if prev_runs == 0 or ts_val >= float(rec.get("_latest_ts", -1.0)):
        rec["_latest_ts"] = ts_val
        rec["last_run_steps"], rec["last_run_tokens"], rec["last_run_cost_micros"] = st_i, tk_i, cm_i


def _merge_recent_models(dst: dict[str, Any], src_rm: Any) -> None:
    """Deep-copy and merge src recent_models window lists into dst without aliasing."""
    if not isinstance(src_rm, dict) or not isinstance((dst_rm := dst.setdefault("recent_models", {})), dict):
        return
    for wk, src_items in (it for it in src_rm.items() if isinstance(it[1], list)):
        merged = [deepcopy(x) for x in (dst_rm.get(wk) if isinstance(dst_rm.get(wk), list) else ()) if isinstance(x, dict)]
        by_mk = {str(x["model_key"]): x for x in merged if x.get("model_key")}
        for item in (x for x in src_items if isinstance(x, dict)):
            if (mk := str(item.get("model_key") or "")) and mk in by_mk:
                ex = by_mk[mk]
                for kf in ("steps", "tokens", "cost_micros"):
                    if kf in ex or kf in item:
                        ex[kf] = int(ex.get(kf) or 0) + int(item.get(kf) or 0)
                if "cost_micros" in ex:
                    ex.update({ck: round(max(0, int(ex["cost_micros"])) / 1_000_000.0, 2) for ck in ("est_cost_usd", "api_retail_usd") if ck in ex})
            else:
                merged.append(cp := deepcopy(item))
                if mk:
                    by_mk[mk] = cp
        tot_st, tot_tk = sum(max(0, int(x.get("steps") or 0)) for x in merged), sum(max(0, int(x.get("tokens") or 0)) for x in merged)
        for x in (x for x in merged if "pct" in x or tot_st > 0 or tot_tk > 0):
            st_i, tk_i = max(0, int(x.get("steps") or 0)), max(0, int(x.get("tokens") or 0))
            x["pct"] = round((st_i / tot_st) * 100.0, 1) if tot_st > 0 else (round((tk_i / tot_tk) * 100.0, 1) if tot_tk > 0 else 0.0)
        dst_rm[wk] = sorted(merged, key=lambda x: (-int(x.get("steps") or 0), -int(x.get("tokens") or 0), -int(x.get("cost_micros") or 0), str(x.get("model_key") or "")))


def merge_subagent_role_stats(dst: dict[str, Any], src: dict[str, Any], *, role: str | None = None) -> None:
    """Merge an archived/secondary subagent role accumulator into dst preserving min/max/latest."""
    if (src_runs := int(src.get("runs") or 0)) <= 0:
        return
    if raw_role := (role or (str(src.get("role")) if src.get("role") else None)):
        _record_role_provenance(dst, raw_role)
    for al in src.get("legacy_aliases") or ():
        if (al_s := str(al or "").strip()) and al_s != dst.get("role") and isinstance((aliases := dst.setdefault("legacy_aliases", [])), list) and al_s not in aliases:
            aliases.append(al_s)
    dst_runs = int(dst.get("runs") or 0)
    dst["runs"], dst["steps"], dst["tokens"] = dst_runs + src_runs, int(dst.get("steps") or 0) + int(src.get("steps") or 0), int(dst.get("tokens") or 0) + int(src.get("tokens") or 0)
    dst["cost_usd_micros"], dst["over_120_runs"] = int(dst.get("cost_usd_micros") or 0) + int(src.get("cost_usd_micros") or 0), int(dst.get("over_120_runs") or 0) + int(src.get("over_120_runs") or 0)
    if "errors" in src or "errors" in dst:
        dst["errors"] = int(dst.get("errors") or 0) + max(0, int(src.get("errors") or 0))
    for k_min, k_max in (("min_steps_per_run", "max_steps_per_run"), ("min_tokens_per_run", "max_tokens_per_run"), ("min_cost_micros_per_run", "max_cost_micros_per_run")):
        if (s_min_raw := src.get(k_min)) is not None:
            s_min, d_min_raw = int(s_min_raw), dst.get(k_min)
            dst[k_min] = s_min if (dst_runs == 0 or d_min_raw is None) else min(int(d_min_raw), s_min)
        if (s_max_raw := src.get(k_max)) is not None:
            dst[k_max] = max(int(dst.get(k_max) or 0), int(s_max_raw))
    src_ts = float(src.get("_latest_ts", -1.0))
    if dst_runs == 0 or src_ts >= float(dst.get("_latest_ts", -1.0)):
        dst["_latest_ts"] = src_ts
        for lk in ("last_run_steps", "last_run_tokens", "last_run_cost_micros"):
            dst[lk] = int(src.get(lk) or 0)
    _merge_recent_models(dst, src.get("recent_models"))
    merge_rework_into(dst, src.get("rework_counters"), surv=src.get("surviving_edited_lines"), has_surv=bool(src.get("has_survival_data")), file_hashes=src.get("_edited_file_hashes"))


def compute_daily_range_metrics(
    s1_steps: dict[str, int], s1_toks: dict[str, int], s1_cost: dict[str, int], l24_slots: set[str], has_l24: bool, *,
    fallback_steps: int = 0, fallback_tokens: int = 0, fallback_cost_micros: int = 0,
) -> dict[str, Any]:
    """Compute active-day min/avg/max and trailing-24h metrics across steps, tokens, and USD."""
    d_st, d_tk, d_cm = {}, {}, {}
    for dst_m, src_m in ((d_st, s1_steps), (d_tk, s1_toks), (d_cm, s1_cost)):
        for sl_k, v in (src_m or {}).items():
            dst_m[sl_k[:10]] = dst_m.get(sl_k[:10], 0) + int(v or 0)
    days = [d for d in (set(d_st) | set(d_tk) | set(d_cm)) if d_st.get(d, 0) > 0 or d_tk.get(d, 0) > 0 or d_cm.get(d, 0) > 0]
    if not days and (fallback_steps > 0 or fallback_tokens > 0 or fallback_cost_micros > 0):
        st_v, tk_v, usd_v = int(fallback_steps), int(fallback_tokens), round(int(fallback_cost_micros) / 1_000_000.0, 4)
        return {
            "active_days": 1, "min_daily_steps": st_v, "avg_daily_steps": float(st_v), "max_daily_steps": st_v,
            "min_daily_tokens": tk_v, "avg_daily_tokens": tk_v, "max_daily_tokens": tk_v,
            "min_daily_cost_usd": usd_v, "avg_daily_cost_usd": usd_v, "max_daily_cost_usd": usd_v,
            "has_last_24h": has_l24, "last_24h_steps": 0 if has_l24 else None, "last_24h_tokens": 0 if has_l24 else None, "last_24h_cost_usd": 0.0 if has_l24 else None,
        }
    n_days, denom = len(days), max(1, len(days))
    st_vals, tk_vals, cm_vals = [d_st.get(d, 0) for d in days] or [0], [d_tk.get(d, 0) for d in days] or [0], [d_cm.get(d, 0) for d in days] or [0]
    l24_st = sum_slots_in_set(s1_steps, l24_slots) if has_l24 else None
    l24_tk = sum_slots_in_set(s1_toks, l24_slots) if has_l24 else None
    l24_cm = sum_slots_in_set(s1_cost, l24_slots) if has_l24 else None
    return {
        "active_days": n_days, "min_daily_steps": min(st_vals), "avg_daily_steps": round(sum(st_vals) / denom, 1) if n_days else 0.0, "max_daily_steps": max(st_vals),
        "min_daily_tokens": min(tk_vals), "avg_daily_tokens": round(sum(tk_vals) / denom) if n_days else 0, "max_daily_tokens": max(tk_vals),
        "min_daily_cost_usd": round(min(cm_vals) / 1_000_000.0, 4), "avg_daily_cost_usd": round((sum(cm_vals) / denom) / 1_000_000.0, 4) if n_days else 0.0, "max_daily_cost_usd": round(max(cm_vals) / 1_000_000.0, 4),
        "has_last_24h": has_l24, "last_24h_steps": l24_st, "last_24h_tokens": l24_tk,
        "last_24h_cost_usd": round(l24_cm / 1_000_000.0, 4) if l24_cm is not None else None,
    }


_CANON_MODEL_LABELS: dict[str, str] = {
    "carbon": "Gemini 4 Carbon", "hydrogen": "Gemini 4 Hydrogen", "helium": "Gemini Helium",
    "neon": "Gemini 4 Neon", "argon": "Gemini 4 Argon", "flash_3_8": "Gemini 3.8 Flash",
    "claude_sonnet_5_5": "Claude Sonnet 5.5", "claude_opus_5_5": "Claude Opus 5.5", "gpt_oss_120b": "GPT-OSS 120B",
}


def get_canonical_model_labels(fallback: dict[str, str] | None = None) -> dict[str, str]:
    """Return canonical full model labels keyed by model_key, preserving any custom fallback keys."""
    return {**(fallback or {}), **_CANON_MODEL_LABELS}


def normalize_share_pcts(weights: list[int]) -> list[float]:
    """Allocate 100.0% across integer weights to 0.1% precision via largest-remainder rounding."""
    if not (n := len(weights)):
        return []
    safe_w = [max(0, int(w)) for w in weights]
    if (tot_w := sum(safe_w)) <= 0:
        return [0.0] * n
    floors = [(1000 * w) // tot_w for w in safe_w]
    if (rem := 1000 - sum(floors)) > 0:
        for i in sorted(range(n), key=lambda k: (-((1000 * safe_w[k]) % tot_w), -safe_w[k], k))[:rem]:
            floors[i] += 1
    return [round(v / 10.0, 1) for v in floors]


def _apply_canon_subagent_labels(adj: dict[str, Any], recent_models: Any, dom_mk: str, canon_labels: dict[str, str]) -> None:
    """Apply canonical full model labels to adjudication fields and optional recent_models entries."""
    act_mk = str(adj.get("actual_model_key") or dom_mk)
    adj["actual_model_label"] = canon_labels.get(act_mk, str(adj.get("actual_model_label") or act_mk))
    int_keys = [str(k) for k in (adj.get("intended_model_keys") or ()) if str(k)] or ([str(adj["intended_model_key"])] if adj.get("intended_model_key") else [])
    if int_keys:
        adj["intended_model_label"] = " / ".join(canon_labels.get(k, k) for k in int_keys)
    for sh in adj.get("actual_model_shares") or ():
        if isinstance(sh, dict):
            sh["label"] = canon_labels.get(str(sh.get("key") or ""), str(sh.get("label") or ""))
    if isinstance(recent_models, dict):
        for items in recent_models.values():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        mk_i = str(item.get("model_key") or "")
                        item["label"] = canon_labels.get(mk_i, str(item.get("label") or mk_i))


_CANON_ROLE_ORDER: dict[str, int] = {role: idx for idx, role in enumerate(CANONICAL_12_ROLES)}


def _rollup_subagent_agg_by_canonical_role(agg: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, int]], dict[str, bool], dict[str, dict[str, int]], dict[str, dict[str, int]], dict[str, dict[str, int]]]:
    """Roll up raw/legacy subagent accumulators into canonical 12-role keys without altering model counters."""
    roles: dict[str, dict[str, Any]] = {}
    for raw_rk, raw_rv in (agg.get("subagent_roles") or {}).items():
        canon_rk = resolve_canonical_role(raw_rk) or str(raw_rk)
        dst = roles.setdefault(canon_rk, init_subagent_role_record(canon_rk))
        _record_role_provenance(dst, raw_rk)
        if isinstance(raw_rv, dict):
            merge_subagent_role_stats(dst, raw_rv, role=raw_rk)
    votes: dict[str, dict[str, int]] = {}
    for raw_rk, vmap in (agg.get("role_model_votes") or {}).items():
        dv = votes.setdefault(resolve_canonical_role(raw_rk) or str(raw_rk), {})
        for mk, cnt in (vmap or {}).items():
            dv[mk] = dv.get(mk, 0) + int(cnt or 0)
    inh = {resolve_canonical_role(rk) or str(rk): True for rk, flag in (agg.get("role_inherited") or {}).items() if flag}
    s1_out: list[dict[str, dict[str, int]]] = []
    for sk in ("s1_sub_steps", "s1_sub_toks", "s1_sub_cost"):
        ms: dict[str, dict[str, int]] = {}
        for raw_rk, smap in (agg.get(sk) or {}).items():
            ds = ms.setdefault(resolve_canonical_role(raw_rk) or str(raw_rk), {})
            for sl_k, sv in (smap or {}).items():
                ds[sl_k] = ds.get(sl_k, 0) + int(sv or 0)
        s1_out.append(ms)
    return roles, votes, inh, s1_out[0], s1_out[1], s1_out[2]


def _resolve_effective_role_spec(rk: str, agent_role_specs: dict[str, dict[str, Any]] | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Return (canonical_spec, effective_adjudication_spec) for a canonical or ad-hoc role."""
    canon_rk = resolve_canonical_role(rk) or rk
    c_spec = CANONICAL_ROLE_SPECS.get(canon_rk)
    file_spec = (agent_role_specs or {}).get(canon_rk.lower()) or (agent_role_specs or {}).get(rk.lower())
    if c_spec is None:
        return None, file_spec
    def_mk = str(c_spec["default_model_key"])
    return c_spec, {
        "yaml_model": str((file_spec or {}).get("yaml_model") or ""), "is_inherit": bool((file_spec or {}).get("is_inherit")),
        "intended_model_keys": [def_mk], "intended_model_key": def_mk, "intended_model_label": str(c_spec["targetModel"]),
        "is_main_agent": not bool(c_spec.get("is_subagent", True)), "is_subagent": bool(c_spec.get("is_subagent", True)),
        "is_read_only": canon_rk in READONLY_CANONICAL_ROLES,
    }


def build_subagent_list_rows(
    agg: dict[str, Any], act_d: int, act_w: float, l24_slots: set[str], has_l24: bool, *,
    resolve_model_fn: Any, short_labels: dict[str, str], e_iso: str, parent_model_map: dict[str, str],
    main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], agent_role_specs: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Format subagent role accumulators with per-run min/avg/max/latest, >120 flags, trailing 24h & intended-vs-actual adjudication."""
    from agy_nexus.catalog_report import build_subagent_adjudication

    canon_labels = get_canonical_model_labels(short_labels)
    rolled_roles, rolled_votes, rolled_inh, s1_steps, s1_toks, s1_cost = _rollup_subagent_agg_by_canonical_role(agg)
    sorted_roles = sorted(rolled_roles.items(), key=lambda kv: (-int(kv[1].get("steps", 0)), _CANON_ROLE_ORDER.get(kv[0], 999), kv[0]))
    shares_pct = normalize_share_pcts([int(rv.get("steps", 0)) for _, rv in sorted_roles])
    out: list[dict[str, Any]] = []
    for idx, (rk, rv) in enumerate(sorted_roles):
        rv.pop("_latest_ts", None); rv.pop("_edited_file_hashes", None); rv.pop("role", None)
        tk, st_s, runs, cm_s = int(rv.get("tokens", 0)), int(rv.get("steps", 0)), int(rv.get("runs", 0)), int(rv.get("cost_usd_micros", 0))
        votes = rolled_votes.get(rk) or {}
        dom_mk = max(votes.items(), key=lambda kv: kv[1])[0] if votes else resolve_model_fn(rk, "", parent_model_map, main_mk, main_switch_date, e_iso, agent_target_map)[0]
        c_spec, eff_spec = _resolve_effective_role_spec(rk, agent_role_specs)
        is_reg = rk in SUBAGENT_11_ROLES
        is_read_only = bool((eff_spec and eff_spec.get("is_read_only")) or rk.lower() in READONLY_SUBAGENT_ROLES or resolve_canonical_role(rk) in READONLY_CANONICAL_ROLES)
        adj = build_subagent_adjudication(rk, votes, dom_mk, bool(rolled_inh.get(rk)), eff_spec, short_labels)
        _apply_canon_subagent_labels(adj, rv.get("recent_models"), dom_mk, canon_labels)
        raw_tgt = str((agent_target_map or {}).get(rk) or "").strip()
        cand_mk, tgt_ok = classify_model_key_status(raw_tgt, "") if (is_reg and raw_tgt and raw_tgt.lower() != "inherit") else ("", False)
        tgt_mk = cand_mk if (tgt_ok and cand_mk in canon_labels) else (raw_tgt if (raw_tgt and raw_tgt.lower() != "inherit" and raw_tgt in canon_labels) else "")
        eff_mk = (tgt_mk or str(CANONICAL_ROLE_SPECS[rk]["default_model_key"])) if is_reg else dom_mk
        extra_cnt = len({k for k, v in votes.items() if v > 0} - {eff_mk})
        dom_lbl, denom = canon_labels.get(eff_mk, eff_mk), max(1, runs)
        l24_st = sum_slots_in_set(s1_steps.get(rk), l24_slots) if has_l24 else None
        l24_tk = sum_slots_in_set(s1_toks.get(rk), l24_slots) if has_l24 else None
        l24_cm = sum_slots_in_set(s1_cost.get(rk), l24_slots) if has_l24 else None
        eff_fields = extract_efficiency_fields(rv.get("rework_counters"), steps=st_s, surviving_lines=rv.get("surviving_edited_lines"), has_survival_data=rv.get("has_survival_data"), is_read_only=is_read_only, include_step_read=True)
        rv.update({
            "tok_per_day": round(tk / act_d), "tok_per_week": round(tk / act_w),
            "avg_steps_per_run": round(st_s / denom, 1), "avg_tokens_per_run": round(tk / denom), "avg_cost_usd_per_run": round((cm_s / denom) / 1_000_000.0, 4),
            "min_cost_usd_per_run": round(int(rv.get("min_cost_micros_per_run", 0)) / 1_000_000.0, 4),
            "max_cost_usd_per_run": round(int(rv.get("max_cost_micros_per_run", 0)) / 1_000_000.0, 4),
            "last_run_cost_usd": round(int(rv.get("last_run_cost_micros", 0)) / 1_000_000.0, 4),
            "cost_usd_micros": cm_s, "est_cost_usd": round(cm_s / 1_000_000.0, 2),
            "share_pct": shares_pct[idx], "is_registered": is_reg, "is_read_only": is_read_only,
            "role_mode": "RO" if is_read_only else "RW", "dominant_model_key": eff_mk, "dominant_model_label": dom_lbl,
            "target_model_key": eff_mk, "target_model_label": dom_lbl, "extra_model_count": extra_cnt,
            "target_model": str(c_spec["targetModel"]) if c_spec else str(adj.get("intended_model_label") or ""),
            "effort": str(c_spec["effort"]) if c_spec else "", "tool_class": str(c_spec["tool_class"]) if c_spec else ("RO" if is_read_only else "RW"),
            "pool": str(c_spec["pool"]) if c_spec else "", "legacy_aliases": sorted(str(a) for a in (rv.get("legacy_aliases") or []) if a),
            "errors": int(rv.get("errors") or 0), **adj, **eff_fields, "has_last_24h": has_l24,
            "last_24h_steps": l24_st, "last_24h_tokens": l24_tk, "last_24h_cost_usd": round(l24_cm / 1_000_000.0, 4) if l24_cm is not None else None,
        })
        out.append({"role": rk, **rv})
    return out


def _normalize_pool_label(pool: str, pool_key: str) -> str:
    """Normalize pool display labels (e.g. 'Google 20x'/'Partner 1x') to clean 'Google' or 'Partner'."""
    p_clean = pool.strip()
    p_low, pk_low = p_clean.lower(), pool_key.strip().lower()
    if pk_low == "google" or "google" in p_low:
        return "Google"
    if pk_low in ("claude", "partner", "openai") or "partner" in p_low or "claude" in p_low:
        return "Partner"
    return p_clean or "Unknown"


def _resolve_vendor_family(mk: str, sp: dict[str, Any], pool_key: str) -> str:
    """Resolve model vendor family to `'google'` or `'partner'`."""
    vt = get_model_vendor_and_tier(mk)
    raw_vt = vt[0] if isinstance(vt, (tuple, list)) and vt else (vt.get("vendor_family") if isinstance(vt, dict) else "")
    raw_vf = str(raw_vt or sp.get("vendor_family") or pool_key or "google").strip().lower()
    return "google" if "google" in raw_vf else "partner"


def _resolve_rate_date(end_d_iso: str, e_iso: str) -> tuple[date, str]:
    """Parse effective rate date from end_d_iso or e_iso, falling back to local today."""
    raw = (end_d_iso or e_iso or "").strip()[:10]
    if raw:
        try:
            return date.fromisoformat(raw), raw
        except ValueError:
            pass
    d_now = datetime.now(DISPLAY_TZ).date()
    return d_now, d_now.isoformat()


def build_model_comparison_rows(
    agg: dict[str, Any], quota_info: dict[str, Any], e_iso: str, l24_slots: set[str], has_l24: bool, *,
    canonical_keys: list[str], specs: dict[str, dict[str, Any]], short_labels: dict[str, str],
    resolve_rate_epoch_fn: Any = None, bg_dir: Path | None = None,
    model_tok_splits: dict[str, list[int]] | None = None, model_cache_savings: dict[str, int] | None = None, end_d_iso: str = "",
) -> list[dict[str, Any]]:
    """Build 8-model workload comparison rows including token/cost shares, trailing-24h, and rate-card metrics."""
    targets = quota_info.get("target_model_allocation") or {}
    tot_calls = max(1, sum(int(v) for k, v in agg["model_totals"].items() if k not in _BUILTIN_IMAGE_MODELS))
    tot_tokens = max(1, sum(int(v) for k, v in agg["model_tokens"].items() if k not in _BUILTIN_IMAGE_MODELS))
    tot_cost = max(1, sum(int(v) for k, v in agg["model_cost"].items() if k not in _BUILTIN_IMAGE_MODELS))
    rate_d, rate_date_iso = _resolve_rate_date(end_d_iso, e_iso)
    rate_fn = resolve_rate_epoch_fn or resolve_rate_epoch
    eff_splits = model_tok_splits if model_tok_splits is not None else agg.get("model_tok_splits")
    eff_savings = model_cache_savings if model_cache_savings is not None else agg.get("model_cache_savings")
    out: list[dict[str, Any]] = []
    for mk in canonical_keys:
        sp = specs.get(mk, {})
        tm = targets.get(mk, {
            "label": sp.get("label", mk), "pool": sp.get("pool_label", "Unknown"),
            "pool_key": sp.get("pool_key", "google"), "quota_group": sp.get("quota_group", "Gemini Models"), "target_pct": 0.0,
        })
        ac = int(agg["model_totals"].get(mk, 0))
        tk_m = int(agg["model_tokens"].get(mk, 0))
        cm_m = int(agg["model_cost"].get(mk, 0))
        fm_m = int(agg["model_fore"].get(mk, 0))
        ap, tp = round((ac / tot_calls) * 100.0, 1), float(tm.get("target_pct", 0.0))
        dp = round(ap - tp, 1)
        epoch = rate_fn(mk, rate_date_iso, bg_dir=bg_dir)
        l24_st = sum_slots_in_set(agg["s1_mod_steps"].get(mk), l24_slots) if has_l24 else None
        l24_tk = sum_slots_in_set(agg["s1_mod_toks"].get(mk), l24_slots) if has_l24 else None
        l24_cm = sum_slots_in_set(agg["s1_mod_cost"].get(mk), l24_slots) if has_l24 else None
        pool_key = str(tm.get("pool_key") or sp.get("pool_key") or "google")
        pool_raw = str(tm.get("pool") or sp.get("pool_label") or "Unknown")
        is_dep = mk in SUNSET_REPLACEMENTS
        sunset_dt = str(sp.get("sunset_date") or sp.get("sunset_on") or ("2026-11-30" if is_dep else "")) or None
        out.append({
            "model_key": mk, "label": str(tm.get("label") or sp.get("label") or mk),
            "short_label": str(sp.get("short_label") or short_labels.get(mk, mk)),
            "pool": _normalize_pool_label(pool_raw, pool_key), "pool_key": pool_key,
            "vendor_family": _resolve_vendor_family(mk, sp, pool_key),
            "quota_group": str(tm.get("quota_group") or sp.get("quota_group") or "Gemini Models"),
            "rate_label": f"${epoch['input_micros'] / 1_000_000:.2f}/${epoch['output_micros'] / 1_000_000:.2f}",
            "actual_calls": ac, "est_tokens": tk_m, "cost_usd_micros": cm_m,
            "est_cost_usd": round(cm_m / 1_000_000.0, 2), "forecast_cost_micros": fm_m, "forecast_cost_usd": round(fm_m / 1_000_000.0, 2),
            "actual_pct": ap, "token_share_pct": round((tk_m / tot_tokens) * 100.0, 1), "cost_share_pct": round((cm_m / tot_cost) * 100.0, 1),
            "target_pct": tp, "delta_pct": dp, "has_last_24h": has_l24, "last_24h_steps": l24_st, "last_24h_tokens": l24_tk,
            "last_24h_cost_usd": round(l24_cm / 1_000_000.0, 4) if l24_cm is not None else None,
            "status": "ON_TARGET" if abs(dp) <= 12.0 else ("OVER_TARGET" if dp > 12.0 else "UNDER_TARGET"),
            "deprecated": bool(is_dep), "sunset_date": sunset_dt, "replacement_models": list(SUNSET_REPLACEMENTS.get(mk, ())),
        })
    enrich_model_rate_rows(out, end_d=rate_d, model_tok_splits=eff_splits, model_cache_savings=eff_savings, bg_dir=bg_dir)
    return out


def _slot_set_for_epoch_span(start_epoch: float, end_epoch: float, tz: Any) -> set[str]:
    s_dt = datetime.fromtimestamp(start_epoch, tz=tz).replace(minute=0, second=0, microsecond=0)
    e_dt = datetime.fromtimestamp(end_epoch, tz=tz).replace(minute=0, second=0, microsecond=0)
    out: set[str] = set()
    cur = s_dt
    while cur <= e_dt:
        out.add(cur.strftime("%Y-%m-%dT%H"))
        cur += timedelta(hours=1)
    return out


def _add_pool_burn(acc: dict[str, list[int]], slots_5: set[str], slots_7: set[str], sl_k: str, pk: str, st: int, tk: int, cm: int) -> None:
    if sl_k in slots_5:
        b5 = acc[pk]["5h"]
        b5[0], b5[1], b5[2] = b5[0] + st, b5[1] + tk, b5[2] + cm
    if sl_k in slots_7:
        b7 = acc[pk]["7d"]
        b7[0], b7[1], b7[2] = b7[0] + st, b7[1] + tk, b7[2] + cm


def compute_pool_window_burn(
    full_conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], quota_info: dict[str, Any], now_loc: datetime, *,
    specs: dict[str, dict[str, Any]], classify_fn: Any, compute_cost_fn: Any, split_fn: Any, resolve_root_fn: Any, resolve_subagent_fn: Any,
    parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], display_tz: Any, bg_dir: Any,
) -> dict[str, dict[str, Any]]:
    """Compute steps, tokens, and API-equivalent USD burned inside each pool's active 5h and 7d windows."""
    now_ep = now_loc.timestamp()
    pools = quota_info.get("pools") or {}
    is_fresh = bool((quota_info.get("live_quota") or {}).get("is_fresh"))
    slots_5: dict[str, set[str]] = {}
    slots_7: dict[str, set[str]] = {}
    win_src: dict[str, tuple[str, str]] = {}
    for pk in ("google", "claude"):
        po = pools.get(pk) or {}
        b5, bw = po.get("bucket_5h") or {}, po.get("bucket_weekly") or {}
        use_r5 = is_fresh and bool(b5.get("has_active_reset") and b5.get("window_start_epoch"))
        use_rw = is_fresh and bool(bw.get("has_active_reset") and bw.get("window_start_epoch"))
        floor_ep = now_ep - 8 * 86400
        s5 = max(floor_ep, float(b5["window_start_epoch"])) if use_r5 else (now_ep - 5 * 3600)
        sw = max(floor_ep, float(bw["window_start_epoch"])) if use_rw else (now_ep - 7 * 86400)
        slots_5[pk] = _slot_set_for_epoch_span(min(s5, now_ep), now_ep, display_tz)
        slots_7[pk] = _slot_set_for_epoch_span(min(sw, now_ep), now_ep, display_tz)
        win_src[pk] = ("reset_window" if use_r5 else "trailing_5h", "reset_window" if use_rw else "trailing_7d")
    all_slots = slots_5["google"] | slots_7["google"] | slots_5["claude"] | slots_7["claude"]
    acc = {pk: {"5h": [0, 0, 0], "7d": [0, 0, 0]} for pk in ("google", "claude")}
    for cid, cdata in full_conv_cache.items():
        meta = db_convs.get(cid, {})
        is_sub, role = bool(meta.get("is_subagent")), str(meta.get("agent_name") or "subagent")
        root_cid = resolve_root_fn(cid, db_convs) if is_sub else cid
        s1_mods, s1_mtoks, s1_mc = cdata.get("slot_1h_models") or {}, cdata.get("slot_1h_model_tokens") or {}, cdata.get("slot_1h_model_cost_micros") or {}
        s1_st, s1_tk, s1_cs = cdata.get("slot_1h_steps") or {}, cdata.get("slot_1h_tokens") or {}, cdata.get("slot_1h_cost_micros") or {}
        exp_days = cdata.get("explicit_day_models") or {}
        for sl_k in (set(s1_mods) | set(s1_mtoks) | set(s1_st)) & all_slots:
            md_s, md_t, md_c = s1_mods.get(sl_k), s1_mtoks.get(sl_k), s1_mc.get(sl_k)
            if isinstance(md_s, dict) or isinstance(md_t, dict):
                ek = {classify_fn(k) for k, v in (exp_days.get(sl_k[:10]) or {}).items() if int(v) > 0} if is_sub else set()
                smk = resolve_subagent_fn(role, root_cid, parent_model_map, main_mk, main_switch_date, sl_k, agent_target_map)[0] if is_sub else ""
                for mk_r in set(md_s or {}) | set(md_t or {}):
                    mk_raw = classify_fn(mk_r)
                    dst_mk = mk_raw if (not is_sub or mk_raw in ek) else smk
                    pk = "google" if str((specs.get(dst_mk) or {}).get("pool_key") or "google") == "google" else "claude"
                    tk_v = int((md_t or {}).get(mk_r) or 0)
                    cm_v = int(md_c[mk_r]) if (isinstance(md_c, dict) and mk_r in md_c and dst_mk == mk_raw) else compute_cost_fn(dst_mk, sl_k[:10], *split_fn(tk_v), bg_dir=bg_dir)
                    _add_pool_burn(acc, slots_5[pk], slots_7[pk], sl_k, pk, int((md_s or {}).get(mk_r) or 0), tk_v, cm_v)
            else:
                dst_mk = resolve_subagent_fn(role, root_cid, parent_model_map, main_mk, main_switch_date, sl_k, agent_target_map)[0] if is_sub else classify_fn(str(cdata.get("last_conv_model") or main_mk or "hydrogen"))
                pk = "google" if str((specs.get(dst_mk) or {}).get("pool_key") or "google") == "google" else "claude"
                _add_pool_burn(acc, slots_5[pk], slots_7[pk], sl_k, pk, int(s1_st.get(sl_k) or 0), int(s1_tk.get(sl_k) or 0), int(s1_cs.get(sl_k) or 0))
    return {
        pk: {
            "burn_5h": {"steps": acc[pk]["5h"][0], "tokens": acc[pk]["5h"][1], "cost_usd": round(acc[pk]["5h"][2] / 1_000_000.0, 2), "window_source": win_src[pk][0]},
            "burn_7d": {"steps": acc[pk]["7d"][0], "tokens": acc[pk]["7d"][1], "cost_usd": round(acc[pk]["7d"][2] / 1_000_000.0, 2), "window_source": win_src[pk][1]},
        }
        for pk in ("google", "claude")
    }
