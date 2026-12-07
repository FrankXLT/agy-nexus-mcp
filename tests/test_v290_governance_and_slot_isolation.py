#!/usr/bin/env python3
"""
Unit and regression test suite for AGY Nexus v2.9.0:
Sequential Read-Only Governance & Cross-Repo Slot Isolation.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile

import pytest

import agy_nexus
import agy_nexus.config as cfg
from agy_nexus import session_leases
from agy_nexus.config import (
    LOCKED_RESPONSE,
    SESSION_STATE,
    mcp,
    pin_session_context,
)
from agy_nexus.hygiene import slice_file_content, slice_git_diff
from agy_nexus.routing import _session_matches_workspace
from agy_nexus.sessions import resolve_canonical_project_for_workspace
from agy_nexus.tools_media import inspect_visual_artifacts
from agy_nexus.tools_ops import get_session_tree, list_models_and_agents, manage_background_run
from agy_nexus.tools_session import load_session_into_gemini
from agy_nexus.tools_workspace import _resolve_pinned_context, inspect_git_diff


def test_v290_version_bump() -> None:
    """Verify version is bumped to 5.2.1."""
    assert agy_nexus.__version__ == "5.2.1"


def test_fastmcp_instructions_sequential_governance() -> None:
    """Verify server instructions reflect sequential read-only governance and 100% lease-only policy."""
    instructions = mcp.instructions
    assert "SEQUENTIAL READ-ONLY GOVERNANCE (1 CALL AT A TIME, UP TO 4 HOPS/TURN)" in instructions
    assert "NEVER emit parallel simultaneous MCP calls in the same step" in instructions
    assert "You MAY issue up to 4 sequential read-only calls" in instructions
    assert "100% LEASE-ONLY MCP & HARD STOP" in instructions
    assert "passwords are never accepted (`LEASE_REQUIRED`)" in instructions
    # Legacy blanket ban string must not be present
    assert "STRICT ONE-TOOL-CALL-PER-TURN RULE: Do NOT chain a second MCP tool after a successful response" not in instructions


def test_locked_response_preserves_hard_stop() -> None:
    """Verify LOCKED_RESPONSE preserves immediate stop-and-reply guidance."""
    locked_obj = json.loads(LOCKED_RESPONSE)
    assert locked_obj["ok"] is False
    assert locked_obj["locked"] is True
    assert "STOP IMMEDIATELY AND REPLY TO THE USER NOW" in locked_obj["assistant_guidance"]


def test_pagination_hints_permit_sequential_followups() -> None:
    """Verify pagination hints permit sequential same-turn follow-ups and forbid parallel calls."""
    file_slice = slice_file_content(
        full_text="line1\nline2\nline3\nline4\nline5\nline6\n",
        clean_path="sample.py",
        per_file_cap=12,
    )
    assert file_slice["truncated"] is True
    assert "next_range_hint" in file_slice
    assert "via a sequential follow-up call if needed—never in parallel" in file_slice["next_range_hint"]
    assert "in a subsequent turn if needed (do NOT call a second tool in this turn)" not in file_slice["next_range_hint"]

    diff_slice = slice_git_diff(
        diff_out="a" * 5000,
        offset_chars=0,
        max_diff_chars=2000,
    )
    assert diff_slice["diff_truncated"] is True
    assert "pagination_hint" in diff_slice
    assert "via a sequential follow-up call if needed—never in parallel" in diff_slice["pagination_hint"]


def test_session_matches_workspace_helper() -> None:
    """Verify _session_matches_workspace correctly identifies matching vs mismatched repositories."""
    with tempfile.TemporaryDirectory() as tmpdir:
        repo_a = Path(tmpdir) / "repo_a"
        repo_b = Path(tmpdir) / "repo_b"
        repo_a.mkdir()
        repo_b.mkdir()

        conv_id = "test-conv-matches-ws"
        pin_session_context(
            conv_id,
            title="Repo A Work",
            workspace=str(repo_a),
            workspace_uris=[str(repo_a)],
            set_default=True,
        )

        # repo_a matches
        assert _session_matches_workspace(conv_id, repo_a) is True
        assert _session_matches_workspace(conv_id, str(repo_a)) is True

        # repo_b does NOT match
        assert _session_matches_workspace(conv_id, repo_b) is False
        assert _session_matches_workspace(conv_id, str(repo_b)) is False


def test_cross_repo_slot_isolation_in_resolve_pinned_context(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify _resolve_pinned_context does not clobber selected_session's active slot when reading repo_b."""
    with tempfile.TemporaryDirectory() as tmpdir:
        repo_a = Path(tmpdir) / "repo_a"
        repo_b = Path(tmpdir) / "repo_b"
        repo_a.mkdir()
        repo_b.mkdir()

        monkeypatch.setattr("agy_nexus.tools_workspace._resolve_workspace_str", lambda w: str(repo_b) if "repo_b" in w or w == str(repo_b) else str(repo_a))

        conv_a = "conv-slot-test-a"
        pin_session_context(
            conv_a,
            title="Repo A Task",
            workspace=str(repo_a),
            workspace_uris=[str(repo_a)],
            set_default=True,
        )

        assert SESSION_STATE.get("selected_session") == conv_a
        assert SESSION_STATE["active_contexts"][conv_a]["workspace"] == str(repo_a)
        assert SESSION_STATE["session_workspace_map"][conv_a] == str(repo_a)

        # Call _resolve_pinned_context with explicit repo_b and NO session_identifier
        resolved_cid, resolved_ws, extra_uris = _resolve_pinned_context(
            session_identifier="",
            workspace=str(repo_b),
            tool_name="ask_workspace_readonly",
        )

        # resolved_cid must be cleared to "" to isolate repo_b from conv_a
        assert resolved_cid == ""
        assert resolved_ws == repo_b
        assert extra_uris == []

        # conv_a slot must remain completely unchanged!
        assert SESSION_STATE.get("selected_session") == conv_a
        assert SESSION_STATE["active_contexts"][conv_a]["workspace"] == str(repo_a)
        assert SESSION_STATE["session_workspace_map"][conv_a] == str(repo_a)


