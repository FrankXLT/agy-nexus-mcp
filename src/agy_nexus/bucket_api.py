#!/usr/bin/env python3
"""agy_nexus.bucket_api — Hierarchical Workspace Tree, Session Bucket Inventory & Image URL Rewriting."""
from __future__ import annotations

from contextlib import closing
import functools, inspect, json, re, sqlite3, time, urllib.parse
from pathlib import Path
from typing import Any

import anyio

from agy_nexus import __version__
from agy_nexus.bucket_scanner import (
    rewrite_markdown_media_links as _bs_rewrite_markdown_media_links,
    scan_session_artifacts as _bs_scan_session_artifacts, scan_session_uploads as _bs_scan_session_uploads,
)
from agy_nexus.bucket_zip import (
    build_session_zip as _bz_build_session_zip, handle_download_zip as _handle_download_zip,
    resolve_zip_entry as _resolve_zip_entry, send_json as _send_json,
)
from agy_nexus.code_health import get_code_health_summary
import agy_nexus.config as cfg
from agy_nexus.config import AGY_BG_DIR, AGY_BRAIN_DIR, AGY_DB_FILE, SESSION_STATE
from agy_nexus.git_remote import count_project_captures_fast, read_project_git_remote, read_relay_cockpit_signals
from agy_nexus.git_topology import summarize_project_git_cached
from agy_nexus.handoff_queue import list_handoff_tickets
from agy_nexus.hygiene import is_sensitive_filename
import agy_nexus.image_pins as _image_pins
from agy_nexus.image_pins import (
    ImagePinStoreError, add_image_pin, build_session_pins_index, canonicalize_rel_path,
    delete_image_pin, get_image_pin_summary, sanitize_scope, set_image_companion_note, update_image_pin,
)
from agy_nexus.media import ALLOWED_MEDIA_EXTENSIONS, count_brain_visual_captures, discover_visual_buckets, sign_media_url
from agy_nexus.media_discovery import clean_truncated_backticks
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.session_status import check_uncommitted_work, evaluate_rollover_posture
from agy_nexus.session_tree import build_project_session_tree
from agy_nexus.sessions import _load_projects_map, pick_primary_workspace_uri, resolve_canonical_project_for_workspace
from agy_nexus.uploads import validate_conv_id
from agy_nexus.web_auth_routes import authorize_web_request, reject_if_cookie_csrf, reject_unapproved_password_header
_INITIAL_BRAIN_DIR = AGY_BRAIN_DIR


def _resolve_session_workspace_info(conv_id: str) -> tuple[str, str, str]:
    """Resolve (ws_path, project_name, title) for conv_id from SESSION_STATE or SQLite without cross-session leakage."""
    contexts = SESSION_STATE.get("active_contexts") or {}
    slot = contexts.get(conv_id, {}) if isinstance(contexts, dict) else {}
    ws_map = SESSION_STATE.get("session_workspace_map") or {}
    pname_map = SESSION_STATE.get("session_project_name_map") or {}
    pid_map = SESSION_STATE.get("session_project_map") or {}
    title_map = SESSION_STATE.get("session_title_map") or {}

    ws_path = str(slot.get("workspace") or ws_map.get(conv_id) or "").strip()
    ws_path = re.sub(r"^file://", "", ws_path).rstrip("/")
    project_name = str(slot.get("project_name") or pname_map.get(conv_id) or "").strip()
    project_id = str(slot.get("project_id") or pid_map.get(conv_id) or "").strip()
    title = str(slot.get("title") or title_map.get(conv_id) or "").strip()

    if (not ws_path or not project_id or not title) and AGY_DB_FILE.is_file():
        try:
            with closing(sqlite3.connect(f"file:{AGY_DB_FILE}?mode=ro", uri=True, timeout=3)) as conn:
                row = conn.execute(
                    "SELECT title, project_id, workspace_uris FROM conversation_summaries WHERE conversation_id = ? LIMIT 1",
                    (conv_id,),
                ).fetchone()
            if row:
                if not title and row[0]:
                    title = str(row[0]).strip()
                    SESSION_STATE.setdefault("session_title_map", {})[conv_id] = title
                if not project_id and row[1]:
                    project_id = str(row[1]).strip()
                    SESSION_STATE.setdefault("session_project_map", {})[conv_id] = project_id
                if not ws_path and row[2]:
                    uris = json.loads(row[2])
                    if isinstance(uris, list) and uris:
                        clean_uris = [re.sub(r"^file://", "", str(u)).rstrip("/") for u in uris if u]
                        ws_path = pick_primary_workspace_uri(clean_uris, title, project_id)
                        if ws_path:
                            SESSION_STATE.setdefault("session_workspace_map", {})[conv_id] = ws_path
        except Exception:
            pass

    if not project_name and project_id:
        project_name = str(_load_projects_map().get(project_id, {}).get("name") or "").strip()
    if not project_name and (ws_path or project_id):
        _, resolved_pname = resolve_canonical_project_for_workspace(ws_path, project_id)
        project_name = str(resolved_pname or "").strip()
    if not project_name and ws_path:
        project_name = Path(ws_path).name
    return ws_path, (project_name or "Workspace"), (title or conv_id[:8])


