#!/usr/bin/env python3
"""
agy-nexus-mcp — Deterministic Workspace MCP Discovery & Global/Workspace Split
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
from typing import Any
from agy_nexus import config as cfg

PROJECT_CACHE_PREFIX = "project-mcps_"
_WORKSPACE_CONFIG_RELS = (".mcp.json", ".agents/mcp_config.json", ".gemini/mcp_config.json")


def read_json_dict_safe(path: Path) -> dict[str, Any] | None:
    """Read a JSON object from path, returning None on missing, invalid, or non-dict payloads."""
    try:
        res = path.resolve(strict=True)
        data = json.loads(res.read_text(encoding="utf-8", errors="replace")) if res.is_file() else None
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def confined_file(path: Path, *roots: Path) -> Path | None:
    """Resolve path strictly and return it only when it is a regular file inside all roots."""
    try:
        res = path.resolve(strict=True)
        return res if res.is_file() and all(res.is_relative_to(r.resolve()) for r in roots) else None
    except (OSError, ValueError):
        return None


def measure_cached_dir(srv_root: Path) -> tuple[int, int, int]:
    """Count .json tool schemas and sum tool/instructions bytes inside a confined cache dir."""
    tool_count, tools_bytes, instructions_bytes = 0, 0, 0
    try:
        children = list(srv_root.iterdir())
    except OSError:
        return (0, 0, 0)
    for child in children:
        if child.name.startswith("."):
            continue
        try:
            c_res = child.resolve(strict=True)
            if not c_res.is_file() or not c_res.is_relative_to(srv_root):
                continue
            f_size = int(c_res.stat().st_size)
        except OSError:
            continue
        if child.name.endswith(".json"):
            tool_count, tools_bytes = tool_count + 1, tools_bytes + f_size
        elif child.name == "instructions.md":
            instructions_bytes = f_size
    return (tool_count, tools_bytes, instructions_bytes)


def _first_override(wire_val: Any, cfg_val: Any, orig_val: Any, env_key: str) -> Path | None:
    """Return the highest-precedence runtime Path override if explicitly monkeypatched or set in env."""
    if wire_val is not None:
        return Path(wire_val).expanduser()
    if cfg_val is not None and cfg_val != orig_val:
        return Path(cfg_val).expanduser()
    return Path(v).expanduser() if (v := os.getenv(env_key, "").strip()) else None


def resolve_runtime_paths(
    base_dir: Path, *, bg_dir: Path | None = None, configured_data_dir: Path,
    orig_data_dir: Path, orig_config_dir: Path, orig_bg_dir: Path, orig_db_file: Path,
    orig_home: Path, wire_bg_override: Any = None, wire_cache_override: Any = None,
) -> dict[str, Any]:
    """Resolve mcp_cache_dir, bg_dir, config_dir, db_files, and workspace_roots with test isolation."""
    try:
        is_explicit_other = base_dir.resolve() != configured_data_dir.resolve()
        is_home_patched = Path.home() != orig_home
        is_overridden = is_explicit_other or configured_data_dir.resolve() != orig_data_dir.resolve() or is_home_patched
    except OSError:
        is_explicit_other, is_home_patched, is_overridden = True, False, True

    cache_ov = _first_override(wire_cache_override, getattr(cfg, "AGY_MCP_CACHE_DIR", None), None, "AGY_MCP_CACHE_DIR")
    mcp_cache_dir = cache_ov if cache_ov is not None else (base_dir / "mcp")
    bg_ov = _first_override(wire_bg_override, getattr(cfg, "AGY_BG_DIR", orig_bg_dir), orig_bg_dir, "AGY_BG_DIR")
    eff_bg_dir = Path(bg_dir).expanduser() if bg_dir is not None else (
        bg_ov if bg_ov is not None else ((cb if (cb := base_dir / "sidecar_data/ag-bridge-bg").is_dir() else None) if is_overridden else Path(orig_bg_dir).expanduser())
    )
    cfg_ov = _first_override(None, getattr(cfg, "AGY_CONFIG_DIR", orig_config_dir), orig_config_dir, "AGY_CONFIG_DIR")
    eff_cfg_dir = cfg_ov if (cfg_ov is not None and not is_explicit_other) else (
        base_dir.parent / "config" if (base_dir.parent / "config").is_dir() else (
            Path.home() / ".gemini/config" if is_home_patched else (Path(orig_config_dir).expanduser() if not is_overridden else None)
        )
    )
    db_ov = _first_override(None, getattr(cfg, "AGY_DB_FILE", orig_db_file), orig_db_file, "AGY_DB_FILE")
    gs_vscdb = Path.home() / ".config/Antigravity/User/globalStorage/state.vscdb"
    cands = [base_dir / "conversation_summaries.db", base_dir / "state.vscdb", *([gs_vscdb] if is_home_patched else [])] if is_overridden else [Path(orig_db_file).expanduser(), base_dir / "state.vscdb", gs_vscdb]
    db_files = list(dict.fromkeys([db_ov] if db_ov is not None else [p for p in cands if p.is_file()]))

    ws_roots: list[Path] = []
    if not is_overridden:
        ws_roots = cfg.get_workspace_pillar_roots()
    elif is_home_patched and (aw := Path.home() / "agentic_workspace").is_dir():
        ws_roots = [p for p in (aw / "projects", aw / "workbooks", aw / "configuration") if p.is_dir()]
    elif env_ws := os.getenv("AGY_WORKSPACE_DIR", "").strip():
        ew = Path(env_ws).expanduser()
        ws_roots = [p for p in (ew / "projects", ew / "workbooks", ew / "configuration", ew) if p.is_dir()]
    return {"mcp_cache_dir": mcp_cache_dir, "bg_dir": eff_bg_dir, "config_dir": eff_cfg_dir, "db_files": db_files, "workspace_roots": ws_roots, "worktrees_dir": base_dir / "worktrees", "is_overridden": is_overridden}


def _strip_uri_to_path(raw: str) -> Path | None:
    """Normalize a file:// URI or filesystem path into a resolved directory Path if it exists."""
    text = (raw or "").strip()
    text = text[7:] if text.startswith("file://") else text
    if not text:
        return None
    try:
        p = Path(text.rstrip("/") or "/").expanduser().resolve(strict=True)
        return p if p.is_dir() else None
    except (OSError, ValueError):
        return None


