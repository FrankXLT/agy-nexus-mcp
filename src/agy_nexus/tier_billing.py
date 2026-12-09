#!/usr/bin/env python3
"""agy_nexus.tier_billing — Capacity-Aware Additive Tier Billing Math (USD-only)."""
from __future__ import annotations

from datetime import datetime, timezone
import math
from pathlib import Path
from typing import Any

MICRO_PER_USD = 1_000_000.0

# Inverse capacity scaling relative to the 20x Ultra pool.
TIER_CAPACITY_SCALE_FROM_20X: dict[str, float] = {
    "google_ai_ultra_20x": 1.0,
    "google_ai_ultra_5x": 4.0,
    "google_ai_pro": 20.0,
    "google_ai_plus": 100.0,
}

# Models excluded from a tier's IDE quota pool (must use metered API on that tier).
# Plus excludes top-tier Google Gemini 4 Carbon/Neon/Argon; Hydrogen & Flash 3.8 are supported.
TIER_EXCLUDED_MODELS: dict[str, frozenset[str]] = {
    "google_ai_plus": frozenset({"carbon", "neon", "argon"}),
    "google_ai_pro": frozenset(),
    "google_ai_ultra_5x": frozenset(),
    "google_ai_ultra_20x": frozenset(),
}


def _non_neg_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(0.0, num) if math.isfinite(num) else default


def _opt_non_neg_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(num) or num < 0.0:
        return None
    return num


def normalize_tier_id(active_profile: str | None) -> str:
    """Map profile slug or catalog tier id to one of the 4 canonical subscription tier IDs."""
    s = str(active_profile or "").strip().lower().replace("-", "_").replace(" ", "_")
    if s in TIER_CAPACITY_SCALE_FROM_20X:
        return s
    if "plus" in s or "2x_free" in s:
        return "google_ai_plus"
    if "5x" in s:
        return "google_ai_ultra_5x"
    if "20x" in s:
        return "google_ai_ultra_20x"
    if "pro" in s or s == "1x":
        return "google_ai_pro"
    return "google_ai_ultra_20x"


