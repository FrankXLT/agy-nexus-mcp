"""tests/test_v48b1_passkeys_and_leases.py — AGY-Nexus v4.8B-1 Passkeys & Scoped Leases Verification."""
from __future__ import annotations

import asyncio, base64, hashlib, json, shutil, sqlite3, stat, struct, subprocess, sys, time
from pathlib import Path
from typing import Any

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
import pytest
from webauthn.helpers import bytes_to_base64url

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    bucket_api, budget_web_api, config as cfg, handoff, handoff_queue_store,
    passkey_auth, passkey_store, relay_store, relay_web_api, routing as routing_mod,
    session_leases, sessions as sess_mod, target_resolver, tools_media, tools_ops,
    tools_relay, tools_session, tools_workspace, uploads, web_auth_routes,
    web_routes, wire_schemas, workspace as ws_mod,
)

_PHRASE = "cobalt passkey lease vault"
_SECRET = "bearer-path-secret-v48b1"
_PNG_1X1 = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7Z0dcAAAAASUVORK5CYII=")
_PID_A, _PID_B = "10000000-0000-4000-8000-000000000001", "10000000-0000-4000-8000-000000000002"
_MOCK_PROJECTS = {
    _PID_A: {"slug": "alpha-core", "name": "Alpha Core"},
    _PID_B: {"slug": "beta-platform", "name": "Beta Platform"},
}


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir, cfg_ws_dir = data_dir / "brain", ws_dir / "projects", ws_dir / "configuration"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", cfg_ws_dir, cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)
    ws_a, ws_b = proj_dir / _MOCK_PROJECTS[_PID_A]["slug"], proj_dir / _MOCK_PROJECTS[_PID_B]["slug"]
    for pid, ws_p in ((_PID_A, ws_a), (_PID_B, ws_b)):
        ws_p.mkdir(parents=True, exist_ok=True)
        for args in (("init",), ("config", "user.name", "Bot"), ("config", "user.email", "bot@example.com")):
            subprocess.run(["git", "-C", str(ws_p), *args], capture_output=True, check=True)
        (ws_p / "README.md").write_text(f"# {pid}\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(ws_p), "add", "."], capture_output=True, check=True)
        subprocess.run(["git", "-C", str(ws_p), "commit", "-m", "init"], capture_output=True, check=True)
        (ws_p / "README.md").write_text(f"# {pid}\nmodified\n", encoding="utf-8")
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": _MOCK_PROJECTS[pid]["name"], "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
            encoding="utf-8",
        )
    conv_a, conv_b = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    con = sqlite3.connect(str(db_file))
    con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT)")
    for cid, title, pid, ws_p in ((conv_a, "Alpha Session", _PID_A, ws_a), (conv_b, "Beta Session", _PID_B, ws_b)):
        con.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, 'IDLE', 12, '2026-12-02T12:00:00Z', 0, 0, ?)", (cid, title, pid, json.dumps([f"file://{ws_p}"])))
        sdir = brain_dir / cid
        up_dir = sdir / "scratch" / "uploads_20261202_120000"
        up_dir.mkdir(parents=True, exist_ok=True)
        (sdir / "task.md").write_text(f"# {title}\n", encoding="utf-8")
        (up_dir / "01_shot.png").write_bytes(_PNG_1X1)
    con.commit()
    con.close()
    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": cfg_ws_dir, "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir,
        "STATE_FILE": tmp_path / "session_state.json",
    }
    for mod in (
        cfg, passkey_store, passkey_auth, web_auth_routes, session_leases, web_routes,
        relay_web_api, budget_web_api, bucket_api, uploads, tools_session, tools_workspace,
        tools_media, tools_ops, tools_relay, handoff, sess_mod, routing_mod, target_resolver,
        handoff_queue_store, relay_store, wire_schemas, ws_mod,
    ):
        for k, v in attrs.items():
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(cfg, "PASS_HASH", cfg.normalize_phrase(_PHRASE))
    monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    monkeypatch.setattr(cfg, "SESSION_STATE", {
        "unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [],
        "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0,
        "session_workspace_map": {}, "session_workspace_uris_map": {}, "session_project_map": {},
        "session_project_name_map": {}, "session_title_map": {},
    })
    web_routes._STATS_CACHE.clear()
    return {"bg": bg_dir, "brain": brain_dir, "ws_a": ws_a, "ws_b": ws_b, "conv_a": conv_a, "conv_b": conv_b, "pid_a": _PID_A, "pid_b": _PID_B}


def _b64u(raw: bytes) -> str:
    return bytes_to_base64url(raw).rstrip("=")


def _make_p256_attestation(rp_id: str, origin: str, challenge_b64: str) -> tuple[ec.EllipticCurvePrivateKey, str, dict[str, Any]]:
    priv = ec.generate_private_key(ec.SECP256R1())
    nums = priv.public_key().public_numbers()
    cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: nums.x.to_bytes(32, "big"), -3: nums.y.to_bytes(32, "big")})
    cred_id = hashlib.sha256(cose).digest()[:24]
    cid_b64 = _b64u(cred_id)
    auth_data = hashlib.sha256(rp_id.encode("utf-8")).digest() + b"\x45" + struct.pack(">I", 0) + (b"\x00" * 16) + struct.pack(">H", len(cred_id)) + cred_id + cose
    att_obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
    client_data = json.dumps({"type": "webauthn.create", "challenge": challenge_b64, "origin": origin}).encode("utf-8")
    return priv, cid_b64, {
        "id": cid_b64, "rawId": cid_b64, "type": "public-key",
        "response": {"clientDataJSON": _b64u(client_data), "attestationObject": _b64u(att_obj), "transports": ["internal"]},
    }


def _make_p256_assertion(priv: ec.EllipticCurvePrivateKey, cred_id_b64: str, rp_id: str, origin: str, challenge_b64: str, sign_count: int) -> dict[str, Any]:
    client_data = json.dumps({"type": "webauthn.get", "challenge": challenge_b64, "origin": origin}).encode("utf-8")
    auth_data = hashlib.sha256(rp_id.encode("utf-8")).digest() + b"\x05" + struct.pack(">I", sign_count)
    sig = priv.sign(auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
    return {
        "id": cred_id_b64, "rawId": cred_id_b64, "type": "public-key",
        "response": {"clientDataJSON": _b64u(client_data), "authenticatorData": _b64u(auth_data), "signature": _b64u(sig), "userHandle": None},
    }


def _run_web_req(
    path: str, *, method: str = "GET", headers: list[tuple[bytes, bytes]] | None = None,
    body: bytes = b"", raw_qs: str = "", scheme: str = "http", client: tuple[str, int] = ("127.0.0.1", 55555),
) -> tuple[bool, int, dict[str, str], bytes]:
    hdrs_in = headers or []
    scope = {"type": "http", "method": method, "path": path, "scheme": scheme, "client": client, "headers": hdrs_in, "query_string": raw_qs.encode("latin-1")}
    sent_chunks: list[dict[str, Any]] = []
    body_sent = False

    async def receive() -> dict[str, Any]:
        nonlocal body_sent
        if body_sent:
            return {"type": "http.disconnect"}
        body_sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg: dict[str, Any]) -> None: sent_chunks.append(msg)

    handled = asyncio.run(web_routes.handle_web_request(scope, receive, send, WEB_DIR, path.rstrip("/"), method, hdrs_in, raw_qs=raw_qs))
    if not sent_chunks:
        return handled, 0, {}, b""
    start = next(m for m in sent_chunks if m["type"] == "http.response.start")
    return (
        handled, int(start["status"]),
        {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])},
        b"".join(m.get("body", b"") for m in sent_chunks if m["type"] == "http.response.body"),
    )


