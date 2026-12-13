"""tests/test_v460_checkpoint2.py — AGY-Nexus v4.6.0 Checkpoint 2 Verification Suite."""
from __future__ import annotations

import asyncio, gzip, html, json, re, subprocess, sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"
DIST_DIR = V9_DIR / "dist"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import release_poller, web_boot, web_routes
import agy_nexus.config as cfg

PURGED_LEGACY_FILES = (
    "styles.css", "workspace.css", "app.js", "charts.js", "demo_data.js", "explorer.js",
    "gallery_view.js", "health.js", "heatmap.js", "hierarchy.js", "markdown_renderer.js",
    "palettes.js", "uploads.js", "workspace_resizer.js",
    "v9/vendor/echarts-layers.js", "v9/vendor/echarts-schedule-heatmap.js",
)


async def _call_asgi(path: str, *, method: str = "GET", raw_qs: str = "", headers: list[tuple[bytes, bytes]] | None = None, body: bytes = b"") -> tuple[bool, int, dict[str, str], bytes]:
    sent: list[dict[str, Any]] = []
    req_done = False

    async def _receive() -> dict[str, Any]:
        nonlocal req_done
        if not req_done:
            req_done = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    handled = await web_routes.handle_web_request({"type": "http", "method": method, "path": path, "headers": headers or [], "client": ("127.0.0.1", 50000)}, _receive, _send, WEB_DIR, path, method, headers or [], raw_qs=raw_qs)
    start = next((m for m in sent if m.get("type") == "http.response.start"), {})
    hdrs = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}
    out_body = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return handled, int(start.get("status", 0)), hdrs, out_body


def _run_node_script(tmp_path: Path, name: str, script: str) -> dict[str, Any]:
    target = tmp_path / name
    target.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(target)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node probe failed ({name}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v460_bundles_purged_files_and_asgi_immutable_cache() -> None:
    """Verify build_web_bundles --check, purged legacy files, and immutable/gzip/ETag vs no-store headers."""
    chk = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "build_web_bundles.py"), "--check"], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert chk.returncode == 0, f"build_web_bundles --check failed:\n{chk.stdout}\n{chk.stderr}"

    for rel in PURGED_LEGACY_FILES:
        assert not (WEB_DIR / rel).exists(), f"Purged file still exists: web/{rel}"
        assert rel not in web_routes.PWA_ASSETS, f"Purged file still in PWA_ASSETS: {rel}"

    manifest = json.loads((DIST_DIR / "bundle_manifest.json").read_text(encoding="utf-8"))
    assert manifest.get("partial") is False and len(manifest.get("bundles", {})) == 5

    async def _probe() -> None:
        for b in manifest["bundles"].values():
            rel_path, web_path = b["rel_path"], b["web_path"]
            assert rel_path in web_routes.PWA_ASSETS
            handled, st, hdrs, body = await _call_asgi(web_path, raw_qs="v=4.9.2", headers=[(b"accept-encoding", b"gzip")])
            assert handled and st == 200
            assert hdrs.get("cache-control") == "public, max-age=31536000, immutable"
            etag = hdrs.get("etag", "")
            assert etag.startswith('"') and etag.endswith('"') and not etag.startswith("W/")
            assert "accept-encoding" in hdrs.get("vary", "").lower()
            if b["bytes"] > 512:
                assert hdrs.get("content-encoding") == "gzip"
                assert len(gzip.decompress(body)) == b["bytes"]
            _, st304, hdr304, body304 = await _call_asgi(web_path, headers=[(b"if-none-match", etag.encode("ascii"))])
            assert st304 == 304 and body304 == b"" and hdr304.get("cache-control") == "public, max-age=31536000, immutable"

        for ep in ("/web", "/web/v9", "/web/sw.js"):
            handled, st, hdrs, _ = await _call_asgi(ep, headers=[(b"if-none-match", b"*")])
            assert handled and st == 200 and hdrs.get("cache-control", "").startswith("no-store")

    asyncio.run(_probe())


