#!/usr/bin/env python3
"""agy_nexus.tools_relay — Structured 30-Day Cross-Project Relay Room MCP Tools."""
from __future__ import annotations

from typing import Any

from agy_nexus.config import (
    HANDOFF_ANNOTATIONS,
    READONLY_ANNOTATIONS,
    _compact_json,
    mcp,
)
from agy_nexus.hygiene import (
    WIRE_ESCAPED_CAP_BYTES,
    WIRE_INNER_CAP_BYTES,
    compact_payload_to_wire_budget,
    scrub_nxl_tokens,
    within_wire_budget,
)
from agy_nexus.dual_leases import is_discovery_lease
from agy_nexus.lease_policy import canonical_project_matches, require_mcp_lease
import agy_nexus.relay_store as relay_store
from agy_nexus.reply_guidance import build_mode_guidance
from agy_nexus.session_leases import lease_error_json

_MAX_REMAINING_IDS = 40


def _fits_wire(payload: dict[str, Any]) -> bool:
    return within_wire_budget(_compact_json(payload), WIRE_INNER_CAP_BYTES, WIRE_ESCAPED_CAP_BYTES)


def _compact_list_to_wire(
    payload: dict[str, Any],
    list_key: str,
    trunc_key: str,
    count_key: str,
    *,
    min_keep: int = 0,
) -> list[str]:
    """Pop tail items from payload[list_key] until wire budget fits or min_keep items remain."""
    items = payload.get(list_key)
    if not isinstance(items, list) or _fits_wire(payload):
        return []
    dropped: list[str] = []
    while len(items) > min_keep and not _fits_wire(payload):
        popped = items.pop()
        if isinstance(popped, dict) and popped.get("id"):
            dropped.append(str(popped["id"]))
        payload[trunc_key] = True
        payload[count_key] = len(dropped)
        payload["remaining_ids"] = list(reversed(dropped))[:_MAX_REMAINING_IDS]
    return dropped


