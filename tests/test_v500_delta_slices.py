"""tests/test_v500_delta_slices.py — Wave 1 W1-B1 Delta Read-In Slice, 64-line Unicode Sanitizer & Git Tree Hash Tests."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, session_leases, tools_session
from agy_nexus.delta_slices import compute_git_tree_hash, extract_transcript_delta, sanitize_terminal_output
from agy_nexus.hygiene import within_wire_budget

_SECRET = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
_PID = "a97e4c10-2600-4a91-8b2c-1e75c90a0301"
_CONV_ID = "aaaa1111-2222-4333-8444-555566667777"


def _init_git_repo(ws_path: Path) -> None:
    ws_path.mkdir(parents=True, exist_ok=True)
    for args in (("init",), ("config", "user.name", "Bot"), ("config", "user.email", "bot@example.com")):
        subprocess.run(["git", "-C", str(ws_path), *args], capture_output=True, check=True)
    (ws_path / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (ws_path / "app.py").write_text("def hello() -> str:\n    return 'hi'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(ws_path), "add", "."], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(ws_path), "commit", "-m", "init"], capture_output=True, check=True)


def test_sanitize_terminal_output_strips_ansi_cr_c0_and_preserves_unicode() -> None:
    """Verify ANSI CSI/OSC, \\r progress overwrite frames, and C0 controls are stripped while Unicode & tabs remain."""
    raw = (
        "\x1b]0;Build Terminal\x07"
        "\x1b]8;;https://example.com\x1b\\Click\x1b]8;;\x1b\\\n"
        "\x1b[32mStep 10%\r\x1b[32mStep 50%\r\x1b[1;32mStep 100% ✅\x1b[0m\n"
        "Downloading...\rDone!\r\n"
        "┌─┬─┐\t❯ Caret\t中文 日本語\t∑(x) ≤ ∞ 🚀\x00\x07\x08\x7f\n"
    )
    cleaned = sanitize_terminal_output(raw, max_lines=64)
    lines = cleaned.splitlines()
    assert "\x1b" not in cleaned
    assert "\r" not in cleaned
    assert "\x00" not in cleaned and "\x07" not in cleaned and "\x08" not in cleaned and "\x7f" not in cleaned
    assert lines[0] == "Click"
    assert lines[1] == "Step 100% ✅"
    assert lines[2] == "Done!"
    assert "┌─┬─┐\t❯ Caret\t中文 日本語\t∑(x) ≤ ∞ 🚀" == lines[3]


def test_sanitize_terminal_output_collapses_over_64_lines() -> None:
    """Verify >64 lines collapses cleanly into head 24 + omitted marker + tail 39 (total 64 lines)."""
    raw = "\n".join(f"\x1b[36mline-{i:03d} │ ✓\x1b[0m" for i in range(120))
    cleaned = sanitize_terminal_output(raw, max_lines=64)
    lines = cleaned.splitlines()
    assert len(lines) == 64
    assert lines[0] == "line-000 │ ✓"
    assert lines[23] == "line-023 │ ✓"
    assert lines[24] == "... [57 terminal lines omitted] ..."
    assert lines[25] == "line-081 │ ✓"
    assert lines[-1] == "line-119 │ ✓"


def test_extract_transcript_delta_slices_steps_and_latest_step(tmp_path: Path) -> None:
    """Verify extract_transcript_delta computes latest_step and slices only step_index > last_seen_step."""
    tpath = tmp_path / "transcript_full.jsonl"
    long_term = "\n".join(f"\x1b[33mout-{i:03d}\x1b[0m" for i in range(90))
    entries = [
        {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-05T10:00:00Z", "content": "Start task"},
        {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-12-05T10:01:00Z", "content": "Initial reply"},
        {"step_index": 2, "type": "RUN_COMMAND", "created_at": "2026-12-05T10:02:00Z", "output": "old-run"},
        {"step_index": 3, "type": "RUN_COMMAND", "created_at": "2026-12-05T10:03:00Z", "output": long_term},
        {"step_index": 4, "type": "PLANNER_RESPONSE", "created_at": "2026-12-05T10:04:00Z", "content": "10%\r100% Fixed 🚀"},
    ]
    tpath.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")

    full = extract_transcript_delta(tpath, last_seen_step=-1, turns_cap=12)
    assert full["delta_mode"] is False
    assert full["latest_step"] == 4
    assert full["new_steps_count"] == 5
    assert [t["step_index"] for t in full["recent_turns"]] == [0, 1, 4]

    delta = extract_transcript_delta(tpath, last_seen_step=2, turns_cap=12)
    assert delta["delta_mode"] is True
    assert delta["last_seen_step"] == 2
    assert delta["latest_step"] == 4
    assert delta["new_steps_count"] == 2
    assert [t["step_index"] for t in delta["recent_turns"]] == [3, 4]
    assert "\x1b" not in delta["recent_turns"][0]["content"]
    assert "... [27 terminal lines omitted] ..." in delta["recent_turns"][0]["content"]
    assert delta["raw_latest_assistant"] == "100% Fixed 🚀"

    caught_up = extract_transcript_delta(tpath, last_seen_step=4, turns_cap=12)
    assert caught_up["delta_mode"] is True
    assert caught_up["latest_step"] == 4
    assert caught_up["new_steps_count"] == 0
    assert caught_up["recent_turns"] == []
    assert caught_up["raw_latest_assistant"] == ""


def test_compute_git_tree_hash_deterministic_and_fallbacks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify compute_git_tree_hash detects working tree edits and cleanly falls back on non-git/timeout."""
    non_git = tmp_path / "plain_dir"
    non_git.mkdir()
    assert compute_git_tree_hash(non_git) == ""
    assert compute_git_tree_hash(tmp_path / "missing") == ""

    repo = tmp_path / "repo"
    _init_git_repo(repo)
    h1 = compute_git_tree_hash(repo)
    assert len(h1) == 16 and h1 == compute_git_tree_hash(repo)

    (repo / "app.py").write_text("def hello() -> str:\n    return 'updated'\n", encoding="utf-8")
    h2 = compute_git_tree_hash(repo)
    assert len(h2) == 16 and h2 != h1

    def _raise_timeout(*_args: Any, **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="git", timeout=3)

    monkeypatch.setattr(subprocess, "run", _raise_timeout)
    assert compute_git_tree_hash(repo) == ""


