#!/usr/bin/env python3
"""
agy_nexus.image_pins — 0600 Atomic Optional-Text Image Pin & Companion Note Store.
"""

from __future__ import annotations

from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import errno, json, math, os, re, secrets, shutil, tempfile, threading, time
from pathlib import Path
from typing import Any, Iterator

import agy_nexus.config as cfg
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock, safe_fchmod_600
from agy_nexus.hygiene import is_sensitive_filename, scrub_nxl_tokens
from agy_nexus.uploads import validate_conv_id

PINS_FILENAME = "image_pins.json"
PINS_LOCK_FILENAME = ".image_pins.lock"
PINS_NOTES_FILENAME = "image_pins_notes.md"

MAX_PINS_PER_IMAGE = 50
MAX_PIN_NOTE_CHARS = 500
MAX_COMPANION_NOTE_CHARS = 4000
MAX_REL_PATH_CHARS = 512

_REPO_SCOPE_RE = re.compile(r"^[a-zA-Z0-9_.-]{1,128}$")
_PIN_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_PATH_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[Path, threading.RLock] = {}

class ImagePinStoreError(RuntimeError):
    """Raised when image pin store safety invariants (e.g. symlink checks) fail."""

def _get_thread_lock(lock_path: Path) -> threading.RLock:
    """Return a re-entrant per-path thread lock for serialized in-process access."""
    resolved = lock_path.resolve(strict=False)
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(resolved)
        if lock is None:
            lock = _PATH_LOCKS[resolved] = threading.RLock()
        return lock

def _reject_symlink(path: Path) -> None:
    """Refuse to traverse or mutate symlinked directories or store files."""
    if path.is_symlink(): raise ImagePinStoreError(f"Refusing to access symlinked path: {path.name}")

def _resolve_session_scratch(conv_id: str, brain_dir: Path | str | None = None, *, create: bool = False) -> tuple[str, Path]:
    """Validate `conv_id` and return `(clean_conv_id, scratch_dir)` inside `brain_dir`."""
    if not validate_conv_id(conv_id): raise ValueError("Invalid conversation ID or path traversal detected.")
    clean_cid = conv_id.strip()
    brain_root = Path(brain_dir if brain_dir is not None else cfg.AGY_BRAIN_DIR).resolve()
    session_dir = brain_root / clean_cid
    _reject_symlink(session_dir)
    resolved_session = session_dir.resolve()
    if resolved_session == brain_root or not resolved_session.is_relative_to(brain_root):
        raise ValueError("Conversation path escapes brain root boundary.")
    scratch_dir = resolved_session / "scratch"
    _reject_symlink(scratch_dir)
    if create:
        resolved_session.mkdir(parents=True, exist_ok=True, mode=0o700)
        scratch_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with suppress(OSError): os.chmod(scratch_dir, 0o700)
    return clean_cid, scratch_dir

def sanitize_scope(scope: str) -> str:
    """Validate and canonicalize an image scope (`brain:<cid>` or `repo:<name>`)."""
    if not isinstance(scope, str) or "\x00" in scope: raise ValueError("Invalid scope.")
    clean = scope.strip()
    if clean.startswith("brain:"):
        cid = clean[6:]
        if cid != cid.strip() or not validate_conv_id(cid): raise ValueError("Invalid brain scope conversation ID.")
        return f"brain:{cid}"
    if clean.startswith("repo:"):
        repo = clean[5:]
        if not _REPO_SCOPE_RE.match(repo) or repo in (".", "..") or ".." in repo or is_sensitive_filename(repo):
            raise ValueError("Invalid repo scope name.")
        return f"repo:{repo}"
    raise ValueError("Scope must start with 'brain:' or 'repo:'.")

def canonicalize_rel_path(rel_path: str) -> str:
    """Canonicalize relative path with forward slashes while rejecting traversal & secrets."""
    if not isinstance(rel_path, str) or "\x00" in rel_path: raise ValueError("Invalid relative path.")
    raw = rel_path.replace("\\", "/").strip().lstrip("/")
    if not raw or raw.endswith("/") or len(raw) > MAX_REL_PATH_CHARS: raise ValueError("Invalid relative path.")
    raw_parts = raw.split("/")
    if ".." in raw_parts: raise ValueError("Path traversal '..' is not allowed in rel_path.")
    parts = [p for p in raw_parts if p and p != "."]
    if not parts: raise ValueError("Empty relative path.")
    clean_rel = "/".join(parts)
    if is_sensitive_filename(clean_rel) or any(is_sensitive_filename(seg) for seg in parts):
        raise ValueError("Sensitive filename rejected.")
    return clean_rel

