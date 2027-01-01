#!/usr/bin/env python3
"""tests/test_v510_ram_fleet_index_perf.py — v5.1.0 Pillar 2 Two-Layer RAM Fleet Index & SWR Perf Tests."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import threading
import time
from typing import Any

import pytest

from agy_nexus import (
    catalog_sync,
    code_health,
    config as cfg,
    error_telemetry,
    fleet_index,
    ls_quota_probe,
    project_stats,
    quota_history,
    sessions as sessions_mod,
    stats,
    stats_swr,
    telemetry_scanner,
    web_boot,
    wire_schemas,
)
from agy_nexus.telemetry_scanner import DISPLAY_TZ


def _clear_all_v510_caches(bg_dir: Path | None = None) -> None:
    fleet_index.invalidate_fleet_index(bg_dir)
    stats_swr.clear_swr_cache()
    code_health.invalidate_code_health_cache()
    wire_schemas.clear_wire_schema_cache()
    catalog_sync.clear_catalog_git_cache()
    project_stats.clear_project_code_health_cache()
    with web_boot._BOOT_CACHE_LOCK:
        web_boot._BOOT_MICRO_CACHE.clear()
    with web_boot._QUOTA_PROBE_LOCK:
        web_boot._QUOTA_PROBE_IN_FLIGHT.clear()


@pytest.fixture(autouse=True)
def _isolate_v510_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Confine all telemetry, DB, config, and sidecar paths to tmp_path with zero host writes."""
    data_dir = tmp_path / "antigravity"
    brain_dir = data_dir / "brain"
    cfg_dir = tmp_path / "config"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    db_file = data_dir / "conversation_summaries.db"
    for d in (data_dir / "conversations", brain_dir, cfg_dir / "projects", bg_dir):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("AGY_DISABLE_GITHUB_RELEASE_CHECK", "1")
    monkeypatch.setenv("AGY_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    monkeypatch.setenv("AGY_CONFIG_DIR", str(cfg_dir))
    monkeypatch.setenv("QUOTA_STATE_FILE", str(tmp_path / "quota_state.json"))
    for mod in (cfg, sessions_mod):
        for attr, val in (
            ("AGY_DATA_DIR", data_dir), ("AGY_BRAIN_DIR", brain_dir),
            ("AGY_DB_FILE", db_file), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_BG_DIR", bg_dir),
        ):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)
    _clear_all_v510_caches()
    yield
    fleet_index.flush_pending_persists(timeout=2.0)
    _clear_all_v510_caches()


def _write_transcript(brain_dir: Path, cid: str, lines: list[dict[str, Any]], *, retired: bool = False) -> Path:
    cdir = brain_dir / cid
    t_path = cdir / ".system_generated" / "logs" / "transcript.jsonl"
    t_path.parent.mkdir(parents=True, exist_ok=True)
    t_path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    if retired:
        (cdir / "RETIRED.json").write_text(json.dumps({"retired_at": "2026-12-01T00:00:00Z", "final_commit_sha": "abc1234"}), encoding="utf-8")
    return t_path


def _write_snapshot(bg_dir: Path, *, google_5h: float = 82.0, partner_5h: float = 74.0, age_s: float = 5.0, ls_alive: bool = True, bump_ns: int = 0) -> Path:
    now_ep = time.time() - age_s
    snap_path = bg_dir / ls_quota_probe.SNAPSHOT_FILENAME
    payload = {
        "schema_version": 1, "source": "antigravity_ls", "ls_alive": ls_alive,
        "last_live_epoch": round(now_ep, 3), "captured_epoch": round(now_ep, 3),
        "last_live_at": "2026-12-06T12:00:00Z", "captured_at": "2026-12-06T12:00:00Z",
        "pools": {
            "google": {"bucket_5h": {"remaining_pct": google_5h, "used_pct": round(100.0 - google_5h, 1), "elapsed_pct": 25.0, "has_active_reset": True, "reset_epoch": time.time() + 7200}, "bucket_weekly": {"remaining_pct": 90.0, "used_pct": 10.0, "elapsed_pct": 20.0, "has_active_reset": True, "reset_epoch": time.time() + 300000}},
            "claude": {"bucket_5h": {"remaining_pct": partner_5h, "used_pct": round(100.0 - partner_5h, 1), "elapsed_pct": 20.0, "has_active_reset": True, "reset_epoch": time.time() + 7200}, "bucket_weekly": {"remaining_pct": 88.0, "used_pct": 12.0, "elapsed_pct": 20.0, "has_active_reset": True, "reset_epoch": time.time() + 300000}},
        },
        "client_model_configs": [],
    }
    snap_path.write_text(json.dumps(payload), encoding="utf-8")
    if bump_ns:
        st = snap_path.stat()
        os.utime(snap_path, ns=(st.st_atime_ns + bump_ns, st.st_mtime_ns + bump_ns))
    return snap_path


