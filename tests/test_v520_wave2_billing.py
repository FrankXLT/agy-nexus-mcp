#!/usr/bin/env python3
"""tests/test_v520_wave2_billing.py — v5.2.0 Wave 2A Project Billing, Fleet Symmetry & Scoped Error Filtering."""
from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

from agy_nexus import (  # noqa: E402
    catalog_sync,
    code_health,
    config as cfg,
    fleet_index,
    gemini_budget,
    ls_quota_probe,
    model_pricing,
    project_billing,
    project_stats,
    sessions as sessions_mod,
    stats,
    stats_swr,
    wire_schemas,
)
from agy_nexus.telemetry_scanner import DISPLAY_TZ  # noqa: E402


def _clear_caches(bg_dir: Path | None = None) -> None:
    fleet_index.invalidate_fleet_index(bg_dir)
    stats_swr.clear_swr_cache()
    code_health.invalidate_code_health_cache()
    wire_schemas.clear_wire_schema_cache()
    catalog_sync.clear_catalog_git_cache()
    project_stats.clear_project_code_health_cache()


@pytest.fixture(autouse=True)
def _isolated_billing_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "antigravity"
    brain_dir = data_dir / "brain"
    cfg_dir = tmp_path / "config"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    db_file = data_dir / "conversation_summaries.db"
    for d in (data_dir / "conversations", brain_dir, cfg_dir / "projects", bg_dir):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("AGY_DISABLE_GITHUB_RELEASE_CHECK", "1")
    monkeypatch.setenv("AGY_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    monkeypatch.setenv("AGY_CONFIG_DIR", str(cfg_dir))
    monkeypatch.setenv("QUOTA_STATE_FILE", str(tmp_path / "quota_state.json"))
    for mod in (cfg, sessions_mod):
        for attr, val in (("AGY_DATA_DIR", data_dir), ("AGY_BRAIN_DIR", brain_dir), ("AGY_DB_FILE", db_file), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_BG_DIR", bg_dir)):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)
    _clear_caches()
    yield
    fleet_index.flush_pending_persists(timeout=2.0)
    _clear_caches()


def _write_transcript(brain_dir: Path, cid: str, rows: list[dict[str, Any]]) -> Path:
    t_path = brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"
    t_path.parent.mkdir(parents=True, exist_ok=True)
    t_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return t_path


def _seed_projects_and_db(db_file: Path, cfg_dir: Path, projects: list[tuple[str, str, str]], conv_rows: list[tuple[str, str, int, str, str, str]]) -> None:
    for pid, pname, ws in projects:
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": pname, "projectResources": {"resources": [{"folderUri": f"file://{ws}"}]}}),
            encoding="utf-8",
        )
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS conversation_summaries "
            "(conversation_id TEXT PRIMARY KEY, title TEXT, step_count INTEGER, last_modified_time TEXT, "
            "workspace_uris TEXT, status TEXT, parent_conversation_id TEXT, agent_name TEXT, project_id TEXT, killed INTEGER)"
        )
        conn.executemany(
            "INSERT OR REPLACE INTO conversation_summaries VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(cid, title, steps, lm, json.dumps([f"file://{ws}"]), "IDLE", "", "", pid, 0) for cid, title, steps, lm, ws, pid in conv_rows],
        )
        conn.commit()
    finally:
        conn.close()


def _quota_fixture() -> dict[str, Any]:
    return {
        "active_tier_profile": "ultra-20x",
        "active_mainchat_model": {"model_key": "hydrogen", "state_updated_date": "2026-12-01"},
        "pools": {"google": {"status": "HEALTHY"}, "claude": {"status": "HEALTHY"}, "gpt_oss": {"status": "HEALTHY"}},
        "live_quota": {"state": "LIVE", "ls_alive": True, "is_fresh": True, "source": "test"},
        "target_model_allocation": model_pricing.get_target_allocation_map("ultra-20x"),
    }


