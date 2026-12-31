"""Regression tests for v5.6.5 Cloudflare CIDR sync, verified CIDR exports, write-upgrade pre-selection, Last Origin UI, and asset hygiene."""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
import urllib.error

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
WEB_DIR = REPO_ROOT / "web"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    cloudflare_cidr_sync,
    config as cfg,
    doorway_cidr_ledger,
    web_auth_routes,
)

_CF_ACC = "0123456789abcdef0123456789abcdef"
_CF_LIST = "fedcba9876543210fedcba9876543210"
_CF_TOK = "cf-synthetic-token-never-real"
_MODEL_WORDS_RE = re.compile(r"\b(?:carbon|neon|hydrogen|helium|opus|sonnet)\b", re.I)
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _isolate_bg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    monkeypatch.setenv("CF_API_TOKEN", "")
    monkeypatch.setenv("CF_ACCOUNT_ID", "")
    monkeypatch.setenv("CF_BLOCK_LIST_ID", "")
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    return bg_dir


async def _dispatch_security(
    path: str,
    method: str,
    body: bytes = b"",
    *,
    headers: list[tuple[bytes, bytes]] | None = None,
    authorized: bool = True,
    csrf_reject: bool = False,
    too_large: bool = False,
    query_string: bytes = b"",
) -> tuple[int, dict[str, Any]]:
    sent: list[dict[str, Any]] = []
    hdrs = headers if headers is not None else [(b"host", b"studio.example.invalid")]
    done = False

    async def _recv() -> dict[str, Any]:
        nonlocal done
        if done:
            return {"type": "http.disconnect"}
        done = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    async def _csrf(send_fn: Any, _h: Any, _m: str, _s: Any) -> bool:
        if csrf_reject:
            await cloudflare_cidr_sync._send_json(send_fn, 403, {"ok": False, "error": "CSRF_REJECTED"}, method=method)
            return True
        return False

    async def _read_body(_r: Any, _lim: int) -> tuple[bytes, bool]:
        return (body, True) if too_large else (body, False)

    scope = {"type": "http", "method": method, "path": path, "query_string": query_string, "headers": hdrs}
    handled = await cloudflare_cidr_sync.handle_cidr_security_request(
        scope, _recv, _send, path, method, hdrs,
        lambda _h, scope=None: authorized,
        _csrf,
        _read_body,
    )
    assert handled is True
    start = next(m for m in sent if m.get("type") == "http.response.start")
    body_b = b"".join(m.get("body") or b"" for m in sent if m.get("type") == "http.response.body")
    return int(start["status"]), json.loads(body_b.decode("utf-8"))


def test_cf_cidr_validation_and_rfc1918_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_bg(tmp_path, monkeypatch)
    monkeypatch.setattr(web_auth_routes, "authorize_web_request", lambda *_a, **_kw: {"method": "bearer"})

    forbidden_cases = (
        ("127.0.0.1/32", "RFC1918_BLOCK_FORBIDDEN"),
        ("10.0.0.0/24", "RFC1918_BLOCK_FORBIDDEN"),
        ("192.168.1.0/24", "RFC1918_BLOCK_FORBIDDEN"),
        ("172.16.0.0/24", "RFC1918_BLOCK_FORBIDDEN"),
        ("169.254.0.0/16", "RFC1918_BLOCK_FORBIDDEN"),
        ("fc00::/48", "RFC1918_BLOCK_FORBIDDEN"),
        ("::1/128", "RFC1918_BLOCK_FORBIDDEN"),
        ("0.0.0.0/0", "RFC1918_BLOCK_FORBIDDEN"),
        ("198.51.0.0/15", "CIDR_TOO_BROAD"),
        ("2001:db8::/24", "CIDR_TOO_BROAD"),
        ("not-a-cidr", "INVALID_CIDR"),
    )

    async def _run() -> None:
        for bad_cidr, expected_err in forbidden_cases:
            status, payload = await _dispatch_security(
                "/web/api/security/cidr/block",
                "POST",
                json.dumps({"cidr": bad_cidr, "action": "block"}).encode("utf-8"),
            )
            assert status == 400, f"{bad_cidr} returned {status}: {payload}"
            assert payload["ok"] is False
            assert payload["error"] == expected_err

    asyncio.run(_run())


