#!/usr/bin/env python3
"""tests/test_v562_billing_scatter.py -- Hermetic regression suite for Wave 7 Run Cost Map (Billing Scatter)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
from typing import Any

from agy_nexus import model_pricing, selftest_runner, speed_cost, speed_horizons, speed_telemetry, web_routes
from scripts import build_web_bundles

REPO_ROOT = Path(__file__).resolve().parents[1]
V9_DIR = REPO_ROOT / "web" / "v9"
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F]")

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {};
const unesc = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID_TAGS = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","line","polygon"]);
const walk = (r, out = []) => { for (const c of (r && r.children) || []) { out.push(c); walk(c, out); } return out; };
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const toks = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!toks || toks.join("") !== part) return false;
  return toks.every((tok) => tok.startsWith("#") ? n.id === tok.slice(1) : (tok.startsWith(".") ? n.classList.contains(tok.slice(1)) : (tok.startsWith("[") ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === tok.toUpperCase())));
}
const matchesSel = (n, s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
function parseFrag(html) {
  const root = { children: [] }, stack = [root], re = /<\/?([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g; let m;
  while ((m = re.exec(html))) {
    if (m[3] !== undefined) { stack[stack.length - 1].children.push({ nodeType: 3, textContent: unesc(m[3]), children: [] }); continue; }
    const raw = m[0], tag = m[1].toLowerCase(), attrStr = m[2] || "";
    if (raw.startsWith("</")) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; } continue; }
    const el = mkEl(tag, ""), are = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g; let am;
    while ((am = are.exec(attrStr))) { if (am[1] !== "/") el.setAttribute(am[1], unesc(am[2] ?? am[3] ?? am[4] ?? "")); }
    const par = stack[stack.length - 1]; if (par.appendChild) par.appendChild(el); else par.children.push(el);
    if (!VOID_TAGS.has(tag) && !attrStr.trim().endsWith("/")) stack.push(el);
  }
  return root.children;
}
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, style: {}, dataset: {},
    value: "", hidden: false, disabled: false, isConnected: true, clientWidth: 920, clientHeight: 360, offsetWidth: 240, offsetHeight: 160, _text: "", _html: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; },
    set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseFrag(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k === "value") node.value = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k in attrs; }, removeAttribute(k) { delete attrs[k]; },
    appendChild(c) { if (!c) return c; c.parentElement = node; node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; },
    getBoundingClientRect() { return { width: node.clientWidth || 920, height: node.clientHeight || 360 }; },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", "");
const document = {
  documentElement: docEl, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
};
function ResizeObserverMock(cb) { this.cb = cb; } ResizeObserverMock.prototype.observe = function() {}; ResizeObserverMock.prototype.disconnect = function() {};
const ctx = {
  URL, URLSearchParams, Intl, encodeURIComponent, process, console, assert: require("node:assert/strict"), ResizeObserver: ResizeObserverMock, HTMLElement: { prototype: { popover: "" } },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  location: { search: "", hash: "#billing", pathname: "/web/", hostname: "localhost", origin: "http://localhost" }, history: { replaceState() {} },
  innerWidth: 1440, innerHeight: 900, document,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
};
ctx.window = ctx.globalThis = ctx;
ctx.seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
ctx.eq = (a, b) => { const sa = JSON.stringify(a), sb = JSON.stringify(b); if (sa !== sb) throw new Error(`Expected ${sb}, got ${sa}`); };
vm.createContext(ctx);
"""


