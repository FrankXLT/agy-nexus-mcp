#!/usr/bin/env python3
"""tests/test_v562_wave10c_smart_load_and_auth_approve.py -- Hermetic Wave 10C regression suite."""
from __future__ import annotations

import asyncio, copy, json, re, subprocess, sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, fleet_index, passkey_store, stats_slices, stats_swr, web_routes  # noqa: E402

_NODE_DOM_PRELUDE = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, ssStore = {}, lsStore = {};
const walk = (r, out = []) => { for (const c of (r && r.children) || []) { out.push(c); walk(c, out); } return out; };
function matchSimple(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const toks = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!toks || toks.join("") !== part) return false;
  return toks.every((t) => t.startsWith("#") ? n.id === t.slice(1) : (t.startsWith(".") ? n.classList.contains(t.slice(1)) : (t.startsWith("[") ? (() => { const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(t); return m && (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : n.hasAttribute(m[1])); })() : n.tagName === t.toUpperCase())));
}
const matchesSel = (n, s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchSimple(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchSimple(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev, style: {}, dataset: {},
    value: "", hidden: false, disabled: false, checked: false, open: false, isConnected: true, clientWidth: 920, clientHeight: 340, _text: "",
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    get options() { return this.children.filter((c) => c.tagName === "OPTION"); },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") node.id = s; if (k === "class") node.className = s; if (k === "value") node.value = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k in attrs; }, removeAttribute(k) { delete attrs[k]; },
    appendChild(c) { if (!c) return c; c.parentElement = node; node.children.push(c); return c; },
    append(...xs) { xs.forEach((x) => { if (x && typeof x === "object") node.appendChild(x); }); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { const o = Object.assign({ target: node, currentTarget: node, preventDefault() {}, stopPropagation() {} }, e || {}); (ev[o.type] || []).forEach((f) => f(o)); },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; },
    showModal() { node.open = true; }, close() { node.open = false; },
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), head = mkEl("head", "v9Head"), docEl = mkEl("html", "");
docEl.appendChild(head); docEl.appendChild(body);
const document = {
  documentElement: docEl, head, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  querySelectorAll: (s) => walk(docEl).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
};
const mkStore = (o) => ({ get length() { return Object.keys(o).length; }, key: (i) => Object.keys(o)[i] ?? null, getItem: (k) => (k in o ? o[k] : null), setItem: (k, v) => { o[k] = String(v); }, removeItem: (k) => { delete o[k]; } });
const ctx = {
  URL, URLSearchParams, Intl, TextEncoder, TextDecoder, console, process, setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {},
  requestAnimationFrame: (cb) => { cb(); return 1; }, cancelAnimationFrame: () => {}, assert: require("node:assert/strict"),
  localStorage: mkStore(lsStore), sessionStorage: mkStore(ssStore),
  location: { search: "", hash: "#analytics", pathname: "/web/v9/", hostname: "localhost", origin: "http://localhost", assign() {} },
  history: { replaceState() {} }, innerWidth: 1440, innerHeight: 900, document,
  addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); }, removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); },
};
ctx.window = ctx.globalThis = ctx.ctx = ctx; ctx.body = body; ctx.V9 = ctx.AgyV9 = { state: {} };
ctx.seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
vm.createContext(ctx);
"""


def _run_node(script_body: str, *, with_dom: bool = True) -> dict[str, Any]:
    if with_dom:
        full_js = (
            f"{_NODE_DOM_PRELUDE}\n"
            f"const loadV9 = (f) => vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR))} + '/' + f, 'utf8'), ctx);\n"
            f"ctx.loadV9 = loadV9;\n"
            f"vm.runInContext('(async () => {{\\n' + {json.dumps(script_body)} + '\\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});', ctx);\n"
        )
    else:
        full_js = f"(async () => {{\n{script_body}\n}})().catch((e) => {{ console.error(e && e.stack ? e.stack : e); process.exit(1); }});"
    proc = subprocess.run(["node", "-e", full_js], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_wave10c_web_sessions_restart_persistence_and_kill_switch(tmp_path: Path, monkeypatch: Any) -> None:
    """Track 1: web_sessions.json persists HMAC key & sessions across restart until TTL or revoke_all_web_sessions."""
    monkeypatch.setattr(cfg, "PATH_SECRET", "")
    monkeypatch.setattr(cfg, "AGY_BG_DIR", str(tmp_path))
    now_box = [1_700_000_000.0]
    monkeypatch.setattr(passkey_store.time, "time", lambda: now_box[0])

    issued = passkey_store.issue_web_session(bg_dir=tmp_path, is_https=False, credential_id="cred-passkey-1", ttl_seconds=600)
    assert issued["ok"] is True and issued["auth_method"] == "passkey"
    raw_doc = json.loads((tmp_path / "web_sessions.json").read_text(encoding="utf-8"))
    assert len(raw_doc["hmac_key"]) >= 64 and issued["session_id"] in raw_doc["sessions"]

    cookie_hdr = {"cookie": f"{passkey_store.SESSION_COOKIE_NAME}={issued['cookie_value']}"}
    now_box[0] += 120.0
    verified = passkey_store.verify_web_session_cookie(bg_dir=tmp_path, headers=cookie_hdr)
    assert verified is not None and verified["valid"] is True and verified["session_id"] == issued["session_id"]

    assert passkey_store.revoke_all_web_sessions(bg_dir=tmp_path)["revoked_count"] == 1
    assert passkey_store.verify_web_session_cookie(bg_dir=tmp_path, headers=cookie_hdr) is None

    issued2 = passkey_store.issue_web_session(bg_dir=tmp_path, is_https=False, credential_id="cred-passkey-1", ttl_seconds=120)
    hdr2 = {"cookie": f"{passkey_store.SESSION_COOKIE_NAME}={issued2['cookie_value']}"}
    assert passkey_store.verify_web_session_cookie(bg_dir=tmp_path, headers=hdr2) is not None
    now_box[0] += 125.0
    assert passkey_store.verify_web_session_cookie(bg_dir=tmp_path, headers=hdr2) is None


def test_wave10c_sw_401_403_notificationclick_reprompts_and_focuses() -> None:
    """Track 1: sw.js treats 401 as Sign-in reprompt (no persisted auth_required, no same-tag close) and 403 as non-expiry open."""
    res = _run_node(
        f"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const swSrc = fs.readFileSync({json.dumps(str(WEB_DIR / "sw.js"))}, "utf8");
for (const status of [401, 403]) {{
  const listeners = {{}}, shown = [], posted = [];
  let failShow = false, allowOpen = true;
  const clients = [{{ url: "https://example.test/web/v9", focus: async () => true, postMessage: (m) => posted.push(m) }}];
  const selfObj = {{
    location: {{ origin: "https://example.test", pathname: "/web/sw.js" }}, skipWaiting() {{}},
    clients: {{ matchAll: async () => clients, openWindow: async () => (allowOpen ? {{ postMessage: (m) => posted.push(m) }} : null) }},
    registration: {{ getNotifications: async () => [], showNotification: async (title, opts) => {{ if (failShow) throw new Error("perm"); shown.push({{ title, opts }}); }} }},
    addEventListener: (ev, fn) => (listeners[ev] = listeners[ev] || []).push(fn),
  }};
  const sb = {{ URL, Set, Map, Promise, Number, String, Boolean, Math, JSON, RegExp, encodeURIComponent, Object, self: selfObj, caches: {{ open: async () => ({{}}), keys: async () => [], match: async () => null }}, fetch: async () => ({{ ok: false, status }}) }};
  vm.runInNewContext(swSrc, sb);
  const fire = async (ev, obj) => {{ const ws = []; const e = Object.assign({{}}, obj, {{ waitUntil: (p) => ws.push(Promise.resolve(p)) }}); for (const fn of listeners[ev] || []) fn(e); await Promise.all(ws); }};

  const notif = {{ tag: "nexus-lreq_auth1", data: {{ request_id: "lreq_auth1", match_code: "MC42", caller_project: "Demo" }}, closed: false, close() {{ this.closed = true; }} }};
  await fire("notificationclick", {{ action: "approve_4h", notification: notif }});
  if (status === 401) {{
    assert.strictEqual(shown.length, 1);
    assert.ok(shown[0].title.includes("Sign in required to approve lease") && shown[0].title.includes("[MC42]"), shown[0].title);
    assert.strictEqual(shown[0].opts.data.auth_required, undefined);
    assert.strictEqual(shown[0].opts.requireInteraction, true);
    assert.strictEqual(notif.closed, false);
    assert.strictEqual(JSON.stringify(posted), JSON.stringify([{{ type: "nexus:open_lease_request", request_id: "lreq_auth1", auth_required: true, requested_action: {{ action: "approve", duration_hours: 4 }}, payload: notif.data }}]));
    clients.length = 0; allowOpen = false; failShow = true;
    const notifKeep = {{ tag: "nexus-lreq_auth2", data: {{ request_id: "lreq_auth2" }}, closed: false, close() {{ this.closed = true; }} }};
    await fire("notificationclick", {{ action: "approve_4h", notification: notifKeep }});
    assert.strictEqual(notifKeep.closed, false);
  }} else {{
    assert.strictEqual(shown.length, 0);
    assert.strictEqual(notif.closed, true);
    assert.strictEqual(JSON.stringify(posted), JSON.stringify([{{ type: "nexus:open_lease_request", request_id: "lreq_auth1", payload: notif.data }}]));
  }}
}}
console.log(JSON.stringify({{ ok: true }}));
""",
        with_dom=False,
    )
    assert res["ok"] is True