def test_compute_cache_savings_micros_matches_rate_epoch() -> None:
    bg_dir = cfg.AGY_BG_DIR
    d_iso = "2026-12-06"
    assert project_billing.compute_cache_savings_micros("hydrogen", d_iso, 0, bg_dir=bg_dir) == 0
    assert project_billing.compute_cache_savings_micros("hydrogen", d_iso, -500, bg_dir=bg_dir) == 0

    for mk in ("hydrogen", "carbon", "neon", "claude_sonnet_5_5"):
        ep = model_pricing.resolve_rate_epoch(mk, d_iso, forecast=False, bg_dir=bg_dir)
        cached = 2_500_000
        expected = round(cached * max(0, int(ep["input_micros"]) - int(ep["cache_read_micros"])) / 1_000_000)
        got = project_billing.compute_cache_savings_micros(mk, d_iso, cached, bg_dir=bg_dir)
        assert got == expected

    # Verify custom model_price_overrides.json takes effect
    (bg_dir / "model_price_overrides.json").write_text(
        json.dumps({"hydrogen": {"input_micros": 2_000_000, "cache_read_micros": 200_000, "output_micros": 8_000_000}}),
        encoding="utf-8",
    )
    model_pricing.clear_model_catalog_cache()
    assert project_billing.compute_cache_savings_micros("hydrogen", d_iso, 1_000_000, bg_dir=bg_dir) == 1_800_000
    model_pricing.clear_model_catalog_cache()


def test_build_home_project_cost_rows_allocation_and_direct_api() -> None:
    bg_dir = cfg.AGY_BG_DIR
    today = datetime.now(DISPLAY_TZ).date()
    ws_a, ws_b, ws_c = "/tmp/ws-alpha", "/tmp/ws-beta", "/tmp/ws-gamma"
    m_a = gemini_budget.settle_spend("h1", model_key="hydrogen", usage={"prompt_tokens": 2_000_000, "cached_tokens": 500_000, "output_tokens": 100_000}, bg_dir=bg_dir, project_id="proj-alpha", workspace=ws_a)
    m_b = gemini_budget.settle_spend("h2", model_key="carbon", usage={"prompt_tokens": 1_000_000, "cached_tokens": 0, "output_tokens": 200_000}, bg_dir=bg_dir, project_id="", workspace=ws_b)
    m_u = gemini_budget.settle_spend("h3", model_key="hydrogen", usage={"prompt_tokens": 500_000, "cached_tokens": 0, "output_tokens": 50_000}, bg_dir=bg_dir, project_id="unlinked-proj", workspace="/tmp/ws-unlinked")

    by_proj, _by_conv, tot_micros = project_billing.sum_project_direct_api_micros(bg_dir=bg_dir, start_d=today, end_d=today, now_ep=time.time())
    assert tot_micros == m_a + m_b + m_u

    top_projects = [
        {"project_id": "proj-alpha", "project_name": "Alpha", "workspace_path": ws_a, "color_slot": 0, "window_steps": 60, "window_tokens": 500_000, "window_cost_micros": 33_333_333},
        {"project_id": "proj-beta", "project_name": "Beta", "workspace_path": ws_b, "color_slot": 1, "window_steps": 30, "window_tokens": 300_000, "window_cost_micros": 33_333_333},
        {"project_id": "proj-gamma", "project_name": "Gamma", "workspace_path": ws_c, "color_slot": 2, "window_steps": 10, "window_tokens": 100_000, "window_cost_micros": 33_333_334},
    ]
    rows, alloc_idx = project_billing.build_home_project_cost_rows(
        top_projects, plan_usd=249.99, credits_usd=15.01, direct_api_by_proj=by_proj,
        cache_savings_by_proj={"proj-alpha": 1.25, "proj-beta": 0.4}, tokens_split_by_proj={"proj-alpha": (100_000, 400_000)},
    )
    assert len(rows) == 3
    assert round(sum(r["allocated_plan_usd"] for r in rows), 2) == 249.99
    assert round(sum(r["allocated_credits_usd"] for r in rows), 2) == 15.01
    assert round(sum(r["allocated_plan_share_usd"] for r in rows), 2) == 265.00
    assert abs(sum(r["pct_of_total_cost"] for r in rows) - 100.0) <= 0.3

    by_id = {r["project_id"]: r for r in rows}
    assert by_id["proj-alpha"]["direct_api_usd"] == round(m_a / 1_000_000.0, 2)
    assert by_id["proj-beta"]["direct_api_usd"] == round(m_b / 1_000_000.0, 2)
    assert by_id["proj-gamma"]["direct_api_usd"] == 0.0
    assert by_id["proj-alpha"]["cache_hit_pct"] == 80.0
    assert by_id["proj-alpha"]["cache_savings_usd"] == 1.25
    assert alloc_idx["proj-alpha"]["true_allocated_cost_usd"] == by_id["proj-alpha"]["true_allocated_cost_usd"]


