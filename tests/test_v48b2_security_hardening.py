#!/usr/bin/env python3
"""Regression tests for v4.8B-2 orthogonal security hardening findings."""
from __future__ import annotations

import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from types import SimpleNamespace
from typing import Any
import urllib.request

import pytest
import requests

from agy_nexus import (
    cloud_review, config as cfg, gemini_budget, lease_requests,
    session_leases, web_push, webhook_notifier,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_web_push_ssrf_blocking_redirect_and_pinned_adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bg = tmp_path / "bg"
    bg.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg)
    monkeypatch.setenv("AGY_WEBHOOK_ALLOW_LAN", "true")

    for bad in ("https://127.0.0.1/p", "https://[::1]/p", "https://169.254.169.254/p", "https://10.0.0.5/p", "https://node.lan/p", "http://localhost/p"):
        with pytest.raises(ValueError):
            web_push.upsert_subscription({"endpoint": bad, "keys": {"p256dh": "k", "auth": "a"}}, bg_dir=bg)

    sub_doc = web_push.upsert_subscription({"endpoint": "https://push.example.com/v1/abc", "keys": {"p256dh": "k", "auth": "a"}}, bg_dir=bg)
    assert sub_doc["endpoint_host"] == "push.example.com"

    # Delivery re-validation rejects DNS rebinding into loopback even if stored earlier
    with monkeypatch.context() as mp:
        mp.setattr(webhook_notifier.socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("127.0.0.1", 443))])
        dialed: list[str] = []
        mp.setattr(web_push, "webpush", lambda **kw: dialed.append(str(kw)))
        rebinding_res = web_push.send_push_notification({"title": "Test", "body": "Hi"}, bg_dir=bg)
        assert rebinding_res["failed"] == 1 and rebinding_res["sent"] == 0 and dialed == []

    # Session pins TCP target IP while keeping Host + SNI bound to original hostname and blocks 3xx redirects
    sess = web_push._build_push_session("https://push.example.com/v1/abc", ["93.184.216.34"], allow_sni=True)
    try:
        assert sess.trust_env is False and sess.max_redirects == 0
        req = requests.Request("POST", "https://push.example.com/v1/abc", data=b"{}").prepare()
        adapter = sess.get_adapter("https://push.example.com/v1/abc")
        adapter.add_headers(req)
        assert req.headers.get("Host") == "push.example.com"
        with pytest.raises(requests.exceptions.InvalidURL):
            adapter.get_connection("https://push.example.com/v1/abc")
        host_params, pool_kwargs = adapter.build_connection_pool_key_attributes(req, True, None)
        assert host_params["host"] == "93.184.216.34"
        assert pool_kwargs["server_hostname"] == "push.example.com"
        assert pool_kwargs["assert_hostname"] == "push.example.com"
        assert list(sess.resolve_redirects(SimpleNamespace(status_code=201, is_redirect=False, headers={}), req)) == []
        with pytest.raises(requests.TooManyRedirects):
            sess.resolve_redirects(SimpleNamespace(status_code=302, is_redirect=True, headers={"Location": "https://169.254.169.254/"}), req)
    finally:
        sess.close()

    # Live loopback HTTP server proving 201 Created + Location passes cleanly (unmocked webpush!) while 302 is blocked
    import base64, os
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    seen_hosts: list[str] = []

    class _PushHandler(BaseHTTPRequestHandler):
        def log_message(self, *_a: Any) -> None: pass
        def do_POST(self) -> None:
            seen_hosts.append(str(self.headers.get("Host") or ""))
            if self.path == "/redir":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest")
                self.end_headers()
                return
            self.send_response(201)
            self.send_header("Location", f"http://localhost:{srv.server_address[1]}/msg/1")
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _PushHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        port = srv.server_address[1]
        bg_live = tmp_path / "bg_live"
        monkeypatch.setenv("AGY_PUSH_ALLOW_LOCALHOST", "true")
        raw_pub = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        valid_keys = {"p256dh": base64.urlsafe_b64encode(raw_pub).rstrip(b"=").decode("ascii"), "auth": base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode("ascii")}
        web_push.upsert_subscription({"endpoint": f"http://localhost:{port}/ok", "keys": valid_keys}, bg_dir=bg_live)
        web_push.upsert_subscription({"endpoint": f"http://localhost:{port}/redir", "keys": valid_keys}, bg_dir=bg_live)
        live_res = web_push.send_push_notification({"title": "Live", "body": "RFC8030"}, bg_dir=bg_live)
        assert live_res == {"ok": True, "sent": 1, "pruned": 0, "failed": 1}
        assert seen_hosts.count(f"localhost:{port}") == 2
    finally:
        srv.shutdown()
        srv.server_close()