def test_cf_unconfigured_local_flagged_and_snippets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_bg(tmp_path, monkeypatch)
    monkeypatch.setattr(web_auth_routes, "authorize_web_request", lambda *_a, **_kw: {"method": "bearer"})

    status, payload = asyncio.run(
        _dispatch_security(
            "/web/api/security/cidr/block",
            "POST",
            json.dumps({"cidr": "203.0.113.42", "action": "block", "note": "probe nxl_secret"}).encode("utf-8"),
        )
    )
    assert status == 200
    assert payload["ok"] is True
    assert payload["cf_configured"] is False
    assert payload["mode"] == "local_flagged"
    assert payload["cidr"] == "203.0.113.0/24"
    assert payload["waf_expression"] == "(ip.src in {203.0.113.0/24})"
    assert "$CF_ACCOUNT_ID" in payload["curl_command"]
    assert "$CF_BLOCK_LIST_ID" in payload["curl_command"]
    assert "$CF_API_TOKEN" in payload["curl_command"]
    assert "nxl_" not in json.dumps(payload).lower()


def test_cf_configured_sync_pinned_url_and_fail_closed_502(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_bg(tmp_path, monkeypatch)
    monkeypatch.setenv("CF_API_TOKEN", _CF_TOK)
    monkeypatch.setenv("CF_ACCOUNT_ID", _CF_ACC)
    monkeypatch.setenv("CF_BLOCK_LIST_ID", _CF_LIST)
    monkeypatch.setattr(web_auth_routes, "authorize_web_request", lambda *_a, **_kw: {"method": "bearer"})

    expected_url = f"https://api.cloudflare.com/client/v4/accounts/{_CF_ACC}/rules/lists/{_CF_LIST}/items"
    calls: list[tuple[str, str, str]] = []

    class _FakeResp:
        def __init__(self, body_obj: dict[str, Any]) -> None:
            self._raw = json.dumps(body_obj).encode("utf-8")

        def read(self) -> bytes:
            return self._raw

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *_a: Any) -> None:
            return None

    class _FakeOpener:
        def __init__(self, responses: list[Any]) -> None:
            self._responses = responses

        def open(self, req: Any, timeout: int = 10) -> Any:
            _ = timeout
            body_s = req.data.decode("utf-8") if req.data else ""
            calls.append((req.get_method(), req.full_url, body_s))
            nxt = self._responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return _FakeResp(nxt)

    def _ok_dns(host: str, port: int, resolve_dns: Any = None) -> list[str]:
        _ = resolve_dns
        assert host == "api.cloudflare.com" and port == 443
        return ["198.51.100.250"]

    monkeypatch.setattr(cloudflare_cidr_sync, "validate_public_dns_ips", _ok_dns)

    block_opener = _FakeOpener([{"success": True, "result": {"id": "cf_item_901"}}])
    res_block = cloudflare_cidr_sync.sync_cidr_with_cloudflare(
        "198.51.100.12", "block", note="blocked probe", opener_factory=lambda _ips: block_opener
    )
    assert res_block["ok"] is True
    assert res_block["mode"] == "cloudflare_synced"
    assert res_block["cf_item_id"] == "cf_item_901"
    assert calls[-1][0] == "POST"
    assert calls[-1][1] == expected_url

    unblock_opener = _FakeOpener([
        {"success": True, "result": [{"id": "cf_item_901", "ip": "198.51.100.0/24"}]},
        {"success": True, "result": {"operation_id": "op_1"}},
    ])
    res_unblock = cloudflare_cidr_sync.sync_cidr_with_cloudflare(
        "198.51.100.12", "unblock", opener_factory=lambda _ips: unblock_opener
    )
    assert res_unblock["ok"] is True
    assert res_unblock["mode"] == "cloudflare_synced"
    assert [c[0] for c in calls[-2:]] == ["GET", "DELETE"]
    assert all(c[1] == expected_url for c in calls[-2:])

    # Fail-closed 502 on Cloudflare API error: never flip local state to cloudflare_synced
    doorway_cidr_ledger.set_cidr_block_state("203.0.113.0/24", "block", mode="local_flagged", note="local only")
    err_opener = _FakeOpener([urllib.error.HTTPError(expected_url, 500, "CF Err", {}, None)])
    monkeypatch.setattr(cloudflare_cidr_sync.urllib.request, "build_opener", lambda *_a, **_kw: err_opener)
    status, err_payload = asyncio.run(
        _dispatch_security(
            "/web/api/security/cidr/block",
            "POST",
            json.dumps({"cidr": "203.0.113.0/24", "action": "unblock"}).encode("utf-8"),
        )
    )
    assert status == 502
    assert err_payload["ok"] is False
    assert err_payload["error"] == "CF_HTTP_STATUS_500"
    entry = doorway_cidr_ledger.get_blocked_cidr_entry("203.0.113.0/24")
    assert entry is not None
    assert entry["mode"] == "local_flagged"


