#!/usr/bin/env python3
"""
agy_nexus.stream_drops — Four-Hop Stream Drop Classifier & Prompt-Prefix Waste Forensics.

Classifies genuine stream-drop disconnects into four infrastructure hops and separates
pre-token zero-waste failures from mid-stream prompt-prefix waste.
"""

from __future__ import annotations

import contextlib
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Callable, Iterator

from agy_nexus.file_lock import LOCK_EX, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.role_aliases import resolve_canonical_role
from agy_nexus.telemetry_scanner import DISPLAY_TZ, to_1h_slot

CANCELED_CATEGORY = "canceled_interrupted"
STOP_ABORT_RE = re.compile(
    r"(?:user\s+(?:clicked\s+)?stop|stopped\s+by\s+user|send\s+immediately|turn\s+abort(?:ed)?|"
    r"abort(?:ed)?\s+by\s+user|cancell?ed\s+by\s+user|user\s+cancell?ed|generation\s+stopped|stream\s+cancell?ed)",
    re.I,
)
CANCEL_STATUSES = frozenset({"CANCELED", "CANCELLED", "ABORTED", "KILLED", "STOPPED"})
LOCAL_TOOL_TOKENS = (
    "RUN_COMMAND", "VIEW_FILE", "REPLACE_FILE", "MULTI_REPLACE", "WRITE_TO_FILE",
    "FIND_BY_NAME", "GREP_SEARCH", "LIST_DIR", "MCP_TOOL", "CALL_MCP_TOOL",
    "LIST_RESOURCES", "READ_RESOURCE", "SEND_MESSAGE", "MANAGE_TASK", "ASK_QUESTION",
)

STREAM_DROP_HOPS: tuple[tuple[str, str], ...] = (
    ("ls_or_container_restart", "Local Language Server / Container Restart"),
    ("idle_stream_cliff_30_120s", "Idle Stream Cliff (30-120s)"),
    ("headless_launcher_cap_240s", "Headless Launcher Cap (240s)"),
    ("provider_stream_reset", "Provider Stream Reset"),
)
HOP_KEYS: tuple[str, ...] = tuple(k for k, _ in STREAM_DROP_HOPS)
HOP_LABELS: dict[str, str] = dict(STREAM_DROP_HOPS)

_LS_RESTART_RE = re.compile(
    r"(?:"
    r"(?:127\.0\.0\.1|localhost|\[?::1\]?|local\s+port|ipc\s+socket|language[_\s-]*server|agentapi|host[_\s-]*bridge)"
    r".*(?:econnrefused|connection\s+refused|closed|died|restart(?:ed|ing)?|exited|sigterm|crash(?:ed)?|unreachable|down|lost)"
    r"|econnrefused.*(?:127\.0\.0\.1|localhost|::1|language[_\s-]*server|local)"
    r"|container\s+(?:restart(?:ed|ing)?|stopped|exited|killed)"
    r"|received\s+sigterm|\bsigterm\b"
    r"|language[_\s-]*server\s+(?:died|restart(?:ed|ing)?|crash(?:ed)?|exited|unavailable|down)"
    r"|local\s+port\s+closed"
    r")",
    re.I,
)
_LAUNCHER_CAP_RE = re.compile(
    r"(?:\b240\s*(?:-?\s*seconds?|s)\b|launcher\s+cap|headless\s+(?:cap|timeout|limit)|max[_\s-]*runtime.*240|agentapi.*timed?\s*out)",
    re.I,
)
_LAUNCHER_KW_RE = re.compile(r"(?:timeout|timed?\s*out|\bcap\b|\b240\b|killed|max[_\s-]*runtime|deadline)", re.I)
_IDLE_EXPLICIT_RE = re.compile(
    r"(?:idle\s+stream|stream\s+idle|idle\s+timeout|keepalive\s*(?:timeout|expired|failed)?|stalled|no[-_\s]+bytes|inactivity\s+timeout|first[-_\s]+byte\s+timeout|30[-–—]120\s*s)",
    re.I,
)
_IDLE_TIMING_RE = re.compile(r"(?:timeout|timed?\s*out|\beof\b|idle|stalled|hang\s*up|no[-_\s]+bytes)", re.I)


