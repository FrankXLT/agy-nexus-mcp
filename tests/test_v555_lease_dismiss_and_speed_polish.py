#!/usr/bin/env python3
"""tests/test_v555_lease_dismiss_and_speed_polish.py — Release 5.5.5 Hermetic Regression Suite."""
from __future__ import annotations

import asyncio, copy, json, re, shutil, subprocess, sys
from pathlib import Path
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR, WEB_DIR, V9_DIR = ROOT_DIR / "src", ROOT_DIR / "web", ROOT_DIR / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, lease_requests, lease_web_routes, model_pricing, notifications_web_api, passkey_auth, passkey_store, relay_bus, session_leases, speed_telemetry, telemetry_scanner, web_auth_routes, web_push, web_routes, webhook_notifier  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_v555_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Hermetically isolate HOME, AGY_* directories, and in-memory state to tmp_path."""
    data_dir, cfg_dir = tmp_path / "antigravity", tmp_path / "config"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    for d in (data_dir / "brain", bg_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)
    for k, v in (("HOME", tmp_path), ("AGY_DATA_DIR", data_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_BG_DIR", bg_dir)):
        monkeypatch.setenv(k, str(v))
    attrs = {"AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": data_dir / "brain", "AGY_BG_DIR": bg_dir, "AGY_CONFIG_DIR": cfg_dir}
    for mod in (cfg, relay_bus, lease_requests, session_leases, web_push, webhook_notifier, notifications_web_api, passkey_store, passkey_auth, web_auth_routes, web_routes):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(cfg, "PATH_SECRET", "v555-path-secret")
    relay_bus._SUBSCRIBERS.clear()
    lease_requests._WAITERS.clear()
    return bg_dir


def _run_node(tmp_path: Path, name: str, script: str) -> Any:
    """Run a self-contained Node VM script and parse its final stdout JSON line."""
    node_bin = shutil.which("node")
    assert node_bin, "node executable is required for frontend VM checks"
    p = tmp_path / name
    p.write_text(script, encoding="utf-8")
    proc = subprocess.run([node_bin, str(p)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _seed_lease_req(bg_dir: Path, rid: str, *, status: str = "PENDING", expires_at: float, match_code: str = "AB12") -> None:
    """Seed a deterministic lease request record directly into lease_requests.json."""
    with lease_requests._locked_requests(bg_dir, write=True) as (doc, _, state):
        doc["requests"].append({
            "request_id": rid, "match_code": match_code, "status": status, "caller_project": "CallerApp",
            "project_id": "proj-1", "project_name": "Proj One", "session_id": "sess-1111", "short_session_id": "sess-111",
            "session_title": "Test Session", "chat_label": "CallerApp", "scope": "read_only", "standing": False,
            "request_kind": "discovery", "discovery": True, "reason": "Verify dismiss",
            "created_at": expires_at - 300.0, "expires_at": expires_at,
        })
        state["save"] = True


def _run_notif_api(path: str, *, method: str = "POST", body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    """Invoke notifications_web_api with Bearer PATH_SECRET auth against isolated tmp_path."""
    raw_body, sent, body_sent = json.dumps(body or {}).encode("utf-8"), [], False
    hdrs = [(b"authorization", b"Bearer v555-path-secret"), (b"content-type", b"application/json")]
    scope = {"type": "http", "method": method, "path": path, "scheme": "http", "client": ("127.0.0.1", 50000), "headers": hdrs, "query_string": b""}

    async def receive() -> dict[str, Any]:
        nonlocal body_sent
        if body_sent:
            return {"type": "http.disconnect"}
        body_sent = True
        return {"type": "http.request", "body": raw_body, "more_body": False}

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    assert asyncio.run(notifications_web_api.handle_notifications_or_push_request(path, scope, hdrs, method, receive, send)) is True
    return sent[0]["status"], json.loads(sent[1]["body"].decode("utf-8"))


def test_lease_notice_tag_auto_dismiss_sweep_and_api(tmp_path: Path) -> None:
    """Verify lease notice tags, auto-dismissal on respond/expiry, sweep, push tag, and notifications API."""
    bg = tmp_path / "antigravity" / "sidecar_data" / "ag-bridge-bg"
    now = 1798281600.0
    pub = relay_bus.publish_event(
        "lease_approval", "Lease Approval", "Approve", data={"request_id": "lreq_abc", "expires_at": now + 600},
        dedupe_key="lreq_abc", bg_dir=bg, dispatch_async=False, now=now,
    )
    assert pub["notice"]["tag"] == "nexus-lreq_abc"
    assert relay_bus.list_notices(bg_dir=bg, include_dismissed=True)[0]["tag"] == "nexus-lreq_abc"
    relay_bus.dismiss_all_notices(bg_dir=bg)

    r_app = lease_requests.create_and_wait_lease_request(caller_project="AppA", request_kind="discovery", timeout_s=0.01, bg_dir=bg)
    r_den = lease_requests.create_and_wait_lease_request(caller_project="AppB", request_kind="discovery", timeout_s=0.01, bg_dir=bg)
    rid_app, rid_den = r_app["request_id"], r_den["request_id"]
    assert {n["data"]["request_id"] for n in relay_bus.list_notices(bg_dir=bg)} == {rid_app, rid_den}
    assert lease_requests.respond_lease_request(rid_app, "approve", duration_hours=2, bg_dir=bg)["ok"] is True
    assert lease_requests.respond_lease_request(rid_den, "deny", bg_dir=bg)["ok"] is True
    assert relay_bus.list_notices(bg_dir=bg) == []
    by_rid = {n["data"]["request_id"]: n for n in relay_bus.list_notices(bg_dir=bg, include_dismissed=True) if n.get("event") == "lease_approval"}
    assert by_rid[rid_app]["dismissed"] is True and by_rid[rid_den]["dismissed"] is True

    # Expiry via _prune_requests, _check_pending_request (respond), and list_pending_lease_requests
    pruned, changed, expired_list = lease_requests._prune_requests([
        {"request_id": "lreq_old", "match_code": "M1", "status": "PENDING", "expires_at": now - 5},
        {"request_id": "lreq_live", "match_code": "M2", "status": "PENDING", "expires_at": now + 300},
    ], now)
    assert changed is True and expired_list == [("lreq_old", "M1")] and {r["request_id"]: r["status"] for r in pruned} == {"lreq_old": "EXPIRED", "lreq_live": "PENDING"}

    past = 100.0
    _seed_lease_req(bg, "lreq_exp1", expires_at=past, match_code="EX01")
    relay_bus.publish_event("lease_approval", "Exp1", data={"request_id": "lreq_exp1", "expires_at": past}, dedupe_key="lreq_exp1", bg_dir=bg, dispatch_async=False)
    assert lease_requests.respond_lease_request("lreq_exp1", "approve", bg_dir=bg)["code"] == "REQUEST_EXPIRED"
    assert all(n["data"].get("request_id") != "lreq_exp1" for n in relay_bus.list_notices(bg_dir=bg))

    _seed_lease_req(bg, "lreq_exp2", expires_at=past, match_code="EX02")
    _seed_lease_req(bg, "lreq_keep", expires_at=4102444800.0, match_code="KP01")
    relay_bus.publish_event("lease_approval", "Exp2", data={"request_id": "lreq_exp2", "expires_at": past}, dedupe_key="lreq_exp2", bg_dir=bg, dispatch_async=False)
    relay_bus.publish_event("lease_approval", "Keep", data={"request_id": "lreq_keep", "expires_at": 4102444800.0}, dedupe_key="lreq_keep", bg_dir=bg, dispatch_async=False)
    assert [p["request_id"] for p in lease_requests.list_pending_lease_requests(bg_dir=bg)] == ["lreq_keep"]
    assert [n["data"]["request_id"] for n in relay_bus.list_notices(bg_dir=bg)] == ["lreq_keep"]

    # sweep_resolved_lease_notices retains active, confirmed PENDING, & within-grace; dismisses resolved/expired/past-grace
    relay_bus.dismiss_all_notices(bg_dir=bg)
    for rid, exp, ts_off in (("lreq_keep", now + 500, 1), ("lreq_pend", now + 500, 60), ("lreq_res", now + 500, 1), ("lreq_past", now - 1, 1), ("lreq_grace", now + 500, 30), ("lreq_fresh", 0, 2)):
        relay_bus.publish_event("lease_approval", rid, data={"request_id": rid, **({"expires_at": exp} if exp else {})}, dedupe_key=rid, bg_dir=bg, dispatch_async=False, now=now - ts_off)
    relay_bus.publish_event("build_status", "Build OK", dedupe_key="b1", bg_dir=bg, dispatch_async=False, now=now - 60)
    assert relay_bus.sweep_resolved_lease_notices({"lreq_keep"}, bg_dir=bg, known_statuses={"lreq_res": "APPROVED", "lreq_pend": "PENDING"}, now_ts=now, grace_s=15.0) == 3
    assert {n.get("dedupe_key") for n in relay_bus.list_notices(bg_dir=bg)} == {"lreq_keep", "lreq_pend", "lreq_fresh", "b1"}
    d_non = relay_bus.dismiss_notice_by_dedupe_key("b1", bg_dir=bg, lease_only=True)
    d_tok = relay_bus.dismiss_notice_by_dedupe_key("nxl_secret_token_123456", bg_dir=bg, lease_only=True)
    assert d_non["dismissed_count"] == 0 and any(n.get("dedupe_key") == "b1" for n in relay_bus.list_notices(bg_dir=bg))
    assert "nxl_" not in d_tok["dedupe_key"] and "[REDACTED_LEASE_TOKEN]" in d_tok["dedupe_key"]

    # web_push._build_compact_payload overwrites stale custom tag without mutating caller dict and skips [REDACTED]
    caller = {"event": "lease_approval", "title": "Approve", "body": "Body", "data": {"request_id": "lreq_push1", "match_code": "CD12", "tag": "stale-custom"}}
    snap_caller = copy.deepcopy(caller)
    compact = json.loads(web_push._build_compact_payload(caller))
    redacted = json.loads(web_push._build_compact_payload({"event": "lease_approval", "title": "T", "body": "B", "data": {"request_id": "[REDACTED]"}}))
    assert compact["tag"] == "nexus-lreq_push1" and compact["data"]["tag"] == "nexus-lreq_push1" and caller == snap_caller
    assert "tag" not in redacted and "tag" not in redacted["data"]

    # notifications_web_api._load_sse_snapshot, _load_notifications_config, NaN expires_at, and /web/api/notifications/dismiss
    relay_bus.dismiss_all_notices(bg_dir=bg)
    _seed_lease_req(bg, "lreq_done", status="APPROVED", expires_at=4102444800.0, match_code="DN01")
    _seed_lease_req(bg, "lreq_nan", status="PENDING", expires_at=float("nan"), match_code="NN01")
    assert lease_requests.get_request_statuses(bg_dir=bg)["lreq_nan"] == "EXPIRED"
    relay_bus.publish_event("lease_approval", "Done", data={"request_id": "lreq_done", "expires_at": 4102444800.0}, dedupe_key="lreq_done", bg_dir=bg, dispatch_async=False)
    relay_bus.publish_event("lease_approval", "Keep", data={"request_id": "lreq_keep", "expires_at": 4102444800.0}, dedupe_key="lreq_keep", bg_dir=bg, dispatch_async=False)
    assert [n["data"]["request_id"] for n in notifications_web_api._load_sse_snapshot()["notices"]] == ["lreq_keep"]
    relay_bus.publish_event("lease_approval", "StaleCfg", data={"request_id": "lreq_done", "expires_at": 4102444800.0}, dedupe_key="lreq_done", bg_dir=bg, dispatch_async=False)
    assert [n["data"]["request_id"] for n in notifications_web_api._load_notifications_config()["notices"]] == ["lreq_keep"]

    st1, body1 = _run_notif_api("/web/api/notifications/dismiss", body={"request_id": "lreq_keep"})
    assert st1 == 200 and body1["ok"] is True and body1["dismissed_count"] == 1
    assert _run_notif_api("/web/api/notifications/dismiss", body={"request_id": 123})[0] == 400
    assert _run_notif_api("/web/api/notifications/dismiss", body={"request_id": "x" * 121})[0] == 400
    relay_bus.publish_event("lease_approval", "DK", data={"request_id": "lreq_dk"}, dedupe_key="lease_approval:lreq_dk", bg_dir=bg, dispatch_async=False)
    st2, body2 = _run_notif_api("/web/api/notifications/dismiss", body={"dedupe_key": "lreq_dk"})
    assert st2 == 200 and body2["ok"] is True and body2["dismissed_count"] == 1 and relay_bus.list_notices(bg_dir=bg) == []


def test_sw_notification_close_and_404_409_vm(tmp_path: Path) -> None:
    """Verify web/sw.js message close guards and 404/409 notificationclick resolution."""
    script = f"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const swSrc = fs.readFileSync({json.dumps(str(WEB_DIR / "sw.js"))}, "utf-8");
(async () => {{
  const listeners = {{}}, opened = [], clientMsgs = [];
  const mkNotif = (tag, rid) => ({{ tag, data: rid ? {{ request_id: rid }} : {{}}, closed: false, close() {{ this.closed = true; }} }});
  let activeNotifs = [], fetchResp = {{ ok: true, status: 200 }}, matchedClients = [{{ url: "https://example.test/web/", postMessage: (m) => clientMsgs.push(m) }}];
  const selfObj = {{
    location: {{ origin: "https://example.test", pathname: "/web/sw.js" }}, skipWaiting() {{}},
    clients: {{ matchAll: async () => matchedClients, openWindow: async (u) => {{ opened.push(u); return null; }} }},
    registration: {{ getNotifications: async () => activeNotifs, showNotification: async () => {{}} }},
    addEventListener: (ev, fn) => (listeners[ev] = listeners[ev] || []).push(fn),
  }};
  const sb = {{ URL, Set, Map, Promise, Number, String, Boolean, Math, JSON, RegExp, encodeURIComponent, self: selfObj, caches: {{ open: async () => ({{}}), keys: async () => [], match: async () => null }}, fetch: async () => fetchResp }};
  vm.runInNewContext(swSrc, sb);
  const fire = async (ev, obj) => {{ const ws = []; const e = Object.assign({{}}, obj, {{ waitUntil: (p) => ws.push(Promise.resolve(p)) }}); for (const fn of listeners[ev] || []) fn(e); await Promise.all(ws); }};

  activeNotifs = [mkNotif("nexus-lreq_1", "lreq_1"), mkNotif("custom-tag", "lreq_1"), mkNotif("nexus-lreq_2", "lreq_2"), mkNotif("nexus-other", "lreq_other")];
  await fire("message", {{ origin: "https://evil.test", data: {{ type: "nexus:close_notification", request_id: "lreq_1", tag: "nexus-lreq_1" }} }});
  await fire("message", {{ origin: "https://example.test", data: {{ type: "nexus:close_notification", tag: "nexus-other" }} }});
  assert.strictEqual(activeNotifs.every((n) => !n.closed), true);
  await fire("message", {{ origin: "https://example.test", source: {{ url: "https://example.test/web/" }}, data: {{ type: "nexus:close_notification", request_id: "lreq_1", tag: "nexus-lreq_1" }} }});
  await fire("message", {{ origin: "https://example.test", source: {{ url: "https://example.test/web/" }}, data: {{ type: "nexus:lease_resolved", request_id: "lreq_2" }} }});
  assert.strictEqual(JSON.stringify(activeNotifs.map((n) => n.closed)), JSON.stringify([true, true, true, false]));

  for (const [st, rid, body] of [[404, "lreq_404", {{ code: "REQUEST_ALREADY_RESOLVED" }}], [409, "lreq_409", null]]) {{
    fetchResp = body ? {{ ok: false, status: st, json: async () => body }} : {{ ok: false, status: st }};
    const clicked = mkNotif("nexus-" + rid, rid), peer = mkNotif("other-tag", rid), unrelated = mkNotif("nexus-keep", "lreq_keep");
    activeNotifs = [clicked, peer, unrelated];
    await fire("notificationclick", {{ action: "approve_4h", notification: clicked }});
    assert.strictEqual(clicked.closed && peer.closed && !unrelated.closed, true);
    assert.strictEqual(opened.length, 0);
  }}
  assert.strictEqual(JSON.stringify(clientMsgs), JSON.stringify([
    {{ type: "nexus:lease_resolved", request_id: "lreq_404", status: "RESOLVED" }},
    {{ type: "nexus:lease_resolved", request_id: "lreq_409", status: "RESOLVED" }},
  ]));

  matchedClients = [];
  fetchResp = {{ ok: false, status: 404, json: async () => ({{ code: "OTHER" }}) }};
  const clkOther = mkNotif("nexus-lreq_other404", "lreq_other404"), sibOther = mkNotif("other-sib", "lreq_other404");
  activeNotifs = [clkOther, sibOther];
  await fire("notificationclick", {{ action: "approve_4h", notification: clkOther }});
  assert.strictEqual(clkOther.closed && !sibOther.closed, true);
  assert.strictEqual(opened.length, 1);
  console.log(JSON.stringify({{ ok: true }}));
}})();
"""
    assert _run_node(tmp_path, "test_sw.cjs", script)["ok"] is True


