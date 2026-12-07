#!/usr/bin/env python3
"""
agy_nexus.error_telemetry — Five-Category Error, Canceled/Interrupted & Stream Drop Aggregator.

Aggregates genuine errors across selected window + rolling 5h/24h/7d horizons into five
canonical categories, routes stops/aborts/local tool failures to `canceled_interrupted`,
and delegates Four-Hop stream-drop + prompt-prefix waste forensics to `stream_drops`.
"""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import re
import time
from typing import Any

from agy_nexus.error_scan_cache import CACHE_VERSION, _SCAN_CACHE_LOCK, collect_transcript_events as _collect_cached_transcript_events, flush_error_scan_cache
from agy_nexus.model_pricing import classify_model_key, get_model_specs_map
from agy_nexus.stream_drops import CANCELED_CATEGORY, STOP_ABORT_RE, aggregate_error_summary, classify_transcript_step, empty_error_summary_payload, lock_file as _lock_file, write_mode_600 as _write_mode_600
from agy_nexus.telemetry_scanner import DISPLAY_TZ

ERROR_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("rate_limit_429", "Rate Limit (429)"), ("provider_overload_5xx", "Provider Overload (5xx)"),
    ("timeout_stream_drop", "Timeout or Stream Drop"), ("context_token_limit", "Context or Token Limit"),
    ("auth_budget_offline", "Auth, Budget or Offline Gate"),
)
CATEGORY_KEYS: tuple[str, ...] = tuple(k for k, _ in ERROR_CATEGORIES)
CATEGORY_LABELS: dict[str, str] = dict(ERROR_CATEGORIES)
MAX_LOG_EVENTS = 5000

_CTX_RE = re.compile(r"(context\s+(?:window|limit|length)|maximum\s+context|too\s+many\s+tokens|token\s+limit|prompt\s+is\s+too\s+long|context_length_exceeded)", re.I)
_429_RE = re.compile(r"(?:\b429\b|rate[_\s-]*limit|resource[_\s-]*exhausted|too\s+many\s+requests)", re.I)
_5XX_RE = re.compile(r"(?:\b5(?:00|02|03|04|29)\b|overload(?:ed)?|service\s+unavailable|bad\s+gateway|internal\s+error)", re.I)
_LOCAL_NON_STREAM_RE = re.compile(r"\b(?:tool\s+call\s+timed?\s*out|command\s+(?:timed?\s*out|exited)|chunk\s+not\s+found)\b", re.I)
_TO_RE = re.compile(
    r"(?:stream\s+(?:was\s+interrupted|interrupted|reset|timeout|drop(?:ped)?|idle|stalled|closed|ended\s+prematurely)"
    r"|timed?\s*out\s+waiting\s+for\s+(?:stream|response|server|headers|first\s+byte)"
    r"|(?:read|stream|idle|keepalive|upstream|connection|request|gateway|http|tls|handshake)\s*(?:timed?\s*out|timeout)"
    r"|keepalive\s+(?:expired|failed)|local\s+port\s+closed"
    r"|read\s+operation\s+timed\s+out|\b(?:rst_stream|goaway|econnreset|econnrefused|etimedout|epipe|499|sigterm)\b"
    r"|unexpected\s+eof|connection\s+reset|socket\s+hang\s+up|broken\s+pipe|idle\s+stream|language[_\s-]*server"
    r"|launcher\s+cap|\b240\s*(?:-?\s*seconds?|s)\b|container\s+(?:restart|stopped|killed|sigterm)"
    r"|chunked\s+(?:encoding\s+)?(?:error|reset)|tls\s+(?:drop|reset|handshake\s+failed|eof))",
    re.I,
)
_AUTH_RE = re.compile(
    r"(?:\b401\b|\b403\b|\bforbidden\b"
    r"|budget[_\s-]*(?:low|exhausted|exceeded|limit|gate|blocked|guard|cap|depleted|headroom|reached|unavailable|denied)"
    r"|\b(?:insufficient|out\s+of|over|zero|no)[_\s-]+budget\b"
    r"|unauthori[sz]ed|permission\s+denied|api\s*key|offline|discover\s+running|outside\s+allowed)",
    re.I,
)
_LAUNCHER_DROP_RE = re.compile(r"(?:240|cap|timeout|timed?\s*out|eof|reset|rst_stream|goaway|interrupted|127\.0\.0\.1|econnrefused|language[_\s-]*server)", re.I)


