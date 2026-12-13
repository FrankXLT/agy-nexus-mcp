#!/usr/bin/env python3
"""agy_nexus.git_web_routes — Authenticated Git Topology, Attribution, Status & Diff HTTP Routes."""
from __future__ import annotations

from datetime import datetime, timezone
import functools
import json
import logging
import urllib.parse
from typing import Any

_LOG = logging.getLogger(__name__)

import anyio

from agy_nexus.fleet_index import get_warm_ledger_snapshot
from agy_nexus.git_attribution import attribute_commits_three_tier, build_branch_session_rollups
from agy_nexus.git_diff import get_git_diff_payload, get_git_status_tree
from agy_nexus.git_topology import (
    compute_registered_git_rollup,
    discover_registered_repos,
    get_repo_topology_cached,
    resolve_safe_git_repo,
    scrub_home_paths,
)
from agy_nexus.hygiene import scrub_nxl_tokens
from agy_nexus.passkey_store import merge_vary_headers
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.web_auth_routes import authorize_web_request, reject_if_cookie_csrf
from agy_nexus.web_boot import maybe_compress_body

_GIT_API_PREFIX = "/web/api/git/"
_AUTH_REQUIRED_MSG = "Authentication required."
_ROLLOVER_SEAM_STEPS = 700
_TRUTHY = frozenset({"1", "true", "yes", "on"})


def _qs_val(qs_map: dict[str, list[str]], key: str, default: str = "") -> str:
    return (qs_map.get(key, [default])[0] or default).strip()


def _qs_bool(qs_map: dict[str, list[str]], key: str, default: bool = True) -> bool:
    raw = _qs_val(qs_map, key).lower()
    return default if not raw else (raw in _TRUTHY)


def _qs_int(qs_map: dict[str, list[str]], key: str, default: int, lo: int, hi: int) -> int:
    raw = _qs_val(qs_map, key)
    if not raw:
        return default
    try:
        return max(lo, min(int(raw), hi))
    except ValueError as exc:
        raise ValueError(f"Invalid integer parameter '{key}'") from exc


async def _send_raw(
    send: Any, status: int, headers: list[tuple[bytes, bytes]], body_b: bytes = b"", method: str = "GET",
) -> None:
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_b})


async def _send_json_resp(
    send: Any,
    status: int,
    payload: dict[str, Any],
    extra_headers: list[tuple[bytes, bytes]] | None = None,
    req_headers: list[tuple[bytes, bytes]] | None = None,
    method: str = "GET",
) -> None:
    """Scrub nxl_ tokens, optionally compress JSON, and send ASGI response."""
    clean = scrub_nxl_tokens(payload)
    body_b = json.dumps(clean).encode("utf-8")
    ctype = b"application/json"
    body_out, comp_hdrs = maybe_compress_body(body_b, ctype, req_headers or [])
    hdrs = merge_vary_headers([
        (b"content-type", ctype),
        (b"content-length", str(len(body_out)).encode("ascii")),
        (b"cache-control", b"no-store, no-cache, private"),
        (b"x-content-type-options", b"nosniff"),
        *comp_hdrs,
        *(extra_headers or ()),
    ])
    await _send_raw(send, status, hdrs, body_out, method)


def _resolve_target_repo(repo_spec: str, project_id: str) -> tuple[Any, dict[str, Any]]:
    """Resolve explicit repo/project_id or default to the first registered repository."""
    spec = (repo_spec or "").strip() or (project_id or "").strip()
    if not spec:
        repos = discover_registered_repos(include_summaries=False)
        if not repos:
            raise FileNotFoundError("No registered git repositories found.")
        spec = str(repos[0].get("repo_id") or repos[0].get("project_id") or repos[0].get("slug") or "")
        if not spec:
            raise FileNotFoundError("No registered git repositories found.")
    return resolve_safe_git_repo(spec)