def test_cross_repo_slot_isolation_in_inspect_visual_artifacts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify inspect_visual_artifacts does not mutate conv_a slot when workspace=repo_b is passed."""
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(cfg, "STATE_FILE", tmp_path / "session_state.json")

    with tempfile.TemporaryDirectory() as tmpdir:
        repo_a = Path(tmpdir) / "repo_a"
        repo_b = Path(tmpdir) / "repo_b"
        repo_a.mkdir()
        repo_b.mkdir()

        monkeypatch.setattr("agy_nexus.tools_media._resolve_workspace_str", lambda w: str(repo_b) if "repo_b" in w or w == str(repo_b) else str(repo_a))
        monkeypatch.setattr("agy_nexus.tools_media._is_strict_child", lambda p, roots: True)

        conv_a = "conv-vision-test-a"
        pin_session_context(
            conv_a,
            title="Vision Task A",
            project_id="proj-vision-a",
            project_name="Vision Task A",
            workspace=str(repo_a),
            workspace_uris=[str(repo_a)],
            set_default=True,
        )
        tok_a = session_leases.issue_session_lease(
            bg_dir,
            project_id="proj-vision-a",
            project_name="Vision Task A",
            session_id=conv_a,
            scope="read_handoff",
        )["token"]

        denied = inspect_visual_artifacts(
            targets="sample.png",
            session_identifier="",
            workspace=str(repo_b),
            spoken_passphrase="",
        )
        assert isinstance(denied, list) and json.loads(denied[0].text)["status"] == "LEASE_REQUIRED"

        # Calling inspect_visual_artifacts for repo_b without session_identifier using conv_a's lease
        results = inspect_visual_artifacts(
            targets="sample.png",
            session_identifier="",
            workspace=str(repo_b),
            lease_token=tok_a,
        )
        assert isinstance(results, list)
        assert json.loads(results[0].text)["status"] == "LEASE_SCOPE_MISMATCH"

        # Ensure conv_a's workspace slot is STILL repo_a, NOT repo_b
        assert SESSION_STATE["active_contexts"][conv_a]["workspace"] == str(repo_a)
        assert SESSION_STATE["session_workspace_map"][conv_a] == str(repo_a)


def test_real_workspace_cross_repo_slot_isolation() -> None:
    """Verify slot isolation with real existing project workspaces on disk."""
    ws_nexus = Path(__file__).resolve().parents[1]

    def _is_real_checkout(p: Path) -> bool:
        # Linked git worktrees have a `.git` *file*; only plain checkouts (`.git` dir) are valid siblings.
        return p.is_dir() and (p / ".git").is_dir()

    search_roots = [ws_nexus.parent]
    own_checkouts = {ws_nexus}
    if (ws_nexus / ".git").is_file():  # running inside a linked worktree: look beside the main checkout instead
        try:
            gitdir = (ws_nexus / ".git").read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
            main_checkout = Path(gitdir).resolve().parents[2]
            own_checkouts.add(main_checkout)
            search_roots.append(main_checkout.parent)
        except (OSError, IndexError):
            pass
    ws_sibling = next(
        (
            p
            for root in search_roots
            if root.is_dir()
            for p in sorted(root.iterdir())
            if p not in own_checkouts and not p.name.startswith(".") and _is_real_checkout(p)
        ),
        None,
    )
    if ws_sibling is None or not ws_nexus.is_dir():
        pytest.skip("Sibling project workspace not present")

    conv_sib = "conv-real-sibling-test"
    pin_session_context(
        conv_sib,
        title="Sibling Workspace Task",
        workspace=str(ws_sibling),
        workspace_uris=[str(ws_sibling)],
        set_default=True,
    )

    resolved_cid, resolved_ws, extra_uris = _resolve_pinned_context(
        session_identifier="",
        workspace="agy-nexus-mcp",
        tool_name="ask_workspace_readonly",
    )
    assert resolved_cid == ""
    assert resolved_ws.resolve() in {p.resolve() for p in own_checkouts}

    # Slot must be preserved
    assert SESSION_STATE["active_contexts"][conv_sib]["workspace"] == str(ws_sibling)
    assert SESSION_STATE["session_workspace_map"][conv_sib] == str(ws_sibling)


def test_readonly_tools_guidance_strings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify read-only tools guidance strings permit sequential calls and have no STOP AND REPLY."""
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    tok = session_leases.issue_session_lease(
        bg_dir,
        project_id="proj-ops-guidance",
        project_name="Ops Guidance",
        session_id="11111111-2222-4333-8444-555555555555",
        scope="read_handoff",
    )["token"]

    # 1. get_session_tree
    tree_out = get_session_tree(include_stats=False, lease_token=tok)
    tree_data = json.loads(tree_out)
    assert "STOP AND REPLY TO USER NOW: Do NOT chain a second MCP tool" not in tree_data["assistant_guidance"]
    assert "Sequential read-only follow-up calls" in tree_data["assistant_guidance"]

    # 2. list_models_and_agents
    models_out = list_models_and_agents(include_skills=False, include_rules=False, lease_token=tok)
    models_data = json.loads(models_out)
    assert "STOP AND REPLY TO USER NOW: Do NOT chain a second MCP tool" not in models_data["assistant_guidance"]
    assert "sequential read-only follow-up call" in models_data["assistant_guidance"]

    # 3. manage_background_run actions
    bg_tree_out = manage_background_run(action="tree", lease_token=tok)
    bg_tree_data = json.loads(bg_tree_out)
    assert "STOP AND REPLY TO USER NOW" not in bg_tree_data["assistant_guidance"]
    assert "Sequential read-only follow-up calls are permitted" in bg_tree_data["assistant_guidance"]

    bg_stats_out = manage_background_run(action="stats", lease_token=tok)
    bg_stats_data = json.loads(bg_stats_out)
    assert "STOP AND REPLY TO USER NOW" not in bg_stats_data["assistant_guidance"]
    assert "Sequential read-only follow-up calls are permitted" in bg_stats_data["assistant_guidance"]

    bg_telem_out = manage_background_run(action="telemetry", lease_token=tok)
    bg_telem_data = json.loads(bg_telem_out)
    assert "STOP AND REPLY TO USER NOW" not in bg_telem_data["assistant_guidance"]
    assert "Sequential read-only follow-up calls are permitted" in bg_telem_data["assistant_guidance"]


