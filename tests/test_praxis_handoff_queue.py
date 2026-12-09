#!/usr/bin/env python3
"""Regression tests for agy-praxis-mcp doorway & repo-prefixed incremental handoff queue (v2.8.0)."""
from __future__ import annotations

from contextlib import contextmanager
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Iterator

PKG_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PKG_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import agy_nexus.config as cfg
import agy_nexus.handoff as handoff_mod
from agy_nexus.handoff import send_handoff_and_resume
from agy_nexus.routing import _resolve_session_identifier
import agy_nexus.session_leases as session_leases
from agy_nexus.session_tree import build_project_session_tree
from agy_nexus.stats_series import build_series_and_project_hierarchy
from agy_nexus.tools_praxis import (
    praxis_claim_handoff,
    praxis_handoff_inbox,
    praxis_mcp,
    praxis_update_handoff,
)
from agy_nexus.workspace import _resolve_and_read_files


@contextmanager
def _isolated_queue_env(tmp_root: Path) -> Iterator[Path]:
    """Snapshot and isolate all agy_nexus path globals, PASS_HASH, _post_bridge, and SESSION_STATE."""
    data_dir = tmp_root / "data"
    bg_dir = tmp_root / "bg"
    brain_dir = data_dir / "brain"
    presence_dir = data_dir / "presence"
    cfg_dir = tmp_root / "config"
    ws_dir = tmp_root / "ws"
    proj_dir = ws_dir / "projects"
    wb_dir = ws_dir / "workbooks"
    cfg_ws_dir = ws_dir / "configuration"
    for d in (bg_dir, brain_dir, presence_dir, cfg_dir / "projects", proj_dir, wb_dir, cfg_ws_dir):
        d.mkdir(parents=True, exist_ok=True)

    attrs: dict[str, Path] = {
        "AGY_DATA_DIR": data_dir,
        "AGY_BRAIN_DIR": brain_dir,
        "AGY_BG_DIR": bg_dir,
        "AGY_DB_FILE": data_dir / "conversation_summaries.db",
        "AGY_PRESENCE_DIR": presence_dir,
        "AGY_CONFIG_DIR": cfg_dir,
        "AGY_WORKSPACE_DIR": ws_dir,
        "AGY_PROJECTS_DIR": proj_dir,
        "AGY_WORKBOOKS_DIR": wb_dir,
        "AGY_CONFIGURATION_DIR": cfg_ws_dir,
        "AGY_GITLAB_DIR": proj_dir,
        "STATE_FILE": bg_dir / "session_state.json",
    }
    saved_mods: list[tuple[Any, str, Any]] = []
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("agy_nexus.") and mod is not None:
            for k, v in attrs.items():
                if hasattr(mod, k):
                    saved_mods.append((mod, k, getattr(mod, k)))
                    setattr(mod, k, v)

    orig_hash = cfg.PASS_HASH
    orig_post = handoff_mod._post_bridge
    orig_state = copy.deepcopy(cfg.SESSION_STATE)
    cfg.PASS_HASH = ""
    cfg.SESSION_STATE.clear()
    cfg.SESSION_STATE.update({
        "unlocked_at": 0.0,
        "selected_session": "",
        "selected_workspace": "",
        "selected_workspace_uris": [],
        "selected_project": "",
        "active_contexts": {},
        "pinned_calls": 0,
        "auto_resolved_calls": 0,
        "session_index_map": {},
        "session_workspace_map": {},
        "session_workspace_uris_map": {},
        "session_project_map": {},
        "session_title_map": {},
    })
    try:
        yield tmp_root
    finally:
        shutil.rmtree(brain_dir, ignore_errors=True)
        for mod, k, old_v in reversed(saved_mods):
            setattr(mod, k, old_v)
        handoff_mod._post_bridge = orig_post
        cfg.PASS_HASH = orig_hash
        cfg.SESSION_STATE.clear()
        cfg.SESSION_STATE.update(orig_state)