def make_image_key(scope: str, rel_path: str) -> tuple[str, str, str]:
    """Return `(clean_scope, clean_rel, canonical_key)` for a validated scope + path."""
    clean_scope, clean_rel = sanitize_scope(scope), canonicalize_rel_path(rel_path)
    return clean_scope, clean_rel, f"{clean_scope}::{clean_rel}"

def _clamp_pct(value: Any, axis: str) -> float:
    """Validate finite numeric coordinate and clamp into `[0.0, 100.0]` (2 decimals)."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{axis} must be a finite number.")
    try: num = float(value)
    except (TypeError, ValueError) as exc: raise ValueError(f"{axis} must be a finite number.") from exc
    if not math.isfinite(num): raise ValueError(f"{axis} must be a finite number.")
    clamped = round(max(0.0, min(100.0, num)), 2)
    return 0.0 if clamped == 0.0 else clamped

def _clean_note(note: Any, max_chars: int) -> str:
    """Scrub `nxl_` tokens and truncate optional note text cleanly."""
    if note is None: return ""
    return str(scrub_nxl_tokens(note if isinstance(note, str) else str(note))).strip()[:max_chars]

def _write_mode_600(path: Path, text: str) -> None:
    """Atomically write UTF-8 text via mkstemp, fchmod 0600, fsync, and os.replace."""
    _reject_symlink(path)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path, closed = Path(tmp_name), False
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            closed = True; fh.write(text); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if not closed:
            with suppress(OSError): os.close(fd)
        with suppress(OSError): tmp_path.unlink()
        raise

def _load_pins_doc(pins_path: Path) -> dict[str, Any]:
    """Load `image_pins.json` safely, backing up corrupt non-empty payloads."""
    if not pins_path.is_file() or pins_path.is_symlink(): return {"version": 1, "images": {}}
    try:
        loaded = json.loads(pins_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(loaded, dict) and isinstance(loaded.get("images"), dict):
            return {"version": 1, "images": {str(k): dict(v) for k, v in loaded["images"].items() if isinstance(v, dict)}}
    except Exception:
        with suppress(OSError):
            if pins_path.stat().st_size > 0:
                ts = int(datetime.now(timezone.utc).timestamp())
                shutil.copy2(pins_path, pins_path.with_name(f"image_pins.corrupt.{ts}.json"))
    return {"version": 1, "images": {}}

def _sync_notes_markdown(conv_id: str, doc: dict[str, Any], notes_path: Path) -> bool:
    """Write `scratch/image_pins_notes.md` (0600) if any pins/notes exist, else unlink stale file."""
    _reject_symlink(notes_path)
    entries = [e for e in doc.get("images", {}).values() if isinstance(e, dict) and (e.get("pins") or e.get("companion_note"))]
    if not entries:
        if notes_path.exists():
            with suppress(OSError): notes_path.unlink()
        return False
    total_pins = sum(len(e.get("pins") or []) for e in entries)
    lines = [
        f"# Image Pins & Notes (`{conv_id}`)", "",
        f"- **Updated At**: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"- **Annotated Images**: {len(entries)}", f"- **Total Pins**: {total_pins}", "",
    ]
    for entry in sorted(entries, key=lambda e: (str(e.get("scope", "")), str(e.get("rel_path", "")))):
        lines.append(f"## `{entry.get('scope', '')}` :: `{entry.get('rel_path', '')}`")
        if comp := str(entry.get("companion_note") or "").strip():
            lines.append(f"- **Companion Note**: {scrub_nxl_tokens(comp)}")
        for pin in entry.get("pins") or []:
            note_txt = str(pin.get("note") or "").strip()
            suffix = f": {scrub_nxl_tokens(note_txt)}" if note_txt else " _(no note)_"
            lines.append(f"- **#{pin.get('num', '?')}** ({pin.get('x_pct', 0):.2f}%, {pin.get('y_pct', 0):.2f}%){suffix}")
        lines.append("")
    _write_mode_600(notes_path, "\n".join(lines))
    return True

@contextmanager
def _locked_pins_doc(
    conv_id: str, *, brain_dir: Path | str | None = None, write: bool = True,
) -> Iterator[tuple[str, dict[str, Any], dict[str, bool]]]:
    """Acquire thread lock + `fcntl.flock` on `.image_pins.lock` and persist changes atomically."""
    clean_cid, scratch_dir = _resolve_session_scratch(conv_id, brain_dir, create=write)
    pins_path, lock_path, notes_path = scratch_dir / PINS_FILENAME, scratch_dir / PINS_LOCK_FILENAME, scratch_dir / PINS_NOTES_FILENAME
    for p in (pins_path, lock_path, notes_path): _reject_symlink(p)
    state = {"save": False, "notes_written": False}
    if not write and not pins_path.is_file():
        yield clean_cid, {"version": 1, "images": {}}, state
        return
    with _get_thread_lock(lock_path):
        try: fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        except OSError as exc:
            if exc.errno == errno.ELOOP: raise ImagePinStoreError(f"Refusing to open symlinked lock file: {lock_path.name}") from exc
            raise
        with os.fdopen(fd, "a+", encoding="utf-8") as lf:
            flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
            try:
                _reject_symlink(pins_path)
                doc = _load_pins_doc(pins_path)
                yield clean_cid, doc, state
                if write and state["save"]:
                    clean_doc = scrub_nxl_tokens(doc)
                    _write_mode_600(pins_path, json.dumps(clean_doc, indent=2, ensure_ascii=False) + "\n")
                    state["notes_written"] = _sync_notes_markdown(clean_cid, clean_doc, notes_path)
            finally: flock(lf.fileno(), LOCK_UN)

def _compact_pin(pin: dict[str, Any]) -> dict[str, Any]:
    """Build compact wire-safe representation for one pin, omitting empty `note`."""
    out: dict[str, Any] = {"id": str(pin["id"]), "num": int(pin["num"]), "x_pct": float(pin["x_pct"]), "y_pct": float(pin["y_pct"])}
    if note := str(pin.get("note") or "").strip(): out["note"] = note
    return out

def _compact_image_summary(key: str, entry: dict[str, Any] | None, scope: str = "", rel_path: str = "") -> dict[str, Any]:
    """Build compact wire-safe summary for an image entry, omitting empty notes."""
    if not entry: return {"key": key, "scope": scope, "rel_path": rel_path, "pin_count": 0, "pins": []}
    pins = [_compact_pin(p) for p in (entry.get("pins") or []) if isinstance(p, dict)]
    out: dict[str, Any] = {
        "key": key, "scope": str(entry.get("scope") or scope), "rel_path": str(entry.get("rel_path") or rel_path),
        "pin_count": len(pins), "pins": pins, "updated_at": float(entry.get("updated_at") or 0.0),
    }
    if comp := str(entry.get("companion_note") or "").strip(): out["companion_note"] = comp
    return out

def add_image_pin(
    conv_id: str, scope: str, rel_path: str, x_pct: float, y_pct: float,
    note: str = "", *, pin_id: str | None = None, brain_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Add an optional-text coordinate pin (`0..100%`) to an image and persist atomically (`0600`)."""
    clean_scope, clean_rel, key = make_image_key(scope, rel_path)
    cx, cy, clean_note = _clamp_pct(x_pct, "x_pct"), _clamp_pct(y_pct, "y_pct"), _clean_note(note, MAX_PIN_NOTE_CHARS)
    if pin_id is not None and (not isinstance(pin_id, str) or not _PIN_ID_RE.match(pin_id)):
        raise ValueError("Invalid pin_id format.")
    with _locked_pins_doc(conv_id, brain_dir=brain_dir, write=True) as (_, doc, state):
        now = round(time.time(), 3)
        entry = doc["images"].setdefault(key, {"scope": clean_scope, "rel_path": clean_rel, "companion_note": "", "updated_at": now, "pins": []})
        pins: list[dict[str, Any]] = entry.setdefault("pins", [])
        if len(pins) >= MAX_PINS_PER_IMAGE: raise ValueError(f"Maximum of {MAX_PINS_PER_IMAGE} pins per image reached.")
        existing_ids = {str(p.get("id")) for p in pins}
        if pin_id is not None:
            if pin_id in existing_ids: raise ValueError(f"Duplicate pin_id: {pin_id}")
            new_id = pin_id
        else:
            while (new_id := f"pin_{secrets.token_hex(4)}") in existing_ids: pass
        pin = {"id": new_id, "num": len(pins) + 1, "x_pct": cx, "y_pct": cy, "note": clean_note, "created_at": now, "updated_at": now}
        pins.append(pin); entry["updated_at"] = now; state["save"] = True
        summary = _compact_image_summary(key, entry)
    return {"ok": True, "key": key, "pin": dict(pin), "image": summary}

