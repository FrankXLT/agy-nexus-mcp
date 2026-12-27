#!/usr/bin/env python3
"""agy_nexus.relay_bus — Thread-safe in-process pub-sub ring buffer and frame_v=1 dispatcher."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import errno
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import tempfile
import threading
import time
from typing import Any, Callable, Iterator

import agy_nexus.config as cfg
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.hygiene import scrub_nxl_tokens

FRAME_VERSION = 1
MAX_NOTICES = 100
TRIGGER_KEYS: tuple[str, ...] = ("lease_approval", "build_status", "relay_mention", "quota_alert", "stream_drop_spike")
DEFAULT_PREFS: dict[str, bool] = {k: True for k in TRIGGER_KEYS}
DEFAULT_COOLDOWNS: dict[str, int] = {"lease_approval": 0, "build_status": 60, "relay_mention": 30, "quota_alert": 900, "stream_drop_spike": 600}

NOTICES_FILENAME, NOTICES_LOCK_FILENAME = "relay_notices.json", "relay_notices.lock"
PREFS_FILENAME, PREFS_LOCK_FILENAME = "notification_prefs.json", "notification_prefs.lock"
_MAX_DEDUPE_KEYS, _DEDUPE_PRUNE_AGE_S = 256, 86400

_SUB_LOCK = threading.Lock()
_SUBSCRIBERS: dict[int, tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = {}


class RelayBusError(RuntimeError):
    """Raised when relay bus persistence files violate symlink or safety invariants."""

    status = 500
    code = "STORE_SYMLINK_REJECTED"


def _resolve_bg_dir(bg_dir: Path | str | None = None) -> Path:
    """Resolve background state directory dynamically from `cfg.AGY_BG_DIR` when omitted."""
    return Path(bg_dir).expanduser() if bg_dir is not None else Path(cfg.AGY_BG_DIR).expanduser()


def _ensure_bg_dir(bg_path: Path) -> Path:
    """Ensure `bg_path` exists with strict 0700 permissions (preserving symlinks untouched)."""
    bg_path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not bg_path.is_symlink():
        with suppress(OSError):
            os.chmod(bg_path, 0o700)
    return bg_path


def _write_mode_600(path: Path, text: str) -> None:
    """Atomically write UTF-8 text via mkstemp, fchmod 0600, fsync, and os.replace."""
    if path.is_symlink():
        raise RelayBusError(f"Refusing to write symlinked store file: {path.name}")
    _ensure_bg_dir(path.parent)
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
            with suppress(OSError):
                os.close(fd)
        with suppress(OSError):
            tmp_path.unlink()
        raise


def _default_notices_doc() -> dict[str, Any]:
    """Return an empty notice ring-buffer document."""
    return {"version": FRAME_VERSION, "seq": 0, "notices": [], "dedupe_ts": {}}


def _default_prefs_doc() -> dict[str, Any]:
    """Return a default notification preferences document."""
    return {"version": FRAME_VERSION, "triggers": dict(DEFAULT_PREFS)}


def _normalize_notices_doc(loaded: Any) -> dict[str, Any] | None:
    """Validate and normalize a loaded `relay_notices.json` payload."""
    if not isinstance(loaded, dict) or not isinstance(loaded.get("notices"), list):
        return None
    notices = [dict(item) for item in loaded["notices"] if isinstance(item, dict)]
    raw_dedupe = loaded.get("dedupe_ts")
    dedupe_ts = {
        k[:120]: float(v)
        for k, v in (raw_dedupe.items() if isinstance(raw_dedupe, dict) else ())
        if isinstance(k, str) and k and isinstance(v, (int, float))
    }
    max_seq = max((int(n.get("seq") or 0) for n in notices), default=0)
    return {"version": FRAME_VERSION, "seq": max(int(loaded.get("seq") or 0), max_seq), "notices": notices[-MAX_NOTICES:], "dedupe_ts": dedupe_ts}


def _normalize_prefs_doc(loaded: Any) -> dict[str, Any] | None:
    """Validate and normalize a loaded `notification_prefs.json` payload."""
    if not isinstance(loaded, dict):
        return None
    raw = loaded.get("triggers") if isinstance(loaded.get("triggers"), dict) else loaded
    return {"version": FRAME_VERSION, "triggers": {k: _coerce_bool(raw.get(k, DEFAULT_PREFS[k])) for k in TRIGGER_KEYS}}


def _load_json_doc(path: Path, default_factory: Callable[[], dict[str, Any]], normalizer: Callable[[Any], dict[str, Any] | None]) -> dict[str, Any]:
    """Load and normalize a JSON store file without following symlinks."""
    doc = default_factory()
    if not path.is_file() or path.is_symlink():
        return doc
    try:
        loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        normalized = normalizer(loaded)
        if normalized is not None:
            return normalized
    except Exception:
        with suppress(OSError):
            if path.stat().st_size > 0:
                ts = int(datetime.now(timezone.utc).timestamp())
                shutil.copy2(path, path.with_name(f"{path.stem}.corrupt.{ts}.json"))
    return doc


@contextmanager
def _locked_store(
    bg_dir: Path | str | None,
    filename: str,
    lock_filename: str,
    default_factory: Callable[[], dict[str, Any]],
    normalizer: Callable[[Any], dict[str, Any] | None],
    *,
    write: bool = True,
) -> Iterator[tuple[dict[str, Any], Path, dict[str, bool]]]:
    """Acquire `fcntl.flock` on `lock_filename`, load `filename`, and persist if modified."""
    bg_path = _resolve_bg_dir(bg_dir)
    store_path, lock_path, state = bg_path / filename, bg_path / lock_filename, {"save": False}
    if store_path.is_symlink() or lock_path.is_symlink():
        raise RelayBusError(f"Refusing to access symlinked store file: {store_path.name}")
    if not write and not store_path.is_file():
        yield default_factory(), store_path, state
        return
    _ensure_bg_dir(bg_path)
    try:
        fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise RelayBusError(f"Refusing to open symlinked lock file: {lock_path.name}") from exc
        raise
    with os.fdopen(fd, "a+", encoding="utf-8") as lf:
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            if store_path.is_symlink():
                raise RelayBusError(f"Refusing to access symlinked store file: {store_path.name}")
            doc = _load_json_doc(store_path, default_factory, normalizer)
            yield doc, store_path, state
            if write and state["save"]:
                _write_mode_600(store_path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally:
            flock(lf.fileno(), LOCK_UN)


def _coerce_bool(value: Any) -> bool:
    """Coerce boolean-like values, handling string literals like 'false' or '0'."""
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "no", "off")
    return bool(value)


def get_notification_prefs(bg_dir: Path | str | None = None) -> dict[str, bool]:
    """Return notification trigger preferences, filling defaults for missing keys."""
    with _locked_store(bg_dir, PREFS_FILENAME, PREFS_LOCK_FILENAME, _default_prefs_doc, _normalize_prefs_doc, write=False) as (doc, _, _):
        triggers = doc.get("triggers") if isinstance(doc.get("triggers"), dict) else {}
        return {k: bool(triggers.get(k, DEFAULT_PREFS[k])) for k in TRIGGER_KEYS}


def update_notification_prefs(triggers: dict[str, Any], bg_dir: Path | str | None = None) -> dict[str, bool]:
    """Validate trigger keys, coerce booleans, and persist preferences with mode 0600."""
    if not isinstance(triggers, dict):
        raise ValueError("triggers must be a dict")
    unknown = [k for k in triggers if k not in TRIGGER_KEYS]
    if unknown:
        raise ValueError(f"Unknown notification trigger key(s): {', '.join(map(str, unknown))}")
    with _locked_store(bg_dir, PREFS_FILENAME, PREFS_LOCK_FILENAME, _default_prefs_doc, _normalize_prefs_doc, write=True) as (doc, _, state):
        current = doc.get("triggers") if isinstance(doc.get("triggers"), dict) else {}
        merged = {k: bool(current.get(k, DEFAULT_PREFS[k])) for k in TRIGGER_KEYS}
        for k, v in triggers.items():
            merged[k] = _coerce_bool(v)
        doc["triggers"], doc["updated_at"], state["save"] = merged, round(time.time(), 3), True
        return dict(merged)


def _notice_dedupe_key(rec: dict[str, Any]) -> str:
    """Return the canonical deduplication key for a notice record."""
    dedupe = str(rec.get("dedupe_key") or "").strip()
    if dedupe:
        return dedupe
    data = rec.get("data")
    if rec.get("event") == "lease_approval" and isinstance(data, dict) and data.get("request_id"):
        return f"lease_approval:{data['request_id']}"
    return f"{rec.get('event', '')}:{str(rec.get('title') or '').strip()}"


def list_notices(bg_dir: Path | str | None = None, *, include_dismissed: bool = False, limit: int = 100) -> list[dict[str, Any]]:
    """Return deduplicated notices ordered newest-first by `(seq, ts)`, clamped to `limit`."""
    eff_limit = max(0, min(int(limit), MAX_NOTICES))
    if eff_limit == 0:
        return []
    with _locked_store(bg_dir, NOTICES_FILENAME, NOTICES_LOCK_FILENAME, _default_notices_doc, _normalize_notices_doc, write=False) as (doc, _, _):
        items = [
            dict(item)
            for item in doc["notices"]
            if item.get("event") != "telemetry_refresh" and (include_dismissed or not bool(item.get("dismissed", False)))
        ]
    items.sort(key=lambda n: (int(n.get("seq") or 0), float(n.get("ts") or 0.0)), reverse=True)
    seen_keys: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in items:
        key = _notice_dedupe_key(item)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        deduped.append(item)
        if len(deduped) >= eff_limit:
            break
    return deduped


def dismiss_notice(notice_id: str, bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Mark a notice and any undismissed duplicates with the same dedupe key as dismissed."""
    nid = str(notice_id or "").strip()
    if not nid:
        return {"ok": False, "code": "NOTICE_NOT_FOUND", "error": "notice_id is required."}
    with _locked_store(bg_dir, NOTICES_FILENAME, NOTICES_LOCK_FILENAME, _default_notices_doc, _normalize_notices_doc, write=True) as (doc, _, state):
        target = next((rec for rec in doc["notices"] if str(rec.get("id") or "") == nid), None)
        if target is None:
            return {"ok": False, "code": "NOTICE_NOT_FOUND", "id": nid, "error": f"Notice '{nid}' not found."}
        target_key = _notice_dedupe_key(target)
        for rec in doc["notices"]:
            if not rec.get("dismissed") and (rec is target or _notice_dedupe_key(rec) == target_key):
                rec["dismissed"] = True
                state["save"] = True
        return {"ok": True, "dismissed": True, "id": nid, "notice": dict(target)}


