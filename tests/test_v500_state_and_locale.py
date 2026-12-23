"""tests/test_v500_state_and_locale.py — State split, span persistence, display/locale & URL surface sync tests."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
V9_DIR = REPO_ROOT / "web" / "v9"


def _run_node(tmp_path: Path, name: str, script: str) -> dict[str, Any]:
    target = tmp_path / name
    target.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(target)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node probe failed ({name}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v500_state_split_line_budgets_and_hygiene() -> None:
    """Verify JS syntax, line budgets, zero banned pictographs/terminology, and toAbsUrl backslash guard."""
    limits = {
        "v9_state.js": 200,
        "v9_analytics_state.js": 500,  # <= 500L repo budget (includes v5.5.2 settle coordinator)
        "v9_workspaces_state.js": 280,
    }
    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    banned_word_re = re.compile(r"\b(relay|arc)\b", re.I)

    for fname, max_lines in limits.items():
        fpath = V9_DIR / fname
        assert fpath.is_file(), f"Missing {fpath}"
        txt = fpath.read_text(encoding="utf-8")
        lines = txt.splitlines()
        assert len(lines) <= max_lines, f"{fname} has {len(lines)} lines (> {max_lines})"
        assert not pictograph_re.search(txt), f"Pictograph/emoji found in {fname}"
        assert "Relay" not in txt and "ARC" not in txt, f"Banned terminology in {fname}"
        assert not banned_word_re.search(txt), f"Banned word match in {fname}"
        chk = subprocess.run(["node", "--check", str(fpath)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
        assert chk.returncode == 0, f"node --check failed for {fname}: {chk.stderr}"

    assert 's.includes("\\\\")' in (V9_DIR / "v9_state.js").read_text(encoding="utf-8")


def test_v500_core_state_standalone_vm_compatibility(tmp_path: Path) -> None:
    """Verify v9_state.js works standalone in Node VM, strips ?pass=, and exports core helpers."""
    script = f"""
const fs = require("fs"), vm = require("vm");
const store = {{}}, historyCalls = [], attrs = {{}};
const storage = {{
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => {{ store[k] = String(v); }},
  removeItem: (k) => {{ delete store[k]; }},
}};
const ctx = {{
  Set, Map, WeakMap, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, URL, URLSearchParams, Intl, Headers,
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
  setTimeout, clearTimeout,
  localStorage: storage, sessionStorage: storage,
  navigator: {{ clipboard: {{ writeText: async () => {{}} }} }},
  innerWidth: 1280,
  location: {{ hostname: "localhost", pathname: "/web/v9", search: "?pass=secret123&project=alpha", hash: "#analytics", href: "http://localhost/web/v9?pass=secret123&project=alpha#analytics", origin: "http://localhost" }},
  history: {{ replaceState: (_s, _t, u) => historyCalls.push(u) }},
  document: {{
    readyState: "complete",
    documentElement: {{ dataset: {{}}, setAttribute: (k, v) => {{ attrs[k] = String(v); }}, getAttribute: (k) => attrs[k] || null }},
    getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}},
  }},
  dispatchEvent() {{}},
}};
ctx.window = ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_state.js"))}, "utf8"), ctx);
const V9 = ctx.AgyV9;
console.log(JSON.stringify({{
  hasAlias: ctx.V9 === V9,
  historyCalls,
  soloProject: V9.state.soloProject,
  escaped: V9.escHtml("<a href='x'>&"),
  basePath: V9.getBasePath(),
  assetUrl: V9.toAssetUrl("web/icon.svg"),
  absBlockedBackslash: V9.toAbsUrl("foo\\\\bar"),
  absBlockedProto: V9.toAbsUrl("//evil.example/x"),
  absOk: V9.toAbsUrl("./sub/page.html"),
  fmtNum: [V9.fmtNum(12000), V9.fmtNum(2500000)],
  fmtUsd: [V9.fmtUsd(150), V9.fmtUsd(4.2)],
  fmtClock: V9.fmtClock("2026-12-05T15:07:00"),
  fmtDate: V9.fmtDate("2026-12-05"),
  headers: V9.authHeaders({{ Accept: "application/json" }}),
  hasApiFetch: typeof V9.apiFetch === "function",
  hasCopy: typeof V9.copyText === "function",
  hasTabs: typeof V9.initTabsA11y === "function",
  modelColorCarbon: V9.getModelColor("carbon"),
  spanTag: V9.getActiveSpanTag({{ timeframe: "quarter", horizon_mode: "to_date" }}),
}}));
"""
    out = _run_node(tmp_path, "v500_core_standalone.cjs", script)
    assert out["hasAlias"] is True
    assert out["historyCalls"] and "pass=" not in out["historyCalls"][0]
    assert out["soloProject"] == "alpha"
    assert out["escaped"] == "&lt;a href=&#39;x&#39;&gt;&amp;"
    assert out["basePath"] == "" and out["assetUrl"] == "/web/icon.svg"
    assert out["absBlockedBackslash"] == "" and out["absBlockedProto"] == ""
    assert out["absOk"] == "http://localhost/web/sub/page.html"
    assert out["fmtNum"] == ["12.0k", "2.50M"]
    assert out["fmtUsd"] == ["$150", "$4.20"]
    assert out["fmtClock"] == "15:07" and out["fmtDate"] == "2026-12-05"
    assert out["headers"] == {"Accept": "application/json"}
    assert out["hasApiFetch"] and out["hasCopy"] and out["hasTabs"]
    assert out["modelColorCarbon"] == "#3B82F6" and out["spanTag"] == "QTD"


def test_v500_analytics_span_persistence_and_display_locale(tmp_path: Path) -> None:
    """Verify span persistence, URL query overrides, display/locale prefs, and strictly-USD formatting."""
    script = f"""
