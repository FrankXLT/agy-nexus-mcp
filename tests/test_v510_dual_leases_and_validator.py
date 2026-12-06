"""tests/test_v510_dual_leases_and_validator.py — AGY-Nexus v5.1.0 Pillar 1 Dual Leases & Validator Polish."""
from __future__ import annotations

import asyncio, json, sqlite3, subprocess, sys, threading, time
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR = REPO_ROOT / "src", REPO_ROOT / "web"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    config as cfg, handoff, handoff_queue_store, lane_guard, lease_policy, lease_requests,
    notifications_web_api, passkey_auth, passkey_store, praxis_relay, relay_bus, relay_schema,
    relay_store, retirement, session_leases, session_status, sessions as sess_mod, stats,
    tools_ops, tools_praxis, tools_relay, tools_session, web_auth_routes, web_routes,
    workflow_baseline, workflow_gate,
)
from agy_nexus.lane_guard import CANONICAL_OAW_PROJECTS

_SECRET = "bearer-path-secret-v510"
_PID_A = "a97e4c10-2600-4a91-8b2c-1e75c90a0301"
_PID_B = "a97e4c10-2600-4a91-8b2c-1e75c90a0303"
_CONV_A1 = "11111111-1111-4111-8111-111111111111"
_CONV_A2 = "22222222-2222-4222-8222-222222222222"
_CONV_B1 = "33333333-3333-4333-8333-333333333333"
_BEARER_HDRS = [(b"authorization", f"Bearer {_SECRET}".encode("ascii")), (b"host", b"127.0.0.1:8765")]


def _setup_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)
    ws_a = proj_dir / CANONICAL_OAW_PROJECTS[_PID_A]["slug"]
    ws_b = proj_dir / CANONICAL_OAW_PROJECTS[_PID_B]["slug"]
    for pid, ws_p in ((_PID_A, ws_a), (_PID_B, ws_b)):
        ws_p.mkdir(parents=True, exist_ok=True)
        for args in (("init",), ("config", "user.name", "Bot"), ("config", "user.email", "bot@example.com")):
            subprocess.run(["git", "-C", str(ws_p), *args], capture_output=True, check=True)
        (ws_p / "README.md").write_text(f"# {pid}\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(ws_p), "add", "."], capture_output=True, check=True)
        subprocess.run(["git", "-C", str(ws_p), "commit", "-m", "init"], capture_output=True, check=True)
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": CANONICAL_OAW_PROJECTS[pid]["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
            encoding="utf-8",
        )
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT)")
    rows = [
        (_CONV_A1, "Alpha One", _PID_A, "IDLE", 0, ws_a),
        (_CONV_A2, "Alpha Two", _PID_A, "IDLE", 0, ws_a),
        (_CONV_B1, "Beta One", _PID_B, "IDLE", 0, ws_b),
    ]
    for cid, title, pid, status, nfi, ws_p in rows:
        con.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, 12, '2026-12-06T12:00:00Z', ?, 0, ?, '')", (cid, title, pid, status, nfi, json.dumps([f"file://{ws_p}"])))
        sdir = brain_dir / cid
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "task.md").write_text(f"# {title}\n", encoding="utf-8")
    con.commit()
    con.close()
    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": cfg_ws_dir, "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir,
        "STATE_FILE": tmp_path / "session_state.json",
    }
    for mod in (
        cfg, passkey_store, passkey_auth, web_auth_routes, notifications_web_api, session_leases,
        lease_policy, lease_requests, web_routes, relay_bus, relay_store, praxis_relay,
        handoff, handoff_queue_store, lane_guard, sess_mod, session_status, stats,
        tools_ops, tools_praxis, tools_relay, tools_session, workflow_gate,
    ):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    fresh_state = {
        "unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [],
        "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0,
        "auto_resolved_calls": 0, "session_index_map": {}, "session_workspace_map": {},
        "session_workspace_uris_map": {}, "session_project_map": {}, "session_project_name_map": {}, "session_title_map": {},
    }
    monkeypatch.setattr(cfg, "SESSION_STATE", fresh_state)
    monkeypatch.setattr(session_status, "SESSION_STATE", fresh_state)
    monkeypatch.setattr(tools_session, "SESSION_STATE", fresh_state)
    web_routes._STATS_CACHE.clear()
    lease_requests.clear_waiters(clear_all=True)
    return {"data": data_dir, "bg": bg_dir, "brain": brain_dir, "db": db_file, "ws_a": ws_a, "ws_b": ws_b}


