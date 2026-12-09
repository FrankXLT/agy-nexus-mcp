#!/usr/bin/env python3
"""tests/test_v520_wave4_insights.py — v5.2.0 Wave 4 Insights, Probes, Full-Ledger Unused MCPs & Toast VM Contracts."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
import subprocess
from typing import Any

import pytest

from agy_nexus import api_digest, cloud_http, config as cfg, digest_evidence, digest_llm, error_telemetry, relay_bus, stats, telemetry_scanner

REPO_ROOT = Path(__file__).resolve().parents[1]
V9_DIR = REPO_ROOT / "web" / "v9"


def test_wave4_scanner_file_edits_mcp_calls_and_privacy(tmp_path: Path) -> None:
    """Verify CACHE_VERSION==12, depersonalized day_file_edits (.env masked), and exact day_mcp_calls."""
    assert telemetry_scanner.CACHE_VERSION == 12
    assert digest_evidence.safe_module_label("/home/privateuser/agentic_workspace/projects/agy-nexus-mcp/.env") == "[sensitive]"

    brain_dir = tmp_path / "brain"
    bg_dir = tmp_path / "bg"
    logs_dir = brain_dir / "conv-wave4-scan" / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True)
    bg_dir.mkdir(parents=True)

    target_py = "/home/privateuser/agentic_workspace/projects/agy-nexus-mcp/src/agy_nexus/api_digest.py"
    env_file = "/home/privateuser/agentic_workspace/projects/agy-nexus-mcp/.env"
    ts_utc = "2026-12-07T15:00:00Z"
    rows = [
        {
            "type": "PLANNER_RESPONSE",
            "created_at": ts_utc,
            "model": "gemini-4-hydrogen",
            "input_tokens": 500,
            "cache_read_tokens": 2000,
            "output_tokens": 250,
            "tool_calls": [
                {"name": "replace_file_content", "arguments": {"TargetFile": target_py, "ReplacementContent": "a = 1"}},
                {"name": "edit_file", "arguments": {"file_path": target_py, "content": "b = 2"}},
                {"name": "replace_content", "arguments": {"target_file": target_py, "ReplacementText": "c = 3"}},
                {"name": "replace_symbol_body", "arguments": {"AbsolutePath": target_py, "body": "def f(): pass"}},
                {"name": "write_to_file", "arguments": {"TargetFile": target_py, "CodeContent": "d = 4"}},
                {"name": "write_to_file", "arguments": {"TargetFile": env_file, "CodeContent": "SECRET=1"}},
                {"name": "call_mcp_tool", "arguments": {"ServerName": "portainer", "ToolName": "StackList"}},
                {"name": "mcp_serena_find_symbol", "arguments": {"name_path_pattern": "Foo"}},
            ],
        }
    ]
    (logs_dir / "transcript.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    conv_cache = telemetry_scanner.scan_transcript_stats(brain_dir, bg_dir=bg_dir)
    persisted = json.loads((bg_dir / "nexus_stats_cache.json").read_text(encoding="utf-8"))
    assert persisted["cache_version"] == 12
    rec = conv_cache["conv-wave4-scan"]
    assert "/home/privateuser" not in json.dumps(rec["day_file_edits"])
    assert ".env" not in json.dumps(rec["day_file_edits"])
    assert "[sensitive]" not in json.dumps(rec["day_file_edits"])
    assert rec["day_file_edits"] == {"2026-12-07": {"src/agy_nexus/api_digest.py": 5}}
    assert rec["day_mcp_calls"] == {"2026-12-07": {"portainer": 1, "_tool:mcp_serena_find_symbol": 1}}


def test_wave4_hotspots_low_cache_and_full_ledger_unused_mcps(tmp_path: Path) -> None:
    """Verify hotspot clustering, <80% low-cache outliers, and full-ledger (>400 lines) unused MCP accounting."""
    s_iso, e_iso = "2026-12-01", "2026-12-07"
    start_ep = datetime(2026, 12, 1, 0, 0, tzinfo=telemetry_scanner.DISPLAY_TZ).timestamp()
    end_ep = datetime(2026, 12, 7, 23, 59, 59, tzinfo=telemetry_scanner.DISPLAY_TZ).timestamp()
    in_win_ep = datetime(2026, 12, 5, 12, 0, tzinfo=telemetry_scanner.DISPLAY_TZ).timestamp()

    projects_map = {
        "proj-alpha": {"project_id": "proj-alpha", "name": "Alpha App", "workspace_paths": ["/ws/alpha-app"]},
        "proj-beta": {"project_id": "proj-beta", "name": "Beta Tool", "workspace_paths": ["/ws/beta-tool"]},
    }
    db_convs = {
        "sess-a1-1111": {"project_id": "proj-alpha", "workspace": "/ws/alpha-app", "title": "Fix digest"},
        "sess-a2-2222": {"project_id": "proj-alpha", "workspace": "/ws/alpha-app", "title": "Fix toast"},
        "sess-a3-3333": {"project_id": "proj-alpha", "workspace": "/ws/alpha-app", "title": "Tiny edit"},
        "sess-b1-4444": {"project_id": "proj-beta", "workspace": "/ws/beta-tool", "title": "Beta core"},
        "sess-b2-5555": {"project_id": "proj-beta", "workspace": "/ws/beta-tool", "title": "Beta cli"},
    }
    conv_cache = {
        "sess-a1-1111": {
            "day_file_edits": {"2026-12-05": {"src/agy_nexus/api_digest.py": 6}},
            "day_rework": {"2026-12-05": {"edit_ops": 6, "rework_loops": 2, "failed_tool_steps": 1}},
            "day_model_token_splits": {"2026-12-05": {"hydrogen": [600, 400, 50]}},
        },
        "sess-a2-2222": {
            "day_file_edits": {"2026-12-06": {"web/v9/v9_toast.js": 5}},
            "day_rework": {"2026-12-06": {"edit_ops": 5, "rework_loops": 1, "failed_tool_steps": 2}},
            "day_model_token_splits": {"2026-12-06": {"hydrogen": [900, 100, 20]}},
        },
        "sess-a3-3333": {
            "day_file_edits": {"2026-12-06": {"README.md": 2}},
            "day_rework": {"2026-12-06": {"edit_ops": 2, "rework_loops": 0, "failed_tool_steps": 0}},
            "day_model_token_splits": {"2026-12-06": {"hydrogen": [500, 100, 10]}},
        },
        "sess-b1-4444": {
            "day_file_edits": {"2026-12-04": {"src/beta_core.py": 7}},
            "day_rework": {"2026-12-04": {"edit_ops": 7, "rework_loops": 3, "failed_tool_steps": 1}},
            "day_model_token_splits": {"2026-12-04": {"hydrogen": [100, 900, 30]}},
        },
        "sess-b2-5555": {
            "day_file_edits": {"2026-12-04": {"src/beta_cli.py": 4}},
            "day_rework": {"2026-12-04": {"edit_ops": 4, "rework_loops": 0, "failed_tool_steps": 0}},
        },
    }

    hs_global = digest_evidence.collect_window_hotspots(conv_cache, db_convs, projects_map, s_iso, e_iso)
    assert len(hs_global["hotspots"]) >= 4
    for row in hs_global["hotspots"]:
        assert {"project_id", "session_short_id", "module_label", "edit_count", "failed_steps"} <= set(row.keys())
        assert row["edit_count"] >= 4
    hs_scoped = digest_evidence.collect_window_hotspots(conv_cache, db_convs, projects_map, s_iso, e_iso, target_pid="proj-alpha")
    assert len(hs_scoped["hotspots"]) == 2
    assert all(r["project_id"] == "proj-alpha" for r in hs_scoped["hotspots"])

    lc = digest_evidence.collect_low_cache_outliers(conv_cache, db_convs, projects_map, s_iso, e_iso, threshold_pct=80.0)
    assert [o["session_id"] for o in lc["outliers"]] == ["sess-a2-2222", "sess-a1-1111"]
    assert lc["outliers"][0]["cache_hit_pct"] == 10.0
    assert lc["outliers"][1]["cache_hit_pct"] == 40.0

    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True)
    ledger_path = bg_dir / "mcp_telemetry_ledger.jsonl"
    ledger_lines = [
        json.dumps({"ts": in_win_ep, "rpc": "tools/call", "server": "serena", "tool": "mcp_serena_find_symbol", "project_id": "proj-alpha"})
    ]
    ledger_lines.extend(
        json.dumps({"ts": in_win_ep + i * 0.01, "rpc": "tools/call", "server": "agy-nexus-mcp", "tool": "get_nexus_stats", "project_id": "proj-alpha"})
        for i in range(1, 650)
    )
    assert len(ledger_lines) == 650
    ledger_path.write_text("\n".join(ledger_lines) + "\n", encoding="utf-8")

    schema_servers = [
        {"server": "serena", "scope": "global", "schema_kb": 12.0, "tool_count": 10},
        {"server": "agy-nexus-mcp", "scope": "global", "schema_kb": 18.0, "tool_count": 15},
        {"server": "portainer", "scope": "global", "schema_kb": 24.5, "tool_count": 20},
        {"server": "alpha-ws-mcp", "scope": "workspace", "project_id": "proj-alpha", "workspaces": ["/ws/alpha-app"], "schema_kb": 8.5, "tool_count": 5},
        {"server": "beta-ws-mcp", "scope": "workspace", "project_id": "proj-beta", "workspaces": ["/ws/beta-tool"], "schema_kb": 99.0, "tool_count": 12},
    ]
    un_scoped = digest_evidence.collect_unused_mcp_servers(
        bg_dir, tmp_path / "data", conv_cache, db_convs, projects_map, s_iso, e_iso, start_ep, end_ep,
        target_pid="proj-alpha", schema_servers=schema_servers, ledger_path=ledger_path,
    )
    assert un_scoped["called_counts"].get("serena", 0) >= 1
    assert un_scoped["called_counts"].get("agy-nexus-mcp", 0) == 649
    unused_names = [u["server"] for u in un_scoped["unused_mcps"]]
    assert "serena" not in unused_names
    assert "beta-ws-mcp" not in unused_names
    assert set(unused_names) == {"portainer", "alpha-ws-mcp"}
    assert un_scoped["unused_schema_kb"] == 33.0


def test_wave4_startup_probe_vs_active_run_separation(tmp_path: Path) -> None:
    """Verify startup probes are separated from active-run errors while legacy by_category remains intact."""
    brain_dir = tmp_path / "brain"
    bg_dir = tmp_path / "bg"
    brain_dir.mkdir(parents=True)
    bg_dir.mkdir(parents=True)

    now_loc = datetime(2026, 12, 7, 15, 0, tzinfo=telemetry_scanner.DISPLAY_TZ)
    start_d = end_d = now_loc.date()
    ev_ts = now_loc.timestamp() - 60.0
    events = [
        {"ts": ev_ts, "source": "agy_launcher", "category": "auth_budget_offline", "status_code": "401", "detail": "Unauthorized: valid X-Bridge-Token required"},
        {"ts": ev_ts + 1, "source": "agy_launcher", "category": "auth_budget_offline", "status_code": "403", "detail": "cross-origin browser requests are not permitted"},
        {"ts": ev_ts + 2, "source": "agy_launcher", "category": "auth_budget_offline", "status_code": "", "detail": "Path is outside allowed roots"},
        {"ts": ev_ts + 3, "source": "ide_transcript", "category": "provider_overload_5xx", "status_code": "503", "detail": "Upstream provider overloaded", "model_key": "hydrogen"},
        {"ts": ev_ts + 4, "source": "ide_transcript", "category": "timeout_stream_drop", "status_code": "", "detail": "stream interrupted after 45s", "model_key": "hydrogen"},
    ]
    (bg_dir / "error_events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

    conv_cache = {
        "conv-err-1": {
            "last_conv_model": "hydrogen",
            "day_rework": {"2026-12-07": {"edit_ops": 4, "failed_tool_steps": 3}},
        }
    }
    db_convs = {"conv-err-1": {"title": "Active Session"}}

    err_sum = error_telemetry.build_error_summary(
        brain_dir=brain_dir, db_convs=db_convs, quota_info=None, bg_dir=bg_dir,
        start_d=start_d, end_d=end_d, now_loc=now_loc, total_calls=100,
        conv_models={"conv-err-1": "hydrogen"}, persist=False, conv_cache=conv_cache,
    )
    by_cat = {row["key"]: row["count"] for row in err_sum["by_category"]}
    assert by_cat["auth_budget_offline"] == 3
    assert by_cat["provider_overload_5xx"] == 1
    assert by_cat["timeout_stream_drop"] == 1
    assert err_sum["startup_probes"]["count"] == 3
    assert err_sum["active_run_errors"]["count"] == 2
    assert err_sum["active_run_errors"]["failed_tool_steps"] == 3


def _build_mock_digest_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, list[dict[str, Any]]]:
    """Configure an isolated bg_dir, mocked Gemini digest response, and relay publish spy."""
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setenv("GEMINI_API_KEY", "test-digest-key-999")
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "good")
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.delenv("AGY_TRUSTED_PROXIES", raising=False)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)

    published_calls: list[dict[str, Any]] = []
    orig_pub = relay_bus.publish_event

    def _spy_publish(*args: Any, **kwargs: Any) -> dict[str, Any]:
        published_calls.append({"args": args, "kwargs": kwargs})
        return orig_pub(*args, **kwargs)

    monkeypatch.setattr(relay_bus, "publish_event", _spy_publish)
    gemini_json = json.dumps({
        "rework_takeaway": "Repeated edits centered in src/api.py (s1).",
        "error_takeaway": None,
        "mcp_takeaway": "portainer had 0 calls with 24.5 KB schema tax.",
        "change_highlight": "api.py hotspot led rework in Alpha.",
        "project_insights": [{"project_id": "proj-alpha", "rework_takeaway": "Alpha churn centered in src/api.py.", "error_takeaway": None, "mcp_takeaway": "Drop unused portainer (24.5 KB)."}],
    })
    monkeypatch.setattr(
        cloud_http, "post_gemini_generate",
        lambda *_a, **_kw: {"candidates": [{"content": {"parts": [{"text": gemini_json}]}}], "usageMetadata": {"promptTokenCount": 400, "cachedContentTokenCount": 100, "candidatesTokenCount": 80, "thoughtsTokenCount": 20}},
    )
    return bg_dir, published_calls


def test_wave4_llm_schema_word_trim_scoped_api_and_telemetry_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify word-safe trim, Hydrogen responseSchema, retired telemetry_refresh trigger, today/7d bounds & GET API."""
    long_copy = " ".join(["refactor"] * 60)
    trimmed = digest_evidence.trim_insight_copy(long_copy, max_chars=280)
    assert 260 <= len(trimmed) <= 280 and trimmed.endswith("refactor...")
    sent_copy = ("First complete sentence about module churn in api_digest.py across multiple steps. " * 2) + "Second trailing sentence that pushes beyond the 280 character ceiling easily when extended further."
    sent_trimmed = digest_evidence.trim_insight_copy(sent_copy, max_chars=280)
    assert len(sent_trimmed) <= 280 and sent_trimmed.endswith(".")

    ev_sample = {
        "project_id": "proj-alpha", "period": "today", "start_date": "2026-12-07", "end_date": "2026-12-07",
        "sessions_reviewed": 2, "rework_snapshot": {"edit_ops": 8, "rework_loops": 2, "failed_tool_steps": 1, "sessions_with_edits": 2},
        "hotspots": [{"project_name": "Alpha", "session_short_id": "s1", "module_label": "src/api.py", "edit_count": 6, "failed_steps": 1}],
        "low_cache_sessions": [{"project_name": "Alpha", "session_short_id": "s1", "cache_hit_pct": 42.0, "uncached_tokens": 1200, "cached_tokens": 800}],
        "unused_mcps": [{"server": "portainer", "scope": "global", "schema_kb": 24.5, "tool_count": 20}],
        "unused_count": 1, "unused_schema_kb": 24.5,
        "project_slices": {"proj-alpha": {"project_name": "Alpha", "rework_loops": 2, "hotspots": [], "low_cache_sessions": []}},
    }
    payload = digest_llm.build_gemini_generate_payload(ev_sample)
    gen_cfg = payload["generationConfig"]
    assert gen_cfg["responseMimeType"] == "application/json"
    assert "project_insights" in gen_cfg["responseSchema"]["properties"]
    assert "Do NOT repeat headline KPI percentages" in payload["contents"][0]["parts"][0]["text"]

    def _has_forbidden_key(node: Any, bad_key: str = "additionalProperties") -> bool:
        if isinstance(node, dict):
            return bad_key in node or any(_has_forbidden_key(v, bad_key) for v in node.values())
        if isinstance(node, list):
            return any(_has_forbidden_key(v, bad_key) for v in node)
        return False

    assert not _has_forbidden_key(gen_cfg["responseSchema"])
    pi_schema = gen_cfg["responseSchema"]["properties"]["project_insights"]
    assert pi_schema["type"] == "array" and pi_schema["items"]["type"] == "object"
    assert set(pi_schema["items"]["required"]) == {"project_id", "rework_takeaway", "error_takeaway", "mcp_takeaway"}
    assert "JSON array of objects" in payload["contents"][0]["parts"][0]["text"]

    parsed_list = digest_llm.parse_digest_response(json.dumps({
        "rework_takeaway": "Rework centered in api.py.",
        "error_takeaway": None,
        "mcp_takeaway": "Drop unused portainer.",
        "change_highlight": "api.py led rework.",
        "project_insights": [
            {"project_id": "proj-alpha", "rework_takeaway": long_copy, "error_takeaway": "none", "mcp_takeaway": "Drop portainer."},
            {"project_id": "", "rework_takeaway": "Ignored empty id.", "error_takeaway": None, "mcp_takeaway": "x"},
            "bad-item",
        ],
    }))
    assert set(parsed_list["project_insights"].keys()) == {"proj-alpha"}
    assert len(parsed_list["project_insights"]["proj-alpha"]["rework_takeaway"]) <= digest_llm.MAX_PROJECT_TAKEAWAY_CHARS
    assert parsed_list["project_insights"]["proj-alpha"]["error_takeaway"] is None

    parsed_dict = digest_llm.parse_digest_response(json.dumps({
        "rework_takeaway": "Rework centered in api.py.",
        "error_takeaway": "503 overload",
        "mcp_takeaway": "Drop unused portainer.",
        "change_highlight": "api.py led rework.",
        "project_insights": {
            "proj-beta": {"rework_takeaway": "Legacy dict insight.", "error_takeaway": "timeout", "mcp_takeaway": "Idle mcp."},
        },
    }))
    assert parsed_dict["project_insights"]["proj-beta"] == {
        "rework_takeaway": "Legacy dict insight.",
        "error_takeaway": "timeout",
        "mcp_takeaway": "Idle mcp.",
    }
    capped = digest_llm.sanitize_project_insights(
        [{"project_id": f"proj.{i}.nxl_{'a' * 20}.{'x' * 90}", "rework_takeaway": "ok", "error_takeaway": None, "mcp_takeaway": "ok"} for i in range(20)]
    )
    assert len(capped) == digest_llm.MAX_PROJECT_INSIGHTS
    assert all(len(k) <= 80 and "nxl_" not in k for k in capped)

    bg_dir, published_calls = _build_mock_digest_env(tmp_path, monkeypatch)
    bundle = {"kpis": {"total_conversations": 2, "window_steps": 12}, "rework_summary": {"edit_ops": 8, "rework_loops": 2, "failed_tool_steps": 1, "sessions_with_edits": 2}}
    res_manual = api_digest.evaluate_digest_once(bundle=bundle, force=True, bg_dir=bg_dir, project_id="proj-alpha", period="today")
    assert res_manual["status"] == "ok" and res_manual["period"] == "today"
    assert published_calls == []
    assert "telemetry_refresh" not in relay_bus.TRIGGER_KEYS
    assert relay_bus.list_notices(bg_dir=bg_dir) == []

    with api_digest._locked_state(bg_dir) as (st, _p):
        st["last_checked_at"] = "2020-01-01T00:00:00Z"
        st["last_evaluated_at"] = st["evaluated_at"] = "2020-01-01T00:00:00Z"
    bundle_sched = {"kpis": {"total_conversations": 5, "window_steps": 25}, "rework_summary": {"edit_ops": 14, "rework_loops": 3, "failed_tool_steps": 1, "sessions_with_edits": 3}}
    res_sched = api_digest.evaluate_digest_once(bundle=bundle_sched, force=False, trigger_source="scheduled", bg_dir=bg_dir, project_id="proj-alpha", period="today")
    assert res_sched["status"] == "off" and res_sched["skipped"] is True and published_calls == []

    anchor = date(2026, 12, 7)
    t_s, t_e, _, t_pk, *_ = stats._resolve_window_bounds("today", "", "", 0, "", anchor)
    w_s, w_e, _, w_pk, *_ = stats._resolve_window_bounds("7d", "", "", 0, "", anchor)
    assert (t_s, t_e, t_pk) == (anchor, anchor, "today")
    assert (w_s, w_e, w_pk) == (anchor - timedelta(days=6), anchor, "last_7d")

    sent: list[dict[str, Any]] = []

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    async def _receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {"type": "http", "method": "GET", "query_string": b"project_id=proj-alpha&period=7d", "client": ("127.0.0.1", 50000)}
    asyncio.run(api_digest.handle_digest_api_request([(b"x-nexus-passphrase", b"good")], "GET", _receive, _send, scope=scope))
    assert sent[0]["status"] == 200
    body = json.loads(sent[1]["body"])
    assert body["locked"] is False and body["project_id"] == "proj-alpha" and body["period"] == "7d"