def rewrite_markdown_media_links(md_content: str, conv_id: str, ws_path: str = "", ttl_seconds: int = 604800) -> str:
    """Rewrite local file:///... and relative image references into 7-day signed /web/media/ URLs."""
    return _bs_rewrite_markdown_media_links(md_content, conv_id, ws_path=ws_path, ttl_seconds=ttl_seconds, brain_dir=AGY_BRAIN_DIR)


def scan_session_uploads(conv_id: str) -> list[dict[str, Any]]:
    """Scan scratch/uploads_YYYYMMDD_HHMMSS[_label] directories for a session."""
    return _bs_scan_session_uploads(conv_id, brain_dir=AGY_BRAIN_DIR)


def scan_session_artifacts(conv_id: str) -> list[dict[str, Any]]:
    """Scan markdown artifacts and handoffs in session brain folder."""
    return _bs_scan_session_artifacts(conv_id, brain_dir=AGY_BRAIN_DIR)


def _canonical_project_slug(raw_slug: str, workspaces: list[str], pid: str) -> str:
    """Derive filesystem-safe canonical project slug from explicit slug, workspace leaf, or project_id."""
    cand = (raw_slug or "").strip() or ((Path(workspaces[0]).parent.name if "/worktrees/" in workspaces[0] else Path(workspaces[0]).name) if workspaces else re.sub(r"[^a-z0-9_-]+", "-", pid.lower()).strip("-"))
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", cand).strip("-")[:64] if cand else ""


def _count_project_scratchpad_captures(brain_dir: Path, clean_slug: str) -> int:
    """Count visual captures under `.projects/<clean_slug>/scratch/uploads_*`."""
    if not clean_slug or ".." in clean_slug or "/" in clean_slug or "\\" in clean_slug:
        return 0
    proj_dir, pad_dir = brain_dir / ".projects" / clean_slug, brain_dir / ".projects" / clean_slug / "scratch"
    if proj_dir.is_symlink() or pad_dir.is_symlink() or not pad_dir.is_dir():
        return 0
    cnt = 0
    try:
        for item in pad_dir.iterdir():
            if not item.is_symlink() and item.is_dir() and item.name.startswith("uploads_"):
                cnt += sum(1 for s in item.iterdir() if not s.is_symlink() and s.is_file() and s.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS and not is_sensitive_filename(s.name))
    except OSError: pass
    return cnt


