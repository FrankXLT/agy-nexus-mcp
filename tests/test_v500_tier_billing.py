#!/usr/bin/env python3
"""Unit tests for v5.0.0 capacity-aware additive tier billing math (USD-only)."""
from __future__ import annotations

import pytest

from agy_nexus import model_pricing, tier_billing


def test_get_subscription_tiers_and_profile_normalization() -> None:
    tiers = model_pricing.get_subscription_tiers()
    assert [t["id"] for t in tiers] == [
        "google_ai_plus",
        "google_ai_pro",
        "google_ai_ultra_5x",
        "google_ai_ultra_20x",
    ]
    assert [t["monthly_usd"] for t in tiers] == [4.99, 19.99, 99.99, 199.99]
    assert tier_billing.normalize_tier_id("ultra-20x") == "google_ai_ultra_20x"
    assert tier_billing.normalize_tier_id("ultra-5x") == "google_ai_ultra_5x"
    assert tier_billing.normalize_tier_id("pro") == "google_ai_pro"
    assert tier_billing.normalize_tier_id("1x") == "google_ai_pro"
    assert tier_billing.normalize_tier_id("plus") == "google_ai_plus"
    assert tier_billing.normalize_tier_id("2x Free") == "google_ai_plus"


def test_active_tier_actual_additive_math_and_overrides() -> None:
    # Active tier uses exact user-supplied plan/credits/api inputs (is_estimated=False)
    res = model_pricing.build_billing_comparison(
        300_000_000,
        300_000_000,
        window_days=30,
        active_days=15,
        active_profile="ultra-20x",
        credits_purchased_usd=25.50,
        effective_plan_cost_usd=149.99,
        api_metered_usd=12.25,
    )
    assert res["currency"] == "USD"
    assert res["current_usage_usd"] == 300.0
    assert res["historical_usd"] == 300.0
    assert res["promo_usd"] == 300.0
    assert res["standard_usd"] >= 300.0
    assert res["est_api_only_usd"] == round(max(300.0, res["standard_usd"]) + 12.25, 2)
    assert res["credits_purchased_usd"] == 25.50
    assert res["effective_plan_cost_usd"] == 149.99
    assert res["active_plan_usd"] == 149.99
    assert res["api_metered_usd"] == 12.25
    assert res["actual_spend_usd"] == 187.74

    u20 = next(t for t in res["tiers"] if t["id"] == "google_ai_ultra_20x")
    assert u20["is_current"] is True
    assert u20["is_estimated"] is False
    assert u20["plan_usd"] == 149.99
    assert u20["credits_usd"] == 25.50
    assert u20["api_usd"] == 12.25
    assert u20["grand_total_usd"] == 187.74

    # Explicit 0.0 promo plan override is honored; negative override falls back to catalog monthly_usd
    zero_plan = tier_billing.compute_tier_billing_comparison(
        10_000_000, 10_000_000, active_profile="pro", effective_plan_cost_usd=0.0, api_metered_usd=3.5
    )
    assert zero_plan["effective_plan_cost_usd"] == 0.0
    assert zero_plan["actual_spend_usd"] == 3.5

    neg_plan = tier_billing.compute_tier_billing_comparison(
        10_000_000, 10_000_000, active_profile="pro", effective_plan_cost_usd=-5.0
    )
    assert neg_plan["effective_plan_cost_usd"] == 19.99


