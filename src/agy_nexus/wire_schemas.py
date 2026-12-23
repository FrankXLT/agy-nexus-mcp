#!/usr/bin/env python3
"""
agy-nexus-mcp — Cached & Runtime MCP `tools/list` Schema Accounting & Global/Workspace Split
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable, TypeVar
from agy_nexus import config as cfg
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.workspace_mcp import (
    PROJECT_CACHE_PREFIX, confined_file, discover_workspace_paths, measure_cached_dir,
    merge_workspace_mcps_and_summarize, read_json_dict_safe, resolve_runtime_paths, scan_workspace_mcp_configs,
)

T = TypeVar("T")

# Locked v4.8A Checkpoint 4A deterministic schema byte/count budgets
NEXUS_TOOLS_LIST_MAX_BYTES = 11500
PRAXIS_TOOLS_LIST_MAX_BYTES = 7500
NEXUS_INSTRUCTIONS_MAX_BYTES = 4200
PRAXIS_INSTRUCTIONS_MAX_BYTES = 2500

_NEXUS_TOOL_MODULES = (
    "agy_nexus.handoff", "agy_nexus.tools_media", "agy_nexus.tools_ops", "agy_nexus.tools_polyglot",
    "agy_nexus.tools_praxis", "agy_nexus.tools_relay", "agy_nexus.tools_session", "agy_nexus.tools_workspace",
)

_SERVER_BUDGETS: dict[str, dict[str, int]] = {
    "agy-nexus-mcp": {"tools_list_max_bytes": NEXUS_TOOLS_LIST_MAX_BYTES, "instructions_max_bytes": NEXUS_INSTRUCTIONS_MAX_BYTES},
    "agy-praxis-mcp": {"tools_list_max_bytes": PRAXIS_TOOLS_LIST_MAX_BYTES, "instructions_max_bytes": PRAXIS_INSTRUCTIONS_MAX_BYTES},
}

_ORIG_CFG_DATA_DIR = cfg.AGY_DATA_DIR
_ORIG_CFG_CONFIG_DIR = getattr(cfg, "AGY_CONFIG_DIR", Path.home() / ".gemini/config")
_ORIG_CFG_BG_DIR = getattr(cfg, "AGY_BG_DIR", _ORIG_CFG_DATA_DIR / "sidecar_data/ag-bridge-bg")
_ORIG_CFG_DB_FILE = getattr(cfg, "AGY_DB_FILE", _ORIG_CFG_DATA_DIR / "conversation_summaries.db")
_ORIG_HOME = Path.home()

_MCP_SCHEMA_CACHE_TTL = 300.0
_MCP_SCHEMA_CACHE_MAX_ENTRIES = 32
_MCP_SCHEMA_CACHE_LOCK = threading.Lock()
_MCP_SCHEMA_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}
_MCP_SCHEMA_CACHE_GEN = 0


def clear_wire_schema_cache() -> None:
    """Clear the in-memory workspace/global MCP schema discovery cache."""
    global _MCP_SCHEMA_CACHE_GEN
    with _MCP_SCHEMA_CACHE_LOCK:
        _MCP_SCHEMA_CACHE.clear()
        _MCP_SCHEMA_CACHE_GEN += 1


def _configured_data_dir() -> Path:
    """Resolve AGY_DATA_DIR honoring runtime env overrides, Path.home(), and monkeypatched config."""
    if cfg.AGY_DATA_DIR != _ORIG_CFG_DATA_DIR:
        return Path(cfg.AGY_DATA_DIR).expanduser()
    if env_dir := os.getenv("AGY_DATA_DIR", "").strip():
        return Path(env_dir).expanduser()
    if Path.home() != _ORIG_HOME:
        return Path.home() / ".gemini/antigravity"
    return Path(cfg.AGY_DATA_DIR).expanduser()


def _run_coro_sync(coro_fn: Callable[[], Any]) -> Any:
    """Execute an async factory synchronously even when called inside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_fn())
    result: dict[str, Any] = {}

    def _worker() -> None:
        try:
            result["value"] = asyncio.run(coro_fn())
        except BaseException as exc:  # pragma: no cover - surfaced to caller
            result["error"] = exc

    t = threading.Thread(target=_worker, daemon=True)
    t.start(); t.join()
    if "error" in result:
        raise result["error"]
    return result["value"]