def test_approve_html_size_and_node_vm(tmp_path: Path) -> None:
    """Verify web/approve.html raw/boot-injected byte budgets and Node VM approval behaviors."""
    raw_approve = (WEB_DIR / "approve.html").read_bytes()
    assert len(raw_approve) < 14800
    huge_boot = {
        "unlocked": True,
        "pending_lease_requests": [
            {"request_id": f"lreq_{i}", "match_code": f"C{i:03d}", "caller_project": "P" * 40, "reason": "R" * 120, "created_at": 1000.0 + i, "expires_at": 5000.0}
            for i in range(40)
        ],
    }
    assert len(lease_web_routes.render_approve_boot_html(WEB_DIR / "approve.html", "v555", huge_boot, "lease_request=lreq_1", web_routes._render_tagged_html)) < 15360
    approve_js = re.findall(r"<script>([\s\S]*?)</script>", raw_approve.decode("utf-8"))[-1]
    script = f"""
const assert = require("node:assert/strict"), vm = require("node:vm");
async function runApprove(search, bootAuth, requestsList) {{
  const elems = {{}}, swMsgs = [];
  const mkEl = (tag) => {{
    const s = new Set();
    return {{
      tagName: tag.toUpperCase(), textContent: "", value: "", attrs: {{}}, dataset: {{}}, children: [], disabled: false, checked: false, _ev: {{}},
      classList: {{ add: (c) => s.add(c), remove: (c) => s.delete(c), toggle: (c, f) => (f === undefined ? (s.has(c) ? s.delete(c) : s.add(c)) : (f ? s.add(c) : s.delete(c))), contains: (c) => s.has(c) }},
      get lastChild() {{ return this.children[this.children.length - 1] || null; }},
      appendChild(c) {{ this.children.push(c); return c; }}, append(...xs) {{ xs.forEach((x) => typeof x === "object" && this.appendChild(x)); }},
      setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return this.attrs[k] ?? null; }},
      addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
      click() {{ (this._ev.click || []).forEach((fn) => fn({{ target: this, preventDefault() {{}} }})); }},
      querySelectorAll: () => [], closest: () => null,
    }};
  }};
  for (const id of ["v9AuthOverlay","v9AuthDesc","v9PasskeyUnlockRow","v9PasskeyUnlockBtn","v9PasskeySupportNote","v9RecoveryUnavailableNote","v9PasswordUnlockRow","v9UnlockForm","v9PassInput","v9UnlockBtn","v9AuthStatus","v9AppShell","reqP","codeV","dl","scopeS","coRow","coChk","durR","idlR","reqSt","denyB","appB","doneP","doneT","doneS","doneB"]) {{
    elems[id] = mkEl(id === "scopeS" ? "select" : "div");
    if (id === "durR" || id === "idlR") elems[id].appendChild(mkEl("div"));
  }}
  const swReg = {{ active: {{ postMessage: (m) => swMsgs.push(m) }}, getNotifications: async () => [] }};
  const ctx = {{
    window: null, globalThis: null, Date, URLSearchParams, console, Math, Number, String, Boolean, Array, Object, Set, Map, Promise, JSON, RegExp, Uint8Array,
    atob: (s) => Buffer.from(s, "base64").toString("binary"), btoa: (s) => Buffer.from(s, "binary").toString("base64"),
    location: {{ pathname: "/web/approve", search, hash: "" }}, setInterval: () => 1, clearInterval() {{}}, close() {{}},
    navigator: {{ serviceWorker: {{ controller: {{ postMessage: (m) => swMsgs.push(m) }}, ready: Promise.resolve(swReg) }} }},
    document: {{ createElement: (t) => mkEl(t), getElementById: (id) => elems[id] || null, querySelectorAll: () => [] }},
    fetch: async (url) => ({{ ok: true, status: 200, json: async () => (url.endsWith("/respond") ? {{ ok: true }} : {{ ok: true, requests: requestsList || [] }}) }}),
    __AGY_BOOT_AUTH: bootAuth,
  }};
  ctx.window = ctx.globalThis = ctx;
  vm.runInNewContext({json.dumps(approve_js)}, ctx);
  await new Promise((r) => setTimeout(r, 15));
  return {{ elems, swMsgs }};
}}
(async () => {{
  const r1 = await runApprove("?lease_request=lreq_st_exp", {{ unlocked: true, pending_lease_requests: [{{ request_id: "lreq_st_exp", match_code: "ST00", standing: true, scope: "standing_read_only", remaining_s: 0, expires_at: Math.floor(Date.now() / 1000) - 30 }}] }});
  assert.strictEqual(r1.elems.dl.children[4].children[1].textContent, "Expired");
  assert.strictEqual(Boolean(r1.elems.appB.disabled), true);
  const otherReq = {{ request_id: "lreq_other", match_code: "OT01", remaining_s: 300 }};
  const r2 = await runApprove("?lease_request=lreq_missing", {{ unlocked: true, pending_lease_requests: [otherReq] }}, [otherReq]);
  assert.strictEqual(r2.elems.reqP.classList.contains("hidden") && !r2.elems.doneP.classList.contains("hidden"), true);
  const r3 = await runApprove("?lease_request=lreq_act", {{ unlocked: true, pending_lease_requests: [{{ request_id: "lreq_act", match_code: "AC01", scope: "read_only", remaining_s: 600 }}] }});
  r3.elems.appB.click();
  await new Promise((r) => setTimeout(r, 15));
  assert.ok(r3.swMsgs.some((m) => m.type === "nexus:close_notification" && m.request_id === "lreq_act" && m.tag === "nexus-lreq_act"));
  const mk409 = async (url) => (url.endsWith("/respond") ? {{ ok: false, status: 409, json: async () => ({{ code: "REQUEST_ALREADY_RESOLVED", error: "Already resolved" }}) }} : {{ ok: true, status: 200, json: async () => ({{ ok: true, requests: [] }}) }});
  const savedTick = {{ fn: null }};
  const r4 = await (async () => {{
    const elems = {{}}, swMsgs = [];
    const mkEl = (tag) => {{ const s = new Set(); return {{ tagName: tag.toUpperCase(), textContent: "", value: "", attrs: {{}}, dataset: {{}}, children: [], disabled: false, checked: false, _ev: {{}}, classList: {{ add: (c) => s.add(c), remove: (c) => s.delete(c), toggle: (c, f) => (f === undefined ? (s.has(c) ? s.delete(c) : s.add(c)) : (f ? s.add(c) : s.delete(c))), contains: (c) => s.has(c) }}, get lastChild() {{ return this.children[this.children.length - 1] || null; }}, appendChild(c) {{ this.children.push(c); return c; }}, append(...xs) {{ xs.forEach((x) => typeof x === "object" && this.appendChild(x)); }}, setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return this.attrs[k] ?? null; }}, addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }}, click() {{ (this._ev.click || []).forEach((fn) => fn({{ target: this, preventDefault() {{}} }})); }}, querySelectorAll: () => [], closest: () => null }}; }};
    for (const id of ["v9AuthOverlay","v9AuthDesc","v9PasskeyUnlockRow","v9PasskeyUnlockBtn","v9PasskeySupportNote","v9RecoveryUnavailableNote","v9PasswordUnlockRow","v9UnlockForm","v9PassInput","v9UnlockBtn","v9AuthStatus","v9AppShell","reqP","codeV","dl","scopeS","coRow","coChk","durR","idlR","reqSt","denyB","appB","doneP","doneT","doneS","doneB"]) {{ elems[id] = mkEl(id === "scopeS" ? "select" : "div"); if (id === "durR" || id === "idlR") elems[id].appendChild(mkEl("div")); }}
    const swReg = {{ active: {{ postMessage: (m) => swMsgs.push(m) }}, getNotifications: async () => [] }};
    const ctx = {{ window: null, globalThis: null, Date, URLSearchParams, console, Math, Number, String, Boolean, Array, Object, Set, Map, Promise, JSON, RegExp, Uint8Array, atob: (s) => Buffer.from(s, "base64").toString("binary"), btoa: (s) => Buffer.from(s, "binary").toString("base64"), location: {{ pathname: "/web/approve", search: "?lease_request=lreq_409", hash: "" }}, setInterval: (fn) => {{ savedTick.fn = fn; return 1; }}, clearInterval() {{ savedTick.cleared = true; }}, close() {{}}, navigator: {{ serviceWorker: {{ controller: {{ postMessage: (m) => swMsgs.push(m) }}, ready: Promise.resolve(swReg) }} }}, document: {{ createElement: (t) => mkEl(t), getElementById: (id) => elems[id] || null, querySelectorAll: () => [] }}, fetch: mk409, __AGY_BOOT_AUTH: {{ unlocked: true, pending_lease_requests: [{{ request_id: "lreq_409", match_code: "C409", scope: "read_only", remaining_s: 600 }}] }} }};
    ctx.window = ctx.globalThis = ctx; vm.runInNewContext({json.dumps(approve_js)}, ctx);
    elems.appB.click(); await new Promise((r) => setTimeout(r, 15));
    if (savedTick.fn) savedTick.fn();
    elems.scopeS.value = "standing_read_only"; (elems.scopeS._ev.change || []).forEach((fn) => fn());
    return {{ elems, cleared: Boolean(savedTick.cleared) }};
  }})();
  assert.strictEqual(r4.cleared && Boolean(r4.elems.appB.disabled) && Boolean(r4.elems.denyB.disabled) && Boolean(r4.elems.scopeS.disabled), true);
  console.log(JSON.stringify({{ ok: true }}));
}})();
"""
    assert _run_node(tmp_path, "test_approve.cjs", script)["ok"] is True