def test_wave10c_notifications_and_auth_boot_401_403_recovery() -> None:
    """Track 1: v9_notifications + v9_auth_boot stash pending approve, show persistent banner, survive reset, and distinguish 409/410."""
    res = _run_node(r"""
const ov = seed("div", "v9AuthOverlay", body, "hidden"); ov.setAttribute("aria-hidden", "true");
seed("div", "v9AppShell", body);
const authStatus = seed("p", "v9AuthStatus", ov);
seed("div", "v9LiveAlertsHost", body);
const dlg = seed("dialog", "v9LeaseApprovalDialog", body);
["v9ApprovalMatchCode","v9ApprovalProject","v9ApprovalSession","v9ApprovalReason","v9ApprovalStatus","v9ApprovalChatLabel","v9ApprovalExpiry","v9ApprovalDurationRow","v9ApprovalIdleRow","v9ApprovalCoissueRow","v9ApprovalCoissueStanding","v9ApprovalCloseBtn"].forEach((id) => seed("div", id, dlg));
const sel = seed("select", "v9ApprovalScopeSelect", dlg);
["read_only","read_write","read_handoff","standing_read_only"].forEach((v) => { const o = document.createElement("option"); o.value = v; sel.appendChild(o); });
sel.value = "read_only";
const appBtn = seed("button", "v9ApprovalApproveBtn", dlg); appBtn.setAttribute("data-v9-lease-action", "approve");

const swListeners = [], toasts = [];
let nextReqs = { status: 401, ok: false, body: { error: "unauthorized" } }, nextRespond = { status: 403, ok: false, body: { error: "forbidden" } };
ctx.navigator = { serviceWorker: { addEventListener: (_t, fn) => swListeners.push(fn), controller: { postMessage() {} }, ready: Promise.resolve({ getNotifications: async () => [] }) } };
ctx.fetch = async (url) => {
  if (url.includes("/leases/requests") && !url.includes("/respond")) return { ok: nextReqs.ok, status: nextReqs.status, json: async () => nextReqs.body };
  if (url.includes("/respond")) return { ok: nextRespond.ok, status: nextRespond.status, json: async () => nextRespond.body };
  return { ok: true, status: 200, json: async () => ({ ok: true }) };
};

loadV9("v9_auth_boot.js");
loadV9("v9_notifications.js");
Object.assign(V9, {
  state: { unlocked: true, sessionUnlocked: true, demoMode: false },
  showToast: (m) => toasts.push(String(m || "")),
  handleUnauthorized: (reason) => { V9.state.unlocked = false; V9.state.sessionUnlocked = false; V9.Notifications.reset(); V9AuthBoot.showAuthOverlay(reason, { authRequired: true }); },
});

V9.Notifications.handleDeepLinkLease("lreq_401a", { match_code: "MC77", project_name: "Alpha" });
await new Promise((r) => setTimeout(r, 10));
assert.strictEqual(JSON.parse(sessionStorage.getItem("agy_pending_approve_req")).request_id, "lreq_401a");
assert.ok(!toasts.some((t) => /already (approved|resolved) or expired/i.test(t)));
assert.ok(!ov.classList.contains("hidden"));
assert.strictEqual(authStatus.getAttribute("data-persistent"), "1");
assert.strictEqual(authStatus.getAttribute("role"), "alert");
assert.ok(authStatus.textContent.includes("Session expired") && authStatus.textContent.includes("[MC77]"));

V9.Notifications.reset(); V9AuthBoot.setAuthStatus("transient noise");
assert.ok(sessionStorage.getItem("agy_pending_approve_req"));
assert.strictEqual(authStatus.getAttribute("data-persistent"), "1");
assert.ok(authStatus.textContent.includes("[MC77]"));

V9.state.unlocked = true; V9.state.sessionUnlocked = true; V9.Notifications.clearPendingApprove();
V9.Notifications.openApprovalModal({ request_id: "lreq_403r", match_code: "MC88", project_name: "Beta", remaining_s: 300 }, true);
appBtn.click();
await new Promise((r) => setTimeout(r, 10));
assert.strictEqual(JSON.parse(sessionStorage.getItem("agy_pending_approve_req")).request_id, "lreq_403r");
assert.ok(authStatus.textContent.includes("Session expired") && authStatus.textContent.includes("[MC88]"));
assert.ok(!toasts.some((t) => /already (approved|resolved) or expired/i.test(t)));

V9.state.unlocked = true; V9.state.sessionUnlocked = true;
V9.Notifications.handlePendingDeepLink();
await new Promise((r) => setTimeout(r, 10));
assert.ok(sessionStorage.getItem("agy_pending_approve_req"));

V9.state.unlocked = true; V9.state.sessionUnlocked = true;
nextReqs = { status: 200, ok: true, body: { ok: true, requests: [{ request_id: "lreq_403r", match_code: "MC88", project_name: "Beta", remaining_s: 300 }] } };
V9.Notifications.handlePendingDeepLink();
await new Promise((r) => setTimeout(r, 10));
assert.strictEqual(dlg.open, true);
assert.strictEqual(document.getElementById("v9ApprovalMatchCode").textContent, "MC88");
assert.strictEqual(sessionStorage.getItem("agy_pending_approve_req"), null);

nextRespond = { status: 409, ok: false, body: { error: "conflict", code: "REQUEST_ALREADY_RESOLVED" } };
appBtn.click();
await new Promise((r) => setTimeout(r, 10));
assert.ok(document.getElementById("v9ApprovalStatus").textContent.includes("Already approved or resolved"));

V9.Notifications.openApprovalModal({ request_id: "lreq_410x", match_code: "MC10", remaining_s: 300 }, true);
nextRespond = { status: 410, ok: false, body: { error: "gone", code: "REQUEST_EXPIRED" } };
appBtn.click();
await new Promise((r) => setTimeout(r, 10));
assert.ok(document.getElementById("v9ApprovalStatus").textContent.includes("Request expired"));
V9.Notifications.closeApprovalModal(false);

nextReqs = { status: 200, ok: true, body: { ok: true, requests: [{ request_id: "lreq_flat", match_code: "FL99", remaining_s: 300 }] } };
swListeners.forEach((fn) => fn({ data: { type: "nexus:notification_click", payload: { request_id: "lreq_flat", match_code: "FL99" } } }));
await new Promise((r) => setTimeout(r, 10));
assert.strictEqual(dlg.open, true);
assert.strictEqual(document.getElementById("v9ApprovalMatchCode").textContent, "FL99");
console.log(JSON.stringify({ ok: true }));
""")
    assert res["ok"] is True


