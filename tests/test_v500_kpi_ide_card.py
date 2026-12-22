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
    """Verify Card 3 API Retail Equivalent + Settings override, Card 4 Active IDE Model + humanized rate-limit text, Launch Dialog Copy, and 0 >50K MCP badge."""
    script = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, docHandlers = {{}}, copiedCalls = [], fmtUsdArgs = [];
const makeNode = (tag = "div", id = "") => ({{
  id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", className: "",
  attrs: id ? {{ id }} : {{}}, dataset: {{}}, style: {{}}, children: [], open: false,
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
  appendChild(ch) {{ this.children.push(ch); if (ch && ch.id) elems[ch.id] = ch; return ch; }},
  replaceChildren(...nodes) {{ this.children = []; nodes.forEach((n) => this.appendChild(n)); }},
  focus() {{ ctx.document.activeElement = this; }},
  contains(other) {{ return Boolean(other && (other === this || this.children.includes(other))); }},
  querySelector: () => null,
  querySelectorAll: () => [],
}});
const makeEl = (id, tag = "div") => (elems[id] = elems[id] || makeNode(tag, id));

const grid = makeEl("v9KpiGrid", "div");
const dlg = makeEl("v9LaunchCardDialog", "dialog");
dlg.showModal = () => {{ dlg.open = true; }};
dlg.close = () => {{ dlg.open = false; }};
const dlgBody = makeEl("v9LaunchCardBody", "div");
const dlgCloseBtn = makeEl("v9LaunchCardCloseBtn", "button");
dlg.children = [dlgCloseBtn, dlgBody];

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
    createElement: (tag) => makeNode(tag),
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
V9.state.bundle = bundleMain;
V9.QuotaCards.renderFourTileSummaryStrip(bundleMain, "steps");
const htmlMain = grid.innerHTML;

// Open Launch Card dialog, copy prompt & launch card, then close
const openedDlg = V9.QuotaCards.openLaunchCardPopover();
const dlgOpenAfterShow = dlg.open;
const dlgRows = (dlgBody.children[0]?.children || []).map((r) => ({{
  k: r.children[0]?.textContent || "",
  v: r.children[1]?.textContent || "",
}}));
elems.v9LaunchCardCopyPromptBtn.dispatchEvent({{ type: "click", stopPropagation() {{}} }});
elems.v9LaunchCardCopyBtn.dispatchEvent({{ type: "click", stopPropagation() {{}} }});
dlgCloseBtn.dispatchEvent({{ type: "click", stopPropagation() {{}} }});
const dlgOpenAfterClose = dlg.open;

// Humanized rate-limit states on Tile 4 (recent 429 & active cooldown)
const bundleRecent429 = JSON.parse(JSON.stringify(bundleMain));
bundleRecent429.error_summary = {{ by_category: [{{ key: "rate_limit_429", count: 3 }}] }};
V9.QuotaCards.renderFourTileSummaryStrip(bundleRecent429, "steps");
const htmlRecent429 = grid.innerHTML;

const bundleCooldown = JSON.parse(JSON.stringify(bundleMain));
bundleCooldown.quota_and_pools.pools.google.cooldown_remaining_seconds = 125;
V9.QuotaCards.renderFourTileSummaryStrip(bundleCooldown, "steps");
const htmlCooldown = grid.innerHTML;

