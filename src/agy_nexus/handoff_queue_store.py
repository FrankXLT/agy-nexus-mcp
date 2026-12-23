#!/usr/bin/env python3
"""agy_nexus.handoff_queue_store — Atomic Flock Storage, Slugifiers & Ticket Decoration Helpers."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from agy_nexus.file_lock import LOCK_EX, LOCK_UN, flock
import json
import os
from pathlib import Path
import posixpath
import re
from typing import Any, Iterator
import urllib.parse

from agy_nexus.git_bounds import capture_head_sha, compute_authored_git_bounds, normalize_gotchas

VALID_HANDOFF_STATES = ("STAGED", "IN_WORK", "SUPERSEDED", "COMPLETED")
STATE_DISPLAY_LABELS = {
    "STAGED": "STAGED · UNCLAIMED",
    "IN_WORK": "IN-WORK",
    "SUPERSEDED": "SUPERSEDED",
    "COMPLETED": "COMPLETED",
}


def slugify_token(value: str, fallback: str = "general", max_len: int = 36) -> str:
    """Convert a repository, project, or title string into a clean lowercase slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")
    return (cleaned[:max_len].rstrip("-") if cleaned else fallback) or fallback


def _strip_ws_uri(workspace_path: str) -> str:
    """Strip file:// scheme, decode Windows/percent-encoded URIs, normalize slashes, and trim trailing slash."""
    raw = (workspace_path or "").strip()
    if not raw:
        return ""
    if raw.lower().startswith("file://"):
        rest = raw[7:]
        parts = re.split(r"([/?#\\])", rest, maxsplit=1)
        authority, delim, tail = parts[0], parts[1] if len(parts) > 1 else "", "".join(parts[1:])
        if (authority and authority.lower() != "localhost") or (delim and delim != "/") or (authority.lower() == "localhost" and not delim):
            return ""
        raw = urllib.parse.unquote(tail if authority else rest)
        if not raw.strip() or (raw != "/" and not raw.lstrip("/").strip()):
            return ""
    elif re.match(r"^file:[/\\]", raw, re.IGNORECASE):
        return ""
    elif re.match(r"^/[A-Za-z]%3[Aa](?:[/\\]|$)", raw):
        raw = urllib.parse.unquote(raw)
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return ""
    raw = raw.replace("\\", "/")
    if raw.startswith("//"):
        return ""
    if re.match(r"^/[A-Za-z]:(?:/|$)", raw):
        raw = raw[1:]
    if re.match(r"^[A-Za-z]:(?:/|$)", raw):
        raw = raw[0].upper() + raw[1:]
    if re.match(r"^[A-Za-z]:$", raw):
        return ""
    if raw == "/":
        return raw
    if re.match(r"^[A-Za-z]:/+$", raw):
        return raw[:3]
    return raw.rstrip("/")


def extract_worktree_repo_segment(workspace_path: str) -> str:
    """Extract raw `<seg>` after `/worktrees/` without slugifying (preserving dots, underscores, and case)."""
    raw = _strip_ws_uri(workspace_path)
    if not raw:
        return ""
    norm = posixpath.normpath(raw)
    if norm == ".":
        return ""
    m = re.search(r"(?:^|/)worktrees/([^/]+)", norm)
    if not m:
        return ""
    seg = m.group(1).strip()
    if not seg or seg.startswith("."):
        return ""
    return seg


def extract_worktree_repo_slug(workspace_path: str) -> str:
    """Extract normalized repo slug when workspace_path points into a `.../worktrees/<repo_slug>` tree."""
    seg = extract_worktree_repo_segment(workspace_path)
    return slugify_token(seg, "", 36) if seg else ""


def normalize_repo_slug(
    workspace_path: str = "",
    project_name: str = "",
    repo_hint: str = "",
    umbrella_roots: set[Path] | None = None,
) -> str:
    """Derive canonical repository slug for `<repo-slug>-NN` ticket numbering."""
    ws_clean = _strip_ws_uri(workspace_path)
    if ws_clean:
        wt_slug = extract_worktree_repo_slug(ws_clean)
        if wt_slug:
            return wt_slug
        p = Path(ws_clean)
        try:
            resolved = p.resolve()
        except OSError:
            resolved = p
        if not umbrella_roots or resolved not in umbrella_roots:
            if p.name and not p.name.startswith("."):
                return slugify_token(p.name, "general", 36)
    if (repo_hint or "").strip():
        return slugify_token(repo_hint, "general", 36)
    if (project_name or "").strip():
        return slugify_token(project_name, "general", 36)
    return "general"