def _sample_stats_bundle() -> dict[str, Any]:
    dates_1h = [f"2026-12-{d:02d} {h:02d}:00" for d in (1, 2) for h in range(0, 24, 6)]
    vals, toks, costs = [10, 20, 30, 40, 15, 25, 35, 45], [1000, 2000, 3000, 4000, 1500, 2500, 3500, 4500], [0.1, 0.2, 0.3, 0.4, 0.15, 0.25, 0.35, 0.45]
    return {
        "period": {"key": "current_month", "timeframe": "month", "horizon_mode": "to_date", "start_date": "2026-12-01", "end_date": "2026-12-02", "total_days": 30},
        "velocity_series": {"dates": dates_1h, "step_hours": 1, "values": vals, "token_values": toks, "cost_values": costs},
        "model_series": {"dates": dates_1h, "step_hours": 1, "keys": ["hydrogen", "opus"], "layers": {"hydrogen": vals, "opus": [2] * 8}, "token_layers": {"hydrogen": toks, "opus": [200] * 8}, "cost_layers": {"hydrogen": costs, "opus": [0.02] * 8}},
        "subagent_series": {"dates": dates_1h, "step_hours": 1, "keys": ["gemini-surgeon"], "layers": {"gemini-surgeon": vals}},
        "workspace_series": {"dates": dates_1h, "step_hours": 1, "keys": ["p1"], "layers": {"p1": vals}},
        "project_hierarchy": {
            "dates": dates_1h, "step_hours": 1,
            "top_projects": [{"project_id": "p1", "steps_series": list(vals), "tokens_series": list(toks), "cost_series": list(costs), "sessions": [{"session_id": "s1", "steps_series": list(vals), "tokens_series": list(toks), "cost_series": list(costs)}], "overflow_sessions_series": {"steps_series": [1] * 8, "tokens_series": [10] * 8, "cost_series": [0.01] * 8}}],
            "other_projects": {"steps_series": [3] * 8, "tokens_series": [30] * 8, "cost_series": [0.03] * 8, "projects": [{"project_id": "p2", "steps_series": [3] * 8, "tokens_series": [30] * 8, "cost_series": [0.03] * 8}]},
        },
        "daily_cost_by_pool": {"dates": dates_1h, "step_hours": 1, "layers": {"google": costs}},
        "ascii_mobile_report": "BIG_MOBILE_" * 200, "ascii_quick_report": "BIG_QUICK_" * 200, "ascii_rich_report": "BIG_RICH_" * 200,
        "speed_first_pass": {
            "window_start": "2026-12-01", "window_end": "2026-12-02", "bucket_seconds": 21600, "bucket_label": "6h",
            "scatter_cols": ["id", "r", "m", "tk", "mn"],
            "scatter_tables": {"models": [{"key": "hydrogen"}], "projects": [{"key": "p1"}], "billing": [{"key": "hydrogen"}]},
            "scatter_runs": [["r1", "main", "hydrogen", 1200, 1], ["r2", "gemini-surgeon", "hydrogen", 900, 0]],
            "effort_medians": {"models": [{"k": "hydrogen", "v": 1}], "subagents": [{"k": "gemini-surgeon", "v": 2}], "projects": [{"k": "p1", "v": 3}], "billing": [{"k": "hydrogen", "v": 4}]},
        },
        "wire_telemetry": {"total_recorded_calls": 2, "window_calls": [{"tool": "polyglot_outline", "kb": 1.2, "duration_ms": 12}], "recent_calls": [{"tool": "polyglot_outline", "kb": 1.2}]},
        "quota_and_pools": {"pools": {}, "live_quota": {"state": "UNAVAILABLE", "source": "none"}},
    }


