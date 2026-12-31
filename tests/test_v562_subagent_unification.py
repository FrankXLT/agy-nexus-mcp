#!/usr/bin/env python3
"""tests/test_v562_subagent_unification.py -- Hermetic Wave 9 Subagent Unification & Parity Suite."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR, V9_DIR = ROOT_DIR / "src", ROOT_DIR / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (  # noqa: E402
    cost_ledger,
    speed_helpers,
    speed_horizons,
    speed_ledger,
    speed_telemetry,
    stats_aggregator,
    stats_metrics,
    stats_series,
)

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
    get tHead() { return this.tagName === "TABLE" ? (this.querySelector("thead") || null) : null; },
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
  location: { search: "", hash: "#speed", pathname: "/web/", hostname: "localhost", origin: "http://localhost" }, history: { replaceState() {} },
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


def _turn(ds: str, ts_val: float, mk: str, eff: str, steps: int = 4, in_tok: int = 1000, ch_tok: int = 800, out_tok: int = 200) -> dict[str, Any]:
    return {
        "date": ds, "ts": ts_val, "active_s": 20.0, "steps": steps, "model_key": mk, "effort": eff,
        "in_tok": in_tok, "cache_tok": ch_tok, "out_tok": out_tok, "tokens": in_tok + out_tok,
        "edit_ops": 1, "rework_loops": 0, "failed_steps": 0, "gross_lines": 10, "surv_lines": 10,
    }


def test_partner_pool_guard_unit_and_telemetry_cost_ledger(tmp_path: Path) -> None:
    """Partner Pool guard rewrites generic/Google keys to claude_sonnet_5_5 while preserving explicit Claude/failover models."""
    for role in ("partner-sentinel", "partner-specialist"):
        for raw, norm in (("", "carbon"), ("pro", "carbon"), ("flash", "hydrogen"), ("argon", "argon"), ("carbon", "carbon")):
            assert speed_ledger.guard_partner_model_key(role, raw, norm) == "claude_sonnet_5_5"
        assert speed_ledger.guard_partner_model_key(role, "claude_opus_5_5", "claude_opus_5_5") == "claude_opus_5_5"
        assert speed_ledger.guard_partner_model_key(role, "claude_sonnet_5_5", "claude_sonnet_5_5") == "claude_sonnet_5_5"
    assert speed_ledger.guard_partner_model_key("partner-sentinel", "", "claude_opus_5_5") == "claude_opus_5_5"

    for raw, norm in (("", "carbon"), ("pro", "argon"), ("flash", "hydrogen"), ("carbon", "carbon")):
        assert speed_ledger.guard_partner_model_key("partner-backup", raw, norm) == "claude_sonnet_5_5"
    assert speed_ledger.guard_partner_model_key("partner-backup", "gpt_oss_120b", "gpt_oss_120b") == "gpt_oss_120b"

    sent_entry = cost_ledger.build_conv_ledger_entry(
        "c_sent_entry", {"day_models": {"2026-12-19": {"pro": 4}}, "day_model_tokens": {"2026-12-19": {"pro": 2000}}},
        is_subagent=True, agent_name="partner-sentinel", resolved_model="claude_opus_5_5", bg_dir=tmp_path,
    )
    assert set(sent_entry["by_date_model"]["2026-12-19"]) == {"claude_opus_5_5"}
    pid_meta, _pn_meta, _ws_meta = cost_ledger._resolve_archived_project_meta(
        {"project_id": "ws:my-proj", "workspace": "/repo/my-proj"},
        {"proj-1": {"name": "My Proj", "workspace_paths": ["/repo/my-proj"]}},
    )
    assert pid_meta == "proj-1"

    now_ep = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    conv_cache = {
        "c_sent_live": {"sub_turns": [_turn("2026-12-19", now_ep - 1000, "pro", "H"), _turn("2026-12-19", now_ep - 900, "claude_opus_5_5", "H")]},
        "c_spec_live": {"sub_turns": [_turn("2026-12-19", now_ep - 800, "carbon", "M"), _turn("2026-12-19", now_ep - 700, "flash", "M")]},
        "c_back_live": {"sub_turns": [_turn("2026-12-19", now_ep - 600, "flash", "M"), _turn("2026-12-19", now_ep - 500, "gpt_oss_120b", "M")]},
    }
    db_convs = {
        "c_sent_live": {"is_subagent": True, "agent_name": "partner-sentinel", "project_id": "p1", "last_updated_ts": now_ep - 900},
        "c_spec_live": {"is_subagent": True, "agent_name": "partner-specialist", "project_id": "p1", "last_updated_ts": now_ep - 700},
        "c_back_live": {"is_subagent": True, "agent_name": "partner-backup", "project_id": "p1", "last_updated_ts": now_ep - 500},
    }
    ledger = {"conversations": {
        "c_sent_arch": {"is_subagent": True, "agent_name": "partner-sentinel", "project_id": "p1", "mtime": now_ep - 86400 * 5, "by_date_model": {"2026-12-15": {"argon": {"steps": 3, "tokens": 3000, "cost_usd_micros": 100000}}}},
        "c_back_arch": {"is_subagent": True, "agent_name": "partner-backup", "project_id": "p1", "mtime": now_ep - 86400 * 6, "by_date_model": {"2026-12-14": {"gpt_oss_120b": {"steps": 4, "tokens": 4000, "cost_usd_micros": 120000}}}},
    }}
    payload = speed_telemetry.build_speed_first_pass_payload(
        conv_cache, db_convs, s_iso="2026-11-01", e_iso="2026-12-20", now_ep=now_ep, bg_dir=tmp_path, ledger=ledger,
    )
    by_m = {m["key"]: m for m in payload["by_model"]}
    assert set(by_m) == {"claude_sonnet_5_5", "claude_opus_5_5", "gpt_oss_120b"}
    assert "argon" not in by_m and "carbon" not in by_m and "hydrogen" not in by_m

    arch = cost_ledger.collect_archived_ledger_totals(ledger, set(), "2026-11-01", "2026-12-20", bg_dir=tmp_path)
    assert arch["model_steps"]["claude_sonnet_5_5"] == 3 and arch["model_steps"]["argon"] == 0
    assert arch["model_steps"]["gpt_oss_120b"] == 4
    u_in, c_in, out_t = cost_ledger.split_estimated_tokens(3000)
    exp_cm = cost_ledger.compute_step_cost_micros("claude_sonnet_5_5", "2026-12-15", u_in, c_in, out_t, bg_dir=tmp_path)
    exp_sav = cost_ledger.compute_cache_savings_micros("claude_sonnet_5_5", "2026-12-15", c_in, bg_dir=tmp_path)
    assert arch["model_cost_micros"]["claude_sonnet_5_5"] == exp_cm and arch["model_cost_micros"]["claude_sonnet_5_5"] != 100000
    assert arch["model_cache_savings"]["claude_sonnet_5_5"] == exp_sav


def test_active_target_model_and_extra_model_count(tmp_path: Path) -> None:
    """by_role and build_subagent_list_rows emit target_model_key, target_model_label, extra_model_count, and is_registered."""
    now_ep = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    conv_cache = {
        "c_scout": {"sub_turns": [_turn("2026-12-18", now_ep - 3600, "hydrogen", "M"), _turn("2026-11-20", now_ep - 86400 * 30, "flash_3_8", "M")]},
        "c_lead": {"sub_turns": [_turn("2026-11-18", now_ep - 86400 * 32, "argon", "H")]},
        "c_self": {"sub_turns": [_turn("2026-12-19", now_ep - 1800, "hydrogen", "L")]},
    }
    db_convs = {
        "c_scout": {"is_subagent": True, "agent_name": "repo-scout", "last_updated_ts": now_ep - 3600},
        "c_lead": {"is_subagent": True, "agent_name": "lead-architect", "last_updated_ts": now_ep - 86400 * 32},
        "c_self": {"is_subagent": True, "agent_name": "self", "last_updated_ts": now_ep - 1800},
    }
    p = speed_telemetry.build_speed_first_pass_payload(conv_cache, db_convs, s_iso="2026-11-01", e_iso="2026-12-20", now_ep=now_ep, bg_dir=tmp_path)
    by_r = {r["key"]: r for r in p["by_role"]}
    assert by_r["repo-scout"]["target_model_key"] == "hydrogen"
    assert by_r["repo-scout"]["target_model_label"] == "Gemini 4 Hydrogen"
    assert by_r["repo-scout"]["extra_model_count"] == 1
    assert by_r["repo-scout"]["is_registered"] is True

    assert by_r["lead-architect"]["target_model_key"] == "carbon"
    assert by_r["lead-architect"]["extra_model_count"] == 1
    assert by_r["lead-architect"]["is_registered"] is True
    assert by_r["self"]["is_registered"] is False

    agg = stats_aggregator.init_agg_state()
    agg["subagent_roles"]["repo-scout"] = {"steps": 12, "tokens": 4000, "runs": 2, "cost_usd_micros": 1000}
    agg["role_model_votes"]["repo-scout"] = {"hydrogen": 6, "flash_3_8": 6}
    agg["subagent_roles"]["lead-architect"] = {"steps": 8, "tokens": 3000, "runs": 1, "cost_usd_micros": 2000}
    agg["role_model_votes"]["lead-architect"] = {"argon": 8}
    agg["subagent_roles"]["self"] = {"steps": 4, "tokens": 1000, "runs": 1, "cost_usd_micros": 500}
    agg["role_model_votes"]["self"] = {"hydrogen": 4}
    rows = {r["role"]: r for r in stats_metrics.build_subagent_list_rows(
        agg, 1, 1.0, set(), False,
        resolve_model_fn=stats_series.resolve_subagent_model,
        short_labels=stats_series.MODEL_SHORT_LABELS,
        e_iso="2026-12-20", parent_model_map={}, main_mk="hydrogen", main_switch_date="", agent_target_map={},
    )}
    assert rows["repo-scout"]["target_model_key"] == "hydrogen"
    assert rows["repo-scout"]["target_model_label"] == "Gemini 4 Hydrogen"
    assert rows["repo-scout"]["extra_model_count"] == 1 and rows["repo-scout"]["is_registered"] is True
    assert rows["lead-architect"]["target_model_key"] == "carbon"
    assert rows["lead-architect"]["extra_model_count"] == 1 and rows["lead-architect"]["is_registered"] is True
    assert rows["self"]["is_registered"] is False
    norm_rows = {r["role"]: r for r in stats_metrics.build_subagent_list_rows(
        agg, 1, 1.0, set(), False, resolve_model_fn=stats_series.resolve_subagent_model, short_labels=stats_series.MODEL_SHORT_LABELS,
        e_iso="2026-12-20", parent_model_map={}, main_mk="hydrogen", main_switch_date="", agent_target_map={"repo-scout": "Gemini 4 Argon", "lead-architect": "inherit"},
    )}
    assert norm_rows["repo-scout"]["target_model_key"] == "argon" and norm_rows["lead-architect"]["target_model_key"] == "carbon"


def test_one_to_one_subagent_run_count_parity(tmp_path: Path) -> None:
    """Multi-day Case B archived subagents and SQLite-only orphans each emit exactly 1 run across aggregator and speed telemetry."""
    now_ep = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
    ledger = {"conversations": {
        "c_multi_case_b": {
            "is_subagent": True, "agent_name": "gemini-surgeon", "project_id": "p1", "mtime": now_ep - 86400 * 2,
            "by_date_model": {
                "2026-12-10": {"hydrogen": {"steps": 5, "tokens": 2000, "uncached_input_tokens": 500, "cached_input_tokens": 1000, "output_tokens": 500, "cost_usd_micros": 10000}},
                "2026-12-12": {"helium": {"steps": 7, "tokens": 3000, "uncached_input_tokens": 1000, "cached_input_tokens": 1500, "output_tokens": 500, "cost_usd_micros": 15000}},
            },
        },
    }}
    arch_runs = speed_ledger.collect_archived_speed_runs(
        ledger, set(), s_iso="2026-12-01", e_iso="2026-12-20", now_ep=now_ep, projects_map=None, model_labels={}, target_pid="p1",
    )
    assert len(arch_runs) == 1 and arch_runs[0]["st"] == 12
    arch_agg = cost_ledger.collect_archived_ledger_totals(ledger, set(), "2026-12-01", "2026-12-20", allowed_project_id="p1", bg_dir=tmp_path)
    assert arch_agg["subagent_roles"]["gemini-surgeon"]["runs"] == 1

    db_convs = {
        "p_root": {"is_subagent": False, "title": "Root", "project_id": "p1", "workspace": "/ws/p1", "last_modified": "2026-12-19T10:00:00Z", "last_updated_ts": now_ep - 7200, "step_count": 3},
        "c_orphan": {"is_subagent": True, "parent_id": "p_root", "agent_name": "test-auditor", "project_id": "p1", "last_modified": "2026-12-19T10:05:00Z", "last_updated_ts": now_ep - 6900, "step_count": 6},
    }
    agg = stats_aggregator.init_agg_state()
    stats_aggregator.fold_orphaned_and_archived(
        agg, db_convs, {}, {"conversations": {}}, set(),
        s_iso="2026-12-01", e_iso="2026-12-20", target_pid="p1", parent_model_map={}, main_mk="hydrogen",
        main_switch_date="", agent_target_map={}, bg_dir=tmp_path,
    )
    orph_runs = speed_ledger.collect_orphaned_speed_runs(
        db_convs, set(), {"conversations": {}}, s_iso="2026-12-01", e_iso="2026-12-20",
        now_ep=now_ep, projects_map=None, model_labels={}, target_pid="p1", bg_dir=tmp_path,
    )
    orph_payload = speed_telemetry.build_speed_first_pass_payload(
        {}, db_convs, s_iso="2026-12-01", e_iso="2026-12-20", now_ep=now_ep, target_pid="p1", bg_dir=tmp_path,
    )
    assert agg["subagent_roles"]["test-auditor"]["runs"] == 1
    assert len(orph_runs) == 1 and orph_runs[0]["r"] == "test-auditor"
    assert orph_payload["total_runs"] == 1 and orph_payload["by_role"][0]["runs"] == 1


def test_per_view_scatter_budget_and_cap_view_runs(tmp_path: Path) -> None:
    """10k scatter budget applies per-view independently for subagents and main chat in Python and Node VM plots."""
    def _mk_runs(n: int, is_main: bool) -> list[dict[str, Any]]:
        return [{
            "r": "swarm-orchestrator" if is_main else ("gemini-surgeon" if i % 2 == 0 else "repo-scout"),
            "m": "carbon" if is_main else "hydrogen", "e": "M", "b": "5h", "ts": 1766000000 - i,
            "st": 5, "sps": 2.0, "dm": 0.2, "rw": 0, "fp": 100.0, "sv": 100.0, "sf": False,
            "rl": 0, "fs": 0, "eo": 1, "ch": 80.0, "_tok": 1000, "_pid": "p1", "_cid": f"c{i}", "_main": is_main,
            "cu": 0.01, "cs": 0.005,
        } for i in range(n)]

    all_16k = _mk_runs(12000, False) + _mk_runs(4000, True)
    packed_10k = speed_horizons.pack_individual_scatter_runs(all_16k, max_scatter_runs=10000)
    mn_idx = packed_10k["scatter_cols"].index("mn")
    sub_packed = sum(1 for row in packed_10k["scatter_runs"] if row[mn_idx] == 0)
    main_packed = sum(1 for row in packed_10k["scatter_runs"] if row[mn_idx] == 1)
    assert sub_packed == 10000 and main_packed == 4000 and len(packed_10k["scatter_runs"]) == 14000

    scaled = _mk_runs(15, False) + _mk_runs(15, True)
    sel_10 = speed_helpers.select_per_view_scatter_runs(scaled, 10, speed_horizons._ind_sort_key)
    assert sum(1 for x in sel_10 if not x["_main"]) == 10
    assert sum(1 for x in sel_10 if x["_main"]) == 10

    packed_10 = speed_horizons.pack_individual_scatter_runs(scaled, max_scatter_runs=10)
    out = _run_node(tmp_path, "test_v562_cap_view.cjs", f"""
