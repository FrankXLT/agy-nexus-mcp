#!/usr/bin/env python3
"""agy_nexus.lease_requests — Remote 1:1:1 Lease Approval Request Store & Wait Coordinator."""
from __future__ import annotations

from contextlib import contextmanager, suppress
import errno, fcntl, json, os, re, secrets, shutil, threading, time
from pathlib import Path
from typing import Any, Iterator

import agy_nexus.config as cfg
import agy_nexus.session_leases as session_leases
from agy_nexus.hygiene import scrub_nxl_text, scrub_nxl_tokens
from agy_nexus.session_leases import LeaseStoreError, _ensure_bg_dir, _resolve_bg_dir, _write_mode_600

REQUESTS_FILENAME = "lease_requests.json"
REQUESTS_LOCK_FILENAME = "lease_requests.lock"
REQUEST_TTL_SECONDS = 1800.0
MAX_PENDING_REQUESTS = 5
DEFAULT_WAIT_SECONDS = 25.0
MATCH_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
MAX_STORED_REQUESTS = 50
_FALLBACK_LEASE_SCOPES: tuple[str, ...] = ("read_only", "read_write", "read_handoff")

_WAIT_LOCK = threading.Lock()
_WAITERS: dict[str, dict[str, Any]] = {}

def _allowed_lease_scopes() -> tuple[str, ...]:
    """Return allowed lease scopes, including `read_write` even before `session_leases` reloads."""
    raw = tuple(getattr(session_leases, "ALLOWED_LEASE_SCOPES", ()) or ())
    return tuple(dict.fromkeys([*raw, *_FALLBACK_LEASE_SCOPES]))

def _resolve_request_ttl(eff_bg: Path) -> float:
    """Return request TTL in seconds, honoring monkeypatched `REQUEST_TTL_SECONDS` overrides."""
    if float(REQUEST_TTL_SECONDS) != 1800.0: return max(0.05, float(REQUEST_TTL_SECONDS))
    return float(session_leases.get_approval_window_seconds(eff_bg))

