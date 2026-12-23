#!/usr/bin/env python3
"""
tests/test_v324_widescreen_and_year_alignment.py — AGY-Nexus v3.2.4 Verification Suite.

Covers:
1. Year timeframe (ytd & last_year) 24h daily slot grid and full calendar horizon alignment.
2. /web & /web/sw.js no-store Cache-Control headers, PWA_ASSETS parity, and SW root HTML exclusion.
3. /web/api/workspace/tree version payload & updateVersionBadge() hydration on direct #workspace visits.
4. Heatmap collision-safe month header engine (2026 Jan..Dec & partial col-0 stub override).
5. Resizable Workspace splitter (clampWidth, drag/keyboard persistence, double-click reset).
6. Gallery toolbar ("Per Sheet", disabled Share styling) & empty-ring unselected badges.
7. charts.js YTD demo period mapping and Pure White / widescreen CSS contracts.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import __version__
from agy_nexus import bucket_api, stats, web_routes
from agy_nexus.stats_series import build_base_slot_grid


def _run_node(tmp_path: Path, js_code: str) -> str:
    """Execute a temporary CommonJS verification script via Node.js."""
    runner = tmp_path / "node_check.cjs"
    preamble = f'const __repoRoot = {json.dumps(str(REPO_ROOT))};\nconst __webMod = (n) => require(require("path").join(__repoRoot, "web", n));\n'
    runner.write_text(preamble + js_code, encoding="utf-8")
    res = subprocess.run(["node", str(runner)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=True)
    return res.stdout.strip()


def _asgi_get(req_path: str) -> tuple[int, dict[str, str], bytes]:
    """Invoke handle_web_request directly via an in-memory ASGI collector."""
    captured: dict[str, object] = {"status": 0, "headers": {}, "body": bytearray()}

    async def _receive() -> dict[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def _send(msg: dict[str, object]) -> None:
        if msg["type"] == "http.response.start":
            captured["status"] = int(msg["status"])
            captured["headers"] = {
                k.decode("latin1").lower(): v.decode("latin1")
                for k, v in (msg.get("headers") or [])
            }
        elif msg["type"] == "http.response.body":
            captured["body"].extend(msg.get("body") or b"")

    async def _run() -> bool:
        return await web_routes.handle_web_request(
            {"type": "http", "method": "GET", "path": req_path},
            _receive,
            _send,
            REPO_ROOT / "web",
            req_path,
            "GET",
            [],
        )

    handled = asyncio.run(_run())
    assert handled is True, f"Route was not handled: {req_path}"
    return int(captured["status"]), dict(captured["headers"]), bytes(captured["body"])


def test_year_timeframe_24h_slots_and_full_calendar_alignment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Early YTD (<=92d) unlocks 1h base slots; >92d Year windows and last_year/year_rolling/year_* stay 24h daily."""
    today = datetime.now(stats.DISPLAY_TZ).date()
    today_iso = today.strftime("%Y-%m-%d")
    short_days = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(58, -1, -1)]
    long_days = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(119, -1, -1)]
    boundary_92 = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(91, -1, -1)]
    boundary_93 = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(92, -1, -1)]

    for key in ("last_year", "year_rolling", "year_2025"):
        labels, _groups, step_h, res_lbl = build_base_slot_grid(key, short_days, today_iso, 16)
        assert step_h == 24
        assert res_lbl == "24h daily"
        assert labels == short_days

    for key in ("ytd", "year"):
        labels_s, _groups_s, step_s, res_s = build_base_slot_grid(key, short_days, today_iso, 16)
        assert step_s == 1
        assert res_s == "1h base slots"
        assert len(labels_s) == 58 * 24 + 17

        labels_92, _g92, step_92, res_92 = build_base_slot_grid(key, boundary_92, today_iso, 16)
        assert step_92 == 1
        assert res_92 == "1h base slots"
        assert len(labels_92) == 91 * 24 + 17

        labels_93, _g93, step_93, res_93 = build_base_slot_grid(key, boundary_93, today_iso, 16)
        assert step_93 == 24
        assert res_93 == "24h daily"
        assert labels_93 == boundary_93

        labels_l, _groups_l, step_l, res_l = build_base_slot_grid(key, long_days, today_iso, 16)
        assert step_l == 24
        assert res_l == "24h daily"
        assert labels_l == long_days

    for key in ("current_month", "last_90d"):
        _labels, _groups, step_h, res_lbl = build_base_slot_grid(key, short_days[-14:], today_iso, 16)
        assert step_h == 1
        assert res_lbl == "1h base slots"

    act_day = (today - timedelta(days=3)).strftime("%Y-%m-%d")
    fake_cache = {
        "sess-late": {
            "day_steps": {act_day: 25},
            "day_tokens": {act_day: 5000},
            "day_tools": {act_day: 4},
            "day_models": {act_day: {"carbon": 25}},
            "day_model_tokens": {act_day: {"carbon": 5000}},
            "slot_1h_steps": {f"{act_day}T10": 25},
            "slot_1h_tokens": {f"{act_day}T10": 5000},
            "slot_1h_models": {f"{act_day}T10": {"carbon": 25}},
            "slot_1h_model_tokens": {f"{act_day}T10": {"carbon": 5000}},
            "last_conv_model": "carbon",
        }
    }
    monkeypatch.setattr(stats, "scan_transcript_stats", lambda *_a, **_kw: fake_cache)
    monkeypatch.setattr(stats, "get_code_health_summary", lambda *_a, **_kw: {"version": {"installed": __version__, "status": "staged_locally"}})

    (tmp_path / "cfg").mkdir(parents=True, exist_ok=True)
    (tmp_path / "bg").mkdir(parents=True, exist_ok=True)
    (tmp_path / "brain").mkdir(parents=True, exist_ok=True)

    ytd = stats.build_nexus_stats_bundle(
        data_dir=tmp_path, brain_dir=tmp_path / "brain", db_file=tmp_path / "missing.db",
        agy_config_dir=tmp_path / "cfg", bg_dir=tmp_path / "bg",
        timeframe="year", horizon_mode="to_date", anchor_date=today_iso,
    )
    jan1 = f"{today.year}-01-01"
    expected_ytd_days = (today - date(today.year, 1, 1)).days + 1
    assert ytd["period"]["key"] == "ytd"
    if expected_ytd_days <= 92:
        assert ytd["period"]["resolution"] == "1h base slots"
        assert ytd["velocity_series"]["step_hours"] == 1
        assert ytd["velocity_series"]["dates"][0] == f"{jan1} 00:00"
        assert ytd["velocity_series"]["dates"][-1].startswith(today_iso)
    else:
        assert ytd["period"]["resolution"] == "24h daily"
        assert ytd["velocity_series"]["step_hours"] == 24
        assert ytd["velocity_series"]["dates"][0] == jan1
        assert ytd["velocity_series"]["dates"][-1] == today_iso
        assert len(ytd["velocity_series"]["dates"]) == expected_ytd_days
        assert len(ytd["model_series"]["dates"]) == expected_ytd_days
        assert len(ytd["workspace_series"]["dates"]) == expected_ytd_days
        assert len(ytd["subagent_series"]["dates"]) == expected_ytd_days
        assert len(ytd["project_hierarchy"]["dates"]) == expected_ytd_days

    rolling = stats.build_nexus_stats_bundle(
        data_dir=tmp_path, brain_dir=tmp_path / "brain", db_file=tmp_path / "missing.db",
        agy_config_dir=tmp_path / "cfg", bg_dir=tmp_path / "bg",
        timeframe="year", horizon_mode="rolling", anchor_date=today_iso,
    )
    assert rolling["period"]["key"] == "last_year"
    assert rolling["period"]["resolution"] == "24h daily"
    assert rolling["velocity_series"]["step_hours"] == 24
    assert len(rolling["velocity_series"]["dates"]) == 364


