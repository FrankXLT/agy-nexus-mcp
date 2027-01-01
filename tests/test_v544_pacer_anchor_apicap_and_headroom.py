"""tests/test_v544_pacer_anchor_apicap_and_headroom.py — Release 5.4.4 Regression Suite."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import agy_nexus

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"


def _run_node(tmp_path: Path, name: str, files: list[str], body: str) -> dict:
    loads = "\n".join(
        f"vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, 'utf8'), ctx);"
        for f in files
    )
    script = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, store = {{}};
const mkEl = (id, tag = "div") => (elems[id] = elems[id] || {{
  id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", hidden: false, style: {{}},
  attrs: {{ id }}, dataset: {{}}, children: [], clientWidth: 440, clientHeight: 208,
  setAttribute(k, v) {{ this.attrs[k] = String(v); }},
  getAttribute(k) {{ return this.attrs[k] ?? null; }},
  removeAttribute(k) {{ delete this.attrs[k]; }},
  classList: {{ add() {{}}, remove() {{}}, toggle() {{}}, contains() {{ return false; }} }},
  querySelectorAll() {{ return []; }}, querySelector() {{ return null; }},
  closest() {{ return null; }}, addEventListener() {{}},
  appendChild(c) {{ this.children.push(c); return c; }},
  contains() {{ return false; }},
}});
const doc = {{
  documentElement: {{ getAttribute: (k) => (k === "data-palette" ? "telemetry" : "dark"), dataset: {{ theme: "dark", palette: "telemetry" }}, setAttribute() {{}} }},
  getElementById: (id) => elems[id] || null,
  createElement: (tag) => mkEl(`anon_${{Object.keys(elems).length}}`, tag),
  querySelectorAll: () => [],
  querySelector: () => null,
}};
const ctx = vm.createContext({{
  console, Date, Math, Number, String, Array, Object, Set, Map, JSON, RegExp, isFinite, URLSearchParams, URL, Intl,
  document: doc, location: {{ search: "", hash: "", hostname: "localhost", pathname: "/web" }}, navigator: {{}},
  localStorage: {{ getItem: (k) => store[k] ?? null, setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  setTimeout, clearTimeout, addEventListener() {{}}, removeEventListener() {{}},
}});
ctx.window = ctx; ctx.globalThis = ctx; ctx.mkEl = mkEl;
{loads}
vm.runInContext({json.dumps(body)}, ctx);
"""
    p = tmp_path / name
    p.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(p)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v544_module_line_budgets() -> None:
    """Enforce strict <=500L modular budget across all Release 5.4.4 modified and new files."""
    files = (
        "web/v9/v9_pacer_math.js",
        "web/v9/v9_pool_popover.js",
        "web/v9/v9_cockpit_nav.js",
        "web/v9/v9_quota_cards.js",
        "web/v9/v9_burndown.js",
        "web/v9/v9_live_quota.js",
        "tests/test_v544_pacer_anchor_apicap_and_headroom.py",
    )
    for rel in files:
        lines = (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500L cap ({len(lines)} lines)"


def test_v544_seven_day_pacer_solid_actual_curve_and_early_refill_anchor(tmp_path: Path) -> None:
    """Verify earlyRefill and single-sample 7d/5h buckets always emit >=2 activePts and a solid SVG/ECharts line."""
    body = """
    const pm = window.V9.PacerMath, bd = window.V9.Burndown;
    const future7d = new Date(Date.now() + 5 * 86400e3).toISOString();
    const future5h = new Date(Date.now() + 3.5 * 3600e3).toISOString();

    // 1. Live foldable scenario: early_refill_detected=true, closed_elapsed_pct equals active_curve[0].elapsed_pct
    const bndSameX = {
      quota_and_pools: {
        pools: { google: { bucket_5h: { remaining_pct: 98, elapsed_pct: 30, has_active_reset: true, reset_time: future5h }, bucket_weekly: { remaining_pct: 79, elapsed_pct: 28.5, has_active_reset: true, reset_time: future7d } }, claude: {} },
        pacer_summary: {
          buckets: {
            google_weekly: {
              remaining_pct: 79, elapsed_pct: 28.5, cycle_state: "ACTIVE", early_refill_detected: true,
              reset_time: future7d, active_curve: [{ elapsed_pct: 28.5, remaining_pct: 79 }],
              closed_cycles: [{ early_refill: true, closed_elapsed_pct: 28.5 }],
            },
          },
        },
      },
    };
    const mSameX = pm.computeIdePacerModel("7d", "google", null, bndSameX);

    // 2. Genuine mid-window refill prior to first sample (20% < 28.5%) + stripped origin [0, 100]
    const bndMid = {
      quota_and_pools: {
        pools: { google: { bucket_weekly: { remaining_pct: 79, elapsed_pct: 28.5, has_active_reset: true, reset_time: future7d } }, claude: {} },
      },
    };
    const docMid = {
      buckets: {
        google_weekly: {
          id: "google_weekly", pool: "google", window: "7d",
          remaining_pct: 79, elapsed_pct: 28.5, cycle_state: "ACTIVE", early_refill_detected: true,
          reset_time: future7d, active_curve: [{ elapsed_pct: 0, remaining_pct: 100 }, { elapsed_pct: 28.5, remaining_pct: 79 }],
          closed_cycles: [{ early_refill: true, closed_elapsed_pct: 20.0 }],
        },
      },
    };
    const mMid = pm.computeIdePacerModel("7d", "google", docMid, bndMid);

    // 3. Post-reset single-sample 5h bucket (no early refill)
    const doc5h = {
      buckets: {
        google_5h: {
          id: "google_5h", pool: "google", window: "5h",
          remaining_pct: 92, elapsed_pct: 18, cycle_state: "ACTIVE", early_refill_detected: false,
          reset_time: future5h, active_curve: [{ elapsed_pct: 18, remaining_pct: 92 }],
        },
      },
    };
    const m5h = pm.computeIdePacerModel("5h", "google", doc5h, bndMid);

    // 4. Render chart option + SVG fallback to verify solid Actual path exists
    const opt7d = bd.buildPacerChartOption("7d", docMid, bndMid, { widthPx: 440 });
    const svgHost = mkEl("svg7d");
    bd.renderPacerFallbackSvg(svgHost, "7d", opt7d, bd.readThemeTokens(document));
    const actualSeries = (opt7d.series || []).find((s) => s.id === "google_7d_actual");

    console.log(JSON.stringify({
      samePts: mSameX.activePts, sameState: mSameX.state,
      midPts: mMid.activePts, midProj: mMid.projPts,
      h5Pts: m5h.activePts,
      chartPtsLen: actualSeries ? actualSeries.data.length : 0,
      chartLineType: actualSeries ? actualSeries.lineStyle.type : "",
      svgHtml: svgHost.innerHTML,
    }));
    """
    out = _run_node(tmp_path, "test_7d_anchor.cjs", ["v9_ui_shared.js", "v9_state.js", "v9_charts.js", "v9_pacer_math.js", "v9_burndown.js"], body)
    assert out["samePts"] == [[0, 100], [28.5, 79]]
    assert out["sameState"] == "ACTIVE"
    assert out["midPts"] == [[20, 100], [28.5, 79]]
    assert len(out["midProj"]) == 2 and out["midProj"][0] == [28.5, 79]
    assert out["h5Pts"] == [[0, 100], [18, 92]]
    assert out["chartPtsLen"] >= 2 and out["chartLineType"] == "solid"
    assert '<path d="M' in out["svgHtml"] and "<circle " in out["svgHtml"]


def test_v544_metered_api_spend_cap_pacer_clamp(tmp_path: Path) -> None:
    """Verify computeApiPacerModel clamps 5h and 7d Metered API cleanly to 0% across all cap triggers."""
    body = """
    const pm = window.V9.PacerMath, bd = window.V9.Burndown;
    const future7d = new Date(Date.now() + 4 * 86400e3).toISOString();

    // 1. Latched provider spend cap with 0 local 5h/7d spend
    const bndLatch = {
      quota_and_pools: { pools: { google: { bucket_5h: { remaining_pct: 98 } } } },
      gemini_api_budget: {
        configured: true, state: "Cap Reached", spend_cap_reached: true,
        spend_cap_latch: { active: true, is_capped: true, reset_time: "2027-01-01T00:00:00Z" },
        windows: {
          "5h": { limit_usd: 10, spent_usd: 0, headroom_usd: 10, elapsed_pct: 40 },
          "7d": { limit_usd: 50, spent_usd: 0, headroom_usd: 50, elapsed_pct: 32, reset_time: future7d },
        },
      },
    };
    const mLatch5 = pm.computeApiPacerModel("5h", null, bndLatch);
    const mLatch7 = pm.computeApiPacerModel("7d", null, bndLatch);

    // 2. Top-level / quota_summary api_cap_reached flag even without budget windows
    const mTop = pm.computeApiPacerModel("5h", null, { api_cap_reached: true, quota_summary: { api_cap_reached: true } });

    // 3. Exhausted 28d budget window while 5h/7d spent_usd is 0
    const bnd28 = {
      gemini_api_budget: {
        configured: true, state: "Active",
        windows: {
          "5h": { limit_usd: 10, spent_usd: 0, elapsed_pct: 25 },
          "7d": { limit_usd: 30, spent_usd: 0, elapsed_pct: 45 },
          "28d": { limit_usd: 25, spent_usd: 25, headroom_usd: 0 },
        },
      },
    };
    const m28 = pm.computeApiPacerModel("7d", null, bnd28);

    // 4. Mid-window spend followed by latch -> curve steps down to 0% at elPct
    const bndMidSpend = {
      gemini_api_budget: {
        configured: true, state: "Cap Reached", spend_cap_reached: true,
        windows: {
          "5h": { limit_usd: 10, spent_usd: 4, elapsed_pct: 50, series: [{ elapsed_pct: 10, remaining_pct: 100 }, { elapsed_pct: 30, remaining_pct: 60 }] },
        },
      },
    };
    const mMid = pm.computeApiPacerModel("5h", null, bndMidSpend);
    const opt5 = bd.buildPacerChartOption("5h", null, bndLatch, { widthPx: 440 });
    const apiActual = (opt5.series || []).find((s) => s.id === "api_5h_actual");
    const apiProj = (opt5.series || []).find((s) => s.id === "api_5h_proj");

    console.log(JSON.stringify({
      l5: { st: mLatch5.state, cap: mLatch5.apiCap, rem: mLatch5.curRem, hUsd: mLatch5.headroomUsd, pts: mLatch5.activePts, proj: mLatch5.projPts, tag: mLatch5.capTag, reason: mLatch5.capReason },
      l7: { st: mLatch7.state, rem: mLatch7.curRem, pts: mLatch7.activePts, proj: mLatch7.projPts },
      top: { st: mTop.state, rem: mTop.curRem, hUsd: mTop.headroomUsd },
      m28: { st: m28.state, rem: m28.curRem, tag: m28.capTag, reason: m28.capReason },
      mid: { st: mMid.state, rem: mMid.curRem, pts: mMid.activePts, proj: mMid.projPts },
      chartActual: apiActual ? apiActual.data.map((d) => d.value) : null,
      chartProj: apiProj ? apiProj.data.map((d) => d.value) : null,
    }));
    """
    out = _run_node(tmp_path, "test_api_cap.cjs", ["v9_ui_shared.js", "v9_state.js", "v9_charts.js", "v9_pacer_math.js", "v9_burndown.js"], body)
    assert out["l5"]["st"] == "CAP_REACHED" and out["l5"]["cap"] is True
    assert out["l5"]["rem"] == 0 and out["l5"]["hUsd"] == 0
    assert out["l5"]["pts"] == [[0, 0], [40, 0]] and out["l5"]["proj"] == [[40, 0], [100, 0]]
    assert out["l5"]["tag"] == "Provider Cap" and "0% 5h/7d local spend" in out["l5"]["reason"]
    assert out["l7"]["rem"] == 0 and out["l7"]["pts"] == [[0, 0], [32, 0]] and out["l7"]["proj"] == [[32, 0], [100, 0]]
    assert out["top"]["st"] == "CAP_REACHED" and out["top"]["rem"] == 0 and out["top"]["hUsd"] == 0
    assert out["m28"]["st"] == "CAP_REACHED" and out["m28"]["rem"] == 0 and out["m28"]["tag"] == "28d Cap" and out["m28"]["reason"] == "28d budget exhausted"
    assert out["mid"]["st"] == "CAP_REACHED" and out["mid"]["rem"] == 0
    assert out["mid"]["pts"][-1] == [50, 0] and out["mid"]["proj"] == [[50, 0], [100, 0]]
    assert out["chartActual"] == [[0, 0], [40, 0]] and out["chartProj"] == [[40, 0], [100, 0]]


def test_v544_pool_headroom_and_top_pill_alignment(tmp_path: Path) -> None:
    """Verify top navigation pill, pool popover, cockpit fallback, and Tile 3 Pool Headroom agree on min(5h, 7d) + (7d)/wk tags."""
    body = """
    mkEl("v9PoolJumpBtn", "button");
    window.V9.state = { demoMode: false, sessionUnlocked: true, passphrase: "x" };
    const r5h = new Date(Date.now() + 3 * 3600e3 + 5 * 60e3).toISOString();
    const r7d = new Date(Date.now() + 4 * 86400e3 + 1800e3).toISOString();
    const bnd = {
      quota_and_pools: {
        live_quota: { state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 12 },
        pools: {
          google: { bucket_5h: { remaining_pct: 98, has_active_reset: true, reset_time: r5h }, bucket_weekly: { remaining_pct: 79, has_active_reset: true, reset_time: r7d } },
          claude: { bucket_5h: { remaining_pct: 95, has_active_reset: true, reset_time: r5h }, bucket_weekly: { remaining_pct: 95, has_active_reset: true, reset_time: r7d } },
        },
      },
      gemini_api_budget: {
        configured: true, state: "Cap Reached", spend_cap_reached: true,
        spend_cap_latch: { active: true, is_capped: true, reset_time: "2027-01-01T00:00:00Z" },
        windows: { "5h": { limit_usd: 10, spent_usd: 0 }, "7d": { limit_usd: 50, spent_usd: 0 } },
      },
    };
    const popSum = window.V9.PoolPopover.resolvePoolSummary(bnd, null);
    const popHtml = window.V9.PoolPopover.renderPopoverHtml(bnd, null);
    window.V9.PoolPopover.syncPill(bnd, null, { unlocked: true });
    const pillTitle = document.getElementById("v9PoolJumpBtn").getAttribute("title") || "";
    const tile = window.V9.QuotaCards.buildModelFromBundle(bnd, "steps").headroom;

    // Fallback path in CockpitNav when PoolPopover is absent
    const savedPop = window.V9.PoolPopover;
    delete window.V9.PoolPopover;
    window.V9.state.bundle = bnd;
    window.V9.CockpitNav.syncChrome({ reason: "test" });
    const navSum = { text: document.getElementById("v9PoolJumpBtn").textContent || "" };
    window.V9.PoolPopover = savedPop;

    // Boot summary symmetry check + 28d Cap check
    const bootDoc = {
      quota_summary: {
        google_5h_rem: 98, google_7d_rem: 79, partner_5h_rem: 100, partner_7d_rem: 88,
        google_5h_reset_time: r5h, partner_5h_reset_time: r5h, api_cap_reached: true,
      },
    };
    const bootPop = window.V9.PoolPopover.resolvePoolSummary(null, bootDoc);
    const bootTile = window.V9.QuotaCards.buildModelFromBoot(bootDoc).headroom;

    const bnd28 = {
      quota_and_pools: {
        live_quota: { state: "LIVE", ls_alive: true, is_fresh: true },
        pools: { google: { bucket_5h: { remaining_pct: 90, has_active_reset: true, reset_time: r5h }, bucket_weekly: { remaining_pct: 90, has_active_reset: true, reset_time: r7d } }, claude: { bucket_5h: { remaining_pct: 100 }, bucket_weekly: { remaining_pct: 100 } } },
      },
      gemini_api_budget: { configured: true, state: "Active", windows: { "28d": { limit_usd: 25, spent_usd: 25, headroom_usd: 0 } } },
    };
    const cap28Tile = window.V9.QuotaCards.buildModelFromBundle(bnd28, "steps").headroom;
    const cap28Pop = window.V9.PoolPopover.resolvePoolSummary(bnd28, null);

    console.log(JSON.stringify({ popSum, popHtml, pillTitle, tile, navSum, bootPop, bootTile, cap28Tile, cap28Pop }));
    """
    out = _run_node(
        tmp_path,
        "test_headroom_align.cjs",
        ["v9_ui_shared.js", "v9_state.js", "v9_pacer_math.js", "v9_cockpit_nav.js", "v9_pool_popover.js", "v9_quota_cards.js"],
        body,
    )
    assert out["popSum"]["gTxt"] == "79% (7d)" and out["popSum"]["shortIdeText"] == "Gem 79% wk \u00b7 Prt 95%" and out["popSum"]["microIdeText"] == "G 79% wk \u00b7 P 95%"
    assert out["popSum"]["pTxt"] == "95%" and out["popSum"]["apiCap"] is True
    assert "Provider monthly spend cap latched" in out["popSum"]["apiCapReason"]
    assert "Provider monthly spend cap latched" in out["pillTitle"]
    assert "98% 5h" in out["popHtml"] and "79% 7d" in out["popHtml"] and "7d reset in" in out["popHtml"]
    assert out["tile"]["valText"] == "Gemini 79% (7d) \u00b7 Partner 95%"
    assert out["tile"]["shortValText"] == "Gemini 79% wk \u00b7 Partner 95%"
    assert out["tile"]["pillText"] == "API Cap"
    assert "5h 98%" in out["tile"]["subtext"] and "7d 79%" in out["tile"]["subtext"] and "4d" in out["tile"]["subtext"] and "Provider Cap" in out["tile"]["subtext"]
    assert "Provider monthly spend cap latched" in out["tile"]["pillAria"]
    assert "G 79% (7d)" in out["navSum"]["text"] and "P 95%" in out["navSum"]["text"] and "0% Cap Reached" in out["navSum"]["text"]
    assert out["bootPop"]["gTxt"] == "79% (7d)" and out["bootPop"]["pTxt"] == "88% (7d)"
    assert out["bootTile"]["valText"] == "Gemini 79% (7d) \u00b7 Partner 88% (7d)"
    assert "28d Cap" in out["cap28Tile"]["subtext"] and "28d budget exhausted" in out["cap28Tile"]["pillAria"]
    assert out["cap28Pop"]["apiCapScope"] == "28d Cap" and "28d budget exhausted" in out["cap28Pop"]["apiCapReason"]


def test_v544_sentinel_p1_edge_cases(tmp_path: Path) -> None:
    """Verify P1 edge cases caught in dual review: bundle quota_summary cap, 5h-only cap isolation, stale closed_at, and boot 7d resets."""
    body = """
    const pm = window.V9.PacerMath, pop = window.V9.PoolPopover, qc = window.V9.QuotaCards;
    const future7d = new Date(Date.now() + 5 * 86400e3).toISOString();
    const staleOld = new Date(Date.now() - 20 * 86400e3).toISOString();
    const r7d = new Date(Date.now() + 4 * 86400e3 + 1800e3).toISOString();

    // 1. Stale prior-window closed_at must NOT fabricate mid-window refill start X
    const mStaleClosed = pm.computeIdePacerModel("7d", "google", null, {
      quota_and_pools: {
        pools: { google: { bucket_weekly: { remaining_pct: 79, elapsed_pct: 30, has_active_reset: true, reset_time: future7d } }, claude: {} },
        pacer_summary: { buckets: { google_weekly: { remaining_pct: 79, elapsed_pct: 30, early_refill_detected: true, reset_time: future7d, active_curve: [{ elapsed_pct: 30, remaining_pct: 79 }], closed_cycles: [{ early_refill: true, closed_at: staleOld, closed_elapsed_pct: 12 }] } } },
      },
    });

    // 2. 5h-only window cap_reached must clamp 5h without leaking into uncapped 7d
    const win5OnlyBnd = {
      gemini_api_budget: {
        configured: true, state: "Active",
        windows: { "5h": { limit_usd: 10, spent_usd: 10, headroom_usd: 0, elapsed_pct: 40, cap_reached: true }, "7d": { limit_usd: 50, spent_usd: 10, headroom_usd: 40, elapsed_pct: 20 } },
      },
    };
    const m5Only5 = pm.computeApiPacerModel("5h", null, win5OnlyBnd);
    const m5Only7 = pm.computeApiPacerModel("7d", null, win5OnlyBnd);

    // 3. Budget under quota_and_pools.gemini_api_budget + series point beyond elPct ignored
    const qapBnd = {
      quota_and_pools: {
        gemini_api_budget: {
          configured: true, state: "Cap Reached", spend_cap_reached: true,
          windows: { "5h": { limit_usd: 20, spent_usd: 0, elapsed_pct: 35, series: [{ elapsed_pct: 60, remaining_pct: 50 }] } },
        },
      },
    };
    const mQap = pm.computeApiPacerModel("5h", null, qapBnd);

    // 4. Bundle-only api_cap_reached in PoolPopover + boot 7d reset + g5r=null Partner subtext
    const popBunOnly = pop.resolvePoolSummary({ quota_summary: { api_cap_reached: true } }, null);
    const boot7dTile = qc.buildModelFromBoot({ quota_summary: { google_5h_rem: 100, google_7d_rem: 80, google_7d_reset_time: r7d, standby_google: true } }).headroom;
    const nullG5Tile = qc.buildModelFromBundle({ quota_and_pools: { live_quota: { state: "LIVE", ls_alive: true, is_fresh: true }, pools: { google: { bucket_5h: null, bucket_weekly: { remaining_pct: 100 } }, claude: { bucket_5h: { remaining_pct: 40, has_active_reset: true, reset_time: r7d }, bucket_weekly: { remaining_pct: 80 } } } } }, "steps").headroom;

    console.log(JSON.stringify({ stalePts: mStaleClosed.activePts, m5Only5, m5Only7, mQap, popBunOnly, boot7dTile, nullG5Tile }));
    """
    out = _run_node(tmp_path, "test_p1_edges.cjs", ["v9_ui_shared.js", "v9_state.js", "v9_pacer_math.js", "v9_cockpit_nav.js", "v9_pool_popover.js", "v9_quota_cards.js"], body)
    assert out["stalePts"] == [[0, 100], [30, 79]]
    assert out["m5Only5"]["state"] == "CAP_REACHED" and out["m5Only5"]["curRem"] == 0 and out["m5Only5"]["capTag"] == "5h Cap"
    assert out["m5Only7"]["state"] == "ACTIVE" and out["m5Only7"]["curRem"] == 80 and out["m5Only7"]["headroomUsd"] == 40
    assert out["mQap"]["state"] == "CAP_REACHED" and out["mQap"]["limitUsd"] == 20 and out["mQap"]["activePts"] == [[0, 0], [35, 0]]
    assert out["popBunOnly"]["apiCap"] is True
    assert "4d" in out["boot7dTile"]["subtext"]
    assert "5h 40%" in out["nullG5Tile"]["subtext"]



def test_v544_version_metadata_and_bundle_parity() -> None:
    """Verify Release 5.6.3 version parity across package, docs, PWA shell, and demo snapshot."""
    assert agy_nexus.__version__ == "5.6.6"
    assert 'version = "5.6.6"' in (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    srv = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert srv["version"] == "5.6.6" and srv["packages"][0]["identifier"] == "ghcr.io/frankxlt/agy-nexus-mcp:5.6.6"
    ch = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [5.6.6]" in ch and "## [5.6.1]" in ch and "## [5.6.0]" in ch and "## [5.5.3]" in ch and "## [5.5.2]" in ch and ch.index("## [5.6.6]") < ch.index("## [5.6.1]") < ch.index("## [5.6.0]") < ch.index("## [5.5.3]") < ch.index("## [5.5.2]") < ch.index("## [5.4.3]")
    rm = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    assert "### NEXUS-5.6.5" in rm and "Shipped (`v5.6.5`)" in rm
    assert "### NEXUS-5.6.1" in rm and "Shipped (`v5.6.1`)" in rm
    assert "### NEXUS-5.5.3" in rm and "Shipped (`v5.5.3`)" in rm
    assert "### NEXUS-5.5.2" in rm and "Shipped (`v5.5.2`)" in rm
    wf = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    assert "v5.6.6" in wf
    assert 'CACHE_NAME = "agy-nexus-v5.6.6"' in (WEB_DIR / "sw.js").read_text(encoding="utf-8")
    live_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert live_html == (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert '<span id="v9AboutInstalled">5.6.6</span>' in live_html and "?v=5.6.6" in live_html
    assert 'version: "5.6.6"' in (WEB_DIR / "demo_snapshot.js").read_text(encoding="utf-8")