def _seed_sqlite_and_projects(db_file: Path, cfg_dir: Path, rows: list[tuple[str, str, int, str, str, str]]) -> None:
    for pid, ws in (("proj-alpha", "/tmp/ws-alpha"), ("proj-beta", "/tmp/ws-beta")):
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": pid, "projectResources": {"resources": [{"folderUri": f"file://{ws}"}]}}),
            encoding="utf-8",
        )
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS conversation_summaries "
            "(conversation_id TEXT PRIMARY KEY, title TEXT, step_count INTEGER, last_modified_time TEXT, "
            "workspace_uris TEXT, status TEXT, parent_conversation_id TEXT, agent_name TEXT, project_id TEXT, killed INTEGER)"
        )
        conn.executemany("INSERT OR REPLACE INTO conversation_summaries VALUES (?,?,?,?,?,?,?,?,?,?)", [(c, t, sc, lm, json.dumps([f"file://{ws}"]), "IDLE", "", "", pid, 0) for c, t, sc, lm, ws, pid in rows])
        conn.commit()
    finally:
        conn.close()


def test_layer1_incremental_mtime_and_retired_skipping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Layer-1 refresh skips unchanged and retired sessions and re-parses only modified active transcripts."""
    data_dir, brain_dir, cfg_dir, bg_dir = cfg.AGY_DATA_DIR, cfg.AGY_BRAIN_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_BG_DIR
    db_file = cfg.AGY_DB_FILE
    (data_dir / "conversations" / "2026-12-06.jsonl").write_text(json.dumps({"ts": "2026-12-06T10:00:00Z", "cid": "active-0"}) + "\n", encoding="utf-8")
    ts_iso = "2026-12-06T10:00:00Z"
    row_tpl = [{"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen", "created_at": ts_iso, "content": "hello world"}]
    for i in range(4):
        _write_transcript(brain_dir, f"active-{i}", row_tpl, retired=False)
    for i in range(2):
        _write_transcript(brain_dir, f"retired-{i}", row_tpl, retired=True)

    parsed_cids: list[str] = []
    orig_scan = fleet_index._scan_single_transcript

    def _spy_scan(t_path: Path, *args: Any, **kwargs: Any) -> dict[str, Any]:
        parsed_cids.append(t_path.parent.parent.parent.name)
        return orig_scan(t_path, *args, **kwargs)

    monkeypatch.setattr(fleet_index, "_scan_single_transcript", _spy_scan)
    key, base_d, eff_b, eff_db, eff_c, eff_bg = fleet_index._resolve_fleet_paths(brain_dir, db_file, cfg_dir, bg_dir, data_dir=data_dir)
    ledger = fleet_index.FleetLedger(key, base_d, eff_b, eff_db, eff_c, eff_bg)

    fleet_index.refresh_ledger(ledger)
    assert len(ledger.conv_cache) == 6
    assert ledger.retired_cids == {"retired-0", "retired-1"}
    assert len(parsed_cids) == 6

    parsed_cids.clear()
    fleet_index.refresh_ledger(ledger)
    assert parsed_cids == []
    assert ledger.last_transcripts_parsed == 0
    assert ledger.last_transcripts_skipped == 6

    # Modify 1 active transcript and also touch a retired transcript; only active-1 should re-parse
    act1 = _write_transcript(brain_dir, "active-1", row_tpl + [{"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen", "created_at": ts_iso, "content": "second step"}])
    st1 = act1.stat()
    os.utime(act1, ns=(st1.st_atime_ns + 2_000_000_000, st1.st_mtime_ns + 2_000_000_000))
    ret0 = _write_transcript(brain_dir, "retired-0", row_tpl + [{"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen", "created_at": ts_iso, "content": "retired edit"}], retired=True)
    st0 = ret0.stat()
    os.utime(ret0, ns=(st0.st_atime_ns + 2_000_000_000, st0.st_mtime_ns + 2_000_000_000))

    parsed_cids.clear()
    fleet_index.refresh_ledger(ledger)
    assert parsed_cids == ["active-1"]
    assert ledger.last_transcripts_parsed == 1
    assert ledger.last_transcripts_skipped == 5


def test_layer2_pure_ram_window_and_project_slicing_benchmark(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Layer-2 window and project switches execute purely from RAM under 100ms with zero disk/SQLite scans."""
    data_dir, brain_dir, cfg_dir, bg_dir, db_file = cfg.AGY_DATA_DIR, cfg.AGY_BRAIN_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_BG_DIR, cfg.AGY_DB_FILE
    now_disp = datetime.now(DISPLAY_TZ)
    day_start = now_disp.replace(hour=0, minute=0, second=0, microsecond=0)
    ts_a = max(day_start, now_disp - timedelta(minutes=2)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ts_b = max(day_start, now_disp - timedelta(minutes=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    db_rows: list[tuple[str, str, int, str, str, str]] = []
    for i in range(25):
        cid = f"sess-{i:02d}"
        pid, ws = ("proj-alpha", "/tmp/ws-alpha") if i < 15 else ("proj-beta", "/tmp/ws-beta")
        _write_transcript(brain_dir, cid, [
            {"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen", "created_at": ts_a, "content": f"step a {i}"},
            {"type": "PLANNER_RESPONSE", "model": "gemini-4-carbon", "created_at": ts_b, "content": f"step b {i}"},
        ])
        db_rows.append((cid, f"Session {i}", 2, ts_b, ws, pid))
    _seed_sqlite_and_projects(db_file, cfg_dir, db_rows)
    _write_snapshot(bg_dir)

    key, base_d, eff_b, eff_db, eff_c, eff_bg = fleet_index._resolve_fleet_paths(brain_dir, db_file, cfg_dir, bg_dir, data_dir=data_dir)
    ledger = fleet_index.FleetLedger(key, base_d, eff_b, eff_db, eff_c, eff_bg)
    fleet_index.refresh_ledger(ledger)
    # Warm 300s sidecars and initial error cache once before timing pure Layer-2 RAM slicing
    monkeypatch.setattr(code_health, "_compute_code_health_summary", lambda **_: {"version": {"installed": "5.1.0", "status": "up_to_date"}, "modular_hygiene": {"total_modules": 1, "modules": []}, "polyglot_health": {"clean": True}, "local_lsp": {"available": False}})
    code_health.get_code_health_summary_cached(bg_dir=bg_dir, opt_out=False)
    wire_schemas.collect_mcp_server_schemas(data_dir=data_dir, bg_dir=bg_dir, include_live_local=False)
    catalog_sync.detect_local_catalog_edits()
    fleet_index.slice_bundle_from_ledger(ledger, timeframe="month", horizon_mode="to_date", offset=0, include_ascii=False)

    def _forbid(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError("Disk/SQLite scan must not run during Layer-2 RAM slicing")

    monkeypatch.setattr(fleet_index, "load_db_conversations", _forbid)
    monkeypatch.setattr(fleet_index, "_scan_single_transcript", _forbid)
    monkeypatch.setattr(telemetry_scanner, "scan_transcript_stats", _forbid)
    monkeypatch.setattr(sqlite3, "connect", _forbid)

    cases = [
        ("mtd", {"timeframe": "month", "horizon_mode": "to_date", "offset": 0, "project_id": ""}),
        ("qtd", {"timeframe": "quarter", "horizon_mode": "to_date", "offset": 0, "project_id": ""}),
        ("ytd", {"timeframe": "year", "horizon_mode": "to_date", "offset": 0, "project_id": ""}),
        ("rolling", {"timeframe": "quarter", "horizon_mode": "rolling", "offset": 0, "project_id": ""}),
        ("prev_m", {"timeframe": "month", "horizon_mode": "to_date", "offset": -1, "project_id": ""}),
        ("next_m", {"timeframe": "month", "horizon_mode": "to_date", "offset": 0, "project_id": ""}),
        ("proj_alpha", {"timeframe": "month", "horizon_mode": "to_date", "offset": 0, "project_id": "proj-alpha"}),
    ]
    results: dict[str, dict[str, Any]] = {}
    for label, kw in cases:
        t0 = time.perf_counter()
        results[label] = fleet_index.slice_bundle_from_ledger(ledger, include_ascii=False, compact_sessions=True, **kw)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 100.0, f"{label} slice took {elapsed_ms:.2f}ms >= 100ms"

    assert results["mtd"]["kpis"]["window_steps"] == 50
    assert results["proj_alpha"]["project_scope"]["project_id"] == "proj-alpha"
    assert results["proj_alpha"]["kpis"]["window_steps"] == 30


@pytest.mark.asyncio
async def test_decoupled_cache_key_and_live_quota_overlay(tmp_path: Path) -> None:
    """Changing live_quota_snapshot.json keeps SWR cache key identical and applies <2ms live overlay without rebuild."""
    data_dir, brain_dir, cfg_dir, bg_dir, db_file = cfg.AGY_DATA_DIR, cfg.AGY_BRAIN_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_BG_DIR, cfg.AGY_DB_FILE
    _write_snapshot(bg_dir, google_5h=82.0, partner_5h=74.0)
    k1 = stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, data_dir=data_dir, brain_dir=brain_dir, db_file=db_file, config_dir=cfg_dir, bg_dir=bg_dir)
    build_calls = 0

    def _build(**kw: Any) -> dict[str, Any]:
        nonlocal build_calls
        build_calls += 1
        return fleet_index.get_or_slice_stats_bundle(**kw)

    b_kwargs = {"data_dir": data_dir, "brain_dir": brain_dir, "db_file": db_file, "config_dir": cfg_dir, "bg_dir": bg_dir, "period": "current_month", "timeframe": "month", "horizon_mode": "to_date", "offset": 0, "include_ascii": False, "compact_sessions": True}
    raw1 = await stats_swr.get_or_serve_stats_bytes(k1, build_fn=_build, build_kwargs=b_kwargs, stats_ttl=60.0)
    doc1 = json.loads(raw1.decode("utf-8"))
    assert build_calls == 1
    assert doc1["quota_and_pools"]["pools"]["google"]["bucket_5h"]["remaining_pct"] == 82.0

    _write_snapshot(bg_dir, google_5h=41.5, partner_5h=55.0, bump_ns=5_000_000_000)
    k2 = stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, data_dir=data_dir, brain_dir=brain_dir, db_file=db_file, config_dir=cfg_dir, bg_dir=bg_dir)
    assert k1 == k2

    raw2 = await stats_swr.get_or_serve_stats_bytes(k2, build_fn=_build, build_kwargs=b_kwargs, stats_ttl=60.0)
    doc2 = json.loads(raw2.decode("utf-8"))
    assert build_calls == 1
    assert doc2["quota_and_pools"]["pools"]["google"]["bucket_5h"]["remaining_pct"] == 41.5

    # Warm benchmark of overlay_live_quota_on_bundle directly (< 2ms target, CI-safe 5ms ceiling)
    stats_swr.overlay_live_quota_on_bundle(doc1, bg_dir=bg_dir, data_dir=data_dir, config_dir=cfg_dir)
    t0 = time.perf_counter()
    overlaid = stats_swr.overlay_live_quota_on_bundle(doc1, bg_dir=bg_dir, data_dir=data_dir, config_dir=cfg_dir)
    overlay_ms = (time.perf_counter() - t0) * 1000.0
    assert overlaid["quota_and_pools"]["pools"]["google"]["bucket_5h"]["remaining_pct"] == 41.5
    assert overlay_ms < 5.0, f"Live quota overlay took {overlay_ms:.2f}ms"


@pytest.mark.asyncio
async def test_swr_single_flight_coalescing_and_bg_refresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Concurrent cold calls coalesce into 1 build, and stale SWR entries return immediately while refreshing async."""
    data_dir, brain_dir, cfg_dir, bg_dir, db_file = cfg.AGY_DATA_DIR, cfg.AGY_BRAIN_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_BG_DIR, cfg.AGY_DB_FILE
    ck = stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, data_dir=data_dir, brain_dir=brain_dir, db_file=db_file, config_dir=cfg_dir, bg_dir=bg_dir)
    b_kwargs = {"data_dir": data_dir, "brain_dir": brain_dir, "db_file": db_file, "config_dir": cfg_dir, "bg_dir": bg_dir}

    stats_calls = 0
    bg_done = threading.Event()

    def _slow_builder(**_kw: Any) -> dict[str, Any]:
        nonlocal stats_calls
        stats_calls += 1
        time.sleep(0.05)
        if stats_calls >= 2:
            bg_done.set()
        return {"kpis": {"window_steps": 100 * stats_calls}, "quota_and_pools": {"pools": {}}}

    res = await asyncio.gather(*(stats_swr.get_or_serve_stats_bytes(ck, build_fn=_slow_builder, build_kwargs=b_kwargs, stats_ttl=20.0) for _ in range(4)))
    assert stats_calls == 1
    assert len(set(res)) == 1 and json.loads(res[0])["kpis"]["window_steps"] == 100

    # Boot summary single-flight coalescing
    boot_calls = 0
    orig_boot = web_boot.build_boot_summary_payload

    def _slow_boot(d_dir: Path | None = None, b_dir: Path | None = None, warm_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
        nonlocal boot_calls
        boot_calls += 1
        time.sleep(0.05)
        return orig_boot(data_dir=d_dir, bg_dir=b_dir, warm_bundle=warm_bundle)

    monkeypatch.setattr(web_boot, "build_boot_summary_payload", _slow_boot)
    boot_res = await asyncio.gather(*(web_boot.get_coalesced_boot_summary(data_dir=data_dir, bg_dir=bg_dir) for _ in range(4)))
    assert boot_calls == 1
    assert all(r["ok"] is True for r in boot_res)

    # Stale SWR entry (stats_ttl <= age < 180s) returns immediately without blocking on bg refresh
    with stats_swr._SWR_LOCK:
        stats_swr._SWR_CACHE[ck]["built_mono"] = time.monotonic() - 35.0
    t0 = time.perf_counter()
    stale_b = await stats_swr.get_or_serve_stats_bytes(ck, build_fn=_slow_builder, build_kwargs=b_kwargs, stats_ttl=20.0, is_unpatched_build_fn=True)
    elapsed_s = time.perf_counter() - t0
    assert elapsed_s < 0.03
    assert json.loads(stale_b)["kpis"]["window_steps"] == 100

    for _ in range(100):
        if bg_done.is_set() and not stats_swr._BG_TASKS:
            break
        await asyncio.sleep(0.015)
    assert bg_done.is_set()
    fresh_b = await stats_swr.get_or_serve_stats_bytes(ck, build_fn=_slow_builder, build_kwargs=b_kwargs, stats_ttl=20.0)
    assert json.loads(fresh_b)["kpis"]["window_steps"] == 200


def test_nonblocking_web_boot_on_stale_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """build_boot_summary_payload returns stale snapshot data immediately without blocking on probe_or_read_quota_snapshot."""
    data_dir, bg_dir = cfg.AGY_DATA_DIR, cfg.AGY_BG_DIR
    _write_snapshot(bg_dir, google_5h=63.0, partner_5h=58.0, age_s=3600.0, ls_alive=True)

    probe_started, probe_done = threading.Event(), threading.Event()
    probe_calls = 0

    def _blocking_probe(*_a: Any, **_kw: Any) -> dict[str, Any]:
        nonlocal probe_calls
        probe_calls += 1
        probe_started.set()
        time.sleep(0.25)
        probe_done.set()
        return {"state": "LIVE", "ls_alive": True, "is_fresh": True, "pools": {}}

    monkeypatch.setattr(web_boot, "probe_or_read_quota_snapshot", _blocking_probe)
    t0 = time.perf_counter()
    payload = web_boot.build_boot_summary_payload(data_dir=data_dir, bg_dir=bg_dir)
    elapsed_s = time.perf_counter() - t0

    assert elapsed_s < 0.08, f"Boot payload blocked for {elapsed_s:.3f}s"
    assert payload["ok"] is True
    assert payload["quota_summary"]["google_5h_rem"] == 63.0
    assert probe_started.wait(timeout=1.0)
    assert probe_done.wait(timeout=1.0)
    assert probe_calls == 1


def test_five_minute_health_mcp_and_catalog_caches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """code_health (bg_dir & opt_out=False), wire_schemas, and catalog_sync reuse 300s RAM caches."""
    data_dir, bg_dir = cfg.AGY_DATA_DIR, cfg.AGY_BG_DIR
    (data_dir / "mcp_config.json").write_text(json.dumps({"mcpServers": {"demo-srv": {"command": "echo"}}}), encoding="utf-8")

    health_calls = 0

    def _fake_health(**_kw: Any) -> dict[str, Any]:
        nonlocal health_calls
        health_calls += 1
        return {"version": {"installed": "5.1.0", "status": "up_to_date"}, "modular_hygiene": {"total_modules": 1}, "polyglot_health": {"clean": True}, "local_lsp": {"available": False}, "timestamp": time.time()}

    monkeypatch.setattr(code_health, "_compute_code_health_summary", _fake_health)
    h1 = code_health.get_code_health_summary_cached(bg_dir=bg_dir, opt_out=False)
    h2 = code_health.get_code_health_summary_cached(bg_dir=bg_dir, opt_out=False)
    assert health_calls == 1 and h1 == h2

    mcp_calls = 0
    orig_discover = wire_schemas._discover_base_mcp_schemas

    def _spy_discover(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal mcp_calls
        mcp_calls += 1
        return orig_discover(*args, **kwargs)

    monkeypatch.setattr(wire_schemas, "_discover_base_mcp_schemas", _spy_discover)
    m1 = wire_schemas.collect_mcp_server_schemas(data_dir=data_dir, bg_dir=bg_dir, include_live_local=False)
    m2 = wire_schemas.collect_mcp_server_schemas(data_dir=data_dir, bg_dir=bg_dir, include_live_local=False)
    assert mcp_calls == 1 and m1 == m2

    fake_repo = tmp_path / "repo"
    (fake_repo / ".git").mkdir(parents=True)
    (fake_repo / "src" / "agy_nexus" / "data").mkdir(parents=True)
    for fname in ("model_catalog.json", "cost_ledger.json"):
        (fake_repo / "src" / "agy_nexus" / "data" / fname).write_bytes(b'{"models":[]}')

    git_calls = 0

    def _spy_git(*_a: Any, **_kw: Any) -> subprocess.CompletedProcess[bytes]:
        nonlocal git_calls
        git_calls += 1
        return subprocess.CompletedProcess(args=["git"], returncode=0, stdout=b'{"models":[]}', stderr=b"")

    monkeypatch.setattr(catalog_sync.subprocess, "run", _spy_git)
    c1 = catalog_sync.detect_local_catalog_edits(repo_root=fake_repo)
    c2 = catalog_sync.detect_local_catalog_edits(repo_root=fake_repo)
    assert git_calls == 2 and c1 == c2 and c1["dirty"] is False


def test_zero_sync_get_persistence_and_explicit_flush(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """GET stats/error slicing defers quota_history and error_scan_cache disk writes until explicit flush."""
    data_dir, brain_dir, cfg_dir, bg_dir, db_file = cfg.AGY_DATA_DIR, cfg.AGY_BRAIN_DIR, cfg.AGY_CONFIG_DIR, cfg.AGY_BG_DIR, cfg.AGY_DB_FILE
    _write_snapshot(bg_dir, google_5h=77.0, partner_5h=68.0, age_s=2.0, ls_alive=True)
    now_loc = error_telemetry.datetime.now(DISPLAY_TZ)
    day_start = now_loc.replace(hour=0, minute=0, second=0, microsecond=0)
    ts_a = max(day_start, now_loc - timedelta(minutes=2)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ts_b = max(day_start, now_loc - timedelta(minutes=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _write_transcript(brain_dir, "err-sess-1", [
        {"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen", "created_at": ts_a, "content": "hi"},
        {"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen", "created_at": ts_b, "error": "429 resource_exhausted"},
    ])

    hist_calls = 0

    def _spy_hist(*_a: Any, **_kw: Any) -> dict[str, Any]:
        nonlocal hist_calls
        hist_calls += 1
        return {"recorded": True}

    monkeypatch.setattr(quota_history, "record_quota_history_snapshot", _spy_hist)
    monkeypatch.setattr(code_health, "_compute_code_health_summary", lambda **_: {"version": {"installed": "5.1.0", "status": "up_to_date"}, "modular_hygiene": {"total_modules": 1, "modules": []}, "polyglot_health": {"clean": True}, "local_lsp": {"available": False}})

    key, base_d, eff_b, eff_db, eff_c, eff_bg = fleet_index._resolve_fleet_paths(brain_dir, db_file, cfg_dir, bg_dir, data_dir=data_dir)
    ledger = fleet_index.FleetLedger(key, base_d, eff_b, eff_db, eff_c, eff_bg)
    fleet_index.refresh_ledger(ledger)
    bundle = fleet_index.slice_bundle_from_ledger(ledger, timeframe="month", horizon_mode="to_date", include_ascii=False)
    stats_swr.overlay_live_quota_on_bundle(bundle, bg_dir=bg_dir, data_dir=data_dir, config_dir=cfg_dir)
    stats.build_nexus_stats_bundle(data_dir=data_dir, brain_dir=brain_dir, db_file=db_file, agy_config_dir=cfg_dir, bg_dir=bg_dir, timeframe="month", horizon_mode="to_date", include_ascii=False, persist_async=True)
    assert hist_calls == 0

    fleet_index.flush_pending_persists(bg_dir, timeout=5.0)
    err_disk_path = bg_dir / "error_scan_cache.json"
    err_disk_path.unlink(missing_ok=True)
    ram_err: dict[str, Any] = {}
    err_sum = error_telemetry.build_error_summary(
        brain_dir=brain_dir, db_convs={}, quota_info=None, bg_dir=bg_dir,
        start_d=now_loc.date().replace(day=1), end_d=now_loc.date(), now_loc=now_loc, total_calls=2,
        persist=False, ram_events_cache=ram_err,
    )
    assert err_sum["total_errors"] >= 1
    assert ram_err.get("dirty") is True
    assert not err_disk_path.exists()

    assert error_telemetry.flush_error_scan_cache(bg_dir, ram_err) is True
    assert ram_err.get("dirty") is False
    assert err_disk_path.is_file()
    fleet_index.flush_pending_persists(bg_dir, timeout=5.0)
    assert (bg_dir / "nexus_stats_cache.json").is_file()
    assert (bg_dir / "cost_ledger.json").is_file()