def test_v460_manifest_fa_sprite_relay_tab_and_clean_text_gates() -> None:
    """Verify standalone manifest, <3 KB FA SVG sprite, Relay tab, zero !important, zero emoji, zero 'quota pacing'."""
    mf = json.loads((WEB_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert mf["display"] == "standalone" and mf["start_url"] == "/web" and mf["scope"] == "/"
    icon_specs = {(ic.get("src"), ic.get("sizes"), ic.get("purpose"), ic.get("type")) for ic in mf["icons"]}
    assert ("/web/icon-192.png", "192x192", "any", "image/png") in icon_specs
    assert ("/web/icon-512.png", "512x512", "maskable", "image/png") in icon_specs
    assert ("/web/icon.svg", "any", "any", "image/svg+xml") in icon_specs

    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert v9_html == (WEB_DIR / "index.html").read_text(encoding="utf-8")
    sprite_m = re.search(r'<svg class="v9-icon-sprite"[\s\S]*?</svg>', v9_html)
    assert sprite_m and len(sprite_m.group(0).encode("utf-8")) < 3072
    for sym_id in ("fa-chart-line", "fa-folder-open", "fa-inbox", "fa-bell", "fa-circle-info", "fa-key", "fa-gear"):
        assert f'id="{sym_id}"' in sprite_m.group(0)

    row2_m = re.search(r'<nav[^>]*id="v9Row2Bar"[^>]*>([\s\S]*?)</nav>', v9_html)
    assert row2_m and len(re.findall(r'<button[^>]*role="tab"[^>]*>', row2_m.group(1))) == 6
    for tab_id, tab_label in (
        ("v9TabAnalytics", "Analytics"),
        ("v9TabBilling", "Billing Metrics"),
        ("v9TabHandoffs", "Handoffs"),
        ("v9TabRelays", "Relays"),
        ("v9TabDocs", "Docs & Captures"),
        ("v9TabGit", "Git"),
    ):
        tab_m = re.search(rf'<button[^>]*id="{tab_id}"[^>]*>([\s\S]*?)</button>', row2_m.group(1))
        assert tab_m and f">{tab_label}<" in html.unescape(tab_m.group(1))
    assert row2_m.group(1).index('id="v9TabAnalytics"') < row2_m.group(1).index('id="v9TabBilling"')
    assert not re.search(r"\bv9TabRelay\b", v9_html) and "v9TabWorkspace" not in v9_html and "v9TabPools" not in v9_html

    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF]")
    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    for p in [*V9_DIR.glob("*.css"), *V9_DIR.glob("*.js"), V9_DIR / "index.html", *DIST_DIR.glob("v9_*.min.*")]:
        txt = p.read_text(encoding="utf-8")
        assert not emoji_re.search(txt), f"Emoji found in {p.name}"
        if not p.name.startswith(("v9_vendor.", "v9_gallery_tools.")):
            assert not pictograph_re.search(txt), f"Pictograph found in {p.name}"
        assert "quota pacing" not in txt.lower(), f"'quota pacing' found in {p.name}"
        if p.suffix == ".css":
            assert "!important" not in txt, f"!important found in {p.name}"
    for doc_p in (REPO_ROOT / "docs").glob("*.md"):
        doc_txt = doc_p.read_text(encoding="utf-8")
        assert "quota pacing" not in doc_txt.lower(), f"'quota pacing' found in {doc_p.name}"


def test_v460_four_palettes_charts_seam_and_state_vm(tmp_path: Path) -> None:
    """Verify 4 palettes x Light/Dark in v9_palettes.css, 1px bar seam in v9_charts.js, and Node VM state API."""
    pal_css = (V9_DIR / "v9_palettes.css").read_text(encoding="utf-8")
    for pal in ("maritime", "fjord", "jade", "telemetry"):
        assert f'[data-palette="{pal}"]' in pal_css
        assert f'[data-theme="dark"][data-palette="{pal}"]' in pal_css
    assert pal_css.count("--v9-bar-seam:") >= 8
    charts_js = (V9_DIR / "v9_charts.js").read_text(encoding="utf-8")
    assert 'borderColor: "transparent"' in charts_js and "borderWidth: 0" in charts_js

    script = f"""
const fs = require("fs"), vm = require("vm");
const attrs = {{}}, store = {{}}, events = [];
const storage = {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }} }};
const rootEl = {{ dataset: {{}}, setAttribute: (k, v) => {{ attrs[k] = String(v); if (k === "data-theme") rootEl.dataset.theme = String(v); }}, getAttribute: (k) => attrs[k] || null }};
const metaMap = {{ 'meta[name="theme-color"]': {{ setAttribute() {{}} }}, 'meta[name="color-scheme"]': {{ setAttribute() {{}} }} }};
const ctx = {{
  Set, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, URLSearchParams, WeakMap, CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
  localStorage: storage, sessionStorage: storage,
  window: null, innerWidth: 1280, location: {{ search: "", hash: "", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState() {{}} }},
  matchMedia: () => ({{ matches: true, addEventListener() {{}}, removeEventListener() {{}} }}),
  dispatchEvent: (ev) => events.push(ev.type),
  document: {{ documentElement: rootEl, readyState: "complete", querySelector: (s) => metaMap[s] || null, querySelectorAll: () => [], getElementById: () => null, addEventListener() {{}} }},
}};
ctx.window = ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_state.js"))}, "utf8"), ctx);
const V9 = ctx.AgyV9;
V9.applyPalette("fjord");
const pal1 = attrs["data-palette"], cLight = V9.getSeriesColor(0);
V9.applyPalette("invalid-pal");
const palFallback = attrs["data-palette"];
V9.applyAppearance("dark", false);
const darkTheme = attrs["data-theme"], cDark = V9.getSeriesColor(0);
V9.applyAppearance("auto", true);
const autoTheme = attrs["data-theme"];
V9.applyPalette("telemetry");
console.log(JSON.stringify({{ pal1, palFallback, darkTheme, autoTheme, pal2: attrs["data-palette"], cLight, cDark, events }}));
"""
    out = _run_node_script(tmp_path, "v460_state_palettes.cjs", script)
    assert out["pal1"] == "fjord" and out["palFallback"] == "maritime" and out["pal2"] == "telemetry"
    assert out["darkTheme"] == "dark" and out["autoTheme"] == "dark-paper"
    assert out["cLight"] != out["cDark"]
    assert "v9-palette-changed" in out["events"] and "v9-theme-changed" in out["events"]


def test_v460_settings_about_modals_vm_and_opt_out_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Settings/About modals in Node VM and opt_out=False overriding static settings.json in poller & web_boot."""
    script = f"""
const fs = require("fs"), vm = require("vm");
function mkEl(tag, id) {{
  const cls = new Set(), attrs = {{ id }};
  return {{
    tagName: tag.toUpperCase(), id, open: false, checked: false, disabled: false, value: "", textContent: "", style: {{}}, dataset: {{}}, children: [],
    classList: {{ add: (c) => cls.add(c), remove: (c) => cls.delete(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? cls.add(c) : cls.delete(c), f)), contains: (c) => cls.has(c) }},
    setAttribute: (k, v) => {{ attrs[k] = String(v); }}, getAttribute: (k) => (k in attrs ? attrs[k] : null), removeAttribute: (k) => {{ delete attrs[k]; }},
    addEventListener() {{}}, querySelectorAll: () => [], replaceChildren() {{ this.children = []; }}, appendChild(c) {{ this.children.push(c); }}, removeChild() {{}}, focus() {{}},
    showModal() {{ this.open = true; }}, close() {{ this.open = false; }},
  }};
}}
const ids = ["v9SettingsBtn","v9SettingsDialog","v9SettingsCloseBtn","v9SettingsDoneBtn","v9PaperSurfaceToggle","v9SettingsLimit5h","v9SettingsLimit7d","v9SettingsBudgetErr","v9SettingsBudgetSaveBtn","v9SettingsBudgetForm","v9SettingsUpdateCheck","v9SettingsUpdateStatus","v9AboutBtn","v9AboutDialog","v9AboutCloseBtn","v9AboutDoneBtn","v9AboutRefreshBtn","v9AboutCopyCmdBtn","v9AboutInstalled","v9AboutLatest","v9AboutBadge","v9AboutNotes","v9AboutNotesSource","v9AboutUpgradeCmd","v9AboutLinks","v9AboutContributors","v9MetricGlossary","v9UpdateDot","v9AboutStatus"];
const els = Object.fromEntries(ids.map((id) => [id, mkEl(id.endsWith("Dialog") ? "dialog" : "div", id)]));
const store = {{}};
const storage = {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }} }};
const apiCalls = [];
const ctx = {{
  Set, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, URL, WeakSet, CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
  localStorage: storage, setTimeout, clearTimeout,
  document: {{
    documentElement: {{ getAttribute: () => "maritime", setAttribute() {{}} }},
    getElementById: (id) => els[id] || null,
    createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""), createTextNode: (s) => ({{ text: s }}),
  }},
  AgyV9: {{
    state: {{ demoMode: false, theme: "white", palette: "maritime", density: "d2", releaseInfo: {{ installed_version: "4.4.0", latest_tag: "v4.5.0", update_available: true, opt_out: true }} }},
    applyPalette: (p) => {{ ctx.AgyV9.state.palette = p; }}, applyAppearance: () => {{}}, applyTheme: () => {{}}, applyDensity: () => {{}}, showToast: () => {{}},
    apiFetch: async (path, init) => {{ apiCalls.push({{ path, body: init?.body }}); return {{ ok: true, opt_out: false, update_available: true, latest_tag: "v4.5.0", installed_version: "4.4.0", release_notes: "## v4.5.0\\n- Dual pacers" }}; }},
  }},
}};
ctx.window = ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_settings.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_about_modal.js"))}, "utf8"), ctx);
(async () => {{
  ctx.AgyV9.Settings.openDialog();
  const res = await ctx.AgyV9.Settings.setReleaseOptOut(false);
  ctx.AgyV9.AboutModal.openDialog();
  console.log(JSON.stringify({{
    settingsOpen: els.v9SettingsDialog.open, aboutOpen: els.v9AboutDialog.open,
    optOutAfter: res.opt_out, dotHidden: els.v9UpdateDot.classList.contains("hidden"),
    badgeStatus: els.v9AboutBadge.dataset.status, glossaryCount: els.v9MetricGlossary.children.length,
    apiCalls,
  }}));
}})();
"""
    out = _run_node_script(tmp_path, "v460_modals.cjs", script)
    assert out["settingsOpen"] and out["aboutOpen"] and out["optOutAfter"] is False
    assert out["dotHidden"] is False and out["badgeStatus"] == "update-available" and out["glossaryCount"] >= 4
    assert out["apiCalls"] and out["apiCalls"][0]["path"] == "/web/api/release/metadata"

    bg_dir = tmp_path / "bg_optout"
    bg_dir.mkdir(parents=True, exist_ok=True)
    (bg_dir / "settings.json").write_text(json.dumps({"opt_out": True}), encoding="utf-8")
    monkeypatch.setattr(
        release_poller, "_http_get_json",
        lambda url, *a, **k: (200, {"etag": '"c1"'}, [{"login": "octocat", "contributions": 5}]) if "contributors" in url else (200, {"etag": '"e1"'}, {"tag_name": "v4.6.0", "body": "- Test release"}),
    )
    polled = release_poller.poll_release_metadata(bg_dir=bg_dir, force_refresh=True, opt_out=False, repo_root=REPO_ROOT)
    assert polled["opt_out"] is False and polled["latest_tag"] == "v4.6.0"

    cached = release_poller._read_json_dict(bg_dir / release_poller._CACHE_FILENAME)
    assert cached.get("opt_out") is False
    assert web_boot._resolve_opt_out_flag(bg_dir, cached) is False
    boot_doc = web_boot.build_boot_summary_payload(data_dir=tmp_path, bg_dir=bg_dir, warm_bundle={"kpis": {"window_steps": 10}, "code_health": {"version": {"installed_version": "4.4.0", "latest_version": "4.6.0", "update_available": True, "opt_out": False}}})
    assert boot_doc["version_info"]["opt_out"] is False and boot_doc["update_available"] is True


def test_v460_boot_summary_four_tiles_project_scope_and_pacers_vm(tmp_path: Path) -> None:
    """Verify <8 KB boot extras, 4-tile Boot/Bundle rendering, ?project= preservation, and 5h/7d Pacer Node VM checks."""
    bg_dir = tmp_path / "bg_boot"
    bg_dir.mkdir(parents=True, exist_ok=True)
    warm = {
        "kpis": {"window_steps": 140, "window_tool_calls": 520, "window_tokens": 2500000, "cached_input_tokens": 1800000, "uncached_input_tokens": 600000, "window_cost_usd": 420.5, "total_conversations": 7, "active_days": 9},
        "billing_comparison": {"active_profile": "ultra-20x", "plan_monthly_usd": 249.99},
        "quota_and_pools": {"active_tier_profile": "ultra-20x", "pools": {"google": {"call_share_pct": 88.0, "bucket_5h": {"remaining_pct": 85.0}, "bucket_weekly": {"remaining_pct": 70.0}}, "claude": {"call_share_pct": 12.0, "bucket_5h": {"remaining_pct": 100.0}, "bucket_weekly": {"remaining_pct": 95.0}}}},
        "error_summary": {"total_errors": 2, "by_category": [{"key": "timeout_stream_drop", "count": 1}]},
        "code_health": {"version": {"installed_version": "4.4.0", "latest_version": "4.4.0", "update_available": False}},
    }
    boot = web_boot.build_boot_summary_payload(data_dir=tmp_path, bg_dir=bg_dir, warm_bundle=warm)
    assert len(json.dumps(boot, separators=(",", ":")).encode("utf-8")) < 8192
    ks = boot["kpis_summary"]
    for key in ("window_tools", "cached_tokens", "cache_hit_pct", "pool_split", "subscription_multiplier"):
        assert key in ks
    assert ks["window_tools"] == 520 and ks["pool_split"]["target_google_pct"] == 90.0

    assert '"pacer_summary"' not in (WEB_DIR / "demo_snapshot.js").read_text(encoding="utf-8")

    script = f"""
