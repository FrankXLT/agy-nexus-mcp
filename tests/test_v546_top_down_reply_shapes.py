"""tests/test_v546_top_down_reply_shapes.py — Release 5.4.6 Top-Down Reply Shapes & Conditional Launch Card Regression Suite."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import agy_nexus
from agy_nexus import (
    config as cfg,
    handoff as handoff_mod,
    lease_requests,
    polyglot_index,
    reply_guidance,
    retirement,
    routing,
    server,
    session_leases,
    session_status,
    sessions,
    target_resolver,
    telemetry_scanner,
    tools_session,
    web_routes,
)

_SECRET = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
_PID_A = "20000000-0000-4000-8000-000000000001"
_CONV_RUN = "21111111-1111-4111-8111-111111111111"
_CONV_IDLE = "22222222-2222-4222-8222-222222222222"
_CONV_RETIRED = "23333333-3333-4333-8333-333333333333"
_CONV_PENDING = "24444444-4444-4444-8444-444444444444"
_CONV_KILLED = "25555555-5555-4555-8555-555555555555"
_CONV_NEW = "26666666-6666-4666-8666-666666666666"
_CONV_RUN_PENDING = "27777777-7777-4777-8777-777777777777"
_CONV_RETIRED_PENDING = "28888888-8888-4888-8888-888888888888"

_CANONICAL_MODES = (
    "brainstorming",
    "handoff_launch",
    "status_checkin",
    "completed_closeout",
    "blocked_decision",
)
_BOILERPLATE_TERMS = ("Roadmap", "Key Details and Notes", "1-line Receipt")
_SAMPLE_WF_MD = (
    "# Sample Workflows\n\n## Common Terms\n"
    "- **Top-Down Shape**: Compact 5-shape mobile reply contract.\n\n"
    "## WF-01 — Check-In\n1. Inspect session status and links.\n"
)
_SAMPLE_HANDOFF_MD = (
    "## User Goal\nUpdate Alpha Core reply shapes for mobile.\n\n"
    "## End-to-End User Workflows\n- WF-01: User taps check-in and sees top-down status."
)


def _init_git_repo(ws_path: Path, slug: str) -> None:
    ws_path.mkdir(parents=True, exist_ok=True)
    for args in (("init",), ("config", "user.name", "Test Bot"), ("config", "user.email", "bot@example.com")):
        subprocess.run(["git", "-C", str(ws_path), *args], capture_output=True, check=True)
    (ws_path / "README.md").write_text(f"# {slug}\n", encoding="utf-8")
    (ws_path / "docs").mkdir(parents=True, exist_ok=True)
    (ws_path / "docs" / "WORKFLOWS.md").write_text(_SAMPLE_WF_MD, encoding="utf-8")
    subprocess.run(["git", "-C", str(ws_path), "add", "."], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(ws_path), "commit", "-m", "init"], capture_output=True, check=True)


def _seed_session(
    data_dir: Path,
    conv_id: str,
    pid: str,
    title: str,
    ws_path: Path,
    *,
    db_status: str = "IDLE",
    not_fully_idle: int = 0,
    killed: int = 0,
    pending_tool: bool = False,
    retired: bool = False,
    create_table: bool = False,
) -> None:
    con = sqlite3.connect(str(data_dir / "conversation_summaries.db"))
    if create_table:
        con.execute(
            "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, preview TEXT, "
            "project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, "
            "killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT)"
        )
    con.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, '', ?, ?, 12, '2026-12-22T10:00:00Z', ?, ?, ?, '')",
        (conv_id, title, pid, db_status, not_fully_idle, killed, json.dumps([f"file://{ws_path}"])),
    )
    con.commit()
    con.close()
    sdir = data_dir / "brain" / conv_id
    (sdir / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
    (sdir / "task.md").write_text(f"# {title}\n- [x] Done\n", encoding="utf-8")
    t_obj: dict[str, Any] = (
        {
            "step_index": 12,
            "status": "WAITING",
            "created_at": "2026-12-22T10:00:00Z",
            "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "pytest -q"}}],
        }
        if pending_tool
        else {
            "step_index": 12,
            "type": "PLANNER_RESPONSE",
            "created_at": "2026-12-22T10:00:00Z",
            "content": f"{title} summary",
        }
    )
    (sdir / ".system_generated" / "logs" / "transcript.jsonl").write_text(json.dumps(t_obj) + "\n", encoding="utf-8")
    if retired:
        (sdir / "RETIRED.json").write_text(
            json.dumps({"ok": True, "conversation_id": conv_id, "retired_at": "2026-12-22T10:05:00Z"}),
            encoding="utf-8",
        )


@pytest.fixture()
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Isolated tmp_path sandbox with zero live ~/.gemini or ~/.cache filesystem access."""
    home_dir, data_dir, bg_dir, ws_dir, cfg_dir = (
        tmp_path / "home",
        tmp_path / "data",
        tmp_path / "bg",
        tmp_path / "ws",
        tmp_path / "cfg",
    )
    brain_dir, proj_dir = data_dir / "brain", ws_dir / "projects"
    db_file = data_dir / "conversation_summaries.db"
    for d in (
        home_dir,
        brain_dir,
        bg_dir,
        proj_dir,
        ws_dir / "workbooks",
        ws_dir / "configuration",
        cfg_dir / "projects",
        data_dir / "worktrees",
    ):
        d.mkdir(parents=True, exist_ok=True)

    ws_a = proj_dir / "alpha-core"
    _init_git_repo(ws_a, "alpha-core")
    (cfg_dir / "projects" / f"{_PID_A}.json").write_text(
        json.dumps({"id": _PID_A, "name": "Alpha Core", "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_a}"}}]}}),
        encoding="utf-8",
    )
    _seed_session(data_dir, _CONV_RUN, _PID_A, "Alpha Running", ws_a, db_status="CASCADE_RUN_STATUS_RUNNING", not_fully_idle=1, create_table=True)
    _seed_session(data_dir, _CONV_IDLE, _PID_A, "Alpha Idle", ws_a)
    _seed_session(data_dir, _CONV_RETIRED, _PID_A, "Alpha Retired", ws_a, killed=1, retired=True)
    _seed_session(data_dir, _CONV_PENDING, _PID_A, "Alpha Pending", ws_a, pending_tool=True)
    _seed_session(data_dir, _CONV_KILLED, _PID_A, "Alpha Killed", ws_a, killed=1)
    _seed_session(data_dir, _CONV_RUN_PENDING, _PID_A, "Alpha Run Pending", ws_a, db_status="CASCADE_RUN_STATUS_RUNNING", not_fully_idle=1, pending_tool=True)
    _seed_session(data_dir, _CONV_RETIRED_PENDING, _PID_A, "Alpha Retired Stale", ws_a, killed=1, pending_tool=True, retired=True)

    fresh_state: dict[str, Any] = {
        "unlocked_at": 0.0,
        "selected_session": "",
        "selected_workspace": "",
        "selected_workspace_uris": [],
        "selected_project": "",
        "selected_project_name": "",
        "active_contexts": {},
        "pinned_calls": 0,
        "auto_resolved_calls": 0,
        "session_index_map": {},
        "session_workspace_map": {},
        "session_workspace_uris_map": {},
        "session_project_map": {},
        "session_title_map": {},
    }
    attrs = {
        "AGY_DATA_DIR": data_dir,
        "AGY_BRAIN_DIR": brain_dir,
        "AGY_BG_DIR": bg_dir,
        "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir,
        "AGY_PROJECTS_DIR": proj_dir,
        "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": ws_dir / "configuration",
        "AGY_GITLAB_DIR": proj_dir,
        "AGY_CONFIG_DIR": cfg_dir,
        "AGY_PRESENCE_DIR": data_dir / "presence",
        "STATE_FILE": bg_dir / "session_state.json",
        "SESSION_STATE": fresh_state,
    }
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("agy_nexus.") and mod is not None:
            for k, v in attrs.items():
                if hasattr(mod, k):
                    monkeypatch.setattr(mod, k, v)
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("QUOTA_STATE_FILE", str(tmp_path / "quota_state.json"))
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(tmp_path / "missing_secrets.env"))
    monkeypatch.delenv("AGY_PROJECT_GROUPS_FILE", raising=False)
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    web_routes._STATS_CACHE.clear()
    polyglot_index._MEM_INDEX_CACHE.clear()
    lease_requests.clear_waiters(clear_all=True)
    return {"tmp": tmp_path, "bg": bg_dir, "brain": brain_dir, "ws_a": ws_a}


