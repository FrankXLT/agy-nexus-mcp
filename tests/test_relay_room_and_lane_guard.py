#!/usr/bin/env python3
"""tests/test_relay_room_and_lane_guard.py — Structured Relay Room & Home Lane Guard Regression Suite."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for _p in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_nexus
from agy_nexus import (
    config as cfg,
    handoff as handoff_mod,
    handoff_queue,
    lane_guard,
    passkey_auth,
    project_groups,
    relay_schema,
    relay_store,
    relay_web_api,
    retirement as ret_mod,
    routing as routing_mod,
    search as search_mod,
    session_leases,
    sessions as sess_mod,
    target_resolver as tr_mod,
    tools_relay as trl_mod,
    tools_session as ts_mod,
    tools_workspace as tw_mod,
    workspace as ws_mod,
)
from agy_nexus.server import build_nexus_http_app
import build_github_showcase

SYNTHETIC_PROJECTS: dict[str, dict[str, Any]] = {
    f"10000000-0000-4000-8000-00000000000{i}": {"project_id": f"10000000-0000-4000-8000-00000000000{i}", "name": name, "slug": slug}
    for i, (slug, name) in enumerate((
        ("alpha-core", "Alpha Core"), ("beta-platform", "Beta Platform"), ("gamma-ui", "Gamma UI"),
        ("delta-docs", "Delta Docs"), ("epsilon-ops", "Epsilon Ops"), ("zeta-learn", "Zeta Learn"), ("my-org.github.io", "Eta Hub"),
    ), start=1)
}


def _setup_relay_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Isolate data, config, brain, bg, workspace, DB, and synthetic project files under tmp_path."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, db_file = data_dir / "brain", ws_dir / "projects", data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", ws_dir / "configuration", cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)")
    con.commit()
    con.close()
    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir,
        "AGY_DB_FILE": db_file, "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir,
        "AGY_WORKBOOKS_DIR": ws_dir / "workbooks", "AGY_CONFIGURATION_DIR": ws_dir / "configuration",
        "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir, "STATE_FILE": tmp_path / "session_state.json",
    }
    for mod in (cfg, lane_guard, project_groups, relay_store, relay_schema, relay_web_api, trl_mod, ts_mod, tw_mod, handoff_mod, routing_mod, sess_mod, tr_mod, ws_mod, search_mod, ret_mod, handoff_queue):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)

    for pid, meta in SYNTHETIC_PROJECTS.items():
        ws = proj_dir / str(meta["slug"])
        ws.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": meta["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws}"}}]}}),
            encoding="utf-8",
        )
    phrase = "canary relay vault open"
    monkeypatch.setattr(cfg, "PASS_HASH", cfg.normalize_phrase(phrase))
    for env_k in ("AGY_RECOVERY_ALLOWED_IPS", "AGY_RECOVERY_PASSWORD", "AGY_RECOVERY_PASSWORD_HASH", "AGY_TRUSTED_PROXIES", "AGY_PROJECT_GROUPS_FILE"):
        monkeypatch.delenv(env_k, raising=False)
    project_groups.set_project_group("core", list(SYNTHETIC_PROJECTS.keys()), label="Core", config_dir=cfg_dir, data_dir=data_dir)
    monkeypatch.setitem(cfg.SESSION_STATE, "unlocked_at", 1e12)
    monkeypatch.setitem(cfg.SESSION_STATE, "selected_session", None)
    monkeypatch.setitem(cfg.SESSION_STATE, "selected_workspace", None)
    return {"data_dir": data_dir, "brain_dir": brain_dir, "bg_dir": bg_dir, "proj_dir": proj_dir, "cfg_dir": cfg_dir, "db_file": db_file, "phrase": phrase, "secret": "relay_test_secret_token_more_than_32_chars"}


def _mint_lease(
    env: dict[str, Any],
    project_ref: str,
    *,
    scope: str = "read_only",
    session_id: str = "11112222-3333-4444-5555-666677778888",
) -> str:
    """Issue a per-chat nxl_ lease bound to the matching synthetic project."""
    meta = next(
        (m for m in SYNTHETIC_PROJECTS.values() if project_ref in (m["project_id"], m["slug"], m["name"])),
        None,
    )
    assert meta is not None, f"Unknown project_ref {project_ref!r}"
    return session_leases.issue_session_lease(
        env["bg_dir"], project_id=str(meta["project_id"]), project_name=str(meta["name"]),
        session_id=session_id, scope=scope,
    )["token"]


def _seed_session_and_repo(env: dict[str, Any], cid: str = "11112222-3333-4444-5555-666677778888") -> Path:
    """Create a minimal git repo and SQLite session entry for read-only MCP tool checks."""
    repo = env["proj_dir"] / "alpha-core"
    for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "test@example.com"], ["git", "config", "user.name", "Test"]):
        subprocess.run(cmd, cwd=str(repo), check=True)
    (repo / "sample.py").write_text("def hello() -> str:\n    return 'ok'\n", encoding="utf-8")
    subprocess.run(["git", "add", "sample.py"], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(repo), check=True)
    (env["brain_dir"] / cid).mkdir(parents=True, exist_ok=True)
    (env["brain_dir"] / cid / "task.md").write_text("# Task\n- [x] Ready\n", encoding="utf-8")
    con = sqlite3.connect(str(env["db_file"]))
    con.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?)",
        (cid, "Relay ReadOnly Session", "10000000-0000-4000-8000-000000000001", "IDLE", 12, "2026-11-28T12:00:00Z", f"file://{repo}"),
    )
    con.commit()
    con.close()
    return repo


def test_relay_receipt_isolation_and_readonly_safety(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify per-project unseen/read/accepted/skipped/replied isolation and read-only safety."""
    env = _setup_relay_env(tmp_path, monkeypatch)
    repo = _seed_session_and_repo(env)
    cfg_dir = env["cfg_dir"]
    post = relay_store.post_relay_message(
        caller_project="alpha-core", to="@core", kind="STYLE", area="topbar-tokens",
        summary="Standardize header height across workbench tabs", affects=["css", "html"],
        what_and_why="Shared topbar height keeps navigation steady when switching tabs.", config_dir=cfg_dir,
    )
    assert post["ok"] is True and post["status"] == "POSTED"
    msg = post["message"]
    rid = msg["id"]
    assert msg["scope"] == "group" and msg["group_tag"] == "core"
    assert "10000000-0000-4000-8000-000000000001" not in msg["target_project_ids"]
    assert len(msg["target_project_ids"]) == 6 and msg["counts"]["unseen"] == 6

    store_file = env["data_dir"] / "relay_room.json"
    snap_before_hdr = store_file.read_bytes()
    hdrs = relay_store.list_relay_headers("gamma-ui", config_dir=cfg_dir)
    assert hdrs["ok"] is True and hdrs["headers"][0]["my_status"] == "unseen"
    assert store_file.read_bytes() == snap_before_hdr

    read_a = relay_store.read_relay_messages("gamma-ui", rid, config_dir=cfg_dir)
    assert read_a["messages"][0]["my_status"] == "read"
    assert relay_store.list_relay_headers("beta-platform", config_dir=cfg_dir)["headers"][0]["my_status"] == "unseen"

    assert relay_store.mark_relay_status("gamma-ui", rid, "accepted", linked_handoff_id="gamma-ui-01", config_dir=cfg_dir)["updated_ids"] == [rid]
    assert relay_store.mark_relay_status("beta-platform", rid, "skipped", config_dir=cfg_dir)["updated_ids"] == [rid]
    assert relay_store.mark_relay_status("zeta-learn", rid, "replied", config_dir=cfg_dir)["updated_ids"] == [rid]
    assert relay_store.list_relay_headers("my-org.github.io", config_dir=cfg_dir)["headers"][0]["my_status"] == "unseen"

    bad_mut = relay_store.mark_relay_status("alpha-core", rid, "accepted", config_dir=cfg_dir)
    assert bad_mut["updated_ids"] == [] and rid in bad_mut["not_recipient_ids"] and rid in bad_mut["ignored_ids"]

    alpha_tok = _mint_lease(env, "alpha-core")
    snap_before_ro = store_file.read_bytes()
    assert json.loads(tw_mod.ask_workspace_readonly("Read sample", file_subpath="sample.py", workspace=str(repo), lease_token=alpha_tok))["ok"] is True
    assert json.loads(tw_mod.inspect_git_diff(workspace_override=str(repo), lease_token=alpha_tok))["ok"] is True
    assert json.loads(ts_mod.load_session_into_gemini("11112222-3333-4444-5555-666677778888", lease_token=alpha_tok))["ok"] is True
    assert store_file.read_bytes() == snap_before_ro


