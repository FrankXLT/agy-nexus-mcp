#!/usr/bin/env python3
"""agy_nexus.uploads — Session Scratch Batch Uploads Handler, Traversal Guards & INDEX.md Generation."""

from __future__ import annotations

import functools, os, re, tempfile, urllib.parse
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse

import agy_nexus.config as cfg
from agy_nexus.config import AGY_BRAIN_DIR
from agy_nexus.file_lock import safe_fchmod_600
from agy_nexus.hygiene import is_sensitive_filename
from agy_nexus.media import ALLOWED_MEDIA_EXTENSIONS, sign_media_url
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.upload_targets import (
    MAX_BATCH_BYTES, MAX_BATCH_FILES, SAFE_ID_RE, UploadPayloadError, _SCRATCHPAD_SENTINELS,
    _WIRE_WRAPPER_ALLOWANCE, _extract_upload_meta, _has_traversal_chars, _hdr_get, _norm_session_key,
    _parse_upload_body, _read_upload_bytes, _resolve_project_scratchpad_target, _sanitize_project_slug,
    canonicalize_project_slug, count_project_scratchpad_captures, format_byte_size,
    resolve_project_scratchpad_target, resolve_upload_target_or_scratchpad,
    resolve_upload_target_session, validate_conv_id,
)
from agy_nexus.web_auth_routes import authorize_web_request, reject_if_cookie_csrf, reject_unapproved_password_header

_INITIAL_BRAIN_DIR = AGY_BRAIN_DIR
SAFE_LABEL_RE = re.compile(r"^[a-z0-9_-]{1,32}$")


def sanitize_filename(name: str, fallback_idx: int = 1) -> str:
    """Sanitize filename to safe ASCII/alphanumeric characters while preserving extension."""
    stem = re.sub(r"[^a-zA-Z0-9_.-]", "_", Path(name).name).strip("._")
    return (stem or f"file_{fallback_idx:02d}.bin")[:80]


def _write_bytes_600(path: Path, data: bytes) -> None:
    """Atomically write bytes to `path` with 0600 permissions, refusing symlinks."""
    if path.is_symlink():
        raise UploadPayloadError(f"Refusing symlinked file target: {path.name}", status_code=400)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path, closed = Path(tmp_name), False
    try:
        safe_fchmod_600(fd)
        with os.fdopen(fd, "wb") as fh:
            closed = True; fh.write(data); fh.flush()
        os.replace(tmp_path, path); os.chmod(path, 0o600)
    except BaseException:
        if not closed:
            with suppress(OSError): os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise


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


_MD_UNSAFE_RE = re.compile(r"[\x00-\x1f\x7f-\x9f`|\[\]()]")


def _sanitize_md_cell(value: Any, fallback: str = "-") -> str:
    """Strip control characters and Markdown table/link delimiters from an INDEX.md cell."""
    cleaned = _MD_UNSAFE_RE.sub("", str(value or "")).strip()
    return cleaned or fallback