def test_wave10c_stats_slices_rollup_core_strip_and_slice_extractors() -> None:
    """Track 2: stats_slices canonical_base_res, rollups (0 delta), non-mutating core strip & slice extractors."""
    for args, exp in ((("24h",), "1h"), (("7d",), "1h"), (("30d",), "6h"), (("", "to_date", "MTD"), "6h"), (("", "to_date", "QTD"), "6h"), (("", "to_date", "YTD"), "1d"), (("52w",), "1d")):
        assert stats_slices.canonical_base_res(*args) == exp

    dates_1h = [f"2026-12-{d:02d} {h:02d}:00" for d in range(1, 9) for h in range(24)]
    n = len(dates_1h)
    series_1h = {
        "dates": dates_1h, "step_hours": 1, "values": [i % 7 + 1 for i in range(n)],
        "token_values": [(i % 5 + 1) * 100 for i in range(n)], "cost_values": [round((i % 9 + 1) * 0.0125, 6) for i in range(n)],
        "layers": {"m1": [i % 4 + 1 for i in range(n)], "m2": [i % 3 for i in range(n)]},
        "token_layers": {"m1": [(i % 4 + 1) * 50 for i in range(n)]}, "cost_layers": {"m1": [round((i % 4 + 1) * 0.005, 6) for i in range(n)]},
    }
    snap_in = copy.deepcopy(series_1h)
    r6 = stats_slices.rollup_series_to_step(series_1h, 6)
    r12, r24 = stats_slices.rollup_series_to_step(r6, 12), stats_slices.rollup_series_to_step(r6, 24)
    r1w = stats_slices.rollup_series_to_step(r24, 168)
    assert series_1h == snap_in
    for rolled in (r6, r12, r24, r1w):
        assert sum(rolled["values"]) == sum(series_1h["values"]) and sum(rolled["token_values"]) == sum(series_1h["token_values"])
        assert abs(sum(rolled["cost_values"]) - sum(series_1h["cost_values"])) < 1e-6
        assert sum(rolled["layers"]["m1"]) == sum(series_1h["layers"]["m1"]) and sum(rolled["token_layers"]["m1"]) == sum(series_1h["token_layers"]["m1"])
        assert abs(sum(rolled["cost_layers"]["m1"]) - sum(series_1h["cost_layers"]["m1"])) < 1e-6

    hier_in = {"dates": dates_1h, "step_hours": 1, "top_projects": [{"project_id": "p1", "steps_series": list(series_1h["values"]), "tokens_series": list(series_1h["token_values"]), "cost_series": list(series_1h["cost_values"]), "sessions": [{"session_id": "s1", "steps_series": list(series_1h["values"])}]}], "other_projects": {"steps_series": [2] * n}}
    h_rolled = stats_slices.rollup_project_hierarchy(hier_in, 24)
    assert sum(h_rolled["top_projects"][0]["steps_series"]) == sum(hier_in["top_projects"][0]["steps_series"])
    assert sum(h_rolled["top_projects"][0]["sessions"][0]["steps_series"]) == sum(hier_in["top_projects"][0]["steps_series"])
    assert sum(h_rolled["other_projects"]["steps_series"]) == 2 * n

    bundle = _sample_stats_bundle()
    bundle_orig = copy.deepcopy(bundle)
    core = stats_slices.strip_bundle_for_core_stage(bundle, requested_res="1d")
    assert bundle == bundle_orig
    assert core["speed_first_pass"]["scatter_runs"] == [] and core["speed_first_pass"]["scatter_deferred"] is True
    assert core["speed_first_pass"]["bucket_seconds"] == 86400 and core["speed_first_pass"]["bucket_label"] == "1d"
    assert core["wire_telemetry"]["window_calls"] == [] and core["wire_telemetry"]["recent_calls"] == [] and core["wire_telemetry"]["wire_deferred"] is True
    assert core["ascii_mobile_report"] == "" and core["ascii_quick_report"] == ""
    assert core["smart_load"] == {"stage": "core", "base_resolution": "6h", "deferred": ["scatter", "wire"]}

    sub_slice = stats_slices.extract_scatter_slice(bundle, cohort="subagents", requested_res="12h")
    assert len(sub_slice["scatter_runs"]) == 1 and sub_slice["scatter_runs"][0][0] == "r2"
    for coh in ("models", "projects", "billing"):
        s_coh = stats_slices.extract_scatter_slice(bundle, cohort=coh)
        assert s_coh["scatter_cols"] == bundle["speed_first_pass"]["scatter_cols"] and s_coh["scatter_tables"] == bundle["speed_first_pass"]["scatter_tables"]
    assert stats_slices.extract_wire_slice(bundle)["wire_telemetry"]["window_calls"] == bundle["wire_telemetry"]["window_calls"]


