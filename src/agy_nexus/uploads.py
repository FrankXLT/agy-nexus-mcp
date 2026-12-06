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
            closed = True
            fh.write(data)
            fh.flush()
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except BaseException:
        if not closed:
            with suppress(OSError): os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise


def _resolve_session_scratch_dirs(clean_cid: str, brain_dir: Path | None) -> tuple[Path, Path, Path]:
    """Validate symlink-free session and scratch directories inside resolved brain root."""
    eff_brain = Path(brain_dir) if brain_dir is not None else _eff_brain_dir()
    brain_root = eff_brain.resolve()
    raw_session = eff_brain / clean_cid
    if raw_session.is_symlink():
        raise UploadPayloadError("Refusing symlinked session directory.", status_code=400)
    session_dir = raw_session.resolve()
    if session_dir == brain_root or not session_dir.is_relative_to(brain_root):
        raise UploadPayloadError("Path escapes session brain root boundary.", status_code=400)
    raw_scratch = session_dir / "scratch"
    if raw_scratch.is_symlink():
        raise UploadPayloadError("Refusing symlinked scratch directory.", status_code=400)
    scratch_dir = raw_scratch.resolve()
    if not scratch_dir.is_relative_to(brain_root) or not scratch_dir.is_relative_to(session_dir):
        raise UploadPayloadError("Path escapes session brain root boundary.", status_code=400)
    return brain_root, session_dir, scratch_dir


def _alloc_batch_dir(brain_root: Path, scratch_dir: Path, clean_label: str, now_utc: datetime) -> tuple[str, Path]:
    """Create a unique symlink-free 0700 batch directory inside `scratch_dir`."""
    base = f"uploads_{now_utc.strftime('%Y%m%d_%H%M%S')}_{clean_label}" if clean_label else f"uploads_{now_utc.strftime('%Y%m%d_%H%M%S')}"
    folder_name, seq_bump = base, 2
    for _ in range(64):
        cand = scratch_dir / folder_name
        if cand.is_symlink():
            raise UploadPayloadError("Refusing symlinked upload batch directory.", status_code=400)
        if not cand.resolve().is_relative_to(brain_root) or not cand.resolve().is_relative_to(scratch_dir):
            raise UploadPayloadError("Path escapes session scratch boundary.", status_code=400)
        try:
            cand.mkdir(parents=False, exist_ok=False, mode=0o700)
            os.chmod(cand, 0o700)
            target_dir = cand.resolve()
            if target_dir.is_symlink() or not target_dir.is_relative_to(brain_root):
                raise UploadPayloadError("Failed to allocate safe upload batch directory.", status_code=400)
            return folder_name, target_dir
        except FileExistsError:
            folder_name, seq_bump = f"{base}_{seq_bump}", seq_bump + 1
    raise UploadPayloadError("Failed to allocate safe upload batch directory.", status_code=400)


def _write_upload_batch_index(
    target_dir: Path, conv_id: str, folder_name: str, now_utc: datetime,
    total_bytes: int, clean_label: str, saved_records: list[dict[str, Any]],
) -> Path:
    index_lines = [
        f"# Scratch Upload Batch: {folder_name}", "", f"- **Session ID**: `{conv_id}`",
        f"- **Uploaded At**: {now_utc.isoformat()}",
        f"- **Batch Folder**: `~/.gemini/antigravity/brain/{conv_id}/scratch/{folder_name}/`",
        f"- **Total Files**: {len(saved_records)}",
        f"- **Total Bytes**: {total_bytes:,} bytes ({format_byte_size(total_bytes)})",
        f"- **Batch Label**: `{clean_label or 'none'}`", "", "## File Index", "",
        "| Seq | Original Filename | Saved Filename | Size | Type |",
        "| :-: | :--- | :--- | :-: | :--- |",
        *(f"| {r['seq']:02d} | `{r['original_name']}` | `{r['saved_name']}` | {r['size_formatted']} | {r['mime_type']} |" for r in saved_records),
        "",
    ]
    index_file = target_dir / "INDEX.md"
    if index_file.is_symlink() or not index_file.resolve().is_relative_to(target_dir.resolve()):
        raise UploadPayloadError("Refusing unsafe INDEX.md destination.", status_code=400)
    _write_bytes_600(index_file, "\n".join(index_lines).encode("utf-8"))
    return index_file


