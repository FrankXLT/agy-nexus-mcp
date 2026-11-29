"""tests/test_v440_run_advisor.py — Stage 2B Run Advisor, 4-line Launch Card & Common-Term Chip Rules."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sqlite3
import sys
import xml.etree.ElementTree as ET

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, handoff as handoff_mod, routing as routing_mod
from agy_nexus.retirement import build_suggested_actions
from agy_nexus.run_advisor import (
    COMMON_TERMS,
    attach_recommended_setup,
    build_handoff_launch_advice,
    build_recommended_setup,
    format_launch_advice_for_ticket,
)


def _q(google_wk: float | None, partner_wk: float | None, *, key: str = "claude") -> dict:
    pools: dict = {}
    if google_wk is not None:
        pools["google"] = {"bucket_weekly": {"remaining_pct": google_wk}}
    if partner_wk is not None:
        pools[key] = {"bucket_weekly": {"remaining_pct": partner_wk}}
    return {"pools": pools}


def test_recommended_setup_4_line_card_and_pool_routing() -> None:
    # Missing/corrupt quota data -> defaults to Gemini IDE Pool + Gemini 4 Carbon
    for bad_q in (None, {}, {"pools": None}, {"pools": {"google": {"bucket_weekly": {"remaining_pct": True}}}}, {"pools": {"google": {"bucket_weekly": {"remaining_pct": math.nan}}}}):
        res = build_recommended_setup("big_build", "agy-nexus-mcp-12", quota_info=bad_q)
        lines = res["launch_card"].splitlines()
        assert len(lines) == 4
        assert lines[0] == "Task Size & Path: Big Build — Staged IDE Build"
        assert lines[1].startswith("Recommended Pool & Why: Gemini IDE Pool")
        assert lines[2] == "IDE Setup: Model Gemini 4 Carbon · Mode Plan"
        assert lines[3] == "Prompt to Paste in IDE: Run handoff agy-nexus-mcp-12"
        assert res["recommended_setup"]["pool"] == "Gemini IDE Pool"
        assert res["recommended_setup"]["model"] == "Gemini 4 Carbon"

    # Healthy Gemini pool: Big Build -> Gemini 4 Carbon (Plan); Compact -> Gemini 4 Hydrogen (Fast)
    big = build_recommended_setup(execution_mode="plan", handoff_id="proj-01", quota_info=_q(68.0, 90.0))
    assert big["launch_card"].splitlines()[0] == "Task Size & Path: Big Build — Staged IDE Build"
    assert big["launch_card"].splitlines()[2] == "IDE Setup: Model Gemini 4 Carbon · Mode Plan"

    small = build_recommended_setup(execution_mode="fast", handoff_id="proj-02", quota_info=_q(68.0, 90.0))
    assert small["launch_card"].splitlines()[0] == "Task Size & Path: Small Fix or Closeout — Staged Locally"
    assert small["launch_card"].splitlines()[2] == "IDE Setup: Model Gemini 4 Hydrogen · Mode Fast"
    assert small["recommended_setup"]["background_api_run_eligible"] is False

    # Gemini weekly <30% AND Partner has higher headroom -> Partner IDE Pool + Claude Sonnet 5.5
    partner = build_recommended_setup("plan", "proj-03", quota_info=_q(22.0, 74.0))
    p_lines = partner["launch_card"].splitlines()
    assert len(p_lines) == 4
    assert "Partner IDE Pool" in p_lines[1] and "Gemini IDE Pool" in p_lines[1] and "<30%" in p_lines[1]
    assert p_lines[2] == "IDE Setup: Model Claude Sonnet 5.5 · Mode Plan"
    assert partner["recommended_setup"]["pool"] == "Partner IDE Pool"
    assert partner["recommended_setup"]["model"] == "Claude Sonnet 5.5"

    # Gemini weekly <30% BUT Partner does NOT have higher headroom -> stay on Gemini IDE Pool
    low_both = build_recommended_setup("plan", "proj-04", quota_info=_q(20.0, 15.0))
    assert low_both["recommended_setup"]["pool"] == "Gemini IDE Pool"
    assert low_both["recommended_setup"]["model"] == "Gemini 4 Carbon"

    # Raw live_quota_snapshot shapes (live_quota.pools, used_pct, remaining_fraction, partner alias)
    snap_shape = {
        "live_quota": {
            "pools": {
                "google": {"bucket_weekly": {"used_pct": 80.0}},
                "partner": {"bucket_7d": {"remaining_fraction": 0.65}},
            }
        }
    }
    snap_res = build_recommended_setup("fast", "proj-05", quota_info=snap_shape, api_budget_ok=True, launcher_api_capable=True)
    assert snap_res["recommended_setup"]["pool"] == "Partner IDE Pool"
    assert snap_res["recommended_setup"]["model"] == "Claude Sonnet 5.5"
    assert snap_res["launch_card"].splitlines()[2] == "IDE Setup: Model Claude Sonnet 5.5 · Mode Fast"
    assert snap_res["recommended_setup"]["background_api_run_eligible"] is True
    assert "Background API Run" in snap_res["recommended_setup"]["alternative_path"]


def test_suggested_actions_chip_budgets_and_background_api_gating() -> None:
    long_tgt = "extremely-long-repository-name-exceeding-limit"
    for phase in ("retired", "in_flight", "ready_to_ship", "ready_to_run"):
        act = build_suggested_actions(phase, target=long_tgt, conv_id="cid-1234", handoff_id="hid-99")
        root = ET.fromstring(act["followup_xml"])
        elems = [root] if root.tag == "FollowUp" else root.findall("Elicitation")
        for el in elems:
            assert len(el.attrib["label"]) <= 36, f"{phase} label >36: {el.attrib['label']!r}"
            qry = el.attrib["query"]
            assert qry.startswith("@Agy Nexus Mcp ")
            assert "get_session_tree(" not in qry
            assert "allow_chained_publish=" not in qry
            assert "headlessly" not in qry.lower()
        assert all(len(o["label"]) <= 36 for o in act["options"])

    # Start Background API Run requires compact + api_budget_ok + launcher_api_capable
    cases = [
        ("plan", True, True, False),
        ("fast", False, True, False),
        ("fast", True, False, False),
        ("fast", True, True, True),
    ]
    for mode, budget_ok, launcher_ok, expected in cases:
        res = build_suggested_actions(
            "ready_to_run", target="repo", conv_id="c1", handoff_id="repo-01",
            execution_mode=mode, api_budget_ok=budget_ok, launcher_api_capable=launcher_ok,
        )
        has_bg = "Start Background API Run" in res["followup_xml"]
        assert has_bg is expected


def test_handoff_attaches_advisor_and_ticket_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws_dir = tmp_path / "ws"
    repo_dir = ws_dir / "projects" / "advisor-repo"
    cfg_dir = tmp_path / "cfg"
    bg_dir = tmp_path / "bg"
    brain_dir = tmp_path / "brain"
    db_file = tmp_path / "state.vscdb"
    for d in (repo_dir, cfg_dir / "projects", bg_dir, brain_dir):
        d.mkdir(parents=True)
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, preview TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT)")
    con.commit()
    con.close()

    for attr, val in (
        ("AGY_BRAIN_DIR", brain_dir), ("AGY_BG_DIR", bg_dir), ("AGY_DB_FILE", db_file),
        ("AGY_CONFIG_DIR", cfg_dir), ("AGY_DATA_DIR", tmp_path),
        ("AGY_WORKSPACE_DIR", ws_dir), ("AGY_PROJECTS_DIR", ws_dir / "projects"),
        ("AGY_GITLAB_DIR", ws_dir / "projects"),
    ):
        for mod in (cfg, handoff_mod, routing_mod):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)

    phrase = "advisor canary unlock"
    monkeypatch.setattr(cfg, "PASS_HASH", cfg.normalize_phrase(phrase))
    # Write a fresh live_quota_snapshot triggering Partner IDE Pool
    (bg_dir / "live_quota_snapshot.json").write_text(
        json.dumps({
            "schema_version": 1, "ls_alive": True, "captured_epoch": 9_999_999_999.0,
            "pools": {
                "google": {"bucket_weekly": {"remaining_pct": 19.0}},
                "claude": {"bucket_weekly": {"remaining_pct": 82.0}},
            },
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr("agy_nexus.ls_quota_probe.probe_local_language_server", lambda **_kw: None)

    resp = json.loads(handoff_mod.send_handoff_and_resume(
        research_markdown="# User Goal\nAdd run advisor.\n\n# Workflow & Why It Matters\nGuide IDE launch.",
        workspace_path=str(repo_dir),
        resume_headless=False,
        spoken_passphrase=phrase,
    ))
    assert resp["ok"] is True
    assert resp["recommended_setup"]["pool"] == "Partner IDE Pool"
    assert resp["recommended_setup"]["model"] == "Claude Sonnet 5.5"
    assert len(resp["launch_card"].splitlines()) == 4
    assert resp["handoff_id"] in resp["launch_card"]
    assert "Start Background API Run" not in resp["suggested_actions"]["followup_xml"]

    ticket_advice = format_launch_advice_for_ticket(
        {"handoff_id": "advisor-repo-09", "execution_mode": "fast", "handoff_mode": "release_closeout"},
        quota_info=_q(85.0, 90.0),
    )
    assert ticket_advice["recommended_setup"]["ide_mode"] == "Fast"
    assert ticket_advice["recommended_setup"]["model"] == "Gemini 4 Hydrogen"

    attached = attach_recommended_setup({}, handoff_id="advisor-repo-10", quota_info=_q(85.0, 90.0))
    assert "recommended_setup" in attached and "launch_card" in attached
    assert len(COMMON_TERMS) == 9
    assert isinstance(build_handoff_launch_advice("advisor-repo-11", quota_info=_q(85.0, 90.0)), dict)