def test_wave10c_swr_warm_tuples_and_web_routes_two_stage_api(tmp_path: Path, monkeypatch: Any) -> None:
    """Track 2: _WARM_BASE_TUPLES coverage, /web/api/stats stage=core SWR sharing (<150KB), slice RAM hits & legacy mode."""
    assert {("current_month", "week", "rolling", 0), ("current_month", "month", "to_date", 0), ("current_month", "quarter", "to_date", 0), ("current_month", "quarter", "rolling", 0), ("current_month", "year", "to_date", 0)}.issubset(set(stats_swr._WARM_BASE_TUPLES))
    stats_swr.clear_swr_cache()
    for attr in ("AGY_DATA_DIR", "AGY_BRAIN_DIR", "AGY_DB_FILE", "AGY_CONFIG_DIR", "AGY_BG_DIR"):
        (tmp_path / attr.lower()).mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(web_routes, attr, tmp_path / attr.lower())
    monkeypatch.setattr(web_routes, "_authorized_web_request", lambda _h, scope=None: True)

    async def _no_csrf(*_a: Any, **_kw: Any) -> bool:
        return False

    monkeypatch.setattr(web_routes, "_reject_mutating_cookie_csrf", _no_csrf)
    build_calls: list[dict[str, Any]] = []

    def _fake_build(**kw: Any) -> dict[str, Any]:
        build_calls.append(dict(kw))
        return _sample_stats_bundle()

    monkeypatch.setattr(fleet_index, "get_or_slice_stats_bundle", _fake_build)
    monkeypatch.setattr(web_routes, "build_nexus_stats_bundle", _fake_build)

    async def _req(raw_qs: str) -> tuple[int, bytes, dict[str, Any]]:
        sent: list[dict[str, Any]] = []
        async def _recv() -> dict[str, Any]: return {"type": "http.request", "body": b"", "more_body": False}
        async def _send(msg: dict[str, Any]) -> None: sent.append(msg)
        scope = {"type": "http", "method": "GET", "path": "/web/api/stats", "headers": [], "client": ("127.0.0.1", 50000)}
        assert await web_routes.handle_web_request(scope, _recv, _send, WEB_DIR, "/web/api/stats", "GET", [], raw_qs=raw_qs) is True
        st = int(next(m for m in sent if m["type"] == "http.response.start")["status"])
        body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        return st, body, json.loads(body.decode("utf-8"))

    async def _run_all() -> None:
        st1, b1, j1 = await _req("stage=core&timeframe=month&horizon_mode=to_date&res=1d")
        st2, b2, j2 = await _req("stage=core&timeframe=month&horizon_mode=to_date&res=12h")
        assert st1 == 200 and st2 == 200 and len(build_calls) == 1 and len(b1) < 150 * 1024 and len(b2) < 150 * 1024
        assert j1["speed_first_pass"]["scatter_deferred"] is True and j1["wire_telemetry"]["wire_deferred"] is True
        assert j1["speed_first_pass"]["bucket_label"] == "1d" and j2["speed_first_pass"]["bucket_label"] == "12h"

        st3, _, j3 = await _req("stage=slice&slice=scatter&cohort=subagents&timeframe=month&horizon_mode=to_date")
        st4, _, j4 = await _req("stage=slice&slice=wire&timeframe=month&horizon_mode=to_date")
        assert st3 == 200 and st4 == 200 and len(build_calls) == 1
        assert len(j3["scatter_runs"]) == 1 and j3["scatter_runs"][0][0] == "r2" and len(j4["wire_telemetry"]["window_calls"]) == 1

        st5, _, j5 = await _req("timeframe=month&horizon_mode=to_date&res=6h")
        assert st5 == 200 and len(j5["speed_first_pass"]["scatter_runs"]) == 2 and len(j5["wire_telemetry"]["window_calls"]) == 1 and len(j5["ascii_mobile_report"]) > 100

    try:
        asyncio.run(_run_all())
    finally:
        stats_swr.clear_swr_cache()