def save_scratch_upload_batch(
    conv_id: str, files_data: list[tuple[str, bytes, str]], label: str = "", brain_dir: Path | None = None,
) -> dict[str, Any]:
    """Save a batch of uploaded files into ~/.gemini/antigravity/brain/<conv_id>/scratch/uploads_YYYYMMDD_HHMMSS[_label]/."""
    if not validate_conv_id(conv_id):
        return {"ok": False, "status": "ERROR", "error": "Invalid conversation ID or path traversal detected."}
    clean_cid = conv_id.strip()
    try:
        brain_root, session_dir, scratch_dir = _resolve_session_scratch_dirs(clean_cid, brain_dir)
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
        saved_name = f"{idx:02d}_{clean_name}"
        if saved_name in seen_names:
            saved_name = f"{idx:02d}_{idx}_{clean_name}"
        if is_sensitive_filename(orig_name) or is_sensitive_filename(clean_name) or is_sensitive_filename(saved_name):
            return {"ok": False, "status": "ERROR", "error": f"Sensitive filename '{Path(orig_name).name}' is blocked."}
        seen_names.add(saved_name)
        planned.append((idx, orig_name, saved_name, content, mime_type))

    clean_label = label.strip().lower()
    if clean_label and not SAFE_LABEL_RE.match(clean_label):
        clean_label = re.sub(r"[^a-z0-9_-]", "", clean_label)[:32]
    session_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(session_dir, 0o700)
    scratch_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(scratch_dir, 0o700)
    now_utc = datetime.now(timezone.utc)
    try:
        folder_name, target_dir = _alloc_batch_dir(brain_root, scratch_dir, clean_label, now_utc)
    except UploadPayloadError as exc:
        return {"ok": False, "status": "ERROR", "error": str(exc)}

    saved_records: list[dict[str, Any]] = []
    for idx, orig_name, saved_name, content, mime_type in planned:
        dest_file = target_dir / saved_name
        if dest_file.is_symlink():
            return {"ok": False, "status": "ERROR", "error": f"Refusing symlinked destination file: {saved_name}"}
        resolved_dest = dest_file.resolve()
        if not resolved_dest.is_relative_to(brain_root) or not resolved_dest.is_relative_to(target_dir):
            return {"ok": False, "status": "ERROR", "error": "Destination path escapes upload batch boundary."}
        _write_bytes_600(dest_file, content)
        file_sz = len(content)
        saved_records.append({
            "seq": idx, "original_name": orig_name, "saved_name": saved_name, "bytes": file_sz,
            "size_formatted": format_byte_size(file_sz), "mime_type": mime_type or "application/octet-stream",
            "is_image": dest_file.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS,
        })

    index_file = _write_upload_batch_index(target_dir, clean_cid, folder_name, now_utc, total_bytes, clean_label, saved_records)
    return {
        "ok": True, "status": "UPLOADED", "conversation_id": clean_cid, "folder_name": folder_name,
        "batch_folder": str(target_dir), "relative_folder": f"scratch/{folder_name}",
        "file_count": len(saved_records), "total_bytes": total_bytes,
        "total_size_formatted": format_byte_size(total_bytes),
        "app_prompt": f"Evaluate the {len(saved_records)} uploaded files in ~/.gemini/antigravity/brain/{clean_cid}/scratch/{folder_name}/ (see INDEX.md for sequence order).",
        "index_file": str(index_file), "files": saved_records,
    }


def list_scratch_upload_batches(conv_id: str, brain_dir: Path | None = None) -> list[dict[str, Any]]:
    """Scan and list all timestamped upload batches in ~/.gemini/antigravity/brain/<conv_id>/scratch/uploads_*/."""
    if not validate_conv_id(conv_id):
        return []
    clean_cid = conv_id.strip()
    try:
        brain_root, _, scratch_dir = _resolve_session_scratch_dirs(clean_cid, brain_dir)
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
            total_bytes = sum(f.stat().st_size for f in files)
            idx_file = d / "INDEX.md"
            signed_images = []
            for img in sorted(files, key=lambda f: f.name):
                if img.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS:
                    rel_p = f"scratch/{d.name}/{img.name}"
                    try:
                        img_mtime = float(img.stat().st_mtime)
                    except OSError:
                        img_mtime = 0.0
                    signed_images.append({
                        "name": img.name, "rel_path": rel_p, "scope": f"brain:{clean_cid}",
                        "mtime": img_mtime, "signed_url": sign_media_url(f"brain:{clean_cid}", rel_p, relative=True),
                    })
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
    """Normalize session key string, converting 'auto' sentinel to empty string."""
    val = str(raw or "").strip()
    return "" if val.lower() == "auto" else val


