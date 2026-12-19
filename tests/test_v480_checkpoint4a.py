"""tests/test_v480_checkpoint4a.py — AGY-Nexus v4.8A Checkpoint 4A Verification Suite."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    ast_slicer, config as cfg, git_bounds, handoff_queue, handoff_queue_store, handoff_templates,
    lane_guard, lease_policy, polyglot_index, polyglot_outline, praxis_guards, praxis_relay,
    project_groups, relay_schema, relay_store, relay_symbol_check, routing as routing_mod,
    session_leases, sessions as sess_mod, target_resolver, tools_praxis, tools_relay,
    tools_workspace, virtual_uris, wire_schemas, workflow_gate, workspace as ws_mod,
)

_SYNTHETIC_PROJECTS: dict[str, dict[str, str]] = {
    "10000000-0000-4000-8000-000000000001": {"name": "Alpha Core", "slug": "alpha-core"},
    "10000000-0000-4000-8000-000000000002": {"name": "Beta Platform", "slug": "beta-platform"},
    "10000000-0000-4000-8000-000000000003": {"name": "Gamma Docs", "slug": "gamma-docs"},
}


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Isolate AGY dirs, SQLite DB, project manifests, and Polyglot cache inside tmp_path."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, workbooks_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "workbooks", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, workbooks_dir, cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, "
        "status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)"
    )
    con.commit()
    con.close()

    attrs: dict[str, Any] = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": workbooks_dir,
        "AGY_CONFIGURATION_DIR": cfg_ws_dir, "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir,
        "STATE_FILE": tmp_path / "session_state.json",
    }
    mods = (
        cfg, lane_guard, lease_policy, project_groups, session_leases, relay_store, relay_schema, relay_symbol_check, tools_relay,
        handoff_queue, handoff_queue_store, praxis_relay, praxis_guards, tools_praxis,
        target_resolver, sess_mod, routing_mod, workflow_gate, polyglot_index,
        virtual_uris, ws_mod, tools_workspace, wire_schemas,
    )
    for mod in mods:
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.delenv("AGY_PROJECT_GROUPS_FILE", raising=False)
    for pid, meta in _SYNTHETIC_PROJECTS.items():
        p_ws = proj_dir / str(meta["slug"])
        p_ws.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": meta["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{p_ws}"}}]}}),
            encoding="utf-8",
        )
    project_groups.set_project_group("core", list(_SYNTHETIC_PROJECTS), label="Core", data_dir=data_dir)
    monkeypatch.setattr(
        cfg,
        "SESSION_STATE",
        {
            "unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [],
            "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0,
            "session_workspace_map": {}, "session_workspace_uris_map": {}, "session_project_map": {},
            "session_project_name_map": {}, "session_title_map": {}, "session_index_map": {},
        },
    )
    polyglot_index._MEM_INDEX_CACHE.clear()
    return {"data": data_dir, "brain": brain_dir, "bg": bg_dir, "projects": proj_dir, "cfg": cfg_dir, "db": db_file}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _init_git_repo(repo: Path) -> str:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test Bot")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "web" / "v9" / "dist").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "app.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")
    (repo / "web" / "v9" / "dist" / "bundle.js").write_text("var a=1;\n", encoding="utf-8")
    (repo / "app.min.js").write_text("var b=1;\n", encoding="utf-8")
    (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    (repo / "web" / "demo_snapshot.js").write_text("window.DEMO={};\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")
    return _git(repo, "rev-parse", "HEAD")


# ---------------------------------------------------------------------------
# Pillar 1 — Single-Symbol AST Slicer, Workspace Selectors & Relay Staleness
# ---------------------------------------------------------------------------


def test_pillar1_ast_slicer_crlf_css_and_hash_invariance(tmp_path: Path) -> None:
    """Verify O(1) CRLF byte slicing, CSS #fff vs comment stripping, and AST hash invariance."""
    py_path = tmp_path / "sample.py"
    py_text = "def sibling_fn(n):\r\n    return n * 2\r\n\r\ndef target_fn(x):\r\n    # initial comment\r\n    return x + 1\r\n"
    py_path.write_bytes(py_text.encode("utf-8"))
    raw_py = py_path.read_bytes()
    ol_py = polyglot_outline.build_polyglot_outline(py_path, include_callers=False)
    syms_py = {s["name"]: s for s in ol_py["symbol_items"]}
    assert "target_fn" in syms_py and syms_py["target_fn"]["start_byte"] < syms_py["target_fn"]["end_byte"]

    sliced_py = ast_slicer.slice_symbol_from_file(py_path, syms_py["target_fn"], rel_path="sample.py")
    assert sliced_py["ok"] is True and sliced_py["mode"] == "polyglot_symbol"
    assert raw_py[sliced_py["start_byte"]:sliced_py["end_byte"]].decode("utf-8").startswith("def target_fn(x):\r\n")
    h_orig = syms_py["target_fn"]["body_ast_hash"]

    py_edited_other = (
        "def sibling_fn(n):\r\n    return n * 99 + 7\r\n\r\n\r\n# extra separator\r\n"
        "def target_fn(x):\r\n    # changed comment only\r\n\r\n    return x + 1\r\n"
    )
    py_path.write_bytes(py_edited_other.encode("utf-8"))
    ol_py2 = polyglot_outline.build_polyglot_outline(py_path, include_callers=False)
    assert {s["name"]: s["body_ast_hash"] for s in ol_py2["symbol_items"]}["target_fn"] == h_orig

    py_path.write_bytes(py_edited_other.replace("return x + 1", "return x + 42").encode("utf-8"))
    ol_py3 = polyglot_outline.build_polyglot_outline(py_path, include_callers=False)
    assert {s["name"]: s["body_ast_hash"] for s in ol_py3["symbol_items"]}["target_fn"] != h_orig

    css_path = tmp_path / "theme.css"
    css_raw = b".card {\r\n  /* card border */\r\n  color: #fff;\r\n}\r\n"
    css_path.write_bytes(css_raw)
    ol_css = polyglot_outline.build_polyglot_outline(css_path, include_callers=False)
    card_sym = {s["name"]: s for s in ol_css["symbol_items"]}[".card"]
    sliced_css = ast_slicer.slice_symbol_from_file(css_path, card_sym, rel_path="theme.css")
    assert sliced_css["ok"] is True and "#fff" in sliced_css["content"]
    assert css_raw[sliced_css["start_byte"]:sliced_css["end_byte"]] == css_raw

    h_css_a = ast_slicer.compute_normalized_block_hash(b".card { /* a */ color: #fff; }", lang="css")
    h_css_b = ast_slicer.compute_normalized_block_hash(b".card {\r\n  /* other comment */\r\n  color: #fff;\r\n}", lang="css")
    h_css_c = ast_slicer.compute_normalized_block_hash(b".card { color: #eee; }", lang="css")
    assert h_css_a == h_css_b and h_css_a != h_css_c


