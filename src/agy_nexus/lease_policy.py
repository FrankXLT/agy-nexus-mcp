#!/usr/bin/env python3
"""agy_nexus.lease_policy — v4.9.3 Lease-Only MCP Policy, Token Scrubbing & Project Filtering."""
from __future__ import annotations

from collections.abc import Mapping
import json
import re
from pathlib import Path
from typing import Any

import agy_nexus.config as cfg
import agy_nexus.session_leases as session_leases
from agy_nexus import sessions as _sessions
from agy_nexus.dual_leases import _extract_session_ids, is_discovery_lease, is_mounted_lease
from agy_nexus.handoff_queue_store import _parse_workspace_uris, _strip_ws_uri
from agy_nexus.media_discovery import parse_iso_epoch
from agy_nexus.reply_guidance import build_error_guidance
from agy_nexus.retirement import is_session_retired
from .sessions import load_active_job_cids, normalize_session_run_state

NXL_TOKEN_RE = re.compile(r"\bnxl_[A-Za-z0-9_-]{16,}")
REDACTED_LEASE_TOKEN = "[REDACTED_LEASE_TOKEN]"
DEFAULT_LEASE_REQUIRED_MSG = "An active per-chat nxl_ session lease token is required."
LEASE_REQUIRED_GUIDANCE = (
    "TURN-1 COLD START OR MISSING LEASE: Call unlock_sessions(request_lease_session='discover', "
    "chat_label=<label>, reason=<why>) for a 4-char Match Code + one-tap approval—never ask "
    "users to copy hex session UUIDs or paste raw nxl_ tokens. If a token was already issued for "
    "this chat, pass it via lease_token; NEVER save or reuse nxl_ tokens across chats."
)


def scrub_nxl_text(text: str) -> str:
    """Replace any `nxl_` lease token occurrences in `text` with `[REDACTED_LEASE_TOKEN]`."""
    raw = text if isinstance(text, str) else str(text)
    return NXL_TOKEN_RE.sub(REDACTED_LEASE_TOKEN, raw)


def scrub_nxl_tokens(value: Any) -> Any:
    """Recursively scrub `nxl_` lease tokens across strings, lists, tuples, and dicts."""
    if isinstance(value, str):
        return scrub_nxl_text(value)
    if isinstance(value, list):
        return [scrub_nxl_tokens(item) for item in value]
    if isinstance(value, tuple):
        return tuple(scrub_nxl_tokens(item) for item in value)
    if isinstance(value, dict):
        return {
            (scrub_nxl_text(k) if isinstance(k, str) else k): scrub_nxl_tokens(v)
            for k, v in value.items()
        }
    return value


def lease_error_payload(code: str, message: str, **extra: Any) -> str:
    """Return compact JSON error payload for lease denial, scrubbing any embedded `nxl_` tokens."""
    from . import doorway_cidr_ledger as _dcl
    _dcl.set_request_outcome("handshake" if code in ("LEASE_REQUIRED", "PENDING_APPROVAL", "PENDING_TIMEOUT") else "denied", code)
    payload: dict[str, Any] = {
        "ok": False,
        "locked": True,
        "status": str(code or "LEASE_DENIED"),
        "error": scrub_nxl_text(str(message or "")),
    }
    for key, val in extra.items():
        payload[key] = scrub_nxl_tokens(val)
    if not str(payload.get("assistant_guidance") or "").strip():
        payload["assistant_guidance"] = scrub_nxl_text(build_error_guidance())
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def lease_required_json(message: str = "") -> str:
    """Return `LEASE_REQUIRED` JSON payload with explicit per-chat lease guidance."""
    msg = str(message or "").strip() or DEFAULT_LEASE_REQUIRED_MSG
    return lease_error_payload(
        "LEASE_REQUIRED",
        msg,
        assistant_guidance=build_error_guidance(LEASE_REQUIRED_GUIDANCE),
    )