def _tree_project_cockpit(
    proj: dict[str, Any], raw_sessions: list[dict[str, Any]], proj_workspaces: list[str],
    relay_signals: dict[str, Any], proj_capture_count: int, clean_slug: str = "",
) -> dict[str, Any]:
    """Build cockpit metadata fields for one workspace-tree project entry."""
    p_id, p_name = str(proj.get("project_id") or ""), str(proj.get("project_name") or "Workspace")
    eff_slug = clean_slug or _canonical_project_slug(str(proj.get("slug") or ""), proj_workspaces, p_id)
    staged, in_work = int(proj.get("staged_count") or 0), int(proj.get("in_work_handoff_count") or 0)
    ws_slug, p_norm = Path(proj_workspaces[0]).name.lower() if proj_workspaces else "", re.sub(r"[^a-z0-9]+", "-", p_name.lower()).strip("-")
    unread_map, working_map = relay_signals.get("unread_by_project") or {}, relay_signals.get("working_by_project") or {}
    sig_keys = (p_id, p_id.lower(), eff_slug.lower(), p_id.removeprefix("ws:").lower(), ws_slug)
    unread_relays = next((int(unread_map[k]) for k in sig_keys if k and k in unread_map), 0)
    working_on_now = next((clean_truncated_backticks(str(working_map[k]).strip(), 240) for k in (*sig_keys, p_norm) if k and str(working_map.get(k) or "").strip()), "")
    if not working_on_now:
        live = [s for s in raw_sessions if not (s.get("is_retired") or str(s.get("status") or "").upper() == "RETIRED")]
        if live:
            top = max(live, key=lambda s: (bool(s.get("is_running")), float(s.get("last_updated_ts") or 0.0), int(s.get("step_count") or 0)))
            title, preview = str(top.get("title") or "").strip(), str(top.get("task_preview") or "").strip()
            preview = "" if preview.lower() == "no active task checklist" else preview
            working_on_now = clean_truncated_backticks(title if title and title.lower() != "untitled conversation" and not (preview and title == str(top.get("conversation_id") or "")[:8]) else (preview or title), 240)
    remote = read_project_git_remote(proj_workspaces, project_slug=eff_slug or p_id, project_name=p_name)
    active_git_sess = sum(1 for s in raw_sessions if bool(s.get("is_running")) or bool(s.get("is_pinned")))
    return {
        "slug": eff_slug, "workspaces": proj_workspaces, "active_staged_handoffs": staged + in_work,
        "unread_relays": unread_relays, "capture_count": proj_capture_count, "working_on_now": working_on_now, **remote,
        "git_summary": summarize_project_git_cached(proj_workspaces, project_slug=eff_slug or p_id, project_id=p_id, active_sessions_count=active_git_sess),
    }


