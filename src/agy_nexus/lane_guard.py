#!/usr/bin/env python3
"""agy_nexus.lane_guard — Home Lane Kickoff Guard, Canonical OAW Registry & Archived Project Filtering."""
from __future__ import annotations

import json
import os
from pathlib import Path
import posixpath
from typing import Any

import agy_nexus.config as cfg
from agy_nexus.handoff_queue_store import slugify_token

_ARCHIVE_DIR_NAMES = frozenset({"archive", "archived", ".archive"})
_ARCHIVE_MARKERS = (".archived", "ARCHIVED")
_PILLAR_ATTR_MAP = {
    "projects": "AGY_PROJECTS_DIR",
    "workbooks": "AGY_WORKBOOKS_DIR",
    "configuration": "AGY_CONFIGURATION_DIR",
}

CANONICAL_OAW_PROJECTS: dict[str, dict[str, Any]] = {
    "195ef94f-fcdf-4238-b177-bda3dc3c36d7": {
        "project_id": "195ef94f-fcdf-4238-b177-bda3dc3c36d7",
        "name": "OAW Platform",
        "slug": "oaworkbench-platform",
        "aliases": ("oaw-platform", "platform"),
    },
    "76b65c6f-aa91-4b68-bd94-8d2875323e33": {
        "project_id": "76b65c6f-aa91-4b68-bd94-8d2875323e33",
        "name": "OAW Learn",
        "slug": "oaworkbench-workspace",
        "aliases": ("open-agentic-workbench", "oaw-learn", "oaworkbench-workspace"),
    },
    "425b3677-b4f4-4249-ba16-5186ed697ad0": {
        "project_id": "425b3677-b4f4-4249-ba16-5186ed697ad0",
        "name": "OAW Research Workspace",
        "slug": "oaworkbench-research-workspace",
        "aliases": ("oaw-research", "oaworkbench-biblical-research"),
    },
    "fda07c8e-7f6a-44b9-ad8e-855dc322da2b": {
        "project_id": "fda07c8e-7f6a-44b9-ad8e-855dc322da2b",
        "name": "OAW Projects Hub",
        "slug": "FrankXLT.github.io",
        "aliases": ("oaw-projects-hub", "projects-hub"),
    },
    "a97e4c10-2600-4a91-8b2c-1e75c90a0301": {
        "project_id": "a97e4c10-2600-4a91-8b2c-1e75c90a0301",
        "name": "AGY Nexus MCP",
        "slug": "agy-nexus-mcp",
        "aliases": ("ag-bridge-mcp", "agy-nexus"),
    },
    "a97e4c10-2600-4a91-8b2c-1e75c90a0303": {
        "project_id": "a97e4c10-2600-4a91-8b2c-1e75c90a0303",
        "name": "Quiet UI Skills",
        "slug": "quiet-ui-skills",
        "aliases": ("quiet-ui",),
    },
    "beef54c5-681b-41fe-b6ae-488d01c1816d": {
        "project_id": "beef54c5-681b-41fe-b6ae-488d01c1816d",
        "name": "Advanced Network Utilities",
        "slug": "mcp-adv-netutils",
        "aliases": ("netutils", "adv-netutils"),
    },
}

CANONICAL_OAW_PROJECT_IDS: tuple[str, ...] = tuple(CANONICAL_OAW_PROJECTS.keys())


