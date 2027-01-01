#!/usr/bin/env python3
"""Hermetic v5.6.6 Wave 3 regression tests for task-size telemetry, zero-jargon UX, and wire ms-floor."""
from __future__ import annotations

import ast
import asyncio
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
V9_DIR = REPO_ROOT / "web" / "v9"
for _p in (SRC_DIR, SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from agy_nexus import speed_helpers, speed_horizons, task_size_telemetry  # noqa: E402

_NODE_VM_SHIM = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, lsStore = {}, ssStore = {};
const walk = (r, out = []) => { for (const c of (r && r.children) || []) { out.push(c); walk(c, out); } return out; };
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const toks = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!toks || toks.join("") !== part) return false;
  return toks.every((t) => t[0] === "#" ? n.id === t.slice(1) : t[0] === "." ? n.classList.contains(t.slice(1))
    : t[0] === "[" ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(t); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === t.toUpperCase());
}
const matchesSel = (n, s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean).some((p) => {
  const pts = p.split(/\s+/).filter(Boolean); if (!pts.length || !matchSimple(n, pts[pts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = pts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, pts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
const unesc = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","line","polygon"]);
function parseFrag(html) {
  const root = { children: [] }, stack = [root], re = /<\/?([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g; let m;
  while ((m = re.exec(html))) {
    if (m[3] !== undefined) { stack[stack.length - 1].children.push({ nodeType: 3, textContent: unesc(m[3]), children: [] }); continue; }
    const raw = m[0], tag = m[1].toLowerCase(), attrStr = m[2] || "";
    if (raw.startsWith("</")) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; } continue; }
    const el = mkEl(tag, ""), are = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g; let am;
    while ((am = are.exec(attrStr))) { if (am[1] !== "/") el.setAttribute(am[1], unesc(am[2] ?? am[3] ?? am[4] ?? "")); }
    const par = stack[stack.length - 1]; if (par.appendChild) par.appendChild(el); else par.children.push(el);
    if (!VOID.has(tag) && !attrStr.trim().endsWith("/")) stack.push(el);
  }
  return root.children;
}
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, style: {}, dataset: {},
    value: "", hidden: false, disabled: false, isConnected: true, clientWidth: 920, clientHeight: 360, _text: "", _html: "",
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
    remove() { if (node.parentElement) node.parentElement.removeChild(node); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() {},
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), head = mkEl("head", "v9Head"), docEl = mkEl("html", "");
docEl.appendChild(head); docEl.appendChild(body);
const document = {
  documentElement: docEl, head, body, readyState: "complete",
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t), children: [] }),
  querySelectorAll: (s) => walk(docEl).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); },
};
const makeStorage = (obj) => ({ getItem: (k) => (k in obj ? obj[k] : null), setItem: (k, v) => { obj[k] = String(v); }, removeItem: (k) => { delete obj[k]; } });
const ctx = {
  URL, URLSearchParams, Intl, encodeURIComponent, console, setTimeout, clearTimeout,
  assert: require("node:assert/strict"), localStorage: makeStorage(lsStore), sessionStorage: makeStorage(ssStore),
  HTMLElement: { prototype: { popover: "" } }, innerWidth: 1440, innerHeight: 900, document,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); },
};
ctx.window = ctx.globalThis = ctx; ctx.V9 = ctx.AgyV9 = {};
ctx.seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
vm.createContext(ctx);
"""


def _run_node(script_body: str) -> dict[str, Any]:
    full_js = (
        f'{_NODE_VM_SHIM}\nconst loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx);\nctx.loadV9 = loadV9;\n'
        f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
    )
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False, timeout=20)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _load_script_mod(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _extract_js_strings(source: str) -> list[str]:
    """Extract string and template literal contents from JS source while ignoring comments, regexes, and identifiers."""
    out: list[str] = []
    i, n, prev = 0, len(source), ""
    while i < n:
        ch = source[i]
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            nl = source.find("\n", i + 2)
            i = n if nl < 0 else nl + 1
        elif ch == "/" and i + 1 < n and source[i + 1] == "*":
            end = source.find("*/", i + 2)
            i = n if end < 0 else end + 2
        elif ch == "/" and prev in "(,=:[!&|?{};\n+":
            i += 1
            in_cls = False
            while i < n:
                rc = source[i]
                if rc == "\\": i += 2; continue
                if rc == "[": in_cls = True
                elif rc == "]": in_cls = False
                elif rc == "/" and not in_cls: i += 1; break
                i += 1
            while i < n and source[i].isalpha(): i += 1
            prev = "/"
        elif ch in ("'", '"', "`"):
            q, i, buf = ch, i + 1, []
            while i < n:
                c = source[i]
                if c == "\\" and i + 1 < n: buf.append(source[i : i + 2]); i += 2; continue
                if q == "`" and c == "$" and i + 1 < n and source[i + 1] == "{":
                    out.append("".join(buf)); buf = []; i += 2; depth = 1
                    while i < n and depth > 0:
                        if source[i] == "{": depth += 1
                        elif source[i] == "}": depth -= 1
                        i += 1
                    continue
                if c == q: i += 1; break
                buf.append(c); i += 1
            out.append("".join(buf)); prev = q
        else:
            if not ch.isspace(): prev = ch
            i += 1
    return out


def test_task_size_telemetry_schema_quantiles_horizons_and_limits() -> None:
    """Verify schema v1, 6 buckets, 4 views, quantiles, horizons, efforts, zero-step exclusion, and ROLE_STEP_LIMITS."""
    sub_runs = [
        {"r": "repo-scout", "m": "m_fast", "e": "L", "st": 4, "_active_s": 8.0, "rw": 0, "fp": 100.0, "_age_s": 100.0},
        {"r": "repo-scout", "m": "m_fast", "e": "L", "st": 10, "_active_s": 25.0, "rw": 0, "fp": 100.0, "_age_s": 86400.0},
        {"r": "repo-scout", "m": "m_fast", "e": "M", "st": 20, "dm": 1.0, "rw": 1, "fp": 0.0, "_age_s": 86400.0},
        {"r": "repo-scout", "m": "m_deep", "e": "H", "st": 40, "_active_s": 120.0, "rw": 0, "fp": 100.0, "_age_s": 2_000_000.0},
        {"r": "repo-scout", "m": "m_deep", "e": "H", "st": 90, "_active_s": 270.0, "rw": 1, "fp": 0.0, "_age_s": 2_000_000.0},
        {"r": "gemini-surgeon", "m": "m_deep", "e": "H", "st": 0, "_active_s": 0.0, "rw": 0, "fp": 100.0, "_age_s": 100.0},
        {"r": "gemini-surgeon", "m": "m_deep", "e": "H", "st": 160, "_active_s": 320.0, "rw": 0, "fp": 100.0, "_age_s": 100.0},
    ]
    all_runs = list(sub_runs) + [
        {"r": "lead-architect", "m": "m_fast", "e": "M", "st": 12, "_active_s": 36.0, "rw": 0, "fp": 100.0, "_age_s": 100.0, "_pid": "p1", "_cid": "c1"},
        {"r": "primary-sentinel", "m": "m_fast", "e": "L", "st": 6, "_active_s": 12.0, "rw": 0, "fp": 100.0, "_age_s": 100.0, "_pid": "p1", "_cid": "c1"},
    ]
    for x in sub_runs:
        x.setdefault("_pid", "p1")
        x.setdefault("_cid", "c1")
    payload: dict[str, Any] = {
        "by_project": [{"key": "p1", "project_id": "p1", "label": "Proj One"}],
        "by_session": [{"key": "c1", "conversation_id": "c1", "label": "Sess One"}],
    }
    task_size_telemetry.attach_task_size_summary(payload, sub_runs, all_runs, model_labels={"m_fast": "Fast Model", "m_deep": "Deep Model"})
    tss = payload["task_size_summary"]
    assert tss["schema_version"] == 1
    assert [b["id"] for b in tss["bucket_defs"]] == ["1-5", "6-15", "16-35", "36-75", "76-150", "150+"]
    assert set(tss["views"].keys()) == {"subagents", "models", "projects", "sessions"}

    sub_v = tss["views"]["subagents"]
    assert sub_v["excluded_zero_step"] == 1
    assert sum(b["runs"] for b in sub_v["buckets"]) + sub_v["excluded_zero_step"] == sub_v["total_runs"]
    scout = next(r for r in sub_v["rows"] if r["key"] == "repo-scout")
    scout_steps = [4.0, 10.0, 20.0, 40.0, 90.0]
    scout_durs = [8.0, 25.0, 60.0, 120.0, 270.0]
    scout_sps = [2.0, 2.5, 3.0, 3.0, 3.0]
    assert scout["steps_q"] == [speed_helpers._quantile(scout_steps, q, 1) for q in (0.10, 0.25, 0.50, 0.75, 0.90)]
    assert scout["dur_s_q"] == [speed_helpers._quantile(scout_durs, q, 1) for q in (0.10, 0.25, 0.50, 0.75, 0.90)]
    assert scout["sps_q"] == [speed_helpers._quantile(scout_sps, q, 3) for q in (0.10, 0.25, 0.50, 0.75, 0.90)]
    assert scout["avg_steps"] == round(sum(scout_steps) / 5, 1)
    assert scout["p25_sps"] == scout["sps_q"][1] and scout["p75_sps"] == scout["sps_q"][3]
    assert scout["median_sps"] == scout["sps_q"][2] == speed_helpers._quantile(scout_sps, 0.5, 3)
    assert scout["retry_steps"] == [20, 90]
    assert scout["horizons"]["span"]["runs"] == 5 and scout["horizons"]["span"]["clean_pct"] == 60.0
    assert scout["horizons"]["span"]["p50_sps"] == scout["median_sps"]
    assert scout["horizons"]["7d"]["runs"] == 3 and scout["horizons"]["7d"]["clean_pct"] == 66.7
    assert scout["horizons"]["7d"]["p50_sps"] == speed_helpers._quantile([2.0, 2.5, 3.0], 0.5, 3)
    assert scout["horizons"]["5h"]["runs"] == 1 and scout["horizons"]["5h"]["clean_pct"] == 100.0
    assert scout["horizons"]["5h"]["p50_sps"] == 2.0
    assert set(scout["efforts"].keys()) == {"L", "M", "H"}
    assert scout["efforts"]["L"]["clean_pct"] == 100.0 and scout["efforts"]["H"]["clean_pct"] == 50.0
    for ek, vals, h7, h5 in (("L", [2.0, 2.5], 2.25, 2.0), ("M", [3.0], 3.0, None), ("H", [3.0, 3.0], None, None)):
        ef = scout["efforts"][ek]
        exp_q = [speed_helpers._quantile(vals, q, 3) for q in (0.10, 0.25, 0.50, 0.75, 0.90)]
        assert ef["sps_q"] == exp_q and ef["p25_sps"] == exp_q[1] and ef["p75_sps"] == exp_q[3] and ef["median_sps"] == exp_q[2]
        assert ef["horizons"]["span"]["p50_sps"] == exp_q[2] and ef["horizons"]["7d"]["p50_sps"] == h7 and ef["horizons"]["5h"]["p50_sps"] == h5
    assert scout["target_limit"] == 55

    from agy_nexus import task_size_stats, task_size_zones

    expected_limits = {
        "repo-scout": 55, "primary-sentinel": 60, "secondary-sentinel": 60, "partner-sentinel": 60,
        "lead-architect": 90, "rapid-prototyper": 90, "gemini-surgeon": 120, "gemini-specialist": 120,
        "partner-specialist": 120, "partner-backup": 120, "test-auditor": 120,
    }
    assert task_size_stats.ROLE_STEP_LIMITS == {}
    discovered = task_size_zones.discover_agent_step_caps(agy_config_dir=None, allow_demo_fallback=True)
    for role, cap in expected_limits.items():
        assert discovered[role] == (cap, "bundled_demo")
    assert task_size_zones.discover_agent_step_caps(agy_config_dir=None, allow_demo_fallback=False) == {}
    for m_row in tss["views"]["models"]["rows"]:
        assert m_row["target_limit"] is None
    assert tss["views"]["projects"]["rows"][0]["label"] == "Proj One"
    assert tss["views"]["sessions"]["rows"][0]["label"] == "Sess One"


def test_task_size_unmeasured_runs_excluded_matching_summarize_cohort() -> None:
    """Verify _no_rw and fp=None runs are excluded from editable_runs and clean_pct (never counted as clean)."""
    no_rw_only = [
        {"r": "gemini-surgeon", "m": "m1", "st": 10, "_active_s": 20.0, "rw": 0, "fp": None, "_no_rw": True, "_age_s": 100.0},
        {"r": "gemini-surgeon", "m": "m1", "st": 14, "_active_s": 28.0, "rw": 0, "fp": None, "_age_s": 200.0},
    ]
    mixed = no_rw_only + [
        {"r": "gemini-surgeon", "m": "m1", "st": 12, "_active_s": 24.0, "rw": 0, "fp": 100.0, "_age_s": 100.0},
        {"r": "gemini-surgeon", "m": "m1", "st": 15, "_active_s": 30.0, "rw": 1, "fp": 0.0, "_age_s": 100.0},
    ]
    p_empty: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(p_empty, no_rw_only, no_rw_only)
    row_empty = p_empty["task_size_summary"]["views"]["subagents"]["rows"][0]
    assert row_empty["runs"] == 2 and row_empty["editable_runs"] == 0 and row_empty["clean_pct"] is None
    assert p_empty["task_size_summary"]["views"]["subagents"]["buckets"][1]["clean_pct"] is None

    p_mix: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(p_mix, mixed, mixed)
    row_mix = p_mix["task_size_summary"]["views"]["subagents"]["rows"][0]
    coh = speed_horizons.summarize_cohort([{**x, "_no_rw": True} if x.get("fp") is None else x for x in mixed])
    assert row_mix["runs"] == 4 and row_mix["editable_runs"] == 2
    assert row_mix["clean_runs"] == 1 and row_mix["retry_runs"] == 1
    assert row_mix["clean_pct"] == 50.0 == coh["clean_pct"]


def test_showcase_privacy_scrubs_task_size_summary_consistently(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify depersonalize_speed_first_pass scrubs projects/sessions views consistently with zero input leaks."""
    monkeypatch.setenv("HOME", str(tmp_path))
    ext = _load_script_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")
    eds = _load_script_mod("export_depersonalized_showcase", SCRIPTS_DIR / "export_depersonalized_showcase.py")
    monkeypatch.setattr(eds, "load_all_secret_values", lambda *a, **kw: set())

    dp = eds.ShowcaseDepersonalizer()
    dp._home_user = "alicepriv"
    raw_pid, raw_cid = "aaaaaaaa-1111-4111-8111-111111111111", "bbbbbbbb-2222-4222-8222-222222222222"
    sfp = {
        "by_project": [{"project_id": raw_pid, "project_name": "Secret Project Omega", "workspace": "/home/alicepriv/agentic_workspace/projects/secret-omega/wt-1"}],
        "by_session": [{"project_id": raw_pid, "conversation_id": raw_cid, "short_id": raw_cid[:8], "title": "Private Audit Session", "workspace": "/home/alicepriv/.gemini/antigravity/worktrees/secret-omega/wt-2"}],
        "task_size_summary": {"schema_version": 1, "views": {
            "subagents": {"rows": [{"key": "gemini-surgeon", "label": "Gemini Surgeon", "runs": 3}], "top_handler_keys": ["gemini-surgeon"], "buckets": []},
            "models": {"rows": [{"key": "gemini-4-hydrogen", "label": "Gemini 4 Hydrogen", "runs": 3}], "top_handler_keys": ["gemini-4-hydrogen"], "buckets": []},
            "projects": {"rows": [{"key": raw_pid, "label": "Secret Project Omega", "workspace": "/home/alicepriv/agentic_workspace/projects/secret-omega"}], "top_handler_keys": [raw_pid], "buckets": [{"id": "6-15", "handlers": [{"key": raw_pid, "label": "Secret Project Omega", "runs": 3}], "by_key": {raw_pid: [3, 3, 2, 1]}}]},
            "sessions": {"rows": [{"key": raw_cid, "label": "Private Audit Session", "project_id": raw_pid, "short_id": raw_cid[:8]}], "top_handler_keys": [raw_cid], "buckets": [{"id": "6-15", "handlers": [{"key": raw_cid, "label": "Private Audit Session", "runs": 3}], "by_key": {raw_cid: [3, 3, 2, 1]}}]},
        }},
    }
    out = ext.depersonalize_speed_first_pass(sfp, dp, eds._scrub_dyn_ws)
    exp_pid, exp_plbl = out["by_project"][0]["project_id"], out["by_project"][0]["project_name"]
    exp_cid, exp_slbl = out["by_session"][0]["conversation_id"], out["by_session"][0]["title"]
    pv, sv = out["task_size_summary"]["views"]["projects"], out["task_size_summary"]["views"]["sessions"]

    assert pv["rows"][0]["key"] == exp_pid and pv["rows"][0]["label"] == exp_plbl and pv["top_handler_keys"] == [exp_pid]
    assert pv["buckets"][0]["handlers"][0]["key"] == exp_pid and pv["buckets"][0]["handlers"][0]["label"] == exp_plbl
    assert list(pv["buckets"][0]["by_key"].keys()) == [exp_pid]
    assert sv["rows"][0]["key"] == exp_cid and sv["rows"][0]["label"] == exp_slbl and sv["rows"][0]["project_id"] == exp_pid
    assert sv["top_handler_keys"] == [exp_cid] and list(sv["buckets"][0]["by_key"].keys()) == [exp_cid]
    assert sv["buckets"][0]["handlers"][0]["key"] == exp_cid and sv["buckets"][0]["handlers"][0]["label"] == exp_slbl

    dumped = json.dumps(out)
    for forbidden in (raw_pid, raw_cid, raw_pid[:8], raw_cid[:8], "Secret Project Omega", "Private Audit Session", "secret-omega", "alicepriv"):
        assert forbidden not in dumped


