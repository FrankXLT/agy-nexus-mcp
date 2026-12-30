#!/usr/bin/env python3
"""tests/test_v562_market_cost_and_ledger_parity.py -- Hermetic Market Cost & Cost-Ledger Parity Suite."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR, V9_DIR = ROOT_DIR / "src", ROOT_DIR / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import speed_ledger, speed_telemetry, stats_aggregator  # noqa: E402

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
vm.createContext(ctx);
"""


def _run_node(tmp_path: Path, name: str, script_body: str) -> dict[str, Any]:
    full_js = (
        f'{_NODE_VM_BASE}\nconst loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);\nctx.loadV9 = loadV9;\n'
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    script_file = tmp_path / name
    script_file.write_text(full_js, encoding="utf-8")
    proc = subprocess.run(["node", str(script_file)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _turn(ds: str, ts_val: float, mk: str, eff: str, in_tok: int, ch_tok: int, out_tok: int, *, eo: int = 1, rl: int = 0) -> dict[str, Any]:
    return {
        "date": ds, "ts": ts_val, "active_s": 30.0, "steps": 5, "model_key": mk, "effort": eff,
        "in_tok": in_tok, "cache_tok": ch_tok, "out_tok": out_tok, "tokens": in_tok + out_tok,
        "edit_ops": eo, "rework_loops": rl, "failed_steps": 0, "gross_lines": 10 if eo else 0, "surv_lines": 10 - rl if eo else 0,
    }


def test_ledger_case_a_case_b_folding_dedup_window_and_cost_parity(tmp_path: Path) -> None:
    """Verify Case A/B ledger folding, live dedup, window/project filtering, exact _cu_fixed, and _no_rw clean_pct."""
    now_ep = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    projects_map = {
        "proj-main": {"project_id": "proj-main", "project_name": "Main Workspace"},
        "proj-other": {"project_id": "proj-other", "project_name": "Other Workspace"},
    }
    conv_cache = {
        "c_live": {"sub_turns": [_turn("2026-12-19", now_ep - 3600, "hydrogen", "M", 1000, 800, 200)]},
        "c_sent_live": {"sub_turns": [_turn("2026-12-19", now_ep - 7200, "claude_sonnet_5_5", "M", 2000, 1500, 400, eo=2, rl=0)]},
    }
    db_convs = {
        "c_live": {"is_subagent": True, "agent_name": "gemini-surgeon", "project_id": "proj-main", "last_updated_ts": now_ep - 3600},
        "c_sent_live": {"is_subagent": True, "agent_name": "partner-sentinel", "project_id": "proj-main", "last_updated_ts": now_ep - 7200},
    }
    ledger = {
        "conversations": {
            "c_live": {
                "is_subagent": True, "agent_name": "gemini-surgeon", "project_id": "proj-main", "mtime": now_ep - 3600,
                "by_date_model": {"2026-12-19": {"hydrogen": {"steps": 99, "tokens": 999999, "uncached_input_tokens": 900000, "cached_input_tokens": 0, "output_tokens": 99999, "cost_usd_micros": 99_000_000}}},
            },
            "c_arch_sent_a": {
                "is_subagent": True, "agent_name": "partner-sentinel", "project_id": "proj-main", "mtime": now_ep - 86400 * 10,
                "sub_turns": [{
                    "date": "2026-12-10", "ts": now_ep - 86400 * 10, "active_s": 24.0, "steps": 6, "model_key": "claude_sonnet_5_5",
                    "effort": "M", "in_tok": 3000, "cache_tok": 2000, "out_tok": 500, "tokens": 3500, "cost_micros": 123456,
                    "edit_ops": 2, "rework_loops": 1, "failed_steps": 0, "gross_lines": 10, "surv_lines": 8,
                }],
            },
            "c_arch_sent_b": {
                "is_subagent": True, "agent_name": "partner-sentinel", "project_id": "proj-main", "mtime": now_ep - 86400 * 35,
                "by_date_model": {"2026-11-15": {"claude_sonnet_5_5": {"steps": 8, "tokens": 8000, "uncached_input_tokens": 2000, "cached_input_tokens": 5000, "output_tokens": 1000, "cost_usd_micros": 400000}}},
            },
            "c_arch_spec_a": {
                "is_subagent": True, "agent_name": "partner-specialist", "project_id": "proj-main", "mtime": now_ep - 86400 * 30,
                "by_date_model": {"2026-11-20": {"argon": {"steps": 5, "tokens": 5000, "uncached_input_tokens": 1000, "cached_input_tokens": 3000, "output_tokens": 1000, "cost_usd_micros": 250000}}},
                "sub_turns": [{"date": "2026-11-20", "ts": now_ep - 86400 * 30, "active_s": 20.0, "steps": 5, "tokens": 4000, "cost_micros": 250000}],
            },
            "c_arch_back_a": {
                "is_subagent": True, "agent_name": "partner-backup", "project_id": "proj-main", "mtime": now_ep - 86400 * 32,
                "sub_turns": [{"date": "2026-11-18", "ts": now_ep - 86400 * 32, "active_s": 15.0, "steps": 5, "model_key": "flash_3_8", "effort": "L", "in_tok": 1200, "cache_tok": 600, "out_tok": 300, "tokens": 1500, "cost_micros": 150000}],
            },
            "c_arch_lead_b": {
                "is_subagent": True, "agent_name": "lead-architect", "project_id": "proj-main", "mtime": now_ep - 86400 * 34,
                "by_date_model": {"2026-11-16": {"argon": {"steps": 12, "tokens": 10000, "uncached_input_tokens": 2000, "cached_input_tokens": 7000, "output_tokens": 1000, "cost_usd_micros": 654321}}},
            },
            "c_arch_out_win": {
                "is_subagent": True, "agent_name": "partner-backup", "project_id": "proj-main", "mtime": now_ep - 86400 * 65,
                "by_date_model": {"2026-10-15": {"argon": {"steps": 20, "tokens": 20000, "uncached_input_tokens": 5000, "cached_input_tokens": 10000, "output_tokens": 5000, "cost_usd_micros": 900000}}},
            },
            "c_arch_other_proj": {
                "is_subagent": True, "agent_name": "repo-scout", "project_id": "proj-other", "mtime": now_ep - 86400 * 3,
                "by_date_model": {"2026-12-17": {"helium": {"steps": 7, "tokens": 6000, "uncached_input_tokens": 1500, "cached_input_tokens": 4000, "output_tokens": 500, "cost_usd_micros": 88000}}},
            },
        }
    }
    ledger_path = tmp_path / "cost_ledger.json"
    ledger_path.write_text(json.dumps(ledger), encoding="utf-8")
    loaded_ledger = json.loads(ledger_path.read_text(encoding="utf-8"))

    scoped = speed_telemetry.build_speed_first_pass_payload(
        conv_cache, db_convs, s_iso="2026-11-01", e_iso="2026-12-20", now_ep=now_ep,
        projects_map=projects_map, target_pid="proj-main", bg_dir=tmp_path, ledger=loaded_ledger,
    )
    by_r = {r["key"]: r for r in scoped["by_role"]}
    by_m = {m["key"]: m for m in scoped["by_model"]}

    # Live entry NOT double-counted; out-of-window and proj-other entries excluded
    assert by_r["gemini-surgeon"]["runs"] == 1
    assert by_r["gemini-surgeon"]["total_tokens"] == 1200
    assert by_r["gemini-surgeon"]["cost_usd"] < 1.0
    assert "repo-scout" not in by_r
    assert scoped["total_runs"] == 7  # 2 live + 5 in-window proj-main archived

    # Case B-only cohort: exact _cu_fixed cost preserved, clean/rework/survival are None (never 100.0%)
    lead = by_r["lead-architect"]
    assert lead["runs"] == 1
    assert lead["cost_usd"] == pytest.approx(0.654321)
    assert lead["clean_pct"] is None and lead["rework_rate_pct"] is None and lead["survival_pct"] is None and lead["rework_runs"] is None
    assert lead["clean_5h_pct"] is None and lead["clean_7d_pct"] is None

    # Mixed live+Case A+Case B cohort: clean_pct from 2 rw-tracked runs (1 clean, 1 rework -> 50.0), tokens/cost from ALL 3
    sent = by_r["partner-sentinel"]
    assert sent["runs"] == 3
    assert sent["total_tokens"] == 2400 + 3500 + 8000
    assert sent["clean_pct"] == pytest.approx(50.0)
    cols = scoped["scatter_cols"]
    r_idx, m_idx, cu_idx, fp_idx = cols.index("r"), cols.index("m"), cols.index("cu"), cols.index("fp")
    r_tbl, m_tbl = scoped["scatter_tables"]["r"], scoped["scatter_tables"]["m"]
    sent_cus = sorted(row[cu_idx] for row in scoped["scatter_runs"] if r_tbl[row[r_idx]] == "partner-sentinel")
    assert pytest.approx(0.123456) in sent_cus and pytest.approx(0.4) in sent_cus
    assert sent["cost_usd"] == pytest.approx(sum(sent_cus), abs=1e-6)
    assert [row[fp_idx] for row in scoped["scatter_runs"] if r_tbl[row[r_idx]] == "lead-architect"] == [None]

    # Missing in_tok & model_key resolved via by_date_model; Partner Pool guard rewrites argon/flash_3_8 -> claude_sonnet_5_5 on partner-specialist & partner-backup
    spec = by_r["partner-specialist"]
    assert spec["runs"] == 1 and spec["model_key"] == "claude_sonnet_5_5" and spec["dominant_model_key"] == "claude_sonnet_5_5"
    assert spec["cost_usd"] == pytest.approx(0.00984, abs=1e-5)
    assert spec["cache_pct"] == pytest.approx(75.0)  # 2400 cached / 3200 in_tok from 1000:3000:1000 ref split
    assert by_r["partner-backup"]["runs"] == 1 and by_r["partner-backup"]["model_key"] == "claude_sonnet_5_5"
    assert by_r["partner-backup"]["dominant_model_key"] == "claude_sonnet_5_5" and by_r["partner-backup"]["extra_model_count"] == 0
    assert by_r["partner-backup"]["cost_usd"] == pytest.approx(0.00426, abs=1e-5)
    assert "claude_sonnet_5_5" in by_m and "argon" in by_m and "flash_3_8" not in by_m
    assert not any(row for row in scoped["scatter_runs"] if m_tbl[row[m_idx]] == "helium")

    # Unscoped includes proj-other archived Case B run while still excluding out-of-window 2026-10-15
    unscoped = speed_telemetry.build_speed_first_pass_payload(
        conv_cache, db_convs, s_iso="2026-11-01", e_iso="2026-12-20", now_ep=now_ep,
        projects_map=projects_map, bg_dir=tmp_path, ledger=loaded_ledger,
    )
    unscoped_roles = {r["key"]: r for r in unscoped["by_role"]}
    assert unscoped_roles["repo-scout"]["runs"] == 1 and unscoped_roles["repo-scout"]["cost_usd"] == pytest.approx(0.088)
    assert unscoped_roles["partner-backup"]["runs"] == 1  # 2026-10-15 still excluded


def test_active_canonical_role_deprecation_invariant() -> None:
    """Verify active canonical roles & effort_medians.subagents are NEVER deprecated even when dominated by retired models."""
    now_ep = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    conv_cache = {
        "c_sent": {"sub_turns": [_turn("2026-11-20", now_ep - 86400 * 30, "argon", "H", 2000, 1200, 400)]},
        "c_spec": {"sub_turns": [_turn("2026-11-19", now_ep - 86400 * 31, "flash_3_8", "L", 1500, 900, 300)]},
        "c_back": {"sub_turns": [_turn("2026-11-18", now_ep - 86400 * 32, "gpt_oss_120b", "M", 1800, 1000, 350)]},
        "c_lead": {"sub_turns": [_turn("2026-11-17", now_ep - 86400 * 33, "argon", "H", 2200, 1500, 450, eo=0, rl=0)]},
    }
    db_convs = {
        "c_sent": {"is_subagent": True, "agent_name": "partner-sentinel", "last_updated_ts": now_ep - 86400 * 30},
        "c_spec": {"is_subagent": True, "agent_name": "partner-specialist", "last_updated_ts": now_ep - 86400 * 31},
        "c_back": {"is_subagent": True, "agent_name": "partner-backup", "last_updated_ts": now_ep - 86400 * 32},
        "c_lead": {"is_subagent": True, "agent_name": "lead-architect", "last_updated_ts": now_ep - 86400 * 33},
    }
    p = speed_telemetry.build_speed_first_pass_payload(conv_cache, db_convs, s_iso="2026-11-01", e_iso="2026-12-20", now_ep=now_ep)
    assert p["deprecated_role_count"] == 0 and p["deprecated_model_count"] == 2
    assert len(p["by_role"]) == 4 and len(p["effort_medians"]["subagents"]) == 4
    assert all(r["deprecated"] is False and r["sunset_date"] is None for r in p["by_role"])
    assert all(r["deprecated"] is False and r["sunset_date"] is None for r in p["effort_medians"]["subagents"])
    by_m = {m["key"]: m for m in p["by_model"]}
    for mk in ("argon", "gpt_oss_120b"):
        assert by_m[mk]["deprecated"] is True and by_m[mk]["sunset_date"] == "2026-11-30"
    assert by_m["claude_sonnet_5_5"]["deprecated"] is False


def test_frontend_billing_scatter_parity_and_terminology_vm(tmp_path: Path) -> None:
    """Verify BillingScatter defaults, retired-model toggle, Subagents preservation, Market Cost copy, popovers, and cap legend."""
    out = _run_node(tmp_path, "test_v562_billing_vm.cjs", r"""
localStorage.setItem("agy_v9_billing_scatter", JSON.stringify({ showDeprecated: false }));
for (const f of ["v9_ui_shared.js", "v9_state.js", "v9_table_sort.js", "v9_speed_log.js", "v9_speed_trends.js", "v9_speed_runs.js", "v9_billing_scatter_plot.js", "v9_billing_scatter.js"]) loadV9(f);
const V9 = window.AgyV9, card = seed("article", "v9BillingScatterCard", document.body);
const st0 = V9.BillingScatter.getState();
assert.strictEqual(st0.showRetiredModels, true);
assert.strictEqual(st0.showDeprecated, true);

const rawObjs = [];
for (let i = 0; i < 10000; i += 1) {
  const isRet = i % 2 === 0;
  rawObjs.push({
    r: isRet ? (i % 4 === 0 ? "partner-backup" : "lead-architect") : "partner-sentinel",
    m: isRet ? (i % 6 === 0 ? "argon" : (i % 6 === 2 ? "flash_3_8" : "gpt_oss_120b")) : "claude_sonnet_5_5",
    e: i % 3 === 0 ? "H" : "M", b: i < 500 ? "5h" : "7d", ts: 1766000000 - i, st: 5, ch: 82, tk: 20000 + (i % 50) * 100, p: "proj-a", cid: "s1", mn: 0, cu: 0.05 + (i % 10) * 0.01, cs: 0.02,
  });
}
const packed = V9.SpeedRuns.packIndividualRuns(rawObjs, 10000);
assert.strictEqual(packed.scatter_runs.length, 10000);
const data = Object.assign({}, packed, {
  has_cost_data: true, has_cache_data: true, total_cost_usd: 950.0, model_total_runs: 12345, total_runs: 12345,
  by_model: [
    { key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", deprecated: false, runs: 6000, runs_5h: 300, runs_7d: 3000, cost_usd: 500, avg_cost_usd: 0.083, median_cost_usd: 0.08, eff_usd_per_1m: 4.0, cache_saved_usd: 120, cache_pct: 84, total_tokens: 125000000, median_tokens: 20000 },
    { key: "argon", label: "Gemini 4 Argon", deprecated: true, sunset_date: "2026-11-30", runs: 3000, runs_5h: 0, runs_7d: 0, cost_usd: 250, avg_cost_usd: 0.083, median_cost_usd: 0.08, eff_usd_per_1m: 3.5, cache_saved_usd: 60, cache_pct: 80, total_tokens: 70000000, median_tokens: 22000 },
    { key: "flash_3_8", label: "Gemini 3.8 Flash", deprecated: true, sunset_date: "2026-11-30", runs: 2000, runs_5h: 0, runs_7d: 0, cost_usd: 120, avg_cost_usd: 0.06, median_cost_usd: 0.06, eff_usd_per_1m: 2.5, cache_saved_usd: 30, cache_pct: 78, total_tokens: 48000000, median_tokens: 24000 },
    { key: "gpt_oss_120b", label: "GPT-OSS 120B", deprecated: true, sunset_date: "2026-11-30", runs: 1345, runs_5h: 0, runs_7d: 0, cost_usd: 80, avg_cost_usd: 0.059, median_cost_usd: 0.06, eff_usd_per_1m: 2.4, cache_saved_usd: 20, cache_pct: 75, total_tokens: 33000000, median_tokens: 24500 },
  ],
  by_role: [
    { key: "partner-sentinel", label: "Partner Sentinel", deprecated: false, runs: 6000, runs_5h: 300, runs_7d: 3000, cost_usd: 500, avg_cost_usd: 0.083, median_cost_usd: 0.08, eff_usd_per_1m: 4.0, cache_saved_usd: 120, cache_pct: 84, total_tokens: 125000000, median_tokens: 20000 },
    { key: "partner-backup", label: "Partner Backup", deprecated: false, runs: 3345, runs_5h: 0, runs_7d: 0, cost_usd: 200, avg_cost_usd: 0.059, median_cost_usd: 0.06, eff_usd_per_1m: 2.5, cache_saved_usd: 50, cache_pct: 77, total_tokens: 80000000, median_tokens: 24000 },
    { key: "lead-architect", label: "Lead Architect", deprecated: false, runs: 3000, runs_5h: 0, runs_7d: 0, cost_usd: 250, avg_cost_usd: 0.083, median_cost_usd: 0.08, eff_usd_per_1m: 3.5, cache_saved_usd: 60, cache_pct: 80, total_tokens: 71000000, median_tokens: 22000 },
  ],
  by_project: [{ key: "proj-a", project_id: "proj-a", label: "Proj A", runs: 12345, runs_5h: 300, runs_7d: 3000, cost_usd: 950, avg_cost_usd: 0.077, median_cost_usd: 0.08, eff_usd_per_1m: 3.4, cache_saved_usd: 230, cache_pct: 81, total_tokens: 276000000, median_tokens: 22000 }],
  effort_medians: { models: [], subagents: [], projects: [] },
});
V9.BillingScatter.render({ period: { preset: "mtd" }, billing_scatter: data });

const htmlOn = card.innerHTML, txtOn = card.textContent;
assert.ok(htmlOn.includes("Deprecated (3)"));
assert.ok(htmlOn.includes('data-bill-scatter-key="argon"'));
const axisCaps = card.querySelectorAll(".v9-speed-axis-cap").map((n) => n.textContent);
assert.ok(axisCaps.includes("Market Cost per Run (log scale)"), `Missing axis cap in ${JSON.stringify(axisCaps)}`);
assert.ok(htmlOn.includes(">Market Cost<") && htmlOn.includes(">Market Share \u00b7 5h/7d<"));
assert.ok(htmlOn.includes("10,000 of 12,345 runs plotted"));
for (const bad of ["API Cost", "API COST", "API-equivalent"]) {
  assert.ok(!htmlOn.includes(bad) && !txtOn.includes(bad), `Unexpected ${bad}`);
}

// Run popover + Cohort popover copy
const dot0 = card.querySelector(".v9-speed-dot[data-speed-idx]");
assert.ok(dot0);
dot0.dispatchEvent({ type: "click", target: dot0 });
const runPop = card.querySelector(".v9-speed-popover");
assert.ok(runPop && runPop.textContent.includes("Market Cost"));
for (const bad of ["API Cost", "API COST", "API-equivalent"]) assert.ok(!runPop.textContent.includes(bad));

const ring0 = card.querySelector(".v9-speed-ring[data-speed-pop-id]");
assert.ok(ring0);
ring0.dispatchEvent({ type: "click", target: ring0, altKey: true });
const cohPop = card.querySelector(".v9-speed-popover");
assert.ok(cohPop && cohPop.textContent.includes("Total Market Cost"));
for (const bad of ["API Cost", "API COST", "API-equivalent"]) assert.ok(!cohPop.textContent.includes(bad));

// Toggle Deprecated off in Models -> retired models hidden; toggle back on -> restored
card.querySelector("[data-bill-scatter-dep-toggle]").click();
assert.strictEqual(V9.BillingScatter.getState().showDeprecated, false);
assert.ok(!card.innerHTML.includes('data-bill-scatter-key="argon"'));
assert.strictEqual(card.querySelectorAll(".v9-speed-dot").length, 5000);

// Subagents view keeps ALL active roles & pre-Dec-1 runs even when showDeprecated === false
card.querySelector('[data-bill-scatter-view="subagents"]').click();
const subHtml = card.innerHTML;
assert.ok(subHtml.includes('data-bill-scatter-key="partner-backup"') && subHtml.includes('data-bill-scatter-key="lead-architect"'));
assert.strictEqual(card.querySelectorAll(".v9-speed-dot").length, 10000);

card.querySelector('[data-bill-scatter-view="models"]').click();
card.querySelector("[data-bill-scatter-dep-toggle]").click();
assert.strictEqual(V9.BillingScatter.getState().showDeprecated, true);
assert.ok(card.innerHTML.includes('data-bill-scatter-key="argon"'));
const mixRuns = Array.from({ length: 10 }, (_, i) => ({ r: "partner-sentinel", m: "claude_sonnet_5_5", e: "M", b: "5h", ts: 1766000000 - i, st: 5, ch: 80, tk: 12000, p: "proj-a", cid: "s1", mn: i < 2 ? 1 : 0, cu: 0.05, cs: 0.01 }));
const mixData = Object.assign({}, V9.SpeedRuns.packIndividualRuns(mixRuns, 10), { has_cost_data: true, has_cache_data: true, total_cost_usd: 1.25, total_runs: 25, model_total_runs: 25, by_role: [{ key: "partner-sentinel", label: "Partner Sentinel", deprecated: false, runs: 25, runs_5h: 10, runs_7d: 15, cost_usd: 1.25, avg_cost_usd: 0.05, median_cost_usd: 0.05, eff_usd_per_1m: 4, cache_saved_usd: 0.25, cache_pct: 80, total_tokens: 300000, median_tokens: 12000 }], by_model: [], by_project: [], effort_medians: { models: [], subagents: [], projects: [] } });
card.querySelector('[data-bill-scatter-view="subagents"]').click();
V9.BillingScatter.render({ period: { preset: "mtd" }, billing_scatter: mixData });
assert.ok(card.innerHTML.includes("8 of 25 runs plotted"));
console.log(JSON.stringify({ ok: true }));
""")
    assert out["ok"] is True


def test_frontend_speed_card_guides_billing_client_and_demo_vm(tmp_path: Path) -> None:
    """Verify SpeedCard pre-Dec-1 retention/null clean_pct/cap legend, PlotGuide/Help copy, BillingClient footnote, and DemoSpeed."""
    out = _run_node(tmp_path, "test_v562_speed_guides_client_vm.cjs", r"""
for (const f of [
  "v9_ui_shared.js", "v9_state.js", "v9_table_sort.js", "v9_speed_log.js", "v9_speed_trends.js",
  "v9_speed_runs.js", "v9_speed_plot.js", "v9_speed_card.js", "v9_plot_guide_data.js", "v9_plot_help.js",
  "v9_billing_client.js", "v9_demo_speed.js",
]) loadV9(f);
const V9 = window.AgyV9, speedCard = seed("article", "v9SpeedCard", document.body);

// 1. SpeedCard + SpeedRuns: Subagents & Projects retain pre-Dec-1 retired-model runs with showDeprecated === false; null clean_pct -> em dash; cap legend
const rawRuns = [];
for (let i = 0; i < 10000; i += 1) {
  const isRet = i % 2 === 0;
  rawRuns.push({
    r: isRet ? "lead-architect" : "partner-sentinel",
    m: isRet ? "argon" : "claude_sonnet_5_5",
    e: "M", b: i < 400 ? "5h" : "7d", ts: 1766000000 - i, st: 6, sps: 2.5, dm: 0.25,
    rw: 0, fp: 100, sv: 100, sf: 0, rl: 0, fs: 0, eo: 1, ch: 80, tk: 12000, p: "proj-a", cid: "s1", mn: 0,
  });
}
const packed = V9.SpeedRuns.packIndividualRuns(rawRuns, 10000);
const speedBundle = {
  period: { preset: "mtd" },
  speed_first_pass: Object.assign({}, packed, {
    schema_version: 2, has_cache_data: true, total_runs: 12345, model_total_runs: 12345, bucket_label: "1d",
    by_role: [
      { key: "partner-sentinel", label: "Partner Sentinel", deprecated: false, runs: 6345, runs_5h: 200, runs_7d: 2000, rework_runs: 100, clean_pct: 98.4, cache_pct: 82, avg_steps: 6, sec_per_step: 2.5, median_dur_min: 0.25 },
      { key: "lead-architect", label: "Lead Architect", deprecated: false, runs: 6000, runs_5h: 200, runs_7d: 2000, rework_runs: null, clean_pct: null, cache_pct: 80, avg_steps: 6, sec_per_step: 2.5, median_dur_min: 0.25 },
    ],
    by_model: [
      { key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", deprecated: false, runs: 6345, runs_5h: 200, runs_7d: 2000, rework_runs: 100, clean_pct: 98.4, cache_pct: 82, avg_steps: 6, sec_per_step: 2.5, median_dur_min: 0.25 },
      { key: "argon", label: "Gemini 4 Argon", deprecated: true, sunset_date: "2026-11-30", runs: 6000, runs_5h: 200, runs_7d: 2000, rework_runs: null, clean_pct: null, cache_pct: 80, avg_steps: 6, sec_per_step: 2.5, median_dur_min: 0.25 },
    ],
    by_project: [{ key: "proj-a", project_id: "proj-a", label: "Proj A", runs: 12345, runs_5h: 400, runs_7d: 4000, rework_runs: 100, clean_pct: 98.4, cache_pct: 81, avg_steps: 6, sec_per_step: 2.5, median_dur_min: 0.25 }],
    effort_medians: { subagents: [], models: [], projects: [] },
  }),
};
let plotOpts = null; const origRP = V9.SpeedPlot.renderPlot; V9.SpeedPlot.renderPlot = (h, o) => { plotOpts = o; return origRP(h, o); };
V9.SpeedCard.render(speedBundle);
assert.strictEqual(V9.SpeedCard.getState().showDeprecated, false);
assert.strictEqual(plotOpts.data, speedBundle.speed_first_pass);
assert.strictEqual(plotOpts.data.by_model.length, 2);
assert.strictEqual(plotOpts.data._hideDepCtx, undefined);
assert.strictEqual(speedCard.querySelectorAll(".v9-speed-dot").length, 10000);
assert.ok(speedCard.innerHTML.includes("10,000 of 12,345 runs plotted"));
const leadRow = speedCard.querySelector('tbody tr[data-speed-key="lead-architect"]');
const fpVal = leadRow && leadRow.querySelector(".v9-fp-val");
assert.strictEqual(fpVal && fpVal.textContent, "\u2014");
assert.strictEqual(leadRow.querySelector('td[data-col="rework_runs"]')?.textContent, "\u2014");
assert.ok(!leadRow.textContent.includes("NaN%"));

speedCard.querySelector('[data-speed-view="projects"]').click();
assert.strictEqual(speedCard.querySelectorAll(".v9-speed-dot").length, 10000);

speedCard.querySelector('[data-speed-view="models"]').click();
assert.ok(speedCard.innerHTML.includes("Deprecated (1)"));
assert.ok(!speedCard.innerHTML.includes('data-speed-key="argon"'));
assert.strictEqual(speedCard.querySelectorAll(".v9-speed-dot").length, 5000);
assert.ok(plotOpts.data !== speedBundle.speed_first_pass && plotOpts.data._hideDepCtx.depRoleMap === null && plotOpts.data._hideDepCtx.includeDepRole === false);
speedCard.querySelector('[data-speed-view="subagents"]').click();
V9.SpeedCard.render({ period: { preset: "mtd" }, speed_first_pass: Object.assign({}, speedBundle.speed_first_pass, { scatter_runs: [], total_runs: 12345 }) });
assert.ok(!speedCard.innerHTML.includes("runs plotted"));
const mixSpd = Array.from({ length: 10 }, (_, i) => ({ r: "partner-sentinel", m: "claude_sonnet_5_5", e: "M", b: "5h", ts: 1766000000 - i, st: 5, sps: 2, dm: 0.2, rw: 0, fp: 100, sv: 100, sf: 0, rl: 0, fs: 0, eo: 1, ch: 80, tk: 12000, p: "proj-a", cid: "s1", mn: i < 2 ? 1 : 0 }));
V9.SpeedCard.render({ period: { preset: "mtd" }, speed_first_pass: Object.assign({}, V9.SpeedRuns.packIndividualRuns(mixSpd, 10), { schema_version: 2, has_cache_data: true, total_runs: 25, model_total_runs: 25, by_role: [{ key: "partner-sentinel", label: "Partner Sentinel", deprecated: false, runs: 25, runs_5h: 10, runs_7d: 15, rework_runs: 0, clean_pct: 100, cache_pct: 80, avg_steps: 5, sec_per_step: 2, median_dur_min: 0.2 }], by_model: [], by_project: [], effort_medians: { subagents: [], models: [], projects: [] } }) });
assert.ok(speedCard.innerHTML.includes("8 of 25 runs plotted"));

// 2. PlotGuideData + PlotHelp: Market Cost copy & zero "API-equivalent"
const gEntry = JSON.stringify(V9.PlotGuideData.ENTRIES.billing_scatter);
assert.ok(gEntry.includes("Market Cost per run") && gEntry.includes("Market Cost") && !gEntry.includes("API-equivalent"));
const helpDef = JSON.stringify(V9.PlotHelp.getContent("billing_scatter"));
const helpCt = JSON.stringify(V9.PlotHelp.getContent("billing_scatter", "cost_tokens"));
const helpCc = JSON.stringify(V9.PlotHelp.getContent("billing_scatter", "cache_cost"));
for (const hStr of [helpDef, helpCt, helpCc]) {
  assert.ok(hStr.includes("Market Cost"), "Missing Market Cost in PlotHelp");
  assert.ok(!hStr.includes("API-equivalent"), "Unexpected API-equivalent in PlotHelp");
}

// 3. BillingClient footnote & markdown plan share copy
seed("div", "v9BillingKpiGrid", document.body);
const billHost = seed("div", "v9ClientBillingHost", document.body);
V9.BillingClient.render({
  period: { preset: "mtd" },
  home_billing: {
    unattributed_market_value_usd: 12.5, unattributed_api_usd: 3.25,
    project_cost_rows: [{ project_id: "proj-a", project_name: "Proj A", tokens: 10000, direct_api_usd: 1.0, market_value_usd: 5.0, pct_of_total_cost: 100 }],
    summary: { plan_usd: 20, credits_usd: 0, direct_api_usd: 4.25, actual_spend_usd: 24.25, market_value_usd: 17.5, unattributed_api_usd: 3.25 },
  },
});
assert.ok(billHost.innerHTML.includes("$12.50 workstation-level Market Value ($3.25 metered API)"));
const md = V9.BillingClient.formatClientSummaryMarkdown({ period: { preset: "mtd", label: "MTD" }, project_billing: { project_id: "proj-a", project_name: "Proj A", pool_share_pct: 42.5, true_allocated_cost_usd: 8.5, market_value_usd: 15, tokens: 1000, session_cost_ledger: [] } });
assert.ok(md.includes("42.5% plan share") && !md.includes("market share"));

// 4. DemoSpeed: deprecated_role_count === 0 and all by_role deprecated === false
const demo = V9.DemoSpeed.decorateSpeed({
  generated_at: "2026-12-20T12:00:00Z",
  subagent_list: [
    { role: "partner-backup", label: "Partner Backup", runs: 14, steps: 200, dominant_model_key: "gpt_oss_120b" },
    { role: "lead-architect", label: "Lead Architect", runs: 12, steps: 180, dominant_model_key: "argon" },
  ],
  model_usage_vs_target: [
    { model_key: "argon", label: "Gemini 4 Argon", actual_calls: 180, deprecated: true, sunset_date: "2026-11-30" },
    { model_key: "gpt_oss_120b", label: "GPT-OSS 120B", actual_calls: 140, deprecated: true, sunset_date: "2026-11-30" },
  ],
});
assert.strictEqual(demo.speed_first_pass.deprecated_role_count, 0);
assert.ok(demo.speed_first_pass.by_role.every((r) => r.deprecated === false && r.sunset_date === null));
console.log(JSON.stringify({ ok: true }));
""")
    assert out["ok"] is True


def test_p1_ledger_and_aggregator_edge_cases(tmp_path: Path) -> None:
    """Verify P1 ledger, token, date, rework, and cross-project title guards."""
    now_ep = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    agg = stats_aggregator.init_agg_state()
    assert stats_aggregator.fold_orphaned_and_archived(
        agg, {"c_sql": {"is_subagent": True, "step_count": 0}}, {}, {"conversations": []}, set(),
        s_iso="2026-12-01", e_iso="2026-12-20", target_pid="", parent_model_map={}, main_mk="hydrogen",
        main_switch_date="", agent_target_map={}, bg_dir=tmp_path,
    ) == 0
    pm = {"p1": {"project_id": "p1", "project_name": "P1"}, "p2": {"project_id": "p2", "project_name": "P2"}}
    ld = {"conversations": {
        "c_foreign": {"project_id": "p2", "title": "Secret Foreign Title", "mtime": now_ep - 600, "by_date_model": {"2026-12-19": {"hydrogen": {"steps": 1, "tokens": 100}}}},
        "c_sub": {"is_subagent": True, "parent_id": "c_foreign", "agent_name": "gemini-surgeon", "project_id": "p1", "mtime": now_ep - 600, "sub_turns": [{"date": "2026-12-19", "ts": now_ep - 600, "steps": 2, "tokens": 500, "in_tok": 0, "out_tok": 500, "edit_ops": None}, {"date": "2026-12-19", "ts": now_ep - 500, "steps": 2, "tokens": 200, "model_key": ""}]},
        "c_bad_ds": {"is_subagent": True, "agent_name": "partner-sentinel", "project_id": "p1", "mtime": now_ep - 600, "by_date_model": {"2026-99-99": {"hydrogen": {"steps": 5, "tokens": 1000}}}},
    }}
    arch = speed_ledger.collect_archived_speed_runs(ld, set(), s_iso="2026-12-01", e_iso="2026-12-20", now_ep=now_ep, projects_map=pm, model_labels={}, target_pid="p1")
    assert len(arch) == 2 and all(r["_stitle"] != "Secret Foreign Title" for r in arch)
    assert arch[0].get("_no_rw") is True and arch[0]["_tok"] <= 500 and arch[1]["m"] != ""
    assert not any(r["r"] == "partner-sentinel" for r in arch)
    assert speed_ledger._norm_display_day("2026-99-99") == ""
    assert speed_ledger._norm_display_day("2026-12-15T18:00:00Z") == speed_ledger.epoch_to_display_date(datetime(2026, 12, 15, 18, 0, tzinfo=timezone.utc).timestamp())