def test_repo_prefixed_incremental_queue_and_supersede() -> None:
    assert praxis_mcp.name == "agy-praxis-mcp"
    phrase = "Praxis Queue 2026!"

    with tempfile.TemporaryDirectory() as tmp_root_str:
        with _isolated_queue_env(Path(tmp_root_str)):
            cfg.PASS_HASH = hashlib.sha256(b"praxisqueue2026").hexdigest()
            # 0. Legacy passphrase without nxl_ lease_token must fail closed with LEASE_REQUIRED
            legacy_blk = json.loads(
                send_handoff_and_resume(
                    research_markdown="# 4-Surface Perceptual Heatmap\n\nLegacy passphrase rejected.",
                    repo_hint="quiet-ui-skills",
                    resume_headless=False,
                    spoken_passphrase=phrase,
                )
            )
            assert legacy_blk["ok"] is False and legacy_blk["status"] == "LEASE_REQUIRED"

            lease_quiet = session_leases.issue_session_lease(
                cfg.AGY_BG_DIR, project_id="quiet-ui-skills", project_name="quiet-ui-skills",
                session_id="quiet-seed-01", scope="read_handoff",
            )["token"]
            lease_oaw = session_leases.issue_session_lease(
                cfg.AGY_BG_DIR, project_id="oaw-core", project_name="oaw-core",
                session_id="oaw-seed-01", scope="read_handoff",
            )["token"]

            # 1. Stage two distinct topics for quiet-ui-skills (no session ID -> brand-new chats!)
            r1 = json.loads(
                send_handoff_and_resume(
                    research_markdown="# 4-Surface Perceptual Heatmap\n\nImplement OKLCH multi-hue sequential ramp.",
                    repo_hint="quiet-ui-skills",
                    resume_headless=False,
                    lease_token=lease_quiet,
                )
            )
            assert r1["ok"] is True
            assert r1["handoff_id"] == "quiet-ui-skills-01"
            assert r1["ticket_status"] == "STAGED"

            r2 = json.loads(
                send_handoff_and_resume(
                    research_markdown="# Hierarchical Tree Handoff Rows\n\nAdd staged/in-work rows under project cards.",
                    repo_hint="quiet-ui-skills",
                    resume_headless=False,
                    lease_token=lease_quiet,
                )
            )
            assert r2["ok"] is True
            assert r2["handoff_id"] == "quiet-ui-skills-02"
            assert r2["ticket_status"] == "STAGED"
            # Verify neither file clobbered the other on disk
            assert Path(r1["handoff_file"]).exists() and Path(r2["handoff_file"]).exists()
            assert Path(r1["handoff_file"]) != Path(r2["handoff_file"])
            assert "OKLCH multi-hue" in Path(r1["handoff_file"]).read_text(encoding="utf-8")
            assert "Hierarchical Tree" in Path(r2["handoff_file"]).read_text(encoding="utf-8")

            # 2. Independent counter per repo slug
            r_other = json.loads(
                send_handoff_and_resume(
                    research_markdown="# OAW Core State Machine\n\nRefactor worker queue.",
                    repo_hint="oaw-core",
                    resume_headless=False,
                    lease_token=lease_oaw,
                )
            )
            assert r_other["handoff_id"] == "oaw-core-01"

            # 3. Re-staging the SAME repo + topic while unclaimed auto-supersedes quiet-ui-skills-01!
            r3 = json.loads(
                send_handoff_and_resume(
                    research_markdown="# 4-Surface Perceptual Heatmap\n\nUpdated spec with Dark Paper gold peak.",
                    repo_hint="quiet-ui-skills",
                    resume_headless=False,
                    lease_token=lease_quiet,
                )
            )
            assert r3["handoff_id"] == "quiet-ui-skills-03"
            assert r3["superseded_ids"] == ["quiet-ui-skills-01"]

            inbox = json.loads(praxis_handoff_inbox(workspace="/home/dev/workspaces/quiet-ui-skills", include_superseded=True))
            by_id = {t["handoff_id"]: t for t in inbox["tickets"]}
            assert by_id["quiet-ui-skills-01"]["status"] == "SUPERSEDED"
            assert by_id["quiet-ui-skills-01"]["superseded_by"] == "quiet-ui-skills-03"
            assert by_id["quiet-ui-skills-02"]["status"] == "STAGED"
            assert by_id["quiet-ui-skills-03"]["status"] == "STAGED"
            assert "oaw-core-01" not in by_id

            # Claiming a SUPERSEDED ticket without force=True must fail cleanly
            sup_claim = json.loads(praxis_claim_handoff(handoff_id="quiet-ui-skills-01", workspace="/home/dev/workspaces/quiet-ui-skills"))
            assert sup_claim["ok"] is False and sup_claim["status"] == "SUPERSEDED"