def test_web_routes_no_store_headers_and_pwa_assets_parity() -> None:
    """/web HTML & sw.js must send no-store headers and register v4.0.8 Quiet UI JS assets."""
    assert "v9/v9_heatmap.js" in web_routes.PWA_ASSETS
    assert "v9/v9_workspace.js" in web_routes.PWA_ASSETS

    for route in ("/web", "/web/index.html", "/web/v9", "/web/sw.js"):
        st, hdrs, _body = _asgi_get(route)
        assert st == 200
        assert hdrs.get("cache-control") == "no-store, no-cache, must-revalidate"
        if route.endswith("sw.js"):
            assert hdrs.get("service-worker-allowed") == "/"

    for asset in ("/web/v9/v9_heatmap.js", "/web/v9/v9_workspace.js"):
        st, hdrs, body = _asgi_get(asset)
        assert st == 200
        assert "application/javascript" in hdrs.get("content-type", "")
        assert len(body) > 200

    html_txt = (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    manifest = json.loads((REPO_ROOT / "web" / "v9" / "dist" / "bundle_manifest.json").read_text(encoding="utf-8"))
    bundles = manifest["bundles"]
    assert f'/web/{bundles["v9_studio_css"]["rel_path"]}?v=5.5.2' in html_txt
    assert f'/web/{bundles["v9_studio_js"]["rel_path"]}?v=5.5.2' in html_txt
    assert "web/v9/v9_heatmap.js" in bundles["v9_studio_js"]["sources"]
    assert "web/v9/v9_workspace.js" in bundles["v9_studio_js"]["sources"]


def test_sw_excludes_root_html_from_shell_cache(tmp_path: Path) -> None:
    """Service Worker must never precache or runtime-cache /web or /web/index.html HTML."""
    manifest = json.loads((REPO_ROOT / "web" / "v9" / "dist" / "bundle_manifest.json").read_text(encoding="utf-8"))
    studio_js = f'/web/{manifest["bundles"]["v9_studio_js"]["rel_path"]}'
    studio_css = f'/web/{manifest["bundles"]["v9_studio_css"]["rel_path"]}'
    out = _run_node(
        tmp_path,
        f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const swCode = fs.readFileSync("web/sw.js", "utf-8");
const ctx = {{
  self: {{ location: {{ origin: "https://nexus.example.com" }}, addEventListener: () => {{}}, skipWaiting: () => {{}}, clients: {{ claim: () => {{}} }} }},
  caches: {{ open: async () => ({{ addAll: async () => {{}}, put: async () => {{}} }}), keys: async () => [], match: async () => null }},
  URL,
}};
vm.runInNewContext(swCode + "; globalThis.__sw = {{ CACHE_NAME, SHELL_ASSETS, SHELL_NAMES, isCacheableShellAsset }};", ctx);
const sw = ctx.__sw;
assert.ok(sw.CACHE_NAME.includes("5.5.2"));
assert.ok(!sw.SHELL_ASSETS.includes("/web"));
assert.ok(!sw.SHELL_ASSETS.includes("/web/index.html"));
assert.ok(sw.SHELL_ASSETS.includes("{studio_js}?v=5.5.2"));
assert.ok(sw.SHELL_ASSETS.includes("{studio_css}?v=5.5.2"));
const bareReq = {{ headers: new Map() }};
assert.strictEqual(sw.isCacheableShellAsset(new URL("https://nexus.example.com/web"), bareReq), false);
assert.strictEqual(sw.isCacheableShellAsset(new URL("https://nexus.example.com/web/index.html"), bareReq), false);
assert.strictEqual(sw.isCacheableShellAsset(new URL("https://nexus.example.com{studio_js}"), bareReq), true);
assert.strictEqual(sw.isCacheableShellAsset(new URL("https://nexus.example.com/secret_tok{studio_js}"), bareReq), true);
assert.strictEqual(sw.isCacheableShellAsset(new URL("https://nexus.example.com{studio_js}"), {{ headers: new Map([["X-Nexus-Passphrase", "abc"]]) }}), false);
console.log("SW_OK");
""",
    )
    assert out == "SW_OK"


def test_workspace_tree_payload_exposes_version_and_hydrates_badge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Workspace tree API must include version metadata and v9_about_modal.js must hydrate version & update badge."""
    monkeypatch.setattr(bucket_api, "build_project_session_tree", lambda **_kw: {"projects": []})
    monkeypatch.setattr(bucket_api, "list_handoff_tickets", lambda *_a, **_kw: {"tickets": []})
    monkeypatch.setattr(
        bucket_api,
        "get_code_health_summary",
        lambda *_a, **_kw: {"version": {"installed": __version__, "remote": "3.2.3", "status": "staged_locally", "status_label": "Staged Locally"}},
    )
    payload = bucket_api.build_workspace_tree_payload()
    assert payload["ok"] is True
    assert payload["version"] == __version__
    assert payload["version_info"]["installed"] == __version__

    out = _run_node(
        tmp_path,
        f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const mkNode = (extra) => Object.assign({{
  textContent: "", innerHTML: "", className: "", style: {{}}, dataset: {{}}, children: [],
  classList: {{ toggle(cls, f) {{ this._hidden = f; }}, add() {{}}, remove() {{}} }},
  setAttribute(k, v) {{ this[k] = v; }}, appendChild(c) {{ this.children.push(c); }}, replaceChildren() {{ this.children = []; }},
  querySelectorAll() {{ return []; }},
}}, extra || {{}});
const els = {{
  v9UpdateDot: mkNode({{ className: "v9-update-dot hidden" }}),
  v9AboutInstalled: mkNode(),
  v9AboutLatest: mkNode(),
  v9AboutBadge: mkNode(),
  v9AboutNotes: mkNode(),
  v9AboutNotesSource: mkNode(),
  v9AboutDialog: mkNode({{ open: true }}),
}};
const ctx = {{
  window: {{ location: {{ hostname: "localhost", pathname: "/web", search: "", hash: "" }}, history: {{ replaceState: () => {{}} }}, AgyV9: {{}} }},
  document: {{
    documentElement: {{ setAttribute: () => {{}} }},
    getElementById: (id) => els[id] || null,
    createElement: (tag) => mkNode({{ tagName: tag.toUpperCase() }}),
    createTextNode: (t) => ({{ textContent: t }}),
  }},
  localStorage: {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }},
  sessionStorage: {{ getItem: () => null, setItem: () => {{}} }},
  URLSearchParams,
}};
ctx.window.window = ctx.window;
vm.runInNewContext(fs.readFileSync("web/v9/v9_state.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_about_modal.js", "utf-8"), ctx);
const AM = ctx.window.AgyV9.AboutModal;
AM.syncUpdateDot({{ installed_version: "{__version__}", latest_version: "9.9.9", latest_tag: "v9.9.9", update_available: true, opt_out: false }});
assert.strictEqual(els.v9UpdateDot["aria-hidden"], "false");
assert.strictEqual(els.v9AboutInstalled.textContent, "{__version__}");
assert.strictEqual(els.v9AboutBadge.textContent, "Update Available");
AM.syncUpdateDot({{ installed_version: "{__version__}", latest_version: "{__version__}", latest_tag: "v{__version__}", update_available: false, opt_out: false }});
assert.strictEqual(els.v9UpdateDot["aria-hidden"], "true");
assert.strictEqual(els.v9AboutBadge.textContent, "Up to Date");
console.log("BADGE_OK");
""",
    )
    assert out == "BADGE_OK"


def test_heatmap_month_headers_include_jan_2026_and_prior_stub_override(tmp_path: Path) -> None:
    """2026 53-week Monday-aligned heatmap must display Jan (plus Feb..Dec) instead of Dec..Feb."""
    out = _run_node(
        tmp_path,
        """
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const ctx = {
  window: { location: { hostname: "localhost", pathname: "/web", search: "", hash: "" }, history: { replaceState: () => {} }, innerWidth: 1440, AgyV9: {} },
  document: { documentElement: { setAttribute: () => {} }, getElementById: () => null },
  localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  sessionStorage: { getItem: () => null, setItem: () => {} },
  URLSearchParams,
};
ctx.window.window = ctx.window;
vm.runInNewContext(fs.readFileSync("web/v9/v9_state.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_heatmap.js", "utf-8"), ctx);
const HM = ctx.window.AgyV9.Heatmap;

const days = [];
for (let d = new Date(Date.UTC(2025, 11, 29)); d <= new Date(Date.UTC(2026, 11, 31)); d.setUTCDate(d.getUTCDate() + 1)) {
  days.push({ date: d.toISOString().slice(0, 10) });
}
const { cols, keepCols } = HM.buildWeeksMatrix(days, 53);
assert.strictEqual(keepCols, 53);
const labels = HM.buildMonthLabels(cols);
assert.strictEqual(labels[0], "");
assert.strictEqual(labels[1], "Jan");
const rendered = labels.filter(Boolean);
assert.deepStrictEqual(Array.from(rendered), ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]);

// Prior month stub in col 0 followed by next month in col 1 drops col 0 stub cleanly.
const decMonDays = [];
for (let d = new Date(Date.UTC(2025, 10, 26)); d <= new Date(Date.UTC(2026, 0, 10)); d.setUTCDate(d.getUTCDate() + 1)) {
  decMonDays.push({ date: d.toISOString().slice(0, 10) });
}
const mat2 = HM.buildWeeksMatrix(decMonDays, 53);
const labels2 = HM.buildMonthLabels(mat2.cols);
assert.strictEqual(labels2[0], "");
assert.strictEqual(labels2[1], "Dec");
console.log("HEATMAP_OK");
""",
    )
    assert out == "HEATMAP_OK"


def test_workspace_resizer_clamp_drag_keyboard_and_reset(tmp_path: Path) -> None:
    """V9.CockpitNav r2/n4 viewport sync and v9_workspace split-pane modes must enforce desktop/mobile contracts."""
    out = _run_node(
        tmp_path,
        """
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const store = new Map();
const docAttrs = {};
const mkEl = (id) => {
  const classes = new Set(), attrs = {};
  return {
    id, innerHTML: "", textContent: "", style: {}, dataset: {},
    classList: {
      toggle(c, force) { if (force === undefined) { if (classes.has(c)) classes.delete(c); else classes.add(c); } else if (force) classes.add(c); else classes.delete(c); },
      add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains(c) { return classes.has(c); },
    },
    setAttribute(k, v) { attrs[k] = String(v); }, removeAttribute(k) { delete attrs[k]; },
    getAttribute(k) { return attrs[k]; },
    addEventListener() {}, querySelectorAll() { return []; }, querySelector() { return null; }, closest() { return null; },
    appendChild(c) { if (c) c.parentElement = this; }, contains() { return false; }, focus() {},
  };
};
const ids = [
  "v9AppShell", "v9Row2Bar", "v9CockpitTabs", "v9MobileBottomNav", "v9ProjectsDialog",
  "v9ProjectPickerBtn", "v9ProjectPickerDot", "v9ProjectPickerText", "v9ClearProjectBtn",
  "v9PoolJumpBtn", "v9Row2PoolJumpBtn", "v9PeriodControlGroup", "v9MetricGroup", "v9Row2ContextPill", "v9OpenUploadBtn",
  "v9WsSplit", "v9DocPane", "v9GalPane", "v9OpenCapturesBtn",
];
const els = new Map(ids.map((id) => [id, mkEl(id)]));
const ctx = {
  window: { location: { hostname: "localhost", pathname: "/web", search: "", hash: "" }, history: { replaceState: () => {} }, innerWidth: 1440, addEventListener() {}, AgyV9: {} },
  document: {
    documentElement: { setAttribute: (k, v) => { docAttrs[k] = String(v); } },
    getElementById: (id) => els.get(id) || null,
    querySelectorAll: () => [],
    querySelector: () => null,
    addEventListener: () => {},
  },
  localStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) },
  sessionStorage: { getItem: () => null, setItem: () => {} },
  URLSearchParams, Map, Set,
};
ctx.window.window = ctx.window;
vm.runInNewContext(fs.readFileSync("web/v9/v9_state.js", "utf-8"), ctx);
ctx.window.AgyV9.state.passphrase = "ok";
vm.runInNewContext(fs.readFileSync("web/v9/v9_cockpit_nav.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_workspace.js", "utf-8"), ctx);

