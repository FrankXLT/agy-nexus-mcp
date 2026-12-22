#!/usr/bin/env python3
"""tests/test_v542_uploads_helium_roles_clock.py — Release 5.4.2 Hermetic Regression Suite."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import stat
import sys
import time
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from starlette.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (  # noqa: E402
    bucket_api, catalog_report, catalog_sync, catalog_validator, config as cfg, handoff_templates,
    media as media_mod, model_pricing, reply_guidance, retirement, role_aliases, server, session_tree,
    stats_aggregator, stats_budget_views, stats_metrics, telemetry_scanner, uploads, visual_matrix,
    visual_matrix_checks, visual_matrix_live, web_routes, wire_schemas,
)

_TEST_MEDIA_SECRET = "test-v542-hermetic-media-secret-0123456789abcdef"
_TEST_MCP_SECRET = "a1b2c3d4e5f60718293a4b5c6d7e8f90"


@pytest.fixture(autouse=True)
def _isolate_v542_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Hermetically isolate brain, bg, data, config, auth, and model catalog caches."""
    data_dir = tmp_path / "antigravity"
    brain_dir = data_dir / "brain"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    cfg_dir = tmp_path / "config"
    for d in (data_dir, brain_dir, bg_dir, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    db_file = data_dir / "missing.db"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AGY_DATA_DIR", str(data_dir))
    for mod in (cfg, uploads, bucket_api):
        for attr, val in (
            ("AGY_DATA_DIR", data_dir),
            ("AGY_BRAIN_DIR", brain_dir),
            ("AGY_BG_DIR", bg_dir),
            ("AGY_DB_FILE", db_file),
            ("AGY_CONFIG_DIR", cfg_dir),
        ):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setattr(cfg, "PATH_SECRET", _TEST_MEDIA_SECRET)
    with cfg._STATE_LOCK:
        saved_state = {
            k: dict(cfg.SESSION_STATE.get(k) or {})
            for k in ("active_contexts", "session_project_map", "session_workspace_map", "session_title_map")
        }
        saved_sel = cfg.SESSION_STATE.get("selected_session", "")
        for k in saved_state:
            cfg.SESSION_STATE[k] = {}
        cfg.SESSION_STATE["selected_session"] = ""
    model_pricing.clear_model_catalog_cache()
    yield {"data": data_dir, "brain": brain_dir, "bg": bg_dir, "cfg": cfg_dir}
    model_pricing.clear_model_catalog_cache()
    with cfg._STATE_LOCK:
        for k, val in saved_state.items():
            cfg.SESSION_STATE[k] = val
        cfg.SESSION_STATE["selected_session"] = saved_sel


def _asgi_call(
    path: str,
    method: str = "GET",
    raw_qs: str = "",
    headers: list[tuple[bytes, bytes]] | None = None,
    body: bytes = b"",
) -> tuple[bool, int, dict[str, Any]]:
    """Invoke `web_routes.handle_web_request` over in-memory ASGI and decode JSON response."""
    sent: list[dict[str, Any]] = []
    done = False

    async def _receive() -> dict[str, Any]:
        nonlocal done
        if not done:
            done = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    scope = {"type": "http", "method": method, "path": path, "headers": headers or [], "client": ("127.0.0.1", 50000)}
    handled = asyncio.run(
        web_routes.handle_web_request(scope, _receive, _send, ROOT_DIR / "web", path, method, headers or [], raw_qs=raw_qs)
    )
    start = next((m for m in sent if m.get("type") == "http.response.start"), {})
    raw_out = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return handled, int(start.get("status", 0)), (json.loads(raw_out.decode("utf-8")) if raw_out else {})


def _encode_multipart(fields: list[tuple[str, str]], files: list[tuple[str, bytes, str]]) -> tuple[bytes, str]:
    """Encode multipart/form-data body and Content-Type header."""
    boundary = "----agyBoundary542"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8")
        for k, v in fields
    ]
    for fname, content, ctype in files:
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{fname}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
            + content
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_retired_and_zero_session_repo_upload_fallback(
    _isolate_v542_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify retired-only and zero-session projects fall back to 200 OK project_scratchpad."""
    brain_root = _isolate_v542_env["brain"]
    monkeypatch.setattr(uploads, "authorize_web_request", lambda *a, **kw: {"method": "recovery_password"})
    monkeypatch.setattr(retirement, "is_session_retired", lambda cid, *a, **kw: cid == "sess-ret-1")
    monkeypatch.setattr(
        session_tree,
        "build_project_session_tree",
        lambda **kw: {
            "projects": [
                {
                    "project_id": "proj-retired",
                    "project_name": "Retired App",
                    "slug": "retired-app",
                    "sessions": [{"conversation_id": "sess-ret-1", "status": "RETIRED", "is_retired": True, "last_updated_ts": 100.0}],
                },
                {
                    "project_id": "proj-greenfield",
                    "project_name": "Greenfield App",
                    "slug": "greenfield-app",
                    "sessions": [],
                },
            ]
        },
    )

    body_ret, ct_ret = _encode_multipart(
        [("target_mode", "session"), ("project_id", "proj-retired"), ("project_slug", "retired-app"), ("label", "ret1")],
        [("screen.png", b"\x89PNG\r\n\x1a\nretired", "image/png")],
    )
    handled_r, st_r, d_r = _asgi_call(
        "/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_ret.encode())], body=body_ret
    )
    assert (handled_r, st_r, d_r["ok"], d_r["target_mode"], d_r["fallback_reason"]) == (
        True, 200, True, "project_scratchpad", "all_sessions_retired"
    )
    batch_r = Path(d_r["batch_folder"])
    assert batch_r.parent == brain_root / ".projects" / "retired-app" / "scratch"
    assert batch_r.name.startswith("uploads_") and _mode(batch_r.parent) == 0o700 and _mode(batch_r) == 0o700
    saved_img = batch_r / d_r["files"][0]["saved_name"]
    index_p = Path(d_r["index_file"])
    assert _mode(saved_img) == 0o600 and _mode(index_p) == 0o600
    assert "## File Index" in index_p.read_text(encoding="utf-8")
    assert ".projects/retired-app/scratch/" in d_r["evaluation_prompt"] and "INDEX.md" in d_r["evaluation_prompt"]

    signed_url = d_r["files"][0]["signed_url"]
    assert signed_url.startswith("/web/media/") and "/project%3Aretired-app/scratch/" in signed_url
    exp_ts = int(signed_url.split("/web/media/", 1)[1].split("/", 1)[0])
    assert 604000 <= exp_ts - int(time.time()) <= 605000
    resolved_p, mime_b, m_st, _ = media_mod.verify_and_resolve_media(signed_url)
    assert (m_st, mime_b, resolved_p == saved_img.resolve()) == (200, b"image/png", True)

    body_zero, ct_zero = _encode_multipart(
        [("target_mode", "session"), ("project_id", "proj-greenfield"), ("project_slug", "greenfield-app"), ("label", "gf")],
        [("wire.png", b"\x89PNG\r\n\x1a\ngreen", "image/png")],
    )
    handled_z, st_z, d_z = _asgi_call(
        "/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_zero.encode())], body=body_zero
    )
    assert (handled_z, st_z, d_z["ok"], d_z["target_mode"], d_z["fallback_reason"]) == (
        True, 200, True, "project_scratchpad", "zero_sessions"
    )
    assert Path(d_z["batch_folder"]).parent == brain_root / ".projects" / "greenfield-app" / "scratch"


def test_project_scratchpad_api_captures_and_symlink_guards(
    _isolate_v542_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify scratchpad bucket/file APIs, media URL rewriting, capture counting, and symlink/traversal 403s."""
    brain_root = _isolate_v542_env["brain"]
    monkeypatch.setattr(bucket_api, "authorize_web_request", lambda *a, **kw: {"method": "recovery_password"})
    monkeypatch.setattr(session_tree, "build_project_session_tree", lambda **kw: {"projects": []})

    up_res = uploads.save_project_scratchpad_upload_batch(
        "pad-app",
        [
            ("diagram.png", b"\x89PNG\r\n\x1a\npad", "image/png"),
            ("notes.md", b"# Pad Notes\n\n![Diagram](01_diagram.png)\n", "text/markdown"),
        ],
        label="api",
        brain_dir=brain_root,
        project_id="proj-pad",
    )
    assert up_res["ok"] is True
    folder_name = up_res["folder_name"]

    h_b, st_b, d_b = _asgi_call("/api/workspace/scratchpad", "GET", raw_qs="project=pad-app")
    assert (h_b, st_b, d_b["ok"], d_b["project_slug"], d_b["scratchpad_captures"]) == (True, 200, True, "pad-app", 1)
    assert len(d_b["batches"]) == 1 and d_b["batches"][0]["folder_name"] == folder_name
    assert "/web/media/" in d_b["batches"][0]["signed_images"][0]["signed_url"]

    rel_note = f"scratch/{folder_name}/02_notes.md"
    h_f, st_f, d_f = _asgi_call("/api/workspace/scratchpad/file", "GET", raw_qs=f"project=pad-app&path={rel_note}")
    assert (h_f, st_f, d_f["ok"]) == (True, 200, True)
    assert "/web/media/" in d_f["content"] and "/project%3Apad-app/scratch/" in d_f["content"]

    for bad_qs in (
        "project=pad-app&path=../secret.txt",
        "project=pad-app&path=scratch/../secret.txt",
        "project=pad-app&path=.env",
        "project=../escape&path=INDEX.md",
    ):
        _, st_bad, d_bad = _asgi_call("/api/workspace/scratchpad/file", "GET", raw_qs=bad_qs)
        assert st_bad == 403 and d_bad["ok"] is False

    caps = bucket_api.get_project_captures_payload("pad-app")
    assert (caps["ok"], caps["scratchpad_captures"], caps["total_captures"]) == (True, 1, 1)

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "leak.md").write_text("secret", encoding="utf-8")
    (outside / "leak.png").write_bytes(b"\x89PNG\r\n\x1a\nleak")
    (Path(up_res["batch_folder"]) / "sym_note.md").symlink_to(outside / "leak.md")
    _, st_sym_file, _ = _asgi_call(
        "/api/workspace/scratchpad/file", "GET", raw_qs=f"project=pad-app&path=scratch/{folder_name}/sym_note.md"
    )
    assert st_sym_file == 403

    sym_img = Path(up_res["batch_folder"]) / "sym_img.png"
    sym_img.symlink_to(outside / "leak.png")
    sym_img_url = media_mod.sign_media_url("project:pad-app", f"scratch/{folder_name}/sym_img.png", relative=True)
    assert media_mod.verify_and_resolve_media(sym_img_url)[2] == 403

    sym_proj = brain_root / ".projects" / "sym-pad"
    sym_proj.mkdir(parents=True)
    (sym_proj / "scratch").symlink_to(outside)
    _, st_sym_dir, _ = _asgi_call("/api/workspace/scratchpad", "GET", raw_qs="project=sym-pad")
    assert st_sym_dir == 403
    sym_dir_url = media_mod.sign_media_url("project:sym-pad", "scratch/leak.png", relative=True)
    assert media_mod.verify_and_resolve_media(sym_dir_url)[2] == 403