def test_pillar1_polyglot_symbol_and_ask_workspace_selectors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify polyglot_outline/symbol (<2KB, SYMBOL_NOT_FOUND) and ask_workspace_readonly selectors + guards."""
    env = _setup_isolated_env(tmp_path, monkeypatch)
    ws = env["projects"] / "demo-repo"
    ws.mkdir(parents=True)
    demo_pid, demo_cid = "demo-repo-0000-0000-0000-000000000001", "22222222-2222-4222-8222-222222222222"
    (env["cfg"] / "projects" / f"{demo_pid}.json").write_text(
        json.dumps({"id": demo_pid, "name": "Demo Repo", "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws}"}}]}}),
        encoding="utf-8",
    )
    (env["brain"] / demo_cid).mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(env["db"])) as con:
        con.execute(
            "INSERT INTO conversation_summaries VALUES (?, 'Demo Session', ?, 'IDLE', 1, '2026-12-03T12:00:00Z', 0, 0, ?)",
            (demo_cid, demo_pid, json.dumps([f"file://{ws}"])),
        )
        con.commit()
    demo_tok = session_leases.issue_session_lease(
        env["bg"], project_id=demo_pid, session_id=demo_cid, project_name="Demo Repo",
    )["token"]
    assert demo_tok.startswith("nxl_")

    (tmp_path / "outside.py").write_text("def secret():\n    return 'nope'\n", encoding="utf-8")
    (ws / ".env").write_text("API_KEY=secret_value\n", encoding="utf-8")
    (ws / "mod.py").write_text(
        "\n".join(f"# pad {i}" for i in range(1, 10))
        + "\nclass Box:\n    def method(self, v):\n        return v + 1\n\ndef target_fn(a):\n    return a * 3\n",
        encoding="utf-8",
    )

    out_outline = polyglot_index.polyglot_file_outline("mod.py", workspace=str(ws), symbol="target_fn")
    assert out_outline["ok"] is True and out_outline["mode"] == "polyglot_symbol"
    assert len(json.dumps(out_outline).encode("utf-8")) < 2048 and "return a * 3" in out_outline["content"]

    out_sym = polyglot_index.polyglot_symbol("mod.py", "Box.method", workspace=str(ws))
    assert out_sym["ok"] is True and out_sym["mode"] == "polyglot_symbol"
    assert len(json.dumps(out_sym).encode("utf-8")) < 2048

    missing = polyglot_index.polyglot_file_outline("mod.py", workspace=str(ws), symbol="missing_fn")
    assert missing["ok"] is False and missing["error_code"] == "SYMBOL_NOT_FOUND"
    assert "target_fn" in missing["available_symbols"]

    for selector, sym_kw in (("mod.py", "target_fn"), ("symbol:mod.py#target_fn", ""), ("mod.py#target_fn", ""), ("mod.py::target_fn", "")):
        doc = json.loads(tools_workspace.ask_workspace_readonly("inspect", file_subpath=selector, symbol=sym_kw, workspace=str(ws), lease_token=demo_tok))
        entry = doc["file_details"]
        assert entry["ok"] is True and entry["mode"] == "polyglot_symbol"
        assert len(json.dumps(entry).encode("utf-8")) < 2048 and "return a * 3" in entry["content"]

    span_doc = json.loads(tools_workspace.ask_workspace_readonly("lines", file_subpath="mod.py#L10-L14", workspace=str(ws), lease_token=demo_tok))
    span_entry = span_doc["file_details"]
    assert span_entry.get("mode") != "polyglot_symbol" and "class Box:" in span_entry.get("content", "")

    for bad_sel in ("../outside.py#secret", "symbol:../outside.py#secret", ".env#API_KEY", "symbol:.env#API_KEY"):
        bad_doc = json.loads(tools_workspace.ask_workspace_readonly("blocked", file_subpath=bad_sel, workspace=str(ws), lease_token=demo_tok))
        bad_entry = bad_doc.get("file_details") if "file_details" in bad_doc else bad_doc
        assert bad_entry.get("ok") is False or "Access denied" in str(bad_entry.get("error", ""))


def test_pillar1_relay_symbol_hash_and_stale_detection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify post_relay_message auto-hashes symbols, tracks [STALE SYMBOL], and rejects bare path_span."""
    env = _setup_isolated_env(tmp_path, monkeypatch)
    sender_slug, receiver_slug = "alpha-core", "beta-platform"
    by_slug = {str(meta["slug"]): (pid, str(meta["name"])) for pid, meta in _SYNTHETIC_PROJECTS.items()}
    sender_pid, sender_name = by_slug[sender_slug]
    receiver_pid, receiver_name = by_slug[receiver_slug]
    sender_tok = session_leases.issue_session_lease(
        env["bg"], project_id=sender_pid, session_id="33333333-3333-4333-8333-333333333333", project_name=sender_name, scope="read_write",
    )["token"]
    receiver_tok = session_leases.issue_session_lease(
        env["bg"], project_id=receiver_pid, session_id="44444444-4444-4444-8444-444444444444", project_name=receiver_name,
    )["token"]
    assert sender_tok.startswith("nxl_") and receiver_tok.startswith("nxl_")

    mod_file = env["projects"] / sender_slug / "mod.py"
    mod_file.write_text("def sibling_fn():\n    return 1\n\ndef target_fn(x):\n    return x + 10\n", encoding="utf-8")

    bad_res = json.loads(tools_relay.post_relay_message(
        caller_project=sender_slug, to=f"@{receiver_slug}", kind="FYI", area="ast-slice",
        summary="Missing line span without symbol", what_and_why="Plain prose explaining the change cleanly.",
        references=[{"repo_commit": f"{sender_slug}@1234567", "path_span": "mod.py"}], lease_token=sender_tok,
    ))
    assert bad_res["ok"] is False and bad_res["status"] == "RELAY_SCHEMA_INVALID"

    posted = json.loads(tools_relay.post_relay_message(
        caller_project=sender_slug, to=f"@{receiver_slug}", kind="FYI", area="ast-slice",
        summary="Symbol reference auto-hash check", what_and_why="Plain prose explaining the symbol change.",
        references=[{"repo_commit": f"{sender_slug}@1234567", "path_span": "mod.py", "symbol": "target_fn"}],
        lease_token=sender_tok,
    ))
    assert posted["ok"] is True
    msg_id = posted["message"]["id"]
    ref_posted = posted["message"]["references"][0]
    assert ref_posted["body_ast_hash"] and ref_posted["path_span"].startswith("mod.py#L")

    mod_file.write_text("def sibling_fn():\n    return 99\n\n# comment\n\ndef target_fn(x):\n    return x + 10\n", encoding="utf-8")
    fresh_read = json.loads(tools_relay.read_relay_messages(caller_project=receiver_slug, ids=[msg_id], lease_token=receiver_tok))
    assert fresh_read["messages"][0]["references"][0]["symbol_stale"] is False

    mod_file.write_text("def sibling_fn():\n    return 99\n\ndef target_fn(x):\n    return x + 999\n", encoding="utf-8")
    stale_nexus = json.loads(tools_relay.read_relay_messages(caller_project=receiver_slug, ids=[msg_id], lease_token=receiver_tok))
    stale_ref = stale_nexus["messages"][0]["references"][0]
    assert stale_ref["symbol_stale"] is True and stale_ref["stale_label"] == "[STALE SYMBOL]"

    stale_praxis = json.loads(praxis_relay.praxis_read_relay_impl(ids=[msg_id], workspace=str(env["projects"] / receiver_slug)))
    praxis_ref = stale_praxis["messages"][0]["references"][0]
    assert praxis_ref["symbol_stale"] is True and praxis_ref["stale_label"] == "[STALE SYMBOL]"
    assert any("[STALE SYMBOL]" in w for w in stale_praxis.get("stale_symbol_warnings", []))