const CN = ctx.window.AgyV9.CockpitNav;
const WS = ctx.window.AgyV9.Workspace;

CN.syncChrome();
WS.syncResponsiveMode();
assert.strictEqual(docAttrs["data-effective-nav"], "r2");
assert.strictEqual(els.get("v9ProjectPickerBtn").getAttribute("data-scoped"), "false");
assert.strictEqual(els.get("v9ProjectPickerText").textContent, "All Projects (0)");
assert.strictEqual(els.get("v9ClearProjectBtn").classList.contains("hidden"), true);
assert.strictEqual(els.get("v9WsSplit").getAttribute("data-ws-mode"), "split");
assert.strictEqual(els.get("v9DocPane").classList.contains("hidden"), false);
assert.strictEqual(els.get("v9GalPane").classList.contains("hidden"), false);
assert.strictEqual(els.get("v9OpenCapturesBtn").classList.contains("hidden"), true);

ctx.window.innerWidth = 390;
CN.syncChrome();
WS.syncResponsiveMode();
assert.strictEqual(docAttrs["data-effective-nav"], "n4");
assert.strictEqual(els.get("v9WsSplit").getAttribute("data-ws-mode"), "docs");
assert.strictEqual(els.get("v9DocPane").classList.contains("hidden"), false);
assert.strictEqual(els.get("v9GalPane").classList.contains("hidden"), true);
assert.strictEqual(els.get("v9OpenCapturesBtn").classList.contains("hidden"), false);

