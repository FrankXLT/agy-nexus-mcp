#!/usr/bin/env python3
"""tests/test_v562_scatter_res_sync.py -- Hermetic regression suite for Wave 3 individual-run scatter, 10k cap, and Contours toggle."""
from __future__ import annotations

import inspect
import json
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from agy_nexus import speed_helpers, speed_horizons, speed_telemetry, stats_swr, web_routes

REPO_ROOT = Path(__file__).resolve().parents[1]
V9_DIR = REPO_ROOT / "web" / "v9"

_EXPECTED_RES_BUCKETS: dict[str, tuple[int, str]] = {
    "1h": (3600, "1h"), "6h": (21600, "6h"), "12h": (43200, "12h"), "1d": (86400, "1d"), "2d": (172800, "2d"),
    "1w": (604800, "1w"), "7d": (604800, "1w"), "2w": (1209600, "2w"), "1mo": (2592000, "1mo"), "30d": (2592000, "1mo"),
}

_NODE_VM_BASE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, sStore = {};
const unescHtml = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID_TAGS = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","line"]);
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const negs = [], core = part.replace(/:not\(([^)]+)\)/gi, (_, x) => { negs.push(x.trim()); return ""; });
  if (core && core !== "*") {
    const toks = core.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
    if (!toks || toks.join("") !== core) return false;
    const ok = toks.every((tok) => tok.startsWith("#") ? n.id === tok.slice(1) : (tok.startsWith(".") ? n.classList.contains(tok.slice(1)) : (tok.startsWith("[") ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === tok.toUpperCase())));
    if (!ok) return false;
  }
  return negs.every((sel) => (sel === ":disabled" ? !n.disabled : !matchSimple(n, sel)));
}
const matchesSel = (n, s) => splitSel(s).some((p) => { const parts = p.split(/\s+/).filter(Boolean); if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false; let cur = n.parentElement; for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; } return true; });
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function parseHtmlFragment(html) {
  const root = { children: [] }, stack = [root], re = /<\/?([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g; let m;
  while ((m = re.exec(html))) {
    if (m[3] !== undefined) { stack[stack.length - 1].children.push({ nodeType: 3, textContent: unescHtml(m[3]), children: [] }); continue; }
    const raw = m[0], tag = m[1].toLowerCase(), attrStr = m[2] || "";
    if (raw.startsWith("</")) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; } continue; }
    const el = mkEl(tag, ""), are = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g; let am;
    while ((am = are.exec(attrStr))) { if (am[1] !== "/") el.setAttribute(am[1], unescHtml(am[2] ?? am[3] ?? am[4] ?? "")); }
    const par = stack[stack.length - 1]; if (par.appendChild) par.appendChild(el); else par.children.push(el);
    if (!VOID_TAGS.has(tag) && !attrStr.trim().endsWith("/")) stack.push(el);
  }
  return root.children;
}
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {}, styleObj = { setProperty(k, v) { styleObj[k] = String(v); }, removeProperty(k) { delete styleObj[k]; }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false,
    isConnected: true, scrollLeft: 0, scrollTop: 0, clientWidth: 760, clientHeight: 320, offsetWidth: 0, offsetHeight: 0, _text: "", _html: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get childNodes() { return this.children; }, get firstChild() { return this.children[0] || null; },
    get firstElementChild() { return this.children.find((c) => c && c.nodeType === 1) || null; },
    get tHead() { return this.children.find((c) => c.tagName === "THEAD") || null; }, get rows() { return this.children.filter((c) => c.tagName === "TR"); }, get options() { return this.children.filter((c) => c.tagName === "OPTION"); },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseHtmlFragment(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k in { open: 1, hidden: 1, disabled: 1 }) node[k] = true; if (k === "value") node.value = s; if (k.startsWith("data-")) node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())] = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return (k in { open: 1, hidden: 1, disabled: 1 }) ? Boolean(node[k] || k in attrs) : k in attrs; }, removeAttribute(k) { delete attrs[k]; if (k in { open: 1, hidden: 1, disabled: 1 }) node[k] = false; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; }, remove() { if (node.parentElement) node.parentElement.removeChild(node); }, append(...items) { items.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; },
    getBoundingClientRect() { return { left: 100, top: 100, right: 200, bottom: 200, width: node.clientWidth || 16, height: node.clientHeight || 16 }; },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; }, contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", ""), head = mkEl("head", "");
const document = {
  documentElement: docEl, head, body, readyState: "complete", activeElement: body, getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }), querySelectorAll: (s) => walk(body).concat(walk(head)).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
};
function ResizeObserverMock(cb) { this.cb = cb; this.targets = []; }
ResizeObserverMock.prototype.observe = function(el) { this.targets.push(el); }; ResizeObserverMock.prototype.disconnect = function() {};
const ctx = {
  URL, URLSearchParams, Intl, encodeURIComponent, process, console, ResizeObserver: ResizeObserverMock, Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  getComputedStyle: () => ({ fontSize: "16px", getPropertyValue: () => "" }), matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: (k) => (k in sStore ? sStore[k] : null), setItem: (k, v) => { sStore[k] = String(v); }, removeItem: (k) => { delete sStore[k]; } },
  innerWidth: 1440, innerHeight: 900, location: { search: "", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" }, history: { replaceState() {} }, document, scrollTo() {},
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  requestAnimationFrame: (fn) => { fn(); return 1; }, cancelAnimationFrame() {}, setTimeout: () => 1, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
};
ctx.window = ctx.globalThis = ctx;
ctx.seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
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


