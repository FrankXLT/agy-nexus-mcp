#!/usr/bin/env python3
"""
agy_nexus.digest_evidence — Deterministic Evidence Extractors for Insights & Weekly Digest.

Extracts privacy-safe module labels, file-edit hotspots, low prompt-cache outliers,
startup auth probe filtering, and full-ledger unused MCP server accounting without
circular imports into telemetry_scanner, error_telemetry, stats, or api_digest.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any

from agy_nexus.hygiene import is_sensitive_filename, scrub_nxl_tokens
from agy_nexus.media_discovery import parse_iso_epoch

_EXTRA_SENSITIVE = frozenset({"id_rsa", "id_ed25519", "id_dsa", "id_ecdsa", "authorized_keys", "known_hosts"})
_HOME_PREFIX_RE = re.compile(r"^(?:home|users)/[^/]+/+", re.IGNORECASE)
_WS_ROOT_PREFIX_RE = re.compile(r"^(?:.*/)?(?:agentic_workspace/projects/[^/]+|worktrees/[^/]+)/+", re.IGNORECASE)
_CONTAINER_ROOT_RE = re.compile(r"^(?:workspace|app)/+", re.IGNORECASE)
_PROBE_SOURCES = frozenset({"agy_launcher", "launcher", "local_probe"})
_NON_PROBE_CATS = frozenset({"provider_overload_5xx", "timeout_stream_drop", "rate_limit_429", "context_token_limit"})
_STARTUP_PROBE_RE = re.compile(r"(?:Unauthorized:\s*valid\s+X-Bridge-Token|cross-origin\s+browser\s+requests\s+are\s+not\s+permitted|outside\s+allowed\s+roots|missing\s+token)", re.IGNORECASE)
_TELEMETRY_LABEL_MAP = {
    "unused_mcps": "unused MCPs", "active_run_errors": "active-run errors", "active_run_error_count": "active-run errors", "startup_probes": "startup probes",
    "startup_probe_count": "startup probes", "failed_tool_steps": "failed tool steps", "timeout_stream_drop": "stream drops", "provider_overload_5xx": "provider overload 5xx",
    "low_cache_sessions": "low-cache sessions", "module_label": "module", "session_short_id": "session ID", "change_highlight": "highlight",
    "rework_takeaway": "summary", "error_takeaway": "summary", "mcp_takeaway": "summary", "auth_budget_gate": "auth/budget gate", "user_aborted": "canceled runs", "protocol_or_host": "protocol errors",
}
_HUMANIZE_RE = re.compile(r"(?i:https?|file)://[^\s<>\"'`)\]]+|\[[A-Z0-9_]+\]|(?:[A-Za-z]:)?[/\\]?(?:[A-Za-z0-9_.~<>-]+[/\\])+[A-Za-z0-9_.<>-]+|[A-Za-z0-9][A-Za-z0-9_.-]*\.(?i:py|js|jsx|ts|tsx|css|scss|less|html|htm|md|json|jsonl|yml|yaml|toml|txt|sh|bash|sql|cjs|mjs|xml|svg|png|jpg|jpeg|webp|log|ini|cfg|conf|lock|env|rs|go|rb|java|c|h|cpp|hpp|pyi|vue|svelte)\b|(?<![A-Za-z0-9_])([A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+)(?![A-Za-z0-9_])")
_SCRUB_HOME_RE = re.compile(r"/(home|Users)/[^/\s\"']+")
_SCRUB_AIZA_RE = re.compile(r"AIza[0-9A-Za-z\-_]{20,}")
_SCRUB_QS_SECRET_RE = re.compile(r"([?&](?:key|token|secret)=)[^&\s\"']+", re.IGNORECASE)
_SCRUB_BEARER_RE = re.compile(r"(Bearer\s+)[^\s\"']+", re.IGNORECASE)
_SCRUB_PRIV_IP_RE = re.compile(r"(?<![.\d])(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?![.\d])")
_SCRUB_LAN_HOST_RE = re.compile(r"\b[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.lan\b", re.IGNORECASE)


def scrub_evidence_text(text: str) -> str:
    """Scrub lease tokens, local home usernames, API keys/tokens, private IPs, and .lan hostnames."""
    s = str(scrub_nxl_tokens(text or ""))
    s = _SCRUB_HOME_RE.sub(r"/\1/<user>", s)
    s = _SCRUB_AIZA_RE.sub("[REDACTED_KEY]", s)
    s = _SCRUB_QS_SECRET_RE.sub(r"\1[REDACTED]", s)
    s = _SCRUB_BEARER_RE.sub(r"\1[REDACTED]", s)
    s = _SCRUB_PRIV_IP_RE.sub("[REDACTED_IP]", s)
    return _SCRUB_LAN_HOST_RE.sub("<node>.local", s)


def _scrub_evidence_value(val: Any) -> Any:
    """Recursively scrub string values inside evidence sample dicts and lists."""
    if isinstance(val, str):
        return scrub_evidence_text(val)
    if isinstance(val, list):
        return [_scrub_evidence_value(item) for item in val]
    if isinstance(val, dict):
        return {(scrub_evidence_text(k) if isinstance(k, str) else k): _scrub_evidence_value(v) for k, v in val.items()}
    return val


def safe_module_label(raw_path: str) -> str:
    """Normalize a file path into a depersonalized 2-3 segment module label <= 72 chars."""
    s = str(scrub_nxl_tokens(raw_path or "")).strip().strip("\"'")
    if not s:
        return ""
    s = re.sub(r"/+", "/", re.sub(r"^file://(?:localhost)?", "", s, flags=re.IGNORECASE).replace("\\", "/"))
    low = s.lower()
    base_low = low.rsplit("/", 1)[-1]
    if is_sensitive_filename(s) or base_low in _EXTRA_SENSITIVE or base_low.startswith("id_rsa.") or "/.ssh/" in low:
        return "[sensitive]"
    s = re.sub(r"^~[^/]*/+", "", re.sub(r"^[A-Za-z]:", "", s).lstrip("/"))
    s = _CONTAINER_ROOT_RE.sub("", _WS_ROOT_PREFIX_RE.sub("", _HOME_PREFIX_RE.sub("", s)))
    parts = [p for p in s.split("/") if p and p not in (".", "..")]
    if not parts:
        return ""
    segs = parts[-3:]
    label = "/".join(segs)
    if len(label) > 72 and len(segs) > 2:
        label = "/".join(segs[-2:])
    if len(label) > 72:
        tail = segs[-1]
        label = tail if len(tail) <= 72 else f"{tail[:69]}..."
    return label


def record_file_edit(day_file_edits: dict[str, dict[str, int]], day_s: str, p_norm: str) -> None:
    """Increment per-day count of edits for a safe normalized module label."""
    if not day_s or not p_norm:
        return
    lbl = safe_module_label(p_norm)
    if not lbl or lbl == "[sensitive]":
        return
    dmap = day_file_edits.setdefault(day_s, {})
    dmap[lbl] = int(dmap.get(lbl, 0)) + 1


def record_step_mcp_calls(day_mcp_calls: dict[str, dict[str, int]], day_s: str, tname: str, args: Any) -> None:
    """Record server or mcp_-prefixed tool invocations from a transcript step."""
    t_str = str(tname or "").strip()
    t_low = t_str.lower()
    if not day_s or not t_low:
        return
    if t_low == "call_mcp_tool" and isinstance(args, dict):
        if srv := str(args.get("ServerName") or args.get("server_name") or "").strip():
            dmap = day_mcp_calls.setdefault(day_s, {})
            dmap[srv] = int(dmap.get(srv, 0)) + 1
    elif t_low.startswith("mcp_"):
        dmap = day_mcp_calls.setdefault(day_s, {})
        key = f"_tool:{t_str[:64]}"
        dmap[key] = int(dmap.get(key, 0)) + 1


def humanize_telemetry_identifiers(text: str) -> str:
    """Replace internal snake_case telemetry keys with natural English while preserving tokens, paths, filenames, and URLs."""
    raw = str(scrub_nxl_tokens(str(text or "")))
    if not raw or "_" not in raw:
        return raw
    return _HUMANIZE_RE.sub(lambda m: m.group(0) if not m.group(1) or m.group(1).lower().startswith(("nxl_", "mcp__")) else (_TELEMETRY_LABEL_MAP.get(m.group(1).lower()) or m.group(1).replace("_", " ")), raw)


def humanize_error_category(cat: str) -> str:
    """Convert an internal error category key into a readable human label."""
    return humanize_telemetry_identifiers(raw) if (raw := str(cat or "").strip()) else "unknown"
_humanize_category = humanize_error_category


def trim_insight_copy(text: str, max_chars: int = 300) -> str:
    """Normalize whitespace, scrub tokens/secrets, humanize identifiers, and trim cleanly at sentence or word boundary."""
    clean = re.sub(r"\s+", " ", humanize_telemetry_identifiers(scrub_evidence_text(str(text or "")))).strip()
    if max_chars <= 0:
        return ""
    if len(clean) <= max_chars:
        return clean
    min_sent = min(120, max_chars // 2)
    best_sent = -1
    for idx in range(max(0, min_sent - 1), min(len(clean), max_chars)):
        if clean[idx] in ".!?" and (idx + 1 == len(clean) or clean[idx + 1].isspace()):
            best_sent = idx
    if best_sent >= 0:
        return clean[: best_sent + 1].rstrip()
    cap = max(0, max_chars - 3)
    if cap == 0:
        return "..."[:max_chars]
    if cap < len(clean) and clean[cap].isspace():
        cut = clean[:cap].rstrip(" ,;:-")
        return f"{cut}..." if cut else "..."[:max_chars]
    ws_idx = clean.rfind(" ", 0, cap + 1)
    if ws_idx > 0:
        cut = clean[:ws_idx].rstrip(" ,;:-")
        return f"{cut}..." if cut else f"{clean[:ws_idx].rstrip()}..."
    return f"{clean[:cap]}..."


def is_startup_auth_probe(ev: dict[str, Any]) -> bool:
    """Return True only when ev is transient localhost launcher/CORS/auth-probe noise."""
    if not isinstance(ev, dict):
        return False
    src = str(ev.get("source") or "").strip().lower()
    cat = str(ev.get("category") or "").strip().lower()
    if src not in _PROBE_SOURCES or cat in _NON_PROBE_CATS:
        return False
    status_code = str(ev.get("status_code") or "").strip()
    detail = str(ev.get("detail") or "").strip()
    if "budget" in detail.lower() and not _STARTUP_PROBE_RE.search(detail):
        return False
    return status_code in ("401", "403") or bool(_STARTUP_PROBE_RE.search(detail))


def summarize_probe_vs_active(
    events: list[dict[str, Any]], *, failed_step_samples: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Separate startup auth probe noise from genuine active run errors and failed tool steps."""
    probe_cnt = active_cnt = failed_steps = 0
    active_by_cat: dict[str, int] = {}
    active_samples: list[dict[str, Any]] = []
    probe_sources: set[str] = set()
    for ev in (events or ()):
        if not isinstance(ev, dict):
            continue
        if is_startup_auth_probe(ev):
            probe_cnt += 1
            if src := str(ev.get("source") or "").strip():
                probe_sources.add(src)
            continue
        cat = str(ev.get("category") or "unknown").strip() or "unknown"
        if cat == "canceled_interrupted":
            continue
        active_cnt += 1
        active_by_cat[cat] = active_by_cat.get(cat, 0) + 1
        if len(active_samples) < 8:
            sample = _scrub_evidence_value(dict(ev))
            if "detail" in sample:
                sample["detail"] = trim_insight_copy(str(sample.get("detail") or ""), 200)
            active_samples.append(sample)
    for fs in (failed_step_samples or ()):
        if not isinstance(fs, dict):
            continue
        failed_steps += max(1, int(fs.get("failed_tool_steps") or fs.get("count") or 1))
        if len(active_samples) < 12:
            active_samples.append(_scrub_evidence_value(dict(fs)))
    return {
        "startup_probe_count": probe_cnt, "active_run_error_count": active_cnt, "failed_tool_steps": failed_steps,
        "active_by_category": active_by_cat, "active_samples": active_samples, "probe_sources": sorted(probe_sources),
    }


