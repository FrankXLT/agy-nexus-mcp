#!/usr/bin/env python3
"""
agy_nexus.self_test — Automated Non-Destructive Self-Test Suite (v4.9.3 Lease-Only MCP).
"""

from __future__ import annotations

import asyncio, copy, hashlib, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from starlette.testclient import TestClient

from agy_nexus import __version__
import agy_nexus.config as cfg
import agy_nexus.session_leases as session_leases
from agy_nexus.config import (
    AGY_BG_DIR, AGY_BRAIN_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_DB_FILE,
    AGY_GITLAB_DIR, AGY_PROJECTS_DIR, AGY_WORKSPACE_DIR, get_antigravity_config_repo,
    get_polyglot_mcp_token, get_praxis_mcp_token, get_umbrella_roots,
    normalize_phrase, verify_passphrase,
)
from agy_nexus.hygiene import resolve_source_repo_root
from agy_nexus.media import discover_visual_artifacts, sign_media_url, verify_and_resolve_media
from agy_nexus.search import _search_workspaces_and_history
from agy_nexus.session_tree import build_project_session_tree
from agy_nexus.sessions import _list_saved_sessions_internal, _load_projects_map, resolve_canonical_project_for_workspace
from agy_nexus.stats import build_nexus_stats_bundle
from agy_nexus.tools_media import run_multimodal_media_self_test
from agy_nexus.workflows import export_notebook_bundle, inspect_multi_repo_drift
from agy_nexus.workspace import _resolve_and_read_files


@contextmanager
def _temp_env(**updates: str) -> Iterator[None]:
    """Temporarily set environment variables and restore original values on exit."""
    orig = {k: os.environ.get(k) for k in updates}
    try:
        for k, v in updates.items():
            os.environ.pop(k, None) if v == "" else os.environ.__setitem__(k, v)
        yield
    finally:
        for k, v in orig.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@contextmanager
def _temp_bg_dir() -> Iterator[Path]:
    """Isolate cfg.AGY_BG_DIR inside a TemporaryDirectory for sandboxed lease/session tests."""
    orig_bg = cfg.AGY_BG_DIR
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_bg:
        cfg.AGY_BG_DIR = Path(tmp_bg)
        try:
            yield cfg.AGY_BG_DIR
        finally:
            cfg.AGY_BG_DIR = orig_bg


@contextmanager
def _temp_active_context(conv_id: str, project_id: str, workspace: str, project_name: str = "") -> Iterator[None]:
    """Temporarily register session context/project/workspace maps and restore cleanly on exit."""
    slot = {"project_id": project_id, "project_name": project_name or project_id, "workspace": workspace}
    updates = (("active_contexts", slot), ("session_project_map", project_id), ("session_workspace_map", workspace))
    saved = [(cfg.SESSION_STATE.setdefault(k, {}), k) for k, _ in updates]
    snapshots = [(m, conv_id in m, m.get(conv_id)) for m, _ in saved]
    for (m, _), (_, val) in zip(saved, updates):
        m[conv_id] = val
    try:
        yield
    finally:
        for m, had, orig in snapshots:
            m[conv_id] = orig if had else m.pop(conv_id, None)
            if not had: m.pop(conv_id, None)


def _test_search_and_indexing(test_phrase: str, expected_hash: str) -> list[dict[str, Any]]:
    """Verify phrase SHA-256 normalization and read-only SQLite + search indexing."""
    assert normalize_phrase(test_phrase) == expected_hash
    assert verify_passphrase(test_phrase, expected_hash) is True and verify_passphrase("Wrong phrase", expected_hash) is False
    print("  [+] Recovery phrase normalization and verification: PASS")
    sessions = _list_saved_sessions_internal(limit=3, status_filter="ALL")
    search_res = _search_workspaces_and_history("antigravity")
    assert isinstance(sessions, list) and "available_repositories" in search_res
    print(f"  [+] Conversation SQLite indexing ({len(sessions)} sessions, {len(search_res['available_repositories'])} repos): PASS")
    return sessions


def _test_lease_gate_and_recovery_ip(test_phrase: str) -> None:
    """Verify 100% lease-only MCP gating, concurrent scoped leases, and single-chat lock_bridge."""
    from agy_nexus.handoff import send_handoff_and_resume
    from agy_nexus.tools_ops import list_models_and_agents, manage_background_run
    from agy_nexus.tools_session import list_saved_sessions, lock_bridge, unlock_sessions
    from agy_nexus.tools_workspace import ask_workspace_readonly

    with _temp_bg_dir() as bg_dir:
        gated = (
            lambda t: list_saved_sessions(spoken_passphrase=t), lambda t: manage_background_run(action="stats", spoken_passphrase=t),
            lambda t: ask_workspace_readonly(question="check", spoken_passphrase=t), lambda t: send_handoff_and_resume(research_markdown="probe", spoken_passphrase=t),
            lambda t: unlock_sessions(spoken_passphrase=t),
        )
        for fn in gated:
            for bad_tok in ("", test_phrase):
                assert json.loads(fn(bad_tok)).get("status") == "LEASE_REQUIRED"
        ascii_obj = json.loads(list_models_and_agents(style="ascii", include_skills=False, include_rules=False))
        assert ascii_obj.get("ok") is True and "ascii_models_report" in ascii_obj
        assert session_leases.ALLOWED_LEASE_HOURS == (1, 2, 4, 8, 12) and session_leases.ALLOWED_REVISIT_SECONDS == (900, 1800, 3600, 7200, 14400)
        ro = session_leases.issue_session_lease(bg_dir, project_id="proj-ro", session_id="11111111-1111-4111-8111-111111111111", scope="read_only", revisit_seconds=900)
        rh = session_leases.issue_session_lease(bg_dir, project_id="proj-rh", session_id="22222222-2222-4222-8222-222222222222", scope="read_handoff", revisit_seconds=3600)
        assert ro.get("ok") and rh.get("ok") and len(session_leases.list_active_leases(bg_dir)) == 2
        assert json.loads(send_handoff_and_resume(research_markdown="Blocked write", lease_token=ro["token"], resume_headless=False)).get("status") == "LEASE_SCOPE_DENIED"
        locked = json.loads(lock_bridge(lease_token=ro["token"]))
        assert locked.get("ok") is True and locked.get("locked") is True
        assert session_leases.validate_lease_token_only(bg_dir, ro["token"]).get("code") == "LEASE_REVOKED"
        assert session_leases.validate_lease_token_only(bg_dir, rh["token"]).get("ok") is True
    print("  [+] 100% Lease-Only MCP Gate, Concurrent Scopes & Single-Chat lock_bridge: PASS")


