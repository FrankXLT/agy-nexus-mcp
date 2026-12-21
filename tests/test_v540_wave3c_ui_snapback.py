#!/usr/bin/env python3
"""tests/test_v540_wave3c_ui_snapback.py — v5.4.0 Wave 3C UI Snap-Back & Drawer Regression Suite."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
V9_DIR = REPO_ROOT / "web" / "v9"

_WAVE3C_NODE_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, clipWrites = [];
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchPart(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const tokens = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!tokens || tokens.join("") !== part) return false;
  return tokens.every((tok) => {
    if (tok.startsWith("#")) return n.id === tok.slice(1);
    if (tok.startsWith(".")) return n.classList.contains(tok.slice(1));
    if (tok.startsWith("[")) {
      const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok);
      return m ? (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : (m[1] === "open" ? Boolean(n.open || n.getAttribute("open") !== null) : (m[1] === "hidden" ? Boolean(n.hidden || n.getAttribute("hidden") !== null) : (m[1] === "inert" ? Boolean(n.inert || n.getAttribute("inert") !== null) : n.getAttribute(m[1]) !== null)))) : false;
    }
    return n.tagName === tok.toUpperCase();
  });
}
const matchesSel = (n, s) => splitSel(s).some((p) => matchPart(n, p));
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { gap: "", setProperty(k, v) { styleObj[k] = String(v); }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get isConnected() { let c = this; while (c) { if (c === body || c === docEl) return true; c = c.parentElement; } return false; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, inert: false, disabled: false, selected: false, clientWidth: 480, _text: "", _html: "",
    get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); this.children = []; },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); },
    set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: {
      add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)),
      contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))),
    },
    setAttribute(k, v) {
      const s = String(v); attrs[k] = s;
      if (k === "id") { node.id = s; elems[s] = node; } if (k === "class") node.className = s;
      if (k === "open") node.open = true; if (k === "hidden") node.hidden = true; if (k === "inert") node.inert = true; if (k === "disabled") node.disabled = true; if (k === "value") node.value = s;
    },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k === "open" ? Boolean(node.open || "open" in attrs) : (k === "hidden" ? Boolean(node.hidden || "hidden" in attrs) : (k === "inert" ? Boolean(node.inert || "inert" in attrs) : k in attrs)); },
    removeAttribute(k) { delete attrs[k]; if (k === "open") node.open = false; if (k === "hidden") node.hidden = false; if (k === "inert") node.inert = false; if (k === "disabled") node.disabled = false; },
    appendChild(c) { if (!c) return c; if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); if (node.id && elems[node.id] === node) delete elems[node.id]; },
    replaceChildren(...a) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) {
      let stop = false, cur = node;
      const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {});
      while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; }
    },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; }, blur() { if (document.activeElement === node) document.activeElement = body; }, scrollIntoView() {},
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
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { const o = Object.assign({ target: document.activeElement || body, preventDefault() {}, stopPropagation() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, Error,
  HTMLDialogElement: { prototype: {} },
  Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; },
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async (t) => { clipWrites.push(String(t)); return true; } } },
  innerWidth: 1440, innerHeight: 900,
  location: { search: "?demo=1", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
seed("div", "v9RelaysHost"); seed("div", "v9HandoffsHost"); seed("div", "v9GitHost"); seed("div", "v9GitInspHost"); seed("div", "v9KpiGrid");
const spb = seed("div", "v9ScopedPacerBar", body, "v9-scoped-pacer-bar v9-card hidden");
seed("div", "v9ScopedPacerHost", spb); seed("button", "v9ScopedPacerToggleBtn", spb); seed("section", "v9LiveQuotaCard", body, "v9-card");
"""

VM_SCRIPTS = (
    "v9_ui_shared.js", "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
    "v9_demo_git.js", "v9_demo_adapter.js", "v9_projects_modal.js", "v9_pool_popover.js", "v9_cockpit_nav.js", "v9_table_sort.js", "v9_spark_bars.js",
    "v9_caliper_bars.js", "v9_pacer_math.js", "v9_burndown.js", "v9_quota_cards.js", "v9_live_quota.js", "v9_project_view.js",
    "v9_relay_drawer.js", "v9_workspace_notes.js", "v9_handoffs_view.js", "v9_git_data.js", "v9_git_graph.js", "v9_git_inspector.js", "v9_git_rail.js", "v9_git_view.js",
)


