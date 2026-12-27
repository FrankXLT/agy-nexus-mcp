"""tests/test_v510_wave2_push_approve_editable_leases.py — Wave 2 Push, /web/approve & Editable Leases."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from pywebpush import WebPushException

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    config as cfg,
    dual_leases,
    error_telemetry,
    gemini_budget,
    handoff_queue_store,
    lease_requests,
    lease_web_routes,
    notifications_web_api,
    passkey_auth,
    passkey_store,
    quota_history,
    relay_bus,
    relay_store,
    session_leases,
    sessions as sess_mod,
    tools_session,
    web_auth_routes,
    web_push,
    web_routes,
    webhook_notifier,
    wire_schemas,
)

_PHRASE = "harbor-slate-wave2-passphrase"
_PID_A = "10000000-0000-4000-8000-000000000001"
_PID_B = "10000000-0000-4000-8000-000000000002"
_TEST_PROJECTS = {
    _PID_A: {"name": "Alpha Core", "slug": "alpha-core"},
    _PID_B: {"name": "Beta Platform", "slug": "beta-platform"},
}


def _setup_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create isolated workspace, DB, config, and bg_dir without touching live user state."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir = data_dir / "brain"
    proj_dir = ws_dir / "projects"
    cfg_ws_dir = ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    ws_a = proj_dir / _TEST_PROJECTS[_PID_A]["slug"]
    ws_b = proj_dir / _TEST_PROJECTS[_PID_B]["slug"]
    for pid, ws_p in ((_PID_A, ws_a), (_PID_B, ws_b)):
        ws_p.mkdir(parents=True, exist_ok=True)
        (ws_p / "README.md").write_text(f"# {pid}\n", encoding="utf-8")
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps(
                {
                    "id": pid,
                    "name": _TEST_PROJECTS[pid]["name"],
                    "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]},
                }
            ),
            encoding="utf-8",
        )
    conv_a = "11111111-1111-4111-8111-111111111111"
    con = sqlite3.connect(str(db_file))
    con.execute(
        "CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, "
        "status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)"
    )
    con.execute(
        "INSERT INTO conversation_summaries VALUES (?, 'Wave2 Alpha Session', ?, 'IDLE', 5, '2026-12-06T12:00:00Z', 0, 0, ?)",
        (conv_a, _PID_A, json.dumps([f"file://{ws_a}"])),
    )
    con.commit()
    con.close()
    (brain_dir / conv_a).mkdir(parents=True, exist_ok=True)
    (brain_dir / conv_a / "task.md").write_text("# Wave2 Alpha Session\n", encoding="utf-8")

    attrs = {
        "AGY_DATA_DIR": data_dir,
        "AGY_BRAIN_DIR": brain_dir,
        "AGY_BG_DIR": bg_dir,
        "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir,
        "AGY_PROJECTS_DIR": proj_dir,
        "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": cfg_ws_dir,
        "AGY_GITLAB_DIR": proj_dir,
        "AGY_CONFIG_DIR": cfg_dir,
        "STATE_FILE": tmp_path / "session_state.json",
    }
    for mod in (
        cfg, passkey_store, passkey_auth, web_auth_routes, session_leases,
        lease_requests, relay_bus, web_push, webhook_notifier, notifications_web_api,
        web_routes, relay_store, handoff_queue_store, quota_history, error_telemetry,
        tools_session, sess_mod, wire_schemas, gemini_budget,
    ):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(cfg, "PASS_HASH", cfg.normalize_phrase(_PHRASE))
    monkeypatch.setattr(cfg, "PATH_SECRET", "wave2-path-secret")
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", _PHRASE)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    monkeypatch.setattr(
        cfg,
        "SESSION_STATE",
        {
            "unlocked_at": 0.0,
            "selected_session": "",
            "selected_workspace": "",
            "selected_workspace_uris": [],
            "selected_project": "",
            "selected_project_name": "",
            "active_contexts": {},
            "pinned_calls": 0,
            "session_workspace_map": {},
            "session_workspace_uris_map": {},
            "session_project_map": {},
            "session_project_name_map": {},
            "session_title_map": {},
        },
    )
    relay_bus._SUBSCRIBERS.clear()
    lease_requests._WAITERS.clear()
    web_routes._STATS_CACHE.clear()
    return {"bg": bg_dir, "cfg": cfg_dir, "ws_a": ws_a, "ws_b": ws_b, "conv_a": conv_a, "pid_a": _PID_A, "pid_b": _PID_B}


def _run_web_req(
    path: str,
    *,
    method: str = "GET",
    headers: list[tuple[bytes, bytes]] | None = None,
    body: bytes = b"",
    raw_qs: str = "",
    client: tuple[str, int] = ("127.0.0.1", 50000),
) -> tuple[bool, int, dict[str, str], bytes]:
    """Execute one ASGI HTTP request through web_routes.handle_web_request."""
    hdrs, sent, body_sent = headers or [], [], False
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "scheme": "http",
        "client": client,
        "headers": hdrs,
        "query_string": raw_qs.encode("latin-1"),
    }

    async def receive() -> dict[str, Any]:
        nonlocal body_sent
        if body_sent:
            return {"type": "http.disconnect"}
        body_sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    handled = asyncio.run(
        web_routes.handle_web_request(scope, receive, send, WEB_DIR, path.rstrip("/"), method, hdrs, raw_qs=raw_qs)
    )
    if not sent:
        return handled, 0, {}, b""
    start = next(m for m in sent if m["type"] == "http.response.start")
    resp_hdrs = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}
    resp_body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return handled, int(start["status"]), resp_hdrs, resp_body


def _run_node_cjs(tmp_path: Path, filename: str, script_body: str) -> dict[str, Any]:
    """Run a self-contained Node CommonJS VM harness and return parsed JSON stdout."""
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for Wave 2 frontend VM tests"
    runner = tmp_path / filename
    runner.write_text(script_body, encoding="utf-8")
    proc = subprocess.run([node_bin, str(runner)], capture_output=True, text=True, check=False, timeout=10)
    assert proc.returncode == 0, f"Node harness {filename} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


def _sample_sub(idx: int) -> dict[str, Any]:
    return {
        "endpoint": f"https://push.example.com/v1/send/{idx}",
        "keys": {"p256dh": f"BPubKeySample{idx:02d}_AAAAAAAAAAAAAAAAAAAA", "auth": f"AuthSample{idx:02d}AA"},
    }


# =============================================================================
# Pillar 1: Urgency-High Parallel Web Push (web_push.py)
# =============================================================================


def test_wave2_p1_default_vapid_subject_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    """_default_vapid_subject resolves AGY_VAPID_SUBJECT / AG_BRIDGE_DOMAIN / public URLs and rejects localhost."""
    for k in ("AGY_VAPID_SUBJECT", "AG_BRIDGE_DOMAIN", "AG_BRIDGE_PUBLIC_URL", "AG_BRIDGE_OVERWATCH_URL", "_DERIVED_SECRETS_PUBLIC_URL"):
        monkeypatch.delenv(k, raising=False)

    assert web_push._default_vapid_subject() == "mailto:nexus@localhost"

    # Reject localhost / 127.0.0.1 / ::1 in AG_BRIDGE_DOMAIN and .localhost in URLs
    monkeypatch.setenv("AG_BRIDGE_DOMAIN", "localhost")
    monkeypatch.setenv("AG_BRIDGE_PUBLIC_URL", "http://127.0.0.1:8080")
    monkeypatch.setenv("AG_BRIDGE_OVERWATCH_URL", "https://sub.localhost/web")
    assert web_push._default_vapid_subject() == "mailto:nexus@localhost"

    monkeypatch.setenv("AG_BRIDGE_DOMAIN", "::1")
    monkeypatch.setenv("_DERIVED_SECRETS_PUBLIC_URL", "https://relay.example.org/overwatch")
    assert web_push._default_vapid_subject() == "mailto:nexus@relay.example.org"

    monkeypatch.setenv("AG_BRIDGE_DOMAIN", "Nexus.Example.COM.")
    assert web_push._default_vapid_subject() == "mailto:nexus@nexus.example.com"

    monkeypatch.setenv("AGY_VAPID_SUBJECT", "mailto:ops@custom.example.org")
    assert web_push._default_vapid_subject() == "mailto:ops@custom.example.org"


def test_wave2_p1_ensure_vapid_keys_upgrades_localhost_without_regenerating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ensure_vapid_keys upgrades mailto:nexus@localhost -> AG_BRIDGE_DOMAIN without rotating keys."""
    env = _setup_env(tmp_path, monkeypatch)
    for k in ("AGY_VAPID_SUBJECT", "AG_BRIDGE_DOMAIN", "AG_BRIDGE_PUBLIC_URL", "AG_BRIDGE_OVERWATCH_URL", "_DERIVED_SECRETS_PUBLIC_URL"):
        monkeypatch.delenv(k, raising=False)

    initial = web_push.ensure_vapid_keys(env["bg"])
    assert initial["subject"] == "mailto:nexus@localhost"
    vapid_path = env["bg"] / web_push.VAPID_FILENAME
    assert stat.S_IMODE(vapid_path.stat().st_mode) == 0o600

    # Upgrade to AG_BRIDGE_DOMAIN without regenerating keypair
    monkeypatch.setenv("AG_BRIDGE_DOMAIN", "push.example.net")
    upgraded = web_push.ensure_vapid_keys(env["bg"])
    assert upgraded["subject"] == "mailto:nexus@push.example.net"
    assert upgraded["public_key"] == initial["public_key"]
    assert upgraded["private_pem"] == initial["private_pem"]

    persisted = json.loads(vapid_path.read_text(encoding="utf-8"))
    assert persisted["subject"] == "mailto:nexus@push.example.net"
    assert persisted["public_key"] == initial["public_key"]

    # Non-localhost custom subject is preserved even if AG_BRIDGE_DOMAIN changes
    monkeypatch.setenv("AG_BRIDGE_DOMAIN", "other.example.net")
    kept = web_push.ensure_vapid_keys(env["bg"])
    assert kept["subject"] == "mailto:nexus@push.example.net"


