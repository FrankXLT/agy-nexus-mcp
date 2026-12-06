#!/usr/bin/env python3
"""agy_nexus.error_scan_cache — Layer-1 RAM & v2 disk cache helpers for transcript error telemetry."""

from __future__ import annotations

import json
from pathlib import Path
import threading
from typing import Any, Callable

from agy_nexus.stream_drops import lock_file as _lock_file, write_mode_600 as _write_mode_600

CACHE_VERSION = 2
_SCAN_CACHE_LOCK = threading.Lock()


def read_disk_scan_cache(cache_path: Path) -> dict[str, Any]:
    """Read v2 transcript error scan cache from disk, returning empty v2 structure on miss/error."""
    cache: dict[str, Any] = {"cache_version": CACHE_VERSION, "conversations": {}}
    if cache_path.is_file() and not cache_path.is_symlink():
        try:
            loaded = json.loads(cache_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict) and loaded.get("cache_version") == CACHE_VERSION and isinstance(loaded.get("conversations"), dict):
                cache = loaded
        except Exception:
            pass
    return cache


def write_disk_scan_cache(
    bg_dir: Path, cache_path: Path, cache: dict[str, Any], *, write_fn: Callable[[Path, str], None] = _write_mode_600,
) -> bool:
    """Persist transcript error scan cache with mode 0600, returning True on success."""
    try:
        bg_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_fn(cache_path, json.dumps(cache, separators=(",", ":")))
        return True
    except Exception:
        return False


def ensure_ram_scan_cache(cache_path: Path, ram_events_cache: dict[str, Any]) -> dict[str, Any]:
    """Seed in-memory error scan cache once from disk if uninitialized and return its conversations map."""
    if ram_events_cache.get("cache_version") == CACHE_VERSION and isinstance(ram_events_cache.get("conversations"), dict):
        return ram_events_cache["conversations"]
    flat = {k: v for k, v in ram_events_cache.items() if isinstance(v, dict) and isinstance(v.get("events"), list)}
    if flat:
        ram_events_cache.clear()
        ram_events_cache.update({"cache_version": CACHE_VERSION, "conversations": flat, "dirty": True})
        return flat
    loaded = read_disk_scan_cache(cache_path)
    ram_events_cache.clear()
    ram_events_cache.update({"cache_version": CACHE_VERSION, "conversations": dict(loaded.get("conversations") or {}), "dirty": False})
    return ram_events_cache["conversations"]


def flush_error_scan_cache(bg_dir: Path, ram_events_cache: dict[str, Any] | None) -> bool:
    """Flush dirty in-memory error_scan_cache entries to disk under advisory lock."""
    if not isinstance(ram_events_cache, dict) or not ram_events_cache.get("dirty"):
        return False
    cache_path = bg_dir / "error_scan_cache.json"
    with _SCAN_CACHE_LOCK:
        if not ram_events_cache.get("dirty"):
            return False
        convs = ram_events_cache.get("conversations")
        if not isinstance(convs, dict):
            convs = {k: v for k, v in ram_events_cache.items() if isinstance(v, dict) and isinstance(v.get("events"), list)}
        payload = {"cache_version": CACHE_VERSION, "conversations": dict(convs)}
        try:
            with _lock_file(bg_dir / ".error_scan_cache.lock"):
                if write_disk_scan_cache(bg_dir, cache_path, payload):
                    ram_events_cache["dirty"] = False
                    return True
        except Exception:
            pass
    return False


