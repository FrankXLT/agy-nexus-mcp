#!/usr/bin/env python3
"""agy_nexus.webhook_notifier — SSRF-Hardened HMAC-SHA256 Outbound Webhooks."""
from __future__ import annotations

from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import errno
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
import time
from typing import Any, Iterator
import urllib.error
from urllib.parse import urlsplit
import urllib.request

import agy_nexus.config as cfg
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.hygiene import scrub_nxl_text, scrub_nxl_tokens

CONFIG_FILENAME, CONFIG_LOCK_FILENAME = "webhook_config.json", "webhook_config.lock"
_ALWAYS_BLOCKED_HOSTS = frozenset({"metadata.google.internal", "metadata.goog", "169.254.169.254"})
_INTERNAL_HOSTS = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})
_INTERNAL_SUFFIXES = (".local", ".lan", ".internal", ".localhost")
_BACKOFF_SCHEDULE = (0.2, 0.6)


class WebhookStoreError(RuntimeError):
    """Raised when webhook config store files violate symlink or safety invariants."""

    status = 500
    code = "STORE_SYMLINK_REJECTED"


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject HTTP 3xx redirects to prevent SSRF redirect bypasses."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raise urllib.error.HTTPError(req.full_url, code, f"Webhook redirect blocked ({code})", headers, fp)


def _pinned_socket_connector(expected_host: str, pinned_ips: list[str]):
    """Connect strictly to validated `pinned_ips`, never re-invoking DNS for `expected_host`."""
    def _connect(
        address: tuple[str, int],
        timeout: Any = socket._GLOBAL_DEFAULT_TIMEOUT,
        source_address: tuple[str, int] | None = None,
    ) -> socket.socket:
        req_host = str(address[0]).strip("[]").rstrip(".").lower()
        req_port = int(address[1])
        if req_host != expected_host:
            raise OSError(f"Refusing unpinned host connection: {req_host!r}")
        last_exc: OSError | None = None
        for ip_addr in pinned_ips:
            try:
                return socket.create_connection((ip_addr, req_port), timeout, source_address)
            except OSError as exc:
                last_exc = exc
        raise last_exc or OSError(f"No validated IPs available for {expected_host}")

    return _connect


def _make_pinned_handlers(
    orig_host: str, pinned_ips: list[str]
) -> tuple[urllib.request.HTTPHandler, urllib.request.HTTPSHandler]:
    """Build HTTP/HTTPS urllib handlers pinned to resolved IPs while preserving Host and TLS SNI."""
    connector = _pinned_socket_connector(orig_host, pinned_ips)

    class _PinnedHTTPConnection(http.client.HTTPConnection):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._create_connection = connector

    class _PinnedHTTPSConnection(http.client.HTTPSConnection):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._create_connection = connector

    class _PinnedHTTPHandler(urllib.request.HTTPHandler):
        def http_open(self, req: urllib.request.Request) -> Any:
            return self.do_open(_PinnedHTTPConnection, req)

    class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req: urllib.request.Request) -> Any:
            return self.do_open(_PinnedHTTPSConnection, req, context=self._context)

    return _PinnedHTTPHandler(), _PinnedHTTPSHandler()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_bg_dir(bg_dir: Path | str | None = None) -> Path:
    return Path(bg_dir).expanduser() if bg_dir is not None else Path(cfg.AGY_BG_DIR).expanduser()


def _ensure_bg_dir(bg_path: Path) -> Path:
    bg_path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not bg_path.is_symlink():
        with suppress(OSError):
            os.chmod(bg_path, 0o700)
    return bg_path


def _write_mode_600(path: Path, text: str) -> None:
    if path.is_symlink():
        raise WebhookStoreError(f"Refusing to write symlinked store file: {path.name}")
    _ensure_bg_dir(path.parent)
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


def _default_config() -> dict[str, Any]:
    return {"enabled": False, "url": "", "secret_hmac": "", "allow_lan": False, "updated_at": ""}


def _load_config_doc(path: Path) -> dict[str, Any]:
    doc = _default_config()
    if not path.is_file() or path.is_symlink():
        return doc
    try:
        loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(loaded, dict):
            return {
                "enabled": bool(loaded.get("enabled", False)),
                "url": str(loaded.get("url") or ""),
                "secret_hmac": str(loaded.get("secret_hmac") or ""),
                "allow_lan": bool(loaded.get("allow_lan", False)),
                "updated_at": str(loaded.get("updated_at") or ""),
            }
    except Exception:
        with suppress(OSError):
            if path.stat().st_size > 0:
                ts = int(datetime.now(timezone.utc).timestamp())
                shutil.copy2(path, path.with_name(f"webhook_config.corrupt.{ts}.json"))
    return doc


