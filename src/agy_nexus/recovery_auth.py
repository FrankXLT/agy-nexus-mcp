#!/usr/bin/env python3
"""agy_nexus.recovery_auth — Recovery Password Gate, Trusted-Proxy Client IP & Media HMAC Derivation."""
from __future__ import annotations

from contextlib import suppress
import hashlib
import hmac
import ipaddress
import os
import re
from typing import Any, Mapping
import urllib.parse

import agy_nexus.config as cfg

IPAddr = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNet = ipaddress.IPv4Network | ipaddress.IPv6Network

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_HOST_PORT_RE = re.compile(r"^([a-zA-Z0-9.-]{1,253})(?::(\d{1,5}))?$")
_MEDIA_HMAC_DOMAIN = b"agy-media-hmac-v1"


def _configured_recovery_hash() -> str:
    """Return lowercase 64-hex recovery password hash from env if configured, else ''."""
    hash_env = (os.getenv("AGY_RECOVERY_PASSWORD_HASH") or "").strip().lower()
    if _HEX64_RE.fullmatch(hash_env):
        return hash_env
    pw_env = (os.getenv("AGY_RECOVERY_PASSWORD") or "").strip()
    if pw_env:
        return hashlib.sha256(pw_env.encode("utf-8")).hexdigest()
    return ""


def is_recovery_password_configured() -> bool:
    """Return True if non-empty AGY_RECOVERY_PASSWORD or valid 64-hex AGY_RECOVERY_PASSWORD_HASH is set."""
    return bool(_configured_recovery_hash())


def _parse_ip_networks(env_name: str) -> list[IPNet]:
    """Parse comma-separated CIDR/IP entries from env var with strict=False, ignoring invalid entries."""
    nets: list[IPNet] = []
    for entry in (os.getenv(env_name) or "").split(","):
        if item := entry.strip():
            with suppress(ValueError):
                nets.append(ipaddress.ip_network(item, strict=False))
    return nets


def parse_recovery_allowed_ips() -> list[IPNet]:
    """Return allowed recovery client IP networks parsed dynamically from AGY_RECOVERY_ALLOWED_IPS."""
    return _parse_ip_networks("AGY_RECOVERY_ALLOWED_IPS")


def parse_trusted_proxies() -> list[IPNet]:
    """Return trusted reverse-proxy IP networks parsed dynamically from AGY_TRUSTED_PROXIES."""
    return _parse_ip_networks("AGY_TRUSTED_PROXIES")


