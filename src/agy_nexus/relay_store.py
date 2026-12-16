#!/usr/bin/env python3
"""agy_nexus.relay_store — Atomic Flock-Protected 30-Day Relay Room Store & Queries."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Iterator

import agy_nexus.config as cfg
from agy_nexus.handoff_queue_store import _write_mode_600
from agy_nexus.hygiene import scrub_nxl_text, scrub_nxl_tokens
import agy_nexus.lane_guard as lane_guard
from agy_nexus.media_discovery import clean_truncated_backticks
import agy_nexus.project_groups as project_groups
from agy_nexus.relay_schema import (
    GEMINI_META, GEMINI_RECIPIENT_ID, STALE_DIRECTED_SECONDS, VALID_RECEIPT_STATUSES, _iso_from_ts,
    build_group_bundle_metadata, is_gemini_target, normalize_message_group_fields, resolve_relay_recipients,
    schema_error, validate_relay_message_fields, validate_session_id, validate_status_board_fields,
)
from agy_nexus.relay_symbol_check import enrich_post_references, evaluate_references

RETENTION_DAYS = 30
RETENTION_SECONDS = RETENTION_DAYS * 86400

def _store_paths() -> tuple[Path, Path]:
    data_dir = Path(cfg.AGY_DATA_DIR)
    return data_dir / "relay_room.json", data_dir / "relay_room.lock"

def _empty_doc() -> dict[str, Any]: return {"version": 1, "next_seq": 1, "messages": [], "project_statuses": {}}

def _safe_ts(val: Any) -> float:
    try: return float(val or 0.0)
    except (TypeError, ValueError): return 0.0

def _safe_int(val: Any) -> int:
    try: return int(val or 0)
    except (TypeError, ValueError): return 0

def _format_age(created_ts: float, eff_now: float) -> str:
    sec = max(0, int(eff_now - created_ts))
    return f"{sec}s ago" if sec < 60 else (f"{sec // 60}m ago" if sec < 3600 else (f"{sec // 3600}h ago" if sec < 86400 else f"{sec // 86400}d ago"))

def _load_doc_from_disk(store_path: Path, *, backup_corrupt: bool = False) -> dict[str, Any]:
    """Parse relay_room.json safely, backing up corrupt files when writing."""
    project_groups._assert_not_symlink(store_path)
    doc = _empty_doc()
    if not store_path.is_file(): return doc
    raw_text = ""
    try:
        fd = os.open(str(store_path), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "r", encoding="utf-8", errors="replace") as fh: raw_text = fh.read()
        loaded = json.loads(raw_text)
        if isinstance(loaded, dict):
            return {"version": int(loaded.get("version") or 1), "next_seq": max(1, int(loaded.get("next_seq") or 1)), "messages": [m for m in (loaded.get("messages") or []) if isinstance(m, dict)], "project_statuses": dict(loaded["project_statuses"]) if isinstance(loaded.get("project_statuses"), dict) else {}}
    except (OSError, ValueError, TypeError) as exc:
        if isinstance(exc, OSError) and exc.errno == getattr(errno, "ELOOP", -1): raise ValueError(f"Refusing symlink path: {store_path}") from exc
        if backup_corrupt and raw_text:
            try:
                bak_path = store_path.with_name(f"relay_room.corrupt.{int(time.time())}.json")
                project_groups._assert_not_symlink(bak_path)
                _write_mode_600(bak_path, raw_text)
            except (OSError, ValueError): pass
    return doc

def _read_store_readonly() -> dict[str, Any]:
    """Read relay_room.json under shared flock without creating or mutating files."""
    store_path, lock_path = _store_paths()
    project_groups._assert_not_symlink(store_path)
    if not store_path.is_file(): return _empty_doc()
    with project_groups._flock_guard(lock_path, exclusive=False):
        return _load_doc_from_disk(store_path, backup_corrupt=False)

def _prune_expired_messages(doc: dict[str, Any], eff_now: float) -> None:
    doc["messages"] = [m for m in (doc.get("messages") or []) if isinstance(m, dict) and (eff_now - _safe_ts(m.get("created_ts"))) <= RETENTION_SECONDS]

@contextmanager
def _locked_store(eff_now: float) -> Iterator[tuple[dict[str, Any], dict[str, bool]]]:
    """Acquire exclusive flock on relay_room.lock and persist atomically when state['save'] is True."""
    store_path, lock_path = _store_paths()
    project_groups._assert_not_symlink(store_path)
    store_path.parent.mkdir(parents=True, exist_ok=True)
    state = {"save": False}
    with project_groups._flock_guard(lock_path, exclusive=True):
        doc = _load_doc_from_disk(store_path, backup_corrupt=True)
        yield doc, state
        if state["save"]:
            project_groups._assert_not_symlink(store_path)
            _prune_expired_messages(doc, eff_now)
            _write_mode_600(store_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")

def _resolve_caller(caller_project: str, *, config_dir: Path | None, allow_gemini_caller: bool = False, allow_monitor_caller: bool = False) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    cp_low = (caller_project or "").strip().lower()
    if allow_monitor_caller and cp_low in ("", "all", "all_projects", "all projects", "discovery", "discovery (all projects)", "monitor", "session monitor", GEMINI_RECIPIENT_ID, f"@{GEMINI_RECIPIENT_ID}"):
        return {"project_id": "", "project_name": "Discovery (All Projects)", "slug": "discovery", "groups": []}, None
    if allow_gemini_caller and cp_low in (GEMINI_RECIPIENT_ID, f"@{GEMINI_RECIPIENT_ID}"): return dict(GEMINI_META), None
    proj = lane_guard.resolve_project_identity(caller_project, config_dir=config_dir, require_existing_dir=False)
    if proj is None or proj.get("archived") or proj.get("is_archived"):
        return None, {"ok": False, "status": "RELAY_PROJECT_UNRESOLVED", "error": f"Unknown or archived caller_project: {caller_project!r}"}
    out = dict(proj)
    try: out["groups"] = project_groups.get_project_group_tags(str(out["project_id"]), config_dir=config_dir)
    except Exception: out["groups"] = list(out.get("groups") or [])
    return out, None

def _parse_ids(ids: list[str] | tuple[str, ...] | str) -> list[str]:
    if isinstance(ids, str): raw = [p.strip() for p in re.split(r"[\s,]+", ids) if p.strip()]
    elif isinstance(ids, (list, tuple)): raw = [p.strip() for p in ids if isinstance(p, str) and p.strip()]
    else: return []
    return list(dict.fromkeys(item.lower() for item in raw))

def _project_lookup(config_dir: Path | None) -> dict[str, dict[str, Any]]:
    try:
        groups_doc = project_groups.load_project_groups(config_dir=config_dir).get("groups") or {}
        out: dict[str, dict[str, Any]] = {}
        for p in lane_guard.list_active_projects(config_dir=config_dir, require_existing_dir=False):
            if pid := str(p.get("project_id") or ""):
                out[pid] = {**p, "groups": [tag for tag, grp in groups_doc.items() if pid in (grp.get("project_ids") or [])]}
        return out
    except Exception: return {}

def _compute_receipt_metrics(msg: dict[str, Any], eff_now: float, project_index: dict[str, dict[str, Any]]) -> tuple[dict[str, int], dict[str, list[dict[str, str]]], bool]:
    """Compute live receipt rollup counts, named receipt_details buckets, and stale status."""
    targets = [str(pid) for pid in (msg.get("target_project_ids") or [])]
    receipts = msg.get("receipts") if isinstance(msg.get("receipts"), dict) else {}
    target_names = msg.get("target_names") if isinstance(msg.get("target_names"), dict) else {}
    target_tags = msg.get("target_tags") if isinstance(msg.get("target_tags"), list) else []
    tag_map = {pid: str(target_tags[idx]) for idx, pid in enumerate(targets)} if len(target_tags) == len(targets) else {}
    details: dict[str, list[dict[str, str]]] = {st: [] for st in ("read", "accepted", "replied", "skipped", "unseen")}
    for pid in targets:
        rec = receipts.get(pid) if isinstance(receipts.get(pid), dict) else {}
        st = str(rec.get("status") or "unseen").lower()
        st = st if st in VALID_RECEIPT_STATUSES else "unseen"
        meta = project_index.get(pid) or (GEMINI_META if pid == GEMINI_RECIPIENT_ID else {})
        tag = str(tag_map.get(pid) or meta.get("tag") or f"@{meta.get('slug') or pid}")
        details[st].append({"project_id": pid, "project_name": str(target_names.get(pid) or meta.get("project_name") or pid), "slug": str(meta.get("slug") or tag.lstrip("@")), "tag": tag, "status": st, "updated_at": str(rec.get("updated_at") or ""), "linked_handoff_id": str(rec.get("linked_handoff_id") or "")})
    ro, acc, rep, skp, uns = (len(details[k]) for k in ("read", "accepted", "replied", "skipped", "unseen"))
    counts = {"read": ro + acc + rep, "read_only": ro, "accepted": acc, "replied": rep, "skipped": skp, "unseen": uns, "total": len(targets)}
    is_stale = bool(not msg.get("retracted") and not msg.get("superseded_by") and msg.get("scope") == "directed" and max(0.0, eff_now - _safe_ts(msg.get("created_ts"))) > STALE_DIRECTED_SECONDS and (uns + ro) > 0)
    return counts, details, is_stale

def _decorate_message(
    msg: dict[str, Any], caller_pid: str, eff_now: float, *, include_body: bool, project_index: dict[str, dict[str, Any]],
    config_dir: Path | None = None, workspace: str = "", repo_cache: dict[tuple[str, str], Path | None] | None = None,
    verify_cache: dict[tuple[str, str, str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build either a compact header dict or full message payload with live computed fields."""
    counts, details, is_stale = _compute_receipt_metrics(msg, eff_now, project_index)
    targets = [str(p) for p in (msg.get("target_project_ids") or [])]
    receipts = msg.get("receipts") if isinstance(msg.get("receipts"), dict) else {}
    my_status = str((receipts.get(caller_pid) or {}).get("status") or "unseen") if (caller_pid and caller_pid in targets) else ("sent" if (caller_pid and caller_pid == str(msg.get("sender_project_id") or "")) else "")
    gemini_status = str((receipts.get(GEMINI_RECIPIENT_ID) or {}).get("status") or "unseen") if GEMINI_RECIPIENT_ID in targets else ""
    created_ts = _safe_ts(msg.get("created_ts"))
    norm_scope, group_tag, group_tags, group_label = normalize_message_group_fields(msg)
    out: dict[str, Any] = {
        "id": str(msg.get("id") or ""), "kind": str(msg.get("kind") or ""), "area": str(msg.get("area") or ""),
        "summary": str(msg.get("summary") or ""), "header": str(msg.get("header") or ""),
        "affects": list(msg.get("affects") or []), "scope": norm_scope, "group_tag": group_tag,
        "group_tags": group_tags, "group_label": group_label, "to_raw": str(msg.get("to_raw") or ""),
        "sender_project_id": str(msg.get("sender_project_id") or ""), "sender_project_name": str(msg.get("sender_project_name") or ""),
        "sender_slug": str(msg.get("sender_slug") or ""), "sender_tag": str(msg.get("sender_tag") or ""),
        "sender_session_id": str(msg.get("sender_session_id") or ""), "recipient_count": len(targets),
        "created_at": str(msg.get("created_at") or ""), "created_ts": created_ts, "age": _format_age(created_ts, eff_now),
        "is_stale": is_stale, "my_status": my_status, "is_gemini_request": is_gemini_target(msg), "gemini_status": gemini_status,
        "counts": counts, "supersedes_id": str(msg.get("supersedes_id") or ""), "superseded_by": str(msg.get("superseded_by") or ""),
    }
    if include_body or norm_scope not in ("all", "group", "oaw"): out.update({"target_project_ids": targets, "target_tags": list(msg.get("target_tags") or [])})
    if include_body:
        refs = evaluate_references(msg.get("references"), config_dir=config_dir, workspace=workspace, repo_cache=repo_cache, verify_cache=verify_cache)
        out.update({"target_names": dict(msg.get("target_names") or {}), "what_and_why": str(msg.get("what_and_why") or ""), "technical_nugget": str(msg.get("technical_nugget") or ""), "references": refs, "retracted": bool(msg.get("retracted")), "retracted_at": str(msg.get("retracted_at") or ""), "superseded_at": str(msg.get("superseded_at") or ""), "receipts": {k: dict(v) for k, v in receipts.items() if isinstance(v, dict)}, "receipt_details": details})
    return out