def test_relay_superseded_stale_72h_and_retraction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify supersedes_id filtering, >72h directed stale logic, and sender-only retraction."""
    env = _setup_relay_env(tmp_path, monkeypatch)
    cfg_dir, t0 = env["cfg_dir"], 1_700_000_000.0
    r1 = relay_store.post_relay_message("alpha-core", kind="STYLE", area="cards", summary="Old 12px padding baseline", affects=["css"], what_and_why="Initial card padding guideline.", to="@core", now_ts=t0, config_dir=cfg_dir)["message"]
    r2 = relay_store.post_relay_message("alpha-core", kind="STYLE", area="cards", summary="Updated 16px padding baseline", affects=["css"], what_and_why="Sixteen pixel padding gives better tablet balance.", to="@core", supersedes_id=r1["id"], now_ts=t0 + 60, config_dir=cfg_dir)["message"]

    no_sup = relay_store.list_relay_headers("gamma-ui", unread_only=False, include_superseded=False, now_ts=t0 + 120, config_dir=cfg_dir)
    with_sup = relay_store.list_relay_headers("gamma-ui", unread_only=False, include_superseded=True, now_ts=t0 + 120, config_dir=cfg_dir)
    assert [h["id"] for h in no_sup["headers"]] == [r2["id"]]
    assert {h["id"] for h in with_sup["headers"]} == {r1["id"], r2["id"]}
    assert next(h for h in with_sup["headers"] if h["id"] == r1["id"])["superseded_by"] == r2["id"]

    for idx, term_status in enumerate(("accepted", "skipped", "replied")):
        d_msg = relay_store.post_relay_message("alpha-core", kind="HANDOFF", area="stale-check", summary=f"Directed check {idx}", affects=["mcp"], what_and_why="Check stale transition on terminal status.", to="@gamma-ui", now_ts=t0 + idx, config_dir=cfg_dir)["message"]
        late = t0 + idx + 73 * 3600
        hdr_map = {h["id"]: h for h in relay_store.list_relay_headers("gamma-ui", now_ts=late, config_dir=cfg_dir)["headers"]}
        assert hdr_map[d_msg["id"]]["is_stale"] is True
        assert relay_store.read_relay_messages("gamma-ui", d_msg["id"], now_ts=late, config_dir=cfg_dir)["messages"][0]["is_stale"] is True
        relay_store.mark_relay_status("gamma-ui", d_msg["id"], term_status, now_ts=late, config_dir=cfg_dir)
        after = relay_store.list_relay_headers("gamma-ui", unread_only=False, now_ts=late, config_dir=cfg_dir)["headers"]
        assert next(h for h in after if h["id"] == d_msg["id"])["is_stale"] is False

    forbid = relay_store.post_relay_message("beta-platform", retract_id=r2["id"], now_ts=t0 + 180, config_dir=cfg_dir)
    assert forbid["ok"] is False and forbid["status"] == "RELAY_RETRACT_FORBIDDEN"
    retracted = relay_store.post_relay_message("alpha-core", retract_id=r2["id"], now_ts=t0 + 200, config_dir=cfg_dir)
    assert retracted["ok"] is True and retracted["status"] == "RETRACTED"
    unread = relay_store.list_relay_headers("gamma-ui", unread_only=True, now_ts=t0 + 200, config_dir=cfg_dir)["headers"]
    assert all(h["id"] != r2["id"] for h in unread)


def test_relay_dual_wire_cap_with_65_active_messages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Seed 65 active messages and verify both list_relay_headers and read_relay_messages stay under <20 KB dual wire caps."""
    import time
    env = _setup_relay_env(tmp_path, monkeypatch)
    t0 = time.time() - 3600.0
    ids: list[str] = []
    for i in range(65):
        res = relay_store.post_relay_message(
            caller_project="alpha-core", to="@core", kind="FYI", area=f"area-{i:02d}",
            summary=f"Relay message {i:02d} summarizing cross-project contract update",
            affects=["css", "js", "mcp"],
            what_and_why=f"Everyday explanation {i:02d} describing shared design guidance without code paths.",
            technical_nugget="\n".join(f"/* line {k} note {i} */" for k in range(14)),
            references=[{"repo_commit": "alpha-core@abcdef1", "path_span": f"web/app.js#L{i + 1}-L{i + 10}"}],
            now_ts=t0 + i, config_dir=env["cfg_dir"],
        )
        assert res["ok"] is True
        ids.append(res["message"]["id"])

    gamma_tok = _mint_lease(env, "gamma-ui")
    app = build_nexus_http_app(env["secret"], cfg.get_polyglot_mcp_token(env["secret"]), cfg.get_praxis_mcp_token(env["secret"]))
    with TestClient(app) as client:
        for req_id, tool_name, args in (
            (1, "list_relay_headers", {"caller_project": "gamma-ui", "unread_only": True, "lease_token": gamma_tok}),
            (2, "read_relay_messages", {"caller_project": "gamma-ui", "ids": ids, "lease_token": gamma_tok}),
        ):
            resp = client.post(f"/{env['secret']}/mcp", json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": tool_name, "arguments": args}})
            assert resp.status_code == 200 and len(resp.content) <= 20_480
            inner = resp.json()["result"]["content"][0]["text"]
            assert len(inner.encode("utf-8")) <= 18_500
            assert len(json.dumps(inner, ensure_ascii=False).encode("utf-8")) <= 19_800
            parsed = json.loads(inner)
            assert parsed["ok"] is True and parsed.get("remaining_ids")


def test_relay_schema_validation_rejects_invalid_and_allows_decimals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify RELAY_SCHEMA_INVALID across all structured fields while allowing numeric decimals and @all default."""
    env = _setup_relay_env(tmp_path, monkeypatch)
    base = {"caller_project": "alpha-core", "kind": "FYI", "area": "ui-tokens", "summary": "Short valid summary", "affects": ["css"], "what_and_why": "Everyday explanation without code paths.", "config_dir": env["cfg_dir"]}
    bad_cases = [
        {"kind": "PATCH"},
        {"area": "$$$"},
        {"summary": "x" * 71},
        {"affects": ["database"]},
        {"what_and_why": "See src/app for details"},
        {"what_and_why": "```css\nbody{}\n```"},
        {"what_and_why": "~~~python\npass\n~~~"},
        {"technical_nugget": "\n".join(f"line {i}" for i in range(26))},
        {"technical_nugget": "a" * 1537},
        {"references": [{"repo_commit": "badcommit", "path_span": "web/app.js#L1-L5"}]},
        {"references": [{"repo_commit": "alpha-core@1234567", "path_span": "web/app.js"}]},
        *[{"what_and_why": f"Check file{ext} soon"} for ext in (".py", ".js", ".css", ".html", ".json", ".md", ".ts", ".go")],
    ]
    for overrides in bad_cases:
        res = relay_store.post_relay_message(**{**base, **overrides})
        assert res["ok"] is False and res["status"] == "RELAY_SCHEMA_INVALID", overrides

    ok_dec = relay_store.post_relay_message(**{**base, "what_and_why": "Adjusted spacing by 3.5 rem and bumped target 4.2 cleanly."})
    assert ok_dec["ok"] is True and ok_dec["status"] == "POSTED"
    assert ok_dec["message"]["scope"] == "all" and ok_dec["message"]["group_tag"] == ""
    assert len(ok_dec["message"]["target_project_ids"]) == 6


def test_dynamic_group_and_archived_folder_exclusion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify resolve_group_projects('core') returns 7 active synthetic IDs and excludes archived/ghost folders."""
    env = _setup_relay_env(tmp_path, monkeypatch)
    cfg_dir, proj_dir, data_dir = env["cfg_dir"], env["proj_dir"], env["data_dir"]
    arch_dir = proj_dir / "archive" / "old-proj"
    arch_dir.mkdir(parents=True)
    marked_dir = proj_dir / "marked-old"
    marked_dir.mkdir(parents=True)
    (marked_dir / ".archived").write_text("", encoding="utf-8")

    (cfg_dir / "projects" / "arch-01.json").write_text(
        json.dumps({"id": "arch-01", "name": "Old Proj", "archived": True, "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{arch_dir}"}}]}}),
        encoding="utf-8",
    )
    (cfg_dir / "projects" / "ghost-01.json").write_text(
        json.dumps({"id": "ghost-01", "name": "Ghost Proj", "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{proj_dir / 'does-not-exist'}"}}]}}),
        encoding="utf-8",
    )
    project_groups.set_project_group(
        "core", [*SYNTHETIC_PROJECTS.keys(), "arch-01", "ghost-01"],
        label="Core", config_dir=cfg_dir, data_dir=data_dir,
    )
    core_ids = [p["project_id"] for p in lane_guard.resolve_group_projects("core", config_dir=cfg_dir)]
    assert core_ids == list(SYNTHETIC_PROJECTS.keys()) and len(core_ids) == 7

    pmap = sess_mod._load_projects_map()
    assert "arch-01" not in pmap and len(pmap) == 8
    hint = routing_mod._extract_handoff_repo_hint("", "", "Review old-proj under archive", "", "Inspect archive/old-proj and marked-old")
    assert hint not in ("archive", "old-proj", "marked-old")


