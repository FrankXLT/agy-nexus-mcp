"""tests/test_v531_wave2_three_stage_lease.py — Release v5.3.1 Wave 2 Three-Stage Lease & Pulse Display Tests."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import functools
import json
import re
import sqlite3
import subprocess
import sys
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
    config as cfg, lease_policy, lease_requests, lease_web_routes, polyglot_index, project_groups,
    pulse_sync, relay_bus, server, session_leases, tools_session, web_routes,
)

_SECRET = "c2d3e4f5a6b708192a3b4c5d6e7f8091"
_PID_A = "10000000-0000-4000-8000-000000000001"
_PID_B = "10000000-0000-4000-8000-000000000002"
_SYNTHETIC_PROJECTS: dict[str, dict[str, Any]] = {
    _PID_A: {"name": "Alpha Core", "slug": "alpha-core", "aliases": ["alpha-legacy-alias"]},
    _PID_B: {"name": "Beta Platform", "slug": "beta-platform", "aliases": ["beta-legacy-alias"]},
}
_CONV_A = "11111111-1111-4111-8111-111111111111"
_CONV_A2 = "33333333-3333-4333-8333-333333333333"
_CONV_B = "22222222-2222-4222-8222-222222222222"


def _init_git_repo(ws_path: Path, slug: str) -> None:
    ws_path.mkdir(parents=True, exist_ok=True)
    for args in (("init",), ("config", "user.name", "Bot"), ("config", "user.email", "bot@example.com")):
        subprocess.run(["git", "-C", str(ws_path), *args], capture_output=True, check=True)
    (ws_path / "README.md").write_text(f"# {slug}\n", encoding="utf-8")
    (ws_path / ".agent" / "workflows").mkdir(parents=True, exist_ok=True)
    (ws_path / ".agent" / "workflows" / "baseline.md").write_text("---\ndescription: Baseline\n---\n1. Test\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(ws_path), "add", "."], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(ws_path), "commit", "-m", "init"], capture_output=True, check=True)


@pytest.fixture()
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create isolated tmp_path sandbox with 2 projects, SQLite DB, git repos, and short lease wait."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir = data_dir / "brain", ws_dir / "projects"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", ws_dir / "configuration", cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)

    ws_a, ws_b = proj_dir / _SYNTHETIC_PROJECTS[_PID_A]["slug"], proj_dir / _SYNTHETIC_PROJECTS[_PID_B]["slug"]
    for pid, ws_p in ((_PID_A, ws_a), (_PID_B, ws_b)):
        _init_git_repo(ws_p, _SYNTHETIC_PROJECTS[pid]["slug"])
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": _SYNTHETIC_PROJECTS[pid]["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
            encoding="utf-8",
        )

    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, preview TEXT, project_id TEXT, "
        "status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT)"
    )
    rows = [
        (_CONV_A, "Alpha Nexus Session", _PID_A, ws_a),
        (_CONV_A2, "Nexus Secondary Session", _PID_A, ws_a),
        (_CONV_B, "Home Assistant Porch Lights", _PID_B, ws_b),
    ]
    for cid, title, pid, ws_p in rows:
        con.execute("INSERT INTO conversation_summaries VALUES (?, ?, '', ?, 'IDLE', 8, '2026-12-11T09:00:00Z', 0, 0, ?, '')", (cid, title, pid, json.dumps([f"file://{ws_p}"])))
        sdir = brain_dir / cid
        (sdir / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
        (sdir / "task.md").write_text(f"# {title}\n", encoding="utf-8")
        (sdir / ".system_generated" / "logs" / "transcript.jsonl").write_text(
            json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-12-11T09:00:00Z", "content": f"Log {title}"}) + "\n",
            encoding="utf-8",
        )
    con.commit()
    con.close()

    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": ws_dir / "configuration", "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir,
        "AGY_PRESENCE_DIR": data_dir / "presence", "STATE_FILE": bg_dir / "session_state.json",
    }
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("agy_nexus.") and mod is not None:
            for k, v in attrs.items():
                if hasattr(mod, k):
                    monkeypatch.setattr(mod, k, v)
    monkeypatch.delenv("AGY_PROJECT_GROUPS_FILE", raising=False)
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    project_groups.save_project_groups({
        "version": 1,
        "groups": {"core": {"tag": "core", "label": "Core", "project_ids": [_PID_A, _PID_B]}},
        "project_overrides": {pid: {"name": m["name"], "slug": m["slug"], "aliases": m["aliases"]} for pid, m in _SYNTHETIC_PROJECTS.items()},
    }, data_dir=data_dir)
    monkeypatch.setattr(cfg, "SESSION_STATE", {
        "unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [],
        "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0,
        "auto_resolved_calls": 0, "session_index_map": {}, "session_workspace_map": {},
        "session_workspace_uris_map": {}, "session_project_map": {}, "session_title_map": {},
    })
    orig_caw = lease_requests.create_and_wait_lease_request

    @functools.wraps(orig_caw)
    def _fast_caw(*a: Any, **kw: Any) -> dict[str, Any]:
        kw.setdefault("timeout_s", 0.04)
        return orig_caw(*a, **kw)

    monkeypatch.setattr(lease_requests, "create_and_wait_lease_request", _fast_caw)
    web_routes._STATS_CACHE.clear()
    polyglot_index._MEM_INDEX_CACHE.clear()
    lease_requests.clear_waiters(clear_all=True)
    return {"tmp": tmp_path, "bg": bg_dir, "data": data_dir, "cfg": cfg_dir, "ws_a": ws_a, "ws_b": ws_b}


def _mcp(client: TestClient, req_id: int, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    resp = client.post(f"/{_SECRET}/mcp", json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": tool, "arguments": args}})
    assert resp.status_code == 200
    return json.loads(resp.json()["result"]["content"][0]["text"])


def _mint_discovery(client: TestClient, req_id: int, *, standing: bool = False, chat_label: str = "Disc Chat", via_http: bool = False) -> str:
    pending = _mcp(client, req_id, "unlock_sessions", {"request_lease_session": "discover", "chat_label": chat_label, "reason": "Browse tree", "scope": "read_handoff"})
    assert pending["status"] == "PENDING_TIMEOUT"
    rid = pending["request_id"]
    if via_http:
        r = client.post(f"/{_SECRET}/web/api/leases/requests/{rid}/respond", headers={"Authorization": f"Bearer {_SECRET}"}, json={"action": "approve", "scope": "read_handoff", "standing": standing})
        assert r.status_code == 200 and r.json()["ok"]
    else:
        r = lease_requests.respond_lease_request(rid, "approve", scope="read_handoff", standing=standing)
        assert r["ok"]
    resumed = _mcp(client, req_id + 1, "unlock_sessions", {"request_lease_session": rid})
    assert resumed["status"] == "APPROVED" and resumed["token"].startswith("nxl_")
    lease = resumed["lease"]
    assert lease["discovery"] is True and lease["mounted"] is False and lease["scope"] == "read_only"
    return str(resumed["token"])


def test_stage1_cold_start_discovery_and_blind_pending(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Stage 1 empty/legacy rejection, discovery triggers, blind PENDING_TIMEOUT, and discovery approval."""
    events: list[dict[str, Any]] = []
    orig_pub = relay_bus.publish_event
    monkeypatch.setattr(relay_bus, "publish_event", lambda etype, **kw: events.append({"type": etype, **kw}) or orig_pub(etype, **kw))

    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50001)) as client:
        assert _mcp(client, 1, "unlock_sessions", {})["status"] == "LEASE_REQUIRED"
        assert _mcp(client, 2, "unlock_sessions", {"spoken_passphrase": "secret"})["status"] == "LEASE_REQUIRED"

        cases = [
            {"request_lease_session": "discover", "chat_label": "Porch Chat", "reason": "Check porch lights"},
            {"request_lease_session": "pick", "chat_label": "Pick Chat", "reason": "Pick target"},
            {"request_lease_session": "Home Assistant porch lights", "chat_label": "HA Chat", "reason": "Find HA session"},
            {"caller_project": "Alpha Core", "search_query": "porch", "chat_label": "Query Chat", "reason": "Search"},
        ]
        pending_payloads: list[dict[str, Any]] = []
        for idx, args in enumerate(cases, start=10):
            res = _mcp(client, idx, "unlock_sessions", args)
            assert res["status"] == "PENDING_TIMEOUT" and res["discovery_mode"] is True
            assert res["request_id"].startswith("lreq_") and re.fullmatch(r"[A-Z0-9]{4}", res["match_code"])
            assert "@Agy Nexus Mcp" in res["followup_xml"] and "<FollowUp " in res["followup_xml"]
            assert res["assistant_guidance"] and res["match_code"] in res["assistant_guidance"]
            pending_payloads.append(res)

        assert len(events) == 4
        assert events[0]["type"] == "lease_approval"
        assert events[0]["data"]["chat_label"] == "Porch Chat" and events[0]["data"]["reason"] == "Check porch lights"

        # Blind existence oracle check: matching phrase vs nonexistent gibberish have identical shape and zero leakage.
        gib = _mcp(client, 20, "unlock_sessions", {"request_lease_session": "xzqv nonexistent blarg", "chat_label": "Gib", "reason": "Test oracle"})
        match_p = pending_payloads[2]
        assert set(gib.keys()) == set(match_p.keys()) and gib["status"] == match_p["status"]
        for leaked in ("Alpha Core", "Beta Platform", "Alpha Nexus Session", "Home Assistant Porch Lights", _PID_A, _PID_B, _CONV_A, _CONV_B):
            assert leaked not in json.dumps(match_p) and leaked not in json.dumps(gib)

        resumed = _mcp(client, 21, "unlock_sessions", {"request_lease_session": match_p["request_id"]})
        assert resumed["status"] == "PENDING_TIMEOUT" and resumed["request_id"] == match_p["request_id"]
        assert "Home Assistant Porch Lights" not in json.dumps(resumed)

        for old_p in (*pending_payloads, gib):
            assert lease_requests.respond_lease_request(old_p["request_id"], "deny")["ok"]
        tok_standing = _mint_discovery(client, 30, standing=True, chat_label="Stand Disc", via_http=False)
        tok_timed = _mint_discovery(client, 40, standing=False, chat_label="Timed Disc", via_http=True)
        assert tok_standing != tok_timed