def _norm_tok(val: Any) -> str: return re.sub(r"[^a-z0-9]+", "-", str(val or "").strip().lower()).strip("-")

def _parse_iso_ts(raw: Any) -> float:
    try:
        dt = datetime.fromisoformat(str(raw or "").strip().replace("Z", "+00:00"))
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).timestamp()
    except Exception: return 0.0

def _load_live_tickets(bg_dir: Path | None) -> list[dict[str, Any]]:
    """Resolve bg_dir safely and load non-superseded handoff tickets without failing on missing dir."""
    eff_bg = Path(bg_dir) if bg_dir is not None else None
    if eff_bg is None:
        try:
            import agy_nexus.config as _cfg
            raw_bg = getattr(_cfg, "AGY_BG_DIR", None) or os.getenv("AGY_BG_DIR", "").strip()
            eff_bg = Path(raw_bg).expanduser() if raw_bg else (Path(_cfg.AGY_DATA_DIR) / "sidecar_data/ag-bridge-bg" if getattr(_cfg, "AGY_DATA_DIR", None) else None)
        except Exception: eff_bg = Path(os.getenv("AGY_BG_DIR", "").strip()).expanduser() if os.getenv("AGY_BG_DIR", "").strip() else None
    if eff_bg is None: return []
    try:
        import agy_nexus.handoff_queue as handoff_queue
        res = handoff_queue.list_handoff_tickets(eff_bg, status_filter="ALL", include_superseded=False, auto_reconcile=False, limit=200)
        return [t for t in ((res.get("tickets") if isinstance(res, dict) else None) or []) if isinstance(t, dict)]
    except Exception: return []

