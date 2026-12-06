#!/usr/bin/env python3
"""
agy_nexus.code_health — Package Version Tracking, <=500L Modular Hygiene & Polyglot Health.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any
import urllib.request

from . import __version__
from .config import AGY_BG_DIR
from .hygiene import (
    HARD_MAX_FILE_LINES, TARGET_FILE_LINES, resolve_package_resource_dir, resolve_source_repo_root,
)
from .polyglot_index import refresh_polyglot_index
from .polyglot_outline import build_polyglot_outline
from .release_poller import (
    GITHUB_REPO as _POLLER_GITHUB_REPO,
    RELEASE_POLL_INTERVAL_SECONDS,
    poll_release_metadata,
)

GITHUB_REPO = _POLLER_GITHUB_REPO

_CACHE_TTL: float = 60.0
BACKGROUND_HEALTH_TTL: float = 300.0
_CACHE_LOCK = threading.Lock()
_HEALTH_CACHE: dict[tuple[str, bool | None, str], tuple[float, dict[str, Any]]] = {}
_REFRESH_IN_FLIGHT: set[tuple[str, bool | None, str]] = set()
_LAST_OPT_OUT_BY_BG: dict[str, bool] = {}
_CACHE_GEN: int = 0


def _parse_semver(ver: str | None) -> tuple[int, ...]:
    """Parse semantic version string into integer tuple (e.g. 'v2.6.1' -> (2, 6, 1))."""
    if not ver:
        return ()
    cleaned = str(ver).strip().lstrip("vV")
    return tuple(int(seg) for seg in re.split(r"[^\d]+", cleaned) if seg.isdigit())


def compare_versions(installed: str, remote: str | None) -> dict[str, Any]:
    """Compare installed version with remote release tag."""
    inst_tag = f"v{str(installed).strip().lstrip('vV')}"
    if not remote or str(remote).strip().lower() == "unknown":
        return {
            "installed": installed, "remote": "unknown", "status": "offline",
            "status_label": f"Offline ({inst_tag})", "status_dot": "#94a3b8",
        }

    rem_str = str(remote).strip()
    rem_tag = f"v{rem_str.lstrip('vV')}"
    i_tup, r_tup = _parse_semver(installed), _parse_semver(rem_str)
    if not r_tup:
        status, label, dot = "offline", f"Offline ({inst_tag})", "#94a3b8"
    elif i_tup == r_tup:
        status, label, dot = "up_to_date", f"Up to Date ({inst_tag})", "#10b981"
    elif i_tup < r_tup:
        status, label, dot = "update_available", f"Update Available ({inst_tag} -> {rem_tag})", "#f59e0b"
    else:
        status, label, dot = "staged_locally", f"Staged Locally ({inst_tag} > {rem_tag})", "#38bdf8"

    return {
        "installed": installed, "remote": rem_str, "status": status,
        "status_label": label, "status_dot": dot,
    }


def _fetch_remote_version() -> str | None:
    """Fetch latest release or tag from GitHub with 2.0s timeout, comparing highest semver."""
    headers = {"User-Agent": "agy-nexus-mcp", "Accept": "application/vnd.github.v3+json"}
    repo = GITHUB_REPO.replace("github.com/", "")
    endpoints = [
        (f"https://api.github.com/repos/{repo}/releases/latest", False),
        (f"https://api.github.com/repos/{repo}/tags", True),
    ]
    candidates: list[tuple[tuple[int, ...], str]] = []
    for url, is_tags in endpoints:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if not is_tags and isinstance(data, dict):
                    tag = data.get("tag_name") or data.get("name")
                    if tag:
                        raw = str(tag).strip()
                        sem = _parse_semver(raw)
                        if sem:
                            candidates.append((sem, raw))
                elif is_tags and isinstance(data, list):
                    for t in data:
                        raw = (t.get("name", "") if isinstance(t, dict) else str(t)).strip()
                        sem = _parse_semver(raw)
                        if sem:
                            candidates.append((sem, raw))
        except Exception:
            continue
    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]
    return None


def _compute_behind_by(installed: str, remote: str | None) -> tuple[bool, int]:
    """Compare semver tuples and return (update_available, behind_by)."""
    i_tup, r_tup = _parse_semver(installed), _parse_semver(remote)
    if not r_tup or i_tup >= r_tup:
        return False, 0
    pad_len = max(len(i_tup), len(r_tup))
    pi = i_tup + (0,) * (pad_len - len(i_tup))
    pr = r_tup + (0,) * (pad_len - len(r_tup))
    for iv, rv in zip(pi, pr):
        if rv != iv:
            return True, max(1, rv - iv)
    return True, 1


def _resolve_bg_key(bg_dir: Path | None = None) -> str:
    """Resolve effective background cache directory to a canonical string key."""
    eff_bg = bg_dir if bg_dir is not None else AGY_BG_DIR
    return str(Path(eff_bg).expanduser().resolve())


def _make_health_cache_key(
    bg_dir: Path | None = None,
    opt_out: bool | None = None,
) -> tuple[str, bool | None, str]:
    """Build cache key from resolved bg_dir, opt_out, and source repo root."""
    repo_root = resolve_source_repo_root(__file__)
    root_key = str(repo_root.resolve()) if repo_root is not None else ""
    opt_key = bool(opt_out) if opt_out is not None else None
    return (_resolve_bg_key(bg_dir), opt_key, root_key)


def invalidate_code_health_cache() -> None:
    """Clear all cached code health summaries and reset opt-out tracking."""
    global _CACHE_GEN
    with _CACHE_LOCK:
        _HEALTH_CACHE.clear()
        _LAST_OPT_OUT_BY_BG.clear()
        _CACHE_GEN += 1


def _sync_opt_out_cache_state(
    eff_bg: Path,
    *,
    opt_out: bool | None,
    resolved_opt_out: bool,
) -> None:
    """Invalidate per-bg_dir health cache entries whenever opt_out state changes."""
    global _CACHE_GEN
    bg_key = _resolve_bg_key(eff_bg)
    with _CACHE_LOCK:
        prev = _LAST_OPT_OUT_BY_BG.get(bg_key)
        changed = (prev is not None and prev != resolved_opt_out) or (
            opt_out is not None and any(k[0] == bg_key and k[1] != bool(opt_out) for k in _HEALTH_CACHE)
        )
        if changed:
            for k in [k for k in _HEALTH_CACHE if k[0] == bg_key]:
                del _HEALTH_CACHE[k]
            _CACHE_GEN += 1
        _LAST_OPT_OUT_BY_BG[bg_key] = resolved_opt_out


def get_github_version_info(
    force_refresh: bool = False,
    bg_dir: Path | None = None,
    opt_out: bool | None = None,
) -> dict[str, Any]:
    """Retrieve latest GitHub release/contributor info with 6h conditional ETag caching and opt-out."""
    eff_bg = bg_dir if bg_dir is not None else AGY_BG_DIR
    repo_root = resolve_source_repo_root(__file__)
    polled = poll_release_metadata(bg_dir=eff_bg, force_refresh=force_refresh, opt_out=opt_out, repo_root=repo_root)
    _sync_opt_out_cache_state(eff_bg, opt_out=opt_out, resolved_opt_out=bool(polled.get("opt_out", False)))
    remote_ver = polled.get("remote_version") or polled.get("latest_tag")
    update_available, behind_by = _compute_behind_by(__version__, remote_ver)
    latest_clean = str(remote_ver).strip().lstrip("vV") if remote_ver else None
    return {
        "ok": bool(polled.get("ok")),
        "repo": polled.get("repo", GITHUB_REPO),
        "installed_version": __version__,
        "latest_version": latest_clean,
        "remote_version": remote_ver,
        "latest_tag": polled.get("latest_tag"),
        "update_available": update_available,
        "behind_by": behind_by,
        "source": polled.get("source", ""),
        "status": polled.get("status", "offline"),
        "checked_at": polled.get("checked_at", time.time()),
        "release_notes": polled.get("release_notes", ""),
        "release_url": polled.get("release_url", ""),
        "published_at": polled.get("published_at", ""),
        "contributors": polled.get("contributors") or [],
        "etag": polled.get("etag", ""),
        "not_modified": bool(polled.get("not_modified", False)),
        "notes_source": polled.get("notes_source", "changelog_fallback"),
        "opt_out": bool(polled.get("opt_out", False)),
        "poll_interval_seconds": int(polled.get("poll_interval_seconds", RELEASE_POLL_INTERVAL_SECONDS)),
    }


def _get_git_dirty_files(repo_root: Path) -> set[str]:
    """Return set of dirty or untracked file paths from git status --porcelain."""
    dirty: set[str] = set()
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=3.0,
        )
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                if len(line) >= 4:
                    raw_path = line[3:].strip()
                    if " -> " in raw_path:
                        raw_path = raw_path.split(" -> ")[1].strip()
                    dirty.add(raw_path)
    except Exception:
        pass
    return dirty


def get_modular_hygiene_summary(pkg_dir: Path | None = None) -> dict[str, Any]:
    """Scan agy_nexus modules, host_bridge and web JS for <=500L target, 501-650L warning, >650L ceiling, and >100L functions."""
    if pkg_dir is None:
        pkg_dir = Path(__file__).resolve().parent
    src_root = resolve_source_repo_root(__file__)
    dirty_files = _get_git_dirty_files(src_root) if src_root is not None else set()

    modules: list[dict[str, Any]] = []
    compliant = warning = violations = total_lines = total_symbols = total_long_funcs = 0
    syntax_errors: dict[str, str] = {}

    web_root = (src_root / "web") if src_root is not None else resolve_package_resource_dir("web", __file__)
    scan_targets: list[tuple[Path, str, str]] = [
        (pkg_dir, "*.py", "src/agy_nexus/"),
        (web_root, "*.js", "web/"),
        (web_root / "v9", "*.js", "web/v9/"),
    ]
    if src_root is not None:
        scan_targets.append((src_root / "host_bridge", "*.py", "host_bridge/"))

    for dir_path, glob_pat, prefix in scan_targets:
        if not dir_path.is_dir():
            continue
        for src_file in sorted(dir_path.glob(glob_pat)):
            try:
                text = src_file.read_text(encoding="utf-8", errors="replace")
                ol = build_polyglot_outline(src_file, full_text=text, max_chars=2400)
            except Exception:
                ol = {"total_lines": 0, "symbol_count": 0, "long_functions": [], "summary": ""}

            line_count = int(ol.get("total_lines", 0))
            sym_count = int(ol.get("symbol_count", 0))
            long_fns = ol.get("long_functions") or []
            rel_name = f"{prefix}{src_file.name}"
            if ol.get("syntax_error"):
                syntax_errors[rel_name] = str(ol["syntax_error"])

            if line_count <= TARGET_FILE_LINES:
                status = "compliant"
                compliant += 1
            elif line_count <= HARD_MAX_FILE_LINES:
                status = "warning"
                warning += 1
            else:
                status = "violation"
                violations += 1

            is_dirty = any(d == rel_name or d.endswith("/" + src_file.name) for d in dirty_files)
            has_long_fns = len(long_fns) > 0
            is_watchlist = (line_count > TARGET_FILE_LINES) or has_long_fns or is_dirty or bool(ol.get("syntax_error"))

            total_lines += line_count
            total_symbols += sym_count
            total_long_funcs += len(long_fns)
            modules.append({
                "name": rel_name, "file_name": src_file.name, "dir_prefix": prefix,
                "lines": line_count, "symbols": sym_count, "long_functions": len(long_fns),
                "summary": ol.get("summary", ""), "status": status,
                "git_dirty": is_dirty, "is_watchlist": is_watchlist,
            })

    modules.sort(key=lambda m: m["lines"], reverse=True)
    watchlist_items = [m for m in modules if m.get("is_watchlist")]

    return {
        "target_lines": TARGET_FILE_LINES, "ceiling_lines": HARD_MAX_FILE_LINES,
        "total_modules": len(modules), "compliant_500": compliant,
        "warning_501_650": warning, "violations_over_650": violations,
        "compliant_300": compliant, "warning_301_400": warning, "violations_over_400": violations,
        "ceiling_pass": violations == 0, "total_lines": total_lines,
        "total_symbols": total_symbols, "long_functions_over_100": total_long_funcs,
        "syntax_errors": syntax_errors, "watchlist_and_exceptions": watchlist_items,
        "watchlist_count": len(watchlist_items), "modules": modules,
    }


def get_polyglot_health_summary(pkg_dir: Path | None = None) -> dict[str, Any]:
    """Summarize Polyglot incremental index health and Python syntax integrity."""
    if pkg_dir is None:
        pkg_dir = Path(__file__).resolve().parent
    src_root = resolve_source_repo_root(__file__)
    scanned_cnt = len(list(pkg_dir.glob("*.py"))) if pkg_dir.is_dir() else 0
    if src_root is None:
        hyg = get_modular_hygiene_summary(pkg_dir)
        errs = hyg.get("syntax_errors") or {}
        return {
            "clean": len(errs) == 0, "indexed_files": hyg.get("total_modules", 0),
            "scanned_files": scanned_cnt, "total_symbols": hyg.get("total_symbols", 0),
            "long_functions_over_100": hyg.get("long_functions_over_100", 0),
            "undefined_count": len(errs), "undefined_names": len(errs), "flagged_modules": len(errs),
            "details": {k: [v] for k, v in errs.items()}, "index_file": "",
        }
    ref = refresh_polyglot_index(src_root, force=False)
    idx_doc = ref["index"]
    files_map = idx_doc.get("files", {})
    syntax_errs = {k: [v["syntax_error"]] for k, v in files_map.items() if v.get("syntax_error")}
    long_fn_cnt = sum(len(v.get("long_functions") or []) for v in files_map.values())
    return {
        "clean": len(syntax_errs) == 0, "indexed_files": idx_doc.get("file_count", len(files_map)),
        "scanned_files": scanned_cnt, "total_symbols": idx_doc.get("total_symbols", 0),
        "long_functions_over_100": long_fn_cnt, "undefined_count": len(syntax_errs),
        "undefined_names": len(syntax_errs), "flagged_modules": len(syntax_errs),
        "details": syntax_errs, "index_file": ref["stats"].get("index_file", ""),
    }


def get_local_lsp_summary() -> dict[str, Any]:
    """Check availability of Serena local LSP binary and configuration."""
    serena_bin = shutil.which("serena")
    config_path = Path.home() / ".serena" / "serena_config.yml"
    config_exists = config_path.is_file()
    available = bool(serena_bin and config_exists)
    return {
        "engine": "serena", "available": available, "binary_path": serena_bin,
        "config_path": str(config_path) if config_exists else None, "config_exists": config_exists,
        "status": "ready" if available else ("missing_config" if serena_bin else "not_installed"),
    }


def _compute_code_health_summary(
    *,
    force_refresh: bool = False,
    bg_dir: Path | None = None,
    opt_out: bool | None = None,
) -> dict[str, Any]:
    """Compute uncached code health summary across version, hygiene, polyglot, and LSP."""
    now = time.time()
    gh_info = get_github_version_info(force_refresh=force_refresh, bg_dir=bg_dir, opt_out=opt_out)
    remote_ver = gh_info.get("remote_version") or gh_info.get("latest_tag")
    version_comp = compare_versions(__version__, remote_ver)
    version_comp.update({
        "repo": gh_info.get("repo", GITHUB_REPO),
        "checked_at": gh_info.get("checked_at", now),
        "installed_version": gh_info.get("installed_version", __version__),
        "latest_version": gh_info.get("latest_version"),
        "update_available": bool(gh_info.get("update_available", False)),
        "behind_by": int(gh_info.get("behind_by", 0)),
        "source": gh_info.get("source", ""),
        "release_notes": gh_info.get("release_notes", ""),
        "release_url": gh_info.get("release_url", ""),
        "published_at": gh_info.get("published_at", ""),
        "contributors": gh_info.get("contributors") or [],
        "not_modified": bool(gh_info.get("not_modified", False)),
        "notes_source": gh_info.get("notes_source", "changelog_fallback"),
        "opt_out": bool(gh_info.get("opt_out", False)),
        "poll_interval_seconds": int(gh_info.get("poll_interval_seconds", RELEASE_POLL_INTERVAL_SECONDS)),
    })

    mod_hyg = get_modular_hygiene_summary()
    poly_health = get_polyglot_health_summary()
    return {
        "version": version_comp,
        "modular_hygiene": mod_hyg,
        "polyglot_health": poly_health,
        "ast_integrity": poly_health,
        "local_lsp": get_local_lsp_summary(),
        "timestamp": now,
    }


def _store_health_cache(
    cache_key: tuple[str, bool | None, str],
    summary: dict[str, Any],
    *,
    expected_gen: int | None = None,
) -> None:
    """Store a deepcopy of summary in _HEALTH_CACHE under _CACHE_LOCK."""
    with _CACHE_LOCK:
        if expected_gen is not None and _CACHE_GEN != expected_gen:
            return
        _HEALTH_CACHE[cache_key] = (time.time(), copy.deepcopy(summary))


def get_code_health_summary(
    force_refresh: bool = False,
    bg_dir: Path | None = None,
    opt_out: bool | None = None,
) -> dict[str, Any]:
    """Aggregate package health status with 60s thread-safe RAM caching."""
    cache_key = _make_health_cache_key(bg_dir, opt_out)
    if not force_refresh:
        with _CACHE_LOCK:
            entry = _HEALTH_CACHE.get(cache_key)
            if entry is not None and (time.time() - entry[0]) < _CACHE_TTL:
                return copy.deepcopy(entry[1])

    summary = _compute_code_health_summary(force_refresh=force_refresh, bg_dir=bg_dir, opt_out=opt_out)
    _store_health_cache(cache_key, summary)
    return copy.deepcopy(summary)


def refresh_code_health_async(
    *,
    bg_dir: Path | None = None,
    opt_out: bool | None = None,
    force_refresh: bool = False,
) -> bool:
    """Trigger a single-flight background thread refresh of _HEALTH_CACHE for the given key."""
    cache_key = _make_health_cache_key(bg_dir, opt_out)
    with _CACHE_LOCK:
        if cache_key in _REFRESH_IN_FLIGHT:
            return False
        _REFRESH_IN_FLIGHT.add(cache_key)
        start_gen = _CACHE_GEN

    def _worker() -> None:
        try:
            summary = _compute_code_health_summary(force_refresh=force_refresh, bg_dir=bg_dir, opt_out=opt_out)
            _store_health_cache(cache_key, summary, expected_gen=start_gen)
        except Exception:
            pass
        finally:
            with _CACHE_LOCK:
                _REFRESH_IN_FLIGHT.discard(cache_key)

    try:
        thread = threading.Thread(target=_worker, name="agy-code-health-refresh", daemon=True)
        thread.start()
        return True
    except Exception:
        with _CACHE_LOCK:
            _REFRESH_IN_FLIGHT.discard(cache_key)
        return False


def get_code_health_summary_cached(
    *,
    force_refresh: bool = False,
    bg_dir: Path | None = None,
    opt_out: bool | None = None,
    max_stale_s: float = BACKGROUND_HEALTH_TTL,
    allow_stale: bool = True,
) -> dict[str, Any]:
    """Return cached code health fast; refresh stale entries async in background when allow_stale=True."""
    cache_key = _make_health_cache_key(bg_dir, opt_out)
    if not force_refresh:
        stale_entry: dict[str, Any] | None = None
        with _CACHE_LOCK:
            entry = _HEALTH_CACHE.get(cache_key)
            if entry is not None:
                if (time.time() - entry[0]) < max_stale_s:
                    return copy.deepcopy(entry[1])
                if allow_stale:
                    stale_entry = copy.deepcopy(entry[1])
        if stale_entry is not None:
            refresh_code_health_async(bg_dir=bg_dir, opt_out=opt_out, force_refresh=False)
            return stale_entry

    summary = _compute_code_health_summary(force_refresh=force_refresh, bg_dir=bg_dir, opt_out=opt_out)
    _store_health_cache(cache_key, summary)
    return copy.deepcopy(summary)


def build_code_health_summary(
    force_refresh: bool = False,
    bg_dir: Path | None = None,
    opt_out: bool | None = None,
) -> dict[str, Any]:
    """Alias for get_code_health_summary supporting explicit bg_dir and opt_out parameters."""
    return get_code_health_summary(force_refresh=force_refresh, bg_dir=bg_dir, opt_out=opt_out)