def _parse_session_ts(s: dict[str, Any]) -> float:
    try:
        ts = float(s.get("last_updated_ts") or 0.0)
    except (TypeError, ValueError):
        ts = 0.0
    if ts > 0.0:
        return ts
    raw = str(s.get("last_updated") or "").strip()
    if not raw:
        return 0.0
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def _count_active_sessions_by_repo() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    import agy_nexus.config as cfg
    from agy_nexus.git_topology import scrub_home_paths
    from agy_nexus.handoff_queue import list_handoff_tickets
    from agy_nexus.retirement import is_session_retired
    from agy_nexus.sessions import load_active_job_cids, normalize_session_run_state
    ctx = get_warm_ledger_snapshot(refresh_if_empty=True)
    active_job_cids = load_active_job_cids(cfg.AGY_BG_DIR)
    by_key: dict[str, set[str]] = {}; by_path: dict[str, set[str]] = {}
    tree = ctx.get("tree_bundle") or {}
    for p in (tree.get("projects") or ()):
        if not isinstance(p, dict): continue
        pid, slug = str(p.get("project_id") or "").strip(), str(p.get("slug") or "").strip().lower()
        wlist = [scrub_home_paths(str(w or "")).rstrip("/").lower() for w in (*(p.get("workspaces") or ()), p.get("workspace_path") or "") if w]
        for s in (p.get("sessions") or ()):
            if not isinstance(s, dict): continue
            cid = str(s.get("conversation_id") or "").strip()
            if not cid: continue
            raw_st = str(s.get("status") or "").strip().upper()
            if bool(s.get("is_retired")) or raw_st == "RETIRED" or is_session_retired(cid, cfg.AGY_BRAIN_DIR):
                continue
            if raw_st == "CASCADE_RUN_STATUS_RUNNING":
                raw_st = "RUNNING"
            elif raw_st.startswith("CASCADE_RUN_STATUS_"):
                raw_st = raw_st.removeprefix("CASCADE_RUN_STATUS_") or "IDLE"
            elif not raw_st and (s.get("is_running") or s.get("not_fully_idle")):
                raw_st = "RUNNING"
            has_job = bool(s.get("has_active_job")) or (cid in active_job_cids)
            _, is_run = normalize_session_run_state(
                raw_st or "IDLE", is_retired=False, last_ts=_parse_session_ts(s), has_active_job=has_job,
            )
            if is_run or has_job or raw_st == "IN_WORK":
                if pid: by_key.setdefault(pid, set()).add(cid)
                if slug: by_key.setdefault(slug, set()).add(cid)
                sw = [scrub_home_paths(str(s["workspace_path"])).rstrip("/").lower()] if s.get("workspace_path") else wlist
                for wp in sw: by_path.setdefault(wp, set()).add(cid)
    inbox = list_handoff_tickets(cfg.AGY_BG_DIR, status_filter="IN_WORK", include_superseded=False, auto_reconcile=False, limit=200)
    for t in (inbox.get("tickets") or ()):
        if not isinstance(t, dict) or str(t.get("status") or "").upper() != "IN_WORK": continue
        cid = str(t.get("claimed_by_conversation_id") or "").strip()
        if not cid or is_session_retired(cid, cfg.AGY_BRAIN_DIR): continue
        for k in (str(t.get("project_id") or "").strip(), str(t.get("repo_slug") or "").strip().lower()):
            if k: by_key.setdefault(k, set()).add(cid)
        if wp := scrub_home_paths(str(t.get("claimed_workspace_path") or t.get("workspace_path") or "")).rstrip("/").lower():
            by_path.setdefault(wp, set()).add(cid)
    return by_key, by_path


def _load_repos_sync(project_id: str) -> dict[str, Any]:
    repos = discover_registered_repos(include_summaries=True)
    if pid := project_id.strip():
        repos = [
            r for r in repos
            if pid in (str(r.get("project_id") or ""), str(r.get("repo_id") or ""), str(r.get("slug") or ""))
        ]
    try:
        key_sets, path_sets = _count_active_sessions_by_repo()
        for r in repos:
            summary = r.get("summary")
            if not isinstance(summary, dict): continue
            dp = str(r.get("display_path") or "").rstrip("/").lower()
            sids = path_sets.get(dp, set()) | key_sets.get(str(r.get("project_id") or ""), set()) | key_sets.get(str(r.get("slug") or "").lower(), set())
            summary["active_sessions_count"] = max(int(summary.get("active_sessions_count") or 0), len(sids))
    except Exception as exc:
        _LOG.warning("Failed to enrich active_sessions_count for git repos: %s", exc)
    if not pid:
        import agy_nexus.config as cfg
        rollup = compute_registered_git_rollup(repos, bg_dir=cfg.AGY_BG_DIR, write_cache=True)
        return {"ok": True, "demo": False, "repos": repos, "git_rollup": rollup}
    return {"ok": True, "demo": False, "repos": repos}


def _load_topology_sync(
    repo_spec: str, project_id: str, base: str, worktree: str, include_remotes: bool, limit: int,
) -> dict[str, Any]:
    repo_root, repo_meta = _resolve_target_repo(repo_spec, project_id)
    topo = get_repo_topology_cached(
        repo_root, base_branch=base, include_remotes=include_remotes, limit=limit,
        worktree_id=worktree, repo_meta=repo_meta,
    )
    enriched = attribute_commits_three_tier(topo, repo_root, ledger_ctx=get_warm_ledger_snapshot())
    return {"ok": True, "demo": False, **enriched}


def _load_branches_sync(
    repo_spec: str, project_id: str, base: str, worktree: str, include_remotes: bool, limit: int,
) -> dict[str, Any]:
    repo_root, repo_meta = _resolve_target_repo(repo_spec, project_id)
    topo = get_repo_topology_cached(
        repo_root, base_branch=base, include_remotes=include_remotes, limit=limit,
        worktree_id=worktree, repo_meta=repo_meta,
    )
    rollups = build_branch_session_rollups(topo, repo_root, ledger_ctx=get_warm_ledger_snapshot())
    return {
        "ok": True,
        "demo": False,
        "repo_id": repo_meta.get("repo_id", ""),
        "base_branch": rollups.get("base_branch", ""),
        "rollover_seam_steps": _ROLLOVER_SEAM_STEPS,
        **rollups,
    }