def _group_tickets_by_project(tickets: list[dict[str, Any]], project_index: dict[str, dict[str, Any]], raw_statuses: dict[str, Any]) -> tuple[dict[str, tuple[tuple[int, float, int], float, dict[str, Any]]], dict[str, list[tuple[float, int, dict[str, Any]]]], dict[str, dict[str, Any]]]:
    """Group latest primary ticket (IN_WORK > STAGED > COMPLETED) and staged queue per project."""
    combined = {**{str(k): dict(v) for k, v in raw_statuses.items() if isinstance(v, dict)}, **{str(k): dict(v) for k, v in project_index.items() if isinstance(v, dict)}}
    alias_map: dict[str, str] = {}
    for pid, meta in combined.items():
        for tok in (pid, meta.get("slug"), meta.get("project_name"), *(meta.get("aliases") or ()), *(Path(str(p).rstrip("/")).name for p in (meta.get("workspace_paths") or ()) if p)):
            low = str(tok or "").strip().lower()
            for k in (low, _norm_tok(low)):
                if k: alias_map.setdefault(k, pid)
    rank_map, primary, staged_by_pid = {"IN_WORK": 0, "STAGED": 1, "COMPLETED": 2}, {}, {}
    for t in tickets:
        st = str(t.get("status") or "").strip().upper()
        if st not in rank_map: continue
        t_pid, ws_raw = str(t.get("project_id") or "").strip(), str(t.get("workspace_path") or "").strip().rstrip("/")
        ws_base = Path(ws_raw).name.lower() if ws_raw else ""
        pid = t_pid if (t_pid and t_pid in combined) else next((alias_map.get(k) or "" for item in (t_pid, t.get("repo_slug"), t.get("slug"), ws_base, t.get("repo_name"), t.get("project_name")) for low in (str(item or "").strip().lower(),) for k in (low, _norm_tok(low)) if alias_map.get(k)), "")
        pid = pid or t_pid or _norm_tok(t.get("repo_slug") or t.get("slug") or ws_base or t.get("repo_name") or t.get("project_name")) or str(t.get("handoff_id") or "").rsplit("-", 1)[0]
        if not pid: continue
        t_ts, seq = _parse_iso_ts(t.get("updated_at") or t.get("claimed_at") or t.get("completed_at") or t.get("created_at")), _safe_int(t.get("sequence"))
        score = (rank_map[st], -t_ts, -seq)
        if pid not in primary or score < primary[pid][0]: primary[pid] = (score, t_ts, t)
        if st == "STAGED": staged_by_pid.setdefault(pid, []).append((-t_ts, -seq, t))
    for lst in staged_by_pid.values(): lst.sort(key=lambda item: (item[0], item[1]))
    return primary, staged_by_pid, combined


def _ticket_to_status_entry(pid: str, t: dict[str, Any], next_staged: dict[str, Any] | None, meta: dict[str, Any], stored: dict[str, Any], ticket_ts: float, eff_now: float) -> dict[str, Any]:
    """Build a Relay project_status card dict from a live handoff ticket."""
    st, hid = str(t.get("status") or "").strip().upper(), str(t.get("handoff_id") or t.get("ticket_id") or "").strip()
    title_or_wave = str(t.get("title") or t.get("wave_label") or t.get("summary") or hid or "Active handoff").strip()
    prefix = "In work" if st == "IN_WORK" else ("Staged" if st == "STAGED" else "Idle — completed")
    working = f"{prefix} ({hid}): {title_or_wave}" if (hid and st != "COMPLETED") else (f"{prefix} {hid}: {title_or_wave}" if hid else f"{prefix}: {title_or_wave}")
    if next_staged:
        n_hid, n_txt = str(next_staged.get("handoff_id") or "").strip(), str(next_staged.get("title") or next_staged.get("wave_label") or next_staged.get("summary") or "").strip()
        up_next = f"Next ({n_hid}): {n_txt}" if (n_hid and n_txt) else (f"Next: {n_hid}" if n_hid else n_txt)
    elif st in ("IN_WORK", "STAGED"):
        wave_sum = str(t.get("wave_label") or t.get("summary") or "").strip()
        up_next = wave_sum if (wave_sum and wave_sum != title_or_wave) else f"{t.get('execution_mode') or 'plan'} · {hid}"
    else: up_next = "Ready for next staged handoff"
    ws_raw = str(t.get("workspace_path") or "").strip().rstrip("/")
    slug = str(meta.get("slug") or stored.get("slug") or t.get("repo_slug") or (Path(ws_raw).name if ws_raw else "") or _norm_tok(t.get("project_name")) or pid)
    pname = str(meta.get("project_name") or stored.get("project_name") or t.get("project_name") or t.get("repo_name") or slug or pid)
    updated_at = str(t.get("updated_at") or t.get("claimed_at") or t.get("completed_at") or t.get("created_at") or "") or (_iso_from_ts(ticket_ts) if ticket_ts > 0 else "")
    session_id = str(t.get("claimed_by_conversation_id") or t.get("target_conversation_id") or stored.get("session_id") or "").strip()
    return {"project_id": pid, "project_name": pname, "slug": slug, "tag": str(meta.get("tag") or stored.get("tag") or (f"@{slug}" if slug else "")), "groups": list(meta.get("groups") if meta.get("groups") is not None else (stored.get("groups") or [])), "working_on_now": clean_truncated_backticks(working, 240), "up_next": clean_truncated_backticks(up_next, 240), "session_id": session_id, "handoff_id": hid, "updated_at": updated_at, "updated_ts": ticket_ts, "age": _format_age(ticket_ts, eff_now) if ticket_ts > 0 else ""}

