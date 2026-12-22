"""tests/test_v540_pass7_mobile_replies_and_lease_window.py — Pass 7 Mobile Replies & 30m Lease Window Suite."""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    config as cfg,
    lease_discovery,
    lease_requests,
    polyglot_index,
    reply_guidance,
    server,
    session_leases,
    tools_relay,
    web_routes,
)

_SECRET = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
_RECOVERY_PW = "pass7-recovery-pw"
_PID_A = "10000000-0000-4000-8000-000000000001"
_PID_B = "10000000-0000-4000-8000-000000000002"
_CONV_A = "11111111-1111-4111-8111-111111111111"
_CONV_B = "22222222-2222-4222-8222-222222222222"
_PROJECTS = {
    _PID_A: {"name": "Alpha Core", "slug": "alpha-core"},
    _PID_B: {"name": "Beta Platform", "slug": "beta-platform"},
}


@pytest.fixture()
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create an isolated tmp_path sandbox with two projects, SQLite DB, brain dirs, and clean state."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)
    ws_a, ws_b = proj_dir / _PROJECTS[_PID_A]["slug"], proj_dir / _PROJECTS[_PID_B]["slug"]
    for pid, ws_p in ((_PID_A, ws_a), (_PID_B, ws_b)):
        ws_p.mkdir(parents=True, exist_ok=True)
        (ws_p / "README.md").write_text(f"# {_PROJECTS[pid]['name']}\n", encoding="utf-8")
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": _PROJECTS[pid]["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
            encoding="utf-8",
        )
    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, "
        "status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)"
    )
    for cid, title, pid, ws_p in ((_CONV_A, "Alpha Pass7 Session", _PID_A, ws_a), (_CONV_B, "Beta Pass7 Session", _PID_B, ws_b)):
        con.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, 'IDLE', 6, '2026-12-16T08:00:00Z', 0, 0, ?)", (cid, title, pid, json.dumps([f"file://{ws_p}"])))
        (brain_dir / cid).mkdir(parents=True, exist_ok=True)
        (brain_dir / cid / "task.md").write_text(f"# {title}\n", encoding="utf-8")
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
    for k in ("PASS_HASH", "AGY_RECOVERY_ALLOWED_IPS", "AGY_RECOVERY_PASSWORD", "AGY_RECOVERY_PASSWORD_HASH", "AGY_TRUSTED_PROXIES"):
        monkeypatch.delenv(k, raising=False)
    web_routes._STATS_CACHE.clear()
    polyglot_index._MEM_INDEX_CACHE.clear()
    lease_requests.clear_waiters(clear_all=True)
    return {"tmp": tmp_path, "bg": bg_dir, "data": data_dir, "cfg": cfg_dir, "ws_a": ws_a, "ws_b": ws_b}


def _extract_boot_auth(html_text: str) -> dict[str, Any]:
    """Parse window.__AGY_BOOT_AUTH JSON embedded in rendered HTML."""
    m = re.search(r"window\.__AGY_BOOT_AUTH\s*=\s*(\{.*?\});", html_text)
    assert m is not None, "Missing window.__AGY_BOOT_AUTH"
    return json.loads(m.group(1))


