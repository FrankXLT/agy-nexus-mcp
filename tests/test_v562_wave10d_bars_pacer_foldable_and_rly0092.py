#!/usr/bin/env python3
"""tests/test_v562_wave10d_bars_pacer_foldable_and_rly0092.py -- Hermetic Wave 10D regression suite."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, V9_DIR, SCRIPTS_DIR = REPO_ROOT / "src", REPO_ROOT / "web" / "v9", REPO_ROOT / "scripts"
for p in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from agy_nexus import cost_ledger, cost_ledger_slots as slots, gemini_budget, gemini_spend_latch as gsl  # noqa: E402
from agy_nexus.handoff_templates import build_execution_lifecycle_footer, build_existing_session_lifecycle_text  # noqa: E402
from agy_nexus.role_aliases import CANONICAL_ROLE_SPECS  # noqa: E402
import sync_agents  # noqa: E402

_NODE_DOM_PRELUDE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, ssStore = {}, lsStore = {};
const walk = (r, out = []) => { for (const c of (r && r.children) || []) { out.push(c); walk(c, out); } return out; };
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const toks = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!toks || toks.join("") !== part) return false;
  return toks.every((t) => t.startsWith("#") ? n.id === t.slice(1) : (t.startsWith(".") ? n.classList.contains(t.slice(1)) : (t.startsWith("[") ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(t); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === t.toUpperCase())));
}
const matchesSel = (n, s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, style: {}, dataset: {},
    value: "", hidden: false, disabled: false, checked: false, open: false, isConnected: true, clientWidth: 920, clientHeight: 340, _text: "", _html: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k in attrs; }, removeAttribute(k) { delete attrs[k]; },
    appendChild(c) { if (!c) return c; c.parentElement = node; node.children.push(c); return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
    contains(c) { while (c) { if (c === node) return true; c = c.parentElement; } return false; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), head = mkEl("head", "v9Head"), docEl = mkEl("html", "");
docEl.appendChild(head); docEl.appendChild(body);
const document = {
  documentElement: docEl, head, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  querySelectorAll: (s) => walk(docEl).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
};
const mkStore = (o) => ({ get length() { return Object.keys(o).length; }, key: (i) => Object.keys(o)[i] ?? null, getItem: (k) => (k in o ? o[k] : null), setItem: (k, v) => { o[k] = String(v); }, removeItem: (k) => { delete o[k]; } });
const ctx = {
  URL, URLSearchParams, Intl, TextEncoder, TextDecoder, console, process, setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {},
  requestAnimationFrame: (cb) => { cb(); return 1; }, cancelAnimationFrame: () => {}, assert: require("node:assert/strict"),
  localStorage: mkStore(lsStore), sessionStorage: mkStore(ssStore),
  location: { search: "", hash: "#analytics", pathname: "/web/v9/", hostname: "localhost", origin: "http://localhost", assign() {} },
  history: { replaceState() {} }, innerWidth: 1440, innerHeight: 900, document,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
};
ctx.window = ctx.globalThis = ctx.ctx = ctx; ctx.body = body; ctx.V9 = ctx.AgyV9 = { state: {} };
ctx.seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
vm.createContext(ctx);
"""