def _build_project_statuses_list(doc: dict[str, Any], eff_now: float, project_index: dict[str, dict[str, Any]] | None = None, config_dir: Path | None = None, bg_dir: Path | None = None, max_items: int = 24) -> list[dict[str, Any]]:
    """Build Relay project status strip, preferring fresher live handoff tickets over stale manual entries."""
    raw = doc.get("project_statuses") if isinstance(doc.get("project_statuses"), dict) else {}
    p_index = project_index if project_index is not None else (_project_lookup(config_dir) if config_dir is not None else {})
    tickets = _load_live_tickets(bg_dir)
    primary, staged_by_pid, combined = _group_tickets_by_project(tickets, p_index, raw) if tickets else ({}, {}, {})
    entries_by_pid = {
        str(pid): {**{k: (clean_truncated_backticks(v, 240) if k in ("working_on_now", "up_next") else v) for k, v in e.items() if k != "is_oaw"}, "groups": list(p_index[pid]["groups"]) if pid in p_index else list(e.get("groups") or (["oaw"] if e.get("is_oaw") else [])), "age": _format_age(_safe_ts(e.get("updated_ts")), eff_now) if _safe_ts(e.get("updated_ts")) > 0 else ""}
        for pid, e in raw.items() if isinstance(e, dict)
    }
    for pid, (_, t_ts, ticket) in primary.items():
        stored = entries_by_pid.get(pid) or {}
        if not stored or t_ts > _safe_ts(stored.get("updated_ts")):
            hid = str(ticket.get("handoff_id") or ticket.get("ticket_id") or "").strip()
            next_staged = next((s for _, _, s in staged_by_pid.get(pid, []) if str(s.get("handoff_id") or "").strip() != hid), None)
            entries_by_pid[pid] = _ticket_to_status_entry(pid, ticket, next_staged, combined.get(pid) or {}, stored, t_ts, eff_now)
    entries = sorted(entries_by_pid.values(), key=lambda item: _safe_ts(item.get("updated_ts")), reverse=True)
    return entries[:max_items] if max_items > 0 else entries

def _resolve_scope_filter(scope: str, doc: dict[str, Any], config_dir: Path | None, eff_now: float | None = None) -> tuple[str, str, str]:
    raw_scope = (scope or "all").strip()
    low = raw_scope.lower() or "all"
    if low in ("all", "@all"): return "all", "", ""
    if low in (GEMINI_RECIPIENT_ID, f"@{GEMINI_RECIPIENT_ID}"): return GEMINI_RECIPIENT_ID, "", ""
    if low in ("group", "@group", "directed", "@directed"): return low.lstrip("@"), "", ""
    if (cfg_grp := project_groups.resolve_group_by_token(raw_scope, config_dir=config_dir)) is not None:
        return str(cfg_grp["tag"]), "", str(cfg_grp["tag"])
    cand_tag, now_ts = project_groups.normalize_group_tag(raw_scope), time.time() if eff_now is None else eff_now
    if cand_tag and any(not m.get("retracted") and not m.get("superseded_by") and (_safe_ts(m.get("created_ts")) + RETENTION_SECONDS >= now_ts) and cand_tag in normalize_message_group_fields(m)[2] for m in (doc.get("messages") or []) if isinstance(m, dict)):
        return cand_tag, "", cand_tag
    fp = lane_guard.resolve_project_identity(raw_scope, config_dir=config_dir, require_existing_dir=False)
    return low, (str(fp["project_id"]) if fp and not fp.get("archived") and not fp.get("is_archived") else ""), ""

def _matches_scope(msg: dict[str, Any], scope_clean: str, filter_pid: str, filter_group_tag: str = "") -> bool:
    if scope_clean == "all": return True
    if scope_clean == GEMINI_RECIPIENT_ID: return is_gemini_target(msg)
    norm_scope, _, msg_gtags, _ = normalize_message_group_fields(msg)
    if scope_clean == "group": return norm_scope == "group"
    if scope_clean == "directed": return norm_scope == "directed"
    if filter_group_tag: return norm_scope == "group" and filter_group_tag in msg_gtags
    targets = [str(p) for p in (msg.get("target_project_ids") or [])]
    if filter_pid: return filter_pid in targets or str(msg.get("sender_project_id") or "") == filter_pid
    tag_tok = scope_clean if scope_clean.startswith("@") else f"@{scope_clean}"
    return scope_clean in [t.lower() for t in targets] or tag_tok in [str(t).lower() for t in (msg.get("target_tags") or [])] or str(msg.get("sender_slug") or "").lower() == scope_clean.lstrip("@") or str(msg.get("sender_project_id") or "").lower() == scope_clean

