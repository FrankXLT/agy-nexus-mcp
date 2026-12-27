"""tests/test_v48b2_notifications_and_settings_tabs.py — AGY-Nexus v4.8B-2 Notifications, Push, Webhooks & Settings Tabs."""
from __future__ import annotations

import asyncio, concurrent.futures, hashlib, hmac, json, re, shutil, sqlite3, stat, subprocess, sys, time, urllib.error
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pywebpush import WebPushException

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    cloud_review, config as cfg, error_telemetry, gemini_budget, handoff_queue,
    handoff_queue_store, handoff_templates, lease_requests, notifications_web_api,
    passkey_auth, passkey_store, quota_history, relay_bus, relay_store,
    session_leases, sessions as sess_mod, tools_session, web_auth_routes,
    web_push, web_routes, webhook_notifier, wire_schemas,
)

_PHRASE = "cobalt relay notice vault"
_PID_A, _PID_B = "10000000-0000-4000-8000-000000000001", "10000000-0000-4000-8000-000000000002"
_MOCK_PROJECTS = {
    _PID_A: {"slug": "alpha-core", "name": "Alpha Core"},
    _PID_B: {"slug": "beta-platform", "name": "Beta Platform"},
}


class _TagCollector(HTMLParser):
    """Lightweight HTML tag/text collector for static DOM contract assertions."""

    def __init__(self) -> None:
        super().__init__()
        self.elements, self._stack = [], []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        rec = {"tag": tag, "attrs": {k: ("" if v is None else v) for k, v in attrs}, "text": "", "children": []}
        if self._stack:
            self._stack[-1]["children"].append(rec)
        self.elements.append(rec)
        if tag not in {"input", "meta", "link", "br", "hr"}:
            self._stack.append(rec)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i]["tag"] == tag:
                del self._stack[i:]
                break

    def handle_data(self, data: str) -> None:
        for item in self._stack:
            item["text"] += data