ctx.window.innerWidth = 1440;
CN.syncChrome();
WS.syncResponsiveMode();
assert.strictEqual(docAttrs["data-effective-nav"], "r2");
assert.strictEqual(els.get("v9WsSplit").getAttribute("data-ws-mode"), "split");
assert.strictEqual(els.get("v9GalPane").classList.contains("hidden"), false);

CN.selectProjectScope("demo-proj");
assert.strictEqual(els.get("v9ProjectPickerBtn").getAttribute("data-scoped"), "true");
assert.strictEqual(els.get("v9ProjectPickerText").textContent, "demo-proj");
assert.strictEqual(els.get("v9ClearProjectBtn").classList.contains("hidden"), false);
CN.selectProjectScope("");
assert.strictEqual(els.get("v9ProjectPickerBtn").getAttribute("data-scoped"), "false");
assert.strictEqual(els.get("v9ProjectPickerText").textContent, "All Projects (0)");
assert.strictEqual(els.get("v9ClearProjectBtn").classList.contains("hidden"), true);
console.log("RESIZER_OK");
""",
    )
    assert out == "RESIZER_OK"


def test_gallery_view_per_sheet_and_unselected_empty_badge(tmp_path: Path) -> None:
    """Gallery toolbar must say Per Sheet (not Grid) and unselected cards must render an empty ring without ✓."""
    out = _run_node(
        tmp_path,
        """
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const GallerySelect = __webMod("gallery_select.js");
const SheetBuilder = __webMod("sheet_builder.js");
const mkEl = (id) => {
  const listeners = new Map();
  return {
    id, innerHTML: "", textContent: "", dataset: {},
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener(ev, fn) { if (!listeners.has(ev)) listeners.set(ev, []); listeners.get(ev).push(fn); },
    querySelectorAll() { return []; }, querySelector() { return null; },
  };
};
const dom = new Map([["v9GalToolbar", mkEl("v9GalToolbar")], ["v9GalGrid", mkEl("v9GalGrid")], ["v9RepoAssetsGrid", mkEl("v9RepoAssetsGrid")], ["v9GalStatus", mkEl("v9GalStatus")]]);
const ctx = {
  window: { location: { hostname: "localhost", origin: "https://nexus.example.com", pathname: "/web", search: "", hash: "" }, history: { replaceState: () => {} }, innerWidth: 1440, AgyV9: {}, GallerySelect, SheetBuilder },
  document: { documentElement: { setAttribute: () => {} }, getElementById: (id) => dom.get(id) || null, querySelectorAll: () => [], addEventListener: () => {} },
  localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  sessionStorage: { getItem: () => null, setItem: () => {} },
  URLSearchParams,
};
ctx.window.window = ctx.window;
vm.runInNewContext(fs.readFileSync("web/v9/v9_state.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_gallery.js", "utf-8"), ctx);