def _web_req(path: str, *, method: str = "GET", headers: list[tuple[bytes, bytes]] | None = None, body_obj: dict[str, Any] | None = None) -> tuple[bool, int, dict[str, Any]]:
    hdrs = list(headers or _BEARER_HDRS)
    raw_body = json.dumps(body_obj).encode("utf-8") if body_obj is not None else b""
    scope = {"type": "http", "method": method, "path": path, "scheme": "http", "client": ("127.0.0.1", 55555), "headers": hdrs, "query_string": b""}
    sent: list[dict[str, Any]] = []
    sent_flag = False

    async def receive() -> dict[str, Any]:
        nonlocal sent_flag
        if sent_flag:
            return {"type": "http.disconnect"}
        sent_flag = True
        return {"type": "http.request", "body": raw_body, "more_body": False}

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    handled = asyncio.run(web_routes.handle_web_request(scope, receive, send, WEB_DIR, path.rstrip("/"), method, hdrs, raw_qs=""))
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return handled, int(start["status"]), json.loads(body.decode("utf-8"))


def test_coexisting_dual_leases_and_web_listing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    now0 = 1_765_000_000.0
    monkeypatch.setattr(session_leases.time, "time", lambda: now0)
    st = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        scope="read_only", chat_label="Chat Alpha", standing=True, now=now0,
    )
    rw = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        duration_hours=4, revisit_seconds=900, scope="read_write", chat_label="Chat Alpha", standing=False, now=now0,
    )
    assert st["ok"] and rw["ok"]
    assert st["lease"]["standing"] is True and st["lease"]["scope"] == "read_only" and st["lease"]["tier"] == "standing_read_only"
    assert st["lease"]["expires_at"] is None and st["lease"]["remaining_max_s"] is None
    assert rw["lease"]["standing"] is False and rw["lease"]["scope"] == "read_write" and rw["lease"]["tier"] == "timed_write"

    active = session_leases.list_active_leases(env["bg"], now=now0)
    assert len(active) == 2
    assert {item["lease_id"] for item in active} == {st["lease"]["lease_id"], rw["lease"]["lease_id"]}

    handled, code, payload = _web_req("/web/api/leases", method="GET")
    assert handled and code == 200 and payload["ok"] is True
    assert payload["standing_count"] == 1 and payload["timed_count"] == 1
    by_id = {item["lease_id"]: item for item in payload["leases"]}
    assert by_id[st["lease"]["lease_id"]]["standing"] is True
    assert by_id[rw["lease"]["lease_id"]]["standing"] is False


