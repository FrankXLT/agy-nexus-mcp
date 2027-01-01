"""tests/test_v540_release_closeout.py — Release 5.4.0 standing-fallback claim, 2g mem limit, and version parity tests."""
from __future__ import annotations

import functools
import json
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR = REPO_ROOT / "src", REPO_ROOT / "web"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    config as cfg,
    lease_discovery,
    lease_requests,
    polyglot_index,
    session_leases,
    web_routes,
)

_SECRET = "c0d1e2f30415263748596a7b8c9d0e1f"
_PID_A = "30000000-0000-4000-8000-000000000001"
_PID_B = "30000000-0000-4000-8000-000000000002"
_CONV_A = "33333333-3333-4333-8333-333333333331"
_CONV_A2 = "33333333-3333-4333-8333-333333333332"
_CONV_B = "44444444-4444-4444-8444-444444444442"


@pytest.fixture()
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create an isolated two-project sandbox for delayed write_upgrade claim verification."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)
    for pid, slug, name in ((_PID_A, "alpha-core", "Alpha Core"), (_PID_B, "beta-platform", "Beta Platform")):
        ws_p = proj_dir / slug
        ws_p.mkdir(parents=True, exist_ok=True)
        (ws_p / "README.md").write_text(f"# {name}\n", encoding="utf-8")
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": name, "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
            encoding="utf-8",
        )
    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, "
        "status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)"
    )
    for cid, title, pid, slug in (
        (_CONV_A, "Alpha Pinned", _PID_A, "alpha-core"),
        (_CONV_A2, "Alpha Peer", _PID_A, "alpha-core"),
        (_CONV_B, "Beta Pinned", _PID_B, "beta-platform"),
    ):
        ws_p = proj_dir / slug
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
    orig_caw = lease_requests.create_and_wait_lease_request

    @functools.wraps(orig_caw)
    def _fast_caw(*args: Any, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("timeout_s", 0.02)
        return orig_caw(*args, **kwargs)

    monkeypatch.setattr(lease_requests, "create_and_wait_lease_request", _fast_caw)
    web_routes._STATS_CACHE.clear()
    polyglot_index._MEM_INDEX_CACHE.clear()
    lease_requests.clear_waiters(clear_all=True)
    return {"bg": bg_dir}


def test_v540_standing_fallback_write_upgrade_delayed_claim(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Confirm expired timed leases backed by standing read_only can create and claim write_upgrade 15-25m later."""
    bg = sandbox["bg"]
    t0 = 1_765_600_000.0
    monkeypatch.setattr(time, "time", lambda: t0)

    stand = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A,
        standing=True, scope="read_only", chat_label="StandA", now=t0,
    )
    stand_tok, stand_id = stand["token"], stand["lease"]["lease_id"]
    timed = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A,
        duration_hours=4, revisit_seconds=900, scope="read_only", chat_label="PinnedChat", now=t0,
    )
    timed_tok, timed_id = timed["token"], timed["lease"]["lease_id"]

    # Case A: Timed lease revisit-expires, falls back to standing lease, binds originating timed_id/session, claimed +20m later.
    t_exp = t0 + 950.0
    monkeypatch.setattr(time, "time", lambda: t_exp)
    assert session_leases.validate_scoped_lease(bg, timed_tok, require_session=False, allow_standing_fallback=False, touch=False)["code"] == "LEASE_REVISIT_EXPIRED"
    fb = session_leases.validate_scoped_lease(bg, timed_tok, require_session=False, allow_standing_fallback=True, touch=False)
    assert fb["ok"] is True and fb["lease"]["lease_id"] == stand_id and fb["lease"]["fallback_from_lease_id"] == timed_id

    pending = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, scope="read_write", reason="Delayed write claim", bg_dir=bg))
    assert pending["status"] == "PENDING_TIMEOUT" and pending["request_kind"] == "write_upgrade"
    rid_a = pending["request_id"]
    rec_a = next((r for r in lease_requests.list_pending_lease_requests(bg) if r["request_id"] == rid_a), None)
    assert rec_a is not None and rec_a["upgrade_from_lease_id"] == timed_id and rec_a["session_id"] == _CONV_A

    monkeypatch.setattr(time, "time", lambda: t_exp + 10.0)
    assert lease_requests.respond_lease_request(rid_a, "approve", duration_hours=4, scope="read_write", bg_dir=bg)["ok"] is True

    monkeypatch.setattr(time, "time", lambda: t_exp + 1210.0)
    claimed_a = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, request_lease_session=rid_a, bg_dir=bg))
    assert claimed_a["ok"] is True and claimed_a["status"] == "APPROVED"
    assert claimed_a["lease"]["scope"] == "read_write" and claimed_a["token"].startswith("nxl_") and claimed_a["token"] != timed_tok

    # Case B: write_upgrade requested while timed lease is still active (upgrade_from=timed_id), claimed 20m later after max expiry.
    monkeypatch.setattr(time, "time", lambda: t0 + 100.0)
    timed2 = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A,
        duration_hours=1, revisit_seconds=900, scope="read_only", chat_label="PinnedChat2", now=t0 + 100.0,
    )
    timed2_tok, timed2_id = timed2["token"], timed2["lease"]["lease_id"]
    monkeypatch.setattr(time, "time", lambda: t0 + 800.0)
    pending_b = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed2_tok, scope="read_write", reason="Pre-expiry step-up", bg_dir=bg))
    assert pending_b["status"] == "PENDING_TIMEOUT" and pending_b["request_kind"] == "write_upgrade"
    rid_b = pending_b["request_id"]
    rec_b = next((r for r in lease_requests.list_pending_lease_requests(bg) if r["request_id"] == rid_b), None)
    assert rec_b is not None and rec_b["upgrade_from_lease_id"] == timed2_id

    monkeypatch.setattr(time, "time", lambda: t0 + 1100.0)
    assert lease_requests.respond_lease_request(rid_b, "approve", duration_hours=4, scope="read_write", bg_dir=bg)["ok"] is True
    monkeypatch.setattr(time, "time", lambda: t0 + 2300.0)
    assert session_leases.validate_scoped_lease(bg, timed2_tok, require_session=False, allow_standing_fallback=False, touch=False)["ok"] is False
    claimed_b = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed2_tok, target_session=rid_b, bg_dir=bg))
    assert claimed_b["ok"] is True and claimed_b["status"] == "APPROVED" and claimed_b["lease"]["scope"] == "read_write"

    # Direct standing write_upgrade (upgrade_from=stand_id, session=_CONV_A) remains claimable by same-session timed fallback.
    monkeypatch.setattr(time, "time", lambda: t_exp)
    pend_stand = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=stand_tok, scope="read_write", reason="Direct standing step-up", bg_dir=bg))
    rid_s = pend_stand["request_id"]
    assert lease_requests.respond_lease_request(rid_s, "approve", duration_hours=4, scope="read_write", bg_dir=bg)["ok"] is True
    claimed_s = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, request_lease_session=rid_s, bg_dir=bg))
    assert claimed_s["ok"] is True and claimed_s["status"] == "APPROVED" and claimed_s["lease"]["scope"] == "read_write"


def test_v540_standing_fallback_write_upgrade_fail_closed(sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Confirm cross-project, same-project cross-session fallback, revoked-token, and expired claims stay fail-closed."""
    bg = sandbox["bg"]
    t0 = 1_765_700_000.0
    monkeypatch.setattr(time, "time", lambda: t0)

    stand = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, standing=True, scope="read_only", chat_label="StandA", now=t0,
    )
    stand_tok = stand["token"]
    timed_a = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, duration_hours=4, revisit_seconds=900, scope="read_only", chat_label="TimedA", now=t0,
    )
    timed_a2 = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A2, duration_hours=4, revisit_seconds=900, scope="read_only", chat_label="TimedA2", now=t0,
    )
    timed_tok, timed_id = timed_a["token"], timed_a["lease"]["lease_id"]
    timed_a2_tok, timed_a2_id = timed_a2["token"], timed_a2["lease"]["lease_id"]
    beta = session_leases.issue_session_lease(
        bg, project_id=_PID_B, project_name="Beta Platform", session_id=_CONV_B, standing=True, scope="read_only", chat_label="StandB", now=t0,
    )

    monkeypatch.setattr(time, "time", lambda: t0 + 950.0)
    pend_stand = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=stand_tok, scope="read_write", reason="StandA step-up", bg_dir=bg))
    rid_stand = pend_stand["request_id"]
    assert lease_requests.respond_lease_request(rid_stand, "approve", duration_hours=4, scope="read_write", bg_dir=bg)["ok"] is True

    # Same-project peer chat _CONV_A2 falling back to StandA must NOT claim _CONV_A's write_upgrade.
    cross_sess = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_a2_tok, request_lease_session=rid_stand, bg_dir=bg))
    assert cross_sess["ok"] is False and cross_sess["status"] == "LEASE_SCOPE_MISMATCH"

    # Expired _CONV_A2 requesting write_upgrade without target_session must bind its own session & lease_id, never StandA's _CONV_A.
    pend_a2 = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_a2_tok, scope="read_write", reason="Own session upgrade", bg_dir=bg))
    rec_a2 = next((r for r in lease_requests.list_pending_lease_requests(bg) if r["request_id"] == pend_a2["request_id"]), None)
    assert rec_a2 is not None and rec_a2["session_id"] == _CONV_A2 and rec_a2["upgrade_from_lease_id"] == timed_a2_id

    pending = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, scope="read_write", reason="Fail closed check", bg_dir=bg))
    rid = pending["request_id"]
    assert lease_requests.respond_lease_request(rid, "approve", duration_hours=4, scope="read_write", bg_dir=bg)["ok"] is True

    cross = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=beta["token"], request_lease_session=rid, bg_dir=bg))
    assert cross["ok"] is False and cross["status"] == "LEASE_SCOPE_MISMATCH"

    assert session_leases.revoke_lease(bg, timed_id)["ok"] is True
    revoked = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_tok, request_lease_session=rid, bg_dir=bg))
    assert revoked["ok"] is False and revoked["status"] == "LEASE_REVOKED"

    # Past-30m unapproved request must expire and refuse approval.
    timed_active = session_leases.issue_session_lease(
        bg, project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, duration_hours=4, revisit_seconds=900, scope="read_only", chat_label="TimedActive", now=t0 + 950.0,
    )
    pend_exp = json.loads(lease_discovery.handle_unlock_sessions_call(lease_token=timed_active["token"], scope="read_write", reason="Expiry window check", bg_dir=bg))
    monkeypatch.setattr(time, "time", lambda: t0 + 950.0 + 1850.0)
    expired_resp = lease_requests.respond_lease_request(pend_exp["request_id"], "approve", duration_hours=4, scope="read_write", bg_dir=bg)
    assert expired_resp["ok"] is False and "EXPIRED" in str(expired_resp.get("code") or expired_resp.get("status") or "").upper()


