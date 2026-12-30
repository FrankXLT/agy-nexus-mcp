"""tests/test_v520_wave6_polish.py — Wave 6 & Addendum Regression Suite."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR, V9_DIR = REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import export_depersonalized_showcase as exporter
import showcase_digest_scrub as scrub
from agy_nexus import config as cfg
from agy_nexus import digest_evidence, handoff_queue, lease_policy, project_stats, release_poller, session_tree, sessions, stats_series

_SNAKE_UI_RE = re.compile(r"\b(?:unused_mcps|active_run_errors|timeout_stream_drop|provider_overload_5xx|startup_probes|failed_tool_steps|auth_budget_offline|auth_budget_gate|low_cache_sessions)\b")

_V9_VM_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {};
const unescHtml = (s) => String(s).replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const VOID = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","polygon"]);
function matchOne(n, sel) {
  if (!n || !sel || n.nodeType !== 1) return false;
  if (/^[a-z0-9_-]+$/i.test(sel)) return n.tagName === sel.toUpperCase();
  if (sel.startsWith("#")) return n.id === sel.slice(1);
  if (sel.startsWith(".")) return n.classList.contains(sel.slice(1));
  const m = /^([a-z0-9_-]+)?\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(sel);
  if (!m || (m[1] && n.tagName !== m[1].toUpperCase())) return false;
  return m[3] !== undefined ? n.getAttribute(m[2]) === m[3] : (m[2] === "open" ? Boolean(n.open || n.getAttribute("open") !== null) : n.getAttribute(m[2]) !== null);
}
const matchesSel = (n, s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean).some((part) => matchOne(n, part));
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function parseHtml(html) {
  const root = { children: [] }, stack = [root], re = /<\/?([a-zA-Z0-9_-]+)([^>]*)>|([^<]+)/g;
  for (let m; (m = re.exec(html)); ) {
    if (m[3] !== undefined) { stack[stack.length - 1].children.push({ nodeType: 3, textContent: unescHtml(m[3]), children: [] }); continue; }
    const raw = m[0], tag = m[1].toLowerCase(), attrStr = m[2] || "";
    if (raw.startsWith("</")) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag.toUpperCase()) { stack.length = i; break; } continue; }
    const el = mkEl(tag, ""), are = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g;
    for (let am; (am = are.exec(attrStr)); ) if (am[1] !== "/") el.setAttribute(am[1], unescHtml(am[2] ?? am[3] ?? am[4] ?? ""));
    const par = stack[stack.length - 1]; if (par.appendChild) par.appendChild(el); else par.children.push(el);
    if (!VOID.has(tag) && !attrStr.trim().endsWith("/")) stack.push(el);
  }
  return root.children;
}
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), id: id || "", parentElement: null, children: [], _ev: ev,
    style: {}, dataset: {}, value: "", checked: false, open: false, hidden: false, disabled: false, _text: "", _html: "",
    get parentNode() { return this.parentElement; }, get firstChild() { return this.children[0] || null; },
    get options() { return this.children.filter((c) => c.tagName === "OPTION"); },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); },
    set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v ?? ""); this._text = ""; this.children = !this._html ? [] : (this._html.includes("<") ? parseHtml(this._html) : [{ nodeType: 3, textContent: this._html, children: [] }]); this.children.forEach((c) => { if (c && c.nodeType === 1) c.parentElement = this; }); },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") { node.id = s; elems[s] = node; } if (k === "class") node.className = s; if (k === "open") node.open = true; if (k === "hidden") node.hidden = true; if (k === "disabled") node.disabled = true; if (k === "value") node.value = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    removeAttribute(k) { delete attrs[k]; if (k === "open") node.open = false; if (k === "hidden") node.hidden = false; if (k === "disabled") node.disabled = false; },
    appendChild(c) { if (!c) return c; c.parentElement = node; node.children.push(c); return c; },
    insertBefore(c, ref) { if (!c) return c; c.parentElement = node; const i = node.children.indexOf(ref); if (i >= 0) node.children.splice(i, 0, c); else node.children.push(c); return c; },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    replaceChildren(...a) { node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); },
    showModal() { node.open = true; attrs.open = ""; }, close() { node.open = false; delete attrs.open; }, focus() { ctx.document.activeElement = node; }, scrollIntoView() {},
    closest(s) { for (let c = node; c; c = c.parentElement) if (matchesSel(c, s)) return c; return null; },
    contains(o) { for (let c = o; c; c = c.parentElement) if (c === node) return true; return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); },
    querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", "");
const document = {
  documentElement: docEl, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener: (t, fn) => { (docEv[t] = docEv[t] || []).push(fn); },
  dispatchEvent: (e) => { const o = Object.assign({ target: document.activeElement || body, preventDefault() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise,
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; }, Event: function(t, o) { return { type: t, bubbles: Boolean(o && o.bubbles) }; },
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  navigator: { clipboard: { writeText: async () => true } },
  innerWidth: 1440, innerHeight: 900, location: { search: "?demo=1", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, addEventListener: (t, fn) => { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener: () => {},
  dispatchEvent: (e) => { (winEv[e.type] || []).forEach((f) => f(e)); }, setTimeout, clearTimeout, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, attrs) => { const n = mkEl(tag, id); Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, v)); (parent || body).appendChild(n); return n; };
["v9ProjectsDialog","v9ProjectsList","v9KpiGrid","v9ProjCard","v9ProjPlotTitle","v9ProjPlotSub","v9ProjSessionCtrl","v9ProjTableWrap","v9ProjFoot","v9EfficiencyCard","v9WireSub","v9WireClientHost","v9ErrorsCard","v9ErrorInsight","v9BillingTitle","v9BillingBody","v9BillingSub","v9BillingFoot","v9BillingKpiGrid","v9BillingSecondaryPair","v9ClientBillingHost","v9HandoffsHost","v9Toast"].forEach((id) => seed(id.endsWith("Dialog") ? "dialog" : "div", id));
seed("input", "v9ProjectsSearchInput", elems.v9ProjectsDialog, { type: "search" });
seed("select", "v9AnalyticsSessionSelect", elems.v9ProjSessionCtrl);
seed("button", "v9AnalyticsCopySessBtn", elems.v9ProjSessionCtrl);
seed("div", "v9WireCallsHost", seed("details", "v9WireCallsDrawer", seed("div", "v9WireFoot"), { hidden: "" }));
"""


