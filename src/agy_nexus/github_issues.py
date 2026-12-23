#!/usr/bin/env python3
"""agy_nexus.github_issues — Version-Scoped Known Issues, Community Pulse & Visual Issue Relay."""
from __future__ import annotations

import base64, hashlib, html, ipaddress, json, os, re, subprocess, tempfile, time
import urllib.error, urllib.parse, urllib.request
from pathlib import Path
from typing import Any

from . import __version__, release_poller
from .file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600
from .release_poller import GITHUB_OWNER_REPO, _NoRedirect, _sanitize_etag, _sanitize_release_url, sanitize_release_text

__all__ = [
    "CACHE_TTL_SECONDS", "get_issues_cache_path", "get_attachments_dir", "derive_known_status", "derive_my_status",
    "extract_workaround", "matches_installed_version", "fetch_known_issues", "fetch_my_issues", "fetch_community_pulse",
    "validate_and_decode_png", "upload_issue_screenshot", "submit_github_issue", "read_attachment_png",
]

CACHE_TTL_SECONDS, _MAX_CACHE_BYTES, _MIN_PNG_BYTES, _MAX_PNG_BYTES = 300, 1_048_576, 16, 4 * 1024 * 1024
_PNG_HEADER, _STDLIB_URLOPEN = b"\x89PNG\r\n\x1a\n", urllib.request.urlopen
_REPO_RE = re.compile(r"^(?!\.{1,2}/)[A-Za-z0-9._-]+/(?!\.{1,2}$)[A-Za-z0-9._-]+$")
_LOGIN_RE = re.compile(r"^(?!\.{1,2}$)[A-Za-z0-9._-]{1,64}$")
_ATTACHMENT_NAME_RE = re.compile(r"^[a-f0-9]{16,64}\.png$")
_GIST_ID_RE = re.compile(r"^[a-fA-F0-9]{8,64}$")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_FIXED_LABELS = frozenset({"fixed-in-next-release", "fixed in next release", "fixed-next-release", "next-release", "fix-merged", "fixed", "resolved", "completed"})
_WIP_LABELS = frozenset({"in-progress", "in progress", "wip", "fix-in-progress", "working", "assigned"})
_TRIAGED_LABELS = frozenset({"triaged", "confirmed", "accepted", "known-issue", "in-progress", "in progress", "acknowledged", "verified"})
_EXCLUDED_LABELS = frozenset({"wontfix", "invalid", "duplicate", "not-a-bug", "spam"})


def _data_dir() -> Path:
    if val := os.getenv("AGY_DATA_DIR", "").strip():
        return Path(val).expanduser()
    try:
        from agy_nexus import config
        return Path(config.AGY_DATA_DIR).expanduser()
    except Exception:
        return Path.home() / ".gemini/antigravity"


def get_issues_cache_path() -> Path:
    """Return configured path for the GitHub issues/pulse JSON cache."""
    override = os.getenv("AGY_GITHUB_ISSUES_CACHE_FILE", "").strip()
    return Path(override).expanduser() if override else (_data_dir() / "github_issues_cache.json")


def get_attachments_dir() -> Path:
    """Return configured directory for relayed PNG issue screenshots."""
    override = os.getenv("AGY_GITHUB_ATTACHMENTS_DIR", "").strip()
    return Path(override).expanduser() if override else (_data_dir() / "issue_attachments")


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(target.parent, 0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    tmp_p = Path(tmp_name)
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_p, target)
        os.chmod(target, 0o600)
    finally:
        if tmp_p.exists():
            tmp_p.unlink(missing_ok=True)