def _session_title(root_cid: str, db_convs: dict[str, dict[str, Any]], live_sess_map: dict[str, dict[str, Any]]) -> str:
    raw = str((live_sess_map.get(root_cid) or {}).get("title") or (db_convs.get(root_cid) or {}).get("title") or "").strip()
    return trim_insight_copy(raw, 120) if raw else ""


def _index_sessions(
    cids: set[str] | Any, db_convs: dict[str, dict[str, Any]], live_map: dict[str, dict[str, Any]],
    projects_map: dict[str, dict[str, Any]], target_pid: str,
) -> tuple[dict[str, tuple[str, str, str]], dict[str, str], dict[str, set[str]], str]:
    from agy_nexus.project_stats import resolve_session_project_identity, resolve_target_project_id
    id_map: dict[str, tuple[str, str, str]] = {}
    conv_pid: dict[str, str] = {}
    ws_by_pid: dict[str, set[str]] = {}
    seen_meta: dict[str, dict[str, Any]] = {}
    for cid in cids:
        root_cid, pid, pname, wpath = resolve_session_project_identity(cid, db_convs, live_map, projects_map)
        id_map[cid] = (root_cid, pid, pname)
        conv_pid[cid] = conv_pid[root_cid] = pid
        seen_meta.setdefault(pid, {"project_id": pid, "project_name": pname, "workspace_path": wpath})
        if wpath:
            ws_by_pid.setdefault(pid, set()).add(wpath.rstrip("/").lower())
    raw = str(target_pid or "").strip()
    eff_pid = resolve_target_project_id(raw, seen_meta, projects_map) if raw else ""
    return id_map, conv_pid, ws_by_pid, eff_pid


