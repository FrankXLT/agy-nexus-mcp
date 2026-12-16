"""Tests for post-Deadbolt Studio hydration wait and fail-closed checks (v5.4.1)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from agy_nexus import visual_matrix as vm
from agy_nexus import visual_matrix_checks as vmc

REPO_ROOT = Path(__file__).resolve().parents[1]


class _StubCDP:
    """Minimal CDP stub returning queued eval_js responses."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def eval_js(self, _expr: str, timeout: float = 15.0) -> Any:
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        return self._responses[idx]


def test_wait_for_studio_hydration_skips_when_disabled() -> None:
    cdp = _StubCDP([{"studio": True, "ready": False, "why": ["projects=All Projects (0)"]}])
    assert vmc.wait_for_studio_hydration(cdp, {}, {"deadbolt_auth": False}, "1440x900") == []
    assert vmc.wait_for_studio_hydration(
        cdp, {"check_studio_hydration": False}, {"deadbolt_auth": True}, "1440x900"
    ) == []
    assert cdp.calls == 0


def test_wait_for_studio_hydration_fails_closed_on_unhydrated_stub() -> None:
    cdp = _StubCDP([
        {
            "studio": True,
            "ready": False,
            "why": ["projects=All Projects (0)", "pool=Gemini -- · Partner --", "rows=0"],
        }
    ])
    failures = vmc.wait_for_studio_hydration(
        cdp,
        {"check_studio_hydration": True, "hydration_timeout_s": 0.05},
        {"deadbolt_auth": True},
        "1440x900",
        poll_s=0.01,
        settle_s=0.0,
    )
    assert len(failures) == 1
    assert failures[0]["check"] == "unhydrated_studio"
    assert failures[0]["viewport"] == "1440x900"
    assert "All Projects (0)" in failures[0]["measured"]
    assert "--" in failures[0]["measured"]


def test_wait_for_studio_hydration_delayed_success() -> None:
    cdp = _StubCDP([
        {"studio": True, "ready": False, "why": ["pool=Gemini --"]},
        {"studio": True, "ready": False, "why": ["rows=0"]},
        {"studio": True, "ready": True, "why": []},
    ])
    failures = vmc.wait_for_studio_hydration(
        cdp,
        {"check_studio_hydration": True, "hydration_timeout_s": 0.5},
        {"deadbolt_auth": True},
        "1440x900",
        poll_s=0.01,
        settle_s=0.0,
    )
    assert failures == []
    assert cdp.calls == 3


def test_wait_for_studio_hydration_non_studio_route_returns_immediately() -> None:
    cdp = _StubCDP([{"studio": False}])
    failures = vmc.wait_for_studio_hydration(
        cdp,
        {"check_studio_hydration": True, "hydration_timeout_s": 2.0},
        {"deadbolt_auth": True},
        "1440x900",
        poll_s=0.2,
        settle_s=0.0,
    )
    assert failures == []
    assert cdp.calls == 1


def _studio_html(
    picker_text: str,
    pool_text: str,
    *,
    projects_count: int = 0,
    rows_html: str = "",
    heat_html: str = "",
    bundle_js: str = "null",
    demo_mode: bool = False,
) -> str:
    demo_js = "true" if demo_mode else "false"
    return f"""<!doctype html><html><head><style>
      body {{ margin: 0; font-family: sans-serif; }}
      .hidden {{ display: none !important; }}
      table {{ width: 100%; border-collapse: collapse; }}
    </style></head><body>
      <div id="v9AuthOverlay" class="hidden">Sign in</div>
      <main id="v9AppShell">
        <button id="v9ProjectPickerBtn" data-projects-count="{projects_count}">
          <span id="v9ProjectPickerText">{picker_text}</span>
        </button>
        <button id="v9PoolJumpBtn">{pool_text}</button>
        <table><thead><tr><th>Model</th></tr></thead><tbody id="v9ModelTableBody">{rows_html}</tbody></table>
        <div id="v9HeatHost">{heat_html}</div>
      </main>
      <script>window.AgyV9 = {{ state: {{ demoMode: {demo_js}, bundle: {bundle_js} }} }};</script>
    </body></html>"""


