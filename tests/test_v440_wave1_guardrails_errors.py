"""tests/test_v440_wave1_guardrails_errors.py — Wave 1 Guardrails, Emoji Launch Card, Praxis Guards, Skills & Error Backend."""
from __future__ import annotations

import ast
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import urllib.error

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from agy_nexus import (  # noqa: E402
    cloud_review as cr,
    config as cfg,
    error_telemetry as et,
    gemini_budget as gb,
    handoff as handoff_mod,
    handoff_queue as hq,
    model_pricing as mp,
    retirement as ret_mod,
    routing as routing_mod,
    session_leases,
    session_tree as stree,
    stats as stats_mod,
    tools_praxis as tp,
)
from agy_nexus.run_advisor import build_ready_to_run_chips, build_recommended_setup  # noqa: E402
from agy_nexus.telemetry_scanner import DISPLAY_TZ  # noqa: E402
from host_bridge import agy_host_bridge as hb  # noqa: E402


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False)


def _init_repo(repo_dir: Path, *, with_workflows: bool = True) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    _git(repo_dir, "init", "-b", "develop")
    _git(repo_dir, "config", "user.email", "ci@example.com")
    _git(repo_dir, "config", "user.name", "CI")
    if with_workflows:
        docs = repo_dir / "docs"
        docs.mkdir(exist_ok=True)
        (docs / "WORKFLOWS.md").write_text("# Workflows\n\n## Workflow 1: WF-01 — Core\n", encoding="utf-8")
    (repo_dir / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-m", "init")


def test_wave1_launch_card_clean_seam_worktrees_and_three_buttons() -> None:
    q = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 80.0}}, "claude": {"bucket_weekly": {"remaining_pct": 92.0}}}}
    c_220 = build_recommended_setup("plan", "repo-01", quota_info=q, wave_label="Wave 1", title="Guardrails", session_steps=220, has_uncommitted_work=False, open_task_items=0)
    assert c_220["recommended_setup"]["session_recommendation"] == "Open a New IDE Chat"
    assert c_220["recommended_setup"]["worktree_recommendation"] == "Keep Worktree OFF"
    assert len(c_220["launch_card"].splitlines()) == 4
    assert "**Session & Branch:** Open a New IDE Chat · Keep Worktree OFF · `develop`" in c_220["launch_card"]
    assert "**Model & Mode:** Gemini 4 Carbon · Plan · hydrogen-surgeon" in c_220["launch_card"]
    assert "**Prompt:** `Run handoff repo-01`" in c_220["launch_card"]
    assert not re.search(r"\([^)]*`[^)]*\)", c_220["launch_card"])

    s_250 = build_recommended_setup("fast", "repo-02", quota_info=q, session_steps=250)
    assert s_250["recommended_setup"]["session_recommendation"] == "Stay in Current Tab"
    s_300 = build_recommended_setup("fast", "repo-03", quota_info=q, session_steps=300)
    assert s_300["recommended_setup"]["session_recommendation"] == "Open a New IDE Chat"
    dirty = build_recommended_setup("plan", "repo-04", quota_info=q, session_steps=450, has_uncommitted_work=True)
    assert dirty["recommended_setup"]["session_recommendation"] == "Stay in Current Tab"

    wt_par = build_recommended_setup("plan", "repo-05", quota_info=q, parallel_writer_active=True)
    assert wt_par["recommended_setup"]["worktree_recommendation"] == "New Worktree ON"
    wt_side = build_recommended_setup("plan", "repo-06", quota_info=q, branch="feat/side", unmerged_side_branch=True)
    assert wt_side["recommended_setup"]["worktree_recommendation"] == "Existing Worktree"

    chips = build_ready_to_run_chips("repo", "cid-1", "repo-07", "plan", "big_build", False, False)
    assert [c[0] for c in chips] == ["Check In After IDE Run", "Remote Launch (Uses Gemini Pool)", "Lock Nexus Server Deadbolt"]
    assert all(len(c[0]) <= 36 for c in chips)
    assert "RESUME_STAGED:repo-07" in chips[1][1] and "Agy Launcher" in chips[1][1] and "headlessly" not in chips[1][1].lower()

    chips_api = build_ready_to_run_chips("repo", "cid-1", "repo-08", "fast", "small_fix", True, True)
    assert [c[0] for c in chips_api] == ["Check In After IDE Run", "Remote Launch (Uses Gemini API)", "Lock Nexus Server Deadbolt"]
    assert "Start Background API Run" in chips_api[1][1]


