"""tests/test_v500_git_diff_delta.py — Wave 1 W1-B2 Git Diff Delta Slice & Hygiene Re-Export Tests."""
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

from agy_nexus import config as cfg, delta_slices, hygiene, session_leases, tools_workspace
from agy_nexus.delta_slices import compute_git_tree_hash
from agy_nexus.hygiene import sanitize_terminal_output, within_wire_budget

_SECRET = "b1c2d3e4f5061728394a5b6c7d8e9f01"
_PID = "b97e4c10-2600-4a91-8b2c-1e75c90a0302"
_CONV_ID = "bbbb1111-2222-4333-8444-555566667777"


def _init_git_repo(ws_path: Path) -> None:
    ws_path.mkdir(parents=True, exist_ok=True)
    for args in (("init",), ("config", "user.name", "Bot"), ("config", "user.email", "bot@example.com")):
        subprocess.run(["git", "-C", str(ws_path), *args], capture_output=True, check=True)
    (ws_path / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (ws_path / "app.py").write_text("def greet() -> str:\n    return 'hello'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(ws_path), "add", "."], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(ws_path), "commit", "-m", "init"], capture_output=True, check=True)


@pytest.fixture()
def git_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create isolated git repo + session lease sandbox for inspect_git_diff delta tests."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)

    repo = proj_dir / "delta-diff-repo"
    _init_git_repo(repo)
    (brain_dir / _CONV_ID).mkdir(parents=True, exist_ok=True)
    (cfg_dir / "projects" / f"{_PID}.json").write_text(
        json.dumps({
            "id": _PID, "name": "Delta Diff Repo",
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
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, 'IDLE', 3, '2026-12-05T10:00:00Z', 0, 0, ?)",
        (_CONV_ID, "Git Diff Delta Session", _PID, json.dumps([f"file://{repo}"])),
    )
    con.commit()
    con.close()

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
        bg_dir, project_id=_PID, project_name="Delta Diff Repo", session_id=_CONV_ID, scope="read_handoff",
    )["token"]
    return {"tok": tok, "repo": repo, "proj_dir": proj_dir}


def test_hygiene_reexport_and_500_line_compliance() -> None:
    """Verify hygiene.sanitize_terminal_output re-export and <=500L compliance on owned modules."""
    assert sanitize_terminal_output is delta_slices.sanitize_terminal_output
    assert hygiene.sanitize_terminal_output is delta_slices.sanitize_terminal_output
    assert "sanitize_terminal_output" in dir(hygiene)
    assert sanitize_terminal_output("\x1b[31mhi\x1b[0m\r\n") == "hi"

    hygiene_lines = (SRC_DIR / "agy_nexus" / "hygiene.py").read_text(encoding="utf-8").splitlines()
    tw_lines = (SRC_DIR / "agy_nexus" / "tools_workspace.py").read_text(encoding="utf-8").splitlines()
    assert len(hygiene_lines) <= 500, f"hygiene.py is {len(hygiene_lines)} lines"
    assert len(tw_lines) <= 500, f"tools_workspace.py is {len(tw_lines)} lines"


def test_inspect_git_diff_unchanged_fastpath_and_changed_delta(
    git_sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify unchanged git_tree_hash returns <1KB fast-path skipping heavy diff, and changed hash returns delta diff."""
    tok = git_sandbox["tok"]
    repo: Path = git_sandbox["repo"]

    # Dirty working tree initially
    (repo / "app.py").write_text("def greet() -> str:\n    return 'world'\n", encoding="utf-8")
    h1 = compute_git_tree_hash(repo)
    assert len(h1) == 16

    # 1. Baseline call without git_tree_hash returns delta_mode=False + git_tree_hash
    base_raw = tools_workspace.inspect_git_diff(
        session_identifier=_CONV_ID, workspace_override=str(repo), lease_token=tok,
    )
    assert within_wire_budget(base_raw)
    base = json.loads(base_raw)
    assert base["ok"] is True
    assert base["unchanged"] is False
    assert base["delta_mode"] is False
    assert base["git_tree_hash"] == h1
    assert "world" in base["diff"]

    # 2. Matching git_tree_hash returns <1KB unchanged fast-path and skips heavy diff subprocesses
    seen_cmds: list[list[str]] = []
    real_run = subprocess.run

    def _spy_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list):
            seen_cmds.append(cmd)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(tools_workspace.subprocess, "run", _spy_run)
    fast_raw = tools_workspace.inspect_git_diff(
        session_identifier=_CONV_ID, workspace_override=str(repo), lease_token=tok, git_tree_hash=h1,
    )
    assert len(fast_raw.encode("utf-8")) < 1024
    fast = json.loads(fast_raw)
    assert fast["ok"] is True
    assert fast["unchanged"] is True
    assert fast["delta_mode"] is True
    assert fast["workspace"] == str(repo.resolve())
    assert fast["branch"] and fast["branch"] == fast["current_branch"]
    assert fast["git_tree_hash"] == h1
    assert fast["diff_stat"] == ""
    assert fast["diff"] == ""
    assert fast["untracked_files"] == []
    assert fast["assistant_guidance"]
    # Verify tools_workspace did NOT run status --short / diff --stat / ls-files / diff HEAD
    assert not any("--short" in c or "--stat" in c or "ls-files" in c for c in seen_cmds)

    # 3. Matching hash with file_path or pagination does NOT short-circuit
    paged_raw = tools_workspace.inspect_git_diff(
        session_identifier=_CONV_ID, workspace_override=str(repo), file_path="app.py", lease_token=tok, git_tree_hash=h1,
    )
    paged = json.loads(paged_raw)
    assert paged["unchanged"] is False
    assert paged["delta_mode"] is True
    assert paged["git_tree_hash"] == h1
    assert "world" in paged["diff"]

    # 4. Changed workspace produces new hash and full delta diff
    (repo / "app.py").write_text("def greet() -> str:\n    return 'v2_delta'\n", encoding="utf-8")
    changed_raw = tools_workspace.inspect_git_diff(
        session_identifier=_CONV_ID, workspace_override=str(repo), lease_token=tok, git_tree_hash=h1,
    )
    assert within_wire_budget(changed_raw)
    changed = json.loads(changed_raw)
    assert changed["ok"] is True
    assert changed["unchanged"] is False
    assert changed["delta_mode"] is True
    assert changed["git_tree_hash"] != h1
    assert changed["git_tree_hash"] == compute_git_tree_hash(repo)
    assert "v2_delta" in changed["diff"]


def test_inspect_git_diff_sanitizes_64_lines_and_host_fallback(
    git_sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify status_short and diff_stat are sanitized to <=64 lines on local & host fallback paths."""
    tok = git_sandbox["tok"]
    repo: Path = git_sandbox["repo"]

    # Local path: create >70 untracked/dirty entries with ANSI-free >64-line status/stat
    for i in range(72):
        (repo / f"extra_{i:03d}.py").write_text(f"x = {i}\n", encoding="utf-8")
    local_raw = tools_workspace.inspect_git_diff(
        session_identifier=_CONV_ID, workspace_override=str(repo), lease_token=tok,
    )
    assert within_wire_budget(local_raw)
    local_pay = json.loads(local_raw)
    assert local_pay["ok"] is True
    assert len(local_pay["status_short"].splitlines()) == 64
    assert "terminal lines omitted" in local_pay["status_short"]

    # Host fallback path: simulate worktree where local git inspect returns None
    noisy_status = "\n".join(f"\x1b[31mM  file_{i:03d}.py\x1b[0m" for i in range(95))
    noisy_stat = "\n".join(f"\x1b[32m file_{i:03d}.py | 12 +++\x1b[0m" for i in range(95))
    monkeypatch.setattr(tools_workspace, "_run_local_git_diff", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        tools_workspace, "_host_git_inspect",
        lambda *_a, **_kw: {
            "ok": True, "workspace": str(repo), "branch": "main",
            "git_tree_hash": "hosthash12345678",
            "status_short": noisy_status, "diff_stat": noisy_stat,
            "diff": "+updated\n", "untracked_files": ["extra.txt"],
        },
    )

    changed_raw = tools_workspace.inspect_git_diff(
        session_identifier=_CONV_ID, workspace_override=str(repo), lease_token=tok, git_tree_hash="stale00000000000",
    )
    assert within_wire_budget(changed_raw)
    changed = json.loads(changed_raw)
    assert changed["ok"] is True
    assert changed["unchanged"] is False
    assert changed["delta_mode"] is True
    assert changed["git_tree_hash"] == "hosthash12345678"
    assert "\x1b" not in changed["status_short"] and "\x1b" not in changed["diff_stat"]
    assert len(changed["status_short"].splitlines()) == 64
    assert len(changed["diff_stat"].splitlines()) == 64
    assert "terminal lines omitted" in changed["status_short"]
    assert "terminal lines omitted" in changed["diff_stat"]

    unchanged_raw = tools_workspace.inspect_git_diff(
        session_identifier=_CONV_ID, workspace_override=str(repo), lease_token=tok, git_tree_hash="hosthash12345678",
    )
    assert len(unchanged_raw.encode("utf-8")) < 1024
    unchanged = json.loads(unchanged_raw)
    assert unchanged["ok"] is True and unchanged["unchanged"] is True and unchanged["delta_mode"] is True
    assert unchanged["git_tree_hash"] == "hosthash12345678"