def update_image_pin(
    conv_id: str, scope: str, rel_path: str, pin_id: str, *,
    x_pct: float | None = None, y_pct: float | None = None, note: str | None = None, brain_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Move (`x_pct`, `y_pct`) and/or edit or clear (`note=""`) an existing pin."""
    _, _, key = make_image_key(scope, rel_path)
    cx = _clamp_pct(x_pct, "x_pct") if x_pct is not None else None
    cy = _clamp_pct(y_pct, "y_pct") if y_pct is not None else None
    clean_note = _clean_note(note, MAX_PIN_NOTE_CHARS) if note is not None else None
    with _locked_pins_doc(conv_id, brain_dir=brain_dir, write=True) as (_, doc, state):
        if not (entry := doc["images"].get(key)): raise KeyError(f"No pins found for image: {key}")
        if (target := next((p for p in (entry.get("pins") or []) if p.get("id") == pin_id), None)) is None:
            raise KeyError(f"Pin not found: {pin_id}")
        now = round(time.time(), 3)
        if cx is not None: target["x_pct"] = cx
        if cy is not None: target["y_pct"] = cy
        if clean_note is not None: target["note"] = clean_note
        target["updated_at"] = entry["updated_at"] = now; state["save"] = True
        summary, updated_pin = _compact_image_summary(key, entry), dict(target)
    return {"ok": True, "key": key, "pin": updated_pin, "image": summary}

def delete_image_pin(
    conv_id: str, scope: str, rel_path: str, pin_id: str, *, brain_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Delete a pin by ID and renumber remaining pins sequentially (`1, 2, 3, ...`)."""
    clean_scope, clean_rel, key = make_image_key(scope, rel_path)
    with _locked_pins_doc(conv_id, brain_dir=brain_dir, write=True) as (_, doc, state):
        if not (entry := doc["images"].get(key)): raise KeyError(f"No pins found for image: {key}")
        pins: list[dict[str, Any]] = entry.get("pins") or []
        new_pins = [p for p in pins if p.get("id") != pin_id]
        if len(new_pins) == len(pins): raise KeyError(f"Pin not found: {pin_id}")
        for idx, p in enumerate(new_pins, start=1): p["num"] = idx
        entry["pins"], entry["updated_at"] = new_pins, round(time.time(), 3)
        if not new_pins and not str(entry.get("companion_note") or "").strip():
            doc["images"].pop(key, None); entry = None
        summary = _compact_image_summary(key, entry, clean_scope, clean_rel); state["save"] = True
    return {"ok": True, "key": key, "deleted_id": pin_id, "image": summary}

def set_image_companion_note(
    conv_id: str, scope: str, rel_path: str, note: str = "", *, brain_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Set or clear an image's optional companion note and refresh `image_pins_notes.md`."""
    clean_scope, clean_rel, key = make_image_key(scope, rel_path)
    clean_note = _clean_note(note, MAX_COMPANION_NOTE_CHARS)
    with _locked_pins_doc(conv_id, brain_dir=brain_dir, write=True) as (_, doc, state):
        images, now = doc["images"], round(time.time(), 3)
        entry = images.get(key)
        if not clean_note:
            if entry is not None:
                entry["companion_note"], entry["updated_at"] = "", now
                if not entry.get("pins"): images.pop(key, None)
                state["save"] = True
        else:
            if entry is None: images[key] = {"scope": clean_scope, "rel_path": clean_rel, "companion_note": clean_note, "updated_at": now, "pins": []}
            else: entry["companion_note"], entry["updated_at"] = clean_note, now
            state["save"] = True
        summary = _compact_image_summary(key, images.get(key), clean_scope, clean_rel)
    return {"ok": True, "key": key, "companion_note": clean_note, "notes_md_written": state["notes_written"], "image": summary}

def get_image_pin_summary(
    conv_id: str, scope: str, rel_path: str, *, brain_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Return compact wire summary for a single image (omitting empty notes)."""
    clean_scope, clean_rel, key = make_image_key(scope, rel_path)
    with _locked_pins_doc(conv_id, brain_dir=brain_dir, write=False) as (_, doc, _):
        return _compact_image_summary(key, doc["images"].get(key), clean_scope, clean_rel)

def build_session_pins_index(conv_id: str, *, brain_dir: Path | str | None = None) -> dict[str, Any]:
    """Build compact session-wide pin lookup index keyed by `scope::rel_path`."""
    with _locked_pins_doc(conv_id, brain_dir=brain_dir, write=False) as (clean_cid, doc, _):
        images_out: dict[str, dict[str, Any]] = {}
        total_pins = 0
        for key, entry in doc.get("images", {}).items():
            if isinstance(entry, dict) and (entry.get("pins") or str(entry.get("companion_note") or "").strip()):
                summary = _compact_image_summary(key, entry)
                images_out[key] = summary
                total_pins += summary["pin_count"]
    return {"conv_id": clean_cid, "image_count": len(images_out), "total_pins": total_pins, "images": images_out}
