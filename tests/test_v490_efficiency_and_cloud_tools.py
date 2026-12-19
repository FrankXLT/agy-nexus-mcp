"""tests/test_v490_efficiency_and_cloud_tools.py — AGY-Nexus v4.9.0 Efficiency, Survival, Visual Audit & Cloud Plan."""
from __future__ import annotations

from datetime import datetime, timedelta
import json, re, socket, sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    cloud_http, cloud_plan, cloud_visual_audit, config as cfg, error_telemetry,
    gemini_budget, handoff_templates, polyglot_index, stats, stats_aggregator,
    stats_budget_views, telemetry_scanner, wire_schemas,
)
from agy_nexus.telemetry_scanner import DISPLAY_TZ

_PNG_HDR = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 32
_WEBP_HDR = b"RIFF\x24\x00\x00\x00WEBP" + b"VP8 " + b"\x00" * 24
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _setup_hermetic_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Isolate all AGY paths, budget ledger, and workspace roots inside tmp_path."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_root, workbooks_root, cfg_ws_root = data_dir / "brain", ws_dir / "projects", ws_dir / "workbooks", ws_dir / "configuration"
    repo_ws, db_file = proj_root / "demo-repo", data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, repo_ws, workbooks_root, cfg_ws_root, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    (repo_ws / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_root, "AGY_WORKBOOKS_DIR": workbooks_root,
        "AGY_CONFIGURATION_DIR": cfg_ws_root, "AGY_GITLAB_DIR": proj_root, "AGY_CONFIG_DIR": cfg_dir,
    }
    for mod in (cfg, polyglot_index, cloud_visual_audit, error_telemetry, gemini_budget, stats, telemetry_scanner):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    fake_home = tmp_path / "home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(tmp_path / "missing_secrets.env"))
    monkeypatch.setenv("AGY_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGY_BRAIN_DIR", str(brain_dir))
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return {"data": data_dir, "brain": brain_dir, "bg": bg_dir, "ws_dir": ws_dir, "repo": repo_ws, "cfg": cfg_dir, "db": db_file}


def _write_transcript(brain_dir: Path, cid: str, rows: list[dict[str, Any]]) -> Path:
    log_dir = brain_dir / cid / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    t_path = log_dir / "transcript.jsonl"
    t_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return t_path


# --- 1. Efficiency & Survival Telemetry ---


