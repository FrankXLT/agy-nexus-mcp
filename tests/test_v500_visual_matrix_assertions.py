"""Tests for W2-G pure-CDP behavioral visual matrix assertions."""
from __future__ import annotations

import ast
import base64
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import agy_nexus.visual_matrix as vm
import agy_nexus.visual_matrix_checks as vmc

TINY_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
    b"\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
).decode("ascii")


def test_zero_playwright_and_module_size_budgets() -> None:
    for rel in ("src/agy_nexus/visual_matrix.py", "src/agy_nexus/visual_matrix_checks.py"):
        src_path = REPO_ROOT / rel
        lines = src_path.read_text(encoding="utf-8").splitlines()
        limit = 500 if rel.endswith("visual_matrix.py") else 240
        assert len(lines) <= limit, f"{rel} exceeded {limit} lines: {len(lines)}"
        tree = ast.parse("\n".join(lines), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            else:
                names = []
            assert "playwright" not in names and "selenium" not in names
    checks_tree = ast.parse((REPO_ROOT / "src/agy_nexus/visual_matrix_checks.py").read_text(encoding="utf-8"))
    for node in ast.walk(checks_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            span = (node.end_lineno or node.lineno) - node.lineno + 1
            assert span <= 80, f"{node.name} exceeded 80 lines: {span}"


def test_render_case_captures_screenshot_before_behavioral_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    class StubCDP:
        def __init__(self) -> None:
            self.events: list[dict[str, Any]] = []

        def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 15.0) -> dict[str, Any]:
            if method == "Page.captureScreenshot":
                order.append("screenshot")
                return {"data": TINY_PNG_B64}
            return {}

        def wait_event(self, _ev: str, timeout: float = 10.0) -> bool:
            return True

        def eval_js(self, expr: str, timeout: float = 15.0) -> Any:
            if "scrollWidth" in expr:
                return {"sw": 390, "iw": 390, "broken": []}
            return False

        def drain_errors(self, _ignore: Any = None) -> list[dict[str, Any]]:
            return []

    def fake_checks(_cdp: Any, _entry: dict[str, Any], vp_label: str) -> list[dict[str, str]]:
        order.append("behavioral_checks")
        return [{"check": "tab_switch_scroll_reset", "viewport": vp_label, "measured": "scrollY=240"}]

    monkeypatch.setattr(vm, "run_behavioral_dom_checks", fake_checks)
    case = {"entry": {"name": "demo"}, "theme": "light", "vp": (390, 844), "url": "http://127.0.0.1:8080/"}
    res = vm._render_case(StubCDP(), case, {})
    assert order == ["screenshot", "behavioral_checks"]
    assert res["ok"] is False
    assert res["failures"] == [{"check": "tab_switch_scroll_reset", "viewport": "390x844", "measured": "scrollY=240"}]


def test_behavioral_checks_resilient_to_stub_eval_returns() -> None:
    for ret in (None, False, True, {"sw": 390, "iw": 390}, "unexpected", [{"bad": 1}]):
        class MiniCDP:
            def eval_js(self, _expr: str, timeout: float = 15.0) -> Any:
                return ret

        assert vmc.run_behavioral_dom_checks(MiniCDP(), {}, "390x844") == []


def _run_html_checks(tmp_path: Path, name: str, html: str, entry: dict[str, Any] | None = None, vp: tuple[int, int] = (390, 844)) -> tuple[list[dict[str, str]], Any]:
    page = tmp_path / name
    page.write_text(html, encoding="utf-8")
    binary = vm.discover_browser_binary()
    with vm.HeadlessBrowser(binary) as cdp:
        cdp.call("Emulation.setDeviceMetricsOverride", {"width": vp[0], "height": vp[1], "deviceScaleFactor": 1, "mobile": vp[0] < 768})
        cdp.call("Page.navigate", {"url": page.as_uri()})
        cdp.wait_event("Page.loadEventFired", timeout=10.0)
        failures = vmc.run_behavioral_dom_checks(cdp, entry or {}, f"{vp[0]}x{vp[1]}")
        active_tab = cdp.eval_js("document.getElementById('v9TabAnalytics')?.getAttribute('aria-selected')")
    return failures, active_tab


def test_cdp_passing_page_and_tab_restoration(tmp_path: Path) -> None:
    html = """<!doctype html><html><head><style>
      body{margin:0;padding:12px;font-family:sans-serif}
      .card{width:340px;padding:0}
      table.full{width:100%;border-collapse:collapse}
      table.narrow{width:auto}
      code{overflow-wrap:anywhere}
      .spacer{height:1400px}
    </style></head><body>
      <div>
        <button id="v9TabAnalytics" aria-selected="true">Analytics</button>
        <button id="v9TabWorkspace" aria-selected="false">Workspace</button>
      </div>
      <div class="card">
        <table class="full"><thead><tr><th>Name</th><th>Value</th></tr></thead><tbody><tr><td>Alpha</td><td>42</td></tr></tbody></table>
      </div>
      <div class="card">
        <table class="narrow" data-v9-allow-narrow="1"><tr><td>Badge</td></tr></table>
      </div>
      <div class="card">
        <p>Token: <code>very_long_breakable_identifier_token_1234567890_abcdef</code></p>
        <pre><code>unbroken_preformatted_code_block_token_1234567890_abcdefghijklmnopqrstuvwxyz</code></pre>
        <a href="#sec1">Chapter 1</a>
        <a href="#named1">Named</a>
        <a href="#">Top</a>
        <a href="#fa-chart-line">Icon</a>
      </div>
      <h2 id="sec1">Section 1</h2>
      <a name="named1"></a>
      <div class="spacer"></div>
      <script>
        const a = document.getElementById('v9TabAnalytics'), w = document.getElementById('v9TabWorkspace');
        a.onclick = () => { a.setAttribute('aria-selected','true'); w.setAttribute('aria-selected','false'); window.scrollTo(0,0); };
        w.onclick = () => { w.setAttribute('aria-selected','true'); a.setAttribute('aria-selected','false'); window.scrollTo(0,0); };
      </script>
    </body></html>"""
    failures, active_tab = _run_html_checks(tmp_path, "pass.html", html)
    assert failures == []
    assert active_tab == "true"


def test_cdp_scroll_reset_failures_and_allow_initial_scroll(tmp_path: Path) -> None:
    html = """<!doctype html><html><head><style>
      body{margin:0;height:2200px}
    </style></head><body>
      <button id="v9TabAnalytics" aria-selected="true">Analytics</button>
      <button id="v9TabWorkspace" aria-selected="false">Workspace</button>
      <script>
        const a = document.getElementById('v9TabAnalytics'), w = document.getElementById('v9TabWorkspace');
        a.onclick = () => { a.setAttribute('aria-selected','true'); w.setAttribute('aria-selected','false'); };
        w.onclick = () => { w.setAttribute('aria-selected','true'); a.setAttribute('aria-selected','false'); };
        window.scrollTo(0, 300);
      </script>
    </body></html>"""
    failures, _ = _run_html_checks(tmp_path, "scroll_fail.html", html, entry={"check_tab_scroll_reset": True})
    checks = {f["check"] for f in failures}
    assert {"initial_scroll_nonzero", "tab_switch_scroll_reset"} <= checks

    failures_allowed, _ = _run_html_checks(tmp_path, "scroll_allow.html", html, entry={"allow_initial_scroll": True, "check_tab_scroll_reset": True})
    checks_allowed = {f["check"] for f in failures_allowed}
    assert "initial_scroll_nonzero" not in checks_allowed
    assert "tab_switch_scroll_reset" in checks_allowed


def test_cdp_table_underfill_and_column_collapse(tmp_path: Path) -> None:
    html = """<!doctype html><html><head><style>
      .col{width:340px}
      table.shrink{width:auto}
      table.collapsed{width:100%;table-layout:fixed;border-collapse:collapse}
      table.collapsed th.tiny{width:2px;padding:0;overflow:hidden}
    </style></head><body>
      <div class="col"><table class="shrink" id="tblShrink"><tr><th>A</th><td>1</td></tr></table></div>
      <div class="col"><table class="collapsed" id="tblCollapse"><thead><tr><th class="tiny">Tiny</th><th>Wide</th></tr></thead><tbody><tr><td>x</td><td>ok</td></tr></tbody></table></div>
    </body></html>"""
    failures, _ = _run_html_checks(tmp_path, "tables.html", html)
    checks = {f["check"] for f in failures}
    assert {"table_width_underfill", "table_column_collapse"} <= checks


def test_cdp_inline_code_overflow_and_broken_chapter_links(tmp_path: Path) -> None:
    html = """<!doctype html><html><head><style>
      .card{width:180px;overflow:hidden}
      code.bad{white-space:nowrap;overflow-wrap:normal;word-break:normal}
    </style></head><body>
      <div class="card">
        <code class="bad">unbreakable_very_long_inline_code_token_overflow_test</code>
        <pre><code>unbreakable_pre_block_should_never_fail_even_when_super_wide_1234567890</code></pre>
        <a href="#does-not-exist">Broken</a>
        <a href="#real%20section">Valid Encoded</a>
      </div>
      <h2 id="real section">Real</h2>
    </body></html>"""
    failures, _ = _run_html_checks(tmp_path, "code_links.html", html)
    by_check = {f["check"]: f["measured"] for f in failures}
    assert "inline_code_overflow" in by_check
    assert "broken_chapter_link" in by_check
    assert by_check["broken_chapter_link"] == "#does-not-exist"


def test_cdp_scrolling_table_exempt_and_workspace_origin_tab_restore(tmp_path: Path) -> None:
    html = """<!doctype html><html><head><style>
      body{margin:0;height:2200px}
      .wrap{width:300px;overflow-x:auto}
      table.wide{width:620px}
      .card{width:180px}
      code.clip{display:inline-block;max-width:100%;overflow:hidden;white-space:nowrap;overflow-wrap:normal;word-break:normal}
    </style></head><body>
      <button id="v9TabAnalytics" aria-selected="false">Analytics</button>
      <button id="v9TabWorkspace" aria-selected="true">Workspace</button>
      <div class="wrap"><table class="wide"><tr><th>Col1</th><th>Col2</th></tr><tr><td>aaaaaaaaaaaaaaaa</td><td>bbbbbbbbbbbbbbbb</td></tr></table></div>
      <div class="card"><code class="clip">self_clipping_long_inline_code_token_1234567890</code></div>
      <script>
        const a = document.getElementById('v9TabAnalytics'), w = document.getElementById('v9TabWorkspace');
        a.onclick = () => { a.setAttribute('aria-selected','true'); w.setAttribute('aria-selected','false'); window.scrollTo(0,0); };
        w.onclick = () => { w.setAttribute('aria-selected','true'); a.setAttribute('aria-selected','false'); window.scrollTo(0,0); };
      </script>
    </body></html>"""
    failures, anal_sel = _run_html_checks(tmp_path, "edge.html", html)
    checks = [f["check"] for f in failures]
    assert "table_width_underfill" not in checks
    assert "tab_switch_scroll_reset" not in checks
    assert "inline_code_overflow" in checks
    assert anal_sel == "false"

