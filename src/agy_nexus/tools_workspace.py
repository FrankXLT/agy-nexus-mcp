#!/usr/bin/env python3
"""agy_nexus.tools_workspace — Read-Only Workspace Explorer & Git Diff/Drift Tools."""
from __future__ import annotations
import os
from pathlib import Path
import re
import subprocess
from typing import Any
from agy_nexus.config import (
    AGY_BRAIN_DIR,
    AGY_DATA_DIR,
    AGY_GITLAB_DIR,
    AGY_PROJECTS_DIR,
    AGY_WORKSPACE_DIR,
    LOCKED_RESPONSE,
    READONLY_ANNOTATIONS,
    REPLY_PROMPT_GUIDANCE,
    SESSION_STATE,
    _compact_json,
    _save_session_state,
    get_antigravity_config_repo,
    get_umbrella_roots,
    get_workspace_pillar_roots,
    is_unlocked,
    mcp,
    pin_session_context,
)
from agy_nexus.hygiene import MAX_DIFF_CHARS, MAX_FILE_CHARS, MAX_TOTAL_FILE_CHARS, compact_payload_to_wire_budget, resolve_source_repo_root, slice_git_diff
from agy_nexus.routing import _resolve_session_identifier, _session_matches_workspace
from agy_nexus.search import _get_configured_mcp_servers, _search_workspaces_and_history
from agy_nexus.session_leases import (
    authorize_scoped_session_access,
    is_lease_token,
    lease_error_json,
    resolve_conv_project_and_workspace,
    resolve_session_identifier_readonly,
)
from agy_nexus.sessions import _get_selected_session_quick_status
from agy_nexus.workflows import inspect_multi_repo_drift
from agy_nexus.workspace import _host_git_inspect, _resolve_and_read_files, _resolve_workspace_str

_FORBIDDEN_VIRTUAL_URI_RE = re.compile(
    r"^(?:telemetry|polyglot|praxis|skill|agent|rule|global|workspace):",
    flags=re.IGNORECASE,
)


def _authorize_workspace_lease(
    spoken_passphrase: str, session_identifier: str, workspace_input: str = "",
) -> tuple[str | None, str, Path, list[str]]:
    """Validate an nxl_ lease for a single session and return (err_json, conv_id, ws_path, extra_uris)."""
    raw_sid = session_identifier.strip()
    if not raw_sid or raw_sid.upper() in ("ALL", "*", "ALL_SESSIONS") or "," in raw_sid or ";" in raw_sid:
        return lease_error_json("LEASE_SCOPE_MISMATCH", "Scoped lease requires an explicit single session_identifier (not empty or ALL)."), "", Path(""), []
    raw_ws = workspace_input.strip()
    if raw_ws.upper() in ("ALL", "*", "ALL_REPOS") or "," in raw_ws or ";" in raw_ws:
        return lease_error_json("LEASE_SCOPE_MISMATCH", "Scoped lease forbids cross-repo or multi-workspace queries."), "", Path(""), []
    conv_id = resolve_session_identifier_readonly(raw_sid)
    if not conv_id:
        return lease_error_json("LEASE_SCOPE_MISMATCH", f"Could not resolve session_identifier {raw_sid!r} for scoped lease."), "", Path(""), []
    ws_hint = _resolve_workspace_str(raw_ws) if raw_ws else ""
    if raw_ws and not ws_hint:
        return lease_error_json("LEASE_SCOPE_MISMATCH", f"Workspace hint {raw_ws!r} is invalid or an umbrella root."), "", Path(""), []
    ok_lease, err_json, _lease = authorize_scoped_session_access(spoken_passphrase, conv_id=conv_id, workspace_hint=ws_hint, touch=False)
    if not ok_lease:
        return err_json or lease_error_json("LEASE_DENIED", "Lease denied."), "", Path(""), []
    _, conv_ws, conv_uris = resolve_conv_project_and_workspace(conv_id, ws_hint)
    ws_str = ws_hint or conv_ws
    ws_path = Path(ws_str) if ws_str else Path("")
    umbrella_roots = get_umbrella_roots()
    if not ws_str or not ws_path.is_dir() or ws_path.resolve() in umbrella_roots:
        return lease_error_json("LEASE_SCOPE_MISMATCH", f"Scoped lease requires a valid non-umbrella workspace directory (got {ws_str!r})."), "", Path(""), []
    clean_uris = [u for u in conv_uris if u and Path(u).resolve() not in umbrella_roots]
    return None, conv_id, ws_path, clean_uris


