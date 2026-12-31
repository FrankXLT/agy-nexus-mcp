#!/usr/bin/env python3
"""agy_nexus.doorway_cidr_ledger — Doorway CIDR Ledger, Block State & Radar Payload Builder."""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import errno, ipaddress, json, os, re, tempfile, threading, time
from pathlib import Path
from typing import Any, Iterator

import agy_nexus.config as cfg
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.recovery_auth import extract_request_origin, is_lan_ip, mask_ip_or_cidr, normalize_cidr_for_ip, normalize_ip, parse_trusted_proxies

SCHEMA_VERSION, LEDGER_FILENAME, LOCK_FILENAME = 1, "doorway_cidr_ledger.json", "doorway_cidr_ledger.lock"
MAX_CIDRS, MAX_IPS_PER_CIDR, RETENTION_SECONDS, NEW_24H_SECONDS = 200, 64, 30.0 * 86400.0, 86400.0
_LEDGER_THREAD_LOCK = threading.Lock()
_NXL_RE = re.compile(r"nxl_[A-Za-z0-9._-]*", re.IGNORECASE)
_LEASE_ID_RE = re.compile(r"^(?:lease[-_][A-Za-z0-9]{4,24}|)$")
_HEX32_RE = re.compile(r"^[0-9a-fA-F]{32}$")
_FORBIDDEN_BLOCK_V4 = tuple(ipaddress.IPv4Network(c) for c in ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/4", "240.0.0.0/4"))
_FORBIDDEN_BLOCK_V6 = tuple(ipaddress.IPv6Network(c) for c in ("::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8"))
_V4_MAPPED_V6 = ipaddress.IPv6Network("::ffff:0:0/96")


def _scrub_nxl(value: Any, *, max_len: int = 160) -> str:
    """Scrub any nxl_ token fragments from value and normalize whitespace."""
    raw = value if isinstance(value, str) else ("" if value is None else str(value))
    cleaned = _NXL_RE.sub("[REDACTED]", raw).strip()
    return cleaned[:max_len] if max_len > 0 else cleaned


def _sanitize_lease_id(value: Any) -> str:
    """Return validated lease_id matching lease[-_][A-Za-z0-9]{4,24}, else empty string."""
    cleaned = _scrub_nxl(value, max_len=64)
    return cleaned if _LEASE_ID_RE.fullmatch(cleaned) else ""


def _iso_utc(epoch: float) -> str:
    """Format epoch seconds as compact UTC ISO-8601 string."""
    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _normalize_verdict(verdict: str) -> str:
    """Normalize doorway verdict string into 'approved', 'handshake', or 'denied'."""
    v = (verdict or "").strip().lower()
    if v in ("approved", "ok", "allow", "allowed", "pass"):
        return "approved"
    if v in ("handshake", "pending", "pending_approval", "pending_timeout", "lease_required"):
        return "handshake"
    return "denied"


def get_ledger_path() -> Path:
    """Return active doorway_cidr_ledger.json path under cfg.AGY_BG_DIR."""
    return Path(cfg.AGY_BG_DIR) / LEDGER_FILENAME


def normalize_cidr_input(raw: str, *, for_block: bool = False) -> str:
    """Validate and normalize an IP/CIDR into canonical /16..24 (IPv4) or /32..48 (IPv6) form."""
    cleaned = raw.strip() if isinstance(raw, str) else ""
    if not cleaned:
        raise ValueError("INVALID_CIDR")
    if "/" not in cleaned:
        if (addr := normalize_ip(cleaned)) is None:
            raise ValueError("INVALID_CIDR")
        net = ipaddress.ip_network(f"{addr}/{32 if addr.version == 4 else 128}", strict=False)
    else:
        try:
            net = ipaddress.ip_network(cleaned, strict=False)
        except ValueError as exc:
            raise ValueError("INVALID_CIDR") from exc
        if net.version == 6 and net.network_address.ipv4_mapped is not None and net.prefixlen >= 96:
            net = ipaddress.ip_network(f"{net.network_address.ipv4_mapped}/{net.prefixlen - 96}", strict=False)
    if for_block and net.version == 6 and net.prefixlen < 96 and net.overlaps(_V4_MAPPED_V6):
        raise ValueError("RFC1918_BLOCK_FORBIDDEN")
    if net.version == 4 and net.prefixlen > 24:
        net = net.supernet(new_prefix=24)
    elif net.version == 6 and net.prefixlen > 48:
        net = net.supernet(new_prefix=48)
    if for_block:
        if any(net.overlaps(f) for f in (_FORBIDDEN_BLOCK_V4 if net.version == 4 else _FORBIDDEN_BLOCK_V6)):
            raise ValueError("RFC1918_BLOCK_FORBIDDEN")
        if net.prefixlen < (16 if net.version == 4 else 32):
            raise ValueError("CIDR_TOO_BROAD")
    return str(net)


def classify_doorway_caller(doorway: str, country: str, is_lan: bool, outcome: str) -> str:
    """Classify a doorway traffic caller label using doorway, LAN status, and outcome."""
    dw = _scrub_nxl(doorway, max_len=32).lower()
    if _normalize_verdict(outcome) == "denied" and not is_lan:
        return "External Probe"
    if dw == "media":
        return "Signed Media"
    if dw == "web":
        return "Studio Web"
    if dw == "praxis":
        return "LAN Praxis" if is_lan else "Praxis Cloud"
    if dw == "nexus":
        return "LAN Nexus" if is_lan else "Gemini Cloud"
    return "LAN Client" if is_lan else ("External Client" if country in ("", "Unknown") else f"External ({_scrub_nxl(country, max_len=8)})")


def set_request_outcome(verdict: str, code: str = "", *, lease_id: str = "", doorway: str = "", caller: str = "") -> None:
    """Update active _MCP_REQUEST_CTX dict in-place with sanitized doorway outcome metadata."""
    ctx = cfg._MCP_REQUEST_CTX.get()
    if not isinstance(ctx, dict):
        return
    ctx["verdict"] = _normalize_verdict(verdict)
    if code:
        ctx["outcome_code"] = _scrub_nxl(code, max_len=64)
    if clean_lease_id := _sanitize_lease_id(lease_id):
        ctx["lease_id"] = clean_lease_id
    if doorway:
        ctx["doorway"] = _scrub_nxl(doorway, max_len=32).lower()
    if caller:
        ctx["caller"] = _scrub_nxl(caller, max_len=64)


def _empty_ledger() -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "updated_at": _iso_utc(time.time()), "cidrs": {}, "blocked_cidrs": {}, "untrusted_cf_peers": []}


