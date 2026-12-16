#!/usr/bin/env python3
"""
agy_nexus.routing — Deterministic Session Identifier & Cross-Project Handoff Routing.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

from agy_nexus import session_leases
from agy_nexus.config import (
    AGY_BRAIN_DIR,
    AGY_DATA_DIR,
    AGY_GITLAB_DIR,
    AGY_WORKSPACE_DIR,
    SESSION_STATE,
    _save_session_state,
    get_antigravity_config_repo,
    get_workspace_pillar_roots,
)
import agy_nexus.config as cfg
from agy_nexus.dual_leases import _extract_session_ids, is_discovery_lease, is_mounted_lease
from agy_nexus.handoff_queue import resolve_session_from_handoff_id, slugify_token
from agy_nexus.lane_guard import is_archived_workspace_path
from agy_nexus.lease_policy import canonical_project_matches
from agy_nexus.sessions import (
    NEXUS_TITLE_KEYWORDS,
    _list_saved_sessions_internal,
    _load_projects_map,
    resolve_canonical_project_for_workspace,
)
from agy_nexus.workspace import _resolve_workspace_str, normalize_pillar_target_path

def _resolve_session_identifier(ident_raw: str) -> str:
    """Resolve index ('1', '#1', 'latest'), handoff ID ('<repo>-01'), conversation UUID/prefix, title keyword, project name, or workspace URI to a conversation_id."""
    ident = (ident_raw or "").strip()
    if not ident or ident.lower() in ("latest", "current", "active", "recent", "top", "last"):
        ident = "1"
    handoff_conv = resolve_session_from_handoff_id(cfg.AGY_BG_DIR, ident)
    if handoff_conv and (cfg.AGY_BRAIN_DIR / handoff_conv).is_dir():
        return handoff_conv
    ident_num = re.sub(r"^(?:session|index|item|#)\s*", "", ident, flags=re.I).strip()
    idx_map = cfg.SESSION_STATE.get("session_index_map") or {}
    conv_id = idx_map.get(ident_num) or idx_map.get(ident, "")
    if conv_id and (cfg.AGY_BRAIN_DIR / conv_id).is_dir():
        return conv_id

    candidate_id = re.sub(r"[^a-zA-Z0-9_-]", "", ident)
    if candidate_id and len(candidate_id) >= 32 and (cfg.AGY_BRAIN_DIR / candidate_id).is_dir():
        return candidate_id

    sessions = _list_saved_sessions_internal(limit=25, status_filter="ALL", include_subagents=False)
    idx_map = cfg.SESSION_STATE.get("session_index_map") or {}
    conv_id = idx_map.get(ident_num) or idx_map.get(ident, "")
    if conv_id and (cfg.AGY_BRAIN_DIR / conv_id).is_dir():
        return conv_id

    ident_lower = ident.lower()
    for s in sessions:
        sid = str(s.get("conversation_id", ""))
        all_uris = " ".join(str(u) for u in (s.get("workspace_uris") or [])).lower()
        if (
            ident_lower == sid.lower()
            or (len(ident_lower) >= 6 and sid.lower().startswith(ident_lower))
            or ident_lower in str(s.get("title", "")).lower()
            or ident_lower in str(s.get("project_name", "")).lower()
            or ident_lower in str(s.get("workspace_path", "")).lower()
            or ident_lower in all_uris
        ):
            return sid
    return candidate_id if (candidate_id and (cfg.AGY_BRAIN_DIR / candidate_id).is_dir()) else ""

def _session_matches_repo_hint(conv_id: str, repo_hint: str) -> bool:
    """Return True if conv_id's workspace_uris, workspace_path, project mapping, or title matches repo_hint."""
    if not conv_id or not repo_hint:
        return False
    rh = repo_hint.lower().strip("/")
    uris = cfg.SESSION_STATE.get("session_workspace_uris_map", {}).get(conv_id) or []
    ws = str(cfg.SESSION_STATE.get("session_workspace_map", {}).get(conv_id) or "")
    title = str(cfg.SESSION_STATE.get("session_title_map", {}).get(conv_id) or "").lower()
    all_paths = [p for p in ([ws.lower().rstrip("/")] + [str(u).lower().rstrip("/") for u in uris if u]) if p]
    for p in all_paths:
        if p.endswith("/" + rh) or f"/{rh}/" in p:
            return True
    if rh in ("agy-nexus-mcp", "ag-bridge-mcp") and any(
        p.endswith("/antigravity-config") or "/antigravity-config/" in p for p in all_paths
    ) and any(k in title for k in NEXUS_TITLE_KEYWORDS):
        return True
    umb_lower = {str(u).lower().rstrip("/") for u in cfg.get_umbrella_roots()}
    if any(p not in umb_lower for p in all_paths):
        return False
    if rh in ("antigravity-config", "agy-nexus-mcp", "ag-bridge-mcp") and any(k in title for k in NEXUS_TITLE_KEYWORDS):
        return True
    for pinfo in _load_projects_map().values():
        pname = str(pinfo.get("name") or "").lower()
        p_paths = [str(x).lower().rstrip("/") for x in (pinfo.get("workspace_paths") or [])]
        if any(pp.endswith("/" + rh) or f"/{rh}/" in pp for pp in p_paths) and pname and (pname == title or f"[{pname}]" in title):
            return True
    return bool(re.search(rf"\[{re.escape(rh)}\]", title, re.I)) or title.startswith(f"{rh}:") or slugify_token(title, "", 36) == rh
 