def _run_node_cjs(tmp_path: Path, filename: str, script_body: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for v4.8B-1 frontend VM tests"
    runner = tmp_path / filename
    runner.write_text(script_body, encoding="utf-8")
    proc = subprocess.run([node_bin, str(runner)], capture_output=True, text=True, check=False, timeout=15)
    assert proc.returncode == 0, f"Node harness {filename} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


# --- 1. Passkey Registration, Assertion, 60s Expiry & Sign-Count Replay ---


def test_v48b1_passkey_ceremonies_and_replay_protection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bg = _setup_isolated_env(tmp_path, monkeypatch)["bg"]
    hdrs = [(b"host", b"127.0.0.1:47200"), (b"origin", b"http://127.0.0.1:47200")]

    rp_local = passkey_auth.resolve_rp_and_origins(hdrs)
    assert rp_local["rp_id"] == "127.0.0.1" and rp_local["is_https"] is False
    rp_proxy = passkey_auth.resolve_rp_and_origins([(b"x-forwarded-proto", b"https"), (b"x-forwarded-host", b"agy.example.com")], scope={"client": ("127.0.0.1", 1234)})
    assert rp_proxy["rp_id"] == "agy.example.com" and rp_proxy["is_https"] is True and rp_proxy["primary_origin"] == "https://agy.example.com"
    with pytest.raises(passkey_auth.PasskeyAuthError) as forged_err:
        passkey_auth.resolve_rp_and_origins([(b"host", b"127.0.0.1:47200"), (b"origin", b"https://evil.example")])
    assert forged_err.value.status == 403 and forged_err.value.code == "ORIGIN_MISMATCH"

    reg_opts = passkey_auth.begin_registration(bg, hdrs, label="Pixel Fold")
    priv, cred_id_b64, reg_cred = _make_p256_attestation("127.0.0.1", "http://127.0.0.1:47200", reg_opts["options"]["challenge"])
    reg_res = passkey_auth.complete_registration(bg, challenge_id=reg_opts["challenge_id"], credential=reg_cred)
    assert reg_res["ok"] is True and reg_res["registered_count"] == 1
    assert stat.S_IMODE(bg.stat().st_mode) == 0o700 and stat.S_IMODE((bg / "passkeys.json").stat().st_mode) == 0o600
    assert "user_id" not in passkey_auth.get_passkey_summary(bg, include_user_id=False)
    assert passkey_auth.get_passkey_summary(bg, include_user_id=True)["user_id"]

    auth_opts = passkey_auth.begin_authentication(bg, hdrs)
    assert auth_opts["options"]["allowCredentials"] == []
    assertion_1 = _make_p256_assertion(priv, cred_id_b64, "127.0.0.1", "http://127.0.0.1:47200", auth_opts["options"]["challenge"], 1)
    auth_res = passkey_auth.complete_authentication(bg, challenge_id=auth_opts["challenge_id"], credential=assertion_1)
    assert auth_res["ok"] is True and auth_res["sign_count"] == 1 and auth_res["credential"]["last_used_at"]

    # Single-use challenge replay & sign-count replay fail
    with pytest.raises(passkey_auth.PasskeyAuthError) as ch_replay:
        passkey_auth.complete_authentication(bg, challenge_id=auth_opts["challenge_id"], credential=assertion_1)
    assert ch_replay.value.code == "CHALLENGE_EXPIRED"

    auth_opts2 = passkey_auth.begin_authentication(bg, hdrs)
    replay_assert = _make_p256_assertion(priv, cred_id_b64, "127.0.0.1", "http://127.0.0.1:47200", auth_opts2["options"]["challenge"], 1)
    with pytest.raises(passkey_auth.PasskeyAuthError) as sc_err:
        passkey_auth.complete_authentication(bg, challenge_id=auth_opts2["challenge_id"], credential=replay_assert)
    assert sc_err.value.status == 401 and sc_err.value.code in ("SIGN_COUNT_REPLAY", "AUTHENTICATION_FAILED")
    assert "sign count" in sc_err.value.message.lower()

    # 60s challenge expiry fails
    auth_opts3 = passkey_auth.begin_authentication(bg, hdrs)
    exp_assert = _make_p256_assertion(priv, cred_id_b64, "127.0.0.1", "http://127.0.0.1:47200", auth_opts3["options"]["challenge"], 2)
    real_time = time.time
    monkeypatch.setattr(passkey_store.time, "time", lambda: real_time() + 61.0)
    with pytest.raises(passkey_auth.PasskeyAuthError) as exp_err:
        passkey_auth.complete_authentication(bg, challenge_id=auth_opts3["challenge_id"], credential=exp_assert)
    assert exp_err.value.code == "CHALLENGE_EXPIRED"
    monkeypatch.undo()

    # Unknown cred -> 404 CREDENTIAL_NOT_FOUND; malformed cred ID -> 400; revoke -> subsequent auth 404
    auth_opts4 = passkey_auth.begin_authentication(bg, hdrs)
    unk_assert = _make_p256_assertion(priv, _b64u(b"unknown-cred-123456"), "127.0.0.1", "http://127.0.0.1:47200", auth_opts4["options"]["challenge"], 2)
    with pytest.raises(passkey_auth.PasskeyAuthError) as unk_err:
        passkey_auth.complete_authentication(bg, challenge_id=auth_opts4["challenge_id"], credential=unk_assert)
    assert unk_err.value.status == 404 and unk_err.value.code == "CREDENTIAL_NOT_FOUND"

    with pytest.raises(passkey_auth.PasskeyAuthError) as bad_id_err:
        passkey_auth.revoke_passkey(bg, "bad/id")
    assert bad_id_err.value.status == 400 and bad_id_err.value.code == "INVALID_CREDENTIAL_ID"

    rev = passkey_auth.revoke_passkey(bg, cred_id_b64)
    assert rev["ok"] is True and rev["remaining_count"] == 0
    with pytest.raises(passkey_auth.PasskeyAuthError) as post_rev:
        passkey_auth.begin_authentication(bg, hdrs)
    assert post_rev.value.status == 404 and post_rev.value.code == "NO_PASSKEYS_REGISTERED"


# --- 2. Signed HttpOnly Cookies, Bearer, Passphrase & Web Auth Routes ---


def test_v48b1_web_auth_routes_cookies_and_killswitch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_isolated_env(tmp_path, monkeypatch)
    bg, conv_a = env["bg"], env["conv_a"]
    local_hdrs = [(b"host", b"127.0.0.1:47200"), (b"origin", b"http://127.0.0.1:47200")]
    https_hdrs = [(b"x-forwarded-proto", b"https"), (b"x-forwarded-host", b"agy.example.com"), (b"origin", b"https://agy.example.com")]

    reg_opts = passkey_auth.begin_registration(bg, local_hdrs, label="Workstation")
    priv, cred_id_b64, reg_cred = _make_p256_attestation("127.0.0.1", "http://127.0.0.1:47200", reg_opts["options"]["challenge"])
    passkey_auth.complete_registration(bg, challenge_id=reg_opts["challenge_id"], credential=reg_cred)

    _, st_status, _, body_status = _run_web_req("/web/api/auth/status", headers=local_hdrs)
    st_json = json.loads(body_status)
    assert st_status == 200 and st_json["authenticated"] is False and st_json["passkeys_registered"] is True
    assert "user_id" not in st_json and cred_id_b64.encode("utf-8") not in body_status

    _, st_opt, _, body_opt = _run_web_req("/web/api/auth/passkey/login/options", method="POST", headers=local_hdrs)
    opt_doc = json.loads(body_opt)
    as_1 = _make_p256_assertion(priv, cred_id_b64, "127.0.0.1", "http://127.0.0.1:47200", opt_doc["options"]["challenge"], 1)
    _, st_ver, hdrs_ver, _ = _run_web_req(
        "/web/api/auth/passkey/login/verify", method="POST", headers=local_hdrs,
        body=json.dumps({"challenge_id": opt_doc["challenge_id"], "credential": as_1}).encode("utf-8"),
    )
    assert st_opt == 200 and st_ver == 200
    cookie_http = hdrs_ver["set-cookie"]
    assert "HttpOnly" in cookie_http and "SameSite=Strict" in cookie_http and "Secure" not in cookie_http
    cookie_hdr = [(b"cookie", cookie_http.split(";", 1)[0].encode("utf-8")), *local_hdrs]

    for path in ("/web/api/auth/passkeys", "/web/api/leases", "/web/api/stats", "/web/api/relay", "/web/api/budget", "/web/api/workspace/tree", f"/web/api/sessions/{conv_a}/bucket"):
        _, sc, _, bd = _run_web_req(path, headers=cookie_hdr)
        assert sc == 200 and json.loads(bd).get("locked") is not True
    up_body = json.dumps({"label": "vk", "files": [{"name": "a.txt", "content": "hi"}]}).encode("utf-8")
    _, sc_up, _, bd_up = _run_web_req(f"/web/api/sessions/{conv_a}/upload", method="POST", headers=[*cookie_hdr, (b"content-type", b"application/json")], body=up_body)
    assert sc_up == 200 and json.loads(bd_up)["ok"] is True

    # HTTPS login sets Secure
    reg_https = passkey_auth.begin_registration(bg, https_hdrs, label="Proxy Key")
    priv_h, cid_h, rc_h = _make_p256_attestation("agy.example.com", "https://agy.example.com", reg_https["options"]["challenge"])
    passkey_auth.complete_registration(bg, challenge_id=reg_https["challenge_id"], credential=rc_h)
    _, _, _, bo_h = _run_web_req("/web/api/auth/passkey/login/options", method="POST", headers=https_hdrs)
    oh = json.loads(bo_h)
    ah = _make_p256_assertion(priv_h, cid_h, "agy.example.com", "https://agy.example.com", oh["options"]["challenge"], 1)
    _, st_vh, hdrs_vh, _ = _run_web_req(
        "/web/api/auth/passkey/login/verify", method="POST", headers=https_hdrs,
        body=json.dumps({"challenge_id": oh["challenge_id"], "credential": ah}).encode("utf-8"),
    )
    assert st_vh == 200 and "HttpOnly" in hdrs_vh["set-cookie"] and "SameSite=Strict" in hdrs_vh["set-cookie"] and "Secure" in hdrs_vh["set-cookie"]

    # Approved-IP-only recovery password verify/unlock + Bearer PATH_SECRET
    for ep in ("/web/api/auth/verify", "/web/api/unlock"):
        _, sc_unapp, _, bd_unapp = _run_web_req(ep, method="POST", headers=[(b"x-nexus-passphrase", _PHRASE.encode("utf-8"))], client=("127.0.0.1", 50000))
        assert sc_unapp == 403 and json.loads(bd_unapp)["code"] == "RECOVERY_IP_NOT_ALLOWED"
    _, sc_unapp_l, _, bd_unapp_l = _run_web_req("/web/api/leases", headers=[(b"x-nexus-passphrase", _PHRASE.encode("utf-8"))], client=("127.0.0.1", 50000))
    assert sc_unapp_l == 403 and json.loads(bd_unapp_l)["code"] == "RECOVERY_IP_NOT_ALLOWED"

    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", _PHRASE)
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    for ep in ("/web/api/auth/verify", "/web/api/unlock"):
        _, sc_bad_ip, _, bd_bad_ip = _run_web_req(ep, method="POST", headers=[(b"x-nexus-passphrase", _PHRASE.encode("utf-8"))], client=("198.51.100.10", 50000))
        assert sc_bad_ip == 403 and json.loads(bd_bad_ip)["code"] == "RECOVERY_IP_NOT_ALLOWED"
        _, sc_v, _, bd_v = _run_web_req(ep, method="POST", headers=[(b"x-nexus-passphrase", _PHRASE.encode("utf-8"))], client=("127.0.0.1", 50000))
        bd_json = json.loads(bd_v)
        assert sc_v == 200 and bd_json["ok"] is True and bd_json["unlocked"] is True and bd_json["authenticated"] is True and bd_json["auth_method"] == "recovery_password"
    _, sc_rec_l, _, _ = _run_web_req("/web/api/leases", headers=[(b"x-nexus-passphrase", _PHRASE.encode("utf-8"))], client=("127.0.0.1", 50000))
    assert sc_rec_l == 200
    assert _run_web_req("/web/api/leases", headers=[(b"authorization", f"Bearer {_SECRET}".encode("utf-8"))], client=("127.0.0.1", 50000))[1] == 200
    assert _run_web_req("/web/api/leases", headers=[(b"authorization", f"Bearer {_PHRASE}".encode("utf-8"))], client=("127.0.0.1", 50000))[1] == 401

    # Lease CRUD + nxl_ rejection even with cookie
    _, sc_bad, _, _ = _run_web_req("/web/api/leases", method="POST", headers=cookie_hdr, body=json.dumps({"project_id": env["pid_a"], "session_id": conv_a, "duration_hours": 6}).encode("utf-8"))
    assert sc_bad == 400
    issued = [json.loads(_run_web_req("/web/api/leases", method="POST", headers=cookie_hdr, body=json.dumps({"project_id": env["pid_a"], "session_id": conv_a, "duration_hours": h}).encode("utf-8"))[3]) for h in (4, 8, 12)]
    nxl_tok, lid = issued[-1]["token"], issued[-1]["lease"]["lease_id"]
    for p in ("/web/api/leases", "/web/api/stats", "/web/api/workspace/tree"):
        assert _run_web_req(p, headers=[(b"x-nexus-passphrase", nxl_tok.encode("utf-8")), *cookie_hdr], client=("127.0.0.1", 50000))[1] == 401
    assert _run_web_req("/web/api/leases", headers=[(b"authorization", f"Bearer {nxl_tok}".encode("utf-8")), *cookie_hdr], client=("127.0.0.1", 50000))[1] == 401
    for env_k in ("AGY_RECOVERY_PASSWORD", "AGY_RECOVERY_ALLOWED_IPS", "AGY_TRUSTED_PROXIES"):
        monkeypatch.delenv(env_k, raising=False)
    _, sc_del, _, bd_del = _run_web_req(f"/web/api/leases/{lid}", method="DELETE", headers=cookie_hdr)
    assert sc_del == 200 and json.loads(bd_del)["revoked"] is True

    _run_web_req("/web/api/leases", method="POST", headers=cookie_hdr, body=json.dumps({"project_id": env["pid_a"], "session_id": conv_a, "duration_hours": 4}).encode("utf-8"))
    cfg.SESSION_STATE["unlocked_at"] = time.time()
    _, sc_la, _, bd_la = _run_web_req("/web/api/leases/lock-all", method="POST", headers=cookie_hdr)
    assert sc_la == 200 and json.loads(bd_la)["locked"] is True and cfg.SESSION_STATE["unlocked_at"] == 0.0
    assert _run_web_req("/web/api/leases", headers=cookie_hdr)[1] == 401 and session_leases.list_active_leases(bg) == []


# --- 3. 1:1:1 Scoped nxl_ Session Lease Store & MCP Confinement ---


def test_v48b1_scoped_leases_and_mcp_confinement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_isolated_env(tmp_path, monkeypatch)
    bg, conv_a, conv_b, pid_a = env["bg"], env["conv_a"], env["conv_b"], env["pid_a"]

    t0 = 1_700_000_000.0
    l1 = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a, duration_hours=4, now=t0)
    assert l1["lease"]["expires_at"] == pytest.approx(t0 + 14400.0) and l1["lease"]["revisit_expires_at"] == pytest.approx(t0 + 3600.0)
    leases_file = bg / "session_leases.json"
    assert stat.S_IMODE(leases_file.stat().st_mode) == 0o600
    raw_disk = leases_file.read_text(encoding="utf-8")
    assert l1["token"] not in raw_disk and "token_digest" in raw_disk

    l2 = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a, duration_hours=8, now=t0 + 10)
    assert l2["lease"]["expires_at"] == pytest.approx(t0 + 10 + 8 * 3600.0)
    assert session_leases.validate_scoped_lease(bg, l1["token"], target_project_id=pid_a, target_session_id=conv_a, now=t0 + 20)["ok"] is True
    assert session_leases.validate_scoped_lease(bg, l2["token"], target_project_id=pid_a, target_session_id=conv_a, now=t0 + 20)["ok"] is True
    assert session_leases.revoke_lease(bg, l1["lease"]["lease_id"], now=t0 + 22)["revoked"] is True
    assert session_leases.validate_scoped_lease(bg, l1["token"], target_project_id=pid_a, target_session_id=conv_a, now=t0 + 25)["code"] == "LEASE_REVOKED"
    assert session_leases.validate_scoped_lease(bg, l2["token"], target_project_id=pid_a, target_session_id=conv_a, now=t0 + 25)["ok"] is True
    l3 = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a, duration_hours=12, now=t0 + 30)
    assert l3["lease"]["expires_at"] == pytest.approx(t0 + 30 + 12 * 3600.0)
    # Sliding 1h revisit extends and caps at expires_at
    cur_t = t0 + 30
    while cur_t + 3500.0 < l3["lease"]["expires_at"]:
        cur_t += 3500.0
        step_res = session_leases.validate_scoped_lease(bg, l3["token"], target_project_id=pid_a, target_session_id=conv_a, now=cur_t)
        assert step_res["ok"] is True
    near_end = l3["lease"]["expires_at"] - 120.0
    refreshed = session_leases.validate_scoped_lease(bg, l3["token"], target_project_id=pid_a, target_session_id=conv_a, now=near_end)
    assert refreshed["ok"] is True and refreshed["lease"]["revisit_expires_at"] == pytest.approx(l3["lease"]["expires_at"])
    l4 = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a, duration_hours=4, now=t0 + 50000.0)
    assert session_leases.validate_scoped_lease(bg, l4["token"], target_project_id=pid_a, target_session_id=conv_a, now=t0 + 53601.0)["code"] == "LEASE_REVISIT_EXPIRED"

    # Legacy passphrase rejected + zero auto-minting + explicit read_handoff lease required
    assert json.loads(tools_session.list_saved_sessions(spoken_passphrase=_PHRASE))["status"] == "LEASE_REQUIRED"
    assert json.loads(handoff.send_handoff_and_resume(
        research_markdown="Legacy phrase rejected", session_identifier=conv_a,
        workspace_path=str(env["ws_a"]), resume_headless=False, spoken_passphrase=_PHRASE,
    ))["status"] == "LEASE_REQUIRED"

    ro_lease = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a, duration_hours=4, scope="read_only")
    assert json.loads(handoff.send_handoff_and_resume(
        research_markdown="Read-only lease denied", session_identifier=conv_a,
        workspace_path=str(env["ws_a"]), resume_headless=False, lease_token=ro_lease["token"],
    ))["status"] == "LEASE_SCOPE_DENIED"

    rh_lease = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a, duration_hours=8, scope="read_handoff")
    tok_a, lid_a = rh_lease["token"], rh_lease["lease"]["lease_id"]
    bad_ho = json.loads(handoff.send_handoff_and_resume(
        research_markdown="Verify bad lease hours", session_identifier=conv_a,
        workspace_path=str(env["ws_a"]), resume_headless=False, lease_token=tok_a, lease_hours=6,
    ))
    assert bad_ho["status"] == "INVALID_LEASE_DURATION"

    good_ho = json.loads(handoff.send_handoff_and_resume(
        research_markdown="Stage lease handoff", session_identifier=conv_a,
        workspace_path=str(env["ws_a"]), resume_headless=False, lease_token=tok_a, lease_hours=8,
    ))
    assert good_ho["ok"] is True and "scoped_lease" not in good_ho

    cfg.SESSION_STATE["unlocked_at"] = 0.0
    cfg.SESSION_STATE["selected_session"] = conv_b
    assert json.loads(tools_session.load_session_into_gemini(conv_a, spoken_passphrase=tok_a))["conversation_id"] == conv_a
    assert cfg.SESSION_STATE["unlocked_at"] == 0.0 and cfg.SESSION_STATE["selected_session"] == conv_b
    assert json.loads(tools_workspace.ask_workspace_readonly("check readme", file_subpath="README.md", session_identifier=conv_a, workspace=str(env["ws_a"]), spoken_passphrase=tok_a))["ok"] is True
    assert "README.md" in (json.loads(tools_workspace.inspect_git_diff(session_identifier=conv_a, workspace_override=str(env["ws_a"]), spoken_passphrase=tok_a)).get("status_short") or "")
    assert json.loads(tools_media.inspect_visual_artifacts(targets="#01", session_identifier=conv_a, workspace=str(env["ws_a"]), spoken_passphrase=tok_a)[0].text)["ok"] is True

    before = next(l for l in session_leases.list_active_leases(bg) if l["lease_id"] == lid_a)
    session_mismatches = [
        tools_session.load_session_into_gemini(conv_b, lease_token=tok_a),
        tools_session.load_session_into_gemini("ALL", lease_token=tok_a),
        tools_workspace.ask_workspace_readonly("x", session_identifier=conv_b, lease_token=tok_a),
        tools_workspace.ask_workspace_readonly("x", session_identifier=conv_a, workspace=str(env["ws_b"]), lease_token=tok_a),
        tools_workspace.inspect_git_diff(session_identifier=conv_a, workspace_override="ALL", lease_token=tok_a),
        tools_media.inspect_visual_artifacts(targets="#01", session_identifier=conv_b, lease_token=tok_a)[0].text,
    ]
    for raw in session_mismatches:
        assert json.loads(raw)["status"] == "LEASE_SCOPE_MISMATCH"
    after = next(l for l in session_leases.list_active_leases(bg) if l["lease_id"] == lid_a)
    assert after["last_seen_at"] == before["last_seen_at"] and after["revisit_expires_at"] == before["revisit_expires_at"]

    cross_project_mismatches = [
        tools_ops.get_session_tree(project_filter=env["pid_b"], lease_token=tok_a),
        tools_ops.manage_background_run(action="sessions", job_id=env["pid_b"], lease_token=tok_a),
        handoff.send_handoff_and_resume(research_markdown="x", project_name="Beta Platform", workspace_path=str(env["ws_b"]), lease_token=tok_a),
        tools_relay.list_relay_headers(caller_project="beta-platform", lease_token=tok_a),
        tools_relay.read_relay_messages(caller_project="beta-platform", ids=["r1"], lease_token=tok_a),
        tools_relay.post_relay_message(caller_project="beta-platform", summary="hi", lease_token=tok_a),
        tools_relay.mark_relay_status(caller_project="beta-platform", ids=["r1"], status="read", lease_token=tok_a),
    ]
    for raw in cross_project_mismatches:
        assert json.loads(raw)["status"] == "LEASE_SCOPE_MISMATCH"

    home_sessions = json.loads(tools_session.list_saved_sessions(lease_token=tok_a))
    assert home_sessions["ok"] is True and pid_a in json.dumps(home_sessions["available_projects"]) and env["pid_b"] not in json.dumps(home_sessions["available_projects"])
    assert conv_b not in {s.get("conversation_id") for s in home_sessions["sessions"]}
    assert json.loads(tools_relay.list_relay_headers(caller_project="alpha-core", lease_token=tok_a))["ok"] is True

    assert json.loads(tools_session.lock_bridge())["status"] == "LEASE_REQUIRED"
    passkey_store.issue_web_session(bg, headers=[(b"host", b"127.0.0.1:47200")])
    lb = json.loads(tools_session.lock_bridge(lease_token=tok_a))
    assert lb["ok"] is True and lb["locked"] is True and lb["scope"] == "chat_lease" and lb["revoked_lease_id"] == lid_a
    assert session_leases.validate_scoped_lease(bg, tok_a, target_project_id=pid_a, target_session_id=conv_a)["code"] == "LEASE_REVOKED"
    assert session_leases.validate_scoped_lease(bg, ro_lease["token"], target_project_id=pid_a, target_session_id=conv_a)["ok"] is True
    assert session_leases.lock_all_leases(bg)["ok"] is True and session_leases.list_active_leases(bg) == []
    budget_res = wire_schemas.check_mcp_schema_token_budgets()
    assert budget_res["ok"] is True, f"Schema budget violation: {budget_res['violations']}"