def _setup_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create isolated workspace, DB, config, and bg_dir without touching live user state."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir, db_file = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration", data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    ws_a, ws_b = proj_dir / _MOCK_PROJECTS[_PID_A]["slug"], proj_dir / _MOCK_PROJECTS[_PID_B]["slug"]
    for pid, ws_p in ((_PID_A, ws_a), (_PID_B, ws_b)):
        ws_p.mkdir(parents=True, exist_ok=True)
        for args in (("init",), ("config", "user.name", "Bot"), ("config", "user.email", "bot@example.com")):
            subprocess.run(["git", "-C", str(ws_p), *args], capture_output=True, check=True)
        (ws_p / "README.md").write_text(f"# {pid}\n", encoding="utf-8")
        for args in (("add", "."), ("commit", "-m", "init")):
            subprocess.run(["git", "-C", str(ws_p), *args], capture_output=True, check=True)
        (cfg_dir / "projects" / f"{pid}.json").write_text(json.dumps({"id": pid, "name": _MOCK_PROJECTS[pid]["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}), encoding="utf-8")
    conv_a = "11111111-1111-4111-8111-111111111111"
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)")
    con.execute("INSERT INTO conversation_summaries VALUES (?, 'Alpha Session', ?, 'IDLE', 8, '2026-12-02T12:00:00Z', 0, 0, ?)", (conv_a, _PID_A, json.dumps([f"file://{ws_a}"])))
    con.commit(); con.close()
    (brain_dir / conv_a).mkdir(parents=True, exist_ok=True)
    (brain_dir / conv_a / "task.md").write_text("# Alpha Session\n", encoding="utf-8")
    attrs = {"AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file, "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks", "AGY_CONFIGURATION_DIR": cfg_ws_dir, "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir, "STATE_FILE": tmp_path / "session_state.json"}
    for mod in (cfg, passkey_store, passkey_auth, web_auth_routes, session_leases, lease_requests, relay_bus, web_push, webhook_notifier, notifications_web_api, web_routes, relay_store, handoff_queue_store, quota_history, error_telemetry, tools_session, sess_mod, wire_schemas, gemini_budget):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(cfg, "PASS_HASH", cfg.normalize_phrase(_PHRASE))
    monkeypatch.setattr(cfg, "PATH_SECRET", "v48b2-path-secret")
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", _PHRASE)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    monkeypatch.setattr(cfg, "SESSION_STATE", {"unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [], "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0, "session_workspace_map": {}, "session_workspace_uris_map": {}, "session_project_map": {}, "session_project_name_map": {}, "session_title_map": {}})
    relay_bus._SUBSCRIBERS.clear(); lease_requests._WAITERS.clear(); web_routes._STATS_CACHE.clear()
    return {"bg": bg_dir, "cfg": cfg_dir, "ws_a": ws_a, "conv_a": conv_a, "pid_a": _PID_A, "pid_b": _PID_B}


def _run_web_req(path: str, *, method: str = "GET", headers: list[tuple[bytes, bytes]] | None = None, body: bytes = b"", raw_qs: str = "", client: tuple[str, int] = ("127.0.0.1", 50000)) -> tuple[bool, int, dict[str, str], bytes]:
    """Execute one ASGI HTTP request through web_routes.handle_web_request."""
    hdrs, sent, body_sent = headers or [], [], False
    scope = {"type": "http", "method": method, "path": path, "scheme": "http", "client": client, "headers": hdrs, "query_string": raw_qs.encode("latin-1")}
    async def receive() -> dict[str, Any]:
        nonlocal body_sent
        if body_sent: return {"type": "http.disconnect"}
        body_sent = True
        return {"type": "http.request", "body": body, "more_body": False}
    async def send(msg: dict[str, Any]) -> None: sent.append(msg)
    handled = asyncio.run(web_routes.handle_web_request(scope, receive, send, WEB_DIR, path.rstrip("/"), method, hdrs, raw_qs=raw_qs))
    if not sent: return handled, 0, {}, b""
    start = next(m for m in sent if m["type"] == "http.response.start")
    return handled, int(start["status"]), {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


def _run_node_cjs(tmp_path: Path, filename: str, script_body: str) -> dict[str, Any]:
    """Run a self-contained Node CommonJS VM harness and return parsed JSON stdout."""
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for v4.8B-2 frontend VM tests"
    runner = tmp_path / filename; runner.write_text(script_body, encoding="utf-8")
    proc = subprocess.run([node_bin, str(runner)], capture_output=True, text=True, check=False, timeout=15)
    assert proc.returncode == 0, f"Node harness {filename} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


# --- 1. Four-Tab Settings DOM & Clean Labels ---


def _descendant_ids(node: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for ch in node["children"]:
        if ch["attrs"].get("id"):
            out.add(ch["attrs"]["id"])
        out.update(_descendant_ids(ch))
    return out


def test_v48b2_settings_four_tabs_dom_and_css() -> None:
    html_text = (V9_DIR / "index.html").read_text(encoding="utf-8")
    parser = _TagCollector()
    parser.feed(html_text)
    by_id = {el["attrs"]["id"]: el for el in parser.elements if el["attrs"].get("id")}
    assert "v9SettingsTablist" not in by_id
    tablist = by_id["v9DrawerNavTabs"]
    assert tablist["attrs"].get("role") == "tablist" and tablist["attrs"].get("aria-orientation") == "vertical"
    groups = [c for c in tablist["children"] if "v9-rail-group" in c["attrs"].get("class", "").split()]
    picker = by_id["v9OverlaySectionPicker"]
    optgroups = [c for c in picker["children"] if c["tag"] == "optgroup"]
    assert len(groups) == 3 and len(optgroups) == 3
    tabs: list[dict[str, Any]] = []
    grouped_pairs: list[tuple[str, list[tuple[str, str]]]] = []
    for grp in groups:
        grp_label = next(c["text"] for c in grp["children"] if "v9-rail-group-label" in c["attrs"].get("class", "").split()).strip()
        grp_tabs = [c for c in grp["children"] if c["tag"] == "button" and c["attrs"].get("role") == "tab"]
        tabs.extend(grp_tabs)
        grouped_pairs.append((grp_label, [(t["attrs"].get("data-drawer-tab", ""), re.sub(r"\s+", " ", t["text"]).strip()) for t in grp_tabs]))
    assert [g[0] for g in grouped_pairs] == ["Account and Access", "Settings", "System and Community"]
    assert len(tabs) == 9
    picker_pairs = [(og["attrs"].get("label", ""), [(opt["attrs"].get("value", ""), re.sub(r"\s+", " ", opt["text"]).strip()) for opt in og["children"] if opt["tag"] == "option"]) for og in optgroups]
    assert grouped_pairs == picker_pairs
    for idx, tab in enumerate(tabs):
        panel = by_id[tab["attrs"].get("aria-controls", "")]
        is_profile = idx == 0 and tab["attrs"].get("data-drawer-tab") == "profile"
        assert panel["attrs"].get("role") == "tabpanel" and panel["attrs"].get("aria-labelledby") == tab["attrs"]["id"]
        assert tab["attrs"].get("aria-selected") == ("true" if is_profile else "false") and tab["attrs"].get("tabindex") == ("0" if is_profile else "-1")
        assert ("hidden" in panel["attrs"]) is (not is_profile)
    assert "v9SettingsUpdateCheck" in _descendant_ids(by_id["v9DrawerPanelAbout"])
    assert "v9SettingsUpdateCheck" not in _descendant_ids(by_id["v9SettingsPanelBudget"])
    s_idx = html_text.index('<dialog id="v9ProfileDrawer"')
    dlg_slice = html_text[s_idx:html_text.index("</dialog>", s_idx)]
    assert 'id="v9DrawerNavTabs"' in dlg_slice and 'id="v9SettingsTablist"' not in dlg_slice
    assert "v9-dialog-ftr" not in dlg_slice and "v9SettingsDoneBtn" not in dlg_slice
    assert "(d2)" not in dlg_slice and "(d3)" not in dlg_slice and "v9SettingsBudgetSaved" in by_id
    assert "v9TabRelay" not in by_id and "v9TabWorkspace" not in by_id
    for tab_id, label in (("v9TabAnalytics", "Analytics"), ("v9TabBilling", "Billing Metrics"), ("v9TabHandoffs", "Handoffs"), ("v9TabRelays", "Relays"), ("v9TabDocs", "Docs & Captures")):
        assert next(c["text"] for c in by_id[tab_id]["children"] if "v9-tab-text" in c["attrs"].get("class", "")).strip() == label
    for css_name in ("v9_settings.css", "v9_notifications.css"):
        assert "!important" not in (V9_DIR / css_name).read_text(encoding="utf-8")


# --- 2. WAI-ARIA Tab Navigation, Human Transports & Lease Defaults JS ---

_UI_VM_JS = r"""
const fs = require("node:fs"), vm = require("node:vm"), byId = {}, allNodes = [];
function makeNode(tag, id, attrs = {}) {
  const cls = new Set((attrs.class || "").split(/\s+/).filter(Boolean)), listeners = {}, children = [], nodeAttrs = Object.assign({}, attrs);
  const n = {
    tagName: tag.toUpperCase(), _id: id || "", _txt: nodeAttrs.text || "", children, parentNode: null, dataset: {}, style: {},
    value: nodeAttrs.value || "", checked: Boolean(nodeAttrs.checked), disabled: false, hidden: Boolean(nodeAttrs.hidden), open: false,
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))) },
    setAttribute: (k, v) => { nodeAttrs[k] = String(v); if (k === "id") n.id = String(v); }, getAttribute: (k) => (k in nodeAttrs ? String(nodeAttrs[k]) : null), removeAttribute: (k) => { delete nodeAttrs[k]; },
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); }, dispatchEvent: (ev) => { (listeners[ev.type] || []).forEach((fn) => fn(ev)); },
    appendChild: (c) => { if (c) { c.parentNode = n; children.push(c); } return c; }, append: (...a) => a.forEach((c) => n.appendChild(c)), insertBefore: (c) => n.appendChild(c),
    focus: () => { ctx.document.activeElement = n; }, showModal: () => { n.open = true; }, close: () => { n.open = false; },
    closest: (sel) => (sel.includes("hidden") && (n.hidden || cls.has("hidden")) ? n : null), querySelector: (sel) => n.querySelectorAll(sel)[0] || null,
    querySelectorAll: (sel) => {
      const out = [];
      (function walk(cur) { for (const ch of cur.children) { if (sel.includes('[role="tab"]') ? ch.getAttribute("role") === "tab" : sel.includes("[data-v9-lease-action]") ? ch.getAttribute("data-v9-lease-action") !== null : sel.includes("[data-v9-trigger]") ? ch.getAttribute("data-v9-trigger") !== null : sel.includes("button") ? ["BUTTON", "INPUT", "SELECT"].includes(ch.tagName) : false) out.push(ch); walk(ch); } })(n);
      return out;
    },
  };
  Object.defineProperty(n, "id", { get: () => n._id, set: (v) => { n._id = String(v || ""); if (n._id) byId[n._id] = n; } });
  Object.defineProperty(n, "textContent", { get: () => n._txt, set: (v) => { n._txt = String(v ?? ""); if (n._txt === "") children.length = 0; } });
  Object.defineProperty(n, "className", { get: () => Array.from(cls).join(" "), set: (v) => { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); } });
  if (id) byId[id] = n; allNodes.push(n); return n;
}
const dlg = makeNode("dialog", "v9SettingsDialog"), tablist = makeNode("div", "v9SettingsTablist", { role: "tablist" });
const tabs = [["v9SettingsTabAppearance", "appearance", "v9SettingsPanelAppearance", true], ["v9SettingsTabSecurity", "security", "v9SettingsPanelSecurity", false], ["v9SettingsTabNotifications", "notifications", "v9SettingsPanelNotifications", false], ["v9SettingsTabBudget", "budget", "v9SettingsPanelBudget", false]].map(([tid, key, pid, sel]) => {
  const b = makeNode("button", tid, { role: "tab", "data-v9-settings-tab": key, "aria-controls": pid, "aria-selected": sel ? "true" : "false", tabindex: sel ? "0" : "-1" });
  tablist.appendChild(b); dlg.appendChild(makeNode("div", pid, { role: "tabpanel", "aria-labelledby": tid, hidden: !sel })); return b;
});
dlg.appendChild(tablist);
byId.v9SettingsPanelSecurity.append(makeNode("section", "v9SettingsPasskeysMount", { class: "hidden" }), makeNode("div", "v9SecurityLockedHint"));
byId.v9SettingsPanelNotifications.appendChild(makeNode("section", "v9SettingsNotificationsMount"));
["v9SettingsLimit5h", "v9SettingsLimit7d", "v9SettingsBudgetSaveBtn", "v9SettingsBudgetSaved", "v9SettingsBudgetErr", "v9SettingsBtn", "v9SettingsCloseBtn", "v9SettingsUpdateCheck", "v9SettingsUpdateStatus"].forEach((id) => makeNode("div", id));
const appDlg = makeNode("dialog", "v9LeaseApprovalDialog"), approveBtn = makeNode("button", "app4", { "data-v9-lease-action": "approve", "data-v9-lease-hours": "4" }), scopeSel = makeNode("select", "v9ApprovalScopeSelect", { value: "read_handoff" });
["v9ApprovalMatchCode", "v9ApprovalProject", "v9ApprovalSession", "v9ApprovalChatLabel", "v9ApprovalReason", "v9ApprovalExpiry", "v9ApprovalStatus", "v9ApprovalCloseBtn"].forEach((id) => appDlg.appendChild(makeNode("span", id)));
appDlg.append(scopeSel, approveBtn);
const fetchCalls = [], store = {};
const ctx = vm.createContext({
  console, setTimeout, clearTimeout, setInterval, clearInterval, URLSearchParams, TextDecoder, CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o?.detail; } },
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  location: { pathname: "/web/", search: "", hash: "", assign: () => {} }, navigator: { platform: "Linux" },
  document: { readyState: "complete", activeElement: null, documentElement: makeNode("html"), getElementById: (id) => byId[id] || null, querySelector: (sel) => (sel.includes("v9SettingsPanelSecurity") ? byId.v9SettingsPanelSecurity : null), querySelectorAll: () => [], createElement: (t) => makeNode(t), addEventListener: () => {} },
  fetch: async (url, init) => {
    const opts = init || {}; fetchCalls.push({ url, method: opts.method || "GET", headers: opts.headers || {}, body: opts.body ? JSON.parse(opts.body) : null });
    if (url.includes("/web/api/notifications/events")) return { ok: true, status: 200, text: async () => "event: snapshot\ndata: " + JSON.stringify({ frame_v: 1, notices: [], pending_lease_requests: [{ request_id: "lreq_abc", match_code: "W7K9", caller_project: "praxis", project_name: "Nexus", session_title: "Alpha", reason: "Debug", remaining_s: 120 }] }) + "\n\n" };
    if (url.includes("/web/api/notifications/config")) return { ok: true, status: 200, json: async () => ({ ok: true, triggers: { lease_approval: true, build_status: true, relay_mention: true, quota_alert: true, stream_drop_spike: true }, push: { public_key: "BPub", subscriptions: [] }, webhook: { enabled: false, url: "" } }) };
    if (url.includes("/web/api/leases/defaults")) return { ok: true, status: 200, json: async () => ({ ok: true, max_duration_hours: 8, revisit_seconds: 7200, allowed_hours: [1, 2, 4, 8, 12], allowed_revisit_seconds: [1800, 3600, 7200, 14400] }) };
    if (url.includes("/web/api/leases")) return { ok: true, status: 200, json: async () => ({ ok: true, leases: [], allowed_hours: [1, 2, 4, 8, 12], allowed_revisit_seconds: [1800, 3600, 7200, 14400], default_max_hours: 4, default_revisit_seconds: 3600 }) };
    if (url.includes("/web/api/auth/passkeys")) return { ok: true, status: 200, json: async () => ({ ok: true, passkeys: [] }) };
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  },
});
ctx.window = ctx; ctx.globalThis = ctx;
for (const f of __JS_FILES__) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
(async () => {
  const V9 = ctx.V9; V9.state = { sessionUnlocked: true, passphrase: "secret-phrase", bundle: { gemini_api_budget: { windows: { "5h": { limit_usd: 9 }, "7d": { limit_usd: 25 } } } } };
  V9.authHeaders = (ex) => Object.assign({}, ex || {}, V9.state.passphrase ? { "X-Nexus-Passphrase": V9.state.passphrase } : {});
  const hooks = { pk: 0, notif: 0 }, origPk = V9.Passkeys.refresh;
  V9.Passkeys.refresh = (...a) => { hooks.pk++; return origPk(...a); }; V9.Notifications.refreshConfig = () => { hooks.notif++; return V9.Notifications.syncSettingsSection(); };
  V9.Settings.openDialog("appearance"); tabs[0].focus();
  tablist.dispatchEvent({ type: "keydown", key: "ArrowRight", target: tabs[0], preventDefault: () => {} });
  const r1 = { secSel: tabs[1].getAttribute("aria-selected"), secIdx: tabs[1].getAttribute("tabindex"), appHidden: byId.v9SettingsPanelAppearance.hidden, secHidden: byId.v9SettingsPanelSecurity.hidden };
  tablist.dispatchEvent({ type: "keydown", key: "ArrowRight", target: tabs[1], preventDefault: () => {} });
  const r2 = { notifSel: tabs[2].getAttribute("aria-selected"), notifHidden: byId.v9SettingsPanelNotifications.hidden };
  tablist.dispatchEvent({ type: "keydown", key: "End", target: tabs[2], preventDefault: () => {} });
  const endRes = { budSel: tabs[3].getAttribute("aria-selected"), bud5h: byId.v9SettingsLimit5h.value, bud7d: byId.v9SettingsLimit7d.value, has28d: "v9SettingsLimit28d" in byId };
  tablist.dispatchEvent({ type: "keydown", key: "Home", target: tabs[3], preventDefault: () => {} });
  const homeSel = tabs[0].getAttribute("aria-selected");
  tablist.dispatchEvent({ type: "keydown", key: "ArrowLeft", target: tabs[0], preventDefault: () => {} });
  const leftWrapSel = tabs[3].getAttribute("aria-selected");
  await new Promise((r) => setTimeout(r, 30));
  const headingText = allNodes.find((n) => n.tagName === "H3" && n.textContent.includes("Session Leases"))?.textContent || "";
  byId.v9LeaseDefaultMaxSelect.value = "8"; byId.v9LeaseDefaultRevisitSelect.value = "7200";
  await V9.Passkeys.saveLeaseDefaults(); V9.Notifications.startSSE(); await new Promise((r) => setTimeout(r, 30));
  const triggers = byId.v9SettingsNotificationsMount.querySelectorAll("[data-v9-trigger]").map((n) => n.getAttribute("data-v9-trigger"));
  const modalState = { open: appDlg.open, code: byId.v9ApprovalMatchCode.textContent, scope: scopeSel.value };
  approveBtn.dispatchEvent({ type: "click" }); await new Promise((r) => setTimeout(r, 20));
  V9.Notifications.openApprovalModal({ request_id: "lreq_rh", match_code: "R9H2", caller_project: "praxis", project_name: "Nexus", session_title: "Alpha", reason: "Handoff", remaining_s: 120, scope: "read_handoff" }, true);
  const handoffModalScope = scopeSel.value;
  approveBtn.dispatchEvent({ type: "click" }); await new Promise((r) => setTimeout(r, 20)); V9.Notifications.stopSSE();
  console.log(JSON.stringify({ transports: ["internal", "hybrid", "usb", "other"].map((t) => V9.Passkeys.formatTransportLabel(t)), r1, r2, endRes, homeSel, leftWrapSel, hooks, headingText, triggers, modalState, handoffModalScope, sseHdr: fetchCalls.find((c) => c.url.includes("/web/api/notifications/events"))?.headers?.["X-Nexus-Passphrase"] || "", defaultsPost: fetchCalls.find((c) => c.url.includes("/web/api/leases/defaults") && c.method === "POST")?.body || null, respondPost: fetchCalls.find((c) => c.url.includes("/web/api/leases/requests/lreq_abc/respond"))?.body || null, respondPostHandoff: fetchCalls.find((c) => c.url.includes("/web/api/leases/requests/lreq_rh/respond"))?.body || null }));
})();
"""


def test_v48b2_settings_tabs_passkeys_notifications_js(tmp_path: Path) -> None:
    notif_src = (V9_DIR / "v9_notifications.js").read_text(encoding="utf-8")
    assert "EventSource" not in notif_src and "innerHTML" not in notif_src
    js_files = [str(V9_DIR / n) for n in ("v9_settings.js", "v9_passkeys.js", "v9_notifications.js")]
    res = _run_node_cjs(tmp_path, "v48b2_ui.cjs", _UI_VM_JS.replace("__JS_FILES__", json.dumps(js_files)))
    assert res["transports"] == ["This device", "Cross-device QR", "Security key", "Passkey"]
    assert res["r1"] == {"secSel": "true", "secIdx": "0", "appHidden": True, "secHidden": False}
    assert res["r2"] == {"notifSel": "true", "notifHidden": False}
    assert res["endRes"] == {"budSel": "true", "bud5h": "9", "bud7d": "25", "has28d": False}
    assert res["homeSel"] == "true" and res["leftWrapSel"] == "true"
    assert res["hooks"]["pk"] >= 1 and res["hooks"]["notif"] >= 1
    assert "(nxl_)" not in res["headingText"] and "(NXL_)" not in res["headingText"]
    assert res["triggers"] == ["lease_approval", "build_status", "relay_mention", "quota_alert", "stream_drop_spike"]
    assert res["modalState"] == {"open": True, "code": "W7K9", "scope": "read_only"}
    assert res["handoffModalScope"] == "read_handoff"
    assert res["sseHdr"] == "secret-phrase"
    assert res["defaultsPost"] == {"max_duration_hours": 8, "revisit_seconds": 7200}
    assert res["respondPost"] == {"action": "approve", "duration_hours": 4, "scope": "read_only"}
    assert res["respondPostHandoff"] == {"action": "approve", "duration_hours": 4, "scope": "read_handoff"}


# --- 3. Service Worker (`web/sw.js` Node VM) ---


def test_v48b2_service_worker_push_and_sanitization(tmp_path: Path) -> None:
    script = f"""
const fs = require("node:fs"), vm = require("node:vm"), handlers = {{}}, shown = [], opened = [], posted = [], fetches = [];
let fetchOk = true, clientsList = [];
const ctx = vm.createContext({{
  URL, URLSearchParams, console, Promise, Set,
  caches: {{ open: async () => ({{ put: async () => {{}} }}), keys: async () => [], delete: async () => true, match: async () => null }},
  fetch: async (url, init) => {{ fetches.push({{ url, method: init?.method || "GET", body: init?.body ? JSON.parse(init.body) : null }}); return {{ ok: fetchOk, status: fetchOk ? 200 : 500 }}; }},
  self: {{
    location: {{ origin: "http://127.0.0.1:47200", pathname: "/web/sw.js" }}, skipWaiting: () => {{}},
    clients: {{ claim: async () => {{}}, matchAll: async () => clientsList, openWindow: async (u) => {{ opened.push(u); return {{ postMessage: (m) => posted.push(m) }}; }} }},
    registration: {{ showNotification: async (t, o) => {{ shown.push({{ t, o }}); }} }}, addEventListener: (ev, fn) => {{ handlers[ev] = fn; }},
  }},
}});
vm.runInContext(fs.readFileSync({json.dumps(str(WEB_DIR / "sw.js"))}, "utf8"), ctx);
(async () => {{
  const waits = [];
  handlers.push({{ data: {{ json: () => ({{ event: "lease_approval", title: "Approve Lease", data: {{ event: "lease_approval", request_id: "lreq_1", match_code: "A2B3" }} }}) }}, waitUntil: (p) => waits.push(p) }});
  await Promise.all(waits.splice(0));
  fetchOk = true; clientsList = [{{ url: "http://127.0.0.1:47200/web/", focus: async () => {{}}, postMessage: (m) => posted.push(m) }}];
  handlers.notificationclick({{ action: "approve_4h", notification: {{ close: () => {{}}, data: {{ request_id: "lreq_1" }} }}, waitUntil: (p) => waits.push(p) }});
  await Promise.all(waits.splice(0));
  fetchOk = false; clientsList = [];
  handlers.notificationclick({{ action: "deny", notification: {{ close: () => {{}}, data: {{ request_id: "lreq_2" }} }}, waitUntil: (p) => waits.push(p) }});
  await Promise.all(waits.splice(0));
  handlers.notificationclick({{ action: "", notification: {{ close: () => {{}}, data: {{ url: "https://evil.example/steal?x=1" }} }}, waitUntil: (p) => waits.push(p) }});
  await Promise.all(waits.splice(0));
  console.log(JSON.stringify({{ shown, fetches, posted, opened }}));
}})();
"""
    res = _run_node_cjs(tmp_path, "v48b2_sw.cjs", script)
    assert [a["action"] for a in res["shown"][0]["o"]["actions"]] == ["approve_4h", "deny"]
    assert res["fetches"][0] == {"url": "/web/api/leases/requests/lreq_1/respond", "method": "POST", "body": {"action": "approve", "duration_hours": 4}}
    assert res["posted"][0] == {"type": "nexus:lease_resolved", "request_id": "lreq_1", "status": "APPROVED"}
    assert res["opened"] == ["/web/approve?lease_request=lreq_2", "/web"]


# --- 4. relay_bus, Event Hooks & File Permissions ---


def test_v48b2_relay_bus_and_event_hooks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    bg, cfg_dir, pid_a, pid_b = env["bg"], env["cfg"], env["pid_a"], env["pid_b"]
    slug_b = _MOCK_PROJECTS[pid_b]["slug"]

    assert relay_bus.TRIGGER_KEYS == ("lease_approval", "build_status", "relay_mention", "quota_alert", "stream_drop_spike")
    assert len(relay_bus.TRIGGER_KEYS) == 5
    for idx, trig in enumerate(relay_bus.TRIGGER_KEYS):
        assert relay_bus.publish_event(trig, f"Title {trig}", "body", dedupe_key=f"d_{idx}", bg_dir=bg, dispatch_async=False, now=1000.0 + idx)["skipped"] is False
    assert stat.S_IMODE((bg / "relay_notices.json").stat().st_mode) == 0o600

    relay_bus.update_notification_prefs({"build_status": False}, bg_dir=bg)
    assert stat.S_IMODE((bg / "notification_prefs.json").stat().st_mode) == 0o600
    assert relay_bus.publish_event("build_status", "Gated", bg_dir=bg, dispatch_async=False)["reason"] == "trigger_disabled"
    relay_bus.update_notification_prefs({"build_status": True}, bg_dir=bg)

    assert relay_bus.publish_event("relay_mention", "Cool1", dedupe_key="cool", cooldown_s=30, bg_dir=bg, dispatch_async=False, now=2000.0)["skipped"] is False
    assert relay_bus.publish_event("relay_mention", "Cool2", dedupe_key="cool", cooldown_s=30, bg_dir=bg, dispatch_async=False, now=2010.0)["reason"] == "cooldown"
    assert relay_bus.publish_event("relay_mention", "Cool3", dedupe_key="cool", cooldown_s=30, bg_dir=bg, dispatch_async=False, now=2031.0)["skipped"] is False

    with pytest.raises(ValueError):
        relay_bus.publish_event("telemetry_refresh", "Retired", dedupe_key="tref", bg_dir=bg, dispatch_async=False, now=2500.0)
    with pytest.raises(ValueError):
        relay_bus.update_notification_prefs({"telemetry_refresh": True}, bg_dir=bg)

    prefs_path = bg / "notification_prefs.json"
    prefs_path.write_text(json.dumps({"version": 1, "triggers": {**{k: True for k in relay_bus.TRIGGER_KEYS}, "quota_alert": False, "telemetry_refresh": True}}), encoding="utf-8")
    norm_prefs = relay_bus.get_notification_prefs(bg_dir=bg)
    assert tuple(norm_prefs.keys()) == relay_bus.TRIGGER_KEYS and "telemetry_refresh" not in norm_prefs and norm_prefs["quota_alert"] is False
    relay_bus.update_notification_prefs({"quota_alert": True}, bg_dir=bg)
    persisted_triggers = json.loads(prefs_path.read_text(encoding="utf-8"))["triggers"]
    assert tuple(persisted_triggers.keys()) == relay_bus.TRIGGER_KEYS and "telemetry_refresh" not in persisted_triggers

    for i in range(105):
        relay_bus.publish_event("lease_approval", f"Ring {i}", dedupe_key=f"ring_{i}", bg_dir=bg, dispatch_async=False, now=3000.0 + i)
    assert len(relay_bus.list_notices(bg_dir=bg, limit=100)) == 100

    tkt = handoff_queue.record_handoff_ticket(bg, full_markdown="# T\n", chars_written=4, repo_slug="alpha", title="Build Wave", project_id=pid_a)
    handoff_queue.mark_ticket_status(bg, tkt["handoff_id"], "COMPLETED")
    assert relay_store.post_relay_message(pid_a, kind="FYI", area="bus", summary="Direct ping", what_and_why="Check hook", to=f"@{slug_b}", config_dir=cfg_dir)["ok"] is True
    assert relay_store.post_relay_message(pid_a, kind="QUESTION", area="bus", summary="Gemini ping", what_and_why="Ask Gemini", to="@gemini", config_dir=cfg_dir)["ok"] is True

    t0 = 1_800_000_000.0
    mk_snap = lambda rem, rt: {"ls_alive": True, "google": {"bucket_5h": {"remaining_pct": rem, "reset_epoch": rt, "has_active_reset": True}}}
    for dt, rem in ((0, 50.0), (60, 15.0), (120, 95.0)):
        quota_history.record_quota_history_snapshot(mk_snap(rem, t0 + 18000), bg, now_ts=t0 + dt)
    for k in range(3):
        error_telemetry.record_error_event("api_code_review", "timeout_stream_drop", detail="stream reset", bg_dir=bg, ts=t0 + k * 60)

    recent = [(n["event"], n["data"]) for n in relay_bus.list_notices(bg_dir=bg, limit=20)]
    assert any(ev == "build_status" and d.get("handoff_id") == tkt["handoff_id"] for ev, d in recent)
    assert sum(1 for ev, _ in recent if ev == "relay_mention") >= 2
    assert any(ev == "quota_alert" and d.get("alert_kind") == "low_20" for ev, d in recent)
    assert any(ev == "quota_alert" and d.get("alert_kind") == "early_refill" for ev, d in recent)
    assert any(ev == "stream_drop_spike" and d.get("count") >= 3 for ev, d in recent)


# --- 5. Web Push & Outbound Webhook ---


def test_v48b2_web_push_and_webhook_notifier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bg = _setup_env(tmp_path, monkeypatch)["bg"]
    keys = web_push.ensure_vapid_keys(bg)
    assert "BEGIN PRIVATE KEY" in keys["private_pem"] and len(keys["public_key"]) >= 80
    assert stat.S_IMODE((bg / web_push.VAPID_FILENAME).stat().st_mode) == 0o600

    mk_sub = lambda ep: {"endpoint": ep, "keys": {"p256dh": "BTestKey123", "auth": "Auth123"}}
    for ep in ("https://push.example.com/ok", "https://push.example.com/gone", "https://push.example.com/missing", "https://push.example.com/rm"):
        web_push.upsert_subscription(mk_sub(ep), label=ep.rsplit("/", 1)[-1], bg_dir=bg)
    assert web_push.remove_subscription("https://push.example.com/rm", bg_dir=bg)["removed"] == 1

    monkeypatch.setattr(webhook_notifier.socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("93.184.216.34", 443))])
    monkeypatch.delenv("AGY_WEBHOOK_ALLOW_LAN", raising=False)

    calls: list[str] = []

    def fake_webpush(**kw: Any) -> None:
        sess = kw.get("requests_session")
        assert sess is not None and sess.trust_env is False and sess.max_redirects == 0
        ep = kw["subscription_info"]["endpoint"]
        calls.append(ep)
        if ep.endswith(("/gone", "/missing")):
            raise WebPushException("stale", response=SimpleNamespace(status_code=410 if ep.endswith("/gone") else 404))

    monkeypatch.setattr(web_push, "webpush", fake_webpush)
    res = web_push.send_push_notification({"title": "Alert", "body": "Token nxl_secret_leak", "data": {"request_id": "r1"}}, bg_dir=bg)
    assert res == {"ok": True, "sent": 1, "pruned": 2, "failed": 0} and len(calls) == 3
    assert [s["endpoint_host"] for s in web_push.list_subscriptions(bg)] == ["push.example.com"]

    for bad in ("https://127.0.0.1/h", "https://169.254.169.254/latest", "https://box.lan/h", "https://10.0.0.5/h", "https://192.168.1.50/h"):
        assert webhook_notifier.validate_webhook_target(bad, allow_lan=True, resolve_dns=False)[0] is False
    monkeypatch.setenv("AGY_WEBHOOK_ALLOW_LAN", "true")
    for lan_ok in ("http://10.0.0.5/h", "http://192.168.1.50/h", "http://box.lan/h"):
        assert webhook_notifier.validate_webhook_target(lan_ok, allow_lan=True, resolve_dns=False)[0] is True
    for still_bad in ("http://127.0.0.1/h", "http://169.254.169.254/latest"):
        assert webhook_notifier.validate_webhook_target(still_bad, allow_lan=True, resolve_dns=False)[0] is False

    monkeypatch.delenv("AGY_WEBHOOK_ALLOW_LAN", raising=False)
    webhook_notifier.save_webhook_config("https://hooks.example.com/nexus", secret="whsec_test", enabled=True, bg_dir=bg)
    monkeypatch.setattr(webhook_notifier.time, "sleep", lambda _s: None)
    seen_reqs: list[Any] = []

    class _FakeResp:
        status = 200
        def __enter__(self) -> "_FakeResp": return self
        def __exit__(self, *a: Any) -> None: pass
        def getcode(self) -> int: return 200

    class _FakeOpener:
        def open(self, req: Any, timeout: float = 5.0) -> _FakeResp:
            seen_reqs.append(req)
            if len(seen_reqs) <= 2:
                raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", None, None)
            return _FakeResp()

    monkeypatch.setattr(webhook_notifier.urllib.request, "build_opener", lambda *a: _FakeOpener())
    wh_res = webhook_notifier.send_webhook_event({"event": "build_status", "title": "Done"}, bg_dir=bg)
    assert wh_res == {"ok": True, "status": 200, "attempts": 3}
    assert seen_reqs[-1].get_header("X-nexus-signature-256") == "sha256=" + hmac.new(b"whsec_test", seen_reqs[-1].data, hashlib.sha256).hexdigest()


# --- 6. Notifications & Lease Admin HTTP Routes ---


def test_v48b2_notifications_and_lease_http_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    bg, pid_a, conv_a = env["bg"], env["pid_a"], env["conv_a"]
    auth_hdrs = [(b"x-nexus-passphrase", _PHRASE.encode("utf-8"))]

    _, st_pub, _, body_pub = _run_web_req("/web/api/push/vapid-key")
    assert st_pub == 200 and json.loads(body_pub)["public_key"] and _run_web_req("/web/api/notifications/config")[1] == 401
    _, st_unapproved, _, body_unapproved = _run_web_req("/web/api/notifications/config", headers=auth_hdrs, client=("198.51.100.77", 50000))
    assert st_unapproved == 403 and json.loads(body_unapproved)["code"] == "RECOVERY_IP_NOT_ALLOWED"

    _, st_post, _, body_post = _run_web_req(
        "/web/api/notifications/config", method="POST", headers=auth_hdrs,
        body=json.dumps({"triggers": {"build_status": False}, "webhook": {"url": "https://hooks.example.com/n", "enabled": True, "secret": "s1"}}).encode("utf-8"),
    )
    cfg_doc = json.loads(body_post)
    assert st_post == 200 and cfg_doc["triggers"] == {**{k: True for k in relay_bus.TRIGGER_KEYS}, "build_status": False} and cfg_doc["webhook"]["has_secret"] is True

    ntc = relay_bus.publish_event("quota_alert", "Low Quota", bg_dir=bg, dispatch_async=False)["notice"]
    _, st_sse, hdr_sse, body_sse = _run_web_req("/web/api/notifications/events", headers=auth_hdrs, raw_qs="once=1")
    assert st_sse == 200 and "text/event-stream" in hdr_sse["content-type"] and b"event: snapshot\n" in body_sse and ntc["id"].encode("utf-8") in body_sse

    assert _run_web_req("/web/api/notifications/dismiss", method="POST", headers=auth_hdrs, body=json.dumps({"notice_id": ntc["id"]}).encode("utf-8"))[1] == 200
    assert relay_bus.list_notices(bg_dir=bg) == []

    assert _run_web_req("/web/api/leases/defaults", headers=auth_hdrs)[1] == 200
    assert _run_web_req("/web/api/leases/defaults", method="POST", headers=auth_hdrs, body=b'{"max_duration_hours":99}')[1] == 400
    _, st_def, _, body_def = _run_web_req("/web/api/leases/defaults", method="POST", headers=auth_hdrs, body=b'{"max_duration_hours":8,"revisit_seconds":7200}')
    assert st_def == 200 and json.loads(body_def)["max_duration_hours"] == 8
    issued = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a)
    assert issued["lease"]["duration_hours"] == 8 and issued["lease"]["revisit_window_s"] == 7200

    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    (bg / "session_leases.json").unlink()
    (bg / "session_leases.json").symlink_to(outside)
    _, st_out, _, body_out = _run_web_req("/web/api/auth/logout", method="POST", headers=auth_hdrs, body=b'{"lock_leases":true}')
    assert st_out == 500 and json.loads(body_out)["code"] == "STORE_SYMLINK_REJECTED"


# --- 7. Remote Lease Approval, Schema Token Budget & Tier-0 Cloud Review ---


def test_v48b2_remote_lease_approval_budget_and_cloud_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_env(tmp_path, monkeypatch)
    bg, ws_a, conv_a = env["bg"], env["ws_a"], env["conv_a"]
    monkeypatch.setattr(lease_requests, "DEFAULT_WAIT_SECONDS", 5.0)
    monkeypatch.setattr(tools_session, "request_session_access", lambda **kw: json.dumps(lease_requests.create_and_wait_lease_request(**kw, timeout_s=5.0)))

    def _poll_and_respond(action: str) -> None:
        deadline = time.time() + 4.0
        while time.time() < deadline:
            if reqs := lease_requests.list_pending_lease_requests(bg):
                rid = reqs[0]["request_id"]
                assert len(reqs[0]["match_code"]) == 4 and any(n["event"] == "lease_approval" and n["data"].get("request_id") == rid for n in relay_bus.list_notices(bg_dir=bg))
                lease_requests.respond_lease_request(rid, action, duration_hours=4 if action == "approve" else None, bg_dir=bg)
                return
            time.sleep(0.02)
        raise AssertionError("Timed out waiting for pending lease request")

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(tools_session.unlock_sessions, request_lease_session=conv_a, caller_project="other-proj", reason="Verify")
        _poll_and_respond("approve")
        approved = json.loads(fut.result(timeout=5.0))
    assert approved["ok"] is True and approved["status"] == "APPROVED" and approved["token"].startswith("nxl_")

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(tools_session.unlock_sessions, request_lease_session=conv_a, caller_project="other-proj", reason="Deny check")
        _poll_and_respond("deny")
        denied = json.loads(fut.result(timeout=5.0))
    assert denied["ok"] is False and denied["locked"] is True and denied["status"] == "DENIED"

    budget_chk = wire_schemas.check_mcp_schema_token_budgets()
    nx = budget_chk["servers"]["agy-nexus-mcp"]
    assert budget_chk["ok"] is True and nx["tool_count"] == 15 and nx["tools_list_bytes"] <= 11500

    footer = handoff_templates.build_execution_lifecycle_footer("full", "standard", "Update auth middleware")
    step3 = footer[footer.index("3. **Audit"):]
    assert step3.index("praxis_cloud_review") < step3.index("secondary-sentinel")

    sec_dir = ws_a / "src"
    sec_dir.mkdir(exist_ok=True)
    (sec_dir / "auth_guard.py").write_text("def verify(t):\n    return t == 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(gemini_budget, "is_configured", lambda: True)
    monkeypatch.setattr(gemini_budget, "_ledger_path", lambda: bg / "gemini_api_budget.json")
    monkeypatch.setattr(gemini_budget, "acquire_start_gate", lambda: {"ok": True, "hold_id": "h1"})
    monkeypatch.setattr(gemini_budget, "settle_spend", lambda *a, **kw: 1000)
    monkeypatch.setattr(gemini_budget, "release_hold", lambda _h: None)
    mk_resp = lambda payload: {"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}], "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 50}}

    def fake_post(model_id: str, _prompt: str) -> dict[str, Any]:
        if "carbon" in model_id:
            return mk_resp({"verdict": "APPROVE_WITH_NOTES", "summary": "Carbon note", "findings": [{"severity": "medium", "file": "src/auth_guard.py", "lines": "L1-L2", "issue": "Weak check", "fix": "Use hmac"}]})
        return mk_resp({"verdict": "REQUEST_CHANGES", "summary": "Hydrogen alert", "findings": [{"severity": "high", "file": "src/auth_guard.py", "lines": "L1-L2", "issue": "Weak check", "fix": "Use hmac"}]})

    monkeypatch.setattr(cloud_review, "_post_generate", fake_post)
    dual = json.loads(cloud_review.run_cloud_review(workspace=str(ws_a)))
    assert dual["review_mode"] == "dual_cloud_api" and dual["models_used"] == ["carbon", "hydrogen"]
    assert dual["verdict"] == "REQUEST_CHANGES" and len(dual["findings"]) == 1 and dual["findings"][0]["severity"] == "high"

    monkeypatch.setattr(cloud_review, "_post_generate", lambda mid, _p: (_ for _ in ()).throw(urllib.error.URLError("timeout")) if "hydrogen" in mid else mk_resp({"verdict": "APPROVE_WITH_NOTES", "summary": "Carbon only", "findings": []}))
    partial = json.loads(cloud_review.run_cloud_review(workspace=str(ws_a)))
    assert partial["review_mode"] == "single_cloud_api_partial" and partial["models_used"] == ["carbon"]
