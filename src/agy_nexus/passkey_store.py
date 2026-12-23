#!/usr/bin/env python3
"""agy_nexus.passkey_store — Atomic Passkey/Challenge/Session Storage & RP/Origin Validation."""
from __future__ import annotations

from contextlib import contextmanager, suppress
import errno, hashlib, hmac, ipaddress, json, os, re, secrets, shutil, tempfile, time, urllib.parse
from pathlib import Path
from typing import Any, Iterator, Mapping

from webauthn.helpers import bytes_to_base64url

from agy_nexus import config as cfg, recovery_auth
from agy_nexus.file_lock import LOCK_EX, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.hygiene import scrub_nxl_tokens

RP_NAME, USER_NAME, USER_DISPLAY_NAME = "AGY-Nexus Overwatch", "nexus-operator", "Nexus Operator"
CHALLENGE_TTL_SECONDS, MAX_PENDING_CHALLENGES, MAX_ACTIVE_SESSIONS = 60.0, 64, 64
DEFAULT_SESSION_TTL_SECONDS = int(os.getenv("AGY_WEBAUTHN_SESSION_TTL", "43200"))
SESSION_COOKIE_NAME = "agy_overwatch_session"

_HOST_PORT_RE = re.compile(r"^([a-zA-Z0-9.-]{1,253})(?::(\d{1,5}))?$")
_HOSTNAME_RE = re.compile(r"^([a-zA-Z0-9.-]{1,253})$")
_TOKEN_PART_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")


class PasskeyAuthError(ValueError):
    """Structured WebAuthn / passkey session error with HTTP status and machine code."""

    def __init__(self, message: str, *, status: int = 400, code: str = "PASSKEY_ERROR") -> None:
        super().__init__(message)
        self.status, self.code, self.message = int(status), code, message


def _default_passkeys_doc() -> dict[str, Any]:
    return {"version": 1, "user_id": "", "user_name": USER_NAME, "user_display_name": USER_DISPLAY_NAME, "credentials": []}

def _default_sessions_doc() -> dict[str, Any]:
    return {"version": 1, "hmac_key": "", "revoked_before": 0.0, "sessions": {}}

def _resolve_bg_dir(bg_dir: Path | str | None = None) -> Path:
    root = (Path(bg_dir) if bg_dir is not None else Path(cfg.AGY_BG_DIR)).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    with suppress(OSError):
        os.chmod(root, 0o700)
    return root

def _write_mode_600(path: Path, text: str) -> None:
    """Atomically write UTF-8 text via mkstemp, fchmod 0600, fsync, and os.replace."""
    if path.is_symlink():
        raise PasskeyAuthError(f"Refusing to write symlinked store file: {path.name}", status=500, code="STORE_SYMLINK_REJECTED")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path, closed = Path(tmp_name), False
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            closed = True
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if not closed:
            with suppress(OSError):
                os.close(fd)
        with suppress(OSError):
            tmp_path.unlink()
        raise

def _read_json_unlocked(path: Path, default_factory: Any, *, backup_corrupt: bool = False) -> dict[str, Any]:
    doc = default_factory()
    if path.is_symlink() or not path.is_file():
        return doc
    try:
        loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(loaded, dict):
            doc.update(loaded)
    except Exception:
        if backup_corrupt and not path.is_symlink() and path.stat().st_size > 0:
            shutil.copy2(path, path.with_name(f"{path.stem}.corrupt.{int(time.time())}{path.suffix}"))
    return doc