def _read_ledger_unlocked(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return _empty_ledger()
    try:
        doc = json.loads(raw) if (raw := path.read_text(encoding="utf-8")).strip() else {}
    except (OSError, ValueError):
        return _empty_ledger()
    if not isinstance(doc, dict):
        return _empty_ledger()
    return {
        "schema_version": SCHEMA_VERSION, "updated_at": str(doc.get("updated_at") or _iso_utc(time.time())),
        "cidrs": doc.get("cidrs") if isinstance(doc.get("cidrs"), dict) else {},
        "blocked_cidrs": doc.get("blocked_cidrs") if isinstance(doc.get("blocked_cidrs"), dict) else {},
        "untrusted_cf_peers": [str(p) for p in doc["untrusted_cf_peers"] if isinstance(p, str)] if isinstance(doc.get("untrusted_cf_peers"), list) else [],
    }


def _atomic_write_ledger(path: Path, doc: dict[str, Any]) -> None:
    payload = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(prefix=".doorway_cidr_ledger.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            with suppress(OSError):
                os.fsync(fh.fileno())
            safe_fchmod_600(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        with suppress(OSError):
            os.unlink(tmp_name)
        raise


@contextmanager
def _locked_ledger(*, write: bool, auto_save: bool = True) -> Iterator[tuple[dict[str, Any], Path]]:
    path, lock_path = get_ledger_path(), get_ledger_path().with_name(LOCK_FILENAME)
    if path.is_symlink() or lock_path.is_symlink():
        raise OSError(errno.ELOOP, "Refusing symlinked doorway ledger path")
    if not write and not path.is_file():
        yield _empty_ledger(), path
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with suppress(OSError):
        os.chmod(path.parent, 0o700)
    fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+", encoding="utf-8") as lf:
        safe_fchmod_600(lf.fileno())
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            if path.is_symlink():
                raise OSError(errno.ELOOP, "Refusing symlinked doorway ledger file")
            doc = _read_ledger_unlocked(path)
            yield doc, path
            if write and auto_save:
                doc["updated_at"] = _iso_utc(time.time())
                _atomic_write_ledger(path, doc)
        finally:
            flock(lf.fileno(), LOCK_UN)


def _prune_ledger(doc: dict[str, Any], now_ts: float) -> None:
    """Enforce 30-day TTL, max 64 IPs per CIDR, and max 200 CIDRs (keeping blocked CIDRs)."""
    cutoff, cidrs, blocked = now_ts - RETENTION_SECONDS, doc.setdefault("cidrs", {}), doc.setdefault("blocked_cidrs", {})
    for cidr_key in list(cidrs.keys()):
        if not isinstance(rec := cidrs.get(cidr_key), dict):
            cidrs.pop(cidr_key, None)
            continue
        if isinstance(ips := rec.get("ips"), dict):
            for ip_k in [k for k, v in ips.items() if not isinstance(v, dict) or float(v.get("last_seen") or 0.0) < cutoff]:
                ips.pop(ip_k, None)
            if len(ips) > MAX_IPS_PER_CIDR:
                for drop_ip, _ in sorted(ips.items(), key=lambda kv: float(kv[1].get("last_seen") or 0.0))[: len(ips) - MAX_IPS_PER_CIDR]:
                    ips.pop(drop_ip, None)
        if float(rec.get("last_seen") or 0.0) < cutoff and cidr_key not in blocked:
            cidrs.pop(cidr_key, None)
    if len(cidrs) > MAX_CIDRS:
        non_blocked = sorted(((k, float(v.get("last_seen") or 0.0)) for k, v in cidrs.items() if k not in blocked), key=lambda kv: kv[1])
        for drop_cidr, _ in non_blocked[: max(0, len(cidrs) - MAX_CIDRS)]:
            cidrs.pop(drop_cidr, None)
        if len(cidrs) > MAX_CIDRS:
            for drop_cidr, _ in sorted(((k, float(v.get("last_seen") or 0.0)) for k, v in cidrs.items()), key=lambda kv: kv[1])[: len(cidrs) - MAX_CIDRS]:
                cidrs.pop(drop_cidr, None)


def _is_trusted_proxy_ip(ip_str: str, trusted_nets: list | None = None) -> bool:
    """Return True iff ip_str is a valid IP matching trusted_nets (default AGY_TRUSTED_PROXIES)."""
    addr, nets = normalize_ip(ip_str), (parse_trusted_proxies() if trusted_nets is None else trusted_nets)
    return addr is not None and any(addr.version == n.version and addr in n for n in nets)


def _filter_cidr_rec(rec: Mapping[str, Any], nets: list, *, mutate: bool = False) -> tuple[dict[str, Any] | None, int]:
    """Filter trusted-proxy IPs from a CIDR record, recalculating aggregate fields on partial removal."""
    raw_ips = rec.get("ips") if isinstance(rec.get("ips"), dict) else {}
    if not (drop := {k for k in raw_ips if _is_trusted_proxy_ip(k, nets)}):
        return (rec if isinstance(rec, dict) else dict(rec)), 0
    ips = {k: v for k, v in raw_ips.items() if k not in drop}
    if mutate:
        raw_ips.clear()
        raw_ips.update(ips)
    if not ips:
        return None, len(drop)
    out = rec if (mutate and isinstance(rec, dict)) else {**rec, "ips": ips}
    vals = [v for v in ips.values() if isinstance(v, Mapping)]
    fs, ls = [t for v in vals if (t := float(v.get("first_seen") or 0.0)) > 0.0], [t for v in vals if (t := float(v.get("last_seen") or 0.0)) > 0.0]
    out.update({
        "total_hits": sum(int(v.get("hits") or 0) for v in vals), "approved": sum(int(v.get("approved") or 0) for v in vals),
        "handshake": sum(int(v.get("handshake") or 0) for v in vals), "denied": sum(int(v.get("denied") or 0) for v in vals),
        "first_seen": min(fs) if fs else 0.0, "last_seen": max(ls) if ls else 0.0,
        "doorways": {dw: sum(int(v.get("hits") or 0) for v in vals if str(v.get("doorway") or "") == dw) for dw in {str(v.get("doorway") or "") for v in vals} if dw},
        "callers": {c: sum(int(v.get("hits") or 0) for v in vals if str(v.get("caller") or "") == c) for c in {str(v.get("caller") or "") for v in vals} if c},
    })
    return out, len(drop)


def prune_trusted_proxy_entries(trusted_nets: list | None = None) -> int:
    """Prune trusted-proxy IPs from ledger CIDRs and untrusted_cf_peers; never touches blocked_cidrs."""
    nets, removed = (parse_trusted_proxies() if trusted_nets is None else trusted_nets), 0
    try:
        with _LEDGER_THREAD_LOCK:
            if not get_ledger_path().is_file():
                return 0
            with _locked_ledger(write=True, auto_save=False) as (doc, path):
                cidrs = doc.get("cidrs") if isinstance(doc.get("cidrs"), dict) else {}
                for cidr_key in [k for k, v in cidrs.items() if isinstance(v, dict)]:
                    kept, count = _filter_cidr_rec(cidrs[cidr_key], nets, mutate=True)
                    removed += count
                    if kept is None:
                        cidrs.pop(cidr_key, None)
                peers = doc.get("untrusted_cf_peers") if isinstance(doc.get("untrusted_cf_peers"), list) else []
                kept_peers = [p for p in peers if isinstance(p, str) and not _is_trusted_proxy_ip(p.split("/", 1)[0], nets)]
                if (peers_changed := len(kept_peers) != len(peers)):
                    doc["untrusted_cf_peers"] = kept_peers
                if removed > 0 or peers_changed:
                    doc["updated_at"] = _iso_utc(time.time())
                    _atomic_write_ledger(path, doc)
    except OSError:
        return 0
    return removed


def record_doorway_event(
    origin: Mapping[str, Any] | None, *, doorway: str, verdict: str, code: str = "", lease_id: str = "", caller: str = "", now_ts: float | None = None,
) -> None:
    """Record a doorway access event into doorway_cidr_ledger.json (fail-open on disk OSError)."""
    if not isinstance(origin, Mapping) or (client_addr := normalize_ip(str(origin.get("client_ip") or ""))) is None:
        return
    client_ip, peer_addr = str(client_addr), normalize_ip(str(origin.get("peer_ip") or ""))
    cf_hint = f"{peer_addr}/{32 if peer_addr.version == 4 else 128}" if (origin.get("has_cf_header") and not origin.get("trusted_proxy") and peer_addr is not None and is_lan_ip(peer_addr)) else ""
    skip_cidr = _is_trusted_proxy_ip(client_ip, parse_trusted_proxies())
    cidr, ip_version, is_lan = normalize_cidr_for_ip(client_ip)
    if (skip_cidr and not cf_hint) or not cidr:
        return
    ts, norm_verdict = float(now_ts if now_ts is not None else time.time()), _normalize_verdict(verdict)
    dw, clean_code, clean_lease_id = _scrub_nxl(doorway, max_len=32).lower() or "nexus", _scrub_nxl(code, max_len=64), _sanitize_lease_id(lease_id)
    country, asn = _scrub_nxl(origin.get("country"), max_len=32) or ("LAN" if is_lan else "Unknown"), _scrub_nxl(origin.get("asn"), max_len=64) or ("Local RFC1918 Network" if is_lan else "Unknown")
    eff_caller = _scrub_nxl(caller, max_len=64) or classify_doorway_caller(dw, country, is_lan, norm_verdict)
    try:
        with _LEDGER_THREAD_LOCK, _locked_ledger(write=True) as (doc, _):
            if cf_hint:
                peers = [p for p in (doc.get("untrusted_cf_peers") or []) if isinstance(p, str) and p != cf_hint] if isinstance(doc.get("untrusted_cf_peers"), list) else []
                doc["untrusted_cf_peers"] = (peers + [cf_hint])[-5:]
            if skip_cidr:
                return
            cidrs = doc.setdefault("cidrs", {})
            if not isinstance(rec := cidrs.get(cidr), dict):
                rec = {"cidr": cidr, "ip_version": ip_version, "is_lan": is_lan, "country": country, "asn": asn, "first_seen": ts, "last_seen": ts, "total_hits": 0, "approved": 0, "handshake": 0, "denied": 0, "doorways": {}, "callers": {}, "ips": {}}
                cidrs[cidr] = rec
            rec["first_seen"], rec["last_seen"] = min(float(rec.get("first_seen") or ts), ts), max(float(rec.get("last_seen") or 0.0), ts)
            rec["country"] = country if (country and (country != "Unknown" or not rec.get("country"))) else rec.get("country")
            rec["asn"] = asn if (asn and (asn != "Unknown" or not rec.get("asn"))) else rec.get("asn")
            rec["total_hits"], rec[norm_verdict] = int(rec.get("total_hits") or 0) + 1, int(rec.get(norm_verdict) or 0) + 1
            dws, callers, ips = rec.setdefault("doorways", {}), rec.setdefault("callers", {}), rec.setdefault("ips", {})
            dws[dw], callers[eff_caller] = int(dws.get(dw) or 0) + 1, int(callers.get(eff_caller) or 0) + 1
            if not isinstance(ip_rec := ips.get(client_ip), dict):
                ip_rec = {"ip": client_ip, "hits": 0, "approved": 0, "handshake": 0, "denied": 0, "first_seen": ts, "last_seen": ts, "outcome": norm_verdict, "outcome_code": clean_code, "doorway": dw, "lease_id": clean_lease_id, "caller": eff_caller}
                ips[client_ip] = ip_rec
            ip_rec["hits"], ip_rec[norm_verdict] = int(ip_rec.get("hits") or 0) + 1, int(ip_rec.get(norm_verdict) or 0) + 1
            ip_rec["first_seen"], ip_rec["last_seen"] = min(float(ip_rec.get("first_seen") or ts), ts), max(float(ip_rec.get("last_seen") or 0.0), ts)
            ip_rec["outcome"], ip_rec["outcome_code"], ip_rec["doorway"], ip_rec["caller"] = norm_verdict, clean_code, dw, eff_caller
            if clean_lease_id:
                ip_rec["lease_id"] = clean_lease_id
            _prune_ledger(doc, ts)
    except OSError:
        return


def record_doorway_event_best_effort(
    origin: Mapping[str, Any] | None, *, doorway: str, verdict: str, code: str = "", lease_id: str = "", caller: str = "", now_ts: float | None = None,
) -> None:
    """Best-effort wrapper around record_doorway_event that suppresses all exceptions."""
    with suppress(Exception):
        record_doorway_event(origin, doorway=doorway, verdict=verdict, code=code, lease_id=lease_id, caller=caller, now_ts=now_ts)


def record_http_event(headers: Any, scope: Mapping[str, Any] | None, *, doorway: str, verdict: str, code: str = "", lease_id: str = "", caller: str = "") -> None:
    """Extract request origin and record a doorway HTTP event without raising."""
    with suppress(Exception):
        record_doorway_event(extract_request_origin(headers, scope=scope), doorway=doorway, verdict=verdict, code=code, lease_id=lease_id, caller=caller)


def record_unlock_outcome(raw_res: Any) -> Any:
    """Inspect unlock_sessions response, update active MCP request outcome, and return raw_res unchanged."""
    data: dict[str, Any] | None = raw_res if isinstance(raw_res, dict) else None
    if data is None and isinstance(raw_res, str) and raw_res.lstrip().startswith("{"):
        with suppress(Exception):
            if isinstance(parsed := json.loads(raw_res), dict):
                data = parsed
    if isinstance(data, dict):
        code, status_low = _scrub_nxl(data.get("code") or data.get("status") or "", max_len=64).upper(), _scrub_nxl(data.get("status") or "", max_len=32).lower()
        lease_id, ok_flag = _sanitize_lease_id(data.get("lease_id") or ""), data.get("ok")
        if code in ("PENDING_APPROVAL", "PENDING_TIMEOUT", "LEASE_REQUIRED") or status_low in ("pending", "pending_approval"):
            set_request_outcome("handshake", code or "PENDING_APPROVAL", lease_id=lease_id)
        elif code in ("LEASE_DENIED", "DENIED") or "DENIED" in code or (ok_flag is False and code):
            set_request_outcome("denied", code or "DENIED", lease_id=lease_id)
        elif ok_flag is True or code == "APPROVED" or status_low == "approved":
            set_request_outcome("approved", code or "OK", lease_id=lease_id)
    return raw_res


def attach_lease_origin(lease_record: dict[str, Any]) -> None:
    """Attach sanitized last_origin metadata from _MCP_REQUEST_CTX onto lease_record in-place."""
    if not isinstance(lease_record, dict) or not isinstance(ctx := cfg._MCP_REQUEST_CTX.get(), Mapping):
        return
    origin = ctx.get("origin") if isinstance(ctx.get("origin"), Mapping) else ctx
    cidr, is_lan = "", False
    if origin.get("client_ip"):
        cidr, _, is_lan = normalize_cidr_for_ip(str(origin.get("client_ip") or ""))
    elif origin.get("cidr"):
        with suppress(ValueError):
            cidr = normalize_cidr_input(str(origin.get("cidr") or ""), for_block=False)
            is_lan = is_lan_ip(ipaddress.ip_network(cidr, strict=False).network_address)
    if not cidr:
        return
    lease_record["last_origin"] = {
        "cidr": cidr, "masked_cidr": mask_ip_or_cidr(cidr),
        "country": _scrub_nxl(origin.get("country"), max_len=32) or ("LAN" if is_lan else "Unknown"),
        "asn": _scrub_nxl(origin.get("asn"), max_len=64) or ("Local RFC1918 Network" if is_lan else "Unknown"),
        "updated_at": round(time.time(), 3),
    }


def set_cidr_block_state(
    cidr: str, action: str, *, mode: str = "local_flagged", cf_item_id: str = "", note: str = "", now_ts: float | None = None,
) -> dict[str, Any]:
    """Atomically block or unblock a normalized CIDR in doorway_cidr_ledger.json."""
    if (norm_action := (action or "").strip().lower()) not in ("block", "unblock"):
        raise ValueError("INVALID_ACTION")
    norm_cidr = normalize_cidr_input(cidr, for_block=(norm_action == "block"))
    ts = float(now_ts if now_ts is not None else time.time())
    clean_mode, clean_cf_id, clean_note = _scrub_nxl(mode, max_len=32) or "local_flagged", _scrub_nxl(cf_item_id, max_len=128), _scrub_nxl(note, max_len=200)
    try:
        with _LEDGER_THREAD_LOCK, _locked_ledger(write=True) as (doc, _):
            blocked = doc.setdefault("blocked_cidrs", {})
            if norm_action == "block":
                prev = blocked.get(norm_cidr) if isinstance(blocked.get(norm_cidr), dict) else {}
                entry = {"cidr": norm_cidr, "mode": clean_mode, "cf_item_id": clean_cf_id, "note": clean_note, "blocked_at": float(prev.get("blocked_at") or ts), "updated_at": ts}
                blocked[norm_cidr] = entry
                return {"ok": True, "action": "block", "cidr": norm_cidr, "cf_blocked": True, "cf_mode": clean_mode, "cf_item_id": clean_cf_id, "entry": dict(entry)}
            removed = blocked.pop(norm_cidr, None)
            return {"ok": True, "action": "unblock", "cidr": norm_cidr, "cf_blocked": False, "removed": dict(removed) if isinstance(removed, dict) else None}
    except OSError:
        return {"ok": False, "action": norm_action, "cidr": norm_cidr, "error": "LEDGER_IO_ERROR"}


def get_blocked_cidr_entry(cidr: str) -> dict[str, Any] | None:
    """Return a copy of the blocked_cidrs record for cidr, or None if not blocked or invalid."""
    try:
        norm_cidr = normalize_cidr_input(cidr, for_block=False)
    except ValueError:
        return None
    try:
        with _LEDGER_THREAD_LOCK, _locked_ledger(write=False) as (doc, _):
            entry = doc.get("blocked_cidrs", {}).get(norm_cidr)
            return dict(entry) if isinstance(entry, dict) else None
    except OSError:
        return None


def _classify_cidr_outcome(approved: int, denied: int, total_hits: int, cf_blocked: bool) -> tuple[float, str]:
    ratio = round((approved / total_hits) * 100.0, 1) if total_hits > 0 else 0.0
    if cf_blocked:
        return ratio, "blocked"
    if denied > 0 and (ratio < 70.0 or denied >= approved):
        return ratio, "denied"
    return (ratio, "approved") if (ratio >= 94.0 and total_hits > 0) else (ratio, "handshake")


def _build_cidr_row(cidr_key: str, rec: Mapping[str, Any], blk: Mapping[str, Any] | None, ts: float) -> dict[str, Any]:
    net = ipaddress.ip_network(cidr_key, strict=False)
    is_lan = bool(rec.get("is_lan")) if "is_lan" in rec else is_lan_ip(net.network_address)
    first_ts = float(rec.get("first_seen") or (blk.get("blocked_at") if blk else 0.0) or 0.0)
    last_ts = float(rec.get("last_seen") or (blk.get("updated_at") if blk else 0.0) or first_ts)
    total_hits, approved, handshake, denied = int(rec.get("total_hits") or 0), int(rec.get("approved") or 0), int(rec.get("handshake") or 0), int(rec.get("denied") or 0)
    ratio, outcome = _classify_cidr_outcome(approved, denied, total_hits, blk is not None)
    doorways = {str(k): int(v) for k, v in sorted((rec.get("doorways") if isinstance(rec.get("doorways"), Mapping) else {}).items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0])))}
    raw_callers = rec.get("callers") if isinstance(rec.get("callers"), Mapping) else {}
    primary_caller = max(raw_callers.items(), key=lambda kv: (int(kv[1] or 0), str(kv[0])))[0] if raw_callers else ""
    valid_ips = sorted((v for v in (rec.get("ips") if isinstance(rec.get("ips"), Mapping) else {}).values() if isinstance(v, Mapping) and float(v.get("last_seen") or 0.0) >= (ts - RETENTION_SECONDS)), key=lambda v: (-int(v.get("hits") or 0), -float(v.get("last_seen") or 0.0), str(v.get("ip") or "")))
    ips_out = [{"slot": idx, "ip": str(r.get("ip") or ""), "masked_ip": mask_ip_or_cidr(str(r.get("ip") or "")), "hits": int(r.get("hits") or 0), "approved": int(r.get("approved") or 0), "handshake": int(r.get("handshake") or 0), "denied": int(r.get("denied") or 0), "minutes_ago": round(max(0.0, (ts - float(r.get("last_seen") or ts)) / 60.0), 1), "last_seen": _iso_utc(float(r.get("last_seen") or ts)), "outcome": _normalize_verdict(str(r.get("outcome") or "denied")), "outcome_code": _scrub_nxl(r.get("outcome_code"), max_len=64), "doorway": _scrub_nxl(r.get("doorway"), max_len=32), "lease_id": _sanitize_lease_id(r.get("lease_id")), "caller": _scrub_nxl(r.get("caller"), max_len=64)} for idx, r in enumerate(valid_ips, start=1)]
    return {
        "cidr": cidr_key, "masked_cidr": mask_ip_or_cidr(cidr_key), "ip_version": int(rec.get("ip_version") or net.version), "is_lan": is_lan, "is_new_24h": bool(first_ts > 0.0 and (ts - first_ts) <= NEW_24H_SECONDS and total_hits > 0),
        "is_suspect": (denied > 0 and ratio < 90.0) or (not is_lan and denied >= 3 and ratio < 94.0), "cf_blocked": blk is not None, "cf_mode": _scrub_nxl(blk.get("mode") if blk else "", max_len=32),
        "country": _scrub_nxl(rec.get("country"), max_len=32) or ("LAN" if is_lan else "Unknown"), "asn": _scrub_nxl(rec.get("asn"), max_len=64) or ("Local RFC1918 Network" if is_lan else "Unknown"),
        "first_seen": _iso_utc(first_ts) if first_ts > 0.0 else "", "last_seen": _iso_utc(last_ts) if last_ts > 0.0 else "", "minutes_ago": round(max(0.0, (ts - last_ts) / 60.0), 1) if last_ts > 0.0 else 0.0,
        "total_hits": total_hits, "approved": approved, "handshake": handshake, "denied": denied, "approval_ratio_pct": ratio, "outcome": outcome,
        "doorways": doorways, "primary_doorway": next(iter(doorways), ""), "primary_caller": _scrub_nxl(primary_caller, max_len=64), "ip_count": len(ips_out), "ips": ips_out,
    }