const fs = require("fs"), vm = require("vm");
const mkNode = (id) => ({{ id, innerHTML: "", attrs: {{}}, classes: new Set(), classList: {{ add(c){{this._s.add(c);}}, remove(c){{this._s.delete(c);}}, toggle(c,f){{f?this._s.add(c):this._s.delete(c);}} }}, setAttribute(k,v){{this.attrs[k]=String(v);}}, getAttribute(k){{return this.attrs[k]||null;}}, removeAttribute(k){{delete this.attrs[k];}}, addEventListener(){{}}, querySelectorAll: ()=>[], closest: ()=>null }});
const kpiGrid = mkNode("v9KpiGrid"); kpiGrid.classList._s = kpiGrid.classes;
const liveCard = mkNode("v9LiveQuotaCard");
const histUrls = [];
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, WeakSet, WeakMap,
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
  localStorage: {{ getItem: () => null, setItem() {{}} }}, sessionStorage: {{ getItem: () => null, setItem() {{}} }},
  innerWidth: 1280, location: {{ search: "?project=proj-alpha", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState: (_s, _t, u) => histUrls.push(u) }},
  addEventListener() {{}}, dispatchEvent() {{}},
  document: {{
    documentElement: {{ dataset: {{}}, setAttribute() {{}}, getAttribute: () => "white" }},
    readyState: "complete", getElementById: (id) => (id === "v9KpiGrid" ? kpiGrid : (id === "v9LiveQuotaCard" ? liveCard : null)),
    querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}},
  }},
}};
ctx.window = ctx.globalThis = ctx;
["v9_state.js", "v9_spark_bars.js", "v9_quota_cards.js", "v9_project_view.js", "v9_analytics.js", "v9_pacer_math.js", "v9_burndown.js", "v9_demo_quota.js", "v9_live_quota.js"].forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx));
const V9 = ctx.AgyV9;
const bootDoc = {json.dumps(boot)};
// 1. Project scope preservation on boot summary + scoped renderKpiCards
V9.syncUrlState();
V9.Analytics.renderBootSummary(bootDoc);
const bootSkippedForProject = kpiGrid.innerHTML === "";
V9.Analytics.renderKpiCards({{
  period: {{ total_days: 30 }}, project_scope: {{ project_id: "proj-alpha", name: "Alpha", active_days: 5, share_of_fleet_pct: 40, window_cost_usd: 12.5, context_budget: {{ max_steps: 400, seam_steps: 1200 }} }},
  kpis: {{ window_steps: 400, window_tokens: 50000, active_days: 5 }}, project_hierarchy: {{ top_projects: [{{ project_id: "proj-alpha", sessions_count: 2, active_sessions_count: 1, completed_sessions_count: 1 }}] }},
  model_usage_vs_target: [], quota_and_pools: {{ pools: {{}} }},
}});
const projHtml = kpiGrid.innerHTML;

