#!/usr/bin/env python3
"""agy_nexus.gemini_budget — Gemini API Budget Governor (file-locked rolling spend ledger, WF-11).

Tracks user-capped Google AI Studio API spend across two windows (5h / 7d) in integer micro-USD,
syncing each window's start clock to the active Google Pool reset clock when live quota data is
available and falling back to rolling trailing windows otherwise. The loose start gate runs ONLY
at kickoff: it takes an exclusive file lock, requires >= $1.00 headroom in every window (limits minus
settled spend minus other in-flight holds), and records a temporary 25-cent in-flight hold. Once
cleared, the call always runs to completion; `settle_spend` replaces the hold with actual token cost
using the repository Price Book. Spend is isolated from Gemini IDE Pool / Partner IDE Pool percentages.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import errno
from agy_nexus.file_lock import LOCK_EX, LOCK_UN, flock, safe_fchmod_600
import json
import math
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Iterator
import uuid

import agy_nexus.config as cfg
from agy_nexus import gemini_spend_latch as gsl
from agy_nexus.gemini_key import is_gemini_key_configured

MICROS = 1_000_000
WINDOWS: dict[str, int] = {"5h": 5 * 3600, "7d": 7 * 86400}
DEFAULT_LIMITS_MICROS: dict[str, int] = {"5h": 5 * MICROS, "7d": 20 * MICROS}
_GOOGLE_BUCKET_KEYS: dict[str, str] = {"5h": "bucket_5h", "7d": "bucket_weekly"}
MIN_HEADROOM_MICROS = 1 * MICROS
HOLD_MICROS = 250_000
HOLD_TTL_SECONDS = 900
MAX_LIMIT_USD = 100_000.0
HISTORY_RETENTION_DAYS = 400
MAX_ENTRY_AGE_SECONDS = HISTORY_RETENTION_DAYS * 86400 + 86400
MAX_RETAINED_ENTRIES = 25_000
LEDGER_NAME = "gemini_api_budget.json"


def _ledger_path() -> Path:
    return Path(cfg.AGY_BG_DIR) / LEDGER_NAME


def is_configured() -> bool:
    """True when GEMINI_API_KEY is present in env or secrets.env (absent in CI and public stdio containers)."""
    return is_gemini_key_configured()


def _iso_utc(epoch: float) -> str:
    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_utc_epoch(raw: Any) -> float | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def _entry_ts(rec: dict[str, Any]) -> float:
    raw = rec.get("ts")
    if isinstance(raw, bool) or raw is None:
        return 0.0
    try:
        val = float(raw)
        return val if math.isfinite(val) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _empty_ledger() -> dict[str, Any]:
    return {"version": 1, "limits_micros": dict(DEFAULT_LIMITS_MICROS), "entries": [], "holds": [], "spend_cap_latch": None}


def _read_unlocked(path: Path) -> dict[str, Any]:
    if path.is_symlink():
        return _empty_ledger()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _empty_ledger()
    if not isinstance(data, dict):
        return _empty_ledger()
    base = _empty_ledger()
    lim = data.get("limits_micros")
    if isinstance(lim, dict):
        for k in WINDOWS:
            v = lim.get(k)
            if isinstance(v, int) and not isinstance(v, bool) and v > 0:
                base["limits_micros"][k] = v
    for key in ("entries", "holds"):
        raw = data.get(key)
        if isinstance(raw, list):
            base[key] = [x for x in raw if isinstance(x, dict)]
    if isinstance(data.get("spend_cap_latch"), dict):
        base["spend_cap_latch"] = dict(data["spend_cap_latch"])
    return base


def _prune_ledger_records(ledger: dict[str, Any], now: float) -> None:
    kept = [e for e in ledger["entries"] if now - _entry_ts(e) <= MAX_ENTRY_AGE_SECONDS]
    if len(kept) > MAX_RETAINED_ENTRIES:
        kept.sort(key=_entry_ts)
        kept = kept[-MAX_RETAINED_ENTRIES:]
    ledger["entries"] = kept
    ledger["holds"] = [h for h in ledger["holds"] if now - _entry_ts(h) <= HOLD_TTL_SECONDS]
    if ledger.get("spend_cap_latch") is not None:
        gsl.active_spend_cap_latch(ledger, now)


def _read_pruned_ledger(path: Path | None = None, *, now: float | None = None) -> dict[str, Any]:
    p = path or _ledger_path()
    eff_now = float(now) if now is not None else time.time()
    ledger = _read_unlocked(p)
    _prune_ledger_records(ledger, eff_now)
    return ledger


def _write_atomic_600(path: Path, data: dict[str, Any]) -> None:
    if path.is_symlink():
        raise OSError(errno.ELOOP, f"Refusing to write symlinked budget ledger: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=".budget_", suffix=".tmp", dir=str(path.parent))
    closed = False
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            closed = True
            json.dump(data, fh, separators=(",", ":"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if not closed:
            with contextlib.suppress(OSError):
                os.close(fd)
        with contextlib.suppress(OSError):
            os.unlink(tmp)


@contextlib.contextmanager
def _acquire_lock_file(lock_path: Path) -> Iterator[None]:
    fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+", encoding="utf-8") as lock_fh:
        with contextlib.suppress(OSError):
            os.chmod(lock_path, 0o600)
        flock(lock_fh.fileno(), LOCK_EX)
        try:
            yield
        finally:
            flock(lock_fh.fileno(), LOCK_UN)


@contextlib.contextmanager
def _locked_ledger(
    bg_dir: str | Path | None = None, *, path: Path | None = None, now: float | None = None,
) -> Iterator[tuple[dict[str, Any], Path]]:
    """Exclusive flock around read-modify-write; caller mutates the dict, which is persisted on exit."""
    raw_p = Path(path if path is not None else bg_dir).expanduser() if (path is not None or bg_dir is not None) else _ledger_path()
    p = raw_p if (path is not None or bg_dir is None or raw_p.suffix == ".json") else (raw_p / LEDGER_NAME)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = p.with_suffix(".lock")
    if p.is_symlink() or lock_path.is_symlink():
        raise OSError(errno.ELOOP, f"Refusing to access symlinked budget store file: {p.name}")
    with _acquire_lock_file(lock_path):
        if p.is_symlink():
            raise OSError(errno.ELOOP, f"Refusing to access symlinked budget store file: {p.name}")
        ledger = _read_unlocked(p)
        _prune_ledger_records(ledger, float(now) if now is not None else time.time())
        yield ledger, p
        _write_atomic_600(p, ledger)


def _load_google_pool(quota_info: dict[str, Any] | None, *, bg_dir: Path, now: float) -> dict[str, Any]:
    """Resolve Google Pool dict from explicit quota_info or a valid live_quota_snapshot.json in bg_dir."""
    source: dict[str, Any] = {}
    if quota_info is None:
        snap_path = bg_dir / "live_quota_snapshot.json"
        with contextlib.suppress(Exception):
            if snap_path.is_file() and not snap_path.is_symlink():
                from agy_nexus.ls_quota_probe import read_quota_snapshot
                snap = read_quota_snapshot(bg_dir, now_epoch=now)
                if isinstance(snap, dict) and snap.get("state") == "LIVE" and snap.get("is_fresh"):
                    source = snap
    elif isinstance(quota_info, dict):
        lq = quota_info.get("live_quota")
        if quota_info.get("is_fresh") is False or (
            isinstance(lq, dict) and (lq.get("is_fresh") is False or (lq.get("is_fresh") is None and lq.get("ls_alive") is False))
        ):
            return {}
        source = quota_info
    pools = source.get("pools")
    if isinstance(pools, dict):
        gp = pools.get("google")
        return gp if isinstance(gp, dict) else {}
    return source if ("bucket_5h" in source or "bucket_weekly" in source) else {}


def _resolve_window_clock(bucket: Any, now: float, secs: int) -> dict[str, Any]:
    """Resolve active Google Pool reset clock for one window, falling back to rolling [now - secs, now]."""
    win_secs = max(1, secs)
    fallback = {
        "clock_mode": "rolling_fallback", "window_start_epoch": round(now - win_secs, 3),
        "elapsed_pct": 100.0, "reset_epoch": None, "reset_time": None,
    }
    if not isinstance(bucket, dict) or bucket.get("has_active_reset") is not True or bool(bucket.get("standby")):
        return fallback
    rt_raw, rt_ep = bucket.get("reset_epoch"), None
    if not isinstance(rt_raw, bool) and isinstance(rt_raw, (int, float)) and math.isfinite(float(rt_raw)):
        rt_ep = float(rt_raw)
    elif isinstance(bucket.get("reset_time"), str):
        rt_ep = _parse_utc_epoch(bucket.get("reset_time"))
    if rt_ep is None or not (now < rt_ep <= now + win_secs + 120.0):
        return fallback
    win_start = max(now - win_secs, rt_ep - win_secs)
    elapsed_pct = round(max(0.0, min(100.0, ((now - win_start) / win_secs) * 100.0)), 2)
    return {
        "clock_mode": "synced_google", "window_start_epoch": round(win_start, 3),
        "elapsed_pct": elapsed_pct, "reset_epoch": round(rt_ep, 3), "reset_time": _iso_utc(rt_ep),
    }


def _resolve_google_clocks(quota_info: dict[str, Any] | None, *, bg_dir: Path, now: float) -> dict[str, dict[str, Any]]:
    google_pool = _load_google_pool(quota_info, bg_dir=bg_dir, now=now)
    clocks: dict[str, dict[str, Any]] = {}
    for name, secs in WINDOWS.items():
        bkt = google_pool.get(_GOOGLE_BUCKET_KEYS[name])
        if bkt is None and name == "7d":
            bkt = google_pool.get("bucket_7d")
        clocks[name] = _resolve_window_clock(bkt, now, secs)
    return clocks


def _window_spend(
    ledger: dict[str, Any], now: float, *, exclude_hold: str = "", window_starts: dict[str, float] | None = None,
) -> dict[str, int]:
    holds = sum(int(h.get("micros") or 0) for h in ledger["holds"] if h.get("id") != exclude_hold)
    return {
        name: holds + sum(
            int(e.get("micros") or 0) for e in ledger["entries"]
            if (window_starts[name] if (window_starts and name in window_starts) else (now - secs)) <= _entry_ts(e) <= now
        )
        for name, secs in WINDOWS.items()
    }


def _spend_series(
    ledger: dict[str, Any], now: float, secs: int, lim_micros: int, *, window_start: float | None = None,
) -> list[dict[str, float]]:
    """Return monotonic [{elapsed_pct, remaining_usd}] burndown across [window_start, now]."""
    win_secs = max(1, secs)
    start = float(window_start) if window_start is not None else (now - win_secs)
    end_pct = 100.0 if window_start is None else round(max(0.0, min(100.0, ((now - start) / win_secs) * 100.0)), 2)
    entries = sorted(
        ((ts_ep, max(0, int(e.get("micros") or 0))) for e in (ledger.get("entries") or []) if start <= (ts_ep := _entry_ts(e)) <= now),
        key=lambda t: t[0],
    )
    holds = sum(max(0, int(h.get("micros") or 0)) for h in (ledger.get("holds") or []))
    pts: list[dict[str, float]] = [{"elapsed_pct": 0.0, "remaining_usd": round(max(0, lim_micros) / MICROS, 4)}]

    def push(pct: float, rem_usd: float) -> None:
        prev_rem = pts[-1]["remaining_usd"]
        clamped = min(prev_rem, rem_usd)
        if clamped < prev_rem:
            if pct > pts[-1]["elapsed_pct"]:
                pts.extend(({"elapsed_pct": pct, "remaining_usd": prev_rem}, {"elapsed_pct": pct, "remaining_usd": clamped}))
            elif len(pts) >= 2 and pts[-2]["elapsed_pct"] == pct:
                pts[-1]["remaining_usd"] = clamped
            else:
                pts.append({"elapsed_pct": pct, "remaining_usd": clamped})
        elif pct > pts[-1]["elapsed_pct"]:
            pts.append({"elapsed_pct": pct, "remaining_usd": clamped})

    cum_micros = 0
    for ep, m in entries:
        cum_micros += m
        push(round(max(0.0, min(100.0, ((ep - start) / win_secs) * 100.0)), 2), round(max(0, lim_micros - cum_micros) / MICROS, 4))
    push(end_pct, round(max(0, lim_micros - (cum_micros + holds)) / MICROS, 4))
    return pts


def _summarize(ledger: dict[str, Any], now: float, *, clocks: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    eff_clocks = clocks or {name: _resolve_window_clock(None, now, secs) for name, secs in WINDOWS.items()}
    win_starts = {
        name: float(eff_clocks[name]["window_start_epoch"]) if eff_clocks[name]["clock_mode"] == "synced_google" else (now - secs)
        for name, secs in WINDOWS.items()
    }
    spent = _window_spend(ledger, now, window_starts=win_starts)
    windows: dict[str, Any] = {}
    for name, secs in WINDOWS.items():
        lim, clk = int(ledger["limits_micros"][name]), eff_clocks[name]
        headroom = lim - spent[name]
        ws_arg = clk["window_start_epoch"] if clk["clock_mode"] == "synced_google" else None
        windows[name] = {
            "limit_usd": round(lim / MICROS, 2), "spent_usd": round(spent[name] / MICROS, 2),
            "headroom_usd": round(headroom / MICROS, 2), "headroom_ok": headroom >= MIN_HEADROOM_MICROS,
            "clock_mode": clk["clock_mode"], "elapsed_pct": clk["elapsed_pct"], "reset_epoch": clk["reset_epoch"],
            "reset_time": clk["reset_time"], "window_start_epoch": clk["window_start_epoch"],
            "series": _spend_series(ledger, now, secs, lim, window_start=ws_arg),
        }
    return windows


def get_ledger_entries_and_limits(*, bg_dir: str | Path | None = None, now_ts: float | None = None) -> dict[str, Any]:
    """Return pruned read-only {entries, holds, limits_micros} sorted oldest-to-newest for pacer analytics."""
    p = (Path(bg_dir).expanduser() / LEDGER_NAME) if bg_dir is not None else _ledger_path()
    try:
        ledger = _read_pruned_ledger(p, now=now_ts)
    except OSError:
        ledger = _empty_ledger()
    return {"entries": [dict(e) for e in sorted(ledger["entries"], key=_entry_ts)], "holds": [dict(h) for h in ledger["holds"]], "limits_micros": dict(ledger["limits_micros"])}


def record_spend_cap_latch(
    *, reason: str = "", model_key: str = "", kind: str = "", source: str = "",
    code: Any = 429, bg_dir: str | Path | None = None, now_ts: float | None = None, api_key: str = "",
) -> dict[str, Any]:
    """Persist an active monthly spend-cap latch and record an auth_budget_offline telemetry event."""
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else _ledger_path().parent
    eff_now = float(now_ts) if now_ts is not None else time.time()
    clean_reason = gsl.redact_error_detail(reason, api_key=api_key)
    with _locked_ledger(bg_dir=eff_bg, now=eff_now) as (ledger, _p):
        latch = gsl.set_spend_cap_latch(ledger, eff_now, detail=clean_reason, source=source, model_key=model_key, kind=kind, code=code, api_key=api_key)
    from agy_nexus.error_telemetry import record_error_event
    record_error_event(source or "gemini_api_budget", "auth_budget_offline", model_key=model_key, detail=latch.get("reason") or "SPEND_CAP_REACHED", status_code=str(code or "429"), bg_dir=eff_bg, ts=eff_now)
    return latch


def handle_api_http_error(
    exc: BaseException, *, source: str = "", model_key: str = "", kind: str = "",
    bg_dir: str | Path | None = None, now_ts: float | None = None, api_key: str = "",
) -> tuple[str, str, bool]:
    """Inspect an API HTTP error; latch the monthly spend cap when HTTP 429 indicates spend exhaustion."""
    code, detail = gsl.extract_http_error_detail(exc, api_key=api_key)
    if gsl.is_spend_cap_429(code, detail):
        record_spend_cap_latch(reason=detail, model_key=model_key, kind=kind, source=source, code=code or 429, bg_dir=bg_dir, now_ts=now_ts, api_key=api_key)
        return code, detail, True
    return code, detail, False


def get_budget_status(now_ts: float | None = None, *, quota_info: dict[str, Any] | None = None, bg_dir: str | Path | None = None, persist_expired: bool = True) -> dict[str, Any]:
    """Return a read-only Gemini API Budget snapshot (never raises; `Not Configured` without GEMINI_API_KEY)."""
    configured = is_configured()
    now = float(now_ts) if now_ts is not None else time.time()
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else _ledger_path().parent
    clocks = _resolve_google_clocks(quota_info, bg_dir=eff_bg, now=now)
    ledger_file = eff_bg / LEDGER_NAME
    lock_file = ledger_file.with_suffix(".lock")
    try:
        ledger = _read_unlocked(ledger_file)
        had_latch = ledger.get("spend_cap_latch") is not None
        _prune_ledger_records(ledger, now)
    except OSError:
        had_latch, ledger = False, _empty_ledger()
    latch = gsl.active_spend_cap_latch(ledger, now)
    if persist_expired and had_latch and latch is None and ledger_file.is_file() and not ledger_file.is_symlink() and not lock_file.is_symlink():
        with contextlib.suppress(OSError), _acquire_lock_file(lock_file):
            if ledger_file.is_file() and not ledger_file.is_symlink() and not lock_file.is_symlink():
                locked = _read_unlocked(ledger_file)
                raw_had = locked.get("spend_cap_latch") is not None
                _prune_ledger_records(locked, now)
                latch, ledger = gsl.active_spend_cap_latch(locked, now), locked
                if raw_had and latch is None:
                    _write_atomic_600(ledger_file, locked)
    windows = _summarize(ledger, now, clocks=clocks)
    latched = bool(configured and latch is not None)
    if latched:
        for w in windows.values():
            w.update({"headroom_ok": False, "cap_reached": True, "headroom_pct": 0.0})
    all_ok = all(w["headroom_ok"] for w in windows.values())
    out: dict[str, Any] = {
        "ok": True, "label": "Gemini API Budget", "configured": configured,
        "state": "Not Configured" if not configured else ("Cap Reached" if latched else ("OK" if all_ok else "LOW HEADROOM")),
        "min_headroom_usd": MIN_HEADROOM_MICROS / MICROS, "spend_cap_reached": latched,
        "api_budget_ok": bool(configured and not latched and all_ok), "windows": windows,
    }
    if latched and latch is not None:
        out["spend_cap_latch"] = latch
        raw_rst, raw_mtd = latch.get("reset_epoch"), latch.get("pst_month_spend_usd")
        rst_ok = isinstance(raw_rst, (int, float)) and not isinstance(raw_rst, bool) and math.isfinite(float(raw_rst))
        rst_ep = ep if (ep := _parse_utc_epoch(latch.get("reset_time"))) is not None else (float(raw_rst) if rst_ok else None)
        rst_dt: datetime | None = None
        if rst_ep is not None:
            with contextlib.suppress(ValueError, OverflowError, OSError):
                rst_dt = datetime.fromtimestamp(rst_ep, tz=gsl.PST)
        out["cap_reset_label"] = f"Monthly Cap \u00b7 resets {rst_dt.strftime('%b')} {rst_dt.day}" if rst_dt else "Monthly Cap"
        mtd_ok = isinstance(raw_mtd, (int, float)) and not isinstance(raw_mtd, bool) and math.isfinite(float(raw_mtd))
        out["pst_month_spend_usd"] = round(float(raw_mtd) if mtd_ok else (gsl.compute_pst_month_spend_micros(ledger, now) / MICROS), 4)
    return out


def api_budget_ok(quota_info: dict[str, Any] | None = None, *, bg_dir: str | Path | None = None) -> bool:
    """True only when configured and >= $1 headroom remains in every window (used for Run Advisor chips)."""
    st = get_budget_status(quota_info=quota_info, bg_dir=bg_dir)
    return bool(st["configured"]) and not st.get("spend_cap_reached") and all(w["headroom_ok"] for w in st["windows"].values())


def set_limits(
    updates: dict[str, Any], *, quota_info: dict[str, Any] | None = None, bg_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Update 5h/7d window limits from USD values (silently ignoring legacy 28d). Raises ValueError on invalid input."""
    parsed: dict[str, int] = {}
    for k, v in (updates or {}).items():
        if k == "28d":
            continue
        if k not in WINDOWS:
            raise ValueError(f"Unknown budget window: {k!r}")
        if isinstance(v, bool) or not isinstance(v, (int, float, str)):
            raise ValueError(f"Limit for {k} must be a number of dollars.")
        try:
            usd = float(v)
        except ValueError as exc:
            raise ValueError(f"Limit for {k} must be a number of dollars.") from exc
        if not math.isfinite(usd) or usd <= 0 or usd > MAX_LIMIT_USD:
            raise ValueError(f"Limit for {k} must be between $0.01 and ${MAX_LIMIT_USD:,.0f}.")
        parsed[k] = int(round(usd * MICROS))
    if not parsed:
        raise ValueError("No limits supplied.")
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else _ledger_path().parent
    with _locked_ledger(bg_dir=eff_bg) as (ledger, _p):
        ledger["limits_micros"].update(parsed)
        gsl.clear_spend_cap_latch(ledger)
    return get_budget_status(quota_info=quota_info, bg_dir=eff_bg)