def test_pass7_two_speed_mobile_reply_and_tool_budget(sandbox: dict[str, Any]) -> None:
    """Verify reply_guidance exports, cfg.mcp.instructions budget/markers, and 15-tool tools/list ceiling."""
    _ = sandbox
    assert reply_guidance.ROADMAP_TALLY_FIELDS == ("Just finished", "Now", "Up next")
    assert reply_guidance.REPLY_MODE_ORDER == ("brainstorming", "handoff_launch", "status_checkin", "completed_closeout", "blocked_decision")
    assert set(reply_guidance.REPLY_MODE_SHAPES) == set(reply_guidance.REPLY_MODE_ORDER) | {"troubleshooting"}
    assert {"fast_scan", "bottom_layer", "identifiers", "typography", "tables", "roadmap_fields"} <= set(reply_guidance.MOBILE_ANTI_FATIGUE_RULES)
    for mode_key in reply_guidance.REPLY_MODE_ORDER:
        spec = reply_guidance.get_reply_mode_spec(mode_key)
        assert spec["id"] == mode_key and str(spec["summary"]).startswith("MODE ")
        guided = reply_guidance.build_mode_guidance(mode_key, "Pass 7 detail.")
        assert str(spec["summary"])[:40] in guided and "Pass 7 detail." in guided and reply_guidance.REPLY_PROMPT_GUIDANCE in guided
    assert reply_guidance.get_reply_mode_spec("handoff")["id"] == "handoff_launch"
    assert reply_guidance.get_reply_mode_spec("audit")["id"] == "troubleshooting"
    assert reply_guidance.get_reply_mode_spec("completed")["id"] == "completed_closeout" and reply_guidance.get_reply_mode_spec("blocked")["id"] == "blocked_decision"

    instr = cfg.mcp.instructions
    assert len(instr.encode("utf-8")) <= 4200
    assert all(m in instr for m in ("Brainstorming", "Handoff Launch", "Status Check-In", "Completed Closeout", "Blocked", "Next"))
    assert all(m in instr and m in reply_guidance.REPLY_PROMPT_GUIDANCE for m in ("Next", "Launch Card", "@Agy Nexus Mcp", "try ~10:08 PM"))
    assert all(m not in instr and m not in reply_guidance.REPLY_PROMPT_GUIDANCE for m in ("Key Details and Notes", "1-line Receipt"))
    for banned in ("show Wave Session IDs", "untruncated session_id"):
        assert banned not in instr and banned not in reply_guidance.REPLY_PROMPT_GUIDANCE

    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        r_tl = client.post(f"/{_SECRET}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r_tl.status_code == 200
        assert len(r_tl.content) <= 11500, f"tools/list exceeded 11500B: {len(r_tl.content)}"
        tools = r_tl.json()["result"]["tools"]
        assert len(tools) == 15
        for banned in ("show Wave Session IDs", "untruncated session_id"):
            assert banned not in r_tl.text


def test_pass7_tools_relay_mode_guidance_and_wire_budget(sandbox: dict[str, Any]) -> None:
    """Verify all 4 tools_relay tools stay <20480B and embed Two-Speed mode guidance."""
    issued = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A,
        duration_hours=4, revisit_seconds=3600, scope="read_write", chat_label="Relay Check",
    )
    rw_tok = issued["token"]

    raw_post = tools_relay.post_relay_message(
        caller_project="Alpha Core", to="@gemini", kind="FYI", area="pass7",
        summary="Verify two-speed relay guidance", what_and_why="Check wire cap and mode guidance", lease_token=rw_tok,
    )
    assert len(raw_post.encode("utf-8")) < 20480
    post_res = json.loads(raw_post)
    assert post_res["ok"] is True
    assert "MODE Handoff Launch:" in post_res["assistant_guidance"]
    assert reply_guidance.REPLY_PROMPT_GUIDANCE in post_res["assistant_guidance"]
    msg_id = post_res["message"]["id"]

    raw_hdrs = tools_relay.list_relay_headers(caller_project="Alpha Core", scope="all", unread_only=False, lease_token=rw_tok)
    raw_read = tools_relay.read_relay_messages(caller_project="Alpha Core", ids=[msg_id], lease_token=rw_tok)
    raw_mark = tools_relay.mark_relay_status(caller_project="Alpha Core", ids=[msg_id], status="accepted", lease_token=rw_tok)
    for raw in (raw_hdrs, raw_read, raw_mark):
        assert len(raw.encode("utf-8")) < 20480
        parsed = json.loads(raw)
        assert parsed["ok"] is True
        assert "MODE Status Check-In:" in parsed["assistant_guidance"]
        assert reply_guidance.REPLY_PROMPT_GUIDANCE in parsed["assistant_guidance"]


