"""Regression tests for v5.6.5 doorway CIDR radar, spoof-resistant origin extraction, ledger bounds, wire omission, and showcase scrubbing."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    config as cfg,
    doorway_cidr_ledger,
    dual_leases,
    hygiene,
    lease_policy,
    middleware,
    recovery_auth,
    tools_ops,
    web_routes,
)

_FORBIDDEN_KEYS = {"model", "target_model", "llm", "agent"}
_MODEL_WORDS_RE = re.compile(r"\b(?:carbon|neon|hydrogen|helium|opus|sonnet)\b", re.I)
_RFC1918_RE = re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")


def _load_showcase_scrub() -> Any:
    path = SCRIPTS_DIR / "showcase_cidr_scrub.py"
    spec = importlib.util.spec_from_file_location("showcase_cidr_scrub", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bg_dir = tmp_path / "bg"
    data_dir = tmp_path / "data"
    bg_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    for mod in (cfg, doorway_cidr_ledger, tools_ops, web_routes):
        if hasattr(mod, "AGY_BG_DIR"):
            monkeypatch.setattr(mod, "AGY_BG_DIR", bg_dir)
        if hasattr(mod, "AGY_DATA_DIR"):
            monkeypatch.setattr(mod, "AGY_DATA_DIR", data_dir)
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    return bg_dir


def _assert_clean_obj(obj: Any) -> None:
    raw = json.dumps(obj, ensure_ascii=False)
    assert "nxl_" not in raw.lower()
    assert not _MODEL_WORDS_RE.search(raw)
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                assert str(k).lower() not in _FORBIDDEN_KEYS
                stack.append(v)
        elif isinstance(cur, list):
            stack.extend(cur)


def test_extract_request_origin_spoof_resistance_and_trusted_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    spoofed_hdrs = {
        "cf-connecting-ip": "203.0.113.99",
        "cf-ipcountry": "US",
        "cf-ipasn": "15169",
        "x-asn": "AS15169",
    }

    for peer_ip in ("127.0.0.1", "::1", "192.168.10.25"):
        origin = recovery_auth.extract_request_origin(spoofed_hdrs, scope={"client": (peer_ip, 51234)})
        assert origin["client_ip"] == peer_ip
        assert origin["peer_ip"] == peer_ip
        assert origin["trusted_proxy"] is False
        assert origin["country"] == "LAN"
        assert origin["asn"] == "Local RFC1918 Network"

    pub_untrusted = recovery_auth.extract_request_origin(spoofed_hdrs, scope={"client": ("203.0.113.5", 44321)})
    assert pub_untrusted == {
        "client_ip": "203.0.113.5",
        "peer_ip": "203.0.113.5",
        "trusted_proxy": False,
        "country": "Unknown",
        "asn": "Unknown",
        "has_cf_header": True,
    }

    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.10.0.0/24")
    trusted = recovery_auth.extract_request_origin(
        [
            (b"CF-Connecting-IP", b"198.51.100.42"),
            (b"CF-IPCountry", b"us"),
            (b"CF-IPASN", b"15169"),
        ],
        scope={"client": ("10.10.0.5", 8080)},
    )
    assert trusted == {
        "client_ip": "198.51.100.42",
        "peer_ip": "10.10.0.5",
        "trusted_proxy": True,
        "country": "US",
        "asn": "AS15169",
        "has_cf_header": True,
    }

    x_asn_trusted = recovery_auth.extract_request_origin(
        {"cf-connecting-ip": "198.51.100.43", "cf-ipcountry": "DE", "x-asn": "as64512"},
        scope={"client": ("10.10.0.5", 8080)},
    )
    assert x_asn_trusted["country"] == "DE"
    assert x_asn_trusted["asn"] == "AS64512"

    for bad_cc, bad_asn in (("<script>", "ASabc"), ("XX", "<script>15169"), ("T1", "12345678901"), ("u1", "AS-1")):
        sanitized = recovery_auth.extract_request_origin(
            {"cf-connecting-ip": "198.51.100.50", "cf-ipcountry": bad_cc, "cf-ipasn": bad_asn},
            scope={"client": ("10.10.0.5", 8080)},
        )
        assert sanitized["trusted_proxy"] is True
        assert sanitized["country"] == "Unknown"
        assert sanitized["asn"] == "Unknown"


def test_cidr_normalization_masking_and_rfc_docs_not_lan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    assert recovery_auth.normalize_cidr_for_ip("198.51.100.77") == ("198.51.100.0/24", 4, False)
    assert recovery_auth.normalize_cidr_for_ip("2001:db8:42:abcd::8") == ("2001:db8:42::/48", 6, False)
    assert recovery_auth.normalize_cidr_for_ip("192.168.1.9") == ("192.168.1.0/24", 4, True)
    assert recovery_auth.normalize_cidr_for_ip("fd00:10::5") == ("fd00:10::/48", 6, True)
    assert recovery_auth.normalize_cidr_for_ip("::ffff:203.0.113.5") == ("203.0.113.0/24", 4, False)

    assert recovery_auth.mask_ip_or_cidr("198.51.100.77") == "198.51.•••.77"
    assert recovery_auth.mask_ip_or_cidr("198.51.100.0/24") == "198.51.•••.0/24"
    assert recovery_auth.mask_ip_or_cidr("2001:db8:42::8") == "2001:db8:•••::8"
    assert recovery_auth.mask_ip_or_cidr("2001:db8:42::/48") == "2001:db8:•••::/48"
    assert recovery_auth.mask_ip_or_cidr("::ffff:203.0.113.0/120") == "203.0.•••.0/24"

    for doc_ip in ("203.0.113.5", "198.51.100.10", "2001:db8:42::8"):
        assert recovery_auth.is_lan_ip(doc_ip) is False
        _, _, is_lan = recovery_auth.normalize_cidr_for_ip(doc_ip)
        assert is_lan is False
        orig = recovery_auth.extract_request_origin({}, scope={"client": (doc_ip, 9000)})
        assert orig["country"] == "Unknown"
        assert orig["asn"] == "Unknown"


def test_ledger_verdicts_jsonrpc_200_and_unlock_outcomes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_env(tmp_path, monkeypatch)
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.10.0.0/24")

    async def _run_cases() -> None:
        monkeypatch.setattr(middleware, "record_wire_telemetry", lambda *_a, **_kw: None)

        async def _inner_app(scope: dict[str, Any], receive: Any, send: Any) -> None:
            raw = b""
            while True:
                msg = await receive()
                raw += msg.get("body") or b""
                if not msg.get("more_body", False):
                    break
            req = json.loads(raw.decode("utf-8"))
            mode = req.get("params", {}).get("arguments", {}).get("mode", "ok")
            if mode == "lease_required":
                body = lease_policy.lease_required_json("Need lease").encode("utf-8")
            elif mode == "scope_mismatch":
                body = lease_policy.lease_error_payload("LEASE_SCOPE_MISMATCH", "Wrong project").encode("utf-8")
            elif mode == "pending_timeout":
                body = lease_policy.lease_error_payload("PENDING_TIMEOUT", "Timed out").encode("utf-8")
            else:
                body = b'{"jsonrpc":"2.0","id":1,"result":{"ok":true}}'
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode("ascii"))]})
            await send({"type": "http.response.body", "body": body, "more_body": False})

        mw = middleware.BridgeCompatMiddleware(_inner_app, praxis_app=_inner_app, praxis_token="p" * 40)

        async def _call(method: str, path: str, client_ip: str, hdrs: list[tuple[bytes, bytes]], payload: dict[str, Any] | None = None) -> int:
            sent: list[dict[str, Any]] = []
            body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else b""
            done = False

            async def _recv() -> dict[str, Any]:
                nonlocal done
                if done:
                    return {"type": "http.disconnect"}
                done = True
                return {"type": "http.request", "body": body_bytes, "more_body": False}

            async def _send(msg: dict[str, Any]) -> None:
                sent.append(msg)

            scope = {"type": "http", "method": method, "path": path, "headers": hdrs, "client": (client_ip, 55000)}
            await mw(scope, _recv, _send)
            return int(next(m["status"] for m in sent if m.get("type") == "http.response.start"))

        cf_hdrs = [(b"cf-connecting-ip", b"198.51.100.12"), (b"cf-ipcountry", b"US"), (b"cf-ipasn", b"15169")]
        assert await _call("POST", "/mcp", "10.10.0.5", cf_hdrs, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "manage_nexus_ops", "arguments": {"mode": "ok"}}}) == 200
        assert await _call("POST", "/mcp", "10.10.0.5", cf_hdrs, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "manage_nexus_ops", "arguments": {"mode": "lease_required"}}}) == 200
        assert await _call("POST", "/mcp", "10.10.0.5", cf_hdrs, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "manage_nexus_ops", "arguments": {"mode": "scope_mismatch"}}}) == 200
        assert await _call("POST", "/mcp", "10.10.0.5", cf_hdrs, {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "manage_nexus_ops", "arguments": {"mode": "pending_timeout"}}}) == 200
        assert await _call("GET", "/mcp", "10.10.0.5", [(b"cf-connecting-ip", b"203.0.113.20")]) == 405
        assert await _call("POST", f"/praxis/{'q' * 40}/mcp", "127.0.0.1", [(b"host", b"127.0.0.1:8765")]) == 404
        assert await _call("POST", f"/praxis/{'p' * 40}/mcp", "127.0.0.1", [(b"host", b"127.0.0.1:8765"), (b"x-forwarded-for", b"203.0.113.99")]) == 403

        media_sent: list[dict[str, Any]] = []
        monkeypatch.setattr(web_routes, "verify_and_resolve_media", lambda _p: (None, b"application/json", 403, "Bad HMAC"))
        await web_routes._serve_static_or_media(
            tmp_path, "/web/media/bad_hmac/sample.png", "GET",
            lambda msg: asyncio.sleep(0, result=media_sent.append(msg)),
            headers=[(b"cf-connecting-ip", b"203.0.113.21")],
            scope={"client": ("10.10.0.5", 4444)},
        )

    asyncio.run(_run_cases())

    tok = cfg._MCP_REQUEST_CTX.set({"doorway": "nexus"})
    try:
        pending_res = {"ok": False, "code": "PENDING_APPROVAL", "lease_id": "lease-abc123"}
        assert doorway_cidr_ledger.record_unlock_outcome(pending_res) is pending_res
        assert cfg._MCP_REQUEST_CTX.get()["verdict"] == "handshake"
        assert cfg._MCP_REQUEST_CTX.get()["outcome_code"] == "PENDING_APPROVAL"

        approved_json = json.dumps({"ok": True, "status": "approved", "lease_id": "lease-abc123"})
        assert doorway_cidr_ledger.record_unlock_outcome(approved_json) == approved_json
        assert cfg._MCP_REQUEST_CTX.get()["verdict"] == "approved"
        assert cfg._MCP_REQUEST_CTX.get()["outcome_code"] == "APPROVED"

        denied_res = {"ok": False, "code": "LEASE_DENIED"}
        assert doorway_cidr_ledger.record_unlock_outcome(denied_res) is denied_res
        assert cfg._MCP_REQUEST_CTX.get()["verdict"] == "denied"
    finally:
        cfg._MCP_REQUEST_CTX.reset(tok)

    radar = doorway_cidr_ledger.build_cidr_radar_payload()
    by_cidr = {row["cidr"]: row for row in radar["cidrs"]}
    assert by_cidr["198.51.100.0/24"]["approved"] == 1
    assert by_cidr["198.51.100.0/24"]["handshake"] == 2
    assert by_cidr["198.51.100.0/24"]["denied"] == 1
    assert by_cidr["203.0.113.0/24"]["denied"] == 2
    assert by_cidr["127.0.0.0/24"]["denied"] == 2


def test_attach_lease_origin_privacy_mode_0600_and_bounds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_env(tmp_path, monkeypatch)
    now_ts = 1798740000.0

    tok = cfg._MCP_REQUEST_CTX.set({
        "origin": {
            "client_ip": "198.51.100.77",
            "country": "US nxl_leak999",
            "asn": "AS15169 nxl_secret123",
        }
    })
    try:
        _, lease_rec = dual_leases.build_lease_record(
            project_id="proj-1", session_id="sess-1", project_name="Alpha",
            scope="read_write", chat_label="Chat", handoff_id="",
            standing=False, dur_h=4, revisit_w=3600, now_ts=now_ts,
        )
        doorway_cidr_ledger.attach_lease_origin(lease_rec)
        summary = dual_leases.sanitize_lease_summary(lease_rec, now_ts)
        assert "last_origin" in summary
        assert summary["last_origin"]["cidr"] == "198.51.100.0/24"
        assert summary["last_origin"]["masked_cidr"] == "198.51.•••.0/24"
        assert "198.51.100.77" not in json.dumps(summary)
        assert "nxl_" not in json.dumps(summary["last_origin"]).lower()

        injected_rec = dict(lease_rec)
        injected_rec["last_origin"] = {
            "cidr": "198.51.100.0/24",
            "masked_cidr": "198.51.•••.0/24",
            "country": "198.51.100.77",
            "asn": "nxl_secret_token",
            "updated_at": now_ts,
        }
        sanitized_inj = dual_leases.sanitize_lease_summary(injected_rec, now_ts)
        assert sanitized_inj["last_origin"]["country"] == ""
        assert sanitized_inj["last_origin"]["asn"] == ""
    finally:
        cfg._MCP_REQUEST_CTX.reset(tok)

    doorway_cidr_ledger.record_doorway_event(
        {"client_ip": "198.51.100.88", "country": "nxl_secret123", "asn": "AS64512 nxl_secret123"},
        doorway="nexus-nxl_secret123",
        verdict="approved",
        code="OK nxl_secret123",
        lease_id="nxl_secret123",
        caller="Client nxl_secret123",
        now_ts=now_ts,
    )
    blk_res = doorway_cidr_ledger.set_cidr_block_state(
        "203.0.113.0/24", "block", mode="local_flagged", cf_item_id="item_nxl_secret123", note="block nxl_secret123", now_ts=now_ts - (40 * 86400.0)
    )
    assert blk_res["ok"] is True

    ledger_path = doorway_cidr_ledger.get_ledger_path()
    assert stat.S_IMODE(ledger_path.stat().st_mode) == 0o600
    ledger_doc = json.loads(ledger_path.read_text(encoding="utf-8"))
    _assert_clean_obj(ledger_doc)

    # Bound check: >64 IPs in one CIDR + >200 CIDRs while preserving blocked_cidrs with 0 IPs
    for i in range(1, 70):
        doorway_cidr_ledger.record_doorway_event(
            {"client_ip": f"198.51.100.{i}", "country": "US", "asn": "AS64512"},
            doorway="nexus", verdict="approved", now_ts=now_ts + i,
        )
    mid_doc = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert len(mid_doc["cidrs"]["198.51.100.0/24"]["ips"]) == doorway_cidr_ledger.MAX_IPS_PER_CIDR

    for j in range(1, 206):
        b2, b3 = divmod(j, 250)
        doorway_cidr_ledger.record_doorway_event(
            {"client_ip": f"198.{18 + b2}.{b3}.5", "country": "US", "asn": "AS64512"},
            doorway="nexus", verdict="approved", now_ts=now_ts + 100 + j,
        )
    after_doc = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert len(after_doc["cidrs"]) <= doorway_cidr_ledger.MAX_CIDRS

    radar = doorway_cidr_ledger.build_cidr_radar_payload(now_ts=now_ts + 400)
    _assert_clean_obj(radar)
    blocked_rows = [r for r in radar["cidrs"] if r["cidr"] == "203.0.113.0/24"]
    assert len(blocked_rows) == 1
    assert blocked_rows[0]["cf_blocked"] is True
    assert blocked_rows[0]["ip_count"] == 0


def test_mcp_wire_omission_and_post_swr_overlay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_env(tmp_path, monkeypatch)
    doorway_cidr_ledger.record_doorway_event(
        {"client_ip": "198.51.100.15", "country": "US", "asn": "AS64512"},
        doorway="nexus", verdict="approved", code="OK",
    )

    stats_bytes = json.dumps({"ok": True, "totals": {"calls": 3}}).encode("utf-8")
    overlaid = json.loads(doorway_cidr_ledger.overlay_cidr_radar_on_stats_bytes(stats_bytes, cf_configured=False).decode("utf-8"))
    assert "doorway_cidr_radar" in overlaid
    assert overlaid["doorway_cidr_radar"]["summary"]["observed_cidrs"] == 1
    assert doorway_cidr_ledger.overlay_cidr_radar_on_stats_bytes(b"[]") == b"[]"
    assert doorway_cidr_ledger.overlay_cidr_radar_on_stats_bytes(b"{bad") == b"{bad"

    # hygiene.py wire guard strips doorway_cidr_radar
    bloated_payload = {
        "ok": True,
        "doorway_cidr_radar": overlaid["doorway_cidr_radar"],
        "notes": "x" * 24000,
    }
    compacted = json.loads(hygiene.compact_payload_to_wire_budget(bloated_payload))
    assert "doorway_cidr_radar" not in compacted

    # tools_ops.py stats drop_keys strips doorway_cidr_radar
    monkeypatch.setattr(tools_ops, "require_mcp_lease", lambda **_kw: (True, "", {"project_id": "proj-1", "project_name": "Alpha", "scope": "read_only", "standing": False}))
    monkeypatch.setattr(tools_ops, "build_nexus_stats_bundle", lambda **_kw: {"ok": True, "ascii_mobile_report": "ok", "doorway_cidr_radar": overlaid["doorway_cidr_radar"], "totals": {"calls": 3}})
    monkeypatch.setattr(tools_ops, "_scoped_bg_api_jobs", lambda *_a, **_kw: [])
    ops_out = json.loads(tools_ops.manage_background_run(action="stats", lease_token="nxl_dummy"))
    assert ops_out["ok"] is True
    assert "doorway_cidr_radar" not in ops_out


def test_showcase_cidr_scrub_and_fail_closed() -> None:
    scrub = _load_showcase_scrub()
    synthetic = scrub.build_synthetic_cidr_radar()
    scrub.assert_no_cidr_leaks(synthetic)
    assert not _RFC1918_RE.search(json.dumps(synthetic))

    dirty_bundle = {
        "ok": True,
        "doorway_cidr_radar": {
            "cidrs": [{
                "cidr": "192.168.1.0/24",
                "asn": "AS99999 Private ISP",
                "lease_ids": ["nxl_secret_lease_tok"],
                "ips": [{"ip": "192.168.1.50"}],
            }]
        },
    }
    scrubbed = scrub.scrub_bundle_cidr_radar(dirty_bundle)
    scrub.assert_no_cidr_leaks(scrubbed)
    assert "192.168.1.50" not in json.dumps(scrubbed)
    assert "nxl_" not in json.dumps(scrubbed).lower()

    for bad_obj in (
        {"doorway_cidr_radar": {"cidrs": [{"note": "nxl_secret123"}]}},
        {"doorway_cidr_radar": {"cidrs": [{"model": "foo"}]}},
        {"doorway_cidr_radar": {"cidrs": [{"caller": "carbon worker"}]}},
        {"doorway_cidr_radar": {"cidrs": [{"ip": "192.168.1.5"}]}},
    ):
        with pytest.raises(ValueError, match="CIDR radar privacy check failed"):
            scrub.assert_no_cidr_leaks(bad_obj)
