"""tests/test_v493_dual_review_isolation.py — AGY-Nexus v4.9.3 Dual-Review Isolation Regression Suite."""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (  # noqa: E402
    config as cfg, handoff, handoff_queue, hygiene, lease_policy, lease_requests,
    media, passkey_auth, passkey_store, polyglot_index, recovery_auth, relay_bus,
    relay_store, routing, search, server, session_leases, session_tree, stats, tools_media,
    tools_ops, tools_relay, tools_session, tools_workspace, virtual_uris,
    web_auth_routes, web_push, web_routes, webhook_notifier, workflows,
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


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    if not root.exists():
        return {}
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture()
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create a hermetic tmp_path Nexus sandbox with 2 projects, SQLite DB, brain logs, and clean env."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)

    ws_a, ws_b = proj_dir / _SYNTHETIC_PROJECTS[_PID_A]["slug"], proj_dir / _SYNTHETIC_PROJECTS[_PID_B]["slug"]
    for pid, ws_p in ((_PID_A, ws_a), (_PID_B, ws_b)):
        _init_git_repo(ws_p, _SYNTHETIC_PROJECTS[pid]["slug"])
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": _SYNTHETIC_PROJECTS[pid]["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
            encoding="utf-8",
        )

    now_utc = datetime.now(timezone.utc)
    ts_a = (now_utc - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ts_b = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries "
        "(conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, "
        "step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, "
        "workspace_uris TEXT, parent_conversation_id TEXT)"
    )
    rows = [
        (_CONV_A, "Alpha Nexus Session", _PID_A, ws_a, ts_a),
        (_CONV_B, "Beta Platform Session", _PID_B, ws_b, ts_b),
        (_CONV_SPAWN, "Spawned Nexus Session", _PID_A, ws_a, ts_a),
    ]
    for cid, title, pid, ws_p, mod_ts in rows:
        con.execute(
            "INSERT INTO conversation_summaries VALUES (?, ?, ?, 'IDLE', 12, ?, 0, 0, ?, '')",
            (cid, title, pid, mod_ts, json.dumps([f"file://{ws_p}"])),
        )
        sdir = brain_dir / cid
        up_dir, logs_dir = sdir / "scratch" / "uploads_20261203_120000", sdir / ".system_generated" / "logs"
        up_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)
        (sdir / "task.md").write_text(f"# {title}\n- [x] Verify\n", encoding="utf-8")
        (sdir / "walkthrough.md").write_text(
            f"# Walkthrough {title}\nVerified deterministic regression checks across workspace.\n", encoding="utf-8",
        )
        (up_dir / "01_shot.png").write_bytes(_PNG_1X1)
        (logs_dir / "transcript.jsonl").write_text(
            json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": mod_ts, "content": f"Log for {title}"}) + "\n",
            encoding="utf-8",
        )
    con.commit()
    con.close()

    base_t = now_utc.timestamp()
    os.utime(brain_dir / _CONV_A, (base_t - 7200, base_t - 7200))
    os.utime(brain_dir / _CONV_B, (base_t, base_t))

    state_dict: dict[str, Any] = {
        "unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [],
        "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0,
        "auto_resolved_calls": 0, "session_index_map": {}, "session_workspace_map": {},
        "session_workspace_uris_map": {}, "session_project_map": {}, "session_title_map": {},
    }
    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": cfg_ws_dir, "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir,
        "AGY_PRESENCE_DIR": data_dir / "presence", "STATE_FILE": bg_dir / "session_state.json", "SESSION_STATE": state_dict,
    }
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("agy_nexus.") and mod is not None:
            for k, v in attrs.items():
                if hasattr(mod, k):
                    monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    for env_k in (
        "PASS_HASH", "AGY_RECOVERY_ALLOWED_IPS", "AGY_RECOVERY_PASSWORD", "AGY_RECOVERY_PASSWORD_HASH",
        "AGY_TRUSTED_PROXIES", "AGY_WEBAUTHN_RP_ID", "AGY_WEBAUTHN_ORIGINS", "AGY_NOTEBOOK_EXPORT_DIR",
        "AG_BRIDGE_OVERWATCH_URL", "AG_BRIDGE_PUBLIC_URL", "AG_BRIDGE_DOMAIN", "SUBDOMAIN_HASH",
    ):
        monkeypatch.delenv(env_k, raising=False)
    web_routes._STATS_CACHE.clear()
    polyglot_index._MEM_INDEX_CACHE.clear()
    lease_requests.clear_waiters(clear_all=True)
    return {"tmp": tmp_path, "bg": bg_dir, "brain": brain_dir, "data": data_dir, "cfg": cfg_dir, "ws_a": ws_a, "ws_b": ws_b}