@contextmanager
def _locked_json_doc(path: Path, default_factory: Any) -> Iterator[dict[str, Any]]:
    """Acquire exclusive flock on path.lock, load JSON doc, yield it, and atomically write 0600."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    if path.is_symlink() or lock_path.is_symlink():
        raise PasskeyAuthError(f"Refusing to access symlinked store file: {path.name}", status=500, code="STORE_SYMLINK_REJECTED")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    try:
        lock_fd = os.open(str(lock_path), flags, 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise PasskeyAuthError(f"Refusing to access symlinked store file: {path.name}", status=500, code="STORE_SYMLINK_REJECTED") from exc
        raise
    with os.fdopen(lock_fd, "a+", encoding="utf-8") as lf:
        flock(lf.fileno(), LOCK_EX)
        try:
            if path.is_symlink():
                raise PasskeyAuthError(f"Refusing to access symlinked store file: {path.name}", status=500, code="STORE_SYMLINK_REJECTED")
            doc = _read_json_unlocked(path, default_factory, backup_corrupt=True)
            yield doc
            _write_mode_600(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally:
            flock(lf.fileno(), LOCK_UN)

def _prune_ttl_map(doc: dict[str, Any], key: str, now: float, max_items: int, min_created: float = 0.0) -> dict[str, dict[str, Any]]:
    raw = doc.get(key)
    live = {k: v for k, v in (raw.items() if isinstance(raw, dict) else ()) if isinstance(v, dict) and float(v.get("expires_at") or 0.0) > now and float(v.get("created_at") or 0.0) > min_created}
    if len(live) > max_items:
        live = dict(sorted(live.items(), key=lambda kv: float(kv[1].get("created_at") or 0.0), reverse=True)[:max_items])
    doc[key] = live
    return live

def _sanitize_credential(c: Mapping[str, Any]) -> dict[str, Any]:
    return {"id": str(c.get("id") or ""), "sign_count": int(c.get("sign_count") or 0), "label": str(c.get("label") or ""), "aaguid": str(c.get("aaguid") or ""), "device_type": str(c.get("device_type") or ""), "backed_up": bool(c.get("backed_up", False)), "transports": list(c.get("transports") or []), "created_at": c.get("created_at"), "last_used_at": c.get("last_used_at")}

def _normalize_headers(headers: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw_k, raw_v in (headers.items() if isinstance(headers, Mapping) else (headers or ())):
        k = (raw_k.decode("latin-1", errors="ignore") if isinstance(raw_k, (bytes, bytearray)) else str(raw_k)).strip().lower()
        v = (raw_v.decode("latin-1", errors="ignore") if isinstance(raw_v, (bytes, bytearray)) else str(raw_v)).strip()
        if k and k not in out:
            out[k] = v
    return out

def _validate_hostname(raw: str, *, allow_port: bool = False) -> tuple[str, int | None] | None:
    cand = (raw or "").strip()
    if not cand or "@" in cand or "/" in cand or "\\" in cand or any(c.isspace() for c in cand):
        return None
    m = (_HOST_PORT_RE if allow_port else _HOSTNAME_RE).fullmatch(cand)
    if not m:
        return None
    host = m.group(1).lower()
    if host.startswith((".", "-")) or host.endswith((".", "-")) or ".." in host:
        return None
    port = int(m.group(2)) if (allow_port and m.group(2)) else None
    return (host, port) if (port is None or 1 <= port <= 65535) else None

def _sanitize_origin(raw: str, *, allow_path_strip: bool = False) -> tuple[str, str, int | None] | None:
    cand = (raw or "").strip()
    if not cand or "@" in cand or any(c.isspace() for c in cand):
        return None
    parsed = urllib.parse.urlparse(cand)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or parsed.username or parsed.password:
        return None
    if not allow_path_strip and (parsed.path not in ("", "/") or parsed.params or parsed.query or parsed.fragment or "?" in cand or "#" in cand):
        return None
    if (hp := _validate_hostname(parsed.netloc, allow_port=True)) is None:
        return None
    default_p = (scheme == "http" and hp[1] == 80) or (scheme == "https" and hp[1] == 443)
    return f"{scheme}://{hp[0] if (hp[1] is None or default_p) else f'{hp[0]}:{hp[1]}'}", hp[0], hp[1]

def _is_trusted_proxy(scope: Mapping[str, Any] | None) -> bool:
    if scope is None:
        return True
    client = scope.get("client") if isinstance(scope, Mapping) else None
    if not client:
        return False
    try:
        cip = str(client[0] or "").strip()
        addr = (recovery_auth.normalize_ip(cip) or ipaddress.ip_address(cip)) if cip else None
        return bool(addr and (addr.is_loopback or any(addr.version == net.version and addr in net for net in recovery_auth.parse_trusted_proxies())))
    except (ValueError, IndexError, TypeError):
        return False

def _collect_env_origins() -> tuple[str, list[tuple[str, str, int | None]], list[tuple[str, str, int | None]]]:
    explicit_rp = ""
    if raw_rp := os.getenv("AGY_WEBAUTHN_RP_ID", "").strip():
        if (hp := _validate_hostname(raw_rp, allow_port=False)) is None:
            raise PasskeyAuthError("Invalid AGY_WEBAUTHN_RP_ID configuration.", status=400, code="INVALID_RP_ID")
        explicit_rp = hp[0]
    explicit_origins: list[tuple[str, str, int | None]] = []
    for entry in os.getenv("AGY_WEBAUTHN_ORIGINS", "").split(","):
        if item := entry.strip():
            if (p := _sanitize_origin(item, allow_path_strip=False)) is None:
                raise PasskeyAuthError("Invalid AGY_WEBAUTHN_ORIGINS entry.", status=400, code="INVALID_ORIGIN")
            explicit_origins.append(p)
    fallback, seen = [], set()
    for k in ("AG_BRIDGE_OVERWATCH_URL", "AG_BRIDGE_PUBLIC_URL"):
        if (u := os.getenv(k, "").strip()) and (p := _sanitize_origin(u, allow_path_strip=True)) and p[0] not in seen:
            seen.add(p[0])
            fallback.append(p)
    domain, sub_hash = os.getenv("AG_BRIDGE_DOMAIN", "").strip(), os.getenv("SUBDOMAIN_HASH", "").strip()
    if domain and _validate_hostname(domain, allow_port=False):
        cand = f"https://ag-{sub_hash}.{domain}" if (sub_hash and _validate_hostname(f"ag-{sub_hash}.{domain}")) else f"https://{domain}"
        if (p := _sanitize_origin(cand)) and p[0] not in seen:
            fallback.append(p)
    return explicit_rp, explicit_origins, fallback

def resolve_rp_and_origins(headers: Any, scope: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Derive and validate WebAuthn rp_id, rp_name, expected_origins, is_https, and primary_origin."""
    hdrs, trusted = _normalize_headers(headers), _is_trusted_proxy(scope)
    explicit_rp, explicit_origins, env_origins = _collect_env_origins()
    xfh = hdrs.get("x-forwarded-host", "").split(",", 1)[0].strip() if trusted else ""
    req_hp: tuple[str, int | None] | None = None
    for label, cand in (("X-Forwarded-Host", xfh), ("Host", hdrs.get("host", "").strip())):
        if cand:
            if (req_hp := _validate_hostname(cand, allow_port=True)) is None:
                raise PasskeyAuthError(f"Invalid {label} header.", status=400, code="INVALID_HOST")
            break
    xfp = hdrs.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower() if trusted else ""
    sc_scheme = str((scope or {}).get("scheme") or "").strip().lower()
    known = explicit_origins or env_origins
    known_https_match = bool(req_hp and any(h == req_hp[0] and o.startswith("https://") for o, h, _ in known))
    if xfp == "https":
        proto = "https"
    elif xfp == "http":
        proto = "https" if known_https_match else "http"
    elif sc_scheme == "https":
        proto = "https"
    elif known_https_match:
        proto = "https"
    elif sc_scheme == "http":
        proto = "http"
    else:
        proto = "https" if (not req_hp and known and known[0][0].startswith("https://")) else "http"
    req_origin = _sanitize_origin(f"{proto}://{req_hp[0]}{f':{req_hp[1]}' if req_hp[1] else ''}")[0] if req_hp else ""  # type: ignore[index]
    rp_id = explicit_rp or (req_hp[0] if req_hp else (known[0][1] if known else "127.0.0.1"))
    matches_rp = lambda h: h == rp_id or h.endswith(f".{rp_id}")
    if explicit_origins:
        expected_origins = [o for o, h, _ in explicit_origins if matches_rp(h)]
        if not expected_origins:
            raise PasskeyAuthError("Configured origins do not match RP ID.", status=400, code="ORIGIN_MISMATCH")
        primary_origin = req_origin if req_origin in expected_origins else expected_origins[0]
    else:
        if req_origin and explicit_rp and req_hp and not matches_rp(req_hp[0]):
            raise PasskeyAuthError("Request host does not match configured RP ID.", status=403, code="ORIGIN_MISMATCH")
        cands = [req_origin] if req_origin else []
        for o, h, _ in env_origins:
            if (not req_origin or (matches_rp(h) and o.startswith(f"{proto}://"))) and o not in cands:
                cands.append(o)
        expected_origins = cands or [f"http://127.0.0.1:{cfg.BIND_PORT}"]
        primary_origin = expected_origins[0]
    if raw_oh := hdrs.get("origin", "").strip():
        if (parsed_oh := _sanitize_origin(raw_oh, allow_path_strip=False)) is None:
            raise PasskeyAuthError("Invalid Origin header.", status=400, code="INVALID_ORIGIN")
        if parsed_oh[0] not in expected_origins or not matches_rp(parsed_oh[1]):
            raise PasskeyAuthError("Origin header does not match expected RP origin.", status=403, code="ORIGIN_MISMATCH")
    return {"rp_id": rp_id, "rp_name": RP_NAME, "expected_origins": expected_origins, "is_https": primary_origin.startswith("https://"), "primary_origin": primary_origin}

