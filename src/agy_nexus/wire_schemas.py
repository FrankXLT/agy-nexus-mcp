#!/usr/bin/env python3
"""
agy-nexus-mcp — Cached & Runtime MCP `tools/list` Schema Token Accounting
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from agy_nexus import config as cfg


def _configured_data_dir() -> Path:
    """Resolve AGY_DATA_DIR honoring runtime env overrides and monkeypatched config."""
    env_dir = os.getenv("AGY_DATA_DIR", "").strip()
    return Path(env_dir).expanduser() if env_dir else cfg.AGY_DATA_DIR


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
    latest_measured: dict[str, int] = {}
    for rec in tl_records or ():
        if not isinstance(rec, dict):
            continue
        rpc = str(rec.get("rpc") or "").strip().lower()
        tool = str(rec.get("tool") or "").strip()
        if rpc != "tools/list" and tool != "[rpc:tools/list]":
            continue
        measured = int(rec.get("bytes", 0) or 0)
        if measured <= 0:
            continue
        doorway = str(rec.get("doorway") or "").strip().lower()
        product = str(rec.get("product") or "").strip().lower()
        srv_name = "agy-praxis-mcp" if (doorway == "praxis" or "praxis" in product) else "agy-nexus-mcp"
        latest_measured[srv_name] = measured
    for srv_name, measured in latest_measured.items():
        entry = servers.setdefault(
            srv_name,
            {"server": srv_name, "tool_count": 0, "schema_bytes": 0, "instructions_bytes": 0},
        )
        entry["schema_bytes"] = max(int(entry.get("schema_bytes", 0)), measured)
        entry["measured_runtime"] = True


def collect_mcp_server_schemas(
    data_dir: Path | None = None,
    *,
    tl_records: list[dict[str, Any]] | None = None,
    max_servers: int = 16,
) -> dict[str, Any]:
    """Summarize per-server MCP tool schema sizes and estimated context tokens."""
    base_dir = Path(data_dir).expanduser() if data_dir is not None else _configured_data_dir()
    servers_map = _scan_cached_mcp_dir(base_dir / "mcp")
    _apply_runtime_tl_records(servers_map, tl_records)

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
) -> dict[str, Any]:
    """Assemble protocol_handshakes dict combining runtime handshake metrics and schema totals."""
    schemas = collect_mcp_server_schemas(data_dir=data_dir, tl_records=tl_recs, max_servers=max_servers)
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