def build_cidr_radar_payload(*, now_ts: float | None = None, cf_configured: bool = False) -> dict[str, Any]:
    """Build the doorway_cidr_radar summary and CIDR lane payload from doorway_cidr_ledger.json."""
    ts = float(now_ts if now_ts is not None else time.time())
    cutoff, doc, trusted_nets = ts - RETENTION_SECONDS, _empty_ledger(), parse_trusted_proxies()
    with suppress(OSError), _LEDGER_THREAD_LOCK, _locked_ledger(write=False) as (loaded, _):
        doc = loaded
    cidrs_map = doc.get("cidrs") if isinstance(doc.get("cidrs"), dict) else {}
    blocked_map = doc.get("blocked_cidrs") if isinstance(doc.get("blocked_cidrs"), dict) else {}
    rows, seen_keys = [], set()
    for cidr_key, rec in cidrs_map.items():
        if not isinstance(rec, Mapping):
            continue
        blk = blocked_map.get(cidr_key) if isinstance(blocked_map.get(cidr_key), Mapping) else None
        filtered_rec, _ = _filter_cidr_rec(rec, trusted_nets, mutate=False)
        if filtered_rec is None and blk is None:
            continue
        filtered_rec = filtered_rec or {}
        if float(filtered_rec.get("last_seen") or 0.0) < cutoff and blk is None:
            continue
        seen_keys.add(cidr_key)
        rows.append(_build_cidr_row(cidr_key, filtered_rec, blk, ts))
    for blk_key, blk_rec in blocked_map.items():
        if blk_key not in seen_keys and isinstance(blk_rec, Mapping):
            rows.append(_build_cidr_row(blk_key, {}, blk_rec, ts))
    rows.sort(key=lambda r: (-int(r["ip_count"]), -int(r["total_hits"]), str(r["cidr"])))
    total_hits, total_approved = sum(int(r["total_hits"]) for r in rows), sum(int(r["approved"]) for r in rows)
    raw_peers = doc.get("untrusted_cf_peers") if isinstance(doc.get("untrusted_cf_peers"), list) else []
    hints = list(dict.fromkeys(f"{a}/{32 if a.version == 4 else 128}" for p in raw_peers if isinstance(p, str) and not _is_trusted_proxy_ip(p.split("/", 1)[0], trusted_nets) and (a := normalize_ip(p.split("/", 1)[0])) is not None and is_lan_ip(a)))[:5]
    return {
        "schema_version": SCHEMA_VERSION, "generated_at": round(ts, 3), "cf_configured": bool(cf_configured), "is_demo": False, "proxy_setup_hints": hints,
        "summary": {"observed_cidrs": len(rows), "unique_ips": sum(int(r["ip_count"]) for r in rows), "approval_ratio_pct": round((total_approved / total_hits) * 100.0, 1) if total_hits > 0 else 0.0, "new_external_24h": sum(1 for r in rows if not r["is_lan"] and r["is_new_24h"]), "unblocked_denied_cidrs": sum(1 for r in rows if not r["cf_blocked"] and (r["outcome"] == "denied" or r["is_suspect"])), "blocked_cidrs_count": sum(1 for r in rows if r["cf_blocked"])},
        "cidrs": rows,
    }


def overlay_cidr_radar_on_stats_bytes(raw_bytes: bytes, *, cf_configured: bool = False) -> bytes:
    """Attach doorway_cidr_radar to serialized JSON stats bytes; return raw_bytes untouched on error."""
    if not isinstance(raw_bytes, (bytes, bytearray)) or not raw_bytes:
        return bytes(raw_bytes) if isinstance(raw_bytes, bytearray) else raw_bytes
    raw = bytes(raw_bytes)
    try:
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            return raw
        payload["doorway_cidr_radar"] = build_cidr_radar_payload(cf_configured=cf_configured)
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    except Exception:
        return raw


def is_cf_sync_configured() -> bool:
    """Return True when CF_API_TOKEN and 32-hex CF_ACCOUNT_ID / CF_BLOCK_LIST_ID are configured."""
    token, account_id, list_id = (os.getenv("CF_API_TOKEN") or "").strip(), (os.getenv("CF_ACCOUNT_ID") or "").strip(), (os.getenv("CF_BLOCK_LIST_ID") or "").strip()
    return bool(token and _HEX32_RE.fullmatch(account_id) and _HEX32_RE.fullmatch(list_id))
