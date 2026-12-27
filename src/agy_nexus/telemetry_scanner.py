#!/usr/bin/env python3
"""
agy-nexus-mcp — Wire Telemetry Ledger, Quota & Resets & Transcript Mtime Scanner
"""

from __future__ import annotations

import hashlib, json, os, re, sqlite3, threading, time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from agy_nexus.catalog_report import record_unmapped_model_hit
from agy_nexus.digest_evidence import record_file_edit, record_step_mcp_calls
from agy_nexus.file_lock import LOCK_EX, LOCK_UN, flock
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.model_pricing import (classify_model_key, classify_model_key_status, compute_step_cost_micros, get_canonical_model_keys, get_placeholder_map, get_pool_target_split, get_target_allocation_map, split_estimated_tokens)
from agy_nexus.speed_telemetry import finalize_turn_state, step_turn_state
from agy_nexus.wire_schemas import build_protocol_handshakes, resolve_schema_data_dir

CACHE_VERSION = 12
_WIRE_RING_LOCK, _CACHE_LOCK = threading.Lock(), threading.Lock()
WIRE_TELEMETRY_RING: list[dict[str, Any]] = []
MAX_WIRE_RING = 500
MODEL_CHANGE_RE = re.compile(r"changed setting `?Model Selection`? from .+? to `?([^\n`]+?)`?\.(?:\s+No need|\s*</USER_SETTINGS_CHANGE>|\s*$)", re.MULTILINE)
_FULL_WRITE_TOOLS = frozenset({"write_to_file", "create_file", "notebook_edit"})
_EDIT_TOOLS = _FULL_WRITE_TOOLS | frozenset({"replace_file_content", "multi_replace_file_content", "replace_content", "replace_in_files", "replace_symbol_body", "insert_after_symbol", "insert_before_symbol", "edit_file"})
_READ_TOOLS = frozenset({"view_file", "read_resource", "web_url_read", "read_url_content", "read_file", "view_code_item", "view_file_outline"})
_FILE_PATH_KEYS = ("TargetFile", "target_file", "AbsolutePath", "absolute_path", "relative_path", "file_path", "filepath", "path", "NotebookPath")
_OLD_CODE_KEYS = ("TargetContent", "target_content", "old_str", "OldText")
_EDIT_CODE_KEYS = ("CodeContent", "code_content", "ReplacementContent", "replacement_content", "body", "Content", "content", "new_str", "ReplacementText")
ANTIGRAVITY_MODEL_PLACEHOLDERS: dict[str, dict[str, str]] = get_placeholder_map()

def _parse_iso_ts(raw: str, fallback: float) -> float:
    if cr := str(raw or "").strip():
        try:
            dt = datetime.fromisoformat(cr.replace("Z", "+00:00"))
            return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).timestamp()
        except Exception: pass
    return fallback

def _load_subagent_conv_ids(db_file: Path) -> set[str]:
    if not db_file.is_file(): return set()
    try:
        with sqlite3.connect(f"file:{db_file}?mode=ro", uri=True, timeout=1.0) as con:
            return {str(r[0] or "").strip() for r in con.execute("SELECT conversation_id FROM conversation_summaries WHERE parent_conversation_id IS NOT NULL AND parent_conversation_id != ''").fetchall() if r and r[0]}
    except Exception: return set()

def _scan_transcript_tail_model(t_path: Path, t_mtime: float, ph_map: dict[str, dict[str, str]]) -> tuple[float, str] | None:
    try:
        fsize = t_path.stat().st_size
        with open(t_path, "rb") as f:
            if fsize > 65536: f.seek(fsize - 65536); f.readline()
            lines = f.read().decode("utf-8", errors="replace").splitlines()
    except OSError: return None
    for raw in reversed(lines):
        if not (s := raw.strip()).startswith("{"): continue
        try: obj = json.loads(s)
        except Exception: continue
        if not isinstance(obj, dict): continue
        c_txt, raw_m, cand = str(obj.get("content") or ""), str(obj.get("model") or "").strip(), ""
        if "Model Selection" in c_txt and (m_hits := MODEL_CHANGE_RE.findall(c_txt)):
            raw_sel = m_hits[-1].strip()
            if raw_sel in ph_map or classify_model_key_status(raw_sel, "")[1]: cand = raw_sel
        if not cand and raw_m and (raw_m in ph_map or classify_model_key_status(raw_m, "")[1]): cand = raw_m
        if cand: return _parse_iso_ts(str(obj.get("created_at") or ""), t_mtime), cand
    return None

def _default_data_dir() -> Path:
    return Path(os.getenv("AGY_DATA_DIR", str(Path.home() / ".gemini/antigravity"))).expanduser()

def get_active_mainchat_model(data_dir: Path | None = None) -> dict[str, Any]:
    """Read last_selected_agent_model and recent root transcript turns to resolve active main-chat model."""
    base = data_dir or _default_data_dir()
    pb_file, pb_raw_ph, pb_mtime, pb_date = base / "antigravity_state.pbtxt", "", 0.0, ""
    if pb_file.is_file():
        try:
            if m := re.search(r'last_selected_agent_model:\s*"?([A-Za-z0-9_.-]+)"?', pb_file.read_text(encoding="utf-8", errors="replace")): pb_raw_ph = m.group(1).strip()
            pb_mtime = pb_file.stat().st_mtime; pb_date = datetime.fromtimestamp(pb_mtime, tz=timezone.utc).strftime("%Y-%m-%d")
        except Exception: pass
    ph_map, brain_dir, best_turn = get_placeholder_map(), base / "brain", None
    if brain_dir.is_dir():
        sub_cids, cands = _load_subagent_conv_ids(base / "conversation_summaries.db"), []
        for entry in brain_dir.iterdir():
            if not entry.is_dir() or entry.name.startswith(".") or entry.name in sub_cids: continue
            if (tp := entry / ".system_generated" / "logs" / "transcript.jsonl").is_file():
                try: cands.append((tp.stat().st_mtime, tp))
                except OSError: pass
        for t_mtime, tp in sorted(cands, key=lambda x: x[0], reverse=True)[:6]:
            if (hit := _scan_transcript_tail_model(tp, t_mtime, ph_map)) and (best_turn is None or hit[0] > best_turn[0]): best_turn = hit
    raw_ph, switched_iso, source = (best_turn[1], datetime.fromtimestamp(best_turn[0], tz=timezone.utc).strftime("%Y-%m-%d"), "recent_turn") if (best_turn and (not pb_raw_ph or best_turn[0] > pb_mtime)) else ((pb_raw_ph or "MODEL_PLACEHOLDER_M427"), pb_date, "antigravity_state")
    if raw_ph in ph_map: info = dict(ph_map[raw_ph])
    else:
        mk = classify_model_key(raw_ph, "")
        tmap = get_target_allocation_map("ultra-20x").get(mk) or {"label": "Gemini 4 Carbon", "pool": "Google 20x", "pool_key": "google"}
        info = {"id": raw_ph, "model_key": mk, "label": str(tmap["label"]), "pool": str(tmap["pool"]), "pool_key": str(tmap.get("pool_key") or "google"), "subagent_inherit": str(tmap["label"])}
    info["state_updated_date"], info["source"] = switched_iso, source
    return info

