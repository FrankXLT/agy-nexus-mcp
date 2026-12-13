#!/usr/bin/env python3
"""tests/test_v540_git_topology_and_attribution.py — v5.4.0 Git Topology, 3-Tier Attribution & Fleet Rollups."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

import agy_nexus.config as cfg  # noqa: E402
import agy_nexus.git_attribution as git_attr  # noqa: E402
import agy_nexus.git_remote as git_remote  # noqa: E402
import agy_nexus.git_topology as git_topo  # noqa: E402
import agy_nexus.project_stats as project_stats  # noqa: E402
import agy_nexus.stats_series as stats_series  # noqa: E402
import agy_nexus.web_boot as web_boot  # noqa: E402


def _clear_all_git_caches() -> None:
    git_topo.clear_git_topology_cache()
    project_stats.clear_project_code_health_cache()
    with git_remote._REMOTE_LOCK:
        git_remote._REMOTE_CACHE.clear()
    with git_remote._RELAY_LOCK:
        git_remote._RELAY_CACHE.clear()
    with git_remote._CAPTURES_LOCK:
        git_remote._CAPTURES_CACHE.clear()


@pytest.fixture(autouse=True)
def _isolate_v540_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate workspace pillar roots, brain/bg dirs, and RAM caches inside tmp_path."""
    data_dir = tmp_path / "antigravity"
    brain_dir = data_dir / "brain"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    cfg_dir = tmp_path / "config"
    ws_dir = tmp_path / "workspace"
    proj_dir = ws_dir / "projects"
    wb_dir = ws_dir / "workbooks"
    conf_dir = ws_dir / "configuration"
    wt_root = tmp_path / "worktrees"
    for d in (data_dir, brain_dir, bg_dir, cfg_dir / "projects", proj_dir, wb_dir, conf_dir, wt_root):
        d.mkdir(parents=True, exist_ok=True)
    db_file = data_dir / "missing.db"
    for mod in (cfg, git_attr):
        for attr, val in (
            ("AGY_DATA_DIR", data_dir), ("AGY_BRAIN_DIR", brain_dir), ("AGY_BG_DIR", bg_dir),
            ("AGY_DB_FILE", db_file), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_WORKSPACE_DIR", ws_dir),
            ("AGY_PROJECTS_DIR", proj_dir), ("AGY_WORKBOOKS_DIR", wb_dir),
            ("AGY_CONFIGURATION_DIR", conf_dir), ("AGY_GITLAB_DIR", proj_dir),
        ):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)
    _clear_all_git_caches()
    yield
    _clear_all_git_caches()