@contextmanager
def _locked_config(
    bg_dir: Path | str | None = None, *, write: bool = True
) -> Iterator[tuple[dict[str, Any], Path, dict[str, bool]]]:
    bg_path = _resolve_bg_dir(bg_dir)
    cfg_path, lock_path, state = bg_path / CONFIG_FILENAME, bg_path / CONFIG_LOCK_FILENAME, {"save": False}
    if cfg_path.is_symlink() or lock_path.is_symlink():
        raise WebhookStoreError(f"Refusing to access symlinked store file: {cfg_path.name}")
    if not write and not cfg_path.is_file():
        yield _default_config(), cfg_path, state
        return
    _ensure_bg_dir(bg_path)
    try:
        fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise WebhookStoreError(f"Refusing to open symlinked lock file: {lock_path.name}") from exc
        raise
    with os.fdopen(fd, "a+", encoding="utf-8") as lf:
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            if cfg_path.is_symlink():
                raise WebhookStoreError(f"Refusing to access symlinked store file: {cfg_path.name}")
            doc = _load_config_doc(cfg_path)
            yield doc, cfg_path, state
            if write and state["save"]:
                _write_mode_600(cfg_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally:
            flock(lf.fileno(), LOCK_UN)


def is_lan_webhook_env_enabled() -> bool:
    """Return True iff AGY_WEBHOOK_ALLOW_LAN explicitly enables LAN/RFC1918 webhooks."""
    return os.getenv("AGY_WEBHOOK_ALLOW_LAN", "").strip().lower() in ("1", "true", "yes")


def _is_ip_allowed(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, allow_rfc1918: bool) -> bool:
    """Check whether an IP address is safe for outbound webhook delivery."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if (
        ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast
        or ip_obj.is_unspecified or ip_obj.is_reserved or str(ip_obj) == "169.254.169.254"
    ):
        return False
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.is_site_local:
        return False
    if ip_obj.is_private:
        return bool(allow_rfc1918)
    return bool(ip_obj.is_global or allow_rfc1918)


def validate_webhook_target(
    url: str, *, allow_lan: bool = False, resolve_dns: bool = True
) -> tuple[bool, str, list[str]]:
    """Validate an outbound webhook URL and optionally resolve DNS against SSRF rules."""
    raw = str(url or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        return False, "Webhook URL must be a non-empty URL without whitespace", []
    parsed = urlsplit(raw)
    if parsed.username is not None or parsed.password is not None:
        return False, "Webhook URL must not contain userinfo credentials", []
    if parsed.fragment:
        return False, "Webhook URL must not contain a fragment", []
    try:
        parsed_port = parsed.port
    except ValueError:
        return False, "Webhook URL contains an invalid port", []
    scheme, lan_permitted = (parsed.scheme or "").lower(), is_lan_webhook_env_enabled() and bool(allow_lan)
    if scheme == "https":
        port = parsed_port or 443
    elif scheme == "http" and lan_permitted:
        port = parsed_port or 80
    elif scheme == "http":
        return False, "Webhook URL must use https:// unless LAN webhooks are explicitly enabled", []
    else:
        return False, f"Unsupported webhook URL scheme: {scheme or '(empty)'}", []
    host = (parsed.hostname or "").rstrip(".").lower()
    if not host:
        return False, "Webhook URL is missing a hostname", []
    if host in _ALWAYS_BLOCKED_HOSTS:
        return False, f"Blocked metadata host: {host}", []
    if not lan_permitted and (host in _INTERNAL_HOSTS or host.endswith(_INTERNAL_SUFFIXES)):
        return False, f"Blocked internal hostname: {host}", []
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None
    if literal_ip is not None:
        if not _is_ip_allowed(literal_ip, lan_permitted):
            return False, f"Blocked IP address: {literal_ip}", []
        return True, "", [str(literal_ip)]
    if not resolve_dns:
        return True, "", []
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        return False, f"DNS resolution failed for {host}: {exc}", []
    resolved: list[str] = []
    for info in infos:
        ip_str = str(info[4][0]).split("%", 1)[0]
        if ip_str not in resolved:
            resolved.append(ip_str)
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, f"Invalid resolved IP {ip_str} for {host}", []
        if not _is_ip_allowed(ip_obj, lan_permitted):
            return False, f"Blocked resolved IP {ip_str} for {host}", []
    return (True, "", resolved) if resolved else (False, f"DNS returned no addresses for {host}", [])


def _sanitize_config(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "enabled": bool(doc.get("enabled", False)),
        "url": str(doc.get("url") or ""),
        "has_secret": bool(doc.get("secret_hmac")),
        "allow_lan": bool(doc.get("allow_lan", False)),
        "env_allow_lan": is_lan_webhook_env_enabled(),
        "updated_at": str(doc.get("updated_at") or ""),
    }


def get_webhook_config(bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Return sanitized webhook configuration without exposing `secret_hmac`."""
    with _locked_config(bg_dir, write=False) as (doc, _, _):
        return _sanitize_config(doc)


def save_webhook_config(
    url: str, *, secret: str | None = None, clear_secret: bool = False,
    allow_lan: bool = False, enabled: bool | None = None,
    bg_dir: Path | str | None = None, resolve_dns: bool = False,
) -> dict[str, Any]:
    """Validate and persist webhook configuration atomically with mode 0600."""
    clean_url = str(url or "").strip()
    if clean_url:
        ok, reason, _ = validate_webhook_target(clean_url, allow_lan=bool(allow_lan), resolve_dns=resolve_dns)
        if not ok:
            raise ValueError(scrub_nxl_text(reason))
    elif enabled is True:
        raise ValueError("Cannot enable webhook without a valid URL")
    with _locked_config(bg_dir, write=True) as (doc, _, state):
        doc["url"], doc["allow_lan"] = clean_url, bool(allow_lan)
        if clear_secret:
            doc["secret_hmac"] = ""
        elif secret is not None:
            doc["secret_hmac"] = str(secret)
        if enabled is not None:
            doc["enabled"] = bool(enabled) if clean_url else False
        elif not clean_url:
            doc["enabled"] = False
        doc["updated_at"], state["save"] = _utc_now_iso(), True
        return _sanitize_config(doc)


def sign_webhook_body(body_bytes: bytes, secret: str) -> str:
    """Compute GitHub-style `sha256=<hex>` HMAC-SHA256 signature over raw body bytes."""
    return "sha256=" + hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


def send_webhook_event(
    payload: dict[str, Any], *, bg_dir: Path | str | None = None,
    force: bool = False, timeout_s: float = 5.0, max_retries: int = 2,
) -> dict[str, Any]:
    """Re-validate target against SSRF/DNS rebinding and POST signed JSON with bounded retries."""
    with _locked_config(bg_dir, write=False) as (doc, _, _):
        url, enabled = str(doc.get("url") or "").strip(), bool(doc.get("enabled", False))
        allow_lan, secret_hmac = bool(doc.get("allow_lan", False)), str(doc.get("secret_hmac") or "")
    if not url:
        return {"ok": False, "skipped": True, "reason": "no_webhook_url"}
    if not enabled and not force:
        return {"ok": False, "skipped": True, "reason": "webhook_disabled"}
    ok, reason, resolved_ips = validate_webhook_target(url, allow_lan=allow_lan, resolve_dns=True)
    if not ok:
        return {"ok": False, "blocked": True, "error": scrub_nxl_text(reason)}
    target_host = (urlsplit(url).hostname or "").rstrip(".").lower()
    http_handler, https_handler = _make_pinned_handlers(target_host, resolved_ips)
    clean_payload = scrub_nxl_tokens(payload)
    body_bytes = json.dumps(clean_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    event_name = clean_payload.get("event") if isinstance(clean_payload, dict) else "nexus.event"
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "agy-nexus-mcp",
        "X-Nexus-Event": scrub_nxl_text(str(event_name or "nexus.event")),
    }
    if secret_hmac:
        headers["X-Nexus-Signature-256"] = sign_webhook_body(body_bytes, secret_hmac)
    opener = urllib.request.build_opener(
        _NoRedirectHandler(), urllib.request.ProxyHandler({}), http_handler, https_handler,
    )
    req_timeout, retries = max(0.1, min(5.0, float(timeout_s))), max(0, min(2, int(max_retries)))
    last_status, last_error = None, ""
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=body_bytes, headers=headers, method="POST")
        try:
            with opener.open(req, timeout=req_timeout) as resp:
                return {"ok": True, "status": int(getattr(resp, "status", None) or resp.getcode() or 200), "attempts": attempt + 1}
        except urllib.error.HTTPError as exc:
            last_status, last_error = int(exc.code), scrub_nxl_text(str(exc))
            if last_status < 500:
                return {"ok": False, "status": last_status, "attempts": attempt + 1, "error": last_error}
        except (urllib.error.URLError, OSError) as exc:
            last_status, last_error = None, scrub_nxl_text(str(exc))
        if attempt < retries:
            time.sleep(_BACKOFF_SCHEDULE[min(attempt, len(_BACKOFF_SCHEDULE) - 1)])
    return {"ok": False, "status": last_status, "attempts": retries + 1, "error": last_error}