def _run_node(script_body: str) -> dict[str, Any]:
    full_js = (
        f"{_NODE_DOM_PRELUDE}\n"
        f"const loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + '/' + f, 'utf8'), ctx);\n"
        f"ctx.loadV9 = loadV9;\n"
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    proc = subprocess.run(["node", "-e", full_js], capture_output=True, text=True, check=False, timeout=20)
    assert proc.returncode == 0, f"Node VM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    return json.loads(lines[-1]) if lines else {}


def _extract_media_block(css_text: str, header_fragment: str) -> str:
    idx = css_text.find(header_fragment)
    assert idx != -1, f"Missing CSS block: {header_fragment}"
    brace_start = css_text.index("{", idx)
    depth = 0
    for pos in range(brace_start, len(css_text)):
        ch = css_text[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return css_text[brace_start + 1 : pos]
    raise AssertionError(f"Unclosed CSS media block: {header_fragment}")


# --- Track 1A: Uniform barCategoryGap & MTD Auto-1d ---


def test_track1a_uniform_bar_category_gap_and_mtd_auto_1d() -> None:
    res = _run_node(
        r"""
loadV9("v9_ui_shared.js");
loadV9("v9_period_grid.js");
const out = { d2: {}, d3: {}, d4: {}, resGrid: {} };
for (const d of ["d2", "d3", "d4"]) {
  V9.state.density = d;
  document.documentElement.setAttribute("data-density", d);
  for (const n of [30, 60, 100, 110, 364]) {
    out[d][n] = V9.UiShared.resolveBarDensityStyle("#fff", n);
  }
}
const fixedNow = new Date("2026-12-20T12:00:00Z");
const mtdBundle = { period: { timeframe: "month", horizon_mode: "to_date", offset: 0, start_date: "2026-12-01", end_date: "2026-12-20" } };
for (const [label, iw, pw] of [["vp860", 860, 760], ["vp1440", 1440, 1200]]) {
  ctx.innerWidth = iw;
  out.resGrid[label] = {
    rolling: V9.PeriodGrid.defaultResolutionFor("month", "rolling", { period: { timeframe: "month", horizon_mode: "rolling" } }, pw, { nowDate: fixedNow }),
    to_date: V9.PeriodGrid.defaultResolutionFor("month", "to_date", mtdBundle, pw, { nowDate: fixedNow }),
  };
}
console.log(JSON.stringify(out));
"""
    )
    assert res["d2"]["30"]["barCategoryGap"] == "22%"
    assert res["d2"]["60"]["barCategoryGap"] == "16%"
    assert res["d2"]["110"]["barCategoryGap"] == "12%"
    assert res["d2"]["364"]["barCategoryGap"] == "0%"
    assert res["d2"]["364"]["borderWidth"] == 0
    assert res["d2"]["364"]["borderColor"] == "transparent"
    assert res["d2"]["30"]["borderWidth"] == 1

    for d in ("d3", "d4"):
        assert res[d]["30"]["barCategoryGap"] == "12%"
        assert res[d]["100"]["barCategoryGap"] == "6%"
        assert res[d]["364"]["barCategoryGap"] == "0%"
        assert res[d]["364"]["borderWidth"] == 0
        assert res[d]["364"]["borderColor"] == "transparent"

    for vp in ("vp860", "vp1440"):
        assert res["resGrid"][vp]["rolling"] == "1d"
        assert res["resGrid"][vp]["to_date"] == "1d"


# --- Track 1B: Sum-Preserving 6h Archived Ledger Slots ---


def test_track1b_sum_preserving_6h_ledger_slots(tmp_path: Path) -> None:
    weights, keys = [15, 30, 35, 20], ["00", "06", "12", "18"]
    for tot in (0, 1, 2, 3, 17, 1000, -5):
        parts = slots.split_int_by_weights(tot, weights, keys, "12")
        assert set(parts.keys()) == set(keys)
        assert sum(parts.values()) == tot

    cdata = {
        "slot_1h_steps": {
            "2026-12-18T01": 4, "2026-12-18T05": 6,
            "2026-12-18T06": 7, "2026-12-18T11": 3,
            "2026-12-18T12": 9, "2026-12-18T22": 5,
            "2026-12-18Tbad": 99, "2026-12-19T12": 11,
        },
        "day_models": {"2026-12-18": {"gemini-3-flash": 34}},
        "day_model_tokens": {"2026-12-18": {"gemini-3-flash": 10200}},
        "day_model_cost_micros": {"2026-12-18": {"gemini-3-flash": 54321}},
        "day_model_forecast_micros": {"2026-12-18": {"gemini-3-flash": 65432}},
        "day_model_token_splits": {"2026-12-18": {"gemini-3-flash": [3000, 6000, 1200]}},
    }
    assert slots.extract_day_slot_6h(cdata, "2026-12-18") == {"00": 10, "06": 10, "12": 9, "18": 5}

    entry = cost_ledger.build_conv_ledger_entry("conv-slot-1", cdata, bg_dir=tmp_path)
    assert entry["by_slot_6h"]["2026-12-18"] == {"00": 10, "06": 10, "12": 9, "18": 5}

    today_slots = slots.distribute_day_to_6h_slots(
        "2026-12-20", 17, 1003, 55555, 77777, today_iso="2026-12-20", now_hour=10,
    )
    assert [row[0] for row in today_slots] == ["2026-12-20T00", "2026-12-20T06"]
    assert sum(r[1] for r in today_slots) == 17
    assert sum(r[2] for r in today_slots) == 1003
    assert sum(r[3] for r in today_slots) == 55555
    assert sum(r[4] for r in today_slots) == 77777

    # Date-only archived ledger (no by_slot_6h): spreads across T00/T06/T12/T18 with zero drift
    ledger = {
        "conversations": {
            "arch-date-only": {
                "conversation_id": "arch-date-only",
                "title": "Date Only",
                "project_id": "p1",
                "project_name": "Proj1",
                "workspace_short": "ws1",
                "is_subagent": False,
                "mtime": 1766000000.0,
                "by_date_model": {
                    "2026-12-10": {
                        "hydrogen": {
                            "steps": 101,
                            "tokens": 40007,
                            "uncached_input_tokens": 10000,
                            "cached_input_tokens": 25000,
                            "output_tokens": 5007,
                            "cost_usd_micros": 123456,
                            "forecast_cost_usd_micros": 134567,
                        }
                    }
                },
            }
        }
    }
    agg = cost_ledger.collect_archived_ledger_totals(
        ledger, set(), "2026-12-01", "2026-12-20", bg_dir=tmp_path, today_iso="2026-12-20", now_hour=18,
    )
    slot_keys = sorted(agg["s1_tot_steps"].keys())
    assert slot_keys == ["2026-12-10T00", "2026-12-10T06", "2026-12-10T12", "2026-12-10T18"]
    assert sum(agg["s1_tot_steps"].values()) == agg["day_steps"]["2026-12-10"] == 101
    assert sum(agg["s1_tot_toks"].values()) == agg["day_tokens"]["2026-12-10"] == 40007
    assert sum(agg["s1_tot_cost"].values()) == agg["day_cost_micros"]["2026-12-10"] == 123456
    assert agg["model_forecast_micros"]["hydrogen"] == 134567


# --- Track 2A: Spend-Cap Latch Disk Persistence & Unexpired Monthly Honesty ---


def test_track2a_spend_cap_latch_persistence_and_billing_ui(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-hermetic-placeholder")
    ledger_file = tmp_path / gemini_budget.LEDGER_NAME
    dec15 = datetime(2026, 12, 15, 18, 0, 0, tzinfo=timezone.utc).timestamp()
    jan1_ep, jan1_iso = gsl.next_monthly_pst_reset_epoch(dec15)
    assert jan1_iso.startswith("2027-01-01T")

    # 1) Unexpired monthly latch stays active with cap_reset_label + pst_month_spend_usd
    with gemini_budget._locked_ledger(bg_dir=tmp_path, now=dec15) as (led, _p):
        led["entries"].append({"ts": dec15 - 300, "micros": 34_590_000, "model_key": "hydrogen"})
        gsl.set_spend_cap_latch(led, dec15, detail="429 RESOURCE_EXHAUSTED spend cap", source="test")
    st_active = gemini_budget.get_budget_status(now_ts=dec15 + 60, bg_dir=tmp_path)
    assert st_active["spend_cap_reached"] is True
    assert st_active["state"] == "Cap Reached"
    assert st_active["api_budget_ok"] is False
    assert st_active["cap_reset_label"] == "Monthly Cap \u00b7 resets Jan 1"
    assert st_active["pst_month_spend_usd"] == 34.59

    # 2) Expired latch (now >= reset_epoch) auto-clears AND persists removal to disk
    st_expired = gemini_budget.get_budget_status(now_ts=jan1_ep + 10, bg_dir=tmp_path)
    assert st_expired["spend_cap_reached"] is False
    assert st_expired["state"] == "OK"
    persisted_after_expiry = json.loads(ledger_file.read_text(encoding="utf-8"))
    assert "spend_cap_latch" not in persisted_after_expiry

    # 3) Missing/invalid reset_epoch auto-clears AND persists removal to disk
    for bad_reset in (None, "invalid-epoch", 0):
        with gemini_budget._locked_ledger(bg_dir=tmp_path, now=dec15) as (led, _p):
            led["spend_cap_latch"] = {"active": True, "reason": "bad", "reset_epoch": bad_reset}
        st_bad = gemini_budget.get_budget_status(now_ts=dec15 + 120, bg_dir=tmp_path)
        assert st_bad["spend_cap_reached"] is False
        persisted_bad = json.loads(ledger_file.read_text(encoding="utf-8"))
        assert "spend_cap_latch" not in persisted_bad

    # 4) Node VM on v9_billing_client.js: shows "Monthly Cap · resets Jan 1 ($34.59 MTD)" alongside 5h/7d
    node_res = _run_node(
        f"""
const kpiGrid = seed("div", "v9BillingKpiGrid");
const host = seed("div", "v9ClientBillingHost");
loadV9("v9_billing_client.js");
const bundle = {{
  period: {{ timeframe: "month", horizon_mode: "to_date" }},
  kpis: {{ window_tokens: 125000 }},
  billing_comparison: {{ active_profile: "ultra-20x", api_metered_usd: 34.59, tiers: {{ "ultra-20x": {{ label: "Ultra 20x", monthly_usd: 250 }} }} }},
  gemini_api_budget: {json.dumps(st_active)},
}};
V9.BillingClient.render(bundle);
console.log(JSON.stringify({{ kpiHtml: kpiGrid.innerHTML }}));
"""
    )
    html = node_res["kpiHtml"]
    assert "Monthly Cap \u00b7 resets Jan 1 ($34.59 MTD)" in html
    assert "5h " in html and "7d " in html


# --- Track 2B: 100% Standby Pacer Y-Axis Padding, Footer % & Centered Callout ---


def test_track2b_pacer_yaxis_padding_footer_pct_and_center_notice() -> None:
    res = _run_node(
        r"""
const card = seed("div", "v9LiveQuotaCard");
loadV9("v9_pacer_math.js");
loadV9("v9_burndown.js");
loadV9("v9_live_quota.js");

const futureIso = new Date(Date.now() + 2 * 3600 * 1000).toISOString();
const mkStandbyBundle = (apiBudget, extraLq = {}) => ({
  quota_and_pools: {
    live_quota: Object.assign({ state: "NOMINAL", ls_alive: true, is_fresh: true }, extraLq),
    gemini_api_budget: apiBudget,
    pools: {
      google: {
        bucket_5h: { standby: true, cycle_state: "STANDBY", remaining_pct: 100, has_active_reset: false },
        bucket_weekly: { standby: true, cycle_state: "STANDBY", remaining_pct: 100, has_active_reset: false },
      },
      claude: {
        bucket_5h: { standby: true, cycle_state: "STANDBY", remaining_pct: 100, has_active_reset: false },
        bucket_weekly: { standby: true, cycle_state: "STANDBY", remaining_pct: 100, has_active_reset: false },
      },
    },
  },
  gemini_api_budget: apiBudget,
});

const sbBundle = mkStandbyBundle({
  configured: true, state: "Cap Reached", spend_cap_reached: true,
  cap_reset_label: "Monthly Cap · resets Jan 1",
  windows: { "5h": { limit_usd: 5, spent_usd: 0, headroom_pct: 0 }, "7d": { limit_usd: 20, spent_usd: 0, headroom_pct: 0 } },
});
const opt = V9.Burndown.buildPacerChartOption("5h", null, sbBundle, { widthPx: 460 });
const svgHost = { innerHTML: "" };
V9.Burndown.renderPacerFallbackSvg(svgHost, "5h", opt);
V9.LiveQuota.render(sbBundle);
const footerStandbyCap = V9.LiveQuota.renderPoolFooterLegendHtml(sbBundle, null);
const cardHtmlStandby = card.innerHTML;
const noticeStandby = V9.Burndown.resolvePacerCenterNotice("5h", null, sbBundle, {});

const offlineBundle = mkStandbyBundle({ configured: false, state: "Not Configured" }, { state: "IDE_OFFLINE", ls_alive: false, is_fresh: false });
const noticeOffline = V9.Burndown.resolvePacerCenterNotice("5h", null, offlineBundle, {});

const activeBundle = {
  quota_and_pools: {
    live_quota: { state: "NOMINAL", ls_alive: true, is_fresh: true },
    gemini_api_budget: {
      configured: true, state: "OK", spend_cap_reached: false,
      windows: { "5h": { limit_usd: 10, spent_usd: 3.5, headroom_pct: 65 }, "7d": { limit_usd: 40, spent_usd: 8, headroom_pct: 80 } },
    },
    pools: {
      google: {
        bucket_5h: { cycle_state: "ACTIVE", remaining_pct: 42, elapsed_pct: 30, reset_time: futureIso, has_active_reset: true },
        bucket_weekly: { cycle_state: "ACTIVE", remaining_pct: 80, elapsed_pct: 20, reset_time: futureIso, has_active_reset: true },
      },
      claude: {
        bucket_5h: { cycle_state: "ACTIVE", remaining_pct: 77, elapsed_pct: 25, reset_time: futureIso, has_active_reset: true },
        bucket_weekly: { cycle_state: "ACTIVE", remaining_pct: 90, elapsed_pct: 15, reset_time: futureIso, has_active_reset: true },
      },
    },
  },
};
V9.LiveQuota.render(activeBundle);
const footerActive = V9.LiveQuota.renderPoolFooterLegendHtml(activeBundle, null);
const cardHtmlActive = card.innerHTML;
const noticeActive = V9.Burndown.resolvePacerCenterNotice("5h", null, activeBundle, {});

console.log(JSON.stringify({
  yMin: opt.yAxis.min, yMax: opt.yAxis.max, customValues: opt.yAxis.axisLabel.customValues,
  markLine: opt.series[0] && opt.series[0].markLine ? { silent: opt.series[0].markLine.silent, ys: opt.series[0].markLine.data.map((d) => d.yAxis) } : null,
  svg: svgHost.innerHTML,
  footerStandbyCap, footerActive, cardHtmlStandby, cardHtmlActive,
  noticeStandby, noticeOffline, noticeActive,
}));
"""
    )
    assert res["yMin"] == -4
    assert res["yMax"] == 104
    assert res["customValues"] == [0, 25, 50, 75, 100]
    assert res["markLine"] == {"silent": True, "ys": [0, 25, 50, 75, 100]}

    # Fallback SVG Y-range -4..104: y=0 and y=100 gridlines map strictly inside [padT=14, padT+ph=172]
    assert "0%" in res["svg"] and "100%" in res["svg"]
    y_lines = [float(m.group(1)) for m in re.finditer(r'<line x1="54" y1="([0-9.]+)" x2="464" y2="\1"[^>]*stroke-dasharray="3 3"', res["svg"])]
    assert len(y_lines) == 5
    assert 160.0 < y_lines[0] < 172.0  # 0% above bottom border
    assert 14.0 < y_lines[-1] < 25.0   # 100% below top border

    # Footer pills & center notices
    assert "100% \u00b7 Standby" in res["footerStandbyCap"]
    assert "0% \u00b7 Monthly Cap \u00b7 resets Jan 1" in res["footerStandbyCap"]
    assert "42%" in res["footerActive"] and "77%" in res["footerActive"] and "65%" in res["footerActive"]
    assert "All IDE pools at 100% standby" in res["cardHtmlStandby"]
    assert "All IDE pools at 100% standby" not in res["cardHtmlActive"]

    # Also verify reset_time-only fallback emits "0% · Cap Jan 1"
    fb_res = _run_node(
        r"""
loadV9("v9_pacer_math.js");
loadV9("v9_burndown.js");
loadV9("v9_live_quota.js");
const html = V9.LiveQuota.renderPoolFooterLegendHtml({
  quota_and_pools: { gemini_api_budget: { configured: true, spend_cap_reached: true, reset_time: "2027-01-01T08:00:00Z" } },
}, null);
console.log(JSON.stringify({ html }));
"""
    )
    assert "0% \u00b7 Cap Jan 1" in fb_res["html"]

    assert res["noticeStandby"]["kind"] == "standby"
    assert res["noticeOffline"]["kind"] == "offline"
    assert res["noticeActive"] is None


# --- Track 3: 860px Table Fit CSS & Bordered #v9AuthStatus[data-persistent="1"] Pill ---


def test_track3_860px_speed_card_css_and_persistent_auth_pill() -> None:
    speed_css = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8")
    shell_css = (V9_DIR / "v9_shell.css").read_text(encoding="utf-8")

    assert len(speed_css.splitlines()) <= 500
    assert len(shell_css.splitlines()) <= 500
    assert "!important" not in speed_css
    assert "!important" not in shell_css

    assert 'td[data-col="model"]' not in speed_css
    assert '.v9-speed-table th[data-col="dur_min"] { min-inline-size: 6.75rem; }' in speed_css

    mq_860 = _extract_media_block(speed_css, "@media (min-width: 680px) and (max-width: 1060px)")
    assert 'td[data-col="context"]' in mq_860
    assert ".v9-table.v9-speed-table th.num .v9-th-sort" in mq_860

    auth_match = re.search(r'#v9AuthStatus\[data-persistent="1"\][^{]*\{([^}]+)\}', shell_css)
    assert auth_match is not None
    auth_body = auth_match.group(1)
    assert "border:" in auth_body
    assert "background:" in auth_body and "color-mix(" in auth_body
    assert re.search(r"color:\s*color-mix\(", auth_body) is not None


# --- Track 4: Relay rly-0092 Parity & Repo Scout -> Gemini 4 Hydrogen ---


def test_track4_rly0092_repo_scout_hydrogen_and_agent_sync(tmp_path: Path) -> None:
    scout = CANONICAL_ROLE_SPECS["repo-scout"]
    assert scout["targetModel"] == "Gemini 4 Hydrogen"
    assert scout["default_model_key"] == "hydrogen"
    assert scout["effort"] == "Medium"
    assert CANONICAL_ROLE_SPECS["rapid-prototyper"]["targetModel"] == "Gemini Helium"

    footer = build_execution_lifecycle_footer("standard", "wave", "Multi-file refactor", partner_mode=False)
    existing = build_existing_session_lifecycle_text("standard", "wave", "Multi-file refactor", "Proceed.", partner_mode=False)
    for text in (footer, existing):
        assert ("3\u20136" in text) or ("3-6" in text)
        assert ("20\u201345" in text) or ("20-45" in text)
        assert "Gemini 4 Hydrogen" in text
        assert "symbol=" in text

    # Verify all 12 repo agents/*.md frontmatter fields align with CANONICAL_ROLE_SPECS
    agent_files = sorted(p for p in (REPO_ROOT / "agents").glob("*.md") if p.name.upper() != "README.MD")
    assert len(agent_files) == 12
    for af in agent_files:
        fm = af.read_text(encoding="utf-8").split("---")[1]
        spec = CANONICAL_ROLE_SPECS[af.stem]
        assert f"name: {af.stem}" in fm
        assert f'targetModel: "{spec["targetModel"]}"' in fm
        assert f'difficultyLevel: "{spec["effort"]}"' in fm

    # Hermetic sync_agents.py --check check against tmp_path target
    sync_target = tmp_path / "agents"
    sync_agents.apply_agent_sync(target_dir=sync_target)
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "sync_agents.py"), "--check", "--json", "--target-dir", str(sync_target)],
        capture_output=True, text=True, check=False, timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["overall_status"] == "SYNCED"
    assert report["synced_count"] == 12
    assert report["total"] == 12

    # Line budget check (<= 500L) across all Wave 10D files
    wave10d_files = [
        V9_DIR / "v9_ui_shared.js", V9_DIR / "v9_period_grid.js", V9_DIR / "v9_billing_client.js",
        V9_DIR / "v9_burndown.js", V9_DIR / "v9_live_quota.js", V9_DIR / "v9_speed_card.css",
        V9_DIR / "v9_shell.css", SRC_DIR / "agy_nexus" / "cost_ledger_slots.py",
        SRC_DIR / "agy_nexus" / "cost_ledger.py", SRC_DIR / "agy_nexus" / "gemini_budget.py",
        SCRIPTS_DIR / "sync_agents.py", Path(__file__),
    ]
    for fp in wave10d_files:
        line_count = len(fp.read_text(encoding="utf-8").splitlines())
        assert line_count <= 500, f"{fp} exceeds 500-line ceiling ({line_count}L)"
