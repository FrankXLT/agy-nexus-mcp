#!/usr/bin/env python3
"""Fail-closed privacy scrubbers for Wave 5C Optimization Zones and row/effort cap metadata."""
from __future__ import annotations

import hashlib, hmac, math, re
from typing import Any, Iterable

_SHOWCASE_SALT = b"agy-nexus-v323-public-showcase"
_GENERIC_HOME_USERS = frozenset({"dev", "ubuntu", "app"})
_GENERIC_HOME_CHECK = _GENERIC_HOME_USERS | frozenset({"root", "user", "runner", "actions", "docker"})
_KNOWN_EFFORTS = frozenset({"", "L", "M", "H", "l", "m", "h", "low", "medium", "high", "xhigh", "minimal", "none", "auto", "default", "unknown"})
_BARE_HOME_RE = re.compile(r"(/(?:home|Users)/|[A-Za-z]:(?:/|\\{1,2})(?i:Users)(?:/|\\{1,2}))([A-Za-z0-9._-]+)(?![A-Za-z0-9._-])")
_BAD_HOST_LEAK_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?:(?!app-node\.local\b)[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.local|[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.(?:lan|ts\.net|home\.arpa))\b", re.I)
_RFC1918_RE = re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")
_UUID_EXACT_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_UUID_SCAN_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)

ALLOWED_CAP_SOURCES = frozenset({"frontmatter", "prose", "custom_none", "bundled_demo", "unknown", ""})
ALLOWED_SEVERITIES = frozenset({"high", "medium", "info", "target"})
ALLOWED_RULES = frozenset({"cap_overrun", "stall_knee", "tier_overlap", "dispatch_wait", "target_zone"})
ALLOWED_Y_BANDS = frozenset({"full", "upper", "lower", "centerline"})
ALLOWED_TSS_VIEW_KEYS = frozenset({"rows", "buckets", "top_handler_keys", "zones"})
ALLOWED_TSS_ROW_KEYS = frozenset({
    "key", "label", "active_peers", "peer_keys", "project_id", "p", "project_name", "pl",
    "conversation_id", "cid", "short_id", "title", "sl", "workspace",
    "target_limit", "cap_source", "is_dispatcher", "spawned_children",
})
_ZONE_FLOAT_BOUNDS = (
    ("y_min_s", -1_000_000.0, 1_000_000.0), ("y_max_s", -1_000_000.0, 1_000_000.0),
    ("y_min_ratio", 0.0, 1_000_000.0), ("y_max_ratio", 0.0, 1_000_000.0), ("base_sps", 0.0, 1_000_000.0),
)
_ZONE_BOOL_FIELDS = ("is_untimed",)
_ZONE_NONNEG_INT_FIELDS = (
    "in_bounds_s", "in_bounds_ratio", "timed_runs", "below_min_runs", "over_max_runs",
    "slow_pace_s_runs", "fast_pace_s_runs", "slow_pace_ratio_runs", "fast_pace_ratio_runs",
)

def _hmac6(raw: str) -> str:
    return hmac.new(_SHOWCASE_SALT, (raw or "").strip().lower().encode("utf-8"), hashlib.sha256).hexdigest()[:6]

def _safe_int(val: Any) -> int:
    if isinstance(val, bool) or val is None: return 0
    if isinstance(val, int): return val
    return int(val) if isinstance(val, float) and math.isfinite(val) else 0

def _safe_nonneg_int(val: Any) -> int:
    return max(0, _safe_int(val))

def _safe_num(val: Any, *, allow_none: bool = False) -> int | float | None:
    if val is None: return None if allow_none else 0
    if not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(val): return val
    return None if allow_none else 0

def _safe_zone_float(val: Any, *, lo: float = 0.0, hi: float = 1_000_000.0) -> float | None:
    if val is None or isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val): return None
    return round(min(hi, max(lo, float(val))), 6)

def scrub_zone_row_meta(entry: Any) -> None:
    """Sanitize Wave 5C target_limit, cap_source, is_dispatcher, and spawned_children in-place."""
    if not isinstance(entry, dict): return
    if "target_limit" in entry: entry["target_limit"] = _safe_num(entry["target_limit"], allow_none=True)
    if "cap_source" in entry:
        cs = str(entry["cap_source"] or "")
        entry["cap_source"] = cs if cs in ALLOWED_CAP_SOURCES else ""
    if "is_dispatcher" in entry: entry["is_dispatcher"] = bool(entry["is_dispatcher"])
    if "spawned_children" in entry: entry["spawned_children"] = _safe_int(entry["spawned_children"])
    for ek in ("efforts", "by_effort"):
        if isinstance(sub := entry.get(ek), dict):
            for ev in sub.values(): scrub_zone_row_meta(ev)
        elif isinstance(sub, list):
            for ev in sub: scrub_zone_row_meta(ev)

