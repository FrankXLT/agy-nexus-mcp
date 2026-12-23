#!/usr/bin/env python3
"""agy_nexus.release_poller — 6-Hour Conditional ETag Release & Contributor Poller."""
from __future__ import annotations

import html, json, os, re, tempfile, time
from pathlib import Path
from typing import Any
import urllib.error, urllib.parse, urllib.request

from agy_nexus.file_lock import safe_fchmod_600
from agy_nexus.media_discovery import clean_truncated_backticks

from .hygiene import resolve_source_repo_root

RELEASE_POLL_INTERVAL_SECONDS = 6 * 3600  # 21600s (6 hours)
GITHUB_OWNER_REPO = "FrankXLT/agy-nexus-mcp"
GITHUB_REPO = f"github.com/{GITHUB_OWNER_REPO}"
_GITHUB_API_BASE = f"https://api.github.com/repos/{GITHUB_OWNER_REPO}"
_CACHE_FILENAME = "github_release_cache.json"
_OPT_OUT_ENV_VARS = ("AGY_DISABLE_RELEASE_CHECK", "AGY_RELEASE_CHECK_OPT_OUT", "AGY_DISABLE_GITHUB_RELEASE_CHECK")
_SPONSORS_URL = "https://github.com/sponsors/FrankXLT"
_TRUTHY = frozenset({"1", "true", "yes", "on"})
_LOGIN_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_TAG_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_MAX_CACHE_BYTES = 256_000
_STDLIB_URLOPEN = urllib.request.urlopen


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Fail closed on HTTP 301/302/307/308 redirects."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        raise urllib.error.HTTPError(req.full_url, code, f"Blocked redirect ({code})", headers, fp)


def _parse_semver(ver: str | None) -> tuple[int, ...]:
    if not ver:
        return ()
    return tuple(int(s) for s in re.split(r"[^\d]+", str(ver).strip().lstrip("vV")) if s.isdigit())


def sanitize_release_text(raw: Any, max_len: int = 1200) -> str:
    """Strip control/bidi chars, HTML/script/style, unsafe URI schemes, and markdown injections."""
    if not raw:
        return ""

    def _clean(val: str) -> str:
        val = _CTRL_RE.sub("", val.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " "))
        val = re.sub(r"(?is)<\s*(script|style)\b[^>]*>.*?<\s*/\s*\1\s*>", "", val)
        val = re.sub(r"<[^>]+>", "", val)
        val = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", val)
        val = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", val)
        return re.sub(r"(?i)\b(?:javascript|data|vbscript)\s*:", "", val)

    text = _clean(html.unescape(_clean(str(raw))))
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(ln.rstrip() for ln in text.split("\n"))).strip()
    if max_len <= 0:
        return ""
    return clean_truncated_backticks(text, max_len=max_len, ellipsis="...")


def _sanitize_release_url(raw: Any) -> str:
    url = str(raw or "").strip()
    if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return ""
    p = urllib.parse.urlsplit(url)
    if p.scheme.lower() != "https" or "@" in p.netloc or p.netloc.lower() not in ("github.com", "www.github.com"):
        return ""
    return url[:300]


def _sanitize_etag(raw: Any) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", str(raw or "").strip())[:128]


def extract_changelog_notes(repo_root: Path | None = None, version: str | None = None, max_len: int = 1200) -> str:
    """Parse newest (or matching version) release entry from bundled CHANGELOG.md."""
    here = Path(__file__).resolve()
    candidates = ([Path(repo_root).expanduser() / "CHANGELOG.md"] if repo_root is not None else []) + (
        [r / "CHANGELOG.md" for r in (resolve_source_repo_root(__file__),) if r is not None]
        + [here.parents[i] / "CHANGELOG.md" for i in (2, 1) if len(here.parents) > i]
        + [Path.cwd() / "CHANGELOG.md"]
    )
    raw_text = ""
    for cand in candidates:
        try:
            if not cand.is_symlink() and cand.is_file():
                raw_text = cand.read_text(encoding="utf-8", errors="replace")
                break
        except OSError:
            continue
    sections: list[list[str]] = []
    for line in raw_text.splitlines():
        if line.startswith("## "):
            sections.append([line.strip()])
        elif sections:
            sections[-1].append(line)
    if not sections:
        return ""
    chosen = sections[0]
    if version:
        target = str(version).strip().lstrip("vV")
        pat = re.compile(rf"(?:\[v?{re.escape(target)}\]|\bv?{re.escape(target)}\b)")
        chosen = next((sec for sec in sections if pat.search(sec[0])), chosen)
    return sanitize_release_text("\n".join(chosen), max_len=max_len)


