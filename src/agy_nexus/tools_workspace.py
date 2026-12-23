#!/usr/bin/env python3
"""agy_nexus.tools_workspace — Read-Only Workspace Explorer & Git Diff/Drift Tools."""
from __future__ import annotations
import os
from pathlib import Path
import re
import subprocess
from typing import Any
import agy_nexus.config as cfg
from agy_nexus.config import (
    AGY_BG_DIR,
    AGY_BRAIN_DIR,
    AGY_DATA_DIR,
    AGY_GITLAB_DIR,
    AGY_PROJECTS_DIR,
    AGY_WORKSPACE_DIR,
    READONLY_ANNOTATIONS,
    SESSION_STATE,
    _compact_json,
    _save_session_state,
    get_umbrella_roots,
    get_workspace_pillar_roots,
    mcp,
    pin_session_context,
)
from agy_nexus.delta_slices import compute_git_tree_hash, sanitize_terminal_output
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.hygiene import (
    MAX_DIFF_CHARS,
    MAX_FILE_CHARS,
    MAX_TOTAL_FILE_CHARS,
    compact_payload_to_wire_budget,
    resolve_source_repo_root,
    scrub_nxl_tokens,
    slice_git_diff,
)
import agy_nexus.lease_policy as lease_policy
from agy_nexus.lease_policy import require_mcp_lease
from agy_nexus.reply_guidance import PLAIN_PROSE_TRANSLATION_RULE, build_error_guidance, build_mode_guidance
from agy_nexus.routing import _resolve_session_identifier, _session_matches_workspace
from agy_nexus.search import _get_configured_mcp_servers, _search_workspaces_and_history
from agy_nexus.session_leases import (
    lease_error_json,
    resolve_conv_project_and_workspace,
    resolve_session_identifier_readonly,
)
from agy_nexus.sessions import _get_selected_session_quick_status, _load_projects_map
from agy_nexus.workspace import _host_git_inspect, _resolve_and_read_files, _resolve_workspace_str

_ORIG_AGY_BG_DIR = AGY_BG_DIR


def _bg_dir() -> Path:
    return AGY_BG_DIR if AGY_BG_DIR != _ORIG_AGY_BG_DIR else cfg.AGY_BG_DIR

_FORBIDDEN_VIRTUAL_URI_RE = re.compile(
    r"^(?:telemetry|skill|agent|rule|global|workspace):",
    flags=re.IGNORECASE,
)
_FORBIDDEN_HANDOFF_URI_RE = re.compile(
    r"^(?:polyglot|praxis):handoffs?:(?:\*|all)(?:$|:|\s)",
    flags=re.IGNORECASE,
)


def _is_forbidden_scoped_uri(text: str) -> bool:
    return bool(_FORBIDDEN_VIRTUAL_URI_RE.match(text) or _FORBIDDEN_HANDOFF_URI_RE.match(text))


