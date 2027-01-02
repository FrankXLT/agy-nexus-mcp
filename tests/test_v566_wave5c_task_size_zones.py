#!/usr/bin/env python3
"""Hermetic v5.6.6 Wave 5C regression tests for self-calibrating optimization zones."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, SCRIPTS_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "scripts", REPO_ROOT / "web" / "v9"
for _p in (SRC_DIR, SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from agy_nexus import task_size_stats, task_size_telemetry, task_size_zones  # noqa: E402

_NODE_VM_SHIM = r"""
const fs = require("fs"), vm = require("vm"), elems = {}, docEv = {}, winEv = {}, lsStore = {};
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
function mkEl(tag = "div", id = "", nodeType = 1) {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, style: {}, dataset: {},
    value: "", hidden: false, disabled: false, isConnected: true, clientWidth: 920, clientHeight: 360, _text: "", _html: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get firstElementChild() { return this.children.find((c) => c.nodeType === 1) || null; }, get childNodes() { return this.children; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; },
    set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseFrag(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k.startsWith("data-")) node.dataset[k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase())] = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k in attrs; }, removeAttribute(k) { delete attrs[k]; },
    contains(o) { for (let c = o; c; c = c.parentElement) if (c === node) return true; return false; },
    getBoundingClientRect() { return { left: 0, top: 0, width: node.clientWidth || 920, height: node.clientHeight || 360, right: node.clientWidth || 920, bottom: node.clientHeight || 360 }; },
    appendChild(c) { if (!c) return c; if (c.nodeType === 11) { c.children.slice().forEach((x) => node.appendChild(x)); c.children = []; return c; } c.parentElement = node; node.children.push(c); return c; },
    insertBefore(c, ref) { if (!c) return c; const idx = ref ? node.children.indexOf(ref) : -1; if (idx < 0) return node.appendChild(c); c.parentElement = node; node.children.splice(idx, 0, c); return c; },
    replaceChildren(...ns) { node.children = []; ns.forEach((n) => { if (n) node.appendChild(n); }); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() {},
    closest(s) { for (let c = node; c; c = c.parentElement) if (matchesSel(c, s)) return c; return null; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (tag === "canvas") node.getContext = () => null;
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), head = mkEl("head", "v9Head"), docEl = mkEl("html", "");
docEl.appendChild(head); docEl.appendChild(body);
const document = {
  documentElement: docEl, head, body, readyState: "complete",
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createDocumentFragment: () => mkEl("#fragment", "", 11), createTextNode: (t) => ({ nodeType: 3, textContent: String(t), children: [] }),
  querySelectorAll: (s) => walk(docEl).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); },
};
function DOMParser() {}
DOMParser.prototype.parseFromString = (html) => { const b = mkEl("body", ""); b.innerHTML = String(html || ""); return { body: b }; };
const ctx = {
  URL, URLSearchParams, Intl, encodeURIComponent, console, process, setTimeout, clearTimeout, queueMicrotask, DOMParser,
  assert: require("node:assert/strict"), document, devicePixelRatio: 1,
  localStorage: { getItem: (k) => (k in lsStore ? lsStore[k] : null), setItem: (k, v) => { lsStore[k] = String(v); }, removeItem: (k) => { delete lsStore[k]; } },
  getComputedStyle: () => ({ paddingLeft: "0", paddingRight: "0", getPropertyValue: () => "" }),
  HTMLElement: { prototype: { popover: "" } }, innerWidth: 1440, innerHeight: 900,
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


def test_dynamic_step_cap_discovery(tmp_path: Path) -> None:
    """Verify dynamic step-cap discovery across frontmatter, prose, custom_none, empty, and bundled fallback."""
    assert task_size_stats.ROLE_STEP_LIMITS == {}
    ag_dir = tmp_path / "agents"
    ag_dir.mkdir()
    (ag_dir / "alpha.md").write_text("---\nname: alpha\nstep_cap: 42\n---\nAlpha role.\n", encoding="utf-8")
    (ag_dir / "beta.md").write_text("---\nname: beta\n---\nStay under a hard 77-step ceiling for edits.\n", encoding="utf-8")
    (ag_dir / "gamma.md").write_text("---\nname: gamma\n---\nCustom role without any step limit.\n", encoding="utf-8")
    (ag_dir / "README.md").write_text("# Ignore README\n", encoding="utf-8")

    caps = task_size_zones.discover_agent_step_caps(tmp_path, allow_demo_fallback=False)
    assert caps == {"alpha": (42, "frontmatter"), "beta": (77, "prose"), "gamma": (None, "custom_none")}
    assert task_size_zones.discover_agent_step_caps(tmp_path / "missing", allow_demo_fallback=False) == {}
    demo = task_size_zones.discover_agent_step_caps(tmp_path / "missing", allow_demo_fallback=True)
    assert demo["repo-scout"] == (55, "bundled_demo") and demo["gemini-surgeon"] == (120, "bundled_demo")


def test_empirical_dispatcher_detection() -> None:
    """Verify dispatcher detection from >=2 spawns, >=10% spawn ratio, and is_main_agent without hardcoded roles."""
    convs: dict[str, Any] = {f"p-{i}": {"agent_name": "custom-planner"} for i in range(25)}
    convs.update({f"r-{i}": {"agent_name": "custom-router"} for i in range(5)})
    convs.update({f"q-{i}": {"agent_name": "quiet-helper"} for i in range(20)})
    convs.update({"k-1": {"agent_name": "worker-bee", "parent_id": "p-0"}, "k-2": {"agent_name": "worker-bee", "parent_id": "p-1"},
                  "k-3": {"agent_name": "worker-bee", "parent_id": "r-0"}, "k-4": {"agent_name": "worker-bee", "parent_id": "q-0"}})
    dispatchers, spawns = task_size_zones.detect_dispatcher_roles(convs, {"spec-boss": {"is_main_agent": True}})
    assert dispatchers == {"custom-planner", "custom-router", "spec-boss"}
    assert spawns == {"custom-planner": 2, "custom-router": 1, "quiet-helper": 1}


def _mk_run(r: str, st: int, sps: float, *, rw: int = 0, e: str = "M", pid: str = "p1") -> dict[str, Any]:
    return {"r": r, "m": "m1", "e": e, "st": st, "_active_s": st * sps, "rw": rw, "fp": 0.0 if rw else 100.0, "_pid": pid, "_cid": f"c-{pid}", "_age_s": 100.0}


def test_optimization_zones_rules_and_simpsons_safety(tmp_path: Path) -> None:
    """Verify deterministic 2D target_zone corridors, zero min-run cutoff, uncapped exclusion, spawn meta, and jargon hygiene."""
    ag = tmp_path / "agents"
    ag.mkdir()
    (ag / "cap-role.md").write_text("---\nname: cap-role\nstep_cap: 50\n---\nCap role.\n", encoding="utf-8")
    (ag / "uncapped-role.md").write_text("---\nname: uncapped-role\n---\nUncapped role.\n", encoding="utf-8")
    (ag / "orch-role.md").write_text("---\nname: orch-role\n---\nOrch role.\n", encoding="utf-8")

    # Zero minimum-run cutoff: even 3 runs for a capped role emits target_zone; projects/sessions emit zones: []
    p3: dict[str, Any] = {}
    runs_3 = [_mk_run("cap-role", 20, 2.0) for _ in range(3)]
    task_size_telemetry.attach_task_size_summary(p3, runs_3, runs_3, agy_config_dir=tmp_path)
    z3 = p3["task_size_summary"]["views"]["subagents"]["zones"]
    assert len(z3) >= 1 and all(z["rule"] == "target_zone" and z["severity"] == "target" for z in z3)
    assert p3["task_size_summary"]["views"]["projects"]["zones"] == []
    assert p3["task_size_summary"]["views"]["sessions"]["zones"] == []

    all_runs = (
        [_mk_run("cap-role", 20, 2.0, e="M") for _ in range(10)]
        + [_mk_run("cap-role", 80, 2.0, e="M") for _ in range(6)]
        + [_mk_run("cap-role", 1, 2.0, e="L") for _ in range(2)]
        + [_mk_run("uncapped-role", 10, 1.0, rw=0) for _ in range(10)]
        + [_mk_run("orch-role", 8, 4.0, e="M") for _ in range(8)]
        + [_mk_run("swarm-orchestrator", 10, 1.5, e="M") for _ in range(4)]
    )
    convs = {
        "o-0": {"agent_name": "orch-role"},
        "o-1": {"agent_name": "orch-role"},
        "c-0": {"agent_name": "cap-role", "parent_id": "o-0"},
        "c-1": {"agent_name": "cap-role", "parent_id": "o-1"},
    }
    p_main: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(p_main, all_runs, all_runs, db_convs=convs, agy_config_dir=tmp_path)
    sub_view = p_main["task_size_summary"]["views"]["subagents"]
    zones = sub_view["zones"]
    assert zones and all(z["rule"] == "target_zone" and z["severity"] == "target" for z in zones)
    for old_rule in ("cap_overrun", "stall_knee", "tier_overlap", "dispatch_wait"):
        assert not any(z["rule"] == old_rule for z in zones)

    by_ek = {z["entity_key"]: z for z in zones}
    cap_z = by_ek["cap-role"]
    assert (cap_z["x_min"], cap_z["x_max"], cap_z["y_band"]) == (2, 50, "full")
    assert (cap_z["y_min_s"], cap_z["y_max_s"]) == (None, 1.5)
    assert (cap_z["y_min_ratio"], cap_z["y_max_ratio"]) == (None, 1.35)
    assert cap_z["below_min_runs"] == 2 and cap_z["over_max_runs"] == 6 and cap_z["in_bounds_ratio"] == 10
    assert cap_z["fast_pace_s_runs"] == 0 and cap_z["fast_pace_ratio_runs"] == 0
    assert cap_z["affected_runs"] == 10 and cap_z["total_runs"] == 18
    assert "cap-role::M" in by_ek and "cap-role::L" in by_ek
    assert by_ek["cap-role::L"]["below_min_runs"] == 2 and by_ek["cap-role::L"]["affected_runs"] == 0
    assert "uncapped-role" not in by_ek and "orch-role" not in by_ek
    assert (by_ek["swarm-orchestrator"]["x_min"], by_ek["swarm-orchestrator"]["x_max"]) == (2, 25)

    sub_rows = {r["key"]: r for r in sub_view["rows"]}
    assert sub_rows["orch-role"]["is_dispatcher"] is True and sub_rows["orch-role"]["spawned_children"] == 2
    assert sub_rows["uncapped-role"]["is_dispatcher"] is False and sub_rows["uncapped-role"]["spawned_children"] == 0

    # Fast runs (well below median pace) always count as in bounds
    p_fast: dict[str, Any] = {}
    fast_runs = [_mk_run("cap-role", 20, 2.0, e="M") for _ in range(3)] + [_mk_run("cap-role", 20, 0.1, e="M") for _ in range(2)]
    task_size_telemetry.attach_task_size_summary(p_fast, fast_runs, fast_runs, agy_config_dir=tmp_path)
    fz = {z["entity_key"]: z for z in p_fast["task_size_summary"]["views"]["subagents"]["zones"]}["cap-role"]
    assert fz["fast_pace_s_runs"] == 0 and fz["fast_pace_ratio_runs"] == 0
    assert fz["in_bounds_s"] == 5 and fz["in_bounds_ratio"] == 5 and fz["share_pct"] == 100.0

    # Untimed lane emits y_band="centerline" with step-only bounds
    p_untimed: dict[str, Any] = {}
    untimed_runs = [{"r": "cap-role", "m": "hydrogen", "e": "M", "st": 20, "rw": 0, "fp": 100.0, "_pid": "p1", "_cid": "c1", "_age_s": 100.0} for _ in range(5)]
    task_size_telemetry.attach_task_size_summary(p_untimed, untimed_runs, untimed_runs, agy_config_dir=tmp_path)
    uz = {z["entity_key"]: z for z in p_untimed["task_size_summary"]["views"]["subagents"]["zones"]}["cap-role"]
    assert uz["is_untimed"] is True and uz["y_band"] == "centerline" and uz["base_sps"] is None
    assert (uz["y_min_s"], uz["y_max_s"], uz["y_min_ratio"], uz["y_max_ratio"]) == (None, 1.5, None, 1.35)
    assert uz["fast_pace_s_runs"] == 0 and uz["fast_pace_ratio_runs"] == 0
    assert uz["in_bounds_ratio"] == 5 and uz["share_pct"] == 100.0
    assert p_untimed["task_size_summary"]["views"]["projects"]["zones"] == []
    assert p_untimed["task_size_summary"]["views"]["sessions"]["zones"] == []

    z_blob = json.dumps([zones, uz]).lower()
    for term in ("wilson", "cohort", "iqr", "whisker", "first-try success"):
        assert term not in z_blob


def test_showcase_privacy_zones_and_fail_closed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify scrub_task_size_zones and depersonalize_speed_first_pass preserve target_zone fields and pass fail-closed leak checks."""
    monkeypatch.setenv("HOME", str(tmp_path))
    spz = _load_script_mod("showcase_privacy_zones", SCRIPTS_DIR / "showcase_privacy_zones.py")
    ext = _load_script_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")
    eds = _load_script_mod("export_depersonalized_showcase", SCRIPTS_DIR / "export_depersonalized_showcase.py")
    monkeypatch.setattr(eds, "load_all_secret_values", lambda *a, **kw: set())

    dp = eds.ShowcaseDepersonalizer()
    dp._home_user, dp._secret_vals = "alicepriv", ["topsecret-tok-99"]
    raw_pid, raw_cid = "aaaaaaaa-1111-4111-8111-111111111111", "bbbbbbbb-2222-4222-8222-222222222222"
    raw_zone = {
        "id": f"projects:target_zone:{raw_pid}::M", "entity_key": f"{raw_pid}::M", "severity": "target", "rule": "target_zone",
        "label": f"Approved target zone in /home/alicepriv/agentic_workspace/projects/secret-omega ({raw_pid})",
        "x_min": 5, "x_max": 55, "y_band": "centerline",
        "y_min_s": None, "y_max_s": 1.5, "y_min_ratio": None, "y_max_ratio": 1.35, "base_sps": 2.1, "is_untimed": True,
        "affected_runs": 10, "total_runs": 20, "share_pct": 50.0,
        "in_bounds_s": 10, "in_bounds_ratio": 10, "timed_runs": 0, "below_min_runs": -3, "over_max_runs": 2,
        "slow_pace_s_runs": 0, "fast_pace_s_runs": 0, "slow_pace_ratio_runs": 0, "fast_pace_ratio_runs": 0,
        "unknown_private_key": "must-be-stripped",
        "contributors": [{"key": raw_cid, "label": "Private Audit nas-box.lan 192.168.42.7", "runs": 8}],
        "lever": "Split work in secret-omega before 55 steps.",
        "evidence": f"Host nas-box.lan 192.168.42.7 token topsecret-tok-99 in /home/alicepriv/secret-omega ({raw_cid}).",
    }
    maps = {"projects": {raw_pid: ("proj-alias", "Proj Alias")}, "sessions": {raw_cid: ("sess-alias", "Sess Alias")}}
    direct = spz.scrub_task_size_zones([raw_zone], "projects", dp, eds._scrub_dyn_ws, {}, maps, frozenset(), frozenset(), ext._tss_remap)
    d0 = direct[0]
    assert d0["entity_key"] == "proj-alias::M" and d0["contributors"][0]["key"] == "sess-alias"
    assert (d0["rule"], d0["severity"], d0["y_band"]) == ("target_zone", "target", "centerline")
    assert (d0["y_min_s"], d0["y_max_s"], d0["y_min_ratio"], d0["y_max_ratio"]) == (None, 1.5, None, 1.35)
    assert d0["base_sps"] == 2.1 and d0["is_untimed"] is True
    assert d0["below_min_runs"] == 0 and d0["over_max_runs"] == 2 and d0["in_bounds_ratio"] == 10
    assert "unknown_private_key" not in d0

    sfp = {
        "by_project": [{"project_id": raw_pid, "project_name": "Secret Omega", "workspace": "/home/alicepriv/agentic_workspace/projects/secret-omega"}],
        "by_session": [{"project_id": raw_pid, "conversation_id": raw_cid, "short_id": raw_cid[:8], "title": "Private Audit", "workspace": "/home/alicepriv/agentic_workspace/projects/secret-omega"}],
        "task_size_summary": {"schema_version": 1, "views": {
            "subagents": {"rows": [{"key": "gemini-surgeon", "label": "Gemini Surgeon", "runs": 20, "target_limit": 120, "cap_source": "bundled_demo", "is_dispatcher": False, "spawned_children": 0}], "top_handler_keys": ["gemini-surgeon"], "buckets": [], "zones": []},
            "models": {"rows": [], "top_handler_keys": [], "buckets": [], "zones": []},
            "projects": {"rows": [{"key": raw_pid, "label": "Secret Omega", "runs": 20}], "top_handler_keys": [raw_pid], "buckets": [], "zones": [raw_zone]},
            "sessions": {"rows": [{"key": raw_cid, "label": "Private Audit", "project_id": raw_pid, "short_id": raw_cid[:8], "runs": 20}], "top_handler_keys": [raw_cid], "buckets": [], "zones": []},
        }},
    }
    out = ext.depersonalize_speed_first_pass(sfp, dp, eds._scrub_dyn_ws)
    dumped = json.dumps(out)
    ext.assert_no_export_leaks(dumped, dp, {raw_cid}, set())
    for bad in (raw_pid, raw_cid, "alicepriv", "192.168.42.7", "nas-box.lan", "topsecret-tok-99", "secret-omega", "unknown_private_key"):
        assert bad not in dumped


def test_frontend_wave5c_node_integration() -> None:
    """Verify Wave 5C frontend state migration (v3), table-synced lanes, L-M-H grouping, tail collapse, target zones, trends, and rails."""
    assert "!important" not in (V9_DIR / "v9_task_size.css").read_text(encoding="utf-8")
    banned_re = re.compile(r"(wilson|cohort|iqr|whisker|first-try success|innerHTML|Math\.random)", re.I)
    for p in V9_DIR.glob("v9_task_size*.js"):
        txt = p.read_text(encoding="utf-8")
        assert "innerHTML" not in txt and "Math.random" not in txt and not re.search(r"[\U0001F300-\U0001FAFF]", txt)
        if p.name == "v9_task_size_zones.js":
            assert not banned_re.search(txt)

    res = _run_node(r"""
      localStorage.setItem("agy_v9_task_size_card", JSON.stringify({ v: 2, dim: "subagents", showEnvelope: true, showZones: false, showLimits: true }));
      ["v9_table_sort.js","v9_subagent_shared.js","v9_speed_runs.js","v9_speed_trends.js","v9_task_size_buckets.js","v9_task_size_data.js","v9_task_size_zones.js","v9_task_size_lanes.js","v9_task_size_typical.js","v9_task_size_table.js","v9_task_size_card.js"].forEach(loadV9);
      const st0 = V9.TaskSizeCard.getState();
      assert.equal(st0.showZones, true); assert.equal(st0.showEnvelope, true); assert.equal(st0.showTrajectories, true);
      assert.equal(Object.hasOwn(st0, "showLimits"), false);
      const stored0 = JSON.parse(localStorage.getItem("agy_v9_task_size_card"));
      assert.equal(stored0.v, 3); assert.equal(stored0.showZones, true); assert.equal(Object.hasOwn(stored0, "showLimits"), false);
      const mkRow = (k, lbl, runs, stMed, spsMed) => ({
        key: k, label: lbl, runs, editable_runs: runs, clean_runs: runs, retry_runs: 0, clean_pct: 100, timed_runs: runs,
        avg_steps: stMed, steps_q: [4, 8, stMed, stMed + 8, stMed + 20], dur_s_q: [10, 20, stMed * spsMed, 60, 90],
        sps_q: [1, 1.5, spsMed, spsMed + 0.5, spsMed + 1], median_sps: spsMed, target_limit: 90,
        horizons: { span: { runs, p50_steps: stMed, p50_sps: spsMed }, "7d": { runs: Math.max(2, runs - 2), p50_steps: stMed + 8, p50_sps: spsMed + 0.6 }, "5h": { runs: 1, p50_steps: stMed + 22, p50_sps: spsMed + 1.4 } },
        efforts: { L: { runs: 4, steps_q: [2, 4, 6, 8, 10], sps_q: [1, 1.1, 1.2, 1.3, 1.4], median_sps: 1.2 }, M: { runs: 4, steps_q: [8, 10, 12, 14, 16], sps_q: [1.5, 1.7, 1.8, 2, 2.2], median_sps: 1.8 }, H: { runs: 4, steps_q: [16, 20, 24, 28, 32], sps_q: [2, 2.2, 2.5, 2.8, 3], median_sps: 2.5 } },
      });
      const subRows = [mkRow("repo-scout", "Repo Scout", 30, 14, 2.0), mkRow("lead-architect", "Lead Architect", 20, 36, 2.5), mkRow("gemini-surgeon", "Gemini Surgeon", 10, 22, 1.8), mkRow("custom-extra", "Custom Extra", 6, 18, 2.1)];
      const projRows = Array.from({ length: 14 }, (_, i) => mkRow(`p-${String(i + 1).padStart(2, "0")}`, `Project ${i + 1}`, 100 - i, 10 + i, 2.0));
      const bundle = { speed_first_pass: {
        scatter_mode: "individual", scatter_cols: ["r", "m", "e", "b", "ts", "st", "sps", "dm", "rw", "fp", "mn"],
        scatter_tables: { r: ["repo-scout", "lead-architect"], m: ["m1", "m1"] },
        scatter_runs: [[0, 0, "M", "5h", 1700000000, 12, 2.0, 0.4, 0, 100, 0], [0, 0, "M", "5h", 1700000010, 28, null, 0, 0, 100, 0]],
        task_size_summary: { schema_version: 1, views: {
          subagents: { total_runs: 66, rows: subRows, buckets: [], zones: [
            { id: "subagents:cap_overrun:repo-scout", entity_key: "repo-scout", severity: "high", rule: "cap_overrun", label: "Stale overrun", x_min: 55, x_max: 90, y_band: "full", affected_runs: 4, total_runs: 30, share_pct: 13.3, contributors: [], lever: "Old.", evidence: "Stale." },
            { id: "subagents:target_zone:repo-scout", entity_key: "repo-scout", severity: "target", rule: "target_zone", label: "Approved target zone", x_min: 5, x_max: 55, y_band: "full", y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35, base_sps: 2.0, is_untimed: false, in_bounds_s: 20, in_bounds_ratio: 20, affected_runs: 20, total_runs: 30, share_pct: 66.7, contributors: [], lever: "Target.", evidence: "20/30 in zone." },
          ] },
          models: { total_runs: 0, rows: [], buckets: [], zones: [] }, projects: { total_runs: 1309, rows: projRows, buckets: [], zones: [] }, sessions: { total_runs: 0, rows: [], buckets: [], zones: [] },
        } },
      } };
      const card = seed("article", "v9TaskSizeCard"); V9.TaskSizeCard.render(bundle, {});
      const eqArr = (a, b) => assert.equal(JSON.stringify(a), JSON.stringify(b));
      const tblKeys = () => card.querySelectorAll("tr.v9-row-click").map((tr) => tr.dataset.rowKey);
      const laneKeys = () => card.querySelectorAll(".v9-ts-lane-row").map((g) => g.getAttribute("data-ts-key"));
      eqArr(tblKeys(), ["repo-scout", "lead-architect", "gemini-surgeon"]); eqArr(laneKeys(), tblKeys());
      const subCols = card.querySelectorAll("thead th").map((th) => th.getAttribute("data-col"));
      assert.equal(subCols.indexOf("in_bounds_pct") + 1, subCols.indexOf("rework_runs"));
      const subRowTds = card.querySelector("tr.v9-row-click").querySelectorAll("td").map((td) => td.getAttribute("data-col"));
      assert.equal(subRowTds.indexOf("in_bounds_pct") + 1, subRowTds.indexOf("rework_runs"));
      assert.equal(card.querySelector('tr.v9-row-click td[data-col="in_bounds_pct"]').textContent, "66.7%");
      card.querySelector('button[data-sort-key="usual_steps"]').click();
      eqArr(tblKeys(), ["repo-scout", "gemini-surgeon", "lead-architect"]); eqArr(laneKeys(), tblKeys());
      const subBtn = card.querySelector('[data-sub-other-toggle="1"]'); assert.ok(subBtn); subBtn.click();
      assert.equal(tblKeys().length, 4); eqArr(laneKeys(), tblKeys());
      assert.equal(card.querySelector('[data-ts-toggle="limits"]'), null);
      assert.equal(card.querySelectorAll(".v9-ts-toggle-btn").some((b) => /limits/i.test(b.textContent || "")), false);
      const stage = card.querySelector(".v9-ts-scatter-stage");
      const underlay = stage.querySelector("svg.v9-ts-zone-underlay");
      const canvas = stage.querySelector("canvas.v9-ts-scatter-canvas");
      const svg = stage.querySelector("svg.v9-ts-scatter-svg");
      assert.ok(underlay && canvas && svg);
      assert.ok(stage.children.indexOf(underlay) < stage.children.indexOf(canvas) && stage.children.indexOf(canvas) < stage.children.indexOf(svg));
      assert.equal(svg.querySelectorAll("defs pattern").length, 0);
      assert.equal(svg.querySelectorAll(".v9-ts-limit-line, .v9-ts-limit-pin").length, 0);
      const fillRects = underlay.querySelectorAll("rect.v9-ts-zone-fill.v9-ts-zone-target");
      assert.equal(fillRects.length, 1);
      assert.equal(fillRects[0].getAttribute("data-rule"), "target_zone");
      assert.equal(fillRects[0].getAttribute("pointer-events"), "none");
      const zRects = svg.querySelectorAll("rect.v9-ts-zone-rect.v9-ts-zone-frame.v9-ts-zone-target");
      assert.equal(zRects.length, 1);
      assert.equal(zRects[0].getAttribute("data-rule"), "target_zone");
      assert.equal(zRects[0].getAttribute("data-severity"), "target");
      assert.equal(zRects[0].getAttribute("fill"), "none");
      assert.equal(zRects[0].getAttribute("pointer-events"), "stroke");
      const trendLayer = svg.querySelector(".v9-ts-trend-layer");
      assert.equal(svg.children[svg.children.length - 1], trendLayer);
      assert.ok(svg.children.indexOf(zRects[0].closest(".v9-ts-lane-row")) < svg.children.indexOf(trendLayer));
      assert.ok(svg.querySelector(".v9-ts-trend-layer .v9-ts-trend-halo")); assert.ok(svg.querySelector(".v9-ts-trend-layer .v9-ts-trend-arrow"));
      const rail = svg.querySelector(".v9-ts-untimed-rail");
      assert.ok(rail); assert.equal(rail.getAttribute("y1"), "70.5"); assert.equal(rail.getAttribute("y2"), "70.5");
      card.querySelector('[data-ts-effort="split"]').click();
      const splitKeys = tblKeys(); eqArr(laneKeys(), splitKeys);
      const rsIdx = splitKeys.indexOf("repo-scout::H");
      eqArr(splitKeys.slice(rsIdx, rsIdx + 3), ["repo-scout::H", "repo-scout::M", "repo-scout::L"]);
      card.querySelector('[data-ts-effort="combined"]').click();
      card.querySelector('[data-ts-dim="projects"]').click();
      const projCols = card.querySelectorAll("thead th").map((th) => th.getAttribute("data-col"));
      assert.equal(projCols.includes("in_bounds_pct"), false);
      assert.equal(tblKeys().length, 12); eqArr(laneKeys(), tblKeys());
      const projBtn = card.querySelector('[data-proj-other-toggle="1"]');
      assert.ok(projBtn && projBtn.textContent.includes("Other Projects (2)"));
      projBtn.click(); assert.equal(tblKeys().length, 14); eqArr(laneKeys(), tblKeys());
      const emptyHost = seed("div", "v9EmptyColSpan");
      V9.TaskSizeTable.renderTable(emptyHost, [], { dim: "subagents" });
      assert.equal(emptyHost.querySelector("tr.v9-empty-row td").colSpan, 10);
      V9.TaskSizeTable.renderTable(emptyHost, [], { dim: "projects" });
      assert.equal(emptyHost.querySelector("tr.v9-empty-row td").colSpan, 9);
      console.log(JSON.stringify({ ok: true }));
    """)
    assert res["ok"] is True


def test_frontend_wave5e_trajectory_pucks() -> None:
    """Verify Wave 5E labeled trajectory pucks, merged/single-stop lanes, Trajectories toggle, legend parity, clamping, and CSS hygiene."""
    css_txt = (V9_DIR / "v9_task_size.css").read_text(encoding="utf-8")
    assert "!important" not in css_txt
    assert re.search(r"\.v9-ts-trend-stop\s*,\s*\.v9-ts-trend-seg\s*\{[^}]*pointer-events:\s*all", css_txt)
    assert re.search(r"\.v9-ts-trend-layer\s*\{[^}]*pointer-events:\s*none", css_txt)
    assert re.search(r'\.v9-ts-trend-grp\[data-dim="1"\][^{]*\{[^}]*pointer-events:\s*none', css_txt)
    assert re.search(r"\.v9-ts-leg-puck\.is-span\s*\{[^}]*border-style:\s*dashed", css_txt)
    assert ".v9-ts-leg-puck.is-span-center" in css_txt
    assert "@media (forced-colors: active)" in css_txt
    fc_block = css_txt.split("@media (forced-colors: active)", 1)[1]
    assert ".v9-ts-trend-ring" in fc_block and ".v9-ts-leg-puck" in fc_block
    for cls in (".v9-ts-trend-lbl", ".v9-ts-leg-puck"):
        for rule in re.findall(rf"{re.escape(cls)}[^{{]*\{{[^}}]+\}}", css_txt):
            assert all(float(px) >= 11 for px in re.findall(r"font-size:\s*([0-9.]+)px", rule))

    res = _run_node(r"""
      ["v9_table_sort.js","v9_subagent_shared.js","v9_speed_runs.js","v9_speed_log.js","v9_speed_trends.js","v9_task_size_buckets.js","v9_task_size_data.js","v9_task_size_zones.js","v9_task_size_lanes.js","v9_task_size_typical.js","v9_task_size_table.js","v9_task_size_card.js"].forEach(loadV9);
      const eqArr = (a, b) => assert.equal(JSON.stringify(a), JSON.stringify(b));
      assert.equal(V9.SpeedTrends.resolveSpanLetter({ period: { preset: "ytd" } }), "Y");
      assert.equal(V9.SpeedTrends.resolveSpanLetter({ period: { preset: "last_90d" } }), "Q");
      assert.equal(V9.SpeedTrends.resolveSpanLetter({ period: { preset: "last_30d" } }), "M");
      assert.equal(V9.SpeedTrends.resolveSpanLetter({ period: { preset: "last_7d" } }), "W");
      assert.equal(V9.SpeedTrends.resolveSpanLetter({ period: { preset: "today" } }), "D");
      assert.equal(V9.SpeedTrends.resolveSpanLetter({}), "S");
      const cz = { runs: 10, avg_steps: 20, cost_usd: 0, horizons: { span: { runs: 10, avg_steps: 20, cost_usd: 0 }, "5h": { runs: 3, avg_steps: 30, cost_usd: 0.18 } } };
      eqArr(V9.SpeedTrends.buildTrendStops(cz, "steps", "cost_usd", {}).map((s) => s.key), ["5h"]);
      const cd = { runs: 10, avg_steps: 20, cost_usd: 0.05, horizons: { span: { runs: 10, avg_steps: 20, cost_usd: 0.05 }, "5h": { runs: 10, avg_steps: 20, cost_usd: 0.18 } } };
      eqArr(V9.SpeedTrends.buildTrendStops(cd, "steps", "cost_usd", {}).map((s) => s.key), ["span", "5h"]);
      const pSolid = V9.SpeedTrends.renderTrendPuck(V9.TaskSizeLanes.svgEl, { key: "span", label: "M", px: 50, py: 20, r: 9 }, { solidSpan: true });
      assert.equal(pSolid.querySelector("circle[data-speed-horizon]").getAttribute("stroke-dasharray"), null);
      const pDep = V9.SpeedTrends.renderTrendPuck(V9.TaskSizeLanes.svgEl, { key: "span", label: "M", px: 50, py: 20, r: 9 }, { solidSpan: true, isDep: true });
      assert.ok(pDep.querySelector("circle[data-speed-horizon]").getAttribute("stroke-dasharray"));

      const mkEffs = () => ({
        L: { runs: 4, steps_q: [2, 4, 6, 8, 10], sps_q: [1, 1.1, 1.2, 1.3, 1.4], median_sps: 1.2 },
        M: { runs: 4, steps_q: [8, 10, 14, 18, 22], sps_q: [1.5, 1.7, 2.0, 2.2, 2.4], median_sps: 2.0 },
        H: { runs: 4, steps_q: [20, 24, 30, 36, 42], sps_q: [2.2, 2.4, 2.8, 3.0, 3.4], median_sps: 2.8 },
      });
      const rows = [
        { key: "repo-scout", label: "Repo Scout", runs: 30, editable_runs: 30, clean_runs: 30, retry_runs: 0, clean_pct: 100, timed_runs: 30,
          avg_steps: 24, steps_q: [4, 6, 24, 40, 160], dur_s_q: [8, 12, 48, 80, 320], sps_q: [0.5, 1.2, 2.0, 3.5, 8.0], median_sps: 2.0,
          horizons: { span: { runs: 30, p50_steps: 6, p50_sps: 0.4 }, "7d": { runs: 12, p50_steps: 30, p50_sps: 2.0 }, "5h": { runs: 3, p50_steps: 150, p50_sps: 10.0 } }, efforts: mkEffs() },
        { key: "lead-architect", label: "Lead Architect", runs: 20, editable_runs: 20, clean_runs: 20, retry_runs: 0, clean_pct: 100, timed_runs: 20,
          avg_steps: 20, steps_q: [10, 15, 20, 25, 30], dur_s_q: [20, 30, 40, 50, 60], sps_q: [1.5, 1.8, 2.0, 2.2, 2.5], median_sps: 2.0,
          horizons: { span: { runs: 20, p50_steps: 20, p50_sps: 2.0 }, "5h": { runs: 4, p50_steps: 21, p50_sps: 2.05 } }, efforts: mkEffs() },
        { key: "gemini-surgeon", label: "Gemini Surgeon", runs: 12, editable_runs: 12, clean_runs: 12, retry_runs: 0, clean_pct: 100, timed_runs: 12,
          avg_steps: 18, steps_q: [8, 12, 18, 24, 30], dur_s_q: [16, 24, 36, 48, 60], sps_q: [1.4, 1.7, 2.0, 2.3, 2.6], median_sps: 2.0,
          horizons: {}, efforts: mkEffs() },
      ];
      const mkBundle = (period) => ({
        ...(period ? { period } : {}),
        speed_first_pass: {
          scatter_mode: "individual", scatter_cols: ["r", "m", "e", "b", "ts", "st", "sps", "dm", "rw", "fp", "mn"],
          scatter_tables: { r: ["repo-scout"], m: ["m1"] }, scatter_runs: [[0, 0, "M", "5h", 1700000000, 12, 2.0, 0.4, 0, 100, 0]],
          task_size_summary: { schema_version: 1, views: { subagents: { total_runs: 62, rows, buckets: [], zones: [] }, models: { total_runs: 0, rows: [], buckets: [], zones: [] }, projects: { total_runs: 0, rows: [], buckets: [], zones: [] }, sessions: { total_runs: 0, rows: [], buckets: [], zones: [] } } },
        },
      });

      const card = seed("article", "v9TaskSizeCard");
      V9.TaskSizeCard.render(mkBundle({ preset: "last_30d" }), {});
      const grps = card.querySelectorAll(".v9-ts-trend-layer .v9-ts-trend-grp");
      assert.equal(grps.length, 3);
      const sepStops = grps[0].querySelectorAll(".v9-ts-trend-stop");
      eqArr(sepStops.map((s) => s.querySelector("text").textContent), ["M", "7d", "5h"]);
      const segs = grps[0].querySelectorAll(".v9-ts-trend-seg");
      assert.equal(segs.length, 2);
      assert.ok(segs.every((s) => s.getAttribute("tabindex") === "0" && s.getAttribute("role") === "button" && Boolean(s.getAttribute("aria-label"))));
      const sepRings = sepStops.map((s) => s.querySelector("circle.v9-ts-trend-ring"));
      assert.ok(sepRings.every((c) => c.getAttribute("fill") === "var(--bg-surface)"));
      assert.equal(sepRings[0].getAttribute("stroke-dasharray"), "2.5 2");
      assert.equal(sepRings[1].getAttribute("stroke-dasharray"), null);
      assert.equal(sepRings[2].getAttribute("stroke-dasharray"), null);
      eqArr(sepRings.map((c) => c.getAttribute("r")), ["9", "9", "9.5"]);

      const nearStops = grps[1].querySelectorAll(".v9-ts-trend-stop");
      assert.equal(nearStops.length, 1);
      assert.equal(nearStops[0].querySelector("text").textContent, "M\u00b75h");
      assert.equal(nearStops[0].querySelector("circle.v9-ts-trend-ring").getAttribute("r"), "12");
      assert.equal(nearStops[0].querySelector("text").classList.contains("is-merged"), true);
      nearStops[0].click();
      const mTip = document.getElementById("v9TsTooltip").textContent;
      assert.ok(mTip.includes("M\u00b75h") && mTip.includes("vs M") && mTip.includes("+5.0% steps") && mTip.includes("+2.5% pace") && !mTip.includes("0.0%"));

      const quietStops = grps[2].querySelectorAll(".v9-ts-trend-stop");
      assert.equal(quietStops.length, 1);
      assert.equal(quietStops[0].querySelector("text").textContent, "M");
      assert.equal(card.querySelectorAll(".v9-ts-lane-row")[2].querySelector(".v9-ts-median-ring"), null);

      const shell = card.querySelector(".v9-speed-plot-shell");
      for (const [w, laneH] of [[390, 46], [1440, 52]]) {
        V9.TaskSizeTypical.renderSwimlaneScatter(shell, rows, { dim: "subagents", bundle: mkBundle({ preset: "last_30d" }), showTrajectories: true, showEnvelope: true, containerWidth: w });
        const s0 = shell.querySelectorAll(".v9-ts-trend-grp")[0].querySelectorAll(".v9-ts-trend-stop");
        assert.equal(s0.length, 3);
        const pts = s0.map((s) => { const c = s.querySelector("circle.v9-ts-trend-ring"); return { cx: Number(c.getAttribute("cx")), cy: Number(c.getAttribute("cy")), r: Number(c.getAttribute("r")) }; });
        for (let i = 0; i < pts.length; i++) {
          assert.ok(pts[i].cy >= 24 + pts[i].r + 1.5 - 1e-6 && pts[i].cy <= 24 + laneH - pts[i].r - 1.5 + 1e-6, `cy clamp failed at w=${w}`);
          for (let j = i + 1; j < pts.length; j++) assert.ok(Math.hypot(pts[j].cx - pts[i].cx, pts[j].cy - pts[i].cy) >= pts[i].r + pts[j].r);
        }
        assert.equal(shell.querySelectorAll(".v9-ts-lane-row")[2].querySelector(".v9-ts-median-ring"), null);
      }
      V9.TaskSizeTypical.renderSwimlaneScatter(shell, rows, { dim: "subagents", bundle: mkBundle({ preset: "last_30d" }), showTrajectories: true, showEnvelope: true, focusedKey: "repo-scout", containerWidth: 920 });
      const dimGrps = shell.querySelectorAll(".v9-ts-trend-grp");
      assert.equal(dimGrps[0].getAttribute("data-dim"), null);
      assert.equal(dimGrps[1].getAttribute("data-dim"), "1");
      assert.ok(dimGrps[0].querySelectorAll(".v9-ts-trend-stop, .v9-ts-trend-seg").every((s) => s.getAttribute("tabindex") === "0"));
      assert.ok(dimGrps[1].querySelectorAll(".v9-ts-trend-stop, .v9-ts-trend-seg").every((s) => s.getAttribute("tabindex") === null));

      const legTexts = (root) => root.querySelectorAll(".v9-ts-leg-puck").map((p) => p.textContent);
      V9.TaskSizeCard.render(mkBundle({ preset: "last_90d" }), {});
      assert.equal(card.querySelector(".v9-speed-foot-legend").textContent.includes("Window"), false);
      eqArr(legTexts(card), ["Q", "L", "M", "H", "Q", "7d", "5h"]);
      V9.TaskSizeCard.render(mkBundle(null), {});
      eqArr(legTexts(card), ["S", "L", "M", "H", "S", "7d", "5h"]);
      assert.equal(card.querySelector(".v9-ts-trend-stop").querySelector("text").textContent, "S");
      V9.TaskSizeCard.render(mkBundle({ preset: "last_30d" }), {});
      eqArr(legTexts(card), ["M", "L", "M", "H", "M", "7d", "5h"]);
      assert.equal(card.querySelectorAll(".v9-ts-leg-puck.is-span-center").length, 1);
      assert.equal(card.querySelectorAll(".v9-ts-leg-trend .v9-ts-leg-puck.is-span").length, 1);
      assert.ok(card.querySelector(".v9-ts-leg-puck.is-span-center").parentElement.textContent.includes("span center"));

      const trajBtn = card.querySelector('[data-ts-toggle="trajectories"]');
      assert.equal(trajBtn.getAttribute("aria-pressed"), "true");
      trajBtn.click();
      assert.equal(card.querySelector('[data-ts-toggle="trajectories"]').getAttribute("aria-pressed"), "false");
      assert.equal(V9.TaskSizeCard.getState().showTrajectories, false);
      assert.equal(JSON.parse(localStorage.getItem("agy_v9_task_size_card")).v, 3);
      assert.equal(JSON.parse(localStorage.getItem("agy_v9_task_size_card")).showTrajectories, false);
      assert.equal(card.querySelectorAll('.v9-ts-trend-stop[data-ts-horizon="7d"], .v9-ts-trend-stop[data-ts-horizon="5h"]').length, 0);
      assert.equal(card.querySelectorAll(".v9-ts-trend-seg").length, 0);
      assert.equal(card.querySelectorAll(".v9-ts-trend-stop").length, 3);
      assert.equal(card.querySelector(".v9-ts-trend-stop text").textContent, "M");
      assert.equal(card.querySelector(".v9-ts-leg-trend"), null);
      assert.ok(card.querySelector(".v9-speed-foot-legend").textContent.includes("span center"));
      assert.ok(card.querySelector(".v9-speed-foot-legend").textContent.includes("L-M-H"));

      card.querySelector('[data-ts-effort="split"]').click();
      const splitStops = card.querySelectorAll(".v9-ts-trend-stop");
      assert.equal(splitStops.length, 9);
      const byTier = {};
      splitStops.forEach((s) => { const t = s.getAttribute("data-ts-tier"); (byTier[t] = byTier[t] || []).push(s); });
      assert.equal(byTier.L.length, 3); assert.equal(byTier.M.length, 3); assert.equal(byTier.H.length, 3);
      assert.ok(byTier.L.every((s) => s.querySelector("text").textContent === "L" && s.querySelector("circle.v9-ts-trend-ring").getAttribute("stroke-dasharray") === "2 2"));
      assert.ok(byTier.M.every((s) => s.querySelector("text").textContent === "M" && s.querySelector("circle.v9-ts-trend-ring").getAttribute("stroke-dasharray") === null));
      assert.ok(byTier.H.every((s) => s.querySelector("text").textContent === "H" && s.querySelector("circle.v9-ts-trend-ring").getAttribute("stroke-dasharray") === null));
      console.log(JSON.stringify({ ok: true }));
    """)
    assert res["ok"] is True