def _measure_server_schema(server_name: str, mcp_srv: Any, compact_fn: Callable[[bytes], bytes]) -> dict[str, Any]:
    """Measure live tools/list wire bytes (with production stripping) and instructions bytes for one FastMCP server."""
    raw_tools = [t.to_mcp_tool().model_dump(by_alias=True, exclude_none=True) for t in _run_coro_sync(mcp_srv.list_tools)]
    tools_json_bytes = len(json.dumps(raw_tools, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    raw_env = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": raw_tools}}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    tl_bytes, tc = len(compact_fn(raw_env)), len(raw_tools)
    inst_bytes = len((getattr(mcp_srv, "instructions", None) or "").encode("utf-8"))
    return {
        "server": server_name, "tool_count": tc, "tools_list_bytes": tl_bytes, "tools_json_bytes": tools_json_bytes,
        "schema_bytes": tl_bytes, "schema_kb": round(tl_bytes / 1024.0, 1),
        "avg_bytes_per_tool": round(tl_bytes / tc, 1) if tc else 0.0, "instructions_bytes": inst_bytes, "schema_source": "live_tools_list",
    }


def measure_live_mcp_schemas() -> dict[str, dict[str, Any]]:
    """Measure live tools/list JSON-RPC wire footprint and instructions sizes for agy-nexus-mcp and agy-praxis-mcp."""
    for mod_name in _NEXUS_TOOL_MODULES:
        importlib.import_module(mod_name)
    from agy_nexus.middleware import BridgeCompatMiddleware
    from agy_nexus.tools_praxis import praxis_mcp
    cfn = BridgeCompatMiddleware._compact_tools_list_body
    return {"agy-nexus-mcp": _measure_server_schema("agy-nexus-mcp", cfg.mcp, cfn), "agy-praxis-mcp": _measure_server_schema("agy-praxis-mcp", praxis_mcp, cfn)}


def check_mcp_schema_token_budgets() -> dict[str, Any]:
    """Validate live agy-nexus-mcp and agy-praxis-mcp schemas against Checkpoint 4A deterministic byte budgets."""
    measured, violations, servers_out = measure_live_mcp_schemas(), [], {}
    for srv_name, limits in _SERVER_BUDGETS.items():
        metrics = measured[srv_name]
        srv_v = [f"{srv_name} {f}={metrics[f]} exceeds budget {lim}" for f, lim in (("tools_list_bytes", limits["tools_list_max_bytes"]), ("instructions_bytes", limits["instructions_max_bytes"])) if metrics[f] > lim]
        violations.extend(srv_v)
        servers_out[srv_name] = {**metrics, "budgets": dict(limits), "within_budget": not srv_v}
    return {"ok": not violations, "servers": servers_out, "violations": violations}


def resolve_schema_data_dir(bg_dir_or_limit: Any, data_dir_override: Path | None = None) -> Path:
    """Resolve data_dir for schema scanning without leaking host mcp/ into isolated temp bg_dirs."""
    if data_dir_override is not None:
        return Path(data_dir_override).expanduser()
    agy_data = _configured_data_dir()
    if not isinstance(bg_dir_or_limit, Path):
        return agy_data
    bg_path = bg_dir_or_limit.expanduser()
    try:
        if bg_path.resolve().is_relative_to(agy_data.resolve()):
            return agy_data
        if (bg_path.parent / "mcp").is_dir():
            return bg_path.parent
        if bg_path.parent.name == "sidecar_data" and (bg_path.parent.parent / "mcp").is_dir():
            return bg_path.parent.parent
    except OSError:
        pass
    return bg_path


def _scan_cached_mcp_buckets(mcp_dir: Path) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Scan mcp_dir into (unscoped_servers, project_mcps_servers) without double-counting."""
    unscoped, project_cache = {}, {}
    if not mcp_dir.is_dir():
        return unscoped, project_cache
    try:
        mcp_root, entries = mcp_dir.resolve(strict=True), sorted(mcp_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return unscoped, project_cache
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            srv_root = entry.resolve(strict=True)
            if srv_root == mcp_root or not srv_root.is_dir() or not srv_root.is_relative_to(mcp_root):
                continue
        except OSError:
            continue
        tc, tools_bytes, inst_bytes = measure_cached_dir(srv_root)
        total_bytes = tools_bytes + inst_bytes
        if entry.name.startswith(PROJECT_CACHE_PREFIX) and (srv_name := entry.name[len(PROJECT_CACHE_PREFIX):].strip()):
            project_cache[srv_name] = {"server": srv_name, "tool_count": tc, "tools_list_bytes": tools_bytes, "schema_bytes": total_bytes, "instructions_bytes": inst_bytes, "schema_source": "project_mcps_cache"}
        else:
            unscoped[entry.name] = {"server": entry.name, "tool_count": tc, "tools_list_bytes": tools_bytes, "schema_bytes": total_bytes, "instructions_bytes": inst_bytes, "schema_source": "cached_mcp_dir"}
    return unscoped, project_cache


def _scan_cached_mcp_dir(mcp_dir: Path) -> dict[str, dict[str, Any]]:
    """Collect byte sizes and tool counts from data_dir/mcp/<server>/*.json and instructions.md."""
    return _scan_cached_mcp_buckets(mcp_dir)[0]


def _resolve_plugin_config_path(base_dir: Path) -> Path | None:
    """Resolve plugin config.json with symlink confinement and AGY_CONFIG_DIR override precedence."""
    try:
        base_res, adj = base_dir.resolve(), base_dir.parent / "config" / "config.json"
        if base_res != _configured_data_dir().resolve():
            return confined_file(adj, base_dir.parent)
        cur_cfg, env_cfg = getattr(cfg, "AGY_CONFIG_DIR", _ORIG_CFG_CONFIG_DIR), os.getenv("AGY_CONFIG_DIR", "").strip()
        if cur_cfg != _ORIG_CFG_CONFIG_DIR or env_cfg:
            raw_cfg = cur_cfg if cur_cfg != _ORIG_CFG_CONFIG_DIR else env_cfg
            if not raw_cfg or not str(raw_cfg).strip():
                return None
            cand = Path(raw_cfg).expanduser() / "config.json"
            return confined_file(cand, cand.parent)
        if adj_res := confined_file(adj, base_dir.parent):
            return adj_res
        home_gemini = Path.home() / ".gemini"
        return confined_file(home_gemini / "config" / "config.json", home_gemini / "config", home_gemini) if base_res == (home_gemini / "antigravity").resolve() else None
    except (OSError, ValueError):
        return None


def _load_plugin_mcp_servers(plugins_root: Path, plugin_name: str) -> set[str]:
    """Collect MCP server names declared in a plugin manifest directory when present."""
    names: set[str] = set()
    try:
        root_res, p_dir = plugins_root.resolve(strict=True), (plugins_root / plugin_name).resolve(strict=True)
        if not p_dir.is_dir() or p_dir == root_res or not p_dir.is_relative_to(root_res):
            return names
    except (OSError, ValueError):
        return names
    for fname in ("mcp_config.json", ".mcp.json"):
        if (fpath := confined_file(p_dir / fname, p_dir)) and isinstance(srv_map := ((doc := read_json_dict_safe(fpath)) and doc.get("mcpServers")), dict):
            names.update(str(k).strip() for k in srv_map if str(k).strip())
    return names


def _load_schema_filter(base_dir: Path) -> dict[str, Any]:
    """Load enabled/disabled server and plugin filters from mcp_config.json and config.json."""
    cfg_srvs, dis_srvs, en_plugins, dis_plugins, en_p_srvs, dis_p_srvs = (set() for _ in range(6))
    global_cfg_bytes: dict[str, int] = {}
    mcp_path = confined_file(base_dir / "mcp_config.json", base_dir)
    mcp_map = (doc.get("mcpServers") if (doc := read_json_dict_safe(mcp_path) if mcp_path else None) else None)
    has_mcp = isinstance(mcp_map, dict)
    if has_mcp:
        for raw_name, meta in mcp_map.items():
            if name := str(raw_name).strip():
                is_off = isinstance(meta, dict) and (bool(meta.get("disabled")) or meta.get("enabled") is False)
                (dis_srvs if is_off else cfg_srvs).add(name)
                if not is_off:
                    global_cfg_bytes[name] = len(json.dumps({name: meta}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) if isinstance(meta, dict) else 0
    cfg_path = _resolve_plugin_config_path(base_dir)
    plugins_raw = (cfg_doc.get("plugins") if (cfg_doc := read_json_dict_safe(cfg_path) if cfg_path else None) else None)
    has_plugins = isinstance(plugins_raw, (dict, list))
    if has_plugins:
        items = plugins_raw.items() if isinstance(plugins_raw, dict) else (((x, True) if isinstance(x, str) else (str(x.get("name") or x.get("id") or ""), x)) for x in plugins_raw if isinstance(x, (str, dict)))
        for raw_p, meta in items:
            if (pname := str(raw_p).strip()) and isinstance(meta, (bool, dict)):
                (en_plugins if (meta if isinstance(meta, bool) else (meta.get("enabled") is not False and not bool(meta.get("disabled")))) else dis_plugins).add(pname)
        if cfg_path is not None:
            p_root = cfg_path.parent / "plugins"
            for pname in dis_plugins:
                dis_p_srvs.update(_load_plugin_mcp_servers(p_root, pname))
            for pname in en_plugins:
                en_p_srvs.update(_load_plugin_mcp_servers(p_root, pname))
    return {
        "active": has_mcp or has_plugins, "has_mcp_config": has_mcp, "has_plugin_config": has_plugins,
        "configured_servers": cfg_srvs, "disabled_servers": dis_srvs, "enabled_plugins": en_plugins, "disabled_plugins": dis_plugins,
        "enabled_plugin_servers": en_p_srvs, "disabled_plugin_servers": dis_p_srvs, "global_config_bytes": global_cfg_bytes,
    }


def _match_plugin_state(name: str, filter_ctx: dict[str, Any]) -> tuple[str | None, bool]:
    """Match a directory/server name against plugins using longest-prefix precedence."""
    enabled_p, disabled_p = filter_ctx["enabled_plugins"], filter_ctx["disabled_plugins"]
    for pname in sorted(enabled_p | disabled_p, key=lambda p: (-len(p), p)):
        if name == pname or name.startswith(f"{pname}_") or name.startswith(f"{pname}-"):
            return (pname, pname in enabled_p and pname not in disabled_p)
    return (None, False)


def _is_server_disabled(name: str, filter_ctx: dict[str, Any]) -> bool:
    """Return True when a server matches an explicitly disabled server or disabled plugin."""
    if not filter_ctx.get("active"):
        return False
    if name in filter_ctx["disabled_servers"] or (name == "agy-nexus-mcp" and "nexus-ro" in filter_ctx["disabled_servers"]):
        return True
    matched_p, is_on = _match_plugin_state(name, filter_ctx)
    if matched_p is not None:
        return not is_on
    return name in filter_ctx["disabled_plugin_servers"] and name not in filter_ctx["configured_servers"]


def _filter_and_dedup_cached_servers(
    servers: dict[str, dict[str, Any]],
    filter_ctx: dict[str, Any],
    ws_active_names: set[str] | None = None,
) -> int:
    """Prune disabled/unconfigured global cached dirs and deduplicate <plugin>_<srv> aliases."""
    if not filter_ctx.get("active"):
        return 0
    excluded, configured, en_p_srvs = 0, filter_ctx["configured_servers"], filter_ctx["enabled_plugin_servers"]
    ws_names = ws_active_names or set()
    for name in list(servers.keys()):
        matched_p, is_on = _match_plugin_state(name, filter_ctx)
        is_global_en = (name in configured or (matched_p and is_on) or name in en_p_srvs) and not _is_server_disabled(name, filter_ctx)
        if not is_global_en:
            del servers[name]
            if not (name in ws_names and not _is_server_disabled(name, filter_ctx)):
                excluded += 1

    drop_aliases: set[str] = set()
    for name in sorted(servers.keys()):
        for pname in filter_ctx["enabled_plugins"]:
            if name.startswith(f"{pname}_") and (unprefixed := name[len(pname) + 1:]) in servers:
                drop_aliases.add(name if (unprefixed in configured and name not in configured) else unprefixed)
    for alias in drop_aliases:
        servers.pop(alias, None)
        excluded += 1
    return excluded


def _apply_runtime_tl_records(
    servers: dict[str, dict[str, Any]],
    tl_records: list[dict[str, Any]] | None,
    filter_ctx: dict[str, Any] | None = None,
) -> set[str]:
    """Fold runtime measured tools/list telemetry bytes into nexus/praxis server entries."""
    latest_measured: dict[str, tuple[int, bool, int]] = {}
    for rec in tl_records or ():
        if not isinstance(rec, dict) or rec.get("status") not in (None, 200, "200"):
            continue
        rpc, tool = str(rec.get("rpc") or "").strip().lower(), str(rec.get("tool") or "").strip()
        if rpc != "tools/list" and tool != "[rpc:tools/list]":
            continue
        try:
            measured, tc = int(rec.get("bytes", 0) or 0), int(rec.get("tool_count", 0) or 0)
        except (TypeError, ValueError):
            continue
        if measured <= 0:
            continue
        doorway, product = str(rec.get("doorway") or "").strip().lower(), str(rec.get("product") or "").strip().lower()
        srv_name = "agy-praxis-mcp" if (doorway == "praxis" or "praxis" in product) else "agy-nexus-mcp"
        latest_measured[srv_name] = (measured, str(rec.get("schema_source") or "").strip().lower() == "live_tools_list", tc)
    for srv_name, (measured, is_live_tl, tc) in latest_measured.items():
        entry = servers.setdefault(srv_name, {"server": srv_name, "tool_count": 0, "tools_list_bytes": 0, "schema_bytes": 0, "instructions_bytes": 0})
        if is_live_tl:
            entry["schema_bytes"], entry["tools_list_bytes"], entry["schema_source"] = measured, measured, "live_tools_list"
        else:
            entry["schema_bytes"] = max(int(entry.get("schema_bytes", 0)), measured)
            entry["tools_list_bytes"] = max(int(entry.get("tools_list_bytes", 0)), measured)
        if tc > 0:
            entry["tool_count"] = tc
        entry["measured_runtime"] = True
        if filter_ctx and _is_server_disabled(srv_name, filter_ctx):
            entry["disabled_in_config"] = True
    return set(latest_measured.keys())


def _should_include_live_local(base_dir: Path, include_live_local: bool | None) -> bool:
    """Enable live local server schema merge only when explicit or scanning AGY_DATA_DIR."""
    if include_live_local is not None:
        return bool(include_live_local)
    try:
        return base_dir.resolve() == _configured_data_dir().resolve()
    except OSError:
        return False


def _file_stat_sig(path: Path | None) -> tuple[str, int, int] | None:
    """Return (path, mtime_ns, size) signature for cache invalidation."""
    if path is None:
        return None
    try:
        st = path.stat()
        return (str(path), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return (str(path), -1, -1)


def _resolve_wire_paths(data_dir: Path | None, bg_dir: Path | None) -> tuple[Path, dict[str, Any]]:
    base_dir = Path(data_dir).expanduser() if data_dir is not None else _configured_data_dir()
    return base_dir, resolve_runtime_paths(
        base_dir, bg_dir=bg_dir, configured_data_dir=_configured_data_dir(),
        orig_data_dir=_ORIG_CFG_DATA_DIR, orig_config_dir=_ORIG_CFG_CONFIG_DIR,
        orig_bg_dir=_ORIG_CFG_BG_DIR, orig_db_file=_ORIG_CFG_DB_FILE, orig_home=_ORIG_HOME,
        wire_bg_override=globals().get("AGY_BG_DIR"), wire_cache_override=globals().get("AGY_MCP_CACHE_DIR"),
    )


def _compute_schema_cache_sigs(base_dir: Path, paths_ctx: dict[str, Any]) -> tuple[Any, Any, Any]:
    """Compute (projects_sig, db_sig, cfg_mtimes_sig) without opening SQLite or walking workspaces."""
    bg_dir, cfg_dir, mcp_dir = paths_ctx.get("bg_dir"), paths_ctx.get("config_dir"), paths_ctx["mcp_cache_dir"]
    proj_json = _file_stat_sig(confined_file(bg_dir / "projects.json", bg_dir)) if bg_dir else None
    cfg_projs = tuple(_file_stat_sig(p) for p in sorted((cfg_dir / "projects").glob("*.json"))) if (cfg_dir and (cfg_dir / "projects").is_dir()) else None
    projects_sig = (proj_json, cfg_projs, tuple(_file_stat_sig(r) for r in (paths_ctx.get("workspace_roots") or ())))
    db_sig = tuple(_file_stat_sig(p) for p in (paths_ctx.get("db_files") or ()))
    try:
        mcp_entries = tuple((e.name, _file_stat_sig(e)) for e in sorted(mcp_dir.iterdir(), key=lambda p: p.name) if not e.name.startswith(".")) if mcp_dir.is_dir() else ()
    except OSError:
        mcp_entries = ()
    cfg_mtimes_sig = (_file_stat_sig(confined_file(base_dir / "mcp_config.json", base_dir)), _file_stat_sig(_resolve_plugin_config_path(base_dir)), _file_stat_sig(mcp_dir), mcp_entries)
    return projects_sig, db_sig, cfg_mtimes_sig


def _discover_base_mcp_schemas(
    base_dir: Path, paths_ctx: dict[str, Any], include_live: bool, extra_projects_map: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run SQLite + workspace config + cached dir discovery and optional live probing."""
    servers_map, project_cache = _scan_cached_mcp_buckets(paths_ctx["mcp_cache_dir"])
    unscoped_cache, filter_ctx = dict(servers_map), _load_schema_filter(base_dir)
    ws_paths, ws_pids = discover_workspace_paths(paths_ctx)
    if isinstance(extra_projects_map, dict):
        seen_ws = {str(p) for p in ws_paths}
        for pid, meta in extra_projects_map.items():
            for raw_p in ((meta.get("workspace_paths") or ([meta["workspace_path"]] if meta.get("workspace_path") else ())) if isinstance(meta, dict) else ()):
                if not (cleaned := _strip_ws_uri(str(raw_p or ""))):
                    continue
                try:
                    rp = Path(cleaned).expanduser().resolve(strict=True)
                    if rp.is_dir() and (rps := str(rp)) not in seen_ws:
                        seen_ws.add(rps); ws_paths.append(rp); ws_pids.setdefault(rps, set()).add(str(pid))
                except (OSError, ValueError):
                    continue
    ws_configs = scan_workspace_mcp_configs(ws_paths, ws_pids)
    ws_active_names = {n for n, m in ws_configs.items() if m.get("has_enabled")} | set(project_cache.keys())
    disabled_excluded = _filter_and_dedup_cached_servers(servers_map, filter_ctx, ws_active_names=ws_active_names)
    return {
        "servers_map": servers_map, "project_cache": project_cache, "unscoped_cache": unscoped_cache,
        "filter_ctx": filter_ctx, "ws_configs": ws_configs, "disabled_excluded": disabled_excluded,
        "source_filter": "enabled_only" if filter_ctx["active"] else "unfiltered",
        "live_schemas": measure_live_mcp_schemas() if include_live else {},
    }


def _get_or_refresh_base_schemas(
    base_dir: Path, paths_ctx: dict[str, Any], include_live: bool, *,
    force_refresh: bool = False, allow_stale: bool = False, max_stale_s: float = 300.0,
    extra_projects_map: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return cached base discovery within TTL/mtime match or recompute under lock."""
    projects_sig, db_sig, cfg_mtimes_sig = _compute_schema_cache_sigs(base_dir, paths_ctx)
    bg_dir = paths_ctx.get("bg_dir")
    try:
        res_data, res_bg = str(base_dir.resolve()), (str(bg_dir.resolve()) if bg_dir else "")
    except OSError:
        res_data, res_bg = str(base_dir), (str(bg_dir) if bg_dir else "")
    cache_key, now_ts = (res_data, res_bg, include_live, projects_sig), time.monotonic()
    with _MCP_SCHEMA_CACHE_LOCK:
        gen_before = _MCP_SCHEMA_CACHE_GEN
        if not force_refresh and (entry := _MCP_SCHEMA_CACHE.get(cache_key)) is not None:
            age_s = now_ts - float(entry["ts"])
            if (age_s < max(0.0, float(max_stale_s))) if allow_stale else (age_s < _MCP_SCHEMA_CACHE_TTL and entry["db_sig"] == db_sig and entry["cfg_mtimes_sig"] == cfg_mtimes_sig):
                return entry["data"]
    data, put_ts = _discover_base_mcp_schemas(base_dir, paths_ctx, include_live, extra_projects_map=extra_projects_map), time.monotonic()
    with _MCP_SCHEMA_CACHE_LOCK:
        if _MCP_SCHEMA_CACHE_GEN == gen_before:
            _MCP_SCHEMA_CACHE.pop(cache_key, None)
            while len(_MCP_SCHEMA_CACHE) >= _MCP_SCHEMA_CACHE_MAX_ENTRIES:
                _MCP_SCHEMA_CACHE.pop(next(iter(_MCP_SCHEMA_CACHE)))
            _MCP_SCHEMA_CACHE[cache_key] = {"ts": put_ts, "db_sig": db_sig, "cfg_mtimes_sig": cfg_mtimes_sig, "data": data}
    return data


def collect_mcp_server_schemas(
    data_dir: Path | None = None, tl_records: list[dict[str, Any]] | None = None, *,
    max_servers: int = 16, include_live_local: bool | None = None, bg_dir: Path | None = None,
    force_refresh: bool = False, allow_stale: bool = False, max_stale_s: float = 300.0,
) -> dict[str, Any]:
    """Summarize deterministic per-server MCP byte/KB schemas split by global vs workspace scope."""
    base_dir, paths_ctx = _resolve_wire_paths(data_dir, bg_dir)
    include_live = _should_include_live_local(base_dir, include_live_local)
    base = _get_or_refresh_base_schemas(base_dir, paths_ctx, include_live, force_refresh=force_refresh, allow_stale=allow_stale, max_stale_s=max_stale_s)
    servers_map = {k: dict(v) for k, v in base["servers_map"].items()}
    filter_ctx = base["filter_ctx"]
    runtime_observed = _apply_runtime_tl_records(servers_map, tl_records, filter_ctx)
    if include_live:
        for srv_name, live in base["live_schemas"].items():
            if filter_ctx["active"] and srv_name not in runtime_observed and (
                _is_server_disabled(srv_name, filter_ctx)
                or (include_live_local is None and filter_ctx["has_mcp_config"] and srv_name == "agy-praxis-mcp" and srv_name not in filter_ctx["configured_servers"])
            ):
                continue
            entry = servers_map.setdefault(srv_name, {"server": srv_name, "tool_count": 0, "tools_list_bytes": 0, "schema_bytes": 0, "instructions_bytes": 0})
            entry.update({"tool_count": int(live.get("tool_count", entry.get("tool_count", 0))), "tools_list_bytes": int(live.get("tools_list_bytes", entry.get("tools_list_bytes", 0))), "tools_json_bytes": int(live.get("tools_json_bytes", 0)), "schema_bytes": int(live.get("tools_list_bytes", entry.get("schema_bytes", 0))), "instructions_bytes": int(live.get("instructions_bytes", entry.get("instructions_bytes", 0))), "measured_runtime": True, "schema_source": "live_tools_list"})
    rows, global_summary, workspace_summary = merge_workspace_mcps_and_summarize(servers_map, base["project_cache"], base["unscoped_cache"], base["ws_configs"], filter_ctx, filter_ctx.get("global_config_bytes") or {})
    cap = max(0, int(max_servers))
    top_rows, tail_rows = rows[:cap], rows[cap:]
    total_bytes, total_tools = sum(r["schema_bytes"] for r in rows), sum(r["tool_count"] for r in rows)
    total_kb = round(total_bytes / 1024.0, 1)
    other_servers = {"count": len(tail_rows), "tool_count": sum(r["tool_count"] for r in tail_rows), "schema_bytes": (tb := sum(r["schema_bytes"] for r in tail_rows)), "schema_kb": round(tb / 1024.0, 1)} if tail_rows else None
    return {
        "total_servers": len(rows), "total_tools": total_tools, "total_schema_bytes": total_bytes, "total_schema_kb": total_kb,
        "total_mcp_servers": len(rows), "total_mcp_tools": total_tools, "total_mcp_schema_bytes": total_bytes, "total_mcp_schema_kb": total_kb,
        "global_mcp_summary": global_summary, "workspace_mcp_summary": workspace_summary, "mcp_servers": rows, "servers": top_rows,
        "other_servers": other_servers, "disabled_excluded": base["disabled_excluded"], "source_filter": base["source_filter"],
    }


def refresh_workspace_mcp_cache(data_dir: Path | None = None, bg_dir: Path | None = None, projects_map: dict[str, Any] | None = None, *, include_live_local: bool | None = None) -> dict[str, Any]:
    """Force-refresh the 5-minute workspace/global MCP schema discovery cache."""
    base_dir, paths_ctx = _resolve_wire_paths(data_dir, bg_dir)
    _get_or_refresh_base_schemas(base_dir, paths_ctx, _should_include_live_local(base_dir, include_live_local), force_refresh=True, extra_projects_map=projects_map)
    return collect_mcp_server_schemas(data_dir=data_dir, include_live_local=include_live_local, bg_dir=bg_dir, allow_stale=True)


def get_cached_schema_inventory(data_dir: Path | None = None, *, max_servers: int = 64, include_live_local: bool | None = False, bg_dir: Path | None = None, force_refresh: bool = False, allow_stale: bool = False, max_stale_s: float = 300.0) -> dict[str, Any]:
    """Return cached enabled IDE MCP server schema inventory without live FastMCP probing."""
    return collect_mcp_server_schemas(data_dir=data_dir, max_servers=max_servers, include_live_local=include_live_local, bg_dir=bg_dir, force_refresh=force_refresh, allow_stale=allow_stale, max_stale_s=max_stale_s)


def build_protocol_handshakes(hs_recs: list[dict[str, Any]], tl_recs: list[dict[str, Any]], data_dir: Path, *, max_servers: int = 16, include_live_local: bool | None = None, bg_dir: Path | None = None, force_refresh: bool = False, allow_stale: bool = False, max_stale_s: float = 300.0) -> dict[str, Any]:
    """Assemble protocol_handshakes dict combining runtime handshake bytes and global/workspace MCP split."""
    schemas = collect_mcp_server_schemas(data_dir=data_dir, tl_records=tl_recs, max_servers=max_servers, include_live_local=include_live_local, bg_dir=bg_dir, force_refresh=force_refresh, allow_stale=allow_stale, max_stale_s=max_stale_s)
    out = {k: v for k, v in schemas.items() if k != "servers"}
    out.update({"calls": len(hs_recs), "bytes": sum(int(x.get("bytes", 0)) for x in hs_recs), "tools_list_kb": round(float(tl_recs[-1].get("kb", 0.0)), 2) if tl_recs else 0.0, "schema_servers": schemas["servers"]})
    return out