def _parse_workspace_uris(raw: Any) -> list[str]:
    """Parse JSON list or string workspace_uris value into stripped URI strings."""
    if isinstance(raw, list):
        return [str(u).strip() for u in raw if str(u or "").strip()]
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return []
        if s.startswith("["):
            try:
                loaded = json.loads(s)
                if isinstance(loaded, list):
                    return [str(u).strip() for u in loaded if str(u or "").strip()]
            except Exception:
                return []
        return [s]
    return []


def _build_repo_context(
    source: str, workspace_path: str = "", project_id: str = "", *, config_dir: Path | None = None
) -> dict[str, str] | None:
    """Normalize a workspace/project pair into `{source, workspace_path, repo_slug, project_id}`."""
    ws_clean = _strip_ws_uri(workspace_path)
    pid_clean = (project_id or "").strip()
    raw_wt = extract_worktree_repo_segment(ws_clean) if ws_clean else ""
    wt_slug = slugify_token(raw_wt, "", 36) if raw_wt else ""
    repo_slug = wt_slug or (normalize_repo_slug(workspace_path=ws_clean) if ws_clean else "")
    probe = raw_wt or ws_clean or pid_clean
    if probe:
        try:
            from agy_nexus import lane_guard
            info = lane_guard.resolve_project_identity(probe, config_dir=config_dir, require_existing_dir=False)
            if info:
                info_pid = str(info.get("project_id") or "").strip()
                if info_pid and (not pid_clean or pid_clean.startswith("ws:")):
                    pid_clean = info_pid
                if not repo_slug or repo_slug == "general":
                    repo_slug = slugify_token(str(info.get("slug") or ""), "", 36)
        except Exception:
            pass
    if not ws_clean and not repo_slug and not pid_clean:
        return None
    return {"source": source, "workspace_path": ws_clean, "repo_slug": repo_slug, "project_id": pid_clean}


def _lookup_conv_ws_and_pid(conv_id: str) -> tuple[list[str], str]:
    """Read workspace paths and project_id for conv_id from SESSION_STATE and read-only SQLite."""
    ws_candidates: list[str] = []
    pid = ""
    try:
        import agy_nexus.config as cfg
        state = cfg.SESSION_STATE
        slot = (state.get("active_contexts") or {}).get(conv_id)
        if isinstance(slot, dict):
            if slot.get("workspace"):
                ws_candidates.append(str(slot["workspace"]).strip())
            ws_candidates.extend(_parse_workspace_uris(slot.get("workspace_uris")))
            pid = str(slot.get("project_id") or "").strip()
        ws_map_val = str((state.get("session_workspace_map") or {}).get(conv_id) or "").strip()
        if ws_map_val:
            ws_candidates.append(ws_map_val)
        ws_candidates.extend(_parse_workspace_uris((state.get("session_workspace_uris_map") or {}).get(conv_id)))
        if not pid:
            pid = str((state.get("session_project_map") or {}).get(conv_id) or "").strip()
        if (not ws_candidates or not pid) and cfg.AGY_DB_FILE.is_file():
            import sqlite3
            con = sqlite3.connect(f"file:{cfg.AGY_DB_FILE}?mode=ro", uri=True, timeout=2.0)
            try:
                row = con.execute(
                    "SELECT project_id, workspace_uris FROM conversation_summaries WHERE conversation_id = ? LIMIT 1",
                    (conv_id,),
                ).fetchone()
                if row:
                    db_pid = str(row[0] or "").strip()
                    if db_pid and not pid:
                        pid = db_pid
                    ws_candidates.extend(_parse_workspace_uris(row[1]))
            finally:
                con.close()
    except Exception:
        pass
    deduped: list[str] = []
    seen: set[str] = set()
    for raw_ws in ws_candidates:
        norm_ws = _strip_ws_uri(raw_ws)
        if norm_ws and norm_ws not in seen:
            seen.add(norm_ws)
            deduped.append(norm_ws)
    return deduped, pid