def _session_matches_workspace(conv_id: str, ws: Path | str) -> bool:
    """Return True if conv_id's active slot, session state, or DB metadata matches the target workspace ws."""
    if not conv_id or not ws:
        return False
    try:
        ws_p = Path(ws).resolve()
    except Exception:
        ws_p = Path(os.path.abspath(str(ws)))

    contexts = cfg.SESSION_STATE.get("active_contexts") or {}
    slot = contexts.get(conv_id, {}) if isinstance(contexts, dict) else {}
    cands: list[str] = []
    uris: list[str] = []

    for k in ("workspace",):
        v = slot.get(k)
        if v:
            cands.append(str(v))
    w_map = cfg.SESSION_STATE.get("session_workspace_map") or {}
    if conv_id in w_map and w_map[conv_id]:
        cands.append(str(w_map[conv_id]))
    if conv_id == cfg.SESSION_STATE.get("selected_session") and cfg.SESSION_STATE.get("selected_workspace"):
        cands.append(str(cfg.SESSION_STATE["selected_workspace"]))

    u_slot = slot.get("workspace_uris") or []
    if isinstance(u_slot, list):
        uris.extend(str(u) for u in u_slot if u)
    u_map = cfg.SESSION_STATE.get("session_workspace_uris_map") or {}
    if conv_id in u_map and isinstance(u_map[conv_id], list):
        uris.extend(str(u) for u in u_map[conv_id] if u)
    if conv_id == cfg.SESSION_STATE.get("selected_session") and cfg.SESSION_STATE.get("selected_workspace_uris"):
        uris.extend(str(u) for u in cfg.SESSION_STATE["selected_workspace_uris"] if u)

    for c in (*cands, *uris):
        try:
            cp = Path(c).resolve()
            if cp == ws_p or cp.name.lower() == ws_p.name.lower():
                return True
        except Exception:
            if str(c).rstrip("/").endswith("/" + ws_p.name) or os.path.basename(str(c)).lower() == ws_p.name.lower():
                return True

    if _session_matches_repo_hint(conv_id, ws_p.name):
        return True

    if cfg.AGY_DB_FILE.is_file():
        try:
            con = sqlite3.connect(f"file:{cfg.AGY_DB_FILE}?mode=ro", uri=True)
            try:
                row = con.execute("SELECT workspace_uris FROM conversation_summaries WHERE conversation_id = ?", (conv_id,)).fetchone()
                if row and row[0]:
                    db_uris = json.loads(row[0])
                    if isinstance(db_uris, list):
                        for u in db_uris:
                            cp = Path(re.sub(r"^file://", "", str(u))).resolve()
                            if cp == ws_p or cp.name.lower() == ws_p.name.lower():
                                return True
            finally:
                con.close()
        except Exception:
            pass

    return False