# --- 4. Frontend Deprecated Scale Exclusion & Passkeys UI ---


_VM_NODE_HELPER = """
const fs = require("fs"), vm = require("vm");
const noop = () => {};
function makeNode(id, tag = "div") {
  const attrs = {}, listeners = {}, cls = new Set(), children = [];
  let _tc = "";
  const node = {
    id, tagName: tag.toUpperCase(), className: "", value: "", innerHTML: "", disabled: false, open: false, dataset: {},
    children, style: { removeProperty: noop },
    get textContent() { return _tc; }, set textContent(v) { _tc = String(v ?? ""); if (!_tc) children.length = 0; },
    classList: {
      add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))),
      contains: (c) => cls.has(c),
    },
    append(...xs) { xs.forEach((x) => { if (x && typeof x === "object") { x.parentNode = node; children.push(x); } }); },
    appendChild(x) { this.append(x); return x; }, insertBefore(x) { this.append(x); return x; },
    setAttribute(k, v) { attrs[k] = String(v); }, getAttribute(k) { return k in attrs ? attrs[k] : null; }, removeAttribute(k) { delete attrs[k]; },
    addEventListener(t, fn) { (listeners[t] ||= []).push(fn); }, dispatchEvent(ev) { (listeners[ev?.type] || []).forEach((fn) => fn(ev)); },
    click() { (listeners.click || []).forEach((fn) => fn({ preventDefault: noop, stopPropagation: noop, target: node })); },
    querySelectorAll(sel) {
      const out = [];
      const walk = (n) => (n.children || []).forEach((c) => {
        if ((sel === "button" && c.tagName === "BUTTON") || (sel.startsWith(".") && String(c.className || "").includes(sel.slice(1)))) out.push(c);
        walk(c);
      });
      walk(node); return out;
    },
    querySelector: () => null, closest: () => null, contains: () => false, focus: noop, showModal() { this.open = true; }, close() { this.open = false; },
  };
  return node;
}
function makeBaseCtx(extra) {
  const store = new Map();
  const ctx = Object.assign({
    window: null, location: { search: "", pathname: "/web/v9/", hostname: "127.0.0.1", hash: "" },
    localStorage: { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) },
    sessionStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    HTMLDialogElement: { prototype: {} }, navigator: {}, addEventListener: noop,
    URLSearchParams, Intl, Headers, btoa: (s) => Buffer.from(s, "binary").toString("base64"), atob: (s) => Buffer.from(s, "base64").toString("binary"),
    Uint8Array, ArrayBuffer, Math, Number, String, Array, Object, Set, Map, Date, JSON, console,
    CustomEvent: function(t, o) { this.type = t; this.detail = o?.detail; },
    requestAnimationFrame: (fn) => fn(), setTimeout, clearTimeout, matchMedia: () => ({ matches: false }), getComputedStyle: () => ({ getPropertyValue: () => "" }),
  }, extra || {});
  ctx.window = ctx; ctx.globalThis = ctx; vm.createContext(ctx);
  return ctx;
}
"""


