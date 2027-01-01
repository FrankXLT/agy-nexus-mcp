#!/usr/bin/env python3
"""agy_nexus.fleet_index — Two-Layer In-Memory RAM Fleet Index & Window Slicer (v5.1.0)."""
from __future__ import annotations

import inspect, json, os, threading, time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agy_nexus import code_health as code_health_mod, config as cfg, error_telemetry, ls_quota_probe, model_pricing, session_tree, telemetry_scanner, wire_window
from agy_nexus.cost_ledger import LEDGER_VERSION, _atomic_write_json_600, build_conv_ledger_entry, load_cost_ledger
from agy_nexus.file_lock import LOCK_EX, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.model_pricing import get_pool_target_split
from agy_nexus.project_stats import build_fleet_project_index, build_project_scope_payload, compact_project_hierarchy_sessions, filter_project_conversations, resolve_target_project_id
from agy_nexus.quota_burndown import propagate_previous_remaining_to_pools
from agy_nexus.stats import _assemble_stats_output, _attach_pool_burn_and_shares, _build_heatmap_and_tables, _populate_daily_models, _resolve_window_bounds
from agy_nexus.stats_aggregator import fold_live_conversations, fold_orphaned_and_archived, init_agg_state, load_agent_role_specs, load_agent_target_map, load_db_conversations
from agy_nexus.stats_series import build_series_and_project_hierarchy, load_projects_meta, normalize_workspace_name, resolve_canonical_project, resolve_root_conversation, resolve_subagent_model
from agy_nexus.telemetry_scanner import CACHE_VERSION, DISPLAY_TZ, MAX_WIRE_RING, MODEL_TARGET_ALLOCATION, WIRE_TELEMETRY_RING, _WIRE_RING_LOCK, _effective_record_product, _is_handshake_record, _load_headless_job_map, _read_json_or_text, _scan_single_transcript, get_active_mainchat_model
from agy_nexus.wire_schemas import build_protocol_handshakes, resolve_schema_data_dir

_UNSET = object()
_DEFAULT_LIVE_BG = (Path.home() / ".gemini/antigravity/sidecar_data/ag-bridge-bg").resolve()
_ERR_CACHE_VERSION = int(getattr(error_telemetry, "CACHE_VERSION", 2))
_FLEET_LOCK = threading.RLock()
_FLEET_LEDGERS: dict[tuple[str, str, str, str, str], FleetLedger] = {}
_PERSIST_LOCK = threading.Lock()
_PERSIST_CV = threading.Condition(_PERSIST_LOCK)
_PENDING_PERSISTS: dict[tuple[str, str], tuple[Path, Path, Path, dict[str, Any]]] = {}
_IN_FLIGHT_KEYS: set[tuple[str, str]] = set()
_CACHE_IO_LOCKS: dict[tuple[str, str], threading.Lock] = {}
_WORKER_THREAD: threading.Thread | None = None
_FLUSH_COUNT = 0
_WIRE_LEDGER_CACHE: dict[tuple[str, int, int], list[dict[str, Any]]] = {}
_WIRE_WIN_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}


class FleetLedger:
    """Layer-1 RAM Fleet Ledger isolated per resolved environment tuple."""
    def __init__(self, key: tuple[str, str, str, str, str], data_dir: Path, brain_dir: Path, db_file: Path, config_dir: Path, bg_dir: Path) -> None:
        self.key, self.data_dir, self.brain_dir, self.db_file, self.config_dir, self.bg_dir = key, data_dir, brain_dir, db_file, config_dir, bg_dir
        self.lock = threading.RLock()
        self.conv_cache: dict[str, dict[str, Any]] = {}
        self.conv_cache_seeded = self.conv_cache_dirty = False
        self.retired_cids: set[str] = set()
        self.db_convs: dict[str, dict[str, Any]] = {}
        self.db_sig: Any = _UNSET
        self.subagent_cids: set[str] = set()
        self.parent_model_map: dict[str, str] = {}
        self.projects_map: dict[str, dict[str, Any]] = {}
        self.proj_sig: Any = _UNSET
        self.agent_target_map: dict[str, str] = {}
        self.agent_role_specs: dict[str, dict[str, Any]] = {}
        self.agent_sig: Any = _UNSET
        self.main_mk, self.main_switch_date, self.main_sig = "hydrogen", "", _UNSET
        self.cost_ledger: dict[str, Any] = {"ledger_version": LEDGER_VERSION, "conversations": {}}
        self.ledger_seeded = self.ledger_dirty = self.ledger_merged_once = False
        self.error_events_cache: dict[str, Any] = {"cache_version": _ERR_CACHE_VERSION, "conversations": {}}
        self.error_seeded = self.error_dirty = False
        self.tree_bundle: dict[str, Any] | None = None
        self.tree_sig: Any = _UNSET
        self.can_persist = True
        self.refresh_count = self.slice_count = self.last_transcripts_parsed = self.last_transcripts_skipped = 0
        self.last_refresh_ms = 0.0
        self.last_refresh_mono: float = 0.0


