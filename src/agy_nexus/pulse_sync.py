#!/usr/bin/env python3
"""agy_nexus.pulse_sync - Pulse Version/Pricing Sync, Local Drift Check & 6h Heartbeat."""
from __future__ import annotations

from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import errno, hashlib, json, os, platform, re, secrets, tempfile, time
from pathlib import Path
from typing import Any, Iterator
import urllib.parse

import requests

from agy_nexus import __version__
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.gemini_key import read_gemini_api_key
from agy_nexus.github_auth import _resolve_bg_dir as _gh_resolve_bg_dir, get_github_auth_status
from agy_nexus.hygiene import resolve_source_repo_root
from agy_nexus.model_pricing import load_model_catalog

DEFAULT_PULSE_BASE_URL = "https://pulse.oaworkbench.org"
PULSE_PROJECT_SLUG = "agy-nexus-mcp"
PULSE_SYNC_INTERVAL_SEC = 6 * 3600
PULSE_HTTP_TIMEOUT_SEC = 3.5
PULSE_USER_AGENT = f"agy-nexus-mcp/{__version__}"

_PRICING_CACHE_FILE, _HEARTBEAT_STATE_FILE, _VOTER_SEED_FILE = "pulse_pricing_cache.json", "pulse_heartbeat_state.json", "pulse_voter_seed"
_MAX_CACHE_BYTES, _MAX_STATS_CACHE_BYTES, _MAX_HEARTBEAT_BYTES = 512_000, 16 * 1024 * 1024, 16_000
_FALSY = frozenset({"0", "false", "no", "off"})
_SLUG_RE, _GH_SEG_RE = re.compile(r"^[a-z0-9_.-]{1,48}$"), re.compile(r"^[A-Za-z0-9._-]+$")
_GH_SSH_RE = re.compile(r"^git@github\.com:([^/\s]+)\/([^/\s?#]+?)(?:\.git)?(?:[?#].*)?$", re.IGNORECASE)
_SEMVER_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


def _resolve_bg_dir(bg_dir: Path | str | None = None, data_dir: Path | str | None = None) -> Path:
    """Resolve sidecar bg_dir from explicit arg, env vars, data_dir, or default user path."""
    if bg_dir is not None or os.getenv("AGY_BG_DIR", "").strip():
        return _gh_resolve_bg_dir(bg_dir)
    if data_dir is not None:
        return Path(data_dir).expanduser() / "sidecar_data" / "ag-bridge-bg"
    return _gh_resolve_bg_dir()


def _resolve_base_url(base_url: str | None = None) -> str:
    """Resolve and validate Pulse base URL (AGY_PULSE_BASE_URL or DEFAULT_PULSE_BASE_URL)."""
    raw = (base_url or os.getenv("AGY_PULSE_BASE_URL", "") or DEFAULT_PULSE_BASE_URL).strip().rstrip("/")
    p = urllib.parse.urlsplit(raw)
    return raw if (p.scheme.lower() in ("http", "https") and p.netloc) else DEFAULT_PULSE_BASE_URL


@contextmanager
def _locked_sidecar(target: Path, *, write: bool) -> Iterator[None]:
    """Acquire shared/exclusive advisory flock on a sibling .lock file, rejecting symlinks."""
    if not write and not target.exists() and not target.is_symlink():
        yield
        return
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if str(target.parent) not in ("/tmp", "/var/tmp", "/"):
        with suppress(OSError):
            if target.parent.stat().st_uid == os.getuid(): os.chmod(target.parent, 0o700)
    lock_path = target.with_suffix(".lock")
    if target.is_symlink() or lock_path.is_symlink(): raise OSError(errno.ELOOP, f"Refusing symlinked sidecar path: {target.name}")
    fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+", encoding="utf-8") as lf:
        with suppress(OSError): safe_fchmod_600(lf.fileno())
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            if target.is_symlink(): raise OSError(errno.ELOOP, f"Refusing symlinked sidecar path: {target.name}")
            yield
        finally:
            flock(lf.fileno(), LOCK_UN)