def collect_window_hotspots(
    conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]],
    s_iso: str, e_iso: str, *, live_sess_map: dict[str, dict[str, Any]] | None = None,
    target_pid: str = "", min_edits: int = 4, max_global: int = 6, max_per_project: int = 5,
) -> dict[str, Any]:
    """Roll up windowed day_file_edits and day_rework per root session to identify edit hotspots."""
    live_map = live_sess_map or {}
    id_map, _, _, eff_pid = _index_sessions(conv_cache or {}, db_convs, live_map, projects_map, target_pid)
    root_files: dict[str, dict[str, int]] = {}
    root_rw: dict[str, dict[str, int]] = {}
    root_proj: dict[str, tuple[str, str]] = {}
    rw_loops_by_proj: dict[str, int] = {}

    for cid, cdata in (conv_cache or {}).items():
        if not isinstance(cdata, dict):
            continue
        root_cid, pid, pname = id_map[cid]
        root_proj.setdefault(root_cid, (pid, pname))
        for ds, fmap in (cdata.get("day_file_edits") or {}).items():
            if s_iso <= ds <= e_iso and isinstance(fmap, dict):
                rf = root_files.setdefault(root_cid, {})
                for mod_lbl, cnt in fmap.items():
                    if mod_lbl and mod_lbl != "[sensitive]" and int(cnt or 0) > 0:
                        rf[mod_lbl] = rf.get(mod_lbl, 0) + int(cnt or 0)
        for ds, rw_rec in (cdata.get("day_rework") or {}).items():
            if s_iso <= ds <= e_iso and isinstance(rw_rec, dict):
                rr = root_rw.setdefault(root_cid, {"edit_ops": 0, "rework_loops": 0, "failed_steps": 0})
                loops = int(rw_rec.get("rework_loops") or 0)
                rr["edit_ops"] += int(rw_rec.get("edit_ops") or 0)
                rr["rework_loops"] += loops
                rr["failed_steps"] += int(rw_rec.get("failed_tool_steps") or 0)
                rw_loops_by_proj[pid] = rw_loops_by_proj.get(pid, 0) + loops

    all_clusters: list[dict[str, Any]] = []
    by_proj_all: dict[str, list[dict[str, Any]]] = {}
    for root_cid, fmap in root_files.items():
        pid, pname = root_proj[root_cid]
        rr = root_rw.get(root_cid) or {}
        edit_ops, rework_loops, failed_steps = int(rr.get("edit_ops") or 0), int(rr.get("rework_loops") or 0), int(rr.get("failed_steps") or 0)
        fpc = round(max(0.0, min(100.0, 100.0 - round((rework_loops / edit_ops) * 100.0, 1))), 1) if edit_ops > 0 else None
        s_title = _session_title(root_cid, db_convs, live_map)
        for mod_lbl, edit_count in fmap.items():
            if edit_count < min_edits:
                continue
            item = {
                "project_id": pid, "project_name": pname, "session_id": root_cid, "session_short_id": root_cid[:8],
                "session_title": s_title, "module": mod_lbl, "module_label": mod_lbl, "edit_count": edit_count,
                "failed_steps": failed_steps, "edit_ops": edit_ops, "rework_loops": rework_loops, "first_pass_clean_pct": fpc,
            }
            all_clusters.append(item)
            by_proj_all.setdefault(pid, []).append(item)

    sort_key = lambda r: (-r["edit_count"], -r["rework_loops"], -r["failed_steps"], r["project_id"], r["session_id"], r["module_label"])
    all_clusters.sort(key=sort_key)
    hotspots_by_project = {pid: sorted(rows, key=sort_key)[:max_per_project] for pid, rows in by_proj_all.items()}
    global_hotspots = all_clusters[:max_global]
    return {
        "hotspots": hotspots_by_project.get(eff_pid, []) if eff_pid else global_hotspots,
        "global_hotspots": global_hotspots, "hotspots_by_project": hotspots_by_project,
        "total_clusters": len(by_proj_all.get(eff_pid, [])) if eff_pid else len(all_clusters),
        "rework_loops": rw_loops_by_proj.get(eff_pid, 0) if eff_pid else sum(rw_loops_by_proj.values()),
        "rework_loops_by_project": rw_loops_by_proj,
    }