def test_v540_docker_compose_2g_memory_headroom() -> None:
    """Verify Nexus service container memory limit is raised to 2g in docker-compose.yml."""
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "mem_limit: 2g" in compose
    assert "mem_limit: 512m" not in compose
    assert "mem_limit: 1g" not in compose


def test_v540_release_metadata_showcase_and_sw_parity() -> None:
    """Verify v5.4.0 version alignment across package, changelog, roadmap, web shell, and showcase."""
    import agy_nexus

    assert agy_nexus.__version__ == "5.6.6"
    assert 'version = "5.6.6"' in (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    srv = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert srv["version"] == "5.6.6" and srv["packages"][0]["identifier"].endswith(":5.6.6")
    ch = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [5.6.6]" in ch and "## [5.6.1]" in ch and "## [5.6.0]" in ch and "## [5.5.3]" in ch and "## [5.5.2]" in ch and "## [5.4.3]" in ch and "## [5.4.1]" in ch and "## [5.4.0]" in ch and ch.index("## [5.6.6]") < ch.index("## [5.6.1]") < ch.index("## [5.6.0]") < ch.index("## [5.5.3]") < ch.index("## [5.5.2]") < ch.index("## [5.4.3]") < ch.index("## [5.4.1]") < ch.index("## [5.4.0]") < ch.index("## [5.3.2]")
    rm = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    shipped = rm.split("## [Shipped]", 1)[1].split("## [Planned]", 1)[0]
    assert "### NEXUS-5.6.5" in shipped and "### NEXUS-5.6.1" in shipped and "### NEXUS-5.6.0" in shipped and "### NEXUS-5.5.3" in shipped and "### NEXUS-5.5.2" in shipped and "### NEXUS-5.4.3" in shipped and "### NEXUS-5.4.1" in shipped and "### NEXUS-5.4.0" in shipped
    if "## [Planned]" in rm:
        planned = rm.split("## [Planned]", 1)[1]
        assert "### NEXUS-5.6.5" not in planned and "### NEXUS-5.6.1" not in planned and "### NEXUS-5.6.0" not in planned and "### NEXUS-5.5.3" not in planned and "### NEXUS-5.5.2" not in planned and "### NEXUS-5.4.3" not in planned and "### NEXUS-5.4.1" not in planned and "### NEXUS-5.4.0" not in planned
    assert 'CACHE_NAME = "agy-nexus-v5.6.6"' in (WEB_DIR / "sw.js").read_text(encoding="utf-8")
    for rel in ("index.html", "v9/index.html", "site/index.html", "site/docs.html", "demo_snapshot.js"):
        txt = (WEB_DIR / rel).read_text(encoding="utf-8")
        assert "5.6.6" in txt, f"Missing 5.6.6 in web/{rel}"