def _strip_repo_prefix(cleaned: str, allowed_names: set[str]) -> tuple[str | None, str]:
    """Strip optional [repo] prefix and validate against allowed_names."""
    m_pfx = re.match(r"^\[([^\]]+)\]\s*(.*)", cleaned)
    if not m_pfx:
        return None, cleaned
    pfx_name = m_pfx.group(1).strip().split(" ")[0].lower()
    if pfx_name not in allowed_names:
        return lease_error_json("LEASE_SCOPE_MISMATCH", f"Cross-repo prefix [{m_pfx.group(1)}] is not allowed under scoped lease."), ""
    return None, m_pfx.group(2).strip()


def validate_scoped_subpaths(raw_sub: str, conv_id: str, ws: Path, extra_uris: list[str]) -> str | None:
    """Reject cross-repo prefixes, traversal, forbidden virtual URIs, or out-of-scope paths under an nxl_ lease."""
    if not raw_sub:
        return None
    umbrella_roots = get_umbrella_roots()
    allowed_roots: list[Path] = [AGY_BRAIN_DIR.resolve() / conv_id]
    for cand_ws in (ws, *(Path(u) for u in extra_uris if u)):
        if str(cand_ws) and str(cand_ws) != ".":
            res_cand = cand_ws.resolve()
            if res_cand not in umbrella_roots and res_cand not in allowed_roots:
                allowed_roots.append(res_cand)
    allowed_names = {r.name.lower() for r in allowed_roots if r.name}
    if conv_id:
        allowed_names.add(conv_id.lower())
    for raw_item in [p.strip() for p in re.split(r"[,;\n]+", raw_sub) if p.strip()]:
        cleaned = re.sub(r"^file://", "", raw_item, flags=re.IGNORECASE).strip()
        if _FORBIDDEN_VIRTUAL_URI_RE.match(cleaned):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Virtual URI {raw_item!r} is not allowed under scoped lease.")
        err, cleaned = _strip_repo_prefix(cleaned, allowed_names)
        if err is not None:
            return err
        if _FORBIDDEN_VIRTUAL_URI_RE.match(cleaned):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Virtual URI {raw_item!r} is not allowed under scoped lease.")
        cleaned = re.sub(r"^(?:outline|symbol|file|workflow):", "", cleaned, flags=re.IGNORECASE).strip()
        if _FORBIDDEN_VIRTUAL_URI_RE.match(cleaned):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Virtual URI {raw_item!r} is not allowed under scoped lease.")
        err, cleaned = _strip_repo_prefix(cleaned, allowed_names)
        if err is not None:
            return err
        if _FORBIDDEN_VIRTUAL_URI_RE.match(cleaned):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Virtual URI {raw_item!r} is not allowed under scoped lease.")
        if m_tr := re.match(r"^transcript:(.*)$", cleaned, flags=re.IGNORECASE):
            t_spec = re.sub(r"#L\d+(?:-L?\d+)?$|:\d+(?:-\d+)?$", "", m_tr.group(1).strip())
            t_head = t_spec.split(":", 1)[0].split("/", 1)[0].strip().lower()
            if t_head not in {"latest", "last", "full", "turn", "step", "recent"} and (not conv_id or t_head != conv_id.lower()):
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Cross-session transcript URI {raw_item!r} is not allowed under scoped lease.")
        if m_br := re.match(r"^brain:(.*)$", cleaned, flags=re.IGNORECASE):
            b_rest = re.sub(r"#L\d+(?:-L?\d+)?$|:\d+(?:-\d+)?$", "", m_br.group(1).strip()).lstrip("/")
            b_parts = [p for p in re.split(r"[/\\]", b_rest) if p]
            if not b_parts or ".." in b_parts:
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Invalid brain URI {raw_item!r} under scoped lease.")
            if ":" in b_rest:
                if not conv_id or b_rest.split(":", 1)[0].strip().lower() != conv_id.lower():
                    return lease_error_json("LEASE_SCOPE_MISMATCH", f"Cross-session brain URI {raw_item!r} is not allowed under scoped lease.")
            else:
                seg0 = b_parts[0]
                if seg0.lower() != conv_id.lower() and (
                    (AGY_BRAIN_DIR / seg0).is_dir()
                    or re.fullmatch(r"[0-9a-f]{6,}|[0-9a-f-]{20,}|(?:sess|conv)[-_].+", seg0, flags=re.IGNORECASE)
                    or (len(b_parts) >= 2 and seg0 not in {"scratch", "browser", ".system_generated"} and not (AGY_BRAIN_DIR / conv_id / seg0).exists())
                ):
                    return lease_error_json("LEASE_SCOPE_MISMATCH", f"Cross-session brain URI {raw_item!r} is not allowed under scoped lease.")
        no_line = re.sub(r"#L\d+(?:-L?\d+)?$|:\d+(?:-\d+)?$", "", cleaned)
        if ".." in re.split(r"[/\\]", no_line):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Path traversal '..' in {raw_item!r} is not allowed under scoped lease.")
        if no_line.startswith("/"):
            cand_p = Path(os.path.normpath(no_line)).resolve()
            if not any(cand_p == r or cand_p.is_relative_to(r) for r in allowed_roots):
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Absolute path {no_line!r} is outside the leased session workspace.")
    return None


