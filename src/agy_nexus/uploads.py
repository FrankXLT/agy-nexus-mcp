#!/usr/bin/env python3
"""agy_nexus.uploads — Session Scratch Batch Uploads Handler, Traversal Guards & INDEX.md Generation."""

from __future__ import annotations

import base64, binascii, functools, json, os, re, tempfile, urllib.parse
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse

import agy_nexus.config as cfg
from agy_nexus.config import AGY_BRAIN_DIR
from agy_nexus.hygiene import is_sensitive_filename
from agy_nexus.media import ALLOWED_MEDIA_EXTENSIONS, sign_media_url
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.web_auth_routes import authorize_web_request, reject_if_cookie_csrf, reject_unapproved_password_header

_INITIAL_BRAIN_DIR = AGY_BRAIN_DIR
MAX_BATCH_FILES, MAX_BATCH_BYTES, _WIRE_WRAPPER_ALLOWANCE = 30, 200 * 1024 * 1024, 4096
SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
SAFE_LABEL_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
_SCRATCHPAD_SENTINELS = frozenset({"project_scratchpad", "__project_scratchpad__"})


class UploadPayloadError(ValueError):
    """Upload payload or header error carrying an HTTP status code."""
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def validate_conv_id(conv_id: str) -> bool:
    """Validate conversation ID format against path traversal attacks."""
    if not conv_id or not isinstance(conv_id, str):
        return False
    clean = conv_id.strip()
    return bool(SAFE_ID_RE.match(clean) and ".." not in clean and "/" not in clean and "\\" not in clean)


def sanitize_filename(name: str, fallback_idx: int = 1) -> str:
    """Sanitize filename to safe ASCII/alphanumeric characters while preserving extension."""
    stem = re.sub(r"[^a-zA-Z0-9_.-]", "_", Path(name).name).strip("._")
    return (stem or f"file_{fallback_idx:02d}.bin")[:80]


def format_byte_size(num_bytes: int) -> str:
    """Format bytes into human-readable string."""
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{int(val)} B" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def _write_bytes_600(path: Path, data: bytes) -> None:
    """Atomically write bytes to `path` with 0600 permissions, refusing symlinks."""
    if path.is_symlink():
        raise UploadPayloadError(f"Refusing symlinked file target: {path.name}", status_code=400)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path, closed = Path(tmp_name), False
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as fh:
            closed = True; fh.write(data); fh.flush()
        os.replace(tmp_path, path); os.chmod(path, 0o600)
    except BaseException:
        if not closed:
            with suppress(OSError): os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise


def _sanitize_project_slug(project_slug: str) -> str:
    """Validate and sanitize `project_slug` to `[a-zA-Z0-9_-]{1,64}`, rejecting traversal tokens."""
    raw = (project_slug or "").strip()
    if not raw or raw in (".", "..") or ".." in raw or "/" in raw or "\\" in raw:
        return ""
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", raw)[:64]
    return "" if not clean or clean in (".", "..") else clean


def _resolve_nested_dirs(brain_dir: Path | None, *parts: str) -> tuple[Path, list[Path]]:
    """Validate a chain of symlink-free subdirectories inside resolved brain root."""
    eff_brain = Path(brain_dir) if brain_dir is not None else _eff_brain_dir()
    brain_root = eff_brain.resolve()
    cur, chain = brain_root, []
    for part in parts:
        raw = cur / part
        if raw.is_symlink():
            raise UploadPayloadError(f"Refusing symlinked {part} directory.", status_code=400)
        nxt = raw.resolve()
        if nxt == cur or not nxt.is_relative_to(cur) or not nxt.is_relative_to(brain_root):
            raise UploadPayloadError("Path escapes session brain root boundary.", status_code=400)
        chain.append(nxt)
        cur = nxt
    return brain_root, chain