def test_live_quota_inverse_scaling_and_overcapacity_credits() -> None:
    # Live 20x bucket_weekly = 50% used -> 20x=50%, 5x=200%, 1x(Pro)=1000%, Plus=5000%
    quota = {
        "pools": {
            "google": {
                "bucket_5h": {"used_pct": 10.0},
                "bucket_weekly": {"remaining_pct": 50.0},
            }
        }
    }
    splits = [
        {"model_key": "hydrogen", "est_cost_usd": 200.0},
        {"model_key": "flash_3_8", "est_cost_usd": 100.0},
    ]
    res = model_pricing.build_billing_comparison(
        300_000_000,
        300_000_000,
        window_days=30,
        active_days=12,
        active_profile="ultra-20x",
        model_token_splits=splits,
        quota_info=quota,
        api_metered_usd=5.0,
    )
    assert res["quota_load_source"] == "live_quota"
    assert res["base_20x_load_pct"] == 50.0

    by_id = {t["id"]: t for t in res["tiers"]}
    assert by_id["google_ai_ultra_20x"]["quota_load_pct"] == 50.0
    assert by_id["google_ai_ultra_5x"]["quota_load_pct"] == 200.0
    assert by_id["google_ai_pro"]["quota_load_pct"] == 1000.0
    assert by_id["google_ai_plus"]["quota_load_pct"] == 5000.0

    # Ultra 5x (non-active): 200% load -> (100/200)*300 = 150 over-capacity retail - $40 included = $110 credits
    u5 = by_id["google_ai_ultra_5x"]
    assert u5["is_current"] is False and u5["is_estimated"] is True
    assert u5["plan_usd"] == 99.99
    assert u5["credits_usd"] == 110.0
    assert u5["api_usd"] == 5.0
    assert u5["grand_total_usd"] == 214.99

    # Pro 1x (non-active): 1000% load -> (900/1000)*300 = 270 - $10 included = $260 credits
    pro = by_id["google_ai_pro"]
    assert pro["plan_usd"] == 19.99
    assert pro["credits_usd"] == 260.0
    assert pro["api_usd"] == 5.0
    assert pro["grand_total_usd"] == 284.99


def test_capacity_20x_monthly_constant_removed() -> None:
    assert not hasattr(tier_billing, "CAPACITY_20X_MONTHLY_USD")
    assert not hasattr(model_pricing, "CAPACITY_20X_MONTHLY_USD")


def test_plus_excluded_models_spill_to_api_and_supported_models_scale_credits() -> None:
    # On Plus, Carbon + Neon + Argon ($120 + $60 + $20 = $200) are excluded -> metered API spillover.
    # Hydrogen ($100) is supported on Plus -> subject to weekly-quota capacity/credits scaling.
    splits = {
        "carbon": {"cost_usd_micros": 120_000_000},
        "neon": {"cost_usd_micros": 60_000_000},
        "argon": {"cost_usd_micros": 20_000_000},
        "hydrogen": {"cost_usd_micros": 100_000_000},
    }
    quota = {"pools": {"google": {"bucket_5h": {"used_pct": 85.0}, "bucket_weekly": {"used_pct": 10.0}}}}
    res = tier_billing.compute_tier_billing_comparison(
        300_000_000,
        300_000_000,
        active_profile="ultra-20x",
        model_token_splits=splits,
        quota_info=quota,
        api_metered_usd=4.0,
    )
    assert res["quota_load_source"] == "live_quota"
    assert res["base_20x_load_pct"] == 10.0
    by_id = {t["id"]: t for t in res["tiers"]}
    plus = by_id["google_ai_plus"]
    assert plus["excluded_models"] == ["argon", "carbon", "neon"]
    assert plus["excluded_models_retail_usd"] == 200.0
    assert plus["supported_ide_retail_usd"] == 100.0
    # 20x=10% weekly (5h 85% burst ignored) -> Plus=1000% load -> 0.9 * $100 = $90 credits (0 included)
    assert plus["quota_load_pct"] == 1000.0
    assert plus["plan_usd"] == 4.99
    assert plus["credits_usd"] == 90.0
    assert plus["api_usd"] == 204.0
    assert plus["grand_total_usd"] == 298.99

    # Pro & Ultra support all 8 IDE models -> excluded_models_retail_usd == 0.0
    assert by_id["google_ai_pro"]["excluded_models_retail_usd"] == 0.0
    assert by_id["google_ai_pro"]["supported_ide_retail_usd"] == 300.0

    # bucket_7d alias works identically to bucket_weekly
    res_7d = tier_billing.compute_tier_billing_comparison(
        300_000_000,
        300_000_000,
        active_profile="ultra-20x",
        model_token_splits=splits,
        quota_info={"pools": {"google": {"bucket_7d": {"remaining_pct": 90.0}}}},
        api_metered_usd=4.0,
    )
    assert res_7d["base_20x_load_pct"] == 10.0
    assert next(t for t in res_7d["tiers"] if t["id"] == "google_ai_plus")["credits_usd"] == 90.0