def test_coissue_on_direct_post_and_request_approval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    # 1. Direct POST /web/api/leases with also_standing_read_only=True
    handled, code, direct = _web_req(
        "/web/api/leases", method="POST",
        body_obj={"project_id": _PID_A, "session_id": _CONV_A1, "project_name": "AGY Nexus MCP", "scope": "read_write", "duration_hours": 4, "revisit_seconds": 1800, "chat_label": "Web Coissue", "also_standing_read_only": True},
    )
    assert handled and code == 200 and direct["ok"] is True
    assert direct["lease"]["scope"] == "read_write" and direct["lease"]["standing"] is False
    assert session_leases.is_lease_token(direct.get("standing_token", ""))
    assert direct["standing_lease"]["standing"] is True and direct["standing_lease"]["scope"] == "read_only"

    # 2. Request approval via POST /web/api/leases/requests/<id>/respond with scope=read_write + also_standing_read_only=True
    waiter_out: dict[str, Any] = {}
    t = threading.Thread(
        target=lambda: waiter_out.update(lease_requests.create_and_wait_lease_request(
            caller_project="AGY Nexus MCP", session_identifier=_CONV_B1, reason="Need write + standing read",
            bg_dir=env["bg"], timeout_s=4.0, chat_label="Req Coissue", scope="read_only",
        )),
        daemon=True,
    )
    t.start()
    req_id = ""
    for _ in range(50):
        pending = lease_requests.list_pending_lease_requests(env["bg"])
        if pending:
            req_id = pending[0]["request_id"]
            break
        time.sleep(0.02)
    assert req_id, "Pending lease request was not persisted in time"

    h2, c2, resp = _web_req(
        f"/web/api/leases/requests/{req_id}/respond", method="POST",
        body_obj={"action": "approve", "scope": "read_write", "duration_hours": 4, "revisit_seconds": 900, "also_standing_read_only": True},
    )
    t.join(timeout=4.0)
    assert h2 and c2 == 200 and resp["ok"] is True
    assert resp["request"]["status"] == "APPROVED" and resp["request"]["scope"] == "read_write"
    assert resp.get("standing_lease_id") and resp["request"].get("standing_lease_id") == resp["standing_lease_id"]
    assert waiter_out.get("ok") is True and waiter_out["lease"]["scope"] == "read_write"

    active = session_leases.list_active_leases(env["bg"])
    b_leases = [it for it in active if it["project_id"] == _PID_B]
    assert len(b_leases) == 2
    assert any(it["standing"] is True and it["scope"] == "read_only" and it["lease_id"] == resp["standing_lease_id"] for it in b_leases)
    assert any(it["standing"] is False and it["scope"] == "read_write" for it in b_leases)