def _store_challenge(root: Path, *, kind: str, challenge_bytes: bytes, rp_ctx: Mapping[str, Any], label: str = "") -> str:
    cid, now = secrets.token_urlsafe(24).rstrip("="), time.time()
    clean_lbl = re.sub(r"[\x00-\x1f\x7f]+", " ", str(label or "")).strip()[:80]
    with _locked_json_doc(root / "passkey_challenges.json", lambda: {"version": 1, "challenges": {}}) as doc:
        _prune_ttl_map(doc, "challenges", now, MAX_PENDING_CHALLENGES)[cid] = {"challenge": bytes_to_base64url(challenge_bytes).rstrip("="), "kind": kind, "rp_id": str(rp_ctx["rp_id"]), "expected_origins": list(rp_ctx["expected_origins"]), "is_https": bool(rp_ctx["is_https"]), "label": clean_lbl, "created_at": now, "expires_at": now + CHALLENGE_TTL_SECONDS}
    return cid

def _pop_challenge(root: Path, challenge_id: str, *, expected_kind: str) -> dict[str, Any]:
    if not (cid := str(challenge_id or "").strip()):
        raise PasskeyAuthError("Missing challenge_id.", status=400, code="CHALLENGE_EXPIRED")
    entry: dict[str, Any] | None = None
    with _locked_json_doc(root / "passkey_challenges.json", lambda: {"version": 1, "challenges": {}}) as doc:
        if isinstance(popped := _prune_ttl_map(doc, "challenges", time.time(), MAX_PENDING_CHALLENGES).pop(cid, None), dict):
            entry = popped
    if entry is None:
        raise PasskeyAuthError("Challenge not found or expired.", status=400, code="CHALLENGE_EXPIRED")
    if entry.get("kind") != expected_kind:
        raise PasskeyAuthError("Challenge kind mismatch.", status=400, code="CHALLENGE_KIND_MISMATCH")
    return entry