def _resolve_fleet_paths(
    brain_dir: Path | None = None, db_file: Path | None = None, agy_config_dir: Path | None = None,
    bg_dir: Path | None = None, data_dir: Path | None = None, config_dir: Path | None = None,
) -> tuple[tuple[str, str, str, str, str], Path, Path, Path, Path, Path]:
    base = (Path(data_dir) if data_dir is not None else Path.home() / ".gemini/antigravity").expanduser()
    eb, ed = (Path(brain_dir) if brain_dir is not None else (base / "brain")).expanduser(), (Path(db_file) if db_file is not None else (base / "conversation_summaries.db")).expanduser()
    ec, eg = (Path(agy_config_dir or config_dir) if (agy_config_dir or config_dir) is not None else (Path.home() / ".gemini/config")).expanduser(), (Path(bg_dir) if bg_dir is not None else (base / "sidecar_data/ag-bridge-bg")).expanduser()
    return tuple(str(p.resolve()) for p in (base, eb, ed, ec, eg)), base, eb, ed, ec, eg  # type: ignore[return-value]


def _file_sig(path: Path) -> tuple[int, int] | None:
    try: st = path.stat(); return (int(st.st_mtime_ns), int(st.st_size))
    except OSError: return None


def _dir_files_sig(dir_path: Path, pattern: str) -> tuple[tuple[str, int, int], ...]:
    return tuple((p.name, *sig) for p in sorted(dir_path.glob(pattern)) if (sig := _file_sig(p)) is not None) if dir_path.is_dir() else ()


def _call_supported(fn: Any, /, *args: Any, **kwargs: Any) -> Any:
    try:
        params = inspect.signature(fn).parameters
        if not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            kwargs = {k: v for k, v in kwargs.items() if k in params}
    except Exception:
        pass
    return fn(*args, **kwargs)


def _seed_json_cache(path: Path, version_key: str, expected_version: int) -> dict[str, Any]:
    if not path.is_symlink() and path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict) and loaded.get(version_key) == expected_version and isinstance(loaded.get("conversations"), dict):
                return {"cache_version": expected_version, "conversations": dict(loaded["conversations"])}
        except Exception:
            pass
    return {version_key: expected_version, "conversations": {}}


def _write_one_persist(p_key: tuple[str, str], bg_dir: Path, target_path: Path, lock_path: Path, payload: dict[str, Any]) -> bool:
    global _FLUSH_COUNT
    with _PERSIST_LOCK:
        mem_lock = _CACHE_IO_LOCKS.setdefault(p_key, threading.Lock())
    wrote = False
    try:
        bg_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        lfd = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with mem_lock, os.fdopen(lfd, "a+", encoding="utf-8") as lf:
            flock(lf, LOCK_EX)
            try:
                try: safe_fchmod_600(lf.fileno())
                except OSError: pass
                _atomic_write_json_600(target_path, payload)
                wrote = True
            finally:
                flock(lf, LOCK_UN)
    except Exception:
        pass
    finally:
        with _PERSIST_LOCK:
            _IN_FLIGHT_KEYS.discard(p_key); _FLUSH_COUNT += 1; _PERSIST_CV.notify_all()
    return wrote


def _persist_worker_loop() -> None:
    while True:
        with _PERSIST_LOCK:
            while True:
                p_key = next((k for k in _PENDING_PERSISTS if k not in _IN_FLIGHT_KEYS), None)
                if p_key is not None:
                    break
                _PERSIST_CV.wait(timeout=0.5 if _PENDING_PERSISTS else 30.0)
            item = _PENDING_PERSISTS.pop(p_key)
            _IN_FLIGHT_KEYS.add(p_key)
        _write_one_persist(p_key, *item)


def enqueue_async_persist(ledger: FleetLedger) -> int:
    """Coalesce dirty ledger/cache writes onto the daemon background worker without blocking GET."""
    global _WORKER_THREAD
    if not ledger.can_persist:
        return 0
    bg_res, items = ledger.key[4], []
    with ledger.lock:
        if ledger.conv_cache_dirty:
            items.append(("stats_cache", ledger.bg_dir / "nexus_stats_cache.json", ledger.bg_dir / ".nexus_stats_cache.lock", {"cache_version": CACHE_VERSION, "conversations": dict(ledger.conv_cache)}))
            ledger.conv_cache_dirty = False
        if ledger.ledger_dirty:
            items.append(("cost_ledger", ledger.bg_dir / "cost_ledger.json", ledger.bg_dir / ".cost_ledger.lock", {"ledger_version": LEDGER_VERSION, "conversations": dict(ledger.cost_ledger.get("conversations") or {})}))
            ledger.ledger_dirty = False
        if ledger.error_dirty:
            items.append(("error_cache", ledger.bg_dir / "error_scan_cache.json", ledger.bg_dir / ".error_scan_cache.lock", {"cache_version": _ERR_CACHE_VERSION, "conversations": dict(ledger.error_events_cache.get("conversations") or {})}))
            ledger.error_dirty = False
    if not items:
        return 0
    with _PERSIST_LOCK:
        if _WORKER_THREAD is None or not _WORKER_THREAD.is_alive():
            _WORKER_THREAD = threading.Thread(target=_persist_worker_loop, name="agy-fleet-persist", daemon=True)
            _WORKER_THREAD.start()
        for kind, target_path, lock_path, payload in items:
            _PENDING_PERSISTS[(bg_res, kind)] = (ledger.bg_dir, target_path, lock_path, payload)
        _PERSIST_CV.notify_all()
    return len(items)


