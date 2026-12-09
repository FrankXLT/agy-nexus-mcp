"""tests/test_v440_stats_payload.py — /web/api/stats gemini_api_budget, run_advisor, pool_split_recent & MCP wire drops."""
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

from agy_nexus import config as cfg  # noqa: E402
from agy_nexus import gemini_budget, run_advisor, session_leases, stats, stats_budget_views, tools_ops  # noqa: E402
from agy_nexus.telemetry_scanner import DISPLAY_TZ  # noqa: E402


def _write_transcript(brain_dir: Path, cid: str, entries: list[tuple[datetime, str, int, int]]) -> None:
    log_dir = brain_dir / cid / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({
            "step_index": idx,
            "type": "PLANNER_RESPONSE",
            "created_at": dt.isoformat(),
            "model": model_id,
            "input_tokens": in_tok,
            "cache_read_tokens": 0,
            "output_tokens": out_tok,
        })
        for idx, (dt, model_id, in_tok, out_tok) in enumerate(entries, start=1)
    ]
    (log_dir / "transcript.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_env(tmp_path: Path, monkeypatch, *, empty_usage: bool = False) -> dict[str, Any]:
    data_dir, brain_dir, cfg_dir, bg_dir = tmp_path / "data", tmp_path / "brain", tmp_path / "cfg", tmp_path / "bg"
    for d in (data_dir / "conversations", brain_dir, cfg_dir, bg_dir):
        d.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "missing.vscdb"
    (cfg_dir / "mcp_config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    now_loc = datetime.now(DISPLAY_TZ).replace(minute=15, second=0, microsecond=0)
    t_1h = now_loc - timedelta(hours=1)
    t_2d = now_loc - timedelta(days=2)

    cid_main = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    if not empty_usage:
        _write_transcript(brain_dir, cid_main, [
            (t_1h, "MODEL_PLACEHOLDER_M427", 20_000, 4_000),  # Google (carbon)
            (t_1h, "MODEL_PLACEHOLDER_M405", 10_000, 2_000),  # Partner (sonnet)
            (t_2d, "MODEL_PLACEHOLDER_M405", 30_000, 6_000),  # Partner (sonnet)
        ])

    fake_tree = {
        "projects": [{
            "project_id": "ws:demo", "project_name": "Demo App", "workspaces": ["/home/dev/demo"],
            "sessions": [] if empty_usage else [{
                "conversation_id": cid_main, "project_id": "ws:demo", "project_name": "Demo App",
                "workspace_path": "/home/dev/demo", "title": "Demo Main", "step_count": 3,
                "status": "RUNNING", "last_updated_ts": t_1h.timestamp(),
            }],
        }],
        "routing_telemetry": {}, "backup_321": {},
    }
    monkeypatch.setattr("agy_nexus.session_tree.build_project_session_tree", lambda **_: fake_tree)
    monkeypatch.setattr(
        stats,
        "load_db_conversations",
        lambda *_: ({} if empty_usage else {
            cid_main: {"project_id": "ws:demo", "workspace": "/home/dev/demo", "title": "Demo Main", "step_count": 3, "is_subagent": False},
        }),
    )
    return {"data_dir": data_dir, "brain_dir": brain_dir, "db_file": db_file, "cfg_dir": cfg_dir, "bg_dir": bg_dir}


def test_v440_stats_payload_shapes_unconfigured_and_staged_advisor(tmp_path: Path, monkeypatch) -> None:
    env = _build_env(tmp_path, monkeypatch)
    # Seed a STAGED handoff ticket so run_advisor picks up its handoff_id cheaply
    q_dir = env["bg_dir"] / "staged_handoffs"
    q_dir.mkdir(parents=True, exist_ok=True)
    hf = env["bg_dir"] / "handoff_demo.md"
    hf.write_text("# Demo Handoff\n", encoding="utf-8")
    (q_dir / "index.json").write_text(json.dumps({
        "version": 1,
        "counters": {"demo-app": 1},
        "tickets": [{
            "handoff_id": "demo-app-01",
            "repo_slug": "demo-app",
            "sequence": 1,
            "status": "STAGED",
            "execution_mode": "fast",
            "handoff_mode": "bug_or_visual_fix",
            "handoff_file": str(hf),
            "workspace": "/home/dev/demo",
            "title": "Demo Handoff",
        }],
    }), encoding="utf-8")

    # Verify build_handoff_launch_advice receives non-None quota_info (no second live quota fetch)
    seen_quota: list[Any] = []
    orig_advisor = run_advisor.build_handoff_launch_advice

    def _spy_advisor(*args, **kwargs):
        seen_quota.append(kwargs.get("quota_info"))
        return orig_advisor(*args, **kwargs)

    monkeypatch.setattr(run_advisor, "build_handoff_launch_advice", _spy_advisor)
    monkeypatch.setattr(run_advisor, "_safe_live_quota", lambda *a, **k: (_ for _ in ()).throw(AssertionError("duplicate quota fetch")))

    b = stats.build_nexus_stats_bundle(
        data_dir=env["data_dir"], brain_dir=env["brain_dir"], db_file=env["db_file"],
        config_dir=env["cfg_dir"], bg_dir=env["bg_dir"], period="current_month", include_ascii=False,
    )

    # 1. gemini_api_budget (unconfigured)
    budget = b["gemini_api_budget"]
    assert budget["state"] == "Not Configured"
    assert budget["configured"] is False
    assert set(budget["windows"]) == {"5h", "7d"}
    for win in budget["windows"].values():
        assert {"limit_usd", "spent_usd", "headroom_usd", "headroom_ok"} <= set(win)

    # 2. run_advisor
    advisor = b["run_advisor"]
    assert {"recommended_setup", "launch_card", "scope_mode", "launch_candidates"} <= set(advisor)
    assert advisor["scope_mode"] == "home"
    assert advisor["recommended_setup"]["handoff_id"] == ""
    assert "demo-app-01" in [c["handoff_id"] for c in advisor["launch_candidates"]]
    assert len(seen_quota) == 1 and isinstance(seen_quota[0], dict) and seen_quota[0] is b["quota_and_pools"]
    scoped_adv = stats_budget_views.safe_run_advisor(
        b["quota_and_pools"], project_id="ws:demo", project_name="Demo App",
        bg_dir=env["bg_dir"], data_dir=env["data_dir"],
    )
    assert scoped_adv["scope_mode"] == "project"
    assert scoped_adv["recommended_setup"]["handoff_id"] == "demo-app-01"
    assert "demo-app-01" in scoped_adv["launch_card"]

    # 3. pool_split_recent
    psr = b["pool_split_recent"]
    assert set(psr) == {"5h", "7d", "live"}
    assert psr["live"] is True
    for wk in ("5h", "7d"):
        assert set(psr[wk]) == {"steps", "tokens", "cost"}
        for metric in ("steps", "tokens", "cost"):
            pair = psr[wk][metric]
            assert set(pair) == {"google_pct", "partner_pct"}
            assert round(pair["google_pct"] + pair["partner_pct"], 1) == 100.0
    # 5h has 1 carbon + 1 sonnet -> 50/50 steps
    assert psr["5h"]["steps"] == {"google_pct": 50.0, "partner_pct": 50.0}
    # 7d has 1 carbon + 2 sonnet -> 33.3 / 66.7 steps
    assert psr["7d"]["steps"] == {"google_pct": 33.3, "partner_pct": 66.7}


def test_v440_pool_split_recent_historical_month_and_empty_zeroes(tmp_path: Path, monkeypatch) -> None:
    env = _build_env(tmp_path, monkeypatch)
    for period_arg, expected_live in (("current_month", True), ("last_90d", True), ("ytd", True), ("last_month", False)):
        b = stats.build_nexus_stats_bundle(
            data_dir=env["data_dir"], brain_dir=env["brain_dir"], db_file=env["db_file"],
            config_dir=env["cfg_dir"], bg_dir=env["bg_dir"], period=period_arg, include_ascii=False,
        )
        psr = b["pool_split_recent"]
        assert psr["live"] is expected_live
        assert psr["5h"]["steps"] == {"google_pct": 50.0, "partner_pct": 50.0}
        assert psr["7d"]["steps"] == {"google_pct": 33.3, "partner_pct": 66.7}

    empty_env = _build_env(tmp_path / "empty", monkeypatch, empty_usage=True)
    eb = stats.build_nexus_stats_bundle(
        data_dir=empty_env["data_dir"], brain_dir=empty_env["brain_dir"], db_file=empty_env["db_file"],
        config_dir=empty_env["cfg_dir"], bg_dir=empty_env["bg_dir"], period="current_month", include_ascii=False,
    )
    for wk in ("5h", "7d"):
        for metric in ("steps", "tokens", "cost"):
            assert eb["pool_split_recent"][wk][metric] == {"google_pct": 0.0, "partner_pct": 0.0}


def test_v440_budget_and_advisor_never_raise(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(gemini_budget, "get_budget_status", lambda: (_ for _ in ()).throw(RuntimeError("budget boom")))
    monkeypatch.setattr(run_advisor, "build_handoff_launch_advice", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("advisor boom")))

    assert stats_budget_views.safe_gemini_api_budget() == {"state": "Not Configured", "configured": False, "windows": {}}
    adv = stats_budget_views.safe_run_advisor({"pools": {}}, bg_dir=tmp_path)
    assert {"recommended_setup", "launch_card", "scope_mode", "launch_candidates"} <= set(adv) and isinstance(adv["launch_card"], str)


def test_v440_mcp_stats_drops_web_views_and_keeps_session_tree_fields(tmp_path: Path, monkeypatch) -> None:
    env = _build_env(tmp_path, monkeypatch)
    monkeypatch.setattr(tools_ops, "AGY_DATA_DIR", env["data_dir"])
    monkeypatch.setattr(tools_ops, "AGY_BRAIN_DIR", env["brain_dir"])
    monkeypatch.setattr(tools_ops, "AGY_DB_FILE", env["db_file"])
    monkeypatch.setattr(tools_ops, "AGY_CONFIG_DIR", env["cfg_dir"])
    monkeypatch.setattr(tools_ops, "AGY_BG_DIR", env["bg_dir"])
    monkeypatch.setattr(tools_ops, "build_project_session_tree", lambda **_: {"ok": True, "ascii_tree": "Demo App", "projects": []})
    tok = session_leases.issue_session_lease(
        env["bg_dir"],
        project_id="ws:demo",
        project_name="Demo App",
        session_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        scope="read_only",
    )["token"]

    wire_stats = json.loads(tools_ops.manage_background_run(action="stats", period="current_month", lease_token=tok))
    assert wire_stats["ok"] is True
    for dropped in ("gemini_api_budget", "run_advisor", "pool_split_recent"):
        assert dropped not in wire_stats

    tree_stats = json.loads(tools_ops.get_session_tree(include_stats=True, period="current_month", lease_token=tok))
    assert tree_stats["ok"] is True
    assert "ascii_mobile_report" in tree_stats
    assert "quota_and_pools" in tree_stats
    assert "usage_calibrator" in tree_stats


def test_v440_stats_budget_views_and_stats_budgets() -> None:
    for rel, max_lines in (
        ("src/agy_nexus/stats_budget_views.py", 500),
        ("src/agy_nexus/stats.py", 500),
        ("src/agy_nexus/stats_recent.py", 400),
    ):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= max_lines, f"{rel} exceeded {max_lines}L"
        tree = ast.parse(txt, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and hasattr(node, "end_lineno"):
                span = int(node.end_lineno) - int(node.lineno) + 1
                assert span <= 100, f"{rel}:{node.name} exceeded 100L ({span}L)"