def test_wave1_retire_on_create_new_and_praxis_guards_and_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws_root = tmp_path / "ws"
    repo = ws_root / "projects" / "demo-wave"
    _init_repo(repo)
    bg_dir, brain_dir, cfg_dir, db_file = tmp_path / "bg", tmp_path / "brain", tmp_path / "cfg", tmp_path / "state.vscdb"
    for d in (bg_dir, brain_dir, cfg_dir / "projects"):
        d.mkdir(parents=True)

    prior_cid = "11111111-2222-4333-8444-555566667777"
    claim_cid = "22222222-2222-4333-8444-555566667777"
    (brain_dir / prior_cid / "scratch").mkdir(parents=True)
    (brain_dir / prior_cid / "task.md").write_text("- [x] Done\n", encoding="utf-8")
    (brain_dir / claim_cid / "scratch").mkdir(parents=True)

    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, preview TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT)")
    con.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (prior_cid, "Old Wave", "", "", "CASCADE_RUN_STATUS_IDLE", 180, "2026-11-28T10:00:00Z", 0, 0, json.dumps([f"file://{repo}"]), ""))
    con.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (claim_cid, "Long Tab", "", "", "CASCADE_RUN_STATUS_IDLE", 315, "2026-11-29T10:00:00Z", 0, 0, json.dumps([f"file://{repo}"]), ""))
    con.commit()
    con.close()

    for attr, val in (("AGY_BRAIN_DIR", brain_dir), ("AGY_BG_DIR", bg_dir), ("AGY_DB_FILE", db_file), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_DATA_DIR", tmp_path), ("AGY_WORKSPACE_DIR", ws_root), ("AGY_PROJECTS_DIR", ws_root / "projects"), ("AGY_GITLAB_DIR", ws_root / "projects")):
        for mod in (cfg, handoff_mod, routing_mod, stree):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)

    tok = session_leases.issue_session_lease(
        bg_dir,
        project_id="demo-wave",
        project_name="demo-wave",
        session_id=prior_cid,
        scope="read_handoff",
    )["token"]
    monkeypatch.setattr("agy_nexus.telemetry_scanner.get_live_quota_and_pool_status", lambda *a, **k: {"pools": {"google": {"bucket_weekly": {"remaining_pct": 85.0}}, "claude": {"bucket_weekly": {"remaining_pct": 70.0}}}})

    res = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="# User Goal\nDeliver Wave 2.\n\n# Workflow & Why It Matters\nEnsure clean WF-01 continuity.",
        workspace_path=str(repo),
        create_new_session=True,
        retire_session=True,
        session_identifier=prior_cid,
        wave_label="Wave 2 of 2",
        workflow_ids="WF-01",
        workflow_delta="update_existing",
        user_terms="Run Advisor, Wave",
        lease_token=tok,
    ))
    assert res["ok"] is True and res["wave_label"] == "Wave 2 of 2"
    assert res["retired_prior_session"] == prior_cid and not res.get("retire_after_closeout")
    assert ret_mod.is_session_retired(prior_cid, brain_dir)

    tree = stree.build_project_session_tree(bg_dir=bg_dir)
    assert "[Wave 2 of 2]" in tree["ascii_tree"]

    # Create linked git worktree behind develop to trigger both claim warnings
    wt_dir = tmp_path / "wt-old"
    _git(repo, "worktree", "add", "-b", "side/old", str(wt_dir), "HEAD")
    (repo / "extra.py").write_text("y = 2\n", encoding="utf-8")
    _git(repo, "add", "extra.py")
    _git(repo, "commit", "-m", "advance develop")

    claimed = json.loads(tp.praxis_claim_handoff(handoff_id=res["handoff_id"], workspace=str(wt_dir), conversation_id=claim_cid, force=True))
    assert claimed["ok"] is True
    assert "SESSION_SEAM_WARNING" in claimed.get("session_seam_warning", "")
    assert "STALE_WORKTREE_WARNING" in claimed.get("stale_worktree_warning", "")

    # Update docs/WORKFLOWS.md before completing
    (repo / "docs" / "WORKFLOWS.md").write_text("# Workflows\n\n## Workflow 1: WF-01 — Updated\n", encoding="utf-8")
    done = json.loads(tp.praxis_update_handoff(handoff_id=res["handoff_id"], status="COMPLETED", conversation_id=claim_cid))
    assert done["ok"] is True and "🏁 Wave Complete" in done["receipt_text"] and "👉 Next Up" in done["receipt_text"]
    assert "New IDE Chat (Environment: Local)" in done["receipt_text"]

    # force=False blocks IN_WORK -> SUPERSEDED; force=True allows it
    tk2 = hq.record_handoff_ticket(bg_dir, full_markdown="# T2\nBody", chars_written=12, repo_slug="demo-wave", title="T2", initial_status="IN_WORK")
    assert hq.mark_ticket_status(bg_dir, tk2["handoff_id"], "SUPERSEDED", force=False) is None
    assert hq.mark_ticket_status(bg_dir, tk2["handoff_id"], "SUPERSEDED", force=True)["status"] == "SUPERSEDED"


