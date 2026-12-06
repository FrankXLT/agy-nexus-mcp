#!/usr/bin/env python3
"""agy_nexus.visual_matrix_auth — Deadbolt recovery cookie unlock & CDP cookie injection."""
from __future__ import annotations

import http.client
import http.cookiejar
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from typing import Any
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

_DEFAULT_USER_SECRETS = ".config/ag-bridge-mcp/secrets.env"
_DOCKER_SECRETS = Path("/config/secrets.env")
_DEFAULT_CONTAINER_NAME = "ag-bridge-mcp"
_CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_MAX_SECRETS_BYTES = 65_536


class DeadboltAuthError(RuntimeError):
    """Raised when deadbolt recovery authentication or CDP cookie injection fails."""


def _parse_recovery_password(path: Path) -> str:
    """Parse AGY_RECOVERY_PASSWORD from a regular non-symlink env file."""
    fd = -1
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return ""
        with os.fdopen(fd, "rb") as fh:
            fd = -1
            text = fh.read(_MAX_SECRETS_BYTES).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key_part, val_part = line.split("=", 1)
        key_name = key_part.strip()
        if key_name.startswith("export "):
            key_name = key_name[7:].strip()
        if key_name != "AGY_RECOVERY_PASSWORD":
            continue
        val = val_part.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1].strip()
        if val:
            return val
    return ""


def _read_container_recovery_password(container_name: str = "") -> str:
    """Read AGY_RECOVERY_PASSWORD from a running container's Config.Env via docker inspect."""
    raw_name = container_name if container_name else os.environ.get("AGY_BRIDGE_CONTAINER_NAME", "")
    name = raw_name or _DEFAULT_CONTAINER_NAME
    if not _CONTAINER_NAME_RE.fullmatch(name):
        return ""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return ""
    try:
        proc = subprocess.run(
            [docker_bin, "inspect", "--format", "{{json .Config.Env}}", name],
            capture_output=True,
            text=True,
            shell=False,
            timeout=3.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if proc.returncode != 0:
        return ""
    try:
        env_list = json.loads((proc.stdout or "").strip())
    except ValueError:
        return ""
    if not isinstance(env_list, list):
        return ""
    for entry in env_list:
        if not isinstance(entry, str) or "=" not in entry:
            continue
        key, val = entry.split("=", 1)
        if key == "AGY_RECOVERY_PASSWORD":
            if pw := val.strip():
                return pw
    return ""


def resolve_deadbolt_password() -> str:
    """Resolve AGY_RECOVERY_PASSWORD from env, secrets.env files, or container env without logging it."""
    if env_pw := os.environ.get("AGY_RECOVERY_PASSWORD", "").strip():
        return env_pw
    candidates: list[Path] = []
    if override := os.environ.get("AG_BRIDGE_ENV_FILE", "").strip():
        candidates.append(Path(override).expanduser())
    candidates.extend((_DOCKER_SECRETS, Path.home() / _DEFAULT_USER_SECRETS))
    for candidate in candidates:
        if pw := _parse_recovery_password(candidate):
            return pw
    return _read_container_recovery_password()


def _parse_http_error(exc: urllib.error.HTTPError) -> DeadboltAuthError:
    """Map HTTPError from /web/api/auth/verify to an actionable DeadboltAuthError without exposing secrets."""
    err_body: dict[str, Any] = {}
    try:
        parsed = json.loads(exc.read().decode("utf-8", errors="replace"))
        if isinstance(parsed, dict):
            err_body = parsed
    except (OSError, ValueError):
        err_body = {}
    if exc.code == 403 or str(err_body.get("code") or "") == "RECOVERY_IP_NOT_ALLOWED":
        return DeadboltAuthError(
            "Deadbolt auth rejected client IP (403 RECOVERY_IP_NOT_ALLOWED). "
            "Allowlist the client / Docker gateway IP (e.g. 127.0.0.1,172.18.0.1) in AGY_RECOVERY_ALLOWED_IPS."
        )
    if exc.code == 401:
        return DeadboltAuthError("Invalid AGY_RECOVERY_PASSWORD; /web/api/auth/verify returned HTTP 401.")
    detail = str(err_body.get("error") or exc.reason or f"HTTP {exc.code}")[:160]
    return DeadboltAuthError(f"Deadbolt auth failed (HTTP {exc.code}): {detail}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects so recovery credentials and cookies cannot be forwarded."""

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        if fp is not None:
            try:
                fp.close()
            except OSError:
                pass
        raise DeadboltAuthError(f"Deadbolt auth refused HTTP redirect (HTTP {code}).")


def authenticate_deadbolt_session(
    base_url: str, *, password: str | None = None, timeout: float = 10.0
) -> list[dict[str, Any]]:
    """Authenticate via POST /web/api/auth/verify and return CDP Network.setCookie param dicts."""
    pw = (password if password is not None else resolve_deadbolt_password()).strip()
    if not pw:
        raise DeadboltAuthError(
            "Missing AGY_RECOVERY_PASSWORD for deadbolt_auth. Set AGY_RECOVERY_PASSWORD in env or secrets.env "
            "and allowlist client IPs in AGY_RECOVERY_ALLOWED_IPS (include 127.0.0.1 and Docker gateway "
            "172.18.0.1 when targeting containerized :8765)."
        )
    raw_base = (base_url or "").strip()
    parts = urlsplit(raw_base)
    scheme = parts.scheme.lower()
    if parts.username or parts.password:
        raise DeadboltAuthError("Invalid deadbolt auth base_url: userinfo is not allowed.")
    if scheme not in ("http", "https") or not parts.netloc:
        raise DeadboltAuthError(f"Invalid deadbolt auth base_url: {base_url!r}")

    verify_url = urljoin(raw_base.rstrip("/") + "/", "web/api/auth/verify")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirect(),
        urllib.request.HTTPCookieProcessor(jar),
    )
    req = urllib.request.Request(
        verify_url,
        data=json.dumps({"password": pw}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json", "Origin": f"{scheme}://{parts.netloc}"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise _parse_http_error(exc) from None
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
        raise DeadboltAuthError(f"Deadbolt auth request failed for {verify_url}: {exc}") from None

    if not isinstance(data, dict) or not data.get("authenticated"):
        raise DeadboltAuthError("Deadbolt auth did not return authenticated=true.")

    cookies = [{
        "name": c.name,
        "value": c.value,
        "url": raw_base,
        "path": c.path or "/",
        "httpOnly": bool(c.has_nonstandard_attr("HttpOnly") or any(k.lower() == "httponly" for k in getattr(c, "_rest", {}))),
        "secure": bool(c.secure),
        "sameSite": "Strict",
    } for c in jar]
    if not cookies:
        raise DeadboltAuthError("Deadbolt auth succeeded but no session cookies were issued.")
    return cookies


def inject_deadbolt_cookies(cdp: Any, cookies: list[dict[str, Any]]) -> None:
    """Enable CDP Network domain and inject deadbolt session cookies prior to navigation."""
    cdp.call("Network.enable")
    for c in cookies:
        res = cdp.call("Network.setCookie", c)
        if isinstance(res, dict) and not res.get("success", True):
            raise DeadboltAuthError(f"CDP Network.setCookie failed for cookie {c.get('name', '?')!r}.")