def test_v48b1_deprecated_scale_exclusion_and_passkeys_ui(tmp_path: Path) -> None:
    qtd_script = _VM_NODE_HELPER + f"""
const elems = {{ v9ModelTableBody: makeNode("v9ModelTableBody", "tbody"), v9ModelPlotSub: makeNode("v9ModelPlotSub"), v9ModelTableLegend: makeNode("v9ModelTableLegend") }};
const thead = Object.assign(makeNode("thead", "thead"), {{ rows: [{{ cells: [makeNode("c0"), makeNode("c1")] }}] }});
const table = Object.assign(makeNode("table", "table"), {{ tHead: thead }});
elems.v9ModelTableBody.closest = (s) => (s === "table" ? table : null);
const ctx = makeBaseCtx({{ document: {{ documentElement: makeNode("html"), getElementById: (id) => elems[id] || null, querySelector: () => null, querySelectorAll: () => [], addEventListener: noop }} }});
for (const f of {json.dumps([str(WEB_DIR / "demo_snapshot.js"), *(str(V9_DIR / p) for p in ("v9_state.js", "v9_demo_quota.js", "v9_demo_recent.js", "v9_demo_adapter.js", "v9_table_sort.js", "v9_caliper_bars.js", "v9_spark_bars.js", "v9_opposing_caliper.js", "v9_workload_tables.js"))])}) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
ctx.AgyV9.state.demoMode = true;
const liveB = ctx.AgyV9.DemoAdapter.getDemoStatsBundle("quarter", "to_date", 0, "");
liveB.period = Object.assign({{ timeframe: "quarter", horizon_mode: "to_date", offset: 0, label: "This Quarter (QTD)" }}, liveB.period || {{}});
ctx.AgyV9.state.bundle = liveB; ctx.AgyV9.WorkloadTables.renderModelSection(liveB);
const liveHead = thead.innerHTML, liveHtml = elems.v9ModelTableBody.innerHTML;

const synthB = {{
  live: true,
  period: {{ timeframe: "quarter", horizon_mode: "to_date", offset: 0, label: "This Quarter (QTD)" }},
  model_usage_vs_target: [
    {{ model_key: "hydrogen", label: "Gemini 4 Hydrogen", pool: "Google", pool_key: "google", actual_calls: 380, actual_pct: 3.8, target_pct: 40, est_cost_usd: 3.8, rate_label: "$1.50/$7.50" }},
    {{ model_key: "carbon", label: "Gemini 4 Carbon", pool: "Google", pool_key: "google", actual_calls: 350, actual_pct: 3.5, target_pct: 30, est_cost_usd: 14.0, rate_label: "$4/$20" }},
    {{ model_key: "neon", label: "Gemini 4 Neon", pool: "Google", pool_key: "google", actual_calls: 200, actual_pct: 2.0, target_pct: 20, est_cost_usd: 3.0, rate_label: "$3/$15" }},
    {{ model_key: "argon", label: "Gemini 4 Argon", pool: "Google", pool_key: "google", actual_calls: 6000, actual_pct: 60.0, target_pct: 0, est_cost_usd: 60.0, is_deprecated: true }},
    {{ model_key: "flash_3_8", label: "Gemini 3.8 Flash", pool: "Google", pool_key: "google", actual_calls: 2500, actual_pct: 25.0, target_pct: 0, est_cost_usd: 5.0, is_deprecated: true }},
    {{ model_key: "gpt_oss_120b", label: "GPT-OSS 120B", pool: "Partner", pool_key: "claude", actual_calls: 570, actual_pct: 5.7, target_pct: 0, est_cost_usd: 2.0, is_deprecated: true }},
  ],
}};
ctx.AgyV9.state.showDeprecatedModels = false;
ctx.AgyV9.state.bundle = synthB; ctx.AgyV9.WorkloadTables.renderModelSection(synthB);
const collapsedHead = thead.innerHTML, collapsedHtml = elems.v9ModelTableBody.innerHTML;
ctx.AgyV9.state.showDeprecatedModels = true; ctx.AgyV9.WorkloadTables.renderModelSection(synthB);
const expandedHtml = elems.v9ModelTableBody.innerHTML;
console.log(JSON.stringify({{ liveHead, liveHtml, collapsedHead, collapsedHtml, expandedHead: thead.innerHTML, expandedHtml }}));
"""
    qtd_out = _run_node_cjs(tmp_path, "v48b1_qtd_scale.cjs", qtd_script)
    assert "Tok / Step" in qtd_out["liveHead"] and 'data-solo-key="hydrogen"' in qtd_out["liveHtml"] and "v9-spk-track" in qtd_out["liveHtml"]
    assert "Tok / Step" in qtd_out["collapsedHead"] and "0–50%" not in qtd_out["collapsedHead"]
    assert 'data-solo-key="hydrogen"' in qtd_out["collapsedHtml"] and "v9-spk-track" in qtd_out["collapsedHtml"] and ">3.8%<" in qtd_out["collapsedHtml"]
    assert "Deprecated (3)" in qtd_out["collapsedHtml"] and ">90.7%<" in qtd_out["collapsedHtml"] and 'data-solo-key="argon"' not in qtd_out["collapsedHtml"]
    assert "Tok / Step" in qtd_out["expandedHead"] and "0–50%" not in qtd_out["expandedHead"] and 'data-solo-key="argon"' in qtd_out["expandedHtml"] and ">60.0%<" in qtd_out["expandedHtml"]

    pk_script = _VM_NODE_HELPER + f"""
const byId = {{}};
const regNode = (n) => {{ if (!n || typeof n !== "object" || n.nodeType === 3) return n; if (n.id) byId[n.id] = n; const origApp = n.append.bind(n); n.append = (...xs) => {{ xs.forEach((x) => x && typeof x === "object" && regNode(x)); return origApp(...xs); }}; return n; }};
["v9AuthOverlay", "v9AppShell", "v9AuthErr", "v9AuthStatus", "v9SettingsDialog", "v9SettingsBtn", "v9PassInput", "v9UnlockSubmitBtn", "v9PreviewDemoBtn", "v9LockBtn", "v9TabPools", "v9TabHandoffs", "v9TabRelays", "v9PoolsView", "v9DocsView", "v9HandoffsView", "v9RelaysView", "v9RelaysHost", "v9BadgeHandoffs", "v9BadgeRelays", "v9BadgeDocs", "v9DocsHomeRollup", "v9DocsSessionCtrl", "v9DocsSessionSelect"].forEach((id) => regNode(makeNode(id)));
const analyticsTab = regNode(makeNode("v9TabAnalytics", "button")); analyticsTab.textContent = "Analytics";
const docsTab = regNode(makeNode("v9TabDocs", "button")); docsTab.textContent = "Docs & Captures";
const settingsBody = makeNode("v9SettingsBody"); settingsBody.className = "v9-settings-body"; byId.v9SettingsDialog.append(settingsBody);
const fetchCalls = [], unknownCalls = [], getCalls = [];
let nextVerifyStatus = 200, passkeysList = [{{ id: "pk_cred_one_1234", label: "Pixel Fold", transports: ["internal"], created_at: "2026-12-01T00:00:00Z" }}], leasesList = [{{ lease_id: "lease-1111", project_name: "AGY Nexus", session_id: "11111111-aaaa", duration_hours: 8, token_prefix: "nxl_abc...", remaining_revisit_s: 3500, remaining_max_s: 28000 }}];
const ctx = makeBaseCtx({{
  location: {{ search: "", pathname: "/web/v9/", hostname: "forged-window-host.invalid", hash: "" }},
  document: {{ readyState: "complete", documentElement: makeNode("html"), getElementById: (id) => byId[id] || null, querySelector: (s) => (s.includes(".v9-settings-body") ? settingsBody : null), querySelectorAll: () => [], createElement: (tag) => regNode(makeNode("", tag)), createTextNode: (t) => ({{ nodeType: 3, textContent: String(t ?? "") }}), addEventListener: noop }},
  PublicKeyCredential: {{ signalUnknownCredential: async (a) => unknownCalls.push(a), signalAllAcceptedCredentials: async () => {{}} }},
  navigator: {{
    credentials: {{
      get: async (opts) => {{ getCalls.push(opts.publicKey); return {{ id: "pk_cred_one_1234", rawId: new Uint8Array([1,2,3,4]), type: "public-key", response: {{ clientDataJSON: new Uint8Array([123,125]), authenticatorData: new Uint8Array([1,2]), signature: new Uint8Array([3,4]), userHandle: null }} }}; }},
      create: async () => ({{ id: "pk_cred_two_5678", rawId: new Uint8Array([5,6,7,8]), type: "public-key", response: {{ clientDataJSON: new Uint8Array([123,125]), attestationObject: new Uint8Array([9,10]), getTransports: () => ["internal"] }} }}),
    }},
  }},
  fetch: async (url, init) => {{
    fetchCalls.push({{ url, method: (init && init.method) || "GET" }});
    if (url.endsWith("/web/api/auth/status")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, authenticated: false, passkeys_registered: true }}) }};
    if (url.endsWith("/login/options")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, challenge_id: "ch1", rp_id: "agy.example.com", options: {{ challenge: "Y2hhbGxlbmdl", rpId: "agy.example.com", allowCredentials: [] }} }}) }};
    if (url.endsWith("/login/verify")) return {{ ok: nextVerifyStatus < 400, status: nextVerifyStatus, json: async () => (nextVerifyStatus === 404 ? {{ ok: false, code: "CREDENTIAL_NOT_FOUND", error: "Gone" }} : {{ ok: true, authenticated: true, auth_method: "passkey_session" }}) }};
    if (url.endsWith("/web/api/auth/passkeys")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, rp_id: "agy.example.com", user_id: "dXNlcl8xMjM0", passkeys: passkeysList }}) }};
    if (url.endsWith("/web/api/leases")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, leases: leasesList }}) }};
    if (url.endsWith("/register/options")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, challenge_id: "r1", rp_id: "agy.example.com", options: {{ challenge: "Y2hhbGxlbmdl", rp: {{ id: "agy.example.com" }}, user: {{ id: "dXNlcl8xMjM0" }}, excludeCredentials: [] }} }}) }};
    if (url.endsWith("/register/verify")) {{ passkeysList.push({{ id: "pk_cred_two_5678", label: "New Key", transports: ["internal"] }}); return {{ ok: true, status: 200, json: async () => ({{ ok: true, user_id: "dXNlcl8xMjM0" }}) }}; }}
    if (url.includes("/passkeys/") && url.endsWith("/revoke")) {{ passkeysList = passkeysList.filter((p) => !url.includes(p.id)); return {{ ok: true, status: 200, json: async () => ({{ ok: true, rp_id: "agy.example.com", user_id: "dXNlcl8xMjM0" }}) }}; }}
    if (url.includes("/leases/") && url.endsWith("/revoke")) {{ leasesList = []; return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }}; }}
    if (url.endsWith("/web/api/leases/lock-all")) {{ leasesList = []; return {{ ok: true, status: 200, json: async () => ({{ ok: true, locked: true }}) }}; }}
    if (url.includes("/web/api/workspace-notes")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, locked: true, counts: {{ unread_count: 0 }} }}) }};
    return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
  }},
}});
for (const f of {json.dumps([str(V9_DIR / p) for p in ("v9_state.js", "v9_analytics_state.js", "v9_workspaces_state.js")])}) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
Object.assign(ctx.AgyV9, {{
  Analytics: {{ renderAnalytics: noop, resetHydration: noop }}, Heatmap: {{ renderHeatmap: noop, reset: noop }},
  Charts: {{ renderAllCharts: noop, disposeAll: noop, syncChartsOnLayout: noop }},
  Hierarchy: {{ wireRailEvents: noop, renderHierarchy: noop, syncRailLayout: noop, reset: noop }},
  Workspace: {{ resetSensitiveState: noop, updateSignals: noop }},
  LiveQuota: {{ dispose: noop }}, DemoQuota: {{ resetLimits: noop }}, Lightbox: {{ reset: noop }}, Gallery: {{ reset: noop }},
  DemoAdapter: {{ getDemoStatsBundle: () => ({{ kpis: {{}}, period: {{}} }}), isPresetAvailable: () => true, getDemoBounds: () => ({{ canPrev: false, canNext: false }}) }},
  showToast: noop,
}});
for (const f of {json.dumps([str(V9_DIR / p) for p in ("v9_lease_ui.js", "v9_passkeys.js", "v9_settings.js", "v9_workspace_notes.js", "v9_app.js")])}) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
(async () => {{
  await ctx.AgyV9.Passkeys.probeAuthStatus();
  const btnVisibleAfterProbe = !byId.v9PasskeyUnlockBtn.classList.contains("hidden");
  nextVerifyStatus = 404; await ctx.AgyV9.Passkeys.loginWithPasskey(); nextVerifyStatus = 200;
  const loginRes = await ctx.AgyV9.Passkeys.loginWithPasskey({{ onAuthenticated: async () => ({{ ok: true }}) }});
  ctx.AgyV9.state.demoMode = true; ctx.AgyV9.state.sessionUnlocked = false;
  await ctx.AgyV9.Passkeys.syncSettingsSection();
  const hiddenInDemo = byId.v9SettingsPasskeysMount ? byId.v9SettingsPasskeysMount.classList.contains("hidden") : true;
  ctx.AgyV9.state.demoMode = false; ctx.AgyV9.state.sessionUnlocked = true;
  ctx.AgyV9.Settings.openDialog(); await ctx.AgyV9.Passkeys.syncSettingsSection();
  const shownUnlocked = !byId.v9SettingsPasskeysMount.classList.contains("hidden");
  const initialPkCount = byId.v9PasskeysList.children.length, initialLeaseCount = byId.v9LeasesList.children.length;
  await ctx.AgyV9.Passkeys.registerPasskey("Backup Key");
  const afterRegCount = byId.v9PasskeysList.children.length;
  byId.v9PasskeysList.children[0].querySelectorAll("button").find((b) => b.textContent === "Revoke").click();
  byId.v9PasskeysList.children[0].querySelectorAll("button").find((b) => b.textContent === "Confirm Revoke").click();
  await new Promise((r) => setTimeout(r, 20));
  const afterRevPkCount = byId.v9PasskeysList.children.length;
  byId.v9LeasesList.children[0].querySelectorAll("button").find((b) => b.textContent === "Revoke").click();
  await new Promise((r) => setTimeout(r, 20));
  const afterRevLeaseItems = byId.v9LeasesList.querySelectorAll(".v9-lease-item").length;
  const leaseEmptyMsg = byId.v9LeasesList.children[0]?.textContent || "";
  await ctx.AgyV9.Passkeys.lockAllLeases();
  console.log(JSON.stringify({{
    btnVisibleAfterProbe, rpIdsUsed: getCalls.map((g) => g.rpId), unknownCalls, loginOk: loginRes.ok,
    hiddenInDemo, shownUnlocked, initialPkCount, initialLeaseCount, afterRegCount, afterRevPkCount, afterRevLeaseItems, leaseEmptyMsg,
    lockedAfterKill: !ctx.AgyV9.state.sessionUnlocked, analyticsTabText: byId.v9TabAnalytics.textContent, docsTabText: byId.v9TabDocs.textContent,
    lockAllPosted: fetchCalls.some((c) => c.url.endsWith("/web/api/leases/lock-all") && c.method === "POST"),
  }}));
}})();
"""
    pk_out = _run_node_cjs(tmp_path, "v48b1_passkeys_ui.cjs", pk_script)
    assert pk_out["btnVisibleAfterProbe"] is True and pk_out["loginOk"] is True
    assert pk_out["rpIdsUsed"] == ["agy.example.com", "agy.example.com"]
    assert pk_out["unknownCalls"] == [{"rpId": "agy.example.com", "credentialId": "pk_cred_one_1234"}]
    assert pk_out["hiddenInDemo"] is True and pk_out["shownUnlocked"] is True
    assert pk_out["initialPkCount"] == 1 and pk_out["initialLeaseCount"] == 1
    assert pk_out["afterRegCount"] == 2 and pk_out["afterRevPkCount"] == 1
    assert pk_out["afterRevLeaseItems"] == 0 and "No active scoped leases" in pk_out["leaseEmptyMsg"]
    assert pk_out["lockedAfterKill"] is True and pk_out["lockAllPosted"] is True and pk_out["analyticsTabText"] == "Analytics" and pk_out["docsTabText"] == "Docs & Captures"


