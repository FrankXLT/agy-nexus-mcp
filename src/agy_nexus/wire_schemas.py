#!/usr/bin/env python3
"""
agy-nexus-mcp — Cached & Runtime MCP `tools/list` Schema Token Accounting
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
from pathlib import Path
import threading
from typing import Any, Callable, TypeVar
from agy_nexus import config as cfg

T = TypeVar("T")

# Locked v4.8A Checkpoint 4A schema token budget constants
NEXUS_TOOLS_LIST_MAX_BYTES = 11500
NEXUS_TOOLS_LIST_MAX_TOKENS = 2875
PRAXIS_TOOLS_LIST_MAX_BYTES = 6200
PRAXIS_TOOLS_LIST_MAX_TOKENS = 1550
NEXUS_INSTRUCTIONS_MAX_BYTES = 4200
PRAXIS_INSTRUCTIONS_MAX_BYTES = 2500

_NEXUS_TOOL_MODULES = (
    "agy_nexus.handoff",
    "agy_nexus.tools_media",
    "agy_nexus.tools_ops",
    "agy_nexus.tools_polyglot",
    "agy_nexus.tools_praxis",
    "agy_nexus.tools_relay",
    "agy_nexus.tools_session",
    "agy_nexus.tools_workspace",
)

_SERVER_BUDGETS: dict[str, dict[str, int]] = {
    "agy-nexus-mcp": {
        "tools_list_max_bytes": NEXUS_TOOLS_LIST_MAX_BYTES,
        "tools_list_max_tokens": NEXUS_TOOLS_LIST_MAX_TOKENS,
        "instructions_max_bytes": NEXUS_INSTRUCTIONS_MAX_BYTES,
    },
    "agy-praxis-mcp": {
        "tools_list_max_bytes": PRAXIS_TOOLS_LIST_MAX_BYTES,
        "tools_list_max_tokens": PRAXIS_TOOLS_LIST_MAX_TOKENS,
        "instructions_max_bytes": PRAXIS_INSTRUCTIONS_MAX_BYTES,
    },
}


_ORIG_CFG_DATA_DIR = cfg.AGY_DATA_DIR


def _configured_data_dir() -> Path:
    """Resolve AGY_DATA_DIR honoring runtime env overrides and monkeypatched config."""
    if cfg.AGY_DATA_DIR != _ORIG_CFG_DATA_DIR:
        return Path(cfg.AGY_DATA_DIR).expanduser()
    env_dir = os.getenv("AGY_DATA_DIR", "").strip()
    return Path(env_dir).expanduser() if env_dir else Path(cfg.AGY_DATA_DIR).expanduser()


def _run_coro_sync(coro_fn: Callable[[], Any]) -> Any:
    """Execute an async factory synchronously even when called inside a running event loop."""
    try:
        asyncio.get_running_loop()
        has_loop = True
    except RuntimeError:
        has_loop = False
    if not has_loop:
        return asyncio.run(coro_fn())
    result: dict[str, Any] = {}

    def _worker() -> None:
        try:
            result["value"] = asyncio.run(coro_fn())
        except BaseException as exc:  # pragma: no cover - surfaced to caller
            result["error"] = exc

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join()
    if "error" in result:
        raise result["error"]
    return result["value"]


def _measure_server_schema(server_name: str, mcp_srv: Any, compact_fn: Callable[[bytes], bytes]) -> dict[str, Any]:
    """Measure live tools/list wire bytes (with production stripping) and instructions bytes for one FastMCP server."""
    tools = _run_coro_sync(mcp_srv.list_tools)
    raw_tools = [t.to_mcp_tool().model_dump(by_alias=True, exclude_none=True) for t in tools]
    tools_json_bytes = len(json.dumps(raw_tools, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    raw_envelope = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "result": {"tools": raw_tools}},
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    tools_list_bytes = len(compact_fn(raw_envelope))
    tool_count = len(raw_tools)
    inst_bytes = len((getattr(mcp_srv, "instructions", None) or "").encode("utf-8"))
    return {
        "server": server_name,
        "tool_count": tool_count,
        "tools_list_bytes": tools_list_bytes,
        "tools_json_bytes": tools_json_bytes,
        "est_tokens": max(1, round(tools_list_bytes / 4.0)),
        "avg_bytes_per_tool": round(tools_list_bytes / tool_count, 1) if tool_count else 0.0,
        "instructions_bytes": inst_bytes,
        "instructions_est_tokens": max(1, round(inst_bytes / 4.0)) if inst_bytes > 0 else 0,
        "schema_source": "live_tools_list",
    }


def measure_live_mcp_schemas() -> dict[str, dict[str, Any]]:
    """Measure live tools/list JSON-RPC wire footprint and instructions sizes for agy-nexus-mcp and agy-praxis-mcp."""
    for mod_name in _NEXUS_TOOL_MODULES:
        importlib.import_module(mod_name)
    from agy_nexus.middleware import BridgeCompatMiddleware
    from agy_nexus.tools_praxis import praxis_mcp

    compact_fn = BridgeCompatMiddleware._compact_tools_list_body
    return {
        "agy-nexus-mcp": _measure_server_schema("agy-nexus-mcp", cfg.mcp, compact_fn),
        "agy-praxis-mcp": _measure_server_schema("agy-praxis-mcp", praxis_mcp, compact_fn),
    }


def check_mcp_schema_token_budgets() -> dict[str, Any]:
    """Validate live agy-nexus-mcp and agy-praxis-mcp schemas against Checkpoint 4A byte/token budgets."""
    measured = measure_live_mcp_schemas()
    violations: list[str] = []
    servers_out: dict[str, Any] = {}
    for srv_name, limits in _SERVER_BUDGETS.items():
        metrics = measured[srv_name]
        srv_violations: list[str] = []
        checks = (
            ("tools_list_bytes", metrics["tools_list_bytes"], limits["tools_list_max_bytes"]),
            ("est_tokens", metrics["est_tokens"], limits["tools_list_max_tokens"]),
            ("instructions_bytes", metrics["instructions_bytes"], limits["instructions_max_bytes"]),
        )
        for field, actual, ceiling in checks:
            if actual > ceiling:
                msg = f"{srv_name} {field}={actual} exceeds budget {ceiling}"
                srv_violations.append(msg)
                violations.append(msg)
        servers_out[srv_name] = {
            **metrics,
            "budgets": dict(limits),
            "within_budget": not srv_violations,
        }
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


def _scan_cached_mcp_dir(mcp_dir: Path) -> dict[str, dict[str, Any]]:
    """Collect byte sizes and tool counts from data_dir/mcp/<server>/*.json and instructions.md."""
    servers: dict[str, dict[str, Any]] = {}
    if not mcp_dir.is_dir():
        return servers
    try:
        mcp_root = mcp_dir.resolve(strict=True)
        entries = sorted(mcp_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return servers
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            srv_root = entry.resolve(strict=True)
            if srv_root == mcp_root or not srv_root.is_dir() or not srv_root.is_relative_to(mcp_root):
                continue
            children = list(srv_root.iterdir())
        except OSError:
            continue
        tool_count, tools_bytes, instructions_bytes = 0, 0, 0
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
                tool_count += 1
                tools_bytes += f_size
            elif child.name == "instructions.md":
                instructions_bytes = f_size
        servers[entry.name] = {
            "server": entry.name,
            "tool_count": tool_count,
            "schema_bytes": tools_bytes + instructions_bytes,
            "instructions_bytes": instructions_bytes,
        }
    return servers


def _apply_runtime_tl_records(servers: dict[str, dict[str, Any]], tl_records: list[dict[str, Any]] | None) -> None:
    """Fold runtime measured tools/list telemetry bytes into nexus/praxis server entries."""
    latest_measured: dict[str, tuple[int, bool, int]] = {}
    for rec in tl_records or ():
        if not isinstance(rec, dict) or rec.get("status") not in (None, 200, "200"):
            continue
        rpc = str(rec.get("rpc") or "").strip().lower()
        tool = str(rec.get("tool") or "").strip()
        if rpc != "tools/list" and tool != "[rpc:tools/list]":
            continue
        try:
            measured = int(rec.get("bytes", 0) or 0)
            tc = int(rec.get("tool_count", 0) or 0)
        except (TypeError, ValueError):
            continue
        if measured <= 0:
            continue
        doorway = str(rec.get("doorway") or "").strip().lower()
        product = str(rec.get("product") or "").strip().lower()
        srv_name = "agy-praxis-mcp" if (doorway == "praxis" or "praxis" in product) else "agy-nexus-mcp"
        is_live_tl = str(rec.get("schema_source") or "").strip().lower() == "live_tools_list"
        latest_measured[srv_name] = (measured, is_live_tl, tc)
    for srv_name, (measured, is_live_tl, tc) in latest_measured.items():
        entry = servers.setdefault(
            srv_name,
            {"server": srv_name, "tool_count": 0, "schema_bytes": 0, "instructions_bytes": 0},
        )
        if is_live_tl:
            entry["schema_bytes"] = measured
            entry["schema_source"] = "live_tools_list"
        else:
            entry["schema_bytes"] = max(int(entry.get("schema_bytes", 0)), measured)
        if tc > 0:
            entry["tool_count"] = tc
        entry["measured_runtime"] = True


def _should_include_live_local(base_dir: Path, include_live_local: bool | None) -> bool:
    """Enable live local server schema merge only when explicit or scanning AGY_DATA_DIR."""
    if include_live_local is not None:
        return bool(include_live_local)
    try:
        return base_dir.resolve() == _configured_data_dir().resolve()
    except OSError:
        return False


def collect_mcp_server_schemas(
    data_dir: Path | None = None,
    tl_records: list[dict[str, Any]] | None = None,
    *,
    max_servers: int = 16,
    include_live_local: bool | None = None,
) -> dict[str, Any]:
    """Summarize per-server MCP tool schema sizes and estimated context tokens."""
    base_dir = Path(data_dir).expanduser() if data_dir is not None else _configured_data_dir()
    servers_map = _scan_cached_mcp_dir(base_dir / "mcp")
    _apply_runtime_tl_records(servers_map, tl_records)
    if _should_include_live_local(base_dir, include_live_local):
        for srv_name, live in measure_live_mcp_schemas().items():
            entry = servers_map.setdefault(
                srv_name,
                {"server": srv_name, "tool_count": 0, "schema_bytes": 0, "instructions_bytes": 0},
            )
            entry["tool_count"] = int(live.get("tool_count", entry.get("tool_count", 0)))
            entry["schema_bytes"] = int(live.get("tools_list_bytes", entry.get("schema_bytes", 0)))
            entry["instructions_bytes"] = int(live.get("instructions_bytes", entry.get("instructions_bytes", 0)))
            entry["measured_runtime"] = True
            entry["schema_source"] = "live_tools_list"

    rows: list[dict[str, Any]] = []
    for item in servers_map.values():
        s_bytes = int(item.get("schema_bytes", 0))
        row: dict[str, Any] = {
            "server": str(item["server"]),
            "tool_count": int(item.get("tool_count", 0)),
            "schema_bytes": s_bytes,
            "instructions_bytes": int(item.get("instructions_bytes", 0)),
            "schema_kb": round(s_bytes / 1024.0, 2),
            "schema_tokens": max(0, int(round(s_bytes / 4.0))),
        }
        if item.get("measured_runtime"):
            row["measured_runtime"] = True
        if item.get("schema_source"):
            row["schema_source"] = str(item["schema_source"])
        rows.append(row)

    rows.sort(key=lambda r: (r["schema_tokens"], r["schema_bytes"], r["server"]), reverse=True)
    cap = max(0, int(max_servers))
    top_rows, tail_rows = rows[:cap], rows[cap:]
    total_bytes = sum(r["schema_bytes"] for r in rows)
    total_tokens = sum(r["schema_tokens"] for r in rows)
    other_servers: dict[str, Any] | None = None
    if tail_rows:
        tail_bytes = sum(r["schema_bytes"] for r in tail_rows)
        other_servers = {
            "count": len(tail_rows),
            "tool_count": sum(r["tool_count"] for r in tail_rows),
            "schema_bytes": tail_bytes,
            "schema_kb": round(tail_bytes / 1024.0, 2),
            "schema_tokens": sum(r["schema_tokens"] for r in tail_rows),
        }

    return {
        "total_servers": len(rows),
        "total_tools": sum(r["tool_count"] for r in rows),
        "total_schema_bytes": total_bytes,
        "total_schema_kb": round(total_bytes / 1024.0, 2),
        "total_schema_tokens": total_tokens,
        "servers": top_rows,
        "other_servers": other_servers,
    }


def build_protocol_handshakes(
    hs_recs: list[dict[str, Any]],
    tl_recs: list[dict[str, Any]],
    data_dir: Path,
    *,
    max_servers: int = 16,
    include_live_local: bool | None = None,
) -> dict[str, Any]:
    """Assemble protocol_handshakes dict combining runtime handshake metrics and schema totals."""
    schemas = collect_mcp_server_schemas(
        data_dir=data_dir,
        tl_records=tl_recs,
        max_servers=max_servers,
        include_live_local=include_live_local,
    )
    hs_bytes = sum(int(x.get("bytes", 0)) for x in hs_recs)
    hs_tokens = sum(int(x.get("est_tokens", 0) or round(int(x.get("bytes", 0)) / 4.0)) for x in hs_recs)
    return {
        "calls": len(hs_recs),
        "bytes": hs_bytes,
        "tokens": hs_tokens,
        "tools_list_kb": round(float(tl_recs[-1].get("kb", 0.0)), 2) if tl_recs else 0.0,
        "schema_servers": schemas["servers"],
        "total_schema_tokens": schemas["total_schema_tokens"],
        "total_schema_kb": schemas["total_schema_kb"],
        "total_servers": schemas["total_servers"],
        "total_tools": schemas["total_tools"],
        "other_servers": schemas["other_servers"],
    }