@contextlib.contextmanager
def lock_file(lock_path: Path) -> Iterator[None]:
    """Acquire an exclusive advisory flock on `lock_path`."""
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+", encoding="utf-8") as fh:
        try:
            safe_fchmod_600(fh.fileno())
        except OSError:
            pass
        flock(fh.fileno(), LOCK_EX)
        try:
            yield
        finally:
            flock(fh.fileno(), LOCK_UN)


def write_mode_600(path: Path, text: str) -> None:
    """Atomically write `text` to `path` with mode 0600 via mkstemp, fchmod, fsync, and replace."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path, closed = Path(tmp_name), False
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            closed = True
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if not closed:
            with contextlib.suppress(OSError):
                os.close(fd)
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def coerce_elapsed_sec(val: Any) -> float | None:
    """Convert raw elapsed duration to non-negative float seconds, or None when invalid."""
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return round(num, 3) if num >= 0.0 else None
    except (TypeError, ValueError):
        return None


def safe_nonneg_int(val: Any) -> int:
    """Convert raw numeric value to a non-negative integer."""
    if val is None or isinstance(val, bool):
        return 0
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return 0


def _is_headless_context(source: str, text: str, meta: dict[str, Any]) -> bool:
    if source == "agy_launcher" or bool(meta.get("headless") or meta.get("is_headless")):
        return True
    joined = " ".join(str(meta.get(k) or "") for k in ("title", "source", "mode", "runner")).lower()
    return ("headless" in joined) or ("launcher" in joined) or ("headless" in text.lower())


def classify_stream_drop_hop(
    detail: str, source: str = "", elapsed_sec: float | None = None, conv_meta: dict[str, Any] | None = None,
) -> str:
    """Classify a stream drop event into one of the four canonical infrastructure hops."""
    text, src_low = str(detail or "").strip(), str(source or "").strip().lower()
    meta = conv_meta if isinstance(conv_meta, dict) else {}
    eff_elapsed = coerce_elapsed_sec(elapsed_sec if elapsed_sec is not None else meta.get("elapsed_sec"))
    if _LS_RESTART_RE.search(text):
        return "ls_or_container_restart"
    is_headless = _is_headless_context(src_low, text, meta)
    if _LAUNCHER_CAP_RE.search(text) or (eff_elapsed is not None and eff_elapsed >= 235.0 and is_headless):
        return "headless_launcher_cap_240s"
    if src_low == "agy_launcher" and (eff_elapsed is None or eff_elapsed >= 235.0) and not _IDLE_EXPLICIT_RE.search(text) and (_LAUNCHER_KW_RE.search(text) or not text):
        return "headless_launcher_cap_240s"
    if _IDLE_EXPLICIT_RE.search(text) or (eff_elapsed is not None and 30.0 <= eff_elapsed <= 120.0 and _IDLE_TIMING_RE.search(text)):
        return "idle_stream_cliff_30_120s"
    return "provider_stream_reset"


def classify_drop_waste(prompt_tokens: int = 0, output_tokens: int = 0, partial_chars: int = 0) -> dict[str, Any]:
    """Classify drop as zero-waste pre-token or mid-stream prompt-prefix waste."""
    p_tok, o_tok, p_chr = safe_nonneg_int(prompt_tokens), safe_nonneg_int(output_tokens), safe_nonneg_int(partial_chars)
    if o_tok > 0 or p_chr > 0:
        return {"waste_class": "mid_stream_prefix_waste", "is_mid_stream": True, "wasted_prompt_tokens": p_tok, "wasted_output_tokens": o_tok, "prompt_tokens": p_tok, "output_tokens": o_tok, "partial_chars": p_chr}
    return {"waste_class": "zero_waste_pre_token", "is_mid_stream": False, "wasted_prompt_tokens": 0, "wasted_output_tokens": 0, "prompt_tokens": p_tok, "output_tokens": 0, "partial_chars": 0}


def extract_step_drop_forensics(
    obj: dict[str, Any], typ_u: str, c_txt: str, err_val: Any,
    prev_ep: float | None, step_ep: float, fallback_idx: int, pending_planner: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract elapsed duration, step index, and token/char waste fields from a transcript step."""
    raw_idx = obj.get("step_index")
    try:
        step_index = int(raw_idx) if raw_idx is not None else fallback_idx
    except (TypeError, ValueError):
        step_index = fallback_idx
    elapsed = coerce_elapsed_sec(obj.get("elapsed_sec") or obj.get("duration_sec") or obj.get("latency_sec"))
    if elapsed is None:
        ms_val = coerce_elapsed_sec(obj.get("elapsed_ms") or obj.get("duration_ms"))
        if ms_val is not None:
            elapsed = round(ms_val / 1000.0, 3)
    if elapsed is None and prev_ep is not None and prev_ep > 0 and step_ep > prev_ep and (step_ep - prev_ep) <= 1800.0:
        elapsed = round(step_ep - prev_ep, 3)
    prompt_tok, out_tok, partial_chars = _extract_tokens_and_partial(obj, typ_u, c_txt, err_val)
    if pending_planner and out_tok == 0 and partial_chars == 0:
        p_txt = str(pending_planner.get("content") or "")
        p_prompt, p_out, p_partial = _extract_tokens_and_partial(pending_planner, "PLANNER_RESPONSE", p_txt, pending_planner.get("error"))
        prompt_tok = prompt_tok or p_prompt
        out_tok = p_out
        partial_chars = p_partial if p_partial > 0 else (len(p_txt) + len(str(pending_planner.get("thinking") or "")) if p_txt else 0)
    return {"step_index": step_index, "elapsed_sec": elapsed, "prompt_tokens": prompt_tok, "output_tokens": out_tok, "partial_chars": partial_chars}