def _extract_handoff_repo_hint(
    workspace_path: str,
    project_name: str,
    session_title: str,
    activate_skills: str,
    research_markdown: str,
) -> str:
    """Extract target repository slug from explicit arguments, pillar paths, or title/target headers without skill-keyword hijacking."""
    del activate_skills  # Never infer target repo from activated global skill names
    umb_abs = {Path(u).resolve() for u in cfg.get_umbrella_roots()}
    arch_names = {"archive", "archived", ".archive"}
    for explicit in (workspace_path, project_name):
        clean_exp = re.sub(r"^file://", "", (explicit or "").strip()).rstrip("/")
        if not clean_exp or is_archived_workspace_path(clean_exp):
            continue
        resolved = _resolve_workspace_str(clean_exp)
        if resolved and not is_archived_workspace_path(resolved) and Path(resolved).is_dir() and Path(resolved).resolve() not in umb_abs:
            return Path(resolved).name.lower()
        _, norm_slug, _ = normalize_pillar_target_path(clean_exp)
        if norm_slug and norm_slug.lower() not in arch_names:
            return slugify_token(norm_slug, "", 36)
        leaf = Path(clean_exp).name if "/" in clean_exp else clean_exp
        tok = slugify_token(leaf, "", 36)
        if tok and tok not in arch_names:
            return tok

    md = f"{session_title or ''}\n{research_markdown or ''}"
    file_ext_re = re.compile(r"\.(?:md|py|js|ts|tsx|jsx|json|ya?ml|toml|sql|sh|html|css|txt|env|lock|ini|cfg|xml|csv)$", re.I)
    for host_dir in cfg.get_workspace_pillar_roots():
        m_repo = re.search(rf"{re.escape(str(host_dir))}/([a-zA-Z0-9._-]+)", md)
        if m_repo and not file_ext_re.search(m_repo.group(1)) and m_repo.group(1).lower() not in arch_names:
            cand = host_dir / m_repo.group(1)
            if not is_archived_workspace_path(str(cand)):
                return m_repo.group(1).lower()
    for base_dir in {cfg.AGY_WORKSPACE_DIR, Path.home(), cfg.AGY_WORKSPACE_DIR.parent}:
        b_str = str(base_dir).rstrip("/")
        if b_str and b_str != "/":
            m_ws = re.search(rf"{re.escape(b_str)}/(?:projects|workbooks|configuration)/([a-zA-Z0-9._-]+)", md)
            if m_ws and not file_ext_re.search(m_ws.group(1)) and m_ws.group(1).lower() not in arch_names and not is_archived_workspace_path(m_ws.group(0)):
                return m_ws.group(1).lower()
    m_rel = re.search(
        r"(?:(?:Target\s+(?:Workspace|Repo|Project)|Workspace|Repository|Directory)\s*[:=-]\s*[`'\"\s]*|(?:init|initialize|create|bootstrap)\s+(?:repo(?:sitory)?\s+|project\s+|workspace\s+)?[`'\"\s]*)(?:projects|workbooks|configuration)/([a-zA-Z0-9_-]+)(?![a-zA-Z0-9_./-])",
        md[:1500],
        re.I,
    )
    if m_rel and m_rel.group(1).lower() not in arch_names:
        return m_rel.group(1).lower()
    for m_cand in re.finditer(r"(?:^|[\s`'\"(])(projects|workbooks|configuration)/([a-zA-Z0-9_-]+)(?=$|[\s`'\")/])", md, re.M):
        p_dir = getattr(cfg, f"AGY_{m_cand.group(1).upper()}_DIR", None)
        cand_dir = (p_dir / m_cand.group(2)) if isinstance(p_dir, Path) else None
        if cand_dir is not None and m_cand.group(2).lower() not in arch_names and cand_dir.is_dir() and not is_archived_workspace_path(str(cand_dir)):
            return m_cand.group(2).lower()

    target_hdrs = "\n".join(
        m.group(1)
        for m in re.finditer(r"(?:Target\s+(?:Workspace|Repo|Project)|Repository|Workspace)\s*[:=-]\s*([^\n]+)", md, re.I)
    )
    first_heading = ""
    for ln in (research_markdown or "").splitlines():
        if ln.strip().startswith("#"):
            first_heading = ln.strip()
            break
    header_zone = f"{session_title or ''}\n{first_heading}\n{target_hdrs}"
    if "sidecars/ag-bridge-mcp" in header_zone.lower():
        sidecar_dir = get_antigravity_config_repo() / "sidecars" / "ag-bridge-mcp"
        return "agy-nexus-mcp" if sidecar_dir.is_symlink() else "antigravity-config"

    known_repos: list[str] = ["agy-nexus-mcp", "antigravity-config"]
    _archived_names = {"archive", "archived", ".archive"}
    for scan_root in [*cfg.get_workspace_pillar_roots(), cfg.AGY_DATA_DIR / "worktrees"]:
        if scan_root.is_dir():
            known_repos.extend(
                d.name.lower()
                for d in scan_root.iterdir()
                if d.is_dir()
                and not d.name.startswith(".")
                and d.name.lower() not in _archived_names
                and not is_archived_workspace_path(str(d))
            )
    for known_repo in dict.fromkeys(known_repos):
        if len(known_repo) >= 3 and re.search(rf"\b{re.escape(known_repo)}\b", header_zone, re.I):
            return known_repo
    return ""