def test_frontend_zero_jargon_hygiene_and_dom_order() -> None:
    """Guard against banned statistical jargon in user-facing strings, !important, innerHTML, and DOM order."""
    banned = (
        "IQR", "P10\u2013P90", "P10-P90", "Whisker", "Staircase", "Clean-Rate Cliff", "Bimodal",
        "First-Pass Clean", "Rework Tail", "Plain-English", "Everyday Meaning",
    )
    cohort_checked = {"v9_task_size_card.js", "v9_task_size_lanes.js", "v9_task_size_table.js", "v9_task_size_buckets.js", "v9_task_size_zones.js", "v9_speed_card.js"}
    js_files = tuple(sorted(p.name for p in V9_DIR.glob("v9_task_size_*.js"))) + ("v9_speed_card.js",)
    for fname in js_files:
        text = (V9_DIR / fname).read_text(encoding="utf-8")
        strings_blob = "\n".join(_extract_js_strings(text)).lower()
        terms = banned + (("Cohort",) if fname in cohort_checked else ())
        for term in terms:
            assert term.lower() not in strings_blob, f"Banned jargon {term!r} found in strings of {fname}"
        if fname.startswith("v9_task_size_"):
            assert "First-Try Success" not in text, f"Forbidden 'First-Try Success' in {fname}"
            assert "innerHTML" not in text, f"Forbidden innerHTML in {fname}"

    guide_res = _run_node(r"""
      loadV9("v9_plot_guide_data.js"); loadV9("v9_plot_help.js");
      const g = V9.PlotGuideData.ENTRIES.task_size, h = V9.PlotHelp.getContent("task_size");
      console.log(JSON.stringify({ guideTitle: g.title, helpTitle: h.title, guideText: JSON.stringify(g), helpText: JSON.stringify(h) }));
    """)
    assert guide_res["guideTitle"] == "Step Scale & Pace Deviation" and guide_res["helpTitle"] == "Step Scale & Pace Deviation"
    for key in ("guideText", "helpText"):
        assert "First-Try Success" not in guide_res[key], f"Forbidden 'First-Try Success' in task_size {key}"
        blob = guide_res[key].lower()
        for term in banned:
            assert term.lower() not in blob, f"Banned jargon {term!r} found in task_size {key}"

    assert "!important" not in (V9_DIR / "v9_task_size.css").read_text(encoding="utf-8")
    html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert html.index('id="v9SpeedCard"') < html.index('id="v9TaskSizeCard"') < html.index('id="v9WireCard"')