def test_unavailable_pre_poller_windows_and_5h_burst_isolation() -> None:
    # Zero-sample / pre-poller windows and bucket_5h-only bursts must return "unavailable" with None (—) for non-active tiers
    cat = model_pricing.load_model_catalog()
    cat_with_api_only = {
        **cat,
        "subscription_tiers": [
            *cat["subscription_tiers"],
            {"id": "api_only", "label": "API Only", "monthly_usd_micros": 0, "included_credits_usd_micros": 0},
        ],
    }
    zero_sample_pacer = {
        "pools": {"google": {"bucket_5h": {"used_pct": 95.0}, "bucket_weekly": {"remaining_pct": 100.0, "sample_count": 0}}},
        "pacer_summary": {"buckets": {"google_weekly": {"sample_count": 0, "closed_cycle_count": 0, "active_cycle_count": 0}}},
    }
    for q_info in (None, {"pools": {"google": {"bucket_5h": {"used_pct": 88.0}}}}, zero_sample_pacer):
        res = tier_billing.compute_tier_billing_comparison(
            250_000_000,
            250_000_000,
            window_days=30,
            active_days=10,
            active_profile="ultra-20x",
            quota_info=q_info,
            api_metered_usd=6.0,
            credits_purchased_usd=10.0,
            catalog=cat_with_api_only,
        )
        assert res["quota_load_source"] == "unavailable"
        assert res["base_20x_load_pct"] is None
        assert res["est_api_only_usd"] == round(max(250.0, res["standard_usd"]) + 6.0, 2)
        by_id = {t["id"]: t for t in res["tiers"]}

        # current_tier and api_only remain deterministic
        cur = by_id["google_ai_ultra_20x"]
        assert cur["is_current"] is True and cur["capacity_spillover_available"] is True
        assert cur["plan_usd"] == 199.99 and cur["credits_usd"] == 10.0 and cur["api_usd"] == 6.0
        assert cur["grand_total_usd"] == 215.99
        api_only = by_id["api_only"]
        assert api_only["capacity_spillover_available"] is True
        assert api_only["plan_usd"] == 0.0 and api_only["credits_usd"] == 0.0
        assert api_only["api_usd"] == 250.0 and api_only["grand_total_usd"] == 250.0

        # Non-active comparison tiers return None (—) for spillover amounts
        for tid in ("google_ai_ultra_5x", "google_ai_pro", "google_ai_plus"):
            row = by_id[tid]
            assert row["capacity_spillover_available"] is False
            assert row["quota_load_pct"] is None
            assert row["plan_usd"] > 0.0
            for k in (
                "credits_usd",
                "api_usd",
                "api_overage_usd",
                "grand_total_usd",
                "credits_per_month_usd",
                "api_overage_per_month_usd",
                "grand_total_per_month_usd",
            ):
                assert row[k] is None

    # Recorded 0% weekly drawdown -> live_quota with 0.0 load & 0.0 credits
    zero_wk = model_pricing.build_billing_comparison(
        0,
        0,
        quota_info={"pools": {"google": {"bucket_weekly": {"remaining_pct": 100.0, "sample_count": 2}}}},
    )
    assert zero_wk["quota_load_source"] == "live_quota"
    assert all(t["quota_load_pct"] == 0.0 and t["credits_usd"] == 0.0 for t in zero_wk["tiers"])
    assert zero_wk["actual_spend_usd"] == 199.99


def test_multimonth_window_prorates_plan_and_included_credits() -> None:
    # 90-day window (months_factor=3.0) prorates plan_usd & included_credits on current and non-current tiers.
    quota = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 50.0}}}}
    res = tier_billing.compute_tier_billing_comparison(
        900_000_000,
        900_000_000,
        window_days=90,
        active_days=45,
        active_profile="ultra-20x",
        quota_info=quota,
    )
    assert res["months_factor"] == 3.0
    by_id = {t["id"]: t for t in res["tiers"]}

    u20 = by_id["google_ai_ultra_20x"]
    assert u20["is_current"] is True
    assert u20["plan_usd"] == 599.97
    assert u20["window_cost_usd"] == 599.97
    assert u20["net_savings_usd"] == 300.03
    assert u20["grand_total_usd"] == 599.97

    # Ultra 5x (200% load -> 0.5 * $900 = $450 over-cap; 3 * $40 = $120 prorated included credits -> $330 credits)
    u5 = by_id["google_ai_ultra_5x"]
    assert u5["plan_usd"] == 299.97
    assert u5["credits_usd"] == 330.0
    assert u5["grand_total_usd"] == 629.97

    # Pro 1x (1000% load -> 0.9 * $900 = $810 over-cap; 3 * $10 = $30 prorated included credits -> $780 credits)
    pro = by_id["google_ai_pro"]
    assert pro["plan_usd"] == 59.97
    assert pro["credits_usd"] == 780.0
    assert pro["grand_total_usd"] == 839.97

    # Explicit monthly plan override also prorates across 90-day window on current tier
    ovr_res = tier_billing.compute_tier_billing_comparison(
        900_000_000,
        900_000_000,
        window_days=90,
        active_days=45,
        active_profile="ultra-20x",
        quota_info=quota,
        effective_plan_cost_usd=100.0,
        credits_purchased_usd=15.0,
        api_metered_usd=6.0,
    )
    ovr_u20 = next(t for t in ovr_res["tiers"] if t["is_current"])
    assert ovr_u20["plan_usd"] == 300.0
    assert ovr_u20["credits_usd"] == 15.0
    assert ovr_u20["api_usd"] == 6.0
    assert ovr_u20["grand_total_usd"] == 321.0
    assert ovr_res["effective_plan_cost_usd"] == 300.0
    assert ovr_res["actual_spend_usd"] == 321.0
    for tier in ovr_res["tiers"]:
        assert tier["grand_total_usd"] == round(tier["plan_usd"] + tier["credits_usd"] + tier["api_usd"], 2)