def _cache_op(section: str, key: str, value: dict[str, Any] | None = None) -> dict[str, Any]:
    path = get_issues_cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(path.parent, 0o700)
        fd = os.open(path.with_suffix(path.suffix + ".lock"), os.O_CREAT | os.O_RDWR, 0o600)
        safe_fchmod_600(fd)
        with os.fdopen(fd, "r+", encoding="utf-8") as lfh:
            flock(lfh.fileno(), LOCK_EX if value is not None else LOCK_SH)
            try:
                raw = path.read_text(encoding="utf-8") if (path.is_file() and not path.is_symlink() and path.stat().st_size <= _MAX_CACHE_BYTES) else "{}"
                root = json.loads(raw)
                root = root if isinstance(root, dict) else {}
                if value is None:
                    sec = root.get(section)
                    return sec[key] if isinstance(sec, dict) and isinstance(sec.get(key), dict) else {}
                root.setdefault(section, {})
                if not isinstance(root[section], dict):
                    root[section] = {}
                root[section][key] = value
                _atomic_write_bytes(path, (json.dumps(root, indent=2) + "\n").encode("utf-8"))
                return value
            finally:
                flock(lfh.fileno(), LOCK_UN)
    except Exception:
        return {}


def _validate_repo(repo: str) -> str:
    eff = str(repo or "").strip() or GITHUB_OWNER_REPO
    if not _REPO_RE.fullmatch(eff) or any(part in {"", ".", ".."} for part in eff.split("/")):
        raise ValueError(f"Invalid GitHub repository slug: {eff!r}")
    return eff


def _sanitize_issue_body(raw: Any, max_len: int = 16000) -> str:
    if not raw:
        return ""
    text = _CTRL_RE.sub("", str(raw).replace("\r\n", "\n").replace("\r", "\n"))
    text = re.sub(r"(?is)<\s*(script|style)\b[^>]*>.*?<\s*/\s*\1\s*>", "", text)
    text = re.sub(r"<[^>]+>", "", html.unescape(text))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"(?i)\b(?:javascript|data|vbscript)\s*:", "", text)).strip()[:max_len]


def _is_public_https_url(raw_url: str) -> str | None:
    url = str(raw_url or "").strip()
    p = urllib.parse.urlsplit(url) if url and not any(ch.isspace() or ord(ch) < 32 for ch in url) else None
    if not p or p.scheme.lower() != "https" or not p.hostname or "@" in p.netloc or p.query or p.fragment:
        return None
    host = p.hostname.strip("[]").lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal", ".localhost")):
        return None
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip in _CGNAT_NET:
            return None
    except ValueError:
        if "." not in host:
            return None
    return f"https://{p.netloc}{p.path.rstrip('/')}"


def _http_request_json(url: str, *, method: str = "GET", payload: dict[str, Any] | None = None, etag: str = "", pat_token: str | None = None, timeout: float = 5.0, opener_fn: Any = None) -> tuple[int, dict[str, str], Any]:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() not in {"api.github.com", "github.com"}:
        raise ValueError(f"Disallowed GitHub endpoint URL: {url!r}")
    headers = {"User-Agent": "agy-nexus-mcp", "Accept": "application/vnd.github+json"}
    if etag:
        headers["If-None-Match"] = _sanitize_etag(etag)
    if token := str(pat_token or "").strip():
        headers["Authorization"] = f"Bearer {token}"
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data_bytes is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        if opener_fn is not None:
            try:
                ctx = opener_fn(req, timeout=timeout)
            except TypeError:
                ctx = opener_fn(req)
        else:
            ctx = urllib.request.urlopen(req, timeout=timeout) if urllib.request.urlopen is not _STDLIB_URLOPEN else urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout)
        with ctx as resp:
            status = int(getattr(resp, "status", 200) or 200)
            hdrs = {str(k).lower(): str(v) for k, v in (getattr(resp, "headers", None) or {}).items()}
            if status == 304:
                return 304, hdrs, None
            if status >= 400:
                raise urllib.error.HTTPError(url, status, f"HTTP {status}", hdrs, None)
            raw = resp.read(_MAX_CACHE_BYTES)
            return status, hdrs, json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return 304, {str(k).lower(): str(v) for k, v in (exc.headers or {}).items()}, None
        raise


