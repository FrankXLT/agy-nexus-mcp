"""tests/test_v500_kpi_ide_card.py — Wave 2 W2-B1 Use in IDE KPI Card 4 Verification."""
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


def test_v500_kpi_card4_use_in_ide_popover_and_card3_api_retail(tmp_path: Path) -> None:
    """Verify Card 3 API Retail Equivalent + Settings override, Card 4 4-line Data-Only Launch Card, Copy Prompt/Card, and 0 >50K MCP badge."""
    script = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, docHandlers = {{}}, copiedCalls = [], fmtUsdArgs = [];
const makeEl = (id, tag = "div") => (elems[id] = elems[id] || {{
  id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "",
  attrs: {{ id }}, dataset: {{}}, style: {{}}, children: [],
  classList: {{
    _s: new Set(),
    add(c) {{ this._s.add(c); }},
    remove(c) {{ this._s.delete(c); }},
    toggle(c, f) {{ f === undefined ? (this._s.has(c) ? this._s.delete(c) : this._s.add(c)) : (f ? this._s.add(c) : this._s.delete(c)); }},
    contains(c) {{ return this._s.has(c); }},
  }},
  _ev: {{}},
  addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
  dispatchEvent(ev) {{ (this._ev[ev.type] || []).forEach((f) => f(ev)); }},
  setAttribute(k, v) {{ this.attrs[k] = String(v); }},
  getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }},
  removeAttribute(k) {{ delete this.attrs[k]; }},
  focus() {{ ctx.document.activeElement = this; }},
  contains(other) {{ return Boolean(other && (other === this || this.children.includes(other))); }},
  querySelector: () => null,
  querySelectorAll: () => [],
}});

const grid = makeEl("v9KpiGrid", "div");
const syncGridElems = () => {{
  const html = grid.innerHTML;
  const btnM = /id="v9UseInIdeBtn"[^>]*aria-expanded="([^"]*)"/.exec(html);
  const popM = /id="v9UseInIdePopover" class="([^"]*)"/.exec(html);
  const card = makeEl("v9UseInIdeCard", "div");
  const btn = makeEl("v9UseInIdeBtn", "button");
  const pop = makeEl("v9UseInIdePopover", "div");
  const closeBtn = makeEl("v9UseInIdeCloseBtn", "button");
  const copyPromptBtn = makeEl("v9UseInIdeCopyPromptBtn", "button");
  const copyBtn = makeEl("v9UseInIdeCopyBtn", "button");
  if (btnM) btn.setAttribute("aria-expanded", btnM[1]);
  pop.classList._s = new Set((popM ? popM[1] : "hidden").split(/\\s+/).filter(Boolean));
  card.children = [btn, pop, closeBtn, copyPromptBtn, copyBtn];
  pop.children = [closeBtn, copyPromptBtn, copyBtn];
  grid.querySelector = (sel) => ({{
    '[data-tile="use_in_ide"]': card,
    "#v9UseInIdeBtn": btn,
    "#v9UseInIdePopover": pop,
    "#v9UseInIdeCloseBtn": closeBtn,
    "#v9UseInIdeCopyPromptBtn": copyPromptBtn,
    "#v9UseInIdeCopyBtn": copyBtn,
  }}[sel] || null);
}};
let _gridHtml = "";
Object.defineProperty(grid, "innerHTML", {{
  get() {{ return _gridHtml; }},
  set(v) {{ _gridHtml = String(v); syncGridElems(); }},
}});

let activeOverrides = null;
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, WeakSet, WeakMap,
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o && o.detail }}; }},
  location: {{ search: "", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState() {{}} }},
  setTimeout, clearTimeout,
  document: {{
    activeElement: null,
    body: makeEl("body", "body"),
    documentElement: {{ dataset: {{}}, setAttribute() {{}}, getAttribute: () => "white" }},
    readyState: "complete",
    getElementById: (id) => elems[id] || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener(t, fn) {{ (docHandlers[t] = docHandlers[t] || []).push(fn); }},
    dispatchEvent(ev) {{ (docHandlers[ev.type] || []).forEach((f) => f(ev)); }},
  }},
  localStorage: {{ getItem: () => null, setItem() {{}} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}} }},
  addEventListener() {{}}, removeEventListener() {{}}, dispatchEvent() {{}},
}};
ctx.window = ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_state.js"))}, "utf8"), ctx);
const origFmtUsd = ctx.AgyV9.fmtUsd;
ctx.AgyV9.fmtUsd = (val) => {{ fmtUsdArgs.push(val); return origFmtUsd(val); }};
ctx.AgyV9.copyText = (txt, label) => {{ copiedCalls.push({{ txt, label }}); return true; }};
ctx.AgyV9.getBillingOverrides = () => activeOverrides;
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_quota_cards.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_billing_math.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_billing_client.js"))}, "utf8"), ctx);

