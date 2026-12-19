"""tests/test_v500_schema_warning_and_advisor.py — Global/Workspace MCP Split, ~Token Removal & 4-Line Launch Card."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, run_advisor, telemetry_scanner, wire_schemas, workspace_mcp  # noqa: E402


def _seed_mcp_dir(data_dir: Path, server_specs: dict[str, tuple[int, int]], *, enabled_only: list[str] | None = None) -> None:
    mcp_dir = data_dir / "mcp"
    for srv, (tool_cnt, total_bytes) in server_specs.items():
        sd = mcp_dir / srv
        sd.mkdir(parents=True, exist_ok=True)
        if tool_cnt > 0:
            per = total_bytes // tool_cnt
            rem = total_bytes - per * tool_cnt
            for idx in range(tool_cnt):
                sz = per + (rem if idx == 0 else 0)
                (sd / f"tool_{idx}.json").write_text("x" * sz, encoding="utf-8")
        elif total_bytes > 0:
            (sd / "instructions.md").write_text("x" * total_bytes, encoding="utf-8")
    if enabled_only is not None:
        mcp_cfg = {srv: ({} if srv in enabled_only else {"disabled": True}) for srv in server_specs if not srv.startswith("project-mcps_")}
        (data_dir / "mcp_config.json").write_text(json.dumps({"mcpServers": mcp_cfg}), encoding="utf-8")


def test_schema_warning_tokens_and_eval_removed(tmp_path: Path) -> None:
    assert not hasattr(wire_schemas, "MCP_SCHEMA_WARNING_TOKENS")
    assert not hasattr(wire_schemas, "evaluate_mcp_schema_warning")
    assert not hasattr(wire_schemas, "_HEAVY_INFRA_SERVERS")
    assert not hasattr(run_advisor, "evaluate_mcp_schema_warning")

    data_dir = tmp_path / "data"
    _seed_mcp_dir(data_dir, {"portainer": (4, 40_960), "serena": (2, 10_240)}, enabled_only=["portainer", "serena"])
    hs = wire_schemas.build_protocol_handshakes([], [], data_dir, include_live_local=False)
    assert "mcp_schema_warning" not in hs
    assert "total_schema_tokens" not in hs
    assert hs["total_schema_kb"] == 50.0
    assert hs["total_tools"] == 6
    for row in hs["mcp_servers"]:
        assert "est_tokens" not in row
        assert "schema_tokens" not in row


def test_global_vs_workspace_mcp_discovery_and_filtering(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "data"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    bg_dir.mkdir(parents=True)
    ws_a = tmp_path / "ws_alpha"
    ws_b = tmp_path / "ws_beta"
    ws_a.mkdir()
    (ws_b / ".agents").mkdir(parents=True)

    _seed_mcp_dir(
        data_dir,
        {
            "portainer": (4, 20_480),
            "serena": (2, 10_240),
            "n8n": (3, 30_720),
            "project-mcps_ws_cached": (1, 5_120),
        },
        enabled_only=["portainer", "serena"],
    )
    (bg_dir / "projects.json").write_text(
        json.dumps([
            {"project_id": "proj-alpha", "workspace_path": str(ws_a)},
            {"project_id": "proj-beta", "workspace_path": str(ws_b)},
        ]),
        encoding="utf-8",
    )
    (ws_a / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"ws_local": {"command": "uvx"}, "ws_off": {"disabled": True}, "serena": {"command": "serena"}}}),
        encoding="utf-8",
    )
    (ws_b / ".agents" / "mcp_config.json").write_text(
        json.dumps({"mcpServers": {"ws_beta_tool": {"command": "node"}}}),
        encoding="utf-8",
    )

    schemas = wire_schemas.collect_mcp_server_schemas(data_dir=data_dir, include_live_local=False, bg_dir=bg_dir)
    assert schemas["source_filter"] == "enabled_only"
    assert schemas["disabled_excluded"] >= 1
    assert schemas["global_mcp_summary"] == {
        "server_count": 2,
        "tool_count": 6,
        "schema_bytes": 30_720,
        "schema_kb": 30.0,
    }
    ws_sum = schemas["workspace_mcp_summary"]
    assert ws_sum["server_count"] == 3
    assert ws_sum["tool_count"] == 1
    assert ws_sum["schema_kb"] >= 5.0

    by_srv = {r["server"]: r for r in schemas["mcp_servers"]}
    assert "n8n" not in by_srv and "ws_off" not in by_srv
    assert by_srv["portainer"]["scope"] == "global" and by_srv["portainer"]["schema_kb"] == 20.0
    # Shared server configured globally remains global (never double-counted in workspace)
    assert by_srv["serena"]["scope"] == "global" and by_srv["serena"]["tool_count"] == 2
    assert by_srv["ws_cached"]["scope"] == "workspace" and by_srv["ws_cached"]["schema_kb"] == 5.0
    assert by_srv["ws_local"]["scope"] == "workspace" and by_srv["ws_local"]["project_ids"] == ["proj-alpha"]
    assert by_srv["ws_beta_tool"]["scope"] == "workspace" and by_srv["ws_beta_tool"]["project_ids"] == ["proj-beta"]

    monkeypatch.setattr(cfg, "AGY_DATA_DIR", data_dir)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(telemetry_scanner, "WIRE_TELEMETRY_RING", [])
    summary = telemetry_scanner.get_wire_telemetry_summary(bg_dir, data_dir=data_dir)
    hs = summary["protocol_handshakes"]
    assert "mcp_schema_warning" not in hs
    assert hs["workspace_mcp_summary"] == schemas["workspace_mcp_summary"]
    assert hs["global_mcp_summary"]["server_count"] >= schemas["global_mcp_summary"]["server_count"]
    assert hs["global_mcp_summary"]["schema_kb"] >= schemas["global_mcp_summary"]["schema_kb"]


def test_argon_surgeon_routing_to_hydrogen_and_neon() -> None:
    assert run_advisor.route_surgeon_role("argon-surgeon", task_kind="code") == "gemini-surgeon"
    assert run_advisor.route_surgeon_role("argon-surgeon", title="Refactor API route") == "gemini-surgeon"
    assert run_advisor.route_surgeon_role("argon-surgeon", task_kind="ui") == "gemini-specialist"
    assert run_advisor.route_surgeon_role("argon-surgeon", title="Fix ECharts SVG grid") == "gemini-specialist"
    assert run_advisor.route_surgeon_role("argon-surgeon", files=["web/v9/chart.svg"]) == "gemini-specialist"
    assert run_advisor.route_surgeon_role("flash-auditor", task_kind="ui") == "test-auditor"

    q = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 80.0}}}}
    code_setup = run_advisor.choose_recommended_setup(
        "plan", "proj-01", quota_info=q, surgeon_role="argon-surgeon", task_kind="code",
    )
    ui_setup = run_advisor.choose_recommended_setup(
        "plan", "proj-02", quota_info=q, surgeon_role="argon-surgeon", task_kind="ui",
    )
    assert code_setup["surgeon_role"] == "gemini-surgeon"
    assert ui_setup["surgeon_role"] == "gemini-specialist"

    tk_advice = run_advisor.format_launch_advice_for_ticket(
        {"handoff_id": "repo-99", "role": "argon-surgeon", "title": "Update charts SVG layout"},
        quota_info=q,
    )
    assert tk_advice["recommended_setup"]["surgeon_role"] == "gemini-specialist"


def test_run_advisor_4line_data_only_launch_card_and_checkin_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    q = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 75.0}}, "claude": {"bucket_weekly": {"remaining_pct": 85.0}}}}
    high_srv = [
        {"server": "portainer", "schema_bytes": 147_768, "tool_count": 40},
        {"server": "firewalla", "schema_bytes": 53_676, "tool_count": 20},
    ]

    res = run_advisor.build_recommended_setup("plan", "clean-01", quota_info=q, task_kind="ui", schema_servers=high_srv)
    assert "mcp_schema_warning" not in res["recommended_setup"]
    lines = res["launch_card"].splitlines()
    assert len(lines) == 4
    assert lines[0].startswith("**Session & Branch:**")
    assert lines[1].startswith("**Model & Mode:**") and "gemini-specialist" in lines[1]
    assert lines[2].startswith("**Quota Pools:**") and "Google 75% wk" in lines[2] and "Partner 85% wk" in lines[2]
    assert lines[3] == "**Prompt:** `Run handoff clean-01`"
    assert "MCP Schema Warning" not in res["launch_card"]
    assert not re.search(r"\([^)]*`[^)]*\)", res["launch_card"])

    direct_card = run_advisor.build_launch_card(
        {"task_size": "big_build", "handoff_id": "dir-01", "model": "Gemini 4 Carbon", "pool": "Gemini IDE Pool"},
        schema_servers=high_srv,
    )
    assert len(direct_card.splitlines()) == 4
    assert "MCP Schema Warning" not in direct_card

    data_dir, bg_dir = tmp_path / "data", tmp_path / "bg"
    bg_dir.mkdir(parents=True)
    _seed_mcp_dir(data_dir, {"portainer": (10, 160_000)}, enabled_only=["portainer"])
    monkeypatch.setattr(cfg, "AGY_DATA_DIR", data_dir)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(run_advisor, "_safe_live_quota", lambda *_a, **_k: q)
    monkeypatch.setattr(run_advisor, "_safe_api_budget_ok", lambda: False)
    monkeypatch.setattr(run_advisor, "_safe_launcher_api_capable", lambda: False)

    checkin_payload = run_advisor.attach_checkin_advice({"check_in_advice": {}})
    assert "mcp_schema_warning" not in checkin_payload
    assert "mcp_schema_warning" not in checkin_payload["recommended_setup"]
    assert "mcp_schema_warning" not in checkin_payload["check_in_advice"]
    assert len(checkin_payload["launch_card"].splitlines()) == 4
    assert "MCP Schema Warning" not in checkin_payload["launch_card"]


def test_owned_modules_line_and_function_budgets() -> None:
    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    for rel in ("src/agy_nexus/wire_schemas.py", "src/agy_nexus/workspace_mcp.py", "src/agy_nexus/run_advisor.py"):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 500, f"{rel} exceeded 500 lines"
        if rel.endswith(("wire_schemas.py", "workspace_mcp.py")):
            assert not pictograph_re.search(txt)
        for node in ast.walk(ast.parse(txt)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                assert ((node.end_lineno or node.lineno) - node.lineno + 1) <= 100

