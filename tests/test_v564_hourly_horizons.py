"""Unit tests for v5.6.4 hourly horizons schema, midnight wrap, live suppression, IQR guards, and showcase/wire wiring."""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for _p in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from agy_nexus.hourly_horizons import _is_canonical_model_key, compute_hourly_horizons  # noqa: E402


def _load_showcase_exporter() -> Any:
    spec = importlib.util.spec_from_file_location(
        "export_depersonalized_showcase",
        SCRIPTS_DIR / "export_depersonalized_showcase.py",
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_v564_hourly_horizons_schema_and_totals() -> None:
    """Verify exact top-level schema keys, array lengths, and totals structure."""
    today = date(2026, 12, 30)
    start_d = today - timedelta(days=10)
    s1_steps = {"2026-12-28T09": 12, "2026-12-30T09": 8, "2026-12-30T14": 20}
    s1_toks = {"2026-12-28T09": 12000, "2026-12-30T09": 8000, "2026-12-30T14": 30000}

    res = compute_hourly_horizons(
        s1_steps,
        s1_toks,
        start_d,
        today,
        today,
        14,
        s1_mod_steps={"hydrogen": s1_steps},
        s1_mod_toks={"hydrogen": s1_toks},
        model_labels={"hydrogen": "Hydrogen 4"},
        active_days_count=4,
    )
    expected_top = {
        "hours", "is_live", "has_last_7d", "has_last_5h", "now_hour",
        "has_6h_interpolated", "interpolated_6h_share_pct", "active_days_count",
        "active_days_by_hour", "has_automated", "automated_pct", "next_5h_reset",
        "totals", "by_mode", "by_model", "dayparts",
    }
    assert expected_top <= set(res.keys())
    assert len(res["hours"]) == 24
    assert res["hours"][0] == "00h" and res["hours"][23] == "23h"
    assert res["is_live"] is True
    assert res["has_last_7d"] is True
    assert res["has_last_5h"] is True
    assert res["now_hour"] == 14
    assert res["has_6h_interpolated"] is False
    assert res["interpolated_6h_share_pct"] == 0.0
    assert res["active_days_count"] == 4
    assert len(res["active_days_by_hour"]) == 24
    assert res["active_days_by_hour"][9] == 2
    assert res["active_days_by_hour"][14] == 1
    assert set(res["totals"].keys()) >= {"tokens", "steps"}
    for metric_key in ("tokens", "steps"):
        bucket = res["totals"][metric_key]
        for arr_key in ("span_avg", "last_7d_avg", "last_5h", "p25", "p75"):
            assert len(bucket[arr_key]) == 24
    assert res["totals"]["steps"]["span_avg"][9] == 10.0
    assert res["totals"]["tokens"]["span_avg"][9] == 10000.0
    assert len(res["dayparts"]) == 4
    assert "hydrogen" in res["by_model"]


def test_v564_hourly_horizons_last_5h_midnight_wrap() -> None:
    """With now_hour=2, last_5h pulls 22, 23 from yesterday and 0, 1, 2 from today; 19 entries None."""
    today = date(2026, 12, 30)
    yest = today - timedelta(days=1)
    start_d = today - timedelta(days=6)
    s1_steps = {
        f"{yest.isoformat()}T21": 99,
        f"{yest.isoformat()}T22": 22,
        f"{yest.isoformat()}T23": 23,
        f"{today.isoformat()}T00": 10,
        f"{today.isoformat()}T01": 11,
        f"{today.isoformat()}T02": 12,
        f"{today.isoformat()}T03": 88,
    }
    s1_toks = {k: v * 1000 for k, v in s1_steps.items()}

    res = compute_hourly_horizons(s1_steps, s1_toks, start_d, today, today, 2)
    l5_steps = res["totals"]["steps"]["last_5h"]
    l5_toks = res["totals"]["tokens"]["last_5h"]

    assert res["has_last_5h"] is True
    assert l5_steps[22] == 22 and l5_steps[23] == 23
    assert l5_steps[0] == 10 and l5_steps[1] == 11 and l5_steps[2] == 12
    assert l5_toks[22] == 22000 and l5_toks[2] == 12000
    none_hours = [h for h in range(24) if h not in {22, 23, 0, 1, 2}]
    assert len(none_hours) == 19
    assert all(l5_steps[h] is None for h in none_hours)
    assert all(l5_toks[h] is None for h in none_hours)


def test_v564_hourly_horizons_non_live_suppression() -> None:
    """When is_live_window=False, live flags are False, now_hour is None, and 5h/7d overlays are suppressed."""
    today = date(2026, 12, 30)
    start_d = date(2026, 11, 1)
    end_d = date(2026, 11, 30)
    s1_steps = {"2026-11-15T10": 15, "2026-11-16T10": 25}
    s1_toks = {"2026-11-15T10": 15000, "2026-11-16T10": 25000}

    res = compute_hourly_horizons(
        s1_steps, s1_toks, start_d, end_d, today, 10, is_live_window=False
    )
    assert res["is_live"] is False
    assert res["has_last_5h"] is False
    assert res["has_last_7d"] is False
    assert res["now_hour"] is None
    for metric_key in ("tokens", "steps"):
        bucket = res["totals"][metric_key]
        assert bucket["last_7d_avg"] is None
        assert len(bucket["last_5h"]) == 24
        assert all(v is None for v in bucket["last_5h"])
        assert bucket["span_avg"][10] > 0


def test_v564_hourly_horizons_p25_p75_active_days_guard() -> None:
    """Hours with <4 active days emit None; hours with >=4 emit monotonic p25 <= p75 ints over nonzero obs."""
    today = date(2026, 12, 30)
    start_d = today - timedelta(days=14)
    # Hour 8: only 3 active days -> p25/p75 must be None.
    # Hour 10: 5 active days with nonzero values [10, 20, 30, 40, 50] -> p25=20, p75=40.
    # Hour 12: 4 active days in steps [5, 10, 15, 20], but 1 day has 0 tokens -> tokens nz=3 -> None.
    s1_steps: dict[str, int] = {}
    s1_toks: dict[str, int] = {}
    for idx, val in enumerate((10, 20, 30), start=1):
        ds = (today - timedelta(days=idx)).isoformat()
        s1_steps[f"{ds}T08"] = val
        s1_toks[f"{ds}T08"] = val * 100
    for idx, val in enumerate((50, 10, 40, 20, 30), start=1):
        ds = (today - timedelta(days=idx)).isoformat()
        s1_steps[f"{ds}T10"] = val
        s1_toks[f"{ds}T10"] = val * 1000
    # Zero entry on an extra day must not inflate nonzero observation count.
    s1_steps[f"{(today - timedelta(days=7)).isoformat()}T10"] = 0
    s1_toks[f"{(today - timedelta(days=7)).isoformat()}T10"] = 0
    for idx, (st, tk) in enumerate(((5, 500), (10, 1000), (15, 1500), (20, 0)), start=1):
        ds = (today - timedelta(days=idx)).isoformat()
        s1_steps[f"{ds}T12"] = st
        s1_toks[f"{ds}T12"] = tk

    res = compute_hourly_horizons(s1_steps, s1_toks, start_d, today, today, 14)
    st_p25, st_p75 = res["totals"]["steps"]["p25"], res["totals"]["steps"]["p75"]
    tk_p25, tk_p75 = res["totals"]["tokens"]["p25"], res["totals"]["tokens"]["p75"]

    assert st_p25[8] is None and st_p75[8] is None
    assert tk_p25[8] is None and tk_p75[8] is None

    assert isinstance(st_p25[10], int) and isinstance(st_p75[10], int)
    assert isinstance(tk_p25[10], int) and isinstance(tk_p75[10], int)
    assert st_p25[10] == 20 and st_p75[10] == 40
    assert tk_p25[10] == 20000 and tk_p75[10] == 40000
    assert st_p25[10] <= st_p75[10]
    assert tk_p25[10] <= tk_p75[10]

    assert isinstance(st_p25[12], int) and isinstance(st_p75[12], int)
    assert st_p25[12] <= st_p75[12]
    assert tk_p25[12] is None and tk_p75[12] is None


def test_v564_hourly_horizons_interpolated_6h_exclusion() -> None:
    """interpolated_6h_keys normalizes :00 suffixes and excludes slots from both last_7d_avg and last_5h."""
    today = date(2026, 12, 30)
    d1 = (today - timedelta(days=2)).isoformat()
    d2 = (today - timedelta(days=1)).isoformat()
    start_d = today - timedelta(days=7)

    interp_slot = f"{d1}T10"
    live_slot = f"{d2}T10"
    interp_5h_slot = f"{today.isoformat()}T14"
    other_slot = f"{today.isoformat()}T15"
    s1_steps = {interp_slot: 100, live_slot: 20, interp_5h_slot: 50, other_slot: 10}
    s1_toks = {interp_slot: 100000, live_slot: 20000, interp_5h_slot: 50000, other_slot: 10000}

    res = compute_hourly_horizons(
        s1_steps,
        s1_toks,
        start_d,
        today,
        today,
        15,
        interpolated_6h_keys={f"{interp_slot}:00", f"{interp_5h_slot}:00"},
    )
    assert res["has_6h_interpolated"] is True
    assert res["interpolated_6h_share_pct"] == 50.0
    # span_avg includes all slots ((100 + 20) / 2 = 60.0), while last_7d_avg and last_5h exclude interpolated slots.
    assert res["totals"]["steps"]["span_avg"][10] == 60.0
    assert res["totals"]["steps"]["last_7d_avg"][10] == 20.0
    assert res["totals"]["tokens"]["last_7d_avg"][10] == 20000.0
    assert res["totals"]["steps"]["last_7d_avg"][14] == 0.0
    assert res["totals"]["steps"]["last_5h"][14] in (None, 0)
    assert res["totals"]["tokens"]["last_5h"][14] in (None, 0)
    assert res["totals"]["steps"]["last_5h"][15] == 10
    assert res["totals"]["tokens"]["last_5h"][15] == 10000


def test_v564_hourly_horizons_by_model_sparsity() -> None:
    """Zero-only or out-of-window models and non-canonical/hostname-like keys are omitted from by_model."""
    for bad_key in ("box.lan", "api.example.com", "../secret"):
        assert _is_canonical_model_key(bad_key) is False
    assert _is_canonical_model_key("hydrogen") is True

    today = date(2026, 12, 30)
    start_d = today - timedelta(days=6)
    s1_steps = {f"{today.isoformat()}T11": 10}
    s1_toks = {f"{today.isoformat()}T11": 10000}
    s1_mod_steps = {
        "hydrogen": {f"{today.isoformat()}T11": 10},
        "carbon": {f"{today.isoformat()}T11": 0},
        "neon": {},
        "claude_opus_4_6": {f"{(start_d - timedelta(days=5)).isoformat()}T11": 50},
        "11111111-2222-4333-8444-555555555555": {f"{today.isoformat()}T11": 9},
        "/tmp/bad/path": {f"{today.isoformat()}T11": 9},
        "box.lan": {f"{today.isoformat()}T11": 9},
        "api.example.com": {f"{today.isoformat()}T11": 9},
        "../secret": {f"{today.isoformat()}T11": 9},
    }
    s1_mod_toks = {
        "hydrogen": {f"{today.isoformat()}T11": 10000},
        "carbon": {f"{today.isoformat()}T11": 0},
        "neon": {},
        "claude_opus_4_6": {f"{(start_d - timedelta(days=5)).isoformat()}T11": 50000},
    }

    res = compute_hourly_horizons(
        s1_steps,
        s1_toks,
        start_d,
        today,
        today,
        11,
        s1_mod_steps=s1_mod_steps,
        s1_mod_toks=s1_mod_toks,
        model_labels={"hydrogen": "Hydrogen 4", "carbon": "Carbon 4"},
    )
    assert list(res["by_model"].keys()) == ["hydrogen"]
    assert res["by_model"]["hydrogen"]["label"] == "Hydrogen 4"
    assert res["by_model"]["hydrogen"]["steps_span_avg"][11] == 10.0
    assert res["by_model"]["hydrogen"]["tokens_span_avg"][11] == 10000.0


def test_v564_hourly_horizons_dayparts_metrics() -> None:
    """Verify 4 dayparts, tok_per_step, 7d delta pct, and 5h aggregations."""
    today = date(2026, 12, 30)
    old_d = (today - timedelta(days=10)).isoformat()
    cur_d = today.isoformat()
    start_d = today - timedelta(days=12)

    s1_steps = {
        f"{old_d}T03": 10, f"{cur_d}T03": 10,
        f"{old_d}T09": 10, f"{cur_d}T09": 20,
        f"{old_d}T14": 10, f"{cur_d}T14": 30,
        f"{cur_d}T19": 5,
    }
    s1_toks = {
        f"{old_d}T03": 1000, f"{cur_d}T03": 1000,
        f"{old_d}T09": 1000, f"{cur_d}T09": 4000,
        f"{old_d}T14": 2000, f"{cur_d}T14": 6000,
        f"{cur_d}T19": 1500,
    }

    # now_hour=14 -> last_5h covers hours 10..14 (all inside afternoon except 10, 11 in morning).
    res = compute_hourly_horizons(s1_steps, s1_toks, start_d, today, today, 14)
    dps = {dp["id"]: dp for dp in res["dayparts"]}
    assert [dp["id"] for dp in res["dayparts"]] == ["overnight", "morning", "afternoon", "evening"]

    assert dps["overnight"]["tok_per_step"] == 100.0
    assert dps["overnight"]["tokens_7d_delta_pct"] == 0.0
    assert dps["overnight"]["steps_7d_delta_pct"] == 0.0
    assert dps["overnight"]["tokens_5h"] is None and dps["overnight"]["steps_5h"] is None

    # Morning span_avg tokens: (1000+4000)/2 = 2500.0, 7d: 4000.0 -> +60.0%.
    assert dps["morning"]["tokens_7d_delta_pct"] == 60.0
    assert dps["morning"]["steps_7d_delta_pct"] == round(((20.0 - 15.0) / 15.0) * 100.0, 1)
    assert dps["morning"]["tokens_5h"] is None and dps["morning"]["steps_5h"] is None

    # Afternoon hour 14 is inside 5h window (10..14).
    assert dps["afternoon"]["tokens_5h"] == 6000
    assert dps["afternoon"]["steps_5h"] == 30
    assert dps["afternoon"]["tok_per_step"] == 200.0

    assert dps["evening"]["tokens_5h"] is None and dps["evening"]["steps_5h"] is None


def test_v564_hourly_horizons_wire_drop_and_showcase_export() -> None:
    """Verify hourly_horizons is dropped from compact MCP wire and scrubbed/exported in showcase."""
    ops_src = (SRC_DIR / "agy_nexus" / "tools_ops.py").read_text(encoding="utf-8")
    tree = ast.parse(ops_src)
    drop_keys_found: set[str] | None = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "drop_keys" for t in node.targets
        ):
            val = ast.literal_eval(node.value)
            if isinstance(val, set):
                drop_keys_found = val
                break
    assert drop_keys_found is not None
    assert "hourly_horizons" in drop_keys_found

    eds = _load_showcase_exporter()
    assert "hourly_horizons" in eds._SNAP_KEYS

    dp = eds.ShowcaseDepersonalizer()
    sample_hh = {
        "hours": [f"{h:02d}h" for h in range(24)],
        "is_live": True,
        "interpolated_6h_share_pct": 12.34567,
        "by_model": {
            "hydrogen": {"label": "Hydrogen 4", "tokens_span_avg": [100.1234] * 24},
            "private-project-repo": {"label": "Leak", "tokens_span_avg": [1.0] * 24},
            "/home/alice/secret": {"label": "Leak", "tokens_span_avg": [1.0] * 24},
            "deadbeef-1111-4111-8111-222233334444": {"label": "Leak", "tokens_span_avg": [1.0] * 24},
        },
    }
    trimmed = eds._trim_bundle_for_snapshot(
        eds.depersonalize_stats_bundle({"hourly_horizons": sample_hh}, dp),
        "",
    )
    out_hh = trimmed["hourly_horizons"]
    assert out_hh["interpolated_6h_share_pct"] == 12.35
    assert list(out_hh["by_model"].keys()) == ["hydrogen"]
    assert out_hh["by_model"]["hydrogen"]["tokens_span_avg"][0] == 100.12