# --- 5. P0/P1 Regression & Security Hardening ---


def test_v48b1_scoped_lease_confinement_and_zero_state_mutation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_isolated_env(tmp_path, monkeypatch)
    bg, brain, ws_a, ws_b, conv_a, conv_b, pid_a = env["bg"], env["brain"], env["ws_a"], env["ws_b"], env["conv_a"], env["conv_b"], env["pid_a"]
    umbrella_dir = ws_a.parent
    (ws_a / "escape_link").symlink_to(ws_b / "README.md")
    conv_u = "33333333-3333-4333-8333-333333333333"
    (brain / conv_u).mkdir(parents=True, exist_ok=True)
    (brain / conv_u / "task.md").write_text("# Unmapped\n", encoding="utf-8")
    with sqlite3.connect(str(cfg.AGY_DB_FILE)) as con:
        con.execute("INSERT INTO conversation_summaries VALUES (?, ?, '', 'IDLE', 1, '2026-12-02T12:00:00Z', 0, 0, '[]')", (conv_u, "Unmapped"))
        con.commit()

    tok_a = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a, duration_hours=8)["token"]
    cfg.SESSION_STATE.update({"unlocked_at": 0.0, "selected_session": conv_b, "selected_workspace": str(ws_b), "auto_resolved_calls": 3, "session_index_map": {"1": conv_b}})
    snap = lambda: (cfg.SESSION_STATE["selected_session"], cfg.SESSION_STATE["selected_workspace"], cfg.SESSION_STATE["auto_resolved_calls"], dict(cfg.SESSION_STATE["session_index_map"]))
    before_state, before_lease = snap(), session_leases.list_active_leases(bg)[0]

    bad_subs = ("../../secret.txt", "escape_link", f"brain:{conv_b}/task.md", "telemetry:stats", "skill:foo", "agent:bar", "rule:baz", "global:x", "polyglot:handoffs:all", f"[{ws_b.name}] README.md")
    for sub in bad_subs:
        assert json.loads(tools_workspace.ask_workspace_readonly("q", file_subpath=sub, session_identifier=conv_a, workspace=str(ws_a), spoken_passphrase=tok_a))["status"] == "LEASE_SCOPE_MISMATCH"
    assert json.loads(tools_workspace.ask_workspace_readonly("q", file_subpath="README.md", session_identifier=conv_a, workspace=str(umbrella_dir), spoken_passphrase=tok_a))["status"] == "LEASE_SCOPE_MISMATCH"
    for inc in ("../../secret.txt", "telemetry:stats"):
        assert json.loads(tools_session.load_session_into_gemini(conv_a, spoken_passphrase=tok_a, include_files=inc))["status"] == "LEASE_SCOPE_MISMATCH"
    assert json.loads(tools_workspace.inspect_git_diff(session_identifier=conv_a, workspace_override=str(umbrella_dir), spoken_passphrase=tok_a))["status"] == "LEASE_SCOPE_MISMATCH"

    after_deny = session_leases.list_active_leases(bg)[0]
    assert after_deny["last_seen_at"] == before_lease["last_seen_at"] and after_deny["revisit_expires_at"] == before_lease["revisit_expires_at"]
    assert snap() == before_state

    ok_u, err_u, _ = session_leases.authorize_scoped_session_access(tok_a, conv_id=conv_u, workspace_hint=str(ws_a))
    assert ok_u is False and json.loads(err_u or "{}")["status"] == "LEASE_PROJECT_UNRESOLVED"
    assert json.loads(tools_workspace.ask_workspace_readonly("q", session_identifier=conv_u, workspace=str(ws_a), spoken_passphrase=tok_a))["status"] == "LEASE_PROJECT_UNRESOLVED"
    assert snap() == before_state

    assert json.loads(tools_session.load_session_into_gemini(conv_a[:8], spoken_passphrase=tok_a))["conversation_id"] == conv_a
    assert json.loads(tools_workspace.ask_workspace_readonly("check readme", file_subpath="README.md", session_identifier=conv_a[:8], workspace=str(ws_a), spoken_passphrase=tok_a))["ok"] is True
    praxis_map_res = json.loads(tools_workspace.ask_workspace_readonly("map home", file_subpath="praxis:map", session_identifier=conv_a, workspace=str(ws_a), lease_token=tok_a))
    assert praxis_map_res["ok"] is True and praxis_map_res["file_details"]["mode"] == "virtual_praxis"
    assert json.loads(tools_workspace.ask_workspace_readonly("map poly", file_subpath="polyglot:map", session_identifier=conv_a, workspace=str(ws_a), lease_token=tok_a))["ok"] is True
    assert json.loads(tools_media.inspect_visual_artifacts(targets="#01", session_identifier=conv_a[:8], workspace=str(ws_a), spoken_passphrase=tok_a)[0].text)["ok"] is True
    assert snap() == before_state and cfg.SESSION_STATE["unlocked_at"] == 0.0


