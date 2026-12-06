#!/usr/bin/env python3
"""tests/test_step4_calibrator_and_toolkit.py — Step-4 Calibrator, Visual Matrix, Review Bundle, Outliners & Bounded Check."""
from __future__ import annotations

import asyncio, hashlib, json, os, sqlite3, struct, subprocess, sys, zlib
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(REPO_ROOT / "src"), str(REPO_ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_nexus.config as cfg
import agy_nexus.handoff_queue as hq_mod
import agy_nexus.handoff_queue_store as hqs_mod
import agy_nexus.lane_guard as lane_guard
import agy_nexus.polyglot_index as pidx
import agy_nexus.praxis_relay as praxis_relay
import agy_nexus.relay_schema as relay_schema
import agy_nexus.relay_store as relay_store
import agy_nexus.stats as stats_mod
import agy_nexus.target_resolver as target_resolver
import agy_nexus.tools_polyglot as tools_polyglot
import agy_nexus.tools_praxis as tools_praxis
import agy_nexus.visual_matrix as vm
import bounded_check as bc_cli
import visual_matrix as vm_cli
from agy_nexus.bounded_check import MAX_DIGEST_BYTES, TIMEOUT_EXIT_CODE, parse_check_output, run_bounded_check
from agy_nexus.polyglot_outline import build_polyglot_outline
from agy_nexus.praxis_review_bundle import build_praxis_review_bundle
from agy_nexus.stats_aggregator import fold_live_conversations, init_agg_state
from agy_nexus.telemetry_scanner import scan_transcript_stats
from agy_nexus.usage_calibrator import (
    compute_fleet_session_averages, compute_standard_rate_comparison,
    evaluate_calibrator_alerts, extract_step_edit_metrics, maybe_emit_calibrator_relay_notices,
    record_and_project_quota_deltas,
)


def _make_png(w: int, h: int, rgba: tuple[int, int, int, int]) -> bytes:
    """Create a valid minimal 8-bit RGBA PNG byte buffer without Pillow."""
    ck = lambda t, p: struct.pack("!I", len(p)) + t + p + struct.pack("!I", zlib.crc32(t + p) & 0xFFFFFFFF)
    row = b"\x00" + bytes(rgba) * w
    return b"\x89PNG\r\n\x1a\n" + ck(b"IHDR", struct.pack("!IIBBBBB", w, h, 8, 6, 0, 0, 0)) + ck(b"IDAT", zlib.compress(row * h)) + ck(b"IEND", b"")


def _png_dims(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"
    return struct.unpack("!II", data[16:24])


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _setup_praxis_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Isolate AGY paths, SQLite DB, fake HOME, and project manifests under tmp_path."""
    data_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, bg_dir, proj_dir = data_dir / "brain", tmp_path / "bg", ws_dir / "projects"
    fake_home = tmp_path / "home"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", ws_dir / "configuration", cfg_dir / "projects", data_dir / "worktrees", fake_home):
        d.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)")
    con.commit()
    con.close()
    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": ws_dir / "configuration", "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir,
        "STATE_FILE": tmp_path / "session_state.json",
    }
    for mod in (cfg, lane_guard, relay_store, relay_schema, hq_mod, hqs_mod, praxis_relay, tools_praxis, pidx, target_resolver):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.setenv("QUOTA_STATE_FILE", str(tmp_path / "missing_quota_state.json"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    return {"data_dir": data_dir, "brain_dir": brain_dir, "bg_dir": bg_dir, "proj_dir": proj_dir, "cfg_dir": cfg_dir, "db_file": db_file, "home": fake_home}


# --- 1. Local Usage Calibrator & Standard Rate Comparison ---


def test_standard_rate_comparison_math_and_zero_safety() -> None:
    splits = {
        "argon": {"uncached_input_tokens": 100_000, "cached_input_tokens": 500_000, "output_tokens": 50_000, "promo_cost_micros": 1_000_000, "standard_cost_micros": 2_500_000},
        "hydrogen": {"uncached_input_tokens": 100_000, "cached_input_tokens": 200_000, "output_tokens": 50_000, "promo_cost_micros": 500_000, "standard_cost_micros": 1_250_000},
    }
    res = compute_standard_rate_comparison(splits, date_iso="2026-11-28")
    assert res["promo_usd"] == 1.5
    assert res["standard_usd"] == 3.75
    assert res["standard_delta_pct"] == 150.0
    assert res["total_tokens"] == 1_000_000
    assert res["tokens_per_standard_dollar"] == round(1_000_000 / 3.75, 1)
    auto_res = compute_standard_rate_comparison({"claude_sonnet_5_5": 400_000}, date_iso="2026-11-28")
    assert auto_res["total_tokens"] == 400_000 and auto_res["standard_usd"] >= auto_res["promo_usd"] > 0
    zero = compute_standard_rate_comparison({}, total_tokens=0, promo_usd=0.0)
    assert zero["promo_usd"] == 0.0 and zero["standard_usd"] == 0.0 and zero["standard_delta_pct"] == 0.0 and zero["tokens_per_standard_dollar"] == 0.0


def test_edit_metrics_scanner_folding_and_fleet_averages(tmp_path: Path) -> None:
    step = {"tool_calls": [
        {"name": "write_to_file", "arguments": {"TargetFile": "/a/one.py", "CodeContent": "a\nb\nc"}},
        {"name": "replace_file_content", "arguments": {"TargetFile": "file:///a/one.py", "TargetContent": "x\ny", "ReplacementContent": "x\nz\nw"}},
        {"name": "apply_patch", "arguments": {"patch": "--- a/two.py\n+++ b/two.py\n@@ -1 +1 @@\n-old\n+new\n"}},
    ]}
    touched, diff_l = extract_step_edit_metrics(step)
    assert touched == ["/a/one.py", "two.py"] and diff_l == 8

    brain, bg = tmp_path / "brain", tmp_path / "bg"
    tdir = brain / "sess-1" / ".system_generated" / "logs"
    tdir.mkdir(parents=True)
    row = {"created_at": "2026-11-28T10:00:00Z", "type": "PLANNER_RESPONSE", "model": "argon", "input_tokens": 100, "output_tokens": 50, "tool_calls": step["tool_calls"]}
    (tdir / "transcript.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    conv_cache = scan_transcript_stats(brain, bg)
    assert conv_cache["sess-1"]["day_touched_files"]["2026-11-28"] == 2
    assert conv_cache["sess-1"]["day_diff_lines"]["2026-11-28"] == 8

    agg = init_agg_state()
    fold_live_conversations(agg, conv_cache, {}, s_iso="2026-11-28", e_iso="2026-11-28", parent_model_map={}, main_mk="argon", main_switch_date="", agent_target_map={}, bg_dir=bg)
    assert agg["win_touched_files"] == 2 and agg["win_diff_lines"] == 8
    assert agg["root_sess_stats"]["sess-1"]["win_touched_files"] == 2

    empty_avg = compute_fleet_session_averages([])
    assert empty_avg["sessions_count"] == 0 and empty_avg["avg_steps"] == 0.0 and empty_avg["avg_tokens"] == 0.0
    assert "clean_seam_steps" not in empty_avg and "clean_seam_pct" not in empty_avg
    fleet = compute_fleet_session_averages([{"steps": 200, "tokens": 1000, "touched_files": 2, "diff_lines": 10}, {"steps": 400, "tokens": 3000, "touched_files": 4, "diff_lines": 30}])
    assert fleet["sessions_count"] == 2 and fleet["total_steps"] == 600 and fleet["total_tokens"] == 4000
    assert fleet["avg_steps"] == 300.0 and fleet["avg_tokens"] == 2000.0 and fleet["avg_touched_files"] == 3.0 and fleet["avg_diff_lines"] == 20.0


def test_quota_deltas_reset_and_last_month_readonly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    p0 = record_and_project_quota_deltas(data_dir, {"pools": {}}, cumulative_steps=0, cumulative_tokens=0, session_count=0, avg_steps_per_session=320.0, now_ts=1000.0)
    assert p0["calibration_status"] == "UNINITIALIZED" and p0["windows"]["google.weekly"]["remaining_pct"] is None
    assert "projected_clean_sessions_left" not in p0["windows"]["google.weekly"]

    q90 = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 90.0, "reset_time": "2026-12-05T00:00:00Z"}}}}
    p1 = record_and_project_quota_deltas(data_dir, q90, cumulative_steps=100, cumulative_tokens=1000, session_count=1, avg_steps_per_session=320.0, now_ts=2000.0)
    assert p1["windows"]["google.weekly"]["calibration_status"] == "AWAITING_DELTA"
    assert p1["windows"]["google.weekly"]["remaining_pct"] == 90.0 and p1["windows"]["google.weekly"]["samples"] == 0

    q80 = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 80.0, "reset_time": "2026-12-05T00:00:00Z"}}}}
    p2 = record_and_project_quota_deltas(data_dir, q80, cumulative_steps=420, cumulative_tokens=5000, session_count=2, avg_steps_per_session=320.0, now_ts=3000.0)
    gw2 = p2["windows"]["google.weekly"]
    assert gw2["calibration_status"] == "CALIBRATED" and gw2["last_delta_pct"] == 10.0 and gw2["samples"] == 1 and p2["deltas_recorded"] == 1
    cal_file = data_dir / "quota_calibrator.json"
    assert (cal_file.stat().st_mode & 0o777) == 0o600

    q_refill = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 98.0, "reset_time": "2026-12-12T00:00:00Z"}}}}
    p3 = record_and_project_quota_deltas(data_dir, q_refill, cumulative_steps=500, cumulative_tokens=6000, session_count=3, avg_steps_per_session=320.0, now_ts=4000.0)
    assert p3["resets_detected"] == 1 and p3["deltas_recorded"] == 0 and p3["windows"]["google.weekly"]["samples"] == 1

    env = _setup_praxis_env(tmp_path / "ro", monkeypatch)
    monkeypatch.setattr(stats_mod, "get_live_quota_and_pool_status", lambda *a, **kw: {"active_tier_profile": "ultra-20x", "active_mainchat_model": {"model_key": "argon"}, "pools": q80["pools"], "live_quota": {"state": "UNAVAILABLE"}, "target_model_allocation": {}})
    stats_mod.build_nexus_stats_bundle(data_dir=env["data_dir"], brain_dir=env["brain_dir"], db_file=env["db_file"], agy_config_dir=env["cfg_dir"], bg_dir=env["bg_dir"], period="last_month", include_ascii=False)
    assert not (env["data_dir"] / "quota_calibrator.json").exists()


def test_calibrator_alerts_and_relay_dedupe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_praxis_env(tmp_path, monkeypatch)
    (env["cfg_dir"] / "projects" / "agy-nexus-mcp.json").write_text(json.dumps({"id": "agy-nexus-mcp", "name": "agy-nexus-mcp", "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{env['proj_dir'] / 'agy-nexus-mcp'}"}}]}}), encoding="utf-8")
    (env["proj_dir"] / "agy-nexus-mcp").mkdir(exist_ok=True)
    quota_low = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 30.0, "elapsed_pct": 20.0, "reset_time": "2026-12-02T00:00:00Z"}}, "claude": {"bucket_weekly": {"remaining_pct": 60.0}}}}
    quota_runway = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 40.0, "elapsed_pct": 10.0, "reset_time": "2026-12-02T00:00:00Z"}}, "claude": {"bucket_weekly": {"remaining_pct": 55.0}}}}
    quota_low_partner = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 20.0, "elapsed_pct": 20.0}}, "claude": {"bucket_weekly": {"remaining_pct": 40.0}}}}
    alerts_low = evaluate_calibrator_alerts(quota_low, today_iso="2026-11-28", agent_specs={"surgeon": {"targetModel": "argon"}}, model_usage_vs_target=[{"model_key": "flash_3_8", "actual_calls": 5}])
    codes = {a["code"] for a in alerts_low}
    assert {"SHIFT_PARTNER", "MODEL_SUNSET"} <= codes
    assert any(a["code"] == "SHIFT_PARTNER" for a in evaluate_calibrator_alerts(quota_runway, today_iso="2026-11-28", agent_specs={}))
    assert not any(a["code"] == "SHIFT_PARTNER" for a in evaluate_calibrator_alerts(quota_low_partner, today_iso="2026-11-28", agent_specs={}))
    assert not any(a["code"] == "MODEL_SUNSET" for a in evaluate_calibrator_alerts({}, today_iso="2026-10-01", agent_specs={"surgeon": {"targetModel": "argon"}}))

    r1 = maybe_emit_calibrator_relay_notices(env["data_dir"], alerts_low, config_dir=env["cfg_dir"], now_ts=1795800000.0)
    assert r1["ok"] is True and r1["emitted_count"] == len(alerts_low) and r1["error_count"] == 0
    relay_doc = json.loads((env["data_dir"] / "relay_room.json").read_text(encoding="utf-8"))
    assert len(relay_doc["messages"]) == len(alerts_low)
    r2 = maybe_emit_calibrator_relay_notices(env["data_dir"], alerts_low, config_dir=env["cfg_dir"], now_ts=1795800100.0)
    assert r2["emitted_count"] == 0 and r2["skipped_duplicate_count"] == len(alerts_low)


# --- 2. Visual Matrix Runner (visual_matrix.py & CLI) ---


def test_discover_browser_cross_os_and_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for plat, rel in (("linux", "google-chrome"), ("darwin", "Google Chrome"), ("win32", "chrome.exe")):
        fake_bin = tmp_path / plat / rel
        fake_bin.parent.mkdir(parents=True, exist_ok=True)
        fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
        monkeypatch.setattr(vm.sys, "platform", plat)
        monkeypatch.delenv("CHROME_BINARY", raising=False)
        monkeypatch.delenv("BROWSER_BINARY", raising=False)
        monkeypatch.setattr(vm.shutil, "which", lambda n, b=str(fake_bin), r=rel: b if n.startswith(r.split(".")[0].lower().split()[0]) else None)
        assert vm.discover_browser_binary() == str(fake_bin)
    monkeypatch.setattr(vm.sys, "platform", "linux")
    monkeypatch.setattr(vm.shutil, "which", lambda _n: None)
    monkeypatch.setattr(Path, "is_file", lambda _self: False)
    with pytest.raises(vm.BrowserNotFoundError):
        vm.discover_browser_binary()


def test_compose_paired_plate_pure_python_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "PIL", None)
    lp, dp = tmp_path / "card_light_390x844.png", tmp_path / "card_dark_390x844.png"
    lp.write_bytes(_make_png(12, 8, (255, 255, 255, 255)))
    dp.write_bytes(_make_png(10, 14, (10, 20, 30, 255)))
    out = vm.compose_paired_plate(lp, dp)
    assert out.name == "card_390x844__paired.png" and _png_dims(out.read_bytes()) == (22, 14)


def test_visual_matrix_cache_actions_gates_and_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    watch = tmp_path / "app.css"
    watch.write_text("body{color:#111}", encoding="utf-8")
    png_b64 = __import__("base64").b64encode(_make_png(8, 8, (0, 128, 255, 255))).decode("ascii")
    calls = {"renders": 0, "evals": []}

    class FakeCDP:
        def __init__(self, fail_gate: bool = False) -> None:
            self.events: list[dict[str, Any]] = []
            self.fail_gate = fail_gate
        def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 15.0) -> dict[str, Any]:
            if method == "Page.captureScreenshot":
                calls["renders"] += 1
                if self.fail_gate:
                    self.events.append({"method": "Runtime.consoleAPICalled", "params": {"type": "error", "args": [{"value": "boom"}]}})
                return {"data": png_b64}
            return {}
        def wait_event(self, _ev: str, timeout: float = 10.0) -> bool: return True
        def eval_js(self, expr: str, timeout: float = 15.0) -> Any:
            calls["evals"].append(expr)
            if "scrollWidth" in expr:
                return {"sw": 500 if self.fail_gate else 390, "iw": 390, "broken": ["bad.png"] if self.fail_gate else []}
            if "document.querySelector" in expr and "el.click()" not in expr: return True
            if "el.click()" in expr: return True
            return False
        def drain_errors(self, ignore_re: Any = None) -> list[dict[str, Any]]:
            return vm.CDPClient.drain_errors(self, ignore_re)

    fail_mode = {"on": False}
    class FakeBrowser:
        def __init__(self, *_a: Any, **_kw: Any) -> None: pass
        def __enter__(self) -> FakeCDP: return FakeCDP(fail_mode["on"])
        def __exit__(self, *_a: Any) -> None: pass

    monkeypatch.setattr(vm, "discover_browser_binary", lambda _bp=None: "/fake/chrome")
    monkeypatch.setattr(vm, "HeadlessBrowser", FakeBrowser)
    spec = {
        "base_url": "http://127.0.0.1:8765", "watch_paths": [str(watch)],
        "entries": [{"name": "home", "path": "/", "themes": ["light"], "viewports": ["390"], "actions": [{"type": "localStorage", "key": "k", "value": "v"}, {"type": "click", "selector": "#btn"}, {"type": "wait_selector", "selector": "#ok"}, {"type": "wait_ms", "ms": 1}, {"type": "eval", "script": "window.__x=1"}]}],
    }
    spec_p, out_d, cache_d = tmp_path / "spec.json", tmp_path / "out", tmp_path / "cache"
    spec_p.write_text(json.dumps(spec), encoding="utf-8")

    s1 = vm.run_visual_matrix(str(spec_p), out_dir=str(out_d), cache_dir=str(cache_d))
    assert s1["all_passed"] is True and s1["cache_hits"] == 0 and s1["rendered_count"] == 1
    assert any("localStorage.setItem" in e for e in calls["evals"]) and any("window.__x=1" in e for e in calls["evals"])
    s2 = vm.run_visual_matrix(str(spec_p), out_dir=str(out_d), cache_dir=str(cache_d))
    assert s2["cache_hits"] == 1 and s2["rendered_count"] == 0
    watch.write_text("body{color:#222}", encoding="utf-8")
    s3 = vm.run_visual_matrix(str(spec_p), out_dir=str(out_d), cache_dir=str(cache_d))
    assert s3["cache_hits"] == 0 and s3["rendered_count"] == 1
    s4 = vm.run_visual_matrix(str(spec_p), out_dir=str(out_d), cache_dir=str(cache_d), no_cache=True)
    assert s4["cache_hits"] == 0 and s4["rendered_count"] == 1

    fail_mode["on"] = True
    buf = __import__("io").StringIO()
    monkeypatch.setattr(sys, "stdout", buf)
    rc = vm_cli.main(["--spec", str(spec_p), "--out-dir", str(out_d), "--cache-dir", str(cache_d), "--no-cache"])
    out_json = buf.getvalue().strip()
    assert rc == 1 and len(out_json.encode("utf-8")) < 2048
    parsed_cli = json.loads(out_json)
    assert {f["check"] for f in parsed_cli["failures"]} >= {"horizontal_overflow", "broken_image", "console_error"}


def test_managed_server_cleanup_on_exit_and_error() -> None:
    cmd = f"{sys.executable} -c 'import time; time.sleep(30)'"
    with vm.ManagedServer(cmd, "", timeout=2.0) as srv:
        proc = srv.proc
        assert proc is not None and proc.poll() is None
    assert proc.poll() is not None
    with pytest.raises(RuntimeError):
        with vm.ManagedServer(cmd, "", timeout=2.0) as srv2:
            proc2 = srv2.proc
            raise RuntimeError("boom")
    assert proc2.poll() is not None


# --- 3. Praxis Review Bundle (Tool #10) & Seam/Quota Hints ---


def test_praxis_review_bundle_registered_on_both_servers() -> None:
    p_names = [t.name for t in asyncio.run(tools_praxis.praxis_mcp.list_tools())]
    g_names = [t.name for t in asyncio.run(tools_polyglot.polyglot_mcp.list_tools())]
    assert len(p_names) == 13 and "praxis_review_bundle" in p_names and "praxis_cloud_review" in p_names and "praxis_visual_audit" in p_names and "praxis_cloud_plan" in p_names
    assert p_names == g_names


def test_praxis_review_bundle_diff_hygiene_and_security(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_praxis_env(tmp_path, monkeypatch)
    repo = env["proj_dir"] / "demo-repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "Test")
    big_fn = "def big_worker():\n" + "".join(f"    x_{i} = {i}\n" for i in range(105)) + "    return x_0\n"
    filler = "".join(f"CONST_{i} = {i}\n" for i in range(410))
    (repo / "mod.py").write_text(big_fn + filler, encoding="utf-8")
    _git(repo, "add", "mod.py")
    _git(repo, "commit", "-q", "-m", "init")
    (repo / "mod.py").write_text(big_fn.replace("return x_0", "return x_1") + filler, encoding="utf-8")
    (repo / ".env").write_text("SECRET=123\n", encoding="utf-8")

    bad_ref = json.loads(build_praxis_review_bundle(workspace=str(repo), base_ref="--exec=evil"))
    assert bad_ref["ok"] is False and bad_ref["status"] == "INVALID_BASE_REF"

    raw = build_praxis_review_bundle(workspace=str(repo))
    assert len(raw.encode("utf-8")) < 18_000
    bundle = json.loads(raw)
    assert bundle["ok"] is True and bundle["stats"]["sensitive_skipped"] >= 1
    assert bundle["stats"]["files_over_500_lines"] == 1 and bundle["stats"]["long_functions_count"] == 1
    patch_p = Path(bundle["patch_path"])
    assert patch_p.is_file() and (patch_p.stat().st_mode & 0o777) == 0o600
    assert "SECRET=123" not in patch_p.read_text(encoding="utf-8")
    assert any(s["name"] == "big_worker" for s in bundle["touched_files"][0]["touched_symbols"])
    assert not (REPO_ROOT / "scratch").exists()


def test_praxis_inbox_and_claim_seam_and_pool_hints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_praxis_env(tmp_path, monkeypatch)
    repo = env["proj_dir"] / "demo-repo"
    repo.mkdir()
    hq_mod.record_handoff_ticket(env["bg_dir"], full_markdown="# Task 1\nDo work", chars_written=16, repo_slug="demo-repo", title="Task 1", workspace_path=str(repo))

    # Absent quota file -> seam hint present, pool hint omitted
    inbox0 = json.loads(tools_praxis.praxis_handoff_inbox(workspace=str(repo)))
    assert "320" in inbox0["seam_checkpoint_hint"] and "antigravity_pool_hint" not in inbox0

    # Empty & malformed quota files -> pool hint omitted
    qfile = tmp_path / "quota_state.json"
    monkeypatch.setenv("QUOTA_STATE_FILE", str(qfile))
    for bad in ("{}", "{not-json"):
        qfile.write_text(bad, encoding="utf-8")
        res_bad = json.loads(tools_praxis.praxis_handoff_inbox(workspace=str(repo)))
        assert "antigravity_pool_hint" not in res_bad

    # Valid non-empty quota state -> pool hint included on inbox & claim
    qfile.write_text(json.dumps({"pools": {"google": {"count_429": 0}, "claude": {"count_429": 0}}}), encoding="utf-8")
    inbox1 = json.loads(tools_praxis.praxis_handoff_inbox(workspace=str(repo)))
    claim1 = json.loads(tools_praxis.praxis_claim_handoff(handoff_id="demo-repo-01", workspace=str(repo)))
    assert "antigravity_pool_hint" in inbox1 and "320" in inbox1["seam_checkpoint_hint"]
    assert "antigravity_pool_hint" in claim1 and "320" in claim1["seam_checkpoint_hint"]


# --- 4. Expanded Polyglot Outliners ---


def test_polyglot_outline_toml_ps1_c_cpp_and_js_ns(tmp_path: Path) -> None:
    toml_p = tmp_path / "cfg.toml"
    toml_p.write_text('[tool.pytest]\naddopts = "-q"\n[[models]]\nname = "hydrogen"\napi_key = "ghp_secret1234567890"\n', encoding="utf-8")
    t_out = build_polyglot_outline(toml_p)
    assert t_out["language"] == "toml"
    assert {s["kind"] for s in t_out["symbol_items"]} == {"toml_table", "toml_key"}
    api_sig = next(s["signature"] for s in t_out["symbol_items"] if s["name"] == "api_key")
    assert "[REDACTED]" in api_sig and "ghp_" not in api_sig

    ps_p = tmp_path / "deploy.ps1"
    ps_p.write_text("<#\n.SYNOPSIS\nDeploy service\n#>\nfunction Invoke-Deploy {\n  if ($true) { return 1 }\n}\nfilter Select-Fast { $_ }\nclass Runner { [void] Go() {} }\n", encoding="utf-8")
    p_out = build_polyglot_outline(ps_p)
    assert p_out["language"] == "powershell" and "Deploy service" in p_out["summary"]
    assert {s["name"]: s["kind"] for s in p_out["symbol_items"]} == {"Invoke-Deploy": "function", "Select-Fast": "function", "Runner": "class"}

    cpp_p = tmp_path / "engine.cpp"
    cpp_p.write_text('#include <vector>\nnamespace core {\ntypedef struct {\n  int id;\n} Node;\nint declare_only(int a);\nclass Engine {\n  int run(int x,\n          int y) {\n    if (x) { for (int i=0;i<y;i++) { switch(i){ default: break; } } }\n    while (0) {}\n    return x;\n  }\n};\n}\n', encoding="utf-8")
    c_out = build_polyglot_outline(cpp_p)
    assert c_out["imports"] == ["L001 #include <vector>"]
    c_names = {s["name"]: s["kind"] for s in c_out["symbol_items"]}
    assert c_names["core"] == "namespace" and c_names["Node"] == "struct" and c_names["declare_only"] == "prototype" and c_names["Engine"] == "class" and c_names["run"] == "function"
    assert not any(k in c_names for k in ("if", "for", "while", "switch"))

    js_p = tmp_path / "v9.js"
    js_p.write_text("ns.fn = function(a) {\n  return a;\n};\nV9.Mod.fn = (x) => {\n  return x + 1;\n};\nexports.foo = function() {\n  return 0;\n};\n", encoding="utf-8")
    j_out = build_polyglot_outline(js_p)
    assert [s["name"] for s in j_out["symbol_items"]] == ["ns.fn", "V9.Mod.fn", "exports.foo"]


# --- 5. Bounded Check Digest (bounded_check.py & CLI) ---


@pytest.mark.parametrize("runner,cmd,sample,key,expected", [
    ("pytest", ["pytest"], "FAILED t.py::test_a\n=== 3 passed, 1 failed in 0.42s ===\n", "failed", 1),
    ("gotest", ["go", "test"], "--- PASS: TestA (0.01s)\n--- FAIL: TestB (0.02s)\nFAIL\tpkg/x\t0.05s\n", "failed", 1),
    ("vitest", ["vitest"], "FAIL src/a.test.ts\n Test Files  1 failed (1)\n      Tests  2 passed | 1 failed (3)\n   Duration  450ms\n", "failed", 1),
    ("jest", ["jest"], "● Suite > should pass\nTest Suites: 1 failed, 1 total\nTests:       1 failed, 4 passed, 5 total\nTime:        1.2s\n", "passed", 4),
    ("cargotest", ["cargo", "test"], "test a ... FAILED\ntest result: FAILED. 2 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.12s\n", "failed", 1),
    ("tsc", ["tsc"], "src/a.ts(10,5): error TS2322: bad type\nFound 1 error in src/a.ts:10\n", "errors", 1),
    ("lint", ["ruff"], "a.py:3:1: E501 line too long\nFound 1 error.\n", "errors", 1),
    ("lint", ["eslint"], "src/a.js\n  4:2  error  no-unused  no-unused-vars\n✖ 1 problem (1 error, 0 warnings)\n", "errors", 1),
    ("lint", ["cargo", "clippy"], "warning[W01]: unused var\n --> src/lib.rs:5:9\n", "warnings", 1),
    ("lint", ["golangci-lint"], "pkg/a.go:9:2: error: unused var [unused]\n", "errors", 1),
    ("lint", ["clang-tidy"], "src/a.cpp:12:4: warning: use nullptr [modernize-use-nullptr]\n", "warnings", 1),
])
def test_bounded_check_runner_parsers(runner: str, cmd: list[str], sample: str, key: str, expected: int) -> None:
    parsed = parse_check_output(sample, runner="auto", cmd=cmd, exit_code=1)
    assert parsed["runner"] == runner and parsed["counts"][key] == expected and len(parsed["failures"]) >= 1


def test_bounded_check_timeout_scratch_and_ceiling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    res_to = run_bounded_check([sys.executable, "-c", "import time; time.sleep(5)"], timeout=1, log_dir=str(tmp_path / "logs"))
    assert res_to["exit_code"] == TIMEOUT_EXIT_CODE == 124 and res_to["timed_out"] is True
    assert (Path(res_to["log_path"]).stat().st_mode & 0o777) == 0o600

    brain = tmp_path / "brain"
    (brain / "conv_12345678").mkdir(parents=True)
    monkeypatch.setenv("AGY_BRAIN_DIR", str(brain))
    big_fail = "import sys; [print(f'FAILED test_{i} ' + 'x'*120) for i in range(40)]; sys.exit(3)"
    for json_mode in (False, True):
        buf = __import__("io").StringIO()
        monkeypatch.setattr(sys, "stdout", buf)
        rc = bc_cli.main(["--runner", "pytest", "--conv-id", "conv_12345678", *(["--json"] if json_mode else []), "--", sys.executable, "-c", big_fail])
        out = buf.getvalue().rstrip("\n")
        assert rc == 3 and len(out.encode("utf-8")) <= MAX_DIGEST_BYTES == 1500
        if json_mode:
            assert json.loads(out)["exit_code"] == 3
    assert any((brain / "conv_12345678" / "scratch").iterdir()) and not (REPO_ROOT / "scratch").exists()


def test_step4_dual_review_p1_regressions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. C++ extern "C" block & PowerShell here-string trailing whitespace + TOML credential redaction
    ext_cpp = tmp_path / "abi.cpp"
    ext_cpp.write_text('extern "C" {\n  int abi_fn(int a) { return a + 1; }\n}\n', encoding="utf-8")
    assert any(s["name"] == "abi_fn" for s in build_polyglot_outline(ext_cpp)["symbol_items"])

    hs_ps1 = tmp_path / "hs.ps1"
    hs_ps1.write_text('$q = @"   \n}\n"@\nfunction After-Here { return 1 }\n', encoding="utf-8")
    assert [s["name"] for s in build_polyglot_outline(hs_ps1)["symbol_items"]] == ["After-Here"]

    cred_toml = tmp_path / "c.toml"
    cred_toml.write_text('bearer_token = "xyz987"\n', encoding="utf-8")
    assert "[REDACTED]" in build_polyglot_outline(cred_toml)["symbol_items"][0]["signature"]

    # 2. bounded_check non-zero fallback on compile / config errors
    cargo_err = parse_check_output("error[E0425]: cannot find value `x`\n", runner="auto", cmd=["cargo", "test"], exit_code=101)
    tsc_err = parse_check_output("error TS18003: No inputs were found.\n", runner="auto", cmd=["tsc"], exit_code=2)
    assert len(cargo_err["failures"]) >= 1 and len(tsc_err["failures"]) >= 1

    # 3. Empty nested pools JSON does not trigger antigravity_pool_hint
    qfile = tmp_path / "q_empty.json"
    qfile.write_text(json.dumps({"pools": {"google": {}, "claude": {}}}), encoding="utf-8")
    monkeypatch.setattr(cfg, "AGY_BG_DIR", tmp_path)
    monkeypatch.setenv("QUOTA_STATE_FILE", str(qfile))
    assert tools_praxis._detect_antigravity_pool_hint() is None

    # 4. Period switching (last_90d -> current_month) keeps cumulative_steps monotonic
    data_d, bg_d, brain_d, cfg_d = tmp_path / "d", tmp_path / "bg", tmp_path / "br", tmp_path / "cfg"
    for d in (data_d, bg_d, brain_d, cfg_d):
        d.mkdir(parents=True, exist_ok=True)
    cache_rows = {"c1": {"mtime": 1, "size": 1, "day_steps": {"2026-10-15": 200, "2026-11-28": 50}, "day_tokens": {"2026-10-15": 2000, "2026-11-28": 500}}}
    monkeypatch.setattr(stats_mod, "scan_transcript_stats", lambda *_a, **_k: cache_rows)
    monkeypatch.setattr(stats_mod, "load_db_conversations", lambda *_a, **_k: {})
    monkeypatch.setattr(stats_mod, "get_live_quota_and_pool_status", lambda *_a, **_k: {"target_model_allocation": {}, "pools": {"google": {"bucket_weekly": {"remaining_pct": 90.0}}, "claude": {"bucket_weekly": {"remaining_pct": 100.0}}}})
    b90 = stats_mod.build_nexus_stats_bundle(data_dir=data_d, brain_dir=brain_d, db_file=tmp_path / "m.db", config_dir=cfg_d, bg_dir=bg_d, period="last_90d", include_ascii=False)
    bcm = stats_mod.build_nexus_stats_bundle(data_dir=data_d, brain_dir=brain_d, db_file=tmp_path / "m.db", config_dir=cfg_d, bg_dir=bg_d, period="current_month", include_ascii=False)
    assert b90["usage_calibrator"]["quota_projection"]["resets_detected"] == 0
    assert bcm["usage_calibrator"]["quota_projection"]["resets_detected"] == 0
    cal_doc = json.loads((data_d / "quota_calibrator.json").read_text(encoding="utf-8"))
    assert cal_doc["windows"]["google.weekly"]["baseline"]["cumulative_steps"] == 250

