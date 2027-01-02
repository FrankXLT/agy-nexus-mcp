#!/usr/bin/env python3
"""Hermetic v5.6.7 Wave 1 regression tests for Step Scale & Pace Deviation."""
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

from agy_nexus import task_size_telemetry  # noqa: E402

_BANNED_RE = re.compile(r"(wilson|cohort|iqr|whisker|first-try success)", re.I)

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

_V9_FILES = (
    "v9_table_sort.js", "v9_subagent_shared.js", "v9_speed_runs.js", "v9_speed_trends.js",
    "v9_task_size_buckets.js", "v9_task_size_data.js", "v9_task_size_zones.js",
    "v9_task_size_lanes.js", "v9_task_size_typical.js", "v9_task_size_table.js", "v9_task_size_card.js",
)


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


def _mk_run(r: str, m: str, st: int, sps: float, *, rw: int = 0, e: str = "M", pid: str = "p1", cid: str = "") -> dict[str, Any]:
    return {"r": r, "m": m, "e": e, "st": st, "_active_s": st * sps, "rw": rw, "fp": 0.0 if rw else 100.0, "_pid": pid, "_cid": cid or f"c-{pid}", "_age_s": 100.0}


def _seed_agents(tmp_path: Path, caps: dict[str, int | None]) -> None:
    ag = tmp_path / "agents"
    ag.mkdir(exist_ok=True)
    for role, cap in caps.items():
        cap_line = f"step_cap: {cap}\n" if cap is not None else ""
        (ag / f"{role}.md").write_text(f"---\nname: {role}\n{cap_line}---\n{role} role.\n", encoding="utf-8")


def test_models_dispatch_wait_combined_and_split(tmp_path: Path) -> None:
    """Verify models emit deterministic target_zone on Combined and split tiers, attach spawn metadata, and pass hygiene."""
    _seed_agents(tmp_path, {"main-agent": None, "gemini-surgeon": 120})
    convs: dict[str, Any] = {}
    runs: list[dict[str, Any]] = []
    for i in range(15):
        cid = f"cm-{i}"
        convs[cid] = {"agent_name": "main-agent"}
        runs.append(_mk_run("main-agent", "carbon", 8, 4.5, e="M", cid=cid))
        runs.append(_mk_run("gemini-surgeon", "carbon", 28, 2.6, e="H", cid=f"ch-{i}"))
        runs.append(_mk_run("gemini-surgeon", "helium", 8, 4.5, e="M", cid=f"he-{i}"))
        nl_cid = f"nl-{i}"
        convs[nl_cid] = {"agent_name": "main-agent"}
        runs.append(_mk_run("main-agent", "neon", 28, 4.5, e="M", cid=nl_cid))
    for i in range(6):
        convs[f"kid-c-{i}"] = {"agent_name": "gemini-surgeon", "is_subagent": True, "parent_id": f"cm-{i}"}
        convs[f"kid-n-{i}"] = {"agent_name": "gemini-surgeon", "is_subagent": True, "parent_id": f"nl-{i}"}
    convs["kid-c-extra"] = {"agent_name": "gemini-surgeon", "is_subagent": True, "parent_id": "cm-0"}

    payload: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(payload, [], runs, db_convs=convs, agy_config_dir=tmp_path)
    m_view = payload["task_size_summary"]["views"]["models"]
    rows = {r["key"]: r for r in m_view["rows"]}
    assert rows["carbon"]["is_dispatcher"] is True and rows["carbon"]["spawned_children"] == 7
    assert rows["carbon"]["efforts"]["M"]["is_dispatcher"] is True and rows["carbon"]["efforts"]["M"]["spawned_children"] == 7
    assert rows["carbon"]["efforts"]["H"]["is_dispatcher"] is False and rows["carbon"]["efforts"]["H"]["spawned_children"] == 0
    assert rows["helium"]["is_dispatcher"] is False and rows["helium"]["spawned_children"] == 0
    assert rows["neon"]["is_dispatcher"] is True and rows["neon"]["spawned_children"] == 6

    assert all(z["rule"] == "target_zone" and z["severity"] == "target" for z in m_view["zones"])
    tz_by_ek = {z["entity_key"]: z for z in m_view["zones"]}
    assert set(tz_by_ek) == {"carbon", "carbon::M", "carbon::H", "helium", "helium::M", "neon", "neon::M"}
    expected_spans = {
        "carbon": (2, 90), "carbon::M": (2, 35), "carbon::H": (12, 120),
        "helium": (5, 90), "helium::M": (4, 55),
        "neon": (10, 120), "neon::M": (4, 55),
    }
    for ek, (x0, x1) in expected_spans.items():
        z = tz_by_ek[ek]
        assert (z["severity"], z["y_band"], z["x_min"], z["x_max"]) == ("target", "full", x0, x1)
        assert (z["y_min_s"], z["y_max_s"], z["y_min_ratio"], z["y_max_ratio"]) == (None, 1.5, None, 1.35)
        assert z["fast_pace_s_runs"] == 0 and z["fast_pace_ratio_runs"] == 0
    assert payload["task_size_summary"]["views"]["projects"]["zones"] == []
    assert payload["task_size_summary"]["views"]["sessions"]["zones"] == []
    for z in m_view["zones"]:
        assert not _BANNED_RE.search(f"{z['evidence']} {z['lever']}")