for (const f of ["v9_ui_shared.js", "v9_state.js", "v9_subagent_shared.js", "v9_speed_log.js", "v9_speed_trends.js", "v9_speed_runs.js", "v9_speed_plot.js", "v9_billing_scatter_plot.js"]) loadV9(f);
const V9 = window.AgyV9;
assert.strictEqual(V9.SubagentShared.resolveCap(-5), 10000);
assert.strictEqual(V9.SubagentShared.resolveCap(Infinity), 10000);
assert.deepStrictEqual(V9.SubagentShared.capViewRuns("bad", 10), []);
assert.deepStrictEqual(V9.SubagentShared.capViewRuns([1, 2, 3], 0.4), [1]);
assert.strictEqual(V9.SubagentShared.capViewRuns(Array.from({{ length: 15 }}, (_, i) => i), 10).length, 10);
const data = Object.assign({json.dumps(packed_10)}, {{
  schema_version: 2, has_cost_data: true, has_cache_data: true,
  by_role: [
    {{ key: "gemini-surgeon", label: "Gemini Surgeon", runs: 8, clean_pct: 100, cache_pct: 80, avg_steps: 5, sec_per_step: 2, median_dur_min: 0.2, cost_usd: 0.08, avg_cost_usd: 0.01, eff_usd_per_1m: 10, total_tokens: 8000 }},
    {{ key: "repo-scout", label: "Repo Scout", runs: 7, clean_pct: 100, cache_pct: 80, avg_steps: 5, sec_per_step: 2, median_dur_min: 0.2, cost_usd: 0.07, avg_cost_usd: 0.01, eff_usd_per_1m: 10, total_tokens: 7000 }},
  ],
  by_model: [
    {{ key: "hydrogen", label: "Gemini 4 Hydrogen", runs: 15, clean_pct: 100, cache_pct: 80, avg_steps: 5, sec_per_step: 2, median_dur_min: 0.2, cost_usd: 0.15, avg_cost_usd: 0.01, eff_usd_per_1m: 10, total_tokens: 15000 }},
    {{ key: "carbon", label: "Gemini 4 Carbon", runs: 15, clean_pct: 100, cache_pct: 80, avg_steps: 5, sec_per_step: 2, median_dur_min: 0.2, cost_usd: 0.15, avg_cost_usd: 0.01, eff_usd_per_1m: 10, total_tokens: 15000 }},
  ],
  by_project: [], effort_medians: {{ subagents: [], models: [], projects: [] }},
}});
const sHost = seed("div", "sHost", document.body), bHost = seed("div", "bHost", document.body);
V9.SpeedPlot.renderPlot(sHost, {{ data, view: "subagents", overlay: "scatter", xKey: "tokens", yKey: "cache" }});
V9.BillingScatterPlot.renderPlot(bHost, {{ data, view: "subagents", overlay: "scatter", xKey: "tokens", yKey: "cost_usd" }});
console.log(JSON.stringify({{ sDots: sHost.querySelectorAll(".v9-speed-dot").length, bDots: bHost.querySelectorAll(".v9-speed-dot").length }}));
""")
    assert out["sDots"] == 10 and out["bDots"] == 10


def test_dark_theme_low_mechanical_contrast() -> None:
    """Dark and dark-paper --v9-role-test-auditor and --v9-role-repo-scout achieve >= 3.0:1 WCAG contrast over dark tracks."""
    css = (V9_DIR / "v9_palettes.css").read_text(encoding="utf-8")

    def _rgba(theme: str, var_name: str) -> tuple[float, float, float, float]:
        blk = re.search(rf'\[data-theme="{re.escape(theme)}"\]\s*\{{([^}}]+)\}}', css)
        assert blk, f"Missing theme block for {theme}"
        m = re.search(rf'{re.escape(var_name)}\s*:\s*rgba\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)\s*\)', blk.group(1))
        assert m, f"Missing {var_name} rgba() in {theme}"
        return tuple(float(m.group(i)) for i in range(1, 5))  # type: ignore[return-value]

    def _lum(rgb: tuple[float, float, float]) -> float:
        def _lin(c: float) -> float:
            s = c / 255.0
            return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
        return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])

    def _contrast(rgba: tuple[float, float, float, float], bg: tuple[int, int, int]) -> float:
        a = rgba[3]
        comp = (rgba[0] * a + bg[0] * (1.0 - a), rgba[1] * a + bg[1] * (1.0 - a), rgba[2] * a + bg[2] * (1.0 - a))
        l1, l2 = _lum(comp), _lum(bg)
        return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

    for theme, bg_tracks in (
        ("dark", ((0x1E, 0x29, 0x3B), (0x0F, 0x17, 0x2A))),
        ("dark-paper", ((0x29, 0x25, 0x24),)),
    ):
        for var in ("--v9-role-test-auditor", "--v9-role-repo-scout"):
            rgba = _rgba(theme, var)
            for bg in bg_tracks:
                assert _contrast(rgba, bg) >= 3.0, f"{theme} {var} contrast < 3.0 on {bg}"


def test_frontend_subagent_unification_vm(tmp_path: Path) -> None:
    """Verify Title Case labels, [H]/[M]/[L] badges, data-solo-key, Model +N tooltips, and collapsible Other Roles (1) across all 3 cards."""
    out = _run_node(tmp_path, "test_v562_subagent_vm.cjs", r"""
