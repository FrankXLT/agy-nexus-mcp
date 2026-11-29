"""tests/test_v440_recent_windows.py — Stage 2A Rolling 5h/7d Windows, Pool Splits, Recent Models & Model Breakdown."""
from __future__ import annotations

import ast
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import stats, stats_recent  # noqa: E402
from agy_nexus.telemetry_scanner import DISPLAY_TZ  # noqa: E402


def _write_transcript(
    brain_dir: Path,
    cid: str,
    entries: list[tuple[datetime, str, int, int]],
) -> None:
    """Write minimal PLANNER_RESPONSE transcript entries under brain_dir/cid."""
    log_dir = brain_dir / cid / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for idx, (dt, model_id, in_tok, out_tok) in enumerate(entries, start=1):
        lines.append(json.dumps({
            "step_index": idx,
            "type": "PLANNER_RESPONSE",
            "created_at": dt.isoformat(),
            "model": model_id,
            "input_tokens": in_tok,
            "cache_read_tokens": 0,
            "output_tokens": out_tok,
        }))
    (log_dir / "transcript.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_synthetic_env(tmp_path: Path, monkeypatch) -> dict[str, Any]:
    data_dir, brain_dir, cfg_dir, bg_dir = tmp_path / "data", tmp_path / "brain", tmp_path / "cfg", tmp_path / "bg"
    for d in (data_dir / "conversations", brain_dir, cfg_dir, bg_dir):
        d.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "missing.vscdb"
    (cfg_dir / "mcp_config.json").write_text("{}", encoding="utf-8")

    now_loc = datetime.now(DISPLAY_TZ).replace(minute=15, second=0, microsecond=0)
    t_2h = now_loc - timedelta(hours=2)
    t_3d = now_loc - timedelta(days=3)
    t_12d = now_loc - timedelta(days=12)

    cid_alpha = "11111111-1111-4111-8111-111111111111"
    cid_alpha_sub = "22222222-2222-4222-8222-222222222222"
    cid_beta = "33333333-3333-4333-8333-333333333333"

    # Project Alpha: 2h ago Google (carbon) + 3d ago Partner (sonnet) + 12d ago Google (argon)
    _write_transcript(brain_dir, cid_alpha, [
        (t_2h, "MODEL_PLACEHOLDER_M427", 10_000, 2_000),
        (t_2h, "MODEL_PLACEHOLDER_M427", 10_000, 2_000),
        (t_3d, "MODEL_PLACEHOLDER_M405", 20_000, 5_000),
        (t_12d, "MODEL_PLACEHOLDER_M417", 50_000, 10_000),
    ])
    # Subagent under Alpha: 2h ago flash-surgeon (flash) + 3d ago explicit sonnet
    _write_transcript(brain_dir, cid_alpha_sub, [
        (t_2h, "MODEL_PLACEHOLDER_M319", 4_000, 1_000),
        (t_3d, "MODEL_PLACEHOLDER_M405", 8_000, 2_000),
    ])
    # Project Beta: 2h ago Partner (sonnet)
    _write_transcript(brain_dir, cid_beta, [
        (t_2h, "MODEL_PLACEHOLDER_M405", 15_000, 5_000),
    ])

    fake_tree = {
        "projects": [
            {
                "project_id": "ws:alpha", "project_name": "Alpha App", "workspaces": ["/home/dev/alpha"],
                "sessions": [
                    {"conversation_id": cid_alpha, "project_id": "ws:alpha", "project_name": "Alpha App", "workspace_path": "/home/dev/alpha", "title": "Alpha Main", "step_count": 4, "status": "RUNNING", "last_updated_ts": t_2h.timestamp()},
                ],
            },
            {
                "project_id": "ws:beta", "project_name": "Beta Service", "workspaces": ["/home/dev/beta"],
                "sessions": [
                    {"conversation_id": cid_beta, "project_id": "ws:beta", "project_name": "Beta Service", "workspace_path": "/home/dev/beta", "title": "Beta Main", "step_count": 1, "status": "IDLE", "last_updated_ts": t_2h.timestamp()},
                ],
            },
        ],
        "routing_telemetry": {}, "backup_321": {},
    }
    monkeypatch.setattr("agy_nexus.session_tree.build_project_session_tree", lambda **_: fake_tree)
    monkeypatch.setattr(stats, "load_db_conversations", lambda *_: {
        cid_alpha: {"project_id": "ws:alpha", "workspace": "/home/dev/alpha", "title": "Alpha Main", "step_count": 4, "is_subagent": False},
        cid_alpha_sub: {"project_id": "ws:alpha", "workspace": "/home/dev/alpha", "title": "Flash Sub", "step_count": 2, "is_subagent": True, "parent_id": cid_alpha, "agent_name": "flash-surgeon"},
        cid_beta: {"project_id": "ws:beta", "workspace": "/home/dev/beta", "title": "Beta Main", "step_count": 1, "is_subagent": False},
    })
    return {"data_dir": data_dir, "brain_dir": brain_dir, "db_file": db_file, "cfg_dir": cfg_dir, "bg_dir": bg_dir}


def test_v440_rolling_5h_7d_across_all_topbar_ranges(tmp_path: Path, monkeypatch) -> None:
    """last_5h and last_7d emit on Model, Subagent, and Top Projects rows regardless of topbar period."""
    env = _build_synthetic_env(tmp_path, monkeypatch)

    for period_arg in ("current_month", "last_90d", "today", "ytd", "last_month"):
        b = stats.build_nexus_stats_bundle(
            data_dir=env["data_dir"], brain_dir=env["brain_dir"], db_file=env["db_file"],
            config_dir=env["cfg_dir"], bg_dir=env["bg_dir"], period=period_arg,
            include_ascii=False, compact_sessions=True,
        )
        expected_live = period_arg != "last_month"
        assert b["live"] is expected_live
        assert b["period"]["live"] is expected_live
        if period_arg == "last_month":
            assert b["period"]["offset"] == -1

        models = {r["model_key"]: r for r in b["model_usage_vs_target"]}
        assert "gpt_oss_120b" not in models
        assert {"carbon", "neon", "hydrogen", "claude_opus_5_5", "claude_sonnet_5_5", "flash_3_8"} <= set(models)
        for m in models.values():
            for wk in ("last_5h", "prev_5h", "last_7d", "prev_7d"):
                w = m[wk]
                assert {"steps", "tokens", "cost_micros", "cost_usd", "steps_pct", "tokens_pct", "cost_pct", "share_pct", "live"} <= set(w)
                assert w["live"] is expected_live

            # 5h: carbon=2, flash_3_8=1, claude_sonnet_5_5=1 (beta), argon=0 (12d old excluded from 5h/7d)
            assert models["carbon"]["last_5h"]["steps"] == 2
            assert models["flash_3_8"]["last_5h"]["steps"] == 1
            assert models["claude_sonnet_5_5"]["last_5h"]["steps"] == 1
            if "argon" in models:
                assert models["argon"]["last_5h"]["steps"] == 0
                assert models["argon"]["last_7d"]["steps"] == 0

            # 7d: carbon=2, flash_3_8=1, claude_sonnet_5_5=3 (alpha 3d + sub 3d + beta 2h)
            assert models["carbon"]["last_7d"]["steps"] == 2
            assert models["flash_3_8"]["last_7d"]["steps"] == 1
            assert models["claude_sonnet_5_5"]["last_7d"]["steps"] == 3
            assert round(sum(m["last_5h"]["steps_pct"] for m in models.values()), 1) == 100.0
            assert round(sum(m["last_7d"]["steps_pct"] for m in models.values()), 1) == 100.0

            # Top Projects pool split (available when period has active projects, e.g. current_month/last_90d/today/ytd)
            projs = {p["project_id"]: p for p in b["project_hierarchy"]["top_projects"]}
            if "ws:alpha" in projs:
                pa = projs["ws:alpha"]
                assert pa["last_5h"]["steps"] == 3 and pa["last_7d"]["steps"] == 5
                assert pa["recent_pool_split"]["5h"]["google_pct"] == 100.0
                assert pa["recent_pool_split"]["5h"]["partner_pct"] == 0.0
                assert pa["recent_pool_split"]["7d"]["google_pct"] == 60.0
                assert pa["recent_pool_split"]["7d"]["partner_pct"] == 40.0
                assert [m["model_key"] for m in pa["recent_pool_split"]["7d"]["top_models"][:2]] == ["claude_sonnet_5_5", "carbon"]

            # Subagent recent_models
            subs = {s["role"]: s for s in b["subagent_list"]}
            if "flash-surgeon" in subs:
                fs = subs["flash-surgeon"]
                assert fs["last_5h"]["steps"] == 1 and fs["last_7d"]["steps"] == 2
                assert [m["model_key"] for m in fs["recent_models"]["5h"]] == ["flash_3_8"]
                assert {m["model_key"] for m in fs["recent_models"]["7d"]} == {"flash_3_8", "claude_sonnet_5_5"}


def test_v440_single_project_model_breakdown_and_offset_live_flag(tmp_path: Path, monkeypatch) -> None:
    """Single-project payload includes model_breakdown; live=False only on historical past month (offset < 0)."""
    env = _build_synthetic_env(tmp_path, monkeypatch)

    proj_b = stats.build_nexus_stats_bundle(
        data_dir=env["data_dir"], brain_dir=env["brain_dir"], db_file=env["db_file"],
        config_dir=env["cfg_dir"], bg_dir=env["bg_dir"], period="last_90d",
        project_id="ws:beta", include_ascii=False,
    )
    assert proj_b["live"] is True
    assert "model_breakdown" in proj_b and "model_breakdown" in proj_b["project_scope"]
    mb = proj_b["model_breakdown"]
    assert mb == proj_b["project_scope"]["model_breakdown"]
    assert [r["model_key"] for r in mb] == ["claude_sonnet_5_5"]
    assert mb[0]["steps"] == 1 and mb[0]["last_5h"]["steps"] == 1 and mb[0]["last_7d"]["steps"] == 1

    # Historical past month via explicit offset=-2 -> live=False
    past_m = stats.build_nexus_stats_bundle(
        data_dir=env["data_dir"], brain_dir=env["brain_dir"], db_file=env["db_file"],
        config_dir=env["cfg_dir"], bg_dir=env["bg_dir"],
        timeframe="month", horizon_mode="to_date", offset=-2, include_ascii=False,
    )
    assert past_m["live"] is False and past_m["period"]["live"] is False
    assert all(r["last_5h"]["live"] is False and r["last_7d"]["live"] is False for r in past_m["model_usage_vs_target"])

    # Non-month timeframe with offset=-1 stays live=True ("only when viewing a historical past month")
    past_q = stats.build_nexus_stats_bundle(
        data_dir=env["data_dir"], brain_dir=env["brain_dir"], db_file=env["db_file"],
        config_dir=env["cfg_dir"], bg_dir=env["bg_dir"],
        timeframe="quarter", horizon_mode="to_date", offset=-1, include_ascii=False,
    )
    assert past_q["live"] is True and past_q["period"]["live"] is True


def test_v440_day_granularity_fallback_and_module_budgets(tmp_path: Path) -> None:
    """Day-only cache falls back cleanly to today / last 7 calendar days; modules meet <=400L/<=500L/<=100L budgets."""
    now_loc = datetime.now(DISPLAY_TZ).replace(minute=15, second=0, microsecond=0)
    today_iso = now_loc.date().strftime("%Y-%m-%d")
    three_days_ago = (now_loc.date() - timedelta(days=3)).strftime("%Y-%m-%d")
    ten_days_ago = (now_loc.date() - timedelta(days=10)).strftime("%Y-%m-%d")

    day_only_cache = {
        "c-main": {
            "day_steps": {today_iso: 4, three_days_ago: 6, ten_days_ago: 10},
            "day_tokens": {today_iso: 4000, three_days_ago: 6000, ten_days_ago: 10000},
            "day_models": {today_iso: {"carbon": 4}, three_days_ago: {"claude_opus_5_5": 6}, ten_days_ago: {"argon": 10}},
            "day_model_tokens": {today_iso: {"carbon": 4000}, three_days_ago: {"claude_opus_5_5": 6000}, ten_days_ago: {"argon": 10000}},
        },
        "c-sub": {
            "day_steps": {today_iso: 2, three_days_ago: 3},
            "day_tokens": {today_iso: 2000, three_days_ago: 3000},
            "day_models": {today_iso: {"flash_3_8": 2}, three_days_ago: {"claude_sonnet_5_5": 3}},
            "day_model_tokens": {today_iso: {"flash_3_8": 2000}, three_days_ago: {"claude_sonnet_5_5": 3000}},
        },
    }
    db_convs = {
        "c-main": {"project_id": "ws:day", "workspace": "/home/dev/day", "is_subagent": False},
        "c-sub": {"project_id": "ws:day", "workspace": "/home/dev/day", "is_subagent": True, "parent_id": "c-main", "agent_name": "flash-surgeon"},
    }
    bundle: dict[str, Any] = {
        "period": {"offset": 0},
        "model_usage_vs_target": [{"model_key": k} for k in ("carbon", "flash_3_8", "claude_opus_5_5", "claude_sonnet_5_5", "argon")],
        "subagent_list": [{"role": "flash-surgeon"}],
        "project_hierarchy": {"top_projects": [{"project_id": "ws:day"}], "idle_projects": []},
    }
    stats_recent.enrich_bundle_with_recent_windows(
        bundle, conv_cache=day_only_cache, db_convs=db_convs, ledger=None,
        full_live_cids=set(day_only_cache), tree_bundle={"projects": []}, projects_map={},
        now_loc=now_loc, tf="month", offset=0, target_pid="",
        parent_model_map={}, main_mk="carbon", main_switch_date="", agent_target_map={}, bg_dir=tmp_path,
    )
    by_m = {r["model_key"]: r for r in bundle["model_usage_vs_target"]}
    assert by_m["carbon"]["last_5h"]["steps"] == 4 and by_m["carbon"]["last_7d"]["steps"] == 4
    assert by_m["claude_opus_5_5"]["last_5h"]["steps"] == 0 and by_m["claude_opus_5_5"]["last_7d"]["steps"] == 6
    assert by_m["argon"]["last_7d"]["steps"] == 0

    proj = bundle["project_hierarchy"]["top_projects"][0]
    assert proj["last_5h"]["steps"] == 6 and proj["last_7d"]["steps"] == 15
    assert proj["recent_pool_split"]["5h"]["google_pct"] == 100.0
    assert proj["recent_pool_split"]["7d"]["google_pct"] == 40.0
    assert proj["recent_pool_split"]["7d"]["partner_pct"] == 60.0

    sub = bundle["subagent_list"][0]
    assert sub["last_5h"]["steps"] == 2 and sub["last_7d"]["steps"] == 5
    assert [m["model_key"] for m in sub["recent_models"]["5h"]] == ["flash_3_8"]
    assert {m["model_key"] for m in sub["recent_models"]["7d"]} == {"flash_3_8", "claude_sonnet_5_5"}

    for rel, max_lines in (("src/agy_nexus/stats_recent.py", 400), ("src/agy_nexus/stats.py", 500)):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= max_lines, f"{rel} exceeded {max_lines}L"
        tree = ast.parse(txt, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_len = (node.end_lineno or node.lineno) - node.lineno + 1
                assert fn_len <= 100, f"{rel}:{node.name} exceeded 100L ({fn_len}L)"
