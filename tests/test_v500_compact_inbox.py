#!/usr/bin/env python3
"""Regression tests for Wave 1 W1-B3: Compact <4KB praxis_handoff_inbox & full praxis_claim_handoff."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    config as cfg,
    handoff_queue,
    handoff_queue_store,
    lane_guard,
    praxis_relay,
    relay_store,
    tools_praxis,
    workflow_gate,
)

_COMPACT_HEADER_KEYS = {
    "handoff_id",
    "wave_label",
    "status",
    "title",
    "workflow_ids",
    "relative_age",
    "repo_slug",
    "execution_mode",
}


def _setup_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    data_dir = tmp_path / "data"
    brain_dir = data_dir / "brain"
    bg_dir = tmp_path / "bg"
    ws_dir = tmp_path / "ws"
    proj_dir = ws_dir / "projects"
    cfg_dir = tmp_path / "cfg"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)"
    )
    con.commit()
    con.close()

    attrs = {
        "AGY_DATA_DIR": data_dir,
        "AGY_BRAIN_DIR": brain_dir,
        "AGY_BG_DIR": bg_dir,
        "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir,
        "AGY_PROJECTS_DIR": proj_dir,
        "AGY_CONFIG_DIR": cfg_dir,
        "STATE_FILE": tmp_path / "session_state.json",
    }
    for mod in (cfg, handoff_queue, handoff_queue_store, lane_guard, praxis_relay, relay_store, tools_praxis, workflow_gate):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    return {"bg": bg_dir, "brain": brain_dir, "proj": proj_dir, "cfg": cfg_dir}


def test_compact_inbox_header_projection_and_full_internal_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    repo = env["proj"] / "alpha-repo"
    repo.mkdir()
    spec_md = (
        "<!-- Handshake Gemini Research Handoff -->\n"
        "<!-- BEGIN_USER_HANDOFF_BODY -->\n"
        "# Wave 1 Compact Inbox Spec\n\nFull detailed acceptance criteria and architectural notes.\n"
        "<!-- END_USER_HANDOFF_BODY -->\n"
    )
    handoff_queue.record_handoff_ticket(
        env["bg"],
        full_markdown=spec_md,
        chars_written=len(spec_md),
        repo_slug="alpha-repo",
        title="Wave 1 Compact Inbox Spec",
        wave_label="Wave 1 of 2",
        workflow_ids=["WF-01", "WF-02"],
        workspace_path=str(repo),
        execution_mode="fast",
    )

    # Internal callers keep full decorated ticket objects by default (compact_headers=False)
    full_listing = handoff_queue.list_handoff_tickets(env["bg"], workspace=str(repo), auto_reconcile=False)
    assert len(full_listing["tickets"]) == 1
    full_t = full_listing["tickets"][0]
    assert "handoff_file" in full_t and "workspace_path" in full_t and "is_unclaimed" in full_t

    # praxis_handoff_inbox defaults to compact_headers=True with 1-line summary metadata
    raw = tools_praxis.praxis_handoff_inbox(workspace=str(repo))
    assert len(raw.encode("utf-8")) <= 3800
    inbox = json.loads(raw)
    assert inbox["ok"] is True and len(inbox["tickets"]) == 1
    item = inbox["tickets"][0]
    assert set(item.keys()) == _COMPACT_HEADER_KEYS
    assert item["handoff_id"] == "alpha-repo-01"
    assert item["wave_label"] == "Wave 1 of 2"
    assert item["status"] == "STAGED"
    assert item["workflow_ids"] == ["WF-01", "WF-02"]
    assert item["repo_slug"] == "alpha-repo"
    assert item["execution_mode"] == "fast"
    for omitted in ("handoff_file", "workspace_path", "markdown", "clean_specification", "specification_markdown", "chars_written"):
        assert omitted not in item


def test_compact_inbox_hard_4kb_wire_budget_preserves_top_staged_and_in_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    repo = env["proj"] / "mega-repo"
    repo.mkdir()
    qfile = tmp_path / "quota_state.json"
    qfile.write_text(json.dumps({"pools": {"google": {"count_429": 0}, "claude": {"count_429": 0}}}), encoding="utf-8")
    monkeypatch.setenv("QUOTA_STATE_FILE", str(qfile))

    long_spec = "# Big Spec\n\n" + ("Detailed implementation paragraph.\n" * 120)
    for i in range(1, 35):
        if i <= 3:
            st = "STAGED"
        elif i <= 6:
            st = "IN_WORK"
        elif i <= 20:
            st = "COMPLETED"
        else:
            st = "SUPERSEDED"
        handoff_queue.record_handoff_ticket(
            env["bg"],
            full_markdown=long_spec,
            chars_written=len(long_spec),
            repo_slug="mega-repo",
            title=f"Ticket {i:02d} " + ("Very Long Specification Header Description " * 3),
            wave_label=f"Wave {i} of 35 — Long Label",
            workflow_ids=["WF-01", "WF-02", "WF-03"],
            workspace_path=str(repo),
            initial_status=st,
            execution_mode="plan",
        )

    for j in range(1, 16):
        other_ws = env["proj"] / f"other-repo-{j:02d}"
        other_ws.mkdir()
        handoff_queue.record_handoff_ticket(
            env["bg"],
            full_markdown="# Other\nBody",
            chars_written=12,
            repo_slug=f"other-repo-{j:02d}",
            title=f"Other Workspace Staged Ticket {j:02d} With Extra Long Name",
            workspace_path=str(other_ws),
            initial_status="STAGED",
        )

    raw = tools_praxis.praxis_handoff_inbox(workspace=str(repo), include_superseded=True, limit=50)
    raw_bytes = len(raw.encode("utf-8"))
    assert raw_bytes <= 3800, f"Expected <= 3800 bytes (<4KB), got {raw_bytes}"

    inbox = json.loads(raw)
    assert inbox["ok"] is True
    assert inbox["counts"] == {
        "staged_unclaimed": 3,
        "in_work": 3,
        "completed": 14,
        "superseded": 14,
    }
    assert "320" in inbox.get("seam_checkpoint_hint", "")
    # Top STAGED and IN_WORK items must never be dropped in favor of COMPLETED/SUPERSEDED
    top_ids = [t["handoff_id"] for t in inbox["tickets"]]
    for expected_staged in ("mega-repo-03", "mega-repo-02", "mega-repo-01"):
        assert expected_staged in top_ids
    for expected_in_work in ("mega-repo-06", "mega-repo-05", "mega-repo-04"):
        assert expected_in_work in top_ids
    assert inbox.get("tickets_truncated") is True


def test_praxis_claim_handoff_still_loads_full_specification_and_line_budgets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    repo = env["proj"] / "claim-repo"
    repo.mkdir()
    body_text = "# Full Claimable Spec\n\n1. Implement compact inbox.\n2. Keep claim markdown intact.\n"
    full_md = (
        "<!-- Handshake Gemini Research Handoff -->\n"
        "<!-- BEGIN_USER_HANDOFF_BODY -->\n"
        f"{body_text}"
        "<!-- END_USER_HANDOFF_BODY -->\n"
    )
    handoff_queue.record_handoff_ticket(
        env["bg"],
        full_markdown=full_md,
        chars_written=len(full_md),
        repo_slug="claim-repo",
        title="Full Claimable Spec",
        wave_label="Wave 1 of 1",
        workspace_path=str(repo),
    )

    inbox = json.loads(tools_praxis.praxis_handoff_inbox(workspace=str(repo)))
    assert "specification_markdown" not in inbox["tickets"][0]

    claimed = json.loads(
        tools_praxis.praxis_claim_handoff(
            handoff_id="claim-repo-01",
            workspace=str(repo),
            conversation_id="11112222-3333-4444-5555-666677778888",
        )
    )
    assert claimed["ok"] is True and claimed["status"] == "CLAIMED"
    assert claimed["ticket"]["status"] == "IN_WORK"
    assert claimed["ticket"]["handoff_file"]
    assert "1. Implement compact inbox." in claimed["clean_specification"]
    assert claimed["specification_markdown"] == claimed["clean_specification"]

    for rel in ("handoff_queue.py", "tools_praxis.py"):
        src_text = (SRC_DIR / "agy_nexus" / rel).read_text(encoding="utf-8")
        assert len(src_text.splitlines()) <= 500, f"{rel} exceeded 500 lines"
        tree = ast.parse(src_text)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                assert (node.end_lineno - node.lineno + 1) <= 100