def _alloc_batch_dir(brain_root: Path, scratch_dir: Path, clean_label: str, now_utc: datetime) -> tuple[str, Path]:
    """Create a unique symlink-free 0700 batch directory inside `scratch_dir`."""
    base = f"uploads_{now_utc.strftime('%Y%m%d_%H%M%S')}_{clean_label}" if clean_label else f"uploads_{now_utc.strftime('%Y%m%d_%H%M%S')}"
    folder_name, seq_bump = base, 2
    for _ in range(64):
        cand = scratch_dir / folder_name
        if cand.is_symlink() or not cand.resolve().is_relative_to(brain_root) or not cand.resolve().is_relative_to(scratch_dir):
            raise UploadPayloadError("Refusing unsafe or symlinked upload batch directory.", status_code=400)
        try:
            cand.mkdir(parents=False, exist_ok=False, mode=0o700); os.chmod(cand, 0o700)
            target_dir = cand.resolve()
            if target_dir.is_symlink() or not target_dir.is_relative_to(brain_root):
                raise UploadPayloadError("Failed to allocate safe upload batch directory.", status_code=400)
            return folder_name, target_dir
        except FileExistsError:
            folder_name, seq_bump = f"{base}_{seq_bump}", seq_bump + 1
    raise UploadPayloadError("Failed to allocate safe upload batch directory.", status_code=400)


def _write_upload_batch_index(
    target_dir: Path, target_label: str, target_value: str, batch_display: str,
    folder_name: str, now_utc: datetime, total_bytes: int, clean_label: str, saved_records: list[dict[str, Any]],
) -> Path:
    """Write INDEX.md manifest inside `target_dir` with 0600 permissions."""
    index_lines = [
        f"# Scratch Upload Batch: {folder_name}", "", f"- **{target_label}**: `{target_value}`",
        f"- **Uploaded At**: {now_utc.isoformat()}", f"- **Batch Folder**: `{batch_display}`",
        f"- **Total Files**: {len(saved_records)}", f"- **Total Bytes**: {total_bytes:,} bytes ({format_byte_size(total_bytes)})",
        f"- **Batch Label**: `{clean_label or 'none'}`", "", "## File Index", "",
        "| Seq | Original Filename | Saved Filename | Size | Type |", "| :-: | :--- | :--- | :-: | :--- |",
        *(f"| {r['seq']:02d} | `{r['original_name']}` | `{r['saved_name']}` | {r['size_formatted']} | {r['mime_type']} |" for r in saved_records), "",
    ]
    index_file = target_dir / "INDEX.md"
    if index_file.is_symlink() or not index_file.resolve().is_relative_to(target_dir.resolve()):
        raise UploadPayloadError("Refusing unsafe INDEX.md destination.", status_code=400)
    _write_bytes_600(index_file, "\n".join(index_lines).encode("utf-8"))
    return index_file


