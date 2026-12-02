#!/usr/bin/env python3
"""agy_nexus.gemini_budget — Gemini API Budget Governor (file-locked rolling spend ledger, WF-11).

Tracks user-capped Google AI Studio API spend across three rolling windows (5h / 7d / 28d) in integer
micro-USD. The loose start gate runs ONLY at kickoff: it takes an exclusive file lock, requires >= $1.00
headroom in every window (limits minus settled spend minus other in-flight holds), and records a temporary
25-cent in-flight hold. Once cleared, the call always runs to completion; `settle_spend` replaces the hold
with actual input/output/thinking/cached token cost using the repository Price Book. Spend is isolated from
Gemini IDE Pool / Partner IDE Pool percentages.
"""
from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Iterator
import uuid

import agy_nexus.config as cfg

MICROS = 1_000_000
WINDOWS: dict[str, int] = {"5h": 5 * 3600, "7d": 7 * 86400, "28d": 28 * 86400}
DEFAULT_LIMITS_MICROS: dict[str, int] = {"5h": 5 * MICROS, "7d": 20 * MICROS, "28d": 70 * MICROS}
MIN_HEADROOM_MICROS = 1 * MICROS
HOLD_MICROS = 250_000
HOLD_TTL_SECONDS = 900
MAX_LIMIT_USD = 100_000.0
MAX_ENTRY_AGE_SECONDS = WINDOWS["28d"] + 86400
LEDGER_NAME = "gemini_api_budget.json"


def _ledger_path() -> Path:
    return Path(cfg.AGY_BG_DIR) / LEDGER_NAME


def is_configured() -> bool:
    """True when GEMINI_API_KEY is present (absent in CI and public stdio containers)."""
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def _empty_ledger() -> dict[str, Any]:
    return {"version": 1, "limits_micros": dict(DEFAULT_LIMITS_MICROS), "entries": [], "holds": []}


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
    return base