def test_models_tier_overlap_project_stratified_15pct_and_dedupe(tmp_path: Path) -> None:
    """Verify models target_zone dedupe, disjoint IDs, zero min-run cutoff, and exact run-share counts."""
    _seed_agents(tmp_path, {"repo-scout": 55, "gemini-surgeon": 120, "test-auditor": 90, "main-agent": None})
    roles = ("repo-scout", "gemini-surgeon", "test-auditor")
    runs: list[dict[str, Any]] = []
    for i in range(15):
        r = roles[i % 3]
        runs.append(_mk_run(r, "hydrogen", 20, 2.2, rw=1 if i == 0 else 0, e="L", pid="p1"))
        runs.append(_mk_run(r, "hydrogen", 20, 2.1, rw=0, e="M", pid="p1"))
    for i in range(5):
        runs.append(_mk_run(roles[i % 3], "hydrogen", 22, 2.0, rw=1 if i < 2 else 0, e="H", pid="p1"))
    for i in range(15):
        runs.append(_mk_run(roles[i % 3], "hydrogen", 50, 2.1, rw=0, e="M", pid="p2"))
    for i in range(5):
        runs.append(_mk_run(roles[i % 3], "hydrogen", 52, 2.0, rw=1 if i == 0 else 0, e="H", pid="p2"))
    for i in range(15):
        runs.append(_mk_run(roles[i % 3], "hydrogen", 90, 2.5, rw=0, e="L", pid="p2"))
    for i in range(5):
        runs.append(_mk_run(roles[i % 3], "hydrogen", 92, 2.0, rw=1 if i == 0 else 0, e="H", pid="p2"))
    # Include a single-run model to verify zero minimum-run cutoff
    runs.append(_mk_run("repo-scout", "tiny-model", 10, 1.5, rw=0, e="L", pid="p1"))

    convs = {"disp-0": {"agent_name": "main-agent"}, "disp-1": {"agent_name": "main-agent"}, "k-0": {"agent_name": "repo-scout", "is_subagent": True, "parent_id": "disp-0"}, "k-1": {"agent_name": "repo-scout", "is_subagent": True, "parent_id": "disp-1"}}
    for i in range(15):
        runs.append(_mk_run("main-agent", "hydrogen", 10, 1.0, rw=0, e="L", pid="p1", cid="disp-0"))
    for i in range(5):
        runs.append(_mk_run("main-agent", "hydrogen", 10, 2.0, rw=1, e="H", pid="p1", cid="disp-1"))

    payload: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(payload, [], runs, db_convs=convs, agy_config_dir=tmp_path, is_single_project=False)
    m_zones = payload["task_size_summary"]["views"]["models"]["zones"]
    assert all(z["rule"] == "target_zone" and z["severity"] == "target" for z in m_zones)
    assert len({z["id"] for z in m_zones}) == len(m_zones)
    by_ek = {z["entity_key"]: z for z in m_zones}
    assert {"hydrogen", "hydrogen::L", "hydrogen::M", "hydrogen::H", "tiny-model", "tiny-model::L"} <= set(by_ek)
    assert (by_ek["hydrogen::L"]["x_min"], by_ek["hydrogen::L"]["x_max"]) == (2, 25)
    assert by_ek["hydrogen::L"]["over_max_runs"] == 15
    assert (by_ek["tiny-model::L"]["x_min"], by_ek["tiny-model::L"]["x_max"], by_ek["tiny-model::L"]["total_runs"]) == (2, 25, 1)