def _slugify_project(value: str) -> str:
    """Normalize a project identifier, name, or folder slug to lowercase alphanumeric chars."""
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def canonical_project_matches(caller_project: str, bound_pid: str, bound_pname: str = "") -> bool:
    """Return True if `caller_project` matches `bound_pid`, `bound_pname`, or its configured project paths."""
    cp, bpid, bpname = str(caller_project or "").strip(), str(bound_pid or "").strip(), str(bound_pname or "").strip()
    if not cp or not bpid:
        return False
    cp_clean = _strip_ws_uri(cp).replace("\\", "/")
    if not cp_clean or ".." in Path(cp_clean).parts:
        return False
    if cp == bpid:
        return True
    proj_map = _sessions._load_projects_map()
    if cp in proj_map and cp != bpid:
        return False
    is_path_input = "/" in cp_clean or "\\" in cp or cp.lower().startswith(("file://", "~"))
    cp_slug = _slugify_project(cp)
    if not is_path_input:
        if bpname and (cp.lower() == bpname.lower() or (cp_slug and cp_slug == _slugify_project(bpname))):
            return True
        if cp_slug and cp_slug == _slugify_project(bpid):
            return True
    bound_info = proj_map.get(bpid)
    if isinstance(bound_info, dict) and not is_path_input:
        map_name = str(bound_info.get("name") or "").strip()
        if map_name and (cp.lower() == map_name.lower() or (cp_slug and cp_slug == _slugify_project(map_name))):
            return True
    proj_root = session_leases._safe_resolve(str(cfg.AGY_PROJECTS_DIR))
    cp_parts = Path(cp_clean).parts
    if is_path_input and not Path(cp_clean).is_absolute() and not cp.lower().startswith(("file://", "~")) and len(cp_parts) >= 2 and cp_parts[0].lower() == "projects":
        cp_res = session_leases._safe_resolve(str(cfg.AGY_PROJECTS_DIR / Path(*cp_parts[1:])))
    else:
        cp_res = session_leases._safe_resolve(cp_clean if is_path_input else str(cfg.AGY_PROJECTS_DIR / cp_clean))
    if isinstance(bound_info, dict):
        for raw_wp in bound_info.get("workspace_paths") or []:
            wp_clean = _strip_ws_uri(str(raw_wp or "")).replace("\\", "/")
            if not wp_clean or ".." in Path(wp_clean).parts:
                continue
            wp_base = Path(wp_clean).name
            if not is_path_input and wp_base and (cp.lower() == wp_base.lower() or (cp_slug and cp_slug == _slugify_project(wp_base))):
                return True
            wp_res = session_leases._safe_resolve(wp_clean)
            if cp_res is not None and wp_res is not None and (cp_res == wp_res or cp_res.is_relative_to(wp_res)):
                return True
    if cp_res is not None and proj_root is not None and cp_res != proj_root and cp_res.is_relative_to(proj_root):
        res_pid, _ = _sessions.resolve_canonical_project_for_workspace(str(cp_res), "")
        if res_pid:
            return res_pid == bpid
        if bound_info is None:
            top_slug = cp_res.relative_to(proj_root).parts[0]
            top_s = _slugify_project(top_slug)
            if top_slug.lower() == bpid.lower() or (top_s and top_s == _slugify_project(bpid)) or (bpname and (top_slug.lower() == bpname.lower() or (top_s and top_s == _slugify_project(bpname)))):
                return True
    return False


def require_mcp_lease(
    lease_token: str = "",
    spoken_passphrase: str = "",
    *,
    bg_dir: Path | str | None = None,
    conv_id: str = "",
    workspace_hint: str = "",
    caller_project: str = "",
    required_scope: str = "",
    touch: bool = True,
    allow_standing_fallback: bool = True,
    allow_discovery: bool = False,
) -> tuple[bool, str | None, dict[str, Any] | None]:
    """Enforce 100% lease-only MCP authorization for session-scoped or project-scoped calls."""
    lt = lease_token.strip() if isinstance(lease_token, str) else ""
    sp = spoken_passphrase.strip() if isinstance(spoken_passphrase, str) else ""
    if lt:
        tok = lt
    elif sp.startswith("nxl_"):
        tok = sp
    elif sp:
        return False, lease_required_json("Legacy Deadbolt passphrases are retired; supply an active nxl_ lease_token."), None
    else:
        return False, lease_required_json(), None

    if not session_leases.is_lease_token(tok):
        return False, lease_required_json("Invalid lease_token format; expected an nxl_ session lease token."), None

    cid = str(conv_id or "").strip()
    if cid:
        ok, err_json, lease = session_leases.authorize_scoped_session_access(
            tok, conv_id=cid, workspace_hint=workspace_hint, bg_dir=bg_dir,
            required_scope=required_scope, touch=touch, allow_standing_fallback=allow_standing_fallback,
        )
        if not ok:
            return False, err_json, None
    else:
        res = session_leases.validate_lease_token_only(
            bg_dir, tok, required_scope=required_scope, touch=touch, allow_standing_fallback=allow_standing_fallback,
        )
        if not res.get("ok"):
            return False, lease_error_payload(str(res.get("code") or "LEASE_DENIED"), str(res.get("error") or "Lease denied.")), None
        lease = res.get("lease")

    if isinstance(lease, dict) and is_discovery_lease(lease):
        if not allow_discovery:
            msg = (
                "Unpinned discovery lease active. Browse via get_session_tree or unlock_sessions(search_query=...), "
                "then mount a target session with load_session_into_gemini or unlock_sessions(lease_token=..., "
                "target_project=...) before accessing workspace files, diffs, media, relays, background runs, or handoffs."
            )
            return False, lease_error_payload("LEASE_NOT_MOUNTED", msg), None
    elif (cp := str(caller_project or "").strip()) and isinstance(lease, dict):
        bound_pid, bound_pname = str(lease.get("project_id") or ""), str(lease.get("project_name") or "")
        if not canonical_project_matches(cp, bound_pid, bound_pname):
            return False, lease_error_payload("LEASE_SCOPE_MISMATCH", f"caller_project {cp!r} does not match lease project {bound_pname or bound_pid!r}."), None
    from . import doorway_cidr_ledger as _dcl
    _dcl.set_request_outcome("approved", "OK", lease_id=str(lease.get("lease_id") or "") if isinstance(lease, dict) else "")
    return True, None, lease