def test_wave10c_client_bucket_rollup_parity_and_smart_loader() -> None:
    """Track 2: v9_bucket_rollup parity with Python stats_slices (0 delta) & v9_smart_loader caching/coalescing/lock reset."""
    dates_1h = [f"2026-12-{d:02d} {h:02d}:00" for d in range(1, 32) for h in range(24)] + [f"2027-01-{d:02d} {h:02d}:00" for d in range(1, 10) for h in range(24)]
    n = len(dates_1h)
    series_1h = {
        "dates": dates_1h, "step_hours": 1, "values": [(i % 9) + 1 for i in range(n)],
        "token_values": [((i % 7) + 1) * 120 for i in range(n)], "cost_values": [round(((i % 5) + 1) * 0.015, 6) for i in range(n)],
        "layers": {"hydrogen": [(i % 4) + 1 for i in range(n)]}, "token_layers": {"hydrogen": [((i % 4) + 1) * 60 for i in range(n)]}, "cost_layers": {"hydrogen": [round(((i % 4) + 1) * 0.007, 6) for i in range(n)]},
    }
    py_6h = stats_slices.rollup_series_to_step(series_1h, 6)
    py_12h, py_1d = stats_slices.rollup_series_to_step(py_6h, 12), stats_slices.rollup_series_to_step(py_6h, 24)
    py_1w = stats_slices.rollup_series_to_step(py_6h, 168)

    res = _run_node(
        f"""
loadV9("v9_bucket_rollup.js"); loadV9("v9_smart_loader.js");
const py6 = {json.dumps(py_6h)}, py12 = {json.dumps(py_12h)}, py1d = {json.dumps(py_1d)}, py1w = {json.dumps(py_1w)};
const sum = (a) => a.reduce((x, y) => x + y, 0);
const js12 = V9.BucketRollup.rollupSeries(py6, 12), js1d = V9.BucketRollup.rollupSeries(py6, 24), js1w = V9.BucketRollup.rollupSeries(py1d, 168), js1mo = V9.BucketRollup.rollupSeries(py1d, 720);
assert.deepStrictEqual(js12.dates, py12.dates); assert.deepStrictEqual(js12.values, py12.values);
assert.deepStrictEqual(js1d.dates, py1d.dates); assert.deepStrictEqual(js1d.values, py1d.values);
assert.deepStrictEqual(js1w.dates, py1w.dates); assert.deepStrictEqual(js1w.values, py1w.values);
assert.strictEqual(sum(js1mo.values), sum(py1d.values)); assert.strictEqual(sum(js1mo.token_values), sum(py1d.token_values));
assert.ok(Math.abs(sum(js1mo.cost_values) - sum(py1d.cost_values)) < 1e-4);

const apiFetch = async (url) => {{
  await new Promise((r) => setTimeout(r, 5));
  if (url.includes("slice=scatter")) return {{ ok: true, slice: "scatter", cohort: "subagents", scatter_runs: [["r1"]], scatter_cols: ["id"] }};
  if (url.includes("slice=wire")) return {{ ok: true, slice: "wire", wire_telemetry: {{ window_calls: [{{ tool: "t", kb: 1.5 }}], recent_calls: [] }} }};
  return {{ ok: true, period: {{ timeframe: "month", horizon_mode: "to_date", resolution: "6h" }}, velocity_series: py6, speed_first_pass: {{ scatter_deferred: true, scatter_runs: [] }}, wire_telemetry: {{ wire_deferred: true, window_calls: [] }} }};
}};
const r6 = await V9.SmartLoader.fetchCoreStats({{ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "6h" }}, apiFetch);
const r12 = await V9.SmartLoader.fetchCoreStats({{ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "12h" }}, apiFetch);
const r1d = await V9.SmartLoader.fetchCoreStats({{ timeframe: "month", horizon_mode: "to_date", offset: 0, res: "1d" }}, apiFetch);
assert.strictEqual(r6.fromCache, false); assert.strictEqual(r12.fromCache, true); assert.strictEqual(r1d.fromCache, true);
assert.strictEqual(r12.bundle.period.resolution, "12h"); assert.strictEqual(r1d.bundle.period.resolution, "1d");
assert.strictEqual(V9.SmartLoader.getStatsCounters().coreFetches, 1); assert.strictEqual(V9.SmartLoader.getStatsCounters().cacheHits, 2);

const bp = {{ timeframe: "month", horizon_mode: "to_date", offset: 0 }};
const [sA, sB] = await Promise.all([V9.SmartLoader.ensureScatterCohort(r6.baseKey, bp, "subagents", apiFetch, r1d.bundle), V9.SmartLoader.ensureScatterCohort(r6.baseKey, bp, "subagents", apiFetch, r1d.bundle)]);
assert.strictEqual(sA.slice.scatter_runs.length, 1); assert.strictEqual(sB.slice.scatter_runs.length, 1);
assert.strictEqual(V9.SmartLoader.getStatsCounters().sliceFetches, 1);
assert.strictEqual((await V9.SmartLoader.ensureScatterCohort(r6.baseKey, bp, "subagents", apiFetch, r1d.bundle)).fromCache, true);

const [wA] = await Promise.all([V9.SmartLoader.ensureWireSlice(r6.baseKey, bp, apiFetch, r1d.bundle), V9.SmartLoader.ensureWireSlice(r6.baseKey, bp, apiFetch, r1d.bundle)]);
assert.strictEqual(wA.slice.window_calls.length, 1); assert.strictEqual(V9.SmartLoader.getStatsCounters().sliceFetches, 2);
assert.strictEqual((await V9.SmartLoader.ensureWireSlice(r6.baseKey, bp, apiFetch, r1d.bundle)).fromCache, true);

V9.SmartLoader.resetForLock();
const post = V9.SmartLoader.getStatsCounters();
assert.strictEqual(post.baseCacheSize, 0); assert.strictEqual(post.scatterCacheSize, 0); assert.strictEqual(post.wireCacheSize, 0);
console.log(JSON.stringify({{ ok: true }}));
"""
    )
    assert res["ok"] is True