// 2. Unscoped 4-tile Boot & Bundle rendering
V9.state.soloProject = "";
V9.Analytics.renderBootSummary(bootDoc);
const bootHtml = kpiGrid.innerHTML;
const bundle = {{
  period: {{ total_days: 30 }},
  kpis: {{ window_steps: 200, window_tool_calls: 700, window_tokens: 3000000, cached_input_tokens: 2000000, uncached_input_tokens: 800000, output_tokens: 200000, window_cost_usd: 500, total_conversations: 8, active_days: 10 }},
  model_usage_vs_target: [{{ model_key: "carbon", label: "Gemini 4 Carbon", pool: "Google", pool_key: "google", actual_calls: 180, actual_pct: 90, target_pct: 90, est_tokens: 2700000, est_cost_usd: 450 }}, {{ model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", pool: "Partner", pool_key: "claude", actual_calls: 20, actual_pct: 10, target_pct: 10, est_tokens: 300000, est_cost_usd: 50 }}],
  quota_and_pools: {{
    active_tier_profile: "ultra-20x", active_mainchat_model: {{ model_key: "carbon", label: "Gemini 4 Carbon" }},
    live_quota: {{ state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 5 }},
    pools: {{
      google: {{ status: "HEALTHY", call_share_pct: 90, total_429_count: 0, bucket_5h: {{ remaining_pct: 80, elapsed_pct: 40, has_active_reset: true }}, bucket_weekly: {{ remaining_pct: 60, elapsed_pct: 35, has_active_reset: true }}, burn_5h: {{ steps: 80, tokens: 120000, cost_usd: 4.5 }}, burn_7d: {{ steps: 900, tokens: 1500000, cost_usd: 55.0 }} }},
      claude: {{ status: "HEALTHY", call_share_pct: 10, total_429_count: 0, bucket_5h: {{ remaining_pct: 100, elapsed_pct: 0, has_active_reset: false }}, bucket_weekly: {{ remaining_pct: 85, elapsed_pct: 35, has_active_reset: true, early_refill_detected: true }}, burn_5h: {{ steps: 0, tokens: 0, cost_usd: 0 }}, burn_7d: {{ steps: 90, tokens: 200000, cost_usd: 12.0 }} }},
    }},
  }},
}};
V9.state.demoMode = true;
V9.DemoQuota.decorate(bundle);
V9.Analytics.renderKpiCards(bundle);
const bundleHtml = kpiGrid.innerHTML;

// 3. Pacers across Steps/Tokens/Cost + solo/mute + Standby/Cold-Start/Early-Refill
const pacer = V9.DemoQuota.buildDemoPacerPayload(bundle);
pacer.buckets.google_5h.cold_start = true; pacer.buckets.google_5h.cycle_state = "COLD_START"; pacer.buckets.google_5h.sample_count = 1;
pacer.buckets.google_5h.active_curve = [{{ elapsed_pct: 40, remaining_pct: 80 }}];
pacer.buckets.claude_weekly.early_refill_detected = true;
const projSteps = V9.Burndown.computeWindowProjection("5h", pacer, bundle, "steps", "all");
const projTokens = V9.Burndown.computeWindowProjection("7d", pacer, bundle, "tokens", "all");
const projCost = V9.Burndown.computeWindowProjection("7d", pacer, bundle, "cost", "google");
const opt5 = V9.Burndown.buildPacerChartOption("5h", pacer, bundle, {{ metric: "steps", poolFilter: "all" }});
const opt7All = V9.Burndown.buildPacerChartOption("7d", pacer, bundle, {{ metric: "cost", poolFilter: "all" }});
const optSolo = V9.Burndown.buildPacerChartOption("7d", pacer, bundle, {{ metric: "cost", poolFilter: "google" }});
V9.LiveQuota.render(bundle);
const initialHtml = liveCard.innerHTML;
V9.LiveQuota.setPoolFilter("google", true);
const filterSolo = V9.LiveQuota.getPoolFilter();
const soloHtml = liveCard.innerHTML;
V9.LiveQuota.setPoolFilter("google", true);
const filterReset = V9.LiveQuota.getPoolFilter();
const unmutedHtml = liveCard.innerHTML;
console.log(JSON.stringify({{
  histUrls, bootSkippedForProject, projHtml, bootHtml, bundleHtml,
  bootCards: (bootHtml.match(/class="[^"]*v9-kpi-card[^"]*"/g) || []).length,
  bundleCards: (bundleHtml.match(/class="[^"]*v9-kpi-card[^"]*"/g) || []).length,
  stepsFmt: projSteps.metricValueFmt, tokensFmt: projTokens.metricValueFmt, costFmt: projCost.metricValueFmt,
  g5State: projSteps.pools.google.state, p5State: projSteps.pools.partner.state, p7Early: projTokens.pools.partner.earlyRefill,
  opt7AllSeries: opt7All.series.length, optSoloSeries: optSolo.series.length,
  soloGoogleOnly: optSolo.series.every((s) => String(s.id || "").startsWith("google_")),
  initialHtml, filterSolo, filterReset, soloHtml, unmutedHtml,
}}));
"""
    out = _run_node_script(tmp_path, "v460_tiles_pacers.cjs", script)
    assert any("?project=proj-alpha" in u for u in out["histUrls"])
    assert out["bootSkippedForProject"] is True and "Project Throughput" in out["projHtml"]
    assert out["bootCards"] == 4 and out["bundleCards"] == 4
    for lbl in ("Steps and Tools", "Tokens and Cache", "Live Pool Headroom", "Active IDE Model"):
        assert lbl in out["bootHtml"] and lbl in out["bundleHtml"]
    assert "Pool Split" not in out["bootHtml"] and "Pool Split" not in out["bundleHtml"]
    assert "steps" in out["stepsFmt"] and "tok" in out["tokensFmt"] and out["costFmt"].startswith(("$", "~$"))
    assert out["g5State"] == "COLD_START" and out["p5State"] == "STANDBY" and out["p7Early"] is True
    assert out["opt7AllSeries"] > out["optSoloSeries"] and out["soloGoogleOnly"] is True
    assert "520 tools" in out["bootHtml"] and "75% cached" in out["bootHtml"] and 'data-tile="use_in_ide"' in out["bootHtml"]
    assert "v9UseInIdeBtn" not in out["bootHtml"] and "Launch Card" not in out["bootHtml"] and "All pools clear" in out["bootHtml"]
    assert out["filterSolo"] == "google" and out["filterReset"] == "all"
    for pacer_html in (out["initialHtml"], out["soloHtml"], out["unmutedHtml"]):
        assert "v9-pacer-legend" in pacer_html
        for retired in ("data-v9-pool-filter", "v9-pacer-bars", "v9-pacer-bar-row", "v9-pacer-exp-chip", "v9PacerStatus"):
            assert retired not in pacer_html


def test_v460_sentinel_regression_fixes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify P1/P2 fixes: opt_out cache invalidation, release re-enable, NaN/timestamp guards, About object versions & showcase link, pacer fetch dedup."""
    assert web_boot._safe_float(float("nan")) == 0.0 and web_boot._safe_float(float("inf"), 1.5) == 1.5
    extras_5x = web_boot._build_kpis_extras(10, 50, 50, 199.98, None, {"active_tier_profile": "ultra-5x"})
    assert extras_5x["subscription_multiplier"]["plan_label"] == "Ultra 5x" and extras_5x["subscription_multiplier"]["plan_monthly_usd"] == 99.99
    bg = tmp_path / "bg"; bg.mkdir()
    (bg / "error_scan_cache.json").write_text(json.dumps({"cache_version": 2, "conversations": {"c1": {"events": [{"ts": 9e18, "category": "api_error"}]}}}), encoding="utf-8")
    assert web_boot._read_disk_error_counts(bg, "2026-01-01", "2026-12-31")["total_errors"] == 0
    warm = {"code_health": {"version": {"installed_version": "4.4.0", "latest_version": "4.4.0", "update_available": False, "opt_out": False, "notes_source": "github_release", "release_notes": "stale notes", "contributors": [{"login": "alice"}]}}}
    release_poller.poll_release_metadata(bg_dir=bg, opt_out=True, repo_root=REPO_ROOT)
    assert web_boot._read_local_release_info(bg, warm_bundle=warm)["opt_out"] is True
    monkeypatch.setattr(release_poller, "_http_get_json", lambda *a, **k: (200, {}, {"tag_name": "v4.5.0", "body": "## Live\n- Fixed.", "html_url": "https://github.com/FrankXLT/agy-nexus-mcp/releases/tag/v4.5.0"}))
    monkeypatch.setattr(release_poller, "_fetch_contributors", lambda *a, **k: ([], ""))
    re_enabled = release_poller.poll_release_metadata(bg_dir=bg, opt_out=False, repo_root=REPO_ROOT)
    assert re_enabled["opt_out"] is False and re_enabled["source"] == "github_release" and re_enabled["remote_version"] == "v4.5.0"
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg)
    monkeypatch.setattr(web_routes, "AGY_BG_DIR", bg)
    web_routes._stats_cache_put(("k",), b"{}", web_routes._STATS_CACHE_GEN)
    monkeypatch.setattr(web_boot, "_authorized_web_request", lambda _h, **_kw: True, raising=False)

    async def _run() -> None:
        _, status, _, _ = await _call_asgi("/web/api/release/metadata", method="POST", body=json.dumps({"opt_out": True}).encode("utf-8"))
        assert status == 200
        assert len(web_routes._STATS_CACHE) == 0

    monkeypatch.setattr(web_routes, "_authorized_web_request", lambda _h, **_kw: True)
    asyncio.run(_run())
    js = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}};
