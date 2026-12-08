#!/usr/bin/env python3
"""Regression & UI unit tests for v5.0.0 Compact 4-Tile USD Billing Summary & 5-Column Additive Tier Table."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
from typing import Any

from agy_nexus import model_pricing, polyglot_outline

REPO_ROOT = Path(__file__).resolve().parent.parent
V9_DIR = REPO_ROOT / "web" / "v9"


def _run_node_v9(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    script_path = tmp_path / name
    prelude = f"""
const fs = require("fs");
const vm = require("vm");
const elems = {{}};
const listeners = {{}};
function makeClassList(el) {{
  return {{
    _set: new Set(),
    add(...xs) {{ xs.forEach((x) => this._set.add(x)); el.className = Array.from(this._set).join(" "); }},
    remove(...xs) {{ xs.forEach((x) => this._set.delete(x)); el.className = Array.from(this._set).join(" "); }},
    toggle(x, f) {{
      if (f === undefined) {{ if (this._set.has(x)) this._set.delete(x); else this._set.add(x); }}
      else if (f) this._set.add(x); else this._set.delete(x);
      el.className = Array.from(this._set).join(" ");
      return this._set.has(x);
    }},
    contains(x) {{ return this._set.has(x); }},
  }};
}}
function mkEl(id, tag = "div") {{
  if (id && elems[id]) return elems[id];
  const attrs = {{}}, el = {{
    id, tagName: tag.toUpperCase(), _html: "", textContent: "", value: "",
    className: "", style: {{}}, dataset: {{}}, hidden: false,
    setAttribute(k, v) {{ attrs[k] = String(v); }},
    getAttribute(k) {{ return k in attrs ? attrs[k] : null; }},
    addEventListener(ev, fn) {{ (el._ev[ev] = el._ev[ev] || []).push(fn); }},
    click() {{ (el._ev.click || []).forEach((fn) => fn()); }},
    querySelector(sel) {{
      if (sel === ".v9-billing-toggle-btn") {{
        const m = /data-count="(\\d+)"[^>]*>([^<]+)<\\/button>/.exec(el._html);
        if (!m) return null;
        if (!el._toggleBtn) {{
          el._toggleBtn = mkEl("dyn_toggle", "button");
          el._toggleBtn.dataset.count = m[1];
          el._toggleBtn.setAttribute("aria-expanded", "false");
        }}
        return el._toggleBtn;
      }}
      return null;
    }},
    querySelectorAll(sel) {{
      if (sel === "tr.v9-billing-inactive-row") {{
        if (!el._inactiveRows) {{
          const matches = Array.from(el._html.matchAll(/id="(v9-billing-inactive-\\d+)"/g));
          el._inactiveRows = matches.map((m) => {{ const r = mkEl(m[1], "tr"); r.hidden = true; return r; }});
        }}
        return el._inactiveRows;
      }}
      return [];
    }},
    _ev: {{}},
  }};
  el.classList = makeClassList(el);
  Object.defineProperty(el, "innerHTML", {{
    get() {{ return el._html; }},
    set(v) {{ el._html = String(v ?? ""); el._toggleBtn = null; el._inactiveRows = null; }},
  }});
  if (id) elems[id] = el;
  return el;
}}
const store = {{}};
const ctx = {{
  console, Math, Number, String, Array, Object, Set, Map, JSON, Date, RegExp, Error,
  URLSearchParams, WeakMap, WeakSet,
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  location: {{ pathname: "/web/", search: "", hash: "#analytics", href: "http://localhost/web/", origin: "http://localhost", hostname: "localhost" }},
  history: {{ replaceState() {{}} }},
  getComputedStyle: () => ({{ getPropertyValue: () => "" }}),
  CustomEvent: function(type, init) {{ this.type = type; this.detail = init && init.detail; }},
  addEventListener(ev, fn) {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
  dispatchEvent(ev) {{ (listeners[ev.type] || []).forEach((fn) => fn(ev)); }},
  document: {{
    readyState: "complete",
    documentElement: {{ dataset: {{ theme: "white" }}, setAttribute() {{}}, getAttribute: () => "white" }},
    getElementById: (id) => elems[id] || mkEl(id),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {{}},
  }},
}};
ctx.window = ctx.globalThis = ctx;
for (const rel of {json.dumps(files)}) {{
  vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + rel, "utf8"), ctx);
}}
const V9 = ctx.AgyV9;
{body}
"""
    script_path.write_text(prelude, encoding="utf-8")
    proc = subprocess.run(["node", str(script_path)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node script failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout)


def test_v500_billing_ui_budgets_css_and_mobile_columns() -> None:
    """Verify <=280L/<=420L/<=500L budgets, <=100L functions, 0 !important, 0 pictographs, and 390px table CSS."""
    math_txt = (V9_DIR / "v9_billing_math.js").read_text(encoding="utf-8")
    bill_txt = (V9_DIR / "v9_billing.js").read_text(encoding="utf-8")
    an_css = (V9_DIR / "v9_analytics.css").read_text(encoding="utf-8")

    assert len(math_txt.splitlines()) <= 280
    assert len(bill_txt.splitlines()) <= 420
    assert len(an_css.splitlines()) <= 500

    pictograph_re = re.compile(r"[🔒✦⬇◀▶✓✕\U0001F300-\U0001FAFF]")
    for label, txt in (("v9_billing_math.js", math_txt), ("v9_billing.js", bill_txt), ("v9_analytics.css", an_css)):
        assert "!important" not in txt, f"!important found in {label}"
        assert not pictograph_re.search(txt), f"Pictograph/emoji found in {label}"
        assert "quota pacing" not in txt.lower(), f"Banned phrase in {label}"
    for label, txt in (("v9_billing_math.js", math_txt), ("v9_billing.js", bill_txt)):
        assert "2000" not in txt and "2,000" not in txt and "CAPACITY_20X" not in txt, f"$2,000 fallback found in {label}"

    for label, txt in (("v9_billing_math.js", math_txt), ("v9_billing.js", bill_txt)):
        _s, _f, syms = polyglot_outline.outline_code(".js", txt.splitlines())
        assert not any(int(sym.get("lines") or 0) > 100 for sym in syms), f"Function >100L in {label}: {syms}"

    bill_css = (V9_DIR / "v9_billing_client.css").read_text(encoding="utf-8")
    assert ".v9-billing-kpis" not in an_css
    assert ".v9-billing-status-bar" not in an_css
    assert ".v9-plan-compare-details" in an_css
    assert re.search(r"#v9BillingKpiGrid\s*\{[^}]*grid-template-columns:\s*repeat\(4,\s*minmax\(0,\s*1fr\)\)", bill_css)
    assert re.search(r"@media\s*\(max-width:\s*1099px\)[\s\S]*#v9BillingKpiGrid\s*\{\s*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)", bill_css)
    assert re.search(r"@media\s*\(max-width:\s*639px\)[\s\S]*#v9BillingKpiGrid\s*\{\s*grid-template-columns:\s*minmax\(0,\s*1fr\)", bill_css)
    assert "table.v9-table.v9-billing-table { table-layout: fixed; inline-size: 100%; }" in an_css
    assert ".v9-billing-table td:first-child { min-inline-size: 0; white-space: normal; }" in an_css
    assert "9.25rem" not in an_css
    assert "#v9BillingCard, #v9BillingBody { block-size: auto; min-block-size: 0; max-block-size: none; overflow: visible; }" in an_css
    for col_cls in (".v9-bill-col-tier", ".v9-bill-col-plan", ".v9-bill-col-credits", ".v9-bill-col-api", ".v9-bill-col-total"):
        assert col_cls in an_css
    assert re.search(r"@media \(max-width:\s*639px\)[\s\S]*\.v9-stage \.v9-billing-table td:first-child \.v9-cell-main \{ white-space: normal; \}", an_css)


def test_v500_billing_4tile_usd_strip_and_5col_additive_table(tmp_path: Path) -> None:
    """Verify Net Savings vs API tile 4, single header USD badge, monthly columns, no ~$0, — unavailable, and fmtClock drift."""
    splits = [
        {"model_key": "carbon", "est_cost_usd": 120.0},
        {"model_key": "hydrogen", "est_cost_usd": 180.0},
    ]
    quota = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 50.0}}}}
    bc = model_pricing.build_billing_comparison(
        300_000_000,
        340_000_000,
        window_days=30,
        active_days=15,
        active_profile="ultra-20x",
        model_token_splits=splits,
        quota_info=quota,
        credits_purchased_usd=25.50,
        effective_plan_cost_usd=149.99,
        api_metered_usd=12.25,
        drift_status={"status": "OK", "checked_at": "2026-12-05T01:45:00Z", "drift_count": 0, "summary": "0 drift findings"},
    )
    bundle = {
        "period": {"timeframe": "month", "horizon_mode": "to_date", "total_days": 30, "active_days": 15},
        "kpis": {"active_days": 15, "window_cost_usd": 300.0},
        "quota_and_pools": {"active_tier_profile": "ultra-20x"},
        "billing_comparison": bc,
    }
    bc_qtd = model_pricing.build_billing_comparison(
        900_000_000,
        900_000_000,
        window_days=90,
        active_days=45,
        active_profile="ultra-20x",
        quota_info=quota,
    )
    bundle_qtd = {
        "period": {"timeframe": "quarter", "horizon_mode": "to_date", "total_days": 90, "active_days": 45},
        "kpis": {"active_days": 45, "window_cost_usd": 900.0},
        "quota_and_pools": {"active_tier_profile": "ultra-20x"},
        "billing_comparison": bc_qtd,
    }
    bc_unavail = model_pricing.build_billing_comparison(
        200_000_000,
        200_000_000,
        window_days=30,
        active_days=10,
        active_profile="ultra-20x",
        quota_info=None,
        api_metered_usd=0.0,
        drift_status={"status": "DRIFT_DETECTED", "checked_at": "2026-12-05T02:15:00Z", "drift_count": 1, "summary": "Rate drift", "findings": [{"detail": "Carbon rate changed"}]},
    )
    bundle_unavail = {
        "period": {"timeframe": "month", "horizon_mode": "to_date", "total_days": 30, "active_days": 10},
        "kpis": {"active_days": 10, "window_cost_usd": 200.0},
        "quota_and_pools": {"active_tier_profile": "ultra-20x"},
        "model_drift_status": {"status": "DRIFT_DETECTED", "checked_at": "2026-12-05T02:15:00Z", "drift_count": 1, "summary": "Rate drift", "findings": [{"detail": "Carbon rate changed"}]},
        "billing_comparison": bc_unavail,
    }
    body = f"""