def _cached_fetch_list(section: str, key: str, url: str, *, pat_token: str | None, force: bool, opener_fn: Any, transform_fn: Any) -> tuple[list[dict[str, Any]], str, bool, bool, float]:
    now, cached = time.time(), _cache_op(section, key)
    cached_ts, cached_items = float(cached.get("fetched_at") or 0.0), (cached.get("items") if isinstance(cached.get("items"), list) else [])
    if not force and cached_items and 0 <= (now - cached_ts) < CACHE_TTL_SECONDS:
        return cached_items, "cache", False, False, cached_ts
    etag = _sanitize_etag(cached.get("etag"))
    try:
        status, hdrs, data = _http_request_json(url, etag=etag, pat_token=pat_token, opener_fn=opener_fn)
        new_etag = _sanitize_etag(hdrs.get("etag")) or etag
        if status == 304:
            _cache_op(section, key, {"etag": new_etag, "fetched_at": now, "items": cached_items})
            return cached_items, "cache", False, False, now
        if status == 200 and isinstance(data, list):
            items = transform_fn(data)
            _cache_op(section, key, {"etag": new_etag, "fetched_at": now, "items": items})
            return items, "github", False, False, now
    except urllib.error.HTTPError as exc:
        hdrs = {str(k).lower(): str(v) for k, v in (exc.headers or {}).items()}
        rl = exc.code in (403, 429) or (exc.code == 403 and hdrs.get("x-ratelimit-remaining") == "0")
        return (cached_items, "cache", True, rl, cached_ts) if cached_items else ([], "offline_empty", True, rl, now)
    except Exception:
        pass
    return (cached_items, "cache", True, False, cached_ts) if cached_items else ([], "offline_empty", True, False, now)


def _is_pr(issue: dict[str, Any]) -> bool:
    return issue.get("pull_request") not in (None, False)


def _extract_label_names(issue: dict[str, Any]) -> list[str]:
    return [c for c in (sanitize_release_text(lb.get("name") if isinstance(lb, dict) else lb, max_len=50) for lb in (issue.get("labels") or [])) if c][:12]


def derive_known_status(issue: dict[str, Any]) -> str:
    """Return 'Fixed in Next Release' | 'In Progress' | 'Open' for a known issue."""
    labels = {lb.lower() for lb in _extract_label_names(issue)}
    state, reason = str(issue.get("state") or "").strip().lower(), str(issue.get("state_reason") or "").strip().lower()
    if (labels & _FIXED_LABELS) or (state == "closed" and reason != "not_planned"):
        return "Fixed in Next Release"
    if (labels & _WIP_LABELS) or bool(issue.get("assignee")) or bool(issue.get("assignees")) or _is_pr(issue):
        return "In Progress"
    return "Open"


def derive_my_status(issue: dict[str, Any]) -> str:
    """Return 'Fixed' | 'Triaged' | 'Open' for a user-submitted issue."""
    labels, state = {lb.lower() for lb in _extract_label_names(issue)}, str(issue.get("state") or "").strip().lower()
    if state == "closed" or (labels & _FIXED_LABELS):
        return "Fixed"
    if (labels & _TRIAGED_LABELS) or any(lb.startswith(("priority:", "status:", "triage")) for lb in labels) or bool(issue.get("assignee")) or bool(issue.get("assignees")):
        return "Triaged"
    return "Open"


def extract_workaround(body: Any) -> str:
    """Safely extract a concise 1-line sanitized workaround (<= 140 chars) or safe fallback note."""
    raw = str(body or "")
    if not raw.strip():
        return ""
    snippet, lines = "", raw.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    for idx, ln in enumerate(lines):
        if m_inline := re.match(r"^\s*(?:[-*]\s*)?(?:\*\*)?(?:Workaround|Mitigation)(?:\*\*)?\s*:\s*(.+)$", ln, re.IGNORECASE):
            snippet = m_inline.group(1).strip()
            break
        if re.match(r"^\s*(?:#{1,6}\s+|\*\*)(?:Workaround|Mitigation)(?:\*\*)?\s*$", ln, re.IGNORECASE):
            collected = []
            for sub in lines[idx + 1 :]:
                if not (s := sub.strip()):
                    if collected:
                        break
                    continue
                if s.startswith(("#", "---")):
                    break
                collected.append(s)
            snippet = " ".join(collected)
            break
    if not snippet or snippet.lower() in {"none", "n/a", "na", "tbd"}:
        return "No workaround documented yet."
    cleaned = sanitize_release_text(re.sub(r"\s+", " ", snippet).strip(), max_len=140)
    return re.sub(r"\s+", " ", cleaned).strip() or "No workaround documented yet."


