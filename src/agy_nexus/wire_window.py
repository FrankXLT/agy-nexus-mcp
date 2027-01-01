#!/usr/bin/env python3
"""
agy-nexus-mcp — Full-Span MCP Wire Telemetry Window Filtering & Stratified Sampling
"""

from __future__ import annotations

from collections import Counter, deque
from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import stat
from typing import Any, Callable

from agy_nexus.wire_time_buckets import compute_wire_time_payload, empty_wire_time_payload, enrich_subtools_recency

_IDE_WORD_RE = re.compile(r"\bide\b")


def classify_wire_transport(product: str) -> str:
    """Classify a wire product label into 'local_ide' or 'gemini_cap'."""
    low = str(product or "").lower()
    if any(tok in low for tok in ("antigravity", "praxis", "polyglot", "dashboard")) or _IDE_WORD_RE.search(low):
        return "local_ide"
    if any(tok in low for tok in ("gemini", "cloud", "mobile", "web")):
        return "gemini_cap"
    return "local_ide"


def _transport_rollup(gem_calls: int, ide_calls: int) -> str:
    if gem_calls > 0 and ide_calls > 0:
        return "mixed"
    return "gemini_cap" if gem_calls > 0 else "local_ide"


def _percentile(sorted_vals: list[float], pct: float) -> float:
    """Return linear-interpolated percentile from a pre-sorted list of floats."""
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return float(sorted_vals[0])
    pos = (n - 1) * (pct / 100.0)
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return float(sorted_vals[lo])
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo))


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, int):
        return val
    try:
        return int(val)
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        num = float(val)
        return int(num) if math.isfinite(num) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _reject_json_constant(val: str) -> Any:
    raise ValueError(f"Invalid JSON constant: {val}")


def _default_is_handshake(rec: dict[str, Any]) -> bool:
    rpc_val, tool_low = str(rec.get("rpc") or "").strip().lower(), str(rec.get("tool") or "").strip().lower()
    return (bool(rpc_val) and rpc_val not in ("tools/call", "-")) or tool_low in ("-", "prompts/list", "resources/list", "tools/list", "initialize", "ping") or tool_low.startswith(("[rpc:", "notifications/"))


def _default_effective_product(rec: dict[str, Any]) -> str:
    if str(rec.get("tool") or "").strip().lower().startswith(("polyglot_", "praxis_")) or str(rec.get("doorway") or "").lower() == "praxis":
        return "Antigravity IDE (Praxis MCP)"
    return str(rec.get("product") or "Gemini MCP Client")


def _default_parse_subtool_key(rec: dict[str, Any]) -> tuple[str, str]:
    t = str(rec.get("tool") or "").strip()
    if t.startswith("mcp_") and len(p := t[4:].split("_", 1)) == 2 and all(p):
        return p[0], p[1]
    if t.startswith(("praxis_", "polyglot_")):
        return "agy-praxis", t
    return (str(rec.get("server") or "").strip() or "agy-nexus"), t


def _rec_kb(rec: dict[str, Any]) -> float:
    raw_bytes = rec.get("bytes")
    if raw_bytes is not None and not isinstance(raw_bytes, bool):
        b = _safe_float(raw_bytes, math.nan)
        if math.isfinite(b) and b >= 0.0:
            return round(b / 1024.0, 3)
    if rec.get("kb") is not None:
        kb = _safe_float(rec.get("kb"), math.nan)
        if math.isfinite(kb):
            return max(0.0, kb)
    return 0.0


def _rec_under_20kb(rec: dict[str, Any], kb: float) -> bool:
    u = rec.get("under_20kb_budget")
    return (kb <= 20.0) and (u is not False)


