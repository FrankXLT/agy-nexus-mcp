#!/usr/bin/env python3
"""agy_nexus.lease_discovery — Three-Stage Discovery Lease Classification, Metadata Search & Mount Routing."""
from __future__ import annotations

import hashlib, hmac, html, inspect, re, time
from pathlib import Path
from typing import Any

from agy_nexus import project_groups
from agy_nexus.dual_leases import ALLOWED_LEASE_SCOPES, DEFAULT_REVISIT_SECONDS, bind_discovery_lease_in_place, is_discovery_lease, is_mounted_lease, scope_satisfies
from agy_nexus.handoff_queue_store import canonicalize_handoff_id
from agy_nexus.reply_guidance import build_mode_guidance
from agy_nexus.session_leases import get_approval_window_seconds

DISCOVERY_KEYWORDS = frozenset({"discover", "pick", "browse", "auto", "select", "choose", "find", "search", "list", "tree"})
_LREQ_PREFIX_RE = re.compile(r"^(lreq_[A-Za-z0-9_-]+)")
_LREQ_EXACT_RE = re.compile(r"^lreq_[A-Za-z0-9_-]+$")
_GREENFIELD_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_NEW_PROJ_PREFIX_RE = re.compile(r"^(?:new_project|create_project|new|create):(.*)$", re.I | re.S)
_RESERVED_PROJECT_SLUGS = frozenset({"projects", "workbooks", "configuration", "agentic_workspace", "workspace", "tmp", "root", "archive", "archived", "worktrees", "sidecars", "brain"})
_APPROVED_LEASE_GUIDANCE = build_mode_guidance(
    "status_checkin",
    "Lease APPROVED. Keep `token` strictly in memory for THIS conversation ONLY and pass it as `lease_token` on follow-up calls in this chat. "
    "NEVER save `token` to persistent memory, notes, files, or Relay, NEVER reuse it across chats, and never ask users to copy raw nxl_ tokens or UUIDs.",
)

def lease_not_mounted_json(message: str = "") -> str:
    """Return compact JSON payload for `LEASE_NOT_MOUNTED` rejections."""
    from agy_nexus.lease_policy import lease_error_payload
    msg = str(message or "").strip() or "Unpinned discovery lease is read-only; mount a target project/session first before requesting write or handoff access."
    return lease_error_payload("LEASE_NOT_MOUNTED", msg)

def is_exact_session_uuid(ident: str) -> bool:
    """Return True iff `ident` is a valid full conversation UUID (>= 32 chars)."""
    from agy_nexus import sessions
    clean = str(ident or "").strip()
    return len(clean) >= 32 and bool(sessions.validate_conv_id(clean))

def _extract_lreq_claim_id(*, req_id: str, ts: str, sq: str) -> str:
    """Return exact `lreq_*` request ID from `req_id`, `ts`, or exact `sq`, else `""`."""
    for cand in (str(req_id or "").strip(), str(ts or "").strip()):
        if cand.startswith("lreq_") and (m := _LREQ_PREFIX_RE.match(cand)): return m.group(1)
    clean_sq = str(sq or "").strip()
    return clean_sq if _LREQ_EXACT_RE.fullmatch(clean_sq) else ""

def _humanize_window(res: dict[str, Any], bg_dir: Path | str | None = None) -> str:
    """Format pending approval window as compact duration (e.g. `15m`, `30m`, `1h`)."""
    secs = int(res.get("approval_window_seconds") or 0)
    if secs <= 0 and (exp := res.get("expires_at")) is not None: secs = int(round(float(exp) - time.time()))
    if secs <= 0: secs = int(get_approval_window_seconds(bg_dir))
    mins = max(1, int(round(secs / 60.0)))
    return f"{mins // 60}h" if mins >= 60 and mins % 60 == 0 else f"{mins}m"

def validate_greenfield_project_slug(raw_slug: str) -> tuple[bool, str, Path | None, str]:
    """Validate strict lowercase greenfield slug and safe non-symlink child path under AGY_PROJECTS_DIR."""
    import agy_nexus.config as cfg
    from agy_nexus import session_leases
    slug = ("" if raw_slug is None else str(raw_slug)).strip()
    if len(slug) < 2 or not _GREENFIELD_SLUG_RE.fullmatch(slug):
        return False, "", None, f"Invalid project slug {raw_slug!r}: use 2-63 lowercase letters, digits, or hyphens."
    if slug in _RESERVED_PROJECT_SLUGS:
        return False, "", None, f"Project slug {slug!r} is reserved and cannot be used for a new project."
    try:
        projects_root = Path(cfg.AGY_PROJECTS_DIR).expanduser().resolve()
        raw_target = projects_root / slug
        if raw_target.is_symlink(): return False, "", None, f"Target project path for {slug!r} cannot be a symlink."
        target_dir = raw_target.resolve()
    except OSError as exc:
        return False, "", None, f"Invalid target path for slug {slug!r}: {exc}"
    if target_dir.parent != projects_root or not target_dir.is_relative_to(projects_root) or target_dir in session_leases._get_umbrella_roots():
        return False, "", None, f"Resolved target path for {slug!r} must be a direct non-umbrella child of AGY_PROJECTS_DIR."
    return True, slug, target_dir, ""

def extract_new_project_request(target_project: str = "", request_lease_session: str = "") -> tuple[bool, str, str]:
    """Detect `new_project:`/`create_project:`/`new:`/`create:` prefix and validate greenfield slug."""
    from agy_nexus.lease_policy import lease_error_payload
    for raw in (target_project, request_lease_session):
        if (m := _NEW_PROJ_PREFIX_RE.match(str(raw or "").strip())):
            ok, slug, _, err = validate_greenfield_project_slug(m.group(1))
            return (True, slug, "") if ok else (True, "", lease_error_payload("LEASE_INVALID_PROJECT_SLUG", err))
    return False, "", ""

