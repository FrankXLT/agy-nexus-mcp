#!/usr/bin/env python3
"""agy_nexus.project_groups — Untracked local project groups & alias overrides registry."""
from __future__ import annotations

from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Iterator

import agy_nexus.config as cfg
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock
from agy_nexus.handoff_queue_store import _strip_ws_uri, _write_mode_600, slugify_token

_INITIAL_CFG_DATA_DIR = Path(cfg.AGY_DATA_DIR).expanduser().resolve()
RESERVED_GROUP_TAGS: frozenset[str] = frozenset({"all", "group", "directed", "gemini"})
_NON_GROUP_SCOPES: frozenset[str] = frozenset({"", "all", "directed", "gemini"})
_GROUP_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")

def _empty_doc() -> dict[str, Any]: return {"version": 1, "groups": {}, "project_overrides": {}}

def _assert_not_symlink(path: Path) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing symlink path: {path}")

def _default_group_label(tag: str) -> str:
    return tag.upper() if len(tag) <= 3 and tag.isalpha() else tag.replace("-", " ").replace("_", " ").title()

def normalize_group_tag(raw: Any) -> str:
    """Normalize a group tag token, returning '' when invalid."""
    text = str(raw if raw is not None else "").strip().lstrip("@").strip()
    if text.lower().startswith("group:"):
        text = text[6:].strip().lstrip("@").strip()
    tag = text.lower()
    return tag if _GROUP_TAG_RE.fullmatch(tag) else ""

def _dedupe_str_list(items: Any, *, strip_at: bool = False, lowercase: bool = False) -> list[str]:
    if not isinstance(items, (list, tuple, set)):
        return []
    out, seen = [], set()
    for item in items:
        val = str(item if item is not None else "").strip()
        val = val.lstrip("@").strip() if strip_at else val
        val = val.lower() if lowercase else val
        if val and val not in seen:
            seen.add(val)
            out.append(val)
    return out

def _is_custom_cfg(config_dir: Path | str | None) -> bool:
    return config_dir is not None and Path(config_dir).expanduser().resolve() != Path(cfg.AGY_CONFIG_DIR).expanduser().resolve()

def _store_paths(*, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> tuple[Path, Path]:
    if data_dir is not None:
        base = Path(data_dir).expanduser()
    elif _is_custom_cfg(config_dir):
        base = Path(config_dir).expanduser()  # type: ignore[arg-type]
    else:
        cfg_data = Path(cfg.AGY_DATA_DIR).expanduser()
        if cfg_data.resolve() == _INITIAL_CFG_DATA_DIR:
            env_file = (os.environ.get("AGY_PROJECT_GROUPS_FILE") or "").strip()
            if env_file:
                p = Path(env_file).expanduser()
                return p, p.parent / ".project_groups.lock"
        base = cfg_data
    return base / "project_groups.json", base / ".project_groups.lock"

def _relay_candidate_paths(*, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> list[Path]:
    if data_dir is not None:
        d_path = Path(data_dir).expanduser()
        paths = [d_path / "relay_room.json"]
        if d_path.resolve() == Path(cfg.AGY_DATA_DIR).expanduser().resolve():
            paths.append(Path(cfg.AGY_BG_DIR).expanduser() / "relay_room.json")
        return paths
    if _is_custom_cfg(config_dir):
        return [Path(config_dir).expanduser() / "relay_room.json"]  # type: ignore[arg-type]
    return [Path(cfg.AGY_DATA_DIR).expanduser() / "relay_room.json", Path(cfg.AGY_BG_DIR).expanduser() / "relay_room.json"]

def _checked_paths(*, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> tuple[Path, Path]:
    store_path, lock_path = _store_paths(config_dir=config_dir, data_dir=data_dir)
    _assert_not_symlink(store_path)
    _assert_not_symlink(lock_path)
    return store_path, lock_path

@contextmanager
def _flock_guard(lock_path: Path, *, exclusive: bool) -> Iterator[None]:
    _assert_not_symlink(lock_path)
    nofollow, fd = getattr(os, "O_NOFOLLOW", 0), -1
    if exclusive:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | nofollow, 0o600)
    else:
        try:
            fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | nofollow, 0o600)
        except OSError as exc:
            if exc.errno not in (errno.EROFS, errno.EACCES, errno.EPERM, errno.ENOENT):
                raise
            if lock_path.exists():
                fd = os.open(str(lock_path), os.O_RDONLY | nofollow)
    if fd == -1:
        yield
        return
    try:
        flock(fd, LOCK_EX if exclusive else LOCK_SH)
        try:
            yield
        finally:
            flock(fd, LOCK_UN)
    finally:
        os.close(fd)

def _normalize_doc(raw: Any, *, strict: bool = False) -> dict[str, Any]:
    if not isinstance(raw, dict):
        if strict:
            raise ValueError("project_groups document must be a JSON object")
        return _empty_doc()
    groups: dict[str, dict[str, Any]] = {}
    for raw_tag, grp in (raw.get("groups") if isinstance(raw.get("groups"), dict) else {}).items():
        tag = normalize_group_tag(raw_tag)
        if not tag or tag in RESERVED_GROUP_TAGS:
            if strict:
                raise ValueError(f"Invalid or reserved group tag: {raw_tag!r}")
            continue
        if not isinstance(grp, dict):
            if strict:
                raise ValueError(f"Group {tag!r} must be an object")
            continue
        label = str(grp.get("label") or "").strip() or _default_group_label(tag)
        groups[tag] = {"tag": tag, "label": label, "project_ids": _dedupe_str_list(grp.get("project_ids"))}
    overrides: dict[str, dict[str, Any]] = {}
    for raw_pid, ov in (raw.get("project_overrides") if isinstance(raw.get("project_overrides"), dict) else {}).items():
        pid = str(raw_pid or "").strip()
        if pid and isinstance(ov, dict):
            overrides[pid] = {
                "name": str(ov.get("name") or "").strip(),
                "slug": str(ov.get("slug") or "").strip(),
                "aliases": _dedupe_str_list(ov.get("aliases"), strip_at=True, lowercase=True),
            }
    return {"version": 1, "groups": groups, "project_overrides": overrides}

def _read_bytes_nofollow(path: Path) -> bytes:
    fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        chunks: list[bytes] = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)