_validate_scoped_subpaths = validate_scoped_subpaths


def _resolve_pinned_context(session_identifier: str = "", workspace: str = "", tool_name: str = "ask_workspace_readonly") -> tuple[str, Path, list[str]]:
    """Resolve isolated (conv_id, ws_path, extra_uris) for a tool call without clobbering global default pointers."""
    conv_id = SESSION_STATE.get("selected_session", "")
    extra_uris = list(SESSION_STATE.get("selected_workspace_uris") or [])
    ws_str = ""
    is_pinned_call = bool(session_identifier.strip() or workspace.strip())
    if session_identifier.strip():
        resolved_cid = _resolve_session_identifier(session_identifier.strip())
        if resolved_cid:
            conv_id = resolved_cid
            slot = (SESSION_STATE.get("active_contexts") or {}).get(conv_id, {})
            ws_str = str(slot.get("workspace") or SESSION_STATE["session_workspace_map"].get(conv_id) or "")
            extra_uris = list(slot.get("workspace_uris") or SESSION_STATE["session_workspace_uris_map"].get(conv_id) or [])
    if workspace.strip():
        ws_str = _resolve_workspace_str(workspace.strip())
    if not ws_str:
        ws_str = SESSION_STATE.get("selected_workspace") or str(AGY_PROJECTS_DIR if AGY_PROJECTS_DIR.is_dir() else AGY_GITLAB_DIR)
    ws = Path(ws_str)
    if not ws.is_dir() and not (AGY_DATA_DIR / "worktrees" / ws.name).is_dir():
        ws = AGY_PROJECTS_DIR if AGY_PROJECTS_DIR.is_dir() else AGY_GITLAB_DIR
    if workspace.strip() and not session_identifier.strip() and conv_id:
        if not _session_matches_workspace(conv_id, ws):
            conv_id = ""
            extra_uris = []
    if is_pinned_call:
        SESSION_STATE["pinned_calls"] = int(SESSION_STATE.get("pinned_calls") or 0) + 1
        if conv_id:
            pin_session_context(conv_id, workspace=str(ws), workspace_uris=extra_uris, mode="PINNED (READ-ONLY)", last_tool=tool_name, set_default=not bool(SESSION_STATE.get("selected_session")))
        else:
            _save_session_state()
    elif conv_id:
        pin_session_context(conv_id, workspace=str(ws), workspace_uris=extra_uris, last_tool=tool_name, set_default=False)
    return conv_id, ws, extra_uris