def test_stage2_discovery_browse_fail_closed_and_atomic_mount(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Stage 2 tree/search browsing, LEASE_NOT_MOUNTED fail-closed gates, atomic mounts, and race safety."""
    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50001)) as client:
        disc_tok = _mint_discovery(client, 1, standing=False, chat_label="Stage2 A")

        # Tree browsing: all, by name, slug, canonical alias, and multi-word query.
        tree_all = _mcp(client, 10, "get_session_tree", {"lease_token": disc_tok})
        assert tree_all["ok"] and tree_all["discovery_mode"] is True and tree_all["mounted"] is False
        assert {_PID_A, _PID_B}.issubset({p["project_id"] for p in tree_all["projects"]})
        assert {p["project_id"] for p in _mcp(client, 11, "get_session_tree", {"lease_token": disc_tok, "project_filter": "Beta Platform"})["projects"]} == {_PID_B}
        assert {p["project_id"] for p in _mcp(client, 12, "get_session_tree", {"lease_token": disc_tok, "project_filter": "alpha-core"})["projects"]} == {_PID_A}
        assert {p["project_id"] for p in _mcp(client, 13, "get_session_tree", {"lease_token": disc_tok, "project_filter": "alpha-legacy-alias"})["projects"]} == {_PID_A}
        tree_ha = _mcp(client, 14, "get_session_tree", {"lease_token": disc_tok, "project_filter": "home assistant porch lights"})
        assert [s["conversation_id"] for p in tree_ha["projects"] for s in p["sessions"]] == [_CONV_B]

        # Metadata-only unlock search must not read workspace files/transcripts.
        orig_read_text = Path.read_text

        def _guarded_read_text(self: Path, *a: Any, **kw: Any) -> str:
            if any(self.is_relative_to(p) for p in (sandbox["ws_a"], sandbox["ws_b"], sandbox["data"] / "brain")):
                raise AssertionError(f"Must not read workspace/transcript file during discovery search: {self}")
            return orig_read_text(self, *a, **kw)

        with monkeypatch.context() as mp:
            mp.setattr(Path, "read_text", _guarded_read_text)
            srch = _mcp(client, 15, "unlock_sessions", {"lease_token": disc_tok, "search_query": "home assistant porch lights"})
            saved = _mcp(client, 16, "list_saved_sessions", {"lease_token": disc_tok})
        assert srch["ok"] and srch["discovery_mode"] is True and srch["mounted"] is False
        assert any(s["conversation_id"] == _CONV_B and s.get("workspace_path") for s in srch["sessions"])
        assert "load_session_into_gemini(" in srch["assistant_guidance"] and "unlock_sessions(" in srch["assistant_guidance"]
        assert saved["ok"] is True and saved["discovery_mode"] is True and saved["mounted"] is False
        assert saved["lease"]["discovery"] is True and saved["lease"]["mounted"] is False
        assert "task_content" not in json.dumps(saved) and "walkthrough_preview" not in json.dumps(saved)
        for idx, (tool, args) in enumerate((("manage_background_run", {"action": "status"}), ("list_relay_headers", {"caller_project": "Alpha Core"})), start=17):
            res_ro = _mcp(client, idx, tool, {**args, "lease_token": disc_tok})
            assert res_ro["ok"] is True and res_ro["discovery_mode"] is True and res_ro["mounted"] is False

        # Unpinned discovery must fail closed on workspace/diff/media/bg-tail-stop/handoff/models/relay-read-write tools.
        blocked: list[tuple[str, dict[str, Any]]] = [
            ("ask_workspace_readonly", {"question": "status"}), ("inspect_git_diff", {}), ("inspect_visual_artifacts", {}),
            ("manage_background_run", {"action": "tail"}), ("manage_background_run", {"action": "stop"}),
            ("send_handoff_and_resume", {"research_markdown": "# Task"}), ("list_models_and_agents", {"style": "json"}),
            ("read_relay_messages", {"caller_project": "Alpha Core", "ids": ["rly-0001"]}),
            ("mark_relay_status", {"caller_project": "Alpha Core", "ids": ["rly-0001"], "status": "read"}),
            ("post_relay_message", {"caller_project": "Alpha Core", "to": "@core", "kind": "FYI", "area": "t", "summary": "s", "what_and_why": "w"}),
        ]
        for idx, (tool, args) in enumerate(blocked, start=20):
            assert _mcp(client, idx, tool, {**args, "lease_token": disc_tok})["status"] == "LEASE_NOT_MOUNTED", tool

        # Atomic mount via load_session_into_gemini.
        loaded = _mcp(client, 40, "load_session_into_gemini", {"session_identifier": _CONV_A, "lease_token": disc_tok})
        assert loaded["ok"] and loaded["project_id"] == _PID_A and loaded["conversation_id"] == _CONV_A
        assert loaded["scoped_lease"]["mounted"] is True and loaded["scoped_lease"]["project_id"] == _PID_A and loaded["scoped_lease"]["session_id"] == _CONV_A
        assert _mcp(client, 41, "load_session_into_gemini", {"session_identifier": _CONV_B, "lease_token": disc_tok})["status"] == "LEASE_SCOPE_MISMATCH"
        assert _mcp(client, 42, "unlock_sessions", {"lease_token": disc_tok, "target_project": "Beta Platform"})["status"] == "LEASE_SCOPE_MISMATCH"

        # Atomic mount via unlock_sessions(caller_project=...) and unlock_sessions(target_project=...).
        disc_tok2 = _mint_discovery(client, 50, chat_label="Stage2 B")
        m_cp = _mcp(client, 52, "unlock_sessions", {"lease_token": disc_tok2, "caller_project": "Alpha Core"})
        assert m_cp["ok"] and m_cp["mounted"] is True and m_cp["lease"]["project_id"] == _PID_A

        disc_tok3 = _mint_discovery(client, 60, chat_label="Stage2 Race")
        with ThreadPoolExecutor(max_workers=2) as pool:
            r1, r2 = [
                f.result()
                for f in (
                    pool.submit(session_leases.bind_discovery_lease, sandbox["bg"], disc_tok3, project_id=_PID_A, session_id=_CONV_A, project_name="Alpha Core"),
                    pool.submit(session_leases.bind_discovery_lease, sandbox["bg"], disc_tok3, project_id=_PID_B, session_id=_CONV_B, project_name="Beta Platform"),
                )
            ]
        assert sum(1 for r in (r1, r2) if r.get("ok")) == 1
        loser = r2 if r1.get("ok") else r1
        assert loser["code"] == "LEASE_SCOPE_MISMATCH"


def test_stage3_write_upgrade_and_standing_fallback(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Stage 3 write_upgrade request/approval/resume, cross-project rejection, and standing fallback."""
    events: list[dict[str, Any]] = []
    orig_pub = relay_bus.publish_event
    monkeypatch.setattr(relay_bus, "publish_event", lambda etype, **kw: events.append({"type": etype, **kw}) or orig_pub(etype, **kw))

    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50001)) as client:
        ro_stand_tok = _mint_discovery(client, 1, standing=True, chat_label="Stage3 Stand")
        assert _mcp(client, 3, "unlock_sessions", {"lease_token": ro_stand_tok, "target_project": "Alpha Core"})["mounted"] is True

        # Cross-project target or request_lease_session must fail closed with LEASE_SCOPE_MISMATCH.
        assert _mcp(client, 4, "unlock_sessions", {"lease_token": ro_stand_tok, "target_project": "Beta Platform", "scope": "read_handoff"})["status"] == "LEASE_SCOPE_MISMATCH"
        assert _mcp(client, 5, "unlock_sessions", {"lease_token": ro_stand_tok, "request_lease_session": _CONV_B, "scope": "read_write"})["status"] == "LEASE_SCOPE_MISMATCH"

        # Step-up on standing read_only triggers write_upgrade request + push event.
        events.clear()
        up_pending = _mcp(client, 6, "unlock_sessions", {"lease_token": ro_stand_tok, "scope": "read_handoff", "reason": "Ready to edit"})
        assert up_pending["status"] == "PENDING_TIMEOUT" and up_pending["request_kind"] == "write_upgrade"
        up_rid = up_pending["request_id"]
        assert any(e["type"] == "lease_approval" and e["data"]["request_id"] == up_rid and e["data"]["request_kind"] == "write_upgrade" for e in events)
        saved_req = next(r for r in lease_requests.list_pending_lease_requests(sandbox["bg"]) if r["request_id"] == up_rid)
        assert saved_req["project_id"] == _PID_A and saved_req["upgrade_from_lease_id"]

        # Approve write_upgrade and resume lreq_* while passing ro_stand_tok.
        assert lease_requests.respond_lease_request(up_rid, "approve", duration_hours=1, scope="read_handoff")["ok"]
        up_approved = _mcp(client, 7, "unlock_sessions", {"lease_token": ro_stand_tok, "request_lease_session": up_rid})
        assert up_approved["status"] == "APPROVED" and up_approved["lease"]["scope"] == "read_handoff"
        up_tok = up_approved["token"]

        # Timed read_only step-up with explicit same-project session_identifier.
        ro_timed_tok = _mint_discovery(client, 10, standing=False, chat_label="Stage3 Timed")
        assert _mcp(client, 12, "load_session_into_gemini", {"session_identifier": _CONV_A, "lease_token": ro_timed_tok})["ok"]
        up_t = _mcp(client, 13, "unlock_sessions", {"lease_token": ro_timed_tok, "request_lease_session": _CONV_A, "scope": "read_write", "reason": "Apply patch"})
        assert up_t["status"] == "PENDING_TIMEOUT" and up_t["request_kind"] == "write_upgrade"

        # Expire timed upgrade lease and confirm standing read_only fallback works while write/handoff fail closed.
        up_lid = up_approved["lease"]["lease_id"]
        with session_leases._locked_leases(sandbox["bg"], write=True) as (doc, _, state):
            for rec in doc["leases"]:
                if rec.get("lease_id") == up_lid:
                    rec["expires_at"] = time.time() - 30.0
                    rec["revisit_expires_at"] = time.time() - 30.0
                    state["save"] = True
        ok_ro, err_ro, fb_lease = lease_policy.require_mcp_lease(lease_token=up_tok, bg_dir=sandbox["bg"], conv_id=_CONV_A, required_scope="read_only", allow_standing_fallback=True)
        assert ok_ro and fb_lease is not None and fb_lease["scope"] == "read_only" and fb_lease["standing"] is True
        ok_rw, err_rw, _ = lease_policy.require_mcp_lease(lease_token=up_tok, bg_dir=sandbox["bg"], conv_id=_CONV_A, required_scope="read_write", allow_standing_fallback=True)
        assert not ok_rw and json.loads(err_rw or "{}")["status"] in ("LEASE_EXPIRED", "LEASE_SCOPE_MISMATCH")
        handoff_res = _mcp(client, 14, "send_handoff_and_resume", {"lease_token": up_tok, "caller_project": "Alpha Core", "research_markdown": "# Task"})
        assert not handoff_res["ok"]