def _mcp(client: TestClient, req_id: int, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    resp = client.post(f"/{_SECRET}/mcp", json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": tool, "arguments": args}})
    assert resp.status_code == 200
    return json.loads(resp.json()["result"]["content"][0]["text"])


def test_five_top_down_reply_shapes_aliases_and_no_boilerplate() -> None:
    """Verify all 5 canonical shapes, troubleshooting, aliases, summary <=255, and zero legacy boilerplate."""
    assert reply_guidance.REPLY_MODE_ORDER == _CANONICAL_MODES
    assert set(reply_guidance.REPLY_MODE_SHAPES) == set(_CANONICAL_MODES) | {"troubleshooting"}

    for mode in (*_CANONICAL_MODES, "troubleshooting"):
        spec = reply_guidance.get_reply_mode_spec(mode)
        summary = str(spec["summary"])
        assert spec["roadmap"] is False
        assert summary.startswith("MODE ")
        assert len(summary) <= 255
        built = reply_guidance.build_mode_guidance(mode)
        assert built.startswith(summary)
        assert built.endswith(reply_guidance.REPLY_PROMPT_GUIDANCE)
        for bad in _BOILERPLATE_TERMS:
            assert bad not in summary

    alias_map = {
        "completed": "completed_closeout",
        "closeout": "completed_closeout",
        "release_closeout": "completed_closeout",
        "clean_audit": "completed_closeout",
        "clean_closeout": "completed_closeout",
        "blocked": "blocked_decision",
        "decision": "blocked_decision",
        "decision_needed": "blocked_decision",
        "needs_decision": "blocked_decision",
        "drift": "blocked_decision",
        "error": "blocked_decision",
        "alert": "blocked_decision",
        "audit": "troubleshooting",
        "handoff": "handoff_launch",
        "status": "status_checkin",
        "brainstorm": "brainstorming",
    }
    for alias, expected_id in alias_map.items():
        assert reply_guidance.get_reply_mode_spec(alias)["id"] == expected_id
        assert reply_guidance.build_mode_guidance(alias) == reply_guidance.build_mode_guidance(expected_id)

    for text in (reply_guidance.REPLY_PROMPT_GUIDANCE, str(cfg.mcp.instructions or "")):
        for bad in _BOILERPLATE_TERMS:
            assert bad not in text


def test_anti_fatigue_guardrails_clock_labels_prose_and_chips() -> None:
    """Verify [3, 18]m clock clamping, idle omission, <=36 char labels, plain prose, tables, and @Agy Nexus Mcp."""
    t_epoch = 1_766_400_000.0
    low = reply_guidance.compute_checkin_target_clock(avg_step_seconds=10, remaining_steps=1, now_epoch=t_epoch, is_running=True, phase="in_flight")
    high = reply_guidance.compute_checkin_target_clock(avg_step_seconds=600, remaining_steps=10, now_epoch=t_epoch, is_running=True, phase="running")
    mid = reply_guidance.compute_checkin_target_clock(avg_step_seconds=120, remaining_steps=5, now_epoch=t_epoch, is_running=True)
    assert low["wait_minutes"] == 3 and high["wait_minutes"] == 18 and mid["wait_minutes"] == 10
    assert re.fullmatch(r"\d{1,2}:\d{2}\s[AP]M", mid["clock_label"]) and mid["target_iso"]

    for idle_kw in ({"is_running": False}, {"is_running": True, "phase": "idle"}, {"is_running": True, "phase": "retired"}):
        assert reply_guidance.compute_checkin_target_clock(avg_step_seconds=120, remaining_steps=5, now_epoch=t_epoch, **idle_kw) == {
            "wait_minutes": None, "clock_label": "", "target_iso": "",
        }

    short_lbl = reply_guidance.format_checkin_followup_label("Check Build", "10:08 PM")
    long_lbl = reply_guidance.format_checkin_followup_label("Check Long Multi-Word Session Status", "10:08 PM")
    assert short_lbl == "Check Build try ~10:08 PM" and len(short_lbl) <= 36
    assert len(long_lbl) <= 36 and "try ~10:08 PM" in long_lbl

    for text in (reply_guidance.PLAIN_PROSE_TRANSLATION_RULE, reply_guidance.ERROR_REPLY_GUIDANCE, reply_guidance.REPLY_PROMPT_GUIDANCE):
        low_t = text.lower()
        assert "plain" in low_t and "backtick" in low_t and "grey pill" in low_t
    assert "stacked" in reply_guidance.REPLY_PROMPT_GUIDANCE.lower() and "3+ col tables" in reply_guidance.REPLY_PROMPT_GUIDANCE.lower()
    assert 'query="@Agy Nexus Mcp ' in reply_guidance.REPLY_PROMPT_GUIDANCE

    acts = retirement.build_suggested_actions("in_flight", target="Alpha Core", conv_id=_CONV_RUN, is_running=True, avg_step_seconds=120, remaining_steps=5, now_epoch=t_epoch)
    assert "@Agy Nexus Mcp " in acts["followup_xml"]
    assert "<FollowUp " in acts["followup_xml"] or "<ElicitationsGroup " in acts["followup_xml"]
    assert re.search(r"try ~\d{1,2}:\d{2}\s[AP]M", acts["followup_xml"])
    for idle_phase in ("ready_to_ship", "retired"):
        idle_acts = retirement.build_suggested_actions(idle_phase, target="Alpha Core", conv_id=_CONV_IDLE, is_running=False, avg_step_seconds=120, remaining_steps=5, now_epoch=t_epoch)
        assert "try ~" not in idle_acts["followup_xml"]


def test_handoff_guidance_and_send_handoff_and_resume_matrix(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify _handoff_guidance and end-to-end hermetic send_handoff_and_resume Launch Card suppression/rendering."""
    g_omit = handoff_mod._handoff_guidance("handoff_launch", "Staged.", include_card=False)
    g_keep = handoff_mod._handoff_guidance("handoff_launch", "Staged.", include_card=True)
    g_blocked = handoff_mod._handoff_guidance("blocked_decision", "API run failed.", include_card=False)
    assert "omit the manual 4-line Launch Card" in g_omit and "render `launch_card` verbatim" not in g_omit
    assert "render `launch_card` verbatim" in g_keep
    assert "MODE Blocked / Decision:" in g_blocked and "omit the manual 4-line Launch Card" in g_blocked
    assert "already launched in background" not in g_blocked

    bg, ws_a = sandbox["bg"], sandbox["ws_a"]
    tok_idle = session_leases.issue_session_lease(bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_IDLE, scope="read_handoff", chat_label="HandoffIdle")["token"]
    tok_run = session_leases.issue_session_lease(bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_RUN, scope="read_handoff", chat_label="HandoffRun")["token"]
    started_now = datetime.now(timezone.utc).isoformat()
    (bg / "job-active01.json").write_text(json.dumps({"job_id": "job-active01", "conversation_id": _CONV_RUN, "started_at": started_now}), encoding="utf-8")

    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        base = {"research_markdown": _SAMPLE_HANDOFF_MD, "caller_project": "Alpha Core", "workspace_path": str(ws_a), "workflow_ids": "WF-01", "workflow_delta": "unchanged"}

        staged = _mcp(client, 1, "send_handoff_and_resume", {**base, "session_identifier": _CONV_IDLE, "resume_headless": False, "lease_token": tok_idle})
        assert staged["resumed"] is False and staged["launch_card_required"] is True
        assert "render `launch_card` verbatim" in staged["assistant_guidance"]

        staged_new = _mcp(client, 2, "send_handoff_and_resume", {**base, "create_new_session": True, "project_name": "Alpha Core", "resume_headless": False, "lease_token": tok_idle})
        assert staged_new["status"] == "STAGED_ONLY" and staged_new["resumed"] is False and staged_new["launch_card_required"] is True
        assert "render `launch_card` verbatim" in staged_new["assistant_guidance"]

        monkeypatch.setattr(handoff_mod, "_post_bridge", lambda _p: {"ok": True, "conversation_id": _CONV_NEW})
        headless_new = _mcp(client, 3, "send_handoff_and_resume", {**base, "create_new_session": True, "project_name": "Alpha Core", "resume_headless": True, "lease_token": tok_idle})
        assert headless_new["resumed"] is True and headless_new["launch_card_required"] is False
        assert "omit the manual 4-line Launch Card" in headless_new["assistant_guidance"]
        assert "render `launch_card` verbatim" not in headless_new["assistant_guidance"]

        monkeypatch.setattr(handoff_mod, "_post_bridge", lambda _p: {"ok": True})
        headless_existing = _mcp(client, 4, "send_handoff_and_resume", {**base, "session_identifier": _CONV_IDLE, "resume_headless": True, "lease_token": tok_idle})
        assert headless_existing["resumed"] is True and headless_existing["launch_card_required"] is False
        assert "omit the manual 4-line Launch Card" in headless_existing["assistant_guidance"]
        assert "render `launch_card` verbatim" not in headless_existing["assistant_guidance"]

        monkeypatch.setattr(handoff_mod, "_post_bridge", lambda _p: {"ok": False, "error": "bridge offline"})
        failed = _mcp(client, 5, "send_handoff_and_resume", {**base, "create_new_session": True, "project_name": "Alpha Core", "resume_headless": True, "lease_token": tok_idle})
        assert failed["resumed"] is False and failed["launch_card_required"] is True
        assert "MODE Blocked / Decision:" in failed["assistant_guidance"] and "render `launch_card` verbatim" in failed["assistant_guidance"]

        monkeypatch.setattr(handoff_mod, "dispatch_background_api_run", lambda _p, bg_dir=None: {"ok": False, "status": "BRIDGE_ERROR", "error": "API run failed."})
        bg_fail = _mcp(client, 6, "send_handoff_and_resume", {**base, "session_identifier": _CONV_IDLE, "resume_headless": True, "execution_target": "background_api_run", "lease_token": tok_idle})
        assert bg_fail["ok"] is False and bg_fail["resumed"] is False and bg_fail["execution_target"] == "background_api_run"
        assert bg_fail["launch_card_required"] is False
        assert "MODE Blocked / Decision:" in bg_fail["assistant_guidance"] and "omit the manual 4-line Launch Card" in bg_fail["assistant_guidance"]
        assert "already launched in background" not in bg_fail["assistant_guidance"]

        mutex = _mcp(client, 7, "send_handoff_and_resume", {**base, "session_identifier": _CONV_RUN, "resume_headless": True, "lease_token": tok_run})
        assert mutex["status"] == "ALREADY_RUNNING" and mutex["launch_card_required"] is False
        assert mutex["started_at"] == started_now
        assert "omit the manual 4-line Launch Card" in mutex["assistant_guidance"]
        assert "render `launch_card` verbatim" not in mutex["assistant_guidance"]


def test_load_session_into_gemini_routes_top_down_guidance(sandbox: dict[str, Any]) -> None:
    """Verify load_session_into_gemini routes assistant_guidance across running, retired/idle, and pending/killed."""
    bg = sandbox["bg"]
    cases = (
        (_CONV_RUN, "MODE Status Check-In:"),
        (_CONV_RETIRED, "MODE Completed Closeout:"),
        (_CONV_IDLE, "MODE Completed Closeout:"),
        (_CONV_PENDING, "MODE Blocked / Decision:"),
        (_CONV_KILLED, "MODE Blocked / Decision:"),
        (_CONV_RUN_PENDING, "MODE Blocked / Decision:"),
        (_CONV_RETIRED_PENDING, "MODE Completed Closeout:"),
    )
    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        for idx, (cid, expected_prefix) in enumerate(cases, start=10):
            tok = session_leases.issue_session_lease(bg, project_id=_PID_A, project_name="Alpha Core", session_id=cid, scope="read_only", chat_label=f"Load{idx}")["token"]
            res = _mcp(client, idx, "load_session_into_gemini", {"session_identifier": cid, "lease_token": tok})
            assert res["ok"] is True
            assert res["assistant_guidance"].startswith(expected_prefix), f"{cid}: got {res['assistant_guidance'][:80]}"


def test_skills_and_v546_release_parity_and_budgets() -> None:
    """Verify bundled skills, Release 5.4.6 parity across manifests/docs/web, instructions <=4200B, and line budgets."""
    for skill_rel in ("skills/agy-nexus-stats/SKILL.md", "skills/agy-wave-planner/SKILL.md"):
        txt = (REPO_ROOT / skill_rel).read_text(encoding="utf-8")
        assert "launch_card_required=false" in txt and "launch_card_required=true" in txt
        assert "**OMIT** the manual 4-line Launch Card" in txt
        assert re.search(r"(?:manual|launch_card_required=true)[^\n]*launch_card[^\n]*verbatim", txt, re.IGNORECASE)
        assert re.search(r"headlessly[^\n]*launch_card_required=false[^\n]*omit[^\n]*launch card", txt, re.IGNORECASE)
        assert all("verbatim" not in ln.lower() for ln in txt.splitlines() if "launch_card_required=false" in ln)

    assert agy_nexus.__version__ == "5.6.5"
    assert 'version = "5.6.5"' in (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    srv = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert srv["version"] == "5.6.5" and srv["packages"][0]["identifier"] == "ghcr.io/frankxlt/agy-nexus-mcp:5.6.5"

    ch_lines = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
    assert ch_lines[6].startswith("## [5.6.5]")

    rm = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    shipped, planned = rm.split("## [Planned]", 1)
    assert "### NEXUS-5.6.5" in shipped and "### NEXUS-5.6.5" not in planned
    assert "### NEXUS-5.6.1" in shipped and "### NEXUS-5.6.1" not in planned
    assert "### NEXUS-5.5.3" in shipped and "### NEXUS-5.5.3" not in planned
    assert "### NEXUS-5.5.2" in shipped and "### NEXUS-5.5.2" not in planned
    assert "### NEXUS-5.4.6" in shipped and "### NEXUS-5.4.6" not in planned
    for parked in ("### NEXUS-6.0.0", "### NEXUS-6.1.0", "### NEXUS-6.2.0"):
        assert parked in planned

    wf = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    for wf_id in ("WF-01", "WF-02"):
        assert re.search(rf"{wf_id}.*v5\.4\.6", wf), f"{wf_id} missing v5.4.6 tag in docs/WORKFLOWS.md"
    for wf_id in ("WF-03", "WF-06", "WF-09"):
        assert re.search(rf"{wf_id}.*v5\.6\.5", wf), f"{wf_id} missing v5.6.5 tag in docs/WORKFLOWS.md"

    assert 'CACHE_NAME = "agy-nexus-v5.6.5"' in (WEB_DIR / "sw.js").read_text(encoding="utf-8")
    live_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert live_html == (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert '<span id="v9AboutInstalled">5.6.5</span>' in live_html and "?v=5.6.5" in live_html
    assert 'version: "5.6.5"' in (WEB_DIR / "demo_snapshot.js").read_text(encoding="utf-8")
    assert len(str(cfg.mcp.instructions or "").encode("utf-8")) <= 4200

    for rel, max_lines in (
        ("src/agy_nexus/handoff.py", 500),
        ("src/agy_nexus/reply_guidance.py", 500),
        ("src/agy_nexus/config.py", 500),
        ("src/agy_nexus/tools_session.py", 500),
        ("CHANGELOG.md", 450),
        ("docs/WORKFLOWS.md", 500),
        ("tests/test_v546_top_down_reply_shapes.py", 490),
    ):
        line_count = len((REPO_ROOT / rel).read_text(encoding="utf-8").splitlines())
        assert line_count <= max_lines, f"{rel} exceeded {max_lines}L budget ({line_count}L)"
