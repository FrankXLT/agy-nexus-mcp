"""Release 5.5.1 regression tests: foldable round-trip scaling, resolution memory & CSS hygiene."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_V9 = REPO_ROOT / "web" / "v9"


def _run_node(script: str) -> dict:
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0, f"node failed ({proc.returncode}): {proc.stderr or proc.stdout}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_preferred_resolution_non_destructive_round_trip() -> None:
    """Folding narrows effective resolution while preserving preferredResolution & localStorage."""
    state_js = (WEB_V9 / "v9_analytics_state.js").read_text(encoding="utf-8")
    pg_js = (WEB_V9 / "v9_period_grid.js").read_text(encoding="utf-8")
    script = f"""
const store = new Map();
const win = {{
  location: {{ search: "?res=6h", pathname: "/web", hash: "#analytics" }},
  innerWidth: 860,
  innerHeight: 1000,
  history: {{ replaceState(_a, _b, url) {{ win.lastUrl = url; }} }},
  addEventListener() {{}},
  removeEventListener() {{}},
  dispatchEvent() {{}},
  localStorage: {{
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  }},
}};
globalThis.window = win;
globalThis.localStorage = win.localStorage;
globalThis.CustomEvent = class CustomEvent {{ constructor(t, o) {{ this.type = t; this.detail = o && o.detail; }} }};
{state_js}
{pg_js}
const V9 = win.AgyV9, AS = V9.AnalyticsState, PG = V9.PeriodGrid, st = V9.state;
const nowDate = new Date("2026-12-22T12:00:00Z");

// Step A: Unfolded 860px, user selects MTD 6h explicitly
st.timeframe = "month"; st.mode = "to_date"; st.horizonMode = "to_date"; st.offset = 0;
AS.persistAnalyticsSpan("month", "to_date", "6h");
const effA = AS.applyEffectiveResolution(PG, null, 762, {{ nowDate, subDayAvailable: true }});
const prefA = st.preferredResolution;
const lsA = store.get(AS.KEYS.resolution);

// Step B: Folded 390px (plotW ~280px) -> auto-coarsens to 1d without clobbering preferred/localStorage
win.innerWidth = 390;
const effB = AS.applyEffectiveResolution(PG, null, 280, {{ nowDate, subDayAvailable: true }});
const prefB = st.preferredResolution;
const lsB = store.get(AS.KEYS.resolution);

// Mode toggle while folded preserves preferredResolution
AS.persistAnalyticsSpan("month", "rolling", effB, {{ preservePreferred: true }});
const prefAfterMode = st.preferredResolution;
const lsAfterMode = store.get(AS.KEYS.resolution);
AS.persistAnalyticsSpan("month", "to_date", effB, {{ preservePreferred: true }});

// Step C: Unfolded back to 860px -> automatically restores 6h
win.innerWidth = 860;
const effC = AS.applyEffectiveResolution(PG, null, 762, {{ nowDate, subDayAvailable: true }});
const prefC = st.preferredResolution;
const lsC = store.get(AS.KEYS.resolution);

// Also test QTD 1d on 820px -> 390px -> 820px
AS.persistAnalyticsSpan("quarter", "to_date", "1d");
const qtdA = AS.applyEffectiveResolution(PG, null, 722, {{ nowDate, subDayAvailable: true }});
const qtdB = AS.applyEffectiveResolution(PG, null, 280, {{ nowDate, subDayAvailable: true }});
const qtdC = AS.applyEffectiveResolution(PG, null, 722, {{ nowDate, subDayAvailable: true }});
const qtdLs = store.get(AS.KEYS.resolution);

// Effective-only persistResolution never mutates preferredResolution or localStorage
AS.persistResolution("1w", {{ effectiveOnly: true }});
const effOnlyState = st.resolution;
const effOnlyPref = st.preferredResolution;
const effOnlyLs = store.get(AS.KEYS.resolution);

