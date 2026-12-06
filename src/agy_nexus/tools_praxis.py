#!/usr/bin/env python3
"""agy_nexus.tools_praxis — Deadbolt-Free Local Antigravity Praxis MCP Server (`agy-praxis-mcp`).

AGY-Praxis is the internal workstation doorway pairing with AGY-Nexus (external Gemini doorway):
1. Incremental SHA-256 Polyglot semantic indexing (`polyglot_map`, `polyglot_search`, `polyglot_outline`).
2. Repo-prefixed staged handoff pass-off inbox & claiming (`praxis_handoff_inbox`, `praxis_claim_handoff`, `praxis_update_handoff`).
3. Selective Relay Bridge & one-way `@gemini` upward channel (`praxis_read_relay`, `praxis_mark_relay`, `praxis_post_relay`).
4. Bounded git diff & Polyglot symbol impact bundle (`praxis_review_bundle`).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any

from fastmcp import FastMCP

import agy_nexus.config as cfg
from agy_nexus.cloud_plan import run_cloud_plan
from agy_nexus.cloud_review import run_cloud_review
from agy_nexus.cloud_visual_audit import run_visual_audit
from agy_nexus.config import HANDOFF_ANNOTATIONS, READONLY_ANNOTATIONS, _compact_json
from agy_nexus.handoff_queue import (
    claim_handoff_for_ide,
    get_handoff_ticket,
    list_handoff_tickets,
    mark_ticket_status,
)
from agy_nexus.polyglot_index import (
    polyglot_file_outline,
    polyglot_repo_map,
    polyglot_symbol_search,
)
from agy_nexus.praxis_guards import (
    build_claim_warnings,
    build_wave_complete_receipt,
    validate_handoff_symbol_pointers,
)
from agy_nexus.praxis_relay import (
    get_pending_directed_relays,
    praxis_mark_relay_impl,
    praxis_post_relay_impl,
    praxis_read_relay_impl,
)
from agy_nexus.praxis_review_bundle import build_praxis_review_bundle
from agy_nexus.target_resolver import unwrap_staged_handoff_markdown as _unwrap_staged_handoff_markdown
from agy_nexus.workflow_gate import verify_workflow_doc_updated_for_completion

_SEAM_CHECKPOINT_HINT = (
    "~320-step clean context seam: checkpoint progress, run scoped tests, and stage the next clean handoff before long-session context degradation."
)
_MAX_QUOTA_STATE_BYTES = 512_000


def _detect_antigravity_pool_hint() -> str | None:
    """Return dual-pool hint ONLY when valid non-empty Antigravity quota/pool JSON exists on disk."""
    candidates: list[Path] = [cfg.AGY_BG_DIR / "live_quota_snapshot.json"]
    env_q = os.getenv("QUOTA_STATE_FILE", "").strip()
    if env_q:
        candidates.append(Path(env_q).expanduser())
    home = Path.home()
    candidates.extend([
        home / ".gemini" / "antigravity" / "cache" / "quota_state.json",
        home / ".cache" / "antigravity" / "quota_state.json",
    ])
    for cand in candidates:
        try:
            if not cand.is_file() or cand.is_symlink():
                continue
            st = cand.stat()
            if st.st_size <= 0 or st.st_size > _MAX_QUOTA_STATE_BYTES:
                continue
            data = json.loads(cand.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict) or not data:
            continue
        pools = data.get("pools")
        has_pool_data = (
            (isinstance(pools, dict) and any(isinstance(v, dict) and len(v) > 0 for v in pools.values()))
            or any(
                isinstance(data.get(k), (dict, list)) and len(data[k]) > 0
                for k in ("quota", "quotas", "client_model_configs")
            )
            or any(isinstance(data.get(k), dict) and len(data[k]) > 0 for k in ("google", "claude"))
        )
        if not has_pool_data:
            continue
        pool_names = [str(k) for k in pools.keys()][:4] if isinstance(pools, dict) else []
        pool_tag = f" ({'/'.join(pool_names)})" if pool_names else ""
        return (
            f"Antigravity dual-pool quota detected{pool_tag}: balance Google Gemini and Claude/Partner pools "
            "and pause or switch pools on 429 cooldowns."
        )
    return None


def _attach_praxis_hints(res: dict[str, Any]) -> dict[str, Any]:
    res["seam_checkpoint_hint"] = _SEAM_CHECKPOINT_HINT
    pool_hint = _detect_antigravity_pool_hint()
    if pool_hint:
        res["antigravity_pool_hint"] = pool_hint
    return res


_INBOX_MAX_WIRE_BYTES = 3800


def _inbox_utf8_bytes(payload: dict[str, Any]) -> int:
    return len(_compact_json(payload).encode("utf-8"))


def _enforce_inbox_wire_budget(res: dict[str, Any], max_bytes: int = _INBOX_MAX_WIRE_BYTES) -> str:
    """Enforce hard < 4 KB (<= 3800 UTF-8 bytes) ceiling on compact praxis_handoff_inbox output."""
    if _inbox_utf8_bytes(res) <= max_bytes:
        return _compact_json(res)

    if isinstance(res.get("seam_checkpoint_hint"), str):
        res["seam_checkpoint_hint"] = "~320-step seam: checkpoint & stage handoff."
    if isinstance(res.get("antigravity_pool_hint"), str):
        res["antigravity_pool_hint"] = "Dual-pool active: balance pools on 429."
    if _inbox_utf8_bytes(res) <= max_bytes:
        return _compact_json(res)

    other = res.get("other_workspaces_staged")
    if isinstance(other, list) and other:
        for cap in (5, 2, 0):
            res["other_workspaces_staged"] = [
                {**x, "title": str(x.get("title") or "")[:48]} if isinstance(x, dict) else x
                for x in other[:cap]
            ]
            if _inbox_utf8_bytes(res) <= max_bytes:
                return _compact_json(res)

    tickets = res.get("tickets")
    if isinstance(tickets, list):
        shortened = False
        while len(tickets) > 1 and _inbox_utf8_bytes(res) > max_bytes:
            tail_st = str(tickets[-1].get("status") or "").upper() if isinstance(tickets[-1], dict) else ""
            if tail_st in ("COMPLETED", "SUPERSEDED"):
                tickets.pop()
                res["tickets_truncated"] = True
                continue
            if not shortened:
                shortened = True
                for item in tickets:
                    if isinstance(item, dict):
                        item["title"] = str(item.get("title") or "")[:56]
                        item["wave_label"] = str(item.get("wave_label") or "")[:32]
                        if isinstance(item.get("workflow_ids"), list):
                            item["workflow_ids"] = item["workflow_ids"][:4]
                if _inbox_utf8_bytes(res) <= max_bytes:
                    break
            tickets.pop()
            res["tickets_truncated"] = True

    if _inbox_utf8_bytes(res) > max_bytes and isinstance(res.get("pending_directed_relays"), list):
        relays = res["pending_directed_relays"]
        for item in relays:
            if isinstance(item, dict) and "summary" in item:
                item["summary"] = str(item.get("summary") or "")[:48]
        while relays and _inbox_utf8_bytes(res) > max_bytes:
            relays.pop()
    if _inbox_utf8_bytes(res) > max_bytes:
        res.pop("other_workspaces_staged", None)
        res.pop("antigravity_pool_hint", None)
        res.pop("seam_checkpoint_hint", None)
    while isinstance(tickets, list) and tickets and _inbox_utf8_bytes(res) > max_bytes:
        tickets.pop()
        res["tickets_truncated"] = True
    if _inbox_utf8_bytes(res) > max_bytes and isinstance(res.get("workspace"), str):
        res["workspace"] = res["workspace"][-120:]
    return _compact_json(res)


praxis_mcp = FastMCP(
    name="agy-praxis-mcp",
    instructions=(
        "AGY-PRAXIS-MCP — Local Antigravity IDE Execution Doorway (Semantic Index + Gemini Handoff Inbox).\n"
        "- AST Symbol & Span Reads First: Prefer single-symbol O(1) AST slices via `polyglot_outline(..., symbol=...)` or `symbol:<path>#<sym>` first, then `polyglot_map` / `polyglot_search` / `polyglot_outline` `Lstart-Lend` spans instead of full-file reads.\n"
        "- Wave Sizing & Clean-Seam Rule: Target Waves <=250 steps ending at a clean commit seam. Run targeted single-file `pytest -q <touched_test_file>` mid-wave; save the full `pytest` + `--self-test` sweep for closeout.\n"
        "- Environment Rules (composer `Ctrl+.`): (1) Default `Local` on `develop` when no parallel chat is active; (2) `New Worktree` only when a parallel writer edits the same repo (switch branch dropdown `main` -> `develop`); (3) Existing worktree only for an unmerged side branch.\n"
        "- Hydrogen-First Routing & Quota Guardrail: Execute pre-scoped Waves in Main Agent or route 2–4 file feature/refactor passes to Hydrogen (`hydrogen-surgeon`, `model: flash`, `1–2` owned files, `<=500L` modules) conserving the Gemini IDE Pool; delegate to `claude-specialist` (`model: inherit`) only on a genuinely Claude-led session.\n"
        "- Staged Handoffs & `gotchas` Debrief: Call `praxis_handoff_inbox(workspace=...)` or `praxis_claim_handoff(handoff_id=..., workspace=..., conversation_id=...)` (returns `AMBIGUOUS_MULTIPLE_STAGED`, `SESSION_SEAM_WARNING`, `STALE_WORKTREE_WARNING`, and `[STALE SYMBOL]` pointer checks). Close with `praxis_update_handoff(handoff_id=..., status='COMPLETED', gotchas=...)` (optional <=3-line debrief) to emit `git_bounds`, `gotchas`, and `🏁 Wave Complete` receipt.\n"
        "- Selective Relay & `@gemini` Channel: `praxis_handoff_inbox` / `praxis_claim_handoff` surface `pending_directed_relays` IDs; call `praxis_read_relay(ids=...)` ONLY for relevant IDs (never full-feed scans) and update via `praxis_mark_relay`. Post upward research/seam questions via `praxis_post_relay(..., to='@gemini', kind='QUESTION', ...)`.\n"
        "- Gemini API Budget First: Run `praxis_cloud_review`, `praxis_cloud_plan`, and `praxis_visual_audit` before IDE subagent fan-out (zero IDE pool cost; fall back to `praxis_review_bundle` + sentinels on `UNCONFIGURED`/`BUDGET_LOW`)."
    ),
)


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def polyglot_map(
    workspace: str = "",
    path_prefix: str = "",
    limit: int = 120,
    force_refresh: bool = False,
    max_bytes: int = 17500,
) -> str:
    """SHA-256 index + <18KB repo map."""
    res = polyglot_repo_map(
        workspace=workspace,
        path_prefix=path_prefix,
        limit=limit,
        force_refresh=force_refresh,
        max_bytes=max_bytes,
    )
    return _compact_json(res)


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def polyglot_search(
    query: str,
    workspace: str = "",
    kind: str = "",
    limit: int = 25,
    force_refresh: bool = False,
) -> str:
    """Search indexed symbols & keys."""
    res = polyglot_symbol_search(
        query=query,
        workspace=workspace,
        kind=kind,
        limit=limit,
        force_refresh=force_refresh,
    )
    return _compact_json(res)


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def polyglot_outline(
    file_subpath: str,
    workspace: str = "",
    include_callers: bool = False,
    symbol: str = "",
) -> str:
    """File spans, or O(1) AST slice via `symbol`."""
    res = polyglot_file_outline(
        file_subpath=file_subpath,
        workspace=workspace,
        include_callers=include_callers,
        symbol=symbol,
    )
    return _compact_json(res)


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def praxis_handoff_inbox(
    workspace: str = "", status_filter: str = "ALL", include_superseded: bool = True,
    limit: int = 25, conversation_id: str = "", compact_headers: bool = True,
) -> str:
    """List handoffs + `pending_directed_relays`."""
    res = list_handoff_tickets(
        cfg.AGY_BG_DIR, workspace=workspace, status_filter=status_filter,
        include_superseded=include_superseded, limit=limit, compact_headers=compact_headers,
    )
    res["pending_directed_relays"] = get_pending_directed_relays(workspace=workspace, conversation_id=conversation_id)
    enriched = _attach_praxis_hints(res)
    return _enforce_inbox_wire_budget(enriched) if compact_headers else _compact_json(enriched)


@praxis_mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def praxis_claim_handoff(
    handoff_id: str = "",
    workspace: str = "",
    conversation_id: str = "",
    force: bool = False,
) -> str:
    """Claim STAGED handoff + seam/symbol checks."""
    res = claim_handoff_for_ide(
        cfg.AGY_BG_DIR,
        cfg.AGY_BRAIN_DIR,
        handoff_id=handoff_id,
        workspace=workspace,
        conversation_id=conversation_id,
        force=force,
    )
    if res.get("ok") and "markdown" in res:
        clean_md = _unwrap_staged_handoff_markdown(str(res.get("markdown") or ""))
        res["clean_specification"] = clean_md
        res["specification_markdown"] = clean_md
    ticket = res.get("ticket") if isinstance(res.get("ticket"), dict) else {}
    eff_ws = workspace or (str(ticket.get("claimed_workspace_path") or ticket.get("workspace_path") or "") if res.get("ok") else "")
    if eff_ws or conversation_id:
        warnings = build_claim_warnings(eff_ws, conversation_id, brain_dir=cfg.AGY_BRAIN_DIR)
        res.update(warnings)
    if res.get("ok") and ticket:
        ptr_checks = validate_handoff_symbol_pointers(ticket, workspace_path=eff_ws)
        stale_ptrs = [c for c in ptr_checks if c.get("stale")]
        if stale_ptrs:
            res["symbol_pointer_checks"] = ptr_checks
            res["stale_symbol_warnings"] = [
                f"[STALE SYMBOL] {c['path']}#{c['symbol']} ({c['status']})" for c in stale_ptrs
            ]
    res["pending_directed_relays"] = get_pending_directed_relays(
        workspace=eff_ws,
        conversation_id=conversation_id,
    )
    return _compact_json(_attach_praxis_hints(res))


@praxis_mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def praxis_update_handoff(
    handoff_id: str,
    status: str = "COMPLETED",
    conversation_id: str = "",
    notes: str = "",
    force: bool = False,
    gotchas: str = "",
) -> str:
    """Update handoff; COMPLETED emits receipt + `gotchas`."""
    st_clean = status.strip().upper()
    if st_clean == "COMPLETED":
        ticket_cur = get_handoff_ticket(cfg.AGY_BG_DIR, handoff_id)
        wf_chk = verify_workflow_doc_updated_for_completion(ticket_cur)
        if not wf_chk.get("ok"):
            return _compact_json(wf_chk)
    updated = mark_ticket_status(
        cfg.AGY_BG_DIR,
        handoff_id=handoff_id,
        new_status=status,
        conversation_id=conversation_id,
        claim_method="praxis_ide",
        notes=notes,
        gotchas=gotchas,
        force=force,
    )
    if not updated:
        return _compact_json({"ok": False, "error": f"Could not update handoff '{handoff_id}' to '{status}'."})
    out: dict[str, Any] = {"ok": True, "ticket": updated}
    if st_clean == "COMPLETED":
        receipt = build_wave_complete_receipt(
            updated,
            gotchas=gotchas,
            handoff_id=str(updated.get("handoff_id") or handoff_id),
            conversation_id=conversation_id,
        )
        out["wave_receipt"] = receipt
        out["receipt_text"] = receipt["summary"]
        out["git_bounds"] = receipt.get("git_bounds", {})
        out["gotchas"] = receipt.get("gotchas", "")
    return _compact_json(out)


@praxis_mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def praxis_read_relay(
    ids: list[str] | str,
    workspace: str = "",
    conversation_id: str = "",
) -> str:
    """Read explicit relay IDs (`rly-NNNN`)."""
    return praxis_read_relay_impl(
        ids=ids,
        workspace=workspace,
        conversation_id=conversation_id,
    )


@praxis_mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def praxis_mark_relay(
    ids: list[str] | str,
    status: str = "accepted",
    workspace: str = "",
    conversation_id: str = "",
    linked_handoff_id: str = "",
) -> str:
    """Set relay receipt (`read`|`accepted`|`skipped`|`replied`)."""
    return praxis_mark_relay_impl(
        ids=ids,
        status=status,
        workspace=workspace,
        conversation_id=conversation_id,
        linked_handoff_id=linked_handoff_id,
    )


@praxis_mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def praxis_post_relay(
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
) -> str:
    """Post `@gemini` QUESTION or relay note."""
    return praxis_post_relay_impl(
        workspace=workspace,
        to=to,
        kind=kind,
        area=area,
        summary=summary,
        what_and_why=what_and_why,
        affects=affects,
        technical_nugget=technical_nugget,
        references=references,
        supersedes_id=supersedes_id,
        working_on_now=working_on_now,
        up_next=up_next,
        conversation_id=conversation_id,
    )


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def praxis_review_bundle(
    workspace: str = "",
    conversation_id: str = "",
    base_ref: str = "",
    max_patch_lines: int = 1200,
    include_untracked: bool = True,
) -> str:
    """Write `review_diff.patch` + symbol impact."""
    return build_praxis_review_bundle(
        workspace=workspace,
        conversation_id=conversation_id,
        base_ref=base_ref,
        max_patch_lines=max_patch_lines,
        include_untracked=include_untracked,
    )


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def praxis_cloud_review(
    workspace: str = "",
    base_ref: str = "",
    release_closeout: bool = False,
    include_untracked: bool = True,
) -> str:
    """Gemini API diff+symbol review (<4KB)."""
    return run_cloud_review(
        workspace=workspace,
        base_ref=base_ref,
        release_closeout=release_closeout,
        include_untracked=include_untracked,
    )


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def praxis_visual_audit(
    image_paths: list[str] | str,
    workspace: str = "",
    focus: str = "",
) -> str:
    """Single-shot Gemini API visual audit (<4KB)."""
    return run_visual_audit(
        image_paths=image_paths,
        workspace=workspace,
        focus=focus,
    )


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def praxis_cloud_plan(
    goal: str,
    workspace: str = "",
    target_files: list[str] | str = "",
) -> str:
    """Single-shot Gemini API wave plan (<6KB)."""
    return run_cloud_plan(
        goal=goal,
        workspace=workspace,
        target_files=target_files,
    )


def main() -> None:
    if "--self-test" in sys.argv:
        m = polyglot_repo_map(limit=10)
        assert m.get("ok") is True and m.get("matched_files", 0) > 0, f"polyglot_map failed: {m}"
        print("[✓] agy-praxis-mcp self-test passed.")
        return
    praxis_mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
