"""tests/test_v493_lease_only_and_recovery_ip.py — AGY-Nexus v4.9.3 Lease-Only MCP & Approved-IP Recovery Tests."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    config as cfg,
    handoff,
    hygiene,
    lease_requests,
    media,
    polyglot_index,
    recovery_auth,
    relay_store,
    server,
    session_gallery,
    session_leases,
    tools_ops,
    tools_relay,
    tools_session,
    tools_workspace,
    web_routes,
    webhook_notifier,
)

_SECRET = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
_PID_A = "10000000-0000-4000-8000-000000000001"
_PID_B = "10000000-0000-4000-8000-000000000002"
_SYNTHETIC_PROJECTS: dict[str, dict[str, str]] = {
    _PID_A: {"name": "Alpha Core", "slug": "alpha-core"},
    _PID_B: {"name": "Beta Platform", "slug": "beta-platform"},
}
_CONV_A = "11111111-1111-4111-8111-111111111111"
_CONV_B = "22222222-2222-4222-8222-222222222222"
_CONV_SPAWN = "33333333-3333-4333-8333-333333333333"
_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7Z0dcAAAAASUVORK5CYII="
)

_PRIVATE_TOOL_ARGS: list[tuple[str, dict[str, Any]]] = [
    ("unlock_sessions", {}),
    ("lock_bridge", {}),
    ("list_saved_sessions", {}),
    ("load_session_into_gemini", {"session_identifier": _CONV_A}),
    ("get_session_tree", {}),
    ("ask_workspace_readonly", {"question": "status"}),
    ("inspect_git_diff", {}),
    ("inspect_visual_artifacts", {}),
    ("send_handoff_and_resume", {"research_markdown": "# Task\nCheck"}),
    ("manage_background_run", {"action": "status"}),
    ("list_relay_headers", {"caller_project": "Alpha Core"}),
    ("read_relay_messages", {"caller_project": "Alpha Core", "ids": ["rly-0001"]}),
    ("mark_relay_status", {"caller_project": "Alpha Core", "ids": ["rly-0001"], "status": "read"}),
    (
        "post_relay_message",
        {
            "caller_project": "Alpha Core",
            "to": "@beta-platform",
            "kind": "FYI",
            "area": "tests",
            "summary": "Lease check",
            "what_and_why": "Verify lease gate is enforced",
        },
    ),
]


def _init_git_repo(ws_path: Path, slug: str) -> None:
    ws_path.mkdir(parents=True, exist_ok=True)
    for args in (("init",), ("config", "user.name", "Bot"), ("config", "user.email", "bot@example.com")):
        subprocess.run(["git", "-C", str(ws_path), *args], capture_output=True, check=True)
    (ws_path / "README.md").write_text(f"# {slug}\n", encoding="utf-8")
    (ws_path / "src").mkdir(exist_ok=True)
    (ws_path / "src" / "app.py").write_text(
        f'"""Module for {slug}."""\n\ndef alpha_helper() -> int:\n    """Return deterministic value."""\n    return 42\n',
        encoding="utf-8",
    )
    wf_dir = ws_path / ".agent" / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    (wf_dir / "baseline.md").write_text("---\ndescription: Baseline workflow\n---\n1. Run pytest\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(ws_path), "add", "."], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(ws_path), "commit", "-m", "init"], capture_output=True, check=True)
    (ws_path / "README.md").write_text(f"# {slug}\nmodified\n", encoding="utf-8")


@pytest.fixture()
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create an isolated tmp_path Nexus sandbox with 2 projects, SQLite DB, brain logs, and clean env."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)

    ws_a = proj_dir / _SYNTHETIC_PROJECTS[_PID_A]["slug"]
    ws_b = proj_dir / _SYNTHETIC_PROJECTS[_PID_B]["slug"]
    for pid, ws_p in ((_PID_A, ws_a), (_PID_B, ws_b)):
        _init_git_repo(ws_p, _SYNTHETIC_PROJECTS[pid]["slug"])
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({
                "id": pid,
                "name": _SYNTHETIC_PROJECTS[pid]["name"],
                "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]},
            }),
            encoding="utf-8",
        )

    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries "
        "(conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, "
        "step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)"
    )
    rows = [
        (_CONV_A, "Alpha Nexus Session", _PID_A, ws_a),
        (_CONV_B, "Beta Platform Session", _PID_B, ws_b),
        (_CONV_SPAWN, "Spawned Nexus Session", _PID_A, ws_a),
    ]
    for cid, title, pid, ws_p in rows:
        con.execute(
            "INSERT INTO conversation_summaries VALUES (?, ?, ?, 'IDLE', 12, '2026-12-03T12:00:00Z', 0, 0, ?)",
            (cid, title, pid, json.dumps([f"file://{ws_p}"])),
        )
        sdir = brain_dir / cid
        up_dir = sdir / "scratch" / "uploads_20261203_120000"
        logs_dir = sdir / ".system_generated" / "logs"
        up_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)
        (sdir / "task.md").write_text(f"# {title}\n- [x] Verify\n", encoding="utf-8")
        (sdir / "walkthrough.md").write_text(f"# Walkthrough {title}\n", encoding="utf-8")
        (up_dir / "01_shot.png").write_bytes(_PNG_1X1)
        (logs_dir / "transcript.jsonl").write_text(
            json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-12-03T12:00:00Z", "content": f"Log for {title}"}) + "\n",
            encoding="utf-8",
        )
    con.commit()
    con.close()

    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": cfg_ws_dir, "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir,
        "AGY_PRESENCE_DIR": data_dir / "presence", "STATE_FILE": bg_dir / "session_state.json",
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
    for env_k in ("PASS_HASH", "AGY_RECOVERY_ALLOWED_IPS", "AGY_RECOVERY_PASSWORD", "AGY_RECOVERY_PASSWORD_HASH", "AGY_TRUSTED_PROXIES"):
        monkeypatch.delenv(env_k, raising=False)
    web_routes._STATS_CACHE.clear()
    polyglot_index._MEM_INDEX_CACHE.clear()
    lease_requests.clear_waiters(clear_all=True)
    return {"tmp": tmp_path, "bg": bg_dir, "brain": brain_dir, "data": data_dir, "cfg": cfg_dir, "ws_a": ws_a, "ws_b": ws_b}


def _mcp_call(client: TestClient, req_id: int, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    resp = client.post(
        f"/{_SECRET}/mcp",
        json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": tool_name, "arguments": arguments}},
    )
    assert resp.status_code == 200
    blocks = resp.json()["result"]["content"]
    return json.loads(blocks[0]["text"])


def _extract_elem_tag(html_text: str, elem_id: str) -> str:
    m = re.search(rf"<[^>]*\bid\s*=\s*(['\"]){re.escape(elem_id)}\1[^>]*>", html_text, flags=re.I)
    assert m, f"Missing element #{elem_id}"
    return m.group(0)


def _elem_classes(tag: str) -> set[str]:
    m = re.search(r"\bclass\s*=\s*(['\"])(.*?)\1", tag, flags=re.I | re.S)
    return set(m.group(2).split()) if m else set()


def _parse_boot_auth(html_text: str) -> dict[str, Any]:
    m = re.search(r"window\.__AGY_BOOT_AUTH\s*=\s*(\{.*?\});", html_text)
    assert m, "Missing window.__AGY_BOOT_AUTH"
    return json.loads(m.group(1))


def _set_recovery_ip_env(monkeypatch: pytest.MonkeyPatch, allowed_ips: str = "127.0.0.1", password: str = "recovery-pass-493") -> None:
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", allowed_ips)
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", password)


def test_v493_lease_only_all_14_private_tools_and_models_gate(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify all 14 private MCP tools require nxl_ leases, list_models_and_agents gating, and expiry codes."""
    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50001)) as client:
        req_id = 1
        for tool_name, base_args in _PRIVATE_TOOL_ARGS:
            for auth_args in ({}, {"spoken_passphrase": "open sesame"}, {"lease_token": "not-an-nxl-token"}):
                res = _mcp_call(client, req_id, tool_name, {**base_args, **auth_args})
                req_id += 1
                assert res.get("ok") is False and res.get("locked") is True, f"{tool_name} allowed {auth_args}"
                assert res.get("status") == "LEASE_REQUIRED", f"{tool_name} returned {res}"

        # Public ASCII view of list_models_and_agents works without a lease; json/skills/rules require lease
        pub_res = _mcp_call(client, req_id, "list_models_and_agents", {"style": "ascii", "include_skills": False, "include_rules": False})
        req_id += 1
        assert pub_res.get("ok") is True and pub_res.get("style") == "ascii" and "ascii_models_report" in pub_res
        for gated_args in (
            {"style": "json", "include_skills": False, "include_rules": False},
            {"style": "ascii", "include_skills": True, "include_rules": False},
            {"style": "ascii", "include_skills": False, "include_rules": True},
        ):
            denied = _mcp_call(client, req_id, "list_models_and_agents", gated_args)
            req_id += 1
            assert denied.get("status") == "LEASE_REQUIRED"

        t0 = 1_765_000_000.0
        issued = session_leases.issue_session_lease(
            sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A,
            duration_hours=4, revisit_seconds=900, now=t0,
        )
        tok = issued["token"]

        # Untouched revisit expiry when now >= revisit_expires_at (t0 + 900.0)
        rev_untouched = session_leases.validate_scoped_lease(sandbox["bg"], tok, target_project_id=_PID_A, target_session_id=_CONV_A, now=t0 + 900.0, touch=False)
        assert rev_untouched["ok"] is False and rev_untouched["code"] == "LEASE_REVISIT_EXPIRED"

        monkeypatch.setattr(session_leases.time, "time", lambda: t0 + 10.0)
        ok_models = _mcp_call(client, req_id, "list_models_and_agents", {"style": "json", "include_skills": True, "include_rules": True, "lease_token": tok})
        assert ok_models.get("ok") is True and ("models" in ok_models or "agents" in ok_models)

        # Slid revisit expiry when now >= revisit_expires_at (touched at t0 + 10.0 -> slid to t0 + 910.0)
        rev_chk = session_leases.validate_scoped_lease(sandbox["bg"], tok, target_project_id=_PID_A, target_session_id=_CONV_A, now=t0 + 910.0, touch=False)
        assert rev_chk["ok"] is False and rev_chk["code"] == "LEASE_REVISIT_EXPIRED"
        monkeypatch.setattr(session_leases.time, "time", lambda: t0 + 910.0)
        assert json.loads(tools_session.unlock_sessions(lease_token=tok))["status"] == "LEASE_REVISIT_EXPIRED"
        assert json.loads(tools_workspace.ask_workspace_readonly(question="check", lease_token=tok))["status"] == "LEASE_REVISIT_EXPIRED"

        # Max expiry when now >= expires_at
        max_chk = session_leases.validate_scoped_lease(sandbox["bg"], tok, target_project_id=_PID_A, target_session_id=_CONV_A, now=t0 + 14400.0, touch=False)
        assert max_chk["ok"] is False and max_chk["code"] == "LEASE_EXPIRED"
        monkeypatch.setattr(session_leases.time, "time", lambda: t0 + 14400.0)
        assert json.loads(tools_session.list_saved_sessions(lease_token=tok))["status"] == "LEASE_EXPIRED"