def build_workspace_tree_payload(include_captures: bool = True) -> dict[str, Any]:
    """Build complete hierarchical tree for /web#workspace using human-readable names only."""
    tree_bundle = build_project_session_tree(active_only=False, limit=120)
    inbox = list_handoff_tickets(AGY_BG_DIR, include_superseded=True, limit=60)
    all_tickets = inbox.get("tickets") or []
    staged_tickets = [t for t in all_tickets if str(t.get("status") or "").upper() == "STAGED"]
    relay_signals = read_relay_cockpit_signals(bg_dir=AGY_BG_DIR)

    queue_node = {"id": "__handoffs_queue__", "title": "Visual Handoffs Queue", "type": "queue", "staged_count": len(staged_tickets), "total_tickets": len(all_tickets), "tickets": all_tickets[:40]}
    eff_brain, supports_slug = _eff_brain_dir(), "project_slug" in inspect.signature(count_project_captures_fast).parameters
    uncommitted_cache: dict[str, bool] = {}
    projects_out: list[dict[str, Any]] = []
    for proj in tree_bundle.get("projects") or []:
        p_name, p_id = str(proj.get("project_name") or "Workspace"), str(proj.get("project_id") or "")
        raw_sessions = [s for s in (proj.get("sessions") or ()) if isinstance(s, dict) and s.get("conversation_id")]
        sessions_out, non_retired_cids, exact_cap_sum = [], [], 0

        for s in raw_sessions:
            cid = str(s.get("conversation_id") or "")
            title, ws_s = str(s.get("title") or cid[:8]), str(s.get("workspace_path") or "")
            uploads, artifacts = scan_session_uploads(cid), scan_session_artifacts(cid)
            if ws_s not in uncommitted_cache:
                uncommitted_cache[ws_s] = check_uncommitted_work(ws_s)
            posture = evaluate_rollover_posture(cid, ws_path=ws_s, brain_dir=eff_brain, step_count=int(s.get("step_count") or 0), has_uncommitted_work=uncommitted_cache[ws_s])
            cap_val: int | None = count_brain_visual_captures(cid, ALLOWED_MEDIA_EXTENSIONS, eff_brain) if include_captures else None
            status_s = str(s.get("status") or ("RUNNING" if s.get("is_running") else "IDLE"))
            if not (s.get("is_retired") or status_s.upper() == "RETIRED"):
                non_retired_cids.append(cid)
                if include_captures and cap_val: exact_cap_sum += cap_val
            sessions_out.append({
                "conversation_id": cid, "short_id": cid[:8], "title": title, "workspace_path": ws_s,
                "status": status_s, "is_running": bool(s.get("is_running")), "is_pinned": bool(s.get("is_pinned")),
                "step_count": int(s.get("step_count") or 0), "relative_age": str(s.get("relative_age") or ""),
                "last_updated_ts": float(s.get("last_updated_ts") or 0.0), "rollover_posture": posture.get("posture", "FRESH"),
                "capture_count": cap_val, "upload_batches": uploads, "artifacts": artifacts,
            })

        proj_workspaces = list(dict.fromkeys(str(w).rstrip("/") or str(w) for w in [*(proj.get("workspaces") or ()), *(s.get("workspace_path") for s in raw_sessions if s.get("workspace_path"))] if w))
        clean_slug = _canonical_project_slug(str(proj.get("slug") or ""), proj_workspaces, p_id)
        pad_cap_cnt = _count_project_scratchpad_captures(eff_brain, clean_slug)
        proj_cap_cnt = (exact_cap_sum + pad_cap_cnt) if include_captures else (count_project_captures_fast(non_retired_cids, brain_dir=eff_brain, project_slug=clean_slug) if supports_slug else count_project_captures_fast(non_retired_cids, brain_dir=eff_brain) + pad_cap_cnt)
        projects_out.append({
            "project_id": p_id, "project_name": p_name, "last_updated_ts": float(proj.get("last_updated_ts") or 0.0),
            "staged_count": int(proj.get("staged_count") or 0), "in_work_count": int(proj.get("in_work_handoff_count") or 0),
            "completed_count": int(proj.get("completed_count") or 0), "captures_loaded": bool(include_captures),
            "scratchpad_captures": pad_cap_cnt, "sessions": sessions_out, "staged_handoffs": proj.get("staged_handoffs") or [],
            **_tree_project_cockpit(proj, raw_sessions, proj_workspaces, relay_signals, proj_cap_cnt, clean_slug=clean_slug),
        })

    try:
        version_info = get_code_health_summary().get("version") or {}
    except Exception:
        version_info = {}
    return {
        "ok": True, "version": __version__, "version_info": version_info, "captures_included": bool(include_captures),
        "queue": queue_node, "projects": projects_out, "selected_session": SESSION_STATE.get("selected_session", ""),
    }