def _iter_transcript_entries(
    brain_dir: Path, pre_statted: dict[str, tuple[float, int]] | None,
) -> list[tuple[str, Path, float, int]]:
    """Collect (conv_id, transcript_path, mtime, size) tuples from pre_statted map or brain_dir."""
    items: list[tuple[str, Path, float, int]] = []
    if pre_statted is not None:
        for cid, pair in pre_statted.items():
            if not cid or cid.startswith(".") or "/" in cid or "\\" in cid or ".." in cid:
                continue
            try:
                raw_mt, raw_sz = pair
                items.append((cid, brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl", round(float(raw_mt), 2), int(raw_sz)))
            except (TypeError, ValueError):
                continue
        return items
    for entry in (brain_dir.iterdir() if brain_dir.is_dir() else ()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        t_path = entry / ".system_generated" / "logs" / "transcript.jsonl"
        if not t_path.is_file():
            continue
        try:
            st = t_path.stat()
            items.append((entry.name, t_path, round(st.st_mtime, 2), int(st.st_size)))
        except OSError:
            continue
    return items


def _scan_entries_into_cache(
    brain_dir: Path, conv_cache: dict[str, Any], conv_models: dict[str, str],
    pre_statted: dict[str, tuple[float, int]] | None, scan_fn: Callable[..., list[dict[str, Any]]],
    category_labels: dict[str, str], canceled_category: str,
    out: list[dict[str, Any]], ctx_cids: set[str], drop_cids: set[str], err_cids: set[str], stop_cids: set[str],
) -> bool:
    """Resolve cached or freshly parsed transcript events into output accumulators; return True if cache mutated."""
    dirty = False
    for cid, t_path, mt, sz in _iter_transcript_entries(brain_dir, pre_statted):
        rec = conv_cache.get(cid)
        if isinstance(rec, dict) and rec.get("mtime") == mt and rec.get("size") == sz and isinstance(rec.get("events"), list):
            evs = rec["events"]
        else:
            if not t_path.is_file():
                continue
            evs = scan_fn(t_path, mt, conv_id=cid)
            conv_cache[cid] = {"mtime": mt, "size": sz, "events": evs}
            dirty = True
        fb_mk = conv_models.get(cid) or ""
        for ev in evs:
            cat = ev.get("category")
            if cat == "context_token_limit":
                ctx_cids.add(cid)
            elif cat == "timeout_stream_drop":
                drop_cids.add(cid)
            if cat in category_labels:
                err_cids.add(cid)
            elif cat == canceled_category and ev.get("sub_kind") == "stop_or_abort":
                stop_cids.add(cid)
            out.append({**ev, "conv_id": ev.get("conv_id") or cid, "model_key": ev.get("model_key") or fb_mk})
    return dirty


def collect_transcript_events(
    brain_dir: Path, bg_dir: Path, conv_models: dict[str, str], *,
    scan_fn: Callable[..., list[dict[str, Any]]], category_labels: dict[str, str], canceled_category: str,
    persist: bool = True, ram_events_cache: dict[str, Any] | None = None,
    pre_statted: dict[str, tuple[float, int]] | None = None,
    lock_fn: Callable[[Path], Any] = _lock_file, write_fn: Callable[[Path, str], None] = _write_mode_600,
) -> tuple[list[dict[str, Any]], set[str], set[str], set[str], set[str]]:
    """Load/update v2 transcript error cache (RAM or disk) and track per-conversation error/drop/stop flags."""
    cache_path = bg_dir / "error_scan_cache.json"
    out, ctx_cids, drop_cids, err_cids, stop_cids = [], set(), set(), set(), set()
    if ram_events_cache is None and persist:
        with _SCAN_CACHE_LOCK, lock_fn(bg_dir / ".error_scan_cache.lock"):
            cache = read_disk_scan_cache(cache_path)
            conv_cache: dict[str, Any] = cache.setdefault("conversations", {})
            if _scan_entries_into_cache(brain_dir, conv_cache, conv_models, pre_statted, scan_fn, category_labels, canceled_category, out, ctx_cids, drop_cids, err_cids, stop_cids):
                write_disk_scan_cache(bg_dir, cache_path, cache, write_fn=write_fn)
        return out, ctx_cids, drop_cids, err_cids, stop_cids

    with _SCAN_CACHE_LOCK:
        if ram_events_cache is not None:
            conv_cache = ensure_ram_scan_cache(cache_path, ram_events_cache)
        else:
            conv_cache = read_disk_scan_cache(cache_path).setdefault("conversations", {})
        dirty = _scan_entries_into_cache(brain_dir, conv_cache, conv_models, pre_statted, scan_fn, category_labels, canceled_category, out, ctx_cids, drop_cids, err_cids, stop_cids)
        if ram_events_cache is not None:
            if dirty:
                ram_events_cache["dirty"] = True
            if persist and ram_events_cache.get("dirty"):
                payload = {"cache_version": CACHE_VERSION, "conversations": dict(conv_cache)}
                try:
                    with lock_fn(bg_dir / ".error_scan_cache.lock"):
                        if write_disk_scan_cache(bg_dir, cache_path, payload, write_fn=write_fn):
                            ram_events_cache["dirty"] = False
                except Exception:
                    pass
    return out, ctx_cids, drop_cids, err_cids, stop_cids