def test_monthly_normalized_additive_totals_across_mtd_qtd_ytd_rolling() -> None:
    quota = {"pools": {"google": {"bucket_weekly": {"used_pct": 25.0}}}}
    splits = {"carbon": {"cost_usd_micros": 120_000_000}, "hydrogen": {"cost_usd_micros": 180_000_000}}
    # MTD (15d -> 1.0x), QTD (90d -> 3.0x), YTD (360d -> 12.0x), Rolling 7d (1.0x) & Rolling 30d (1.0x)
    for label, w_days, act_days in (("MTD", 15, 10), ("QTD", 90, 45), ("YTD", 360, 180), ("Rolling-7d", 7, 5), ("Rolling-30d", 30, 20)):
        res = tier_billing.compute_tier_billing_comparison(
            300_000_000,
            300_000_000,
            window_days=w_days,
            active_days=act_days,
            active_profile="ultra-20x",
            model_token_splits=splits,
            quota_info=quota,
            credits_purchased_usd=12.0,
            api_metered_usd=6.0,
        )
        for tier in res["tiers"]:
            assert tier["capacity_spillover_available"] is True, label
            monthly_sum = round(
                tier["plan_monthly_usd"] + tier["credits_per_month_usd"] + tier["api_overage_per_month_usd"],
                2,
            )
            assert monthly_sum == tier["grand_total_per_month_usd"], f"{label} {tier['id']}"