def build_top_subtools(
    tool_recs: list[dict[str, Any]],
    eff_prod: Callable[[dict[str, Any]], str] = _default_effective_product,
) -> list[dict[str, Any]]:
    """Aggregate per-(server, subtool) metrics, transport attribution, and P50/P95 percentiles."""
    tot_b, tot_c = sum(max(0, _safe_int(r.get("bytes"), 0)) for r in tool_recs), len(tool_recs)
    acc: dict[tuple[str, str], dict[str, Any]] = {}
    for r in tool_recs:
        srv, sub = _default_parse_subtool_key(r)
        b, kb, ms = max(0, _safe_int(r.get("bytes"), 0)), _rec_kb(r), max(0.0, _safe_float(r.get("duration_ms"), 0.0))
        prod, u20 = eff_prod(r), _rec_under_20kb(r, kb)
        tr = classify_wire_transport(prod)
        g = acc.setdefault((srv, sub), {"calls": 0, "bytes": 0, "kb": 0.0, "mkb": 0.0, "ms": 0.0, "mms": 0.0, "u20": 0, "prods": Counter(), "kb_vals": [], "ms_vals": [], "gem_calls": 0, "ide_calls": 0, "gem_u20": 0, "gem_over": 0})
        g["calls"] += 1; g["bytes"] += b; g["kb"] += kb; g["mkb"] = max(g["mkb"], kb)
        g["ms"] += ms; g["mms"] = max(g["mms"], ms); g["u20"] += int(u20); g["prods"][prod] += 1
        g["kb_vals"].append(kb); g["ms_vals"].append(ms)
        if tr == "gemini_cap":
            g["gem_calls"] += 1
            if u20:
                g["gem_u20"] += 1
            else:
                g["gem_over"] += 1
        else:
            g["ide_calls"] += 1
    rows: list[dict[str, Any]] = []
    for (s, sub), g in acc.items():
        kb_s, ms_s, gc, ic = sorted(g["kb_vals"]), sorted(g["ms_vals"]), g["gem_calls"], g["ide_calls"]
        rows.append({
            "server": s, "subtool": sub, "display_name": f"{s}:{sub}",
            "product": g["prods"].most_common(1)[0][0], "transport": _transport_rollup(gc, ic),
            "calls": g["calls"], "bytes": g["bytes"],
            "wire_share_pct": round((g["bytes"] / tot_b * 100.0) if tot_b > 0 else (g["calls"] / max(1, tot_c) * 100.0), 1),
            "avg_kb": round(g["kb"] / g["calls"], 3), "max_kb": round(g["mkb"], 3),
            "p50_kb": round(_percentile(kb_s, 50.0), 3), "p95_kb": round(_percentile(kb_s, 95.0), 3),
            "avg_ms": round(g["ms"] / g["calls"], 2), "max_ms": round(g["mms"], 2),
            "p50_ms": round(_percentile(ms_s, 50.0), 2), "p95_ms": round(_percentile(ms_s, 95.0), 2),
            "under_20kb_pct": round(g["u20"] / g["calls"] * 100.0, 1),
            "gemini_calls": gc, "local_ide_calls": ic, "gemini_over_20kb_count": g["gem_over"],
            "gemini_under_20kb_pct": round((g["gem_u20"] / gc) * 100.0, 1) if gc > 0 else None,
        })
    return sorted(rows, key=lambda x: (-x["calls"], -x["bytes"], x["display_name"]))


_default_build_top_subtools = build_top_subtools


def _dedupe_key(rec: dict[str, Any]) -> tuple[float | str, str, int, float]:
    ts_raw = rec.get("ts") if rec.get("ts") not in (None, "") else (rec.get("timestamp") or "")
    _, ep = _parse_record_dt(rec, timezone.utc)
    ts_norm: float | str = round(ep, 3) if (ep is not None and math.isfinite(ep)) else str(ts_raw)
    return (ts_norm, str(rec.get("tool") or ""), _safe_int(rec.get("bytes"), 0), _safe_float(rec.get("duration_ms"), 0.0))