def test_webhook_dns_pinning_connector_blocks_rebinding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bg = tmp_path / "bg"
    bg.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg)
    webhook_notifier.save_webhook_config("https://hooks.example.com/hook", enabled=True, bg_dir=bg)

    calls: dict[str, Any] = {"gai": 0, "conn": []}

    def fake_getaddrinfo(host, port, *a, **kw):
        calls["gai"] += 1
        ip = "93.184.216.34" if calls["gai"] == 1 else "127.0.0.1"
        return [(2, 1, 6, "", (ip, int(port or 443)))]

    monkeypatch.setattr(webhook_notifier.socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(webhook_notifier.socket, "create_connection", lambda addr, *a, **kw: calls["conn"].append(addr) or SimpleNamespace(close=lambda: None))

    captured_handlers: list[Any] = []

    class _FakeResp:
        status = 200
        def getcode(self) -> int: return 200
        def __enter__(self) -> "_FakeResp": return self
        def __exit__(self, *a: Any) -> None: pass

    class _MockOpener:
        def open(self, req: urllib.request.Request, timeout: float = 5.0):
            https_h = [h for h in captured_handlers if isinstance(h, urllib.request.HTTPSHandler)][0]
            assert isinstance(https_h, urllib.request.HTTPSHandler)
            sock = webhook_notifier._pinned_socket_connector("hooks.example.com", ["93.184.216.34"])(("hooks.example.com", 443))
            assert hasattr(sock, "close")
            with pytest.raises(OSError):
                webhook_notifier._pinned_socket_connector("hooks.example.com", ["93.184.216.34"])(("evil.example.com", 443))
            return _FakeResp()

    def fake_build_opener(*handlers: Any) -> _MockOpener:
        captured_handlers.extend(handlers)
        return _MockOpener()

    monkeypatch.setattr(webhook_notifier.urllib.request, "build_opener", fake_build_opener)
    res = webhook_notifier.send_webhook_event({"event": "build_status"}, bg_dir=bg)
    assert res == {"ok": True, "status": 200, "attempts": 1}
    assert calls["conn"] == [("93.184.216.34", 443)]
    assert any(isinstance(h, urllib.request.ProxyHandler) and h.proxies == {} for h in captured_handlers)


def test_lease_waiters_pruning_clear_and_lock_all(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bg = tmp_path / "bg"
    bg.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg)
    lease_requests.clear_waiters(clear_all=True)

    # Expired waiter holding an APPROVED token must be pruned by _prune_waiters_locked
    lease_requests._WAITERS["req_old"] = {
        "event": lease_requests.threading.Event(),
        "status": "APPROVED",
        "token": "nxl_old",
        "lease": {"lease_id": "lease_old"},
        "expires_at": 100.0,
    }
    lease_requests._WAITERS["req_live"] = {
        "event": lease_requests.threading.Event(),
        "status": "PENDING",
        "token": "",
        "lease": {"lease_id": "lease_x"},
        "expires_at": 10_000_000_000.0,
    }
    lease_requests._prune_waiters_locked(200.0)
    assert "req_old" not in lease_requests._WAITERS and "req_live" in lease_requests._WAITERS

    # lock_all_leases clears remaining waiters cleanly
    session_leases.lock_all_leases(bg)
    assert "req_live" not in lease_requests._WAITERS


def test_cloud_review_hold_release_on_unexpected_exception(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws, bg = tmp_path / "ws", tmp_path / "bg"
    (ws / "src").mkdir(parents=True)
    (ws / "src" / "auth.py").write_text("def check(x):\n    return x == '1'\n", encoding="utf-8")
    bg.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg)
    monkeypatch.setattr(gemini_budget, "is_configured", lambda: True)
    released: list[str] = []
    monkeypatch.setattr(gemini_budget, "acquire_start_gate", lambda: {"ok": True, "hold_id": "hold_123"})
    monkeypatch.setattr(gemini_budget, "release_hold", lambda hid: released.append(hid))
    monkeypatch.setattr(cloud_review, "_post_generate", lambda *_a: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(cloud_review, "_resolve_praxis_ws", lambda *_a: ws)
    monkeypatch.setattr(cloud_review, "_run_git", lambda *_a: SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(cloud_review, "_collect_git_diff", lambda *_a: ("diff --git a/src/auth.py b/src/auth.py\n--- a/src/auth.py\n+++ b/src/auth.py\n@@ -1 +1 @@\n-pass\n+return x == '1'\n", ""))

    ok, res = cloud_review._run_model_pass("carbon", "gemini-4-carbon", "diff prompt", bg)
    out = json.loads(cloud_review.run_cloud_review(workspace=str(ws)))
    assert ok is False and "RuntimeError" in res["error"]
    assert released.count("hold_123") >= 2 and out["status"] == "API_ERROR"


def test_budget_symlink_lock_and_sw_prefix_and_notifications_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bg = tmp_path / "bg"
    bg.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg)
    monkeypatch.setattr(gemini_budget, "is_configured", lambda: True)
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")
    (bg / "gemini_api_budget.lock").symlink_to(outside)
    with pytest.raises(OSError) as exc:
        gemini_budget.acquire_start_gate()
    assert exc.value.errno == errno.ELOOP

    sw_src = (REPO_ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    ntf_src = (REPO_ROOT / "web" / "v9" / "v9_notifications.js").read_text(encoding="utf-8")
    assert "function getWebBase(" in sw_src and "event.notification.close();" in sw_src
    assert "refreshConfig: syncSettingsSection" in ntf_src