def _derive_auto_subpath(raw_sub: str, search_bundle: dict[str, Any]) -> str:
    if raw_sub:
        return raw_sub
    if search_bundle.get("code_search_matches"):
        auto_specs: list[str] = []
        seen_files: set[str] = set()
        for m_str in search_bundle["code_search_matches"]:
            m_hit = re.match(r"^(\[[^\]]+\]\s*([^:]+)):(\d+):", str(m_str))
            if m_hit and m_hit.group(1).strip() not in seen_files:
                file_key = m_hit.group(1).strip()
                seen_files.add(file_key)
                auto_specs.append(f"{file_key}:{m_hit.group(3)}")
                if len(auto_specs) >= 4:
                    break
        if auto_specs:
            return ",".join(auto_specs)
    if search_bundle.get("polyglot_symbol_matches"):
        return ",".join(m["slice_hint"] for m in search_bundle["polyglot_symbol_matches"][:3] if m.get("slice_hint"))
    return raw_sub


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def ask_workspace_readonly(
    question: str, search_query: str = "", file_subpath: str = "", start_line: int = 0,
    end_line: int = 0, session_identifier: str = "", workspace: str = "", spoken_passphrase: str = "",
    symbol: str = "",
) -> Any:
    """Read CSV files/URIs (file:10-90, symbol:file#sym / symbol= AST slice, outline:file, polyglot:map|search:<q>, workflow:baseline, transcript:latest, brain:*, telemetry:stats, image:#01@top, skill|agent|rule:<name>), grep/FTS5."""
    lease_mode = is_lease_token(spoken_passphrase)
    if lease_mode:
        err_json, conv_id, ws, extra_uris = _authorize_workspace_lease(spoken_passphrase, session_identifier, workspace)
        if err_json is not None:
            return err_json
    elif not is_unlocked(spoken_passphrase):
        return LOCKED_RESPONSE

    raw_sub = file_subpath.strip()
    sym_arg = symbol.strip()
    if lease_mode:
        sub_err = validate_scoped_subpaths(raw_sub, conv_id, ws, extra_uris)
        if sub_err is not None:
            return sub_err
    if re.match(r"^(?:image|visual):", raw_sub, flags=re.IGNORECASE):
        from agy_nexus.tools_media import inspect_visual_artifacts
        spec = re.sub(r"^(?:image|visual):", "", raw_sub, flags=re.IGNORECASE).strip()
        spec, reg = [p.strip() for p in spec.rsplit("@", 1)] if "@" in spec else (spec, "full")
        return inspect_visual_artifacts(targets=spec, session_identifier=session_identifier, region=reg or "full", workspace=workspace, spoken_passphrase=spoken_passphrase)
    if not lease_mode:
        conv_id, ws, extra_uris = _resolve_pinned_context(session_identifier, workspace, tool_name="ask_workspace_readonly")

    effective_query = search_query.strip()
    if not effective_query and not raw_sub and not sym_arg and question.strip():
        words = [w for w in re.findall(r"[A-Za-z0-9_-]{4,}", question) if w.lower() not in {"find", "existing", "project", "current", "what", "where", "with", "from", "that", "this", "read", "check", "audit"}]
        effective_query = words[0] if words else ""
    pinned_ws_flag = True if lease_mode else bool(workspace.strip())
    search_bundle = _search_workspaces_and_history(effective_query, primary_ws=ws if ws.is_dir() else None, conv_id=conv_id, workspace_pinned=pinned_ws_flag) if effective_query else {
        "configured_mcp_servers": [] if (raw_sub or sym_arg) else _get_configured_mcp_servers(),
        "available_repositories": [], "pinned_session_matches": [], "polyglot_symbol_matches": [], "code_search_matches": [], "historical_session_matches": [],
    }
    scoped_roots: tuple[Path, ...] | None = None
    if lease_mode:
        search_bundle["historical_session_matches"] = [m for m in (search_bundle.get("historical_session_matches") or []) if str(m.get("conversation_id") or "") == conv_id]
        search_bundle["available_repositories"] = [ws.name] if ws.is_dir() else []
        umbrella_roots = get_umbrella_roots()
        scoped_roots = tuple(dict.fromkeys([
            *(r for r in (AGY_BRAIN_DIR.resolve() / conv_id, ws.resolve(), *(Path(u).resolve() for u in extra_uris if u)) if r not in umbrella_roots)
        ]))
    file_result = _resolve_and_read_files(
        _derive_auto_subpath(raw_sub, search_bundle), ws=ws, session_dir=(AGY_BRAIN_DIR / conv_id) if conv_id else None,
        max_chars_per_file=MAX_FILE_CHARS, max_total_chars=MAX_TOTAL_FILE_CHARS,
        start_line=start_line, end_line=end_line, extra_workspace_uris=extra_uris, symbol=symbol,
        scoped_roots=scoped_roots, read_only_state=lease_mode,
    )
    if lease_mode:
        if isinstance(file_result, dict):
            if file_result.get("status") == "LEASE_SCOPE_MISMATCH":
                return lease_error_json("LEASE_SCOPE_MISMATCH", str(file_result.get("error") or "Requested subpath is outside the scoped lease."))
            for f_item in (file_result.get("files") if isinstance(file_result.get("files"), list) else []):
                if isinstance(f_item, dict) and f_item.get("status") == "LEASE_SCOPE_MISMATCH":
                    return lease_error_json("LEASE_SCOPE_MISMATCH", str(f_item.get("error") or "Requested subpath is outside the scoped lease."))
        ok_touch, err_touch, _ = authorize_scoped_session_access(spoken_passphrase, conv_id=conv_id, touch=True)
        if not ok_touch:
            return err_touch or lease_error_json("LEASE_DENIED", "Lease denied.")
    auto_ws = str(file_result.get("auto_resolved_workspace") or "") if isinstance(file_result, dict) else ""
    out_ws: dict[str, Any] = {
        "ok": True, "question": question, "conversation_id": conv_id, "workspace": auto_ws or str(ws),
        "assistant_guidance": (
            "Inspection complete. All requested file details, code search matches, and session status are included below. "
            "You may synthesize your analysis directly, or issue a sequential read-only follow-up call (e.g. paging lines or inspecting git diff, one call at a time, up to 4 sequential hops/turn—never in parallel). "
            "If a tool call fails with permission_denied or an immediate error, you MAY automatically invoke load_session_into_gemini once as a same-turn fallback. "
            + REPLY_PROMPT_GUIDANCE
        ),
        "selected_session_status": _get_selected_session_quick_status(conv_id),
        "file_details": file_result, "code_search_matches": search_bundle["code_search_matches"],
        "historical_session_matches": search_bundle["historical_session_matches"],
    }
    for k in ("pinned_session_matches", "polyglot_symbol_matches"):
        if search_bundle.get(k):
            out_ws[k] = search_bundle[k]
    if auto_ws:
        out_ws["auto_resolved_workspace"] = auto_ws
    if not raw_sub and not sym_arg:
        out_ws["configured_mcp_servers"] = search_bundle["configured_mcp_servers"]
        out_ws["available_repositories"] = search_bundle["available_repositories"]
    return compact_payload_to_wire_budget(out_ws, serializer=_compact_json)