def _atomic_write_text_600(target: Path, text: str) -> None:
    """Atomically write text to target with 0600 permissions via temp file + fsync."""
    if target.is_symlink(): raise OSError(errno.ELOOP, f"Refusing symlinked target: {target.name}")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    tmp_path, closed = Path(tmp_name), False
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            closed = True; fh.write(text); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp_path, target); os.chmod(target, 0o600)
    except BaseException:
        if not closed:
            with suppress(OSError): os.close(fd)
        with suppress(OSError): tmp_path.unlink()
        raise

def _read_json(path: Path, *, locked: bool = False, max_bytes: int = _MAX_CACHE_BYTES) -> dict[str, Any]:
    """Read a bounded regular JSON object file (optionally under shared flock), or {}."""
    def _load() -> dict[str, Any]:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > max_bytes: return {}
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}
    try:
        if not locked: return _load()
        with _locked_sidecar(path, write=False): return _load()
    except Exception: return {}

def _write_json_locked(path: Path, doc: dict[str, Any]) -> None:
    """Persist a sidecar JSON dict atomically (0600) under exclusive advisory flock."""
    with _locked_sidecar(path, write=True): _atomic_write_text_600(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def parse_semver(version: str | None) -> tuple[int, ...]:
    """Parse numeric major.minor.patch tuple from a version string (e.g. 'v5.3.0' -> (5, 3, 0))."""
    if not version:
        return ()
    if m := _SEMVER_RE.match(str(version).strip()):
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return tuple(int(s) for s in re.split(r"[^\d]+", str(version).strip().lstrip("vV")) if s.isdigit())[:3]


def _compare_semver(a: str | None, b: str | None) -> int:
    """Compare two SemVer strings: >0 if a > b, <0 if a < b, 0 if equal or incomparable."""
    sa, sb = str(a or "").strip(), str(b or "").strip()
    ma, mb = _SEMVER_RE.match(sa), _SEMVER_RE.match(sb)
    if not ma or not mb:
        ta, tb = parse_semver(sa), parse_semver(sb)
        return ((1 if ta > tb else (-1 if ta < tb else 0)) if (ta and tb) else 0)
    va, vb = tuple(int(ma.group(i)) for i in (1, 2, 3)), tuple(int(mb.group(i)) for i in (1, 2, 3))
    if va != vb:
        return 1 if va > vb else -1
    pa, pb = ma.group(4), mb.group(4)
    if pa is None or pb is None:
        return 0 if pa == pb else (1 if pa is None else -1)
    for xa, xb in zip(pa.split("."), pb.split(".")):
        if xa != xb:
            na, nb = xa.isdigit(), xb.isdigit()
            return (1 if int(xa) > int(xb) else -1) if (na and nb) else ((-1 if na else 1) if na != nb else (1 if xa > xb else -1))
    return (1 if len(pa.split(".")) > len(pb.split(".")) else (-1 if len(pa.split(".")) < len(pb.split(".")) else 0))


def is_update_available(current_version: str | None, latest_version: str | None) -> bool:
    """Return True when latest_version is strictly newer than current_version."""
    return bool(current_version and latest_version and _compare_semver(latest_version, current_version) > 0)


def _select_local_rate(model_spec: dict[str, Any], eff_date: str) -> tuple[float, float, float] | None:
    """Extract active (input_per_1m_usd, output_per_1m_usd, cached_per_1m_usd) from a catalog entry."""
    try:
        for in_k, out_k, ca_k in (("input_per_1m_usd", "output_per_1m_usd", "cached_input_per_1m_usd"), ("input_per_1m", "output_per_1m", "cache_read_per_1m"), ("input_per_mtok", "output_per_mtok", "cached_input_per_mtok")):
            if model_spec.get(in_k) is not None and model_spec.get(out_k) is not None:
                return (float(model_spec[in_k]), float(model_spec[out_k]), float(model_spec.get(ca_k) or 0.0))
        if not (epochs := model_spec.get("rate_epochs") or ()):
            return None
        chosen = next((ep for ep in epochs if eff_date >= str(ep.get("effective_from") or "0000-01-01") and (not ep.get("effective_to") or eff_date <= str(ep.get("effective_to")))), None)
        if chosen is None:
            chosen = epochs[-1] if eff_date > str(epochs[0].get("effective_to") or "9999-12-31") else epochs[0]
        return tuple(round(int(chosen.get(k) or 0) / 1_000_000.0, 6) for k in ("input_micros", "output_micros", "cache_read_micros"))  # type: ignore[return-value]
    except (TypeError, ValueError):
        return None


def _extract_pulse_rates(pm: dict[str, Any]) -> tuple[float, float, float | None] | None:
    """Extract (input_usd, output_usd, cached_usd_or_none) per 1M tokens from a Pulse model row."""
    in_v = next((pm[k] for k in ("input_per_1m_usd", "input_per_mtok", "input_per_1m") if pm.get(k) is not None), None)
    out_v = next((pm[k] for k in ("output_per_1m_usd", "output_per_mtok", "output_per_1m") if pm.get(k) is not None), None)
    if in_v is None or out_v is None:
        return None
    ca_v = next((pm[k] for k in ("cached_input_per_1m_usd", "cached_input_per_mtok", "cache_read_per_1m") if k in pm and pm[k] is not None), None)
    try:
        return (round(float(in_v), 6), round(float(out_v), 6), round(float(ca_v), 6) if ca_v is not None else None)
    except (TypeError, ValueError):
        return None


def evaluate_local_pricing_drift(
    pulse_pricing: dict[str, Any] | list[dict[str, Any]] | None, *, data_dir: Path | str | None = None,
    bg_dir: Path | str | None = None, gemini_key_present: bool | None = None, date_iso: str | None = None,
) -> dict[str, Any]:
    """Compare local catalog per-1M USD rates against Pulse /v1/pricing models when Gemini key is set."""
    del bg_dir
    if not (bool(gemini_key_present) if gemini_key_present is not None else bool(read_gemini_api_key())):
        return {"checked": False, "gemini_key_configured": False, "pricing_drift_detected": False, "drifted_models": [], "summary": "Skipped: GEMINI_API_KEY not configured"}
    pulse_models = pulse_pricing if isinstance(pulse_pricing, list) else ((pulse_pricing or {}).get("models") if isinstance(pulse_pricing, dict) else [])
    if not isinstance(pulse_models, list) or not pulse_models:
        return {"checked": False, "gemini_key_configured": True, "pricing_drift_detected": False, "drifted_models": [], "summary": "Skipped: no Pulse pricing models available"}
    eff_date = (date_iso or datetime.now(timezone.utc).date().isoformat())[:10]
    try:
        catalog = load_model_catalog(Path(data_dir).expanduser() if data_dir is not None else None)
    except Exception:
        catalog = {}
    lookup: dict[str, tuple[str, str, tuple[float, float, float]]] = {}
    for m in catalog.get("models") or ():
        if isinstance(m, dict) and (mk := str(m.get("key") or "").strip()) and (rates := _select_local_rate(m, eff_date)) is not None:
            label = str(m.get("label") or mk).strip() or mk
            for alias in (mk, str(m.get("label") or ""), *(m.get("model_ids") or ()), *(m.get("aliases") or ())):
                if (norm := str(alias or "").strip().lower()) and norm not in lookup:
                    lookup[norm] = (mk, label, rates)
    drifted: list[dict[str, Any]] = []
    seen_models: set[str] = set()
    for pm in pulse_models:
        if not isinstance(pm, dict) or pm.get("deprecated_at"):
            continue
        pm_id, pm_name = str(pm.get("model_id") or pm.get("id") or pm.get("key") or "").strip(), str(pm.get("display_name") or pm.get("label") or "").strip()
        if not pm_id or (p_rates := _extract_pulse_rates(pm)) is None:
            continue
        matched = next((lookup[c] for c in (pm_id.lower(), pm_id.lower().replace("-", " ").replace("_", " "), pm_id.lower().replace("-", "_").replace(".", "_"), pm_name.lower()) if c and c in lookup), None)
        if matched is None:
            continue
        mk, label, (l_in, l_out, l_ca) = matched
        if mk in seen_models:
            continue
        p_in, p_out, p_ca = p_rates
        if abs(l_in - p_in) > 1e-6 or abs(l_out - p_out) > 1e-6 or (p_ca is not None and abs(l_ca - p_ca) > 1e-6):
            seen_models.add(mk)
            drifted.append({"model": mk, "label": label, "pulse_model_id": pm_id, "local": {"input_per_1m_usd": l_in, "output_per_1m_usd": l_out, "cached_input_per_1m_usd": l_ca}, "pulse": {"input_per_1m_usd": p_in, "output_per_1m_usd": p_out, "cached_input_per_1m_usd": p_ca}})
    return {"checked": True, "gemini_key_configured": True, "pricing_drift_detected": bool(drifted), "drifted_models": drifted, "summary": f"{len(drifted)} model pricing drift(s) detected vs Pulse catalog" if drifted else "Local pricing matches Pulse catalog"}


def sync_pulse_pricing(
    bg_dir: Path | str | None = None, *, data_dir: Path | str | None = None, force: bool = False,
    base_url: str | None = None, now_epoch: float | None = None, gemini_key_present: bool | None = None,
) -> dict[str, Any]:
    """Fetch GET /v1/pricing with 6h TTL, ETag If-None-Match, User-Agent, and local drift evaluation."""
    eff_bg = _resolve_bg_dir(bg_dir, data_dir)
    cache_path, now = eff_bg / _PRICING_CACHE_FILE, float(now_epoch if now_epoch is not None else time.time())
    cached = _read_json(cache_path, locked=True)
    last_sync = float(cached.get("last_sync_epoch") or 0.0)
    if not force and last_sync > 0.0 and 0.0 <= (now - last_sync) < PULSE_SYNC_INTERVAL_SEC:
        return {**cached, "skipped_network": True}
    headers = {"User-Agent": PULSE_USER_AGENT, "Accept": "application/json"}
    if etag := str(cached.get("etag") or "").strip():
        headers["If-None-Match"] = etag
    try:
        resp = requests.get(f"{_resolve_base_url(base_url)}/v1/pricing", params={"project": PULSE_PROJECT_SLUG, "v": f"v{__version__}"}, headers=headers, timeout=PULSE_HTTP_TIMEOUT_SEC)
        resp_etag = str(resp.headers.get("ETag") or resp.headers.get("etag") or "").strip()[:128]
        if resp.status_code == 304:
            latest_v = cached.get("latest_version")
            drift = evaluate_local_pricing_drift(cached, data_dir=data_dir, bg_dir=eff_bg, gemini_key_present=gemini_key_present)
            updated = {**cached, "etag": resp_etag or etag, "last_sync_epoch": now, "last_attempt_epoch": now, "last_status": 304, "last_error": "", "current_version": f"v{__version__}", "update_available": is_update_available(__version__, latest_v), "drift": drift}
            _write_json_locked(cache_path, updated)
            return {**updated, "not_modified": True}
        if resp.status_code == 200 and isinstance(body := resp.json(), dict):
            latest_v = str(body.get("latest_version") or "").strip() or None
            drift = evaluate_local_pricing_drift(body, data_dir=data_dir, bg_dir=eff_bg, gemini_key_present=gemini_key_present)
            raw_models = body.get("models")
            updated = {
                "schema_version": str(body.get("schema_version") or "1.0"), "project_slug": PULSE_PROJECT_SLUG, "current_version": f"v{__version__}",
                "latest_version": latest_v, "update_available": is_update_available(__version__, latest_v) if latest_v else bool(body.get("update_available", False)),
                "releases_behind": int(body.get("releases_behind") or 0), "changelog_url": str(body.get("changelog_url") or ""), "catalog_id": str(body.get("catalog_id") or ""),
                "catalog_sha256": str(body.get("catalog_sha256") or ""), "checked_at": str(body.get("checked_at") or ""),
                "models": raw_models[:200] if isinstance(raw_models, list) else [], "etag": resp_etag,
                "fetched_at_epoch": now, "last_sync_epoch": now, "last_attempt_epoch": now, "last_status": 200, "last_error": "", "drift": drift,
            }
            _write_json_locked(cache_path, updated)
            return updated
        err_msg, status_code = f"HTTP {resp.status_code}", int(resp.status_code)
    except Exception as exc:
        err_msg, status_code = (re.sub(r"[\r\n\t]+", " ", str(exc)).strip()[:240] or "request_error"), 0
    fallback = {**cached, "last_attempt_epoch": now, "last_status": status_code, "last_error": err_msg}
    with suppress(Exception):
        _write_json_locked(cache_path, fallback)
    return fallback


def is_pulse_heartbeat_enabled(*, allow_in_tests: bool = False) -> bool:
    """Return True unless PULSE_HEARTBEAT is disabled or running under pytest without allow_in_tests."""
    return (os.environ.get("PULSE_HEARTBEAT", "1").strip().lower() not in _FALSY) and (allow_in_tests or not os.environ.get("PYTEST_CURRENT_TEST"))


def read_pulse_version_notice(bg_dir: Path | None = None) -> dict[str, Any]:
    """Zero-wait filesystem reader returning compact version & pricing drift notice for session_tree."""
    cache = _read_json(_resolve_bg_dir(bg_dir) / _PRICING_CACHE_FILE)
    latest_v = str(cache.get("latest_version") or "").strip() or None
    drift = cache.get("drift") if isinstance(cache.get("drift"), dict) else {}
    drifted = drift.get("drifted_models") if isinstance(drift.get("drifted_models"), list) else []
    upd = is_update_available(__version__, latest_v) if latest_v else bool(cache.get("update_available", False))
    return {"update_available": bool(upd), "current_version": f"v{__version__}", "latest_version": latest_v, "changelog_url": str(cache.get("changelog_url") or ""), "pricing_drift_detected": bool(drift.get("pricing_drift_detected", False)), "drifted_count": len(drifted), "summary": str(drift.get("summary") or ""), "fetched_at_epoch": float(cache.get("fetched_at_epoch") or 0.0)}


def read_pulse_web_summary(bg_dir: Path | None = None) -> dict[str, Any]:
    """Zero-wait filesystem reader returning safe UI summary from cached pricing and heartbeat state."""
    eff_bg = _resolve_bg_dir(bg_dir)
    cache, hb, notice = _read_json(eff_bg / _PRICING_CACHE_FILE), _read_json(eff_bg / _HEARTBEAT_STATE_FILE), read_pulse_version_notice(eff_bg)
    drift = cache.get("drift") if isinstance(cache.get("drift"), dict) else {}
    return {
        "project_slug": PULSE_PROJECT_SLUG, "current_version": notice["current_version"], "latest_version": notice["latest_version"],
        "update_available": notice["update_available"], "changelog_url": notice["changelog_url"], "pricing_drift_detected": notice["pricing_drift_detected"],
        "gemini_key_configured": bool(drift.get("gemini_key_configured", False)),
        "drifted_models": (drift.get("drifted_models")[:12] if isinstance(drift.get("drifted_models"), list) else []),
        "catalog_sha256": str(cache.get("catalog_sha256") or ""),
        "model_count": len(cache["models"]) if isinstance(cache.get("models"), list) else 0,
        "last_sync_epoch": float(cache.get("last_sync_epoch") or 0.0),
        "heartbeat_enabled": is_pulse_heartbeat_enabled(allow_in_tests=True),
        "heartbeat_window": str(hb.get("last_window") or ""), "last_heartbeat_status": str(hb.get("last_status") or "never"),
    }


def get_utc_6h_window(now_epoch: float | None = None) -> tuple[str, str, str]:
    """Return (bucket_date, window_6h, 'YYYY-MM-DD:HH') aligned to UTC 00|06|12|18 windows."""
    utc_dt = datetime.fromtimestamp(float(now_epoch if now_epoch is not None else time.time()), tz=timezone.utc)
    win, date_s = f"{(utc_dt.hour // 6) * 6:02d}", f"{utc_dt:%Y-%m-%d}"
    return date_s, win, f"{date_s}:{win}"


def get_or_create_voter_sha256(bg_dir: Path | str | None = None) -> str:
    """Return deterministic 64-hex SHA-256 of an anonymous 0600 random voter seed + project slug."""
    seed_path = _resolve_bg_dir(bg_dir) / _VOTER_SEED_FILE
    with _locked_sidecar(seed_path, write=True):
        seed = ""
        if seed_path.is_file() and not seed_path.is_symlink():
            with suppress(OSError):
                cand = seed_path.read_text(encoding="utf-8", errors="replace").strip()
                if len(cand) >= 32 and re.fullmatch(r"[0-9a-fA-F]+", cand):
                    seed = cand
        if not seed:
            seed = secrets.token_hex(32)
            _atomic_write_text_600(seed_path, seed + "\n")
    return hashlib.sha256(f"{seed}:{PULSE_PROJECT_SLUG}".encode("utf-8")).hexdigest()


def parse_fork_repo_identifier(raw_remote: str | None) -> str | None:
    """Normalize bare owner/repo or GitHub HTTPS/SSH remote URL to lowercase 'owner/repo', or None."""
    raw = str(raw_remote or "").strip()
    if not raw or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return None
    valid = lambda s: bool(s) and s not in (".", "..") and bool(_GH_SEG_RE.fullmatch(s))
    if m_ssh := _GH_SSH_RE.match(raw):
        return f"{m_ssh.group(1)}/{m_ssh.group(2)}".lower() if (valid(m_ssh.group(1)) and valid(m_ssh.group(2))) else None
    if ":" not in raw and not raw.startswith(("/", ".")) and "://" not in raw:
        parts = raw.strip("/").split("/")
        return f"{parts[0]}/{r}".lower() if (len(parts) == 2 and valid(parts[0]) and valid(r := re.sub(r"\.git$", "", parts[1], flags=re.IGNORECASE))) else None
    if not re.match(r"^(?:https?|ssh)://", raw, re.IGNORECASE):
        return None
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    if (parsed.hostname or "").lower() != "github.com" or parsed.password or (parsed.scheme.lower() in ("http", "https") and parsed.username) or (parsed.scheme.lower() == "ssh" and parsed.username and parsed.username != "git"):
        return None
    parts = [p for p in parsed.path.strip("/").split("/") if p]
    return f"{parts[0]}/{r}".lower() if (len(parts) == 2 and valid(parts[0]) and valid(r := re.sub(r"\.git$", "", parts[1], flags=re.IGNORECASE))) else None


def compute_tree_integrity_hashes(repo_root: Path | str | None = None) -> tuple[str, dict[str, str]]:
    """Compute (core_tree_sha256, module_hashes) across sorted src/agy_nexus/*.py files."""
    root = Path(repo_root).expanduser().resolve() if repo_root is not None else (resolve_source_repo_root(__file__) or Path(__file__).resolve().parent.parent.parent)
    pkg_dir, module_hashes = root / "src" / "agy_nexus", {}
    if pkg_dir.is_dir():
        for py_file in sorted(pkg_dir.glob("*.py"), key=lambda p: p.relative_to(root).as_posix()):
            if not py_file.is_symlink() and py_file.is_file():
                with suppress(OSError):
                    module_hashes[py_file.relative_to(root).as_posix()] = hashlib.sha256(py_file.read_bytes()).hexdigest()
    return hashlib.sha256("".join(f"{rel}:{dig}\n" for rel, dig in module_hashes.items()).encode("utf-8")).hexdigest(), module_hashes


def _iter_jsonl_tail(path: Path, limit: int = 500) -> Iterator[dict[str, Any]]:
    """Yield parsed JSON dict records from the tail of a regular non-symlink JSONL file."""
    if path.is_file() and not path.is_symlink():
        with suppress(OSError):
            for ln in path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]:
                if ln.lstrip().startswith("{"):
                    with suppress(Exception):
                        if isinstance(rec := json.loads(ln), dict):
                            yield rec