def test_pass7_approval_window_store_ttl_and_summary(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify 1800s approval window defaults, validation, TTL overrides, and status summary."""
    bg = sandbox["bg"]
    assert session_leases.DEFAULT_APPROVAL_WINDOW_SECONDS == 1800
    assert session_leases.ALLOWED_APPROVAL_WINDOW_SECONDS == (900, 1800, 3600)
    assert lease_requests.REQUEST_TTL_SECONDS == 1800.0
    assert session_leases.get_approval_window_seconds(bg) == 1800
    assert session_leases.get_lease_defaults(bg) == {"max_duration_hours": 4, "revisit_seconds": 3600}

    for bad in (True, False, 1200, 0, -900, "invalid"):
        with pytest.raises(ValueError):
            session_leases.set_approval_window_seconds(bg, bad)  # type: ignore[arg-type]

    for win in (900, 3600, 1800):
        assert session_leases.set_approval_window_seconds(bg, win) == win
        assert session_leases.get_approval_window_seconds(bg) == win
        assert set(session_leases.get_lease_defaults(bg)) == {"max_duration_hours", "revisit_seconds"}
        res = lease_requests.create_and_wait_lease_request(
            caller_project="Alpha Core", session_identifier=_CONV_A, reason=f"Window {win}s",
            bg_dir=bg, timeout_s=0.01, chat_label=f"Win-{win}",
        )
        assert res["status"] == "PENDING_TIMEOUT"
        summ = lease_requests.list_lease_request_status_summary(bg)
        rec = next(r for r in summ["pending"] if r["request_id"] == res["request_id"])
        assert rec["approval_window_seconds"] == win
        assert win - 5.0 <= (rec["expires_at"] - rec["created_at"]) <= win + 5.0
        assert lease_requests.respond_lease_request(res["request_id"], "deny", bg_dir=bg)["ok"] is True

    monkeypatch.setattr(lease_requests, "REQUEST_TTL_SECONDS", 0.15)
    exp_res = lease_requests.create_and_wait_lease_request(
        caller_project="Alpha Core", session_identifier=_CONV_A, reason="Short TTL override",
        bg_dir=bg, timeout_s=0.01, chat_label="ShortTTL",
    )
    assert exp_res["status"] == "PENDING_TIMEOUT"
    time.sleep(0.22)

    monkeypatch.setattr(lease_requests, "REQUEST_TTL_SECONDS", 1800.0)
    act_res = lease_requests.create_and_wait_lease_request(
        caller_project="Alpha Core", session_identifier=_CONV_A, reason="Active 30m window",
        bg_dir=bg, timeout_s=0.01, chat_label="ActiveWin",
    )
    summary = lease_requests.list_lease_request_status_summary(bg)
    assert summary["approval_window_seconds"] == 1800
    assert summary["active_count"] == 1 and len(summary["pending"]) == 1
    assert summary["pending"][0]["request_id"] == act_res["request_id"]
    assert summary["expired_count"] >= 1 and len(summary["expired"]) >= 1
    assert summary["latest_expired"] is not None
    assert summary["latest_expired"]["request_id"] == exp_res["request_id"]


def test_pass7_approval_window_http_apis_and_approve_boot(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify /web/api/leases*, /web/api/leases/requests, and /web/approve <15360B boot payload."""
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", _RECOVERY_PW)
    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50002)) as client:
        assert client.post("/web/api/auth/verify", json={"password": _RECOVERY_PW}).status_code == 200

        r_leases = client.get("/web/api/leases")
        assert r_leases.status_code == 200
        lj = r_leases.json()
        assert lj["approval_window_seconds"] == 1800 and lj["allowed_approval_window_seconds"] == [900, 1800, 3600]
        assert lj["default_max_hours"] == 4 and lj["default_revisit_seconds"] == 3600

        r_defs = client.get("/web/api/leases/defaults")
        assert r_defs.status_code == 200
        dj = r_defs.json()
        assert (dj["max_duration_hours"], dj["revisit_seconds"], dj["approval_window_seconds"]) == (4, 3600, 1800)
        assert dj["allowed_approval_window_seconds"] == [900, 1800, 3600]

        r_aw = client.post("/web/api/leases/defaults", json={"approval_window_seconds": 900})
        assert r_aw.status_code == 200
        assert (r_aw.json()["approval_window_seconds"], r_aw.json()["max_duration_hours"], r_aw.json()["revisit_seconds"]) == (900, 4, 3600)
        assert client.post("/web/api/leases/defaults", json={"approval_window_seconds": 1234}).status_code == 400
        assert client.post("/web/api/leases/defaults", json={"max_duration_hours": 12, "approval_window_seconds": 1234}).status_code == 400
        assert session_leases.get_lease_defaults(sandbox["bg"])["max_duration_hours"] == 4

        r_pair = client.post("/web/api/leases/defaults", json={"max_duration_hours": 8, "revisit_seconds": 7200})
        assert r_pair.status_code == 200
        assert (r_pair.json()["max_duration_hours"], r_pair.json()["revisit_seconds"], r_pair.json()["approval_window_seconds"]) == (8, 7200, 900)
        assert session_leases.get_lease_defaults(sandbox["bg"]) == {"max_duration_hours": 8, "revisit_seconds": 7200}

        pending = lease_requests.create_and_wait_lease_request(
            caller_project="Alpha Core", session_identifier=_CONV_A, reason="Approve boot check",
            bg_dir=sandbox["bg"], timeout_s=0.01, chat_label="BootCheck",
        )
        r_reqs = client.get("/web/api/leases/requests")
        assert r_reqs.status_code == 200
        rq = r_reqs.json()
        assert rq["approval_window_seconds"] == 900 and rq["allowed_approval_window_seconds"] == [900, 1800, 3600]
        assert rq["lease_defaults"] == {"max_duration_hours": 8, "revisit_seconds": 7200}
        assert rq["request_summary"]["active_count"] == 1 and rq["requests"][0]["request_id"] == pending["request_id"]

        r_app = client.get(f"/web/approve?lease_request={pending['request_id']}")
        assert r_app.status_code == 200 and len(r_app.content) < 15360
        boot = _extract_boot_auth(r_app.text)
        assert boot["unlocked"] is True and any(r["request_id"] == pending["request_id"] for r in boot["pending_lease_requests"])


