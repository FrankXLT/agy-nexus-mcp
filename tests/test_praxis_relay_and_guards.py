#!/usr/bin/env python3
"""tests/test_praxis_relay_and_guards.py — Selective Praxis Relay, Worktree Guards & Closeout Regressions."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(REPO_ROOT / "src"), str(REPO_ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_nexus
from agy_nexus import (
    config as cfg,
    handoff_queue,
    handoff_queue_store,
    handoff_templates,
    lane_guard,
    praxis_relay,
    project_groups,
    relay_schema,
    relay_store,
    routing as routing_mod,
    session_leases,
    sessions as sess_mod,
    target_resolver,
    tools_praxis,
    tools_relay,
    workflow_gate,
)
import build_github_showcase

SYNTHETIC_PROJECTS: dict[str, dict[str, Any]] = {
    f"10000000-0000-4000-8000-00000000000{i}": {"project_id": f"10000000-0000-4000-8000-00000000000{i}", "name": name, "slug": slug}
    for i, (slug, name) in enumerate((
        ("alpha-core", "Alpha Core"), ("beta-platform", "Beta Platform"), ("gamma-ui", "Gamma UI"),
        ("delta-docs", "Delta Docs"), ("epsilon-ops", "Epsilon Ops"), ("zeta-learn", "Zeta Learn"), ("my-org.github.io", "Eta Hub"),
    ), start=1)
}


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Isolate all AGY paths, SQLite DB, SESSION_STATE, and project manifests under tmp_path."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, config_ws_dir, db_file = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration", data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", config_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)")
    con.commit()
    con.close()

    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir,
        "AGY_DB_FILE": db_file, "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir,
        "AGY_WORKBOOKS_DIR": ws_dir / "workbooks", "AGY_CONFIGURATION_DIR": config_ws_dir,
        "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir, "STATE_FILE": tmp_path / "session_state.json",
    }
    mods = (
        cfg, lane_guard, project_groups, relay_store, relay_schema, tools_relay, handoff_queue,
        handoff_queue_store, praxis_relay, tools_praxis, target_resolver, sess_mod, routing_mod, workflow_gate,
    )
    for mod in mods:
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

    cfg_repo = config_ws_dir / "antigravity-config"
    cfg_repo.mkdir(parents=True, exist_ok=True)
    cfg_pid = "cfg-antigravity-001"
    (cfg_dir / "projects" / f"{cfg_pid}.json").write_text(
        json.dumps({"id": cfg_pid, "name": "Antigravity Config", "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{cfg_repo}"}}]}}),
        encoding="utf-8",
    )

    phrase = "canary praxis relay vault"
    monkeypatch.setattr(cfg, "PASS_HASH", cfg.normalize_phrase(phrase))
    for env_k in ("AGY_RECOVERY_ALLOWED_IPS", "AGY_RECOVERY_PASSWORD", "AGY_RECOVERY_PASSWORD_HASH", "AGY_TRUSTED_PROXIES", "AGY_PROJECT_GROUPS_FILE"):
        monkeypatch.delenv(env_k, raising=False)
    project_groups.set_project_group("core", list(SYNTHETIC_PROJECTS.keys()), label="Core", config_dir=cfg_dir, data_dir=data_dir)
    for k, v in {
        "unlocked_at": 1e12, "selected_session": "", "selected_workspace": "",
        "selected_workspace_uris": [], "selected_project": "", "active_contexts": {},
        "session_index_map": {}, "session_workspace_map": {},
        "session_workspace_uris_map": {}, "session_project_map": {}, "session_title_map": {},
    }.items():
        monkeypatch.setitem(cfg.SESSION_STATE, k, v)

    return {
        "data_dir": data_dir, "brain_dir": brain_dir, "bg_dir": bg_dir,
        "proj_dir": proj_dir, "cfg_repo": cfg_repo, "cfg_pid": cfg_pid,
        "cfg_dir": cfg_dir, "db_file": db_file, "phrase": phrase,
    }


def _mint_lease(
    env: dict[str, Any],
    project_ref: str,
    *,
    scope: str = "read_only",
    session_id: str = "aaaa1111-2222-3333-4444-555566667777",
) -> str:
    """Issue a per-chat nxl_ lease bound to the matching synthetic project or @gemini channel."""
    if project_ref == "gemini":
        pid, pname = "gemini", "gemini"
    else:
        meta = next(
            (m for m in SYNTHETIC_PROJECTS.values() if project_ref in (m["project_id"], m["slug"], m["name"])),
            None,
        )
        assert meta is not None, f"Unknown project_ref {project_ref!r}"
        pid, pname = str(meta["project_id"]), str(meta["name"])
    return session_leases.issue_session_lease(
        env["bg_dir"], project_id=pid, project_name=pname, session_id=session_id, scope=scope,
    )["token"]


def _make_worktree(base: Path, repo_slug: str, branch: str) -> Path:
    wt = base / ".gemini" / "antigravity" / "worktrees" / repo_slug / branch
    wt.mkdir(parents=True, exist_ok=True)
    return wt


def test_praxis_selective_relay_receipt_isolation_and_gemini_channel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify selective praxis_read_relay, worktree receipt isolation, one-way @gemini channel, and inbox hints."""
    env = _setup_isolated_env(tmp_path, monkeypatch)
    alpha_ws = env["proj_dir"] / "alpha-core"
    gamma_ws = env["proj_dir"] / "gamma-ui"
    gamma_wt = _make_worktree(tmp_path, "gamma-ui", "feat-1")

    for empty_ids in ("", []):
        err = json.loads(tools_praxis.praxis_read_relay(ids=empty_ids, workspace=str(gamma_ws)))
        assert err["ok"] is False and err["status"] == "RELAY_IDS_REQUIRED"

    post_grp = relay_store.post_relay_message(
        caller_project="alpha-core", to="@core", kind="STYLE", area="card-tokens",
        summary="Align card border radius across quiet surfaces", affects=["css"],
        what_and_why="Shared radius keeps cards visually consistent across workbench views.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_001.0,
    )
    assert post_grp["ok"] is True
    assert post_grp["message"]["scope"] == "group" and post_grp["message"]["group_tag"] == "core"
    grp_id = post_grp["message"]["id"]

    raw_wt_read = tools_praxis.praxis_read_relay(ids=grp_id, workspace=str(gamma_wt))
    assert len(raw_wt_read.encode("utf-8")) < 18_000
    wt_read = json.loads(raw_wt_read)
    assert wt_read["ok"] is True and len(wt_read["messages"]) == 1 and wt_read["messages"][0]["id"] == grp_id

    gamma_pid = "10000000-0000-4000-8000-000000000003"
    beta_pid = "10000000-0000-4000-8000-000000000002"
    receipts_grp = wt_read["messages"][0]["receipts"]
    assert receipts_grp[gamma_pid]["status"] == "read"
    assert receipts_grp[beta_pid]["status"] == "unseen"

    # Parent repo read works identically for a fresh @all-default message without mutating foreign receipts
    post_all2 = relay_store.post_relay_message(
        caller_project="alpha-core", kind="FYI", area="tokens-v2",
        summary="Second note for parent workspace read check", affects=["css"],
        what_and_why="Verifies direct parent repo resolution matches worktree isolation.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_002.0,
    )
    assert post_all2["message"]["scope"] == "all" and post_all2["message"]["group_tag"] == ""
    all2_id = post_all2["message"]["id"]
    parent_read = json.loads(tools_praxis.praxis_read_relay(ids=all2_id, workspace=str(gamma_ws)))
    assert parent_read["ok"] is True
    assert parent_read["messages"][0]["receipts"][gamma_pid]["status"] == "read"
    assert parent_read["messages"][0]["receipts"][beta_pid]["status"] == "unseen"

    # Upward @gemini QUESTION: praxis_read_relay preserves gemini=unseen; Gemini tools surface and reply cleanly
    gem_post = json.loads(tools_praxis.praxis_post_relay(
        workspace=str(alpha_ws), to="@gemini", kind="QUESTION", area="quota-seam",
        summary="Confirm whether to pause after local staging",
        what_and_why="Need Gemini guidance on whether to stop at staging before deploying.",
    ))
    assert gem_post["ok"] is True
    gem_msg = gem_post["message"]
    gem_id = gem_msg["id"]
    assert gem_msg["scope"] == "gemini" and gem_msg["is_gemini_request"] is True
    assert gem_msg["receipts"]["gemini"]["status"] == "unseen"

    sender_read = json.loads(tools_praxis.praxis_read_relay(ids=gem_id, workspace=str(alpha_ws)))
    assert sender_read["ok"] is True
    assert sender_read["messages"][0]["receipts"]["gemini"]["status"] == "unseen"
    assert sender_read["messages"][0]["gemini_status"] == "unseen"

    alpha_tok = _mint_lease(env, "alpha-core", scope="read_write")
    gem_hdrs = json.loads(tools_relay.list_relay_headers(caller_project="alpha-core", unread_only=True, lease_token=alpha_tok))
    assert gem_hdrs["ok"] is True
    assert any(h["id"] == gem_id and h["is_gemini_request"] is True and h["gemini_status"] == "unseen" for h in gem_hdrs["headers"])

    gem_read = json.loads(tools_relay.read_relay_messages(caller_project="alpha-core", ids=gem_id, lease_token=alpha_tok))
    assert gem_read["ok"] is True and gem_read["messages"][0]["receipts"]["gemini"]["status"] == "read"

    gem_replied = json.loads(tools_relay.mark_relay_status(
        caller_project="alpha-core", ids=gem_id, status="replied", lease_token=alpha_tok,
    ))
    assert gem_replied["ok"] is True and gem_replied["receipt_status"] == "replied" and gem_id in gem_replied["updated_ids"]
    gem_after = json.loads(tools_relay.list_relay_headers(caller_project="alpha-core", unread_only=True, lease_token=alpha_tok))
    assert all(h["id"] != gem_id for h in gem_after["headers"])

    # pending_directed_relays on inbox & claim returns ONLY unseen directed notes for that workspace
    relay_store.post_relay_message(
        caller_project="alpha-core", to="@all", kind="FYI", area="all-note",
        summary="Broadcast @all note excluded from pending directed", affects=["mcp"],
        what_and_why="Broadcast notes must not clutter directed inbox hints.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_003.0,
    )
    relay_store.post_relay_message(
        caller_project="gamma-ui", to="@gemini", kind="QUESTION", area="upward",
        summary="Pure @gemini question excluded from directed inbox", affects=["css"],
        what_and_why="Upward questions go to Gemini, not local IDE directed hints.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_004.0,
    )
    relay_store.post_relay_message(
        caller_project="alpha-core", to="@beta-platform", kind="HANDOFF", area="other-lane",
        summary="Directed note to platform must not appear for gamma-ui", affects=["html"],
        what_and_why="Directed hints are strictly scoped to the addressed target project.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_005.0,
    )
    dir_gamma = relay_store.post_relay_message(
        caller_project="alpha-core", to="@gamma-ui", kind="HANDOFF", area="drawer-gap",
        summary="Fix drawer padding alignment on quiet cards", affects=["css"],
        what_and_why="Only this unseen directed note should surface for gamma-ui.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_006.0,
    )
    dir_id = dir_gamma["message"]["id"]

    inbox = json.loads(tools_praxis.praxis_handoff_inbox(workspace=str(gamma_ws)))
    assert inbox["ok"] is True
    assert [h["id"] for h in inbox["pending_directed_relays"]] == [dir_id]

    t_gamma = handoff_queue.record_handoff_ticket(
        env["bg_dir"], full_markdown="# Fix Drawer Padding\nAlign card padding.", chars_written=42,
        repo_slug="gamma-ui", title="Fix Drawer Padding", project_id=gamma_pid,
        project_name="Gamma UI", workspace_path=str(gamma_ws),
    )
    claim_ok = json.loads(tools_praxis.praxis_claim_handoff(
        handoff_id=t_gamma["handoff_id"], workspace=str(gamma_ws), conversation_id="aaaa1111-2222-3333-4444-555566667777",
    ))
    assert claim_ok["ok"] is True and claim_ok["status"] == "CLAIMED"
    assert [h["id"] for h in claim_ok["pending_directed_relays"]] == [dir_id]


