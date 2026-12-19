#!/usr/bin/env python3
"""agy_nexus.upload_targets — Upload Target Resolution, Slug Canonicalization & Body Parsing."""

from __future__ import annotations

import base64
import binascii
from contextlib import suppress
import json
from pathlib import Path
import re
import sys
from typing import Any

from starlette.requests import Request

import agy_nexus.config as cfg
from agy_nexus.hygiene import is_sensitive_filename
from agy_nexus.media import ALLOWED_MEDIA_EXTENSIONS

MAX_BATCH_FILES, MAX_BATCH_BYTES, _WIRE_WRAPPER_ALLOWANCE = 30, 200 * 1024 * 1024, 4096
SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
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


def format_byte_size(num_bytes: int) -> str:
    """Format bytes into human-readable string."""
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{int(val)} B" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def _eff_brain_dir(brain_dir: Path | None = None) -> Path:
    """Resolve active brain root respecting monkeypatches on uploads or config."""
    if brain_dir is not None:
        return Path(brain_dir)
    uploads_mod = sys.modules.get("agy_nexus.uploads")
    if uploads_mod is not None:
        u_dir = getattr(uploads_mod, "AGY_BRAIN_DIR", None)
        u_init = getattr(uploads_mod, "_INITIAL_BRAIN_DIR", None)
        if u_dir is not None and u_init is not None and u_dir != u_init:
            return Path(u_dir)
    return Path(cfg.AGY_BRAIN_DIR)


def _has_traversal_chars(raw: str) -> bool:
    """Return True when raw identifier contains path separators, dot-dot, or NUL."""
    return any(tok in raw for tok in ("..", "/", "\\", "\x00"))


def canonicalize_project_slug(raw: str) -> str:
    """Strip `ws:`/`new_project:` prefixes and sanitize slug to `[a-zA-Z0-9_-]{1,64}`."""
    val = (raw or "").strip()
    if not val or val in (".", "..") or _has_traversal_chars(val):
        return ""
    for prefix in ("ws:", "new_project:"):
        if val.lower().startswith(prefix):
            val = val[len(prefix):].strip()
            break
    if not val or val in (".", "..") or _has_traversal_chars(val):
        return ""
    val = re.sub(r"\s+", "-", val)
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", val)[:64]
    return "" if not clean or clean in (".", "..") else clean


_sanitize_project_slug = canonicalize_project_slug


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


def _wire_limit_for_content_type(eff_max: int, content_type: str) -> int:
    """Compute HTTP wire byte limit from `content-type` while decoded bytes stay capped at `eff_max`."""
    ct = (content_type or "").lower()
    if "multipart/form-data" in ct:
        return eff_max + MAX_BATCH_FILES * 1024 + 16384
    if "application/json" in ct or not ct:
        return int(eff_max * 4 / 3) + 65536
    return int(eff_max * 4 / 3) + 65536


async def _read_upload_bytes(req: Request, wire_limit: int | None, payload_limit: int) -> bytes:
    """Read request stream incrementally and abort with 413 before exceeding `wire_limit`."""
    eff_wire_limit = (
        _wire_limit_for_content_type(payload_limit, _hdr_get(getattr(req, "headers", {}), "content-type") or "")
        if wire_limit is None else wire_limit
    )
    stream_fn, body_fn = getattr(req, "stream", None), getattr(req, "body", None)
    if callable(stream_fn):
        chunks, total = [], 0
        async for chunk in stream_fn():
            if chunk:
                if (total := total + len(chunk)) > eff_wire_limit:
                    raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(payload_limit)} limit.", status_code=413)
                chunks.append(chunk)
        return b"".join(chunks)
    if callable(body_fn):
        if len(raw := await body_fn()) > eff_wire_limit:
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


async def _parse_multipart_upload(req: Request, raw_body: bytes, eff_max: int) -> tuple[list[tuple[str, bytes, str]], dict[str, str]]:
    """Parse multipart/form-data upload payload into `(files_data, meta)`."""
    if hasattr(req, "scope"):
        sent = False
        async def _replay() -> dict[str, Any]:
            nonlocal sent
            if sent:
                return {"type": "http.disconnect"}
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        form = await Request(req.scope, _replay).form(max_files=MAX_BATCH_FILES + 5, max_fields=50)
    else:
        form = await req.form(max_files=MAX_BATCH_FILES + 5, max_fields=50)
    meta, total_file_bytes, files_data = _extract_upload_meta(form), 0, []
    for _, val in form.multi_items():
        if not (hasattr(val, "filename") and hasattr(val, "read")):
            continue
        try:
            data = await val.read()
        finally:
            if hasattr(val, "close"):
                await val.close()
        if (total_file_bytes := total_file_bytes + len(data)) > eff_max:
            raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
        if val.filename:
            files_data.append((val.filename, data, getattr(val, "content_type", "") or ""))
    return files_data, meta


