#!/usr/bin/env python3
"""
agy_nexus.virtual_uris — Virtual URI Resolver for Untruncated Transcripts, Brain Scratch, Telemetry & Polyglot.

Resolves synthetic read-only URIs inside `ask_workspace_readonly` and `load_session_into_gemini`:
- `transcript:latest`, `transcript:turn:<offset>`, `transcript:step:<N>` (from `transcript_full.jsonl` with <=140-char line wrapping)
- `brain:<subpath>` and `brain:<conv_id>/<subpath>` (nested session artifacts & upload batches)
- `telemetry:stats[:<period>[:<style>]]`, `telemetry:quota`, `telemetry:wire`, `telemetry:export_notebook`
- `polyglot:map[:<path_prefix>]`, `polyglot:search:<query>`
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import textwrap
from typing import Any

from agy_nexus.ast_slicer import match_symbol_entry, parse_symbol_selector as _ast_parse_symbol_selector, slice_symbol_from_file, suggest_symbol_names
from agy_nexus.config import AGY_BG_DIR, AGY_BRAIN_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_GITLAB_DIR, SESSION_STATE, get_umbrella_roots, get_workspace_pillar_roots
from agy_nexus.hygiene import is_sensitive_filename, scrub_nxl_text, scrub_nxl_tokens, slice_file_content

_LINE_FRAG_RE = re.compile(r"#L\d+(?:-L?\d+)?$")
_SYMBOL_PREFIXES = ("polyglot:symbol:", "praxis:symbol:", "symbol:")


def _is_within_scoped_roots(path: Path, scoped_roots: tuple[Path, ...]) -> bool:
    """Return True iff resolved path matches or is inside one of the resolved scoped_roots."""
    if not scoped_roots:
        return False
    try:
        res = path.resolve()
    except OSError:
        return False
    return any(res == r or res.is_relative_to(r) for r in scoped_roots)


def _lease_mismatch(raw_sub: str, error: str) -> dict[str, Any]:
    return {"requested": raw_sub, "ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": error}


def wrap_long_lines(text: str, max_col: int = 136) -> str:
    """Wrap ultra-long lines (> max_col) so line-based pagination (start_line/end_line) works on JSONL turns."""
    if not text:
        return ""
    wrapped: list[str] = []
    for raw_line in text.splitlines():
        if len(raw_line) <= max_col:
            wrapped.append(raw_line)
        else:
            chunks = textwrap.wrap(raw_line, width=max_col, break_long_words=True, break_on_hyphens=False, replace_whitespace=False, drop_whitespace=False)
            wrapped.extend(chunks or [raw_line[:max_col]])
    return "\n".join(wrapped)


def resolve_transcript_file(session_dir: Path | None) -> Path | None:
    """Prefer untruncated transcript_full.jsonl over pre-truncated transcript.jsonl."""
    if not session_dir or not session_dir.is_dir():
        return None
    logs_dir = session_dir / ".system_generated" / "logs"
    full_p = logs_dir / "transcript_full.jsonl"
    if full_p.is_file():
        return full_p
    comp_p = logs_dir / "transcript.jsonl"
    return comp_p if comp_p.is_file() else None


def resolve_brain_uri_path(raw_uri: str, default_session_dir: Path | None, strict_session_dir: bool = False) -> tuple[Path | None, str]:
    """Resolve `brain:<subpath>` or `brain:<conv_id>/<subpath>` strictly inside AGY_BRAIN_DIR/<conv_id>."""
    m = re.match(r"^brain:(.*)$", (raw_uri or "").strip(), flags=re.IGNORECASE)
    if not m:
        return None, ""
    rest = m.group(1).strip().lstrip("/")
    if not rest:
        return None, "Empty brain: URI subpath."
    brain_root = AGY_BRAIN_DIR.resolve()
    parts = [p for p in rest.replace("\\", "/").split("/") if p]
    if not parts or ".." in parts:
        return None, "Invalid traversal in brain: URI."
    target_sdir: Path | None = None
    rel_parts = parts
    first_clean = re.sub(r"[^a-zA-Z0-9_-]", "", parts[0])
    def_name = default_session_dir.name if default_session_dir else ""
    if first_clean and first_clean == parts[0] and (len(first_clean) >= 32 or (strict_session_dir and (AGY_BRAIN_DIR / first_clean).is_dir())):
        if strict_session_dir and (not def_name or first_clean != def_name):
            return None, f"Access denied outside scoped session brain directory: {raw_uri}"
        cand_sdir = (AGY_BRAIN_DIR / first_clean).resolve()
        if cand_sdir != brain_root and cand_sdir.is_relative_to(brain_root) and cand_sdir.is_dir():
            target_sdir = cand_sdir
            rel_parts = parts[1:]
    if target_sdir is None:
        if default_session_dir and default_session_dir.is_dir():
            cand_def = default_session_dir.resolve()
            if cand_def != brain_root and cand_def.is_relative_to(brain_root):
                target_sdir = cand_def
        if target_sdir is None and not strict_session_dir:
            sel_cid = re.sub(r"[^a-zA-Z0-9_-]", "", str(SESSION_STATE.get("selected_session") or ""))
            if sel_cid:
                cand_sel = (AGY_BRAIN_DIR / sel_cid).resolve()
                if cand_sel != brain_root and cand_sel.is_relative_to(brain_root) and cand_sel.is_dir():
                    target_sdir = cand_sel
    if target_sdir is None or not rel_parts:
        return None, f"Active session directory unavailable for '{raw_uri}'."
    norm_rel = os.path.normpath("/".join(rel_parts)).lstrip("/")
    for probe in (target_sdir / norm_rel, target_sdir / "scratch" / norm_rel):
        resolved = probe.resolve()
        if resolved != target_sdir and resolved.is_relative_to(target_sdir) and resolved.is_file():
            return resolved, ""
    fallback = (target_sdir / norm_rel).resolve()
    if fallback != target_sdir and fallback.is_relative_to(target_sdir):
        return fallback, f"File not found in session brain directory: {norm_rel}"
    return None, f"Access denied outside session brain directory: {raw_uri}"


def _format_transcript_entry(entry: dict[str, Any]) -> str:
    step, etype, ts = entry.get("step_index", "?"), entry.get("type") or entry.get("role") or "EVENT", entry.get("created_at", "")
    content, thinking = str(entry.get("content") or entry.get("text") or "").strip(), str(entry.get("thinking") or "").strip()
    tcalls = entry.get("tool_calls") or []
    parts = [f"# Transcript Step {step} ({etype}) — {ts}"]
    if content:
        parts.append(content)
    if tcalls and isinstance(tcalls, list):
        tc_lines = [f"- `{tc.get('name', 'tool')}`: {tc.get('args', {}).get('toolSummary') or tc.get('toolAction') or ''}" for tc in tcalls[:12] if isinstance(tc, dict)]
        if tc_lines:
            parts.append("## Tool Calls\n" + "\n".join(tc_lines))
    if thinking and not content:
        parts.append("## Thinking\n" + thinking)
    return wrap_long_lines("\n\n".join(parts), max_col=136)


def _resolve_transcript_virtual(spec: str, session_dir: Path | None) -> tuple[str, str]:
    tpath = resolve_transcript_file(session_dir)
    if not tpath:
        return "", "Transcript log file not found for active/pinned session."
    entries: list[dict[str, Any]] = []
    try:
        with tpath.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip():
                    try:
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            entries.append(obj)
                    except Exception:
                        continue
    except Exception as exc:
        return "", f"Failed reading {tpath.name}: {exc}"
    if not entries:
        return "", f"Transcript {tpath.name} is empty."
    sub = spec.strip().lower()
    if sub.startswith("step:"):
        try:
            want_step = int(sub.split(":", 1)[1].strip())
        except ValueError:
            return "", f"Invalid step index in 'transcript:{spec}'."
        hit = next((e for e in entries if e.get("step_index") == want_step), None)
        if not hit:
            return "", f"Step {want_step} not found in {tpath.name} (max step: {entries[-1].get('step_index')})."
        return _format_transcript_entry(hit), str(tpath)
    turns = [e for e in entries if (e.get("type") or e.get("role")) in ("USER_INPUT", "user", "PLANNER_RESPONSE", "assistant", "model") and (str(e.get("content") or e.get("text") or "").strip() or e.get("tool_calls"))]
    if not turns:
        return "", f"No conversational turns found in {tpath.name}."
    assistant_with_text = [e for e in turns if (e.get("type") or e.get("role")) in ("PLANNER_RESPONSE", "assistant", "model") and str(e.get("content") or e.get("text") or "").strip()]
    if sub in ("", "latest", "last", "assistant"):
        return _format_transcript_entry(assistant_with_text[-1] if assistant_with_text else turns[-1]), str(tpath)
    if sub.startswith("turn:"):
        try:
            off = abs(int(sub.split(":", 1)[1].strip()))
        except ValueError:
            off = 0
        pool = assistant_with_text or turns
        return _format_transcript_entry(pool[max(0, len(pool) - 1 - off)]), str(tpath)
    return "\n\n---\n\n".join(_format_transcript_entry(e) for e in turns[-10:]), str(tpath)


def _resolve_telemetry_virtual(spec: str, session_dir: Path | None, *, project_id: str = "") -> tuple[str, str]:
    import inspect
    from agy_nexus.config import AGY_DB_FILE
    from agy_nexus.sessions import _load_projects_map
    from agy_nexus.stats import build_nexus_stats_bundle, get_live_quota_and_pool_status, get_wire_telemetry_summary
    from agy_nexus.workflows import export_notebook_bundle
    parts = [p.strip() for p in spec.split(":") if p.strip()]
    kind = (parts[0] if parts else "stats").lower()
    if kind in ("stats", "heatmap", "activity"):
        period = parts[1] if len(parts) >= 2 else "last_90d"
        style = parts[2] if len(parts) >= 3 else "default"
        stats_kw: dict[str, Any] = {"data_dir": AGY_DATA_DIR, "brain_dir": AGY_BRAIN_DIR, "db_file": AGY_DB_FILE, "config_dir": AGY_CONFIG_DIR, "bg_dir": AGY_BG_DIR, "period": period, "style": style}
        if project_id:
            stats_kw["project_id"] = project_id
        bundle = build_nexus_stats_bundle(**stats_kw)
        ascii_rep = str(bundle.get("ascii_mobile_report") or "")
        meta = json.dumps({"period_key": bundle.get("period_key"), "totals": bundle.get("totals"), "quota_and_pools": bundle.get("quota_and_pools")}, indent=2)
        return f"{ascii_rep}\n\n```json\n{meta}\n```", f"virtual://telemetry/{spec or 'stats'}"
    if kind in ("quota", "pools"):
        return json.dumps(get_live_quota_and_pool_status(AGY_DATA_DIR, AGY_CONFIG_DIR), indent=2), "virtual://telemetry/quota"
    if kind in ("wire", "logs"):
        return json.dumps(get_wire_telemetry_summary(AGY_BG_DIR, limit=25), indent=2), "virtual://telemetry/wire"
    if kind in ("export_notebook", "notebook"):
        nb_kw: dict[str, Any] = {"brain_dir": AGY_BRAIN_DIR, "db_file": AGY_DB_FILE, "bg_dir": AGY_BG_DIR, "projects_map": _load_projects_map(), "dry_run": True}
        if project_id and "project_id" in inspect.signature(export_notebook_bundle).parameters:
            nb_kw["project_id"] = project_id
        nb = export_notebook_bundle(**nb_kw)
        return json.dumps(nb, indent=2), "virtual://telemetry/export_notebook"
    return "", f"Unknown telemetry virtual URI 'telemetry:{spec}'."


def parse_symbol_selector(file_subpath: str, explicit_symbol: str = "") -> tuple[str, str]:
    """Parse symbol selectors (symbol:, polyglot:symbol:, praxis:symbol:, #sym, ::sym) while preserving #Lstart-Lend."""
    cleaned = re.sub(r"^file://", "", (file_subpath or "").strip())
    exp = (explicit_symbol or "").strip()
    had_prefix = False
    low = cleaned.lower()
    for pfx in _SYMBOL_PREFIXES:
        if low.startswith(pfx):
            cleaned = cleaned[len(pfx):].strip()
            had_prefix = True
            break
    if had_prefix and cleaned.startswith("#"):
        frag = cleaned[1:].strip()
        if frag and not _LINE_FRAG_RE.match(f"#{frag}"):
            return "", exp or frag
    if exp:
        cleaned = _LINE_FRAG_RE.sub("", cleaned).strip()
    path_part, sym_part = _ast_parse_symbol_selector(cleaned, exp)
    if had_prefix and not sym_part and path_part and "/" not in path_part and "\\" not in path_part and "." not in path_part:
        return "", path_part
    return path_part, sym_part


def _lookup_fresh_cached_symbols(ws_root: Path, rel_path: str, st: os.stat_result) -> list[dict[str, Any]] | None:
    """Return cached symbol entries if memory or disk polyglot index matches (mtime_ns, size) and has byte spans."""
    import agy_nexus.polyglot_index as pidx
    ws_key = str(ws_root.resolve())
    cached = pidx._MEM_INDEX_CACHE.get(ws_key)
    index_doc: dict[str, Any] | None = cached[1] if cached else None
    if index_doc is None:
        idx_path = pidx._index_file_for_workspace(ws_root)
        if idx_path.is_file():
            try:
                loaded = json.loads(idx_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded.get("schema_version") == pidx.INDEX_SCHEMA_VERSION:
                    index_doc = loaded
            except Exception:
                index_doc = None
    if not isinstance(index_doc, dict):
        return None
    finfo = (index_doc.get("files") or {}).get(rel_path)
    if not isinstance(finfo, dict) or finfo.get("mtime_ns") != st.st_mtime_ns or finfo.get("size") != st.st_size:
        return None
    syms = finfo.get("symbols")
    if not isinstance(syms, list):
        return None
    if syms and not all("start_byte" in s and "end_byte" in s and "body_ast_hash" in s for s in syms if isinstance(s, dict)):
        return None
    return syms


def _resolve_symbol_via_search(ws_root: Path, symbol_name: str) -> tuple[str, str, str]:
    """Resolve an empty-path symbol query via polyglot_index search safely inside ws_root."""
    import agy_nexus.polyglot_index as pidx
    root = ws_root.resolve()
    res = pidx.polyglot_symbol_search(symbol_name, workspace=str(root), limit=10)
    resolved_ws = Path(str(res.get("workspace") or "")).resolve() if res.get("workspace") else None
    if resolved_ws != root:
        return "", "", f"Workspace search did not resolve inside {root.name} for symbol '{symbol_name}'."
    for match in res.get("matches") or []:
        rel = str(match.get("file") or "").strip().lstrip("/")
        if not rel or ".." in Path(rel).parts:
            continue
        cand = (root / rel).resolve()
        if cand != root and cand.is_relative_to(root) and cand.is_file() and not is_sensitive_filename(cand.name):
            return rel, str(match.get("name") or symbol_name), ""
    return "", "", f"Symbol '{symbol_name}' not found in workspace '{root.name}'."


def _validate_workspace_subpath(root: Path, subpath: str) -> tuple[Path | None, str, str]:
    """Validate subpath stays inside ws_root and is not a sensitive/credential file."""
    clean = re.sub(r"^file://", "", (subpath or "").strip())
    raw_p = Path(clean)
    if not clean or ".." in raw_p.parts:
        return None, "", "Access denied: path traversal outside workspace boundary."
    try:
        cand = raw_p.resolve() if raw_p.is_absolute() else (root / clean.lstrip("/")).resolve()
    except OSError as exc:
        return None, "", f"Invalid path '{subpath}': {exc}"
    if cand == root or not cand.is_relative_to(root):
        return None, "", "Access denied: path outside workspace boundary."
    rel_parts = cand.relative_to(root).parts
    if is_sensitive_filename(cand.name) or any(is_sensitive_filename(pt) for pt in rel_parts):
        return None, "", "Access denied: sensitive configuration or credential file."
    rel_str = str(cand.relative_to(root)).replace("\\", "/")
    if not cand.is_file():
        return None, rel_str, f"File not found: {subpath}"
    return cand, rel_str, ""


def read_workspace_symbol_slice(ws_root: Path, file_subpath: str, symbol: str = "", include_outline_on_missing: bool = True) -> dict[str, Any]:
    """Read an O(1) byte-sliced symbol (<2 KB) using fresh index cache or single-file outline fallback."""
    clean_subpath, clean_sym = parse_symbol_selector(file_subpath, symbol)
    if not clean_sym:
        return {"ok": False, "mode": "polyglot_symbol", "error": "Symbol name is required."}
    root = Path(ws_root).resolve()
    blocked_roots = {Path("/").resolve(), Path.home().resolve()} | get_umbrella_roots()
    if not root.is_dir() or root in blocked_roots:
        return {"ok": False, "mode": "polyglot_symbol", "error": f"Invalid or umbrella workspace root: {ws_root}"}
    resolved_from_search = False
    if not clean_subpath:
        clean_subpath, matched_name, search_err = _resolve_symbol_via_search(root, clean_sym)
        if search_err:
            return {"ok": False, "mode": "polyglot_symbol", "symbol": clean_sym, "error": search_err}
        clean_sym, resolved_from_search = matched_name or clean_sym, True
    cand, rel_path, err_msg = _validate_workspace_subpath(root, clean_subpath)
    if cand is None:
        out_err: dict[str, Any] = {"ok": False, "mode": "polyglot_symbol", "symbol": clean_sym, "error": err_msg}
        if rel_path:
            out_err["file"] = rel_path
        return out_err
    symbols = _lookup_fresh_cached_symbols(root, rel_path, cand.stat())
    cache_hit = symbols is not None
    ol_doc: dict[str, Any] | None = None
    if symbols is None:
        from agy_nexus.polyglot_outline import build_polyglot_outline
        ol_doc = build_polyglot_outline(cand, ws_root=None, max_chars=2400, include_callers=False)
        symbols = ol_doc.get("symbol_items") or []
    entry = match_symbol_entry(symbols, clean_sym)
    if entry is None:
        miss: dict[str, Any] = {"ok": False, "mode": "polyglot_symbol", "file": rel_path, "path": str(cand), "symbol": clean_sym, "symbol_uri": f"symbol:{rel_path}#{clean_sym}", "error": f"Symbol '{clean_sym}' not found in {rel_path}.", "candidate_symbols": suggest_symbol_names(symbols, clean_sym, limit=8)}
        if include_outline_on_missing:
            if ol_doc is None:
                from agy_nexus.polyglot_outline import build_polyglot_outline
                ol_doc = build_polyglot_outline(cand, ws_root=None, max_chars=2400, include_callers=False)
            miss["outline"] = str(ol_doc.get("formatted_outline") or "")
        return miss
    sliced = slice_symbol_from_file(cand, entry, rel_path=rel_path, max_chars=1850)
    sliced["symbol_uri"] = f"symbol:{rel_path}#{str(entry.get('name') or clean_sym)}"
    sliced["cache_hit"] = cache_hit
    if resolved_from_search:
        sliced["resolved_from_search"] = True
    return sliced


def resolve_workspace_symbol_entry(
    raw_sub: str, sel_path: str, sel_sym: str, search_roots: list[Path] | tuple[Path, ...],
    allowed: tuple[Path, ...], repo_prefix: str = "", strict_scope: bool = False,
) -> dict[str, Any]:
    """Route symbol selectors from workspace file reader across allowed search roots."""
    resolved_allowed = tuple(a.resolve() for a in allowed if a)
    cand_roots: list[Path] = []
    if repo_prefix:
        pfx_name = repo_prefix.split(" ")[0]
        if strict_scope:
            cand_roots = [r.resolve() for r in search_roots if r.is_dir() and r.resolve().name.lower() == pfx_name.lower()]
        else:
            for host_dir in (*get_workspace_pillar_roots(), AGY_GITLAB_DIR):
                rp = (host_dir / pfx_name).resolve()
                if rp.is_dir() and rp not in cand_roots:
                    cand_roots.append(rp)
    else:
        cand_roots = [r.resolve() for r in search_roots if r.is_dir()]
    allowed_roots = [r for r in cand_roots if _is_within_scoped_roots(r, resolved_allowed)]
    if not allowed_roots:
        msg = "Access denied: path outside authorized workspace boundaries."
        return _lease_mismatch(raw_sub, msg) if strict_scope else {"requested": raw_sub, "ok": False, "mode": "polyglot_symbol", "error": msg}
    first_missing: dict[str, Any] | None = None
    for root in allowed_roots:
        probes = [sel_path, sel_path[len(root.name) + 1:]] if sel_path and sel_path.startswith(f"{root.name}/") else [sel_path]
        for probe in probes:
            res = read_workspace_symbol_slice(root, probe, symbol=sel_sym)
            res["requested"] = raw_sub or sel_sym
            if strict_scope and res.get("path") and not _is_within_scoped_roots(Path(str(res["path"])), resolved_allowed):
                return _lease_mismatch(raw_sub, "Access denied: symbol target outside leased workspace boundaries.")
            if strict_scope and not res.get("ok") and "Access denied" in str(res.get("error") or ""):
                res["status"] = "LEASE_SCOPE_MISMATCH"
                return res
            if res.get("ok") or not str(res.get("error") or "").startswith("File not found:"):
                return res
            if first_missing is None:
                first_missing = res
    return first_missing or {"requested": raw_sub, "ok": False, "mode": "polyglot_symbol", "error": f"File not found: {sel_path}"}


def _check_strict_prefix(raw_sub: str, cleaned: str, ws: Path, session_dir: Path | None, resolved_roots: tuple[Path, ...]) -> tuple[bool, dict[str, Any] | None]:
    """Validate `brain:` and `outline:` targets against scoped_roots when strict_scope=True."""
    low = cleaned.lower()
    if low.startswith("outline:"):
        inner = re.sub(r"^file:(?://)?", "", re.sub(r"#L\d+(?:-L?\d+)?$|:\d+(?:-\d+)?$", "", cleaned[8:].strip()), flags=re.IGNORECASE).strip()
        if inner.lower().startswith(("telemetry:", "polyglot:", "praxis:", "brain:", "transcript:", "workflow:", "symbol:")):
            return False, None
        if not inner or ".." in Path(inner.replace("\\", "/")).parts:
            return True, _lease_mismatch(raw_sub, f"Outline target '{raw_sub}' is outside leased scope.")
        cand = Path(inner).resolve() if Path(inner).is_absolute() else (ws.resolve() / inner.lstrip("/")).resolve()
        if not _is_within_scoped_roots(cand, resolved_roots):
            return True, _lease_mismatch(raw_sub, f"Outline path '{cand}' is outside leased scope.")
        return True, None
    if low.startswith("brain:"):
        b_clean = re.sub(r"#L\d+(?:-L?\d+)?$|:\d+(?:-\d+)?$", "", cleaned).strip()
        b_path, b_err = resolve_brain_uri_path(b_clean, session_dir, strict_session_dir=True)
        if b_path is None:
            return True, _lease_mismatch(raw_sub, b_err or f"Access denied outside scoped session brain directory: {raw_sub}")
        if not _is_within_scoped_roots(b_path, resolved_roots):
            return True, _lease_mismatch(raw_sub, f"Brain path '{b_path}' is outside leased scope.")
        return True, None
    return False, None


def resolve_virtual_uri_entry(
    raw_sub: str, ws: Path, session_dir: Path | None, per_file_cap: int,
    start_line: int = 0, end_line: int = 0, in_start: int = 0, in_end: int = 0, in_center: int = 0,
    strict_scope: bool = False, scoped_roots: tuple[Path, ...] = (), read_only_state: bool = False,
    project_id: str = "", lease_scope: str = "",
) -> dict[str, Any] | None:
    """Resolve `transcript:*`, `telemetry:*`, `polyglot:*`, or `symbol:*` virtual URIs into sliced payloads."""
    _ = read_only_state  # Explicit contract flag: virtual URI resolvers perform zero SESSION_STATE mutations.
    cleaned = raw_sub.strip()
    resolved_roots = tuple(r.resolve() for r in scoped_roots if r) if strict_scope else ()
    if strict_scope:
        handled, err_res = _check_strict_prefix(raw_sub, cleaned, ws, session_dir, resolved_roots)
        if handled:
            return err_res
        if cleaned.lower().startswith("outline:"):
            cleaned = cleaned[8:].strip()
    m = re.match(r"^(transcript|telemetry|polyglot|praxis|workflow|symbol):(.*)$", cleaned, flags=re.IGNORECASE)
    if not m:
        return None
    scheme, rest_raw = m.group(1).lower(), m.group(2).strip()
    if strict_scope and scheme == "telemetry":
        return _lease_mismatch(raw_sub, f"Virtual URI '{scheme}:*' is not allowed under scoped lease.")
    if strict_scope and scheme in ("polyglot", "praxis") and not _is_within_scoped_roots(ws, resolved_roots):
        return _lease_mismatch(raw_sub, f"Workspace '{ws}' is outside leased scope.")
    if scheme == "symbol" or (scheme in ("polyglot", "praxis") and rest_raw.lower().startswith("symbol:")):
        if strict_scope and not _is_within_scoped_roots(ws, resolved_roots):
            return _lease_mismatch(raw_sub, f"Workspace '{ws}' is outside leased scope.")
        res = read_workspace_symbol_slice(ws, cleaned)
        res["requested"] = raw_sub
        if strict_scope and res.get("path") and not _is_within_scoped_roots(Path(str(res["path"])), resolved_roots):
            return _lease_mismatch(raw_sub, f"Symbol path '{res['path']}' is outside leased scope.")
        if strict_scope and not res.get("ok") and "Access denied" in str(res.get("error") or ""):
            res["status"] = "LEASE_SCOPE_MISMATCH"
        return scrub_nxl_tokens(res)
    rest_clean = re.sub(r":\d+-\d+$", "", rest_raw) if (in_start > 0 or in_end > 0) else (re.sub(r":\d+$", "", rest_raw) if (in_center > 0 and scheme == "transcript" and not re.match(r"^(?:step|turn):\d+$", rest_raw, flags=re.I)) else rest_raw)
    if scheme == "workflow":
        if strict_scope and not _is_within_scoped_roots(ws, resolved_roots):
            return _lease_mismatch(raw_sub, f"Workspace '{ws}' is outside leased scope.")
        from agy_nexus.workflow_baseline import discover_project_workflows, format_workflow_baseline_for_wire
        wf = discover_project_workflows(ws)
        if strict_scope and wf.get("found") and wf.get("source_file") and not _is_within_scoped_roots(ws.resolve() / str(wf["source_file"]), resolved_roots):
            return _lease_mismatch(raw_sub, f"Workflow source '{wf['source_file']}' is outside leased scope.")
        text = format_workflow_baseline_for_wire(wf, max_chars=per_file_cap)
        src_path = f"virtual://workflow/{wf.get('source_file', 'baseline')}" if wf.get("found") else "virtual://workflow/not_found"
    elif scheme == "transcript":
        if strict_scope and (not session_dir or not _is_within_scoped_roots(session_dir, resolved_roots)):
            return _lease_mismatch(raw_sub, "Transcript session directory is outside leased scope.")
        text, src_path = _resolve_transcript_virtual(rest_clean, session_dir)
        if not text:
            return {"requested": raw_sub, "error": src_path}
        if strict_scope and not _is_within_scoped_roots(Path(src_path), resolved_roots):
            return _lease_mismatch(raw_sub, f"Transcript path '{src_path}' is outside leased scope.")
    elif scheme == "telemetry":
        t_kind = ([p.strip() for p in rest_clean.split(":") if p.strip()] or ["stats"])[0].lower()
        if t_kind in ("export_notebook", "notebook") and lease_scope == "read_only":
            return _lease_mismatch(raw_sub, "Notebook export requires read_handoff lease scope.")
        text, src_path = _resolve_telemetry_virtual(rest_clean, session_dir, project_id=project_id)
        if not text:
            return {"requested": raw_sub, "error": src_path}
    elif rest_clean.lower().startswith("handoff"):
        import agy_nexus.config as cfg
        from agy_nexus.handoff_queue import list_handoff_tickets
        sub_arg = rest_clean.split(":", 1)[1].strip() if ":" in rest_clean else ""
        if strict_scope and sub_arg.lower() in ("all", "*"):
            return _lease_mismatch(raw_sub, "Cross-project handoff:all is not allowed under scoped lease.")
        res = list_handoff_tickets(cfg.AGY_BG_DIR, workspace=str(ws), limit=30) if strict_scope else (list_handoff_tickets(cfg.AGY_BG_DIR, limit=30) if sub_arg.lower() in ("all", "*") else (list_handoff_tickets(cfg.AGY_BG_DIR, repo_slug=sub_arg, limit=30) if sub_arg else list_handoff_tickets(cfg.AGY_BG_DIR, workspace=str(ws), limit=30)))
        if strict_scope and isinstance(res, dict):
            res.pop("other_workspaces_staged", None)
        text, src_path = json.dumps(res, indent=2), f"virtual://praxis/handoffs/{sub_arg or ws.name}"
    else:
        from agy_nexus.polyglot_index import polyglot_repo_map, polyglot_symbol_search
        try:
            if rest_clean.lower().startswith("search:"):
                q = rest_clean.split(":", 1)[1].strip()
                res = polyglot_symbol_search(q, workspace=str(ws), limit=30, strict_explicit=True)
                text, src_path = json.dumps(res, indent=2), f"virtual://{scheme}/search/{q}"
            else:
                pfx = rest_clean.split(":", 1)[1].strip() if rest_clean.lower().startswith("map:") else ("" if rest_clean.lower() in ("", "map") else rest_clean)
                res = polyglot_repo_map(workspace=str(ws), path_prefix=pfx, limit=120, strict_explicit=True)
                text, src_path = str(res.get("formatted_map") or json.dumps(res, indent=2)), f"virtual://{scheme}/map/{pfx}"
        except (PermissionError, ValueError) as exc:
            return _lease_mismatch(raw_sub, str(exc))
        res_ws = str(res.get("workspace") or "").strip() if isinstance(res, dict) else ""
        if not res_ws or Path(res_ws).resolve() != ws.resolve():
            return _lease_mismatch(raw_sub, "Access denied: polyglot workspace outside leased scope.")
    text = scrub_nxl_text(text)
    is_t_step = scheme == "transcript" and bool(re.match(r"^(?:step|turn):\d+$", rest_raw, flags=re.I))
    slice_meta = slice_file_content(full_text=text, clean_path=f"{scheme}:{rest_clean}" if rest_clean else f"{scheme}:latest", per_file_cap=per_file_cap, explicit_start_line=start_line, explicit_end_line=end_line, inline_start_line=0 if is_t_step else in_start, inline_end_line=in_end, center_line=0 if is_t_step else in_center)
    slice_meta.pop("modularity_advisory", None)
    return {"requested": raw_sub, "path": src_path, "mode": f"virtual_{scheme}", "bytes": len(text.encode("utf-8")), **slice_meta}