def _cleanup_partial_batch(target_dir: Path, written_paths: list[Path]) -> None:
    """Best-effort unlink of partially written batch files and empty batch directory."""
    for p in written_paths:
        with suppress(OSError):
            if not p.is_symlink():
                p.unlink(missing_ok=True)
    with suppress(OSError):
        for extra in target_dir.iterdir():
            if not extra.is_symlink() and extra.is_file():
                extra.unlink(missing_ok=True)
        target_dir.rmdir()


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
        *(
            f"| {r['seq']:02d} | `{_sanitize_md_cell(r['original_name'], r['saved_name'])}` | `{r['saved_name']}` | {r['size_formatted']} | {_sanitize_md_cell(r['mime_type'], 'application/octet-stream')} |"
            for r in saved_records
        ),
        "",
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
    now_utc = datetime.now(timezone.utc)
    try:
        for d in parent_dirs:
            d.mkdir(parents=True, exist_ok=True, mode=0o700); os.chmod(d, 0o700)
        folder_name, target_dir = _alloc_batch_dir(brain_root, parent_dirs[-1], clean_label, now_utc)
    except UploadPayloadError as exc:
        return {"ok": False, "status": "ERROR", "error": str(exc)}
    except OSError:
        return {"ok": False, "status": "ERROR", "error": "Failed to prepare upload batch directory."}
    saved_records: list[dict[str, Any]] = []
    written_paths: list[Path] = []
    try:
        for idx, orig_name, saved_name, content, mime_type in planned:
            dest_file = target_dir / saved_name
            if dest_file.is_symlink() or not dest_file.resolve().is_relative_to(brain_root) or not dest_file.resolve().is_relative_to(target_dir):
                raise UploadPayloadError(f"Refusing unsafe/symlinked destination file: {saved_name}", status_code=400)
            _write_bytes_600(dest_file, content)
            written_paths.append(dest_file)
            file_sz, is_img = len(content), dest_file.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS
            rec: dict[str, Any] = {"seq": idx, "original_name": orig_name, "saved_name": saved_name, "bytes": file_sz, "size_formatted": format_byte_size(file_sz), "mime_type": mime_type or "application/octet-stream", "is_image": is_img}
            if is_img and media_scope:
                rec["signed_url"] = sign_media_url(media_scope, f"scratch/{folder_name}/{saved_name}", relative=True)
            saved_records.append(rec)
        batch_display = f"{batch_prefix}/{folder_name}/"
        index_file = _write_upload_batch_index(target_dir, target_label, target_value, batch_display, folder_name, now_utc, total_bytes, clean_label, saved_records)
        written_paths.append(index_file)
    except UploadPayloadError as exc:
        _cleanup_partial_batch(target_dir, written_paths)
        return {"ok": False, "status": "ERROR", "error": str(exc)}
    except OSError:
        _cleanup_partial_batch(target_dir, written_paths)
        return {"ok": False, "status": "ERROR", "error": "Failed to write upload batch to disk."}
    except Exception:
        _cleanup_partial_batch(target_dir, written_paths)
        return {"ok": False, "status": "ERROR", "error": "Unexpected error while writing upload batch."}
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
        try:
            d_res = d.resolve()
            if d.is_symlink() or not d.is_dir() or not d_res.is_relative_to(brain_root) or not d_res.is_relative_to(scratch_dir):
                continue
            files = [
                f for f in d.iterdir()
                if not f.is_symlink()
                and f.is_file()
                and f.name != "INDEX.md"
                and not is_sensitive_filename(f.name)
                and f.resolve().is_relative_to(brain_root)
            ]
            total_bytes, idx_file, signed_images = sum(f.stat().st_size for f in files), d / "INDEX.md", []
            for img in sorted(files, key=lambda f: f.name):
                if img.suffix.lower() not in ALLOWED_MEDIA_EXTENSIONS:
                    continue
                rel_p, img_mtime = f"scratch/{d.name}/{img.name}", 0.0
                with suppress(OSError): img_mtime = float(img.stat().st_mtime)
                signed_images.append({"name": img.name, "rel_path": rel_p, "scope": f"brain:{clean_cid}", "mtime": img_mtime, "signed_url": sign_media_url(f"brain:{clean_cid}", rel_p, relative=True)})
            has_safe_idx = idx_file.is_file() and not idx_file.is_symlink() and idx_file.resolve().is_relative_to(brain_root)
            batches.append({
                "folder_name": d.name, "folder_path": str(d), "relative_folder": f"scratch/{d.name}",
                "file_count": len(files), "total_bytes": total_bytes, "total_size_formatted": format_byte_size(total_bytes),
                "index_file": str(idx_file) if has_safe_idx else "",
                "signed_images": signed_images,
                "app_prompt": f"Evaluate the {len(files)} uploaded files in ~/.gemini/antigravity/brain/{clean_cid}/scratch/{d.name}/ (see INDEX.md for sequence order).",
            })
        except Exception:
            continue
    return batches