def get_passkey_summary(bg_dir: Path | str | None = None, *, include_user_id: bool = False) -> dict[str, Any]:
    """Return sanitized passkey registration summary without exposing public keys."""
    doc = _read_json_unlocked(_resolve_bg_dir(bg_dir) / "passkeys.json", _default_passkeys_doc)
    creds = [_sanitize_credential(c) for c in (doc.get("credentials") or []) if isinstance(c, Mapping)]
    out: dict[str, Any] = {"user_name": USER_NAME, "user_display_name": USER_DISPLAY_NAME, "registered_count": len(creds), "has_passkeys": bool(creds), "passkeys": creds}
    if include_user_id:
        out["user_id"] = str(doc.get("user_id") or "")
    return out

def _resolve_hmac_key(doc: dict[str, Any]) -> bytes:
    if secret := (cfg.PATH_SECRET or "").strip():
        return hmac.new(secret.encode("utf-8"), b"agy-overwatch-web-session-v1", hashlib.sha256).digest()
    fb = str(doc.get("hmac_key") or "").strip()
    raw_fallback: bytes | None = None
    if len(fb) >= 64:
        with suppress(TypeError, ValueError):
            raw_fallback = bytes.fromhex(fb)
    if raw_fallback is None or len(raw_fallback) < 32:
        fb = secrets.token_hex(32)
        doc["hmac_key"] = fb
        raw_fallback = bytes.fromhex(fb)
    return raw_fallback

def _format_session_cookie(value: str, *, max_age: int, is_https: bool) -> str:
    return "; ".join([f"{SESSION_COOKIE_NAME}={value}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={max(0, int(max_age))}", *(["Secure"] if is_https else [])])