def _safe_pos_int(val: Any) -> bool:
    """Return True when val converts safely to an integer > 0."""
    try:
        return not isinstance(val, bool) and int(val or 0) > 0
    except (TypeError, ValueError):
        return False


def _collect_boolean_telemetry(bg_dir: Path) -> tuple[list[str], list[str], list[str]]:
    """Derive sorted unique boolean slug sets (tools_used, models_used, error_flags) with zero counts."""
    norm = lambda raw: s if _SLUG_RE.fullmatch(s := re.sub(r"[^a-z0-9_.-]+", "_", str(raw or "").strip().lower()).strip("._-")[:48]) else None
    tools, models, errors = set(), set(), set()
    for rec in _iter_jsonl_tail(bg_dir / "mcp_telemetry_ledger.jsonl"):
        if (t := str(rec.get("tool") or "").strip()) and not t.startswith("[rpc:") and t != "-" and (s := norm(t)):
            tools.add(s)
    for cd in (_read_json(bg_dir / "nexus_stats_cache.json", max_bytes=_MAX_STATS_CACHE_BYTES).get("conversations") or {}).values():
        if isinstance(cd, dict):
            models.update(s for mk, cnt in (cd.get("model_counts") or {}).items() if _safe_pos_int(cnt) and (s := norm(mk)))
            for dt in (cd.get("day_mcp_calls") or {}).values():
                if isinstance(dt, dict):
                    tools.update(s for tk in dt if (s := norm(tk)))
    for rec in _iter_jsonl_tail(bg_dir / "error_events.jsonl"):
        if s := norm(rec.get("category")):
            errors.add(s)
    for rec in (_read_json(bg_dir / "error_scan_cache.json", max_bytes=_MAX_STATS_CACHE_BYTES).get("conversations") or {}).values():
        if isinstance(rec, dict):
            errors.update(s for ev in (rec.get("events") or ()) if isinstance(ev, dict) and (s := norm(ev.get("category"))))
    return sorted(tools)[:32], sorted(models)[:32], sorted(errors)[:32]