def test_cidr_security_auth_csrf_method_and_body_gates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_bg(tmp_path, monkeypatch)

    async def _run() -> None:
        st, p = await _dispatch_security("/web/api/security/cidr/block", "POST", b"{}", authorized=False)
        assert st == 401 and p["error"] == "UNAUTHORIZED"

        st, p = await _dispatch_security("/web/api/security/cidr/block", "POST", b"{}", csrf_reject=True)
        assert st == 403 and p["error"] == "CSRF_REJECTED"

        monkeypatch.setattr(web_auth_routes, "authorize_web_request", lambda *_a, **_kw: {"method": "passkey_session"})
        st, p = await _dispatch_security(
            "/web/api/security/cidr/block", "POST",
            json.dumps({"cidr": "203.0.113.0/24", "action": "block"}).encode("utf-8"),
            headers=[(b"host", b"studio.example.invalid")],
        )
        assert st == 403 and p["error"] == "CSRF_ORIGIN_REQUIRED"

        monkeypatch.setattr(web_auth_routes, "authorize_web_request", lambda *_a, **_kw: {"method": "bearer"})
        st, p = await _dispatch_security("/web/api/security/cidr/block", "GET")
        assert st == 405 and p["error"] == "METHOD_NOT_ALLOWED"

        st, p = await _dispatch_security("/web/api/security/cidr/export", "POST")
        assert st == 405 and p["error"] == "METHOD_NOT_ALLOWED"

        st, p = await _dispatch_security("/web/api/security/cidr/block", "POST", b"x" * 4097, too_large=True)
        assert st == 413 and p["error"] == "BODY_TOO_LARGE"

    asyncio.run(_run())


