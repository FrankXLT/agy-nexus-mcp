#!/usr/bin/env python3
"""
agy_nexus.workspace — Multi-File Reader, Virtual URI & Brain Sandboxing, and Git Helpers.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
from typing import Any
import urllib.request

import agy_nexus.config as cfg
from agy_nexus.config import AGY_BRAIN_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_GITLAB_DIR, AGY_PROJECTS_DIR, AGY_WORKSPACE_DIR, SESSION_STATE, _save_session_state, get_antigravity_config_repo, get_umbrella_roots, get_workspace_pillar_roots
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.hygiene import MAX_FILE_CHARS, MAX_FILES_PER_CALL, MAX_TOTAL_FILE_CHARS, is_sensitive_filename, parse_inline_line_spec, resolve_source_repo_root, slice_file_content
from agy_nexus.inventory import resolve_customization_file
from agy_nexus.polyglot_outline import build_file_outline
from agy_nexus.sessions import _load_projects_map
from agy_nexus.virtual_uris import parse_symbol_selector, resolve_brain_uri_path, resolve_virtual_uri_entry, resolve_workspace_symbol_entry


def _default_nexus_repo_dir() -> Path:
    for cand in (cfg.AGY_PROJECTS_DIR / "agy-nexus-mcp", cfg.AGY_GITLAB_DIR / "agy-nexus-mcp"):
        if cand.is_dir():
            return cand
    return resolve_source_repo_root(__file__) or get_antigravity_config_repo()


def _pillar_root_map() -> dict[str, Path]:
    proj_base = cfg.AGY_PROJECTS_DIR if (cfg.AGY_PROJECTS_DIR.is_dir() or cfg.AGY_WORKSPACE_DIR.is_dir()) else cfg.AGY_GITLAB_DIR
    return {"projects": proj_base, "workbooks": cfg.AGY_WORKBOOKS_DIR, "configuration": cfg.AGY_CONFIGURATION_DIR}


def _allowed_project_bases(pillars: dict[str, Path], home_roots: set[Path]) -> tuple[set[Path], set[Path]]:
    raw_bases = (*pillars.values(), *get_workspace_pillar_roots(), cfg.AGY_GITLAB_DIR, cfg.AGY_GITLAB_DIR.parent / "github", Path.home() / "github", cfg.AGY_DATA_DIR / "worktrees")
    resolved_home = {h.resolve() for h in home_roots} | {Path("/")}
    umbrella_res = {u.resolve() for u in get_umbrella_roots()} | resolved_home
    bases_res = {Path(os.path.abspath(str(r))).resolve() for r in raw_bases} - resolved_home
    return bases_res, umbrella_res


def normalize_pillar_target_path(raw_input: str) -> tuple[str, str, bool]:
    """Normalize shorthand ('projects/foo', '~/projects/foo', bare 'foo', or canonical pillar paths) to (abs_path, slug, exists_on_disk). Rejects symlinks/paths outside allowed roots with ('', '', False)."""
    cleaned = _strip_ws_uri(raw_input)
    if not cleaned or any(pt in (".", "..") for pt in cleaned.split("/")):
        return "", "", False
    home_abs = Path(os.path.abspath(str(Path.home())))
    exp_str = os.path.expanduser(cleaned)
    pillars = _pillar_root_map()
    ws_owner_home = Path(os.path.abspath(str(cfg.AGY_WORKSPACE_DIR.parent)))
    home_roots = {home_abs, ws_owner_home} - {Path("/")}
    allowed_bases, umbrella_res = _allowed_project_bases(pillars, home_roots)

    def _validated(cand_path: Path, slug_override: str = "") -> tuple[str, str, bool]:
        res_p = Path(os.path.abspath(str(cand_path))).resolve()
        if res_p in umbrella_res:
            return "", "", False
        if any(res_p != base and res_p.is_relative_to(base) for base in allowed_bases):
            return str(res_p), (slug_override or res_p.name).lower(), res_p.is_dir()
        return "", "", False

    if not Path(exp_str).is_absolute():
        parts = [pt for pt in cleaned.strip("/").split("/") if pt]
        if len(parts) == 2 and parts[0].lower() in pillars:
            return _validated(pillars[parts[0].lower()] / parts[1], parts[1])
        if len(parts) == 1:
            slug = parts[0]
            for host_dir in get_workspace_pillar_roots():
                if host_dir.is_dir():
                    for entry in host_dir.iterdir():
                        if entry.is_dir() and entry.name.lower() == slug.lower():
                            v_path, v_slug, v_ok = _validated(entry, entry.name)
                            if v_path:
                                return v_path, v_slug, v_ok
            return _validated(pillars["projects"] / slug, slug)
        return "", "", False

    abs_p = Path(os.path.abspath(exp_str))
    if abs_p.parent and Path(os.path.abspath(str(abs_p.parent.parent))) in home_roots and abs_p.parent.name.lower() in pillars:
        return _validated(pillars[abs_p.parent.name.lower()] / abs_p.name, abs_p.name)

    pkg_root = resolve_source_repo_root(__file__)
    if pkg_root is not None:
        pkg_res = pkg_root.resolve()
        res_abs = abs_p.resolve()
        if res_abs == pkg_res or (pkg_res != Path("/") and res_abs.is_relative_to(pkg_res)):
            return str(res_abs), res_abs.name.lower(), res_abs.is_dir()
    return _validated(abs_p)


def _slugify_exact(val: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (val or "").strip().lower()).strip("-")


def _resolve_workspace_str(ws_input: str) -> str:
    """Resolve short repo names, exact project names, pillar shorthands, or URIs without fuzzy substring fallback to agy-nexus-mcp."""
    if not (ws_input or "").strip():
        return SESSION_STATE.get("selected_workspace") or str(_default_nexus_repo_dir())
    raw = _strip_ws_uri(ws_input)
    if not raw:
        return ""
    norm_path, norm_slug, exists_disk = normalize_pillar_target_path(raw)
    if exists_disk and norm_path:
        return norm_path
    exp_abs = Path(os.path.abspath(os.path.expanduser(raw)))
    if exp_abs.is_dir() and exp_abs.resolve() == cfg.AGY_CONFIG_DIR.resolve():
        return str(exp_abs.resolve())
    if "/" in raw:
        return norm_path

    q_lower = (norm_slug or raw.strip("/")).lower()
    default_repo = _default_nexus_repo_dir().resolve()
    if q_lower == "ag-bridge-mcp" or (q_lower == default_repo.name.lower() and not (norm_path and Path(norm_path).is_dir())):
        return str(default_repo)
    q_slug = _slugify_exact(q_lower)
    for pid, pinfo in _load_projects_map().items():
        pname = str(pinfo.get("name") or "").lower()
        p_paths = [str(x) for x in (pinfo.get("workspace_paths") or []) if x]
        if not q_lower or not p_paths:
            continue
        for pp in p_paths:
            if Path(pp).name.lower() == q_lower:
                cp = Path(pp)
                return str(cp.resolve()) if cp.is_dir() else pp
        if q_lower in (pid.lower(), pname) or (q_slug and _slugify_exact(pname) == q_slug):
            cp0 = Path(p_paths[0])
            return str(cp0.resolve()) if cp0.is_dir() else p_paths[0]

    wt_root = cfg.AGY_DATA_DIR / "worktrees"
    if wt_root.is_dir() and q_lower:
        for proj_wt in wt_root.iterdir():
            if proj_wt.is_dir() and proj_wt.name.lower() == q_lower:
                sub_wts = sorted([d for d in proj_wt.iterdir() if d.is_dir()], key=lambda x: x.stat().st_mtime, reverse=True)
                if sub_wts:
                    return str(sub_wts[0].resolve())
    return norm_path or raw


def _should_probe_customization(spec: str) -> bool:
    low = spec.lower()
    if low.startswith(("skill:", "agent:", "rule:", "global:", "workspace:")):
        return True
    return "/" not in spec and low.endswith(".md")


def _lease_scope_err(raw_sub: str, msg: str) -> dict[str, Any]:
    return {"requested": raw_sub, "ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": msg}


def _setup_read_roots(
    ws: Path, extra_workspace_uris: list[str] | None, scoped_roots: tuple[Path, ...] | None,
) -> tuple[tuple[Path, ...], tuple[Path, ...], str | None]:
    if scoped_roots is not None:
        if not ws.is_dir():
            return (), (), f"Workspace directory does not exist under scoped lease: {ws}"
        return (ws.resolve(),), tuple(p.resolve() for p in scoped_roots if p), None

    search_roots: list[Path] = []
    if ws.is_dir():
        search_roots.append(ws.resolve())
    elif (AGY_DATA_DIR / "worktrees" / ws.name).is_dir():
        sub_wts = sorted([d for d in (AGY_DATA_DIR / "worktrees" / ws.name).iterdir() if d.is_dir()], key=lambda x: x.stat().st_mtime, reverse=True)
        if sub_wts:
            search_roots.append(sub_wts[0].resolve())
    uris_source = extra_workspace_uris if extra_workspace_uris is not None else SESSION_STATE.get("selected_workspace_uris", [])
    for extra_uri in uris_source:
        clean_u = _strip_ws_uri(str(extra_uri or ""))
        if clean_u:
            ep = Path(clean_u)
            if ep.is_dir() and ep.resolve() not in search_roots:
                search_roots.append(ep.resolve())
    if not search_roots:
        pillar_roots = get_workspace_pillar_roots()
        search_roots.append(pillar_roots[0] if pillar_roots else AGY_GITLAB_DIR.resolve())

    src_repo = resolve_source_repo_root(__file__)
    allowed_set = set(get_workspace_pillar_roots()) | {
        AGY_BRAIN_DIR.resolve(), (AGY_DATA_DIR / "worktrees").resolve(),
        AGY_CONFIG_DIR.resolve(), (AGY_DATA_DIR / "builtin").resolve(),
    }
    if src_repo is not None:
        allowed_set.add(src_repo)
    return tuple(search_roots), tuple(allowed_set - {Path("/").resolve(), Path.home().resolve()}), None


def _build_file_candidates(
    cleaned: str, cleaned_no_line: str, repo_prefix: str, ws: Path, session_dir: Path | None,
    search_roots: tuple[Path, ...], allowed: tuple[Path, ...], strict_mode: bool,
) -> list[Path]:
    candidates: list[Path] = []
    probe_spec = cleaned_no_line or cleaned
    if not strict_mode and _should_probe_customization(probe_spec):
        cust_match = resolve_customization_file(probe_spec, AGY_CONFIG_DIR, AGY_DATA_DIR, ws if ws.is_dir() else None)
        if cust_match:
            candidates.append(cust_match)
    sdir_ok = bool(session_dir and session_dir.is_dir() and (not strict_mode or any(session_dir.resolve() == a or session_dir.resolve().is_relative_to(a) for a in allowed)))
    for variant in (cleaned, cleaned_no_line):
        if not variant:
            continue
        if variant.startswith("/"):
            candidates.append(Path(os.path.normpath(variant)).resolve())
            if strict_mode:
                continue
        norm_sub = os.path.normpath(variant).lstrip("/")
        is_session_artifact = norm_sub.startswith("scratch/") or norm_sub in ("task.md", "implementation_plan.md", "walkthrough.md", "gemini_research_handoff.md")
        if is_session_artifact and sdir_ok and session_dir and not repo_prefix:
            candidates.append((session_dir / norm_sub).resolve())
            if not norm_sub.startswith("scratch/"):
                candidates.append((session_dir / "scratch" / norm_sub).resolve())
        if repo_prefix and not strict_mode:
            prefix_name = repo_prefix.split(" ")[0]
            for host_dir in get_workspace_pillar_roots():
                candidates.append((host_dir / prefix_name / norm_sub).resolve())
            candidates.append((AGY_GITLAB_DIR / prefix_name / norm_sub).resolve())
        for sroot in search_roots:
            candidates.append((sroot / norm_sub).resolve())
            candidates.append((sroot / norm_sub[len("packages/"):]).resolve() if norm_sub.startswith("packages/") else (sroot / "packages" / norm_sub).resolve())
            candidates.append((sroot / "sidecars/ag-bridge-mcp" / norm_sub).resolve())
            if norm_sub.startswith("sidecars/ag-bridge-mcp/"):
                candidates.append((sroot / norm_sub[len("sidecars/ag-bridge-mcp/"):]).resolve())
            if norm_sub.startswith(f"{sroot.name}/"):
                candidates.append((sroot / norm_sub[len(sroot.name) + 1:]).resolve())
        if sdir_ok and session_dir:
            for p_cand in (session_dir / norm_sub, session_dir / "scratch" / norm_sub, session_dir / "scratch" / Path(norm_sub).name, session_dir / Path(norm_sub).name):
                candidates.append(p_cand.resolve())
        if not strict_mode:
            for host_dir in get_workspace_pillar_roots():
                candidates.append((host_dir / norm_sub).resolve())
            candidates.extend([(AGY_GITLAB_DIR / norm_sub).resolve(), (AGY_CONFIG_DIR / norm_sub).resolve()])
    return candidates


def _resolve_auto_workspace(target_path: Path, cleaned_no_line: str, search_roots: tuple[Path, ...], read_only_state: bool) -> tuple[str, Path]:
    auto_resolved_ws = ""
    if not target_path.is_file() and cleaned_no_line and not cleaned_no_line.startswith(("/", "brain:")):
        norm_rel = os.path.normpath(cleaned_no_line).lstrip("/")
        if not norm_rel.startswith(".."):
            repo_hits: list[tuple[Path, Path]] = []
            for p_root in get_workspace_pillar_roots():
                if not p_root.is_dir():
                    continue
                for rdir in sorted(p_root.iterdir()):
                    if rdir.is_dir() and not rdir.name.startswith(".") and not rdir.is_symlink():
                        for probe_rel in (norm_rel, f"packages/{norm_rel}"):
                            p_cand = (rdir / probe_rel).resolve()
                            if p_cand.is_file():
                                repo_hits.append((rdir.resolve(), p_cand))
                                break
            if len(repo_hits) == 1:
                auto_resolved_ws, target_path = str(repo_hits[0][0]), repo_hits[0][1]
                if not read_only_state:
                    SESSION_STATE["auto_resolved_calls"] = int(SESSION_STATE.get("auto_resolved_calls") or 0) + 1
                    _save_session_state()
    elif target_path.is_file():
        extracted_cand_repo: Path | None = None
        for p_root in get_workspace_pillar_roots():
            try:
                if target_path.is_relative_to(p_root) and target_path.relative_to(p_root).parts:
                    cand = (p_root / target_path.relative_to(p_root).parts[0]).resolve()
                    if cand.is_dir() and cand not in search_roots:
                        extracted_cand_repo = cand
                        break
            except Exception:
                pass
        if not extracted_cand_repo:
            try:
                ws_dir_res = AGY_WORKSPACE_DIR.resolve()
                if target_path.is_relative_to(ws_dir_res) and len(target_path.relative_to(ws_dir_res).parts) >= 2:
                    rel_parts = target_path.relative_to(ws_dir_res).parts
                    cand = (ws_dir_res / rel_parts[0] / rel_parts[1]).resolve()
                    if cand.is_dir() and cand not in search_roots:
                        extracted_cand_repo = cand
            except Exception:
                pass
        if not extracted_cand_repo:
            pkg_r = resolve_source_repo_root(__file__)
            if pkg_r is not None and target_path.is_relative_to(pkg_r) and pkg_r not in search_roots:
                extracted_cand_repo = pkg_r
        if extracted_cand_repo:
            auto_resolved_ws = str(extracted_cand_repo)
            if not read_only_state:
                SESSION_STATE["auto_resolved_calls"] = int(SESSION_STATE.get("auto_resolved_calls") or 0) + 1
                _save_session_state()
    return auto_resolved_ws, target_path


def _read_resolved_target(
    raw_sub: str, target_path: Path, cleaned_no_line: str, outline_only: bool, allowed: tuple[Path, ...],
    search_roots: tuple[Path, ...], per_file_cap: int, remaining_total_chars: int,
    start_line: int, end_line: int, in_start: int, in_end: int, in_center: int,
    auto_resolved_ws: str, strict_mode: bool,
) -> tuple[dict[str, Any], int]:
    res_target = target_path.resolve()
    in_allowed = any(res_target == a or res_target.is_relative_to(a) for a in allowed)
    if is_sensitive_filename(target_path.name) or is_sensitive_filename(res_target.name) or not in_allowed:
        msg = "Access denied: path outside authorized workspace boundaries."
        return (_lease_scope_err(raw_sub, msg) if strict_mode else {"requested": raw_sub, "error": msg}), 0
    if target_path.is_file():
        try:
            full_text = target_path.read_text(encoding="utf-8", errors="replace")
            if outline_only:
                ol = build_file_outline(target_path, full_text, ws_root=search_roots[0], max_chars=min(3800, max(500, remaining_total_chars)), include_callers=True)
                compact_ol = {k: v for k, v in ol.items() if k not in ("symbol_items", "formatted_outline")}
                ol_txt = str(ol.get("formatted_outline") or "")
                consumed = len(ol_txt) + len(json.dumps(compact_ol, separators=(",", ":")))
                entry_obj: dict[str, Any] = {"requested": raw_sub, "path": str(target_path), "bytes": target_path.stat().st_size, "mode": "polyglot_outline", "total_lines": ol["total_lines"], "truncated": False, "polyglot_outline": compact_ol, "content": ol_txt}
            else:
                slice_meta = slice_file_content(full_text=full_text, clean_path=cleaned_no_line or target_path.name, per_file_cap=per_file_cap, explicit_start_line=start_line, explicit_end_line=end_line, inline_start_line=in_start, inline_end_line=in_end, center_line=in_center)
                consumed = len(slice_meta.get("content", ""))
                entry_obj = {"requested": raw_sub, "path": str(target_path), "bytes": target_path.stat().st_size, **slice_meta}
                if slice_meta.get("hit_char_cap") and (start_line <= 1 and end_line == 0 and in_start <= 1 and in_end == 0 and in_center == 0) and (remaining_total_chars - consumed) >= 1000:
                    ol_trunc = build_file_outline(target_path, full_text, ws_root=search_roots[0], max_chars=1200, include_callers=False)
                    entry_obj["polyglot_outline"] = {k: v for k, v in ol_trunc.items() if k not in ("symbol_items", "formatted_outline")}
                    consumed += len(json.dumps(entry_obj["polyglot_outline"], separators=(",", ":")))
            if auto_resolved_ws:
                entry_obj["auto_resolved_workspace"] = auto_resolved_ws
            return entry_obj, consumed
        except Exception as e:
            return {"requested": raw_sub, "error": f"Error reading file: {e}"}, 0

    nearby: list[str] = []
    try:
        base_root = search_roots[0]
        cur_dir = (base_root / os.path.normpath(cleaned_no_line).lstrip("/")).resolve().parent
        while cur_dir != base_root and not cur_dir.is_dir() and cur_dir.is_relative_to(base_root):
            cur_dir = cur_dir.parent
        if cur_dir.is_dir() and cur_dir.is_relative_to(base_root):
            for p_item in sorted(cur_dir.rglob("*")):
                if p_item.is_file() and ".git" not in p_item.parts and "node_modules" not in p_item.parts:
                    if not strict_mode or any(p_item.resolve().is_relative_to(a) for a in allowed):
                        nearby.append(str(p_item.relative_to(base_root)))
                    if len(nearby) >= 15:
                        break
    except Exception:
        pass
    err_entry: dict[str, Any] = {"requested": raw_sub, "error": f"File not found: {raw_sub}"}
    if nearby:
        err_entry["existing_files_in_parent"] = nearby
    return err_entry, 0


def _read_single_workspace_entry(
    raw_sub: str, ws: Path, session_dir: Path | None, search_roots: tuple[Path, ...], allowed: tuple[Path, ...],
    allowed_names: set[str], sym_param: str, per_file_cap: int, remaining_total_chars: int,
    start_line: int, end_line: int, strict_mode: bool, ro_state: bool,
) -> tuple[dict[str, Any], int, str]:
    cleaned = re.sub(r"^file:(?://)?", "", raw_sub.strip(), flags=re.I)
    outline_only = cleaned.lower().startswith("outline:")
    cleaned = cleaned[8:].strip() if outline_only else cleaned
    m_repo_prefix = re.match(r"^\[([^\]]+)\]\s*(.*)", cleaned)
    repo_prefix = m_repo_prefix.group(1).strip() if m_repo_prefix else ""
    if m_repo_prefix:
        cleaned = m_repo_prefix.group(2).strip()
    if cleaned.lower().startswith("outline:"):
        outline_only, cleaned = True, cleaned[8:].strip()
    cleaned_no_line, in_start, in_end, in_center = parse_inline_line_spec(cleaned)
    if strict_mode:
        probe_low = (cleaned_no_line or cleaned).lower()
        if probe_low.startswith(("skill:", "agent:", "rule:", "global:", "workspace:")):
            return _lease_scope_err(raw_sub, f"Customization URI '{raw_sub}' is not allowed under scoped lease."), 0, ""
        if repo_prefix and repo_prefix.split(" ")[0].lower() not in allowed_names:
            return _lease_scope_err(raw_sub, f"Cross-repo prefix [{repo_prefix}] is not allowed under scoped lease."), 0, ""
        if ".." in re.split(r"[/\\:]", cleaned_no_line or cleaned):
            return _lease_scope_err(raw_sub, "Access denied: path traversal outside leased workspace boundaries."), 0, ""
    if not outline_only and not re.match(r"^(?:transcript|telemetry|workflow|brain):", cleaned, flags=re.I) and not (strict_mode and re.match(r"^(?:polyglot|praxis):", cleaned, flags=re.I)):
        sel_path, sel_sym = parse_symbol_selector(cleaned_no_line if (sym_param and (in_start or in_end or in_center)) else cleaned, sym_param)
        if sel_sym:
            sym_entry = resolve_workspace_symbol_entry(raw_sub, sel_path, sel_sym, search_roots, allowed, repo_prefix, strict_scope=strict_mode)
            return sym_entry, len(str(sym_entry.get("content", ""))), ""
    virt_entry = resolve_virtual_uri_entry(
        cleaned, ws=search_roots[0], session_dir=session_dir, per_file_cap=per_file_cap,
        start_line=start_line, end_line=end_line, in_start=in_start, in_end=in_end, in_center=in_center,
        strict_scope=strict_mode, scoped_roots=allowed if strict_mode else (), read_only_state=ro_state,
    )
    if virt_entry is not None:
        virt_entry["requested"] = raw_sub
        return virt_entry, len(str(virt_entry.get("content", ""))), ""
    if (cleaned_no_line or cleaned).lower().startswith("brain:"):
        b_path, b_err = resolve_brain_uri_path(cleaned_no_line or cleaned, session_dir, strict_session_dir=strict_mode)
        if b_path is None or b_err:
            err_d = _lease_scope_err(raw_sub, b_err or f"Access denied outside scoped session brain directory: {raw_sub}") if (strict_mode and (b_path is None or "Access denied" in (b_err or ""))) else {"requested": raw_sub, "error": b_err or f"File not found: {raw_sub}"}
            return err_d, 0, ""
        if strict_mode and not any(b_path.resolve() == a or b_path.resolve().is_relative_to(a) for a in allowed):
            return _lease_scope_err(raw_sub, f"Brain path '{b_path}' is outside leased scope."), 0, ""
        candidates = [b_path]
    else:
        candidates = _build_file_candidates(cleaned, cleaned_no_line, repo_prefix, ws, session_dir, search_roots, allowed, strict_mode)
    target_path = candidates[0] if candidates else (ws / raw_sub).resolve()
    for cand in candidates:
        try:
            if cand.is_file():
                target_path = cand
                break
        except Exception:
            continue
    auto_resolved_ws = ""
    if not strict_mode:
        auto_resolved_ws, target_path = _resolve_auto_workspace(target_path, cleaned_no_line, search_roots, ro_state)
    entry_obj, consumed = _read_resolved_target(raw_sub, target_path, cleaned_no_line, outline_only, allowed, search_roots, per_file_cap, remaining_total_chars, start_line, end_line, in_start, in_end, in_center, auto_resolved_ws, strict_mode)
    return entry_obj, consumed, auto_resolved_ws


def _resolve_and_read_files(
    file_subpath_csv: str, ws: Path, session_dir: Path | None = None,
    max_chars_per_file: int = MAX_FILE_CHARS, max_total_chars: int = MAX_TOTAL_FILE_CHARS,
    start_line: int = 0, end_line: int = 0, extra_workspace_uris: list[str] | None = None,
    symbol: str = "", scoped_roots: tuple[Path, ...] | None = None, read_only_state: bool = False,
) -> dict[str, Any]:
    """Read 1..12 comma/semicolon-separated file subpaths, symbol selectors, or virtual URIs."""
    raw_items = [p.strip() for p in re.split(r"[,;\n]+", file_subpath_csv or "") if p.strip()]
    sym_param = (symbol or "").strip()
    if not raw_items:
        if not sym_param:
            return {}
        raw_items = [""]
    strict_mode = scoped_roots is not None
    ro_state = read_only_state or strict_mode
    search_roots, allowed, root_err = _setup_read_roots(ws, extra_workspace_uris, scoped_roots)
    if root_err:
        return {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": root_err}

    remaining_total_chars, files_list, top_auto_ws = max_total_chars, [], ""
    allowed_names = {r.name.lower() for r in allowed if r.name}
    for raw_sub in raw_items[:MAX_FILES_PER_CALL]:
        if remaining_total_chars < 350 and files_list:
            files_list.append({"requested": raw_sub, "truncated": True, "skipped": "wire_budget_exhausted", "content": "[skipped: batched wire budget exhausted by prior files — read separately or pass start_line/end_line]"})
            continue
        per_file_cap = min(max_chars_per_file, max(350, remaining_total_chars))
        entry_obj, consumed, auto_ws = _read_single_workspace_entry(
            raw_sub, ws, session_dir, search_roots, allowed, allowed_names, sym_param,
            per_file_cap, remaining_total_chars, start_line, end_line, strict_mode, ro_state,
        )
        if auto_ws and not top_auto_ws:
            top_auto_ws = auto_ws
        remaining_total_chars = max(0, remaining_total_chars - consumed)
        files_list.append(entry_obj)

    if len(files_list) == 1:
        return files_list[0]
    out_bundle: dict[str, Any] = {"count": len(files_list), "files": files_list}
    if top_auto_ws:
        out_bundle["auto_resolved_workspace"] = top_auto_ws
    return out_bundle


read_workspace_files = _resolve_and_read_files


def _host_git_inspect(
    ws_path: str, target_branch: str = "HEAD", include_untracked: bool = True, summary_only: bool = False, file_path: str = ""
) -> dict[str, Any]:
    """Fallback to agy-host-bridge git-inspect when a workspace or worktree parent .git lives on the host."""
    try:
        payload = {"action": "git-inspect", "workspace_path": ws_path, "target_branch": target_branch, "include_untracked": include_untracked, "summary_only": summary_only, "file_path": file_path}
        req = urllib.request.Request(cfg.AGY_HOST_BRIDGE_URL, data=json.dumps(payload).encode("utf-8"), headers=cfg.get_host_bridge_headers(), method="POST")
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(data, dict) and data.get("ok"):
                return data
    except Exception:
        pass
    return {}


def _collect_git_summary(ws_path: Path) -> dict[str, Any]:
    """Return compact branch + status_short + diff_stat + untracked_files for a workspace (with host fallback for worktrees)."""
    ws_str = str(ws_path) if ws_path else ""
    umbrella_roots = get_umbrella_roots()
    if ws_path.is_dir() and ws_path.resolve() not in umbrella_roots:
        try:
            branch_proc = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(ws_path), capture_output=True, text=True, timeout=4, check=False)
            if branch_proc.returncode == 0:
                status_proc = subprocess.run(["git", "-c", "safe.directory=*", "status", "--short"], cwd=str(ws_path), capture_output=True, text=True, timeout=4, check=False)
                stat_proc = subprocess.run(["git", "-c", "safe.directory=*", "diff", "--stat", "HEAD", "--"], cwd=str(ws_path), capture_output=True, text=True, timeout=4, check=False)
                untracked_proc = subprocess.run(["git", "-c", "safe.directory=*", "ls-files", "--others", "--exclude-standard"], cwd=str(ws_path), capture_output=True, text=True, timeout=4, check=False)
                return {
                    "current_branch": branch_proc.stdout.strip(), "status_short": status_proc.stdout.strip(),
                    "diff_stat": stat_proc.stdout.strip(),
                    "untracked_files": [ln.strip() for ln in untracked_proc.stdout.splitlines() if ln.strip()][:80],
                }
        except Exception:
            pass
    if ws_str and Path(ws_str).resolve() not in umbrella_roots:
        host_res = _host_git_inspect(ws_str, target_branch="HEAD", include_untracked=True, summary_only=True)
        if host_res:
            return {
                **{k: host_res.get(k, "") for k in ("current_branch", "status_short", "diff_stat")},
                "untracked_files": host_res.get("untracked_files", [])[:80],
            }
    return {}