def test_per_tier_subagent_and_model_zones(tmp_path: Path) -> None:
    """Verify Combined and L/M/H target_zone emission, pace/step bound counts, and uncapped subagent exclusion."""
    _seed_agents(tmp_path, {"gemini-surgeon": 50, "uncapped-custom": None})
    runs = (
        [_mk_run("gemini-surgeon", "hydrogen", 10, 1.0, rw=0, e="L") for _ in range(15)]
        + [_mk_run("gemini-surgeon", "hydrogen", 10, 1.0, rw=0, e="H") for _ in range(12)]
        + [_mk_run("gemini-surgeon", "hydrogen", 70, 3.0, rw=1, e="H") for _ in range(11)]
        + [_mk_run("uncapped-custom", "hydrogen", 20, 1.5, rw=0, e="M") for _ in range(5)]
    )
    payload: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(payload, runs, runs, agy_config_dir=tmp_path)
    sub_by_ek = {z["entity_key"]: z for z in payload["task_size_summary"]["views"]["subagents"]["zones"]}
    assert set(sub_by_ek) == {"gemini-surgeon", "gemini-surgeon::L", "gemini-surgeon::H"}
    assert "uncapped-custom" not in sub_by_ek
    assert (sub_by_ek["gemini-surgeon::L"]["x_min"], sub_by_ek["gemini-surgeon::L"]["x_max"]) == (10, 50)
    assert sub_by_ek["gemini-surgeon::L"]["share_pct"] == 100.0 and sub_by_ek["gemini-surgeon::L"]["over_max_runs"] == 0
    assert sub_by_ek["gemini-surgeon::H"]["over_max_runs"] == 11 and sub_by_ek["gemini-surgeon::H"]["share_pct"] < 100.0
    assert sub_by_ek["gemini-surgeon"]["fast_pace_s_runs"] == 0 and sub_by_ek["gemini-surgeon"]["fast_pace_ratio_runs"] == 0

    mdl_by_ek = {z["entity_key"]: z for z in payload["task_size_summary"]["views"]["models"]["zones"]}
    assert {"hydrogen", "hydrogen::L", "hydrogen::M", "hydrogen::H"} <= set(mdl_by_ek)
    assert (mdl_by_ek["hydrogen::H"]["x_min"], mdl_by_ek["hydrogen::H"]["x_max"]) == (12, 120)
    assert mdl_by_ek["hydrogen::H"]["below_min_runs"] == 12
    assert mdl_by_ek["hydrogen::H"]["slow_pace_ratio_runs"] == 11
    assert mdl_by_ek["hydrogen::H"]["fast_pace_s_runs"] == 0 and mdl_by_ek["hydrogen::H"]["fast_pace_ratio_runs"] == 0