const billingView = makeEl("v9BillingView", "section");
const billingKpiGrid = makeEl("v9BillingKpiGrid", "div");
const billingClientHost = makeEl("v9ClientBillingHost", "div");
const billingSecPair = makeEl("v9BillingSecondaryPair", "div");
billingView.children = [billingKpiGrid, billingSecPair, billingClientHost];

const V9 = ctx.AgyV9;
// 1. Standard bundle with 4-line Data-Only Launch Card & legacy mcp_schema_warning ignored
const launchCardMd = [
  "**Session & Branch:** Open a New IDE Chat · Keep Worktree OFF · `develop`",
  "**Model & Mode:** Gemini 4 Carbon · Plan · hydrogen-surgeon",
  "**Quota Pools:** Google 74% wk · Partner 85% wk · Staged IDE Build",
  "**Prompt:** `Run handoff repo-101`",
].join("\\n");
const bundleMain = {{
  kpis: {{ window_steps: 240, window_tool_calls: 610, window_tokens: 1200000, cached_input_tokens: 900000, uncached_input_tokens: 300000, window_cost_usd: 420.5, total_conversations: 7, active_days: 6 }},
  quota_and_pools: {{
    active_tier_profile: "ultra-20x",
    active_mainchat_model: {{ model_key: "carbon", pool_key: "google", label: "Gemini 4 Carbon" }},
    pools: {{ google: {{ bucket_weekly: {{ remaining_pct: 74 }} }}, claude: {{ bucket_weekly: {{ remaining_pct: 85 }} }} }},
  }},
  rework_summary: {{ mcp_schema_warning: {{ warning: true, total_schema_tokens: 55442, message: "Legacy warning ignored" }} }},
  run_advisor: {{
    recommended_setup: {{
      model: "Gemini 4 Carbon", pool: "Gemini IDE Pool", ide_mode: "Plan", surgeon_role: "hydrogen-surgeon",
      handoff_id: "repo-101", paste_prompt: "Run handoff repo-101", path_label: "Staged IDE Build",
      gemini_weekly_remaining_pct: 74, partner_weekly_remaining_pct: 85,
      mcp_schema_warning: {{ warning: true, total_schema_tokens: 55442 }},
    }},
    mcp_schema_warning: {{ warning: true, total_schema_tokens: 55442 }},
    launch_card: launchCardMd,
  }},
}};
V9.QuotaCards.renderFourTileSummaryStrip(bundleMain, "steps");
const htmlMain = grid.innerHTML;
const expandedInit = elems.v9UseInIdeBtn.getAttribute("aria-expanded");
const popHiddenInit = elems.v9UseInIdePopover.classList.contains("hidden");

// Open popover, copy prompt, copy launch card
elems.v9UseInIdeBtn.dispatchEvent({{ type: "click", stopPropagation() {{}} }});
const expandedAfterOpen = elems.v9UseInIdeBtn.getAttribute("aria-expanded");
const popHiddenAfterOpen = elems.v9UseInIdePopover.classList.contains("hidden");
const focusAfterOpen = ctx.document.activeElement === elems.v9UseInIdePopover;
elems.v9UseInIdeCopyPromptBtn.dispatchEvent({{ type: "click", stopPropagation() {{}} }});
elems.v9UseInIdeCopyBtn.dispatchEvent({{ type: "click", stopPropagation() {{}} }});

// Outside click closes popover
ctx.document.dispatchEvent({{ type: "click", target: elems.body }});
const expandedAfterOutside = elems.v9UseInIdeBtn.getAttribute("aria-expanded");
const popHiddenAfterOutside = elems.v9UseInIdePopover.classList.contains("hidden");

