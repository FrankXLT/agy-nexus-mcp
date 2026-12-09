#!/usr/bin/env python3
"""agy_nexus.git_remote — Sanitized Git Remote Inspection, Relay Signals & Fast Capture Counts."""
from __future__ import annotations

import configparser, json, os, re, threading, time, urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import agy_nexus.config as cfg

PUBLIC_REPOS: frozenset[str] = frozenset({"agy-nexus-mcp", "quiet-ui-skills"})
_PUBLIC_DEMO_PATHS: frozenset[str] = frozenset({"frankxlt/agy-nexus-mcp", "frankxlt/quiet-ui-skills"})
CAPTURE_IMAGE_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif"})
RELAY_RETENTION_SECONDS = 30 * 86400
_EMPTY_REMOTE: dict[str, str] = {"repo_provider": "", "repo_label": "", "repo_url": ""}

_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")
_PATH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
_SCP_RE = re.compile(r"^[A-Za-z0-9._-]+@([A-Za-z0-9.-]+):/?(.+)$")
_REMOTE_SEC_RE = re.compile(r'^remote\s+"([^"]+)"$', re.IGNORECASE)
_SEC_LINE_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(?:[#;].*)?$")
_SLUG_CLEAN_RE = re.compile(r"[^A-Za-z0-9_-]")
_CID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

_REMOTE_LOCK, _RELAY_LOCK, _CAPTURES_LOCK = threading.Lock(), threading.Lock(), threading.Lock()
_REMOTE_CACHE: dict[tuple[Any, ...], dict[str, str]] = {}
_RELAY_CACHE: dict[tuple[str, int, int], tuple[list[tuple[float, set[str]]], dict[str, str]]] = {}
_CAPTURES_CACHE: dict[tuple[str, str], tuple[tuple[tuple[str, int], ...], int]] = {}


def _parse_remote_url(raw_url: str) -> tuple[str, str, str] | None:
    """Parse HTTP(S), SSH, or SCP-style git remote into (host_lower, netloc, clean_path)."""
    raw = (raw_url or "").strip()
    if not raw or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return None
    if "://" in raw:
        try:
            parsed = urllib.parse.urlsplit(raw)
            port = parsed.port
        except ValueError:
            return None
        scheme = (parsed.scheme or "").lower()
        if scheme not in ("http", "https", "ssh") or parsed.query or parsed.fragment:
            return None
        host, raw_path = (parsed.hostname or "").strip().lower(), parsed.path or ""
        netloc = f"{host}:{port}" if (scheme in ("http", "https") and port and port not in (80, 443)) else host
    else:
        if not (match := _SCP_RE.match(raw)):
            return None
        host = netloc = match.group(1).strip().lower()
        raw_path = match.group(2).strip()
    if not host or ".." in host or not _HOST_RE.match(host):
        return None
    path = raw_path.strip().strip("/")
    if path.lower().endswith(".git"):
        path = path[:-4].rstrip("/")
    if not path or "//" in path or not _PATH_RE.match(path) or any(s in ("", ".", "..") for s in path.split("/")):
        return None
    return host, netloc, path


def sanitize_remote_url(
    raw_url: str, *, demo_mode: bool = False, project_slug: str = "", project_name: str = "",
    extra_gitlab_hosts: tuple[str, ...] | None = None, remote_name: str = "",
) -> dict[str, str]:
    """Normalize a git remote URL into a safe browser HTTPS URL with provider and demo redaction."""
    if (parsed := _parse_remote_url(raw_url)) is None:
        return dict(_EMPTY_REMOTE)
    host, netloc, path = parsed
    if demo_mode and not (host == "github.com" and path.lower() in _PUBLIC_DEMO_PATHS):
        return dict(_EMPTY_REMOTE)
    gitlab_hosts = {
        (urllib.parse.urlsplit(t).hostname or "").strip().lower() if "://" in t else t.split(":", 1)[0].strip()
        for item in [*list(extra_gitlab_hosts or ()), *(os.getenv("AGY_GITLAB_HOSTS", "").split(","))]
        if (t := (item or "").strip().lower())
    } - {""}
    if host == "github.com" or host.endswith(".github.com"):
        provider, label = "github", "GitHub"
    elif "gitlab" in host or host in gitlab_hosts or "gitlab" in (remote_name or "").lower():
        provider, label = "gitlab", "GitLab"
    else:
        provider, label = "", ""
    return {"repo_provider": provider, "repo_label": label, "repo_url": f"https://{netloc}/{path}"}


def _discover_git_config_paths(ws_path: Path) -> list[Path]:
    """Resolve readable .git/config and worktree commondir/config paths safely."""
    cands: list[Path] = []
    def _add_common(gdir: Path) -> None:
        cf = gdir / "commondir"
        if cf.is_file() and (rel := cf.read_text(encoding="utf-8", errors="replace")[:1024].strip()):
            cands.append((Path(rel) if Path(rel).is_absolute() else (gdir / rel)).resolve() / "config")
    try:
        dg = ws_path / ".git"
        if dg.is_dir():
            cands.append(dg / "config"); _add_common(dg)
        elif dg.is_file():
            for line in dg.read_text(encoding="utf-8", errors="replace")[:4096].splitlines():
                if line.strip().lower().startswith("gitdir:") and (rgd := line.split(":", 1)[1].strip()):
                    gd = (Path(rgd) if Path(rgd).is_absolute() else (ws_path / rgd)).resolve()
                    cands.append(gd / "config"); _add_common(gd); break
    except OSError:
        return []
    out, seen = [], set()
    for c in cands:
        try:
            if (res := c.resolve()) not in seen and res.is_file(): seen.add(res); out.append(res)
        except OSError: continue
    return out


def _extract_remote_candidates(cfg_path: Path) -> list[tuple[str, str]]:
    """Parse [remote ...] url entries from git config without INI interpolation."""
    try: text = cfg_path.read_text(encoding="utf-8", errors="replace")[:131072]
    except OSError: return []
    raw_remotes: list[tuple[str, str]] = []
    parser = configparser.RawConfigParser(allow_no_value=True, strict=False)
    try:
        parser.read_string(text)
        for sec in parser.sections():
            if (m := _REMOTE_SEC_RE.match(sec.strip())) and parser.has_option(sec, "url"):
                if val := (parser.get(sec, "url") or "").strip(): raw_remotes.append((m.group(1), val))
    except configparser.Error:
        cur = ""
        for line in text.splitlines():
            if sm := _SEC_LINE_RE.match(line): cur = rm.group(1) if (rm := _REMOTE_SEC_RE.match(sm.group(1).strip())) else ""
            elif cur and "=" in line:
                k, v = line.split("=", 1)
                if k.strip().lower() == "url" and v.strip(): raw_remotes.append((cur, v.strip()))
    prio = {"origin": 0, "gitlab": 1, "github": 2}
    return [r for _, r in sorted(enumerate(raw_remotes), key=lambda it: (prio.get(it[1][0].lower(), 3), it[0]))]


def read_project_git_remote(
    workspace_paths: str | list[str] | tuple[str, ...], *, project_slug: str = "", project_name: str = "", demo_mode: bool = False,
) -> dict[str, str]:
    """Read and sanitize the primary git remote for the first matching workspace path."""
    raw_list = [str(workspace_paths)] if isinstance(workspace_paths, (str, Path)) and workspace_paths else ([str(p) for p in workspace_paths if p] if isinstance(workspace_paths, (list, tuple)) else [])
    gitlab_env = os.getenv("AGY_GITLAB_HOSTS", "").strip()
    for raw_ws in raw_list:
        try:
            ws_res = Path(raw_ws).expanduser().resolve()
            if not ws_res.is_dir() or not (cfg_paths := _discover_git_config_paths(ws_res)): continue
            cfg_mtime = sum(p.stat().st_mtime_ns for p in cfg_paths)
        except OSError: continue
        rws = str(ws_res)
        ck = (rws, cfg_mtime, True, gitlab_env, project_slug, project_name) if demo_mode else (rws, cfg_mtime, False, gitlab_env)
        with _REMOTE_LOCK:
            if (cached := _REMOTE_CACHE.get(ck)) is not None: return dict(cached)
        result, matched = dict(_EMPTY_REMOTE), False
        for cfg_p in cfg_paths:
            for rname, raw_url in _extract_remote_candidates(cfg_p):
                if sanitize_remote_url(raw_url, remote_name=rname)["repo_url"]:
                    result = sanitize_remote_url(raw_url, demo_mode=demo_mode, project_slug=project_slug, project_name=project_name, remote_name=rname)
                    matched = True; break
            if matched: break
        with _REMOTE_LOCK:
            if len(_REMOTE_CACHE) > 2048: _REMOTE_CACHE.clear()
            _REMOTE_CACHE[ck] = dict(result)
        if result["repo_url"]: return dict(result)
    return dict(_EMPTY_REMOTE)


def _parse_relay_index(store_path: Path) -> tuple[list[tuple[float, set[str]]], dict[str, str]] | None:
    """Load minimal unread message targets and working_on_now status entries from relay_room.json."""
    try: doc = json.loads(store_path.read_text(encoding="utf-8", errors="replace"))
    except Exception: return None
    if not isinstance(doc, dict): return None
    msg_rows: list[tuple[float, set[str]]] = []
    for msg in doc.get("messages") or ():
        if not isinstance(msg, dict) or msg.get("retracted") or msg.get("superseded_by"): continue
        try: c_ts = float(msg.get("created_ts") or 0.0)
        except (TypeError, ValueError): c_ts = 0.0
        if c_ts <= 0.0 and msg.get("created_at"):
            try:
                dt = datetime.fromisoformat(str(msg["created_at"]).strip().replace("Z", "+00:00"))
                c_ts = (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).timestamp()
            except Exception: c_ts = 0.0
        if c_ts <= 0.0: continue
        targets = [str(p).strip() for p in (msg.get("target_project_ids") or ()) if str(p).strip()]
        receipts = msg.get("receipts") if isinstance(msg.get("receipts"), dict) else {}
        unseen = {t for t in targets if str((receipts.get(t) if isinstance(receipts.get(t), dict) else {}).get("status") or "unseen").strip().lower() == "unseen"}
        sender = str(msg.get("sender_project_id") or "").strip()
        if sender and "gemini" in targets and str((receipts.get("gemini") if isinstance(receipts.get("gemini"), dict) else {}).get("status") or "unseen").strip().lower() == "unseen":
            unseen.add(sender)
        if unseen: msg_rows.append((c_ts, unseen))
    working: dict[str, str] = {}
    raw_st = doc.get("project_statuses")
    for k, entry in (raw_st.items() if isinstance(raw_st, dict) else enumerate(raw_st or ())):
        if isinstance(entry, dict) and (w_txt := str(entry.get("working_on_now") or "").strip()):
            pid = str(entry.get("project_id") or (k if isinstance(k, str) else "") or "").strip()
            for key in (pid, pid.lower(), str(entry.get("slug") or "").strip().lower()):
                if key: working.setdefault(key, w_txt)
    return msg_rows, working


def read_relay_cockpit_signals(bg_dir: Path | None = None, *, now_ts: float | None = None) -> dict[str, Any]:
    """Return mtime+size cached unread relay counts and working_on_now strings per project."""
    eff_bg = Path(bg_dir if bg_dir is not None else cfg.AGY_BG_DIR).expanduser()
    store_path: Path | None = eff_bg / "relay_room.json"
    if not store_path.is_file():
        alt = Path(cfg.AGY_DATA_DIR).expanduser() / "relay_room.json"
        store_path = alt if (bg_dir is None or eff_bg == Path(cfg.AGY_BG_DIR).expanduser()) and alt.is_file() else None
    if store_path is None: return {"unread_by_project": {}, "working_by_project": {}}
    try:
        st = store_path.stat()
        ck = (str(store_path), st.st_mtime_ns, st.st_size)
    except OSError: return {"unread_by_project": {}, "working_by_project": {}}
    with _RELAY_LOCK: cached = _RELAY_CACHE.get(ck)
    if cached is None:
        if (parsed := _parse_relay_index(store_path)) is None: return {"unread_by_project": {}, "working_by_project": {}}
        with _RELAY_LOCK:
            if len(_RELAY_CACHE) > 32: _RELAY_CACHE.clear()
            _RELAY_CACHE[ck] = parsed
        cached = parsed
    eff_now, unread = float(now_ts) if now_ts is not None else time.time(), {}
    for c_ts, unseen_pids in cached[0]:
        if (eff_now - c_ts) <= RELAY_RETENTION_SECONDS:
            for pid in unseen_pids:
                unread[pid] = unread.get(pid, 0) + 1
                if (low := pid.lower()) != pid: unread[low] = unread.get(low, 0) + 1
    return {"unread_by_project": unread, "working_by_project": dict(cached[1])}


def _clean_project_slug(project_slug: str) -> str:
    """Validate and sanitize project_slug for safe .projects/<slug> lookup."""
    raw = (project_slug or "").strip()
    if not raw or raw in (".", "..") or ".." in raw or "/" in raw or "\\" in raw: return ""
    clean = _SLUG_CLEAN_RE.sub("", raw)[:64]
    return "" if not clean or clean in (".", "..") else clean


def _count_dir_images(
    dir_path: Path, watched: list[tuple[str, int]], *, recurse_once: bool = False, uploads_only: bool = False, seen: set[str] | None = None,
) -> int:
    try:
        if dir_path.is_symlink(): return 0
        watched.append((str(dir_path), os.stat(dir_path, follow_symlinks=False).st_mtime_ns)); cnt = 0
        with os.scandir(dir_path) as it:
            for entry in it:
                if not uploads_only and entry.is_file(follow_symlinks=False) and Path(entry.name).suffix.lower() in CAPTURE_IMAGE_EXTS:
                    if seen is not None and entry.path in seen: continue
                    if seen is not None: seen.add(entry.path)
                    cnt += 1
                elif (recurse_once or uploads_only) and entry.is_dir(follow_symlinks=False) and (entry.name.startswith("uploads_") if uploads_only else not entry.name.startswith(".")):
                    cnt += _count_dir_images(Path(entry.path), watched, recurse_once=uploads_only, seen=seen)
        return cnt
    except OSError: return 0


def _count_cached_captures(ck: tuple[str, str], scan_fn: Any) -> int:
    with _CAPTURES_LOCK: cached = _CAPTURES_CACHE.get(ck)
    if cached is not None:
        try:
            if all(os.stat(dp, follow_symlinks=False).st_mtime_ns == mns for dp, mns in cached[0]): return cached[1]
        except OSError: pass
    watched: list[tuple[str, int]] = []
    cnt = scan_fn(watched)
    with _CAPTURES_LOCK:
        if len(_CAPTURES_CACHE) > 4096: _CAPTURES_CACHE.clear()
        _CAPTURES_CACHE[ck] = (tuple(watched), cnt)
    return cnt


def count_project_captures_fast(
    session_ids: list[str] | tuple[str, ...], *, brain_dir: Path | None = None, project_slug: str = "", bg_dir: Path | None = None,
) -> int:
    """Count session image captures across root, browser/, scratch/uploads_*, and project scratchpad."""
    _ = bg_dir
    clean_slug = _clean_project_slug(project_slug)
    if not session_ids and not clean_slug: return 0
    eff_brain = Path(brain_dir if brain_dir is not None else cfg.AGY_BRAIN_DIR).expanduser()
    b_key, total, seen = str(eff_brain), 0, set()
    for cid in dict.fromkeys(str(x).strip() for x in (session_ids or ()) if x):
        if not _CID_RE.match(cid) or ".." in cid: continue
        s_dir = eff_brain / cid
        if s_dir.is_symlink() or not s_dir.is_dir(): continue
        total += _count_cached_captures(
            (b_key, cid),
            lambda w, sd=s_dir: _count_dir_images(sd, w, seen=seen) + _count_dir_images(sd / "browser", w, recurse_once=True, seen=seen) + _count_dir_images(sd / "scratch", w, uploads_only=True, seen=seen),
        )
    if clean_slug:
        proj_root, slug_dir = eff_brain / ".projects", eff_brain / ".projects" / clean_slug
        pad_scratch = slug_dir / "scratch"
        if not any(p.is_symlink() for p in (proj_root, slug_dir, pad_scratch)) and pad_scratch.is_dir():
            try:
                if pad_scratch.resolve().is_relative_to(eff_brain.resolve()):
                    total += _count_cached_captures((b_key, f".projects/{clean_slug}"), lambda w: _count_dir_images(pad_scratch, w, uploads_only=True, seen=seen))
            except OSError: pass
    return total