def _authorize_workspace_lease(
    lease_token: str, spoken_passphrase: str, session_identifier: str, workspace_input: str = "",
) -> tuple[str | None, str, Path, list[str]]:
    """Validate an nxl_ lease for a single session or mounted zero-session project and return (err_json, conv_id, ws_path, extra_uris)."""
    ok_base, err_base, lease = require_mcp_lease(lease_token, spoken_passphrase, touch=False)
    if not ok_base or not isinstance(lease, dict):
        return err_base or lease_error_json("LEASE_DENIED", "Lease denied."), "", Path(""), []
    raw_sid, raw_ws = session_identifier.strip(), workspace_input.strip()
    if raw_sid.upper() in ("ALL", "*", "ALL_SESSIONS") or "," in raw_sid or ";" in raw_sid:
        return lease_error_json("LEASE_SCOPE_MISMATCH", "Scoped lease requires a single session_identifier (not ALL)."), "", Path(""), []
    if raw_ws.upper() in ("ALL", "*", "ALL_REPOS") or "," in raw_ws or ";" in raw_ws:
        return lease_error_json("LEASE_SCOPE_MISMATCH", "Scoped lease forbids cross-repo or multi-workspace queries."), "", Path(""), []
    ok_sid, conv_id, err_sid = lease_policy.resolve_lease_session_target(
        lease, raw_sid, bg_dir=_bg_dir(), allow_zero_session_project=True,
    )
    if not ok_sid:
        return err_sid or lease_error_json("LEASE_SCOPE_MISMATCH", "Could not resolve session_identifier for scoped lease."), "", Path(""), []
    ws_hint = _resolve_workspace_str(raw_ws) if raw_ws else ""
    if raw_ws and not ws_hint:
        return lease_error_json("LEASE_SCOPE_MISMATCH", f"Workspace hint {raw_ws!r} is invalid or an umbrella root."), "", Path(""), []
    umbrella_roots = get_umbrella_roots()
    if conv_id:
        ok_lease, err_json, _ = require_mcp_lease(lease_token, spoken_passphrase, conv_id=conv_id, workspace_hint=ws_hint, touch=False)
        if not ok_lease:
            return err_json or lease_error_json("LEASE_DENIED", "Lease denied."), "", Path(""), []
        _, conv_ws, conv_uris = resolve_conv_project_and_workspace(conv_id, ws_hint)
        ws_str = ws_hint or conv_ws
    else:
        lease_pid = str(lease.get("project_id") or "").strip()
        lease_pname = str(lease.get("project_name") or "").strip()
        if not lease_pid:
            return lease_error_json("LEASE_PROJECT_UNRESOLVED", "Mounted lease has no project_id."), "", Path(""), []
        if ws_hint and not lease_policy.canonical_project_matches(ws_hint, lease_pid, lease_pname):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Workspace hint {raw_ws!r} does not match leased project {lease_pname or lease_pid!r}."), "", Path(""), []
        lease_ws = _strip_ws_uri(str(lease.get("workspace_path") or ""))
        proj_paths = [
            stripped
            for p in (_load_projects_map().get(lease_pid, {}).get("workspace_paths") or [])
            if (stripped := _strip_ws_uri(str(p or "")))
        ]
        ws_str = ws_hint or lease_ws or (proj_paths[0] if proj_paths else "")
        conv_uris = [p for p in (lease_ws, *proj_paths) if p]
    ws_path = Path(ws_str) if ws_str else Path("")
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
    allowed_roots: list[Path] = [AGY_BRAIN_DIR.resolve() / conv_id] if conv_id else []
    for cand_ws in (ws, *(Path(u) for u in extra_uris if u)):
        if str(cand_ws) and str(cand_ws) != ".":
            res_cand = cand_ws.resolve()
            if res_cand not in umbrella_roots and res_cand not in allowed_roots:
                allowed_roots.append(res_cand)
    allowed_names = {r.name.lower() for r in allowed_roots if r.name}
    if conv_id:
        allowed_names.add(conv_id.lower())
    for raw_item in [p.strip() for p in re.split(r"[,;\n]+", raw_sub) if p.strip()]:
        cleaned = raw_item
        for _ in range(6):
            prev = cleaned
            cleaned = _strip_ws_uri(cleaned)
            if not cleaned or _is_forbidden_scoped_uri(cleaned):
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Invalid or forbidden subpath {raw_item!r} under scoped lease.")
            err, cleaned = _strip_repo_prefix(cleaned, allowed_names)
            if err is not None:
                return err
            if not cleaned or _is_forbidden_scoped_uri(cleaned):
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Invalid or forbidden subpath {raw_item!r} under scoped lease.")
            cleaned = re.sub(r"^(?:outline:|symbol:|workflow:|file:(?!//))", "", cleaned, flags=re.IGNORECASE).strip()
            if not cleaned or _is_forbidden_scoped_uri(cleaned):
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Invalid or forbidden subpath {raw_item!r} under scoped lease.")
            if cleaned == prev:
                break
        cleaned = _strip_ws_uri(cleaned)
        if not cleaned or _is_forbidden_scoped_uri(cleaned) or re.match(r"^(?:outline|symbol|file|workflow):", cleaned, flags=re.IGNORECASE):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Invalid or forbidden subpath {raw_item!r} under scoped lease.")
        if m_tr := re.match(r"^transcript:(.*)$", cleaned, flags=re.IGNORECASE):
            if not conv_id:
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Transcript URI {raw_item!r} is not allowed without a bound session.")
            t_spec = re.sub(r"#L\d+(?:-L?\d+)?$|:\d+(?:-\d+)?$", "", m_tr.group(1).strip())
            t_head = t_spec.split(":", 1)[0].split("/", 1)[0].strip().lower()
            if t_head not in {"latest", "last", "full", "turn", "step", "recent"} and t_head != conv_id.lower():
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Cross-session transcript URI {raw_item!r} is not allowed under scoped lease.")
        if m_br := re.match(r"^brain:(.*)$", cleaned, flags=re.IGNORECASE):
            if not conv_id:
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Brain URI {raw_item!r} is not allowed without a bound session.")
            b_rest = re.sub(r"#L\d+(?:-L?\d+)?$|:\d+(?:-\d+)?$", "", m_br.group(1).strip()).lstrip("/")
            b_parts = [p for p in re.split(r"[/\\]", b_rest) if p]
            if not b_parts or ".." in b_parts:
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Invalid brain URI {raw_item!r} under scoped lease.")
            if ":" in b_rest:
                if b_rest.split(":", 1)[0].strip().lower() != conv_id.lower():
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
        if ".." in re.split(r"[/\\:]", no_line):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Path traversal '..' in {raw_item!r} is not allowed under scoped lease.")
        if re.match(r"^[A-Za-z]:(?!/|\\)", no_line):
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Drive-relative path {no_line!r} is not allowed under scoped lease.")
        if no_line.startswith("/") or bool(re.match(r"^[A-Za-z]:", no_line)) or Path(no_line).is_absolute():
            if re.match(r"^[A-Za-z]:", no_line) and os.name != "nt":
                return lease_error_json("LEASE_SCOPE_MISMATCH", f"Absolute path {no_line!r} is outside the leased session workspace.")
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
    end_line: int = 0, session_identifier: str = "", workspace: str = "",
    spoken_passphrase: str = "", lease_token: str = "", symbol: str = "",
) -> Any:
    """Read files, symbols, logs or search."""
    err_json, conv_id, ws, extra_uris = _authorize_workspace_lease(lease_token, spoken_passphrase, session_identifier, workspace)
    if err_json is not None:
        return scrub_nxl_tokens(err_json)

    raw_sub, sym_arg = file_subpath.strip(), symbol.strip()
    sub_err = validate_scoped_subpaths(raw_sub, conv_id, ws, extra_uris)
    if sub_err is not None:
        return scrub_nxl_tokens(sub_err)
    if re.match(r"^(?:image|visual):", raw_sub, flags=re.IGNORECASE):
        from agy_nexus.tools_media import inspect_visual_artifacts
        spec = re.sub(r"^(?:image|visual):", "", raw_sub, flags=re.IGNORECASE).strip()
        spec, reg = [p.strip() for p in spec.rsplit("@", 1)] if "@" in spec else (spec, "full")
        return scrub_nxl_tokens(inspect_visual_artifacts(
            targets=spec, session_identifier=session_identifier or conv_id, region=reg or "full",
            workspace=workspace, lease_token=lease_token, spoken_passphrase=spoken_passphrase,
        ))

    effective_query = search_query.strip()
    if not effective_query and not raw_sub and not sym_arg and question.strip():
        words = [w for w in re.findall(r"[A-Za-z0-9_-]{4,}", question) if w.lower() not in {"find", "existing", "project", "current", "what", "where", "with", "from", "that", "this", "read", "check", "audit"}]
        effective_query = words[0] if words else ""
    search_bundle = _search_workspaces_and_history(effective_query, primary_ws=ws if ws.is_dir() else None, conv_id=conv_id, workspace_pinned=True) if effective_query else {
        "configured_mcp_servers": [] if (raw_sub or sym_arg) else _get_configured_mcp_servers(),
        "available_repositories": [], "pinned_session_matches": [], "polyglot_symbol_matches": [], "code_search_matches": [], "historical_session_matches": [],
    }
    search_bundle["historical_session_matches"] = [m for m in (search_bundle.get("historical_session_matches") or []) if conv_id and str(m.get("conversation_id") or "") == conv_id]
    search_bundle["available_repositories"] = [ws.name] if ws.is_dir() else []
    umbrella_roots = get_umbrella_roots()
    brain_root = (AGY_BRAIN_DIR.resolve() / conv_id,) if conv_id else ()
    scoped_roots = tuple(dict.fromkeys([
        *(r for r in (*brain_root, ws.resolve(), *(Path(u).resolve() for u in extra_uris if u)) if r not in umbrella_roots)
    ]))
    file_result = _resolve_and_read_files(
        _derive_auto_subpath(raw_sub, search_bundle), ws=ws, session_dir=(AGY_BRAIN_DIR / conv_id) if conv_id else None,
        max_chars_per_file=MAX_FILE_CHARS, max_total_chars=MAX_TOTAL_FILE_CHARS,
        start_line=start_line, end_line=end_line, extra_workspace_uris=extra_uris, symbol=symbol,
        scoped_roots=scoped_roots, read_only_state=True,
    )
    if isinstance(file_result, dict):
        if file_result.get("status") == "LEASE_SCOPE_MISMATCH":
            return scrub_nxl_tokens(lease_error_json("LEASE_SCOPE_MISMATCH", str(file_result.get("error") or "Requested subpath is outside the scoped lease.")))
        for f_item in (file_result.get("files") if isinstance(file_result.get("files"), list) else []):
            if isinstance(f_item, dict) and f_item.get("status") == "LEASE_SCOPE_MISMATCH":
                return scrub_nxl_tokens(lease_error_json("LEASE_SCOPE_MISMATCH", str(f_item.get("error") or "Requested subpath is outside the scoped lease.")))
    ok_touch, err_touch, _ = require_mcp_lease(lease_token, spoken_passphrase, conv_id=conv_id, touch=True)
    if not ok_touch:
        return err_touch or lease_error_json("LEASE_DENIED", "Lease denied.")
    auto_ws = str(file_result.get("auto_resolved_workspace") or "") if isinstance(file_result, dict) else ""
    out_ws: dict[str, Any] = {
        "ok": True, "question": question, "conversation_id": conv_id, "workspace": auto_ws or str(ws),
        "assistant_guidance": build_mode_guidance(
            "status_checkin",
            f"Synthesize concisely using the matching Top-Down Reply Shape (project + #ticket in prose, no 3+ col clipped tables). {PLAIN_PROSE_TRANSLATION_RULE} Sequential read-only calls permitted (one at a time).",
        ),
        "selected_session_status": _get_selected_session_quick_status(conv_id) if conv_id else {},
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
    return compact_payload_to_wire_budget(scrub_nxl_tokens(out_ws), serializer=_compact_json)


def _can_short_circuit_git_delta(
    req_hash: str, current_hash: str, offset_chars: int, start_line: int, end_line: int, file_path: str,
) -> bool:
    return bool(req_hash and current_hash and req_hash == current_hash and offset_chars == 0 and start_line == 0 and end_line == 0 and not file_path)


def _unchanged_git_delta_json(ws_str: str, current_branch: str, current_hash: str) -> str:
    """Return a compact <1 KB unchanged delta slice when git_tree_hash matches."""
    return _compact_json(scrub_nxl_tokens({
        "ok": True, "unchanged": True, "delta_mode": True, "workspace": ws_str,
        "branch": current_branch, "current_branch": current_branch, "git_tree_hash": current_hash,
        "diff_stat": "", "diff": "", "untracked_files": [],
        "assistant_guidance": f"Git tree unchanged ({current_hash}); reuse cached diff. {PLAIN_PROSE_TRANSLATION_RULE}",
    }))


def _format_git_diff_payload(
    ws_str: str, guidance_prefix: str, conv_id: str, configured_mcps: Any, branch: str,
    status_short: str, diff_stat: str, untracked_files: list[Any], safe_branch: str,
    diff_meta: dict[str, Any], current_hash: str, delta_mode: bool,
) -> str:
    """Assemble wire-budgeted, sanitized git diff JSON response."""
    return compact_payload_to_wire_budget(scrub_nxl_tokens({
        "ok": True, "unchanged": False, "delta_mode": delta_mode, "git_tree_hash": current_hash, "workspace": ws_str,
        "assistant_guidance": build_mode_guidance("troubleshooting", f"{guidance_prefix} {PLAIN_PROSE_TRANSLATION_RULE} Sequential read-only calls permitted (one at a time)."),
        "selected_session_status": _get_selected_session_quick_status(conv_id) if conv_id else {}, "configured_mcp_servers": configured_mcps,
        "branch": branch, "current_branch": branch,
        "status_short": sanitize_terminal_output(status_short, max_lines=64),
        "diff_stat": sanitize_terminal_output(diff_stat, max_lines=64),
        "untracked_files": untracked_files, "target_branch": safe_branch, **diff_meta,
    }), serializer=_compact_json)


def _run_local_git_diff(
    ws: Path, safe_branch: str, safe_file_path: str, include_untracked: bool,
    offset_chars: int, start_line: int, end_line: int, conv_id: str, configured_mcps: Any,
    git_tree_hash: str = "",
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
        req_hash = git_tree_hash.strip()
        current_hash = compute_git_tree_hash(ws_res)
        if _can_short_circuit_git_delta(req_hash, current_hash, offset_chars, start_line, end_line, safe_file_path):
            return _unchanged_git_delta_json(str(ws_res), current_branch, current_hash)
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
        return _format_git_diff_payload(
            str(ws_res), "Git diff retrieved.", conv_id, configured_mcps, current_branch,
            st_p.stdout.strip(), stat_p.stdout.strip(), untracked, safe_branch, diff_meta, current_hash, bool(req_hash),
        )
    except Exception:
        return None


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def inspect_git_diff(
    target_branch: str = "HEAD", include_untracked: bool = True, workspace_override: str = "", file_path: str = "",
    offset_chars: int = 0, start_line: int = 0, end_line: int = 0, session_identifier: str = "",
    spoken_passphrase: str = "", lease_token: str = "", git_tree_hash: str = "",
) -> str:
    """Leased git status & diffs."""
    raw_override = workspace_override.strip()
    err_json, conv_id, ws, _ = _authorize_workspace_lease(lease_token, spoken_passphrase, session_identifier, raw_override)
    if err_json is not None:
        return scrub_nxl_tokens(err_json)
    ws_str = str(ws)
    safe_branch = re.sub(r"[^a-zA-Z0-9_./~^-]", "", target_branch.strip()).lstrip("-") or "HEAD"
    norm_fp = os.path.normpath(file_path.strip()).lstrip("/") if file_path.strip() else ""
    if norm_fp.startswith(".."):
        return lease_error_json("LEASE_SCOPE_MISMATCH", f"Path traversal {file_path!r} is forbidden under scoped lease.")
    safe_file_path = norm_fp
    configured_mcps = _get_configured_mcp_servers()
    req_hash = git_tree_hash.strip()
    local_out = _run_local_git_diff(
        ws, safe_branch, safe_file_path, include_untracked, offset_chars, start_line, end_line, conv_id, configured_mcps, git_tree_hash=req_hash,
    )
    if local_out is not None:
        ok_t, err_t, _ = require_mcp_lease(lease_token, spoken_passphrase, conv_id=conv_id, touch=True)
        if not ok_t:
            return err_t or lease_error_json("LEASE_DENIED", "Lease denied.")
        return scrub_nxl_tokens(local_out)
    host_res = _host_git_inspect(ws_str, target_branch=safe_branch, include_untracked=include_untracked, summary_only=False, file_path=safe_file_path)
    if host_res:
        ok_t, err_t, _ = require_mcp_lease(lease_token, spoken_passphrase, conv_id=conv_id, touch=True)
        if not ok_t:
            return err_t or lease_error_json("LEASE_DENIED", "Lease denied.")
        br = str(host_res.get("branch") or host_res.get("current_branch") or "")
        current_hash = str(host_res.get("git_tree_hash") or compute_git_tree_hash(ws))
        if _can_short_circuit_git_delta(req_hash, current_hash, offset_chars, start_line, end_line, safe_file_path):
            return scrub_nxl_tokens(_unchanged_git_delta_json(str(host_res.get("workspace", ws_str)), br, current_hash))
        diff_meta = slice_git_diff(diff_out=str(host_res.get("diff", "")), offset_chars=offset_chars, max_diff_chars=MAX_DIFF_CHARS, file_path=safe_file_path, start_line=start_line, end_line=end_line)
        return _format_git_diff_payload(
            str(host_res.get("workspace", ws_str)), "Host git inspection complete.", conv_id, configured_mcps, br,
            str(host_res.get("status_short", "")), str(host_res.get("diff_stat", "")),
            host_res.get("untracked_files", []), safe_branch, diff_meta, current_hash, bool(req_hash),
        )
    return _compact_json(scrub_nxl_tokens({
        "ok": False,
        "error": f"Unable to inspect git repository for workspace '{ws_str}'.",
        "assistant_guidance": build_error_guidance(),
    }))