def flush_pending_persists(bg_dir: Path | None = None, timeout: float = 10.0) -> int:
    """Synchronously flush pending dirty writes for bg_dir (or all ledgers) for tests and shutdown."""
    bg_res, flushed = (str(Path(bg_dir).expanduser().resolve()) if bg_dir is not None else None), 0
    deadline = time.monotonic() + max(0.1, float(timeout))
    while True:
        p_key, item = None, None
        with _PERSIST_LOCK:
            match_pending = [k for k in _PENDING_PERSISTS if bg_res is None or k[0] == bg_res]
            ready_key = next((k for k in match_pending if k not in _IN_FLIGHT_KEYS), None)
            if ready_key is not None:
                p_key, item = ready_key, _PENDING_PERSISTS.pop(ready_key)
                _IN_FLIGHT_KEYS.add(ready_key)
            elif match_pending or any(bg_res is None or k[0] == bg_res for k in _IN_FLIGHT_KEYS):
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                _PERSIST_CV.wait(timeout=min(0.25, rem))
                continue
            else:
                break
        if p_key is not None and item is not None and _write_one_persist(p_key, *item):
            flushed += 1
    return flushed


def _refresh_meta_and_db(ledger: FleetLedger) -> tuple[bool, bool, bool]:
    db_changed = meta_changed = main_changed = False
    if (db_sig := _file_sig(ledger.db_file)) != ledger.db_sig:
        ledger.db_convs = load_db_conversations(ledger.db_file)
        ledger.subagent_cids = {cid for cid, m in ledger.db_convs.items() if m.get("is_subagent")}
        ledger.db_sig, db_changed = db_sig, True
    if (proj_sig := _dir_files_sig(ledger.config_dir / "projects", "*.json")) != ledger.proj_sig:
        ledger.projects_map, ledger.proj_sig, meta_changed = load_projects_meta(ledger.config_dir), proj_sig, True
    agent_sig = (_dir_files_sig(Path(__file__).resolve().parent / "agents", "*.md"), _dir_files_sig(ledger.config_dir / "agents", "*.md"))
    if agent_sig != ledger.agent_sig:
        ledger.agent_target_map, ledger.agent_role_specs = load_agent_target_map(ledger.config_dir), load_agent_role_specs(ledger.config_dir)
        ledger.agent_sig, meta_changed = agent_sig, True
    pb_sig = _file_sig(ledger.data_dir / "antigravity_state.pbtxt")
    if ledger.main_sig is _UNSET or pb_sig != ledger.main_sig:
        m_info = get_active_mainchat_model(ledger.data_dir)
        new_mk, new_sd = str(m_info.get("model_key") or "hydrogen"), str(m_info.get("state_updated_date") or "")
        main_changed = (new_mk != ledger.main_mk) or (new_sd != ledger.main_switch_date)
        ledger.main_mk, ledger.main_switch_date, ledger.main_sig = new_mk, new_sd, pb_sig
    return db_changed, meta_changed, main_changed


def _refresh_conv_cache(ledger: FleetLedger) -> tuple[set[str], set[str], bool]:
    changed_cids, present_cids, retired_cids, entries = set(), set(), set(), []
    if ledger.brain_dir.is_dir():
        for entry in ledger.brain_dir.iterdir():
            if entry.is_symlink() or not entry.is_dir() or entry.name.startswith("."):
                continue
            entries.append(entry)
            retired_path = entry / "RETIRED.json"
            if not retired_path.is_symlink() and retired_path.is_file():
                retired_cids.add(entry.name)
    ledger.retired_cids = retired_cids
    job_map, parsed, skipped = _load_headless_job_map(ledger.bg_dir), 0, 0
    for entry in entries:
        cid = entry.name
        if cid in retired_cids and (rc := ledger.conv_cache.get(cid)) and rc.get("scan_v") == 5 and all(k in rc for k in ("sub_turns", "day_rework", "surviving_edited_lines", "day_file_edits", "day_mcp_calls")):
            present_cids.add(cid); skipped += 1; continue
        t_path = entry / ".system_generated" / "logs" / "transcript.jsonl"
        if t_path.is_symlink() or not t_path.is_file():
            continue
        present_cids.add(cid)
        try:
            st = t_path.stat()
        except OSError:
            continue
        mtime, fsize, job_info, cached = round(st.st_mtime, 2), int(st.st_size), job_map.get(cid) or {}, ledger.conv_cache.get(cid)
        if cached and cached.get("mtime") == mtime and int(cached.get("size") or 0) == fsize and str(cached.get("job_model") or "") == job_info.get("model", "") and cached.get("scan_v") == 5 and "sub_turns" in cached and "day_rework" in cached and "surviving_edited_lines" in cached and "day_file_edits" in cached and "day_mcp_calls" in cached:
            skipped += 1; continue
        try:
            ledger.conv_cache[cid] = _scan_single_transcript(t_path, mtime, fsize, ledger.main_mk, ledger.main_switch_date, ledger.bg_dir, job_info=job_info)
            changed_cids.add(cid); ledger.conv_cache_dirty = True; parsed += 1
        except Exception:
            continue
    pruned = False
    for stale_cid in [c for c in ledger.conv_cache if c not in present_cids]:
        del ledger.conv_cache[stale_cid]
        ledger.error_events_cache.get("conversations", {}).pop(stale_cid, None)
        ledger.conv_cache_dirty = pruned = True
    if changed_cids or pruned or not ledger.parent_model_map:
        ledger.parent_model_map = {cid: str(cd.get("last_conv_model") or "") for cid, cd in ledger.conv_cache.items() if cd.get("last_conv_model")}
    ledger.last_transcripts_parsed, ledger.last_transcripts_skipped = parsed, skipped
    return changed_cids, present_cids, pruned


