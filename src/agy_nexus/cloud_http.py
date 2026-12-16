#!/usr/bin/env python3
"""agy_nexus.cloud_http — DNS-safe pinned HTTPS client for the Google Gemini API.

Resolves DNS upfront, rejects private/loopback/link-local/multicast/reserved/unspecified
addresses, pins connections strictly to validated public IPs (preventing DNS rebinding)
while preserving TLS SNI and certificate verification, and blocks HTTP 3xx redirects.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
from typing import Any
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from agy_nexus.gemini_key import read_gemini_api_key
from agy_nexus.gemini_spend_latch import extract_http_error_detail

API_HOST = "https://generativelanguage.googleapis.com"
API_HOSTNAME = "generativelanguage.googleapis.com"
_MODEL_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,80}")


def _is_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return not (
        ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local
        or ip_obj.is_multicast or ip_obj.is_reserved or ip_obj.is_unspecified
    )


def validate_public_dns_ips(
    hostname: str = API_HOSTNAME, port: int = 443, resolve_dns: Any = None,
) -> list[str]:
    """Resolve `hostname` and return unique public IP strings, rejecting non-public or empty results."""
    clean_host = str(hostname or "").strip().rstrip(".").lower()
    if not clean_host:
        raise ValueError("Hostname must not be empty.")
    infos = resolve_dns(clean_host, port) if resolve_dns is not None else socket.getaddrinfo(clean_host, port, type=socket.SOCK_STREAM)
    if not infos:
        raise ValueError(f"DNS returned no addresses for {clean_host}.")
    resolved: list[str] = []
    for info in infos:
        ip_str = str(info[4][0]).split("%", 1)[0]
        if not _is_public_ip(ipaddress.ip_address(ip_str)):
            raise ValueError(f"Blocked non-public IP {ip_str} for {clean_host}.")
        if ip_str not in resolved:
            resolved.append(ip_str)
    if not resolved:
        raise ValueError(f"DNS returned no addresses for {clean_host}.")
    return resolved


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject HTTP 3xx redirects to prevent redirect SSRF bypasses."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:  # type: ignore[override]
        raise urllib.error.HTTPError(req.full_url, code, f"Gemini API redirect blocked ({code})", headers, fp)


def _make_pinned_https_handler(expected_host: str, pinned_ips: list[str]) -> urllib.request.HTTPSHandler:
    """Build an HTTPS handler pinned to `pinned_ips` while preserving TLS SNI and cert verification."""
    clean_expected = str(expected_host or "").strip("[]").rstrip(".").lower()
    ssl_ctx = ssl.create_default_context()

    def _connect(
        address: tuple[str, int],
        timeout: Any = socket._GLOBAL_DEFAULT_TIMEOUT,  # type: ignore[attr-defined]
        source_address: tuple[str, int] | None = None,
    ) -> socket.socket:
        req_host = str(address[0]).strip("[]").rstrip(".").lower()
        req_port = int(address[1])
        if req_host != clean_expected:
            raise OSError(f"Refusing unpinned host connection: {req_host!r}")
        last_exc: OSError | None = None
        for ip_addr in pinned_ips:
            try:
                return socket.create_connection((ip_addr, req_port), timeout, source_address)
            except OSError as exc:
                last_exc = exc
        raise last_exc or OSError(f"No validated IPs available for {clean_expected}")

    class _PinnedHTTPSConnection(http.client.HTTPSConnection):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._create_connection = _connect

    class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req: urllib.request.Request) -> Any:
            return self.do_open(_PinnedHTTPSConnection, req, context=ssl_ctx)

    return _PinnedHTTPSHandler()


def post_gemini_generate(
    model_id: str, payload: dict[str, Any], *, timeout_s: int = 140, resolve_dns: Any = None,
) -> dict[str, Any]:
    """POST JSON `payload` to Gemini `generateContent` using pinned public DNS IPs and no redirects."""
    if not isinstance(model_id, str) or not _MODEL_ID_RE.fullmatch(model_id):
        raise ValueError("Invalid Gemini model id.")
    parsed_host = urlsplit(API_HOST)
    if API_HOST != "https://generativelanguage.googleapis.com" or parsed_host.scheme != "https" or parsed_host.hostname != API_HOSTNAME:
        raise ValueError(f"Unsupported Gemini API host: {API_HOST!r}")
    pinned_ips = validate_public_dns_ips(API_HOSTNAME, 443, resolve_dns=resolve_dns)
    api_key = read_gemini_api_key()
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured or empty.")
    req = urllib.request.Request(
        f"{API_HOST}/v1beta/models/{model_id}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    opener = urllib.request.build_opener(
        _NoRedirectHandler(), urllib.request.ProxyHandler({}), _make_pinned_https_handler(API_HOSTNAME, pinned_ips),
    )
    try:
        with opener.open(req, timeout=timeout_s) as resp:  # noqa: S310 (fixed https host + pinned public IPs)
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        extract_http_error_detail(exc, api_key=api_key)
        raise
    if not isinstance(data, dict):
        raise ValueError("Invalid non-object generateContent response.")
    return data