def _safe_effort_suffix(raw_eff: str) -> str:
    if not raw_eff: return ""
    return raw_eff if raw_eff in _KNOWN_EFFORTS else f"eff-{_hmac6(raw_eff)}"

def _scrub_zone_text(val: Any, dp: Any, scrub_dyn_ws: Any, raw_tokens: Iterable[tuple[str, str]] = ()) -> str:
    """Scrub zone free text fail-closed against UUIDs, paths, hosts, IPs, and secrets."""
    if not val: return ""
    out = str(val)
    if hasattr(dp, "scrub_text"): out = str(dp.scrub_text(out))
    if callable(scrub_dyn_ws): out = str(scrub_dyn_ws(out, dp))
    for raw_tok, alias_tok in raw_tokens:
        if raw_tok and len(raw_tok) >= 4 and raw_tok.lower() != alias_tok.lower():
            out = re.sub(rf"(?<![A-Za-z0-9_-]){re.escape(raw_tok)}(?![A-Za-z0-9_-])", lambda _m, a=alias_tok: a, out, flags=re.I)
    for sec in sorted((str(s) for s in (getattr(dp, "_secret_vals", ()) or ()) if len(str(s)) >= 6), key=len, reverse=True):
        out = re.sub(re.escape(sec), "showcase_token", out, flags=re.I) if len(sec) >= 8 else out.replace(sec, "showcase_token")
    if len(hu := str(getattr(dp, "_home_user", "") or "").strip()) >= 4 and hu.lower() not in _GENERIC_HOME_CHECK:
        out = re.sub(rf"\b{re.escape(hu)}\b", "dev", out, flags=re.I)
    out = _BAD_HOST_LEAK_RE.sub("app-node.local", out)
    out = _RFC1918_RE.sub(lambda m: m.group(0) if m.group(0) == "10.0.0.10" else "10.0.0.10", out)
    out = _BARE_HOME_RE.sub(
        lambda m: (f"/home/{m.group(2) if m.group(2) in _GENERIC_HOME_USERS else 'dev'}"
                   if m.group(1).startswith("/") else f"{m.group(1)}{m.group(2) if m.group(2) in _GENERIC_HOME_USERS else 'dev'}"),
        out,
    )
    return _UUID_SCAN_RE.sub(lambda m: f"id-{_hmac6(m.group(0))}", out)