def test_v490_surviving_lines_overwrites_deletions_window_and_v11_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify surviving net lines, replace deletions floored at 0, day_rework MTD vs prior-month, and v11 refresh."""
    env = _setup_hermetic_env(tmp_path, monkeypatch)
    now_loc = datetime.now(DISPLAY_TZ).replace(hour=12, minute=0, second=0, microsecond=0)
    mtd_day = now_loc.date().isoformat()
    mtd_iso = now_loc.isoformat()
    prev_last = now_loc.replace(day=1) - timedelta(days=2)
    prev_day = prev_last.date().isoformat()
    prev_iso = prev_last.isoformat()

    cid = "cid-surv-01"
    rows = [
        {"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "MODEL_PLACEHOLDER_M427", "created_at": prev_iso,
         "tool_calls": [
             {"name": "view_file", "arguments": {"AbsolutePath": "/repo/a.py"}, "bytes": 2048},
             {"name": "write_to_file", "arguments": {"TargetFile": "/repo/a.py", "CodeContent": "a1\na2\na3\na4"}},
         ]},
        {"step_index": 2, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "MODEL_PLACEHOLDER_M427", "created_at": mtd_iso,
         "tool_calls": [
             {"name": "write_to_file", "arguments": {"TargetFile": "/repo/b.py", "CodeContent": "b1\nb2\nb3\nb4\nb5"}},
             {"name": "write_to_file", "arguments": {"TargetFile": "/repo/b.py", "CodeContent": "b1\nb2\nb3"}},
             {"name": "replace_file_content", "arguments": {"TargetFile": "/repo/b.py", "TargetContent": "b1\nb2", "ReplacementContent": "b1\nb2\nb6\nb7"}},
             {"name": "replace_file_content", "arguments": {"TargetFile": "/repo/b.py", "TargetContent": "b1\nb2\nb3\nb6\nb7\nextra1\nextra2", "ReplacementContent": ""}},
             {"name": "replace_file_content", "arguments": {"TargetFile": "/repo/c.py", "TargetContent": "missing1\nmissing2", "ReplacementContent": ""}},
         ]},
    ]
    _write_transcript(env["brain"], cid, rows)

    cache = telemetry_scanner.scan_transcript_stats(env["brain"], bg_dir=env["bg"])
    entry = cache[cid]
    # a.py=4 + b.py=(5 -> overwrite 3 -> +2=5 -> delete all=0) + c.py=0 => surviving_edited_lines == 4
    assert entry["rework_counters"]["gross_edited_lines"] == 16
    assert entry["surviving_edited_lines"] == 4
    assert entry["day_rework"][prev_day]["surviving_edited_lines"] == 4
    assert entry["day_rework"][mtd_day]["surviving_edited_lines"] == 0
    assert entry["day_rework"][mtd_day]["gross_edited_lines"] == 12
    assert entry["day_rework"][mtd_day]["edit_ops"] == 5

    # Window filtering: MTD excludes prior-month read_bytes & edits; prior month isolates a.py
    db_convs = {cid: {"workspace": "/repo", "is_subagent": False, "agent_name": "main"}}
    mtd_agg = stats_aggregator.init_agg_state()
    stats_aggregator.fold_live_conversations(
        mtd_agg, cache, db_convs, s_iso=f"{mtd_day[:8]}01", e_iso=mtd_day,
        parent_model_map={}, main_mk="carbon", main_switch_date="", agent_target_map={}, bg_dir=env["bg"],
    )
    mtd_sum = stats_budget_views.build_rework_summary(mtd_agg)
    assert mtd_sum["edit_ops"] == 5 and mtd_sum["read_bytes"] == 0 and mtd_sum["surviving_edited_lines"] == 0

    prev_agg = stats_aggregator.init_agg_state()
    stats_aggregator.fold_live_conversations(
        prev_agg, cache, db_convs, s_iso=f"{prev_day[:8]}01", e_iso=prev_day,
        parent_model_map={}, main_mk="carbon", main_switch_date="", agent_target_map={}, bg_dir=env["bg"],
    )
    prev_sum = stats_budget_views.build_rework_summary(prev_agg)
    assert prev_sum["edit_ops"] == 1 and prev_sum["read_bytes"] == 2048
    assert prev_sum["surviving_edited_lines"] == 4 and "code_survival_pct" not in prev_sum

    # Legacy v11 cache dict missing day_rework triggers automatic re-scan without mtime/size change
    cache_file = env["bg"] / "nexus_stats_cache.json"
    legacy_doc = json.loads(cache_file.read_text(encoding="utf-8"))
    legacy_doc["conversations"][cid].pop("day_rework", None)
    legacy_doc["conversations"][cid]["surviving_edited_lines"] = 0
    cache_file.write_text(json.dumps(legacy_doc), encoding="utf-8")

    refreshed = telemetry_scanner.scan_transcript_stats(env["brain"], bg_dir=env["bg"])
    assert "day_rework" in refreshed[cid] and refreshed[cid]["surviving_edited_lines"] == 4


def test_v490_build_rework_summary_empty_and_populated() -> None:
    """Verify zero-edit None fields (no ZeroDivisionError), populated metrics, per-session EPF, and exact tool_success_pct."""
    zero_agg = {
        "rework_counters": {"edit_ops": 0, "unique_files_edited": 0, "rework_loops": 0, "read_bytes": 2048, "failed_tool_steps": 0, "gross_edited_lines": 0},
        "surviving_edited_lines": 0, "has_survival_data": True,
        "window_steps": 10, "window_tools": 4, "root_sess_stats": {},
    }
    z = stats_budget_views.build_rework_summary(zero_agg)
    assert z["first_pass_clean_pct"] is None and z["edits_per_file"] is None and z["edits_per_file_per_session"] is None
    assert z["read_kb_per_edit"] is None and "code_survival_pct" not in z
    assert z["read_kb_per_step"] == 0.2 and z["tool_success_pct"] == 100.0

    completely_empty = stats_budget_views.build_rework_summary({"rework_counters": {}})
    assert completely_empty["tool_success_pct"] is None and completely_empty["read_kb_per_step"] is None

    pop_agg = {
        "rework_counters": {"edit_ops": 4, "unique_files_edited": 2, "rework_loops": 1, "read_bytes": 4096, "failed_tool_steps": 1, "gross_edited_lines": 10},
        "surviving_edited_lines": 8, "has_survival_data": True, "window_steps": 20, "window_tools": 10,
        "root_sess_stats": {"r1": {"win_steps": 20, "rework_counters": {"edit_ops": 4}}},
    }
    p = stats_budget_views.build_rework_summary(pop_agg)
    assert p["first_pass_clean_pct"] == 75.0 and p["edits_per_file"] == 2.0 and p["edits_per_file_per_session"] == 2.0 and p["read_kb_per_edit"] == 1.0
    assert "code_survival_pct" not in p and p["tool_success_pct"] == 90.0 and p["sessions_with_edits"] == 1

    over_surv = stats_budget_views.compute_efficiency_metrics({"edit_ops": 2, "unique_files_edited": 1, "gross_edited_lines": 10}, steps=5, tools=2, surviving_lines=25, has_survival_data=True)
    under_surv = stats_budget_views.compute_efficiency_metrics({"edit_ops": 2, "unique_files_edited": 1, "gross_edited_lines": 10}, steps=5, tools=2, surviving_lines=-5, has_survival_data=True)
    assert over_surv["surviving_edited_lines"] == 10 and "code_survival_pct" not in over_surv
    assert under_surv["surviving_edited_lines"] == 0 and "code_survival_pct" not in under_surv


def test_v490_role_aware_subagent_list_and_top_projects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify RO vs RW role efficiency fields in subagent_list and project efficiency fields in top_projects."""
    env = _setup_hermetic_env(tmp_path, monkeypatch)
    now_loc = datetime.now(DISPLAY_TZ).replace(minute=5, second=0, microsecond=0)
    iso_t, root_cid = now_loc.isoformat(), "cid-root-01"
    _write_transcript(env["brain"], root_cid, [
        {"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "MODEL_PLACEHOLDER_M427", "created_at": iso_t,
         "tool_calls": [{"name": "write_to_file", "arguments": {"TargetFile": "/repo/main.py", "CodeContent": "x = 1\ny = 2"}}]},
    ])
    ro_roles = ("repo-scout", "test-auditor", "secondary-sentinel", "primary-sentinel", "partner-sentinel")
    rw_roles = ("gemini-surgeon", "gemini-specialist")
    db_convs: dict[str, dict[str, Any]] = {root_cid: {"project_id": "ws:demo-repo", "workspace": str(env["repo"]), "title": "Root", "step_count": 1, "is_subagent": False}}
    for idx, role in enumerate(ro_roles, 1):
        scid = f"cid-ro-{idx}"
        _write_transcript(env["brain"], scid, [{"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "gemini-4-hydrogen", "created_at": iso_t,
                                                "tool_calls": [{"name": "view_file", "arguments": {"AbsolutePath": str(env["repo"] / "README.md")}, "bytes": 2048}]}])
        db_convs[scid] = {"project_id": "ws:demo-repo", "workspace": str(env["repo"]), "title": role, "step_count": 1, "is_subagent": True, "parent_id": root_cid, "agent_name": role}
    for idx, role in enumerate(rw_roles, 1):
        scid = f"cid-rw-{idx}"
        _write_transcript(env["brain"], scid, [{"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "gemini-4-hydrogen", "created_at": iso_t,
                                                "tool_calls": [
                                                    {"name": "view_file", "arguments": {"AbsolutePath": str(env["repo"] / "README.md")}, "bytes": 1024},
                                                    {"name": "write_to_file", "arguments": {"TargetFile": f"/repo/rw_{idx}.py", "CodeContent": "l1\nl2\nl3"}},
                                                    {"name": "replace_file_content", "arguments": {"TargetFile": f"/repo/rw_{idx}.py", "TargetContent": "l1", "ReplacementContent": "l1\nl4"}},
                                                ]}])
        db_convs[scid] = {"project_id": "ws:demo-repo", "workspace": str(env["repo"]), "title": role, "step_count": 1, "is_subagent": True, "parent_id": root_cid, "agent_name": role}

    fake_tree = {
        "projects": [{"project_id": "ws:demo-repo", "project_name": "Demo Repo", "workspaces": [str(env["repo"])],
                      "sessions": [{"conversation_id": root_cid, "project_id": "ws:demo-repo", "project_name": "Demo Repo",
                                    "workspace_path": str(env["repo"]), "title": "Root", "step_count": 1, "status": "DONE", "last_updated_ts": now_loc.timestamp()}]}],
        "routing_telemetry": {}, "backup_321": {},
    }
    monkeypatch.setattr("agy_nexus.session_tree.build_project_session_tree", lambda **_: fake_tree)
    monkeypatch.setattr(stats, "load_db_conversations", lambda *_: db_convs)
    monkeypatch.setattr(stats, "get_live_quota_and_pool_status", lambda *a, **k: {
        "active_tier_profile": "ultra-20x", "active_mainchat_model": {"model_key": "carbon", "state_updated_date": now_loc.date().isoformat()},
        "pools": {}, "live_quota": {"ls_alive": False},
    })

    bundle = stats.build_nexus_stats_bundle(data_dir=env["data"], brain_dir=env["brain"], db_file=env["db"], config_dir=env["cfg"], bg_dir=env["bg"], period="current_month", include_ascii=False)
    by_role = {row["role"]: row for row in bundle["subagent_list"]}
    for role in ro_roles:
        r = by_role[role]
        assert r["is_read_only"] is True and r["role_mode"] == "RO" and r["read_kb_per_step"] is not None and r["read_kb_per_step"] > 0 and r["first_pass_clean_pct"] is None
    for role in rw_roles:
        r = by_role[role]
        assert r["is_read_only"] is False and r["role_mode"] == "RW" and r["first_pass_clean_pct"] is not None and r["edits_per_file"] is not None

    top = bundle["project_hierarchy"]["top_projects"][0]
    for k in ("edit_ops", "unique_files_edited", "rework_loops", "read_bytes", "gross_edited_lines",
              "surviving_edited_lines", "first_pass_clean_pct", "edits_per_file", "edits_per_file_per_session",
              "read_kb_per_edit", "tool_success_pct"):
        assert k in top and top[k] is not None
    assert "code_survival_pct" not in top


