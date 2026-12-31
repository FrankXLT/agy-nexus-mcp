#!/usr/bin/env python3
"""agy_nexus.dual_leases — Pure helpers for dual coexisting standing & timed per-product leases."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
import hashlib
import ipaddress, math
import re
import secrets
from typing import Any

ALLOWED_LEASE_SCOPES: tuple[str, ...] = ("read_only", "read_write", "read_handoff")
DEFAULT_REVISIT_SECONDS = 3600


def normalize_lease_scope(scope: str | None) -> str:
    """Normalize a lease scope string to a valid member of `ALLOWED_LEASE_SCOPES`."""
    sc = scope.strip() if isinstance(scope, str) else ""
    return sc if sc in ALLOWED_LEASE_SCOPES else "read_only"


def is_discovery_lease(rec: Mapping[str, Any] | None) -> bool:
    """Return True iff `rec` is an unpinned discovery lease (not yet mounted to a project)."""
    if not isinstance(rec, Mapping):
        return False
    return bool(rec.get("discovery")) and not bool(rec.get("mounted")) and not str(rec.get("project_id") or "").strip()


def is_mounted_lease(rec: Mapping[str, Any] | None) -> bool:
    """Return True iff `rec` is a non-empty lease bound/mounted to a target project."""
    return isinstance(rec, Mapping) and bool(rec) and not is_discovery_lease(rec)


def scope_satisfies(lease_scope: str, required_scope: str, *, standing: bool = False) -> bool:
    """Return True if a lease with `lease_scope` and `standing` satisfies `required_scope`."""
    req = str(required_scope or "").strip()
    if req in ("", "read_only"):
        return True
    if standing:
        return False
    lease_sc = normalize_lease_scope(lease_scope)
    if req in ("mutating_timed", "read_write"):
        return lease_sc in ("read_write", "read_handoff")
    if req == "read_handoff":
        return lease_sc == "read_handoff"
    return lease_sc == req


def lease_tier(scope: str, *, standing: bool) -> str:
    """Return canonical lease tier label (`standing_read_only`, `timed_write`, or `timed_read`)."""
    if standing:
        return "standing_read_only"
    if normalize_lease_scope(scope) in ("read_write", "read_handoff"):
        return "timed_write"
    return "timed_read"


def _extract_session_ids(rec: dict[str, Any]) -> set[str]:
    """Collect all non-empty session IDs referenced by a lease record."""
    sids: set[str] = set()
    sid = str(rec.get("session_id") or "").strip()
    if sid:
        sids.add(sid)
    raw_sids = rec.get("session_ids")
    if isinstance(raw_sids, list):
        for item in raw_sids:
            clean = str(item or "").strip()
            if clean:
                sids.add(clean)
    return sids


def find_coexisting_standing_lease(
    leases: list[dict[str, Any]],
    expired_rec: dict[str, Any],
    now_ts: float,
    *,
    target_project_id: str = "",
) -> dict[str, Any] | None:
    """Find an unrevoked standing `read_only` lease sharing the same project as `expired_rec`."""
    _ = now_ts
    if not isinstance(expired_rec, dict):
        return None
    exp_pid = str(expired_rec.get("project_id") or "").strip()
    t_pid = str(target_project_id or "").strip()
    if not exp_pid or (t_pid and t_pid != exp_pid):
        return None
    exp_label = str(expired_rec.get("chat_label") or "").strip()
    exp_sids = _extract_session_ids(expired_rec)
    candidates: list[tuple[tuple[int, int, int, float], dict[str, Any]]] = []
    for rec in leases:
        if not isinstance(rec, dict) or rec.get("revoked") or not bool(rec.get("standing")):
            continue
        if normalize_lease_scope(rec.get("scope")) != "read_only":
            continue
        if str(rec.get("project_id") or "").strip() != exp_pid:
            continue
        cand_label = str(rec.get("chat_label") or "").strip()
        cand_sids = _extract_session_ids(rec)
        sess_match = 1 if (exp_sids and cand_sids and bool(exp_sids & cand_sids)) else 0
        label_match = 1 if (exp_label and cand_label and cand_label == exp_label) else 0
        any_match = 1 if (sess_match or label_match) else 0
        candidates.append(((any_match, sess_match, label_match, float(rec.get("created_at") or 0.0)), rec))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def sanitize_dual_lease_fields(
    rec: dict[str, Any],
    *,
    fallback_from: dict[str, Any] | None = None,
    fallback_reason: str = "",
) -> dict[str, Any]:
    """Enrich sanitized lease output with dual-lease tier, discovery mode, and optional fallback metadata."""
    standing = bool(rec.get("standing", False))
    sc = normalize_lease_scope(rec.get("scope"))
    is_disc = is_discovery_lease(rec)
    fields: dict[str, Any] = {
        "standing": standing,
        "tier": lease_tier(sc, standing=standing),
        "read_only_standing": standing,
        "discovery": bool(rec.get("discovery", False)),
        "mounted": is_mounted_lease(rec),
        "lease_mode": "discovery" if is_disc else "pinned",
    }
    if fallback_from is not None:
        fields["fallback_used"] = True
        fields["fallback_from_lease_id"] = str(fallback_from.get("lease_id") or "")
        fields["fallback_from_code"] = str(fallback_reason or "")
    return fields

_RAW_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b|(?<![A-Za-z0-9:/])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![A-Za-z0-9:/])", re.I)

def _clean_origin_str(val: Any, *, mode: str = "text") -> str:
    """Normalize an origin text/CIDR field, stripping raw IPs and nxl_ tokens."""
    s = str(val or "").strip()[:64]
    if not s or "nxl_" in s.lower(): return ""
    if mode == "cidr":
        try: net = ipaddress.ip_network(s, strict=False) if "/" in s else None
        except ValueError: return ""
        return str(net)[:64] if (net is not None and net.prefixlen < net.max_prefixlen) else ""
    if mode == "masked": return "" if ("/" not in s or s.endswith(("/32", "/128"))) else s
    return "" if _RAW_IP_RE.search(s) else s


def _sanitize_last_origin(raw: Any) -> dict[str, Any] | None:
    """Extract sanitized last_origin summary fields when cidr or masked_cidr is present."""
    if not isinstance(raw, dict): return None
    cidr, masked = _clean_origin_str(raw.get("cidr"), mode="cidr"), _clean_origin_str(raw.get("masked_cidr"), mode="masked")
    if not cidr and not masked: return None
    u, upd = raw.get("updated_at"), 0.0
    if not isinstance(u, bool) and u is not None:
        try:
            upd = float(u)
        except (TypeError, ValueError):
            if isinstance(u, str) and (s := u.strip()):
                try:
                    upd = datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
                except (ValueError, OverflowError):
                    upd = 0.0
    return {"cidr": cidr, "masked_cidr": masked, "country": _clean_origin_str(raw.get("country")), "asn": _clean_origin_str(raw.get("asn")), "updated_at": upd if math.isfinite(upd) else 0.0}


def sanitize_lease_summary(
    rec: dict[str, Any],
    now_ts: float,
    *,
    fallback_from: dict[str, Any] | None = None,
    fallback_reason: str = "",
    default_revisit_s: int = DEFAULT_REVISIT_SECONDS,
) -> dict[str, Any]:
    """Return non-secret lease summary handling both standing and timed lease records."""
    lid, sid = str(rec.get("lease_id") or ""), str(rec.get("session_id") or "")
    standing, revoked = bool(rec.get("standing", False)), bool(rec.get("revoked", False))
    exp = None if standing else float(rec.get("expires_at") or 0.0)
    rev_exp = None if standing else float(rec.get("revisit_expires_at") or 0.0)
    revisit_s = 0 if standing else int(rec.get("revisit_window_s") or default_revisit_s)
    raw_sids = rec.get("session_ids")
    sids = [str(x).strip() for x in raw_sids if str(x).strip()] if isinstance(raw_sids, list) else ([sid] if sid else [])
    if sid and sid not in sids:
        sids.insert(0, sid)
    out: dict[str, Any] = {
        "lease_id": lid,
        "token_prefix": str(rec.get("token_prefix") or ""),
        "project_id": str(rec.get("project_id") or ""),
        "project_name": str(rec.get("project_name") or ""),
        "session_id": sid,
        "short_session_id": str(rec.get("short_session_id") or sid[:8]),
        "session_ids": sids,
        "scope": normalize_lease_scope(rec.get("scope")),
        "chat_label": str(rec.get("chat_label") or (f"Chat {lid[-6:]}" if lid else "")),
        "duration_hours": 0 if standing else int(rec.get("duration_hours") or 4),
        "revisit_window_s": revisit_s,
        "revisit_seconds": revisit_s,
        "created_at": float(rec.get("created_at") or 0.0),
        "last_seen_at": float(rec.get("last_seen_at") or 0.0),
        "expires_at": exp,
        "revisit_expires_at": rev_exp,
        "remaining_max_s": None if standing else (0 if revoked else max(0, int(round(float(exp) - now_ts)))),
        "remaining_revisit_s": None if standing else (0 if revoked else max(0, int(round(float(rev_exp) - now_ts)))),
        "handoff_id": str(rec.get("handoff_id") or ""),
        "match_code": str(rec.get("match_code") or ""),
        "revoked": revoked,
    }
    out.update(sanitize_dual_lease_fields(rec, fallback_from=fallback_from, fallback_reason=fallback_reason))
    if (ws_path := str(rec.get("workspace_path") or "").strip()):
        out["workspace_path"] = ws_path
    if (origin := _sanitize_last_origin(rec.get("last_origin"))) is not None:
        out["last_origin"] = origin
    return out


def check_lease_record_usable(
    rec: dict[str, Any] | None,
    now_ts: float,
    required_scope: str = "",
    *,
    require_session: bool = False,
) -> dict[str, Any] | None:
    """Return error dict if lease record is missing, revoked, expired, unmounted, or lacks `required_scope`."""
    if rec is None:
        return {"ok": False, "code": "LEASE_NOT_FOUND", "error": "Session lease token not recognized."}
    if rec.get("revoked"):
        return {"ok": False, "code": "LEASE_REVOKED", "error": "Session lease has been revoked."}
    is_standing = bool(rec.get("standing"))
    if not is_standing:
        if not (now_ts < float(rec.get("expires_at") or 0.0)):
            return {"ok": False, "code": "LEASE_EXPIRED", "error": "Session lease maximum duration expired."}
        if not (now_ts < float(rec.get("revisit_expires_at") or 0.0)):
            return {"ok": False, "code": "LEASE_REVISIT_EXPIRED", "error": "Session lease revisit window expired."}
    req_sc, lease_sc = str(required_scope or "").strip(), normalize_lease_scope(rec.get("scope"))
    if is_discovery_lease(rec) and req_sc not in ("", "read_only"):
        return {
            "ok": False,
            "code": "LEASE_NOT_MOUNTED",
            "error": "Unpinned discovery lease is read-only; mount a target project/session first before requesting write or handoff access.",
        }
    if require_session and not is_standing and not is_discovery_lease(rec) and not _extract_session_ids(rec):
        return {"ok": False, "code": "LEASE_SCOPE_MISMATCH", "error": "Mounted project lease has no bound session_id."}
    if not scope_satisfies(lease_sc, req_sc, standing=is_standing):
        return {"ok": False, "code": "LEASE_SCOPE_DENIED", "error": f"Lease scope '{lease_sc}' does not satisfy required scope '{req_sc}'."}
    return None


def bind_discovery_lease_in_place(
    rec: dict[str, Any],
    *,
    project_id: str,
    session_id: str = "",
    project_name: str = "",
    workspace_path: str = "",
    now_ts: float,
    default_revisit_s: int = DEFAULT_REVISIT_SECONDS,
) -> dict[str, Any] | None:
    """Mount an unpinned discovery lease in-place or verify an already-mounted lease matches target."""
    if (err := check_lease_record_usable(rec, now_ts, "read_only")):
        return err
    pid, sid, clean_ws = str(project_id or "").strip(), str(session_id or "").strip(), str(workspace_path or "").strip()
    if not pid:
        return {"ok": False, "code": "LEASE_INVALID_ARGS", "error": "project_id is required."}
    is_standing = bool(rec.get("standing"))
    if not is_discovery_lease(rec):
        bound_pid = str(rec.get("project_id") or "").strip()
        if bound_pid != pid:
            return {
                "ok": False,
                "code": "LEASE_SCOPE_MISMATCH",
                "error": f"Lease already mounted to project={bound_pid!r}; cannot hop across projects.",
            }
        bound_sids = _extract_session_ids(rec)
        if not is_standing and (sid or bound_sids) and sid not in bound_sids:
            bound_sid = str(rec.get("session_id") or "").strip()
            return {
                "ok": False,
                "code": "LEASE_SCOPE_MISMATCH",
                "error": f"Lease already mounted to project={bound_pid!r} session={bound_sid[:8]!r}; cannot switch sessions.",
            }
    else:
        rec["project_id"] = pid
        rec["project_name"] = str(project_name or pid).strip()
        rec["session_id"] = sid
        rec["short_session_id"] = sid[:8] if sid else ""
        rec["session_ids"] = [sid] if sid else []
        rec["scope"] = "read_only"
        rec["mounted"] = True
        rec["mounted_at"] = now_ts
        if clean_ws:
            rec["workspace_path"] = clean_ws
    rec["last_seen_at"] = now_ts
    if not is_standing:
        revisit_w = int(rec.get("revisit_window_s") or default_revisit_s)
        rec["revisit_expires_at"] = min(float(rec.get("expires_at") or 0.0), now_ts + revisit_w)
    return None


def build_lease_record(
    *,
    project_id: str,
    session_id: str,
    project_name: str,
    scope: str,
    chat_label: str,
    handoff_id: str,
    standing: bool,
    dur_h: int,
    revisit_w: int,
    now_ts: float,
    match_code: str = "",
    discovery: bool = False,
    mounted: bool | None = None,
    workspace_path: str = "",
) -> tuple[str, dict[str, Any]]:
    """Construct `(raw_token, record_dict)` for a standing, timed, or discovery session lease."""
    raw_token, lease_id = f"nxl_{secrets.token_urlsafe(24)}", f"lease-{secrets.token_hex(6)}"
    clean_label = re.sub(r"[\r\n\t]+", " ", str(chat_label or "")).strip()[:80].strip() or f"Chat {lease_id[-6:]}"
    clean_code = re.sub(r"[\r\n\t]+", " ", str(match_code or "")).strip()[:8].strip()
    is_disc = bool(discovery)
    eff_pid, eff_pname, eff_sid = str(project_id or "").strip(), str(project_name or "").strip(), str(session_id or "").strip()
    clean_ws = str(workspace_path or "").strip()
    eff_mounted = (not is_disc) if mounted is None else bool(mounted)
    eff_scope = "read_only" if standing else normalize_lease_scope(scope)
    if is_disc and not eff_mounted:
        eff_pid, eff_pname, eff_sid, short_sid, sids, eff_scope, clean_ws = "", "", "", "", [], "read_only", ""
    else:
        short_sid = eff_sid[:8] if eff_sid else ""
        sids = [eff_sid] if eff_sid else []
    max_duration_s = 0 if standing else dur_h * 3600
    eff_revisit_w = 0 if standing else max(60, min(max_duration_s, revisit_w))
    expires_at = None if standing else (now_ts + max_duration_s)
    revisit_expires_at = None if standing else min(float(expires_at), now_ts + eff_revisit_w)
    record: dict[str, Any] = {
        "lease_id": lease_id,
        "token_digest": hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        "token_prefix": f"{raw_token[:10]}...",
        "project_id": eff_pid,
        "project_name": eff_pname,
        "session_id": eff_sid,
        "short_session_id": short_sid,
        "session_ids": sids,
        "scope": eff_scope,
        "standing": standing,
        "discovery": is_disc,
        "mounted": bool(eff_mounted),
        "chat_label": clean_label,
        "duration_hours": 0 if standing else dur_h,
        "max_duration_s": max_duration_s,
        "revisit_window_s": eff_revisit_w,
        "handoff_id": str(handoff_id or "").strip(),
        "match_code": clean_code,
        "created_at": now_ts,
        "last_seen_at": now_ts,
        "expires_at": expires_at,
        "revisit_expires_at": revisit_expires_at,
        "revoked": False,
        "revoked_at": None,
        "revoked_reason": "",
    }
    if clean_ws:
        record["workspace_path"] = clean_ws
    return raw_token, record


def mutate_lease_record(
    rec: dict[str, Any],
    now_ts: float,
    *,
    duration_hours: int | None = None,
    revisit_seconds: int | None = None,
    scope: str | None = None,
    standing: bool | None = None,
    defaults: dict[str, int] | None = None,
    allowed_hours: tuple[int, ...] = (1, 2, 4, 8, 12),
    allowed_revisit_s: tuple[int, ...] = (900, 1800, 3600, 7200, 14400),
) -> dict[str, Any] | None:
    """Mutate an active lease record's duration, revisit window, scope, or standing mode in place."""
    if rec.get("revoked"):
        return {"ok": False, "code": "LEASE_REVOKED", "error": "Session lease has been revoked."}
    was_standing = bool(rec.get("standing", False))
    if not was_standing:
        if now_ts >= float(rec.get("expires_at") or 0.0):
            return {"ok": False, "code": "LEASE_EXPIRED", "error": "Session lease maximum duration expired."}
        if now_ts >= float(rec.get("revisit_expires_at") or 0.0):
            return {"ok": False, "code": "LEASE_REVISIT_EXPIRED", "error": "Session lease revisit window expired."}
    if scope is not None:
        if not isinstance(scope, str) or scope.strip() not in ALLOWED_LEASE_SCOPES:
            raise ValueError(f"scope must be one of {ALLOWED_LEASE_SCOPES}, got {scope!r}.")
    if duration_hours is not None:
        if isinstance(duration_hours, bool) or not isinstance(duration_hours, int) or duration_hours not in allowed_hours:
            raise ValueError(f"duration_hours must be one of {allowed_hours}, got {duration_hours!r}.")
    if revisit_seconds is not None:
        if isinstance(revisit_seconds, bool) or not isinstance(revisit_seconds, int) or revisit_seconds not in allowed_revisit_s:
            raise ValueError(f"revisit_seconds must be one of {allowed_revisit_s}, got {revisit_seconds!r}.")
    if standing is not None and not isinstance(standing, bool):
        raise ValueError("standing must be a boolean.")
    target_standing = was_standing if standing is None else bool(standing)
    target_scope = normalize_lease_scope(rec.get("scope")) if scope is None else normalize_lease_scope(scope)
    if target_standing and target_scope != "read_only":
        raise ValueError("Standing leases only allow scope='read_only'.")
    if is_discovery_lease(rec) and target_scope != "read_only":
        raise ValueError("Unpinned discovery leases only allow scope='read_only' until mounted.")
    if target_standing:
        rec.update({
            "standing": True, "scope": "read_only", "duration_hours": 0, "max_duration_s": 0,
            "revisit_window_s": 0, "expires_at": None, "revisit_expires_at": None,
        })
        return None
    if duration_hours is not None:
        dur_h = duration_hours
        expires_at = now_ts + dur_h * 3600
    elif was_standing:
        dur_h = int((defaults or {}).get("max_duration_hours") or 4)
        expires_at = now_ts + dur_h * 3600
    else:
        dur_h = int(rec.get("duration_hours") or 4)
        expires_at = float(rec.get("expires_at") or 0.0)
    max_duration_s = dur_h * 3600
    if revisit_seconds is not None:
        raw_rev = revisit_seconds
    elif was_standing:
        raw_rev = int((defaults or {}).get("revisit_seconds") or DEFAULT_REVISIT_SECONDS)
    else:
        raw_rev = int(rec.get("revisit_window_s") or DEFAULT_REVISIT_SECONDS)
    eff_rev = max(60, min(max_duration_s, raw_rev))
    revisit_expires_at = min(float(expires_at), now_ts + eff_rev)
    rec.update({
        "standing": False, "scope": target_scope, "duration_hours": dur_h, "max_duration_s": max_duration_s,
        "revisit_window_s": eff_rev, "expires_at": float(expires_at),
        "revisit_expires_at": float(revisit_expires_at), "last_seen_at": now_ts,
    })
    return None