def collect_low_cache_outliers(
    conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]],
    s_iso: str, e_iso: str, *, live_sess_map: dict[str, dict[str, Any]] | None = None,
    target_pid: str = "", threshold_pct: float = 80.0, limit: int = 5,
) -> dict[str, Any]:
    """Identify sessions with >= 1000 prompt tokens in window and prompt cache hit < threshold_pct."""
    live_map = live_sess_map or {}
    id_map, _, _, eff_pid = _index_sessions(conv_cache or {}, db_convs, live_map, projects_map, target_pid)
    root_tokens: dict[str, list[int]] = {}
    root_proj: dict[str, tuple[str, str]] = {}

    for cid, cdata in (conv_cache or {}).items():
        if not isinstance(cdata, dict):
            continue
        root_cid, pid, pname = id_map[cid]
        root_proj.setdefault(root_cid, (pid, pname))
        d_splits = cdata.get("day_model_token_splits") or {}
        uncached = cached = 0
        rows = (v for ds, m in d_splits.items() if s_iso <= ds <= e_iso and isinstance(m, dict) for v in m.values()) if d_splits else (
            v for sk, v in (cdata.get("slot_1h_planner_splits") or {}).items() if s_iso <= str(sk)[:10] <= e_iso
        )
        for vals in rows:
            if isinstance(vals, (list, tuple)) and len(vals) >= 2:
                uncached += max(0, int(vals[0] or 0))
                cached += max(0, int(vals[1] or 0))
        if uncached or cached:
            acc = root_tokens.setdefault(root_cid, [0, 0])
            acc[0] += uncached; acc[1] += cached

    outliers: list[dict[str, Any]] = []
    for root_cid, (uncached, cached) in root_tokens.items():
        pid, pname = root_proj[root_cid]
        if (eff_pid and pid != eff_pid) or (total_prompt := uncached + cached) < 1000:
            continue
        if (hit_raw := (cached / total_prompt) * 100.0) < threshold_pct:
            outliers.append({
                "project_id": pid, "project_name": pname, "session_id": root_cid, "session_short_id": root_cid[:8],
                "session_title": _session_title(root_cid, db_convs, live_map),
                "cache_hit_pct": round(hit_raw, 1), "uncached_tokens": uncached, "cached_tokens": cached,
            })

    outliers.sort(key=lambda r: (r["cache_hit_pct"], -r["uncached_tokens"], r["session_id"]))
    return {"outliers": outliers[: max(0, int(limit))], "total_outliers": len(outliers), "threshold_pct": float(threshold_pct)}