def _parse_json_upload(raw_body: bytes, eff_max: int) -> tuple[list[tuple[str, bytes, str]], dict[str, str]]:
    """Parse JSON upload payload (supporting base64 or UTF-8 text) into `(files_data, meta)`."""
    body = json.loads(raw_body.decode("utf-8"))
    if not isinstance(body, dict):
        raise ValueError("JSON object body required.")
    meta, items = _extract_upload_meta(body), body.get("files", [])
    if not isinstance(items, list):
        raise ValueError("JSON 'files' array required.")
    if len(items) > MAX_BATCH_FILES:
        raise UploadPayloadError(f"Batch file count ({len(items)}) exceeds limit ({MAX_BATCH_FILES}).", status_code=400)
    files_data: list[tuple[str, bytes, str]] = []
    total_decoded = 0
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each file entry must be a JSON object.")
        fname = str(item.get("name") or "file.bin")
        if b64 := str(item.get("content_base64") or ""):
            compact_b64 = re.sub(r"\s+", "", b64)
            if (len(compact_b64) * 3) // 4 > eff_max - total_decoded + 4:
                raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
            try:
                raw_bytes = base64.b64decode(compact_b64, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValueError(f"Invalid base64 content for '{fname}'.") from exc
        else:
            raw_bytes = str(item.get("content") or "").encode("utf-8")
        if (total_decoded := total_decoded + len(raw_bytes)) > eff_max:
            raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
        files_data.append((fname, raw_bytes, str(item.get("type") or "")))
    return files_data, meta


async def _parse_upload_body(req: Request, max_bytes: int | None = None) -> tuple[list[tuple[str, bytes, str]], dict[str, str]]:
    """Parse multipart/form-data or JSON upload body into `(files_data, meta)`."""
    eff_max = MAX_BATCH_BYTES if max_bytes is None else max_bytes
    content_type = (_hdr_get(req.headers, "content-type") or "").lower()
    wire_limit = _wire_limit_for_content_type(eff_max, content_type)
    if (raw_cl := _hdr_get(req.headers, "content-length")) is not None:
        try:
            if (cl_val := int(raw_cl.strip())) < 0:
                raise ValueError
        except ValueError as exc:
            raise UploadPayloadError("Invalid Content-Length header.", status_code=400) from exc
        if cl_val > wire_limit:
            raise UploadPayloadError(f"Upload payload exceeds {format_byte_size(eff_max)} limit.", status_code=413)
    raw_body = await _read_upload_bytes(req, wire_limit, eff_max)
    if "multipart/form-data" in content_type:
        return await _parse_multipart_upload(req, raw_body, eff_max)
    return _parse_json_upload(raw_body, eff_max)


def _norm_ws_path(raw: str) -> str:
    """Normalize workspace path string for matching without raising on missing paths."""
    try:
        return str(Path(raw).expanduser().resolve()).rstrip("/")
    except OSError:
        return raw.strip().rstrip("/")


def _collect_project_probes(raw_pid: str, raw_slug: str) -> tuple[dict[str, Any] | None, list[str], set[str], set[str]]:
    """Resolve `lane_guard` project identity and collect normalized matching probes."""
    from agy_nexus.lane_guard import resolve_project_identity

    proj: dict[str, Any] | None = None
    for probe in (raw_pid, raw_slug):
        if probe:
            with suppress(Exception):
                proj = resolve_project_identity(probe, require_existing_dir=False)
            if proj:
                break
    probes: list[str] = []
    for cand in (
        raw_pid, raw_slug,
        str((proj or {}).get("project_id") or "").strip(),
        str((proj or {}).get("slug") or "").strip(),
        str((proj or {}).get("project_name") or "").strip(),
    ):
        if cand and cand not in probes:
            probes.append(cand)
    probe_lowers: set[str] = {p.lower() for p in probes}
    for p in probes:
        if clean := canonicalize_project_slug(p):
            probe_lowers.add(clean.lower())
    ws_paths = {_norm_ws_path(wp) for wp in ((proj or {}).get("workspace_paths") or []) if wp}
    return proj, probes, probe_lowers, ws_paths


def _resolve_project_meta(
    project_id: str, project_slug: str = "", brain_dir: Path | None = None,
    resolved_proj: dict[str, Any] | None = None, matched_projs: list[dict[str, Any]] | None = None,
) -> tuple[str, str, str, str | None]:
    """Resolve `(clean_slug, eff_pid, project_label, err)` for a project scratchpad target."""
    raw_pid, raw_slug = (project_id or "").strip(), (project_slug or "").strip()
    if raw_slug and _has_traversal_chars(raw_slug):
        return "", raw_pid, "", "Invalid project_slug or path traversal detected."
    if not raw_slug and not raw_pid:
        return "", "", "", "Missing project_slug or project_id."
    proj = resolved_proj
    if proj is None:
        from agy_nexus.lane_guard import resolve_project_identity
        for probe in (raw_slug, raw_pid):
            if probe:
                with suppress(Exception):
                    proj = resolve_project_identity(probe, require_existing_dir=False)
                if proj:
                    break
    tree_proj = matched_projs[0] if matched_projs else {}
    if proj is None and not tree_proj and raw_pid and _has_traversal_chars(raw_pid):
        return "", raw_pid, "", "Invalid project_id or path traversal detected."
    eff_pid = raw_pid or str((proj or {}).get("project_id") or tree_proj.get("project_id") or "").strip()
    known_slug = str((proj or {}).get("slug") or tree_proj.get("slug") or tree_proj.get("project_slug") or "").strip()
    cand_slug = known_slug or raw_slug or raw_pid
    clean_slug = canonicalize_project_slug(cand_slug)
    if not clean_slug:
        return "", eff_pid, "", "Missing or invalid project_slug/project_id for project scratchpad upload."
    eff_brain = _eff_brain_dir(brain_dir)
    for check_dir in (eff_brain / ".projects", eff_brain / ".projects" / clean_slug, eff_brain / ".projects" / clean_slug / "scratch"):
        if check_dir.is_symlink():
            return "", eff_pid, "", f"Refusing symlinked project scratchpad directory: {check_dir.name}"
    label = str((proj or {}).get("project_name") or tree_proj.get("project_name") or raw_slug or clean_slug).strip()
    return clean_slug, eff_pid, label, None


def resolve_project_scratchpad_target(project_id: str, project_slug: str = "", brain_dir: Path | None = None) -> tuple[str, str, str | None]:
    """Resolve `(clean_slug, project_label, err)` for project scratchpad uploads."""
    clean_slug, _eff_pid, label, err = _resolve_project_meta(project_id, project_slug, brain_dir=brain_dir)
    return clean_slug, label, err


def _resolve_project_scratchpad_target(project_slug: str, project_id: str) -> tuple[str, str]:
    """Legacy 2-tuple helper returning `(clean_slug, eff_pid)`."""
    clean_slug, eff_pid, _label, err = _resolve_project_meta(project_id, project_slug)
    return ("" if err else clean_slug), eff_pid


def _find_active_project_session(
    probes: list[str], probe_lowers: set[str], ws_paths: set[str], eff_brain: Path,
) -> tuple[str, bool, list[dict[str, Any]]]:
    """Find most recent usable non-retired session for matched project probes; return `(cid, saw_any, matched_projs)`."""
    from agy_nexus.retirement import is_session_retired
    from agy_nexus.session_tree import build_project_session_tree

    def _is_usable(cid: str, status: str = "", is_retired: bool = False) -> bool:
        return bool(cid and validate_conv_id(cid) and not is_retired and status.upper() != "RETIRED" and not is_session_retired(cid, eff_brain))

    projects: list[dict[str, Any]] = []
    with suppress(Exception):
        projects = build_project_session_tree(active_only=False, limit=200).get("projects") or []
    tiers: tuple[list[dict[str, Any]], ...] = (
        [p for p in projects if str(p.get("project_id") or "") in probes],
        [p for p in projects if str(p.get("project_id") or "").strip().lower() in probe_lowers],
        [p for p in projects if str(p.get("slug") or p.get("project_slug") or "").strip().lower() in probe_lowers],
        [p for p in projects if str(p.get("project_name") or "").strip().lower() in probe_lowers],
        [p for p in projects if ws_paths and (ws_paths & {_norm_ws_path(w) for w in (p.get("workspaces") or []) if w})],
    )
    matched_projs = next((m for m in tiers if m), [])
    saw_any = False
    for proj in matched_projs:
        for s in sorted(proj.get("sessions") or [], key=lambda x: float(x.get("last_updated_ts") or 0.0), reverse=True):
            cand = str(s.get("conversation_id") or s.get("session_id") or "").strip()
            if not validate_conv_id(cand):
                continue
            saw_any = True
            if _is_usable(cand, str(s.get("status") or ""), bool(s.get("is_retired"))):
                return cand, True, matched_projs

    with cfg._STATE_LOCK:
        contexts = dict(cfg.SESSION_STATE.get("active_contexts") or {})
        pid_map = dict(cfg.SESSION_STATE.get("session_project_map") or {})
        selected = str(cfg.SESSION_STATE.get("selected_session") or "").strip()
    slot_cands = sorted(
        (
            (float(sl.get("last_used_at") or 0.0), str(sl.get("conversation_id") or cid).strip())
            for cid, sl in contexts.items()
            if isinstance(sl, dict) and (
                str(sl.get("project_id") or "").strip().lower() in probe_lowers
                or str(sl.get("project_slug") or sl.get("slug") or "").strip().lower() in probe_lowers
            )
        ),
        reverse=True,
    )
    for _, cand in slot_cands:
        if validate_conv_id(cand):
            saw_any = True
            if _is_usable(cand):
                return cand, True, matched_projs
    map_cands = [str(cid).strip() for cid, pv in pid_map.items() if str(pv or "").strip().lower() in probe_lowers and validate_conv_id(str(cid).strip())]
    if map_cands:
        saw_any = True
        if usable_map := [c for c in map_cands if _is_usable(c)]:
            return (selected if selected in usable_map else usable_map[-1]), True, matched_projs
    return "", saw_any, matched_projs


def _safe_result_project_id(candidate: str, clean_slug: str = "") -> str:
    """Return `candidate` unless it contains traversal/path separators, falling back to `clean_slug`."""
    val = (candidate or "").strip()
    if not val or _has_traversal_chars(val):
        return clean_slug if (clean_slug and not _has_traversal_chars(clean_slug)) else ""
    return val


def resolve_upload_target_or_scratchpad(
    conv_id: str = "", project_id: str = "", project_slug: str = "", target_mode: str = "", brain_dir: Path | None = None,
) -> dict[str, Any]:
    """Resolve upload target to an active session or fall back to shared `project_scratchpad` (`200`)."""
    raw_cid, raw_pid, raw_slug = (conv_id or "").strip(), (project_id or "").strip(), (project_slug or "").strip()
    raw_mode, eff_brain = (target_mode or "").strip().lower(), _eff_brain_dir(brain_dir)
    is_sentinel = raw_cid.lower() in _SCRATCHPAD_SENTINELS
    clean_cid = _norm_session_key(raw_cid)
    fallback_slug = canonicalize_project_slug(raw_slug) if raw_slug else ""
    safe_raw_pid = _safe_result_project_id(raw_pid, fallback_slug)
    if raw_cid and not is_sentinel and raw_cid.lower() != "auto" and not validate_conv_id(clean_cid):
        return {"mode": "session", "conv_id": "", "project_slug": "", "project_id": safe_raw_pid, "project_label": "", "fallback_reason": None, "error": "Invalid conversation ID.", "status": 400}
    if raw_mode == "project_scratchpad" or is_sentinel:
        clean_slug, eff_pid, label, err = _resolve_project_meta(raw_pid, raw_slug, brain_dir=eff_brain)
        if err or not clean_slug:
            return {"mode": "project_scratchpad", "conv_id": "", "project_slug": "", "project_id": safe_raw_pid, "project_label": "", "fallback_reason": None, "error": err or "Missing or invalid project_slug/project_id.", "status": 400}
        return {"mode": "project_scratchpad", "conv_id": "", "project_slug": clean_slug, "project_id": _safe_result_project_id(eff_pid, clean_slug), "project_label": label, "fallback_reason": None, "error": None, "status": 200}

    retired_hint = False
    if clean_cid:
        from agy_nexus.retirement import is_session_retired
        if not is_session_retired(clean_cid, eff_brain):
            return {"mode": "session", "conv_id": clean_cid, "project_slug": fallback_slug, "project_id": safe_raw_pid, "project_label": "", "fallback_reason": None, "error": None, "status": 200}
        if not raw_pid and not raw_slug:
            return {"mode": "session", "conv_id": "", "project_slug": "", "project_id": "", "project_label": "", "fallback_reason": None, "error": f"Session '{clean_cid}' is retired.", "status": 404}
        retired_hint = True

    if not raw_pid and not raw_slug:
        return {"mode": "session", "conv_id": "", "project_slug": "", "project_id": "", "project_label": "", "fallback_reason": None, "error": "Missing conversation_id or project_id.", "status": 400}
    if raw_slug and _has_traversal_chars(raw_slug):
        return {"mode": "project_scratchpad", "conv_id": "", "project_slug": "", "project_id": safe_raw_pid, "project_label": "", "fallback_reason": None, "error": "Invalid project_slug or path traversal detected.", "status": 400}

    resolved_proj, probes, probe_lowers, ws_paths = _collect_project_probes(raw_pid, raw_slug)
    active_cid, saw_any, matched_projs = _find_active_project_session(probes, probe_lowers, ws_paths, eff_brain)
    clean_slug, eff_pid, label, err = _resolve_project_meta(raw_pid, raw_slug, brain_dir=eff_brain, resolved_proj=resolved_proj, matched_projs=matched_projs)
    safe_eff_pid = _safe_result_project_id(eff_pid or raw_pid, clean_slug or fallback_slug)
    if active_cid:
        return {"mode": "session", "conv_id": active_cid, "project_slug": clean_slug, "project_id": safe_eff_pid, "project_label": label, "fallback_reason": None, "error": None, "status": 200}
    if err or not clean_slug:
        return {"mode": "project_scratchpad", "conv_id": "", "project_slug": "", "project_id": safe_eff_pid, "project_label": "", "fallback_reason": None, "error": err or "Missing or invalid project_slug/project_id.", "status": 400}
    reason = "all_sessions_retired" if (saw_any or retired_hint) else "zero_sessions"
    return {"mode": "project_scratchpad", "conv_id": "", "project_slug": clean_slug, "project_id": safe_eff_pid, "project_label": label, "fallback_reason": reason, "error": None, "status": 200}


def resolve_upload_target_session(conv_id: str = "", project_id: str = "", brain_dir: Path | None = None) -> tuple[str, str | None]:
    """Resolve explicit `conv_id` or the most recent non-retired session for `project_id`."""
    res = resolve_upload_target_or_scratchpad(conv_id=conv_id, project_id=project_id, brain_dir=brain_dir)
    if res.get("error"):
        return "", str(res["error"])
    if res["mode"] == "session" and res["conv_id"]:
        return str(res["conv_id"]), None
    clean_pid = (project_id or "").strip()
    return "", f"No non-retired session found for project '{clean_pid}'. Select or start a session first."


def count_project_scratchpad_captures(brain_dir: Path, project_slug: str) -> int:
    """Count visual captures under `.projects/<clean_slug>/scratch/uploads_*` while refusing symlinks."""
    clean_slug = canonicalize_project_slug(project_slug)
    if not clean_slug:
        return 0
    b_root = Path(brain_dir)
    projects_dir = b_root / ".projects"
    proj_dir = projects_dir / clean_slug
    pad_dir = proj_dir / "scratch"
    if projects_dir.is_symlink() or proj_dir.is_symlink() or pad_dir.is_symlink() or not pad_dir.is_dir():
        return 0
    try:
        b_res, p_res, s_res = b_root.resolve(), projects_dir.resolve(), pad_dir.resolve()
        if not (p_res.is_relative_to(b_res) and s_res.is_relative_to(p_res)):
            return 0
        cnt = 0
        for item in pad_dir.iterdir():
            if item.is_symlink() or not item.is_dir() or not item.name.startswith("uploads_"):
                continue
            if not item.resolve().is_relative_to(s_res):
                continue
            for f in item.iterdir():
                if not f.is_symlink() and f.is_file() and f.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS and not is_sensitive_filename(f.name):
                    cnt += 1
        return cnt
    except OSError:
        return 0
