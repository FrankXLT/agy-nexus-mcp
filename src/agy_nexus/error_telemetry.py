#!/usr/bin/env python3
"""
agy_nexus.error_telemetry — Five-Category Model & Connection Error Aggregator.

Aggregates errors across selected window + rolling 5h/7d windows into five canonical
categories using an incremental transcript scan cache, SQLite killed runs,
quota 429 history, and rolling runtime logs (`error_events.jsonl`).
"""

from __future__ import annotations

import contextlib
from datetime import date, datetime, timedelta
import fcntl
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Iterator

from agy_nexus.model_pricing import classify_model_key, get_model_specs_map
from agy_nexus.telemetry_scanner import DISPLAY_TZ

ERROR_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("rate_limit_429", "Rate Limit (429)"),
    ("provider_overload_5xx", "Provider Overload (5xx)"),
    ("timeout_stream_drop", "Timeout or Stream Drop"),
    ("context_token_limit", "Context or Token Limit"),
    ("auth_budget_offline", "Auth, Budget or Offline Gate"),
)
CATEGORY_KEYS: tuple[str, ...] = tuple(k for k, _ in ERROR_CATEGORIES)
CATEGORY_LABELS: dict[str, str] = dict(ERROR_CATEGORIES)
MAX_LOG_EVENTS, CACHE_VERSION = 5000, 1

_CTX_RE = re.compile(r"(context\s+(?:window|limit|length)|maximum\s+context|too\s+many\s+tokens|token\s+limit|prompt\s+is\s+too\s+long|context_length_exceeded)", re.I)
_429_RE = re.compile(r"(?:\b429\b|rate[_\s-]*limit|resource[_\s-]*exhausted|too\s+many\s+requests)", re.I)
_5XX_RE = re.compile(r"(?:\b5(?:00|02|03|04|29)\b|overload(?:ed)?|service\s+unavailable|bad\s+gateway|internal\s+error)", re.I)
_TO_RE = re.compile(r"(?:timed?\s*out|\btimeout\b|stream\s+drop|connection\s+reset|broken\s+pipe|unexpected\s+eof|aborted|killed)", re.I)
_AUTH_RE = re.compile(r"(?:\b401\b|\b403\b|budget[_\s-]*low|unauthori[sz]ed|permission\s+denied|api\s*key|offline|discover\s+running|outside\s+allowed)", re.I)