def _parse_ledger_ts(raw_ts: Any) -> float:
    if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool):
        return float(raw_ts)
    if not (txt := str(raw_ts or "").strip()):
        return 0.0
    try:
        return float(txt)
    except ValueError:
        return parse_iso_epoch(txt)


def _match_workspace_server(row: dict[str, Any], eff_pid: str, raw_pid: str, ws_paths: set[str], ws_names: set[str]) -> bool:
    if str(row.get("scope") or "global").strip().lower() == "global":
        return True
    pids = {str(p).strip() for p in (row.get("project_ids") or ()) if p}
    if sp := str(row.get("project_id") or "").strip():
        pids.add(sp)
    if eff_pid in pids or (raw_pid and raw_pid in pids) or eff_pid.lower() in {p.lower() for p in pids}:
        return True
    if ws_paths & {str(w).strip().rstrip("/").lower() for w in (row.get("workspaces") or ()) if w}:
        return True
    return bool(ws_names & {str(n).strip().lower() for n in (row.get("workspace_names") or ()) if n})


def _attribute_mcp_call(
    srv_raw: str, tool_raw: str, prod_raw: str, door_raw: str,
    exact_low: dict[str, str], norm_items: list[tuple[str, str]],
) -> str:
    if srv_raw:
        s_low = srv_raw.lower()
        if s_low in exact_low:
            return exact_low[s_low]
        s_norm = s_low.replace("-", "_")
        for norm, orig in norm_items:
            if s_norm == norm:
                return orig
    tool_low, prod_low, door_low = tool_raw.lower(), prod_raw.lower(), door_raw.lower()
    tool_norm = tool_low.replace("-", "_")
    if door_low == "praxis" or "praxis" in prod_low or tool_low.startswith(("praxis_", "polyglot_")):
        return exact_low.get("agy-praxis-mcp", "")
    for norm, orig in norm_items:
        if (
            tool_low.startswith((f"mcp_{norm}_", f"{norm}_", f"{orig.lower()}_"))
            or tool_norm.startswith((f"mcp_{norm}_", f"{norm}_"))
            or (prod_low and (orig.lower() in prod_low or norm in prod_low.replace("-", "_")))
        ):
            return orig
    if door_low == "nexus" or "nexus" in prod_low or (tool_low and not tool_low.startswith("mcp_")):
        return exact_low.get("agy-nexus-mcp", "")
    return ""


