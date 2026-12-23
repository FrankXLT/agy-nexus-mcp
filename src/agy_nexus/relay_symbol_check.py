#!/usr/bin/env python3
"""agy_nexus.relay_symbol_check — Safe Repo Root Resolution & AST Symbol Reference Freshness."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import agy_nexus.ast_slicer as ast_slicer
import agy_nexus.config as cfg
from agy_nexus.handoff_queue_store import _strip_ws_uri
import agy_nexus.lane_guard as lane_guard


def _pick_existing_repo_dir(proj: dict[str, Any] | None) -> Path | None:
    """Return the first non-archived existing workspace directory for a resolved project."""
    if not proj or proj.get("archived") or proj.get("is_archived"):
        return None
    for wp in proj.get("workspace_paths") or ():
        if wp and not lane_guard.is_archived_workspace_path(wp):
            cand = Path(wp)
            if cand.is_dir():
                return cand.resolve()
    return None


def resolve_repo_root(
    repo_commit: str = "",
    *,
    workspace: str = "",
    config_dir: Path | None = None,
    cache: dict[tuple[str, str], Path | None] | None = None,
) -> Path | None:
    """Resolve repo root safely from repo_commit (<slug>@<sha>) or explicit workspace via registry/pillar roots."""
    repo_slug = repo_commit.split("@", 1)[0].strip() if "@" in (repo_commit or "") else ""
    ws_raw = _strip_ws_uri(workspace)
    key = (repo_slug.lower(), ws_raw)
    if cache is not None and key in cache:
        return cache[key]

    found: Path | None = None
    if ws_raw and not lane_guard.is_archived_workspace_path(ws_raw):
        ws_proj = lane_guard.resolve_project_identity(ws_raw, config_dir=config_dir, require_existing_dir=True)
        aliases = (
            {str(ws_proj.get("slug") or "").lower(), *(str(a).lower() for a in (ws_proj.get("aliases") or ()))}
            if ws_proj
            else set()
        )
        try:
            cand = Path(ws_raw).expanduser().resolve()
            allowed = [*cfg.get_workspace_pillar_roots(), (cfg.AGY_DATA_DIR / "worktrees").resolve()]
            umbrellas = cfg.get_umbrella_roots() | {Path("/").resolve(), Path.home().resolve()}
            if cand.is_dir() and cand not in umbrellas and any(cand != r and cand.is_relative_to(r) for r in allowed):
                if not repo_slug or repo_slug.lower() in ({cand.name.lower(), cand.parent.name.lower()} | aliases):
                    found = cand
        except OSError:
            pass
        if found is None and ws_proj and (not repo_slug or repo_slug.lower() in aliases):
            found = _pick_existing_repo_dir(ws_proj)

    if found is None and repo_slug:
        proj = lane_guard.resolve_project_identity(repo_slug, config_dir=config_dir, require_existing_dir=True)
        found = _pick_existing_repo_dir(proj)

    if cache is not None:
        cache[key] = found
    return found


def extract_ref_file_and_symbol(ref: dict[str, Any]) -> tuple[str, str, str]:
    """Extract (file_subpath, symbol_name, expected_hash) from a relay reference dict."""
    raw_ps = str(ref.get("path_span") or ref.get("path") or "").strip()
    sym = str(ref.get("symbol") or "").strip()
    file_subpath = raw_ps.split("#", 1)[0].strip() if raw_ps else ""
    if not file_subpath and sym:
        file_subpath, sym = ast_slicer.parse_symbol_selector(sym, "")
    exp_hash = str(ref.get("body_ast_hash") or ref.get("ast_hash") or ref.get("symbol_hash") or "").strip().lower()
    return file_subpath, sym, exp_hash


def enrich_post_references(
    refs: list[dict[str, str]],
    *,
    config_dir: Path | None,
    workspace: str = "",
) -> None:
    """Compute body_ast_hash (and #Lstart-Lend span if missing) for symbol references on post."""
    repo_cache: dict[tuple[str, str], Path | None] = {}
    for ref in refs:
        file_subpath, sym, exp_hash = extract_ref_file_and_symbol(ref)
        need_hash = not exp_hash
        need_span = "#" not in str(ref.get("path_span") or "").strip()
        if not sym or not file_subpath or (not need_hash and not need_span):
            continue
        ws_root = resolve_repo_root(
            str(ref.get("repo_commit") or ""), workspace=workspace, config_dir=config_dir, cache=repo_cache,
        )
        if ws_root is None:
            continue
        res = ast_slicer.verify_symbol_reference(ws_root, file_subpath, sym, "")
        curr_hash = str(res.get("current_hash") or "").strip().lower()
        if need_hash and curr_hash:
            ref["body_ast_hash"] = curr_hash
        st = int(res.get("start_line") or 0)
        if need_span and st > 0:
            en = max(st, int(res.get("end_line") or st))
            ref["path_span"] = f"{file_subpath}#L{st}-L{en}"


def evaluate_references(
    raw_refs: Any,
    *,
    config_dir: Path | None,
    workspace: str = "",
    repo_cache: dict[tuple[str, str], Path | None] | None = None,
    verify_cache: dict[tuple[str, str, str, str], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Return copied references with live symbol staleness evaluated for symbol+body_ast_hash entries."""
    if not isinstance(raw_refs, list):
        return []
    r_cache = repo_cache if repo_cache is not None else {}
    v_cache = verify_cache if verify_cache is not None else {}
    out: list[dict[str, Any]] = []
    for item in raw_refs:
        if not isinstance(item, dict):
            continue
        ref = dict(item)
        file_subpath, sym, exp_hash = extract_ref_file_and_symbol(ref)
        if sym and exp_hash:
            ws_root = resolve_repo_root(
                str(ref.get("repo_commit") or ""), workspace=workspace, config_dir=config_dir, cache=r_cache,
            )
            if ws_root is None or not file_subpath:
                status = "UNVERIFIED"
            else:
                vkey = (str(ws_root), file_subpath, sym, exp_hash)
                if vkey not in v_cache:
                    v_cache[vkey] = ast_slicer.verify_symbol_reference(ws_root, file_subpath, sym, exp_hash)
                status = str(v_cache[vkey].get("status") or "UNVERIFIED")
            is_stale = status in ("STALE SYMBOL", "SYMBOL_MISSING")
            ref["symbol_status"] = status
            ref["symbol_stale"] = is_stale
            ref["stale_label"] = "[STALE SYMBOL]" if is_stale else ""
        out.append(ref)
    return out