const mkEl = (id) => (elems[id] = elems[id] || {{ id, innerHTML: "", textContent: "", children: [], style: {{}}, attrs: {{}}, dataset: {{}}, classList: {{ _s: new Set(), add(c){{this._s.add(c);}}, remove(c){{this._s.delete(c);}}, toggle(c,f){{f?this._s.add(c):this._s.delete(c);}} }}, setAttribute(k,v){{this.attrs[k]=String(v);if(k==="href")this.href=String(v);}}, getAttribute(k){{return this.attrs[k]||null;}}, appendChild(c){{this.children.push(c);return c;}}, addEventListener(){{}}, querySelectorAll: ()=>[] }});
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, URL, Promise, URLSearchParams, WeakSet, WeakMap,
  AGY_STATIC_SHOWCASE: true, localStorage: {{ getItem: () => null, setItem() {{}} }}, sessionStorage: {{ getItem: () => null, setItem() {{}} }},
  location: {{ search: "", hash: "#analytics", pathname: "/demo/", hostname: "projects.oaworkbench.org" }}, history: {{ replaceState() {{}} }},
  addEventListener() {{}}, dispatchEvent() {{}}, setTimeout, clearTimeout,
  document: {{
    documentElement: {{ dataset: {{}}, setAttribute() {{}}, getAttribute: () => "white" }}, readyState: "complete",
    getElementById: mkEl, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}},
    createElement: (t) => ({{ tagName: t.toUpperCase(), className: "", textContent: "", attrs: {{}}, children: [], setAttribute(k,v){{this.attrs[k]=String(v);if(k==="href")this.href=String(v);}}, appendChild(c){{this.children.push(c);return c;}} }}),
    createTextNode: (t) => ({{ textContent: String(t) }}),
  }},
}};
ctx.window = ctx.globalThis = ctx;
["v9_state.js", "v9_about_modal.js", "v9_live_quota.js"].forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx));
const V9 = ctx.AgyV9;
V9.state.bundle = {{ code_health: {{ version: {{ installed: "4.9.0", remote: "v4.9.0" }} }} }};
V9.AboutModal.render();
const instTxt = mkEl("v9AboutInstalled").textContent, latestTxt = mkEl("v9AboutLatest").textContent;
const docsHref = (mkEl("v9AboutLinks").children.find((a) => a.textContent === "Docs") || {{}}).href;
let fetchCount = 0, resolveFetch = null;
V9.state.demoMode = false; V9.state.passphrase = "secret";
V9.apiFetch = () => {{ fetchCount += 1; return new Promise((r) => {{ resolveFetch = r; }}); }};
const p1 = V9.LiveQuota.ensurePacerLoaded(false, "g1"), p2 = V9.LiveQuota.ensurePacerLoaded(false, "g1");
V9.LiveQuota.dispose();
resolveFetch({{ ok: true, generated_at: "g1", buckets: {{ google_5h: {{}} }} }});
Promise.all([p1, p2]).then(() => console.log(JSON.stringify({{ instTxt, latestTxt, docsHref, samePromise: p1 === p2, fetchCount, pacerAfterDispose: V9.state.pacerData }})));
"""
    out = _run_node_script(tmp_path, "v460_sentinel_regression.cjs", js)
    assert out["instTxt"] == "4.9.0" and out["latestTxt"] == "v4.9.0"
    assert "[object Object]" not in out["instTxt"] and "[object Object]" not in out["latestTxt"]
    assert out["docsHref"] == "../docs/"
    assert out["samePromise"] is True and out["fetchCount"] == 1 and out["pacerAfterDispose"] is None