def test_wave2_p1_build_push_headers_urgency_and_topic() -> None:
    """_build_push_headers sets Urgency: high and deterministic sanitized Topic <= 32 chars."""
    h1 = web_push._build_push_headers({"data": {"request_id": "lreq_abc!@#1234567890_extra_long_suffix"}})
    assert h1["Urgency"] == "high"
    assert h1["Topic"].startswith("lease-lreq_abc---1234567890")
    assert len(h1["Topic"]) <= 32
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,32}", h1["Topic"])

    h2 = web_push._build_push_headers({"urgency": "normal", "id": "notice:42/hello world"})
    assert h2 == {"Urgency": "normal", "Topic": "notice-42-hello-world"}

    h3 = web_push._build_push_headers({"urgency": "bogus"})
    assert h3 == {"Urgency": "high", "Topic": "nexus-alert"}


def test_wave2_p1_send_push_concurrent_fanout_and_pruning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """send_push_notification fans out concurrently, passes fresh claims/headers/ttl/timeouts, updates timestamps, and prunes 404/410."""
    env = _setup_env(tmp_path, monkeypatch)
    monkeypatch.setenv("AG_BRIDGE_DOMAIN", "notify.example.org")
    for idx in range(1, 6):
        web_push.upsert_subscription(_sample_sub(idx), label=f"Device {idx}", bg_dir=env["bg"])

    monkeypatch.setattr(web_push, "_validate_push_target", lambda ep, resolve_dns=True: (["93.184.216.34"], True))

    calls: list[dict[str, Any]] = []
    calls_lock = threading.Lock()
    delay_s = 0.14

    def fake_webpush(**kwargs: Any) -> None:
        ep = kwargs["subscription_info"]["endpoint"]
        with calls_lock:
            calls.append(kwargs)
        time.sleep(delay_s)
        if ep.endswith("/4"):
            exc = WebPushException("Gone")
            exc.response = type("Resp", (), {"status_code": 410})()
            raise exc
        if ep.endswith("/5"):
            exc = WebPushException("Not Found")
            exc.response = type("Resp", (), {"status_code": 404})()
            raise exc
        if ep.endswith("/3"):
            exc = WebPushException("Server Error")
            exc.response = type("Resp", (), {"status_code": 500})()
            raise exc

    monkeypatch.setattr(web_push, "webpush", fake_webpush)

    t0 = time.monotonic()
    res = web_push.send_push_notification(
        {
            "title": "Lease Request",
            "body": "Approve request",
            "event": "lease_approval",
            "data": {
                "request_id": "lreq_wave2_concurrent",
                "match_code": "W2P1",
                "leaked_token": "nxl_shouldNeverAppearInPushPayload123456",
            },
        },
        bg_dir=env["bg"],
    )
    elapsed = time.monotonic() - t0

    assert res == {"ok": True, "sent": 2, "pruned": 2, "failed": 1}
    # 5 subscriptions each sleeping 0.14s sequentially would take >= 0.70s; concurrent ThreadPoolExecutor finishes near ~0.15-0.35s
    assert elapsed < delay_s * 3.2, f"Expected concurrent fanout, took {elapsed:.3f}s"
    assert len(calls) == 5

    vapid_objs = [id(c["vapid_private_key"]) for c in calls]
    claim_objs = [id(c["vapid_claims"]) for c in calls]
    session_objs = [id(c["requests_session"]) for c in calls]
    assert len(set(vapid_objs)) == 5
    assert len(set(claim_objs)) == 5
    assert len(set(session_objs)) == 5

    for c in calls:
        assert c["vapid_claims"] == {"sub": "mailto:nexus@notify.example.org"}
        assert c["headers"] == {"Urgency": "high", "Topic": "lease-lreq_wave2_concurrent"}
        assert c["ttl"] == 300
        assert c["timeout"] == (2.5, 4.0)
        assert "nxl_" not in c["data"]

    remaining = web_push.list_subscriptions(env["bg"])
    rem_by_label = {item["label"]: item for item in remaining}
    assert set(rem_by_label.keys()) == {"Device 1", "Device 2", "Device 3"}
    assert rem_by_label["Device 1"]["last_sent_at"] is not None
    assert rem_by_label["Device 2"]["last_sent_at"] is not None
    assert rem_by_label["Device 3"]["last_sent_at"] is None


# =============================================================================
# Pillar 2: Service Worker 1-Tap Approve & /web/approve Fallback (web/sw.js)
# =============================================================================


_SW_HARNESS_JS = r"""
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const swSource = fs.readFileSync(process.argv[2] || __SW_PATH__, "utf-8");

function runScenario(pathname, fetchImpl, clientsList = []) {
  const listeners = {};
  const notifications = [];
  const openedWindows = [];
  const fetchCalls = [];
  const postedMsgs = [];

  const clients = clientsList.map((c) => ({
    url: c.url,
    focus: async () => { c.focused = true; },
    postMessage: (m) => { postedMsgs.push({ url: c.url, msg: m }); },
  }));

  const selfObj = {
    location: { origin: "https://nexus.example.org", pathname },
    skipWaiting: () => {},
    clients: {
      claim: async () => {},
      matchAll: async () => clients,
      openWindow: async (url) => {
        openedWindows.push(url);
        const w = { url, postMessage: (m) => postedMsgs.push({ url, msg: m }) };
        return w;
      },
    },
    registration: {
      showNotification: async (title, options) => {
        notifications.push({ title, options });
      },
    },
    addEventListener: (name, fn) => { (listeners[name] = listeners[name] || []).push(fn); },
  };

  const sandbox = {
    URL,
    Set,
    Map,
    Promise,
    Number,
    String,
    Boolean,
    Math,
    JSON,
    RegExp,
    encodeURIComponent,
    self: selfObj,
    caches: {
      open: async () => ({ put: async () => {}, match: async () => null }),
      keys: async () => [],
      delete: async () => true,
      match: async () => null,
    },
    fetch: async (url, init) => {
      fetchCalls.push({ url, init, parsedBody: init && init.body ? JSON.parse(init.body) : null });
      return fetchImpl(url, init);
    },
  };
  vm.createContext(sandbox);
  vm.runInContext(swSource, sandbox);

  async function fire(name, eventObj) {
    const waiters = [];
    const ev = Object.assign({}, eventObj, { waitUntil: (p) => waiters.push(Promise.resolve(p)) });
    for (const fn of listeners[name] || []) fn(ev);
    await Promise.all(waiters);
  }

  return { sandbox, notifications, openedWindows, fetchCalls, postedMsgs, clients, fire };
}

(async () => {
  // 1. NETWORK_ONLY_HTML_PATHS & isNetworkOnlyRequest
  const s1 = runScenario("/web/sw.js", async () => ({ ok: true, status: 200 }));
  const paths = vm.runInContext("Array.from(NETWORK_ONLY_HTML_PATHS)", s1.sandbox);
  assert.ok(paths.includes("/web/approve"));
  assert.ok(paths.includes("/web/approve/"));
  assert.ok(paths.includes("/web/approve.html"));
  for (const p of ["/web/approve", "/web/approve/", "/web/approve.html", "/sec99/web/approve", "/sec99/web/approve.html"]) {
    const u = new URL("https://nexus.example.org" + p);
    assert.equal(s1.sandbox.isNetworkOnlyRequest({ method: "GET", headers: { get: () => "" } }, u), true, p);
  }

  // 2. push actions: 8h vs standing
  await s1.fire("push", {
    data: {
      json: () => ({
        title: "Lease Approval",
        event: "lease_approval",
        data: { event: "lease_approval", request_id: "lreq_8h", default_duration_hours: 8, default_revisit_seconds: 3600, caller_project: "Alpha", match_code: "AA11" },
      }),
    },
  });
  await s1.fire("push", {
    data: {
      json: () => ({
        title: "Standing Request",
        event: "lease_approval",
        data: { event: "lease_approval", request_id: "lreq_st", standing: true, caller_project: "Beta", match_code: "BB22" },
      }),
    },
  });
  assert.deepEqual(JSON.parse(JSON.stringify(s1.notifications[0].options.actions)), [
    { action: "approve_8h", title: "Approve (8h)" },
    { action: "deny", title: "Deny" },
  ]);
  assert.equal(s1.notifications[0].options.requireInteraction, true);
  assert.deepEqual(JSON.parse(JSON.stringify(s1.notifications[1].options.actions)), [
    { action: "approve_standing", title: "Approve Standing" },
    { action: "deny", title: "Deny" },
  ]);

  // 3. notificationclick: Approve (8h) success -> POST + broadcast, no openWindow
  const s2 = runScenario(
    "/web/sw.js",
    async () => ({ ok: true, status: 200 }),
    [{ url: "https://nexus.example.org/web" }]
  );
  await s2.fire("notificationclick", {
    action: "approve_8h",
    notification: { close: () => {}, data: { request_id: "lreq_8h", default_duration_hours: 8, default_revisit_seconds: 7200 } },
  });
  assert.equal(s2.fetchCalls.length, 1);
  assert.equal(s2.fetchCalls[0].url, "/web/api/leases/requests/lreq_8h/respond");
  assert.equal(s2.fetchCalls[0].init.method, "POST");
  assert.equal(s2.fetchCalls[0].init.credentials, "include");
  assert.deepEqual(s2.fetchCalls[0].parsedBody, { action: "approve", duration_hours: 8, revisit_seconds: 7200 });
  assert.equal(s2.openedWindows.length, 0);
  assert.equal(s2.postedMsgs[0].msg.type, "nexus:lease_resolved");
  assert.equal(s2.postedMsgs[0].msg.status, "APPROVED");

  // 4. notificationclick: Approve (2h) with default_revisit_seconds=14400 clamps revisit_seconds -> 7200
  const s3 = runScenario("/web/sw.js", async () => ({ ok: true, status: 200 }));
  await s3.fire("notificationclick", {
    action: "approve_2h",
    notification: { close: () => {}, data: { request_id: "lreq_2h", default_duration_hours: 2, default_revisit_seconds: 14400 } },
  });
  assert.deepEqual(s3.fetchCalls[0].parsedBody, { action: "approve", duration_hours: 2, revisit_seconds: 7200 });

  // 5. notificationclick: HTTP 401 failure falls back to opening /web/approve?lease_request=<id> (and secret prefix)
  const s4 = runScenario("/sec77/web/sw.js", async () => ({ ok: false, status: 401 }));
  await s4.fire("notificationclick", {
    action: "approve_8h",
    notification: { close: () => {}, data: { request_id: "lreq_unauth", default_duration_hours: 8 } },
  });
  assert.equal(s4.fetchCalls[0].url, "/sec77/web/api/leases/requests/lreq_unauth/respond");
  assert.deepEqual(s4.openedWindows, ["/sec77/web/approve?lease_request=lreq_unauth"]);

  // 6. notificationclick: network error also opens /web/approve?lease_request=<id>
  const s5 = runScenario("/web/sw.js", async () => { throw new Error("offline"); });
  await s5.fire("notificationclick", {
    action: "deny",
    notification: { close: () => {}, data: { request_id: "lreq_neterr" } },
  });
  assert.deepEqual(s5.fetchCalls[0].parsedBody, { action: "deny" });
  assert.deepEqual(s5.openedWindows, ["/web/approve?lease_request=lreq_neterr"]);

  console.log(JSON.stringify({ ok: true }));
})();
"""