console.log(JSON.stringify({{
  effA, prefA, lsA, effB, prefB, lsB,
  prefAfterMode, lsAfterMode, effC, prefC, lsC,
  qtdA, qtdB, qtdC, qtdLs,
  effOnlyState, effOnlyPref, effOnlyLs,
}}));
"""
    out = _run_node(script)
    assert out["effA"] == "6h" and out["prefA"] == "6h" and out["lsA"] == "6h"
    assert out["effB"] != "6h" and out["prefB"] == "6h" and out["lsB"] == "6h"
    assert out["prefAfterMode"] == "6h" and out["lsAfterMode"] == "6h"
    assert out["effC"] == "6h" and out["prefC"] == "6h" and out["lsC"] == "6h"
    assert out["qtdA"] == "1d" and out["qtdB"] != "1d" and out["qtdC"] == "1d" and out["qtdLs"] == "1d"
    assert out["effOnlyState"] == "1w" and out["effOnlyPref"] == "1d" and out["effOnlyLs"] == "1d"


def test_sync_url_state_uses_preferred_resolution() -> None:
    """Both v9_state.js and v9_workspaces_state.js write preferredResolution to ?res=."""
    state_js = (WEB_V9 / "v9_state.js").read_text(encoding="utf-8")
    ws_js = (WEB_V9 / "v9_workspaces_state.js").read_text(encoding="utf-8")
    script = f"""
let lastUrl = "";
const win = {{
  location: {{ search: "?res=6h", pathname: "/web", hash: "#analytics", hostname: "127.0.0.1" }},
  innerWidth: 390,
  history: {{ replaceState(_a, _b, u) {{ lastUrl = u; }} }},
  addEventListener() {{}},
  removeEventListener() {{}},
  dispatchEvent() {{}},
  localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
}};
globalThis.window = win;
globalThis.localStorage = win.localStorage;
globalThis.document = {{
  readyState: "complete",
  documentElement: {{ setAttribute() {{}}, dataset: {{}} }},
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
  addEventListener() {{}},
}};
{state_js}
win.AgyV9.state.preferredResolution = "6h";
win.AgyV9.state.resolution = "1d";
win.AgyV9.syncUrlState();
const urlCore = lastUrl;
{ws_js}
win.AgyV9.state.preferredResolution = "12h";
win.AgyV9.state.resolution = "2d";
win.AgyV9.syncUrlState();
const urlWs = lastUrl;
win.AgyV9.state.preferredResolution = "";
win.AgyV9.state.resolution = "1w";
win.AgyV9.syncUrlState();
const urlAutoEmpty = lastUrl;
console.log(JSON.stringify({{ urlCore, urlWs, urlAutoEmpty }}));
"""
    out = _run_node(script)
    assert "res=6h" in out["urlCore"] and "res=1d" not in out["urlCore"]
    assert "res=12h" in out["urlWs"] and "res=2d" not in out["urlWs"]
    assert "res=" not in out["urlAutoEmpty"]


def test_empty_preferred_resolution_restores_wide_default_on_unfold() -> None:
    """When preferredResolution is empty, folding coarsens without latching & unfolding restores default."""
    state_js = (WEB_V9 / "v9_analytics_state.js").read_text(encoding="utf-8")
    pg_js = (WEB_V9 / "v9_period_grid.js").read_text(encoding="utf-8")
    script = f"""
const store = new Map();
const win = {{
  location: {{ search: "", pathname: "/web", hash: "#analytics" }},
  innerWidth: 820,
  innerHeight: 1000,
  addEventListener() {{}}, removeEventListener() {{}}, dispatchEvent() {{}},
  localStorage: {{
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  }},
}};
globalThis.window = win;
globalThis.localStorage = win.localStorage;
{state_js}
{pg_js}
const AS = win.AgyV9.AnalyticsState, PG = win.AgyV9.PeriodGrid, st = win.AgyV9.state;
const nowDate = new Date("2026-12-22T12:00:00Z");
st.timeframe = "quarter"; st.mode = "to_date"; st.horizonMode = "to_date"; st.offset = 0;
const effA = AS.applyEffectiveResolution(PG, null, 722, {{ nowDate, subDayAvailable: true }});
const effB = AS.applyEffectiveResolution(PG, null, 280, {{ nowDate, subDayAvailable: true }});
const effC = AS.applyEffectiveResolution(PG, null, 722, {{ nowDate, subDayAvailable: true }});
console.log(JSON.stringify({{ effA, effB, effC, pref: st.preferredResolution, ls: store.get(AS.KEYS.resolution) || "" }}));
"""
    out = _run_node(script)
    assert out["effA"] == "1d" and out["effB"] != "1d" and out["effC"] == "1d"
    assert out["pref"] == "" and out["ls"] == ""


def test_viewport_settle_coordinator_events_and_jitter_filter() -> None:
    """Coordinator coalesces window/visualViewport/orientation/RO >=4px into rAF + settled timer."""
    state_js = (WEB_V9 / "v9_analytics_state.js").read_text(encoding="utf-8")
    script = f"""