def _filter_and_decorate_messages(doc: dict[str, Any], *, caller_pid: str, scope: str, unread_only: bool, days: int, include_superseded: bool, include_body: bool, restrict_to_caller_when_read: bool, eff_now: float, config_dir: Path | None, project_index: dict[str, dict[str, Any]], workspace: str = "") -> tuple[list[dict[str, Any]], str, int]:
    """Shared read-only query filter and newest-first decorator for headers and web bundles."""
    eff_days = max(1, min(RETENTION_DAYS, int(days)))
    scope_clean, filter_pid, filter_group_tag = _resolve_scope_filter(scope, doc, config_dir, eff_now)
    items, repo_cache, verify_cache = [], {}, {}
    for msg in doc.get("messages") or []:
        if msg.get("retracted") or (eff_now - _safe_ts(msg.get("created_ts"))) > eff_days * 86400: continue
        if (not include_superseded and bool(msg.get("superseded_by"))) or not _matches_scope(msg, scope_clean, filter_pid, filter_group_tag): continue
        targets = [str(p) for p in (msg.get("target_project_ids") or [])]
        dec = _decorate_message(msg, caller_pid, eff_now, include_body=include_body, project_index=project_index, config_dir=config_dir, workspace=workspace, repo_cache=repo_cache, verify_cache=verify_cache)
        is_sender_gem_unseen = bool(caller_pid and dec["sender_project_id"] == caller_pid and GEMINI_RECIPIENT_ID in targets and dec.get("gemini_status") == "unseen")
        if unread_only:
            if not (((caller_pid in targets and dec["my_status"] == "unseen") or is_sender_gem_unseen or (scope_clean == GEMINI_RECIPIENT_ID and dec.get("gemini_status") == "unseen")) if caller_pid else (dec["counts"]["unseen"] > 0)): continue
        elif restrict_to_caller_when_read and caller_pid and scope_clean != GEMINI_RECIPIENT_ID and not (caller_pid in targets or dec["sender_project_id"] == caller_pid): continue
        items.append(dec)
    items.sort(key=lambda item: _safe_ts(item.get("created_ts")), reverse=True)
    return items, scope_clean, eff_days

def list_relay_headers(caller_project: str = "", scope: str = "all", unread_only: bool = True, days: int = 30, include_superseded: bool = False, now_ts: float | None = None, config_dir: Path | None = None, bg_dir: Path | None = None, include_statuses: bool = True, allow_monitor_caller: bool = False) -> dict[str, Any]:
    """Strictly read-only query returning compact relay headers and project status strip."""
    caller, err = _resolve_caller(caller_project, config_dir=config_dir, allow_monitor_caller=allow_monitor_caller)
    if err or caller is None: return scrub_nxl_tokens(err)  # type: ignore[return-value]
    eff_now, doc, project_index = float(now_ts) if now_ts is not None else time.time(), _read_store_readonly(), _project_lookup(config_dir)
    headers, scope_clean, eff_days = _filter_and_decorate_messages(doc, caller_pid=str(caller["project_id"]), scope=scope, unread_only=unread_only, days=days, include_superseded=include_superseded, include_body=False, restrict_to_caller_when_read=True, eff_now=eff_now, config_dir=config_dir, project_index=project_index)
    statuses = _build_project_statuses_list(doc, eff_now, project_index=project_index, config_dir=config_dir, bg_dir=bg_dir) if include_statuses else []
    return scrub_nxl_tokens({"ok": True, "caller_project": caller, "scope": scope_clean, "unread_only": bool(unread_only), "days": eff_days, "total": len(headers), "headers": headers, "project_statuses": statuses})

def _fits_wire_budget(payload: dict[str, Any], max_escaped_bytes: int) -> bool:
    if max_escaped_bytes <= 0: return True
    inner = json.dumps(payload, separators=(",", ": "), ensure_ascii=False)
    return len(inner.encode("utf-8")) <= 17_800 and len(json.dumps(inner).encode("utf-8")) <= max_escaped_bytes

def _can_touch_gemini_receipt(msg: dict[str, Any], targets: list[str], caller_pid: str, allow_gemini_receipt: bool) -> bool:
    """Return True when caller may update the upward @gemini receipt without touching foreign targets."""
    return bool(allow_gemini_receipt and GEMINI_RECIPIENT_ID in targets and (caller_pid in (GEMINI_RECIPIENT_ID, str(msg.get("sender_project_id") or "")) or targets == [GEMINI_RECIPIENT_ID]))

def read_relay_messages(caller_project: str, ids: list[str] | str, now_ts: float | None = None, config_dir: Path | None = None, max_bytes: int = 0, allow_gemini_receipt: bool = True, workspace: str = "", restrict_to_caller: bool = False) -> dict[str, Any]:
    """Read full relay messages by ID, transitioning only kept caller unseen->read receipts."""
    caller, err = _resolve_caller(caller_project, config_dir=config_dir, allow_gemini_caller=allow_gemini_receipt)
    if err or caller is None: return scrub_nxl_tokens(err)  # type: ignore[return-value]
    caller_pid, eff_now = str(caller["project_id"]), float(now_ts) if now_ts is not None else time.time()
    iso_now, req_ids, store_path = _iso_from_ts(eff_now), _parse_ids(ids), _store_paths()[0]
    if not req_ids or not store_path.is_file(): return scrub_nxl_tokens({"ok": True, "caller_project": caller, "messages": [], "missing_ids": req_ids})
    project_index, found, missing, remaining, repo_cache, verify_cache = _project_lookup(config_dir), [], [], [], {}, {}
    with _locked_store(eff_now) as (doc, state):
        by_id = {str(m.get("id") or "").lower(): m for m in (doc.get("messages") or [])}
        for idx, mid in enumerate(req_ids):
            msg = by_id.get(mid)
            if msg is None: missing.append(mid); continue
            targets = [str(p) for p in (msg.get("target_project_ids") or [])]
            if restrict_to_caller and caller_pid and not ((caller_pid in targets) or (str(msg.get("sender_project_id") or "") == caller_pid) or (allow_gemini_receipt and GEMINI_RECIPIENT_ID in targets)):
                missing.append(mid); continue
            dec = _decorate_message(msg, caller_pid, eff_now, include_body=True, project_index=project_index, config_dir=config_dir, workspace=workspace, repo_cache=repo_cache, verify_cache=verify_cache)
            if max_bytes > 0 and found and not _fits_wire_budget({"ok": True, "caller_project": caller, "messages": [*found, dec], "missing_ids": missing, "remaining_ids": req_ids[idx:][:25]}, max_bytes):
                remaining = req_ids[idx:]; break
            if not msg.get("retracted"):
                slots = list(dict.fromkeys(s for s in (caller_pid if caller_pid in targets else "", GEMINI_RECIPIENT_ID if _can_touch_gemini_receipt(msg, targets, caller_pid, allow_gemini_receipt) else "") if s))
                receipts, changed = msg.setdefault("receipts", {}), False
                for slot in slots:
                    rec = dict(receipts.get(slot) or {"status": "unseen"})
                    if str(rec.get("status") or "unseen") == "unseen":
                        rec.update({"status": "read", "updated_at": iso_now, "updated_ts": eff_now, "read_at": iso_now})
                        receipts[slot], state["save"], changed = rec, True, True
                if changed: dec = _decorate_message(msg, caller_pid, eff_now, include_body=True, project_index=project_index, config_dir=config_dir, workspace=workspace, repo_cache=repo_cache, verify_cache=verify_cache)
            found.append(dec)
    out: dict[str, Any] = {"ok": True, "caller_project": caller, "messages": found, "missing_ids": missing}
    if remaining: out.update({"messages_truncated": True, "truncated_messages_count": len(remaining), "remaining_ids": remaining[:25]})
    return scrub_nxl_tokens(out)