def _extract_tokens_and_partial(obj: dict[str, Any], typ_u: str, c_txt: str, err_val: Any) -> tuple[int, int, int]:
    prompt_tok = safe_nonneg_int(obj.get("prompt_tokens") or obj.get("promptTokenCount"))
    if prompt_tok == 0:
        prompt_tok = (
            safe_nonneg_int(obj.get("input_tokens")) + safe_nonneg_int(obj.get("cache_read_tokens"))
            + safe_nonneg_int(obj.get("cached_input_tokens")) + safe_nonneg_int(obj.get("cache_creation_tokens"))
        )
    out_tok = safe_nonneg_int(obj.get("output_tokens") or obj.get("completion_tokens") or obj.get("candidatesTokenCount"))
    err_s = stringify_error_val(err_val).strip()
    dict_msg = str(err_val.get("message") or "").strip() if isinstance(err_val, dict) else ""
    if obj.get("partial_chars") is not None:
        partial_chars = safe_nonneg_int(obj.get("partial_chars"))
    elif obj.get("partial_content") or obj.get("partial_text"):
        partial_chars = len(str(obj.get("partial_content") or obj.get("partial_text") or ""))
    elif typ_u in ("PLANNER_RESPONSE", "MODEL", "ASSISTANT") and err_val and c_txt and c_txt.strip() not in (err_s, dict_msg):
        partial_chars = len(c_txt) + len(str(obj.get("thinking") or ""))
    else:
        partial_chars = 0
    return prompt_tok, out_tok, partial_chars


def empty_stream_drops_summary() -> dict[str, Any]:
    """Return an empty stream_drops aggregation structure."""
    return {
        "total": 0,
        "by_hop": {key: {"key": key, "label": label, "count": 0, "pct": 0.0} for key, label in STREAM_DROP_HOPS},
        "waste_breakdown": {"zero_waste_pre_token": 0, "mid_stream_prefix_waste": 0, "wasted_prompt_tokens": 0, "wasted_output_tokens": 0},
        "recent_drops": [],
    }