def _run_node(script_body: str) -> dict[str, Any]:
    full_js = (
        f'{_NODE_VM_BASE}\nconst loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);\nctx.loadV9 = loadV9;\n'
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_backend_epoch_and_attach_run_costs() -> None:
    """Wave 7 backend: epoch_to_display_date and attach_run_costs split/fallback/image/rounding."""
    ep_utc = datetime(2026, 12, 15, 18, 30, tzinfo=timezone.utc).timestamp()
    assert speed_cost.epoch_to_display_date(ep_utc, tz=timezone.utc) == "2026-12-15"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", speed_cost.epoch_to_display_date(ep_utc))
    assert speed_cost.epoch_to_display_date(float("nan")) == ""
    assert speed_cost.epoch_to_display_date(float("inf")) == ""
    assert speed_cost.epoch_to_display_date("bad") == ""  # type: ignore[arg-type]

    rate = model_pricing.resolve_rate_epoch("hydrogen", "2026-12-15")
    in_m, out_m, ch_m = int(rate["input_micros"]), int(rate["output_micros"]), int(rate["cache_read_micros"])

    def expected(unc: int, ch: int, out: int) -> tuple[float, float]:
        raw = unc * in_m + out * out_m + ch * ch_m
        cu_m = 0 if raw <= 0 else (raw + 500_000) // 1_000_000
        cs_m = round(ch * max(0, in_m - ch_m) / 1_000_000) if ch > 0 else 0
        return round(cu_m / 1_000_000.0, 6), round(cs_m / 1_000_000.0, 6)

    ts = int(ep_utc)
    r_explicit = {"m": "hydrogen", "ts": ts, "_in": 1000, "_ch": 800, "_out": 200, "_tok": 1200}
    r_split_no_out = {"m": "hydrogen", "ts": ts, "_in": 2000, "_ch": 1500, "_out": None, "_tok": 2500}
    r_est_fallback = {"m": "hydrogen", "ts": ts, "_in": 0, "_ch": 0, "_out": None, "_tok": 10000}
    r_image = {"m": "nano_banana_3", "ts": ts, "_in": 5000, "_ch": 0, "_out": 1000, "_tok": 6000}

    summary = speed_cost.attach_run_costs([r_explicit, r_split_no_out, r_est_fallback, r_image])
    e1 = expected(200, 800, 200)
    e2 = expected(500, 1500, 500)
    u3, c3, o3 = model_pricing.split_estimated_tokens(10000)
    e3 = expected(u3, c3, o3)

    assert (r_explicit["cu"], r_explicit["cs"]) == e1
    assert (r_split_no_out["cu"], r_split_no_out["cs"]) == e2
    assert (r_est_fallback["cu"], r_est_fallback["cs"]) == e3
    assert (r_image["cu"], r_image["cs"]) == (0.0, 0.0)
    assert summary["has_cost_data"] is True
    assert summary["total_cost_usd"] == round(e1[0] + e2[0] + e3[0], 6)
    assert summary["total_cache_saved_usd"] == round(e1[1] + e2[1] + e3[1], 6)
    for val in (r_explicit["cu"], r_explicit["cs"], summary["total_cost_usd"], summary["total_cache_saved_usd"]):
        assert round(val, 6) == val

    zero_sum = speed_cost.attach_run_costs([{"m": "nano_banana_3", "ts": ts, "_in": 100, "_ch": 0, "_out": 50, "_tok": 150}])
    assert zero_sum == {"has_cost_data": False, "total_cost_usd": 0.0, "total_cache_saved_usd": 0.0}


def test_backend_cohorts_horizons_and_22col_pack() -> None:
    """Wave 7 backend: summarize_cohort_cost, attach_billing_cohorts across cohorts/horizons, and 22-col pack."""
    assert speed_cost.summarize_cohort_cost([]) == {
        "cost_usd": 0.0, "cache_saved_usd": 0.0, "avg_cost_usd": None,
        "median_cost_usd": None, "eff_usd_per_1m": None, "cost_5h": 0.0, "cost_7d": 0.0,
    }
    items = [
        {"cu": 0.12, "cs": 0.03, "_tok": 100_000, "_age_s": 600.0},
        {"cu": 0.24, "cs": 0.06, "_tok": 200_000, "_age_s": 86_400.0},
        {"cu": 0.36, "cs": 0.09, "_tok": 300_000, "_age_s": 1_000_000.0},
    ]
    c_sum = speed_cost.summarize_cohort_cost(items)
    assert c_sum == {
        "cost_usd": 0.72, "cache_saved_usd": 0.18, "avg_cost_usd": 0.24,
        "median_cost_usd": 0.24, "eff_usd_per_1m": 1.2, "cost_5h": 0.12, "cost_7d": 0.36,
    }

    now_dt = datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc)
    now_ep = now_dt.timestamp()
    start_dt = now_dt - timedelta(days=10)
    conv_cache = {
        "sub-1": {"sub_turns": [
            {"date": (now_dt - timedelta(days=9)).date().isoformat(), "ts": now_ep - 9 * 86400, "steps": 5, "active_s": 15.0, "model_key": "hydrogen", "effort": "M", "edit_ops": 2, "rework_loops": 0, "failed_steps": 0, "gross_lines": 10, "surv_lines": 10, "in_tok": 2000, "cache_tok": 1500, "out_tok": 400, "tokens": 2400},
            {"date": (now_dt - timedelta(days=2)).date().isoformat(), "ts": now_ep - 2 * 86400, "steps": 6, "active_s": 18.0, "model_key": "hydrogen", "effort": "M", "edit_ops": 2, "rework_loops": 0, "failed_steps": 0, "gross_lines": 12, "surv_lines": 12, "in_tok": 3000, "cache_tok": 2400, "out_tok": 500, "tokens": 3500},
            {"date": now_dt.date().isoformat(), "ts": now_ep - 1800, "steps": 4, "active_s": 10.0, "model_key": "carbon", "effort": "H", "edit_ops": 1, "rework_loops": 0, "failed_steps": 0, "gross_lines": 8, "surv_lines": 8, "in_tok": 4000, "cache_tok": 3200, "out_tok": 600, "tokens": 4600},
        ]},
        "main-1": {"sub_turns": [
            {"date": now_dt.date().isoformat(), "ts": now_ep - 900, "steps": 8, "active_s": 24.0, "model_key": "hydrogen", "effort": "H", "edit_ops": 3, "rework_loops": 0, "failed_steps": 0, "gross_lines": 20, "surv_lines": 20, "in_tok": 5000, "cache_tok": 4000, "out_tok": 800, "tokens": 5800},
        ]},
    }
    db_convs = {
        "sub-1": {"is_subagent": True, "parent_id": "main-1", "agent_name": "gemini-surgeon", "project_id": "proj-a", "workspace": "/repo/a", "last_updated_ts": now_ep},
        "main-1": {"is_subagent": False, "title": "Main Session", "project_id": "proj-a", "workspace": "/repo/a", "last_updated_ts": now_ep},
    }
    payload = speed_telemetry.build_speed_first_pass_payload(
        conv_cache, db_convs, s_iso=start_dt.date().isoformat(), e_iso=now_dt.date().isoformat(), now_ep=now_ep, target_pid="proj-a",
    )
    assert payload["has_cost_data"] is True and payload["total_cost_usd"] > 0.0 and payload["total_cache_saved_usd"] > 0.0
    assert tuple(payload["scatter_cols"]) == speed_horizons.SCATTER_COLS
    assert len(speed_horizons.SCATTER_COLS) == 22 and speed_horizons.SCATTER_COLS[-2:] == ("cu", "cs")
    assert len(payload["scatter_runs"]) == 4 and all(len(r) == 22 and r[20] > 0 for r in payload["scatter_runs"])

    req_keys = ("cost_usd", "cache_saved_usd", "avg_cost_usd", "median_cost_usd", "eff_usd_per_1m", "cost_5h", "cost_7d")
    hz_keys = ("cost_usd", "cache_saved_usd", "avg_cost_usd", "median_cost_usd", "eff_usd_per_1m")
    for sec in ("by_model", "by_role", "by_project", "by_session"):
        rows = payload[sec]
        assert rows, f"Empty {sec}"
        for row in rows:
            for k in req_keys:
                assert k in row and row[k] is not None
            for hk in ("span", "7d", "5h"):
                if row["horizons"].get(hk) is not None:
                    for k in hz_keys:
                        assert k in row["horizons"][hk]
    for eff_sec in ("subagents", "models", "projects", "sessions"):
        rows = payload["effort_medians"][eff_sec]
        assert rows, f"Empty effort_medians.{eff_sec}"
        for row in rows:
            for k in req_keys:
                assert k in row