def _is_non_umbrella_ws(ws_path: str) -> bool:
    """Return True if `ws_path` is non-empty and not an umbrella container directory."""
    if not ws_path:
        return False
    try:
        return Path(ws_path).resolve() not in cfg.get_umbrella_roots()
    except OSError:
        return True


def ticket_matches_lease(ticket: dict[str, Any], lease_pid: str, lease_pname: str = "") -> bool:
    """Verify staged ticket project, slug, and workspace match `lease_pid`/`lease_pname` without fallback."""
    lpid, lpname = str(lease_pid or "").strip(), str(lease_pname or "").strip()
    if not lpid or not isinstance(ticket, dict):
        return False
    t_pid = str(ticket.get("project_id") or "").strip()
    t_pname = str(ticket.get("project_name") or "").strip()
    t_slug = str(ticket.get("repo_slug") or "").strip()
    t_ws = str(ticket.get("workspace_path") or "").strip()
    if t_pid and not canonical_project_matches(t_pid, lpid, lpname):
        return False
    if t_ws:
        ws_pid, _ = resolve_canonical_project_for_workspace(t_ws, "")
        ws_target = ws_pid or (Path(t_ws).name if _is_non_umbrella_ws(t_ws) else "")
        if not ws_target or not canonical_project_matches(ws_target, lpid, lpname):
            return False
    cands = [v for v in (t_pid, t_pname, t_slug) if v and v.lower() != "general"]
    return bool(cands) and all(canonical_project_matches(v, lpid, lpname) for v in cands)


def conv_matches_lease(conv_id: str, lease_pid: str, lease_pname: str = "", *, lease: dict[str, Any] | None = None) -> bool:
    """Return True iff `conv_id` resolves to `lease_pid`/`lease_pname` or is explicitly bound on `lease` without conflicting project metadata."""
    cid, lpid, lpname = str(conv_id or "").strip(), str(lease_pid or "").strip(), str(lease_pname or "").strip()
    if not cid or not lpid:
        return False
    c_pid, c_ws, _ = session_leases.resolve_conv_project_and_workspace(cid, "")
    ws_leaf = Path(c_ws).name if _is_non_umbrella_ws(c_ws) else ""
    if ws_leaf:
        ws_pid, _ = resolve_canonical_project_for_workspace(c_ws, "")
        if ws_pid and not canonical_project_matches(ws_pid, lpid, lpname):
            return False
    proj_tok = c_pid or ws_leaf
    if proj_tok:
        return canonical_project_matches(proj_tok, lpid, lpname)
    if isinstance(lease, dict):
        bound_sids = {str(lease.get("session_id") or "").strip(), *(str(s or "").strip() for s in (lease.get("session_ids") or []))} - {""}
        return cid in bound_sids
    return False