def summarize_stream_drops(
    drop_events: list[dict[str, Any]], *, db_convs: dict[str, dict[str, Any]] | None = None,
    specs_map: dict[str, dict[str, Any]] | None = None, recent_limit: int = 25,
) -> dict[str, Any]:
    """Aggregate stream drop events by infrastructure hop, token waste, and recent occurrences."""
    hop_counts: dict[str, int] = {k: 0 for k in HOP_KEYS}
    waste_counts = {"zero_waste_pre_token": 0, "mid_stream_prefix_waste": 0}
    wasted_prompt, wasted_output = 0, 0
    recent: list[dict[str, Any]] = []
    convs, specs = db_convs or {}, specs_map or {}
    for ev in drop_events:
        if not isinstance(ev, dict):
            continue
        cat = str(ev.get("category") or "")
        if cat and cat != "timeout_stream_drop":
            continue
        cid, src, detail = str(ev.get("conv_id") or ""), str(ev.get("source") or "unknown"), str(ev.get("detail") or "")
        conv_meta, elapsed, raw_hop = (convs.get(cid) if cid else None), coerce_elapsed_sec(ev.get("elapsed_sec")), str(ev.get("hop") or "")
        hop = raw_hop if raw_hop in HOP_LABELS else classify_stream_drop_hop(detail, source=src, elapsed_sec=elapsed, conv_meta=conv_meta)
        waste = classify_drop_waste(ev.get("prompt_tokens") or 0, ev.get("output_tokens") or 0, ev.get("partial_chars") or 0)
        hop_counts[hop] += 1
        waste_counts[waste["waste_class"]] += 1
        wasted_prompt += waste["wasted_prompt_tokens"]
        wasted_output += waste["wasted_output_tokens"]
        mk = str(ev.get("model_key") or "")
        recent.append({
            "ts": round(float(ev.get("ts") or 0.0), 3), "conv_id": cid, "title": str((conv_meta or {}).get("title") or (cid[:8] if cid else "")),
            "step_index": ev.get("step_index"), "hop": hop, "hop_label": HOP_LABELS[hop], "source": src, "model_key": mk,
            "model_label": str((specs.get(mk) or {}).get("short_label") or mk), "elapsed_sec": elapsed,
            "prompt_tokens": waste["prompt_tokens"], "output_tokens": waste["output_tokens"], "partial_chars": waste["partial_chars"],
            "waste_class": waste["waste_class"], "wasted_prompt_tokens": waste["wasted_prompt_tokens"], "wasted_output_tokens": waste["wasted_output_tokens"],
            "detail": detail[:240],
        })
    total = sum(hop_counts.values())
    recent.sort(key=lambda r: (float(r.get("ts") or 0.0), int(r["step_index"]) if r.get("step_index") is not None else -1), reverse=True)
    return {
        "total": total,
        "by_hop": {key: {"key": key, "label": label, "count": hop_counts[key], "pct": round((hop_counts[key] / total) * 100.0, 2) if total > 0 else 0.0} for key, label in STREAM_DROP_HOPS},
        "waste_breakdown": {"zero_waste_pre_token": waste_counts["zero_waste_pre_token"], "mid_stream_prefix_waste": waste_counts["mid_stream_prefix_waste"], "wasted_prompt_tokens": wasted_prompt, "wasted_output_tokens": wasted_output},
        "recent_drops": recent[:max(0, int(recent_limit))],
    }


def stringify_error_val(val: Any) -> str:
    """Serialize string or dict error payloads cleanly into a compact detail string."""
    if isinstance(val, bool) or val is None:
        return ""
    if isinstance(val, dict):
        parts = [str(val.get(k) or "").strip() for k in ("code", "status", "status_code", "message", "detail", "error")]
        return " ".join(p for p in parts if p) or json.dumps(val, separators=(",", ":"))
    return str(val)


def safe_step_idx(obj: dict[str, Any], fallback_idx: int) -> int:
    """Extract integer step_index or fall back to transcript line index."""
    raw = obj.get("step_index")
    try:
        return int(raw) if raw is not None else fallback_idx
    except (TypeError, ValueError):
        return fallback_idx


