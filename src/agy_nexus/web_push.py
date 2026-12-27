#!/usr/bin/env python3
"""agy_nexus.web_push — Zero-Firebase RFC 8291 VAPID Web Push Store & Delivery."""
from __future__ import annotations

import base64
import concurrent.futures
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import errno
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
import requests
from requests.adapters import HTTPAdapter

import agy_nexus.config as cfg
from agy_nexus import webhook_notifier
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600

VAPID_FILENAME, VAPID_LOCK_FILENAME = "vapid_keys.json", "vapid_keys.lock"
SUBS_FILENAME, SUBS_LOCK_FILENAME = "push_subscriptions.json", "push_subscriptions.lock"
MAX_SUBSCRIPTIONS, MAX_PAYLOAD_BYTES = 50, 3200
_LOCAL_DEV_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _is_local_dev_push_enabled() -> bool:
    """Return True iff AGY_PUSH_ALLOW_LOCALHOST explicitly allows http://localhost dev push."""
    return os.getenv("AGY_PUSH_ALLOW_LOCALHOST", "").strip().lower() in ("1", "true", "yes")


class _NoRedirectPushSession(requests.Session):
    """Harden Web Push delivery by disabling env proxies and blocking HTTP 3xx redirects."""

    def __init__(self) -> None:
        super().__init__()
        self.trust_env = False
        self.max_redirects = 0

    def resolve_redirects(self, resp, req, *args: Any, **kwargs: Any):  # type: ignore[override]
        status = int(getattr(resp, "status_code", 0) or 0)
        if getattr(resp, "is_redirect", False) or (300 <= status < 400):
            raise requests.TooManyRedirects(
                f"Web Push redirect blocked ({status or '?'})",
                response=resp,
                request=req,
            )
        return iter(())


class _PinnedPushAdapter(HTTPAdapter):
    """Pin socket target to a validated IP while preserving Host and TLS SNI verification."""

    def __init__(self, pinned_ip: str, orig_host: str, host_header: str, *, allow_sni: bool) -> None:
        self._pinned_ip = pinned_ip
        self._orig_host = orig_host
        self._host_header = host_header
        self._allow_sni = allow_sni
        super().__init__(max_retries=0)

    def add_headers(self, request, **kwargs: Any) -> None:
        if self._host_header:
            request.headers.setdefault("Host", self._host_header)

    def get_connection(self, url, proxies=None):  # type: ignore[override]
        raise requests.exceptions.InvalidURL("Pinned Web Push adapter requires requests>=2.32.2")

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        req_host = (urlsplit(str(request.url or "")).hostname or "").rstrip(".").lower()
        if req_host != self._orig_host:
            raise requests.exceptions.InvalidURL(f"Unexpected Web Push host {req_host!r}")
        host_params, pool_kwargs = super().build_connection_pool_key_attributes(request, verify, cert)
        host_params["host"] = self._pinned_ip
        if host_params.get("scheme") == "https" and self._allow_sni:
            pool_kwargs["server_hostname"] = self._orig_host
            pool_kwargs["assert_hostname"] = self._orig_host
        return host_params, pool_kwargs


class WebPushStoreError(RuntimeError):
    """Raised when Web Push store files violate symlink or safety invariants."""

    status = 500
    code = "STORE_SYMLINK_REJECTED"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_bg_dir(bg_dir: Path | str | None = None) -> Path:
    """Resolve background state directory dynamically from `cfg.AGY_BG_DIR` when omitted."""
    return Path(bg_dir).expanduser() if bg_dir is not None else Path(cfg.AGY_BG_DIR).expanduser()


def _ensure_bg_dir(bg_path: Path) -> Path:
    """Ensure `bg_path` exists with strict 0700 permissions (preserving symlinks untouched)."""
    bg_path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not bg_path.is_symlink():
        with suppress(OSError):
            os.chmod(bg_path, 0o700)
    return bg_path


def _write_mode_600(path: Path, text: str) -> None:
    """Atomically write UTF-8 text via mkstemp, fchmod 0600, fsync, and os.replace."""
    if path.is_symlink():
        raise WebPushStoreError(f"Refusing to write symlinked store file: {path.name}")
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