def classify_error_category(status_or_code: Any = "", detail: str = "") -> str:
    """Map an HTTP code, status token, or message to a canonical error category or `canceled_interrupted`."""
    code_s = str(status_or_code or "").strip().lower()
    text = f"{code_s} {detail or ''}".strip()
    if code_s == "429" or _429_RE.search(text):
        return "rate_limit_429"
    if code_s in ("401", "403"):
        return "auth_budget_offline"
    if _CTX_RE.search(text):
        return "context_token_limit"
    if code_s in ("500", "502", "503", "504", "529") or _5XX_RE.search(text):
        return "provider_overload_5xx"
    if _AUTH_RE.search(text):
        return "auth_budget_offline"
    if not _LOCAL_NON_STREAM_RE.search(text) and (code_s == "499" or _TO_RE.search(text)):
        return "timeout_stream_drop"
    return CANCELED_CATEGORY


def record_error_event(
    source: str, category: str = "", *, model_key: str = "", detail: str = "",
    status_code: Any = "", bg_dir: Path | None = None, ts: float | None = None,
) -> dict[str, Any]:
    """Append one compact error event to `error_events.jsonl` under an exclusive lock (mode 0600)."""
    try:
        from agy_nexus.config import AGY_BG_DIR
        eff_bg = Path(bg_dir).expanduser() if bg_dir else AGY_BG_DIR
        eff_bg.mkdir(parents=True, exist_ok=True)
        cat = category if (category in CATEGORY_LABELS or category == CANCELED_CATEGORY) else classify_error_category(status_code, detail)
        ev = {
            "ts": round(float(ts if ts is not None else time.time()), 3),
            "source": (source or "unknown").strip()[:48],
            "category": cat,
            "model_key": classify_model_key(model_key) if model_key else "",
            "status_code": str(status_code or "")[:24],
            "detail": (detail or "").strip()[:240],
        }
        log_path = eff_bg / "error_events.jsonl"
        with _lock_file(eff_bg / "error_events.lock"):
            lines = [ln for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()] if log_path.is_file() else []
            lines.append(json.dumps(ev, separators=(",", ":")))
            _write_mode_600(log_path, "\n".join(lines[-MAX_LOG_EVENTS:]) + "\n")
        if cat == "timeout_stream_drop":
            try:
                win_start, win_end = ev["ts"] - 18000.0, ev["ts"]
                drop_cnt = 0
                for ln in lines[-MAX_LOG_EVENTS:]:
                    try:
                        rec = json.loads(ln)
                    except Exception:
                        continue
                    if isinstance(rec, dict) and rec.get("category") == "timeout_stream_drop":
                        if win_start <= _parse_ts_epoch(rec.get("ts"), float("-inf")) <= win_end:
                            drop_cnt += 1
                if drop_cnt >= 3:
                    from agy_nexus import relay_bus
                    relay_bus.publish_event(
                        "stream_drop_spike",
                        title=f"Stream Disconnect Spike ({drop_cnt} in 5h)",
                        body=f"{ev['source']}: {ev['detail'][:160] or 'Repeated stream drops detected'}",
                        severity="warn",
                        url="/web#analytics",
                        data={"count": drop_cnt, "source": ev["source"], "model_key": ev["model_key"]},
                        dedupe_key="stream_drop_spike",
                        bg_dir=eff_bg,
                    )
            except Exception:
                pass
        return ev
    except Exception:
        return {}


def _parse_ts_epoch(raw: Any, fallback_ep: float = 0.0) -> float:
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw or "").strip()
    if not s:
        return fallback_ep
    try:
        return float(s)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
        return (dt if dt.tzinfo else dt.replace(tzinfo=DISPLAY_TZ)).timestamp()
    except Exception:
        return fallback_ep


