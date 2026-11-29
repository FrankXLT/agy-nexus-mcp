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
from agy_nexus.cloud_review import run_cloud_review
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
from agy_nexus.praxis_guards import build_claim_warnings, build_wave_complete_receipt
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


praxis_mcp = FastMCP(
    name="agy-praxis-mcp",
    instructions=(
        "AGY-PRAXIS-MCP — Local Antigravity IDE Execution Doorway (Semantic Codebase Index + Gemini Handoff Inbox).\n"
        "- Wave Sizing & Clean-Seam Rule: Target Waves at <=250 steps ending at a clean commit seam. Read files strictly via `polyglot_map` / `polyglot_search` / `polyglot_outline` Lstart-Lend spans instead of full-file reads.\n"
        "- Environment Rules (composer `Ctrl+.`): (1) Default `Local` on the main checkout (`develop`) when no parallel chat is active; (2) `New Worktree` only when a parallel writer is editing the same repo — then immediately switch its branch dropdown from `main` to `develop`; (3) Existing worktree only when continuing an unmerged side branch.\n"
        "- Quota Guardrail: Execute pre-scoped Waves directly in Main Agent with ZERO `model: pro`/`flash` subagent fan-out while conserving the Gemini IDE Pool; delegate only to `claude-specialist` (`model: inherit`) on a genuinely Claude-led session.\n"
        "- Staged Gemini Handoffs: Call `praxis_handoff_inbox(workspace=...)` or `praxis_claim_handoff(handoff_id=..., workspace=..., conversation_id=...)` (returns `AMBIGUOUS_MULTIPLE_STAGED` if 2+ staged, plus `SESSION_SEAM_WARNING` / `STALE_WORKTREE_WARNING` when triggered). Mark done with `praxis_update_handoff(handoff_id=..., status='COMPLETED')` to emit the `🏁 Wave Complete` receipt.\n"
        "- Selective Relay Reads: `praxis_handoff_inbox` and `praxis_claim_handoff` surface compact `pending_directed_relays` hints targeted directly to your workspace. Call `praxis_read_relay(ids=...)` ONLY for explicit relevant IDs (never sweep the full 30-day feed), then update receipts via `praxis_mark_relay(ids=..., status='accepted'|'skipped'|'replied', linked_handoff_id=...)`.\n"
        "- One-Way `@gemini` Upward Requests: Call `praxis_post_relay(workspace=..., to='@gemini', kind='QUESTION', area=..., summary=..., what_and_why=...)` for external research, cross-repo questions, or seam decisions.\n"
        "- API Code Review First (`praxis_cloud_review`): Always run `praxis_cloud_review(workspace=..., base_ref=..., release_closeout=...)` FIRST before local sentinel fan-out (zero IDE pool cost; fall back to `praxis_review_bundle` + sentinels only on `UNCONFIGURED` or `BUDGET_LOW`)."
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
    """Build/refresh SHA-256 Polyglot index and return byte-capped (<18 KB) map + directory summary & symbol spans."""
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
    """Search indexed functions, classes, headings, JSON/YAML keys & docstrings across workspace with Lstart-Lend hints."""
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
) -> str:
    """Return Polyglot structural outline (Lstart-Lend spans, line counts, >100L flags & 1-liners) for one file."""
    res = polyglot_file_outline(
        file_subpath=file_subpath,
        workspace=workspace,
        include_callers=include_callers,
    )
    return _compact_json(res)


@praxis_mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def praxis_handoff_inbox(
    workspace: str = "",
    status_filter: str = "ALL",
    include_superseded: bool = True,
    limit: int = 25,
    conversation_id: str = "",
) -> str:
    """List repo-prefixed Gemini handoffs (`<repo-slug>-NN`) across STAGED/IN_WORK/SUPERSEDED, prioritizing active workspace."""
    res = list_handoff_tickets(
        cfg.AGY_BG_DIR,
        workspace=workspace,
        status_filter=status_filter,
        include_superseded=include_superseded,
        limit=limit,
    )
    res["pending_directed_relays"] = get_pending_directed_relays(
        workspace=workspace,
        conversation_id=conversation_id,
    )
    return _compact_json(_attach_praxis_hints(res))


@praxis_mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def praxis_claim_handoff(
    handoff_id: str = "",
    workspace: str = "",
    conversation_id: str = "",
    force: bool = False,
) -> str:
    """Claim a STAGED `<repo-slug>-NN` handoff -> IN_WORK in IDE (`handoff_id` or `workspace` auto-pick; returns `AMBIGUOUS_MULTIPLE_STAGED` if 2+ staged)."""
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
    eff_ws = workspace or (str(ticket.get("workspace_path") or "") if res.get("ok") else "")
    if eff_ws or conversation_id:
        warnings = build_claim_warnings(eff_ws, conversation_id, brain_dir=cfg.AGY_BRAIN_DIR)
        res.update(warnings)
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
) -> str:
    """Update handoff ticket state (COMPLETED, IN_WORK, STAGED to release, or SUPERSEDED) and return Wave receipt."""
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
        force=force,
    )
    if not updated:
        return _compact_json({"ok": False, "error": f"Could not update handoff '{handoff_id}' to '{status}'."})
    out: dict[str, Any] = {"ok": True, "ticket": updated}
    if st_clean == "COMPLETED":
        receipt = build_wave_complete_receipt(str(updated.get("handoff_id") or handoff_id), updated, conversation_id=conversation_id)
        out["wave_receipt"] = receipt
        out["receipt_text"] = receipt["summary"]
    return _compact_json(out)


@praxis_mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def praxis_read_relay(
    ids: list[str] | str,
    workspace: str = "",
    conversation_id: str = "",
) -> str:
    """Read explicit directed relay message IDs (`rly-NNNN`) for this workspace; full-feed scans are forbidden."""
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
    """Update this workspace's receipt status ('read'|'accepted'|'skipped'|'replied') on explicit relay IDs."""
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
    """Post a one-way `@gemini` upward QUESTION (research/cross-repo/quota stop) or relay note from IDE."""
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
    """Write bounded review_diff.patch (0600) to scratch/temp and return <18 KB diff stats, Polyglot symbol impacts & modularity flags."""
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
    """API Code Review: single-shot Gemini API diff + symbol review on the Gemini API Budget (zero IDE pool cost); returns a <4 KB verdict or UNCONFIGURED."""
    return run_cloud_review(
        workspace=workspace,
        base_ref=base_ref,
        release_closeout=release_closeout,
        include_untracked=include_untracked,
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