def _normalize_ip(raw: str) -> IPAddr | None:
    """Parse raw IP string, stripping any %zone suffix and unwrapping IPv4-mapped IPv6 addresses."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip().split("%", 1)[0].strip()
    if not cleaned:
        return None
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


normalize_ip = _normalize_ip


def _validate_host_port(raw: str) -> tuple[str, int | None] | None:
    """Validate Host/netloc string with optional port, returning normalized (host, port) or None."""
    cand = (raw or "").strip()
    if not cand or "@" in cand or "/" in cand or "\\" in cand or any(c.isspace() for c in cand):
        return None
    if cand.startswith("["):
        end = cand.find("]")
        if end <= 1:
            return None
        inner, rest = cand[1:end], cand[end + 1:]
        if "%" in inner:
            return None
        try:
            addr = ipaddress.ip_address(inner)
        except ValueError:
            return None
        if addr.version != 6:
            return None
        port: int | None = None
        if rest:
            if not rest.startswith(":") or not rest[1:].isdigit():
                return None
            port = int(rest[1:])
            if not (1 <= port <= 65535):
                return None
        return f"[{addr.compressed}]", port
    m = _HOST_PORT_RE.fullmatch(cand)
    if not m:
        return None
    host = m.group(1).lower()
    if host.startswith((".", "-")) or host.endswith((".", "-")) or ".." in host:
        return None
    port = int(m.group(2)) if m.group(2) else None
    return (host, port) if (port is None or 1 <= port <= 65535) else None


def _format_origin(scheme: str, host: str, port: int | None) -> str:
    """Format canonical lowercase origin, omitting default port 80 for http and 443 for https."""
    is_default = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    host_part = host if (port is None or is_default) else f"{host}:{port}"
    return f"{scheme}://{host_part}"


def _is_trusted_proxy_peer(scope: Mapping[str, Any] | None) -> bool:
    """Return True if scope is None, peer IP is loopback, or peer IP matches AGY_TRUSTED_PROXIES."""
    if scope is None:
        return True
    if not isinstance(scope, Mapping):
        return False
    client = scope.get("client")
    if not isinstance(client, (tuple, list)) or not client:
        return False
    peer_ip = _normalize_ip(str(client[0] or ""))
    if peer_ip is None:
        return False
    return peer_ip.is_loopback or _ip_in_networks(peer_ip, parse_trusted_proxies())


def resolve_recovery_origin_and_https(headers: Any = None, scope: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Resolve request scheme, host, is_https, and expected_origin without WebAuthn RP/Origin env overrides."""
    trusted = _is_trusted_proxy_peer(scope)
    xfh = _get_header(headers, "x-forwarded-host").split(",", 1)[0].strip() if trusted else ""
    host_hdr = _get_header(headers, "host").strip()
    req_hp: tuple[str, int | None] | None = None
    for label, cand in (("X-Forwarded-Host", xfh), ("Host", host_hdr)):
        if cand:
            if (req_hp := _validate_host_port(cand)) is None:
                return {
                    "ok": False, "status": 400, "code": "INVALID_HOST",
                    "error": f"Invalid {label} header.", "proto": "http",
                    "is_https": False, "expected_origin": "",
                }
            break
    xfp = _get_header(headers, "x-forwarded-proto").split(",", 1)[0].strip().lower() if trusted else ""
    sc_scheme = str((scope or {}).get("scheme") or "").strip().lower() if isinstance(scope, Mapping) else ""
    proto = xfp if xfp in ("https", "http") else (sc_scheme if sc_scheme in ("https", "http") else "http")
    expected_origin = _format_origin(proto, req_hp[0], req_hp[1]) if req_hp else ""
    return {
        "ok": True, "status": 200, "code": "", "error": "",
        "proto": proto, "is_https": proto == "https", "expected_origin": expected_origin,
    }


def validate_recovery_origin_header(headers: Any, scope: Mapping[str, Any] | None = None) -> tuple[bool, int, str, str]:
    """Validate optional Origin header against request host/proto for recovery-password sessions."""
    raw_origin = _get_header(headers, "origin").strip()
    if not raw_origin:
        return True, 200, "", ""
    if "@" in raw_origin or any(c.isspace() for c in raw_origin):
        return False, 400, "INVALID_ORIGIN", "Invalid Origin header."
    parsed = urllib.parse.urlparse(raw_origin)
    scheme = parsed.scheme.lower()
    if (
        scheme not in ("http", "https")
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.params
        or parsed.query
        or parsed.fragment
        or "?" in raw_origin
        or "#" in raw_origin
    ):
        return False, 400, "INVALID_ORIGIN", "Invalid Origin header."
    if (hp := _validate_host_port(parsed.netloc)) is None:
        return False, 400, "INVALID_ORIGIN", "Invalid Origin header."
    ctx = resolve_recovery_origin_and_https(headers, scope=scope)
    if not ctx.get("ok"):
        return False, int(ctx.get("status") or 400), str(ctx.get("code") or "INVALID_HOST"), str(ctx.get("error") or "Invalid Host header.")
    expected_origin = str(ctx.get("expected_origin") or "")
    if not expected_origin or _format_origin(scheme, hp[0], hp[1]) != expected_origin:
        return False, 403, "ORIGIN_MISMATCH", "Origin header does not match request host."
    return True, 200, "", ""


def _ip_in_networks(addr: IPAddr, nets: list[IPNet]) -> bool:
    """Return True if addr belongs to any network in nets of matching IP version."""
    return any(addr.version == net.version and addr in net for net in nets)


def _decode_header_part(val: Any) -> str:
    if isinstance(val, (bytes, bytearray)):
        return bytes(val).decode("latin-1", errors="ignore")
    return str(val or "")