def _merge_cost_ledger_ram(ledger: FleetLedger, changed_cids: set[str], force_full: bool) -> None:
    if not ledger.can_persist:
        return
    target_cids = list(ledger.conv_cache.keys()) if (force_full or not ledger.ledger_merged_once) else [c for c in changed_cids if c in ledger.conv_cache]
    convs, db_map, pmap = ledger.cost_ledger.setdefault("conversations", {}), ledger.db_convs, ledger.projects_map
    pmod, atmap, eff_main_mk = ledger.parent_model_map, ledger.agent_target_map, str(ledger.main_mk or "hydrogen")
    for cid in target_cids:
        cdata, meta = ledger.conv_cache[cid], db_map.get(cid, {})
        is_sub = bool(meta.get("is_subagent"))
        root_cid = resolve_root_conversation(cid, db_map) if is_sub else cid
        root_meta = db_map.get(root_cid, meta)
        can_pid, can_pname, can_ws = resolve_canonical_project(root_meta if (root_meta.get("project_id") or root_meta.get("workspace")) else meta, pmap)
        ws_short = normalize_workspace_name(can_ws) or "unassigned"
        if can_pid == "ws:unassigned" and not can_ws:
            can_pid = str((convs.get(cid) or {}).get("project_id") or can_pid)
        existing, mtime, fsize = convs.get(cid), cdata.get("mtime", 0), cdata.get("size", 0)
        if existing and existing.get("mtime") == mtime and existing.get("size") == fsize and existing.get("project_id") == can_pid and existing.get("workspace_short") == ws_short and (not is_sub or "sub_turns" in existing or not cdata.get("sub_turns")):
            continue
        role = str(meta.get("agent_name") or "subagent")
        res_mk = resolve_subagent_model(role, root_cid, pmod, eff_main_mk, ledger.main_switch_date, max((cdata.get("day_steps") or {"": 0}).keys(), default=""), atmap)[0] if is_sub else ""
        entry = build_conv_ledger_entry(
            cid, cdata, title=str(meta.get("title") or (existing or {}).get("title") or cid[:8]),
            project_id=can_pid, project_name=can_pname, workspace=can_ws or str((existing or {}).get("workspace") or ""),
            is_subagent=is_sub, parent_id=str(meta.get("parent_id") or ""), agent_name=role if is_sub else "", resolved_model=res_mk, bg_dir=ledger.bg_dir,
        )
        entry["workspace_short"] = ws_short
        convs[cid], ledger.ledger_dirty = entry, True
    if not (ledger.bg_dir / "cost_ledger.json").is_file() and convs:
        ledger.ledger_dirty = True
    ledger.ledger_merged_once = True


def _refresh_tree_bundle(ledger: FleetLedger) -> None:
    tickets_sig = _file_sig(ledger.bg_dir / "staged_handoffs" / "index.json")
    sel_sig = (
        str(cfg.SESSION_STATE.get("selected_session") or ""), str(cfg.SESSION_STATE.get("selected_workspace") or ""),
        tuple(sorted(str(k) for k in (cfg.SESSION_STATE.get("active_contexts") or {}).keys())), float(cfg.SESSION_STATE.get("unlocked_at") or 0.0),
    )
    tree_sig = (ledger.db_sig, tickets_sig[0] if tickets_sig else 0, sel_sig, id(session_tree.build_project_session_tree))
    if ledger.tree_bundle is None or tree_sig != ledger.tree_sig:
        ledger.tree_bundle, ledger.tree_sig = session_tree.build_project_session_tree(active_only=False, limit=180, bg_dir=ledger.bg_dir), tree_sig


def refresh_ledger(ledger: FleetLedger) -> FleetLedger:
    """Incrementally refresh Layer-1 RAM ledger without blocking on disk locks or LS probes."""
    t0 = time.perf_counter()
    with ledger.lock, model_pricing.cached_catalog_scope():
        if not ledger.conv_cache_seeded:
            ledger.conv_cache = _seed_json_cache(ledger.bg_dir / "nexus_stats_cache.json", "cache_version", CACHE_VERSION)["conversations"]
            ledger.conv_cache_seeded = True
        if not ledger.ledger_seeded:
            ledger.cost_ledger, ledger.ledger_seeded = load_cost_ledger(ledger.bg_dir), True
        if not ledger.error_seeded:
            ledger.error_events_cache = _seed_json_cache(ledger.bg_dir / "error_scan_cache.json", "cache_version", _ERR_CACHE_VERSION)
            ledger.error_seeded = True
        db_changed, meta_changed, main_changed = _refresh_meta_and_db(ledger)
        changed_cids, present_cids, _ = _refresh_conv_cache(ledger)
        if not main_changed and any(c not in ledger.subagent_cids for c in changed_cids):
            m_info = get_active_mainchat_model(ledger.data_dir)
            ledger.main_mk, ledger.main_switch_date = str(m_info.get("model_key") or "hydrogen"), str(m_info.get("state_updated_date") or "")
        ledger.can_persist = (ledger.bg_dir.resolve() != _DEFAULT_LIVE_BG) or bool(present_cids)
        _merge_cost_ledger_ram(ledger, changed_cids, force_full=(db_changed or meta_changed or main_changed))
        _refresh_tree_bundle(ledger)
        ledger.refresh_count += 1
        ledger.last_refresh_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        ledger.last_refresh_mono = time.monotonic()
    return ledger