# ---------------------------------------------------------------------------
# Pillar 2 — Hydrogen-First Routing & Mid-Wave Tests
# ---------------------------------------------------------------------------


def test_pillar2_hydrogen_first_routing_and_midwave_tests() -> None:
    """Verify lifecycle footers and existing-session text enforce AST-first, Hydrogen-first, and mid-wave pytest."""
    footer_plan = handoff_templates.build_execution_lifecycle_footer("plan", "feature_update", "Implement route and tests.", partner_mode=False)
    footer_fast = handoff_templates.build_execution_lifecycle_footer("fast", "bug_or_visual_fix", "Fix small bug.", partner_mode=False)
    existing_plan = handoff_templates.build_existing_session_lifecycle_text("plan", "feature_update", "Implement feature.", "Run gate.", partner_mode=False)
    existing_fast = handoff_templates.build_existing_session_lifecycle_text("fast", "bug_or_visual_fix", "Fix bug.", "Run gate.", partner_mode=False)

    for txt in (footer_plan, footer_fast, existing_plan, existing_fast):
        assert "polyglot_outline(..., symbol=...)" in txt and "symbol:<path>#<sym>" in txt
        assert "before full-file reads" in txt and "pytest <touched_test_file>" in txt
        assert "closeout" in txt.lower() and "test-auditor" in txt
    for txt in (footer_plan, existing_plan):
        assert "gemini-surgeon" in txt and "Gemini Helium" in txt
        assert "gemini-specialist" in txt and "SVG/ECharts" in txt and "grid math" in txt


