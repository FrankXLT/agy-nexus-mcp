#!/usr/bin/env python3
"""agy_nexus.github_auth — GitHub OAuth Web Flow, Device Flow & PAT Token Custody."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext, suppress
import errno, hmac, html, inspect, json, os, re, secrets, shutil, sys, tempfile, time
import urllib.error, urllib.parse, urllib.request
from pathlib import Path
from typing import Any, Iterator, Mapping

from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.release_poller import GITHUB_OWNER_REPO, _NoRedirect, sanitize_release_text

OAUTH_SCOPE, OAUTH_STATE_TTL_SECONDS = "public_repo gist read:user", 600.0
_MAX_PENDING_STATES, _MAX_STORE_BYTES, _MAX_HTTP_BYTES = 64, 256_000, 256_000
_DEFAULT_DEVICE_URI = "https://github.com/login/device"
_TRUTHY = frozenset({"1", "true", "yes", "on"})
_GITHUB_LOGIN_RE = re.compile(r"^[A-Za-z0-9-]{1,39}$")
_AVATAR_HOST_RE = re.compile(r"^(?:avatars\d*\.githubusercontent\.com|github\.com)$", re.IGNORECASE)
_SCOPE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_:.-]{1,64}$")
_ALLOWED_GITHUB_HOSTS = frozenset({"github.com", "api.github.com"})
_STDLIB_URLOPEN = urllib.request.urlopen

__all__ = [
    "OAUTH_SCOPE", "OAUTH_STATE_TTL_SECONDS", "build_oauth_authorize_url", "connect_with_pat",
    "disconnect_github", "exchange_oauth_code_and_save", "get_github_auth_file",
    "get_github_auth_status", "get_github_config", "get_stored_access_token",
    "poll_device_flow", "render_oauth_callback_html", "start_device_flow", "verify_and_consume_oauth_state",
]

def get_github_config() -> dict[str, Any]:
    """Return GitHub OAuth, Device Flow, and repository configuration from environment."""
    return {
        "client_id": os.getenv("AGY_GITHUB_CLIENT_ID", "").strip(),
        "client_secret": os.getenv("AGY_GITHUB_CLIENT_SECRET", "").strip(),
        "redirect_url": os.getenv("AGY_GITHUB_OAUTH_REDIRECT_URL", "").strip(),
        "repo": os.getenv("AGY_GITHUB_REPO", "").strip() or GITHUB_OWNER_REPO,
        "demo_mode": os.getenv("AGY_GITHUB_DEMO_MODE", "").strip().lower() in _TRUTHY,
    }

def _resolve_bg_dir(bg_dir: Path | str | None = None) -> Path:
    if bg_dir is not None:
        return Path(bg_dir).expanduser()
    for env_key, is_bg in (("AGY_BG_DIR", True), ("AGY_NEXUS_DATA_DIR", False), ("AGY_DATA_DIR", False)):
        if raw := os.getenv(env_key, "").strip():
            base = Path(raw).expanduser()
            return base if is_bg else (base / "sidecar_data" / "ag-bridge-bg")
    if (cfg_mod := sys.modules.get("agy_nexus.config")) is not None and getattr(cfg_mod, "AGY_BG_DIR", None):
        if "HOME" not in os.environ or Path(cfg_mod.AGY_BG_DIR).is_relative_to(Path.home()):
            return Path(cfg_mod.AGY_BG_DIR).expanduser()
    return Path.home() / ".gemini" / "antigravity" / "sidecar_data" / "ag-bridge-bg"

def get_github_auth_file(auth_file: Path | str | None = None, *, bg_dir: Path | str | None = None) -> Path:
    """Resolve GitHub auth store path from AGY_GITHUB_AUTH_FILE or AGY_BG_DIR/github_auth.json."""
    if auth_file is not None:
        return Path(auth_file).expanduser()
    if env_file := os.getenv("AGY_GITHUB_AUTH_FILE", "").strip():
        return Path(env_file).expanduser()
    return _resolve_bg_dir(bg_dir) / "github_auth.json"

def _default_auth_doc() -> dict[str, Any]:
    return {"version": 1, "mode": "local", "access_token": "", "token_type": "", "scopes": [], "connected_at": None, "user": None, "pending_states": {}, "pending_device": None}

def _ensure_secure_dir(parent: Path) -> None:
    existed = parent.exists()
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not existed or str(parent) not in ("/tmp", "/var/tmp", "/"):
        with suppress(OSError):
            if parent.stat().st_uid == os.getuid(): os.chmod(parent, 0o700)

def _write_json_600(path: Path, doc: dict[str, Any]) -> None:
    if path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing symlinked store: {path.name}")
    _ensure_secure_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path, closed = Path(tmp_name), False
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            closed = True
            fh.write(json.dumps(doc, indent=2, ensure_ascii=False) + "\n"); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp_path, path); os.chmod(path, 0o600)
    except BaseException:
        if not closed:
            with suppress(OSError): os.close(fd)
        with suppress(OSError): tmp_path.unlink()
        raise

def _read_doc_unlocked(path: Path, *, backup_corrupt: bool = False) -> dict[str, Any]:
    doc = _default_auth_doc()
    if path.is_symlink() or not path.is_file(): return doc
    try:
        if path.stat().st_size <= _MAX_STORE_BYTES and isinstance(loaded := json.loads(path.read_text(encoding="utf-8", errors="replace")), dict):
            doc.update(loaded)
    except Exception:
        if backup_corrupt and not path.is_symlink():
            with suppress(OSError):
                if path.stat().st_size > 0: shutil.copy2(path, path.with_name(f"{path.stem}.corrupt.{int(time.time())}{path.suffix}"))
    if not isinstance(doc.get("pending_states"), dict): doc["pending_states"] = {}
    if not isinstance(doc.get("scopes"), list): doc["scopes"] = []
    return doc

@contextmanager
def _locked_auth_doc(path: Path, *, write: bool) -> Iterator[dict[str, Any]]:
    if not write and not path.exists() and not path.is_symlink():
        yield _default_auth_doc(); return
    _ensure_secure_dir(path.parent)
    lock_path = path.with_suffix(".lock")
    if path.is_symlink() or lock_path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing symlinked store: {path.name}")
    lock_fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(lock_fd, "a+", encoding="utf-8") as lf:
        with suppress(OSError): safe_fchmod_600(lf.fileno())
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            if path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing symlinked store: {path.name}")
            doc = _read_doc_unlocked(path, backup_corrupt=write)
            yield doc
            if write: _write_json_600(path, doc)
        finally:
            flock(lf.fileno(), LOCK_UN)

def _normalize_origin(raw: Any, *, allow_empty: bool = True) -> str:
    text = str(raw or "").strip()
    if not text:
        if allow_empty: return ""
        raise ValueError("Missing OAuth origin.")
    if any(ch.isspace() or ord(ch) < 32 for ch in text):
        raise ValueError("Invalid OAuth origin.")
    p = urllib.parse.urlsplit(text)
    if p.scheme.lower() not in ("http", "https") or not p.netloc or "@" in p.netloc or p.path not in ("", "/") or p.query or p.fragment:
        raise ValueError("Invalid OAuth origin.")
    return f"{p.scheme.lower()}://{p.netloc}"

def _sanitize_github_url(raw: Any, *, avatar: bool = False) -> str:
    url = str(raw or "").strip()
    if not url or len(url) > 512 or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return ""
    p = urllib.parse.urlsplit(url)
    host = p.netloc.lower()
    if p.scheme.lower() != "https" or not host or "@" in host:
        return ""
    return url if (_AVATAR_HOST_RE.fullmatch(host) if avatar else host in ("github.com", "www.github.com")) else ""

def _parse_scopes(raw: Any) -> list[str]:
    items = raw if isinstance(raw, (list, tuple)) else re.split(r"[\s,]+", str(raw or ""))
    out: list[str] = []
    for item in items:
        if (tok := str(item or "").strip()) and _SCOPE_TOKEN_RE.fullmatch(tok) and tok not in out:
            out.append(tok)
    return out

def _sanitize_user(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, Mapping) or not _GITHUB_LOGIN_RE.fullmatch(login := str(raw.get("login") or "").strip()):
        return None
    return {
        "login": login, "name": sanitize_release_text(raw.get("name") or login, max_len=120) or login,
        "avatar_url": _sanitize_github_url(raw.get("avatar_url"), avatar=True),
        "html_url": _sanitize_github_url(raw.get("html_url")) or f"https://github.com/{login}",
    }

def _build_public_status(doc: Mapping[str, Any], cfg_gh: Mapping[str, Any]) -> dict[str, Any]:
    token, raw_mode = str(doc.get("access_token") or "").strip(), str(doc.get("mode") or "local").strip().lower()
    mode = raw_mode if (token and raw_mode in ("oauth", "device", "pat")) else "local"
    connected, raw_ts = bool(token and mode != "local"), doc.get("connected_at")
    return {
        "connected": connected, "mode": mode,
        "oauth_configured": bool(cfg_gh.get("client_id") and cfg_gh.get("client_secret")),
        "device_flow_configured": bool(cfg_gh.get("client_id")),
        "pat_enabled": os.getenv("AGY_GITHUB_PAT_ENABLED", "true").strip().lower() in _TRUTHY,
        "repo": str(cfg_gh.get("repo") or GITHUB_OWNER_REPO),
        "scopes": _parse_scopes(doc.get("scopes")) if connected else [],
        "connected_at": float(raw_ts) if (connected and isinstance(raw_ts, (int, float))) else None,
        "user": _sanitize_user(doc.get("user")) if connected else None,
    }

def get_github_auth_status(*, auth_file: Path | str | None = None, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Return public GitHub connection metadata without ever exposing access_token."""
    with _locked_auth_doc(get_github_auth_file(auth_file, bg_dir=bg_dir), write=False) as doc:
        return _build_public_status(doc, get_github_config())