def _hdr_get(headers: Any, name: str) -> str | None:
    """Case-insensitive header lookup supporting Starlette Headers and plain dicts."""
    val = headers.get(name) if hasattr(headers, "get") else None
    if val is not None:
        return str(val)
    low = name.lower()
    return next((str(v) for k, v in headers.items() if str(k).lower() == low), None) if hasattr(headers, "items") else None


async def _read_upload_bytes(req: Request, wire_limit: int, payload_limit: int) -> bytes:
    """Read request stream incrementally and abort with 413 before exceeding `wire_limit`."""
    stream_fn, body_fn = getattr(req, "stream", None), getattr(req, "body", None)
    if callable(stream_fn):
        chunks, total = [], 0
        async for chunk in stream_fn():
            if not chunk:
                continue
            total += len(chunk)
            if total > wire_limit:
                raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(payload_limit)} limit.", status_code=413)
            chunks.append(chunk)
        return b"".join(chunks)
    if callable(body_fn):
        raw = await body_fn()
        if len(raw) > wire_limit:
            raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(payload_limit)} limit.", status_code=413)
        return raw
    return b""


def _extract_upload_meta(src: Any) -> tuple[str, str, str]:
    return (
        str(src.get("label") or "").strip(),
        str(src.get("project_id") or src.get("project_slug") or "").strip(),
        _norm_session_key(src.get("conversation_id") or src.get("conv_id") or src.get("session_id")),
    )


async def _parse_upload_body(req: Request, max_bytes: int | None = None) -> tuple[list[tuple[str, bytes, str]], str, str, str]:
    """Parse multipart/form-data or JSON upload body into `(files_data, label, project_id, conv_id)`."""
    eff_max = MAX_BATCH_BYTES if max_bytes is None else max_bytes
    wire_limit = eff_max + _WIRE_WRAPPER_ALLOWANCE
    if (raw_cl := _hdr_get(req.headers, "content-length")) is not None:
        try:
            cl_val = int(raw_cl.strip())
        except ValueError as exc:
            raise UploadPayloadError("Invalid Content-Length header.", status_code=400) from exc
        if cl_val < 0:
            raise UploadPayloadError("Invalid Content-Length header.", status_code=400)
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
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": raw_body, "more_body": False}
                return {"type": "http.disconnect"}
            form = await Request(req.scope, _replay).form(max_files=MAX_BATCH_FILES + 5, max_fields=50)
        else:
            form = await req.form(max_files=MAX_BATCH_FILES + 5, max_fields=50)
        label, project_id, conv_id = _extract_upload_meta(form)
        total_file_bytes = 0
        for _, val in form.multi_items():
            if hasattr(val, "filename") and hasattr(val, "read"):
                try:
                    data = await val.read()
                finally:
                    if hasattr(val, "close"):
                        await val.close()
                total_file_bytes += len(data)
                if total_file_bytes > eff_max:
                    raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
                if val.filename:
                    files_data.append((val.filename, data, getattr(val, "content_type", "") or ""))
        return files_data, label, project_id, conv_id

    body = json.loads(raw_body.decode("utf-8"))
    if not isinstance(body, dict):
        raise ValueError("JSON object body required.")
    label, project_id, conv_id = _extract_upload_meta(body)
    items = body.get("files", [])
    if not isinstance(items, list):
        raise ValueError("JSON 'files' array required.")
    if len(items) > MAX_BATCH_FILES:
        raise UploadPayloadError(f"Batch file count ({len(items)}) exceeds limit ({MAX_BATCH_FILES}).", status_code=400)
    total_decoded = 0
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each file entry must be a JSON object.")
        fname, b64 = str(item.get("name") or "file.bin"), str(item.get("content_base64") or "")
        if b64:
            compact_b64 = re.sub(r"\s+", "", b64)
            if (len(compact_b64) * 3) // 4 > eff_max - total_decoded + 4:
                raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
            try:
                raw_bytes = base64.b64decode(compact_b64, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValueError(f"Invalid base64 content for '{fname}'.") from exc
        else:
            raw_bytes = str(item.get("content") or "").encode("utf-8")
        total_decoded += len(raw_bytes)
        if total_decoded > eff_max:
            raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
        files_data.append((fname, raw_bytes, str(item.get("type") or "")))
    return files_data, label, project_id, conv_id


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

    try:
        projects = build_project_session_tree(active_only=False, limit=200).get("projects") or []
    except Exception:
        projects = []
    pid_low = clean_pid.lower()
    matched_projs = next((m for m in (
        [p for p in projects if str(p.get("project_id") or "") == clean_pid],
        [p for p in projects if str(p.get("project_id") or "").lower() == pid_low],
        [p for p in projects if str(p.get("project_slug") or "").strip().lower() == pid_low],
        [p for p in projects if str(p.get("project_name") or "").strip().lower() == pid_low],
    ) if m), [])
    for proj in matched_projs:
        sessions = sorted(proj.get("sessions") or [], key=lambda s: float(s.get("last_updated_ts") or 0.0), reverse=True)
        for s in sessions:
            cand = str(s.get("conversation_id") or s.get("session_id") or "").strip()
            if _is_usable(cand, str(s.get("status") or ""), bool(s.get("is_retired"))):
                return cand, None

    with cfg._STATE_LOCK:
        contexts, pid_map, selected = dict(cfg.SESSION_STATE.get("active_contexts") or {}), dict(cfg.SESSION_STATE.get("session_project_map") or {}), str(cfg.SESSION_STATE.get("selected_session") or "").strip()
    slot_cands = sorted(
        ((float(sl.get("last_used_at") or 0.0), str(sl.get("conversation_id") or cid).strip())
         for cid, sl in contexts.items() if isinstance(sl, dict) and str(sl.get("project_id") or "").strip().lower() == pid_low),
        reverse=True,
    )
    for _, cand in slot_cands:
        if _is_usable(cand):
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
    auth = authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, extra_passphrase=query_pass, scope=scope)
    if auth is None:
        await _send_json(scope, receive, send, {"ok": False, "status": "UNAUTHORIZED", "error": "Authentication required. Sign in with Passkey or approved-IP recovery password."}, 401)
        return None
    if await reject_if_cookie_csrf(send, auth, "POST", headers, scope):
        return None
    return qs_map


