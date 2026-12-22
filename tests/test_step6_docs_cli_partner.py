#!/usr/bin/env python3
"""Step 6 regression tests: CLI entrypoints, Partner-aware handoff lifecycle, NPM docs, 390px Relay board."""
from __future__ import annotations

import tomllib
from pathlib import Path

import agy_nexus
from agy_nexus import handoff_templates as ht
from agy_nexus import usage_calibrator as uc
from agy_nexus.cli_entrypoints import build_check_digest_parser, build_visual_matrix_parser, check_digest_main

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_step6_version_and_console_scripts() -> None:
    meta = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert meta["project"]["version"] == agy_nexus.__version__ == "5.5.0"
    scripts = meta["project"]["scripts"]
    assert scripts["agy-visual-matrix"] == "agy_nexus.cli_entrypoints:visual_matrix_main"
    assert scripts["agy-check-digest"] == "agy_nexus.cli_entrypoints:check_digest_main"
    assert scripts["agy-nexus-mcp"] == "agy_nexus.server:main"
    srv = (REPO_ROOT / "server.json").read_text(encoding="utf-8")
    assert '"version": "5.5.0"' in srv and "agy-nexus-mcp:5.5.0" in srv


def test_step6_cli_parsers_and_wrappers() -> None:
    assert build_visual_matrix_parser().parse_args(["--spec", "{}"]).prefix == "vmat"
    assert build_check_digest_parser().parse_args(["--", "true"]).cmd == ["--", "true"]
    assert check_digest_main([]) == 2
    wrapper = (REPO_ROOT / "scripts" / "bounded_check.py").read_text(encoding="utf-8")
    assert "cli_entrypoints" in wrapper


def test_step6_partner_mode_resolution_and_footer(monkeypatch) -> None:
    assert ht.resolve_partner_mode("partner-specialist", None) is True
    assert ht.resolve_partner_mode("claude-specialist", None) is True
    assert ht.resolve_partner_mode("gemini-surgeon", None) is False
    assert ht.resolve_partner_mode("hydrogen-surgeon", None) is False
    assert ht.is_partner_conservation_active(None) is False

    monkeypatch.setattr(uc, "evaluate_calibrator_alerts", lambda *a, **k: [{"code": "SHIFT_PARTNER"}])
    assert ht.is_partner_conservation_active({"windows": []}) is True
    monkeypatch.setattr(uc, "evaluate_calibrator_alerts", lambda *a, **k: [{"code": "MODEL_SUNSET"}])
    assert ht.is_partner_conservation_active({"windows": []}) is False

    body = "# Feature\n1. one\n2. two\n3. three\n"
    default = ht.build_execution_lifecycle_footer("plan", "feature_update", body)
    partner = ht.build_execution_lifecycle_footer("plan", "feature_update", body, partner_mode=True)
    assert '`gemini-surgeon` (`targetModel: "Gemini 4 Hydrogen"`' in default and "Partner-Conserving" not in default
    assert "Mandatory 4-Step Execution Lifecycle" in partner and "Partner-Conserving Dispatch" in partner
    assert "`partner-specialist` (`Claude Sonnet 5.5`" in partner and "partner-sentinel" in partner
    assert '`gemini-surgeon` (`targetModel:' not in partner and '`gemini-specialist` (`targetModel:' not in partner
    assert "Main Agent Direct" in partner and "do **NOT** spawn any Google subagent" in partner and "plan-mode approval" in partner
    assert "`test-auditor` call" not in partner and "delegate `pytest`" not in partner and "no `test-auditor`" in partner
    wake = ht.build_existing_session_lifecycle_text("plan", "feature_update", body, "GATE", partner_mode=True)
    assert "Partner-Conserving" in wake and "partner-specialist" in wake and wake.endswith("Gate: GATE")


def test_step6_deployment_npm_snippet_and_relay_board() -> None:
    dep = (REPO_ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8")
    start = dep.index("### Step 2: Nginx Proxy Manager")
    snippet = dep[start : dep.index("## 5. Connect Google Gemini")]
    code_lines = [ln for ln in snippet.splitlines() if ln.strip().startswith(("proxy_http_version", "proxy_set_header Connection"))]
    assert code_lines == []
    assert "icon\\.svg" in snippet and "AG_BRIDGE_OVERWATCH_URL" in dep and "Staged IDE Kickoff" in dep

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Four-Layer Documentation Map" in readme
    for chapter_ref in (
        "docs/OVERVIEW.md", "docs/CONCEPTS.md", "docs/QUICKSTART.md", "docs/EVERYDAY_WORKFLOWS.md",
        "docs/STUDIO_TOUR.md", "docs/ARCHITECTURE.md", "docs/DEPLOYMENT.md", "docs/REFERENCE.md",
        "CHANGELOG.md",
    ):
        assert chapter_ref in readme and (REPO_ROOT / chapter_ref).is_file()
    assert "## 28 MCP Tools" not in readme and "## 11 Subagent Roles" not in readme

    ref_doc = (REPO_ROOT / "docs" / "REFERENCE.md").read_text(encoding="utf-8")
    for tok in ("v5.5.0", "## 28 MCP Tools", "## 12 Subagent Roles", "## Environment Variables & Paths", "## Terminal Telemetry Reference", "AGY-NEXUS v5.5.0"):
        assert tok in ref_doc
    for rel_doc, marker in (
        ("docs/CONCEPTS.md", "v5.5.0"),
        ("docs/QUICKSTART.md", "v5.5.0"),
        ("docs/ARCHITECTURE.md", "v5.5.0"),
        ("CHANGELOG.md", "## [5.5.0]"),
    ):
        assert marker in (REPO_ROOT / rel_doc).read_text(encoding="utf-8")

    from agy_nexus.cli_entrypoints import visual_matrix_main  # noqa: E402
    assert visual_matrix_main(["--spec", "{}", "--prefix", ".."]) == 2
    assert visual_matrix_main(["--spec", "{}", "--prefix", ""]) == 2

    ws_notes_js = (REPO_ROOT / "web" / "v9" / "v9_workspace_notes.js").read_text(encoding="utf-8")
    assert "v9-ws-notes-status-board" not in ws_notes_js and "v9-ws-notes-list" in ws_notes_js
    assert "v9-ws-notes-split" not in ws_notes_js and "v9-ws-notes-reader" not in ws_notes_js
    ws_notes_css = (REPO_ROOT / "web" / "v9" / "v9_workspace_notes.css").read_text(encoding="utf-8")
    assert ".v9-ws-notes-list" in ws_notes_css and "@media (max-width: 759px)" in ws_notes_css
    assert ".v9-ws-notes-split" not in ws_notes_css and ".v9-ws-notes-reader" not in ws_notes_css
    shell = (REPO_ROOT / "web" / "v9" / "v9_shell.css").read_text(encoding="utf-8")
    assert ".v9-topbar-right:not(.hidden) { display: contents; }" in shell and ".v9-brand-text { display: none; }" in shell
    assert "!important" not in shell and "!important" not in ws_notes_css
    for wf in (".github/workflows/ci.yml", ".github/workflows/publish-mcp.yml"):
        assert 'len(parsed[2]["result"]["tools"]) == 15' in (REPO_ROOT / wf).read_text(encoding="utf-8")