def _git(cwd: Path, *args: str, ts: str = "2026-12-12T10:00:00+0000", author: str = "Agent Zero", email: str = "agent0@example.test") -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": ts, "GIT_COMMITTER_DATE": ts,
        "GIT_AUTHOR_NAME": author, "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": author, "GIT_COMMITTER_EMAIL": email,
        "GIT_TERMINAL_PROMPT": "0",
    }
    proc = subprocess.run(["git", *args], cwd=str(cwd), env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _commit_file(repo: Path, rel_path: str, content: str, msg: str, ts: str, *, author: str = "Agent Zero", email: str = "agent0@example.test") -> str:
    target = repo / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    _git(repo, "add", rel_path, ts=ts, author=author, email=email)
    _git(repo, "commit", "-m", msg, ts=ts, author=author, email=email)
    return _git(repo, "rev-parse", "HEAD", ts=ts)


def _build_topology_repo(tmp_path: Path) -> dict[str, Any]:
    origin_git = tmp_path / "origin.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(origin_git))
    repo = tmp_path / "workspace" / "projects" / "demo-repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "remote", "add", "origin", str(origin_git))

    c1 = _commit_file(repo, "README.md", "# demo\n", "Initial main commit", "2026-12-12T08:00:00+0000")
    _git(repo, "push", "-u", "origin", "main")
    _git(repo, "remote", "set-head", "origin", "main")

    _git(repo, "checkout", "-b", "develop")
    c2 = _commit_file(repo, "app.py", "x = 1\n", "Start develop lane", "2026-12-12T08:10:00+0000")
    _git(repo, "push", "-u", "origin", "develop")

    # Remote-only branch origin/feat/remote-collab
    _git(repo, "checkout", "-b", "feat/remote-collab")
    c_remote = _commit_file(repo, "collab.py", "collab = True\n", "Remote collaborator commit", "2026-12-12T08:15:00+0000")
    _git(repo, "push", "origin", "feat/remote-collab")
    _git(repo, "checkout", "develop")
    _git(repo, "branch", "-D", "feat/remote-collab")

    # Merge commit on develop
    _git(repo, "checkout", "-b", "feat/topic-merge")
    c_topic = _commit_file(repo, "topic.py", "topic = 1\n", "Topic branch work", "2026-12-12T08:20:00+0000")
    _git(repo, "checkout", "develop")
    _git(repo, "merge", "--no-ff", "feat/topic-merge", "-m", "Merge feat/topic-merge into develop", ts="2026-12-12T08:30:00+0000")
    c_merge = _git(repo, "rev-parse", "HEAD")
    _git(repo, "branch", "-d", "feat/topic-merge")

    # Linked worktree on feat/local-lane branched from c2 (1 ahead, 2 behind develop)
    wt_path = tmp_path / "worktrees" / "demo-repo" / "feat-wt"
    wt_path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-b", "feat/local-lane", str(wt_path), c2)
    c_wt = _commit_file(wt_path, "local_lane.py", "lane = 2\n", "Local lane feature work", "2026-12-12T08:40:00+0000")

    return {
        "repo_root": repo, "wt_path": wt_path, "origin_git": origin_git,
        "shas": {"c1": c1, "c2": c2, "c_remote": c_remote, "c_topic": c_topic, "c_merge": c_merge, "c_wt": c_wt},
    }


def test_multi_branch_linked_worktree_topology_and_cache(tmp_path: Path) -> None:
    """Verify multi-branch lanes, merge edges, linked worktree dirty nodes, and topology cache invalidation."""
    built = _build_topology_repo(tmp_path)
    repo_root, wt_path = built["repo_root"], built["wt_path"]
    projects_map = {"proj-demo": {"name": "Demo Repo", "workspace_paths": [str(repo_root), str(wt_path)]}}

    resolved, meta = git_topo.resolve_safe_git_repo("demo-repo", projects_map=projects_map, groups={})
    assert resolved == repo_root.resolve()
    assert meta["project_id"] == "proj-demo"
    assert meta["parity_mode"] == "primary"
    assert meta["worktree_accessible"] is True

    # Create staged, modified, and untracked changes in linked worktree before commit lands
    (wt_path / "staged.py").write_text("staged = True\n", encoding="utf-8")
    _git(wt_path, "add", "staged.py")
    (wt_path / "local_lane.py").write_text("lane = 2\nmodified = True\n", encoding="utf-8")
    (wt_path / "scratch_untracked.txt").write_text("temp\n", encoding="utf-8")

    wts = git_topo.list_repo_worktrees(repo_root)
    assert len(wts) == 2
    wt_by_br = {w["branch"]: w for w in wts}
    assert wt_by_br["develop"]["is_primary"] is True
    feat_wt = wt_by_br["feat/local-lane"]
    assert feat_wt["is_primary"] is False and feat_wt["accessible"] is True
    assert feat_wt["uncommitted"]["staged_count"] == 1
    assert feat_wt["uncommitted"]["modified_count"] == 1
    assert feat_wt["uncommitted"]["untracked_count"] == 1
    assert feat_wt["uncommitted"]["dirty_files_total"] == 3

    topo = git_topo.get_repo_topology_cached(repo_root, repo_meta=meta)
    assert topo["cache"]["hit"] is False
    assert topo["default_branch"] == "main"
    assert topo["base_branch"] == "develop"

    branches = {b["name"]: b for b in topo["branches"]}
    assert branches["main"]["lane"] == 0 and branches["main"]["behind_vs_base"] >= 1
    assert branches["develop"]["lane"] == 1
    assert branches["feat/local-lane"]["lane"] >= 2
    assert branches["feat/local-lane"]["ahead_vs_base"] == 1
    assert branches["feat/local-lane"]["behind_vs_base"] == 2
    assert branches["origin/feat/remote-collab"]["kind"] == "remote"
    assert branches["origin/feat/remote-collab"]["lane"] >= 2

    commits_by_sha = {c["sha"]: c for c in topo["commits"]}
    merge_c = commits_by_sha[built["shas"]["c_merge"]]
    assert merge_c["is_merge"] is True and len(merge_c["parents"]) == 2
    assert all(c["authored_at"].endswith(("Z", "+00:00")) for c in topo["commits"])

    edge_kinds = {(e["from"], e["to"], e["kind"]) for e in topo["edges"]}
    assert (merge_c["sha"], merge_c["parents"][0], "parent") in edge_kinds
    assert (merge_c["sha"], merge_c["parents"][1], "merge_parent") in edge_kinds

    dirty_tip = next(n for n in topo["uncommitted_nodes"] if n["branch"] == "feat/local-lane")
    assert dirty_tip["is_dirty"] is True
    assert dirty_tip["dirty_files_total"] == 3
    assert dirty_tip["uncommitted"]["staged_count"] == 1
    assert dirty_tip["uncommitted"]["modified_count"] == 1
    assert dirty_tip["uncommitted"]["untracked_count"] == 1
    assert (dirty_tip["node_id"], built["shas"]["c_wt"], "uncommitted") in edge_kinds

    topo_cached = git_topo.get_repo_topology_cached(repo_root, repo_meta=meta)
    assert topo_cached["cache"]["hit"] is True

    _commit_file(repo_root, "landed.py", "ok = True\n", "Land primary commit", "2026-12-12T09:00:00+0000")
    topo_invalidated = git_topo.get_repo_topology_cached(repo_root, repo_meta=meta)
    assert topo_invalidated["cache"]["hit"] is False
    assert len(topo_invalidated["commits"]) == len(topo["commits"]) + 1


def test_scrub_home_paths_and_unborn_detached_edge_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify scrub_home_paths redaction, unborn HEAD repos, and detached HEAD worktrees."""
    fake_home = tmp_path / "fake_home"
    proj_root = fake_home / "workspace" / "projects"
    proj_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setattr(cfg, "AGY_WORKSPACE_DIR", fake_home / "workspace")
    monkeypatch.setattr(cfg, "AGY_PROJECTS_DIR", proj_root)
    monkeypatch.setattr(cfg, "AGY_GITLAB_DIR", proj_root)

    assert git_topo.scrub_home_paths(f"{fake_home}/docs/a.md and /home/dev/keep.md") == "~/docs/a.md and /home/dev/keep.md"

    home_repo = proj_root / "home-demo"
    home_repo.mkdir(parents=True, exist_ok=True)
    _git(home_repo, "init", "-b", "main")
    _commit_file(home_repo, "notes.txt", "hi\n", f"Touch {fake_home}/secret.txt and /home/dev/keep.txt", "2026-12-12T09:10:00+0000")

    detached_wt = tmp_path / "worktrees" / "home-demo" / "det-wt"
    detached_wt.parent.mkdir(parents=True, exist_ok=True)
    _git(home_repo, "worktree", "add", "--detach", str(detached_wt), "HEAD")

    _, meta = git_topo.resolve_safe_git_repo("home-demo", projects_map={}, groups={})
    assert str(fake_home) not in meta["display_path"]
    assert meta["display_path"].startswith("~/")

    topo = git_topo.scan_repo_topology(home_repo, repo_meta=meta)
    assert str(fake_home) not in topo["commits"][0]["subject"]
    assert "~/secret.txt" in topo["commits"][0]["subject"]
    assert "/home/dev/keep.txt" in topo["commits"][0]["subject"]
    det = next(w for w in topo["worktrees"] if not w["is_primary"])
    assert det["detached"] is True and det["branch"] == ""

    unborn_repo = proj_root / "unborn-repo"
    unborn_repo.mkdir(parents=True, exist_ok=True)
    _git(unborn_repo, "init", "-b", "main")
    unborn_topo = git_topo.scan_repo_topology(unborn_repo)
    assert unborn_topo["unborn"] is True
    assert unborn_topo["head_sha"] == ""
    assert unborn_topo["commits"] == []


def test_three_tier_attribution_and_effort_rollups(tmp_path: Path) -> None:
    """Verify Tier 1/2/3 priorities, collaborator initials, 700-step budgets, and quota pool rollups."""
    repo = tmp_path / "workspace" / "projects" / "attr-repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "develop")
    c0 = _commit_file(repo, "base.py", "base = 0\n", "Initial base commit", "2026-12-12T08:55:00+0000")

    # Tier 1a: RETIRED.json final_commit_sha beats Agy-Session trailer (Tier 1 > Tier 2)
    c_ret = _commit_file(repo, "ret.py", "r = 1\n", "Retired commit\n\nAgy-Session: sess-ignored-t2", "2026-12-12T09:00:00+0000")
    ret_dir = cfg.AGY_BRAIN_DIR / "sess-retired-01"
    ret_dir.mkdir(parents=True, exist_ok=True)
    (ret_dir / "RETIRED.json").write_text(json.dumps({"conversation_id": "sess-retired-01", "final_commit_sha": c_ret}), encoding="utf-8")

    # Tier 1b: Handoff bounded commits (before..after) beat trailers
    c_hb1 = _commit_file(repo, "hb1.py", "a = 1\n", "Handoff part 1", "2026-12-12T09:05:00+0000")
    c_hb2 = _commit_file(repo, "hb2.py", "b = 2\n", "Handoff part 2\n\nAgy-Session: sess-ignored-hb", "2026-12-12T09:10:00+0000")

    # Tier 2a (local session in conv_cache) & Tier 2b (remote teammate session NOT in conv_cache)
    c_t2_local = _commit_file(repo, "t2l.py", "l = 1\n", "Local trailer\n\nAgy-Session: sess-t2-local\nAgy-Handoff: ho-t2-local", "2026-12-12T09:15:00+0000")
    c_t2_remote = _commit_file(repo, "t2r.py", "rm = 1\n", "Remote trailer\n\nAgy-Session: sess-remote-peer\nAgy-Handoff: ho-t2-remote", "2026-12-12T09:20:00+0000", author="Teammate Bot", email="mate@example.test")

    # Tier 3: Manual human commit without trailers or bounds
    c_t3 = _commit_file(repo, "manual.py", "m = 1\n", "Manual human hotfix", "2026-12-12T09:25:00+0000", author="Ada Lovelace", email="ada@example.test")

    # Linked worktree with IN_WORK handoff + active/pinned session + dirty file
    wt_path = tmp_path / "worktrees" / "attr-repo" / "feat-wt"
    wt_path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-b", "feat/local-lane", str(wt_path), c0)
    c_wt = _commit_file(wt_path, "wt_work.py", "w = 1\n", "Worktree active commit", "2026-12-12T09:30:00+0000")
    (wt_path / "wip.py").write_text("wip = True\n", encoding="utf-8")

    ledger_ctx: dict[str, Any] = {
        "conv_cache": {
            "sess-retired-01": {"day_steps": {"2026-12-12": 180}, "day_tools": {"2026-12-12": 12}, "day_tokens": {"2026-12-12": 4000}, "token_breakdown": [1000, 3000, 0], "model_counts": {"hydrogen": 180}},
            "sess-hb-01": {"day_steps": {"2026-12-12": 600}, "day_tools": {"2026-12-12": 45}, "day_tokens": {"2026-12-12": 10000}, "token_breakdown": [2000, 8000, 0], "model_counts": {"neon": 400, "claude_opus_5_5": 200}, "model_cost_micros": {"neon": 60000, "claude_opus_5_5": 30000}},
            "sess-t2-local": {"day_steps": {"2026-12-12": 120}, "day_tools": {"2026-12-12": 10}, "day_tokens": {"2026-12-12": 2000}, "token_breakdown": [500, 1500, 0], "model_counts": {"claude_sonnet_5_5": 120}},
            "sess-wt-01": {"day_steps": {"2026-12-12": 720}, "day_tools": {"2026-12-12": 50}, "day_tokens": {"2026-12-12": 15000}, "token_breakdown": [3000, 12000, 0], "model_counts": {"hydrogen": 720}},
        },
        "direct_api_by_conv": {"sess-hb-01": 10000},
        "db_convs": {},
        "tree_bundle": {"projects": [{"project_id": "proj-attr", "sessions": [
            {"conversation_id": "sess-wt-01", "workspace_path": str(wt_path), "branch": "feat/local-lane", "is_pinned": True, "is_running": False, "status": "IDLE", "title": "Worktree Session"},
        ]}]},
        "cost_ledger": {},
    }
    handoffs = [
        {"handoff_id": "ho-bounds-01", "claimed_by_conversation_id": "sess-hb-01", "claimed_workspace_path": str(repo), "default_branch": "develop", "status": "COMPLETED", "head_sha_before": c_ret, "head_sha_after": c_hb2, "authored_added": 55, "authored_deleted": 12, "wave_label": "Wave 1"},
        {"handoff_id": "ho-wt-inw", "claimed_by_conversation_id": "sess-wt-01", "claimed_workspace_path": str(wt_path), "default_branch": "feat/local-lane", "status": "IN_WORK", "authored_added": 24, "authored_deleted": 6, "wave_label": "Wave 2"},
    ]

    topo = git_topo.scan_repo_topology(repo)
    attr_topo = git_attr.attribute_commits_three_tier(topo, repo, ledger_ctx=ledger_ctx, handoffs=handoffs, brain_dir=cfg.AGY_BRAIN_DIR)
    by_sha = {c["sha"]: c["attribution"] for c in attr_topo["commits"]}

    assert by_sha[c_ret]["tier"] == 1 and by_sha[c_ret]["source"] == "retired_sha" and by_sha[c_ret]["conversation_id"] == "sess-retired-01"
    assert by_sha[c_hb1]["tier"] == 1 and by_sha[c_hb1]["source"] == "handoff_bounds" and by_sha[c_hb1]["handoff_id"] == "ho-bounds-01"
    assert by_sha[c_hb2]["tier"] == 1 and by_sha[c_hb2]["source"] == "handoff_bounds"
    assert by_sha[c_wt]["tier"] == 1 and by_sha[c_wt]["source"] == "active_worktree" and by_sha[c_wt]["conversation_id"] == "sess-wt-01"
    assert by_sha[c_t2_local] == {**by_sha[c_t2_local], "tier": 2, "source": "git_trailers", "actor_type": "local_agent", "is_local": True, "conversation_id": "sess-t2-local"}
    assert by_sha[c_t2_remote] == {**by_sha[c_t2_remote], "tier": 2, "source": "git_trailers", "actor_type": "collaborator_agent", "is_local": False, "conversation_id": "sess-remote-peer"}
    assert by_sha[c_t3]["tier"] == 3 and by_sha[c_t3]["source"] == "git_author" and by_sha[c_t3]["actor_type"] == "human"
    assert by_sha[c_t3]["author"]["name"] == "Ada Lovelace" and by_sha[c_t3]["author"]["initials"] == "AL"

    wt_tip = next(n for n in attr_topo["uncommitted_nodes"] if n["branch"] == "feat/local-lane")
    assert wt_tip["attribution"]["tier"] == 1 and wt_tip["attribution"]["status"] == "IN_WORK"

    rollups = git_attr.build_branch_session_rollups(topo, repo, ledger_ctx=ledger_ctx, handoffs=handoffs, brain_dir=cfg.AGY_BRAIN_DIR)
    assert by_sha[c0]["tier"] == 3
    assert rollups["tier_counts"] == {"tier_1": 4, "tier_2": 2, "tier_3": 2}
    assert rollups["unattributed_commits"] == 2
    collab_by_name = {c["name"]: c for c in rollups["collaborators"]}
    assert collab_by_name["Ada Lovelace"]["initials"] == "AL" and collab_by_name["Agent Zero"]["initials"] == "AZ"

    br_by_name = {b["name"]: b for b in rollups["branches"]}
    dev_sess = {s["conversation_id"]: s for s in br_by_name["develop"]["sessions"]}
    hb_s = dev_sess["sess-hb-01"]
    assert hb_s["steps"] == 600 and hb_s["tool_calls"] == 45 and hb_s["tokens"] == 10000
    assert hb_s["cache_hit_pct"] == 80.0 and hb_s["dominant_model"] == "neon"
    assert hb_s["context_budget"] == {"steps": 600, "rollover_seam_steps": 700, "budget_pct": 85.7, "at_risk": True, "health": "warning"}
    assert hb_s["quota_pool_split"] == {"google_pct": 60.0, "partner_pct": 30.0, "api_pct": 10.0}
    assert round(sum(hb_s["quota_pool_split"].values()), 1) == 100.0
    assert hb_s["authored_added"] == 55 and hb_s["authored_deleted"] == 12
    assert dev_sess["sess-retired-01"]["status"] == "RETIRED"
    assert dev_sess["sess-t2-local"]["context_budget"]["health"] == "healthy"

    wt_br = br_by_name["feat/local-lane"]
    assert wt_br["sessions"][0]["authored_added"] == 24 and wt_br["sessions"][0]["authored_deleted"] == 6
    assert wt_br["effort"]["status"] == "IN_WORK"
    assert wt_br["effort"]["context_budget"]["health"] == "rollover_due"
    assert wt_br["effort"]["authored_added"] == 25 and wt_br["effort"]["authored_deleted"] == 6
    assert round(sum(wt_br["effort"]["quota_pool_split"].values()), 1) == 100.0


def test_project_rollups_scope_latency_and_boot_size(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify hierarchy git_summary/git_rollup enrichment, <50ms warm project scope, and <8192B boot payload."""
    built = _build_topology_repo(tmp_path)
    repo_root = built["repo_root"]
    (repo_root / "dirty.txt").write_text("dirty\n", encoding="utf-8")

    projects_map: dict[str, dict[str, Any]] = {}
    root_sess_stats: dict[str, dict[str, Any]] = {}
    db_convs: dict[str, dict[str, Any]] = {}
    conv_cache: dict[str, dict[str, Any]] = {}
    for i in range(11):
        pid, cid = f"proj-{i}", f"sess-{i:02d}"
        ws = str(repo_root) if i == 0 else str(tmp_path / "workspace" / "projects" / f"extra-{i}")
        Path(ws).mkdir(parents=True, exist_ok=True)
        projects_map[pid] = {"project_id": pid, "name": f"Project {i}", "workspace_paths": [ws]}
        st = 120 - i
        root_sess_stats[cid] = {
            "win_steps": st, "win_tokens": st * 100, "win_cost_micros": 1000,
            "s1_steps": {"2026-12-12T10": st}, "s1_toks": {"2026-12-12T10": st * 100}, "s1_cost": {"2026-12-12T10": 1000},
            "sub_runs": 0, "win_tools": 4,
        }
        db_convs[cid] = {"project_id": pid, "workspace": ws, "title": f"Session {i}", "status": "IDLE", "last_modified": "2026-12-12T10:00:00Z", "step_count": st}
        conv_cache[cid] = {"day_steps": {"2026-12-12": st}, "day_cost_micros": {"2026-12-12": 1000}}

    idle_ws = tmp_path / "workspace" / "projects" / "idle-ws"
    idle_ws.mkdir(parents=True, exist_ok=True)
    projects_map["proj-idle"] = {"project_id": "proj-idle", "name": "Idle Project", "workspace_paths": [str(idle_ws)]}
    tree_bundle = {"projects": [{"project_id": "proj-idle", "project_name": "Idle Project", "workspaces": [str(idle_ws)], "sessions": [
        {"conversation_id": "sess-idle", "project_id": "proj-idle", "project_name": "Idle Project", "workspace_path": str(idle_ws), "title": "Idle Chat", "status": "IDLE", "step_count": 5, "last_updated": "2026-12-12T08:00:00Z", "last_updated_ts": 1797062400.0},
    ]}]}

    series = stats_series.build_series_and_project_hierarchy(
        period_key="current_month", trimmed_days=["2026-12-12"], today_iso="2026-12-12", now_hour=12,
        s1_tot_steps={"2026-12-12T10": 1200}, s1_tot_toks={"2026-12-12T10": 120000},
        s1_mod_steps={"hydrogen": {"2026-12-12T10": 1200}}, s1_mod_toks={"hydrogen": {"2026-12-12T10": 120000}},
        s1_sub_steps={}, s1_sub_toks={}, s1_ws_steps={}, all_ws_list=[], subagent_list=[],
        root_sess_stats=root_sess_stats, db_convs=db_convs, projects_map=projects_map, tree_bundle=tree_bundle,
        bg_dir=cfg.AGY_BG_DIR, brain_dir=cfg.AGY_BRAIN_DIR,
    )
    hier = series["project_hierarchy"]
    assert len(hier["top_projects"]) == 10
    assert all(isinstance(p.get("git_summary"), dict) for p in hier["top_projects"])
    assert hier["top_projects"][0]["git_summary"]["available"] is True
    assert hier["top_projects"][0]["git_summary"]["dirty_count"] >= 1
    assert isinstance(hier["other_projects"], dict) and isinstance(hier["other_projects"].get("git_summary"), dict)
    assert all(isinstance(p.get("git_summary"), dict) for p in hier["other_projects"]["projects"])
    assert len(hier["idle_projects"]) == 1 and isinstance(hier["idle_projects"][0].get("git_summary"), dict)
    assert hier["git_rollup"]["available"] is True and hier["git_rollup"]["repo_count"] >= 1

    fleet_idx = project_stats.build_fleet_project_index(conv_cache, db_convs, {}, projects_map, tree_bundle, "2026-12-01", "2026-12-12", bg_dir=cfg.AGY_BG_DIR, brain_dir=cfg.AGY_BRAIN_DIR)
    p0_meta = fleet_idx["proj_meta"]["proj-0"]
    assert p0_meta["git_summary"]["available"] is True

    # Warm code health & git summary cache, then assert <50ms warm latency
    project_stats.build_project_scope_payload("proj-0", p0_meta, fleet_idx, hier["top_projects"][0], 120, 12000, 1, bg_dir=cfg.AGY_BG_DIR, brain_dir=cfg.AGY_BRAIN_DIR)
    t0 = time.perf_counter()
    scope = project_stats.build_project_scope_payload("proj-0", p0_meta, fleet_idx, hier["top_projects"][0], 120, 12000, 1, bg_dir=cfg.AGY_BG_DIR, brain_dir=cfg.AGY_BRAIN_DIR)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert scope["git_summary"]["available"] is True
    assert elapsed_ms < 50.0

    (cfg.AGY_BG_DIR / "github_release_cache.json").write_text(json.dumps({"opt_out": True}), encoding="utf-8")
    monkeypatch.setattr(web_boot, "read_pulse_web_summary", lambda *a, **k: {"ok": False, "drifted_models": ["m" * 200] * 30})
    warm_bundle = {
        "kpis": {"window_steps": 1200, "window_tokens": 120000, "window_cost_usd": 1.25, "total_conversations": 12, "active_days": 1},
        "error_summary": {"total_errors": 0, "by_category": [], "canceled_interrupted": {"total": 0}},
        "quota_and_pools": {"active_mainchat_model": {"model_key": "hydrogen", "label": "Gemini 4 Hydrogen"}},
        "code_health": {"version": {"installed_version": "5.4.0", "latest_version": "5.4.0", "behind_by": 0, "update_available": False, "opt_out": True, "notes_source": "test", "release_notes": ("Release line\n" * 600), "contributors": [{"login": "a"}, {"login": "b"}]}},
    }
    boot = web_boot.build_boot_summary_payload(data_dir=cfg.AGY_DATA_DIR, bg_dir=cfg.AGY_BG_DIR, warm_bundle=warm_bundle)
    assert boot["ok"] is True
    assert len(json.dumps(boot, separators=(",", ":")).encode("utf-8")) < 8192


def test_v540_p1_topology_and_attribution_hardening(tmp_path: Path) -> None:
    """Verify P1 guards: symlink/outside gitdir/commondir, unknown worktree_id, nested rollups, empty before SHA, and repo-scoped worktree sessions."""
    built = _build_topology_repo(tmp_path)
    repo_root, wt_path = built["repo_root"], built["wt_path"]
    outside_git = tmp_path / "outside_git"
    outside_git.mkdir(parents=True, exist_ok=True)
    bad_gitfile_repo = tmp_path / "workspace" / "projects" / "bad-gitdir"
    bad_gitfile_repo.mkdir(parents=True, exist_ok=True)
    (bad_gitfile_repo / ".git").write_text(f"gitdir: {outside_git}\n", encoding="utf-8")
    assert git_topo.summarize_project_git_cached([str(bad_gitfile_repo)])["available"] is False

    # Symlinked commondir inside linked worktree gitdir must make _is_worktree_accessible False
    wt_git_ptr = (wt_path / ".git").read_text(encoding="utf-8").split(":", 1)[1].strip()
    wt_git_dir = Path(wt_git_ptr) if Path(wt_git_ptr).is_absolute() else (wt_path / wt_git_ptr)
    cm_file = wt_git_dir / "commondir"
    orig_cm = cm_file.read_text(encoding="utf-8")
    cm_file.unlink()
    cm_file.symlink_to(outside_git)
    try:
        assert git_topo._is_worktree_accessible(wt_path) is False
    finally:
        cm_file.unlink()
        cm_file.write_text(orig_cm, encoding="utf-8")

    with pytest.raises(ValueError, match="Unknown worktree_id"):
        git_topo.scan_repo_topology(repo_root, worktree_id="wt_nonexistent")

    merged = git_topo.merge_git_summaries([
        {"available": True, "repo_count": 3, "dirty_repo_count": 2, "dirty_count": 5, "branch_count": 6},
        {"available": True, "dirty_count": 0, "branch_count": 2},
    ])
    assert merged["repo_count"] == 4 and merged["dirty_repo_count"] == 2 and merged["dirty_count"] == 5 and merged["branch_count"] == 8

    # Empty head_sha_before must only attribute c_target, never walk ancestor commits; cross-repo develop session must not hijack repo_root
    attr_repo = tmp_path / "workspace" / "projects" / "scope-attr"
    attr_repo.mkdir(parents=True, exist_ok=True)
    _git(attr_repo, "init", "-b", "develop")
    c_old = _commit_file(attr_repo, "a.py", "a=1\n", "Old commit", "2026-12-12T08:00:00+0000")
    c_new = _commit_file(attr_repo, "b.py", "b=2\n", "New commit", "2026-12-12T08:05:00+0000")
    handoffs = [{"handoff_id": "ho-empty-before", "claimed_by_conversation_id": "sess-only-new", "claimed_workspace_path": str(attr_repo), "head_sha_before": "", "head_sha_after": c_new}]
    other_repo = str(tmp_path / "workspace" / "projects" / "other-unrelated-repo")
    lctx = {"conv_cache": {"sess-only-new": {"day_steps": {"2026-12-12": 10}}, "sess-other": {"day_steps": {"2026-12-12": 50}}}, "tree_bundle": {"projects": [{"project_id": "other", "sessions": [{"conversation_id": "sess-other", "workspace_path": other_repo, "branch": "develop", "is_running": True}]}]}, "db_convs": {}, "cost_ledger": {}}
    _git(attr_repo, "config", "user.name", "Ada Lovelace")
    res_topo = git_topo.scan_repo_topology(attr_repo)
    (attr_repo / "dirty.py").write_text("d=1\n", encoding="utf-8")
    res_attr = git_attr.attribute_commits_three_tier({**res_topo, "uncommitted_nodes": [{**res_topo["uncommitted_nodes"][0], "is_dirty": True}]}, attr_repo, ledger_ctx=lctx, handoffs=handoffs, brain_dir=cfg.AGY_BRAIN_DIR)
    by_s = {c["sha"]: c["attribution"] for c in res_attr["commits"]}
    assert by_s[c_new]["tier"] == 1 and by_s[c_new]["conversation_id"] == "sess-only-new"
    assert by_s[c_old]["tier"] == 3 and by_s[c_old]["source"] == "git_author"
    assert res_attr["uncommitted_nodes"][0]["attribution"]["conversation_id"] != "sess-other"
    assert res_attr["uncommitted_nodes"][0]["attribution"]["author"]["initials"] == "AL"
    add_n, del_n, fc_n = git_topo._sum_numstat_lines("12\t3\tsrc/app.py\n9500\t1200\tweb/v9/dist/{a.min.js => b.min.js}\n4200\t0\tsearch-index.json\n")
    assert (add_n, del_n, fc_n) == (12, 3, 3)
    ws_p, ws_m = git_topo.resolve_safe_git_repo("ws:scope-attr")
    assert ws_p == attr_repo.resolve() and ws_m["repo_id"] == "ws:scope-attr"
    second_repo = tmp_path / "workspace" / "projects" / "scope-attr-2"
    second_repo.mkdir(parents=True, exist_ok=True); _git(second_repo, "init", "-b", "main"); _commit_file(second_repo, "m.py", "m=1\n", "Init", "2026-12-12T08:00:00+0000")
    pmap = {"m1": {"name": "Multi", "workspace_paths": [str(attr_repo), str(second_repo)]}}
    m_repos = [r for r in git_topo.discover_registered_repos(projects_map=pmap, groups={}, include_summaries=False) if r["project_id"] == "m1"]
    assert {r["repo_id"] for r in m_repos} == {"m1::scope-attr", "m1::scope-attr-2"}
    assert git_topo.resolve_safe_git_repo("m1::scope-attr-2", projects_map=pmap, groups={})[0] == second_repo.resolve()


def test_v540_fix6_local_refs_head_resolution_and_is_registered(tmp_path: Path) -> None:
    """Verify unborn symref HEAD fallback to local refs, genuine empty repo unborn=True, and is_registered flag."""
    proj_dir = tmp_path / "workspace" / "projects"
    reg_repo = proj_dir / "reg-symref"
    reg_repo.mkdir(parents=True, exist_ok=True)
    _git(reg_repo, "init", "-b", "develop")
    c_dev = _commit_file(reg_repo, "app.py", "x = 1\n", "Develop commit", "2026-12-12T08:00:00+0000")
    _git(reg_repo, "symbolic-ref", "HEAD", "refs/heads/unborn-main")
    summ = git_topo.summarize_project_git_cached([str(reg_repo)])
    assert summ["available"] is True
    assert summ["unborn"] is False
    assert summ["head_sha"] == c_dev
    assert summ["short_sha"] == c_dev[:7]

    empty_repo = proj_dir / "empty-unborn"
    empty_repo.mkdir(parents=True, exist_ok=True)
    _git(empty_repo, "init", "-b", "main")
    empty_summ = git_topo.summarize_project_git_cached([str(empty_repo)])
    assert empty_summ["available"] is True
    assert empty_summ["unborn"] is True
    assert empty_summ["short_sha"] == ""

    pmap = {"reg-proj": {"name": "Reg Symref", "workspace_paths": [str(reg_repo)]}}
    by_id = {r["repo_id"]: r for r in git_topo.discover_registered_repos(projects_map=pmap, groups={}, include_summaries=False)}
    assert by_id["reg-proj"]["is_registered"] is True
    assert by_id["ws:empty-unborn"]["is_registered"] is False


def test_v540_discover_registered_repos_is_registered_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify discover_registered_repos sets is_registered across registered, ws:* pillar, and src_root paths."""
    proj_dir = tmp_path / "workspace" / "projects"
    reg_repo = proj_dir / "reg-primary"
    pillar_repo = proj_dir / "pillar-unreg"
    reg_parent = tmp_path / "reg-parent-root"
    nested_src = reg_parent / "nested-src"
    unreg_src = tmp_path / "src-unreg"
    for repo, branch in ((reg_repo, "main"), (pillar_repo, "main"), (nested_src, "develop"), (unreg_src, "main")):
        repo.mkdir(parents=True, exist_ok=True)
        _git(repo, "init", "-b", branch)
        _commit_file(repo, "README.md", f"# {repo.name}\n", f"Init {repo.name}", "2026-12-12T08:00:00+0000")

    pmap = {
        "reg-primary": {"name": "Reg Primary", "workspace_paths": [str(reg_repo)]},
        "reg-parent": {"name": "Reg Parent", "workspace_paths": [str(reg_parent)]},
    }
    monkeypatch.setattr(git_topo, "resolve_source_repo_root", lambda *_a, **_kw: nested_src)
    by_reg_src = {r["repo_id"]: r for r in git_topo.discover_registered_repos(projects_map=pmap, groups={}, include_summaries=False)}
    assert by_reg_src["reg-primary"]["is_registered"] is True
    assert by_reg_src["reg-parent"]["is_registered"] is True
    assert by_reg_src["ws:pillar-unreg"]["is_registered"] is False

    monkeypatch.setattr(git_topo, "resolve_source_repo_root", lambda *_a, **_kw: unreg_src)
    by_unreg_src = {r["repo_id"]: r for r in git_topo.discover_registered_repos(projects_map=pmap, groups={}, include_summaries=False)}
    assert by_unreg_src["reg-primary"]["is_registered"] is True
    assert by_unreg_src["ws:pillar-unreg"]["is_registered"] is False
    assert by_unreg_src["ws:src-unreg"]["is_registered"] is False


def test_v540_unsessioned_dirty_registered_repo_rollup_and_boot_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify un-sessioned dirty registered repos enter git_rollup, persist 0o600 cache, and load non-blockingly in web_boot."""
    proj_dir = tmp_path / "workspace" / "projects"
    clean_repo = proj_dir / "reg-clean"
    idle_dirty_repo = proj_dir / "reg-idle-dirty"
    for repo in (clean_repo, idle_dirty_repo):
        repo.mkdir(parents=True, exist_ok=True)
        _git(repo, "init", "-b", "main")
        _commit_file(repo, "README.md", f"# {repo.name}\n", f"Init {repo.name}", "2026-12-12T08:00:00+0000")
    (idle_dirty_repo / "uncommitted.py").write_text("dirty = True\n", encoding="utf-8")

    projects_map = {
        "proj-clean": {"project_id": "proj-clean", "name": "Clean Repo", "workspace_paths": [str(clean_repo)]},
        "proj-idle-dirty": {"project_id": "proj-idle-dirty", "name": "Idle Dirty Repo", "workspace_paths": [str(idle_dirty_repo)]},
    }
    root_sess_stats = {
        "sess-clean": {
            "win_steps": 40, "win_tokens": 4000, "win_cost_micros": 500,
            "s1_steps": {"2026-12-12T10": 40}, "s1_toks": {"2026-12-12T10": 4000}, "s1_cost": {"2026-12-12T10": 500},
            "sub_runs": 0, "win_tools": 2,
        },
    }
    db_convs = {
        "sess-clean": {"project_id": "proj-clean", "workspace": str(clean_repo), "title": "Clean Session", "status": "IDLE", "last_modified": "2026-12-12T10:00:00Z", "step_count": 40},
    }
    tree_bundle = {"projects": [{"project_id": "proj-clean", "project_name": "Clean Repo", "workspaces": [str(clean_repo)], "sessions": []}]}

    series = stats_series.build_series_and_project_hierarchy(
        period_key="current_month", trimmed_days=["2026-12-12"], today_iso="2026-12-12", now_hour=12,
        s1_tot_steps={"2026-12-12T10": 40}, s1_tot_toks={"2026-12-12T10": 4000},
        s1_mod_steps={"hydrogen": {"2026-12-12T10": 40}}, s1_mod_toks={"hydrogen": {"2026-12-12T10": 4000}},
        s1_sub_steps={}, s1_sub_toks={}, s1_ws_steps={}, all_ws_list=[], subagent_list=[],
        root_sess_stats=root_sess_stats, db_convs=db_convs, projects_map=projects_map, tree_bundle=tree_bundle,
        bg_dir=cfg.AGY_BG_DIR, brain_dir=cfg.AGY_BRAIN_DIR,
    )
    rollup = series["project_hierarchy"]["git_rollup"]
    assert rollup["available"] is True
    assert rollup["registered_repo_count"] == 2
    assert rollup["dirty_repo_count"] == 1
    assert rollup["active_repo_count"] == 1
    assert rollup["dirty_count"] >= 1

    cache_path = cfg.AGY_BG_DIR / "git_registered_rollup_cache.json"
    assert cache_path.is_file()
    assert (cache_path.stat().st_mode & 0o777) == 0o600
    cached = json.loads(cache_path.read_text(encoding="utf-8"))
    assert cached["dirty_repo_count"] == 1 and cached["active_repo_count"] == 1

    (cfg.AGY_BG_DIR / "github_release_cache.json").write_text(json.dumps({"opt_out": True}), encoding="utf-8")
    monkeypatch.setattr(web_boot, "read_pulse_web_summary", lambda *a, **k: {"ok": False, "drifted_models": []})
    boot = web_boot.build_boot_summary_payload(data_dir=cfg.AGY_DATA_DIR, bg_dir=cfg.AGY_BG_DIR, warm_bundle={})
    assert boot["ok"] is True
    assert boot["git_rollup"]["available"] is True
    assert boot["git_rollup"]["active_repo_count"] == 1
    assert boot["git_rollup"]["dirty_repo_count"] == 1
    assert len(json.dumps(boot, separators=(",", ":")).encode("utf-8")) < 8192