def test_frontend_speed_log_and_runs_vm() -> None:
    """Wave 7 frontend: SPS >180s + clampYPos, USD log/fmt/contours, and 22-col + 20-col v9_speed_runs."""
    out = _run_node(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_speed_log.js"); loadV9("v9_speed_trends.js"); loadV9("v9_speed_runs.js"); loadV9("v9_speed_plot.js");
const SL = window.V9SpeedLog, SR = window.V9SpeedRuns, V9 = window.AgyV9;

const dNorm = SL.computeSpsLogDomain([1, 20]), d300 = SL.computeSpsLogDomain([10, 450]), d1200 = SL.computeSpsLogDomain([100, 1200]);
assert.ok(dNorm.hi <= 180 && dNorm.ticks.every((t) => t <= 180));
assert.ok(d300.hi > 180 && d300.ticks.some((t) => t === 300 || t === 600));
assert.ok(d1200.ticks.includes(1200));
assert.ok(dNorm.sy(500, 30, 260) < 30 && dNorm.sy(0.05, 30, 260) > 260);

const host = seed("div", "v9SpeedPlotHost", document.body);
V9.SpeedPlot.renderPlot(host, {
  data: {
    by_role: [{ key: "r1", label: "R1", runs: 2, tokens: 10000, sps: 2, cache: 50 }, { key: "r2", label: "R2", runs: 2, tokens: 20000, sps: 10, cache: 80 }],
    runs: [{ id: "a", r: "r1", tokens: 10000, sps: 2, cache: 50, b: "5h", e: "H" }, { id: "b", r: "r2", tokens: 20000, sps: 10, cache: 80, b: "5h", e: "M" }],
    effort_medians: { subagents: [
      { key: "r1", effort: "H", runs: 1, tokens: 12000, sps: 500, cache: 120 },
      { key: "r2", effort: "L", runs: 1, tokens: 15000, sps: 0.05, cache: -5 },
    ] },
  },
  view: "subagents", xKey: "tokens", yKey: "cache", preset: "cache", difficulty: "split",
});
const clamped = host.querySelectorAll(".v9-speed-ring[data-clamped]").map((n) => n.getAttribute("data-clamped"));
eq(clamped.sort(), ["high", "low"]);

const usdDom = SL.computeUsdLogDomain([0.002, 4.5]), usdFb = SL.computeUsdLogDomain([]);
assert.ok(usdDom.lo < 0.002 && usdDom.hi > 4.5 && usdDom.ticks.length >= 2 && usdFb.ticks.length >= 2);
assert.strictEqual(SL.fmtUsdTick(0), "$0"); assert.strictEqual(SL.fmtUsdTick(1), "$1"); assert.strictEqual(SL.fmtUsdTick(1.5), "$1.50");
assert.strictEqual(SL.fmtUsdTick(0.03), "$0.03"); assert.strictEqual(SL.fmtUsdTick(0.003), "$0.003"); assert.strictEqual(SL.fmtUsdTick(0.0003), "$0.0003");
assert.strictEqual(SL.fmtUsdTick(5e-7), "<$0.0001"); assert.strictEqual(SL.fmtUsdTick(null), "--");
assert.strictEqual(SL.fmtUsdCompact(0), "$0"); assert.strictEqual(SL.fmtUsdCompact(5e-5), "<$0.0001");
assert.strictEqual(SL.fmtUsdCompact(0.0012), "$0.0012"); assert.strictEqual(SL.fmtUsdCompact(0.123), "$0.123");
assert.strictEqual(SL.fmtUsdCompact(12.34), "$12.34"); assert.strictEqual(SL.fmtUsdCompact(1234), "$1,234");
assert.strictEqual(SL.fmtRatePer1m(0.25), "$0.25/1M"); assert.strictEqual(SL.fmtRatePer1m(1), "$1/1M"); assert.strictEqual(SL.fmtRatePer1m(1.5), "$1.5/1M");

const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
const sxDom = SL.computeLogDomain([1e5, 1e6]), syDom = SL.computeUsdLogDomain([0.01, 10]);
const layer = SL.renderRatePer1mContours(svg, {
  x0: 56, x1: 900, y0: 46, y1: 300, loTok: sxDom.lo, hiTok: sxDom.hi, loUsd: syDom.lo, hiUsd: syDom.hi,
  sx: (v, a, b) => sxDom.sx(v, a, b), sy: (v, a, b) => syDom.sy(v, a, b), w: 920,
});
const lines = layer.querySelectorAll("line"), lbls = layer.querySelectorAll("text");
assert.ok(lines.length > lbls.length && lbls.length >= 1);
for (const l of lines) {
  const x1 = Number(l.getAttribute("x1")), y1 = Number(l.getAttribute("y1")), x2 = Number(l.getAttribute("x2")), y2 = Number(l.getAttribute("y2"));
  assert.ok(x1 >= 56 && x1 <= 900 && x2 >= 56 && x2 <= 900 && y1 >= 46 && y1 <= 300 && y2 >= 46 && y2 <= 300);
}
for (const t of lbls) assert.ok(Number(t.getAttribute("y")) < 46);

assert.strictEqual(SR.SCATTER_COLS.length, 22);
eq(SR.SCATTER_COLS.slice(-2), ["cu", "cs"]);
const packed22 = SR.packIndividualRuns([{ r: "gemini-surgeon", m: "hydrogen", e: "H", b: "5h", ts: 1766000000, st: 5, sps: 2, dm: 1, rw: 0, fp: 100, sv: 100, sf: 0, rl: 0, fs: 0, eo: 2, ch: 80, tk: 5000, p: "p1", cid: "c1", mn: 0, cu: 0.0123456, cs: 0.0043214 }]);
assert.strictEqual(packed22.scatter_runs[0].length, 22);
const un22 = SR.unpackScatterRuns(packed22, "models");
assert.strictEqual(un22[0].cu, 0.012346); assert.strictEqual(un22[0].costUsd, 0.012346);
assert.strictEqual(un22[0].cs, 0.004321); assert.strictEqual(un22[0].cacheSavedUsd, 0.004321);

const snap20 = {
  scatter_mode: "individual", scatter_tables: { r: ["gemini-surgeon"], m: ["hydrogen"], p: ["p1"], c: ["c1"] },
  scatter_cols: SR.SCATTER_COLS.slice(0, 20),
  scatter_runs: [[0, 0, "H", 0, 1766000000, 5, 2, 1, 0, 100, 100, 0, 0, 0, 2, 80, 5000, 0, 0, 0]],
};
const un20 = SR.unpackScatterRuns(snap20, "models");
assert.strictEqual(un20[0].cu, null); assert.strictEqual(un20[0].costUsd, null);
assert.strictEqual(un20[0].cs, null); assert.strictEqual(un20[0].cacheSavedUsd, null);
console.log(JSON.stringify({ ok: true }));
""")
    assert out["ok"] is True


def test_frontend_billing_scatter_plot_and_card_vm() -> None:
    """Wave 7 frontend: cost_tokens contours, cache_cost 0-100% + 94% guide, locked scales, soloing, empty & fallback."""
    out = _run_node(r"""
for (const f of ["v9_ui_shared.js", "v9_state.js", "v9_table_sort.js", "v9_speed_log.js", "v9_speed_trends.js", "v9_speed_runs.js", "v9_billing_scatter_plot.js", "v9_billing_scatter.js", "v9_plot_guide_data.js", "v9_plot_help.js"]) loadV9(f);
const V9 = window.AgyV9, card = seed("article", "v9BillingScatterCard", document.body);
const mkHz = (tk, cu, ch) => ({
  span: { runs: 20, median_tokens: tk, total_tokens: tk * 20, median_cost_usd: cu, cost_usd: cu * 20, cache_pct: ch, cache_saved_usd: cu * 5 },
  "7d": { runs: 10, median_tokens: tk * 1.6, total_tokens: tk * 16, median_cost_usd: cu * 1.8, cost_usd: cu * 18, cache_pct: Math.min(99, ch + 8), cache_saved_usd: cu * 4 },
  "5h": { runs: 4, median_tokens: tk * 2.4, total_tokens: tk * 9.6, median_cost_usd: cu * 2.8, cost_usd: cu * 11.2, cache_pct: Math.min(99, ch + 14), cache_saved_usd: cu * 3 },
});
const packed = V9.SpeedRuns.packIndividualRuns([
  { r: "gemini-surgeon", m: "hydrogen", e: "H", b: "5h", ts: 1766000300, st: 5, ch: 85, tk: 20000, p: "proj-a", cid: "s1", mn: 0, cu: 0.04, cs: 0.02 },
  { r: "repo-scout", m: "carbon", e: "M", b: "7d", ts: 1765900000, st: 4, ch: 92, tk: 80000, p: "proj-b", cid: "s2", mn: 0, cu: 0.45, cs: 0.15 },
  { r: "repo-scout", m: "nano_banana_3", e: "L", b: "7d", ts: 1765800000, st: 2, ch: null, tk: 5000, p: "proj-a", cid: "s3", mn: 0, cu: 0, cs: 0 },
]);
const data = Object.assign({}, packed, {
  has_cost_data: true, has_cache_data: true, total_cost_usd: 2.5, model_total_runs: 3, total_runs: 3,
  by_model: [
    { key: "hydrogen", label: "Hydrogen", runs: 10, runs_5h: 4, runs_7d: 6, cost_usd: 1.0, avg_cost_usd: 0.1, median_cost_usd: 0.04, eff_usd_per_1m: 2.0, cache_saved_usd: 0.5, cache_pct: 85, total_tokens: 200000, median_tokens: 20000, horizons: mkHz(20000, 0.04, 85) },
    { key: "carbon", label: "Carbon", runs: 5, runs_5h: 0, runs_7d: 5, cost_usd: 1.5, avg_cost_usd: 0.3, median_cost_usd: 0.45, eff_usd_per_1m: 5.6, cache_saved_usd: 0.3, cache_pct: 92, total_tokens: 400000, median_tokens: 80000, horizons: mkHz(80000, 0.45, 92) },
    { key: "nano_banana_3", label: "Nano Banana 3", runs: 1, runs_5h: 0, runs_7d: 1, cost_usd: 0, avg_cost_usd: 0, median_cost_usd: 0, eff_usd_per_1m: 0, cache_saved_usd: 0, cache_pct: null, total_tokens: 5000, median_tokens: 5000 },
  ],
  by_role: [
    { key: "gemini-surgeon", label: "Gemini Surgeon", runs: 10, runs_5h: 4, runs_7d: 6, cost_usd: 1.0, avg_cost_usd: 0.1, median_cost_usd: 0.04, eff_usd_per_1m: 2.0, cache_saved_usd: 0.5, cache_pct: 85, total_tokens: 200000, median_tokens: 20000, horizons: mkHz(20000, 0.04, 85) },
    { key: "repo-scout", label: "Repo Scout", runs: 5, runs_5h: 0, runs_7d: 5, cost_usd: 1.5, avg_cost_usd: 0.3, median_cost_usd: 0.45, eff_usd_per_1m: 5.6, cache_saved_usd: 0.3, cache_pct: 92, total_tokens: 400000, median_tokens: 80000, horizons: mkHz(80000, 0.45, 92) },
  ],
  by_project: [
    { key: "proj-a", project_id: "proj-a", label: "Proj A", runs: 10, runs_5h: 4, runs_7d: 6, cost_usd: 1.0, avg_cost_usd: 0.1, median_cost_usd: 0.04, eff_usd_per_1m: 2.0, cache_saved_usd: 0.5, cache_pct: 85, total_tokens: 200000, median_tokens: 20000, horizons: mkHz(20000, 0.04, 85) },
    { key: "proj-b", project_id: "proj-b", label: "Proj B", runs: 5, runs_5h: 0, runs_7d: 5, cost_usd: 1.5, avg_cost_usd: 0.3, median_cost_usd: 0.45, eff_usd_per_1m: 5.6, cache_saved_usd: 0.3, cache_pct: 92, total_tokens: 400000, median_tokens: 80000, horizons: mkHz(80000, 0.45, 92) },
  ],
  effort_medians: { models: [], subagents: [], projects: [] },
});
const bundle = { period: { preset: "mtd" }, billing_scatter: data };
V9.BillingScatter.render(bundle);
const ticksOf = () => {
  const ls = card.querySelectorAll(".v9-speed-tick-lbl");
  return { x: ls.filter((n) => n.getAttribute("text-anchor") !== "end").map((n) => n.textContent), y: ls.filter((n) => n.getAttribute("text-anchor") === "end").map((n) => n.textContent) };
};
assert.ok(card.querySelectorAll(".v9-speed-contour-line").length >= 1 && card.querySelectorAll(".v9-speed-contour-lbl").length >= 1);
const cBtn = card.querySelector("[data-bill-scatter-contours-toggle]");
assert.ok(cBtn && cBtn.getAttribute("aria-pressed") === "true");
const baseTicks = ticksOf();
cBtn.click();
assert.strictEqual(localStorage.getItem("v9_bill_scatter_contours"), "0");
assert.strictEqual(card.querySelectorAll(".v9-speed-contour-line").length, 0);
assert.strictEqual(card.querySelector("[data-bill-scatter-contours-toggle]").getAttribute("aria-pressed"), "false");

const sel = card.querySelector("[data-bill-scatter-preset-select]");
sel.value = "cache_cost"; sel.dispatchEvent({ type: "change" });
eq(ticksOf().y, ["0%", "25%", "50%", "75%", "100%"]);
assert.strictEqual(card.querySelectorAll(".v9-bill-guide-line").length, 1);
assert.strictEqual(card.querySelector(".v9-bill-guide-lbl").textContent, "94% target");
assert.strictEqual(card.querySelectorAll(".v9-speed-contour-line").length, 0);
assert.strictEqual(card.querySelector("[data-bill-scatter-contours-toggle]"), null);

sel.value = "cost_tokens"; sel.dispatchEvent({ type: "change" });
for (const v of ["subagents", "projects", "models"]) {
  card.querySelector(`[data-bill-scatter-view="${v}"]`).click();
  eq(ticksOf(), baseTicks);
}
card.querySelector('tbody tr[data-bill-scatter-key="hydrogen"]').click();
eq(ticksOf(), baseTicks);
assert.strictEqual(card.querySelectorAll(".v9-speed-dot").length, 1);
assert.ok(card.querySelector("[data-solo-trend]") && card.querySelectorAll(".v9-speed-trend-stop").length >= 2);
card.querySelector("[data-bill-scatter-reset]").click();

sel.value = "cache_cost"; sel.dispatchEvent({ type: "change" });
V9.BillingScatter.render({ period: { preset: "mtd" }, billing_scatter: Object.assign({}, data, { has_cache_data: false }) });
assert.strictEqual(V9.BillingScatter.getState().effectivePreset, "cost_tokens");

V9.BillingScatter.render({ billing_scatter: { has_cost_data: false, has_cache_data: false, by_model: [{ key: "nano_banana_3", label: "Nano", runs: 1, cost_usd: 0 }], scatter_mode: "individual", scatter_tables: { r: [], m: [], p: [], c: [] }, scatter_cols: V9.SpeedRuns.SCATTER_COLS, scatter_runs: [] } });
assert.ok(card.querySelector(".v9-speed-empty") && !card.innerHTML.includes("NaN") && !card.innerHTML.includes("Infinity"));

assert.ok(V9.PlotGuideData.ORDER.includes("billing_scatter") && V9.PlotGuideData.ENTRIES.billing_scatter);
assert.strictEqual(V9.PlotGuideData.resolveEntry("billing_scatter", "cache").activeVariant, "cache_cost");
assert.strictEqual(V9.PlotGuideData.resolveEntry("billing_scatter", "tokens").activeVariant, "cost_tokens");
assert.ok(V9.PlotHelp.getContent("billing_scatter").title.startsWith("Run Cost Map"));
console.log(JSON.stringify({ ok: true }));
""")
    assert out["ok"] is True


def test_wave7_registrations_and_static_budgets() -> None:
    """Wave 7 static checks: PWA_ASSETS, BUNDLE_SPECS, selftest, index.html, v9_app.js, line budgets, zero !important/emoji/innerHTML."""
    assert "v9/v9_billing_scatter_plot.js" in web_routes.PWA_ASSETS
    assert "v9/v9_billing_scatter.js" in web_routes.PWA_ASSETS
    assert "v9/v9_billing_scatter.css" in web_routes.PWA_ASSETS

    bundles = {name: files for name, _kind, files in build_web_bundles.BUNDLE_SPECS}
    assert "web/v9/v9_billing_scatter.css" in bundles["v9_studio_css"]
    assert "web/v9/v9_billing_scatter_plot.js" in bundles["v9_studio_js"]
    assert "web/v9/v9_billing_scatter.js" in bundles["v9_studio_js"]

    st_src = Path(selftest_runner.__file__).read_text(encoding="utf-8")
    assert '"v9/v9_billing_scatter_plot.js"' in st_src and '"v9/v9_billing_scatter.js"' in st_src

    idx_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="v9BillingScatterCard"' in idx_html

    app_js = (V9_DIR / "v9_app.js").read_text(encoding="utf-8")
    assert "V9.BillingScatter?.render" in app_js and "V9.BillingScatter?.reset" in app_js and '"v9BillingScatterCard"' in app_js

    guide_js = (V9_DIR / "v9_plot_guide_data.js").read_text(encoding="utf-8")
    help_js = (V9_DIR / "v9_plot_help.js").read_text(encoding="utf-8")
    assert '"billing_scatter"' in guide_js and "billing_scatter:" in guide_js and "normVariantKey" in guide_js
    assert "CARD_SELECTORS" in help_js and "FB_CARDS" in help_js and "FB_VARIANTS" in help_js and "billing_scatter:" in help_js

    wave7_files = [
        REPO_ROOT / "src" / "agy_nexus" / "speed_cost.py",
        REPO_ROOT / "src" / "agy_nexus" / "speed_horizons.py",
        REPO_ROOT / "src" / "agy_nexus" / "web_routes.py",
        REPO_ROOT / "src" / "agy_nexus" / "selftest_runner.py",
        REPO_ROOT / "scripts" / "build_web_bundles.py",
        *(V9_DIR / f for f in (
            "v9_speed_log.js", "v9_speed_runs.js", "v9_speed_trends.js",
            "v9_billing_scatter_plot.js", "v9_billing_scatter.js", "v9_billing_scatter.css",
            "v9_plot_guide_data.js", "v9_plot_help.js", "v9_app.js", "index.html",
        )),
    ]
    for path in wave7_files:
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) <= 500, f"{path.relative_to(REPO_ROOT)} has {len(lines)} lines (>500)"
        if path.suffix in {".js", ".css"}:
            assert not EMOJI_RE.findall(text), f"Emoji found in {path.name}"
        if path.suffix == ".css":
            assert "!important" not in text, f"!important found in {path.name}"
    for safe_dom_js in ("v9_billing_scatter_plot.js", "v9_speed_runs.js", "v9_speed_log.js", "v9_speed_trends.js"):
        assert "innerHTML" not in (V9_DIR / safe_dom_js).read_text(encoding="utf-8"), f"innerHTML found in {safe_dom_js}"