const billTitle = mkEl("v9BillingTitle", "h2");
billTitle.textContent = "Tier Billing";
const billBody = mkEl("v9BillingBody"), billSub = mkEl("v9BillingSub"), billFoot = mkEl("v9BillingFoot");
const kpiGrid = mkEl("v9BillingKpiGrid"), clientHost = mkEl("v9ClientBillingHost");
const clockCalls = [];
V9.fmtClock = (raw) => {{ clockCalls.push(String(raw)); return String(raw).slice(11, 16); }};
V9.BillingClient.render({json.dumps(bundle)});
V9.Billing.renderBillingCard({json.dumps(bundle)});
V9.Billing.renderBillingCard({json.dumps(bundle)});
const kpiHtml = kpiGrid.innerHTML, clientHtml = clientHost.innerHTML;
const titleHtml = billTitle.innerHTML, html = billBody.innerHTML, sub = billSub.innerHTML, foot = billFoot.textContent;
V9.Billing.renderBillingCard({json.dumps(bundle_qtd)});
const htmlQtd = billBody.innerHTML;
V9.Billing.renderBillingCard({json.dumps(bundle_unavail)});
const htmlUnavail = billBody.innerHTML, subUnavail = billSub.innerHTML, footUnavail = billFoot.textContent;
const zeroEstAuto = V9.Billing.renderTierRow({{ id: "pro", label: "Pro", plan_monthly_usd: 19.99, credits_per_month_usd: 0, api_overage_per_month_usd: 0, grand_total_per_month_usd: 19.99 }}, false, {{ usdStyle: "auto" }}, -1);
const zeroEstCents = V9.Billing.renderTierRow({{ id: "pro", label: "Pro", plan_monthly_usd: 19.99, credits_per_month_usd: 0, api_overage_per_month_usd: 0, grand_total_per_month_usd: 19.99 }}, false, {{ usdStyle: "cents" }}, -1);
console.log(JSON.stringify({{ kpiHtml, clientHtml, titleHtml, html, sub, foot, clockCalls, htmlQtd, htmlUnavail, subUnavail, footUnavail, zeroEstAuto, zeroEstCents }}));
"""
    out = _run_node_v9(
        tmp_path,
        "v500_billing_4x5.cjs",
        ["v9_state.js", "v9_billing_math.js", "v9_billing.js", "v9_billing_pool_chart.js", "v9_billing_client.js"],
        body,
    )
    kpi_html = out["kpiHtml"]
    html = out["html"]

    # Top #v9BillingKpiGrid renders 4 KPI tiles matching Subscription Break-Even status bar to the exact cent
    kpi_tiles = re.findall(r'data-billing-kpi="([^"]+)"', kpi_html)
    assert kpi_tiles == ["retail", "actual", "savings", "burn"]
    for label in ("API Retail Equivalent", "Your Actual Spend", "Net Savings vs API", "Metered API Burn"):
        assert label in kpi_html
    assert 'data-mult-ok="true"' in kpi_html
    assert "40% saved" in kpi_html and "+$124.51" in kpi_html
    assert "$312.25" in kpi_html and "$187.74" in kpi_html
    assert "Plan $149.99 + Credits $25.50 + API $12.25" in kpi_html
    assert kpi_html.count("v9-billing-usd-badge") == 0
    assert not any(sym in kpi_html for sym in ("€", "£", "¥", "₹", "EUR", "GBP", "JPY"))

    # #v9BillingBody omits retired .v9-billing-status-bar / .v9-billing-mult-pill & drift (drift moved to Price Book button)
    assert "v9-billing-kpi" not in html and "v9-billing-kpis" not in html
    assert "v9-billing-status-bar" not in html and ".v9-billing-status-bar" not in html and "v9-billing-mult-pill" not in html
    for dropped in ("Local Calibrator", "Standard Rate Value", "Token Billing Split", "Tokens / Std $", "Clean Seam Avg", "Est. API Retail"):
        assert dropped not in html and dropped not in kpi_html
    assert out["titleHtml"].count("v9-billing-usd-badge") == 1
    assert ">USD<" in out["titleHtml"]
    assert html.count("v9-billing-usd-badge") == 0
    assert not any(sym in html for sym in ("€", "£", "¥", "₹", "EUR", "GBP", "JPY"))
    assert out["sub"] == "" and out["subUnavail"] == "" and out["footUnavail"] == ""

    # Collapsed <details class="v9-plan-compare-details"> (no open attr by default) splits active vs compare tables
    details_m = re.search(r'<details\s+class="v9-plan-compare-details"([^>]*)>', html)
    assert details_m and "open" not in details_m.group(1)
    assert "<summary>Compare other plans (3)</summary>" in html
    active_html, compare_html = html.split('<details class="v9-plan-compare-details"', 1)
    assert 'data-v9-table="billing_tiers"' in active_html
    assert 'data-v9-table="billing_tiers_compare"' in compare_html

    # 5-column additive tier table headers with responsive desktop/mobile spans
    ths_html = re.findall(r"<th[^>]*>([\s\S]*?)</th>", active_html)
    assert len(ths_html) == 5
    desktop_ths = [re.sub(r'<span class="v9-show-(?:narrow|sm)">[\s\S]*?</span>', "", h) for h in ths_html]
    assert [re.sub(r"<[^>]+>", "", h).strip() for h in desktop_ths[:4]] == ["Tier &amp; Quota Load", "Plan", "+ Credits", "+ API"]
    assert re.sub(r"<[^>]+>", "", desktop_ths[4]).strip() == "Grand Total per Month"
    assert "Grand Total per Month" in ths_html[4] and "Total per Mo" in ths_html[4]
    assert re.findall(r'<span class="v9-hide-narrow[^"]*">([^<]+)</span>', "".join(ths_html)) == [
        "Tier &amp; Quota Load",
        "+ Credits",
        "+ API",
        "Grand Total per Month",
    ]
    assert re.findall(r'<span class="v9-show-narrow">([^<]+)</span>', "".join(ths_html)) == ["Tier", "+Cr", "+API", "Total"]
    assert active_html.count("<col class=") == 5
    assert len(re.findall(r"<th[^>]*>([\s\S]*?)</th>", compare_html)) == 5
    assert compare_html.count("<col class=") == 5

    # Active tier table: 1 active row with data-current="true", Current pill, 5 columns, NO ~ prefix
    active_rows = [r for r in re.findall(r"<tr\b([^>]*)>([\s\S]*?)</tr>", active_html) if "<td" in r[1]]
    assert len(active_rows) == 1
    cur_rows = [r for r in active_rows if 'data-current="true"' in r[0]]
    assert len(cur_rows) == 1

    cur_attrs, cur_cells = cur_rows[0]
    assert 'data-tier-id="google_ai_ultra_20x"' in cur_attrs
    assert '<span class="v9-tier-cur-pill">Current</span>' in cur_cells
    assert "~" not in cur_cells
    assert "50% load" in cur_cells
    assert len(re.findall(r"<td[^>]*>([\s\S]*?)</td>", cur_cells)) == 5
    for exact_val in ("$149.99", "$25.50", "$12.25", "$187.74"):
        assert exact_val in cur_cells

    # Compare table: 3 data-current="false" rows with quota_load_pct + exact Plan + ~ prefix on non-zero Credits, API, Grand Total
    compare_rows = [r for r in re.findall(r"<tr\b([^>]*)>([\s\S]*?)</tr>", compare_html) if "<td" in r[1]]
    assert len(compare_rows) == 3
    est_rows = [r for r in compare_rows if 'data-current="false"' in r[0]]
    assert len(est_rows) == 3
    est_joined = "\n".join(c for _, c in est_rows)
    for load_lbl in ("200% load", "1000% load", "5000% load"):
        assert load_lbl in est_joined
    for _attrs, cells in est_rows:
        tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", cells)
        assert len(tds) == 5
        assert "~" not in tds[1], f"Plan column should not have ~: {tds[1]}"
        assert tds[2].startswith("~") and tds[3].startswith("~") and ">~" in tds[4]

    # Zero cells never receive ~ prefix
    assert "~$0" not in out["zeroEstAuto"] and ">$0<" in out["zeroEstAuto"]
    assert "~$0.00" not in out["zeroEstCents"] and ">$0.00<" in out["zeroEstCents"]

    # QTD (months_factor=3.0) table renders monthly-normalized columns ($199.99, ~$110, ~$209.99), not 3-mo totals
    qtd_active, qtd_compare = out["htmlQtd"].split('<details class="v9-plan-compare-details"', 1)
    assert "$599.97" not in out["htmlQtd"] and "$330" not in out["htmlQtd"]
    assert "$199.99" in qtd_active and "~$110" in qtd_compare and "~$209.99" in qtd_compare

    # Unavailable spillover renders Quota N/A and — on non-active tiers inside compare table without ~
    unavail_compare = out["htmlUnavail"].split('<details class="v9-plan-compare-details"', 1)[1]
    unavail_rows = [r for r in re.findall(r"<tr\b([^>]*)>([\s\S]*?)</tr>", unavail_compare) if "<td" in r[1]]
    unavail_est = [r for r in unavail_rows if 'data-current="false"' in r[0]]
    assert len(unavail_est) == 3
    for _attrs, cells in unavail_est:
        assert "Quota N/A" in cells and "~" not in cells
        tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", cells)
        assert tds[2] == "—" and tds[3] == "—" and ">—<" in tds[4]


def test_v500_billing_live_settings_overrides_usd_style_and_standalone_fallback(tmp_path: Path) -> None:
    """Verify V9.getBillingOverrides live reactivity, explicit $0 plan, usdStyle modes, Inactive toggle, and standalone fallback."""
    bc = model_pricing.build_billing_comparison(
        150_000_000,
        150_000_000,
        window_days=30,
        active_days=10,
        active_profile="ultra-20x",
        api_metered_usd=10.0,
    )
    bc["tiers"].append({"id": "legacy_tier", "label": "Legacy Plan", "monthly_usd": 9.99, "is_inactive": True})
    bundle = {
        "period": {"timeframe": "month", "horizon_mode": "to_date", "total_days": 30, "active_days": 10},
        "kpis": {"active_days": 10, "window_cost_usd": 150.0},
        "quota_and_pools": {"active_tier_profile": "ultra-20x"},
        "billing_comparison": bc,
    }
    body = f"""