def _run_v9_vm(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    if shutil.which("node") is None:
        pytest.skip("node executable not available")
    paths = [str(WEB_DIR / "demo_snapshot.js"), *[str(V9_DIR / f) for f in files]]
    script = (
        _V9_VM_HARNESS + f"\n{json.dumps(paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9; V9.state.demoMode = true; V9.state.bundle = V9.DemoAdapter.getDemoStatsBundle('month', 'to_date', 0); V9.state.wsTree = V9.DemoAdapter.getDemoWorkspaceTree();\n"
        + body
    )
    target = tmp_path / name
    target.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(target)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node probe failed ({name}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_wave6_f1_session_run_state_normalization_python(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Finding 1: normalize_session_run_state, session_tree, project_stats, stats_series, and lease_policy."""
    now = 1_765_000_000.0
    assert sessions.normalize_session_run_state("RUNNING", is_retired=True, now_ts=now) == ("COMPLETED", False)
    assert sessions.normalize_session_run_state("STALLED_WAITING_APPROVAL", is_retired=True, now_ts=now) == ("COMPLETED", False)
    assert sessions.normalize_session_run_state("KILLED", is_retired=True, now_ts=now) == ("KILLED", False)
    assert sessions.normalize_session_run_state("RUNNING", last_ts=now - 1900, has_active_job=False, now_ts=now) == ("IDLE", False)
    assert sessions.normalize_session_run_state("STALLED_WAITING_APPROVAL", last_ts=now - 2400, has_active_job=False, now_ts=now) == ("IDLE", False)
    assert sessions.normalize_session_run_state("RUNNING", last_ts=now - 2400, has_active_job=True, now_ts=now) == ("RUNNING", True)
    assert sessions.normalize_session_run_state("RUNNING", last_ts=now - 600, has_active_job=False, now_ts=now) == ("RUNNING", True)

    cid_ret, cid_stale = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    cid_job, cid_live = "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444"
    bg_dir, brain_dir = tmp_path / "bg", tmp_path / "brain"
    bg_dir.mkdir(parents=True); (brain_dir / cid_ret).mkdir(parents=True)
    (brain_dir / cid_ret / "RETIRED.json").write_text('{"ok": true}', encoding="utf-8")
    (bg_dir / "job-1.json").write_text(json.dumps({"status": "running", "conversation_id": cid_job}), encoding="utf-8")
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir); monkeypatch.setattr(cfg, "AGY_BRAIN_DIR", brain_dir)

    cur_now = time.time()
    raw_rows = [
        {"conversation_id": cid_ret, "status": "RUNNING", "is_running": True, "last_updated_ts": cur_now - 60},
        {"conversation_id": cid_stale, "status": "STALLED_WAITING_APPROVAL", "is_running": True, "last_updated_ts": cur_now - 3600},
        {"conversation_id": cid_job, "status": "RUNNING", "is_running": True, "last_updated_ts": cur_now - 3600},
        {"conversation_id": cid_live, "status": "RUNNING", "is_running": True, "last_updated_ts": cur_now - 120},
    ]
    tree_rows = [dict(r) for r in raw_rows]
    session_tree._normalize_tree_sessions(tree_rows, bg_dir, brain_dir)
    assert [(r["status"], r["is_running"]) for r in tree_rows] == [("COMPLETED", False), ("IDLE", False), ("RUNNING", True), ("RUNNING", True)]

    ps_rows = project_stats._normalize_project_sessions([{**r, "is_retired": r["conversation_id"] == cid_ret} for r in raw_rows], {cid_job}, cur_now)
    assert [(r["status"], r["is_running"]) for r in ps_rows] == [("COMPLETED", False), ("IDLE", False), ("RUNNING", True), ("RUNNING", True)]

    buckets = stats_series._build_project_buckets(
        {}, {}, {}, {"projects": [{"project_id": "p1", "project_name": "Alpha", "sessions": [{**r, "project_id": "p1", "project_name": "Alpha"} for r in raw_rows]}]},
        retired_cids={cid_ret}, bg_dir=bg_dir, now_ts=cur_now,
    )
    assert buckets["p1"]["running_count"] == 2

    monkeypatch.setattr(lease_policy, "load_active_job_cids", lambda: {cid_job})
    scoped = lease_policy.scope_tree_bundle({
        "projects": [{"project_id": "p1", "sessions": [{**r, "project_id": "p1"} for r in raw_rows], "other_running_sessions": [{**r, "project_id": "p1", "status": "RUNNING"} for r in raw_rows], "staged_handoffs": []}],
    }, "p1")
    pg = scoped["projects"][0]
    assert pg["running_count"] == 2 and [s["conversation_id"] for s in pg["other_running_sessions"]] == [cid_job, cid_live]


def test_wave6_f1_projects_modal_and_session_table_node_vm(tmp_path: Path) -> None:
    """Finding 1 JS: ProjectsModal idle-with-staged renders STAGED, retired RUNNING demotes to COMPLETED."""
    res = _run_v9_vm(tmp_path, "wave6_f1.js", [
        "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
        "v9_demo_adapter.js", "v9_projects_modal.js", "v9_table_sort.js", "v9_spark_bars.js", "v9_project_view.js",
    ], """
const nowSec = Date.now() / 1000;
const checks = {
  retired: V9.ProjectsModal.isSessionActiveRunning({ status: "RUNNING", is_running: true, is_retired: true, last_updated_ts: nowSec }),
  stale: V9.ProjectsModal.isSessionActiveRunning({ status: "STALLED_WAITING_APPROVAL", is_running: true, last_updated_ts: nowSec - 2500 }),
  staleJob: V9.ProjectsModal.isSessionActiveRunning({ status: "RUNNING", is_running: true, has_active_job: true, last_updated_ts: nowSec - 2500 }),
  live: V9.ProjectsModal.isSessionActiveRunning({ status: "RUNNING", is_running: true, last_updated_ts: nowSec - 60 }),
};
V9.state.notesData = { handoff_tickets: [{ handoff_id: "p-staged-01", project_id: "p-staged", status: "STAGED" }], project_statuses: [] };
V9.state.wsTree = { projects: [{ project_id: "p-staged", project_name: "Staged Repo", staged_count: 1, sessions: [{ conversation_id: "s-ret", status: "RUNNING", is_running: true, is_retired: true, last_updated_ts: nowSec - 30 }] }], queue: { tickets: [] } };
V9.state.bundle = { project_hierarchy: { top_projects: [], other_projects: [], idle_projects: [] } };
V9.ProjectsModal.renderProjectRows("");
const modalPill = elems.v9ProjectsList.querySelector('[data-proj-pick="p-staged"]').querySelector(".v9-proj-status-pill");
const sb = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
sb.project_scope = { project_id: "p-staged", project_name: "Staged Repo", active_sessions_count: 3, total_sessions: 3 };
sb.project_sessions_series = { sessions: [
  { conversation_id: "s-ret", short_id: "aaaa1111", title: "Retired", status: "RUNNING", is_running: true, is_retired: true, last_updated_ts: nowSec - 30, window_steps: 10 },
  { conversation_id: "s-stale", short_id: "bbbb2222", title: "Stale", status: "RUNNING", is_running: true, last_updated_ts: nowSec - 3600, window_steps: 8 },
  { conversation_id: "s-live", short_id: "cccc3333", title: "Live", status: "RUNNING", is_running: true, last_updated_ts: nowSec - 30, window_steps: 12 },
], labels: {} };
V9.ProjectView.renderProjectSessionsCard(sb, {});
const rowBadges = ["s-ret", "s-stale", "s-live"].map((id) => { const t = elems.v9ProjTableWrap.querySelector(`tr[data-sess-row="${id}"]`).querySelector(".v9-status-tag"); return { id, text: t.textContent, tone: t.getAttribute("data-tone") }; });
console.log(JSON.stringify({ checks, modalStatus: modalPill.textContent, modalDataStatus: modalPill.getAttribute("data-status"), rowBadges }));
""")
    assert res["checks"] == {"retired": False, "stale": False, "staleJob": True, "live": True}
    assert res["modalStatus"] == "STAGED" and res["modalDataStatus"] == "staged"
    assert res["rowBadges"] == [{"id": "s-ret", "text": "COMPLETED", "tone": "idle"}, {"id": "s-stale", "text": "IDLE", "tone": "idle"}, {"id": "s-live", "text": "RUNNING", "tone": "run"}]


def test_wave6_f2_f3_clip_words_handoffs_switch_dedup_and_css(tmp_path: Path) -> None:
    """Findings 2 & 3: _clip_words boundary, 2-row controls, switch pill, duplicate preview suppression, CSS rules."""
    long_wave = "Wave 6 Polish — Unified Cockpit Status Pills, Mobile Controls, ASCII Catalog " + ("and Verification " * 6)
    clipped = handoff_queue._clip_words(long_wave, 120)
    assert len(clipped) <= 120 and clipped.endswith("…") and "ASCII Catalo…" not in clipped
    assert clipped.removesuffix("…") in long_wave and handoff_queue._clip_words("short text", 120) == "short text"

    res = _run_v9_vm(tmp_path, "wave6_f2.js", [
        "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js", "v9_demo_adapter.js", "v9_handoff_drawer.js", "v9_handoffs_view.js",
    ], """
const dupTrunc = V9.HandoffsView.isDuplicatePreview("Wave 6 Polish — ASCII Catalo", "Wave 6 Polish — ASCII Catalog");
const dupExact = V9.HandoffsView.isDuplicatePreview("Exact Same Title!", "exact same title");
const distinct = V9.HandoffsView.isDuplicatePreview("Fixes mobile table wrap and drawer collapse.", "Wave 6 Polish");
V9.state.bundle = { project_hierarchy: { top_projects: [], other_projects: [], idle_projects: [] } };
V9.state.wsTree = { projects: [], queue: { tickets: [] } };
V9.state.notesData = { handoff_tickets: [
  { handoff_id: "h-dup", project_id: "p1", project_name: "Alpha", status: "STAGED", title: "Wave 6 — ASCII Catalog", summary: "Wave 6 — ASCII Catalo" },
  { handoff_id: "h-dist", project_id: "p1", project_name: "Alpha", status: "STAGED", title: "Wave 6 — UI Polish", summary: "Adds compact mobile billing headers and inspector." },
  { handoff_id: "h-done", project_id: "p1", project_name: "Alpha", status: "COMPLETED", title: "Done Ticket", summary: "Archived summary." },
] };
V9.HandoffsView.render(elems.v9HandoffsHost);
const switchPill = elems.v9HandoffsHost.querySelector(".v9-switch-pill"), chk = document.getElementById("v9HandoffsHistoryChk");
const readRowMeta = (r) => ({
  id: r.getAttribute("data-handoff-id"),
  statusTag: r.querySelector(".v9-ho-status-tag")?.textContent || "",
  route: r.querySelector(".v9-ws-notes-route")?.textContent || "",
});
const beforeRows = elems.v9HandoffsHost.querySelectorAll(".v9-ho-row"), beforeCards = beforeRows.length;
const beforeLegacyCards = elems.v9HandoffsHost.querySelectorAll(".v9-handoff-card").length, beforeMeta = beforeRows.map(readRowMeta);
chk.checked = true; chk.dispatchEvent({ type: "change", target: chk });
const afterRows = elems.v9HandoffsHost.querySelectorAll(".v9-ho-row");
console.log(JSON.stringify({
  dupTrunc, dupExact, distinct, hasTopRow: Boolean(elems.v9HandoffsHost.querySelector(".v9-handoffs-top-row")), hasCtrlRow: Boolean(elems.v9HandoffsHost.querySelector(".v9-handoffs-controls-row")),
  switchRole: chk.getAttribute("role"), inSwitchPill: Boolean(switchPill && switchPill.querySelector("#v9HandoffsHistoryChk")),
  beforeCards, afterCards: afterRows.length, beforeLegacyCards, afterLegacyCards: elems.v9HandoffsHost.querySelectorAll(".v9-handoff-card").length,
  beforeMeta, afterMeta: afterRows.map(readRowMeta), ariaCheckedAfter: document.getElementById("v9HandoffsHistoryChk").getAttribute("aria-checked"),
}));
""")
    assert res["dupTrunc"] is True and res["dupExact"] is True and res["distinct"] is False
    assert res["hasTopRow"] and res["hasCtrlRow"] and res["inSwitchPill"] and res["switchRole"] == "switch" and res["ariaCheckedAfter"] == "true"
    assert res["beforeCards"] == 2 and res["afterCards"] == 3 and res["beforeLegacyCards"] == 0 and res["afterLegacyCards"] == 0
    assert res["beforeMeta"] == [
        {"id": "h-dup", "statusTag": "STAGED", "route": "Alpha · h-dup"},
        {"id": "h-dist", "statusTag": "STAGED", "route": "Alpha · h-dist"},
    ]
    assert res["afterMeta"] == [
        {"id": "h-dup", "statusTag": "STAGED", "route": "Alpha · h-dup"},
        {"id": "h-dist", "statusTag": "STAGED", "route": "Alpha · h-dist"},
        {"id": "h-done", "statusTag": "COMPLETED", "route": "Alpha · h-done"},
    ]

    cockpit_css = (V9_DIR / "v9_cockpit.css").read_text(encoding="utf-8")
    assert "144px" not in cockpit_css and re.search(r"#v9Row2Right\s+\.v9-context-quiet-pill\s*\{[^}]*max-inline-size:\s*100%", cockpit_css)
    assert re.search(r'\.v9-proj-status-pill\[data-status="staged"\]\s*\{[^}]*--accent-primary', cockpit_css)
    notes_css = (V9_DIR / "v9_workspace_notes.css").read_text(encoding="utf-8")
    assert all(sel in notes_css for sel in (".v9-switch-pill", ".v9-handoffs-top-row", ".v9-handoffs-controls-row"))


def test_wave6_f4_hotspot_inspector_and_mobile_billing(tmp_path: Path) -> None:
    """Finding 4: streamlined efficiency card, V9.openSessionInspector panel, clean workspace_mcps KPI tile, mobile billing."""
    res = _run_v9_vm(tmp_path, "wave6_f4.js", [
        "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
        "v9_demo_adapter.js", "v9_table_sort.js", "v9_spark_bars.js", "v9_project_view.js", "v9_efficiency_card.js",
        "v9_billing_math.js", "v9_billing.js", "v9_billing_client.js",
    ], """
const b = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
b.project_scope = { project_id: "p-insp", project_name: "Inspector Repo", active_sessions_count: 1, total_sessions: 1, handoffs_staged: 2, handoffs_active: 1, completed_count: 4 };
b.project_sessions_series = { sessions: [{ conversation_id: "sess-insp-001", short_id: "1234abcd", title: "Hotspot Session", status: "COMPLETED", window_steps: 42, window_tokens: 12000 }], labels: {} };
b.api_digest = Object.assign({}, b.api_digest || {}, { hotspots: [{ project_id: "p-insp", project_name: "Inspector Repo", session_id: "sess-insp-001", session_short_id: "1234abcd", module_label: "web/v9/v9_billing.js", edit_count: 9, failed_steps: 2 }] });
V9.state.soloProject = "p-insp"; V9.state.cockpitView = "analytics"; V9.state.bundle = b;
let inspectEvents = 0; ctx.window.addEventListener("v9:inspect-session", () => { inspectEvents += 1; });
V9.EfficiencyCard.render(b);
const removedEff = {
  strip: Boolean(elems.v9EfficiencyCard.querySelector("#v9EfficiencyHotspotsStrip")),
  inspectBtn: Boolean(elems.v9EfficiencyCard.querySelector(".v9-eff-inspect-btn")),
  modBtn: Boolean(elems.v9EfficiencyCard.querySelector(".v9-eff-mod-btn")),
  insightsBtn: Boolean(elems.v9EfficiencyCard.querySelector("#v9EfficiencyInsightsBtn")),
};
const inspOpened = V9.openSessionInspector("p-insp", "sess-insp-001", { module: "web/v9/v9_billing.js", edits: 9, failed: 2 });
const panel = document.getElementById("v9SessionInspectorPanel"), openHidden = !panel || panel.hidden || panel.classList.contains("hidden");
const panelHtml = panel ? (panel.querySelector(".v9-sess-insp-module")?.textContent || "") + " | " + (panel.querySelector(".v9-sess-insp-stat")?.textContent || "") : "";
const btnTexts = panel ? panel.querySelectorAll("button").map((btn) => btn.textContent) : [];
panel?.querySelector("[data-insp-close]")?.click(); const closedHidden = Boolean(panel && panel.hidden && panel.classList.contains("hidden"));
const kpiRendered = V9.ProjectView.renderProjectKpis(b);
const mcpTile = elems.v9KpiGrid.querySelector('[data-tile="workspace_mcps"]');
const mcpTileText = mcpTile ? mcpTile.textContent : "";
V9.Billing.renderBillingCard(b);
b.project_billing = { session_cost_ledger: [{ short_id: "1234abcd", title: "Hotspot Session", steps: 42, tokens: 12000, direct_api_usd: 0.12, api_retail_value_usd: 1.45, relative_age: "1m ago" }], model_rate_card: [] };
V9.BillingClient.render(b, {});
console.log(JSON.stringify({ inspectEvents, removedEff, inspOpened, openHidden, panelHtml, btnTexts, closedHidden, kpiRendered, hasMcpTile: Boolean(mcpTile), mcpTileText, billHtml: elems.v9BillingBody.innerHTML, ledgerHtml: elems.v9ClientBillingHost.innerHTML }));
""")
    assert not any(res["removedEff"].values()), f"Removed efficiency elements still present: {res['removedEff']}"
    assert res["inspectEvents"] >= 1 and res["inspOpened"] is True and res["openHidden"] is False and res["closedHidden"] is True
    assert "web/v9/v9_billing.js" in res["panelHtml"] and "9 edits" in res["panelHtml"]
    assert all(lbl in res["btnTexts"] for lbl in ("Open Docs", "Copy ID", "Close"))
    assert res["kpiRendered"] is True and res["hasMcpTile"] is True
    assert not re.search(r"\b(?:staged|active|done)\b", res["mcpTileText"], re.I), f"Unexpected handoff counts in workspace_mcps tile: {res['mcpTileText']}"
    assert all(h in res["billHtml"] for h in ('data-v9-table="billing_tiers"', "Plan Tier &amp; Quota Load", "Base Monthly Plan", "+ Top-Up Credits Needed", "+ Overflow API Needed", "Est Monthly Cost for Your Workload"))
    assert "v9-show-narrow" not in res["billHtml"] and "v9-hide-narrow" not in res["billHtml"]
    assert "v9-ledger-mobile-meta" in res["ledgerHtml"]


def test_wave6_f5_f6_about_changelog_humanize_and_demo_aliasing() -> None:
    """Findings 5 & 6: HTML parity, ProfileDrawer close SVG, clean CHANGELOG, humanize_telemetry_identifiers, 8-hex aliasing."""
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert v9_html == (WEB_DIR / "index.html").read_text(encoding="utf-8")
    m_btn = re.search(r'<button[^>]*id="v9ProfileDrawerCloseBtn"[^>]*>(.*?)</button>', v9_html, re.S)
    assert m_btn is not None and "<svg" in m_btn.group(1) and "<span>Close</span>" in m_btn.group(1)

    assert len((REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()) <= 450
    notes_520 = release_poller.extract_changelog_notes(REPO_ROOT, version="5.2.0", max_len=4000)
    assert "## [5.2.0]" in notes_520 and not re.search(r"\{[^{}]*,[^{}]*\}", notes_520)
    notes_521 = release_poller.extract_changelog_notes(REPO_ROOT, version="5.2.1", max_len=4000)
    assert "## [5.2.1]" in notes_521 and not re.search(r"\{[^{}]*,[^{}]*\}", notes_521)

    sample = "unused_mcps, active_run_errors, timeout_stream_drop, provider_overload_5xx, startup_probes, failed_tool_steps in v9_analytics.js and src/agy_nexus/digest_llm.py with nxl_secret_token_1234567890"
    humanized = digest_evidence.humanize_telemetry_identifiers(sample)
    assert all(tok not in humanized for tok in ("unused_mcps", "active_run_errors", "timeout_stream_drop", "provider_overload_5xx", "startup_probes", "failed_tool_steps", "nxl_secret_token_1234567890"))
    assert all(tok in humanized for tok in ("unused MCPs", "active-run errors", "stream drops", "provider overload 5xx", "startup probes", "failed tool steps", "v9_analytics.js", "src/agy_nexus/digest_llm.py", "[REDACTED_LEASE_TOKEN]"))

    dp = exporter.ShowcaseDepersonalizer()
    raw_sid, raw_pid = "12345678-1111-4222-8333-abcdefabcdef", "99998888-aaaa-4bbb-8ccc-111122223333"
    raw_ad = {
        "project_id": raw_pid,
        "hotspots": [{"project_id": raw_pid, "project_name": "secret-proj", "session_id": raw_sid, "session_short_id": "12345678", "module_label": "src/app.py", "edit_count": 5}],
        "rework_takeaway": "Session #12345678 churned src/app.py across unused_mcps.", "error_takeaway": "Session 12345678 hit timeout_stream_drop during active_run_errors.",
        "mcp_takeaway": "Review unused_mcps in session 12345678.", "project_insights": {raw_pid: {"summary": "Session #12345678 showed failed_tool_steps."}},
        "error_probe_split": {"active_samples": [{"project_id": raw_pid, "session_id": raw_sid, "session_short_id": "12345678", "detail": "Timeout in #12345678"}]},
    }
    scrubbed_ad = scrub.depersonalize_api_digest(raw_ad, dp, exporter._alias_mcp_server, exporter._scrub_dyn_ws, scrub_val_fn=exporter._scrub_demo_val)
    alias8 = scrubbed_ad["hotspots"][0]["session_short_id"]
    assert alias8 != "12345678" and len(alias8) == 8
    for txt in (scrubbed_ad["rework_takeaway"], scrubbed_ad["error_takeaway"], scrubbed_ad["mcp_takeaway"], scrubbed_ad["project_insights"][dp.uuid_alias(raw_pid)]["summary"], scrubbed_ad["error_probe_split"]["active_samples"][0]["detail"]):
        assert "12345678" not in txt and alias8 in txt
    assert scrubbed_ad["error_probe_split"]["active_samples"][0]["session_short_id"] == alias8

    scrubbed_es = scrub.depersonalize_error_summary_probes(
        {"active_run_errors": {"samples": [{"project_id": raw_pid, "conv_id": raw_sid, "session_short_id": "12345678", "detail": "Error in 12345678"}]}},
        dp, exporter._scrub_dyn_ws,
    )
    probe = scrubbed_es["active_run_errors"]["samples"][0]
    assert probe["session_short_id"] == alias8 and "12345678" not in probe["detail"] and alias8 in probe["detail"]


def test_wave6_addendum_wire_drawer_errors_card_and_line_budgets(tmp_path: Path) -> None:
    """Wave 6 Addendum: #v9WireCallsDrawer, Show All N toggle, ErrorsCard 4-cell strip, zero snake_case, <=500L caps."""
    res = _run_v9_vm(tmp_path, "wave6_addendum.js", [
        "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
        "v9_demo_adapter.js", "v9_wire_card.js", "v9_analytics.js", "v9_errors_card.js",
    ], """
const bEmpty = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
bEmpty.wire_telemetry = { total_recorded_calls: 0, avg_kb: 0, max_kb: 0, budget_compliance_pct: 100, recent_calls: [], protocol_handshakes: { mcp_servers: [
  { server: "srv-a", scope: "global", tool_count: 4, schema_kb: 12.1, unused: true }, { server: "srv-b", scope: "global", tool_count: 6, schema_kb: 18.4, unused: true },
  { server: "srv-c", scope: "global", tool_count: 2, schema_kb: 8.2, unused: true }, { server: "srv-d", scope: "global", tool_count: 3, schema_kb: 5.1, unused: true },
] } };
V9.Analytics.renderWireSection(bEmpty);
const emptyDrawer = { hidden: elems.v9WireCallsDrawer.hidden, hasHiddenCls: elems.v9WireCallsDrawer.classList.contains("hidden"), display: elems.v9WireCallsDrawer.style.display || "", hostHtml: elems.v9WireCallsHost.innerHTML };
const collapsedTbody = elems.v9WireClientHost.querySelector("tbody");
const collapsedRows = collapsedTbody ? collapsedTbody.querySelectorAll("tr").length : 0;
const collapsedWireText = elems.v9WireClientHost.textContent || "";
const showAllBtn = elems.v9WireClientHost.querySelector("#v9WireShowAllBtn");
const showAllBtnTxt = showAllBtn ? showAllBtn.textContent : "";
const showAllAriaExpanded = showAllBtn ? showAllBtn.getAttribute("aria-expanded") : null;
const showAllAriaControls = showAllBtn ? showAllBtn.getAttribute("aria-controls") : null;
showAllBtn.click();
const expandedWrap = elems.v9WireClientHost.querySelector("#v9WireServersWrap");
const expandedColHeaders = expandedWrap ? expandedWrap.querySelectorAll("th").map((th) => th.textContent) : [];
const expandedTbody = expandedWrap ? expandedWrap.querySelector("tbody") : null;
const expandedTrs = expandedTbody ? expandedTbody.querySelectorAll("tr") : [];
const expandedRows = expandedTrs.length;
const expandedOrder = expandedTrs.map((tr) => { const tds = tr.querySelectorAll("td"); return [tds[0]?.textContent || "", tds[3]?.textContent || ""]; });
const wireClientHtml = elems.v9WireClientHost.innerHTML, wireClientText = elems.v9WireClientHost.textContent || "";
const bCalls = Object.assign({}, bEmpty, { wire_telemetry: Object.assign({}, bEmpty.wire_telemetry, { total_recorded_calls: 2, recent_calls: [{ ts: "2026-12-07T12:00:00Z", server: "srv-a", tool: "polyglot_search", product: "antigravity_ide", kb: 1.5, duration_ms: 42 }, { ts: "2026-12-07T12:00:01Z", server: "srv-a", tool: "[rpc:prompts/list]", product: "antigravity_ide", kb: 0.4, duration_ms: 5 }] }) });
V9.Analytics.renderWireSection(bCalls);
const populatedDrawer = { hidden: elems.v9WireCallsDrawer.hidden, hasHiddenCls: elems.v9WireCallsDrawer.classList.contains("hidden"), display: elems.v9WireCallsDrawer.style.display || "", colHeaders: elems.v9WireCallsHost.querySelectorAll("th").map((th) => th.querySelector("span")?.textContent || th.textContent), rowCount: elems.v9WireCallsHost.querySelector("tbody").querySelectorAll("tr").length };
const drawerTools = elems.v9WireCallsHost.querySelector("tbody").querySelectorAll("tr").map((tr) => tr.querySelector(".v9-wire-subtool-name")?.textContent || tr.querySelectorAll("td")[0]?.textContent || "");
const drawerHtml = elems.v9WireCallsHost.innerHTML;
const bErr = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
bErr.error_summary = {
  total_errors: 3, total_calls: 100, success_rate_pct: 97.0, active_run_errors: { count: 2 }, startup_probes: { count: 4 },
  stream_drops: { total: 1, by_hop: [{ label: "timeout_stream_drop", count: 1 }] }, canceled_interrupted: { total: 1 },
  by_category: [{ key: "timeout_stream_drop", count: 1, pct_of_calls: 1.0, sources: ["agy_launcher"], top_models: [{ label: "provider_overload_5xx", count: 1 }] }, { key: "auth_budget_offline", count: 2, pct_of_calls: 2.0, sources: ["local_probe"], top_models: [] }],
};
V9.ErrorsCard.render(bErr);
console.log(JSON.stringify({
  emptyDrawer, collapsedRows, collapsedWireText, showAllBtnTxt, showAllAriaExpanded, showAllAriaControls,
  expandedRows, expandedColHeaders, expandedOrder, wireClientHtml, wireClientText, populatedDrawer, drawerTools, drawerHtml,
  kpiCount: elems.v9ErrorsCard.querySelectorAll(".v9-err-kpi").length, hasSummaryStrip: Boolean(elems.v9ErrorsCard.querySelector(".v9-err-summary-strip")),
  startupTagText: elems.v9ErrorsCard.querySelector(".v9-err-startup-tag")?.textContent || "",
  insightHidden: elems.v9ErrorInsight.classList.contains("hidden") && elems.v9ErrorInsight.innerHTML === "",
  errText: elems.v9ErrorsCard.textContent, errHtml: elems.v9ErrorsCard.innerHTML,
}));
""")
    assert res["emptyDrawer"] == {"hidden": True, "hasHiddenCls": True, "display": "none", "hostHtml": ""}
    assert "Configured IDE MCP Servers" in res["collapsedWireText"] and res["collapsedRows"] == 0
    assert res["showAllBtnTxt"] == "Show All 4" and res["showAllAriaExpanded"] == "false" and res["showAllAriaControls"] == "v9WireServersWrap"
    assert res["expandedRows"] == 4 and res["expandedColHeaders"] == ["Server", "Scope", "Tools", "Schema KB"]
    assert [row[0] for row in res["expandedOrder"]] == ["srv-b", "srv-a", "srv-c", "srv-d"]
    assert ["18.4" in res["expandedOrder"][0][1], "12.1" in res["expandedOrder"][1][1], "8.2" in res["expandedOrder"][2][1], "5.1" in res["expandedOrder"][3][1]] == [True, True, True, True]
    assert "Unused in Window" not in res["wireClientText"] and "Window Calls" not in res["wireClientText"]
    assert "v9-adj-pill" not in res["wireClientHtml"] and "unused_mcps" not in res["wireClientHtml"]
    assert res["populatedDrawer"] == {"hidden": False, "hasHiddenCls": False, "display": "", "colHeaders": ["Sub-Tool", "Share %", "Calls", "P50 / P95 ms", "P50 / P95 KB", "Gemini <20 KB"], "rowCount": 1}
    assert res["drawerTools"] == ["polyglot_search"] and "[rpc:prompts/list]" not in res["drawerHtml"] and 'data-v9-table="top_mcp_subtools"' in res["drawerHtml"]
    assert res["hasSummaryStrip"] and res["kpiCount"] == 4 and res["startupTagText"] == "Startup probes" and res["insightHidden"]
    assert not _SNAKE_UI_RE.search(res["errText"]) and not _SNAKE_UI_RE.search(res["errHtml"])

    for fp in [
        REPO_ROOT / "src/agy_nexus/sessions.py", REPO_ROOT / "src/agy_nexus/session_tree.py", REPO_ROOT / "src/agy_nexus/stats_series.py",
        REPO_ROOT / "src/agy_nexus/project_stats.py", REPO_ROOT / "src/agy_nexus/lease_policy.py", REPO_ROOT / "src/agy_nexus/handoff_queue.py",
        REPO_ROOT / "src/agy_nexus/digest_evidence.py", REPO_ROOT / "src/agy_nexus/pool_cost_series.py", REPO_ROOT / "scripts/showcase_digest_scrub.py",
        V9_DIR / "v9_projects_modal.js", V9_DIR / "v9_project_view.js", V9_DIR / "v9_handoffs_view.js", V9_DIR / "v9_efficiency_card.js",
        V9_DIR / "v9_billing.js", V9_DIR / "v9_billing_client.js", V9_DIR / "v9_billing_pool_chart.js", V9_DIR / "v9_analytics.js", V9_DIR / "v9_errors_card.js",
        V9_DIR / "v9_workspace_notes.css", V9_DIR / "v9_cockpit.css",
    ]:
        assert len(fp.read_text(encoding="utf-8").splitlines()) <= 500, f"{fp} exceeds 500 lines"