def _parse_and_verify_token(token: str, key: bytes) -> tuple[str, float, float] | None:
    parts = (token or "").strip().split(".")
    if len(parts) != 5 or parts[0] != "v1" or not _TOKEN_PART_RE.fullmatch(parts[1]):
        return None
    try:
        iat_us, exp_us = int(parts[2]), int(parts[3])
    except ValueError:
        return None
    expected = bytes_to_base64url(hmac.new(key, f"v1.{parts[1]}.{iat_us}.{exp_us}".encode("ascii"), hashlib.sha256).digest()).rstrip("=")
    return (parts[1], iat_us / 1_000_000.0, exp_us / 1_000_000.0) if hmac.compare_digest(parts[4], expected) else None

def _extract_session_cookie(headers_or_cookie: Any) -> str:
    if isinstance(headers_or_cookie, str):
        raw = headers_or_cookie.strip()
        if raw.startswith("v1.") and ";" not in raw and "=" not in raw:
            return raw
        cookie_hdr = raw
    else:
        cookie_hdr = _normalize_headers(headers_or_cookie).get("cookie", "")
    for part in cookie_hdr.split(";"):
        if "=" in part and (kv := part.split("=", 1))[0].strip() == SESSION_COOKIE_NAME:
            return kv[1].strip().strip('"')
    return ""

def _split_bg_and_headers(arg1: Any, arg2: Any) -> tuple[Path | str | None, Any]:
    if arg2 is None and (isinstance(arg1, (dict, list, tuple)) or (isinstance(arg1, str) and (arg1.startswith("v1.") or f"{SESSION_COOKIE_NAME}=" in arg1))):
        return None, arg1
    return (arg2, arg1) if (isinstance(arg1, (dict, list, tuple)) and (isinstance(arg2, (Path, str)) or arg2 is None)) else (arg1, arg2)

def _resolve_session_is_https(headers: Any, scope: Mapping[str, Any] | None, *, is_https: bool | None, auth_method: str = "passkey", fallback_on_error: bool = False) -> bool:
    if is_https is not None or (headers is None and scope is None):
        return bool(is_https) if is_https is not None else False
    if auth_method == "recovery_password":
        rec = recovery_auth.resolve_recovery_origin_and_https(headers, scope=scope)
        if not rec.get("ok"):
            raise PasskeyAuthError(str(rec.get("error") or "Invalid Host header."), status=int(rec.get("status") or 400), code=str(rec.get("code") or "INVALID_HOST"))
        return bool(rec["is_https"])
    try:
        return bool(resolve_rp_and_origins(headers, scope=scope)["is_https"])
    except PasskeyAuthError:
        if fallback_on_error:
            return bool(recovery_auth.resolve_recovery_origin_and_https(headers, scope=scope)["is_https"])
        raise

def issue_web_session(bg_dir: Path | str | None = None, *, headers: Any = None, scope: Mapping[str, Any] | None = None, is_https: bool | None = None, credential_id: str = "", ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS) -> dict[str, Any]:
    """Issue a signed HttpOnly SameSite=Strict session cookie and persist the active session ID."""
    root, auth_method = _resolve_bg_dir(bg_dir), ("recovery_password" if str(credential_id or "") == "recovery_password" else "passkey")
    eff_https = _resolve_session_is_https(headers, scope, is_https=is_https, auth_method=auth_method)
    ttl_int, sid = max(60, int(ttl_seconds)), secrets.token_urlsafe(24).rstrip("=")
    with _locked_json_doc(root / "web_sessions.json", _default_sessions_doc) as doc:
        key, rb, now = _resolve_hmac_key(doc), float(doc.get("revoked_before") or 0.0), time.time()
        now = max(now, rb + 1e-5) if rb > 0 else now
        iat_us = int(round(now * 1_000_000))
        iat_ts, exp_ts = iat_us / 1_000_000.0, (iat_us / 1_000_000.0) + ttl_int
        exp_us = int(round(exp_ts * 1_000_000))
        _prune_ttl_map(doc, "sessions", iat_ts, MAX_ACTIVE_SESSIONS, rb)[sid] = {"created_at": iat_ts, "expires_at": exp_ts, "credential_id": str(credential_id or ""), "auth_method": auth_method}
    payload = f"v1.{sid}.{iat_us}.{exp_us}"
    token = f"{payload}.{bytes_to_base64url(hmac.new(key, payload.encode('ascii'), hashlib.sha256).digest()).rstrip('=')}"
    return {"ok": True, "session_id": sid, "cookie_name": SESSION_COOKIE_NAME, "cookie_value": token, "set_cookie": _format_session_cookie(token, max_age=ttl_int, is_https=eff_https), "is_https": eff_https, "auth_method": auth_method, "issued_at": iat_ts, "expires_at": exp_ts, "max_age": ttl_int}