def _scan_transcript_errors(t_path: Path, mtime: float, conv_id: str = "") -> list[dict[str, Any]]:
    """Scan a single transcript.jsonl for genuine errors, canceled/interrupted runs, and drop forensics."""
    cid = conv_id or (t_path.parent.parent.parent.name if t_path.parent.name == "logs" and t_path.parent.parent.name == ".system_generated" else "")
    events: list[dict[str, Any]] = []
    last_mk, prev_ep, pending_planner = "", None, None
    for idx, line in enumerate(t_path.read_text(encoding="utf-8", errors="replace").splitlines()):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        if obj.get("model"):
            last_mk = classify_model_key(str(obj.get("model") or ""))
        exp_ep = _parse_ts_epoch(obj.get("created_at") or obj.get("timestamp"), 0.0)
        ep = exp_ep if exp_ep > 0 else mtime
        ev = classify_transcript_step(
            obj, cid or str(obj.get("conversation_id") or ""), ep, prev_ep, idx, last_mk, pending_planner,
            classify_cat_fn=classify_error_category, classify_model_fn=classify_model_key,
        )
        if ev is not None:
            events.append(ev)
        typ_u, st_u = str(obj.get("type") or "").upper(), str(obj.get("status") or "").upper()
        if typ_u in ("PLANNER_RESPONSE", "MODEL", "ASSISTANT") and st_u in ("", "RUNNING", "PENDING", "STREAMING", "IN_PROGRESS") and not obj.get("error"):
            pending_planner = obj
        else:
            pending_planner = None
        if exp_ep > 0:
            prev_ep = exp_ep
    return events


def _collect_transcript_events(
    brain_dir: Path, bg_dir: Path, conv_models: dict[str, str],
    persist: bool = True, ram_events_cache: dict[str, Any] | None = None,
    pre_statted: dict[str, tuple[float, int]] | None = None,
) -> tuple[list[dict[str, Any]], set[str], set[str], set[str], set[str]]:
    """Load/update v2 transcript error cache and track per-conversation error/drop/stop flags."""
    return _collect_cached_transcript_events(
        brain_dir, bg_dir, conv_models, scan_fn=_scan_transcript_errors,
        category_labels=CATEGORY_LABELS, canceled_category=CANCELED_CATEGORY,
        persist=persist, ram_events_cache=ram_events_cache, pre_statted=pre_statted,
        lock_fn=_lock_file, write_fn=_write_mode_600,
    )


def _resolve_scope(
    scoped_project_id: str, scoped_cids: set[str] | None, scoped_workspaces: set[str] | None,
    db_convs: dict[str, dict[str, Any]], conv_map: dict[str, Any] | None,
) -> tuple[str, set[str] | None, set[str] | None]:
    """Normalize optional project, conversation, and workspace scope filters (None = unfiltered)."""
    pid = str(scoped_project_id or "").strip()
    eff_cids = set(scoped_cids) if scoped_cids is not None else ((set(db_convs) | set(conv_map or {})) if pid else None)
    ws_set = {str(w).strip().rstrip("/") for w in scoped_workspaces if str(w).strip()} if scoped_workspaces is not None else None
    return pid, eff_cids, ws_set


def _matches_error_scope(obj: dict[str, Any], *, eff_cids: set[str] | None, pid: str, ws_set: set[str] | None) -> bool:
    """Return True when an error/quota event matches the active project/conversation/workspace scope."""
    ev_cid = str(obj.get("conv_id") or obj.get("conversation_id") or "").strip()
    ev_pid = str(obj.get("project_id") or "").strip()
    ev_ws = str(obj.get("workspace") or obj.get("workspace_path") or "").strip().rstrip("/")
    ws_hit = bool(ev_ws and ws_set and (ev_ws in ws_set or ("/" not in ev_ws and any(w.rsplit("/", 1)[-1] == ev_ws for w in ws_set))))
    if (ev_cid and eff_cids is not None and ev_cid not in eff_cids) or (ev_pid and pid and ev_pid != pid) or (ev_ws and ws_set is not None and not ws_hit):
        return False
    return bool((ev_cid and eff_cids is not None and ev_cid in eff_cids) or (ev_pid and pid and ev_pid == pid) or ws_hit)