def test_build_verified_cidr_export_tabs_and_masking(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_bg(tmp_path, monkeypatch)
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.20.0.0/16")
    monkeypatch.setenv("CF_API_TOKEN", _CF_TOK)
    monkeypatch.setenv("CF_ACCOUNT_ID", _CF_ACC)
    monkeypatch.setenv("CF_BLOCK_LIST_ID", _CF_LIST)

    radar = {
        "cidrs": [
            {"cidr": "192.168.10.0/24", "approval_ratio_pct": 100.0, "is_suspect": False, "cf_blocked": False},
            {"cidr": "93.184.216.0/24", "approval_ratio_pct": 96.0, "is_suspect": False, "cf_blocked": False},
            {"cidr": "192.0.2.0/24", "approval_ratio_pct": 85.0, "is_suspect": True, "cf_blocked": False},
            {"cidr": "203.0.113.0/24", "approval_ratio_pct": 10.0, "is_suspect": True, "cf_blocked": True},
        ]
    }
    exp = cloudflare_cidr_sync.build_verified_cidr_export(radar, mask=False)
    assert exp["ok"] is True
    assert exp["lan_cidrs"] == ["192.168.10.0/24"]
    assert exp["external_cidrs"] == ["93.184.216.0/24"]
    assert exp["verified_clean_cidrs"] == ["192.168.10.0/24", "93.184.216.0/24"]
    assert exp["blocked_cidrs"] == ["203.0.113.0/24"]
    assert "192.0.2.0/24" not in json.dumps(exp)

    assert "TRUSTED_PROXIES=10.20.0.0/16" in exp["nexus_router"]["env"]
    assert "TRUSTED_CALLER_CIDRS=192.168.10.0/24,93.184.216.0/24" in exp["nexus_router"]["env"]
    nr_json = json.loads(exp["nexus_router"]["json"])
    assert nr_json["trusted_caller_cidrs"] == ["192.168.10.0/24", "93.184.216.0/24"]
    assert exp["cloudflare_block"]["waf_expression"] == "(ip.src in {203.0.113.0/24})"
    assert "$CF_BLOCK_LIST_ID" in exp["cloudflare_block"]["curl_command"]
    assert exp["cloudflare_allow"]["waf_expression"] == "(ip.src in {93.184.216.0/24})"
    assert "$CF_ALLOW_LIST_ID" in exp["cloudflare_allow"]["curl_command"]
    assert "allow 93.184.216.0/24;" in exp["npm_nginx"]["allow_deny"]
    assert "deny 203.0.113.0/24;" in exp["npm_nginx"]["allow_deny"]

    serialized = json.dumps(exp)
    for forbidden in (_CF_TOK, _CF_ACC, _CF_LIST, "nxl_"):
        assert forbidden not in serialized
    assert not _MODEL_WORDS_RE.search(serialized)

    masked = cloudflare_cidr_sync.build_verified_cidr_export(radar, mask=True)
    assert masked["masked"] is True
    assert "93.184.x.x/24" in masked["external_cidrs"]
    assert "203.0.x.x/24" in masked["blocked_cidrs"]
    assert "93.184.216.0/24" not in json.dumps(masked)
    assert "allow 93.184.x.x/24;" in masked["npm_nginx"]["allow_deny"]


def test_write_upgrade_scope_preselection_and_last_origin_via_node_vm() -> None:
    approve_html = (WEB_DIR / "approve.html").read_text(encoding="utf-8")
    inline_scripts = re.findall(r"<script>(.*?)</script>", approve_html, flags=re.S)
    assert len(inline_scripts) >= 2
    approve_js = inline_scripts[-1]

    node_probe = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

function makeNode(tag, id) {
  const attrs = {};
  const cls = new Set();
  const kids = [];
  const listeners = {};
  const node = {
    tagName: String(tag || "div").toUpperCase(),
    id: id || "",
    children: kids,
    dataset: new Proxy({}, { set: (t, k, v) => { t[k] = String(v); return true; } }),
    style: {},
    disabled: false,
    hidden: false,
    checked: false,
    value: "",
    textContent: "",
    open: false,
    get options() { return kids.filter(k => k.tagName === "OPTION"); },
    get lastChild() { return kids[kids.length - 1] || null; },
    classList: {
      add: (...a) => a.forEach(c => cls.add(c)),
      remove: (...a) => a.forEach(c => cls.delete(c)),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))),
      contains: c => cls.has(c),
    },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach(c => cls.add(c)); },
    setAttribute: (k, v) => {
      attrs[k] = String(v);
      if (k.startsWith("data-")) {
        const prop = k.slice(5).replace(/-([a-z0-9])/g, (_, ch) => ch.toUpperCase());
        node.dataset[prop] = String(v);
      }
    },
    getAttribute: (k) => (k in attrs ? attrs[k] : null),
    removeAttribute: (k) => { delete attrs[k]; },
    append: (...items) => items.forEach(it => { if (it && typeof it === "object") { it.parentNode = node; kids.push(it); } }),
    appendChild: (it) => { if (it && typeof it === "object") { it.parentNode = node; kids.push(it); } return it; },
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatch: (ev, extra) => (listeners[ev] || []).forEach(fn => fn(Object.assign({ target: node, preventDefault() {} }, extra || {}))),
    closest: (sel) => {
      const parts = sel.split(",").map(s => s.trim().replace(/^\[|\]$/g, ""));
      for (let cur = node; cur; cur = cur.parentNode) {
        if (parts.some(a => cur.getAttribute(a) !== null || (a.startsWith("data-") && a.slice(5) in cur.dataset))) return cur;
      }
      return null;
    },
    querySelectorAll: (sel) => {
      const out = [];
      const attrMatch = sel.match(/^\[([^\]=]+)(?:="([^"]*)")?\]$/);
      const clsMatch = sel.startsWith(".") ? sel.slice(1) : null;
      const tagMatch = /^[a-z]+$/i.test(sel) ? sel.toUpperCase() : null;
      const walk = (n) => {
        for (const k of n.children) {
          if (attrMatch && k.getAttribute(attrMatch[1]) !== null && (!attrMatch[2] || k.getAttribute(attrMatch[1]) === attrMatch[2])) out.push(k);
          else if (clsMatch && k.classList.contains(clsMatch)) out.push(k);
          else if (tagMatch && k.tagName === tagMatch) out.push(k);
          walk(k);
        }
      };
      walk(node);
      return out;
    },
    showModal: () => { node.open = true; },
    close: () => { node.open = false; },
  };
  return node;
}