# --- 2. Stateless praxis_visual_audit & cloud_http ---


def test_v490_visual_audit_gates_and_api_error_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify UNCONFIGURED, BUDGET_LOW, and API_ERROR hold release for praxis_visual_audit."""
    env = _setup_hermetic_env(tmp_path, monkeypatch)
    shot = env["repo"] / "shot.png"
    shot.write_bytes(_PNG_HDR)

    unconf = json.loads(cloud_visual_audit.run_visual_audit([str(shot)], workspace=str(env["repo"])))
    assert unconf["ok"] is False and unconf["status"] == "UNCONFIGURED"

    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-key")
    gemini_budget.set_limits({"5h": 0.50})
    low = json.loads(cloud_visual_audit.run_visual_audit([str(shot)], workspace=str(env["repo"])))
    assert low["ok"] is False and low["status"] == "BUDGET_LOW"

    gemini_budget.set_limits({"5h": 10.0})
    monkeypatch.setattr(cloud_visual_audit, "_post_generate", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("upstream timeout")))
    err = json.loads(cloud_visual_audit.run_visual_audit([str(shot)], workspace=str(env["repo"])))
    assert err["ok"] is False and err["status"] == "API_ERROR"
    ledger = json.loads((env["bg"] / gemini_budget.LEDGER_NAME).read_text(encoding="utf-8"))
    assert ledger["holds"] == [] and ledger["entries"] == []


def test_v490_visual_audit_validation_and_ssrf_dns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify image count, traversal, root escape, symlink, magic bytes, 8MB cap, and DNS SSRF blocks."""
    env = _setup_hermetic_env(tmp_path, monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-key")

    shots = []
    for i in range(7):
        p = env["repo"] / f"s{i}.png"
        p.write_bytes(_PNG_HDR)
        shots.append(str(p))

    too_many = json.loads(cloud_visual_audit.run_visual_audit(shots, workspace=str(env["repo"])))
    assert too_many["status"] == "BAD_REQUEST"

    trav = json.loads(cloud_visual_audit.run_visual_audit(["../escape.png"], workspace=str(env["repo"])))
    assert trav["status"] == "SECURITY_VIOLATION"

    outside = tmp_path / "outside.png"
    outside.write_bytes(_PNG_HDR)
    out_res = json.loads(cloud_visual_audit.run_visual_audit([str(outside)], workspace=str(env["repo"])))
    assert out_res["status"] == "SECURITY_VIOLATION"

    link_p = env["repo"] / "link.png"
    link_p.symlink_to(outside)
    sym_res = json.loads(cloud_visual_audit.run_visual_audit([str(link_p)], workspace=str(env["repo"])))
    assert sym_res["status"] == "SECURITY_VIOLATION"

    bad_magic = env["repo"] / "fake.png"
    bad_magic.write_bytes(b"NOT_AN_IMAGE_PAYLOAD")
    magic_res = json.loads(cloud_visual_audit.run_visual_audit([str(bad_magic)], workspace=str(env["repo"])))
    assert magic_res["status"] == "BAD_REQUEST"

    big_a, big_b = env["repo"] / "big1.png", env["repo"] / "big2.png"
    big_a.write_bytes(_PNG_HDR + b"\x00" * (4_500_000))
    big_b.write_bytes(_PNG_HDR + b"\x00" * (4_500_000))
    cap_res = json.loads(cloud_visual_audit.run_visual_audit([str(big_a), str(big_b)], workspace=str(env["repo"])))
    assert cap_res["status"] == "BAD_REQUEST"

    for priv_ip in ("127.0.0.1", "10.0.0.1"):
        with pytest.raises(ValueError, match="non-public IP"):
            cloud_http.validate_public_dns_ips(
                "generativelanguage.googleapis.com", 443,
                resolve_dns=lambda h, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (priv_ip, port))],
            )
    pub = cloud_http.validate_public_dns_ips(
        "generativelanguage.googleapis.com", 443,
        resolve_dns=lambda h, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )
    assert pub == ["93.184.216.34"]