def test_home_lane_kickoff_guard_on_send_handoff_and_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify cross-lane headless block, cross-lane staging allow_chained_publish coercion, and same-lane allow."""
    env = _setup_relay_env(tmp_path, monkeypatch)
    rh_tok = _mint_lease(env, "alpha-core", scope="read_handoff")
    cfg.SESSION_STATE["selected_session"] = "sentinel-session-id"
    bridge_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(handoff_mod, "_post_bridge", lambda p: (bridge_calls.append(p), {"ok": True, "conversation_id": "new-cid-1"})[1])

    blocked = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="# User Goal\nCross-lane headless test",
        caller_project="alpha-core", project_name="gamma-ui",
        resume_headless=True, allow_chained_publish=True, lease_token=rh_tok,
    ))
    assert blocked["ok"] is False and blocked["status"] == "CROSS_LANE_EXECUTION_BLOCKED"
    assert "Alpha Core" in blocked["error"] and "Gamma UI" in blocked["error"]
    assert bridge_calls == [] and cfg.SESSION_STATE["selected_session"] == "sentinel-session-id"

    staged = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="# User Goal\nCross-lane stage only",
        caller_project="alpha-core", project_name="gamma-ui",
        resume_headless=False, allow_chained_publish=True, lease_token=rh_tok,
    ))
    assert staged["ok"] is False and staged["status"] == "LEASE_SCOPE_MISMATCH"
    assert bridge_calls == []
    guard_stage = lane_guard.enforce_home_lane_handoff_guard(
        "alpha-core", "10000000-0000-4000-8000-000000000003",
        "Gamma UI", "gamma-ui", False, True, config_dir=env["cfg_dir"],
    )
    assert guard_stage["ok"] is True and guard_stage["cross_lane"] is True and guard_stage["allow_chained_publish"] is False

    same = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="# User Goal\nSame-lane headless run",
        caller_project="alpha-core", project_name="alpha-core",
        workspace_path=str(env["proj_dir"] / "alpha-core"),
        resume_headless=True, allow_chained_publish=True, lease_token=rh_tok,
    ))
    assert same["ok"] is True and len(bridge_calls) == 1


def test_deadbolt_web_api_relay_and_showcase_redaction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify /web/api/relay passphrase deadbolt and zero relay prose leakage in showcase builds."""
    env = _setup_relay_env(tmp_path, monkeypatch)
    canary_prose = "Canary private relay prose token alpha99 never ship publicly"
    canary_status = "Canary working on now secret status prose beta88"
    relay_store.post_relay_message(
        caller_project="alpha-core", to="@core", kind="FYI", area="privacy",
        summary="Canary summary line for privacy check", affects=["mcp"],
        what_and_why=canary_prose, working_on_now=canary_status, up_next="Canary up next secret item gamma77",
        technical_nugget="const canaryToken = 42;", references=[{"repo_commit": "alpha-core@abcdef1", "path_span": "src/app.py#L1-L5"}],
        config_dir=env["cfg_dir"],
    )

    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", env["phrase"])
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    app = build_nexus_http_app(env["secret"], cfg.get_polyglot_mcp_token(env["secret"]), cfg.get_praxis_mcp_token(env["secret"]))
    with TestClient(app, client=("203.0.113.10", 50000)) as unapproved_client:
        assert unapproved_client.get("/web/api/relay", headers={"X-Nexus-Passphrase": env["phrase"]}).status_code == 403
        r_unapproved_locked = unapproved_client.get("/web/api/relay")
        assert r_unapproved_locked.status_code == 200 and r_unapproved_locked.json()["locked"] is True
        web_sess = passkey_auth.issue_web_session(env["bg_dir"])
        r_cookie = unapproved_client.get("/web/api/relay", headers={"cookie": f"{passkey_auth.SESSION_COOKIE_NAME}={web_sess['cookie_value']}"})
        assert r_cookie.status_code == 200 and r_cookie.json()["locked"] is False

    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        for hdrs in ({}, {"X-Nexus-Passphrase": "wrong passphrase"}):
            r_locked = client.get("/web/api/relay", headers=hdrs)
            assert r_locked.status_code == 200
            body = r_locked.json()
            assert body["ok"] is True and body["locked"] is True and "counts" in body
            assert "messages" not in body and "project_statuses" not in body
            assert all(tok not in r_locked.text for tok in (canary_prose, canary_status, "canaryToken", "src/app.py#L1-L5"))

        for hdr_name in ("X-Nexus-Passphrase", "X-Passphrase"):
            r_ok = client.get("/web/api/relay", headers={hdr_name: env["phrase"]})
            assert r_ok.status_code == 200
            unlocked = r_ok.json()
            assert unlocked["ok"] is True and unlocked["locked"] is False
            assert unlocked["project_statuses"][0]["working_on_now"] == canary_status
            assert unlocked["messages"][0]["what_and_why"] == canary_prose and "receipt_details" in unlocked["messages"][0]
            assert unlocked["messages"][0]["scope"] == "group" and unlocked["messages"][0]["group_tag"] == "core"

    fake_home = tmp_path / "dev"
    (fake_home / ".gemini" / "antigravity").mkdir(parents=True)
    (fake_home / ".gemini" / "antigravity" / "relay_room.json").write_bytes((env["data_dir"] / "relay_room.json").read_bytes())
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    demo_snap = relay_schema.build_demo_relay_snapshot(agy_nexus.__version__)
    assert canary_prose not in json.dumps(demo_snap) and canary_status not in json.dumps(demo_snap)
    out_dir = tmp_path / "gh_showcase"
    res = build_github_showcase.build_showcase(out_dir, refresh=False)
    assert res["ok"] is True and res["privacy_findings"] == 0
    assert canary_prose not in (REPO_ROOT / "web" / "demo_snapshot.js").read_text(encoding="utf-8")

    (out_dir / "demo" / "injected_canary.json").write_text(json.dumps({"leak": canary_prose}), encoding="utf-8")
    findings = build_github_showcase.scan_showcase_privacy(out_dir)
    assert any("leaked live relay prose literal" in f for f in findings)