def classify_transcript_step(
    obj: dict[str, Any], cid: str, ep: float, prev_ep: float | None,
    idx: int, last_mk: str, pending_planner: dict[str, Any] | None,
    *, classify_cat_fn: Callable[[Any, str], str], classify_model_fn: Callable[[str], str],
) -> dict[str, Any] | None:
    """Classify one transcript step into genuine error, `canceled_interrupted`, or None."""
    st_u, typ_u, src_u = str(obj.get("status") or "").upper(), str(obj.get("type") or "").upper(), str(obj.get("source") or "").upper()
    err_val, c_txt = obj.get("error") or obj.get("error_message") or obj.get("failureMessage"), str(obj.get("content") or "")
    detail = (stringify_error_val(err_val).strip() or c_txt).strip()[:240]
    mk = classify_model_fn(str(obj.get("model") or last_mk)) if (obj.get("model") or last_mk) else ""
    step_idx = safe_step_idx(obj, idx)
    is_cancel = (st_u in CANCEL_STATUSES) or bool(obj.get("canceled") or obj.get("cancelled") or obj.get("aborted")) or any(k in typ_u for k in ("CANCEL", "ABORT", "STOP"))
    if is_cancel:
        return {"ts": ep, "category": CANCELED_CATEGORY, "sub_kind": "stop_or_abort", "source": "ide_transcript", "model_key": mk, "conv_id": cid, "step_index": step_idx, "detail": (detail or st_u or typ_u)[:240]}
    if src_u == "USER_EXPLICIT" or typ_u == "USER_INPUT":
        return None
    is_err_flag = ("ERROR" in typ_u) or bool(err_val)
    if (st_u == "DONE" and not is_err_flag) or (st_u != "DONE" and not (st_u in ("ERROR", "INVALID", "FAILED") or is_err_flag)):
        return None
    if not detail and st_u not in ("ERROR", "INVALID", "FAILED") and "ERROR" not in typ_u:
        return None
    if STOP_ABORT_RE.search(detail):
        return {"ts": ep, "category": CANCELED_CATEGORY, "sub_kind": "stop_or_abort", "source": "ide_transcript", "model_key": mk, "conv_id": cid, "step_index": step_idx, "detail": detail}
    is_sys_err = (src_u == "SYSTEM" and "ERROR" in typ_u) or ("ERROR_MESSAGE" in typ_u)
    if any(tok in typ_u for tok in LOCAL_TOOL_TOKENS):
        return {"ts": ep, "category": CANCELED_CATEGORY, "sub_kind": "tool_failure", "source": "ide_transcript", "model_key": mk, "conv_id": cid, "step_index": step_idx, "detail": detail}
    cat = classify_cat_fn("", detail)
    if cat == CANCELED_CATEGORY:
        return {"ts": ep, "category": CANCELED_CATEGORY, "sub_kind": "other" if is_sys_err else "tool_failure", "source": "ide_transcript", "model_key": mk, "conv_id": cid, "step_index": step_idx, "detail": detail}
    ev: dict[str, Any] = {"ts": ep, "category": cat, "source": "ide_transcript", "model_key": mk, "conv_id": cid, "step_index": step_idx, "detail": detail}
    if cat == "timeout_stream_drop":
        ev.update(extract_step_drop_forensics(obj, typ_u, c_txt, err_val, prev_ep, ep, idx, pending_planner=pending_planner if is_sys_err else None))
    return ev


def empty_canceled_summary() -> dict[str, Any]:
    """Return an empty `canceled_interrupted` summary dictionary."""
    return {"total": 0, "count_24h": 0, "count_7d": 0, "stop_or_abort": 0, "tool_failures": 0, "other": 0, "by_source": {}, "recent": []}


def _accumulate_canceled(canc: dict[str, Any], canc_recent: list[dict[str, Any]], ev: dict[str, Any], ep: float, cut_24h: float, cut_7d: float, s_iso: str, e_iso: str, day_s: str, src: str, mk: str) -> None:
    if ep >= cut_24h:
        canc["count_24h"] += 1
    if ep >= cut_7d:
        canc["count_7d"] += 1
    if s_iso <= day_s <= e_iso:
        canc["total"] += 1
        sk = str(ev.get("sub_kind") or "other")
        canc["stop_or_abort" if sk == "stop_or_abort" else ("tool_failures" if sk == "tool_failure" else "other")] += 1
        canc["by_source"][src] = canc["by_source"].get(src, 0) + 1
        canc_recent.append({"ts": round(ep, 3), "sub_kind": sk, "source": src, "conv_id": str(ev.get("conv_id") or ""), "step_index": ev.get("step_index"), "model_key": mk, "detail": str(ev.get("detail") or "")[:240]})


def _bump_dim_bucket(bucket: dict[str, dict[str, int]], key: str, *, in_5h: bool, in_7d: bool, in_win: bool) -> None:
    if not key: return
    rec = bucket.setdefault(key, {"error_count": 0, "last_5h": 0, "last_7d": 0})
    if in_5h: rec["last_5h"] += 1
    if in_7d: rec["last_7d"] += 1
    if in_win: rec["error_count"] += 1