def _write_atomic_600(path: Path, data: dict[str, Any]) -> None:
    if path.is_symlink():
        raise OSError(errno.ELOOP, f"Refusing to write symlinked budget ledger: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=".budget_", suffix=".tmp", dir=str(path.parent))
    closed = False
    try:
        os.fchmod(fd, 0o600)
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
def _locked_ledger(path: Path | None = None) -> Iterator[tuple[dict[str, Any], Path]]:
    """Exclusive flock around read-modify-write; caller mutates the dict, which is persisted on exit."""
    p = path or _ledger_path()
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = p.with_suffix(".lock")
    if p.is_symlink() or lock_path.is_symlink():
        raise OSError(errno.ELOOP, f"Refusing to access symlinked budget store file: {p.name}")
    fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+", encoding="utf-8") as lock_fh:
        with contextlib.suppress(OSError):
            os.chmod(lock_path, 0o600)
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            if p.is_symlink():
                raise OSError(errno.ELOOP, f"Refusing to access symlinked budget store file: {p.name}")
            ledger = _read_unlocked(p)
            now = time.time()
            ledger["entries"] = [e for e in ledger["entries"] if now - float(e.get("ts") or 0) <= MAX_ENTRY_AGE_SECONDS]
            ledger["holds"] = [h for h in ledger["holds"] if now - float(h.get("ts") or 0) <= HOLD_TTL_SECONDS]
            yield ledger, p
            _write_atomic_600(p, ledger)
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _window_spend(ledger: dict[str, Any], now: float, *, exclude_hold: str = "") -> dict[str, int]:
    out: dict[str, int] = {}
    holds = sum(int(h.get("micros") or 0) for h in ledger["holds"] if h.get("id") != exclude_hold)
    for name, secs in WINDOWS.items():
        settled = sum(int(e.get("micros") or 0) for e in ledger["entries"] if now - float(e.get("ts") or 0) <= secs)
        out[name] = settled + holds
    return out


def _spend_series(ledger: dict[str, Any], now: float, secs: int, lim_micros: int) -> list[dict[str, float]]:
    """Return monotonic [{elapsed_pct, remaining_usd}] burndown across [now - secs, now]."""
    win_secs = max(1, secs)
    start = now - win_secs
    entries = sorted(
        (
            (ts_ep, max(0, int(e.get("micros") or 0)))
            for e in (ledger.get("entries") or [])
            if start <= (ts_ep := float(e.get("ts") or 0)) <= now
        ),
        key=lambda t: t[0],
    )
    holds = sum(max(0, int(h.get("micros") or 0)) for h in (ledger.get("holds") or []))
    pts: list[dict[str, float]] = [{"elapsed_pct": 0.0, "remaining_usd": round(max(0, lim_micros) / MICROS, 4)}]

    def push(pct: float, rem_usd: float) -> None:
        clamped = min(pts[-1]["remaining_usd"], rem_usd)
        if pts[-1]["elapsed_pct"] == pct:
            pts[-1]["remaining_usd"] = clamped
        else:
            pts.append({"elapsed_pct": pct, "remaining_usd": clamped})

    cum_micros = 0
    for ep, m in entries:
        cum_micros += m
        pct = round(max(0.0, min(100.0, ((ep - start) / win_secs) * 100.0)), 2)
        push(pct, round(max(0, lim_micros - cum_micros) / MICROS, 4))

    push(100.0, round(max(0, lim_micros - (cum_micros + holds)) / MICROS, 4))
    return pts


def _summarize(ledger: dict[str, Any], now: float) -> dict[str, Any]:
    spent = _window_spend(ledger, now)
    windows: dict[str, Any] = {}
    for name, secs in WINDOWS.items():
        lim = int(ledger["limits_micros"][name])
        headroom = lim - spent[name]
        windows[name] = {
            "limit_usd": round(lim / MICROS, 2), "spent_usd": round(spent[name] / MICROS, 2),
            "headroom_usd": round(headroom / MICROS, 2), "headroom_ok": headroom >= MIN_HEADROOM_MICROS,
        }
        if name in ("5h", "7d"):
            windows[name]["series"] = _spend_series(ledger, now, secs, lim)
    return windows


def get_budget_status() -> dict[str, Any]:
    """Return a read-only Gemini API Budget snapshot (never raises; `Not Configured` without GEMINI_API_KEY)."""
    configured = is_configured()
    try:
        with _locked_ledger() as (ledger, _p):
            windows = _summarize(ledger, time.time())
    except OSError:
        windows = _summarize(_empty_ledger(), time.time())
    all_ok = all(w["headroom_ok"] for w in windows.values())
    return {
        "ok": True, "label": "Gemini API Budget",
        "state": "Not Configured" if not configured else ("OK" if all_ok else "LOW HEADROOM"),
        "configured": configured, "min_headroom_usd": MIN_HEADROOM_MICROS / MICROS, "windows": windows,
    }


def api_budget_ok() -> bool:
    """True only when configured and >= $1 headroom remains in every window (used for Run Advisor chips)."""
    st = get_budget_status()
    return bool(st["configured"]) and all(w["headroom_ok"] for w in st["windows"].values())


def set_limits(updates: dict[str, Any]) -> dict[str, Any]:
    """Update window limits from USD values (keys 5h/7d/28d). Raises ValueError on invalid input."""
    parsed: dict[str, int] = {}
    for k, v in (updates or {}).items():
        if k not in WINDOWS:
            raise ValueError(f"Unknown budget window: {k!r}")
        if isinstance(v, bool) or not isinstance(v, (int, float, str)):
            raise ValueError(f"Limit for {k} must be a number of dollars.")
        try:
            usd = float(v)
        except ValueError as exc:
            raise ValueError(f"Limit for {k} must be a number of dollars.") from exc
        if not (usd == usd) or usd <= 0 or usd > MAX_LIMIT_USD:
            raise ValueError(f"Limit for {k} must be between $0.01 and ${MAX_LIMIT_USD:,.0f}.")
        parsed[k] = int(round(usd * MICROS))
    if not parsed:
        raise ValueError("No limits supplied.")
    with _locked_ledger() as (ledger, _p):
        ledger["limits_micros"].update(parsed)
    return get_budget_status()


def acquire_start_gate() -> dict[str, Any]:
    """Kickoff-only loose gate: lock, require >= $1 headroom in all windows, record a 25-cent hold."""
    if not is_configured():
        return {"ok": False, "status": "UNCONFIGURED"}
    low: list[str] = []
    windows: dict[str, Any] = {}
    with _locked_ledger() as (ledger, _p):
        now = time.time()
        windows = _summarize(ledger, now)
        low = [n for n, w in windows.items() if not w["headroom_ok"]]
        if not low:
            hold_id = uuid.uuid4().hex[:12]
            ledger["holds"].append({"id": hold_id, "ts": now, "micros": HOLD_MICROS})
            return {"ok": True, "status": "CLEARED", "hold_id": hold_id}
    from agy_nexus.error_telemetry import record_error_event
    record_error_event("gemini_api_budget", "auth_budget_offline", detail=f"BUDGET_LOW: {','.join(low)}", status_code="BUDGET_LOW", bg_dir=_ledger_path().parent)
    return {"ok": False, "status": "BUDGET_LOW", "low_windows": low, "windows": windows}


def release_hold(hold_id: str) -> None:
    """Drop an in-flight hold without recording spend (request failed before billing)."""
    with _locked_ledger() as (ledger, _p):
        ledger["holds"] = [h for h in ledger["holds"] if h.get("id") != hold_id]


def settle_spend(hold_id: str, *, model_key: str, usage: dict[str, int], kind: str = "api_code_review") -> int:
    """Replace the hold with actual spend priced from the Price Book; returns settled micro-USD."""
    from agy_nexus.model_pricing import compute_step_cost_micros

    prompt = max(0, int(usage.get("prompt_tokens") or 0))
    cached = min(prompt, max(0, int(usage.get("cached_tokens") or 0)))
    out_tok = max(0, int(usage.get("output_tokens") or 0)) + max(0, int(usage.get("thinking_tokens") or 0))
    micros = compute_step_cost_micros(model_key, time.strftime("%Y-%m-%d"), prompt - cached, cached, out_tok)
    with _locked_ledger() as (ledger, _p):
        ledger["holds"] = [h for h in ledger["holds"] if h.get("id") != hold_id]
        ledger["entries"].append({
            "ts": time.time(), "micros": int(micros), "model": model_key, "kind": kind,
            "in": prompt - cached, "cached": cached, "out": out_tok,
        })
    return int(micros)