def _shrink_single_message_fields(payload: dict[str, Any]) -> None:
    """Compact oversized fields across relay messages and envelope lists."""
    msgs = payload.get("messages") if isinstance(payload.get("messages"), list) else ([payload["message"]] if isinstance(payload.get("message"), dict) else [])
    if not msgs or _fits_wire(payload):
        return
    suffix = "\n... [compacted for <20KB wire cap]"
    for _ in range(28):
        if _fits_wire(payload):
            return
        best_msg, best_field, best_len = None, "", 0
        for msg in msgs:
            if not isinstance(msg, dict):
                continue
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
        for msg in msgs:
            if not isinstance(msg, dict):
                continue
            for fk in ("receipt_details", "receipts", "target_names"):
                if msg.pop(fk, None) is not None:
                    trimmed = True
                    break
            if not trimmed and isinstance(msg.get("references"), list) and msg["references"]:
                msg["references"].pop()
                trimmed = True
            if trimmed:
                msg["body_truncated"] = True
                payload["messages_truncated"] = True
                break
        if trimmed:
            continue
        for list_k in ("missing_ids", "remaining_ids"):
            if isinstance(payload.get(list_k), list) and len(payload[list_k]) > 5:
                payload[list_k] = payload[list_k][: max(5, len(payload[list_k]) // 2)]
                trimmed = True
                break
        if not trimmed:
            break


def _safe_relay_call(fn: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except (OSError, ValueError, TypeError):
        return {"ok": False, "status": "RELAY_STORE_ERROR", "error": "Relay storage temporarily unavailable."}


def _authorize_relay_call(
    caller_project: str,
    lease_token: str,
    spoken_passphrase: str,
    *,
    required_scope: str = "read_only",
    allow_standing_fallback: bool = True,
    allow_discovery: bool = False,
) -> tuple[str | None, bool]:
    """Enforce active nxl_ lease with required_scope; allow discovery only when explicitly enabled."""
    ok_lease, err_json, lease = require_mcp_lease(
        lease_token=lease_token,
        spoken_passphrase=spoken_passphrase,
        caller_project=("" if allow_discovery else caller_project),
        required_scope=required_scope,
        allow_standing_fallback=allow_standing_fallback,
        allow_discovery=allow_discovery,
    )
    if not ok_lease:
        return (err_json or lease_error_json("LEASE_DENIED", "Lease authorization failed.")), False
    if allow_discovery and is_discovery_lease(lease):
        return None, True
    cp = str(caller_project or "").strip()
    if not cp:
        return lease_error_json("LEASE_SCOPE_MISMATCH", "caller_project matching the active lease project is required."), False
    if allow_discovery and isinstance(lease, dict) and (bound_pid := str(lease.get("project_id") or "").strip()):
        bound_pname = str(lease.get("project_name") or "")
        if not canonical_project_matches(cp, bound_pid, bound_pname):
            return lease_error_json(
                "LEASE_SCOPE_MISMATCH",
                f"caller_project {cp!r} does not match lease project {bound_pname or bound_pid!r}.",
            ), False
    return None, False


def _finalize_wire(payload: dict[str, Any]) -> str:
    return compact_payload_to_wire_budget(
        scrub_nxl_tokens(payload),
        serializer=_compact_json,
        max_raw_bytes=WIRE_INNER_CAP_BYTES,
        max_escaped_bytes=WIRE_ESCAPED_CAP_BYTES,
    )


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def list_relay_headers(
    caller_project: str = "",
    scope: str = "all",
    unread_only: bool = True,
    days: int = 30,
    include_superseded: bool = False,
    lease_token: str = "",
    spoken_passphrase: str = "",
) -> str:
    """Relay headers & strip."""
    auth_err, is_disc = _authorize_relay_call(
        caller_project,
        lease_token,
        spoken_passphrase,
        required_scope="read_only",
        allow_standing_fallback=True,
        allow_discovery=True,
    )
    if auth_err:
        return auth_err
    res = _safe_relay_call(
        relay_store.list_relay_headers,
        caller_project=caller_project,
        scope=scope,
        unread_only=unread_only,
        days=days,
        include_superseded=include_superseded,
        allow_monitor_caller=is_disc,
    )
    if res.get("ok"):
        if is_disc:
            res["discovery_mode"] = True
            res["mounted"] = False
            guide = (
                "Discovery mode (unmounted): mount a target session with load_session_into_gemini or "
                "unlock_sessions(lease_token=..., target_project=...) before calling read_relay_messages or mark_relay_status."
            )
        else:
            guide = (
                "Filter via scope='all'|'group'|'<group-tag>'|'directed'|'gemini'|'<project>'. Inspect full entries via "
                "read_relay_messages(ids=...) (sequential read-only follow-up calls are permitted, one call at a time, "
                "never in parallel) and acknowledge upward @gemini requests surfaced from Antigravity or update receipts "
                "via mark_relay_status(ids=..., status='accepted'|'replied')."
            )
        res["assistant_guidance"] = build_mode_guidance("status_checkin", guide)
        _compact_list_to_wire(res, "headers", "headers_truncated", "truncated_headers_count", min_keep=0)
        if not _fits_wire(res) and isinstance(res.get("project_statuses"), list):
            statuses = res["project_statuses"]
            while len(statuses) > 0 and not _fits_wire(res):
                statuses.pop()
                res["project_statuses_truncated"] = True
    return _finalize_wire(res)


@mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def read_relay_messages(
    caller_project: str,
    ids: list[str] | str,
    lease_token: str = "",
    spoken_passphrase: str = "",
) -> str:
    """Read relay messages and mark unseen read."""
    auth_err, _ = _authorize_relay_call(
        caller_project,
        lease_token,
        spoken_passphrase,
        required_scope="read_only",
        allow_standing_fallback=True,
        allow_discovery=False,
    )
    if auth_err:
        return auth_err
    res = _safe_relay_call(
        relay_store.read_relay_messages,
        caller_project=caller_project, ids=ids, max_bytes=WIRE_INNER_CAP_BYTES - 1500, restrict_to_caller=True,
    )
    if res.get("ok"):
        res["assistant_guidance"] = build_mode_guidance(
            "status_checkin",
            "Relay messages retrieved below. Sequential read-only follow-up calls are permitted (one call at a time, "
            "never in parallel); acknowledge upward @gemini requests or update receipts via "
            "mark_relay_status(ids=..., status='accepted'|'replied').",
        )
        _compact_list_to_wire(res, "messages", "messages_truncated", "truncated_messages_count", min_keep=1)
        if not _fits_wire(res):
            _shrink_single_message_fields(res)
    return _finalize_wire(res)


@mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def mark_relay_status(
    caller_project: str,
    ids: list[str] | str,
    status: str,
    linked_handoff_id: str | None = None,
    lease_token: str = "",
    spoken_passphrase: str = "",
) -> str:
    """Update relay message receipt status."""
    auth_err, _ = _authorize_relay_call(
        caller_project,
        lease_token,
        spoken_passphrase,
        required_scope="mutating_timed",
        allow_standing_fallback=False,
        allow_discovery=False,
    )
    if auth_err:
        return auth_err
    res = _safe_relay_call(
        relay_store.mark_relay_status,
        caller_project=caller_project,
        ids=ids,
        status=status,
        linked_handoff_id=linked_handoff_id,
    )
    if res.get("ok"):
        res["assistant_guidance"] = build_mode_guidance("status_checkin", "Relay status updated.")
    elif not res.get("assistant_guidance"):
        res["assistant_guidance"] = build_mode_guidance(
            "troubleshooting",
            str(res.get("error") or "Relay status update failed."),
        )
    if not _fits_wire(res):
        for list_k in ("missing_ids", "ignored_ids", "not_recipient_ids", "updated_ids"):
            if isinstance(res.get(list_k), list) and len(res[list_k]) > 10:
                res[list_k] = res[list_k][:10]
    return _finalize_wire(res)


@mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def post_relay_message(
    caller_project: str,
    to: str = "@all",
    kind: str = "FYI",
    area: str = "",
    summary: str = "",
    what_and_why: str = "",
    affects: list[str] | str = "",
    technical_nugget: str = "",
    references: list[dict[str, Any]] | str = "",
    supersedes_id: str | None = None,
    retract_id: str | None = None,
    working_on_now: str | None = None,
    up_next: str | None = None,
    session_id: str | None = None,
    lease_token: str = "",
    spoken_passphrase: str = "",
) -> str:
    """Post, supersede, or retract a relay note (to=@all|@<group>|@gemini|<project>)."""
    auth_err, _ = _authorize_relay_call(
        caller_project,
        lease_token,
        spoken_passphrase,
        required_scope="mutating_timed",
        allow_standing_fallback=False,
        allow_discovery=False,
    )
    if auth_err:
        return auth_err
    eff_affects: list[str] | str | None = (
        list(affects) if isinstance(affects, (list, tuple)) else (affects if isinstance(affects, str) and affects.strip() else None)
    )
    eff_refs: list[dict[str, Any]] | str | None = (
        references if isinstance(references, list) else (references if isinstance(references, str) and references.strip() else None)
    )
    eff_nugget: str | None = technical_nugget.strip() if isinstance(technical_nugget, str) and technical_nugget.strip() else None
    res = _safe_relay_call(
        relay_store.post_relay_message,
        caller_project=caller_project,
        kind=kind,
        area=area,
        summary=summary,
        affects=eff_affects,
        what_and_why=what_and_why,
        to=to,
        technical_nugget=eff_nugget,
        references=eff_refs,
        working_on_now=working_on_now,
        up_next=up_next,
        supersedes_id=supersedes_id,
        retract_id=retract_id,
        session_id=session_id,
    )
    if res.get("ok"):
        res["assistant_guidance"] = build_mode_guidance(
            "handoff_launch" if str(to).strip().lower() == "@gemini" else "status_checkin",
            "Relay message saved.",
        )
        if not _fits_wire(res):
            _shrink_single_message_fields(res)
    elif not res.get("assistant_guidance"):
        res["assistant_guidance"] = build_mode_guidance(
            "troubleshooting",
            str(res.get("error") or "Relay message request failed."),
        )
    return _finalize_wire(res)