def _v9_notif_harness_js() -> str:
    """Return Node VM DOM/fetch/SW harness setup for v9_notifications.js."""
    return f"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const notifSrc = fs.readFileSync({json.dumps(str(V9_DIR / "v9_notifications.js"))}, "utf-8");
function makeHarness() {{
  const elems = {{}}, swMsgs = [], fetchCalls = [], toasts = [];
  const mkEl = (tag) => {{
    const cls = new Set();
    return {{
      tagName: tag.toUpperCase(), textContent: "", value: "", attrs: {{}}, dataset: {{}}, children: [], disabled: false, checked: false, open: false, _ev: {{}},
      classList: {{ add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))), contains: (c) => cls.has(c) }},
      appendChild(c) {{ this.children.push(c); return c; }}, append(...xs) {{ xs.forEach((x) => typeof x === "object" && this.appendChild(x)); }},
      setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return this.attrs[k] ?? null; }}, removeAttribute(k) {{ delete this.attrs[k]; }},
      addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
      click() {{ (this._ev.click || []).forEach((fn) => fn({{ stopPropagation() {{}}, preventDefault() {{}}, target: this }})); }},
      querySelectorAll(sel) {{
        const out = []; (function walk(r) {{ for (const c of r.children) {{ if ((sel === "option" && c.tagName === "OPTION") || (sel === "[data-v9-lease-action]" && c.attrs["data-v9-lease-action"]) || (sel === '[data-v9-lease-action="approve"]' && c.attrs["data-v9-lease-action"] === "approve")) out.push(c); walk(c); }} }})(this); return out;
      }},
      querySelector: () => null, showModal() {{ this.open = true; }}, close() {{ this.open = false; }},
    }};
  }};
  for (const id of ["v9LiveAlertsHost","v9LeaseApprovalDialog","v9ApprovalMatchCode","v9ApprovalProject","v9ApprovalSession","v9ApprovalReason","v9ApprovalStatus","v9ApprovalChatLabel","v9ApprovalScopeSelect","v9ApprovalExpiry","v9ApprovalDurationRow","v9ApprovalIdleRow","v9ApprovalCoissueRow","v9ApprovalCoissueStanding","v9ApprovalCloseBtn","v9ApprovalApproveBtn"]) {{
    elems[id] = mkEl(id === "v9ApprovalScopeSelect" ? "select" : "div"); elems[id].id = id;
    if (id === "v9ApprovalScopeSelect") for (const v of ["read_only","read_write","read_handoff","standing_read_only"]) {{ const o = mkEl("option"); o.value = v; elems[id].appendChild(o); }}
  }}
  elems.v9ApprovalApproveBtn.setAttribute("data-v9-lease-action", "approve");
  elems.v9LeaseApprovalDialog.appendChild(elems.v9ApprovalApproveBtn);
  let sseText = "", reqsResp = [], reqsOk = true;
  const swReg = {{ active: {{ postMessage: (m) => swMsgs.push(m) }}, getNotifications: async () => [] }};
  const ctx = {{
    window: null, globalThis: null, Date, URLSearchParams, console, Math, Number, String, Boolean, Array, Object, Set, Map, Promise, JSON, RegExp, Error,
    setInterval: () => 1, clearInterval() {{}}, setTimeout: () => 1, clearTimeout() {{}},
    location: {{ pathname: "/web", search: "", hash: "" }},
    navigator: {{ serviceWorker: {{ controller: {{ postMessage: (m) => swMsgs.push(m) }}, ready: Promise.resolve(swReg), addEventListener() {{}} }} }},
    document: {{ readyState: "complete", createElement: (t) => mkEl(t), getElementById: (id) => elems[id] || null, addEventListener() {{}}, querySelector: () => null }},
    fetch: async (url, init) => {{
      fetchCalls.push({{ url, body: init && init.body ? JSON.parse(init.body) : null }});
      if (url.includes("/notifications/events")) return {{ ok: true, status: 200, text: async () => sseText }};
      if (url.endsWith("/leases/requests")) return reqsOk ? {{ ok: true, status: 200, json: async () => ({{ ok: true, requests: reqsResp }}) }} : {{ ok: false, status: 500, json: async () => ({{ error: "err" }}) }};
      return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
    }},
    V9: {{ state: {{ unlocked: true, demoMode: false }}, showToast: (m) => toasts.push(m) }},
  }};
  ctx.window = ctx.globalThis = ctx; vm.runInNewContext(notifSrc, ctx);
  return {{ ctx, elems, swMsgs, fetchCalls, toasts, setSse: (s) => {{ sseText = s; }}, setReqs: (r, ok = true) => {{ reqsResp = r; reqsOk = ok; }} }};
}}"""


def test_v9_notifications_node_vm(tmp_path: Path) -> None:
    """Verify v9_notifications.js SSE reconciliation, dismiss persistence, expired standing modal, fetchedOk guard, and strict qId."""
    script = _v9_notif_harness_js() + """