def _write_upload_batch_common(
    brain_dir: Path | None, parts: tuple[str, ...], files_data: list[tuple[str, bytes, str]], label: str,
    target_label: str, target_value: str, batch_prefix: str, media_scope: str,
) -> dict[str, Any]:
    """Validate, atomically persist with 0700/0600 modes, and index a scratch upload batch."""
    try:
        brain_root, parent_dirs = _resolve_nested_dirs(brain_dir, *parts)
    except UploadPayloadError as exc:
        return {"ok": False, "status": "ERROR", "error": str(exc)}
    if not files_data:
        return {"ok": False, "status": "ERROR", "error": "No files provided in upload batch."}
    if len(files_data) > MAX_BATCH_FILES:
        return {"ok": False, "status": "ERROR", "error": f"Batch file count ({len(files_data)}) exceeds limit ({MAX_BATCH_FILES})."}
    total_bytes = sum(len(content) for _, content, _ in files_data)
    if total_bytes > MAX_BATCH_BYTES:
        return {"ok": False, "status": "ERROR", "error": f"Batch total size ({format_byte_size(total_bytes)}) exceeds 200 MB limit."}
    planned, seen_names = [], set()
    for idx, (orig_name, content, mime_type) in enumerate(files_data, 1):
        clean_name = sanitize_filename(orig_name, fallback_idx=idx)
        saved_name = f"{idx:02d}_{idx}_{clean_name}" if f"{idx:02d}_{clean_name}" in seen_names else f"{idx:02d}_{clean_name}"
        if is_sensitive_filename(orig_name) or is_sensitive_filename(clean_name) or is_sensitive_filename(saved_name):
            return {"ok": False, "status": "ERROR", "error": f"Sensitive filename '{Path(orig_name).name}' is blocked."}
        seen_names.add(saved_name)
        planned.append((idx, orig_name, saved_name, content, mime_type))
    clean_label = label.strip().lower()
    if clean_label and not SAFE_LABEL_RE.match(clean_label):
        clean_label = re.sub(r"[^a-z0-9_-]", "", clean_label)[:32]
    for d in parent_dirs:
        d.mkdir(parents=True, exist_ok=True, mode=0o700); os.chmod(d, 0o700)
    now_utc = datetime.now(timezone.utc)
    try:
        folder_name, target_dir = _alloc_batch_dir(brain_root, parent_dirs[-1], clean_label, now_utc)
    except UploadPayloadError as exc:
        return {"ok": False, "status": "ERROR", "error": str(exc)}
    saved_records: list[dict[str, Any]] = []
    for idx, orig_name, saved_name, content, mime_type in planned:
        dest_file = target_dir / saved_name
        if dest_file.is_symlink() or not dest_file.resolve().is_relative_to(brain_root) or not dest_file.resolve().is_relative_to(target_dir):
            return {"ok": False, "status": "ERROR", "error": f"Refusing unsafe/symlinked destination file: {saved_name}"}
        _write_bytes_600(dest_file, content)
        file_sz, is_img = len(content), dest_file.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS
        rec: dict[str, Any] = {"seq": idx, "original_name": orig_name, "saved_name": saved_name, "bytes": file_sz, "size_formatted": format_byte_size(file_sz), "mime_type": mime_type or "application/octet-stream", "is_image": is_img}
        if is_img and media_scope:
            rec["signed_url"] = sign_media_url(media_scope, f"scratch/{folder_name}/{saved_name}", relative=True)
        saved_records.append(rec)
    batch_display = f"{batch_prefix}/{folder_name}/"
    index_file = _write_upload_batch_index(target_dir, target_label, target_value, batch_display, folder_name, now_utc, total_bytes, clean_label, saved_records)
    return {
        "ok": True, "status": "UPLOADED", "folder_name": folder_name, "batch_folder": str(target_dir),
        "relative_folder": f"scratch/{folder_name}", "file_count": len(saved_records), "total_bytes": total_bytes,
        "total_size_formatted": format_byte_size(total_bytes),
        "app_prompt": f"Evaluate the {len(saved_records)} uploaded files in {batch_display} (see INDEX.md for sequence order).",
        "index_file": str(index_file), "files": saved_records,
    }


def save_scratch_upload_batch(
    conv_id: str, files_data: list[tuple[str, bytes, str]], label: str = "", brain_dir: Path | None = None,
) -> dict[str, Any]:
    """Save a batch of uploaded files into ~/.gemini/antigravity/brain/<conv_id>/scratch/uploads_YYYYMMDD_HHMMSS[_label]/."""
    if not validate_conv_id(conv_id):
        return {"ok": False, "status": "ERROR", "error": "Invalid conversation ID or path traversal detected."}
    clean_cid = conv_id.strip()
    res = _write_upload_batch_common(brain_dir, (clean_cid, "scratch"), files_data, label, "Session ID", clean_cid, f"~/.gemini/antigravity/brain/{clean_cid}/scratch", f"brain:{clean_cid}")
    if res.get("ok"):
        res["conversation_id"] = clean_cid
    return res


def save_project_scratchpad_upload_batch(
    project_slug: str, files_data: list[tuple[str, bytes, str]], label: str = "", brain_dir: Path | None = None, project_id: str = "",
) -> dict[str, Any]:
    """Save a batch of uploaded files into ~/.gemini/antigravity/brain/.projects/<slug>/scratch/uploads_YYYYMMDD_HHMMSS[_label]/."""
    if not (clean_slug := _sanitize_project_slug(project_slug)):
        return {"ok": False, "status": "ERROR", "error": "Invalid project slug or path traversal detected."}
    res = _write_upload_batch_common(brain_dir, (".projects", clean_slug, "scratch"), files_data, label, "Project Slug", clean_slug, f"~/.gemini/antigravity/brain/.projects/{clean_slug}/scratch", f"project:{clean_slug}")
    if res.get("ok"):
        res.update({"target_mode": "project_scratchpad", "project_id": (project_id or "").strip(), "project_slug": clean_slug, "conversation_id": "", "media_scope": f"project:{clean_slug}"})
    return res


