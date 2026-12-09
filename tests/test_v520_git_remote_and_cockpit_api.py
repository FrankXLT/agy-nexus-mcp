#!/usr/bin/env python3
"""tests/test_v520_git_remote_and_cockpit_api.py — v5.2.0 Git Remote, Cockpit API, Showcase Redaction & Scratchpad Uploads."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import stat
import sys
import time
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
for _p in (str(ROOT_DIR / "src"), str(ROOT_DIR / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_nexus.bucket_api as bucket_api  # noqa: E402
import agy_nexus.config as cfg  # noqa: E402
import agy_nexus.git_remote as git_remote  # noqa: E402
import agy_nexus.media as media_mod  # noqa: E402
import agy_nexus.project_stats as project_stats  # noqa: E402
import agy_nexus.retirement as retirement  # noqa: E402
import agy_nexus.session_tree as session_tree  # noqa: E402
import agy_nexus.stats_series as stats_series  # noqa: E402
import agy_nexus.uploads as uploads  # noqa: E402
import agy_nexus.web_routes as web_routes  # noqa: E402
import export_depersonalized_showcase as eds  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_v520_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate brain, bg, data, config, git_remote caches, and project health cache."""
    data_dir = tmp_path / "antigravity"
    brain_dir = data_dir / "brain"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    cfg_dir = tmp_path / "config"
    for d in (data_dir, brain_dir, bg_dir, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    db_file = data_dir / "missing.db"
    monkeypatch.delenv("AGY_GITLAB_HOSTS", raising=False)
    for mod in (cfg, uploads, bucket_api):
        for attr, val in (("AGY_DATA_DIR", data_dir), ("AGY_BRAIN_DIR", brain_dir), ("AGY_BG_DIR", bg_dir), ("AGY_DB_FILE", db_file), ("AGY_CONFIG_DIR", cfg_dir)):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)
    _clear_cockpit_caches()
    yield
    _clear_cockpit_caches()


def _clear_cockpit_caches() -> None:
    with git_remote._REMOTE_LOCK:
        git_remote._REMOTE_CACHE.clear()
    with git_remote._RELAY_LOCK:
        git_remote._RELAY_CACHE.clear()
    with git_remote._CAPTURES_LOCK:
        git_remote._CAPTURES_CACHE.clear()
    project_stats.clear_project_code_health_cache()


def _asgi_call(
    path: str, method: str = "GET", raw_qs: str = "", headers: list[tuple[bytes, bytes]] | None = None, body: bytes = b""
) -> tuple[bool, int, dict[str, Any]]:
    sent: list[dict[str, Any]] = []
    done = False

    async def _receive() -> dict[str, Any]:
        nonlocal done
        if not done:
            done = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    scope = {"type": "http", "method": method, "path": path, "headers": headers or [], "client": ("127.0.0.1", 50000)}
    handled = asyncio.run(web_routes.handle_web_request(scope, _receive, _send, ROOT_DIR / "web", path, method, headers or [], raw_qs=raw_qs))
    start = next((m for m in sent if m.get("type") == "http.response.start"), {})
    raw_out = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return handled, int(start.get("status", 0)), (json.loads(raw_out.decode("utf-8")) if raw_out else {})