def get_project_captures_payload(project_id: str) -> dict[str, Any]:
    """Lazily count brain visual captures for every session belonging to project_id."""
    pid = (project_id or "").strip()
    if not pid:
        return {"ok": False, "error": "Missing project_id"}
    tree_bundle = build_project_session_tree(active_only=False, limit=180)
    counts: dict[str, int] = {}
    matched = False
    for proj in tree_bundle.get("projects") or []:
        cand_id = str(proj.get("project_id") or "")
        if cand_id != pid and cand_id.lower() != pid.lower():
            continue
        matched = True
        for s in proj.get("sessions") or []:
            cid = str(s.get("conversation_id") or "")
            if cid and validate_conv_id(cid):
                counts[cid] = count_brain_visual_captures(cid, ALLOWED_MEDIA_EXTENSIONS, AGY_BRAIN_DIR)
    return {"ok": True, "project_id": pid, "matched": matched, "counts": counts, "total_captures": sum(counts.values())}


def _eff_brain_dir() -> Path:
    """Resolve active brain root respecting monkeypatches on either bucket_api or config."""
    return AGY_BRAIN_DIR if AGY_BRAIN_DIR != _INITIAL_BRAIN_DIR else cfg.AGY_BRAIN_DIR


def _format_bucket_visual(v: dict[str, Any], pins_index: dict[str, Any] | None = None) -> dict[str, Any]:
    """Format a visual asset entry and attach session pin metadata when present."""
    scope, rel_path = str(v.get("scope") or ""), str(v.get("rel_path") or "")
    item_vis: dict[str, Any] = {
        "name": v.get("name") or "image", "scope": scope, "rel_path": rel_path,
        "category": v.get("category") or "session", "signed_url": v.get("signed_url") or "",
        "size": v.get("bytes") or v.get("size") or 0, "mtime": v.get("mtime") or 0,
    }
    if v.get("workspace_url"):
        item_vis["workspace_url"] = v["workspace_url"]
    images_map = pins_index.get("images") if isinstance(pins_index, dict) and isinstance(pins_index.get("images"), dict) else (pins_index if isinstance(pins_index, dict) else {})
    entry = images_map.get(f"{scope}::{rel_path.replace(chr(92), '/').lstrip('/')}") if scope and rel_path else None
    pins = list(entry.get("pins") or []) if isinstance(entry, dict) else []
    item_vis["pins"] = pins
    item_vis["pin_count"] = int(entry.get("pin_count") if isinstance(entry, dict) and entry.get("pin_count") is not None else len(pins))
    if isinstance(entry, dict) and (comp := str(entry.get("companion_note") or "").strip()):
        item_vis["companion_note"] = comp
    return item_vis


def get_session_bucket_payload(conv_id: str) -> dict[str, Any]:
    """Assemble session bucket data (uploads, artifacts, session captures vs shared repo assets, rollover)."""
    if not conv_id or not validate_conv_id(conv_id):
        return {"ok": False, "error": "Missing or invalid conversation_id"}

    ws_path, project_name, title = _resolve_session_workspace_info(conv_id)
    repo_slug = Path(ws_path).name if ws_path else project_name.lower().replace(" ", "-")
    clean_slug = _canonical_project_slug("", [ws_path] if ws_path else [], project_name)

    uploads, artifacts = scan_session_uploads(conv_id), scan_session_artifacts(conv_id)
    session_raw, repo_raw = discover_visual_buckets(
        conv_id, workspace_path=ws_path, session_limit=40, repo_limit=30, relative=True, db_file=AGY_DB_FILE,
    )
    eff_brain = _eff_brain_dir()
    try:
        pins_index = build_session_pins_index(conv_id, brain_dir=eff_brain)
    except Exception:
        pins_index = {"images": {}}
    visual_items = [_format_bucket_visual(v, pins_index=pins_index) for v in session_raw]
    repo_visual_items = [_format_bucket_visual(v, pins_index=pins_index) for v in repo_raw[:30]]

    posture = evaluate_rollover_posture(conv_id, ws_path=ws_path, brain_dir=eff_brain)
    return {
        "ok": True, "conversation_id": conv_id, "title": title, "project_name": project_name, "slug": clean_slug,
        "repo_slug": repo_slug, "workspace_path": ws_path, "uploads": uploads, "artifacts": artifacts,
        "scratchpad_captures": _count_project_scratchpad_captures(eff_brain, clean_slug),
        "visual_artifacts": visual_items, "repo_visual_assets": repo_visual_items, "rollover": posture,
    }