def test_frontend_node_task_size_buckets_and_speed_card() -> None:
    """Verify v9_task_size_buckets formatters, buildCohortRunsMap, scatter_runs fallback, effort split, and v9_speed_card."""
    for js_name in ("v9_task_size_data.js", "v9_task_size_typical.js"):
        assert "Math.random" not in (V9_DIR / js_name).read_text(encoding="utf-8")
    res = _run_node(r"""
      localStorage.setItem("agy_v9_speed_card", JSON.stringify({ view: "models", preset: "pace", difficulty: "combined" }));
      loadV9("v9_speed_runs.js"); loadV9("v9_task_size_buckets.js"); loadV9("v9_task_size_data.js"); loadV9("v9_speed_card.js");
      const B = V9.TaskSizeBuckets, D = V9.TaskSizeData;
      assert.equal(B.formatTimePerStep(3.030), "3.0s"); assert.equal(B.formatTimePerStep(1.0), "1.0s");
      assert.equal(B.formatTimePerStep(0.421), "0.42s"); assert.equal(B.formatTimePerStep(null), "\u2014");
      assert.equal(B.formatRunTime(null), "\u2014"); assert.equal(B.formatRunTime(0.4), "<1s");
      assert.equal(B.formatRunTime(45), "45s"); assert.equal(B.formatRunTime(120), "2m");
      assert.equal(B.formatRunTime(125), "2m 05s"); assert.equal(B.formatRunTime(3660), "1h 01m");
      assert.equal(B.formatStepsRange([5, 10, 20, 30, 50]), "10\u201330");
      assert.equal(B.formatStepsRange([5, 12, 12, 12, 20]), "12"); assert.equal(B.formatStepsRange(null), "\u2014");
      assert.equal(B.formatPaceRange([1.2, 1.8, 2.6, 3.9, 5.2]), "1.8\u20133.9s");
      assert.equal(B.formatPaceRange([1.0, 2.0, 2.0, 2.0, 3.0]), "2.0s"); assert.equal(B.formatPaceRange(null), "\u2014");

      const fallbackBundle = { speed_first_pass: {
        scatter_mode: "individual", scatter_cols: ["r", "m", "e", "b", "ts", "st", "sps", "dm", "rw", "fp", "mn"],
        scatter_tables: { r: ["repo-scout", "gemini-surgeon"], m: ["m_fast", "m_deep"] },
        by_model: [{ key: "m_fast", label: "Fast Model" }, { key: "m_deep", label: "Deep Model" }],
        scatter_runs: [[0, 0, "L", "5h", 1700000000, 4, 2.0, 0.133, 0, 100, 0], [0, 0, "H", "7d", 1700000010, 20, 3.0, 1.0, 1, 0, 0], [1, 1, "H", "5h", 1700000020, 0, null, 0, 0, 100, 0]],
      } };
      const subView = B.resolveViewData(fallbackBundle, "subagents"), modView = B.resolveViewData(fallbackBundle, "models");
      assert.equal(subView.excluded_zero_step, 1); assert.equal(subView.rows.length, 2); assert.equal(modView.rows.length, 2);
      const runsMap = D.buildCohortRunsMap(fallbackBundle, "subagents");
      assert.equal(runsMap.get("repo-scout").length, 2); assert.equal(runsMap.get("repo-scout::L").length, 1); assert.equal(runsMap.get("repo-scout::H").length, 1);
      assert.deepEqual(runsMap.get("repo-scout")[0], { st: 4, sps: 2, durS: 7.98, rw: false, b: 0, ts: 1700000000, e: "L" });
      assert.deepEqual(runsMap.get("repo-scout")[1], { st: 20, sps: 3, durS: 60, rw: true, b: 1, ts: 1700000010, e: "H" });
      assert.deepEqual(runsMap.get("gemini-surgeon"), [{ st: 0, sps: null, durS: null, rw: false, b: 0, ts: 1700000020, e: "H" }]);
      const splitSub = B.expandEffortRows(subView.rows, "split"), splitMod = B.expandEffortRows(modView.rows, "split");
      assert.equal(V9.SpeedCard.getState().preset, "cache");
      assert.equal(JSON.parse(localStorage.getItem("agy_v9_speed_card")).preset, "cache");

      const speedCard = seed("article", "v9SpeedCard");
      V9.SpeedCard.render({ speed_first_pass: {
        has_cache_data: false, total_runs: 1, model_total_runs: 1,
        by_model: [{ key: "m_fast", label: "Fast Model", runs: 1, clean_pct: 100, avg_steps: 4 }],
        by_role: [{ key: "repo-scout", label: "Repo Scout", runs: 1, clean_pct: 100, avg_steps: 4 }],
      } });
      assert.equal(speedCard.querySelector("select[data-speed-preset-select]"), null);
      const plotHost = document.getElementById("v9SpeedPlotHost");
      console.log(JSON.stringify({ emptyPlotText: plotHost ? plotHost.textContent : "", splitSubKeys: splitSub.map((r) => r.key), splitModKeys: splitMod.map((r) => r.key) }));
    """)
    assert "No cache hit data in this window." in res["emptyPlotText"]
    assert "repo-scout::L" in res["splitSubKeys"] and "repo-scout::H" in res["splitSubKeys"]
    assert "m_fast::L" in res["splitModKeys"] and "m_fast::H" in res["splitModKeys"]