def verify_web_session_cookie(bg_dir: Any = None, headers: Any = None) -> dict[str, Any] | None:
    """Verify signed session cookie against web_sessions.json, TTL, and revoked_before kill-switch."""
    eff_bg, eff_hdrs = _split_bg_and_headers(bg_dir, headers)
    token = _extract_session_cookie(eff_hdrs)
    if not token or not (sess_path := _resolve_bg_dir(eff_bg) / "web_sessions.json").is_file():
        return None
    doc = _read_json_unlocked(sess_path, _default_sessions_doc)
    if not (cfg.PATH_SECRET or "").strip() and len(str(doc.get("hmac_key") or "")) < 64:
        return None
    if not (parsed := _parse_and_verify_token(token, _resolve_hmac_key(doc))):
        return None
    sid, iat_ts, exp_ts = parsed
    now = time.time()
    if exp_ts <= now or iat_ts <= float(doc.get("revoked_before") or 0.0):
        return None
    sess = (doc.get("sessions") or {}).get(sid)
    if not isinstance(sess, Mapping) or float(sess.get("expires_at") or 0.0) <= now:
        return None
    cred_id = str(sess.get("credential_id") or "")
    auth_method = str(sess.get("auth_method") or ("recovery_password" if cred_id == "recovery_password" else "passkey"))
    return {"ok": True, "valid": True, "session_id": sid, "credential_id": cred_id, "auth_method": auth_method, "issued_at": iat_ts, "expires_at": exp_ts}