def test_v490_visual_audit_valid_png_webp_settles_under_4kb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify valid PNG + WebP under mocked Hydrogen _post_generate settles spend and stays < 4 KB."""
    env = _setup_hermetic_env(tmp_path, monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-key")

    png_p = env["repo"] / "desktop.png"
    webp_p = env["brain"] / "mobile.webp"
    png_p.write_bytes(_PNG_HDR)
    webp_p.write_bytes(_WEBP_HDR)

    seen: list[tuple[str, dict[str, Any]]] = []
    verdict_cycle = iter([
        {"verdict": "PASS", "summary": "Clean layout across viewports.", "issues": []},
        {"verdict": "WARN", "summary": "Minor padding tightness.", "issues": [{"image": "mobile.webp", "severity": "low", "region": "header", "summary": "Tight gap", "fix_hint": "Add 4px"}]},
        {"verdict": "FAIL", "summary": "Clipped label.", "issues": [{"image": "desktop.png", "severity": "high", "region": "card", "summary": "Text clipped", "fix_hint": "Wrap"}]},
    ])

    def _fake_post(model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        seen.append((model_id, payload))
        return {
            "candidates": [{"content": {"parts": [{"text": json.dumps(next(verdict_cycle))}]}}],
            "usageMetadata": {"promptTokenCount": 1200, "cachedContentTokenCount": 0, "candidatesTokenCount": 140, "thoughtsTokenCount": 60},
        }

    monkeypatch.setattr(cloud_visual_audit, "_post_generate", _fake_post)
    for expected in ("PASS", "WARN", "FAIL"):
        raw = cloud_visual_audit.run_visual_audit([str(png_p), str(webp_p)], workspace=str(env["repo"]), focus="card overflow")
        assert len(raw.encode("utf-8")) < 4096
        doc = json.loads(raw)
        assert doc["ok"] is True and doc["status"] == "AUDITED" and doc["model"] == "hydrogen"
        assert doc["verdict"] == expected and doc["images"] == ["desktop.png", "mobile.webp"]

    assert len(seen) == 3 and "hydrogen" in seen[0][0]
    ledger = json.loads((env["bg"] / gemini_budget.LEDGER_NAME).read_text(encoding="utf-8"))
    assert ledger["holds"] == [] and len(ledger["entries"]) == 3


# --- 3. Stateless praxis_cloud_plan, wire_schemas, handoff_templates & Static UI ---


def test_v490_cloud_plan_gates_security_filtering_and_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify praxis_cloud_plan gates, path/secret guards, binary/excluded skipping, <=120KB prompt, and <6KB waves."""
    env = _setup_hermetic_env(tmp_path, monkeypatch)
    mod_a = env["repo"] / "mod_a.py"
    mod_b = env["repo"] / "mod_b.py"
    mod_a.write_text("def alpha():\n    return 1\n" + ("# pad\n" * 11_500), encoding="utf-8")
    mod_b.write_text("def beta():\n    return 2\n" + ("# pad\n" * 11_500), encoding="utf-8")

    unconf = json.loads(cloud_plan.run_cloud_plan("Split module", workspace=str(env["repo"]), target_files=["mod_a.py"]))
    assert unconf["ok"] is False and unconf["status"] == "UNCONFIGURED"

    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-key")
    assert json.loads(cloud_plan.run_cloud_plan("   ", workspace=str(env["repo"]), target_files=["mod_a.py"]))["status"] == "BAD_REQUEST"
    assert json.loads(cloud_plan.run_cloud_plan("Goal", workspace=str(env["repo"]), target_files=[f"f{i}.py" for i in range(13)]))["status"] == "BAD_REQUEST"
    assert json.loads(cloud_plan.run_cloud_plan("Goal", workspace=str(env["repo"]), target_files=["../secret.py"]))["status"] == "PATH_OUTSIDE_ROOT"

    outside = tmp_path / "ext.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    assert json.loads(cloud_plan.run_cloud_plan("Goal", workspace=str(env["repo"]), target_files=[str(outside)]))["status"] == "PATH_OUTSIDE_ROOT"

    sym = env["repo"] / "sym.py"
    sym.symlink_to(outside)
    assert json.loads(cloud_plan.run_cloud_plan("Goal", workspace=str(env["repo"]), target_files=["sym.py"]))["status"] == "BAD_REQUEST"

    env_file = env["repo"] / ".env"
    env_file.write_text("SECRET=placeholder\n", encoding="utf-8")
    assert json.loads(cloud_plan.run_cloud_plan("Goal", workspace=str(env["repo"]), target_files=[".env"]))["status"] == "BAD_REQUEST"

    gemini_budget.set_limits({"5h": 0.50})
    assert json.loads(cloud_plan.run_cloud_plan("Goal", workspace=str(env["repo"]), target_files=["mod_a.py"]))["status"] == "BUDGET_LOW"

    gemini_budget.set_limits({"5h": 15.0})
    monkeypatch.setattr(cloud_plan, "_post_generate", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("api down")))
    err = json.loads(cloud_plan.run_cloud_plan("Goal", workspace=str(env["repo"]), target_files=["mod_a.py"]))
    assert err["status"] == "API_ERROR"
    assert json.loads((env["bg"] / gemini_budget.LEDGER_NAME).read_text(encoding="utf-8"))["holds"] == []

    # Prepare binary & excluded paths alongside mod_a + mod_b (>120 KB total text)
    (env["repo"] / "blob.bin").write_bytes(b"\x00\x01\x02\x03binary")
    (env["repo"] / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    dist_js = env["repo"] / "web" / "v9" / "dist" / "app.min.js"
    dist_js.parent.mkdir(parents=True, exist_ok=True)
    dist_js.write_text("console.log(1);", encoding="utf-8")

    captured: dict[str, Any] = {}

    def _fake_carbon(model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        captured["model_id"] = model_id
        captured["prompt"] = payload["contents"][0]["parts"][0]["text"]
        return {
            "candidates": [{"content": {"parts": [{"text": json.dumps({
                "summary": "Two-wave split.",
                "waves": [{"wave": 1, "surgeon_role": "hydrogen-surgeon", "owned_files": ["mod_a.py", "mod_b.py"], "target_symbols": ["alpha", "beta"], "invariants": ["<=500L"], "steps_est": 50}],
                "risks": ["Keep exports stable"],
                "workflow_impacts": ["None"],
            })}]}}],
            "usageMetadata": {"promptTokenCount": 4000, "cachedContentTokenCount": 0, "candidatesTokenCount": 220, "thoughtsTokenCount": 180},
        }

    monkeypatch.setattr(cloud_plan, "_post_generate", _fake_carbon)
    raw = cloud_plan.run_cloud_plan(
        "Plan cohesive split",
        workspace=str(env["repo"]),
        target_files=["mod_a.py", "mod_b.py", "blob.bin", "uv.lock", "web/v9/dist/app.min.js"],
    )
    assert len(raw.encode("utf-8")) < 6144
    assert len(captured["prompt"]) <= cloud_plan.MAX_PROMPT_CHARS
    doc = json.loads(raw)
    assert doc["ok"] is True and doc["status"] == "PLANNED" and doc["model"] == "carbon"
    assert doc["files_analyzed"] == 2 and doc["prompt_truncated"] is True
    assert set(doc["skipped_files"]) == {"blob.bin", "uv.lock", "web/v9/dist/app.min.js"}
    assert len(doc["waves"]) == 1 and doc["waves"][0]["surgeon_role"] == "hydrogen-surgeon"
    ledger = json.loads((env["bg"] / gemini_budget.LEDGER_NAME).read_text(encoding="utf-8"))
    assert ledger["holds"] == [] and len(ledger["entries"]) == 1 and ledger["entries"][0]["kind"] == "api_cloud_plan"


def test_v490_wire_schemas_handoff_templates_and_static_ui_hygiene() -> None:
    """Verify MCP schema budgets (Nexus 15, Praxis 13), lifecycle hints, and static /web/v9 UI hygiene."""
    budgets = wire_schemas.check_mcp_schema_token_budgets()
    assert budgets["ok"] is True
    assert budgets["servers"]["agy-nexus-mcp"]["tool_count"] == 15
    assert budgets["servers"]["agy-praxis-mcp"]["tool_count"] == 13

    footer = handoff_templates.build_execution_lifecycle_footer("plan", "execute", "Refactor 4 modules and UI")
    assert "praxis_cloud_plan" in footer and "praxis_visual_audit" in footer
    followup = handoff_templates.build_existing_session_lifecycle_text("plan", "execute", "Refactor 4 modules", "Report back.")
    assert "praxis_cloud_plan" in followup and "praxis_visual_audit" in followup

    eff_css = (V9_DIR / "v9_efficiency_card.css").read_text(encoding="utf-8")
    eff_js = (V9_DIR / "v9_efficiency_card.js").read_text(encoding="utf-8")
    index_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert "!important" not in eff_css
    assert not _EMOJI_RE.search(eff_css)
    assert not _EMOJI_RE.search(eff_js)
    assert 'id="v9TabBilling"' in index_html and ">Billing Metrics<" in index_html
    assert 'id="v9TabAnalytics"' in index_html and ">Analytics<" in index_html
    assert 'id="v9TabHandoffs"' in index_html and ">Handoffs<" in index_html
    assert 'id="v9TabRelays"' in index_html and ">Relays<" in index_html
    assert 'id="v9TabDocs"' in index_html and ">Docs &amp; Captures<" in index_html
    assert 'id="v9TabRelay"' not in index_html and 'id="v9TabWorkspace"' not in index_html
    assert 'id="v9EfficiencyCard"' in index_html


def test_v490_part_a_live_quota_and_ui_consistency(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify live quota persistence defaults, web_boot live probing, demoMode DEMO badge, and v4.9.0 UI layout."""
    import asyncio, subprocess
    from agy_nexus import ls_quota_probe, web_boot

    bg = tmp_path / "bg"
    bg.mkdir()
    now_iso, fut_iso = "2026-12-02T16:00:00Z", "2026-12-02T20:00:00Z"
    stale = {"schema_version": 1, "ls_alive": True, "captured_at": "2026-12-01T00:00:00Z", "captured_epoch": 1700000000, "pools": {"google": {"bucket_5h": {"remaining_pct": 62.0, "reset_time": fut_iso}, "bucket_weekly": {"remaining_pct": 62.0, "reset_time": fut_iso}}, "claude": {"bucket_5h": {"remaining_pct": 100.0}, "bucket_weekly": {"remaining_pct": 100.0}}}}
    (bg / "live_quota_snapshot.json").write_text(json.dumps(stale), encoding="utf-8")
    live = {"schema_version": 1, "ls_alive": True, "captured_at": now_iso, "last_live_at": now_iso, "captured_epoch": 1796227200, "last_live_epoch": 1796227200, "pools": {"google": {"bucket_5h": {"remaining_pct": 78.0, "reset_time": fut_iso}, "bucket_weekly": {"remaining_pct": 78.0, "reset_time": fut_iso}}, "claude": {"bucket_5h": {"remaining_pct": 100.0}, "bucket_weekly": {"remaining_pct": 100.0}}}}
    monkeypatch.setattr(ls_quota_probe, "probe_local_language_server", lambda **_kw: json.loads(json.dumps(live)))
    boot_doc = web_boot.build_boot_summary_payload(data_dir=tmp_path, bg_dir=bg)
    assert boot_doc["quota_summary"]["google_5h_rem"] == 78.0
    assert json.loads((bg / "live_quota_snapshot.json").read_text(encoding="utf-8"))["pools"]["google"]["bucket_5h"]["remaining_pct"] == 78.0

    sent: list[dict[str, Any]] = []
    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    (bg / "live_quota_snapshot.json").write_text(json.dumps(stale), encoding="utf-8")
    assert asyncio.run(web_boot.handle_quota_pacer_request([], bg, _send)) is True
    assert json.loads((bg / "live_quota_snapshot.json").read_text(encoding="utf-8"))["pools"]["google"]["bucket_5h"]["remaining_pct"] == 78.0
    (bg / "live_quota_snapshot.json").write_text(json.dumps(stale), encoding="utf-8")
    assert asyncio.run(web_boot.handle_quota_bins_request([], bg, _send)) is True
    assert json.loads((bg / "live_quota_snapshot.json").read_text(encoding="utf-8"))["pools"]["google"]["bucket_5h"]["remaining_pct"] == 78.0
    pacer_json, bins_json = json.loads(sent[1]["body"].decode("utf-8")), json.loads(sent[3]["body"].decode("utf-8"))
    assert pacer_json["ok"] is True and bins_json["ok"] is True
    (bg / "live_quota_snapshot.json").write_text(json.dumps(stale), encoding="utf-8")
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg)
    assert telemetry_scanner.get_live_quota_and_pool_status(tmp_path, bg_dir=bg)["live_quota"]["state"] == "LIVE"
    assert json.loads((bg / "live_quota_snapshot.json").read_text(encoding="utf-8"))["pools"]["google"]["bucket_5h"]["remaining_pct"] == 78.0

    html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert html == (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert '<symbol id="fa-lock"' in html and '<symbol id="fa-key"' in html
    assert 'id="v9LockBtn"' in html and 'href="#fa-lock"' in html.split('id="v9LockBtn"', 1)[1].split("</button>", 1)[0]
    assert "v9AboutDoneBtn" not in html and "v9AboutDoneBtn" not in (V9_DIR / "v9_about_modal.js").read_text(encoding="utf-8")
    assert 'id="v9NoticeEmpty"' in html and 'id="v9NoticeSettingsBtn"' in html
    assert (
        html.index('id="v9KpiGrid"')
        < html.index('id="v9HeatSection"')
        < html.index('id="v9HeatHeading"')
        < html.index('id="v9LiveQuotaCard"')
        < html.index('id="v9DailyStack"')
        < html.index('id="v9CadenceCard"')
        < html.index('id="v9EfficiencyCard"')
    )

    vm_js = f"""const fs=require('fs'),vm=require('vm');const ctx={{console,Math,Date,Number,String,Object,Array,JSON,AgyV9:{{state:{{demoMode:true,theme:'white',palette:'maritime'}},Utils:{{}},I18n:{{t:k=>k}},CatalogBanner:{{}},escHtml:s=>String(s)}},document:{{getElementById:()=>null,createElement:()=>({{className:'',style:{{}},dataset:{{}},setAttribute:()=>{{}},appendChild:()=>{{}},addEventListener:()=>{{}}}}),querySelectorAll:()=>[]}}}};ctx.window=ctx;ctx.V9=ctx.AgyV9;vm.createContext(ctx);vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR / 'v9_quota_cards.js'))},'utf8'),ctx);const st=ctx.AgyV9.QuotaCards.computeOverallQuotaStatus({{quota_and_pools:{{pools:{{google:{{bucket_5h:{{remaining_pct:40}},bucket_weekly:{{remaining_pct:40}}}},claude:{{bucket_5h:{{remaining_pct:100}},bucket_weekly:{{remaining_pct:100}}}}}},live_quota:{{state:'STALE',snapshot_age_seconds:60000,is_fresh:false}}}}}});console.log(JSON.stringify(st));"""
    res = json.loads(subprocess.check_output(["node", "-e", vm_js], text=True).strip())
    assert res["pillHtml"] == "DEMO" and res["pillState"] == "demo" and res["isStale"] is False