def test_extract_proj_splits_and_scoped_ctx_symmetry() -> None:
    today = datetime.now(DISPLAY_TZ).date()
    bg_dir = cfg.AGY_BG_DIR
    d_iso = today.isoformat()
    sav_a1 = project_billing.compute_cache_savings_micros("hydrogen", d_iso, 800_000, bg_dir=bg_dir)
    sav_o1 = project_billing.compute_cache_savings_micros("carbon", d_iso, 400_000, bg_dir=bg_dir)
    root_stats = {
        "c-a1": {"tok_split": [200_000, 800_000, 50_000], "cache_savings_micros": sav_a1},
        "c-o1": {"tok_split": [100_000, 400_000, 25_000], "cache_savings_micros": sav_o1},
    }
    full_hier = {
        "top_projects": [
            {"project_id": "p-a", "project_name": "Project A", "color_slot": 0, "window_steps": 40, "window_tokens": 1_050_000, "window_cost_micros": 6_000_000, "sessions": [{"conversation_id": "c-a1", "window_steps": 40, "window_tokens": 1_050_000, "window_cost_micros": 6_000_000}]},
            {"project_id": "p-b", "project_name": "Project B", "color_slot": 1, "window_steps": 20, "window_tokens": 500_000, "window_cost_micros": 2_000_000, "sessions": [{"conversation_id": "c-b1", "window_steps": 20, "window_tokens": 500_000, "window_cost_micros": 2_000_000}]},
        ],
        "other_projects": {
            "project_id": "__other_projects__", "is_rollup": True,
            "projects": [{"project_id": "p-o", "project_name": "Project O", "color_slot": 10, "window_steps": 10, "window_tokens": 525_000, "window_cost_usd": 2.0}],
            "sessions": [{"conversation_id": "c-o1", "project_id": "p-o", "window_steps": 10, "window_tokens": 525_000, "window_cost_micros": 2_000_000}],
        },
    }
    base_cmp = {"effective_plan_cost_usd": 200.0, "credits_purchased_usd": 20.0, "est_api_retail_usd": 10.0}
    model_rows = [{"model_key": "hydrogen", "actual_calls": 40, "est_tokens": 1_050_000, "est_cost_usd": 6.0}]

    home_out = project_billing.attach_project_billing(
        {"project_hierarchy": full_hier, "billing_comparison": dict(base_cmp), "model_usage_vs_target": list(model_rows), "subagent_list": []},
        start_d=today, end_d=today, now_ep=time.time(), root_sess_stats=root_stats, bg_dir=bg_dir,
    )
    home_rows = {r["project_id"]: r for r in home_out["home_billing"]["project_cost_rows"]}
    assert home_rows["p-a"]["cached_tokens"] == 800_000
    assert home_rows["p-a"]["cache_hit_pct"] == 80.0
    assert home_rows["p-a"]["cache_savings_usd"] == round(sav_a1 / 1_000_000.0, 2)
    assert home_rows["p-o"]["cached_tokens"] == 400_000
    assert home_rows["p-o"]["cache_savings_usd"] == round(sav_o1 / 1_000_000.0, 2)
    # p-b lacks root_sess_stats -> falls back gracefully to split_estimated_tokens
    assert home_rows["p-b"]["cached_tokens"] == model_pricing.split_estimated_tokens(500_000)[1]

    # Scoped call with proj_meta / proj_retail_micros / proj_steps ctx must yield identical fleet_alloc_index
    scoped_hier = {"top_projects": [full_hier["top_projects"][0]], "other_projects": None, "idle_projects": []}
    fleet_ctx = {
        "proj_meta": {"p-a": {"project_id": "p-a", "project_name": "Project A"}, "p-b": {"project_id": "p-b", "project_name": "Project B"}, "p-o": {"project_id": "p-o", "project_name": "Project O"}},
        "proj_retail_micros": {"p-a": 6_000_000, "p-b": 2_000_000, "p-o": 2_000_000},
        "proj_steps": {"p-a": 40, "p-b": 20, "p-o": 10},
        "color_slots": {"p-a": 0, "p-b": 1, "p-o": 2},
    }
    scoped_out = project_billing.attach_project_billing(
        {"project_hierarchy": scoped_hier, "project_scope": {"project_id": "p-a", "project_name": "Project A", "sessions": []}, "billing_comparison": dict(base_cmp), "model_usage_vs_target": list(model_rows), "subagent_list": [], "period": {"end_date": d_iso}},
        start_d=today, end_d=today, now_ep=time.time(), root_sess_stats={"c-a1": root_stats["c-a1"]}, fleet_billing_ctx=fleet_ctx, bg_dir=bg_dir,
    )
    alloc_cmp_keys = ("allocated_plan_usd", "allocated_credits_usd", "allocated_plan_share_usd", "direct_api_usd", "true_allocated_cost_usd", "pool_share_pct", "pct_of_total_cost", "api_retail_value_usd")
    home_idx = home_out["home_billing"]["fleet_alloc_index"]
    assert set(scoped_out["home_billing"]["fleet_alloc_index"]) == set(home_idx)
    for pid in home_idx:
        for k in alloc_cmp_keys:
            assert scoped_out["home_billing"]["fleet_alloc_index"][pid][k] == home_idx[pid][k]
    assert scoped_out["home_billing"]["fleet_alloc_index"]["p-a"]["cache_savings_usd"] == home_idx["p-a"]["cache_savings_usd"]
    assert scoped_out["project_billing"]["allocated_plan_share_usd"] == home_rows["p-a"]["allocated_plan_share_usd"]

    # Scoped call with synthetic ctx["top_projects"] also yields identical fleet_alloc_index
    syn_out = project_billing.attach_project_billing(
        {"project_hierarchy": scoped_hier, "project_scope": {"project_id": "p-a", "project_name": "Project A", "sessions": []}, "billing_comparison": dict(base_cmp), "model_usage_vs_target": list(model_rows), "subagent_list": [], "period": {"end_date": d_iso}},
        start_d=today, end_d=today, now_ep=time.time(), root_sess_stats=root_stats,
        fleet_billing_ctx={"top_projects": [*full_hier["top_projects"], full_hier["other_projects"]]}, bg_dir=bg_dir,
    )
    assert syn_out["home_billing"]["fleet_alloc_index"] == home_idx