def test_showcase_privacy_preserves_split_tier_zones(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify showcase privacy scrubbing preserves ::L/::M/::H target_zone suffixes, signed/float bounds, counts, and dispatcher meta."""
    monkeypatch.setenv("HOME", str(tmp_path))
    _load_script_mod("showcase_privacy_zones", SCRIPTS_DIR / "showcase_privacy_zones.py")
    ext = _load_script_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")
    eds = _load_script_mod("export_depersonalized_showcase", SCRIPTS_DIR / "export_depersonalized_showcase.py")
    monkeypatch.setattr(eds, "load_all_secret_values", lambda *a, **kw: set())

    dp = eds.ShowcaseDepersonalizer()
    dp._home_user, dp._secret_vals = "fakeuser", ["fake-tok-99"]
    raw_pid, raw_cid = "aaaaaaaa-1111-4111-8111-111111111111", "bbbbbbbb-2222-4222-8222-222222222222"
    mk_z = lambda zid, ek, x0, x1, yb="full", untimed=False, bsps=2.0, ev="Clean note.": {
        "id": zid, "entity_key": ek, "severity": "target", "rule": "target_zone", "label": "Approved target zone",
        "x_min": x0, "x_max": x1, "y_band": yb, "y_min_s": None, "y_max_s": 1.5,
        "y_min_ratio": None, "y_max_ratio": 1.35, "base_sps": bsps, "is_untimed": untimed,
        "affected_runs": 6, "total_runs": 20, "share_pct": 30.0,
        "in_bounds_s": 6, "in_bounds_ratio": 6, "timed_runs": 0 if untimed else 20,
        "below_min_runs": 2, "over_max_runs": 3, "slow_pace_s_runs": 1, "fast_pace_s_runs": 0,
        "slow_pace_ratio_runs": 1, "fast_pace_ratio_runs": 0,
        "contributors": [], "lever": "Keep runs in target corridor.", "evidence": ev,
    }
    priv_z = mk_z(f"projects:target_zone:{raw_pid}::H", f"{raw_pid}::H", 15, 70, yb="centerline", untimed=True, bsps=None, ev=f"Host box.lan 192.168.42.7 token fake-tok-99 ({raw_pid})")
    priv_z["secret_extra_field"] = "strip-me"
    sfp = {
        "by_project": [{"project_id": raw_pid, "project_name": "Secret Proj", "workspace": "/home/fakeuser/projects/secret-proj"}],
        "by_session": [{"project_id": raw_pid, "conversation_id": raw_cid, "short_id": raw_cid[:8], "title": "Private", "workspace": "/home/fakeuser/projects/secret-proj"}],
        "task_size_summary": {"schema_version": 1, "views": {
            "subagents": {"rows": [{"key": "gemini-surgeon", "label": "Gemini Surgeon", "runs": 20}], "top_handler_keys": ["gemini-surgeon"], "buckets": [], "zones": [mk_z("subagents:target_zone:gemini-surgeon::L", "gemini-surgeon::L", 10, 120)]},
            "models": {"rows": [{"key": "carbon", "label": "Carbon", "runs": 30, "is_dispatcher": True, "spawned_children": 7, "efforts": {"M": {"is_dispatcher": True, "spawned_children": 7}}}], "top_handler_keys": ["carbon"], "buckets": [], "zones": [
                mk_z("models:target_zone:carbon::M", "carbon::M", 2, 35),
                mk_z("models:target_zone:hydrogen::H", "hydrogen::H", 12, 120),
            ]},
            "projects": {"rows": [{"key": raw_pid, "label": "Secret Proj", "runs": 20}], "top_handler_keys": [raw_pid], "buckets": [], "zones": [priv_z]},
            "sessions": {"rows": [{"key": raw_cid, "label": "Private", "project_id": raw_pid, "short_id": raw_cid[:8], "runs": 20}], "top_handler_keys": [raw_cid], "buckets": [], "zones": []},
        }},
    }
    out = ext.depersonalize_speed_first_pass(sfp, dp, eds._scrub_dyn_ws)
    dumped = json.dumps(out)
    ext.assert_no_export_leaks(dumped, dp, {raw_cid}, set())
    for bad in (raw_pid, raw_cid, "fakeuser", "192.168.42.7", "box.lan", "fake-tok-99", "secret-proj", "secret_extra_field"):
        assert bad not in dumped

    views = out["task_size_summary"]["views"]
    m_row = views["models"]["rows"][0]
    assert m_row["is_dispatcher"] is True and m_row["spawned_children"] == 7
    assert m_row["efforts"]["M"]["is_dispatcher"] is True and m_row["efforts"]["M"]["spawned_children"] == 7
    m_zones = views["models"]["zones"]
    assert [z["entity_key"] for z in m_zones] == ["carbon::M", "hydrogen::H"]
    assert all(z["rule"] == "target_zone" and z["severity"] == "target" for z in m_zones)
    assert all(z["y_min_s"] is None and z["y_max_s"] == 1.5 and z["y_min_ratio"] is None and z["y_max_ratio"] == 1.35 and z["base_sps"] == 2.0 for z in m_zones)
    assert len({z["id"] for z in m_zones}) == 2
    assert views["subagents"]["zones"][0]["entity_key"] == "gemini-surgeon::L"
    pz = views["projects"]["zones"][0]
    assert pz["entity_key"].endswith("::H") and pz["y_band"] == "centerline" and pz["is_untimed"] is True and pz["base_sps"] is None


def test_frontend_uniform_seconds_scale_and_zone_dedupe() -> None:
    """Verify uniform Seconds scale, solo zoom, Ratio labels, target_zone rendering/centerline, dedupe, and no hatch/limits."""
    v9_list = json.dumps(_V9_FILES)
    res = _run_node(f"""
      {v9_list}.forEach(loadV9);
      const mkM = (k, lbl, runs, med, q, effs, timed = true) => ({{
        key: k, label: lbl, runs, editable_runs: runs, clean_runs: runs, retry_runs: 0, clean_pct: 100, timed_runs: timed ? runs : 0,
        avg_steps: 24, steps_q: [6, 12, 24, 40, 80], dur_s_q: timed ? [12, 24, 48, 80, 160] : null,
        sps_q: q, median_sps: med, horizons: {{}}, efforts: effs,
      }});
      const eff = (med, q) => ({{ runs: 10, editable_runs: 10, clean_runs: 10, retry_runs: 0, clean_pct: 100, timed_runs: 10, avg_steps: 20, steps_q: [8, 12, 20, 30, 50], sps_q: q, median_sps: med, horizons: {{}} }});
      const rows = [
        mkM("wide", "Wide", 30, 3.0, [1.0, 2.0, 3.0, 5.0, 8.7], {{ M: eff(4.5, [3.0, 4.0, 4.5, 5.0, 5.5]), H: eff(3.0, [2.0, 2.5, 3.0, 3.5, 4.0]) }}),
        mkM("tight", "Tight", 25, 2.0, [1.4, 1.7, 2.0, 2.4, 2.9], {{ L: eff(1.5, [1.2, 1.3, 1.5, 1.7, 1.8]), H: eff(2.0, [1.5, 1.8, 2.0, 2.3, 2.6]) }}),
        mkM("untimed", "Untimed", 10, null, null, null, false),
      ];
      const mkZ = (id, ek, rule, x0, x1, yb = "full", untimed = false) => ({{
        id, entity_key: ek, severity: rule === "target_zone" ? "target" : "high", rule, label: "Approved target zone",
        x_min: x0, x_max: x1, y_band: yb, y_min_s: null, y_max_s: 1.5, y_min_ratio: null, y_max_ratio: 1.35,
        base_sps: untimed ? null : 2.0, is_untimed: untimed, affected_runs: 6, total_runs: 20, share_pct: 30, contributors: [], lever: "Try.", evidence: "Ev.",
      }});
      const zones = [
        mkZ("z0", "wide", "stall_knee", 20, 60),
        mkZ("z1", "wide", "target_zone", 5, 90), mkZ("z1d", "wide", "target_zone", 5, 90),
        mkZ("z2", "wide::M", "target_zone", 2, 35),
        mkZ("z3", "tight", "target_zone", 4, 120),
        mkZ("z4", "tight::H", "target_zone", 12, 120), mkZ("z4d", "tight::H", "target_zone", 12, 120),
        mkZ("z5", "untimed", "target_zone", 4, 60, "centerline", true),
      ];
      const bundle = {{ speed_first_pass: {{ scatter_mode: "individual", scatter_cols: ["r","m","e","b","ts","st","sps","dm","rw","fp","mn"], scatter_tables: {{ r: ["gemini-surgeon"], m: ["wide","tight"] }}, scatter_runs: [[0,0,"M","5h",1700000000,12,3.0,0.6,0,100,0]], task_size_summary: {{ schema_version: 1, views: {{ models: {{ total_runs: 65, rows, buckets: [], zones }}, subagents: {{ total_runs: 0, rows: [], buckets: [], zones: [] }}, projects: {{ total_runs: 0, rows: [], buckets: [], zones: [] }}, sessions: {{ total_runs: 0, rows: [], buckets: [], zones: [] }} }} }} }} }};
      const card = seed("article", "v9TaskSizeCard"); V9.TaskSizeCard.render(bundle, {{}});
      card.querySelector('[data-ts-dim="models"]').click();
      card.querySelector('[data-ts-dev="seconds"]').click();
      const stage = card.querySelector(".v9-ts-scatter-stage");
      const underlay = stage.querySelector("svg.v9-ts-zone-underlay");
      const canvas = stage.querySelector("canvas.v9-ts-scatter-canvas");
      const svg = stage.querySelector("svg.v9-ts-scatter-svg");
      assert.ok(underlay && canvas && svg);
      assert.ok(stage.children.indexOf(underlay) < stage.children.indexOf(canvas) && stage.children.indexOf(canvas) < stage.children.indexOf(svg));
      assert.equal(svg.querySelectorAll("defs pattern").length, 0);
      assert.equal(card.querySelector('[data-ts-toggle="limits"]'), null);
      assert.equal(svg.querySelectorAll(".v9-ts-limit-line, .v9-ts-limit-pin").length, 0);
      const laneOf = (k) => card.querySelector(`.v9-ts-lane-row[data-ts-key="${{k}}"]`);
      const rails = (k) => laneOf(k).querySelectorAll(".v9-ts-rail-lbl").map((n) => n.textContent);
      const eq = (a, b) => assert.equal(JSON.stringify(a), JSON.stringify(b));
      assert.equal(laneOf("wide").getAttribute("data-max-delta"), "6");
      assert.equal(laneOf("tight").getAttribute("data-max-delta"), "6");
      eq(rails("wide"), ["+6s", "0", "-6s"]); eq(rails("tight"), ["+6s", "0", "-6s"]); eq(rails("untimed"), ["\u2014"]);
      const uFills = underlay.querySelectorAll("rect.v9-ts-zone-fill.v9-ts-zone-target");
      eq(uFills.map((r) => [r.getAttribute("data-zone-key"), r.getAttribute("data-rule"), r.getAttribute("pointer-events")]), [["wide", "target_zone", "none"], ["tight", "target_zone", "none"]]);
      const tightFrames = laneOf("tight").querySelectorAll("rect.v9-ts-zone-rect.v9-ts-zone-frame.v9-ts-zone-target");
      eq(tightFrames.map((r) => [r.getAttribute("data-rule"), r.getAttribute("data-severity"), r.getAttribute("fill"), r.getAttribute("pointer-events")]), [["target_zone", "target", "none", "stroke"]]);
      const wideFrames = laneOf("wide").querySelectorAll("rect.v9-ts-zone-rect.v9-ts-zone-frame.v9-ts-zone-target");
      eq(wideFrames.map((r) => [r.getAttribute("data-rule"), r.getAttribute("data-severity"), r.getAttribute("fill"), r.getAttribute("pointer-events")]), [["target_zone", "target", "none", "stroke"]]);
      const trendLayer = svg.querySelector(".v9-ts-trend-layer");
      assert.equal(svg.children[svg.children.length - 1], trendLayer);
      assert.ok(svg.children.indexOf(laneOf("wide")) < svg.children.indexOf(trendLayer) && svg.children.indexOf(laneOf("tight")) < svg.children.indexOf(trendLayer));
      const untimedRects = laneOf("untimed").querySelectorAll("rect.v9-ts-zone-rect.v9-ts-zone-target.is-centerline");
      assert.equal(untimedRects.length, 1);
      assert.equal(laneOf("untimed").querySelectorAll(".v9-ts-zone-bracket").length, 1);
      const rowOf = (k) => card.querySelectorAll("tr.v9-row-click").find((tr) => tr.dataset.rowKey === k);
      rowOf("tight").click();
      assert.equal(laneOf("tight").getAttribute("data-max-delta"), "1.5");
      eq(rails("tight"), ["+1.5s", "0", "-1.5s"]);
      assert.equal(laneOf("wide").getAttribute("data-max-delta"), "6");
      card.querySelector('button[data-ts-reset="1"]').click();
      assert.equal(laneOf("tight").getAttribute("data-max-delta"), "6");
      card.querySelector('[data-ts-dev="ratio"]').click();
      eq(rails("wide"), ["2\u00d7", "1\u00d7", "\u00bd\u00d7"]); eq(rails("tight"), ["2\u00d7", "1\u00d7", "\u00bd\u00d7"]);
      card.querySelector('[data-ts-effort="split"]').click();
      const splitUnderlay = card.querySelector("svg.v9-ts-zone-underlay");
      eq(splitUnderlay.querySelectorAll("rect.v9-ts-zone-fill.v9-ts-zone-target").map((r) => r.getAttribute("data-zone-key")), ["wide::M", "tight::H"]);
      const thRects = laneOf("tight::H").querySelectorAll("rect.v9-ts-zone-rect.v9-ts-zone-frame.v9-ts-zone-target");
      assert.equal(thRects.length, 1);
      assert.equal(thRects[0].getAttribute("data-rule"), "target_zone");
      assert.equal(thRects[0].getAttribute("data-severity"), "target");
      assert.equal(thRects[0].getAttribute("data-entity-key"), "tight::H");
      assert.equal(thRects[0].getAttribute("fill"), "none");
      assert.equal(thRects[0].getAttribute("pointer-events"), "stroke");
      assert.equal(laneOf("tight::L").querySelectorAll("rect.v9-ts-zone-rect").length, 0);
      const wmRects = laneOf("wide::M").querySelectorAll("rect.v9-ts-zone-rect.v9-ts-zone-frame.v9-ts-zone-target");
      assert.equal(wmRects.length, 1);
      assert.equal(wmRects[0].getAttribute("data-rule"), "target_zone");
      assert.equal(wmRects[0].getAttribute("data-severity"), "target");
      assert.equal(wmRects[0].getAttribute("data-entity-key"), "wide::M");
      assert.equal(wmRects[0].getAttribute("fill"), "none");
      assert.equal(wmRects[0].getAttribute("pointer-events"), "stroke");
      console.log(JSON.stringify({{ ok: true }}));
    """)
    assert res["ok"] is True


def test_frontend_rework_count_pct_and_other_rollup() -> None:
    """Verify rework 'count (pct%)' 1-decimal formatting, zero rework '0 (0%)', scored outcome title, split isolation, rollup, and sort."""
    v9_list = json.dumps(_V9_FILES)
    res = _run_node(f"""
      {v9_list}.forEach(loadV9);
      const mkR = (k, lbl, runs, ed, rw, effs) => ({{
        key: k, label: lbl, runs, editable_runs: ed, retry_runs: rw, clean_runs: ed - rw,
        clean_pct: ed > 0 ? Math.round(((ed - rw) / ed) * 1000) / 10 : null,
        timed_runs: runs, avg_steps: 20, steps_q: [6, 12, 20, 30, 50], dur_s_q: [12, 24, 40, 60, 100],
        sps_q: [1, 1.5, 2, 2.5, 3], median_sps: 2.0, horizons: {{}}, efforts: effs,
      }});
      const rows = [
        mkR("repo-scout", "Repo Scout", 100, 100, 50, {{ M: {{ runs: 30, editable_runs: 30, retry_runs: 2, clean_runs: 28, clean_pct: 93.3, timed_runs: 30, avg_steps: 18, steps_q: [6, 10, 18, 26, 40], sps_q: [1, 1.5, 2, 2.5, 3], median_sps: 2.0, horizons: {{}} }} }}),
        mkR("gemini-surgeon", "Gemini Surgeon", 20, 20, 0, null),
        mkR("custom-alpha", "Custom Alpha", 10, 10, 5, null),
        mkR("custom-beta", "Custom Beta", 90, 90, 5, null),
      ];
      const byRole = [{{ role: "repo-scout", runs: 100, editable_runs: 100, rework_count: 50, clean_runs: 50 }}];
      const bundle = {{ speed_first_pass: {{ by_role: byRole, task_size_summary: {{ schema_version: 1, views: {{ subagents: {{ total_runs: 220, rows, buckets: [], zones: [] }}, models: {{ total_runs: 0, rows: [], buckets: [], zones: [] }}, projects: {{ total_runs: 0, rows: [], buckets: [], zones: [] }}, sessions: {{ total_runs: 0, rows: [], buckets: [], zones: [] }} }} }} }} }};
      const card = seed("article", "v9TaskSizeCard"); V9.TaskSizeCard.render(bundle, {{}});
      const rwTd = (tr) => tr.querySelector('td[data-col="rework_runs"]');
      const rowByKey = (k, root = card) => root.querySelectorAll("tr.v9-row-click").find((tr) => tr.dataset.rowKey === k);
      assert.equal(rwTd(rowByKey("repo-scout")).textContent, "50 (50.0%)");
      assert.ok(rwTd(rowByKey("repo-scout")).title.includes("scored outcome runs") && rwTd(rowByKey("repo-scout")).title.includes("complement of Clean %"));
      assert.equal(rwTd(rowByKey("gemini-surgeon")).textContent, "0 (0%)");
      assert.equal(rwTd(rowByKey("gemini-surgeon")).title, "0 of 20 scored outcome runs (0.0%, complement of Clean %)");
      const rollTr = card.querySelector('tr[data-sub-rollup="other"]');
      assert.ok(rollTr.textContent.includes("Other Roles (2)"));
      assert.equal(rwTd(rollTr).textContent, "10 (10.0%)");
      assert.equal(rwTd(rollTr).title, "10 of 100 scored outcome runs (10.0%, complement of Clean %)");
      card.querySelector('[data-sub-other-toggle="1"]').click();
      assert.equal(rwTd(rowByKey("custom-alpha")).textContent, "5 (50.0%)");
      assert.equal(rwTd(rowByKey("custom-alpha")).title, "5 of 10 scored outcome runs (50.0%, complement of Clean %)");
      assert.equal(rwTd(rowByKey("custom-beta")).textContent, "5 (5.6%)");
      assert.equal(rwTd(rowByKey("custom-beta")).title, "5 of 90 scored outcome runs (5.6%, complement of Clean %)");
      card.querySelector('[data-ts-effort="split"]').click();
      assert.equal(rwTd(rowByKey("repo-scout::M")).textContent, "2 (6.7%)");
      assert.equal(rwTd(rowByKey("repo-scout::M")).title, "2 of 30 scored outcome runs (6.7%, complement of Clean %)");
      card.querySelector('[data-ts-effort="combined"]').click();

      const host = seed("div", "v9RawTbl");
      V9.TaskSizeTable.renderTable(host, [
        {{ key: "r-hi-pct", label: "Hi Pct", is_registered: true, runs: 10, editable_runs: 10, retry_runs: 5, clean_pct: 50, steps_q: [5, 8, 10, 12, 15], sps_q: [1, 1.5, 2, 2.5, 3], median_sps: 2 }},
        {{ key: "r-hi-cnt", label: "Hi Cnt", is_registered: true, runs: 120, editable_runs: 120, retry_runs: 12, clean_pct: 90, steps_q: [5, 8, 10, 12, 15], sps_q: [1, 1.5, 2, 2.5, 3], median_sps: 2 }},
        {{ key: "r-unmeas", label: "Unmeas", is_registered: true, runs: 5, editable_runs: 0, retry_runs: null, rework_runs: null, rework_count: null, clean_pct: null, steps_q: [5, 8, 10, 12, 15], sps_q: [1, 1.5, 2, 2.5, 3], median_sps: 2 }},
      ], {{ dim: "subagents" }});
      assert.equal(rwTd(rowByKey("r-unmeas", host)).textContent, "\u2014");
      host.querySelector('button[data-sort-key="rework_runs"]').click();
      const sorted = host.querySelectorAll("tbody tr.v9-row-click").map((tr) => tr.dataset.rowKey);
      assert.equal(JSON.stringify(sorted), JSON.stringify(["r-hi-cnt", "r-hi-pct", "r-unmeas"]));
      console.log(JSON.stringify({{ ok: true }}));
    """)
    assert res["ok"] is True
