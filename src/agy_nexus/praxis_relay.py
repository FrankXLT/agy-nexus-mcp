#!/usr/bin/env python3
"""agy_nexus.praxis_relay — Selective Relay Bridge & One-Way @gemini Channel for agy-praxis-mcp."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from agy_nexus.config import _compact_json
from agy_nexus.handoff_queue_store import extract_worktree_repo_segment, resolve_caller_repo_contexts
from agy_nexus.hygiene import compact_payload_to_wire_budget, within_wire_budget
import agy_nexus.lane_guard as lane_guard
import agy_nexus.relay_store as relay_store

_WIRE_RAW_BYTES = 17_500
_WIRE_ESCAPED_BYTES = 18_200
_MAX_REMAINING_IDS = 25
_RELAY_HEADER_FIELDS: tuple[str, ...] = (
    "id", "kind", "area", "summary", "header", "sender_tag", "age", "is_stale", "affects",
)
_UNRESOLVED_WORKSPACE_ERR: dict[str, Any] = {
    "ok": False,
    "status": "WORKSPACE_UNRESOLVED",
    "error": "Could not resolve an active non-archived workspace project from workspace or conversation_id.",
}


def _fits_praxis_wire(payload: dict[str, Any]) -> bool:
    return within_wire_budget(_compact_json(payload), _WIRE_RAW_BYTES, _WIRE_ESCAPED_BYTES)


def _shrink_relay_payload_to_wire(payload: dict[str, Any]) -> None:
    """Trim oversized relay messages or secondary receipt fields before final wire compaction."""
    msgs = payload.get("messages")
    if isinstance(msgs, list) and not _fits_praxis_wire(payload):
        dropped: list[str] = []
        while len(msgs) > 1 and not _fits_praxis_wire(payload):
            popped = msgs.pop()
            if isinstance(popped, dict) and popped.get("id"):
                dropped.append(str(popped["id"]))
            payload.update({
                "messages_truncated": True,
                "truncated_messages_count": len(dropped),
                "remaining_ids": list(reversed(dropped))[:_MAX_REMAINING_IDS],
            })

    targets = msgs if isinstance(msgs, list) else ([payload["message"]] if isinstance(payload.get("message"), dict) else [])
    if not targets or _fits_praxis_wire(payload):
        return
    suffix = "\n... [compacted for <18KB wire cap]"
    for _ in range(24):
        if _fits_praxis_wire(payload):
            return
        best_msg, best_field, best_len = None, "", 0
        for msg in targets:
            if isinstance(msg, dict):
                for fk in ("technical_nugget", "what_and_why"):
                    val = msg.get(fk)
                    if isinstance(val, str) and len(val) > max(120, best_len):
                        best_msg, best_field, best_len = msg, fk, len(val)
        if best_msg is not None and best_field:
            cur = str(best_msg[best_field])
            keep = max(80, len(cur) - max(512, len(cur) // 3))
            best_msg[best_field] = (cur[:keep].rstrip() + suffix) if keep < len(cur) else cur[:80]
            best_msg["body_truncated"] = True
            payload["messages_truncated"] = True
            continue
        trimmed = False
        for msg in targets:
            if not isinstance(msg, dict):
                continue
            for fk in ("receipt_details", "receipts", "target_names"):
                if msg.pop(fk, None) is not None:
                    trimmed = True
                    break
            if not trimmed and isinstance(msg.get("references"), list) and msg["references"]:
                refs = msg["references"]
                drop_idx = next((i for i in range(len(refs) - 1, -1, -1) if not (isinstance(refs[i], dict) and refs[i].get("symbol_stale"))), len(refs) - 1)
                refs.pop(drop_idx)
                trimmed = True
            if trimmed:
                msg["body_truncated"] = True
                payload["messages_truncated"] = True
                break
        if not trimmed:
            break


def _attach_stale_reference_indicators(payload: dict[str, Any]) -> None:
    """Attach compact [STALE SYMBOL] digest lines when any message reference is stale."""
    targets = payload.get("messages") if isinstance(payload.get("messages"), list) else ([payload["message"]] if isinstance(payload.get("message"), dict) else [])
    warnings: list[str] = []
    for msg in targets:
        if not isinstance(msg, dict) or not isinstance(msg.get("references"), list):
            continue
        msg_warns: list[str] = []
        for ref in msg["references"]:
            if not isinstance(ref, dict):
                continue
            status = str(ref.get("symbol_status") or "").strip()
            if ref.get("symbol_stale") or status in ("STALE SYMBOL", "SYMBOL_MISSING"):
                label = str(ref.get("stale_label") or "[STALE SYMBOL]").strip() or "[STALE SYMBOL]"
                span = str(ref.get("path_span") or ref.get("path") or "").strip()
                file_part = span.split("#", 1)[0].strip() if span else ""
                sym = str(ref.get("symbol") or "").strip()
                target_str = f"{file_part}#{sym}" if (file_part and sym) else (span or sym or "reference")
                line = f"{label} {target_str} ({status or 'STALE SYMBOL'})"
                msg_warns.append(line)
                warnings.append(f"{msg['id']}: {line}" if msg.get("id") else line)
        if msg_warns:
            msg["stale_symbol_warnings"] = msg_warns
    if warnings:
        payload["stale_symbol_warnings"] = warnings


def _finalize_praxis_wire(payload: dict[str, Any]) -> str:
    if payload.get("ok"):
        _attach_stale_reference_indicators(payload)
        if not _fits_praxis_wire(payload):
            _shrink_relay_payload_to_wire(payload)
    return compact_payload_to_wire_budget(
        payload,
        serializer=_compact_json,
        max_raw_bytes=_WIRE_RAW_BYTES,
        max_escaped_bytes=_WIRE_ESCAPED_BYTES,
    )


def _safe_relay_call(fn: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except (OSError, ValueError, TypeError):
        return {"ok": False, "status": "RELAY_STORE_ERROR", "error": "Relay storage temporarily unavailable."}


def _ids_required_error(tool_name: str) -> str:
    return _compact_json({
        "ok": False,
        "status": "RELAY_IDS_REQUIRED",
        "error": f"{tool_name} requires explicit relay IDs (e.g. 'rly-0001'); full-feed scans are forbidden.",
    })


def resolve_ide_workspace_project(
    workspace: str = "",
    conversation_id: str = "",
    *,
    config_dir: Path | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Resolve explicit workspace or conversation_id to an active non-archived project identity."""
    for ctx in resolve_caller_repo_contexts(workspace=workspace, conversation_id=conversation_id, config_dir=config_dir):
        ws_path = str(ctx.get("workspace_path") or "").strip()
        if ws_path and lane_guard.is_archived_workspace_path(ws_path):
            continue
        pid = str(ctx.get("project_id") or "").strip()
        repo_slug = str(ctx.get("repo_slug") or "").strip()
        wt_seg = extract_worktree_repo_segment(ws_path) if ws_path else ""
        for cand in (ws_path, pid, wt_seg, repo_slug):
            if not cand or (cand == repo_slug and cand == "general"):
                continue
            proj = lane_guard.resolve_project_identity(cand, config_dir=config_dir, require_existing_dir=False)
            if proj is not None and not proj.get("archived") and not proj.get("is_archived"):
                return proj, None
    return None, dict(_UNRESOLVED_WORKSPACE_ERR)


