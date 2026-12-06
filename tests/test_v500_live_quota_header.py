#!/usr/bin/env python3
"""tests/test_v500_live_quota_header.py — Single-row Live Quota header, legend placement, formatters & burndown interactions."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
V9_DIR = REPO_ROOT / "web" / "v9"


def _run_node(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    """Run a self-contained Node VM probe loading selected web/v9 modules."""
    harness = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, cssVars = {{}}, store = {{}};
const mkEl = (id, tag = "div") => (elems[id] = elems[id] || {{
  id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", open: false, hidden: false, disabled: false,
  style: {{}}, attrs: {{ id }}, dataset: {{}}, children: [], clientWidth: 680, clientHeight: 216,
  classList: {{ _s: new Set(), add(c){{this._s.add(c);}}, remove(c){{this._s.delete(c);}}, toggle(c,f){{f===undefined?(this._s.has(c)?this._s.delete(c):this._s.add(c)):(f?this._s.add(c):this._s.delete(c));}}, contains(c){{return this._s.has(c);}} }},
  _ev: {{}}, addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
  dispatchEvent(ev) {{ (this._ev[ev.type] || []).forEach((f) => f(ev)); }},
  setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }}, removeAttribute(k) {{ delete this.attrs[k]; }},
  focus() {{ ctx.document.activeElement = this; }}, closest: () => null, contains: () => false, querySelector: () => null, querySelectorAll: () => [],
}});
const docEl = {{ dataset: {{ theme: "white" }}, setAttribute(k, v) {{ if (k === "data-theme") this.dataset.theme = String(v); }}, getAttribute(k) {{ return k === "data-theme" ? this.dataset.theme : null; }} }};
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, WeakSet, WeakMap, Promise,
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o?.detail }}; }},
  getComputedStyle: () => ({{ getPropertyValue: (n) => cssVars[n] || "" }}),
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  innerWidth: 1440, innerHeight: 900,
  location: {{ search: "", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState() {{}} }}, addEventListener() {{}}, removeEventListener() {{}}, dispatchEvent() {{}},
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {{}},
  document: {{
    activeElement: null, documentElement: docEl, readyState: "complete", body: mkEl("body", "body"),
    getElementById: (id) => elems[id] || null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}},
    createElement: (t) => mkEl(`dyn_${{t}}`, t),
  }},
}};
ctx.window = ctx.globalThis = ctx;
{json.dumps(files)}.forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx));
const V9 = ctx.AgyV9;
{body}
"""
    probe = tmp_path / name
    probe.write_text(harness, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v500_single_row_live_quota_header_and_interactions(tmp_path: Path) -> None:
    """Verify single-row header DOM, legend in header right, removed toolbar/metric pill, and 5h/7d soloing."""
    body = """
const card = mkEl("v9LiveQuotaCard", "article");
const footerRows = {};
const syncSubs = () => {
  const html = card.innerHTML;
  ["v9LiveQuotaHeadLeft", "v9LiveQuotaHeadRight", "v9LiveQuotaStatus", "v9PacerHead5h", "v9PacerHead7d", "v9PacerStatus5h", "v9PacerStatus7d", "v9PacerHost5h", "v9PacerHost7d"].forEach((id) => {
    const m = new RegExp(`id="${id}"[^>]*>([\\\\s\\\\S]*?)</div>`).exec(html);
    if (m) mkEl(id).innerHTML = m[1];
  });
  if (elems.v9PacerHost5h && elems.v9PacerHost7d) {
    card.contains = (el) => Boolean(el && (el.id === "v9PacerHost5h" || el.id === "v9PacerHost7d"));
  }
};
card.querySelectorAll = (sel) => {
  if (sel !== "[data-v9-pool-filter]") return [];
  const out = [];
  [["5h", "v9PacerStatus5h"], ["7d", "v9PacerStatus7d"]].forEach(([wk, sid]) => {
    const html = elems[sid]?.innerHTML || "";
    const re = /class="([^"]*)"[^>]*data-v9-pool-filter="(google|partner|api)"/g;
    let m;
    while ((m = re.exec(html)) !== null) {
      const pk = m[2], row = mkEl(`row_${wk}_${pk}`, "div");
      row.attrs["data-v9-pool-filter"] = pk;
      row.closest = (s) => (s === "[data-pacer-win]" ? { getAttribute: () => wk } : null);
      footerRows[`${wk}:${pk}`] = row;
      out.push(row);
    }
  });
  return out;
};
card.querySelector = (sel) => {
  const m = /\\[data-pacer-win="(5h|7d)"\\]\\s*\\[data-v9-pool-filter="(google|partner|api)"\\]/.exec(sel || "");
  return m ? footerRows[`${m[1]}:${m[2]}`] || null : null;
};

V9.LiveQuota.render(null);
const warmupHtml = card.innerHTML;

const future5h = new Date(Date.now() + 2 * 3600e3 + 30e3).toISOString();
const future7d = new Date(Date.now() + 3 * 86400e3).toISOString();
const bundle = {
  gemini_api_budget: {
    configured: true, state: "OK",
    windows: {
      "5h": { limit_usd: 5, spent_usd: 0.12, headroom_usd: 4.88, elapsed_pct: 40, reset_time: future5h, clock_mode: "synced_google" },
      "7d": { limit_usd: 20, spent_usd: 3.45, headroom_usd: 16.55, elapsed_pct: 30, reset_time: future7d, clock_mode: "synced_google" },
    },
  },
  run_advisor: {
    recommended_setup: { pool: "Partner", model: "claude_sonnet_5_5", ide_mode: "Tab 2", why: "Partner pool healthy" },
    launch_card: "Tab 2 · Claude Sonnet 5.5",
  },
  quota_and_pools: {
    active_tier_profile: "ultra-20x",
    live_quota: { state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 5 },
    pools: {
      google: {
        bucket_5h: { remaining_pct: 84, elapsed_pct: 40, has_active_reset: true, reset_time: future5h },
        bucket_weekly: { remaining_pct: 76, elapsed_pct: 30, has_active_reset: true, reset_time: future7d },
        burn_5h: { steps: 120, tokens: 12000, cost_usd: 1.5 },
        burn_7d: { steps: 640, tokens: 64000, cost_usd: 7.2 },
      },
      claude: {
        bucket_5h: { remaining_pct: 100, elapsed_pct: 0, has_active_reset: false },
        bucket_weekly: { remaining_pct: 92, elapsed_pct: 20, has_active_reset: true, reset_time: future7d },
        burn_5h: { steps: 0, tokens: 0, cost_usd: 0 },
        burn_7d: { steps: 80, tokens: 8000, cost_usd: 2.1 },
      },
    },
  },
};

V9.state.metric = "steps";
V9.LiveQuota.render(bundle);
const initialHtml = card.innerHTML;
syncSubs();

// Simulate stale content in right header slot before patch re-render
mkEl("v9LiveQuotaHeadRight").innerHTML = "<span>stale</span>";
V9.state.metric = "cost";
V9.LiveQuota.render(bundle);
const patchedRightHtml = mkEl("v9LiveQuotaHeadRight").innerHTML;
const patchedHead5h = mkEl("v9PacerHead5h").innerHTML;

// Pool soloing via Enter / click on 5h & 7d panels
const g5Row = footerRows["5h:google"];
g5Row.focus();
g5Row.dispatchEvent({ type: "keydown", key: "Enter", preventDefault() {} });
const soloFilter = V9.LiveQuota.getPoolFilter();
const focusAfterSolo = ctx.document.activeElement?.getAttribute?.("data-v9-pool-filter");
const footer5AfterSolo = elems.v9PacerStatus5h.innerHTML;
const footer7AfterSolo = elems.v9PacerStatus7d.innerHTML;

footerRows["7d:google"].dispatchEvent({ type: "click" });
const restoredFilter = V9.LiveQuota.getPoolFilter();

console.log(JSON.stringify({
  warmupHtml, initialHtml, patchedRightHtml, patchedHead5h,
  headRightInitial: elems.v9LiveQuotaHeadRight.innerHTML,
  soloFilter, focusAfterSolo, footer5AfterSolo, footer7AfterSolo, restoredFilter,
}));
"""
    out = _run_node(
        tmp_path, "v500_lq_hdr.cjs",
        ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js"],
        body,
    )
    html = out["initialHtml"]
    assert "v9LiveQuotaHead" in out["warmupHtml"] and "v9PacerToolbar" not in out["warmupHtml"]
    assert 'id="v9LiveQuotaHead"' in html
    assert 'id="v9LiveQuotaHeadLeft"' in html and 'id="v9LiveQuotaHeadRight"' in html

    # Single-row header: no toolbar or duplicate metric pill or duplicate Use in IDE header pill
    for forbidden in (
        "v9PacerToolbar", "v9-pacer-toolbar", "v9PacerMetricPill", "v9-pacer-metric-pill",
        "v9RunAdvisorWrap", "v9RunAdvisorBtn", "v9RunAdvisorPopover", "Use in IDE",
    ):
        assert forbidden not in html, f"{forbidden!r} must not appear in Live Quota card"

    # Legend lives directly in header right corner, immediately followed by .v9-pacer-grid
    head_right = out["headRightInitial"]
    for tok in ("v9-pacer-legend", "is-solid", "Actual", "is-dotted", "Active Avg", "is-dashed", "Expected"):
        assert tok in head_right
        assert tok in out["patchedRightHtml"]
    assert re.search(r'id="v9LiveQuotaHeadRight"[\s\S]*?v9-pacer-legend[\s\S]*?</div>\s*</div>\s*<div class="v9-pacer-grid">', html)

    # Metric switch updates panel projection chips without reintroducing metric pill
    assert "$" in out["patchedHead5h"]
    assert "5-Hour Pacer" in html and "7-Day Pacer" in html
    assert "$4.88 of $5" in html

    # Pool filter interactions preserved across 5h & 7d panels
    assert out["soloFilter"] == "google" and out["focusAfterSolo"] == "google"
    assert 'data-v9-pool-filter="google" aria-pressed="true"' in out["footer5AfterSolo"]
    assert 'is-muted" role="button" tabindex="0" data-v9-pool-filter="partner" aria-pressed="false"' in out["footer7AfterSolo"]
    assert out["restoredFilter"] == "all"


def test_v500_live_quota_respects_fmt_clock_and_fmt_usd(tmp_path: Path) -> None:
    """Verify V9.fmtClock and V9.fmtUsd are respected for Live Quota reset clock tooltips and API budget USD."""
    body = """
const card = mkEl("v9LiveQuotaCard", "article");
const future5h = new Date(Date.now() + 2 * 3600e3 + 30e3).toISOString();
const clockCalls = [], usdCalls = [];
V9.fmtClock = (x) => { clockCalls.push(x); return "CLK@14:45"; };
V9.fmtUsd = (v) => { usdCalls.push(v); return `USD:${Number(v).toFixed(2)}`; };

const bundle = {
  gemini_api_budget: {
    configured: true, state: "OK",
    windows: {
      "5h": { limit_usd: 5, spent_usd: 0.12, headroom_usd: 4.88, elapsed_pct: 40, reset_time: future5h, clock_mode: "synced_google" },
      "7d": { limit_usd: 20, spent_usd: 3.45, headroom_usd: 16.55, elapsed_pct: 30, reset_time: future5h, clock_mode: "synced_google" },
    },
  },
  quota_and_pools: {
    live_quota: { state: "LIVE", ls_alive: true, is_fresh: true },
    pools: {
      google: { bucket_5h: { remaining_pct: 80, elapsed_pct: 40, has_active_reset: true, reset_time: future5h } },
    },
  },
};

V9.LiveQuota.render(bundle);
const customHtml = card.innerHTML;

delete V9.fmtClock;
V9.fmtUsd = (v) => `$${Number(v || 0).toFixed(2)}`;
V9.state.usdStyle = "cents";
V9.LiveQuota.render(bundle);
const centsHtml = card.innerHTML;

V9.state.usdStyle = "auto";
V9.LiveQuota.render(bundle);
const autoHtml = card.innerHTML;

console.log(JSON.stringify({ clockCalls, usdCalls, customHtml, centsHtml, autoHtml }));
"""
    out = _run_node(
        tmp_path, "v500_lq_fmt.cjs",
        ["v9_state.js", "v9_quota_cards.js", "v9_pacer_math.js", "v9_burndown.js", "v9_live_quota.js"],
        body,
    )
    assert len(out["clockCalls"]) >= 2
    assert len(out["usdCalls"]) >= 2
    assert "CLK@14:45" in out["customHtml"]
    assert "USD:4.88 of USD:5.00" in out["customHtml"]
    assert "$4.88 of $5.00" in out["centsHtml"]
    assert "$4.88 of $5" in out["autoHtml"]


def test_v500_live_quota_css_budgets_and_syntax() -> None:
    """Verify <=500L caps, zero !important, zero pictographs/banned terms, responsive header rules, and node --check."""
    js_path = V9_DIR / "v9_live_quota.js"
    css_path = V9_DIR / "v9_live_quota.css"
    js_txt = js_path.read_text(encoding="utf-8")
    css_txt = css_path.read_text(encoding="utf-8")

    assert len(js_txt.splitlines()) <= 500
    assert len(css_txt.splitlines()) <= 500
    assert "!important" not in css_txt and "!important" not in js_txt

    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    for txt in (js_txt, css_txt):
        assert not pictograph_re.search(txt)
        assert "Relay" not in txt and "ARC" not in txt

    for removed in ("#v9PacerToolbar", ".v9-pacer-toolbar", "#v9PacerMetricPill", ".v9-pacer-metric-pill", ".v9-advisor-"):
        assert removed not in js_txt and removed not in css_txt

    for required in (
        ".v9-lq-head", ".v9-lq-head-left", ".v9-lq-head-right", ".v9-pacer-legend",
        ".v9-line-key", "@container (min-width: 520px)", "@container (max-width: 519px)",
        "@media (min-width: 720px)", "@media (max-width: 719px)", "@media (max-width: 559px)",
        "prefers-reduced-motion: reduce", "forced-colors: active",
    ):
        assert required in css_txt

    chk = subprocess.run(["node", "--check", str(js_path)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stderr