def validate_lease_scope_targets(
    lease: dict[str, Any],
    *,
    ticket: dict[str, Any] | None = None,
    conv_id: str = "",
    create_new_session: bool = False,
    create_new_project: bool = False,
    session_identifier: str = "",
) -> dict[str, Any] | None:
    """Return a LEASE_SCOPE_MISMATCH error payload when `ticket`, `conv_id`, or `session_identifier` falls outside `lease` scope."""
    del create_new_session, create_new_project
    if not isinstance(lease, dict) or not is_mounted_lease(lease):
        status = "LEASE_NOT_MOUNTED" if is_discovery_lease(lease) else "LEASE_SCOPE_MISMATCH"
        return {"ok": False, "status": status, "error": "Lease is not mounted to a target project."}
    lpid, lpname = str(lease.get("project_id") or "").strip(), str(lease.get("project_name") or "").strip()
    if not lpid:
        return {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": "Mounted lease has no bound project_id."}
    bound_sids = _extract_session_ids(lease)
    is_zero_session = not bound_sids and not bool(lease.get("standing"))
    if ticket is not None:
        hid = str(ticket.get("handoff_id") or "")
        if not ticket_matches_lease(ticket, lpid, lpname):
            return {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": f"Staged handoff {hid!r} is outside lease project {lpname or lpid!r}."}
        t_cids = [str(ticket.get(k) or "").strip() for k in ("target_conversation_id", "claimed_by_conversation_id", "conversation_id", "session_id") if str(ticket.get(k) or "").strip()]
        for t_cid in t_cids:
            if not conv_matches_lease(t_cid, lpid, lpname, lease=lease) or is_zero_session:
                return {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": f"Staged handoff {hid!r} targets session {t_cid[:8]!r} outside lease scope for {lpname or lpid!r}."}
    if conv_id and (not conv_matches_lease(conv_id, lpid, lpname, lease=lease) or is_zero_session):
        return {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": f"Session {conv_id[:8]!r} is outside lease scope for {lpname or lpid!r}."}
    ident = str(session_identifier or "").strip()
    if ident:
        if ident.upper() in ("ALL", "*", "ALL_SESSIONS"):
            return {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": "Scoped lease requires a single session target."}
        resolved_ident = session_leases.resolve_session_identifier_readonly(ident, bg_dir=cfg.AGY_BG_DIR)
        if resolved_ident:
            if not conv_matches_lease(resolved_ident, lpid, lpname, lease=lease) or is_zero_session:
                return {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": f"Session {resolved_ident[:8]!r} is outside lease scope for {lpname or lpid!r}."}
        elif is_zero_session or (len(ident) >= 6 and bool(re.fullmatch(r"[0-9a-f-]+", ident, re.I))):
            return {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": f"Session identifier {ident!r} is outside lease scope for {lpname or lpid!r}."}
    return None


def _validated_lease_ws(raw_ws: str, lease_pid: str, lease_pname: str) -> str:
    """Resolve and validate candidate lease workspace (non-symlink, non-archived, non-umbrella, project-matched)."""
    cleaned = re.sub(r"^file://", "", str(raw_ws or "").strip()).rstrip("/")
    if not cleaned or ".." in Path(cleaned).parts: return ""
    try:
        ws_raw = Path(os.path.expanduser(cleaned))
        if ws_raw.is_symlink(): return ""
        ws_p = ws_raw.resolve()
    except OSError:
        return ""
    ws_str = str(ws_p)
    if not ws_p.is_dir() or is_archived_workspace_path(ws_str) or not _is_non_umbrella_ws(ws_str): return ""
    ws_pid, _ = resolve_canonical_project_for_workspace(ws_str, "")
    if ws_pid: return ws_str if (not lease_pid or canonical_project_matches(ws_pid, lease_pid, lease_pname)) else ""
    if not lease_pid: return ""
    ok = canonical_project_matches(ws_str, lease_pid, lease_pname) or (lease_pid not in _load_projects_map() and canonical_project_matches(ws_p.name, lease_pid, lease_pname))
    return ws_str if ok else ""


def resolve_lease_workspace(lease: dict[str, Any]) -> str:
    """Resolve primary workspace strictly from `lease['workspace_path']` / `lease['session_id']` / `lease['project_id']`, never global SESSION_STATE."""
    if not isinstance(lease, dict): return ""
    lease_sid, lease_pid, lease_pname = str(lease.get("session_id") or "").strip(), str(lease.get("project_id") or "").strip(), str(lease.get("project_name") or "").strip()
    pinned_raw = str(lease.get("workspace_path") or "").strip()
    pinned_ws = _validated_lease_ws(pinned_raw, lease_pid, lease_pname) if (pinned_raw and lease_pid and is_mounted_lease(lease)) else ""
    if pinned_raw and not pinned_ws: return ""
    if lease_sid:
        c_pid, c_ws, _ = session_leases.resolve_conv_project_and_workspace(lease_sid, "")
        if c_ws and (not c_pid or not lease_pid or canonical_project_matches(c_pid, lease_pid, lease_pname)):
            if (valid_c := _validated_lease_ws(c_ws, lease_pid, lease_pname)) and (not pinned_ws or valid_c == pinned_ws): return valid_c
    if pinned_ws: return pinned_ws
    if lease_pid and is_mounted_lease(lease):
        raw_paths = [str(p or "").strip() for p in (_load_projects_map().get(lease_pid, {}).get("workspace_paths") or []) if str(p or "").strip() and _is_non_umbrella_ws(str(p or "").strip())]
        return next((wp for wp in raw_paths if Path(wp).is_dir()), raw_paths[0] if raw_paths else "")
    return ""


def resolve_lease_fallback_ws(
    workspace_path: str, project_arg: str, implicit_hid_repo: str, rollover_ref_cid: str,
    session_title: str, activate_skills: str, body_clean: str, has_md_path: bool, lease: dict[str, Any],
) -> str:
    """Return pillar-safe lease workspace only when caller/markdown specified no target."""
    if (workspace_path or "").strip():
        return workspace_path
    if (project_arg or "").strip() or (implicit_hid_repo or "").strip() or (rollover_ref_cid or "").strip() or has_md_path:
        return ""
    if _extract_handoff_repo_hint("", "", session_title, activate_skills, body_clean):
        return ""
    lws = resolve_lease_workspace(lease)
    norm_ws, _, _ = normalize_pillar_target_path(lws) if lws else ("", "", False)
    return norm_ws


def _apply_session_selection(conv_id: str, *, persist: bool) -> None:
    """Update shared SESSION_STATE selection pointers and optionally persist to disk."""
    cfg.SESSION_STATE["selected_session"] = conv_id
    cfg.SESSION_STATE["selected_workspace"] = (cfg.SESSION_STATE.get("session_workspace_map") or {}).get(conv_id, "")
    cfg.SESSION_STATE["selected_workspace_uris"] = (cfg.SESSION_STATE.get("session_workspace_uris_map") or {}).get(conv_id, [])
    cfg.SESSION_STATE["selected_project"] = (cfg.SESSION_STATE.get("session_project_map") or {}).get(conv_id, "")
    if persist:
        _save_session_state()


def _resolve_lease_project_info(lease_conv_id: str, lease_project_id: str = "", lease_project_name: str = "") -> tuple[str, str]:
    """Resolve (project_id_or_slug, project_name) from explicit lease fields or `lease_conv_id`."""
    lpid, lpname = (lease_project_id or "").strip(), (lease_project_name or "").strip()
    if not lpid and lease_conv_id:
        c_pid, c_ws, _ = session_leases.resolve_conv_project_and_workspace(lease_conv_id, "")
        lpid = c_pid or (Path(c_ws).name if _is_non_umbrella_ws(c_ws) else "")
    return lpid, lpname


def _session_in_lease_project(sess: dict[str, Any], sid: str, lpid: str, lpname: str) -> bool:
    """Return True if candidate session `sess`/`sid` belongs to `(lpid, lpname)`."""
    s_pid = str(sess.get("project_id") or "").strip()
    if s_pid:
        return canonical_project_matches(s_pid, lpid, lpname)
    return conv_matches_lease(sid, lpid, lpname)


def _resolve_target_session_for_handoff(
    session_identifier: str,
    workspace_path: str,
    project_name: str,
    session_title: str,
    activate_skills: str,
    research_markdown: str,
    *,
    persist: bool = True,
    update_selection: bool = True,
    lease_conv_id: str = "",
    lease_project_id: str = "", lease_project_name: str = "", lease_zero_session: bool = False,
) -> tuple[str, str]:
    """Deterministically resolve the target conversation_id for send_handoff_and_resume and guard against stale cross-project misrouting."""
    def _finish(cid: str, reason: str, *, select: bool = False) -> tuple[str, str]:
        if select and update_selection:
            _apply_session_selection(cid, persist=persist)
        return cid, reason

    ident_clean = (session_identifier or "").strip()
    if ident_clean:
        ident_num = re.sub(r"^(?:session|index|item|#)\s*", "", ident_clean, flags=re.I).strip()
        idx_map = cfg.SESSION_STATE.get("session_index_map") or {}
        cached_conv = idx_map.get(ident_num) or idx_map.get(ident_clean, "")
        if cached_conv and (cfg.AGY_BRAIN_DIR / cached_conv).is_dir():
            return _finish(cached_conv, f"explicit_session_identifier ({ident_clean})", select=True)

    sessions = _list_saved_sessions_internal(limit=20, status_filter="ALL", include_subagents=False)

    # 1. Explicit session_identifier always wins
    if ident_clean:
        resolved = _resolve_session_identifier(ident_clean)
        if resolved:
            return _finish(resolved, f"explicit_session_identifier ({ident_clean})", select=True)

    # 2. Check repo/project hint from handoff markdown & arguments against lease or selected_session
    repo_hint = _extract_handoff_repo_hint(workspace_path, project_name, session_title, activate_skills, research_markdown)
    lease_cid = (lease_conv_id or "").strip()
    current_conv = lease_cid if not update_selection else cfg.SESSION_STATE.get("selected_session", "")
    eff_lpid, eff_lpname = _resolve_lease_project_info(lease_cid, lease_project_id, lease_project_name) if not update_selection else ("", "")

    if repo_hint:
        if current_conv and _session_matches_repo_hint(current_conv, repo_hint):
            return current_conv, f"selected_session_matched_repo ({repo_hint})"
        if not update_selection and lease_zero_session:
            return "", f"new_repo_unclaimed:{repo_hint}"
        # Current session is missing or belongs to a DIFFERENT repo (e.g., stale session from another project)!
        for s in sessions:
            sid = str(s.get("conversation_id") or "")
            if _session_matches_repo_hint(sid, repo_hint):
                if not update_selection and eff_lpid and sid != lease_cid and not _session_in_lease_project(s, sid, eff_lpid, eff_lpname):
                    continue
                prev_note = f"overrode mismatched session {current_conv[:8]}" if current_conv else "auto-selected"
                return _finish(sid, f"auto_matched_repo:{repo_hint} ({prev_note})", select=True)
        # Brand-new repo with zero matching sessions: do NOT hijack an unrelated session!
        return "", f"new_repo_unclaimed:{repo_hint}"

    # 3. Fallback within caller's lease/project (update_selection=False) or global selection (legacy update_selection=True)
    if not update_selection:
        if current_conv and (cfg.AGY_BRAIN_DIR / current_conv).is_dir():
            return current_conv, "selected_session"
        if eff_lpid and not lease_zero_session:
            for s in sessions:
                sid = str(s.get("conversation_id") or "")
                if sid and (cfg.AGY_BRAIN_DIR / sid).is_dir() and (sid == lease_cid or _session_in_lease_project(s, sid, eff_lpid, eff_lpname)):
                    return sid, "lease_project_recent_session"
        return "", "none"

    if current_conv and (cfg.AGY_BRAIN_DIR / current_conv).is_dir():
        return current_conv, "selected_session"
    if sessions:
        top_id = str(sessions[0].get("conversation_id") or "")
        if top_id:
            return _finish(top_id, "most_recent_session_fallback", select=True)
    return "", "none"