def _resolve_event_dims(ev: dict[str, Any], db_convs: dict[str, dict[str, Any]]) -> tuple[str, str, str]:
    """Resolve canonical (role, project_id, root_session_id) from raw event metadata and db_convs."""
    cid = str(ev.get("conv_id") or "").strip()
    root_cid, seen = cid, ({cid} if cid else set())
    for _ in range(6 if (cid and db_convs) else 0):
        p_id = str((db_convs.get(root_cid) or {}).get("parent_id") or "")
        if not p_id or p_id in seen or p_id not in db_convs: break
        seen.add(p_id); root_cid = p_id
    meta = (db_convs.get(cid) or {}) if (cid and db_convs) else {}
    root_meta = (db_convs.get(root_cid) or {}) if (root_cid and db_convs) else {}
    raw_role = str(ev.get("role") or (meta.get("agent_name") if meta.get("is_subagent") else "") or "").strip()
    return ((resolve_canonical_role(raw_role) or raw_role) if raw_role else ""), str(ev.get("project_id") or meta.get("project_id") or root_meta.get("project_id") or "").strip(), root_cid


def aggregate_error_summary(
    all_evs: list[dict[str, Any]], *, eff_tz: Any, now_ep: float, start_d: date, end_d: date,
    total_calls: int, error_categories: tuple[tuple[str, str], ...], category_keys: tuple[str, ...],
    db_convs: dict[str, dict[str, Any]], specs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Bucketize collected telemetry events into 5 error categories, canceled_interrupted, and stream_drops."""
    cut_5h, cut_24h, cut_7d = now_ep - 5 * 3600, now_ep - 86400, now_ep - 7 * 86400
    s_iso, e_iso = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    span_days = max(1, (end_d - start_d).days + 1)
    step_h = 1 if span_days == 1 else (2 if span_days == 2 else 24)
    win_cnt, cnt_5h, cnt_24h, cnt_7d = ({k: 0 for k in category_keys} for _ in range(4))
    sources_map: dict[str, set[str]] = {k: set() for k in category_keys}
    cat_models: dict[str, dict[str, int]] = {k: {} for k in category_keys}
    last_seen, daily_map, by_model, by_role, by_project, by_session, win_drop_evs = {}, {}, {}, {}, {}, {}, []
    canc, canc_recent = empty_canceled_summary(), []
    for ev in all_evs:
        cat, ep = str(ev.get("category") or ""), float(ev.get("ts") or 0.0)
        if ep <= 0:
            continue
        mk, src = str(ev.get("model_key") or ""), str(ev.get("source") or "unknown")
        day_s, s1, _ = to_1h_slot("", ep)
        if eff_tz is not None and eff_tz != DISPLAY_TZ:
            dt_ev = datetime.fromtimestamp(ep, tz=eff_tz)
            day_s, s1 = dt_ev.strftime("%Y-%m-%d"), f"{dt_ev:%Y-%m-%d}T{dt_ev.hour:02d}"
        if cat == CANCELED_CATEGORY:
            _accumulate_canceled(canc, canc_recent, ev, ep, cut_24h, cut_7d, s_iso, e_iso, day_s, src, mk)
            continue
        if cat not in win_cnt:
            continue
        in_5h, in_7d, in_win = ep >= cut_5h, ep >= cut_7d, s_iso <= day_s <= e_iso
        if in_5h: cnt_5h[cat] += 1
        if ep >= cut_24h: cnt_24h[cat] += 1
        if in_7d: cnt_7d[cat] += 1
        if in_win:
            win_cnt[cat] += 1; sources_map[cat].add(src); last_seen[cat] = max(last_seen.get(cat, 0.0), ep)
            if mk: cat_models[cat][mk] = cat_models[cat].get(mk, 0) + 1
            slot_key = f"{day_s} {(int(s1[11:13]) // step_h) * step_h:02d}:00" if span_days <= 2 else day_s
            daily_map.setdefault(slot_key, {k: 0 for k in category_keys})[cat] += 1
            if cat == "timeout_stream_drop": win_drop_evs.append(ev)
        if in_5h or in_7d or in_win:
            _bump_dim_bucket(by_model, mk, in_5h=in_5h, in_7d=in_7d, in_win=in_win)
            rk, pk, sk = _resolve_event_dims(ev, db_convs)
            _bump_dim_bucket(by_role, rk, in_5h=in_5h, in_7d=in_7d, in_win=in_win)
            _bump_dim_bucket(by_project, pk, in_5h=in_5h, in_7d=in_7d, in_win=in_win)
            _bump_dim_bucket(by_session, sk, in_5h=in_5h, in_7d=in_7d, in_win=in_win)
    canc_recent.sort(key=lambda r: float(r.get("ts") or 0.0), reverse=True)
    canc["recent"] = canc_recent[:20]
    return _format_error_summary_payload(
        win_cnt, cnt_5h, cnt_24h, cnt_7d, sources_map, cat_models, last_seen, daily_map, by_model,
        canc, win_drop_evs, error_categories=error_categories, category_keys=category_keys,
        db_convs=db_convs, specs=specs, start_d=start_d, end_d=end_d, total_calls=total_calls,
        by_role=by_role, by_project=by_project, by_session=by_session,
    )


def _format_error_summary_payload(
    win_cnt: dict[str, int], cnt_5h: dict[str, int], cnt_24h: dict[str, int], cnt_7d: dict[str, int],
    sources_map: dict[str, set[str]], cat_models: dict[str, dict[str, int]], last_seen: dict[str, float],
    daily_map: dict[str, dict[str, int]], by_model: dict[str, dict[str, int]], canc: dict[str, Any],
    win_drop_evs: list[dict[str, Any]], *, error_categories: tuple[tuple[str, str], ...], category_keys: tuple[str, ...],
    db_convs: dict[str, dict[str, Any]], specs: dict[str, dict[str, Any]], start_d: date, end_d: date, total_calls: int,
    by_role: dict[str, dict[str, int]] | None = None, by_project: dict[str, dict[str, int]] | None = None,
    by_session: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any]:
    total_errors, err_24h, err_7d = sum(win_cnt.values()), sum(cnt_24h.values()), sum(cnt_7d.values())
    success_rate = 100.0 if (total_calls == 0 and total_errors == 0) else round(max(0.0, (1.0 - (total_errors / max(1, int(total_calls) + total_errors))) * 100.0), 2)
    by_category = [{
        "key": key, "label": label, "count": win_cnt[key],
        "pct_of_calls": round((win_cnt[key] / max(1, total_calls)) * 100.0, 2) if total_calls > 0 else 0.0,
        "sources": sorted(sources_map[key]),
        "top_models": [{"model_key": mk, "label": str((specs.get(mk) or {}).get("short_label") or mk), "count": cnt} for mk, cnt in sorted(cat_models[key].items(), key=lambda kv: (-kv[1], kv[0]))[:4]],
        "last_seen_ts": round(last_seen[key], 1) if key in last_seen else None, "last_5h": cnt_5h[key], "last_7d": cnt_7d[key],
    } for key, label in error_categories]
    span_days = max(1, (end_d - start_d).days + 1)
    if span_days <= 2:
        step_h = 1 if span_days == 1 else 2
        slot_keys = [f"{(start_d + timedelta(days=d)).strftime('%Y-%m-%d')} {h:02d}:00" for d in range(span_days) for h in range(0, 24, step_h)]
        granularity = "hourly"
    else:
        slot_keys = [(start_d + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(min(366, span_days))]
        granularity = "daily"
    daily_stacked = [{"date": sk, "total": sum((daily_map.get(sk) or {}).values()), **(daily_map.get(sk) or {k: 0 for k in category_keys})} for sk in slot_keys]
    return {
        "granularity": granularity, "total_errors": total_errors, "total_calls": int(total_calls), "success_rate_pct": success_rate,
        "errors_24h": err_24h, "errors_7d": err_7d, "total_7d": err_7d,
        "last_5h": {"total_errors": sum(cnt_5h.values()), "by_category": cnt_5h},
        "last_24h": {"total_errors": err_24h, "by_category": cnt_24h}, "last_7d": {"total_errors": err_7d, "by_category": cnt_7d},
        "daily_stacked": daily_stacked, "by_category": by_category, "by_model": by_model,
        "by_role": by_role or {}, "by_project": by_project or {}, "by_session": by_session or {},
        "canceled_interrupted": canc, "stream_drops": summarize_stream_drops(win_drop_evs, db_convs=db_convs, specs_map=specs, recent_limit=25),
    }


def empty_error_summary_payload(tot_calls: int, error_categories: tuple[tuple[str, str], ...], category_keys: tuple[str, ...]) -> dict[str, Any]:
    """Return an empty fallback `error_summary` dictionary."""
    return {
        "granularity": "daily", "total_errors": 0, "total_calls": tot_calls, "success_rate_pct": 100.0, "errors_24h": 0, "errors_7d": 0, "total_7d": 0,
        "last_5h": {"total_errors": 0, "by_category": {k: 0 for k in category_keys}},
        "last_24h": {"total_errors": 0, "by_category": {k: 0 for k in category_keys}},
        "last_7d": {"total_errors": 0, "by_category": {k: 0 for k in category_keys}},
        "daily_stacked": [], "by_category": [{"key": k, "label": lbl, "count": 0, "pct_of_calls": 0.0, "sources": [], "top_models": [], "last_seen_ts": None, "last_5h": 0, "last_7d": 0} for k, lbl in error_categories],
        "by_model": {}, "by_role": {}, "by_project": {}, "by_session": {},
        "canceled_interrupted": empty_canceled_summary(), "stream_drops": empty_stream_drops_summary(),
    }


def _set_err_rate(row: dict[str, Any], ec: int, denom: int) -> int:
    row["error_count"], row["error_rate_pct"] = ec, (round((ec / denom) * 100.0, 2) if denom > 0 else 0.0)
    return ec


def enrich_bundle_error_counts(bundle: dict[str, Any], err_sum: dict[str, Any]) -> None:
    """Attach error_count and error_rate_pct onto model, role, project, and session rows."""
    by_mod, by_role, by_proj, by_sess = err_sum.get("by_model") or {}, err_sum.get("by_role"), err_sum.get("by_project"), err_sum.get("by_session")
    has_role, has_proj, has_sess = isinstance(by_role, dict), isinstance(by_proj, dict), isinstance(by_sess, dict)
    seen_roles: set[str] = set(); _fb = lambda r: int(r.get("errors") or r.get("failed_tool_steps") or 0)
    for row in bundle.get("model_usage_vs_target") or ():
        if isinstance(row, dict): _set_err_rate(row, int((by_mod.get(str(row.get("model_key") or "")) or {}).get("error_count") or 0), int(row.get("actual_calls") or 0))
    for row in (r for r in (bundle.get("subagent_list") or ()) if isinstance(r, dict)):
        rk = str(row.get("role") or ""); canon_rk = (resolve_canonical_role(rk) or rk) if has_role else rk
        rec = (by_role.get(canon_rk) if isinstance(by_role.get(canon_rk), dict) else by_role.get(rk)) if has_role else None
        if isinstance(rec, dict): ec = 0 if canon_rk in seen_roles else int(rec.get("error_count") or 0); seen_roles.add(canon_rk)
        else: ec = _fb(row)
        _set_err_rate(row, ec, int(row.get("steps") or row.get("total_steps") or 0))
    att_s = lambda s: _set_err_rate(s, int(rec.get("error_count") or 0) if isinstance((rec := by_sess.get(str(s.get("conversation_id") or "")) if has_sess else None), dict) else _fb(s), int(s.get("window_steps") or 0))
    def att_p(p: dict[str, Any], s_sum: int) -> int:
        pid, is_r = str(p.get("project_id") or ""), bool(p.get("is_rollup")) or p.get("project_id") == "__other_projects__"
        rec = by_proj.get(pid) if (has_proj and not is_r) else None
        ec = max(int(rec.get("error_count") or 0), s_sum) if isinstance(rec, dict) else ((s_sum if (has_proj or has_sess) else (s_sum or _fb(p))) if is_r else (s_sum if (has_sess and s_sum > 0) else _fb(p)))
        return _set_err_rate(p, ec, int(p.get("window_steps") or p.get("total_steps") or 0))
    for s in bundle.get("sessions") or ():
        if isinstance(s, dict): att_s(s)
    if isinstance((p_hier := bundle.get("project_hierarchy")), dict):
        for pg in (r for r in (*(p_hier.get("top_projects") or ()), *([p_hier["other_projects"]] if isinstance(p_hier.get("other_projects"), dict) else ()), *(p_hier.get("idle_projects") or ())) if isinstance(r, dict)):
            by_pid, s_sum = {}, 0
            for s in pg.get("sessions") or ():
                if isinstance(s, dict):
                    s_ec = att_s(s); s_sum += s_ec
                    if spid := str(s.get("project_id") or ""): by_pid[spid] = by_pid.get(spid, 0) + s_ec
            op_sum = sum(att_p(op, by_pid.get(str(op.get("project_id") or ""), 0)) for op in (pg.get("projects") or ()) if isinstance(op, dict))
            att_p(pg, max(s_sum, op_sum))