def test_pricebook_rev3_helium_orchestrator_and_nano_banana(_isolate_v542_env: dict[str, Path]) -> None:
    """Verify PriceBook rev 3 strict schema, Helium rates/tiers, Orchestrator/Nano Banana mapping & 90/10 split."""
    ok, errs, info = catalog_validator.validate_catalog_files_strict(
        catalog_sync.REPO_CATALOG_PATH,
        catalog_sync.REPO_LEDGER_PATH,
        schemas_dir=catalog_sync.DATA_DIR / "schemas",
        require_jsonschema=True,
    )
    assert ok is True and errs == []
    assert (info["jsonschema_checked"], info["model_count"]) == (True, 9) and info["catalog_revision"] >= 3

    cat = model_pricing.load_model_catalog()
    assert cat["catalog_revision"] >= 3 and len(cat["models"]) == 9
    split = model_pricing.get_pool_target_split("ultra-20x")
    assert (split["google_target_pct"], split["partner_target_pct"], split["label"]) == (90.0, 10.0, "90/10")

    ep = model_pricing.resolve_rate_epoch("helium", "2026-12-18")
    assert (ep["input_micros"], ep["output_micros"], ep["cache_read_micros"]) == (1500000, 7500000, 75000)

    for ph, expected_tier in (
        ("MODEL_PLACEHOLDER_M556", "High"),
        ("MODEL_PLACEHOLDER_M557", "Medium"),
        ("MODEL_PLACEHOLDER_M558", "Low"),
        ("MODEL_PLACEHOLDER_M559", "XHigh"),
    ):
        assert model_pricing.classify_model_key_status(ph) == ("helium", True)
        vt = model_pricing.get_model_vendor_and_tier("helium", ph)
        assert (vt["model_key"], vt["tier_rank"], vt["effort"], vt["vendor_family"]) == (
            "helium", expected_tier, expected_tier, "Google"
        )

    assert model_pricing.classify_model_key_status("Orchestrator (Neon)") == ("neon", True)
    for carbon_alias in ("Orchestrator (Carbon)", "Orchestrator", "gemini-pro-orchestrator"):
        assert model_pricing.classify_model_key_status(carbon_alias) == ("carbon", True)

    assert model_pricing.classify_model_key_status("gemini-nano-banana-3") == ("nano_banana_3", True)
    assert model_pricing.classify_model_key_status("Nano Banana 3") == ("nano_banana_3", True)
    assert model_pricing.compute_step_cost_micros("nano_banana_3", "2026-12-18", 10_000, 50_000, 5_000) == 0

    unmapped_bucket: dict[str, dict[str, Any]] = {}
    for raw_id in (
        "MODEL_PLACEHOLDER_M556", "MODEL_PLACEHOLDER_M557", "MODEL_PLACEHOLDER_M558", "MODEL_PLACEHOLDER_M559",
        "gemini-helium", "Orchestrator (Neon)", "Orchestrator (Carbon)", "Orchestrator",
        "gemini-pro-orchestrator", "gemini-nano-banana-3", "Nano Banana 3",
    ):
        catalog_report.record_unmapped_model_hit(unmapped_bucket, raw_id, 500, "2026-12-18T12:00:00Z", "2026-12-18")
    assert unmapped_bucket == {}
    assert catalog_report.finalize_unmapped_models(unmapped_bucket) == []