def test_early_refill_cumulative_drawdown_across_mtd_qtd_ytd_rolling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cumulative 66.6% closed early_refill + 2.3% active drawdown must report 68.9% (not reset to 2.3%) across periods."""
    from datetime import datetime, timezone
    import json
    from agy_nexus import quota_history, stats_budget_views

    iso = lambda ep: datetime.fromtimestamp(ep, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    eval_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
    t0 = eval_ts - 106.4 * 3600.0
    t_refill, rt_ep = t0 + 103.0 * 3600.0, t0 + 271.0 * 3600.0
    monkeypatch.setattr(quota_history.time, "time", lambda: eval_ts)

    hist = quota_history._empty_history_doc()
    hist["buckets"]["google_weekly"]["closed_cycles"] = [{
        "cycle_id": "er_pre", "started_ts": t0, "started_at": iso(t0), "close_ts": t_refill, "closed_at": iso(t_refill),
        "closed_reason": "early_refill", "early_refill": True, "closed_elapsed_hours": 103.0,
        "closed_elapsed_pct": round((103.0 / 168.0) * 100.0, 2), "active_pace_pct_per_day": 15.52,
        "points": [
            {"ts": t0, "elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0},
            {"ts": t_refill, "elapsed_hours": 103.0, "elapsed_pct": round((103.0 / 168.0) * 100.0, 2), "remaining_pct": 33.4},
        ],
    }]
    hist["buckets"]["google_weekly"]["active_cycle"] = {
        "cycle_id": "er_act", "started_ts": t_refill, "reset_epoch": rt_ep, "reset_time": iso(rt_ep), "opened_by_early_refill": True,
        "points": [
            {"ts": t_refill, "elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0},
            {"ts": eval_ts - 3600.0, "elapsed_hours": 2.4, "elapsed_pct": 1.43, "remaining_pct": 97.7},
            # Upward jitter after 97.7 must be ignored by monotonic downward drawdown
            {"ts": eval_ts - 1800.0, "elapsed_hours": 2.9, "elapsed_pct": 1.73, "remaining_pct": 98.5},
        ],
    }
    hist["buckets"]["google_weekly"]["last_obs"] = {
        "ts": eval_ts - 1800.0, "remaining_pct": 98.5, "reset_epoch": rt_ep, "reset_time": iso(rt_ep),
        "has_active_reset": True, "standby": False,
    }
    (tmp_path / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(hist), encoding="utf-8")

    base_snap = {
        "ls_alive": True, "is_fresh": True, "timestamp": iso(eval_ts),
        "pools": {"google": {"bucket_weekly": {"remaining_pct": 98.5, "used_pct": 1.5, "reset_epoch": rt_ep, "reset_time": iso(rt_ep), "has_active_reset": True}}},
    }
    for label, tf, hm, w_days, act_days in (("MTD", "month", "to_date", 15, 6), ("QTD", "quarter", "to_date", 90, 45), ("YTD", "year", "to_date", 360, 180), ("Rolling-30d", "month", "rolling", 30, 20)):
        qi = {"pools": base_snap["pools"]}
        stats_budget_views.record_and_attach_pacer_summary(
            qi, base_snap, {"ls_alive": True, "is_fresh": True}, tmp_path,
            timeframe=tf, horizon_mode=hm, anchor_date="2026-12-06",
        )
        res = tier_billing.compute_tier_billing_comparison(
            300_000_000, 300_000_000, window_days=w_days, active_days=act_days, active_profile="ultra-20x", quota_info=qi,
        )
        assert res["quota_load_source"] == "live_quota", label
        assert res["base_20x_load_pct"] == 68.9, label

    # Non-overlapping older month (offset=-1) explicitly has period_sample_count == 0 -> unavailable (never leaks live %)
    qi_prev = {"pools": base_snap["pools"]}
    stats_budget_views.record_and_attach_pacer_summary(
        qi_prev, base_snap, {"ls_alive": True, "is_fresh": True}, tmp_path,
        timeframe="month", horizon_mode="to_date", offset=-1, anchor_date="2026-12-06",
    )
    prev_res = tier_billing.compute_tier_billing_comparison(
        300_000_000, 300_000_000, window_days=30, active_days=0, active_profile="ultra-20x", quota_info=qi_prev,
    )
    assert prev_res["quota_load_source"] == "unavailable"
    assert prev_res["base_20x_load_pct"] is None


def test_non_20x_profile_normalization_and_standby_probe_isolation() -> None:
    """Non-20x active profiles normalize to 20x baseline and standby probes with used_pct=0.0 return unavailable."""
    res_5x = tier_billing.compute_tier_billing_comparison(
        200_000_000, 200_000_000, active_profile="ultra-5x",
        quota_info={"pools": {"google": {"bucket_weekly": {"used_pct": 50.0, "sample_count": 3}}}},
    )
    assert res_5x["quota_load_source"] == "live_quota"
    assert res_5x["base_20x_load_pct"] == 12.5
    by_id = {t["id"]: t for t in res_5x["tiers"]}
    assert by_id["google_ai_ultra_5x"]["quota_load_pct"] == 50.0
    assert by_id["google_ai_ultra_20x"]["quota_load_pct"] == 12.5
    assert by_id["google_ai_pro"]["quota_load_pct"] == 250.0

    res_pro = tier_billing.compute_tier_billing_comparison(
        200_000_000, 200_000_000, active_profile="pro",
        quota_info={"pools": {"google": {"bucket_weekly": {"used_pct": 40.0, "sample_count": 2}}}},
    )
    assert res_pro["base_20x_load_pct"] == 2.0
    pro_tiers = {t["id"]: t for t in res_pro["tiers"]}
    assert pro_tiers["google_ai_pro"]["quota_load_pct"] == 40.0
    assert pro_tiers["google_ai_ultra_20x"]["quota_load_pct"] == 2.0

    standby_res = tier_billing.compute_tier_billing_comparison(
        200_000_000, 200_000_000, active_profile="ultra-20x",
        quota_info={"pools": {"google": {"bucket_weekly": {"remaining_pct": 100.0, "used_pct": 0.0, "standby": True}}}},
    )
    assert standby_res["quota_load_source"] == "unavailable"
    assert standby_res["base_20x_load_pct"] is None