def list_scratch_upload_batches(conv_id: str, brain_dir: Path | None = None) -> list[dict[str, Any]]:
    """Scan and list all timestamped upload batches in ~/.gemini/antigravity/brain/<conv_id>/scratch/uploads_*/."""
    if not validate_conv_id(conv_id):
        return []
    clean_cid = conv_id.strip()
    try:
        brain_root, (_, scratch_dir) = _resolve_nested_dirs(brain_dir, clean_cid, "scratch")
    except UploadPayloadError:
        return []
    if not scratch_dir.is_dir():
        return []
    batches: list[dict[str, Any]] = []
    for d in sorted(scratch_dir.glob("uploads_*"), reverse=True):
        if d.is_symlink() or not d.is_dir() or not d.resolve().is_relative_to(brain_root):
            continue
        try:
            files = [f for f in d.iterdir() if f.is_file() and not f.is_symlink() and f.name != "INDEX.md"]
            total_bytes, idx_file, signed_images = sum(f.stat().st_size for f in files), d / "INDEX.md", []
            for img in sorted(files, key=lambda f: f.name):
                if img.suffix.lower() not in ALLOWED_MEDIA_EXTENSIONS:
                    continue
                rel_p, img_mtime = f"scratch/{d.name}/{img.name}", 0.0
                with suppress(OSError): img_mtime = float(img.stat().st_mtime)
                signed_images.append({"name": img.name, "rel_path": rel_p, "scope": f"brain:{clean_cid}", "mtime": img_mtime, "signed_url": sign_media_url(f"brain:{clean_cid}", rel_p, relative=True)})
            batches.append({
                "folder_name": d.name, "folder_path": str(d), "relative_folder": f"scratch/{d.name}",
                "file_count": len(files), "total_bytes": total_bytes, "total_size_formatted": format_byte_size(total_bytes),
                "index_file": str(idx_file) if (idx_file.is_file() and not idx_file.is_symlink()) else "",
                "signed_images": signed_images,
                "app_prompt": f"Evaluate the {len(files)} uploaded files in ~/.gemini/antigravity/brain/{clean_cid}/scratch/{d.name}/ (see INDEX.md for sequence order).",
            })
        except Exception:
            continue
    return batches


def _eff_brain_dir() -> Path:
    """Resolve active brain root respecting monkeypatches on either uploads or config."""
    return AGY_BRAIN_DIR if AGY_BRAIN_DIR != _INITIAL_BRAIN_DIR else cfg.AGY_BRAIN_DIR


def _norm_session_key(raw: Any) -> str:
    """Normalize session key string, converting 'auto' and scratchpad sentinels to empty string."""
    val = str(raw or "").strip()
    return "" if val.lower() in ("auto", *_SCRATCHPAD_SENTINELS) else val


def _hdr_get(headers: Any, name: str) -> str | None:
    """Case-insensitive header lookup supporting Starlette Headers and plain dicts."""
    if (val := headers.get(name) if hasattr(headers, "get") else None) is not None:
        return str(val)
    low = name.lower()
    return next((str(v) for k, v in headers.items() if str(k).lower() == low), None) if hasattr(headers, "items") else None


async def _read_upload_bytes(req: Request, wire_limit: int, payload_limit: int) -> bytes:
    """Read request stream incrementally and abort with 413 before exceeding `wire_limit`."""
    stream_fn, body_fn = getattr(req, "stream", None), getattr(req, "body", None)
    if callable(stream_fn):
        chunks, total = [], 0
        async for chunk in stream_fn():
            if chunk:
                if (total := total + len(chunk)) > wire_limit:
                    raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(payload_limit)} limit.", status_code=413)
                chunks.append(chunk)
        return b"".join(chunks)
    if callable(body_fn):
        if len(raw := await body_fn()) > wire_limit:
            raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(payload_limit)} limit.", status_code=413)
        return raw
    return b""