@contextlib.contextmanager
def _lock_file(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _write_mode_600(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def classify_error_category(status_or_code: Any = "", detail: str = "") -> str:
    """Map an HTTP code, status token, or error message to one of the 5 error category keys."""
    code_s = str(status_or_code or "").strip().lower()
    text = f"{code_s} {detail or ''}".strip()
    if code_s == "429" or _429_RE.search(text):
        return "rate_limit_429"
    if _CTX_RE.search(text):
        return "context_token_limit"
    if code_s in ("500", "502", "503", "504", "529") or _5XX_RE.search(text):
        return "provider_overload_5xx"
    if code_s in ("401", "403") or _AUTH_RE.search(text):
        return "auth_budget_offline"
    if _TO_RE.search(text):
        return "timeout_stream_drop"
    return "auth_budget_offline" if "budget" in text.lower() else "timeout_stream_drop"


def record_error_event(
    source: str, category: str = "", *, model_key: str = "", detail: str = "",
    status_code: Any = "", bg_dir: Path | None = None, ts: float | None = None,
) -> dict[str, Any]:
    """Append one compact error event to `error_events.jsonl` under an exclusive lock (mode 0600)."""
    try:
        from agy_nexus.config import AGY_BG_DIR
        eff_bg = Path(bg_dir).expanduser() if bg_dir else AGY_BG_DIR
        eff_bg.mkdir(parents=True, exist_ok=True)
        cat = category if category in CATEGORY_LABELS else classify_error_category(status_code, detail)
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


def _scan_transcript_errors(t_path: Path, mtime: float) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    last_mk = ""
    for line in t_path.read_text(encoding="utf-8", errors="replace").splitlines():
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
        if str(obj.get("source") or "").upper() == "USER_EXPLICIT" or str(obj.get("type") or "").upper() == "USER_INPUT":
            continue
        st_u, typ_u, err_val, c_txt = str(obj.get("status") or "").upper(), str(obj.get("type") or "").upper(), obj.get("error"), str(obj.get("content") or "")
        if not ((st_u == "ERROR") or ("ERROR" in typ_u) or bool(err_val)) and (len(c_txt) > 900 or not _CTX_RE.search(c_txt)):
            continue
        detail = str(err_val or c_txt)[:240]
        if detail or st_u == "ERROR":
            ep = _parse_ts_epoch(obj.get("created_at") or obj.get("timestamp"), mtime)
            mk = classify_model_key(str(obj.get("model") or last_mk)) if (obj.get("model") or last_mk) else ""
            events.append({"ts": ep, "category": classify_error_category("", detail), "source": "ide_transcript", "model_key": mk})
    return events


def _collect_transcript_events(brain_dir: Path, bg_dir: Path, conv_models: dict[str, str]) -> tuple[list[dict[str, Any]], set[str]]:
    cache_path = bg_dir / "error_scan_cache.json"
    cache: dict[str, Any] = {"cache_version": CACHE_VERSION, "conversations": {}}
    if cache_path.is_file():
        try:
            loaded = json.loads(cache_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict) and loaded.get("cache_version") == CACHE_VERSION:
                cache = loaded
        except Exception:
            pass
    conv_cache: dict[str, Any] = cache.setdefault("conversations", {})
    out, ctx_cids, dirty = [], set(), False
    for entry in (brain_dir.iterdir() if brain_dir.is_dir() else ()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        t_path = entry / ".system_generated" / "logs" / "transcript.jsonl"
        if not t_path.is_file():
            continue
        try:
            st = t_path.stat()
            mt, sz = round(st.st_mtime, 2), int(st.st_size)
        except OSError:
            continue
        rec = conv_cache.get(entry.name)
        if isinstance(rec, dict) and rec.get("mtime") == mt and rec.get("size") == sz and isinstance(rec.get("events"), list):
            evs = rec["events"]
        else:
            evs = _scan_transcript_errors(t_path, mt)
            conv_cache[entry.name] = {"mtime": mt, "size": sz, "events": evs}
            dirty = True
        fb_mk = conv_models.get(entry.name) or ""
        for ev in evs:
            if ev.get("category") == "context_token_limit":
                ctx_cids.add(entry.name)
            out.append({**ev, "model_key": ev.get("model_key") or fb_mk})
    if dirty:
        try:
            bg_dir.mkdir(parents=True, exist_ok=True)
            _write_mode_600(cache_path, json.dumps(cache, separators=(",", ":")))
        except Exception:
            pass
    return out, ctx_cids


def _collect_log_and_db_events(
    bg_dir: Path, db_convs: dict[str, dict[str, Any]], conv_models: dict[str, str],
    quota_info: dict[str, Any] | None, ctx_cids: set[str], end_d: date, now_ep: float,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    log_path = bg_dir / "error_events.jsonl"
    if log_path.is_file():
        for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                obj = json.loads(ln) if ln.strip() else None
            except Exception:
                obj = None
            if isinstance(obj, dict) and obj.get("category") in CATEGORY_LABELS:
                events.append({"ts": _parse_ts_epoch(obj.get("ts"), 0.0), "category": str(obj["category"]), "source": str(obj.get("source") or "runtime_log"), "model_key": str(obj.get("model_key") or "")})

    q_state: dict[str, Any] = {}
    if (bg_dir / "quota_state.json").is_file():
        try:
            loaded = json.loads((bg_dir / "quota_state.json").read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                q_state = loaded
        except Exception:
            pass
    q_events = list((quota_info or {}).get("quota_429_events") or q_state.get("events") or [])
    for ev in q_events:
        if isinstance(ev, dict):
            pool = str(ev.get("pool") or "").lower()
            events.append({"ts": _parse_ts_epoch(ev.get("ts"), now_ep), "category": "rate_limit_429", "source": "ide_quota_gate", "model_key": "claude_sonnet_5_5" if pool in ("claude", "partner") else "carbon"})
    legacy_429 = int(q_state.get("total_429_count") or 0) - len(q_events)
    if legacy_429 > 0 and date.fromtimestamp(now_ep, tz=DISPLAY_TZ) <= end_d:
        events.extend({"ts": now_ep, "category": "rate_limit_429", "source": "ide_quota_gate", "model_key": ""} for _ in range(min(legacy_429, 200)))

    for cid, meta in db_convs.items():
        st_u = str(meta.get("status") or "").upper()
        if cid in ctx_cids or not (bool(meta.get("killed")) or any(k in st_u for k in ("ERROR", "ABORT", "FAILED"))):
            continue
        ep = _parse_ts_epoch(meta.get("last_modified"), 0.0)
        if ep > 0:
            mk = conv_models.get(cid) or (classify_model_key(str(meta.get("agent_name") or "")) if meta.get("agent_name") else "")
            events.append({"ts": ep, "category": "timeout_stream_drop", "source": "ide_session", "model_key": mk})
    return events


def build_error_summary(
    *, brain_dir: Path, db_convs: dict[str, dict[str, Any]], quota_info: dict[str, Any] | None,
    bg_dir: Path, start_d: date, end_d: date, now_loc: datetime, total_calls: int,
    conv_models: dict[str, str] | None = None, tz: Any = None,
) -> dict[str, Any]:
    """Assemble five-category error summary across selected window plus rolling 5h/7d horizons."""
    eff_tz, now_ep, cmap = tz or DISPLAY_TZ, now_loc.timestamp(), conv_models or {}
    cut_5h, cut_7d, s_iso, e_iso = now_ep - 5 * 3600, now_ep - 7 * 86400, start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    t_evs, ctx_cids = _collect_transcript_events(brain_dir, bg_dir, cmap)
    all_evs = t_evs + _collect_log_and_db_events(bg_dir, db_convs, cmap, quota_info, ctx_cids, end_d, now_ep)

    win_cnt, cnt_5h, cnt_7d = ({k: 0 for k in CATEGORY_KEYS} for _ in range(3))
    sources_map: dict[str, set[str]] = {k: set() for k in CATEGORY_KEYS}
    cat_models: dict[str, dict[str, int]] = {k: {} for k in CATEGORY_KEYS}
    last_seen, daily_map, by_model = {}, {}, {}

    for ev in all_evs:
        cat, ep = str(ev.get("category") or ""), float(ev.get("ts") or 0.0)
        if cat not in win_cnt or ep <= 0:
            continue
        mk, src = str(ev.get("model_key") or ""), str(ev.get("source") or "unknown")
        day_s = datetime.fromtimestamp(ep, tz=eff_tz).strftime("%Y-%m-%d")
        if ep >= cut_5h:
            cnt_5h[cat] += 1
            if mk:
                by_model.setdefault(mk, {"error_count": 0, "last_5h": 0, "last_7d": 0})["last_5h"] += 1
        if ep >= cut_7d:
            cnt_7d[cat] += 1
            if mk:
                by_model.setdefault(mk, {"error_count": 0, "last_5h": 0, "last_7d": 0})["last_7d"] += 1
        if s_iso <= day_s <= e_iso:
            win_cnt[cat] += 1
            sources_map[cat].add(src)
            last_seen[cat] = max(last_seen.get(cat, 0.0), ep)
            if mk:
                cat_models[cat][mk] = cat_models[cat].get(mk, 0) + 1
                by_model.setdefault(mk, {"error_count": 0, "last_5h": 0, "last_7d": 0})["error_count"] += 1
            daily_map.setdefault(day_s, {k: 0 for k in CATEGORY_KEYS})[cat] += 1

    specs = get_model_specs_map()
    total_errors = sum(win_cnt.values())
    success_rate = 100.0 if (total_calls == 0 and total_errors == 0) else round(max(0.0, (1.0 - (total_errors / max(1, int(total_calls) + total_errors))) * 100.0), 2)
    by_category = [{
        "key": key, "label": label, "count": win_cnt[key],
        "pct_of_calls": round((win_cnt[key] / max(1, total_calls)) * 100.0, 2) if total_calls > 0 else 0.0,
        "sources": sorted(sources_map[key]),
        "top_models": [{"model_key": mk, "label": str((specs.get(mk) or {}).get("short_label") or mk), "count": cnt} for mk, cnt in sorted(cat_models[key].items(), key=lambda kv: (-kv[1], kv[0]))[:4]],
        "last_seen_ts": round(last_seen[key], 1) if key in last_seen else None,
        "last_5h": cnt_5h[key], "last_7d": cnt_7d[key],
    } for key, label in ERROR_CATEGORIES]
    daily_stacked = [
        {"date": (ds := (start_d + timedelta(days=i)).strftime("%Y-%m-%d")), "total": sum((daily_map.get(ds) or {}).values()), **(daily_map.get(ds) or {k: 0 for k in CATEGORY_KEYS})}
        for i in range(min(366, max(1, (end_d - start_d).days + 1)))
    ]
    return {
        "total_errors": total_errors, "total_calls": int(total_calls), "success_rate_pct": success_rate,
        "last_5h": {"total_errors": sum(cnt_5h.values()), "by_category": cnt_5h},
        "last_7d": {"total_errors": sum(cnt_7d.values()), "by_category": cnt_7d},
        "daily_stacked": daily_stacked, "by_category": by_category, "by_model": by_model,
    }


def attach_error_summary(
    bundle: dict[str, Any], *, brain_dir: Path, db_convs: dict[str, dict[str, Any]],
    quota_info: dict[str, Any] | None, bg_dir: Path, start_d: date, end_d: date,
    now_loc: datetime, conv_cache: dict[str, dict[str, Any]] | None = None,
) -> None:
    """Attach error_summary onto stats bundle and error_count/error_rate_pct onto Model Workload rows."""
    cmap = {cid: str(cd.get("last_conv_model") or "") for cid, cd in (conv_cache or {}).items() if isinstance(cd, dict) and cd.get("last_conv_model")}
    tot_calls = int((bundle.get("kpis") or {}).get("window_steps") or 0)
    try:
        err_sum = build_error_summary(brain_dir=brain_dir, db_convs=db_convs, quota_info=quota_info, bg_dir=bg_dir, start_d=start_d, end_d=end_d, now_loc=now_loc, total_calls=tot_calls, conv_models=cmap)
    except Exception:
        err_sum = {
            "total_errors": 0, "total_calls": tot_calls, "success_rate_pct": 100.0,
            "last_5h": {"total_errors": 0, "by_category": {k: 0 for k in CATEGORY_KEYS}},
            "last_7d": {"total_errors": 0, "by_category": {k: 0 for k in CATEGORY_KEYS}},
            "daily_stacked": [], "by_category": [{"key": k, "label": lbl, "count": 0, "pct_of_calls": 0.0, "sources": [], "top_models": [], "last_seen_ts": None, "last_5h": 0, "last_7d": 0} for k, lbl in ERROR_CATEGORIES],
            "by_model": {},
        }
    bundle["error_summary"] = err_sum
    by_mod = err_sum.get("by_model") or {}
    for row in bundle.get("model_usage_vs_target") or []:
        mk = str(row.get("model_key") or "")
        ec, ac = int((by_mod.get(mk) or {}).get("error_count") or 0), int(row.get("actual_calls") or 0)
        row["error_count"], row["error_rate_pct"] = ec, (round((ec / ac) * 100.0, 2) if ac > 0 else 0.0)
