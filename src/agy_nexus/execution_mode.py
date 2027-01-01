#!/usr/bin/env python3
"""agy_nexus.execution_mode — Automated vs Manual Execution Mode Attribution & Next 5h Quota Reset."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import stat
import threading
from typing import Any
from zoneinfo import ZoneInfo

from agy_nexus.cost_ledger_slots import distribute_day_to_6h_slots, extract_session_day_weights
from agy_nexus.hourly_horizons import compute_hourly_horizons

_AUTO_CIDS_LOCK = threading.Lock()
_AUTO_CIDS_CACHE: dict[tuple[str, int, int, int, int], set[str]] = {}
_MAX_CACHE_ENTRIES = 64


def _safe_nonneg_int(raw: Any) -> int:
    """Coerce raw scalar to a non-negative int, rejecting bool, None, and non-finite floats."""
    if isinstance(raw, bool) or raw is None:
        return 0
    if isinstance(raw, float) and not math.isfinite(raw):
        return 0
    try:
        val = int(raw)
        return val if val > 0 else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def _norm_slot_key(raw_k: Any) -> str | None:
    """Normalize a 1h slot key to 'YYYY-MM-DDTHH', returning None if malformed."""
    if not isinstance(raw_k, str) or len(raw_k) < 13 or raw_k[10] != "T":
        return None
    ds = raw_k[:10]
    try:
        date.fromisoformat(ds)
        hr = int(raw_k[11:13])
    except ValueError:
        return None
    return f"{ds}T{hr:02d}" if 0 <= hr <= 23 else None


def _resolve_tz(tz: Any = None, *, default_local: bool = False) -> Any:
    """Resolve an explicit timezone, DISPLAY_TZ, or OS local timezone."""
    if tz is not None:
        if isinstance(tz, str):
            try:
                return ZoneInfo(tz.strip())
            except Exception:
                return datetime.now().astimezone().tzinfo or timezone.utc
        return tz
    if not default_local:
        try:
            from agy_nexus.telemetry_scanner import DISPLAY_TZ

            return DISPLAY_TZ
        except Exception:
            pass
    return datetime.now().astimezone().tzinfo or timezone.utc


def _resolve_today_and_hour(today_d: Any, eff_tz: Any) -> tuple[str, int]:
    """Resolve (today_iso, now_hour) for archived 6h slot distribution."""
    now_loc = datetime.now(eff_tz)
    if isinstance(today_d, datetime):
        return today_d.date().isoformat(), int(today_d.hour)
    if isinstance(today_d, date):
        t_iso = today_d.isoformat()
        return t_iso, (int(now_loc.hour) if t_iso == now_loc.date().isoformat() else 23)
    if isinstance(today_d, str) and len(today_d.strip()) >= 10:
        t_iso = today_d.strip()[:10]
        return t_iso, (int(now_loc.hour) if t_iso == now_loc.date().isoformat() else 23)
    return now_loc.date().isoformat(), int(now_loc.hour)


def _resolve_root_cid(cid: str, conv_map: dict[str, dict[str, Any]], max_hops: int = 16) -> str:
    """Follow parent_id / root_cid links with cycle guard to identify the root conversation."""
    cur = cid
    seen: set[str] = {cid}
    for _ in range(max_hops):
        entry = conv_map.get(cur)
        if not isinstance(entry, dict):
            break
        explicit_root = str(entry.get("root_cid") or "").strip()
        if explicit_root and explicit_root != cur and explicit_root not in seen:
            if explicit_root in conv_map:
                seen.add(explicit_root)
                cur = explicit_root
                continue
            return explicit_root
        parent = str(entry.get("parent_id") or entry.get("parent_conversation_id") or "").strip()
        if not parent or parent in seen:
            break
        if parent in conv_map:
            seen.add(parent)
            cur = parent
            continue
        return parent
    return cur


def _parse_epoch_generic(raw: Any) -> float | None:
    """Parse finite positive numeric epoch or ISO-8601 timestamp string into UTC epoch seconds."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if (math.isfinite(val) and val > 0.0) else None
    if isinstance(raw, str) and (s := raw.strip()):
        try:
            num = float(s)
            if math.isfinite(num) and num > 0.0:
                return num
        except ValueError:
            pass
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            val = dt.timestamp()
            return val if math.isfinite(val) else None
        except ValueError:
            return None
    return None