def test_ide_disambiguation_claim_and_cross_repo_resume_isolation() -> None:
    with tempfile.TemporaryDirectory() as tmp_root_str:
        tmp_root = Path(tmp_root_str)
        with _isolated_queue_env(tmp_root):
            cfg.PASS_HASH = hashlib.sha256(b"praxisclaim2026").hexdigest()
            other_cid = "88888888-1111-2222-3333-444444444444"
            (cfg.AGY_BRAIN_DIR / other_cid).mkdir(parents=True, exist_ok=True)
            cfg.SESSION_STATE["session_workspace_map"][other_cid] = "/home/dev/workspaces/unrelated-service"
            cfg.SESSION_STATE["session_title_map"][other_cid] = "Unrelated Service Audit"

            lease_quiet = session_leases.issue_session_lease(
                cfg.AGY_BG_DIR, project_id="quiet-ui-skills", project_name="quiet-ui-skills",
                session_id="quiet-seed-01", scope="read_handoff",
            )["token"]
            lease_other = session_leases.issue_session_lease(
                cfg.AGY_BG_DIR, project_id="unrelated-service", project_name="unrelated-service",
                session_id=other_cid, scope="read_handoff",
            )["token"]

            s1 = json.loads(
                send_handoff_and_resume(
                    research_markdown="# Spec Alpha\n\nAlpha acceptance criteria.",
                    repo_hint="quiet-ui-skills",
                    resume_headless=False,
                    lease_token=lease_quiet,
                )
            )
            assert s1["ok"] is True
            s2 = json.loads(
                send_handoff_and_resume(
                    research_markdown="# Spec Beta\n\nBeta acceptance criteria.",
                    repo_hint="quiet-ui-skills",
                    resume_headless=False,
                    lease_token=lease_quiet,
                )
            )
            assert s2["ok"] is True

            # 1. Cross-repo RESUME_STAGED isolation (both implicit and explicit handoff_id)
            cross_res = json.loads(
                send_handoff_and_resume(
                    research_markdown="RESUME_STAGED",
                    session_identifier=other_cid,
                    resume_headless=False,
                    lease_token=lease_other,
                )
            )
            assert cross_res["ok"] is False and cross_res["status"] == "NO_STAGED_HANDOFF_FOR_REPO"

            cross_explicit = json.loads(
                send_handoff_and_resume(
                    research_markdown="RESUME_STAGED:quiet-ui-skills-01",
                    session_identifier=other_cid,
                    resume_headless=False,
                    lease_token=lease_other,
                )
            )
            assert cross_explicit["ok"] is False and cross_explicit["status"] == "LEASE_SCOPE_MISMATCH"

            # 2. Ambiguous claim when 2 unclaimed tickets exist for the same workspace and no handoff_id is given
            ambig = json.loads(praxis_claim_handoff(workspace="/home/dev/workspaces/quiet-ui-skills"))
            assert ambig["ok"] is False
            assert ambig["status"] == "AMBIGUOUS_MULTIPLE_STAGED"
            assert {c["handoff_id"] for c in ambig["candidates"]} == {"quiet-ui-skills-01", "quiet-ui-skills-02"}

            # 3. Explicit claim by handoff_id binds new IDE conversation_id and unwraps clean spec markdown
            new_ide_cid = "aaaa1111-2222-3333-4444-555555555555"
            (cfg.AGY_BRAIN_DIR / new_ide_cid).mkdir(parents=True, exist_ok=True)
            claimed_1 = json.loads(
                praxis_claim_handoff(
                    handoff_id="quiet-ui-skills-01",
                    workspace="/home/dev/workspaces/quiet-ui-skills",
                    conversation_id=new_ide_cid,
                )
            )
            assert claimed_1["ok"] is True
            assert claimed_1["status"] == "CLAIMED"
            assert claimed_1["ticket"]["status"] == "IN_WORK"
            assert claimed_1["ticket"]["claimed_by_conversation_id"] == new_ide_cid
            assert claimed_1["specification_markdown"].startswith("# Spec Alpha")
            assert "Mandatory 4-Step" not in claimed_1["specification_markdown"]

            # IN_WORK tickets cannot be superseded via praxis_update_handoff
            bad_sup = json.loads(praxis_update_handoff("quiet-ui-skills-01", status="SUPERSEDED"))
            assert bad_sup["ok"] is False

            # 4. _resolve_session_identifier resolves 'quiet-ui-skills-01' directly to new_ide_cid!
            resolved_cid = _resolve_session_identifier("quiet-ui-skills-01")
            assert resolved_cid == new_ide_cid

            # 5. Now only 1 unclaimed STAGED ticket remains for quiet-ui-skills -> auto-claim succeeds!
            second_ide_cid = "bbbb1111-2222-3333-4444-555555555555"
            claimed_2 = json.loads(
                praxis_claim_handoff(
                    workspace="/home/dev/workspaces/quiet-ui-skills",
                    conversation_id=second_ide_cid,
                )
            )
            assert claimed_2["ok"] is True
            assert claimed_2["handoff_id"] == "quiet-ui-skills-02"
            assert claimed_2["specification_markdown"].startswith("# Spec Beta")

            # 6. Mark quiet-ui-skills-01 COMPLETED via praxis_update_handoff, and verify re-claim without force=True is blocked
            upd = json.loads(praxis_update_handoff("quiet-ui-skills-01", status="COMPLETED", notes="Shipped in PR #42"))
            assert upd["ok"] is True
            assert upd["ticket"]["status"] == "COMPLETED"
            reclaim_done = json.loads(praxis_claim_handoff(handoff_id="quiet-ui-skills-01", conversation_id=second_ide_cid))
            assert reclaim_done["ok"] is False and reclaim_done["status"] == "ALREADY_COMPLETED"

            # 7. Virtual URI praxis:handoffs works via workspace resolver
            quiet_ws_dir = tmp_root / "quiet-ui-skills"
            quiet_ws_dir.mkdir(parents=True, exist_ok=True)
            v_res = _resolve_and_read_files("praxis:handoffs", ws=quiet_ws_dir, session_dir=None)
            assert "error" not in v_res and "quiet-ui-skills-02" in v_res.get("content", "")