def _load_status_sync(repo_spec: str, project_id: str, worktree: str, limit: int) -> dict[str, Any]:
    repo_root, repo_meta = _resolve_target_repo(repo_spec, project_id)
    status_res = get_git_status_tree(repo_root, worktree_id=worktree, limit=limit)
    return {"ok": True, "demo": False, "repo_id": repo_meta.get("repo_id", ""), "repo": repo_meta, **status_res}


def _load_diff_sync(
    repo_spec: str, project_id: str, worktree: str, scope_name: str, path: str,
    commit: str, base: str, offset_lines: int, max_lines: int, max_bytes: int,
) -> dict[str, Any]:
    repo_root, repo_meta = _resolve_target_repo(repo_spec, project_id)
    diff_res = get_git_diff_payload(
        repo_root, scope=scope_name, path=path, commit=commit, base=base, worktree_id=worktree,
        offset_lines=offset_lines, max_lines=max_lines, max_bytes=max_bytes,
    )
    is_binary = any(bool(f.get("is_binary")) for f in (diff_res.get("files") or ()))
    return {
        "ok": True,
        "demo": False,
        "repo_id": repo_meta.get("repo_id", ""),
        "repo": repo_meta,
        **diff_res,
        "is_binary": is_binary,
    }


def _dispatch_sync_endpoint(subpath: str, qs_map: dict[str, list[str]]) -> tuple[int, dict[str, Any]] | None:
    """Validate query args and run the matching git endpoint synchronously."""
    repo, project_id = _qs_val(qs_map, "repo"), _qs_val(qs_map, "project_id")
    if subpath == "repos":
        return 200, _load_repos_sync(project_id)
    if subpath in ("topology", "branches"):
        base, worktree = _qs_val(qs_map, "base"), _qs_val(qs_map, "worktree")
        inc_rem = _qs_bool(qs_map, "include_remotes", True)
        limit = _qs_int(qs_map, "limit", 60, 1, 120)
        fn = _load_topology_sync if subpath == "topology" else _load_branches_sync
        return 200, fn(repo, project_id, base, worktree, inc_rem, limit)
    if subpath == "status":
        worktree = _qs_val(qs_map, "worktree")
        limit = _qs_int(qs_map, "limit", 500, 1, 2000)
        return 200, _load_status_sync(repo, project_id, worktree, limit)
    if subpath == "diff":
        return 200, _load_diff_sync(
            repo, project_id, _qs_val(qs_map, "worktree"),
            _qs_val(qs_map, "scope", "unstaged"), _qs_val(qs_map, "path"),
            _qs_val(qs_map, "commit"), _qs_val(qs_map, "base"),
            _qs_int(qs_map, "offset_lines", 0, 0, 1_000_000),
            _qs_int(qs_map, "max_lines", 300, 20, 800),
            _qs_int(qs_map, "max_bytes", 32768, 1024, 65536),
        )
    return None


async def handle_git_web_request(
    git_path: str,
    scope: dict[str, Any] | None,
    headers: list[tuple[bytes, bytes]],
    method: str,
    receive: Any,
    send: Any,
    raw_qs: str = "",
) -> bool:
    """Dispatch authenticated /web/api/git/* read-only endpoints."""
    if not git_path.startswith(_GIT_API_PREFIX):
        return False
    auth = authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope)
    if auth is None:
        await _send_json_resp(
            send, 401, {"ok": False, "locked": True, "error": _AUTH_REQUIRED_MSG},
            req_headers=headers, method=method,
        )
        return True
    if await reject_if_cookie_csrf(send, auth, method, headers, scope):
        return True
    if method not in ("GET", "HEAD"):
        await _send_json_resp(
            send, 405, {"ok": False, "error": "Method not allowed. Use GET or HEAD."},
            [(b"allow", b"GET, HEAD")], req_headers=headers, method=method,
        )
        return True
    subpath = git_path[len(_GIT_API_PREFIX):].rstrip("/")
    qs_map = urllib.parse.parse_qs(raw_qs or "", keep_blank_values=False)
    try:
        res = await anyio.to_thread.run_sync(functools.partial(_dispatch_sync_endpoint, subpath, qs_map))
    except FileNotFoundError as exc:
        await _send_json_resp(send, 404, {"ok": False, "error": scrub_home_paths(str(exc))}, req_headers=headers, method=method)
        return True
    except (ValueError, PermissionError, OSError) as exc:
        await _send_json_resp(send, 400, {"ok": False, "error": scrub_home_paths(str(exc))}, req_headers=headers, method=method)
        return True
    if res is None:
        await _send_json_resp(send, 404, {"ok": False, "error": "Unknown Git API endpoint."}, req_headers=headers, method=method)
        return True
    status, payload = res
    await _send_json_resp(send, status, payload, req_headers=headers, method=method)
    return True