def _semver_tuple(ver: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", str(ver or "").lstrip("vV"))[:3])


def matches_installed_version(issue: dict[str, Any], version: str) -> bool:
    """Return True when issue (excluding PRs) matches installed version or open triaged bugs."""
    if not isinstance(issue, dict) or _is_pr(issue):
        return False
    labels = {lb.lower() for lb in _extract_label_names(issue)}
    if labels & _EXCLUDED_LABELS:
        return False
    clean_ver = str(version or "").strip().lstrip("vV")
    sem = _semver_tuple(clean_ver)
    minor_str = f"{sem[0]}.{sem[1]}" if len(sem) >= 2 else ""
    patch_str = f"{sem[0]}.{sem[1]}.{sem[2]}" if len(sem) >= 3 else clean_ver
    other_ver_label = False
    for lb in labels:
        if lb.startswith(("fixed-in:", "resolved-in:")) and sem and (fsem := _semver_tuple(lb.split(":", 1)[1])) and fsem <= sem:
            return False
        if m_lb := re.match(r"^(?:affects:|version:)?v?(\d+\.\d+(?:\.\d+|\.x)?)$", lb):
            if m_lb.group(1) in (patch_str, minor_str, f"{minor_str}.x"):
                return True
            other_ver_label = True
    if other_ver_label:
        return False
    if "known-issue" in labels:
        return True
    haystack = f"{issue.get('title') or ''}\n{issue.get('body') or ''}"
    if patch_str and re.search(rf"(?<![0-9.])v?{re.escape(patch_str)}(?![0-9])", haystack):
        return True
    if minor_str and re.search(rf"(?<![0-9.])v?{re.escape(minor_str)}\.x(?![0-9a-zA-Z])", haystack, re.IGNORECASE):
        return True
    return str(issue.get("state") or "").strip().lower() == "open" and "triaged" in labels and not (labels & {"enhancement", "question", "documentation"})


def fetch_known_issues(version: str = "", repo: str = "", pat_token: str | None = None, force: bool = False, opener_fn: Any = None) -> dict[str, Any]:
    """Fetch version-scoped known issues with 300s TTL + ETag caching."""
    eff_ver, eff_repo = str(version or "").strip() or __version__, _validate_repo(repo)
    url = f"https://api.github.com/repos/{eff_repo}/issues?state=all&per_page=50&sort=updated&direction=desc"

    def _compact(it: dict[str, Any]) -> dict[str, Any]:
        login = str((it.get("user") or {}).get("login") or "").strip() if isinstance(it.get("user"), dict) else ""
        return {
            "number": int(it.get("number") or 0), "title": sanitize_release_text(it.get("title"), max_len=200),
            "body": _sanitize_issue_body(it.get("body"), max_len=4000), "state": "closed" if str(it.get("state") or "").lower() == "closed" else "open",
            "state_reason": sanitize_release_text(it.get("state_reason"), max_len=40).lower(), "labels": _extract_label_names(it),
            "html_url": _sanitize_release_url(it.get("html_url")), "comments": max(0, int(it.get("comments") or 0)),
            "updated_at": sanitize_release_text(it.get("updated_at"), max_len=64), "created_at": sanitize_release_text(it.get("created_at"), max_len=64),
            "author": login if _LOGIN_RE.fullmatch(login) else sanitize_release_text(login, max_len=64),
            "assignee": bool(it.get("assignee") or it.get("assignees")), "pull_request": _is_pr(it),
        }

    raw_list, src, stale, rl, ts = _cached_fetch_list("known_issues", eff_repo, url, pat_token=pat_token, force=force, opener_fn=opener_fn, transform_fn=lambda d: [_compact(it) for it in d if isinstance(it, dict)])
    items = [{
        "number": it["number"], "title": it["title"], "status": derive_known_status(it), "state": it["state"],
        "workaround": extract_workaround(it.get("body")), "html_url": it["html_url"], "labels": it["labels"],
        "comments": it["comments"], "updated_at": it["updated_at"], "created_at": it["created_at"], "author": it["author"],
    } for it in raw_list if matches_installed_version(it, eff_ver)]
    return {"version": eff_ver, "repo": eff_repo, "items": items, "total": len(items), "source": src, "stale": stale, "rate_limited": rl, "fetched_at": ts}


def fetch_my_issues(login: str, repo: str = "", pat_token: str | None = None, force: bool = False, opener_fn: Any = None) -> dict[str, Any]:
    """Fetch issues created by the connected GitHub user with 300s TTL + ETag caching."""
    eff_repo, clean_login = _validate_repo(repo), str(login or "").strip().lstrip("@")
    if not clean_login or not _LOGIN_RE.fullmatch(clean_login):
        return {"connected": False, "login": "", "repo": eff_repo, "items": [], "total": 0, "source": "offline_empty", "stale": False, "fetched_at": time.time()}
    url = f"https://api.github.com/repos/{eff_repo}/issues?creator={urllib.parse.quote(clean_login, safe='')}&state=all&per_page=30&sort=updated&direction=desc"
    items, src, stale, _rl, ts = _cached_fetch_list(
        "my_issues", f"{eff_repo}::{clean_login.lower()}", url, pat_token=pat_token, force=force, opener_fn=opener_fn,
        transform_fn=lambda d: [{
            "number": int(it.get("number") or 0), "title": sanitize_release_text(it.get("title"), max_len=200),
            "status": derive_my_status(it), "state": "closed" if str(it.get("state") or "").lower() == "closed" else "open",
            "html_url": _sanitize_release_url(it.get("html_url")), "comments": max(0, int(it.get("comments") or 0)),
            "updated_at": sanitize_release_text(it.get("updated_at"), max_len=64), "created_at": sanitize_release_text(it.get("created_at"), max_len=64),
        } for it in d if isinstance(it, dict) and not _is_pr(it)],
    )
    return {"connected": True, "login": clean_login, "repo": eff_repo, "items": items, "total": len(items), "source": src, "stale": stale, "fetched_at": ts}


def fetch_community_pulse(current_version: str = "", repo: str = "", pat_token: str | None = None, force: bool = False, opener_fn: Any = None) -> dict[str, Any]:
    """Merge release status, pinned/announcement issues, and recent releases into a live pulse feed."""
    eff_ver, eff_repo = str(current_version or "").strip() or __version__, _validate_repo(repo)
    if callable(summary_fn := getattr(release_poller, "get_release_status_summary", None)):
        try:
            rel_summary = dict(summary_fn(current_version=eff_ver, force=force) or {})
        except TypeError:
            rel_summary = dict(summary_fn() or {})
    else:
        bg_dir = Path(os.getenv("AGY_BG_DIR") or (_data_dir() / "sidecar_data/ag-bridge-bg")).expanduser()
        rel_summary = dict(release_poller.poll_release_metadata(bg_dir=bg_dir, force_refresh=force) or {})
        rel_summary.setdefault("installed_version", eff_ver)
        tag = str(rel_summary.get("remote_version") or rel_summary.get("latest_tag") or "").strip()
        rel_summary.setdefault("latest_version", tag.lstrip("vV") if tag else None)
    ann_url = f"https://api.github.com/repos/{eff_repo}/issues?labels=announcement,community-pulse,pinned&state=open&per_page=10&sort=updated&direction=desc"
    rel_url = f"https://api.github.com/repos/{eff_repo}/releases?per_page=3"
    ann_items, ann_src, ann_stale, _, ts_a = _cached_fetch_list("pulse_ann", eff_repo, ann_url, pat_token=pat_token, force=force, opener_fn=opener_fn, transform_fn=lambda d: [{
        "id": f"issue-{int(it.get('number') or 0)}", "kind": "announcement", "badge": "Pinned",
        "title": sanitize_release_text(it.get("title"), max_len=160), "summary": sanitize_release_text(it.get("body"), max_len=240),
        "url": _sanitize_release_url(it.get("html_url")), "published_at": sanitize_release_text(it.get("updated_at") or it.get("created_at"), max_len=64),
    } for it in d if isinstance(it, dict) and not _is_pr(it)])
    rel_items, rel_src, rel_stale, _, ts_r = _cached_fetch_list("pulse_rel", eff_repo, rel_url, pat_token=pat_token, force=force, opener_fn=opener_fn, transform_fn=lambda d: [{
        "id": f"release-{sanitize_release_text(r.get('tag_name') or '', max_len=40) or i}", "kind": "release",
        "badge": sanitize_release_text(r.get("tag_name") or "", max_len=40) or "Release",
        "title": sanitize_release_text(r.get("name") or r.get("tag_name") or "Release", max_len=160),
        "summary": sanitize_release_text(r.get("body"), max_len=240), "url": _sanitize_release_url(r.get("html_url")),
        "published_at": sanitize_release_text(r.get("published_at") or r.get("created_at"), max_len=64),
    } for i, r in enumerate(d[:3]) if isinstance(r, dict)])
    items = ann_items + rel_items
    if not items and rel_summary.get("release_notes"):
        tag = sanitize_release_text(rel_summary.get("latest_tag") or f"v{eff_ver}", max_len=40)
        items = [{"id": f"release-{tag}", "kind": "release", "badge": tag, "title": f"AGY-Nexus {tag}", "summary": sanitize_release_text(rel_summary.get("release_notes"), max_len=240), "url": _sanitize_release_url(rel_summary.get("release_url")), "published_at": sanitize_release_text(rel_summary.get("published_at"), max_len=64)}]
    if not ann_items and not rel_items:
        base_url = f"https://github.com/{eff_repo}"
        items = items + [
            {"id": "pulse-530", "kind": "roadmap", "badge": "v5.3", "title": "v5.3 Roadmap: OAW GitHub Identity & Visual Issue Tagging", "summary": "In-drawer GitHub identity, redacted screen capture markup, and version-scoped issue tracking.", "url": f"{base_url}/releases", "published_at": ""},
            {"id": "pulse-540", "kind": "roadmap", "badge": "v5.4", "title": "v5.4 Roadmap: Live Git Tree Integration Inside Overwatch Workspaces", "summary": "Native branch and linked worktree switching, commit lineage inspection, staged vs. modified and untracked file trees, and clean inline diffs alongside documents and visual captures.", "url": f"{base_url}/releases", "published_at": ""},
        ]
    return {"release": rel_summary, "items": items, "source": "github" if ("github" in (ann_src, rel_src)) else "cache", "stale": bool(ann_stale and rel_stale), "fetched_at": max(ts_a, ts_r)}


def validate_and_decode_png(image_base64: str) -> bytes:
    """Decode base64 PNG payload, enforcing bounds [16B, 4MiB] and exact PNG magic header."""
    if not isinstance(image_base64, str) or not image_base64.strip():
        raise ValueError("Empty PNG base64 payload")
    payload = image_base64.strip()
    if payload.lower().startswith("data:"):
        prefix, _, rest = payload.partition(",")
        if prefix.lower() != "data:image/png;base64" or not rest:
            raise ValueError("Unsupported image data URI; expected data:image/png;base64,...")
        payload = rest.strip()
    if len(payload) > 6_000_000:
        raise ValueError("Encoded PNG payload exceeds maximum allowed size")
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64 PNG data") from exc
    if not (_MIN_PNG_BYTES <= len(raw) <= _MAX_PNG_BYTES) or raw[:8] != _PNG_HEADER:
        raise ValueError("Decoded payload is not a valid PNG within [16B, 4MiB]")
    return raw


def _upload_via_gist(png_bytes: bytes, pat_token: str, description: str, opener_fn: Any) -> dict[str, Any] | None:
    desc = sanitize_release_text(description, max_len=140) or "AGY-Nexus Visual Issue Capture"
    status, _hdrs, data = _http_request_json(
        "https://api.github.com/gists", method="POST", pat_token=pat_token, timeout=8.0, opener_fn=opener_fn,
        payload={"description": desc, "public": False, "files": {"capture.md": {"content": "Visual issue capture uploaded by AGY-Nexus."}}},
    )
    if status not in (200, 201) or not isinstance(data, dict):
        return None
    gist_id, push_url = str(data.get("id") or "").strip(), str(data.get("git_push_url") or "").strip()
    owner = str((data.get("owner") or {}).get("login") or "").strip() if isinstance(data.get("owner"), dict) else ""
    if not (_GIST_ID_RE.fullmatch(gist_id) and _LOGIN_RE.fullmatch(owner) and push_url.startswith("https://gist.github.com/")):
        return None
    with tempfile.TemporaryDirectory(prefix="agy_gist_") as tmp_dir:
        askpass = Path(tmp_dir) / "askpass.sh"
        askpass.write_text('#!/bin/sh\ncase "$1" in\n  *Username*|*username*) printf "%s\\n" "x-access-token" ;;\n  *) printf "%s\\n" "$AGY_GIT_PASS" ;;\nesac\n', encoding="utf-8")
        os.chmod(askpass, 0o700)
        env = {**os.environ, "GIT_ASKPASS": str(askpass), "AGY_GIT_PASS": pat_token, "GIT_TERMINAL_PROMPT": "0"}
        repo_dir = Path(tmp_dir) / "gist_repo"
        subprocess.run(["git", "clone", push_url, str(repo_dir)], env=env, check=True, capture_output=True, text=True, timeout=20)
        repo_dir.mkdir(parents=True, exist_ok=True)
        (repo_dir / "capture.png").write_bytes(png_bytes)
        for cmd in (["config", "user.name", "agy-nexus"], ["config", "user.email", "noreply@users.noreply.github.com"], ["add", "capture.png"], ["commit", "-m", "Add visual capture"], ["push"]):
            subprocess.run(["git", "-C", str(repo_dir), *cmd], env=env, check=True, capture_output=True, text=True, timeout=20)
    return {"uploaded": True, "method": "gist", "image_url": f"https://gist.githubusercontent.com/{owner}/{gist_id}/raw/capture.png"}


def upload_issue_screenshot(png_bytes: bytes, *, pat_token: str | None = None, repo: str = "", overwatch_url: str = "", description: str = "AGY-Nexus Visual Issue Capture", opener_fn: Any = None) -> dict[str, Any]:
    """Upload validated PNG via secret GitHub Gist or public HTTPS Overwatch attachment relay."""
    if not isinstance(png_bytes, (bytes, bytearray)) or not (_MIN_PNG_BYTES <= len(png_bytes) <= _MAX_PNG_BYTES) or bytes(png_bytes[:8]) != _PNG_HEADER:
        raise ValueError("Invalid PNG byte payload")
    raw_bytes, _ = bytes(png_bytes), (_validate_repo(repo) if repo else GITHUB_OWNER_REPO)
    token, gist_reason = str(pat_token or "").strip(), ""
    if token:
        try:
            if (res := _upload_via_gist(raw_bytes, token, description, opener_fn)) is not None:
                return res
            gist_reason = "Gist upload did not complete"
        except Exception:
            gist_reason = "Gist upload failed; verify PAT gist scope or network"
    if public_base := _is_public_https_url(overwatch_url):
        filename = f"{hashlib.sha256(raw_bytes).hexdigest()[:24]}.png"
        _atomic_write_bytes(get_attachments_dir() / filename, raw_bytes)
        return {"uploaded": True, "method": "relay", "image_url": f"{public_base}/web/api/github/attachments/{filename}"}
    return {"uploaded": False, "method": "offline_fallback", "reason": gist_reason or "No GitHub PAT or public HTTPS Overwatch URL available for screenshot upload."}


def read_attachment_png(filename: str) -> bytes | None:
    """Safely read a validated PNG attachment from the attachment directory."""
    if not isinstance(filename, str) or not _ATTACHMENT_NAME_RE.fullmatch(filename):
        return None
    att_dir = get_attachments_dir().resolve()
    target = att_dir / filename
    try:
        if target.is_symlink() or not target.is_file():
            return None
        resolved = target.resolve()
        if not resolved.is_relative_to(att_dir) or not (_MIN_PNG_BYTES <= resolved.stat().st_size <= _MAX_PNG_BYTES):
            return None
        data = resolved.read_bytes()
        return data if data[:8] == _PNG_HEADER else None
    except Exception:
        return None


def submit_github_issue(title: str, body: str, labels: list[str] | None = None, *, image_base64: str | None = None, pat_token: str | None = None, repo: str = "", overwatch_url: str = "", opener_fn: Any = None) -> dict[str, Any]:
    """Validate, optionally attach visual capture, and submit GitHub issue or prefilled URL fallback."""
    eff_repo, clean_title = _validate_repo(repo), sanitize_release_text(title, max_len=200)
    if not clean_title:
        raise ValueError("Issue title is required")
    clean_body = _sanitize_issue_body(body, max_len=16000)
    clean_labels = [lb for lb in (sanitize_release_text(x, max_len=50) for x in (labels or [])) if lb][:10]
    upload_res: dict[str, Any] | None = None
    if image_base64:
        upload_res = upload_issue_screenshot(validate_and_decode_png(image_base64), pat_token=pat_token, repo=eff_repo, overwatch_url=overwatch_url, opener_fn=opener_fn)
        if upload_res.get("uploaded") and upload_res.get("image_url"):
            tag = f"![Visual Capture]({upload_res['image_url']})"
            m_diag = re.search(r"(?im)^(?:#{1,6}\s+|\*\*)Diagnostics(?:\*\*)?\s*$", clean_body)
            clean_body = f"{clean_body[:m_diag.start()].rstrip()}\n\n{tag}\n\n{clean_body[m_diag.start():]}".strip() if m_diag else f"{clean_body.rstrip()}\n\n{tag}".strip()
    url_params = {"title": clean_title, "body": clean_body[:5500], **({"labels": ",".join(clean_labels)} if clean_labels else {})}
    prefilled_url = f"https://github.com/{eff_repo}/issues/new?{urllib.parse.urlencode(url_params)}"
    if not (token := str(pat_token or "").strip()):
        return {"submitted": False, "method": "prefilled_url", "prefilled_url": prefilled_url, "upload": upload_res}
    issue_payload: dict[str, Any] = {"title": clean_title, "body": clean_body, **({"labels": clean_labels} if clean_labels else {})}
    try:
        status, _hdrs, data = _http_request_json(f"https://api.github.com/repos/{eff_repo}/issues", method="POST", payload=issue_payload, pat_token=token, timeout=8.0, opener_fn=opener_fn)
        if status in (200, 201) and isinstance(data, dict):
            return {"submitted": True, "method": "github_api", "number": int(data.get("number") or 0), "html_url": _sanitize_release_url(data.get("html_url")), "prefilled_url": prefilled_url, "upload": upload_res}
        reason = f"GitHub API returned HTTP {status}"
    except urllib.error.HTTPError as exc:
        reason = f"GitHub API returned HTTP {exc.code}"
    except Exception:
        reason = "GitHub API request failed; use prefilled URL fallback"
    return {"submitted": False, "method": "prefilled_url", "prefilled_url": prefilled_url, "reason": reason, "upload": upload_res}