def test_modular_line_count_and_web_index_parity() -> None:
    """Verify all feature .py/.css/.js files stay <=500 lines and web/index.html == web/v9/index.html."""
    feature_files = [
        "src/agy_nexus/lane_guard.py", "src/agy_nexus/relay_schema.py", "src/agy_nexus/relay_store.py",
        "src/agy_nexus/relay_web_api.py", "src/agy_nexus/tools_relay.py", "src/agy_nexus/handoff.py",
        "src/agy_nexus/middleware.py", "src/agy_nexus/routing.py", "src/agy_nexus/server.py",
        "src/agy_nexus/sessions.py", "src/agy_nexus/web_routes.py", "src/agy_nexus/selftest_runner.py",
        "src/agy_nexus/praxis_relay.py", "src/agy_nexus/tools_praxis.py",
        "src/agy_nexus/handoff_queue_store.py", "src/agy_nexus/handoff_queue.py",
        "src/agy_nexus/handoff_templates.py", "src/agy_nexus/target_resolver.py",
        "scripts/build_github_showcase.py", "scripts/export_depersonalized_showcase.py",
        "web/demo_snapshot.js", "web/sw.js", "web/v9/v9_app.js", "web/v9/v9_demo_docs.js",
        "web/v9/v9_shell.css", "web/v9/v9_state.js", "web/v9/v9_workspace_notes.css",
        "web/v9/v9_workspace_notes.js", "web/v9/v9_lightbox_pins.js",
        "tests/test_relay_room_and_lane_guard.py", "tests/test_praxis_relay_and_guards.py",
    ]
    for rel in feature_files:
        fp = REPO_ROOT / rel
        assert fp.is_file(), f"Missing feature file: {rel}"
        ln_cnt = len(fp.read_text(encoding="utf-8").splitlines())
        assert ln_cnt <= 500, f"{rel} exceeded 500 lines ({ln_cnt}L)"

    assert (REPO_ROOT / "web" / "index.html").read_bytes() == (REPO_ROOT / "web" / "v9" / "index.html").read_bytes()