def is_release_check_opted_out(bg_dir: Path | None = None, cached: dict[str, Any] | None = None) -> bool:
    """Return True if release checks are disabled via env vars, cache toggle, or bg_dir settings."""
    if any(os.getenv(k, "").strip().lower() in _TRUTHY for k in _OPT_OUT_ENV_VARS):
        return True
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else None
    if cached is None and eff_bg is not None:
        cached = _read_json_dict(eff_bg / _CACHE_FILENAME)
    if isinstance(cached, dict) and isinstance(cached.get("opt_out"), bool):
        return bool(cached["opt_out"])
    if eff_bg is not None:
        for name in ("settings.json", "release_settings.json"):
            if _read_json_dict(eff_bg / name).get("opt_out") is True:
                return True
    return False


def _read_json_dict(path: Path | None) -> dict[str, Any]:
    try:
        if path and path.is_file() and not path.is_symlink() and path.stat().st_size <= _MAX_CACHE_BYTES:
            obj = json.loads(path.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else {}
    except Exception:
        pass
    return {}


def _write_cache_atomic(cache_path: Path | None, payload: dict[str, Any]) -> None:
    if cache_path is None:
        return
    tmp_p: Path | None = None
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".github_release_cache.", suffix=".tmp", dir=str(cache_path.parent))
        tmp_p = Path(tmp_name)
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, indent=2) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_p, cache_path)
        os.chmod(cache_path, 0o600)
    except Exception:
        pass
    finally:
        if tmp_p is not None and tmp_p.exists():
            tmp_p.unlink(missing_ok=True)