# ---------------------------------------------------------------------------
# Pillar 3 — Git Bounds Stamp & Gotchas
# ---------------------------------------------------------------------------


def test_pillar3_git_bounds_stamp_gotchas_and_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify IN_WORK captures/preserves head_sha_before, COMPLETED excludes dist/lockfiles and caps gotchas."""
    env = _setup_isolated_env(tmp_path, monkeypatch)
    repo = env["projects"] / "bounds-repo"
    sha_before = _init_git_repo(repo)
    cid = "11111111-1111-1111-1111-111111111111"

    staged = handoff_queue.record_handoff_ticket(
        env["bg"], full_markdown="<!-- Handshake Gemini Research Handoff -->\n## Wave 1\nTest bounds.",
        chars_written=64, repo_slug="bounds-repo", title="Git Bounds Wave", wave_label="Wave 1", workspace_path=str(repo),
    )
    hid = staged["handoff_id"]
    claimed = handoff_queue.claim_handoff_for_ide(env["bg"], env["brain"], handoff_id=hid, workspace=str(repo), conversation_id=cid)
    assert claimed["ok"] is True and claimed["ticket"]["head_sha_before"] == sha_before

    (repo / "src" / "app.py").write_text("def alpha():\n    x = 1\n    return x + 2\n", encoding="utf-8")
    (repo / "web" / "v9" / "dist" / "bundle.js").write_text("var a=1;\n" * 40, encoding="utf-8")
    (repo / "app.min.js").write_text("var b=1;\n" * 40, encoding="utf-8")
    (repo / "uv.lock").write_text("version = 2\n" * 40, encoding="utf-8")
    (repo / "web" / "demo_snapshot.js").write_text("window.DEMO={x:1};\n" * 40, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "wave changes")
    sha_after = _git(repo, "rev-parse", "HEAD")

    reclaimed = handoff_queue.claim_handoff_for_ide(env["bg"], env["brain"], handoff_id=hid, workspace=str(repo), conversation_id=cid, force=True)
    assert reclaimed["ok"] is True and reclaimed["ticket"]["head_sha_before"] == sha_before

    raw_gotchas = "  First gotcha  \n\n  Second gotcha  \n  Third gotcha  \n  Fourth gotcha dropped  \n"
    completed = handoff_queue.mark_ticket_status(env["bg"], hid, "COMPLETED", conversation_id=cid, workspace=str(repo), gotchas=raw_gotchas)
    assert completed is not None and completed["head_sha_before"] == sha_before and completed["head_sha_after"] == sha_after
    assert completed["authored_added"] == 2 and completed["authored_deleted"] == 1
    assert completed["git_bounds"]["excluded_files"] == 4
    assert completed["gotchas"] == "First gotcha\nSecond gotcha\nThird gotcha"
    assert "Fourth gotcha dropped" not in completed["gotchas"]

    receipt = praxis_guards.build_wave_complete_receipt(completed)
    summary = receipt["summary"]
    assert "🏁 Wave Complete" in summary and f"+2/-1 ({sha_before[:7]}..{sha_after[:7]})" in summary
    assert "First gotcha" in summary and "Third gotcha" in summary and "Fourth" not in summary


# ---------------------------------------------------------------------------
# Pillar 4 — MCP Token Gate, Overwatch Live Feed & Scoped Rules
# ---------------------------------------------------------------------------


def test_pillar4_mcp_token_gate_live_schemas_and_scoped_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify MCP schema token budgets, inspect_visual_artifacts flags, isolated live feed, and repo rules."""
    res = wire_schemas.check_mcp_schema_token_budgets()
    assert res["ok"] is True and res["violations"] == []
    nexus, praxis = res["servers"]["agy-nexus-mcp"], res["servers"]["agy-praxis-mcp"]
    assert nexus["tool_count"] == 15 and nexus["tools_list_bytes"] <= 11500 and nexus["schema_kb"] <= 11.3 and nexus["instructions_bytes"] <= 4200
    assert praxis["tool_count"] == 13 and praxis["tools_list_bytes"] <= 7500 and praxis["schema_kb"] <= 7.4 and praxis["instructions_bytes"] <= 2500
    assert "est_tokens" not in nexus and "est_tokens" not in praxis

    nexus_tools = asyncio.run(cfg.mcp.list_tools())
    vis_desc = next(t for t in nexus_tools if t.name == "inspect_visual_artifacts").to_mcp_tool().description or ""
    assert "strip binary" in vis_desc and "7-day" in vis_desc

    monkeypatch.setattr(cfg, "AGY_DATA_DIR", tmp_path / "other_data")
    monkeypatch.delenv("AGY_DATA_DIR", raising=False)
    assert wire_schemas.collect_mcp_server_schemas(tmp_path)["total_servers"] == 0

    live = wire_schemas.collect_mcp_server_schemas(tmp_path, include_live_local=True)
    by_srv = {r["server"]: r for r in live["servers"]}
    assert live["total_servers"] == 2 and {"agy-nexus-mcp", "agy-praxis-mcp"} <= set(by_srv)
    assert by_srv["agy-nexus-mcp"]["measured_runtime"] is True and by_srv["agy-nexus-mcp"]["schema_source"] == "live_tools_list"
    assert by_srv["agy-praxis-mcp"]["measured_runtime"] is True and by_srv["agy-praxis-mcp"]["schema_source"] == "live_tools_list"

    agents_md = REPO_ROOT / "AGENTS.md"
    assert agents_md.is_file() and len(agents_md.read_text(encoding="utf-8").splitlines()) <= 120
    for rule_name in ("python-backend.md", "web-ui.md", "tests.md"):
        rp = REPO_ROOT / ".agents" / "rules" / rule_name
        assert rp.is_file()
        r_text = rp.read_text(encoding="utf-8")
        assert r_text.startswith("---") and "trigger: glob" in r_text.split("---", 2)[1]
    assert (REPO_ROOT / "docs" / "FEATURE_SPEC_TEMPLATE.md").is_file()