def _verify_mcp_tools_call_endpoints(tc: TestClient, app: Any, test_secret: str, praxis_tok: str, rec_pw: str) -> None:
    """Verify praxis_review_bundle, leased stats tools/call, and Approved-IP-Only recovery auth."""
    pkg_root = resolve_source_repo_root(__file__)
    tmp_probe = AGY_DATA_DIR / "worktrees" / "_selftest_praxis_review_probe"
    review_ws = pkg_root if (pkg_root is not None and (pkg_root / ".git").exists()) else _ensure_probe_git_repo(tmp_probe)
    patch_file: Path | None = None
    try:
        r_rb = tc.post(f"/praxis/{praxis_tok}/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "praxis_review_bundle", "arguments": {"workspace": str(review_ws), "max_patch_lines": 100}}})
        assert r_rb.status_code == 200 and len(r_rb.content) < 20_000, f"praxis_review_bundle HTTP/wire fail: {r_rb.status_code} ({len(r_rb.content)}B)"
        rb_pay = json.loads(r_rb.json()["result"]["content"][0]["text"])
        assert rb_pay.get("ok") is True and "stats" in rb_pay and "touched_files" in rb_pay, f"Unexpected praxis_review_bundle payload: {rb_pay}"
        if rb_pay.get("patch_path"):
            patch_file = Path(str(rb_pay["patch_path"]))
    finally:
        if patch_file is not None: patch_file.unlink(missing_ok=True)
        shutil.rmtree(tmp_probe, ignore_errors=True)

    stats_tok = session_leases.issue_session_lease(cfg.AGY_BG_DIR, project_id="selftest-stats", session_id="11111111-1111-4111-8111-111111111111", scope="read_only")["token"]
    r_st = tc.post(f"/{test_secret}/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "manage_background_run", "arguments": {"action": "stats", "lease_token": stats_tok}}})
    assert r_st.status_code == 200 and len(r_st.content) < 20_000, f"stats tools/call HTTP/wire fail: {r_st.status_code} ({len(r_st.content)}B)"
    st_pay = json.loads(r_st.json()["result"]["content"][0]["text"])
    assert st_pay.get("ok") is True and isinstance(st_pay.get("usage_calibrator"), dict), "Missing usage_calibrator on leased stats tools/call"
    assert "standard_rate_comparison" in st_pay["usage_calibrator"] and "quota_projection" in st_pay["usage_calibrator"]

    with TestClient(app, client=("203.0.113.9", 50000)) as tc_unapp:
        r_html = tc_unapp.get("/web")
        assert r_html.status_code == 200 and "v9PassInput" not in r_html.text, "Expected v9PassInput omitted for unapproved IP"
        r_unapp = tc_unapp.post("/web/api/auth/verify", json={"password": rec_pw})
        assert r_unapp.status_code == 403 and r_unapp.json().get("code") == "RECOVERY_IP_NOT_ALLOWED"

    with TestClient(app, client=("127.0.0.1", 50000)) as tc_ok:
        r_auth_bad = tc_ok.post("/web/api/auth/verify", json={"password": "wrong-recovery-password-999"})
        assert r_auth_bad.status_code == 401 and r_auth_bad.json().get("unlocked") is False
        r_auth_ok = tc_ok.post("/web/api/auth/verify", json={"password": rec_pw})
        assert r_auth_ok.status_code == 200 and r_auth_ok.json().get("unlocked") is True
        set_cookie = r_auth_ok.headers.get("set-cookie", "")
        assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie, f"Missing cookie flags: {set_cookie!r}"


def _test_stats_and_http_routes(test_secret: str, rec_pw: str) -> Any:
    """Verify 8-model stats bundle, dual-MCP HTTP routes, recovery IP gate, and web JS syntax."""
    from agy_nexus.model_pricing import classify_model_key, get_canonical_model_keys
    from agy_nexus.server import build_nexus_http_app

    stats_bundle = build_nexus_stats_bundle(data_dir=AGY_DATA_DIR, brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, config_dir=AGY_CONFIG_DIR, bg_dir=AGY_BG_DIR, period="current_month")
    assert "ascii_mobile_report" in stats_bundle and "model_series" in stats_bundle and "project_hierarchy" in stats_bundle
    assert isinstance(stats_bundle.get("usage_calibrator"), dict)
    expected_9 = {
        "MODEL_PLACEHOLDER_M427": "carbon", "MODEL_PLACEHOLDER_M417": "argon", "MODEL_PLACEHOLDER_M532": "neon", "MODEL_PLACEHOLDER_M525": "hydrogen", "MODEL_PLACEHOLDER_M556": "helium",
        "MODEL_PLACEHOLDER_M318": "flash_3_8", "MODEL_PLACEHOLDER_M400": "claude_opus_5_5", "MODEL_PLACEHOLDER_M403": "claude_sonnet_5_5", "MODEL_OPENAI_GPT_OSS_120B_MEDIUM": "gpt_oss_120b",
    }
    assert len(get_canonical_model_keys()) == 9
    for raw_id, exp_mk in expected_9.items():
        assert classify_model_key(raw_id) == exp_mk, f"Expected {raw_id} -> {exp_mk}"
    print(f"  [+] Telemetry & 9-Model Cost Engine ({stats_bundle['summary']['period_steps']} steps indexed): PASS")

    praxis_tok, poly_tok = get_praxis_mcp_token(test_secret), get_polyglot_mcp_token(test_secret)
    app = build_nexus_http_app(test_secret, polyglot_token=poly_tok, praxis_token=praxis_tok)
    assert app is not None and app.web_html_path.is_file(), "Missing HTTP app or web/index.html"
    with _temp_bg_dir(), _temp_env(AGY_RECOVERY_PASSWORD=rec_pw, AGY_RECOVERY_ALLOWED_IPS="127.0.0.1", AGY_TRUSTED_PROXIES=""):
        with TestClient(app) as tc:
            assert tc.get(f"/{test_secret}/mcp").status_code == 405 and tc.delete(f"/{test_secret}/mcp").status_code == 405
            assert tc.get("/health").status_code == 200
            assert tc.post(f"/praxis/{praxis_tok}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 403
            assert tc.post(f"/polyglot/{poly_tok}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 403
            r_praxis = tc.post(f"/praxis/{praxis_tok}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            r_poly = tc.post(f"/polyglot/{poly_tok}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            praxis_tools = [t["name"] for t in r_praxis.json()["result"]["tools"]]
            assert r_praxis.status_code == 200 and r_poly.status_code == 200 and len(praxis_tools) == 13
            assert "praxis_claim_handoff" in praxis_tools and "polyglot_map" in praxis_tools and "praxis_review_bundle" in praxis_tools
            assert "praxis_read_relay" in praxis_tools and "praxis_mark_relay" in praxis_tools and "praxis_post_relay" in praxis_tools
            assert "praxis_visual_audit" in praxis_tools and "praxis_cloud_plan" in praxis_tools
            r_nex = tc.post(f"/{test_secret}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            nex_tools = [t["name"] for t in r_nex.json()["result"]["tools"]]
            assert r_nex.status_code == 200 and len(nex_tools) == 15 and "polyglot_map" not in nex_tools and len(r_nex.content) < 20_000
            _verify_mcp_tools_call_endpoints(tc, app, test_secret, praxis_tok, rec_pw)
    node_bin = shutil.which("node")
    js_checks = (
        "demo_snapshot.js", "gallery_select.js", "gallery_page.js", "sheet_builder.js", "sw.js",
        "v9/v9_state.js", "v9/v9_auth_boot.js", "v9/v9_table_sort.js", "v9/v9_spark_bars.js", "v9/v9_caliper_bars.js",
        "v9/v9_demo_docs.js", "v9/v9_demo_quota.js", "v9/v9_demo_speed.js", "v9/v9_demo_cadence.js", "v9/v9_demo_recent.js", "v9/v9_demo_adapter.js", "v9/v9_catalog_banner.js",
        "v9/v9_billing_math.js", "v9/v9_bidirectional_plot.js", "v9/v9_opposing_caliper.js", "v9/v9_cadence_linear.js", "v9/v9_cadence_rhythm.js", "v9/v9_billing.js", "v9/v9_billing_client.js", "v9/v9_pacer_math.js", "v9/v9_burndown.js", "v9/v9_wire_time.js", "v9/v9_wire_card.js", "v9/v9_charts.js", "v9/v9_heatmap.js", "v9/v9_quota_cards.js", "v9/v9_cidr_radar.js",
        "v9/v9_budget_limits.js", "v9/v9_settings.js", "v9/v9_about_modal.js", "v9/v9_errors_card.js", "v9/v9_efficiency_card.js", "v9/v9_speed_trends.js", "v9/v9_speed_log.js", "v9/v9_subagent_shared.js", "v9/v9_speed_runs.js", "v9/v9_speed_plot.js", "v9/v9_speed_card.js", "v9/v9_speed_difficulty.js", "v9/v9_billing_scatter_plot.js", "v9/v9_billing_scatter.js", "v9/v9_speed_actions.js",
        "v9/v9_live_quota.js", "v9/v9_analytics_state.js", "v9/v9_analytics.js", "v9/v9_workload_unified.js", "v9/v9_project_view.js", "v9/v9_hierarchy.js", "v9/v9_markdown.js",
        "v9/v9_workspaces_state.js", "v9/v9_workspace.js", "v9/v9_gallery.js", "v9/v9_lightbox_pins.js", "v9/v9_lightbox.js", "v9/v9_handoffs_view.js", "v9/v9_handoff_drawer.js", "v9/v9_relay_drawer.js", "v9/v9_workspace_notes.js", "v9/v9_project_palette.js", "v9/v9_plot_help.js", "v9/v9_plot_trend_svgs.js", "v9/v9_plot_guide_data.js", "v9/v9_plot_guide_modal.js", "v9/v9_workload_diff.js", "v9/v9_bucket_rollup.js", "v9/v9_smart_loader.js", "v9/v9_app.js",
    )
    for js_name in js_checks:
        js_path = app.web_dir / js_name
        assert js_path.is_file(), f"Missing web/{js_name}"
        for ln_no, ln in enumerate(js_path.read_text(encoding="utf-8").splitlines(), 1):
            if "//" in ln and "http://" not in ln and "https://" not in ln:
                assert not re.search(r"\}\s*$", ln.split("//", 1)[1]), f"Commented brace in web/{js_name}:{ln_no}"
        if node_bin:
            proc = subprocess.run([node_bin, "--check", str(js_path)], capture_output=True, text=True, timeout=10, check=False)
            assert proc.returncode == 0, f"JS syntax error in web/{js_name}: {proc.stderr}"
    dist_dir = app.web_dir / "v9" / "dist"
    assert (dist_dir / "bundle_manifest.json").is_file(), "Missing web/v9/dist/bundle_manifest.json"
    assert list(dist_dir.glob("*.min.js")) and list(dist_dir.glob("*.min.css")), "Missing built .min.js/.min.css bundles in web/v9/dist/"
    print("  [+] FastMCP HTTP 405, Approved-IP Recovery Auth, agy-praxis-mcp & JS syntax check: PASS")
    return app


def _ensure_probe_git_repo(probe_dir: Path) -> Path:
    shutil.rmtree(probe_dir, ignore_errors=True)
    probe_dir.mkdir(parents=True, exist_ok=True)
    for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "selftest@example.com"], ["git", "config", "user.name", "SelfTest"]):
        subprocess.run(cmd, cwd=str(probe_dir), check=True)
    (probe_dir / "README.md").write_text("# probe\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=str(probe_dir), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(probe_dir), check=True)
    return probe_dir


def _test_drift_media_and_isolation(test_secret: str) -> None:
    """Verify multi-repo drift, PATH_SECRET HMAC media signing, 3-tier path resolver, and leased git diff."""
    drift_res = inspect_multi_repo_drift(AGY_GITLAB_DIR, AGY_DATA_DIR, workspace_override="ALL")
    assert drift_res.get("ok") is True and "repositories" in drift_res
    with tempfile.TemporaryDirectory() as tmp_bg:
        pmap = _load_projects_map()
        nb_res1 = export_notebook_bundle(AGY_BRAIN_DIR, AGY_DB_FILE, Path(tmp_bg), pmap, limit=3)
        nb_res2 = export_notebook_bundle(AGY_BRAIN_DIR, AGY_DB_FILE, Path(tmp_bg), pmap, limit=3)
        assert nb_res2["unchanged"] == nb_res1["total_exported"]
    print(f"  [+] Multi-repo drift audit ({drift_res['scanned_repositories_count']} repos) & Notebook SHA-256 deduplication ({nb_res1['total_exported']} bundles): PASS")

    test_repo_dir = resolve_source_repo_root(__file__) or AGY_CONFIG_DIR
    orig_hash, orig_secret = cfg.PASS_HASH, cfg.PATH_SECRET
    cfg.PASS_HASH, cfg.PATH_SECRET = "", test_secret
    try:
        artifacts = discover_visual_artifacts("", str(test_repo_dir), limit=5)
        assert isinstance(artifacts, list) and len(artifacts) > 0
        assert verify_and_resolve_media(artifacts[0]["signed_url"])[2] == 200
        assert verify_and_resolve_media(sign_media_url(f"repo:{test_repo_dir.name}", "docs/assets/dashboard-desktop.png", exp_ts=int(time.time()) - 10))[2] == 403
        assert verify_and_resolve_media(sign_media_url(f"repo:{test_repo_dir.name}", "../../etc/passwd.png"))[2] == 403
    finally:
        cfg.PASS_HASH, cfg.PATH_SECRET = orig_hash, orig_secret
    print(f"  [+] Visual Artifact HMAC /web/media/ signing (PATH_SECRET, no PASS_HASH) ({len(artifacts)} artifacts): PASS")

    tier2_ws = next((d for d in (AGY_PROJECTS_DIR, AGY_GITLAB_DIR, test_repo_dir.parent) if d.is_dir() and (d / test_repo_dir.name).is_dir()), test_repo_dir.parent)
    tier2_res = _resolve_and_read_files(f"{test_repo_dir.name}/src/agy_nexus/session_tree.py", max_chars_per_file=500, ws=tier2_ws)
    assert isinstance(tier2_res, dict) and tier2_res.get("error") is None and tier2_res.get("auto_resolved_workspace")
    tree_bundle = build_project_session_tree(active_only=False, limit=10)
    assert "PROJECT -> CHAT -> SESSION ID HIERARCHY" in tree_bundle.get("ascii_tree", "")

    from agy_nexus.tools_workspace import inspect_git_diff
    tmp_probe_git, probe_cid = AGY_DATA_DIR / "worktrees" / "_selftest_git_probe", "00000000-0000-4000-8000-000000000011"
    try:
        target_diff_ws = test_repo_dir if (test_repo_dir / ".git").exists() else _ensure_probe_git_repo(tmp_probe_git)
        probe_pid, probe_pname = resolve_canonical_project_for_workspace(str(target_diff_ws), "")
        probe_pid = probe_pid or "selftest-git-diff"
        with _temp_bg_dir() as bg_dir, _temp_active_context(probe_cid, probe_pid, str(target_diff_ws), project_name=probe_pname):
            diff_tok = session_leases.issue_session_lease(bg_dir, project_id=probe_pid, project_name=probe_pname, session_id=probe_cid, scope="read_handoff")["token"]
            single_diff_obj = json.loads(inspect_git_diff(workspace_override=str(target_diff_ws), lease_token=diff_tok))
            assert single_diff_obj.get("ok") is True and "branch" in single_diff_obj
    finally:
        shutil.rmtree(tmp_probe_git, ignore_errors=True)
    print(f"  [+] Parallel Session Isolation, 3-Tier Path Resolver, Session Tree & Leased Git Diff ({tree_bundle['projects_count']} projects): PASS")


def _test_skills_polyglot_and_outline(sessions: list[dict[str, Any]]) -> None:
    """Verify skill routing, mutex/health warnings, modular hygiene, and leased outline reader."""
    from agy_nexus.code_health import get_modular_hygiene_summary
    from agy_nexus.inventory import _resolve_skill_directives
    from agy_nexus.polyglot_index import polyglot_repo_map, polyglot_symbol_search
    from agy_nexus.session_status import check_inflight_handoff_mutex, extract_prior_session_baton, generate_session_health_warning
    from agy_nexus.tools_session import load_session_into_gemini
    from agy_nexus.tools_workspace import ask_workspace_readonly

    ui_skills = _resolve_skill_directives("antigravity-config", "", "Refactor web/hierarchy.js and table UI components")
    assert "visual-architecture-system" in ui_skills and "modern-web-guidance" in ui_skills and "agy-nexus-stats" in ui_skills
    assert "portainer-gitops" in _resolve_skill_directives("my-repo", "", "Deploy docker-compose stack via Portainer")
    assert "dual-review" in _resolve_skill_directives("my-repo", "", "Review security deadbolt before publish_to_github")
    assert "SESSION HEALTH WARNING" in generate_session_health_warning(1600, 12)
    test_conv, test_job_file = "test-collision-session-uuid", AGY_BG_DIR / f"job-test-{int(time.time())}.json"
    AGY_BG_DIR.mkdir(parents=True, exist_ok=True)
    test_job_file.write_text(json.dumps({"job_id": test_job_file.stem, "conversation_id": test_conv, "started_at": "2026-11-09T00:00:00Z"}), encoding="utf-8")
    try:
        mutex_res = check_inflight_handoff_mutex(test_conv, AGY_BG_DIR, {"is_running": True}, max_age_seconds=300)
        assert mutex_res is not None and mutex_res["status"] == "ALREADY_RUNNING"
    finally:
        test_job_file.unlink(missing_ok=True)
    print("  [+] Content-Aware Skill Auto-Router, In-Flight Mutex & Session Health Warning: PASS")

    pkg_root = resolve_source_repo_root(__file__)
    hyg_map = get_modular_hygiene_summary(Path(__file__).resolve().parent)
    assert not hyg_map["syntax_errors"] and hyg_map["violations_over_650"] == 0, f"Modular hygiene failed: {hyg_map}"
    assert polyglot_repo_map(workspace=str(pkg_root), path_prefix="src/agy_nexus", limit=40).get("matched_files", 0) >= 25
    assert polyglot_symbol_search("load_session_into_gemini", workspace=str(pkg_root)).get("total_matches", 0) >= 1

    with _temp_bg_dir() as bg_dir:
        umbrellas = get_umbrella_roots()
        for sess in sessions:
            s_cid = str(sess.get("conversation_id") or "").strip()
            if not s_cid or not (AGY_BRAIN_DIR / s_cid).is_dir(): continue
            s_pid, s_ws, _ = session_leases.resolve_conv_project_and_workspace(s_cid, "")
            if s_pid and s_ws and Path(s_ws).is_dir() and Path(s_ws).resolve() not in umbrellas:
                sess_tok = session_leases.issue_session_lease(bg_dir, project_id=s_pid, session_id=s_cid, scope="read_handoff")["token"]
                loaded_obj = json.loads(load_session_into_gemini("1", lease_token=sess_tok))
                assert loaded_obj.get("ok") is True and "context_budget" in loaded_obj.get("execution_status", {})
                assert "## Prior Session Baton" in extract_prior_session_baton(s_cid, AGY_BRAIN_DIR, ws_path=str(pkg_root))
                break

        poly_targets = [("src/agy_nexus/handoff.py", "python", str(pkg_root)), ("README.md", "markdown", str(pkg_root)), ("docker-compose.yml", "yaml", str(pkg_root)), ("web/v9/v9_app.js", "javascript", str(pkg_root))]
        ag_cfg = get_antigravity_config_repo()
        if (ag_cfg / "mcp_config.template.json").is_file():
            poly_targets.append(("mcp_config.template.json", "json", str(ag_cfg)))
        for subpath, expected_lang, target_ws in poly_targets:
            p_cid = f"00000000-0000-4000-8000-{hashlib.sha256(target_ws.encode('utf-8')).hexdigest()[:12]}"
            p_pid, p_pname = resolve_canonical_project_for_workspace(target_ws, "")
            p_pid = p_pid or f"selftest-{Path(target_ws).name}"
            with _temp_active_context(p_cid, p_pid, target_ws, project_name=p_pname):
                p_tok = session_leases.issue_session_lease(bg_dir, project_id=p_pid, project_name=p_pname, session_id=p_cid, scope="read_handoff")["token"]
                outline_obj = json.loads(ask_workspace_readonly(question=f"Outline {subpath}", file_subpath=f"outline:{subpath}", workspace=target_ws, lease_token=p_tok))
                fd = outline_obj.get("file_details") or {}
                files_out = fd.get("files") or ([fd] if "path" in fd or "mode" in fd else [])
                ast_ol = files_out[0].get("polyglot_outline") or files_out[0].get("ast_outline", {})
                assert ast_ol.get("symbol_count", 0) > 0 and ast_ol.get("language") == expected_lang
    print("  [+] Polyglot Syntax & Modular Budget Verifier (0 errors), Incremental SHA-256 Index & outline: Reader: PASS", flush=True)


def _run_host_bridge_checks(dummy_dir: Path, dummy_cid: str, handoff_tok: str, test_secret: str) -> None:
    """Exercise leased repo-prefixed handoff queue (no scoped_lease) and Host Bridge zero-trust gates."""
    from agy_nexus.handoff import send_handoff_and_resume
    repo_root = resolve_source_repo_root(__file__)
    if repo_root is not None and str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    import host_bridge.agy_host_bridge as hb_mod
    from host_bridge.bridge_security import DEFAULT_BIND_HOST, derive_bridge_token, guard_cli_positional, is_client_ip_allowed, resolve_allowed_git_roots, sanitize_conv_id, sanitize_git_ref

    staged_obj = json.loads(send_handoff_and_resume(research_markdown="# Self Test Staging\nStaged markdown body.", session_identifier=dummy_cid, lease_token=handoff_tok, resume_headless=False))
    staged_file = dummy_dir / "scratch" / "gemini_research_handoff.md"
    assert staged_obj.get("ok") is True and staged_obj.get("status") == "STAGED_ONLY" and str(staged_obj.get("handoff_id", "")).endswith("-01"), f"Unexpected staged_obj: {staged_obj}"
    assert "scoped_lease" not in staged_obj, "send_handoff_and_resume must not auto-mint scoped_lease"
    assert staged_file.is_file() and "Staged markdown body." in staged_file.read_text(encoding="utf-8")

    assert DEFAULT_BIND_HOST == "127.0.0.1" and is_client_ip_allowed("127.0.0.1") and not is_client_ip_allowed("203.0.113.42")
    assert Path.home().resolve() not in resolve_allowed_git_roots(AGY_GITLAB_DIR, AGY_DATA_DIR, AGY_WORKSPACE_DIR)
    assert sanitize_git_ref("--output=/tmp/pwn") == "output/tmp/pwn" and sanitize_conv_id("--csrf_token") == "csrf_token"
    assert guard_cli_positional("--help").startswith("\n")

    orig_url, orig_sec, orig_tok = cfg.AGY_HOST_BRIDGE_URL, cfg.PATH_SECRET, cfg.HOST_BRIDGE_TOKEN
    cfg.PATH_SECRET, cfg.HOST_BRIDGE_TOKEN = test_secret, ""
    exp_tok = derive_bridge_token(path_secret=test_secret, explicit_token="")
    hb_mod.BRIDGE_TOKEN_OVERRIDE, hb_mod.HostBridgeHandler.quiet_logs = exp_tok, True
    hb_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), hb_mod.HostBridgeHandler)
    threading.Thread(target=hb_srv.serve_forever, daemon=True).start()
    cfg.AGY_HOST_BRIDGE_URL = f"http://127.0.0.1:{hb_srv.server_port}/agentapi"
    tmp_hb_git = AGY_DATA_DIR / "worktrees" / "_selftest_hb_git"
    try:
        def _hb(body: dict, hdrs: dict[str, str]) -> tuple[int, dict]:
            req = urllib.request.Request(cfg.AGY_HOST_BRIDGE_URL, data=json.dumps(body).encode("utf-8"), headers=hdrs, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=5) as r: return r.status, json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e: return e.code, json.loads(e.read().decode("utf-8"))

        assert _hb({"action": "discover"}, {"Content-Type": "application/json"})[0] == 401
        assert _hb({"action": "discover"}, {"Content-Type": "application/json", "X-Bridge-Token": "wrong_" + "0" * 40})[0] == 401
        assert _hb({"action": "discover"}, {"Content-Type": "application/json", "X-Bridge-Token": exp_tok, "Origin": "https://evil.example"})[0] == 403
        assert _hb({"action": "git-inspect", "workspace_path": str(Path.home())}, cfg.get_host_bridge_headers())[1].get("ok") is False
        cfg_repo = get_antigravity_config_repo()
        git_inspect_ws = cfg_repo if (cfg_repo / ".git").exists() else (repo_root if (repo_root is not None and (repo_root / ".git").exists()) else _ensure_probe_git_repo(tmp_hb_git))
        assert _hb({"action": "git-inspect", "workspace_path": str(git_inspect_ws), "summary_only": True}, cfg.get_host_bridge_headers())[1].get("ok") is True

        captured: list[dict] = []
        hb_mod.MOCK_ACTION_HANDLER = lambda p: (captured.append(p) or {"ok": True, "returncode": 0, "conversation_id": p.get("conversation_id", dummy_cid)})
        res_ov = json.loads(send_handoff_and_resume(research_markdown="RESUME_STAGED", session_identifier=dummy_cid, lease_token=handoff_tok, resume_headless=True, allow_chained_publish=True, force_interrupt=True))
        assert res_ov.get("ok") is True and res_ov.get("write_mode") == "read_staged" and res_ov.get("execution_mode") == "fast", f"Unexpected res_ov: {res_ov}"
        assert "scoped_lease" not in res_ov, "send_handoff_and_resume must not auto-mint scoped_lease"
        assert captured and "<!-- Handshake Gemini Research Handoff -->" not in captured[0].get("prompt", "")
    finally:
        hb_mod.MOCK_ACTION_HANDLER, hb_mod.BRIDGE_TOKEN_OVERRIDE = None, ""
        hb_srv.shutdown(); hb_srv.server_close()
        shutil.rmtree(tmp_hb_git, ignore_errors=True)
        cfg.AGY_HOST_BRIDGE_URL, cfg.PATH_SECRET, cfg.HOST_BRIDGE_TOKEN = orig_url, orig_sec, orig_tok


def _test_uploads_staging_and_host_bridge(app: Any, test_secret: str, rec_pw: str) -> None:
    """Verify context exceeded immunity, approved-IP ASGI uploads, leased staging, and Host Bridge."""
    from agy_nexus.session_status import check_context_exceeded
    from agy_nexus.uploads import list_scratch_upload_batches, sanitize_filename, save_scratch_upload_batch, validate_conv_id

    with tempfile.TemporaryDirectory() as synth_str:
        sb = Path(synth_str)
        for sid, row in (("synth-clean", {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "Context window exceeded?"}), ("synth-exceeded", {"type": "PLANNER_RESPONSE", "status": "ERROR", "error": "Context window exceeded"})):
            lp = sb / sid / ".system_generated" / "logs" / "transcript.jsonl"
            lp.parent.mkdir(parents=True, exist_ok=True); lp.write_text(json.dumps(row) + "\n", encoding="utf-8")
        assert check_context_exceeded("synth-clean", brain_dir=sb) is False and check_context_exceeded("synth-exceeded", brain_dir=sb) is True
    assert validate_conv_id("../../etc") is False and validate_conv_id("11111111-1111-4111-8111-111111111111") is True
    assert sanitize_filename("../bad/name.txt") == "name.txt" and "/web/api/sessions/" in (app.web_dir / "v9" / "v9_workspace.js").read_text(encoding="utf-8")

    dummy_cid = "00000000-0000-0000-0000-000000000000"
    dummy_dir = AGY_BRAIN_DIR / dummy_cid
    dummy_dir.mkdir(parents=True, exist_ok=True)
    try:
        res_up = save_scratch_upload_batch(dummy_cid, [("test_a.txt", b"hello world", "text/plain"), ("test_b.json", b'{"k": 1}', "application/json")], label="selftest", brain_dir=AGY_BRAIN_DIR)
        assert res_up.get("ok") is True and res_up.get("file_count") == 2 and (Path(res_up["batch_folder"]) / "INDEX.md").is_file()
        bound = "----NexusSelfTestBoundary99"
        mp_body = (f"--{bound}\r\nContent-Disposition: form-data; name=\"label\"\r\n\r\nasgi_e2e\r\n--{bound}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"shot_01.png\"\r\nContent-Type: image/png\r\n\r\nPNGDATA\r\n--{bound}--\r\n").encode("utf-8")
        out_msgs, sent = [], False
        async def _recv() -> dict:
            nonlocal sent
            if not sent: sent = True; return {"type": "http.request", "body": mp_body, "more_body": False}
            return {"type": "http.request", "body": b"", "more_body": False}
        with _temp_env(AGY_RECOVERY_PASSWORD=rec_pw, AGY_RECOVERY_ALLOWED_IPS="127.0.0.1", AGY_TRUSTED_PROXIES=""):
            asyncio.run(app({"type": "http", "method": "POST", "path": f"/web/api/sessions/{dummy_cid}/upload", "query_string": b"", "client": ("127.0.0.1", 0), "headers": [(b"content-type", f"multipart/form-data; boundary={bound}".encode()), (b"x-nexus-passphrase", rec_pw.encode("utf-8"))]}, _recv, lambda m: out_msgs.append(m) or asyncio.sleep(0)))
        assert out_msgs and out_msgs[0].get("status") == 200 and len(list_scratch_upload_batches(dummy_cid, brain_dir=AGY_BRAIN_DIR)) == 2
        repo_root = resolve_source_repo_root(__file__) or get_antigravity_config_repo()
        proj_id, proj_name = resolve_canonical_project_for_workspace(str(repo_root), "")
        proj_id = proj_id or repo_root.name
        with _temp_bg_dir() as bg_dir, _temp_active_context(dummy_cid, proj_id, str(repo_root), project_name=proj_name):
            handoff_tok = session_leases.issue_session_lease(bg_dir, project_id=proj_id, project_name=proj_name, session_id=dummy_cid, scope="read_handoff", workspace_path=str(repo_root))["token"]
            _run_host_bridge_checks(dummy_dir, dummy_cid, handoff_tok, test_secret)
    finally:
        shutil.rmtree(dummy_dir, ignore_errors=True)
    print("  [+] Context Exceeded Immunity, Leased Handoff Queue & Two-Step Headless Override Gate: PASS")
    print("  [+] Host Bridge CWE-306 & CWE-88 Zero-Trust Auth, Loopback Default, CIDR & Root Sandbox: PASS")
    run_multimodal_media_self_test()
    print("  [+] Public Media Origin Resolution & <20 KB Multimodal WebP ImageContent MCP Endpoint: PASS")

def _test_relay_room_and_lane_guard() -> None:
    """Verify isolated Relay Room receipt lifecycle and Home Lane kickoff guard without mutating live files."""
    from agy_nexus.lane_guard import enforce_home_lane_handoff_guard, resolve_group_projects
    import agy_nexus.project_groups as project_groups
    import agy_nexus.relay_store as relay_store
    orig = (cfg.AGY_DATA_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_PROJECTS_DIR, cfg.AGY_WORKBOOKS_DIR, cfg.AGY_CONFIGURATION_DIR, cfg.AGY_BG_DIR)
    with tempfile.TemporaryDirectory() as tmp_root:
        root = Path(tmp_root)
        cfg_dir, data_dir, proj_root, bg_dir = root / "cfg", root / "data", root / "projects", root / "bg"
        for d in (cfg_dir / "projects", data_dir, bg_dir):
            d.mkdir(parents=True)
        cfg.AGY_DATA_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_PROJECTS_DIR, cfg.AGY_WORKBOOKS_DIR, cfg.AGY_CONFIGURATION_DIR, cfg.AGY_BG_DIR = data_dir, cfg_dir, proj_root, root / "workbooks", root / "configuration", bg_dir
        try:
            orig_env_file = os.environ.pop("AGY_PROJECT_GROUPS_FILE", None)
            pid_a, pid_b, pid_c = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002", "00000000-0000-4000-8000-000000000003"
            for pid, pname, slug in ((pid_a, "Proj Alpha", "proj_alpha"), (pid_b, "Proj Beta", "proj_beta"), (pid_c, "Proj Gamma", "proj_gamma")):
                ws = proj_root / slug
                ws.mkdir(parents=True, exist_ok=True)
                (cfg_dir / "projects" / f"{pid}.json").write_text(json.dumps({"id": pid, "name": pname, "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws}"}}]}}), encoding="utf-8")
            project_groups.set_project_group("core", [pid_a, pid_b], config_dir=cfg_dir, data_dir=data_dir)
            assert "core" in project_groups.load_project_groups(config_dir=cfg_dir, data_dir=data_dir)["groups"]
            assert [p["project_id"] for p in resolve_group_projects("core", config_dir=cfg_dir)] == [pid_a, pid_b]
            posted_all = relay_store.post_relay_message("proj_alpha", kind="FYI", area="selftest", summary="Isolated @all relay check", affects=["mcp"], what_and_why="Verify isolated cross-project receipts stay independent.", to="@all", config_dir=cfg_dir)
            assert posted_all.get("ok") is True and posted_all["message"]["counts"]["unseen"] == 2
            rid_all = posted_all["message"]["id"]
            assert relay_store.list_relay_headers("proj_beta", config_dir=cfg_dir, bg_dir=bg_dir)["headers"][0]["my_status"] == "unseen"
            assert relay_store.read_relay_messages("proj_beta", rid_all, config_dir=cfg_dir)["messages"][0]["my_status"] == "read"
            assert relay_store.list_relay_headers("proj_gamma", config_dir=cfg_dir, bg_dir=bg_dir)["headers"][0]["my_status"] == "unseen"
            posted_grp = relay_store.post_relay_message("proj_alpha", kind="FYI", area="selftest", summary="Isolated @core relay check", affects=["mcp"], what_and_why="Verify group-scoped relay targeting isolates non-members.", to="@core", config_dir=cfg_dir)
            assert posted_grp.get("ok") is True and posted_grp["message"]["target_project_ids"] == [pid_b] and posted_grp["message"]["counts"]["unseen"] == 1
            assert relay_store.list_relay_headers("proj_beta", scope="core", config_dir=cfg_dir, bg_dir=bg_dir)["headers"][0]["id"] == posted_grp["message"]["id"]
            assert relay_store.list_relay_headers("proj_gamma", scope="core", unread_only=False, config_dir=cfg_dir, bg_dir=bg_dir)["headers"] == []
            blk = enforce_home_lane_handoff_guard("proj_alpha", pid_b, "Proj Beta", "proj_beta", True, True, config_dir=cfg_dir)
            assert blk["ok"] is False and blk["status"] == "CROSS_LANE_EXECUTION_BLOCKED"
            assert enforce_home_lane_handoff_guard("proj_alpha", pid_a, "Proj Alpha", "proj_alpha", True, True, config_dir=cfg_dir)["ok"] is True
        finally:
            cfg.AGY_DATA_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_PROJECTS_DIR, cfg.AGY_WORKBOOKS_DIR, cfg.AGY_CONFIGURATION_DIR, cfg.AGY_BG_DIR = orig
            if orig_env_file is not None:
                os.environ["AGY_PROJECT_GROUPS_FILE"] = orig_env_file
    print("  [+] Structured Relay Room Receipt Isolation & Home Lane Kickoff Guard: PASS")