def test_end_to_end_home_vs_scoped_symmetry_and_error_filtering(monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, brain_dir, cfg_dir, bg_dir, db_file = cfg.AGY_DATA_DIR, cfg.AGY_BRAIN_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_BG_DIR, cfg.AGY_DB_FILE
    now_loc = datetime.now(DISPLAY_TZ)
    d_iso = now_loc.date().isoformat()
    ts_iso = now_loc.isoformat()
    ws_a, ws_b = "/tmp/ws-alpha", "/tmp/ws-beta"
    _seed_projects_and_db(
        db_file, cfg_dir,
        [("proj-alpha", "Alpha App", ws_a), ("proj-beta", "Beta Lib", ws_b)],
        [("conv-a1", "Alpha Main", 2, ts_iso, ws_a, "proj-alpha"), ("conv-b1", "Beta Main", 2, ts_iso, ws_b, "proj-beta")],
    )
    _write_transcript(brain_dir, "conv-a1", [
        {"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen", "created_at": ts_iso, "input_tokens": 200_000, "cache_read_tokens": 800_000, "output_tokens": 20_000, "content": "ok"},
        {"type": "PLANNER_RESPONSE", "model": "gemini-4-carbon", "created_at": ts_iso, "input_tokens": 100_000, "cache_read_tokens": 400_000, "output_tokens": 10_000, "content": "done"},
    ])
    _write_transcript(brain_dir, "conv-b1", [
        {"type": "PLANNER_RESPONSE", "model": "claude-sonnet-5-5", "created_at": ts_iso, "input_tokens": 300_000, "cache_read_tokens": 600_000, "output_tokens": 30_000, "content": "beta"},
        {"type": "PLANNER_RESPONSE", "model": "claude-sonnet-5-5", "created_at": ts_iso, "status": "ERROR", "error": "503 Service Unavailable", "content": "503 Service Unavailable"},
    ])
    # Cross-project runtime error events in error_events.jsonl
    (bg_dir / "error_events.jsonl").write_text(
        "\n".join([
            json.dumps({"ts": now_loc.timestamp(), "category": "timeout_stream_drop", "source": "agy_launcher", "conv_id": "conv-a1", "workspace": ws_a, "model_key": "hydrogen", "detail": "stream reset"}),
            json.dumps({"ts": now_loc.timestamp(), "category": "provider_overload_5xx", "source": "agy_launcher", "conv_id": "conv-b1", "workspace": ws_b, "model_key": "claude_sonnet_5_5", "detail": "502 Bad Gateway"}),
        ]) + "\n",
        encoding="utf-8",
    )
    # Direct API spend attributed to Alpha and Beta
    m_a = gemini_budget.settle_spend("ha", model_key="hydrogen", usage={"prompt_tokens": 1_000_000, "cached_tokens": 0, "output_tokens": 100_000}, bg_dir=bg_dir, project_id="proj-alpha", workspace=ws_a)
    m_b = gemini_budget.settle_spend("hb", model_key="carbon", usage={"prompt_tokens": 500_000, "cached_tokens": 0, "output_tokens": 50_000}, bg_dir=bg_dir, project_id="proj-beta", workspace=ws_b)
    quota_ov = _quota_fixture()

    def _assert_symmetry(home_b: dict[str, Any], scoped_a: dict[str, Any], scoped_b: dict[str, Any]) -> None:
        home_rows = {r["project_id"]: r for r in home_b["home_billing"]["project_cost_rows"]}
        assert set(home_rows) == {"proj-alpha", "proj-beta"}
        for pid, sb in (("proj-alpha", scoped_a), ("proj-beta", scoped_b)):
            pb = sb["project_billing"]
            hr = home_rows[pid]
            assert abs(pb["allocated_plan_usd"] - hr["allocated_plan_usd"]) <= 0.01
            assert abs(pb["allocated_plan_share_usd"] - hr["allocated_plan_share_usd"]) <= 0.01
            assert abs(pb["true_allocated_cost_usd"] - hr["true_allocated_cost_usd"]) <= 0.01
            assert pb["direct_api_usd"] == hr["direct_api_usd"]
        pb_a = scoped_a["project_billing"]
        assert pb_a["direct_api_usd"] == round(m_a / 1_000_000.0, 2)
        assert scoped_b["project_billing"]["direct_api_usd"] == round(m_b / 1_000_000.0, 2)
        assert [r["conversation_id"] for r in pb_a["session_cost_ledger"]] == ["conv-a1"]
        s_row = pb_a["session_cost_ledger"][0]
        assert s_row["uncached_input_tokens"] == 300_000
        assert s_row["cached_input_tokens"] == 1_200_000
        assert s_row["output_tokens"] == 30_000
        assert s_row["cache_hit_pct"] == 80.0
        assert s_row["direct_api_usd"] == 0.0
        rc_a = {r["model_key"]: r for r in pb_a["model_rate_card"]}
        assert rc_a["hydrogen"]["cached_input_tokens"] == 800_000
        assert rc_a["hydrogen"]["cache_savings_usd"] == round(project_billing.compute_cache_savings_micros("hydrogen", d_iso, 800_000, bg_dir=bg_dir) / 1_000_000.0, 2)
        assert rc_a["carbon"]["cached_input_tokens"] == 400_000
        # Scoped error telemetry isolates Alpha from Beta's 502/503 errors
        err_a = scoped_a["error_summary"]
        cats_a = {c["key"]: c["count"] for c in err_a["by_category"]}
        cats_b = {c["key"]: c["count"] for c in scoped_b["error_summary"]["by_category"]}
        assert err_a["total_errors"] == 1
        assert cats_a["timeout_stream_drop"] == 1
        assert cats_a["provider_overload_5xx"] == 0
        assert cats_b["provider_overload_5xx"] >= 1

    # 1) RAM FleetIndex path (get_or_slice_stats_bundle)
    ram_home = fleet_index.get_or_slice_stats_bundle(brain_dir=brain_dir, db_file=db_file, agy_config_dir=cfg_dir, bg_dir=bg_dir, data_dir=data_dir, period="current_month", include_ascii=False, persist_async=False, quota_override=quota_ov)
    ram_a = fleet_index.get_or_slice_stats_bundle(brain_dir=brain_dir, db_file=db_file, agy_config_dir=cfg_dir, bg_dir=bg_dir, data_dir=data_dir, period="current_month", project_id="proj-alpha", include_ascii=False, persist_async=False, quota_override=quota_ov)
    ram_b = fleet_index.get_or_slice_stats_bundle(brain_dir=brain_dir, db_file=db_file, agy_config_dir=cfg_dir, bg_dir=bg_dir, data_dir=data_dir, period="current_month", project_id="proj-beta", include_ascii=False, persist_async=False, quota_override=quota_ov)
    _assert_symmetry(ram_home, ram_a, ram_b)

    # 2) Cold stats.build_nexus_stats_bundle path (bypass RAM slicer via hook wrapper)
    orig_loader = stats.load_cost_ledger
    monkeypatch.setattr(stats, "load_cost_ledger", lambda *a, **kw: orig_loader(*a, **kw))
    cold_home = stats.build_nexus_stats_bundle(brain_dir=brain_dir, db_file=db_file, agy_config_dir=cfg_dir, bg_dir=bg_dir, data_dir=data_dir, period="current_month", include_ascii=False, quota_override=quota_ov)
    cold_a = stats.build_nexus_stats_bundle(brain_dir=brain_dir, db_file=db_file, agy_config_dir=cfg_dir, bg_dir=bg_dir, data_dir=data_dir, period="current_month", project_id="proj-alpha", include_ascii=False, quota_override=quota_ov)
    cold_b = stats.build_nexus_stats_bundle(brain_dir=brain_dir, db_file=db_file, agy_config_dir=cfg_dir, bg_dir=bg_dir, data_dir=data_dir, period="current_month", project_id="proj-beta", include_ascii=False, quota_override=quota_ov)
    _assert_symmetry(cold_home, cold_a, cold_b)
