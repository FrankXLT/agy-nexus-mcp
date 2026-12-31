#!/usr/bin/env python3
"""tests/test_step5b_polish_and_cutover.py — Step 5B Polish & Nov 30 Cutover Regression Suite."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, inventory, lane_guard, media, project_groups, quota_burndown as qb, relay_schema, relay_store, session_gallery, stats_metrics, usage_calibrator

_NODE_DOM_PREAMBLE = r"""
const fs = require("fs"), vm = require("vm");
function makeStorage() {
  const m = new Map();
  return { get length() { return m.size; }, key: (i) => Array.from(m.keys())[i] ?? null, getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(String(k), String(v)), removeItem: (k) => m.delete(String(k)) };
}
function matchSel(node, sel) {
  if (!node || !sel) return false;
  const s = String(sel).trim(), am = s.match(/^\[([^=\]]+)(?:="([^"]*)")?\]$/);
  if (am) { const v = node.getAttribute(am[1]); return am[2] !== undefined ? v === am[2] : v !== null; }
  if (s.startsWith("#")) return node.id === s.slice(1);
  if (s.startsWith(".")) return node.classList.contains(s.slice(1));
  return node.tagName.toLowerCase() === s.toLowerCase();
}
function makeDomEl(tag = "div", id = "") {
  const clsSet = new Set(), attrs = {}, listeners = {};
  const el = {
    tagName: String(tag).toUpperCase(), id: id || "", _text: "", _html: "", children: [], parentNode: null,
    dataset: {}, hidden: false, open: false, disabled: false, checked: false, value: "", style: { removeProperty() {} },
    get className() { return Array.from(clsSet).join(" "); },
    set className(v) { clsSet.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => clsSet.add(c)); },
    classList: {
      add: (...c) => c.forEach((x) => clsSet.add(x)), remove: (...c) => c.forEach((x) => clsSet.delete(x)), contains: (c) => clsSet.has(c),
      toggle: (c, f) => (f === undefined ? (clsSet.has(c) ? (clsSet.delete(c), false) : (clsSet.add(c), true)) : (f ? (clsSet.add(c), true) : (clsSet.delete(c), false))),
    },
    get firstChild() { return el.children[0] || null; },
    get previousElementSibling() { const p = el.parentNode; if (!p) return null; const i = p.children.indexOf(el); return i > 0 ? p.children[i - 1] : null; },
    get nextElementSibling() { const p = el.parentNode; if (!p) return null; const i = p.children.indexOf(el); return i >= 0 && i + 1 < p.children.length ? p.children[i + 1] : null; },
    get textContent() { return el._text || el.children.map((c) => c.textContent).join(""); },
    set textContent(v) { el._text = String(v ?? ""); el.children = []; el._html = ""; },
    get innerHTML() { return el._html || (el.children.length ? el.children.map((c) => c.outerHTML).join("") : el._text || ""); },
    set innerHTML(v) { el._html = String(v ?? ""); el.children = []; el._text = ""; },
    get outerHTML() {
      const t = el.tagName.toLowerCase(), a = [];
      if (el.id) a.push(`id="${el.id}"`);
      if (el.className) a.push(`class="${el.className}"`);
      Object.entries(attrs).forEach(([k, val]) => a.push(`${k}="${val}"`));
      return `<${t}${a.length ? " " + a.join(" ") : ""}>${el.innerHTML}</${t}>`;
    },
    appendChild(c) { if (!c) return c; if (c.parentNode?.removeChild) c.parentNode.removeChild(c); c.parentNode = el; el.children.push(c); return c; },
    removeChild(c) { const i = el.children.indexOf(c); if (i >= 0) { el.children.splice(i, 1); c.parentNode = null; } return c; },
    setAttribute(k, v) { if (k === "class") el.className = v; else if (k === "id") el.id = String(v); else attrs[k] = String(v); },
    getAttribute(k) { return k === "class" ? el.className : (k === "id" ? el.id : (k in attrs ? attrs[k] : null)); },
    removeAttribute(k) { delete attrs[k]; },
    addEventListener(t, fn) { (listeners[t] ||= []).push(fn); },
    fire(t, ev) { const e = Object.assign({ target: el, currentTarget: el, stopped: false, stopPropagation() { this.stopped = true; }, preventDefault() {} }, ev || {}); (listeners[t] || []).forEach((fn) => fn(e)); return e; },
    click() { return el.fire("click"); }, focus() { el.focused = true; },
    contains(n) { return n === el || el.children.some((c) => c.contains(n)); },
    closest(sel) { let cur = el; while (cur) { if (matchSel(cur, sel)) return cur; cur = cur.parentNode; } return null; },
    querySelectorAll(sel) { const res = []; const walk = (n) => n.children.forEach((c) => { if (matchSel(c, sel)) res.push(c); walk(c); }); walk(el); return res; },
    querySelector(sel) { return el.querySelectorAll(sel)[0] || null; },
  };
  return el;
}
"""


def _run_node(tmp_path: Path, name: str, script_body: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for Step 5B frontend VM tests"
    runner = tmp_path / name
    runner.write_text(_NODE_DOM_PREAMBLE + script_body, encoding="utf-8")
    proc = subprocess.run([node_bin, str(runner)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False, timeout=15)
    assert proc.returncode == 0, f"{name} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


_SYNTHETIC_PROJECTS: dict[str, dict[str, str]] = {
    "10000000-0000-4000-8000-000000000001": {"name": "Alpha Core", "slug": "alpha-core"},
    "10000000-0000-4000-8000-000000000002": {"name": "Beta Platform", "slug": "beta-platform"},
    "10000000-0000-4000-8000-000000000003": {"name": "Gamma Docs", "slug": "gamma-docs"},
}


def _setup_relay_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir, cfg_dir, proj_dir = tmp_path / "data", tmp_path / "cfg", tmp_path / "projects"
    for d in (data_dir, cfg_dir / "projects", proj_dir):
        d.mkdir(parents=True, exist_ok=True)
    for mod in (cfg, lane_guard, project_groups, relay_store, relay_schema):
        for k, v in (("AGY_DATA_DIR", data_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_PROJECTS_DIR", proj_dir)):
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.delenv("AGY_PROJECT_GROUPS_FILE", raising=False)
    for pid, meta in _SYNTHETIC_PROJECTS.items():
        ws = proj_dir / str(meta["slug"])
        ws.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": meta["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws}"}}]}}),
            encoding="utf-8",
        )
    project_groups.set_project_group("core", list(_SYNTHETIC_PROJECTS), label="Core", data_dir=data_dir)
    return cfg_dir


# --- 1. Relay Broadcast Polish ---


def test_step5b_relay_broadcast_headers_and_unread_filter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify @all/@core omit target lists while preserving recipient_count, directed keeps them, and unread_only filters accurately."""
    cfg_dir = _setup_relay_env(tmp_path, monkeypatch)
    t0 = 1_795_600_000.0
    m_all = relay_store.post_relay_message(caller_project="alpha-core", to="@all", kind="FYI", area="broadcast", summary="All-project broadcast header compaction check", affects=["mcp"], what_and_why="Verify @all broadcast omits verbose target lists in header queries.", now_ts=t0, config_dir=cfg_dir)["message"]
    m_grp = relay_store.post_relay_message(caller_project="alpha-core", to="@core", kind="STYLE", area="tokens", summary="Group broadcast header compaction check", affects=["css"], what_and_why="Verify @core group broadcast omits verbose target lists in header queries.", now_ts=t0 + 10, config_dir=cfg_dir)["message"]
    m_dir = relay_store.post_relay_message(caller_project="alpha-core", to="@beta-platform", kind="HANDOFF", area="directed", summary="Directed header keeps target lists intact", affects=["html"], what_and_why="Verify directed messages keep target_project_ids and target_tags.", now_ts=t0 + 20, config_dir=cfg_dir)["message"]

    hdrs = relay_store.list_relay_headers("beta-platform", unread_only=True, now_ts=t0 + 30, config_dir=cfg_dir)["headers"]
    by_id = {h["id"]: h for h in hdrs}
    assert set(by_id) == {m_all["id"], m_grp["id"], m_dir["id"]}
    for b_id, src_msg in ((m_all["id"], m_all), (m_grp["id"], m_grp)):
        assert "target_project_ids" not in by_id[b_id] and "target_tags" not in by_id[b_id]
        assert by_id[b_id]["recipient_count"] == len(src_msg["target_project_ids"]) > 0
    assert by_id[m_dir["id"]]["target_project_ids"] == m_dir["target_project_ids"]
    assert by_id[m_dir["id"]]["target_tags"] == ["@beta-platform"]

    relay_store.read_relay_messages("beta-platform", m_grp["id"], now_ts=t0 + 40, config_dir=cfg_dir)
    unread = relay_store.list_relay_headers("beta-platform", unread_only=True, now_ts=t0 + 50, config_dir=cfg_dir)["headers"]
    assert {h["id"] for h in unread} == {m_all["id"], m_dir["id"]}