def _http_get_json(url: str, timeout: float = 2.5, etag: str = "") -> tuple[int, dict[str, str], Any]:
    """Perform conditional GET with no-redirect safety; honors patched urllib.request.urlopen in tests."""
    headers = {"User-Agent": "agy-nexus-mcp", "Accept": "application/vnd.github+json"}
    if etag:
        headers["If-None-Match"] = etag
    req = urllib.request.Request(url, headers=headers)
    try:
        ctx = urllib.request.urlopen(req, timeout=timeout) if urllib.request.urlopen is not _STDLIB_URLOPEN else urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout)
        with ctx as resp:
            status = int(getattr(resp, "status", 200) or 200)
            hdrs = {str(k).lower(): str(v) for k, v in (getattr(resp, "headers", None) or {}).items()}
            if status == 304:
                return 304, hdrs, None
            if status >= 400:
                raise urllib.error.HTTPError(url, status, f"HTTP {status}", hdrs, None)
            return status, hdrs, json.loads(resp.read(256_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return 304, {str(k).lower(): str(v) for k, v in (exc.headers or {}).items()}, None
        raise


def _fetch_contributors(cached: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    c_etag = _sanitize_etag(cached.get("contributors_etag"))
    prev = cached.get("contributors") if isinstance(cached.get("contributors"), list) else []
    try:
        status, hdrs, data = _http_get_json(f"{_GITHUB_API_BASE}/contributors?per_page=10", timeout=2.0, etag=c_etag)
        new_etag = _sanitize_etag(hdrs.get("etag")) or c_etag
        if status == 304:
            return prev, new_etag
        if isinstance(data, list):
            cleaned = []
            for item in data[:10]:
                login = str(item.get("login") or "").strip() if isinstance(item, dict) else ""
                if _LOGIN_RE.fullmatch(login):
                    try:
                        cnt = max(0, int(item.get("contributions") or 0))
                    except (TypeError, ValueError):
                        cnt = 0
                    cleaned.append({"login": login, "contributions": cnt, "avatar_url": ""})
            return cleaned, new_etag
    except Exception:
        pass
    return prev, c_etag


def _build_from_cached(cached: dict[str, Any], repo_root: Path | None, **ov: Any) -> dict[str, Any]:
    tag = ov["tag"] if "tag" in ov else (str(cached.get("remote_version") or cached.get("latest_tag") or "").strip() or None)
    raw_notes = ov["notes"] if "notes" in ov else str(cached.get("release_notes") or "")
    notes_src = ov["notes_source"] if "notes_source" in ov else str(cached.get("notes_source") or "")
    clean_notes = sanitize_release_text(raw_notes)
    eff_src = notes_src if clean_notes and notes_src in ("github_release", "changelog_fallback") else "changelog_fallback"
    if not clean_notes:
        clean_notes = extract_changelog_notes(repo_root=repo_root, version=tag)
        eff_src = "changelog_fallback"
    contribs = ov["contributors"] if "contributors" in ov else (cached.get("contributors") if isinstance(cached.get("contributors"), list) else [])
    return {
        "ok": bool(ov.get("ok", cached.get("ok", bool(tag)))), "repo": GITHUB_REPO,
        "remote_version": tag, "latest_tag": tag,
        "checked_at": float(ov.get("checked_at", cached.get("checked_at") or 0.0)),
        "status": str(ov.get("status", cached.get("status") or ("ok" if tag else "offline"))),
        "source": str(ov.get("source", cached.get("source") or "github_cache")),
        "release_notes": clean_notes,
        "release_url": _sanitize_release_url(ov.get("release_url", cached.get("release_url") or "")),
        "published_at": sanitize_release_text(ov.get("published_at", cached.get("published_at") or ""), max_len=64),
        "contributors": contribs[:10],
        "etag": _sanitize_etag(ov.get("etag", cached.get("etag") or "")),
        "contributors_etag": _sanitize_etag(ov.get("contributors_etag", cached.get("contributors_etag") or "")),
        "not_modified": bool(ov.get("not_modified", False)), "notes_source": eff_src,
        "opt_out": bool(ov.get("opt_out", False)), "poll_interval_seconds": RELEASE_POLL_INTERVAL_SECONDS,
        "sponsors_url": _SPONSORS_URL,
    }


def _fetch_tags_fallback(cached: dict[str, Any], *, now: float, repo_root: Path | None) -> dict[str, Any] | None:
    status, _hdrs, data = _http_get_json(f"{_GITHUB_API_BASE}/tags?per_page=10", timeout=2.5)
    if status != 200 or not isinstance(data, list):
        return None
    best: tuple[tuple[int, ...], str] | None = None
    for item in data[:10]:
        raw_name = (item.get("name", "") if isinstance(item, dict) else str(item)).strip()
        sem = _parse_semver(raw_name) if _TAG_RE.fullmatch(raw_name) else ()
        if sem and (best is None or sem > best[0]):
            best = (sem, raw_name)
    if best is None:
        return None
    contribs, c_etag = _fetch_contributors(cached)
    return _build_from_cached(
        cached, repo_root, tag=best[1], checked_at=now, ok=True, status="ok", source="github_tags",
        notes="", notes_source="changelog_fallback",
        release_url=f"https://github.com/{GITHUB_OWNER_REPO}/releases/tag/{best[1]}",
        published_at="", contributors=contribs, contributors_etag=c_etag,
    )


def _save_release_cache(cache_path: Path | None, payload: dict[str, Any], *, keep_opt_out: bool) -> None:
    """Persist cache atomically, omitting opt_out unless explicitly toggled or already stored."""
    _write_cache_atomic(cache_path, payload if keep_opt_out else {k: v for k, v in payload.items() if k != "opt_out"})


def poll_release_metadata(
    bg_dir: Path | None = None, force_refresh: bool = False,
    opt_out: bool | None = None, repo_root: Path | None = None,
) -> dict[str, Any]:
    """Poll GitHub release/contributor metadata with 6h ETag caching, opt-out, and CHANGELOG fallback."""
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else None
    cache_path = (eff_bg / _CACHE_FILENAME) if eff_bg is not None else None
    cached = _read_json_dict(cache_path)
    env_opt = any(os.getenv(k, "").strip().lower() in _TRUTHY for k in _OPT_OUT_ENV_VARS)
    cfg_opt = is_release_check_opted_out(eff_bg, cached)
    is_opted_out = bool(opt_out is True or env_opt or (opt_out is not False and cfg_opt))
    persist_flag = True if opt_out is True else (False if opt_out is False else bool(cached.get("opt_out") is True))
    keep_opt_out = (opt_out is not None) or isinstance(cached.get("opt_out"), bool)
    now = time.time()

    if is_opted_out:
        out = _build_from_cached(cached, repo_root, tag=None, checked_at=now, ok=True, status="opt_out", source="opt_out", notes="", notes_source="changelog_fallback", release_url="", published_at="", contributors=[], opt_out=persist_flag)
        if opt_out is not None or not (cache_path and cache_path.is_file()):
            _save_release_cache(cache_path, out, keep_opt_out=keep_opt_out)
        out["opt_out"] = True
        return out

    if opt_out is False:
        cached["opt_out"] = False
    checked_at = cached.get("checked_at")
    not_opt_out_stub = cached.get("source") != "opt_out" and cached.get("status") != "opt_out"
    if not force_refresh and not_opt_out_stub and isinstance(checked_at, (int, float)) and 0 <= (now - float(checked_at)) < RELEASE_POLL_INTERVAL_SECONDS:
        if opt_out is False and (not (cache_path and cache_path.is_file()) or _read_json_dict(cache_path).get("opt_out") is not False):
            _save_release_cache(cache_path, cached, keep_opt_out=True)
        return _build_from_cached(cached, repo_root, opt_out=persist_flag)

    cached_etag = _sanitize_etag(cached.get("etag"))
    try:
        status, hdrs, data = _http_get_json(f"{_GITHUB_API_BASE}/releases/latest", timeout=2.5, etag=cached_etag)
        new_etag = _sanitize_etag(hdrs.get("etag")) or cached_etag
        if status == 304:
            out = _build_from_cached(cached, repo_root, checked_at=now, ok=True, status="ok", source="github_release_304", etag=new_etag, not_modified=True, opt_out=persist_flag)
            _save_release_cache(cache_path, out, keep_opt_out=keep_opt_out)
            return out
        if status == 200 and isinstance(data, dict):
            raw_tag = str(data.get("tag_name") or data.get("name") or "").strip()
            tag = raw_tag if _TAG_RE.fullmatch(raw_tag) else None
            contribs, c_etag = _fetch_contributors(cached)
            raw_body = str(data.get("body") or "")
            out = _build_from_cached(
                cached, repo_root, tag=tag, checked_at=now, ok=bool(tag), status="ok" if tag else "offline",
                source="github_release", notes=raw_body,
                notes_source="github_release" if sanitize_release_text(raw_body) else "changelog_fallback",
                release_url=str(data.get("html_url") or ""), published_at=str(data.get("published_at") or ""),
                contributors=contribs, etag=new_etag, contributors_etag=c_etag, opt_out=persist_flag,
            )
            _save_release_cache(cache_path, out, keep_opt_out=keep_opt_out)
            return out
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            try:
                tag_out = _fetch_tags_fallback(cached, now=now, repo_root=repo_root)
                if tag_out is not None:
                    tag_out["opt_out"] = persist_flag
                    _save_release_cache(cache_path, tag_out, keep_opt_out=keep_opt_out)
                    return tag_out
            except Exception:
                pass
    except Exception:
        pass

    offline = _build_from_cached(cached, repo_root, checked_at=now, ok=False, status="offline", source="changelog_fallback", notes="", notes_source="changelog_fallback", etag=cached_etag, opt_out=persist_flag)
    _save_release_cache(cache_path, offline, keep_opt_out=keep_opt_out)
    return offline