def test_expiry_fallback_vs_mutating_denial_and_revocation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    now_box = [1_765_000_000.0]
    monkeypatch.setattr(session_leases.time, "time", lambda: now_box[0])
    st = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        scope="read_only", chat_label="Fallback Chat", standing=True, now=now_box[0],
    )
    rh = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        duration_hours=1, revisit_seconds=900, scope="read_handoff", chat_label="Fallback Chat", standing=False, now=now_box[0],
    )
    st_tok, rh_tok, rh_lid = st["token"], rh["token"], rh["lease"]["lease_id"]
    # Post a valid relay note while read_handoff is still active so read_relay_messages has an ID
    posted = json.loads(tools_relay.post_relay_message(
        caller_project="AGY Nexus MCP", to="@oaw", kind="FYI", area="dual-leases",
        summary="Verify fallback read path", what_and_why="Checking dual lease fallback for read calls.", lease_token=rh_tok,
    ))
    assert posted["ok"] is True
    rly_id = posted["message"]["id"]

    # Expire revisit window on timed read_handoff lease (standing remains active)
    now_box[0] += 1200.0
    ok_fb, err_fb, lease_fb = lease_policy.require_mcp_lease(lease_token=rh_tok, bg_dir=env["bg"], caller_project="AGY Nexus MCP", allow_standing_fallback=True)
    assert ok_fb and err_fb is None and lease_fb is not None
    assert lease_fb["standing"] is True and lease_fb["fallback_used"] is True and lease_fb["fallback_from_code"] == "LEASE_REVISIT_EXPIRED"

    hdrs_res = json.loads(tools_relay.list_relay_headers(caller_project="AGY Nexus MCP", unread_only=False, lease_token=rh_tok))
    read_res = json.loads(tools_relay.read_relay_messages(caller_project="AGY Nexus MCP", ids=[rly_id], lease_token=rh_tok))
    assert hdrs_res["ok"] is True and read_res["ok"] is True

    # Mutating & handoff gates MUST fail closed once timed lease expires (and with standing token directly)
    for tok, expected_codes in ((rh_tok, ("LEASE_REVISIT_EXPIRED", "LEASE_EXPIRED")), (st_tok, ("LEASE_SCOPE_DENIED",))):
        p_err = json.loads(tools_relay.post_relay_message(caller_project="AGY Nexus MCP", to="@oaw", kind="FYI", area="dual-leases", summary="Should deny", what_and_why="Should deny mutating post after expiry.", lease_token=tok))
        m_err = json.loads(tools_relay.mark_relay_status(caller_project="AGY Nexus MCP", ids=[rly_id], status="accepted", lease_token=tok))
        h_err = json.loads(handoff.send_handoff_and_resume(research_markdown="Goal: check expiry denial.", caller_project="AGY Nexus MCP", lease_token=tok))
        o_err = json.loads(tools_ops.manage_background_run(action="api_run", prompt="verify", lease_token=tok))
        for res_err in (p_err, m_err, h_err, o_err):
            assert res_err["ok"] is False and res_err["status"] in expected_codes

    # Explicit revocation NEVER falls back onto standing read_only even for read-only calls
    rev = session_leases.revoke_lease(env["bg"], rh_lid, now=now_box[0])
    assert rev["ok"] is True
    ok_rev, err_rev, _ = lease_policy.require_mcp_lease(lease_token=rh_tok, bg_dir=env["bg"], caller_project="AGY Nexus MCP", allow_standing_fallback=True)
    assert not ok_rev and json.loads(err_rev)["status"] == "LEASE_REVOKED"
    assert json.loads(tools_relay.list_relay_headers(caller_project="AGY Nexus MCP", lease_token=rh_tok))["status"] == "LEASE_REVOKED"
    assert json.loads(tools_relay.read_relay_messages(caller_project="AGY Nexus MCP", ids=[rly_id], lease_token=rh_tok))["status"] == "LEASE_REVOKED"


