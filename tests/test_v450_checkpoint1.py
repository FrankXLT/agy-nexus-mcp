"""tests/test_v450_checkpoint1.py — Comprehensive v4.5.0 Checkpoint 1 Unit & Integration Suite."""
from __future__ import annotations

import ast
import gzip
import hashlib
import io
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
for p in (REPO_ROOT / "src", REPO_ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import agy_nexus.config as cfg  # noqa: E402
from agy_nexus import (  # noqa: E402
    code_health, cost_ledger, error_telemetry, model_pricing, quota_history,
    release_poller, stats, stats_aggregator, stats_recent, stream_drops,
    telemetry_scanner, usage_calibrator, web_boot, web_routes,
)
from agy_nexus.telemetry_scanner import DISPLAY_TZ  # noqa: E402


class _FakeHTTPResp:
    """Minimal urllib HTTP response context manager for release_poller tests."""

    def __init__(self, status: int, body_obj: Any = None, headers: dict[str, str] | None = None) -> None:
        self.status, self.headers = status, headers or {}
        self._raw = json.dumps(body_obj).encode("utf-8") if body_obj is not None else b""

    def read(self, n: int = -1) -> bytes: return self._raw if n < 0 else self._raw[:n]
    def __enter__(self) -> "_FakeHTTPResp": return self
    def __exit__(self, *args: Any) -> bool: return False


def _setup_isolated_web_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Point config, web_routes, and code_health globals to temporary isolated directories."""
    data_dir, cfg_dir = tmp_path / "data", tmp_path / "cfg"
    brain_dir, bg_dir, db_file = data_dir / "brain", data_dir / "sidecar_data" / "ag-bridge-bg", data_dir / "missing.vscdb"
    for d in (data_dir, brain_dir, bg_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)
    raw_pass = "checkpoint one obsidian key"
    pass_hash = hashlib.sha256(re.sub(r"[^a-z0-9]", "", raw_pass.lower()).encode("utf-8")).hexdigest()
    for mod in (cfg, web_routes):
        for attr, val in (("AGY_DATA_DIR", data_dir), ("AGY_BRAIN_DIR", brain_dir), ("AGY_BG_DIR", bg_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_DB_FILE", db_file)):
            monkeypatch.setattr(mod, attr, val)
    monkeypatch.setattr(cfg, "PASS_HASH", pass_hash)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", raw_pass)
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    monkeypatch.setattr(code_health, "AGY_BG_DIR", bg_dir)
    web_routes.clear_web_stats_cache()
    return {"data_dir": data_dir, "brain_dir": brain_dir, "bg_dir": bg_dir, "cfg_dir": cfg_dir, "pass": raw_pass}


async def _call_asgi(
    path: str, *, method: str = "GET", headers: list[tuple[bytes, bytes]] | None = None,
    body: bytes = b"", raw_qs: str = "", web_dir: Path | None = None,
    client: tuple[str, int] | None = ("127.0.0.1", 50000),
) -> tuple[bool, int, dict[str, str], bytes]:
    """Invoke web_routes.handle_web_request via an in-memory ASGI scope."""
    scope: dict[str, Any] = {"type": "http", "method": method, "path": path, "headers": headers or []}
    if client is not None:
        scope["client"] = client
    sent, sent_req = [], False

    async def receive() -> dict[str, Any]:
        nonlocal sent_req
        if sent_req:
            return {"type": "http.disconnect"}
        sent_req = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    handled = await web_routes.handle_web_request(scope, receive, send, web_dir or (REPO_ROOT / "web"), path.rstrip("/"), method, headers or [], raw_qs=raw_qs)
    if not sent:
        return handled, 0, {}, b""
    start = next(m for m in sent if m["type"] == "http.response.start")
    return handled, int(start["status"]), {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


def _seed_boot_files(data_dir: Path, bg_dir: Path) -> None:
    """Write minimal realistic local cache/snapshot files for fast boot summary tests."""
    today_s = datetime.now(DISPLAY_TZ).date().strftime("%Y-%m-%d")
    now_ep = time.time()
    (data_dir / "antigravity_state.pbtxt").write_text("last_selected_agent_model: MODEL_PLACEHOLDER_M427\n", encoding="utf-8")
    (bg_dir / "nexus_stats_cache.json").write_text(json.dumps({"cache_version": telemetry_scanner.CACHE_VERSION, "conversations": {"cid-boot-1": {"day_steps": {today_s: 42}, "day_tokens": {today_s: 125_000}, "day_cost_micros": {today_s: 340_000}}}}), encoding="utf-8")
    (bg_dir / "error_scan_cache.json").write_text(json.dumps({"cache_version": error_telemetry.CACHE_VERSION, "conversations": {"cid-boot-1": {"mtime": now_ep, "size": 100, "events": [{"ts": now_ep - 60, "category": "timeout_stream_drop"}, {"ts": now_ep - 30, "category": "canceled_interrupted"}]}}}), encoding="utf-8")
    rt_5h = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ep + 10800))
    rt_7d = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ep + 432000))
    (bg_dir / "live_quota_snapshot.json").write_text(json.dumps({
        "schema_version": 1, "ls_alive": True, "captured_epoch": now_ep - 5,
        "pools": {
            "google": {"bucket_5h": {"remaining_pct": 88.0, "reset_time": rt_5h, "has_active_reset": True}, "bucket_weekly": {"remaining_pct": 72.0, "reset_time": rt_7d, "has_active_reset": True}},
            "claude": {"bucket_5h": {"remaining_pct": 100.0, "reset_time": "", "has_active_reset": False}, "bucket_weekly": {"remaining_pct": 91.0, "reset_time": rt_7d, "has_active_reset": True}},
        },
    }), encoding="utf-8")
    (bg_dir / "github_release_cache.json").write_text(json.dumps({
        "ok": True, "remote_version": "v99.0.0", "latest_tag": "v99.0.0", "checked_at": now_ep - 60, "status": "ok",
        "source": "github_release", "release_notes": "Boot release note summary", "notes_source": "github_release",
        "contributors": [{"login": "octocat", "contributions": 10, "avatar_url": ""}], "etag": '"boot-etag"',
    }), encoding="utf-8")


@pytest.mark.asyncio
async def test_v450_boot_summary_gzip_and_static_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Deadbolt fail-closed auth, <250ms/<8KB gzipped boot summary, and static ETag/no-store rules."""
    env = _setup_isolated_web_env(tmp_path, monkeypatch)
    _seed_boot_files(env["data_dir"], env["bg_dir"])

    for ep in ("/web/api/stats/summary", "/web/api/boot", "/web/api/quota/pacer", "/web/api/quota/bins", "/web/api/release/metadata"):
        handled, st, _, _ = await _call_asgi(ep)
        assert handled and st in (401, 403), f"{ep} should fail closed, got {st}"

    auth_hdrs = [(b"x-nexus-passphrase", env["pass"].encode("utf-8")), (b"accept-encoding", b"gzip")]
    handled_unapp, st_unapp, _, raw_unapp = await _call_asgi("/web/api/stats/summary", headers=auth_hdrs, client=("198.51.100.42", 50000))
    assert handled_unapp and st_unapp == 403 and json.loads(raw_unapp.decode("utf-8")).get("code") == "RECOVERY_IP_NOT_ALLOWED"
    for ep in ("/web/api/stats/summary", "/web/api/boot"):
        t0 = time.monotonic()
        handled, st, hdrs, raw_body = await _call_asgi(ep, headers=auth_hdrs)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        assert handled and st == 200 and elapsed_ms < 250.0, f"{ep} took {elapsed_ms:.1f}ms"
        assert hdrs.get("content-encoding") == "gzip" and "accept-encoding" in hdrs.get("vary", "").lower()
        plain = gzip.decompress(raw_body)
        assert len(plain) < 8192
        data = json.loads(plain.decode("utf-8"))
        assert isinstance(data.get("top_tiles"), list) and len(data["top_tiles"]) == 4
        assert data.get("kpis_summary", {}).get("window_steps") == 42
        am = data.get("active_model") or {}
        assert {"vendor_family", "tier_rank", "sunset"} <= set(am)
        assert am["vendor_family"] == "Google" and am["tier_rank"] == "Flagship" and am["sunset"] is False
        assert data.get("update_available") is True and isinstance(data.get("quota_summary"), dict)
        assert data.get("error_summary", {}).get("timeout_stream_drop") == 1

    for ep in ("/web/api/quota/pacer", "/web/api/quota/bins", "/web/api/release/metadata"):
        handled, st, _, raw_body = await _call_asgi(ep, headers=auth_hdrs)
        assert handled and st == 200 and json.loads(gzip.decompress(raw_body).decode("utf-8")).get("ok") is True

    for asset_path in ("/web/gallery_page.css", "/web/v9/v9_app.js"):
        handled, st, hdrs, _ = await _call_asgi(asset_path, raw_qs="v=4.9.3", headers=[(b"accept-encoding", b"gzip")])
        assert handled and st == 200
        etag = hdrs.get("etag", "")
        assert etag.startswith('"') and etag.endswith('"') and not etag.startswith("W/")
        assert hdrs.get("cache-control", "").startswith("public, max-age=86400")
        assert hdrs.get("content-encoding") == "gzip" and "accept-encoding" in hdrs.get("vary", "").lower()
        _, st304, _, body304 = await _call_asgi(asset_path, raw_qs="v=4.9.3", headers=[(b"if-none-match", etag.encode("ascii"))])
        assert st304 == 304 and body304 == b""

    for html_ep in ("/web", "/web/v9"):
        _, st_h, hdr_h, _ = await _call_asgi(html_ep, headers=[(b"if-none-match", b"*")])
        assert st_h == 200 and hdr_h.get("cache-control", "").startswith("no-store")
    _, st_sw, hdr_sw, _ = await _call_asgi("/web/sw.js", headers=[(b"if-none-match", b"*")])
    assert st_sw == 200 and hdr_sw.get("cache-control", "").startswith("no-store") and hdr_sw.get("service-worker-allowed") == "/"


def test_v450_error_traps_canceled_bucket_and_four_hop_drops(tmp_path: Path) -> None:
    """Verify v2 cache re-index, Traps 1-3, canceled_interrupted bucket, 4 hops, and prefix-waste forensics."""
    assert error_telemetry.CACHE_VERSION == 2
    brain_dir, bg_dir = tmp_path / "brain", tmp_path / "bg"
    brain_dir.mkdir(parents=True, exist_ok=True); bg_dir.mkdir(parents=True, exist_ok=True)
    now_loc = datetime.now(DISPLAY_TZ)
    now_ep, iso_now = now_loc.timestamp(), now_loc.isoformat()

    (bg_dir / "error_scan_cache.json").write_text(json.dumps({"cache_version": 1, "conversations": {"stale-v1-cid": {"mtime": 1.0, "size": 1, "events": [{"ts": now_ep, "category": "timeout_stream_drop"}]}}}), encoding="utf-8")

    cid_traps = "cid-traps-01"
    log_dir = brain_dir / cid_traps / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    steps = [
        {"step_index": 1, "type": "RUN_COMMAND", "status": "ERROR", "error": "command exited 1", "created_at": iso_now},
        {"step_index": 2, "type": "REPLACE_FILE_CONTENT", "status": "ERROR", "error": "target not found", "created_at": iso_now},
        {"step_index": 3, "type": "PLANNER_RESPONSE", "status": "DONE", "content": "Note: maximum context length exceeded earlier.", "created_at": iso_now},
        {"step_index": 4, "type": "SYSTEM_MESSAGE", "status": "STOPPED", "content": "Send Immediately", "created_at": iso_now},
        {"step_index": 5, "type": "PLANNER_RESPONSE", "status": "ABORTED", "content": "User clicked Stop", "created_at": iso_now},
        {"step_index": 6, "type": "ERROR_MESSAGE", "status": "DONE", "error": "The stream was interrupted unexpectedly.", "prompt_tokens": 4200, "output_tokens": 35, "elapsed_sec": 14.5, "created_at": iso_now},
    ]
    (log_dir / "transcript.jsonl").write_text("\n".join(json.dumps(s) for s in steps) + "\n", encoding="utf-8")
    assert error_telemetry.classify_error_category("", "weird custom syntax error") != "timeout_stream_drop"

    db_path = tmp_path / "conv.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT, step_count INTEGER, last_modified_time TEXT, workspace_uris TEXT, status TEXT, parent_conversation_id TEXT, killed INTEGER)")
    conn.executemany("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [("cid-sql-killed", "Killed Run", 5, iso_now, "[]", "IDLE", "", 1), ("cid-sql-abort", "Abort Run", 3, iso_now, "[]", "ABORT", "", 0)])
    conn.commit(); conn.close()
    db_convs = stats_aggregator.load_db_conversations(db_path)

    err_sum = error_telemetry.build_error_summary(brain_dir=brain_dir, db_convs=db_convs, quota_info=None, bg_dir=bg_dir, start_d=now_loc.date(), end_d=now_loc.date(), now_loc=now_loc, total_calls=20)
    cat_counts = {c["key"]: c["count"] for c in err_sum["by_category"]}
    assert err_sum["total_errors"] == 1 and cat_counts["timeout_stream_drop"] == 1 and cat_counts["context_token_limit"] == 0
    canc = err_sum["canceled_interrupted"]
    assert canc["tool_failures"] == 2 and canc["stop_or_abort"] == 4 and canc["total"] == 6

    reindexed = json.loads((bg_dir / "error_scan_cache.json").read_text(encoding="utf-8"))
    assert reindexed["cache_version"] == 2 and "stale-v1-cid" not in reindexed["conversations"]

    assert stream_drops.classify_stream_drop_hop("ECONNREFUSED 127.0.0.1:41234 language_server died") == "ls_or_container_restart"
    assert stream_drops.classify_stream_drop_hop("upstream request timed out", elapsed_sec=65.0) == "idle_stream_cliff_30_120s"
    assert stream_drops.classify_stream_drop_hop("The stream was interrupted unexpectedly.") == "provider_stream_reset"
    assert stream_drops.classify_stream_drop_hop("run timed out", source="agy_launcher", elapsed_sec=240.0) == "headless_launcher_cap_240s"

    w_zero = stream_drops.classify_drop_waste(prompt_tokens=8000, output_tokens=0, partial_chars=0)
    w_mid = stream_drops.classify_drop_waste(prompt_tokens=8000, output_tokens=12, partial_chars=0)
    assert w_zero["waste_class"] == "zero_waste_pre_token" and w_zero["wasted_prompt_tokens"] == 0
    assert w_mid["waste_class"] == "mid_stream_prefix_waste" and w_mid["wasted_prompt_tokens"] == 8000

    recent = err_sum["stream_drops"]["recent_drops"]
    assert len(recent) == 1 and recent[0]["conv_id"] == cid_traps and recent[0]["step_index"] == 6
    assert recent[0]["hop"] == "provider_stream_reset" and recent[0]["waste_class"] == "mid_stream_prefix_waste"


def test_v450_single_pass_rework_counters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify CACHE_VERSION==12 single-pass 6 rework counters and propagation to bundle & calibrator."""
    assert telemetry_scanner.CACHE_VERSION == 12
    data_dir, brain_dir, cfg_dir, bg_dir = tmp_path / "data", tmp_path / "brain", tmp_path / "cfg", tmp_path / "bg"
    for d in (data_dir, brain_dir, cfg_dir, bg_dir):
        d.mkdir(parents=True, exist_ok=True)
    now_loc = datetime.now(DISPLAY_TZ).replace(minute=10, second=0, microsecond=0)
    iso_t, cid = now_loc.isoformat(), "cid-rework-01"
    log_dir = brain_dir / cid / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        {"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "MODEL_PLACEHOLDER_M427", "created_at": iso_t, "tool_calls": [{"name": "view_file", "arguments": {"AbsolutePath": "/repo/foo.py"}, "bytes": 1500}]},
        {"step_index": 2, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "MODEL_PLACEHOLDER_M427", "created_at": iso_t, "tool_calls": [
            {"name": "replace_file_content", "arguments": {"TargetFile": "/repo/foo.py", "TargetContent": "a = 1", "ReplacementContent": "a = 2\nb = 3"}},
            {"name": "write_to_file", "arguments": {"TargetFile": "/repo/bar.py", "CodeContent": "x = 1\ny = 2\nz = 3"}},
        ]},
        {"step_index": 3, "type": "RUN_COMMAND", "status": "ERROR", "error": "pytest failed", "created_at": iso_t, "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "pytest"}}]},
        {"step_index": 4, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "MODEL_PLACEHOLDER_M427", "created_at": iso_t, "tool_calls": [{"name": "replace_file_content", "arguments": {"TargetFile": "/repo/foo.py", "TargetContent": "a = 2", "ReplacementContent": "a = 4"}}]},
    ]
    (log_dir / "transcript.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    rw = telemetry_scanner.scan_transcript_stats(brain_dir, bg_dir=bg_dir)[cid]["rework_counters"]
    assert rw == {"edit_ops": 3, "unique_files_edited": 2, "rework_loops": 1, "read_bytes": 1500, "failed_tool_steps": 1, "gross_edited_lines": 6}

    fake_tree = {"projects": [{"project_id": "ws:repo", "project_name": "Repo", "workspaces": ["/repo"], "sessions": [{"conversation_id": cid, "project_id": "ws:repo", "project_name": "Repo", "workspace_path": "/repo", "title": "Rework Test", "step_count": 4, "status": "DONE", "last_updated_ts": now_loc.timestamp()}]}], "routing_telemetry": {}, "backup_321": {}}
    monkeypatch.setattr("agy_nexus.session_tree.build_project_session_tree", lambda **_: fake_tree)
    monkeypatch.setattr(stats, "load_db_conversations", lambda *_: {cid: {"project_id": "ws:repo", "workspace": "/repo", "title": "Rework Test", "step_count": 4, "is_subagent": False}})
    monkeypatch.setattr(stats, "get_live_quota_and_pool_status", lambda *a, **k: {"active_tier_profile": "ultra-20x", "active_mainchat_model": {"model_key": "carbon", "state_updated_date": now_loc.date().isoformat()}, "pools": {}, "live_quota": {"ls_alive": False}})

    bundle = stats.build_nexus_stats_bundle(data_dir=data_dir, brain_dir=brain_dir, db_file=tmp_path / "none.db", config_dir=cfg_dir, bg_dir=bg_dir, period="current_month", include_ascii=False)
    bsum = bundle["rework_summary"]
    assert bsum["edit_ops"] == 3 and bsum["unique_files_edited"] == 2 and bsum["rework_loops"] >= 1
    assert bsum["read_bytes"] == 1500 and bsum["failed_tool_steps"] == 1 and bsum["gross_edited_lines"] == 6
    assert bsum["sessions_with_edits"] == 1 and bsum["rework_rate_pct"] > 0.0

    b_favg = bundle["usage_calibrator"]["fleet_session_averages"]
    assert b_favg["edit_ops"] == 3 and b_favg["rework_loops"] >= 1 and b_favg["rework_summary"]["unique_files_edited"] == 2
    favg = usage_calibrator.build_usage_calibrator_summary(data_dir=data_dir, config_dir=cfg_dir, bg_dir=bg_dir, stats_bundle=bundle, record_snapshot=False, emit_relay_notices=False)["fleet_session_averages"]
    for k, val in rw.items():
        assert favg[k] == val and favg["rework_summary"][k] == val


def test_v450_pool_split_headless_dec1_pricing_and_agent_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify headless job-*.json overrides Partner mainchat, repo agents beat stale global agents, and Dec 1 Carbon pricing."""
    data_dir, brain_dir, cfg_dir, bg_dir = tmp_path / "data", tmp_path / "brain", tmp_path / "cfg", tmp_path / "bg"
    for d in (data_dir, brain_dir, cfg_dir / "agents", bg_dir):
        d.mkdir(parents=True, exist_ok=True)
    (data_dir / "antigravity_state.pbtxt").write_text("last_selected_agent_model: MODEL_PLACEHOLDER_M404\n", encoding="utf-8")

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return datetime(2026, 12, 1, 12, 0, 0, tzinfo=tz or DISPLAY_TZ)

    monkeypatch.setattr(stats, "datetime", _FrozenDatetime)
    t_dec1 = datetime(2026, 12, 1, 10, 30, 0, tzinfo=DISPLAY_TZ).isoformat()
    cids = ("cid-headless-flash", "cid-headless-pro")
    for cid, jm in zip(cids, ("flash", "pro")):
        log_dir = brain_dir / cid / ".system_generated" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / "transcript.jsonl").write_text(json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": t_dec1, "input_tokens": 1000, "cache_read_tokens": 0, "output_tokens": 500}) + "\n", encoding="utf-8")
        (bg_dir / f"job-{cid}.json").write_text(json.dumps({"conversation_id": cid, "model": jm}), encoding="utf-8")

    (cfg_dir / "agents" / "flash-scout.md").write_text("---\nname: flash-scout\nmodel: flash\ntargetModel: \"Gemini 3.8 Flash\"\n---\n", encoding="utf-8")
    assert stats_aggregator.load_agent_target_map(cfg_dir)["flash-scout"] == "hydrogen"
    assert stats_aggregator.load_agent_role_specs(cfg_dir)["flash-scout"]["intended_model_key"] == "hydrogen"

    fake_tree = {"projects": [{"project_id": "ws:hl", "project_name": "Headless", "workspaces": ["/hl"], "sessions": [{"conversation_id": c, "project_id": "ws:hl", "project_name": "Headless", "workspace_path": "/hl", "title": c, "step_count": 1, "status": "DONE", "last_updated_ts": datetime(2026, 12, 1, 10, 30, tzinfo=DISPLAY_TZ).timestamp()} for c in cids]}], "routing_telemetry": {}, "backup_321": {}}
    monkeypatch.setattr("agy_nexus.session_tree.build_project_session_tree", lambda **_: fake_tree)
    monkeypatch.setattr(stats, "load_db_conversations", lambda *_: {c: {"project_id": "ws:hl", "workspace": "/hl", "title": c, "step_count": 1, "is_subagent": False} for c in cids})
    monkeypatch.setattr(stats, "get_live_quota_and_pool_status", lambda *a, **k: {"active_tier_profile": "ultra-20x", "active_mainchat_model": telemetry_scanner.get_active_mainchat_model(data_dir), "pools": {}, "live_quota": {"ls_alive": False}})

    bundle = stats.build_nexus_stats_bundle(data_dir=data_dir, brain_dir=brain_dir, db_file=tmp_path / "none.db", config_dir=cfg_dir, bg_dir=bg_dir, period="current_month", include_ascii=False)
    psr = bundle["pool_split_recent"]["5h"]["steps"]
    assert psr["google_pct"] == 100.0 and psr["partner_pct"] == 0.0
    by_mk = {r["model_key"]: r for r in bundle["model_usage_vs_target"]}
    assert "flash_3_8" not in by_mk and by_mk["claude_sonnet_5_5"]["actual_calls"] == 0
    assert by_mk["hydrogen"]["last_5h"]["steps"] == 1 and by_mk["carbon"]["last_5h"]["steps"] == 1

    ep_nov, ep_dec = model_pricing.resolve_rate_epoch("carbon", "2026-11-30"), model_pricing.resolve_rate_epoch("carbon", "2026-12-01")
    assert (ep_nov["input_micros"], ep_nov["output_micros"]) == (2_000_000, 10_000_000)
    assert (ep_dec["input_micros"], ep_dec["output_micros"]) == (4_000_000, 20_000_000)
    assert model_pricing.compute_step_cost_micros("carbon", "2026-11-30", 1_000_000, 0, 1_000_000) == 12_000_000
    assert model_pricing.compute_step_cost_micros("carbon", "2026-12-01", 1_000_000, 0, 1_000_000) == 24_000_000

    entry = cost_ledger.build_conv_ledger_entry("cid-price", {
        "day_models": {"2026-11-30": {"carbon": 1}, "2026-12-01": {"carbon": 1}},
        "day_model_tokens": {"2026-11-30": {"carbon": 2_000_000}, "2026-12-01": {"carbon": 2_000_000}},
        "day_model_token_splits": {"2026-11-30": {"carbon": [1_000_000, 0, 1_000_000]}, "2026-12-01": {"carbon": [1_000_000, 0, 1_000_000]}},
    }, bg_dir=bg_dir)
    assert entry["by_date_model"]["2026-11-30"]["carbon"]["cost_usd_micros"] == 12_000_000
    assert entry["by_date_model"]["2026-12-01"]["carbon"]["cost_usd_micros"] == 24_000_000


def test_v450_quota_history_35d_early_refill_pacer_bins_and_showcase_exclusion(tmp_path: Path) -> None:
    """Verify 0600 400d persistence/pruning, early-refill boundary & masking, standby/cold-start, pacer/bins, and showcase exclusion."""
    import build_github_showcase  # noqa: E402

    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True, exist_ok=True)
    t0, rt0 = 1_764_500_000.0, 1_764_500_000.0 + 5 * 3600.0

    def _snap(obs_ts: float, g5: float, g5_rt: float | None, *, g5_has_reset: bool = True, p5: float = 100.0, p5_has_reset: bool = False) -> dict[str, Any]:
        return {
            "ls_alive": True, "captured_epoch": obs_ts,
            "pools": {
                "google": {"bucket_5h": {"remaining_pct": g5, "reset_epoch": g5_rt, "has_active_reset": g5_has_reset}, "bucket_weekly": {"remaining_pct": 85.0, "reset_epoch": obs_ts + 400_000.0, "has_active_reset": True}},
                "claude": {"bucket_5h": {"remaining_pct": p5, "reset_epoch": (obs_ts + 18000.0) if p5_has_reset else None, "has_active_reset": p5_has_reset}, "bucket_weekly": {"remaining_pct": 90.0, "reset_epoch": obs_ts + 400_000.0, "has_active_reset": True}},
            },
        }

    quota_history.record_quota_history_snapshot(_snap(t0 + 1800.0, 92.0, rt0), bg_dir, now_ts=t0 + 1800.0)
    quota_history.record_quota_history_snapshot(_snap(t0 + 5400.0, 74.0, rt0), bg_dir, now_ts=t0 + 5400.0)
    hist_path = bg_dir / quota_history.QUOTA_HISTORY_FILENAME
    assert hist_path.name == "quota_history_400d.json"
    assert hist_path.is_file() and (hist_path.stat().st_mode & 0o777) == 0o600

    jitter = quota_history.detect_bucket_boundary({"remaining_pct": 74.0, "reset_epoch": rt0, "has_active_reset": True}, 75.5, rt0 + 600.0, now_ts=t0 + 6000.0)
    assert jitter["boundary"] is False and jitter["early_refill"] is False
    assert quota_history.detect_bucket_boundary({"remaining_pct": 74.0, "reset_epoch": rt0, "has_active_reset": True}, 76.5, rt0, now_ts=t0 + 7200.0)["early_refill"] is True
    assert quota_history.detect_bucket_boundary({"remaining_pct": 74.0, "reset_epoch": rt0, "has_active_reset": True}, 75.0, rt0 + 950.0, now_ts=t0 + 7200.0)["early_refill"] is True

    res_er = quota_history.record_quota_history_snapshot(_snap(t0 + 9000.0, 95.0, rt0 + 950.0), bg_dir, now_ts=t0 + 9000.0)
    assert res_er["boundaries_triggered"] >= 1 and res_er["early_refills_detected"] >= 1
    pacer_er = quota_history.build_pacer_response(bg_dir, now_ts=t0 + 9000.0)
    g5_er = pacer_er["buckets"]["google_5h"]
    assert g5_er["cycle_state"] == "COLD_START" and g5_er["early_refill_detected"] is True
    assert g5_er["backfilled"] is False and g5_er["active_pace_pct_per_day"] is None

    doc = json.loads(hist_path.read_text(encoding="utf-8"))
    t_401d, t_36d = t0 - 401 * 86400.0, t0 - 36 * 86400.0
    doc["buckets"]["google_5h"]["closed_cycles"].insert(0, {
        "cycle_id": "ancient-401d", "started_ts": t_401d, "close_ts": t_401d + 18000.0,
        "started_at": quota_history._iso_utc(t_401d), "closed_at": quota_history._iso_utc(t_401d + 18000.0),
        "closed_reason": "natural_reset", "early_refill": False, "closed_elapsed_hours": 5.0, "closed_elapsed_pct": 100.0,
        "active_pace_pct_per_day": 50.0,
        "points": [{"elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0}, {"elapsed_hours": 5.0, "elapsed_pct": 100.0, "remaining_pct": 90.0}],
    })
    doc["buckets"]["google_5h"]["closed_cycles"].insert(1, {
        "cycle_id": "qtr-36d", "started_ts": t_36d, "close_ts": t_36d + 18000.0,
        "started_at": quota_history._iso_utc(t_36d), "closed_at": quota_history._iso_utc(t_36d + 18000.0),
        "closed_reason": "natural_reset", "early_refill": False, "closed_elapsed_hours": 5.0, "closed_elapsed_pct": 100.0,
        "active_pace_pct_per_day": 120.0,
        "points": [{"elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0}, {"elapsed_hours": 5.0, "elapsed_pct": 100.0, "remaining_pct": 75.0}],
    })
    hist_path.write_text(json.dumps(doc), encoding="utf-8")
    quota_history.record_quota_history_snapshot(_snap(t0 + 9300.0, 90.0, rt0 + 950.0), bg_dir, now_ts=t0 + 9300.0)
    persisted_ids = [c["cycle_id"] for c in json.loads(hist_path.read_text(encoding="utf-8"))["buckets"]["google_5h"]["closed_cycles"]]
    assert "ancient-401d" not in persisted_ids and "qtr-36d" in persisted_ids

    pacer = quota_history.build_pacer_response(bg_dir, now_ts=t0 + 9300.0)
    g5_p = pacer["buckets"]["google_5h"]
    assert len(g5_p["closed_cycles"]) == 1
    assert all(c["cycle_id"] not in ("ancient-401d", "qtr-36d") for c in g5_p["closed_cycles"])
    closed_c = g5_p["closed_cycles"][0]
    assert closed_c["early_refill"] is True and closed_c["closed_elapsed_hours"] == 2.5
    assert all(pt["elapsed_hours"] <= closed_c["closed_elapsed_hours"] + 1e-6 for pt in closed_c["active_curve"])
    assert closed_c["active_pace_pct_per_day"] is not None and closed_c["active_pace_pct_per_day"] > 100.0
    assert pacer["buckets"]["claude_5h"]["cycle_state"] == "STANDBY" and pacer["buckets"]["claude_5h"]["active_pace_pct_per_day"] is None
    gw_p = pacer["buckets"]["google_weekly"]
    assert gw_p["cycle_state"] == "ACTIVE" and gw_p["backfilled"] is True
    assert gw_p["active_pace_pct_per_day"] is not None and gw_p["active_pace_pct_per_day"] > 0

    pacer_qtr = quota_history.build_pacer_response(bg_dir, now_ts=t0 + 9300.0, timeframe="quarter", horizon_mode="to_date")
    qtr_g5 = pacer_qtr["buckets"]["google_5h"]
    qtr_ids = [c["cycle_id"] for c in qtr_g5["closed_cycles"]]
    assert "qtr-36d" in qtr_ids and "ancient-401d" not in qtr_ids
    assert qtr_g5["period_avg_pace_pct_per_day"] is not None and qtr_g5["period_avg_pace_pct_per_day"] != g5_p["period_avg_pace_pct_per_day"]

    g5_bins = quota_history.build_quota_bins_response(bg_dir, now_ts=t0 + 9300.0)["pools"]["google"]["5h"]["bins"]
    populated = [b for b in g5_bins if b["sample_count"] > 0]
    assert len(g5_bins) == 10 and populated and all(b["min_remaining_pct"] <= b["avg_remaining_pct"] <= b["max_remaining_pct"] for b in populated)

    demo_q = build_github_showcase.sanitize_demo_quota_and_pools({
        "active_tier_profile": "ultra-20x",
        "pools": {"google": {"bucket_5h": {"used_pct": 12.0}}, "claude": {"bucket_5h": {"used_pct": 0.0}}},
        "pacer_summary": pacer,
        "quota_history_35d": {"buckets": {"google_5h": {"closed_cycles": [{"cycle_id": "secret"}]}}},
        "quota_history_400d": {"buckets": {"google_5h": {"closed_cycles": [{"cycle_id": "secret400"}]}}},
    })
    assert "pacer_summary" not in demo_q and "quota_history_35d" not in demo_q and "quota_history_400d" not in demo_q
    demo_json = json.dumps(demo_q)
    assert "pacer_summary" not in demo_json and "quota_history_35d" not in demo_json and "quota_history_400d" not in demo_json


def test_v450_release_poller_etag_fallback_optout_and_ast_budgets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify release poller 200/cache/304/fallback/opt-out behavior and Checkpoint 1 AST line budgets."""
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("AGY_DISABLE_RELEASE_CHECK", raising=False)
    monkeypatch.delenv("AGY_RELEASE_CHECK_OPT_OUT", raising=False)

    calls: list[dict[str, Any]] = []
    mode = {"kind": "200"}

    def _fake_urlopen(req: urllib.request.Request, timeout: float = 2.5) -> _FakeHTTPResp:
        hdrs = {k.lower(): v for k, v in req.header_items()}
        calls.append({"url": req.full_url, "headers": hdrs})
        if mode["kind"] == "error":
            raise urllib.error.URLError("offline")
        if mode["kind"] == "304" and "/releases/latest" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {"ETag": '"etag-rel-1"'}, io.BytesIO(b""))
        if "/releases/latest" in req.full_url:
            return _FakeHTTPResp(200, {"tag_name": "v4.5.0", "html_url": "https://github.com/FrankXLT/agy-nexus-mcp/releases/tag/v4.5.0", "published_at": "2026-12-01T12:00:00Z", "body": "<script>alert(1)</script> [bad](javascript:alert(2)) **Release 4.5.0**"}, {"ETag": '"etag-rel-1"'})
        return _FakeHTTPResp(200, [{"login": "frank", "contributions": 99}], {"ETag": '"etag-contrib-1"'})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    r1 = release_poller.poll_release_metadata(bg_dir=bg_dir, repo_root=REPO_ROOT)
    assert r1["ok"] is True and r1["etag"] == '"etag-rel-1"' and r1["remote_version"] == "v4.5.0"
    assert "<script" not in r1["release_notes"].lower() and "javascript:" not in r1["release_notes"].lower() and "Release 4.5.0" in r1["release_notes"]
    assert r1["contributors"][0]["login"] == "frank" and r1["contributors"][0]["contributions"] == 99

    n_before = len(calls)
    r2 = release_poller.poll_release_metadata(bg_dir=bg_dir, repo_root=REPO_ROOT)
    assert len(calls) == n_before and r2["remote_version"] == "v4.5.0"

    cache_path = bg_dir / release_poller._CACHE_FILENAME
    c_doc = json.loads(cache_path.read_text(encoding="utf-8"))
    c_doc["checked_at"] = time.time() - (release_poller.RELEASE_POLL_INTERVAL_SECONDS + 120)
    cache_path.write_text(json.dumps(c_doc), encoding="utf-8")
    mode["kind"] = "304"
    r3 = release_poller.poll_release_metadata(bg_dir=bg_dir, repo_root=REPO_ROOT)
    assert r3["not_modified"] is True and r3["source"] == "github_release_304" and calls[-1]["headers"].get("if-none-match") == '"etag-rel-1"'

    mode["kind"] = "error"
    r4 = release_poller.poll_release_metadata(bg_dir=tmp_path / "bg_err", repo_root=REPO_ROOT)
    assert r4["ok"] is False and r4["status"] == "offline" and r4["notes_source"] == "changelog_fallback" and len(r4["release_notes"]) > 20

    n_pre_opt = len(calls)
    r5 = release_poller.poll_release_metadata(bg_dir=tmp_path / "bg_opt1", opt_out=True, repo_root=REPO_ROOT)
    monkeypatch.setenv("AGY_DISABLE_RELEASE_CHECK", "1")
    r6 = release_poller.poll_release_metadata(bg_dir=tmp_path / "bg_opt2", force_refresh=True, repo_root=REPO_ROOT)
    assert len(calls) == n_pre_opt and r5["opt_out"] is True and r5["status"] == "opt_out" and r6["opt_out"] is True and r6["status"] == "opt_out"

    budgets: tuple[tuple[str, int], ...] = (
        ("release_poller.py", 500), ("web_boot.py", 500), ("stream_drops.py", 500), ("quota_history.py", 500),
        ("telemetry_scanner.py", 500), ("code_health.py", 500), ("web_routes.py", 500), ("ls_quota_probe.py", 500),
        ("usage_calibrator.py", 500), ("model_pricing.py", 500), ("cost_ledger.py", 500), ("stats_budget_views.py", 500),
        ("stats.py", 450), ("stats_recent.py", 400), ("error_telemetry.py", 350),
    )
    for mod_name, max_lines in budgets:
        src = (REPO_ROOT / "src" / "agy_nexus" / mod_name).read_text(encoding="utf-8")
        assert len(src.splitlines()) <= max_lines, f"{mod_name} exceeds {max_lines} lines"
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                assert ((node.end_lineno or node.lineno) - node.lineno + 1) <= 100, f"{mod_name}:{node.name} exceeds 100 lines"


def test_v450_dual_review_p1_regressions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify all 7 Dual-Review P1 fixes across sanitization, boot/cache, headless models, drops & quota history."""
    # 1. release_poller.sanitize_release_text control/bidi/entity bypass hardening
    for raw_bad in ("java\x00script:alert(1)", "java&#x00;script:alert(1)", "data\u200b:text/html,x", "<scr\x00ipt>alert(1)</script>"):
        cleaned = release_poller.sanitize_release_text(raw_bad).lower()
        assert "javascript:" not in cleaned and "data:" not in cleaned and "<script" not in cleaned

    # 2. web_boot / web_routes: warm_bundle={"code_health": None}, stale v1 error cache, settings.json opt_out, non-current_month warm cache
    env = _setup_isolated_web_env(tmp_path, monkeypatch)
    (env["bg_dir"] / "error_scan_cache.json").write_text(json.dumps({"cache_version": 1, "total_errors": 999, "conversations": {"c1": {"events": [{"ts": time.time(), "category": "timeout_stream_drop"}]}}}), encoding="utf-8")
    (env["bg_dir"] / "settings.json").write_text(json.dumps({"opt_out": True}), encoding="utf-8")
    boot_none_ch = web_boot.build_boot_summary_payload(data_dir=env["data_dir"], bg_dir=env["bg_dir"], warm_bundle={"code_health": None})
    assert boot_none_ch["ok"] is True and boot_none_ch["version_info"]["opt_out"] is True
    boot_cold = web_boot.build_boot_summary_payload(data_dir=env["data_dir"], bg_dir=env["bg_dir"])
    assert boot_cold["error_summary"]["total_errors"] == 0 and boot_cold["version_info"]["opt_out"] is True

    web_routes._stats_cache_put(web_routes._build_stats_cache_key("last_90d", "", "", 0, "", "", True, False), b'{"kpis":{"window_steps":9999}}', web_routes._STATS_CACHE_GEN)
    assert web_routes._get_warm_stats_bundle() is None

    # 3. Unmapped MODEL_PLACEHOLDER_M999 + headless pro on 2026-12-01 -> carbon, explicit_day_models == {}; unknown job_model -> ""
    b_dir, g_dir = tmp_path / "hl_brain", tmp_path / "hl_bg"
    cid_hl = "cid-p1-m999"
    (b_dir / cid_hl / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
    g_dir.mkdir(parents=True, exist_ok=True)
    t_dec1 = datetime(2026, 12, 1, 10, 30, 0, tzinfo=DISPLAY_TZ).isoformat()
    (b_dir / cid_hl / ".system_generated" / "logs" / "transcript.jsonl").write_text(json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "model": "MODEL_PLACEHOLDER_M999", "created_at": t_dec1, "input_tokens": 500, "output_tokens": 100}) + "\n", encoding="utf-8")
    (g_dir / f"job-{cid_hl}.json").write_text(json.dumps({"conversation_id": cid_hl, "model": "pro"}), encoding="utf-8")
    scanned = telemetry_scanner.scan_transcript_stats(b_dir, bg_dir=g_dir)[cid_hl]
    assert scanned["model_counts"].get("carbon") == 1 and scanned["explicit_day_models"] == {}
    assert stats_recent._resolve_job_model_key({"job_model": "unknown-x"}, "2026-12-01") == ""

    # 4. stream_drops & error_telemetry P1s
    assert stream_drops.classify_stream_drop_hop("timed out", source="agy_launcher", elapsed_sec=45.0) == "idle_stream_cliff_30_120s"
    err_bg, err_brain = tmp_path / "err_bg", tmp_path / "err_brain"
    err_bg.mkdir(parents=True, exist_ok=True); err_brain.mkdir(parents=True, exist_ok=True)
    now_loc = datetime.now(DISPLAY_TZ)
    (err_bg / "error_events.jsonl").write_text(
        json.dumps({"ts": now_loc.timestamp(), "source": "agy_launcher", "category": "timeout_stream_drop", "detail": "User Stop during 240s timeout test"}) + "\n"
        + json.dumps({"ts": now_loc.timestamp(), "source": "agy_launcher", "category": "canceled_interrupted", "detail": "User Stop during 240s timeout test"}) + "\n",
        encoding="utf-8",
    )
    es_log = error_telemetry.build_error_summary(brain_dir=err_brain, db_convs={}, quota_info=None, bg_dir=err_bg, start_d=now_loc.date(), end_d=now_loc.date(), now_loc=now_loc, total_calls=5)
    assert es_log["total_errors"] == 0 and es_log["canceled_interrupted"]["stop_or_abort"] == 2

    fore = stream_drops.extract_step_drop_forensics({"step_index": 1, "type": "PLANNER_RESPONSE", "content": "stream lost", "error": {"message": "stream lost"}, "prompt_tokens": 1000, "output_tokens": 0}, "PLANNER_RESPONSE", "stream lost", {"message": "stream lost"}, None, 1000.0, 1)
    assert fore["partial_chars"] == 0 and stream_drops.classify_drop_waste(fore["prompt_tokens"], fore["output_tokens"], fore["partial_chars"])["waste_class"] == "zero_waste_pre_token"

    # 5. quota_history stale timestamp regression (t0 submitted after t0+600 -> ignored, no false early_refill)
    qh_dir, t0 = tmp_path / "qh_bg", 1_764_500_000.0
    qh_dir.mkdir(parents=True, exist_ok=True)
    snap_new = {"ls_alive": True, "captured_epoch": t0 + 600.0, "pools": {"google": {"bucket_5h": {"remaining_pct": 80.0, "reset_epoch": t0 + 18000.0, "has_active_reset": True}}}}
    snap_stale = {"ls_alive": True, "captured_epoch": t0, "pools": {"google": {"bucket_5h": {"remaining_pct": 95.0, "reset_epoch": t0 + 18000.0, "has_active_reset": True}}}}
    quota_history.record_quota_history_snapshot(snap_new, qh_dir, now_ts=t0 + 600.0)
    res_stale = quota_history.record_quota_history_snapshot(snap_stale, qh_dir, now_ts=t0)
    assert res_stale["boundaries_triggered"] == 0 and res_stale["early_refills_detected"] == 0
    assert res_stale["buckets"]["google_5h"]["remaining_pct"] == 80.0 and res_stale["buckets"]["google_5h"]["early_refill_detected"] is False
    assert res_stale["buckets"]["google_5h"]["closed_cycle_count"] == 0 and res_stale["buckets"]["google_5h"]["sample_count"] == 1