def get_stored_access_token(*, auth_file: Path | str | None = None, bg_dir: Path | str | None = None) -> str | None:
    """Server-side custody helper returning raw stored access_token or None."""
    with _locked_auth_doc(get_github_auth_file(auth_file, bg_dir=bg_dir), write=False) as doc:
        return str(doc.get("access_token") or "").strip() or None

def _prune_pending_states(doc: dict[str, Any], now: float) -> dict[str, dict[str, Any]]:
    raw = doc.get("pending_states")
    live = {k: v for k, v in (raw.items() if isinstance(raw, dict) else ()) if isinstance(k, str) and isinstance(v, dict) and float(v.get("expires_at") or 0.0) > now}
    if len(live) > _MAX_PENDING_STATES:
        live = dict(sorted(live.items(), key=lambda kv: float(kv[1].get("created_at") or 0.0), reverse=True)[:_MAX_PENDING_STATES])
    doc["pending_states"] = live
    return live

def build_oauth_authorize_url(origin: str = "", *, auth_file: Path | str | None = None, bg_dir: Path | str | None = None) -> str:
    """Create a 600s single-use CSRF state and build the GitHub OAuth authorize URL."""
    cfg_gh = get_github_config()
    if not cfg_gh["client_id"]:
        raise ValueError("GitHub OAuth client_id (AGY_GITHUB_CLIENT_ID) is not configured.")
    clean_origin, state, now = _normalize_origin(origin, allow_empty=True), secrets.token_urlsafe(24), time.time()
    with _locked_auth_doc(get_github_auth_file(auth_file, bg_dir=bg_dir), write=True) as doc:
        _prune_pending_states(doc, now)[state] = {"origin": clean_origin, "created_at": now, "expires_at": now + OAUTH_STATE_TTL_SECONDS}
        _prune_pending_states(doc, now)
    params = {"client_id": cfg_gh["client_id"], "scope": OAUTH_SCOPE, "state": state}
    if cfg_gh["redirect_url"]:
        params["redirect_uri"] = cfg_gh["redirect_url"]
    return f"https://github.com/login/oauth/authorize?{urllib.parse.urlencode(params)}"