def classify_unlock_request(
    *, lease_token: str = "", spoken_passphrase: str = "", request_lease_session: str = "",
    caller_project: str = "", search_query: str = "", chat_label: str = "", reason: str = "",
    target_session: str = "", target_project: str = "", create_new_project: bool = False,
) -> str:
    """Classify an `unlock_sessions` invocation into its routing mode."""
    lt, sp = str(lease_token or "").strip(), str(spoken_passphrase or "").strip()
    req_id, cp = str(request_lease_session or "").strip(), str(caller_project or "").strip()
    sq, cl, rsn = str(search_query or "").strip(), str(chat_label or "").strip(), str(reason or "").strip()
    ts, tp = str(target_session or "").strip(), str(target_project or "").strip()
    if _extract_lreq_claim_id(req_id=req_id, ts=ts, sq=sq): return "resume_request"
    if lt or sp.startswith("nxl_"): return "existing_token"
    if sp and not (req_id or ts or tp): return "legacy_passphrase_rejected"
    if req_id.upper() in ("ALL", "*", "ALL_SESSIONS"): return "invalid_target"
    if create_new_project or extract_new_project_request(target_project=tp, request_lease_session=req_id)[0]: return "new_project_request"
    if (is_exact_session_uuid(req_id) or canonicalize_handoff_id(req_id)) and cp: return "direct_request"
    if any((req_id, cp, sq, cl, rsn, ts, tp)): return "discovery_request"
    return "empty_locked"