// Re-open, then Escape closes and restores focus to button
elems.v9UseInIdeBtn.dispatchEvent({{ type: "click", stopPropagation() {{}} }});
ctx.document.dispatchEvent({{ type: "keydown", key: "Escape" }});
const expandedAfterEsc = elems.v9UseInIdeBtn.getAttribute("aria-expanded");
const popHiddenAfterEsc = elems.v9UseInIdePopover.classList.contains("hidden");
const focusRestoredOnEsc = ctx.document.activeElement === elems.v9UseInIdeBtn;

// 2. Settings override on Billing Metrics Card 1 (effectivePlanCostUsd=100 -> 4.2x Ultra; activeProfile="pro" -> 21.0x Pro)
V9.BillingClient.render(bundleMain);
const billMain = billingKpiGrid.innerHTML;
activeOverrides = {{ effectivePlanCostUsd: 100 }};
V9.BillingClient.render(bundleMain);
const billOvrPlan = billingKpiGrid.innerHTML;
activeOverrides = {{ activeProfile: "pro" }};
V9.BillingClient.render(bundleMain);
const billOvrPro = billingKpiGrid.innerHTML;
activeOverrides = null;

// 3. Partner switched bundle without run_advisor launch_card text (synthesizes 4-line Launch Card)
const bundlePartner = {{
  kpis: {{ window_steps: 50, window_tool_calls: 120, window_tokens: 200000, window_cost_usd: 95, total_conversations: 3, active_days: 2 }},
  quota_and_pools: {{ active_tier_profile: "ultra-20x", active_mainchat_model: {{ model_key: "carbon", label: "Gemini 4 Carbon" }} }},
  run_advisor: {{
    recommended_setup: {{ model: "Claude Sonnet 5.5", pool: "Partner IDE Pool", ide_mode: "Plan", surgeon_role: "neon-surgeon", gemini_weekly_remaining_pct: 22, partner_weekly_remaining_pct: 88 }},
  }},
}};
V9.QuotaCards.renderFourTileSummaryStrip(bundlePartner, "cost");
const htmlPartner = grid.innerHTML;

// 4. Fallback when run_advisor is absent in bundle & in renderBootSummary
V9.QuotaCards.renderFourTileSummaryStrip({{
  kpis: {{ window_steps: 10, window_tool_calls: 20, window_tokens: 5000, window_cost_usd: 12, total_conversations: 1, active_days: 1 }},
  quota_and_pools: {{ active_tier_profile: "ultra-20x", active_mainchat_model: {{ model_key: "hydrogen", pool_key: "google", label: "Gemini 4 Hydrogen" }} }},
}}, "steps");
const htmlNoAdvisor = grid.innerHTML;

V9.QuotaCards.renderBootSummary({{
  kpis_summary: {{ window_steps: 33, window_tools: 44, window_tokens: 9000, cached_pct: 60, total_conversations: 2, active_days: 3, window_cost_usd: 15 }},
  quota_summary: {{ active_tier_profile: "ultra-20x" }},
  active_model: {{ model_key: "claude_sonnet_5_5", pool_key: "claude", label: "Claude Sonnet 5.5" }},
}}, "steps");
const htmlBoot = grid.innerHTML;