def _render_fixture(cdp: vm.CDPClient, tmp_path: Path, name: str, html: str) -> dict[str, Any]:
    page = tmp_path / name
    page.write_text(html, encoding="utf-8")
    entry = {"check_studio_hydration": True, "hydration_timeout_s": 0.25}
    spec = {"deadbolt_auth": True, "theme_query_param": False}
    return vm._render_case(cdp, {"entry": entry, "theme": "dark", "vp": (1440, 900), "url": page.as_uri()}, spec)


def test_wait_for_studio_hydration_fails_closed_on_eval_none() -> None:
    cdp = _StubCDP([None])
    failures = vmc.wait_for_studio_hydration(
        cdp,
        {"check_studio_hydration": True, "hydration_timeout_s": 0.05},
        {"deadbolt_auth": True},
        "1440x900",
        poll_s=0.01,
        settle_s=0.0,
    )
    assert failures == [{"check": "unhydrated_studio", "viewport": "1440x900", "measured": "timeout"}]


def test_headless_studio_hydration_gates(tmp_path: Path) -> None:
    try:
        binary = vm.discover_browser_binary()
    except vm.BrowserNotFoundError as exc:
        pytest.skip(f"Headless Chrome unavailable: {exc}")

    empty_html = _studio_html("All Projects (0)", "Gemini -- · Partner --")
    partial_html = _studio_html("All Projects (0)", "Gemini 89% · Partner 100%")
    hydrated_bundle = (
        "{project_hierarchy:{active_projects_count:6},"
        "model_usage_vs_target:[{id:'gemini'}],heatmap_series:[{date:'2026-01-01'}]}"
    )
    hydrated_html = _studio_html(
        "All Projects (6)",
        "Gemini 89% · Partner 100%",
        projects_count=6,
        rows_html="<tr><td>gemini-2.5-pro</td></tr>",
        heat_html='<div class="v9-heat-cell"></div>',
        bundle_js=hydrated_bundle,
    )
    demo_html = _studio_html(
        "All Projects (6)",
        "Gemini 89% · Partner 100%",
        projects_count=6,
        rows_html="<tr><td>gemini-2.5-pro</td></tr>",
        heat_html='<div class="v9-heat-cell"></div>',
        bundle_js=hydrated_bundle,
        demo_mode=True,
    )
    approve_html = (
        "<!doctype html><html><body style='margin:0'>"
        "<div id='v9AuthOverlay' style='display:none'></div>"
        "<main id='v9AppShell'><div id='codeV'>A1B2-C3D4</div></main>"
        "</body></html>"
    )
    approve_locked_html = (
        "<!doctype html><html><body style='margin:0'>"
        "<div id='v9AuthOverlay'>Sign in</div>"
        "<main id='v9AppShell' style='display:none'><div id='codeV'>A1B2-C3D4</div></main>"
        "</body></html>"
    )

    with vm.HeadlessBrowser(binary) as cdp:
        res_empty = _render_fixture(cdp, tmp_path, "empty.html", empty_html)
        res_partial = _render_fixture(cdp, tmp_path, "partial.html", partial_html)
        res_hydrated = _render_fixture(cdp, tmp_path, "hydrated.html", hydrated_html)
        res_demo = _render_fixture(cdp, tmp_path, "demo.html", demo_html)
        res_approve = _render_fixture(cdp, tmp_path, "approve.html", approve_html)
        res_locked = _render_fixture(cdp, tmp_path, "approve_locked.html", approve_locked_html)

    assert res_empty["ok"] is False and "unhydrated_studio" in [f["check"] for f in res_empty["failures"]]
    assert res_partial["ok"] is False and "unhydrated_studio" in [f["check"] for f in res_partial["failures"]]
    assert res_hydrated["ok"] is True and res_hydrated["failures"] == []
    assert res_demo["ok"] is False and any(
        f["check"] == "unhydrated_studio" and "demo_mode" in f["measured"] for f in res_demo["failures"]
    )
    assert res_approve["ok"] is True and res_approve["failures"] == []
    assert res_locked["ok"] is False and any(
        f["check"] == "unhydrated_studio" and "auth_overlay" in f["measured"] for f in res_locked["failures"]
    )