def test_dashboard_hierarchy_tree_includes_zero_session_staged_handoffs() -> None:
    with tempfile.TemporaryDirectory() as tmp_root_str:
        with _isolated_queue_env(Path(tmp_root_str)):
            cfg.PASS_HASH = hashlib.sha256(b"hierarchytree2026").hexdigest()
            lease_widget = session_leases.issue_session_lease(
                cfg.AGY_BG_DIR, project_id="brand-new-widget-repo", project_name="brand-new-widget-repo",
                session_id="widget-seed-01", scope="read_handoff",
            )["token"]
            staged = json.loads(
                send_handoff_and_resume(
                    research_markdown="# Brand New Repo Spec\n\nZero prior IDE sessions exist yet.",
                    repo_hint="brand-new-widget-repo",
                    resume_headless=False,
                    lease_token=lease_widget,
                )
            )
            assert staged["ok"] is True
            tree = build_project_session_tree(limit=20)
            proj_names = {p["project_name"]: p for p in tree["projects"]}
            assert "Brand New Widget Repo" in proj_names
            new_proj = proj_names["Brand New Widget Repo"]
            assert new_proj["project_id"] == "ws:brand-new-widget-repo"
            assert new_proj["staged_count"] == 1
            assert new_proj["staged_handoffs"][0]["handoff_id"] == "brand-new-widget-repo-01"
            assert "[HANDOFF brand-new-widget-repo-01]" in tree["ascii_tree"]

            series_bundle = build_series_and_project_hierarchy(
                period_key="today",
                trimmed_days=["2026-11-13"],
                today_iso="2026-11-13",
                now_hour=17,
                s1_tot_steps={},
                s1_tot_toks={},
                s1_mod_steps={},
                s1_mod_toks={},
                s1_sub_steps={},
                s1_sub_toks={},
                s1_ws_steps={},
                all_ws_list=[],
                subagent_list=[],
                root_sess_stats={},
                db_convs={},
                projects_map={},
                tree_bundle=tree,
            )
            ph = series_bundle["project_hierarchy"]
            all_h_projs = list(ph["top_projects"]) + list(ph["idle_projects"])
            by_name = {p["project_name"]: p for p in all_h_projs}
            assert "Brand New Widget Repo" in by_name
            assert by_name["Brand New Widget Repo"]["staged_count"] == 1


if __name__ == "__main__":
    test_repo_prefixed_incremental_queue_and_supersede()
    test_ide_disambiguation_claim_and_cross_repo_resume_isolation()
    test_dashboard_hierarchy_tree_includes_zero_session_staged_handoffs()
    print("[✓] All agy-praxis-mcp & repo-prefixed handoff queue tests PASSED!")