def test_frontend_node_wire_ms_floor_and_anti_jump() -> None:
    """Verify resolveMsFloor boundary matrix, log xAxis floor/ticks, and anti-jump across server filter pills."""
    res = _run_node(r"""
      loadV9("v9_wire_time.js"); loadV9("v9_wire_card.js");
      const WT = V9.WireTime, WC = V9.WireCard;
      assert.equal(WT.resolveMsFloor([]), 1); assert.equal(WT.resolveMsFloor([{ duration_ms: 0 }]), 1);
      assert.equal(WT.resolveMsFloor([{ duration_ms: 0.95 }]), 1); assert.equal(WT.resolveMsFloor([{ duration_ms: 0.94 }]), 0.2);
      assert.equal(WT.resolveMsFloor([{ tool: "tools/list", duration_ms: 0.3 }]), 1);
      assert.equal(WT.resolveMsFloor([{ is_handshake: true, duration_ms: 0.3 }]), 1);

      const intBundle = { wire_telemetry: { recent_calls: [{ tool: "mcp_agy-nexus_a", duration_ms: 2, bytes: 512 }, { tool: "mcp_agy-praxis_b", duration_ms: 40, bytes: 1024 }] } };
      WC.resetState(); const intOpt = WC.buildWireScatterOption(intBundle, {}, 900).opt;
      assert.equal(intOpt.xAxis.min, 1); assert.equal(intOpt.xAxis.axisTick.customValues.includes(0.2), false);

      const subBundle = { wire_telemetry: { recent_calls: [{ tool: "mcp_agy-nexus_a", duration_ms: 0.42, bytes: 512 }, { tool: "mcp_agy-praxis_b", duration_ms: 12, bytes: 1024 }] } };
      WC.resetState(); const subOpt = WC.buildWireScatterOption(subBundle, {}, 900).opt;
      assert.equal(subOpt.xAxis.min, 0.2); assert.equal(subOpt.xAxis.axisTick.customValues.includes(0.2), true);

      const card = seed("article", "v9WireCard");
      ["v9WireTitle", "v9WireSub", "v9WireScatterWrap", "v9WireClientHost", "v9WireCallsHost"].forEach((id, i) => seed(i === 0 ? "h2" : (i === 1 ? "span" : "div"), id, card));
      WC.resetState(); WC.renderWireSection(subBundle, {});
      const praxisBtn = card.querySelector('[data-wire-server="agy-praxis"]');
      assert.ok(praxisBtn, "expected agy-praxis filter pill"); praxisBtn.click();
      const filteredOpt = WC.buildWireScatterOption(subBundle, {}, 900).opt;
      console.log(JSON.stringify({ serverFilter: WC.getState().serverFilter, filteredXMin: filteredOpt.xAxis.min }));
    """)
    assert res["serverFilter"] == "agy-praxis" and res["filteredXMin"] == 0.2


