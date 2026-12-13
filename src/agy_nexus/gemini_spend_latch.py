#!/usr/bin/env python3
"""agy_nexus.gemini_spend_latch — HTTP 429 Spend-Cap Latch & PST monthly spend helpers."""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any
import urllib.error
from zoneinfo import ZoneInfo

from agy_nexus.gemini_key import read_gemini_api_key
from agy_nexus.hygiene import scrub_nxl_text

PST = ZoneInfo("America/Los_Angeles")
MAX_BODY_BYTES = 8192
MAX_DETAIL_CHARS = 300

_SPEND_CAP_RE = re.compile(
    r"(?:"
    r"spend(?:ing)?[\s_-]*(?:cap|limit)"
    r"|monthly[\s_-]*(?:cap|limit|spend|budget|quota)"
    r"|billing[\s_-]*(?:cap|limit|quota|hard[\s_-]*limit)"
    r"|budget[\s_-]*(?:cap|exceeded|exhausted)"
    r"|quota[\s_-]*exceeded.*(?:billing|spend|monthly)"
    r")",
    re.IGNORECASE,
)
_RATE_LIMIT_RE = re.compile(
    r"(?:per\s+minute|requests\s+per\s+minute|tokens\s+per\s+minute|\brpm\b|\btpm\b|too\s+many\s+requests)",
    re.IGNORECASE,
)
_QUERY_TOKEN_RE = re.compile(r"([?&](?:key|api_key|token|access_token|auth)=)[^&\s\"'<>]+", re.IGNORECASE)
_AUTH_HDR_RE = re.compile(r"(bearer\s+|x-goog-api-key\s*[:=]\s*)[^\s,;\"'<>]+", re.IGNORECASE)
_GOOGLE_KEY_RE = re.compile(r"AIza[A-Za-z0-9_-]{8,}")
_HOME_PATH_RE = re.compile(r"/(?:home/(?!dev(?:/|$))|Users/)[A-Za-z0-9_.-]+(?=/|$|[\s:,)'\"\]])")


def _scrub_raw_secrets(text: str, *, api_key: str = "") -> str:
    """Scrub API keys, lease tokens, auth headers, query secrets, and home paths while preserving newlines."""
    if not text:
        return ""
    scrubbed = text
    secrets: set[str] = set()
    if api_key and api_key.strip():
        secrets.add(api_key.strip())
    with contextlib.suppress(Exception):
        env_key = read_gemini_api_key().strip()
        if env_key:
            secrets.add(env_key)
    for secret in sorted(secrets, key=len, reverse=True):
        scrubbed = scrubbed.replace(secret, "[REDACTED]")
    scrubbed = scrub_nxl_text(scrubbed)
    scrubbed = _QUERY_TOKEN_RE.sub(r"\1[REDACTED]", scrubbed)
    scrubbed = _AUTH_HDR_RE.sub(r"\1[REDACTED]", scrubbed)
    scrubbed = _GOOGLE_KEY_RE.sub("[REDACTED]", scrubbed)
    home_candidates: set[str] = set()
    with contextlib.suppress(Exception):
        home = Path.home()
        for p in (home, home.resolve()):
            hp = str(p).rstrip("/")
            if hp and hp != "/home/dev":
                home_candidates.add(hp)
    for hp in sorted(home_candidates, key=len, reverse=True):
        scrubbed = re.sub(re.escape(hp) + r"(?=/|$|[\s:,)'\"\]])", "~", scrubbed)
    return _HOME_PATH_RE.sub("~", scrubbed)


def redact_error_detail(raw_text: Any, *, api_key: str = "") -> str:
    """Scrub secrets and home paths from `raw_text`, collapsing whitespace into a single trimmed line."""
    text = "" if raw_text is None else str(raw_text)
    scrubbed = _scrub_raw_secrets(text, api_key=api_key)
    return re.sub(r"\s+", " ", scrubbed).strip()


def next_monthly_pst_reset_epoch(now_ts: float) -> tuple[float, str]:
    """Return (utc_epoch, iso_utc_str) for next 1st-of-month 00:00:00 America/Los_Angeles."""
    dt = datetime.fromtimestamp(float(now_ts), tz=PST)
    year, month = (dt.year + 1, 1) if dt.month == 12 else (dt.year, dt.month + 1)
    nxt_utc = datetime(year, month, 1, 0, 0, 0, tzinfo=PST).astimezone(timezone.utc)
    return nxt_utc.timestamp(), nxt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_cached_http_body(exc: BaseException, *, api_key: str = "") -> str:
    cached = getattr(exc, "_agy_cached_body", None)
    if isinstance(cached, str):
        scrubbed_cached = _scrub_raw_secrets(cached, api_key=api_key)
        if scrubbed_cached != cached:
            with contextlib.suppress(Exception):
                setattr(exc, "_agy_cached_body", scrubbed_cached)
        return scrubbed_cached
    if not (isinstance(exc, urllib.error.HTTPError) or hasattr(exc, "read")):
        return ""
    raw: Any = b""
    try:
        raw = exc.read(MAX_BODY_BYTES)  # type: ignore[attr-defined]
    except TypeError:
        with contextlib.suppress(Exception):
            raw = exc.read()  # type: ignore[attr-defined]
    except Exception:
        raw = b""
    if isinstance(raw, (bytes, bytearray)):
        body = bytes(raw[:MAX_BODY_BYTES]).decode("utf-8", errors="replace")
    else:
        body = raw[:MAX_BODY_BYTES] if isinstance(raw, str) else ""
    body = _scrub_raw_secrets(body, api_key=api_key)
    with contextlib.suppress(Exception):
        setattr(exc, "_agy_cached_body", body)
    return body