def _extract_ws_entries(obj: dict[str, Any], pid_hint: str, out: list[Path], ws_pids: dict[str, set[str]]) -> None:
    """Extract workspace paths and project_id associations from a project metadata dict."""
    pid = str(obj.get("project_id") or obj.get("id") or pid_hint or "").strip()
    cands = [obj[k] for k in ("workspace_path", "path", "root", "folder", "folderUri") if isinstance(obj.get(k), str)]
    for k in ("workspace_paths", "workspace_uris", "paths", "roots"):
        if isinstance(val := obj.get(k), list):
            cands.extend(str(x) for x in val if isinstance(x, str))
    for res in ((obj.get("projectResources") or {}).get("resources") or []):
        if isinstance(res, dict) and isinstance(uri := (((res.get("gitFolder") or {}) if isinstance(res.get("gitFolder"), dict) else {}).get("folderUri") or res.get("folderUri") or ""), str) and uri:
            cands.append(uri)
    for raw in cands:
        if p := _strip_uri_to_path(raw):
            out.append(p)
            if pid:
                ws_pids.setdefault(str(p), set()).add(pid)


def _discover_from_projects_json(bg_dir: Path | None, ws_pids: dict[str, set[str]]) -> list[Path]:
    """Read registered project paths from AGY_BG_DIR/projects.json (dict or list schema)."""
    out: list[Path] = []
    if bg_dir is None or not (pfile := confined_file(bg_dir / "projects.json", bg_dir)):
        return out
    try:
        raw = json.loads(pfile.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return out
    items: list[Any] = raw["projects"] if isinstance(raw, dict) and isinstance(raw.get("projects"), list) else (raw if isinstance(raw, list) else [])
    for item in items:
        if isinstance(item, dict):
            _extract_ws_entries(item, "", out, ws_pids)
        elif isinstance(item, str) and (p := _strip_uri_to_path(item)):
            out.append(p)
    if isinstance(raw, dict) and not isinstance(raw.get("projects"), list):
        for key, val in raw.items():
            if isinstance(val, dict):
                _extract_ws_entries(val, str(key), out, ws_pids)
            elif isinstance(val, str) and (p := _strip_uri_to_path(val)):
                out.append(p)
                ws_pids.setdefault(str(p), set()).add(str(key))
    return out


def _discover_from_sqlite(db_files: list[Path], ws_pids: dict[str, set[str]]) -> list[Path]:
    """Query conversation_summaries.workspace_uris read-only from SQLite DBs."""
    out: list[Path] = []
    for db_path in db_files:
        if not db_path.is_file():
            continue
        try:
            with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as con:
                try:
                    rows = con.execute("SELECT DISTINCT workspace_uris, project_id FROM conversation_summaries WHERE workspace_uris IS NOT NULL AND workspace_uris != '' LIMIT 500").fetchall()
                except sqlite3.Error:
                    rows = [(r[0], "") for r in con.execute("SELECT DISTINCT workspace_uris FROM conversation_summaries WHERE workspace_uris IS NOT NULL AND workspace_uris != '' LIMIT 500").fetchall()]
        except sqlite3.Error:
            continue
        for raw_uris, pid in rows:
            try:
                uris = json.loads(raw_uris) if isinstance(raw_uris, str) and raw_uris.strip().startswith("[") else [raw_uris]
            except ValueError:
                continue
            for u in (uris if isinstance(uris, list) else ()):
                if isinstance(u, str) and (p := _strip_uri_to_path(u)):
                    out.append(p)
                    if pid and str(pid).strip():
                        ws_pids.setdefault(str(p), set()).add(str(pid).strip())
    return out


def discover_workspace_paths(paths_ctx: dict[str, Any]) -> tuple[list[Path], dict[str, set[str]]]:
    """Discover deduplicated workspace directory paths and their project_ids."""
    ws_pids: dict[str, set[str]] = {}
    candidates = _discover_from_projects_json(paths_ctx.get("bg_dir"), ws_pids)
    if (cfg_dir := paths_ctx.get("config_dir")) is not None and (proj_dir := cfg_dir / "projects").is_dir():
        for pfile in sorted(proj_dir.glob("*.json")):
            if confined_file(pfile, proj_dir) and (data := read_json_dict_safe(pfile)) and not (data.get("archived") or data.get("isArchived")):
                _extract_ws_entries(data, pfile.stem, candidates, ws_pids)
    candidates.extend(_discover_from_sqlite(paths_ctx.get("db_files") or [], ws_pids))
    for root in paths_ctx.get("workspace_roots") or []:
        try:
            candidates.extend(c.resolve() for c in sorted(root.iterdir(), key=lambda p: p.name) if not c.name.startswith(".") and c.is_dir())
        except OSError:
            continue
    wt_dir = paths_ctx.get("worktrees_dir").resolve() if paths_ctx.get("worktrees_dir") else None
    umbrella = {Path.home().resolve()} | (set() if paths_ctx.get("is_overridden") else cfg.get_umbrella_roots()) | {r.resolve() for r in (paths_ctx.get("workspace_roots") or [])}
    deduped, seen = [], set()
    for p in candidates:
        try:
            res = p.resolve(strict=True)
        except OSError:
            continue
        if res.is_dir() and res not in umbrella and not (wt_dir and res.is_relative_to(wt_dir)) and (key := str(res)) not in seen:
            seen.add(key); deduped.append(res)
    return deduped, ws_pids


def scan_workspace_mcp_configs(workspace_paths: list[Path], ws_pids: dict[str, set[str]]) -> dict[str, dict[str, Any]]:
    """Inspect .mcp.json, .agents/mcp_config.json, and .gemini/mcp_config.json across workspaces."""
    ws_map: dict[str, dict[str, Any]] = {}
    for ws_root in workspace_paths:
        ws_str, ws_name, pids = str(ws_root), ws_root.name, sorted(ws_pids.get(str(ws_root), set()))
        for rel in _WORKSPACE_CONFIG_RELS:
            cfg_file = confined_file(ws_root / rel, ws_root)
            doc = read_json_dict_safe(cfg_file) if cfg_file else None
            if not isinstance(srv_map := (doc.get("mcpServers") if doc else None), dict):
                continue
            for raw_name, meta in srv_map.items():
                if not (name := str(raw_name).strip()):
                    continue
                is_off = isinstance(meta, dict) and (bool(meta.get("disabled")) or meta.get("enabled") is False)
                cfg_bytes = len(json.dumps({name: meta}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) if isinstance(meta, dict) else 0
                rec = ws_map.setdefault(name, {"workspaces": [], "workspace_names": [], "project_ids": set(), "config_bytes": 0, "has_enabled": False, "has_disabled": False})
                if is_off:
                    rec["has_disabled"] = True
                    continue
                rec["has_enabled"] = True
                if ws_str not in rec["workspaces"]:
                    rec["workspaces"].append(ws_str)
                    rec["workspace_names"].append(ws_name)
                rec["project_ids"].update(pids)
                rec["config_bytes"] = max(int(rec["config_bytes"]), cfg_bytes)
    return ws_map


def _normalize_row(name: str, item: dict[str, Any], scope: str, ws_meta: dict[str, Any] | None) -> dict[str, Any]:
    """Build a normalized deterministic mcp_servers row dict without token estimates."""
    tc, s_bytes, inst_bytes = int(item.get("tool_count", 0)), int(item.get("schema_bytes", 0)), int(item.get("instructions_bytes", 0))
    tl_bytes, wm = int(item.get("tools_list_bytes", max(0, s_bytes - inst_bytes))), (ws_meta or {})
    row: dict[str, Any] = {
        "server": name, "scope": scope, "workspaces": list(wm.get("workspaces") or []),
        "workspace_names": list(wm.get("workspace_names") or []), "project_ids": sorted(wm.get("project_ids") or ()),
        "tool_count": tc, "tools_list_bytes": tl_bytes, "schema_bytes": s_bytes, "schema_kb": round(s_bytes / 1024.0, 1),
        "instructions_bytes": inst_bytes, "avg_bytes_per_tool": round(tl_bytes / tc, 1) if tc else 0.0,
        "schema_source": str(item.get("schema_source") or "cached_mcp_dir"),
        "enabled": not bool(item.get("disabled_in_config")) and bool(item.get("enabled", True)),
    }
    if "tools_json_bytes" in item:
        row["tools_json_bytes"] = int(item["tools_json_bytes"])
    row.update({f: True for f in ("measured_runtime", "disabled_in_config") if item.get(f)})
    return row


def _scope_summary(rows: list[dict[str, Any]], scope: str) -> dict[str, Any]:
    """Compute server_count, tool_count, schema_bytes, and schema_kb for one scope."""
    sub = [r for r in rows if r["scope"] == scope]
    sb = sum(r["schema_bytes"] for r in sub)
    return {"server_count": len(sub), "tool_count": sum(r["tool_count"] for r in sub), "schema_bytes": sb, "schema_kb": round(sb / 1024.0, 1)}


def merge_workspace_mcps_and_summarize(
    servers_map: dict[str, dict[str, Any]], project_cache: dict[str, dict[str, Any]], unscoped_cache: dict[str, dict[str, Any]],
    ws_configs: dict[str, dict[str, Any]], filter_ctx: dict[str, Any], global_config_bytes: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Merge global and workspace MCPs without double-counting and return sorted rows plus scope summaries."""
    for g_name in sorted(filter_ctx.get("configured_servers") or ()):
        if g_name not in servers_map:
            cb = int(global_config_bytes.get(g_name, 0))
            servers_map[g_name] = {"server": g_name, "tool_count": 0, "tools_list_bytes": 0, "schema_bytes": cb, "instructions_bytes": 0, "schema_source": "global_config"}
    rows = [
        _normalize_row(n, item, "global", ws_configs.get(n) if ws_configs.get(n, {}).get("has_enabled") else None)
        for n, item in servers_map.items()
    ]
    ws_candidates = {n for n, m in ws_configs.items() if m.get("has_enabled")} | set(project_cache.keys())
    for srv_name in sorted(ws_candidates - set(servers_map.keys())):
        ws_meta = ws_configs.get(srv_name) or {}
        if ws_meta and not ws_meta.get("has_enabled"):
            continue
        if not ws_meta and srv_name in filter_ctx.get("disabled_servers", set()):
            continue
        item = dict(project_cache[srv_name]) if srv_name in project_cache else (
            dict(unscoped_cache[srv_name]) if srv_name in unscoped_cache else {
                "server": srv_name, "tool_count": 0, "tools_list_bytes": 0, "schema_bytes": int(ws_meta.get("config_bytes", 0)),
                "instructions_bytes": 0, "schema_source": "workspace_config",
            }
        )
        rows.append(_normalize_row(srv_name, item, "workspace", ws_meta))
    rows.sort(key=lambda r: (r["schema_bytes"], r["tool_count"], r["server"]), reverse=True)
    return rows, _scope_summary(rows, "global"), _scope_summary(rows, "workspace")