def revoke_web_session_from_headers(bg_dir: Any = None, headers: Any = None, *, is_https: bool | None = None, scope: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Revoke the session cookie present in request headers and return a clearing Set-Cookie header."""
    eff_bg, eff_hdrs = _split_bg_and_headers(bg_dir, headers)
    hdr_arg = eff_hdrs if isinstance(eff_hdrs, (Mapping, list, tuple)) else None
    eff_https = _resolve_session_is_https(hdr_arg, scope, is_https=is_https, fallback_on_error=True)
    clear_cookie = _format_session_cookie("", max_age=0, is_https=eff_https)
    if not (token := _extract_session_cookie(eff_hdrs)):
        return {"ok": True, "revoked": False, "session_id": "", "set_cookie": clear_cookie}
    revoked_sid = ""
    with _locked_json_doc(_resolve_bg_dir(eff_bg) / "web_sessions.json", _default_sessions_doc) as doc:
        if parsed := _parse_and_verify_token(token, _resolve_hmac_key(doc)):
            sessions = _prune_ttl_map(doc, "sessions", time.time(), MAX_ACTIVE_SESSIONS, float(doc.get("revoked_before") or 0.0))
            if parsed[0] in sessions:
                sessions.pop(parsed[0], None)
                revoked_sid = parsed[0]
    return {"ok": True, "revoked": bool(revoked_sid), "session_id": revoked_sid, "set_cookie": clear_cookie}

def revoke_all_web_sessions(bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Kill-switch: revoke all active web sessions and advance revoked_before timestamp."""
    with _locked_json_doc(_resolve_bg_dir(bg_dir) / "web_sessions.json", _default_sessions_doc) as doc:
        prev_count = len(doc.get("sessions") or {}) if isinstance(doc.get("sessions"), dict) else 0
        new_rb = max(time.time(), float(doc.get("revoked_before") or 0.0) + 1e-5)
        doc["revoked_before"], doc["sessions"] = new_rb, {}
    return {"ok": True, "revoked_count": prev_count, "revoked_before": new_rb}

def revoke_web_sessions_for_credential(bg_dir: Path | str | None, credential_id: str) -> dict[str, Any]:
    """Atomically remove all active web sessions matching credential_id under lock."""
    target = str(credential_id or "").strip()
    if not target:
        return {"ok": True, "revoked_count": 0}
    with _locked_json_doc(_resolve_bg_dir(bg_dir) / "web_sessions.json", _default_sessions_doc) as doc:
        sessions = _prune_ttl_map(doc, "sessions", time.time(), MAX_ACTIVE_SESSIONS, float(doc.get("revoked_before") or 0.0))
        to_remove = [sid for sid, meta in sessions.items() if isinstance(meta, Mapping) and str(meta.get("credential_id") or "") == target]
        for sid in to_remove:
            sessions.pop(sid, None)
    return {"ok": True, "revoked_count": len(to_remove)}

_CLASS_ATTR_RE = re.compile(r"""(?<=[\s"'/])(class\s*=\s*)(["'])(.*?)\2""", re.I | re.S)
_ARIA_HIDDEN_RE = re.compile(r"""\s*(?<![A-Za-z0-9_-])aria-hidden\s*=\s*(["']).*?\1""", re.I | re.S)

def has_registered_passkeys(bg_dir: Path | str | None = None) -> bool:
    """Return True if at least one passkey credential is registered, or False on missing/corrupt store."""
    with suppress(Exception):
        return bool(get_passkey_summary(bg_dir).get("has_passkeys"))
    return False

def _patch_html_elem_tag(html_text: str, elem_id: str, *, hide: bool, set_aria_hidden: bool = False, disable: bool = False) -> str:
    """Update `hidden` class (and optional `aria-hidden="true"`, `disabled`, `tabindex="-1"`) on elem_id."""
    tag_re = re.compile(rf"<[A-Za-z][A-Za-z0-9:-]*\b(?:[^<>\"']|\"[^\"]*\"|'[^']*')*(?<=[\s\"'/])id\s*=\s*([\"']){re.escape(elem_id)}\1(?:[^<>\"']|\"[^\"]*\"|'[^']*')*/?>", re.I)
    def _edit_tag(match: re.Match[str]) -> str:
        tag = match.group(0)
        if _CLASS_ATTR_RE.search(tag):
            def _update_cls(cm: re.Match[str]) -> str:
                tokens = [t for t in cm.group(3).split() if t and (hide or t != "hidden")]
                if hide and "hidden" not in tokens:
                    tokens.append("hidden")
                return f"{cm.group(1)}{cm.group(2)}{' '.join(tokens)}{cm.group(2)}"
            tag = _CLASS_ATTR_RE.sub(_update_cls, tag, count=1)
        elif hide:
            tag = re.sub(r"\s*/?>$", lambda end: f' class="hidden"{end.group(0)}', tag, count=1)
        if set_aria_hidden and hide:
            tag = _ARIA_HIDDEN_RE.sub(' aria-hidden="true"', tag, count=1) if _ARIA_HIDDEN_RE.search(tag) else re.sub(r"\s*/?>$", lambda end: f' aria-hidden="true"{end.group(0)}', tag, count=1)
        elif not hide:
            tag = _ARIA_HIDDEN_RE.sub("", tag, count=1)
        if disable:
            if not re.search(r"(?<![A-Za-z0-9_-])disabled(?=[\s=/>])", tag, re.I):
                tag = re.sub(r"\s*/?>$", lambda end: f" disabled{end.group(0)}", tag, count=1)
            tag = re.sub(r"\s*(?<![A-Za-z0-9_-])tabindex\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s/>]+)", ' tabindex="-1"', tag, count=1, flags=re.I) if re.search(r"(?<![A-Za-z0-9_-])tabindex\s*=", tag, re.I) else re.sub(r"\s*/?>$", lambda end: f' tabindex="-1"{end.group(0)}', tag, count=1)
        return tag
    return tag_re.sub(_edit_tag, html_text, count=1)

def _omit_password_login_html(html_text: str) -> str:
    """Strip recovery password UI/controls and rewrite auth description to Passkey-only wording."""
    desc = "Sign in with a Passkey to query live token metering, quotas, and workspace artifacts, or open offline demo preview."
    html_text = re.sub(r"<!--\s*AGY_RECOVERY_PASSWORD_START\s*-->.*?<!--\s*AGY_RECOVERY_PASSWORD_END\s*-->", "<!-- recovery password unavailable for client IP -->", html_text, flags=re.S)
    html_text = re.sub(r'(<p\b(?:[^<>"\']|"[^"]*"|\'[^\']*\')*(?<=[\s"\'/])class\s*=\s*(["\'])[^"\']*\bv9-auth-desc\b[^"\']*\2(?:[^<>"\']|"[^"]*"|\'[^\']*\')*>).*?(</p>)', lambda m: f"{m.group(1)}{desc}{m.group(3)}", html_text, flags=re.I | re.S)
    html_text = re.sub(r"(<!--\s*AGY_AUTH_DESC_START\s*-->)((?:(?!<p\b).)*?)(<!--\s*AGY_AUTH_DESC_END\s*-->)", lambda m: f"{m.group(1)}{desc}{m.group(3)}", html_text, flags=re.I | re.S)
    html_text = re.sub(r"<input\b(?:[^<>\"']|\"[^\"]*\"|'[^']*')*(?<=[\s\"'/])id\s*=\s*([\"'])v9PassInput\1(?:[^<>\"']|\"[^\"]*\"|'[^']*')*/?>", "", html_text, flags=re.I)
    for elem_id in ("v9PasswordUnlockRow", "v9UnlockBtn", "v9UnlockSubmitBtn"):
        html_text = _patch_html_elem_tag(html_text, elem_id, hide=True, set_aria_hidden=True, disable=True)
    return html_text

def apply_html_boot_gate(html_text: str, asset_tag: str, boot_auth: Mapping[str, Any] | None = None) -> str:
    """Inject asset tag meta and optional first-frame auth boot state and visibility classes into HTML."""
    meta_tag = f'<meta name="agy-asset-tag" content="{asset_tag}" />'
    if boot_auth is None:
        head_inject = f"  {meta_tag}\n</head>"
    else:
        unlocked, has_pk, pwd_allowed = bool(boot_auth.get("unlocked")), bool(boot_auth.get("has_passkeys")), bool(boot_auth.get("password_allowed", False))
        safe_boot = {
            "unlocked": unlocked, "session_unlocked": bool(boot_auth["session_unlocked"]) if "session_unlocked" in boot_auth else unlocked,
            "has_passkeys": has_pk, "passkey_enabled": bool(boot_auth["passkey_enabled"]) if "passkey_enabled" in boot_auth else has_pk,
            "cookie_valid": bool(boot_auth.get("cookie_valid")), "password_allowed": pwd_allowed,
            "passkey_count": int(boot_auth["passkey_count"]) if boot_auth.get("passkey_count") is not None else (1 if has_pk else 0),
        }
        if unlocked:
            for key, expected_type in (("pending_lease_requests", list), ("lease_defaults", dict)):
                if isinstance(val := boot_auth.get(key), expected_type):
                    safe_boot[key] = scrub_nxl_tokens(val)
            html_text = _patch_html_elem_tag(_patch_html_elem_tag(html_text, "v9AuthOverlay", hide=True, set_aria_hidden=True), "v9AppShell", hide=False)
        elif has_pk:
            html_text = _patch_html_elem_tag(_patch_html_elem_tag(html_text, "v9PasskeyUnlockRow", hide=False), "v9PasskeyUnlockBtn", hide=False)
        if not pwd_allowed:
            html_text = _omit_password_login_html(html_text)
            if not unlocked and not has_pk:
                html_text = _patch_html_elem_tag(html_text, "v9RecoveryUnavailableNote", hide=False)
        elif not unlocked:
            html_text = _patch_html_elem_tag(html_text, "v9PasswordUnlockRow", hide=False)
        boot_json = json.dumps(safe_boot, separators=(",", ":")).replace("</", "<\\/")
        head_inject = f"  {meta_tag}\n  <script>window.__AGY_BOOT_AUTH={boot_json};</script>\n</head>"
    return html_text.replace("</head>", head_inject, 1) if "</head>" in html_text else re.sub(r"</head>", lambda _: head_inject, html_text, count=1, flags=re.I)

def merge_vary_headers(hdrs: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    """Merge multiple Vary response headers into one deduplicated comma-separated header."""
    seen, vary_tokens, out, first_vary_idx = set(), [], [], None
    for k, v in hdrs:
        if k.lower() != b"vary":
            out.append((k, v))
            continue
        if first_vary_idx is None:
            first_vary_idx = len(out)
            out.append((b"vary", b""))
        for clean in (tok.strip() for tok in v.decode("latin-1", errors="ignore").split(",")):
            if clean and (low := clean.lower()) not in seen:
                seen.add(low)
                vary_tokens.append(clean)
    if first_vary_idx is not None:
        out[first_vary_idx] = (b"vary", ", ".join(vary_tokens).encode("latin-1"))
    return out