def get_display_tz() -> Any:
    if tz_env := (os.getenv("AGY_TIMEZONE") or os.getenv("TZ") or "").strip():
        try: return ZoneInfo(tz_env)
        except Exception: pass
    local_tz = datetime.now().astimezone().tzinfo
    if local_tz and str(local_tz) not in ("UTC", "Etc/UTC"): return local_tz
    try: return ZoneInfo("America/New_York")
    except Exception: return timezone.utc

DISPLAY_TZ = get_display_tz()
MODEL_TARGET_ALLOCATION = {"ultra-20x": get_target_allocation_map("ultra-20x"), "ultra-5x": get_target_allocation_map("ultra-5x")}

def detect_product_name(raw_product: str = "", user_agent: str = "", tool_name: str = "", doorway: str = "") -> str:
    raw_low, tool_low, door_low = (raw_product or "").lower(), (tool_name or "").lower(), (doorway or "").lower()
    if door_low == "praxis" or "praxis" in raw_low or "polyglot" in raw_low or tool_low.startswith(("polyglot_", "praxis_")): return "Antigravity IDE (Praxis MCP)"
    if "antigravity" in raw_low: return "Antigravity IDE"
    s = f"{raw_product or ''} {user_agent or ''}".lower()
    if any(k in s for k in ("mobile", "android", "iphone", "gsa/")): return "Gemini Mobile"
    if "web_ui" in tool_low or "web_stats" in tool_low or "mozilla" in s: return "Web Dashboard"
    if "antigravity" in s or "agy" in s: return "Antigravity IDE"
    if any(k in s for k in ("gemini", "google", "vertex", "http-client")): return "Gemini Web / Cloud MCP"
    return raw_product.strip() or "Gemini MCP Client"

def _is_handshake_record(rec: dict[str, Any]) -> bool:
    rpc_val, tool_low = str(rec.get("rpc") or "").strip().lower(), str(rec.get("tool") or "").strip().lower()
    return (bool(rpc_val) and rpc_val not in ("tools/call", "-")) or tool_low in ("-", "prompts/list", "resources/list", "tools/list", "initialize", "ping") or tool_low.startswith(("[rpc:", "notifications/"))

def _effective_record_product(rec: dict[str, Any]) -> str:
    if str(rec.get("tool") or "").strip().lower().startswith(("polyglot_", "praxis_")) or str(rec.get("doorway") or "").lower() == "praxis": return "Antigravity IDE (Praxis MCP)"
    return str(rec.get("product") or "Gemini MCP Client")