def dismiss_all_notices(bg_dir: Path | str | None = None) -> dict[str, Any]:
    """Mark all currently stored notices as dismissed."""
    dismissed_count = 0
    with _locked_store(bg_dir, NOTICES_FILENAME, NOTICES_LOCK_FILENAME, _default_notices_doc, _normalize_notices_doc, write=True) as (doc, _, state):
        for rec in doc["notices"]:
            if not rec.get("dismissed"):
                rec["dismissed"] = True
                dismissed_count += 1
        if dismissed_count > 0:
            state["save"] = True
    return {"ok": True, "dismissed_count": dismissed_count}


def dismiss_notice_by_dedupe_key(dedupe_key: str, bg_dir: Path | str | None = None, *, lease_only: bool = False) -> dict[str, Any]:
    """Mark all undismissed notices matching `dedupe_key` or lease `request_id` as dismissed."""
    key = str(dedupe_key or "").strip()
    if key.startswith("lease_approval:"):
        key = key[len("lease_approval:"):].strip()
    safe_key = scrub_nxl_tokens(key)[:120]
    dismissed_count = 0
    if not key:
        return {"ok": True, "dismissed_count": 0, "dedupe_key": safe_key}
    prefixed = f"lease_approval:{key}"
    with _locked_store(bg_dir, NOTICES_FILENAME, NOTICES_LOCK_FILENAME, _default_notices_doc, _normalize_notices_doc, write=True) as (doc, _, state):
        for rec in doc["notices"]:
            if rec.get("dismissed"):
                continue
            is_lease = rec.get("event") == "lease_approval"
            if lease_only and not is_lease:
                continue
            data = rec.get("data")
            req_id = str(data.get("request_id") or "") if isinstance(data, dict) else ""
            if _notice_dedupe_key(rec) in (key, prefixed) or (is_lease and req_id == key):
                rec["dismissed"] = True
                dismissed_count += 1
        if dismissed_count > 0:
            state["save"] = True
    return {"ok": True, "dismissed_count": dismissed_count, "dedupe_key": safe_key}