def _daypart_for_hour(hour: int) -> str:
    """Map local 24h hour (0..23) to canonical daypart id."""
    if hour < 6:
        return "overnight"
    if hour < 12:
        return "morning"
    if hour < 18:
        return "afternoon"
    return "evening"


def _read_bounded_json(path: Path, max_bytes: int = 2 * 1024 * 1024) -> Any | None:
    """Read JSON from a regular non-symlink file up to max_bytes, or return None."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes:
            return None
        chunks: list[bytes] = []
        rem = max_bytes + 1
        while rem > 0 and (chunk := os.read(fd, min(rem, 65536))):
            chunks.append(chunk)
            rem -= len(chunk)
        raw = b"".join(chunks)
        if len(raw) > max_bytes:
            return None
        return json.loads(raw.decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def load_auto_cids(bg_dir: Path | str | None) -> set[str]:
    """Return mtime-memoized set of automated conversation_ids (created_new_session is True) from job-*.json."""
    if not bg_dir:
        return set()
    try:
        p_dir = Path(bg_dir).expanduser().resolve()
        if not p_dir.is_dir():
            return set()
        dir_stat = p_dir.stat()
        job_files: list[tuple[Path, int]] = []
        for jf in p_dir.glob("job-*.json"):
            try:
                if jf.is_symlink() or not jf.is_file():
                    continue
                job_files.append((jf, int(jf.stat().st_mtime_ns)))
            except OSError:
                continue
        max_mtime = max((m for _, m in job_files), default=0)
        sum_mtime = sum(m for _, m in job_files)
        cache_key = (str(p_dir), int(dir_stat.st_mtime_ns), len(job_files), max_mtime, sum_mtime)
    except OSError:
        return set()

    with _AUTO_CIDS_LOCK:
        cached = _AUTO_CIDS_CACHE.get(cache_key)
        if cached is not None:
            return set(cached)

    cids: set[str] = set()
    for jf, _ in job_files:
        data = _read_bounded_json(jf)
        if isinstance(data, dict) and data.get("created_new_session") is True:
            cid = str(data.get("conversation_id") or "").strip()
            if cid:
                cids.add(cid)

    with _AUTO_CIDS_LOCK:
        if len(_AUTO_CIDS_CACHE) >= _MAX_CACHE_ENTRIES:
            _AUTO_CIDS_CACHE.clear()
        _AUTO_CIDS_CACHE[cache_key] = set(cids)
    return set(cids)


def _fold_api_budget_entries(
    auto_toks: dict[str, int], bud_path: Path | None, eff_tz: Any, target_pid: str | None = None,
) -> None:
    """Fold direct Gemini API budget entries as automated tokens (0 steps) into local 1h slots."""
    if bud_path is None:
        return
    data = _read_bounded_json(bud_path)
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return
    eff_pid = str(target_pid or "").strip()
    for e in entries:
        if not isinstance(e, dict):
            continue
        if eff_pid and str(e.get("project_id") or "").strip() != eff_pid:
            continue
        in_t = _safe_nonneg_int(e.get("in") if e.get("in") is not None else e.get("uncached_input_tokens"))
        c_t = _safe_nonneg_int(e.get("cached") if e.get("cached") is not None else e.get("cached_input_tokens"))
        out_t = _safe_nonneg_int(e.get("out") if e.get("out") is not None else e.get("output_tokens"))
        tok = (in_t + c_t + out_t) or _safe_nonneg_int(e.get("tokens"))
        if tok <= 0:
            continue
        ep = _parse_epoch_generic(e.get("ts")) or _parse_epoch_generic(e.get("created_at")) or _parse_epoch_generic(e.get("timestamp"))
        if ep is not None and ep > 0.0:
            try:
                dt_loc = datetime.fromtimestamp(ep, tz=eff_tz)
            except (OverflowError, OSError, ValueError):
                continue
            sl_k = f"{dt_loc.year:04d}-{dt_loc.month:02d}-{dt_loc.day:02d}T{dt_loc.hour:02d}"
        else:
            ds = str(e.get("date_iso") or "").strip()
            if len(ds) != 10:
                continue
            try:
                date.fromisoformat(ds)
            except ValueError:
                continue
            sl_k = f"{ds}T12"
        auto_toks[sl_k] = auto_toks.get(sl_k, 0) + tok


def _fold_archived_ledger_convs(
    auto_steps: dict[str, int],
    auto_toks: dict[str, int],
    ledger_convs: Any,
    live_cids: set[str],
    combined_map: dict[str, dict[str, Any]],
    auto_cids: set[str],
    today_iso: str,
    now_hour: int,
    target_pid: str | None = None,
) -> None:
    """Distribute archived automated ledger conversations across T00/T06/T12/T18 via cost_ledger_slots."""
    if not ledger_convs or not auto_cids:
        return
    if isinstance(ledger_convs, dict):
        items = [(str(k), v) for k, v in ledger_convs.items() if isinstance(v, dict)]
    elif isinstance(ledger_convs, (list, tuple)):
        items = [
            (str(e.get("conversation_id") or e.get("cid") or "").strip(), e)
            for e in ledger_convs
            if isinstance(e, dict)
        ]
    else:
        return

    eff_pid = str(target_pid or "").strip()
    for cid, entry in items:
        if not cid or cid in live_cids:
            continue
        if eff_pid and str(entry.get("project_id") or "").strip() != eff_pid:
            continue
        root_cid = _resolve_root_cid(cid, combined_map)
        if cid not in auto_cids and root_cid not in auto_cids:
            continue
        bdm = entry.get("by_date_model")
        if not isinstance(bdm, dict):
            continue
        for ds, dmap in bdm.items():
            if not isinstance(ds, str) or not isinstance(dmap, dict):
                continue
            slot_w = extract_session_day_weights(entry, ds)
            for mv in dmap.values():
                if not isinstance(mv, dict):
                    continue
                st = _safe_nonneg_int(mv.get("steps"))
                tk = _safe_nonneg_int(mv.get("tokens"))
                if st <= 0 and tk <= 0:
                    continue
                for sl_k, s_st, s_tk, _, _ in distribute_day_to_6h_slots(
                    ds, st, tk, 0, 0, slot_weights=slot_w, today_iso=today_iso, now_hour=now_hour,
                ):
                    if s_st > 0:
                        auto_steps[sl_k] = auto_steps.get(sl_k, 0) + s_st
                    if s_tk > 0:
                        auto_toks[sl_k] = auto_toks.get(sl_k, 0) + s_tk


def _clamp_slot_map(auto_map: dict[str, int], tot_map: dict[str, int] | None) -> dict[str, int]:
    """Clamp automated slot values strictly to [0, max(0, tot_map.get(k, 0))] without mutating input."""
    if tot_map is None:
        return {k: v for k, v in auto_map.items() if v > 0}
    out: dict[str, int] = {}
    for k, val in auto_map.items():
        cap = _safe_nonneg_int(tot_map.get(k))
        clamped = min(max(0, val), cap)
        if clamped > 0:
            out[k] = clamped
    return out


def collect_auto_s1_maps(
    conv_cache: dict[str, Any],
    s1_tot_steps: dict[str, int] | None,
    s1_tot_toks: dict[str, int] | None,
    *,
    bg_dir: Path | str | None = None,
    api_budget_path: Path | str | None = None,
    ledger_convs: list[dict[str, Any]] | None = None,
    today_d: Any = None,
    tz: Any = None,
    target_pid: str | None = None,
) -> tuple[dict[str, int], dict[str, int]]:
    """Build clamped (s1_auto_steps, s1_auto_toks) keyed by 'YYYY-MM-DDTHH'."""
    auto_cids = load_auto_cids(bg_dir)
    eff_tz = _resolve_tz(tz, default_local=False)
    today_iso, now_hour = _resolve_today_and_hour(today_d, eff_tz)
    live_map: dict[str, dict[str, Any]] = {
        str(k): v for k, v in (conv_cache or {}).items() if isinstance(v, dict)
    }
    combined_map: dict[str, dict[str, Any]] = {}
    if isinstance(ledger_convs, dict):
        for k, v in ledger_convs.items():
            if isinstance(v, dict):
                combined_map[str(k)] = v
    elif isinstance(ledger_convs, (list, tuple)):
        for e in ledger_convs:
            if isinstance(e, dict) and (lcid := str(e.get("conversation_id") or e.get("cid") or "").strip()):
                combined_map[lcid] = e
    combined_map.update(live_map)

    auto_steps: dict[str, int] = {}
    auto_toks: dict[str, int] = {}
    for cid, cdata in live_map.items():
        root_cid = _resolve_root_cid(cid, combined_map)
        if cid not in auto_cids and root_cid not in auto_cids:
            continue
        st_src = cdata.get("slot_1h_steps") or cdata.get("slot_steps") or {}
        if isinstance(st_src, dict):
            for sl_k, raw_v in st_src.items():
                if (ck := _norm_slot_key(sl_k)) and (val := _safe_nonneg_int(raw_v)) > 0:
                    auto_steps[ck] = auto_steps.get(ck, 0) + val
        tk_src = cdata.get("slot_1h_tokens") if isinstance(cdata.get("slot_1h_tokens"), dict) else cdata.get("slot_1h_toks")
        if isinstance(tk_src, dict):
            for sl_k, raw_v in tk_src.items():
                if (ck := _norm_slot_key(sl_k)) and (val := _safe_nonneg_int(raw_v)) > 0:
                    auto_toks[ck] = auto_toks.get(ck, 0) + val

    bud_path: Path | None = None
    if api_budget_path is not None:
        bud_path = Path(api_budget_path).expanduser()
    elif bg_dir:
        try:
            bg_root = Path(bg_dir).expanduser().resolve()
            cand = bg_root / "gemini_api_budget.json"
            if cand.resolve().is_relative_to(bg_root):
                bud_path = cand
        except OSError:
            bud_path = None
    _fold_api_budget_entries(auto_toks, bud_path, eff_tz, target_pid=target_pid)
    _fold_archived_ledger_convs(
        auto_steps, auto_toks, ledger_convs, set(live_map.keys()), combined_map, auto_cids, today_iso, now_hour,
        target_pid=target_pid,
    )
    return _clamp_slot_map(auto_steps, s1_tot_steps), _clamp_slot_map(auto_toks, s1_tot_toks)


def resolve_next_5h_reset(
    quota_info: dict[str, Any] | None,
    *,
    now_epoch: float | None = None,
    display_tz: Any = None,
) -> dict[str, Any] | None:
    """Resolve the active upcoming 5h pool reset window in display_tz, or None if unavailable."""
    if not isinstance(quota_info, dict):
        return None
    pools = quota_info.get("pools")
    if not isinstance(pools, dict):
        return None
    if now_epoch is not None:
        if isinstance(now_epoch, bool):
            return None
        try:
            now_ep = float(now_epoch)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(now_ep):
            return None
    else:
        now_ep = datetime.now(timezone.utc).timestamp()

    eff_tz = _resolve_tz(display_tz, default_local=True)
    candidates: list[tuple[str, float, str, bool]] = []
    for pool_name in ("google", "claude"):
        pool_obj = pools.get(pool_name)
        if not isinstance(pool_obj, dict):
            continue
        b5 = pool_obj.get("bucket_5h")
        if not isinstance(b5, dict) or b5.get("standby") is True:
            continue
        has_act = b5.get("has_active_reset")
        if has_act is False or (has_act is not None and has_act is not True):
            continue
        ep = _parse_epoch_generic(b5.get("reset_epoch"))
        if ep is None:
            ep = _parse_epoch_generic(b5.get("reset_time"))
        if ep is None or ep <= now_ep:
            continue
        iso_utc = datetime.fromtimestamp(ep, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        candidates.append((pool_name, ep, iso_utc, has_act is True))

    if not candidates:
        return None
    google_active = [c for c in candidates if c[0] == "google" and c[3]]
    chosen = google_active[0] if google_active else min(candidates, key=lambda c: c[1])
    pool_name, epoch, iso_utc_str, _ = chosen
    local_dt = datetime.fromtimestamp(epoch, tz=eff_tz)
    now_local = datetime.fromtimestamp(now_ep, tz=eff_tz)
    return {
        "pool": pool_name,
        "reset_time": iso_utc_str,
        "reset_epoch": round(float(epoch), 3),
        "reset_hour": local_dt.hour,
        "reset_minute": local_dt.minute,
        "hour_float": round(local_dt.hour + local_dt.minute / 60.0, 2),
        "daypart_id": _daypart_for_hour(local_dt.hour),
        "remaining_seconds": max(0, int(round(epoch - now_ep))),
        "is_ahead_today": local_dt.date() == now_local.date(),
    }


def build_hourly_horizons_safe(
    *, agg: dict[str, Any], tbl: dict[str, Any], quota_info: dict[str, Any],
    conv_cache: dict[str, Any], ledger: dict[str, Any] | None, bg_dir: Path | None,
    start_d: date, end_d: date, today: date, now_loc: datetime,
    trailing_live_steps: dict[str, int] | None, trailing_live_toks: dict[str, int] | None,
    eff_interp_6h: Any, is_live_window: bool | None,
    model_labels: dict[str, str] | None = None, display_tz: Any = None, target_pid: str | None = None,
) -> dict[str, Any]:
    """Compute hourly horizons with fail-closed automated execution and 5h reset overlays."""
    eff_bg_opt = Path(bg_dir) if bg_dir else None
    ledger_convs = ledger.get("conversations") if isinstance(ledger, dict) and isinstance(ledger.get("conversations"), dict) else None
    tz = getattr(now_loc, "tzinfo", None) or display_tz or _resolve_tz()
    if model_labels is None:
        from agy_nexus.stats_series import MODEL_SHORT_LABELS
        model_labels = MODEL_SHORT_LABELS
    try:
        s1_auto_steps, s1_auto_toks = collect_auto_s1_maps(
            conv_cache, agg["s1_tot_steps"], agg["s1_tot_toks"],
            bg_dir=eff_bg_opt, ledger_convs=ledger_convs, today_d=today, tz=tz, target_pid=target_pid,
        )
    except Exception:
        s1_auto_steps, s1_auto_toks = {}, {}
    try:
        now_ep = now_loc.timestamp() if hasattr(now_loc, "timestamp") else None
        next_5h_reset = resolve_next_5h_reset(quota_info, now_epoch=now_ep, display_tz=tz) if isinstance(quota_info, dict) else None
    except Exception:
        next_5h_reset = None
    return compute_hourly_horizons(
        agg["s1_tot_steps"], agg["s1_tot_toks"], start_d, end_d, today, now_loc.hour,
        s1_mod_steps=agg.get("s1_mod_steps"), s1_mod_toks=agg.get("s1_mod_toks"),
        trailing_live_steps=trailing_live_steps, trailing_live_toks=trailing_live_toks,
        interpolated_6h_keys=eff_interp_6h, model_labels=model_labels,
        active_days_count=tbl["active_days"], is_live_window=is_live_window,
        s1_auto_steps=s1_auto_steps, s1_auto_toks=s1_auto_toks, next_5h_reset=next_5h_reset,
    )