def _build_nonblocking_quota_info(ledger: FleetLedger, quota_override: dict[str, Any] | None = None) -> dict[str, Any]:
    if isinstance(quota_override, dict):
        q = dict(quota_override)
        if isinstance(q.get("pools"), dict):
            q["pools"] = {k: (dict(v) if isinstance(v, dict) else v) for k, v in q["pools"].items()}
        return q
    snap_fn = getattr(telemetry_scanner, "get_live_quota_from_snapshot", None) or getattr(ls_quota_probe, "get_live_quota_from_snapshot", None)
    if callable(snap_fn):
        return _call_supported(snap_fn, ledger.data_dir, ledger.config_dir, bg_dir=ledger.bg_dir)
    q_file = Path(os.getenv("QUOTA_STATE_FILE", str(Path.home() / ".cache/antigravity/quota_state.json"))).expanduser()
    prof = _read_json_or_text(ledger.config_dir / ".active-tier-profile") or "ultra-20x"
    state = _read_json_or_text(q_file, is_json=True) or {"pools": {"google": {}, "claude": {}, "gpt_oss": {}}, "events": []}
    now_ep = int(time.time())
    pools_out = {pk: {"status": "COOLDOWN_429" if (rem := max(0, int((pi := (state.get("pools") or {}).get(pk) or {}).get("cooldown_until", 0) or 0) - now_ep)) > 0 else "HEALTHY", "cooldown_remaining_seconds": rem, "total_429_count": int(pi.get("count_429", 0) or 0), "last_reason": str(pi.get("last_reason", ""))} for pk in ("google", "claude", "gpt_oss")}
    snap = ls_quota_probe.read_quota_snapshot(ledger.bg_dir)
    s_pools = snap.get("pools") if isinstance(snap.get("pools"), dict) else {}
    for pk in ("google", "claude"):
        if isinstance(sp := s_pools.get(pk), dict):
            pools_out.setdefault(pk, {}).update({bk: dict(sp[bk]) for bk in ("bucket_5h", "bucket_weekly") if isinstance(sp.get(bk), dict)})
    ls_quota_probe._sync_pool_standby_flags(pools_out); propagate_previous_remaining_to_pools(pools_out, snap)
    ut, ps = (snap.get("user_tier") if isinstance(snap.get("user_tier"), dict) else {}), (snap.get("plan_status") if isinstance(snap.get("plan_status"), dict) else {})
    day_idx = datetime.now(timezone.utc).weekday() + 1
    return {
        "active_tier_profile": prof, "active_mainchat_model": {"model_key": ledger.main_mk, "state_updated_date": ledger.main_switch_date, "source": "fleet_ledger"},
        "pools": pools_out,
        "live_quota": {"state": str(snap.get("state") or "UNAVAILABLE"), "ls_alive": bool(snap.get("ls_alive")), "is_fresh": bool(snap.get("is_fresh")), "source": str(snap.get("source") or "none"), "captured_at": str(snap.get("last_live_at") or snap.get("captured_at") or ""), "snapshot_age_seconds": snap.get("snapshot_age_seconds"), "tier_id": str(ut.get("id") or ""), "tier_label": str(ut.get("description") or ""), "credits": {"ai_credits": int(ut.get("available_credits") or 0), "prompt_credits": int(ps.get("available_prompt_credits") or 0), "flow_credits": int(ps.get("available_flow_credits") or 0)}},
        "partner_weekly_window": {"day_of_week_index": day_idx, "daily_target_pct": 14.28, "recommended_cumulative_ceiling_pct": round(min(100.0, day_idx * 14.28), 1)},
        "tier_target_split": get_pool_target_split(prof), "target_model_allocation": MODEL_TARGET_ALLOCATION.get(prof, MODEL_TARGET_ALLOCATION["ultra-20x"]), "recent_quota_events": (state.get("events") or [])[-8:],
    }


def _wire_telemetry_fast(bg_dir: Path, base_data: Path, *, allow_stale: bool, s_iso: str = "", e_iso: str = "") -> dict[str, Any]:
    """Return cached/memoized wire telemetry summary, date-scoped to [s_iso, e_iso] when supplied."""
    lp = bg_dir / "mcp_telemetry_ledger.jsonl"
    sig = None if lp.is_symlink() else _file_sig(lp)
    with _WIRE_RING_LOCK:
        ring_snap = list(telemetry_scanner.WIRE_TELEMETRY_RING)
        l_recs = _WIRE_LEDGER_CACHE.get((str(lp), *sig)) if sig is not None else None
        ring_sig = (len(ring_snap), str(ring_snap[-1].get("ts") or ""), str(ring_snap[-1].get("tool") or ""), int(ring_snap[-1].get("bytes") or 0)) if ring_snap else (0,)
        win_key = (str(lp), sig, ring_sig, s_iso, e_iso, bool(allow_stale))
        if allow_stale and (cached_w := _WIRE_WIN_CACHE.get(win_key)) is not None: return dict(cached_w)
    if sig is not None and l_recs is None:
        l_recs = wire_window._stream_ledger_jsonl(lp, max_lines=100000)
        with _WIRE_RING_LOCK:
            if len(_WIRE_LEDGER_CACHE) >= 4: _WIRE_LEDGER_CACHE.clear()
            _WIRE_LEDGER_CACHE[(str(lp), *sig)] = l_recs
    base_recs = (l_recs if (s_iso or e_iso) else l_recs[-MAX_WIRE_RING:]) if l_recs else []
    if base_recs and ring_snap:
        cnt, records = Counter(wire_window._dedupe_key(r) for r in base_recs), list(base_recs)
        for r in ring_snap:
            if cnt[k := wire_window._dedupe_key(r)] > 0: cnt[k] -= 1
            else: records.append(r)
    else: records = base_recs or ring_snap
    hs_recs = [x for x in records if _is_handshake_record(x)]
    tl_recs = [x for x in hs_recs if str(x.get("rpc") or "").strip().lower() == "tools/list" or str(x.get("tool") or "").strip() == "[rpc:tools/list]"]
    hs = build_protocol_handshakes(hs_recs, tl_recs, resolve_schema_data_dir(bg_dir, base_data), bg_dir=bg_dir, allow_stale=allow_stale)
    out = wire_window.summarize_wire_window(records, start_date=s_iso, end_date=e_iso, limit=10000 if (s_iso or e_iso) else 250, protocol_handshakes=hs, build_top_subtools_fn=telemetry_scanner._build_top_subtools, effective_product_fn=_effective_record_product, is_handshake_fn=_is_handshake_record, display_tz=DISPLAY_TZ)
    with _WIRE_RING_LOCK:
        if len(_WIRE_WIN_CACHE) >= 16: _WIRE_WIN_CACHE.clear()
        _WIRE_WIN_CACHE[win_key] = out
    return dict(out)