async def _parse_upload_or_respond(scope: dict[str, Any], receive: Any, send: Any) -> tuple[list[tuple[str, bytes, str]], str, str, str] | None:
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
    parsed = await _parse_upload_or_respond(scope, receive, send)
    if parsed is None:
        return
    files_data, label, _, _ = parsed
    result = await anyio.to_thread.run_sync(functools.partial(save_scratch_upload_batch, conv_id, files_data, label=label, brain_dir=_eff_brain_dir()))
    await _send_json(scope, receive, send, result, 200 if result.get("ok") else 400)


async def handle_workspace_upload_request(scope: dict[str, Any], receive: Any, send: Any, headers: list[tuple[bytes, bytes]]) -> None:
    """Handle POST /web/api/workspaces/upload resolving explicit `conversation_id` or canonical `project_id`."""
    qs_map = await _authorize_upload_request(scope, receive, send, headers)
    if qs_map is None:
        return
    parsed = await _parse_upload_or_respond(scope, receive, send)
    if parsed is None:
        return
    files_data, body_label, body_pid, body_cid = parsed
    eff_pid = body_pid or (qs_map.get("project_id", [""])[0] or qs_map.get("project_slug", [""])[0] or "").strip()
    eff_cid = body_cid or _norm_session_key(qs_map.get("conversation_id", [""])[0] or qs_map.get("conv_id", [""])[0] or qs_map.get("session_id", [""])[0])
    eff_label = body_label or (qs_map.get("label", [""])[0] or "").strip()

    resolved_cid, resolve_err = await anyio.to_thread.run_sync(resolve_upload_target_session, eff_cid, eff_pid)
    if resolve_err or not resolved_cid:
        await _send_json(scope, receive, send, {"ok": False, "status": "ERROR", "project_id": eff_pid, "error": resolve_err or "Target session not found."}, 400 if (eff_cid or not eff_pid) else 404)
        return
    result = await anyio.to_thread.run_sync(functools.partial(save_scratch_upload_batch, resolved_cid, files_data, label=eff_label, brain_dir=_eff_brain_dir()))
    result["project_id"] = eff_pid or str((cfg.SESSION_STATE.get("session_project_map") or {}).get(resolved_cid) or "")
    await _send_json(scope, receive, send, result, 200 if result.get("ok") else 400)