# ---------------------------------------------------------------------------
# Pillar 5 — Mode A Sentinel Security & Edge-Case Regressions
# ---------------------------------------------------------------------------


def test_sentinel_ast_slicer_sensitive_files_hex_prefixes_and_selectors(tmp_path: Path) -> None:
    """Verify sensitive files stay UNVERIFIED, 8-char/uppercase hex hashes validate, and selectors preserve spans."""
    ws = tmp_path / "ws"
    ws.mkdir(parents=True)
    for fname, body in (("secrets.env", "API_KEY=1\n"), (".env", "TOKEN=2\n"), ("config.json", '{"k": 1}\n')):
        (ws / fname).write_text(body, encoding="utf-8")
        res = ast_slicer.verify_symbol_reference(ws, fname, "any_sym", "deadbeef")
        assert res["status"] == "UNVERIFIED" and res["stale"] is False

    mod_py = ws / "mod.py"
    mod_py.write_text("def target_fn(x):\n    return x + 1\n", encoding="utf-8")
    ol = polyglot_outline.build_polyglot_outline(mod_py, include_callers=False)
    full_hash = {s["name"]: s["body_ast_hash"] for s in ol["symbol_items"]}["target_fn"]
    for cand_hash in (full_hash[:8], full_hash[:8].upper(), full_hash.upper()):
        ok = ast_slicer.verify_symbol_reference(ws, "mod.py", "target_fn", cand_hash)
        assert ok["status"] == "VALID" and ok["stale"] is False

    assert ast_slicer.parse_symbol_selector("a.py#L10-L20", "fn") == ("a.py", "fn")
    assert ast_slicer.parse_symbol_selector("SYMBOL:#fn") == ("", "fn")
    assert ast_slicer.parse_symbol_selector("a.py#L10-L20") == ("a.py#L10-L20", "")