def test_canonical_11_role_rollup_ro_and_model_workload(_isolate_v542_env: dict[str, Path]) -> None:
    """Verify 12->11 role alias resolution, rollup merges, RO sets, handoff validation & distinct hydrogen/helium."""
    assert len(role_aliases.CANONICAL_11_ROLES) == 12
    assert len(role_aliases.LEGACY_TO_CANONICAL) == 12
    expected_legacy = {
        "argon-architect": "lead-architect",
        "flash-scout": "repo-scout",
        "flash-auditor": "test-auditor",
        "flash-surgeon": "gemini-surgeon",
        "hydrogen-surgeon": "gemini-surgeon",
        "neon-surgeon": "gemini-specialist",
        "argon-surgeon": "gemini-specialist",
        "claude-specialist": "partner-specialist",
        "pool-failover": "partner-backup",
        "carbon-sentinel": "primary-sentinel",
        "argon-sentinel": "secondary-sentinel",
        "claude-sentinel": "partner-sentinel",
    }
    for legacy, canon in expected_legacy.items():
        assert role_aliases.resolve_canonical_role(legacy) == canon
        assert role_aliases.resolve_canonical_role(f"{legacy.upper()}.md") == canon
        assert handoff_templates.is_valid_target_agent_role(legacy) is True
    for canon in role_aliases.CANONICAL_11_ROLES:
        assert role_aliases.resolve_canonical_role(canon) == canon
        assert handoff_templates.is_valid_target_agent_role(canon) is True
    assert handoff_templates.is_valid_target_agent_role("main-agent") is True
    assert handoff_templates.is_valid_target_agent_role("nonexistent-role") is False

    for ro_role in (
        "lead-architect", "argon-architect", "repo-scout", "flash-scout",
        "test-auditor", "flash-auditor", "partner-backup", "pool-failover",
        "primary-sentinel", "carbon-sentinel", "secondary-sentinel", "argon-sentinel",
        "partner-sentinel", "claude-sentinel", "swarm-orchestrator",
    ):
        assert ro_role in stats_budget_views.READONLY_SUBAGENT_ROLES
    for rw_role in (
        "gemini-surgeon", "hydrogen-surgeon", "flash-surgeon",
        "gemini-specialist", "neon-surgeon", "argon-surgeon",
        "partner-specialist", "claude-specialist",
    ):
        assert rw_role not in stats_budget_views.READONLY_SUBAGENT_ROLES

    agg = stats_aggregator.init_agg_state()
    for role_name, steps, tokens, cost, mk in (
        ("hydrogen-surgeon", 12, 1200, 10_000, "hydrogen"),
        ("flash-surgeon", 8, 800, 5_000, "helium"),
        ("neon-surgeon", 15, 1500, 20_000, "neon"),
        ("argon-surgeon", 5, 500, 6_000, "carbon"),
    ):
        rec = stats_metrics.init_subagent_role_record(role_name)
        stats_metrics.fold_subagent_run_sample(rec, steps, tokens, cost, run_ts=100.0)
        agg["subagent_roles"][role_name] = rec
        agg["role_model_votes"][role_name] = {mk: steps}
        agg["s1_sub_steps"].setdefault(role_name, {})["2026-12-18T12"] = steps
        agg["s1_sub_toks"].setdefault(role_name, {})["2026-12-18T12"] = tokens
        agg["s1_sub_cost"].setdefault(role_name, {})["2026-12-18T12"] = cost
        agg["model_totals"][mk] += steps
        agg["model_tokens"][mk] += tokens
        agg["model_cost"][mk] += cost

    rows = stats_metrics.build_subagent_list_rows(
        agg, 1, 1.0, {"2026-12-18T12"}, True,
        resolve_model_fn=lambda *a, **kw: ("helium", False),
        short_labels={k: str(v.get("short_label") or k) for k, v in model_pricing.get_model_specs_map().items()},
        e_iso="2026-12-18", parent_model_map={}, main_mk="carbon", main_switch_date="2026-12-01", agent_target_map={},
    )
    by_role = {r["role"]: r for r in rows}
    assert set(by_role) == {"gemini-surgeon", "gemini-specialist"}
    assert (by_role["gemini-surgeon"]["runs"], by_role["gemini-surgeon"]["steps"]) == (2, 20)
    assert by_role["gemini-surgeon"]["legacy_aliases"] == ["flash-surgeon", "hydrogen-surgeon"]
    assert (by_role["gemini-specialist"]["runs"], by_role["gemini-specialist"]["steps"]) == (2, 20)
    assert by_role["gemini-specialist"]["legacy_aliases"] == ["argon-surgeon", "neon-surgeon"]

    comp_rows = stats_metrics.build_model_comparison_rows(
        agg,
        {"target_model_allocation": model_pricing.get_target_allocation_map("ultra-20x")},
        "2026-12-18", {"2026-12-18T12"}, True,
        canonical_keys=list(model_pricing.get_canonical_model_keys()),
        specs=model_pricing.get_model_specs_map(),
        short_labels={k: str(v.get("short_label") or k) for k, v in model_pricing.get_model_specs_map().items()},
    )
    comp_by_mk = {r["model_key"]: r for r in comp_rows}
    assert comp_by_mk["hydrogen"]["actual_calls"] == 12 and comp_by_mk["helium"]["actual_calls"] == 8


