#!/usr/bin/env python3
"""agy_nexus.model_drift — Pure Model-Drift Finding Filtering & Status Normalization Helpers."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import re
from typing import Any

from agy_nexus.model_pricing import (
    classify_model_key_status,
    get_placeholder_map,
    is_model_sunset,
    resolve_rate_epoch,
)

_RATE_DRIFT_DETAIL_RE = re.compile(
    r"Catalog\s+\$(\d+(?:\.\d+)?)/\$(\d+(?:\.\d+)?)\s+vs\s+(?:\S+\s+)?\$(\d+(?:\.\d+)?)/\$(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_SUNSET_IDENTIFIER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "argon",
        re.compile(
            r"(?<![a-z0-9])(?:argon|m41[789]|gemini[-_\s]+(?:3|2\.5)[-_\s]+pro)(?![a-z0-9])",
            re.IGNORECASE,
        ),
    ),
    (
        "flash_3_8",
        re.compile(
            r"(?:(?<![a-z0-9])(?:flash[-_\s]+3[._-][68]|gemini[-_\s]+3[-_\s]+flash|m3(?:1[89]|2[0-2]))(?![a-z0-9])|(?<![a-z0-9.])3\.[68](?![a-z0-9.]))",
            re.IGNORECASE,
        ),
    ),
    (
        "gpt_oss_120b",
        re.compile(
            r"(?<![a-z0-9])gpt[-_\s]*oss[-_\s]*120b(?![a-z0-9])",
            re.IGNORECASE,
        ),
    ),
)


def is_sunset_identifier(raw_model: str, check_date: str | None = None) -> bool:
    """Return True only for explicit Nov-30 sunset IDs/aliases when retired on check_date."""
    raw_s = str(raw_model or "").strip()
    if not raw_s:
        return False
    ph_info = get_placeholder_map().get(raw_s.upper())
    if ph_info is not None:
        return is_model_sunset(ph_info["model_key"], check_date)
    for mk, pattern in _SUNSET_IDENTIFIER_PATTERNS:
        if pattern.search(raw_s):
            return is_model_sunset(mk, check_date)
    return False


def is_lagging_carbon_public_rate(
    model_key: str,
    epoch: dict[str, Any],
    pub_in_micros: int,
    pub_out_micros: int,
) -> bool:
    """Return True when promoted Carbon ($4/$20) meets a lagging $2/$10 public rate."""
    return (
        model_key == "carbon"
        and int(epoch.get("input_micros") or 0) == 4_000_000
        and int(epoch.get("output_micros") or 0) == 20_000_000
        and int(pub_in_micros) == 2_000_000
        and int(pub_out_micros) == 10_000_000
    )


def _resolve_drift_check_date(checked_at: str) -> str:
    """Extract YYYY-MM-DD from checked_at timestamp, falling back to today's local date."""
    cand = str(checked_at or "").strip()[:10]
    if cand:
        try:
            return date.fromisoformat(cand).isoformat()
        except ValueError:
            pass
    return datetime.now().strftime("%Y-%m-%d")


def _resolve_finding_model_key(finding: dict[str, Any]) -> tuple[str, bool]:
    """Resolve canonical model_key and mapped status flag from a drift finding payload."""
    raw_model = str(finding.get("model") or finding.get("model_key") or "").strip()
    if raw_model:
        head = raw_model.split("(", 1)[0].strip()
        if head:
            mk, mapped = classify_model_key_status(head)
            if mapped:
                return mk, True
        return classify_model_key_status(raw_model)
    detail = str(finding.get("detail") or "").strip()
    return classify_model_key_status(detail) if detail else ("hydrogen", False)


def _is_lagging_carbon_finding(
    finding: dict[str, Any],
    model_key: str,
    check_date: str,
    *,
    bg_dir: Path | None = None,
) -> bool:
    """Return True when a RATE_DRIFT finding matches a lagging $2/$10 public feed vs $4/$20 Carbon."""
    if model_key != "carbon":
        return False
    ftype = str(finding.get("type") or "").strip().upper()
    if ftype not in ("", "RATE_DRIFT"):
        return False
    m = _RATE_DRIFT_DETAIL_RE.search(str(finding.get("detail") or ""))
    if not m:
        return False
    try:
        cat_in = round(float(m.group(1)) * 1_000_000)
        cat_out = round(float(m.group(2)) * 1_000_000)
        pub_in = round(float(m.group(3)) * 1_000_000)
        pub_out = round(float(m.group(4)) * 1_000_000)
    except (TypeError, ValueError):
        return False
    if cat_in != 4_000_000 or cat_out != 20_000_000:
        return False
    ep = resolve_rate_epoch("carbon", check_date, bg_dir=bg_dir)
    return is_lagging_carbon_public_rate("carbon", ep, pub_in, pub_out)


def filter_drift_findings(
    findings: list[Any],
    check_date: str,
    *,
    bg_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Filter out sunset-model noise and Dec 1+ lagging public carbon $2/$10 findings."""
    kept: list[dict[str, Any]] = []
    for item in findings:
        if not isinstance(item, dict):
            continue
        raw_model = str(item.get("model") or item.get("model_key") or "").strip()
        detail = str(item.get("detail") or "").strip()
        if is_sunset_identifier(raw_model or detail, check_date):
            continue
        mk, mapped = _resolve_finding_model_key(item)
        if mapped and _is_lagging_carbon_finding(item, mk, check_date, bg_dir=bg_dir):
            continue
        kept.append(item)
    return kept


def normalize_drift_status(data: dict[str, Any], *, bg_dir: Path | None = None) -> dict[str, Any]:
    """Filter stale/sunset findings and normalize drift_count, status, and summary fields."""
    out = dict(data)
    raw_findings = out.get("findings") if isinstance(out.get("findings"), list) else []
    raw_status = str(out.get("status") or "")
    raw_drift_count = out.get("drift_count")
    check_date = _resolve_drift_check_date(str(out.get("checked_at") or ""))
    filtered = filter_drift_findings(raw_findings, check_date, bg_dir=bg_dir)
    out["findings"] = filtered
    out["drift_count"] = len(filtered)
    if raw_status == "DRIFT_DETECTED" and not filtered:
        out["status"] = "OK"
        out["summary"] = "0 drift findings (active catalog)"
    elif filtered and (len(filtered) != len(raw_findings) or raw_drift_count != len(filtered)):
        first_detail = str(filtered[0].get("detail") or filtered[0].get("model") or "").strip()
        out["summary"] = (
            f"{len(filtered)} drift finding(s): {first_detail}"
            if first_detail
            else f"{len(filtered)} drift finding(s)"
        )
    return out
