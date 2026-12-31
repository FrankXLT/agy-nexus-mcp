#!/usr/bin/env python3
"""Deterministic synthetic doorway_cidr_radar fixture builder, scrubber, and leak assertion helper."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

DEFAULT_DEMO_NOW_TS = 1798740000.0

_FORBIDDEN_KEYS: frozenset[str] = frozenset({"model", "target_model", "llm", "agent", "token_digest"})
_MODEL_TOKEN_RE = re.compile(r"(?<![A-Za-z])(?:carbon|neon|hydrogen|helium|opus|sonnet)(?![A-Za-z])", re.I)
_RFC1918_RE = re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")

_BLOCK_SPECS: tuple[dict[str, Any], ...] = (
    {
        "cidr": "198.51.100.0/24", "masked_cidr": "198.51.•••.0/24", "ip_version": 4, "is_lan": False,
        "country": "US", "asn": "AS64512", "primary_doorway": "nexus", "primary_caller": "Gemini Cloud",
        "outcome": "approved", "tone": "emerald", "approval_ratio_pct": 97.6,
        "total_hits": 250, "approved": 244, "handshake": 4, "denied": 2,
        "is_new_24h": False, "is_suspect": False, "cf_blocked": False, "cf_mode": "",
        "ips": [f"198.51.100.{n}" for n in range(11, 23)],
        "lease_ids": [f"lease-demo100{i}" for i in range(1, 7)],
        "outcome_codes": ["200_OK"],
        "recencies_min": [0.4, 0.8, 2.5, 4.8, 9.0, 14.5, 28.0, 55.0, 90.0, 140.0, 210.0, 280.0],
    },
    {
        "cidr": "192.0.2.0/24", "masked_cidr": "192.0.•••.0/24", "ip_version": 4, "is_lan": False,
        "country": "US", "asn": "AS64513", "primary_doorway": "web", "primary_caller": "Studio Web",
        "outcome": "handshake", "tone": "amber", "approval_ratio_pct": 84.0,
        "total_hits": 50, "approved": 42, "handshake": 8, "denied": 0,
        "is_new_24h": True, "is_suspect": False, "cf_blocked": False, "cf_mode": "",
        "ips": [f"192.0.2.{n}" for n in range(31, 36)],
        "lease_ids": ["lease-demo2001", "lease-demo2002"],
        "outcome_codes": ["202_HANDSHAKE", "200_OK"],
        "recencies_min": [12.0, 48.0, 180.0, 720.0, 1900.0],
    },
    {
        "cidr": "fd00:10::/48", "masked_cidr": "fd00:10:•••::/48", "ip_version": 6, "is_lan": True,
        "country": "LAN", "asn": "Local LAN Network", "primary_doorway": "praxis", "primary_caller": "LAN Praxis",
        "outcome": "approved", "tone": "emerald", "approval_ratio_pct": 100.0,
        "total_hits": 45, "approved": 45, "handshake": 0, "denied": 0,
        "is_new_24h": False, "is_suspect": False, "cf_blocked": False, "cf_mode": "",
        "ips": ["fd00:10::11", "fd00:10::12", "fd00:10::13"],
        "lease_ids": ["lease-demo3001", "lease-demo3002"],
        "outcome_codes": ["200_OK"],
        "recencies_min": [0.6, 18.0, 95.0],
    },
    {
        "cidr": "203.0.113.0/24", "masked_cidr": "203.0.•••.0/24", "ip_version": 4, "is_lan": False,
        "country": "NL", "asn": "AS64514", "primary_doorway": "nexus", "primary_caller": "External Probe",
        "outcome": "denied", "tone": "crimson", "approval_ratio_pct": 18.2,
        "total_hits": 22, "approved": 4, "handshake": 0, "denied": 18,
        "is_new_24h": True, "is_suspect": True, "cf_blocked": False, "cf_mode": "",
        "ips": [f"203.0.113.{n}" for n in range(51, 54)],
        "lease_ids": [],
        "outcome_codes": ["403_FORBIDDEN", "LEASE_DENIED", "405_METHOD"],
        "recencies_min": [3.0, 85.0, 420.0],
    },
    {
        "cidr": "2001:db8:42::/48", "masked_cidr": "2001:db8:•••::/48", "ip_version": 6, "is_lan": False,
        "country": "SG", "asn": "AS64515", "primary_doorway": "nexus", "primary_caller": "External Probe",
        "outcome": "blocked", "tone": "slate", "approval_ratio_pct": 0.0,
        "total_hits": 14, "approved": 0, "handshake": 0, "denied": 14,
        "is_new_24h": False, "is_suspect": True, "cf_blocked": True, "cf_mode": "cloudflare_synced",
        "ips": ["2001:db8:42::8", "2001:db8:42::9"],
        "lease_ids": [],
        "outcome_codes": ["CF_BLOCKED"],
        "recencies_min": [4800.0, 18000.0],
    },
)


def _iso_utc(epoch: float) -> str:
    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mask_ip(ip_addr: str, ip_version: int) -> str:
    if ip_version == 6:
        parts = [p for p in ip_addr.split(":") if p]
        return f"{':'.join(parts[:2])}:•••:{parts[-1] if parts else ''}"
    parts = ip_addr.split(".")
    return f"{parts[0]}.{parts[1]}.•••.{parts[3]}" if len(parts) == 4 else "•••"


def _dist_counts(total: int, n_ips: int, idx: int) -> int:
    base, rem = divmod(total, n_ips)
    return base + (1 if idx < rem else 0)


def _build_block_entry(spec: dict[str, Any], base_ts: float) -> dict[str, Any]:
    ips_list, leases, outcomes, recencies = spec["ips"], spec["lease_ids"], spec["outcome_codes"], spec["recencies_min"]
    n_ips = len(ips_list)
    ip_rows = []
    for idx, ip_addr in enumerate(ips_list):
        rec_min = float(recencies[idx])
        seen_ts = base_ts - rec_min * 60.0
        ap = _dist_counts(spec["approved"], n_ips, idx)
        hs = _dist_counts(spec["handshake"], n_ips, idx)
        dn = _dist_counts(spec["denied"], n_ips, idx)
        ip_rows.append({
            "slot": idx + 1, "ip": ip_addr, "masked_ip": _mask_ip(ip_addr, spec["ip_version"]),
            "hits": ap + hs + dn, "approved": ap, "handshake": hs, "denied": dn,
            "minutes_ago": rec_min, "last_seen": _iso_utc(seen_ts),
            "outcome": spec["outcome"], "outcome_code": outcomes[idx % len(outcomes)],
            "doorway": spec["primary_doorway"], "lease_id": leases[idx % len(leases)] if leases else "",
            "caller": spec["primary_caller"],
        })
    min_rec, max_rec = min(recencies), max(recencies)
    return {
        "cidr": spec["cidr"], "masked_cidr": spec["masked_cidr"], "ip_version": spec["ip_version"],
        "is_lan": spec["is_lan"], "is_new_24h": spec["is_new_24h"], "is_suspect": spec["is_suspect"],
        "cf_blocked": spec["cf_blocked"], "cf_mode": spec["cf_mode"],
        "country": spec["country"], "asn": spec["asn"],
        "first_seen": _iso_utc(base_ts - max_rec * 60.0), "last_seen": _iso_utc(base_ts - min_rec * 60.0),
        "minutes_ago": min_rec, "total_hits": spec["total_hits"],
        "approved": spec["approved"], "handshake": spec["handshake"], "denied": spec["denied"],
        "approval_ratio_pct": spec["approval_ratio_pct"], "outcome": spec["outcome"], "tone": spec["tone"],
        "doorways": {spec["primary_doorway"]: spec["total_hits"]},
        "primary_doorway": spec["primary_doorway"], "primary_caller": spec["primary_caller"],
        "lease_ids": list(leases), "ip_count": len(ip_rows), "ips": ip_rows,
    }


def build_synthetic_cidr_radar(now_ts: float | None = None) -> dict[str, Any]:
    """Build a deterministic, depersonalized synthetic doorway_cidr_radar payload for showcase exports."""
    base_ts = float(DEFAULT_DEMO_NOW_TS if now_ts is None else now_ts)
    cidrs = [_build_block_entry(spec, base_ts) for spec in _BLOCK_SPECS]
    total_hits = sum(c["total_hits"] for c in cidrs)
    total_approved = sum(c["approved"] for c in cidrs)
    summary = {
        "observed_cidrs": len(cidrs),
        "unique_ips": sum(c["ip_count"] for c in cidrs),
        "approval_ratio_pct": round((total_approved / total_hits) * 100.0, 1) if total_hits > 0 else 0.0,
        "new_external_24h": sum(1 for c in cidrs if not c["is_lan"] and c["is_new_24h"]),
        "unblocked_denied_cidrs": sum(1 for c in cidrs if not c["cf_blocked"] and c["outcome"] == "denied"),
        "blocked_cidrs_count": sum(1 for c in cidrs if c["cf_blocked"]),
    }
    return {"schema_version": 1, "generated_at": base_ts, "cf_configured": False, "is_demo": True, "summary": summary, "cidrs": cidrs}


def scrub_bundle_cidr_radar(bundle: dict[str, Any], *, now_ts: float | None = None) -> dict[str, Any]:
    """Replace any bundle['doorway_cidr_radar'] with the deterministic synthetic demo radar."""
    if not isinstance(bundle, dict):
        return bundle
    out = dict(bundle)
    out["doorway_cidr_radar"] = build_synthetic_cidr_radar(now_ts)
    return out


def _scan_cidr_text(text: str, path: str, findings: list[str]) -> None:
    if "nxl_" in text.lower():
        findings.append(f"token_prefix_leak@{path}")
    for ip in _RFC1918_RE.findall(text):
        if ip != "10.0.0.10":
            findings.append(f"rfc1918_ip_leak:{ip}@{path}")
    if m := _MODEL_TOKEN_RE.search(text):
        findings.append(f"model_token_leak:{m.group(0).lower()}@{path}")


def assert_no_cidr_leaks(obj: Any) -> None:
    """Fail closed if doorway_cidr_radar contains forbidden keys, nxl_ tokens, RFC1918 IPs, or model names."""
    target = obj["doorway_cidr_radar"] if isinstance(obj, dict) and "doorway_cidr_radar" in obj else obj
    findings: list[str] = []
    stack: list[tuple[Any, str]] = [(target, "doorway_cidr_radar")]
    while stack:
        cur, path = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                k_str = str(k)
                if k_str.lower() in _FORBIDDEN_KEYS:
                    findings.append(f"forbidden_key:{k_str}@{path}")
                _scan_cidr_text(k_str, f"{path}.{k_str}(key)", findings)
                stack.append((v, f"{path}.{k_str}"))
        elif isinstance(cur, list):
            for idx, item in enumerate(cur):
                stack.append((item, f"{path}[{idx}]"))
        elif isinstance(cur, str):
            _scan_cidr_text(cur, path, findings)
    if findings:
        raise ValueError("CIDR radar privacy check failed: " + ", ".join(dict.fromkeys(findings)))