def test_pulse_rate_display_ui_and_hygiene(sandbox: dict[str, Any], tmp_path: Path) -> None:
    """Verify Pulse canonical model labels, rev 2 drift check, Node VM rendering, tools/list budget, and <=500L hygiene."""
    drifted = pulse_sync.evaluate_local_pricing_drift(
        {"models": [
            {"model_id": "carbon", "display_name": "Gemini 4 Carbon", "input_per_1m_usd": 9.0, "output_per_1m_usd": 45.0},
            {"model_id": "claude_opus_5_5", "display_name": "Claude Opus 5.5", "input_per_1m_usd": 8.0, "output_per_1m_usd": 40.0},
        ]},
        data_dir=sandbox["data"], bg_dir=sandbox["bg"], gemini_key_present=True, date_iso="2026-12-11",
    )
    assert drifted["pricing_drift_detected"] is True
    assert [m["label"] for m in drifted["drifted_models"]] == ["Gemini 4 Carbon", "Claude Opus 5.5"]

    aligned = pulse_sync.evaluate_local_pricing_drift(
        {"models": [
            {"model_id": "carbon", "input_per_1m_usd": 4.0, "output_per_1m_usd": 20.0, "cached_input_per_1m_usd": 0.2},
            {"model_id": "claude_opus_5_5", "input_per_1m_usd": 4.0, "output_per_1m_usd": 20.0, "cached_input_per_1m_usd": 0.2},
        ]},
        data_dir=sandbox["data"], bg_dir=sandbox["bg"], gemini_key_present=True, date_iso="2026-12-11",
    )
    assert aligned["checked"] is True and aligned["pricing_drift_detected"] is False

    node_script = tmp_path / "pulse_vm_check.cjs"
    node_script.write_text(
        f"""
const fs = require("fs"), vm = require("vm");
function mkEl(tag) {{
  const el = {{ tagName: String(tag).toUpperCase(), children: [], attrs: {{}}, style: {{}}, hidden: false, className: "", _tc: "" }};
  Object.defineProperty(el, "textContent", {{ get() {{ return this._tc + this.children.map((c) => c.textContent).join(" "); }}, set(v) {{ this._tc = String(v); this.children = []; }} }});
  el.append = (...xs) => xs.forEach((x) => el.children.push(typeof x === "string" ? {{ textContent: x }} : x));
  el.appendChild = (x) => (el.children.push(x), x);
  el.setAttribute = (k, v) => {{ el.attrs[k] = String(v); }};
  el.getAttribute = (k) => el.attrs[k] ?? null;
  el.classList = {{ add() {{}}, remove() {{}}, contains() {{ return false; }}, toggle() {{ return false; }} }};
  return el;
}}
const mount = mkEl("div");
const win = {{ AgyV9: {{ state: {{}} }}, V9: {{}}, addEventListener() {{}}, dispatchEvent() {{}} }};
const ctx = vm.createContext({{ window: win, globalThis: win, localStorage: {{ getItem: () => null, setItem() {{}} }}, document: {{ getElementById: (id) => (id === "v9SettingsPulseDriftMount" ? mount : null), createElement: mkEl }} }});
vm.runInContext(fs.readFileSync({json.dumps(str(REPO_ROOT / "web" / "v9" / "v9_settings.js"))}, "utf8"), ctx);
vm.runInContext(fs.readFileSync({json.dumps(str(REPO_ROOT / "web" / "v9" / "v9_catalog_banner.js"))}, "utf8"), ctx);
const pp = {{ pricing_drift_detected: true, gemini_key_configured: true, current_version: "5.3.1", latest_version: "5.3.1", drifted_models: [
  {{ model: "carbon", local: {{ input_per_1m_usd: 4, output_per_1m_usd: 20 }}, pulse: {{ input_per_1m_usd: 9, output_per_1m_usd: 45 }} }},
  {{ model: "claude_opus_5_5", local: {{ input_per_1m_usd: 4, output_per_1m_usd: 20 }}, pulse: {{ input_per_1m_usd: 8, output_per_1m_usd: 40 }} }},
] }};
win.AgyV9.Settings.renderPulsePricingDrift(pp);
const banner = win.AgyV9.CatalogBanner.renderPulseDriftBannerHtml(pp);
console.log(JSON.stringify({{ settingsText: mount.textContent, banner }}));
""",
        encoding="utf-8",
    )
    vm_res = subprocess.run(["node", str(node_script)], capture_output=True, text=True, check=True)
    rendered = json.loads(vm_res.stdout)
    for title in ("Gemini 4 Carbon", "Claude Opus 5.5"):
        assert title in rendered["settingsText"] and title in rendered["banner"]

    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50001)) as client:
        r_tl = client.post(f"/{_SECRET}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r_tl.status_code == 200 and len(r_tl.content) <= 12500
        assert len(r_tl.json()["result"]["tools"]) == 15

    assert "discover" in (tools_session.unlock_sessions.__doc__ or "")
    assert "3-STAGE COLD-START" in cfg.mcp.instructions and "3-STAGE COLD-START" in cfg.LOCKED_RESPONSE

    wave2_files = [
        "src/agy_nexus/config.py", "src/agy_nexus/dual_leases.py", "src/agy_nexus/lease_discovery.py",
        "src/agy_nexus/lease_policy.py", "src/agy_nexus/lease_requests.py", "src/agy_nexus/lease_web_routes.py",
        "src/agy_nexus/pulse_sync.py", "src/agy_nexus/session_leases.py", "src/agy_nexus/session_tree.py",
        "src/agy_nexus/tools_ops.py", "src/agy_nexus/tools_session.py", "src/agy_nexus/web_push.py",
        "src/agy_nexus/web_routes.py", "web/v9/v9_catalog_banner.js", "web/v9/v9_lease_ui.js",
        "web/v9/v9_notifications.js", "web/v9/v9_settings.js", "web/sw.js",
    ]
    for rel in wave2_files:
        assert len((REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()) <= 500, rel
    assert len(Path(__file__).read_text(encoding="utf-8").splitlines()) <= 495


def test_approve_html_boot_trim_under_multi_request_load(sandbox: dict[str, Any]) -> None:
    """Verify /web/approve stays <15,360B with 5 verbose pending requests (Step A) and pops absent fallback (Step B)."""
    def _extract_boot(html_text: str) -> dict[str, Any]:
        m = re.search(r"window\.__AGY_BOOT_AUTH=(\{.*?\});", html_text)
        assert m is not None
        return json.loads(m.group(1))

    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50001)) as client:
        stand_tok = _mint_discovery(client, 1, standing=True, chat_label="Trim Stand")
        assert _mcp(client, 3, "unlock_sessions", {"lease_token": stand_tok, "target_project": "Alpha Core"})["mounted"] is True

        disc_rids = [
            _mcp(client, 10 + i, "unlock_sessions", {
                "request_lease_session": "discover",
                "caller_project": f"Caller Workspace {i} LongName",
                "chat_label": f"Discovery Chat {i} Verbose",
                "reason": f"Inspect project tree and session summaries batch {i} " + ("x" * 70),
            })["request_id"]
            for i in range(3)
        ]
        up_rids = [
            _mcp(client, 20 + i, "unlock_sessions", {
                "lease_token": stand_tok,
                "scope": "read_write" if i == 0 else "read_handoff",
                "reason": f"Apply multi-file patch and run validation step-up {i} " + ("y" * 70),
            })["request_id"]
            for i in range(2)
        ]
        all_rids = disc_rids + up_rids
        assert len(lease_requests.list_pending_lease_requests(sandbox["bg"])) == 5

        hdrs = {"Authorization": f"Bearer {_SECRET}"}
        # Step A with explicit ?lease_request= selects ONLY that request and strips empty/False fields.
        r_target = client.get(f"/{_SECRET}/web/approve?lease_request={disc_rids[1]}", headers=hdrs)
        assert r_target.status_code == 200 and len(r_target.content) < 15360
        boot_t = _extract_boot(r_target.text)
        assert boot_t["unlocked"] is True and len(boot_t["pending_lease_requests"]) == 1
        item_t = boot_t["pending_lease_requests"][0]
        assert item_t["request_id"] == disc_rids[1] and item_t["discovery"] is True
        assert all(k in item_t for k in ("request_id", "match_code", "status", "expires_at", "scope"))
        assert not any(v in ("", None, False) for k, v in item_t.items() if k not in ("request_id", "match_code", "status", "expires_at", "scope"))

        # Step A without query param selects newest 1 item and stays <15,360B.
        r_latest = client.get(f"/{_SECRET}/web/approve", headers=hdrs)
        assert r_latest.status_code == 200 and len(r_latest.content) < 15360
        boot_l = _extract_boot(r_latest.text)
        assert len(boot_l["pending_lease_requests"]) == 1
        assert boot_l["pending_lease_requests"][0]["request_id"] in all_rids

        # Step B: when even 1 single item exceeds 15,360B, pop pending_lease_requests completely (NOT []) so approve.html calls load().
        approve_path = REPO_ROOT / "web" / "approve.html"
        oversized_req = {
            "request_id": "lreq_oversized1", "match_code": "ABCD", "status": "PENDING", "expires_at": time.time() + 300,
            "scope": "read_write", "request_kind": "write_upgrade", "discovery": False, "standing": False,
            "caller_project": "P" * 180, "project_name": "N" * 180, "session_title": "T" * 180, "reason": "R" * 400,
        }
        boot_big = {"unlocked": True, "has_passkeys": False, "password_allowed": True, "cookie_valid": False, "pending_lease_requests": [oversized_req], "lease_defaults": {"max_duration_hours": 4, "revisit_seconds": 3600}}
        step_b_bytes = lease_web_routes.render_approve_boot_html(approve_path, "tag1", boot_big, "lease_request=lreq_oversized1", web_routes._render_tagged_html)
        assert len(step_b_bytes) < 15360
        boot_b = _extract_boot(step_b_bytes.decode("utf-8"))
        assert boot_b["unlocked"] is True and "pending_lease_requests" not in boot_b