_HARDENING_JS_FILES = [
    str(V9_DIR / p) for p in ("v9_state.js", "v9_analytics_state.js", "v9_workspaces_state.js", "v9_cockpit_nav.js", "v9_lease_ui.js", "v9_passkeys.js", "v9_settings.js", "v9_workspace_notes.js", "v9_workspace.js", "v9_analytics.js", "v9_app.js")
]

_HARDENING_JS_BODY = _VM_NODE_HELPER + f"""
const byId = {{}};
const regNode = (n) => {{
  if (!n || typeof n !== "object" || n.nodeType === 3) return n;
  n.scrollIntoView = noop;
  n.getBoundingClientRect = () => (n.id === "v9HealthCard" ? {{ top: 2000, bottom: 2400, height: 400, left: 0, right: 300 }} : {{ top: 0, bottom: 100, height: 100, left: 0, right: 300 }});
  const origSetAttr = n.setAttribute;
  n.setAttribute = (k, v) => {{ origSetAttr(k, v); if (k === "id") {{ n.id = String(v); byId[n.id] = n; }} if (k === "value") n.value = String(v); }};
  if (n.id) byId[n.id] = n;
  const origApp = n.append.bind(n);
  n.append = (...xs) => {{ xs.forEach((x) => x && typeof x === "object" && regNode(x)); return origApp(...xs); }};
  return n;
}};
["v9AuthOverlay","v9AppShell","v9AuthErr","v9AuthStatus","v9SettingsDialog","v9SettingsBtn","v9PassInput","v9UnlockSubmitBtn","v9PreviewDemoBtn","v9LockBtn","v9PasskeyUnlockBtn","v9PasskeyUnlockRow","v9TabPools","v9TabAnalytics","v9TabHandoffs","v9TabRelays","v9TabDocs","v9PoolsView","v9AnalyticsView","v9HandoffsView","v9RelaysView","v9DocsView","v9RelaysHost","v9BadgeHandoffs","v9BadgeRelays","v9BadgeDocs","v9DocsHomeRollup","v9DocsSessionCtrl","v9DocsSessionSelect","v9DocsScopeSub","v9DocsSubbar","v9WsWorkbench","v9WsSplit","v9WsTitle","v9WsShortId","v9DocTabs","v9DocContent","v9HealthCard","v9HealthBody","v9HealthSummary","v9HealthDrawerTitle","v9KpiGrid","v9PeriodTriggerLabel","v9PeriodPickerBtn"].forEach((id) => regNode(makeNode(id, id === "v9DocsSessionSelect" ? "select" : "div")));
Object.defineProperty(byId.v9DocsSessionSelect, "options", {{ get() {{ return this.children; }} }});
const settingsBody = makeNode("v9SettingsBody"); settingsBody.className = "v9-settings-body"; byId.v9SettingsDialog.append(settingsBody);
const fetchCalls = [], unknownCalls = [], getCalls = [], ioObs = [];
class FakeIO {{ constructor(cb) {{ this.cb = cb; this.targets = []; ioObs.push(this); }} observe(t) {{ this.targets.push(t); }} unobserve() {{}} disconnect() {{}} }}
let nextRegStatus = 200, deferPk = false, resolveDeferPk = null, pkList = [{{ id: "pk_1", label: "Key One", transports: ["internal"] }}];
const ctx = makeBaseCtx({{
  innerWidth: 1280, innerHeight: 900, scrollTo: noop, print: noop, IntersectionObserver: FakeIO,
  document: {{ readyState: "complete", activeElement: null, documentElement: makeNode("html"), getElementById: (id) => byId[id] || null, querySelector: (s) => (s.includes(".v9-settings-body") ? settingsBody : null), querySelectorAll: () => [], createElement: (tag) => regNode(makeNode("", tag)), createTextNode: (t) => ({{ nodeType: 3, textContent: String(t ?? "") }}), addEventListener: noop }},
  PublicKeyCredential: {{ signalUnknownCredential: async (a) => unknownCalls.push(a), signalAllAcceptedCredentials: async () => {{}} }},
  navigator: {{ credentials: {{
    get: async () => {{ getCalls.push(1); return {{ id: "pk_1", rawId: new Uint8Array([1,2]), type: "public-key", response: {{ clientDataJSON: new Uint8Array([123,125]), authenticatorData: new Uint8Array([1]), signature: new Uint8Array([2]), userHandle: null }} }}; }},
    create: async () => ({{ id: "pk_dup", rawId: new Uint8Array([3,4]), type: "public-key", response: {{ clientDataJSON: new Uint8Array([123,125]), attestationObject: new Uint8Array([5]), getTransports: () => ["internal"] }} }}),
  }} }},
  fetch: async (url, init) => {{
    const hdrs = {{}}; if (init?.headers?.forEach) init.headers.forEach((v, k) => {{ hdrs[k.toLowerCase()] = v; }});
    fetchCalls.push({{ url, method: (init && init.method) || "GET", body: init?.body || "", hdrs }});
    if (url.endsWith("/web/api/auth/status")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, authenticated: false, passkeys_registered: true }}) }};
    if (url.endsWith("/login/options")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, challenge_id: "c1", rp_id: "127.0.0.1", options: {{ challenge: "Y2hhbGxlbmdl", rpId: "127.0.0.1", allowCredentials: [] }} }}) }};
    if (url.endsWith("/login/verify")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, authenticated: true, auth_method: "passkey_session" }}) }};
    if (url.endsWith("/register/options")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, challenge_id: "r1", rp_id: "127.0.0.1", options: {{ challenge: "Y2hhbGxlbmdl", rp: {{ id: "127.0.0.1" }}, user: {{ id: "dXNlcl8x" }}, excludeCredentials: [] }} }}) }};
    if (url.endsWith("/register/verify")) return nextRegStatus === 409 ? {{ ok: false, status: 409, json: async () => ({{ ok: false, code: "DUPLICATE_CREDENTIAL", error: "Duplicate" }}) }} : {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
    if (url.endsWith("/web/api/auth/passkeys")) return deferPk ? new Promise((r) => {{ resolveDeferPk = (list) => r({{ ok: true, rp_id: "127.0.0.1", user_id: "dXNlcl8x", passkeys: list }}); }}) : {{ ok: true, status: 200, json: async () => ({{ ok: true, rp_id: "127.0.0.1", user_id: "dXNlcl8x", passkeys: pkList }}) }};
    if (url.endsWith("/web/api/leases")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, leases: [] }}) }};
    if (url.includes("/web/api/workspace/tree")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, projects: [{{ project_id: "p1", sessions: [{{ conversation_id: "11111111", last_updated_ts: 100 }}] }}] }}) }};
    if (url.includes("/web/api/sessions/11111111/bucket")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, conversation_id: "11111111", title: "Alpha", project_id: "p1", project_name: "Alpha", artifacts: [] }}) }};
    if (url.includes("/web/api/workspace-notes")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, locked: false, counts: {{ unread_count: 5, active_30d_count: 7 }}, project_statuses: [], messages: [{{ id: "n1", scope: "gemini", is_gemini_request: true, my_status: "unseen", summary: "Review passkeys", what_and_why: "Check auth", sender_project_id: "p1", target_tags: ["@gemini"] }}], handoff_tickets: [{{ id: "t1", status: "STAGED", title: "Handoff 1", project_id: "p1" }}] }}) }};
    if (url.includes("/web/api/stats")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, period: {{}}, kpis: {{}}, code_health: {{ modular_hygiene: {{}} }}, routing_telemetry: {{ active_slots: 2, pinned_calls: 1, auto_resolved_calls: 0 }} }}) }};
    return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
  }},
}});
for (const f of {json.dumps(_HARDENING_JS_FILES[:3])}) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
Object.assign(ctx.AgyV9, {{
  Charts: {{ renderAllCharts: noop, disposeAll: noop, syncChartsOnLayout: noop }}, Heatmap: {{ renderHeatmap: noop, reset: noop }},
  Hierarchy: {{ wireRailEvents: noop, renderHierarchy: noop, syncRailLayout: noop, reset: noop }}, LiveQuota: {{ dispose: noop }}, DemoQuota: {{ resetLimits: noop }},
  Lightbox: {{ openSingle: noop, reset: noop }}, Gallery: {{ renderBucketGallery: noop, reset: noop }}, Markdown: {{ renderDocument: noop }},
  QuotaCards: {{ renderFourTileSummaryStrip: noop }}, WorkloadTables: {{ renderModelSection: noop, renderSubagentSection: noop }},
  ProjectView: {{ renderProjectsOrSessionsCard: noop }}, CatalogBanner: {{ render: noop, bindEvents: noop, refreshStatusOnce: noop, reset: noop }},
  QuotaCaret: {{ bindCaretToggle: noop, clearCache: noop }}, ErrorsCard: {{ render: noop }},
  showToast: noop,
}});
for (const f of {json.dumps(_HARDENING_JS_FILES[3:])}) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
(async () => {{
  const V9 = ctx.AgyV9, st = V9.state;
  await V9.Passkeys.probeAuthStatus();
  byId.v9PasskeyUnlockBtn.click(); await new Promise((r) => setTimeout(r, 20));
  const getOnceCount = getCalls.length;
  st.demoMode = true; st.sessionUnlocked = false; st.passphrase = "";
  const stCallsBeforeDemo = fetchCalls.filter((c) => c.url.endsWith("/web/api/auth/status")).length;
  await V9.Passkeys.probeAuthStatus();
  const demoPreserved = st.demoMode === true && byId.v9PasskeyUnlockBtn.classList.contains("hidden") && fetchCalls.filter((c) => c.url.endsWith("/web/api/auth/status")).length === stCallsBeforeDemo;
  st.demoMode = false; st.sessionUnlocked = true; st.passphrase = "";
  const liveAuthTrue = V9.isLiveAuthenticated() === true;
  nextRegStatus = 409; await V9.Passkeys.registerPasskey("Dup"); nextRegStatus = 200;
  const dupNoUnknown = unknownCalls.length === 0;
  await V9.Passkeys.syncSettingsSection();
  byId.v9PasskeysList.children[0].querySelectorAll("button").find((b) => b.textContent === "Revoke").click();
  const sawConfirm = byId.v9PasskeysList.children[0].querySelectorAll("button").some((b) => b.textContent === "Confirm Revoke");
  V9.Passkeys.resetPendingConfirm();
  const clearedConfirm = !byId.v9PasskeysList.children[0].querySelectorAll("button").some((b) => b.textContent === "Confirm Revoke");
  deferPk = true; const pStale = V9.Passkeys.syncSettingsSection();
  deferPk = false; pkList = [{{ id: "pk_fresh", label: "Fresh Key", transports: ["internal"] }}];
  await V9.Passkeys.syncSettingsSection();
  resolveDeferPk([{{ id: "pk_stale", label: "Stale Key", transports: ["internal"] }}]); await pStale;
  const staleIgnored = byId.v9PasskeysList.children[0]?.children[0]?.children[0]?.textContent === "Fresh Key";
  st.soloProject = "p1";
  await V9.Workspace.initWorkspace(true);
  const wsScopedOk = st.bucket?.conversation_id === "11111111" && !byId.v9DocsSessionCtrl.classList.contains("hidden") && byId.v9DocsSessionSelect.value === "11111111" && fetchCalls.some((c) => c.url.includes("/web/api/workspace/tree") && !c.hdrs["x-nexus-passphrase"]);
  st.soloProject = "";
  await V9.Workspace.initWorkspace(false);
  const wsOk = wsScopedOk && !byId.v9DocsHomeRollup.classList.contains("hidden") && byId.v9DocsHomeRollup.children.length > 0;
  await V9.WorkspaceNotes.loadAndRender(byId.v9RelaysHost);
  V9.CockpitNav?.syncChrome?.();
  const notesOk = st.notesData?.counts?.unread_count === 5 && V9.WorkspaceNotes.countSignals(st.notesData, st.wsTree).unreadCount === 1 && byId.v9BadgeRelays.textContent === "5" && !byId.v9BadgeRelays.classList.contains("hidden") && byId.v9BadgeHandoffs.textContent === "1" && !byId.v9BadgeHandoffs.classList.contains("hidden") && fetchCalls.some((c) => c.url.includes("/web/api/workspace-notes") && c.url.includes("unread_only=0") && !c.hdrs["x-nexus-passphrase"]);
  V9.Analytics.renderAnalytics({{ period: {{}}, kpis: {{}}, code_health: {{ modular_hygiene: {{}} }}, routing_telemetry: {{ active_slots: 2, pinned_calls: 1, auto_resolved_calls: 0 }} }}, noop, {{}});
  ioObs.forEach((io) => io.cb(io.targets.map((target) => ({{ target, isIntersecting: true, intersectionRatio: 1 }}))));
  const analyticsOk = byId.v9HealthBody.innerHTML.includes("Pinned Slots: 2");
  byId.v9LockBtn.click(); await new Promise((r) => setTimeout(r, 20));
  const logoutPosted = fetchCalls.some((c) => c.url.endsWith("/web/api/auth/logout") && c.method === "POST") && !st.sessionUnlocked;
  console.log(JSON.stringify({{ getOnceCount, demoPreserved, liveAuthTrue, dupNoUnknown, sawConfirm, clearedConfirm, staleIgnored, wsOk, notesOk, analyticsOk, logoutPosted }}));
}})();
"""