def test_wave2_p2_service_worker_one_tap_approve_and_fallback(tmp_path: Path) -> None:
    """Verify web/sw.js network-only paths, push actions, 1-tap POST clamping, and /web/approve fallback."""
    script = _SW_HARNESS_JS.replace("__SW_PATH__", json.dumps(str(WEB_DIR / "sw.js")))
    out = _run_node_cjs(tmp_path, "test_sw.cjs", script)
    assert out == {"ok": True}


# =============================================================================
# Pillar 3: Frame-1 Boot Injection & < 15 KB Zero-Chart /web/approve
# =============================================================================


def _extract_boot_auth(html_text: str) -> dict[str, Any]:
    m = re.search(r"window\.__AGY_BOOT_AUTH=(\{.*?\});</script>", html_text)
    assert m, "Missing window.__AGY_BOOT_AUTH script injection"
    return json.loads(m.group(1).replace("<\\/", "</"))


def test_wave2_p3_approve_html_size_zero_charts_and_boot_injection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/web and /web/approve embed scrubbed boot auth when unlocked, omit secrets when locked, and approve.html stays < 15 KB."""
    env = _setup_env(tmp_path, monkeypatch)

    raw_approve = (WEB_DIR / "approve.html").read_bytes()
    assert len(raw_approve) < 15360, f"approve.html raw size {len(raw_approve)} exceeds 15 KB"
    raw_text = raw_approve.decode("utf-8")
    assert "echarts" not in raw_text.lower()
    assert "v9_studio_" not in raw_text

    # Seed a pending lease request containing an nxl_ secret substring that must be scrubbed
    session_leases.set_lease_defaults(env["bg"], max_duration_hours=8, revisit_seconds=7200)
    req_box: dict[str, Any] = {}
    t = threading.Thread(
        target=lambda: req_box.update(
            lease_requests.create_and_wait_lease_request(
                caller_project="CallerProj",
                session_identifier=env["conv_a"],
                reason="Review with nxl_fakeSecretTokenValue123456",
                bg_dir=env["bg"],
                timeout_s=0.05,
                chat_label="Chat nxl_anotherSecretLeaseToken999",
                scope="read_write",
            )
        )
    )
    t.start()
    t.join(timeout=2.0)
    assert req_box.get("request_id")

    # 1. Unlocked via passkey session cookie on /web and /web/approve
    sess = passkey_store.issue_web_session(env["bg"], is_https=False, credential_id="cred-w2")
    cookie_hdr = [(b"cookie", f"{passkey_store.SESSION_COOKIE_NAME}={sess['cookie_value']}".encode("utf-8"))]

    for path in ("/web", "/web/approve"):
        handled, st_code, hdrs, body = _run_web_req(path, headers=cookie_hdr)
        assert handled and st_code == 200
        html_str = body.decode("utf-8")
        assert "nxl_fakeSecretTokenValue123456" not in html_str
        assert "nxl_anotherSecretLeaseToken999" not in html_str
        assert "no-store" in hdrs.get("cache-control", "")
        vary_tokens = {v.strip().lower() for v in hdrs.get("vary", "").split(",")}
        assert {"accept-encoding", "cookie"}.issubset(vary_tokens)

        boot = _extract_boot_auth(html_str)
        assert boot["unlocked"] is True
        assert boot["lease_defaults"] == {"max_duration_hours": 8, "revisit_seconds": 7200}
        assert len(boot["pending_lease_requests"]) == 1
        assert boot["pending_lease_requests"][0]["request_id"] == req_box["request_id"]
        assert "[REDACTED_LEASE_TOKEN]" in boot["pending_lease_requests"][0]["reason"]
        if path == "/web/approve":
            assert len(body) < 15360, f"Rendered unlocked /web/approve size {len(body)} exceeds 15 KB"
            assert "echarts" not in html_str.lower()
            assert "v9_studio_" not in html_str
            _, gz_st, gz_hdrs, gz_body = _run_web_req(
                path, headers=[*cookie_hdr, (b"accept-encoding", b"gzip")]
            )
            assert gz_st == 200
            assert gz_hdrs.get("content-encoding") == "gzip"
            assert len(gz_body) < 15360, f"Gzipped /web/approve size {len(gz_body)} exceeds 15 KB"

    # 2. Locked from an unapproved remote IP strips password login form & omits pending requests/defaults
    for path in ("/web", "/web/approve"):
        handled, st_code, hdrs, body = _run_web_req(path, client=("198.51.100.42", 50000))
        assert handled and st_code == 200
        html_str = body.decode("utf-8")
        if path == "/web/approve":
            assert len(body) < 15360, f"Rendered locked /web/approve size {len(body)} exceeds 15 KB"
            assert "echarts" not in html_str.lower()
            assert "v9_studio_" not in html_str
        boot = _extract_boot_auth(html_str)
        assert boot["unlocked"] is False
        assert boot["password_allowed"] is False
        assert "pending_lease_requests" not in boot
        assert "lease_defaults" not in boot
        assert 'id="v9UnlockForm"' not in html_str
        assert 'id="v9PassInput"' not in html_str
        assert "no-store" in hdrs.get("cache-control", "")
        vary_tokens = {v.strip().lower() for v in hdrs.get("vary", "").split(",")}
        assert {"accept-encoding", "cookie"}.issubset(vary_tokens)
        assert 'id="v9PasskeyUnlockBtn"' in html_str

    # Also verify locked /web/approve from approved IP (password_allowed=True) is < 15360 bytes
    handled, st_code, _, locked_local_body = _run_web_req("/web/approve", client=("127.0.0.1", 50000))
    assert handled and st_code == 200
    assert len(locked_local_body) < 15360

    # 3. Secret-prefixed /<secret>/web/approve GET and POST-303 redirect
    handled, st_code, _, body = _run_web_req("/wave2-path-secret/web/approve", headers=cookie_hdr)
    assert handled and st_code == 200
    assert _extract_boot_auth(body.decode("utf-8"))["unlocked"] is True

    handled, st_code, hdrs, _ = _run_web_req("/wave2-path-secret/web/approve", method="POST", body=b"pw=demo")
    assert handled and st_code == 303
    assert hdrs.get("location") == "/wave2-path-secret/web/approve"
    assert "no-store" in hdrs.get("cache-control", "")


_APPROVE_VM_JS = r"""
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const htmlText = fs.readFileSync(__APPROVE_HTML__, "utf-8");
const scripts = [...htmlText.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
assert.equal(scripts.length, 2, "Expected theme script + app script in approve.html");

function buildApproveEnv({ search = "", pathname = "/web/approve", bootAuth = null, hasWebAuthn = true, fetchImpl = null }) {
  const byId = {};
  const all = [];

  function makeElem(tag, id, attrs = {}) {
    const cls = new Set((attrs.class || "").split(/\s+/).filter(Boolean));
    const listeners = {};
    const nodeAttrs = Object.assign({}, attrs);
    const dataset = new Proxy({}, { set: (t, k, v) => { t[k] = String(v); return true; } });
    for (const [k, v] of Object.entries(attrs)) {
      if (k.startsWith("data-")) {
        dataset[k.slice(5).replace(/-([a-z0-9])/g, (_, c) => c.toUpperCase())] = String(v);
      }
    }
    const el = {
      tagName: tag.toUpperCase(),
      _id: id || "",
      _html: "",
      _text: attrs.text || "",
      children: [],
      parentNode: null,
      dataset,
      disabled: false,
      checked: false,
      value: attrs.value || "",
      content: attrs.content || "",
      href: attrs.href || "",
      options: [],
      classList: {
        add: (...c) => c.forEach((x) => cls.add(x)),
        remove: (...c) => c.forEach((x) => cls.delete(x)),
        contains: (x) => cls.has(x),
        toggle: (x, f) => (f === undefined ? (cls.has(x) ? cls.delete(x) : cls.add(x)) : (f ? cls.add(x) : cls.delete(x))),
      },
      setAttribute: (k, v) => { nodeAttrs[k] = String(v); if (k === "id") el.id = String(v); },
      getAttribute: (k) => (k in nodeAttrs ? String(nodeAttrs[k]) : null),
      addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
      dispatchEvent: (ev) => {
        const e = Object.assign({ preventDefault: () => {}, target: el }, ev);
        for (const fn of listeners[e.type] || []) fn(e);
      },
      appendChild: (c) => { el.children.push(c); c.parentNode = el; return c; },
      append: (...a) => a.forEach((c) => { if (c) el.appendChild(c); }),
      closest: (sel) => {
        if (sel === "[data-dur],[data-idle]" && (dataset.dur || dataset.idle)) return el;
        return el.parentNode ? el.parentNode.closest(sel) : null;
      },
      focus: () => {},
    };
    Object.defineProperty(el, "id", {
      get: () => el._id,
      set: (v) => { el._id = String(v || ""); if (el._id) byId[el._id] = el; },
    });
    Object.defineProperty(el, "lastChild", {
      get: () => el.children[el.children.length - 1] || null,
    });
    Object.defineProperty(el, "textContent", { get: () => el._text, set: (v) => { el._text = String(v ?? ""); } });
    Object.defineProperty(el, "innerHTML", {
      get: () => el._html,
      set: (v) => {
        el._html = String(v ?? "");
        for (const m of el._html.matchAll(/id="([^"]+)"/g)) {
          if (!byId[m[1]]) makeElem("dd", m[1], {});
        }
      },
    });
    if (id) byId[id] = el;
    all.push(el);
    return el;
  }

  const docEl = makeElem("html", "", {});
  const metas = [0, 1, 2, 3].map(() => makeElem("meta", "", {}));
  const linkWeb = makeElem("a", "", { href: "/web" });
  for (const id of [
    "v9AuthOverlay", "v9AuthDesc", "v9PasskeyUnlockRow", "v9PasskeyUnlockBtn",
    "v9PasskeySupportNote", "v9RecoveryUnavailableNote", "v9PasswordUnlockRow",
    "v9UnlockForm", "v9PassInput", "v9UnlockBtn", "v9AuthStatus",
    "v9AppShell", "reqP", "codeV", "dl", "scopeS", "coRow", "coChk",
    "durR", "idlR", "reqSt", "denyB", "appB", "doneP", "doneT", "doneS", "doneB",
  ]) makeElem(id === "scopeS" ? "select" : "div", id, {});

  const durSeg = makeElem("div", "", { class: "seg" });
  const idlSeg = makeElem("div", "", { class: "seg" });
  byId.durR.appendChild(durSeg);
  byId.idlR.appendChild(idlSeg);
  byId.v9PasskeyUnlockRow.classList.add("hidden");
  byId.v9PasskeyUnlockBtn.classList.add("hidden");
  byId.v9PasswordUnlockRow.classList.add("hidden");
  byId.v9RecoveryUnavailableNote.classList.add("hidden");
  byId.v9AppShell.classList.add("hidden");
  byId.coRow.classList.add("hidden");
  byId.doneP.classList.add("hidden");
  byId.scopeS.value = "read_only";

  const fetchCalls = [];
  const intervals = [];
  const doc = {
    documentElement: docEl,
    createElement: (tag) => makeElem(tag, "", {}),
    getElementById: (id) => byId[id] || null,
    querySelectorAll: (sel) => {
      if (sel === "meta") return metas;
      if (sel === 'a[href="/web"]') return [linkWeb];
      return [];
    },
  };
  const win = {
    __AGY_BOOT_AUTH: bootAuth,
    location: { search, pathname },
    PublicKeyCredential: hasWebAuthn ? { parseRequestOptionsFromJSON: (o) => o } : undefined,
    close: () => {},
  };
  const ctx = {
    window: win,
    document: doc,
    location: win.location,
    close: win.close,
    navigator: { credentials: hasWebAuthn ? { get: async () => ({ id: "cred", rawId: new Uint8Array([1]), type: "public-key", response: {} }) } : {} },
    localStorage: { getItem: () => null },
    matchMedia: () => ({ matches: false }),
    URLSearchParams,
    Uint8Array,
    atob: (s) => Buffer.from(s, "base64").toString("binary"),
    btoa: (s) => Buffer.from(s, "binary").toString("base64"),
    encodeURIComponent,
    setInterval: (fn, ms) => { const h = { fn, ms }; intervals.push(h); return h; },
    clearInterval: (h) => { h.cleared = true; },
    fetch: async (url, init) => {
      fetchCalls.push({ url, init, body: init && init.body ? JSON.parse(init.body) : null });
      if (fetchImpl) return fetchImpl(url, init);
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(scripts[0], ctx);
  vm.runInContext(scripts[1], ctx);
  return { byId, docEl, metas, durPills: durSeg.children, idlePills: idlSeg.children, fetchCalls, intervals, linkWeb };
}

(async () => {
  // 1. ?theme=dark + locked passkey-only
  const e1 = buildApproveEnv({
    search: "?theme=dark",
    bootAuth: { unlocked: false, has_passkeys: true, password_allowed: false },
    hasWebAuthn: true,
  });
  assert.equal(e1.docEl.dataset.theme, "dark");
  assert.equal(e1.metas[2].content, "dark");
  assert.equal(e1.byId.v9PasskeyUnlockRow.classList.contains("hidden"), false);
  assert.equal(e1.byId.v9PasskeyUnlockBtn.classList.contains("hidden"), false);
  assert.equal(e1.byId.v9PasswordUnlockRow.classList.contains("hidden"), true);

  // 2. Locked with no passkeys & password_allowed=true shows password row
  const e2 = buildApproveEnv({
    bootAuth: { unlocked: false, has_passkeys: false, password_allowed: true },
  });
  assert.equal(e2.byId.v9PasswordUnlockRow.classList.contains("hidden"), false);
  assert.equal(e2.byId.v9PasskeyUnlockRow.classList.contains("hidden"), true);

  // 3. Unlocked Frame-1 with default 2h / 4h-idle clamps idle -> 7200 and disables 4h idle pill; secret prefix preserved
  const e3 = buildApproveEnv({
    pathname: "/sec42/web/approve",
    search: "?lease_request=lreq_frame1",
    bootAuth: {
      unlocked: true,
      lease_defaults: { max_duration_hours: 2, revisit_seconds: 14400 },
      pending_lease_requests: [{
        request_id: "lreq_frame1",
        match_code: "F1OK",
        project_id: "p1",
        project_name: "Alpha",
        caller_project: "Beta",
        session_title: "Target",
        scope: "read_write",
        reason: "Need edit",
        remaining_s: 120,
      }],
    },
  });
  assert.equal(e3.linkWeb.href, "/sec42/web");
  assert.equal(e3.byId.v9AppShell.classList.contains("hidden"), false);
  assert.equal(e3.byId.codeV.textContent, "F1OK");
  assert.equal(e3.durPills[0].getAttribute("aria-pressed"), "true"); // 2h
  assert.equal(e3.idlePills[1].getAttribute("aria-pressed"), "true"); // 7200 (2h)
  assert.equal(e3.idlePills[2].disabled, true); // 14400 (4h) disabled on 2h
  assert.equal(e3.idlePills[2].getAttribute("aria-disabled"), "true");

  e3.byId.coChk.checked = true;
  e3.byId.appB.dispatchEvent({ type: "click" });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(e3.fetchCalls.length, 1);
  assert.equal(e3.fetchCalls[0].url, "/sec42/web/api/leases/requests/lreq_frame1/respond");
  assert.deepEqual(e3.fetchCalls[0].body, {
    action: "approve",
    scope: "read_write",
    duration_hours: 2,
    revisit_seconds: 7200,
    standing: false,
    also_standing_read_only: true,
  });
  // Timer stopped cleanly on done()
  assert.ok(e3.intervals.every((h) => h.cleared));

  // 4. Standing scope keeps durR visible with "No Expiry" pill active, disables idlR/idlePills, and sends standing payload
  const e4 = buildApproveEnv({
    bootAuth: {
      unlocked: true,
      pending_lease_requests: [{ request_id: "lreq_st2", match_code: "ST02", scope: "read_only", remaining_s: 90 }],
    },
  });
  e4.byId.scopeS.value = "standing_read_only";
  e4.byId.scopeS.dispatchEvent({ type: "change" });
  assert.equal(e4.byId.durR.classList.contains("hidden"), false);
  assert.equal(e4.durPills[3].disabled, false);
  assert.equal(e4.durPills[3].getAttribute("aria-disabled"), "false");
  assert.equal(e4.durPills[3].getAttribute("aria-pressed"), "true");
  assert.equal(e4.byId.idlR.classList.contains("hidden"), false);
  assert.equal(e4.byId.idlR.classList.contains("off"), true);
  assert.ok(e4.idlePills.every((p) => p.disabled === true && p.getAttribute("aria-disabled") === "true" && p.getAttribute("aria-pressed") === "false"));

  // Switching to read_write / read_handoff disables the "No Expiry" pill
  for (const timedScope of ["read_write", "read_handoff"]) {
    e4.byId.scopeS.value = timedScope;
    e4.byId.scopeS.dispatchEvent({ type: "change" });
    assert.equal(e4.durPills[3].disabled, true);
    assert.equal(e4.durPills[3].getAttribute("aria-disabled"), "true");
  }

  // Switching back to read_only and tapping "No Expiry" (durPills[3]) activates standing_read_only and sends standing payload
  e4.byId.scopeS.value = "read_only";
  e4.byId.scopeS.dispatchEvent({ type: "change" });
  assert.equal(e4.durPills[3].disabled, false);
  e4.byId.reqP.dispatchEvent({ type: "click", target: e4.durPills[3] });
  assert.equal(e4.byId.scopeS.value, "standing_read_only");
  assert.equal(e4.byId.durR.classList.contains("hidden"), false);
  assert.equal(e4.durPills[3].disabled, false);
  assert.equal(e4.durPills[3].getAttribute("aria-pressed"), "true");
  assert.equal(e4.byId.idlR.classList.contains("off"), true);
  assert.ok(e4.idlePills.every((p) => p.disabled === true && p.getAttribute("aria-disabled") === "true" && p.getAttribute("aria-pressed") === "false"));

  e4.byId.appB.dispatchEvent({ type: "click" });
  await new Promise((r) => setTimeout(r, 10));
  assert.deepEqual(e4.fetchCalls[0].body, { action: "approve", scope: "read_only", standing: true });
  assert.ok(e4.intervals.every((h) => h.cleared));

  console.log(JSON.stringify({ ok: true }));
})();
"""


def test_wave2_p3_approve_html_js_parses_and_executes_in_node(tmp_path: Path) -> None:
    """web/approve.html JS handles ?theme=dark, Passkey/Recovery branching, 2h/4h/8h & 1h/2h/4h clamping."""
    script = _APPROVE_VM_JS.replace("__APPROVE_HTML__", json.dumps(str(WEB_DIR / "approve.html")))
    out = _run_node_cjs(tmp_path, "test_approve_html.cjs", script)
    assert out == {"ok": True}


# =============================================================================
# Pillar 4: Compact 380px Modal, Frame-1 Boot & Editable Leases UI
# =============================================================================


def test_wave2_p4_css_380px_no_important_no_emojis_and_app_boot_order() -> None:
    """#v9LeaseApprovalDialog uses 380px width without !important/emojis, and v9_app.js hydrates Frame-1 before loadStats."""
    css_text = (V9_DIR / "v9_notifications.css").read_text(encoding="utf-8")
    assert "!important" not in css_text
    assert re.search(r"dialog#v9LeaseApprovalDialog\s*\{[^}]*max-inline-size:\s*380px", css_text)
    assert re.search(r"dialog#v9LeaseApprovalDialog\s*\{[^}]*inline-size:\s*min\(92vw,\s*380px\)", css_text)

    index_text = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    dlg_start = index_text.index('<dialog id="v9LeaseApprovalDialog"')
    dlg_end = index_text.index("</dialog>", dlg_start)
    dlg_slice = index_text[dlg_start:dlg_end]
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    assert not emoji_re.search(dlg_slice)
    assert not emoji_re.search((WEB_DIR / "approve.html").read_text(encoding="utf-8"))
    assert not emoji_re.search(css_text)

    app_js = (V9_DIR / "v9_app.js").read_text(encoding="utf-8")
    hyd_idx = app_js.index("function hydrateUnlocked")
    hyd_slice = app_js[hyd_idx : hyd_idx + 600]
    assert hyd_slice.index("hydrateFromBootAuth") < hyd_slice.index("loadStats(")


_NOTIF_VM_JS = r"""
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const notifJs = fs.readFileSync(__NOTIF_JS__, "utf-8");

function makeNode(tag, id, attrs = {}, byId = null) {
  const cls = new Set((attrs.class || "").split(/\s+/).filter(Boolean));
  const listeners = {};
  const nodeAttrs = Object.assign({}, attrs);
  const children = [];
  const dataset = {};
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("data-")) {
      dataset[k.slice(5).replace(/-([a-z0-9])/g, (_, c) => c.toUpperCase())] = String(v);
    }
  }
  const n = {
    tagName: tag.toUpperCase(),
    id: id || "",
    _txt: attrs.text || "",
    children,
    parentNode: null,
    dataset,
    disabled: false,
    checked: false,
    open: false,
    value: attrs.value || "",
    classList: {
      add: (...a) => a.forEach((c) => cls.add(c)),
      remove: (...a) => a.forEach((c) => cls.delete(c)),
      contains: (c) => cls.has(c),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))),
    },
    setAttribute: (k, v) => {
      nodeAttrs[k] = String(v);
      if (k.startsWith("data-")) dataset[k.slice(5).replace(/-([a-z0-9])/g, (_, c) => c.toUpperCase())] = String(v);
    },
    getAttribute: (k) => (k in nodeAttrs ? String(nodeAttrs[k]) : null),
    removeAttribute: (k) => { delete nodeAttrs[k]; },
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatchEvent: (ev) => { for (const fn of listeners[ev.type] || []) fn(ev); },
    appendChild: (c) => { children.push(c); c.parentNode = n; return c; },
    append: (...a) => a.forEach((c) => { if (c) n.appendChild(c); }),
    showModal: () => { n.open = true; },
    close: () => { n.open = false; },
    querySelectorAll: (sel) => {
      const out = [];
      const walk = (node) => {
        for (const ch of node.children) {
          if (sel === "[data-v9-lease-duration]" && ch.getAttribute("data-v9-lease-duration") != null) out.push(ch);
          else if (sel === "[data-v9-lease-idle]" && ch.getAttribute("data-v9-lease-idle") != null) out.push(ch);
          else if (sel === "[data-v9-lease-action]" && ch.getAttribute("data-v9-lease-action") != null) out.push(ch);
          else if (sel === '[data-v9-lease-action="approve"]' && ch.getAttribute("data-v9-lease-action") === "approve") out.push(ch);
          walk(ch);
        }
      };
      walk(n);
      return out;
    },
  };
  Object.defineProperty(n, "textContent", { get: () => n._txt, set: (v) => { n._txt = String(v ?? ""); } });
  if (id && byId) byId[id] = n;
  return n;
}

(async () => {
  const byId = {};
  const docListeners = {};
  const dlg = makeNode("dialog", "v9LeaseApprovalDialog", {}, byId);
  for (const id of [
    "v9ApprovalCloseBtn", "v9ApprovalMatchCode", "v9ApprovalProject", "v9ApprovalSession",
    "v9ApprovalChatLabel", "v9ApprovalReason", "v9ApprovalExpiry", "v9ApprovalStatus",
    "v9ApprovalCoissueRow", "v9ApprovalCoissueStanding", "v9ApprovalDurationRow", "v9ApprovalIdleRow",
  ]) {
    dlg.appendChild(makeNode("div", id, {}, byId));
  }
  const scopeSel = makeNode("select", "v9ApprovalScopeSelect", { value: "read_only" }, byId);
  dlg.appendChild(scopeSel);
  const durPills = [2, 4, 8, 0].map((h) => dlg.appendChild(makeNode("button", "", { "data-v9-lease-duration": String(h) })));
  const idlePills = [3600, 7200, 14400].map((s) => dlg.appendChild(makeNode("button", "", { "data-v9-lease-idle": String(s) })));
  const denyBtn = dlg.appendChild(makeNode("button", "v9ApprovalDenyBtn", { "data-v9-lease-action": "deny" }, byId));
  const appBtn = dlg.appendChild(makeNode("button", "v9ApprovalApproveBtn", { "data-v9-lease-action": "approve", "data-v9-lease-hours": "4" }, byId));

  const fetchCalls = [];
  const doc = {
    readyState: "complete",
    visibilityState: "visible",
    hidden: false,
    getElementById: (id) => byId[id] || null,
    createElement: (tag) => makeNode(tag, "", {}, null),
    addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); },
  };
  let nowMs = 1000000;
  const origDateNow = Date.now;
  const win = {
    location: { pathname: "/web", search: "" },
    __AGY_BOOT_AUTH: {
      unlocked: true,
      lease_defaults: { max_duration_hours: 4, revisit_seconds: 3600 },
      pending_lease_requests: [{
        request_id: "lreq_modal1",
        match_code: "M9K2",
        project_id: "p1",
        project_name: "Alpha",
        caller_project: "Beta",
        session_id: "sess1234",
        scope: "read_write",
        reason: "Run tests",
        remaining_s: 180,
      }],
    },
    AgyV9: { state: { unlocked: true }, showToast: () => {} },
    V9: null,
  };
  win.V9 = win.AgyV9;
  const ctx = {
    window: win,
    document: doc,
    navigator: {},
    Date: Object.assign(function (...a) { return new Date(...a); }, { now: () => nowMs }),
    URLSearchParams,
    WeakSet,
    Set,
    Promise,
    encodeURIComponent,
    setInterval,
    clearInterval,
    setTimeout,
    clearTimeout,
    fetch: async (url, init) => {
      fetchCalls.push({ url, init, body: init && init.body ? JSON.parse(init.body) : null });
      if (url.endsWith("/web/api/leases/requests")) {
        return { ok: true, status: 200, json: async () => ({ ok: true, requests: [] }) };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true, status: "APPROVED" }) };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(notifJs, ctx);
  const Notif = win.AgyV9.Notifications;

  // Frame-1 auto-opened on DOMContentLoaded/initDomBindings without waiting for stats
  assert.equal(dlg.open, true);
  assert.equal(byId.v9ApprovalMatchCode.textContent, "M9K2");

  // Click 4h idle (14400) -> then click 2h duration -> idle snaps down to 7200 and 14400 pill disables
  idlePills[2].dispatchEvent({ type: "click" });
  assert.equal(idlePills[2].getAttribute("aria-pressed"), "true");
  durPills[0].dispatchEvent({ type: "click" }); // 2h
  assert.equal(durPills[0].getAttribute("aria-pressed"), "true");
  assert.equal(idlePills[1].getAttribute("aria-pressed"), "true"); // snapped to 7200 (2h)
  assert.equal(idlePills[2].disabled, true);
  assert.equal(idlePills[2].getAttribute("aria-disabled"), "true");

  // Switch to standing_read_only -> keeps duration & idle rows visible, disables idle row/pills, presses No Expiry pill, updates expiry text
  scopeSel.value = "standing_read_only";
  scopeSel.dispatchEvent({ type: "change" });
  assert.equal(byId.v9ApprovalDurationRow.classList.contains("hidden"), false);
  assert.equal(byId.v9ApprovalIdleRow.classList.contains("hidden"), false);
  assert.equal(byId.v9ApprovalIdleRow.classList.contains("is-disabled"), true);
  assert.ok(idlePills.every((p) => p.disabled === true && p.getAttribute("aria-disabled") === "true" && p.getAttribute("aria-pressed") === "false"));
  assert.equal(durPills[3].disabled, false);
  assert.equal(durPills[3].getAttribute("aria-disabled"), "false");
  assert.equal(durPills[3].getAttribute("aria-pressed"), "true");
  assert.equal(byId.v9ApprovalExpiry.textContent, "Until revoked");
  assert.equal(appBtn.textContent, "Approve Standing");

  // Switch back to read_write -> removes is-disabled, re-enables idle pills (within 2h), disables No Expiry pill, and restores timed approval
  scopeSel.value = "read_write";
  scopeSel.dispatchEvent({ type: "change" });
  assert.equal(byId.v9ApprovalDurationRow.classList.contains("hidden"), false);
  assert.equal(byId.v9ApprovalIdleRow.classList.contains("hidden"), false);
  assert.equal(byId.v9ApprovalIdleRow.classList.contains("is-disabled"), false);
  assert.equal(idlePills[0].disabled, false);
  assert.equal(idlePills[1].disabled, false);
  assert.equal(idlePills[1].getAttribute("aria-pressed"), "true");
  assert.equal(durPills[3].disabled, true);
  assert.equal(durPills[3].getAttribute("aria-disabled"), "true");
  assert.equal(durPills[3].getAttribute("aria-pressed"), "false");
  assert.equal(appBtn.textContent, "Approve");

  appBtn.dispatchEvent({ type: "click" });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(fetchCalls.length, 2);
  assert.equal(fetchCalls[0].url, "/web/api/leases/requests/lreq_modal1/respond");
  assert.deepEqual(fetchCalls[0].body, {
    action: "approve",
    duration_hours: 2,
    scope: "read_write",
    revisit_seconds: 7200,
    standing: false,
  });
  assert.equal(fetchCalls[1].url, "/web/api/notifications/dismiss");
  assert.deepEqual(fetchCalls[1].body, { request_id: "lreq_modal1" });
  assert.equal(dlg.open, false);

  // visibilitychange triggers throttled pending check
  nowMs += 3000;
  for (const fn of docListeners.visibilitychange || []) fn({});
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(fetchCalls.filter((c) => c.url === "/web/api/leases/requests").length, 1);

  // Rapid second visibilitychange within 2000ms is throttled
  nowMs += 500;
  for (const fn of docListeners.visibilitychange || []) fn({});
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(fetchCalls.filter((c) => c.url === "/web/api/leases/requests").length, 1);

  Notif.reset();
  console.log(JSON.stringify({ ok: true }));
})();
"""


def test_wave2_p4_notifications_modal_frame1_and_idle_clamping(tmp_path: Path) -> None:
    """v9_notifications.js opens #v9LeaseApprovalDialog on Frame-1, clamps Idle<=Duration, hides standing pills, and throttles visibilitychange."""
    script = _NOTIF_VM_JS.replace("__NOTIF_JS__", json.dumps(str(V9_DIR / "v9_notifications.js")))
    out = _run_node_cjs(tmp_path, "test_notif_modal.cjs", script)
    assert out == {"ok": True}


_EDIT_LEASES_VM_JS = r"""
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const leaseUiJs = fs.readFileSync(__LEASE_UI_JS__, "utf-8");
const passkeysJs = fs.readFileSync(__PASSKEYS_JS__, "utf-8");

function makeNode(tag, id, attrs = {}, byId = null) {
  const cls = new Set((attrs.class || "").split(/\s+/).filter(Boolean));
  const listeners = {};
  const nodeAttrs = Object.assign({}, attrs);
  const children = [];
  const dataset = {};
  const n = {
    tagName: tag.toUpperCase(),
    _id: id || "",
    _txt: attrs.text || "",
    children,
    parentNode: null,
    dataset,
    disabled: false,
    checked: false,
    open: Boolean(attrs.open),
    value: attrs.value || "",
    selectedIndex: 0,
    options: [],
    classList: {
      add: (...a) => a.forEach((c) => cls.add(c)),
      remove: (...a) => a.forEach((c) => cls.delete(c)),
      contains: (c) => cls.has(c),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))),
    },
    setAttribute: (k, v) => {
      nodeAttrs[k] = String(v);
      if (k === "id") n.id = String(v);
      if (k.startsWith("data-")) dataset[k.slice(5).replace(/-([a-z0-9])/g, (_, c) => c.toUpperCase())] = String(v);
    },
    getAttribute: (k) => (k in nodeAttrs ? String(nodeAttrs[k]) : null),
    removeAttribute: (k) => { delete nodeAttrs[k]; },
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatchEvent: (ev) => { for (const fn of listeners[ev.type] || []) fn(ev); },
    appendChild: (c) => {
      children.push(c);
      c.parentNode = n;
      if (n.tagName === "SELECT" && c.tagName === "OPTION") n.options.push(c);
      return c;
    },
    append: (...a) => a.forEach((c) => { if (c) n.appendChild(c); }),
    querySelectorAll: (sel) => {
      const out = [];
      const walk = (node) => {
        for (const ch of node.children) {
          let match = false;
          if (sel === "button" && ch.tagName === "BUTTON") match = true;
          else if (sel === "[data-lease-countdown]" && ch.getAttribute("data-lease-countdown") != null) match = true;
          else if (sel === ".v9-lease-countdown" && ch.classList.contains("v9-lease-countdown")) match = true;
          else if (sel.startsWith("[") && sel.endsWith("]")) {
            const inner = sel.slice(1, -1);
            const eq = inner.indexOf("=");
            if (eq === -1) match = ch.getAttribute(inner) != null;
            else {
              const k = inner.slice(0, eq), v = inner.slice(eq + 1).replace(/^"|"$/g, "");
              match = ch.getAttribute(k) === v;
            }
          }
          if (match) out.push(ch);
          walk(ch);
        }
      };
      walk(n);
      return out;
    },
  };
  Object.defineProperty(n, "id", {
    get: () => n._id,
    set: (v) => { n._id = String(v || ""); if (n._id && byId) byId[n._id] = n; },
  });
  Object.defineProperty(n, "textContent", {
    get: () => n._txt,
    set: (v) => {
      n._txt = String(v ?? "");
      if (n._txt === "") { n.children.length = 0; if (n.options) n.options.length = 0; }
    },
  });
  Object.defineProperty(n, "className", {
    get: () => Array.from(cls).join(" "),
    set: (v) => { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
  });
  if (id && byId) byId[id] = n;
  return n;
}

(async () => {
  const byId = {};
  const settingsDlg = makeNode("dialog", "v9SettingsDialog", { open: true }, byId);
  const mount = makeNode("section", "v9SettingsPasskeysMount", {}, byId);
  settingsDlg.appendChild(mount);

  let activeIntervals = 0;
  let clearedIntervals = 0;
  const fakeSetInterval = (fn, ms) => {
    activeIntervals += 1;
    return setInterval(fn, ms);
  };
  const fakeClearInterval = (h) => {
    if (h) clearedIntervals += 1;
    return clearInterval(h);
  };

  let leasesState = [
    {
      lease_id: "lease-timed1",
      token_prefix: "nxl_timed123...",
      match_code: "W2M9",
      project_id: "proj-1",
      project_name: "Alpha",
      chat_label: "Main Chat",
      scope: "read_only",
      standing: false,
      duration_hours: 2,
      revisit_window_s: 3600,
      remaining_max_s: 7100,
      remaining_revisit_s: 3500,
      expires_at: Date.now() / 1000 + 7100,
      revisit_expires_at: Date.now() / 1000 + 3500,
      session_ids: ["s1"],
      revoked: false,
    },
    {
      lease_id: "lease-stand1",
      token_prefix: "nxl_stand456...",
      match_code: "ST77",
      project_id: "proj-1",
      project_name: "Alpha",
      chat_label: "Standing Chat",
      scope: "read_only",
      standing: true,
      duration_hours: 0,
      revisit_window_s: 0,
      session_ids: ["s2"],
      revoked: false,
    },
  ];

  const fetchCalls = [];
  const win = {
    location: { pathname: "/web", search: "" },
    __AGY_BOOT_AUTH: { unlocked: true, has_passkeys: true, password_allowed: true },
    V9: {
      state: { sessionUnlocked: true, demoMode: false, bundle: { projects: [{ project_id: "proj-1", project_name: "Alpha" }] } },
      isLiveAuthenticated: () => true,
      showToast: () => {},
    },
  };
  win.AgyV9 = win.V9;
  const doc = {
    readyState: "complete",
    getElementById: (id) => byId[id] || null,
    querySelector: (sel) => (sel.includes("v9SettingsDialog") ? settingsDlg : null),
    createElement: (tag) => makeNode(tag, "", {}, byId),
  };

  const ctx = {
    window: win,
    document: doc,
    navigator: {},
    WeakSet,
    Set,
    Promise,
    Date,
    encodeURIComponent,
    setInterval: fakeSetInterval,
    clearInterval: fakeClearInterval,
    setTimeout,
    clearTimeout,
    fetch: async (url, init) => {
      const body = init && init.body ? JSON.parse(init.body) : null;
      fetchCalls.push({ method: (init && init.method) || "GET", url, body });
      if (url.endsWith("/web/api/auth/passkeys")) {
        return { ok: true, status: 200, json: async () => ({ passkeys: [], rp_id: "localhost", user_id: "dXNlcjEyMzQ" }) };
      }
      if (url.endsWith("/web/api/leases") && (!init || init.method === "GET")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            leases: leasesState,
            standing_count: leasesState.filter((l) => l.standing).length,
            timed_count: leasesState.filter((l) => !l.standing).length,
            default_max_hours: 4,
            default_revisit_seconds: 3600,
          }),
        };
      }
      if (init && init.method === "PATCH") {
        const lid = decodeURIComponent(url.split("/").pop());
        leasesState = leasesState.map((l) => (l.lease_id === lid ? Object.assign({}, l, body) : l));
        return { ok: true, status: 200, json: async () => ({ ok: true, lease: leasesState.find((l) => l.lease_id === lid) }) };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(leaseUiJs, ctx);
  vm.runInContext(passkeysJs, ctx);

  await win.V9.Passkeys.syncSettingsSection();
  const listEl = byId.v9LeasesList;
  const allText = (node) => [node.textContent || "", ...node.children.map(allText)].join(" ");
  const renderedTxt = allText(listEl);

  // match_code, lease_id, and countdown spans rendered; token_prefix masked
  assert.ok(!renderedTxt.includes("nxl_timed123") && !renderedTxt.includes("nxl_stand456"));
  assert.ok(renderedTxt.includes("W2M9"));
  assert.ok(renderedTxt.includes("lease-timed1"));
  assert.ok(renderedTxt.includes("ST77"));
  assert.ok(renderedTxt.includes("lease-stand1"));
  const countdowns = listEl.querySelectorAll("[data-lease-countdown]");
  assert.equal(countdowns.length, 2);
  assert.ok(activeIntervals >= 1, "Expected live countdown ticker to start");

  // Timed 2h card has 4h idle (14400) disabled
  const timedCard = listEl.querySelectorAll('[data-lease-id="lease-timed1"]')[0];
  const idle14400 = timedCard.querySelectorAll('[data-v9-lease-edit-idle="14400"]')[0];
  assert.equal(idle14400.disabled, true);
  assert.equal(idle14400.getAttribute("aria-disabled"), "true");

  // Click 8h pill on timed lease -> PATCH /web/api/leases/lease-timed1 {duration_hours: 8}
  const dur8Btn = timedCard.querySelectorAll('[data-v9-lease-edit-hours="8"]')[0];
  dur8Btn.dispatchEvent({ type: "click" });
  await new Promise((r) => setTimeout(r, 15));
  const patch1 = fetchCalls.find((c) => c.method === "PATCH" && c.url === "/web/api/leases/lease-timed1");
  assert.deepEqual(patch1.body, { duration_hours: 8 });

  // Standing -> Handoff 1-click transition -> PATCH /web/api/leases/lease-stand1 {scope:"read_handoff", standing:false, ...}
  const standCard = listEl.querySelectorAll('[data-lease-id="lease-stand1"]')[0];
  const handoffBtn = standCard.querySelectorAll('[data-v9-lease-edit-scope="read_handoff"]')[0];
  handoffBtn.dispatchEvent({ type: "click" });
  await new Promise((r) => setTimeout(r, 15));
  const patch2 = fetchCalls.find((c) => c.method === "PATCH" && c.url === "/web/api/leases/lease-stand1");
  assert.deepEqual(patch2.body, { scope: "read_handoff", standing: false, duration_hours: 4, revisit_seconds: 3600 });

  // Closing settings dialog stops ticker cleanly
  settingsDlg.open = false;
  settingsDlg.dispatchEvent({ type: "close" });
  assert.ok(clearedIntervals >= 1, "Expected close event to clear ticker interval");

  // Re-open, restart ticker, then lock stops ticker cleanly
  settingsDlg.open = true;
  await win.V9.Passkeys.loadLeaseSettings();
  const prevCleared = clearedIntervals;
  win.V9.Passkeys.stopLeaseTicker();
  assert.ok(clearedIntervals > prevCleared, "Expected stopLeaseTicker on lock to clear interval");

  console.log(JSON.stringify({ ok: true }));
})();
"""


def test_wave2_p4_editable_leases_ui_and_clean_ticker_stop(tmp_path: Path) -> None:
    """v9_lease_ui.js & v9_passkeys.js render match_code/token_prefix/countdowns, enforce 2h/4h-idle, PATCH edits, and stop ticker cleanly."""
    script = (
        _EDIT_LEASES_VM_JS
        .replace("__LEASE_UI_JS__", json.dumps(str(V9_DIR / "v9_lease_ui.js")))
        .replace("__PASSKEYS_JS__", json.dumps(str(V9_DIR / "v9_passkeys.js")))
    )
    out = _run_node_cjs(tmp_path, "test_editable_leases_ui.cjs", script)
    assert out == {"ok": True}


# =============================================================================
# Pillar 5: In-Place Lease Mutation API (PATCH /web/api/leases/{id} & POST .../update)
# =============================================================================


def test_wave2_p5_in_place_lease_mutation_preserves_same_nxl_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PATCH /web/api/leases/{id} and POST /update mutate duration/idle/scope/standing in place while preserving the exact nxl_ token."""
    env = _setup_env(tmp_path, monkeypatch)
    issued = session_leases.issue_session_lease(
        env["bg"],
        project_id=env["pid_a"],
        session_id=env["conv_a"],
        project_name=_TEST_PROJECTS[env["pid_a"]]["name"],
        duration_hours=4,
        revisit_seconds=3600,
        scope="read_only",
        chat_label="Wave2 Mutate",
        match_code="W2M9",
    )
    assert issued["ok"] is True
    raw_token = issued["token"]
    lease_id = issued["lease"]["lease_id"]
    assert raw_token.startswith("nxl_")

    v0 = session_leases.validate_scoped_lease(
        env["bg"], raw_token, target_project_id=env["pid_a"], target_session_id=env["conv_a"], required_scope="read_only"
    )
    assert v0["ok"] is True
    assert v0["lease"]["match_code"] == "W2M9"

    sess = passkey_store.issue_web_session(env["bg"], is_https=False, credential_id="cred-w2")
    auth_hdrs = [
        (b"host", b"127.0.0.1"),
        (b"origin", b"http://127.0.0.1"),
        (b"sec-fetch-site", b"same-origin"),
        (b"cookie", f"{passkey_store.SESSION_COOKIE_NAME}={sess['cookie_value']}".encode("utf-8")),
    ]

    # 1. PATCH -> 8h, 14400s idle, read_handoff
    handled, st_code, _, body = _run_web_req(
        f"/web/api/leases/{lease_id}",
        method="PATCH",
        headers=auth_hdrs,
        body=json.dumps({"duration_hours": 8, "revisit_seconds": 14400, "scope": "read_handoff"}).encode("utf-8"),
    )
    assert handled and st_code == 200
    patch_res = json.loads(body.decode("utf-8"))
    assert patch_res["ok"] is True
    assert patch_res["lease"]["scope"] == "read_handoff"
    assert patch_res["lease"]["duration_hours"] == 8
    assert patch_res["lease"]["revisit_window_s"] == 14400
    assert patch_res["lease"]["match_code"] == "W2M9"

    v1 = session_leases.validate_scoped_lease(
        env["bg"], raw_token, target_project_id=env["pid_a"], target_session_id=env["conv_a"], required_scope="read_handoff"
    )
    assert v1["ok"] is True
    assert v1["lease"]["scope"] == "read_handoff"
    assert v1["lease"]["duration_hours"] == 8
    assert v1["lease"]["revisit_window_s"] == 14400
    assert v1["lease"]["match_code"] == "W2M9"

    # 2. POST /update -> step down to standing read_only
    handled, st_code, _, body = _run_web_req(
        f"/web/api/leases/{lease_id}/update",
        method="POST",
        headers=auth_hdrs,
        body=json.dumps({"scope": "read_only", "standing": True}).encode("utf-8"),
    )
    assert handled and st_code == 200
    st_res = json.loads(body.decode("utf-8"))
    assert st_res["lease"]["standing"] is True
    assert st_res["lease"]["scope"] == "read_only"
    assert st_res["lease"]["duration_hours"] == 0

    v2_ro = session_leases.validate_scoped_lease(
        env["bg"], raw_token, target_project_id=env["pid_a"], target_session_id=env["conv_a"], required_scope="read_only"
    )
    assert v2_ro["ok"] is True and v2_ro["lease"]["standing"] is True
    v2_rw = session_leases.validate_scoped_lease(
        env["bg"], raw_token, target_project_id=env["pid_a"], target_session_id=env["conv_a"], required_scope="read_write"
    )
    assert v2_rw["ok"] is False and v2_rw["code"] == "LEASE_SCOPE_DENIED"

    # 3. POST /update -> back to timed 2h with 14400s idle (clamped to 7200s) and read_write
    handled, st_code, _, body = _run_web_req(
        f"/web/api/leases/{lease_id}/update",
        method="POST",
        headers=auth_hdrs,
        body=json.dumps({"standing": False, "duration_hours": 2, "revisit_seconds": 14400, "scope": "read_write"}).encode("utf-8"),
    )
    assert handled and st_code == 200
    tm_res = json.loads(body.decode("utf-8"))
    assert tm_res["lease"]["standing"] is False
    assert tm_res["lease"]["scope"] == "read_write"
    assert tm_res["lease"]["duration_hours"] == 2
    assert tm_res["lease"]["revisit_window_s"] == 7200
    assert tm_res["lease"]["match_code"] == "W2M9"

    v3 = session_leases.validate_scoped_lease(
        env["bg"], raw_token, target_project_id=env["pid_a"], target_session_id=env["conv_a"], required_scope="read_write"
    )
    assert v3["ok"] is True
    assert v3["lease"]["scope"] == "read_write"
    assert v3["lease"]["duration_hours"] == 2
    assert v3["lease"]["revisit_window_s"] == 7200
    assert v3["lease"]["match_code"] == "W2M9"


def test_wave2_p5_in_place_mutation_validation_and_security_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enforce 400/401/403/404/405/409 boundaries on PATCH /web/api/leases/{id} and POST .../update."""
    env = _setup_env(tmp_path, monkeypatch)
    issued = session_leases.issue_session_lease(
        env["bg"], project_id=env["pid_a"], session_id=env["conv_a"], duration_hours=4, revisit_seconds=3600, scope="read_only"
    )
    lease_id = issued["lease"]["lease_id"]
    bearer_hdrs = [(b"authorization", b"Bearer wave2-path-secret")]

    # 401 when locked / unauthenticated
    handled, st_code, _, _ = _run_web_req(
        f"/web/api/leases/{lease_id}", method="PATCH", body=json.dumps({"duration_hours": 8}).encode("utf-8")
    )
    assert handled and st_code == 401

    # 403 when cookie CSRF fails (cross-site)
    sess = passkey_store.issue_web_session(env["bg"], is_https=False, credential_id="cred-csrf")
    csrf_hdrs = [
        (b"host", b"127.0.0.1"),
        (b"sec-fetch-site", b"cross-site"),
        (b"cookie", f"{passkey_store.SESSION_COOKIE_NAME}={sess['cookie_value']}".encode("utf-8")),
    ]
    handled, st_code, _, body = _run_web_req(
        f"/web/api/leases/{lease_id}", method="PATCH", headers=csrf_hdrs, body=json.dumps({"duration_hours": 8}).encode("utf-8")
    )
    assert handled and st_code == 403
    assert json.loads(body.decode("utf-8"))["code"] == "ORIGIN_MISMATCH"

    # 403 when recovery password header used from unapproved IP
    handled, st_code, _, body = _run_web_req(
        f"/web/api/leases/{lease_id}/update",
        method="POST",
        headers=[(b"x-nexus-passphrase", _PHRASE.encode("utf-8"))],
        body=json.dumps({"duration_hours": 8}).encode("utf-8"),
        client=("198.51.100.88", 50000),
    )
    assert handled and st_code == 403
    assert json.loads(body.decode("utf-8"))["code"] == "RECOVERY_IP_NOT_ALLOWED"

    # 405 on unsupported method
    handled, st_code, _, _ = _run_web_req(f"/web/api/leases/{lease_id}", method="GET", headers=bearer_hdrs)
    assert handled and st_code == 405

    # 400 validation errors
    bad_payloads = [
        {"duration_hours": 3},
        {"duration_hours": True},
        {"revisit_seconds": 123},
        {"standing": "yes"},
        {"scope": "admin_all"},
        {"standing": True, "scope": "read_handoff"},
        {"standing": True, "scope": "read_write"},
    ]
    for bad in bad_payloads:
        handled, st_code, _, _ = _run_web_req(
            f"/web/api/leases/{lease_id}", method="PATCH", headers=bearer_hdrs, body=json.dumps(bad).encode("utf-8")
        )
        assert handled and st_code == 400, f"Expected 400 for {bad!r}, got {st_code}"

    # 404 on unknown lease ID
    handled, st_code, _, body = _run_web_req(
        "/web/api/leases/lease-unknown999", method="PATCH", headers=bearer_hdrs, body=json.dumps({"duration_hours": 8}).encode("utf-8")
    )
    assert handled and st_code == 404
    assert json.loads(body.decode("utf-8"))["code"] == "LEASE_NOT_FOUND"

    # 409 LEASE_REVOKED on revoked lease
    session_leases.revoke_lease(env["bg"], lease_id)
    handled, st_code, _, body = _run_web_req(
        f"/web/api/leases/{lease_id}", method="PATCH", headers=bearer_hdrs, body=json.dumps({"duration_hours": 8}).encode("utf-8")
    )
    assert handled and st_code == 409
    assert json.loads(body.decode("utf-8"))["code"] == "LEASE_REVOKED"

    # 409 LEASE_EXPIRED on expired lease
    past = time.time() - 40000
    expired_issued = session_leases.issue_session_lease(
        env["bg"], project_id=env["pid_a"], session_id=env["conv_a"], duration_hours=1, revisit_seconds=3600, now=past
    )
    exp_lid = expired_issued["lease"]["lease_id"]
    handled, st_code, _, body = _run_web_req(
        f"/web/api/leases/{exp_lid}/update", method="POST", headers=bearer_hdrs, body=json.dumps({"duration_hours": 4}).encode("utf-8")
    )
    assert handled and st_code == 409
    assert json.loads(body.decode("utf-8"))["code"] == "LEASE_EXPIRED"


def test_wave2_sentinel_standing_override_and_lease_defaults_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify standing->timed downgrade on approval, 400 on standing+non-read_only, and lease_defaults on requests/SSE endpoints."""
    env = _setup_env(tmp_path, monkeypatch)
    session_leases.set_lease_defaults(env["bg"], max_duration_hours=8, revisit_seconds=14400)

    # Create a standing request, then override to timed 4h read_only (explicit standing=False OR implicit duration_hours)
    for label, kwargs in (
        ("explicit-false", {"scope": "read_only", "duration_hours": 4, "revisit_seconds": 7200, "standing": False}),
        ("implicit-timed", {"scope": "read_handoff", "duration_hours": 2, "revisit_seconds": 3600, "standing": None}),
    ):
        box: dict[str, Any] = {}
        t = threading.Thread(
            target=lambda: box.update(
                lease_requests.create_and_wait_lease_request(
                    caller_project="MobileClient",
                    session_identifier=env["conv_a"],
                    reason=f"Check {label}",
                    bg_dir=env["bg"],
                    timeout_s=0.05,
                    scope="read_only",
                    standing=True,
                )
            )
        )
        t.start()
        t.join(timeout=2.0)
        rid = box["request_id"]
        res = lease_requests.respond_lease_request(rid, "approve", bg_dir=env["bg"], **kwargs)
        assert res["ok"] is True
        lease_id = res["request"]["lease_id"]
        rec = next(l for l in session_leases.list_active_leases(env["bg"]) if l["lease_id"] == lease_id)
        assert rec["standing"] is False
        assert rec["scope"] == kwargs["scope"]
        assert rec["duration_hours"] == kwargs["duration_hours"]
        assert rec["expires_at"] is not None

    # Reject explicit standing=True paired with non-read_only scope
    bad_box: dict[str, Any] = {}
    t2 = threading.Thread(
        target=lambda: bad_box.update(
            lease_requests.create_and_wait_lease_request(
                caller_project="MobileClient",
                session_identifier=env["conv_a"],
                reason="Invalid combo check",
                bg_dir=env["bg"],
                timeout_s=0.05,
                scope="read_only",
                standing=True,
            )
        )
    )
    t2.start()
    t2.join(timeout=2.0)
    with pytest.raises(ValueError, match="read_only"):
        lease_requests.respond_lease_request(
            bad_box["request_id"], "approve", scope="read_write", standing=True, bg_dir=env["bg"]
        )

    # Verify _load_sse_snapshot and GET /web/api/leases/requests return lease_defaults
    snap = notifications_web_api._load_sse_snapshot()
    assert snap["lease_defaults"] == {"max_duration_hours": 8, "revisit_seconds": 14400}

    sess = passkey_store.issue_web_session(env["bg"], is_https=False, credential_id="cred-defs")
    cookie_hdr = [(b"cookie", f"{passkey_store.SESSION_COOKIE_NAME}={sess['cookie_value']}".encode("utf-8"))]
    handled, st_code, _, body = _run_web_req("/web/api/leases/requests", headers=cookie_hdr)
    assert handled and st_code == 200
    payload = json.loads(body.decode("utf-8"))
    assert payload["ok"] is True
    assert payload["lease_defaults"] == {"max_duration_hours": 8, "revisit_seconds": 14400}