def _issue_and_approve_write_upgrade(bg: Path, *, upgrade_from_lease_id: str, reason: str) -> str:
    """Create and approve a write_upgrade lreq_* request for Alpha Core."""
    pending = lease_requests.create_and_wait_lease_request(
        caller_project="Alpha Core", session_identifier=_CONV_A, reason=reason,
        bg_dir=bg, timeout_s=0.01, chat_label="StepUp", scope="read_write",
        request_kind="write_upgrade", upgrade_from_lease_id=upgrade_from_lease_id,
    )
    rid = pending["request_id"]
    approved = lease_requests.respond_lease_request(rid, "approve", duration_hours=4, scope="read_write", bg_dir=bg)
    assert approved["ok"] is True
    return rid


def test_pass7_write_upgrade_lreq_claim_priority_and_fail_closed(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify lreq_* claim priority over active standing and expired timed tokens plus fail-closed checks."""
    bg = sandbox["bg"]
    standing = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A,
        standing=True, scope="read_only", chat_label="StandA",
    )
    stand_tok, stand_id = standing["token"], standing["lease"]["lease_id"]

    for field in ("request_lease_session", "target_session", "search_query"):
        assert lease_discovery.classify_unlock_request(lease_token=stand_tok, **{field: "lreq_abc123"}) == "resume_request"
        rid = _issue_and_approve_write_upgrade(bg, upgrade_from_lease_id=stand_id, reason=f"Claim via {field}")
        claimed = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=stand_tok, bg_dir=bg, **{field: rid}))
        assert claimed["ok"] is True and claimed["status"] == "APPROVED"
        assert claimed["lease"]["scope"] == "read_write" and claimed["token"].startswith("nxl_") and claimed["token"] != stand_tok

    assert session_leases.revoke_lease(bg, stand_id)["ok"] is True
    t0 = 1_765_500_000.0
    timed = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A,
        duration_hours=4, revisit_seconds=900, scope="read_only", chat_label="TimedA", now=t0,
    )
    timed_tok, timed_id = timed["token"], timed["lease"]["lease_id"]
    rid_rev = _issue_and_approve_write_upgrade(bg, upgrade_from_lease_id=timed_id, reason="Revisit expired claim")
    rid_max = _issue_and_approve_write_upgrade(bg, upgrade_from_lease_id=timed_id, reason="Max expired claim")

    monkeypatch.setattr(session_leases.time, "time", lambda: t0 + 950.0)
    assert session_leases.validate_scoped_lease(bg, timed_tok, require_session=False, allow_standing_fallback=False, touch=False)["code"] == "LEASE_REVISIT_EXPIRED"
    res_rev = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, request_lease_session=rid_rev, bg_dir=bg))
    assert res_rev["ok"] is True and res_rev["status"] == "APPROVED" and res_rev["lease"]["scope"] == "read_write"

    monkeypatch.setattr(session_leases.time, "time", lambda: t0 + 14500.0)
    assert session_leases.validate_scoped_lease(bg, timed_tok, require_session=False, allow_standing_fallback=False, touch=False)["code"] == "LEASE_EXPIRED"
    res_max = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, target_session=rid_max, bg_dir=bg))
    assert res_max["ok"] is True and res_max["status"] == "APPROVED" and res_max["lease"]["scope"] == "read_write"

    monkeypatch.setattr(session_leases.time, "time", time.time)
    stand2 = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, standing=True, scope="read_only", chat_label="StandA2",
    )
    cross_rid = _issue_and_approve_write_upgrade(bg, upgrade_from_lease_id=stand2["lease"]["lease_id"], reason="Cross project guard")
    beta_lease = session_leases.issue_session_lease(
        bg, project_id=_PID_B, project_name="Beta Platform", session_id=_CONV_B, standing=True, scope="read_only", chat_label="StandB",
    )
    cross_res = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=beta_lease["token"], request_lease_session=cross_rid, bg_dir=bg))
    assert cross_res["ok"] is False and cross_res["status"] == "LEASE_SCOPE_MISMATCH"

    disc_lease = session_leases.issue_session_lease(bg, discovery=True, chat_label="UnmountedDisc")
    unmounted_res = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=disc_lease["token"], request_lease_session=cross_rid, bg_dir=bg))
    assert unmounted_res["ok"] is False and unmounted_res["status"] == "LEASE_NOT_MOUNTED"
    unauth_up = json.loads(lease_discovery.handle_unlock_sessions_call(request_lease_session=cross_rid, bg_dir=bg))
    assert unauth_up["ok"] is False and unauth_up["status"] == "LEASE_REQUIRED"
    direct_a = lease_requests.create_and_wait_lease_request(caller_project="Alpha Core", session_identifier=_CONV_A, reason="Direct A", bg_dir=bg, timeout_s=0.01)
    timed_b = session_leases.issue_session_lease(bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_B, scope="read_only", chat_label="TimedA2")
    same_proj_bad = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_b["token"], search_query=direct_a["request_id"], bg_dir=bg))
    assert same_proj_bad["ok"] is False and same_proj_bad["status"] == "LEASE_SCOPE_MISMATCH"


def test_pass7_frontend_hygiene_and_workflows_doc_guard() -> None:
    """Verify frontend line limits/CSS/JS hygiene and docs/WORKFLOWS.md section & vocabulary guards."""
    targets = (
        V9_DIR / "v9_lease_ui.js",
        V9_DIR / "v9_passkeys.js",
        V9_DIR / "v9_passkeys.css",
        V9_DIR / "v9_notifications.js",
        WEB_DIR / "approve.html",
    )
    for path in targets:
        text = path.read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 500, f"{path.name} exceeded 500 lines"
        assert re.search(r"[\U0001F300-\U0001FAFF]", text) is None, f"Unicode pictograph found in {path.name}"
        if path.suffix == ".css":
            assert "!important" not in text
        elif path.suffix == ".js":
            assert ".innerHTML" not in text

    wf_text = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    for marker in ("Two-Speed Mobile Reply", "Roadmap Tally", "Pending Lease Approval Window", "WF-01", "WF-02", "WF-06"):
        assert marker in wf_text
    for banned in ("diurnal", "plain-english", "posture", "surface"):
        assert banned not in wf_text.lower()


def _vm_dom_prelude() -> str:
    """Build lightweight DOM, timer, and fetch shim context loading V9 lease/passkey/notification scripts."""
    return f"""
const assert = require("assert"), fs = require("fs"), vm = require("vm");
let nowMs = 1765500000000, timerSeq = 0;
const elems = {{}}, activeTimers = new Map(), clearedTimers = [], fetchCalls = [];
function makeClassList(n) {{
  const s = new Set();
  const sync = () => {{ n._cls = Array.from(s).join(" "); }};
  return {{ _s: s, add(c) {{ String(c||"").split(/\\s+/).filter(Boolean).forEach(x=>s.add(x)); sync(); }},
    remove(c) {{ String(c||"").split(/\\s+/).filter(Boolean).forEach(x=>s.delete(x)); sync(); }},
    toggle(c, f) {{ const on = f === undefined ? !s.has(c) : Boolean(f); on ? s.add(c) : s.delete(c); sync(); }},
    contains(c) {{ return s.has(c); }} }};
}}
function matchSel(n, sel) {{
  if (sel.startsWith("#")) return n.id === sel.slice(1);
  if (sel.startsWith(".")) return n.classList.contains(sel.slice(1));
  const m = sel.match(/^\\[([^=\\]]+)(?:="([^"]*)")?\\]$/);
  if (!m) return false;
  const v = n.getAttribute(m[1]);
  return m[2] === undefined ? v !== null : v === m[2];
}}
function walkMatch(root, sel, out) {{
  for (const ch of root.children || []) {{ if (matchSel(ch, sel)) out.push(ch); walkMatch(ch, sel, out); }}
  return out;
}}
function makeNode(tag) {{
  const n = {{
    tagName: String(tag||"div").toUpperCase(), _id: "", _cls: "", textContent: "", value: "",
    attrs: {{}}, dataset: {{}}, children: [], parentNode: null, disabled: false, checked: false, open: false, _ev: {{}},
    appendChild(c) {{ if (!c) return c; c.parentNode = this; this.children.push(c); return c; }},
    append(...xs) {{ xs.forEach(x => {{ if (x && typeof x === "object") this.appendChild(x); }}); }},
    insertBefore(c, ref) {{ const i = ref ? this.children.indexOf(ref) : -1; c.parentNode = this; if (i >= 0) this.children.splice(i, 0, c); else this.children.push(c); return c; }},
    setAttribute(k, v) {{ this.attrs[k] = String(v); if (k === "id") {{ this._id = String(v); elems[this._id] = this; }} if (k === "class") this.className = String(v); }},
    getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }},
    removeAttribute(k) {{ delete this.attrs[k]; }},
    addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
    querySelector(sel) {{ return walkMatch(this, sel, [])[0] || (sel.startsWith("#") ? elems[sel.slice(1)] || null : null); }},
    querySelectorAll(sel) {{ return walkMatch(this, sel, []); }},
    showModal() {{ this.open = true; }}, close() {{ this.open = false; }},
  }};
  n.classList = makeClassList(n);
  Object.defineProperty(n, "id", {{ get() {{ return this._id; }}, set(v) {{ this._id = String(v||""); if (this._id) elems[this._id] = this; this.attrs.id = this._id; }} }});
  Object.defineProperty(n, "className", {{ get() {{ return this._cls; }}, set(v) {{ this.classList._s.clear(); this.classList.add(v); }} }});
  return n;
}}
for (const id of ["v9LeaseApprovalDialog","v9ApprovalMatchCode","v9ApprovalProject","v9ApprovalSession","v9ApprovalReason","v9ApprovalStatus","v9ApprovalChatLabel","v9ApprovalScopeSelect","v9ApprovalExpiry","v9ApprovalDurationRow","v9ApprovalIdleRow","v9ApprovalCoissueRow","v9ApprovalCoissueStanding","v9ApprovalCloseBtn"]) {{
  const tag = id === "v9ApprovalScopeSelect" ? "select" : (id === "v9ApprovalCoissueStanding" ? "input" : "div");
  const node = makeNode(tag); node.id = id;
  if (tag === "select") {{ for (const v of ["read_only","read_write","read_handoff","standing_read_only"]) {{ const o = makeNode("option"); o.value = v; node.appendChild(o); }} node.value = "read_only"; }}
}}
const appBtn = makeNode("button"); appBtn.id = "v9ApprovalApproveBtn"; appBtn.setAttribute("data-v9-lease-action", "approve");
elems.v9LeaseApprovalDialog.appendChild(appBtn);
const fakeDate = Object.assign(function(...a) {{ return new Date(...a); }}, Date, {{ now: () => nowMs }});
const ctx = vm.createContext({{
  window: null, globalThis: null, Date: fakeDate, URLSearchParams, console, Math, Number, String, Boolean, Array, Object, Set, Map, Promise, JSON,
  location: {{ pathname: "/web", search: "", hash: "" }}, navigator: {{}},
  setInterval(fn) {{ const id = ++timerSeq; activeTimers.set(id, fn); return id; }},
  clearInterval(id) {{ clearedTimers.push(id); activeTimers.delete(id); }},
  setTimeout() {{ return 1; }}, clearTimeout() {{}},
  document: {{ readyState: "complete", createElement: makeNode, getElementById: id => elems[id] || null, addEventListener() {{}}, querySelector: () => null }},
  fetch(url, opts) {{
    fetchCalls.push({{ url, method: (opts && opts.method) || "GET", body: opts && opts.body ? JSON.parse(opts.body) : null }});
    return Promise.resolve({{ ok: true, status: 200, json: async () => ({{ ok: true, max_duration_hours: 4, revisit_seconds: 3600, approval_window_seconds: Number((opts?.body ? JSON.parse(opts.body).approval_window_seconds : null) || 1800) }}) }});
  }},
}});
ctx.window = ctx; ctx.globalThis = ctx;
for (const f of ["v9_lease_ui.js", "v9_passkeys.js", "v9_notifications.js"]) {{
  vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);
}}
"""


def _build_vm_script() -> str:
    """Build Node VM script exercising formatApprovalCountdown, updateModalCountdown, defaults pills & status."""
    return _vm_dom_prelude() + """