def _run_wave3c_vm(tmp_path: Path, name: str, body: str) -> dict[str, Any]:
    """Execute a Node VM probe against Wave 3C modules and return parsed JSON."""
    load_paths = [str(REPO_ROOT / "web" / "demo_snapshot.js"), *[str(V9_DIR / f) for f in VM_SCRIPTS]]
    probe_js = (
        _WAVE3C_NODE_HARNESS
        + f"\n{json.dumps(load_paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9;\n"
        + "(async () => {\n" + body + "\n})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });\n"
    )
    probe = tmp_path / (name if name.endswith(".cjs") else f"{name}.cjs")
    probe.write_text(probe_js, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_v540_wave3c_scoped_git_kpi_and_timeline_drawer(tmp_path: Path) -> None:
    """Verify Wave 3C Scoped Git 4-col KPI band, inline header actions, and flattened Timeline drawer rows."""
    body = r"""
const inspHost = document.getElementById("v9GitInspHost");
const model = {
  repo_id: "agy-nexus-mcp", head_branch: "develop", rollover_seam_steps: 700,
  status: { worktree_id: "wt_dev", staged: [{ path: "src/app.py", status: "modified", added: 12, deleted: 3 }], modified: [], untracked: [], conflicted: [] },
};
const branchObj = {
  name: "develop", session_count: 3, commit_count: 14, steps: 980, tokens: 1250000, dominant_model: "carbon", authored_added: 410, authored_deleted: 95,
  sessions: [{ conversation_id: "sid-abc12345" }],
};
const selLinked = {
  kind: "uncommitted", id: "wt_tip:wt_dev", branch_name: "develop", branch: branchObj,
  node: {
    node_id: "wt_tip:wt_dev", is_working_tip: true, is_dirty: true, branch: "develop",
    attribution: {
      conversation_id: "sid-abc12345", wave_label: "Wave 3C",
      effort: {
        steps: 315, tool_calls: 28, tokens: 42000, authored_added: 54, authored_deleted: 11,
        dominant_model: "neon", context_budget: { rollover_seam_steps: 700, pct: 45 },
        quota_pool_split: { google_pct: 60, partner_pct: 25, hosted_pct: 15 },
      },
    },
  },
};
const repoSel = document.createElement("select");
repoSel.className = "v9-git-select";
V9.GitInspector.renderInspector(inspHost, { model, selection: selLinked, diffScope: "staged", repoSelectEl: repoSel, onOpenDocs: () => {} });
const readTiles = (root) => {
  const g = root.querySelector("#v9GitKpiGrid");
  const get = (t) => {
    const el = g?.querySelector(`[data-tile="${t}"]`);
    return { label: el?.querySelector(".va-kpi-gauge-label")?.textContent || "", pill: el?.querySelector(".v9-kpi-head-pill")?.textContent || "", val: el?.querySelector(".va-kpi-gauge-val")?.textContent || "", sub: el?.querySelector(".v9-kpi-foot")?.textContent || "", state: el?.getAttribute("data-state") || "" };
  };
  return { hasGrid: Boolean(g && g.classList.contains("v9-git-kpi-grid")), count: g ? g.children.length : 0, effort: get("session_effort"), tokens: get("session_tokens"), activity: get("branch_activity"), volume: get("branch_volume") };
};
const kpiGridEl = inspHost.querySelector("#v9GitKpiGrid");
const metricsToggleCnt = inspHost.querySelectorAll(".v9-git-metrics-toggle").length;
const kpiVisibleInit = Boolean(kpiGridEl && !kpiGridEl.hidden && !kpiGridEl.classList.contains("hidden"));
const linkedTiles = readTiles(inspHost);
const topRow = inspHost.querySelector(".v9-git-insp-top-row");
const actionsRow = topRow?.querySelector(".v9-git-actions-row");
const actionBtnLabels = actionsRow ? actionsRow.querySelectorAll("button.v9-git-action-btn").map((b) => b.textContent) : [];
const inlineHeaderOk = Boolean(topRow?.querySelector(".v9-git-status-badge")) && Boolean(topRow?.querySelector(".v9-git-insp-title")) && inspHost.querySelectorAll(".v9-git-pill.is-wave").length === 0 && Boolean(actionsRow?.querySelector("select.v9-git-select")) && Boolean(actionsRow?.querySelector("[data-git-copy-sid]")) && Boolean(actionsRow?.querySelector("[data-git-open-docs]")) && Boolean(actionsRow?.querySelector("[data-git-toggle-timeline]"));

V9.GitInspector.renderInspector(inspHost, {
  model: { rollover_seam_steps: 700, status: {} },
  selection: { kind: "commit", id: "deadbeef", branch_name: "main", branch: { name: "main", session_count: 0, commit_count: 1, steps: 0, tokens: 0 }, node: { sha: "deadbeef", short_sha: "deadbeef", subject: "Unlinked commit" } },
  diffScope: "commit",
});
const unlinkedTiles = readTiles(inspHost);

const railHost = document.createElement("div"), drawerHost = document.createElement("div"), mobHost = document.createElement("div");
document.body.append(railHost, drawerHost, mobHost);
const now = Date.now();
const railModel = {
  repo_id: "agy-nexus-mcp", default_branch: "main", head_branch: "develop",
  branches: [{ name: "main", lane: 0 }, { name: "develop", lane: 1, worktree_id: "wt_dev" }],
  worktrees: [{ worktree_id: "wt_dev", branch: "develop", dirty_count: 3 }, { worktree_id: "wt_clean", branch: "main", dirty_count: 0 }],
  uncommitted_nodes: [
    { node_id: "wt_tip:wt_dev", worktree_id: "wt_dev", branch: "develop", lane: 1, is_working_tip: true, dirty_files_total: 3, subject: "Active dirty tip", session_id: "sid-11112222", author_name: "Maya Lin", authored_at: new Date(now - 60000).toISOString() },
    { node_id: "wt_tip:wt_clean", worktree_id: "wt_clean", branch: "main", lane: 0, is_working_tip: true, dirty_files_total: 0, subject: "Clean working tip", author_name: "Devon Park", authored_at: new Date(now - 120000).toISOString() },
  ],
  commits: [
    { sha: "c1000001", branch: "develop", lane: 1, subject: "Normal commit", wave_label: "Wave 3C", session_id: "sid-33334444", author_name: "Maya Lin", authored_at: new Date(now - 300000).toISOString(), parents: [] },
  ],
};
let railDrawerOpen = false;
const renderRail = (openState) => {
  railDrawerOpen = Boolean(openState);
  V9.GitRail.renderRailAndDrawer({ railHost, drawerHost, mobileTriggerHost: mobHost }, {
    model: railModel,
    open: railDrawerOpen,
    onToggleDrawer: (next) => renderRail(next === undefined ? !railDrawerOpen : Boolean(next)),
  });
};
renderRail(false);
const railHeaderBtn = railHost.querySelector(".v9-git-rail-header-btn");
const railHeaderBtnPresent = Boolean(railHeaderBtn);
const drawerClosedInitially = drawerHost.querySelector(".v9-git-drawer")?.getAttribute("data-open") === "false";
railHeaderBtn.click();
const drawerOpenedByRailBtn = drawerHost.querySelector(".v9-git-drawer")?.getAttribute("data-open") === "true";
const rows = drawerHost.querySelectorAll(".v9-git-commit-row");
const rowSummary = rows.map((r) => {
  const meta = r.querySelector(".v9-git-commit-meta");
  return {
    id: r.getAttribute("data-node-id"),
    badPills: r.querySelectorAll(".v9-git-pill.is-wave, .v9-git-pill.is-author, .v9-git-pill.is-clean").length,
    hasMiddot: Boolean(meta && meta.children.some((c) => c.nodeType === 3 && c.textContent.includes("\u00b7"))),
    dirtyText: r.querySelector(".v9-git-commit-dirty")?.textContent || "",
  };
});
V9.GitRail.destroy();
console.log(JSON.stringify({ kpiVisibleInit, metricsToggleCnt, railHeaderBtnPresent, drawerClosedInitially, drawerOpenedByRailBtn, linkedTiles, actionBtnLabels, inlineHeaderOk, unlinkedTiles, rowSummary }));
"""
    out = _run_wave3c_vm(tmp_path, "wave3c_git_probe.cjs", body)
    lt = out["linkedTiles"]
    assert out["kpiVisibleInit"] is True and out["metricsToggleCnt"] == 0
    assert out["railHeaderBtnPresent"] is True and out["drawerClosedInitially"] is True and out["drawerOpenedByRailBtn"] is True
    assert lt["hasGrid"] and lt["count"] == 4 and out["inlineHeaderOk"]
    assert out["actionBtnLabels"] == ["Copy ID", "Docs", "Timeline (0)"]
    assert lt["effort"]["label"] == "Session Effort" and lt["effort"]["pill"] == "Context 45%" and lt["effort"]["val"] == "315 steps"
    assert lt["tokens"]["label"] == "Session Tokens" and lt["tokens"]["pill"] == "Neon 4" and lt["tokens"]["val"] == "42K"
    assert lt["tokens"]["sub"] == "Gemini 60% \u00b7 Partner 25% \u00b7 API 15%"
    assert lt["activity"]["label"] == "Branch Activity" and lt["activity"]["pill"] == "develop" and lt["activity"]["val"] == "3 sess \u00b7 14 commits"
    assert lt["volume"]["label"] == "Branch Volume" and lt["volume"]["val"] == "1.3M" and lt["volume"]["sub"] == "+410 and -95 total lines"
    ut = out["unlinkedTiles"]
    assert ut["effort"]["pill"] == "Unlinked" and ut["effort"]["val"] == "0 steps" and ut["effort"]["state"] == "idle"
    rs = {r["id"]: r for r in out["rowSummary"]}
    assert all(r["badPills"] == 0 and r["hasMiddot"] for r in out["rowSummary"])
    assert rs["wt_tip:wt_dev"]["dirtyText"] == "3 uncommitted"
    assert rs["wt_tip:wt_clean"]["dirtyText"] == "" and rs["c1000001"]["dirtyText"] == ""


def test_v540_wave3c_relays_single_scope_and_inbox(tmp_path: Path) -> None:
    """Verify Wave 3C Relays single top-bar scope, removed status strip, dense list, and copy actions."""
    body = r"""
V9.state.demoMode = true; V9.state.soloProject = "alpha";
const relaysHost = document.getElementById("v9RelaysHost");
const statuses = [
  { project_id: "alpha", project_name: "Alpha", working_on_now: "Wave 3C", up_next: "Verify tests", age: "5m ago" },
  { project_id: "beta", project_name: "Beta", working_on_now: "Idle", up_next: "None", age: "1h ago" },
];
const msgs = [
  { id: "r-1", kind: "relay", area: "ui", scope: "directed", target_project_ids: ["alpha"], target_tags: ["@alpha"], sender_tag: "@beta", summary: "First relay", my_status: "unseen", what_and_why: "First body.", technical_nugget: "const a = 1;", created_at: "2026-12-13T10:00:00Z",
    references: [{ commit: "abc1234", path: "web/v9/v9_relay_drawer.js", symbol: "open", symbol_stale: true }],
    receipt_details: { read: [{ project_id: "p1", project_name: "One" }], unseen: [{ project_id: "alpha", project_name: "Alpha" }] } },
  { id: "r-2", kind: "relay", scope: "all", sender_tag: "@gamma", summary: "Second relay", my_status: "unseen", what_and_why: "Second body.", created_at: "2026-12-13T09:00:00Z" },
];
ctx.innerWidth = 1200;
V9.WorkspaceNotes.render(relaysHost, { ok: true, project_statuses: statuses, messages: msgs, counts: { unread: 2 } });
const hasProjSelect = Boolean(relaysHost.querySelector("#v9WsNotesProjSelect"));
const titleText = relaysHost.querySelector(".v9-ws-notes-title")?.textContent || "";
const statusBoard = relaysHost.querySelector("details.v9-ws-notes-status-board");
const hasStatusBoard = statusBoard !== null;
const statusCardCount = relaysHost.querySelectorAll(".v9-ws-notes-status-card").length;
const rows = relaysHost.querySelectorAll(".v9-ws-notes-row"), mainEl = relaysHost.querySelector(".v9-ws-relays-main"), shellEl = relaysHost.querySelector(".v9-ws-relays-shell");
rows[0].click();
const drawer = document.getElementById("v9RelayDrawer"), scrim = relaysHost.querySelector(".v9-ws-relay-scrim");
const deskState = {
  open: V9.RelayDrawer.isOpen(), hasDrawerInShell: Boolean(drawer && shellEl.contains(drawer)), ariaModal: drawer?.getAttribute("aria-modal"),
  mainInert: Boolean(mainEl.inert || mainEl.hasAttribute("inert")), scrimHidden: Boolean(scrim?.hidden),
  row0Sel: rows[0].classList.contains("is-selected") && rows[0].getAttribute("aria-current") === "true",
  prevDisabled0: Boolean(drawer?.querySelector("[data-relay-prev]")?.disabled), nextDisabled0: Boolean(drawer?.querySelector("[data-relay-next]")?.disabled),
  secLabels: drawer ? drawer.querySelectorAll(".v9-ws-notes-sec-lbl").map((n) => n.textContent) : [],
  hasCopyTech: Boolean(drawer?.querySelector('[data-relay-action="copy-tech"]')), hasStaleRef: Boolean(drawer?.textContent?.includes("[STALE SYMBOL]")),
  receiptsOpen: Boolean(drawer?.querySelector("details.v9-ws-notes-receipts-disc")?.open),
};
drawer.querySelector('[data-relay-action="copy-tech"]').click();
drawer.querySelector('[data-relay-action="copy-note"]').click();
V9.WorkspaceNotes.reset();
console.log(JSON.stringify({ hasProjSelect, titleText, statusBoardNull: statusBoard === null, hasStatusBoard, statusCardCount, rowCount: rows.length, deskState, clipWrites }));
"""
    out = _run_wave3c_vm(tmp_path, "wave3c_relays_inbox_probe.cjs", body)
    assert out["hasProjSelect"] is False and out["titleText"] == "Alpha \u00b7 Relays"
    assert out["statusBoardNull"] is True and out["hasStatusBoard"] is False and out["statusCardCount"] == 0
    assert out["rowCount"] == 2
    ds = out["deskState"]
    assert ds["open"] is True and ds["hasDrawerInShell"] is True and ds["ariaModal"] == "false"
    assert ds["mainInert"] is False and ds["scrimHidden"] is True and ds["row0Sel"] is True
    assert ds["prevDisabled0"] is True and ds["nextDisabled0"] is False
    assert ds["secLabels"] == ["What & Why", "Technical Note", "References"]
    assert ds["hasCopyTech"] is True and ds["hasStaleRef"] is True and ds["receiptsOpen"] is False
    assert out["clipWrites"][0] == "const a = 1;" and "First relay" in out["clipWrites"][1]


def test_v540_wave3c_relays_drawer_navigation_and_a11y(tmp_path: Path) -> None:
    """Verify Wave 3C #v9RelayDrawer prev/next navigation, <820px inert sheet, Escape focus return, and mark-read/skip."""
    body = r"""
V9.state.demoMode = true; V9.state.soloProject = "alpha";
const relaysHost = document.getElementById("v9RelaysHost");
const msgs = [
  { id: "r-1", kind: "relay", scope: "directed", target_project_ids: ["alpha"], sender_tag: "@beta", summary: "First relay", my_status: "unseen", what_and_why: "First body.", created_at: "2026-12-13T10:00:00Z" },
  { id: "r-2", kind: "relay", scope: "all", sender_tag: "@gamma", summary: "Second relay", my_status: "unseen", what_and_why: "Second body.", created_at: "2026-12-13T09:00:00Z" },
];
ctx.innerWidth = 1200;
V9.WorkspaceNotes.render(relaysHost, { ok: true, project_statuses: [], messages: msgs, counts: { unread: 2 } });
const listEl = relaysHost.querySelector(".v9-ws-notes-list"), rows = relaysHost.querySelectorAll(".v9-ws-notes-row"), mainEl = relaysHost.querySelector(".v9-ws-relays-main");
rows[0].click();
const drawer = document.getElementById("v9RelayDrawer"), scrim = relaysHost.querySelector(".v9-ws-relay-scrim");
drawer.querySelector("[data-relay-next]").click();
const afterNext = {
  sameListNode: relaysHost.querySelector(".v9-ws-notes-list") === listEl,
  drawerTitle: drawer.querySelector("#v9RelayDrawerTitle")?.textContent || "",
  row0Sel: rows[0].classList.contains("is-selected") || rows[0].hasAttribute("aria-current"),
  row1Sel: rows[1].classList.contains("is-selected") && rows[1].getAttribute("aria-current") === "true",
  prevDisabled1: Boolean(drawer.querySelector("[data-relay-prev]")?.disabled),
  nextDisabled1: Boolean(drawer.querySelector("[data-relay-next]")?.disabled),
};
drawer.querySelector("[data-relay-prev]").click();
const backToFirstTitle = drawer.querySelector("#v9RelayDrawerTitle")?.textContent || "";
ctx.innerWidth = 390; ctx.dispatchEvent(new ctx.Event("resize"));
const mobState = { ariaModal: drawer.getAttribute("aria-modal"), mainInert: Boolean(mainEl.inert && mainEl.hasAttribute("inert")), scrimOpen: Boolean(!scrim.hidden && scrim.classList.contains("is-open")) };
document.dispatchEvent({ type: "keydown", key: "Escape" });
const afterEsc = {
  isOpen: V9.RelayDrawer.isOpen(), drawerHidden: Boolean(drawer.hidden), mainInert: Boolean(mainEl.inert || mainEl.hasAttribute("inert")),
  focusReturnedToRow0: document.activeElement === relaysHost.querySelector('.v9-ws-notes-row[data-note-id="r-1"]'),
};
relaysHost.querySelector('.v9-ws-notes-row[data-note-id="r-1"]').click();
drawer.querySelector('[data-relay-action="mark-read"]').click();
await Promise.resolve();
const afterMarkReadActions = drawer.querySelector(".v9-ws-relay-actions")?.querySelectorAll("[data-relay-action]").map((b) => b.textContent) || [];
drawer.querySelector('[data-relay-action="skip"]').click();
await Promise.resolve();
const afterSkipActions = drawer.querySelector(".v9-ws-relay-actions")?.querySelectorAll("[data-relay-action]").map((b) => b.textContent) || [];
V9.WorkspaceNotes.reset();
console.log(JSON.stringify({ afterNext, backToFirstTitle, mobState, afterEsc, afterMarkReadActions, afterSkipActions }));
"""
    out = _run_wave3c_vm(tmp_path, "wave3c_relays_nav_probe.cjs", body)
    assert out["afterNext"] == {"sameListNode": True, "drawerTitle": "Second relay", "row0Sel": False, "row1Sel": True, "prevDisabled1": False, "nextDisabled1": True}
    assert out["backToFirstTitle"] == "First relay"
    assert out["mobState"] == {"ariaModal": "true", "mainInert": True, "scrimOpen": True}
    assert out["afterEsc"] == {"isOpen": False, "drawerHidden": True, "mainInert": False, "focusReturnedToRow0": True}
    assert out["afterMarkReadActions"] == ["Mark Unread", "Skip", "Copy Note"]
    assert out["afterSkipActions"] == ["Mark Unread", "Copy Note"]


def test_v540_wave3c_analytics_snap_back(tmp_path: Path) -> None:
    """Verify Wave 3C Analytics Snap Back: compact headroom pills, zero gauge/status chrome, Project Throughput, and flat pacer bar reset preference."""
    body = r"""
V9.state.demoMode = false; V9.state.sessionUnlocked = true;
const fut5h = new Date(Date.now() + 2 * 3600000).toISOString();
const fut7d = new Date(Date.now() + 3 * 86400000).toISOString();
const baseB = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
const mkBundle = ({ cap = false, cd = 0, last429 = null, active5h = true, active7d = true, scoped = false } = {}) => Object.assign({}, baseB, {
  quota_and_pools: {
    active_tier_profile: "ultra-20x", live_quota: { state: "LIVE", ls_alive: true, is_fresh: true },
    pools: {
      google: { bucket_5h: { remaining_pct: 92, has_active_reset: active5h, reset_time: active5h ? fut5h : "" }, bucket_weekly: { remaining_pct: 88, has_active_reset: active7d, reset_time: active7d ? fut7d : "" }, cooldown_remaining_seconds: cd, last_429_ts: last429, total_429_count: last429 ? 1 : 0 },
      claude: { bucket_5h: { remaining_pct: 95, has_active_reset: false }, bucket_weekly: { remaining_pct: 90, has_active_reset: false } },
    },
  },
  gemini_api_budget: cap ? { configured: true, state: "CAP REACHED", spend_cap_reached: true, spend_cap_latch: { is_capped: true, reset_time: "2027-01-01T08:00:00Z" } } : { configured: true, state: "OK", windows: { "5h": { limit_usd: 10, spent_usd: 1, headroom_usd: 9 } } },
  error_summary: last429 ? { by_category: [{ key: "rate_limit_429", count: 1, last_seen_ts: last429 }] } : { by_category: [] },
  error_telemetry: last429 ? { last_429_ts: last429, total_429_count: 1 } : { total_429_count: 0 },
  project_scope: scoped ? { project_id: "alpha", project_name: "Alpha", total_sessions: 3, active_sessions_count: 1, share_of_workstation_pct: 38, context_budget: { rollover_seam_steps: 700, max_session_steps: 420 } } : null,
});
const snapHeadroom = (bun) => { V9.QuotaCards.renderFourTileSummaryStrip(bun); return document.getElementById("v9KpiGrid").innerHTML; };
const okHtml = snapHeadroom(mkBundle());
const capHtml = snapHeadroom(mkBundle({ cap: true }));
const coolHtml = snapHeadroom(mkBundle({ cd: 45, cap: true }));
const rateHtml = snapHeadroom(mkBundle({ last429: Date.now() - 60000 }));

const lqCard = document.getElementById("v9LiveQuotaCard");
const hl = seed("div", "v9LiveQuotaHeadLeft", lqCard);
seed("span", "v9LiveQuotaStatus", hl, "v9-lq-gauge");
["v9PacerHead5h", "v9PacerHost5h", "v9PacerHead7d", "v9PacerHost7d"].forEach((id) => seed("div", id, lqCard));
V9.LiveQuota.render(mkBundle());
const syncLqHtml = hl.innerHTML + "\n" + lqCard.innerHTML;
const syncStatusEl = document.getElementById("v9LiveQuotaStatus");
lqCard.replaceChildren();
V9.LiveQuota.render(mkBundle());
const freshLqHtml = lqCard.innerHTML;

const sc5h = mkBundle({ cap: true, active5h: true, active7d: true, scoped: true });
V9.ProjectView.renderProjectKpis(sc5h);
const pvHtml = document.getElementById("v9KpiGrid").innerHTML;
V9.QuotaCards.renderFourTileSummaryStrip(sc5h);
const qcHtml = document.getElementById("v9KpiGrid").innerHTML;

V9.LiveQuota.render(sc5h);
const bar = document.getElementById("v9ScopedPacerBar");
const pacer5h = { isFlat: bar.classList.contains("is-flat"), hasCard: bar.classList.contains("v9-card"), html: elems.v9ScopedPacerHost.innerHTML };
V9.LiveQuota.render(mkBundle({ cap: true, active5h: false, active7d: true, scoped: true }));
const pacer7dHtml = elems.v9ScopedPacerHost.innerHTML;
console.log(JSON.stringify({ okHtml, capHtml, coolHtml, rateHtml, syncLqHtml, hasSyncStatus: Boolean(syncStatusEl), freshLqHtml, pvHtml, qcHtml, pacer5h, pacer7dHtml }));
"""
    out = _run_wave3c_vm(tmp_path, "wave3c_analytics_probe.cjs", body)
    assert "Gemini 88% (7d) \u00b7 Partner 90% (7d)" in out["okHtml"] and ">OK<" in out["okHtml"]
    assert "Gemini 88% (7d) \u00b7 Partner 90% (7d)" in out["capHtml"] and ">API Cap<" in out["capHtml"]
    assert "Gemini 88% (7d) \u00b7 Partner 90% (7d)" in out["coolHtml"] and ">Cooldown<" in out["coolHtml"]
    assert "Gemini 88% (7d) \u00b7 Partner 90% (7d)" in out["rateHtml"] and ">Rate Limit<" in out["rateHtml"]
    assert "v9-lq-gauge" not in out["syncLqHtml"] and "v9LiveQuotaStatus" not in out["syncLqHtml"]
    assert "v9-lq-gauge" not in out["freshLqHtml"] and "v9LiveQuotaStatus" not in out["freshLqHtml"]
    assert "Project Throughput" in out["pvHtml"] and "Project Throughput" in out["qcHtml"]
    p5 = out["pacer5h"]
    assert p5["isFlat"] is True and p5["hasCard"] is False
    for html in (p5["html"], out["pacer7dHtml"]):
        assert "v9-spb-pill" in html
        assert all(lbl in html for lbl in ("Gemini Pool", "Partner Pool", "Metered API"))
        assert all(bad not in html for bad in ("v9-pacer-api-chip", "is-capped", "is-api-cap", "%", "$", "reset in"))