def test_all_eight_resolution_mappings_and_legacy_fallback() -> None:
    """1. Verify all 8 resolution mappings, numeric hour aliases, rejections, and legacy fallback."""
    expected_norm = {
        "1h": "1h", "6h": "6h", "12h": "12h", "1d": "1d", "2d": "2d",
        "1w": "1w", "7d": "1w", "2w": "2w", "1mo": "1mo", "30d": "1mo",
        " 1D ": "1d", " 1MO ": "1mo", " 7D ": "1w",
        1: "1h", 6: "6h", 12: "12h", 24: "1d", 48: "2d", 168: "1w", 336: "2w", 720: "1mo",
        "1": "1h", "6": "6h", "12": "12h", "24": "1d", "48": "2d", "168": "1w", "336": "2w", "720": "1mo",
    }
    for raw, canon in expected_norm.items():
        assert speed_helpers.normalize_scatter_res(raw) == canon
    for bad in (None, True, False, "bogus", "", "   ", 0, -24, 3.5):
        assert speed_helpers.normalize_scatter_res(bad) == ""  # type: ignore[arg-type]

    for raw, (sec, lbl) in _EXPECTED_RES_BUCKETS.items():
        assert speed_helpers.resolve_scatter_bucket(365, 24, raw) == (sec, lbl)
    for hrs, canon in ((1, "1h"), (6, "6h"), (12, "12h"), (24, "1d"), (48, "2d"), (168, "1w"), (336, "2w"), (720, "1mo")):
        assert speed_helpers.resolve_scatter_bucket(365, 24, str(hrs)) == _EXPECTED_RES_BUCKETS[canon]

    # Legacy fallback when resolution=""
    assert speed_helpers.resolve_scatter_bucket(14, None, "") == (21600, "6h")
    assert speed_helpers.resolve_scatter_bucket(90, None, "") == (86400, "1d")
    assert speed_helpers.resolve_scatter_bucket(120, None, "") == (604800, "7d")
    assert speed_helpers.resolve_scatter_bucket(90, 6, "") == (21600, "6h")

    # speed_telemetry._choose_bucket_size delegates identically
    assert speed_telemetry._choose_bucket_size("2026-01-01", "2026-01-14", None, "") == (21600, "6h")
    assert speed_telemetry._choose_bucket_size("2026-01-01", "2026-03-31", None, "") == (86400, "1d")
    assert speed_telemetry._choose_bucket_size("2026-01-01", "2026-05-01", None, "") == (604800, "7d")
    assert speed_telemetry._choose_bucket_size("2026-01-01", "2026-12-31", 24, "2d") == (172800, "2d")


def _build_synthetic_turns(
    entities: list[tuple[str, str, bool]], *, start_dt: datetime, days: int, slots_per_day: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], str, str, float]:
    step_s, conv_cache, db_convs = 86400 // slots_per_day, {}, {}
    end_dt = start_dt + timedelta(days=days - 1)
    s_iso, e_iso, now_ep = start_dt.date().isoformat(), end_dt.date().isoformat(), (end_dt + timedelta(hours=23)).timestamp()
    for idx, (role, mk, is_sub) in enumerate(entities):
        cid, turns = (f"sub-{idx}-{role}" if is_sub else f"main-{idx}"), []
        for d in range(days):
            day_dt = start_dt + timedelta(days=d)
            day_s = day_dt.date().isoformat()
            for sl in range(slots_per_day):
                turns.append({
                    "date": day_s, "ts": day_dt.timestamp() + sl * step_s + 900.0, "steps": 6 + ((d + sl) % 5), "active_s": 18.0,
                    "model_key": mk, "effort": "M", "edit_ops": 2, "rework_loops": 0, "failed_steps": 0,
                    "gross_lines": 20, "surv_lines": 19, "in_tok": 1000, "cache_tok": 800, "tokens": 1200,
                })
        conv_cache[cid] = {"sub_turns": turns}
        db_convs[cid] = (
            {"is_subagent": True, "parent_id": f"root-{idx}", "agent_name": role, "project_id": f"proj-{idx % 2}", "workspace": f"/synth/proj-{idx % 2}", "last_updated_ts": now_ep}
            if is_sub else
            {"is_subagent": False, "title": f"Main {idx}", "project_id": f"proj-{idx % 2}", "workspace": f"/synth/proj-{idx % 2}", "last_updated_ts": now_ep}
        )
    return conv_cache, db_convs, s_iso, e_iso, now_ep