def extract_http_error_detail(exc: BaseException, *, api_key: str = "") -> tuple[str, str]:
    """Extract (code, detail<=300) from HTTPError or generic exception without draining streams twice."""
    raw_code = getattr(exc, "code", None) if getattr(exc, "code", None) is not None else getattr(exc, "status_code", None)
    code = str(raw_code).strip() if raw_code is not None and str(raw_code).strip() else ""
    body, parts = _read_cached_http_body(exc, api_key=api_key), []

    def add_part(val: Any) -> None:
        sv = str(val or "").strip()
        if sv and sv not in parts:
            parts.append(sv)

    if body:
        parsed: Any = None
        with contextlib.suppress(ValueError, TypeError):
            parsed = json.loads(body)
        if isinstance(parsed, dict):
            err = parsed.get("error") if isinstance(parsed.get("error"), dict) else parsed
            if not code and err.get("code") is not None:
                code = str(err.get("code")).strip()
            for key in ("status", "message"):
                add_part(err.get(key))
            if isinstance(err.get("details"), list):
                for item in err["details"]:
                    if isinstance(item, dict):
                        for dk in ("reason", "message"):
                            add_part(item.get(dk))
                    else:
                        add_part(item)
        if not parts:
            add_part(body)
    exc_str = str(exc).strip()
    if exc_str and exc_str not in " | ".join(parts):
        parts.append(exc_str)
    if code and not re.search(rf"\b{re.escape(code)}\b", " ".join(parts)):
        parts.insert(0, f"HTTP {code}")
    return code, redact_error_detail(" | ".join(parts), api_key=api_key)[:MAX_DETAIL_CHARS]


def is_spend_cap_429(code: Any, detail: str = "") -> bool:
    """True only for HTTP 429 responses carrying an explicit spend/monthly/billing cap signal."""
    text = detail or ""
    if str(code or "").strip() != "429" and not re.search(r"\b429\b", text):
        return False
    if _SPEND_CAP_RE.search(text):
        return True
    return False if _RATE_LIMIT_RE.search(text) else False


def active_spend_cap_latch(ledger: dict[str, Any], now_ts: float) -> dict[str, Any] | None:
    """Return active spend-cap latch copy if unexpired, else pop stale/expired latch and return None."""
    latch = ledger.get("spend_cap_latch")
    if not isinstance(latch, dict) or not latch.get("active"):
        ledger.pop("spend_cap_latch", None)
        return None
    try:
        reset_ep = float(latch.get("reset_epoch") or 0)
    except (TypeError, ValueError):
        reset_ep = 0.0
    if math.isfinite(reset_ep) and float(now_ts) < reset_ep:
        for field in ("reason", "detail"):
            val = latch.get(field)
            if isinstance(val, str):
                clean = redact_error_detail(val)
                if clean != val:
                    latch[field] = clean
        return dict(latch)
    ledger.pop("spend_cap_latch", None)
    return None


def compute_pst_month_spend_micros(ledger: dict[str, Any], now_ts: float) -> int:
    """Sum settled ledger entry micros within the current PST calendar month [1st 00:00 PST, now_ts]."""
    now = float(now_ts)
    dt = datetime.fromtimestamp(now, tz=PST)
    month_start = datetime(dt.year, dt.month, 1, 0, 0, 0, tzinfo=PST).timestamp()
    total = 0
    for entry in ledger.get("entries") or ():
        if not isinstance(entry, dict) or isinstance(entry.get("ts"), bool) or entry.get("ts") is None:
            continue
        try:
            ts = float(entry["ts"])
        except (TypeError, ValueError):
            continue
        if math.isfinite(ts) and month_start <= ts <= now:
            with contextlib.suppress(TypeError, ValueError):
                total += max(0, int(entry.get("micros") or 0))
    return total


def set_spend_cap_latch(
    ledger: dict[str, Any], now_ts: float, *, detail: str = "", source: str = "",
    model_key: str = "", kind: str = "", code: Any = 429, api_key: str = "",
) -> dict[str, Any]:
    """Persist an active monthly PST spend-cap latch on `ledger` and return a copy."""
    now = float(now_ts)
    reset_ep, reset_iso = next_monthly_pst_reset_epoch(now)
    month_micros = compute_pst_month_spend_micros(ledger, now)
    clean_detail = redact_error_detail(detail, api_key=api_key)[:MAX_DETAIL_CHARS]
    latch: dict[str, Any] = {
        "active": True, "code": str(code if code is not None else 429).strip() or "429",
        "reason": clean_detail or "HTTP 429 spend cap reached", "detail": clean_detail,
        "source": str(source or "").strip(), "model_key": str(model_key or "").strip(), "kind": str(kind or "").strip(),
        "latched_at_epoch": round(now, 3), "latched_at": datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reset_epoch": round(reset_ep, 3), "reset_time": reset_iso,
        "pst_month_spend_micros": month_micros, "pst_month_spend_usd": round(month_micros / 1_000_000, 4),
    }
    ledger["spend_cap_latch"] = latch
    return dict(latch)


def clear_spend_cap_latch(ledger: dict[str, Any]) -> bool:
    """Remove any spend-cap latch from `ledger`; return True if one was present."""
    had = bool(ledger.get("spend_cap_latch"))
    ledger.pop("spend_cap_latch", None)
    return had
