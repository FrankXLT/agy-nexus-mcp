"""tests/test_v500_stats_wiring.py — W1-E stats.py & stats_budget_views.py wiring unit tests."""
from __future__ import annotations

import ast
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import __version__, config as cfg, stats, stats_budget_views  # noqa: E402
from agy_nexus.telemetry_scanner import DISPLAY_TZ  # noqa: E402


def _setup_dirs(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    data_dir, brain_dir, cfg_dir, bg_dir = tmp_path / "data", tmp_path / "brain", tmp_path / "cfg", tmp_path / "bg"
    for d in (data_dir / "conversations", brain_dir, cfg_dir, bg_dir):
        d.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "mcp_config.json").write_text("{}", encoding="utf-8")
    return data_dir, brain_dir, cfg_dir, bg_dir


def test_calendar_year_heatmap_and_post_sunset_suppression(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify to_date emits Jan 1 - Dec 31 calendar-year heatmap and post_sunset_calls suppresses stale MODEL_SUNSET."""
    data_dir, brain_dir, cfg_dir, bg_dir = _setup_dirs(tmp_path)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    # Mock today = 2026-12-05
    class _FixedDt(stats.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 5, 14, 0, 0, tzinfo=tz)

    monkeypatch.setattr(stats, "datetime", _FixedDt)
    monkeypatch.setattr(stats, "get_code_health_summary", lambda *_a, **_kw: {"version": {"installed": __version__, "status": "up_to_date"}})
    monkeypatch.setattr(stats, "load_db_conversations", lambda *_a, **_kw: {})
    monkeypatch.setattr(stats, "load_agent_target_map", lambda *_a, **_kw: {})
    monkeypatch.setattr(stats, "load_agent_role_specs", lambda *_a, **_kw: {})
    monkeypatch.setattr("agy_nexus.session_tree.build_project_session_tree", lambda **_: {"projects": [], "routing_telemetry": {}, "backup_321": {}})

    # Pre-sunset argon calls on 2026-11-28, only carbon calls on 2026-12-04
    fake_cache = {
        "sess-pre-sunset": {
            "day_steps": {"2026-11-28": 12, "2026-12-04": 8},
            "day_tokens": {"2026-11-28": 120_000, "2026-12-04": 80_000},
            "day_tools": {"2026-11-28": 4, "2026-12-04": 2},
            "day_models": {"2026-11-28": {"argon": 12}, "2026-12-04": {"carbon": 8}},
            "day_model_tokens": {"2026-11-28": {"argon": 120_000}, "2026-12-04": {"carbon": 80_000}},
            "slot_1h_steps": {"2026-11-28T10": 12, "2026-12-04T10": 8},
            "slot_1h_tokens": {"2026-11-28T10": 120_000, "2026-12-04T10": 80_000},
            "slot_1h_models": {"2026-11-28T10": {"argon": 12}, "2026-12-04T10": {"carbon": 8}},
            "slot_1h_model_tokens": {"2026-11-28T10": {"argon": 120_000}, "2026-12-04T10": {"carbon": 80_000}},
            "last_conv_model": "carbon",
        }
    }
    monkeypatch.setattr(stats, "scan_transcript_stats", lambda *_a, **_kw: fake_cache)

    # 1. QTD to_date -> full 2026 calendar year (2025-12-29..2027-01-03), future > 2026-12-05
    qtd = stats.build_nexus_stats_bundle(
        data_dir=data_dir, brain_dir=brain_dir, db_file=tmp_path / "missing.db",
        agy_config_dir=cfg_dir, bg_dir=bg_dir,
        timeframe="quarter", horizon_mode="to_date", anchor_date="2026-12-05", include_ascii=False,
    )
    hm_qtd = qtd["heatmap_series"]
    assert hm_qtd[0]["date"] == "2025-12-29" and hm_qtd[-1]["date"] == "2027-01-03"
    assert len(hm_qtd) == 371
    fut_cells = [c for c in hm_qtd if c["date"] > "2026-12-05"]
    assert len(fut_cells) == 29 and all(c["future"] and c["level"] == -1 and c["steps"] == 0 for c in fut_cells)

    # argon has 12 pre-sunset calls in QTD, 0 post-sunset calls -> MODEL_SUNSET suppressed!
    argon_row = next(r for r in qtd["model_usage_vs_target"] if r["model_key"] == "argon")
    assert argon_row["actual_calls"] == 12
    assert argon_row["post_sunset_calls"] == 0
    assert not any(a["code"] == "MODEL_SUNSET" for a in (qtd["usage_calibrator"].get("alerts") or []))

    # 2. Add post-sunset argon calls on 2026-12-02 -> post_sunset_calls == 3 -> MODEL_SUNSET fires!
    fake_cache["sess-pre-sunset"]["day_steps"]["2026-12-02"] = 3
    fake_cache["sess-pre-sunset"]["day_models"]["2026-12-02"] = {"argon": 3}
    fake_cache["sess-pre-sunset"]["slot_1h_steps"]["2026-12-02T11"] = 3
    fake_cache["sess-pre-sunset"]["slot_1h_models"]["2026-12-02T11"] = {"argon": 3}

    qtd2 = stats.build_nexus_stats_bundle(
        data_dir=data_dir, brain_dir=brain_dir, db_file=tmp_path / "missing.db",
        agy_config_dir=cfg_dir, bg_dir=bg_dir,
        timeframe="quarter", horizon_mode="to_date", anchor_date="2026-12-05", include_ascii=False,
    )
    argon_row2 = next(r for r in qtd2["model_usage_vs_target"] if r["model_key"] == "argon")
    assert argon_row2["post_sunset_calls"] == 3
    assert any(a["code"] == "MODEL_SUNSET" and "argon" in a.get("affected_models", []) for a in (qtd2["usage_calibrator"].get("alerts") or []))


def test_live_quota_and_api_metered_spend_wired_into_billing_comparison(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify quota_info and settled gemini_budget spend wire cleanly into billing_comparison."""
    data_dir, brain_dir, cfg_dir, bg_dir = _setup_dirs(tmp_path)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(stats, "scan_transcript_stats", lambda *_a, **_kw: {})
    monkeypatch.setattr(stats, "load_db_conversations", lambda *_a, **_kw: {})
    monkeypatch.setattr(stats, "get_code_health_summary", lambda *_a, **_kw: {"version": {"installed": __version__, "status": "up_to_date"}})
    monkeypatch.setattr("agy_nexus.session_tree.build_project_session_tree", lambda **_: {"projects": [], "routing_telemetry": {}, "backup_321": {}})

    now_loc = datetime.now(DISPLAY_TZ)
    # Seed settled API spend ($3.75 total inside current window) plus an out-of-window entry (200 days ago)
    budget_ledger = {
        "version": 1,
        "limits_micros": {"5h": 5_000_000, "7d": 20_000_000},
        "entries": [
            {"ts": now_loc.timestamp() - 600, "micros": 1_250_000, "model": "hydrogen"},
            {"ts": now_loc.timestamp() - 300, "micros": 2_500_000, "model": "carbon"},
            {"ts": now_loc.timestamp() - 200 * 86400, "micros": 9_990_000, "model": "carbon"},
        ],
        "holds": [],
    }
    (bg_dir / "gemini_api_budget.json").write_text(json.dumps(budget_ledger), encoding="utf-8")

    live_quota = {
        "active_tier_profile": "ultra-20x",
        "active_mainchat_model": {"model_key": "carbon", "state_updated_date": now_loc.date().isoformat()},
        "pools": {
            "google": {"bucket_5h": {"remaining_pct": 80.0, "used_pct": 20.0}, "bucket_weekly": {"remaining_pct": 58.0, "used_pct": 42.0}},
            "claude": {"bucket_5h": {"remaining_pct": 95.0, "used_pct": 5.0}, "bucket_weekly": {"remaining_pct": 90.0, "used_pct": 10.0}},
        },
        "target_model_allocation": {},
    }
    monkeypatch.setattr(stats, "get_live_quota_and_pool_status", lambda *_a, **_kw: dict(live_quota))

    b = stats.build_nexus_stats_bundle(
        data_dir=data_dir, brain_dir=brain_dir, db_file=tmp_path / "missing.db",
        agy_config_dir=cfg_dir, bg_dir=bg_dir, period="current_month", include_ascii=False,
    )
    bc = b["billing_comparison"]
    assert bc["quota_load_source"] == "live_quota"
    assert bc["base_20x_load_pct"] == 42.0
    assert bc["api_metered_usd"] == 3.75
    assert bc["actual_spend_usd"] == round(bc["effective_plan_cost_usd"] + 3.75, 2)

    # Unconfigured / missing budget file cleanly defaults api_metered_usd to 0.0
    (bg_dir / "gemini_api_budget.json").unlink()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    b2 = stats.build_nexus_stats_bundle(
        data_dir=data_dir, brain_dir=brain_dir, db_file=tmp_path / "missing.db",
        agy_config_dir=cfg_dir, bg_dir=bg_dir, period="current_month", include_ascii=False,
    )
    assert b2["billing_comparison"]["api_metered_usd"] == 0.0


def test_efficiency_metrics_api_digest_and_no_schema_warning_wired(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify mcp_schema_warning & code_survival_pct are absent while api_digest, edits_per_file_per_session, and tool_success_pct are wired."""
    data_dir, brain_dir, cfg_dir, bg_dir = _setup_dirs(tmp_path)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    q = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 70.0}}, "claude": {"bucket_weekly": {"remaining_pct": 85.0}}}}

    # 1. attach_budget_and_advisor_views must NOT attach mcp_schema_warning even with heavy servers
    mcp_dir = data_dir / "mcp" / "portainer"
    mcp_dir.mkdir(parents=True, exist_ok=True)
    (mcp_dir / "tools.json").write_text("x" * 220_000, encoding="utf-8")
    heavy_bundle: dict[str, Any] = {
        "rework_summary": {"edit_ops": 4},
        "wire_telemetry": {
            "schema_servers": [
                {"server": "portainer", "schema_bytes": 147_768, "tool_count": 40},
                {"server": "firewalla", "schema_bytes": 74_000, "tool_count": 20},
            ]
        },
        "model_usage_vs_target": [],
    }
    out = stats_budget_views.attach_budget_and_advisor_views(heavy_bundle, quota_info=q, bg_dir=bg_dir, data_dir=data_dir)
    assert "mcp_schema_warning" not in out["rework_summary"]
    assert "mcp_schema_warning" not in out["run_advisor"]
    assert "mcp_schema_warning" not in out["run_advisor"]["recommended_setup"]
    assert "MCP Schema Warning" not in out["run_advisor"]["launch_card"]

    # 2. Efficiency metrics: edits_per_file_per_session + tool_success_pct wired; code_survival_pct absent
    assert "code_survival_pct" not in stats_budget_views.EFFICIENCY_METRIC_KEYS
    assert "edits_per_file_per_session" in stats_budget_views.EFFICIENCY_METRIC_KEYS
    assert "tool_success_pct" in stats_budget_views.EFFICIENCY_METRIC_KEYS

    rw_summary = stats_budget_views.build_rework_summary(
        {
            "rework_counters": {"edit_ops": 9, "unique_files_edited": 3, "rework_loops": 1, "failed_tool_steps": 2, "read_bytes": 4096},
            "root_sess_stats": {
                "s1": {"win_steps": 20, "win_tools": 25, "rework_counters": {"edit_ops": 6, "unique_files_edited": 2}, "_edited_file_hashes": {"a", "b"}},
                "s2": {"win_steps": 15, "win_tools": 15, "rework_counters": {"edit_ops": 3, "unique_files_edited": 1}, "_edited_file_hashes": {"c"}},
            },
        },
        window_steps=35,
        window_tools=40,
    )
    assert rw_summary["edits_per_file_per_session"] == 3.0
    assert rw_summary["tool_success_pct"] == 95.0
    assert "code_survival_pct" not in rw_summary

    extracted = stats_budget_views.extract_efficiency_fields({"edit_ops": 4, "unique_files_edited": 2, "failed_tool_steps": 1}, steps=10, tools=20)
    assert extracted["edits_per_file_per_session"] == 2.0
    assert extracted["tool_success_pct"] == 95.0
    assert "code_survival_pct" not in extracted

    # 3. Full stats bundle wires api_digest + edits_per_file_per_session + tool_success_pct and omits code_survival_pct/mcp_schema_warning
    (bg_dir / "api_digest_state.json").write_text(
        json.dumps({"version": 1, "cadence_hours": 6, "last_status": "ok", "rework_verdict": "Steady iteration", "sessions_reviewed": 1}),
        encoding="utf-8",
    )
    today_iso = datetime.now(DISPLAY_TZ).date().isoformat()
    fake_cache = {
        "sess-eff-1": {
            "day_steps": {today_iso: 10},
            "day_tokens": {today_iso: 50_000},
            "day_tools": {today_iso: 20},
            "day_models": {today_iso: {"hydrogen": 10}},
            "day_model_tokens": {today_iso: {"hydrogen": 50_000}},
            "day_rework": {today_iso: {"edit_ops": 6, "unique_files_edited": 2, "rework_loops": 1, "failed_tool_steps": 1, "read_bytes": 2048, "file_hashes": ["f1", "f2"]}},
            "last_conv_model": "hydrogen",
        }
    }
    monkeypatch.setattr(stats, "scan_transcript_stats", lambda *_a, **_kw: fake_cache)
    monkeypatch.setattr(stats, "load_db_conversations", lambda *_a, **_kw: {})
    monkeypatch.setattr(stats, "get_code_health_summary", lambda *_a, **_kw: {"version": {"installed": __version__, "status": "up_to_date"}})
    monkeypatch.setattr("agy_nexus.session_tree.build_project_session_tree", lambda **_: {"projects": [], "routing_telemetry": {}, "backup_321": {}})

    bundle = stats.build_nexus_stats_bundle(
        data_dir=data_dir, brain_dir=brain_dir, db_file=tmp_path / "missing.db",
        agy_config_dir=cfg_dir, bg_dir=bg_dir, period="current_month", include_ascii=False,
    )
    assert bundle["api_digest"]["cadence_hours"] == 6
    assert bundle["api_digest"]["model_key"] == "hydrogen"
    assert bundle["api_digest"]["model_label"] == "Hydrogen 4"
    assert bundle["api_digest"]["rework_verdict"] == "Steady iteration"
    assert bundle["rework_summary"]["edits_per_file_per_session"] == 3.0
    assert bundle["rework_summary"]["tool_success_pct"] == 95.0
    assert "code_survival_pct" not in bundle["rework_summary"]
    assert "mcp_schema_warning" not in bundle["rework_summary"]
    assert "mcp_schema_warning" not in bundle["run_advisor"]


def test_w1e_owned_modules_line_and_function_budgets() -> None:
    """Enforce <= 500 lines per module and <= 100 lines per function on stats.py and stats_budget_views.py."""
    for rel in ("src/agy_nexus/stats.py", "src/agy_nexus/stats_budget_views.py"):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        lines = txt.splitlines()
        assert len(lines) <= 500, f"{rel} has {len(lines)} lines (>500)"
        for node in ast.walk(ast.parse(txt)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                assert span <= 100, f"{rel}:{node.name} has {span} lines (>100)"