def test_inspect_git_diff_selected_session_status_conv_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify inspect_git_diff returns selected_session_status keyed to resolved conv_id."""
    bg_dir = tmp_path / "bg"
    brain_dir = tmp_path / "brain"
    conv_id = "44444444-5555-4666-8777-888888888888"
    bg_dir.mkdir(parents=True, exist_ok=True)
    (brain_dir / conv_id).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(cfg, "AGY_BRAIN_DIR", brain_dir)
    monkeypatch.setattr("agy_nexus.tools_workspace.AGY_BRAIN_DIR", brain_dir)
    monkeypatch.setattr(cfg, "STATE_FILE", tmp_path / "session_state.json")

    ws_str = str(Path.cwd().resolve())
    pid, pname = resolve_canonical_project_for_workspace(ws_str, "")
    pid = pid or "proj-diff-test"
    pname = pname or "agy-nexus-mcp"
    pin_session_context(
        conv_id,
        title="Diff Session",
        project_id=pid,
        project_name=pname,
        workspace=ws_str,
        workspace_uris=[ws_str],
        set_default=True,
    )
    tok = session_leases.issue_session_lease(
        bg_dir,
        project_id=pid,
        project_name=pname,
        session_id=conv_id,
        scope="read_handoff",
    )["token"]

    res = inspect_git_diff(session_identifier=conv_id, lease_token=tok)
    data = json.loads(res)
    assert data.get("ok") is True
    assert data["selected_session_status"].get("conversation_id") == conv_id


def test_load_session_into_gemini_execution_status_workspace_sync(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify load_session_into_gemini synchronizes execution_status['workspace_path']."""
    bg_dir = tmp_path / "bg"
    brain_dir = tmp_path / "brain"
    bg_dir.mkdir(parents=True, exist_ok=True)
    brain_dir.mkdir(parents=True, exist_ok=True)
    conv_id = "55555555-6666-4777-8888-999999999999"
    sess_dir = brain_dir / conv_id
    sess_dir.mkdir()
    (sess_dir / "task.md").write_text("# Task\n- [ ] do test\n", encoding="utf-8")
    monkeypatch.setattr("agy_nexus.tools_session.AGY_BRAIN_DIR", brain_dir)
    monkeypatch.setattr(cfg, "AGY_BRAIN_DIR", brain_dir)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(cfg, "STATE_FILE", tmp_path / "session_state.json")

    target_ws = str(Path.cwd().resolve())
    pid, pname = resolve_canonical_project_for_workspace(target_ws, "")
    pid = pid or "proj-load-sync"
    pname = pname or "agy-nexus-mcp"
    patched_state = {
        **SESSION_STATE,
        "active_contexts": {
            **(SESSION_STATE.get("active_contexts") or {}),
            conv_id: {
                "project_id": pid,
                "project_name": pname,
                "workspace": target_ws,
                "workspace_uris": [target_ws],
            },
        },
        "session_project_map": {**(SESSION_STATE.get("session_project_map") or {}), conv_id: pid},
        "session_workspace_map": {**(SESSION_STATE.get("session_workspace_map") or {}), conv_id: target_ws},
        "session_workspace_uris_map": {**(SESSION_STATE.get("session_workspace_uris_map") or {}), conv_id: [target_ws]},
    }
    monkeypatch.setattr("agy_nexus.tools_session.SESSION_STATE", patched_state)
    monkeypatch.setattr(cfg, "SESSION_STATE", patched_state)

    tok = session_leases.issue_session_lease(
        bg_dir,
        project_id=pid,
        project_name=pname,
        session_id=conv_id,
        scope="read_handoff",
    )["token"]

    res = load_session_into_gemini(session_identifier=conv_id, lease_token=tok)
    data = json.loads(res)
    assert data.get("ok") is True
    assert data.get("workspace_path") == target_ws
    assert data["execution_status"].get("workspace_path") == target_ws