def test_v564_sanitize_hourly_horizons_strips_unknown_and_nonfinite() -> None:
    """_sanitize_hourly_horizons strips unknown top/daypart/by_model keys and non-finite floats when dp=None."""
    eds = _load_showcase_exporter()
    dirty_hh = {
        "hours": [f"{h:02d}h" for h in range(24)],
        "is_live": True,
        "interpolated_6h_share_pct": float("nan"),
        "secret_top_key": "192.168.1.99",
        "dayparts": [
            {
                "id": "morning",
                "label": "Morning",
                "tokens_span_avg": float("inf"),
                "steps_span_avg": 12.3456,
                "secret_dp_key": "/home/leak",
            }
        ],
        "by_model": {
            "hydrogen": {
                "label": "Hydrogen 4",
                "tokens_span_avg": [float("nan"), float("-inf"), 55.678] + [0.0] * 21,
                "secret_model_key": "drop-me",
            },
            "box.lan": {"label": "Leak", "tokens_span_avg": [1.0] * 24},
        },
    }
    clean = eds._sanitize_hourly_horizons(dirty_hh, dp=None)
    assert isinstance(clean, dict)
    assert "secret_top_key" not in clean
    assert "secret_dp_key" not in clean["dayparts"][0]
    assert list(clean["by_model"].keys()) == ["hydrogen"]
    assert "secret_model_key" not in clean["by_model"]["hydrogen"]
    assert clean["dayparts"][0]["steps_span_avg"] == 12.35
    assert clean["by_model"]["hydrogen"]["tokens_span_avg"][2] == 55.68
    json.dumps(clean, allow_nan=False)