def test_wave1_error_telemetry_prev_windows_sunset_and_cloud_filter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, brain_dir, cfg_dir, db_file = tmp_path / "d", tmp_path / "brain", tmp_path / "cfg", tmp_path / "db.sqlite"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    for d in (data_dir, brain_dir, bg_dir, cfg_dir / "projects"):
        d.mkdir(parents=True)
    now = datetime.now(DISPLAY_TZ)
    ts_2h = (now - timedelta(hours=2)).isoformat()
    ts_7h = (now - timedelta(hours=7)).isoformat()
    ts_9d = (now - timedelta(days=9)).isoformat()

    c_err = "33333333-1111-4111-8111-111111111111"
    c_prev5 = "44444444-1111-4111-8111-111111111111"
    c_kill = "55555555-1111-4111-8111-111111111111"
    (brain_dir / c_err / ".system_generated" / "logs").mkdir(parents=True)
    (brain_dir / c_prev5 / ".system_generated" / "logs").mkdir(parents=True)
    (brain_dir / c_err / ".system_generated" / "logs" / "transcript.jsonl").write_text("\n".join((
        json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE", "created_at": ts_2h, "content": "Go"}),
        json.dumps({"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "model": "claude-sonnet-5-5-medium", "created_at": ts_2h, "content": "working"}),
        json.dumps({"step_index": 2, "source": "SYSTEM", "type": "ERROR", "status": "ERROR", "model": "gemini-4-carbon", "created_at": ts_2h, "content": "HTTP 503 service unavailable"}),
        json.dumps({"step_index": 3, "source": "SYSTEM", "type": "ERROR_MESSAGE", "status": "DONE", "model": "gemini-4-hydrogen", "created_at": ts_9d, "content": "maximum context length exceeded"}),
        json.dumps({"step_index": 4, "source": "SYSTEM", "type": "ERROR_MESSAGE", "status": "DONE", "model": "gemini-4-carbon", "created_at": ts_2h, "content": "The stream was interrupted by upstream"}),
        json.dumps({"step_index": 5, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "model": "gemini-4-carbon", "created_at": ts_2h, "content": "Discussed context length handling without error"}),
    )) + "\n", encoding="utf-8")
    (brain_dir / c_prev5 / ".system_generated" / "logs" / "transcript.jsonl").write_text("\n".join((
        json.dumps({"step_index": 0, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "model": "gemini-4-neon-medium", "created_at": ts_7h, "content": "prev5"}),
        json.dumps({"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "model": "gemini-4-hydrogen", "created_at": ts_9d, "content": "prev7"}),
    )) + "\n", encoding="utf-8")

    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, preview TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT)")
    con.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (c_err, "ErrRun", "", "ws:p1", "CASCADE_RUN_STATUS_IDLE", 6, ts_2h, 0, 0, json.dumps(["file:///home/dev/projects/p1"]), ""))
    con.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (c_kill, "KillRun", "", "ws:p1", "CASCADE_RUN_STATUS_IDLE", 1, ts_2h, 0, 1, json.dumps(["file:///home/dev/projects/p1"]), ""))
    con.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (c_prev5, "PrevRun", "", "ws:p1", "CASCADE_RUN_STATUS_IDLE", 2, ts_7h, 0, 0, json.dumps(["file:///home/dev/projects/p1"]), ""))
    con.commit()
    con.close()

    # Wire live loggers: budget_low, cloud_review API_ERROR, and agy_host_bridge failure
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-present")
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    gb.set_limits({"5h": 0.5, "7d": 2.0, "28d": 10.0})
    assert gb.acquire_start_gate()["status"] == "BUDGET_LOW"

    monkeypatch.setattr(hb, "AGY_DATA_DIR", data_dir)
    gb.set_limits({"5h": 5.0, "7d": 20.0, "28d": 70.0})
    ws_pillar = tmp_path / "ws_pillars"
    ws_fake = ws_pillar / "repo_cr"
    _init_repo(ws_fake)
    (ws_fake / "app.py").write_text("x = 2\n", encoding="utf-8")
    monkeypatch.setattr(cfg, "get_workspace_pillar_roots", lambda: [ws_pillar])
    monkeypatch.setattr(cr, "_post_generate", lambda *_a, **_k: (_ for _ in ()).throw(urllib.error.HTTPError("https://x", 429, "Too Many", {}, None)))
    assert json.loads(cr.run_cloud_review(workspace=str(ws_fake)))["status"] == "API_ERROR"
    hb.handle_agentapi_request({"action": "ensure-project", "workspace_path": "/etc/shadow"})

    bundle = stats_mod.build_nexus_stats_bundle(
        data_dir=data_dir, brain_dir=brain_dir, db_file=db_file, config_dir=cfg_dir, bg_dir=bg_dir,
        period="last_90d", include_ascii=False, compact_sessions=True,
    )
    es = bundle["error_summary"]
    assert es["total_errors"] >= 6
    cats = {r["key"]: r for r in es["by_category"]}
    assert set(cats) == set(et.CATEGORY_KEYS)
    assert cats["rate_limit_429"]["count"] >= 1
    assert cats["provider_overload_5xx"]["count"] >= 1
    assert cats["timeout_stream_drop"]["count"] >= 1
    assert cats["context_token_limit"]["count"] == 1
    assert cats["auth_budget_offline"]["count"] >= 2
    assert "api_code_review" in cats["rate_limit_429"]["sources"]
    assert {"gemini_api_budget", "agy_launcher"} <= set(cats["auth_budget_offline"]["sources"])
    assert "ide_transcript" in cats["timeout_stream_drop"]["sources"]
    assert "ide_session" not in cats["timeout_stream_drop"]["sources"]
    assert es["canceled_interrupted"]["stop_or_abort"] >= 1
    assert cats["rate_limit_429"]["last_seen_ts"] is not None

    m_rows = {r["model_key"]: r for r in bundle["model_usage_vs_target"]}
    assert "argon" not in m_rows and "flash_3_8" not in m_rows and "gpt_oss_120b" not in m_rows
    assert m_rows["neon"]["prev_5h"]["steps"] == 1
    assert m_rows["hydrogen"]["prev_7d"]["steps"] == 2
    assert "error_count" in m_rows["carbon"] and "error_rate_pct" in m_rows["carbon"]

    # Pool split 90/10 and 75/25 preserved while unknown barcodes fall back to hydrogen
    assert mp.get_pool_target_split("ultra-20x")["label"] == "90/10"
    assert mp.get_pool_target_split("ultra-5x")["label"] == "75/25"
    assert mp.classify_model_key("MODEL_PLACEHOLDER_M99999") == "hydrogen"

    # cloud_review compiled docs / lockfile diff exclusion
    raw_diff = (
        "diff --git a/src/foo.py b/src/foo.py\n--- a/src/foo.py\n+++ b/src/foo.py\n@@ -1 +1 @@\n-a=1\n+a=2\n"
        "diff --git a/docs/demo/app.js b/docs/demo/app.js\n--- a/docs/demo/app.js\n+++ b/docs/demo/app.js\n@@ -1 +1 @@\n-huge\n+giant\n"
        "diff --git a/uv.lock b/uv.lock\n--- a/uv.lock\n+++ b/uv.lock\n@@ -1 +1 @@\n-v1\n+v2\n"
    )
    kept, omitted = cr.filter_review_diff(raw_diff)
    assert "src/foo.py" in kept and "docs/demo/app.js" not in kept and "uv.lock" not in kept
    assert len(omitted) == 2
    prompt, _ = cr.build_review_prompt(kept, [], omitted_summaries=omitted)
    assert "OMITTED GENERATED / LOCKFILES" in prompt and "docs/demo/app.js" in prompt and "uv.lock" in prompt