def build_session_zip(
    conv_id: str, requested_files: list[str] | None = None, brain_dir: Path | None = None, ws_path: str = "",
) -> tuple[int, bytes, str]:
    """Delegate session ZIP assembly while binding module-level AGY_BRAIN_DIR and SQLite resolver."""
    return _bz_build_session_zip(
        conv_id, requested_files=requested_files, brain_dir=brain_dir, ws_path=ws_path,
        ws_resolver=_resolve_session_workspace_info, default_brain_dir=AGY_BRAIN_DIR,
    )


MAX_DOC_BYTES = 10 * 1024 * 1024


def get_session_file_payload(conv_id: str, rel_path: str) -> tuple[int, dict[str, Any]]:
    """Safely fetch file content with path traversal guard, 10 MB cap, and media link rewriting."""
    if not conv_id or not validate_conv_id(conv_id) or not rel_path:
        return 400, {"ok": False, "error": "Missing or invalid conversation_id or rel_path"}

    clean_rel = rel_path.strip().lstrip("/")
    if "\x00" in rel_path or "\x00" in clean_rel:
        return 400, {"ok": False, "error": "Invalid path"}
    if ".." in Path(clean_rel).parts or is_sensitive_filename(clean_rel):
        return 403, {"ok": False, "error": "Path traversal or sensitive file rejected"}

    brain_dir = (AGY_BRAIN_DIR / conv_id).resolve()
    raw_brain = brain_dir / clean_rel
    if raw_brain.is_symlink():
        return 403, {"ok": False, "error": "Symlink rejected"}
    target = raw_brain.resolve()
    if target == brain_dir or not target.is_relative_to(brain_dir) or not target.is_file():
        if clean_rel.startswith("staged_handoffs/"):
            staged_root = (AGY_BG_DIR / "staged_handoffs").resolve()
            raw_stg = AGY_BG_DIR / clean_rel
            if raw_stg.is_symlink():
                return 403, {"ok": False, "error": "Symlink rejected"}
            stg_file = raw_stg.resolve()
            if stg_file != staged_root and stg_file.is_relative_to(staged_root) and stg_file.is_file():
                target = stg_file
            else:
                return 404, {"ok": False, "error": "File not found"}
        else:
            return 404, {"ok": False, "error": "File not found"}

    if target.is_symlink() or is_sensitive_filename(target.name):
        return 403, {"ok": False, "error": "Sensitive or symlink file rejected"}

    try:
        st = target.stat()
        if st.st_size > MAX_DOC_BYTES:
            return 413, {"ok": False, "error": "File exceeds 10 MB preview limit"}
        raw_text = target.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return 500, {"ok": False, "error": f"Failed reading file: {e}"}

    ws_path, _, _ = _resolve_session_workspace_info(conv_id)
    rewritten_text = rewrite_markdown_media_links(raw_text, conv_id, ws_path=ws_path)
    return 200, {
        "ok": True, "conversation_id": conv_id, "rel_path": clean_rel,
        "content": rewritten_text, "raw_content": raw_text, "size": st.st_size, "mtime": st.st_mtime,
    }