def test_approve_html_hides_req_panel_until_async_load_completes(tmp_path: Path) -> None:
    approve_path = REPO_ROOT / "web" / "approve.html"
    raw_bytes = approve_path.read_bytes()
    assert len(raw_bytes) < 15360
    assert '<div id="reqP" class="col hidden">' in raw_bytes.decode("utf-8")
    node = shutil.which("node")
    if not node:
        pytest.skip("node binary unavailable")
    (tmp_path / "approve_async.cjs").write_text(
        r"""const vm = require("vm"), fs = require("fs");
const html = fs.readFileSync(process.argv[2], "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
const els = new Map();
const mk = (id, tag = "div", hid = false) => {
  const cls = new Set(hid ? ["hidden"] : []), kids = [];
  const el = {
    id, tagName: tag.toUpperCase(), dataset: {}, children: kids, textContent: "", value: "",
    disabled: false, checked: false, hidden: false,
    classList: { toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))), contains: (c) => cls.has(c) },
    setAttribute: () => {}, addEventListener: () => {}, append: (...ns) => kids.push(...ns),
    get lastChild() { return kids[kids.length - 1] || mk(""); },
  };
  if (id) els.set(id, el);
  return el;
};
const reqCls = (/<div id="reqP" class="([^"]*)"/.exec(html) || ["", ""])[1].split(/\s+/);
for (const [id, tag, hid] of [
  ["v9AuthOverlay", "section", false], ["v9AppShell", "section", true],
  ["reqP", "div", reqCls.includes("hidden")], ["doneP", "div", true], ["codeV", "strong", false],
  ["dl", "dl", false], ["scopeS", "select", false], ["coRow", "label", true], ["coChk", "input", false],
  ["durR", "div", false], ["idlR", "div", false], ["reqSt", "div", true],
  ["denyB", "button", false], ["appB", "button", false], ["doneT", "h2", false],
  ["doneS", "p", false], ["v9AuthStatus", "div", true],
]) { const el = mk(id, tag, hid); if (id === "durR" || id === "idlR") el.append(mk("", "div")); }
let resFetch;
const ctx = {
  Date, Math, Array, Object, Boolean, Number, String, JSON, Error, RegExp, URLSearchParams, encodeURIComponent,
  setInterval: () => 1, clearInterval: () => {}, navigator: {}, __AGY_BOOT_AUTH: { unlocked: true },
  location: { pathname: "/web/approve", search: "?lease_request=lreq_np_async" },
  document: { getElementById: (i) => els.get(i) || null, createElement: (t) => mk("", t), querySelectorAll: () => [] },
  fetch: () => new Promise((r) => { resFetch = r; }),
};
ctx.window = ctx;
vm.runInNewContext(scripts[scripts.length - 1], ctx);
const beforeHidden = els.get("reqP").classList.contains("hidden");
resFetch({ ok: true, status: 200, json: async () => ({ ok: true, requests: [{ request_id: "lreq_np_async", match_code: "K7M9", request_kind: "new_project", create_new_project: true, requested_slug: "aurora-labs", project_name: "Aurora Labs", scope: "read_handoff", remaining_s: 1800 }] }) });
setTimeout(() => console.log(JSON.stringify({ beforeHidden, afterHidden: els.get("reqP").classList.contains("hidden"), code: els.get("codeV").textContent })), 0);
""",
        encoding="utf-8",
    )
    out = subprocess.check_output([node, str(tmp_path / "approve_async.cjs"), str(approve_path)], text=True, timeout=10)
    assert json.loads(out.strip()) == {"beforeHidden": True, "afterHidden": False, "code": "K7M9"}