def test_lock_bridge_vs_lock_all_and_standing_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    st_a = session_leases.issue_session_lease(env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP", scope="read_only", chat_label="Standing A", standing=True)
    rw_a = session_leases.issue_session_lease(env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP", duration_hours=4, revisit_seconds=900, scope="read_write", chat_label="Timed A", standing=False)
    st_b = session_leases.issue_session_lease(env["bg"], project_id=_PID_B, session_id=_CONV_B1, project_name="Quiet UI Skills", scope="read_only", chat_label="Standing B", standing=True)

    # Standing read_only works across different active conversations in SAME project_id, fails closed on FOREIGN project_id
    ok_a1, _, _ = lease_policy.require_mcp_lease(lease_token=st_a["token"], bg_dir=env["bg"], conv_id=_CONV_A1, caller_project="AGY Nexus MCP")
    ok_a2, _, _ = lease_policy.require_mcp_lease(lease_token=st_a["token"], bg_dir=env["bg"], conv_id=_CONV_A2, caller_project="AGY Nexus MCP")
    ok_b, err_b, _ = lease_policy.require_mcp_lease(lease_token=st_a["token"], bg_dir=env["bg"], conv_id=_CONV_B1)
    ok_fc, err_fc, _ = lease_policy.require_mcp_lease(lease_token=st_a["token"], bg_dir=env["bg"], caller_project="Quiet UI Skills")
    assert ok_a1 and ok_a2
    assert not ok_b and json.loads(err_b)["status"] == "LEASE_SCOPE_MISMATCH"
    assert not ok_fc and json.loads(err_fc)["status"] == "LEASE_SCOPE_MISMATCH"

    # lock_bridge revokes ONLY caller's timed token, leaving standing A and standing B active
    lb = json.loads(tools_session.lock_bridge(lease_token=rw_a["token"]))
    assert lb["ok"] is True and lb["revoked_lease_id"] == rw_a["lease"]["lease_id"]
    active_ids = {it["lease_id"] for it in session_leases.list_active_leases(env["bg"])}
    assert active_ids == {st_a["lease"]["lease_id"], st_b["lease"]["lease_id"]}

    # POST /web/api/leases/lock-all revokes all remaining leases including standing ones
    handled, code, lock_res = _web_req("/web/api/leases/lock-all", method="POST")
    assert handled and code == 200 and lock_res["ok"] is True and lock_res["revoked_leases"] == 2
    assert session_leases.list_active_leases(env["bg"]) == []


def test_retired_session_excluded_from_other_running_sessions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    retired_cid, live_cid = _CONV_A2, "44444444-4444-4444-8444-444444444444"
    con = sqlite3.connect(str(env["db"]))
    con.execute("UPDATE conversation_summaries SET status='CASCADE_RUN_STATUS_RUNNING', not_fully_idle=1 WHERE conversation_id = ?", (retired_cid,))
    con.execute("INSERT INTO conversation_summaries VALUES (?, 'Alpha Live Runner', ?, 'CASCADE_RUN_STATUS_RUNNING', 20, '2026-12-06T12:05:00Z', 1, 0, ?, '')", (live_cid, _PID_A, json.dumps([f"file://{env['ws_a']}"])))
    con.commit()
    con.close()
    # Seal retired_cid brain dir with RETIRED.json while leaving fresh files inside it
    (env["brain"] / retired_cid / "walkthrough.md").write_text("# Fresh recent edit\n", encoding="utf-8")
    retirement.record_session_retirement(retired_cid, env["brain"], final_commit_sha="deadbeef")
    (env["brain"] / live_cid).mkdir(parents=True, exist_ok=True)

    quick = session_status._get_selected_session_quick_status(_CONV_A1)
    others = quick.get("other_running_sessions") or []
    other_ids = {item["conversation_id"] for item in others}
    assert live_cid in other_ids and retired_cid not in other_ids


def test_everyday_wording_validator_polish(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_env(tmp_path, monkeypatch)
    allowed_samples = [
        "Upgraded bridge to v5.1.0 and 5.1.0-rc1 with faster 12.5ms startup latency.",
        "Updated spacing to 0.75rem across cards while keeping 99.9% uptime.",
        "Allowlist subnet 192.168.3.0/24 and verify local health on 127.0.0.1:8765 and localhost:8098.",
        "Checking status... waiting... still monitoring the rollout cleanly.",
    ]
    for sample in allowed_samples:
        clean, err = relay_schema.validate_what_and_why(sample)
        assert err is None and clean == sample
        prose = (
            "The operator reviews the dashboard release notes so users can confirm every health indicator stays green. "
            f"{sample} While checking the mobile view, the reader expects clear confirmation."
        )
        q_ok = workflow_baseline.evaluate_handoff_quality(prose, is_closeout=False)
        assert q_ok["is_plain_language_valid"] is True and q_ok["is_code_only_dump"] is False
        # Without goal/workflow headers (>= 18 words), benign tokens must NOT trigger code_markers
        bare_benign = f"Deployed release build to verify rollout metrics across active regions during maintenance window. {sample}"
        q_bare = workflow_baseline.evaluate_handoff_quality(bare_benign, is_closeout=False)
        assert q_bare["is_code_only_dump"] is False

    blocked_samples = [
        "Inspect /home/dev/file for details.",
        "Updated src/agy_nexus/stats.py to adjust totals.",
        r"Check C:\Users\dev\file for the exported artifact.",
        "Modified session_leases.py before restart.",
        "Bundled v9_app.js with the dashboard build.",
        "Do not leak secrets.env during deploy.",
    ]
    for bad in blocked_samples:
        val, err = relay_schema.validate_what_and_why(bad)
        assert val is None and err is not None and err["status"] == "RELAY_SCHEMA_INVALID"
        bad_long = f"Updated component configuration across the service workspace during routine engineering maintenance today. {bad}"
        q_bad = workflow_baseline.evaluate_handoff_quality(bad_long, is_closeout=False)
        assert q_bad["is_code_only_dump"] is True


def test_max_expiry_tools_ops_and_praxis_validator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    now_box = [1_765_000_000.0]
    monkeypatch.setattr(session_leases.time, "time", lambda: now_box[0])
    st = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        scope="read_only", chat_label="MaxExp", standing=True, now=now_box[0],
    )
    rw = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        duration_hours=1, revisit_seconds=900, scope="read_write", chat_label="MaxExp", standing=False, now=now_box[0],
    )
    # Advance past max duration_hours (1h = 3600s) -> LEASE_EXPIRED
    now_box[0] += 4000.0
    ok_ro, _, lease_ro = lease_policy.require_mcp_lease(lease_token=rw["token"], bg_dir=env["bg"], allow_standing_fallback=True)
    assert ok_ro and lease_ro is not None and lease_ro["fallback_from_code"] == "LEASE_EXPIRED"
    status_res = json.loads(tools_ops.manage_background_run(action="status", lease_token=rw["token"]))
    assert status_res["ok"] is True
    for act in ("stop", "export_notebook"):
        den_exp = json.loads(tools_ops.manage_background_run(action=act, lease_token=rw["token"]))
        den_st = json.loads(tools_ops.manage_background_run(action=act, lease_token=st["token"]))
        assert den_exp["ok"] is False and den_exp["status"] == "LEASE_EXPIRED"
        assert den_st["ok"] is False and den_st["status"] == "LEASE_SCOPE_DENIED"

    # End-to-end praxis_post_relay + send_handoff_and_resume everyday-wording checks
    good_msg = "Released v5.1.0-rc1 with 12.5ms latency, 0.75rem spacing, 99.9% uptime on 192.168.3.0/24 and localhost:8098 while checking status..."
    p_ok = json.loads(tools_praxis.praxis_post_relay(
        workspace=str(env["ws_a"]), to="@gemini", kind="FYI", area="polish",
        summary="Validator allows versions, units, CIDRs, localhost, ellipses", what_and_why=good_msg, conversation_id=_CONV_A1,
    ))
    assert p_ok["ok"] is True
    p_bad = json.loads(tools_praxis.praxis_post_relay(
        workspace=str(env["ws_a"]), to="@gemini", kind="FYI", area="polish",
        summary="Validator blocks paths", what_and_why="Inspect src/agy_nexus/stats.py and secrets.env before deploy.", conversation_id=_CONV_A1,
    ))
    assert p_bad["ok"] is False and p_bad["status"] == "RELAY_SCHEMA_INVALID"

    (env["ws_a"] / "docs").mkdir(exist_ok=True)
    (env["ws_a"] / "docs" / "WORKFLOWS.md").write_text("## WF-01 — Check Status\n- User opens dashboard.\n", encoding="utf-8")
    rh = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        duration_hours=1, revisit_seconds=900, scope="read_handoff", chat_label="HandoffVal", standing=False, now=now_box[0],
    )
    h_ok = json.loads(handoff.send_handoff_and_resume(
        research_markdown=f"# User Goal & Why\nSo users can confirm {good_msg}\n# What the User Sees, Taps & Expects\nUser taps status and sees 127.0.0.1:8765 healthy.\n",
        caller_project="AGY Nexus MCP", workflow_ids="WF-01", lease_token=rh["token"],
    ))
    assert h_ok["ok"] is True and h_ok["status"] == "STAGED_ONLY"


