"""tests/test_v500_background_api_run.py — Host-Companion Background API Run (W1-A1)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import http.server
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading
import time
from typing import Any
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agy_nexus import bg_api_runner, cloud_http, config as cfg, gemini_budget as gb, launcher_capability  # noqa: E402
from host_bridge import agy_host_bridge as hb  # noqa: E402


def _init_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo_dir), check=True)
    (repo_dir / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    (repo_dir / "README.md").write_text("# Demo\n\nInitial docs.\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(repo_dir), check=True)


def _ok_model_resp(summary: str = "Done", edits: list[dict[str, str]] | None = None, findings: list[str] | None = None) -> dict[str, Any]:
    body = {"summary": summary, "edits": edits or [], "findings": findings or []}
    return {
        "candidates": [{"content": {"parts": [{"text": json.dumps(body)}]}}],
        "usageMetadata": {"promptTokenCount": 500, "cachedContentTokenCount": 0, "candidatesTokenCount": 120, "thoughtsTokenCount": 30},
    }


def test_unconfigured_and_secrets_file_loading(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    bg_dir = tmp_path / "bg"
    _init_git_repo(repo)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(tmp_path / "missing.env"))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "fakehome"))

    called: list[str] = []
    res = bg_api_runner.execute_background_api_run(
        {"task_kind": "verify", "workspace_path": str(repo), "prompt": "check app.py", "target_files": ["app.py"]},
        post_fn=lambda m, _p: (called.append(m), _ok_model_resp())[1],
        bg_dir=bg_dir,
    )
    assert res["ok"] is False and res["status"] == "UNCONFIGURED"
    assert called == [] and list(bg_dir.glob("bg-api-*.json")) == []

    sec_file = tmp_path / "secrets.env"
    secret_val = "AIzaTestMemoryOnlySecret987654"
    sec_file.write_text(f"GEMINI_API_KEY={secret_val}\n", encoding="utf-8")
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(sec_file))

    res_ok = bg_api_runner.execute_background_api_run(
        {"task_kind": "verify", "workspace_path": str(repo), "prompt": "verify greet", "target_files": ["app.py"]},
        post_fn=lambda m, _p: (called.append(m), _ok_model_resp("Verified greet"))[1],
        bg_dir=bg_dir,
    )
    assert res_ok["ok"] is True and res_ok["status"] == "COMPLETED"
    assert called == ["gemini-4-hydrogen"]
    assert os.environ.get("GEMINI_API_KEY") is None  # memory-only, restored cleanly
    meta = Path(res_ok["metadata_path"])
    assert stat.S_IMODE(meta.stat().st_mode) == 0o600
    assert secret_val not in json.dumps(res_ok) and secret_val not in meta.read_text(encoding="utf-8")


def test_eligibility_forbidden_ops_and_path_hygiene(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    bg_dir = tmp_path / "bg"
    _init_git_repo(repo)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-v500")

    bad_kind = bg_api_runner.execute_background_api_run(
        {"task_kind": "refactor", "workspace_path": str(repo), "prompt": "refactor"},
        post_fn=lambda *_a: _ok_model_resp(), bg_dir=bg_dir,
    )
    assert bad_kind["ok"] is False and bad_kind["status"] == "INELIGIBLE"

    for bad_prompt in ("run git push origin main", "publish release to pypi", "git reset --hard HEAD~1"):
        forb = bg_api_runner.execute_background_api_run(
            {"task_kind": "surgical", "workspace_path": str(repo), "prompt": bad_prompt, "target_files": ["app.py"]},
            post_fn=lambda *_a: _ok_model_resp(), bg_dir=bg_dir,
        )
        assert forb["ok"] is False and forb["status"] == "FORBIDDEN_OP"

    too_many = bg_api_runner.execute_background_api_run(
        {"task_kind": "docs", "workspace_path": str(repo), "prompt": "doc", "target_files": [f"f{i}.py" for i in range(7)]},
        post_fn=lambda *_a: _ok_model_resp(), bg_dir=bg_dir,
    )
    assert too_many["ok"] is False and too_many["status"] == "TARGET_LIMIT_EXCEEDED"

    (repo / "link.py").symlink_to(repo / "app.py")
    (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
    for bad_tgt, expected_status in (
        ("../outside.py", "PATH_FORBIDDEN"),
        ("/etc/passwd", "PATH_FORBIDDEN"),
        (".git/config", "PATH_FORBIDDEN"),
        (".env", "SENSITIVE_FILE"),
        ("secrets.env", "SENSITIVE_FILE"),
        ("link.py", "SYMLINK_FORBIDDEN"),
    ):
        r = bg_api_runner.execute_background_api_run(
            {"task_kind": "surgical", "workspace_path": str(repo), "prompt": "edit", "target_files": [bad_tgt], "allow_dirty": True},
            post_fn=lambda *_a: _ok_model_resp(), bg_dir=bg_dir,
        )
        assert r["ok"] is False and r["status"] == expected_status, (bad_tgt, r)


def test_git_bounds_dirty_gate_and_atomic_edits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    bg_dir = tmp_path / "bg"
    _init_git_repo(repo)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-v500")

    (repo / "app.py").write_text("def greet():\n    return 'dirty'\n", encoding="utf-8")
    dirty_res = bg_api_runner.execute_background_api_run(
        {"task_kind": "surgical", "workspace_path": str(repo), "prompt": "fix", "target_files": ["app.py"]},
        post_fn=lambda *_a: _ok_model_resp(), bg_dir=bg_dir,
    )
    assert dirty_res["ok"] is False and dirty_res["status"] == "DIRTY_WORKTREE"

    # Reset clean and run bounded surgical edit on gemini-4-carbon
    subprocess.run(["git", "checkout", "--", "app.py"], cwd=str(repo), check=True)
    edit_resp = _ok_model_resp("Updated greeting", edits=[{"path": "app.py", "old_text": "'hello'", "new_text": "'world'"}])
    res = bg_api_runner.execute_background_api_run(
        {"task_kind": "surgical", "model": "gemini-4-carbon", "workspace_path": str(repo), "prompt": "change hello to world", "target_files": ["app.py"]},
        post_fn=lambda m, _p: (edit_resp if m == "gemini-4-carbon" else (_ for _ in ()).throw(AssertionError(m))),
        bg_dir=bg_dir,
    )
    assert res["ok"] is True and res["applied_files"] == ["app.py"]
    assert res["model_key"] == "carbon" and res["model_id"] == "gemini-4-carbon"
    assert "'world'" in (repo / "app.py").read_text(encoding="utf-8")
    assert res["git_bounds_before"]["diff_mode"] == "unchanged"
    assert res["git_bounds_after"]["diff_mode"] == "working_tree"
    assert res["git_bounds_after"]["authored_added"] >= 1

    # Patch cap > 64KB (or custom cap) and out-of-target edit rejected without disk mutation
    subprocess.run(["git", "checkout", "--", "app.py"], cwd=str(repo), check=True)
    out_of_scope = bg_api_runner.execute_background_api_run(
        {"task_kind": "surgical", "workspace_path": str(repo), "prompt": "x", "target_files": ["app.py"]},
        post_fn=lambda *_a: _ok_model_resp(edits=[{"path": "README.md", "old_text": "Demo", "new_text": "Hack"}]),
        bg_dir=bg_dir,
    )
    assert out_of_scope["ok"] is False and out_of_scope["status"] == "EDIT_REJECTED"
    assert "# Demo" in (repo / "README.md").read_text(encoding="utf-8")

    too_big = bg_api_runner.execute_background_api_run(
        {"task_kind": "surgical", "workspace_path": str(repo), "prompt": "x", "target_files": ["app.py"], "max_patch_bytes": 64},
        post_fn=lambda *_a: _ok_model_resp(edits=[{"path": "app.py", "old_text": "'hello'", "new_text": "'" + ("x" * 100) + "'"}]),
        bg_dir=bg_dir,
    )
    assert too_big["ok"] is False and too_big["status"] == "PATCH_TOO_LARGE"
    assert "'hello'" in (repo / "app.py").read_text(encoding="utf-8")


def test_budget_gate_clock_sync_and_finally_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    bg_dir = tmp_path / "bg"
    _init_git_repo(repo)
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key-999")
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)

    # Seed Google Pool reset clock snapshot so old spend (4h ago) is before active 5h window start
    now = time.time()
    reset_5h = datetime.fromtimestamp(now + 4 * 3600, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    reset_7d = datetime.fromtimestamp(now + 6 * 86400, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    bg_dir.mkdir(parents=True, exist_ok=True)
    (bg_dir / "live_quota_snapshot.json").write_text(
        json.dumps({"schema_version": 1, "ls_alive": True, "captured_epoch": now, "pools": {"google": {"bucket_5h": {"remaining_pct": 80, "reset_time": reset_5h}, "bucket_weekly": {"remaining_pct": 80, "reset_time": reset_7d}}}}),
        encoding="utf-8",
    )
    gb.set_limits({"5h": 5.0, "7d": 20.0}, bg_dir=bg_dir)

    # On API error, finally must release hold and redact secret
    err_res = bg_api_runner.execute_background_api_run(
        {"task_kind": "verify", "workspace_path": str(repo), "prompt": "check", "target_files": ["app.py"]},
        post_fn=lambda *_a: (_ for _ in ()).throw(RuntimeError("boom with secret-key-999")),
        bg_dir=bg_dir,
    )
    assert err_res["ok"] is False and err_res["status"] == "API_ERROR"
    assert "secret-key-999" not in err_res["error"]
    ledger = json.loads((bg_dir / "gemini_api_budget.json").read_text(encoding="utf-8"))
    assert ledger["holds"] == [] and ledger["entries"] == []

    # Below $1 headroom -> BUDGET_LOW
    gb.set_limits({"5h": 0.5, "7d": 2.0}, bg_dir=bg_dir)
    low_res = bg_api_runner.execute_background_api_run(
        {"task_kind": "verify", "workspace_path": str(repo), "prompt": "check", "target_files": ["app.py"]},
        post_fn=lambda *_a: _ok_model_resp(), bg_dir=bg_dir,
    )
    assert low_res["ok"] is False and low_res["status"] == "BUDGET_LOW"


def test_host_bridge_health_and_agentapi_dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws_root = tmp_path / "ws"
    repo = ws_root / "repo"
    bg_dir = tmp_path / "bg"
    _init_git_repo(repo)
    token = "x" * 40
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-bridge")
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(hb, "AGY_WORKSPACE_DIR", ws_root)
    monkeypatch.setattr(hb, "AGY_GITLAB_DIR", ws_root)
    monkeypatch.setattr(hb, "AGY_DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(hb, "BRIDGE_TOKEN_OVERRIDE", token)
    monkeypatch.setattr(hb, "MOCK_ACTION_HANDLER", None)
    monkeypatch.setattr(hb.HostBridgeHandler, "quiet_logs", True)

    monkeypatch.setattr(
        cloud_http,
        "post_gemini_generate",
        lambda m, _p: _ok_model_resp("Docs updated", edits=[{"path": "README.md", "old_text": "Initial docs.", "new_text": "Updated docs."}]),
    )

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), hb.HostBridgeHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        monkeypatch.setattr(cfg, "AGY_HOST_BRIDGE_URL", f"http://127.0.0.1:{port}/agentapi")
        launcher_capability.clear_launcher_capability_cache()
        assert launcher_capability.launcher_api_capable() is True

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["status"] == "ok" and "background_api_run" in health["capabilities"]

        # Sync dispatch via /agentapi
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/agentapi",
            data=json.dumps({
                "action": "background_api_run", "task_kind": "docs",
                "workspace_path": str(repo), "prompt": "update readme", "target_files": ["README.md"],
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Bridge-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        assert out["ok"] is True and out["status"] == "COMPLETED"
        assert "Updated docs." in (repo / "README.md").read_text(encoding="utf-8")

        # Forbidden outside-root workspace rejected
        bad_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/agentapi",
            data=json.dumps({"action": "background-api-run", "task_kind": "verify", "workspace_path": "/etc", "prompt": "x"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Bridge-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(bad_req, timeout=5) as resp:
            bad_out = json.loads(resp.read().decode("utf-8"))
        assert bad_out["ok"] is False and bad_out["status"] == "FORBIDDEN"

        # Async dispatch returns QUEUED receipt and writes 0600 metadata
        async_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/agentapi",
            data=json.dumps({
                "action": "background_api_run", "task_kind": "verify", "async": True,
                "workspace_path": str(repo), "prompt": "verify readme", "target_files": ["README.md"], "allow_dirty": True,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Bridge-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(async_req, timeout=5) as resp:
            q_out = json.loads(resp.read().decode("utf-8"))
        assert q_out["ok"] is True and q_out["status"] == "QUEUED" and q_out["async"] is True
        meta_p = Path(q_out["metadata_path"])
        assert meta_p.is_file() and stat.S_IMODE(meta_p.stat().st_mode) == 0o600
        init_meta = json.loads(meta_p.read_text(encoding="utf-8"))
        assert init_meta["status"] in ("QUEUED", "COMPLETED")
        deadline = time.monotonic() + 3.0
        cur_meta = init_meta
        while cur_meta.get("status") == "QUEUED" and time.monotonic() < deadline:
            time.sleep(0.05)
            cur_meta = json.loads(meta_p.read_text(encoding="utf-8"))
        assert cur_meta["status"] == "COMPLETED"
    finally:
        srv.shutdown()
        srv.server_close()


def _setup_lease_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    ws_root = tmp_path / "ws"
    repo_a = ws_root / "alpha-app"
    repo_b = ws_root / "beta-app"
    _init_git_repo(repo_a)
    _init_git_repo(repo_b)
    bg_dir, brain_dir, cfg_dir, data_dir = tmp_path / "bg", tmp_path / "brain", tmp_path / "cfg", tmp_path / "data"
    for d in (bg_dir, brain_dir, cfg_dir / "projects", data_dir):
        d.mkdir(parents=True, exist_ok=True)
    pid_a, pid_b = "195ef94f-fcdf-4238-b177-bda3dc3c36d7", "a97e4c10-2600-4a91-8b2c-1e75c90a0301"
    (cfg_dir / "projects" / f"{pid_a}.json").write_text(json.dumps({
        "id": pid_a, "name": "OAW Platform",
        "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{repo_a}"}}]},
    }), encoding="utf-8")
    (cfg_dir / "projects" / f"{pid_b}.json").write_text(json.dumps({
        "id": pid_b, "name": "AGY Nexus MCP",
        "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{repo_b}"}}]},
    }), encoding="utf-8")

    from agy_nexus import handoff as handoff_mod, session_leases, tools_ops

    for mod in (cfg, tools_ops, handoff_mod):
        monkeypatch.setattr(mod, "AGY_BG_DIR", bg_dir, raising=False)
        monkeypatch.setattr(mod, "AGY_BRAIN_DIR", brain_dir, raising=False)
        monkeypatch.setattr(mod, "AGY_CONFIG_DIR", cfg_dir, raising=False)
        monkeypatch.setattr(mod, "AGY_DATA_DIR", data_dir, raising=False)
    monkeypatch.setattr(cfg, "AGY_WORKSPACE_DIR", ws_root)
    monkeypatch.setattr(cfg, "AGY_GITLAB_DIR", ws_root)
    monkeypatch.setitem(cfg.SESSION_STATE, "session_workspace_map", {"conv-a": str(repo_a), "conv-b": str(repo_b)})
    monkeypatch.setitem(cfg.SESSION_STATE, "session_project_map", {"conv-a": pid_a, "conv-b": pid_b})
    tok_ro = session_leases.issue_session_lease(bg_dir, project_id=pid_a, project_name="OAW Platform", session_id="conv-a", scope="read_only")["token"]
    tok_rw = session_leases.issue_session_lease(bg_dir, project_id=pid_a, project_name="OAW Platform", session_id="conv-a", scope="read_handoff")["token"]
    return {"ws_root": ws_root, "repo_a": repo_a, "repo_b": repo_b, "bg": bg_dir, "brain": brain_dir, "cfg": cfg_dir, "pid_a": pid_a, "pid_b": pid_b, "tok_ro": tok_ro, "tok_rw": tok_rw}


def test_dispatch_gates_and_job_collection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, bg_dir = tmp_path / "repo", tmp_path / "bg"
    _init_git_repo(repo)
    bg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)

    # 1. Missing launcher capability -> fail closed
    monkeypatch.setattr(launcher_capability, "launcher_api_capable", lambda: False)
    miss = bg_api_runner.post_background_api_run({"task_kind": "verify", "workspace_path": str(repo), "prompt": "check"}, bg_dir=bg_dir)
    assert miss["ok"] is False and miss["status"] == "LAUNCHER_CAPABILITY_MISSING"

    # 2. Unconfigured GEMINI_API_KEY -> fail closed
    monkeypatch.setattr(launcher_capability, "launcher_api_capable", lambda: True)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "nohome"))
    unconf = bg_api_runner.dispatch_background_api_run({"task_kind": "verify", "workspace_path": str(repo), "prompt": "check"}, bg_dir=bg_dir)
    assert unconf["ok"] is False and unconf["status"] == "UNCONFIGURED"

    # 3. Low budget headroom -> BUDGET_LOW
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-dispatch")
    gb.set_limits({"5h": 0.5, "7d": 2.0}, bg_dir=bg_dir)
    low = bg_api_runner.dispatch_background_api_run({"task_kind": "verify", "workspace_path": str(repo), "prompt": "check"}, bg_dir=bg_dir)
    assert low["ok"] is False and low["status"] == "BUDGET_LOW"

    # 4. Valid headroom -> posts to host bridge with headers & collect_background_api_jobs skips symlinks/corrupt
    gb.set_limits({"5h": 10.0, "7d": 30.0}, bg_dir=bg_dir)
    seen_posts: list[dict[str, Any]] = []
    ok_res = bg_api_runner.dispatch_background_api_run(
        {"task_kind": "docs", "workspace_path": str(repo), "prompt": "verify docs nxl_SecretToken1234567890", "target_files": ["README.md"]},
        bg_dir=bg_dir,
        post_bridge_fn=lambda body: (seen_posts.append(body), {"ok": True, "status": "QUEUED", "async": True, "job_id": "apijob01"})[1],
    )
    assert ok_res["ok"] is True and ok_res["status"] == "QUEUED"
    assert seen_posts and seen_posts[0]["action"] == "background_api_run" and "nxl_SecretToken" not in seen_posts[0]["prompt"]

    (bg_dir / "bg-api-old.json").write_text(json.dumps({"job_id": "old", "status": "COMPLETED", "summary": "nxl_SecretLeak1234567890"}), encoding="utf-8")
    time.sleep(0.02)
    (bg_dir / "bg-api-new.json").write_text(json.dumps({"job_id": "new", "status": "COMPLETED"}), encoding="utf-8")
    (bg_dir / "bg-api-bad.json").write_text("{corrupt", encoding="utf-8")
    (bg_dir / "bg-api-link.json").symlink_to(bg_dir / "bg-api-new.json")
    jobs = bg_api_runner.list_background_api_jobs(bg_dir, limit=10)
    assert [j["job_id"] for j in jobs] == ["new", "old"]
    assert "nxl_SecretLeak" not in jobs[1]["summary"]


def test_manage_background_run_api_run_stats_and_tool_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    from agy_nexus import hygiene, server, tools_ops  # noqa: F401

    sb = _setup_lease_sandbox(tmp_path, monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-ops")
    monkeypatch.setattr(launcher_capability, "launcher_api_capable", lambda: True)
    gb.set_limits({"5h": 10.0, "7d": 30.0}, bg_dir=sb["bg"])

    # Tool count on Nexus MCP must remain strictly 15
    tools = asyncio.run(cfg.mcp.list_tools())
    assert len(tools) == 15

    # read_only lease cannot launch api_run
    denied = json.loads(tools_ops.manage_background_run(action="api_run", task_kind="verify", prompt="check", lease_token=sb["tok_ro"]))
    assert denied["ok"] is False and denied["status"] == "LEASE_SCOPE_DENIED"

    # Foreign workspace rejected
    mismatch = json.loads(tools_ops.manage_background_run(
        action="api_run", task_kind="verify", prompt="check", workspace_path=str(sb["repo_b"]), lease_token=sb["tok_rw"],
    ))
    assert mismatch["ok"] is False and mismatch["status"] == "LEASE_SCOPE_MISMATCH"

    # Valid api_run dispatch via host bridge mock -> <20KB wire payload + job polling in list/stats/status
    monkeypatch.setattr(
        bg_api_runner.urllib.request, "urlopen",
        lambda req, timeout=30: type("R", (), {
            "__enter__": lambda s: s, "__exit__": lambda s, *_a: None,
            "read": lambda s, *_a: json.dumps({"ok": True, "status": "QUEUED", "async": True, "job_id": "apijob42"}).encode("utf-8"),
        })(),
    )
    raw_run = tools_ops.manage_background_run(
        action="api_run", task_kind="docs", model="hydrogen", notes="Check README",
        workspace_path=str(sb["repo_a"]), target_files=["README.md"], run_async=True, lease_token=sb["tok_rw"],
    )
    assert hygiene.within_wire_budget(raw_run) is True
    run_res = json.loads(raw_run)
    assert run_res["ok"] is True and run_res["status"] == "QUEUED" and run_res["job_id"] == "apijob42"

    # Seed Project A and Project B bg-api-*.json jobs and verify strict lease isolation in list/stats/status
    (sb["bg"] / "bg-api-apijob42.json").write_text(json.dumps({
        "ok": True, "job_id": "apijob42", "status": "COMPLETED", "task_kind": "docs",
        "model_key": "hydrogen", "workspace_path": str(sb["repo_a"]), "summary": "Docs verified",
    }), encoding="utf-8")
    (sb["bg"] / "bg-api-foreign99.json").write_text(json.dumps({
        "ok": True, "job_id": "foreign99", "status": "COMPLETED", "task_kind": "verify",
        "model_key": "hydrogen", "workspace_path": str(sb["repo_b"]), "summary": "Foreign secret",
    }), encoding="utf-8")

    listed = json.loads(tools_ops.manage_background_run(action="list", lease_token=sb["tok_ro"]))
    assert [j["job_id"] for j in listed["background_api_jobs"]] == ["apijob42"]

    stats_raw = tools_ops.manage_background_run(action="stats", lease_token=sb["tok_ro"])
    assert hygiene.within_wire_budget(stats_raw) is True
    assert [j["job_id"] for j in json.loads(stats_raw)["background_api_jobs"]] == ["apijob42"]

    st_ok = json.loads(tools_ops.manage_background_run(action="status", job_id="bg-api-apijob42", lease_token=sb["tok_ro"]))
    assert st_ok["ok"] is True and st_ok["job_metadata"]["job_id"] == "apijob42"
    st_blk = json.loads(tools_ops.manage_background_run(action="status", job_id="bg-api-foreign99", lease_token=sb["tok_ro"]))
    assert st_blk["ok"] is False and st_blk["status"] == "LEASE_SCOPE_MISMATCH"


def test_send_handoff_and_resume_background_api_run_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agy_nexus import handoff as handoff_mod

    sb = _setup_lease_sandbox(tmp_path, monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-handoff")
    gb.set_limits({"5h": 10.0, "7d": 30.0}, bg_dir=sb["bg"])
    ide_wake_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(handoff_mod, "_post_bridge", lambda p: (ide_wake_calls.append(p), {"ok": True, "conversation_id": "should-never-run"})[1])

    # 1. Staged-only (resume_headless=False) ignores background_api_run and stages cleanly
    staged = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="Fix app.py greeting", workspace_path=str(sb["repo_a"]),
        resume_headless=False, execution_target="background_api_run", lease_token=sb["tok_rw"],
    ))
    assert staged["ok"] is True and staged["status"] == "STAGED_ONLY" and ide_wake_calls == []

    # 2. Cross-lane blocked even when execution_target="background_api_run"
    monkeypatch.setattr(launcher_capability, "launcher_api_capable", lambda: True)
    cross = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="Fix app.py", project_name="agy-nexus-mcp", caller_project="oaw-platform",
        resume_headless=True, execution_target="background_api_run", lease_token=sb["tok_rw"],
    ))
    assert cross["ok"] is False and cross["status"] == "CROSS_LANE_EXECUTION_BLOCKED" and ide_wake_calls == []

    # 3. Missing capability fails cleanly without silent IDE burn
    monkeypatch.setattr(launcher_capability, "launcher_api_capable", lambda: False)
    fail_res = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="Fix app.py", workspace_path=str(sb["repo_a"]), caller_project="oaw-platform",
        resume_headless=True, execution_target="background_api_run", lease_token=sb["tok_rw"],
    ))
    assert fail_res["ok"] is False and fail_res["status"] == "LAUNCHER_CAPABILITY_MISSING" and ide_wake_calls == []

    # 4. Async queued & sync completed paths return QUEUED_API_BUDGET / RESUMED_API_BUDGET with allow_chained_publish=False
    monkeypatch.setattr(launcher_capability, "launcher_api_capable", lambda: True)
    dispatched: list[dict[str, Any]] = []
    monkeypatch.setattr(
        handoff_mod, "dispatch_background_api_run",
        lambda p, **_kw: (dispatched.append(p), {"ok": True, "status": "QUEUED", "async": True, "job_id": "api-q1"})[1],
    )
    q_res = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="Fix app.py", workspace_path=str(sb["repo_a"]), caller_project="oaw-platform",
        allow_chained_publish=True, resume_headless=True, execution_target="background_api_run", lease_token=sb["tok_rw"],
    ))
    assert q_res["ok"] is True and q_res["status"] == "QUEUED_API_BUDGET"
    assert q_res["allow_chained_publish"] is False and q_res["job_id"] == "api-q1" and ide_wake_calls == []

    monkeypatch.setattr(
        handoff_mod, "dispatch_background_api_run",
        lambda p, **_kw: (dispatched.append(p), {"ok": True, "status": "COMPLETED", "async": False, "job_id": "api-s1"})[1],
    )
    c_res = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="Verify release", handoff_mode="release_closeout", workspace_path=str(sb["repo_a"]),
        caller_project="oaw-platform", resume_headless=True, execution_target="background_api_run", lease_token=sb["tok_rw"],
    ))
    assert c_res["ok"] is True and c_res["status"] == "RESUMED_API_BUDGET"
    assert dispatched[0]["task_kind"] == "surgical" and dispatched[0]["target_files"] == ["app.py"]
    assert dispatched[-1]["task_kind"] == "verify" and ide_wake_calls == []

    # 5. Non-release handoff without resolvable target files falls back safely to verify with [] targets
    v_res = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="Audit repo health status", workspace_path=str(sb["repo_a"]),
        caller_project="oaw-platform", resume_headless=True, execution_target="background_api_run", lease_token=sb["tok_rw"],
    ))
    assert v_res["ok"] is True and dispatched[-1]["task_kind"] == "verify" and dispatched[-1]["target_files"] == []


def test_mode_a_early_failure_meta_explicit_bg_dir_and_unprefixed_job_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agy_nexus import tools_ops

    sb = _setup_lease_sandbox(tmp_path, monkeypatch)
    isolated_bg = tmp_path / "isolated_bg"
    isolated_bg.mkdir(parents=True, exist_ok=True)
    global_sentinel = tmp_path / "global_should_stay_empty"
    global_sentinel.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", global_sentinel)

    # 1. Explicit job_id writes terminal failure metadata when unconfigured or budget low
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(tmp_path / "none.env"))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "nohome2"))
    unconf = bg_api_runner.execute_background_api_run(
        {"job_id": "failunconf1", "task_kind": "verify", "workspace_path": str(sb["repo_a"]), "prompt": "check"},
        bg_dir=isolated_bg,
    )
    assert unconf["status"] == "UNCONFIGURED"
    meta_unconf = json.loads((isolated_bg / "bg-api-failunconf1.json").read_text(encoding="utf-8"))
    assert meta_unconf["ok"] is False and meta_unconf["status"] == "UNCONFIGURED"

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-iso")
    gb.set_limits({"5h": 0.25, "7d": 1.0}, bg_dir=isolated_bg)
    low = bg_api_runner.execute_background_api_run(
        {"job_id": "failbudget1", "task_kind": "verify", "workspace_path": str(sb["repo_a"]), "prompt": "check"},
        bg_dir=isolated_bg,
    )
    assert low["status"] == "BUDGET_LOW"
    meta_low = json.loads((isolated_bg / "bg-api-failbudget1.json").read_text(encoding="utf-8"))
    assert meta_low["ok"] is False and meta_low["status"] == "BUDGET_LOW"

    # 2. release_hold and settle_spend accept explicit bg_dir without touching global cfg.AGY_BG_DIR
    gb.set_limits({"5h": 20.0, "7d": 50.0}, bg_dir=isolated_bg)
    g1 = gb.acquire_start_gate(bg_dir=isolated_bg)
    assert g1["ok"] is True
    gb.release_hold(g1["hold_id"], bg_dir=isolated_bg)
    g2 = gb.acquire_start_gate(bg_dir=isolated_bg)
    assert g2["ok"] is True
    settled = gb.settle_spend(g2["hold_id"], model_key="hydrogen", usage={"prompt_tokens": 1000, "cached_tokens": 0, "output_tokens": 200}, bg_dir=isolated_bg)
    assert settled > 0 and not (global_sentinel / "gemini_api_budget.json").exists()

    # 3. Un-prefixed job_id routing distinguishes owned, foreign, and missing jobs without false LEASE_SCOPE_MISMATCH
    (sb["bg"] / "bg-api-owned77.json").write_text(json.dumps({"ok": True, "job_id": "owned77", "status": "QUEUED", "workspace_path": str(sb["repo_a"])}), encoding="utf-8")
    (sb["bg"] / "bg-api-foreign77.json").write_text(json.dumps({"ok": True, "job_id": "foreign77", "status": "COMPLETED", "workspace_path": str(sb["repo_b"])}), encoding="utf-8")
    ok_un = json.loads(tools_ops.manage_background_run(action="status", job_id="owned77", lease_token=sb["tok_ro"]))
    blk_un = json.loads(tools_ops.manage_background_run(action="status", job_id="foreign77", lease_token=sb["tok_ro"]))
    miss_un = json.loads(tools_ops.manage_background_run(action="status", job_id="missingbg1", lease_token=sb["tok_ro"]))
    assert ok_un["ok"] is True and ok_un["job_metadata"]["status"] == "QUEUED"
    assert blk_un["ok"] is False and blk_un["status"] == "LEASE_SCOPE_MISMATCH"
    assert miss_un["ok"] is False and miss_un["status"] == "NOT_FOUND"