(async () => {
  const h = makeHarness();
  const snap = {
    notices: [
      { id: "n_stale", event: "lease_approval", title: "Stale", data: { request_id: "lreq_stale" }, ts: 100, seq: 1 },
      { id: "n_act", event: "lease_approval", title: "Active", data: { request_id: "lreq_act" }, ts: 101, seq: 2 },
      { id: "n_bld", event: "build_status", title: "Build", ts: 102, seq: 3 },
    ],
    pending_lease_requests: [{ request_id: "lreq_act", match_code: "AC11", remaining_s: 300 }],
  };
  h.setSse("event: snapshot\\ndata: " + JSON.stringify(snap) + "\\n\\n");
  h.ctx.V9.Notifications.startSSE();
  await new Promise((r) => setTimeout(r, 15));
  h.ctx.V9.Notifications.stopSSE();
  assert.strictEqual(JSON.stringify(h.ctx.V9.Notifications.getStateSnapshot().notices.map((n) => n.id)), JSON.stringify(["n_bld", "n_act"]));
  assert.ok(h.swMsgs.some((m) => m.type === "nexus:close_notification" && m.request_id === "lreq_stale"));

  h.elems.v9ApprovalApproveBtn.click();
  await new Promise((r) => setTimeout(r, 15));
  assert.ok(h.fetchCalls.some((c) => c.url.includes("/leases/requests/lreq_act/respond")));
  assert.ok(h.fetchCalls.some((c) => c.url.includes("/notifications/dismiss") && c.body && c.body.notice_id === "n_act"));

  h.ctx.V9.Notifications.openApprovalModal({ request_id: "lreq_st_exp", match_code: "SE01", standing: true, scope: "standing_read_only", remaining_s: 0, expires_at: Math.floor(Date.now() / 1000) - 20 }, true);
  assert.strictEqual(h.elems.v9ApprovalExpiry.textContent, "Expired");
  assert.strictEqual(h.elems.v9ApprovalApproveBtn.disabled, true);
  h.ctx.V9.Notifications.closeApprovalModal(false);

  h.setReqs([], false);
  h.ctx.V9.Notifications.handleDeepLinkLease("lreq_err");
  await new Promise((r) => setTimeout(r, 15));
  assert.ok(!h.fetchCalls.some((c) => c.url.includes("/notifications/dismiss") && c.body && c.body.request_id === "lreq_err"));
  h.setReqs([], true);
  h.ctx.V9.Notifications.handleDeepLinkLease("lreq_gone");
  await new Promise((r) => setTimeout(r, 15));
  assert.strictEqual(h.elems.v9LeaseApprovalDialog.open, false);
  assert.ok(h.fetchCalls.some((c) => c.url.includes("/notifications/dismiss") && c.body && c.body.request_id === "lreq_gone"));

  h.ctx.V9.Notifications.reset();
  h.ctx.__AGY_BOOT_AUTH = { unlocked: true, pending_lease_requests: [{ request_id: "lreq_boot1", match_code: "BT01", remaining_s: 300 }] };
  h.ctx.location.search = "?lease_request=lreq_missing";
  assert.strictEqual(h.ctx.V9.Notifications.hydrateFromBootAuth(), false);
  assert.strictEqual(h.elems.v9LeaseApprovalDialog.open, false);
  h.ctx.location.search = "?lease_request=lreq_boot1";
  assert.strictEqual(h.ctx.V9.Notifications.hydrateFromBootAuth(), true);
  assert.strictEqual(h.elems.v9LeaseApprovalDialog.open, true);
  console.log(JSON.stringify({ ok: true }));
})();
"""
    assert _run_node(tmp_path, "test_v9_notif.cjs", script)["ok"] is True


def test_five_model_speed_resolution_buckets_and_plot_vm(tmp_path: Path) -> None:
    """Verify 5-model resolution, scan_v=4, main-chat Models view, time-bucketed scatter, per-cohort rings & CSS/plot VM."""
    for raw_id, expected in (("M532", "neon"), ("M556", "helium"), ("M525", "hydrogen"), ("M404", "claude_sonnet_5_5"), ("M437", "carbon")):
        assert model_pricing.classify_model_key_status(raw_id) == (expected, True)

    t_path = tmp_path / "no_model_transcript.jsonl"
    t_path.write_text("\n".join(json.dumps(r) for r in (
        {"type": "USER_INPUT", "created_at": "2026-12-26T10:00:00Z", "content": "Investigate"},
        {"type": "PLANNER_RESPONSE", "created_at": "2026-12-26T10:00:15Z", "input_tokens": 50, "output_tokens": 20, "content": "Checked"},
    )) + "\n", encoding="utf-8")
    scan = telemetry_scanner._scan_single_transcript(t_path, 1798281600.0, t_path.stat().st_size, "carbon", "2026-12-01", None)
    assert scan["scan_v"] == 5 and scan["last_conv_model"] == ""
    assert len(scan["sub_turns"]) == 1 and all(tr["model_key"] == "" for tr in scan["sub_turns"])

    now_ep = 1798281600.0
    mk_t = lambda ds, ts_v, ef, eo=1, rl=0: {
        "date": ds, "ts": ts_v, "active_s": 40.0, "steps": 5, "model_key": "", "effort": ef,
        "edit_ops": eo, "rework_loops": rl, "failed_steps": 0, "gross_lines": 10, "surv_lines": 10 - rl * 2,
        "in_tok": 1000, "cache_tok": 800, "tokens": 1200,
    }
    b0 = (int(now_ep) // 21600) * 21600 + 600
    conv_cache = {
        "c_surg": {"sub_turns": [mk_t("2026-12-26", b0, "H", 1, 0), mk_t("2026-12-26", b0 + 120, "H", 1, 0), mk_t("2026-12-26", b0 + 240, "H", 1, 1), mk_t("2026-12-25", now_ep - 86400, "M", 2, 0)]},
        "c_spec": {"sub_turns": [mk_t("2026-12-26", now_ep - 1200, "M")]},
        "c_arch": {"sub_turns": [mk_t("2026-12-26", now_ep - 1800, "H")]},
        "c_scout": {"sub_turns": [mk_t("2026-12-26", now_ep - 2400, "M")]},
        "c_psent": {"sub_turns": [mk_t("2026-12-26", now_ep - 3000, "H")]},
        "c_main": {"sub_turns": [mk_t("2026-12-26", now_ep - 900, "H"), mk_t("2026-12-25", now_ep - 90000, "M")]},
    }
    sub_roles = (("c_surg", "gemini-surgeon", 600), ("c_spec", "gemini-specialist", 1200), ("c_arch", "lead-architect", 1800), ("c_scout", "rapid-prototyper", 2400), ("c_psent", "partner-sentinel", 3000))
    db_convs = {**{c: {"is_subagent": True, "agent_name": r, "last_updated_ts": now_ep - off} for c, r, off in sub_roles}, "c_main": {"is_subagent": False, "agent_name": "", "last_updated_ts": now_ep - 900}}
    p14 = speed_telemetry.build_speed_first_pass_payload(conv_cache, db_convs, s_iso="2026-12-13", e_iso="2026-12-26", now_ep=now_ep, main_mk="carbon")
    p90 = speed_telemetry.build_speed_first_pass_payload(conv_cache, db_convs, s_iso="2026-10-01", e_iso="2026-12-26", now_ep=now_ep, main_mk="carbon")
    p120 = speed_telemetry.build_speed_first_pass_payload(conv_cache, db_convs, s_iso="2026-08-29", e_iso="2026-12-26", now_ep=now_ep, main_mk="carbon")
    assert (p14["bucket_label"], p14["bucket_seconds"]) == ("6h", 21600) and (p90["bucket_label"], p90["bucket_seconds"]) == ("1d", 86400) and (p120["bucket_label"], p120["bucket_seconds"]) == ("7d", 604800)

    by_role, by_model = {r["key"]: r for r in p14["by_role"]}, {m["key"]: m for m in p14["by_model"]}
    cols = p14["scatter_cols"]
    r_idx, e_idx, fp_idx, mn_idx = cols.index("r"), cols.index("e"), cols.index("fp"), cols.index("mn")
    r_tbl = p14["scatter_tables"]["r"]
    sub_scatter = [row for row in p14["scatter_runs"] if row[mn_idx] == 0]
    assert set(by_role) == {"gemini-surgeon", "gemini-specialist", "lead-architect", "rapid-prototyper", "partner-sentinel"}
    assert "swarm-orchestrator" not in by_role and all(r_tbl[row[r_idx]] != "swarm-orchestrator" for row in sub_scatter)
    assert p14["scatter_mode"] == "individual" and p14["runs"] == [] and p14["model_runs"] == []
    assert p14["total_runs"] == 8 and p14["model_total_runs"] == 10 and len(sub_scatter) == 8 and len(p14["scatter_runs"]) == 10
    assert set(by_model) == {"hydrogen", "neon", "carbon", "helium", "claude_sonnet_5_5"}
    assert "swarm-orchestrator" in by_model["carbon"]["active_roles"] and by_model["carbon"]["is_read_only"] is False
    assert speed_telemetry.build_speed_first_pass_payload({"c_m": {"sub_turns": [mk_t("2026-12-26", now_ep - 60, "H", 2, 0)]}}, {"c_m": {"is_subagent": False, "agent_name": "", "last_updated_ts": now_ep - 60}}, s_iso="2026-12-26", e_iso="2026-12-26", now_ep=now_ep, main_mk="carbon")["by_model"][0]["is_read_only"] is False
    surg_runs = [row for row in sub_scatter if r_tbl[row[r_idx]] == "gemini-surgeon" and row[e_idx] == "H"]
    surg_h = next(c for c in p14["effort_medians"]["subagents"] if c["key"] == "gemini-surgeon" and c["effort"] == "H")
    assert len(surg_runs) == 3 and sorted(row[fp_idx] for row in surg_runs) == [0.0, 100.0, 100.0] and surg_h["runs"] == 3 and surg_h["clean_pct"] == pytest.approx(66.7)

    sub_eff, mod_eff = p14["effort_medians"]["subagents"], p14["effort_medians"]["models"]
    assert len(sub_eff) == 6 and all("role" in c and c["key"] == c["role"] for c in sub_eff)
    assert len(mod_eff) == 7 and all("model_key" in c and c["key"] == c["model_key"] for c in mod_eff)

    css_txt, help_css_txt, plot_txt = (V9_DIR / "v9_speed_card.css").read_text(encoding="utf-8"), (V9_DIR / "v9_plot_help.css").read_text(encoding="utf-8"), (V9_DIR / "v9_speed_plot.js").read_text(encoding="utf-8")
    assert "!important" not in css_txt and "innerHTML" not in plot_txt
    assert "v9-speed-axis-sel" not in css_txt and "v9-speed-y-sel" not in css_txt
    assert ".v9-speed-bridge-bar {" in css_txt and ".v9-bridge-select {" in help_css_txt
    assert "font-size: 0.625rem" in css_txt.split(".v9-speed-axis-cap {", 1)[1].split("}", 1)[0]
    assert "margin-inline-end" in css_txt.split(".v9-speed-swatch {", 1)[1].split("}", 1)[0]

    plot_loads = "\n".join(f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);' for f in ("v9_speed_log.js", "v9_speed_trends.js", "v9_speed_runs.js", "v9_speed_plot.js"))
    plot_vm = f"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
function mkEl(tag) {{
  return {{ tagName: tag.toUpperCase(), style: {{}}, attrs: {{}}, children: [], textContent: "", clientWidth: 900, clientHeight: 280,
    get firstChild() {{ return this.children[0] || null; }},
    appendChild(c) {{ this.children.push(c); return c; }}, removeChild(c) {{ const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); }},
    setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return this.attrs[k] ?? null; }},
    classList: {{ add() {{}}, remove() {{}} }}, addEventListener() {{}}, querySelector: () => null, getBoundingClientRect: () => ({{ width: 900, height: 280 }}),
  }};
}}
const ctx = {{ window: null, globalThis: null, Math, Number, String, Array, Object, Set, Map, WeakMap, WeakSet, Int32Array, Error, JSON, RegExp, console, document: {{ createElement: mkEl, createElementNS: (_ns, t) => mkEl(t), addEventListener() {{}} }} }};
ctx.window = ctx.globalThis = ctx;
{plot_loads}
const host = mkEl("div"), payload = {json.dumps(p14)}, palette = {{ hydrogen: "#2563eb", neon: "#7c3aed", carbon: "#0f766e", helium: "#d97706", claude_sonnet_5_5: "#dc2626" }};
const collect = (root) => {{ const d = [], r = []; (function walk(n) {{ const t = (n.attrs.class || "").split(/\\s+/); if (t.includes("v9-speed-dot")) d.push(n); if (t.includes("v9-speed-ring")) r.push(n); n.children.forEach(walk); }})(root); return {{ d, r }}; }};
const checkRings = (rings) => {{
  assert.strictEqual(new Set(rings.map((r) => r.attrs["data-speed-pop-id"])).size, rings.length);
  for (const r of rings) {{ const st = r.children.find((c) => c.tagName === "CIRCLE").attrs.stroke; assert.notStrictEqual(st, "var(--text-primary)"); assert.ok(Object.values(palette).includes(st), "Unexpected ring stroke: " + st); }}
}};
ctx.AgyV9.SpeedPlot.renderPlot(host, {{ data: payload, view: "models", overlay: "scatter", getColor: (k) => palette[k] || "#111111" }});
const {{ d: dots, r: spanRings }} = collect(host);
assert.strictEqual(dots.length, payload.scatter_runs.length);
assert.strictEqual(spanRings.length, payload.by_model.length);
assert.ok(spanRings.every((r) => r.attrs["data-span-badge"] === "S"));
checkRings(spanRings);
ctx.AgyV9.SpeedPlot.renderPlot(host, {{ data: payload, view: "models", overlay: "scatter", difficulty: "split", getColor: (k) => palette[k] || "#111111" }});
const {{ d: dotsSplit, r: effRings }} = collect(host);
assert.strictEqual(dotsSplit.length, payload.scatter_runs.length);
assert.strictEqual(effRings.length, payload.effort_medians.models.length);
checkRings(effRings);
const host2 = mkEl("div");
ctx.AgyV9.SpeedPlot.renderPlot(host2, {{ data: {{ runs: [{{ r: "lead-architect", e: "H", sps: 1.2, fp: 90, rw: 5, clean: 90, b: "5h", n: 1 }}], effort_medians: {{ subagents: [{{ key: "lead-architect", sps: 1.2, clean: 90 }}] }} }}, view: "subagents", overlay: "scatter", difficulty: "split" }});
assert.strictEqual(collect(host2).r.length, 0);
console.log(JSON.stringify({{ ok: true }}));
"""
    assert _run_node(tmp_path, "test_speed_plot.cjs", plot_vm)["ok"] is True