def resolve_standing_fallback(
    leases: list[dict[str, Any]],
    expired_rec: dict[str, Any] | None,
    err: dict[str, Any],
    now_ts: float,
    *,
    target_project_id: str = "",
    required_scope: str = "",
    touch: bool = True,
    allow_standing_fallback: bool = True,
) -> tuple[dict[str, Any] | None, bool]:
    """Return `(fallback_response, mutated)` when an expired timed lease falls back to standing."""
    req_sc = str(required_scope or "").strip()
    if (
        expired_rec is None
        or not allow_standing_fallback
        or err.get("code") not in ("LEASE_EXPIRED", "LEASE_REVISIT_EXPIRED")
        or req_sc not in ("", "read_only")
    ):
        return None, False
    fb = find_coexisting_standing_lease(leases, expired_rec, now_ts, target_project_id=target_project_id)
    if fb is None:
        return None, False
    if touch:
        fb["last_seen_at"] = now_ts
    fb_code, fb_lid = str(err["code"]), str(expired_rec.get("lease_id") or "")
    return {
        "ok": True,
        "lease": sanitize_lease_summary(fb, now_ts, fallback_from=expired_rec, fallback_reason=fb_code),
        "fallback_used": True,
        "fallback_from_lease_id": fb_lid,
        "fallback_from_code": fb_code,
    }, touch