const mkLive = (mut) => {{
  const b = JSON.parse(JSON.stringify(bundleMain));
  b.quota_and_pools.live_quota = {{ state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 5 }};
  if (mut) mut(b);
  return V9.QuotaCards.computeOverallQuotaStatus(b).pillHtml;
}};
const liveHeadroomPills = [
  mkLive(),
  mkLive((b) => {{ b.error_summary = {{ by_category: [{{ key: "rate_limit_429", count: 3 }}] }}; }}),
  mkLive((b) => {{ b.quota_and_pools.pools.google.cooldown_remaining_seconds = 125; }}),
  mkLive((b) => {{ b.api_cap_reached = true; }}),
];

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
const partnerIde = V9.QuotaCards.buildUseInIdeModel(bundlePartner, false);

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
  htmlMain, htmlRecent429, htmlCooldown, liveHeadroomPills, billMain, billOvrPlan, billOvrPro,
  openedDlg, dlgOpenAfterShow, dlgRows, dlgOpenAfterClose,
  copiedCalls, fmtUsdArgs,
  htmlPartner, partnerIde, htmlNoAdvisor, htmlBoot,
}}));
"""
    out = _run_node(tmp_path, "v500_kpi_ide_card.cjs", script)
    hm = out["htmlMain"]
    bm = out["billMain"]
    # Card 4 replaced Pool Split; v5.2.1 UI_LOCK removes #v9UseInIdeBtn and Launch Card from Tile 4
    assert 'data-tile="pool_split"' not in hm and "Pool Split" not in hm
    assert 'id="v9UseInIdeCard"' in hm and 'data-tile="use_in_ide"' in hm and "Active IDE Model" in hm
    assert 'id="v9UseInIdeBtn"' not in hm and "Use in IDE" not in hm and "Launch Card" not in hm
    assert "Gemini 4 Carbon" in hm and "Gemini IDE Pool" in hm
    assert 'data-rate-state="clear"' in hm and "All pools clear" in hm
    # Humanized rate-limit text states on Tile 4
    assert 'data-rate-state="recent"' in out["htmlRecent429"] and "Recent rate limit: 3 in window" in out["htmlRecent429"]
    assert 'data-rate-state="cooldown"' in out["htmlCooldown"] and 'data-state="warn"' in out["htmlCooldown"]
    assert "Cooldown active · clears in 3m" in out["htmlCooldown"]
    assert out["liveHeadroomPills"] == ["OK", "Rate Limit", "Cooldown", "API Cap"]

    # Analytics Cards 1-3 intact; Card 3 is Live Pool Headroom (operational), while API Retail Equivalent lives on Billing Metrics
    for lbl in ("Steps and Tools", "Tokens and Cache", "Live Pool Headroom", "Pool Headroom", "Gemini 74% (7d) · Partner 85% (7d)"):
        assert lbl in hm
    assert "API Retail Equivalent" not in hm and "Estimated API Value" not in hm
    assert "MTD Market Value" in bm and "2.1x Ultra" in bm and "MTD Net Savings" in bm
    assert "$420.50" in bm
    assert "Plan $100.00" in out["billOvrPlan"] and "76% saved" in out["billOvrPlan"]
    assert "21.0x Pro" in out["billOvrPro"] and "AI Pro 1x" in out["billOvrPro"]

    # Zero >50K MCP warning badge even if legacy payload carries mcp_schema_warning
    assert "50K MCP" not in hm and "MCP Schema Warning" not in hm and "55,442" not in hm

    # 4-line Data-Only Launch Card dialog + Copy Prompt & Copy Launch Card
    assert out["openedDlg"] is True and out["dlgOpenAfterShow"] is True and out["dlgOpenAfterClose"] is False
    assert out["dlgRows"] == [
        {"k": "Session & Branch", "v": "Open a New IDE Chat · Keep Worktree OFF · develop"},
        {"k": "Model & Mode", "v": "Gemini 4 Carbon · Plan · hydrogen-surgeon"},
        {"k": "Quota Pools", "v": "Google 74% wk · Partner 85% wk · Staged IDE Build"},
        {"k": "Prompt", "v": "Run handoff repo-101"},
    ]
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

    # Partner switch & synthesized 4-line card
    hp = out["htmlPartner"]
    assert "Claude Sonnet 5.5" in hp and "Partner IDE Pool" in hp
    assert "50K MCP" not in hp and "MCP Schema Warning" not in hp
    assert "Claude Sonnet 5.5 · Plan · neon-surgeon" in out["partnerIde"]["launchCard"]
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