def _path_matches_project(raw_paths: list[str], project_id: str, proj_ws_paths: list[str]) -> bool:
    """Return True if any non-empty workspace candidate resolves to `project_id` or `proj_ws_paths`."""
    for raw in raw_paths:
        clean = _strip_ws_uri(str(raw or ""))
        if not clean:
            continue
        if proj_ws_paths and session_leases._ws_matches(clean, proj_ws_paths):
            return True
        resolved_pid, _ = _sessions.resolve_canonical_project_for_workspace(clean, "")
        if resolved_pid == project_id:
            return True
    return False


def _filter_items_to_project(
    items: list[dict[str, Any]],
    project_id: str,
    bound_ws_paths: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Filter session or ticket dicts strictly to `project_id` (fail-closed on mismatch or empty project_id)."""
    pid = str(project_id or "").strip()
    if not pid or not isinstance(items, list):
        return []
    map_ws = [str(p) for p in (_sessions._load_projects_map().get(pid, {}).get("workspace_paths") or []) if p]
    proj_ws = list(dict.fromkeys([*(str(p) for p in bound_ws_paths if p), *map_ws]))
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_pid = str(item.get("project_id") or "").strip()
        if item_pid:
            if item_pid == pid:
                out.append(item)
            continue
        ws_cands = [
            str(item.get("workspace_path") or item.get("workspace") or ""),
            *_parse_workspace_uris(item.get("workspace_uris")),
        ]
        if _path_matches_project(ws_cands, pid, proj_ws):
            out.append(item)
    return out


def filter_sessions_to_project(sessions: list[dict[str, Any]], project_id: str) -> list[dict[str, Any]]:
    """Filter session summary dicts strictly to `project_id` (fail-closed on mismatch or empty project_id)."""
    return _filter_items_to_project(sessions, project_id)


def filter_tickets_to_project(
    tickets: list[dict[str, Any]],
    project_id: str,
    bound_ws_paths: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Filter handoff ticket dicts strictly to `project_id` (fail-closed on mismatch or empty project_id)."""
    return _filter_items_to_project(tickets, project_id, bound_ws_paths)


def _normalize_scoped_session(
    sess: dict[str, Any],
    active_jobs: set[str],
    brain_dir: Path,
) -> tuple[str, bool]:
    """Normalize a session entry's status and is_running flag using active jobs, retirement, and activity age."""
    cid = str(sess.get("conversation_id") or "").strip()
    last_ts = float(sess.get("last_updated_ts") or 0.0) or parse_iso_epoch(
        str(sess.get("last_updated") or sess.get("last_modified") or "")
    )
    is_ret = bool(sess.get("is_retired")) or (bool(cid) and is_session_retired(cid, brain_dir))
    raw_st = str(sess.get("status") or ("RUNNING" if sess.get("is_running") else "IDLE")).strip().upper() or "IDLE"
    if "RUNNING" in raw_st and raw_st != "STALLED_WAITING_APPROVAL":
        raw_st = "RUNNING"
    prev_st = str(sess.get("status") or "").strip().upper()
    prev_run = bool(sess.get("is_running"))
    st, is_run = normalize_session_run_state(
        raw_st,
        is_retired=is_ret,
        last_ts=last_ts,
        has_active_job=(cid in active_jobs),
    )
    sess["status"] = st
    sess["is_running"] = is_run
    sess["is_retired"] = is_ret
    if last_ts > 0.0:
        sess["last_updated_ts"] = last_ts
    if not is_run and (st != prev_st or is_run != prev_run or "RUNNING" in str(sess.get("status_badge") or "")):
        sess["status_badge"] = "[◉ PINNED · IDLE]" if bool(sess.get("is_pinned")) else f"[○ {st}]"
        if str(sess.get("mode") or "") == "MAIN WRITER":
            ws_p = str(sess.get("workspace_path") or "")
            sess["mode"] = "WORKTREE" if "/worktrees/" in ws_p else "MAIN TREE"
    return st, is_run


def scope_tree_bundle(tree_bundle: dict[str, Any], lease_pid: str) -> dict[str, Any]:
    """Filter session-tree projects, sessions, staged handoffs, routing slots, and ASCII tree strictly to `lease_pid`."""
    scoped_cids: set[str] = set()
    scoped_projs: list[dict[str, Any]] = []
    active_jobs = load_active_job_cids()
    brain_dir = Path(cfg.AGY_BRAIN_DIR).expanduser()
    if isinstance(tree_bundle.get("projects"), list):
        for pg in tree_bundle["projects"]:
            if isinstance(pg, dict) and str(pg.get("project_id") or "") == lease_pid:
                if isinstance(pg.get("sessions"), list):
                    pg["sessions"] = filter_sessions_to_project(pg["sessions"], lease_pid)
                    for s in pg["sessions"]:
                        if isinstance(s, dict):
                            _normalize_scoped_session(s, active_jobs, brain_dir)
                    pg["running_count"] = sum(1 for s in pg["sessions"] if isinstance(s, dict) and bool(s.get("is_running")))
                    pg["pinned_count"] = sum(1 for s in pg["sessions"] if isinstance(s, dict) and bool(s.get("is_pinned")))
                if isinstance(pg.get("other_running_sessions"), list):
                    pg["other_running_sessions"] = [s for s in pg["other_running_sessions"] if isinstance(s, dict) and _normalize_scoped_session(s, active_jobs, brain_dir)[1]]
                if isinstance(pg.get("staged_handoffs"), list):
                    pg["staged_handoffs"] = filter_tickets_to_project(pg["staged_handoffs"], lease_pid)
                    statuses = [str(h.get("status") or "STAGED").upper() for h in pg["staged_handoffs"] if isinstance(h, dict)]
                    pg["staged_count"] = sum(1 for st in statuses if st == "STAGED")
                    pg["in_work_handoff_count"] = sum(1 for st in statuses if st == "IN_WORK")
                    pg["completed_count"] = sum(1 for st in statuses if st == "COMPLETED")
                    pg["superseded_count"] = sum(1 for st in statuses if st == "SUPERSEDED")
                for s in (pg.get("sessions") or []):
                    if isinstance(s, dict) and s.get("conversation_id"):
                        scoped_cids.add(str(s["conversation_id"]))
                pg["project_index"] = len(scoped_projs) + 1
                scoped_projs.append(pg)
        tree_bundle["projects"] = scoped_projs
        tree_bundle["projects_count"] = len(scoped_projs)
        tree_bundle["sessions_count"] = sum(len(p.get("sessions") or []) for p in scoped_projs)
        tree_bundle["staged_handoffs_count"] = sum(int(p.get("staged_count") or 0) for p in scoped_projs)
        tree_bundle["in_work_handoffs_count"] = sum(int(p.get("in_work_handoff_count") or 0) for p in scoped_projs)
        tree_bundle["completed_handoffs_count"] = sum(int(p.get("completed_count") or 0) for p in scoped_projs)
    if isinstance(tree_bundle.get("other_running_sessions"), list):
        kept_others: list[dict[str, Any]] = []
        for s in tree_bundle["other_running_sessions"]:
            if not isinstance(s, dict):
                continue
            cid = str(s.get("conversation_id") or "").strip()
            if (cid and cid in scoped_cids) or _filter_items_to_project([s], lease_pid):
                if _normalize_scoped_session(s, active_jobs, brain_dir)[1]:
                    kept_others.append(s)
        tree_bundle["other_running_sessions"] = kept_others
    rt = tree_bundle.get("routing_telemetry")
    if isinstance(rt, dict) and isinstance(rt.get("slots"), list):
        rt["slots"] = [s for s in rt["slots"] if isinstance(s, dict) and str(s.get("project_id") or "") == lease_pid]
        rt["active_slots"] = len(rt["slots"])
        if rt.get("selected_session") and rt["selected_session"] not in scoped_cids:
            rt["selected_session"] = ""
            rt["selected_workspace"] = ""
    if "ascii_tree" in tree_bundle:
        from agy_nexus.session_tree import render_ascii_session_tree
        tree_bundle["ascii_tree"] = render_ascii_session_tree(
            scoped_projs if isinstance(tree_bundle.get("projects"), list) else [],
            tree_bundle.get("routing_telemetry") or {}, tree_bundle.get("backup_321") or {},
        )
    return tree_bundle


def _job_belongs_to_project(job_data: Mapping[str, Any], lease_pid: str) -> bool:
    """Return True iff `job_data` belongs to `lease_pid` via project_id, conv_id, or workspace."""
    if not lease_pid:
        return False
    j_cid = str(job_data.get("conversation_id") or "").strip()
    j_pid = str(job_data.get("project_id") or "").strip()
    if j_pid and j_pid != lease_pid:
        return False
    if j_cid:
        c_pid, _, _ = session_leases.resolve_conv_project_and_workspace(j_cid)
        if c_pid and c_pid != lease_pid:
            return False
        if not j_pid and c_pid != lease_pid:
            return False
        return True
    if j_pid == lease_pid:
        return True
    return canonical_project_matches(str(job_data.get("workspace") or ""), lease_pid)


def _resolve_latest_session_for_project(project_id: str) -> str:
    """Resolve the most recently active non-subagent session belonging to `project_id` (read-only)."""
    pid = str(project_id or "").strip()
    if not pid:
        return ""
    import agy_nexus.config as cfg

    brain_dir = Path(cfg.AGY_BRAIN_DIR).expanduser()
    db_file = Path(cfg.AGY_DB_FILE).expanduser()
    db_rows, subagents = session_leases._ro_db_convs(db_file)
    scores: dict[str, float] = {}
    order_bonus = {cid: len(db_rows) - idx for idx, (cid, _) in enumerate(db_rows) if _sessions.validate_conv_id(cid)}
    for cid, db_iso in db_rows:
        if _sessions.validate_conv_id(cid):
            scores[cid] = max(scores.get(cid, 0.0), _sessions._compute_session_activity_ts(cid, db_iso)[0])
    if brain_dir.is_dir():
        try:
            for entry in brain_dir.iterdir():
                cid = entry.name
                if not cid.startswith(".") and _sessions.validate_conv_id(cid) and cid not in subagents:
                    sdir = _sessions._safe_conv_subdir(brain_dir, cid)
                    if sdir is not None and sdir.is_dir():
                        scores[cid] = max(scores.get(cid, 0.0), _sessions._compute_session_activity_ts(cid)[0])
        except OSError:
            pass
    for cid in sorted(scores, key=lambda c: (scores[c], order_bonus.get(c, 0), c), reverse=True):
        c_pid, _, _ = session_leases.resolve_conv_project_and_workspace(cid)
        if c_pid == pid:
            return cid
    return ""


def resolve_job_for_lease(
    raw_jid: str, lease: dict[str, Any], bg_dir: Path,
) -> tuple[str | None, str, Path | None, dict[str, Any], str]:
    """Resolve and authorize a job_id or session identifier against `lease`'s project_id and session_ids."""
    is_standing = bool(lease.get("standing"))
    lease_pid = str(lease.get("project_id") or "").strip()
    lease_sid = str(lease.get("session_id") or "").strip()
    allowed_sids = {lease_sid, *(str(s).strip() for s in (lease.get("session_ids") or []) if str(s).strip())} - {""}
    conv_id, job_file, job_data = lease_sid, None, {}
    safe_job_id = re.sub(r"[^a-zA-Z0-9_-]", "", raw_jid.strip())
    if safe_job_id and safe_job_id.lower() != "latest":
        cand_file = bg_dir / f"{safe_job_id}.json"
        if cand_file.is_file():
            try:
                job_data = json.loads(cand_file.read_text(encoding="utf-8"))
            except Exception:
                job_data = {}
            j_cid = str(job_data.get("conversation_id") or "").strip()
            j_pid = str(job_data.get("project_id") or "").strip()
            if is_standing:
                if not _job_belongs_to_project(job_data, lease_pid):
                    return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Job {safe_job_id!r} is outside this chat's standing lease."), "", None, {}, ""
            else:
                if (j_pid and j_pid != lease_pid) or (j_cid and j_cid not in allowed_sids):
                    return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Job {safe_job_id!r} is outside this chat's scoped lease."), "", None, {}, ""
                if not j_cid and not j_pid and not canonical_project_matches(str(job_data.get("workspace") or ""), lease_pid):
                    return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Job {safe_job_id!r} cannot be verified for this chat's lease."), "", None, {}, ""
            job_file, conv_id = cand_file, (j_cid or conv_id)
        else:
            resolved_cid = session_leases.resolve_session_identifier_readonly(raw_jid.strip(), bg_dir=bg_dir)
            if resolved_cid:
                if is_standing:
                    c_pid, _, _ = session_leases.resolve_conv_project_and_workspace(resolved_cid)
                    if not lease_pid or c_pid != lease_pid:
                        return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Session {raw_jid!r} is outside this chat's standing lease."), "", None, {}, ""
                elif resolved_cid not in allowed_sids:
                    return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Session {raw_jid!r} is outside this chat's scoped lease."), "", None, {}, ""
                conv_id = resolved_cid
            elif safe_job_id not in allowed_sids:
                return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Job or session {raw_jid!r} is not in this chat's scoped lease."), "", None, {}, ""
    if not job_file and bg_dir.is_dir():
        use_cid_filter = (not is_standing) or (bool(conv_id) and bool(safe_job_id) and safe_job_id.lower() != "latest")
        try:
            for jf in sorted(bg_dir.glob("job-*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
                jdata = json.loads(jf.read_text(encoding="utf-8"))
                j_cid = str(jdata.get("conversation_id") or "").strip()
                j_pid = str(jdata.get("project_id") or "").strip()
                if use_cid_filter:
                    if j_cid == conv_id and (not j_pid or j_pid == lease_pid):
                        job_file, job_data, safe_job_id = jf, jdata, str(jdata.get("job_id") or jf.stem)
                        break
                elif _job_belongs_to_project(jdata, lease_pid):
                    job_file, job_data, safe_job_id = jf, jdata, str(jdata.get("job_id") or jf.stem)
                    conv_id = j_cid or conv_id
                    break
        except Exception:
            pass
    return None, conv_id, job_file, job_data, safe_job_id


def resolve_lease_session_target(
    lease: Mapping[str, Any],
    raw_ident: str = "",
    *,
    bg_dir: Path | str | None = None,
    allow_zero_session_project: bool = False,
) -> tuple[bool, str, str]:
    """Resolve `raw_ident` strictly to a single session_id within `lease` (fail-closed)."""
    ident = str(raw_ident or "").strip()
    if ident.upper() in ("ALL", "*", "ALL_SESSIONS"):
        return False, "", lease_error_payload("LEASE_SCOPE_MISMATCH", "Scoped nxl_ lease requires a single session_identifier.")
    if ident.lower() in ("", "latest", "current", "active", "recent", "top", "last", "1"):
        sids = [str(s).strip() for s in (lease.get("session_ids") or []) if str(s).strip()]
        bound_sids = _extract_session_ids(dict(lease))
        last_lease_sid = sids[-1] if sids else str(lease.get("session_id") or "").strip()
        pid = str(lease.get("project_id") or "").strip()
        if not last_lease_sid and lease.get("standing"):
            last_lease_sid = _resolve_latest_session_for_project(pid)
        if not last_lease_sid:
            if allow_zero_session_project and is_mounted_lease(lease) and pid and not bound_sids and _resolve_latest_session_for_project(pid) == "":
                return True, "", ""
            return False, "", lease_error_payload("LEASE_SCOPE_MISMATCH", "Scoped nxl_ lease has no bound session_id.")
        return True, last_lease_sid, ""
    conv_id = session_leases.resolve_session_identifier_readonly(ident, bg_dir=bg_dir)
    if not conv_id:
        return False, "", lease_error_payload("LEASE_SCOPE_MISMATCH", f"Could not resolve session_identifier {ident!r} for scoped lease.")
    return True, conv_id, ""