def test_step5b_node_vm_relay_polish(tmp_path: Path) -> None:
    """Verify V9.WorkspaceNotes rendering, /web/api/workspace-notes live/mark-read fetch, filters, and badge updates."""
    script = f"""
const panelEl = makeDomEl("section", "v9WsNotesPanel"), wsCountEl = makeDomEl("span", "v9WsCount");
const subBadgeEl = makeDomEl("span", "v9WsSubNotesBadge"), toastEl = makeDomEl("div", "v9Toast");
const bodyEl = makeDomEl("body"), docEl = makeDomEl("html");
docEl.dataset = {{}};
const byId = {{ v9WsNotesPanel: panelEl, v9WsCount: wsCountEl, v9WsSubNotesBadge: subBadgeEl, v9Toast: toastEl }};
const doc = {{
  activeElement: null, readyState: "complete", documentElement: docEl, body: bodyEl,
  createElement: (t) => makeDomEl(t), createTextNode: (t) => ({{ textContent: String(t ?? "") }}),
  getElementById: (id) => byId[id] || null,
  querySelector: (s) => bodyEl.querySelector(s), querySelectorAll: (s) => bodyEl.querySelectorAll(s),
  addEventListener() {{}}, removeEventListener() {{}},
}};
const fetchCalls = [];
const nowTs = 1795600000;
const makeNoteBundle = () => ({{
  ok: true, locked: false,
  project_statuses: [
    {{ project_id: "agy-nexus-mcp", project_name: "AGY Nexus", updated_ts: nowTs - 5 * 3600, age: "5h ago", is_stale: true, working_on_now: "v5.0.0 notes", up_next: "Verify tests" }},
    {{ project_id: "quiet-ui-skills", project_name: "Quiet UI", updated_ts: nowTs - 1800, age: "30m ago", is_stale: false, working_on_now: "Tokens", up_next: "Audit" }},
  ],
  handoff_tickets: [
    {{ ticket_id: "t-staged", project_id: "agy-nexus-mcp", status: "STAGED", title: "Finish v5.0.0 cutover", age: "1h ago" }},
    {{ ticket_id: "t-old", project_id: "agy-nexus-mcp", status: "SUPERSEDED", title: "Legacy relay cleanup", age: "2d ago" }},
  ],
  messages: [
    {{
      id: "note-1", kind: "FYI", area: "ui", summary: "Workspace notes cutover", scope: "group", group_tag: "core", recipient_count: 6,
      sender_project_id: "agy-nexus-mcp", sender_tag: "@agy-nexus-mcp", what_and_why: "Check 3.5 rem prose.\\n\\nVerify split view.",
      technical_nugget: "const notes = true;", my_status: "unseen", counts: {{ read: 1, skipped: 0, unseen: 2 }},
      references: [{{ path_span: "web/v9/v9_workspace_notes.js", symbol: "render", symbol_stale: true }}],
    }},
    {{
      id: "note-2", kind: "HANDOFF", area: "api", summary: "@gemini review request", scope: "gemini", is_gemini_request: true,
      target_tags: ["@gemini"], target_project_ids: ["gemini"], sender_project_id: "quiet-ui-skills", sender_tag: "@quiet-ui-skills",
      what_and_why: "Review notes drawer.", my_status: "read", counts: {{ read: 2, skipped: 0, unseen: 0 }},
    }},
  ],
  counts: {{ active_30d_count: 2, unread_count: 1, directed_count: 1, stale_count: 1, superseded_count: 1, active_projects_count: 2 }},
}});
let liveBundle = makeNoteBundle();
async function mockFetch(url, init) {{
  const opts = init || {{}};
  fetchCalls.push({{ url: String(url), method: String(opts.method || "GET").toUpperCase(), body: opts.body ? JSON.parse(opts.body) : null }});
  if (String(url).includes("/web/api/workspace-notes/read")) return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
  return {{ ok: true, status: 200, json: async () => liveBundle }};
}}
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, WeakMap, URLSearchParams, URL, Error, Promise, Intl, Headers,
  setTimeout, clearTimeout, fetch: mockFetch, document: doc, innerWidth: 1440,
  localStorage: makeStorage(), sessionStorage: makeStorage(),
  navigator: {{ clipboard: {{ writeText: async () => {{}} }} }},
  location: {{ search: "", pathname: "/web/v9/index.html", hash: "#notes", hostname: "localhost", href: "http://localhost/web/v9/index.html#notes", origin: "http://localhost" }},
  history: {{ replaceState() {{}} }},
  matchMedia: () => ({{ matches: false, addEventListener() {{}}, removeEventListener() {{}} }}),
}};
ctx.window = ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_state.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_analytics_state.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_workspaces_state.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_relay_drawer.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_workspace_notes.js"))}, "utf8"), ctx);

const V9 = ctx.AgyV9;
V9.state.demoMode = false;
V9.state.sessionUnlocked = true;
const signalUpdates = [];
V9.Workspace = {{
  updateSignals(bundle, signals) {{
    signalUpdates.push({{ unread: signals.unreadCount, gemini: signals.geminiCount, staged: signals.stagedHandoffs, totalNotes: signals.totalNotes }});
    wsCountEl.textContent = String(signals.unreadCount + signals.stagedHandoffs);
    subBadgeEl.textContent = String(signals.geminiCount + signals.stagedHandoffs);
  }},
}};

(async () => {{
  await V9.WorkspaceNotes.loadAndRender(panelEl);
  const initialCount = wsCountEl.textContent;
  const initialSubBadge = subBadgeEl.textContent;
  const statusCards = panelEl.querySelectorAll(".v9-ws-notes-status-card").map((c) => c.className);
  const statusBoardNull = panelEl.querySelector(".v9-ws-notes-status-board") === null;
  const handoffDetails = panelEl.querySelector(".v9-ws-notes-handoffs");
  const handoffOpenInitial = handoffDetails.open;
  const handoffSummaryInitial = handoffDetails.querySelector("summary").textContent;
  const initialRows = panelEl.querySelectorAll(".v9-ws-notes-row").length;
  panelEl.querySelector(".v9-ws-notes-row").click();
  const panelHasStaleRef = panelEl.innerHTML.includes("[STALE SYMBOL]");
  const markBtn = panelEl.querySelectorAll("button").find((b) => b.textContent === "Mark Read");
  markBtn.click();
  await new Promise((r) => setTimeout(r, 0));
  const afterMarkBtn = panelEl.querySelectorAll("button").find((b) => b.textContent === "Mark Read");
  const afterMarkCount = wsCountEl.textContent;
  const toastText = toastEl.textContent;

  const gemScopeBtn = panelEl.querySelector('[data-v9-notes-scope="gemini"]');
  gemScopeBtn.click();
  await new Promise((r) => setTimeout(r, 0));
  const gemFilteredRows = panelEl.querySelectorAll(".v9-ws-notes-row").length;
  const gemNoteMeta = panelEl.querySelector(".v9-meta-inline").textContent;

  const histChk = panelEl.querySelector("#v9WsNotesHistoryChk");
  histChk.checked = true;
  histChk.fire("change");
  await new Promise((r) => setTimeout(r, 0));
  const handoffSummaryWithHistory = panelEl.querySelector(".v9-ws-notes-handoffs").querySelector("summary").textContent;

  const lockedHost = makeDomEl("section", "v9LockedHost");
  V9.WorkspaceNotes.renderLockedPreview(lockedHost, {{ active_30d_count: 4, unread_count: 2 }});
  const lockedHtml = lockedHost.innerHTML;

  console.log(JSON.stringify({{
    fetchCalls, signalUpdates, initialCount, initialSubBadge, afterMarkCount, toastText,
    statusCards, statusBoardNull, handoffOpenInitial, handoffSummaryInitial, handoffSummaryWithHistory,
    initialRows, hadMarkBtn: Boolean(markBtn), hasMarkBtnAfter: Boolean(afterMarkBtn),
    gemFilteredRows, gemNoteMeta, panelHasStaleRef,
    lockedHasCard: Boolean(lockedHost.querySelector(".v9-ws-notes-locked-card")), lockedHas4: lockedHtml.includes("4"),
  }}));
}})();
"""
    out = _run_node(tmp_path, "step5b_workspace_notes.cjs", script)
    assert out["fetchCalls"][0]["method"] == "GET"
    assert "/web/api/workspace-notes?" in out["fetchCalls"][0]["url"]
    mark_calls = [c for c in out["fetchCalls"] if c["method"] == "POST"]
    assert len(mark_calls) == 1
    assert mark_calls[0]["url"].endswith("/web/api/workspace-notes/read")
    assert mark_calls[0]["body"] == {"note_id": "note-1", "status": "read"}
    assert out["initialCount"] == "2" and out["initialSubBadge"] == "2"
    assert out["afterMarkCount"] == "1" and out["toastText"] == "Marked read"
    assert out["signalUpdates"][0]["unread"] == 1 and out["signalUpdates"][1]["unread"] == 0
    assert out["initialRows"] == 2 and out["hadMarkBtn"] is True and out["hasMarkBtnAfter"] is False
    assert out["panelHasStaleRef"] is True
    assert out["statusCards"] == [] and out["statusBoardNull"] is True
    assert out["handoffOpenInitial"] is True and "1 staged" in out["handoffSummaryInitial"] and "1 shown" in out["handoffSummaryInitial"]
    assert "2 shown" in out["handoffSummaryWithHistory"]
    assert out["gemFilteredRows"] == 1 and out["gemNoteMeta"] == "1 note"
    assert out["lockedHasCard"] is True and out["lockedHas4"] is True