def test_v566_hourly_horizons_by_mode_and_clamping() -> None:
    """Verify by_mode manual/automated split, clamping against totals, has_automated, and automated_pct."""
    today = date(2026, 12, 30)
    d1 = (today - timedelta(days=2)).isoformat()
    d2 = today.isoformat()
    start_d = today - timedelta(days=6)

    s1_steps = {f"{d1}T09": 10, f"{d2}T09": 10, f"{d2}T14": 10}
    s1_toks = {f"{d1}T09": 10000, f"{d2}T09": 10000, f"{d2}T14": 10000}
    # Hour 09 averages 5/10 automated; hour 14 exceeds total and clamps; hour 18 has no total slot.
    s1_auto_steps = {f"{d1}T09": 4, f"{d2}T09": 6, f"{d2}T14": 25, f"{d2}T18": 50}
    s1_auto_toks = {f"{d1}T09": 4000, f"{d2}T09": 6000, f"{d2}T14": 30000, f"{d2}T18": 50000}

    res = compute_hourly_horizons(
        s1_steps, s1_toks, start_d, today, today, 14,
        s1_auto_steps=s1_auto_steps, s1_auto_toks=s1_auto_toks,
    )
    assert res["has_automated"] is True
    assert res["automated_pct"] == 66.7
    assert set(res["by_mode"].keys()) == {"manual", "automated"}
    man, auto = res["by_mode"]["manual"], res["by_mode"]["automated"]
    assert man["label"] == "Manual / Interactive" and auto["label"] == "Automated"
    assert len(man["tokens_span_avg"]) == 24 and len(auto["tokens_span_avg"]) == 24
    assert len(man["steps_span_avg"]) == 24 and len(auto["steps_span_avg"]) == 24

    assert auto["tokens_span_avg"][9] == 5000.0 and man["tokens_span_avg"][9] == 5000.0
    assert auto["steps_span_avg"][9] == 5.0 and man["steps_span_avg"][9] == 5.0
    assert auto["tokens_span_avg"][14] == 10000.0 and man["tokens_span_avg"][14] == 0.0
    assert auto["steps_span_avg"][14] == 10.0 and man["steps_span_avg"][14] == 0.0
    assert auto["tokens_span_avg"][18] == 0.0 and auto["steps_span_avg"][18] == 0.0

    no_auto = compute_hourly_horizons(s1_steps, s1_toks, start_d, today, today, 14)
    assert no_auto["has_automated"] is False
    assert no_auto["automated_pct"] == 0.0
    assert all(v == 0.0 for v in no_auto["by_mode"]["automated"]["tokens_span_avg"])
    assert no_auto["by_mode"]["manual"]["tokens_span_avg"][9] == 10000.0


