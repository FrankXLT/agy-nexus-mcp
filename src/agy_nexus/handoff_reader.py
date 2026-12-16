#!/usr/bin/env python3
"""agy_nexus.handoff_reader — Safe Staged Handoff Markdown Reader & Detail Builder."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any

from agy_nexus import config as cfg, handoff_queue, run_advisor
from agy_nexus.hygiene import scrub_nxl_tokens

_MAX_HANDOFF_READ_BYTES = 256_000
_BODY_START = "<!-- BEGIN_USER_HANDOFF_BODY -->"
_BODY_END = "<!-- END_USER_HANDOFF_BODY -->"
_LOCAL_HOME_PATH_RE = re.compile(r"(?:file://)?(?:/home/[^/\s`'\")>]+|/Users/[^/\s`'\")>]+)(?:/[^\s`'\")>]+)*")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_GOAL_HEADING_RE = re.compile(r"^(?:user\s+goal(?:\s*(?:&|and)\s*why)?|goal\s*(?:&|and)\s*why|why(?:\s+it\s+matters)?)$", re.IGNORECASE)
_SEES_HEADING_RE = re.compile(r"^what\s+(?:the\s+)?user\s+sees(?:\s*,\s*taps)?(?:\s*(?:&|and)\s*expects)?$", re.IGNORECASE)
_FOOTER_HEADING_RE = re.compile(r"^(?:surgical\s+fast-path\s+lifecycle|full\s+4-step|existing-session|mandatory\s+modular\s+architecture|skill\s+directives)", re.IGNORECASE)


def _strip_local_paths(text: str, project_label: str = "") -> str:
    """Replace raw local home directory paths with a safe workspace placeholder."""
    placeholder = f"<{project_label}>" if project_label else "<workspace>"
    return _LOCAL_HOME_PATH_RE.sub(lambda _m: placeholder, str(text or ""))


def _strip_paths_recursive(value: Any, project_label: str = "") -> Any:
    """Recursively strip raw local home paths across nested dicts, lists, and strings."""
    if isinstance(value, str):
        return _strip_local_paths(value, project_label)
    if isinstance(value, list):
        return [_strip_paths_recursive(v, project_label) for v in value]
    if isinstance(value, dict):
        return {k: _strip_paths_recursive(v, project_label) for k, v in value.items()}
    return value


def _resolve_safe_staged_file(staged_root: Path, raw_candidate: str | Path) -> Path | None:
    """Resolve candidate file strictly inside `staged_root` without following any symlinks."""
    raw_str = str(raw_candidate or "").strip()
    if not raw_str:
        return None
    cand = Path(raw_str)
    try:
        if cand.is_symlink():
            return None
        resolved = cand.resolve()
    except OSError:
        return None
    if resolved == staged_root or not resolved.is_relative_to(staged_root) or resolved.is_symlink() or not resolved.is_file():
        return None
    cur = staged_root
    for part in resolved.relative_to(staged_root).parts:
        cur = cur / part
        if cur.is_symlink():
            return None
    return resolved


def _load_handoff_markdown(bg_dir: Path, handoff_id: str, ticket: dict[str, Any]) -> tuple[str, bool]:
    """Load bounded markdown for `handoff_id` from `bg_dir/staged_handoffs`, rejecting escapes/symlinks."""
    staged_dir = bg_dir / "staged_handoffs"
    try:
        if staged_dir.is_symlink():
            return "", False
        staged_root = staged_dir.resolve()
    except OSError:
        return "", False
    if not staged_root.is_dir():
        return "", False
    safe_file = _resolve_safe_staged_file(staged_root, str(ticket.get("handoff_file") or ""))
    if safe_file is None:
        safe_file = next((p for c in sorted(staged_root.glob(f"{handoff_id}__*.md")) if (p := _resolve_safe_staged_file(staged_root, c)) is not None), None)
    if safe_file is None:
        return "", False
    try:
        with safe_file.open("rb") as fh:
            return fh.read(_MAX_HANDOFF_READ_BYTES).decode("utf-8", errors="replace"), True
    except OSError:
        return "", False


def _extract_body_window(raw_md: str) -> str:
    """Extract user handoff body between markers, or strip frontmatter/comment envelopes."""
    text = str(raw_md or "").strip()
    if not text:
        return ""
    if _BODY_START in text:
        body = text.split(_BODY_START, 1)[1]
        return (body.rsplit(_BODY_END, 1)[0] if _BODY_END in body else body).strip()

    lines = text.splitlines()
    idx = next((i + 1 for i in range(1, len(lines)) if lines[i].strip() == "---"), 0) if lines and lines[0].strip() == "---" else 0
    out: list[str] = []
    in_comment = False
    for line in lines[idx:]:
        s = line.strip()
        if not out and (not s or s.startswith("<!--")):
            in_comment = "<!--" in s and "-->" not in s
            continue
        if in_comment:
            in_comment = "-->" not in s
            continue
        if not out and s.startswith(">"):
            continue
        out.append(line)
    return "\n".join(out).strip()


def _parse_handoff_sections(raw_md: str) -> tuple[str, str, str]:
    """Parse `User Goal & Why`, `What the User Sees`, and clean `brief_markdown` from markdown."""
    body = _extract_body_window(raw_md)
    if not body:
        return "", "", ""

    buckets: dict[str, list[str]] = {"goal": [], "sees": []}
    active_key: str | None = None
    active_level, in_fence, stop_fallback = 0, False, False
    cur_lines: list[str] = []
    fallback_lines: list[str] = []

    def _flush() -> None:
        nonlocal active_key, cur_lines
        if active_key and cur_lines and (chunk := re.sub(r"\n{3,}", "\n\n", "\n".join(cur_lines).strip())):
            buckets[active_key].append(chunk)
        active_key, cur_lines = None, []

    for line in body.splitlines():
        if line.strip().startswith(("```", "~~~")):
            in_fence = not in_fence
        elif not in_fence and (m := _HEADING_RE.match(line)):
            lvl = len(m.group(1))
            norm = re.sub(r"\s+", " ", re.sub(r"^\d+(?:\.\d+)*[.)]\s*", "", re.sub(r"[`*_~]+", "", m.group(2)).strip()).rstrip(":").strip())
            if _FOOTER_HEADING_RE.match(norm):
                _flush()
                stop_fallback = True
                break
            is_goal, is_sees = bool(_GOAL_HEADING_RE.match(norm)), bool(_SEES_HEADING_RE.match(norm))
            if is_goal or is_sees:
                _flush()
                active_key, active_level = ("goal" if is_goal else "sees"), lvl
                continue
            if active_key and lvl <= active_level:
                _flush()
        if active_key:
            cur_lines.append(line)
        if not stop_fallback:
            fallback_lines.append(line)

    _flush()
    goal_md, sees_md = "\n\n".join(buckets["goal"]).strip(), "\n\n".join(buckets["sees"]).strip()
    parts = [p for p in (f"## User Goal & Why\n\n{goal_md}" if goal_md else "", f"## What the User Sees, Taps & Expects\n\n{sees_md}" if sees_md else "") if p]
    brief_md = "\n\n".join(parts) if parts else re.sub(r"\n{3,}", "\n\n", "\n".join(fallback_lines).strip())[:4000]
    return goal_md, sees_md, brief_md


def _safe_quota_snapshot(bg_dir: Path) -> dict[str, Any] | None:
    """Best-effort read of live quota snapshot without ever raising."""
    try:
        from agy_nexus.telemetry_scanner import get_live_quota_and_pool_status
        return get_live_quota_and_pool_status(cfg.AGY_DATA_DIR, cfg.AGY_CONFIG_DIR, bg_dir=bg_dir)
    except Exception:
        return None


def _build_safe_launch_card(ticket: dict[str, Any], bg_dir: Path, quota_info: dict[str, Any] | None, proj_label: str) -> dict[str, Any]:
    """Build sanitized launch card metadata from `run_advisor.format_launch_advice_for_ticket`."""
    eff_quota = quota_info if quota_info is not None else _safe_quota_snapshot(bg_dir)
    try:
        advice = run_advisor.format_launch_advice_for_ticket(ticket, quota_info=eff_quota)
    except Exception:
        advice = {"recommended_setup": {}, "launch_card": ""}
    rec = advice.get("recommended_setup") if isinstance(advice, dict) and isinstance(advice.get("recommended_setup"), dict) else {}
    exec_mode = str(ticket.get("execution_mode") or rec.get("ide_mode") or "plan").strip().lower()
    model, pool = str(rec.get("model") or "Gemini 4 Carbon").strip(), str(rec.get("pool") or "Gemini IDE Pool").strip()
    ide_mode = str(rec.get("ide_mode") or ("Fast" if exec_mode == "fast" else "Plan")).strip()
    surgeon_role, path_label = str(rec.get("surgeon_role") or "").strip(), str(rec.get("path_label") or "").strip()
    return {
        "model": model,
        "effort": str(ticket.get("effort") or ("medium" if exec_mode == "fast" else "high")).strip().lower(),
        "execution_mode": exec_mode,
        "handoff_mode": str(ticket.get("handoff_mode") or "intent").strip().lower(),
        "pool": pool,
        "reason": _strip_local_paths(str(rec.get("why") or ""), proj_label),
        "headline": _strip_local_paths(str(rec.get("task_size_label") or path_label or ""), proj_label),
        "session_mode": str(rec.get("session_recommendation") or "Open a New IDE Chat").strip(),
        "worktree_mode": str(rec.get("worktree_recommendation") or "Keep Worktree OFF").strip(),
        "branch": str(rec.get("branch") or "develop").strip(),
        "ide_mode": ide_mode,
        "surgeon_role": surgeon_role,
        "badges": [b for b in (model, ide_mode, pool, path_label, surgeon_role) if b],
        "paste_prompt": _strip_local_paths(str(rec.get("paste_prompt") or f"Run handoff {ticket.get('handoff_id', '')}"), proj_label),
        "text": _strip_local_paths(str(advice.get("launch_card") or ""), proj_label),
    }


def _build_run_prompt(hid: str, title: str, project_name: str, status: str, brief_source: str, wave_label: str) -> str:
    """Build a compact, copyable IDE launch prompt free of local home directory paths."""
    compact = re.sub(r"\s+", " ", _strip_local_paths(brief_source or wave_label, project_name)).strip()
    if len(compact) > 600:
        compact = compact[:597].rstrip() + "..."
    lines = [f"Run handoff {hid}: {title}", f"Project: {project_name} | Status: {status}"]
    return "\n".join([*lines, "", compact] if compact else lines)


def _find_ticket_in_index(doc: dict[str, Any], hid: str) -> dict[str, Any] | None:
    """Locate ticket matching canonicalized `hid` by `handoff_id` or `ticket_id` case-insensitively."""
    hid_low = hid.lower()
    for ticket in reversed(doc.get("tickets") or []):
        if isinstance(ticket, dict) and any(
            (v := str(ticket.get(k) or "").strip()) and (v.lower() == hid_low or handoff_queue.canonicalize_handoff_id(v) == hid_low)
            for k in ("handoff_id", "ticket_id")
        ):
            return ticket
    return None


def get_handoff_detail(
    handoff_id: str, bg_dir: Path | None = None, quota_info: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Load, sanitize, and parse staged handoff ticket metadata and markdown sections."""
    hid = handoff_queue.canonicalize_handoff_id(handoff_id)
    if not hid:
        return 400, {"ok": False, "status": "INVALID_HANDOFF_ID", "error": "Invalid handoff ID."}

    eff_bg = Path(bg_dir) if bg_dir is not None else Path(cfg.AGY_BG_DIR)
    raw_ticket = _find_ticket_in_index(handoff_queue._read_index_unlocked(eff_bg), hid)
    if raw_ticket is None:
        return 404, {"ok": False, "status": "NOT_FOUND", "error": f"Handoff ticket '{hid}' was not found."}

    decorated = handoff_queue._decorate_ticket(raw_ticket, datetime.now(timezone.utc))
    raw_repo = _strip_local_paths(str(decorated.get("repo_slug") or "").strip())
    raw_proj = str(decorated.get("project_name") or raw_repo or decorated.get("project_id") or "workspace").strip()
    project_name = _strip_local_paths(raw_proj, raw_repo or "workspace")
    repo_slug = _strip_local_paths(raw_repo, project_name)
    title = _strip_local_paths(str(decorated.get("title") or hid).strip(), project_name)
    status = str(decorated.get("status") or "STAGED").strip().upper()
    raw_md, has_docs = _load_handoff_markdown(eff_bg, hid, raw_ticket)
    user_goal, what_sees, brief_md = (_strip_local_paths(x, project_name) for x in _parse_handoff_sections(raw_md))
    safe_ticket = {
        k: _strip_paths_recursive(v, project_name)
        for k, v in decorated.items()
        if k not in ("workspace_path", "claimed_workspace_path", "handoff_file", "workspace")
    }
    detail = {
        "handoff_id": hid, "title": title, "status": status,
        "project_id": _strip_local_paths(str(decorated.get("project_id") or "").strip(), project_name),
        "project_name": project_name, "repo_slug": repo_slug,
        "conversation_id": str(decorated.get("claimed_by_conversation_id") or decorated.get("target_conversation_id") or "").strip(),
        "relative_age": str(decorated.get("relative_age") or "").strip(),
        "updated_at": str(decorated.get("updated_at") or "").strip(),
        "created_at": str(decorated.get("created_at") or "").strip(),
        "execution_mode": str(decorated.get("execution_mode") or "plan").strip().lower(),
        "handoff_mode": str(decorated.get("handoff_mode") or "intent").strip().lower(),
        "workflow_ids": list(decorated.get("workflow_ids") or []),
        "launch_card": _build_safe_launch_card(raw_ticket, eff_bg, quota_info, project_name),
        "user_goal_and_why": user_goal, "what_user_sees": what_sees, "brief_markdown": brief_md,
        "run_prompt": _build_run_prompt(hid, title, project_name, status, user_goal or brief_md, str(decorated.get("wave_label") or "")),
        "has_docs": bool(has_docs),
    }
    return 200, scrub_nxl_tokens(_strip_paths_recursive({"ok": True, "locked": False, "ticket": safe_ticket, "detail": detail}, project_name))