# --- 2 & 3. Deduplicated 4-Series Burndown, >=1% / 1h Anchor & Symmetric 4-Bar Quota ---


def test_step5b_burndown_reclassify_dedupe_and_caret_anchor() -> None:
    """Verify >6h->7d reclassification, stale duplicate purge to <=4 canonical series, and >=1%/1h anchor hysteresis."""
    t0 = 1_795_600_000.0
    rt_5h = datetime.fromtimestamp(t0 + 4 * 3600, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    rt_wk = datetime.fromtimestamp(t0 + 96 * 3600, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    snap = {
        "ls_alive": True, "captured_epoch": t0,
        "pools": {
            "google": {"bucket_5h": {"remaining_pct": 84.0, "reset_time": rt_5h, "has_active_reset": True}, "bucket_weekly": {"remaining_pct": 72.0, "reset_time": rt_wk, "has_active_reset": True}},
            "claude": {"bucket_5h": {"remaining_pct": 100.0, "has_active_reset": False}, "bucket_weekly": {"remaining_pct": 91.0, "reset_time": rt_wk, "has_active_reset": True}},
        },
        "client_model_configs": [{"label": "Gemini 4 Carbon", "modelOrAlias": {"model": "MODEL_PLACEHOLDER_M427"}, "quotaInfo": {"remainingFraction": 0.719, "resetTime": rt_wk}}],
    }
    dup_series = {
        "id": "google_5h_carbon", "label": "Gemini 4 Carbon", "pool": "google", "window": "5h", "reset_time": rt_wk,
        "remaining_pct": 71.9, "elapsed_pct": 42.0,
        "points": [{"ts": qb._iso_utc(t0 - 600), "elapsed_pct": 41.0, "remaining_pct": 72.0}, {"ts": qb._iso_utc(t0 - 300), "elapsed_pct": 42.0, "remaining_pct": 71.9}],
    }
    updated = qb.update_snapshot_burndown(snap, {"ls_alive": True, "captured_epoch": t0 - 300, "burndown": {"schema_version": 1, "series": {"google_5h_carbon": dup_series}}})
    payload = qb.build_burndown_payload(updated)
    all_series = payload["windows"]["5h"] + payload["windows"]["7d"]
    assert len(all_series) <= 4 and {s["label"] for s in all_series} == {"Gemini 5h", "Gemini 7d", "Partner 5h", "Partner 7d"}
    assert "google_5h_carbon" not in updated["burndown"]["series"]

    offline_dups = {**snap, "ls_alive": False, "burndown": {"schema_version": 1, "series": {**updated["burndown"]["series"], "google_5h_carbon": dup_series, "google_7d_carbon": {**dup_series, "id": "google_7d_carbon", "window": "7d"}}}}
    assert len(qb.build_burndown_payload(offline_dups)["windows"]["5h"] + qb.build_burndown_payload(offline_dups)["windows"]["7d"]) == 4

    def _tick(ep: float, rem: float) -> dict[str, Any]:
        return {"ls_alive": True, "captured_epoch": ep, "pools": {"google": {"bucket_5h": {"remaining_pct": rem, "reset_time": rt_5h, "has_active_reset": True}}}}

    s1 = qb.update_snapshot_burndown(_tick(t0, 85.0), None)
    s2 = qb.update_snapshot_burndown(_tick(t0 + 300, 80.0), s1)
    assert s2["burndown"]["series"]["google_5h"]["previous_remaining_pct"] == 85.0
    s3 = qb.update_snapshot_burndown(_tick(t0 + 360, 79.9), s2)
    assert s3["burndown"]["series"]["google_5h"]["previous_remaining_pct"] == 85.0 and s3["burndown"]["series"]["google_5h"]["_anchor_rem"] == 80.0
    assert qb.update_snapshot_burndown(_tick(t0 + 420, 78.9), s3)["burndown"]["series"]["google_5h"]["previous_remaining_pct"] == 80.0
    assert qb.update_snapshot_burndown(_tick(t0 + 300 + 3605, 79.8), s3)["burndown"]["series"]["google_5h"]["previous_remaining_pct"] == 80.0

    import agy_nexus.stats as stats_mod  # P1-1: live ls_direct overrides stale snap_doc epoch fields
    snap_old = {**s2, "last_live_epoch": t0 + 300, "captured_epoch": t0 + 300}
    orig_rd, orig_cal = stats_mod.read_quota_snapshot, stats_mod.load_calibrator_store
    stats_mod.read_quota_snapshot = lambda _bg: snap_old
    stats_mod.load_calibrator_store = lambda _bd: {}
    try:
        qi = {"live_quota": {"source": "ls_direct", "ls_alive": True, "captured_at": qb._iso_utc(t0 + 300 + 3605)}, "pools": {"google": {"bucket_5h": {"remaining_pct": 79.8, "reset_time": rt_5h, "has_active_reset": True}}}}
        stats_mod._attach_burndown_and_prev_remaining(qi, base_data=None, bg_dir=Path("/tmp"))
    finally:
        stats_mod.read_quota_snapshot, stats_mod.load_calibrator_store = orig_rd, orig_cal
    assert qi["pools"]["google"]["bucket_5h"]["previous_remaining_pct"] == 80.0


def test_step5b_node_vm_burndown_dedupe_and_symmetric_quota_cards(tmp_path: Path) -> None:
    """Verify v9_burndown.js >6h->7d + <=4 series dedupe, v9_quota_cards.js 4 symmetric rows + clampCaretPct, and index.html cleanup."""
    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert "v9BurndownMeta" not in v9_html and "v9-bd-foot" not in v9_html

    script = f"""
const btns = ["all", "5h", "7d"].map((w) => {{ const b = makeDomEl("button"); b.setAttribute("data-v9-bdwin", w); if (w === "all") b.classList.add("is-active"); return b; }});
const els = {{ v9BurndownCard: Object.assign(makeDomEl("article", "v9BurndownCard"), {{ querySelectorAll: () => btns }}),
  v9BurndownChart: Object.assign(makeDomEl("div", "v9BurndownChart"), {{ clientWidth: 640, clientHeight: 220 }}),
  v9BurndownLegend: makeDomEl("div", "v9BurndownLegend"), v9BurndownSummary: makeDomEl("span", "v9BurndownSummary"),
  v9LiveQuotaCard: makeDomEl("article", "v9LiveQuotaCard") }};
const ctx = {{ Set, Array, Object, String, Number, Boolean, JSON, Math, Date, WeakSet, RegExp, Intl, innerWidth: 1024, addEventListener() {{}}, removeEventListener() {{}},
  document: {{ documentElement: {{ getAttribute: () => "white" }}, getElementById: (id) => els[id] || null, querySelectorAll: () => btns }} }};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = ctx.V9 = {{ state: {{ burndownWindow: "all", theme: "white" }}, escHtml: (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"), fmtNum: (n) => String(n), fmtUsd: (n) => `$${{Number(n || 0).toFixed(2)}}` }};
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_quota_cards.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_pacer_math.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_burndown.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_live_quota.js"))}, "utf8"), ctx);

const rt5h = new Date(Date.now() + 3 * 3600e3).toISOString(), rtAlt = new Date(Date.now() + 2 * 3600e3).toISOString(), rt7d = new Date(Date.now() + 96 * 3600e3).toISOString();
const bundle = {{ quota_and_pools: {{
  active_tier_profile: "ultra-20x", active_mainchat_model: {{ model_key: "carbon", label: "Gemini 4 Carbon" }}, live_quota: {{ state: "LIVE", ls_alive: true }},
  pools: {{
    google: {{ call_share_pct: 90, bucket_5h: {{ remaining_pct: 0, previous_remaining_pct: 20, elapsed_pct: 50, has_active_reset: true, reset_time: rt5h }}, bucket_weekly: {{ remaining_pct: 100, previous_remaining_pct: 100, elapsed_pct: 10, has_active_reset: true, reset_time: rt7d }} }},
    claude: {{ call_share_pct: 10, bucket_5h: {{ remaining_pct: 100, elapsed_pct: 0, has_active_reset: false }}, bucket_weekly: {{ remaining_pct: 100, elapsed_pct: 0, has_active_reset: false }} }},
  }},
  burndown: {{ windows: {{
    "5h": [
      {{ id: "google_5h", label: "Gemini 5h", pool: "google", window: "5h", remaining_pct: 60, elapsed_pct: 40, reset_time: rt5h, points: [{{ elapsed_pct: 40, remaining_pct: 60 }}] }},
      {{ id: "google_5h_carbon", label: "Carbon dup", pool: "google", window: "5h", remaining_pct: 60.2, elapsed_pct: 40, reset_time: rt5h, points: [{{ elapsed_pct: 40, remaining_pct: 60.2 }}] }},
      {{ id: "google_5h_alt", label: "Alt Reset", pool: "google", window: "5h", remaining_pct: 60.2, elapsed_pct: 40, reset_time: rtAlt, points: [{{ elapsed_pct: 40, remaining_pct: 60.2 }}] }},
      {{ id: "claude_5h", label: "Partner 5h", pool: "claude", window: "5h", remaining_pct: 100, elapsed_pct: 0, points: [{{ elapsed_pct: 0, remaining_pct: 100 }}] }},
      {{ id: "google_mis_7d", label: "Misclassified 7d", pool: "google", window: "5h", remaining_pct: 72.1, elapsed_pct: 20, reset_time: rt7d, points: [{{ elapsed_pct: 20, remaining_pct: 72.1 }}] }},
    ],
    "7d": [
      {{ id: "google_7d", label: "Gemini 7d", pool: "google", window: "7d", remaining_pct: 72, elapsed_pct: 20, reset_time: rt7d, points: [{{ elapsed_pct: 20, remaining_pct: 72 }}] }},
      {{ id: "claude_7d", label: "Partner 7d", pool: "claude", window: "7d", remaining_pct: 100, elapsed_pct: 0, points: [{{ elapsed_pct: 0, remaining_pct: 100 }}] }},
    ],
  }} }},
}} }};
const lqRef = els.v9LiveQuotaCard;
els.v9LiveQuotaCard = null;
ctx.AgyV9.Burndown.renderBurndown(bundle);
const legAll = els.v9BurndownLegend.innerHTML, sumAll = els.v9BurndownSummary.innerHTML;
btns[1].click(); const leg5h = els.v9BurndownLegend.innerHTML;
btns[2].click(); const leg7d = els.v9BurndownLegend.innerHTML;
els.v9LiveQuotaCard = lqRef;
ctx.AgyV9.LiveQuota.render(bundle);
const lqHtml = els.v9LiveQuotaCard.innerHTML;
const pacerProj5 = ctx.AgyV9.PacerMath.computeWindowProjection("5h", null, bundle, "steps");
const resetsHtml = [
  ctx.AgyV9.QuotaCards.renderQuotaWindowRow({{ fullPrefix: "Google 5h", shortPrefix: "G 5h", fullName: "Google 5h", bucket: bundle.quota_and_pools.pools.google.bucket_5h, defaultWinSec: 18000 }}),
  ctx.AgyV9.QuotaCards.renderQuotaWindowRow({{ fullPrefix: "Google Wk", shortPrefix: "G Wk", fullName: "Google Weekly", bucket: bundle.quota_and_pools.pools.google.bucket_weekly, defaultWinSec: 604800 }}),
  ctx.AgyV9.QuotaCards.renderQuotaWindowRow({{ fullPrefix: "Partner 5h", shortPrefix: "P 5h", fullName: "Partner 5h", bucket: bundle.quota_and_pools.pools.claude.bucket_5h, defaultWinSec: 18000 }}),
  ctx.AgyV9.QuotaCards.renderQuotaWindowRow({{ fullPrefix: "Partner Wk", shortPrefix: "P Wk", fullName: "Partner Weekly", bucket: bundle.quota_and_pools.pools.claude.bucket_weekly, defaultWinSec: 604800 }}),
].join("");
console.log(JSON.stringify({{ legAll, sumAll, leg5h, leg7d, lqHtml, pacerProj5, resetsHtml }}));
"""
    out = _run_node(tmp_path, "step5b_bd_cards.cjs", script)
    assert out["legAll"].count("v9-bd-leg-item") == 6 and "Alt Reset" in out["legAll"]
    assert "Carbon dup" not in out["legAll"] and "Misclassified 7d" not in out["legAll"] and "Misclassified 7d" not in out["leg5h"]
    assert "5 series" in out["sumAll"] and "waiting for telemetry" not in out["sumAll"]
    assert out["lqHtml"].count('<section class="v9-pacer-panel') == 2
    assert out["lqHtml"].count('class="v9-pacer-svg"') == 2 and "100% \u00b7 Standby" in out["lqHtml"] and "Standby" not in out["resetsHtml"]
    assert "v9-pacer-legend" in out["lqHtml"] and "Actual" in out["lqHtml"] and "Active Avg" in out["lqHtml"] and "Expected" in out["lqHtml"]
    for removed_pacer_cls in ("v9-pacer-exp-chip", "v9-pacer-bars", "v9-pacer-track", "v9PacerStatus"):
        assert removed_pacer_cls not in out["lqHtml"]
    for lbl in ("5-Hour Pacer", "7-Day Pacer"):
        assert lbl in out["lqHtml"]
    assert out["pacerProj5"]["pools"]["partner"]["curRem"] == 100 and out["pacerProj5"]["pools"]["partner"]["isStandby"] is True
    assert "Gemini API" not in out["lqHtml"] and "v9-pool-filter-group" not in out["lqHtml"]
    assert "v9-qr-prog" not in out["lqHtml"] and "Paused" not in out["lqHtml"]
    assert out["resetsHtml"].count('class="v9-qr-row"') == 4
    for lbl in ("Google 5h", "Google Wk", "Partner 5h", "Partner Wk"):
        assert lbl in out["resetsHtml"]
    assert out["resetsHtml"].count('class="v9-qr-rst">100%<') == 2
    assert 'data-caret="curr" style="inset-inline-start:2.0%"' in out["resetsHtml"]
    assert 'data-caret="curr" style="inset-inline-start:98.0%"' in out["resetsHtml"]


# --- 4. Model Labels, Inline Table Share %, Notice Chrome & Human Sunset Labels ---


def test_step5b_pool_labels_human_sunset_and_node_ui(tmp_path: Path) -> None:
    """Verify Google/Partner pool labels, human sunset alert labels, inline table bars, clean notice tags, and bell SVG."""
    agg = {"model_totals": {"carbon": 90, "claude_sonnet_5_5": 10}, "model_tokens": {"carbon": 9000, "claude_sonnet_5_5": 1000}, "model_cost": {"carbon": 100000, "claude_sonnet_5_5": 200000}, "model_fore": {"carbon": 100000, "claude_sonnet_5_5": 200000}, "s1_mod_steps": {}, "s1_mod_toks": {}, "s1_mod_cost": {}}
    specs = {"carbon": {"label": "Gemini 4 Carbon", "short_label": "Carbon 4", "pool_label": "Google 20x", "pool_key": "google"}, "claude_sonnet_5_5": {"label": "Claude Sonnet 5.5", "short_label": "Sonnet 5.5", "pool_label": "Partner 1x", "pool_key": "claude"}}
    rows = stats_metrics.build_model_comparison_rows(
        agg, {"target_model_allocation": {}}, "2026-11-28", set(), False,
        canonical_keys=["carbon", "claude_sonnet_5_5"], specs=specs, short_labels={"carbon": "Carbon 4", "claude_sonnet_5_5": "Sonnet 5.5"},
        resolve_rate_epoch_fn=lambda *a, **k: {"input_micros": 2_000_000, "output_micros": 10_000_000}, bg_dir=None,
    )
    assert [r["pool"] for r in rows] == ["Google", "Partner"] and all("Partner 1x" not in r["pool"] for r in rows)

    alerts = usage_calibrator.evaluate_calibrator_alerts(today_iso="2026-11-28", agent_specs={"scout": {"targetModel": "Gemini 3.8 Flash"}, "failover": {"targetModel": "GPT-OSS 120B"}})
    by_model = {a["affected_models"][0]: a for a in alerts if a["code"] == "MODEL_SUNSET"}
    assert "Gemini 4 Hydrogen" in by_model["flash_3_8"]["summary"] and "Gemini 4 Hydrogen" in by_model["flash_3_8"]["recommended_action"]
    assert "Claude Sonnet 5.5" in by_model["gpt_oss_120b"]["recommended_action"] and "claude_sonnet_5_5" not in by_model["gpt_oss_120b"]["recommended_action"]

    v9_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    notice_btn_m = re.search(r'<button[^>]*id="v9NoticeBtn"[^>]*>.*?</button>', v9_html, re.S)
    assert notice_btn_m and "<svg" in notice_btn_m.group(0) and ">!<" not in notice_btn_m.group(0)

    script = f"""
const tbody = makeDomEl("tbody", "v9ModelTableBody"), alertHost = makeDomEl("div", "v9CatalogAlertHost"), kpiGrid = makeDomEl("div", "v9KpiGrid");
const noticeWrap = makeDomEl("div", "v9NoticeWrap"), noticeBadge = makeDomEl("span", "v9NoticeBadge"), noticePop = makeDomEl("div", "v9NoticePopover");
noticeWrap.classList.add("hidden"); noticeBadge.classList.add("hidden"); noticePop.classList.add("hidden");
const els = {{ v9ModelTableBody: tbody, v9KpiGrid: kpiGrid, v9CatalogAlertHost: alertHost, v9NoticeWrap: noticeWrap, v9NoticeBtn: makeDomEl("button", "v9NoticeBtn"), v9NoticeBadge: noticeBadge, v9NoticePopover: noticePop, v9NoticeDismissAllBtn: makeDomEl("button", "v9NoticeDismissAllBtn"), v9CatalogDiffDialog: makeDomEl("dialog", "v9CatalogDiffDialog") }};
const ctx = {{ Set, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, localStorage: makeStorage(), innerWidth: 1280, innerHeight: 800, addEventListener() {{}}, document: {{ getElementById: (id) => els[id] || null, addEventListener() {{}}, querySelector: () => null }} }};
ctx.window = ctx.globalThis = ctx;
ctx.DEMO_SNAPSHOT = {{ bundles: {{ current_month: {{ period: {{ total_days: 30 }}, kpis: {{}}, model_usage_vs_target: [{{ model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", pool: "Partner 1x", pool_key: "claude", actual_calls: 10, actual_pct: 10, target_pct: 10, est_tokens: 1000, est_cost_usd: 1.0 }}], quota_and_pools: {{ pools: {{ google: {{ bucket_5h: {{ remaining_pct: 90 }} }}, claude: {{ bucket_5h: {{ remaining_pct: 100 }} }} }} }} }} }} }};
ctx.AgyV9 = {{ state: {{ metric: "steps", demoMode: false, passphrase: "x" }}, escHtml: (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"), fmtNum: (n) => String(n), fmtUsd: (n) => `$${{Number(n || 0).toFixed(2)}}`, getSeriesColor: () => "#2563eb" }};
["v9_spark_bars.js", "v9_quota_cards.js", "v9_workload_tables.js", "v9_analytics.js", "v9_catalog_banner.js", "v9_demo_adapter.js"].forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + f, "utf8"), ctx));
const demoB = ctx.AgyV9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
ctx.AgyV9.Analytics.renderAnalytics(demoB, () => {{}}, {{}});
const tbodyStepsHtml = tbody.innerHTML;
ctx.AgyV9.state.metric = "tokens";
ctx.AgyV9.Analytics.renderAnalytics(demoB, () => {{}}, {{}});
const tbodyTokensHtml = tbody.innerHTML;
const inlineBar = ctx.AgyV9.SparkBars.renderModelCaretBar({{ actualPct: 12.5, targetPct: 10, last24hPct: 15 }}, "#2563eb");
ctx.AgyV9.CatalogBanner.render({{ usage_calibrator: {{ alerts: [
  {{ code: "SHIFT_PARTNER", severity: "HIGH", cycle_key: "c1", title: "Shift to claude_sonnet_5_5", recommended_action: "Use hydrogen instead." }},
  {{ code: "MODEL_SUNSET", severity: "WARNING", cycle_key: "c2", title: "Sunset notice", recommended_action: "Switch to claude_sonnet_5_5 or hydrogen." }},
] }} }});
console.log(JSON.stringify({{ demoPool: demoB.model_usage_vs_target[0].pool, tbodyStepsHtml, tbodyTokensHtml, inlineBar, alertsHtml: alertHost.innerHTML }}));
"""
    out = _run_node(tmp_path, "step5b_labels_notices.cjs", script)
    assert out["demoPool"] == "Partner" and "Partner 1x" not in out["tbodyStepsHtml"]
    assert re.search(r'<td[^>]*data-col="calls"[^>]*>10<', out["tbodyStepsHtml"])
    assert 'data-col="pool"' not in out["tbodyStepsHtml"] and 'data-col="cost"' not in out["tbodyStepsHtml"]
    assert re.search(r'<td[^>]*data-col="steps"[^>]*>10<', out["tbodyStepsHtml"])
    assert re.search(r'<td[^>]*data-col="tokens"[^>]*>1000<', out["tbodyStepsHtml"]) and re.search(r'<td[^>]*data-col="tok_per_step"[^>]*>100<', out["tbodyStepsHtml"])
    assert "est $" not in out["tbodyStepsHtml"].lower()
    assert re.search(r'<td[^>]*data-col="tokens"[^>]*>1000<', out["tbodyTokensHtml"])
    assert re.search(r'<td[^>]*data-col="steps"[^>]*>10<', out["tbodyTokensHtml"]) and re.search(r'<td[^>]*data-col="tok_per_step"[^>]*>100<', out["tbodyTokensHtml"])
    assert "est $" not in out["tbodyTokensHtml"].lower()
    assert "v9-spk-inline" in out["inlineBar"] and "v9-opp-row" in out["tbodyStepsHtml"] and 'data-col="tok_per_step"' in out["tbodyStepsHtml"]
    assert "HIGH · CONSERVE" in out["alertsHtml"] and "MODEL SUNSET" in out["alertsHtml"] and ">!" not in out["alertsHtml"]
    assert "Claude Sonnet 5.5" in out["alertsHtml"] and "Gemini 4 Hydrogen" in out["alertsHtml"]
    assert "claude_sonnet_5_5" not in out["alertsHtml"] and " hydrogen" not in out["alertsHtml"]


# --- 5. Overwatch App Origin Separation ---


def test_step5b_overwatch_origin_separation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify AG_BRIDGE_OVERWATCH_URL separates workspace/gallery links from media links, strips paths/creds, and falls back."""
    monkeypatch.setattr(cfg, "PASS_HASH", "a" * 64)
    monkeypatch.setenv("AG_BRIDGE_PUBLIC_URL", "https://media.example.net/strip-path")
    monkeypatch.setenv("AG_BRIDGE_OVERWATCH_URL", "https://user:secret@overwatch.example.net:8443/app/sub?q=1#frag")

    cid = "11112222-3333-4444-5555-666677778888"
    ws_url = media.build_workspace_deep_link(cid, "shot.png", scope=f"brain:{cid}", exp_ts=1_900_000_000)
    gal_url = session_gallery.sign_gallery_url(cid, exp_ts=1_900_000_000)
    med_url = media.sign_media_url(f"brain:{cid}", "shot.png", exp_ts=1_900_000_000)

    assert ws_url.startswith("https://overwatch.example.net:8443/web?") and "user:secret" not in ws_url and "/app/sub" not in ws_url
    assert gal_url.startswith("https://overwatch.example.net:8443/web/gallery/") and "user:secret" not in gal_url
    assert med_url.startswith("https://media.example.net/web/media/") and "strip-path" not in med_url

    for bad_val in ("", "ftp://bad.example.net", "not-a-url"):
        monkeypatch.setenv("AG_BRIDGE_OVERWATCH_URL", bad_val)
        assert media.build_workspace_deep_link(cid, "shot.png", exp_ts=1_900_000_000).startswith("https://media.example.net/web?")
        assert session_gallery.sign_gallery_url(cid, exp_ts=1_900_000_000).startswith("https://media.example.net/web/gallery/")


# --- 6. Nov 30 Subagent Cutover & Scrub ---


def test_step5b_nov30_subagent_cutover_and_scrub() -> None:
    """Verify repo agents/*.md cut off sunset targets and /home/ paths, emit 0 agent sunset alerts, and align handoff_templates."""
    agent_files = sorted((REPO_ROOT / "agents").glob("*.md"))
    assert len(agent_files) == 13
    for md in agent_files:
        text = md.read_text(encoding="utf-8")
        assert "/home/" not in text, f"Literal /home/ path found in {md.name}"
        if md.name.lower() == "readme.md":
            continue
        fm, _ = inventory.parse_markdown_frontmatter(text)
        tgt = str(fm.get("targetModel") or "")
        for retired in ("3.8 Flash", "Gemini 4 Argon", "GPT-OSS 120B"):
            assert retired not in tgt, f"Retired targetModel {retired!r} found in {md.name}: {tgt!r}"

    alerts = usage_calibrator.evaluate_calibrator_alerts(today_iso="2026-11-28", config_dir=REPO_ROOT)
    assert not any(a.get("code") == "MODEL_SUNSET" and "agents" in (a.get("sources") or []) for a in alerts)

    from agy_nexus import handoff_templates
    footer = handoff_templates.build_execution_lifecycle_footer("plan", "feature_update", "Feature update")
    existing = handoff_templates.build_existing_session_lifecycle_text("plan", "feature_update", "Feature update", "Proceed")
    assert '`gemini-surgeon` (`targetModel: "Gemini 4 Hydrogen"`' in footer
    assert '`gemini-specialist` (`targetModel: "Gemini 4 Neon"`' in footer
    assert "gemini-surgeon (Gemini 4 Hydrogen," in existing
    assert "gemini-specialist (Gemini 4 Neon," in existing