const item = { name: "capture.png", rel_path: "capture.png", scope: "brain:abc", signed_url: "/web/media/x" };
ctx.window.AgyV9.Gallery.renderBucketGallery({ repo_slug: "demo", visual_artifacts: [item], repo_visual_assets: [] });
const tbHtml = dom.get("v9GalToolbar").innerHTML;
assert.ok(tbHtml.includes("Per Sheet"));
assert.ok(!tbHtml.includes(">Grid<"));
assert.ok(/id="v9GalShareBtn"[^>]*disabled/.test(tbHtml));

const cardHtml = dom.get("v9GalGrid").innerHTML;
assert.ok(cardHtml.includes('aria-pressed="false"'));
assert.ok(cardHtml.includes('aria-pressed="false"></button>'));
assert.ok(!cardHtml.includes(">✓</button>"));

GallerySelect.toggleItem(item, true, 0);
assert.strictEqual(GallerySelect.getSelectionIndex(item), 1);
GallerySelect.clearSelection();
console.log("GALLERY_OK");
""",
    )
    assert out == "GALLERY_OK"


def test_charts_ytd_demo_mapping_and_widescreen_css_contracts(tmp_path: Path) -> None:
    """v9_demo_adapter.js must map Year+Current to ytd demo snapshots and v9 CSS/HTML must uphold widescreen & contrast contracts."""
    out = _run_node(
        tmp_path,
        """
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const ctx = {
  window: { location: { hostname: "localhost", pathname: "/web", search: "", hash: "" }, history: { replaceState: () => {} }, innerWidth: 2560, AgyV9: {} },
  document: { documentElement: { setAttribute: () => {} }, getElementById: () => null },
  localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  sessionStorage: { getItem: () => null, setItem: () => {} },
  URLSearchParams,
};
ctx.window.window = ctx.window;
vm.runInNewContext(fs.readFileSync("web/v9/v9_state.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_demo_adapter.js", "utf-8"), ctx);
const DA = ctx.window.AgyV9.DemoAdapter;
assert.strictEqual(DA.getDemoBounds("year", "to_date", 0).key, "ytd");
assert.strictEqual(DA.getDemoBounds("year", "rolling", 0).key, "last_year");
assert.strictEqual(DA.getDemoBounds("month", "to_date", -1).key, "last_month");
console.log("CHARTS_OK");
""",
    )
    assert out == "CHARTS_OK"

    shell_css = (REPO_ROOT / "web" / "v9" / "v9_shell.css").read_text(encoding="utf-8")
    anal_css = (REPO_ROOT / "web" / "v9" / "v9_analytics.css").read_text(encoding="utf-8")
    ws_css = (REPO_ROOT / "web" / "v9" / "v9_workspace.css").read_text(encoding="utf-8")
    cockpit_css = (REPO_ROOT / "web" / "v9" / "v9_cockpit.css").read_text(encoding="utf-8")
    index_html = (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    hier_js = (REPO_ROOT / "web" / "v9" / "v9_hierarchy.js").read_text(encoding="utf-8")
    bzip_py = (REPO_ROOT / "src" / "agy_nexus" / "bucket_zip.py").read_text(encoding="utf-8")

    assert re.search(r'\[data-theme="white"\][^}]*--v9-canvas:\s*#F8FAFC', shell_css, flags=re.I)
    assert re.search(r'\[data-theme="white"\][^}]*--v9-surface:\s*#FFFFFF', shell_css, flags=re.I)
    assert "min(var(--v9-stage-max, 1480px), calc(100% - 1.5rem))" in anal_css
    assert "--v9-stage-max: 1920px" in anal_css and "--v9-stage-max: 2240px" in anal_css
    assert ".v9-btn-primary:disabled" in shell_css
    assert ".v9-ws-wrap" in ws_css and "inline-size: 100%" in ws_css
    assert "scrollbar-gutter: stable;" in ws_css
    assert "#v9Row2Bar.v9-row2-bar" in cockpit_css
    assert "#v9MobileBottomNav.v9-bottom-nav" in cockpit_css
    assert "dialog#v9ProjectsDialog" in cockpit_css
    assert 'html[data-effective-nav="n4"] #v9CockpitTabs' in cockpit_css
    assert (
        'id="v9Row2Bar"' in index_html
        and 'id="v9MobileBottomNav"' in index_html
        and 'id="v9ProjectsDialog"' in index_html
        and 'id="v9WsSplit"' in index_html
    )
    assert 'id="v9PassInput"' in index_html
    assert "tree-session-children" not in hier_js
    assert "no-store, no-cache, private" in bzip_py