def test_wall_clock_checkin_chips_and_schema_budgets(
    _isolate_v542_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify DISPLAY_TZ wall-clock [3, 18]m check-in chips, inactive omission, and MCP byte budgets."""
    ny_tz = ZoneInfo("America/New_York")
    monkeypatch.setattr(telemetry_scanner, "get_display_tz", lambda: ny_tz)
    base_epoch = 1797649200.0  # 2026-12-18 22:00:00 EST (UTC-5)

    clk = reply_guidance.compute_checkin_target_clock(
        avg_step_seconds=60.0, remaining_steps=8, now_epoch=base_epoch, is_running=True, phase="in_flight"
    )
    assert (clk["wait_minutes"], clk["clock_label"]) == (8, "10:08 PM")

    clk_min = reply_guidance.compute_checkin_target_clock(
        avg_step_seconds=10.0, remaining_steps=1, now_epoch=base_epoch, is_running=True, phase="in_flight"
    )
    clk_max = reply_guidance.compute_checkin_target_clock(
        avg_step_seconds=120.0, remaining_steps=30, now_epoch=base_epoch, is_running=True, phase="in_flight"
    )
    assert clk_min["wait_minutes"] == 3 and clk_max["wait_minutes"] == 18

    for inactive in ("idle", "retired", "ready_to_run", "ready_to_ship"):
        omitted = reply_guidance.compute_checkin_target_clock(
            avg_step_seconds=60.0, remaining_steps=8, now_epoch=base_epoch, is_running=False, phase=inactive
        )
        assert omitted == {"wait_minutes": None, "clock_label": "", "target_iso": ""}

    suggested = retirement.build_suggested_actions(
        "in_flight", target="AGY Nexus MCP", conv_id="conv-542", is_running=True,
        avg_step_seconds=60.0, remaining_steps=8, now_epoch=base_epoch,
    )
    chip_label = suggested["options"][0]["label"]
    assert "try ~10:08 PM" in chip_label and len(chip_label) <= 36
    assert 'label="' + chip_label + '"' in suggested["followup_xml"]
    assert suggested["checkin_target_clock"]["clock_label"] == "10:08 PM"

    assert len(cfg.mcp.instructions.encode("utf-8")) <= 4200
    assert wire_schemas.NEXUS_TOOLS_LIST_MAX_BYTES <= 11500
    with TestClient(server.build_nexus_http_app(_TEST_MCP_SECRET), client=("127.0.0.1", 50001)) as client:
        r_tl = client.post(f"/{_TEST_MCP_SECRET}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r_tl.status_code == 200 and len(r_tl.content) <= wire_schemas.NEXUS_TOOLS_LIST_MAX_BYTES


def test_docs_hydration_wait_and_subagent_workload_spec() -> None:
    """Verify post-click Docs hydration wait, Subagent Workload scroll/role helpers, and 16-plate live spec."""
    class _StubCDP:
        def __init__(self, responses: list[Any]) -> None:
            self._responses, self.calls, self.scripts = list(responses), 0, []

        def eval_js(self, expr: str, timeout: float = 15.0) -> Any:
            self.scripts.append(expr)
            idx = min(self.calls, len(self._responses) - 1)
            self.calls += 1
            return self._responses[idx]

    assert visual_matrix_checks.wait_for_docs_hydration(_StubCDP([{"docs": True, "ready": False}]), {"wait_docs_hydration": False}, "1440x900") == []
    cdp_delay = _StubCDP([{"docs": True, "ready": False, "why": ["v9-docs-loading"]}, {"docs": True, "ready": False, "why": ["docs_rows_pending"]}, {"docs": True, "ready": True, "why": []}])
    assert visual_matrix_checks.wait_for_docs_hydration(cdp_delay, {"wait_docs_hydration": True, "docs_hydration_timeout_s": 0.5}, "390x844", poll_s=0.01, settle_s=0.0) == []
    assert cdp_delay.calls == 3

    fails = visual_matrix_checks.wait_for_docs_hydration(_StubCDP([{"docs": True, "ready": False, "why": ["v9-docs-loading"]}]), {"wait_docs_hydration": True, "docs_hydration_timeout_s": 0.05}, "1440x900", poll_s=0.01, settle_s=0.0)
    assert fails == [{"check": "unhydrated_docs", "viewport": "1440x900", "measured": "v9-docs-loading"}]

    cdp_sub = _StubCDP([{"ok": True, "scrollY": 640}, []])
    assert visual_matrix_live.prepare_post_hydration_entry(cdp_sub, {"expand_selector": "#v9SubCard .v9-sub-rollup-btn", "scroll_selector": "#v9SubCard"}, "1440x900", settle_s=0.0) == []
    assert "#v9SubCard" in cdp_sub.scripts[0]
    assert visual_matrix_live.check_subagent_workload_dom(_StubCDP([[]]), {"check_subagent_roles": True}, "390x844") == []

    spec = visual_matrix_live.build_v542_live_matrix_spec("http://127.0.0.1:8765/sec")
    assert [e["name"] for e in spec["entries"]] == ["home_analytics", "subagent_workload", "billing", "docs"]
    assert len(spec["entries"]) * len(spec["viewports"]) * len(spec["themes"]) == 16
    assert spec["entries"][1]["scroll_selector"] == "#v9SubCard" and spec["entries"][3]["wait_docs_hydration"] is True


def test_headless_docs_async_hydration(tmp_path: Path) -> None:
    """Verify headless Chrome waits past 450ms v9-docs-loading and audits Subagent Workload DOM."""
    try: binary = visual_matrix.discover_browser_binary()
    except visual_matrix.BrowserNotFoundError: return
    docs_html = (
        "<!doctype html><html><head><style>body{margin:0}.hidden{display:none}table{width:100%}</style></head><body>"
        "<div id='v9AuthOverlay' class='hidden'></div><main id='v9AppShell'>"
        "<button id='v9ProjectPickerBtn' data-projects-count='2'><span id='v9ProjectPickerText'>All Projects (2)</span></button>"
        "<button id='v9PoolJumpBtn'>Gemini 98% · Partner 100%</button>"
        "<table><tbody id='v9ModelTableBody'><tr><td>Gemini Helium</td></tr></tbody></table>"
        "<div id='v9HeatHost'><div class='v9-heat-cell'></div></div><button id='v9TabDocs' type='button'>Docs</button>"
        "<div class='v9-card'><div class='v9-table-scroll'><table><tbody id='v9SubagentTableBody'>"
        "<tr data-solo-sub='gemini-surgeon'><td data-col='role'><span class='v9-cell-main'>gemini-surgeon</span></td></tr></tbody></table></div></div>"
        "<section id='v9DocsView' class='hidden'><div id='v9DocsHomeRollup'><div class='v9-docs-loading'>Loading project docs &amp; captures...</div></div>"
        "<div id='v9WsWorkbench' class='hidden'><div id='v9DocContent'></div></div></section></main>"
        "<script>window.AgyV9={state:{demoMode:false,bundle:{project_hierarchy:{active_projects_count:2},model_usage_vs_target:[{id:'helium'}],heatmap_series:[{date:'2026-12-18'}]}}};"
        "document.getElementById('v9TabDocs').addEventListener('click',()=>{document.getElementById('v9DocsView').classList.remove('hidden');"
        "setTimeout(()=>{document.getElementById('v9DocsHomeRollup').innerHTML='<div class=\"v9-proj-list\"><button class=\"v9-proj-row\">AGY Nexus MCP</button></div>';},450);});</script></body></html>"
    )
    (page := tmp_path / "docs_async_hydration.html").write_text(docs_html, encoding="utf-8")
    with visual_matrix.HeadlessBrowser(binary) as cdp:
        res = visual_matrix._render_case(cdp, {"entry": {"actions": [{"type": "click", "selector": "#v9TabDocs"}], "wait_docs_hydration": True, "check_studio_hydration": True, "check_subagent_roles": True, "docs_hydration_timeout_s": 4.0}, "theme": "light", "vp": (1440, 900), "url": page.as_uri()}, {"deadbolt_auth": True, "theme_query_param": False})
        assert res["failures"] == [] and res["ok"] is True
        cdp.eval_js("document.getElementById('v9SubagentTableBody').innerHTML='<tr><td>argon-surgeon (retired)</td></tr>';")
        bad = visual_matrix_live.check_subagent_workload_dom(cdp, {"check_subagent_roles": True}, "1440x900")
        assert bad and bad[0]["check"] == "legacy_chemical_role" and "argon-surgeon" in bad[0]["measured"]

