"""Wave 1 regression tests for v4.1.0 agent sync, Quota & Resets UI, subagent rollup, chart resize sync, and whisker bounds."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
WEB_V9 = REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def _extract_yaml_frontmatter(md_path: Path) -> str:
    raw = md_path.read_text(encoding="utf-8")
    parts = raw.split("---", 2)
    assert len(parts) >= 3 and parts[0].strip() == "", f"Missing YAML frontmatter in {md_path.name}"
    return parts[1]


def test_v410_agent_sync_and_yaml_hygiene() -> None:
    """Verify 11 tracked agents + README, primary-sentinel presence, sync_agents --check count, and clean YAML tools lists."""
    agents_dir = REPO_ROOT / "agents"
    assert (agents_dir / "README.md").is_file()
    assert (agents_dir / "primary-sentinel.md").is_file()

    agent_files = sorted(p for p in agents_dir.glob("*.md") if p.name.upper() != "README.MD")
    assert len(agent_files) == 12, [p.name for p in agent_files]

    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "sync_agents.py"), "--check", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["ok"] is True and report["total"] == 12 and len(report["agents"]) == 12

    forbidden_yaml_tools = ("call_mcp_tool", "list_resources", "read_resource")
    sentinel_names = {"primary-sentinel.md", "secondary-sentinel.md", "partner-sentinel.md"}
    for md in agent_files:
        fm = _extract_yaml_frontmatter(md)
        for bad_tool in forbidden_yaml_tools:
            assert bad_tool not in fm, f"{bad_tool} found in YAML frontmatter of {md.name}"
        if md.name in sentinel_names:
            assert "run_command" not in fm, f"Sentinel {md.name} must not declare run_command in YAML"
            assert "inheritMcp: true" in fm, f"Sentinel {md.name} must enable inheritMcp: true"


def test_v410_thin_coordinator_handoff_templates() -> None:
    """Verify handoff_templates enforce <250 steps, all 11 canonical roles, anti-ad-hoc rules, and headings."""
    from agy_nexus import handoff_templates

    allowlisted = (
        "lead-architect", "swarm-orchestrator", "repo-scout", "test-auditor",
        "gemini-surgeon", "rapid-prototyper", "gemini-specialist", "partner-specialist",
        "partner-backup", "primary-sentinel", "secondary-sentinel", "partner-sentinel",
    )
    fast_footer = handoff_templates.build_execution_lifecycle_footer("fast", "bug_or_visual_fix", "Fix CSS padding.")
    plan_footer = handoff_templates.build_execution_lifecycle_footer("plan", "feature_update", "Implement feature.")
    fast_existing = handoff_templates.build_existing_session_lifecycle_text("fast", "bug_or_visual_fix", "Fix typo.", "Local only.")
    plan_existing = handoff_templates.build_existing_session_lifecycle_text("plan", "feature_update", "Add view.", "Local only.")

    assert "## Surgical Fast-Path Lifecycle (`fast` Mode — Thin-Coordinator Direct)" in fast_footer
    assert "## Mandatory 4-Step Execution Lifecycle & Thin-Coordinator Verification Gate" in plan_footer
    assert "Follow the Surgical Fast-Path Lifecycle (Thin-Coordinator Direct):" in fast_existing
    assert "Follow the Mandatory 4-Step Execution Lifecycle (Thin-Coordinator Hybrid):" in plan_existing

    for rendered in (fast_footer, plan_footer, fast_existing, plan_existing):
        assert "< 250" in rendered
        for role in allowlisted:
            assert role in rendered, f"Missing allowlisted role {role}"
        assert '"research"' in rendered and '"self"' in rendered
        assert "task-prefixed" in rendered


def test_v410_subagent_is_registered_and_quota_scrub(tmp_path: Path) -> None:
    """Verify is_registered tagging on subagent rows (incl. legacy aliases) and complete removal of legacy Quota Pacing labels."""
    from agy_nexus import stats_aggregator, stats_metrics

    specs = stats_aggregator.load_agent_role_specs(tmp_path)
    assert specs["gemini-surgeon"]["is_subagent"] is True
    assert specs["primary-sentinel"]["is_subagent"] is True
    assert specs["swarm-orchestrator"]["is_subagent"] is False

    agg = stats_aggregator.init_agg_state()
    for role, st in (
        ("flash-surgeon", 40), ("carbon-sentinel", 30), ("hydrogen-surgeon", 25),
        ("research", 20), ("wave4-auditor", 15), ("custom-unknown-role", 12), ("swarm-orchestrator", 10),
    ):
        agg["subagent_roles"][role] = {
            "steps": st, "tokens": st * 1000, "runs": 1, "cost_usd_micros": st * 100,
            "min_steps_per_run": st, "max_steps_per_run": st, "last_run_steps": st,
            "min_tokens_per_run": st * 1000, "max_tokens_per_run": st * 1000, "last_run_tokens": st * 1000,
            "min_cost_micros_per_run": st * 100, "max_cost_micros_per_run": st * 100, "last_run_cost_micros": st * 100,
            "over_120_runs": 0,
        }
        agg["role_model_votes"][role] = {"carbon": st}

    rows = stats_metrics.build_subagent_list_rows(
        agg, 1, 1.0, set(), False,
        resolve_model_fn=lambda *a: ("carbon", "default"),
        short_labels={"carbon": "Carbon 4"},
        e_iso="2026-11-25",
        parent_model_map={}, main_mk="carbon", main_switch_date="", agent_target_map={},
        agent_role_specs=specs,
    )
    by_role = {r["role"]: r for r in rows}
    for reg in ("gemini-surgeon", "primary-sentinel", "repo-scout", "test-auditor"):
        assert by_role[reg]["is_registered"] is True, reg
    assert by_role["gemini-surgeon"]["steps"] == 65
    for unreg in ("custom-unknown-role", "swarm-orchestrator"):
        assert by_role[unreg]["is_registered"] is False, unreg

    scrub_targets = (
        SRC_DIR / "agy_nexus" / "ascii_rich.py",
        SRC_DIR / "agy_nexus" / "ascii_default.py",
        SRC_DIR / "agy_nexus" / "telemetry_scanner.py",
        SRC_DIR / "agy_nexus" / "tools_ops.py",
        WEB_V9 / "v9_quota_cards.js",
        WEB_V9 / "v9_quota_cards.css",
        WEB_V9 / "v9_analytics.js",
    )
    legacy_tokens = ("Quota Pacing", "ON PACE", ">WARM<", ">HOT<", "partner_weekly_pacing")
    for path in scrub_targets:
        text = path.read_text(encoding="utf-8")
        for tok in legacy_tokens:
            assert tok not in text, f"Legacy token {tok!r} still present in {path.name}"


_QUOTA_RESETS_NODE_CJS = r"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const liveCard = {
  innerHTML: "",
  attrs: {},
  setAttribute(k, v) { this.attrs[k] = String(v); },
  getAttribute(k) { return this.attrs[k] ?? null; },
};
const ctx = {
  window: { AgyV9: {} },
  document: {
    documentElement: { getAttribute: () => "white" },
    getElementById: (id) => (id === "v9LiveQuotaCard" ? liveCard : null),
    addEventListener: () => {},
    querySelector: () => null,
  },
  Date, Math, Number, String, Array, Object, Set, Map, JSON, RegExp, Intl,
};
ctx.window.AgyV9 = {
  state: { metric: "steps", theme: "white", demoMode: false },
  escHtml: (s) => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;"),
  fmtNum: (n) => String(Math.round(Number(n || 0))),
  fmtUsd: (n) => `$${Number(n || 0).toFixed(2)}`,
};
vm.runInNewContext(fs.readFileSync("web/v9/v9_quota_cards.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_pacer_math.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_burndown.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_budget_limits.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_live_quota.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_demo_quota.js", "utf-8"), ctx);
const QC = ctx.window.AgyV9.QuotaCards;
const LQ = ctx.window.AgyV9.LiveQuota;
const DQ = ctx.window.AgyV9.DemoQuota;

const future5h = new Date(Date.now() + 2 * 3600000).toISOString();
const futureWk = new Date(Date.now() + 3 * 86400000).toISOString();

function makeBundle(g5, gw, p5, pw, gStatus = "HEALTHY", pStatus = "HEALTHY") {
  return {
    quota_and_pools: {
      active_tier_profile: "ultra-20x",
      live_quota: { state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 5 },
      pools: {
        google: { status: gStatus, call_share_pct: 90, total_429_count: 0, bucket_5h: g5, bucket_weekly: gw, burn_5h: { steps: 10, cost_usd: 0.5 }, burn_7d: { steps: 100, cost_usd: 2.0 } },
        claude: { status: pStatus, call_share_pct: 10, total_429_count: 0, bucket_5h: p5, bucket_weekly: pw, burn_5h: { steps: 0, cost_usd: 0 }, burn_7d: { steps: 0, cost_usd: 0 } },
      },
      burndown: {
        windows: {
          "5h": [
            { id: "google_5h", pool: "google", window: "5h", elapsed_pct: 40, remaining_pct: g5.remaining_pct ?? (100 - (g5.used_pct || 0)), points: [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 40, remaining_pct: g5.remaining_pct ?? (100 - (g5.used_pct || 0)) }] },
            { id: "idle_ghost_5h", label: "Idle Ghost Model", pool: "google", window: "5h", elapsed_pct: 40, remaining_pct: 100, points: [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 40, remaining_pct: 100 }] },
          ],
          "7d": [],
        },
      },
    },
    gemini_api_budget: {
      state: "OK",
      configured: true,
      windows: {
        "5h": { limit_usd: 5, spent_usd: 0.12, headroom_usd: 4.88, headroom_ok: true },
        "7d": { limit_usd: 20, spent_usd: 3.45, headroom_usd: 16.55, headroom_ok: true },
      },
    },
    run_advisor: {
      recommended_setup: { pool: "Partner", model: "Claude Sonnet 5.5", ide_mode: "Tab 2", why: "Use Partner pool" },
      launch_card: "Tab 2 · Claude Sonnet 5.5",
    },
    model_usage_vs_target: [],
  };
}

// Row 1 KPI grid omits old Quota & Resets card
assert.strictEqual(QC.renderQuotaResetsCard(makeBundle({ used_pct: 10 }, {}, {}, {})), "");

const PM = ctx.window.AgyV9.PacerMath;
const bundle10 = makeBundle(
  { used_pct: 10.0, has_active_reset: true, reset_time: future5h },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: true, reset_time: futureWk }
);
LQ.render(bundle10);
const html10 = liveCard.innerHTML;
assert.ok(liveCard.getAttribute("data-state") === "nominal" && !html10.includes("v9-qr-prog"), "Cells are graph-only (no progress bars)");
assert.strictEqual(QC.computeOverallQuotaStatus(bundle10).pillHtml, "OK");
assert.ok(html10.includes("5-Hour Pacer") && html10.includes("7-Day Pacer"));
assert.ok(html10.includes("v9-pacer-legend") && html10.includes("Actual") && html10.includes("Active Avg") && html10.includes("Expected"));
assert.ok(!html10.includes("v9-pacer-exp-chip") && !html10.includes("v9-pacer-bars") && !html10.includes("v9-pacer-track") && !html10.includes("v9PacerStatus"));
assert.ok(!html10.includes("Standby"));
const proj5_10 = PM.computeWindowProjection("5h", null, bundle10, "steps");
assert.strictEqual(proj5_10.curRem, 90);
assert.ok(proj5_10.pools.partner.curRem === 100 && proj5_10.pools.partner.isStandby === true);
assert.ok(proj5_10.pools.api.headroomUsd === 4.88 && proj5_10.pools.api.limitUsd === 5);
assert.ok(!html10.includes("v9-tether-caret"), "Row 2 must not render tether carets");
assert.ok(!html10.includes("Idle Ghost Model"), "100% standby ghost model series must never appear");
assert.ok(!html10.includes("Use in IDE:"));
assert.ok(!html10.includes("4w API:") && !html10.includes("v9BudgetLimitsBtn"));
assert.ok(html10.includes("v9-pacer-svg") && html10.includes("0h") && html10.includes("5h") && html10.includes("0d") && html10.includes("7d"));

// Exact 25% boundary on active Partner pool (and <20% on idle secondary Google pool) -> OK; 24.9%/20.0% -> LOW LEFT; 19.9%/9.9% and COOLDOWN_429 -> NEAR LIMIT
const okBnd = makeBundle(
  { used_pct: 90.0, remaining_pct: 10.0, has_active_reset: true, reset_time: future5h },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  { used_pct: 75.0, remaining_pct: 25.0, has_active_reset: true, reset_time: future5h },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false }
);
LQ.render(okBnd);
assert.ok(QC.computeOverallQuotaStatus(okBnd).pillHtml === "OK" && liveCard.getAttribute("data-state") === "nominal");

for (const rem of [24.9, 20.0]) {
  const lowBnd = makeBundle(
    { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
    { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
    { used_pct: 100 - rem, remaining_pct: rem, has_active_reset: true, reset_time: future5h },
    { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false }
  );
  LQ.render(lowBnd);
  assert.ok(QC.computeOverallQuotaStatus(lowBnd).pillHtml === "LOW LEFT" && liveCard.getAttribute("data-state") === "warn");
}

let lastFastBundle = null;
for (const rem of [19.9, 9.9]) {
  lastFastBundle = makeBundle(
    { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
    { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
    { used_pct: 100 - rem, remaining_pct: rem, has_active_reset: true, reset_time: future5h },
    { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false }
  );
  LQ.render(lastFastBundle);
  assert.ok(!liveCard.innerHTML.includes("NEAR LIMIT") && !liveCard.innerHTML.includes('data-state="fault"') && liveCard.getAttribute("data-state") === "warn" && liveCard.innerHTML.includes("#B91C1C"));
}
assert.ok(PM.computeWindowProjection("5h", null, lastFastBundle, "steps").exhaustInLabel.startsWith("0% in "), "Fast burn should trigger early 0% run-out projection");

// COOLDOWN_429 with >=20% remaining stays Cooldown/warn; <20% triggers red tail without header NEAR LIMIT clutter
const cdBnd = makeBundle(
  { used_pct: 40.0, remaining_pct: 60.0, has_active_reset: true, reset_time: future5h },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  "COOLDOWN_429"
);
LQ.render(cdBnd);
assert.ok(!liveCard.innerHTML.includes(">NEAR LIMIT<") && QC.computeOverallQuotaStatus(cdBnd).pillHtml === "Cooldown" && liveCard.getAttribute("data-state") === "warn");

const cdLowBundle = makeBundle(
  { used_pct: 85.0, remaining_pct: 15.0, has_active_reset: true, reset_time: future5h },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  { used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
  "COOLDOWN_429"
);
cdLowBundle.run_advisor.recommended_setup.pool = "Google";
LQ.render(cdLowBundle);
assert.ok(!liveCard.innerHTML.includes("NEAR LIMIT") && liveCard.getAttribute("data-state") === "warn" && liveCard.innerHTML.includes("#B91C1C"));

// Not Configured budget omits API row cleanly, and DemoQuota updates 5h/7d limits locally while ignoring retired 28d
const unconfBundle = makeBundle({ used_pct: 10, remaining_pct: 90, has_active_reset: true, reset_time: future5h }, {}, {}, {});
unconfBundle.gemini_api_budget = { state: "Not Configured", configured: false, windows: {} };
LQ.render(unconfBundle);
assert.ok(!liveCard.innerHTML.includes("4w API:") && !liveCard.innerHTML.includes("v9BudgetLimitsBtn"));

const demoBundle = makeBundle({ used_pct: 10, remaining_pct: 90, has_active_reset: true, reset_time: future5h }, {}, {}, {});
DQ.setLimits({ "5h": 10, "7d": 30, "28d": 100 });
assert.strictEqual(DQ.getLimits()["28d"], undefined);
DQ.decorate(demoBundle);
LQ.render(demoBundle);
const apiDemo5 = PM.computeApiPacerModel("5h", demoBundle);
assert.strictEqual(apiDemo5.headroomUsd, 9.88);
assert.strictEqual(apiDemo5.limitUsd, 10);
assert.ok(!liveCard.innerHTML.includes("4w API:") && !liveCard.innerHTML.includes("v9BudgetLimitsBtn"));
assert.ok(liveCard.innerHTML.includes("v9-pacer-svg") && liveCard.innerHTML.includes('stroke-dasharray="3 3"'), "Pacer panels plot fallback SVG grid when ECharts is absent");
console.log("V410_QUOTA_CARDS_OK");
"""