def _scan_ledger_mcp_calls(
    eff_ledger: Path | None, start_ep: float, end_ep: float, eff_pid: str,
    target_cids: set[str], target_ws: set[str], exact_low: dict[str, str],
    norm_items: list[tuple[str, str]], called_counts: dict[str, int],
) -> None:
    if not (eff_ledger and eff_ledger.is_file() and not eff_ledger.is_symlink()):
        return
    try:
        fd = os.open(str(eff_ledger), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return
    with os.fdopen(fd, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.lstrip().startswith("{"):
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if not isinstance(rec, dict):
                continue
            rpc, tool = str(rec.get("rpc") or "").strip().lower(), str(rec.get("tool") or "").strip()
            if (rpc and rpc not in ("tools/call", "-")) or tool == "-" or tool.startswith("[rpc:"):
                continue
            ep = _parse_ledger_ts(rec.get("ts") if rec.get("ts") is not None else rec.get("timestamp"))
            if ep <= 0.0 or not (start_ep <= ep <= end_ep):
                continue
            if eff_pid:
                r_pid = str(rec.get("project_id") or "").strip()
                r_cid = str(rec.get("conv_id") or rec.get("session_id") or rec.get("conversation_id") or "").strip()
                r_ws = str(rec.get("workspace") or rec.get("workspace_path") or "").strip().rstrip("/").lower()
                if not ((r_pid and r_pid.lower() == eff_pid.lower()) or (r_cid and r_cid in target_cids) or (r_ws and r_ws in target_ws)):
                    continue
            if hit := _attribute_mcp_call(str(rec.get("server") or "").strip(), tool, str(rec.get("product") or ""), str(rec.get("doorway") or ""), exact_low, norm_items):
                called_counts[hit] = called_counts.get(hit, 0) + 1


def collect_unused_mcp_servers(
    bg_dir: Path | None, data_dir: Path | None, conv_cache: dict[str, dict[str, Any]],
    db_convs: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]],
    s_iso: str, e_iso: str, start_ep: float, end_ep: float, *,
    live_sess_map: dict[str, dict[str, Any]] | None = None, target_pid: str = "",
    schema_servers: list[dict[str, Any]] | None = None, ledger_path: Path | None = None,
) -> dict[str, Any]:
    """Find enabled MCP servers with zero recorded calls across full wire ledger and transcript day_mcp_calls."""
    live_map = live_sess_map or {}
    raw_servers = schema_servers
    if raw_servers is None:
        from agy_nexus.wire_schemas import build_protocol_handshakes, resolve_schema_data_dir
        hs = build_protocol_handshakes([], [], data_dir or resolve_schema_data_dir(bg_dir, data_dir), max_servers=64, include_live_local=False, bg_dir=bg_dir, allow_stale=True)
        raw_servers = hs.get("mcp_servers") or hs.get("schema_servers") or []

    id_map, conv_pid_map, ws_by_pid, eff_pid = _index_sessions(set(conv_cache or {}) | set(db_convs or {}), db_convs, live_map, projects_map, target_pid)
    target_cids = {cid for cid, pid in conv_pid_map.items() if eff_pid and pid == eff_pid}
    target_ws = set(ws_by_pid.get(eff_pid, set())) | {str(pw).rstrip("/").lower() for pw in ((projects_map.get(eff_pid) or {}).get("workspace_paths") or ()) if pw}
    target_names = {Path(w).name.lower() for w in target_ws if w}
    if pname := str((projects_map.get(eff_pid) or {}).get("name") or "").strip().lower():
        target_names.add(pname)
    elif eff_pid:
        for _, pid, pn in id_map.values():
            if pid == eff_pid and pn:
                target_names.add(pn.lower()); break

    scoped_enabled: list[dict[str, Any]] = []
    for r in (raw_servers or ()):
        if not isinstance(r, dict) or r.get("disabled_in_config") or not r.get("enabled", True):
            continue
        if not (srv := str(r.get("server") or "").strip()) or (eff_pid and not _match_workspace_server(r, eff_pid, target_pid, target_ws, target_names)):
            continue
        kb = float(r["schema_kb"]) if r.get("schema_kb") is not None else round(int(r.get("schema_bytes") or 0) / 1024.0, 1)
        scoped_enabled.append({"server": srv, "scope": str(r.get("scope") or "global").strip().lower(), "schema_kb": round(kb, 1), "tool_count": int(r.get("tool_count") or 0)})

    exact_low = {r["server"].lower(): r["server"] for r in scoped_enabled}
    norm_items = sorted({r["server"].lower().replace("-", "_"): r["server"] for r in scoped_enabled}.items(), key=lambda kv: -len(kv[0]))
    called_counts: dict[str, int] = {}

    for cid, cdata in (conv_cache or {}).items():
        if not isinstance(cdata, dict) or (eff_pid and conv_pid_map.get(cid) != eff_pid):
            continue
        for ds, m_map in (cdata.get("day_mcp_calls") or {}).items():
            if s_iso <= ds <= e_iso and isinstance(m_map, dict):
                for raw_k, cnt_v in m_map.items():
                    if (cnt := int(cnt_v or 0)) > 0:
                        ks = str(raw_k or "").strip()
                        if hit := _attribute_mcp_call("" if ks.startswith("_tool:") else ks, ks[6:] if ks.startswith("_tool:") else "", "", "", exact_low, norm_items):
                            called_counts[hit] = called_counts.get(hit, 0) + cnt

    eff_ledger = ledger_path if ledger_path is not None else ((bg_dir / "mcp_telemetry_ledger.jsonl") if bg_dir else None)
    _scan_ledger_mcp_calls(eff_ledger, start_ep, end_ep, eff_pid, target_cids, target_ws, exact_low, norm_items, called_counts)
    unused_mcps = sorted((r for r in scoped_enabled if called_counts.get(r["server"], 0) == 0), key=lambda r: (-r["schema_kb"], -r["tool_count"], r["server"]))
    return {
        "unused_mcps": unused_mcps, "unused_count": len(unused_mcps),
        "unused_global_count": sum(1 for r in unused_mcps if r["scope"] == "global"),
        "unused_workspace_count": sum(1 for r in unused_mcps if r["scope"] == "workspace"),
        "unused_schema_kb": round(sum(r["schema_kb"] for r in unused_mcps), 1),
        "called_counts": dict(sorted(called_counts.items())),
        "total_enabled_servers": len(scoped_enabled),
        "total_enabled_schema_kb": round(sum(r["schema_kb"] for r in scoped_enabled), 1),
    }