const listeners = new Map(), vvListeners = new Map(), rafs = [], timers = new Map(), calls = [];
let nextTid = 1, roCb = null, roDisconnected = false;
const shellEl = {{ id: "v9AppShell", clientWidth: 820 }};
const addL = (m) => (t, fn) => {{ if (!m.has(t)) m.set(t, new Set()); m.get(t).add(fn); }};
const remL = (m) => (t, fn) => {{ if (m.has(t)) m.get(t).delete(fn); }};
const emit = (m, t) => {{ for (const fn of [...(m.get(t) || [])]) fn({{}}); }};
const win = {{
  location: {{ search: "", pathname: "/web", hash: "" }},
  innerWidth: 820, innerHeight: 1000,
  addEventListener: addL(listeners), removeEventListener: remL(listeners),
  visualViewport: {{ addEventListener: addL(vvListeners), removeEventListener: remL(vvListeners) }},
  requestAnimationFrame: (fn) => {{ rafs.push(fn); return rafs.length; }},
  cancelAnimationFrame: () => {{}},
  setTimeout: (fn, ms) => {{ const id = nextTid++; timers.set(id, {{ fn, ms }}); return id; }},
  clearTimeout: (id) => timers.delete(id),
  ResizeObserver: class {{ constructor(cb) {{ roCb = cb; }} observe() {{}} disconnect() {{ roDisconnected = true; }} }},
  document: {{ getElementById: (id) => (id === "v9AppShell" ? shellEl : null), querySelector: () => null }},
  localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
}};
globalThis.window = win;
globalThis.localStorage = win.localStorage;
{state_js}
const coord = win.AgyV9.AnalyticsState.createViewportSettleCoordinator({{
  onLayoutChange: (settled, meta) => calls.push({{ settled, source: meta.source }}),
  settleMs: 160,
  minDeltaPx: 4,
  targetIds: ["v9AppShell"],
  winObj: win,
  docObj: win.document,
}});
// Ignore 2px jitter
roCb([{{ target: shellEl, contentRect: {{ width: 822 }} }}]);
const afterJitter = {{ rafs: rafs.length, timers: timers.size }};

// Trigger >=4px RO delta + rapid window/visualViewport/orientation burst -> coalesced single rAF + 160ms timer
roCb([{{ target: shellEl, contentRect: {{ width: 390 }} }}]);
emit(listeners, "resize");
emit(vvListeners, "resize");
emit(listeners, "orientationchange");
const afterBurst = {{ rafs: rafs.length, timers: timers.size, settleMs: [...timers.values()][0]?.ms }};

// Flush rAF (settled=false) then settled timer (settled=true)
rafs.splice(0).forEach((fn) => fn());
const afterRaf = calls.map((c) => c.settled);
for (const [id, t] of [...timers.entries()]) {{ timers.delete(id); t.fn(); }}
const afterSettle = calls.map((c) => c.settled);

// Schedule another un-flushed burst and assert dispose() cancels pending timers
emit(listeners, "resize");
const pendingBeforeDispose = timers.size;
coord.dispose();
const disposedState = {{
  winResize: (listeners.get("resize") || new Set()).size,
  winOrient: (listeners.get("orientationchange") || new Set()).size,
  vvResize: (vvListeners.get("resize") || new Set()).size,
  roDisconnected,
  pendingBeforeDispose,
  pendingAfterDispose: timers.size,
}};