def _read_doc_unlocked(store_path: Path) -> dict[str, Any]:
    _assert_not_symlink(store_path)
    try:
        raw_text = _read_bytes_nofollow(store_path).decode("utf-8", errors="replace")
        return _normalize_doc(json.loads(raw_text), strict=False)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return _empty_doc()

def _extract_manifest_meta(config_dir: Path | str | None, discovered_pids: set[str]) -> dict[str, dict[str, Any]]:
    eff_cfg = Path(config_dir).expanduser() if config_dir is not None else Path(cfg.AGY_CONFIG_DIR).expanduser()
    proj_dir = eff_cfg / "projects"
    if not discovered_pids or not proj_dir.is_dir():
        return {}
    meta: dict[str, dict[str, Any]] = {}
    for pfile in sorted(proj_dir.glob("*.json")):
        if pfile.is_symlink():
            continue
        try:
            data = json.loads(pfile.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        pid = str(data.get("id") or pfile.stem).strip() if isinstance(data, dict) else ""
        if not pid or pid not in discovered_pids:
            continue
        basenames: list[str] = []
        for res in (data.get("projectResources") or {}).get("resources") or []:
            if isinstance(res, dict):
                gf = res.get("gitFolder") or {}
                uri = (gf.get("folderUri") if isinstance(gf, dict) else "") or res.get("folderUri") or ""
                base = Path(cu).name if (cu := _strip_ws_uri(str(uri))) else ""
                if base and base not in basenames:
                    basenames.append(base)
        meta[pid] = {"name": str(data.get("name") or "").strip(), "basenames": basenames}
    return meta

def _scan_relay_groups(relay_doc: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, str], dict[str, str]]:
    groups: dict[str, dict[str, Any]] = {}
    r_names, r_tags = {}, {}
    for msg in relay_doc.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        scope = str(msg.get("scope") or "").strip().lower()
        tag = normalize_group_tag(msg.get("group_tag") if scope == "group" else (scope if scope not in _NON_GROUP_SCOPES else ""))
        if not tag or tag in RESERVED_GROUP_TAGS:
            continue
        grp = groups.setdefault(tag, {"tag": tag, "label": _default_group_label(tag), "project_ids": []})
        t_pids, t_tags, t_names = msg.get("target_project_ids"), msg.get("target_tags"), msg.get("target_names")
        for idx, raw_pid in enumerate(t_pids if isinstance(t_pids, list) else []):
            pid = str(raw_pid or "").strip()
            if pid:
                if pid not in grp["project_ids"]:
                    grp["project_ids"].append(pid)
                if isinstance(t_tags, list) and idx < len(t_tags) and not r_tags.get(pid):
                    r_tags[pid] = str(t_tags[idx] or "").strip()
                name_val = t_names.get(pid) if isinstance(t_names, dict) else (t_names[idx] if isinstance(t_names, list) and idx < len(t_names) else "")
                if name_val and not r_names.get(pid):
                    r_names[pid] = str(name_val).strip()
    statuses = relay_doc.get("project_statuses")
    if isinstance(statuses, dict) and groups:
        for tag, grp in groups.items():
            for raw_pid, st in statuses.items():
                pid = str(raw_pid or "").strip()
                if pid and isinstance(st, dict) and st.get(f"is_{tag}") is True:
                    if pid not in grp["project_ids"]:
                        grp["project_ids"].append(pid)
                    if not r_names.get(pid):
                        r_names[pid] = str(st.get("project_name") or st.get("name") or "").strip()
                    if not r_tags.get(pid):
                        r_tags[pid] = str(st.get("tag") or st.get("slug") or "").strip()
    return groups, {k: v for k, v in r_names.items() if v}, {k: v for k, v in r_tags.items() if v}