def test_v48b1_passkey_hardening_and_live_auth_js_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_isolated_env(tmp_path, monkeypatch)
    bg, conv_a, pid_a = env["bg"], env["conv_a"], env["pid_a"]
    local_hdrs = [(b"host", b"127.0.0.1:47200"), (b"origin", b"http://127.0.0.1:47200")]

    rp_untrusted = passkey_store.resolve_rp_and_origins([(b"host", b"127.0.0.1:47200"), (b"x-forwarded-host", b"evil.example"), (b"x-forwarded-proto", b"https")], scope={"client": ("198.51.100.10", 1234)})
    assert rp_untrusted["rp_id"] == "127.0.0.1" and rp_untrusted["is_https"] is False
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.0.0.0/8")
    rp_trusted = passkey_store.resolve_rp_and_origins([(b"x-forwarded-host", b"agy.example.com"), (b"x-forwarded-proto", b"https")], scope={"client": ("10.2.3.4", 1234)})
    assert rp_trusted["rp_id"] == "agy.example.com" and rp_trusted["is_https"] is True and rp_trusted["primary_origin"] == "https://agy.example.com"
    monkeypatch.setenv("AGY_WEBAUTHN_ORIGINS", "https://agy.example.com")
    rp_prec = passkey_store.resolve_rp_and_origins([(b"x-forwarded-host", b"agy.example.com"), (b"x-forwarded-proto", b"http")], scope={"client": ("10.2.3.4", 1234)})
    assert rp_prec["is_https"] is True and rp_prec["primary_origin"] == "https://agy.example.com"
    monkeypatch.delenv("AGY_WEBAUTHN_ORIGINS", raising=False)
    monkeypatch.delenv("AGY_TRUSTED_PROXIES", raising=False)

    reg = passkey_auth.begin_registration(bg, local_hdrs, label="Hardening Key")
    priv, cid, rc = _make_p256_attestation("127.0.0.1", "http://127.0.0.1:47200", reg["options"]["challenge"])
    passkey_auth.complete_registration(bg, challenge_id=reg["challenge_id"], credential=rc)
    opt = json.loads(_run_web_req("/web/api/auth/passkey/login/options", method="POST", headers=local_hdrs)[3])
    asrt = _make_p256_assertion(priv, cid, "127.0.0.1", "http://127.0.0.1:47200", opt["options"]["challenge"], 1)
    cookie_hdr = [(b"cookie", _run_web_req("/web/api/auth/passkey/login/verify", method="POST", headers=local_hdrs, body=json.dumps({"challenge_id": opt["challenge_id"], "credential": asrt}).encode("utf-8"))[2]["set-cookie"].split(";", 1)[0].encode("utf-8")), *local_hdrs]

    assert _run_web_req("/web/api/leases", method="POST", headers=cookie_hdr, body=json.dumps({"project_id": pid_a, "session_id": conv_a, "revisit_seconds": {}}).encode("utf-8"))[1] == 400
    assert _run_web_req("/web/api/leases/lock-all", method="POST", headers=[*cookie_hdr, (b"sec-fetch-site", b"cross-site")])[1] == 403

    (tmp_path / "ext_pk.json").write_text(json.dumps({"user_id": "ext", "credentials": [{"id": "ext1"}]}), encoding="utf-8")
    (bg / "passkeys.json").unlink()
    (bg / "passkeys.json").symlink_to(tmp_path / "ext_pk.json")
    assert passkey_store.get_passkey_summary(bg)["has_passkeys"] is False
    with pytest.raises(passkey_store.PasskeyAuthError) as sym_err:
        passkey_auth.begin_registration(bg, local_hdrs)
    assert sym_err.value.status == 500 and sym_err.value.code == "STORE_SYMLINK_REJECTED"

    js_out = _run_node_cjs(tmp_path, "v48b1_hardening_guards.cjs", _HARDENING_JS_BODY)
    assert js_out == {
        "getOnceCount": 1, "demoPreserved": True, "liveAuthTrue": True, "dupNoUnknown": True,
        "sawConfirm": True, "clearedConfirm": True, "staleIgnored": True,
        "wsOk": True, "notesOk": True, "analyticsOk": True, "logoutPosted": True,
    }