def _stream_ledger_jsonl(ledger_path: Path, *, max_lines: int | None = 100000) -> list[dict[str, Any]]:
    """Stream JSONL ledger safely, skipping symlinks and tolerating corrupt JSON lines."""
    if not hasattr(os, "O_NOFOLLOW") and ledger_path.is_symlink():
        return []
    cap = 100000 if max_lines is None else max(1, min(_safe_int(max_lines, 100000), 100000))
    buf: deque[dict[str, Any]] = deque(maxlen=cap)
    try:
        fd = os.open(ledger_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return []
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return []
        fh = os.fdopen(fd, "r", encoding="utf-8", errors="replace")
    except OSError:
        os.close(fd)
        return []
    try:
        with fh:
            for raw in fh:
                if not (s := raw.strip()).startswith("{"):
                    continue
                try:
                    obj = json.loads(s, parse_constant=_reject_json_constant)
                except Exception:
                    continue
                if isinstance(obj, dict):
                    buf.append(obj)
    except OSError:
        return []
    return list(buf)


def load_merged_wire_records(
    bg_dir: Path | None,
    ring_records: list[dict[str, Any]],
    *,
    full_ledger: bool = False,
    max_ring: int = 500,
    is_handshake_fn: Callable[[dict[str, Any]], bool] | None = None,
) -> list[dict[str, Any]]:
    """Load wire telemetry from ledger + ring, streaming full ledger when full_ledger=True."""
    ring_list = [r for r in (ring_records or ()) if isinstance(r, dict)]
    ledger_path = (Path(bg_dir) / "mcp_telemetry_ledger.jsonl") if bg_dir is not None else None
    if not full_ledger:
        l_recs = _stream_ledger_jsonl(ledger_path, max_lines=max_ring) if ledger_path else []
        is_hs = is_handshake_fn or _default_is_handshake
        if l_recs and (not ring_list or sum(1 for x in l_recs if not is_hs(x)) > sum(1 for x in ring_list if not is_hs(x))):
            return l_recs
        return ring_list
    ledger_recs = _stream_ledger_jsonl(ledger_path, max_lines=100000) if ledger_path else []
    ledger_counts = Counter(_dedupe_key(r) for r in ledger_recs)
    merged = list(ledger_recs)
    for r in ring_list:
        k = _dedupe_key(r)
        if ledger_counts[k] > 0:
            ledger_counts[k] -= 1
        else:
            merged.append(r)
    return merged


def _parse_record_dt(rec: dict[str, Any], tz: Any) -> tuple[str | None, float | None]:
    raw = rec.get("ts") if rec.get("ts") not in (None, "") else rec.get("timestamp")
    if raw is None or raw == "":
        return None, None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        try:
            ep = float(raw)
            if not math.isfinite(ep):
                return None, None
            return datetime.fromtimestamp(ep, tz=timezone.utc).astimezone(tz).strftime("%Y-%m-%d"), ep
        except Exception: return None, None
    if not (s := str(raw).strip()):
        return None, None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        try:
            d = date.fromisoformat(s)
            return s, datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()
        except Exception: return None, None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        dt_utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
        dt_loc, ep = dt_utc.astimezone(tz), dt_utc.timestamp()
        if not math.isfinite(ep):
            return None, None
        return f"{dt_loc.year:04d}-{dt_loc.month:02d}-{dt_loc.day:02d}", ep
    except Exception:
        return None, None


def _matches_project(rec: dict[str, Any], proj: str, cids: set[str], ws_set: set[str]) -> bool:
    rp = str(rec.get("project_id") or "").strip()
    if rp:
        return rp == proj if proj else False
    if cids and any(str(rec.get(k) or "").strip() in cids for k in ("conv_id", "session_id", "conversation_id")):
        return True
    return bool(ws_set and any((w := str(rec.get(k) or "").strip()) and os.path.normpath(w) in ws_set for k in ("workspace", "workspace_path")))


def _pick_evenly_spaced(indices: list[int], count: int) -> list[int]:
    if count <= 0 or not indices: return []
    if count >= len(indices): return list(indices)
    if count == 1: return [indices[-1]]
    span = len(indices) - 1
    return [indices[round(i * span / (count - 1))] for i in range(count)]


def _enrich_window_call(r: dict[str, Any], eff_prod: Callable[[dict[str, Any]], str]) -> dict[str, Any]:
    prod = eff_prod(r)
    srv, _ = _default_parse_subtool_key(r)
    return {**r, "kb": _rec_kb(r), "product": prod, "server": srv, "transport": classify_wire_transport(prod)}


def _select_window_calls(tool_recs: list[dict[str, Any]], eff_lim: int, eff_prod: Callable[[dict[str, Any]], str]) -> list[dict[str, Any]]:
    if len(tool_recs) <= eff_lim:
        return [_enrich_window_call(r, eff_prod) for r in tool_recs]
    gem_over_idx: list[int] = []
    rest_idx: list[int] = []
    for idx, r in enumerate(tool_recs):
        kb = _rec_kb(r)
        is_gem_over = classify_wire_transport(eff_prod(r)) == "gemini_cap" and (not _rec_under_20kb(r, kb))
        (gem_over_idx if is_gem_over else rest_idx).append(idx)
    if len(gem_over_idx) >= eff_lim:
        chosen = _pick_evenly_spaced(gem_over_idx, eff_lim)
    else:
        chosen = sorted(gem_over_idx + _pick_evenly_spaced(rest_idx, eff_lim - len(gem_over_idx)))
    return [_enrich_window_call(tool_recs[i], eff_prod) for i in chosen]


def _aggregate_wire_records(tool_recs: list[dict[str, Any]], eff_prod: Callable[[dict[str, Any]], str]) -> dict[str, Any]:
    """Compute 100%-window KPIs, transport breakdown, by_product, and by_server rollup."""
    kb_vals: list[float] = []
    compliant, tot_tokens, by_prod = 0, 0, {}
    gem_calls, gem_over, ide_calls, ide_over = 0, 0, 0, 0
    srv_acc: dict[str, dict[str, int]] = {}
    for x in tool_recs:
        b, kb = max(0, _safe_int(x.get("bytes"), 0)), _rec_kb(x)
        tok = max(0, _safe_int(x.get("est_tokens"), 0)) or round(b / 4.0)
        u20, prod = _rec_under_20kb(x, kb), eff_prod(x)
        tr = classify_wire_transport(prod)
        srv, _ = _default_parse_subtool_key(x)
        kb_vals.append(kb)
        compliant += int(u20)
        tot_tokens += tok
        prec = by_prod.setdefault(prod, {"calls": 0, "tokens": 0, "bytes": 0})
        prec["calls"] += 1; prec["tokens"] += tok; prec["bytes"] += b
        srec = srv_acc.setdefault(srv, {"calls": 0, "bytes": 0, "gemini_calls": 0, "local_ide_calls": 0, "gemini_over_20kb_calls": 0})
        srec["calls"] += 1; srec["bytes"] += b
        if tr == "gemini_cap":
            gem_calls += 1; srec["gemini_calls"] += 1
            if not u20:
                gem_over += 1; srec["gemini_over_20kb_calls"] += 1
        else:
            ide_calls += 1; srec["local_ide_calls"] += 1
            if not u20:
                ide_over += 1
    by_server = {
        srv: {"calls": v["calls"], "bytes": v["bytes"], "kb": round(v["bytes"] / 1024.0, 3), "transport": _transport_rollup(v["gemini_calls"], v["local_ide_calls"]), "gemini_calls": v["gemini_calls"], "local_ide_calls": v["local_ide_calls"], "gemini_over_20kb_calls": v["gemini_over_20kb_calls"]}
        for srv, v in sorted(srv_acc.items(), key=lambda kv: (-kv[1]["calls"], -kv[1]["bytes"], kv[0]))
    }
    return {
        "avg_kb": round(sum(kb_vals) / len(kb_vals), 3), "max_kb": round(max(kb_vals), 3),
        "total_mcp_tokens": tot_tokens, "budget_compliance_pct": round((compliant / len(tool_recs)) * 100.0, 1),
        "gemini_calls": gem_calls, "gemini_over_20kb_calls": gem_over,
        "gemini_compliance_pct": round(((gem_calls - gem_over) / gem_calls) * 100.0, 1) if gem_calls > 0 else 100.0,
        "local_ide_calls": ide_calls, "local_ide_over_20kb_calls": ide_over,
        "by_product": by_prod, "by_server": by_server,
    }


def summarize_wire_window(
    records: list[dict[str, Any]],
    *,
    start_date: str = "",
    end_date: str = "",
    project_id: str = "",
    scoped_cids: set[str] | None = None,
    scoped_workspaces: set[str] | None = None,
    limit: int = 10000,
    protocol_handshakes: dict[str, Any] | None = None,
    build_top_subtools_fn: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
    effective_product_fn: Callable[[dict[str, Any]], str] | None = None,
    is_handshake_fn: Callable[[dict[str, Any]], bool] | None = None,
    display_tz: Any = None,
) -> dict[str, Any]:
    """Filter, aggregate 100% KPIs, and stratify-sample MCP wire telemetry across a date/project window."""
    tz, s_date, e_date = display_tz or timezone.utc, str(start_date or "").strip(), str(end_date or "").strip()
    has_bounds, proj = bool(s_date or e_date), str(project_id or "").strip()
    cids = {str(c).strip() for c in (scoped_cids or ()) if str(c).strip()}
    ws_set = {os.path.normpath(str(w).strip()) for w in (scoped_workspaces or ()) if str(w).strip()}
    is_hs, eff_prod = is_handshake_fn or _default_is_handshake, effective_product_fn or _default_effective_product
    hs = protocol_handshakes if protocol_handshakes is not None else {"calls": 0, "schema_servers": []}
    eff_lim = max(1, min(_safe_int(limit, 10000), 10000))

    matched: list[tuple[float | None, dict[str, Any]]] = []
    for r in records or ():
        if not isinstance(r, dict) or is_hs(r):
            continue
        ev_date, ep = _parse_record_dt(r, tz)
        if has_bounds and (not ev_date or (s_date and ev_date < s_date) or (e_date and ev_date > e_date)):
            continue
        if (proj or cids or ws_set) and not _matches_project(r, proj, cids, ws_set):
            continue
        matched.append((ep, r))

    if not matched:
        return {
            "total_recorded_calls": 0, "plotted_calls_count": 0, "truncated": False, "window_start": s_date, "window_end": e_date,
            "avg_kb": 0.0, "max_kb": 0.0, "total_mcp_tokens": 0, "budget_compliance_pct": 100.0,
            "gemini_calls": 0, "gemini_over_20kb_calls": 0, "gemini_compliance_pct": 100.0,
            "local_ide_calls": 0, "local_ide_over_20kb_calls": 0, "by_product": {}, "by_server": {},
            "protocol_handshakes": hs, "schema_servers": hs.get("schema_servers", []),
            "top_subtools": [], "recent_calls": [], "window_calls": [],
            **empty_wire_time_payload(),
        }

    matched.sort(key=lambda item: (item[0] is not None, float(item[0]) if item[0] is not None else 0.0))
    tool_recs = [r for _, r in matched]
    window_calls = _select_window_calls(tool_recs, eff_lim, eff_prod)
    agg = _aggregate_wire_records(tool_recs, eff_prod)
    top_subtools = build_top_subtools_fn(tool_recs) if build_top_subtools_fn else build_top_subtools(tool_recs, eff_prod)
    time_payload = compute_wire_time_payload(
        matched, start_date=s_date, end_date=e_date, display_tz=tz, eff_prod=eff_prod,
        classify_transport_fn=classify_wire_transport, parse_subtool_fn=_default_parse_subtool_key,
        rec_kb_fn=_rec_kb, rec_under_20kb_fn=_rec_under_20kb, percentile_fn=_percentile,
        by_server=agg["by_server"], top_subtools=top_subtools,
    )
    top_subtools = enrich_subtools_recency(
        top_subtools, matched, time_payload["window_anchor_ts"], total_calls=len(tool_recs),
        eff_prod=eff_prod, classify_transport_fn=classify_wire_transport, parse_subtool_fn=_default_parse_subtool_key,
        rec_kb_fn=_rec_kb, rec_under_20kb_fn=_rec_under_20kb, percentile_fn=_percentile,
    )
    return {
        "total_recorded_calls": len(tool_recs), "plotted_calls_count": len(window_calls), "truncated": len(tool_recs) > len(window_calls),
        "window_start": s_date, "window_end": e_date, **agg, **time_payload,
        "protocol_handshakes": hs, "schema_servers": hs.get("schema_servers", []),
        "top_subtools": top_subtools, "recent_calls": list(reversed(window_calls[-250:])), "window_calls": window_calls,
    }