def verify_and_consume_oauth_state(state: str, *, auth_file: Path | str | None = None, bg_dir: Path | str | None = None) -> dict[str, Any] | None:
    """Verify OAuth CSRF state with hmac.compare_digest, enforce TTL, and consume atomically."""
    candidate = str(state or "").strip()
    if not candidate or len(candidate) > 256 or any(ch.isspace() or ord(ch) < 32 for ch in candidate):
        return None
    path = get_github_auth_file(auth_file, bg_dir=bg_dir)
    if not path.exists():
        return None
    now = time.time()
    with _locked_auth_doc(path, write=True) as doc:
        raw_states = doc.get("pending_states")
        if not isinstance(raw_states, dict):
            doc["pending_states"] = {}
            return None
        matched_key = next((k for k in list(raw_states.keys()) if isinstance(k, str) and hmac.compare_digest(k, candidate)), None)
        matched_val = raw_states.pop(matched_key, None) if matched_key is not None else None
        _prune_pending_states(doc, now)
        if not isinstance(matched_val, dict) or float(matched_val.get("expires_at") or 0.0) <= now:
            return None
        return dict(matched_val)

def _open_github_request(req: urllib.request.Request, *, opener_fn: Any = None, timeout: float = 10.0) -> Any:
    p = urllib.parse.urlsplit(req.full_url)
    if p.scheme.lower() != "https" or p.netloc.lower() not in _ALLOWED_GITHUB_HOSTS:
        raise ValueError("Disallowed GitHub endpoint scheme or host.")
    if opener_fn is not None:
        with suppress(TypeError, ValueError):
            params = inspect.signature(opener_fn).parameters
            if "timeout" in params or any(par.kind == inspect.Parameter.VAR_KEYWORD for par in params.values()):
                return opener_fn(req, timeout=timeout)
        return opener_fn(req)
    return urllib.request.urlopen(req, timeout=timeout) if urllib.request.urlopen is not _STDLIB_URLOPEN else urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout)