def test_timed_scope_enforcement_matrix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    ro = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        duration_hours=1, revisit_seconds=900, scope="read_only", chat_label="Timed RO", standing=False,
    )
    rw = session_leases.issue_session_lease(
        env["bg"], project_id=_PID_A, session_id=_CONV_A1, project_name="AGY Nexus MCP",
        duration_hours=1, revisit_seconds=900, scope="read_write", chat_label="Timed RW", standing=False,
    )
    ro_tok, rw_tok = ro["token"], rw["token"]

    posted = json.loads(tools_relay.post_relay_message(
        caller_project="AGY Nexus MCP", to="@oaw", kind="FYI", area="leases",
        summary="Timed read_write post succeeds", what_and_why="Verify read_write allows relay posting.", lease_token=rw_tok,
    ))
    assert posted["ok"] is True
    rly_id = posted["message"]["id"]
    marked = json.loads(tools_relay.mark_relay_status(
        caller_project="AGY Nexus MCP", ids=[rly_id], status="accepted", lease_token=rw_tok,
    ))
    assert marked["ok"] is True

    for tok in (ro_tok,):
        p_den = json.loads(tools_relay.post_relay_message(
            caller_project="AGY Nexus MCP", to="@oaw", kind="FYI", area="leases",
            summary="Timed read_only post denied", what_and_why="Verify timed read_only blocks relay posting.", lease_token=tok,
        ))
        m_den = json.loads(tools_relay.mark_relay_status(
            caller_project="AGY Nexus MCP", ids=[rly_id], status="accepted", lease_token=tok,
        ))
        assert p_den["ok"] is False and p_den["status"] == "LEASE_SCOPE_DENIED"
        assert m_den["ok"] is False and m_den["status"] == "LEASE_SCOPE_DENIED"

    h_den = json.loads(handoff.send_handoff_and_resume(
        research_markdown="Goal: verify read_write denied on handoff.", caller_project="AGY Nexus MCP", lease_token=rw_tok,
    ))
    o_den = json.loads(tools_ops.manage_background_run(action="api_run", prompt="verify", lease_token=rw_tok))
    assert h_den["ok"] is False and h_den["status"] == "LEASE_SCOPE_DENIED"
    assert o_den["ok"] is False and o_den["status"] == "LEASE_SCOPE_DENIED"