def test_sentinel_git_bounds_rejects_flag_injection_and_bad_sha(tmp_path: Path) -> None:
    """Verify compute_authored_git_bounds rejects git flag injection and non-40-hex SHAs."""
    repo = tmp_path / "repo"
    head_sha = _init_git_repo(repo)
    bad_cases = (
        ("--output=/tmp/x", head_sha),
        (head_sha, "--output=/tmp/x"),
        ("not-a-sha", head_sha),
        (head_sha, "deadbeef"),
    )
    for sha_before, sha_after in bad_cases:
        res = git_bounds.compute_authored_git_bounds(str(repo), head_sha_before=sha_before, head_sha_after=sha_after)
        assert res["diff_mode"] == "unavailable"


def test_sentinel_relay_schema_and_praxis_dotfile_pointers(tmp_path: Path) -> None:
    """Verify relay_schema blocks traversal/inverted/zero/line-span symbols while praxis preserves dotfile paths."""
    bad_refs = (
        {"repo_commit": "agy-nexus-mcp@1234567", "path_span": "../etc/passwd#L1-L5"},
        {"repo_commit": "agy-nexus-mcp@1234567", "path_span": "src/app.py#L10-L5"},
        {"repo_commit": "agy-nexus-mcp@1234567", "path_span": "src/app.py#L0"},
        {"repo_commit": "agy-nexus-mcp@1234567", "path_span": "src/app.py#L1-L5", "symbol": "L1-L5"},
    )
    for bad in bad_refs:
        refs, err = relay_schema.validate_references([bad])
        assert refs is None and err is not None and err["status"] == "RELAY_SCHEMA_INVALID"

    ws = tmp_path / "ws"
    (ws / ".agents").mkdir(parents=True)
    agent_py = ws / ".agents" / "check.py"
    agent_py.write_text("def check_rule():\n    return True\n", encoding="utf-8")
    dot_py = ws / ".dothelper.py"
    dot_py.write_text("def dot_fn():\n    return 1\n", encoding="utf-8")
    h_agent = polyglot_outline.build_polyglot_outline(agent_py, include_callers=False)["symbol_items"][0]["body_ast_hash"]
    h_dot = polyglot_outline.build_polyglot_outline(dot_py, include_callers=False)["symbol_items"][0]["body_ast_hash"]

    ticket = {
        "references": [
            {"path_span": ".agents/check.py", "symbol": "check_rule", "body_ast_hash": h_agent},
            {"path_span": "./.dothelper.py", "symbol": "dot_fn", "body_ast_hash": h_dot},
        ]
    }
    ptrs = praxis_guards.validate_handoff_symbol_pointers(ticket, workspace_path=str(ws))
    assert [(p["path"], p["symbol"], p["status"], p["stale"]) for p in ptrs] == [
        (".agents/check.py", "check_rule", "VALID", False),
        (".dothelper.py", "dot_fn", "VALID", False),
    ]