def _normalize_posix_path(path_str: str) -> str:
    """Strip file://, expand ~, normalize slashes and dot segments into a POSIX path."""
    cleaned = (path_str or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("file://"):
        cleaned = cleaned[7:]
    if cleaned.startswith("~"):
        cleaned = os.path.expanduser(cleaned)
    cleaned = cleaned.replace("\\", "/")
    norm = posixpath.normpath(cleaned)
    return "" if norm == "." else norm


def is_archived_workspace_path(path_str: str) -> bool:
    """Return True if path resides under an archive folder or contains an archive marker."""
    posix = _normalize_posix_path(path_str)
    if not posix:
        return False
    lower = posix.lower()
    parts = [part for part in lower.split("/") if part]
    if any(part in _ARCHIVE_DIR_NAMES for part in parts):
        return True
    try:
        p = Path(posix)
        if p.is_dir() and any((p / marker).exists() for marker in _ARCHIVE_MARKERS):
            return True
    except OSError:
        pass
    return False


def is_archived_project_record(data: dict[str, Any], raw_paths: list[str]) -> bool:
    """Return True if a project JSON record or all of its workspace paths are archived."""
    if data.get("archived") is True:
        return True
    status = str(data.get("status") or "").strip().lower()
    if status in ("archived", "retired"):
        return True
    name = str(data.get("name") or "").strip().lower()
    if name.startswith(("[archived]", "archived:")):
        return True
    if raw_paths and all(is_archived_workspace_path(p) for p in raw_paths):
        return True
    return False


def _extract_raw_paths(data: dict[str, Any]) -> list[str]:
    """Extract normalized workspace folder paths from a project JSON payload."""
    resources = (data.get("projectResources") or {}).get("resources") or []
    paths: list[str] = []
    for res in resources:
        if not isinstance(res, dict):
            continue
        git_folder = res.get("gitFolder") or {}
        uri = (git_folder.get("folderUri") if isinstance(git_folder, dict) else "") or res.get("folderUri") or ""
        if uri:
            cleaned = str(uri).replace("file://", "").rstrip("/")
            if cleaned:
                paths.append(cleaned)
    return paths


def _build_project_entry(pid: str, name: str, active_paths: list[str], *, require_existing_dir: bool) -> dict[str, Any]:
    """Construct standardized active project identity dictionary."""
    oaw_meta = CANONICAL_OAW_PROJECTS.get(pid)
    is_oaw = oaw_meta is not None
    if is_oaw:
        slug = str(oaw_meta["slug"])
        aliases = list(oaw_meta["aliases"])
    else:
        aliases = []
        primary = ""
        if active_paths:
            if require_existing_dir:
                primary = next((p for p in active_paths if Path(p).is_dir()), active_paths[0])
            else:
                primary = active_paths[0]
        base = Path(primary).name if primary else ""
        slug = base or slugify_token(name, fallback=slugify_token(pid, "project"))
    return {
        "project_id": pid,
        "project_name": name,
        "slug": slug,
        "tag": f"@{slug}",
        "workspace_paths": active_paths,
        "is_oaw": is_oaw,
        "aliases": aliases,
    }


def list_active_projects(config_dir: Path | None = None, *, require_existing_dir: bool = True) -> list[dict[str, Any]]:
    """Read non-archived projects from config_dir/projects/*.json."""
    proj_dir = (config_dir or cfg.AGY_CONFIG_DIR) / "projects"
    if not proj_dir.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for pfile in sorted(proj_dir.glob("*.json")):
        try:
            data = json.loads(pfile.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        pid = str(data.get("id") or pfile.stem)
        oaw_meta = CANONICAL_OAW_PROJECTS.get(pid)
        name = str(data.get("name") or (oaw_meta["name"] if oaw_meta else pid))
        raw_paths = _extract_raw_paths(data)
        if is_archived_project_record(data, raw_paths):
            continue
        active_paths = [p for p in raw_paths if not is_archived_workspace_path(p)]
        if require_existing_dir and not any(Path(p).is_dir() for p in active_paths):
            continue
        entries.append(_build_project_entry(pid, name, active_paths, require_existing_dir=require_existing_dir))
    return entries


def resolve_oaw_projects(config_dir: Path | None = None) -> list[dict[str, Any]]:
    """Return active canonical OAW projects present on disk, preserving canonical order."""
    active_by_id = {
        item["project_id"]: item
        for item in list_active_projects(config_dir=config_dir, require_existing_dir=True)
    }
    return [active_by_id[pid] for pid in CANONICAL_OAW_PROJECT_IDS if pid in active_by_id]


def _resolve_path_safe(path_str: str) -> str:
    """Resolve a path to canonical string, falling back to normalized POSIX string."""
    posix = _normalize_posix_path(path_str)
    if not posix:
        return ""
    try:
        return str(Path(posix).resolve())
    except OSError:
        return posix


def _expand_identifier_path(identifier: str) -> str:
    """Expand file://, ~/, absolute, or pillar-relative (projects|workbooks|configuration/<slug>) paths."""
    raw = (identifier or "").strip()
    if not raw:
        return ""
    if raw.startswith("file://") or raw.startswith("~/") or raw.startswith("/"):
        return _normalize_posix_path(raw)
    head, _, rest = raw.partition("/")
    attr_name = _PILLAR_ATTR_MAP.get(head.lower())
    if attr_name and rest:
        pillar_dir = getattr(cfg, attr_name, None)
        if isinstance(pillar_dir, Path):
            return _normalize_posix_path(str(pillar_dir / rest))
    return ""


def _path_match_rank(cand_norm: str, cand_res: str, ws_paths: list[str]) -> int | None:
    """Return 0 for exact path match, 1 for subpath match, or None."""
    best: int | None = None
    for pp in ws_paths:
        pp_norm = _normalize_posix_path(pp)
        pp_res = _resolve_path_safe(pp)
        if not pp_norm:
            continue
        if cand_norm == pp_norm or (cand_res and pp_res and cand_res == pp_res):
            return 0
        if cand_norm.startswith(pp_norm + "/") or (cand_res and pp_res and cand_res.startswith(pp_res + "/")):
            best = 1
    return best


def _match_in_projects(
    ident_raw: str,
    candidate_path: str,
    projects: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Match an identifier against a list of project entries in deterministic precedence order."""
    no_at = ident_raw[1:].strip() if ident_raw.startswith("@") else ident_raw
    ident_lower = no_at.lower()
    raw_lower = ident_raw.lower()

    for p in projects:
        if p["project_id"].lower() == ident_lower:
            return p
    for p in projects:
        if p["slug"].lower() == ident_lower or p["tag"].lower() == raw_lower:
            return p
    for p in projects:
        if p["project_name"].lower() == ident_lower:
            return p
    for p in projects:
        if any(a.lower() == ident_lower for a in p.get("aliases", [])):
            return p

    if candidate_path:
        cand_norm = _normalize_posix_path(candidate_path)
        cand_res = _resolve_path_safe(candidate_path)
        path_matches: list[tuple[int, int, str, dict[str, Any]]] = []
        for p in projects:
            rank = _path_match_rank(cand_norm, cand_res, p.get("workspace_paths") or [])
            if rank is not None:
                path_matches.append((rank, max(1, len(p.get("workspace_paths") or [])), p["project_name"].lower(), p))
        if path_matches:
            path_matches.sort(key=lambda item: (item[0], item[1], item[2]))
            return path_matches[0][3]

    base_matches: list[tuple[int, str, dict[str, Any]]] = []
    for p in projects:
        ws_paths = p.get("workspace_paths") or []
        if any(Path(pp).name.lower() == ident_lower for pp in ws_paths):
            base_matches.append((max(1, len(ws_paths)), p["project_name"].lower(), p))
    if base_matches:
        base_matches.sort(key=lambda item: (item[0], item[1]))
        return base_matches[0][2]
    return None


def _match_pillar_directory(ident_raw: str, candidate_path: str) -> dict[str, Any] | None:
    """Scan non-archived directories under pillar roots and return a ws:<slug> identity if matched."""
    no_at = ident_raw[1:].strip() if ident_raw.startswith("@") else ident_raw
    ident_lower = no_at.lower()
    cand_norm = _normalize_posix_path(candidate_path) if candidate_path else ""
    cand_res = _resolve_path_safe(candidate_path) if candidate_path else ""

    for root in cfg.get_workspace_pillar_roots():
        if not root.is_dir():
            continue
        try:
            subdirs = sorted(root.iterdir(), key=lambda d: d.name.lower())
        except OSError:
            continue
        for d in subdirs:
            if not d.is_dir() or d.name.startswith(".") or d.name.lower() in _ARCHIVE_DIR_NAMES:
                continue
            d_str = str(d)
            if is_archived_workspace_path(d_str):
                continue
            name_match = d.name.lower() == ident_lower or slugify_token(d.name) == ident_lower
            path_match = bool(cand_norm and _path_match_rank(cand_norm, cand_res, [d_str]) is not None)
            if name_match or path_match:
                slug = d.name
                return {
                    "project_id": f"ws:{slug}",
                    "project_name": slug,
                    "slug": slug,
                    "tag": f"@{slug}",
                    "workspace_paths": [d_str],
                    "is_oaw": False,
                    "aliases": [],
                }
    return None


def resolve_project_identity(
    identifier: str,
    *,
    config_dir: Path | None = None,
    require_existing_dir: bool = False,
) -> dict[str, Any] | None:
    """Resolve an ID, @slug/slug, name, OAW alias, or path to an active non-archived project identity."""
    ident_raw = (identifier or "").strip()
    if not ident_raw:
        return None
    candidate_path = _expand_identifier_path(ident_raw)
    if candidate_path and is_archived_workspace_path(candidate_path):
        return None
    if is_archived_workspace_path(ident_raw):
        return None

    active_projects = list_active_projects(config_dir=config_dir, require_existing_dir=True)
    matched = _match_in_projects(ident_raw, candidate_path, active_projects)
    if matched is not None:
        return matched

    if not require_existing_dir:
        all_projects = list_active_projects(config_dir=config_dir, require_existing_dir=False)
        matched = _match_in_projects(ident_raw, candidate_path, all_projects)
        if matched is not None:
            return matched

    return _match_pillar_directory(ident_raw, candidate_path)


def _is_same_lane(
    caller_info: dict[str, Any] | None,
    target_info: dict[str, Any] | None,
    target_pid: str,
    target_slug: str,
    target_ws: str,
) -> bool:
    """Return True only when caller_info resolved and matches the target lane."""
    if caller_info is None:
        return False
    c_pid = str(caller_info.get("project_id") or "").strip()
    t_pid = str((target_info or {}).get("project_id") or target_pid or "").strip()
    if c_pid and t_pid and not c_pid.startswith("ws:") and not t_pid.startswith("ws:"):
        return c_pid.lower() == t_pid.lower()

    c_paths = {_resolve_path_safe(p) for p in (caller_info.get("workspace_paths") or []) if p and not is_archived_workspace_path(p)}
    raw_t_paths = (target_info or {}).get("workspace_paths") or ([target_ws] if (target_ws or "").strip() else [])
    t_paths = {_resolve_path_safe(p) for p in raw_t_paths if p and not is_archived_workspace_path(p)}
    if c_paths and t_paths:
        return bool(c_paths & t_paths)

    c_slug = str(caller_info.get("slug") or "").strip().lower()
    t_slug = str((target_info or {}).get("slug") or target_slug or "").strip().lower()
    return bool(c_slug and t_slug and c_slug == t_slug)


def enforce_home_lane_handoff_guard(
    caller_project: str,
    target_pid: str,
    target_pname: str,
    target_slug: str,
    resume_headless: bool,
    allow_chained_publish: bool,
    *,
    target_ws: str = "",
    config_dir: Path | None = None,
) -> dict[str, Any]:
    """Enforce home-lane isolation: block cross-lane headless execution and disable chained publish on cross-lane staging."""
    caller_raw = (caller_project or "").strip()
    if not caller_raw:
        return {"ok": True, "cross_lane": False, "allow_chained_publish": bool(allow_chained_publish)}

    caller_info = resolve_project_identity(caller_raw, config_dir=config_dir, require_existing_dir=False)
    caller_pid_val = str(caller_info["project_id"]) if caller_info else caller_raw
    caller_name_val = str(caller_info["project_name"]) if caller_info else caller_raw
    if (target_ws or "").strip() and is_archived_workspace_path(target_ws):
        arch_name = str((target_pname or target_slug or target_ws).strip())
        if resume_headless:
            return {
                "ok": False, "status": "CROSS_LANE_EXECUTION_BLOCKED", "cross_lane": True, "allow_chained_publish": False,
                "caller_project": caller_pid_val, "caller_project_name": caller_name_val,
                "target_project": target_pid or target_ws, "target_project_name": arch_name,
                "error": f"Cross-lane headless execution blocked: archived workspace '{target_ws}' is not an active target lane for '{caller_name_val}'.",
            }
        return {"ok": True, "cross_lane": True, "allow_chained_publish": False, "caller_project": caller_pid_val, "caller_project_name": caller_name_val, "target_project": target_pid or target_ws, "target_project_name": arch_name}

    target_info: dict[str, Any] | None = None
    for cand in (target_pid, target_ws, target_slug, target_pname):
        cand_clean = (cand or "").strip()
        if cand_clean:
            target_info = resolve_project_identity(cand_clean, config_dir=config_dir, require_existing_dir=False)
            if target_info is not None:
                break

    target_pid_val = str((target_info or {}).get("project_id") or (target_pid or "").strip() or (target_slug or "").strip())
    target_name_val = str(
        (target_info or {}).get("project_name")
        or (target_pname or "").strip()
        or (target_slug or "").strip()
        or target_pid_val
    )

    same_lane = _is_same_lane(caller_info, target_info, target_pid, target_slug, target_ws)
    if same_lane:
        return {
            "ok": True,
            "cross_lane": False,
            "allow_chained_publish": bool(allow_chained_publish),
            "caller_project": caller_pid_val,
            "caller_project_name": caller_name_val,
            "target_project": target_pid_val,
            "target_project_name": target_name_val,
        }

    if resume_headless:
        return {
            "ok": False,
            "status": "CROSS_LANE_EXECUTION_BLOCKED",
            "cross_lane": True,
            "allow_chained_publish": False,
            "caller_project": caller_pid_val,
            "caller_project_name": caller_name_val,
            "target_project": target_pid_val,
            "target_project_name": target_name_val,
            "error": (
                f"Cross-lane headless execution blocked: home project '{caller_name_val}' "
                f"({caller_pid_val}) cannot start headless execution in target project "
                f"'{target_name_val}' ({target_pid_val})."
            ),
            "assistant_guidance": (
                f"Stage this handoff for '{target_name_val}' with resume_headless=False "
                f"(and allow_chained_publish=False) rather than executing cross-lane from '{caller_name_val}'."
            ),
        }

    return {
        "ok": True,
        "cross_lane": True,
        "allow_chained_publish": False,
        "caller_project": caller_pid_val,
        "caller_project_name": caller_name_val,
        "target_project": target_pid_val,
        "target_project_name": target_name_val,
    }