def acquire_start_gate(quota_info: dict[str, Any] | None = None, *, bg_dir: str | Path | None = None) -> dict[str, Any]:
    """Kickoff-only loose gate: lock, require >= $1 headroom in all windows, record a 25-cent hold."""
    if not is_configured():
        return {"ok": False, "status": "UNCONFIGURED"}
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else _ledger_path().parent
    low: list[str] = []
    windows: dict[str, Any] = {}
    latch: dict[str, Any] | None = None
    with _locked_ledger(bg_dir=eff_bg) as (ledger, _p):
        now = time.time()
        clocks = _resolve_google_clocks(quota_info, bg_dir=eff_bg, now=now)
        latch = gsl.active_spend_cap_latch(ledger, now)
        windows = _summarize(ledger, now, clocks=clocks)
        if latch is None:
            low = [n for n, w in windows.items() if not w["headroom_ok"]]
            if not low:
                hold_id = uuid.uuid4().hex[:12]
                ledger["holds"].append({"id": hold_id, "ts": now, "micros": HOLD_MICROS})
                return {"ok": True, "status": "CLEARED", "hold_id": hold_id}
    from agy_nexus.error_telemetry import record_error_event
    if latch is not None:
        record_error_event("gemini_api_budget", "auth_budget_offline", detail=f"SPEND_CAP_REACHED: {latch.get('reason') or 'monthly spend cap reached'}", status_code="SPEND_CAP_REACHED", bg_dir=eff_bg)
        return {
            "ok": False, "status": "BUDGET_LOW", "reason": "SPEND_CAP_REACHED",
            "budget_state": "Cap Reached", "spend_cap_reached": True,
            "low_windows": list(WINDOWS), "windows": windows,
            "spend_cap_latch": latch, "reset_time": latch.get("reset_time", ""),
        }
    record_error_event("gemini_api_budget", "auth_budget_offline", detail=f"BUDGET_LOW: {','.join(low)}", status_code="BUDGET_LOW", bg_dir=eff_bg)
    return {"ok": False, "status": "BUDGET_LOW", "low_windows": low, "windows": windows}