def test_v410_quota_resets_card_states_node(tmp_path: Path) -> None:
    """Verify Row 2 Live Quota & Burndown states, Run Advisor, Gemini API Budget, and responsive CSS grid rules."""
    probe = tmp_path / "quota_resets_probe.cjs"
    probe.write_text(_QUOTA_RESETS_NODE_CJS, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "V410_QUOTA_CARDS_OK" in proc.stdout

    lq_css = (WEB_V9 / "v9_live_quota.css").read_text(encoding="utf-8")
    assert "@media (min-width: 640px)" in lq_css
    assert "@media (max-width: 639px)" in lq_css
    assert "@media (max-width: 559px)" in lq_css
    assert "prefers-reduced-motion: reduce" in lq_css
    assert "forced-colors: active" in lq_css

    an_css = (WEB_V9 / "v9_analytics.css").read_text(encoding="utf-8")
    assert ":has(> :nth-child(3):last-child)" in an_css
    assert "@media (max-width: 759px)" in an_css


_ROLLUP_CHARTS_WHISKERS_CJS = r"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

function makeTbody() {
  const hostListeners = [];
  const dispatchClick = (target) => {
    const ev = { target, stopPropagation: () => {} };
    hostListeners.forEach((fn) => fn(ev));
  };
  return {
    _html: "", buttons: [], soloRows: [], dataset: {},
    set innerHTML(v) {
      this._html = String(v || "");
      this.buttons = [];
      this.soloRows = [];
      for (const m of this._html.matchAll(/class="v9-opp-dep-toggle" aria-expanded="(true|false)"/g)) {
        const btn = {
          expanded: m[1],
          closest: (sel) => (sel === ".v9-opp-dep-toggle" ? btn : null),
          focus: () => {},
          click: () => dispatchClick(btn),
        };
        this.buttons.push(btn);
      }
      for (const m of this._html.matchAll(/<tr class="([^"]*)" data-solo-key="([^"]*)">/g)) {
        const cls = m[1], role = m[2];
        const row = {
          cls, role,
          getAttribute: (k) => (k === "data-solo-key" ? role : null),
          closest: (sel) => (sel === ".v9-opp-row" ? row : null),
          click: () => dispatchClick(row),
        };
        this.soloRows.push(row);
      }
    },
    get innerHTML() { return this._html; },
    addEventListener: (ev, fn) => { if (ev === "click") hostListeners.push(fn); },
    contains: function (el) { return this.buttons.includes(el) || this.soloRows.includes(el); },
    querySelector: function (sel) { return this.querySelectorAll(sel)[0] || null; },
    querySelectorAll: function (sel) {
      if (sel === ".v9-opp-dep-toggle") return this.buttons;
      if (sel === "tr[data-solo-key]") return this.soloRows;
      return [];
    },
    closest: () => null,
  };
}

const subBody = makeTbody();
const subPlotSub = { textContent: "" };
const chartHosts = {};
for (const id of ["v9ModelChart", "v9SubagentChart", "v9ProjectChart", "v9CadenceChart", "v9WireScatterWrap"]) {
  chartHosts[id] = {
    id, clientWidth: 0, clientHeight: 0, isConnected: true, innerHTML: "",
    querySelector: () => null, setAttribute: () => {}, removeAttribute: () => {},
  };
}
const observers = [];
const initCalls = [];
const resizeCalls = [];
const rafQueue = [];

class FakeResizeObserver {
  constructor(cb) { this.cb = cb; this.targets = []; observers.push(this); }
  observe(el) { this.targets.push(el); }
  disconnect() { this.targets = []; }
}

const ctx = {
  window: {
    innerWidth: 1440,
    ResizeObserver: FakeResizeObserver,
    addEventListener: () => {},
    removeEventListener: () => {},
    echarts: {
      init: (host) => {
        initCalls.push(host.id);
        let cw = host.clientWidth, ch = host.clientHeight;
        return {
          getDom: () => host, isDisposed: () => false, dispose: () => {},
          getWidth: () => cw, getHeight: () => ch,
          resize: ({ width, height }) => { cw = width; ch = height; resizeCalls.push([host.id, width, height]); },
          setOption: () => {}, dispatchAction: () => {},
        };
      },
    },
    AgyV9: {},
  },
  document: {
    getElementById: (id) => ({
      v9SubagentTableBody: subBody, v9SubPlotSub: subPlotSub,
      v9KpiGrid: { innerHTML: "" }, v9ModelTableBody: makeTbody(),
      ...chartHosts,
    }[id] || null),
  },
  requestAnimationFrame: (fn) => { rafQueue.push(fn); return rafQueue.length; },
  cancelAnimationFrame: () => {},
  setTimeout, clearTimeout, Date, Math, Number, String, Array, Object, Set, Map, JSON, RegExp, Intl,
};
ctx.window.AgyV9 = {
  state: { metric: "steps", surfaceView: "analytics", showUnregSubagents: false, soloSubagent: "", bundle: null },
  escHtml: (s) => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;"),
  fmtNum: (n) => String(Math.round(Number(n || 0))),
  fmtUsd: (n) => `$${Number(n || 0).toFixed(2)}`,
  cssVar: (_k, fb) => fb,
  getSeriesColor: () => "#2563eb",
};
vm.runInNewContext(fs.readFileSync("web/v9/v9_table_sort.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_spark_bars.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_quota_cards.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_workload_tables.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_analytics.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_charts.js", "utf-8"), ctx);

// (a) Other Roles rollup + soloSubagent on child row
const mkSub = (role, isReg, steps) => ({
  role, is_registered: isReg, runs: 2, steps, tokens: steps * 1000, est_cost_usd: 0.5,
  share_pct: 10, avg_steps_per_run: steps / 2, min_steps_per_run: 5, max_steps_per_run: steps - 5,
  last_run_steps: 10, dominant_model_key: "carbon", dominant_model_label: "Carbon 4",
});
const bundle3 = {
  period: { total_days: 30 }, kpis: {},
  subagent_list: [
    mkSub("flash-surgeon", true, 60),
    mkSub("research", false, 30),
    mkSub("wave4-auditor", false, 20),
    mkSub("swarm-orchestrator", false, 10),
  ],
  model_series: { dates: ["2026-11-25"], keys: ["carbon"], layers: { carbon: [10] } },
  subagent_series: { dates: ["2026-11-25"], keys: ["flash-surgeon", "research"], layers: { "flash-surgeon": [10], research: [5] } },
  project_hierarchy: { dates: ["2026-11-25"], top_projects: [] },
  wire_telemetry: { recent_calls: [{ duration_ms: 12, kb: 1.5, tool: "ask" }] },
  billing_comparison: {},
};
ctx.window.AgyV9.state.bundle = bundle3;
let rerenders = 0;
const rerender = () => { rerenders += 1; ctx.window.AgyV9.Analytics.renderAnalytics(bundle3, rerender, {}); };
ctx.window.AgyV9.Analytics.renderAnalytics(bundle3, rerender, {});
assert.ok(subBody.innerHTML.includes("Other Roles (3)"));
assert.strictEqual(subBody.buttons[0].expanded, "false");
assert.ok(!subBody.innerHTML.includes("is-deprecated-child"));

subBody.buttons[0].click();
assert.strictEqual(subBody.buttons[0].expanded, "true");
assert.strictEqual((subBody.innerHTML.match(/is-deprecated-child/g) || []).length, 3);
const childRow = subBody.soloRows.find((r) => r.role === "research");
assert.ok(childRow, "Expected clickable child row for research");
childRow.click();
assert.strictEqual(ctx.window.AgyV9.state.soloSubagent, "research");
assert.strictEqual(rerenders, 1);
assert.ok(subBody.innerHTML.includes('class="v9-opp-row is-deprecated-child is-soloed" data-solo-key="research"'));

ctx.window.AgyV9.state.showOtherSubagents = false;
ctx.window.AgyV9.state.showUnregSubagents = false;
ctx.window.AgyV9.state.soloSubagent = "";
const bundle1 = Object.assign({}, bundle3, { subagent_list: [mkSub("flash-surgeon", true, 60), mkSub("research", false, 20)] });
ctx.window.AgyV9.Analytics.renderAnalytics(bundle1, () => {}, {});
assert.ok(subBody.innerHTML.includes("Other Roles (1)"));

// (b) V9.Charts 0x0 deferral, ResizeObserver init when w>0, and syncChartsOnLayout stale width catch
ctx.window.AgyV9.Charts.renderAllCharts(bundle3);
assert.strictEqual(initCalls.length, 0, "Hidden 0x0 hosts must defer echarts.init");
for (const h of Object.values(chartHosts)) { h.clientWidth = 800; h.clientHeight = 260; }
observers.forEach((ob) => ob.cb());
while (rafQueue.length) rafQueue.shift()();
assert.ok(initCalls.includes("v9ModelChart") && initCalls.includes("v9SubagentChart") && initCalls.includes("v9ProjectChart"));

for (const h of Object.values(chartHosts)) { h.clientWidth = 640; h.clientHeight = 260; }
const beforeSync = resizeCalls.length;
ctx.window.AgyV9.Charts.syncChartsOnLayout(bundle3);
assert.ok(resizeCalls.length > beforeSync && resizeCalls.some((c) => c[0] === "v9ModelChart" && c[1] === 640));

// (c) Whisker clamping near 100%
const spHtml = ctx.window.AgyV9.SparkBars.renderSubagentWhisker(
  { min: 99.5, avg: 99.8, max: 100, latest: 100, runs: 2, isStepCapOver: false, isHeavyBurn: false, burnRatio: 1.0 },
  100, "steps", "#2563eb"
);
const wm = /class="v9-whisk-bar" style="inset-inline-start:([0-9.]+)%;inline-size:([0-9.]+)%/.exec(spHtml);
assert.ok(wm, "Expected whisker bar style");
assert.ok(Number(wm[1]) + Number(wm[2]) <= 100.0001, `Whisker overflowed 100%: ${wm[1]} + ${wm[2]}`);
const mBarHtml = ctx.window.AgyV9.SparkBars.renderModelCaretBar({ actualPct: 90, targetPct: 90, last24hPct: 88 }, "#2563eb");
assert.ok(mBarHtml.includes('class="v9-spk v9-spk-inline"'));
console.log("V410_ROLLUP_CHARTS_OK");
"""


def test_v410_subagent_rollup_charts_sync_and_whiskers_node(tmp_path: Path) -> None:
    """Verify unregistered subagent rollup, Charts 0x0 deferral + ResizeObserver sync, whisker clamp, and CSS rules."""
    probe = tmp_path / "rollup_charts_whiskers_probe.cjs"
    probe.write_text(_ROLLUP_CHARTS_WHISKERS_CJS, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "V410_ROLLUP_CHARTS_OK" in proc.stdout

    spark_js = (WEB_V9 / "v9_spark_bars.js").read_text(encoding="utf-8")
    assert "function renderWhiskerMarkup" in spark_js and "100 - barLeft" in spark_js
    assert "v9-spk v9-spk-inline" in spark_js

    css_text = (WEB_V9 / "v9_tables_and_rail.css").read_text(encoding="utf-8")
    assert len(css_text.splitlines()) <= 300
    assert ".v9-spk-track" in css_text and "padding-inline: 5px;" in css_text
    assert "@media (max-width: 1099px)" in css_text and "flex-direction: column" in css_text
    assert ".v9-spk:not(.v9-spk-inline)" in css_text and ".v9-spk-inline" in css_text