def _read_bytes(obj: Any) -> bytes:
    try: raw = obj.read(_MAX_HTTP_BYTES)
    except TypeError: raw = obj.read()
    return raw if isinstance(raw, (bytes, bytearray)) else str(raw).encode("utf-8")

def _github_json_request(
    url: str, *, method: str = "GET", form_data: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None, opener_fn: Any = None, allow_oauth_http_error: bool = False,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    req_headers = {"User-Agent": "agy-nexus-mcp", **(dict(headers) if headers else {})}
    data_bytes = urllib.parse.urlencode(dict(form_data)).encode("utf-8") if form_data is not None else None
    if form_data is not None:
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded"); req_headers.setdefault("Accept", "application/json")
    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
    try:
        ctx = _open_github_request(req, opener_fn=opener_fn, timeout=10.0)
        with (ctx if hasattr(ctx, "__enter__") else nullcontext(ctx)) as resp:
            status = int(getattr(resp, "status", getattr(resp, "code", 200)) or 200)
            hdrs = {str(k).lower(): str(v) for k, v in (getattr(resp, "headers", None) or {}).items()}
            body = _read_bytes(resp)
    except urllib.error.HTTPError as exc:
        if allow_oauth_http_error and exc.code in (400, 429):
            hdrs = {str(k).lower(): str(v) for k, v in (exc.headers or {}).items()}
            payload = json.loads(_read_bytes(exc).decode("utf-8", errors="replace"))
            return exc.code, hdrs, payload if isinstance(payload, dict) else {}
        raise
    if status >= 400 and not (allow_oauth_http_error and status in (400, 429)): raise urllib.error.HTTPError(url, status, f"HTTP {status}", hdrs, None)
    if not isinstance(parsed := json.loads(body.decode("utf-8")), dict): raise ValueError("Unexpected non-object JSON response from GitHub.")
    return status, hdrs, parsed

def _fetch_github_user(token: str, *, opener_fn: Any = None) -> tuple[dict[str, str], list[str]]:
    try:
        _st, hdrs, data = _github_json_request("https://api.github.com/user", headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, opener_fn=opener_fn)
    except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError, ValueError):
        raise ValueError("GitHub token validation failed.") from None
    if (user := _sanitize_user(data)) is None: raise ValueError("Invalid GitHub user login returned by API.")
    return user, _parse_scopes(hdrs.get("x-oauth-scopes", ""))