def test_v566_hourly_horizons_next_5h_reset_and_daypart_auto_fields() -> None:
    """Verify next_5h_reset gating on is_live and daypart automated_*/is_reset fields."""
    today = date(2026, 12, 30)
    cur_d = today.isoformat()
    start_d = today - timedelta(days=5)
    s1_steps = {f"{cur_d}T03": 10, f"{cur_d}T09": 20, f"{cur_d}T14": 10}
    s1_toks = {f"{cur_d}T03": 1000, f"{cur_d}T09": 2000, f"{cur_d}T14": 4000}
    s1_auto_steps = {f"{cur_d}T03": 6, f"{cur_d}T14": 5}
    s1_auto_toks = {f"{cur_d}T03": 750, f"{cur_d}T14": 1000}
    reset_meta = {
        "daypart_id": "afternoon", "reset_hour": 16, "reset_minute": 30,
        "hour_float": 16.5, "remaining_seconds": 5400, "is_ahead_today": True,
    }

    live = compute_hourly_horizons(
        s1_steps, s1_toks, start_d, today, today, 14, is_live_window=True,
        s1_auto_steps=s1_auto_steps, s1_auto_toks=s1_auto_toks, next_5h_reset=reset_meta,
    )
    assert live["next_5h_reset"] == reset_meta
    dps = {dp["id"]: dp for dp in live["dayparts"]}
    req_dp_keys = {
        "automated_tokens_span_avg", "manual_tokens_span_avg",
        "automated_steps_span_avg", "automated_pct", "is_reset",
    }
    for dp in live["dayparts"]:
        assert req_dp_keys <= set(dp.keys())

    assert dps["overnight"]["automated_tokens_span_avg"] == 750.0
    assert dps["overnight"]["manual_tokens_span_avg"] == 250.0
    assert dps["overnight"]["automated_steps_span_avg"] == 6.0
    assert dps["overnight"]["automated_pct"] == 75.0
    assert dps["overnight"]["is_reset"] is False

    assert dps["morning"]["automated_tokens_span_avg"] == 0.0
    assert dps["morning"]["manual_tokens_span_avg"] == 2000.0
    assert dps["morning"]["automated_steps_span_avg"] == 0.0
    assert dps["morning"]["automated_pct"] == 0.0
    assert dps["morning"]["is_reset"] is False

    assert dps["afternoon"]["automated_tokens_span_avg"] == 1000.0
    assert dps["afternoon"]["manual_tokens_span_avg"] == 3000.0
    assert dps["afternoon"]["automated_steps_span_avg"] == 5.0
    assert dps["afternoon"]["automated_pct"] == 25.0
    assert dps["afternoon"]["is_reset"] is True

    assert dps["evening"]["automated_tokens_span_avg"] == 0.0
    assert dps["evening"]["manual_tokens_span_avg"] == 0.0
    assert dps["evening"]["automated_steps_span_avg"] == 0.0
    assert dps["evening"]["automated_pct"] == 0.0
    assert dps["evening"]["is_reset"] is False

    hist = compute_hourly_horizons(
        s1_steps, s1_toks, start_d, today - timedelta(days=1), today, 14,
        is_live_window=False, s1_auto_steps=s1_auto_steps, s1_auto_toks=s1_auto_toks,
        next_5h_reset=reset_meta,
    )
    assert hist["is_live"] is False
    assert hist["next_5h_reset"] is None
    assert all(dp["is_reset"] is False for dp in hist["dayparts"])