def test_individual_scatter_invariance_cap_and_compact_payload() -> None:
    """2. Verify 10,000 individual-run cap, resolution invariance on 88d QTD, 4,220-run cloud, and zero orphan strings."""
    assert speed_helpers.DEFAULT_MAX_SCATTER_RUNS == 10000
    assert speed_telemetry.DEFAULT_MAX_SCATTER_RUNS == 10000
    assert speed_horizons.DEFAULT_MAX_SCATTER_RUNS == 10000
    assert inspect.signature(speed_telemetry.build_speed_first_pass_payload).parameters["max_scatter_runs"].default == 10000
    assert inspect.signature(speed_horizons.build_project_and_session_speed).parameters["max_scatter_runs"].default == 10000
    assert inspect.signature(speed_horizons.pack_individual_scatter_runs).parameters["max_scatter_runs"].default == 10000

    # 88-day QTD window with multiple turns/day across subagents & main chat: resolution only updates bar metadata
    cc_qtd, db_qtd, s_qtd, e_qtd, now_qtd = _build_synthetic_turns(
        [("gemini-surgeon", "hydrogen", True), ("test-auditor", "carbon", True), ("swarm-orchestrator", "hydrogen", False)],
        start_dt=datetime(2026, 10, 1, tzinfo=timezone.utc), days=88, slots_per_day=3,
    )
    qtd_base = speed_telemetry.build_speed_first_pass_payload(cc_qtd, db_qtd, s_iso=s_qtd, e_iso=e_qtd, now_ep=now_qtd, resolution="6h")
    assert (qtd_base["bucket_seconds"], qtd_base["bucket_label"]) == (21600, "6h")
    assert qtd_base["scatter_mode"] == "individual" and qtd_base["scatter_cap"] == 10000
    assert qtd_base["scatter_cols"] == list(speed_horizons.SCATTER_COLS)
    assert len(qtd_base["scatter_runs"]) == 88 * 3 * 3
    mn_col = qtd_base["scatter_cols"].index("mn")
    assert {r[mn_col] for r in qtd_base["scatter_runs"]} == {0, 1}
    for res in ("1d", "2d", "1w", "1mo"):
        p_res = speed_telemetry.build_speed_first_pass_payload(cc_qtd, db_qtd, s_iso=s_qtd, e_iso=e_qtd, now_ep=now_qtd, resolution=res)
        assert (p_res["bucket_seconds"], p_res["bucket_label"]) == _EXPECTED_RES_BUCKETS[res]
        assert p_res["scatter_mode"] == "individual" and p_res["scatter_cap"] == 10000
        assert p_res["scatter_runs"] == qtd_base["scatter_runs"]
        assert p_res["scatter_tables"] == qtd_base["scatter_tables"]
        assert p_res["scatter_cols"] == qtd_base["scatter_cols"]
        assert p_res["runs"] == p_res["model_runs"] == p_res["project_runs"] == p_res["session_runs"] == []

    # 4,220-run cloud: 5 entities x 211 days x 4 slots = 4,220 individual runs retained (mn differentiates main vs subagent)
    entities_5 = [
        ("gemini-surgeon", "hydrogen", True), ("repo-scout", "helium", True), ("test-auditor", "carbon", True),
        ("rapid-prototyper", "neon", True), ("swarm-orchestrator", "hydrogen", False),
    ]
    cc_4220, db_4220, s_4220, e_4220, now_4220 = _build_synthetic_turns(
        entities_5, start_dt=datetime(2026, 6, 1, tzinfo=timezone.utc), days=211, slots_per_day=4,
    )
    p_4220 = speed_telemetry.build_speed_first_pass_payload(cc_4220, db_4220, s_iso=s_4220, e_iso=e_4220, now_ep=now_4220, resolution="6h")
    assert p_4220["scatter_mode"] == "individual" and len(p_4220["scatter_runs"]) == 4220
    mn_vals = [r[mn_col] for r in p_4220["scatter_runs"]]
    assert mn_vals.count(0) == 4 * 211 * 4 and mn_vals.count(1) == 211 * 4

    # >10,000 total (8,161 sub + 2,040 main): per-view 10,000 cap retains all 10,201 runs, preserves rare cohort, newest runs, zero orphan strings
    cc_over, db_over, s_over, e_over, now_over = _build_synthetic_turns(
        entities_5, start_dt=datetime(2025, 1, 2, tzinfo=timezone.utc), days=510, slots_per_day=4,
    )
    cc_over["sub-rare"] = {"sub_turns": [{
        "date": s_over, "ts": datetime(2025, 1, 2, 0, 5, 0, tzinfo=timezone.utc).timestamp(),
        "steps": 5, "active_s": 10.0, "model_key": "claude_opus_5_5", "effort": "H",
        "edit_ops": 1, "rework_loops": 0, "failed_steps": 0, "gross_lines": 10, "surv_lines": 10,
        "in_tok": 500, "cache_tok": 400, "tokens": 600,
    }]}
    db_over["sub-rare"] = {"is_subagent": True, "parent_id": "root-rare", "agent_name": "lead-architect", "project_id": "proj-rare", "workspace": "/synth/proj-rare", "last_updated_ts": now_over}
    p_over = speed_telemetry.build_speed_first_pass_payload(cc_over, db_over, s_iso=s_over, e_iso=e_over, now_ep=now_over, resolution="6h")
    assert p_over["scatter_mode"] == "individual" and p_over["scatter_cap"] == 10000 and len(p_over["scatter_runs"]) == 10201
    assert (over_mn := [r[mn_col] for r in p_over["scatter_runs"]]).count(0) == 8161 and over_mn.count(1) == 2040 and p_over["runs"] == p_over["model_runs"] == p_over["project_runs"] == p_over["session_runs"] == []
    cols, tbls = {k: i for i, k in enumerate(p_over["scatter_cols"])}, p_over["scatter_tables"]
    assert {"gemini-surgeon", "repo-scout", "test-auditor", "rapid-prototyper", "swarm-orchestrator", "lead-architect"} <= {tbls["r"][r[cols["r"]]] for r in p_over["scatter_runs"]}
    assert {"hydrogen", "helium", "carbon", "neon", "claude_opus_5_5"} <= {tbls["m"][r[cols["m"]]] for r in p_over["scatter_runs"]}
    assert {"proj-0", "proj-1", "proj-rare"} <= {tbls["p"][r[cols["p"]]] for r in p_over["scatter_runs"]}
    max_ts_expected = max(t["ts"] for t in cc_over["sub-0-gemini-surgeon"]["sub_turns"])
    gs_idx = tbls["r"].index("gemini-surgeon")
    assert max(r[cols["ts"]] for r in p_over["scatter_runs"] if r[cols["r"]] == gs_idx) == int(round(max_ts_expected))
    for tk in ("r", "m", "p", "c"):
        used = {r[cols[tk]] for r in p_over["scatter_runs"] if r[cols[tk]] >= 0}
        assert used == set(range(len(tbls[tk])))


