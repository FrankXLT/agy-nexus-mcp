"""tests/test_v541_monitor_leases_and_no_expiry.py — v5.4.1 monitor leases, No Expiry, and standing-fallback claim tests."""
from __future__ import annotations

import asyncio, functools, json, re, shutil, sqlite3, subprocess, sys, time
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, lease_discovery, lease_requests, polyglot_index, relay_store, server, session_leases, web_routes

_SECRET = "d1e2f3a4b5c60718293a4b5c6d7e8f90"
_PID_A, _PID_B = "50000000-0000-4000-8000-000000000001", "50000000-0000-4000-8000-000000000002"
_CONV_A, _CONV_A2, _CONV_B = "55555555-5555-4555-8555-555555555551", "55555555-5555-4555-8555-555555555552", "66666666-6666-4666-8666-666666666662"
_BRAIN_SECRET = "SECRET_BRAIN_TASK_DO_NOT_LEAK"


def _seed_session(
    data_dir: Path, conv_id: str, pid: str, title: str, ws_path: Path, *,
    step_count: int, mtime: str, create_table: bool = False,
    db_status: str = "IDLE", not_fully_idle: int = 0, transcript_line: dict[str, Any] | None = None,
) -> None:
    con = sqlite3.connect(str(data_dir / "conversation_summaries.db"))
    if create_table:
        con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, preview TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT)")
    con.execute("INSERT INTO conversation_summaries VALUES (?, ?, '', ?, ?, ?, ?, ?, 0, ?, '')", (conv_id, title, pid, db_status, step_count, mtime, not_fully_idle, json.dumps([f"file://{ws_path}"])))
    con.commit(); con.close()
    sdir = data_dir / "brain" / conv_id
    (sdir / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
    (sdir / "task.md").write_text(f"# {title}\n- [ ] {_BRAIN_SECRET}_{conv_id[:8]}\n", encoding="utf-8")
    (sdir / "walkthrough.md").write_text(f"# Walkthrough\n{_BRAIN_SECRET}_WALK_{conv_id[:8]}\n", encoding="utf-8")
    t_obj = transcript_line or {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": mtime, "content": f"{title} turn"}
    (sdir / ".system_generated" / "logs" / "transcript.jsonl").write_text(json.dumps(t_obj) + "\n", encoding="utf-8")


@pytest.fixture()
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create an isolated two-project sandbox for monitor lease, fallback, and fail-closed tests."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir, db_file = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration", data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)
    ws_a, ws_b = proj_dir / "alpha-core", proj_dir / "beta-platform"
    for pid, name, ws_p in ((_PID_A, "Alpha Core", ws_a), (_PID_B, "Beta Platform", ws_b)):
        ws_p.mkdir(parents=True, exist_ok=True)
        (ws_p / "README.md").write_text(f"# {name}\n", encoding="utf-8")
        (cfg_dir / "projects" / f"{pid}.json").write_text(json.dumps({"id": pid, "name": name, "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}), encoding="utf-8")
    _seed_session(data_dir, _CONV_A, _PID_A, "Alpha Pinned", ws_a, step_count=12, mtime="2026-12-16T08:00:00Z", create_table=True)
    _seed_session(data_dir, _CONV_A2, _PID_A, "Alpha Newer", ws_a, step_count=20, mtime="2026-12-16T10:00:00Z", db_status="CASCADE_RUN_STATUS_RUNNING", not_fully_idle=1, transcript_line={"step_index": 2, "status": "WAITING", "created_at": "2026-12-16T10:00:00Z", "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "echo _TRANSCRIPT_SECRET_CMD"}}]})
    _seed_session(data_dir, _CONV_B, _PID_B, "Beta Pinned", ws_b, step_count=9, mtime="2026-12-16T09:00:00Z")
    (bg_dir / "bg-api-job_alpha1.json").write_text(json.dumps({"job_id": "job_alpha1", "ok": True, "status": "completed", "task_kind": "verify", "model_key": "hydrogen", "project_id": _PID_A, "project_name": "Alpha Core", "workspace_path": str(ws_a), "applied_files": ["README.md"], "created_at": "2026-12-16T10:00:00Z"}), encoding="utf-8")
    attrs = {"AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file, "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks", "AGY_CONFIGURATION_DIR": cfg_ws_dir, "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir, "AGY_PRESENCE_DIR": data_dir / "presence", "STATE_FILE": bg_dir / "session_state.json"}
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("agy_nexus.") and mod is not None:
            for k, v in attrs.items():
                if hasattr(mod, k):
                    monkeypatch.setattr(mod, k, v)
    monkeypatch.delenv("AGY_PROJECT_GROUPS_FILE", raising=False)
    monkeypatch.setattr(cfg, "PASS_HASH", ""); monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    monkeypatch.setattr(cfg, "SESSION_STATE", {"unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [], "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0, "auto_resolved_calls": 0, "session_index_map": {}, "session_workspace_map": {}, "session_workspace_uris_map": {}, "session_project_map": {}, "session_title_map": {}})
    orig_caw = lease_requests.create_and_wait_lease_request

    @functools.wraps(orig_caw)
    def _fast_caw(*a: Any, **kw: Any) -> dict[str, Any]:
        kw.setdefault("timeout_s", 0.02)
        return orig_caw(*a, **kw)

    monkeypatch.setattr(lease_requests, "create_and_wait_lease_request", _fast_caw)
    web_routes._STATS_CACHE.clear(); polyglot_index._MEM_INDEX_CACHE.clear(); lease_requests.clear_waiters(clear_all=True)
    r1 = relay_store.post_relay_message(caller_project="Alpha Core", kind="FYI", area="monitor", summary="Alpha status ping", what_and_why="Cross-project alpha note", to="Beta Platform", config_dir=cfg_dir)
    r2 = relay_store.post_relay_message(caller_project="Beta Platform", kind="FYI", area="monitor", summary="Beta status ping", what_and_why="Cross-project beta note", to="Alpha Core", config_dir=cfg_dir)
    assert r1["ok"] and r2["ok"]
    return {"tmp": tmp_path, "bg": bg_dir, "brain": brain_dir, "ws_a": ws_a, "ws_b": ws_b, "relay_id": r1["message"]["id"]}


def _mcp(client: TestClient, req_id: int, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    resp = client.post(f"/{_SECRET}/mcp", json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": tool, "arguments": args}})
    assert resp.status_code == 200
    return json.loads(resp.json()["result"]["content"][0]["text"])


def _run_web_req(path: str, *, method: str = "GET", headers: list[tuple[bytes, bytes]] | None = None, body: bytes = b"", raw_qs: str = "", client: tuple[str, int] = ("127.0.0.1", 50000)) -> tuple[bool, int, dict[str, str], bytes]:
    hdrs, sent, body_sent = headers or [], [], False
    scope = {"type": "http", "method": method, "path": path, "scheme": "http", "client": client, "headers": hdrs, "query_string": raw_qs.encode("latin-1")}

    async def receive() -> dict[str, Any]:
        nonlocal body_sent
        if body_sent:
            return {"type": "http.disconnect"}
        body_sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    handled = asyncio.run(web_routes.handle_web_request(scope, receive, send, WEB_DIR, path.rstrip("/"), method, hdrs, raw_qs=raw_qs))
    if not sent:
        return handled, 0, {}, b""
    start = next(m for m in sent if m["type"] == "http.response.start")
    return handled, int(start["status"]), {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


def _run_node_cjs(tmp_path: Path, filename: str, script_body: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for v5.4.1 frontend VM tests"
    runner = tmp_path / filename
    runner.write_text(script_body, encoding="utf-8")
    proc = subprocess.run([node_bin, str(runner)], capture_output=True, text=True, check=False, timeout=10)
    assert proc.returncode == 0, f"Node harness {filename} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


def test_v541_standing_fallback_write_upgrade_newer_session_and_guards(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Confirm expired timed lease backed by standing can claim write_upgrade for a newer same-project session while peer/cross-project fail closed."""
    bg, t0 = sandbox["bg"], 1_765_800_000.0
    monkeypatch.setattr(time, "time", lambda: t0)
    stand = session_leases.issue_session_lease(bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, standing=True, scope="read_only", chat_label="StandA", now=t0)
    timed_a = session_leases.issue_session_lease(bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, duration_hours=1, revisit_seconds=900, scope="read_only", chat_label="TimedA", now=t0)
    timed_a2 = session_leases.issue_session_lease(bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A2, duration_hours=1, revisit_seconds=900, scope="read_only", chat_label="TimedA2", now=t0)
    beta = session_leases.issue_session_lease(bg, project_id=_PID_B, project_name="Beta Platform", session_id=_CONV_B, standing=True, scope="read_only", chat_label="StandB", now=t0)
    stand_z = session_leases.issue_session_lease(bg, project_id=_PID_B, project_name="Beta Platform", session_id="", standing=True, scope="read_only", chat_label="StandZ", now=t0)
    timed_z = session_leases.issue_session_lease(bg, project_id=_PID_B, project_name="Beta Platform", session_id="", duration_hours=1, revisit_seconds=900, scope="read_only", chat_label="TimedZ", now=t0)
    stand_tok, stand_id = stand["token"], stand["lease"]["lease_id"]
    timed_tok, timed_id, timed_a2_tok = timed_a["token"], timed_a["lease"]["lease_id"], timed_a2["token"]

    monkeypatch.setattr(time, "time", lambda: t0 + 950.0)
    assert session_leases.validate_scoped_lease(bg, timed_tok, require_session=False, allow_standing_fallback=False, touch=False)["code"] == "LEASE_REVISIT_EXPIRED"
    fb = session_leases.validate_scoped_lease(bg, timed_tok, require_session=False, allow_standing_fallback=True, touch=False)
    assert fb["ok"] is True and fb["lease"]["lease_id"] == stand_id and fb["lease"]["fallback_from_lease_id"] == timed_id

    pend = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, target_session=_CONV_A2, scope="read_write", reason="Upgrade newer peer session", bg_dir=bg))
    assert pend["status"] == "PENDING_TIMEOUT" and pend["request_kind"] == "write_upgrade"
    rid = pend["request_id"]
    rec = next((r for r in lease_requests.list_pending_lease_requests(bg) if r["request_id"] == rid), None)
    assert rec is not None and rec["session_id"] == _CONV_A2 and rec["upgrade_from_lease_id"] == timed_id

    assert lease_requests.respond_lease_request(rid, "approve", duration_hours=2, scope="read_write", bg_dir=bg)["ok"] is True
    claimed = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, request_lease_session=rid, bg_dir=bg))
    assert claimed["ok"] is True and claimed["status"] == "APPROVED" and claimed["lease"]["session_id"] == _CONV_A2 and claimed["lease"]["scope"] == "read_write" and claimed["token"] != timed_tok

    pend_stand = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=stand_tok, scope="read_write", reason="StandA step-up", bg_dir=bg))
    rid_stand = pend_stand["request_id"]
    assert lease_requests.respond_lease_request(rid_stand, "approve", duration_hours=2, scope="read_write", bg_dir=bg)["ok"] is True
    hijack = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_a2_tok, request_lease_session=rid_stand, bg_dir=bg))
    assert hijack["ok"] is False and hijack["status"] == "LEASE_SCOPE_MISMATCH"
    cross_proj = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=beta["token"], request_lease_session=rid, bg_dir=bg))
    assert cross_proj["ok"] is False and cross_proj["status"] == "LEASE_SCOPE_MISMATCH"

    assert session_leases.revoke_lease(bg, beta["lease"]["lease_id"])["ok"] is True
    pend_z = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=stand_z["token"], scope="read_write", reason="StandZ step-up", bg_dir=bg))
    rid_z = pend_z["request_id"]
    assert lease_requests.respond_lease_request(rid_z, "approve", duration_hours=2, scope="read_write", bg_dir=bg)["ok"] is True
    hijack_z = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_z["token"], request_lease_session=rid_z, bg_dir=bg))
    assert hijack_z["ok"] is False and hijack_z["status"] == "LEASE_SCOPE_MISMATCH"


def test_v541_monitor_lease_minting_scope_rejection_and_no_expiry(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify non-expiring cross-project monitor minting, standing+write/handoff rejection, 30d survival, and revoke."""
    bg, t0, auth_hdrs = sandbox["bg"], 1_765_850_000.0, [(b"authorization", f"Bearer {_SECRET}".encode("utf-8"))]
    monkeypatch.setattr(time, "time", lambda: t0)

    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        p1 = _mcp(client, 1, "unlock_sessions", {"request_lease_session": "discover", "standing": True, "scope": "read_only", "chat_label": "MonitorCold"})
        assert p1["status"] == "PENDING_TIMEOUT" and p1["discovery_mode"] is True
        assert lease_requests.respond_lease_request(p1["request_id"], "approve", scope="read_only", standing=True, bg_dir=bg)["ok"] is True
        c1 = _mcp(client, 2, "unlock_sessions", {"request_lease_session": p1["request_id"]})
        mon_tok, mon_lease = c1["token"], c1["lease"]
        assert c1["ok"] is True and c1["status"] == "APPROVED" and mon_lease["discovery"] is True and mon_lease["standing"] is True and mon_lease["mounted"] is False
        assert mon_lease["scope"] == "read_only" and mon_lease["duration_hours"] == 0 and mon_lease["revisit_window_s"] == 0 and mon_lease["expires_at"] is None and mon_lease["revisit_expires_at"] is None

        p2 = _mcp(client, 3, "unlock_sessions", {"request_lease_session": "discover", "scope": "read_only", "chat_label": "MonitorHttp"})
        _, st, _, rb = _run_web_req(f"/web/api/leases/requests/{p2['request_id']}/respond", method="POST", headers=auth_hdrs + [(b"content-type", b"application/json")], body=json.dumps({"action": "approve", "scope": "read_only", "standing": True}).encode("utf-8"))
        assert st == 200 and json.loads(rb)["ok"] is True
        l2 = _mcp(client, 4, "unlock_sessions", {"request_lease_session": p2["request_id"]})["lease"]
        assert l2["discovery"] is True and l2["standing"] is True and l2["mounted"] is False and l2["scope"] == "read_only" and l2["duration_hours"] == 0 and l2["revisit_window_s"] == 0 and l2["expires_at"] is None and l2["revisit_expires_at"] is None

        for bad_sc in ("read_write", "read_handoff"):
            rej_u = _mcp(client, 5, "unlock_sessions", {"request_lease_session": _CONV_A, "caller_project": "Alpha Core", "standing": True, "scope": bad_sc})
            assert rej_u["ok"] is False and rej_u["status"] == "INVALID_LEASE_SCOPE"
            rej_r = lease_requests.create_and_wait_lease_request(caller_project="Alpha Core", session_identifier=_CONV_A, reason="bad", scope=bad_sc, standing=True, bg_dir=bg)
            assert rej_r["ok"] is False and rej_r["status"] == "INVALID_LEASE_SCOPE"
            with pytest.raises(ValueError, match="read_only"):
                session_leases.issue_session_lease(bg, project_id=_PID_A, session_id=_CONV_A, scope=bad_sc, standing=True, now=t0)

        for mode in ("explicit", "omitted", "http_explicit", "http_omitted"):
            rid_rw = lease_requests.create_and_wait_lease_request(caller_project="Alpha Core", session_identifier=_CONV_A, reason=f"rw-{mode}", scope="read_write", standing=False, bg_dir=bg)["request_id"]
            if mode in ("explicit", "omitted"):
                with pytest.raises(ValueError, match="read_only"):
                    lease_requests.respond_lease_request(rid_rw, "approve", scope=("read_write" if mode == "explicit" else None), standing=True, bg_dir=bg)
            else:
                payload = {"action": "approve", "standing": True, **({"scope": "read_write"} if mode == "http_explicit" else {})}
                _, bad_st, _, _ = _run_web_req(f"/web/api/leases/requests/{rid_rw}/respond", method="POST", headers=auth_hdrs + [(b"content-type", b"application/json")], body=json.dumps(payload).encode("utf-8"))
                assert bad_st == 400

    mon_id = mon_lease["lease_id"]
    for delta in (7 * 86400.0, 30 * 86400.0):
        monkeypatch.setattr(time, "time", lambda d=delta: t0 + d)
        assert mon_id in {l["lease_id"] for l in session_leases.list_active_leases(bg, now=t0 + delta)}
        chk = session_leases.validate_lease_token_only(bg, mon_tok, now=t0 + delta, touch=True)
        assert chk["ok"] is True and chk["lease"]["standing"] is True and chk["lease"]["discovery"] is True

    assert session_leases.revoke_lease(bg, mon_id)["ok"] is True
    rev = session_leases.validate_lease_token_only(bg, mon_tok, touch=False)
    assert rev["ok"] is False and rev["code"] == "LEASE_REVOKED"


def test_v541_unmounted_monitor_queries_antimutation_and_fail_closed(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify unmounted monitor cross-project queries, anti-mutation, zero brain reads, and LEASE_NOT_MOUNTED gates."""
    bg, brain_dir, relay_id = sandbox["bg"], sandbox["brain"], sandbox["relay_id"]
    mon_tok = session_leases.issue_session_lease(bg, discovery=True, standing=True, scope="read_only", chat_label="Monitor")["token"]

    def _assert_unmounted() -> None:
        st = session_leases.validate_lease_token_only(bg, mon_tok, touch=False)
        assert st["ok"] is True and st["lease"]["mounted"] is False and st["lease"]["discovery"] is True and st["lease"]["standing"] is True and st["lease"]["project_id"] == ""

    def _assert_no_secrets(payload_or_raw: dict[str, Any] | str, label: str) -> None:
        raw = payload_or_raw if isinstance(payload_or_raw, str) else json.dumps(payload_or_raw)
        for bad in (_BRAIN_SECRET, "_TRANSCRIPT_SECRET_CMD", "task_preview", "pending_approval"):
            assert bad not in raw, f"{bad!r} leaked in {label}"

    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        u_cp = _mcp(client, 1, "unlock_sessions", {"lease_token": mon_tok, "caller_project": "Alpha Core"})
        u_sq = _mcp(client, 2, "unlock_sessions", {"lease_token": mon_tok, "search_query": "alpha"})
        assert u_cp["ok"] is True and u_cp["mounted"] is False and u_sq["ok"] is True and u_sq["mounted"] is False
        _assert_no_secrets(u_sq, "unlock_sessions(search_query)")
        _assert_unmounted()

        t_all = _mcp(client, 3, "get_session_tree", {"lease_token": mon_tok})
        t_flt = _mcp(client, 4, "get_session_tree", {"lease_token": mon_tok, "project_filter": "Alpha Core"})
        t_st = _mcp(client, 5, "get_session_tree", {"lease_token": mon_tok, "include_stats": True})
        assert t_all["ok"] and t_all["mounted"] is False and t_all["projects_count"] == 2
        assert t_flt["ok"] and t_flt["mounted"] is False and t_flt["projects_count"] == 1
        assert t_st["ok"] and t_st["mounted"] is False and "ascii_mobile_report" in t_st
        for lbl, tp in (("get_session_tree(all)", t_all), ("get_session_tree(filter)", t_flt), ("get_session_tree(stats)", t_st)):
            _assert_no_secrets(tp, lbl)

        brain_reads, orig_read_text = [], Path.read_text

        def _guarded_read_text(self: Path, *a: Any, **kw: Any) -> str:
            if brain_dir in self.parents and self.name in ("task.md", "walkthrough.md"):
                brain_reads.append(str(self))
            return orig_read_text(self, *a, **kw)

        monkeypatch.setattr(Path, "read_text", _guarded_read_text)
        ls_resp = client.post(f"/{_SECRET}/mcp", json={"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "list_saved_sessions", "arguments": {"lease_token": mon_tok, "limit": 10}}})
        assert ls_resp.status_code == 200
        ls_raw = ls_resp.json()["result"]["content"][0]["text"]
        ls = json.loads(ls_raw)
        assert ls["ok"] is True and ls["mounted"] is False and ls["discovery_mode"] is True and ls["top_session_detail"] == {}
        assert "task_content" not in ls_raw and "walkthrough_preview" not in ls_raw
        _assert_no_secrets(ls_raw, "list_saved_sessions")
        titles = {s["title"]: s for s in ls["sessions"]}
        assert "Alpha Pinned" in titles and "Beta Pinned" in titles and titles["Alpha Pinned"]["step_count"] == 12 and titles["Beta Pinned"]["status"] == "IDLE"
        assert not any(p.endswith("walkthrough.md") for p in brain_reads)

        for idx, act in enumerate(("status", "stats", "session_tree", "list"), start=10):
            res = _mcp(client, idx, "manage_background_run", {"action": act, "lease_token": mon_tok})
            assert res["ok"] is True
            if act in ("status", "session_tree"):
                _assert_no_secrets(res, f"manage_background_run({act})")
            for job in res.get("background_api_jobs") or []:
                assert "applied_files" not in job and "workspace_path" not in job

        for idx, cp in enumerate(("", "All Projects", "Alpha Core"), start=20):
            rh = _mcp(client, idx, "list_relay_headers", {"caller_project": cp, "unread_only": False, "lease_token": mon_tok})
            assert rh["ok"] is True and rh["mounted"] is False and rh["discovery_mode"] is True and len(rh["headers"]) >= 1
        _assert_unmounted()

        gated_calls = [
            ("ask_workspace_readonly", {"question": "What is here?", "lease_token": mon_tok}),
            ("inspect_git_diff", {"lease_token": mon_tok}),
            ("inspect_visual_artifacts", {"targets": "#01", "lease_token": mon_tok}),
            ("load_session_into_gemini", {"session_identifier": _CONV_A, "lease_token": mon_tok}),
            ("manage_background_run", {"action": "tail", "job_id": _CONV_A, "lease_token": mon_tok}),
            ("manage_background_run", {"action": "stop", "job_id": _CONV_A, "lease_token": mon_tok}),
            ("manage_background_run", {"action": "api_run", "prompt": "check", "lease_token": mon_tok}),
            ("read_relay_messages", {"caller_project": "Alpha Core", "ids": [relay_id], "lease_token": mon_tok}),
            ("mark_relay_status", {"caller_project": "Alpha Core", "ids": [relay_id], "status": "accepted", "lease_token": mon_tok}),
            ("post_relay_message", {"caller_project": "Alpha Core", "to": "Beta Platform", "kind": "FYI", "area": "test", "summary": "hi", "what_and_why": "hi", "lease_token": mon_tok}),
            ("send_handoff_and_resume", {"research_markdown": "## Goal\nTest", "session_identifier": _CONV_A, "lease_token": mon_tok}),
            ("list_models_and_agents", {"lease_token": mon_tok}),
        ]
        for idx, (tool, args) in enumerate(gated_calls, start=30):
            err = _mcp(client, idx, tool, args)
            assert err["ok"] is False and err.get("status") == "LEASE_NOT_MOUNTED", f"{tool}({args}) -> {err}"
        _assert_unmounted()


_VM_NODE_HARNESS = r"""
const assert = require("assert"), vm = require("vm");
function makeClassList(n) {
  const s = new Set();
  return {
    add(c) { String(c || "").split(/\s+/).filter(Boolean).forEach((x) => s.add(x)); n._cls = [...s].join(" "); },
    remove(c) { String(c || "").split(/\s+/).filter(Boolean).forEach((x) => s.delete(x)); n._cls = [...s].join(" "); },
    toggle(c, f) { const on = f === undefined ? !s.has(c) : Boolean(f); on ? s.add(c) : s.delete(c); n._cls = [...s].join(" "); return on; },
    contains(c) { return s.has(c); },
  };
}
function matchSel(node, sel) {
  return sel.split(",").map((p) => p.trim()).some((part) => {
    const am = /^\[([^=\]]+)(?:="([^"]*)")?\]$/.exec(part);
    if (am) return node.getAttribute(am[1]) !== null && (am[2] === undefined || node.getAttribute(am[1]) === am[2]);
    if (part.startsWith(".")) return node.classList.contains(part.slice(1)) || String(node.className || "").split(/\s+/).includes(part.slice(1));
    return node.tagName === part.toUpperCase();
  });
}
function makeNode(tag, elems) {
  const n = {
    tagName: String(tag || "div").toUpperCase(), _id: "", _cls: "", className: "", textContent: "", value: "",
    attrs: {}, dataset: new Proxy({}, { set(t, k, v) { t[k] = String(v); return true; } }),
    children: [], parentNode: null, disabled: false, checked: false, hidden: false, open: false, _ev: {},
    get lastChild() { return this.children[this.children.length - 1] || null; },
    appendChild(c) { if (!c) return c; c.parentNode = this; this.children.push(c); return c; },
    append(...xs) { xs.forEach((x) => { if (x && typeof x === "object") this.appendChild(x); }); },
    setAttribute(k, v) {
      this.attrs[k] = String(v);
      if (k === "id") { this._id = String(v); elems[this._id] = this; }
      if (k.startsWith("data-")) this.dataset[k.slice(5).replace(/-([a-z0-9])/g, (_, ch) => ch.toUpperCase())] = String(v);
    },
    getAttribute(k) {
      if (k in this.attrs) return this.attrs[k];
      const dp = k.startsWith("data-") ? k.slice(5).replace(/-([a-z0-9])/g, (_, ch) => ch.toUpperCase()) : "";
      return dp && this.dataset[dp] !== undefined ? String(this.dataset[dp]) : null;
    },
    removeAttribute(k) { delete this.attrs[k]; },
    addEventListener(t, fn) { (this._ev[t] = this._ev[t] || []).push(fn); },
    dispatch(t, ev = {}) { (this._ev[t] || []).forEach((fn) => fn(Object.assign({ target: this, preventDefault() {} }, ev))); },
    closest(sel) { let cur = this; while (cur) { if (matchSel(cur, sel)) return cur; cur = cur.parentNode; } return null; },
    querySelectorAll(sel) { const out = []; (function walk(r) { for (const c of r.children || []) { if (matchSel(c, sel)) out.push(c); walk(c); } })(this); return out; },
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
    showModal() { this.open = true; }, close() { this.open = false; },
  };
  n.classList = makeClassList(n);
  Object.defineProperty(n, "id", { get() { return this._id; }, set(v) { this._id = String(v || ""); if (this._id) elems[this._id] = this; } });
  Object.defineProperty(n, "options", { get() { return this.children.filter((c) => c.tagName === "OPTION"); } });
  return n;
}
const baseGlobals = () => ({ Date, Math, Array, Object, Boolean, Number, String, JSON, Error, RegExp, URLSearchParams, encodeURIComponent, Set, Map, Promise, console, Uint8Array, atob: (s) => Buffer.from(s, "base64").toString("binary"), btoa: (s) => Buffer.from(s, "binary").toString("base64"), setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {}, navigator: {} });
"""


def test_v541_budgets_and_no_expiry_approval_ui_node_vm(tmp_path: Path) -> None:
    """Verify HTML/CSS/line budgets and No Expiry pill toggle flows in approve.html and v9_notifications.js."""
    approve_bytes = (WEB_DIR / "approve.html").read_bytes()
    assert len(approve_bytes) < 15360
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert 'data-v9-lease-duration="0"' in v9_html and "No Expiry" in v9_html
    for css in V9_DIR.glob("*.css"):
        assert "!important" not in css.read_text(encoding="utf-8"), f"Found !important in {css.name}"
    for p in (*SRC_DIR.glob("*.py"), *V9_DIR.glob("*.js"), *V9_DIR.glob("*.css"), V9_DIR / "index.html", WEB_DIR / "approve.html", REPO_ROOT / "docs" / "WORKFLOWS.md", *(REPO_ROOT / "docs" / "workflows").glob("*.md")):
        assert len(p.read_text(encoding="utf-8").splitlines()) <= 500, f"{p.relative_to(REPO_ROOT)} exceeds 500 lines"

    approve_js = re.findall(r"<script>([\s\S]*?)</script>", approve_bytes.decode("utf-8"))[-1]
    notif_js = (V9_DIR / "v9_notifications.js").read_text(encoding="utf-8")
    vm_script = _VM_NODE_HARNESS + f"""
const discReq = {{ request_id: "lreq_disc1", match_code: "D1S2", request_kind: "discovery", discovery: true, scope: "read_only", reason: "Browse", remaining_s: 900 }};
const rwReq = {{ request_id: "lreq_rw1", match_code: "W1R2", request_kind: "session", project_name: "Alpha Core", scope: "read_write", reason: "Edit", remaining_s: 900 }};
function runApprove(req, afterFn) {{
  const elems = {{}}, posts = [];
  for (const [id, tag] of [["v9AuthOverlay","section"],["v9AuthDesc","p"],["v9PasskeyUnlockRow","div"],["v9PasskeyUnlockBtn","button"],["v9PasskeySupportNote","p"],["v9RecoveryUnavailableNote","p"],["v9PasswordUnlockRow","div"],["v9UnlockForm","form"],["v9PassInput","input"],["v9UnlockBtn","button"],["v9AuthStatus","div"],["v9AppShell","section"],["reqP","div"],["codeV","strong"],["dl","dl"],["scopeS","select"],["coRow","label"],["coChk","input"],["durR","div"],["idlR","div"],["reqSt","div"],["denyB","button"],["appB","button"],["doneP","div"],["doneT","h2"],["doneS","p"],["doneB","button"]]) {{
    const nd = makeNode(tag, elems); nd.id = id;
    if (id === "durR" || id === "idlR") nd.appendChild(makeNode("div", elems));
  }}
  const ctx = vm.createContext({{
    ...baseGlobals(), window: null, globalThis: null, location: {{ pathname: "/web/approve", search: "?lease_request=" + req.request_id, hash: "" }},
    document: {{ createElement: (t) => makeNode(t, elems), getElementById: (i) => elems[i] || null, querySelectorAll: () => [] }},
    fetch: (_u, o) => {{ if (o?.body) posts.push(JSON.parse(o.body)); return Promise.resolve({{ ok: true, status: 200, json: async () => ({{ ok: true, requests: [req] }}) }}); }},
    __AGY_BOOT_AUTH: {{ unlocked: true, pending_lease_requests: [req] }},
  }});
  ctx.window = ctx; ctx.globalThis = ctx;
  vm.runInContext({json.dumps(approve_js)}, ctx);
  afterFn(elems, posts);
}}
runApprove(discReq, (e, posts) => {{
  const noExp = e.durR.querySelectorAll("[data-dur]").find((b) => b.dataset.dur === "0");
  assert.strictEqual(noExp.textContent, "No Expiry");
  assert.ok(e.scopeS.options.find((o) => o.value === "standing_read_only").textContent.includes("Standing Read-Only Discovery"));
  e.reqP.dispatch("click", {{ target: noExp }});
  assert.strictEqual(e.scopeS.value, "standing_read_only");
  assert.ok(e.idlR.classList.contains("off"));
  assert.ok(e.idlR.querySelectorAll("[data-idle]").every((b) => b.disabled));
  assert.strictEqual(e.appB.textContent, "Approve Standing");
  assert.strictEqual(e.dl.children[4].children[1].textContent, "Until revoked");
  e.appB.dispatch("click");
  assert.deepStrictEqual(posts[0], {{ action: "approve", scope: "read_only", standing: true }});
}});
runApprove(rwReq, (e) => {{
  const noExp = e.durR.querySelectorAll("[data-dur]").find((b) => b.dataset.dur === "0");
  assert.strictEqual(noExp.disabled, true);
  e.scopeS.value = "read_handoff"; e.scopeS.dispatch("change");
  assert.strictEqual(noExp.disabled, true);
}});
const nElems = {{}};
for (const [id, tag] of [["v9LeaseApprovalDialog","dialog"],["v9ApprovalMatchCode","strong"],["v9ApprovalProject","dd"],["v9ApprovalSession","dd"],["v9ApprovalReason","dd"],["v9ApprovalStatus","div"],["v9ApprovalChatLabel","dd"],["v9ApprovalScopeSelect","select"],["v9ApprovalExpiry","dd"],["v9ApprovalDurationRow","div"],["v9ApprovalIdleRow","div"],["v9ApprovalCoissueRow","label"],["v9ApprovalCoissueStanding","input"],["v9ApprovalCloseBtn","button"],["v9ApprovalApproveBtn","button"]]) {{
  const nd = makeNode(tag, nElems); nd.id = id;
  if (id === "v9ApprovalScopeSelect") for (const v of ["standing_read_only","read_only","read_write","read_handoff"]) {{ const o = makeNode("option", nElems); o.value = v; nd.appendChild(o); }}
}}
for (const h of [2, 4, 8, 0]) {{ const b = makeNode("button", nElems); b.setAttribute("data-v9-lease-duration", String(h)); b.textContent = h ? h + "h" : "No Expiry"; nElems.v9ApprovalDurationRow.appendChild(b); }}
for (const s of [3600, 7200, 14400]) {{ const b = makeNode("button", nElems); b.setAttribute("data-v9-lease-idle", String(s)); nElems.v9ApprovalIdleRow.appendChild(b); }}
nElems.v9ApprovalApproveBtn.setAttribute("data-v9-lease-action", "approve");
nElems.v9LeaseApprovalDialog.append(nElems.v9ApprovalScopeSelect, nElems.v9ApprovalDurationRow, nElems.v9ApprovalIdleRow, nElems.v9ApprovalApproveBtn);
const nCtx = vm.createContext({{ ...baseGlobals(), window: null, globalThis: null, location: {{ pathname: "/web", search: "", hash: "" }}, document: {{ readyState: "complete", createElement: (t) => makeNode(t, nElems), getElementById: (i) => nElems[i] || null, addEventListener() {{}}, querySelector: () => null }}, fetch: () => Promise.resolve({{ ok: true, status: 200, json: async () => ({{ ok: true }}) }}) }});
nCtx.window = nCtx; nCtx.globalThis = nCtx;
vm.runInContext({json.dumps(notif_js)}, nCtx);
nCtx.V9.state = {{ unlocked: true, demoMode: false }};
nCtx.V9.Notifications.openApprovalModal(discReq, true);
const noExpV9 = nElems.v9ApprovalDurationRow.querySelectorAll("[data-v9-lease-duration]").find((b) => b.getAttribute("data-v9-lease-duration") === "0");
assert.strictEqual(noExpV9.disabled, false);
noExpV9.dispatch("click");
assert.strictEqual(nElems.v9ApprovalScopeSelect.value, "standing_read_only");
assert.ok(nElems.v9ApprovalIdleRow.classList.contains("is-disabled"));
assert.strictEqual(nElems.v9ApprovalApproveBtn.textContent, "Approve Standing");
assert.strictEqual(nElems.v9ApprovalExpiry.textContent, "Until revoked");
nCtx.V9.Notifications.openApprovalModal(rwReq, true);
assert.strictEqual(noExpV9.disabled, true);
nElems.v9ApprovalScopeSelect.value = "read_handoff"; nElems.v9ApprovalScopeSelect.dispatch("change");
assert.strictEqual(noExpV9.disabled, true);
console.log(JSON.stringify({{ ok: true, approvalUi: true }}));
"""
    assert _run_node_cjs(tmp_path, "v541_approval_vm.cjs", vm_script) == {"ok": True, "approvalUi": True}


def test_v541_settings_active_leases_badges_node_vm(tmp_path: Path) -> None:
    """Verify Active Leases cards render All Projects, No Expiry, Active until revoked, and Revoke in primary and fallback renderers."""
    lease_ui_js = (V9_DIR / "v9_lease_ui.js").read_text(encoding="utf-8")
    passkeys_js = (V9_DIR / "v9_passkeys.js").read_text(encoding="utf-8")
    vm_script = _VM_NODE_HARNESS + f"""
const sampleLeases = [
  {{ lease_id: "lease_mon1", discovery: true, standing: true, mounted: false, project_id: "", scope: "read_only", chat_label: "All Monitor" }},
  {{ lease_id: "lease_st1", discovery: false, standing: true, mounted: true, project_id: {_PID_A!r}, project_name: "Alpha Core", scope: "read_only", chat_label: "StandAlpha" }},
];
function checkRendered(host) {{
  const mon = host.querySelector('[data-lease-id="lease_mon1"]'), st = host.querySelector('[data-lease-id="lease_st1"]');
  assert.ok(mon && st);
  assert.strictEqual(mon.getAttribute("data-lease-mode"), "monitor");
  assert.strictEqual(mon.querySelector('[data-lease-scope="all-projects"]').textContent, "All Projects");
  assert.strictEqual(mon.querySelector('[data-lease-expiry="none"]').textContent, "No Expiry");
  assert.ok(mon.querySelector(".v9-pk-sub").textContent.includes("Active until revoked"));
  assert.strictEqual(mon.querySelector('[data-v9-revoke-lease="lease_mon1"]').textContent, "Revoke");
  assert.strictEqual(mon.querySelectorAll("[data-v9-lease-edit-scope]").length, 0);
  assert.strictEqual(st.querySelector('[data-lease-expiry="none"]').textContent, "No Expiry");
}}
const uiElems = {{}};
for (const id of ["v9LeaseTierSummary", "v9LeasesList"]) {{ const nd = makeNode("div", uiElems); nd.id = id; }}
const uiCtx = vm.createContext({{ ...baseGlobals(), window: null, globalThis: null, location: {{ pathname: "/web", search: "", hash: "" }}, document: {{ createElement: (t) => makeNode(t, uiElems), getElementById: (i) => uiElems[i] || null }} }});
uiCtx.window = uiCtx; uiCtx.globalThis = uiCtx;
vm.runInContext({json.dumps(lease_ui_js)}, uiCtx);
uiCtx.V9.LeaseUI.renderLeaseSection({{ leases: sampleLeases, standing_count: 2, timed_count: 0 }});
checkRendered(uiElems.v9LeasesList);

const pkElems = {{}};
for (const id of ["v9LeasesList", "v9LeaseDefaultsRow", "v9LeaseRequestStatus", "v9LeasesStatus"]) {{ const nd = makeNode("div", pkElems); nd.id = id; }}
const pkCtx = vm.createContext({{ ...baseGlobals(), window: null, globalThis: null, location: {{ pathname: "/web", search: "", hash: "" }}, document: {{ readyState: "complete", createElement: (t) => makeNode(t, pkElems), getElementById: (i) => pkElems[i] || null, addEventListener() {{}}, querySelector: () => null }}, fetch: () => Promise.resolve({{ ok: true, status: 200, json: async () => ({{ ok: true }}) }}) }});
pkCtx.window = pkCtx; pkCtx.globalThis = pkCtx;
vm.runInContext({json.dumps(passkeys_js)}, pkCtx);
pkCtx.V9.Passkeys.renderLeaseList(sampleLeases);
checkRendered(pkElems.v9LeasesList);
console.log(JSON.stringify({{ ok: true, monitorMode: true }}));
"""
    assert _run_node_cjs(tmp_path, "v541_leases_vm.cjs", vm_script) == {"ok": True, "monitorMode": True}


def test_v541_standalone_unregistered_checkout_handoff_scope(tmp_path: Path, sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify send_handoff_and_resume succeeds on an unregistered repo outside AGY_PROJECTS_DIR while blocking foreign paths."""
    from agy_nexus.handoff import send_handoff_and_resume
    for p in (sandbox["tmp"] / "cfg" / "projects").glob("*.json"): p.unlink()
    ext_repo, foreign_repo = tmp_path / "runner" / "work" / "agy-nexus-mcp", tmp_path / "runner" / "work" / "other-repo"
    for d in (ext_repo, foreign_repo): d.mkdir(parents=True, exist_ok=True); (d / "README.md").write_text("# repo\n", encoding="utf-8")
    cid, bg = "77777777-7777-4777-8777-777777777777", sandbox["bg"]
    (sandbox["brain"] / cid).mkdir(parents=True, exist_ok=True)
    (ext_repo / "docs").mkdir(parents=True, exist_ok=True)
    (ext_repo / "docs" / "WORKFLOWS.md").write_text("# WF\n## Common Terms\n- **Check**: Verify.\n## WF-01 — Check\n1. Run.\n", encoding="utf-8")
    monkeypatch.setitem(cfg.SESSION_STATE.setdefault("active_contexts", {}), cid, {"project_id": "agy-nexus-mcp", "project_name": "", "workspace": str(ext_repo)})
    monkeypatch.setitem(cfg.SESSION_STATE.setdefault("session_project_map", {}), cid, "agy-nexus-mcp")
    monkeypatch.setitem(cfg.SESSION_STATE.setdefault("session_workspace_map", {}), cid, str(ext_repo))
    tok = session_leases.issue_session_lease(bg, project_id="agy-nexus-mcp", project_name="", session_id=cid, scope="read_handoff", workspace_path=str(ext_repo))["token"]
    ok_res = json.loads(send_handoff_and_resume(research_markdown="## User Goal\nVerify staging on standalone checkout.\n\n## End-to-End User Workflows\n- WF-01: User stages handoff.", workflow_ids="WF-01", session_identifier=cid, lease_token=tok, resume_headless=False))
    assert ok_res["ok"] is True and ok_res["status"] == "STAGED_ONLY", f"ok_res={ok_res}"
    bad_ext = json.loads(send_handoff_and_resume(research_markdown="# Foreign Check\nBlock cross repo.", workspace_path=str(foreign_repo), lease_token=tok, resume_headless=False))
    assert bad_ext["ok"] is False and bad_ext["status"] in ("OUTSIDE_ALLOWED_ROOTS", "LEASE_SCOPE_MISMATCH")
    bad_ws = json.loads(send_handoff_and_resume(research_markdown="# Foreign Pillar\nBlock alpha.", workspace_path=str(sandbox["ws_a"]), lease_token=tok, resume_headless=False))
    assert bad_ws["ok"] is False and bad_ws["status"] == "LEASE_SCOPE_MISMATCH"
    from agy_nexus.routing import resolve_lease_workspace
    sym_ws = tmp_path / "sym_link" / "agy-nexus-mcp"; sym_ws.parent.mkdir(parents=True, exist_ok=True); sym_ws.symlink_to(foreign_repo)
    assert resolve_lease_workspace({"mounted": True, "project_id": "agy-nexus-mcp", "workspace_path": str(sym_ws)}) == ""
    monkeypatch.setitem(cfg.SESSION_STATE["session_workspace_map"], cid, str(sym_ws))
    monkeypatch.setitem(cfg.SESSION_STATE["active_contexts"], cid, {"project_id": "agy-nexus-mcp", "project_name": "", "workspace": str(sym_ws)})
    assert resolve_lease_workspace({"mounted": True, "project_id": "agy-nexus-mcp", "session_id": cid}) == ""
    assert resolve_lease_workspace({"mounted": True, "project_id": "agy-nexus-mcp", "session_id": cid, "workspace_path": str(ext_repo)}) == str(ext_repo.resolve())