def mark_relay_status(caller_project: str, ids: list[str] | str, status: str, linked_handoff_id: str | None = None, now_ts: float | None = None, config_dir: Path | None = None, allow_gemini_receipt: bool = True) -> dict[str, Any]:
    """Update caller's own receipt status on targeted messages without touching foreign receipts."""
    clean_status = str(status or "").strip().lower()
    if clean_status not in VALID_RECEIPT_STATUSES: return scrub_nxl_tokens(schema_error("status", f"status must be one of {VALID_RECEIPT_STATUSES}, got {status!r}"))
    caller, err = _resolve_caller(caller_project, config_dir=config_dir, allow_gemini_caller=allow_gemini_receipt)
    if err or caller is None: return scrub_nxl_tokens(err)  # type: ignore[return-value]
    caller_pid, eff_now = str(caller["project_id"]), float(now_ts) if now_ts is not None else time.time()
    iso_now, req_ids, store_path = _iso_from_ts(eff_now), _parse_ids(ids), _store_paths()[0]
    updated_ids, ignored_ids, not_recipient_ids, missing_ids = [], [], [], []
    if not store_path.is_file(): missing_ids = list(req_ids)
    else:
        with _locked_store(eff_now) as (doc, state):
            by_id = {str(m.get("id") or "").lower(): m for m in (doc.get("messages") or [])}
            for mid in req_ids:
                msg = by_id.get(mid)
                if msg is None: missing_ids.append(mid); continue
                if msg.get("retracted"): ignored_ids.append(mid); continue
                targets = [str(p) for p in (msg.get("target_project_ids") or [])]
                target_slot = caller_pid if caller_pid in targets else (GEMINI_RECIPIENT_ID if _can_touch_gemini_receipt(msg, targets, caller_pid, allow_gemini_receipt) else "")
                if not target_slot: not_recipient_ids.append(mid); ignored_ids.append(mid); continue
                rec = dict(msg.setdefault("receipts", {}).get(target_slot) or {})
                rec.update({"status": clean_status, "updated_at": iso_now, "updated_ts": eff_now})
                if clean_status in ("read", "accepted", "replied") and not rec.get("read_at"): rec["read_at"] = iso_now
                if linked_handoff_id is not None: rec["linked_handoff_id"] = str(linked_handoff_id).strip()
                msg["receipts"][target_slot] = rec; updated_ids.append(mid); state["save"] = True
    return scrub_nxl_tokens({"ok": True, "status": "UPDATED", "receipt_status": clean_status, "caller_project": caller, "updated_ids": updated_ids, "ignored_ids": ignored_ids, "not_recipient_ids": not_recipient_ids, "missing_ids": missing_ids})

def _apply_status_board_update(doc: dict[str, Any], caller: dict[str, Any], status_vals: dict[str, str | None], eff_now: float, session_id: str | None = None) -> dict[str, Any]:
    pid, sid = str(caller["project_id"]), str(session_id or "").strip()
    statuses = doc.setdefault("project_statuses", {}); prev = dict(statuses.get(pid) or {})
    entry = {"project_id": pid, "project_name": str(caller.get("project_name") or pid), "slug": str(caller.get("slug") or ""), "tag": str(caller.get("tag") or ""), "groups": list(caller.get("groups") if caller.get("groups") is not None else (prev.get("groups") or [])), "working_on_now": status_vals["working_on_now"] if status_vals["working_on_now"] is not None else str(prev.get("working_on_now") or ""), "up_next": status_vals["up_next"] if status_vals["up_next"] is not None else str(prev.get("up_next") or ""), "session_id": sid or str(prev.get("session_id") or ""), "updated_at": _iso_from_ts(eff_now), "updated_ts": eff_now}
    statuses[pid] = scrub_nxl_tokens(entry); return statuses[pid]