def _persist_connected_auth(path: Path, *, mode: str, token: str, token_type: str, scopes: list[str], user: dict[str, str]) -> dict[str, Any]:
    now = time.time()
    with _locked_auth_doc(path, write=True) as doc:
        doc.update({"mode": mode, "access_token": token, "token_type": str(token_type or "bearer").strip()[:32], "scopes": scopes, "connected_at": now, "user": user, "pending_device": None})
        _prune_pending_states(doc, now)
        return _build_public_status(doc, get_github_config())

def exchange_oauth_code_and_save(code: str, state: str, *, opener_fn: Any = None, auth_file: Path | str | None = None, bg_dir: Path | str | None = None, state_meta_out: dict[str, Any] | None = None) -> dict[str, Any]:
    """Verify OAuth CSRF state, exchange code via HTTPS, fetch user, and persist cleanly."""
    clean_code = str(code or "").strip()
    if not clean_code or any(ch.isspace() or ord(ch) < 32 for ch in clean_code): raise ValueError("Missing or invalid OAuth authorization code.")
    cfg_gh = get_github_config()
    if not cfg_gh["client_id"] or not cfg_gh["client_secret"]: raise ValueError("GitHub OAuth client credentials are not configured.")
    st_meta = verify_and_consume_oauth_state(state, auth_file=auth_file, bg_dir=bg_dir)
    if not st_meta:
        raise ValueError("Invalid or expired OAuth state.")
    if state_meta_out is not None:
        state_meta_out.update(st_meta)
    form = {"client_id": cfg_gh["client_id"], "client_secret": cfg_gh["client_secret"], "code": clean_code}
    if cfg_gh["redirect_url"]: form["redirect_uri"] = cfg_gh["redirect_url"]
    try:
        _st, _hdrs, tok_data = _github_json_request("https://github.com/login/oauth/access_token", method="POST", form_data=form, opener_fn=opener_fn, allow_oauth_http_error=True)
    except Exception:
        raise ValueError("GitHub OAuth token exchange failed.") from None
    token = str(tok_data.get("access_token") or "").strip()
    if not token or tok_data.get("error"):
        raise ValueError(sanitize_release_text(tok_data.get("error_description") or tok_data.get("error") or "OAuth exchange failed", max_len=160) or "GitHub OAuth token exchange failed.")
    user, hdr_scopes = _fetch_github_user(token, opener_fn=opener_fn)
    return _persist_connected_auth(get_github_auth_file(auth_file, bg_dir=bg_dir), mode="oauth", token=token, token_type=str(tok_data.get("token_type") or "bearer"), scopes=_parse_scopes(tok_data.get("scope")) or hdr_scopes, user=user)