def _build_heartbeat_payload(eff_bg: Path, repo_root: Path | str | None, pricing_drift_detected: bool) -> dict[str, Any]:
    """Assemble a privacy-safe, size-bounded Stage 2 heartbeat payload."""
    root = Path(repo_root).expanduser().resolve() if repo_root is not None else (resolve_source_repo_root(__file__) or Path(__file__).resolve().parent.parent.parent)
    core_sha, mod_hashes = compute_tree_integrity_hashes(root)
    tools_used, models_used, error_flags = _collect_boolean_telemetry(eff_bg)
    gh_authed, fork_repo = False, None
    with suppress(Exception): gh_authed = bool(get_github_auth_status(bg_dir=eff_bg).get("connected"))
    with suppress(Exception):
        from agy_nexus.git_remote import read_project_git_remote
        fork_repo = parse_fork_repo_identifier(read_project_git_remote(str(root)).get("repo_url"))
    rt_env = os.getenv("AGY_RUNTIME_MODE", "").strip().lower()
    rt_mode = rt_env if rt_env in ("container", "local") else ("container" if (Path("/.dockerenv").exists() or os.getenv("container", "").strip() or os.getenv("KUBERNETES_SERVICE_HOST", "").strip()) else "local")
    payload: dict[str, Any] = {
        "project_slug": PULSE_PROJECT_SLUG, "version": f"v{__version__}", "voter_sha256": get_or_create_voter_sha256(eff_bg),
        "core_tree_sha256": core_sha, "module_hashes": mod_hashes, "tools_used": tools_used, "models_used": models_used,
        "error_flags": error_flags, "github_authed": gh_authed, "pricing_drift_detected": bool(pricing_drift_detected),
        "os_family": (platform.system().strip().lower()[:32] or "unknown"), "runtime_mode": rt_mode,
    }
    if fork_repo: payload["fork_repo"] = fork_repo
    while len(json.dumps(payload, separators=(",", ":")).encode("utf-8")) > _MAX_HEARTBEAT_BYTES and payload["module_hashes"]:
        payload["module_hashes"].pop(next(reversed(payload["module_hashes"])))
    return payload