def test_handoff_cross_project_session_and_shared_selection_isolation(
    sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify cross-project session/ticket handoff denials leave brain/retirement/bridge/SESSION_STATE untouched."""
    tok_a = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_handoff",
    )["token"]
    tok_b = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_B, project_name="Beta Platform", session_id=_CONV_B, scope="read_handoff",
    )["token"]

    brain_b = sandbox["brain"] / _CONV_B
    snap_before = _snapshot_tree(brain_b)
    bridge_calls: list[dict[str, Any]] = []

    def _fake_bridge(payload: dict[str, Any]) -> dict[str, Any]:
        bridge_calls.append(dict(payload))
        return {"ok": True, "conversation_id": _CONV_SPAWN, "project_id": _PID_A, "project_name": "Alpha Core", "workspace_path": str(sandbox["ws_a"])}

    monkeypatch.setattr(handoff, "_post_bridge", _fake_bridge)

    # 1. Cross-project session_identifier=_CONV_B under Project A lease (both update and create_new_session+retire)
    for extra_kw in (
        {"create_new_session": False, "retire_session": True, "resume_headless": True},
        {"create_new_session": True, "retire_session": True, "resume_headless": False},
    ):
        denied = json.loads(handoff.send_handoff_and_resume(
            research_markdown="# Cross Session\nVerify isolation.",
            session_identifier=_CONV_B, project_name="Alpha Core", workspace_path=str(sandbox["ws_a"]),
            caller_project="Alpha Core", lease_token=tok_a, **extra_kw,
        ))
        assert denied["ok"] is False and denied["status"] == "LEASE_SCOPE_MISMATCH"
    assert _snapshot_tree(brain_b) == snap_before
    assert not (brain_b / "RETIRED.json").exists()
    assert bridge_calls == []

    # 2. Foreign staged ticket under RESUME_STAGED rejected with LEASE_SCOPE_MISMATCH
    staged_b = json.loads(handoff.send_handoff_and_resume(
        research_markdown="# Beta Task\nStage foreign ticket.",
        caller_project="Beta Platform", project_name="Beta Platform", workspace_path=str(sandbox["ws_b"]),
        lease_token=tok_b,
    ))
    assert staged_b["ok"] is True and staged_b["status"] == "STAGED_ONLY"
    hid_b = staged_b["handoff_id"]
    foreign_res = json.loads(handoff.send_handoff_and_resume(
        research_markdown=f"RESUME_STAGED:{hid_b}", handoff_id=hid_b,
        caller_project="Alpha Core", lease_token=tok_a,
    ))
    assert foreign_res["ok"] is False and foreign_res["status"] == "LEASE_SCOPE_MISMATCH"
    assert _snapshot_tree(brain_b) == snap_before and bridge_calls == []

    # 3. Global SESSION_STATE shared selection pointers remain untouched across scoped Project A / B calls
    cfg.SESSION_STATE["selected_session"] = "sentinel-session"
    cfg.SESSION_STATE["selected_workspace"] = str(sandbox["ws_a"])
    cfg.SESSION_STATE["selected_project"] = "sentinel-project"

    ok_a = json.loads(handoff.send_handoff_and_resume(
        research_markdown="# Alpha Work\nRun scoped handoff.",
        session_identifier=_CONV_A, caller_project="Alpha Core", project_name="Alpha Core",
        workspace_path=str(sandbox["ws_a"]), lease_token=tok_a,
    ))
    ok_b = json.loads(handoff.send_handoff_and_resume(
        research_markdown="# Beta Work\nRun scoped handoff.",
        session_identifier=_CONV_B, caller_project="Beta Platform", project_name="Beta Platform",
        workspace_path=str(sandbox["ws_b"]), lease_token=tok_b,
    ))
    assert ok_a["ok"] is True and ok_b["ok"] is True
    assert cfg.SESSION_STATE["selected_session"] == "sentinel-session"
    assert cfg.SESSION_STATE["selected_workspace"] == str(sandbox["ws_a"])
    assert cfg.SESSION_STATE["selected_project"] == "sentinel-project"


def test_canonical_project_matches_rejects_traversal_and_polyglot_fail_closed(
    sandbox: dict[str, Any],
) -> None:
    """Verify traversal rejection, strict polyglot boundary, search repo clamping, and 'latest' lease scoping."""
    ws_a, ws_b = sandbox["ws_a"], sandbox["ws_b"]
    trav = f"{ws_a}/../{ws_b.name}"
    assert lease_policy.canonical_project_matches(trav, _PID_A, ws_a.name) is False

    tok_a = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_only",
    )["token"]
    relay_err = json.loads(tools_relay.list_relay_headers(caller_project=trav, lease_token=tok_a))
    assert relay_err["ok"] is False and relay_err["status"] == "LEASE_SCOPE_MISMATCH"

    cfg.SESSION_STATE["selected_workspace"] = str(ws_a)
    with pytest.raises(PermissionError):
        polyglot_index.resolve_polyglot_workspace("/tmp/outside_non_pillar_999", strict_explicit=True)

    unlocked = json.loads(tools_session.unlock_sessions(search_query="alpha", lease_token=tok_a))
    assert unlocked["ok"] is True
    repos = unlocked["search_results"]["available_repositories"]
    assert ws_a.name in repos and ws_b.name not in repos and set(repos) == {ws_a.name}

    ws_latest = json.loads(tools_workspace.ask_workspace_readonly(
        question="Read latest session", session_identifier="latest", lease_token=tok_a,
    ))
    assert ws_latest["ok"] is True and ws_latest["conversation_id"] == _CONV_A

    vis_blocks = tools_media.inspect_visual_artifacts(targets="#01", session_identifier="latest", lease_token=tok_a)
    vis_meta = json.loads(vis_blocks[0].text)
    assert vis_meta["ok"] is True and vis_meta["conversation_id"] == _CONV_A


def test_ops_stats_export_scope_and_readonly_mutation_guards(sandbox: dict[str, Any]) -> None:
    """Verify stats workspace scoping, read_only stop/export denials, and export_notebook scoping + nxl_ scrubbing."""
    ws_a, ws_b = sandbox["ws_a"], sandbox["ws_b"]
    tok_ro = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_only",
    )["token"]
    tok_rw = session_leases.issue_session_lease(
        sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_handoff",
    )["token"]

    stats_raw = tools_ops.manage_background_run(action="stats", lease_token=tok_ro)
    assert hygiene.within_wire_budget(stats_raw) is True
    stats_res = json.loads(stats_raw)
    assert stats_res["ok"] is True and "top_workspaces" not in stats_res
    report = stats_res["ascii_mobile_report"]
    assert "WORKSPACES" in report and ws_a.name in report and ws_b.name not in report

    for denied_act in ("stop", "export_notebook"):
        den = json.loads(tools_ops.manage_background_run(action=denied_act, lease_token=tok_ro))
        assert den["ok"] is False and den["status"] == "LEASE_SCOPE_DENIED"

    leak = "nxl_NotebookExportSecret987654321"
    (sandbox["brain"] / _CONV_A / "walkthrough.md").write_text(
        f"# Alpha Walkthrough\nCompleted checks with leaked secret {leak} that must be scrubbed.\n",
        encoding="utf-8",
    )
    (sandbox["brain"] / _CONV_B / "walkthrough.md").write_text(
        "# Beta Walkthrough\nForeign project B walkthrough that must never be exported under Project A lease.\n",
        encoding="utf-8",
    )

    exp_res = json.loads(tools_ops.manage_background_run(action="export_notebook", lease_token=tok_rw))
    assert exp_res["ok"] is True and exp_res["total_exported"] >= 1
    exported_cids = {rec["conversation_id"] for rec in exp_res["files"]}
    assert _CONV_A in exported_cids and _CONV_B not in exported_cids

    export_dir = Path(exp_res["export_dir"])
    md_files = list(export_dir.glob("*.md"))
    assert md_files
    combined = "\n".join(p.read_text(encoding="utf-8") for p in md_files)
    assert _CONV_B not in combined and "Beta Walkthrough" not in combined
    assert leak not in combined and lease_policy.REDACTED_LEASE_TOKEN in combined


@pytest.mark.asyncio
async def test_lease_request_and_relay_bus_nxl_scrubbing(
    sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify nxl_ tokens are scrubbed across lease_requests.json, relay_notices.json, SSE frames, and web_push."""
    leak = "nxl_SecretLeakTestToken123456"
    redacted = lease_policy.REDACTED_LEASE_TOKEN
    push_payloads: list[dict[str, Any]] = []

    monkeypatch.setattr(
        web_push, "send_push_notification",
        lambda payload, bg_dir=None: push_payloads.append(dict(payload)) or {"ok": True, "sent": 1, "pruned": 0, "failed": 0},
    )
    monkeypatch.setattr(webhook_notifier, "send_webhook_event", lambda payload, bg_dir=None: {"ok": True, "skipped": True})

    loop = asyncio.get_running_loop()
    sse_queue, unsub = relay_bus.subscribe_sse(loop=loop)
    try:
        req_res = await asyncio.to_thread(
            lease_requests.create_and_wait_lease_request,
            caller_project=f"Alpha Core {leak}",
            session_identifier=_CONV_A,
            reason=f"Audit {leak}",
            chat_label=f"Label {leak}",
            bg_dir=sandbox["bg"],
            timeout_s=0.05,
        )
        assert req_res["status"] == "PENDING_TIMEOUT"

        pub_res = relay_bus.publish_event(
            "build_status",
            title=f"Build Alert {leak}",
            body=f"Detected {leak} in build output",
            url=f"/web?token={leak}",
            data={"info": f"nested {leak}"},
            dedupe_key=f"dedupe-{leak}",
            bg_dir=sandbox["bg"],
            dispatch_async=False,
        )
        assert pub_res["ok"] is True

        for _ in range(30):
            if len(push_payloads) >= 2 and sse_queue.qsize() >= 2:
                break
            await asyncio.sleep(0.02)

        frames: list[dict[str, Any]] = []
        while not sse_queue.empty():
            frames.append(sse_queue.get_nowait())
    finally:
        unsub()

    reqs_disk = (sandbox["bg"] / "lease_requests.json").read_text(encoding="utf-8")
    notices_disk = (sandbox["bg"] / "relay_notices.json").read_text(encoding="utf-8")
    frames_dump = json.dumps(frames)
    push_dump = json.dumps(push_payloads)

    assert len(frames) >= 2 and len(push_payloads) >= 2
    for label, blob in (
        ("lease_requests.json", reqs_disk),
        ("relay_notices.json", notices_disk),
        ("sse_frames", frames_dump),
        ("web_push_payloads", push_dump),
    ):
        assert leak not in blob, f"Leak found in {label}"
        assert redacted in blob, f"Redaction marker missing in {label}"


def test_recovery_auth_under_webauthn_rp_ipv4_mapped_proxy_and_ssr_desc(
    sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify IPv4-mapped trusted proxy, HTTP LAN verify/logout under WebAuthn RP envs, Origin rejection, and SSR desc."""
    monkeypatch.setenv("AGY_WEBAUTHN_RP_ID", "nexus.example.invalid")
    monkeypatch.setenv("AGY_WEBAUTHN_ORIGINS", "https://nexus.example.invalid")
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "192.168.50.0/24")
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "lan-recovery-secret")
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.0.0.0/24")

    mapped_scope = {"client": ("::ffff:10.0.0.5%eth0", 44321)}
    assert passkey_store._is_trusted_proxy(mapped_scope) is True
    assert recovery_auth._is_trusted_proxy_peer(mapped_scope) is True
    assert recovery_auth.resolve_client_ip({"x-forwarded-for": "192.168.50.25"}, mapped_scope) == ("192.168.50.25", True)
    assert recovery_auth.is_recovery_ip_allowed({"x-forwarded-for": "192.168.50.25"}, mapped_scope) == (True, "192.168.50.25")

    app = server.build_nexus_http_app(_SECRET)
    lan_hdrs = {
        "X-Forwarded-For": "192.168.50.25",
        "X-Forwarded-Proto": "http",
        "Origin": "http://192.168.50.10:8765",
        "Sec-Fetch-Site": "same-origin",
    }
    with TestClient(app, base_url="http://192.168.50.10:8765", client=("::ffff:10.0.0.5%eth0", 50060)) as client:
        v_resp = client.post("/web/api/auth/verify", headers=lan_hdrs, json={"password": "lan-recovery-secret"})
        assert v_resp.status_code == 200 and v_resp.json()["ok"] is True
        sc_hdr = v_resp.headers.get("set-cookie", "")
        assert "HttpOnly" in sc_hdr and "SameSite=Strict" in sc_hdr and "Secure" not in sc_hdr

        evil_resp = client.post(
            "/web/api/auth/logout",
            headers={**lan_hdrs, "Origin": "https://evil.example"},
            json={},
        )
        assert evil_resp.status_code == 403 and evil_resp.json()["code"] == "ORIGIN_MISMATCH"

        ok_logout = client.post("/web/api/auth/logout", headers=lan_hdrs, json={})
        assert ok_logout.status_code == 200 and ok_logout.json()["ok"] is True

    raw_html = (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    rendered = passkey_store.apply_html_boot_gate(
        raw_html, "v493-test", {"unlocked": False, "has_passkeys": True, "password_allowed": False},
    )
    m_desc = re.search(r'<p\b[^>]*\bid=["\']v9AuthDesc["\'][^>]*>(.*?)</p>', rendered, flags=re.I | re.S)
    assert m_desc is not None
    assert "or recovery password" not in m_desc.group(1).lower()
    assert "passkey" in m_desc.group(1).lower()


def test_scope_tree_bundle_and_session_tree_rerenders_ascii_tree(sandbox: dict[str, Any]) -> None:
    """Verify scope_tree_bundle, get_session_tree, and manage_background_run re-render ascii_tree without foreign leaks."""
    lease_pid, pid_b = "alpha-app", "beta-svc"
    conv_a, conv_b = "44444444-4444-4444-8444-444444444444", "55555555-5555-4555-8555-555555555555"
    ws_a, ws_b = sandbox["ws_a"].parent / lease_pid, sandbox["ws_a"].parent / pid_b
    now_dt = datetime.now(timezone.utc)
    mod_iso, now_ts = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), now_dt.timestamp()

    con = sqlite3.connect(str(sandbox["data"] / "conversation_summaries.db"))
    con.execute("ALTER TABLE conversation_summaries ADD COLUMN preview TEXT DEFAULT ''")
    for pid, pname, ws_p, cid, title in (
        (lease_pid, "Alpha App", ws_a, conv_a, "Alpha Core Session"),
        (pid_b, "Beta Service", ws_b, conv_b, "Beta Review for alpha-app"),
    ):
        ws_p.mkdir(parents=True, exist_ok=True)
        (sandbox["cfg"] / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": pname, "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
            encoding="utf-8",
        )
        (sandbox["brain"] / cid).mkdir(parents=True, exist_ok=True)
        (sandbox["brain"] / cid / "task.md").write_text(f"# {title}\n", encoding="utf-8")
        con.execute(
            "INSERT INTO conversation_summaries (conversation_id, title, project_id, status, step_count, last_modified_time, not_fully_idle, killed, workspace_uris, parent_conversation_id, preview) VALUES (?, ?, ?, 'IDLE', 5, ?, 0, 0, ?, '', '')",
            (cid, title, pid, mod_iso, json.dumps([f"file://{ws_p}"])),
        )
    con.commit()
    con.close()

    hid_a = handoff_queue.record_handoff_ticket(sandbox["bg"], full_markdown="# Alpha Handoff\nBody", chars_written=20, repo_slug=lease_pid, title="Alpha Handoff", project_id=lease_pid, project_name="Alpha App", workspace_path=str(ws_a))["handoff_id"]
    hid_b = handoff_queue.record_handoff_ticket(sandbox["bg"], full_markdown="# Beta Handoff for alpha-app\nBody", chars_written=30, repo_slug=pid_b, title="Beta Handoff for alpha-app", project_id=pid_b, project_name="Beta Service", workspace_path=str(ws_b))["handoff_id"]
    cfg.SESSION_STATE["active_contexts"] = {
        conv_a: {"conversation_id": conv_a, "title": "Alpha Core Session", "project_id": lease_pid, "project_name": "Alpha App", "workspace": str(ws_a), "mode": "PINNED", "last_tool": "test", "last_used_at": now_ts},
        conv_b: {"conversation_id": conv_b, "title": "Beta Review for alpha-app", "project_id": pid_b, "project_name": "Beta Service", "workspace": str(ws_b), "mode": "PINNED", "last_tool": "test", "last_used_at": now_ts},
    }
    cfg.SESSION_STATE["selected_session"], cfg.SESSION_STATE["selected_workspace"] = conv_b, str(ws_b)

    raw_tree = session_tree.build_project_session_tree(project_filter=lease_pid, bg_dir=sandbox["bg"])
    assert "beta" in raw_tree["ascii_tree"].lower() and "SLOTS: 2" in raw_tree["ascii_tree"]
    mut_pg = next(p for p in raw_tree["projects"] if p["project_id"] == lease_pid)
    mut_pg["sessions"].append({"conversation_id": conv_b, "project_id": pid_b, "title": "Beta Leak", "workspace_path": str(ws_b), "is_running": True, "is_pinned": True})
    mut_pg["staged_handoffs"].append({"handoff_id": "beta-99", "project_id": pid_b, "title": "Beta Leak Ticket", "status": "STAGED", "workspace_path": str(ws_b)})
    scoped = lease_policy.scope_tree_bundle(raw_tree, lease_pid)
    assert scoped["projects_count"] == 1 and scoped["sessions_count"] == 1 and scoped["staged_handoffs_count"] == 1
    assert scoped["projects"][0]["staged_count"] == 1 and scoped["routing_telemetry"]["active_slots"] == 1
    assert "SLOTS: 1" in scoped["ascii_tree"] and "beta" not in scoped["ascii_tree"].lower() and conv_b not in scoped["ascii_tree"] and "beta-99" not in scoped["ascii_tree"]

    tok_a = session_leases.issue_session_lease(sandbox["bg"], project_id=lease_pid, project_name="Alpha App", session_id=conv_a, scope="read_only")["token"]
    for res in (json.loads(tools_ops.get_session_tree(lease_token=tok_a)), json.loads(tools_ops.manage_background_run(action="sessions", lease_token=tok_a))):
        assert res["ok"] is True and res["projects_count"] == 1 and res["sessions_count"] == 1 and res["staged_handoffs_count"] == 1
        assert [p["project_id"] for p in res["projects"]] == [lease_pid]
        assert res["routing_telemetry"]["active_slots"] == 1 and [s["conversation_id"] for s in res["routing_telemetry"]["slots"]] == [conv_a] and res["routing_telemetry"]["selected_session"] == ""
        assert "SLOTS: 1" in res["ascii_tree"] and "beta" not in res["ascii_tree"].lower()
        assert conv_a in res["ascii_tree"] and hid_a in res["ascii_tree"]
        blob = json.dumps(res)
        assert conv_b not in blob and hid_b not in blob