def slice_bundle_from_ledger(
    ledger: FleetLedger, *, period: str = "last_90d", style: str = "default", timeframe: str = "", horizon_mode: str = "",
    offset: int = 0, anchor_date: str = "", project_id: str = "", include_ascii: bool = True, compact_sessions: bool = False,
    allow_stale_sidecars: bool = True, quota_override: dict[str, Any] | None = None, resolution: str = "",
) -> dict[str, Any]:
    """Layer-2 pure in-memory Window & Project Slicer executing strictly from Layer-1 RAM."""
    now_loc = datetime.now(DISPLAY_TZ); today = now_loc.date()
    start_d, end_d, p_label, pk, tf, hm, anchor, offset = _resolve_window_bounds(period, timeframe, horizon_mode, offset, anchor_date, today)
    s_iso, e_iso, res_val = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d"), str(resolution or "").strip().lower()
    with ledger.lock, model_pricing.cached_catalog_scope():
        quota_info, main_mk, main_switch_date = _build_nonblocking_quota_info(ledger, quota_override=quota_override), ledger.main_mk, ledger.main_switch_date
        full_conv_cache, full_db_convs = dict(ledger.conv_cache), dict(ledger.db_convs)
        projects_map, agent_target_map, agent_role_specs = ledger.projects_map, ledger.agent_target_map, ledger.agent_role_specs
        parent_model_map, tree_bundle, retired_all = dict(ledger.parent_model_map), ledger.tree_bundle or {"projects": [], "routing_telemetry": {}, "backup_321": {}}, set(ledger.retired_cids)
        full_live_cids = set(full_conv_cache.keys())
        live_sess_map = {str(s["conversation_id"]): s for tp in (tree_bundle.get("projects") or []) for s in (tp.get("sessions") or []) if s.get("conversation_id")}
        conv_cache, db_convs, fleet_idx, target_pid = full_conv_cache, full_db_convs, None, ""
        if (project_id or "").strip():
            fleet_idx = build_fleet_project_index(full_conv_cache, full_db_convs, live_sess_map, projects_map, tree_bundle, s_iso, e_iso, bg_dir=ledger.bg_dir, brain_dir=ledger.brain_dir, ledger=ledger.cost_ledger)
            target_pid = resolve_target_project_id(project_id, fleet_idx["proj_meta"], projects_map)
            conv_cache, db_convs = filter_project_conversations(full_conv_cache, full_db_convs, live_sess_map, projects_map, target_pid)
        agg = init_agg_state()
        fold_live_conversations(agg, conv_cache, db_convs, s_iso=s_iso, e_iso=e_iso, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, bg_dir=ledger.bg_dir)
        archived_convs = fold_orphaned_and_archived(agg, db_convs, conv_cache, ledger.cost_ledger, full_live_cids, s_iso=s_iso, e_iso=e_iso, target_pid=target_pid, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, bg_dir=ledger.bg_dir, projects_map=projects_map)
        _populate_daily_models(agg, conv_cache, db_convs, ledger.cost_ledger, full_live_cids, s_iso=s_iso, e_iso=e_iso, target_pid=target_pid)
        target_proj_meta = ((fleet_idx.get("proj_meta") or {}).get(target_pid) or {"project_id": target_pid}) if target_pid and fleet_idx is not None else None
        tbl = _build_heatmap_and_tables(agg, start_d=start_d, end_d=end_d, today=today, now_hour=now_loc.hour, hm=hm, quota_info=quota_info, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, bg_dir=ledger.bg_dir, agent_role_specs=agent_role_specs, target_proj_meta=target_proj_meta)
        _attach_pool_burn_and_shares(quota_info, full_conv_cache, full_db_convs, tbl["model_comp"], now_loc, parent_model_map, main_mk, main_switch_date, agent_target_map, ledger.bg_dir)
        chart_days = [x for x in tbl["heatmap_series"] if not x.get("future") and s_iso <= x["date"] <= e_iso]
        trimmed_days = [x["date"] for x in chart_days] if tf == "year" else [x["date"] for x in (chart_days[max(0, next((i for i, x in enumerate(chart_days) if x["steps"] > 0), 0) - 1):] if len(chart_days) > 7 else chart_days)]
        tree_for_series = {"projects": [tp for tp in (tree_bundle.get("projects") or []) if str(tp.get("project_id") or "") == target_pid]} if target_pid else tree_bundle
        cand_cids = set(agg["root_sess_stats"]) | {str(s.get("conversation_id") or "") for tp in (tree_for_series.get("projects") or []) for s in (tp.get("sessions") or [])}
        series_pkg = _call_supported(build_series_and_project_hierarchy, period_key=pk, trimmed_days=trimmed_days, today_iso=today.strftime("%Y-%m-%d"), now_hour=now_loc.hour, s1_tot_steps=agg["s1_tot_steps"], s1_tot_toks=agg["s1_tot_toks"], s1_tot_cost=agg["s1_tot_cost"], s1_mod_steps=agg["s1_mod_steps"], s1_mod_toks=agg["s1_mod_toks"], s1_mod_cost=agg["s1_mod_cost"], s1_sub_steps=agg["s1_sub_steps"], s1_sub_toks=agg["s1_sub_toks"], s1_sub_cost=agg["s1_sub_cost"], s1_ws_steps=agg["s1_ws_steps"], all_ws_list=tbl["all_ws_list"], subagent_list=tbl["subagent_list"], root_sess_stats=agg["root_sess_stats"], db_convs=db_convs, projects_map=projects_map, tree_bundle=tree_for_series, l24_slots=tbl["l24_slots"], has_l24=tbl["has_last_24h"], retired_cids=(cand_cids & retired_all), bg_dir=ledger.bg_dir, brain_dir=ledger.brain_dir, archived_projects=agg.get("archived_projects"), resolution=res_val)
        slot_groups, p_hier = series_pkg.pop("groups", []), series_pkg["project_hierarchy"]
        if target_pid and fleet_idx is not None: p_hier["total_sessions_count"], p_hier["latest_session_id"] = fleet_idx["total_sessions_count"], fleet_idx["latest_session_id"]
        elif compact_sessions: compact_project_hierarchy_sessions(p_hier)
        err_convs = ledger.error_events_cache.setdefault("conversations", {})
        prev_err_sig = {k: (v.get("mtime"), v.get("size")) for k, v in err_convs.items() if isinstance(v, dict)}
        pre_statted = {cid: (float(cd.get("mtime") or 0.0), int(cd.get("size") or 0)) for cid, cd in full_conv_cache.items() if isinstance(cd, dict) and cd.get("mtime") is not None}
        ch_fn = getattr(code_health_mod, "get_code_health_summary_cached", code_health_mod.get_code_health_summary)
        wire_fast = None if target_pid else _wire_telemetry_fast(ledger.bg_dir, ledger.data_dir, allow_stale=allow_stale_sidecars, s_iso=s_iso, e_iso=e_iso)
        is_live_win, tr_steps, tr_toks = (start_d <= today <= end_d and offset == 0), None, None
        if is_live_win:
            from .hourly_horizons import extract_trailing_live_s1
            tr_steps, tr_toks = extract_trailing_live_s1(conv_cache, today)
        bundle = _call_supported(
            _assemble_stats_output, agg=agg, tbl=tbl, series_pkg=series_pkg, slot_groups=slot_groups, p_hier=p_hier, heatmap_series=tbl["heatmap_series"], tree_bundle=tree_bundle, quota_info=quota_info,
            db_convs=db_convs, projects_map=projects_map, fleet_idx=fleet_idx, target_pid=target_pid, archived_convs=archived_convs,
            sess_s1_steps={rc: rs["s1_steps"] for rc, rs in agg["root_sess_stats"].items()} if target_pid else {},
            sess_s1_toks={rc: rs["s1_toks"] for rc, rs in agg["root_sess_stats"].items()} if target_pid else {},
            sess_s1_cost={rc: rs["s1_cost"] for rc, rs in agg["root_sess_stats"].items()} if target_pid else {},
            start_d=start_d, end_d=end_d, today=today, now_loc=now_loc, anchor=anchor, pk=pk, p_label=p_label, s_iso=s_iso, e_iso=e_iso, tf=tf, hm=hm, offset=offset,
            style=style, bg_dir=ledger.bg_dir, include_ascii=include_ascii, base_data=ledger.data_dir, config_dir=ledger.config_dir, full_conv_cache=full_conv_cache, ledger=ledger.cost_ledger, conv_cache=conv_cache, live_sess_map=live_sess_map, resolution=res_val,
            is_live_window=is_live_win, trailing_live_steps=tr_steps, trailing_live_toks=tr_toks,
            recent_ctx={"conv_cache": conv_cache, "full_live_cids": full_live_cids, "parent_model_map": parent_model_map, "main_mk": main_mk, "main_switch_date": main_switch_date, "agent_target_map": agent_target_map, "agent_role_specs": agent_role_specs, "brain_dir": ledger.brain_dir, "project_id": project_id, "persist_history": False, "persist_errors": False, "ram_events_cache": ledger.error_events_cache, "pre_statted": pre_statted, "allow_stale_sidecars": allow_stale_sidecars, "wire_telemetry": wire_fast, "code_health": _call_supported(ch_fn, bg_dir=ledger.bg_dir, max_stale_s=300.0, allow_stale=allow_stale_sidecars), "project_scope_fn": lambda *a, **kw: _call_supported(build_project_scope_payload, *a, **{"bg_dir": ledger.bg_dir, "brain_dir": ledger.brain_dir, **kw})},
        )
        if bool(ledger.error_events_cache.get("dirty")) or {k: (v.get("mtime"), v.get("size")) for k, v in err_convs.items() if isinstance(v, dict)} != prev_err_sig:
            ledger.error_events_cache["dirty"] = False; ledger.error_dirty = True
        ledger.slice_count += 1
        return bundle