def test_wave2_sentinel_hardening_invariants(sandbox: dict[str, Any]) -> None:
    """Verify sentinel hardening invariants across discovery, write_upgrade, revisit expiry, lock_bridge, and UI."""
    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        disc_tok = _mint_discovery(client, 1, chat_label="Sentinel Disc")
        disc_lid = session_leases.validate_lease_token_only(sandbox["bg"], disc_tok, touch=False)["lease"]["lease_id"]
        with pytest.raises(ValueError): session_leases.update_session_lease(sandbox["bg"], disc_lid, scope="read_write")
        assert _mcp(client, 3, "get_session_tree", {"lease_token": disc_tok, "include_stats": True})["status"] == "LEASE_NOT_MOUNTED"
        mm = _mcp(client, 4, "unlock_sessions", {"lease_token": disc_tok, "caller_project": "Beta Platform", "target_session": _CONV_A, "search_query": "q"})
        disc_after = session_leases.validate_lease_token_only(sandbox["bg"], disc_tok, touch=False)["lease"]
        assert mm["status"] == "LEASE_SCOPE_MISMATCH" and disc_after["discovery"] is True and disc_after["mounted"] is False
        tok_a, tok_b = _mint_discovery(client, 10, chat_label="Tok A"), _mint_discovery(client, 20, chat_label="Tok B")
        assert _mcp(client, 12, "load_session_into_gemini", {"session_identifier": _CONV_A, "lease_token": tok_a})["ok"]
        assert _mcp(client, 22, "load_session_into_gemini", {"session_identifier": _CONV_B, "lease_token": tok_b})["ok"]
        up_a = _mcp(client, 13, "unlock_sessions", {"lease_token": tok_a, "scope": "read_write", "reason": "Up A"})
        up_b = _mcp(client, 23, "unlock_sessions", {"lease_token": tok_b, "scope": "read_write", "reason": "Up B"})
        assert _mcp(client, 30, "unlock_sessions", {"lease_token": disc_tok, "request_lease_session": up_b["request_id"]})["status"] == "LEASE_NOT_MOUNTED"
        assert _mcp(client, 31, "unlock_sessions", {"lease_token": tok_a, "request_lease_session": up_b["request_id"]})["status"] == "LEASE_SCOPE_MISMATCH"
        lid_a = session_leases.validate_lease_token_only(sandbox["bg"], tok_a, touch=False)["lease"]["lease_id"]
        with session_leases._locked_leases(sandbox["bg"], write=True) as (doc, _, st):
            for rec in doc["leases"]:
                if rec.get("lease_id") == lid_a: rec["revisit_expires_at"], st["save"] = time.time() - 10.0, True
        assert _mcp(client, 32, "unlock_sessions", {"lease_token": tok_a, "request_lease_session": up_a["request_id"]})["status"] in ("PENDING_TIMEOUT", "APPROVED")
        locked = _mcp(client, 33, "lock_bridge", {"lease_token": disc_tok})
        assert locked["ok"] and locked["lease"]["revoked"] is True
    fn_src = (REPO_ROOT / "web" / "v9" / "v9_notifications.js").read_text(encoding="utf-8").split("function buildReqFromNotice", 1)[1].split("function openNoticeItem", 1)[0]
    assert all(k in fn_src for k in ("request_kind", "discovery", "requested_query"))