// 1. Test web/v9/v9_notifications.js write_upgrade pre-selection
{
  const byId = {};
  const reg = (id, tag) => (byId[id] = makeNode(tag || "div", id));
  const dlg = reg("v9LeaseApprovalDialog", "dialog");
  const sel = reg("v9ApprovalScopeSelect", "select");
  ["standing_read_only", "read_only", "read_write", "read_handoff"].forEach(v => {
    const o = makeNode("option"); o.value = v; sel.appendChild(o);
  });
  ["v9ApprovalMatchCode", "v9ApprovalProject", "v9ApprovalSession", "v9ApprovalReason", "v9ApprovalStatus", "v9ApprovalChatLabel", "v9ApprovalCoissueRow", "v9ApprovalDurationRow", "v9ApprovalIdleRow", "v9ApprovalExpiry"].forEach(id => reg(id, "div"));
  const coChk = reg("v9ApprovalCoissueStanding", "input");
  const appBtn = reg("v9ApprovalApproveBtn", "button"); appBtn.setAttribute("data-v9-lease-action", "approve");
  const durBtns = [2, 4, 8, 0].map(h => { const b = makeNode("button"); b.setAttribute("data-v9-lease-duration", String(h)); dlg.appendChild(b); return b; });
  const idleBtns = [3600, 7200, 14400].map(s => { const b = makeNode("button"); b.setAttribute("data-v9-lease-idle", String(s)); dlg.appendChild(b); return b; });
  dlg.append(sel, coChk, appBtn);

  const doc = {
    readyState: "complete",
    getElementById: (id) => byId[id] || null,
    createElement: (t) => makeNode(t),
    querySelectorAll: (s) => dlg.querySelectorAll(s),
    addEventListener: () => {},
  };
  const ctx = {
    window: null, document: doc, navigator: {}, location: { pathname: "/web" },
    setInterval: () => 1, clearInterval: () => {}, setTimeout, clearTimeout,
    URLSearchParams, WeakSet, Set, Array, Object, Number, String, Boolean, Math, Date, JSON,
    AgyV9: { state: { unlocked: true } },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);

  for (const reqCase of [
    { request_id: "lreq_up_missing", request_kind: "write_upgrade", project_id: "p1", expected: "read_write" },
    { request_id: "lreq_up_empty", request_kind: "write_upgrade", scope: "", project_id: "p1", expected: "read_write" },
    { request_id: "lreq_up_ro", request_kind: "write_upgrade", scope: "read_only", standing: true, project_id: "p1", expected: "read_write" },
    { request_id: "lreq_up_ho", request_kind: "write_upgrade", scope: "read_only", requested_scope: "read_handoff", project_id: "p1", expected: "read_handoff" },
  ]) {
    ctx.V9.Notifications.openApprovalModal(reqCase, true);
    assert.strictEqual(sel.value, reqCase.expected);
    assert.strictEqual(durBtns[3].disabled, true);
    assert.strictEqual(durBtns[3].getAttribute("aria-disabled"), "true");
    assert.strictEqual(durBtns[1].getAttribute("aria-pressed"), "true");
    durBtns[3].dispatch("click");
    assert.strictEqual(sel.value, reqCase.expected);
    ctx.V9.Notifications.closeApprovalModal(false);
  }
}