def record_wire_telemetry(tool_or_event: str | dict[str, Any], payload_or_bg_dir: Any = "", duration_ms: float = 0.0, *, bg_dir: Path | None = None, product: str = "", reported_tokens: int = 0) -> dict[str, Any]:
    """Record wire payload size, estimated context tokens, product source, and latency for MCP calls."""
    req_bytes, user_agent, rpc_kind, doorway = 0, "", "", ""
    if isinstance(tool_or_event, dict):
        d = tool_or_event
        byte_len, req_bytes, rpc_kind, doorway = int(d.get("bytes", 0) or 0), int(d.get("req_bytes", 0) or 0), str(d.get("rpc") or "").strip(), str(d.get("doorway") or "").strip()
        raw_t = str(d.get("tool") or "").strip()
        tool_name = raw_t if (raw_t and raw_t != "-") else (f"[rpc:{rpc_kind}]" if rpc_kind and rpc_kind not in ("-", "tools/call") else (raw_t or rpc_kind or "mcp"))
        dur, product, user_agent, reported_tokens = float(d.get("ms", duration_ms) or 0.0), str(d.get("product") or product or ""), str(d.get("user_agent") or ""), int(d.get("reported_tokens", reported_tokens) or 0)
        bg_dir = payload_or_bg_dir if (isinstance(payload_or_bg_dir, Path) and bg_dir is None) else bg_dir
    else:
        byte_len, tool_name, dur = len(str(payload_or_bg_dir or "").encode("utf-8")), str(tool_or_event or "mcp"), float(duration_ms or 0.0)
        rpc_kind = "tools/call" if tool_name not in ("-", "") and not tool_name.startswith("[rpc:") else ""
    eff_rpc = rpc_kind or ("tools/call" if tool_name != "-" and not tool_name.startswith("[rpc:") else "")
    est_tokens = reported_tokens if reported_tokens > 0 else max(1, round((byte_len + req_bytes) / 4.0))
    entry = {"ts": datetime.now(timezone.utc).isoformat(), "rpc": eff_rpc, "tool": tool_name, "product": detect_product_name(product, user_agent, tool_name, doorway=doorway), "bytes": byte_len, "kb": round(byte_len / 1024.0, 2), "est_tokens": est_tokens, "under_20kb_budget": byte_len <= 20480, "duration_ms": round(dur, 1)}
    raw_st = tool_or_event.get("status") if isinstance(tool_or_event, dict) else 200
    if raw_st not in (None, 200, "200"): entry["status"] = raw_st
    elif eff_rpc.lower() == "tools/list": entry["schema_source"] = str(tool_or_event.get("schema_source") or "live_tools_list") if isinstance(tool_or_event, dict) else "live_tools_list"
    with _WIRE_RING_LOCK:
        WIRE_TELEMETRY_RING.append(entry)
        if len(WIRE_TELEMETRY_RING) > MAX_WIRE_RING: del WIRE_TELEMETRY_RING[: len(WIRE_TELEMETRY_RING) - MAX_WIRE_RING]
    target_bg = bg_dir or (_default_data_dir() / "sidecar_data/ag-bridge-bg")
    try:
        target_bg.mkdir(parents=True, exist_ok=True)
        with open(target_bg / "mcp_telemetry_ledger.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(entry) + "\n")
    except Exception: pass
    return entry

def _parse_subtool_key(r: dict[str, Any]) -> tuple[str, str]:
    t = str(r.get("tool") or "").strip()
    if t.startswith("mcp_") and len(p := t[4:].split("_", 1)) == 2 and all(p): return p[0], p[1]
    if t.startswith(("praxis_", "polyglot_")): return "agy-praxis", t
    return (str(r.get("server") or "").strip() or "agy-nexus"), t

def _build_top_subtools(tool_recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tot_b, tot_c, acc = sum(int(r.get("bytes") or 0) for r in tool_recs), len(tool_recs), {}
    for r in tool_recs:
        srv, sub = _parse_subtool_key(r)
        b, kb, ms = int(r.get("bytes") or 0), float(r.get("kb") or 0.0), float(r.get("duration_ms") or 0.0)
        g = acc.setdefault((srv, sub), {"calls": 0, "bytes": 0, "kb": 0.0, "mkb": 0.0, "ms": 0.0, "mms": 0.0, "u20": 0, "prods": Counter()})
        g["calls"] += 1; g["bytes"] += b; g["kb"] += kb; g["mkb"] = max(g["mkb"], kb)
        g["ms"] += ms; g["mms"] = max(g["mms"], ms); g["u20"] += int(bool(r.get("under_20kb_budget", True)))
        g["prods"][_effective_record_product(r)] += 1
    rows = [{"server": s, "subtool": sub, "display_name": f"{s}:{sub}", "product": g["prods"].most_common(1)[0][0], "calls": g["calls"], "bytes": g["bytes"], "wire_share_pct": round((g["bytes"] / tot_b * 100.0) if tot_b > 0 else (g["calls"] / max(1, tot_c) * 100.0), 1), "avg_kb": round(g["kb"] / g["calls"], 2), "max_kb": round(g["mkb"], 2), "avg_ms": round(g["ms"] / g["calls"], 1), "max_ms": round(g["mms"], 1), "under_20kb_pct": round(g["u20"] / g["calls"] * 100.0, 1)} for (s, sub), g in acc.items()]
    return sorted(rows, key=lambda x: (-x["calls"], -x["bytes"], x["display_name"]))

def get_wire_telemetry_summary(bg_dir_or_limit: Any = None, limit: int = 250, *, data_dir: Path | None = None, data_dir_override: Path | None = None) -> dict[str, Any]:
    """Return summary metrics, product breakdown, handshake totals, top_subtools, and recent entries from wire telemetry."""
    lim = int(bg_dir_or_limit) if isinstance(bg_dir_or_limit, int) else int(limit or 250)
    bg_dir = bg_dir_or_limit if isinstance(bg_dir_or_limit, Path) else (_default_data_dir() / "sidecar_data/ag-bridge-bg")
    with _WIRE_RING_LOCK: records = list(WIRE_TELEMETRY_RING)
    ledger_path = bg_dir / "mcp_telemetry_ledger.jsonl"
    if ledger_path.exists():
        try:
            l_recs = [json.loads(ln) for ln in ledger_path.read_text(encoding="utf-8", errors="replace").splitlines()[-MAX_WIRE_RING:] if ln.strip().startswith("{")]
            if not records or sum(1 for x in l_recs if not _is_handshake_record(x)) > sum(1 for x in records if not _is_handshake_record(x)): records = l_recs
        except Exception: pass
    tool_recs, hs_recs = [x for x in records if not _is_handshake_record(x)], [x for x in records if _is_handshake_record(x)]
    tl_recs = [x for x in hs_recs if str(x.get("rpc") or "").strip().lower() == "tools/list" or str(x.get("tool") or "").strip() == "[rpc:tools/list]"]
    protocol_handshakes = build_protocol_handshakes(hs_recs, tl_recs, resolve_schema_data_dir(bg_dir_or_limit, data_dir_override or data_dir))
    recent = [{**r, "product": _effective_record_product(r)} for r in reversed(tool_recs[-max(1, min(lim, MAX_WIRE_RING)):])]
    if not tool_recs:
        return {"total_recorded_calls": 0, "avg_kb": 0.0, "max_kb": 0.0, "total_mcp_tokens": 0, "budget_compliance_pct": 100.0, "by_product": {}, "protocol_handshakes": protocol_handshakes, "schema_servers": protocol_handshakes["schema_servers"], "top_subtools": [], "recent_calls": recent, "window_calls": list(reversed(recent))}
    kb_vals, compliant = [float(x.get("kb", 0.0)) for x in tool_recs], sum(1 for x in tool_recs if x.get("under_20kb_budget", True))
    tot_tokens = sum(int(x.get("est_tokens", 0) or round(int(x.get("bytes", 0)) / 4.0)) for x in tool_recs)
    by_prod: dict[str, dict[str, int]] = {}
    for x in tool_recs:
        rec = by_prod.setdefault(_effective_record_product(x), {"calls": 0, "tokens": 0, "bytes": 0})
        rec["calls"] += 1; rec["tokens"] += int(x.get("est_tokens", 0) or round(int(x.get("bytes", 0)) / 4.0)); rec["bytes"] += int(x.get("bytes", 0))
    return {"total_recorded_calls": len(tool_recs), "avg_kb": round(sum(kb_vals) / len(kb_vals), 2), "max_kb": round(max(kb_vals), 2), "total_mcp_tokens": tot_tokens, "budget_compliance_pct": round((compliant / len(tool_recs)) * 100.0, 1), "by_product": by_prod, "protocol_handshakes": protocol_handshakes, "schema_servers": protocol_handshakes["schema_servers"], "top_subtools": _build_top_subtools(tool_recs), "recent_calls": recent, "window_calls": list(reversed(recent))}

def extract_pending_approval(transcript_or_brain_dir: Path, conv_id: str = "") -> dict[str, Any] | None:
    """Inspect transcript.jsonl tail to extract exact tool call details when waiting/running."""
    t_path = transcript_or_brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl" if conv_id else transcript_or_brain_dir
    if not t_path.exists(): return None
    try:
        fsize = t_path.stat().st_size
        with open(t_path, "rb") as f:
            if fsize > 49152: f.seek(fsize - 49152)
            lines = f.read().decode("utf-8", errors="replace").splitlines()
        for raw in reversed(lines[-20:]):
            if not raw.strip().startswith("{"): continue
            obj = json.loads(raw); tcs = obj.get("tool_calls")
            if not (isinstance(tcs, list) and tcs and isinstance(tcs[-1], dict)): continue
            tc = tcs[-1]; raw_a = tc.get("arguments") or tc.get("args") or {}
            try: args: Any = json.loads(raw_a) if isinstance(raw_a, str) else raw_a
            except Exception: args = {"raw": str(raw_a)[:160]}
            detail = str(args.get("CommandLine") or args.get("TargetFile") or args.get("AbsolutePath") or args.get("Url") or args.get("toolSummary") or "")[:180] if isinstance(args, dict) else ""
            return {"step_index": obj.get("step_index"), "step_status": obj.get("status", "UNKNOWN"), "tool_name": str(tc.get("name") or tc.get("tool_name") or "tool_call"), "tool_action": str(args.get("toolAction") or args.get("toolSummary") or "") if isinstance(args, dict) else "", "detail": detail, "created_at": obj.get("created_at", "")}
    except Exception: return None
    return None

def _read_json_or_text(path: Path, is_json: bool = False) -> Any:
    try: return (json.loads if is_json else str.strip)(path.read_text(encoding="utf-8")) if path.exists() else None
    except Exception: return None

def get_live_quota_and_pool_status(data_or_config_dir: Path, config_dir: Path | None = None, *, bg_dir: Path | None = None) -> dict[str, Any]:
    """Read Dual-Pool Quota & Resets, active Main-Chat model, 429 cooldowns, and live LS/snapshot reset buckets."""
    from agy_nexus.ls_quota_probe import enrich_quota_and_pools
    agy_config_dir, data_dir = (config_dir if config_dir is not None else data_or_config_dir), (data_or_config_dir if config_dir is not None else None)
    q_file = Path(os.getenv("QUOTA_STATE_FILE", str(Path.home() / ".cache/antigravity/quota_state.json"))).expanduser()
    active_profile = _read_json_or_text(agy_config_dir / ".active-tier-profile") or "ultra-20x"
    state_data = _read_json_or_text(q_file, is_json=True) or {"pools": {"google": {}, "claude": {}, "gpt_oss": {}}, "events": []}
    now_epoch, pools_out = int(time.time()), {}
    for pk in ("google", "claude", "gpt_oss"):
        pi = (state_data.get("pools") or {}).get(pk) or {}
        rem = max(0, int(pi.get("cooldown_until", 0) or 0) - now_epoch)
        pools_out[pk] = {"status": "COOLDOWN_429" if rem > 0 else "HEALTHY", "cooldown_remaining_seconds": rem, "total_429_count": int(pi.get("count_429", 0) or 0), "last_reason": str(pi.get("last_reason", ""))}
    env_bg = os.getenv("AGY_BG_DIR", "").strip()
    resolved_bg = bg_dir or (Path(env_bg).expanduser() if env_bg else ((data_dir / "sidecar_data/ag-bridge-bg") if data_dir else None))
    try: live_quota = enrich_quota_and_pools(pools_out, bg_dir=resolved_bg, write_if_live=bool(resolved_bg))
    except Exception: live_quota = {"state": "UNAVAILABLE", "ls_alive": False, "is_fresh": False, "source": "error"}
    day_idx = datetime.now(timezone.utc).weekday() + 1
    return {"active_tier_profile": active_profile, "active_mainchat_model": get_active_mainchat_model(data_dir), "pools": pools_out, "live_quota": live_quota, "partner_weekly_window": {"day_of_week_index": day_idx, "daily_target_pct": 14.28, "recommended_cumulative_ceiling_pct": round(min(100.0, day_idx * 14.28), 1)}, "tier_target_split": get_pool_target_split(active_profile), "target_model_allocation": MODEL_TARGET_ALLOCATION.get(active_profile, MODEL_TARGET_ALLOCATION["ultra-20x"]), "recent_quota_events": (state_data.get("events") or [])[-8:]}

def normalize_workspace_name(ws_raw: str) -> str:
    parts = [p for p in (ws_raw or "").rstrip("/").split("/") if p and p != ".git"]
    if "worktrees" in parts:
        idx = parts.index("worktrees")
        ws_name = parts[idx + 1] if (idx > 0 and parts[idx - 1] == "antigravity" and (idx + 1) < len(parts)) else (parts[idx - 1] if idx > 0 else parts[-1])
    else: ws_name = parts[-1] if parts else "unassigned"
    return re.sub(r"-wt-\d+$", "", ws_name)

def to_1h_slot(c_str: str, fallback_mtime: float) -> tuple[str, str, str]:
    if c_str:
        try:
            dt = datetime.fromisoformat(c_str.replace("Z", "+00:00"))
            dt_loc = (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).astimezone(DISPLAY_TZ)
            day_s = f"{dt_loc.year:04d}-{dt_loc.month:02d}-{dt_loc.day:02d}"
            return day_s, f"{day_s}T{dt_loc.hour:02d}", f"{day_s}T{(dt_loc.hour // 4) * 4:02d}"
        except Exception:
            if len(c_str) >= 10 and c_str[4] == "-": return c_str[:10], f"{c_str[:10]}T12", f"{c_str[:10]}T12"
    dt_fb = datetime.fromtimestamp(fallback_mtime, tz=DISPLAY_TZ); day_fb = dt_fb.strftime("%Y-%m-%d")
    return day_fb, f"{day_fb}T{dt_fb.hour:02d}", f"{day_fb}T{(dt_fb.hour // 4) * 4:02d}"

def to_4h_slot(c_str: str, fallback_mtime: float) -> tuple[str, str]:
    d, _, s4 = to_1h_slot(c_str, fallback_mtime); return d, s4

def _load_headless_job_map(bg_dir: Path | None) -> dict[str, dict[str, str]]:
    """Load headless job-*.json metadata keyed by conversation_id, ordered oldest-to-newest."""
    out: dict[str, dict[str, str]] = {}
    if not bg_dir or not bg_dir.is_dir(): return out
    for jf in sorted(bg_dir.glob("job-*.json"), key=lambda p: p.stat().st_mtime if p.exists() else 0.0):
        try:
            job = json.loads(jf.read_text(encoding="utf-8", errors="replace"))
            if isinstance(job, dict) and (cid := str(job.get("conversation_id") or "").strip()):
                out[cid] = {"model": str(job.get("model") or "").strip(), "role": str(job.get("role") or job.get("agent_name") or "").strip()}
        except Exception: continue
    return out

def _resolve_fallback_model_for_step(active_conv_mk: str, main_mk: str, main_switch_date: str, day_s: str, job_info: dict[str, str] | None = None) -> tuple[str, bool]:
    """Resolve model key when a transcript step lacks explicit 'model', prioritizing headless job overrides."""
    jm, jr = str((job_info or {}).get("model") or "").strip().lower(), str((job_info or {}).get("role") or "").strip()
    if jm in ("flash", "flash_lite"): return ("hydrogen" if day_s >= "2026-12-01" else "flash_3_8"), True
    if jm == "pro": return ("carbon" if day_s >= "2026-12-01" else "argon"), True
    if active_conv_mk: return active_conv_mk, True
    if jm and jm not in ("auto", "default", "inherit", "none", "null") and (res := classify_model_key_status(jm, jr))[1]: return res
    return (main_mk if (main_mk and main_switch_date and day_s >= main_switch_date) else "hydrogen"), False

def _extract_tool_and_subagent_calls(obj: dict[str, Any], cur_mk: str, day_s: str, d_tools: dict[str, int], d_models: dict[str, dict[str, int]], m_counts: dict[str, int]) -> tuple[int, int]:
    """Compute tool-call character count and count subagent spawns for one transcript row."""
    tcs = obj.get("tool_calls")
    if not isinstance(tcs, list) or not tcs: return 0, 0
    extra_chars, subs_added = 0, 0
    d_tools[day_s] = d_tools.get(day_s, 0) + len(tcs)
    for tc in (t for t in tcs if isinstance(t, dict)):
        extra_chars += len(str(tc.get("arguments") or tc.get("args") or ""))
        args = tc.get("arguments") or tc.get("args") or {}
        if tc.get("name") != "invoke_subagent" or not isinstance(args, dict): continue
        for s in (s for s in (args.get("Subagents") or ()) if isinstance(s, dict)):
            subs_added += 1
            raw_sm, role_s = str(s.get("Model") or "").strip(), str(s.get("TypeName") or s.get("Role") or "").strip()
            sm_low, role_low = raw_sm.lower(), role_s.lower()
            is_inh = (sm_low == "inherit") or (not raw_sm and not any(k in role_low for k in ("claude", "sonnet", "opus", "flash", "argon", "hydrogen", "neon", "carbon", "gpt")))
            if is_inh: mk = cur_mk
            elif sm_low in ("flash", "flash_lite") or (not raw_sm and "flash" in role_low and "3.8" not in role_low and "3.6" not in role_low and day_s >= "2026-12-01"): mk = "hydrogen" if day_s >= "2026-12-01" else "flash_3_8"
            elif sm_low == "pro": mk = "carbon" if day_s >= "2026-12-01" else "argon"
            else: mk = classify_model_key(raw_sm, role_s)
            m_counts[mk] = m_counts.get(mk, 0) + 1; d_models.setdefault(day_s, {})[mk] = d_models.get(day_s, {}).get(mk, 0) + 1
    return extra_chars, subs_added

def _bounded_counter_add(cnt: Counter[str], lines: list[str], max_keys: int = 5000) -> int:
    """Increment Counter for lines while capping unique keys per file at max_keys."""
    added = 0
    for ln in lines:
        if ln in cnt or len(cnt) < max_keys: cnt[ln] += 1; added += 1
    return added

def _apply_edit_surviving(rw: dict[str, Any], tname: str, p_norm: str, items: list[dict[str, Any]], new_lines_list: list[list[str]]) -> None:
    """Update per-file/anon Counter surviving-line maps for full-file writes and patch edits."""
    s_by_file, s_anon = rw.setdefault("surviving_by_file", {}), rw.setdefault("surviving_anon", Counter())
    use_file = bool(p_norm) and (p_norm in s_by_file or len(s_by_file) < 500)
    if tname in _FULL_WRITE_TOOLS:
        all_new = [ln for nl in new_lines_list for ln in nl]
        if use_file:
            old_tot, cnt = (sum(s_by_file[p_norm].values()) if p_norm in s_by_file else 0), Counter()
            s_by_file[p_norm], rw["surviving_total"] = cnt, rw.get("surviving_total", 0) + (_bounded_counter_add(cnt, all_new) - old_tot)
        else: rw["surviving_total"] = rw.get("surviving_total", 0) + _bounded_counter_add(s_anon, all_new)
        return
    cnt = s_by_file.setdefault(p_norm, Counter()) if use_file else s_anon
    for it, new_lines in zip(items, new_lines_list):
        removed = 0
        for ln in str(next((it.get(k) for k in _OLD_CODE_KEYS if it.get(k) is not None), "")).splitlines():
            if (cur := cnt.get(ln, 0)) > 1: cnt[ln] = cur - 1; removed += 1
            elif cur == 1: del cnt[ln]; removed += 1
        rw["surviving_total"] = rw.get("surviving_total", 0) + (_bounded_counter_add(cnt, new_lines) - removed)

def _track_step_rework(obj: dict[str, Any], c_txt: str, rw: dict[str, Any], day_s: str = "", day_file_edits: dict[str, dict[str, int]] | None = None, day_mcp_calls: dict[str, dict[str, int]] | None = None) -> None:
    """Update single-pass rework counters and surviving-line maps from one transcript row."""
    is_fail = str(obj.get("status") or "").strip().upper() in ("ERROR", "INVALID", "FAILED") or bool(obj.get("error") or obj.get("is_error"))
    tcs = obj.get("tool_calls"); has_tcs = isinstance(tcs, list) and bool(tcs)
    if obj.get("type") in ("PLANNER_RESPONSE", "SYSTEM_MESSAGE") or has_tcs: rw["pending_reads"] = 0
    elif rw["pending_reads"] > 0 and str(obj.get("type") or "") == "GENERIC" and not is_fail:
        rw["read_bytes"] += max(0, int(obj.get("bytes") or len(c_txt))); rw["pending_reads"] -= 1
    step_inline_used = False
    for tc in (t for t in (tcs if has_tcs else ()) if isinstance(t, dict)):
        tname = str(tc.get("name") or tc.get("tool") or tc.get("tool_name") or "").strip().lower()
        raw_args = tc.get("arguments") if tc.get("arguments") is not None else tc.get("args")
        try: args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except Exception: args = {}
        args = args if isinstance(args, dict) else {}
        if day_mcp_calls is not None: record_step_mcp_calls(day_mcp_calls, day_s, tname, args)
        if tname in _EDIT_TOOLS:
            rw["edit_ops"] += 1
            p_clean = str(next((args.get(k) for k in _FILE_PATH_KEYS if args.get(k)), "")).strip().strip('"\' ')
            p_norm = os.path.normpath(cu) if (p_clean and (cu := _strip_ws_uri(p_clean))) else ""
            if p_norm:
                if p_norm in rw["needs_rework"]: rw["rework_loops"] += 1; rw["needs_rework"].discard(p_norm)
                rw["edited_files"].add(p_norm)
                if (sf := rw.get("_step_files")) is not None: sf.add(p_norm)
                if day_file_edits is not None: record_file_edit(day_file_edits, day_s, p_norm)
            chunks = args.get("ReplacementChunks") or args.get("replacement_chunks") or args.get("chunks") or args.get("edits")
            items = [c for c in chunks if isinstance(c, dict)] if (isinstance(chunks, list) and chunks) else [args]
            new_lines_list = [str(next((it.get(k) for k in _EDIT_CODE_KEYS if it.get(k) is not None), "")).splitlines() for it in items]
            rw["gross_edited_lines"] += sum(len(nl) for nl in new_lines_list); _apply_edit_surviving(rw, tname, p_norm, items, new_lines_list)
        elif tname in _READ_TOOLS:
            tc_bytes = int(tc.get("bytes") or 0) or len(str(tc.get("response") or tc.get("output") or tc.get("result") or ""))
            if tc_bytes > 0: rw["read_bytes"] += tc_bytes
            elif not step_inline_used and (int(obj.get("bytes") or 0) > 0 or c_txt): rw["read_bytes"] += max(0, int(obj.get("bytes") or len(c_txt))); step_inline_used = True
            else: rw["pending_reads"] += 1
    if is_fail: rw["failed_tool_steps"] += 1; rw["needs_rework"].update(rw["edited_files"])

def _record_day_rework(day_rw: dict[str, dict[str, Any]], day_s: str, rw: dict[str, Any], prev: tuple[int, ...], step_files: set[str]) -> None:
    """Accumulate per-day rework deltas and 12-char file hashes for one transcript step."""
    de, dl, dr, df, dg, ds = rw["edit_ops"] - prev[0], rw["rework_loops"] - prev[1], rw["read_bytes"] - prev[2], rw["failed_tool_steps"] - prev[3], rw["gross_edited_lines"] - prev[4], rw["surviving_total"] - prev[5]
    if not (de or dl or dr or df or dg or ds or step_files): return
    rec = day_rw.setdefault(day_s, {"edit_ops": 0, "rework_loops": 0, "read_bytes": 0, "failed_tool_steps": 0, "gross_edited_lines": 0, "surviving_edited_lines": 0, "_hashes": set()})
    rec["edit_ops"] += de; rec["rework_loops"] += dl; rec["read_bytes"] += dr; rec["failed_tool_steps"] += df; rec["gross_edited_lines"] += dg; rec["surviving_edited_lines"] += ds
    for p_norm in step_files: rec["_hashes"].add(hashlib.sha256(p_norm.encode("utf-8", errors="replace")).hexdigest()[:12])

def _compute_step_tokens_and_cost(obj: dict[str, Any], cur_mk: str, day_s: str, step_chars: int, bg_dir: Path | None) -> tuple[bool, int, int, int, int, int, int]:
    """Compute token split (uncached, cached, output) and effective-dated micro-USD step cost."""
    is_planner = obj.get("type") == "PLANNER_RESPONSE"
    u_in, c_in, out_t = int(obj.get("input_tokens") or 0), int(obj.get("cache_read_tokens") or 0), int(obj.get("output_tokens") or 0)
    if is_planner and (u_in + c_in + out_t) > 0: est_tok = u_in + c_in + out_t
    else:
        est_tok = max(12, round(step_chars / 4.0))
        u_in, c_in, out_t = split_estimated_tokens(est_tok) if is_planner else (0, 0, 0)
    if not is_planner: return False, est_tok, u_in, c_in, out_t, 0, 0
    return True, est_tok, u_in, c_in, out_t, compute_step_cost_micros(cur_mk, day_s, u_in, c_in, out_t, bg_dir=bg_dir), compute_step_cost_micros(cur_mk, day_s, u_in, c_in, out_t, forecast=True, bg_dir=bg_dir)


def _scan_single_transcript(t_path: Path, mtime: float, fsize: int, main_mk: str, main_switch_date: str, bg_dir: Path | None, job_info: dict[str, str] | None = None) -> dict[str, Any]:
    """Parse one transcript JSONL into daily/1h counts, 8-model attribution, rework counters, sub_turns, cost & unmapped models."""
    from agy_nexus.usage_calibrator import extract_step_edit_metrics
    m_keys = get_canonical_model_keys()
    d_steps, d_tools, d_tokens, d_cost, slot_steps, d_diff_lines = {}, {}, {}, {}, {}, {}
    d_touched_sets, day_file_edits, day_mcp_calls, day_rw = {}, {}, {}, {}
    d_models, d_mtoks, d_mcost, d_mfore, d_msplits, exp_models, unmapped = {}, {}, {}, {}, {}, {}, {}
    s1_steps, s1_toks, s1_cost, s1_psplits, s1_models, s1_mtoks, s1_mcost = {}, {}, {}, {}, {}, {}, {}
    m_counts, m_tokens, m_cost, m_fore = ({k: 0 for k in m_keys} for _ in range(4))
    tok_split, subs_cnt, active_conv_mk, last_mod_seen = [0, 0, 0], 0, "", ""
    first_mk, active_plan_mk, pending_pre, sub_turns, cur_turn = "", "", [], [], None
    rw: dict[str, Any] = {"edit_ops": 0, "edited_files": set(), "rework_loops": 0, "needs_rework": set(), "read_bytes": 0, "pending_reads": 0, "failed_tool_steps": 0, "gross_edited_lines": 0, "surviving_by_file": {}, "surviving_anon": Counter(), "surviving_total": 0, "_step_files": set()}

    def _attr_non_planner(mk: str, ds: str, sl: str, tok: int) -> None:
        m_tokens[mk] = m_tokens.get(mk, 0) + tok; tok_split[0] += tok
        d_mtoks.setdefault(ds, {})[mk] = d_mtoks.get(ds, {}).get(mk, 0) + tok
        s1_mtoks.setdefault(sl, {})[mk] = s1_mtoks.get(sl, {}).get(mk, 0) + tok
        d_mcost.setdefault(ds, {}).setdefault(mk, 0); d_mfore.setdefault(ds, {}).setdefault(mk, 0); s1_mcost.setdefault(sl, {}).setdefault(mk, 0)
        d_msplits.setdefault(ds, {}).setdefault(mk, [0, 0, 0])[0] += tok

    with open(t_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.startswith("{"): continue
            obj = json.loads(line); created_raw = str(obj.get("created_at") or "")
            day_s, s1, slot_s = to_1h_slot(created_raw, mtime); step_ts = _parse_iso_ts(created_raw, mtime)
            if str(obj.get("type") or "").strip() in ("SYSTEM_MESSAGE", "USER_INPUT") and cur_turn and cur_turn["steps"] > 0:
                sub_turns.append(finalize_turn_state(cur_turn)); cur_turn = None
            t_files, diff_l = extract_step_edit_metrics(obj); c_txt = str(obj.get("content") or "")
            if t_files: d_touched_sets.setdefault(day_s, set()).update(t_files)
            if diff_l: d_diff_lines[day_s] = d_diff_lines.get(day_s, 0) + diff_l
            rw["_step_files"].clear()
            prev_rw = (rw["edit_ops"], rw["rework_loops"], rw["read_bytes"], rw["failed_tool_steps"], rw["gross_edited_lines"], rw["surviving_total"])
            _track_step_rework(obj, c_txt, rw, day_s=day_s, day_file_edits=day_file_edits, day_mcp_calls=day_mcp_calls)
            _record_day_rework(day_rw, day_s, rw, prev_rw, rw["_step_files"])
            if "Model Selection" in c_txt and (m_hits := MODEL_CHANGE_RE.findall(c_txt)):
                sel_mk, sel_ok = classify_model_key_status(raw_sel := m_hits[-1].strip(), "")
                if sel_ok: active_conv_mk = sel_mk
                else: record_unmapped_model_hit(unmapped, raw_sel, 0, created_raw or day_s, day_s)
            raw_m, jm_mapped = str(obj.get("model") or "").strip(), False
            if raw_m:
                cur_mk, raw_m_ok = classify_model_key_status(raw_m, "")
                if not raw_m_ok and (job_info or {}).get("model"):
                    jm_mk, jm_mapped = _resolve_fallback_model_for_step(active_conv_mk, main_mk, main_switch_date, day_s, job_info)
                    if jm_mapped: cur_mk = jm_mk
            else: cur_mk, raw_m_ok = _resolve_fallback_model_for_step(active_conv_mk, main_mk, main_switch_date, day_s, job_info)
            if (eff_exp := bool(raw_m_ok or jm_mapped)): last_mod_seen = cur_mk
            d_steps[day_s], slot_steps[slot_s], s1_steps[s1] = d_steps.get(day_s, 0) + 1, slot_steps.get(slot_s, 0) + 1, s1_steps.get(s1, 0) + 1
            extra_chars, subs_added = _extract_tool_and_subagent_calls(obj, cur_mk, day_s, d_tools, d_models, m_counts); subs_cnt += subs_added
            is_planner, est_tok, u_in, c_in, out_t, step_cost, step_fore = _compute_step_tokens_and_cost(obj, cur_mk, day_s, len(c_txt) + len(str(obj.get("thinking") or "")) + extra_chars, bg_dir)
            if raw_m and not raw_m_ok: record_unmapped_model_hit(unmapped, raw_m, est_tok, created_raw or day_s, day_s)
            cur_turn = step_turn_state(cur_turn, day_s, step_ts, cur_mk, raw_m, is_planner, est_tok, step_cost, rw, prev_rw, model_explicit=eff_exp, u_in=(u_in if is_planner else 0), c_in=(c_in if is_planner else 0))
            d_tokens[day_s], s1_toks[s1], d_cost[day_s], s1_cost[s1] = d_tokens.get(day_s, 0) + est_tok, s1_toks.get(s1, 0) + est_tok, d_cost.get(day_s, 0) + step_cost, s1_cost.get(s1, 0) + step_cost
            s1_models.setdefault(s1, {})[cur_mk] = s1_models.get(s1, {}).get(cur_mk, 0) + 1
            if is_planner:
                if not first_mk:
                    first_mk = cur_mk
                    for p_ds, p_s1, p_tk in pending_pre: _attr_non_planner(first_mk, p_ds, p_s1, p_tk)
                    pending_pre.clear()
                active_plan_mk = cur_mk
                s1_mtoks.setdefault(s1, {})[cur_mk], s1_mcost.setdefault(s1, {})[cur_mk] = s1_mtoks.get(s1, {}).get(cur_mk, 0) + est_tok, s1_mcost.get(s1, {}).get(cur_mk, 0) + step_cost
                m_counts[cur_mk], m_tokens[cur_mk], m_cost[cur_mk], m_fore[cur_mk] = m_counts.get(cur_mk, 0) + 1, m_tokens.get(cur_mk, 0) + est_tok, m_cost.get(cur_mk, 0) + step_cost, m_fore.get(cur_mk, 0) + step_fore
                tok_split[0], tok_split[1], tok_split[2] = tok_split[0] + u_in, tok_split[1] + c_in, tok_split[2] + out_t
                sp_p = s1_psplits.setdefault(s1, [0, 0, 0]); sp_p[0], sp_p[1], sp_p[2] = sp_p[0] + u_in, sp_p[1] + c_in, sp_p[2] + out_t
                for dst, add_v in ((d_models, 1), (d_mtoks, est_tok), (d_mcost, step_cost), (d_mfore, step_fore)): dst.setdefault(day_s, {})[cur_mk] = dst.get(day_s, {}).get(cur_mk, 0) + add_v
                if (raw_m and raw_m_ok) or active_conv_mk: exp_models.setdefault(day_s, {})[cur_mk] = exp_models.get(day_s, {}).get(cur_mk, 0) + 1
                sp_cur = d_msplits.setdefault(day_s, {}).setdefault(cur_mk, [0, 0, 0]); sp_cur[0], sp_cur[1], sp_cur[2] = sp_cur[0] + u_in, sp_cur[1] + c_in, sp_cur[2] + out_t
            elif active_plan_mk: _attr_non_planner(active_plan_mk, day_s, s1, est_tok)
            else: pending_pre.append((day_s, s1, est_tok))
    if cur_turn and cur_turn["steps"] > 0: sub_turns.append(finalize_turn_state(cur_turn))
    if pending_pre:
        jm_raw = str((job_info or {}).get("model") or "").strip()
        fb_mk = ("hydrogen" if jm_raw.lower() in ("flash", "flash_lite") else ("carbon" if jm_raw.lower() == "pro" else (classify_model_key(jm_raw, "") if classify_model_key_status(jm_raw, "")[1] else "hydrogen"))) if jm_raw else "hydrogen"
        for p_ds, p_s1, p_tk in pending_pre: _attr_non_planner(fb_mk, p_ds, p_s1, p_tk)
    day_rw_out = {ds: {"edit_ops": r["edit_ops"], "unique_files_edited": len(r["_hashes"]), "rework_loops": r["rework_loops"], "read_bytes": r["read_bytes"], "failed_tool_steps": r["failed_tool_steps"], "gross_edited_lines": r["gross_edited_lines"], "surviving_edited_lines": r["surviving_edited_lines"], "file_hashes": sorted(r["_hashes"])} for ds, r in day_rw.items()}
    return {"scan_v": 5, "mtime": mtime, "size": fsize, "job_model": str((job_info or {}).get("model") or ""), "sub_turns": sub_turns, "day_steps": d_steps, "day_tools": d_tools, "day_tokens": d_tokens, "day_cost_micros": d_cost, "day_touched_files": {ds: len(ps) for ds, ps in d_touched_sets.items()}, "day_diff_lines": d_diff_lines, "day_file_edits": day_file_edits, "day_mcp_calls": day_mcp_calls, "slot_steps": slot_steps, "slot_1h_steps": s1_steps, "slot_1h_tokens": s1_toks, "slot_1h_cost_micros": s1_cost, "slot_1h_planner_splits": s1_psplits, "slot_1h_models": s1_models, "slot_1h_model_tokens": s1_mtoks, "slot_1h_model_cost_micros": s1_mcost, "day_models": d_models, "explicit_day_models": exp_models, "unmapped_models": unmapped, "day_model_tokens": d_mtoks, "day_model_cost_micros": d_mcost, "day_model_forecast_micros": d_mfore, "day_model_token_splits": d_msplits, "model_counts": m_counts, "model_tokens": m_tokens, "model_cost_micros": m_cost, "model_forecast_micros": m_fore, "token_breakdown": tok_split, "subagents_spawned": subs_cnt, "last_conv_model": active_conv_mk or last_mod_seen, "rework_counters": {"edit_ops": rw["edit_ops"], "unique_files_edited": len(rw["edited_files"]), "rework_loops": rw["rework_loops"], "read_bytes": rw["read_bytes"], "failed_tool_steps": rw["failed_tool_steps"], "gross_edited_lines": rw["gross_edited_lines"]}, "surviving_edited_lines": rw["surviving_total"], "day_rework": day_rw_out}

def scan_transcript_stats(brain_dir: Path, bg_dir: Path | None = None) -> dict[str, Any]:
    cache_file, cache = ((bg_dir / "nexus_stats_cache.json") if bg_dir else None), {"cache_version": CACHE_VERSION, "conversations": {}}
    if cache_file and cache_file.exists():
        try:
            loaded = json.loads(cache_file.read_text(encoding="utf-8"))
            if loaded.get("cache_version") == CACHE_VERSION: cache = loaded
        except Exception: pass
    main_info = get_active_mainchat_model(brain_dir.parent if brain_dir else None)
    main_mk, main_switch_date = str(main_info.get("model_key") or "hydrogen"), str(main_info.get("state_updated_date") or "")
    job_map, conv_cache, updated = _load_headless_job_map(bg_dir), cache.setdefault("conversations", {}), False
    for entry in (brain_dir.iterdir() if brain_dir.exists() else ()):
        if not entry.is_dir() or entry.name.startswith(".") or not (t_path := entry / ".system_generated" / "logs" / "transcript.jsonl").exists(): continue
        try:
            st = t_path.stat()
            mtime, fsize, job_info, cached = round(st.st_mtime, 2), st.st_size, job_map.get(entry.name) or {}, conv_cache.get(entry.name)
            if cached and cached.get("mtime") == mtime and cached.get("size") == fsize and str(cached.get("job_model") or "") == job_info.get("model", "") and cached.get("scan_v") == 5 and all(k in cached for k in ("sub_turns", "day_rework", "surviving_edited_lines", "day_file_edits", "day_mcp_calls")): continue
            conv_cache[entry.name], updated = _scan_single_transcript(t_path, mtime, fsize, main_mk, main_switch_date, bg_dir, job_info=job_info), True
        except Exception: continue
    if updated and bg_dir and cache_file:
        from agy_nexus.cost_ledger import _atomic_write_json_600
        try:
            bg_dir.mkdir(parents=True, exist_ok=True)
            with _CACHE_LOCK, open(bg_dir / ".nexus_stats_cache.lock", "a+", encoding="utf-8") as lf:
                flock(lf.fileno(), LOCK_EX)
                try: _atomic_write_json_600(cache_file, cache)
                finally: flock(lf.fileno(), LOCK_UN)
        except Exception: pass
    return conv_cache
