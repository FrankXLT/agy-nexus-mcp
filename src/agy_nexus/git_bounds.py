"""Git authored-bounds computation and path exclusion helpers for v4.8A."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
from typing import Any

_SHA40_RE = re.compile(r"^[0-9a-fA-F]{40}$")

_EXCLUDED_DIR_PREFIXES: tuple[str, ...] = (
    "build/gh-pages/",
    "gh-pages/",
    "docs/demo/",
    "docs/build/",
)

_EXCLUDED_EXACT_PATHS: frozenset[str] = frozenset(
    {
        "web/demo_snapshot.js",
        "web/site/search-index.json",
        "web/site/docs_data.js",
        "docs/search-index.json",
        "docs/docs_data.js",
        "search-index.json",
        "docs_data.js",
        "bundle_manifest.json",
    }
)

_EXCLUDED_EXTENSIONS: tuple[str, ...] = (".min.js", ".min.css", ".map", ".lock")

_LOCKFILE_BASENAMES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "uv.lock",
        "poetry.lock",
        "Cargo.lock",
        "composer.lock",
        "Gemfile.lock",
    }
)


def is_excluded_git_bounds_path(rel_path: str) -> bool:
    """Return True if a repo-relative path is a generated bundle, export, or lockfile."""
    norm = (rel_path or "").replace("\\", "/").strip()
    norm = re.sub(r"^(?:\./)+", "", norm).lstrip("/")
    norm = re.sub(r"/+", "/", norm)
    if not norm:
        return False

    parts = norm.split("/")
    if "dist" in parts[:-1]:
        return True
    if any(norm.startswith(prefix) for prefix in _EXCLUDED_DIR_PREFIXES):
        return True
    if norm in _EXCLUDED_EXACT_PATHS:
        return True

    basename = parts[-1]
    if basename in {"bundle_manifest.json", "demo_snapshot.js", "search-index.json", "docs_data.js"} or basename in _LOCKFILE_BASENAMES:
        return True
    return norm.lower().endswith(_EXCLUDED_EXTENSIONS)


def capture_head_sha(workspace_path: str, timeout: float = 3.0) -> str:
    """Capture the 40-char HEAD SHA for workspace_path, or '' on error/non-git dir."""
    if not workspace_path:
        return ""
    try:
        ws = Path(workspace_path)
        if not ws.is_dir():
            return ""
        proc = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", str(ws), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""

    if proc.returncode != 0:
        return ""
    sha = proc.stdout.strip()
    return sha if _SHA40_RE.fullmatch(sha) else ""


def _run_git_numstat(ws: Path, diff_args: list[str], timeout: float) -> str | None:
    """Execute git diff --numstat -z and decode stdout safely, returning None on failure."""
    try:
        proc = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", str(ws), "diff", "--numstat", "-z", *diff_args],
            capture_output=True,
            text=False,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.decode("utf-8", errors="replace")


def _parse_numstat_z(raw: str) -> tuple[int, int, int, int]:
    """Parse NUL-delimited git diff --numstat -z output into authored line/file totals."""
    authored_added = 0
    authored_deleted = 0
    excluded_files = 0
    included_files = 0

    tokens = raw.split("\0")
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if not tok:
            i += 1
            continue
        parts = tok.split("\t", 2)
        if len(parts) != 3:
            i += 1
            continue
        add_s, del_s, path_part = parts
        if path_part == "":
            if i + 2 >= n:
                break
            rel_path = tokens[i + 2] or tokens[i + 1]
            i += 3
        else:
            rel_path = path_part
            i += 1

        if is_excluded_git_bounds_path(rel_path):
            excluded_files += 1
            continue
        if add_s == "-" or del_s == "-":
            continue
        try:
            added = int(add_s)
            deleted = int(del_s)
        except ValueError:
            continue
        authored_added += added
        authored_deleted += deleted
        included_files += 1

    return authored_added, authored_deleted, excluded_files, included_files


def _bounds_result(
    head_sha_before: str,
    head_sha_after: str,
    diff_mode: str,
    counts: tuple[int, int, int, int] = (0, 0, 0, 0),
) -> dict[str, Any]:
    """Build a standardized authored git bounds response dict."""
    added, deleted, excluded, included = counts
    return {
        "head_sha_before": head_sha_before,
        "head_sha_after": head_sha_after,
        "authored_added": added,
        "authored_deleted": deleted,
        "excluded_files": excluded,
        "included_files": included,
        "diff_mode": diff_mode,
    }


def compute_authored_git_bounds(
    workspace_path: str,
    head_sha_before: str = "",
    head_sha_after: str = "",
    include_uncommitted: bool = True,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Compute authored line and file diff bounds excluding generated bundles and lockfiles."""
    sha_before = (head_sha_before or "").strip()
    sha_after = (head_sha_after or "").strip()
    if (sha_before and not _SHA40_RE.fullmatch(sha_before)) or (sha_after and not _SHA40_RE.fullmatch(sha_after)):
        return _bounds_result(sha_before, sha_after, "unavailable")
    if not workspace_path:
        return _bounds_result(sha_before, sha_after, "unavailable")

    try:
        ws = Path(workspace_path)
        is_dir = ws.is_dir()
    except OSError:
        return _bounds_result(sha_before, sha_after, "unavailable")
    if not is_dir:
        return _bounds_result(sha_before, sha_after, "unavailable")

    if not sha_after:
        sha_after = capture_head_sha(str(ws), timeout=min(timeout, 3.0))
    if not sha_after or not _SHA40_RE.fullmatch(sha_after):
        return _bounds_result(sha_before, "", "unavailable")

    if sha_before and sha_before != sha_after:
        raw = _run_git_numstat(ws, [sha_before, sha_after, "--"], timeout=timeout)
        if raw is None:
            return _bounds_result(sha_before, sha_after, "unavailable")
        return _bounds_result(sha_before, sha_after, "commit_range", _parse_numstat_z(raw))

    if not include_uncommitted:
        return _bounds_result(sha_before, sha_after, "unchanged")

    raw = _run_git_numstat(ws, [sha_after, "--"], timeout=timeout)
    if raw is None:
        return _bounds_result(sha_before, sha_after, "unavailable")
    if not raw:
        return _bounds_result(sha_before, sha_after, "unchanged")
    return _bounds_result(sha_before, sha_after, "working_tree", _parse_numstat_z(raw))


def normalize_gotchas(raw: str, max_lines: int = 3, max_line_chars: int = 220) -> str:
    """Normalize gotcha notes to at most max_lines non-blank trimmed lines."""
    if not raw or max_lines <= 0 or max_line_chars <= 0:
        return ""
    lines: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        lines.append(stripped[:max_line_chars])
        if len(lines) >= max_lines:
            break
    return "\n".join(lines)