def _get_header(headers: Any, name: str) -> str:
    """Extract case-insensitive header value(s) from Mapping or ASGI raw header pairs."""
    if not headers:
        return ""
    target = name.lower()
    if isinstance(headers, Mapping):
        if hasattr(headers, "getlist"):
            vals = headers.getlist(target)
            return ", ".join(str(v).strip() for v in vals if str(v).strip())
        for k, v in headers.items():
            if _decode_header_part(k).strip().lower() == target:
                return _decode_header_part(v).strip()
        return ""
    parts: list[str] = []
    for item in headers:
        if isinstance(item, (tuple, list)) and len(item) >= 2:
            if _decode_header_part(item[0]).strip().lower() == target:
                if val := _decode_header_part(item[1]).strip():
                    parts.append(val)
    return ", ".join(parts)


def resolve_client_ip(headers: Any, scope: Mapping[str, Any] | None = None) -> tuple[str, bool]:
    """Resolve client IP from ASGI scope and proxy headers only when peer is in AGY_TRUSTED_PROXIES."""
    if not isinstance(scope, Mapping):
        return "", False
    client = scope.get("client")
    if not isinstance(client, (tuple, list)) or not client:
        return "", False
    peer_ip = _normalize_ip(str(client[0] or ""))
    if peer_ip is None:
        return "", False
    trusted_proxies = parse_trusted_proxies()
    if not _ip_in_networks(peer_ip, trusted_proxies):
        return str(peer_ip), False
    cf_ip = _normalize_ip(_get_header(headers, "cf-connecting-ip"))
    if cf_ip is not None:
        return str(cf_ip), True
    xff_ips = [ip for part in _get_header(headers, "x-forwarded-for").split(",") if (ip := _normalize_ip(part)) is not None]
    for ip in reversed(xff_ips):
        if not _ip_in_networks(ip, trusted_proxies):
            return str(ip), True
    return str(xff_ips[0] if xff_ips else peer_ip), True


def is_recovery_ip_allowed(headers: Any, scope: Mapping[str, Any] | None = None) -> tuple[bool, str]:
    """Return (True, ip_str) iff AGY_RECOVERY_ALLOWED_IPS is non-empty and resolved client IP matches."""
    allowed = parse_recovery_allowed_ips()
    ip_str, _ = resolve_client_ip(headers, scope)
    if not allowed or not ip_str:
        return False, ip_str
    addr = _normalize_ip(ip_str)
    if addr is not None and _ip_in_networks(addr, allowed):
        return True, str(addr)
    return False, ip_str


def is_password_login_allowed(headers: Any, scope: Mapping[str, Any] | None = None) -> bool:
    """Return True iff recovery password is configured and the resolved client IP is allowlisted."""
    return is_recovery_password_configured() and is_recovery_ip_allowed(headers, scope)[0]


def verify_recovery_password(candidate: str) -> bool:
    """Constant-time SHA-256 check for recovery password; rejects empty strings and nxl_* tokens."""
    if not isinstance(candidate, str) or not candidate or candidate.startswith("nxl_"):
        return False
    expected = _configured_recovery_hash()
    if not expected:
        return False
    cand_hash = hashlib.sha256(candidate.encode("utf-8")).hexdigest()
    return hmac.compare_digest(cand_hash, expected)


def derive_media_hmac_key(pass_hash_override: str | None = None) -> str:
    """Return active media HMAC key from pass_hash_override, cfg.PASS_HASH, or domain-separated secret."""
    override = (pass_hash_override or "").strip()
    if override:
        return override
    cfg_pass_hash = (getattr(cfg, "PASS_HASH", "") or "").strip()
    if cfg_pass_hash:
        return cfg_pass_hash
    seed = (
        (getattr(cfg, "PATH_SECRET", "") or "").strip()
        or (os.getenv("AGY_RECOVERY_PASSWORD_HASH") or "").strip()
        or (os.getenv("AGY_RECOVERY_PASSWORD") or "").strip()
    )
    if not seed:
        return ""
    return hmac.new(seed.encode("utf-8"), _MEDIA_HMAC_DOMAIN, hashlib.sha256).hexdigest()