const V9 = ctx.V9;
assert.strictEqual(V9.LeaseUi.formatApprovalCountdown(45), "45s");
assert.strictEqual(V9.LeaseUi.formatApprovalCountdown(1785), "29m 45s");
assert.strictEqual(V9.LeaseUi.formatApprovalCountdown(1800), "30m");
assert.strictEqual(V9.LeaseUi.formatApprovalCountdown(3600), "1h");

V9.state = Object.assign(V9.state || {}, { unlocked: true, demoMode: false });
V9.Notifications.openApprovalModal({ request_id: "lreq_vm1", match_code: "M123", remaining_s: 1785, scope: "read_only", project_name: "Alpha Core" }, true);
assert.strictEqual(elems.v9ApprovalExpiry.textContent, "Expires in 29m 45s");
assert.strictEqual(appBtn.disabled, false);
nowMs += 1790 * 1000;
for (const fn of Array.from(activeTimers.values())) fn();
assert.strictEqual(elems.v9ApprovalExpiry.textContent, "Expired");
assert.strictEqual(appBtn.disabled, true);
assert.ok(clearedTimers.length >= 1);

const defRow = V9.LeaseUi.renderDefaultsRow({ approval_window_seconds: 1800, default_max_hours: 4, default_revisit_seconds: 3600 });
const awBtns = defRow.querySelectorAll("[data-v9-approval-window]");
assert.deepStrictEqual(awBtns.map(b => [b.getAttribute("data-v9-approval-window"), b.textContent, b.getAttribute("aria-pressed")]),
  [["900", "15m", "false"], ["1800", "30m", "true"], ["3600", "1h", "false"]]);