def test_v493_timers_concurrent_chats_isolation_and_storage_hygiene(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify timer allowlists/clamping, concurrent 1-chat-to-1-lease approval, isolated revocation, and disk hygiene."""
    assert session_leases.ALLOWED_LEASE_HOURS == (1, 2, 4, 8, 12)
    assert session_leases.ALLOWED_REVISIT_SECONDS == (900, 1800, 3600, 7200, 14400)
    assert session_leases.get_lease_defaults(sandbox["bg"]) == {"max_duration_hours": 4, "revisit_seconds": 3600}

    (sandbox["bg"] / "session_leases.json").write_text(
        json.dumps({"version": 1, "defaults": {"max_duration_hours": 2, "revisit_seconds": 14400}, "leases": []}),
        encoding="utf-8",
    )
    assert session_leases.get_lease_defaults(sandbox["bg"]) == {"max_duration_hours": 2, "revisit_seconds": 14400}

    (sandbox["bg"] / "session_leases.json").write_text(
        json.dumps({"version": 1, "defaults": {"max_duration_hours": 99, "revisit_seconds": 99999}, "leases": []}),
        encoding="utf-8",
    )
    assert session_leases.get_lease_defaults(sandbox["bg"]) == {"max_duration_hours": 4, "revisit_seconds": 3600}

    _set_recovery_ip_env(monkeypatch, "127.0.0.1", "v493-admin-pass")
    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50002)) as client:
        v_resp = client.post("/web/api/auth/verify", json={"password": "v493-admin-pass"})
        assert v_resp.status_code == 200
        d_post = client.post("/web/api/leases/defaults", json={"max_duration_hours": 8, "revisit_seconds": 900})
        assert d_post.status_code == 200 and d_post.json()["max_duration_hours"] == 8 and d_post.json()["revisit_seconds"] == 900
        d_w2 = client.post("/web/api/leases/defaults", json={"max_duration_hours": 2, "revisit_seconds": 14400})
        assert d_w2.status_code == 200 and d_w2.json()["max_duration_hours"] == 2 and d_w2.json()["revisit_seconds"] == 14400
        assert client.post("/web/api/leases/defaults", json={"revisit_seconds": 99999}).status_code == 400
        assert client.post("/web/api/leases/defaults", json={"max_duration_hours": 99}).status_code == 400

        def _request_via_unlock(label: str) -> dict[str, Any]:
            holder: dict[str, Any] = {}
            th = threading.Thread(
                target=lambda: holder.update({"res": json.loads(tools_session.unlock_sessions(request_lease_session=_CONV_A, caller_project="Alpha Core", chat_label=label, reason=f"Need {label}"))}),
                daemon=True,
            )
            th.start()
            req_rec: dict[str, Any] | None = None
            for _ in range(80):
                reqs = client.get("/web/api/leases/requests").json().get("requests") or []
                req_rec = next((r for r in reqs if r.get("chat_label") == label), None)
                if req_rec is not None:
                    break
                time.sleep(0.02)
            assert req_rec is not None and len(req_rec["match_code"]) == 4
            assert set(req_rec["match_code"]).issubset(set(lease_requests.MATCH_CODE_ALPHABET))
            ap = client.post(f"/web/api/leases/requests/{req_rec['request_id']}/respond", json={"action": "approve", "revisit_seconds": 900})
            assert ap.status_code == 200 and ap.json()["ok"] is True
            th.join(timeout=5.0)
            assert not th.is_alive()
            return holder["res"]

        res_a = _request_via_unlock("Chat A")
        res_b = _request_via_unlock("Chat B")
        tok_a, tok_b = res_a["token"], res_b["token"]
        assert tok_a.startswith("nxl_") and tok_b.startswith("nxl_") and tok_a != tok_b
        assert res_a["lease"]["lease_id"] != res_b["lease"]["lease_id"]

        active = client.get("/web/api/leases").json()["leases"]
        labels = {x["chat_label"]: x for x in active}
        assert "Chat A" in labels and "Chat B" in labels
        assert labels["Chat A"]["session_id"] == _CONV_A and labels["Chat B"]["session_id"] == _CONV_A
        assert labels["Chat A"]["revisit_window_s"] == 900

        # Revoke ONLY Chat A via lock_bridge; Chat B stays active
        lock_a = json.loads(tools_session.lock_bridge(lease_token=tok_a))
        assert lock_a["ok"] is True and lock_a["locked"] is True
        assert json.loads(tools_session.unlock_sessions(lease_token=tok_a))["status"] == "LEASE_REVOKED"
        ok_b = json.loads(tools_session.unlock_sessions(lease_token=tok_b))
        assert ok_b["ok"] is True and ok_b["lease"]["chat_label"] == "Chat B"

        leases_raw = (sandbox["bg"] / "session_leases.json").read_text(encoding="utf-8")
        reqs_raw = (sandbox["bg"] / "lease_requests.json").read_text(encoding="utf-8")
        assert tok_a not in leases_raw and tok_b not in leases_raw
        assert tok_a not in reqs_raw and tok_b not in reqs_raw
        leases_doc = json.loads(leases_raw)
        assert all("token_digest" in rec and "token_prefix" in rec for rec in leases_doc["leases"])
        for fname in ("session_leases.json", "lease_requests.json", "passkeys.json", "web_sessions.json"):
            assert hygiene.is_sensitive_filename(fname) is True


def test_v493_zero_auto_minting_read_handoff_and_home_project_scope(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify read_handoff scope, session_ids append without TTL extension, virtual URI allow/block, and relay auth."""
    t0 = time.time()
    ro_tok = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_only", now=t0,
    )["token"]
    denied_ro = json.loads(handoff.send_handoff_and_resume(
        research_markdown="# Blocked\nRead-only cannot handoff.", caller_project="Alpha Core", lease_token=ro_tok,
    ))
    assert denied_ro["ok"] is False and denied_ro["status"] == "LEASE_SCOPE_DENIED"

    rh_issued = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_handoff", duration_hours=4, now=t0,
    )
    rh_tok, orig_exp = rh_issued["token"], rh_issued["lease"]["expires_at"]
    monkeypatch.setattr(
        handoff, "_post_bridge",
        lambda payload: {"ok": True, "conversation_id": _CONV_SPAWN, "project_id": _PID_A, "project_name": "Alpha Core", "workspace_path": str(sandbox["ws_a"])},
    )
    h_res = json.loads(handoff.send_handoff_and_resume(
        research_markdown="# Feature Update\nShip scoped handoff.", resume_headless=True, create_new_session=True,
        caller_project="Alpha Core", project_name="Alpha Core", lease_token=rh_tok,
    ))
    assert h_res["ok"] is True and h_res["conversation_id"] == _CONV_SPAWN and "scoped_lease" not in h_res
    after_lease = session_leases.validate_lease_token_only(sandbox["bg"], rh_tok, touch=False)["lease"]
    assert _CONV_SPAWN in after_lease["session_ids"] and after_lease["expires_at"] == orig_exp
    assert json.loads(tools_session.load_session_into_gemini(_CONV_SPAWN, lease_token=rh_tok))["ok"] is True

    cross_h = json.loads(handoff.send_handoff_and_resume(
        research_markdown="# Cross Project", caller_project="Beta Platform", lease_token=rh_tok,
    ))
    assert cross_h["ok"] is False and cross_h["status"] == "LEASE_SCOPE_MISMATCH"

    # Home-project ask_workspace_readonly virtual URIs allowed vs blocked
    for allowed_uri in ("polyglot:map", "polyglot:search:alpha_helper", "outline:src/app.py", "symbol:src/app.py#alpha_helper", "workflow:baseline", "transcript:latest", "brain:task.md"):
        ws_ok = json.loads(tools_workspace.ask_workspace_readonly(question=f"Read {allowed_uri}", file_subpath=allowed_uri, lease_token=ro_tok))
        assert ws_ok["ok"] is True, f"Expected {allowed_uri} to succeed, got {ws_ok}"
    for blocked_uri in ("telemetry:stats", "polyglot:handoffs:all", f"brain:{_CONV_B}/task.md"):
        ws_blk = json.loads(tools_workspace.ask_workspace_readonly(question=f"Read {blocked_uri}", file_subpath=blocked_uri, lease_token=ro_tok))
        assert ws_blk["ok"] is False and ws_blk["status"] == "LEASE_SCOPE_MISMATCH", f"{blocked_uri} -> {ws_blk}"

    # Home-project filtering across list_saved_sessions, get_session_tree, manage_background_run
    sess_list = json.loads(tools_session.list_saved_sessions(limit=20, lease_token=ro_tok))
    assert sess_list["ok"] is True and all(s.get("project_id") == _PID_A for s in sess_list["sessions"])
    assert not any(s.get("conversation_id") == _CONV_B for s in sess_list["sessions"])

    tree_res = json.loads(tools_ops.get_session_tree(lease_token=ro_tok))
    assert tree_res["ok"] is True and all(p.get("project_id") == _PID_A for p in tree_res.get("projects", []))

    bg_sess = json.loads(tools_ops.manage_background_run(action="sessions", lease_token=ro_tok))
    assert bg_sess["ok"] is True and all(p.get("project_id") == _PID_A for p in bg_sess.get("projects", []))
    (sandbox["bg"] / "job-foreign01.json").write_text(json.dumps({"job_id": "job-foreign01", "project_id": _PID_B, "conversation_id": _CONV_B}), encoding="utf-8")
    assert json.loads(tools_ops.manage_background_run(action="status", job_id="job-foreign01", lease_token=ro_tok))["status"] == "LEASE_SCOPE_MISMATCH"

    # Relay tools: read_only can list/read but not mutate; read_write can post/mark for matching caller_project
    rw_tok = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_write", duration_hours=4, now=t0,
    )["token"]
    denied_post = json.loads(tools_relay.post_relay_message(
        caller_project="Alpha Core", to="@beta-platform", kind="FYI", area="relay", summary="Read-only blocked",
        what_and_why="Read-only lease cannot post relay", lease_token=ro_tok,
    ))
    assert denied_post["ok"] is False and denied_post["status"] == "LEASE_SCOPE_DENIED"
    post_r = json.loads(tools_relay.post_relay_message(
        caller_project="Alpha Core", to="@beta-platform", kind="FYI", area="relay", summary="Home lane note",
        what_and_why="Verify relay lease project check", lease_token=rw_tok,
    ))
    assert post_r["ok"] is True
    mid = post_r["message"]["id"]
    assert json.loads(tools_relay.list_relay_headers(caller_project="Alpha Core", unread_only=False, lease_token=ro_tok))["ok"] is True
    assert json.loads(tools_relay.read_relay_messages(caller_project="Alpha Core", ids=[mid], lease_token=ro_tok))["ok"] is True
    assert json.loads(tools_relay.mark_relay_status(caller_project="Alpha Core", ids=[mid], status="accepted", lease_token=rw_tok))["ok"] is True
    assert json.loads(tools_relay.list_relay_headers(caller_project="Beta Platform", lease_token=ro_tok))["status"] == "LEASE_SCOPE_MISMATCH"