console.log(JSON.stringify({{
  htmlMain, billMain, billOvrPlan, billOvrPro,
  expandedInit, popHiddenInit,
  expandedAfterOpen, popHiddenAfterOpen, focusAfterOpen,
  copiedCalls, fmtUsdArgs,
  expandedAfterOutside, popHiddenAfterOutside,
  expandedAfterEsc, popHiddenAfterEsc, focusRestoredOnEsc,
  htmlPartner, htmlNoAdvisor, htmlBoot,
}}));
"""
    out = _run_node(tmp_path, "v500_kpi_ide_card.cjs", script)
    hm = out["htmlMain"]
    bm = out["billMain"]
    # Card 4 replaced Pool Split
    assert 'data-tile="pool_split"' not in hm and "Pool Split" not in hm
    assert 'data-tile="use_in_ide"' in hm and "Use in IDE" in hm
    assert 'id="v9UseInIdeBtn"' in hm and 'aria-haspopup="dialog"' in hm and 'aria-controls="v9UseInIdePopover"' in hm
    assert "Launch Card" in hm
    assert "Gemini 4 Carbon" in hm and "Gemini IDE Pool" in hm
    # Analytics Cards 1-3 intact; Card 3 is Live Pool Headroom (operational), while API Retail Equivalent lives on Billing Metrics
    for lbl in ("Steps and Tools", "Tokens and Cache", "Live Pool Headroom", "Pool Headroom", "Google 74% · Partner 85%"):
        assert lbl in hm
    assert "API Retail Equivalent" not in hm and "Estimated API Value" not in hm
    assert "API Retail Equivalent" in bm and "2.1x Ultra" in bm and "Net Savings vs API" in bm
    assert 420.5 in out["fmtUsdArgs"]
    assert "Plan $100" in out["billOvrPlan"] and "76% saved" in out["billOvrPlan"]
    assert "21.0x Pro" in out["billOvrPro"] and "AI Pro 1x" in out["billOvrPro"]

    # Zero >50K MCP warning badge even if legacy payload carries mcp_schema_warning
    assert "50K MCP" not in hm and "MCP Schema Warning" not in hm and "55,442" not in hm

    # 4-line Data-Only Launch Card popover
    pop_keys = re.findall(r'<span class="v9-ide-pop-k">([^<]+)</span>', hm)
    assert pop_keys == ["Session &amp; Branch", "Model &amp; Mode", "Quota Pools", "Prompt"]
    assert "Open a New IDE Chat · Keep Worktree OFF · develop" in hm
    assert "Gemini 4 Carbon · Plan · hydrogen-surgeon" in hm
    assert "Google 74% wk · Partner 85% wk · Staged IDE Build" in hm
    assert "Run handoff repo-101" in hm

    # Popover interactions + Copy Prompt & Copy Launch Card
    assert out["expandedInit"] == "false" and out["popHiddenInit"] is True
    assert out["expandedAfterOpen"] == "true" and out["popHiddenAfterOpen"] is False and out["focusAfterOpen"] is True
    expected_card = (
        "Session & Branch: Open a New IDE Chat · Keep Worktree OFF · develop\n"
        "Model & Mode: Gemini 4 Carbon · Plan · hydrogen-surgeon\n"
        "Quota Pools: Google 74% wk · Partner 85% wk · Staged IDE Build\n"
        "Prompt: Run handoff repo-101"
    )
    assert out["copiedCalls"] == [
        {"txt": "Run handoff repo-101", "label": "Prompt copied"},
        {"txt": expected_card, "label": "Launch card copied"},
    ]
    assert out["expandedAfterOutside"] == "false" and out["popHiddenAfterOutside"] is True
    assert out["expandedAfterEsc"] == "false" and out["popHiddenAfterEsc"] is True and out["focusRestoredOnEsc"] is True

    # Partner switch & synthesized 4-line card
    hp = out["htmlPartner"]
    assert "Claude Sonnet 5.5" in hp and "Partner IDE Pool" in hp
    assert "50K MCP" not in hp and "MCP Schema Warning" not in hp
    assert "Claude Sonnet 5.5 · Plan · neon-surgeon" in hp
    # Fallbacks without run_advisor (bundle + boot)
    assert "Gemini 4 Hydrogen" in out["htmlNoAdvisor"] and "Gemini IDE Pool" in out["htmlNoAdvisor"]
    assert "Claude Sonnet 5.5" in out["htmlBoot"] and "Partner IDE Pool" in out["htmlBoot"]


def test_v500_kpi_ide_owned_budgets() -> None:
    """Enforce <=500L, zero emojis/pictographs, zero !important, and zero Relay/ARC in owned quota card files."""
    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    for rel in ("web/v9/v9_quota_cards.js", "web/v9/v9_quota_cards.css"):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 500, f"{rel} exceeds 500 lines ({len(txt.splitlines())})"
        assert not pictograph_re.search(txt), f"Pictograph/emoji found in {rel}"
        assert "Relay" not in txt and "ARC" not in txt, f"Banned term found in {rel}"
        if rel.endswith(".css"):
            assert "!important" not in txt, f"!important found in {rel}"