def _run_local_git_diff(
    ws: Path, safe_branch: str, safe_file_path: str, include_untracked: bool,
    offset_chars: int, start_line: int, end_line: int, conv_id: str, configured_mcps: Any,
) -> str | None:
    src_repo = resolve_source_repo_root(__file__)
    umbrella_roots = get_umbrella_roots()
    pillar_roots = [AGY_WORKSPACE_DIR.resolve(), *get_workspace_pillar_roots(), (AGY_DATA_DIR / "worktrees").resolve()]
    if not ws.is_dir():
        return None
    ws_res = ws.resolve()
    if ws_res in umbrella_roots:
        return None
    in_pillar = any(ws_res != r and ws_res.is_relative_to(r) for r in pillar_roots)
    in_src = src_repo is not None and src_repo not in umbrella_roots and ws_res.is_relative_to(src_repo)
    if not (in_pillar or in_src):
        return None
    try:
        br_p = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(ws_res), capture_output=True, text=True, timeout=5, check=False)
        if br_p.returncode != 0:
            return None
        current_branch = br_p.stdout.strip()
        st_p = subprocess.run(["git", "-c", "safe.directory=*", "status", "--short"], cwd=str(ws_res), capture_output=True, text=True, timeout=5, check=False)
        stat_p = subprocess.run(["git", "-c", "safe.directory=*", "diff", "--stat", safe_branch, "--"], cwd=str(ws_res), capture_output=True, text=True, timeout=5, check=False)
        if stat_p.returncode != 0 and safe_branch != "HEAD":
            safe_branch = "HEAD"
            stat_p = subprocess.run(["git", "-c", "safe.directory=*", "diff", "--stat", "HEAD", "--"], cwd=str(ws_res), capture_output=True, text=True, timeout=5, check=False)
        untracked: list[str] = []
        if include_untracked:
            ut_p = subprocess.run(["git", "-c", "safe.directory=*", "ls-files", "--others", "--exclude-standard"], cwd=str(ws_res), capture_output=True, text=True, timeout=5, check=False)
            untracked = [ln.strip() for ln in ut_p.stdout.splitlines() if ln.strip()][:120]
        diff_cmd = ["git", "-c", "safe.directory=*", "diff", safe_branch, "--"] + ([safe_file_path] if safe_file_path else [])
        diff_p = subprocess.run(diff_cmd, cwd=str(ws_res), capture_output=True, text=True, timeout=10, check=False)
        diff_meta = slice_git_diff(diff_out=diff_p.stdout, offset_chars=offset_chars, max_diff_chars=MAX_DIFF_CHARS, file_path=safe_file_path, start_line=start_line, end_line=end_line)
        return compact_payload_to_wire_budget({
            "ok": True, "workspace": str(ws_res),
            "assistant_guidance": f"Git diff retrieved. Synthesize your report directly, or issue a sequential read-only follow-up call (one call at a time, never in parallel). {REPLY_PROMPT_GUIDANCE}",
            "selected_session_status": _get_selected_session_quick_status(conv_id), "configured_mcp_servers": configured_mcps,
            "branch": current_branch, "current_branch": current_branch, "status_short": st_p.stdout.strip(),
            "diff_stat": stat_p.stdout.strip(), "untracked_files": untracked, "target_branch": safe_branch, **diff_meta,
        }, serializer=_compact_json)
    except Exception:
        return None


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def inspect_git_diff(
    target_branch: str = "HEAD", include_untracked: bool = True, workspace_override: str = "", file_path: str = "",
    offset_chars: int = 0, start_line: int = 0, end_line: int = 0, session_identifier: str = "", spoken_passphrase: str = "",
) -> str:
    """Inspect git status, untracked files & diffs (workspace_override='ALL'|CSV for drift); pages file_path/lines."""
    raw_override = workspace_override.strip()
    lease_mode = is_lease_token(spoken_passphrase)
    if lease_mode:
        err_json, conv_id, ws, _ = _authorize_workspace_lease(spoken_passphrase, session_identifier, raw_override)
        if err_json is not None:
            return err_json
        if not ws.is_dir() or ws.resolve() in get_umbrella_roots():
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Scoped lease requires a valid non-umbrella git workspace (got {str(ws)!r}).")
        ws_str = str(ws)
    else:
        if not is_unlocked(spoken_passphrase):
            return LOCKED_RESPONSE
        conv_id = _resolve_session_identifier(session_identifier.strip()) if session_identifier.strip() else str(SESSION_STATE.get("selected_session") or "")
        if raw_override.upper() in ("ALL", "*", "ALL_REPOS") or "," in raw_override or ";" in raw_override:
            drift_bundle = inspect_multi_repo_drift(gitlab_dir=AGY_GITLAB_DIR, data_dir=AGY_DATA_DIR, workspace_override=raw_override, include_untracked=include_untracked)
            return compact_payload_to_wire_budget({
                "assistant_guidance": f"Multi-repository drift audit completed in a single turn (all branch, status, and drift details included below). Synthesize your report directly, or issue a sequential read-only follow-up call (one call at a time, never in parallel). {REPLY_PROMPT_GUIDANCE}",
                "selected_session_status": _get_selected_session_quick_status(conv_id), **drift_bundle,
            }, serializer=_compact_json)
        conv_id, pinned_ws, _ = _resolve_pinned_context(session_identifier, raw_override, tool_name="inspect_git_diff")
        ws_str = str(pinned_ws) if (session_identifier.strip() or raw_override) else _resolve_workspace_str(raw_override)
        ws = Path(ws_str)
        umbrella_roots = get_umbrella_roots()
        if (ws.exists() and ws.resolve() in umbrella_roots) or ws_str in {str(u) for u in umbrella_roots}:
            ws = get_antigravity_config_repo().resolve()
            ws_str = str(ws)
    safe_branch = re.sub(r"[^a-zA-Z0-9_./~^-]", "", target_branch.strip()).lstrip("-") or "HEAD"
    norm_fp = os.path.normpath(file_path.strip()).lstrip("/") if file_path.strip() else ""
    if lease_mode and norm_fp.startswith(".."):
        return lease_error_json("LEASE_SCOPE_MISMATCH", f"Path traversal {file_path!r} is forbidden under scoped lease.")
    safe_file_path = norm_fp if norm_fp and not norm_fp.startswith("..") else ""
    configured_mcps = _get_configured_mcp_servers()
    local_out = _run_local_git_diff(ws, safe_branch, safe_file_path, include_untracked, offset_chars, start_line, end_line, conv_id, configured_mcps)
    if local_out is not None:
        if lease_mode:
            ok_t, err_t, _ = authorize_scoped_session_access(spoken_passphrase, conv_id=conv_id, touch=True)
            if not ok_t:
                return err_t or lease_error_json("LEASE_DENIED", "Lease denied.")
        return local_out
    if lease_mode and (not ws.is_dir() or ws.resolve() in get_umbrella_roots()):
        return lease_error_json("LEASE_SCOPE_MISMATCH", f"Scoped lease requires a valid non-umbrella git workspace (got {ws_str!r}).")
    host_res = _host_git_inspect(ws_str, target_branch=safe_branch, include_untracked=include_untracked, summary_only=False, file_path=safe_file_path)
    if host_res:
        if lease_mode:
            ok_t, err_t, _ = authorize_scoped_session_access(spoken_passphrase, conv_id=conv_id, touch=True)
            if not ok_t:
                return err_t or lease_error_json("LEASE_DENIED", "Lease denied.")
        br = host_res.get("branch") or host_res.get("current_branch", "")
        diff_meta = slice_git_diff(diff_out=str(host_res.get("diff", "")), offset_chars=offset_chars, max_diff_chars=MAX_DIFF_CHARS, file_path=safe_file_path, start_line=start_line, end_line=end_line)
        return compact_payload_to_wire_budget({
            "ok": True, "workspace": host_res.get("workspace", ws_str),
            "assistant_guidance": f"Host git inspection complete. Synthesize your report directly, or issue a sequential read-only follow-up call (one call at a time, never in parallel). {REPLY_PROMPT_GUIDANCE}",
            "selected_session_status": _get_selected_session_quick_status(conv_id), "configured_mcp_servers": configured_mcps,
            "branch": br, "current_branch": br, "status_short": host_res.get("status_short", ""), "diff_stat": host_res.get("diff_stat", ""),
            "untracked_files": host_res.get("untracked_files", []), "target_branch": safe_branch, **diff_meta,
        }, serializer=_compact_json)
    return _compact_json({"ok": False, "error": f"Unable to inspect git repository for workspace '{ws_str}'."})