def release_hold(hold_id: str, *, bg_dir: str | Path | None = None) -> None:
    """Drop an in-flight hold without recording spend (request failed before billing)."""
    with _locked_ledger(bg_dir=bg_dir) as (ledger, _p):
        ledger["holds"] = [h for h in ledger["holds"] if h.get("id") != hold_id]


def settle_spend(
    hold_id: str, *, model_key: str, usage: dict[str, int], kind: str = "api_code_review",
    bg_dir: str | Path | None = None, project_id: str = "", workspace: str = "",
) -> int:
    """Replace the hold with actual spend priced from the Price Book; returns settled micro-USD."""
    from agy_nexus.model_pricing import compute_step_cost_micros

    prompt = max(0, int(usage.get("prompt_tokens") or 0))
    cached = min(prompt, max(0, int(usage.get("cached_tokens") or 0)))
    out_tok = max(0, int(usage.get("output_tokens") or 0)) + max(0, int(usage.get("thinking_tokens") or 0))
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else None
    micros = compute_step_cost_micros(model_key, time.strftime("%Y-%m-%d"), prompt - cached, cached, out_tok, bg_dir=eff_bg)
    entry: dict[str, Any] = {"ts": time.time(), "micros": int(micros), "model": model_key, "kind": kind, "in": prompt - cached, "cached": cached, "out": out_tok}
    if pid := str(project_id or "").strip():
        entry["project_id"] = pid
    if ws := str(workspace or "").strip():
        entry["workspace"] = ws
    with _locked_ledger(bg_dir=bg_dir) as (ledger, _p):
        ledger["holds"] = [h for h in ledger["holds"] if h.get("id") != hold_id]
        ledger["entries"].append(entry)
    return int(micros)