def test_dual_review_security_and_invariant_regressions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify security, state-isolation, receipt-atomicity, and fail-closed fixes from Dual-Review."""
    import agy_nexus.tools_relay as tools_relay

    env = _setup_relay_env(tmp_path, monkeypatch)
    cfg_dir, proj_dir, data_dir = env["cfg_dir"], env["proj_dir"], env["data_dir"]
    big_nugget = "\n".join(f"token_line_{i}: " + ("x" * 40) for i in range(20))
    ids = []
    for idx in range(18):
        p = relay_store.post_relay_message(
            caller_project="alpha-core", to="@core", kind="FYI", area=f"bulk-{idx}",
            summary=f"Bulk note {idx} for wire truncation check", affects=["mcp"],
            what_and_why="Check partial wire delivery keeps undelivered notes unseen cleanly.",
            technical_nugget=big_nugget, config_dir=cfg_dir, now_ts=1_800_000_000.0 + idx,
        )
        assert p["ok"] is True
        ids.append(p["message"]["id"])

    gamma_tok = _mint_lease(env, "gamma-ui")
    raw_read = tools_relay.read_relay_messages(caller_project="gamma-ui", ids=ids, lease_token=gamma_tok)
    read_res = json.loads(raw_read)
    assert read_res["ok"] is True and read_res.get("messages_truncated") is True and read_res.get("remaining_ids")
    hdr_unread = {h["id"] for h in relay_store.list_relay_headers(caller_project="gamma-ui", unread_only=True, config_dir=cfg_dir)["headers"]}
    for rem_id in read_res["remaining_ids"]:
        assert rem_id in hdr_unread, f"Trimmed message {rem_id} was prematurely marked read"
    for deliv in read_res["messages"]:
        assert deliv["id"] not in hdr_unread

    sup1 = relay_store.post_relay_message(caller_project="alpha-core", to="@core", kind="FYI", area="chain", summary="Supersede step 1", affects=["mcp"], what_and_why="First supersede note.", supersedes_id=ids[0], config_dir=cfg_dir)
    assert sup1["ok"] is True
    sup_fork = relay_store.post_relay_message(caller_project="alpha-core", to="@core", kind="FYI", area="chain", summary="Fork step 2", affects=["mcp"], what_and_why="Duplicate supersede should reject.", supersedes_id=ids[0], config_dir=cfg_dir)
    assert sup_fork["ok"] is False and sup_fork["status"] == "RELAY_SUPERSEDE_INVALID"

    for bad_kw in ({"session_id": "../bad session"}, {"what_and_why": "Windows path C:\\Users\\dev"}, {"what_and_why": "Check app.webmanifest token"}):
        req_kw: dict[str, Any] = {"caller_project": "alpha-core", "to": "@core", "kind": "FYI", "area": "val", "summary": "Validation check", "affects": ["mcp"], "what_and_why": "Clean prose default.", "config_dir": cfg_dir, **bad_kw}
        bad_r = relay_store.post_relay_message(**req_kw)
        assert bad_r["ok"] is False and bad_r["status"] == "RELAY_SCHEMA_INVALID"

    app = build_nexus_http_app(env["secret"], cfg.get_polyglot_mcp_token(env["secret"]), cfg.get_praxis_mcp_token(env["secret"]))
    with TestClient(app) as client:
        r_plain = client.get("/web/api/relay").json()
        r_probe = client.get("/web/api/relay?caller_project=gamma-ui").json()
        assert r_plain == r_probe and r_probe["locked"] is True

    rh_tok = _mint_lease(env, "alpha-core", scope="read_handoff")
    bridge_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(handoff_mod, "_post_bridge", lambda p: (bridge_calls.append(p), {"ok": True})[1])
    cfg.SESSION_STATE["selected_session"] = "sentinel-keep"
    blk_global = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="# Global Edit Attempt\nRoute global customization.",
        caller_project="alpha-core", project_name="alpha-core",
        customization_edit_scope="global", resume_headless=True, lease_token=rh_tok,
    ))
    assert blk_global["ok"] is False and blk_global["status"] == "LEASE_SCOPE_MISMATCH"
    assert cfg.SESSION_STATE["selected_session"] == "sentinel-keep" and bridge_calls == []
    guard_global = lane_guard.enforce_home_lane_handoff_guard(
        "alpha-core", "", "Antigravity Config", "antigravity-config", True, True, config_dir=cfg_dir,
    )
    assert guard_global["ok"] is False and guard_global["status"] == "CROSS_LANE_EXECUTION_BLOCKED"

    arch_ws = proj_dir / "archive" / "alpha-core"
    arch_ws.mkdir(parents=True)
    blk_arch = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="# Archived Target Attempt\nCheck archived lane block.",
        caller_project="alpha-core", workspace_path=str(arch_ws), project_name="alpha-core",
        resume_headless=True, lease_token=rh_tok,
    ))
    assert blk_arch["ok"] is False and blk_arch["status"] == "CROSS_LANE_EXECUTION_BLOCKED" and bridge_calls == []

    fake_home = tmp_path / "corrupt_home"
    (fake_home / ".gemini" / "antigravity").mkdir(parents=True)
    (fake_home / ".gemini" / "antigravity" / "relay_room.json").write_text("{corrupt", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    with pytest.raises(RuntimeError):
        build_github_showcase.build_showcase(tmp_path / "bad_out", refresh=False)