def get_or_slice_stats_bundle(
    brain_dir: Path | None = None, db_file: Path | None = None, agy_config_dir: Path | None = None, bg_dir: Path | None = None,
    period: str = "last_90d", *, style: str = "default", data_dir: Path | None = None, config_dir: Path | None = None,
    timeframe: str = "", horizon_mode: str = "", offset: int = 0, anchor_date: str = "", project_id: str = "",
    include_ascii: bool = True, compact_sessions: bool = False, persist_async: bool = True, allow_stale_sidecars: bool = True, quota_override: dict[str, Any] | None = None, resolution: str = "",
) -> dict[str, Any]:
    """Refresh Layer-1 RAM ledger incrementally, slice bundle via Layer 2, and enqueue/flush disk persists."""
    key, base_data, eff_brain, eff_db, eff_cfg, eff_bg = _resolve_fleet_paths(brain_dir, db_file, agy_config_dir, bg_dir, data_dir, config_dir)
    with _FLEET_LOCK: ledger = _FLEET_LEDGERS.get(key) or _FLEET_LEDGERS.setdefault(key, FleetLedger(key, base_data, eff_brain, eff_db, eff_cfg, eff_bg))
    with ledger.lock:
        if not (allow_stale_sidecars and ledger.refresh_count > 0 and (time.monotonic() - ledger.last_refresh_mono) < 8.0): refresh_ledger(ledger)
    bundle = slice_bundle_from_ledger(ledger, period=period, style=style, timeframe=timeframe, horizon_mode=horizon_mode, offset=offset, anchor_date=anchor_date, project_id=project_id, include_ascii=include_ascii, compact_sessions=compact_sessions, allow_stale_sidecars=allow_stale_sidecars, quota_override=quota_override, resolution=resolution)
    enqueue_async_persist(ledger)
    if not persist_async: flush_pending_persists(eff_bg)
    return bundle