def _load_json_doc(path: Path, default_factory: Callable[[], dict[str, Any]], stem: str) -> dict[str, Any]:
    """Load a JSON store document safely without following symlinks."""
    doc = default_factory()
    if not path.is_file() or path.is_symlink():
        return doc
    try:
        loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(loaded, dict):
            return loaded
    except Exception:
        with suppress(OSError):
            if path.stat().st_size > 0:
                ts = int(datetime.now(timezone.utc).timestamp())
                shutil.copy2(path, path.with_name(f"{stem}.corrupt.{ts}.json"))
    return doc


@contextmanager
def _locked_store(
    filename: str,
    lock_filename: str,
    default_factory: Callable[[], dict[str, Any]],
    bg_dir: Path | str | None = None,
    *,
    write: bool = True,
) -> Iterator[tuple[dict[str, Any], Path, dict[str, bool]]]:
    """Lock `<lock_filename>` with flock, load `<filename>`, and persist atomically if marked."""
    bg_path = _resolve_bg_dir(bg_dir)
    data_path, lock_path, state = bg_path / filename, bg_path / lock_filename, {"save": False}
    if data_path.is_symlink() or lock_path.is_symlink():
        raise WebPushStoreError(f"Refusing to access symlinked store file: {data_path.name}")
    if not write and not data_path.is_file():
        yield default_factory(), data_path, state
        return
    _ensure_bg_dir(bg_path)
    try:
        fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise WebPushStoreError(f"Refusing to open symlinked lock file: {lock_path.name}") from exc
        raise
    with os.fdopen(fd, "a+", encoding="utf-8") as lf:
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            if data_path.is_symlink():
                raise WebPushStoreError(f"Refusing to access symlinked store file: {data_path.name}")
            doc = _load_json_doc(data_path, default_factory, data_path.stem)
            yield doc, data_path, state
            if write and state["save"]:
                _write_mode_600(data_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally:
            flock(lf.fileno(), LOCK_UN)


def _generate_vapid_keypair(subject: str) -> dict[str, str]:
    """Generate an EC P-256 VAPID keypair with PKCS8 PEM and uncompressed base64url public key."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode("utf-8")
    raw_public = private_key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    public_key = base64.urlsafe_b64encode(raw_public).rstrip(b"=").decode("ascii")
    return {"private_pem": private_pem, "public_key": public_key, "subject": subject, "created_at": _utc_now_iso()}


def _default_vapid_subject() -> str:
    """Resolve default VAPID mailto: subject from explicit env, AG_BRIDGE_DOMAIN, or public bridge URL."""
    if explicit := os.getenv("AGY_VAPID_SUBJECT", "").strip():
        return explicit
    domain = os.getenv("AG_BRIDGE_DOMAIN", "").strip().rstrip(".")
    if domain and domain.lower() not in _LOCAL_DEV_HOSTS and not any(ch.isspace() for ch in domain):
        return f"mailto:nexus@{domain.lower()}"
    for env_key in ("AG_BRIDGE_PUBLIC_URL", "AG_BRIDGE_OVERWATCH_URL", "_DERIVED_SECRETS_PUBLIC_URL"):
        raw = os.getenv(env_key, "").strip()
        if raw and not any(ch.isspace() for ch in raw):
            host = (urlsplit(raw).hostname or "").rstrip(".").lower()
            if host and host not in _LOCAL_DEV_HOSTS and host != "0.0.0.0" and not host.endswith(".localhost"):
                return f"mailto:nexus@{host}"
    return "mailto:nexus@localhost"


def ensure_vapid_keys(bg_dir: Path | str | None = None) -> dict[str, str]:
    """Load persisted VAPID keys or generate and persist a new P-256 keypair with 0600."""
    default_subject = _default_vapid_subject()
    with _locked_store(VAPID_FILENAME, VAPID_LOCK_FILENAME, dict, bg_dir, write=True) as (doc, _, state):
        priv, pub = doc.get("private_pem"), doc.get("public_key")
        if isinstance(priv, str) and priv.strip() and isinstance(pub, str) and pub.strip():
            stored = doc.get("subject").strip() if isinstance(doc.get("subject"), str) else ""
            upgrade = not stored or (stored.endswith("@localhost") and not default_subject.endswith("@localhost"))
            subj = default_subject if upgrade else stored
            if doc.get("subject") != subj:
                doc["subject"], state["save"] = subj, True
            return {"private_pem": priv, "public_key": pub, "subject": subj}
        generated = _generate_vapid_keypair(default_subject)
        doc.clear()
        doc.update(generated)
        state["save"] = True
        return {"private_pem": generated["private_pem"], "public_key": generated["public_key"], "subject": generated["subject"]}


def get_vapid_public_key(bg_dir: Path | str | None = None) -> str:
    """Return the unpadded base64url uncompressed VAPID public key string."""
    return ensure_vapid_keys(bg_dir)["public_key"]


def _validate_push_target(endpoint: str, *, resolve_dns: bool) -> tuple[list[str], bool]:
    """Validate Web Push endpoint URL against SSRF policy; returns (pinned_ips, allow_sni)."""
    raw = str(endpoint or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        raise ValueError("Push subscription endpoint must not contain whitespace")
    parsed = urlsplit(raw)
    if parsed.fragment or parsed.username is not None or parsed.password is not None or not parsed.hostname:
        raise ValueError("Invalid push subscription endpoint URL")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Push subscription endpoint contains an invalid port") from exc
    scheme, host = (parsed.scheme or "").lower(), (parsed.hostname or "").rstrip(".").lower()
    if _is_local_dev_push_enabled() and scheme == "http" and host in _LOCAL_DEV_HOSTS:
        return (["::1"] if host == "::1" else ["127.0.0.1"]), False
    if scheme != "https":
        raise ValueError("Push subscription endpoint must use https://")
    ok, reason, resolved_ips = webhook_notifier.validate_webhook_target(
        raw, allow_lan=False, resolve_dns=resolve_dns,
    )
    if not ok:
        raise ValueError(reason)
    try:
        ipaddress.ip_address(host)
        allow_sni = False
    except ValueError:
        allow_sni = True
    return resolved_ips, allow_sni


def _build_push_session(endpoint: str, pinned_ips: list[str], *, allow_sni: bool) -> requests.Session:
    """Create a no-redirect, env-proxy-isolated requests.Session pinned to resolved IPs."""
    parsed = urlsplit(endpoint)
    orig_host = (parsed.hostname or "").rstrip(".").lower()
    host_header = parsed.netloc.split("@")[-1]
    sess = _NoRedirectPushSession()
    if pinned_ips:
        adapter = _PinnedPushAdapter(pinned_ips[0], orig_host, host_header, allow_sni=allow_sni)
        sess.mount(f"{(parsed.scheme or 'https').lower()}://", adapter)
    return sess


def _validate_subscription(sub: dict[str, Any]) -> tuple[str, dict[str, str], str]:
    """Validate Web Push subscription endpoint and P-256/auth keys."""
    if not isinstance(sub, dict):
        raise ValueError("Subscription payload must be a JSON object")
    endpoint = str(sub.get("endpoint") or "").strip()
    if not endpoint:
        raise ValueError("Subscription endpoint is required")
    _validate_push_target(endpoint, resolve_dns=False)
    parsed = urlsplit(endpoint)
    keys = sub.get("keys")
    if not isinstance(keys, dict):
        raise ValueError("Subscription keys object is required")
    p256dh, auth = keys.get("p256dh"), keys.get("auth")
    if not isinstance(p256dh, str) or not p256dh.strip():
        raise ValueError("Subscription keys.p256dh must be a non-empty string")
    if not isinstance(auth, str) or not auth.strip():
        raise ValueError("Subscription keys.auth must be a non-empty string")
    return endpoint, {"p256dh": p256dh.strip(), "auth": auth.strip()}, parsed.netloc.split("@")[-1]


def _subscription_id(endpoint: str) -> str:
    return "sub_" + hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:16]


def _sanitize_subscription(rec: dict[str, Any]) -> dict[str, Any]:
    """Return non-secret metadata for a stored push subscription."""
    return {
        "id": str(rec.get("id") or ""),
        "endpoint_host": str(rec.get("endpoint_host") or ""),
        "label": str(rec.get("label") or ""),
        "created_at": str(rec.get("created_at") or ""),
        "last_sent_at": rec.get("last_sent_at"),
    }


def _subs_default() -> dict[str, Any]:
    return {"version": 1, "subscriptions": []}


def _normalize_subs_list(doc: dict[str, Any]) -> list[dict[str, Any]]:
    raw = doc.get("subscriptions")
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, dict) and isinstance(item.get("endpoint"), str)]


def upsert_subscription(
    sub: dict[str, Any], *, user_agent: str = "", label: str = "", bg_dir: Path | str | None = None
) -> dict[str, Any]:
    """Validate, deduplicate by endpoint, cap at 50 entries, and persist a Web Push subscription."""
    endpoint, keys, endpoint_host = _validate_subscription(sub)
    clean_label, clean_ua, now_iso = str(label or "").strip()[:120], str(user_agent or "").strip()[:240], _utc_now_iso()
    with _locked_store(SUBS_FILENAME, SUBS_LOCK_FILENAME, _subs_default, bg_dir, write=True) as (doc, _, state):
        subs = _normalize_subs_list(doc)
        existing = next((item for item in subs if item.get("endpoint") == endpoint), None)
        record = {
            "id": _subscription_id(endpoint),
            "endpoint": endpoint,
            "endpoint_host": endpoint_host,
            "keys": keys,
            "label": clean_label or (str(existing.get("label") or "") if existing else ""),
            "user_agent": clean_ua or (str(existing.get("user_agent") or "") if existing else ""),
            "created_at": str(existing.get("created_at") or now_iso) if existing else now_iso,
            "last_sent_at": existing.get("last_sent_at") if existing else None,
        }
        subs = [item for item in subs if item.get("endpoint") != endpoint]
        subs.append(record)
        doc["version"], doc["subscriptions"] = 1, subs[-MAX_SUBSCRIPTIONS:]
        state["save"] = True
    return _sanitize_subscription(record)


def remove_subscription(endpoint: str, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Remove a push subscription matching either `endpoint` or `id`."""
    target = str(endpoint or "").strip()
    if not target:
        return {"ok": True, "removed": 0, "remaining": len(list_subscriptions(bg_dir))}
    with _locked_store(SUBS_FILENAME, SUBS_LOCK_FILENAME, _subs_default, bg_dir, write=True) as (doc, _, state):
        subs = _normalize_subs_list(doc)
        kept = [item for item in subs if item.get("endpoint") != target and item.get("id") != target]
        removed = len(subs) - len(kept)
        if removed:
            doc["version"], doc["subscriptions"], state["save"] = 1, kept, True
        return {"ok": True, "removed": removed, "remaining": len(kept)}


def list_subscriptions(bg_dir: Path | str | None = None) -> list[dict[str, Any]]:
    """Return sanitized subscription metadata without exposing keys or full endpoints."""
    with _locked_store(SUBS_FILENAME, SUBS_LOCK_FILENAME, _subs_default, bg_dir, write=False) as (doc, _, _):
        return [_sanitize_subscription(item) for item in _normalize_subs_list(doc)]


def _sanitize_data_value(val: Any) -> Any:
    """Recursively strip `nxl_` lease secrets and secret-named fields from push data."""
    if isinstance(val, str):
        return "[REDACTED]" if "nxl_" in val else val
    if isinstance(val, list):
        return [_sanitize_data_value(item) for item in val[:20]]
    if isinstance(val, dict):
        out: dict[str, Any] = {}
        for k, v in val.items():
            ks, kl = str(k), str(k).lower()
            if any(w in kl for w in ("secret", "token", "lease", "password")):
                continue
            if isinstance(v, str) and v.strip().startswith("nxl_"):
                continue
            out[ks] = _sanitize_data_value(v)
        return out
    return val


def _build_push_headers(payload: dict[str, Any]) -> dict[str, str]:
    """Build RFC 8030 Urgency and deterministic Topic headers from a notification payload."""
    raw = payload if isinstance(payload, dict) else {}
    data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    urg = raw.get("urgency")
    urgency = urg if isinstance(urg, str) and urg in ("very-low", "low", "normal", "high") else "high"
    req_id = str(data.get("request_id") or "").strip()
    raw_topic = f"lease-{req_id}" if req_id else (
        str(raw.get("id") or "").strip() or str(data.get("notice_id") or "").strip() or str(raw.get("event") or "").strip()
    )
    topic = re.sub(r"[^A-Za-z0-9_-]", "-", raw_topic)[:32] or "nexus-alert"
    return {"Urgency": urgency, "Topic": topic}


def _build_compact_payload(payload: dict[str, Any]) -> str:
    """Build a compact JSON push payload strictly <= 3200 UTF-8 bytes without `nxl_` secrets."""
    raw = payload if isinstance(payload, dict) else {}
    data_obj = _sanitize_data_value(raw.get("data")) if isinstance(raw.get("data"), dict) else {}
    compact: dict[str, Any] = {
        "title": _sanitize_data_value(str(raw.get("title") or "Nexus Alert")),
        "body": _sanitize_data_value(str(raw.get("body") or "")),
        "event": str(raw.get("event") or "nexus.event"),
        "severity": str(raw.get("severity") or "info"),
        "url": str(raw.get("url") or "/"),
        "id": str(raw.get("id") or ""),
        "data": data_obj,
    }
    if compact["event"] == "lease_approval" and (req_id := str(data_obj.get("request_id") or "").strip()) and re.fullmatch(r"lreq_[A-Za-z0-9_-]+", req_id):
        compact["tag"] = tag = f"nexus-{req_id}"
        data_obj["tag"] = tag
    if len((encoded := json.dumps(compact, separators=(",", ":"), ensure_ascii=False)).encode("utf-8")) <= MAX_PAYLOAD_BYTES:
        return encoded
    keep_keys = ("request_id", "match_code", "default_duration_hours", "default_revisit_seconds", "scope", "standing", "request_kind", "discovery", "requested_query", "tag")
    compact["data"] = {k: v for k, v in data_obj.items() if k in keep_keys}
    if len((encoded := json.dumps(compact, separators=(",", ":"), ensure_ascii=False)).encode("utf-8")) <= MAX_PAYLOAD_BYTES:
        return encoded
    compact["data"] = {}
    body = str(compact["body"])
    while len(json.dumps(compact, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) > MAX_PAYLOAD_BYTES and body:
        body = body[: max(0, len(body) - max(1, len(body) // 4))]
        compact["body"] = (body + "...") if body else ""
    return json.dumps(compact, separators=(",", ":"), ensure_ascii=False)


def _send_single_push(
    rec: dict[str, Any], compact_json: str, private_pem_bytes: bytes, subject: str, push_headers: dict[str, str],
) -> tuple[str, str]:
    """Deliver a single RFC 8291 Web Push with fresh Vapid, claims, and pinned Session."""
    endpoint = rec["endpoint"]
    try:
        pinned_ips, allow_sni = _validate_push_target(endpoint, resolve_dns=True)
        vapid = Vapid.from_pem(private_pem_bytes)
        with _build_push_session(endpoint, pinned_ips, allow_sni=allow_sni) as push_session:
            webpush(
                subscription_info={"endpoint": endpoint, "keys": rec.get("keys") or {}},
                data=compact_json, vapid_private_key=vapid, vapid_claims={"sub": subject},
                headers=dict(push_headers), ttl=300, timeout=(2.5, 4.0), requests_session=push_session,
            )
        return endpoint, "sent"
    except WebPushException as exc:
        return endpoint, "stale" if getattr(getattr(exc, "response", None), "status_code", None) in (404, 410) else "failed"
    except Exception:
        return endpoint, "failed"


def send_push_notification(payload: dict[str, Any], *, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Send RFC 8291 VAPID Web Push to all active subscriptions and prune 404/410 endpoints."""
    keys = ensure_vapid_keys(bg_dir)
    with _locked_store(SUBS_FILENAME, SUBS_LOCK_FILENAME, _subs_default, bg_dir, write=False) as (doc, _, _):
        subs = _normalize_subs_list(doc)
    if not subs:
        return {"ok": True, "sent": 0, "pruned": 0, "failed": 0}
    compact_json, pem_bytes = _build_compact_payload(payload), keys["private_pem"].encode("utf-8")
    subject, push_headers = keys["subject"], _build_push_headers(payload)
    sent, failed, sent_endpoints, stale_endpoints = 0, 0, set(), set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(subs))) as pool:
        futs = [pool.submit(_send_single_push, r, compact_json, pem_bytes, subject, push_headers) for r in subs]
        for fut in concurrent.futures.as_completed(futs):
            ep, status = fut.result()
            if status == "sent":
                sent += 1
                sent_endpoints.add(ep)
            elif status == "stale":
                stale_endpoints.add(ep)
            else:
                failed += 1
    pruned = 0
    if stale_endpoints or sent_endpoints:
        now_iso = _utc_now_iso()
        with _locked_store(SUBS_FILENAME, SUBS_LOCK_FILENAME, _subs_default, bg_dir, write=True) as (doc, _, state):
            kept: list[dict[str, Any]] = []
            for item in _normalize_subs_list(doc):
                ep = item["endpoint"]
                if ep in stale_endpoints:
                    pruned += 1
                    continue
                if ep in sent_endpoints:
                    item["last_sent_at"] = now_iso
                kept.append(item)
            doc["version"], doc["subscriptions"], state["save"] = 1, kept, True
    return {"ok": True, "sent": sent, "pruned": pruned, "failed": failed}