def test_v493_nxl_token_scrubber_across_all_surfaces(sandbox: dict[str, Any]) -> None:
    """Verify fake nxl_ tokens are scrubbed from transcripts, brain docs, handoffs, relay, and webhooks."""
    leak = "nxl_SecretLeakToken1234567890"
    redacted = "[REDACTED_LEASE_TOKEN]"
    sdir = sandbox["brain"] / _CONV_A
    (sdir / "task.md").write_text(f"# Task\nLeaked token: {leak}\n", encoding="utf-8")
    (sdir / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"step_index": 2, "type": "PLANNER_RESPONSE", "created_at": "2026-12-03T12:05:00Z", "content": f"Token {leak} in log"}) + "\n",
        encoding="utf-8",
    )
    tok = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_handoff",
    )["token"]

    loaded_txt = tools_session.load_session_into_gemini(_CONV_A, lease_token=tok)
    assert leak not in loaded_txt and redacted in loaded_txt
    ws_txt = tools_workspace.ask_workspace_readonly(question="Read leaks", file_subpath="transcript:latest,brain:task.md", lease_token=tok)
    assert leak not in ws_txt and redacted in ws_txt

    h_txt = handoff.send_handoff_and_resume(
        research_markdown=f"# Audit\nDo not leak {leak} anywhere.", session_title=f"Audit {leak}",
        caller_project="Alpha Core", project_name="Alpha Core", lease_token=tok,
    )
    assert leak not in h_txt and redacted in h_txt
    h_obj = json.loads(h_txt)
    saved_md = Path(h_obj["handoff_file"]).read_text(encoding="utf-8")
    assert leak not in saved_md and redacted in saved_md
    tickets_raw = (sandbox["bg"] / "staged_handoffs" / "index.json").read_text(encoding="utf-8")
    assert leak not in tickets_raw and redacted in tickets_raw

    r_post = relay_store.post_relay_message(
        caller_project="Alpha Core", to="@beta-platform", kind="FYI", area="security",
        summary=f"Scrub {leak}", what_and_why=f"Verify {leak} is scrubbed safely", technical_nugget=f"tok={leak}",
    )
    assert leak not in json.dumps(r_post) and redacted in json.dumps(r_post)
    relay_disk = (sandbox["data"] / "relay_room.json").read_text(encoding="utf-8")
    assert leak not in relay_disk and redacted in relay_disk
    r_hdrs = tools_relay.list_relay_headers(caller_project="Alpha Core", unread_only=False, lease_token=tok)
    assert leak not in r_hdrs and redacted in r_hdrs
    r_read = tools_relay.read_relay_messages(caller_project="Alpha Core", ids=[r_post["message"]["id"]], lease_token=tok)
    assert leak not in r_read and redacted in r_read

    captured_bodies: list[bytes] = []
    webhook_notifier.save_webhook_config("https://hooks.example.com/v493", enabled=True, bg_dir=sandbox["bg"])

    class _FakeResp:
        status = 200
        def getcode(self) -> int: return 200
        def __enter__(self) -> "_FakeResp": return self
        def __exit__(self, *a: Any) -> None: pass

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(webhook_notifier.socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("93.184.216.34", 443))])
        class _Opener:
            def open(self, req: Any, timeout: float = 5.0) -> _FakeResp:
                captured_bodies.append(bytes(req.data or b""))
                return _FakeResp()
        mp.setattr(webhook_notifier.urllib.request, "build_opener", lambda *a, **kw: _Opener())
        wh_res = webhook_notifier.send_webhook_event({"event": "test", "secret": leak, "nested": [leak]}, bg_dir=sandbox["bg"])
    assert wh_res["ok"] is True and len(captured_bodies) == 1
    body_str = captured_bodies[0].decode("utf-8")
    assert leak not in body_str and redacted in body_str