assert.ok(defRow.querySelectorAll(".v9-toggle-title").some(n => n.textContent === "Pending Approval Window"));

(async () => {
  await V9.Passkeys.saveApprovalWindow(900);
  const awCall = fetchCalls.pop();
  assert.ok(awCall.url.endsWith("/web/api/leases/defaults"));
  assert.deepStrictEqual(awCall.body, { approval_window_seconds: 900 });
  await V9.Passkeys.saveLeaseDefaults();
  const defCall = fetchCalls.pop();
  assert.ok(defCall.url.endsWith("/web/api/leases/defaults"));
  assert.deepStrictEqual(defCall.body, { max_duration_hours: 4, revisit_seconds: 3600 });

  const host = makeNode("div");
  const stEmpty = V9.LeaseUi.renderRequestStatusSummary(host, { pending: [], expired: [], active_count: 0, expired_count: 0, approval_window_seconds: 1800 }, 1800, nowMs);
  assert.strictEqual(stEmpty.getAttribute("data-request-state"), "empty");
  assert.ok(stEmpty.textContent.includes("30m"));

  const stAct = V9.LeaseUi.renderRequestStatusSummary(host, { pending: [{ request_id: "lreq_a1", match_code: "AB12", project_name: "Alpha Core", expires_at: nowMs / 1000 + 1785 }], expired: [], active_count: 1, expired_count: 0 }, 1800, nowMs);
  assert.strictEqual(stAct.getAttribute("data-request-state"), "active");
  assert.ok(stAct.textContent.includes("AB12") && stAct.textContent.includes("29m 45s"));
  const col = { length: 1, 0: { getAttribute: k => (k === "data-lease-countdown" ? "expires" : null), dataset: { leaseExpiresMs: String(nowMs + 45000) }, children: { length: 0 } } };
  assert.strictEqual(V9.LeaseUi.tickLeaseCountdowns({ children: col }, V9.LeaseUi.formatApprovalCountdown), 1);

  const stExp = V9.LeaseUi.renderRequestStatusSummary(host, { pending: [], expired: [{ request_id: "lreq_e1", match_code: "CD34", approval_window_seconds: 1800 }], active_count: 0, expired_count: 1, latest_expired: { match_code: "CD34", approval_window_seconds: 1800 } }, 1800, nowMs);
  assert.strictEqual(stExp.getAttribute("data-request-state"), "expired");
  assert.ok(stExp.textContent.includes("CD34") && stExp.textContent.includes("30m"));
  console.log("PASS7_VM_OK");
})().catch(err => { console.error(err); process.exit(1); });
"""


def test_pass7_node_vm_security_ui_and_countdowns(tmp_path: Path) -> None:
    """Run Node VM verification for countdown formatting, modal expiry, approval pills, save payloads, and status states."""
    assert shutil.which("node") is not None, "node executable required for Pass 7 frontend VM check"
    vm_script = tmp_path / "vm_check.js"
    vm_script.write_text(_build_vm_script(), encoding="utf-8")
    proc = subprocess.run(["node", str(vm_script)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node VM check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "PASS7_VM_OK" in proc.stdout