def _eff_brain_dir() -> Path:
    """Resolve active brain root respecting monkeypatches on either uploads or config."""
    return AGY_BRAIN_DIR if AGY_BRAIN_DIR != _INITIAL_BRAIN_DIR else cfg.AGY_BRAIN_DIR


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
    except ValueError as e:
        await _send_json(scope, receive, send, {"ok": False, "status": "ERROR", "error": f"Failed parsing upload body: {e}"}, 400)
    except Exception:
        await _send_json(scope, receive, send, {"ok": False, "status": "ERROR", "error": "Failed parsing upload body."}, 400)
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


async def handle_workspace_upload_request(scope: dict[str, Any], receive: Any, send: Any, headers: list[tuple[bytes, bytes]]) -> None:
    """Handle POST /web/api/workspaces/upload for `session` or shared `project_scratchpad` targets."""
    if (qs_map := await _authorize_upload_request(scope, receive, send, headers)) is None or (parsed := await _parse_upload_or_respond(scope, receive, send)) is None:
        return
    files_data, meta = parsed
    qs_meta = _extract_upload_meta({k: (v[0] if v else "") for k, v in qs_map.items()})
    eff_pid, eff_slug = meta["project_id"] or qs_meta["project_id"], meta["project_slug"] or qs_meta["project_slug"]
    eff_cid, eff_label = meta["conv_id"] or qs_meta["conv_id"], meta["label"] or qs_meta["label"]
    eff_mode = "project_scratchpad" if "project_scratchpad" in (meta["target_mode"], qs_meta["target_mode"]) else (meta["target_mode"] or qs_meta["target_mode"])
    eff_brain = _eff_brain_dir()
    target = await anyio.to_thread.run_sync(
        functools.partial(resolve_upload_target_or_scratchpad, conv_id=eff_cid, project_id=eff_pid, project_slug=eff_slug, target_mode=eff_mode, brain_dir=eff_brain)
    )
    safe_pid = "" if _has_traversal_chars(eff_pid) else eff_pid
    safe_slug = "" if _has_traversal_chars(eff_slug) else eff_slug
    if target.get("error") or int(target.get("status") or 200) >= 400:
        await _send_json(scope, receive, send, {
            "ok": False, "status": "ERROR", "target_mode": target.get("mode", "session"),
            "project_id": target.get("project_id") or safe_pid or safe_slug, "project_slug": target.get("project_slug") or safe_slug,
            "fallback_reason": target.get("fallback_reason"), "error": target.get("error") or "Target upload destination not found.",
        }, int(target.get("status") or 400))
        return
    if target["mode"] == "project_scratchpad":
        res = await anyio.to_thread.run_sync(
            functools.partial(save_project_scratchpad_upload_batch, target["project_slug"], files_data, label=eff_label, brain_dir=eff_brain, project_id=target["project_id"])
        )
        if res.get("ok"):
            res.update({
                "target_mode": "project_scratchpad", "fallback_reason": target.get("fallback_reason"),
                "project_slug": target["project_slug"], "project_id": target["project_id"],
                "project_label": target.get("project_label") or target["project_slug"],
                "uploads": res.get("files", []), "index_md": res.get("index_file", ""), "evaluation_prompt": res.get("app_prompt", ""),
            })
        await _send_json(scope, receive, send, res, 200 if res.get("ok") else 400)
        return
    resolved_cid = target["conv_id"]
    res = await anyio.to_thread.run_sync(functools.partial(save_scratch_upload_batch, resolved_cid, files_data, label=eff_label, brain_dir=eff_brain))
    if res.get("ok"):
        with cfg._STATE_LOCK:
            mapped_pid = str((cfg.SESSION_STATE.get("session_project_map") or {}).get(resolved_cid) or "")
        res.update({
            "target_mode": "session", "fallback_reason": target.get("fallback_reason"),
            "project_id": target.get("project_id") or safe_pid or safe_slug or mapped_pid,
            "project_slug": target.get("project_slug") or safe_slug, "project_label": target.get("project_label") or "",
            "uploads": res.get("files", []), "index_md": res.get("index_file", ""), "evaluation_prompt": res.get("app_prompt", ""),
        })
    await _send_json(scope, receive, send, res, 200 if res.get("ok") else 400)