def seed_local_project_groups(*, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> tuple[dict[str, Any], bool]:
    """Read-only seed from local relay_room.json legacy group messages and project manifests."""
    relay_doc: dict[str, Any] | None = None
    for candidate in _relay_candidate_paths(config_dir=config_dir, data_dir=data_dir):
        _assert_not_symlink(candidate)
        if candidate.is_file():
            try:
                parsed = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    relay_doc = parsed
                    break
            except (OSError, json.JSONDecodeError):
                continue
    groups, r_names, r_tags = _scan_relay_groups(relay_doc) if relay_doc is not None else ({}, {}, {})
    if not groups:
        return _empty_doc(), False
    discovered_pids = {pid for grp in groups.values() for pid in grp["project_ids"]}
    manifest_meta = _extract_manifest_meta(config_dir, discovered_pids)
    overrides: dict[str, dict[str, Any]] = {}
    for pid in sorted(discovered_pids):
        m_info = manifest_meta.get(pid) or {}
        m_name, r_name = str(m_info.get("name") or "").strip(), r_names.get(pid, "")
        r_tag_clean, basenames = r_tags.get(pid, "").strip().lstrip("@"), list(m_info.get("basenames") or [])
        eff_name = m_name or r_name or pid
        eff_slug = (basenames[0] if basenames else "") or r_tag_clean or slugify_token(eff_name, fallback="", max_len=48) or pid
        raw_aliases = [slugify_token(m_name, fallback="", max_len=48), slugify_token(r_name, fallback="", max_len=48), r_tag_clean.lower(), *[b.lower() for b in basenames], *[slugify_token(b, fallback="", max_len=48) for b in basenames]]
        overrides[pid] = {"name": eff_name, "slug": eff_slug, "aliases": _dedupe_str_list(raw_aliases, strip_at=True, lowercase=True)}
    return _normalize_doc({"version": 1, "groups": groups, "project_overrides": overrides}), True

def _write_if_absent_safe(store_path: Path, lock_path: Path, doc: dict[str, Any]) -> dict[str, Any]:
    try:
        with _flock_guard(lock_path, exclusive=True):
            _assert_not_symlink(store_path)
            if store_path.exists():
                return _read_doc_unlocked(store_path)
            _write_mode_600(store_path, json.dumps(doc, indent=2) + "\n")
    except OSError:
        pass
    return doc

def load_project_groups(*, config_dir: Path | str | None = None, data_dir: Path | str | None = None, auto_seed: bool = True) -> dict[str, Any]:
    """Load local project_groups.json, auto-seeding once only when absent."""
    store_path, lock_path = _checked_paths(config_dir=config_dir, data_dir=data_dir)
    if store_path.exists():
        with _flock_guard(lock_path, exclusive=False):
            return _read_doc_unlocked(store_path)
    if not auto_seed:
        return _empty_doc()
    seeded_doc, changed = seed_local_project_groups(config_dir=config_dir, data_dir=data_dir)
    return _write_if_absent_safe(store_path, lock_path, seeded_doc) if changed else seeded_doc

def save_project_groups(doc: dict[str, Any], *, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> dict[str, Any]:
    """Validate and atomically persist project_groups.json with mode 0600."""
    normalized = _normalize_doc(doc, strict=True)
    store_path, lock_path = _checked_paths(config_dir=config_dir, data_dir=data_dir)
    with _flock_guard(lock_path, exclusive=True):
        _assert_not_symlink(store_path)
        _write_mode_600(store_path, json.dumps(normalized, indent=2) + "\n")
    return normalized

def set_project_group(
    tag: str, project_ids: list[str] | tuple[str, ...] | set[str], *,
    label: str | None = None, config_dir: Path | str | None = None, data_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Create or update a single project group definition atomically."""
    norm_tag = normalize_group_tag(tag)
    if not norm_tag or norm_tag in RESERVED_GROUP_TAGS:
        raise ValueError(f"Invalid or reserved group tag: {tag!r}")
    eff_label = str(label).strip() if label and str(label).strip() else _default_group_label(norm_tag)
    store_path, lock_path = _checked_paths(config_dir=config_dir, data_dir=data_dir)
    with _flock_guard(lock_path, exclusive=True):
        _assert_not_symlink(store_path)
        if store_path.exists():
            raw_bytes = _read_bytes_nofollow(store_path)
            try:
                raw_text = raw_bytes.decode("utf-8")
                parsed = json.loads(raw_text)
                if not isinstance(parsed, dict):
                    raise ValueError("project_groups document must be a JSON object")
                doc = _normalize_doc(parsed, strict=False)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                raw_text = raw_bytes.decode("utf-8", errors="replace")
                _write_mode_600(store_path.with_name(f"project_groups.corrupt.{int(time.time())}.json"), raw_text)
                doc = _empty_doc()
        else:
            doc = seed_local_project_groups(config_dir=config_dir, data_dir=data_dir)[0]
        doc["groups"][norm_tag] = {"tag": norm_tag, "label": eff_label, "project_ids": _dedupe_str_list(list(project_ids))}
        normalized = _normalize_doc(doc, strict=True)
        _write_mode_600(store_path, json.dumps(normalized, indent=2) + "\n")
    return normalized

def init_project_groups_on_startup(*, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> dict[str, Any]:
    """Initialize project_groups.json on startup without crashing on read-only paths."""
    doc = load_project_groups(config_dir=config_dir, data_dir=data_dir, auto_seed=True)
    store_path, lock_path = _checked_paths(config_dir=config_dir, data_dir=data_dir)
    return doc if store_path.exists() else _write_if_absent_safe(store_path, lock_path, doc)

def resolve_group_by_token(token: str, *, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> dict[str, Any] | None:
    """Resolve a group definition by tag token (e.g. '@ui', 'group:ui', 'ui') or label."""
    tag = normalize_group_tag(token)
    if tag in RESERVED_GROUP_TAGS:
        return None
    doc = load_project_groups(config_dir=config_dir, data_dir=data_dir)
    grp = doc["groups"].get(tag) if tag else None
    if grp is None and str(token or "").strip():
        raw_low = str(token).strip().lower()
        grp = next((g for g in doc["groups"].values() if str(g.get("label") or "").strip().lower() == raw_low), None)
    return {"tag": grp["tag"], "label": grp["label"], "project_ids": list(grp["project_ids"])} if grp else None

def resolve_group_projects(
    group_tag: str, *, config_dir: Path | str | None = None,
    data_dir: Path | str | None = None, active_projects: list[dict[str, Any]] | None = None,
    require_existing_dir: bool = True,
) -> list[dict[str, Any]]:
    """Resolve active project entries belonging to a configured group, preserving group order."""
    tag = normalize_group_tag(group_tag)
    doc = load_project_groups(config_dir=config_dir, data_dir=data_dir) if tag and tag not in RESERVED_GROUP_TAGS else {}
    member_ids = list((doc.get("groups") or {}).get(tag, {}).get("project_ids") or [])
    if not member_ids:
        return []
    if active_projects is None:
        from agy_nexus.lane_guard import list_active_projects
        active_projects = list_active_projects(
            config_dir=Path(config_dir).expanduser() if config_dir is not None else None,
            require_existing_dir=require_existing_dir,
        )
    active_by_id = {str(p.get("project_id") or ""): p for p in active_projects if isinstance(p, dict) and p.get("project_id")}
    resolved: list[dict[str, Any]] = []
    for pid in member_ids:
        if pid not in active_by_id:
            continue
        entry = dict(active_by_id[pid])
        ov = (doc.get("project_overrides") or {}).get(pid) or {}
        if ov.get("name"):
            entry["project_name"] = ov["name"]
        if ov.get("slug"):
            entry["slug"], entry["tag"] = ov["slug"], f"@{ov['slug']}"
        if ov.get("aliases"):
            entry["aliases"] = _dedupe_str_list([*ov["aliases"], *(entry.get("aliases") or [])])
        resolved.append(entry)
    return resolved

def get_project_override(pid: str, *, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> dict[str, Any]:
    """Return local override metadata for a project ID, or {} if none."""
    clean_pid = str(pid or "").strip()
    ov = load_project_groups(config_dir=config_dir, data_dir=data_dir)["project_overrides"].get(clean_pid) if clean_pid else None
    return {"name": ov["name"], "slug": ov["slug"], "aliases": list(ov["aliases"])} if ov else {}

def get_project_group_tags(pid: str, *, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> list[str]:
    """Return group tags that include the given project ID."""
    clean_pid = str(pid or "").strip()
    return [tag for tag, grp in load_project_groups(config_dir=config_dir, data_dir=data_dir)["groups"].items() if clean_pid and clean_pid in (grp.get("project_ids") or [])]

def list_group_definitions(*, config_dir: Path | str | None = None, data_dir: Path | str | None = None) -> list[dict[str, Any]]:
    """List all configured project group definitions."""
    return [{"tag": g["tag"], "label": g["label"], "project_ids": list(g["project_ids"])} for g in load_project_groups(config_dir=config_dir, data_dir=data_dir)["groups"].values()]