_COLD_RELOAD_JS_FILES = [str(V9_DIR / p) for p in ("v9_state.js", "v9_analytics_state.js", "v9_workspaces_state.js", "v9_passkeys.js", "v9_app.js")]
_COLD_RELOAD_JS_BODY = _VM_NODE_HELPER + f"""
const byId = {{}};
const regNode = (n) => {{ if (!n || typeof n !== "object" || n.nodeType === 3) return n; n.scrollIntoView = noop; if (n.id) byId[n.id] = n; const origApp = n.append.bind(n); n.append = (...xs) => {{ xs.forEach((x) => x && typeof x === "object" && regNode(x)); return origApp(...xs); }}; return n; }};
["v9AuthOverlay","v9AppShell","v9PoolsView","v9AnalyticsView","v9HandoffsView","v9RelaysView","v9DocsView","v9AuthErr","v9AuthStatus","v9SettingsDialog","v9SettingsBtn","v9PassInput","v9UnlockSubmitBtn","v9PreviewDemoBtn","v9LockBtn","v9PasskeyUnlockBtn","v9PasskeyUnlockRow","v9TabPools","v9TabAnalytics","v9TabHandoffs","v9TabRelays","v9TabDocs","v9RelaysHost","v9BadgeRelays","v9BadgeDocs","v9DocsHomeRollup","v9DocsSessionCtrl","v9DocsSessionSelect","v9HealthCard","v9HealthBody","v9HealthSummary","v9HealthDrawerTitle","v9KpiGrid","v9PeriodTriggerLabel","v9PeriodPickerBtn"].forEach((id) => regNode(makeNode(id)));
byId.v9AppShell.classList.add("hidden"); byId.v9AnalyticsView.classList.add("hidden");
const fetchCalls = [];
const ctx = makeBaseCtx({{
  innerWidth: 1280, innerHeight: 900, scrollTo: noop, print: noop,
  document: {{ readyState: "complete", activeElement: null, documentElement: makeNode("html"), getElementById: (id) => byId[id] || null, querySelector: () => null, querySelectorAll: () => [], createElement: (tag) => regNode(makeNode("", tag)), createTextNode: (t) => ({{ nodeType: 3, textContent: String(t ?? "") }}), addEventListener: noop }},
  fetch: async (url, init) => {{
    fetchCalls.push({{ url, method: (init && init.method) || "GET" }});
    if (url.endsWith("/web/api/auth/status")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, authenticated: true, auth_method: "passkey_session", passkeys_registered: true }}) }};
    if (url.includes("/web/api/boot") || url.includes("/web/api/stats")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, period: {{}}, kpis: {{}}, code_health: {{ modular_hygiene: {{}} }} }}) }};
    if (url.includes("/web/api/workspace-notes")) return {{ ok: true, status: 200, json: async () => ({{ ok: true, locked: false, counts: {{ unread_count: 0 }}, messages: [] }}) }};
    return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
  }},
}});
for (const f of {json.dumps(_COLD_RELOAD_JS_FILES[:3])}) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
Object.assign(ctx.AgyV9, {{
  Charts: {{ renderAllCharts: noop, disposeAll: noop, syncChartsOnLayout: noop }}, Heatmap: {{ renderHeatmap: noop, reset: noop }},
  Hierarchy: {{ wireRailEvents: noop, renderHierarchy: noop, syncRailLayout: noop, reset: noop }}, LiveQuota: {{ dispose: noop }}, DemoQuota: {{ resetLimits: noop }},
  Lightbox: {{ openSingle: noop, reset: noop }}, Gallery: {{ renderBucketGallery: noop, reset: noop }}, Markdown: {{ renderDocument: noop }},
  QuotaCards: {{ renderFourTileSummaryStrip: noop }}, WorkloadTables: {{ renderModelSection: noop, renderSubagentSection: noop }},
  ProjectView: {{ renderProjectsOrSessionsCard: noop }}, CatalogBanner: {{ render: noop, bindEvents: noop, refreshStatusOnce: noop, reset: noop }},
  QuotaCaret: {{ bindCaretToggle: noop, clearCache: noop }}, ErrorsCard: {{ render: noop }},
  Analytics: {{ renderAnalytics: noop }}, Workspace: {{ initWorkspace: async () => {{}}, updateSignals: noop }}, WorkspaceNotes: {{ loadAndRender: async () => ({{ ok: true, counts: {{ unread_count: 0 }} }}), reset: noop }},
  showToast: noop,
}});
for (const f of {json.dumps(_COLD_RELOAD_JS_FILES[3:])}) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);
(async () => {{
  await new Promise((r) => setTimeout(r, 40));
  const st = ctx.AgyV9.state;
  console.log(JSON.stringify({{
    sessionUnlocked: st.sessionUnlocked === true,
    shellVisible: !byId.v9AppShell.classList.contains("hidden"),
    analyticsVisible: !byId.v9AnalyticsView.classList.contains("hidden"),
    statsOrBootCalled: fetchCalls.some((c) => c.url.includes("/web/api/boot") || c.url.includes("/web/api/stats")),
  }}));
}})();
"""


def test_v48b1_p1_remediation_contracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _setup_isolated_env(tmp_path, monkeypatch)
    bg, conv_a, pid_a = env["bg"], env["conv_a"], env["pid_a"]
    local_hdrs = [(b"host", b"127.0.0.1:47200"), (b"origin", b"http://127.0.0.1:47200")]

    # 1. Cold reload Passkey cookie hydration (Node VM)
    cold = _run_node_cjs(tmp_path, "v48b1_cold_reload.cjs", _COLD_RELOAD_JS_BODY)
    assert cold == {"sessionUnlocked": True, "shellVisible": True, "analyticsVisible": True, "statsOrBootCalled": True}

    # 2. inspect_visual_artifacts deferred TTL refresh on miss
    t0 = 1_800_000_000.0
    monkeypatch.setattr(session_leases.time, "time", lambda: t0)
    tok_a = session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a, project_name="Alpha")["token"]
    before_l = session_leases.list_active_leases(bg)[0]
    monkeypatch.setattr(session_leases.time, "time", lambda: t0 + 12.0)
    miss_res = json.loads(tools_media.inspect_visual_artifacts(targets="__missing__", session_identifier=conv_a, spoken_passphrase=tok_a)[0].text)
    assert miss_res["ok"] is False
    after_l = session_leases.list_active_leases(bg)[0]
    assert after_l["last_seen_at"] == before_l["last_seen_at"] and after_l["revisit_expires_at"] == before_l["revisit_expires_at"]

    # 3. revoke_passkey session invalidation + 5. Cookie CSRF across secondary mutating POST routes
    reg = passkey_auth.begin_registration(bg, local_hdrs, label="Revoke Check")
    priv, cid, rc = _make_p256_attestation("127.0.0.1", "http://127.0.0.1:47200", reg["options"]["challenge"])
    passkey_auth.complete_registration(bg, challenge_id=reg["challenge_id"], credential=rc)
    opt = json.loads(_run_web_req("/web/api/auth/passkey/login/options", method="POST", headers=local_hdrs)[3])
    asrt = _make_p256_assertion(priv, cid, "127.0.0.1", "http://127.0.0.1:47200", opt["options"]["challenge"], 1)
    cookie_val = _run_web_req("/web/api/auth/passkey/login/verify", method="POST", headers=local_hdrs, body=json.dumps({"challenge_id": opt["challenge_id"], "credential": asrt}).encode("utf-8"))[2]["set-cookie"].split(";", 1)[0].encode("utf-8")
    cookie_hdr = [(b"cookie", cookie_val), *local_hdrs]
    assert (web_auth_routes.authorize_web_request(cookie_hdr, bg_dir=bg) or {}).get("method") == "passkey_session"

    csrf_hdrs = [*cookie_hdr, (b"sec-fetch-site", b"cross-site")]
    for route in ("/web/api/budget", f"/web/api/sessions/{conv_a}/upload", f"/web/api/sessions/{conv_a}/download-zip", "/web/api/catalog/accept", "/web/api/release/metadata"):
        assert _run_web_req(route, method="POST", headers=csrf_hdrs, body=b"{}")[1] == 403, f"Expected 403 CSRF rejection on {route}"
    assert _run_web_req("/web/api/budget", method="POST", headers=[*cookie_hdr, (b"sec-fetch-site", b"same-origin")], body=b"{}")[1] != 403

    rev = passkey_auth.revoke_passkey(bg, cid)
    assert rev["revoked_sessions_count"] >= 1 and web_auth_routes.authorize_web_request(cookie_hdr, bg_dir=bg) is None

    monkeypatch.setattr(cfg, "PATH_SECRET", "")
    sess_file = bg / "web_sessions.json"
    sess_doc = json.loads(sess_file.read_text(encoding="utf-8"))
    sess_doc["hmac_key"] = "not-hex!"
    sess_file.write_text(json.dumps(sess_doc), encoding="utf-8")
    recovered_key = passkey_store._resolve_hmac_key(json.loads(sess_file.read_text(encoding="utf-8")))
    assert len(recovered_key) == 32

    # 4. Lease store symlink rejection (STORE_SYMLINK_REJECTED)
    outside = tmp_path / "outside_lease.json"
    outside.write_text("{}", encoding="utf-8")
    for fname in ("session_leases.json", "session_leases.lock"):
        target = bg / fname
        target.unlink(missing_ok=True)
        target.symlink_to(outside)
        for fn in (
            lambda: session_leases.list_active_leases(bg),
            lambda: session_leases.issue_session_lease(bg, project_id=pid_a, session_id=conv_a),
            lambda: session_leases.lock_all_leases(bg),
        ):
            with pytest.raises(session_leases.LeaseStoreError) as sym_err:
                fn()
            assert sym_err.value.code == "STORE_SYMLINK_REJECTED"
        if fname == "session_leases.json":
            sess_ok = [(b"cookie", f"{passkey_store.SESSION_COOKIE_NAME}={passkey_auth.issue_web_session(bg)['cookie_value']}".encode("utf-8")), *local_hdrs]
            _, st_code, _, body = _run_web_req("/web/api/leases", method="POST", headers=sess_ok, body=json.dumps({"project_id": pid_a, "session_id": conv_a}).encode("utf-8"))
            assert st_code == 500 and json.loads(body)["code"] == "STORE_SYMLINK_REJECTED"
        target.unlink()