def run_self_test() -> int:
    """Run automated verification in an isolated STATE_FILE sandbox without mutating live session_state.json."""
    orig_state_file, orig_state, orig_pass_hash = cfg.STATE_FILE, copy.deepcopy(cfg.SESSION_STATE), cfg.PASS_HASH
    with tempfile.TemporaryDirectory() as tmp_state_dir:
        cfg.STATE_FILE, cfg.PASS_HASH = Path(tmp_state_dir) / "session_state.json", ""
        try:
            print(f"[*] Running agy-nexus-mcp v{__version__} automated self-test...")
            test_phrase, expected_hash = "Example Bridge 2026!", hashlib.sha256(b"examplebridge2026").hexdigest()
            test_secret, rec_pw = "test_path_secret_at_least_32_characters_long_12345", "Selftest-Recovery-Pass-2026!"
            sessions = _test_search_and_indexing(test_phrase, expected_hash)
            _test_lease_gate_and_recovery_ip(test_phrase)
            app = _test_stats_and_http_routes(test_secret, rec_pw)
            _test_drift_media_and_isolation(test_secret)
            _test_skills_polyglot_and_outline(sessions)
            _test_uploads_staging_and_host_bridge(app, test_secret, rec_pw)
            _test_relay_room_and_lane_guard()
            print(f"[✓] All agy-nexus-mcp v{__version__} self-tests completed successfully!")
            return 0
        finally:
            cfg.PASS_HASH, cfg.STATE_FILE = orig_pass_hash, orig_state_file
            cfg.SESSION_STATE.clear()
            cfg.SESSION_STATE.update(orig_state)