def test_cache_key_and_query_param_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """3. Verify 16-tuple cache keys, SWR/warm default guards, buildStatsKey allowlist, and v9_app.js period guard."""
    monkeypatch.setenv("QUOTA_STATE_FILE", str(tmp_path / "quota_state.json"))
    for attr in ("AGY_DATA_DIR", "AGY_BRAIN_DIR", "AGY_DB_FILE", "AGY_CONFIG_DIR", "AGY_BG_DIR"):
        monkeypatch.setattr(web_routes, attr, str(tmp_path / attr.lower()))

    d = {k: tmp_path / k for k in ("data_dir", "brain_dir", "db_file", "config_dir", "bg_dir")}
    swr_keys = {res: stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, **d, resolution=res) for res in ("", "1d", "2d", "1w", "6h")}
    route_keys = {res: web_routes._build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, resolution=res) for res in ("", "1d", "2d", "1w", "6h")}
    for keys_map in (swr_keys, route_keys):
        assert all(len(k) == 16 for k in keys_map.values())
        assert len({k[15] for k in keys_map.values()}) == 5
        for res, k in keys_map.items():
            assert k[15] == res
    assert stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, **d, resolution="7d")[15] == "1w"
    assert stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, **d, resolution="bogus")[15] == ""
    assert web_routes._build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, resolution="7d")[15] == "1w"

    stats_swr.clear_swr_cache()
    with web_routes._STATS_CACHE_LOCK:
        web_routes._STATS_CACHE.clear()
    try:
        qsig = stats_swr.get_quota_signature(d["bg_dir"], d["data_dir"])
        res_k = stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, **d, resolution="1d")
        stats_swr._swr_cache_put(res_k, {"tag": "res_1d"}, b"{}", qsig, time.monotonic(), stats_swr._SWR_CACHE_GEN)
        assert stats_swr.get_cached_default_bundle(d["data_dir"], d["bg_dir"], brain_dir=d["brain_dir"], db_file=d["db_file"], config_dir=d["config_dir"]) is None

        # Warm lookup for default "" must NOT return a non-default res="6h" entry from _STATS_CACHE
        non_def_k = web_routes._build_stats_cache_key("current_month", "month", "to_date", 0, "", "", True, False, resolution="6h")
        with web_routes._STATS_CACHE_LOCK:
            web_routes._STATS_CACHE[non_def_k] = (time.monotonic(), b'{"tag":"warm_6h"}')
        assert web_routes._get_warm_stats_bundle("") is None
        assert web_routes._get_warm_stats_bundle("6h") == {"tag": "warm_6h"}

        def_k = stats_swr.build_stats_cache_key("current_month", "month", "to_date", 0, "", "", False, True, **d, resolution="")
        stats_swr._swr_cache_put(def_k, {"tag": "default_empty"}, b"{}", qsig, time.monotonic(), stats_swr._SWR_CACHE_GEN)
        got = stats_swr.get_cached_default_bundle(d["data_dir"], d["bg_dir"], brain_dir=d["brain_dir"], db_file=d["db_file"], config_dir=d["config_dir"])
        assert got == {"tag": "default_empty"}
    finally:
        stats_swr.clear_swr_cache()
        with web_routes._STATS_CACHE_LOCK:
            web_routes._STATS_CACHE.clear()

    out = _run_node(r"""
loadV9("v9_auth_boot.js");
const boot = window.V9AuthBoot;
const kEmpty = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0 });
const kEmptyStr = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "" });
const kBogus = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "bogus" });
const kProto1 = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "toString" });
const kProto2 = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "constructor" });
const kBool = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: true });
const kObj = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: { toString: () => "1d" } });
const k7d = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "7d" });
const k30d = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "30d" });
const k24 = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "24" });
const k48Num = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: 48 });
const k1d = boot.buildStatsKey({ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "1d" });
const k2d = boot.buildStatsKey({ timeframe: "quarter", horizon_mode: "rolling", offset: 0, res: "2d" });
const k6h = boot.buildStatsKey("?timeframe=quarter&mode=rolling&res=6h");
const pgCalls = [], apiUrls = [], demoCalls = [], keyCalls = [], origBuildKey = boot.buildStatsKey;
boot.buildStatsKey = (arg) => { keyCalls.push(arg); return origBuildKey(arg); };
window.AgyV9 = {
  state: { cockpitView: "analytics", surfaceView: "analytics", wsSubView: "docs", timeframe: "quarter", mode: "rolling", offset: 0, metric: "steps", soloProject: "", resolution: "6h", preferredResolution: "6h", demoMode: false, passphrase: "", sessionUnlocked: false, openProjects: new Set(), showAllSessionsForProject: new Set(), projectCapturesLoaded: new Set(), projectCapturesPending: new Set() },
  urlParams: new URLSearchParams(), AuthBoot: boot, applyTheme() {}, applyDensity() {}, bindDialogLightDismiss() {}, syncUrlState() {},
  PeriodGrid: {
    measureActivePlotWidth: () => 960,
    defaultResolutionFor: (_tf, _m, b) => { pgCalls.push({ fn: "def", b }); return "1d"; },
    autoCoarsenResolution: (_tf, _m, r, _w, opts) => { pgCalls.push({ fn: "coarsen", r, b: opts && "bundle" in opts ? opts.bundle : "NO_OPTS" }); return r; },
  },
  DemoAdapter: { getDemoStatsBundle: (tf, hm, off, pid, opts) => { demoCalls.push({ tf, hm, off, pid, opts }); return { period: { timeframe: tf, horizon_mode: hm, offset: off }, speed_first_pass: { bucket_label: opts?.res || "1d" } }; } },
  apiFetch: async (url) => { apiUrls.push(url); return { period: { timeframe: window.AgyV9.state.timeframe, horizon_mode: window.AgyV9.state.mode, offset: window.AgyV9.state.offset }, speed_first_pass: { bucket_label: "6h" } }; },
};
loadV9("v9_app.js");
const V9 = window.AgyV9, st = V9.state;
st.sessionUnlocked = true;
st.bundle = { period: { timeframe: "month", horizon_mode: "to_date", offset: 0 }, speed_first_pass: { bucket_label: "1d" } };
await V9.loadStats({ forceFresh: true });
const crossGuardBundle = (pgCalls.find((c) => c.fn === "coarsen") || { b: "MISSING" }).b;
pgCalls.length = 0; st.bundle = { timeframe: "quarter", horizon_mode: "rolling", offset: 0, speed_first_pass: { bucket_label: "1d" } };
await V9.loadStats({ forceFresh: true });
const noPeriodGuardBundle = (pgCalls.find((c) => c.fn === "coarsen") || { b: "MISSING" }).b;
pgCalls.length = 0; st.resolution = "2d"; st.preferredResolution = "2d";
st.bundle = { period: { timeframe: "quarter", horizon_mode: "rolling", offset: 0 }, speed_first_pass: { bucket_label: "6h" } };
await V9.loadStats({ forceFresh: true });
const sameGuardBundle = (pgCalls.find((c) => c.fn === "coarsen") || { b: null }).b;
pgCalls.length = 0; st.offset = -1;
await V9.loadStats({ forceFresh: true });
const offsetMismatchBundle = (pgCalls.find((c) => c.fn === "coarsen") || { b: "MISSING" }).b;
st.offset = 0; st.demoMode = true; st.resolution = "1w"; st.preferredResolution = "1w";
await V9.loadStats();
const statsUrls = apiUrls.filter((u) => u.startsWith("/web/api/stats?"));
console.log(JSON.stringify({ kEmpty, kEmptyStr, kBogus, kProto1, kProto2, kBool, kObj, k7d, k30d, k24, k48Num, k1d, k2d, k6h, keyCalls, statsUrls, demoCalls, crossGuardBundle, noPeriodGuardBundle, offsetMismatchBundle, sameGuardTf: sameGuardBundle?.period?.timeframe || null }));
""")
    for rejected in ("kEmptyStr", "kBogus", "kProto1", "kProto2", "kBool", "kObj"):
        assert "&res=" not in out[rejected] and out[rejected] == out["kEmpty"], f"{rejected}={out[rejected]}"
    assert out["k7d"].endswith("&res=1w") and out["k30d"].endswith("&res=1mo")
    assert out["k24"].endswith("&res=1d") and out["k48Num"].endswith("&res=2d")
    assert out["k1d"].endswith("&res=1d") and out["k2d"].endswith("&res=2d") and out["k6h"].endswith("&res=6h")
    assert out["keyCalls"][0]["res"] == "6h" and out["keyCalls"][2]["res"] == "2d"
    assert "res=6h" in out["statsUrls"][0] and "res=2d" in out["statsUrls"][2]
    assert out["demoCalls"][0]["opts"] == {"res": "1w"}
    assert out["crossGuardBundle"] is None and out["noPeriodGuardBundle"] is None and out["offsetMismatchBundle"] is None
    assert out["sameGuardTf"] == "quarter"