def list_session_image_pins(conv_id: str, scope: str = "", rel_path: str = "") -> dict[str, Any]:
    """List session image pins, optionally filtered by `scope` and/or `rel_path`."""
    brain, cs, cr = _eff_brain_dir(), scope.strip(), rel_path.strip()
    if callable(fn := getattr(_image_pins, "list_session_image_pins", None)):
        res = fn(conv_id, scope=scope, rel_path=rel_path)
        return {"ok": True, "status": "OK", **res} if isinstance(res, dict) else {"ok": True, "status": "OK", "data": res}
    if cs and cr:
        return {"ok": True, "status": "OK", "conv_id": conv_id, **get_image_pin_summary(conv_id, cs, cr, brain_dir=brain)}
    idx = build_session_pins_index(conv_id, brain_dir=brain)
    imgs = idx.get("images") or {}
    if cs:
        imgs = {k: v for k, v in imgs.items() if v.get("scope") == sanitize_scope(cs)}
    if cr:
        imgs = {k: v for k, v in imgs.items() if v.get("rel_path") == canonicalize_rel_path(cr)}
    return {
        "ok": True, "status": "OK", "conv_id": idx["conv_id"], "image_count": len(imgs),
        "total_pins": sum(int(v.get("pin_count") or 0) for v in imgs.values()), "images": imgs,
    }


async def _handle_pins_api_request(receive: Any, send: Any, cid: str, method: str, raw_qs: str) -> None:
    """Handle GET/POST/DELETE `/api/sessions/{cid}/pins` with offloaded 0600 pin store I/O."""
    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True)
    brain, m_up, body = _eff_brain_dir(), method.upper(), {}
    if m_up in ("POST", "DELETE"):
        chunks, total, more = [], 0, True
        while more:
            msg = await receive()
            chunk = msg.get("body", b"") or b""
            total += len(chunk)
            if total > 65536:
                await _send_json(send, 413, {"ok": False, "error": "Request body exceeds 64 KB limit"}); return
            chunks.append(chunk); more = msg.get("more_body", False)
        if raw_b := b"".join(chunks):
            try:
                parsed = json.loads(raw_b.decode("utf-8", errors="replace"))
            except Exception:
                await _send_json(send, 400, {"ok": False, "error": "Invalid JSON body"}); return
            if not isinstance(parsed, dict):
                await _send_json(send, 400, {"ok": False, "error": "JSON object body required"}); return
            body = parsed
        elif m_up == "POST":
            await _send_json(send, 400, {"ok": False, "error": "Missing JSON request body"}); return
    try:
        if m_up == "GET":
            res = await anyio.to_thread.run_sync(list_session_image_pins, cid, (qs_map.get("scope", [""])[0] or "").strip(), (qs_map.get("rel_path", [""])[0] or "").strip())
        elif m_up == "POST":
            action = str(body.get("action") or "add").strip().lower()
            sc, rp, pid, note_raw = str(body.get("scope") or "").strip(), str(body.get("rel_path") or "").strip(), str(body.get("pin_id") or "").strip() or None, body.get("note")
            if action == "add":
                fn = functools.partial(add_image_pin, cid, sc, rp, body.get("x_pct"), body.get("y_pct"), note="" if note_raw is None else str(note_raw), pin_id=pid, brain_dir=brain)
            elif action == "update":
                if not pid: raise ValueError("Missing pin_id")
                fn = functools.partial(update_image_pin, cid, sc, rp, pid, x_pct=body.get("x_pct"), y_pct=body.get("y_pct"), note=None if note_raw is None else str(note_raw), brain_dir=brain)
            elif action == "delete":
                if not pid: raise ValueError("Missing pin_id")
                fn = functools.partial(delete_image_pin, cid, sc, rp, pid, brain_dir=brain)
            elif action == "companion_note":
                comp_raw = body["companion_note"] if "companion_note" in body else note_raw
                fn = functools.partial(set_image_companion_note, cid, sc, rp, "" if comp_raw is None else str(comp_raw), brain_dir=brain)
            else:
                raise ValueError(f"Unsupported pin action: {action}")
            res = {"status": "OK", **(await anyio.to_thread.run_sync(fn))}
        elif m_up == "DELETE":
            pid = (qs_map.get("pin_id", [""])[0] or str(body.get("pin_id") or "")).strip()
            sc = (qs_map.get("scope", [""])[0] or str(body.get("scope") or "")).strip()
            rp = (qs_map.get("rel_path", [""])[0] or str(body.get("rel_path") or "")).strip()
            if not pid: raise ValueError("Missing pin_id")
            res = {"status": "OK", **(await anyio.to_thread.run_sync(functools.partial(delete_image_pin, cid, sc, rp, pid, brain_dir=brain)))}
        else:
            await _send_json(send, 405, {"ok": False, "error": f"Method {method} not allowed"}); return
        await _send_json(send, 200, res)
    except ImagePinStoreError as exc: await _send_json(send, 403, {"ok": False, "error": str(exc)})
    except KeyError as exc: await _send_json(send, 404, {"ok": False, "error": str(exc).strip("'")})
    except ValueError as exc: await _send_json(send, 400, {"ok": False, "error": str(exc)})