// 2. Test web/approve.html inline script write_upgrade & Origin row
function runApproveHtmlCase(reqObj) {
  const byId = {};
  const reg = (id, tag) => (byId[id] = makeNode(tag || "div", id));
  ["v9AuthOverlay", "v9AuthDesc", "v9PasskeyUnlockRow", "v9PasskeyUnlockBtn", "v9PasskeySupportNote", "v9RecoveryUnavailableNote", "v9PasswordUnlockRow", "v9UnlockForm", "v9PassInput", "v9UnlockBtn", "v9AuthStatus", "v9AppShell", "reqP", "codeV", "dl", "scopeS", "coRow", "coChk", "durR", "idlR", "reqSt", "denyB", "appB", "doneP", "doneT", "doneS", "doneB", "altB"].forEach(id => reg(id));
  byId.durR.appendChild(makeNode("div"));
  byId.idlR.appendChild(makeNode("div"));
  const doc = {
    getElementById: (id) => byId[id] || null,
    createElement: (t) => makeNode(t),
    querySelectorAll: () => [],
  };
  const ctx = {
    window: null, document: doc, navigator: {}, location: { pathname: "/web/approve", search: "" },
    PublicKeyCredential: undefined, URLSearchParams, Array, Object, Number, String, Boolean, Math, Date, JSON, RegExp, Error,
    setInterval: () => 1, clearInterval: () => {},
    fetch: () => Promise.resolve({ ok: true, json: async () => ({ requests: [reqObj] }) }),
    __AGY_BOOT_AUTH: { unlocked: true, pending_lease_requests: [reqObj] },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(process.argv[2], ctx);
  return byId;
}

{
  const b1 = runApproveHtmlCase({
    request_id: "lreq_a1", request_kind: "write_upgrade", scope: "read_only", standing: true,
    project_name: "Alpha", last_origin: { masked_cidr: "198.51.\u2022\u2022\u2022.0/24", cidr: "198.51.100.0/24" },
  });
  assert.strictEqual(b1.scopeS.value, "read_write");
  const durButtons = b1.durR.lastChild.children;
  const b4 = durButtons.find(b => String(b.dataset.dur) === "4");
  const b0 = durButtons.find(b => String(b.dataset.dur) === "0");
  assert.strictEqual(b4.getAttribute("aria-pressed"), "true");
  assert.strictEqual(b0.disabled, true);
  b0.dispatch("click");
  assert.strictEqual(b1.scopeS.value, "read_write");
  const dlRows = b1.dl.children.map(r => [r.children[0].textContent, r.children[1].textContent, r.classList.contains("hidden")]);
  const originRow = dlRows.find(r => r[0] === "Origin");
  assert(originRow && originRow[1] === "198.51.\u2022\u2022\u2022.0/24" && originRow[2] === false);

  const b2 = runApproveHtmlCase({
    request_id: "lreq_a2", request_kind: "write_upgrade", scope: "", requested_scope: "read_handoff", project_name: "Alpha",
  });
  assert.strictEqual(b2.scopeS.value, "read_handoff");
  assert.strictEqual(b2.dl.children.some(r => r.children[0].textContent === "Origin" && !r.classList.contains("hidden")), false);
}

// 3. Test web/v9/v9_lease_ui.js Last Origin badge via textContent
{
  const doc = { getElementById: () => null, createElement: (t) => makeNode(t) };
  const ctx = {
    window: null, document: doc, Array, Object, Number, String, Boolean, Math, Date, JSON, Set, Promise,
    AgyV9: { CidrRadar: { isMasked: () => true } },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(process.argv[3], "utf8"), ctx);

  const cardMasked = ctx.V9.LeaseUI.createLeaseCard({
    lease_id: "lease-abc123", project_id: "p1", project_name: "Alpha", scope: "read_write", standing: false,
    last_origin: { cidr: "198.51.100.0/24", masked_cidr: "198.51.\u2022\u2022\u2022.0/24", country: "US<img src=x>" },
  });
  const badges = cardMasked.querySelectorAll(".v9-lease-origin-badge");
  assert.strictEqual(badges.length, 1);
  assert.strictEqual(badges[0].textContent, "US<img src=x> \u00b7 198.51.\u2022\u2022\u2022.0/24");

  ctx.AgyV9.CidrRadar = { isMasked: () => false };
  const cardUnmasked = ctx.V9.LeaseUI.createLeaseCard({
    lease_id: "lease-abc124", project_id: "p1", project_name: "Alpha", scope: "read_write", standing: false,
    last_origin: { cidr: "198.51.100.0/24", masked_cidr: "198.51.\u2022\u2022\u2022.0/24", country: "US" },
  });
  const badges2 = cardUnmasked.querySelectorAll(".v9-lease-origin-badge");
  assert.strictEqual(badges2.length, 1);
  assert.strictEqual(badges2[0].textContent, "US \u00b7 198.51.100.0/24");
}
console.log("NODE_VM_OK");
"""
    proc = subprocess.run(
        [
            "node",
            "-e",
            node_probe,
            str(WEB_DIR / "v9" / "v9_notifications.js"),
            approve_js,
            str(WEB_DIR / "v9" / "v9_lease_ui.js"),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert proc.returncode == 0, f"Node VM check failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "NODE_VM_OK" in proc.stdout


def test_v9_cidr_radar_hygiene_and_line_budget() -> None:
    for rel in ("v9_cidr_radar.js", "v9_cidr_radar.css"):
        path = WEB_DIR / "v9" / rel
        text = path.read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 500, f"{rel} exceeded 500 lines"
        assert "!important" not in text
        assert not _EMOJI_RE.search(text)
        assert "operator" not in text.lower()
        assert "innerHTML" not in text
        assert not _MODEL_WORDS_RE.search(text)