const fs = require("fs"), vm = require("vm");
const store = {{}}, events = [];
const storage = {{
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => {{ store[k] = String(v); }},
  removeItem: (k) => {{ delete store[k]; }},
}};
function boot(searchStr) {{
  const ctx = {{
    Set, Map, WeakMap, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, URL, URLSearchParams, Intl, Headers,
    CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
    setTimeout, clearTimeout,
    localStorage: storage, sessionStorage: storage,
    innerWidth: 1280,
    location: {{ hostname: "localhost", pathname: "/web", search: searchStr || "", hash: "#analytics", href: "http://localhost/web", origin: "http://localhost" }},
    history: {{ replaceState() {{}} }},
    document: {{ readyState: "complete", documentElement: {{ dataset: {{}}, setAttribute() {{}}, getAttribute: () => null }}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}} }},
    dispatchEvent: (ev) => events.push({{ type: ev.type, detail: ev.detail }}),
  }};
  ctx.window = ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_state.js"))}, "utf8"), ctx);
  vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_analytics_state.js"))}, "utf8"), ctx);
  return ctx.AgyV9;
}}

const v1 = boot("");
const defaults = v1.getDisplayPrefs();
v1.persistAnalyticsSpan("year", "rolling");
const prefsSaved = v1.setDisplayPrefs({{
  clockFormat: "12h",
  dateFormat: "dmy",
  usdStyle: "cents",
  creditsPurchasedUsd: 42.5,
  effectivePlanCostUsd: 199.99,
}});
const billing1 = v1.getBillingOverrides();
const fmtCents = [v1.fmtUsd(150), v1.fmtUsd(1234.5), v1.fmtUsd(-4.2)];
const fmtCompact = [v1.fmtUsd(1500, {{ style: "compact" }}), v1.fmtUsd(2500000, {{ usdStyle: "compact" }}), v1.fmtUsd(150, {{ usdStyle: "compact" }})];
const fmtAuto = [v1.fmtUsd(150, {{ style: "auto" }}), v1.fmtUsd(150.4, {{ usdStyle: "cents" }}), v1.fmtUsd(4.2, {{ style: "auto" }})];
const dtIso = "2026-12-05T15:07:00";
const clk12 = v1.fmtClock(dtIso);
const clk24 = v1.fmtClock(dtIso, {{ format: "24h" }});
const dtDmy = v1.fmtDate("2026-12-05");
const dtIsoFmt = v1.fmtDate("2026-12-05", {{ format: "iso" }});
const dtMdy = v1.fmtDate("2026-12-05", {{ format: "mdy" }});
const dtFull = v1.fmtDateTime(dtIso);