const billBody = mkEl("v9BillingBody");
let activeOvr = null;
let fmtCalls = 0;
const origFmtUsd = V9.fmtUsd;
V9.fmtUsd = (val, opts) => {{ fmtCalls += 1; return origFmtUsd(val, opts); }};
V9.getBillingOverrides = () => activeOvr;
const bundle = {json.dumps(bundle)};
V9.state.bundle = bundle;

// 1. Initial render from backend ($199.99 plan + $0 cr + $10 api = $209.99; <1.0x vs $160 API-only)
V9.Billing.renderBillingCard(bundle);
const initialHtml = billBody.innerHTML;
const initialBreakEven = V9.BillingMath.computeBillingModel(bundle).isBreakEvenOrBetter;

// 2. Live Settings override via event without backend reload -> $120 plan + $25 cr + $10 api = $155 (>=1.0x!)
activeOvr = {{ creditsPurchasedUsd: 25, effectivePlanCostUsd: 120 }};
ctx.dispatchEvent(new ctx.CustomEvent("v9-billing-overrides-changed"));
const overriddenHtml = billBody.innerHTML;
const overriddenBreakEven = V9.BillingMath.computeBillingModel(bundle).isBreakEvenOrBetter;

// 3. Explicit 0.0 promo plan override + usdStyle='cents' & 'compact'
activeOvr = {{ creditsPurchasedUsd: 15, effectivePlanCostUsd: 0, usdStyle: "cents" }};
V9.Billing.renderBillingCard(bundle);
const zeroPlanCentsHtml = billBody.innerHTML;