for (const f of [
  "v9_ui_shared.js", "v9_state.js", "v9_table_sort.js", "v9_subagent_shared.js", "v9_spark_bars.js",
  "v9_opposing_caliper.js", "v9_workload_tables.js", "v9_speed_log.js", "v9_speed_trends.js", "v9_speed_runs.js",
  "v9_speed_plot.js", "v9_speed_card.js", "v9_billing_scatter_plot.js", "v9_billing_scatter.js",
]) loadV9(f);
const V9 = window.AgyV9;

const roles = [
  { role: "gemini-surgeon", key: "gemini-surgeon", is_registered: true, effort: "H", runs: 10, steps: 80, tokens: 20000, cost_usd: 0.4, avg_cost_usd: 0.04, eff_usd_per_1m: 20, cache_pct: 80, clean_pct: 95, avg_steps: 8, sec_per_step: 2, median_dur_min: 0.25, target_model_key: "hydrogen", target_model_label: "Gemini 4 Hydrogen", dominant_model_key: "hydrogen", dominant_model_label: "Gemini 4 Hydrogen", extra_model_count: 0, recent_models: [{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", runs: 10, pct: 100 }] },
  { role: "repo-scout", key: "repo-scout", is_registered: true, effort: "M", runs: 6, steps: 30, tokens: 9000, cost_usd: 0.12, avg_cost_usd: 0.02, eff_usd_per_1m: 13.3, cache_pct: 75, clean_pct: 90, avg_steps: 5, sec_per_step: 1.5, median_dur_min: 0.12, target_model_key: "hydrogen", target_model_label: "Gemini 4 Hydrogen", dominant_model_key: "hydrogen", dominant_model_label: "Gemini 4 Hydrogen", extra_model_count: 2, recent_models: [{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", runs: 4, pct: 66.7 }, { model_key: "flash_3_8", label: "Gemini 3.8 Flash", runs: 2, pct: 33.3 }] },
  { role: "lead-architect", key: "lead-architect", is_registered: true, effort: "H", runs: 4, steps: 28, tokens: 12000, cost_usd: 0.36, avg_cost_usd: 0.09, eff_usd_per_1m: 30, cache_pct: 85, clean_pct: 100, avg_steps: 7, sec_per_step: 3, median_dur_min: 0.35, target_model_key: "carbon", target_model_label: "Gemini 4 Carbon", dominant_model_key: "argon", dominant_model_label: "Gemini 4 Argon", extra_model_count: 1, recent_models: [{ model_key: "argon", label: "Gemini 4 Argon", runs: 4, pct: 100 }] },
  { role: "partner-specialist", key: "partner-specialist", is_registered: true, effort: "M", runs: 3, steps: 18, tokens: 7000, cost_usd: 0.21, avg_cost_usd: 0.07, eff_usd_per_1m: 30, cache_pct: 78, clean_pct: 100, avg_steps: 6, sec_per_step: 2.2, median_dur_min: 0.22, target_model_key: "claude_sonnet_5_5", target_model_label: "Claude Sonnet 5.5", dominant_model_key: "claude_sonnet_5_5", dominant_model_label: "Claude Sonnet 5.5", extra_model_count: 0, recent_models: [{ model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", runs: 3, pct: 100 }] },
  { role: "test-auditor", key: "test-auditor", is_registered: true, effort: "L", runs: 2, steps: 8, tokens: 2000, cost_usd: 0.04, avg_cost_usd: 0.02, eff_usd_per_1m: 20, cache_pct: 70, clean_pct: 100, avg_steps: 4, sec_per_step: 1.1, median_dur_min: 0.08, target_model_key: "hydrogen", target_model_label: "Gemini 4 Hydrogen", dominant_model_key: "hydrogen", dominant_model_label: "Gemini 4 Hydrogen", extra_model_count: 0, recent_models: [{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", runs: 2, pct: 100 }] },
  { role: "self", key: "self", is_registered: false, effort: "L", runs: 1, steps: 4, tokens: 1000, cost_usd: 0.02, avg_cost_usd: 0.02, eff_usd_per_1m: 20, cache_pct: 60, clean_pct: 100, avg_steps: 4, sec_per_step: 1, median_dur_min: 0.07, target_model_key: "hydrogen", target_model_label: "Gemini 4 Hydrogen", dominant_model_key: "hydrogen", dominant_model_label: "Gemini 4 Hydrogen", extra_model_count: 0, recent_models: [{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", runs: 1, pct: 100 }] },
];

// 1. WorkloadTables subagent card (unified OpposingCaliper rows with data-solo-key)
const wlWrap = seed("div", "wlWrap", document.body, "v9-table-scroll");
const wlTbl = seed("table", "wlTbl", wlWrap);
seed("thead", "wlHead", wlTbl);
const wlBody = seed("tbody", "v9SubagentTableBody", wlTbl);
seed("div", "v9SubPlotSub", document.body);
V9.WorkloadTables.renderSubagentSection({ subagent_list: roles });
assert.ok(wlBody.querySelector('tr[data-solo-key="gemini-surgeon"]'));
assert.ok(!wlBody.querySelector('tr[data-solo-key="self"]'));
const wlRollBtn = wlBody.querySelector(".v9-opp-dep-toggle");
assert.ok(wlRollBtn && wlRollBtn.textContent.includes("Other Roles (1)") && wlRollBtn.getAttribute("aria-expanded") === "false");
const wlScout = wlBody.querySelector('tr[data-solo-key="repo-scout"]');
assert.ok(wlScout.textContent.includes("Repo Scout") && wlScout.querySelector(".v9-effort-pill")?.textContent === "M");
assert.strictEqual(wlScout.querySelector(".v9-dom-model")?.textContent, "Gemini 4 Hydrogen");
const wlLead = wlBody.querySelector('tr[data-solo-key="lead-architect"]');
assert.strictEqual(wlLead.querySelector(".v9-dom-model")?.textContent, "Gemini 4 Argon");
assert.strictEqual(wlBody.querySelector('tr[data-solo-key="partner-specialist"] .v9-dom-model')?.textContent, "Claude Sonnet 5.5");
assert.strictEqual(wlBody.querySelector('tr[data-solo-key="test-auditor"] .v9-effort-pill')?.textContent, "L");
wlRollBtn.click();
assert.ok(wlBody.querySelector('tr[data-solo-key="self"]') && wlBody.querySelector(".v9-opp-dep-toggle")?.getAttribute("aria-expanded") === "true");

// 2. SpeedCard subagents view
const speedCard = seed("article", "v9SpeedCard", document.body);
const speedData = { schema_version: 2, has_cache_data: true, total_runs: 26, model_total_runs: 26, by_role: roles, by_model: [], by_project: [], effort_medians: { subagents: [], models: [], projects: [] }, scatter_runs: [] };
V9.SpeedCard.render({ period: { preset: "mtd" }, speed_first_pass: speedData });
assert.ok(!speedCard.querySelector('tbody tr[data-speed-key="self"]'));
const spBtn0 = speedCard.querySelector('[data-sub-other-toggle="1"]');
assert.ok(spBtn0 && spBtn0.textContent.includes("Other Roles (1)") && spBtn0.getAttribute("aria-expanded") === "false");
const spScout = speedCard.querySelector('tbody tr[data-speed-key="repo-scout"]');
assert.ok(spScout.textContent.includes("Repo Scout") && spScout.querySelector(".v9-speed-effort-badge")?.textContent === "M");
assert.ok(spScout.querySelector(".v9-sub-primary")?.textContent === "Gemini 4 Hydrogen" && spScout.querySelector(".v9-sub-more")?.textContent === "+2");
assert.ok((spScout.querySelector(".v9-sub-more")?.getAttribute("title") || "").includes("Gemini 3.8 Flash"));
spBtn0.click();
assert.ok(speedCard.querySelector('tbody tr[data-speed-key="self"]') && speedCard.querySelector('[data-sub-other-toggle="1"]')?.getAttribute("aria-expanded") === "true");

// 3. BillingScatter subagents view
const billCard = seed("article", "v9BillingScatterCard", document.body);
V9.BillingScatter.render({ period: { preset: "mtd" }, billing_scatter: Object.assign({}, speedData, { has_cost_data: true, total_cost_usd: 1.15, scatter_runs: [] }) });
billCard.querySelector('[data-bill-scatter-view="subagents"]').click();
assert.ok(!billCard.querySelector('tbody tr[data-bill-scatter-key="self"]'));
const bsBtn0 = billCard.querySelector('[data-sub-other-toggle="1"]');
assert.ok(bsBtn0 && bsBtn0.textContent.includes("Other Roles (1)") && bsBtn0.getAttribute("aria-expanded") === "false");
const bsSurg = billCard.querySelector('tbody tr[data-bill-scatter-key="gemini-surgeon"]');
assert.ok(bsSurg.textContent.includes("Gemini Surgeon") && bsSurg.querySelector(".v9-speed-effort-badge")?.textContent === "H");
bsBtn0.click();
assert.ok(billCard.querySelector('tbody tr[data-bill-scatter-key="self"]') && billCard.querySelector('[data-sub-other-toggle="1"]')?.getAttribute("aria-expanded") === "true");

const seenBadgeArgs = [], origBuildBadge = V9.SubagentShared.buildModelBadgeHtml;
V9.SubagentShared.buildModelBadgeHtml = function(item, escFn, normFn) {
  const outBadge = origBuildBadge.apply(this, arguments);
  seenBadgeArgs.push({ role: item.role || item.key, hasEsc: typeof escFn === "function", hasNorm: typeof normFn === "function", badgeText: outBadge?.text, normCheck: typeof normFn === "function" ? normFn("Gemini 4 Hydrogen (inherited)", "\u2014") : "" });
  return outBadge;
};
V9.BillingScatter.render({ period: { preset: "mtd" }, billing_scatter: Object.assign({}, speedData, { has_cost_data: true, total_cost_usd: 1.15, scatter_runs: [], by_role: [
  Object.assign({}, roles[4], { target_model_label: "Gemini 4 Hydrogen (inherited)", dominant_model_label: "Gemini 4 Hydrogen (inherited)" }),
  Object.assign({}, roles[3], { target_model_label: "Gemini 4 Hydrogen (alpha)", dominant_model_label: "Gemini 4 Hydrogen (alpha)" }),
] }) });
V9.SubagentShared.buildModelBadgeHtml = origBuildBadge;
const audBadge = seenBadgeArgs.find((x) => x.role === "test-auditor");
assert.ok(audBadge && audBadge.hasEsc && audBadge.hasNorm && audBadge.normCheck === "Gemini 4 Hydrogen" && audBadge.badgeText === "Gemini 4 Hydrogen");
assert.strictEqual(billCard.querySelector('tbody tr[data-bill-scatter-key="test-auditor"] .v9-sub-primary')?.textContent, "Gemini 4 Hydrogen");

V9.TableSort.setSort("subagents", "model", "asc");
V9.WorkloadTables.renderSubagentSection({ subagent_list: [
  Object.assign({}, roles[4], { target_model_label: "Gemini 4 Hydrogen (inherited)", dominant_model_label: "Gemini 4 Hydrogen (inherited)" }),
  Object.assign({}, roles[3], { target_model_label: "Gemini 4 Hydrogen (alpha)", dominant_model_label: "Gemini 4 Hydrogen (alpha)" }),
] });
assert.strictEqual(wlBody.querySelector('tr[data-solo-key="test-auditor"] .v9-dom-model')?.textContent, "Gemini 4 Hydrogen");
assert.deepStrictEqual(Array.from(wlBody.querySelectorAll("tr[data-solo-key]")).map((tr) => tr.getAttribute("data-solo-key")), ["test-auditor", "partner-specialist"]);

console.log(JSON.stringify({ ok: true }));
""")
    assert out["ok"] is True