def _setup_vm_harness(load_paths: list[str] | None = None) -> str:
    """Build the Node VM preamble with DOM, localStorage, fetch/SSE mocks, and V9 stubs."""
    paths = load_paths or [str(V9_DIR / f) for f in (
        "v9_state.js", "v9_analytics_state.js", "v9_catalog_banner.js", "v9_demo_recent.js",
        "v9_efficiency_card.js", "v9_errors_card.js", "v9_analytics.js", "v9_toast.js", "v9_notifications.js",
    )]
    return rf"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, docEv = {{}}, winEv = {{}}, store = {{}};
let liveToastInnerHtmlWrites = 0;
function mkEl(tag = "div", id = "") {{
  const cls = new Set(), attrs = {{}}, ev = {{}};
  let _id = id || "";
  const node = {{
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, parentNode: null, children: [], _ev: ev,
    get id() {{ return _id; }},
    set id(v) {{ _id = String(v || ""); if (_id) elems[_id] = node; }},
    style: {{ removeProperty() {{}} }}, dataset: {{}}, value: "", checked: false, open: false, hidden: false, disabled: false, _text: "", _html: "",
    get options() {{ return this.children.filter((c) => c.tagName === "OPTION"); }},
    get className() {{ return Array.from(cls).join(" "); }},
    set className(v) {{ cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); }},
    get textContent() {{ return this._text || this.children.map((c) => c.textContent || "").join(""); }},
    set textContent(v) {{ this._text = String(v ?? ""); this.children = []; }},
    get innerHTML() {{ return this._html; }},
    set innerHTML(v) {{
      if (this.id === "v9LiveToast" || (elems.v9LiveToast && elems.v9LiveToast.contains(this))) liveToastInnerHtmlWrites += 1;
      this._html = String(v ?? ""); this._text = ""; this.children = [];
    }},
    classList: {{
      add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)),
      contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))),
    }},
    setAttribute(k, v) {{ const s = String(v); attrs[k] = s; if (k === "id") {{ node.id = s; elems[s] = node; }} if (k === "class") node.className = s; }},
    getAttribute(k) {{ return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); }},
    removeAttribute(k) {{ delete attrs[k]; }},
    append(...a) {{ a.forEach((c) => node.appendChild(c)); }},
    appendChild(c) {{ if (!c) return c; c.parentElement = c.parentNode = node; node.children.push(c); return c; }},
    addEventListener(t, fn) {{ (ev[t] = ev[t] || []).push(fn); }},
    removeEventListener(t, fn) {{ if (ev[t]) ev[t] = ev[t].filter((f) => f !== fn); }},
    dispatchEvent(e) {{
      let stop = false, cur = node;
      const o = Object.assign({{ target: node, bubbles: true, preventDefault() {{}}, stopPropagation() {{ stop = true; }} }}, e || {{}});
      while (cur && !stop) {{ o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; }}
    }},
    click() {{ node.dispatchEvent({{ type: "click", target: node }}); }},
    closest(s) {{
      const hit = (n) => (s === "#v9EfficiencyInsightsBtn" && n.id === "v9EfficiencyInsightsBtn") || (s === "[data-hotspot-session]" && n.getAttribute("data-hotspot-session") !== null);
      let cur = node; while (cur) {{ if (hit(cur)) return cur; cur = cur.parentElement; }} return null;
    }},
    contains(o) {{ let cur = o; while (cur) {{ if (cur === node) return true; cur = cur.parentElement; }} return false; }},
    querySelectorAll(s) {{
      const out = [], walk = (r) => {{ for (const c of (r.children || [])) {{ if ((s.startsWith(".") && c.classList?.contains?.(s.slice(1))) || (s.startsWith("[") && c.getAttribute?.(s.slice(1, -1)) !== null)) out.push(c); walk(c); }} }};
      walk(node); return out;
    }},
    querySelector(s) {{ return node.querySelectorAll(s)[0] || null; }},
    scrollIntoView() {{}},
  }};
  if (id) {{ attrs.id = id; elems[id] = node; }}
  return node;
}}
const body = mkEl("body", "v9Body");
const document = {{
  documentElement: mkEl("html", ""), body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), querySelectorAll: () => [],
  addEventListener: (t, fn) => {{ (docEv[t] = docEv[t] || []).push(fn); }}, dispatchEvent: (e) => {{ (docEv[e.type] || []).forEach((f) => f(e)); }},
}};
const fetchCalls = [];
const ssePayload = {{ id: "ntc_wave4_1", event: "build_status", title: "Analytics & KPI Insights Updated", body: "src/api.py hotspot refreshed", url: "/web#analytics", data: {{ focus_target: "v9EfficiencyCard" }} }};
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, AbortController, Headers, TextDecoder,
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  navigator: {{}}, location: {{ search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" }}, history: {{ replaceState() {{}} }}, document,
  matchMedia: (q) => ({{ matches: String(q).includes("reduced-motion") }}),
  addEventListener: (t, fn) => {{ (winEv[t] = winEv[t] || []).push(fn); }}, removeEventListener: (t, fn) => {{ if (winEv[t]) winEv[t] = winEv[t].filter((f) => f !== fn); }},
  dispatchEvent: (e) => {{ (winEv[e.type] || []).forEach((f) => f(e)); }},
  setTimeout, clearTimeout, setInterval, clearInterval, requestAnimationFrame: (fn) => fn(),
  fetch: async (url, opts) => {{
    fetchCalls.push({{ url: String(url), opts: opts || {{}} }});
    if (String(url).includes("/web/api/notifications/events")) return {{ ok: true, status: 200, text: async () => "event: notice\ndata: " + JSON.stringify(ssePayload) + "\n\n" }};
    return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
  }},
}};
ctx.window = ctx.globalThis = ctx;
{json.dumps(paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, "utf8"), ctx));
const V9 = ctx.AgyV9;
["v9EfficiencyCard", "v9ErrorsCard", "v9WireCard", "v9WireSub", "v9WireClientHost", "v9WireCallsHost", "v9WireCallsDrawer", "v9ProjCard", "v9AnalyticsSessionSelect", "v9NoticeWrap", "v9NoticeBtn", "v9NoticeBadge", "v9NoticeDismissAllBtn", "v9NoticeEmpty", "v9LiveAlertsHost"].forEach((id) => body.appendChild(mkEl("div", id)));
const inspectorCalls = [], reloadCalls = [], viewSwitches = [];
Object.assign(V9.state, {{ demoMode: false, unlocked: true, sessionUnlocked: true, passphrase: "good", cockpitView: "docs", soloProject: "" }});
V9.openProjectAnalytics = (pid) => {{ inspectorCalls.push({{ pid, sid: V9.state.selectedSession }}); }};
V9.reloadStats = (opts) => {{ reloadCalls.push(opts); }};
V9.switchView = (v) => {{ viewSwitches.push(v); V9.state.cockpitView = v; }};
V9.getSeriesColor = () => "#2563EB";
V9.fmtBytes = (b) => b + " B";
"""


def test_wave4_frontend_efficiency_errors_wire_and_toast_vm(tmp_path: Path) -> None:
    """Verify v5.2.1 EfficiencyCard, openSessionInspector, ErrorsCard, collapsed Wire table, and build_status SSE notice."""
    assert "v9EfficiencyDigestBox" not in (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert "v9EfficiencyDigestBox" not in (V9_DIR / "v9_efficiency_card.js").read_text(encoding="utf-8")

    script = _setup_vm_harness() + rf"""