async def handle_bucket_api_request(
    scope: dict[str, Any], receive: Any, send: Any, req_path: str, method: str,
    headers: list[tuple[bytes, bytes]], raw_qs: str = "",
) -> None:
    """ASGI handler for /web/api/workspace/tree, /web/api/sessions/{id}/bucket, pins, and file access."""
    qs_auth = urllib.parse.parse_qs(raw_qs, keep_blank_values=True)
    extra_pass = (qs_auth.get("passphrase", [""])[0] or "").strip()
    if await reject_unapproved_password_header(send, headers, scope, extra_passphrase=extra_pass, method=method):
        return
    auth = authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, extra_passphrase=extra_pass, scope=scope)
    if auth is None:
        await _send_json(send, 401, {"ok": False, "error": "Authentication required. Sign in with Passkey or approved-IP recovery password."}, [(b"cache-control", b"no-store")])
        return
    if method in ("POST", "PUT", "PATCH", "DELETE") and await reject_if_cookie_csrf(send, auth, method, headers, scope):
        return

    if req_path.endswith("/web/api/workspace/tree") or req_path.endswith("/api/workspace/tree"):
        qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True)
        inc_raw = (qs_map.get("include_captures", ["1"])[0] or "1").strip().lower()
        await _send_json(send, 200, await anyio.to_thread.run_sync(build_workspace_tree_payload, inc_raw not in ("0", "false", "no")))
        return

    if req_path.endswith("/web/api/workspace/project-captures") or req_path.endswith("/api/workspace/project-captures"):
        qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True)
        pid_req = (qs_map.get("project_id", [""])[0] or "").strip()
        if not pid_req:
            await _send_json(send, 400, {"ok": False, "error": "Missing project_id"})
            return
        await _send_json(send, 200, await anyio.to_thread.run_sync(get_project_captures_payload, pid_req))
        return

    for pattern, kind in ((r"/api/sessions/([^/]+)/bucket$", "bucket"), (r"/api/sessions/([^/]+)/file$", "file"), (r"/api/sessions/([^/]+)/download-zip$", "zip"), (r"/api/sessions/([^/]+)/pins$", "pins")):
        if not (m_route := re.search(pattern, req_path)):
            continue
        cid = m_route.group(1).strip()
        if not validate_conv_id(cid):
            await _send_json(send, 400, {"ok": False, "error": "Invalid conversation_id"})
            return
        if kind == "bucket":
            await _send_json(send, 200, await anyio.to_thread.run_sync(get_session_bucket_payload, cid))
        elif kind == "file":
            qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=False)
            rel_path = (qs_map.get("path", [""])[0] or "").strip()
            status_code, payload = await anyio.to_thread.run_sync(get_session_file_payload, cid, rel_path)
            await _send_json(send, status_code, payload)
        elif kind == "pins":
            await _handle_pins_api_request(receive, send, cid, method, raw_qs)
        else:
            ws_path, _, _ = await anyio.to_thread.run_sync(_resolve_session_workspace_info, cid)
            await _handle_download_zip(receive, send, cid, ws_path=ws_path, brain_dir=AGY_BRAIN_DIR)
        return

    await _send_json(send, 404, {"ok": False, "error": "Endpoint not found"})