def _extract_upload_meta(src: Any) -> dict[str, str]:
    """Extract normalized upload metadata (`label`, `project_id`, `project_slug`, `conv_id`, `target_mode`)."""
    raw_mode = str(src.get("target_mode") or "").strip().lower()
    raw_sess = str(src.get("conversation_id") or src.get("conv_id") or src.get("session_id") or "").strip()
    is_pad = raw_sess.lower() in _SCRATCHPAD_SENTINELS or raw_mode == "project_scratchpad"
    return {
        "label": str(src.get("label") or "").strip(), "project_id": str(src.get("project_id") or "").strip(),
        "project_slug": str(src.get("project_slug") or "").strip(), "conv_id": _norm_session_key(raw_sess),
        "target_mode": "project_scratchpad" if is_pad else ("session" if raw_mode == "session" else ""),
    }


async def _parse_upload_body(req: Request, max_bytes: int | None = None) -> tuple[list[tuple[str, bytes, str]], dict[str, str]]:
    """Parse multipart/form-data or JSON upload body into `(files_data, meta)`."""
    eff_max = MAX_BATCH_BYTES if max_bytes is None else max_bytes
    wire_limit = eff_max + _WIRE_WRAPPER_ALLOWANCE
    if (raw_cl := _hdr_get(req.headers, "content-length")) is not None:
        try:
            if (cl_val := int(raw_cl.strip())) < 0: raise ValueError
        except ValueError as exc:
            raise UploadPayloadError("Invalid Content-Length header.", status_code=400) from exc
        if cl_val > wire_limit:
            raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)

    raw_body = await _read_upload_bytes(req, wire_limit, eff_max)
    content_type = (_hdr_get(req.headers, "content-type") or "").lower()
    files_data: list[tuple[str, bytes, str]] = []
    if "multipart/form-data" in content_type:
        if hasattr(req, "scope"):
            sent = False
            async def _replay() -> dict[str, Any]:
                nonlocal sent
                if sent: return {"type": "http.disconnect"}
                sent = True; return {"type": "http.request", "body": raw_body, "more_body": False}
            form = await Request(req.scope, _replay).form(max_files=MAX_BATCH_FILES + 5, max_fields=50)
        else:
            form = await req.form(max_files=MAX_BATCH_FILES + 5, max_fields=50)
        meta, total_file_bytes = _extract_upload_meta(form), 0
        for _, val in form.multi_items():
            if not (hasattr(val, "filename") and hasattr(val, "read")):
                continue
            try: data = await val.read()
            finally:
                if hasattr(val, "close"): await val.close()
            if (total_file_bytes := total_file_bytes + len(data)) > eff_max:
                raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
            if val.filename:
                files_data.append((val.filename, data, getattr(val, "content_type", "") or ""))
        return files_data, meta

    body = json.loads(raw_body.decode("utf-8"))
    if not isinstance(body, dict):
        raise ValueError("JSON object body required.")
    meta, items = _extract_upload_meta(body), body.get("files", [])
    if not isinstance(items, list):
        raise ValueError("JSON 'files' array required.")
    if len(items) > MAX_BATCH_FILES:
        raise UploadPayloadError(f"Batch file count ({len(items)}) exceeds limit ({MAX_BATCH_FILES}).", status_code=400)
    total_decoded = 0
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each file entry must be a JSON object.")
        fname = str(item.get("name") or "file.bin")
        if b64 := str(item.get("content_base64") or ""):
            compact_b64 = re.sub(r"\s+", "", b64)
            if (len(compact_b64) * 3) // 4 > eff_max - total_decoded + 4:
                raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
            try: raw_bytes = base64.b64decode(compact_b64, validate=True)
            except (binascii.Error, ValueError) as exc: raise ValueError(f"Invalid base64 content for '{fname}'.") from exc
        else:
            raw_bytes = str(item.get("content") or "").encode("utf-8")
        if (total_decoded := total_decoded + len(raw_bytes)) > eff_max:
            raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
        files_data.append((fname, raw_bytes, str(item.get("type") or "")))
    return files_data, meta