def resolve_caller_repo_contexts(
    workspace: str = "", conversation_id: str = "", *, config_dir: Path | None = None
) -> list[dict[str, str]]:
    """Resolve caller repository contexts from explicit workspace and/or conversation_id."""
    contexts: list[dict[str, str]] = []
    ws_clean = _strip_ws_uri(workspace)
    if ws_clean:
        ws_ctx = _build_repo_context("workspace", workspace_path=ws_clean, config_dir=config_dir)
        if ws_ctx:
            contexts.append(ws_ctx)
    conv_clean = (conversation_id or "").strip()
    if conv_clean:
        ws_list, conv_pid = _lookup_conv_ws_and_pid(conv_clean)
        primary_ws = ws_list[0] if ws_list else ""
        if primary_ws or conv_pid:
            conv_ctx = _build_repo_context(
                "conversation_id", workspace_path=primary_ws, project_id=conv_pid, config_dir=config_dir
            )
            if conv_ctx:
                contexts.append(conv_ctx)
    return contexts


def canonicalize_handoff_id(raw_id: str) -> str:
    """Normalize `<repo>-1` and `<repo>-01` into canonical `<repo>-01` lowercase form."""
    s = (raw_id or "").strip().lower()
    if s.startswith("resume_staged:"):
        s = s.split(":", 1)[1].strip()
    m = re.match(r"^([a-z0-9][a-z0-9_-]*?)-(\d+)$", s)
    if not m:
        return ""
    slug = slugify_token(m.group(1), "general", 36)
    num = int(m.group(2))
    return f"{slug}-{num:02d}" if num < 100 else f"{slug}-{num}"


def _queue_dir(bg_dir: Path) -> Path:
    q_dir = bg_dir / "staged_handoffs"
    q_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(q_dir, 0o700)
    except OSError:
        pass
    return q_dir