def test_web_standing_project_lease_and_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_env(tmp_path, monkeypatch)
    handled, code, ok_res = _web_req(
        "/web/api/leases", method="POST",
        body_obj={"standing": True, "scope": "read_only", "project_id": _PID_A},
    )
    assert handled and code == 200 and ok_res["ok"] is True
    assert ok_res["lease"]["standing"] is True and ok_res["lease"]["scope"] == "read_only" and ok_res["lease"]["session_id"] == ""
    loaded = json.loads(tools_session.load_session_into_gemini(session_identifier=_CONV_A1, lease_token=ok_res["token"]))
    assert loaded["ok"] is True and loaded["status"] == "LOADED" and loaded["conversation_id"] == _CONV_A1

    bad_bodies = [
        {"project_id": _PID_A, "session_id": _CONV_A1, "standing": "false", "scope": "read_only"},
        {"project_id": _PID_A, "session_id": _CONV_A1, "also_standing_read_only": "false", "scope": "read_write"},
        {"project_id": _PID_A, "standing": True, "scope": "read_handoff"},
    ]
    for bad in bad_bodies:
        h_bad, c_bad, res_bad = _web_req("/web/api/leases", method="POST", body_obj=bad)
        assert h_bad and c_bad == 400 and res_bad["ok"] is False


def test_retirement_traversal_and_symlink_safety(tmp_path: Path) -> None:
    brain_root = tmp_path / "brain"
    brain_root.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "RETIRED.json").write_text('{"ok": true}\n', encoding="utf-8")
    (brain_root / "symlink_sess").symlink_to(outside, target_is_directory=True)
    assert retirement.is_session_retired("../outside", brain_root) is False
    assert retirement.is_session_retired("symlink_sess", brain_root) is False