def get_subscription_tiers(
    data_dir: Path | None = None,
    *,
    catalog: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Return normalized subscription tier definitions from the model catalog (USD-only)."""
    if catalog is None:
        from agy_nexus.model_pricing import load_model_catalog
        catalog = load_model_catalog(data_dir)
    out: list[dict[str, Any]] = []
    for t in catalog.get("subscription_tiers") or []:
        tid = str(t.get("id") or "")
        mo_usd = round(int(t.get("monthly_usd_micros") or 0) / MICRO_PER_USD, 2)
        inc_usd = round(int(t.get("included_credits_usd_micros") or 0) / MICRO_PER_USD, 2)
        out.append({
            "id": tid,
            "label": str(t.get("label") or tid),
            "monthly_usd": mo_usd,
            "included_credits_usd": inc_usd,
            "pool_multiplier": str(t.get("pool_multiplier") or ""),
            "storage": str(t.get("storage") or ""),
            "capacity_scale_from_20x": TIER_CAPACITY_SCALE_FROM_20X.get(tid, 1.0),
            "excluded_models": sorted(TIER_EXCLUDED_MODELS.get(tid, frozenset())),
            "notes": str(t.get("notes") or ""),
        })
    return out


def _extract_entry_retail_usd(
    mk: str,
    entry: Any,
    *,
    date_iso: str,
    bg_dir: Path | None,
    compute_cost_fn: Any,
    split_fn: Any,
) -> float:
    if isinstance(entry, (int, float)) and not isinstance(entry, bool):
        toks = max(0, int(entry))
        if toks <= 0:
            return 0.0
        u_in, c_in, out_t = split_fn(toks)
        return compute_cost_fn(mk, date_iso, u_in, c_in, out_t, forecast=False, bg_dir=bg_dir) / MICRO_PER_USD
    if not isinstance(entry, dict):
        return 0.0
    for k in ("cost_usd_micros", "promo_cost_micros"):
        v = _opt_non_neg_float(entry.get(k))
        if v is not None and v > 0.0:
            return v / MICRO_PER_USD
    for k in ("est_cost_usd", "retail_usd", "cost_usd"):
        v = _opt_non_neg_float(entry.get(k))
        if v is not None and v > 0.0:
            return v
    u_in = max(0, int(_non_neg_float(entry.get("uncached_input_tokens") if entry.get("uncached_input_tokens") is not None else entry.get("input_tokens"))))
    c_in = max(0, int(_non_neg_float(entry.get("cached_input_tokens") if entry.get("cached_input_tokens") is not None else entry.get("cache_read_tokens"))))
    out_t = max(0, int(_non_neg_float(entry.get("output_tokens"))))
    if u_in + c_in + out_t == 0:
        toks = max(0, int(_non_neg_float(next((entry.get(k) for k in ("est_tokens", "tokens", "total_tokens") if entry.get(k) is not None), 0))))
        if toks > 0:
            u_in, c_in, out_t = split_fn(toks)
    if u_in + c_in + out_t <= 0:
        return 0.0
    d_eff = str(entry.get("date_iso") or entry.get("date") or date_iso)[:10]
    return compute_cost_fn(mk, d_eff, u_in, c_in, out_t, forecast=False, bg_dir=bg_dir) / MICRO_PER_USD


def _extract_model_retail_breakdown(
    model_token_splits: dict[str, Any] | list[dict[str, Any]] | None,
    *,
    hist_usd: float,
    date_iso: str,
    bg_dir: Path | None,
) -> tuple[dict[str, float], float]:
    """Return (per_canonical_model_retail_usd, effective_total_retail_usd)."""
    from agy_nexus.model_pricing import classify_model_key, compute_step_cost_micros, split_estimated_tokens

    per_model: dict[str, float] = {}
    items: list[tuple[str, Any]] = []
    if isinstance(model_token_splits, list):
        for row in model_token_splits:
            if isinstance(row, dict):
                raw_mk = str(row.get("model_key") or row.get("model") or "hydrogen")
                items.append((raw_mk, row))
    elif isinstance(model_token_splits, dict):
        for raw_mk, val in model_token_splits.items():
            items.append((str(raw_mk), val))

    for raw_mk, val in items:
        mk = classify_model_key(raw_mk)
        usd = _extract_entry_retail_usd(
            mk, val, date_iso=date_iso, bg_dir=bg_dir,
            compute_cost_fn=compute_step_cost_micros, split_fn=split_estimated_tokens,
        )
        if usd > 0.0:
            per_model[mk] = per_model.get(mk, 0.0) + usd

    raw_sum = sum(per_model.values())
    if raw_sum > 0.0 and hist_usd > 0.0:
        scale = hist_usd / raw_sum
        if abs(scale - 1.0) > 1e-6:
            per_model = {k: v * scale for k, v in per_model.items()}
        return per_model, hist_usd
    if raw_sum > 0.0:
        return per_model, round(raw_sum, 2)
    return {}, hist_usd


def _extract_weekly_drawdown_pct(src: dict[str, Any]) -> tuple[float | None, bool]:
    """Extract weekly drawdown % from a quota/pacer/burndown dict if recorded samples exist."""
    sc_raw = src.get("sample_count")
    if sc_raw is not None and not isinstance(sc_raw, bool) and int(_non_neg_float(sc_raw)) <= 0:
        return None, False

    used = _opt_non_neg_float(src.get("used_pct"))
    rem = _opt_non_neg_float(src.get("remaining_pct"))
    if src.get("standby") is True and (sc_raw is None or int(_non_neg_float(sc_raw)) == 0) and (used is None or used == 0.0):
        return None, False
    if used is not None:
        return used, True
    if rem is not None:
        return max(0.0, 100.0 - rem), True
    return None, False


def _resolve_20x_quota_load_pct(quota_info: dict[str, Any] | None) -> tuple[float | None, str]:
    """Resolve base 20x pool load % strictly from recorded weekly quota drawdown (no 5h or $2k fallback)."""
    q = quota_info if isinstance(quota_info, dict) else {}
    pools = q.get("pools") if isinstance(q.get("pools"), dict) else {}
    google = pools.get("google") if isinstance(pools.get("google"), dict) else (q.get("google") if isinstance(q.get("google"), dict) else {})

    pacer_buckets = (q.get("pacer_summary") or {}).get("buckets") if isinstance(q.get("pacer_summary"), dict) and isinstance((q.get("pacer_summary") or {}).get("buckets"), dict) else {}
    pacer_wk = next((pacer_buckets[k] for k in ("google_weekly", "google_7d") if isinstance(pacer_buckets.get(k), dict)), None)

    if isinstance(pacer_wk, dict):
        p_sc = int(
            _non_neg_float(
                pacer_wk.get("period_sample_count")
                if pacer_wk.get("period_sample_count") is not None
                else pacer_wk.get("sample_count")
            )
        )
        p_closed = int(_non_neg_float(pacer_wk.get("closed_cycle_count")))
        p_active = int(_non_neg_float(pacer_wk.get("active_cycle_count")))
        cum_load = _opt_non_neg_float(
            pacer_wk.get("period_cumulative_used_pct")
            if pacer_wk.get("period_cumulative_used_pct") is not None
            else pacer_wk.get("cumulative_used_pct")
        )
        if (p_sc > 0 or p_closed > 0 or p_active > 0) and cum_load is not None:
            return round(cum_load, 1), "live_quota"
        if p_sc <= 0 and p_closed <= 0 and p_active <= 0:
            if "period_sample_count" in pacer_wk:
                return None, "unavailable"
            has_pool_samples = any(
                isinstance(bk, dict) and int(_non_neg_float(bk.get("sample_count"))) > 0
                for bk in (google.get("bucket_weekly"), google.get("bucket_7d"))
            )
            if not has_pool_samples:
                return None, "unavailable"

    weekly_vals: list[float] = []
    for bk_key in ("bucket_weekly", "bucket_7d"):
        bk = google.get(bk_key)
        if not isinstance(bk, dict):
            continue
        drawdown, valid = _extract_weekly_drawdown_pct(bk)
        if valid and drawdown is not None:
            weekly_vals.append(drawdown)

    if not weekly_vals:
        bd_series = (q.get("burndown") or {}).get("series") if isinstance(q.get("burndown"), dict) and isinstance((q.get("burndown") or {}).get("series"), dict) else {}
        bd_wk = next((bd_series[k] for k in ("google_weekly", "google_7d") if isinstance(bd_series.get(k), dict)), None)
        for src in (pacer_wk, bd_wk):
            if isinstance(src, dict) and int(_non_neg_float(src.get("sample_count"))) > 0:
                drawdown, valid = _extract_weekly_drawdown_pct(src)
                if valid and drawdown is not None:
                    weekly_vals.append(drawdown)

    if weekly_vals:
        return max(weekly_vals), "live_quota"
    return None, "unavailable"


def _compute_tier_amounts(
    *,
    is_api_only: bool,
    is_current: bool,
    quota_load_pct: float | None,
    prorated_sub: float,
    prorated_credits: float,
    eff_retail_usd: float,
    excluded_retail: float,
    supported_retail: float,
    months_factor: float,
    credits_purchased_usd: float,
    effective_plan_cost_usd: float | None,
    api_metered_usd: float,
) -> dict[str, Any]:
    """Compute period and monthly-normalized Plan/Credits/API/Grand Total USD amounts for one tier row."""
    if is_api_only:
        plan_usd, credits_usd, api_usd = 0.0, 0.0, round(eff_retail_usd, 2)
        spillover_ok = True
    elif is_current:
        plan_usd = (
            round(effective_plan_cost_usd * months_factor, 2)
            if effective_plan_cost_usd is not None
            else prorated_sub
        )
        credits_usd = round(credits_purchased_usd, 2)
        api_usd = round(api_metered_usd, 2)
        spillover_ok = True
    elif quota_load_pct is None:
        return {
            "capacity_spillover_available": False,
            "plan_usd": prorated_sub,
            "credits_usd": None,
            "api_usd": None,
            "api_overage_usd": None,
            "grand_total_usd": None,
            "plan_monthly_usd": round(prorated_sub / months_factor, 2),
            "credits_per_month_usd": None,
            "api_overage_per_month_usd": None,
            "grand_total_per_month_usd": None,
        }
    else:
        plan_usd = prorated_sub
        if quota_load_pct > 100.0 and supported_retail > 0.0:
            over_cap_retail = ((quota_load_pct - 100.0) / quota_load_pct) * supported_retail
            credits_usd = round(max(0.0, over_cap_retail - prorated_credits), 2)
        else:
            credits_usd = 0.0
        api_usd = round(max(0.0, excluded_retail + api_metered_usd), 2)
        spillover_ok = True

    grand_total_usd = round(plan_usd + credits_usd + api_usd, 2)
    return {
        "capacity_spillover_available": spillover_ok,
        "plan_usd": plan_usd,
        "credits_usd": credits_usd,
        "api_usd": api_usd,
        "api_overage_usd": api_usd,
        "grand_total_usd": grand_total_usd,
        "plan_monthly_usd": round(plan_usd / months_factor, 2),
        "credits_per_month_usd": round(credits_usd / months_factor, 2),
        "api_overage_per_month_usd": round(api_usd / months_factor, 2),
        "grand_total_per_month_usd": round(grand_total_usd / months_factor, 2),
    }


def _build_tier_row(
    tier_spec: dict[str, Any], *, active_tier_id: str, base_20x_load_pct: float | None,
    eff_retail_usd: float, per_model_usd: dict[str, float], months_factor: float,
    credits_purchased_usd: float, effective_plan_cost_usd: float | None,
    api_metered_usd: float, est_api_only_usd: float | None = None,
) -> dict[str, Any]:
    tid, mo_usd, inc_credits = tier_spec["id"], tier_spec["monthly_usd"], tier_spec["included_credits_usd"]
    is_api_only = tid == "api_only" or mo_usd <= 0.0
    is_current = tid == active_tier_id
    is_estimated = not is_current and not is_api_only

    excluded_set = TIER_EXCLUDED_MODELS.get(tid, frozenset())
    excluded_retail = sum(usd for mk, usd in per_model_usd.items() if mk in excluded_set) if per_model_usd else 0.0
    supported_retail = max(0.0, eff_retail_usd - excluded_retail)

    scale = TIER_CAPACITY_SCALE_FROM_20X.get(tid, 1.0)
    if is_api_only or base_20x_load_pct is None:
        quota_load_pct: float | None = None
    else:
        raw_load = base_20x_load_pct * scale
        quota_load_pct = max(0.1, round(raw_load, 1)) if raw_load > 0.0 else 0.0

    prorated_sub, prorated_credits = round(mo_usd * months_factor, 2), round(inc_credits * months_factor, 2)
    amounts = _compute_tier_amounts(
        is_api_only=is_api_only, is_current=is_current, quota_load_pct=quota_load_pct,
        prorated_sub=prorated_sub, prorated_credits=prorated_credits,
        eff_retail_usd=eff_retail_usd, excluded_retail=excluded_retail, supported_retail=supported_retail,
        months_factor=months_factor, credits_purchased_usd=credits_purchased_usd,
        effective_plan_cost_usd=effective_plan_cost_usd, api_metered_usd=api_metered_usd,
    )

    api_only_ref = round(eff_retail_usd + api_metered_usd, 2) if est_api_only_usd is None else est_api_only_usd
    net_savings = (
        round(api_only_ref - float(amounts["grand_total_usd"]), 2)
        if is_current and amounts.get("grand_total_usd") is not None
        else round(eff_retail_usd - prorated_sub, 2)
    )
    mult = round(eff_retail_usd / prorated_sub, 2) if prorated_sub > 0.0 else 0.0

    return {
        "id": tid, "label": tier_spec["label"], "monthly_usd": mo_usd,
        "included_credits_usd": inc_credits, "pool_multiplier": tier_spec["pool_multiplier"],
        "storage": tier_spec["storage"], "window_cost_usd": prorated_sub,
        "net_savings_usd": net_savings, "value_multiplier": mult, "notes": tier_spec["notes"],
        "is_current": is_current, "is_estimated": is_estimated, "quota_load_pct": quota_load_pct,
        **amounts,
        "excluded_models": sorted(excluded_set),
        "excluded_models_retail_usd": round(excluded_retail, 2),
        "supported_ide_retail_usd": round(supported_retail, 2),
    }


def _assemble_billing_payload(
    *,
    win_c: int, win_f: int, w_days: int, a_days: int, months_factor: float,
    hist_usd: float, fore_usd: float, eff_retail_usd: float,
    active_profile: str, active_tier_id: str, std_cmp: dict[str, Any],
    eff_credits: float, eff_api: float, base_20x_load_pct: float | None, load_source: str,
    tiers: list[dict[str, Any]], drift_status: dict[str, Any] | None, est_api_only_usd: float,
) -> dict[str, Any]:
    current_tier = next((t for t in tiers if t["is_current"]), tiers[-1] if tiers else {})
    delta_usd = round(fore_usd - hist_usd, 2)
    delta_pct = round(((fore_usd - hist_usd) / hist_usd) * 100.0, 1) if hist_usd > 0.0 else 0.0
    drift, retail_eq_usd = drift_status or {}, round(eff_retail_usd, 2)
    plan_mo_raw = current_tier.get("plan_monthly_usd")
    if plan_mo_raw is None: plan_mo_raw = current_tier.get("monthly_usd")
    actual_spend_usd = float(current_tier.get("grand_total_usd") or 0.0)
    market_value_usd = round(eff_retail_usd + eff_api, 2)
    return {
        "currency": "USD", "active_profile": active_profile, "active_tier_id": active_tier_id,
        "window_days": w_days, "active_days": a_days, "months_factor": round(months_factor, 2),
        "historical_usd": hist_usd, "historical_cost_micros": win_c,
        "forecast_usd": fore_usd, "forecast_cost_micros": win_f,
        "forecast_delta_usd": delta_usd, "forecast_delta_pct": delta_pct,
        "promo_usd": std_cmp["promo_usd"], "standard_usd": std_cmp["standard_usd"],
        "standard_delta_usd": std_cmp["standard_delta_usd"], "standard_delta_pct": std_cmp["standard_delta_pct"],
        "tokens_per_standard_dollar": std_cmp["tokens_per_standard_dollar"],
        "avg_usd_per_active_day": round(eff_retail_usd / a_days, 2),
        "current_usage_usd": retail_eq_usd, "est_api_retail_usd": retail_eq_usd,
        "api_retail_equivalent_usd": retail_eq_usd,
        "market_value_usd": market_value_usd,
        "est_api_only_usd": est_api_only_usd,
        "actual_spend_usd": actual_spend_usd,
        "actual_spend_per_month_usd": float(current_tier.get("grand_total_per_month_usd") or 0.0),
        "net_savings_usd": round(est_api_only_usd - actual_spend_usd, 2),
        "net_savings_market_usd": round(market_value_usd - actual_spend_usd, 2),
        "credits_purchased_usd": eff_credits,
        "effective_plan_cost_usd": float(current_tier.get("plan_usd") or 0.0),
        "active_plan_usd": float(current_tier.get("plan_usd") or 0.0),
        "plan_monthly_usd": float(plan_mo_raw if plan_mo_raw is not None else 0.0),
        "api_metered_usd": eff_api,
        "base_20x_load_pct": round(base_20x_load_pct, 1) if base_20x_load_pct is not None else None,
        "quota_load_source": load_source, "tiers": tiers,
        "drift_status": {
            "status": str(drift.get("status") or "UNKNOWN"),
            "checked_at": str(drift.get("checked_at") or ""),
            "drift_count": int(drift.get("drift_count") or 0),
            "summary": str(drift.get("summary") or "Drift check pending"),
        },
    }


def compute_tier_billing_comparison(
    win_cost_micros: int, win_fore_micros: int, *,
    window_days: int = 30, active_days: int = 1, active_profile: str = "ultra-20x",
    drift_status: dict[str, Any] | None = None,
    model_token_splits: dict[str, Any] | list[dict[str, Any]] | None = None,
    total_tokens: int | None = None, date_iso: str = "", bg_dir: Path | str | None = None,
    quota_info: dict[str, Any] | None = None, credits_purchased_usd: float = 0.0,
    effective_plan_cost_usd: float | None = None, api_metered_usd: float = 0.0,
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute capacity-aware additive tier billing comparison (Plan + Credits + API = Grand Total, USD-only)."""
    from agy_nexus.usage_calibrator import compute_standard_rate_comparison

    win_c, win_f = max(0, int(win_cost_micros or 0)), max(0, int(win_fore_micros or 0))
    w_days, a_days = max(1, int(window_days or 1)), max(1, int(active_days or 1))
    months_factor = max(1.0, float(w_days) / 30.0)
    hist_usd, fore_usd = round(win_c / MICRO_PER_USD, 2), round(win_f / MICRO_PER_USD, 2)
    b_dir = Path(bg_dir).expanduser() if bg_dir else None
    eff_date = (date_iso or datetime.now(timezone.utc).date().isoformat())[:10]
    per_model_usd, eff_retail_usd = _extract_model_retail_breakdown(
        model_token_splits, hist_usd=hist_usd, date_iso=eff_date, bg_dir=b_dir,
    )
    std_cmp = compute_standard_rate_comparison(
        model_token_splits, promo_usd=eff_retail_usd, total_tokens=total_tokens, date_iso=eff_date, bg_dir=b_dir,
    )
    eff_credits, eff_plan, eff_api = (
        round(_non_neg_float(credits_purchased_usd), 2),
        _opt_non_neg_float(effective_plan_cost_usd),
        round(_non_neg_float(api_metered_usd), 2),
    )
    est_api_only_usd = round(max(eff_retail_usd, float(std_cmp["standard_usd"] or 0.0)) + eff_api, 2)
    active_tier_id = normalize_tier_id(active_profile)
    raw_load_pct, load_source = _resolve_20x_quota_load_pct(quota_info)
    active_scale = TIER_CAPACITY_SCALE_FROM_20X.get(active_tier_id, 1.0)
    base_20x_load_pct = (
        None if raw_load_pct is None else (raw_load_pct if active_scale == 1.0 else round(raw_load_pct / active_scale, 4))
    )
    tiers = [
        _build_tier_row(
            ts, active_tier_id=active_tier_id, base_20x_load_pct=base_20x_load_pct,
            eff_retail_usd=eff_retail_usd, per_model_usd=per_model_usd, months_factor=months_factor,
            credits_purchased_usd=eff_credits, effective_plan_cost_usd=eff_plan,
            api_metered_usd=eff_api, est_api_only_usd=est_api_only_usd,
        )
        for ts in get_subscription_tiers(catalog=catalog)
    ]
    return _assemble_billing_payload(
        win_c=win_c, win_f=win_f, w_days=w_days, a_days=a_days, months_factor=months_factor,
        hist_usd=hist_usd, fore_usd=fore_usd, eff_retail_usd=eff_retail_usd,
        active_profile=active_profile, active_tier_id=active_tier_id, std_cmp=std_cmp,
        eff_credits=eff_credits, eff_api=eff_api, base_20x_load_pct=base_20x_load_pct,
        load_source=load_source, tiers=tiers, drift_status=drift_status, est_api_only_usd=est_api_only_usd,
    )