def _collect_log_and_db_events(
    bg_dir: Path, db_convs: dict[str, dict[str, Any]], conv_models: dict[str, str],
    quota_info: dict[str, Any] | None, ctx_cids: set[str], drop_cids: set[str],
    err_cids: set[str], stop_cids: set[str], end_d: date, now_ep: float,
    *, scoped_cids: set[str] | None = None, scoped_workspaces: set[str] | None = None, scoped_project_id: str = "",
) -> list[dict[str, Any]]:
    """Collect runtime error_events.jsonl, quota 429s, and SQLite conversation status events."""
    pid, eff_cids, ws_set = _resolve_scope(scoped_project_id, scoped_cids, scoped_workspaces, db_convs, conv_models)
    is_scoped = bool(pid) or (eff_cids is not None) or (ws_set is not None)
    events: list[dict[str, Any]] = []
    log_path = bg_dir / "error_events.jsonl"
    if log_path.is_file():
        for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                obj = json.loads(ln) if ln.strip() else None
            except Exception:
                obj = None
            if not isinstance(obj, dict) or (is_scoped and not _matches_error_scope(obj, eff_cids=eff_cids, pid=pid, ws_set=ws_set)):
                continue
            raw_cat, src, det = str(obj.get("category") or ""), str(obj.get("source") or "runtime_log"), str(obj.get("detail") or "")
            if src == "agy_launcher":
                if raw_cat == "timeout_stream_drop" and (STOP_ABORT_RE.search(det) or ("killed" in det.lower() and not _LAUNCHER_DROP_RE.search(det))):
                    raw_cat = CANCELED_CATEGORY
                elif raw_cat == CANCELED_CATEGORY and _LAUNCHER_DROP_RE.search(det) and not STOP_ABORT_RE.search(det):
                    raw_cat = "timeout_stream_drop"
            if raw_cat in CATEGORY_LABELS or raw_cat == CANCELED_CATEGORY:
                ev_cid = str(obj.get("conv_id") or obj.get("conversation_id") or "").strip()
                ev = {"ts": _parse_ts_epoch(obj.get("ts"), 0.0), "category": raw_cat, "source": src, "model_key": str(obj.get("model_key") or ""), "detail": det[:240], "conv_id": ev_cid}
                if raw_cat == CANCELED_CATEGORY:
                    ev["sub_kind"] = str(obj.get("sub_kind") or ("stop_or_abort" if src == "agy_launcher" else "other"))
                events.append(ev)

    q_state: dict[str, Any] = {}
    if (qs_path := bg_dir / "quota_state.json").is_file():
        try:
            loaded = json.loads(qs_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                q_state = loaded
        except Exception:
            pass
    q_events = list((quota_info or {}).get("quota_429_events") or q_state.get("events") or [])
    for ev in q_events:
        if isinstance(ev, dict) and (not is_scoped or _matches_error_scope(ev, eff_cids=eff_cids, pid=pid, ws_set=ws_set)):
            pool = str(ev.get("pool") or "").lower()
            q_rec = {"ts": _parse_ts_epoch(ev.get("ts"), now_ep), "category": "rate_limit_429", "source": "ide_quota_gate", "model_key": "claude_sonnet_5_5" if pool in ("claude", "partner") else "carbon"}
            if q_cid := str(ev.get("conv_id") or ev.get("conversation_id") or "").strip():
                q_rec["conv_id"] = q_cid
            events.append(q_rec)
    legacy_429 = int(q_state.get("total_429_count") or 0) - len(q_events)
    if (not is_scoped) and legacy_429 > 0 and date.fromtimestamp(now_ep, tz=DISPLAY_TZ) <= end_d:
        events.extend({"ts": now_ep, "category": "rate_limit_429", "source": "ide_quota_gate", "model_key": ""} for _ in range(min(legacy_429, 200)))

    for cid, meta in db_convs.items():
        if eff_cids is not None and cid not in eff_cids:
            continue
        st_u = str(meta.get("status") or "").upper()
        is_stop = bool(meta.get("killed")) or any(k in st_u for k in ("ABORT", "CANCEL", "STOP"))
        is_fail = any(k in st_u for k in ("ERROR", "FAILED"))
        if not (is_stop or is_fail) or (ep := _parse_ts_epoch(meta.get("last_modified"), 0.0)) <= 0:
            continue
        mk = conv_models.get(cid) or (classify_model_key(str(meta.get("agent_name") or "")) if meta.get("agent_name") else "")
        if is_stop and cid not in stop_cids:
            events.append({"ts": ep, "category": CANCELED_CATEGORY, "sub_kind": "stop_or_abort", "source": "ide_session", "model_key": mk, "conv_id": cid, "detail": f"DB killed={int(bool(meta.get('killed')))} status={st_u}"[:240]})
        elif (not is_stop) and is_fail and cid not in (ctx_cids | drop_cids | err_cids | stop_cids):
            events.append({"ts": ep, "category": CANCELED_CATEGORY, "sub_kind": "session_failed", "source": "ide_session", "model_key": mk, "conv_id": cid, "detail": f"DB status={st_u}"[:240]})
    return events


def build_error_summary(
    *, brain_dir: Path, db_convs: dict[str, dict[str, Any]], quota_info: dict[str, Any] | None,
    bg_dir: Path, start_d: date, end_d: date, now_loc: datetime, total_calls: int,
    conv_models: dict[str, str] | None = None, tz: Any = None, persist: bool = True,
    ram_events_cache: dict[str, Any] | None = None, pre_statted: dict[str, tuple[float, int]] | None = None,
    scoped_cids: set[str] | None = None, scoped_workspaces: set[str] | None = None, scoped_project_id: str = "",
) -> dict[str, Any]:
    """Assemble five-category error summary, non-error canceled/interrupted counts, and stream-drop forensics."""
    eff_tz, now_ep, cmap = tz or DISPLAY_TZ, now_loc.timestamp(), conv_models or {}
    pid, eff_cids, _ = _resolve_scope(scoped_project_id, scoped_cids, scoped_workspaces, db_convs, cmap)
    t_evs, ctx_cids, drop_cids, err_cids, stop_cids = _collect_transcript_events(
        brain_dir, bg_dir, cmap, persist=persist, ram_events_cache=ram_events_cache, pre_statted=pre_statted,
    )
    if eff_cids is not None:
        t_evs = [ev for ev in t_evs if str(ev.get("conv_id") or "") in eff_cids]
        ctx_cids, drop_cids, err_cids, stop_cids = ctx_cids & eff_cids, drop_cids & eff_cids, err_cids & eff_cids, stop_cids & eff_cids
    log_evs = _collect_log_and_db_events(
        bg_dir, db_convs, cmap, quota_info, ctx_cids, drop_cids, err_cids, stop_cids, end_d, now_ep,
        scoped_cids=eff_cids, scoped_workspaces=scoped_workspaces, scoped_project_id=pid,
    )
    return aggregate_error_summary(
        t_evs + log_evs, eff_tz=eff_tz, now_ep=now_ep, start_d=start_d, end_d=end_d, total_calls=total_calls,
        error_categories=ERROR_CATEGORIES, category_keys=CATEGORY_KEYS, db_convs=db_convs, specs=get_model_specs_map(),
    )


def attach_error_summary(
    bundle: dict[str, Any], *, brain_dir: Path, db_convs: dict[str, dict[str, Any]],
    quota_info: dict[str, Any] | None, bg_dir: Path, start_d: date, end_d: date,
    now_loc: datetime, conv_cache: dict[str, dict[str, Any]] | None = None, persist: bool = True,
    ram_events_cache: dict[str, Any] | None = None, pre_statted: dict[str, tuple[float, int]] | None = None,
    scoped_cids: set[str] | None = None, scoped_workspaces: set[str] | None = None, scoped_project_id: str = "",
) -> None:
    """Attach error_summary onto stats bundle and error_count/error_rate_pct onto Model Workload rows."""
    cmap = {cid: str(cd.get("last_conv_model") or "") for cid, cd in (conv_cache or {}).items() if isinstance(cd, dict) and cd.get("last_conv_model")}
    tot_calls = int((bundle.get("kpis") or {}).get("window_steps") or 0)
    pid, eff_cids, _ = _resolve_scope(scoped_project_id, scoped_cids, scoped_workspaces, db_convs, conv_cache)
    try:
        err_sum = build_error_summary(
            brain_dir=brain_dir, db_convs=db_convs, quota_info=quota_info, bg_dir=bg_dir,
            start_d=start_d, end_d=end_d, now_loc=now_loc, total_calls=tot_calls,
            conv_models=cmap, persist=persist, ram_events_cache=ram_events_cache, pre_statted=pre_statted,
            scoped_cids=eff_cids, scoped_workspaces=scoped_workspaces, scoped_project_id=pid,
        )
    except Exception:
        err_sum = empty_error_summary_payload(tot_calls, ERROR_CATEGORIES, CATEGORY_KEYS)
    bundle["error_summary"] = err_sum
    by_mod = err_sum.get("by_model") or {}
    for row in bundle.get("model_usage_vs_target") or []:
        mk = str(row.get("model_key") or "")
        ec, ac = int((by_mod.get(mk) or {}).get("error_count") or 0), int(row.get("actual_calls") or 0)
        row["error_count"], row["error_rate_pct"] = ec, (round((ec / ac) * 100.0, 2) if ac > 0 else 0.0)