def _encode_multipart(fields: list[tuple[str, str]], files: list[tuple[str, bytes, str]]) -> tuple[bytes, str]:
    b = "----agyBoundary520"
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8") for k, v in fields]
    for fname, content, ctype in files:
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="{fname}"\r\nContent-Type: {ctype}\r\n\r\n'.encode("utf-8") + content + b"\r\n")
    parts.append(f"--{b}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={b}"


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_git_remote_parsing_sanitization_and_custom_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify GitHub/GitLab HTTPS, SCP, SSH port stripping, custom hosts, and bad URL rejection."""
    cases = [
        ("https://user:secret-tok@github.com/octocat/agy-nexus-mcp.git", "github", "GitHub", "https://github.com/octocat/agy-nexus-mcp"),
        ("git@github.com:octocat/quiet-ui-skills.git", "github", "GitHub", "https://github.com/octocat/quiet-ui-skills"),
        ("ssh://git@github.com/octocat/agy-nexus-mcp.git", "github", "GitHub", "https://github.com/octocat/agy-nexus-mcp"),
        ("https://oauth2:glpat-12345@gitlab.example.com/group/sub/project.git", "gitlab", "GitLab", "https://gitlab.example.com/group/sub/project"),
        ("git@gitlab.example.com:group/project.git", "gitlab", "GitLab", "https://gitlab.example.com/group/project"),
        ("ssh://git@gitlab.example.com:2222/group/project.git", "gitlab", "GitLab", "https://gitlab.example.com/group/project"),
    ]
    for raw, exp_prov, exp_lbl, exp_url in cases:
        got = git_remote.sanitize_remote_url(raw)
        assert got == {"repo_provider": exp_prov, "repo_label": exp_lbl, "repo_url": exp_url}
        assert "secret-tok" not in got["repo_url"] and "glpat-" not in got["repo_url"] and ":2222" not in got["repo_url"]

    assert git_remote.sanitize_remote_url("https://git.corp.example/team/svc.git", extra_gitlab_hosts=("git.corp.example",)) == {
        "repo_provider": "gitlab", "repo_label": "GitLab", "repo_url": "https://git.corp.example/team/svc",
    }
    monkeypatch.setenv("AGY_GITLAB_HOSTS", "https://code.internal.example:8443,other.example")
    assert git_remote.sanitize_remote_url("git@code.internal.example:infra/app.git") == {
        "repo_provider": "gitlab", "repo_label": "GitLab", "repo_url": "https://code.internal.example/infra/app",
    }

    for bad in ("file:///tmp/repo.git", "git://github.com/octocat/repo.git", "https://github.com/octocat/../secret.git", "https://github.com/octocat/repo?x=1", "not a url"):
        assert git_remote.sanitize_remote_url(bad) == {"repo_provider": "", "repo_label": "", "repo_url": ""}


def test_git_remote_config_worktree_raw_parser_and_demo_redaction(tmp_path: Path) -> None:
    """Verify .git/config priority, worktree gitdir/commondir, %40 non-interpolation, and demo redaction."""
    repo_main = tmp_path / "agy-nexus-mcp"
    (repo_main / ".git").mkdir(parents=True)
    (repo_main / ".git" / "config").write_text(
        '[remote "upstream"]\n\turl = https://github.com/other/fork.git\n'
        '[remote "origin"]\n\turl = https://user%40org:tok%40pass@github.com/octocat/agy-nexus-mcp.git\n',
        encoding="utf-8",
    )
    res_main = git_remote.read_project_git_remote(str(repo_main))
    assert res_main == {"repo_provider": "github", "repo_label": "GitHub", "repo_url": "https://github.com/octocat/agy-nexus-mcp"}

    # Worktree .git file -> gitdir -> commondir
    bare_git = tmp_path / "bare_git"
    wt_gitdir = bare_git / "worktrees" / "feat-wt"
    wt_gitdir.mkdir(parents=True)
    (wt_gitdir / "commondir").write_text("../..\n", encoding="utf-8")
    (bare_git / "config").write_text('[remote "origin"]\n\turl = git@gitlab.example.com:grp/quiet-app.git\n', encoding="utf-8")
    wt_dir = tmp_path / "wt_checkout"
    wt_dir.mkdir()
    (wt_dir / ".git").write_text(f"gitdir: {wt_gitdir}\n", encoding="utf-8")
    assert git_remote.read_project_git_remote(str(wt_dir)) == {
        "repo_provider": "gitlab", "repo_label": "GitLab", "repo_url": "https://gitlab.example.com/grp/quiet-app",
    }

    # demo_mode=True redaction vs strict FrankXLT PUBLIC_REPOS paths
    for blocked in (
        ("https://github.com/octocat/private-app.git", "private-app", "Private App"),
        ("https://git.devbox.lan/FrankXLT/agy-nexus-mcp.git", "agy-nexus-mcp", ""),
        ("https://github.com/octocat/agy-nexus-mcp.git", "agy-nexus-mcp", ""),
        ("https://gitlab.com/private-corp/quiet-ui-skills.git", "quiet-ui-skills", ""),
    ):
        assert git_remote.sanitize_remote_url(blocked[0], demo_mode=True, project_slug=blocked[1], project_name=blocked[2]) == {
            "repo_provider": "", "repo_label": "", "repo_url": "",
        }
    assert git_remote.sanitize_remote_url("https://tok@github.com/FrankXLT/agy-nexus-mcp.git", demo_mode=True, project_slug="agy-nexus-mcp") == {
        "repo_provider": "github", "repo_label": "GitHub", "repo_url": "https://github.com/FrankXLT/agy-nexus-mcp",
    }
    assert git_remote.sanitize_remote_url("git@github.com:FrankXLT/quiet-ui-skills.git", demo_mode=True, project_slug="quiet-ui-skills") == {
        "repo_provider": "github", "repo_label": "GitHub", "repo_url": "https://github.com/FrankXLT/quiet-ui-skills",
    }


def test_showcase_depersonalizer_strips_private_remotes_and_sanitizes_cockpit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify ShowcaseDepersonalizer strips private remotes across hierarchy/tree/scope while keeping PUBLIC_REPOS."""
    dp = eds.ShowcaseDepersonalizer()
    monkeypatch.setattr(dp, "_home_user", "alice")
    pub_cid = "11111111-2222-4333-8444-555555555555"
    priv_cid = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    priv_idle_cid = "99999999-8888-4777-8666-555555555555"
    pub_proj = {
        "project_id": "proj-pub", "project_name": "AGY Nexus MCP", "slug": "agy-nexus-mcp",
        "repo_provider": "github", "repo_label": "GitHub", "repo_url": "https://user:tok@github.com/FrankXLT/agy-nexus-mcp.git",
        "working_on_now": "Shipping cockpit nav on devbox.lan at /home/alice/agy-nexus-mcp",
        "staged_count": 1, "in_work_handoff_count": 2, "unread_relays": 4, "capture_count": 6,
        "sessions": [{"conversation_id": pub_cid, "workspace_path": "/home/alice/agentic_workspace/projects/agy-nexus-mcp", "title": "Cockpit Nav", "step_count": 25}],
    }
    priv_proj = {
        "project_id": "proj-priv", "project_name": "Secret Billing App", "slug": "secret-billing-app",
        "repo_provider": "gitlab", "repo_label": "GitLab", "repo_url": "https://oauth2:glpat-xyz@git.devbox.lan/team/secret-billing-app.git",
        "working_on_now": "Patching secret-billing-app on devbox.lan (192.168.10.22)",
        "staged_count": 2, "in_work_handoff_count": 1, "unread_relays": 3, "capture_count": 2,
        "sessions": [{"conversation_id": priv_cid, "workspace_path": "/home/alice/agentic_workspace/projects/secret-billing-app", "title": "Billing Fix", "step_count": 10}],
    }
    idle_proj = {
        "project_id": "proj-idle", "project_name": "Quiet UI Skills", "slug": "quiet-ui-skills",
        "repo_provider": "github", "repo_label": "GitHub", "repo_url": "git@github.com:FrankXLT/quiet-ui-skills.git",
        "working_on_now": "Syncing tokens", "staged_count": 0, "in_work_handoff_count": 0, "unread_relays": 1, "capture_count": 0,
        "sessions": [{"conversation_id": priv_idle_cid, "workspace_path": "/home/alice/agentic_workspace/projects/quiet-ui-skills", "title": "UI Tokens"}],
    }
    other_proj = {
        "project_id": "__other_projects__", "project_name": "Other Projects", "is_rollup": True,
        "repo_provider": "github", "repo_label": "GitHub", "repo_url": "https://github.com/FrankXLT/agy-nexus-mcp.git",
        "working_on_now": "Rollup at 192.168.1.5", "staged_count": 1, "in_work_handoff_count": 0, "unread_relays": 2, "capture_count": 1,
        "projects": [priv_proj],
        "sessions": [{"conversation_id": priv_cid, "workspace_path": "/home/alice/agentic_workspace/projects/secret-billing-app", "title": "Secret"}],
    }
    raw_bundle = {
        "all_workspaces": [{"workspace": "agy-nexus-mcp", "steps": 50}, {"workspace": "secret-billing-app", "steps": 10}],
        "project_hierarchy": {"top_projects": [pub_proj, priv_proj], "idle_projects": [idle_proj], "other_projects": other_proj},
        "project_scope": {**priv_proj, "workspace_path": "/home/alice/agentic_workspace/projects/secret-billing-app", "context_budget": {"top_session_id": priv_cid, "top_session_title": "Secret Billing"}, "code_health": {"workspace_path": "/home/alice/agentic_workspace/projects/secret-billing-app"}},
        "kpis": {"window_cost_usd": 1.0, "window_tokens": 1000, "window_steps": 60, "total_conversations": 2},
    }
    dep = eds.depersonalize_stats_bundle(raw_bundle, dp)
    ph = dep["project_hierarchy"]
    dep_pub = next(p for p in ph["top_projects"] if p["project_name"] == "AGY Nexus MCP")
    dep_priv = next(p for p in ph["top_projects"] if p["project_name"] != "AGY Nexus MCP")
    dep_idle = ph["idle_projects"][0]
    dep_other = ph["other_projects"]

    assert (dep_pub["repo_provider"], dep_pub["repo_label"], dep_pub["repo_url"]) == ("github", "GitHub", "https://github.com/FrankXLT/agy-nexus-mcp")
    assert "devbox.lan" not in dep_pub["working_on_now"] and "/home/alice/" not in dep_pub["working_on_now"]
    assert (dep_pub["active_staged_handoffs"], dep_pub["unread_relays"], dep_pub["capture_count"]) == (3, 4, 6)
    assert dep_pub["sessions"][0]["short_id"] == dep_pub["sessions"][0]["conversation_id"][:8] and not dep_pub["sessions"][0]["conversation_id"].startswith("11111111")

    assert (dep_idle["repo_provider"], dep_idle["repo_label"], dep_idle["repo_url"]) == ("github", "GitHub", "https://github.com/FrankXLT/quiet-ui-skills")
    for redacted in (dep_priv, dep_other, dep_other["projects"][0], dep["project_scope"]):
        assert (redacted["repo_provider"], redacted["repo_label"], redacted["repo_url"]) == ("", "", "")
        assert "secret-billing-app" not in redacted["working_on_now"] and "devbox.lan" not in redacted["working_on_now"] and "192.168." not in redacted["working_on_now"]
    assert dep["project_scope"]["context_budget"]["top_session_id"] != priv_cid
    assert "secret-billing-app" not in dep["project_scope"]["code_health"]["workspace_path"]

    monkeypatch.setattr(eds, "build_workspace_tree_payload", lambda: {"queue": {"tickets": []}, "projects": [pub_proj, priv_proj]})
    wt = eds.build_depersonalized_workspace_tree(dp, dep)
    wt_pub = next(p for p in wt["projects"] if p["project_name"] == "AGY Nexus MCP")
    wt_priv = next(p for p in wt["projects"] if p["project_name"] != "AGY Nexus MCP")
    assert wt_pub["repo_url"] == "https://github.com/FrankXLT/agy-nexus-mcp"
    assert (wt_priv["repo_provider"], wt_priv["repo_label"], wt_priv["repo_url"]) == ("", "", "")
    assert all("short_id" in s and s["short_id"] == s["conversation_id"][:8] for p in wt["projects"] for s in p.get("sessions") or [])


def test_cockpit_fleet_index_scope_and_warm_latency(tmp_path: Path) -> None:
    """Verify build_fleet_project_index and build_project_scope_payload cockpit fields and <50ms warm cache."""
    brain_dir, bg_dir = cfg.AGY_BRAIN_DIR, cfg.AGY_BG_DIR
    ws_dir = tmp_path / "ws" / "cockpit-app"
    (ws_dir / ".git").mkdir(parents=True)
    (ws_dir / ".git" / "config").write_text('[remote "origin"]\n\turl = https://oauth2:tok@gitlab.example.com/team/cockpit-app.git\n', encoding="utf-8")
    (ws_dir / "main.py").write_text("def hello():\n    return 'ok'\n", encoding="utf-8")

    cid1, cid2 = "sess-cockpit-1111", "sess-cockpit-2222"
    for target in (brain_dir / cid1 / "root_shot.png", brain_dir / cid1 / "browser" / "b1.webp", brain_dir / cid1 / "scratch" / "uploads_20261206_120000" / "up1.png", brain_dir / cid2 / "s2.png"):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"img")

    now_ts = time.time()
    (bg_dir / "relay_room.json").write_text(json.dumps({
        "messages": [
            {"id": "m1", "created_ts": now_ts - 60, "target_project_ids": ["proj-cockpit"], "receipts": {"proj-cockpit": {"status": "unseen"}}},
            {"id": "m2", "created_ts": now_ts - 30, "target_project_ids": ["proj-cockpit"], "receipts": {"proj-cockpit": {"status": "read"}}},
            {"id": "m3", "created_ts": now_ts - 10, "sender_project_id": "proj-cockpit", "target_project_ids": ["gemini"], "receipts": {}},
        ],
        "project_statuses": {"proj-cockpit": {"project_id": "proj-cockpit", "slug": "cockpit-app", "working_on_now": "Finishing cockpit pill strip"}},
    }), encoding="utf-8")

    conv_cache = {cid1: {"day_steps": {"2026-12-06": 25}, "last_conv_model": "hydrogen"}, cid2: {"day_steps": {"2026-12-06": 15}, "last_conv_model": "hydrogen"}}
    db_convs = {
        cid1: {"title": "Cockpit Strip", "workspace": str(ws_dir), "project_id": "proj-cockpit", "status": "RUNNING", "step_count": 25},
        cid2: {"title": "API Sync", "workspace": str(ws_dir), "project_id": "proj-cockpit", "status": "IDLE", "step_count": 15},
    }
    projects_map = {"proj-cockpit": {"project_id": "proj-cockpit", "name": "Cockpit App", "workspace_paths": [str(ws_dir)]}}
    pb_proj = {
        "project_id": "proj-cockpit", "project_name": "Cockpit App", "workspaces": [str(ws_dir)],
        "staged_count": 2, "in_work_handoff_count": 1, "completed_count": 5, "running_count": 1,
        "staged_handoffs": [{"handoff_id": "cockpit-app-01"}],
        "sessions": [
            {"conversation_id": cid1, "title": "Cockpit Strip", "workspace_path": str(ws_dir), "step_count": 25, "status": "RUNNING", "is_running": True, "last_updated_ts": now_ts - 5},
            {"conversation_id": cid2, "title": "API Sync", "workspace_path": str(ws_dir), "step_count": 15, "status": "IDLE", "is_running": False, "last_updated_ts": now_ts - 500},
        ],
    }
    tree_bundle = {"projects": [pb_proj]}

    fleet_idx = project_stats.build_fleet_project_index(conv_cache, db_convs, {}, projects_map, tree_bundle, "2026-12-01", "2026-12-06", bg_dir=bg_dir, brain_dir=brain_dir)
    pmeta = fleet_idx["proj_meta"]["proj-cockpit"]
    assert (pmeta["active_staged_handoffs"], pmeta["unread_relays"], pmeta["capture_count"]) == (3, 2, 4)
    assert pmeta["working_on_now"] == "Finishing cockpit pill strip"
    assert (pmeta["repo_provider"], pmeta["repo_label"], pmeta["repo_url"]) == ("gitlab", "GitLab", "https://gitlab.example.com/team/cockpit-app")

    scope = project_stats.build_project_scope_payload("proj-cockpit", pmeta, fleet_idx, pb_proj, 40, 2000, 1, bg_dir=bg_dir, brain_dir=brain_dir, allow_stale_health=True)
    assert (scope["active_staged_handoffs"], scope["unread_relays"], scope["capture_count"]) == (3, 2, 4)
    assert scope["working_on_now"] == "Finishing cockpit pill strip"
    assert scope["repo_url"] == "https://gitlab.example.com/team/cockpit-app"
    assert [(s["conversation_id"], s["short_id"]) for s in scope["sessions"]] == [(cid1, cid1[:8]), (cid2, cid2[:8])]

    t0 = time.perf_counter()
    fleet_warm = project_stats.build_fleet_project_index(conv_cache, db_convs, {}, projects_map, tree_bundle, "2026-12-01", "2026-12-06", bg_dir=bg_dir, brain_dir=brain_dir)
    scope_warm = project_stats.build_project_scope_payload("proj-cockpit", fleet_warm["proj_meta"]["proj-cockpit"], fleet_warm, pb_proj, 40, 2000, 1, bg_dir=bg_dir, brain_dir=brain_dir, allow_stale_health=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 50.0, f"Warm cockpit build took {elapsed_ms:.2f}ms (>= 50ms)"
    assert scope_warm["capture_count"] == 4


def test_workspace_upload_target_modes_and_project_media_resolution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify session vs project_scratchpad upload target modes, zero-session support, guards, and /web/media/ resolution."""
    brain_root = cfg.AGY_BRAIN_DIR
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setattr(cfg, "PATH_SECRET", "test-v520-hermetic-media-secret-0123456789abcdef")
    monkeypatch.setattr(uploads, "authorize_web_request", lambda *a, **kw: {"method": "recovery_password"})
    monkeypatch.setattr(retirement, "is_session_retired", lambda *a, **kw: False)
    monkeypatch.setattr(session_tree, "build_project_session_tree", lambda **kw: {"projects": []})

    # 1. target_mode="session" writes to brain/<cid>/scratch/uploads_* with 0700/0600
    b_sess, ct_sess = _encode_multipart(
        [("target_mode", "session"), ("session_id", "sess-target-1"), ("project_id", "proj-alpha"), ("label", "s1")],
        [("shot.png", b"\x89PNG\r\n\x1a\nsess", "image/png")],
    )
    h1, st1, d1 = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_sess.encode())], body=b_sess)
    assert (h1, st1, d1["ok"], d1["target_mode"], d1["conversation_id"]) == (True, 200, True, "session", "sess-target-1")
    sess_dir = Path(d1["batch_folder"])
    assert sess_dir.parent == brain_root / "sess-target-1" / "scratch"
    assert _mode(sess_dir) == 0o700 and _mode(sess_dir / d1["files"][0]["saved_name"]) == 0o600 and _mode(Path(d1["index_file"])) == 0o600

    # 2. target_mode="project_scratchpad" and sentinel session_id="__project_scratchpad__" work with zero sessions
    for extra_fields in ([("target_mode", "project_scratchpad"), ("project_slug", "alpha-app"), ("label", "pad")], [("session_id", "__project_scratchpad__"), ("project_slug", "alpha-app")]):
        body_p, ct_p = _encode_multipart(extra_fields, [("wire.png", b"\x89PNG\r\n\x1a\npad", "image/png")])
        hp, stp, dp = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_p.encode())], body=body_p)
        assert (hp, stp, dp["ok"], dp["target_mode"], dp["project_slug"], dp["conversation_id"]) == (True, 200, True, "project_scratchpad", "alpha-app", "")
        assert ".projects/alpha-app/scratch/" in dp["app_prompt"]
        pad_dir = Path(dp["batch_folder"])
        assert pad_dir.parent == brain_root / ".projects" / "alpha-app" / "scratch"
        assert _mode(pad_dir.parent) == 0o700 and _mode(pad_dir) == 0o700 and _mode(pad_dir / dp["files"][0]["saved_name"]) == 0o600

        # 3. Signed project media URL resolves 200 OK via verify_and_resolve_media, rejects forged/expired HMACs
        signed_url = dp["files"][0]["signed_url"]
        assert "/project%3Aalpha-app/scratch/" in signed_url
        target_p, mime_b, m_status, _ = media_mod.verify_and_resolve_media(signed_url)
        assert (m_status, mime_b, target_p is not None and target_p.is_file()) == (200, b"image/png", True)
        parts = signed_url.split("/")
        parts[4] = "0" * 32
        assert media_mod.verify_and_resolve_media("/".join(parts))[2] == 403
        expired_url = media_mod.sign_media_url("project:alpha-app", f"{dp['relative_folder']}/{dp['files'][0]['saved_name']}", exp_ts=int(time.time()) - 30, relative=True)
        assert media_mod.verify_and_resolve_media(expired_url)[2] == 403

    # Traversal, symlink, and .env rejections
    for bad_slug in ("../escape", "bad/slug", ".."):
        b_bad, ct_bad = _encode_multipart([("target_mode", "project_scratchpad"), ("project_slug", bad_slug)], [("a.png", b"png", "image/png")])
        _, st_bad, d_bad = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_bad.encode())], body=b_bad)
        assert st_bad == 400 and d_bad["ok"] is False

    b_env, ct_env = _encode_multipart([("target_mode", "project_scratchpad"), ("project_slug", "alpha-app")], [(".env", b"SECRET=1", "text/plain")])
    _, st_env, d_env = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_env.encode())], body=b_env)
    assert st_env == 400 and d_env["ok"] is False

    ext_dir = tmp_path / "outside_pad"
    ext_dir.mkdir()
    sym_proj = brain_root / ".projects" / "sym-proj"
    sym_proj.mkdir(parents=True)
    (sym_proj / "scratch").symlink_to(ext_dir)
    b_sym, ct_sym = _encode_multipart([("target_mode", "project_scratchpad"), ("project_slug", "sym-proj")], [("a.png", b"png", "image/png")])
    _, st_sym, d_sym = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_sym.encode())], body=b_sym)
    assert st_sym == 400 and d_sym["ok"] is False and "symlink" in d_sym["error"].lower()


def test_optional_stats_series_and_bucket_api_cockpit_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gracefully validate stats_series and bucket_api cockpit keys when populated."""
    ws_dir = tmp_path / "ws" / "demo-cockpit"
    (ws_dir / ".git").mkdir(parents=True)
    (ws_dir / ".git" / "config").write_text('[remote "origin"]\n\turl = https://github.com/octocat/agy-nexus-mcp.git\n', encoding="utf-8")
    tree_bundle = {"projects": [{"project_id": "proj-1", "project_name": "AGY Nexus MCP", "workspaces": [str(ws_dir)], "staged_count": 1, "in_work_handoff_count": 0, "completed_count": 2, "staged_handoffs": [], "sessions": [{"conversation_id": "cid-11112222", "project_id": "proj-1", "project_name": "AGY Nexus MCP", "title": "Cockpit", "workspace_path": str(ws_dir), "step_count": 5, "last_updated_ts": time.time()}]}]}
    series = stats_series.build_series_and_project_hierarchy(
        period_key="last_30d", trimmed_days=["2026-12-06"], today_iso="2026-12-06", now_hour=12,
        s1_tot_steps={"2026-12-06T10": 5}, s1_tot_toks={"2026-12-06T10": 100},
        s1_mod_steps={"hydrogen": {"2026-12-06T10": 5}}, s1_mod_toks={"hydrogen": {"2026-12-06T10": 100}},
        s1_sub_steps={}, s1_sub_toks={}, s1_ws_steps={"demo-cockpit": {"2026-12-06T10": 5}},
        all_ws_list=[{"workspace": "demo-cockpit", "steps": 5}], subagent_list=[],
        root_sess_stats={"cid-11112222": {"win_steps": 5, "win_tokens": 100, "win_cost_micros": 0, "s1_steps": {"2026-12-06T10": 5}, "s1_toks": {"2026-12-06T10": 100}, "s1_cost": {}}},
        db_convs={"cid-11112222": {"title": "Cockpit", "workspace": str(ws_dir), "project_id": "proj-1", "step_count": 5}},
        projects_map={"proj-1": {"project_id": "proj-1", "name": "AGY Nexus MCP", "workspace_paths": [str(ws_dir)]}},
        tree_bundle=tree_bundle, bg_dir=cfg.AGY_BG_DIR, brain_dir=cfg.AGY_BRAIN_DIR,
    )
    top_p = series["project_hierarchy"]["top_projects"][0]
    assert (top_p["repo_provider"], top_p["repo_label"], top_p["repo_url"]) == ("github", "GitHub", "https://github.com/octocat/agy-nexus-mcp")
    assert top_p["active_staged_handoffs"] == 1 and top_p["unread_relays"] == 0 and top_p["capture_count"] == 0
    assert isinstance(top_p["working_on_now"], str) and top_p["working_on_now"]

    monkeypatch.setattr(bucket_api, "build_project_session_tree", lambda **kw: tree_bundle)
    monkeypatch.setattr(bucket_api, "list_handoff_tickets", lambda *a, **kw: {"tickets": []})
    monkeypatch.setattr(bucket_api, "get_code_health_summary", lambda *a, **kw: {"version": {"installed": "5.1.0"}})
    monkeypatch.setattr(bucket_api, "check_uncommitted_work", lambda *a, **kw: False)
    wt = bucket_api.build_workspace_tree_payload(include_captures=False)
    wt_p = wt["projects"][0]
    assert (wt_p["repo_provider"], wt_p["repo_label"], wt_p["repo_url"]) == ("github", "GitHub", "https://github.com/octocat/agy-nexus-mcp")
    assert wt_p["active_staged_handoffs"] == 1 and wt_p["unread_relays"] == 0 and wt_p["capture_count"] == 0
    assert wt_p["sessions"][0]["short_id"] == "cid-1111"