def test_footer_slice_labels_and_popover_verbatim_node_vm() -> None:
    """4. Verify Wave 6 Cache/Pace presets, log-Y Pace, Contours, migration, fallback, popover & locked scales."""
    out = _run_node(r"""
loadV9("v9_ui_shared.js"); loadV9("v9_state.js"); loadV9("v9_table_sort.js");
loadV9("v9_speed_log.js"); loadV9("v9_speed_trends.js"); loadV9("v9_speed_runs.js"); loadV9("v9_speed_plot.js"); loadV9("v9_speed_card.js");
const V9 = window.AgyV9, card = seed("article", "v9SpeedCard", document.body);
const packed = V9.SpeedRuns.packIndividualRuns([
  { r: "gemini-surgeon", m: "hydrogen", e: "M", b: "5h", ts: 1734700800, st: 14, sps: 2.4, dm: 0.56, rw: 0, fp: 96.0, sv: 94.0, sf: false, rl: 0, fs: 0, eo: 3, ch: 82.0, tk: 24000, p: "proj-a", cid: "sess-1", mn: 0 },
  { r: "test-auditor", m: "carbon", e: "H", b: "7d", ts: 1734600000, st: 20, sps: 12.5, dm: 4.2, rw: 1, fp: 88.0, sv: 90.0, sf: false, rl: 1, fs: 0, eo: 4, ch: 68.0, tk: 120000, p: "proj-b", cid: "sess-2", mn: 0 },
], 10000);
const indData = Object.assign({
  bucket_label: "1d", total_runs: 20, has_cache_data: true,
  by_role: [{ key: "gemini-surgeon", label: "Gemini Surgeon", model_key: "hydrogen", model_label: "Gemini 4 Hydrogen", runs: 12, runs_5h: 4, runs_7d: 8, clean_pct: 96.0, cache_pct: 82.0, sec_per_step: 2.4, median_dur_min: 0.56, avg_steps: 14, tokens_per_run: 24000 }, { key: "test-auditor", label: "Test Auditor", model_key: "carbon", model_label: "Gemini 4 Carbon", runs: 8, runs_5h: 0, runs_7d: 8, clean_pct: 88.0, cache_pct: 68.0, sec_per_step: 12.5, median_dur_min: 4.2, avg_steps: 20, tokens_per_run: 120000 }],
  by_model: [{ key: "hydrogen", label: "Gemini 4 Hydrogen", runs: 12, clean_pct: 96.0, cache_pct: 82.0, sec_per_step: 2.4, tokens_per_run: 24000 }, { key: "carbon", label: "Gemini 4 Carbon", runs: 8, clean_pct: 88.0, cache_pct: 68.0, sec_per_step: 12.5, tokens_per_run: 120000 }],
  by_project: [{ key: "proj-a", label: "Project A", runs: 12, clean_pct: 96.0, cache_pct: 82.0, sec_per_step: 2.4, tokens_per_run: 24000 }, { key: "proj-b", label: "Project B", runs: 8, clean_pct: 88.0, cache_pct: 68.0, sec_per_step: 12.5, tokens_per_run: 120000 }],
  effort_medians: { subagents: [{ key: "gemini-surgeon", label: "Gemini Surgeon", effort: "L", runs: 4, clean_pct: 97.0, cache_pct: 79.0, sec_per_step: 1.8, tokens_per_run: 18000 }, { key: "gemini-surgeon", label: "Gemini Surgeon", effort: "M", runs: 5, clean_pct: 96.0, cache_pct: 82.0, sec_per_step: 2.4, tokens_per_run: 24000 }, { key: "test-auditor", label: "Test Auditor", effort: "H", runs: 8, clean_pct: 88.0, cache_pct: 68.0, sec_per_step: 12.5, tokens_per_run: 120000 }] },
  runs: [], model_runs: [], project_runs: [], session_runs: [],
}, packed);
V9.SpeedCard.render({ speed_first_pass: indData });
const bar0 = card.querySelector(".v9-speed-bridge-bar"), bridgeMeta = { role: bar0?.getAttribute("role"), controls: bar0?.getAttribute("aria-controls") };
const presetOpts = card.querySelector("[data-speed-preset-select]").options.map((o) => o.value), defPreset = V9.SpeedCard.getState().preset;
const cBtn = card.querySelector('.v9-speed-bridge-bar [data-speed-contours-toggle="1"]'), cPressedDefault = cBtn?.getAttribute("aria-pressed") || null;
const footToggleCache = Boolean(card.querySelector(".v9-speed-foot-legend [data-speed-contours-toggle]")), indFootCache = card.querySelector(".v9-speed-foot-legend")?.textContent || "", cacheHiCol = card.querySelectorAll("th.is-preset-col").map((n) => n.getAttribute("data-col"));
cBtn.click();
const cPressedAfter = card.querySelector('.v9-speed-bridge-bar [data-speed-contours-toggle="1"]')?.getAttribute("aria-pressed") || null, cStored = localStorage.getItem("v9_speed_show_contours");
const setPreset = (p) => { const s = card.querySelector("[data-speed-preset-select]"); s.value = p; s.dispatchEvent({ type: "change" }); };
setPreset("pace");
const togglePace = Boolean(card.querySelector('[data-speed-contours-toggle="1"]')), indFootPace = card.querySelector(".v9-speed-foot-legend")?.textContent || "", paceHiCol = card.querySelectorAll("th.is-preset-col").map((n) => n.getAttribute("data-col")), paceAxisCap = card.querySelector(".v9-speed-axis-cap")?.textContent || "";
loadV9("v9_speed_card.js"); const cPersisted = V9.SpeedCard.getState().showContours;
const retiredMig = ["first_pass", "survival", "rework"].map((r) => { localStorage.setItem("agy_v9_speed_card", JSON.stringify({ preset: r })); loadV9("v9_speed_card.js"); return V9.SpeedCard.getState().preset; });
V9.SpeedCard.render({ speed_first_pass: Object.assign({}, indData, { has_cache_data: false }) });
const noCacheSel = card.querySelector("[data-speed-preset-select] option[selected]")?.getAttribute("value") || "", noCacheOpts = card.querySelector("[data-speed-preset-select]").options.map((o) => o.value), noCacheToggle = Boolean(card.querySelector('[data-speed-contours-toggle="1"]'));

const popHost = seed("div", "v9PopHost", document.body); popHost.clientWidth = 760;
const qtdBundle = { period: { preset: "qtd" } }, readPop = () => ({ keys: popHost.querySelectorAll(".v9-speed-pop-k").map((n) => n.textContent), note: popHost.querySelector(".v9-speed-pop-note")?.textContent || "" });
V9.SpeedPlot.renderPlot(popHost, { data: indData, bundle: qtdBundle, view: "subagents", overlay: "scatter", difficulty: "combined", xKey: "tokens", yKey: "cache", preset: "cache" });
const combSpanBadges = popHost.querySelectorAll(".v9-speed-ring").map((g) => g.getAttribute("data-span-badge")), combSpanLbls = popHost.querySelectorAll(".v9-speed-ring .v9-speed-ring-lbl").map((n) => n.textContent);
const dotsG = popHost.querySelector("g.v9-speed-dots-layer"), dot0 = dotsG.querySelector(".v9-speed-dot");
const dotsGListeners = { click: (dotsG._ev.click || []).length, keydown: (dotsG._ev.keydown || []).length }, dotListeners = { click: (dot0._ev.click || []).length, keydown: (dot0._ev.keydown || []).length };
dot0.click(); const clickPop = readPop();
V9.SpeedPlot.renderPlot(popHost, { data: indData, bundle: qtdBundle, view: "subagents", overlay: "scatter", xKey: "tokens", yKey: "cache", preset: "cache", activePopoverId: "run:0" });
const activePop = readPop();
V9.SpeedPlot.renderPlot(popHost, { data: indData, bundle: qtdBundle, view: "subagents", overlay: "scatter", difficulty: "split", xKey: "tokens", yKey: "cache", preset: "cache" });
const splitBadges = popHost.querySelectorAll(".v9-speed-ring").map((g) => g.getAttribute("data-span-badge")), splitLbls = popHost.querySelectorAll(".v9-speed-ring .v9-speed-ring-lbl").map((n) => n.textContent);

const snapPlot = (o) => {
  V9.SpeedPlot.renderPlot(popHost, Object.assign({ data: indData, bundle: qtdBundle, xKey: "tokens", yKey: "cache", preset: "cache" }, o));
  const dg = popHost.querySelector("g.v9-speed-dots-layer"), lbls = popHost.querySelectorAll(".v9-speed-tick-lbl"), grids = popHost.querySelectorAll(".v9-speed-grid-line").map((n) => Number(n.getAttribute("y1")));
  return {
    xTicks: lbls.filter((n) => n.getAttribute("text-anchor") !== "end").map((n) => [n.getAttribute("x"), n.textContent]),
    yTicks: lbls.filter((n) => n.getAttribute("text-anchor") === "end").map((n) => [n.getAttribute("y"), n.textContent]),
    topGridY: Math.min(...grids), yCap: popHost.querySelector(".v9-speed-axis-cap")?.textContent || "",
    contours: popHost.querySelectorAll(".v9-speed-contour").map((n) => n.getAttribute("d")), contourLbls: popHost.querySelectorAll(".v9-speed-contour-lbl").map((n) => [n.getAttribute("x"), n.getAttribute("y"), n.textContent]),
    dots: dg ? dg.querySelectorAll(".v9-speed-dot").length : 0, dimDots: dg ? dg.querySelectorAll(".v9-speed-dot.is-dim").length : 0, unselRings: popHost.querySelectorAll(".v9-speed-rings-layer .v9-speed-ring").length,
  };
};
const scales = { models: snapPlot({ view: "models", overlay: "scatter" }), subagents: snapPlot({ view: "subagents", overlay: "scatter" }), projects: snapPlot({ view: "projects", overlay: "scatter" }), solo: snapPlot({ view: "subagents", overlay: "scatter", soloKey: "gemini-surgeon" }), off: snapPlot({ view: "subagents", overlay: "off" }) };
const paceScales = { models: snapPlot({ view: "models", overlay: "scatter", yKey: "sps", preset: "pace" }), subagents: snapPlot({ view: "subagents", overlay: "scatter", yKey: "sps", preset: "pace" }), projects: snapPlot({ view: "projects", overlay: "scatter", yKey: "sps", preset: "pace" }), solo: snapPlot({ view: "subagents", overlay: "scatter", yKey: "sps", preset: "pace", soloKey: "gemini-surgeon" }), off: snapPlot({ view: "subagents", overlay: "off", yKey: "sps", preset: "pace" }) };

const baseData = (lbl) => ({ bucket_label: lbl, total_runs: 12, by_role: [{ key: "gemini-surgeon", label: "Gemini Surgeon", model_key: "hydrogen", model_label: "Gemini 4 Hydrogen", runs: 12, runs_5h: 4, runs_7d: 8, clean_pct: 94.0, cache_pct: 80.0, sec_per_step: 2.5, median_dur_min: 1.5, avg_steps: 10 }], runs: [{ id: "r1", r: "gemini-surgeon", m: "hydrogen", e: "M", b: "5h", ts: 1700000000, st: 10, sps: 2.5, dm: 1.5, fp: 94.0, sv: 92.0, ch: 80.0, n: 4, rl: 0, fs: 0, eo: 2 }], effort_medians: { subagents: [] } });
const footerResults = {}, popResults = {};
for (const lbl of ["1h", "6h", "12h", "1d", "2d", "1w", "7d", "2w", "1mo", "bogus", ""]) { V9.SpeedCard.render({ speed_first_pass: baseData(lbl) }); footerResults[lbl] = card.querySelector(".v9-speed-foot-legend")?.textContent || ""; }
for (const rawLbl of ["  48h  ", "2w", "1mo", "custom-3d"]) { V9.SpeedPlot.renderPlot(popHost, { data: baseData(rawLbl), view: "subagents", overlay: "scatter", xKey: "sps", yKey: "clean", activePopoverId: "run:r1" }); popResults[rawLbl] = { sub: popHost.querySelector(".v9-speed-pop-sub")?.textContent || "", note: popHost.querySelector(".v9-speed-pop-note")?.textContent || "" }; }
console.log(JSON.stringify({ bridgeMeta, presetOpts, defPreset, cPressedDefault, footToggleCache, indFootCache, cacheHiCol, cPressedAfter, cStored, togglePace, indFootPace, paceHiCol, paceAxisCap, cPersisted, retiredMig, noCacheSel, noCacheOpts, noCacheToggle, combSpanBadges, combSpanLbls, splitBadges, splitLbls, scales, paceScales, dotsGListeners, dotListeners, clickPop, activePop, footerResults, popResults }));
""")
    assert out["bridgeMeta"] == {"role": "toolbar", "controls": "v9SpeedPlotHost"} and out["presetOpts"] == ["cache", "pace"] and out["defPreset"] == "cache"
    assert "1 dot = 1 run" in out["indFootCache"] and "slices" not in out["indFootCache"] and "Uncached equivalent contours: equal full-price token burn (cached = 10%, uncached = 100%; down-left = leaner)" in out["indFootCache"]
    assert "1 dot = 1 run" in out["indFootPace"] and "slices" not in out["indFootPace"] and "Uncached equivalent contours" not in out["indFootPace"]
    assert not out["footToggleCache"] and not out["togglePace"] and out["cacheHiCol"] == ["cache_pct"] and out["paceHiCol"] == ["sps"] and out["paceAxisCap"] == "Seconds per Step (log scale)"
    assert out["cPressedDefault"] == "true" and out["cPressedAfter"] == "false" and out["cStored"] == "0" and out["cPersisted"] is False
    assert out["retiredMig"] == ["cache", "cache", "cache"] and out["noCacheSel"] == "pace" and out["noCacheOpts"] == ["pace"] and not out["noCacheToggle"]
    assert out["combSpanBadges"] == ["Q", "Q"] and out["combSpanLbls"] == ["Q", "Q"] and all(b is None for b in out["splitBadges"]) and {"L", "M", "H"} <= set(out["splitLbls"])
    assert out["scales"]["solo"]["dots"] == 1 and out["scales"]["solo"]["dimDots"] == 0 and out["scales"]["solo"]["unselRings"] == 0
    ref_scale = {k: out["scales"]["models"][k] for k in ("xTicks", "yTicks", "contours", "contourLbls")}
    assert len(ref_scale["contours"]) >= 1 and len(ref_scale["xTicks"]) >= 2 and out["scales"]["models"]["topGridY"] == 46
    for mode_k in ("subagents", "projects", "solo", "off"):
        assert {k: out["scales"][mode_k][k] for k in ("xTicks", "yTicks", "contours", "contourLbls")} == ref_scale
    pace_ref = {k: out["paceScales"]["models"][k] for k in ("xTicks", "yTicks")}
    assert out["paceScales"]["models"]["topGridY"] == 30 and out["paceScales"]["models"]["contours"] == [] and out["paceScales"]["models"]["yCap"] == "Seconds per Step (log scale)"
    assert len(pace_ref["yTicks"]) >= 2 and all(t[1].endswith("s") for t in pace_ref["yTicks"]) and out["paceScales"]["solo"]["dots"] == 1
    for mode_k in ("subagents", "projects", "solo", "off"):
        assert {k: out["paceScales"][mode_k][k] for k in ("xTicks", "yTicks")} == pace_ref and out["paceScales"][mode_k]["contours"] == [] and out["paceScales"][mode_k]["topGridY"] == 30
    assert out["dotsGListeners"]["click"] >= 1 and out["dotsGListeners"]["keydown"] >= 1 and out["dotListeners"] == {"click": 0, "keydown": 0}
    req_pop_keys = {"Tokens per Run", "Cache Hit Rate", "Uncached Equivalent", "Steps", "Sec / Step", "Duration", "Timestamp"}
    for pop in (out["clickPop"], out["activePop"]):
        assert req_pop_keys <= set(pop["keys"]) and pop["note"] == "Single run (0\u20135h) \u00b7 this run's loops/failed; cohort totals above"
    for lbl in ("1h", "6h", "12h", "1d", "2d", "1w", "7d", "2w", "1mo"):
        assert f"{lbl} slices" in out["footerResults"][lbl]
    assert "slices" not in out["footerResults"]["bogus"] and "slices" not in out["footerResults"][""]
    for raw_lbl, trimmed in (("  48h  ", "48h"), ("2w", "2w"), ("1mo", "1mo"), ("custom-3d", "custom-3d")):
        assert f"4 runs \u00b7 {trimmed} slice" in out["popResults"][raw_lbl]["sub"] and f"4 runs, {trimmed} slice" in out["popResults"][raw_lbl]["note"]