def sweep_resolved_lease_notices(
    active_request_ids: set[str] | frozenset[str] | list[str] | tuple[str, ...],
    bg_dir: Path | str | None = None,
    *,
    known_statuses: dict[str, str] | None = None,
    now_ts: float | None = None,
    grace_s: float = 15.0,
) -> int:
    """Dismiss stale/resolved `lease_approval` notices whose requests are no longer pending."""
    active = {str(x).strip() for x in active_request_ids if str(x).strip()}
    now = time.time() if now_ts is None else float(now_ts)
    statuses = known_statuses or {}
    dismissed_count = 0
    with _locked_store(bg_dir, NOTICES_FILENAME, NOTICES_LOCK_FILENAME, _default_notices_doc, _normalize_notices_doc, write=True) as (doc, _, state):
        for rec in doc["notices"]:
            if rec.get("dismissed") or rec.get("event") != "lease_approval":
                continue
            data = rec.get("data") if isinstance(rec.get("data"), dict) else {}
            rid = str(data.get("request_id") or rec.get("dedupe_key") or "").strip()
            if rid.startswith("lease_approval:"):
                rid = rid[len("lease_approval:"):].strip()
            if rid in active:
                continue
            status_val = str(statuses.get(rid) or "").strip()
            raw_exp = data.get("expires_at")
            has_exp = raw_exp is not None and raw_exp != ""
            try: exp_ts = float(raw_exp) if has_exp else 0.0
            except (TypeError, ValueError, OverflowError): exp_ts = math.nan
            try: rec_ts = float(rec.get("ts") or 0.0)
            except (TypeError, ValueError, OverflowError): rec_ts = math.nan
            is_expired = (has_exp and not (math.isfinite(exp_ts) and exp_ts > 0.0)) or (math.isfinite(exp_ts) and 0.0 < exp_ts <= now)
            if (not rid) or (status_val and status_val != "PENDING") or is_expired or (not status_val and (not math.isfinite(rec_ts) or now - rec_ts >= grace_s)):
                rec["dismissed"] = True
                dismissed_count += 1
        if dismissed_count > 0:
            state["save"] = True
    return dismissed_count