def resolve_upload_target_session(conv_id: str = "", project_id: str = "") -> tuple[str, str | None]:
    """Resolve explicit `conv_id` or the most recent non-retired session for `project_id`."""
    if clean_cid := _norm_session_key(conv_id):
        return (clean_cid, None) if validate_conv_id(clean_cid) else ("", "Invalid conversation ID.")
    clean_pid = (project_id or "").strip()
    if not clean_pid:
        return "", "Missing conversation_id or project_id."
    eff_brain = _eff_brain_dir()
    from agy_nexus.retirement import is_session_retired
    from agy_nexus.session_tree import build_project_session_tree

    def _is_usable(cid: str, status: str = "", is_retired: bool = False) -> bool:
        return bool(cid and validate_conv_id(cid) and not is_retired and status.upper() != "RETIRED" and not is_session_retired(cid, eff_brain))

    projects: list[dict[str, Any]] = []
    with suppress(Exception):
        projects = build_project_session_tree(active_only=False, limit=200).get("projects") or []
    pid_low = clean_pid.lower()
    matched_projs = next((m for m in (
        [p for p in projects if str(p.get("project_id") or "") == clean_pid],
        [p for p in projects if str(p.get("project_id") or "").lower() == pid_low],
        [p for p in projects if str(p.get("project_slug") or "").strip().lower() == pid_low],
        [p for p in projects if str(p.get("project_name") or "").strip().lower() == pid_low],
    ) if m), [])
    for proj in matched_projs:
        for s in sorted(proj.get("sessions") or [], key=lambda x: float(x.get("last_updated_ts") or 0.0), reverse=True):
            cand = str(s.get("conversation_id") or s.get("session_id") or "").strip()
            if _is_usable(cand, str(s.get("status") or ""), bool(s.get("is_retired"))):
                return cand, None
    with cfg._STATE_LOCK:
        contexts, pid_map, selected = dict(cfg.SESSION_STATE.get("active_contexts") or {}), dict(cfg.SESSION_STATE.get("session_project_map") or {}), str(cfg.SESSION_STATE.get("selected_session") or "").strip()
    slot_cands = sorted(((float(sl.get("last_used_at") or 0.0), str(sl.get("conversation_id") or cid).strip()) for cid, sl in contexts.items() if isinstance(sl, dict) and str(sl.get("project_id") or "").strip().lower() == pid_low), reverse=True)
    if cand := next((c for _, c in slot_cands if _is_usable(c)), ""):
        return cand, None
    map_cands = [str(cid).strip() for cid, pv in pid_map.items() if str(pv or "").strip().lower() == pid_low and _is_usable(str(cid).strip())]
    if map_cands:
        return (selected if selected in map_cands else map_cands[-1]), None
    return "", f"No non-retired session found for project '{clean_pid}'. Select or start a session first."


async def _send_json(scope: dict[str, Any], receive: Any, send: Any, payload: dict[str, Any], status_code: int) -> None:
    """Send a Starlette JSONResponse over ASGI."""
    await JSONResponse(payload, status_code=status_code)(scope, receive, send)


async def _authorize_upload_request(scope: dict[str, Any], receive: Any, send: Any, headers: list[tuple[bytes, bytes]]) -> dict[str, list[str]] | None:
    """Validate recovery/passkey auth and CSRF for upload POST routes; return query map or None."""
    qs_map = urllib.parse.parse_qs((scope.get("query_string") or b"").decode("latin-1"), keep_blank_values=True)
    query_pass = (qs_map.get("passphrase", [""])[0] or "").strip()
    if await reject_unapproved_password_header(send, headers, scope, extra_passphrase=query_pass, method="POST"):
        return None
    if (auth := authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, extra_passphrase=query_pass, scope=scope)) is None:
        await _send_json(scope, receive, send, {"ok": False, "status": "UNAUTHORIZED", "error": "Authentication required. Sign in with Passkey or approved-IP recovery password."}, 401)
        return None
    return None if await reject_if_cookie_csrf(send, auth, "POST", headers, scope) else qs_map


async def _parse_upload_or_respond(scope: dict[str, Any], receive: Any, send: Any) -> tuple[list[tuple[str, bytes, str]], dict[str, str]] | None:
    """Parse upload request body or send a 400/413 JSON error and return None."""
    try:
        return await _parse_upload_body(Request(scope, receive))
    except UploadPayloadError as e:
        await _send_json(scope, receive, send, {"ok": False, "status": "ERROR", "error": str(e)}, e.status_code)
    except Exception as e:
        await _send_json(scope, receive, send, {"ok": False, "status": "ERROR", "error": f"Failed parsing upload body: {e}"}, 400)
    return None