V9.EfficiencyCard.render({{ kpis: {{ window_steps: 10, window_tool_calls: 5 }}, rework_summary: {{ edit_ops: 0, rework_loops: 0, failed_tool_steps: 0 }}, api_digest: {{ last_status: "never", rework_takeaway: "", hotspots: [], low_cache_sessions: [] }} }});
const zeroHtml = elems.v9EfficiencyCard.innerHTML;
const hasDigestBox = Boolean(document.getElementById("v9EfficiencyDigestBox")) || zeroHtml.includes("v9EfficiencyDigestBox");
const hasSyncBtn = zeroHtml.includes("v9EfficiencyInsightsBtn");
const collapsedAtZero = !zeroHtml.includes("v9EfficiencyHotspotsStrip");
const richBundle = {{
  kpis: {{ window_steps: 40, window_tool_calls: 30 }},
  rework_summary: {{ edit_ops: 12, unique_files_edited: 2, rework_loops: 3, failed_tool_steps: 2, read_bytes: 20480 }},
  error_summary: {{ total_errors: 2, total_calls: 30, success_rate_pct: 93.33, by_category: [{{ key: "provider_overload_5xx", count: 2, pct_of_calls: 6.67, sources: ["ide_transcript"], top_models: [{{ label: "Hydrogen 4" }}], last_seen_ts: 1700000000 }}], active_run_errors: {{ count: 2, failed_tool_steps: 2 }}, startup_probes: {{ count: 5 }}, stream_drops: {{ total: 0, by_hop: {{}} }}, canceled_interrupted: {{ total: 0 }}, daily_stacked: [] }},
  wire_telemetry: {{ total_recorded_calls: 4, avg_kb: 1.5, max_kb: 3.0, budget_compliance_pct: 100, by_product: {{}}, protocol_handshakes: {{ calls: 1, bytes: 1024, tools_list_kb: 24.5, mcp_servers: [{{ server: "portainer", scope: "global", tool_count: 20, schema_kb: 24.5 }}] }}, recent_calls: [] }},
  api_digest: {{ last_status: "ok", last_evaluated_at: "2026-12-07T15:00:00Z", model_label: "Hydrogen 4", rework_takeaway: "src/api.py hotspot led rework.", error_takeaway: "2 active 5xx errors separated from 5 startup probes.", mcp_takeaway: "portainer had 0 calls with 24.5 KB schema tax.", hotspots: [{{ project_id: "proj-alpha", project_name: "Alpha", session_id: "sess-a1-1111", session_short_id: "sess-a1-", module_label: "src/api.py", edit_count: 6, failed_steps: 2 }}], low_cache_sessions: [{{ project_id: "proj-alpha", session_id: "sess-a2-2222", session_short_id: "sess-a2-", cache_hit_pct: 40.0 }}], unused_mcps: [{{ server: "portainer", scope: "global", schema_kb: 24.5, tool_count: 20 }}], unused_count: 1, unused_schema_kb: 24.5 }},
}};
V9.EfficiencyCard.render(richBundle);
const effHtml = elems.v9EfficiencyCard.innerHTML;
V9.openSessionInspector("proj-alpha", "sess-a1-1111", {{ reason: "rework_hotspot" }});
const errInsight = mkEl("p", "v9ErrorInsight"); errInsight.innerHTML = "[Hydrogen 4] stale dump"; body.appendChild(errInsight);
V9.ErrorsCard.render(richBundle);
const errHtml = elems.v9ErrorsCard.innerHTML;
const errInsightHidden = errInsight.classList.contains("hidden");
const errInsightHtml = errInsight.innerHTML;
V9.Analytics.renderWireSection(richBundle);
const wireHtml = elems.v9WireClientHost.innerHTML;
const showAllBtn = mkEl("button", "v9WireShowAllBtn");
elems.v9WireClientHost.appendChild(showAllBtn);
showAllBtn.click();
const wireExpandedHtml = elems.v9WireClientHost.innerHTML;
(async () => {{
  V9.Notifications.startSSE();
  await new Promise((r) => setTimeout(r, 20));
  V9.Notifications.stopSSE();
  const badgeText = elems.v9NoticeBadge.textContent, badgeVisible = !elems.v9NoticeBadge.classList.contains("hidden");
  const toastEl = elems.v9LiveToast, toastVisible = Boolean(toastEl && !toastEl.classList.contains("hidden"));
  const toastTitle = toastEl?.querySelector(".v9-live-toast-title")?.textContent || "";
  toastEl?.querySelector(".v9-live-toast-action")?.click();
  await new Promise((r) => setTimeout(r, 50));
  console.log(JSON.stringify({{ hasDigestBox, hasSyncBtn, collapsedAtZero, hasHotspotStrip: effHtml.includes("v9EfficiencyHotspotsStrip"), effHtml, inspectorCalls, errHtml, errInsightHidden, errInsightHtml, wireHtml, wireExpandedHtml, reloadCount: reloadCalls.length, badgeText, badgeVisible, toastVisible, toastTitle, liveToastInnerHtmlWrites, viewSwitches, afterDismissBadge: elems.v9NoticeBadge.textContent, hasPulse: elems.v9EfficiencyCard.classList.contains("v9-kpi-pulse"), dismissPosted: fetchCalls.some((c) => c.url.includes("/web/api/notifications/dismiss")) }}));
  process.exit(0);
}})();
"""
    probe = tmp_path / "wave4_vm.cjs"
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    out = json.loads(proc.stdout.strip().splitlines()[-1])

    assert out["hasDigestBox"] is False and out["hasSyncBtn"] is False and out["collapsedAtZero"] is True and out["hasHotspotStrip"] is False
    assert 'id="v9ReworkInsight"' not in out["effHtml"] and 'class="v9-eff-table"' not in out["effHtml"]
    assert "v9-eff-inspect-btn" not in out["effHtml"] and "v9-hotspot-pill" not in out["effHtml"]
    assert "First-Pass Clean %" in out["effHtml"] and "Tool Success %" in out["effHtml"]
    assert out["inspectorCalls"] == [{"pid": "proj-alpha", "sid": "sess-a1-1111"}]
    assert re.search(r'class="v9-err-summary-strip\b[^"]*"', out["errHtml"]) and "v9-err-stat-strip" in out["errHtml"]
    assert "Active-Run Errors" in out["errHtml"] and "Stream Drops" in out["errHtml"]
    assert "Startup Auth Probes (Excluded)" in out["errHtml"] and "Canceled" in out["errHtml"]
    assert out["errInsightHidden"] is True and out["errInsightHtml"] == "" and "[Hydrogen 4]" not in out["errHtml"]
    assert 'class="v9-wire-loaded-card"' in out["wireHtml"] and "Configured IDE MCP Servers" in out["wireHtml"]
    assert "Show All 1" in out["wireHtml"] and "<tr>" not in out["wireHtml"]
    assert "v9-wire-unused-badge" not in out["wireHtml"] and "Unused in Window" not in out["wireHtml"]
    assert "Window Calls" not in out["wireHtml"] and "portainer had 0 calls with 24.5 KB schema tax." not in out["wireHtml"]
    assert "Collapse" in out["wireExpandedHtml"] and "portainer" in out["wireExpandedHtml"]
    for col in ("Server", "Scope", "Tools", "Schema KB"):
        assert col in out["wireExpandedHtml"]
    assert "v9-wire-unused-badge" not in out["wireExpandedHtml"] and "Unused in Window" not in out["wireExpandedHtml"]
    assert "Window Calls" not in out["wireExpandedHtml"] and "portainer had 0 calls with 24.5 KB schema tax." not in out["wireExpandedHtml"]
    assert out["reloadCount"] == 1 and out["badgeVisible"] is True and out["badgeText"] == "1"
    assert out["toastVisible"] is True and out["toastTitle"] == "Analytics & KPI card details updated" and out["liveToastInnerHtmlWrites"] == 0
    assert out["viewSwitches"] == ["analytics"] and out["afterDismissBadge"] == "0" and out["dismissPosted"] is True and out["hasPulse"] is True