def test_middleware_doorway_timing_precision(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify middleware.py uses perf_counter() with 2dp rounding and zero random jitter."""
    mw_path = SRC_DIR / "agy_nexus" / "middleware.py"
    mw_src = mw_path.read_text(encoding="utf-8")
    tree = ast.parse(mw_src)
    calls = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    assert any("perf_counter" in c for c in calls)
    assert any("round(" in c and ", 2)" in c for c in calls)
    assert not any(isinstance(n, (ast.Import, ast.ImportFrom)) and "random" in ast.dump(n) for n in ast.walk(tree))
    assert not any("random" in c for c in calls)

    import agy_nexus.config as cfg
    import agy_nexus.middleware as mw_mod

    recorded: list[dict[str, Any]] = []
    perf_vals = iter([10.0, 10.01234, 20.0, 20.00055])

    async def target_app(_scope: dict[str, Any], receive: Any, send: Any) -> None:
        await receive()
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"jsonrpc":"2.0","id":1,"result":{}}', "more_body": False})

    mw = mw_mod.BridgeCompatMiddleware(target_app)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", tmp_path)
    monkeypatch.setattr(mw_mod.time, "time", lambda: 1700000000.5)
    monkeypatch.setattr(mw_mod.time, "perf_counter", lambda: next(perf_vals))
    monkeypatch.setattr(mw_mod, "record_wire_telemetry", lambda ev, _bg: recorded.append(dict(ev)))
    monkeypatch.setattr(mw_mod, "record_doorway_event_best_effort", lambda *a, **kw: None)
    monkeypatch.setattr(mw_mod, "handle_web_request", lambda *a, **kw: asyncio.sleep(0, result=False))

    async def _invoke() -> None:
        payload = b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"mcp_test_ping"}}'
        scope = {"type": "http", "method": "POST", "path": "/mcp", "query_string": b"", "headers": []}
        msg = {"type": "http.request", "body": payload, "more_body": False}
        await mw(scope, lambda: asyncio.sleep(0, result=msg), lambda _m: asyncio.sleep(0))
        await mw(scope, lambda: asyncio.sleep(0, result=msg), lambda _m: asyncio.sleep(0))

    asyncio.run(_invoke())
    assert [r["ms"] for r in recorded] == [12.34, 0.55]