def test_workspace_claim_guard_mismatch_and_worktree_match(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify WORKSPACE_MISMATCH across main repo, foreign worktree, and SQLite conversation_id, plus matching worktree claim."""
    env = _setup_isolated_env(tmp_path, monkeypatch)
    t_cfg = handoff_queue.record_handoff_ticket(
        env["bg_dir"], full_markdown="# Sync Agent Definitions\nUpdate global agent config.", chars_written=56,
        repo_slug="antigravity-config", title="Sync Agent Definitions", project_id=env["cfg_pid"],
        project_name="Antigravity Config", workspace_path=str(env["cfg_repo"]),
    )
    hid = t_cfg["handoff_id"]
    assert hid == "antigravity-config-01"

    alpha_ws = env["proj_dir"] / "alpha-core"
    alpha_wt = _make_worktree(tmp_path, "alpha-core", "fix-branch")
    cfg_wt = _make_worktree(tmp_path, "antigravity-config", "feat")

    cid_alpha = "99998888-7777-6666-5555-444433332222"
    alpha_scratch_md = env["brain_dir"] / cid_alpha / "scratch" / "gemini_research_handoff.md"
    for label, kwargs in (
        ("unindexed_conv_id", {"handoff_id": "", "conversation_id": cid_alpha}),
        ("both_empty", {"handoff_id": ""}),
    ):
        unresolved = json.loads(tools_praxis.praxis_claim_handoff(**kwargs))
        assert unresolved["ok"] is False and unresolved["status"] == "WORKSPACE_UNRESOLVED", label
        assert not alpha_scratch_md.exists(), label
        cur_unres = handoff_queue.get_handoff_ticket(env["bg_dir"], hid)
        assert cur_unres is not None and cur_unres["status"] == "STAGED", label

    con = sqlite3.connect(str(env["db_file"]))
    con.execute(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?)",
        (cid_alpha, "Alpha Core Main Session", "10000000-0000-4000-8000-000000000001", "IDLE", 10, "2026-11-28T12:00:00Z", f"file://{alpha_ws}"),
    )
    con.commit()
    con.close()

    for label, claim_kw in (
        ("main_workspace", {"workspace": str(alpha_ws)}),
        ("foreign_worktree", {"workspace": str(alpha_wt)}),
        ("sqlite_conv_id", {"conversation_id": cid_alpha}),
    ):
        res_direct = handoff_queue.claim_handoff_for_ide(env["bg_dir"], env["brain_dir"], handoff_id=hid, **claim_kw)
        assert res_direct["ok"] is False and res_direct["status"] == "WORKSPACE_MISMATCH", label
        res_tool = json.loads(tools_praxis.praxis_claim_handoff(handoff_id=hid, **claim_kw))
        assert res_tool["ok"] is False and res_tool["status"] == "WORKSPACE_MISMATCH", label
        cur = handoff_queue.get_handoff_ticket(env["bg_dir"], hid)
        assert cur is not None and cur["status"] == "STAGED", label

    # Omitted handoff_id="" must never claim a foreign staged ticket or write into cid_alpha scratch
    alpha_scratch_md = env["brain_dir"] / cid_alpha / "scratch" / "gemini_research_handoff.md"
    omit_conv = json.loads(tools_praxis.praxis_claim_handoff(handoff_id="", conversation_id=cid_alpha))
    assert omit_conv["ok"] is False and omit_conv["status"] in ("NONE_STAGED", "WORKSPACE_MISMATCH")
    assert not alpha_scratch_md.exists()
    cur_after_omit = handoff_queue.get_handoff_ticket(env["bg_dir"], hid)
    assert cur_after_omit is not None and cur_after_omit["status"] == "STAGED"

    omit_foreign_ws = json.loads(
        tools_praxis.praxis_claim_handoff(handoff_id="", workspace=str(env["cfg_repo"]), conversation_id=cid_alpha)
    )
    assert omit_foreign_ws["ok"] is False and omit_foreign_ws["status"] == "WORKSPACE_MISMATCH"
    assert not alpha_scratch_md.exists()
    cur_after_foreign = handoff_queue.get_handoff_ticket(env["bg_dir"], hid)
    assert cur_after_foreign is not None and cur_after_foreign["status"] == "STAGED"

    claimed = json.loads(tools_praxis.praxis_claim_handoff(handoff_id=hid, workspace=str(cfg_wt)))
    assert claimed["ok"] is True and claimed["status"] == "CLAIMED"
    after = handoff_queue.get_handoff_ticket(env["bg_dir"], hid)
    assert after is not None and after["status"] == "IN_WORK"


def test_fast_closeout_preservation_and_plan_visual_gate() -> None:
    """Verify release_closeout preserves auto->fast surgical path while explicit plan keeps Step 4 visual matrix."""
    closeout_body = "Closeout deadbolt passphrase security audit"
    mode_auto, coerced, _ = handoff_templates.resolve_execution_mode_with_reason(
        "auto", "release_closeout", closeout_body, False, False,
    )
    assert mode_auto == "fast" and coerced is False
    assert handoff_templates.is_surgical_fast_path("fast", "release_closeout", closeout_body) is True

    footer_plan = handoff_templates.build_execution_lifecycle_footer("plan", "feature_update", "Update web/v9/v9_app.js")
    assert "4. **Visual & Preview Gate**" in footer_plan
    assert "flash-auditor" in footer_plan
    assert "verify_visual_contract.py --matrix" in footer_plan

    mode_plan, coerced_plan, _ = handoff_templates.resolve_execution_mode_with_reason(
        "plan", "release_closeout", closeout_body, False, False,
    )
    assert mode_plan == "plan" and coerced_plan is False


def test_extract_markdown_heading_skips_generic_and_synthesizes_prose() -> None:
    """Verify generic template headings are skipped and prose-only docs synthesize a <=72-char title."""
    md_with_real = (
        "# User Goal & Why\n"
        "## 1. User Goal & Why\n"
        "## 2. Common Terms\n"
        "## What the User Sees, Taps & Expects\n"
        "## Selective Praxis Relay Bridge\n"
        "Body details here.\n"
    )
    assert target_resolver.extract_markdown_heading(md_with_real) == "Selective Praxis Relay Bridge"

    md_generic_only = (
        "<!-- metadata comment -->\n"
        "# User Goal & Why\n"
        "## 1. User Goal & Why\n"
        "## 2. Common Terms\n"
        "## What the User Sees, Taps & Expects\n"
        "```python\n# ignored heading inside fence\n```\n"
        "Ensure **worktree claims** reject cross-repo tickets cleanly without mutating staged state or breaking existing sessions. Second sentence ignored.\n"
    )
    synth = target_resolver.extract_markdown_heading(md_generic_only)
    assert synth
    assert len(synth) <= 72
    assert "User Goal" not in synth and "Second sentence" not in synth
    assert synth.startswith("Ensure worktree claims reject")


def test_demo_gemini_card_and_showcase_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify build_demo_relay_snapshot includes a clean @gemini upward card and showcase --check passes with 0 leaks."""
    fake_home = tmp_path / "dev"
    (fake_home / ".gemini" / "antigravity").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    snap = relay_schema.build_demo_relay_snapshot(agy_nexus.__version__)
    assert snap["counts"]["gemini_count"] >= 1
    gem_msgs = [m for m in snap["messages"] if m.get("scope") == "gemini" and m.get("is_gemini_request") is True]
    assert len(gem_msgs) >= 1 and "gemini" in gem_msgs[0]["target_project_ids"]

    monkeypatch.setattr(sys, "argv", ["build_github_showcase.py", "--check"])
    assert build_github_showcase.main() == 0


def test_dotted_worktree_projects_hub_resolution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify dotted/long worktree my-org.github.io resolves to synthetic hub project across inbox, read, and mark."""
    env = _setup_isolated_env(tmp_path, monkeypatch)
    hub_pid = "10000000-0000-4000-8000-000000000007"
    assert SYNTHETIC_PROJECTS[hub_pid]["slug"] == "my-org.github.io"
    hub_wt = _make_worktree(tmp_path, "my-org.github.io", "feat-1")

    posted = relay_store.post_relay_message(
        caller_project="alpha-core", to="@my-org.github.io", kind="HANDOFF", area="hub-cards",
        summary="Publish updated showcase bundle cards", affects=["html"],
        what_and_why="Hub worktree must resolve to synthetic Eta Hub identity.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_100.0,
    )
    assert posted["ok"] is True
    rly_id = posted["message"]["id"]

    inbox = json.loads(tools_praxis.praxis_handoff_inbox(workspace=str(hub_wt)))
    assert inbox["ok"] is True
    assert [h["id"] for h in inbox["pending_directed_relays"]] == [rly_id]

    read_res = json.loads(tools_praxis.praxis_read_relay(ids=rly_id, workspace=str(hub_wt)))
    assert read_res["ok"] is True and len(read_res["messages"]) == 1
    assert read_res["messages"][0]["receipts"][hub_pid]["status"] == "read"

    mark_res = json.loads(tools_praxis.praxis_mark_relay(ids=rly_id, status="accepted", workspace=str(hub_wt)))
    assert mark_res["ok"] is True and mark_res["receipt_status"] == "accepted" and rly_id in mark_res["updated_ids"]
    inbox_after = json.loads(tools_praxis.praxis_handoff_inbox(workspace=str(hub_wt)))
    assert inbox_after["ok"] is True and inbox_after["pending_directed_relays"] == []


def test_cross_lane_gemini_checkin_and_mixed_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify scope='@gemini' cross-lane check-in, non-sender/gemini acks, and mixed @gemini,@zeta-learn isolation."""
    env = _setup_isolated_env(tmp_path, monkeypatch)
    learn_pid = "10000000-0000-4000-8000-000000000006"

    pure1 = relay_store.post_relay_message(
        caller_project="alpha-core", to="@gemini", kind="QUESTION", area="cross-lane",
        summary="Confirm cross-lane check-in visibility", affects=["mcp"],
        what_and_why="Non-sender gamma-ui should surface and ack pure @gemini requests.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_200.0,
    )
    pure2 = relay_store.post_relay_message(
        caller_project="alpha-core", to="@gemini", kind="QUESTION", area="direct-gemini",
        summary="Confirm gemini caller read and reply flow", affects=["mcp"],
        what_and_why="Direct caller_project='gemini' must update gemini receipt cleanly.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_201.0,
    )
    mixed = relay_store.post_relay_message(
        caller_project="alpha-core", to="@gemini, @zeta-learn", kind="HANDOFF", area="mixed-target",
        summary="Review shared learn and gemini handoff", affects=["html"],
        what_and_why="Reading as zeta-learn must not touch gemini receipt on mixed targets.",
        config_dir=env["cfg_dir"], now_ts=1_800_000_202.0,
    )
    assert pure1["ok"] is True and pure2["ok"] is True and mixed["ok"] is True
    pure1_id, pure2_id, mixed_id = pure1["message"]["id"], pure2["message"]["id"], mixed["message"]["id"]

    gamma_tok = _mint_lease(env, "gamma-ui", scope="read_write")
    gem_tok = _mint_lease(env, "gemini", scope="read_write")
    learn_tok = _mint_lease(env, "zeta-learn")

    hdrs = json.loads(tools_relay.list_relay_headers(
        caller_project="gamma-ui", scope="@gemini", unread_only=True, lease_token=gamma_tok,
    ))
    assert hdrs["ok"] is True
    assert {pure1_id, pure2_id, mixed_id}.issubset({h["id"] for h in hdrs["headers"]})

    mismatch = json.loads(tools_relay.list_relay_headers(
        caller_project="zeta-learn", scope="@gemini", unread_only=True, lease_token=gamma_tok,
    ))
    assert mismatch["ok"] is False and mismatch["status"] == "LEASE_SCOPE_MISMATCH"

    non_sender_read = json.loads(tools_relay.read_relay_messages(
        caller_project="gamma-ui", ids=pure1_id, lease_token=gamma_tok,
    ))
    assert non_sender_read["ok"] is True
    assert non_sender_read["messages"][0]["receipts"]["gemini"]["status"] == "read"
    non_sender_ack = json.loads(tools_relay.mark_relay_status(
        caller_project="gamma-ui", ids=pure1_id, status="accepted", lease_token=gamma_tok,
    ))
    assert non_sender_ack["ok"] is True and non_sender_ack["receipt_status"] == "accepted" and pure1_id in non_sender_ack["updated_ids"]

    gem_read = json.loads(tools_relay.read_relay_messages(
        caller_project="gemini", ids=pure2_id, lease_token=gem_tok,
    ))
    assert gem_read["ok"] is True and gem_read["messages"][0]["receipts"]["gemini"]["status"] == "read"
    gem_ack = json.loads(tools_relay.mark_relay_status(
        caller_project="gemini", ids=pure2_id, status="replied", lease_token=gem_tok,
    ))
    assert gem_ack["ok"] is True and gem_ack["receipt_status"] == "replied" and pure2_id in gem_ack["updated_ids"]

    learn_read = json.loads(tools_relay.read_relay_messages(
        caller_project="zeta-learn", ids=mixed_id, lease_token=learn_tok,
    ))
    assert learn_read["ok"] is True
    assert learn_read["messages"][0]["receipts"][learn_pid]["status"] == "read"
    assert learn_read["messages"][0]["receipts"]["gemini"]["status"] == "unseen"