// Verify synchronous rAF shim does not permanently wedge rafId
let syncCalls = 0;
const syncWin = {{
  ...win,
  requestAnimationFrame: (fn) => {{ fn(); return 99; }},
}};
const syncCoord = win.AgyV9.AnalyticsState.createViewportSettleCoordinator({{
  onLayoutChange: (settled) => {{ if (!settled) syncCalls += 1; }},
  winObj: syncWin, docObj: {{ getElementById: () => null, querySelector: () => null }},
}});
syncCoord.trigger(false);
syncCoord.trigger(false);
syncCoord.dispose();

console.log(JSON.stringify({{ afterJitter, afterBurst, afterRaf, afterSettle, disposedState, syncCalls }}));
"""
    out = _run_node(script)
    assert out["afterJitter"] == {"rafs": 0, "timers": 0}
    assert out["afterBurst"] == {"rafs": 1, "timers": 1, "settleMs": 160}
    assert out["afterRaf"] == [False]
    assert out["afterSettle"] == [False, True]
    assert out["disposedState"] == {
        "winResize": 0, "winOrient": 0, "vvResize": 0, "roDisconnected": True,
        "pendingBeforeDispose": 1, "pendingAfterDispose": 0,
    }
    assert out["syncCalls"] == 2


@pytest.mark.parametrize(
    "rel_path",
    [
        "web/v9/v9_app.js",
        "web/v9/v9_analytics_state.js",
        "web/v9/v9_state.js",
        "web/v9/v9_workspaces_state.js",
        "web/v9/v9_analytics.js",
        "web/v9/v9_charts.js",
        "web/v9/v9_billing_pool_chart.js",
        "web/v9/v9_billing_project_chart.js",
        "web/v9/v9_live_quota.js",
        "web/v9/v9_shell.css",
        "web/v9/v9_analytics.css",
        "web/v9/v9_live_quota.css",
        "web/v9/v9_workbench_chrome.css",
    ],
)
def test_touched_files_strictly_within_500_lines_and_css_hygiene(rel_path: str) -> None:
    """Every touched JS/CSS file stays <= 500 lines with zero !important in CSS."""
    text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    assert text.count("\n") <= 500, f"{rel_path} exceeds 500 lines ({text.count(chr(10))})"
    if rel_path.endswith(".css"):
        assert "!important" not in text, f"{rel_path} contains forbidden !important"


def test_fold_overflow_containment_and_sticky_preservation() -> None:
    """Chart/pacer hosts clip transient fold overflow while keeping sticky bars intact."""
    analytics_css = (WEB_V9 / "v9_analytics.css").read_text(encoding="utf-8")
    lq_css = (WEB_V9 / "v9_live_quota.css").read_text(encoding="utf-8")
    shell_css = (WEB_V9 / "v9_shell.css").read_text(encoding="utf-8")
    chrome_css = (WEB_V9 / "v9_workbench_chrome.css").read_text(encoding="utf-8")
    cockpit_css = (WEB_V9 / "v9_cockpit.css").read_text(encoding="utf-8")

    assert ".v9-echarts-host {" in analytics_css and "overflow-x: clip;" in analytics_css
    assert ".v9-pacer-host {" in lq_css and "overflow-x: clip;" in lq_css and "max-inline-size: 100%;" in lq_css
    assert ".v9-app-shell { min-inline-size: 0; max-inline-size: 100%; }" in shell_css
    assert "min-inline-size: 0;" in chrome_css
    assert "position: sticky;" in cockpit_css and "#v9Topbar.v9-topbar" in cockpit_css and "#v9Row2Bar.v9-row2-bar" in cockpit_css

    # Check live quota narrow-tick parity hook
    lq_js = (WEB_V9 / "v9_live_quota.js").read_text(encoding="utf-8")
    assert "needRerender" in lq_js and "(w < 420) !== slot.lastNarrow" in lq_js

    # Banned doc word check in docs/WORKFLOWS.md and docs/workflows/*.md
    for wf in [REPO_ROOT / "docs/WORKFLOWS.md", *sorted((REPO_ROOT / "docs/workflows").glob("*.md"))]:
        assert "surface" not in wf.read_text(encoding="utf-8").lower(), f"Banned word 'surface' in {wf}"