const compactZero = V9.BillingMath.fmtBillingUsd(150, {{ usdStyle: "compact" }});
const centsZero = V9.BillingMath.fmtBillingUsd(150, {{ usdStyle: "cents" }});
delete V9.fmtUsd;
const fallbackUsd = V9.BillingMath.fmtBillingUsd(42.5, {{ usdStyle: "auto" }});

// 4. Toggle Inactive Tiers (1)
const toggleBtn = billBody.querySelector(".v9-billing-toggle-btn");
const rowsBefore = billBody.querySelectorAll("tr.v9-billing-inactive-row").map((r) => r.hidden);
toggleBtn.click();
const rowsAfter = billBody.querySelectorAll("tr.v9-billing-inactive-row").map((r) => r.hidden);

console.log(JSON.stringify({{
  fmtCalls, initialHtml, overriddenHtml, zeroPlanCentsHtml,
  initialBreakEven, overriddenBreakEven,
  compactZero, centsZero, fallbackUsd, rowsBefore, rowsAfter,
  toggleTextAfter: toggleBtn.textContent,
}}));
"""
    out = _run_node_v9(tmp_path, "v500_overrides.cjs", ["v9_state.js", "v9_billing_math.js", "v9_billing.js"], body)

    assert out["fmtCalls"] > 0
    assert "$209.99" in out["initialHtml"] and out["initialBreakEven"] is False
    assert "$155" in out["overriddenHtml"] and "$25.00" in out["overriddenHtml"] and out["overriddenBreakEven"] is True
    assert "$209.99" not in out["overriddenHtml"]

    # Explicit $0.00 promo plan honored in both Your Actual Spend and CURRENT row
    assert "$25.00" in out["zeroPlanCentsHtml"]
    assert "$0.00" in out["zeroPlanCentsHtml"]
    assert out["compactZero"] == "$150"
    assert out["centsZero"] == "$150.00"
    assert out["fallbackUsd"] == "$42.50"

    assert out["rowsBefore"] == [True]
    assert out["rowsAfter"] == [False]
    assert "Inactive Tiers (1)" in out["toggleTextAfter"]

    # 5. Standalone fallback check: v9_billing.js WITHOUT v9_billing_math.js and WITHOUT V9.fmtUsd
    standalone_body = f"""
delete V9.fmtUsd;
V9.getBillingOverrides = () => ({{ creditsPurchasedUsd: 10, effectivePlanCostUsd: 100 }});
const billBody = mkEl("v9BillingBody");
V9.Billing.renderBillingCard({json.dumps(bundle)});
console.log(JSON.stringify({{ html: billBody.innerHTML, hasMath: Boolean(V9.BillingMath) }}));
"""
    standalone = _run_node_v9(tmp_path, "v500_standalone.cjs", ["v9_state.js", "v9_billing.js"], standalone_body)
    assert standalone["hasMath"] is False
    assert "$120.00" in standalone["html"] and "$10.00" in standalone["html"]
    assert 'data-current="true"' in standalone["html"]