def get_pending_directed_relays(
    workspace: str = "",
    conversation_id: str = "",
    *,
    limit: int = 5,
    config_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Strictly read-only lookup of unseen directed relay headers targeting the resolved workspace."""
    proj, err = resolve_ide_workspace_project(workspace=workspace, conversation_id=conversation_id, config_dir=config_dir)
    if err or proj is None:
        return []
    store_path, _ = relay_store._store_paths()
    if not store_path.is_file():
        return []
    pid = str(proj["project_id"])
    res = _safe_relay_call(
        relay_store.list_relay_headers,
        caller_project=pid, scope="directed", unread_only=True, days=30, include_superseded=False, config_dir=config_dir, include_statuses=False,
    )
    if not res.get("ok"):
        return []
    cap = max(1, min(int(limit), 5))
    pending: list[dict[str, Any]] = []
    for hdr in res.get("headers") or []:
        if not isinstance(hdr, dict):
            continue
        if hdr.get("scope") != "directed" or pid not in (hdr.get("target_project_ids") or []) or hdr.get("my_status") != "unseen":
            continue
        pending.append({k: hdr.get(k) for k in _RELAY_HEADER_FIELDS})
        if len(pending) >= cap:
            break
    return pending


def praxis_read_relay_impl(
    ids: list[str] | str,
    workspace: str = "",
    conversation_id: str = "",
    *,
    config_dir: Path | None = None,
) -> str:
    """Read explicit relay IDs for the resolved workspace without mutating Gemini's own receipt."""
    if not relay_store._parse_ids(ids):
        return _ids_required_error("praxis_read_relay")
    proj, err = resolve_ide_workspace_project(workspace=workspace, conversation_id=conversation_id, config_dir=config_dir)
    if err or proj is None:
        return _compact_json(err or _UNRESOLVED_WORKSPACE_ERR)
    res = _safe_relay_call(
        relay_store.read_relay_messages,
        caller_project=str(proj["project_id"]), ids=ids, config_dir=config_dir, max_bytes=17_200, allow_gemini_receipt=False, workspace=workspace, restrict_to_caller=True,
    )
    return _finalize_praxis_wire(res)


def praxis_mark_relay_impl(
    ids: list[str] | str,
    status: str = "accepted",
    workspace: str = "",
    conversation_id: str = "",
    linked_handoff_id: str = "",
    *,
    config_dir: Path | None = None,
) -> str:
    """Update the resolved workspace project's receipt status on explicit relay message IDs."""
    if not relay_store._parse_ids(ids):
        return _ids_required_error("praxis_mark_relay")
    proj, err = resolve_ide_workspace_project(workspace=workspace, conversation_id=conversation_id, config_dir=config_dir)
    if err or proj is None:
        return _compact_json(err or _UNRESOLVED_WORKSPACE_ERR)
    res = _safe_relay_call(
        relay_store.mark_relay_status,
        caller_project=str(proj["project_id"]), ids=ids, status=status,
        linked_handoff_id=((linked_handoff_id or "").strip() or None),
        config_dir=config_dir, allow_gemini_receipt=False,
    )
    return _finalize_praxis_wire(res)


def praxis_post_relay_impl(
    workspace: str = "",
    to: str = "@gemini",
    kind: str = "QUESTION",
    area: str = "",
    summary: str = "",
    what_and_why: str = "",
    affects: list[str] | str = "",
    technical_nugget: str = "",
    references: list[dict[str, Any]] | str = "",
    supersedes_id: str | None = None,
    working_on_now: str | None = None,
    up_next: str | None = None,
    conversation_id: str = "",
    *,
    config_dir: Path | None = None,
) -> str:
    """Post a one-way @gemini upward request or relay note from the resolved IDE workspace."""
    proj, err = resolve_ide_workspace_project(workspace=workspace, conversation_id=conversation_id, config_dir=config_dir)
    if err or proj is None:
        return _compact_json(err or _UNRESOLVED_WORKSPACE_ERR)
    eff_affects: list[str] | str | None = (
        list(affects) if isinstance(affects, (list, tuple)) else (affects if isinstance(affects, str) and affects.strip() else None)
    )
    eff_refs: list[dict[str, Any]] | str | None = (
        references if isinstance(references, list) else (references if isinstance(references, str) and references.strip() else None)
    )
    eff_nugget: str | None = technical_nugget.strip() if isinstance(technical_nugget, str) and technical_nugget.strip() else None
    res = _safe_relay_call(
        relay_store.post_relay_message,
        caller_project=str(proj["project_id"]), kind=kind, area=area, summary=summary,
        affects=eff_affects, what_and_why=what_and_why, to=to, technical_nugget=eff_nugget,
        references=eff_refs, working_on_now=working_on_now, up_next=up_next,
        supersedes_id=supersedes_id, session_id=((conversation_id or "").strip() or None), config_dir=config_dir, workspace=workspace,
    )
    return _finalize_praxis_wire(res)