def test_wave10c_track3_css_wire_yaxis_trend_svgs_and_line_budgets() -> None:
    """Track 3: 680px table breakpoint, mobile docs dock clearance, zero !important, Wire Y-axis nice ticks, SVG fonts & <=500L."""
    tables_css = (V9_DIR / "v9_tables_singleline.css").read_text(encoding="utf-8")
    speed_css = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8")
    ws_css = (V9_DIR / "v9_workspace.css").read_text(encoding="utf-8")
    assert "@media (min-width: 680px)" in tables_css and "@media (min-width: 900px)" not in tables_css
    assert "@media (min-width: 680px)" in speed_css and "@media (min-width: 900px)" not in speed_css
    assert re.search(r'th\[data-col="sps"\]\s+\.v9-th-lbl\s*\{[^}]*overflow:\s*visible', speed_css)
    assert "@media (max-width: 679px)" in ws_css and "scroll-padding-bottom" in ws_css and "padding-block-end: calc(78px" in ws_css
    for name, txt in (("v9_tables_singleline.css", tables_css), ("v9_speed_card.css", speed_css), ("v9_workspace.css", ws_css)):
        assert "!important" not in txt, f"!important found in {name}"

    res = _run_node(
        """
window.echarts = { init: () => ({ isDisposed: () => false, getDom: () => document.getElementById("v9WireScatterWrap"), getWidth: () => 920, getHeight: () => 340, resize() {}, setOption() {}, dispose() {} }) };
const wrap = seed("div", "v9WireScatterWrap"); wrap.clientWidth = 920; wrap.clientHeight = 340;
seed("div", "v9ModelChart").clientWidth = 920;
loadV9("v9_charts.js");
const wPkg = AgyV9.Charts.renderWireChart({ wire_telemetry: { window_calls: [{ duration_ms: 42, kb: 226.5, product: "Antigravity IDE", tool: "t" }] } });
assert.strictEqual(wPkg.opt.yAxis.max, 300); assert.strictEqual(wPkg.opt.yAxis.interval, 50);

loadV9("vendor/quiet-evidence-bundle.js");
const wPkg2 = AgyV9.Charts.renderWireChart({ wire_telemetry: { window_calls: [{ duration_ms: 42, kb: 226.5, product: "Antigravity IDE", tool: "t" }] } });
assert.strictEqual(wPkg2.opt.yAxis.max, 300); assert.strictEqual(wPkg2.opt.yAxis.interval, 50);

loadV9("v9_plot_trend_svgs.js");
for (const key of V9.PlotTrendSvgs.DIAGRAM_KEYS) {
  const svg = V9.PlotTrendSvgs.buildDiagram(key);
  assert.ok(svg && svg.getAttribute("viewBox") === "0 0 640 220", key);
  const texts = svg.querySelectorAll("text"); assert.ok(texts.length > 0);
  texts.forEach((t) => { const fsVal = Number(t.getAttribute("font-size")); assert.ok(Number.isFinite(fsVal) && fsVal >= 13, key + " fs=" + fsVal); });
}
console.log(JSON.stringify({ ok: true }));
"""
    )
    assert res["ok"] is True

    wave10c_files = (
        "src/agy_nexus/passkey_store.py", "src/agy_nexus/stats_slices.py", "src/agy_nexus/stats_swr.py",
        "src/agy_nexus/web_routes.py", "web/sw.js", "web/v9/v9_notifications.js", "web/v9/v9_auth_boot.js",
        "web/v9/v9_bucket_rollup.js", "web/v9/v9_smart_loader.js", "web/v9/v9_charts.js", "web/v9/v9_plot_trend_svgs.js",
        "web/v9/v9_tables_singleline.css", "web/v9/v9_speed_card.css", "web/v9/v9_workspace.css",
        "tests/test_v562_wave10c_smart_load_and_auth_approve.py",
    )
    for rel in wave10c_files:
        n_lines = len((REPO_ROOT / rel).read_text(encoding="utf-8").splitlines())
        assert n_lines <= 500, f"{rel} has {n_lines} lines (> 500)"