def start_device_flow(*, opener_fn: Any = None, auth_file: Path | str | None = None, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Start RFC 8628 GitHub Device Flow and store pending device_code server-side."""
    cfg_gh = get_github_config()
    if not cfg_gh["client_id"]:
        raise ValueError("GitHub OAuth client_id (AGY_GITHUB_CLIENT_ID) is not configured.")
    try:
        _st, _hdrs, data = _github_json_request("https://github.com/login/device/code", method="POST", form_data={"client_id": cfg_gh["client_id"], "scope": OAUTH_SCOPE}, opener_fn=opener_fn)
    except Exception:
        raise ValueError("Failed to start GitHub Device Flow.") from None
    device_code, user_code = str(data.get("device_code") or "").strip(), sanitize_release_text(data.get("user_code") or "", max_len=32)
    if not device_code or not user_code:
        raise ValueError("Invalid GitHub Device Flow response.")
    verification_uri = _sanitize_github_url(data.get("verification_uri")) or _DEFAULT_DEVICE_URI
    expires_in, interval = max(60, min(3600, int(data.get("expires_in") or 900))), max(1, min(60, int(data.get("interval") or 5)))
    expires_at = time.time() + float(expires_in)
    with _locked_auth_doc(get_github_auth_file(auth_file, bg_dir=bg_dir), write=True) as doc:
        doc["pending_device"] = {"device_code": device_code, "user_code": user_code, "verification_uri": verification_uri, "expires_at": expires_at, "interval": interval}
    out = {"user_code": user_code, "verification_uri": verification_uri, "expires_in": expires_in, "interval": interval, "expires_at": expires_at}
    if uri_complete := _sanitize_github_url(data.get("verification_uri_complete")):
        out["verification_uri_complete"] = uri_complete
    return out

def poll_device_flow(*, opener_fn: Any = None, auth_file: Path | str | None = None, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Poll RFC 8628 GitHub Device Flow token endpoint and persist on authorization."""
    cfg_gh = get_github_config()
    if not cfg_gh["client_id"]:
        raise ValueError("GitHub OAuth client_id (AGY_GITHUB_CLIENT_ID) is not configured.")
    path, now = get_github_auth_file(auth_file, bg_dir=bg_dir), time.time()
    with _locked_auth_doc(path, write=True) as doc:
        pending = doc.get("pending_device")
        if not isinstance(pending, dict) or not str(pending.get("device_code") or "").strip():
            raise ValueError("No active GitHub Device Flow session.")
        if float(pending.get("expires_at") or 0.0) <= now:
            doc["pending_device"] = None
            return {**_build_public_status(doc, cfg_gh), "status": "expired_token"}
        device_code, cur_interval = str(pending["device_code"]).strip(), max(1, int(pending.get("interval") or 5))
    try:
        _st, _hdrs, data = _github_json_request(
            "https://github.com/login/oauth/access_token", method="POST",
            form_data={"client_id": cfg_gh["client_id"], "device_code": device_code, "grant_type": "urn:ietf:params:oauth:grant-type:device_code"},
            opener_fn=opener_fn, allow_oauth_http_error=True,
        )
    except Exception:
        raise ValueError("GitHub Device Flow polling request failed.") from None
    if token := str(data.get("access_token") or "").strip():
        user, hdr_scopes = _fetch_github_user(token, opener_fn=opener_fn)
        return {**_persist_connected_auth(path, mode="device", token=token, token_type=str(data.get("token_type") or "bearer"), scopes=_parse_scopes(data.get("scope")) or hdr_scopes, user=user), "status": "connected"}
    err_code = str(data.get("error") or "authorization_pending").strip().lower()
    with _locked_auth_doc(path, write=True) as doc:
        p_now = doc.get("pending_device") if isinstance(doc.get("pending_device"), dict) else {}
        if err_code == "slow_down":
            new_iv = max(cur_interval + 5, int(data.get("interval") or (cur_interval + 5)))
            if isinstance(p_now, dict) and p_now.get("device_code") == device_code:
                p_now["interval"] = new_iv
            return {**_build_public_status(doc, cfg_gh), "status": "slow_down", "interval": new_iv}
        if err_code == "authorization_pending":
            return {**_build_public_status(doc, cfg_gh), "status": "authorization_pending", "interval": cur_interval}
        if isinstance(p_now, dict) and p_now.get("device_code") == device_code:
            doc["pending_device"] = None
        if err_code in ("expired_token", "access_denied"):
            return {**_build_public_status(doc, cfg_gh), "status": err_code}
    raise ValueError(f"GitHub Device Flow error: {sanitize_release_text(err_code, max_len=64)}")

def connect_with_pat(token: str, *, opener_fn: Any = None, auth_file: Path | str | None = None, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Validate a GitHub Personal Access Token via /user and persist custody with mode='pat'."""
    if os.getenv("AGY_GITHUB_PAT_ENABLED", "true").strip().lower() not in _TRUTHY:
        raise ValueError("GitHub PAT authentication is disabled.")
    raw = str(token or "").strip()
    if not raw or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        raise ValueError("Invalid GitHub personal access token.")
    user, scopes = _fetch_github_user(raw, opener_fn=opener_fn)
    return _persist_connected_auth(get_github_auth_file(auth_file, bg_dir=bg_dir), mode="pat", token=raw, token_type="bearer", scopes=scopes, user=user)

def disconnect_github(*, auth_file: Path | str | None = None, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Clear stored GitHub token and user profile while keeping pending store structure clean."""
    now = time.time()
    with _locked_auth_doc(get_github_auth_file(auth_file, bg_dir=bg_dir), write=True) as doc:
        doc.update({"mode": "local", "access_token": "", "token_type": "", "scopes": [], "connected_at": None, "user": None, "pending_device": None})
        _prune_pending_states(doc, now)
        return _build_public_status(doc, get_github_config())

def _scrub_sensitive_fields(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _scrub_sensitive_fields(v) for k, v in obj.items() if str(k) not in ("access_token", "client_secret", "device_code")}
    return [_scrub_sensitive_fields(item) for item in obj] if isinstance(obj, list) else obj

def _safe_json_for_html(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

def render_oauth_callback_html(success: bool, payload: dict[str, Any], origin: str = "") -> str:
    """Render OAW-styled minimal self-closing callback HTML posting agy:github-auth to opener."""
    safe_origin = ""
    with suppress(ValueError):
        safe_origin = _normalize_origin(origin, allow_empty=True)
    safe_payload = _scrub_sensitive_fields(payload if isinstance(payload, Mapping) else {})
    msg_obj = {"type": "agy:github-auth", "ok": bool(success), "status": safe_payload}
    title = "GitHub Connected" if success else "GitHub Authorization Failed"
    login = safe_payload.get("user", {}).get("login") if isinstance(safe_payload.get("user"), Mapping) else ""
    detail = f"Signed in as @{sanitize_release_text(login, max_len=39)}." if (success and login) else sanitize_release_text(safe_payload.get("error") or ("Authorization complete." if success else "Unable to complete GitHub sign-in."), max_len=160)
    badge_bg, badge_fg, badge_txt = ("#064e3b", "#6ee7b7", "CONNECTED") if success else ("#4c0519", "#fda4af", "FAILED")
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{html.escape(title)} — AGY Overwatch</title><style>:root{{color-scheme:dark}}body{{margin:0;min-height:100vh;display:grid;place-items:center;"
        "background:#0b1018;color:#e2e8f0;font-family:system-ui,-apple-system,sans-serif;padding:16px}.card{max-width:380px;width:100%;background:#121923;border:1px solid #243041;border-radius:12px;padding:20px}"
        f".badge{{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.06em;padding:3px 8px;border-radius:999px;background:{badge_bg};color:{badge_fg}}}"
        "h1{font-size:18px;margin:12px 0 8px}p{font-size:13px;color:#94a3b8;line-height:1.45;margin:0 0 16px}button{background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:8px;padding:8px 12px;font-size:12px;cursor:pointer}</style></head>"
        f"<body><main class=\"card\"><span class=\"badge\">{badge_txt}</span><h1>{html.escape(title)}</h1><p>{html.escape(detail)}</p>"
        f"<button type=\"button\" onclick=\"window.close()\">Close window</button></main><script>(function(){{var msg={_safe_json_for_html(msg_obj)};"
        f"var target={_safe_json_for_html(safe_origin)}||window.location.origin;try{{if(window.opener&&!window.opener.closed&&target&&target!=='null'){{window.opener.postMessage(msg,target);}}}}catch(e){{}}"
        "setTimeout(function(){try{window.close();}catch(e){}},350);})();</script></body></html>"
    )