def _handle_retract(doc: dict[str, Any], state: dict[str, bool], caller: dict[str, Any], retract_id: str, eff_now: float, config_dir: Path | None, project_index: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    rid, caller_pid = retract_id.strip().lower(), str(caller["project_id"])
    target = next((m for m in (doc.get("messages") or []) if str(m.get("id") or "").lower() == rid), None)
    if target is None: return {"ok": False, "status": "RELAY_NOT_FOUND", "error": f"Relay message {rid!r} not found."}
    if str(target.get("sender_project_id") or "") != caller_pid: return {"ok": False, "status": "RELAY_RETRACT_FORBIDDEN", "error": f"Project {caller.get('project_name') or caller_pid} cannot retract {rid} owned by {target.get('sender_project_name') or target.get('sender_project_id')}."}
    target.update({"retracted": True, "retracted_at": _iso_from_ts(eff_now), "retracted_ts": eff_now}); state["save"] = True
    return {"ok": True, "status": "RETRACTED", "retracted_id": rid, "message": _decorate_message(target, caller_pid, eff_now, include_body=True, project_index=project_index if project_index is not None else {}, config_dir=config_dir)}

def _validate_supersede_target(doc: dict[str, Any], sup_id: str, caller_pid: str, recipient_info: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    target = next((m for m in (doc.get("messages") or []) if str(m.get("id") or "").lower() == sup_id), None)
    if target is None or target.get("retracted"): return None, {"ok": False, "status": "RELAY_SUPERSEDE_INVALID", "field": "supersedes_id", "error": f"Target message {sup_id!r} missing or retracted."}
    if target.get("superseded_by"): return None, {"ok": False, "status": "RELAY_SUPERSEDE_INVALID", "field": "supersedes_id", "error": f"Target message {sup_id!r} was already superseded by {target['superseded_by']}."}
    if str(target.get("sender_project_id") or "") != caller_pid: return None, {"ok": False, "status": "RELAY_SUPERSEDE_INVALID", "field": "supersedes_id", "error": f"Cannot supersede message {sup_id!r} from another sender."}
    old_scope, _, old_gtags, _ = normalize_message_group_fields(target)
    new_scope, _, new_gtags, _ = normalize_message_group_fields(recipient_info)
    if (old_scope == "all" and new_scope != "all") or (old_scope == "group" and new_scope != "all" and (new_scope != "group" or (old_gtags and (not new_gtags or not set(old_gtags).issubset(set(new_gtags)))))):
        return None, {"ok": False, "status": "RELAY_SUPERSEDE_INVALID", "field": "supersedes_id", "error": f"Superseding scope {new_scope!r} cannot narrow or switch away from {old_scope!r}."}
    old_t, new_t = set(str(p) for p in (target.get("target_project_ids") or [])), set(str(p) for p in (recipient_info.get("target_project_ids") or []))
    if old_scope == GEMINI_RECIPIENT_ID and not (new_scope == "all" or bool(recipient_info.get("is_gemini_request")) or GEMINI_RECIPIENT_ID in new_t):
        return None, {"ok": False, "status": "RELAY_SUPERSEDE_INVALID", "field": "supersedes_id", "error": "Superseding @gemini message must retain @gemini or @all scope."}
    if old_scope == "directed" and new_scope != "all" and not (old_t & new_t):
        return None, {"ok": False, "status": "RELAY_SUPERSEDE_INVALID", "field": "supersedes_id", "error": "Superseding directed message shares no recipients with target."}
    return target, None

def _allocate_next_id(doc: dict[str, Any]) -> str:
    max_seq = max([int(m.group(1)) for msg in (doc.get("messages") or []) if (m := re.match(r"^rly-(\d+)$", str(msg.get("id") or "").strip().lower()))] or [0])
    seq = max(int(doc.get("next_seq") or 1), max_seq + 1); doc["next_seq"] = seq + 1
    return f"rly-{seq:04d}"

def post_relay_message(caller_project: str, kind: str = "", area: str = "", summary: str = "", affects: list[str] | str | None = None, what_and_why: str = "", to: str | list[str] = "@all", technical_nugget: str | None = None, references: list[dict[str, Any]] | str | None = None, working_on_now: str | None = None, up_next: str | None = None, supersedes_id: str | None = None, retract_id: str | None = None, session_id: str | None = None, now_ts: float | None = None, config_dir: Path | None = None, workspace: str = "") -> dict[str, Any]:
    """Post a validated relay message, retract an owned note, or update project status board."""
    caller, err = _resolve_caller(caller_project, config_dir=config_dir)
    if err or caller is None: return scrub_nxl_tokens(err)  # type: ignore[return-value]
    sid, sid_err = validate_session_id(session_id)
    if sid_err: return scrub_nxl_tokens(sid_err)
    caller_pid, eff_now = str(caller["project_id"]), float(now_ts) if now_ts is not None else time.time()
    iso_now = _iso_from_ts(eff_now)
    if retract_id and str(retract_id).strip():
        project_index = _project_lookup(config_dir)
        with _locked_store(eff_now) as (doc, state): return scrub_nxl_tokens(_handle_retract(doc, state, caller, str(retract_id), eff_now, config_dir, project_index))
    area, summary, what_and_why = (scrub_nxl_text(v) if isinstance(v, str) else v for v in (area, summary, what_and_why))
    technical_nugget, working_on_now, up_next = (scrub_nxl_text(v) if isinstance(v, str) else v for v in (technical_nugget, working_on_now, up_next))
    affects = scrub_nxl_tokens(affects)
    status_vals: dict[str, str | None] | None = None
    if working_on_now is not None or up_next is not None:
        status_vals, st_err = validate_status_board_fields(working_on_now, up_next)
        if st_err: return scrub_nxl_tokens(st_err)
        if not (summary or "").strip() and not (what_and_why or "").strip() and not (area or "").strip():
            with _locked_store(eff_now) as (doc, state):
                entry = _apply_status_board_update(doc, caller, status_vals or {}, eff_now, sid); state["save"] = True
            return scrub_nxl_tokens({"ok": True, "status": "STATUS_UPDATED", "project_status": entry})
    validated, val_err = validate_relay_message_fields(kind=kind, area=area, summary=summary, affects=affects, what_and_why=what_and_why, technical_nugget=technical_nugget, references=references)
    if val_err or validated is None: return scrub_nxl_tokens(val_err)  # type: ignore[return-value]
    if validated.get("references"): enrich_post_references(validated["references"], config_dir=config_dir, workspace=workspace)
    recipient_info, rec_err = resolve_relay_recipients(to, caller_pid, config_dir=config_dir)
    if rec_err or recipient_info is None: return scrub_nxl_tokens(rec_err)  # type: ignore[return-value]
    project_index, sup_id = _project_lookup(config_dir), str(supersedes_id or "").strip().lower()
    with _locked_store(eff_now) as (doc, state):
        _prune_expired_messages(doc, eff_now); sup_target = None
        if sup_id:
            sup_target, sup_err = _validate_supersede_target(doc, sup_id, caller_pid, recipient_info)
            if sup_err: return scrub_nxl_tokens(sup_err)
        new_id = _allocate_next_id(doc)
        if sup_target is not None: sup_target.update({"superseded_by": new_id, "superseded_at": iso_now, "superseded_ts": eff_now})
        init_st = "read" if recipient_info["sender_self_directed"] else "unseen"
        receipts = {pid: {"status": init_st, "updated_at": iso_now, "updated_ts": eff_now, **({"read_at": iso_now} if init_st == "read" else {})} for pid in recipient_info["target_project_ids"]}
        is_grp = recipient_info["scope"] == "group"
        new_msg = {"id": new_id, **scrub_nxl_tokens(validated), "scope": recipient_info["scope"], "group_tag": str(recipient_info.get("group_tag") or "") if is_grp else "", "group_tags": list(recipient_info.get("group_tags") or []) if is_grp else [], "group_label": str(recipient_info.get("group_label") or "") if is_grp else "", "to_raw": recipient_info["to_raw"], "sender_project_id": caller_pid, "sender_project_name": str(caller.get("project_name") or caller_pid), "sender_slug": str(caller.get("slug") or ""), "sender_tag": str(caller.get("tag") or ""), "sender_session_id": sid, "target_project_ids": list(recipient_info["target_project_ids"]), "target_tags": list(recipient_info["target_tags"]), "target_names": dict(recipient_info["target_names"]), "sender_self_directed": bool(recipient_info["sender_self_directed"]), "is_gemini_request": bool(recipient_info.get("is_gemini_request")), "created_at": iso_now, "created_ts": eff_now, "receipts": receipts, "retracted": False, "retracted_at": "", "supersedes_id": sup_id, "superseded_by": "", "superseded_at": ""}
        doc.setdefault("messages", []).append(new_msg)
        if status_vals is not None: _apply_status_board_update(doc, caller, status_vals, eff_now, sid)
        state["save"] = True
    if (recipient_info.get("scope") == "directed" or recipient_info.get("is_gemini_request")) and not recipient_info.get("sender_self_directed"):
        try:
            from agy_nexus.relay_bus import publish_event
            publish_event("relay_mention", title=f"Relay {validated['kind']}: {caller.get('project_name') or caller_pid}", body=f"{validated['summary']} ({recipient_info['to_raw']})", severity="info", url="/web#relay", data={"id": new_id, "kind": validated["kind"], "to": recipient_info["to_raw"], "is_gemini_request": bool(recipient_info.get("is_gemini_request"))}, dedupe_key=f"relay:{new_id}")
        except Exception: pass
    return scrub_nxl_tokens({"ok": True, "status": "POSTED", "message": _decorate_message(new_msg, caller_pid, eff_now, include_body=True, project_index=project_index, config_dir=config_dir, workspace=workspace)})

def _compute_bundle_counts(doc: dict[str, Any], eff_now: float, caller_pid: str, project_index: dict[str, dict[str, Any]], config_dir: Path | None) -> dict[str, int]:
    """Compute aggregate 30-day Relay Room counters safe to expose even when locked."""
    active_30d, unread_cnt, directed_cnt, gemini_cnt, stale_cnt, superseded_cnt = 0, 0, 0, 0, 0, 0
    for msg in doc.get("messages") or []:
        if msg.get("retracted") or (eff_now - _safe_ts(msg.get("created_ts"))) > RETENTION_SECONDS: continue
        if msg.get("superseded_by"): superseded_cnt += 1; continue
        active_30d += 1; counts, _, is_stale = _compute_receipt_metrics(msg, eff_now, project_index)
        directed_cnt += int(msg.get("scope") == "directed"); gemini_cnt += int(is_gemini_target(msg)); stale_cnt += int(is_stale)
        targets, receipts = [str(p) for p in (msg.get("target_project_ids") or [])], msg.get("receipts") if isinstance(msg.get("receipts"), dict) else {}
        sender_pid, gemini_st = str(msg.get("sender_project_id") or ""), str((receipts.get(GEMINI_RECIPIENT_ID) or {}).get("status") or "unseen")
        unread_cnt += int(((caller_pid in targets and str((receipts.get(caller_pid) or {}).get("status") or "unseen") == "unseen") or (caller_pid == sender_pid and GEMINI_RECIPIENT_ID in targets and gemini_st == "unseen")) if caller_pid else (counts["unseen"] > 0))
    active_projs = lane_guard.list_active_projects(config_dir=config_dir, require_existing_dir=True)
    return {"active_30d_count": active_30d, "unread_count": unread_cnt, "directed_count": directed_cnt, "gemini_count": gemini_cnt, "stale_count": stale_cnt, "superseded_count": superseded_cnt, "active_projects_count": len(active_projs) if active_projs else len(doc.get("project_statuses") or {})}

def get_relay_web_bundle(unlocked: bool, scope: str = "all", unread_only: bool = False, days: int = 30, include_superseded: bool = False, caller_project: str = "", now_ts: float | None = None, config_dir: Path | None = None, workspace: str = "", bg_dir: Path | None = None) -> dict[str, Any]:
    """Return locked aggregate counts only, or full unlocked Relay Room bundle."""
    eff_now, caller_pid = float(now_ts) if now_ts is not None else time.time(), ""
    if unlocked and (caller_project or "").strip():
        resolved = lane_guard.resolve_project_identity(caller_project, config_dir=config_dir, require_existing_dir=False)
        if resolved and not resolved.get("archived") and not resolved.get("is_archived"): caller_pid = str(resolved["project_id"])
    doc, project_index = _read_store_readonly(), _project_lookup(config_dir)
    counts = _compute_bundle_counts(doc, eff_now, caller_pid, project_index, config_dir)
    if not unlocked: return scrub_nxl_tokens({"ok": True, "locked": True, "counts": counts})
    messages, _, _ = _filter_and_decorate_messages(doc, caller_pid=caller_pid, scope=scope, unread_only=unread_only, days=days, include_superseded=include_superseded, include_body=True, restrict_to_caller_when_read=False, eff_now=eff_now, config_dir=config_dir, project_index=project_index, workspace=workspace)
    active_msgs = [m for m in (doc.get("messages") or []) if isinstance(m, dict) and not m.get("retracted") and (eff_now - _safe_ts(m.get("created_ts"))) <= RETENTION_SECONDS and (include_superseded or not m.get("superseded_by"))]
    groups_meta = build_group_bundle_metadata(active_msgs, config_dir=config_dir)
    return scrub_nxl_tokens({"ok": True, "locked": False, "counts": counts, "groups": groups_meta, "project_statuses": _build_project_statuses_list(doc, eff_now, project_index=project_index, config_dir=config_dir, bg_dir=bg_dir), "messages": messages})