def _load_requests_doc(req_path: Path) -> dict[str, Any]:
    """Load lease_requests.json safely without following symlinks."""
    doc: dict[str, Any] = {"version": 1, "requests": []}
    if not req_path.is_file() or req_path.is_symlink(): return doc
    try:
        loaded = json.loads(req_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(loaded, dict) and isinstance(loaded.get("requests"), list):
            doc["requests"] = [dict(x) for x in loaded["requests"] if isinstance(x, dict)]
            return doc
    except Exception:
        with suppress(OSError):
            if req_path.stat().st_size > 0:
                shutil.copy2(req_path, req_path.with_name(f"lease_requests.corrupt.{int(time.time())}.json"))
    return doc

@contextmanager
def _locked_requests(bg_dir: Path | str | None = None, *, write: bool = True) -> Iterator[tuple[dict[str, Any], Path, dict[str, bool]]]:
    """Lock `lease_requests.lock` with flock, load `lease_requests.json`, and persist on save."""
    bg_path = _resolve_bg_dir(bg_dir)
    req_path, lock_path, state = bg_path / REQUESTS_FILENAME, bg_path / REQUESTS_LOCK_FILENAME, {"save": False}
    if req_path.is_symlink() or lock_path.is_symlink(): raise LeaseStoreError(f"Refusing to access symlinked store file: {req_path.name}")
    if not write and not req_path.is_file():
        yield {"version": 1, "requests": []}, req_path, state; return
    _ensure_bg_dir(bg_path)
    try: fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP: raise LeaseStoreError(f"Refusing to open symlinked lock file: {lock_path.name}") from exc
        raise
    with os.fdopen(fd, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        try:
            if req_path.is_symlink(): raise LeaseStoreError(f"Refusing to access symlinked store file: {req_path.name}")
            doc = _load_requests_doc(req_path)
            yield doc, req_path, state
            if write and state["save"]: _write_mode_600(req_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally: fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

def _prune_requests(requests: list[dict[str, Any]], now_ts: float) -> tuple[list[dict[str, Any]], bool]:
    """Expire stale PENDING records and bound stored historical entries."""
    changed, pending, closed = False, [], []
    for rec in requests:
        if rec.get("status") == "PENDING" and now_ts >= float(rec.get("expires_at") or 0.0):
            rec["status"], rec["resolved_at"], changed = "EXPIRED", rec.get("resolved_at") or now_ts, True
        (pending if rec.get("status") == "PENDING" else closed).append(rec)
    if len(closed) > MAX_STORED_REQUESTS:
        closed = sorted(closed, key=lambda r: float(r.get("created_at") or 0.0))[-MAX_STORED_REQUESTS:]; changed = True
    return [*closed, *pending], changed

def _prune_waiters_locked(now_ts: float) -> None:
    """Drop stale waiters past expiry grace regardless of terminal status while `_WAIT_LOCK` is held."""
    for rid in [k for k, w in _WAITERS.items() if now_ts >= float(w.get("expires_at") or 0.0) + 60.0]: _WAITERS.pop(rid, None)

def clear_waiters(*, lease_id: str = "", clear_all: bool = False) -> int:
    """Clear matching or all in-memory waiter slots so revoked/locked leases never retain plaintext tokens."""
    lid = str(lease_id or "").strip()
    with _WAIT_LOCK:
        if clear_all: cnt = len(_WAITERS); _WAITERS.clear(); return cnt
        dead = [k for k, w in _WAITERS.items() if lid and isinstance(w.get("lease"), dict) and str(w["lease"].get("lease_id") or "") == lid]
        for k in dead: _WAITERS.pop(k, None)
        return len(dead)

def _sanitize_chat_label(chat_label: str, caller: str, conv_id: str) -> str:
    """Normalize chat_label (max 80 chars trimmed), falling back to caller_project[:32] or session_id[:8]."""
    cleaned = scrub_nxl_text(re.sub(r"[\r\n\t]+", " ", str(chat_label or "")).strip())[:80].strip()
    clean_caller = scrub_nxl_text(caller) if caller else ""
    return cleaned or (clean_caller[:32].strip() if clean_caller else "") or conv_id[:8]

def _sanitize_request(rec: dict[str, Any], now_ts: float) -> dict[str, Any]:
    """Return non-secret lease request summary (never contains plaintext token)."""
    exp, status = float(rec.get("expires_at") or 0.0), str(rec.get("status") or "PENDING")
    if status == "PENDING" and now_ts >= exp: status = "EXPIRED"
    is_disc = bool(rec.get("discovery", False))
    req_kind = str(rec.get("request_kind") or ("discovery" if is_disc else "direct"))
    created_at = float(rec.get("created_at") or 0.0)
    raw_aw = rec.get("approval_window_seconds")
    aw_s = int(raw_aw) if raw_aw is not None else (max(0, int(round(exp - created_at))) or session_leases.DEFAULT_APPROVAL_WINDOW_SECONDS)
    out = {
        "request_id": str(rec.get("request_id") or ""), "match_code": str(rec.get("match_code") or ""), "status": status,
        "caller_project": str(rec.get("caller_project") or ""), "project_id": str(rec.get("project_id") or ""),
        "project_name": str(rec.get("project_name") or ""), "session_id": str(rec.get("session_id") or ""),
        "short_session_id": str(rec.get("short_session_id") or ""), "session_title": str(rec.get("session_title") or ""),
        "chat_label": str(rec.get("chat_label") or ""), "scope": str(rec.get("scope") or "read_only"),
        "standing": bool(rec.get("standing", False)), "revisit_seconds": rec.get("revisit_seconds"),
        "approval_window_seconds": aw_s, "request_kind": req_kind, "discovery": is_disc,
        "requested_query": str(rec.get("requested_query") or ""), "reason": str(rec.get("reason") or ""),
        "created_at": created_at, "expires_at": exp, "remaining_s": max(0, int(round(exp - now_ts))) if status == "PENDING" else 0,
        "resolved_at": rec.get("resolved_at"), "lease_id": str(rec.get("lease_id") or ""),
    }
    if rec.get("standing_lease_id"): out["standing_lease_id"] = str(rec.get("standing_lease_id") or "")
    if rec.get("upgrade_from_lease_id"): out["upgrade_from_lease_id"] = str(rec.get("upgrade_from_lease_id") or "")
    return scrub_nxl_tokens(out)

def _publish_lease_request_event(
    *, request_id: str, match_code: str, caller_project: str, pid: str,
    project_name: str, conv_id: str, session_title: str, reason: str, expires_at: float, eff_bg: Path,
    chat_label: str = "", scope: str = "read_only", standing: bool = False,
    request_kind: str = "direct", requested_query: str = "", discovery: bool = False, approval_window_seconds: int | None = None,
) -> None:
    """Lazily emit a `lease_approval` relay_bus event (best-effort)."""
    with suppress(Exception):
        from agy_nexus import relay_bus
        clean_caller, clean_project = scrub_nxl_text(str(caller_project or "").strip()), scrub_nxl_text(str(project_name or "").strip())
        clean_title, clean_reason = scrub_nxl_text(str(session_title or "").strip()), scrub_nxl_text(str(reason or "").strip())
        clean_query = scrub_nxl_text(str(requested_query or "").strip())[:120]
        lbl = _sanitize_chat_label(chat_label, clean_caller, conv_id)
        sc = scrub_nxl_text(str(scope or "read_only").strip().lower() or "read_only")
        is_standing, req_kind = bool(standing), str(request_kind or "").strip().lower() or ("discovery" if discovery else "direct")
        is_disc = bool(discovery) or req_kind == "discovery"
        tier_label = f"standing {sc}" if is_standing else sc
        if is_disc:
            title_str = scrub_nxl_text(f"Discovery Approval: {lbl}")
            body_str = scrub_nxl_text(f"{lbl} requests {tier_label} ({match_code}) — {clean_reason or clean_query or 'Browse projects & sessions'}")
        elif req_kind == "write_upgrade":
            title_str = scrub_nxl_text(f"Write Step-Up: {clean_project or pid}")
            body_str = scrub_nxl_text(f"{clean_caller} [{lbl}] requests {tier_label} step-up on {clean_title or conv_id[:8]} ({match_code})")
        else:
            title_str = scrub_nxl_text(f"Lease Approval: {clean_project or pid}")
            body_str = scrub_nxl_text(f"{clean_caller} [{lbl}] requests {tier_label} on {clean_title or conv_id[:8]} ({match_code})")
        defaults = session_leases.get_lease_defaults(eff_bg)
        aw_s = int(approval_window_seconds) if approval_window_seconds is not None else int(round(_resolve_request_ttl(eff_bg)))
        data = scrub_nxl_tokens({
            "request_id": request_id, "match_code": match_code, "caller_project": clean_caller[:80],
            "project_id": pid, "project_name": (clean_project or pid)[:80], "session_id": conv_id,
            "short_session_id": conv_id[:8], "session_title": (clean_title or conv_id[:8])[:120],
            "chat_label": lbl[:80], "scope": sc, "standing": is_standing, "request_kind": req_kind,
            "discovery": is_disc, "requested_query": clean_query, "approval_window_seconds": aw_s,
            "default_duration_hours": int(defaults.get("max_duration_hours", 4)),
            "default_revisit_seconds": int(defaults.get("revisit_seconds", 3600)),
            "reason": clean_reason[:200], "expires_at": expires_at,
        })
        relay_bus.publish_event(
            "lease_approval", title=title_str, body=body_str, severity="action",
            url=scrub_nxl_text(f"/web/approve?lease_request={request_id}"), data=data,
            dedupe_key=request_id, cooldown_s=0, bg_dir=eff_bg,
        )

def _publish_lease_resolved_sse(request_id: str, status: str, match_code: str) -> None:
    """Lazily broadcast SSE control notification for resolved lease request (best-effort)."""
    with suppress(Exception):
        from agy_nexus import relay_bus
        relay_bus.publish_sse_control("lease_request_resolved", scrub_nxl_tokens({"request_id": request_id, "status": status, "match_code": match_code}))



def _err(status: str, error: str, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "locked": True, "status": status, "error": scrub_nxl_text(error), **scrub_nxl_tokens(extra)}


def _wake_waiter(
    request_id: str, *, status: str, expires_at: float, token: str = "", lease: dict[str, Any] | None = None, error: str = "",
) -> None:
    """Update in-memory waiter state and signal its threading.Event under `_WAIT_LOCK`."""
    with _WAIT_LOCK:
        slot = _WAITERS.setdefault(
            request_id, {"event": threading.Event(), "token": "", "lease": None, "status": "PENDING", "error": "", "expires_at": expires_at},
        )
        slot["status"] = status
        if token:
            slot["token"], slot["lease"] = token, scrub_nxl_tokens(lease) if isinstance(lease, dict) else lease
        if error:
            slot["error"] = scrub_nxl_text(error)
        slot["event"].set()


def _resolve_terminal_status(request_id: str, status: str, match_code: str) -> dict[str, Any] | None:
    """Return terminal payload for APPROVED/DENIED/EXPIRED status, popping waiter if present."""
    if status == "DENIED":
        with _WAIT_LOCK: _WAITERS.pop(request_id, None)
        return _err("DENIED", "Remote lease request denied by user.", request_id=request_id, match_code=match_code)
    if status == "EXPIRED":
        with _WAIT_LOCK: _WAITERS.pop(request_id, None)
        return _err("EXPIRED", "Remote lease request expired before approval.", request_id=request_id, match_code=match_code)
    if status == "APPROVED":
        with _WAIT_LOCK:
            slot = _WAITERS.get(request_id)
            if slot and slot.get("token"):
                _WAITERS.pop(request_id, None)
                return {"ok": True, "locked": False, "status": "APPROVED", "request_id": request_id, "match_code": match_code, "token": slot["token"], "lease": slot["lease"]}
        return _err("TOKEN_UNAVAILABLE", "Lease was approved earlier, but the in-memory token is no longer available.", request_id=request_id, match_code=match_code)
    return None


def _collect_wait_outcome(request_id: str, match_code: str, expires_at: float, eff_bg: Path) -> dict[str, Any]:
    """Inspect in-memory waiter and disk record after waiting for approval."""
    with _WAIT_LOCK:
        slot = _WAITERS.get(request_id)
        w_status = str(slot.get("status") or "") if slot else ""
    if (res := _resolve_terminal_status(request_id, w_status, match_code)) is not None: return res
    now_ts = time.time()
    with _locked_requests(eff_bg, write=True) as (doc, _, state):
        rec = next((r for r in doc["requests"] if r.get("request_id") == request_id), None)
        if rec and rec.get("status") == "PENDING" and now_ts >= float(rec.get("expires_at") or expires_at):
            rec["status"], rec["resolved_at"], state["save"] = "EXPIRED", now_ts, True
        disk_status = str(rec.get("status") or "EXPIRED") if rec else "EXPIRED"
        req_kind = str(rec.get("request_kind") or ("discovery" if rec.get("discovery") else "direct")) if rec else "direct"
        is_disc = (bool(rec.get("discovery", False)) or req_kind == "discovery") if rec else False
        pname = str(rec.get("project_name") or "") if (rec and not is_disc) else ""
    eff_status = "EXPIRED" if (disk_status == "PENDING" and now_ts >= expires_at) else disk_status
    if (res := _resolve_terminal_status(request_id, eff_status, match_code)) is not None: return res
    if is_disc:
        from agy_nexus import lease_discovery
        out = lease_discovery.build_discovery_pending_payload({"request_id": request_id, "match_code": match_code, "expires_at": expires_at})
        out["request_kind"], out["discovery_mode"] = "discovery", True
        return out
    if req_kind == "write_upgrade":
        from agy_nexus import lease_discovery
        out = lease_discovery.build_write_upgrade_pending_payload({"request_id": request_id, "match_code": match_code, "expires_at": expires_at}, project_name=pname)
        out["request_kind"] = "write_upgrade"
        if pname: out["project_name"] = scrub_nxl_text(pname)
        return out
    return {
        "ok": False, "locked": True, "status": "PENDING_TIMEOUT", "request_kind": req_kind,
        "request_id": request_id, "match_code": match_code, "expires_at": expires_at,
        "hint": f"Approval pending on Overwatch (code {match_code}); call unlock_sessions(request_lease_session='{request_id}') to resume waiting.",
    }


def _resume_lease_request(request_id: str, *, eff_bg: Path, timeout_s: float) -> dict[str, Any]:
    """Resume waiting on an existing `lreq_*` lease approval request."""
    now_ts = time.time()
    with _locked_requests(eff_bg, write=True) as (doc, _, state):
        doc["requests"], changed = _prune_requests(doc["requests"], now_ts)
        rec = next((r for r in doc["requests"] if r.get("request_id") == request_id), None)
        if changed: state["save"] = True
        if rec is None: return _err("REQUEST_NOT_FOUND", f"Lease request '{request_id}' not found.", request_id=request_id)
        status, match_code, expires_at = str(rec.get("status") or ""), str(rec.get("match_code") or ""), float(rec.get("expires_at") or 0.0)
    if (res := _resolve_terminal_status(request_id, status, match_code)) is not None: return res
    with _WAIT_LOCK:
        slot = _WAITERS.setdefault(request_id, {"event": threading.Event(), "token": "", "lease": None, "status": "PENDING", "error": "", "expires_at": expires_at})
        ev = slot["event"]
    ev.wait(timeout=min(max(0.01, float(timeout_s)), max(0.01, expires_at - time.time())))
    return _collect_wait_outcome(request_id, match_code, expires_at, eff_bg)


_DISC_GENERIC_WORDS = frozenset({"discover", "pick", "browse", "auto", "select", "choose", "find", "search", "list", "tree"})


def _resolve_direct_request_meta(
    caller_project: str, ident: str, reason: str, chat_label: str, eff_bg: Path,
) -> tuple[dict[str, Any] | None, tuple[str, str, str, str, str, str, str]]:
    """Validate and resolve target session/project metadata for non-discovery lease requests."""
    from agy_nexus.sessions import _load_projects_map

    caller = scrub_nxl_text(str(caller_project or "").strip())
    if not caller:
        return _err("CALLER_PROJECT_REQUIRED", "caller_project is required when requesting a remote lease."), ("", "", "", "", "", "", "")
    if not ident or ident.upper() in ("ALL", "*", "ALL_SESSIONS"):
        return _err("INVALID_SESSION_TARGET", "session_identifier must identify a specific session (cannot be empty or ALL)."), ("", "", "", "", "", "", "")
    conv_id = session_leases.resolve_session_identifier_readonly(ident, bg_dir=eff_bg)
    if not conv_id:
        return _err("SESSION_NOT_FOUND", f"Could not resolve target session identifier {ident!r}."), ("", "", "", "", "", "", "")
    pid, ws, _uris = session_leases.resolve_conv_project_and_workspace(conv_id)
    umbrella_roots, ws_res = session_leases._get_umbrella_roots(), session_leases._safe_resolve(ws)
    if not pid or ws_res is None or not ws_res.exists() or ws_res in umbrella_roots:
        return _err("LEASE_PROJECT_UNRESOLVED", f"Could not resolve valid project/workspace for session {conv_id[:8]}."), ("", "", "", "", "", "", "")
    _, _, db_title = session_leases._read_conv_from_db(Path(cfg.AGY_DB_FILE).expanduser(), conv_id)
    _, _, _, t_title = session_leases._read_conv_from_tickets(eff_bg, conv_id)
    project_name = scrub_nxl_text(str(_load_projects_map().get(pid, {}).get("name") or pid).strip())
    session_title = scrub_nxl_text((db_title or t_title or "").strip())
    return None, (caller, pid, project_name, conv_id, session_title, _sanitize_chat_label(chat_label, caller, conv_id), scrub_nxl_text(str(reason or "").strip()))


def create_and_wait_lease_request(
    caller_project: str = "", session_identifier: str = "", reason: str = "",
    *, bg_dir: Path | str | None = None, timeout_s: float = DEFAULT_WAIT_SECONDS,
    chat_label: str = "", scope: str = "read_only", standing: bool = False,
    request_kind: str = "", search_query: str = "", target_session: str = "",
    target_project: str = "", upgrade_from_lease_id: str = "",
) -> dict[str, Any]:
    """Create (or resume `lreq_*`) remote 1:1:1 lease approval request and wait up to `timeout_s`."""
    ident, eff_bg = str(session_identifier or "").strip(), _resolve_bg_dir(bg_dir)
    if ident.startswith("lreq_"): return _resume_lease_request(ident, eff_bg=eff_bg, timeout_s=timeout_s)
    is_standing, allowed_scopes = bool(standing), _allowed_lease_scopes()
    req_kind = str(request_kind or "").strip().lower() or "direct"
    is_disc = req_kind == "discovery"
    if is_disc:
        eff_scope = "read_only"
        caller = scrub_nxl_text(str(caller_project or "").strip()) or scrub_nxl_text(str(chat_label or "").strip()) or "Discovery"
        pid, project_name, conv_id, session_title = "", "Discovery (All Projects)", "", "Unpinned Read-Only Discovery"
        raw_q = search_query or target_project or target_session or (ident if ident.lower() not in _DISC_GENERIC_WORDS else "")
        clean_query = scrub_nxl_text(str(raw_q).strip())[:120]
        clean_reason = scrub_nxl_text(str(reason or "").strip()) or (f"Discovery: {clean_query}" if clean_query else "Cold-start read-only directory discovery")
        clean_chat_label = _sanitize_chat_label(chat_label, caller, conv_id)
    else:
        eff_scope = scope.strip().lower() if isinstance(scope, str) else ""
        if eff_scope not in allowed_scopes: return _err("INVALID_LEASE_SCOPE", f"scope must be one of {allowed_scopes}, got {scope!r}.")
        if is_standing: eff_scope = "read_only"
        err_res, meta = _resolve_direct_request_meta(caller_project, ident, reason, chat_label, eff_bg)
        if err_res is not None: return err_res
        caller, pid, project_name, conv_id, session_title, clean_chat_label, clean_reason = meta
        clean_query = ""
    now_ts = time.time()
    with _locked_requests(eff_bg, write=True) as (doc, _, state):
        doc["requests"], changed = _prune_requests(doc["requests"], now_ts)
        if len([r for r in doc["requests"] if r.get("status") == "PENDING"]) >= MAX_PENDING_REQUESTS:
            if changed: state["save"] = True
            return _err("TOO_MANY_PENDING_REQUESTS", f"Maximum {MAX_PENDING_REQUESTS} pending lease requests already open.")
        request_id = f"lreq_{secrets.token_hex(6)}"
        match_code = "".join(secrets.choice(MATCH_CODE_ALPHABET) for _ in range(4))
        ttl_seconds = _resolve_request_ttl(eff_bg)
        approval_window_s, expires_at = int(round(ttl_seconds)), now_ts + ttl_seconds
        with _WAIT_LOCK:
            _prune_waiters_locked(now_ts)
            slot = _WAITERS.setdefault(request_id, {"event": threading.Event(), "token": "", "lease": None, "status": "PENDING", "error": "", "expires_at": expires_at})
            ev = slot["event"]
        req_record = scrub_nxl_tokens({
            "request_id": request_id, "match_code": match_code, "status": "PENDING", "caller_project": caller[:80],
            "project_id": pid, "project_name": (project_name or pid)[:80], "session_id": conv_id,
            "short_session_id": conv_id[:8], "session_title": (session_title or conv_id[:8])[:120],
            "chat_label": clean_chat_label, "scope": eff_scope, "standing": is_standing, "revisit_seconds": None,
            "approval_window_seconds": approval_window_s, "request_kind": req_kind, "discovery": is_disc, "requested_query": clean_query,
            "upgrade_from_lease_id": "" if is_disc else str(upgrade_from_lease_id or "").strip(),
            "reason": clean_reason[:200], "created_at": now_ts, "expires_at": expires_at, "resolved_at": None, "lease_id": "",
        })
        doc["requests"].append(req_record)
        state["save"] = True
    _publish_lease_request_event(
        request_id=request_id, match_code=match_code, caller_project=caller, pid=pid,
        project_name=project_name, conv_id=conv_id, session_title=session_title, reason=clean_reason, expires_at=expires_at,
        eff_bg=eff_bg, chat_label=clean_chat_label, scope=eff_scope, standing=is_standing,
        request_kind=req_kind, requested_query=clean_query, discovery=is_disc, approval_window_seconds=approval_window_s,
    )
    ev.wait(timeout=max(0.01, float(timeout_s)))
    return _collect_wait_outcome(request_id, match_code, expires_at, eff_bg)

def _resolve_coissued_standing_lease(eff_bg: Path, rec: dict[str, Any], req_match_code: str) -> str:
    """Reuse an active standing `read_only` lease on the same project+chat/session, or issue one."""
    pid, sid, lbl = str(rec.get("project_id") or "").strip(), str(rec.get("session_id") or "").strip(), str(rec.get("chat_label") or "").strip()
    for item in session_leases.list_active_leases(eff_bg):
        if not bool(item.get("standing")) or str(item.get("scope") or "read_only") != "read_only": continue
        if str(item.get("project_id") or "").strip() != pid: continue
        item_sids = {str(item.get("session_id") or "").strip(), *(str(s).strip() for s in (item.get("session_ids") or []))} - {""}
        if (sid and sid in item_sids) or (lbl and str(item.get("chat_label") or "").strip() == lbl): return str(item.get("lease_id") or "")
    co_issued = session_leases.issue_session_lease(
        eff_bg, project_id=rec["project_id"], session_id=rec["session_id"], project_name=rec["project_name"],
        duration_hours=None, revisit_seconds=None, scope="read_only", chat_label=lbl, standing=True, match_code=req_match_code,
    )
    return str((co_issued.get("lease") or {}).get("lease_id") or "")

def respond_lease_request(
    request_id: str, action: str, *, duration_hours: int | None = None,
    scope: str | None = None, revisit_seconds: int | None = None,
    standing: bool | None = None, also_standing_read_only: bool = False, bg_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Approve or deny a pending remote lease request, issuing a scoped lease in-memory only on approval."""
    rid, act = str(request_id or "").strip(), str(action or "").strip().lower()
    if act not in ("approve", "deny"): raise ValueError("action must be 'approve' or 'deny'.")
    allowed_scopes = _allowed_lease_scopes()
    if scope and str(scope).strip().lower() not in allowed_scopes: raise ValueError(scrub_nxl_text(f"scope must be one of {allowed_scopes}, got {scope!r}."))
    eff_bg, now_ts, standing_lease_id = _resolve_bg_dir(bg_dir), time.time(), ""
    with _locked_requests(eff_bg, write=True) as (doc, _, state):
        rec = next((r for r in doc["requests"] if r.get("request_id") == rid), None)
        if rec is None: return {"ok": False, "code": "REQUEST_NOT_FOUND", "error": scrub_nxl_text(f"Lease request '{rid}' not found.")}
        if rec.get("status") != "PENDING": return {"ok": False, "code": "REQUEST_ALREADY_RESOLVED", "error": scrub_nxl_text(f"Lease request '{rid}' is already {rec.get('status')}.")}
        for field in ("caller_project", "project_name", "session_title", "chat_label", "reason"):
            if isinstance(rec.get(field), str): rec[field] = scrub_nxl_text(rec[field])
        exp = float(rec.get("expires_at") or 0.0)
        if now_ts >= exp:
            rec["status"], rec["resolved_at"], state["save"] = "EXPIRED", now_ts, True
            _wake_waiter(rid, status="EXPIRED", expires_at=exp)
            return {"ok": False, "code": "REQUEST_EXPIRED", "error": scrub_nxl_text(f"Lease request '{rid}' has expired.")}
        is_disc = bool(rec.get("discovery")) or str(rec.get("request_kind") or "").strip().lower() == "discovery"
        req_scope = "read_only" if is_disc else (str(scope).strip().lower() if scope is not None and str(scope).strip() else "")
        if standing is True and req_scope and req_scope != "read_only": raise ValueError("Standing leases only allow scope='read_only'.")
        explicit_timed = act == "approve" and (duration_hours is not None or (bool(req_scope) and req_scope != "read_only"))
        eff_standing = (bool(rec.get("standing", False)) and not explicit_timed) if standing is None else bool(standing)
        eff_scope = "read_only" if is_disc else (req_scope or str(rec.get("scope") or "read_only").strip().lower())
        if eff_scope not in allowed_scopes: raise ValueError(scrub_nxl_text(f"scope must be one of {allowed_scopes}, got {eff_scope!r}."))
        if eff_standing: eff_scope, eff_duration_hours, eff_revisit = "read_only", None, None
        else:
            eff_duration_hours = session_leases._parse_allowed_int(duration_hours, session_leases.ALLOWED_LEASE_HOURS, "duration_hours") if act == "approve" and duration_hours is not None else duration_hours
            eff_revisit = session_leases._parse_allowed_int(revisit_seconds, session_leases.ALLOWED_REVISIT_SECONDS, "revisit_seconds") if revisit_seconds is not None else None
        if act == "approve":
            req_match_code = str(rec.get("match_code") or "")
            if is_disc:
                issued = session_leases.issue_session_lease(
                    eff_bg, project_id="", session_id="", project_name="", duration_hours=eff_duration_hours,
                    revisit_seconds=eff_revisit, scope="read_only", chat_label=str(rec.get("chat_label") or ""),
                    standing=eff_standing, match_code=req_match_code, discovery=True,
                )
            else:
                issued = session_leases.issue_session_lease(
                    eff_bg, project_id=rec["project_id"], session_id=rec["session_id"], project_name=rec["project_name"],
                    duration_hours=eff_duration_hours, revisit_seconds=eff_revisit, scope=eff_scope,
                    chat_label=str(rec.get("chat_label") or ""), standing=eff_standing, match_code=req_match_code,
                )
                if not eff_standing and also_standing_read_only: standing_lease_id = _resolve_coissued_standing_lease(eff_bg, rec, req_match_code)
            new_status = "APPROVED"
            rec["status"], rec["resolved_at"], rec["lease_id"] = new_status, now_ts, issued["lease"]["lease_id"]
            rec["scope"], rec["standing"] = eff_scope, eff_standing
            rec["revisit_seconds"] = None if eff_standing else issued["lease"].get("revisit_window_s")
            if standing_lease_id: rec["standing_lease_id"] = standing_lease_id
            state["save"] = True
            _wake_waiter(rid, status=new_status, expires_at=exp, token=issued["token"], lease=issued["lease"])
        else:
            new_status = "DENIED"
            rec["status"], rec["resolved_at"], rec["scope"], rec["standing"], state["save"] = new_status, now_ts, eff_scope, eff_standing, True
            if eff_revisit is not None: rec["revisit_seconds"] = eff_revisit
            _wake_waiter(rid, status=new_status, expires_at=exp, error="Remote lease request denied by user.")
        sanitized = _sanitize_request(rec, now_ts)
    _publish_lease_resolved_sse(rid, new_status, sanitized["match_code"])
    result: dict[str, Any] = {"ok": True, "request": sanitized}
    if standing_lease_id: result["standing_lease_id"] = standing_lease_id
    return result

def list_pending_lease_requests(bg_dir: Path | str | None = None) -> list[dict[str, Any]]:
    """Return active non-expired pending remote lease approval requests."""
    now_ts = time.time()
    with _locked_requests(bg_dir, write=False) as (doc, _, _):
        out = [_sanitize_request(rec, now_ts) for rec in doc["requests"] if rec.get("status") == "PENDING" and now_ts < float(rec.get("expires_at") or 0.0)]
    out.sort(key=lambda item: float(item.get("created_at") or 0.0), reverse=True)
    return out

def list_lease_request_status_summary(bg_dir: Path | str | None = None, *, expired_limit: int = 3) -> dict[str, Any]:
    """Return active pending requests, recent expired requests, counts, and configured approval window."""
    now_ts, lim = time.time(), max(0, int(expired_limit))
    pending, expired_all = [], []
    with _locked_requests(bg_dir, write=False) as (doc, _, _):
        for rec in doc["requests"]:
            st, exp = str(rec.get("status") or ""), float(rec.get("expires_at") or 0.0)
            if st == "PENDING" and now_ts < exp: pending.append(_sanitize_request(rec, now_ts))
            elif st == "EXPIRED" or (st == "PENDING" and now_ts >= exp): expired_all.append(_sanitize_request(rec, now_ts))
    pending.sort(key=lambda item: float(item.get("created_at") or 0.0), reverse=True)
    expired_all.sort(key=lambda item: (float(item.get("expires_at") or 0.0), float(item.get("resolved_at") or 0.0), float(item.get("created_at") or 0.0)), reverse=True)
    return {
        "approval_window_seconds": session_leases.get_approval_window_seconds(bg_dir),
        "pending": pending, "expired": expired_all[:lim],
        "active_count": len(pending), "expired_count": len(expired_all),
        "latest_expired": expired_all[0] if expired_all else None,
    }