def subscribe_sse(loop: asyncio.AbstractEventLoop | None = None) -> tuple[asyncio.Queue[dict[str, Any]], Callable[[], None]]:
    """Register an SSE subscriber queue on `loop` and return `(queue, unsubscribe)`."""
    eff_loop = loop or asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
    sub_id = id(queue)
    with _SUB_LOCK:
        _SUBSCRIBERS[sub_id] = (eff_loop, queue)

    def unsubscribe() -> None:
        with _SUB_LOCK:
            _SUBSCRIBERS.pop(sub_id, None)

    return queue, unsubscribe


def _fanout_sse(frame: dict[str, Any]) -> None:
    """Dispatch `frame` to all active SSE subscriber queues, dropping oldest on overflow."""
    with _SUB_LOCK:
        subs = list(_SUBSCRIBERS.items())
    dead_ids: list[int] = []
    for sub_id, (loop, queue) in subs:
        if loop.is_closed():
            dead_ids.append(sub_id)
            continue
        payload = dict(frame)

        def _enqueue(q: asyncio.Queue[dict[str, Any]] = queue, item: dict[str, Any] = payload) -> None:
            try:
                q.put_nowait(item)
            except asyncio.QueueFull:
                with suppress(asyncio.QueueEmpty):
                    q.get_nowait()
                with suppress(asyncio.QueueFull):
                    q.put_nowait(item)

        try:
            loop.call_soon_threadsafe(_enqueue)
        except RuntimeError:
            dead_ids.append(sub_id)
    if dead_ids:
        with _SUB_LOCK:
            for sub_id in dead_ids:
                _SUBSCRIBERS.pop(sub_id, None)


def publish_sse_control(event_type: str, payload: dict[str, Any] | None = None) -> None:
    """Emit an ephemeral `frame_v=1` control frame to SSE subscribers without persistence."""
    extra = dict(payload) if isinstance(payload, dict) else {}
    frame = scrub_nxl_tokens({**extra, "frame_v": FRAME_VERSION, "event": str(event_type), "control": True})
    _fanout_sse(frame)


def _deliver_external(notice: dict[str, Any], eff_bg: Path) -> None:
    """Lazily dispatch `notice` to web_push and webhook_notifier, isolating errors."""
    try:
        from agy_nexus import web_push

        web_push.send_push_notification(notice, bg_dir=eff_bg)
    except Exception:
        pass
    try:
        from agy_nexus import webhook_notifier

        webhook_notifier.send_webhook_event(notice, bg_dir=eff_bg)
    except Exception:
        pass