// Fresh boot without URL override restores persisted span & prefs
const v2 = boot("");
const restoredSpan = {{ timeframe: v2.state.timeframe, mode: v2.state.mode, horizonMode: v2.state.horizonMode }};
const restoredPrefs = v2.getDisplayPrefs();

// URL query params override persisted span cleanly
const v3 = boot("?timeframe=quarter&horizon_mode=to_date");
const urlOverrideSpan = {{ timeframe: v3.state.timeframe, mode: v3.state.mode, horizonMode: v3.state.horizonMode }};

// Invalid/negative billing overrides sanitize cleanly; explicit 0 remains distinguishable from unset
v3.setDisplayPrefs({{ creditsPurchasedUsd: -10, effectivePlanCostUsd: "" }});
const billingSanitized = v3.getBillingOverrides();
v3.setDisplayPrefs({{ creditsPurchasedUsd: 0 }});
const billingZero = v3.getBillingOverrides();

console.log(JSON.stringify({{
  defaults, prefsSaved, billing1, fmtCents, fmtCompact, fmtAuto,
  clk12, clk24, dtDmy, dtIsoFmt, dtMdy, dtFull,
  restoredSpan, restoredPrefs, urlOverrideSpan, billingSanitized, billingZero,
  storeKeys: Object.keys(store).sort(),
  eventTypes: events.map((e) => e.type),
}}));
"""
    out = _run_node(tmp_path, "v500_analytics_locale.cjs", script)
    assert out["defaults"] == {
        "clockFormat": "auto",
        "dateFormat": "auto",
        "usdStyle": "auto",
        "creditsPurchasedUsd": None,
        "effectivePlanCostUsd": None,
    }
    assert out["billing1"] == {"creditsPurchasedUsd": 42.5, "effectivePlanCostUsd": 199.99}
    assert out["fmtCents"] == ["$150.00", "$1,234.50", "-$4.20"]
    assert out["fmtCompact"] == ["$1.5k", "$2.5M", "$150"]
    assert out["fmtAuto"] == ["$150", "$150.40", "$4.20"]
    assert out["clk12"] == "3:07 PM" and out["clk24"] == "15:07"
    assert out["dtDmy"] == "5 Dec 2026" and out["dtIsoFmt"] == "2026-12-05" and out["dtMdy"] == "Dec 5, 2026"
    assert out["dtFull"] == "5 Dec 2026 3:07 PM"
    assert out["restoredSpan"] == {"timeframe": "year", "mode": "rolling", "horizonMode": "rolling"}
    assert out["restoredPrefs"] == out["prefsSaved"]
    assert out["urlOverrideSpan"] == {"timeframe": "quarter", "mode": "to_date", "horizonMode": "to_date"}
    assert out["billingSanitized"] == {"creditsPurchasedUsd": None, "effectivePlanCostUsd": None}
    assert out["billingZero"] == {"creditsPurchasedUsd": 0, "effectivePlanCostUsd": None}
    for key in ("nexus_v9_timeframe", "nexus_v9_horizon_mode", "nexus_v9_clock_fmt", "nexus_v9_date_fmt", "nexus_v9_usd_style", "nexus_v9_credits_usd"):
        assert key in out["storeKeys"]
    assert "v9-display-prefs-changed" in out["eventTypes"]


def test_v500_workspaces_state_two_surfaces_and_url_sync(tmp_path: Path) -> None:
    """Verify strict 2-surface normalization (#relay/#workspaces/#notes -> workspace), notes state & URL sync."""
    script = f"""
const fs = require("fs"), vm = require("vm");
const store = {{}};
const storage = {{
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => {{ store[k] = String(v); }},
  removeItem: (k) => {{ delete store[k]; }},
}};
function runWs(search, hash, extraWin) {{
  const replaced = [];
  const ctx = {{
    Set, Map, WeakMap, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, URL, URLSearchParams, Intl, Headers,
    CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
    setTimeout, clearTimeout,
    localStorage: storage, sessionStorage: storage,
    innerWidth: 1280,
    location: {{ hostname: (extraWin && extraWin.hostname) || "localhost", pathname: "/web", search: search || "", hash: hash || "", href: "http://localhost/web", origin: "http://localhost" }},
    history: {{ replaceState: (_s, _t, u) => replaced.push(u) }},
    document: {{ readyState: "complete", documentElement: {{ dataset: {{}}, setAttribute() {{}}, getAttribute: () => null }}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}} }},
    dispatchEvent() {{}},
  }};
  if (extraWin && extraWin.staticShowcase) ctx.AGY_STATIC_SHOWCASE = true;
  ctx.window = ctx.globalThis = ctx;
  vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_state.js"))}, "utf8"), ctx);
  vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_analytics_state.js"))}, "utf8"), ctx);
  vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_workspaces_state.js"))}, "utf8"), ctx);
  return {{ V9: ctx.AgyV9, replaced }};
}}

const legRelay = runWs("", "#relay");
const legWsPlural = runWs("", "#workspaces");
const legNotes = runWs("", "#notes");
const sessJump = runWs("?session=sess_42&project=proj-a&demo=1", "#analytics");
const sessJumpInit = {{
  sv: sessJump.V9.state.surfaceView,
  sess: sessJump.V9.state.selectedSession,
  proj: sessJump.V9.state.selectedProjectId,
  demo: sessJump.V9.state.demoMode,
}};

// State mutations and URL sync
const r = sessJump.V9;
r.WorkspacesState.setWsSubView("notes");
r.state.passphrase = "unlocked-pass";
r.state.sessionUnlocked = true;
r.state.authMethod = "passphrase";
r.state.releaseInfo = {{ installed_version: "5.0.0" }};
r.WorkspacesState.setNotesFilter("decision");
r.WorkspacesState.setNotesSelectedId("note-9");
r.syncUrlState();
const syncedNotesUrl = sessJump.replaced[sessJump.replaced.length - 1];

r.WorkspacesState.setSurfaceView("analytics");
r.syncUrlState();
const syncedAnalUrl = sessJump.replaced[sessJump.replaced.length - 1];

// Static showcase omits ?demo=1
const statRun = runWs("?demo=1", "#notes", {{ staticShowcase: true, hostname: "example.github.io" }});
statRun.V9.syncUrlState();

console.log(JSON.stringify({{
  legRelay: {{ sv: legRelay.V9.state.surfaceView, sub: legRelay.V9.state.wsSubView }},
  legWsPlural: {{ sv: legWsPlural.V9.state.surfaceView, sub: legWsPlural.V9.state.wsSubView }},
  legNotes: {{ sv: legNotes.V9.state.surfaceView, sub: legNotes.V9.state.wsSubView }},
  sessJump: sessJumpInit,
  notesFilter: r.state.notesFilter,
  notesSelectedId: r.state.notesSelectedId,
  authState: {{ unlocked: r.state.sessionUnlocked, method: r.state.authMethod, rel: r.state.releaseInfo.installed_version }},
  syncedNotesUrl,
  syncedAnalUrl,
  staticSyncedUrl: statRun.replaced[statRun.replaced.length - 1],
  hasRequiredFields: ["wsTree", "selectedSession", "selectedProjectId", "bucket", "currentDocPath", "docMode", "wsMode", "railOpen", "notesData", "notesFilter", "notesSelectedId", "surfaceView", "demoMode", "sessionUnlocked", "passphrase", "authMethod", "releaseInfo"].every((k) => k in r.state),
}}));
"""
    out = _run_node(tmp_path, "v500_workspaces_state.cjs", script)
    assert out["legRelay"] == {"sv": "workspace", "sub": "docs"}
    assert out["legWsPlural"] == {"sv": "workspace", "sub": "docs"}
    assert out["legNotes"] == {"sv": "workspace", "sub": "notes"}
    assert out["sessJump"] == {"sv": "workspace", "sess": "sess_42", "proj": "proj-a", "demo": True}
    assert out["notesFilter"] == "decision" and out["notesSelectedId"] == "note-9"
    assert out["authState"] == {"unlocked": True, "method": "passphrase", "rel": "5.0.0"}
    assert "session=sess_42" in out["syncedNotesUrl"] and out["syncedNotesUrl"].endswith("#notes")
    assert "session=" not in out["syncedAnalUrl"] and out["syncedAnalUrl"].endswith("#analytics")
    assert "demo=1" not in out["staticSyncedUrl"] and out["staticSyncedUrl"].endswith("#notes")
    assert out["hasRequiredFields"] is True


def test_v500_settings_display_locale_hygiene() -> None:
    """Verify v9_settings.js and v9_settings.css stay <= 500 lines with zero !important, innerHTML, or banned tokens."""
    js_path, css_path = V9_DIR / "v9_settings.js", V9_DIR / "v9_settings.css"
    js_txt, css_txt = js_path.read_text(encoding="utf-8"), css_path.read_text(encoding="utf-8")
    assert len(js_txt.splitlines()) <= 500, f"v9_settings.js has {len(js_txt.splitlines())} lines (> 500)"
    assert len(css_txt.splitlines()) <= 500, f"v9_settings.css has {len(css_txt.splitlines())} lines (> 500)"
    assert "innerHTML" not in js_txt
    assert "!important" not in css_txt
    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    banned_re = re.compile(r"\b(relay|arc)\b", re.I)
    for label, txt in (("v9_settings.js", js_txt), ("v9_settings.css", css_txt)):
        assert not pictograph_re.search(txt), f"Pictograph/emoji found in {label}"
        assert "Relay" not in txt and "ARC" not in txt, f"Banned terminology in {label}"
        assert not banned_re.search(txt), f"Banned word match in {label}"
    chk = subprocess.run(["node", "--check", str(js_path)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert chk.returncode == 0, f"node --check failed for v9_settings.js: {chk.stderr}"


def test_v500_settings_display_locale_and_billing_overrides_dom(tmp_path: Path) -> None:
    """Verify Display & Locale + USD Overrides DOM mounting, persistence, reset, and live view rerenders."""
    script = f"""
const fs = require("fs"), vm = require("vm");

function runSettingsHarness(withPreMounts) {{
  const byId = {{}}, store = {{}}, events = [], rerenders = [];
  function makeNode(tag, id, attrs = {{}}) {{
    const cls = new Set((attrs.class || "").split(/\\s+/).filter(Boolean));
    const listeners = {{}}, children = [], nodeAttrs = Object.assign({{}}, attrs);
    const n = {{
      tagName: String(tag).toUpperCase(), _id: id || "", _txt: "", children, parentNode: null,
      dataset: {{}}, style: {{}}, value: nodeAttrs.value || "", checked: Boolean(nodeAttrs.checked),
      disabled: false, hidden: Boolean(nodeAttrs.hidden), open: false, _validity: "",
      classList: {{
        add: (...a) => a.forEach((c) => cls.add(c)),
        remove: (...a) => a.forEach((c) => cls.delete(c)),
        contains: (c) => cls.has(c),
        toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))),
      }},
      setAttribute: (k, v) => {{ nodeAttrs[k] = String(v); if (k === "id") n.id = String(v); }},
      getAttribute: (k) => (k in nodeAttrs ? String(nodeAttrs[k]) : null),
      removeAttribute: (k) => {{ delete nodeAttrs[k]; }},
      addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
      dispatchEvent: (ev) => {{
        const evt = Object.assign({{ target: n, currentTarget: n, preventDefault() {{}}, stopPropagation() {{}} }}, ev);
        (listeners[evt.type] || []).forEach((fn) => fn(evt));
      }},
      appendChild: (c) => {{ if (c) {{ c.parentNode = n; children.push(c); }} return c; }},
      append: (...a) => a.forEach((c) => n.appendChild(c)),
      insertBefore: (c, ref) => {{
        if (!c) return c;
        c.parentNode = n;
        const idx = ref ? children.indexOf(ref) : -1;
        if (idx >= 0) children.splice(idx, 0, c); else children.push(c);
        return c;
      }},
      setCustomValidity: (msg) => {{ n._validity = String(msg || ""); }},
      focus: () => {{ ctx.document.activeElement = n; }},
      showModal: () => {{ n.open = true; }},
      close: () => {{ n.open = false; }},
      closest: (sel) => (sel.includes("hidden") && (n.hidden || cls.has("hidden")) ? n : null),
      querySelector: (sel) => n.querySelectorAll(sel)[0] || null,
      querySelectorAll: (sel) => {{
        const out = [];
        const parts = sel.split(",").map((s) => s.trim()).filter(Boolean);
        function matchOne(ch, s) {{
          const attrM = /^\\[([a-zA-Z0-9_-]+)(?:="([^"]*)")?\\]$/.exec(s);
          if (attrM) {{
            const v = ch.getAttribute(attrM[1]);
            return attrM[2] !== undefined ? v === attrM[2] : v !== null;
          }}
          if (s.includes('[role="tab"]')) return ch.getAttribute("role") === "tab";
          if (s.startsWith("button") || s.startsWith("input")) return ["BUTTON", "INPUT", "SELECT"].includes(ch.tagName) && !ch.disabled;
          return false;
        }}
        (function walk(cur) {{
          for (const ch of cur.children) {{
            if (parts.some((p) => matchOne(ch, p))) out.push(ch);
            walk(ch);
          }}
        }})(n);
        return out;
      }},
    }};
    Object.defineProperty(n, "nextSibling", {{
      get: () => {{
        if (!n.parentNode) return null;
        const i = n.parentNode.children.indexOf(n);
        return i >= 0 && i + 1 < n.parentNode.children.length ? n.parentNode.children[i + 1] : null;
      }},
    }});
    Object.defineProperty(n, "id", {{ get: () => n._id, set: (v) => {{ n._id = String(v || ""); if (n._id) byId[n._id] = n; }} }});
    Object.defineProperty(n, "textContent", {{ get: () => n._txt, set: (v) => {{ n._txt = String(v ?? ""); if (n._txt === "") children.length = 0; }} }});
    Object.defineProperty(n, "className", {{ get: () => Array.from(cls).join(" "), set: (v) => {{ cls.clear(); String(v || "").split(/\\s+/).filter(Boolean).forEach((c) => cls.add(c)); }} }});
    if (id) byId[id] = n;
    return n;
  }}

  const dlg = makeNode("dialog", "v9SettingsDialog");
  const tablist = makeNode("div", "v9SettingsTablist", {{ role: "tablist" }});
  const panApp = makeNode("div", "v9SettingsPanelAppearance", {{ role: "tabpanel" }});
  const panBud = makeNode("div", "v9SettingsPanelBudget", {{ role: "tabpanel", hidden: true }});
  [["v9SettingsTabAppearance", "appearance", "v9SettingsPanelAppearance", true], ["v9SettingsTabBudget", "budget", "v9SettingsPanelBudget", false]].forEach(([tid, key, pid, sel]) => {{
    tablist.appendChild(makeNode("button", tid, {{ role: "tab", "data-v9-settings-tab": key, "aria-controls": pid, "aria-selected": String(sel) }}));
  }});
  const budForm = makeNode("form", "v9SettingsBudgetForm");
  budForm.append(makeNode("input", "v9SettingsLimit5h"), makeNode("input", "v9SettingsLimit7d"));
  const relSec = makeNode("section", "v9SettingsReleaseSection");
  panBud.append(budForm, relSec);
  if (withPreMounts) {{
    panApp.appendChild(makeNode("section", "v9SettingsDisplayLocaleMount"));
    panBud.insertBefore(makeNode("section", "v9SettingsBillingOverridesMount"), relSec);
  }}
  dlg.append(tablist, panApp, panBud);
  makeNode("button", "v9SettingsBtn");
  makeNode("button", "v9SettingsCloseBtn");

  const ctx = vm.createContext({{
    Set, Map, WeakMap, WeakSet, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, URL, URLSearchParams, Intl, Headers,
    CustomEvent: function(t, o) {{ return {{ type: t, detail: o?.detail }}; }},
    setTimeout, clearTimeout,
    localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
    sessionStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
    innerWidth: 1280,
    location: {{ hostname: "localhost", pathname: "/web", search: "", hash: "#analytics", href: "http://localhost/web", origin: "http://localhost" }},
    history: {{ replaceState() {{}} }},
    document: {{
      readyState: "complete", activeElement: null,
      documentElement: makeNode("html"),
      getElementById: (id) => byId[id] || null,
      querySelector: () => null,
      querySelectorAll: () => [],
      createElement: (t) => makeNode(t),
      addEventListener() {{}},
    }},
    dispatchEvent: (ev) => events.push({{ type: ev.type, detail: ev.detail }}),
  }});
  ctx.window = ctx.globalThis = ctx;
  vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_state.js"))}, "utf8"), ctx);
  vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_analytics_state.js"))}, "utf8"), ctx);
  vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_settings.js"))}, "utf8"), ctx);

  const V9 = ctx.AgyV9;
  V9.state.bundle = {{ kpis: {{}} }};
  V9.QuotaCards = {{ renderFourTileSummaryStrip: () => rerenders.push("quotaCards") }};
  V9.Billing = {{ renderBillingCard: () => rerenders.push("billing") }};
  V9.LiveQuota = {{ render: () => rerenders.push("liveQuota") }};
  V9.Charts = {{ renderAllCharts: () => rerenders.push("charts") }};
  V9.Heatmap = {{ renderHeatmap: () => rerenders.push("heatmap") }};
  V9.WorkloadTables = {{ render: () => rerenders.push("workload") }};
  V9.WorkspaceNotes = {{ render: () => rerenders.push("wsNotes") }};
  V9.Workspace = {{ render: () => rerenders.push("workspace") }};

  V9.Settings.openDialog("appearance");
  V9.Settings.syncUI(); // Verify idempotent re-sync does not duplicate nodes

  const clockBtns = panApp.querySelectorAll("[data-v9-clock-fmt]");
  const usdBtns = panApp.querySelectorAll("[data-v9-usd-style]");
  const dateSel = byId.v9SettingsDateFmtSelect;
  const crInp = byId.v9SettingsCreditsUsdInput;
  const plInp = byId.v9SettingsPlanCostUsdInput;
  const resetBtn = byId.v9SettingsBillingResetBtn;

  clockBtns.find((b) => b.getAttribute("data-v9-clock-fmt") === "12h").dispatchEvent({{ type: "click" }});
  dateSel.value = "dmy";
  dateSel.dispatchEvent({{ type: "change" }});
  usdBtns.find((b) => b.getAttribute("data-v9-usd-style") === "cents").dispatchEvent({{ type: "click" }});

  V9.Settings.setActiveTab("budget");
  crInp.value = "25.5";
  crInp.dispatchEvent({{ type: "input" }});
  plInp.value = "120";
  plInp.dispatchEvent({{ type: "change" }});

  const afterEdits = {{
    prefs: V9.getDisplayPrefs(),
    billing: V9.getBillingOverrides(),
    clock12Pressed: clockBtns.find((b) => b.getAttribute("data-v9-clock-fmt") === "12h").getAttribute("aria-pressed"),
    usdCentsPressed: usdBtns.find((b) => b.getAttribute("data-v9-usd-style") === "cents").getAttribute("aria-pressed"),
    rerenders: rerenders.slice(),
    eventCount: events.filter((e) => e.type === "v9-display-prefs-changed").length,
  }};

  // Negative input flagged on blur, ignored in storage; explicit "0" persists as 0
  crInp.value = "-5";
  crInp.dispatchEvent({{ type: "blur" }});
  const invalidFlag = crInp.getAttribute("aria-invalid");
  const creditsAfterInvalid = V9.getBillingOverrides().creditsPurchasedUsd;
  crInp.value = "0";
  crInp.dispatchEvent({{ type: "blur" }});
  const creditsAfterZero = V9.getBillingOverrides().creditsPurchasedUsd;

  // Reset overrides button restores defaults (null / "")
  resetBtn.dispatchEvent({{ type: "click" }});
  const afterReset = {{
    billing: V9.getBillingOverrides(),
    crVal: crInp.value,
    plVal: plInp.value,
    invalidCleared: crInp.getAttribute("aria-invalid"),
  }};

  // Verify renderAnalyticsBundle fast path when defined
  const bundleHookCalls = [];
  V9.renderAnalyticsBundle = (b) => bundleHookCalls.push(Boolean(b));
  clockBtns.find((b) => b.getAttribute("data-v9-clock-fmt") === "24h").dispatchEvent({{ type: "click" }});

  return {{
    localeParentId: byId.v9SettingsDisplayLocaleMount.parentNode.id,
    billingOrder: panBud.children.map((c) => c.id),
    clockVals: clockBtns.map((b) => [b.getAttribute("data-v9-clock-fmt"), b.textContent]),
    dateVals: dateSel.children.map((o) => [o.getAttribute("value"), o.textContent]),
    usdVals: usdBtns.map((b) => [b.getAttribute("data-v9-usd-style"), b.textContent]),
    planPlaceholder: plInp.getAttribute("placeholder"),
    afterEdits,
    invalidFlag,
    creditsAfterInvalid,
    creditsAfterZero,
    afterReset,
    bundleHookCalls,
    storeKeys: Object.keys(store).sort(),
  }};
}}

console.log(JSON.stringify({{
  autoMounted: runSettingsHarness(false),
  preMounted: runSettingsHarness(true),
}}));
"""
    out = _run_node(tmp_path, "v500_settings_display_locale.cjs", script)
    for mode in ("autoMounted", "preMounted"):
        res = out[mode]
        assert res["localeParentId"] == "v9SettingsPanelAppearance"
        assert res["billingOrder"] == ["v9SettingsBudgetForm", "v9SettingsBillingOverridesMount", "v9SettingsReleaseSection"]
        assert res["clockVals"] == [["auto", "Auto"], ["24h", "24-Hour"], ["12h", "12-Hour"]]
        assert res["dateVals"] == [["auto", "Auto"], ["iso", "YYYY-MM-DD"], ["mdy", "MMM D, YYYY"], ["dmy", "D MMM YYYY"]]
        assert res["usdVals"] == [["auto", "Auto"], ["cents", "Exact Cents"], ["compact", "Compact"]]
        assert res["planPlaceholder"] == "Auto (tier fee)"
        ed = res["afterEdits"]
        assert ed["prefs"] == {"clockFormat": "12h", "dateFormat": "dmy", "usdStyle": "cents", "creditsPurchasedUsd": 25.5, "effectivePlanCostUsd": 120}
        assert ed["billing"] == {"creditsPurchasedUsd": 25.5, "effectivePlanCostUsd": 120}
        assert ed["clock12Pressed"] == "true" and ed["usdCentsPressed"] == "true"
        assert ed["eventCount"] == 5
        for target in ("quotaCards", "billing", "liveQuota", "charts", "heatmap", "workload"):
            assert target in ed["rerenders"]
        assert "wsNotes" not in ed["rerenders"] and "workspace" not in ed["rerenders"]
        assert res["invalidFlag"] == "true"
        assert res["creditsAfterInvalid"] == 25.5
        assert res["creditsAfterZero"] == 0
        assert res["afterReset"] == {"billing": {"creditsPurchasedUsd": None, "effectivePlanCostUsd": None}, "crVal": "", "plVal": "", "invalidCleared": None}
        assert res["bundleHookCalls"] == [True]
        assert "nexus_v9_clock_fmt" in res["storeKeys"]
        assert "nexus_v9_plan_cost_usd" not in res["storeKeys"]