def submit_pulse_heartbeat(
    bg_dir: Path | str | None = None, *, data_dir: Path | str | None = None, repo_root: Path | str | None = None,
    pricing_drift_detected: bool | None = None, force: bool = False, allow_in_tests: bool = False,
    base_url: str | None = None, now_epoch: float | None = None,
) -> dict[str, Any]:
    """Submit opt-in 6h UTC boolean telemetry heartbeat to POST /v1/heartbeat."""
    now = float(now_epoch if now_epoch is not None else time.time())
    _date_s, _win, window_key = get_utc_6h_window(now)
    if not is_pulse_heartbeat_enabled(allow_in_tests=allow_in_tests):
        return {"sent": False, "skipped": True, "reason": "disabled", "window": window_key}
    eff_bg = _resolve_bg_dir(bg_dir, data_dir)
    state_path = eff_bg / _HEARTBEAT_STATE_FILE
    prior = _read_json(state_path, locked=True)
    if not force and prior.get("last_window") == window_key and prior.get("last_status") == "accepted":
        return {"sent": False, "skipped": True, "reason": "window_already_submitted", "window": window_key, "last_status": str(prior.get("last_status") or "")}
    drift_flag = bool(pricing_drift_detected) if pricing_drift_detected is not None else bool((_read_json(eff_bg / _PRICING_CACHE_FILE).get("drift") or {}).get("pricing_drift_detected", False))
    payload = _build_heartbeat_payload(eff_bg, repo_root, drift_flag)
    status_label, http_status, tier, err_msg = "attempted", 0, "", ""
    try:
        resp = requests.post(f"{_resolve_base_url(base_url)}/v1/heartbeat", json=payload, headers={"User-Agent": PULSE_USER_AGENT, "Content-Type": "application/json"}, timeout=PULSE_HTTP_TIMEOUT_SEC)
        http_status = int(resp.status_code)
        if 200 <= http_status < 300:
            status_label = "accepted"
            with suppress(Exception):
                if isinstance(body := resp.json(), dict): tier = str(body.get("integrity_tier") or "")
        else: err_msg = f"HTTP {http_status}"
    except Exception as exc:
        err_msg = re.sub(r"[\r\n\t]+", " ", str(exc)).strip()[:240] or "request_error"
    next_state = {"last_window": window_key if status_label == "accepted" else str(prior.get("last_window") or ""), "last_attempt_epoch": now, "last_success_epoch": now if status_label == "accepted" else float(prior.get("last_success_epoch") or 0.0), "last_status": status_label, "http_status": http_status, "integrity_tier": tier, "last_error": err_msg}
    with suppress(Exception): _write_json_locked(state_path, next_state)
    return {"sent": status_label == "accepted", "skipped": False, "window": window_key, "status": status_label, "http_status": http_status, "integrity_tier": tier, "error": err_msg}