def test_sentinel_wire_schemas_filters_bad_records_and_honors_cfg_monkeypatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify wire_schemas ignores non-200/malformed tools/list records and honors cfg.AGY_DATA_DIR monkeypatch."""
    empty_dir = tmp_path / "empty_data"
    empty_dir.mkdir(parents=True)
    bad_only = [
        {"rpc": "tools/list", "status": 500, "bytes": 99999, "tool_count": 99, "doorway": "nexus"},
        {"rpc": "tools/list", "status": 200, "bytes": "bad-bytes", "tool_count": 5, "doorway": "nexus"},
        {"rpc": "tools/list", "status": 200, "bytes": -5, "tool_count": 5, "doorway": "nexus"},
    ]
    assert wire_schemas.collect_mcp_server_schemas(empty_dir, tl_records=bad_only, include_live_local=False)["total_servers"] == 0

    mixed = bad_only + [{"rpc": "tools/list", "status": 200, "bytes": 4096, "tool_count": 10, "doorway": "nexus", "schema_source": "live_tools_list"}]
    res = wire_schemas.collect_mcp_server_schemas(empty_dir, tl_records=mixed, include_live_local=False)
    assert res["total_servers"] == 1
    assert res["servers"][0]["server"] == "agy-nexus-mcp" and res["servers"][0]["schema_bytes"] == 4096 and res["servers"][0]["tool_count"] == 10

    env_dir, patched_dir = tmp_path / "env_data", tmp_path / "patched_data"
    (env_dir / "mcp" / "env-srv").mkdir(parents=True)
    (env_dir / "mcp" / "env-srv" / "t.json").write_text('{"name": "t"}', encoding="utf-8")
    (patched_dir / "mcp" / "patched-srv").mkdir(parents=True)
    (patched_dir / "mcp" / "patched-srv" / "p.json").write_text('{"name": "p"}', encoding="utf-8")

    monkeypatch.setenv("AGY_DATA_DIR", str(env_dir))
    monkeypatch.setattr(cfg, "AGY_DATA_DIR", patched_dir)
    patched_res = wire_schemas.collect_mcp_server_schemas(include_live_local=False)
    assert [s["server"] for s in patched_res["servers"]] == ["patched-srv"]