def _scrub_zone_contributor(
    contrib: dict[str, Any], kind: str, dp: Any, scrub_dyn_ws: Any, pid_slugs: dict[str, str],
    maps: dict[str, dict[str, tuple[str, str]]], canon: frozenset[str], all_canon: frozenset[str], remap_fn: Any,
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """Scrub a zone contributor entry, keeping canonical role/model keys intact and aliasing others."""
    raw_ck, raw_cl = str(contrib.get("key") or ""), str(contrib.get("label") or "")
    c_base, c_eff = raw_ck.split("::", 1) if "::" in raw_ck else (raw_ck, "")
    safe_eff = _safe_effort_suffix(c_eff)
    proj_map = maps.get("projects", {}) if isinstance(maps, dict) else {}
    sess_map = maps.get("sessions", {}) if isinstance(maps, dict) else {}
    extra_toks: list[tuple[str, str]] = []
    if c_base in all_canon:
        ck_base, cl = c_base, _scrub_zone_text(raw_cl, dp, scrub_dyn_ws)
    elif c_base in proj_map or c_base in sess_map:
        ck_base, ml = (proj_map[c_base] if c_base in proj_map else sess_map[c_base])
        cl = _scrub_zone_text(ml, dp, scrub_dyn_ws) if ml else _scrub_zone_text(raw_cl, dp, scrub_dyn_ws, ((c_base, ck_base),))
        if c_base: extra_toks.append((c_base, cl or ck_base))
    else:
        c_kind = "projects" if (c_base.startswith("ws:") or c_base == "outside-of-project") else (
            (kind if kind in ("projects", "sessions") else "sessions") if _UUID_EXACT_RE.fullmatch(c_base) else kind
        )
        c_canon = canon if c_kind == kind else frozenset()
        c_lmap = maps.get(c_kind, {}) if isinstance(maps, dict) else {}
        ck_base, ml = remap_fn(c_base, raw_cl, c_kind, dp, scrub_dyn_ws, pid_slugs, c_lmap, c_canon)
        ck_base = ck_base or "other"
        cl = _scrub_zone_text(ml or "Other", dp, scrub_dyn_ws, ((c_base, ck_base),))
        if c_base: extra_toks.append((c_base, cl or ck_base))
    return {"key": f"{ck_base}::{safe_eff}" if safe_eff else ck_base, "label": cl, "runs": _safe_int(contrib.get("runs"))}, extra_toks

def scrub_task_size_zones(
    zones: Any, kind: str, dp: Any, scrub_dyn_ws: Any, pid_slugs: dict[str, str],
    maps: dict[str, dict[str, tuple[str, str]]], canon: frozenset[str], all_canon: frozenset[str], remap_fn: Any,
) -> list[dict[str, Any]]:
    """Depersonalize task_size_summary optimization zones fail-closed."""
    if not isinstance(zones, list): return []
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    lmap = maps.get(kind, {}) if isinstance(maps, dict) else {}
    for z in zones:
        if not isinstance(z, dict): continue
        raw_ek = str(z.get("entity_key") or "")
        raw_base, raw_eff = raw_ek.split("::", 1) if "::" in raw_ek else (raw_ek, "")
        safe_eff = _safe_effort_suffix(raw_eff)
        aliased_base, aliased_name = remap_fn(raw_base, "", kind, dp, scrub_dyn_ws, pid_slugs, lmap, canon)
        aliased_base = aliased_base or "other"
        aliased_ek = f"{aliased_base}::{safe_eff}" if safe_eff else aliased_base
        severity = raw_sev if (raw_sev := str(z.get("severity") or "")) in ALLOWED_SEVERITIES else "info"
        rule = raw_rule if (raw_rule := str(z.get("rule") or "")) in ALLOWED_RULES else "other"
        y_band = raw_yb if (raw_yb := str(z.get("y_band") or "")) in ALLOWED_Y_BANDS else "full"
        raw_tokens: list[tuple[str, str]] = [(raw_base, aliased_name or aliased_base)] if (raw_base and raw_base not in all_canon) else []
        contribs: list[dict[str, Any]] = []
        if isinstance(z.get("contributors"), list):
            for c in z["contributors"]:
                if not isinstance(c, dict): continue
                sc, c_toks = _scrub_zone_contributor(c, kind, dp, scrub_dyn_ws, pid_slugs, maps, canon, all_canon, remap_fn)
                contribs.append(sc); raw_tokens.extend(c_toks)
        x_min, x_max = _safe_num(z.get("x_min"), allow_none=True), _safe_num(z.get("x_max"), allow_none=True)
        span_sfx = f":{int(x_min)}-{int(x_max)}" if rule == "tier_overlap" and x_min is not None and x_max is not None else ""
        zid = f"{kind}:{aliased_ek}:{severity}:{rule}{span_sfx}"
        if zid in seen_ids:
            n = 2
            while f"{zid}:{n}" in seen_ids: n += 1
            zid = f"{zid}:{n}"
        seen_ids.add(zid)
        zone_out: dict[str, Any] = {
            "id": zid, "entity_key": aliased_ek, "severity": severity, "rule": rule,
            "label": _scrub_zone_text(z.get("label"), dp, scrub_dyn_ws, raw_tokens),
            "x_min": x_min, "x_max": x_max,
            "y_band": y_band, "affected_runs": _safe_int(z.get("affected_runs")), "total_runs": _safe_int(z.get("total_runs")),
            "share_pct": _safe_num(z.get("share_pct"), allow_none=False), "contributors": contribs,
            "lever": _scrub_zone_text(z.get("lever"), dp, scrub_dyn_ws, raw_tokens),
            "evidence": _scrub_zone_text(z.get("evidence"), dp, scrub_dyn_ws, raw_tokens),
        }
        for fk, lo_b, hi_b in _ZONE_FLOAT_BOUNDS:
            if fk in z: zone_out[fk] = _safe_zone_float(z[fk], lo=lo_b, hi=hi_b)
        for lo_k, hi_k in (("y_min_s", "y_max_s"), ("y_min_ratio", "y_max_ratio")):
            if zone_out.get(lo_k) is not None and zone_out.get(hi_k) is not None and zone_out[lo_k] > zone_out[hi_k]:
                zone_out[hi_k] = zone_out[lo_k]
        for bk in _ZONE_BOOL_FIELDS:
            if bk in z: zone_out[bk] = z[bk] if isinstance(z[bk], bool) else False
        for ik in _ZONE_NONNEG_INT_FIELDS:
            if ik in z: zone_out[ik] = _safe_nonneg_int(z[ik])
        out.append(zone_out)
    return out