@pytest.fixture()
def session_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create isolated brain/bg/db/git sandbox for load_session_into_gemini delta tests."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, cfg_ws_dir, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)

    repo = proj_dir / "agy-nexus-mcp"
    _init_git_repo(repo)
    (cfg_dir / "projects" / f"{_PID}.json").write_text(
        json.dumps({
            "id": _PID, "name": "AGY Nexus MCP",
            "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{repo}"}}]},
        }),
        encoding="utf-8",
    )

    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries "
        "(conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, "
        "step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)"
    )
    con.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, 'IDLE', 6, '2026-12-05T10:05:00Z', 0, 0, ?)",
        (_CONV_ID, "Delta Slice Test Session", _PID, json.dumps([f"file://{repo}"])),
    )
    con.commit()
    con.close()

    sdir = brain_dir / _CONV_ID
    logs_dir = sdir / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    (sdir / "task.md").write_text("# Task Checklist\n" + ("- [x] Static task line\n" * 60), encoding="utf-8")
    (sdir / "implementation_plan.md").write_text("# Implementation Plan\n" + ("Static plan detail.\n" * 60), encoding="utf-8")
    (sdir / "walkthrough.md").write_text("# Walkthrough\n" + ("Static walkthrough detail.\n" * 60), encoding="utf-8")

    term_out = "\n".join(f"\x1b[35mpytest line {i:03d} ┌─┐ 🚀\x1b[0m" for i in range(95))
    transcript_entries = [
        {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-05T10:00:00Z", "content": "Old user prompt"},
        {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-12-05T10:01:00Z", "content": "Old assistant reply"},
        {"step_index": 2, "type": "RUN_COMMAND", "created_at": "2026-12-05T10:02:00Z", "output": "Old terminal"},
        {"step_index": 3, "type": "USER_INPUT", "created_at": "2026-12-05T10:03:00Z", "content": "Run wave 1 check"},
        {"step_index": 4, "type": "RUN_COMMAND", "created_at": "2026-12-05T10:04:00Z", "output": term_out},
        {"step_index": 5, "type": "PLANNER_RESPONSE", "created_at": "2026-12-05T10:05:00Z", "content": "10%\r100% Wave 1 ready ✅"},
    ]
    (logs_dir / "transcript_full.jsonl").write_text(
        "\n".join(json.dumps(e) for e in transcript_entries) + "\n", encoding="utf-8",
    )

    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_CONFIGURATION_DIR": cfg_ws_dir,
        "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir, "STATE_FILE": bg_dir / "session_state.json",
    }
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("agy_nexus.") and mod is not None:
            for k, v in attrs.items():
                if hasattr(mod, k):
                    monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    monkeypatch.setattr(cfg, "SESSION_STATE", {
        "unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [],
        "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0,
        "auto_resolved_calls": 0, "session_index_map": {}, "session_workspace_map": {},
        "session_workspace_uris_map": {}, "session_project_map": {}, "session_title_map": {},
    })

    tok = session_leases.issue_session_lease(
        bg_dir, project_id=_PID, project_name="AGY Nexus MCP", session_id=_CONV_ID, scope="read_handoff",
    )["token"]
    return {"tok": tok, "repo": repo, "sdir": sdir}


def test_load_session_into_gemini_delta_mode_and_wire_budget(session_sandbox: dict[str, Any]) -> None:
    """Verify full vs last_seen_step delta mode, cursors, static doc skipping, sanitization, and <17.8KB wire budget."""
    tok = session_sandbox["tok"]
    repo = session_sandbox["repo"]

    # 1. Default full load (last_seen_step=-1) preserves full behavior + adds cursors
    full_raw = tools_session.load_session_into_gemini(_CONV_ID, lease_token=tok)
    assert within_wire_budget(full_raw, max_raw_bytes=17800, max_escaped_bytes=19600)
    full_pay = json.loads(full_raw)
    assert full_pay["ok"] is True
    assert full_pay["delta_mode"] is False
    assert full_pay["latest_step"] == 5
    assert full_pay["git_tree_hash"] == compute_git_tree_hash(repo)
    assert len(full_pay["git_tree_hash"]) == 16
    assert "Task Checklist" in full_pay["task_content"]
    assert "Implementation Plan" in full_pay["implementation_plan"]
    assert "Walkthrough" in full_pay["walkthrough"]

    # 2. Delta load (last_seen_step=2) returns only steps > 2, skips bulky static docs, sanitizes terminal output
    delta_raw = tools_session.load_session_into_gemini(_CONV_ID, lease_token=tok, last_seen_step=2)
    assert within_wire_budget(delta_raw, max_raw_bytes=17800, max_escaped_bytes=19600)
    assert len(delta_raw.encode("utf-8")) < 17800
    delta_pay = json.loads(delta_raw)
    assert delta_pay["ok"] is True
    assert delta_pay["delta_mode"] is True
    assert delta_pay["last_seen_step"] == 2
    assert delta_pay["latest_step"] == 5
    assert delta_pay["new_steps_count"] == 3
    assert delta_pay["git_tree_hash"] == full_pay["git_tree_hash"]
    assert delta_pay["task_content"] == ""
    assert delta_pay["implementation_plan"] == ""
    assert delta_pay["walkthrough"] == ""
    assert delta_pay["skipped_static_docs"] == ["task_content", "implementation_plan", "walkthrough"]
    turn_steps = [t["step_index"] for t in delta_pay["recent_transcript_turns"]]
    assert turn_steps == [3, 4, 5]
    assert "\x1b" not in delta_pay["recent_transcript_turns"][1]["content"]
    assert "terminal lines omitted" in delta_pay["recent_transcript_turns"][1]["content"]
    assert delta_pay["latest_assistant_response"] == "100% Wave 1 ready ✅"

    # 3. Delta load updates git_tree_hash when workspace changes and includes requested static doc
    (repo / "app.py").write_text("def hello() -> str:\n    return 'dirty'\n", encoding="utf-8")
    req_raw = tools_session.load_session_into_gemini(
        _CONV_ID, lease_token=tok, include_files="brain:task.md", last_seen_step=4,
    )
    assert within_wire_budget(req_raw, max_raw_bytes=17800, max_escaped_bytes=19600)
    req_pay = json.loads(req_raw)
    assert req_pay["delta_mode"] is True
    assert req_pay["new_steps_count"] == 1
    assert req_pay["git_tree_hash"] != full_pay["git_tree_hash"]
    assert "Task Checklist" in req_pay["task_content"]
    assert req_pay["implementation_plan"] == ""
    assert req_pay["walkthrough"] == ""