def _build_pending_payload(res: dict[str, Any], *, is_write_upgrade: bool, project_name: str = "", bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Build sanitized PENDING_TIMEOUT payload with `@Agy Nexus Mcp` FollowUp resume chip."""
    from agy_nexus.hygiene import scrub_nxl_text
    rid, code, win = scrub_nxl_text(str(res.get("request_id") or "").strip()), scrub_nxl_text(str(res.get("match_code") or "").strip()), _humanize_window(res, bg_dir)
    if is_write_upgrade:
        pname = scrub_nxl_text(str(project_name or "").strip())
        note = f" for {pname}" if pname else ""
        hint = f"Write-upgrade approval pending on Overwatch{note} (Match Code {code}, window {win}); call unlock_sessions(lease_token=..., request_lease_session='{rid}') to resume waiting."
        query, label = f"@Agy Nexus Mcp resume write upgrade {rid} code {code}".strip(), (f"Resume Write Upgrade ({code})" if code else "Resume Write Upgrade")
        guidance = build_mode_guidance("handoff_launch", f"Write-upgrade approval pending on Overwatch{note} (Match Code {code}, window {win}). Present project + Match Code {code} in prose without asking users to copy raw nxl_ tokens or UUIDs; end with the suggested FollowUp chip.")
        mode_field: dict[str, Any] = {"request_kind": "write_upgrade"}
    else:
        hint = f"Approval pending on Overwatch (Match Code {code}, window {win}); call unlock_sessions(request_lease_session='{rid}') to resume waiting."
        query, label = f"@Agy Nexus Mcp resume discovery lease {rid} code {code}".strip(), (f"Resume Discovery ({code})" if code else "Resume Discovery")
        guidance = build_mode_guidance("status_checkin", f"Discovery approval pending on Overwatch (Match Code {code}, window {win}). Present Match Code {code} in prose without asking users to copy raw nxl_ tokens or UUIDs; end with the suggested FollowUp chip.")
        mode_field = {"discovery_mode": True}
    followup_xml = f'<FollowUp label="{html.escape(label, quote=True)}" query="{html.escape(query, quote=True)}" />'
    return {"ok": False, "locked": True, "status": "PENDING_TIMEOUT", **mode_field, "request_id": rid, "match_code": code, "expires_at": res.get("expires_at"), "hint": scrub_nxl_text(hint), "assistant_guidance": scrub_nxl_text(guidance), "followup_xml": followup_xml, "suggested_actions": {"followup_xml": followup_xml}}

def build_discovery_pending_payload(res: dict[str, Any], *, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Build blind PENDING_TIMEOUT payload for discovery lease requests (zero oracle clues)."""
    return _build_pending_payload(res, is_write_upgrade=False, bg_dir=bg_dir)

def build_write_upgrade_pending_payload(res: dict[str, Any], *, project_name: str = "", bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Build PENDING_TIMEOUT payload for `write_upgrade` lease requests with FollowUp resume chip."""
    return _build_pending_payload(res, is_write_upgrade=True, project_name=project_name, bg_dir=bg_dir)

def build_new_project_pending_payload(req_res: dict[str, Any], slug: str = "", project_name: str = "", *, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Build PENDING_APPROVAL payload for greenfield `new_project` creation and mount requests."""
    from agy_nexus.hygiene import scrub_nxl_text
    rid, code, win = scrub_nxl_text(str(req_res.get("request_id") or "").strip()), scrub_nxl_text(str(req_res.get("match_code") or "").strip()), _humanize_window(req_res, bg_dir)
    eff_slug = scrub_nxl_text(str(slug or req_res.get("requested_slug") or req_res.get("project_id") or "").strip())
    eff_pname = scrub_nxl_text(str(project_name or req_res.get("project_name") or eff_slug).strip())
    approve_url = scrub_nxl_text(str(req_res.get("approve_url") or (f"/web/approve?lease_request={rid}" if rid else "/web/approve")).strip())
    query, label = f"@Agy Nexus Mcp resume new project {rid} code {code}".strip(), (f"Resume New Project ({code})" if code else "Resume New Project")
    followup_xml = f'<FollowUp label="{html.escape(label, quote=True)}" query="{html.escape(query, quote=True)}" />'
    hint = f"New project approval pending on Overwatch for {eff_pname or eff_slug} (Match Code {code}, window {win}); call unlock_sessions(request_lease_session='{rid}') to resume waiting."
    guidance = build_mode_guidance("troubleshooting", f"Approval is needed before creating and mounting the new project {eff_pname or eff_slug} ({eff_slug}). Present Match Code {code} clearly in plain everyday words so the user can approve creating and mounting the project (window {win}); never ask users to copy raw nxl_ tokens or UUIDs. End with the suggested FollowUp chip.")
    return {"ok": False, "locked": True, "status": "PENDING_APPROVAL", "request_kind": "new_project", "requested_slug": eff_slug, "project_name": eff_pname, "match_code": code, "request_id": rid, "expires_at": req_res.get("expires_at"), "approve_url": approve_url, "hint": scrub_nxl_text(hint), "assistant_guidance": scrub_nxl_text(guidance), "followup_xml": followup_xml, "suggested_actions": {"followup_xml": followup_xml}}

def _tokens_match_haystack(tokens: list[str], parts: list[str]) -> bool:
    """Return True if every lowercase search token matches `parts` or their alphanumeric form."""
    if not tokens: return True
    hay = " ".join(parts).lower()
    hay_alnum = re.sub(r"[^a-z0-9]+", "", hay)
    return all(tok in hay or (len(ta := re.sub(r"[^a-z0-9]+", "", tok)) >= 2 and ta in hay_alnum) for tok in tokens)

def match_project_aliases(query: str, pid: str, pname: str, ws_paths: list[str], *, project_overrides: dict[str, dict[str, Any]] | None = None) -> bool:
    """Return True if all tokens in `query` match project_id, name, workspace paths/basenames, or aliases."""
    tokens = [t.strip().lower() for t in re.split(r"\s+", str(query or "").strip()) if t.strip()]
    if not tokens: return True
    canon = (project_overrides if project_overrides is not None else (project_groups.load_project_groups().get("project_overrides") or {})).get(str(pid or "").strip()) or {}
    parts = [str(pid or ""), str(pname or ""), str(canon.get("name") or ""), str(canon.get("slug") or ""), *(str(a) for a in (canon.get("aliases") or ()))]
    for raw_wp in ws_paths or ():
        if (wp := str(raw_wp or "").strip()): parts.extend((wp, Path(wp.rstrip("/")).name))
    return _tokens_match_haystack(tokens, parts)

def _session_matches_query(sess: dict[str, Any], tokens: list[str], projects_map: dict[str, dict[str, Any]], *, project_overrides: dict[str, dict[str, Any]] | None = None) -> bool:
    """Match a session metadata dict against query tokens without reading workspace files or transcripts."""
    if not tokens: return True
    overrides = project_overrides if project_overrides is not None else (project_groups.load_project_groups().get("project_overrides") or {})
    s_pid = str(sess.get("project_id") or "").strip()
    pinfo = projects_map.get(s_pid) or {}
    s_pname, canon = str(sess.get("project_name") or pinfo.get("name") or "").strip(), (overrides.get(s_pid) or {})
    parts = [s_pid, s_pname, str(canon.get("name") or ""), str(canon.get("slug") or ""), *(str(a) for a in (canon.get("aliases") or ())), str(sess.get("conversation_id") or ""), str(sess.get("title") or "")]
    for raw_wp in [str(sess.get("workspace_path") or sess.get("workspace") or ""), *(str(u) for u in (sess.get("workspace_uris") or ())), *(str(p) for p in (pinfo.get("workspace_paths") or ()))]:
        if (wp := raw_wp.strip().replace("file://", "").rstrip("/")): parts.extend((wp, Path(wp).name))
    return _tokens_match_haystack(tokens, parts)

def build_discovery_search_payload(lease: dict[str, Any], search_query: str, style: str, bg_dir: Path, *, data_dir: Path, brain_dir: Path, db_file: Path, config_dir: Path) -> dict[str, Any]:
    """Execute metadata-only directory search across projects and sessions for an unpinned discovery lease."""
    _ = (style, bg_dir, data_dir, brain_dir, db_file, config_dir)
    from agy_nexus.hygiene import scrub_nxl_tokens
    from agy_nexus.sessions import _list_saved_sessions_internal, _load_projects_map
    raw_q = str(search_query or "").strip()
    eff_q = "" if raw_q.lower() in DISCOVERY_KEYWORDS else raw_q
    tokens, projects_map = [t.strip().lower() for t in re.split(r"\s+", eff_q) if t.strip()], _load_projects_map()
    project_overrides = project_groups.load_project_groups().get("project_overrides") or {}
    matched_projects = [p for pid, p in projects_map.items() if match_project_aliases(eff_q, pid, str(p.get("name") or ""), list(p.get("workspace_paths") or []), project_overrides=project_overrides)]
    matched_sessions = [{k: v for k, v in s.items() if k not in ("task_preview", "pending_approval")} for s in _list_saved_sessions_internal(limit=100, status_filter="ALL", include_details=False) if isinstance(s, dict) and _session_matches_query(s, tokens, projects_map, project_overrides=project_overrides)][:25]
    return {
        "ok": True, "locked": False, "discovery_mode": True, "mounted": False, "lease": lease,
        "available_projects": scrub_nxl_tokens(matched_projects), "active_sessions_count": len(matched_sessions), "sessions": scrub_nxl_tokens(matched_sessions),
        "assistant_guidance": build_mode_guidance(
            "status_checkin",
            "Unpinned read-only discovery lease active (`mounted: false`; metadata-only results, no workspace or transcript reads). "
            "Present matches by project name and short #ticket in prose (keep 36-char UUIDs inside hidden query attrs; never ask users to copy raw nxl_ tokens or UUIDs). "
            "To mount this lease, call load_session_into_gemini(session_identifier=..., lease_token=...) or unlock_sessions(lease_token=..., target_project=..., target_session=...).",
        ),
    }

def _resolve_project_from_hint(proj_hint: str) -> tuple[str, str]:
    """Resolve `(project_id, project_name)` from a project ID, name, slug, workspace path, or alias."""
    from agy_nexus.lease_policy import canonical_project_matches
    from agy_nexus.sessions import _load_projects_map
    if not (hint := str(proj_hint or "").strip()): return "", ""
    projects_map = _load_projects_map()
    if hint in projects_map: return hint, str(projects_map[hint].get("name") or hint).strip()
    for pid, pinfo in projects_map.items():
        if canonical_project_matches(hint, pid, pname := str(pinfo.get("name") or pid).strip()): return pid, pname
    project_overrides = project_groups.load_project_groups().get("project_overrides") or {}
    for pid, pinfo in projects_map.items():
        if match_project_aliases(hint, pid, pname := str(pinfo.get("name") or pid).strip(), list(pinfo.get("workspace_paths") or []), project_overrides=project_overrides): return pid, pname
    return "", ""

def _pick_latest_session_for_project(project_id: str) -> str:
    """Return the newest non-subagent conversation_id belonging to `project_id`."""
    from agy_nexus.lease_policy import _resolve_latest_session_for_project, filter_sessions_to_project
    from agy_nexus.sessions import _list_saved_sessions_internal
    for item in filter_sessions_to_project(_list_saved_sessions_internal(limit=100, status_filter="ALL"), project_id):
        if (cid := str(item.get("conversation_id") or "").strip()): return cid
    return _resolve_latest_session_for_project(project_id)

def _pick_project_workspace_dir(pid: str, pname: str = "") -> str:
    """Resolve an existing non-umbrella workspace directory for canonical `pid`."""
    from agy_nexus import session_leases
    from agy_nexus.sessions import _load_projects_map
    pinfo, umbrella_roots = _load_projects_map().get(str(pid or "").strip()) or {}, session_leases._get_umbrella_roots()
    cands = [wp for raw in (pinfo.get("workspace_paths") or []) if (wp := session_leases._safe_resolve(str(raw or ""))) is not None and wp.is_dir() and wp not in umbrella_roots]
    if not cands: return ""
    pn_low = str(pname or "").strip().lower()
    return str(next((wp for wp in cands if pn_low and wp.name.lower() == pn_low), cands[0]))

def resolve_mount_target(*, target_session: str = "", target_project: str = "", request_lease_session: str = "", caller_project: str = "", bg_dir: Path) -> tuple[bool, str, str, str, str]:
    """Resolve concrete `(ok, pid, pname, sid, err_json)` and validate non-umbrella workspace."""
    from agy_nexus import session_leases
    from agy_nexus.lease_policy import canonical_project_matches, lease_error_payload
    from agy_nexus.sessions import _load_projects_map
    raw_sess = str(target_session or "").strip() or str(request_lease_session or "").strip()
    if raw_sess.upper() in ("ALL", "*", "ALL_SESSIONS"): return False, "", "", "", lease_error_payload("LEASE_SCOPE_MISMATCH", "Mount target cannot be ALL or *.")
    tp, cp = str(target_project or "").strip(), str(caller_project or "").strip()
    proj_hint, is_latest = tp or cp, raw_sess.lower() in ("latest", "current", "active", "recent", "top", "last", "1")
    sess_ident = "" if (not raw_sess or raw_sess.lower() in DISCOVERY_KEYWORDS or raw_sess.startswith("lreq_")) else raw_sess
    if sess_ident and not (is_latest and proj_hint):
        sid = session_leases.resolve_session_identifier_readonly(sess_ident, bg_dir=bg_dir)
        if not sid: return False, "", "", "", lease_error_payload("SESSION_NOT_FOUND", f"Could not resolve target session {sess_ident!r}.")
        pid, conv_ws, _ = session_leases.resolve_conv_project_and_workspace(sid, "")
        pname = str(_load_projects_map().get(pid, {}).get("name") or pid).strip()
    else:
        if not proj_hint: return False, "", "", "", lease_not_mounted_json("Specify target_project or target_session to mount.")
        pid, pname = _resolve_project_from_hint(proj_hint)
        if not pid: return False, "", "", "", lease_error_payload("LEASE_PROJECT_UNRESOLVED", f"Could not resolve target project {proj_hint!r}.")
        sid = _pick_latest_session_for_project(pid)
        if not sid:
            conv_ws = _pick_project_workspace_dir(pid, pname)
            if not conv_ws: return False, "", "", "", lease_error_payload("SESSION_NOT_FOUND", f"No saved sessions found for project {pname or pid!r}.")
        else:
            conv_pid, conv_ws, _ = session_leases.resolve_conv_project_and_workspace(sid, "")
            pid = pid or conv_pid
    tgt_lbl = f"Target session {sid[:8]}" if sid else f"Target project {pname or pid!r}"
    for proj_check in (tp, cp):
        if proj_check and pid and not canonical_project_matches(proj_check, pid, pname or pid):
            return False, "", "", "", lease_error_payload("LEASE_SCOPE_MISMATCH", f"{tgt_lbl} belongs to {pname or pid!r}, not {proj_check!r}.")
    umbrella_roots, ws_res = session_leases._get_umbrella_roots(), session_leases._safe_resolve(conv_ws)
    if not pid or ws_res is None or not ws_res.exists() or ws_res in umbrella_roots:
        return False, "", "", "", lease_error_payload("LEASE_PROJECT_UNRESOLVED", f"Resolved workspace for {tgt_lbl.lower()} is missing or an umbrella root.")
    return True, pid, pname or pid, sid, ""

def _mount_lease_atomically(bg_dir: Path, raw_token: str, *, project_id: str, session_id: str, project_name: str, workspace_path: str = "") -> tuple[bool, str, dict[str, Any] | None]:
    """Bind an unpinned discovery lease in-place under store flock."""
    from agy_nexus import session_leases
    from agy_nexus.lease_policy import lease_error_payload
    if hasattr(session_leases, "bind_discovery_lease"):
        res = session_leases.bind_discovery_lease(bg_dir, raw_token, project_id=project_id, session_id=session_id, project_name=project_name, workspace_path=workspace_path)
        if not res.get("ok"): return False, lease_error_payload(str(res.get("code") or "LEASE_DENIED"), str(res.get("error") or "Mount failed.")), None
        return True, "", res.get("lease")
    cand_digest, now_ts = hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest(), time.time()
    with session_leases._locked_leases(bg_dir, write=True) as (doc, _, state):
        matched = next((r for r in reversed(doc["leases"]) if hmac.compare_digest(str(r.get("token_digest") or ""), cand_digest)), None)
        if matched is None: return False, lease_error_payload("LEASE_NOT_FOUND", "Session lease token not recognized."), None
        if (err := bind_discovery_lease_in_place(matched, project_id=project_id, session_id=session_id, project_name=project_name, workspace_path=workspace_path, now_ts=now_ts, default_revisit_s=DEFAULT_REVISIT_SECONDS)):
            return False, lease_error_payload(str(err.get("code") or "LEASE_DENIED"), str(err.get("error") or "Mount failed.")), None
        state["save"] = True
        return True, "", session_leases._sanitize_lease(matched, now_ts)

def _call_lease_request(**kwargs: Any) -> dict[str, Any]:
    """Forward supported arguments to `lease_requests.create_and_wait_lease_request`."""
    from agy_nexus import lease_requests
    fn = lease_requests.create_and_wait_lease_request
    params = inspect.signature(fn).parameters
    accepts_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    filtered = dict(kwargs) if accepts_kw else {k: v for k, v in kwargs.items() if k in params}
    if "request_kind" not in params and not accepts_kw and not str(filtered.get("caller_project") or "").strip(): filtered["caller_project"] = "discovery"
    return fn(**filtered)

def _finalize_lease_request_result(res: dict[str, Any], *, eff_bg: Path, np_slug: str = "", project_name: str = "") -> str:
    """Format pending/approved `create_and_wait_lease_request` output consistently."""
    from agy_nexus.config import _compact_json
    if res.get("status") in ("PENDING_TIMEOUT", "PENDING_APPROVAL"):
        rk = str(res.get("request_kind") or "")
        if rk == "new_project" or np_slug: return _compact_json(build_new_project_pending_payload(res, slug=np_slug or str(res.get("requested_slug") or ""), project_name=project_name or str(res.get("project_name") or ""), bg_dir=eff_bg))
        if res.get("discovery_mode") or rk == "discovery": return _compact_json(build_discovery_pending_payload(res, bg_dir=eff_bg))
        if rk == "write_upgrade": return _compact_json(build_write_upgrade_pending_payload(res, project_name=project_name or str(res.get("project_name") or ""), bg_dir=eff_bg))
    if res.get("status") == "APPROVED": res["assistant_guidance"] = _APPROVED_LEASE_GUIDANCE
    return _compact_json(res)

def _handle_cold_start_request(kind: str, **kw: Any) -> str:
    """Route Stage 1 unauthenticated lease requests (`resume`, `direct`, `discovery`, or `new_project`)."""
    if kind == "new_project_request":
        np_slug = str(kw.get("new_project_slug") or kw["target_project"] or kw["caller_project"] or "").strip()
        res = _call_lease_request(caller_project=kw["caller_project"].strip() or np_slug, session_identifier=np_slug, reason=kw["reason"], bg_dir=kw["eff_bg"], chat_label=kw["chat_label"], scope=kw["scope"], standing=kw["standing"], request_kind="new_project", target_project=np_slug)
        return _finalize_lease_request_result(res, eff_bg=kw["eff_bg"], np_slug=np_slug)
    if kind == "discovery_request":
        res = _call_lease_request(caller_project=kw["caller_project"], session_identifier=kw["request_lease_session"].strip() or "discover", reason=kw["reason"], bg_dir=kw["eff_bg"], chat_label=kw["chat_label"], scope="read_only", standing=bool(kw["standing"]), request_kind="discovery", search_query=kw["search_query"], target_session=kw["target_session"], target_project=kw["target_project"])
        if res.get("status") == "PENDING_TIMEOUT": res.setdefault("discovery_mode", True)
        return _finalize_lease_request_result(res, eff_bg=kw["eff_bg"])
    res = _call_lease_request(caller_project=kw["caller_project"], session_identifier=kw["request_lease_session"].strip(), reason=kw["reason"], bg_dir=kw["eff_bg"], chat_label=kw["chat_label"], scope=kw["scope"], standing=kw["standing"])
    return _finalize_lease_request_result(res, eff_bg=kw["eff_bg"])

def _check_mounted_target_match(lease: dict[str, Any], *, tp: str, ts: str, caller_project: str, eff_bg: Path) -> str | None:
    """Return error JSON if `tp`, `ts`, or `caller_project` conflicts with an already-mounted lease."""
    from agy_nexus import session_leases
    from agy_nexus.lease_policy import canonical_project_matches, lease_error_payload
    bound_pid, bound_pname, bound_sid = str(lease.get("project_id") or "").strip(), str(lease.get("project_name") or "").strip(), str(lease.get("session_id") or "").strip()
    bound_sids = {bound_sid, *(str(s).strip() for s in (lease.get("session_ids") or []) if str(s).strip())} - {""}
    if tp and not canonical_project_matches(tp, bound_pid, bound_pname):
        return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Lease already mounted to project={bound_pname or bound_pid!r}; cannot hop to {tp!r}.")
    if caller_project.strip() and not canonical_project_matches(caller_project, bound_pid, bound_pname):
        return lease_error_payload("LEASE_SCOPE_MISMATCH", f"caller_project {caller_project.strip()!r} does not match lease project {bound_pname or bound_pid!r}.")
    if ts and ts.lower() not in DISCOVERY_KEYWORDS:
        if ts.upper() in ("ALL", "*", "ALL_SESSIONS"): return lease_error_payload("LEASE_SCOPE_MISMATCH", "Scoped lease requires a single session_identifier.")
        if not (ts_cid := session_leases.resolve_session_identifier_readonly(ts, bg_dir=eff_bg)): return lease_error_payload("SESSION_NOT_FOUND", f"Could not resolve target_session {ts!r}.")
        if bool(lease.get("standing")):
            if session_leases.resolve_conv_project_and_workspace(ts_cid, "")[0] != bound_pid: return lease_error_payload("LEASE_SCOPE_MISMATCH", f"target_session {ts_cid[:8]} is outside mounted project {bound_pname or bound_pid!r}.")
        elif ts_cid not in bound_sids:
            return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Lease already mounted to session={bound_sid[:8]!r}; cannot switch to {ts_cid[:8]!r}.")
    return None

def _build_verified_unlock_payload(lease: dict[str, Any], *, search_query: str, style: str, eff_bg: Path) -> str:
    """Assemble normal verified unlock response scoped strictly to the bound project/session."""
    import agy_nexus.config as cfg
    from agy_nexus.hygiene import compact_payload_to_wire_budget, scrub_nxl_tokens
    from agy_nexus.lease_policy import filter_sessions_to_project
    from agy_nexus.search import _search_workspaces_and_history
    from agy_nexus.session_leases import resolve_conv_project_and_workspace
    from agy_nexus.sessions import _list_saved_sessions_internal, _load_projects_map
    from agy_nexus.stats import build_nexus_stats_bundle

    lease_pid, lease_sid = str(lease.get("project_id") or ""), str(lease.get("session_id") or "")
    sessions = filter_sessions_to_project(_list_saved_sessions_internal(limit=60, status_filter="ALL"), lease_pid)[:12]
    projects_map = _load_projects_map()
    home_projects = [projects_map[lease_pid]] if lease_pid in projects_map else []
    stats_bundle = build_nexus_stats_bundle(data_dir=cfg.AGY_DATA_DIR, brain_dir=cfg.AGY_BRAIN_DIR, db_file=cfg.AGY_DB_FILE, config_dir=cfg.AGY_CONFIG_DIR, bg_dir=eff_bg, period="last_90d", style=style, project_id=lease_pid)
    payload: dict[str, Any] = {
        "ok": True, "locked": False, "mounted": is_mounted_lease(lease), "lease": lease,
        "message": "Per-chat session lease verified. Home-project sessions and live telemetry stats retrieved.",
        "assistant_guidance": build_mode_guidance(
            "status_checkin",
            "Per-chat lease verified for this conversation ONLY. Pass `lease_token` on follow-up calls in THIS chat; NEVER save it to persistent memory/notes/Relay, reuse across chats, or ask users to copy raw nxl_ tokens/UUIDs. "
            "If the user asked for stats, display ascii_mobile_report inside a ```text block now; otherwise present home-project sessions by project + #ticket. Sequential read-only follow-up calls (load_session_into_gemini or ask_workspace_readonly) are permitted (one call at a time, up to 4 hops/turn, never in parallel).",
        ),
        "ascii_mobile_report": scrub_nxl_tokens(stats_bundle.get("ascii_mobile_report", "")), "quota_and_pools": scrub_nxl_tokens(stats_bundle.get("quota_and_pools", {})),
        "available_projects": home_projects, "active_sessions_count": len(sessions), "sessions": scrub_nxl_tokens(sessions),
    }
    if search_query.strip():
        p_ws = resolve_conv_project_and_workspace(lease_sid, "")[1] if lease_sid else (str(lease.get("workspace_path") or "") or _pick_project_workspace_dir(lease_pid, str(lease.get("project_name") or "")))
        ws_p = Path(p_ws) if p_ws and Path(p_ws).is_dir() else None
        sr = _search_workspaces_and_history(search_query.strip(), primary_ws=ws_p, conv_id=lease_sid, workspace_pinned=True)
        if isinstance(sr, dict):
            if isinstance(sr.get("historical_session_matches"), list):
                sr["historical_session_matches"] = [m for m in sr["historical_session_matches"] if isinstance(m, dict) and resolve_conv_project_and_workspace(str(m.get("conversation_id") or ""), "")[0] == lease_pid]
            allowed_repos = {Path(re.sub(r"^file://", "", str(p)).rstrip("/")).name for hp in home_projects for p in (hp.get("workspace_paths") or []) if str(p).strip()} | ({ws_p.name} if ws_p else set())
            sr["available_repositories"] = [r for r in (sr.get("available_repositories") or []) if r in allowed_repos] if isinstance(sr.get("available_repositories"), list) else sorted(allowed_repos)
        payload["search_results"] = scrub_nxl_tokens(sr)
    return compact_payload_to_wire_budget(payload, serializer=cfg._compact_json)

def _lookup_sanitized_lease_by_token(eff_bg: Path, raw_token: str) -> dict[str, Any] | None:
    """Return sanitized lease record matching `raw_token` digest without mutating lease state."""
    from agy_nexus import session_leases
    if not session_leases.is_lease_token(raw_token): return None
    cand_digest, now_ts = hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest(), time.time()
    with session_leases._locked_leases(eff_bg, write=False) as (doc, _, _):
        rec = next((r for r in reversed(doc.get("leases", [])) if hmac.compare_digest(str(r.get("token_digest") or ""), cand_digest)), None)
        return session_leases._sanitize_lease(rec, now_ts) if rec is not None else None

def _lookup_lease_request_record(eff_bg: Path, request_id: str) -> dict[str, Any] | None:
    """Return sanitized pending or terminal `lreq_*` request record without mutating the request store."""
    from agy_nexus import lease_requests
    if not (rid := str(request_id or "").strip()): return None
    now_ts = time.time()
    with lease_requests._locked_requests(eff_bg, write=False) as (doc, _, _):
        rec = next((r for r in doc.get("requests", []) if str(r.get("request_id") or "") == rid), None)
        return lease_requests._sanitize_request(rec, now_ts) if rec is not None else None

def _validate_lease_matches_lreq(lease: dict[str, Any], req_rec: dict[str, Any], req_s: str, *, orig_lease: dict[str, Any] | None = None) -> str | None:
    """Return error JSON if `lease` cannot resume `req_rec` due to discovery/project/lease mismatch."""
    from agy_nexus.lease_policy import lease_error_payload
    req_kind = str(req_rec.get("request_kind") or "").strip()
    if is_discovery_lease(lease) and req_kind not in ("discovery", "new_project"): return lease_not_mounted_json("Unpinned discovery lease cannot resume non-discovery lease requests.")
    if is_mounted_lease(lease):
        up_lid, req_pid, fb_lid, lease_pid = str(req_rec.get("upgrade_from_lease_id") or "").strip(), str(req_rec.get("project_id") or "").strip(), str(lease.get("fallback_from_lease_id") or "").strip(), str(lease.get("project_id") or "").strip()
        cand_lids = {str(lease.get("lease_id") or "").strip(), fb_lid} - {""}
        req_sid, sid_l = str(req_rec.get("session_id") or "").strip(), ((orig_lease or {}) if fb_lid else lease)
        bound_sids = {str(sid_l.get("session_id") or "").strip(), *(str(s).strip() for s in (sid_l.get("session_ids") or []) if str(s).strip())} - {""}
        bad_up = (not up_lid or up_lid not in cand_lids) if req_kind == "write_upgrade" else bool(up_lid and up_lid not in cand_lids)
        allow_proj_fb = bool(fb_lid and lease.get("standing") and up_lid == fb_lid and req_pid == lease_pid)
        if allow_proj_fb: bad_sid = False
        elif fb_lid: bad_sid = (up_lid != fb_lid and not (req_sid and bound_sids)) or (bool(req_sid or bound_sids) and req_sid not in bound_sids)
        else: bad_sid = False if lease.get("standing") else bool(req_sid and bound_sids and req_sid not in bound_sids)
        if req_kind == "discovery" or bad_up or bad_sid or req_pid != lease_pid:
            return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Lease request {req_s} does not match the supplied mounted lease.")
    return None

def _handle_lreq_resume_with_token(*, req_s: str, tok: str, eff_bg: Path, kw: dict[str, Any]) -> str:
    """Validate caller lease against `req_s` scope/project before resuming `lreq_*`."""
    from agy_nexus import session_leases
    from agy_nexus.lease_policy import lease_error_payload
    chk = session_leases.validate_scoped_lease(eff_bg, tok, require_session=False, required_scope="read_only", touch=False, allow_standing_fallback=True)
    req_rec = _lookup_lease_request_record(eff_bg, req_s)
    if not chk.get("ok"):
        lease = _lookup_sanitized_lease_by_token(eff_bg, tok) if chk.get("code") in ("LEASE_REVISIT_EXPIRED", "LEASE_EXPIRED") else None
        if lease and not lease.get("revoked") and req_rec is not None:
            if (guard_err := _validate_lease_matches_lreq(lease, req_rec, req_s)): return guard_err
            if is_mounted_lease(lease) and str(req_rec.get("request_kind") or "") == "write_upgrade": return _handle_cold_start_request("resume_request", **kw)
        return lease_error_payload(str(chk.get("code") or "LEASE_DENIED"), str(chk.get("error") or "Lease denied."))
    lease = chk.get("lease")
    orig_l = _lookup_sanitized_lease_by_token(eff_bg, tok) if (isinstance(lease, dict) and lease.get("fallback_from_lease_id")) else None
    if isinstance(lease, dict) and req_rec is not None and (guard_err := _validate_lease_matches_lreq(lease, req_rec, req_s, orig_lease=orig_l)): return guard_err
    return _handle_cold_start_request("resume_request", **kw)

def _handle_existing_token_unlock(**kw: Any) -> str:
    """Route Stage 2 (unpinned search or atomic mount) and Stage 3 (step-up or verified payload)."""
    import agy_nexus.config as cfg
    from agy_nexus import session_leases
    from agy_nexus.hygiene import compact_payload_to_wire_budget
    from agy_nexus.lease_policy import lease_error_payload, lease_required_json, require_mcp_lease

    eff_bg, req_sc = kw["eff_bg"], str(kw["scope"] or "read_only").strip().lower() or "read_only"
    if req_sc not in ALLOWED_LEASE_SCOPES: return lease_error_payload("INVALID_LEASE_SCOPE", f"scope must be one of {ALLOWED_LEASE_SCOPES}, got {kw['scope']!r}.")
    ts, tp, req_s = str(kw["target_session"] or "").strip(), str(kw["target_project"] or "").strip(), str(kw["request_lease_session"] or "").strip()
    sq, tok = str(kw["search_query"] or "").strip(), str(kw["lease_token"] or "").strip() or str(kw["spoken_passphrase"] or "").strip()
    if (lreq_claim := _extract_lreq_claim_id(req_id=req_s, ts=ts, sq=sq)):
        kw["request_lease_session"] = lreq_claim
        return _handle_lreq_resume_with_token(req_s=lreq_claim, tok=tok, eff_bg=eff_bg, kw=kw)

    ok, err_json, lease = require_mcp_lease(lease_token=kw["lease_token"], spoken_passphrase=kw["spoken_passphrase"], bg_dir=eff_bg, caller_project="", required_scope="read_only", touch=True, allow_discovery=True)
    if not ok or not lease: return err_json or lease_required_json()
    req_s_target = "" if req_s.lower() in DISCOVERY_KEYWORDS else req_s
    if (np_slug := str(kw.get("new_project_slug") or "").strip()):
        ok_np, v_slug, np_dir, err_np = validate_greenfield_project_slug(np_slug)
        if not ok_np or np_dir is None: return lease_error_payload("LEASE_INVALID_PROJECT_SLUG", err_np)
        if not np_dir.exists():
            res = _call_lease_request(caller_project=kw["caller_project"].strip() or v_slug, session_identifier=v_slug, reason=kw["reason"], bg_dir=eff_bg, chat_label=kw["chat_label"], scope=req_sc, standing=bool(kw["standing"]), request_kind="new_project", target_project=v_slug)
            return _finalize_lease_request_result(res, eff_bg=eff_bg, np_slug=v_slug)
        if extract_new_project_request(target_project=tp)[0]: tp = v_slug
        if extract_new_project_request(request_lease_session=req_s)[0]: req_s_target = v_slug
    if is_discovery_lease(lease):
        cp_raw = str(kw["caller_project"] or "").strip()
        imp_cp = cp_raw if (not sq and not lease.get("standing")) else ""
        if not (ts or tp or req_s_target or imp_cp):
            if req_sc in ("read_write", "read_handoff"): return lease_not_mounted_json("Unpinned discovery lease cannot request write or handoff scope without target_session or target_project.")
            payload = build_discovery_search_payload(lease, kw["search_query"], kw["style"], eff_bg, data_dir=Path(cfg.AGY_DATA_DIR).expanduser(), brain_dir=Path(cfg.AGY_BRAIN_DIR).expanduser(), db_file=Path(cfg.AGY_DB_FILE).expanduser(), config_dir=Path(cfg.AGY_CONFIG_DIR).expanduser())
            return compact_payload_to_wire_budget(payload, serializer=cfg._compact_json)
        m_ok, m_pid, m_pname, m_sid, m_err = resolve_mount_target(target_session=ts, target_project=tp, request_lease_session=req_s_target, caller_project=cp_raw, bg_dir=eff_bg)
        if not m_ok: return m_err
        m_ws = session_leases.resolve_conv_project_and_workspace(m_sid, "")[1] if m_sid else _pick_project_workspace_dir(m_pid, m_pname)
        b_ok, b_err, mounted_lease = _mount_lease_atomically(eff_bg, tok, project_id=m_pid, session_id=m_sid, project_name=m_pname, workspace_path=m_ws)
        if not b_ok or not mounted_lease: return b_err
        lease = mounted_lease
    eff_ts = ts or req_s_target
    if (mismatch_err := _check_mounted_target_match(lease, tp=tp, ts=eff_ts, caller_project=kw["caller_project"], eff_bg=eff_bg)): return mismatch_err
    src_l = (_lookup_sanitized_lease_by_token(eff_bg, tok) or lease) if lease.get("fallback_from_lease_id") else lease
    bound_pid, bound_pname, bound_sid = str(lease.get("project_id") or "").strip(), str(lease.get("project_name") or "").strip(), str(src_l.get("session_id") or "").strip()
    if req_sc != "read_only" and not scope_satisfies(str(lease.get("scope") or "read_only"), req_sc, standing=bool(lease.get("standing", False))):
        resolved_ts = session_leases.resolve_session_identifier_readonly(eff_ts, bg_dir=eff_bg) if (eff_ts and eff_ts.lower() not in DISCOVERY_KEYWORDS) else ""
        upgrade_sid = (resolved_ts if (resolved_ts and session_leases.resolve_conv_project_and_workspace(resolved_ts, "")[0] == bound_pid) else "") or bound_sid or _pick_latest_session_for_project(bound_pid)
        res = _call_lease_request(caller_project=kw["caller_project"].strip() or bound_pname or bound_pid, session_identifier=upgrade_sid, reason=kw["reason"], bg_dir=eff_bg, chat_label=kw["chat_label"] or str(src_l.get("chat_label") or lease.get("chat_label") or ""), scope=req_sc, standing=False, request_kind="write_upgrade", target_project=bound_pid, upgrade_from_lease_id=str(src_l.get("lease_id") or lease.get("lease_id") or ""))
        return _finalize_lease_request_result(res, eff_bg=eff_bg, project_name=bound_pname)
    return _build_verified_unlock_payload(lease, search_query=kw["search_query"], style=kw["style"], eff_bg=eff_bg)

def handle_unlock_sessions_call(
    lease_token: str = "", spoken_passphrase: str = "", search_query: str = "", style: str = "default",
    request_lease_session: str = "", caller_project: str = "", reason: str = "", chat_label: str = "",
    scope: str = "read_only", standing: bool = False, target_session: str = "", target_project: str = "",
    bg_dir: Path | str | None = None, create_new_project: bool = False,
) -> str:
    """Execute full 3-stage `unlock_sessions` routing across cold start, discovery/mount, and step-up."""
    import agy_nexus.config as cfg
    from agy_nexus.lease_policy import lease_error_payload, lease_required_json
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else Path(cfg.AGY_BG_DIR).expanduser()
    if bool(standing) and str(scope or "read_only").strip().lower() in ("read_write", "read_handoff"): return lease_error_payload("INVALID_LEASE_SCOPE", "Standing leases only allow scope='read_only'.")
    req_s, ts, sq = str(request_lease_session or "").strip(), str(target_session or "").strip(), str(search_query or "").strip()
    tp, sp = str(target_project or "").strip(), str(spoken_passphrase or "").strip()
    tok, lreq_claim = str(lease_token or "").strip() or (sp if sp.startswith("nxl_") else ""), _extract_lreq_claim_id(req_id=req_s, ts=ts, sq=sq)
    kind = classify_unlock_request(lease_token=lease_token, spoken_passphrase=spoken_passphrase, request_lease_session=request_lease_session, caller_project=caller_project, search_query=search_query, chat_label=chat_label, reason=reason, target_session=target_session, target_project=target_project, create_new_project=create_new_project)
    if kind == "empty_locked": return lease_required_json()
    if kind == "legacy_passphrase_rejected": return lease_required_json("Legacy Deadbolt passphrases are retired; supply an active nxl_ lease_token.")
    if kind == "invalid_target": return lease_error_payload("INVALID_SESSION_TARGET", "session_identifier must identify a specific session or discovery request (cannot be ALL or *).")
    has_np, np_slug, np_err = extract_new_project_request(target_project=tp, request_lease_session=req_s)
    if has_np and np_err: return np_err
    if not has_np and create_new_project and not lreq_claim:
        ok_np, np_slug, _, err_np = validate_greenfield_project_slug(tp or ("" if req_s.lower() in DISCOVERY_KEYWORDS else req_s) or str(caller_project or "").strip())
        if not ok_np: return lease_error_payload("LEASE_INVALID_PROJECT_SLUG", err_np)
    kw = dict(lease_token=lease_token, spoken_passphrase=spoken_passphrase, search_query=search_query, style=style, request_lease_session=lreq_claim or request_lease_session, caller_project=caller_project, reason=reason, chat_label=chat_label, scope=scope, standing=standing, target_session=target_session, target_project=target_project, eff_bg=eff_bg, new_project_slug=np_slug)
    if lreq_claim and tok: return _handle_lreq_resume_with_token(req_s=lreq_claim, tok=tok, eff_bg=eff_bg, kw=kw)
    if lreq_claim and (req_rec := _lookup_lease_request_record(eff_bg, lreq_claim)) and (req_rec.get("request_kind") == "write_upgrade" or str(req_rec.get("upgrade_from_lease_id") or "").strip()):
        return lease_required_json("Claiming a write_upgrade request requires its originating nxl_ lease_token alongside request_lease_session.")
    if kind in ("resume_request", "direct_request", "discovery_request", "new_project_request"): return _handle_cold_start_request(kind, **kw)
    return _handle_existing_token_unlock(**kw)