def test_wave1_skills_docs_and_ast_hygiene_budgets() -> None:
    for rel in ("skills/agy-wave-planner/SKILL.md", "skills/dual-review/SKILL.md", "skills/agy-nexus-stats/SKILL.md"):
        assert (REPO_ROOT / rel).is_file(), f"Missing repo skill: {rel}"
    dr = (REPO_ROOT / "skills/dual-review/SKILL.md").read_text(encoding="utf-8")
    assert "praxis_cloud_review" in dr and "Neon" in dr and "Carbon" in dr
    ns = (REPO_ROOT / "skills/agy-nexus-stats/SKILL.md").read_text(encoding="utf-8")
    assert "Gemini API Budget" in ns and "Do you understand the risk" not in ns
    assert "GEMINI_API_KEY=" in (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "- **Branches vs. Linked Worktrees**" in (REPO_ROOT / "docs/CONCEPTS.md").read_text(encoding="utf-8")

    caps = {
        "src/agy_nexus/error_telemetry.py": 350,
        "src/agy_nexus/praxis_guards.py": 300,
        "src/agy_nexus/run_advisor.py": 500,
        "src/agy_nexus/retirement.py": 220,
        "src/agy_nexus/config.py": 500,
        "src/agy_nexus/handoff.py": 500,
        "src/agy_nexus/handoff_queue.py": 500,
        "src/agy_nexus/tools_praxis.py": 500,
        "src/agy_nexus/session_tree.py": 500,
        "src/agy_nexus/stats_recent.py": 400,
        "src/agy_nexus/stats.py": 500,
        "src/agy_nexus/cloud_review.py": 500,
    }
    for rel, max_l in caps.items():
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= max_l, f"{rel} > {max_l}L"
        tree = ast.parse(txt, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and hasattr(node, "end_lineno"):
                fn_len = int(node.end_lineno or 0) - int(node.lineno or 0) + 1
                assert fn_len <= 100, f"{rel}:{node.name} exceeded 100L ({fn_len}L)"