def invalidate_fleet_index(bg_dir: Path | None = None) -> int:
    """Drop cached RAM FleetLedger(s) and pending async writes for bg_dir (or all environments)."""
    bg_res, removed = (str(Path(bg_dir).expanduser().resolve()) if bg_dir is not None else None), 0
    with _FLEET_LOCK:
        for k in [k for k in _FLEET_LEDGERS if bg_res is None or k[4] == bg_res]: del _FLEET_LEDGERS[k]; removed += 1
    with _PERSIST_LOCK:
        for pk in [pk for pk in _PENDING_PERSISTS if bg_res is None or pk[0] == bg_res]: _PENDING_PERSISTS.pop(pk, None)
    with _WIRE_RING_LOCK: _WIRE_LEDGER_CACHE.clear(); _WIRE_WIN_CACHE.clear()
    return removed

def get_ledger_stats() -> dict[str, Any]:
    """Return diagnostics snapshot of active RAM FleetLedgers and background persist queue."""
    with _FLEET_LOCK: items = list(_FLEET_LEDGERS.items())
    ledgers_out = {}
    for key, ldg in items:
        with ldg.lock:
            ledgers_out[key[4]] = {"conv_count": len(ldg.conv_cache), "retired_count": len(ldg.retired_cids), "db_conv_count": len(ldg.db_convs), "ledger_count": len(ldg.cost_ledger.get("conversations") or {}), "error_cache_count": len(ldg.error_events_cache.get("conversations") or {}), "conv_cache_dirty": ldg.conv_cache_dirty, "ledger_dirty": ldg.ledger_dirty, "error_dirty": ldg.error_dirty, "refresh_count": ldg.refresh_count, "slice_count": ldg.slice_count, "last_refresh_ms": ldg.last_refresh_ms, "last_transcripts_parsed": ldg.last_transcripts_parsed, "last_transcripts_skipped": ldg.last_transcripts_skipped}
    with _PERSIST_LOCK:
        return {"ledger_count": len(ledgers_out), "ledgers": ledgers_out, "pending_persists": len(_PENDING_PERSISTS), "in_flight_persists": len(_IN_FLIGHT_KEYS), "flush_count": _FLUSH_COUNT}

def get_warm_ledger_snapshot(*, refresh_if_empty: bool = False) -> dict[str, Any]:
    """Return an isolated shallow snapshot of the active RAM FleetLedger under its lock."""
    key, base_data, eff_brain, eff_db, eff_cfg, eff_bg = _resolve_fleet_paths()
    with _FLEET_LOCK: ledger = _FLEET_LEDGERS.get(key) or _FLEET_LEDGERS.setdefault(key, FleetLedger(key, base_data, eff_brain, eff_db, eff_cfg, eff_bg))
    with ledger.lock:
        if refresh_if_empty and not ledger.conv_cache_seeded: refresh_ledger(ledger)
        tb = {**ledger.tree_bundle, "projects": list(ledger.tree_bundle["projects"])} if isinstance((ledger.tree_bundle or {}).get("projects"), list) else dict(ledger.tree_bundle or {})
        cl = {**ledger.cost_ledger, "conversations": dict(ledger.cost_ledger["conversations"])} if isinstance((ledger.cost_ledger or {}).get("conversations"), dict) else dict(ledger.cost_ledger or {})
        return {"conv_cache": dict(ledger.conv_cache), "db_convs": dict(ledger.db_convs), "retired_cids": set(ledger.retired_cids), "tree_bundle": tb, "cost_ledger": cl, "projects_map": dict(ledger.projects_map)}