def _prune_dedupe_ts(dedupe_ts: dict[str, float], now_ts: float, cooldown_s: int) -> bool:
    """Prune stale or excess dedupe timestamps in place; return True if modified."""
    modified, cutoff = False, now_ts - max(_DEDUPE_PRUNE_AGE_S, cooldown_s)
    for k in [k for k, ts in dedupe_ts.items() if not isinstance(ts, (int, float)) or float(ts) < cutoff]:
        dedupe_ts.pop(k, None)
        modified = True
    if len(dedupe_ts) > _MAX_DEDUPE_KEYS:
        for k, _ in sorted(dedupe_ts.items(), key=lambda kv: float(kv[1]))[: len(dedupe_ts) - _MAX_DEDUPE_KEYS]:
            dedupe_ts.pop(k, None)
        modified = True
    return modified


def publish_event(
    event: str,
    title: str,
    body: str = "",
    *,
    severity: str = "info",
    url: str = "/web",
    data: dict[str, Any] | None = None,
    dedupe_key: str = "",
    cooldown_s: int | None = None,
    bg_dir: Path | str | None = None,
    dispatch_async: bool = True,
    now: float | None = None,
) -> dict[str, Any]:
    """Validate, dedupe, persist, and fan out a `frame_v=1` notification event."""
    if event not in TRIGGER_KEYS:
        raise ValueError(f"Unknown notification event: {event!r}")
    if not get_notification_prefs(bg_dir).get(event, True):
        return {"ok": True, "skipped": True, "reason": "trigger_disabled"}

    now_ts = float(now) if now is not None else time.time()
    eff_bg = _resolve_bg_dir(bg_dir)
    eff_cooldown = max(0, int(DEFAULT_COOLDOWNS.get(event, 0) if cooldown_s is None else cooldown_s))
    eff_dedupe = scrub_nxl_tokens(str(dedupe_key or ""))[:120]

    with _locked_store(eff_bg, NOTICES_FILENAME, NOTICES_LOCK_FILENAME, _default_notices_doc, _normalize_notices_doc, write=True) as (doc, _, state):
        dedupe_ts = doc["dedupe_ts"]
        if _prune_dedupe_ts(dedupe_ts, now_ts, eff_cooldown):
            state["save"] = True
        if eff_dedupe and eff_cooldown > 0:
            last_ts = dedupe_ts.get(eff_dedupe)
            if last_ts is not None and (now_ts - float(last_ts)) < eff_cooldown:
                return {"ok": True, "skipped": True, "reason": "cooldown"}

        next_seq = int(doc.get("seq") or 0) + 1
        doc["seq"] = next_seq
        iso = datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        notice_data = dict(data) if isinstance(data, dict) else {}
        notice: dict[str, Any] = {
            "frame_v": FRAME_VERSION,
            "id": f"ntc_{secrets.token_hex(6)}",
            "seq": next_seq,
            "ts": round(now_ts, 3),
            "iso": iso,
            "event": event,
            "severity": scrub_nxl_tokens(str(severity or "info"))[:32],
            "title": scrub_nxl_tokens(str(title or ""))[:160],
            "body": scrub_nxl_tokens(str(body or ""))[:400],
            "url": scrub_nxl_tokens(str(url if url is not None else "/web"))[:240],
            "data": notice_data,
            "dismissed": False,
            "dedupe_key": eff_dedupe,
        }
        if event == "lease_approval" and notice_data.get("request_id"):
            req_id = scrub_nxl_tokens(str(notice_data["request_id"]).strip())[:120]
            if req_id.startswith("lreq_") and len(req_id) > 5 and all((c.isascii() and c.isalnum()) or c in "_-" for c in req_id):
                notice["tag"] = f"nexus-{req_id}"
        notice = scrub_nxl_tokens(notice)
        canon_key = _notice_dedupe_key(notice)
        same_undismissed = [ex for ex in doc["notices"] if not ex.get("dismissed") and _notice_dedupe_key(ex) == canon_key]
        if same_undismissed and same_undismissed[-1].get("id"):
            notice["id"] = str(same_undismissed[-1]["id"])
        kept = [ex for ex in doc["notices"] if ex.get("dismissed") or _notice_dedupe_key(ex) != canon_key]
        kept.append(notice)
        doc["notices"] = kept[-MAX_NOTICES:]
        if eff_dedupe:
            dedupe_ts[eff_dedupe] = round(now_ts, 3)
            _prune_dedupe_ts(dedupe_ts, now_ts, eff_cooldown)
        state["save"] = True

    _fanout_sse(notice)
    if dispatch_async:
        threading.Thread(target=_deliver_external, args=(dict(notice), eff_bg), name=f"relay-bus-{notice['id']}", daemon=True).start()
    else:
        _deliver_external(dict(notice), eff_bg)
    return {"ok": True, "skipped": False, "notice": notice}