def test_demo_parity_resolutions_and_snapshot_immutability() -> None:
    """5. Verify v9_speed_runs.js + v9_demo_speed.js + v9_demo_adapter.js individual scatter parity & snapshot immutability."""
    out = _run_node(r"""
window.AgyV9 = { state: {} }; loadV9("v9_speed_runs.js"); loadV9("v9_demo_speed.js"); loadV9("v9_demo_adapter.js");
const V9 = window.AgyV9, endSec = Math.floor(Date.UTC(2026, 11, 20, 12, 0, 0) / 1000), rawInd = [];
for (let i = 0; i < 60; i += 1) {
  rawInd.push({
    r: i % 5 === 4 ? "" : (i % 2 === 0 ? "gemini-surgeon" : "test-auditor"), m: i % 2 === 0 ? "hydrogen" : "carbon",
    e: "M", b: i < 2 ? "5h" : (i < 14 ? "7d" : "older"), ts: endSec - i * 86400, st: 12, sps: 2.8, dm: 0.6,
    rw: 0, fp: 95, sv: 94, sf: false, rl: 0, fs: 0, eo: 3, ch: 82, tk: 12000, p: "agy-nexus-mcp", cid: "sess-1", mn: i % 5 === 4 ? 1 : 0,
  });
}
const packed = V9.SpeedRuns.packIndividualRuns(rawInd, 10000);
const mkBaseBundle = (withSpeed) => ({
  timeframe: "quarter", horizon_mode: "rolling", generated_at: new Date(endSec * 1000).toISOString(), period: { start_date: "2026-09-22", end_date: "2026-12-20" },
  kpis: { window_steps: 2400, window_tool_calls: 1200, window_tokens: 900000, window_cost_usd: 12.0 },
  subagent_list: [{ role: "gemini-surgeon", runs: 240, steps: 2880, edit_ops: 600, rework_loops: 24 }, { role: "test-auditor", runs: 180, steps: 1800, edit_ops: 0, rework_loops: 0, is_read_only: true }],
  project_hierarchy: { top_projects: [{ project_id: "agy-nexus-mcp", project_name: "agy-nexus-mcp", window_steps: 2400, window_tokens: 900000, sessions: [{ conversation_id: "sess-1", title: "Main", window_steps: 2400, last_updated_ts: endSec }] }] },
  ...(withSpeed ? { speed_first_pass: Object.assign({
    schema_version: 2, window_start: "2026-09-22T00:00:00.000Z", window_end: new Date(endSec * 1000).toISOString(), generated_ts: endSec, bucket_seconds: 86400, bucket_label: "1d",
    total_runs: 48, model_total_runs: 60, runs_5h: 2, runs_7d: 14,
    by_role: [{ key: "gemini-surgeon", label: "Gemini Surgeon", runs: 24, clean_pct: 95 }, { key: "test-auditor", label: "Test Auditor", runs: 24, clean_pct: 95 }],
    by_model: [{ key: "hydrogen", label: "Gemini 4 Hydrogen", runs: 30, clean_pct: 95 }, { key: "carbon", label: "Gemini 4 Carbon", runs: 30, clean_pct: 95 }],
    by_project: [], by_session: [], effort_medians: { subagents: [], models: [], projects: [], sessions: [] },
    runs: [], model_runs: [], project_runs: [], session_runs: [],
  }, packed) } : {}),
});
window.AgyDemoSnapshot = { bundles: { current_month: mkBaseBundle(false), last_90d: mkBaseBundle(true) }, workspace_tree: { projects: [] } };
const beforeSnap = JSON.stringify(window.AgyDemoSnapshot), expectedPre = JSON.stringify(packed.scatter_runs), synth = {}, prebuilt = {};
const legacyLens = (sp) => [sp.runs, sp.model_runs, sp.project_runs, sp.session_runs].map((a) => Array.isArray(a) ? a.length : -1);
for (const res of ["6h", "12h", "1d", "2d", "1w", "2w", "1mo"]) {
  const bSynth = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "", { res }).speed_first_pass;
  synth[res] = { sec: bSynth.bucket_seconds, lbl: bSynth.bucket_label, mode: bSynth.scatter_mode, cnt: bSynth.scatter_runs.length, leg: legacyLens(bSynth) };
  const bPre = V9.DemoAdapter.getDemoStatsBundle("quarter", "rolling", 0, "", { res }).speed_first_pass;
  prebuilt[res] = { sec: bPre.bucket_seconds, lbl: bPre.bucket_label, mode: bPre.scatter_mode, cnt: bPre.scatter_runs.length, same: JSON.stringify(bPre.scatter_runs) === expectedPre, leg: legacyLens(bPre) };
}
const bProto = V9.DemoAdapter.getDemoStatsBundle("quarter", "rolling", 0, "", { res: "toString" });
const bCtor = V9.DemoAdapter.getDemoStatsBundle("quarter", "rolling", 0, "", { res: "constructor" });
const bNan = V9.DemoAdapter.getDemoStatsBundle("quarter", "rolling", 0, "", { res: "" });
console.log(JSON.stringify({
  synth, prebuilt, immutable: beforeSnap === JSON.stringify(window.AgyDemoSnapshot),
  protoRes: { sec: bProto.speed_first_pass.bucket_seconds, lbl: bProto.speed_first_pass.bucket_label },
  ctorRes: { sec: bCtor.speed_first_pass.bucket_seconds, lbl: bCtor.speed_first_pass.bucket_label },
  baseRes: { sec: bNan.speed_first_pass.bucket_seconds, lbl: bNan.speed_first_pass.bucket_label },
}));
""")
    assert out["immutable"] is True
    assert out["protoRes"] == out["baseRes"] and out["ctorRes"] == out["baseRes"]
    for res in ("6h", "12h", "1d", "2d", "1w", "2w", "1mo"):
        exp_sec, exp_lbl = _EXPECTED_RES_BUCKETS[res]
        assert out["synth"][res]["sec"] == exp_sec and out["synth"][res]["lbl"] == exp_lbl
        assert out["synth"][res]["mode"] == "individual" and out["synth"][res]["leg"] == [0, 0, 0, 0] and out["synth"][res]["cnt"] > 0
        assert out["prebuilt"][res]["sec"] == exp_sec and out["prebuilt"][res]["lbl"] == exp_lbl
        assert out["prebuilt"][res]["mode"] == "individual" and out["prebuilt"][res]["same"] is True
        assert out["prebuilt"][res]["cnt"] == 60 and out["prebuilt"][res]["leg"] == [0, 0, 0, 0]
    assert len({out["synth"][r]["cnt"] for r in ("6h", "12h", "1d", "2d", "1w", "2w", "1mo")}) == 1