@pytest.mark.asyncio
async def test_v493_recovery_ip_gate_passkey_only_and_media_hmac(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify unset/unapproved/spoofed IP passkey-only gate, trusted proxy CIDR, IPv4/IPv6, cookie vs MCP, and PATH_SECRET media HMAC."""
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "op-secret-pw")
    app = server.build_nexus_http_app(_SECRET)

    # 1. Unset AGY_RECOVERY_ALLOWED_IPS -> password controls omitted, calm setup note shown, verify/stats -> 403
    with TestClient(app, client=("127.0.0.1", 50010)) as c_unset:
        for path in ("/web", "/web/v9"):
            r = c_unset.get(path)
            assert r.status_code == 200
            assert "v9PasswordUnlockRow" not in r.text and "v9PassInput" not in r.text
            assert _parse_boot_auth(r.text)["password_allowed"] is False
            vary_vals = {v.strip().lower() for v in r.headers.get("vary", "").split(",") if v.strip()}
            assert {"accept-encoding", "cookie"}.issubset(vary_vals)
            assert "no-store" in r.headers.get("cache-control", "").lower()
            assert "hidden" not in _elem_classes(_extract_elem_tag(r.text, "v9RecoveryUnavailableNote"))
        assert c_unset.post("/web/api/auth/verify", json={"password": "op-secret-pw"}).json()["code"] == "RECOVERY_IP_NOT_ALLOWED"
        r_st = c_unset.get("/web/api/stats", headers={"X-Nexus-Passphrase": "op-secret-pw"})
        assert r_st.status_code == 403 and r_st.json()["code"] == "RECOVERY_IP_NOT_ALLOWED"

    # 2. Unapproved IPv4/IPv6 & XFF spoofing from untrusted peer
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1,::1,10.8.0.0/24,2001:db8:1::/48")
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.0.0.0/8,fd00::/8")
    for peer_ip, hdrs in (
        ("198.51.100.25", {}),
        ("198.51.100.25", {"X-Forwarded-For": "127.0.0.1"}),
        ("2001:db8:9::1", {"X-Forwarded-For": "::1"}),
    ):
        with TestClient(app, client=(peer_ip, 1234)) as c_bad:
            r_html = c_bad.get("/web/v9")
            assert "v9PasswordUnlockRow" not in r_html.text and _parse_boot_auth(r_html.text)["password_allowed"] is False
            r_ver = c_bad.post("/web/api/auth/verify", headers=hdrs, json={"password": "op-secret-pw"})
            assert r_ver.status_code == 403 and r_ver.json()["code"] == "RECOVERY_IP_NOT_ALLOWED"

    # 3. Trusted proxy forwarding unapproved vs approved IPv4/IPv6 CIDRs
    with TestClient(app, client=("10.2.3.4", 44321)) as c_proxy:
        r_unapp = c_proxy.get("/web/v9", headers={"X-Forwarded-For": "203.0.113.9"})
        assert "v9PasswordUnlockRow" not in r_unapp.text and _parse_boot_auth(r_unapp.text)["password_allowed"] is False
        assert c_proxy.post("/web/api/auth/verify", headers={"X-Forwarded-For": "203.0.113.9"}, json={"password": "op-secret-pw"}).status_code == 403

        r_app = c_proxy.get("/web/v9", headers={"X-Forwarded-For": "10.8.0.5"})
        assert _parse_boot_auth(r_app.text)["password_allowed"] is True
        assert c_proxy.post("/web/api/auth/verify", headers={"X-Forwarded-For": "10.8.0.5"}, json={"password": "op-secret-pw"}).status_code == 200

    with TestClient(app, client=("fd00::2", 44321)) as c_proxy6:
        assert _parse_boot_auth(c_proxy6.get("/web/v9", headers={"X-Forwarded-For": "2001:db8:1::42"}).text)["password_allowed"] is True
        assert c_proxy6.post("/web/api/auth/verify", headers={"X-Forwarded-For": "2001:db8:1::42"}, json={"password": "op-secret-pw"}).status_code == 200

    # 4. Direct 127.0.0.1 with plaintext AGY_RECOVERY_PASSWORD & AGY_RECOVERY_PASSWORD_HASH
    for env_setup in ({"AGY_RECOVERY_PASSWORD": "direct-pw"}, {"AGY_RECOVERY_PASSWORD_HASH": hashlib.sha256(b"hash-pw").hexdigest()}):
        monkeypatch.delenv("AGY_RECOVERY_PASSWORD", raising=False)
        monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)
        for k, v in env_setup.items():
            monkeypatch.setenv(k, v)
        pw_val = env_setup.get("AGY_RECOVERY_PASSWORD") or "hash-pw"
        with TestClient(app, client=("127.0.0.1", 50020)) as c_ok:
            r_page = c_ok.get("/web/v9")
            assert r_page.text.index('id="v9PasskeyUnlockRow"') < r_page.text.index('id="v9PasswordUnlockRow"')
            r_auth = c_ok.post("/web/api/auth/verify", json={"password": pw_val})
            assert r_auth.status_code == 200
            sc_hdr = r_auth.headers.get("set-cookie", "")
            assert "HttpOnly" in sc_hdr and "SameSite=Strict" in sc_hdr
            assert c_ok.get("/web/api/stats").status_code == 200
            assert c_ok.get("/web/api/leases").status_code == 200
            assert _mcp_call(c_ok, 1, "unlock_sessions", {})["status"] == "LEASE_REQUIRED"

    # 5. Media & gallery HMAC signing works with empty cfg.PASS_HASH via PATH_SECRET
    assert cfg.PASS_HASH == "" and recovery_auth.derive_media_hmac_key() != ""
    m_url = media.sign_media_url(f"brain:{_CONV_A}", "scratch/uploads_20261203_120000/01_shot.png", relative=True)
    g_url = session_gallery.sign_gallery_url(_CONV_A, relative=True)
    with TestClient(app, client=("127.0.0.1", 50030)) as c_media:
        assert c_media.get(m_url).status_code == 200
        assert c_media.get(g_url).status_code == 200


def test_v493_server_boot_and_stdio_without_pass_hash(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify HTTP app and server.py main() (--stdio and HTTP) boot cleanly without PASS_HASH."""
    assert "FATAL: PASS_HASH" not in (SRC_DIR / "agy_nexus" / "server.py").read_text(encoding="utf-8")
    assert cfg.PASS_HASH == ""

    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50040)) as client:
        assert client.get("/web").status_code == 200

    stdio_called: list[bool] = []
    monkeypatch.setattr(server, "_run_stdio_transport", lambda: stdio_called.append(True))
    monkeypatch.setattr(sys, "argv", ["agy-nexus-mcp", "--stdio"])
    server.main()
    assert stdio_called == [True]

    uvicorn_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(server, "PATH_SECRET", _SECRET)
    monkeypatch.setattr(server.uvicorn, "run", lambda app_obj, **kw: uvicorn_calls.append({"app": app_obj, **kw}))
    monkeypatch.setattr(sys, "argv", ["agy-nexus-mcp"])
    server.main()
    assert len(uvicorn_calls) == 1