def _write_mode_600(path: Path, text: str) -> None:
    """Atomically write UTF-8 text via a 0600 sibling temp file and POSIX rename."""
    import threading
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        tmp_path.replace(path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


@contextmanager
def _locked_index(bg_dir: Path) -> Iterator[tuple[Path, dict[str, Any]]]:
    """Acquire exclusive flock on staged_handoffs/index.lock, yield (q_dir, doc), and persist changes."""
    import shutil
    q_dir = _queue_dir(bg_dir)
    lock_path = q_dir / "index.lock"
    idx_path = q_dir / "index.json"
    with lock_path.open("a+", encoding="utf-8") as lf:
        flock(lf.fileno(), LOCK_EX)
        try:
            doc: dict[str, Any] = {"version": 1, "counters": {}, "tickets": []}
            if idx_path.is_file():
                try:
                    loaded = json.loads(idx_path.read_text(encoding="utf-8", errors="replace"))
                    if isinstance(loaded, dict):
                        doc["counters"] = dict(loaded.get("counters") or {})
                        doc["tickets"] = list(loaded.get("tickets") or [])
                except Exception:
                    if idx_path.stat().st_size > 0:
                        shutil.copy2(idx_path, q_dir / f"index.corrupt.{int(datetime.now(timezone.utc).timestamp())}.json")
            yield q_dir, doc
            _write_mode_600(idx_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally:
            flock(lf.fileno(), LOCK_UN)


def _read_index_unlocked(bg_dir: Path) -> dict[str, Any]:
    idx_path = bg_dir / "staged_handoffs" / "index.json"
    if not idx_path.is_file():
        return {"version": 1, "counters": {}, "tickets": []}
    try:
        loaded = json.loads(idx_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(loaded, dict):
            return {
                "version": 1,
                "counters": dict(loaded.get("counters") or {}),
                "tickets": list(loaded.get("tickets") or []),
            }
    except Exception:
        pass
    return {"version": 1, "counters": {}, "tickets": []}


def _decorate_ticket(t: dict[str, Any], now_utc: datetime | None = None) -> dict[str, Any]:
    """Attach computed display badges and relative age onto a ticket copy."""
    out = dict(t)
    st = str(out.get("status") or "STAGED").upper()
    out["status"] = st
    out["is_unclaimed"] = st == "STAGED"
    out["status_label"] = STATE_DISPLAY_LABELS.get(st, st)
    now_ref = now_utc or datetime.now(timezone.utc)
    ts_str = str(out.get("updated_at") or out.get("created_at") or "")
    age = ""
    if ts_str:
        try:
            dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            sec = max(0, int((now_ref - dt).total_seconds()))
            age = f"{sec}s ago" if sec < 60 else (f"{sec // 60}m ago" if sec < 3600 else (f"{sec // 3600}h ago" if sec < 86400 else f"{sec // 86400}d ago"))
        except Exception:
            age = ""
    out["relative_age"] = age
    slug = str(out.get("slug") or "")
    real_id = str(out.get("handoff_id") or out.get("ticket_id") or "")
    if (not real_id or real_id == "ticket") and slug:
        real_id = slug
    out["handoff_id"] = real_id
    out["ticket_id"] = real_id
    return out


def _prune_old_tickets(q_dir: Path, tickets: list[dict[str, Any]], max_closed: int = 80) -> list[dict[str, Any]]:
    """Keep all STAGED/IN_WORK tickets and bound historical SUPERSEDED/COMPLETED entries."""
    active = [t for t in tickets if str(t.get("status") or "").upper() in ("STAGED", "IN_WORK")]
    closed = [t for t in tickets if str(t.get("status") or "").upper() not in ("STAGED", "IN_WORK")]
    if len(closed) <= max_closed:
        return tickets
    closed.sort(key=lambda x: str(x.get("updated_at") or x.get("created_at") or ""), reverse=True)
    keep_closed = closed[:max_closed]
    drop_closed = closed[max_closed:]
    for d in drop_closed:
        fp = str(d.get("handoff_file") or "")
        if fp:
            p = Path(fp)
            if p.is_file() and p.parent == q_dir:
                try:
                    p.unlink()
                except OSError:
                    pass
    keep_ids = {str(x.get("handoff_id")) for x in (active + keep_closed)}
    return [t for t in tickets if str(t.get("handoff_id")) in keep_ids]


def _supersede_matching_tickets(
    tickets: list[dict[str, Any]], clean_slug: str, sup_target: str, target_conv: str, topic_slug: str, new_id: str, ts_iso: str
) -> list[str]:
    superseded_ids: list[str] = []
    for t in tickets:
        if str(t.get("status") or "").upper() != "STAGED" or t.get("repo_slug") != clean_slug:
            continue
        if (sup_target and t.get("handoff_id") == sup_target) or (target_conv and t.get("target_conversation_id") == target_conv) or (topic_slug and t.get("topic_slug") == topic_slug):
            t.update({"status": "SUPERSEDED", "superseded_by": new_id, "superseded_at": ts_iso, "updated_at": ts_iso})
            superseded_ids.append(str(t.get("handoff_id")))
    return superseded_ids


def _ticket_matches_workspace(t: dict[str, Any], ws_clean: str, ws_slug: str) -> bool:
    """Return True if ticket belongs to ws_clean or its worktree-normalized repo slug."""
    if not ws_clean:
        return True
    t_ws = _strip_ws_uri(str(t.get("workspace_path") or ""))
    if t_ws == ws_clean:
        return True
    t_slug = str(t.get("repo_slug") or "").strip().lower() or (normalize_repo_slug(workspace_path=t_ws) if t_ws else "")
    return bool(ws_slug and ws_slug != "general" and t_slug == ws_slug)


def _ticket_matches_context(t: dict[str, Any], ctx: dict[str, str]) -> bool:
    """Return True if ticket matches a resolved caller context by workspace, repo_slug, or project_id."""
    ctx_ws = str(ctx.get("workspace_path") or "").strip()
    ctx_slug = str(ctx.get("repo_slug") or "").strip().lower()
    ctx_pid = str(ctx.get("project_id") or "").strip()
    if ctx_ws and _ticket_matches_workspace(t, ctx_ws, ctx_slug):
        return True
    t_ws = _strip_ws_uri(str(t.get("workspace_path") or ""))
    t_slug = str(t.get("repo_slug") or "").strip().lower() or (normalize_repo_slug(workspace_path=t_ws) if t_ws else "")
    if ctx_slug and ctx_slug != "general" and t_slug == ctx_slug:
        return True
    t_pid = str(t.get("project_id") or "").strip()
    return bool(ctx_pid and t_pid and not ctx_pid.startswith("ws:") and not t_pid.startswith("ws:") and ctx_pid.lower() == t_pid.lower())


def _other_workspaces_summary(staged_all: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return decorated summary entries for up to 10 most recently staged tickets."""
    return [{"handoff_id": c["handoff_id"], "repo_slug": c["repo_slug"], "title": c["title"], "relative_age": c["relative_age"]} for c in (_decorate_ticket(t) for t in list(reversed(staged_all))[:10])]


def _check_workspace_mismatch(chosen: dict[str, Any], cid_norm: str, ws_clean: str, conv_clean: str) -> dict[str, Any] | None:
    """Return WORKSPACE_MISMATCH payload if any caller repo context targets a different repository."""
    chosen_pid = str(chosen.get("project_id") or "").strip()
    chosen_ws = _strip_ws_uri(str(chosen.get("workspace_path") or ""))
    chosen_slug = slugify_token(str(chosen.get("repo_slug") or ""), "", 36) or (normalize_repo_slug(workspace_path=chosen_ws) if chosen_ws else "")
    chosen_proj = str(chosen.get("project_name") or chosen_slug)
    for ctx in resolve_caller_repo_contexts(workspace=ws_clean, conversation_id=conv_clean):
        ctx_pid = str(ctx.get("project_id") or "").strip()
        ctx_slug = str(ctx.get("repo_slug") or "").strip().lower()
        ctx_ws = str(ctx.get("workspace_path") or "").strip()
        both_pid = bool(ctx_pid and chosen_pid and not ctx_pid.startswith("ws:") and not chosen_pid.startswith("ws:"))
        mismatch = (ctx_pid.lower() != chosen_pid.lower()) if both_pid else bool(
            ctx_slug and chosen_slug and ctx_slug != "general" and chosen_slug != "general" and ctx_slug != chosen_slug.lower()
        )
        if mismatch:
            return {
                "ok": False,
                "status": "WORKSPACE_MISMATCH",
                "handoff_id": cid_norm,
                "expected_repo": chosen_slug,
                "expected_project": chosen_proj,
                "caller_repo": ctx_slug,
                "caller_workspace": ctx_ws,
                "error": (
                    f"Ticket {cid_norm} belongs to '{chosen_proj}' ({chosen_slug}), "
                    f"not current workspace '{ctx_slug or ctx_ws}'. "
                    f"Switch to '{chosen_slug}' before claiming (or pass force=True)."
                ),
            }
    return None


def _resolve_ticket_workspace(item: dict[str, Any], workspace: str = "") -> str:
    """Resolve normalized workspace path from explicit workspace or ticket metadata."""
    explicit = _strip_ws_uri(workspace)
    if explicit:
        return explicit
    candidates: list[str] = []
    for raw in (item.get("claimed_workspace_path"), item.get("workspace_path"), item.get("workspace")):
        clean = _strip_ws_uri(str(raw or ""))
        if clean and clean not in candidates:
            candidates.append(clean)
    for cand in candidates:
        try:
            if Path(cand).is_dir():
                return cand
        except OSError:
            continue
    return candidates[0] if candidates else ""


def _attach_git_bounds_for_claim(item: dict[str, Any], workspace: str = "") -> None:
    """Capture baseline head_sha_before on first IN_WORK transition without overwriting an existing SHA."""
    ws_root = _resolve_ticket_workspace(item, workspace)
    if ws_root:
        if not str(item.get("workspace_path") or "").strip():
            item["workspace_path"] = ws_root
        elif ws_root != _strip_ws_uri(str(item.get("workspace_path") or "")) and not str(item.get("claimed_workspace_path") or "").strip():
            item["claimed_workspace_path"] = ws_root
    if not str(item.get("head_sha_before") or "").strip():
        item["head_sha_before"] = capture_head_sha(ws_root) if ws_root else ""


def _attach_git_bounds_for_completion(
    item: dict[str, Any], workspace: str = "", *, gotchas: str = ""
) -> None:
    """Compute authored git bounds and normalized gotchas onto a COMPLETED ticket."""
    norm_gotchas = normalize_gotchas(gotchas)
    if norm_gotchas:
        item["gotchas"] = norm_gotchas
    ws_root = _resolve_ticket_workspace(item, workspace)
    bounds = compute_authored_git_bounds(
        ws_root,
        head_sha_before=str(item.get("head_sha_before") or ""),
        head_sha_after="",
    )
    item["git_bounds"] = bounds
    item["head_sha_before"] = str(bounds.get("head_sha_before") or "")
    item["head_sha_after"] = str(bounds.get("head_sha_after") or "")
    item["authored_added"] = int(bounds.get("authored_added") or 0)
    item["authored_deleted"] = int(bounds.get("authored_deleted") or 0)