async def handle_session_upload_request(scope: dict[str, Any], receive: Any, send: Any, conv_id: str, headers: list[tuple[bytes, bytes]]) -> None:
    """Handle POST [/web]/api/sessions/{conv_id}/upload ASGI request supporting multipart/form-data and JSON bodies."""
    if await _authorize_upload_request(scope, receive, send, headers) is None:
        return
    if not validate_conv_id(conv_id):
        await _send_json(scope, receive, send, {"ok": False, "status": "BAD_REQUEST", "error": "Invalid conversation ID."}, 400)
        return
    if (parsed := await _parse_upload_or_respond(scope, receive, send)) is None:
        return
    files_data, meta = parsed
    result = await anyio.to_thread.run_sync(functools.partial(save_scratch_upload_batch, conv_id, files_data, label=meta["label"], brain_dir=_eff_brain_dir()))
    await _send_json(scope, receive, send, result, 200 if result.get("ok") else 400)


def _resolve_project_scratchpad_target(project_slug: str, project_id: str) -> tuple[str, str]:
    """Resolve `(clean_slug, project_id)` for project scratchpad uploads without requiring a live session."""
    raw_slug, raw_pid = (project_slug or "").strip(), (project_id or "").strip()
    if (not raw_slug and not raw_pid) or (raw_slug and (".." in raw_slug or "/" in raw_slug or "\\" in raw_slug)):
        return "", raw_pid
    from agy_nexus.lane_guard import resolve_project_identity
    proj = None
    for probe in (raw_slug, raw_pid):
        if probe:
            with suppress(Exception):
                proj = resolve_project_identity(probe, require_existing_dir=False)
            if proj: break
    eff_pid = raw_pid or str((proj or {}).get("project_id") or "").strip()
    if proj and str(proj.get("slug") or "").strip():
        cand_slug = str(proj["slug"]).strip()
    else:
        cand_slug = raw_slug or raw_pid
    return _sanitize_project_slug(cand_slug), eff_pid


async def handle_workspace_upload_request(scope: dict[str, Any], receive: Any, send: Any, headers: list[tuple[bytes, bytes]]) -> None:
    """Handle POST /web/api/workspaces/upload for `session` or shared `project_scratchpad` targets."""
    if (qs_map := await _authorize_upload_request(scope, receive, send, headers)) is None or (parsed := await _parse_upload_or_respond(scope, receive, send)) is None:
        return
    files_data, meta = parsed
    qs_meta = _extract_upload_meta({k: (v[0] if v else "") for k, v in qs_map.items()})
    eff_pid, eff_slug = meta["project_id"] or qs_meta["project_id"], meta["project_slug"] or qs_meta["project_slug"]
    eff_cid, eff_label = meta["conv_id"] or qs_meta["conv_id"], meta["label"] or qs_meta["label"]
    if "project_scratchpad" in (meta["target_mode"], qs_meta["target_mode"]):
        clean_slug, resolved_pid = await anyio.to_thread.run_sync(_resolve_project_scratchpad_target, eff_slug, eff_pid)
        if not clean_slug:
            await _send_json(scope, receive, send, {"ok": False, "status": "ERROR", "target_mode": "project_scratchpad", "project_id": resolved_pid, "error": "Missing or invalid project_slug/project_id for project scratchpad upload."}, 400)
            return
        res = await anyio.to_thread.run_sync(functools.partial(save_project_scratchpad_upload_batch, clean_slug, files_data, label=eff_label, brain_dir=_eff_brain_dir(), project_id=resolved_pid))
        await _send_json(scope, receive, send, res, 200 if res.get("ok") else 400)
        return
    ident = eff_pid or eff_slug
    resolved_cid, resolve_err = await anyio.to_thread.run_sync(resolve_upload_target_session, eff_cid, ident)
    if resolve_err or not resolved_cid:
        await _send_json(scope, receive, send, {"ok": False, "status": "ERROR", "project_id": ident, "error": resolve_err or "Target session not found."}, 400 if (eff_cid or not ident) else 404)
        return
    res = await anyio.to_thread.run_sync(functools.partial(save_scratch_upload_batch, resolved_cid, files_data, label=eff_label, brain_dir=_eff_brain_dir()))
    res["target_mode"], res["project_id"] = "session", ident or str((cfg.SESSION_STATE.get("session_project_map") or {}).get(resolved_cid) or "")
    await _send_json(scope, receive, send, res, 200 if res.get("ok") else 400)