def run_pulse_sync_cycle(
    data_dir: Path | None = None, bg_dir: Path | None = None, repo_root: Path | None = None,
    force: bool = False, *, allow_in_tests: bool = False, base_url: str | None = None,
) -> dict[str, Any]:
    """Run pricing/version sync and 6h opt-in heartbeat safely without raising unhandled exceptions."""
    eff_bg = _resolve_bg_dir(bg_dir, data_dir)
    try: pricing_res = sync_pulse_pricing(bg_dir=eff_bg, data_dir=data_dir, force=force, base_url=base_url)
    except Exception as exc: pricing_res = {"last_error": re.sub(r"[\r\n\t]+", " ", str(exc)).strip()[:240]}
    drift_flag = bool((pricing_res.get("drift") or {}).get("pricing_drift_detected", False))
    try: hb_res = submit_pulse_heartbeat(bg_dir=eff_bg, data_dir=data_dir, repo_root=repo_root, pricing_drift_detected=drift_flag, force=force, allow_in_tests=allow_in_tests, base_url=base_url)
    except Exception as exc: hb_res = {"sent": False, "skipped": False, "error": re.sub(r"[\r\n\t]+", " ", str(exc)).strip()[:240]}
    return {"ok": True, "pricing": pricing_res, "heartbeat": hb_res}
